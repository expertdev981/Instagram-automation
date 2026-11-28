"""Procedural background-music composer.

Every note is synthesised by this module, so the music is original and the
provenance is unambiguous. The creative direction chooses mode, tempo, meter,
instrumentation and energy; scene beats shape intensity across the track.
"""
from __future__ import annotations

import math

import numpy as np

from ..schemas import MusicDirection

SR = 48000

MODES = {
    "major": [0, 2, 4, 5, 7, 9, 11], "lydian": [0, 2, 4, 6, 7, 9, 11], "mixolydian": [0, 2, 4, 5, 7, 9, 10],
    "dorian": [0, 2, 3, 5, 7, 9, 10], "pentatonic": [0, 2, 4, 7, 9], "raga_bhupali": [0, 2, 4, 7, 9],
    "lullaby": [0, 2, 4, 5, 7, 9, 11],
}
PROGRESSIONS = {
    "major": [0, 4, 5, 3], "lydian": [0, 1, 0, 4], "mixolydian": [0, 6, 3, 0], "dorian": [0, 3, 0, 4],
    "pentatonic": [0, 3, 1, 4], "lullaby": [0, 3, 0, 4], "raga_bhupali": [0, 0, 0, 0],
}
BEAT_ENERGY = {"hook": 0.6, "setup": 0.45, "inciting": 0.6, "rising": 0.7, "climax": 1.0, "resolution": 0.6,
               "moral": 0.45, "outro": 0.5}


def midi_hz(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def _env(n: int, attack: float, release: float) -> np.ndarray:
    a, r = max(1, int(attack * SR)), max(1, int(release * SR))
    e = np.ones(n, np.float32)
    e[: min(a, n)] = np.linspace(0, 1, min(a, n))
    if r < n:
        e[-r:] *= np.linspace(1, 0, r)
    return e


def _decay(n: int, tau: float) -> np.ndarray:
    return np.exp(-np.arange(n) / (tau * SR)).astype(np.float32)


def voice(inst: str, freq: float, dur: float, vel: float, rng: np.random.Generator) -> np.ndarray:
    n = max(1, int(dur * SR))
    t = np.arange(n, dtype=np.float32) / SR
    if inst in ("pluck", "harp"):
        tau = 0.35 if inst == "pluck" else 0.9
        sig = sum((0.6 / k) * np.sin(2 * np.pi * freq * k * t) * _decay(n, tau / k ** 0.7) for k in range(1, 7))
        sig *= _env(n, 0.003, 0.05)
    elif inst in ("marimba", "woodblock"):
        f = freq if inst == "marimba" else 900
        sig = (np.sin(2 * np.pi * f * t) + 0.25 * np.sin(2 * np.pi * f * 3.93 * t) * _decay(n, 0.04)) * _decay(n, 0.25 if inst == "marimba" else 0.03)
    elif inst in ("glockenspiel", "music_box", "celesta"):
        tau = {"glockenspiel": 0.7, "music_box": 0.9, "celesta": 0.6}[inst]
        sig = (np.sin(2 * np.pi * freq * 2 * t) + 0.35 * np.sin(2 * np.pi * freq * 5.4 * t) * _decay(n, 0.1)
               + 0.15 * np.sin(2 * np.pi * freq * 8.9 * t) * _decay(n, 0.05)) * _decay(n, tau) * 0.6
    elif inst == "flute":
        vib = 1 + 0.006 * np.sin(2 * np.pi * 5.2 * t)
        phase = 2 * np.pi * np.cumsum(freq * vib) / SR
        breath = rng.normal(0, 0.03, n).astype(np.float32)
        sig = (np.sin(phase) + 0.18 * np.sin(2 * phase) + 0.05 * np.sin(3 * phase)) * 0.7 + breath * 0.3
        sig *= _env(n, 0.06, 0.12)
    elif inst == "strings":
        vib = 1 + 0.004 * np.sin(2 * np.pi * 5.5 * t)
        phase = 2 * np.pi * np.cumsum(freq * vib) / SR
        sig = sum((0.5 / k) * np.sin(k * phase) for k in range(1, 9)) * _env(n, 0.25, 0.3) * 0.6
    elif inst == "pad":
        sig = sum(np.sin(2 * np.pi * freq * d * t) for d in (0.997, 1.0, 1.004)) / 3 * _env(n, 0.6, 0.8) * 0.8
    elif inst == "bass":
        sig = (np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(4 * np.pi * freq * t)) * _decay(n, 0.6) * _env(n, 0.01, 0.08)
    elif inst == "tanpura":
        sig = np.zeros(n, np.float32)
        for k in range(1, 13):
            jw = 1 + 0.0015 * k * np.sin(2 * np.pi * 0.7 * t)
            sig += (0.7 / k) * np.sin(2 * np.pi * freq * k * jw * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.35 * k * t))
        sig *= _env(n, 0.05, 0.6) * _decay(n, 2.5) * 0.35
    elif inst == "shaker":
        sig = rng.normal(0, 1, n).astype(np.float32)
        sig = np.diff(sig, prepend=0) * _decay(n, 0.025) * 0.25
    else:
        sig = np.sin(2 * np.pi * freq * t) * _env(n, 0.01, 0.1)
    return (sig * vel).astype(np.float32)


def _tabla(kind: str, root_hz: float, rng: np.random.Generator) -> np.ndarray:
    n = int(0.45 * SR)
    t = np.arange(n) / SR
    if kind == "dha":  # both drums
        bay = np.sin(2 * np.pi * (70 + 40 * (1 - np.exp(-t * 8))) * t) * _decay(n, 0.25)
        day = np.sin(2 * np.pi * root_hz * 2 * t) * _decay(n, 0.18)
        return (0.6 * bay + 0.45 * day).astype(np.float32)
    if kind == "dhin":
        return (np.sin(2 * np.pi * root_hz * 2 * t) * _decay(n, 0.3) * 0.5).astype(np.float32)
    return (np.sin(2 * np.pi * root_hz * 2.02 * t) * _decay(n, 0.06) * 0.35
            + rng.normal(0, 0.05, n) * _decay(n, 0.02)).astype(np.float32)


def compose(md: MusicDirection, duration: float, sections: list[tuple[float, str]], seed: int) -> np.ndarray:
    """sections: list of (start_seconds, beat) used to shape energy."""
    rng = np.random.default_rng(seed)
    n = int(duration * SR) + SR
    mix = np.zeros(n, np.float32)
    scale = MODES[md.mode]
    prog = PROGRESSIONS[md.mode]
    beat_s = 60.0 / md.tempo_bpm
    bar_s = beat_s * md.meter
    root = md.root_midi
    insts = md.instruments

    def energy_at(t: float) -> float:
        e = 0.5
        for start, beat in sections:
            if t >= start:
                e = BEAT_ENERGY.get(beat, 0.5)
        return e * (0.6 + 0.8 * md.energy)

    def add(sig: np.ndarray, at: float, gain: float) -> None:
        i = int(at * SR)
        if i >= n:
            return
        j = min(n, i + len(sig))
        mix[i:j] += sig[: j - i] * gain

    def degree(d: int, octave: int = 0) -> int:
        return root + scale[d % len(scale)] + 12 * (d // len(scale) + octave)

    bars = int(math.ceil(duration / bar_s)) + 1
    melody_pos = rng.integers(0, len(scale))
    motif = [int(x) for x in rng.integers(-2, 3, size=md.meter * 2)]
    for b in range(bars):
        t0 = b * bar_s
        e = energy_at(t0)
        chord_deg = prog[b % len(prog)]
        chord = [degree(chord_deg), degree(chord_deg + 2), degree(chord_deg + 4)]
        if md.mode == "raga_bhupali":
            if b % 2 == 0:
                for k, m in enumerate([root - 5, root, root, root - 12]):
                    add(voice("tanpura", midi_hz(m), bar_s * 2.2, 0.5, rng), t0 + k * bar_s / 2, 0.18)
        else:
            if "pad" in insts or "strings" in insts:
                inst = "strings" if "strings" in insts else "pad"
                for m in chord:
                    add(voice(inst, midi_hz(m - 12), bar_s * 1.05, 0.5, rng), t0, 0.07 + 0.05 * e)
            if "bass" in insts:
                for k in range(0, md.meter, 2 if md.meter == 4 else 3):
                    add(voice("bass", midi_hz(chord[0] - 24), beat_s * 1.8, 0.8, rng), t0 + k * beat_s, 0.22 * e)
        # melody (phrase A/B repetition for musicality)
        lead = next((i for i in ("flute", "music_box", "celesta", "glockenspiel", "marimba", "pluck", "harp") if i in insts), "pluck")
        phrase = b % 4
        steps = md.meter * 2 if md.tempo_bpm < 100 else md.meter * 2
        for k in range(steps):
            if rng.random() < (0.35 - 0.2 * e) or (phrase == 3 and k > steps // 2):
                continue
            if phrase in (0, 2):
                melody_pos = int(np.clip(melody_pos + motif[k % len(motif)], 0, len(scale) * 2 - 1))
            else:
                melody_pos = int(np.clip(melody_pos + rng.integers(-2, 3), 0, len(scale) * 2 - 1))
            m = degree(melody_pos, 1 if lead in ("music_box", "celesta", "glockenspiel") else 0)
            dur = beat_s / 2 * (2 if rng.random() < 0.25 else 1)
            add(voice(lead, midi_hz(m), dur * 1.6, 0.5 + 0.3 * e, rng), t0 + k * beat_s / 2, 0.16)
        if "harp" in insts and b % 2 == 1:
            for k, m in enumerate(chord + [chord[0] + 12]):
                add(voice("harp", midi_hz(m), 1.2, 0.5, rng), t0 + k * beat_s / 4, 0.08)
        if "shaker" in insts and e > 0.45:
            for k in range(md.meter * 2):
                add(voice("shaker", 0, 0.12, 0.6 + 0.4 * (k % 2 == 0), rng), t0 + k * beat_s / 2, 0.1 * e)
        if "woodblock" in insts and e > 0.5:
            for k in range(md.meter):
                add(voice("woodblock", 0, 0.08, 0.6, rng), t0 + k * beat_s, 0.08)
        if "tabla" in insts:
            pattern = ["dha", "dhin", "dhin", "dha"] if md.meter == 4 else ["dha", "ta", "dhin"]
            for k, stroke in enumerate(pattern):
                add(_tabla(stroke, midi_hz(root), rng), t0 + k * beat_s, 0.28 * e)
    mix = mix[: int(duration * SR)]
    fade = min(len(mix), int(1.5 * SR))
    mix[:fade] *= np.linspace(0, 1, fade)
    mix[-fade:] *= np.linspace(1, 0, fade)
    peak = np.abs(mix).max() or 1.0
    return (mix / peak * 0.6).astype(np.float32)
