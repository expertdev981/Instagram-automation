"""Creative Direction Engine + Style Memory.

Picks a coherent, story-appropriate creative direction while penalising
repetition across recent productions. Deterministic for a given production id
and history, so a resumed production always re-derives the same direction.
"""
from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass

from sqlalchemy import select

from ..config import CreativeConfig
from ..db import Database, StyleHistory
from ..schemas import CreativeDirection, MusicDirection, Story, SubtitleStyle
from .library import CAMERA_WEIGHTS, MUSIC_TEMPO, NARRATOR_VOICES, PALETTES, STYLES, StyleDef

DIMENSION_PENALTY = {"style": 0.9, "palette": 0.35, "font": 0.2, "music": 0.2, "transitions": 0.15, "camera": 0.1}
DECAY = 0.6

GENRE_NARRATION = {
    "bedtime": "soothing", "fairy_tale": "warm_storyteller", "moral": "warm_storyteller", "funny": "playful",
    "animal_adventure": "adventurous", "fantasy": "adventurous", "educational": "playful", "friendship": "warm_storyteller",
    "indian_folktale": "wise_elder", "cultural": "wise_elder",
}


class StyleMemory:
    def __init__(self, db: Database, window: int = 8):
        self.db, self.window = db, window

    def recent(self, exclude: str | None = None) -> list[dict[str, str]]:
        with self.db.session() as s:
            q = select(StyleHistory).order_by(StyleHistory.created_at.desc(), StyleHistory.id.desc())
            rows = [r for r in s.scalars(q.limit(self.window + 1)) if r.production_id != exclude]
        return [r.signature for r in rows[: self.window]]

    def record(self, production_id: str, direction: CreativeDirection) -> None:
        with self.db.session() as s:
            existing = s.scalars(select(StyleHistory).where(StyleHistory.production_id == production_id)).first()
            if existing:
                existing.signature = direction.signature()
            else:
                s.add(StyleHistory(production_id=production_id, signature=direction.signature()))


@dataclass
class Scored:
    style: StyleDef
    fit: float
    novelty_penalty: float
    total: float


def _rng(seed: str) -> random.Random:
    return random.Random(int(hashlib.sha256(seed.encode()).hexdigest()[:16], 16))


def recency_penalty(history: list[dict[str, str]], dim: str, value: str) -> float:
    return sum(DECAY ** age for age, sig in enumerate(history) if sig.get(dim) == value)


def _story_mood(story: Story) -> set[str]:
    words = " ".join(s.mood for s in story.scenes).lower()
    moods = set()
    for key, tags in {"calm": ("calm", "gentle", "peace", "quiet"), "sleepy": ("sleep", "dream", "night"),
                      "playful": ("fun", "silly", "playful", "giggl"), "excited": ("excit", "thrill"),
                      "wonder": ("magic", "wonder", "awe"), "brave": ("brave", "courage", "bold"),
                      "tender": ("warm", "love", "tender", "care")}.items():
        if any(t in words for t in tags):
            moods.add(key)
    return moods


def score_styles(story: Story, history: list[dict[str, str]], prefs: CreativeConfig, seed: str) -> list[Scored]:
    rng = _rng(seed)
    moods = _story_mood(story)
    out: list[Scored] = []
    for style in STYLES.values():
        if prefs.allowed_styles and style.id not in prefs.allowed_styles:
            continue
        if style.id in prefs.blocked_styles:
            continue
        fit = 1.0 if story.genre in style.genres else 0.35
        if story.culture != "universal" and story.culture in style.cultures:
            fit += 0.6
        elif style.cultures and story.culture not in style.cultures and story.culture != "universal":
            fit -= 0.1
        if style.id == "indian_traditional" and story.culture != "indian":
            fit -= 0.5  # reserve culturally specific art for matching stories
        fit += 0.2 * len(moods & set(style.moods))
        if story.genre == "bedtime" and style.pacing == "brisk":
            fit -= 0.6
        if story.age_band == "2-4" and style.camera_language == "cinematic":
            fit -= 0.3
        fit *= prefs.style_weights.get(style.id, 1.0)
        penalty = DIMENSION_PENALTY["style"] * recency_penalty(history, "style", style.id)
        total = fit - penalty + rng.uniform(0, 0.12)
        out.append(Scored(style, round(fit, 3), round(penalty, 3), round(total, 3)))
    if not out:
        raise ValueError("no styles allowed by current preferences")
    return sorted(out, key=lambda s: s.total, reverse=True)


def _least_recent(options, history, dim, rng, key=lambda o: o):
    scored = [(recency_penalty(history, dim, key(o)) + rng.uniform(0, 0.05), o) for o in options]
    return min(scored, key=lambda t: t[0])[1]


def direct(story: Story, production_id: str, memory: StyleMemory, prefs: CreativeConfig) -> CreativeDirection:
    history = memory.recent(exclude=production_id)
    rng = _rng(production_id + story.title)
    if prefs.pinned_style and prefs.pinned_style in STYLES:
        style = STYLES[prefs.pinned_style]
        ranking = [Scored(style, 1.0, 0.0, 1.0)]
    else:
        ranking = score_styles(story, history, prefs, production_id)
        style = ranking[0].style

    night_heavy = sum(1 for s in story.scenes if s.time_of_day == "night") > len(story.scenes) / 2
    families = list(style.palette_families)
    if night_heavy and "night" in families:
        families = ["night"] + [f for f in families if f != "night"]
    candidates = [p for p in PALETTES.values() if p.family in families]
    if story.culture == "indian":
        candidates = [p for p in candidates if p.family in ("indian", "earthy", "warm")] or candidates
    palette = _least_recent(candidates, history, "palette", rng, key=lambda p: p.family)

    font = _least_recent(style.fonts, history, "font", rng)
    title_font = rng.choice(style.title_fonts)
    n_trans = min(len(style.transitions), 2 + rng.randint(0, 1))
    transitions = sorted(rng.sample(list(style.transitions), n_trans))
    if story.genre == "bedtime":
        transitions = sorted(set(transitions) & {"fade", "dissolve", "fadeblack", "fadewhite"} or {"fade", "dissolve"})

    music_modes = list(style.music_modes)
    if story.genre == "bedtime":
        music_modes = ["lullaby"] + [m for m in music_modes if m != "lullaby"]
    if story.culture == "indian":
        music_modes = ["raga_bhupali"] + [m for m in music_modes if m != "raga_bhupali"]
    music_mode = music_modes[0] if story.genre == "bedtime" or story.culture == "indian" else \
        _least_recent(music_modes, history, "music", rng)
    pacing = "slow" if story.genre == "bedtime" else style.pacing
    if story.age_band == "2-4" and pacing == "brisk":
        pacing = "medium"
    lo, hi = MUSIC_TEMPO[pacing]
    instruments = list(style.instruments)
    if story.culture == "indian" and "tanpura" not in instruments:
        instruments = ["tanpura", "flute", "tabla"] + instruments[:1]
    music = MusicDirection(mode=music_mode, tempo_bpm=rng.randint(lo, hi), meter=3 if music_mode == "lullaby" else 4,
                           instruments=instruments, energy={"slow": 0.3, "medium": 0.5, "brisk": 0.7}[pacing],
                           root_midi=rng.choice([57, 58, 60, 62, 63, 65]))

    narration = GENRE_NARRATION.get(story.genre, "warm_storyteller")
    narrator_voice = rng.choice(NARRATOR_VOICES[narration])
    sub = SubtitleStyle(
        font=font, text_color=palette.text, outline_color=palette.text_outline,
        box=bool(style.subtitle.get("box")), karaoke=bool(style.subtitle.get("karaoke")) and story.age_band != "2-4",
        position=style.subtitle.get("position", "lower_third"), highlight_color=palette.accents[1],
        size_pct=0.056 if story.age_band == "2-4" else 0.05,
    )
    particles = {"bedtime": "fireflies", "fantasy": "sparkles", "fairy_tale": "sparkles"}.get(story.genre, "none")
    rendering = style.rendering.model_copy()
    top = ranking[:3]
    rationale = (f"Chose '{style.name}' for a {story.genre.replace('_', ' ')} story ({story.culture}, ages {story.age_band}). "
                 + "Ranking: " + ", ".join(f"{s.style.id} fit={s.fit} repeat_penalty={s.novelty_penalty}" for s in top)
                 + f". Palette '{palette.name}', font '{font}', music '{music_mode}' @ {music.tempo_bpm} bpm, "
                 f"transitions {transitions}, narration '{narration}' ({narrator_voice}).")
    return CreativeDirection(
        style_id=style.id, style_name=style.name, rendering=rendering, palette=palette, title_font=title_font,
        subtitle=sub, composition=style.composition, camera_language=style.camera_language,
        camera_moves=CAMERA_WEIGHTS[style.camera_language], transitions=transitions, narration_style=narration,
        narrator_voice=narrator_voice, speech_speed=0.92 if pacing == "slow" else 1.0, music=music,
        sfx_palette=style.sfx_palette, pacing=pacing, particles=particles, rationale=rationale,
    )
