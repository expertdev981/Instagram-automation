"""Procedural sound effects (original, royalty-free by construction)."""
from __future__ import annotations

import numpy as np

SR = 48000


def _t(d: float) -> np.ndarray:
    return np.arange(int(d * SR)) / SR


def _dec(t: np.ndarray, tau: float) -> np.ndarray:
    return np.exp(-t / tau)


def _noise(n: int, rng: np.random.Generator) -> np.ndarray:
    return rng.normal(0, 1, n)


def _lowpass(x: np.ndarray, k: int) -> np.ndarray:
    if k <= 1:
        return x
    return np.convolve(x, np.ones(k) / k, mode="same")


def make(name: str, seed: int = 0, palette: str = "cartoon") -> np.ndarray:
    rng = np.random.default_rng(seed)
    if name == "pop":
        t = _t(0.12)
        s = np.sin(2 * np.pi * (900 - 3000 * t) * t) * _dec(t, 0.03)
    elif name == "boing":
        t = _t(0.6)
        s = np.sin(2 * np.pi * (180 + 120 * np.sin(2 * np.pi * 9 * t) * _dec(t, 0.25)) * t) * _dec(t, 0.25)
    elif name == "whoosh":
        t = _t(0.7)
        env = np.sin(np.pi * t / t[-1]) ** 2
        s = _lowpass(_noise(len(t), rng), 18) * env * 2.5
    elif name in ("chime", "sparkle"):
        t = _t(1.4)
        notes = [2093, 2637, 3136] if name == "chime" else [3520, 4186, 4699, 5274]
        s = sum(np.sin(2 * np.pi * f * t) * _dec(t, 0.5 / (i + 1)) * (1 if i == 0 else 0.6) * (t > i * 0.07)
                for i, f in enumerate(notes)) * 0.5
    elif name == "footsteps":
        out = np.zeros(int(1.2 * SR))
        for k in range(4):
            t = _t(0.08)
            step = _lowpass(_noise(len(t), rng), 6) * _dec(t, 0.02) * 1.2
            i = int(k * 0.28 * SR)
            out[i:i + len(step)] += step
        s = out
    elif name == "thump":
        t = _t(0.35)
        s = np.sin(2 * np.pi * (90 - 60 * t) * t) * _dec(t, 0.09) * 1.4
    elif name == "crack":
        t = _t(0.25)
        s = _noise(len(t), rng) * _dec(t, 0.015) + np.sin(2 * np.pi * 1200 * t) * _dec(t, 0.01)
    elif name == "splash":
        t = _t(0.8)
        s = _lowpass(_noise(len(t), rng), 4) * _dec(t, 0.18) * (1 + np.sin(2 * np.pi * 30 * t) * 0.3)
    elif name in ("water", "rain", "wind"):
        t = _t(3.0)
        k = {"water": 10, "rain": 3, "wind": 40}[name]
        mod = 0.6 + 0.4 * np.sin(2 * np.pi * (0.3 if name == "wind" else 2.0) * t)
        s = _lowpass(_noise(len(t), rng), k) * mod * (0.35 if name != "wind" else 1.2)
        fade = int(0.4 * SR)
        s[:fade] *= np.linspace(0, 1, fade)
        s[-fade:] *= np.linspace(1, 0, fade)
    elif name == "birds":
        out = np.zeros(int(2.5 * SR))
        for k in range(5):
            t = _t(0.12)
            f0 = rng.uniform(2500, 4200)
            chirp = np.sin(2 * np.pi * (f0 + 1500 * t / t[-1]) * t) * np.sin(np.pi * t / t[-1])
            i = int(rng.uniform(0, 2.3) * SR)
            out[i:i + len(chirp)] += chirp * 0.4
        s = out
    elif name == "creak":
        t = _t(0.9)
        s = np.sign(np.sin(2 * np.pi * (60 + 30 * np.sin(2 * np.pi * 1.5 * t)) * t)) * _dec(t, 0.5) * 0.25
        s = _lowpass(s, 8)
    elif name == "crickets":
        t = _t(2.0)
        s = np.sin(2 * np.pi * 4500 * t) * (np.sin(2 * np.pi * 30 * t) > 0.6) * (np.sin(2 * np.pi * 1.5 * t) > 0) * 0.15
    else:
        t = _t(0.2)
        s = np.sin(2 * np.pi * 660 * t) * _dec(t, 0.05)
    s = np.asarray(s, np.float32)
    peak = np.abs(s).max() or 1.0
    gain = {"cartoon": 0.8, "magical": 0.7, "natural": 0.6, "minimal": 0.45}.get(palette, 0.6)
    return (s / peak * gain).astype(np.float32)


AMBIENCE = {"forest": "birds", "jungle": "birds", "meadow": "birds", "garden": "birds", "river": "water",
            "beach": "water", "night_sky": "crickets"}
