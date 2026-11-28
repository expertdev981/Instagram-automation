"""Publishing gate + service.

Nothing is published unless EVERY gate condition holds for the exact file:
mode allows it, QA passed for that file hash, every asset is publishable,
human approval exists for that hash (review mode, and always for offline
template stories), daily/weekly limits have room, and the account is
authorised. Publishing is idempotent: a (platform, format, file hash) that
already has a published/scheduled record is never re-posted.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from sqlalchemy import select

from ..db import Production, Publication, utcnow
from ..schemas import ExportSet, PlatformExport, PublishRecord, PublishSet, QASet, Story
from ..storage import sha256_file

if TYPE_CHECKING:
    from ..context import StudioContext


@dataclass
class GateResult:
    ok: bool
    reasons: list[str]
    dry_run: bool = False


def approve(ctx: "StudioContext", by: str) -> None:
    qa = ctx.workspace.try_load("14_qa.json", QASet)
    if not qa or not qa.passed:
        raise ValueError("cannot approve: QA has not passed")
    hashes = {r.cut: r.file_sha256 for r in qa.reports}
    ctx.db.update_production(ctx.production_id, approved_by=by, approved_hashes=hashes, status="approved")
    ctx.db.audit(by, "approved", ctx.production_id, hashes=hashes)


def reject(ctx: "StudioContext", by: str, reason: str) -> None:
    ctx.db.update_production(ctx.production_id, status="rejected", approved_by=None, approved_hashes={})
    ctx.db.audit(by, "rejected", ctx.production_id, reason=reason)


def published_counts(db, now: dt.datetime) -> tuple[int, int]:
    with db.session() as s:
        rows = list(s.scalars(select(Publication).where(Publication.status.in_(["published", "scheduled"]))))

    def when(p: Publication) -> dt.datetime:
        t = p.scheduled_for or p.published_at or p.created_at
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    day = sum(1 for p in rows if abs((when(p) - now).total_seconds()) < 86400)
    week = sum(1 for p in rows if abs((when(p) - now).total_seconds()) < 7 * 86400)
    return day, week


def next_slot(settings, db, now: dt.datetime | None = None) -> dt.datetime:
    """Next time inside the configured publishing window with room under the daily limit (per platform-post)."""
    tz = ZoneInfo(settings.publishing.timezone)
    now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(tz)
    start_h, end_h = settings.publishing.publish_window_hours
    with db.session() as s:
        taken = [p.scheduled_for for p in s.scalars(select(Publication).where(Publication.status == "scheduled"))
                 if p.scheduled_for]
    taken_days: dict = {}
    for t in taken:
        t = (t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)).astimezone(tz)
        taken_days[t.date()] = taken_days.get(t.date(), 0) + 1
    day = now
    for _ in range(30):
        if taken_days.get(day.date(), 0) < settings.publishing.daily_limit * 2:  # x2: one post per platform
            candidate = day.replace(hour=start_h, minute=0, second=0, microsecond=0)
            if day.date() == now.date():
                if now.hour >= end_h:
                    day = (day + dt.timedelta(days=1)).replace(hour=start_h, minute=0)
                    continue
                candidate = max(candidate, now + dt.timedelta(minutes=20))
            return candidate.astimezone(dt.timezone.utc)
        day = (day + dt.timedelta(days=1)).replace(hour=start_h, minute=0)
    raise RuntimeError("no publishing slot available in the next 30 days")


class PublishingService:
    def __init__(self, ctx: "StudioContext"):
        self.ctx = ctx
        self.s = ctx.settings

    # ------------------------------------------------------------------ gate
    def gate(self, exp: PlatformExport, production: Production, story: Story, qa: QASet | None) -> GateResult:
        reasons: list[str] = []
        mode = self.s.mode
        if mode == "development":
            return GateResult(False, ["development mode: dry run only"], dry_run=True)
        if exp.platform not in self.s.publishing.platforms:
            reasons.append(f"platform {exp.platform} not enabled")
        file_hash = sha256_file(self.ctx.workspace.abs(exp.video_path))
        if file_hash != exp.video_sha256:
            reasons.append("video file changed since export")
        if not qa or not qa.passed:
            reasons.append("QA has not passed")
        elif file_hash not in {r.file_sha256 for r in qa.reports}:
            reasons.append("QA did not inspect this exact file")
        nonpub = [p for p in self.ctx.provenance() if not p.publishable]
        if nonpub:
            reasons.append(f"{len(nonpub)} non-publishable assets (e.g. {nonpub[0].kind}:{nonpub[0].generator})")
        approved = file_hash in (production.approved_hashes or {}).values()
        needs_human = mode == "review" or story.generator == "offline-template"
        if needs_human and not approved:
            reasons.append("awaiting human approval of this exact file")
        if mode == "autonomous":
            if not self.s.autonomous.enabled or not self.s.publishing.auto_publish:
                reasons.append("autonomous publishing not enabled (autonomous.enabled and publishing.auto_publish)")
        from .tokens import TokenVault, VaultError
        try:
            vault = TokenVault(self.s, self.ctx.db)
            tok = vault.status().get(exp.platform)
            if not tok:
                reasons.append(f"{exp.platform} account not authorised")
            elif tok["expired"]:
                reasons.append(f"{exp.platform} token expired - re-authorise")
        except VaultError as e:
            reasons.append(str(e))
        day, week = published_counts(self.ctx.db, dt.datetime.now(dt.timezone.utc))
        if day >= self.s.publishing.daily_limit * 2:  # limits count videos; each video posts to up to 2 platforms
            reasons.append("daily publishing limit reached")
        if week >= self.s.publishing.weekly_limit * 2:
            reasons.append("weekly publishing limit reached")
        return GateResult(not reasons, reasons)

    # ------------------------------------------------------------------ publish
    def publish_production(self, dry_run: bool = False) -> PublishSet:
        ws = self.ctx.workspace
        exports = ws.try_load("16_exports.json", ExportSet)
        if not exports:
            raise ValueError("no exports; run the pipeline first")
        story = ws.load("03_story.json", Story)
        qa = ws.try_load("14_qa.json", QASet)
        production = self.ctx.db.production(self.ctx.production_id)
        records: list[PublishRecord] = []
        for exp in exports.exports:
            if self._already(exp):
                records.append(PublishRecord(platform=exp.platform, format=exp.format, status="blocked",
                                             detail="already published/scheduled (idempotent)"))
                continue
            g = self.gate(exp, production, story, qa)
            payload = self._payload(exp)
            if dry_run or g.dry_run:
                records.append(PublishRecord(platform=exp.platform, format=exp.format, status="dry_run",
                                             detail="; ".join(g.reasons) or "dry run requested", payload=payload))
                continue
            if not g.ok:
                records.append(PublishRecord(platform=exp.platform, format=exp.format, status="blocked",
                                             detail="; ".join(g.reasons)))
                self.ctx.db.audit("publisher", "blocked", self.ctx.production_id, platform=exp.platform, reasons=g.reasons)
                continue
            slot = next_slot(self.s, self.ctx.db)
            try:
                rec = self._send(exp, slot)
            except Exception as e:  # noqa: BLE001 - every failure is recorded, never silently retried here
                rec = PublishRecord(platform=exp.platform, format=exp.format, status="failed", detail=str(e)[:500])
            records.append(rec)
            self._record(exp, rec)
        result = PublishSet(records=records)
        ws.save("17_publish.json", result)
        if any(r.status in ("published", "scheduled") for r in records):
            self.ctx.db.update_production(self.ctx.production_id, status="published")
        return result

    def _already(self, exp: PlatformExport) -> bool:
        with self.ctx.db.session() as s:
            return s.scalars(select(Publication).where(
                Publication.production_id == self.ctx.production_id, Publication.platform == exp.platform,
                Publication.format == exp.format, Publication.video_sha256 == exp.video_sha256,
                Publication.status.in_(["published", "scheduled"]))).first() is not None

    def _payload(self, exp: PlatformExport) -> dict:
        if exp.platform == "instagram":
            return {"media_type": "REELS", "caption": exp.caption, "share_to_feed": self.s.publishing.instagram.share_to_feed,
                    "video": exp.video_path}
        from .youtube import build_snippet_status
        yt = self.s.publishing.youtube
        return build_snippet_status(exp.title, exp.description, exp.tags, yt.category_id, yt.privacy, yt.made_for_kids,
                                    None, yt.default_language, yt.contains_synthetic_media)

    def _send(self, exp: PlatformExport, slot: dt.datetime) -> PublishRecord:
        from .tokens import TokenVault
        vault = TokenVault(self.s, self.ctx.db)
        tok = vault.load(exp.platform) or {}
        video = self.ctx.workspace.abs(exp.video_path)
        now = dt.datetime.now(dt.timezone.utc)
        if exp.platform == "instagram":
            if slot > now + dt.timedelta(minutes=5):
                # Instagram has no API scheduling for Reels: the worker publishes when due.
                return PublishRecord(platform="instagram", format=exp.format, status="scheduled", scheduled_for=slot.isoformat(),
                                     detail="queued for local scheduler")
            from .instagram import InstagramClient
            res = InstagramClient(tok["access_token"], tok["_account_id"]).publish_reel(
                video, exp.caption, self.s.publishing.instagram.share_to_feed)
            return PublishRecord(platform="instagram", format=exp.format, status="published", remote_id=res["id"],
                                 url=res.get("permalink"))
        from .youtube import YouTubeClient, build_snippet_status
        yt = self.s.publishing.youtube
        publish_at = slot if slot > now + dt.timedelta(minutes=15) else None
        body = build_snippet_status(exp.title, exp.description, exp.tags, yt.category_id, yt.privacy, yt.made_for_kids,
                                    publish_at, yt.default_language, yt.contains_synthetic_media)
        client = YouTubeClient(tok, self.s.secrets.youtube_client_id or "", self.s.secrets.youtube_client_secret or "")
        vid = client.upload(video, body)
        if exp.format == "longform":
            client.set_thumbnail(vid, self.ctx.workspace.abs(exp.cover_path))
        url = f"https://www.youtube.com/shorts/{vid}" if exp.format == "shorts" else f"https://www.youtube.com/watch?v={vid}"
        return PublishRecord(platform="youtube", format=exp.format, status="scheduled" if publish_at else "published",
                             remote_id=vid, url=url, scheduled_for=publish_at.isoformat() if publish_at else None)

    def _record(self, exp: PlatformExport, rec: PublishRecord) -> None:
        with self.ctx.db.session() as s:
            s.add(Publication(production_id=self.ctx.production_id, platform=exp.platform, format=exp.format, status=rec.status,
                              remote_id=rec.remote_id, url=rec.url, video_sha256=exp.video_sha256, detail=rec.detail,
                              scheduled_for=dt.datetime.fromisoformat(rec.scheduled_for) if rec.scheduled_for else None,
                              published_at=utcnow() if rec.status == "published" else None))
        self.ctx.db.audit("publisher", rec.status, self.ctx.production_id, platform=exp.platform, format=exp.format,
                          remote_id=rec.remote_id, url=rec.url, detail=rec.detail[:200])


def publish_due(settings, db) -> list[str]:
    """Called by the worker: publish Instagram posts whose scheduled time has arrived."""
    from ..context import StudioContext
    from .instagram import InstagramClient
    from .tokens import TokenVault
    done = []
    now = dt.datetime.now(dt.timezone.utc)
    with db.session() as s:
        due = [p for p in s.scalars(select(Publication).where(Publication.status == "scheduled", Publication.platform == "instagram"))
               if p.scheduled_for and (p.scheduled_for if p.scheduled_for.tzinfo else p.scheduled_for.replace(tzinfo=dt.timezone.utc)) <= now]
    for pub in due:
        ctx = StudioContext.create(pub.production_id, settings=settings, db=db)
        exports = ctx.workspace.load("16_exports.json", ExportSet)
        exp = next(e for e in exports.exports if e.platform == "instagram" and e.format == pub.format)
        prod = db.production(pub.production_id)
        svc = PublishingService(ctx)
        g = svc.gate(exp, prod, ctx.workspace.load("03_story.json", Story), ctx.workspace.try_load("14_qa.json", QASet))
        with db.session() as s:
            row = s.get(Publication, pub.id)
            if not g.ok:
                row.status, row.detail = "blocked", "; ".join(g.reasons)
                continue
            tok = TokenVault(settings, db).load("instagram") or {}
            try:
                res = InstagramClient(tok["access_token"], tok["_account_id"]).publish_reel(
                    ctx.workspace.abs(exp.video_path), exp.caption, settings.publishing.instagram.share_to_feed)
                row.status, row.remote_id, row.url, row.published_at = "published", res["id"], res.get("permalink"), utcnow()
                done.append(res["id"])
            except Exception as e:  # noqa: BLE001
                row.status, row.detail = "failed", str(e)[:500]
        db.audit("scheduler", "publish_due", pub.production_id, publication=pub.id)
    return done
