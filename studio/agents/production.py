"""Media production agents: Art Director, Voice & Audio, Animation, Video Editor."""
from __future__ import annotations

import hashlib
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from ..audio import music as music_mod
from ..audio import sfx as sfx_mod
from ..audio.mixer import Placement, mixdown, write_mix
from ..audio.tts import ElevenLabsTTS, KokoroTTS, PlaceholderTTS, envelope, read_wav, write_wav
from ..render.animator import Envelope, SceneJob, render_scene, render_title_card
from ..render.encoder import run as ffmpeg
from ..render.subtitles import make_track
from ..schemas import (AnimationClip, AnimationSet, AudioSet, AudioStem, CharacterBible, CreativeDirection, CutTiming,
                       RenderOutput, RenderSet, SceneArt, SceneArtSet, SceneTiming, Story, Storyboard, SubtitleTrack,
                       TimedLine, TimedShot, Timeline, TimelineEntry, VoiceLine, VoiceSet)
from ..storage import sha256_file

if TYPE_CHECKING:
    from ..context import StudioContext

CARD_INTRO_S, CARD_OUTRO_S = 4.0, 5.0
TRANSITION_S = {"fade": 0.5, "dissolve": 0.6, "fadeblack": 0.7, "fadewhite": 0.6}


def _seed(*p) -> int:
    return int(hashlib.sha256("|".join(map(str, p)).encode()).hexdigest()[:8], 16)


def cuts_for(formats: list[str]) -> list[str]:
    out = []
    if any(f in formats for f in ("reels", "shorts")):
        out.append("short")
    if "longform" in formats:
        out.append("long")
    return out or ["short"]


# =============================================================== Voice & Audio
class VoiceAudioAgent:
    name = "voice_audio"

    def __init__(self, ctx: "StudioContext"):
        self.ctx = ctx

    def _engine(self):
        cfg = self.ctx.settings.audio
        choice = cfg.tts_provider
        if choice in ("auto", "elevenlabs") and self.ctx.settings.secrets.elevenlabs_api_key and self.ctx.settings.quality_level == "premium":
            vm = cfg.elevenlabs_voices
            if vm:
                return ElevenLabsTTS(self.ctx.settings.secrets.elevenlabs_api_key, vm)
        if choice in ("auto", "kokoro"):
            try:
                return KokoroTTS(self.ctx.settings.resolve(cfg.kokoro_model), self.ctx.settings.resolve(cfg.kokoro_voices))
            except FileNotFoundError:
                if choice == "kokoro":
                    raise
        return PlaceholderTTS()

    def voice(self, story: Story, bible: CharacterBible, direction: CreativeDirection, only: set[str] | None = None,
              existing: VoiceSet | None = None) -> VoiceSet:
        engine = self._engine()
        age_pace = {"2-4": 0.88, "5-8": 0.93, "8-10": 1.0}.get(story.age_band, 0.95)
        prev = existing.by_id() if existing else {}
        out: list[VoiceLine] = []
        tmp = self.ctx.workspace.path("audio")
        for sc in story.scenes:
            for ln in sc.lines:
                if only is not None and ln.line_id not in only and ln.line_id in prev:
                    out.append(prev[ln.line_id])
                    continue
                if ln.speaker == "narrator":
                    voice, speed, pitch = direction.narrator_voice, direction.speech_speed * age_pace, 1.0
                else:
                    spec = bible.get(ln.speaker)
                    voice, speed, pitch = spec.voice_id, spec.voice_speed * direction.speech_speed * age_pace, spec.voice_pitch
                if ln.emotion in ("excited", "surprised"):
                    speed *= 1.05
                elif ln.emotion in ("sad", "sleepy", "calm"):
                    speed *= 0.93
                speech = engine.synth(ln.text, voice, speed, pitch, tmp)
                path = self.ctx.workspace.path("audio", f"{ln.line_id}.wav")
                write_wav(path, speech.samples)
                self.ctx.record_asset(path, "voice", f"tts:{speech.provider}", speech.licence, model=speech.model,
                                      prompt_hash=hashlib.sha256(ln.text.encode()).hexdigest(),
                                      publishable=speech.publishable, cost_usd=speech.cost_usd)
                if speech.cost_usd:
                    self.ctx.charge("voice", speech.provider, ln.line_id, speech.cost_usd, len(ln.text), "chars")
                out.append(VoiceLine(line_id=ln.line_id, speaker=ln.speaker, text=ln.text, path=self.ctx.workspace.rel(path),
                                     duration_s=round(speech.duration, 3), voice_id=speech.voice, provider=speech.provider,
                                     publishable=speech.publishable))
        return VoiceSet(lines=out)

    def music_and_mix(self, cut: str, timeline_entries: list[TimelineEntry], timing: CutTiming, story: Story,
                      storyboard: Storyboard, direction: CreativeDirection, voices: VoiceSet,
                      music_gain: float = 0.32) -> tuple[AudioStem, AudioStem]:
        total = timeline_entries[-1].start + timeline_entries[-1].duration
        starts = {e.scene_id: e.start for e in timeline_entries}
        beats = {s.scene_id: s.beat for s in storyboard.scenes}
        sections = [(starts[s], beats.get(s, "setup")) for s in starts if s in beats]
        if cut == "long":
            sections = [(0.0, "hook")] + sections + [(total - CARD_OUTRO_S, "outro")]
        music = music_mod.compose(direction.music, total, sections, seed=_seed(self.ctx.production_id, cut))
        music_path = self.ctx.workspace.path("audio", f"music_{cut}.wav")
        write_wav(music_path, music)
        music_sha = self.ctx.record_asset(music_path, "music", "procedural-composer", "studio-original (generated)", model="composer-v1")

        vmap = voices.by_id()
        voice_pl, sfx_pl = [], []
        shots = {sh.shot_id: sh for sh in storyboard.shots()}
        for st in timing.scenes:
            base = starts[st.scene_id]
            for tsh in st.shots:
                for tl in tsh.lines:
                    vl = vmap[tl.line_id]
                    voice_pl.append(Placement(base + tl.start, read_wav(self.ctx.workspace.abs(vl.path))))
                shot = shots[tsh.shot_id]
                for k, cue in enumerate(shot.sfx):
                    sfx_pl.append(Placement(base + tsh.start + cue.at, sfx_mod.make(cue.name, _seed(shot.shot_id, k), direction.sfx_palette)))
            amb = sfx_mod.AMBIENCE.get(shots[st.shots[0].shot_id].background.kind) if st.shots else None
            if st.shots and shots[st.shots[0].shot_id].background.time_of_day == "night":
                amb = "crickets"
            if amb:
                loop = sfx_mod.make(amb, _seed(st.scene_id), "natural")
                t = base
                while t < base + st.duration - 0.5:
                    sfx_pl.append(Placement(t, loop[: int(min(len(loop), (base + st.duration - t) * sfx_mod.SR))], gain=0.35))
                    t += len(loop) / sfx_mod.SR
        if cut == "long":
            sfx_pl.append(Placement(0.3, sfx_mod.make("sparkle", 1, direction.sfx_palette)))
            sfx_pl.append(Placement(total - CARD_OUTRO_S + 0.3, sfx_mod.make("chime", 2, direction.sfx_palette)))
        mixed = mixdown(total, voice_pl, sfx_pl, music, music_gain=music_gain)
        mix_path = self.ctx.workspace.path("audio", f"mix_{cut}.wav")
        a = self.ctx.settings.audio
        write_mix(mix_path, mixed, a.target_lufs, a.true_peak_db)
        mix_sha = self.ctx.record_asset(mix_path, "mix", "studio-mixer", "derived (inputs recorded separately)",
                                        publishable=all(v.publishable for v in voices.lines))
        rel = self.ctx.workspace.rel
        return (AudioStem(kind="music", cut=cut, path=rel(music_path), duration_s=round(total, 3), generator="procedural-composer",
                          sha256=music_sha),
                AudioStem(kind="mix", cut=cut, path=rel(mix_path), duration_s=round(total, 3), generator="studio-mixer",
                          publishable=all(v.publishable for v in voices.lines), sha256=mix_sha))


# =============================================================== Editor: timing + timeline + subtitles + render
class VideoEditorAgent:
    name = "video_editor"

    def __init__(self, ctx: "StudioContext"):
        self.ctx = ctx

    def timing(self, cut: str, story: Story, storyboard: Storyboard, voices: VoiceSet, direction: CreativeDirection) -> CutTiming:
        vmap = voices.by_id()
        lines = {ln.line_id: ln for sc in story.scenes for ln in sc.lines}
        pace = {"slow": 1.25, "medium": 1.0, "brisk": 0.8}[direction.pacing]
        scenes_out: list[SceneTiming] = []
        sbs = storyboard.scenes_for(cut)  # type: ignore[arg-type]
        for i, sc in enumerate(sbs):
            last = i == len(sbs) - 1
            ts = 0.0 if last else TRANSITION_S.get(sc.transition_out, 0.45)
            t = 0.0
            shots_out: list[TimedShot] = []
            for j, sh in enumerate(sc.shots):
                lead = (0.25 if i == 0 else max(0.55, ts + 0.1)) if j == 0 else 0.2
                cur = lead
                tl: list[TimedLine] = []
                for lid in sh.line_ids:
                    vl = vmap[lid]
                    tl.append(TimedLine(line_id=lid, speaker=vl.speaker, text=lines[lid].text, start=round(t + cur, 3),
                                        end=round(t + cur + vl.duration_s, 3)))
                    cur += vl.duration_s + 0.28 * pace
                tail = 0.45 * pace + (ts if j == len(sc.shots) - 1 else 0.0)
                dur = max(1.6, cur + tail) if sh.line_ids else max(1.5, sh.planned_duration_s * pace)
                shots_out.append(TimedShot(shot_id=sh.shot_id, scene_id=sc.scene_id, start=round(t, 3), duration=round(dur, 3), lines=tl))
                t += dur
            scenes_out.append(SceneTiming(scene_id=sc.scene_id, duration=round(t, 3), shots=shots_out,
                                          transition_out=sc.transition_out if not last else "fade", transition_s=ts))
        return CutTiming(cut=cut, scenes=scenes_out, intro_s=CARD_INTRO_S if cut == "long" else 0.0,
                         outro_s=CARD_OUTRO_S if cut == "long" else 0.0)

    def timeline(self, cut: str, timing: CutTiming, clips: AnimationSet, mix_rel: str) -> Timeline:
        preset = self.ctx.preset_for(cut)
        by_scene = {c.scene_id: c for c in clips.clips if c.cut == cut}
        order = ([("intro", "fade", 0.5)] if cut == "long" else []) + \
                [(s.scene_id, s.transition_out, s.transition_s) for s in timing.scenes]
        if cut == "long":
            order[-1] = (order[-1][0], "fadeblack", 0.7)
            order.append(("outro", "fade", 0.0))
        entries: list[TimelineEntry] = []
        t = 0.0
        for sid, trans, ts in order:
            clip = by_scene[sid]
            dur = clip.frames / clip.fps
            entries.append(TimelineEntry(scene_id=sid, clip=clip.path, clip_sha256=clip.sha256, start=round(t, 4),
                                         duration=round(dur, 4), transition=trans, transition_s=ts))
            t += dur - ts
        total = entries[-1].start + entries[-1].duration
        return Timeline(cut=cut, entries=entries, total_s=round(total, 3), mix_path=mix_rel,
                        width=preset.width, height=preset.height, fps=preset.fps)

    def subtitle_lines(self, timing: CutTiming, timeline: Timeline) -> list[TimedLine]:
        starts = {e.scene_id: e.start for e in timeline.entries}
        out = []
        for st in timing.scenes:
            for sh in st.shots:
                for tl in sh.lines:
                    out.append(TimedLine(line_id=tl.line_id, speaker=tl.speaker, text=tl.text,
                                         start=round(starts[st.scene_id] + tl.start, 3), end=round(starts[st.scene_id] + tl.end, 3)))
        return out

    def subtitles(self, timing: CutTiming, timeline: Timeline, direction: CreativeDirection) -> SubtitleTrack:
        lines = self.subtitle_lines(timing, timeline)
        track = make_track(timeline, lines, direction.subtitle, self.ctx.workspace.path("renders"),
                           self.ctx.settings.qa.subtitle_max_lines)
        track.ass_path = self.ctx.workspace.rel(track.ass_path)
        track.srt_path = self.ctx.workspace.rel(track.srt_path)
        return track

    def render(self, timeline: Timeline, track: SubtitleTrack) -> RenderOutput:
        ws = self.ctx.workspace
        args: list[str] = []
        for e in timeline.entries:
            args += ["-i", str(ws.abs(e.clip))]
        args += ["-i", str(ws.abs(timeline.mix_path))]
        n = len(timeline.entries)
        chains, last = [], "[0:v]"
        for k in range(1, n):
            prev = timeline.entries[k - 1]
            trans = prev.transition if prev.transition_s > 0 else "fade"
            d = max(0.04, prev.transition_s)
            label = f"[v{k}]"
            chains.append(f"{last}[{k}:v]xfade=transition={trans}:duration={d:.3f}:offset={timeline.entries[k].start:.4f}{label}")
            last = label
        fontsdir = str(Path(__file__).resolve().parents[2] / "assets" / "fonts")
        ass = str(ws.abs(track.ass_path)).replace(":", r"\:")
        chains.append(f"{last}subtitles=filename='{ass}':fontsdir='{fontsdir}',format=yuv420p[vout]")
        out = ws.path("renders", f"final_{timeline.cut}.mp4")
        fast = self.ctx.preset_override is not None
        args += ["-filter_complex", ";".join(chains), "-map", "[vout]", "-map", f"{n}:a",
                 "-c:v", "libx264", "-preset", "veryfast" if fast else "medium", "-crf", "20", "-profile:v", "high",
                 "-pix_fmt", "yuv420p", "-r", str(timeline.fps), "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                 "-t", f"{timeline.total_s:.3f}", "-movflags", "+faststart", str(out)]
        ffmpeg(args)
        digest = self.ctx.record_asset(out, "render", "studio-editor", "derived (inputs recorded separately)")
        return RenderOutput(cut=timeline.cut, path=ws.rel(out), sha256=digest, duration_s=timeline.total_s,
                            width=timeline.width, height=timeline.height, fps=timeline.fps)


# =============================================================== Art Director + Animation
def _job_runner(job: SceneJob):
    return render_scene(job)


class ArtDirectorAgent:
    name = "art_director"

    def __init__(self, ctx: "StudioContext"):
        self.ctx = ctx

    def scene_art(self, cut: str, story: Story, storyboard: Storyboard, bible: CharacterBible,
                  direction: CreativeDirection, only: set[str] | None = None, existing: SceneArtSet | None = None) -> SceneArtSet:
        """Keyframe stills per shot (storyboard previews, QA vision input, i2v seeds)."""
        from ..render.animator import Camera, _crop  # local import keeps module import cheap
        from ..render.background import build_layers
        from ..render.character import Pose, render_character
        preset = self.ctx.preset_for(cut)
        W, H = preset.width, preset.height
        sw, sh_ = (540, int(540 * H / W)) if W > 540 else (W, H)
        items = [x for x in (existing.items if existing else []) if x.cut == cut and only is not None and x.scene_id not in only]
        for sc in storyboard.scenes_for(cut):  # type: ignore[arg-type]
            if only is not None and sc.scene_id not in only and any(i.scene_id == sc.scene_id for i in items):
                continue
            keyframes = {}
            for shot in sc.shots:
                layers = build_layers(shot.background, direction, W, H, story.culture)
                LW, _ = layers.far.size
                unit = H * (0.30 if H > W else 0.42)
                xs = {a.char_id: (LW - W) / 2 + a.x * W for a in shot.actions}
                cam = Camera(shot, layers, xs, unit, H > W)
                cx, cy, z = cam.at(0.5, 0.0)
                frame = _crop(layers.far, cx, cy, W / z, H / z, (W, H)).convert("RGBA")
                frame.alpha_composite(_crop(layers.near, cx, cy, W / z, H / z, (W, H)))
                for a in shot.actions:
                    spec = bible.get(a.char_id)
                    spr = render_character(spec, Pose(emotion=a.emotion, arm_l=25, arm_r=25), int(unit * z * spec.proportions.get("scale", 1)),
                                           direction.palette.outline, direction.rendering.outline_px * H / 1080 * 0.9,
                                           direction.rendering.shading, a.facing)
                    sx = (xs[a.char_id] - (cx - W / z / 2)) * z
                    sy = (layers.ground_y - (cy - H / z / 2)) * z
                    frame.alpha_composite(spr, (int(sx - spr.width / 2), int(sy - spr.height * 0.98 / 1.08)))
                path = self.ctx.workspace.path("scenes", f"{cut}_{shot.shot_id}.jpg")
                frame.convert("RGB").resize((sw, sh_)).save(path, quality=88)
                self.ctx.record_asset(path, "keyframe", "procedural-renderer", "studio-original (generated)", model="renderer-v1")
                keyframes[shot.shot_id] = self.ctx.workspace.rel(path)
            items.append(SceneArt(scene_id=sc.scene_id, cut=cut, keyframes=keyframes, generator="procedural",
                                  character_hashes={c: bible.get(c).spec_hash for sh in sc.shots for c in [a.char_id for a in sh.actions]}))
        return SceneArtSet(items=items)


class AnimationAgent:
    name = "animation"

    def __init__(self, ctx: "StudioContext"):
        self.ctx = ctx

    def animate(self, cut: str, story: Story, storyboard: Storyboard, timing: CutTiming, bible: CharacterBible,
                direction: CreativeDirection, voices: VoiceSet, only: set[str] | None = None,
                existing: AnimationSet | None = None) -> AnimationSet:
        preset = self.ctx.preset_for(cut)
        vmap = voices.by_id()
        sb = {s.scene_id: s for s in storyboard.scenes}
        keep = [c for c in (existing.clips if existing else []) if c.cut == cut and only is not None and c.scene_id not in only]
        kept_ids = {c.scene_id for c in keep}
        jobs: list[SceneJob] = []
        for st in timing.scenes:
            if st.scene_id in kept_ids:
                continue
            envs = []
            for sh in st.shots:
                for tl in sh.lines:
                    vl = vmap[tl.line_id]
                    samples = read_wav(self.ctx.workspace.abs(vl.path))
                    envs.append(Envelope(start=tl.start, values=envelope(samples, preset.fps), fps=preset.fps, speaker=tl.speaker))
            jobs.append(SceneJob(scene=sb[st.scene_id], timing=st, bible=bible, direction=direction, width=preset.width,
                                 height=preset.height, fps=preset.fps, culture=story.culture, envelopes=envs,
                                 out_path=self.ctx.workspace.path("clips", f"{cut}_{st.scene_id}.mp4")))
        workers = max(1, min(self.ctx.settings.production.render_workers, os.cpu_count() or 1, len(jobs) or 1))
        results = []
        if workers > 1 and len(jobs) > 1:
            with ProcessPoolExecutor(max_workers=workers) as ex:
                results = list(ex.map(_job_runner, jobs))
        else:
            results = [render_scene(j) for j in jobs]
        clips = list(keep)
        for job, res in zip(jobs, results):
            digest = self.ctx.record_asset(res.path, "clip", "puppet-animator", "studio-original (generated)", model="animator-v1")
            clips.append(AnimationClip(scene_id=job.scene.scene_id, cut=cut, path=self.ctx.workspace.rel(res.path), frames=res.frames,
                                       fps=preset.fps, width=preset.width, height=preset.height,
                                       duration_s=round(res.frames / preset.fps, 3), motion_energy=res.motion_energy,
                                       character_hashes=res.character_hashes, sha256=digest))
        if cut == "long" and not any(c.scene_id == "intro" for c in clips):
            for sid, title, sub, dur, outro in (("intro", story.title, "", CARD_INTRO_S, False),
                                                ("outro", "The End", story.moral, CARD_OUTRO_S, True)):
                path = self.ctx.workspace.path("clips", f"long_{sid}.mp4")
                res = render_title_card(path, title, sub, direction, bible, preset.width, preset.height, preset.fps, dur, outro)
                digest = self.ctx.record_asset(path, "clip", "title-card", "studio-original (generated)")
                clips.append(AnimationClip(scene_id=sid, cut=cut, path=self.ctx.workspace.rel(path), frames=res.frames, fps=preset.fps,
                                           width=preset.width, height=preset.height, duration_s=round(res.frames / preset.fps, 3),
                                           motion_energy=res.motion_energy, character_hashes=res.character_hashes, sha256=digest))
        order = {s.scene_id: i for i, s in enumerate(timing.scenes)}
        clips.sort(key=lambda c: (c.cut, -1 if c.scene_id == "intro" else order.get(c.scene_id, 10_000)))
        return AnimationSet(clips=clips)


def sha(path: Path) -> str:
    return sha256_file(path)


__all__ = ["ArtDirectorAgent", "AnimationAgent", "VideoEditorAgent", "VoiceAudioAgent", "cuts_for", "np"]
