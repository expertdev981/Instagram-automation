"""Mixer: places voice/SFX on the timeline, ducks music under speech, then
loudness-normalises (EBU R128) with measured gain + a true-peak limiter."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..render.encoder import run as ffmpeg
from .tts import SR, write_wav


@dataclass
class Placement:
    start: float
    samples: np.ndarray
    gain: float = 1.0


def mixdown(total_s: float, voice: list[Placement], sfx: list[Placement], music: np.ndarray | None,
            music_gain: float = 0.32, duck_db: float = -11.0) -> np.ndarray:
    n = int(total_s * SR)
    v = np.zeros(n, np.float32)
    for p in voice:
        i = int(p.start * SR)
        j = min(n, i + len(p.samples))
        if j > i:
            v[i:j] += p.samples[: j - i] * p.gain
    fx = np.zeros(n, np.float32)
    for p in sfx:
        i = int(p.start * SR)
        j = min(n, i + len(p.samples))
        if j > i:
            fx[i:j] += p.samples[: j - i] * p.gain
    out = v + fx * 0.55
    if music is not None and len(music):
        m = np.zeros(n, np.float32)
        m[: min(n, len(music))] = music[:n]
        # sidechain: smoothed speech presence -> gain reduction
        hop = SR // 50
        k = max(1, n // hop)
        pres = np.abs(v[: k * hop]).reshape(k, hop).max(axis=1) > 0.02
        env = np.repeat(pres.astype(np.float32), hop)
        env = np.pad(env, (0, n - len(env)))
        kernel = np.ones(int(0.25 * SR), np.float32) / int(0.25 * SR)
        env = np.clip(np.convolve(env, kernel, mode="same") * 1.6, 0, 1)
        duck = 10 ** (duck_db / 20)
        m *= music_gain * (1 - env * (1 - duck))
        out = out + m
    return out


_I = re.compile(r"I:\s+(-?[\d.]+) LUFS")
_TP = re.compile(r"Peak:\s+(-?[\d.inf]+) dBFS")


def measure(path: Path) -> tuple[float, float]:
    """Integrated loudness (LUFS) and true peak (dBTP) via FFmpeg's EBU R128 meter."""
    err = ffmpeg(["-i", str(path), "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"]).stderr
    i, tp = _I.findall(err), _TP.findall(err)
    return (float(i[-1]) if i else -70.0, float(tp[-1]) if tp and tp[-1] not in ("-inf", "inf") else -70.0)


def loudnorm(in_wav: Path, out_wav: Path, target_lufs: float = -14.0, true_peak: float = -1.5, lra: float = 11.0) -> dict:
    """Deterministic loudness normalisation: exact gain to the target, then a true-peak limiter.

    FFmpeg's loudnorm silently falls back from linear to dynamic mode for some inputs (e.g. speech
    with music ducking) and can undershoot by >1 LU; measured gain + limiter is predictable.
    """
    measured_i, measured_tp = measure(in_wav)
    src = in_wav
    for attempt in range(2):
        gain = target_lufs - measured_i
        limit = 10 ** ((true_peak - 0.3) / 20)
        af = (f"volume={gain:.2f}dB,alimiter=limit={limit:.4f}:attack=5:release=60:level=false,"
              f"aresample={SR}")
        ffmpeg(["-i", str(src), "-af", af, "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", str(out_wav)])
        out_i, out_tp = measure(out_wav)
        if abs(out_i - target_lufs) <= 0.5 or attempt == 1:
            return {"input_i": measured_i, "input_tp": measured_tp, "output_i": out_i, "output_tp": out_tp}
        # limiter ate some loudness: compensate once from the original source
        measured_i -= (target_lufs - out_i)


def write_mix(path: Path, samples: np.ndarray, target_lufs: float, true_peak: float) -> dict:
    raw = path.with_suffix(".raw.wav")
    peak = np.abs(samples).max() or 1.0
    write_wav(raw, samples / peak * 0.89)
    stats = loudnorm(raw, path, target_lufs, true_peak)
    raw.unlink(missing_ok=True)
    return stats
