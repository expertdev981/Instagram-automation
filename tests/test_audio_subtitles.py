import numpy as np

from studio.audio import music, sfx
from studio.audio.mixer import Placement, mixdown, write_mix
from studio.audio.tts import PlaceholderTTS, envelope
from studio.render.subtitles import ass_colour, build_cues, write_ass
from studio.render.encoder import run as ffmpeg
from studio.schemas import MusicDirection, SubtitleStyle, TimedLine


def test_music_is_finite_and_sized():
    md = MusicDirection(mode="raga_bhupali", tempo_bpm=90, instruments=["tanpura", "flute", "tabla"])
    x = music.compose(md, 12.0, [(0, "hook"), (6, "climax")], seed=1)
    assert len(x) == 12 * music.SR and np.isfinite(x).all() and 0.3 < np.abs(x).max() <= 0.61
    y = music.compose(MusicDirection(mode="lullaby", tempo_bpm=70, meter=3, instruments=["music_box", "pad"]), 5, [], 2)
    assert np.abs(y).max() > 0.1


def test_all_sfx_render():
    for name in ["pop", "boing", "whoosh", "chime", "sparkle", "footsteps", "thump", "crack", "splash", "water", "rain",
                 "wind", "birds", "creak", "crickets"]:
        s = sfx.make(name, 3)
        assert len(s) > 1000 and np.isfinite(s).all() and np.abs(s).max() <= 1.0


def test_ducking_and_loudnorm(tmp_path):
    voice = PlaceholderTTS().synth("Hello little friend, how are you today", "af_heart", 1.0, 1.0, tmp_path)
    assert not voice.publishable
    m = np.full(10 * 48000, 0.5, np.float32)
    out = mixdown(10.0, [Placement(2.0, voice.samples)], [], m, music_gain=0.3)
    music_only = mixdown(10.0, [], [], m, music_gain=0.3)
    voice_track = mixdown(10.0, [Placement(2.0, voice.samples)], [], None)
    ducked = out - voice_track  # music component of the full mix
    mid = slice(int((2.0 + voice.duration / 2) * 48000), int((2.0 + voice.duration / 2 + 0.2) * 48000))
    assert np.abs(ducked[mid]).mean() < 0.5 * np.abs(music_only[mid]).mean()  # music ducked under speech
    assert np.abs(out[int(9.0 * 48000):int(9.5 * 48000)]).mean() > 0.12  # music alone, not ducked
    path = tmp_path / "mix.wav"
    write_mix(path, out, -14.0, -1.5)
    proc = ffmpeg(["-i", str(path), "-af", "ebur128", "-f", "null", "-"])
    lufs = float(proc.stderr.split("I:")[-1].split("LUFS")[0])
    assert abs(lufs + 14.0) < 1.0


def test_envelope_tracks_speech():
    t = np.arange(48000) / 48000
    sig = (np.sin(2 * np.pi * 200 * t) * (t > 0.5)).astype(np.float32)
    env = envelope(sig, 30)
    assert env[:10].max() == 0 and env[20:].mean() > 0.5


def test_subtitle_wrapping_overflow_and_ass(tmp_path):
    style = SubtitleStyle(font="Andika", karaoke=True)
    lines = [TimedLine(line_id="l1", speaker="narrator", start=0, end=3,
                       text="Once upon a time there was a very small rabbit who loved carrots more than anything in the world"),
             TimedLine(line_id="l2", speaker="pip", start=3.5, end=5, text="Hello!")]
    cues, px = build_cues(lines, style, 1080, 1920, max_lines=2)
    assert len(cues) >= 3 and all(c.fits and len(c.lines) <= 2 for c in cues)
    assert abs(sum(c.end - c.start for c in cues if c.speaker == "narrator") - 3.0) < 1e-6
    write_ass(tmp_path / "s.ass", cues, style, 1080, 1920, px)
    txt = (tmp_path / "s.ass").read_text()
    assert "PlayResX: 1080" in txt and r"\k" in txt and "Style: Kids,Andika" in txt
    assert ass_colour("#FF8000") == "&H000080FF"
