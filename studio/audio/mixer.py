"""Mixer: places voice/SFX on the timeline, ducks music under speech, then
EBU R128 loudness-normalises with FFmpeg's two-pass loudnorm."""
from __future__ import annotations

import json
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


_JSON = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}", re.S)


def loudnorm(in_wav: Path, out_wav: Path, target_lufs: float = -14.0, true_peak: float = -1.5, lra: float = 11.0) -> dict:
    """Two-pass loudnorm; returns measured stats of the first pass."""
    proc = ffmpeg(["-i", str(in_wav), "-af", f"loudnorm=I={target_lufs}:TP={true_peak}:LRA={lra}:print_format=json",
                   "-f", "null", "-"])
    m = _JSON.search(proc.stderr)
    if not m:
        raise RuntimeError("loudnorm measurement failed")
    stats = json.loads(m.group(0))
    af = (f"loudnorm=I={target_lufs}:TP={true_peak}:LRA={lra}:measured_I={stats['input_i']}:"
          f"measured_TP={stats['input_tp']}:measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
          f"offset={stats['target_offset']}:linear=true,aresample={SR}")
    ffmpeg(["-i", str(in_wav), "-af", af, "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", str(out_wav)])
    return stats


def write_mix(path: Path, samples: np.ndarray, target_lufs: float, true_peak: float) -> dict:
    raw = path.with_suffix(".raw.wav")
    peak = np.abs(samples).max() or 1.0
    write_wav(raw, samples / peak * 0.89)
    stats = loudnorm(raw, path, target_lufs, true_peak)
    raw.unlink(missing_ok=True)
    return stats
