"""Scene animator / compositor.

Renders one scene of one cut into an intermediate MP4: parallax backgrounds,
virtual camera (shot type + camera move), puppet characters performing their
actions with lip-sync from the voice envelope, particles and style finishing.
"""
from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ..schemas import CharacterBible, CreativeDirection, SceneTiming, Shot, StoryboardScene
from .background import Layers, build_layers
from .character import Pose, render_character, soft_shadow
from .color import hex_rgba, lighten
from .encoder import FrameWriter
from .textures import FramePost, ease

FONT_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"
BASE_ZOOM = {"establishing": 0.86, "wide": 1.0, "medium": 1.28, "two_shot": 1.14, "close_up": 1.85, "insert": 1.6}


@dataclass
class Envelope:
    start: float           # seconds from scene start
    values: np.ndarray     # per-frame amplitude 0..1
    fps: int
    speaker: str

    def at(self, t: float) -> float:
        i = int((t - self.start) * self.fps)
        if 0 <= i < len(self.values):
            return float(self.values[i])
        return 0.0


@dataclass
class SceneJob:
    scene: StoryboardScene
    timing: SceneTiming
    bible: CharacterBible
    direction: CreativeDirection
    width: int
    height: int
    fps: int
    out_path: Path
    culture: str = "universal"
    envelopes: list[Envelope] = field(default_factory=list)


@dataclass
class ClipResult:
    path: Path
    frames: int
    motion_energy: float
    character_hashes: dict[str, str]


def _seed(*parts) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


class Camera:
    def __init__(self, shot: Shot, layers: Layers, char_x: dict[str, float], unit: float, aspect_vertical: bool,
                 char_scale: dict[str, float] | None = None):
        self.layers = layers
        LW, LH = layers.far.size
        FW, FH = layers.frame_w, layers.frame_h
        z0 = BASE_ZOOM[shot.shot_type]
        if aspect_vertical and shot.shot_type == "close_up":
            z0 = 1.6
        cx, cy = LW / 2, LH / 2
        focus_x = char_x.get(shot.focus or "", None)
        fscale = (char_scale or {}).get(shot.focus or "", 1.0)
        if shot.shot_type in ("medium", "close_up") and focus_x is not None:
            cx = focus_x
            # aim at the head (close-up) or chest (medium), biased so faces sit above the subtitle zone
            cy = layers.ground_y - unit * fscale * (0.55 if shot.shot_type == "close_up" else 0.35)
            if aspect_vertical:
                cy += FH / z0 * 0.06
        elif shot.shot_type == "two_shot" and char_x:
            cx = sum(char_x.values()) / len(char_x)
            cy = layers.ground_y - unit * 0.4
        elif shot.shot_type == "insert" and layers.prop_anchors:
            cx, cy = next(iter(layers.prop_anchors.values()))
            cy -= unit * 0.3
        d = 0.07 * FW
        start, end = (cx, cy, z0), (cx, cy, z0)
        m = shot.camera_move
        if m == "push_in":
            start, end = (cx, cy, z0), (cx, cy, z0 * 1.18)
        elif m == "pull_out":
            start, end = (cx, cy, z0 * 1.18), (cx, cy, z0)
        elif m == "pan_left":
            start, end = (cx + d, cy, z0 * 1.05), (cx - d, cy, z0 * 1.05)
        elif m == "pan_right":
            start, end = (cx - d, cy, z0 * 1.05), (cx + d, cy, z0 * 1.05)
        elif m == "tilt_up":
            start, end = (cx, cy + 0.06 * FH, z0 * 1.05), (cx, cy - 0.04 * FH, z0 * 1.05)
        elif m == "tilt_down":
            start, end = (cx, cy - 0.05 * FH, z0 * 1.05), (cx, cy + 0.04 * FH, z0 * 1.05)
        self.start, self.end, self.move = start, end, m
        self.seed = _seed(shot.shot_id)

    def at(self, u: float, t: float, follow_x: float | None = None) -> tuple[float, float, float]:
        e = ease(u)
        cx = self.start[0] + (self.end[0] - self.start[0]) * e
        cy = self.start[1] + (self.end[1] - self.start[1]) * e
        z = self.start[2] + (self.end[2] - self.start[2]) * e
        FW, FH = self.layers.frame_w, self.layers.frame_h
        if self.move == "drift":
            cx += math.sin(t * 0.5 + self.seed) * FW * 0.015
            cy += math.cos(t * 0.37 + self.seed) * FH * 0.008
            z *= 1.0 + 0.03 * ease(u)
        elif self.move == "shake_gentle":
            cx += math.sin(t * 13 + self.seed) * FW * 0.003
            cy += math.cos(t * 17 + self.seed) * FH * 0.002
        elif self.move == "follow" and follow_x is not None:
            cx = cx * 0.4 + follow_x * 0.6
        LW, LH = self.layers.far.size
        z = max(z, max(FW / LW, FH / LH) + 1e-3)
        vw, vh = FW / z, FH / z
        cx = min(max(cx, vw / 2), LW - vw / 2)
        cy = min(max(cy, vh / 2), LH - vh / 2)
        return cx, cy, z


def _crop(layer: Image.Image, cx: float, cy: float, vw: float, vh: float, size: tuple[int, int]) -> Image.Image:
    box = (cx - vw / 2, cy - vh / 2, cx + vw / 2, cy + vh / 2)
    return layer.resize(size, Image.BILINEAR, box=box, reducing_gap=None)


ACTION_PARAMS = {"run": 2.6, "walk_across": 1.6, "walk_in": 1.6, "walk_out": 1.6}


def pose_for(action: str, emotion: str, t: float, dur: float, talk: float, seed: int) -> tuple[Pose, float]:
    """Return (pose, x offset in stage units) for an action at time t."""
    rnd = random.Random(seed)
    blink_period = 2.8 + rnd.random() * 1.6
    phase = (t + rnd.random() * 3) % blink_period
    blink = 1.0 if phase < 0.12 else 0.0
    breathe = math.sin(t * 2 * math.pi / 2.3 + seed) * 0.6
    arm_sway = math.sin(t * 2 * math.pi / 2.3 + seed) * 4
    p = dict(bob=breathe, arm_l=18 + arm_sway, arm_r=18 - arm_sway, blink=blink, emotion=emotion, mouth=talk)
    dx = 0.0
    if talk > 0.05:
        p["bob"] += talk * 0.8
        p["arm_r"] = 30 + 25 * abs(math.sin(t * 3.1 + seed))
        p["head_tilt"] = math.sin(t * 2.2) * 3
    if action in ("walk_in", "walk_out", "walk_across", "run"):
        speed = ACTION_PARAMS[action]
        if action == "walk_in":
            k = ease(min(1.0, t / max(0.8, min(1.8, dur * 0.45))))
            dx = -0.55 * (1 - k)
            moving = k < 1
        elif action == "walk_out":
            k = ease(max(0.0, (t - dur * 0.55) / max(0.6, dur * 0.45)))
            dx = 0.6 * k
            moving = 0 < k < 1
        else:
            dx = -0.18 + 0.36 * (t / max(dur, 0.1)) if action == "walk_across" else -0.35 + 0.7 * (t / max(dur, 0.1))
            moving = True
        if moving:
            p.update(leg_phase=t * speed * 2 * math.pi, stride=1.0, bob=abs(math.sin(t * speed * 2 * math.pi)) * 1.6,
                     arm_l=18 + 22 * math.sin(t * speed * 2 * math.pi), arm_r=18 - 22 * math.sin(t * speed * 2 * math.pi),
                     lean=8 if action == "run" else 3)
    elif action in ("jump", "hop", "cheer"):
        period = 1.4 if action == "jump" else (0.7 if action == "hop" else 1.0)
        u = (t % period) / period
        height = {"jump": 14, "hop": 6, "cheer": 7}[action]
        if u < 0.15:
            p.update(squash=0.15 * math.sin(u / 0.15 * math.pi))
        else:
            v = (u - 0.15) / 0.85
            p.update(bob=height * math.sin(v * math.pi), squash=-0.08 * math.sin(v * math.pi))
        if action == "cheer":
            p.update(arm_l=150 + 10 * math.sin(t * 8), arm_r=150 - 10 * math.sin(t * 8), emotion="excited" if emotion == "neutral" else emotion)
    elif action == "wave":
        p.update(arm_r=140 + 25 * math.sin(t * 9))
    elif action == "nod":
        p.update(head_tilt=6 * math.sin(t * 6), bob=p["bob"] + 0.6 * math.sin(t * 6))
    elif action == "shake_head":
        p.update(head_turn=math.sin(t * 7))
    elif action == "think":
        p.update(arm_r=135, head_tilt=-6, head_turn=-0.6)
    elif action == "sleep":
        p.update(eyes_closed=True, bob=math.sin(t * 1.3) * 1.0, emotion="sleepy", arm_l=8, arm_r=8)
    elif action == "look_around":
        p.update(head_turn=math.sin(t * 1.6) * 1.0)
    elif action == "bow":
        k = max(0.0, math.sin(t * 1.5))
        p.update(lean=18 * k)
    elif action == "dance":
        p.update(lean=6 * math.sin(t * 5), arm_l=60 + 60 * math.sin(t * 5), arm_r=60 - 60 * math.sin(t * 5),
                 bob=2 * abs(math.sin(t * 5)))
    elif action == "sit":
        p.update(sit=1.0, bob=p["bob"] - 3)
    return Pose(**p), dx


class Particles:
    def __init__(self, kind: str, w: int, h: int, seed: int):
        self.kind, self.w, self.h = kind, w, h
        rng = np.random.default_rng(seed)
        n = {"fireflies": 26, "leaves": 14, "sparkles": 22, "petals": 18, "rain": 120, "snow": 70, "bubbles": 18}.get(kind, 0)
        self.p = rng.random((n, 4))

    def draw(self, frame: Image.Image, t: float) -> None:
        if not len(self.p):
            return
        d = ImageDraw.Draw(frame, "RGBA")
        w, h = self.w, self.h
        s = h / 1920
        for i, (a, b, c, e) in enumerate(self.p):
            if self.kind == "fireflies":
                x = (a * w + math.sin(t * (0.3 + c) + i) * w * 0.05) % w
                y = (b * h * 0.7 + math.cos(t * (0.4 + e) + i) * h * 0.03)
                glow = 0.5 + 0.5 * math.sin(t * (2 + c * 3) + i)
                r = (6 + 6 * glow) * s
                d.ellipse([x - r * 2.5, y - r * 2.5, x + r * 2.5, y + r * 2.5], fill=(255, 240, 120, int(50 * glow)))
                d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 250, 180, int(120 + 120 * glow)))
            elif self.kind in ("leaves", "petals"):
                y = ((b + t * (0.04 + c * 0.05)) % 1.1 - 0.05) * h
                x = (a * w + math.sin(t * (0.8 + c) + i) * w * 0.06) % w
                col = (232, 140, 60, 220) if self.kind == "leaves" else (255, 175, 204, 230)
                r = (10 + 8 * e) * s
                ang = t * (1 + c) + i
                pts = [(x + math.cos(ang + k * math.pi / 2) * r * (1.6 if k % 2 == 0 else 0.6),
                        y + math.sin(ang + k * math.pi / 2) * r * (1.6 if k % 2 == 0 else 0.6)) for k in range(4)]
                d.polygon(pts, fill=col)
            elif self.kind == "sparkles":
                x, y = a * w, b * h * 0.75
                tw = max(0.0, math.sin(t * (2.5 + c * 2) + i * 1.3))
                r = (4 + 14 * tw) * s
                col = (255, 255, 220, int(230 * tw))
                d.line([(x - r, y), (x + r, y)], fill=col, width=max(1, int(3 * s)))
                d.line([(x, y - r), (x, y + r)], fill=col, width=max(1, int(3 * s)))
            elif self.kind == "rain":
                y = ((b + t * (1.2 + c)) % 1.0) * h
                x = a * w
                d.line([(x, y), (x - 6 * s, y + 30 * s)], fill=(200, 220, 255, 150), width=max(1, int(2 * s)))
            elif self.kind == "snow":
                y = ((b + t * (0.05 + c * 0.05)) % 1.0) * h
                x = (a * w + math.sin(t + i) * 20 * s) % w
                r = (3 + 4 * e) * s
                d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 220))
            elif self.kind == "bubbles":
                y = (1 - (b + t * (0.05 + c * 0.04)) % 1.0) * h
                x = (a * w + math.sin(t * 1.3 + i) * 25 * s) % w
                r = (8 + 14 * e) * s
                d.ellipse([x - r, y - r, x + r, y + r], outline=(255, 255, 255, 200), width=max(1, int(2 * s)))


def render_scene(job: SceneJob) -> ClipResult:
    W, H, fps = job.width, job.height, job.fps
    vertical = H > W
    direction, bible = job.direction, job.bible
    post = FramePost(direction.rendering, direction.palette, W, H, seed=_seed(job.scene.scene_id))
    step = max(1, direction.rendering.frame_step)
    boil = direction.rendering.line_boil
    shading = direction.rendering.shading
    outline_w = direction.rendering.outline_px * H / 1080 * 0.9
    hashes = {c.char_id: c.spec_hash for c in bible.characters}
    total_frames = 0
    energies: list[float] = []
    prev_small = None
    with FrameWriter(job.out_path, W, H, fps) as writer:
        for tshot in job.timing.shots:
            shot = next(s for s in job.scene.shots if s.shot_id == tshot.shot_id)
            layers = build_layers(shot.background, direction, W, H, job.culture)
            LW, LH = layers.far.size
            unit = H * (0.30 if vertical else 0.42)
            n = len(shot.actions)
            # stage layout (recomposition per aspect)
            char_world: dict[str, tuple[float, float, float]] = {}
            for i, act in enumerate(shot.actions):
                x = act.x
                depth = 1.0
                if vertical and n >= 3:
                    x = 0.5 + (x - 0.5) * 0.9
                    if i == 1:
                        depth = 0.86
                elif vertical and n == 2:
                    x = 0.5 + (x - 0.5) * 1.05
                spec = bible.get(act.char_id)
                char_world[act.char_id] = ((LW - W) / 2 + x * W, layers.ground_y - (1 - depth) * unit * 0.35,
                                           spec.proportions.get("scale", 1.0) * depth * (0.82 if vertical and n >= 3 else 1.0))
            cam = Camera(shot, layers, {k: v[0] for k, v in char_world.items()}, unit, vertical,
                         {k: v[2] for k, v in char_world.items()})
            particles = Particles(shot.background.particles if shot.background.particles != "none" else direction.particles
                                  if shot.shot_type == "establishing" else shot.background.particles, W, H, _seed(shot.shot_id))
            frames = max(1, int(round(tshot.duration * fps)))
            last = None
            for f in range(frames):
                t_local = f / fps
                t_scene = tshot.start + t_local
                if step > 1 and f % step and last is not None:
                    writer.write(last)
                    total_frames += 1
                    continue
                follow = None
                if shot.camera_move == "follow" and shot.actions:
                    follow = char_world[shot.actions[0].char_id][0]
                cx, cy, z = cam.at(t_local / max(tshot.duration, 1e-3), t_scene, follow)
                vw, vh = W / z, H / z
                # far layer parallax 0.35
                p = 0.35
                fcx = LW / 2 + (cx - LW / 2) * p
                fcy = LH / 2 + (cy - LH / 2) * p
                fz = 1 + (z - 1) * p
                frame = _crop(layers.far, fcx, fcy, W / fz, H / fz, (W, H)).convert("RGBA")
                frame.alpha_composite(_crop(layers.near, cx, cy, vw, vh, (W, H)))
                rnd = random.Random(f // step * 7919 + _seed(shot.shot_id))
                # characters, back to front (smaller depth first)
                order = sorted(shot.actions, key=lambda a: char_world[a.char_id][1])
                for act in order:
                    spec = bible.get(act.char_id)
                    talk = max((e.at(t_scene) for e in job.envelopes if e.speaker == act.char_id), default=0.0)
                    pose, dx = pose_for(act.action, act.emotion, t_local, tshot.duration, talk, _seed(act.char_id))
                    wx, wy, sc = char_world[act.char_id]
                    wx += dx * W * act.facing
                    sx = (wx - (cx - vw / 2)) * z
                    sy = (wy - (cy - vh / 2)) * z
                    h_px = unit * sc * z
                    if sx < -h_px or sx > W + h_px:
                        continue
                    sprite = render_character(spec, pose, int(h_px), direction.palette.outline, outline_w, shading, act.facing)
                    if boil:
                        sx += rnd.uniform(-1, 1) * boil * H / 1080 * 1.5
                        sy += rnd.uniform(-1, 1) * boil * H / 1080 * 1.0
                    sh = soft_shadow(int(sprite.width * 0.55))
                    frame.alpha_composite(sh, (int(sx - sh.width / 2), int(sy - sh.height / 2)))
                    feet_y = sprite.height * (0.98 / 1.08)
                    frame.alpha_composite(sprite, (int(sx - sprite.width / 2), int(sy - feet_y)))
                particles.draw(frame, t_scene)
                out = post.apply(frame, f // step)
                pw = 64 if vertical else 112  # probe keeps small 16:9 characters visible
                small = np.asarray(out.resize((pw, int(pw * H / W))).convert("L"), np.float32)
                if prev_small is not None:
                    energies.append(float(np.abs(small - prev_small).mean()))
                prev_small = small
                writer.write(out)
                last = out
                total_frames += 1
    energy = float(np.mean(energies)) * fps / (15.0 * step) if energies else 0.0  # normalised to 15 fps cadence
    return ClipResult(path=job.out_path, frames=total_frames, motion_energy=round(energy, 3), character_hashes=hashes)


def render_title_card(path: Path, title: str, subtitle: str, direction: CreativeDirection, bible: CharacterBible,
                      width: int, height: int, fps: int, duration: float, outro: bool = False) -> ClipResult:
    """Animated title / end card with the cast waving."""
    pal = direction.palette
    font_file = FONT_DIR / {"Cinzel Decorative": "CinzelDecorative-Bold.ttf"}.get(direction.title_font,
                                                                                    _font_file(direction.title_font))
    bg_top, bg_bot = hex_rgba(pal.sky_top), lighten(hex_rgba(pal.sky_bottom), 0.2)
    grad = np.linspace(0, 1, height)[:, None, None]
    base = (np.array(bg_top[:3]) + (np.array(bg_bot[:3]) - np.array(bg_top[:3])) * grad).astype(np.uint8)
    base_img = Image.fromarray(np.repeat(base, width, axis=1), "RGB").convert("RGBA")
    post = FramePost(direction.rendering, pal, width, height)
    frames = int(round(duration * fps))
    title_px = int(min(width, height) * (0.11 if len(title) < 22 else 0.08))
    font = ImageFont.truetype(str(font_file), title_px)
    sub_font = ImageFont.truetype(str(FONT_DIR / _font_file(direction.subtitle.font)), int(title_px * 0.45))
    parts = Particles("sparkles", width, height, 11)
    energies = []
    prev = None
    with FrameWriter(path, width, height, fps) as writer:
        for f in range(frames):
            t = f / fps
            zoom = 1.0 + 0.06 * (t / max(duration, 0.1))
            frame = base_img.resize((int(width * zoom), int(height * zoom)), Image.BILINEAR).crop(
                (int(width * (zoom - 1) / 2), int(height * (zoom - 1) / 2), int(width * (zoom - 1) / 2) + width,
                 int(height * (zoom - 1) / 2) + height))
            parts.draw(frame, t)
            k = min(1.0, t / 0.6)
            scale = 0.6 + 0.4 * (1 + 2.70158 * (k - 1) ** 3 + 1.70158 * (k - 1) ** 2)
            lines = _wrap(title, font, width * 0.84)
            txt = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            d = ImageDraw.Draw(txt)
            y = height * (0.22 if height > width else 0.18)
            for line in lines:
                tw = d.textlength(line, font=font)
                d.text(((width - tw) / 2, y), line, font=font, fill=hex_rgba(pal.text), stroke_width=max(2, title_px // 12),
                       stroke_fill=hex_rgba(pal.text_outline))
                y += title_px * 1.15
            if subtitle:
                for line in _wrap(subtitle, sub_font, width * 0.8):
                    tw = d.textlength(line, font=sub_font)
                    d.text(((width - tw) / 2, y + title_px * 0.3), line, font=sub_font, fill=hex_rgba(pal.text),
                           stroke_width=max(2, title_px // 20), stroke_fill=hex_rgba(pal.text_outline))
                    y += title_px * 0.6
            if scale != 1.0:
                txt = txt.resize((int(width * scale), int(height * scale)), Image.BILINEAR)
                frame.alpha_composite(txt, ((width - txt.width) // 2, (height - txt.height) // 2 - int(height * (1 - scale) * 0.1)))
            else:
                frame.alpha_composite(txt)
            cast = bible.characters[:4]
            h_px = int(height * (0.26 if height > width else 0.36))
            for i, spec in enumerate(cast):
                x = width * (i + 1) / (len(cast) + 1)
                action = ("cheer" if i % 2 == 0 else "hop") if outro else ("wave" if i % 2 == 0 else "hop")
                pose, _ = pose_for(action, "happy", t + i * 0.37, duration, 0.0, _seed(spec.char_id))
                spr = render_character(spec, pose, h_px, pal.outline, direction.rendering.outline_px * height / 1080 * 0.9,
                                       direction.rendering.shading, 1 if x < width / 2 else -1)
                frame.alpha_composite(spr, (int(x - spr.width / 2), int(height * 0.9 - spr.height)))
            out = post.apply(frame, f)
            small = np.asarray(out.resize((48, int(48 * height / width))).convert("L"), np.float32)
            if prev is not None:
                energies.append(float(np.abs(small - prev).mean()))
            prev = small
            writer.write(out)
    return ClipResult(path=path, frames=frames, motion_energy=round(float(np.mean(energies or [0])) * fps / 15.0, 3),
                      character_hashes={c.char_id: c.spec_hash for c in bible.characters})


def _font_file(name: str) -> str:
    from ..creative.library import FONTS
    return FONTS.get(name, "Andika-Bold.ttf")


def _wrap(text: str, font: ImageFont.FreeTypeFont, max_w: float) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if font.getlength(trial) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines
