"""Style textures.

``apply_texture_static`` treats cached background layers once (cheap per frame).
``FramePost`` applies per-frame finishing (paper/grain overlays, vignette,
glow, saturation and decorative borders) using precomputed maps.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from ..schemas import Palette, Rendering
from .color import hex_rgba


def _noise(h: int, w: int, seed: int, scale: int = 1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    small = rng.random((max(1, h // scale), max(1, w // scale))).astype(np.float32)
    if scale == 1:
        return small
    img = Image.fromarray((small * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
    return np.asarray(img, np.float32) / 255.0


def paper_map(h: int, w: int, seed: int, strength: float) -> np.ndarray:
    n = 0.6 * _noise(h, w, seed, 1) + 0.4 * _noise(h, w, seed + 1, 6)
    return (1.0 - strength * 0.5 + strength * n)[..., None]  # multiply map around 1.0


def apply_texture_static(img: Image.Image, r: Rendering, seed: int = 0, keep_alpha: bool = False) -> Image.Image:
    if r.texture == "none" and r.saturation == 1.0:
        return img
    arr = np.asarray(img.convert("RGBA"), np.float32)
    rgb, a = arr[..., :3], arr[..., 3:]
    h, w = rgb.shape[:2]
    if r.texture == "watercolor":
        blurred = np.asarray(Image.fromarray(rgb.astype(np.uint8)).filter(ImageFilter.GaussianBlur(max(1.0, h / 700))), np.float32)
        mottle = 0.85 + 0.3 * _noise(h, w, seed, 24)[..., None]
        rgb = blurred * mottle
        rgb = 255 - (255 - rgb) * 0.88  # lighten washes
    elif r.texture == "paper":
        rgb = rgb * paper_map(h, w, seed, 0.12)
    elif r.texture == "crayon":
        rgb = rgb * (0.9 + 0.2 * _noise(h, w, seed, 2)[..., None])
    elif r.texture == "clay":
        rgb = rgb * (0.93 + 0.14 * _noise(h, w, seed, 3)[..., None])
    elif r.texture == "pastel":
        rgb = 255 - (255 - rgb) * 0.82
        rgb = rgb * (0.95 + 0.1 * _noise(h, w, seed, 2)[..., None])
    if r.saturation != 1.0:
        grey = rgb.mean(axis=2, keepdims=True)
        rgb = grey + (rgb - grey) * r.saturation
    out = np.concatenate([np.clip(rgb, 0, 255), a], axis=2).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


class FramePost:
    def __init__(self, r: Rendering, palette: Palette, w: int, h: int, seed: int = 7):
        self.r, self.w, self.h = r, w, h
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        d = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2)
        self.vignette = (1.0 - r.vignette * np.clip(d - 0.55, 0, 1) ** 1.6)[..., None].astype(np.float32) if r.vignette else None
        self.paper = paper_map(h, w, seed, 0.10) if r.texture in ("paper", "watercolor", "crayon") else None
        self.grains = [(_noise(h, w, seed + k, 1) - 0.5)[..., None] * 18 for k in range(6)] if r.texture in ("grain", "clay") else []
        self.border = make_border(r.border, palette, w, h) if r.border != "none" else None

    def apply(self, frame: Image.Image, index: int) -> Image.Image:
        need = self.vignette is not None or self.paper is not None or self.grains or self.r.glow or self.r.texture == "pastel"
        if need:
            arr = np.asarray(frame.convert("RGB"), np.float32)
            if self.r.glow:
                small = frame.convert("RGB").resize((self.w // 4, self.h // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(6))
                bloom = np.asarray(small.resize((self.w, self.h), Image.BILINEAR), np.float32)
                bright = np.clip(bloom - 150, 0, 255) * self.r.glow
                arr = 255 - (255 - arr) * (255 - bright) / 255
            if self.paper is not None:
                arr = arr * self.paper
            if self.grains:
                arr = arr + self.grains[index % len(self.grains)]
            if self.vignette is not None:
                arr = arr * self.vignette
            frame = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
        else:
            frame = frame.convert("RGB")
        if self.border is not None:
            frame = frame.convert("RGBA")
            frame.alpha_composite(self.border)
            frame = frame.convert("RGB")
        return frame


def make_border(kind: str, pal: Palette, w: int, h: int) -> Image.Image:
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    m = int(min(w, h) * 0.022)
    if kind == "storybook":
        col = hex_rgba(pal.outline)[:3] + (150,)
        d.rounded_rectangle([m, m, w - m, h - m], radius=m * 2, outline=col, width=max(2, m // 4))
        for (x, y) in ((m * 2, m * 2), (w - m * 2, m * 2), (m * 2, h - m * 2), (w - m * 2, h - m * 2)):
            d.ellipse([x - m * 0.6, y - m * 0.6, x + m * 0.6, y + m * 0.6], fill=hex_rgba(pal.accents[1]))
    elif kind == "madhubani":
        band = int(min(w, h) * 0.035)
        acc = [hex_rgba(a) for a in pal.accents]
        outline = hex_rgba(pal.outline)
        for rect, horiz in (((0, 0, w, band), True), ((0, h - band, w, h), True), ((0, 0, band, h), False), ((w - band, 0, w, h), False)):
            d.rectangle(rect, fill=hex_rgba("#F4DFB6"))
            d.rectangle(rect, outline=outline, width=max(2, band // 10))
            length = w if horiz else h
            step = band
            for k in range(0, length, step):
                cx = rect[0] + (k + step / 2 if horiz else band / 2)
                cy = rect[1] + (band / 2 if horiz else k + step / 2)
                col = acc[(k // step) % len(acc)]
                if (k // step) % 2:
                    d.polygon([(cx - band * 0.3, cy + band * 0.25), (cx, cy - band * 0.3), (cx + band * 0.3, cy + band * 0.25)], fill=col, outline=outline)
                else:
                    d.ellipse([cx - band * 0.2, cy - band * 0.2, cx + band * 0.2, cy + band * 0.2], fill=col, outline=outline)
    elif kind == "paper_edge":
        rng = np.random.default_rng(3)
        col = (250, 245, 235, 255)
        for side in range(4):
            pts = []
            n = 60
            for k in range(n + 1):
                t = k / n
                j = m * (0.6 + 0.8 * rng.random())
                if side == 0:
                    pts.append((t * w, j))
                elif side == 1:
                    pts.append((w - j, t * h))
                elif side == 2:
                    pts.append((w - t * w, h - j))
                else:
                    pts.append((j, h - t * h))
            corner = [(0, 0), (w, 0), (w, h), (0, h)]
            poly = {0: [(0, 0)] + pts + [(w, 0)], 1: [(w, 0)] + pts + [(w, h)], 2: [(w, h)] + pts + [(0, h)], 3: [(0, h)] + pts + [(0, 0)]}[side]
            d.polygon(poly, fill=col)
            del corner
    return img


def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def ease_out_back(t: float) -> float:
    c1 = 1.70158
    c3 = c1 + 1
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2


def wobble(t: float, freq: float, seed: int) -> float:
    return math.sin(t * freq * 2 * math.pi + seed * 1.7)
