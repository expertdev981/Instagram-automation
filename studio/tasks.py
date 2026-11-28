"""Background worker (Huey on SQLite): production queue + periodic schedules.

Run with:  studio worker
"""
from __future__ import annotations

from huey import SqliteHuey, crontab

from .config import get_settings
from .context import StudioContext
from .db import Database

settings = get_settings()
huey = SqliteHuey("studio", filename=str(settings.data_dir / "queue.db"))


def _db() -> Database:
    return Database(settings)


@huey.task(retries=1, retry_delay=300)
def produce(instruction: str, formats: list[str] | None = None, duration_s: int | None = None) -> str:
    from .pipeline.engine import start_production
    db = _db()
    eng = start_production(lambda pid: StudioContext.create(pid, settings=settings, db=db), instruction, formats, duration_s)
    status = eng.run()
    if status == "approved":
        from .publish.service import PublishingService
        PublishingService(eng.ctx).publish_production()
    return eng.ctx.production_id


@huey.task()
def regenerate_scene(production_id: str, scene_id: str) -> str:
    from .pipeline.engine import Engine
    ctx = StudioContext.create(production_id, settings=settings, db=_db())
    eng = Engine(ctx)
    eng.ws.invalidate(["scene_art", "animation"], scene_id=scene_id)
    return eng.run()


@huey.periodic_task(crontab(minute="*/10"))
def publish_due_task() -> list[str]:
    from .publish.service import publish_due
    return publish_due(settings, _db())


@huey.periodic_task(crontab(minute="17", hour="*/6"))
def analytics_task() -> dict:
    from .analytics.collector import collect_all
    return collect_all(settings, _db())


@huey.periodic_task(crontab(minute="5", hour="3"))
def refresh_tokens_task() -> dict:
    """Refresh the Instagram long-lived token well before its 60-day expiry."""
    import datetime as dt
    from .publish.instagram import InstagramClient
    from .publish.tokens import TokenVault
    vault = TokenVault(settings, _db())
    tok = vault.load("instagram")
    if not tok:
        return {"instagram": "not authorised"}
    exp = dt.datetime.fromisoformat(tok["_expires_at"]) if tok.get("_expires_at") else None
    if exp and exp.tzinfo is None:
        exp = exp.replace(tzinfo=dt.timezone.utc)
    if exp and exp - dt.datetime.now(dt.timezone.utc) > dt.timedelta(days=20):
        return {"instagram": "fresh"}
    new = InstagramClient(tok["access_token"], tok["_account_id"]).refresh()
    vault.save("instagram", {"access_token": new["access_token"]}, tok["_account_id"], tok["_account_name"], new["expires_at"])
    return {"instagram": "refreshed"}


@huey.periodic_task(crontab(minute="41", hour="9"))
def autonomous_tick() -> str:
    """Mode C: start the day's production(s). Refuses unless explicitly enabled AND accounts authorised."""
    from .publish.tokens import TokenVault, VaultError
    s = get_settings()
    if s.mode != "autonomous" or not s.autonomous.enabled:
        return "autonomous mode disabled"
    try:
        status = TokenVault(s, _db()).status()
    except VaultError as e:
        return f"refused: {e}"
    missing = [p for p in s.publishing.platforms if p not in status or status[p]["expired"]]
    if missing:
        return f"refused: accounts not authorised: {missing}"
    for _ in range(s.autonomous.productions_per_day):
        produce("Create an original animated children's story", s.production.formats)
    return "queued"
