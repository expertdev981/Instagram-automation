"""QA Agent: objective acceptance checks on every rendered cut.

Each failing check names the stage (and scene, when known) that must redo the
work, so the orchestrator can regenerate only what is broken.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel

from ..agents import prompts
from ..render.encoder import FFmpegError, probe, run as ffmpeg
from ..safety import scan_text
from ..schemas import (AnimationSet, CharacterBible, QACheck, QAReport, RenderOutput, Story, Storyboard, SubtitleTrack,
                       Timeline)
from ..storage import sha256_file

if TYPE_CHECKING:
    from ..context import StudioContext


class VisionVerdict(BaseModel):
    safe_for_children: bool
    characters_consistent: bool
    rendering_defects: list[str]
    notes: str = ""


def _scene_at(timeline: Timeline, t: float) -> str | None:
    for e in timeline.entries:
        if e.start <= t < e.start + e.duration:
            return e.scene_id
    return None


def media_checks(path: Path, expect_w: int, expect_h: int, fps: int, cfg) -> list[QACheck]:
    checks: list[QACheck] = []
    try:
        info = probe(path)
    except FFmpegError as e:
        return [QACheck(name="decodable", passed=False, detail=str(e)[:300], route_to="render")]
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    checks.append(QACheck(name="decodable", passed=v is not None, detail="video stream present", route_to="render"))
    if v is None:
        return checks
    num, den = (int(x) for x in v.get("r_frame_rate", "0/1").split("/"))
    real_fps = num / den if den else 0
    checks += [
        QACheck(name="resolution", passed=(v["width"], v["height"]) == (expect_w, expect_h),
                value=f"{v['width']}x{v['height']}", detail=f"expected {expect_w}x{expect_h}", route_to="render"),
        QACheck(name="aspect_ratio", passed=abs(v["width"] / v["height"] - expect_w / expect_h) < 0.01,
                value=round(v["width"] / v["height"], 4), route_to="render"),
        QACheck(name="frame_rate", passed=abs(real_fps - fps) < 0.01, value=round(real_fps, 3), detail=f"expected {fps}", route_to="render"),
        QACheck(name="video_codec", passed=v.get("codec_name") == "h264" and v.get("pix_fmt") == "yuv420p",
                value=f"{v.get('codec_name')}/{v.get('pix_fmt')}", route_to="render"),
        QACheck(name="audio_present", passed=a is not None and a.get("codec_name") == "aac" and int(a.get("sample_rate", 0)) == 48000,
                value=f"{a.get('codec_name')}/{a.get('sample_rate')}" if a else "none", route_to="audio_mix"),
        QACheck(name="container", passed=info["format"]["format_name"].startswith("mov,mp4"), value=info["format"]["format_name"], route_to="render"),
    ]
    return checks


def detect(path: Path, cfg, timeline: Timeline) -> list[QACheck]:
    checks: list[QACheck] = []
    proc = ffmpeg(["-i", str(path), "-vf", f"blackdetect=d={cfg.black_min_s}:pix_th=0.08,freezedetect=n=0.0005:d={cfg.freeze_min_s}",
                   "-af", f"silencedetect=n=-45dB:d={cfg.silence_max_s},ebur128=peak=true,astats=measure_overall=Peak_level:measure_perchannel=0",
                   "-f", "null", "-"])
    err = proc.stderr
    blacks = [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", err)]
    checks.append(QACheck(name="no_black_frames", passed=not blacks, value=len(blacks),
                          detail="; ".join(f"{a:.2f}-{b:.2f}s" for a, b in blacks[:5]) or "none",
                          route_to="animation", scene_id=_scene_at(timeline, blacks[0][0]) if blacks else None))
    freezes = [float(x) for x in re.findall(r"freeze_start: ([\d.]+)", err)]
    checks.append(QACheck(name="no_frozen_video", passed=not freezes, value=len(freezes),
                          detail=", ".join(f"{t:.2f}s" for t in freezes[:5]) or "none", route_to="animation",
                          scene_id=_scene_at(timeline, freezes[0]) if freezes else None))
    silences = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", err)]
    checks.append(QACheck(name="no_long_silence", passed=not silences, value=len(silences),
                          detail=", ".join(f"{t:.2f}s" for t in silences[:5]) or "none", route_to="audio_mix"))
    m_i = re.findall(r"I:\s+(-?[\d.]+) LUFS", err)
    m_tp = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", err)
    lufs = float(m_i[-1]) if m_i else -99.0
    tp = float(m_tp[-1]) if m_tp else 0.0
    checks.append(QACheck(name="loudness", passed=abs(lufs - (-14.0)) <= cfg.lufs_tolerance, value=lufs,
                          detail="target -14 LUFS integrated", route_to="audio_mix"))
    checks.append(QACheck(name="true_peak", passed=tp <= cfg.max_true_peak_db, value=tp, detail=f"max {cfg.max_true_peak_db} dBTP",
                          route_to="audio_mix"))
    peaks = re.findall(r"Peak level dB:\s+(-?[\d.inf]+)", err)
    pk = float(peaks[-1]) if peaks and peaks[-1] not in ("-inf", "inf") else -99.0
    checks.append(QACheck(name="no_clipping", passed=pk < -0.05, value=pk, detail="sample peak dBFS", route_to="audio_mix"))
    return checks


class QAAgent:
    name = "qa"

    def __init__(self, ctx: "StudioContext"):
        self.ctx = ctx

    def inspect(self, out: RenderOutput, timeline: Timeline, track: SubtitleTrack, story: Story, storyboard: Storyboard,
                bible: CharacterBible, clips: AnimationSet, target_s: float | None) -> QAReport:
        cfg = self.ctx.settings.qa
        path = self.ctx.workspace.abs(out.path)
        checks = media_checks(path, timeline.width, timeline.height, timeline.fps, cfg)
        if checks and checks[0].passed:
            checks += detect(path, cfg, timeline)
            info = probe(path)
            dur = float(info["format"]["duration"])
            checks.append(QACheck(name="duration_matches_timeline", passed=abs(dur - timeline.total_s) <= 0.25, value=round(dur, 2),
                                  detail=f"timeline {timeline.total_s:.2f}s", route_to="render"))
            if timeline.cut == "short":
                cap = self.ctx.settings.production.short_max_duration_s
                checks.append(QACheck(name="platform_duration", passed=dur <= cap, value=round(dur, 2), detail=f"cap {cap}s",
                                      route_to="story"))
            if target_s:
                ok = abs(dur - target_s) / target_s <= max(cfg.duration_tolerance, 0.35 if timeline.cut == "long" else 0.25)
                checks.append(QACheck(name="target_duration", passed=ok, value=round(dur, 2), detail=f"target {target_s}s",
                                      severity="critical" if story.generator != "offline-template" else "warning", route_to="story"))
        # scene completeness / order
        expected = [s.scene_id for s in storyboard.scenes_for(timeline.cut)]  # type: ignore[arg-type]
        got = [e.scene_id for e in timeline.entries if e.scene_id not in ("intro", "outro")]
        checks.append(QACheck(name="all_scenes_present", passed=got == expected, value=len(got),
                              detail=f"expected {len(expected)} scenes in order", route_to="edit"))
        # motion (avoid static slideshows)
        for c in clips.clips:
            if c.cut != timeline.cut:
                continue
            static_ok = any(sh.static_ok for s in storyboard.scenes if s.scene_id == c.scene_id for sh in s.shots)
            if c.motion_energy < 0.15 and not static_ok:
                checks.append(QACheck(name="motion", passed=False, value=c.motion_energy, scene_id=c.scene_id,
                                      detail="scene is nearly static", route_to="animation"))
        if not any(ch.name == "motion" for ch in checks):
            checks.append(QACheck(name="motion", passed=True, detail="all scenes animated"))
        # character consistency: every clip rendered with the locked bible specs
        bad = [(c.scene_id, cid) for c in clips.clips if c.cut == timeline.cut for cid, h in c.character_hashes.items()
               if bible.hashes.get(cid) != h]
        checks.append(QACheck(name="character_consistency", passed=not bad, value=len(bad),
                              detail=", ".join(f"{s}:{c}" for s, c in bad[:5]) or "spec hashes match bible",
                              route_to="animation", scene_id=bad[0][0] if bad else None))
        # subtitles
        overflow = [c for c in track.cues if not c.fits]
        fast = [c for c in track.cues if len(c.text) / max(0.1, c.end - c.start) > cfg.subtitle_max_cps]
        short = [c for c in track.cues if c.end - c.start < 0.7]
        checks.append(QACheck(name="subtitle_fit", passed=not overflow, value=len(overflow), route_to="subtitles",
                              detail="; ".join(c.text[:30] for c in overflow[:3]) or "all cues fit safe area"))
        checks.append(QACheck(name="subtitle_reading_speed", passed=not fast, value=len(fast), severity="warning",
                              detail=f"> {cfg.subtitle_max_cps} chars/s", route_to="subtitles"))
        checks.append(QACheck(name="subtitle_min_duration", passed=not short, value=len(short), severity="warning",
                              route_to="subtitles"))
        spoken = {ln.line_id for s in story.scenes_for(timeline.cut) for ln in s.lines}  # type: ignore[arg-type]
        cue_text = " ".join(c.text for c in track.cues)
        missing = [ln.text for s in story.scenes_for(timeline.cut) for ln in s.lines  # type: ignore[arg-type]
                   if ln.text.split()[0] not in cue_text]
        checks.append(QACheck(name="subtitle_coverage", passed=not missing and len(spoken) > 0, value=len(spoken),
                              detail="every spoken line has a cue" if not missing else f"missing: {missing[:2]}", route_to="subtitles"))
        # safety (text)
        findings = [f for s in story.scenes_for(timeline.cut) for ln in s.lines for f in scan_text(ln.text)]  # type: ignore[arg-type]
        findings += scan_text(story.title)
        crit = [f for f in findings if f.severity == "critical"]
        checks.append(QACheck(name="content_safety_text", passed=not crit, value=len(crit),
                              detail="; ".join(f.message for f in crit[:3]) or "clean", route_to="story"))
        # provenance
        prov = self.ctx.provenance()
        recorded = {p.sha256 for p in prov}
        unrecorded = [c.scene_id for c in clips.clips if c.cut == timeline.cut and c.sha256 and c.sha256 not in recorded]
        no_licence = [p.path for p in prov if not p.licence]
        checks.append(QACheck(name="provenance_complete", passed=not unrecorded and not no_licence,
                              value=len(prov), detail=f"{len(prov)} assets recorded", route_to="animation"))
        nonpub = sorted({p.kind + ":" + p.generator for p in prov if not p.publishable})
        checks.append(QACheck(name="assets_publishable", passed=not nonpub, severity="warning",
                              detail=", ".join(nonpub) or "all assets cleared for publishing", route_to="voice"))
        # file hash binding
        actual = sha256_file(path)
        checks.append(QACheck(name="file_integrity", passed=actual == out.sha256, detail="sha256 matches render record", route_to="render"))
        checks += self._asr_check(path, story, timeline)
        checks += self._vision_check(timeline, bible)
        passed = not any(not c.passed and c.severity == "critical" for c in checks)
        return QAReport(cut=timeline.cut, file_sha256=actual, passed=passed, checks=checks)

    def _asr_check(self, path: Path, story: Story, timeline: Timeline) -> list[QACheck]:
        try:
            from faster_whisper import WhisperModel  # optional extra
        except ImportError:
            return [QACheck(name="speech_matches_script", passed=True, severity="info",
                            detail="skipped (install extra 'qa' for faster-whisper)")]
        voice_providers = {p.generator for p in self.ctx.provenance() if p.kind == "voice"}
        if voice_providers == {"tts:placeholder"}:
            return [QACheck(name="speech_matches_script", passed=True, severity="info", detail="skipped (placeholder voice)")]
        model = WhisperModel("base.en", device="cpu", compute_type="int8")
        segments, _ = model.transcribe(str(path), language="en", vad_filter=True)
        heard = re.findall(r"[a-z']+", " ".join(s.text for s in segments).lower())
        ref = re.findall(r"[a-z']+", " ".join(ln.text for s in story.scenes_for(timeline.cut) for ln in s.lines).lower())  # type: ignore[arg-type]
        wer = _wer(ref, heard)
        return [QACheck(name="speech_matches_script", passed=wer <= self.ctx.settings.qa.max_wer, value=round(wer, 3),
                        detail="word error rate vs script", route_to="voice")]

    def _vision_check(self, timeline: Timeline, bible: CharacterBible) -> list[QACheck]:
        if self.ctx.llm.name == "offline":
            return [QACheck(name="vision_review", passed=True, severity="info", detail="skipped (offline tier)")]
        frames = []
        tmp = self.ctx.workspace.path("renders", f"qa_{timeline.cut}")
        tmp.mkdir(exist_ok=True)
        path = self.ctx.workspace.abs(f"renders/final_{timeline.cut}.mp4")
        for k, e in enumerate(timeline.entries[:8]):
            f = tmp / f"f{k}.jpg"
            ffmpeg(["-ss", f"{e.start + e.duration / 2:.2f}", "-i", str(path), "-frames:v", "1", "-vf", "scale=512:-2", str(f)])
            frames.append(f)
        sheets = [self.ctx.workspace.abs(p) for p in bible.reference_sheets.values()][:3]
        verdict = self.ctx.llm.structured(
            agent="qa_vision", stage="qa", system=prompts.QA_VISION, schema=VisionVerdict, images=sheets + frames,
            prompt=f"The first {len(sheets)} images are character reference sheets; the rest are frames from the video. "
                   f"Characters: {json.dumps({c.char_id: c.prompt for c in bible.characters})}",
            offline=lambda: VisionVerdict(safe_for_children=True, characters_consistent=True, rendering_defects=[]))
        return [QACheck(name="vision_safety", passed=verdict.safe_for_children, detail=verdict.notes[:300], route_to="scene_art"),
                QACheck(name="vision_consistency", passed=verdict.characters_consistent, severity="warning",
                        detail=verdict.notes[:300], route_to="animation"),
                QACheck(name="vision_defects", passed=not verdict.rendering_defects, severity="warning",
                        detail="; ".join(verdict.rendering_defects)[:300], route_to="animation")]


def _wer(ref: list[str], hyp: list[str]) -> float:
    if not ref:
        return 0.0
    d = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, d[0] = d[0], i
        for j, h in enumerate(hyp, 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r != h))
            prev, d[j] = d[j], cur
    return d[len(hyp)] / len(ref)
