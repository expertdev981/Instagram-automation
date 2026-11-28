"""Colour helpers (RGBA tuples)."""
from __future__ import annotations

from functools import lru_cache

RGBA = tuple[int, int, int, int]


@lru_cache(maxsize=4096)
def hex_rgba(h: str | None) -> RGBA:
    if not h:
        return (0, 0, 0, 255)
    h = h.lstrip("#")
    if len(h) == 6:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)
    if len(h) == 8:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16))
    raise ValueError(f"bad colour {h!r}")


def mix(a: RGBA, b: RGBA, t: float) -> RGBA:
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(4))  # type: ignore[return-value]


def lighten(c: RGBA, t: float) -> RGBA:
    return mix(c, (255, 255, 255, c[3]), t)


def darken(c: RGBA, t: float) -> RGBA:
    return mix(c, (0, 0, 0, c[3]), t)


def with_alpha(c: RGBA, a: int) -> RGBA:
    return (c[0], c[1], c[2], a)


def to_hex(c: RGBA) -> str:
    return "#{:02X}{:02X}{:02X}".format(*c[:3])


def luminance(c: RGBA) -> float:
    def ch(v: int) -> float:
        v = v / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c[0]) + 0.7152 * ch(c[1]) + 0.0722 * ch(c[2])


def contrast(a: RGBA, b: RGBA) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)
