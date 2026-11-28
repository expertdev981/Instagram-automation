"""`studio` command-line interface.

Examples:
  studio make "Create a 60-second animated moral story about honesty for children aged 5-8 and publish it to Instagram Reels and YouTube Shorts"
  studio status <production_id>
  studio regenerate <production_id> --scene s03
  studio approve <production_id> --by "Your Name"
  studio publish <production_id>
  studio dashboard
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer

from .config import get_settings
from .context import StudioContext
from .db import Database, Production

app = typer.Typer(add_completion=False, help="Autonomous AI kids' animation studio")
stage_app = typer.Typer(help="Run or inspect individual pipeline stages")
app.add_typer(stage_app, name="stage")


def _db() -> Database:
    return Database(get_settings())


def _ctx(pid: str, preset: str | None = None) -> StudioContext:
    return StudioContext.create(pid, settings=get_settings(), db=_db(), preset_override=preset)


def _engine(pid: str, preset: str | None = None):
    from .pipeline.engine import Engine
    ctx = _ctx(pid, preset or _ctx(pid).workspace.manifest().get("preset"))
    return Engine(ctx)


@app.command()
def make(instruction: str,
         formats: Optional[str] = typer.Option(None, help="comma list: reels,shorts,longform"),
         duration: Optional[int] = typer.Option(None, help="target seconds for the short cut"),
         age: Optional[str] = typer.Option(None, help="2-4 | 5-8 | 8-10"),
         preset: Optional[str] = typer.Option(None, help="'test' renders tiny fast previews"),
         until: Optional[str] = typer.Option(None, help="stop after this stage"),
         publish: bool = typer.Option(True, help="schedule publishing when the mode allows it")):
    """Produce a complete video from one natural-language instruction."""
    from .agents.research import parse_instruction
    from .pipeline.engine import StageFailed, start_production
    parsed = parse_instruction(instruction)
    fmts = formats.split(",") if formats else (parsed.formats or None)
    eng = start_production(lambda pid: _ctx(pid, preset), instruction, fmts, duration or parsed.duration_s, age or parsed.age_band)
    m = eng.ws.manifest()
    m["preset"] = preset
    eng.ws._write_manifest(m)
    typer.echo(f"production {eng.ctx.production_id} (mode={eng.ctx.settings.mode}, llm={eng.ctx.llm.name})")
    try:
        status = eng.run(until=until)
    except StageFailed as e:
        typer.secho(f"FAILED at {e.stage}: {e}", fg="red")
        raise typer.Exit(2)
    typer.echo(f"status: {status}")
    _print_summary(eng.ctx.production_id)
    if publish and status in ("approved", "ready_dev"):
        from .publish.service import PublishingService
        res = PublishingService(eng.ctx).publish_production()
        for r in res.records:
            typer.echo(f"  publish {r.platform}/{r.format}: {r.status} {r.url or r.detail}")


@app.command()
def resume(production_id: str, until: Optional[str] = None, force: Optional[str] = typer.Option(None, help="comma list of stages")):
    """Resume an interrupted production; completed stages are skipped."""
    from .pipeline.engine import StageFailed
    eng = _engine(production_id)
    try:
        status = eng.run(until=until, force=set(force.split(",")) if force else None)
    except StageFailed as e:
        typer.secho(f"FAILED at {e.stage}: {e}", fg="red")
        raise typer.Exit(2)
    typer.echo(f"status: {status}")
    _print_summary(production_id)


@app.command()
def regenerate(production_id: str, scene: Optional[str] = typer.Option(None), line: Optional[str] = typer.Option(None)):
    """Regenerate one scene (art + animation) or one voice line, then re-assemble."""
    eng = _engine(production_id)
    if scene:
        eng.ws.invalidate(["scene_art", "animation"], scene_id=scene)
    if line:
        st = eng.ws.stage_state("voice")
        eng.ws.set_stage_state("voice", dirty_lines=sorted(set(st.get("dirty_lines", [])) | {line}), status="dirty")
        scene_id = line.split("_")[0]
        eng.ws.invalidate(["scene_art", "animation"], scene_id=scene_id)
    status = eng.run()
    typer.echo(f"status: {status}")


@stage_app.command("run")
def stage_run(stage: str, production: str = typer.Option(..., "--production", "-p"), force: bool = True):
    """Run a single stage (used by the Claude Code specialist agents)."""
    eng = _engine(production)
    ran = eng.run_stage(stage, force=force)
    typer.echo(json.dumps({"stage": stage, "ran": ran, "state": eng.ws.stage_state(stage)}, indent=2, default=str))


@stage_app.command("list")
def stage_list():
    from .pipeline.engine import Engine
    for name in Engine.ORDER:
        typer.echo(name)


@app.command()
def status(production_id: Optional[str] = typer.Argument(None)):
    """Show production status (or list recent productions)."""
    if production_id:
        _print_summary(production_id)
        return
    for p in _db().list_productions(30):
        typer.echo(f"{p.id}  {p.status:18} {p.current_stage:10} ${p.cost_usd:.2f}  {p.title}")


def _print_summary(pid: str) -> None:
    ctx = _ctx(pid)
    m = ctx.workspace.manifest()
    p = ctx.db.production(pid)
    typer.echo(f"\n{pid}: {p.title if p else ''} [{p.status if p else '?'}]  cost ${ctx.spent_usd():.3f}")
    from .pipeline.engine import Engine
    for name in Engine.ORDER:
        st = m["stages"].get(name, {})
        typer.echo(f"  {name:11} {st.get('status', '-'):8} {st.get('seconds', '')!s:>7}s  {st.get('error') or ''}")
    qa = ctx.workspace.dir / "14_qa.json"
    if qa.exists():
        data = json.loads(qa.read_text())
        for r in data["reports"]:
            fails = [c["name"] for c in r["checks"] if not c["passed"]]
            typer.echo(f"  QA {r['cut']}: {'PASS' if r['passed'] else 'FAIL'}  failed={fails}")
    rend = ctx.workspace.dir / "13_render.json"
    if rend.exists():
        for o in json.loads(rend.read_text())["outputs"]:
            typer.echo(f"  video {o['cut']}: {ctx.workspace.dir / o['path']} ({o['duration_s']:.1f}s {o['width']}x{o['height']})")


@app.command()
def approve(production_id: str, by: str = typer.Option(..., help="approver name")):
    """Approve the exact rendered files for publishing (Review mode)."""
    from .publish.service import approve as do_approve
    do_approve(_ctx(production_id), by)
    typer.echo("approved")


@app.command()
def publish(production_id: str, dry_run: bool = False):
    """Publish (or schedule) an approved production through the official APIs."""
    from .publish.service import PublishingService
    res = PublishingService(_ctx(production_id)).publish_production(dry_run=dry_run)
    for r in res.records:
        typer.echo(f"{r.platform}/{r.format}: {r.status} {r.url or ''} {r.detail}")


@app.command()
def analytics():
    """Collect platform insights and refresh recommendations."""
    from .analytics.collector import collect_all
    typer.echo(json.dumps(collect_all(get_settings(), _db()), indent=2, default=str))


@app.command()
def dashboard(host: str = "127.0.0.1", port: int = 8000):
    """Start the web dashboard."""
    import uvicorn
    uvicorn.run("studio.dashboard.app:app", host=host, port=port)


@app.command()
def worker():
    """Start the background worker (queue + schedules)."""
    import subprocess
    import sys
    subprocess.run([sys.executable, "-m", "huey.bin.huey_consumer", "studio.tasks.huey", "-w", "1", "-k", "process"], check=False)


@app.command()
def backup(out: Path = Path("data/backups"), media: bool = False):
    from .storage import backup as do_backup
    typer.echo(str(do_backup(get_settings().data_dir, out, include_media=media)))


@app.command()
def restore(archive: Path):
    from .storage import restore as do_restore
    do_restore(archive, get_settings().data_dir)
    typer.echo("restored")


@app.command()
def costs(production_id: str):
    from sqlalchemy import select
    from .db import CostEntry
    with _db().session() as s:
        rows = list(s.scalars(select(CostEntry).where(CostEntry.production_id == production_id)))
    for r in rows:
        typer.echo(f"{r.stage:12} {r.provider:10} {r.item:40} ${r.usd:.4f}")
    typer.echo(f"total ${sum(r.usd for r in rows):.4f}")


@app.command()
def styles():
    """List the creative style library and recent style memory."""
    from .creative.direction import StyleMemory
    from .creative.library import STYLES
    for s in STYLES.values():
        typer.echo(f"{s.id:22} {s.name:32} genres={','.join(s.genres)}")
    typer.echo("\nrecent:")
    for sig in StyleMemory(_db()).recent():
        typer.echo(f"  {sig}")


def main() -> None:  # pragma: no cover
    app()


if __name__ == "__main__":  # pragma: no cover
    main()
