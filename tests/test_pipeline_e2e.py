"""End-to-end pipeline tests: real rendering at the tiny 'test' preset (marked slow)."""
import json
import os

import pytest
from cryptography.fernet import Fernet

from studio.pipeline.engine import Engine, start_production
from studio.publish.service import PublishingService, approve
from studio.qa.checks import detect
from studio.render.encoder import run as ffmpeg
from studio.schemas import AnimationSet, QASet, RenderSet, Timeline, TimelineEntry

pytestmark = pytest.mark.slow
INSTR = "Create a 60-second animated moral story about honesty for children aged 5-8 for Instagram Reels and YouTube Shorts"


@pytest.fixture
def produced(make_ctx, settings):
    eng = start_production(lambda pid: make_ctx(pid), INSTR, ["reels", "shorts"], 60, "5-8", production_id="e2e")
    status = eng.run()
    return eng, status


def test_full_pipeline_produces_qa_passed_video(produced):
    eng, status = produced
    assert status == "ready_dev"
    ws = eng.ws
    qa = ws.load("14_qa.json", QASet)
    assert qa.passed, [(c.name, c.detail) for r in qa.reports for c in r.failures]
    out = ws.load("13_render.json", RenderSet).outputs[0]
    assert (out.width, out.height) == (270, 480) and 40 < out.duration_s <= 90
    exports = json.loads(ws.path("16_exports.json").read_text())["exports"]
    assert {(e["platform"], e["format"]) for e in exports} == {("instagram", "reels"), ("youtube", "shorts")}
    assert all(e["video_sha256"] == out.sha256 for e in exports)
    assert "#shorts" in [e for e in exports if e["format"] == "shorts"][0]["title"].lower()


def test_resume_skips_fresh_stages_and_scene_regeneration_is_targeted(produced):
    eng, _ = produced
    clips = {c.scene_id: c for c in eng.ws.load("08_animation.json", AnimationSet).clips}
    mtimes = {sid: os.path.getmtime(eng.ws.abs(c.path)) for sid, c in clips.items()}
    eng2 = Engine(eng.ctx)
    assert all(eng2.is_fresh(eng2.stages[n]) for n in Engine.ORDER), [n for n in Engine.ORDER if not eng2.is_fresh(eng2.stages[n])]
    before = eng2.ws.load("13_render.json", RenderSet).outputs[0].sha256
    from studio.schemas import Storyboard
    sb = eng2.ws.load("05_storyboard.json", Storyboard)
    shot = next(s for s in sb.scenes if s.scene_id == "s03").shots[0]
    shot.camera_move = "push_in" if shot.camera_move != "push_in" else "pan_left"
    shot.actions[0].action = "dance"
    eng2.ws.save("05_storyboard.json", sb)  # user edits one shot, then regenerates that scene
    eng2.ws.invalidate(["scene_art", "animation"], scene_id="s03")
    assert eng2.run() == "ready_dev"
    after = eng2.ws.load("13_render.json", RenderSet).outputs[0].sha256
    assert after != before  # regenerated clip propagates to the final render (timeline binds clip hashes)
    qa = eng2.ws.load("14_qa.json", QASet)
    assert qa.reports[0].file_sha256 == after  # QA re-inspected the new file
    new = {sid: os.path.getmtime(eng2.ws.abs(c.path)) for sid, c in
           {c.scene_id: c for c in eng2.ws.load("08_animation.json", AnimationSet).clips}.items()}
    assert new["s03"] > mtimes["s03"]
    assert all(new[s] == mtimes[s] for s in mtimes if s != "s03")


def test_publishing_gate(produced, settings, db):
    eng, _ = produced
    svc = PublishingService(eng.ctx)
    res = svc.publish_production()
    assert {r.status for r in res.records} == {"dry_run"}  # development mode never publishes
    assert res.records[0].payload  # exact payload recorded for inspection
    settings.mode = "review"
    settings.secrets.studio_secret_key = Fernet.generate_key().decode()
    res = svc.publish_production()
    assert {r.status for r in res.records} == {"blocked"}
    reasons = res.records[0].detail
    assert "awaiting human approval" in reasons and "not authorised" in reasons
    approve(eng.ctx, "tester")
    res = svc.publish_production()
    detail = " ".join(r.detail for r in res.records)
    assert "awaiting human approval" not in detail
    # placeholder voices are test-only and must never be published
    assert "non-publishable" in detail or os.environ.get("TEST_TTS") == "kokoro"


def test_longform_is_recomposed_16x9_with_cards(make_ctx):
    eng = start_production(lambda pid: make_ctx(pid), "A bedtime story about patience for ages 2-4", ["reels", "longform"], 45,
                           "2-4", production_id="long1")
    assert eng.run() == "ready_dev"
    outs = {o.cut: o for o in eng.ws.load("13_render.json", RenderSet).outputs}
    assert (outs["short"].width, outs["short"].height) == (270, 480)
    assert (outs["long"].width, outs["long"].height) == (480, 270)
    assert outs["long"].duration_s > outs["short"].duration_s  # extended story, not a stretched copy
    tl = eng.ws.load("11_timeline_long.json", Timeline)
    assert tl.entries[0].scene_id == "intro" and tl.entries[-1].scene_id == "outro"


def test_qa_detects_black_frames_and_silence(tmp_path, settings):
    bad = tmp_path / "bad.mp4"
    ffmpeg(["-f", "lavfi", "-i", "color=c=black:s=270x480:r=15:d=4", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
            "-t", "4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(bad)])
    tl = Timeline(cut="short", entries=[TimelineEntry(scene_id="s01", clip="x", start=0, duration=4, transition="fade",
                                                      transition_s=0)], total_s=4, mix_path="m", width=270, height=480, fps=15)
    checks = {c.name: c for c in detect(bad, settings.qa, tl)}
    assert not checks["no_black_frames"].passed and checks["no_black_frames"].scene_id == "s01"
    assert not checks["no_long_silence"].passed
    assert not checks["loudness"].passed
    assert checks["no_black_frames"].route_to == "animation"


def test_qa_correction_plan_routes_to_scene(produced):
    eng, _ = produced
    from studio.schemas import QACheck
    plan = eng.correction_plan([QACheck(name="no_frozen_video", passed=False, scene_id="s02", route_to="animation"),
                                QACheck(name="no_clipping", passed=False, route_to="audio_mix")])
    assert plan == {"scene_art": ["s02"], "animation": ["s02"], "audio_mix": []}
    assert eng.dirty_scenes("animation") == {"s02"}
    assert eng.manifest["corrections"]["music_gain"] < 0.32  # clipping -> quieter music


def test_declared_dependencies_cover_artifacts_read():
    """Guard against stale resumes: each stage must declare every upstream artefact its code loads."""
    import inspect
    import re
    from studio.pipeline import engine as E
    feedback_edges = {("story", "validation")}  # story reads the previous validation report to fix findings (loop, not a dep)
    stages = {s.name: s for s in E.Engine._define(E.Engine.__new__(E.Engine))}
    def key(name: str) -> str:
        return name.replace("_{cut}", "").removesuffix(".json")
    producers = {key(o): st.name for st in stages.values() for o in st.outputs}
    assert "11_timeline" in producers and "13_render" in producers
    for st in stages.values():
        src = inspect.getsource(getattr(E.Engine, f"_{st.name}"))
        reads = {r.rstrip("_") for r in re.findall(r"(\d\d_[a-z_]+?)_?(?:\{cut\})?\.json", src)}
        closure = set(st.deps)  # freshness hashes DIRECT deps only, so every read must be a direct dependency
        for r in reads:
            producer = producers.get(r)
            if producer is None or producer == st.name or (st.name, producer) in feedback_edges:
                continue
            assert producer in closure, f"stage '{st.name}' reads {r} from '{producer}' but does not depend on it"
