"""Platform exports: one 9:16 master serves Instagram Reels and YouTube Shorts;
the recomposed 16:9 cut serves YouTube long-form. Generates covers, thumbnails
and platform metadata within each platform's limits."""
from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw, ImageFont

from ..agents import prompts
from ..creative.library import FONTS
from ..render.color import hex_rgba
from ..render.encoder import run as ffmpeg
from ..safety import scan_text
from ..schemas import CharacterBible, CreativeDirection, ExportSet, PlatformExport, PlatformMetadata, RenderSet, Story

if TYPE_CHECKING:
    from ..context import StudioContext

FONT_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"
BASE_TAGS = ["kidsstories", "storytime", "animatedstory", "kidsanimation", "storiesforkids", "moralstories"]
GENRE_TAGS = {"bedtime": ["bedtimestories", "bedtimestory"], "indian_folktale": ["indianfolktales", "folktales"],
              "fairy_tale": ["fairytales"], "educational": ["learningforkids"], "funny": ["funnystories"],
              "animal_adventure": ["animalstories"], "friendship": ["friendshipstories"], "fantasy": ["fantasystories"]}
IG_MAX_HASHTAGS = 30
IG_CAPTION_MAX = 2200
YT_DESC_MAX = 5000
YT_TAGS_MAX_CHARS = 480


def _clean_tag(t: str) -> str:
    return re.sub(r"[^a-z0-9]", "", t.lower())


def offline_metadata(story: Story) -> PlatformMetadata:
    tags = BASE_TAGS + GENRE_TAGS.get(story.genre, []) + [_clean_tag(story.value)]
    hero = story.characters[0]
    desc = (f"{story.title}\n\n{story.logline} A gentle animated story for children aged {story.age_band}.\n\n"
            f"Moral of the story: {story.moral}\n\nOriginal story and characters. Animated with the help of AI tools.")
    caption = (f"{story.title} 🌟\n\nA story to share with your little ones: {story.logline}\n\n"
               f"Moral: {story.moral}")
    return PlatformMetadata(
        youtube_short_title=f"{story.title} | A Story About {story.value.title()} #Shorts"[:100],
        youtube_long_title=f"{story.title} | Animated Story for Kids About {story.value.title()}"[:100],
        youtube_description=desc, youtube_tags=[t for t in tags] + [hero.species, "animated story", "kids story"],
        instagram_caption=caption, hashtags=tags)


def _font(name: str, px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / FONTS.get(name, "Andika-Bold.ttf")), px)


def _wrap(d: ImageDraw.ImageDraw, text: str, font, max_w: float) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = f"{cur} {w}".strip()
        if d.textlength(t, font=font) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def make_cover(video: Path, out: Path, at_s: float, title: str, direction: CreativeDirection, size: tuple[int, int]) -> Path:
    """Frame grab + bold title band (Reels cover / YouTube thumbnail)."""
    grab = out.with_suffix(".grab.png")
    ffmpeg(["-ss", f"{at_s:.2f}", "-i", str(video), "-frames:v", "1", str(grab)])
    img = Image.open(grab).convert("RGB")
    W, H = size
    scale = max(W / img.width, H / img.height)
    img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    img = img.crop(((img.width - W) // 2, (img.height - H) // 2, (img.width - W) // 2 + W, (img.height - H) // 2 + H))
    d = ImageDraw.Draw(img, "RGBA")
    pal = direction.palette
    px = int(min(W, H) * (0.12 if W > H else 0.09))
    font = _font(direction.subtitle.font, px)
    lines = _wrap(d, title, font, W * 0.88)[:3]
    block_h = int(len(lines) * px * 1.15 + px * 0.6)
    y0 = int(H * (0.08 if H > W else 0.06))
    d.rounded_rectangle([W * 0.04, y0, W * 0.96, y0 + block_h], radius=px // 3, fill=hex_rgba(pal.accents[0])[:3] + (215,))
    y = y0 + px * 0.3
    for line in lines:
        tw = d.textlength(line, font=font)
        d.text(((W - tw) / 2, y), line, font=font, fill=hex_rgba(pal.text), stroke_width=max(2, px // 14),
               stroke_fill=hex_rgba(pal.text_outline))
        y += px * 1.15
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, quality=90)
    grab.unlink(missing_ok=True)
    while out.stat().st_size > 2_000_000:  # YouTube thumbnail limit
        img = img.resize((int(img.width * 0.9), int(img.height * 0.9)))
        img.save(out, quality=82)
    return out


class Exporter:
    name = "publishing"

    def __init__(self, ctx: "StudioContext"):
        self.ctx = ctx

    def metadata(self, story: Story) -> PlatformMetadata:
        prompt = (f"Story: {story.model_dump_json(include={'title', 'logline', 'moral', 'genre', 'value', 'age_band', 'culture'})}\n"
                  "Write YouTube Shorts title (<=90 chars, include #Shorts), YouTube long-form title (<=95 chars), YouTube "
                  "description (<=1500 chars), up to 15 YouTube tags, an Instagram caption (<=600 chars) and up to 15 hashtags "
                  "without '#'.")
        md = self.ctx.llm.structured(agent="publishing", stage="export", system=prompts.PUBLISHING, prompt=prompt,
                                     schema=PlatformMetadata, offline=lambda: offline_metadata(story), cheap=True)
        # enforce safety + platform limits regardless of source
        texts = [md.youtube_short_title, md.youtube_long_title, md.youtube_description, md.instagram_caption]
        if any(f.severity == "critical" for t in texts for f in scan_text(t)):
            md = offline_metadata(story)
        md.hashtags = list(dict.fromkeys(_clean_tag(h) for h in md.hashtags if _clean_tag(h)))[:IG_MAX_HASHTAGS]
        tags, total = [], 0
        for t in dict.fromkeys(x.strip() for x in md.youtube_tags if x.strip()):
            if total + len(t) + 1 > YT_TAGS_MAX_CHARS:
                break
            tags.append(t)
            total += len(t) + 1
        md.youtube_tags = tags
        return md

    def export(self, story: Story, renders: RenderSet, direction: CreativeDirection, bible: CharacterBible,
               formats: list[str]) -> ExportSet:
        md = self.metadata(story)
        ws = self.ctx.workspace
        out: list[PlatformExport] = []
        by_cut = {r.cut: r for r in renders.outputs}
        hashtags_line = " ".join(f"#{h}" for h in md.hashtags)
        if "short" in by_cut and any(f in formats for f in ("reels", "shorts")):
            r = by_cut["short"]
            video = ws.abs(r.path)
            cover = make_cover(video, ws.path("exports", "cover_reels.jpg"), min(2.0, r.duration_s / 3), story.title, direction, (1080, 1920))
            self.ctx.record_asset(cover, "cover", "studio-exporter", "studio-original (generated)")
            if "reels" in formats:
                caption = f"{md.instagram_caption}\n\n{hashtags_line}"[:IG_CAPTION_MAX]
                out.append(PlatformExport(platform="instagram", format="reels", video_path=r.path, video_sha256=r.sha256,
                                          cover_path=ws.rel(cover), title=story.title[:100], caption=caption, hashtags=md.hashtags))
            if "shorts" in formats:
                title = md.youtube_short_title if "#shorts" in md.youtube_short_title.lower() else f"{md.youtube_short_title[:90]} #Shorts"
                out.append(PlatformExport(platform="youtube", format="shorts", video_path=r.path, video_sha256=r.sha256,
                                          cover_path=ws.rel(cover), title=title[:100], caption="",
                                          description=md.youtube_description[:YT_DESC_MAX], tags=md.youtube_tags, hashtags=md.hashtags[:3]))
        if "long" in by_cut and "longform" in formats:
            r = by_cut["long"]
            thumb = make_cover(ws.abs(r.path), ws.path("exports", "thumbnail_long.jpg"), 2.0, story.title, direction, (1280, 720))
            self.ctx.record_asset(thumb, "thumbnail", "studio-exporter", "studio-original (generated)")
            out.append(PlatformExport(platform="youtube", format="longform", video_path=r.path, video_sha256=r.sha256,
                                      cover_path=ws.rel(thumb), title=md.youtube_long_title[:100], caption="",
                                      description=md.youtube_description[:YT_DESC_MAX], tags=md.youtube_tags, hashtags=md.hashtags[:3]))
        return ExportSet(exports=out)
