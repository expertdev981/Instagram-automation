"""Typed contracts for every pipeline stage.

These models are (a) the JSON files written into each production workspace,
(b) the structured-output schemas the LLM agents must satisfy, and (c) the
validation boundary between stages.
"""
from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, Field, field_validator

AgeBand = Literal["2-4", "5-8", "8-10"]
Genre = Literal[
    "moral", "bedtime", "animal_adventure", "fairy_tale", "educational",
    "friendship", "funny", "fantasy", "indian_folktale", "cultural",
]
Value = Literal[
    "honesty", "kindness", "courage", "sharing", "patience", "teamwork", "gratitude",
    "perseverance", "respect", "responsibility", "curiosity", "empathy", "forgiveness",
]
FormatName = Literal["reels", "shorts", "longform"]
Emotion = Literal[
    "neutral", "happy", "sad", "surprised", "worried", "excited", "calm",
    "proud", "sleepy", "curious", "grumpy",
]
Beat = Literal["hook", "setup", "inciting", "rising", "climax", "resolution", "moral", "outro"]
TimeOfDay = Literal["dawn", "day", "sunset", "night"]
Action = Literal[
    "idle", "talk", "walk_in", "walk_out", "walk_across", "run", "jump", "hop", "wave",
    "nod", "shake_head", "cheer", "think", "sleep", "look_around", "bow", "dance", "sit",
]
ShotType = Literal["establishing", "wide", "medium", "close_up", "two_shot", "insert"]
CameraMove = Literal[
    "static", "push_in", "pull_out", "pan_left", "pan_right", "tilt_up", "tilt_down",
    "follow", "drift", "shake_gentle",
]
Cut = Literal["short", "long"]  # short = 9:16 master (reels + shorts), long = 16:9


def stable_hash(obj: object) -> str:
    """SHA-256 of a canonical JSON serialisation (pydantic models supported)."""
    if isinstance(obj, BaseModel):
        obj = obj.model_dump(mode="json")
    blob = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


# --------------------------------------------------------------------------- stage 1-2
class TopicBrief(BaseModel):
    topic_id: str
    title: str = Field(description="Working title, original, no franchise names")
    genre: Genre
    value: Value
    moral: str = Field(description="One-sentence moral, phrased positively for children")
    age_band: AgeBand
    culture: str = Field(default="universal", description="e.g. universal, indian, west_african, japanese")
    setting: str = Field(description="Primary location, e.g. forest, village, river, garden, night_sky")
    keywords: list[str]
    target_duration_s: int
    formats: list[FormatName]
    language: str = "en"
    rationale: str = Field(description="Why this topic, given audience interest and content gaps")


class Fact(BaseModel):
    claim: str
    verified: bool
    note: str = ""


class ResearchNotes(BaseModel):
    themes: list[str]
    cultural_notes: list[str]
    facts_to_verify: list[Fact]
    originality_guardrails: list[str] = Field(description="What makes our retelling original")
    audience_hooks: list[str] = Field(description="Opening hook ideas for the first 3 seconds")
    avoid: list[str] = Field(description="Things to avoid for this topic and age band")


# --------------------------------------------------------------------------- stage 3
class CharacterSketch(BaseModel):
    char_id: str = Field(description="lowercase slug, e.g. 'pip'")
    name: str
    species: str = Field(description="animal species or 'child'")
    personality: str
    role: Literal["protagonist", "friend", "mentor", "rival", "supporting"]
    voice_hint: str = Field(description="e.g. 'small, bright, quick'")


class Line(BaseModel):
    line_id: str
    speaker: str = Field(description="'narrator' or a char_id")
    text: str
    emotion: Emotion = "neutral"


class StoryScene(BaseModel):
    scene_id: str
    beat: Beat
    summary: str
    setting: str
    time_of_day: TimeOfDay = "day"
    characters: list[str]
    action: str = Field(description="What visibly happens")
    mood: str
    lines: list[Line]
    longform_only: bool = Field(default=False, description="Only included in the long 16:9 cut")


class Story(BaseModel):
    title: str
    logline: str
    genre: Genre
    value: Value
    moral: str
    age_band: AgeBand
    culture: str = "universal"
    characters: list[CharacterSketch]
    scenes: list[StoryScene]
    generator: str = "unknown"

    @property
    def speaking_ids(self) -> set[str]:
        return {ln.speaker for sc in self.scenes for ln in sc.lines if ln.speaker != "narrator"}

    def scenes_for(self, cut: Cut) -> list[StoryScene]:
        return [s for s in self.scenes if cut == "long" or not s.longform_only]

    def word_count(self, cut: Cut = "short") -> int:
        return sum(len(ln.text.split()) for s in self.scenes_for(cut) for ln in s.lines)


class Finding(BaseModel):
    check: str
    severity: Literal["info", "warning", "critical"]
    message: str
    stage: str | None = None
    scene_id: str | None = None


class ValidationReport(BaseModel):
    passed: bool
    findings: list[Finding] = Field(default_factory=list)
    reading_level_ok: bool = True
    estimated_duration_s: dict[str, float] = Field(default_factory=dict)


# --------------------------------------------------------------------------- stage 5
class CharacterAction(BaseModel):
    char_id: str
    action: Action = "idle"
    x: float = Field(0.5, description="horizontal stage position 0..1")
    facing: Literal[-1, 1] = 1
    emotion: Emotion = "neutral"


class SfxCue(BaseModel):
    name: str
    at: float = Field(0.0, description="seconds from shot start")


class BackgroundSpec(BaseModel):
    kind: str = Field(description="forest, village, river, meadow, garden, house, night_sky, mountain, beach, jungle, desert, palace, school, farm")
    time_of_day: TimeOfDay = "day"
    weather: Literal["clear", "cloudy", "rain", "snow", "windy", "magic"] = "clear"
    props: list[str] = Field(default_factory=list)
    particles: Literal["none", "fireflies", "leaves", "rain", "snow", "sparkles", "petals", "bubbles"] = "none"


class Shot(BaseModel):
    shot_id: str
    scene_id: str
    shot_type: ShotType
    camera_move: CameraMove
    planned_duration_s: float
    line_ids: list[str] = Field(default_factory=list)
    actions: list[CharacterAction] = Field(default_factory=list)
    focus: str | None = None
    background: BackgroundSpec
    sfx: list[SfxCue] = Field(default_factory=list)
    static_ok: bool = False
    hero: bool = Field(False, description="Candidate for AI image-to-video in cloud tiers")


class StoryboardScene(BaseModel):
    scene_id: str
    beat: Beat
    shots: list[Shot]
    transition_out: str = "fade"
    longform_only: bool = False


class Storyboard(BaseModel):
    scenes: list[StoryboardScene]
    intro_card: bool = Field(True, description="Title card at start of long cut")
    outro_card: bool = True

    def shots(self) -> list[Shot]:
        return [sh for sc in self.scenes for sh in sc.shots]

    def scenes_for(self, cut: Cut) -> list[StoryboardScene]:
        return [s for s in self.scenes if cut == "long" or not s.longform_only]


# --------------------------------------------------------------------------- creative direction
class Palette(BaseModel):
    name: str
    family: str
    sky_top: str
    sky_bottom: str
    ground: str
    ground_dark: str
    foliage: list[str]
    accents: list[str]
    outline: str
    text: str
    text_outline: str
    shadow: str = "#00000040"


class Rendering(BaseModel):
    shading: Literal["flat", "gradient", "soft3d"] = "flat"
    outline_px: float = 3.0
    texture: Literal["none", "watercolor", "paper", "clay", "crayon", "grain", "pastel"] = "none"
    frame_step: int = Field(1, description="1 = animate every frame, 2 = on twos")
    line_boil: float = 0.0
    glow: float = 0.0
    vignette: float = 0.15
    saturation: float = 1.0
    border: Literal["none", "storybook", "madhubani", "paper_edge"] = "none"
    cutout_shadow: bool = False


class SubtitleStyle(BaseModel):
    font: str
    size_pct: float = Field(0.052, description="font px as fraction of frame height (vertical)")
    text_color: str = "#FFFFFF"
    outline_color: str = "#000000"
    outline_px: int = 4
    box: bool = False
    box_color: str = "#00000099"
    position: Literal["bottom", "lower_third", "top"] = "lower_third"
    karaoke: bool = False
    highlight_color: str = "#FFD84D"
    uppercase: bool = False


class MusicDirection(BaseModel):
    mode: Literal["major", "lydian", "mixolydian", "dorian", "pentatonic", "raga_bhupali", "lullaby"]
    tempo_bpm: int
    meter: Literal[3, 4] = 4
    instruments: list[str]
    energy: float = 0.5
    root_midi: int = 60


class CreativeDirection(BaseModel):
    style_id: str
    style_name: str
    rendering: Rendering
    palette: Palette
    title_font: str
    subtitle: SubtitleStyle
    composition: Literal["rule_of_thirds", "centered", "symmetrical", "diagonal"]
    camera_language: Literal["gentle", "dynamic", "storybook", "cinematic"]
    camera_moves: dict[str, float] = Field(description="weights per camera move")
    transitions: list[str]
    narration_style: Literal["warm_storyteller", "playful", "soothing", "wise_elder", "adventurous"]
    narrator_voice: str
    speech_speed: float = 1.0
    music: MusicDirection
    sfx_palette: Literal["cartoon", "natural", "magical", "minimal"]
    pacing: Literal["slow", "medium", "brisk"]
    particles: str = "none"
    rationale: str = ""

    def signature(self) -> dict[str, str]:
        """Dimensions used by style memory to measure repetition."""
        return {
            "style": self.style_id,
            "palette": self.palette.family,
            "font": self.subtitle.font,
            "transitions": "+".join(sorted(self.transitions)),
            "camera": self.camera_language,
            "music": self.music.mode,
        }


# --------------------------------------------------------------------------- stage 6
class CharacterSpec(BaseModel):
    """Locked visual + voice identity. Never changed within a production."""

    char_id: str
    name: str
    species: str
    template: str = Field(description="rig template id")
    colors: dict[str, str]
    proportions: dict[str, float]
    features: dict[str, str]
    outfit: str = "none"
    accessory: str = "none"
    voice_id: str
    voice_speed: float = 1.0
    voice_pitch: float = 1.0
    personality: str = ""
    prompt: str = Field("", description="Text description used for cloud image models")

    @property
    def spec_hash(self) -> str:
        return stable_hash(self.model_dump(exclude={"personality", "prompt", "voice_speed"}))


class CharacterBible(BaseModel):
    characters: list[CharacterSpec]
    reference_sheets: dict[str, str] = Field(default_factory=dict)
    hashes: dict[str, str] = Field(default_factory=dict)

    def get(self, char_id: str) -> CharacterSpec:
        for c in self.characters:
            if c.char_id == char_id:
                return c
        raise KeyError(char_id)


# --------------------------------------------------------------------------- stages 7-13
class SceneArt(BaseModel):
    scene_id: str
    cut: Cut
    keyframes: dict[str, str] = Field(description="shot_id -> keyframe png")
    background_layers: dict[str, list[str]] = Field(default_factory=dict)
    character_hashes: dict[str, str] = Field(default_factory=dict)
    generator: str = "procedural"


class SceneArtSet(BaseModel):
    items: list[SceneArt]


class VoiceLine(BaseModel):
    line_id: str
    speaker: str
    text: str
    path: str
    duration_s: float
    voice_id: str
    provider: str
    publishable: bool = True


class VoiceSet(BaseModel):
    lines: list[VoiceLine]

    def by_id(self) -> dict[str, VoiceLine]:
        return {v.line_id: v for v in self.lines}


class TimedLine(BaseModel):
    line_id: str
    speaker: str
    text: str
    start: float
    end: float


class TimedShot(BaseModel):
    shot_id: str
    scene_id: str
    start: float = Field(description="seconds from start of the scene clip")
    duration: float
    lines: list[TimedLine]


class SceneTiming(BaseModel):
    scene_id: str
    duration: float
    shots: list[TimedShot]
    transition_out: str
    transition_s: float


class CutTiming(BaseModel):
    cut: Cut
    scenes: list[SceneTiming]
    intro_s: float = 0.0
    outro_s: float = 0.0


class AnimationClip(BaseModel):
    scene_id: str
    cut: Cut
    path: str
    frames: int
    fps: int
    width: int
    height: int
    duration_s: float
    motion_energy: float
    character_hashes: dict[str, str] = Field(default_factory=dict)
    sha256: str = ""


class AnimationSet(BaseModel):
    clips: list[AnimationClip]


class AudioStem(BaseModel):
    kind: Literal["music", "sfx", "voice", "mix"]
    cut: Cut
    path: str
    duration_s: float
    generator: str
    publishable: bool = True
    sha256: str = ""


class AudioSet(BaseModel):
    stems: list[AudioStem]


class TimelineEntry(BaseModel):
    scene_id: str
    clip: str
    clip_sha256: str = Field("", description="binds the timeline to clip content so re-rendered clips invalidate downstream stages")
    start: float
    duration: float
    transition: str
    transition_s: float


class Timeline(BaseModel):
    cut: Cut
    entries: list[TimelineEntry]
    total_s: float
    mix_path: str
    width: int
    height: int
    fps: int


class SubtitleCue(BaseModel):
    start: float
    end: float
    text: str
    lines: list[str]
    speaker: str
    fits: bool = True


class SubtitleTrack(BaseModel):
    cut: Cut
    cues: list[SubtitleCue]
    ass_path: str
    srt_path: str
    font: str
    font_px: int


class RenderOutput(BaseModel):
    cut: Cut
    path: str
    sha256: str
    duration_s: float
    width: int
    height: int
    fps: int


class RenderSet(BaseModel):
    outputs: list[RenderOutput]


class QACheck(BaseModel):
    name: str
    passed: bool
    severity: Literal["info", "warning", "critical"] = "critical"
    detail: str = ""
    value: float | str | None = None
    route_to: str | None = Field(None, description="stage to re-run on failure")
    scene_id: str | None = None


class QAReport(BaseModel):
    cut: Cut
    file_sha256: str
    passed: bool
    checks: list[QACheck]

    @property
    def failures(self) -> list[QACheck]:
        return [c for c in self.checks if not c.passed and c.severity == "critical"]


class QASet(BaseModel):
    reports: list[QAReport]

    @property
    def passed(self) -> bool:
        return bool(self.reports) and all(r.passed for r in self.reports)


class PlatformExport(BaseModel):
    platform: Literal["instagram", "youtube"]
    format: FormatName
    video_path: str
    video_sha256: str
    cover_path: str
    title: str
    caption: str
    description: str = ""
    tags: list[str] = Field(default_factory=list)
    hashtags: list[str] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def _title_len(cls, v: str) -> str:
        if len(v) > 100:
            raise ValueError("title longer than 100 characters")
        return v


class ExportSet(BaseModel):
    exports: list[PlatformExport]


class PublishRecord(BaseModel):
    platform: str
    format: str
    status: Literal["dry_run", "scheduled", "published", "failed", "blocked"]
    remote_id: str | None = None
    url: str | None = None
    scheduled_for: str | None = None
    detail: str = ""
    payload: dict = Field(default_factory=dict)


class PublishSet(BaseModel):
    records: list[PublishRecord]


class PlatformMetadata(BaseModel):
    """LLM output for stage 16."""

    youtube_short_title: str
    youtube_long_title: str
    youtube_description: str
    youtube_tags: list[str]
    instagram_caption: str
    hashtags: list[str]
