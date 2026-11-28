"""Parametric puppet characters.

A CharacterSpec is drawn from vector primitives, so the same spec always
produces the same character — the basis of cross-scene consistency. Poses are
continuous parameters (bob, lean, limb angles, squash, blink, viseme, emotion),
which the animator drives over time.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from ..schemas import CharacterSpec
from .color import hex_rgba, lighten, darken, mix

SS = 2  # supersampling factor


@dataclass(frozen=True)
class Pose:
    bob: float = 0.0          # vertical offset in body units (positive = up)
    lean: float = 0.0         # degrees, positive leans forward
    arm_l: float = 20.0       # degrees outward from hanging straight down (90 = horizontal, 160 = raised)
    arm_r: float = 20.0
    leg_phase: float = 0.0    # walk cycle phase in radians
    stride: float = 0.0       # 0 = standing, 1 = full stride
    squash: float = 0.0       # -0.2 .. 0.2 (positive = squashed)
    blink: float = 0.0        # 0 open .. 1 closed
    mouth: float = 0.0        # 0 closed .. 1 wide open (viseme amplitude)
    emotion: str = "neutral"
    head_tilt: float = 0.0    # degrees
    head_turn: float = 0.0    # -1 .. 1 (pupil/snout shift)
    sit: float = 0.0          # 0 standing .. 1 sitting
    eyes_closed: bool = False

    def quantised(self) -> "Pose":
        q = lambda v, s: round(v / s) * s  # noqa: E731
        return Pose(q(self.bob, 0.25), q(self.lean, 1.5), q(self.arm_l, 4), q(self.arm_r, 4),
                    q(self.leg_phase % (2 * math.pi), math.pi / 8), q(self.stride, 0.25), q(self.squash, 0.02),
                    q(self.blink, 0.25), q(self.mouth, 0.2), self.emotion, q(self.head_tilt, 2), q(self.head_turn, 0.25),
                    q(self.sit, 0.25), self.eyes_closed)


# ---------------------------------------------------------------- species templates
TEMPLATES: dict[str, dict] = {
    "rabbit":   dict(ears="long", snout="nose", tail="puff", limbs="paws", scale=0.9, head=1.05, body=(0.95, 1.0)),
    "fox":      dict(ears="pointy", snout="muzzle_long", tail="fluffy", limbs="paws", scale=0.95, head=1.0, body=(0.9, 1.0)),
    "bear":     dict(ears="round", snout="muzzle", tail="none", limbs="paws", scale=1.15, head=1.0, body=(1.2, 1.1)),
    "elephant": dict(ears="flap", snout="trunk", tail="thin", limbs="stumpy", scale=1.25, head=1.1, body=(1.25, 1.1)),
    "owl":      dict(ears="tufts", snout="beak_small", tail="none", limbs="wings", scale=0.85, head=1.05, body=(1.05, 0.95)),
    "tortoise": dict(ears="none", snout="nose", tail="none", limbs="stumpy", scale=0.8, head=0.85, body=(1.3, 0.8), shell=True),
    "mouse":    dict(ears="big_round", snout="nose_pointy", tail="thin", limbs="paws", scale=0.7, head=1.05, body=(0.85, 0.9)),
    "cat":      dict(ears="pointy", snout="nose", tail="thin", limbs="paws", scale=0.85, head=1.0, body=(0.9, 1.0), whiskers=True),
    "dog":      dict(ears="floppy", snout="muzzle", tail="short", limbs="paws", scale=0.95, head=1.0, body=(1.0, 1.0)),
    "monkey":   dict(ears="side_round", snout="face_patch", tail="curly", limbs="paws", scale=0.9, head=1.0, body=(0.9, 1.0)),
    "deer":     dict(ears="pointy_side", snout="muzzle_long", tail="puff", limbs="hooves", scale=1.0, head=0.95, body=(0.95, 1.05), antlers=True, spots=True),
    "duck":     dict(ears="none", snout="beak_flat", tail="none", limbs="wings", scale=0.8, head=1.0, body=(1.05, 0.95)),
    "squirrel": dict(ears="pointy", snout="nose", tail="fluffy_big", limbs="paws", scale=0.75, head=1.0, body=(0.85, 0.95)),
    "hedgehog": dict(ears="small_round", snout="nose_pointy", tail="none", limbs="paws", scale=0.75, head=1.0, body=(1.0, 0.95), quills=True),
    "frog":     dict(ears="none", snout="frog", tail="none", limbs="paws", scale=0.75, head=1.15, body=(1.05, 0.85)),
    "penguin":  dict(ears="none", snout="beak_small", tail="none", limbs="wings", scale=0.85, head=0.95, body=(1.0, 1.05)),
    "peacock":  dict(ears="crest", snout="beak_small", tail="fan", limbs="wings", scale=1.0, head=0.9, body=(0.9, 1.0)),
    "lion":     dict(ears="round", snout="muzzle", tail="thin_tuft", limbs="paws", scale=1.1, head=1.0, body=(1.05, 1.05), mane=True),
    "child":    dict(ears="human", snout="human", tail="none", limbs="hands", scale=1.0, head=1.0, body=(0.85, 1.05), hair=True),
}

SPECIES_COLORS: dict[str, dict[str, str]] = {
    "rabbit": {"body": "#F2EDE4", "belly": "#FFFFFF", "inner": "#F7B6C2", "nose": "#F28BA8"},
    "fox": {"body": "#F08A3C", "belly": "#FFF3E2", "inner": "#3B2A20", "nose": "#2B1D16"},
    "bear": {"body": "#9C6B43", "belly": "#D9B48F", "inner": "#6E4A2E", "nose": "#3B2618"},
    "elephant": {"body": "#9FA8B8", "belly": "#C3CAD6", "inner": "#E8B7C3", "nose": "#7D879A"},
    "owl": {"body": "#9B7A5B", "belly": "#F1E2C6", "inner": "#6B513B", "nose": "#F2A93B"},
    "tortoise": {"body": "#8DBF5A", "belly": "#D8E8A8", "inner": "#7A5233", "nose": "#5E7F3A"},
    "mouse": {"body": "#B9B3AD", "belly": "#EFE8E1", "inner": "#F4AFC0", "nose": "#F28BA8"},
    "cat": {"body": "#F3B562", "belly": "#FFF1DA", "inner": "#F7B6C2", "nose": "#E77F95"},
    "dog": {"body": "#D9A066", "belly": "#F6E3C8", "inner": "#8A5A33", "nose": "#2E2420"},
    "monkey": {"body": "#8B5E3C", "belly": "#E8C9A0", "inner": "#E8C9A0", "nose": "#5B3A24"},
    "deer": {"body": "#C98B4F", "belly": "#F3DFC1", "inner": "#F2C9A9", "nose": "#3A2A20"},
    "duck": {"body": "#FFE36E", "belly": "#FFF4B8", "inner": "#F2A93B", "nose": "#F28C28"},
    "squirrel": {"body": "#C46A2B", "belly": "#F6D9B5", "inner": "#8A4518", "nose": "#3A2418"},
    "hedgehog": {"body": "#C9A27E", "belly": "#F3E0C8", "inner": "#7A5A3E", "nose": "#2E2420"},
    "frog": {"body": "#6CC36B", "belly": "#D6F2B8", "inner": "#3E8E41", "nose": "#3E8E41"},
    "penguin": {"body": "#2F3B52", "belly": "#FFFFFF", "inner": "#2F3B52", "nose": "#F2A93B"},
    "peacock": {"body": "#1F6FB2", "belly": "#2BA3A0", "inner": "#1B4F8A", "nose": "#E8B04B"},
    "lion": {"body": "#E9B44C", "belly": "#F8E3B0", "inner": "#B5651D", "nose": "#6B3E26"},
    "child": {"body": "#C68863", "belly": "#C68863", "inner": "#B07150", "nose": "#B07150"},
}


def template_for(species: str) -> dict:
    return TEMPLATES.get(species, TEMPLATES["bear"])


def ellipse_poly(cx: float, cy: float, rx: float, ry: float, angle: float = 0.0, n: int = 40,
                 a0: float = 0, a1: float = 2 * math.pi) -> list[tuple[float, float]]:
    ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    pts = []
    for i in range(n + 1):
        t = a0 + (a1 - a0) * i / n
        x, y = rx * math.cos(t), ry * math.sin(t)
        pts.append((cx + x * ca - y * sa, cy + x * sa + y * ca))
    return pts


class Painter:
    """Thin wrapper over ImageDraw with outline + optional soft shading."""

    def __init__(self, img: Image.Image, outline: tuple, outline_w: float, shading: str):
        self.img, self.d = img, ImageDraw.Draw(img)
        self.outline, self.ow, self.shading = outline, max(0, int(round(outline_w))), shading

    def ell(self, cx, cy, rx, ry, fill, angle=0.0, outline=True):
        pts = ellipse_poly(cx, cy, rx, ry, angle)
        self.d.polygon(pts, fill=fill, outline=self.outline if outline and self.ow else None, width=self.ow)
        if self.shading != "flat" and rx > 6 and ry > 6:
            hl = lighten(fill, 0.35 if self.shading == "soft3d" else 0.18)
            self.d.polygon(ellipse_poly(cx - rx * 0.25, cy - ry * 0.3, rx * 0.45, ry * 0.32, angle), fill=hl[:3] + (90,))

    def poly(self, pts, fill, outline=True):
        self.d.polygon(pts, fill=fill, outline=self.outline if outline and self.ow else None, width=self.ow)

    def limb(self, x0, y0, length, angle_deg, width, fill, foot=None):
        """Capsule limb from (x0, y0) rotated by angle (0 = straight down)."""
        a = math.radians(angle_deg)
        x1, y1 = x0 + math.sin(a) * length, y0 + math.cos(a) * length
        if self.ow:
            self.d.line([(x0, y0), (x1, y1)], fill=self.outline, width=int(width + 2 * self.ow))
            for (x, y) in ((x0, y0), (x1, y1)):
                r = width / 2 + self.ow
                self.d.ellipse([x - r, y - r, x + r, y + r], fill=self.outline)
        self.d.line([(x0, y0), (x1, y1)], fill=fill, width=int(width))
        for (x, y) in ((x0, y0), (x1, y1)):
            r = width / 2
            self.d.ellipse([x - r, y - r, x + r, y + r], fill=fill)
        if foot:
            fw, fh, fcol = foot
            self.ell(x1 + fw * 0.25, y1 + fh * 0.2, fw, fh, fcol)
        return x1, y1


def _emotion_mouth(emotion: str) -> float:
    return {"happy": 0.8, "excited": 1.0, "proud": 0.7, "calm": 0.4, "neutral": 0.25, "curious": 0.1,
            "surprised": 0.0, "worried": -0.35, "sad": -0.7, "grumpy": -0.5, "sleepy": 0.1}.get(emotion, 0.2)


def render_character(spec: CharacterSpec, pose: Pose, height_px: int, outline_hex: str, outline_w: float,
                     shading: str, facing: int = 1) -> Image.Image:
    """Return an RGBA sprite; the feet's centre is at (w/2, h - pad)."""
    return _render_cached(spec.model_dump_json(), pose.quantised(), max(16, int(height_px)), outline_hex,
                          round(outline_w, 1), shading, facing)


@lru_cache(maxsize=512)
def _render_cached(spec_json: str, pose: Pose, height_px: int, outline_hex: str, outline_w: float, shading: str,
                   facing: int) -> Image.Image:
    spec = CharacterSpec.model_validate_json(spec_json)
    img = _draw(spec, pose, height_px * SS, outline_hex, outline_w * SS, shading)
    img = img.resize((img.width // SS, img.height // SS), Image.LANCZOS)
    return ImageOps.mirror(img) if facing < 0 else img


def _draw(spec: CharacterSpec, pose: Pose, H: int, outline_hex: str, ow: float, shading: str) -> Image.Image:
    tpl = template_for(spec.species)
    W = int(H * 1.15)
    img = Image.new("RGBA", (W, int(H * 1.08)), (0, 0, 0, 0))
    u = H / 100.0
    c = {k: hex_rgba(v) for k, v in spec.colors.items()}
    body_c, belly_c = c.get("body"), c.get("belly", c.get("body"))
    inner_c, nose_c = c.get("inner", body_c), c.get("nose", darken(body_c, 0.4))
    outfit_c, outfit2_c = c.get("outfit", hex_rgba("#E85D75")), c.get("outfit2", hex_rgba("#FFD166"))
    eye_c = c.get("eye", hex_rgba("#2B1D16"))
    p = Painter(img, hex_rgba(outline_hex), ow, shading)
    prop = spec.proportions
    bw, bh = tpl["body"]
    bw *= prop.get("body_w", 1.0)
    bh *= prop.get("body_h", 1.0)
    head_r = 17 * u * tpl["head"] * prop.get("head", 1.0)
    leg_len = 13 * u * prop.get("legs", 1.0) * (1 - 0.55 * pose.sit)
    sq = 1 + pose.squash
    feet_y = H * 0.98 + 0.0
    cx = W / 2
    bob = pose.bob * u
    hip_y = feet_y - leg_len - 3 * u - bob
    body_ry = 15 * u * bh / sq
    body_rx = 14 * u * bw * sq
    body_cy = hip_y - body_ry * 0.75
    neck_y = body_cy - body_ry * 0.85
    lean = pose.lean
    head_cx = cx + math.sin(math.radians(lean)) * body_ry * 1.2 + 1.5 * u
    head_cy = neck_y - head_r * 0.75 + (2 * u if tpl.get("shell") else 0)
    feat = spec.features

    # ---- tail (behind)
    tail = tpl["tail"]
    tx, ty = cx - body_rx * 0.9, body_cy + body_ry * 0.35
    if tail == "puff":
        p.ell(tx, ty, 5 * u, 5 * u, belly_c)
    elif tail in ("fluffy", "fluffy_big"):
        s = 1.5 if tail == "fluffy_big" else 1.0
        p.ell(tx - 7 * u * s, ty - 9 * u * s, 8 * u * s, 15 * u * s, body_c, angle=-35)
        p.ell(tx - 12 * u * s, ty - 19 * u * s, 4.5 * u * s, 6 * u * s, belly_c, angle=-35, outline=False)
    elif tail in ("thin", "thin_tuft"):
        wag = math.sin(pose.leg_phase * 0.5 + pose.bob) * 2.5
        pts = [(tx - 18 * u * t, ty - 16 * u * t + math.sin(t * math.pi * 1.6) * (5 + wag) * u) for t in [i / 12 for i in range(13)]]
        p.d.line(pts, fill=p.outline, width=int(3.4 * u), joint="curve")
        p.d.line(pts, fill=body_c, width=int(2.1 * u), joint="curve")
        if tail == "thin_tuft":
            p.ell(pts[-1][0], pts[-1][1], 3.5 * u, 3.5 * u, inner_c)
    elif tail == "curly":
        p.d.arc([tx - 18 * u, ty - 20 * u, tx, ty], 90, 400, fill=p.outline, width=int(3.2 * u))
        p.d.arc([tx - 18 * u, ty - 20 * u, tx, ty], 90, 400, fill=body_c, width=int(2 * u))
    elif tail == "short":
        p.ell(tx - 2 * u, ty - 3 * u, 3 * u, 6 * u, body_c, angle=-40)
    elif tail == "fan":
        fan_cy = body_cy - body_ry * 0.2
        for i in range(9):
            a = -80 + i * 20
            fx = cx - body_rx * 0.3 + math.sin(math.radians(a)) * 30 * u
            fy = fan_cy - math.cos(math.radians(a)) * 30 * u
            p.ell(fx, fy, 6 * u, 16 * u, hex_rgba("#2BA36B"), angle=a)
            p.ell(fx + math.sin(math.radians(a)) * 6 * u, fy - math.cos(math.radians(a)) * 6 * u, 3 * u, 3.6 * u, hex_rgba("#1F6FB2"), angle=a)
            p.ell(fx + math.sin(math.radians(a)) * 6 * u, fy - math.cos(math.radians(a)) * 6 * u, 1.4 * u, 1.7 * u, hex_rgba("#E8B04B"), angle=a, outline=False)

    # ---- legs
    limbs = tpl["limbs"]
    leg_w = (5.5 if limbs != "stumpy" else 8.5) * u
    foot_c = darken(body_c, 0.12) if limbs != "wings" else nose_c
    for side, ph in ((-1, 0.0), (1, math.pi)):
        swing = math.sin(pose.leg_phase + ph) * 28 * pose.stride
        if pose.sit:
            swing = 70 * pose.sit * (1 if side > 0 else 0.8)
        lx = cx + side * body_rx * 0.42
        p.limb(lx, hip_y - 2 * u, leg_len, -swing, leg_w, body_c if limbs != "hands" else outfit2_c,
               foot=(4.5 * u, 2.6 * u, foot_c if limbs != "hands" else hex_rgba("#3A3A4A")))

    # ---- body
    if tpl.get("shell"):
        shell_c = c.get("accent", hex_rgba("#7A5233"))
        p.ell(cx, body_cy, body_rx * 1.05, body_ry * 1.1, shell_c)
        for i in range(-1, 2):
            p.poly([(cx + i * body_rx * 0.55 + dx * body_rx * 0.25, body_cy - body_ry * 0.2 + dy * body_ry * 0.32)
                    for dx, dy in ((-1, 0), (-0.5, -0.9), (0.5, -0.9), (1, 0), (0.5, 0.9), (-0.5, 0.9))],
                   lighten(shell_c, 0.25))
    else:
        p.ell(cx, body_cy, body_rx, body_ry, body_c)
        p.ell(cx + 1.5 * u, body_cy + body_ry * 0.18, body_rx * 0.62, body_ry * 0.68, belly_c, outline=False)
    if tpl.get("spots"):
        for (dx, dy) in ((-0.4, -0.3), (0.1, -0.5), (-0.1, 0.1), (0.45, -0.1)):
            p.ell(cx + dx * body_rx, body_cy + dy * body_ry, 1.6 * u, 1.6 * u, belly_c, outline=False)
    if tpl.get("quills"):
        for i in range(11):
            a = math.radians(-150 + i * 14)
            bx, by = cx + math.cos(a) * body_rx * 0.9, body_cy + math.sin(a) * body_ry * 0.95
            p.poly([(bx - 2.5 * u, by), (bx + math.cos(a) * 8 * u, by + math.sin(a) * 8 * u), (bx + 2.5 * u, by)], darken(body_c, 0.35))

    # ---- outfit
    outfit = spec.outfit if not (tpl.get("shell") and spec.outfit in ("vest", "kurta", "dress", "shirt", "cape")) else "scarf"
    if outfit in ("vest", "kurta", "dress", "shirt"):
        top = body_cy - body_ry * 0.7
        bottom = body_cy + body_ry * (1.25 if outfit in ("kurta", "dress") else 0.55)
        flare = 1.25 if outfit == "dress" else 1.05
        p.poly([(cx - body_rx * 0.75, top), (cx + body_rx * 0.75, top), (cx + body_rx * flare, bottom),
                (cx - body_rx * flare, bottom)], outfit_c)
        if outfit == "kurta":
            p.d.line([(cx + 1.5 * u, top + 1 * u), (cx + 1.5 * u, top + body_ry * 0.8)], fill=outfit2_c, width=int(1.5 * u))
            for k in range(3):
                p.ell(cx + 1.5 * u, top + (3 + k * 4) * u, 0.9 * u, 0.9 * u, outfit2_c, outline=False)
        if outfit == "vest":
            p.d.line([(cx, top), (cx, bottom)], fill=p.outline, width=max(1, int(ow)))
    if outfit == "cape":
        p.poly([(cx - body_rx * 0.6, neck_y), (cx + body_rx * 0.3, neck_y), (cx - body_rx * 0.1, hip_y + 6 * u),
                (cx - body_rx * 1.4, hip_y + 6 * u)], outfit_c)
    if outfit in ("scarf", "shawl"):
        p.ell(cx + 1 * u, neck_y + 1 * u, body_rx * 0.75, 3.6 * u, outfit_c)
        p.poly([(cx - body_rx * 0.3, neck_y + 2 * u), (cx - body_rx * 0.1, neck_y + 2 * u),
                (cx - body_rx * 0.35, neck_y + 13 * u), (cx - body_rx * 0.6, neck_y + 12 * u)], outfit2_c)

    # ---- arms / wings
    shoulder_y = body_cy - body_ry * 0.45
    arm_len = 13 * u * prop.get("arms", 1.0)
    arm_w = (4.8 if limbs != "stumpy" else 7.5) * u
    hand_c = body_c if limbs != "hands" else c.get("body")
    if limbs == "wings":
        for side, ang in ((-1, pose.arm_l), (1, pose.arm_r)):
            wx = cx + side * body_rx * 0.85
            p.ell(wx + side * 2 * u, shoulder_y + 7 * u, 4.5 * u, 10 * u, darken(body_c, 0.15), angle=side * (15 + abs(ang) * 0.6))
    else:
        for side, ang in ((-1, pose.arm_l), (1, pose.arm_r)):
            ax = cx + side * body_rx * 0.78
            sleeve = outfit_c if outfit in ("kurta", "shirt", "dress") else hand_c
            p.limb(ax, shoulder_y, arm_len, side * ang, arm_w, sleeve,
                   foot=(2.8 * u, 2.8 * u, hand_c))

    # ---- head back parts
    hx, hy, hr = head_cx, head_cy, head_r
    tilt = pose.head_tilt
    ears = tpl["ears"]
    if tpl.get("mane"):
        mane = c.get("accent", darken(body_c, 0.3))
        for i in range(14):
            a = 2 * math.pi * i / 14
            p.ell(hx + math.cos(a) * hr * 1.05, hy + math.sin(a) * hr * 1.05, hr * 0.42, hr * 0.42, mane)
        p.ell(hx, hy, hr * 1.1, hr * 1.1, mane, outline=False)
    if ears == "flap":
        for side in (-1, 1):
            p.ell(hx + side * hr * 1.0, hy + hr * 0.05, hr * 0.72, hr * 0.85, body_c, angle=side * 10)
            p.ell(hx + side * hr * 1.0, hy + hr * 0.05, hr * 0.45, hr * 0.6, inner_c, angle=side * 10, outline=False)
    if ears in ("long",):
        for side in (-1, 1):
            ang = side * 12 + tilt
            ex, ey = hx + side * hr * 0.45, hy - hr * 1.35
            p.ell(ex, ey, hr * 0.28, hr * 0.85, body_c, angle=ang)
            p.ell(ex, ey + hr * 0.05, hr * 0.14, hr * 0.62, inner_c, angle=ang, outline=False)
    if ears in ("pointy", "pointy_side"):
        spread = 0.95 if ears == "pointy_side" else 0.6
        for side in (-1, 1):
            bx = hx + side * hr * spread
            p.poly([(bx - hr * 0.32, hy - hr * 0.55), (bx + side * hr * 0.12, hy - hr * 1.35), (bx + hr * 0.32, hy - hr * 0.6)], body_c)
            p.poly([(bx - hr * 0.16, hy - hr * 0.62), (bx + side * hr * 0.08, hy - hr * 1.12), (bx + hr * 0.16, hy - hr * 0.66)], inner_c, outline=False)
    if ears in ("round", "big_round", "small_round", "side_round"):
        size = {"round": 0.38, "big_round": 0.62, "small_round": 0.25, "side_round": 0.36}[ears]
        for side in (-1, 1):
            ex = hx + side * hr * (1.0 if ears == "side_round" else 0.72)
            ey = hy - hr * (0.05 if ears == "side_round" else 0.78)
            p.ell(ex, ey, hr * size, hr * size, body_c)
            p.ell(ex, ey, hr * size * 0.55, hr * size * 0.55, inner_c, outline=False)
    if ears == "floppy":
        for side in (-1, 1):
            p.ell(hx + side * hr * 0.95, hy + hr * 0.1, hr * 0.3, hr * 0.7, inner_c, angle=side * -15)
    if tpl.get("antlers"):
        for side in (-1, 1):
            bx, by = hx + side * hr * 0.35, hy - hr * 0.85
            p.d.line([(bx, by), (bx + side * hr * 0.2, by - hr * 0.6), (bx + side * hr * 0.45, by - hr * 0.8)],
                     fill=hex_rgba("#8A5A33"), width=int(2.4 * u), joint="curve")
            p.d.line([(bx + side * hr * 0.16, by - hr * 0.45), (bx - side * hr * 0.05, by - hr * 0.75)],
                     fill=hex_rgba("#8A5A33"), width=int(2 * u))

    # ---- head
    head_col = body_c
    if tpl.get("hair"):
        hair = c.get("hair", hex_rgba("#2B1D16"))
        style = feat.get("hair", "short")
        if style in ("braids", "bun", "long"):
            p.ell(hx, hy + hr * 0.15, hr * 1.12, hr * 1.12, hair)
            if style == "braids":
                for side in (-1, 1):
                    p.ell(hx + side * hr * 1.0, hy + hr * 0.95, hr * 0.22, hr * 0.55, hair)
            if style == "bun":
                p.ell(hx, hy - hr * 1.05, hr * 0.42, hr * 0.38, hair)
    p.ell(hx, hy, hr, hr * 0.96, head_col)
    if tpl.get("hair"):
        hair = c.get("hair", hex_rgba("#2B1D16"))
        style = feat.get("hair", "short")
        if style == "curly":
            for i in range(9):
                a = math.pi + math.pi * i / 8
                p.ell(hx + math.cos(a) * hr * 0.85, hy + math.sin(a) * hr * 0.8, hr * 0.3, hr * 0.3, hair)
        else:
            p.d.chord([hx - hr * 1.02, hy - hr * 1.02, hx + hr * 1.02, hy + hr * 0.5], 180, 360, fill=hair)
    if ears == "human":
        for side in (-1, 1):
            p.ell(hx + side * hr * 0.98, hy + hr * 0.1, hr * 0.17, hr * 0.24, head_col)
    if ears == "tufts":
        for side in (-1, 1):
            p.poly([(hx + side * hr * 0.35, hy - hr * 0.8), (hx + side * hr * 0.85, hy - hr * 1.25), (hx + side * hr * 0.8, hy - hr * 0.6)], body_c)
    if ears == "crest":
        for i in (-1, 0, 1):
            tx2, ty2 = hx + i * hr * 0.25, hy - hr * 1.55
            p.d.line([(hx + i * hr * 0.08, hy - hr * 0.9), (tx2, ty2)], fill=darken(body_c, 0.2), width=int(1.2 * u))
            p.ell(tx2, ty2, hr * 0.12, hr * 0.12, hex_rgba("#2BA36B"))

    # ---- face
    turn = pose.head_turn * hr * 0.12 + hr * 0.1
    snout = tpl["snout"]
    eye_y = hy - hr * 0.1
    eye_dx = hr * 0.36
    if snout == "frog":
        eye_y = hy - hr * 0.75
        eye_dx = hr * 0.5
        for side in (-1, 1):
            p.ell(hx + side * eye_dx + turn, eye_y, hr * 0.33, hr * 0.33, body_c)
    if snout == "face_patch":
        p.ell(hx + turn * 0.5, hy + hr * 0.1, hr * 0.75, hr * 0.7, belly_c, outline=False)
    eye_r = hr * (0.2 if feat.get("eyes") != "big" else 0.25)
    if pose.emotion == "surprised":
        eye_r *= 1.2
    closed = pose.eyes_closed or pose.emotion == "sleepy" and pose.blink > 0.5
    lid = max(pose.blink, 0.55 if pose.emotion in ("sleepy", "calm") else 0.0)
    for side in (-1, 1):
        ex = hx + side * eye_dx + turn
        if closed or lid >= 0.95:
            p.d.arc([ex - eye_r, eye_y - eye_r * 0.5, ex + eye_r, eye_y + eye_r * 0.8], 200, 340, fill=eye_c, width=int(1.8 * u))
            continue
        p.d.ellipse([ex - eye_r, eye_y - eye_r * 1.15, ex + eye_r, eye_y + eye_r * 1.15], fill=(255, 255, 255, 255),
                    outline=hex_rgba("#2B2B2B") if p.ow else None, width=max(1, p.ow // 2))
        pr = eye_r * 0.62
        px = ex + pose.head_turn * eye_r * 0.35 + eye_r * 0.12
        p.d.ellipse([px - pr, eye_y - pr * 1.1, px + pr, eye_y + pr * 1.1], fill=eye_c)
        p.d.ellipse([px - pr * 0.15 + pr * 0.3, eye_y - pr * 0.75, px + pr * 0.35 + pr * 0.3, eye_y - pr * 0.25], fill=(255, 255, 255, 255))
        if lid > 0.05:
            lid_h = eye_r * 2.3 * lid
            p.d.rectangle([ex - eye_r * 1.1, eye_y - eye_r * 1.25, ex + eye_r * 1.1, eye_y - eye_r * 1.25 + lid_h], fill=head_col)
    # brows
    brow = {"sad": 18, "worried": 22, "grumpy": -22, "surprised": 0, "curious": 0}.get(pose.emotion, 0)
    lift = {"surprised": 0.3, "happy": 0.1, "excited": 0.15, "curious": 0.12}.get(pose.emotion, 0.0) * hr
    if pose.emotion in ("sad", "worried", "grumpy", "surprised", "curious", "happy", "excited"):
        for side in (-1, 1):
            bx = hx + side * eye_dx + turn
            by = eye_y - eye_r * 1.6 - lift
            a = math.radians(brow * side)
            dx, dy = math.cos(a) * eye_r * 0.85, math.sin(a) * eye_r * 0.85
            if pose.emotion == "curious" and side < 0:
                by -= hr * 0.1
            p.d.line([(bx - dx, by - dy), (bx + dx, by + dy)], fill=darken(head_col, 0.55), width=int(1.6 * u))
    # snout / nose / beak
    mouth_cx, mouth_cy = hx + turn, hy + hr * 0.45
    if snout in ("muzzle", "muzzle_long"):
        mw = hr * (0.55 if snout == "muzzle" else 0.6)
        p.ell(hx + turn * 1.6, hy + hr * 0.35, mw, hr * 0.38, belly_c)
        p.ell(hx + turn * 1.9, hy + hr * 0.2, hr * 0.17, hr * 0.12, nose_c)
        mouth_cy = hy + hr * 0.52
        mouth_cx = hx + turn * 1.8
    elif snout in ("nose", "nose_pointy"):
        p.ell(hx + turn * 1.5, hy + hr * 0.22, hr * (0.12 if snout == "nose" else 0.1), hr * 0.09, nose_c)
    elif snout == "trunk":
        tx0, ty0 = hx + turn * 1.4, hy + hr * 0.15
        p.d.line([(tx0, ty0), (tx0 + hr * 0.15, ty0 + hr * 0.7), (tx0 + hr * 0.45, ty0 + hr * 1.05)], fill=p.outline, width=int(hr * 0.42), joint="curve")
        p.d.line([(tx0, ty0), (tx0 + hr * 0.15, ty0 + hr * 0.7), (tx0 + hr * 0.45, ty0 + hr * 1.05)], fill=body_c, width=int(hr * 0.32), joint="curve")
        mouth_cx, mouth_cy = hx - hr * 0.2 + turn, hy + hr * 0.6
    elif snout in ("beak_small", "beak_flat"):
        if snout == "beak_flat":
            p.ell(hx + turn * 1.8, hy + hr * 0.35, hr * 0.42, hr * 0.17 + pose.mouth * hr * 0.1, nose_c)
        else:
            p.poly([(hx + turn - hr * 0.13, hy + hr * 0.15), (hx + turn + hr * 0.13, hy + hr * 0.15),
                    (hx + turn, hy + hr * 0.42 + pose.mouth * hr * 0.1)], nose_c)
        mouth_cy = None
    elif snout == "human":
        p.d.arc([hx + turn - hr * 0.08, hy + hr * 0.05, hx + turn + hr * 0.1, hy + hr * 0.3], 270, 90, fill=darken(head_col, 0.3), width=int(1.2 * u))
    if tpl.get("whiskers"):
        for side in (-1, 1):
            for k in (-1, 0, 1):
                p.d.line([(hx + turn * 1.5 + side * hr * 0.2, hy + hr * 0.28), (hx + turn * 1.5 + side * hr * 0.75, hy + hr * (0.2 + 0.1 * k))],
                         fill=darken(head_col, 0.5), width=max(1, int(0.6 * u)))
    # mouth
    if mouth_cy is not None:
        curve = _emotion_mouth(pose.emotion)
        mw = hr * (0.32 if snout != "frog" else 0.6)
        open_h = pose.mouth * hr * 0.32
        if pose.emotion == "surprised" and open_h < hr * 0.1:
            open_h = hr * 0.12
        if open_h > hr * 0.04:
            top_y = mouth_cy - open_h * 0.3
            p.d.chord([mouth_cx - mw * (0.75 if pose.emotion != "surprised" else 0.4), top_y - open_h * 0.4,
                       mouth_cx + mw * (0.75 if pose.emotion != "surprised" else 0.4), top_y + open_h * 1.6],
                      0 if curve >= 0 else 180, 180 if curve >= 0 else 360, fill=hex_rgba("#7A2E3A"))
            p.d.ellipse([mouth_cx - mw * 0.3, top_y + open_h * 0.6, mouth_cx + mw * 0.3, top_y + open_h * 1.3], fill=hex_rgba("#F28BA8"))
        else:
            amp = curve * hr * 0.12
            pts = [(mouth_cx - mw + 2 * mw * i / 10, mouth_cy - amp * math.sin(math.pi * i / 10) * -1) for i in range(11)]
            p.d.line(pts, fill=darken(head_col, 0.6), width=max(2, int(1.5 * u)), joint="curve")
    # cheeks
    if pose.emotion in ("happy", "excited", "proud", "calm") or feat.get("blush") == "yes":
        for side in (-1, 1):
            p.ell(hx + side * eye_dx * 1.25 + turn, hy + hr * 0.32, hr * 0.14, hr * 0.08, hex_rgba("#FF8FA3")[:3] + (140,), outline=False)

    # ---- accessories
    acc = spec.accessory
    if acc == "bow":
        bx, by = hx + hr * 0.55, hy - hr * 0.85
        p.poly([(bx, by), (bx - hr * 0.35, by - hr * 0.2), (bx - hr * 0.35, by + hr * 0.2)], outfit2_c)
        p.poly([(bx, by), (bx + hr * 0.35, by - hr * 0.2), (bx + hr * 0.35, by + hr * 0.2)], outfit2_c)
        p.ell(bx, by, hr * 0.1, hr * 0.1, outfit_c)
    elif acc == "glasses":
        for side in (-1, 1):
            ex = hx + side * eye_dx + turn
            p.d.ellipse([ex - eye_r * 1.35, eye_y - eye_r * 1.35, ex + eye_r * 1.35, eye_y + eye_r * 1.35], outline=hex_rgba("#3A3A3A"), width=int(1.3 * u))
        p.d.line([(hx - eye_dx + turn + eye_r * 1.3, eye_y), (hx + eye_dx + turn - eye_r * 1.3, eye_y)], fill=hex_rgba("#3A3A3A"), width=int(1.2 * u))
    elif acc == "hat":
        p.poly([(hx - hr * 0.95, hy - hr * 0.62), (hx + hr * 0.95, hy - hr * 0.62), (hx + hr * 0.5, hy - hr * 0.95),
                (hx - hr * 0.5, hy - hr * 0.95)], outfit_c)
        p.ell(hx, hy - hr * 1.12, hr * 0.5, hr * 0.32, outfit_c)
        p.d.line([(hx - hr * 0.5, hy - hr * 0.95), (hx + hr * 0.5, hy - hr * 0.95)], fill=outfit2_c, width=int(1.8 * u))
    elif acc == "flower":
        fx, fy = hx - hr * 0.6, hy - hr * 0.8
        for k in range(5):
            a = 2 * math.pi * k / 5
            p.ell(fx + math.cos(a) * hr * 0.14, fy + math.sin(a) * hr * 0.14, hr * 0.12, hr * 0.12, outfit2_c, outline=False)
        p.ell(fx, fy, hr * 0.08, hr * 0.08, outfit_c, outline=False)
    elif acc == "bindi":
        p.ell(hx + turn, eye_y - eye_r * 1.6, hr * 0.06, hr * 0.06, hex_rgba("#D62828"), outline=False)

    if pose.lean or pose.head_tilt:
        img = img.rotate(-pose.lean * 0.35, resample=Image.BICUBIC, center=(cx, feet_y))
    return img


def reference_sheet(spec: CharacterSpec, outline_hex: str, outline_w: float, shading: str, size: int = 512) -> Image.Image:
    """Turnaround-style sheet: neutral front, happy, talking and surprised poses + colour swatches."""
    poses = [Pose(), Pose(emotion="happy", arm_l=60, arm_r=60), Pose(emotion="neutral", mouth=0.8),
             Pose(emotion="surprised", arm_l=140, arm_r=140)]
    sheet = Image.new("RGBA", (size * len(poses), int(size * 1.25)), (250, 248, 242, 255))
    d = ImageDraw.Draw(sheet)
    for i, pose in enumerate(poses):
        spr = render_character(spec, pose, int(size * 0.82), outline_hex, outline_w, shading, facing=1 if i % 2 == 0 else -1)
        sheet.alpha_composite(spr, (i * size + (size - spr.width) // 2, int(size * 0.98) - spr.height))
    sw = size // 6
    for j, (name, col) in enumerate(spec.colors.items()):
        x = 20 + j * (sw + 10)
        d.rectangle([x, int(size * 1.05), x + sw, int(size * 1.05) + sw // 2], fill=hex_rgba(col), outline=(60, 60, 60, 255))
    return sheet


def soft_shadow(width: int, alpha: int = 70) -> Image.Image:
    h = max(4, width // 6)
    img = Image.new("RGBA", (width, h), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse([0, 0, width - 1, h - 1], fill=(0, 0, 0, alpha))
    return img.filter(ImageFilter.GaussianBlur(h / 4))


def blend_hex(a: str, b: str, t: float) -> str:
    r = mix(hex_rgba(a), hex_rgba(b), t)
    return "#{:02X}{:02X}{:02X}".format(*r[:3])
