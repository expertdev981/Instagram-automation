"""Resumable production engine.

Execution order is dependency-driven (voice timing must exist before animation
can lip-sync), and each stage maps to a numbered step of the production brief.
A stage is skipped when its outputs exist and the hash of its inputs is
unchanged; scene-level invalidation lets one scene be regenerated without
re-rendering the whole video. QA failures are routed back to the responsible
stage (and scene) with a concrete correction strategy, up to
``qa.max_corrections`` rounds.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import logging
import time
import traceback
import uuid
from dataclasses import dataclass, field
from typing import Callable

import anthropic

from ..agents.character_designer import CharacterDesignerAgent
from ..agents.production import AnimationAgent, ArtDirectorAgent, VideoEditorAgent, VoiceAudioAgent, cuts_for
from ..agents.research import ResearchAgent
from ..agents.script_director import ScriptDirectorAgent
from ..agents.story_writer import StoryWriterAgent
from ..context import BudgetExceeded, StudioContext
from ..creative.direction import StyleMemory, direct
from ..db import Production, StageRun, utcnow
from ..export.exporter import Exporter
from ..llm import LLMError, LLMRefusal
from ..qa.checks import QAAgent
from ..render.encoder import FFmpegError
from ..schemas import (AnimationSet, AudioSet, CharacterBible, CreativeDirection, CutTiming, ExportSet, QASet, RenderSet,
                       ResearchNotes, SceneArtSet, Story, Storyboard, SubtitleTrack, Timeline, TopicBrief, ValidationReport,
                       VoiceSet)

log = logging.getLogger("studio.engine")

RETRYABLE = (anthropic.RateLimitError, anthropic.APIConnectionError, anthropic.InternalServerError, TimeoutError,
             ConnectionError, FFmpegError)


STAGE_AGENTS = {"topic": "research", "research": "research", "story": "story_writer", "validation": "qa",
                "storyboard": "script_director", "characters": "character_designer", "scene_art": "art_director",
                "voice": "voice_audio", "timing": "video_editor", "animation": "animation", "edit": "video_editor",
                "audio_mix": "voice_audio", "subtitles": "video_editor", "render": "video_editor", "qa": "qa",
                "export": "publishing"}


class StageFailed(RuntimeError):
    def __init__(self, stage: str, msg: str, status: str = "failed"):
        super().__init__(f"{stage}: {msg}")
        self.stage, self.status = stage, status


@dataclass
class Stage:
    name: str
    step: int
    agent: str
    deps: list[str]
    outputs: list[str]
    fn: Callable[[], None]
    scene_level: bool = False
    extra_hash: Callable[["Engine"], str] = field(default=lambda e: "")


def new_production_id() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]


class Engine:
    def __init__(self, ctx: StudioContext):
        self.ctx = ctx
        self.ws = ctx.workspace
        self.stages: dict[str, Stage] = {s.name: s for s in self._define()}

    # ------------------------------------------------------------------ helpers
    @property
    def manifest(self) -> dict:
        return self.ws.manifest()

    def formats(self) -> list[str]:
        return self.manifest.get("formats") or self.ctx.settings.production.formats

    def cuts(self) -> list[str]:
        return cuts_for(self.formats())

    def L(self, name, cls):  # noqa: N802 - short loader alias
        return self.ws.load(name, cls)

    def _deps_hash(self, stage: Stage) -> str:
        h = hashlib.sha256()
        for dep in stage.deps:
            for out in self.stages[dep].outputs:
                p = self.ws.path(out.format(cut="x")) if "{cut}" in out else self.ws.path(out)
                if "{cut}" in out:
                    for cut in self.cuts():
                        q = self.ws.path(out.format(cut=cut))
                        h.update(q.read_bytes() if q.exists() else b"-")
                else:
                    h.update(p.read_bytes() if p.exists() else b"-")
        h.update(f"{self.ctx.settings.quality_level}|{self.ctx.preset_override}|{self.formats()}".encode())
        h.update(stage.extra_hash(self).encode())
        return h.hexdigest()

    def _outputs_exist(self, stage: Stage) -> bool:
        for out in stage.outputs:
            outs = [out.format(cut=c) for c in self.cuts()] if "{cut}" in out else [out]
            if not all(self.ws.exists(o) for o in outs):
                return False
        return True

    def is_fresh(self, stage: Stage) -> bool:
        st = self.ws.stage_state(stage.name)
        return (st.get("status") == "done" and self._outputs_exist(stage)
                and st.get("inputs_hash") == self._deps_hash(stage) and not st.get("dirty_scenes"))

    def dirty_scenes(self, stage: str) -> set[str] | None:
        ds = self.ws.stage_state(stage).get("dirty_scenes")
        return set(ds) if ds else None

    def _set_status(self, status: str, stage: str = "") -> None:
        self.ctx.db.update_production(self.ctx.production_id, status=status, current_stage=stage,
                                      cost_usd=round(self.ctx.spent_usd(), 4))

    # ------------------------------------------------------------------ running
    def run_stage(self, name: str, force: bool = False) -> bool:
        stage = self.stages[name]
        if not force and self.is_fresh(stage):
            self.ws.set_stage_state(name, last_check="skipped (fresh)")
            return False
        for dep in stage.deps:
            if not self._outputs_exist(self.stages[dep]):
                raise StageFailed(name, f"missing dependency output from '{dep}'")
        attempts = self.ws.stage_state(name).get("attempts", 0)
        self._set_status("running", name)
        last_err: Exception | None = None
        for attempt in range(1, 4):
            run_id = self._record_start(name, attempts + attempt)
            t0 = time.time()
            self.ws.set_stage_state(name, status="running", attempts=attempts + attempt, step=stage.step, agent=stage.agent)
            try:
                stage.fn()
                self.ws.set_stage_state(name, status="done", inputs_hash=self._deps_hash(stage), dirty_scenes=[],
                                        error=None, seconds=round(time.time() - t0, 2))
                self._record_end(run_id, "done")
                log.info("stage done", extra={"production": self.ctx.production_id, "stage": name})
                return True
            except RETRYABLE as e:
                last_err = e
                self._record_end(run_id, "failed", repr(e))
                time.sleep(min(30, 2 ** attempt))
            except StageFailed:
                self._record_end(run_id, "failed", "stage failed")
                raise
            except BudgetExceeded as e:
                self._record_end(run_id, "failed", str(e))
                self.ws.set_stage_state(name, status="failed", error=str(e))
                raise StageFailed(name, str(e), "budget_exceeded") from e
            except (LLMRefusal, LLMError) as e:
                self._record_end(run_id, "failed", str(e))
                self.ws.set_stage_state(name, status="failed", error=str(e))
                raise StageFailed(name, str(e)) from e
            except Exception as e:  # unexpected: record full trace, do not loop
                self._record_end(run_id, "failed", traceback.format_exc()[-4000:])
                self.ws.set_stage_state(name, status="failed", error=f"{type(e).__name__}: {e}")
                raise StageFailed(name, f"{type(e).__name__}: {e}") from e
        self.ws.set_stage_state(name, status="failed", error=repr(last_err))
        raise StageFailed(name, f"retryable error persisted: {last_err!r}")

    def _record_start(self, stage: str, attempt: int) -> int:
        with self.ctx.db.session() as s:
            r = StageRun(production_id=self.ctx.production_id, stage=stage, attempt=attempt, status="running")
            s.add(r)
            s.flush()
            return r.id

    def _record_end(self, run_id: int, status: str, error: str | None = None) -> None:
        with self.ctx.db.session() as s:
            r = s.get(StageRun, run_id)
            r.status, r.error, r.ended_at = status, error, utcnow()

    ORDER = ["topic", "research", "story", "validation", "storyboard", "characters", "scene_art", "voice", "timing",
             "animation", "edit", "audio_mix", "subtitles", "render", "qa", "export"]

    def run(self, until: str | None = None, force: set[str] | None = None) -> str:
        force = force or set()
        try:
            for name in self.ORDER:
                self.run_stage(name, force=name in force)
                if name == "validation" and not self.L("04_validation.json", ValidationReport).passed:
                    self._story_correction_loop()
                if name == "qa":
                    self._qa_correction_loop()
                    if not self.L("14_qa.json", QASet).passed:
                        self._set_status("needs_human", "qa")
                        self.ctx.db.audit("engine", "needs_human", self.ctx.production_id,
                                          failed=[c.name for r in self.L("14_qa.json", QASet).reports for c in r.failures])
                        return "needs_human"
                if name == until:
                    break
        except StageFailed as e:
            self._set_status(e.status if e.status != "failed" else "failed", e.stage)
            self.ctx.db.audit("engine", "stage_failed", self.ctx.production_id, stage=e.stage, error=str(e)[:500])
            raise
        final = self._final_status() if until in (None, "export") else "partial"
        self._set_status(final, until or "export")
        self.ctx.db.audit("engine", "run_complete", self.ctx.production_id, status=final)
        return final

    def _final_status(self) -> str:
        qa = self.ws.try_load("14_qa.json", QASet)
        if not qa or not qa.passed:
            return "needs_human"
        mode = self.ctx.settings.mode
        return {"development": "ready_dev", "review": "awaiting_approval", "autonomous": "approved"}[mode]

    def _story_correction_loop(self) -> None:
        for _ in range(self.ctx.settings.qa.max_corrections):
            rep = self.L("04_validation.json", ValidationReport)
            if rep.passed:
                return
            self.ws.note(f"validation failed: {[f.message for f in rep.findings if f.severity == 'critical'][:3]}")
            self.run_stage("story", force=True)
            self.run_stage("validation", force=True)
        if not self.L("04_validation.json", ValidationReport).passed:
            raise StageFailed("validation", "story failed validation after corrections", "needs_human")

    def _qa_correction_loop(self) -> None:
        for round_no in range(1, self.ctx.settings.qa.max_corrections + 1):
            qa = self.L("14_qa.json", QASet)
            if qa.passed:
                return
            failures = [c for r in qa.reports for c in r.failures]
            self.ws.note(f"QA round {round_no} failed: {[f.name for f in failures]}")
            plan = self.correction_plan(failures)
            self.ctx.db.audit("qa", "correction", self.ctx.production_id, round=round_no, plan=plan)
            if not plan:
                break
            for name in self.ORDER[self.ORDER.index(min(plan, key=self.ORDER.index)):self.ORDER.index("qa") + 1]:
                self.run_stage(name, force=name in plan)

    def correction_plan(self, failures) -> dict[str, list[str]]:
        """Map failed checks -> stages to force (with scenes) and apply concrete fixes."""
        plan: dict[str, list[str]] = {}
        m = self.manifest
        fixes = m.get("corrections", {})
        for f in failures:
            if f.name in ("motion", "no_frozen_video", "no_black_frames") and f.scene_id and f.scene_id not in ("intro", "outro"):
                levels = fixes.setdefault("motion_level", {})
                level = levels[f.scene_id] = levels.get(f.scene_id, 0) + 1
                sb = self.L("05_storyboard.json", Storyboard)
                for sc in sb.scenes:
                    if sc.scene_id != f.scene_id:
                        continue
                    for k, sh in enumerate(sc.shots):
                        if level == 1:  # gentle: add drift and glances
                            if sh.camera_move == "static":
                                sh.camera_move = "drift"
                            for a in sh.actions:
                                if a.action == "idle":
                                    a.action = "look_around"
                        else:  # escalate: decisive camera + character movement + ambient particles
                            sh.camera_move = "push_in" if k == 0 else "pan_right"
                            moving = {"walk_in", "walk_across", "run", "jump", "hop", "cheer", "dance"}
                            if sh.actions and not any(a.action in moving for a in sh.actions):
                                sh.actions[0].action = "hop" if sh.line_ids else "walk_across"
                            if sh.background.particles == "none":
                                sh.background.particles = "fireflies" if sh.background.time_of_day == "night" else "leaves"
                    if f.name == "no_black_frames" and sc.transition_out in ("fadeblack",):
                        sc.transition_out = "fade"
                self.ws.save("05_storyboard.json", sb)
                self.ws.set_stage_state("storyboard", inputs_hash=self._deps_hash(self.stages["storyboard"]))
                self.ws.invalidate(["scene_art", "animation"], scene_id=f.scene_id)
                plan.setdefault("scene_art", []).append(f.scene_id)
                plan.setdefault("animation", []).append(f.scene_id)
            elif f.name in ("loudness", "true_peak", "no_clipping", "no_long_silence", "audio_present"):
                # quieter music only helps peaks/clipping; silence needs more music; loudness is re-normalised
                if f.name in ("true_peak", "no_clipping"):
                    fixes["music_gain"] = round(fixes.get("music_gain", 0.32) * 0.8, 3)
                elif f.name == "no_long_silence":
                    fixes["music_gain"] = round(fixes.get("music_gain", 0.32) * 1.25, 3)
                plan.setdefault("audio_mix", [])
            elif f.name in ("subtitle_fit", "subtitle_coverage"):
                fixes["subtitle_scale"] = round(fixes.get("subtitle_scale", 1.0) * 0.9, 3)
                plan.setdefault("subtitles", [])
            elif f.name in ("resolution", "aspect_ratio", "frame_rate", "video_codec", "container", "decodable",
                            "duration_matches_timeline", "file_integrity"):
                plan.setdefault("render", [])
            elif f.name in ("all_scenes_present",):
                plan.setdefault("edit", [])
            elif f.name == "character_consistency":
                self.ws.invalidate(["animation"], scene_id=f.scene_id)
                plan.setdefault("animation", []).append(f.scene_id or "")
            elif f.name == "provenance_complete":
                plan.setdefault("animation", [])
            elif f.name in ("content_safety_text", "target_duration", "platform_duration") and self.ctx.llm.name != "offline":
                plan.setdefault("story", [])
        m = self.manifest
        m["corrections"] = fixes
        self.ws._write_manifest(m)
        return plan

    # ------------------------------------------------------------------ stage implementations
    def _define(self) -> list[Stage]:
        s = self
        return [
            Stage("topic", 1, "research", [], ["01_topic.json"], s._topic, extra_hash=lambda e: e.manifest.get("instruction", "")),
            Stage("research", 2, "research", ["topic"], ["02_research.json"], s._research),
            Stage("story", 3, "story_writer", ["topic", "research"], ["03_story.json"], s._story,
                  extra_hash=lambda e: str(e.ws.stage_state("story").get("feedback_round", 0))),
            Stage("validation", 4, "qa", ["topic", "story"], ["04_validation.json"], s._validation),
            Stage("storyboard", 5, "script_director", ["story", "validation"], ["05_direction.json", "05_storyboard.json"], s._storyboard),
            Stage("characters", 6, "character_designer", ["story", "storyboard"], ["06_characters.json"], s._characters),
            Stage("scene_art", 7, "art_director", ["story", "storyboard", "characters"], ["07_scene_art.json"], s._scene_art, scene_level=True),
            Stage("voice", 9, "voice_audio", ["story", "storyboard", "characters"], ["09_voice.json"], s._voice),
            Stage("timing", 11, "video_editor", ["story", "voice", "storyboard"], ["11_timing_{cut}.json"], s._timing),
            Stage("animation", 8, "animation", ["story", "storyboard", "characters", "voice", "timing", "scene_art"], ["08_animation.json"], s._animation, scene_level=True),
            Stage("edit", 11, "video_editor", ["timing", "animation"], ["11_timeline_{cut}.json"], s._edit),
            Stage("audio_mix", 10, "voice_audio", ["story", "storyboard", "voice", "timing", "edit"], ["10_audio.json"], s._audio_mix,
                  extra_hash=lambda e: str(e.manifest.get("corrections", {}).get("music_gain"))),
            Stage("subtitles", 12, "video_editor", ["storyboard", "timing", "edit"], ["12_subtitles_{cut}.json"], s._subtitles,
                  extra_hash=lambda e: str(e.manifest.get("corrections", {}).get("subtitle_scale"))),
            Stage("render", 13, "video_editor", ["edit", "audio_mix", "subtitles"], ["13_render.json"], s._render),
            Stage("qa", 14, "qa", ["topic", "story", "storyboard", "characters", "animation", "edit", "subtitles", "render"], ["14_qa.json"], s._qa),
            Stage("export", 16, "publishing", ["story", "storyboard", "characters", "render", "qa"], ["16_exports.json"], s._export),
        ]

    def _topic(self) -> None:
        m = self.manifest
        defaults = {"duration_s": m.get("duration_s") or self.ctx.settings.production.default_short_duration_s,
                    "formats": m.get("formats") or self.ctx.settings.production.formats, "age_band": m.get("age_band", "5-8")}
        agent = ResearchAgent(self.ctx)
        brief = agent.select_topic(m.get("instruction", ""), defaults)
        if m.get("formats"):
            brief.formats = m["formats"]
        self.ws.save("01_topic.json", brief)
        m = self.manifest
        m["formats"] = brief.formats
        self.ws._write_manifest(m)
        agent.record_topic(brief)
        self.ctx.db.update_production(self.ctx.production_id, title=brief.title, topic_id=brief.topic_id)

    def _research(self) -> None:
        self.ws.save("02_research.json", ResearchAgent(self.ctx).research(self.L("01_topic.json", TopicBrief)))

    def _story(self) -> None:
        feedback = None
        prev = self.ws.try_load("04_validation.json", ValidationReport)
        if prev and not prev.passed:
            feedback = prev.findings
            self.ws.set_stage_state("story", feedback_round=self.ws.stage_state("story").get("feedback_round", 0) + 1)
        story = StoryWriterAgent(self.ctx).write(self.L("01_topic.json", TopicBrief), self.L("02_research.json", ResearchNotes), feedback)
        self.ws.save("03_story.json", story)
        self.ctx.db.update_production(self.ctx.production_id, title=story.title)

    def _validation(self) -> None:
        rep = StoryWriterAgent(self.ctx).validate(self.L("03_story.json", Story), self.L("01_topic.json", TopicBrief))
        self.ws.save("04_validation.json", rep)

    def _storyboard(self) -> None:
        story = self.L("03_story.json", Story)
        memory = StyleMemory(self.ctx.db, self.ctx.settings.creative.style_memory_window)
        existing = self.ws.try_load("05_direction.json", CreativeDirection)
        direction = existing or direct(story, self.ctx.production_id, memory, self.ctx.settings.creative)
        memory.record(self.ctx.production_id, direction)
        self.ws.save("05_direction.json", direction)
        self.ws.save("05_storyboard.json", ScriptDirectorAgent(self.ctx).storyboard(story, direction))

    def _characters(self) -> None:
        existing = self.ws.try_load("06_characters.json", CharacterBible)
        story = self.L("03_story.json", Story)
        if existing and {c.char_id for c in existing.characters} == {c.char_id for c in story.characters}:
            self.ws.save("06_characters.json", existing)  # locked: never redesign an established character
            return
        bible = CharacterDesignerAgent(self.ctx).design(story, self.L("05_direction.json", CreativeDirection))
        self.ws.save("06_characters.json", bible)

    def _scene_art(self) -> None:
        only = self.dirty_scenes("scene_art")
        existing = self.ws.try_load("07_scene_art.json", SceneArtSet)
        agent = ArtDirectorAgent(self.ctx)
        items = []
        for cut in self.cuts():
            res = agent.scene_art(cut, self.L("03_story.json", Story), self.L("05_storyboard.json", Storyboard),
                                  self.L("06_characters.json", CharacterBible), self.L("05_direction.json", CreativeDirection),
                                  only=only, existing=existing)
            items += res.items
        self.ws.save("07_scene_art.json", SceneArtSet(items=items))

    def _voice(self) -> None:
        only = set(self.ws.stage_state("voice").get("dirty_lines", [])) or None
        vs = VoiceAudioAgent(self.ctx).voice(self.L("03_story.json", Story), self.L("06_characters.json", CharacterBible),
                                             self.L("05_direction.json", CreativeDirection), only=only,
                                             existing=self.ws.try_load("09_voice.json", VoiceSet))
        self.ws.save("09_voice.json", vs)
        self.ws.set_stage_state("voice", dirty_lines=[])

    def _timing(self) -> None:
        ed = VideoEditorAgent(self.ctx)
        for cut in self.cuts():
            t = ed.timing(cut, self.L("03_story.json", Story), self.L("05_storyboard.json", Storyboard),
                          self.L("09_voice.json", VoiceSet), self.L("05_direction.json", CreativeDirection))
            self.ws.save(f"11_timing_{cut}.json", t)

    def _animation(self) -> None:
        only = self.dirty_scenes("animation")
        existing = self.ws.try_load("08_animation.json", AnimationSet)
        agent = AnimationAgent(self.ctx)
        clips = []
        for cut in self.cuts():
            res = agent.animate(cut, self.L("03_story.json", Story), self.L("05_storyboard.json", Storyboard),
                                self.L(f"11_timing_{cut}.json", CutTiming), self.L("06_characters.json", CharacterBible),
                                self.L("05_direction.json", CreativeDirection), self.L("09_voice.json", VoiceSet),
                                only=only, existing=existing)
            clips += res.clips
        self.ws.save("08_animation.json", AnimationSet(clips=clips))

    def _edit(self) -> None:
        ed = VideoEditorAgent(self.ctx)
        clips = self.L("08_animation.json", AnimationSet)
        for cut in self.cuts():
            tl = ed.timeline(cut, self.L(f"11_timing_{cut}.json", CutTiming), clips, f"audio/mix_{cut}.wav")
            self.ws.save(f"11_timeline_{cut}.json", tl)

    def _audio_mix(self) -> None:
        agent = VoiceAudioAgent(self.ctx)
        gain = self.manifest.get("corrections", {}).get("music_gain", 0.32)
        stems = []
        for cut in self.cuts():
            tl = self.L(f"11_timeline_{cut}.json", Timeline)
            stems += list(agent.music_and_mix(cut, tl.entries, self.L(f"11_timing_{cut}.json", CutTiming),
                                              self.L("03_story.json", Story), self.L("05_storyboard.json", Storyboard),
                                              self.L("05_direction.json", CreativeDirection), self.L("09_voice.json", VoiceSet),
                                              music_gain=gain))
        self.ws.save("10_audio.json", AudioSet(stems=stems))

    def _subtitles(self) -> None:
        ed = VideoEditorAgent(self.ctx)
        direction = self.L("05_direction.json", CreativeDirection)
        scale = self.manifest.get("corrections", {}).get("subtitle_scale")
        if scale:
            direction.subtitle.size_pct *= scale
        for cut in self.cuts():
            track = ed.subtitles(self.L(f"11_timing_{cut}.json", CutTiming), self.L(f"11_timeline_{cut}.json", Timeline), direction)
            self.ws.save(f"12_subtitles_{cut}.json", track)

    def _render(self) -> None:
        ed = VideoEditorAgent(self.ctx)
        outs = [ed.render(self.L(f"11_timeline_{cut}.json", Timeline), self.L(f"12_subtitles_{cut}.json", SubtitleTrack))
                for cut in self.cuts()]
        self.ws.save("13_render.json", RenderSet(outputs=outs))

    def _qa(self) -> None:
        qa = QAAgent(self.ctx)
        story, sb = self.L("03_story.json", Story), self.L("05_storyboard.json", Storyboard)
        bible, clips = self.L("06_characters.json", CharacterBible), self.L("08_animation.json", AnimationSet)
        brief = self.L("01_topic.json", TopicBrief)
        reports = []
        for out in self.L("13_render.json", RenderSet).outputs:
            target = brief.target_duration_s if out.cut == "short" else self.ctx.settings.production.default_long_duration_s
            reports.append(qa.inspect(out, self.L(f"11_timeline_{out.cut}.json", Timeline),
                                      self.L(f"12_subtitles_{out.cut}.json", SubtitleTrack), story, sb, bible, clips, target))
        self.ws.save("14_qa.json", QASet(reports=reports))

    def _export(self) -> None:
        qa = self.L("14_qa.json", QASet)
        if not qa.passed:
            raise StageFailed("export", "QA has not passed; refusing to export", "needs_human")
        ex = Exporter(self.ctx).export(self.L("03_story.json", Story), self.L("13_render.json", RenderSet),
                                       self.L("05_direction.json", CreativeDirection), self.L("06_characters.json", CharacterBible),
                                       self.formats())
        self.ws.save("16_exports.json", ex)


def start_production(ctx_factory: Callable[[str], StudioContext], instruction: str, formats: list[str] | None = None,
                     duration_s: int | None = None, age_band: str | None = None, production_id: str | None = None) -> Engine:
    pid = production_id or new_production_id()
    ctx = ctx_factory(pid)
    m = ctx.workspace.manifest()
    m.update({"instruction": instruction, "formats": formats, "duration_s": duration_s,
              "age_band": age_band or "5-8", "mode": ctx.settings.mode})
    ctx.workspace._write_manifest(m)
    with ctx.db.session() as s:
        if s.get(Production, pid) is None:
            s.add(Production(id=pid, instruction=instruction, mode=ctx.settings.mode, quality_level=ctx.settings.quality_level,
                             status="created"))
    ctx.db.audit("user", "production_created", pid, instruction=instruction)
    return Engine(ctx)
