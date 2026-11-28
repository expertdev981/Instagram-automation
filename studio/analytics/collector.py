"""Analytics Agent: collect platform insights, find what works, feed it back to Research and Story agents."""
from __future__ import annotations

import datetime as dt
import json
from collections import defaultdict
from pathlib import Path

from sqlalchemy import select

from ..config import Settings
from ..db import AnalyticsSnapshot, Database, Publication, StyleHistory


def collect_all(settings: Settings, db: Database) -> dict:
    from ..publish.tokens import TokenVault, VaultError
    stats = {"collected": 0, "errors": []}
    try:
        vault = TokenVault(settings, db)
    except VaultError as e:
        return {"collected": 0, "errors": [str(e)], "insights": summarise(settings, db)}
    with db.session() as s:
        pubs = list(s.scalars(select(Publication).where(Publication.status == "published", Publication.remote_id.isnot(None))))
    ig_tok, yt_tok = vault.load("instagram"), vault.load("youtube")
    for p in pubs:
        try:
            if p.platform == "instagram" and ig_tok:
                from ..publish.instagram import InstagramClient
                metrics = InstagramClient(ig_tok["access_token"], ig_tok["_account_id"]).insights(p.remote_id)
            elif p.platform == "youtube" and yt_tok:
                from ..publish.youtube import YouTubeClient
                client = YouTubeClient(yt_tok, settings.secrets.youtube_client_id or "", settings.secrets.youtube_client_secret or "")
                metrics = {k: int(v) for k, v in client.statistics(p.remote_id).items() if str(v).isdigit()}
                start = (p.published_at or p.created_at).date().isoformat()
                try:
                    metrics["retention"] = client.retention(p.remote_id, start, dt.date.today().isoformat())
                except Exception as e:  # noqa: BLE001 - analytics API may lag or be unavailable for kids content
                    metrics["retention_error"] = str(e)[:200]
            else:
                continue
            with db.session() as s:
                s.add(AnalyticsSnapshot(publication_id=p.id, metrics=metrics))
            stats["collected"] += 1
        except Exception as e:  # noqa: BLE001
            stats["errors"].append(f"{p.platform}:{p.remote_id}: {e}")
    stats["insights"] = summarise(settings, db)
    return stats


def summarise(settings: Settings, db: Database) -> dict:
    """Aggregate latest metrics by creative style and story value; write data/insights.md for the Research agent."""
    with db.session() as s:
        pubs = {p.id: p for p in s.scalars(select(Publication))}
        snaps = list(s.scalars(select(AnalyticsSnapshot).order_by(AnalyticsSnapshot.captured_at)))
        styles = {h.production_id: h.signature for h in s.scalars(select(StyleHistory))}
    latest: dict[int, dict] = {}
    for sn in snaps:
        latest[sn.publication_id] = sn.metrics
    by_style: dict[str, list[float]] = defaultdict(list)
    by_value: dict[str, list[float]] = defaultdict(list)
    for pid, m in latest.items():
        pub = pubs.get(pid)
        if not pub:
            continue
        views = float(m.get("views") or m.get("viewCount") or 0)
        sig = styles.get(pub.production_id, {})
        by_style[sig.get("style", "unknown")].append(views)
        topic = Path(settings.productions_dir / pub.production_id / "01_topic.json")
        if topic.exists():
            by_value[json.loads(topic.read_text()).get("value", "unknown")].append(views)
    avg = lambda xs: round(sum(xs) / len(xs), 1) if xs else 0.0  # noqa: E731
    summary = {"publications_measured": len(latest),
               "avg_views_by_style": {k: avg(v) for k, v in sorted(by_style.items(), key=lambda kv: -avg(kv[1]))},
               "avg_views_by_value": {k: avg(v) for k, v in sorted(by_value.items(), key=lambda kv: -avg(kv[1]))}}
    lines = ["# Analytics insights (auto-generated)", f"Measured publications: {summary['publications_measured']}"]
    if latest:
        lines.append("Best styles: " + ", ".join(f"{k} ({v})" for k, v in list(summary["avg_views_by_style"].items())[:3]))
        lines.append("Best values: " + ", ".join(f"{k} ({v})" for k, v in list(summary["avg_views_by_value"].items())[:3]))
        lines.append("Keep variety: do not repeat the best style back-to-back; style memory still applies.")
    else:
        lines.append("No published videos measured yet.")
    (settings.data_dir / "insights.md").write_text("\n".join(lines) + "\n")
    return summary
