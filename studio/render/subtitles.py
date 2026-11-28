"""Subtitle layout and ASS/SRT generation.

Text is the exact script line. Wrapping is measured with the real font at the
real pixel size, so overflow is detected before rendering, not after.
"""
from __future__ import annotations

from pathlib import Path

from PIL import ImageFont

from ..creative.library import FONTS
from ..schemas import SubtitleCue, SubtitleStyle, SubtitleTrack, Timeline, TimedLine
from .color import hex_rgba

FONT_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"
BOLD_FILES = {"Andika-Bold.ttf", "Mali-Bold.ttf", "ComicNeue-Bold.ttf", "Kalam-Bold.ttf", "CinzelDecorative-Bold.ttf"}


def ass_colour(hex_colour: str) -> str:
    r, g, b, a = hex_rgba(hex_colour)
    return f"&H{255 - a:02X}{b:02X}{g:02X}{r:02X}"


def font_px(style: SubtitleStyle, width: int, height: int) -> int:
    vertical = height > width
    return max(10, int(round(style.size_pct * (height if vertical else height * 1.25))))


def wrap(text: str, font: ImageFont.FreeTypeFont, max_w: float) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if font.getlength(trial) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _balanced_split(text: str, font, max_w: float, max_lines: int) -> list[list[str]]:
    """Split a long line into chunks of <= max_lines wrapped lines each."""
    words = text.split()
    chunks: list[list[str]] = []
    cur: list[str] = []
    for w in words:
        trial = cur + [w]
        if len(wrap(" ".join(trial), font, max_w)) <= max_lines:
            cur = trial
        else:
            chunks.append(wrap(" ".join(cur), font, max_w))
            cur = [w]
    if cur:
        chunks.append(wrap(" ".join(cur), font, max_w))
    return chunks


def build_cues(lines: list[TimedLine], style: SubtitleStyle, width: int, height: int, max_lines: int = 2) -> tuple[list[SubtitleCue], int]:
    px = font_px(style, width, height)
    font = ImageFont.truetype(str(FONT_DIR / FONTS.get(style.font, "Andika-Bold.ttf")), px)
    max_w = width * 0.86
    cues: list[SubtitleCue] = []
    for ln in lines:
        text = ln.text.upper() if style.uppercase else ln.text
        chunks = _balanced_split(text, font, max_w, max_lines)
        total_words = sum(len(" ".join(c).split()) for c in chunks) or 1
        t = ln.start
        span = max(0.4, ln.end - ln.start)
        for c in chunks:
            nw = len(" ".join(c).split())
            dur = span * nw / total_words
            fits = len(c) <= max_lines and all(font.getlength(x) <= max_w for x in c)
            cues.append(SubtitleCue(start=round(t, 3), end=round(t + dur, 3), text=" ".join(c), lines=c,
                                    speaker=ln.speaker, fits=fits))
            t += dur
    return cues, px


def _ts(t: float, sep: str = ".") -> str:
    h, rem = divmod(max(0.0, t), 3600)
    m, s = divmod(rem, 60)
    if sep == ",":
        return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int(round((s % 1) * 1000)):03d}"
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def write_ass(path: Path, cues: list[SubtitleCue], style: SubtitleStyle, width: int, height: int, px: int) -> None:
    vertical = height > width
    file = FONTS.get(style.font, "Andika-Bold.ttf")
    bold = -1 if file in BOLD_FILES else 0
    align, margin_v = 2, int(height * (0.24 if vertical else 0.08))
    if style.position == "bottom":
        margin_v = int(height * (0.18 if vertical else 0.05))
    elif style.position == "top":
        align, margin_v = 8, int(height * (0.14 if vertical else 0.06))
    outline = max(1, round(style.outline_px * px / 60))
    if style.box:
        border_style, outline_col, back_col = 3, ass_colour(style.box_color), ass_colour(style.box_color)
        outline = max(2, round(px * 0.18))
    else:
        border_style, outline_col, back_col = 1, ass_colour(style.outline_color), "&H80000000"
    primary = ass_colour(style.highlight_color) if style.karaoke else ass_colour(style.text_color)
    secondary = ass_colour(style.text_color)
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Kids,{style.font},{px},{primary},{secondary},{outline_col},{back_col},{bold},0,0,0,100,100,0,0,{border_style},{outline},{1 if not style.box else 0},{align},{int(width * 0.07)},{int(width * 0.07)},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    for c in cues:
        body = r"\N".join(c.lines)
        if style.karaoke:
            words = c.text.split()
            total = sum(len(w) for w in words) or 1
            cs = max(1, int((c.end - c.start) * 100))
            parts = [f"{{\\k{max(1, int(cs * len(w) / total))}}}{w}" for w in words]
            # re-insert line breaks at the same word boundaries as the measured wrap
            out, idx = [], 0
            for li, line in enumerate(c.lines):
                n = len(line.split())
                out.append(" ".join(parts[idx: idx + n]))
                idx += n
            body = r"\N".join(out)
        anim = r"{\fad(90,90)\fscx88\fscy88\t(0,140,\fscx100\fscy100)}"
        events.append(f"Dialogue: 0,{_ts(c.start)},{_ts(c.end)},Kids,,0,0,0,,{anim}{body}")
    path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def write_srt(path: Path, cues: list[SubtitleCue]) -> None:
    blocks = [f"{i}\n{_ts(c.start, ',')} --> {_ts(c.end, ',')}\n" + "\n".join(c.lines) for i, c in enumerate(cues, 1)]
    path.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")


def make_track(timeline: Timeline, lines: list[TimedLine], style: SubtitleStyle, out_dir: Path, max_lines: int) -> SubtitleTrack:
    cues, px = build_cues(lines, style, timeline.width, timeline.height, max_lines)
    ass = out_dir / f"subtitles_{timeline.cut}.ass"
    srt = out_dir / f"subtitles_{timeline.cut}.srt"
    write_ass(ass, cues, style, timeline.width, timeline.height, px)
    write_srt(srt, cues)
    return SubtitleTrack(cut=timeline.cut, cues=cues, ass_path=str(ass), srt_path=str(srt), font=style.font, font_px=px)
