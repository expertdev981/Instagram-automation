"""Procedural environments drawn from the creative palette.

Produces two oversized RGBA layer groups for parallax: ``far`` (sky, celestial
bodies, distant hills) and ``near`` (midground scenery, ground, props,
foreground). The camera crops/zooms each group with a different parallax
factor. Layers are cached per (background spec, palette, style, size).
"""
from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from ..schemas import BackgroundSpec, CreativeDirection
from .color import darken, hex_rgba, lighten, mix
from .textures import apply_texture_static

MARGIN = 1.4  # layers are this much larger than the frame


@dataclass
class Layers:
    far: Image.Image
    near: Image.Image
    ground_y: float          # world y (pixels in layer space) of the ground line
    frame_w: int
    frame_h: int
    prop_anchors: dict[str, tuple[float, float]]


TIME_TINT = {"dawn": ("#FFB4A2", 0.25), "day": ("#FFFFFF", 0.0), "sunset": ("#FF7F50", 0.28), "night": ("#1B2A5A", 0.5)}


def ground_fraction(frame_w: int, frame_h: int) -> float:
    return 0.66 if frame_h > frame_w else 0.84


def _rng(*parts) -> random.Random:
    return random.Random(int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12], 16))


def _vgrad(w: int, h: int, top, bottom) -> Image.Image:
    t = np.linspace(0, 1, h)[:, None]
    a, b = np.array(top[:3], float), np.array(bottom[:3], float)
    rows = (a + (b - a) * t[..., None]).astype(np.uint8)  # (h,1,3)
    arr = np.repeat(rows, w, axis=1)
    alpha = np.full((h, w, 1), 255, np.uint8)
    return Image.fromarray(np.concatenate([arr, alpha], axis=2), "RGBA")


def _tint(c, tod):
    col, t = TIME_TINT[tod]
    return mix(c, hex_rgba(col), t)


def _hills(d: ImageDraw.ImageDraw, w, h, base_y, amp, color, rng, n=3):
    ph = [rng.uniform(0, 6.28) for _ in range(n)]
    fr = [rng.uniform(0.6, 2.2) for _ in range(n)]
    pts = [(0, h)]
    for x in range(0, w + 8, 8):
        y = base_y - sum(amp / (i + 1) * (0.5 + 0.5 * math.sin(x / w * 6.28 * fr[i] + ph[i])) for i in range(n))
        pts.append((x, y))
    pts.append((w, h))
    d.polygon(pts, fill=color)


def _tree(d, x, y, s, trunk, foliage, rng, kind="round", outline=None, ow=0):
    tw = s * 0.16
    d.rectangle([x - tw, y - s * 0.9, x + tw, y], fill=trunk, outline=outline, width=ow)
    if kind == "pine":
        for k in range(3):
            yy = y - s * (0.55 + 0.32 * k)
            ww = s * (0.62 - 0.14 * k)
            d.polygon([(x - ww, yy), (x + ww, yy), (x, yy - s * 0.55)], fill=foliage[k % len(foliage)], outline=outline, width=ow)
        return
    if kind == "palm":
        for k in range(6):
            a = math.radians(-160 + k * 28)
            d.line([(x, y - s), (x + math.cos(a) * s * 0.7, y - s + math.sin(a) * s * 0.45 + s * 0.15)], fill=foliage[k % len(foliage)], width=int(s * 0.12))
        return
    for k in range(4):
        cx = x + rng.uniform(-0.35, 0.35) * s
        cy = y - s * (1.0 + rng.uniform(-0.15, 0.25))
        r = s * rng.uniform(0.38, 0.55)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=foliage[k % len(foliage)], outline=outline, width=ow)


def _cloud(d, x, y, s, col):
    for dx, dy, r in ((0, 0, 0.5), (0.45, 0.1, 0.38), (-0.45, 0.12, 0.36), (0.2, -0.25, 0.4)):
        d.ellipse([x + (dx - r) * s, y + (dy - r) * s, x + (dx + r) * s, y + (dy + r) * s], fill=col)


def _hut(d, x, y, s, wall, roof, outline, ow, indian: bool):
    d.rectangle([x - s * 0.5, y - s * 0.6, x + s * 0.5, y], fill=wall, outline=outline, width=ow)
    if indian:
        d.polygon([(x - s * 0.65, y - s * 0.55), (x, y - s * 1.05), (x + s * 0.65, y - s * 0.55)], fill=roof, outline=outline, width=ow)
        for k in range(5):
            d.line([(x - s * 0.5 + k * s * 0.25, y - s * 0.6), (x - s * 0.5 + k * s * 0.25 + s * 0.05, y - s * 0.95)], fill=darken(roof, 0.2), width=max(1, ow))
    else:
        d.polygon([(x - s * 0.62, y - s * 0.58), (x, y - s * 1.0), (x + s * 0.62, y - s * 0.58)], fill=roof, outline=outline, width=ow)
    d.rounded_rectangle([x - s * 0.12, y - s * 0.38, x + s * 0.12, y], radius=s * 0.1, fill=darken(wall, 0.35))
    d.rectangle([x + s * 0.22, y - s * 0.45, x + s * 0.4, y - s * 0.3], fill=hex_rgba("#FFE8A3"), outline=outline, width=max(1, ow // 2))


def _flower(d, x, y, s, petal, center):
    for k in range(5):
        a = 2 * math.pi * k / 5
        d.ellipse([x + math.cos(a) * s - s * 0.7, y + math.sin(a) * s - s * 0.7, x + math.cos(a) * s + s * 0.7, y + math.sin(a) * s + s * 0.7], fill=petal)
    d.ellipse([x - s * 0.6, y - s * 0.6, x + s * 0.6, y + s * 0.6], fill=center)


def draw_prop(d: ImageDraw.ImageDraw, name: str, x: float, y: float, s: float, pal, outline, ow, rng, tod: str):
    """Draw a story prop with its base at (x, y); s = character-height units."""
    acc = [hex_rgba(a) for a in pal.accents]
    if name in ("pot", "matka"):
        body = hex_rgba("#C8693C") if name == "matka" else acc[2]
        d.ellipse([x - s * 0.22, y - s * 0.34, x + s * 0.22, y], fill=body, outline=outline, width=ow)
        d.rectangle([x - s * 0.1, y - s * 0.42, x + s * 0.1, y - s * 0.3], fill=darken(body, 0.15), outline=outline, width=ow)
        d.arc([x - s * 0.18, y - s * 0.26, x + s * 0.18, y - s * 0.08], 0, 180, fill=acc[1], width=max(2, int(s * 0.03)))
    elif name == "kite":
        kx, ky = x + s * 0.3, y - s * 1.6
        d.polygon([(kx, ky - s * 0.25), (kx + s * 0.18, ky), (kx, ky + s * 0.3), (kx - s * 0.18, ky)], fill=acc[0], outline=outline, width=ow)
        d.line([(kx, ky + s * 0.3), (kx - s * 0.1, ky + s * 0.6), (kx + s * 0.05, ky + s * 0.85)], fill=acc[1], width=max(2, int(s * 0.02)))
    elif name == "basket" or name in ("berries", "mango", "picnic"):
        d.chord([x - s * 0.3, y - s * 0.3, x + s * 0.3, y + s * 0.05], 0, 180, fill=hex_rgba("#B07A3C"), outline=outline, width=ow)
        fruit = hex_rgba("#F4A300") if name == "mango" else hex_rgba("#C1121F")
        for k in range(5):
            fx = x - s * 0.2 + k * s * 0.1
            d.ellipse([fx - s * 0.06, y - s * 0.2, fx + s * 0.06, y - s * 0.08], fill=fruit, outline=outline, width=max(1, ow // 2))
        d.rectangle([x - s * 0.3, y - s * 0.14, x + s * 0.3, y], fill=hex_rgba("#C68B4C"), outline=outline, width=ow)
    elif name == "log":
        d.rounded_rectangle([x - s * 0.9, y - s * 0.32, x + s * 0.9, y], radius=s * 0.16, fill=hex_rgba("#8B5A2B"), outline=outline, width=ow)
        d.ellipse([x + s * 0.75, y - s * 0.32, x + s * 1.0, y], fill=hex_rgba("#D9A066"), outline=outline, width=ow)
    elif name in ("lantern", "diya"):
        glow = Image.new("RGBA", (int(s), int(s)), (0, 0, 0, 0))
        col = hex_rgba("#FFC94D")
        if name == "diya":
            d.chord([x - s * 0.14, y - s * 0.12, x + s * 0.14, y + s * 0.04], 0, 180, fill=hex_rgba("#C8693C"), outline=outline, width=ow)
            d.ellipse([x - s * 0.04, y - s * 0.24, x + s * 0.04, y - s * 0.08], fill=col)
        else:
            d.rectangle([x - s * 0.1, y - s * 0.3, x + s * 0.1, y], fill=col, outline=outline, width=ow)
            d.line([(x, y - s * 0.3), (x, y - s * 0.4)], fill=outline, width=max(1, ow))
        del glow
    elif name in ("flower", "sunflower", "marigold", "sprout", "seed"):
        d.ellipse([x - s * 0.2, y - s * 0.06, x + s * 0.2, y + s * 0.04], fill=hex_rgba("#6B4226"))
        if name == "seed":
            return
        stem_h = s * (0.25 if name == "sprout" else 0.9)
        d.line([(x, y - s * 0.02), (x, y - stem_h)], fill=hex_rgba("#3E8E41"), width=max(2, int(s * 0.04)))
        d.ellipse([x, y - stem_h * 0.6, x + s * 0.12, y - stem_h * 0.45], fill=hex_rgba("#5DB85F"))
        if name != "sprout":
            petal = hex_rgba("#FFC300") if name in ("sunflower", "marigold") else acc[0]
            _flower(d, x, y - stem_h, s * 0.07, petal, hex_rgba("#7A4A1E") if name == "sunflower" else acc[1])
    elif name == "ball":
        d.ellipse([x - s * 0.1, y - s * 0.2, x + s * 0.1, y], fill=acc[0], outline=outline, width=ow)
        d.arc([x - s * 0.1, y - s * 0.2, x + s * 0.1, y], 200, 340, fill=hex_rgba("#FFFFFF"), width=max(2, int(s * 0.02)))
    elif name == "bridge":
        d.line([(x - s * 1.6, y - s * 0.05), (x, y + s * 0.08), (x + s * 1.6, y - s * 0.05)], fill=hex_rgba("#8B5A2B"), width=max(3, int(s * 0.08)), joint="curve")
        for k in range(-7, 8):
            px = x + k * s * 0.2
            d.line([(px, y - s * 0.02 + abs(k) * -0.005 * s), (px, y - s * 0.35)], fill=hex_rgba("#6B4226"), width=max(2, int(s * 0.025)))
        d.line([(x - s * 1.6, y - s * 0.38), (x, y - s * 0.28), (x + s * 1.6, y - s * 0.38)], fill=hex_rgba("#C9A27E"), width=max(2, int(s * 0.03)), joint="curve")
    elif name == "tree":
        _tree(d, x, y, s * 1.4, hex_rgba("#7A4A1E"), [hex_rgba(c) for c in pal.foliage], rng, outline=outline, ow=ow)
    elif name == "stick":
        d.line([(x - s * 0.4, y - s * 0.02), (x + s * 0.4, y - s * 0.12)], fill=hex_rgba("#7A4A1E"), width=max(3, int(s * 0.05)))
    elif name in ("stars", "fireflies"):
        for _ in range(8):
            sx, sy = x + rng.uniform(-s, s), y - rng.uniform(s * 0.4, s * 1.6)
            d.ellipse([sx - s * 0.02, sy - s * 0.02, sx + s * 0.02, sy + s * 0.02], fill=hex_rgba("#FFF4A3"))


@lru_cache(maxsize=48)
def _build_cached(bg_json: str, dir_json: str, frame_w: int, frame_h: int, culture: str) -> Layers:
    bg = BackgroundSpec.model_validate_json(bg_json)
    direction = CreativeDirection.model_validate_json(dir_json)
    return _build(bg, direction, frame_w, frame_h, culture)


def build_layers(bg: BackgroundSpec, direction: CreativeDirection, frame_w: int, frame_h: int, culture: str = "universal") -> Layers:
    return _build_cached(bg.model_dump_json(), direction.model_dump_json(), frame_w, frame_h, culture)


def _build(bg: BackgroundSpec, direction: CreativeDirection, frame_w: int, frame_h: int, culture: str) -> Layers:
    pal = direction.palette
    LW, LH = int(frame_w * MARGIN), int(frame_h * MARGIN)
    rng = _rng(bg.model_dump_json(), pal.name, LW, LH)
    tod = bg.time_of_day
    outline = hex_rgba(pal.outline) if direction.rendering.outline_px > 0 else None
    ow = max(0, int(round(direction.rendering.outline_px * frame_h / 1920 * 1.2))) if outline else 0
    gfrac = ground_fraction(frame_w, frame_h)
    ground_y = (LH - frame_h) / 2 + gfrac * frame_h
    unit = frame_h * (0.30 if frame_h > frame_w else 0.42)  # nominal character height in px
    tree_u = min(unit, frame_w * 0.30)  # keeps scenery in proportion on narrow 9:16 frames
    T = lambda c: _tint(hex_rgba(c) if isinstance(c, str) else c, tod)  # noqa: E731

    # ---------------- far group: sky + celestial + distant hills
    if bg.kind == "house":
        far = _vgrad(LW, LH, T(lighten(hex_rgba(pal.accents[3]), 0.55)), T(lighten(hex_rgba(pal.accents[3]), 0.35)))
    else:
        top, bot = hex_rgba(pal.sky_top), hex_rgba(pal.sky_bottom)
        if tod == "night":
            top, bot = hex_rgba("#0B1D51"), hex_rgba("#3A5BA0")
        elif tod == "sunset":
            top, bot = mix(top, hex_rgba("#6A4C93"), 0.45), mix(bot, hex_rgba("#FF9F68"), 0.6)
        elif tod == "dawn":
            top, bot = mix(top, hex_rgba("#A2D2FF"), 0.3), mix(bot, hex_rgba("#FFC8DD"), 0.5)
        far = _vgrad(LW, LH, top, bot)
    fd = ImageDraw.Draw(far)
    if bg.kind != "house":
        if tod == "night":
            for _ in range(140):
                sx, sy, r = rng.uniform(0, LW), rng.uniform(0, ground_y * 0.75), rng.uniform(1, 3.2) * frame_h / 1920
                fd.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 250, 220, rng.randint(150, 255)))
            mx, my, mr = LW * 0.72, LH * 0.2, frame_h * 0.055
            fd.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=hex_rgba("#FFF6D5"))
            fd.ellipse([mx - mr * 0.6, my - mr * 1.05, mx + mr * 1.3, my + mr * 0.7], fill=top)
        else:
            sx, sy, sr = LW * (0.22 if tod != "sunset" else 0.5), LH * (0.2 if tod == "day" else 0.42), frame_h * 0.05
            sun = hex_rgba("#FFE066") if tod == "day" else hex_rgba("#FFB347")
            fd.ellipse([sx - sr * 1.6, sy - sr * 1.6, sx + sr * 1.6, sy + sr * 1.6], fill=sun[:3] + (70,))
            fd.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=sun)
            for _ in range(5):
                _cloud(fd, rng.uniform(0, LW), rng.uniform(LH * 0.08, ground_y * 0.5), frame_h * rng.uniform(0.05, 0.09),
                       (255, 255, 255, 215) if tod == "day" else (255, 220, 200, 200))
        hill_col = mix(T(pal.foliage[0]), top, 0.55)
        if bg.kind in ("mountain", "night_sky"):
            pts = [(0, ground_y)]
            for k in range(7):
                pts += [(LW * (k + 0.5) / 7, ground_y - frame_h * rng.uniform(0.18, 0.34)), (LW * (k + 1) / 7, ground_y - frame_h * 0.05)]
            fd.polygon(pts + [(LW, LH), (0, LH)], fill=mix(hex_rgba("#7D8FB3"), top, 0.4))
            for x, y in pts[1::2]:
                fd.polygon([(x - frame_h * 0.04, y + frame_h * 0.05), (x, y), (x + frame_h * 0.04, y + frame_h * 0.05)], fill=(255, 255, 255, 230))
        elif bg.kind == "desert":
            _hills(fd, LW, LH, ground_y - frame_h * 0.03, frame_h * 0.1, mix(T("#E9C46A"), top, 0.4), rng)
        elif bg.kind == "beach":
            fd.rectangle([0, ground_y - frame_h * 0.12, LW, LH], fill=T("#48CAE4"))
        else:
            _hills(fd, LW, LH, ground_y - frame_h * 0.06, frame_h * 0.12, hill_col, rng)
    far = apply_texture_static(far, direction.rendering, seed=rng.randint(0, 1 << 30))

    # ---------------- near group
    near = Image.new("RGBA", (LW, LH), (0, 0, 0, 0))
    nd = ImageDraw.Draw(near)
    ground_c, ground_d = T(pal.ground), T(pal.ground_dark)
    foliage = [T(c) for c in pal.foliage]
    trunk = T("#7A4A1E")
    indian = culture == "indian"
    kind = bg.kind
    if kind == "house":
        nd.rectangle([0, ground_y - frame_h * 0.02, LW, LH], fill=T("#C9A27E"))
        for k in range(0, LW, int(frame_h * 0.06)):
            nd.line([(k, ground_y), (k + frame_h * 0.04, LH)], fill=T("#B08A62"), width=max(1, ow))
        wx = LW * 0.62
        nd.rounded_rectangle([wx, ground_y - frame_h * 0.5, wx + frame_h * 0.18, ground_y - frame_h * 0.28], radius=frame_h * 0.02,
                             fill=hex_rgba(pal.sky_top) if tod != "night" else hex_rgba("#1B2A5A"), outline=outline or hex_rgba("#5A4030"), width=max(2, ow))
        nd.line([(wx + frame_h * 0.09, ground_y - frame_h * 0.5), (wx + frame_h * 0.09, ground_y - frame_h * 0.28)], fill=outline or hex_rgba("#5A4030"), width=max(2, ow))
        nd.ellipse([LW * 0.3, ground_y + frame_h * 0.02, LW * 0.7, ground_y + frame_h * 0.12], fill=T(pal.accents[0]))
        if indian:
            for k in range(8):
                a = 2 * math.pi * k / 8
                cx, cy = LW * 0.5 + math.cos(a) * frame_h * 0.06, ground_y + frame_h * 0.07 + math.sin(a) * frame_h * 0.02
                nd.ellipse([cx - frame_h * 0.012, cy - frame_h * 0.008, cx + frame_h * 0.012, cy + frame_h * 0.008], fill=T(pal.accents[1]))
    else:
        if kind == "river" or kind == "beach":
            water_top = ground_y + frame_h * (0.05 if kind == "river" else -0.06)
            nd.rectangle([0, ground_y - frame_h * 0.01, LW, LH], fill=ground_c if kind != "beach" else T("#F2D7A6"))
            if kind == "river":
                nd.rectangle([0, water_top, LW, water_top + frame_h * 0.09], fill=T("#4FB3E8"))
                for _ in range(30):
                    x0, y0 = rng.uniform(0, LW), rng.uniform(water_top, water_top + frame_h * 0.09)
                    nd.line([(x0, y0), (x0 + frame_h * 0.03, y0)], fill=(255, 255, 255, 160), width=max(2, int(frame_h * 0.003)))
        elif kind == "desert":
            nd.rectangle([0, ground_y - frame_h * 0.01, LW, LH], fill=T("#E9C46A"))
        else:
            nd.rectangle([0, ground_y - frame_h * 0.01, LW, LH], fill=ground_c)
            nd.rectangle([0, ground_y + frame_h * 0.18, LW, LH], fill=ground_d)
        back_y = ground_y - frame_h * 0.005
        if kind in ("forest", "jungle"):
            for k in range(14):
                x = rng.uniform(0, LW)
                _tree(nd, x, back_y - rng.uniform(0, unit * 0.08), tree_u * rng.uniform(0.9, 1.5), trunk, foliage, rng,
                      kind="palm" if kind == "jungle" and rng.random() < 0.4 else ("pine" if rng.random() < 0.3 and not indian else "round"),
                      outline=outline, ow=ow)
        elif kind in ("village", "farm"):
            for k in range(5):
                _tree(nd, rng.uniform(0, LW), back_y - unit * 0.12, tree_u * rng.uniform(0.8, 1.1), trunk, foliage, rng, outline=outline, ow=ow)
            for k in range(4):
                x = LW * (0.12 + 0.25 * k) + rng.uniform(-0.05, 0.05) * LW
                _hut(nd, x, back_y, unit * rng.uniform(0.75, 1.0), T("#E8C9A0" if indian else "#F4E1C1"),
                     T("#C08A3E" if indian else pal.accents[0]), outline, ow, indian)
            if kind == "farm":
                for k in range(0, LW, int(unit * 0.25)):
                    nd.line([(k, back_y - unit * 0.18), (k, back_y)], fill=T("#8B5A2B"), width=max(2, ow * 2))
                nd.line([(0, back_y - unit * 0.14), (LW, back_y - unit * 0.14)], fill=T("#8B5A2B"), width=max(2, ow * 2))
        elif kind == "garden":
            for k in range(0, LW, int(unit * 0.12)):
                nd.rounded_rectangle([k, back_y - unit * 0.3, k + unit * 0.08, back_y], radius=unit * 0.03, fill=T("#FFFFFF"), outline=outline, width=max(1, ow // 2))
            for k in range(3):
                _tree(nd, rng.uniform(0, LW), back_y, tree_u * 1.1, trunk, foliage, rng, outline=outline, ow=ow)
        elif kind == "palace":
            px, pw = LW * 0.5, unit * 2.4
            nd.rectangle([px - pw, back_y - unit * 1.0, px + pw, back_y], fill=T("#F6E7CB"), outline=outline, width=ow)
            for k in (-1, 0, 1):
                cx = px + k * pw * 0.65
                nd.ellipse([cx - unit * 0.35, back_y - unit * 1.6, cx + unit * 0.35, back_y - unit * 0.9], fill=T(pal.accents[0]), outline=outline, width=ow)
                nd.chord([cx - unit * 0.2, back_y - unit * 0.55, cx + unit * 0.2, back_y + unit * 0.1], 180, 360, fill=darken(T("#F6E7CB"), 0.3))
        elif kind == "school":
            nd.rectangle([LW * 0.3, back_y - unit * 1.1, LW * 0.7, back_y], fill=T("#F4A261"), outline=outline, width=ow)
            for k in range(4):
                x = LW * 0.33 + k * LW * 0.095
                nd.rectangle([x, back_y - unit * 0.85, x + LW * 0.05, back_y - unit * 0.55], fill=T("#BDE0FE"), outline=outline, width=ow)
        elif kind in ("meadow", "night_sky", "mountain", "river"):
            for k in range(4):
                _tree(nd, rng.choice([rng.uniform(0, LW * 0.3), rng.uniform(LW * 0.7, LW)]), back_y, tree_u * rng.uniform(0.9, 1.3),
                      trunk, foliage, rng, outline=outline, ow=ow)
        elif kind == "beach":
            for k in range(2):
                _tree(nd, rng.uniform(0, LW), back_y + unit * 0.1, tree_u * 1.3, trunk, foliage, rng, kind="palm")
        elif kind == "desert":
            for k in range(3):
                cx = rng.uniform(0, LW)
                nd.rounded_rectangle([cx - unit * 0.08, back_y - unit * 0.6, cx + unit * 0.08, back_y], radius=unit * 0.08, fill=T("#5E8C31"), outline=outline, width=ow)
        # flowers & tufts on the ground
        for _ in range(40 if kind not in ("desert", "beach", "house") else 6):
            x, y = rng.uniform(0, LW), rng.uniform(ground_y + frame_h * 0.01, ground_y + frame_h * 0.3)
            if rng.random() < 0.5:
                _flower(nd, x, y, frame_h * 0.004, T(rng.choice(pal.accents)), T("#FFE066"))
            else:
                nd.line([(x, y), (x - frame_h * 0.006, y - frame_h * 0.015)], fill=darken(ground_c, 0.25), width=max(1, int(frame_h * 0.002)))
                nd.line([(x, y), (x + frame_h * 0.006, y - frame_h * 0.016)], fill=darken(ground_c, 0.25), width=max(1, int(frame_h * 0.002)))

    # props near the stage
    anchors: dict[str, tuple[float, float]] = {}
    slots = [0.16, 0.84, 0.08, 0.92]
    for i, prop in enumerate(bg.props[:4]):
        if prop == "bridge":
            x = LW / 2
            y = ground_y + frame_h * 0.06
        else:
            x = (LW - frame_w) / 2 + slots[i % len(slots)] * frame_w
            y = ground_y + frame_h * 0.01
        draw_prop(nd, prop, x, y, unit, pal, outline or hex_rgba(pal.outline), max(1, ow), rng, tod)
        anchors[prop] = (x, y)

    if tod in ("night", "sunset", "dawn") and kind != "house":
        col, t = TIME_TINT[tod]
        overlay = Image.new("RGBA", near.size, hex_rgba(col)[:3] + (int(255 * t * 0.6),))
        mask = near.getchannel("A")
        tinted = Image.alpha_composite(near, Image.composite(overlay, Image.new("RGBA", near.size, (0, 0, 0, 0)), mask))
        near = tinted
    if direction.rendering.cutout_shadow:
        shadow = Image.new("RGBA", near.size, (0, 0, 0, 0))
        shadow.putalpha(near.getchannel("A").point(lambda a: int(a * 0.35)))
        shadow = shadow.filter(ImageFilter.GaussianBlur(frame_h * 0.004))
        base = Image.new("RGBA", near.size, (0, 0, 0, 0))
        base.alpha_composite(shadow, (int(frame_h * 0.004), int(frame_h * 0.006)))
        base.alpha_composite(near)
        near = base
    near = apply_texture_static(near, direction.rendering, seed=rng.randint(0, 1 << 30), keep_alpha=True)
    return Layers(far=far, near=near, ground_y=ground_y, frame_w=frame_w, frame_h=frame_h, prop_anchors=anchors)
