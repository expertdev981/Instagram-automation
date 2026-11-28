"""Studio dashboard (FastAPI + Jinja2). Binds to localhost by default; optional basic auth."""
from __future__ import annotations

import json
import secrets
import threading
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.templating import Jinja2Templates
from sqlalchemy import select

from ..config import get_settings, load_settings, save_override
from ..context import StudioContext
from ..creative.library import STYLES
from ..db import AuditLog, Database, Production, Publication, StageRun, Topic

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
AGENTS = [("research", "Research"), ("story_writer", "Story Writer"), ("script_director", "Script Director"),
          ("character_designer", "Character Designer"), ("art_director", "Art Director"), ("animation", "Animation"),
          ("voice_audio", "Voice & Audio"), ("video_editor", "Video Editor"), ("qa", "Quality Assurance"),
          ("publishing", "Publishing"), ("analytics", "Analytics")]
_oauth_states: dict[str, str] = {}
_running: set[str] = set()
security = HTTPBasic(auto_error=False)


def auth(creds: HTTPBasicCredentials | None = Depends(security)) -> None:
    pw = get_settings().secrets.dashboard_password
    if not pw:
        return
    if not creds or not secrets.compare_digest(creds.password.encode(), pw.encode()):
        raise HTTPException(401, headers={"WWW-Authenticate": "Basic"})


app = FastAPI(title="Kids Animation Studio", dependencies=[Depends(auth)])


def db() -> Database:
    return Database(get_settings())


def ctx_for(pid: str) -> StudioContext:
    return StudioContext.create(pid, settings=get_settings(), db=db())


def _json(ws_dir: Path, name: str):
    p = ws_dir / name
    return json.loads(p.read_text()) if p.exists() else None


def _render(request: Request, name: str, **kw):
    s = get_settings()
    kw.update(request=request, mode=s.mode, quality=s.quality_level, autonomous=s.autonomous.enabled)
    return TEMPLATES.TemplateResponse(request, name, kw)


# ------------------------------------------------------------------ pages
@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    d = db()
    prods = d.list_productions(50)
    from ..pipeline.engine import STAGE_AGENTS as stage_agent, Engine
    agent_state = {a: {"running": 0, "failed": 0, "done": 0} for a, _ in AGENTS}
    with d.session() as s:
        runs = list(s.scalars(select(StageRun).order_by(StageRun.id.desc()).limit(400)))
    for r in runs:
        a = stage_agent.get(r.stage)
        if a in agent_state and r.status in agent_state[a]:
            agent_state[a][r.status] += 1
    return _render(request, "home.html", productions=prods, agents=AGENTS, agent_state=agent_state,
                   accounts=_accounts(), running=_running, stages=Engine.ORDER)


@app.get("/productions/{pid}", response_class=HTMLResponse)
def production(request: Request, pid: str):
    ctx = ctx_for(pid)
    wd = ctx.workspace.dir
    m = ctx.workspace.manifest()
    p = ctx.db.production(pid)
    if p is None:
        raise HTTPException(404)
    from ..pipeline.engine import Engine
    with ctx.db.session() as s:
        pubs = list(s.scalars(select(Publication).where(Publication.production_id == pid)))
    return _render(request, "production.html", p=p, m=m, stages=Engine.ORDER, topic=_json(wd, "01_topic.json"),
                   story=_json(wd, "03_story.json"), validation=_json(wd, "04_validation.json"),
                   direction=_json(wd, "05_direction.json"), storyboard=_json(wd, "05_storyboard.json"),
                   bible=_json(wd, "06_characters.json"), art=_json(wd, "07_scene_art.json"), qa=_json(wd, "14_qa.json"),
                   renders=_json(wd, "13_render.json"), exports=_json(wd, "16_exports.json"),
                   publish=_json(wd, "17_publish.json"), pubs=pubs, cost=ctx.spent_usd(), running=pid in _running)


@app.get("/topics", response_class=HTMLResponse)
def topics(request: Request):
    with db().session() as s:
        rows = list(s.scalars(select(Topic).order_by(Topic.created_at.desc()).limit(200)))
    return _render(request, "topics.html", topics=rows)


@app.get("/publications", response_class=HTMLResponse)
def publications(request: Request):
    with db().session() as s:
        rows = list(s.scalars(select(Publication).order_by(Publication.created_at.desc()).limit(200)))
    return _render(request, "publications.html", pubs=rows)


@app.get("/analytics", response_class=HTMLResponse)
def analytics(request: Request):
    from ..analytics.collector import summarise
    s = get_settings()
    summary = summarise(s, db())
    insights = (s.data_dir / "insights.md").read_text() if (s.data_dir / "insights.md").exists() else ""
    from ..creative.direction import StyleMemory
    return _render(request, "analytics.html", summary=summary, insights=insights, memory=StyleMemory(db(), 20).recent())


@app.get("/audit", response_class=HTMLResponse)
def audit(request: Request):
    with db().session() as s:
        rows = list(s.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(300)))
    return _render(request, "audit.html", rows=rows)


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, msg: str = ""):
    return _render(request, "settings.html", s=get_settings(), styles=STYLES, accounts=_accounts(), msg=msg)


@app.post("/settings")
def settings_save(mode: str = Form(...), quality_level: str = Form(...), daily_limit: int = Form(...),
                  weekly_limit: int = Form(...), auto_publish: bool = Form(False), autonomous_enabled: bool = Form(False),
                  confirm_autonomous: bool = Form(False), blocked_styles: list[str] = Form([]),
                  pinned_style: str = Form(""), publish_start: int = Form(16), publish_end: int = Form(19)):
    s = get_settings()
    if mode not in ("development", "review", "autonomous") or quality_level not in ("draft", "standard", "premium"):
        raise HTTPException(400, "invalid mode/quality")
    if mode == "autonomous" or autonomous_enabled:
        missing = [p for p in s.publishing.platforms if p not in _accounts() or _accounts()[p].get("expired")]
        if not confirm_autonomous or missing:
            return RedirectResponse(f"/settings?msg=Autonomous mode needs explicit confirmation and authorised accounts "
                                    f"(missing: {','.join(missing) or 'none'})", 303)
    save_override(s, {"mode": mode, "quality_level": quality_level,
                      "publishing": {"daily_limit": max(0, daily_limit), "weekly_limit": max(0, weekly_limit),
                                     "auto_publish": auto_publish, "publish_window_hours": [publish_start, publish_end]},
                      "autonomous": {"enabled": autonomous_enabled},
                      "creative": {"blocked_styles": blocked_styles, "pinned_style": pinned_style or None}})
    getattr(get_settings, "cache_clear", lambda: None)()
    db().audit("dashboard", "settings_changed", "", mode=mode, quality=quality_level, auto_publish=auto_publish,
               autonomous=autonomous_enabled)
    return RedirectResponse("/settings?msg=Saved", 303)


# ------------------------------------------------------------------ actions
def _run_bg(pid: str, fn) -> None:
    def target():
        _running.add(pid)
        try:
            fn()
        except Exception:  # noqa: BLE001 - failures are recorded in the manifest/DB by the engine
            pass
        finally:
            _running.discard(pid)
    threading.Thread(target=target, daemon=True).start()


@app.post("/productions")
def create_production(instruction: str = Form(...), formats: list[str] = Form(["reels", "shorts"]), duration: int = Form(60),
                      preset: str = Form("")):
    from ..pipeline.engine import new_production_id, start_production
    pid = new_production_id()
    eng = start_production(lambda p: StudioContext.create(p, settings=get_settings(), db=db(), preset_override=preset or None),
                           instruction, formats, duration, production_id=pid)
    m = eng.ws.manifest()
    m["preset"] = preset or None
    eng.ws._write_manifest(m)
    _run_bg(pid, eng.run)
    return RedirectResponse(f"/productions/{pid}", 303)


@app.post("/productions/{pid}/resume")
def resume(pid: str):
    from ..pipeline.engine import Engine
    ctx = ctx_for(pid)
    ctx.preset_override = ctx.workspace.manifest().get("preset")
    _run_bg(pid, Engine(ctx).run)
    return RedirectResponse(f"/productions/{pid}", 303)


@app.post("/productions/{pid}/regenerate")
def regenerate(pid: str, scene: str = Form(...)):
    from ..pipeline.engine import Engine
    ctx = ctx_for(pid)
    ctx.preset_override = ctx.workspace.manifest().get("preset")
    eng = Engine(ctx)
    eng.ws.invalidate(["scene_art", "animation"], scene_id=scene)
    ctx.db.audit("dashboard", "regenerate_scene", pid, scene=scene)
    _run_bg(pid, eng.run)
    return RedirectResponse(f"/productions/{pid}", 303)


@app.post("/productions/{pid}/approve")
def approve(pid: str, approver: str = Form(...)):
    from ..publish.service import approve as do_approve
    try:
        do_approve(ctx_for(pid), approver.strip() or "dashboard")
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return RedirectResponse(f"/productions/{pid}", 303)


@app.post("/productions/{pid}/reject")
def reject(pid: str, approver: str = Form("dashboard"), reason: str = Form("")):
    from ..publish.service import reject as do_reject
    do_reject(ctx_for(pid), approver, reason)
    return RedirectResponse(f"/productions/{pid}", 303)


@app.post("/productions/{pid}/publish")
def publish(pid: str, dry_run: bool = Form(False)):
    from ..publish.service import PublishingService
    PublishingService(ctx_for(pid)).publish_production(dry_run=dry_run)
    return RedirectResponse(f"/productions/{pid}", 303)


@app.get("/media/{pid}/{path:path}")
def media(pid: str, path: str):
    base = (get_settings().productions_dir / pid).resolve()
    target = (base / path).resolve()
    if base not in target.parents or not target.is_file():
        raise HTTPException(404)
    return FileResponse(target)


# ------------------------------------------------------------------ OAuth
def _accounts() -> dict:
    from ..publish.tokens import TokenVault, VaultError
    try:
        return TokenVault(get_settings(), db()).status()
    except VaultError:
        return {}


@app.get("/oauth/{platform}/start")
def oauth_start(platform: str):
    s = get_settings().secrets
    state = secrets.token_urlsafe(24)
    _oauth_states[state] = platform
    if platform == "instagram":
        if not s.instagram_app_id:
            raise HTTPException(400, "INSTAGRAM_APP_ID not configured")
        from ..publish.instagram import authorize_url
        return RedirectResponse(authorize_url(s.instagram_app_id, s.instagram_redirect_uri, state))
    if platform == "youtube":
        if not s.youtube_client_id:
            raise HTTPException(400, "YOUTUBE_CLIENT_ID not configured")
        from ..publish.youtube import authorize_url
        return RedirectResponse(authorize_url(s.youtube_client_id, s.youtube_client_secret or "", s.youtube_redirect_uri, state))
    raise HTTPException(404)


@app.get("/oauth/{platform}/callback")
def oauth_callback(platform: str, code: str = "", state: str = "", error: str = ""):
    if error:
        raise HTTPException(400, f"authorisation denied: {error}")
    if _oauth_states.pop(state, None) != platform:
        raise HTTPException(400, "invalid OAuth state")
    st = get_settings()
    s = st.secrets
    from ..publish.tokens import TokenVault
    vault = TokenVault(st, db())
    if platform == "instagram":
        from ..publish.instagram import InstagramClient
        tok = InstagramClient.exchange_code(s.instagram_app_id or "", s.instagram_app_secret or "", s.instagram_redirect_uri, code)
        vault.save("instagram", {"access_token": tok["access_token"]}, tok["user_id"], tok["username"], tok["expires_at"])
    elif platform == "youtube":
        from ..publish.youtube import exchange_code
        tok = exchange_code(s.youtube_client_id or "", s.youtube_client_secret or "", s.youtube_redirect_uri, code, state)
        # The access token is refreshed automatically; the refresh token has no fixed expiry
        # (but Google expires it after 7 days while the OAuth app is in "Testing" status).
        vault.save("youtube", tok, "me", "YouTube channel", None)
    return RedirectResponse("/settings?msg=Connected " + platform, 303)


def reload_settings() -> None:  # used by tests
    get_settings.cache_clear()
    load_settings()
