"""Text-to-speech providers.

- ``kokoro``: Kokoro-82M via kokoro-onnx (Apache-2.0 weights), CPU, default.
- ``elevenlabs``: premium cloud voices (pre-made/licensed voices only, no cloning).
- ``placeholder``: syllable-tone babble for tests; marked non-publishable so it can never be published.
"""
from __future__ import annotations

import hashlib
import io
import threading
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..render.encoder import run as ffmpeg

SR = 48000


@dataclass
class Speech:
    samples: np.ndarray   # float32 mono at SR
    provider: str
    voice: str
    publishable: bool
    model: str
    licence: str
    cost_usd: float = 0.0

    @property
    def duration(self) -> float:
        return len(self.samples) / SR


def write_wav(path: Path, samples: np.ndarray, sr: int = SR) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1 if pcm.ndim == 1 else pcm.shape[1])
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


def read_wav(path: Path) -> np.ndarray:
    import soundfile as sf
    data, sr = sf.read(str(path), dtype="float32", always_2d=False)
    if data.ndim > 1:
        data = data.mean(axis=1)
    if sr != SR:
        data = resample(data, sr, SR)
    return data.astype(np.float32)


def resample(x: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    if sr_in == sr_out:
        return x
    n_out = int(round(len(x) * sr_out / sr_in))
    t_in = np.arange(len(x)) / sr_in
    t_out = np.arange(n_out) / sr_out
    return np.interp(t_out, t_in, x).astype(np.float32)


def _pitch_shift(samples: np.ndarray, sr: int, pitch: float, tmp_dir: Path) -> np.ndarray:
    """Formant-naive pitch shift that preserves duration (asetrate + atempo) and resamples to 48 kHz."""
    src = tmp_dir / f".tts_{threading.get_ident()}_in.wav"
    dst = tmp_dir / f".tts_{threading.get_ident()}_out.wav"
    write_wav(src, samples, sr)
    af = f"aresample={SR}" if abs(pitch - 1) < 1e-3 else f"asetrate={int(sr * pitch)},aresample={SR},atempo={1 / pitch:.5f}"
    ffmpeg(["-i", str(src), "-af", af, "-ac", "1", str(dst)])
    out = read_wav(dst)
    src.unlink(missing_ok=True)
    dst.unlink(missing_ok=True)
    return out


class KokoroTTS:
    _lock = threading.Lock()
    _instance = None

    def __init__(self, model: Path, voices: Path):
        if not model.exists() or not voices.exists():
            raise FileNotFoundError(f"Kokoro model files missing: {model}, {voices} (see README: models)")
        with KokoroTTS._lock:
            if KokoroTTS._instance is None:
                from kokoro_onnx import Kokoro
                KokoroTTS._instance = Kokoro(str(model), str(voices))
        self.k = KokoroTTS._instance

    def voices(self) -> list[str]:
        return list(self.k.get_voices())

    def synth(self, text: str, voice: str, speed: float, pitch: float, tmp_dir: Path, lang: str = "en-us") -> Speech:
        if voice not in self.voices():
            voice = "af_heart"
        samples, sr = self.k.create(text, voice=voice, speed=float(np.clip(speed, 0.6, 1.4)), lang=lang)
        samples = _trim(np.asarray(samples, np.float32), sr)
        out = _pitch_shift(samples, sr, pitch, tmp_dir)
        return Speech(out, "kokoro", voice, True, "kokoro-82m-v1.0", "Apache-2.0")


class ElevenLabsTTS:
    """Premium voices. ``voice_map`` maps studio voice ids/roles to ElevenLabs voice ids."""

    URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice}"
    PRICE_PER_1K_CHARS = 0.18

    def __init__(self, api_key: str, voice_map: dict[str, str], model: str = "eleven_multilingual_v2"):
        self.key, self.voice_map, self.model = api_key, voice_map, model

    def synth(self, text: str, voice: str, speed: float, pitch: float, tmp_dir: Path, lang: str = "en-us") -> Speech:
        import httpx
        vid = self.voice_map.get(voice)
        if not vid:
            raise KeyError(f"no ElevenLabs voice mapped for {voice}")
        r = httpx.post(self.URL.format(voice=vid), params={"output_format": "pcm_24000"},
                       headers={"xi-api-key": self.key}, timeout=120,
                       json={"text": text, "model_id": self.model,
                             "voice_settings": {"stability": 0.5, "similarity_boost": 0.75, "speed": speed}})
        r.raise_for_status()
        samples = np.frombuffer(r.content, "<i2").astype(np.float32) / 32768
        out = _pitch_shift(_trim(samples, 24000), 24000, pitch, tmp_dir)
        return Speech(out, "elevenlabs", vid, True, self.model, "ElevenLabs commercial (paid plan)",
                      cost_usd=len(text) / 1000 * self.PRICE_PER_1K_CHARS)


class PlaceholderTTS:
    """Deterministic babble: one soft tone per syllable. Never publishable."""

    def synth(self, text: str, voice: str, speed: float, pitch: float, tmp_dir: Path, lang: str = "en-us") -> Speech:
        words = text.split()
        rng = np.random.default_rng(int(hashlib.sha256(f'{text}|{voice}'.encode()).hexdigest()[:8], 16))
        base = 180 * pitch * (1.0 + (sum(map(ord, voice)) % 7) * 0.06)
        chunks = []
        for w in words:
            syl = max(1, sum(1 for ch in w.lower() if ch in "aeiouy"))
            for _ in range(syl):
                dur = 0.13 / speed
                t = np.arange(int(SR * dur)) / SR
                f = base * rng.uniform(0.9, 1.25)
                env = np.sin(np.pi * t / dur) ** 2
                tone = (np.sin(2 * np.pi * f * t) + 0.4 * np.sin(4 * np.pi * f * t) + 0.2 * np.sin(6 * np.pi * f * t)) * env * 0.25
                chunks.append(tone.astype(np.float32))
            chunks.append(np.zeros(int(SR * 0.06 / speed), np.float32))
        chunks.append(np.zeros(int(SR * 0.15), np.float32))
        return Speech(np.concatenate(chunks), "placeholder", voice, False, "placeholder-babble", "n/a (test only)")


def _trim(x: np.ndarray, sr: int, thresh: float = 0.005, pad: float = 0.06) -> np.ndarray:
    idx = np.where(np.abs(x) > thresh)[0]
    if not len(idx):
        return x
    a = max(0, idx[0] - int(pad * sr))
    b = min(len(x), idx[-1] + int(pad * sr))
    return x[a:b]


def envelope(samples: np.ndarray, fps: int) -> np.ndarray:
    """Per-video-frame mouth-openness 0..1 from RMS, with attack/decay smoothing."""
    hop = SR // fps
    n = max(1, len(samples) // hop)
    rms = np.sqrt(np.mean(samples[: n * hop].reshape(n, hop) ** 2, axis=1))
    if rms.max() <= 0:
        return np.zeros(n, np.float32)
    v = np.clip(rms / (np.percentile(rms, 95) + 1e-6), 0, 1)
    out = np.zeros_like(v)
    for i, x in enumerate(v):
        prev = out[i - 1] if i else 0
        out[i] = prev + (x - prev) * (0.7 if x > prev else 0.45)
    out[out < 0.12] = 0
    return out.astype(np.float32)


def wav_bytes(samples: np.ndarray) -> bytes:
    buf = io.BytesIO()
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2")
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()
