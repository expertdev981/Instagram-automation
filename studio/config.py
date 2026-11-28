"""Configuration: config/studio.yaml, overlaid with data/settings_override.yaml
(written by the dashboard), overlaid with environment variables.

Secrets are only ever read from the environment (or a .env file) and are never
written back to disk by this module.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
Mode = Literal["development", "review", "autonomous"]
QualityLevel = Literal["draft", "standard", "premium"]


class LLMConfig(BaseModel):
    provider: Literal["auto", "anthropic", "offline"] = "auto"
    model: str = "claude-opus-5-5"
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    cheap_model: str = "claude-haiku-5-5"
    max_tokens: int = 16000


class RenderPreset(BaseModel):
    width: int
    height: int
    fps: int = 30


class ProductionConfig(BaseModel):
    default_short_duration_s: int = 60
    default_long_duration_s: int = 240
    short_max_duration_s: int = 90
    formats: list[str] = Field(default_factory=lambda: ["reels", "shorts"])
    fps: int = 30
    words_per_minute: dict[str, int] = Field(default_factory=lambda: {"2-4": 110, "5-8": 130, "8-10": 145})
    render_workers: int = 4


class CreativeConfig(BaseModel):
    style_memory_window: int = 8
    allowed_styles: list[str] = Field(default_factory=list)
    blocked_styles: list[str] = Field(default_factory=list)
    pinned_style: str | None = None
    style_weights: dict[str, float] = Field(default_factory=dict)


class AudioConfig(BaseModel):
    tts_provider: Literal["auto", "kokoro", "elevenlabs", "placeholder"] = "auto"
    kokoro_model: str = "data/models/kokoro/kokoro-v1.0.onnx"
    kokoro_voices: str = "data/models/kokoro/voices-v1.0.bin"
    target_lufs: float = -14.0
    true_peak_db: float = -1.5
    elevenlabs_voices: dict[str, str] = Field(default_factory=dict)  # studio voice id -> ElevenLabs voice id


class QAConfig(BaseModel):
    max_corrections: int = 2
    duration_tolerance: float = 0.10
    black_min_s: float = 0.5
    freeze_min_s: float = 2.5
    silence_max_s: float = 2.0
    lufs_tolerance: float = 1.5
    max_true_peak_db: float = -1.0
    max_wer: float = 0.15
    subtitle_max_cps: float = 17
    subtitle_max_lines: int = 2


class BudgetConfig(BaseModel):
    max_usd_per_short: float = 5.0
    max_usd_per_long: float = 25.0


class YouTubeConfig(BaseModel):
    category_id: str = "1"
    privacy: Literal["public", "unlisted", "private"] = "public"
    made_for_kids: bool = True
    contains_synthetic_media: bool = False
    default_language: str = "en"


class InstagramConfig(BaseModel):
    share_to_feed: bool = True


class PublishingConfig(BaseModel):
    auto_publish: bool = False
    daily_limit: int = 2
    weekly_limit: int = 10
    platforms: list[str] = Field(default_factory=lambda: ["instagram", "youtube"])
    publish_window_hours: list[int] = Field(default_factory=lambda: [16, 19])
    timezone: str = "Asia/Kolkata"
    youtube: YouTubeConfig = Field(default_factory=YouTubeConfig)
    instagram: InstagramConfig = Field(default_factory=InstagramConfig)


class AutonomousConfig(BaseModel):
    enabled: bool = False
    productions_per_day: int = 1


class Secrets(BaseModel):
    """Read from the environment only. repr() never shows values."""

    anthropic_api_key: str | None = None
    fal_key: str | None = None
    elevenlabs_api_key: str | None = None
    comfyui_url: str | None = None
    studio_secret_key: str | None = None
    instagram_app_id: str | None = None
    instagram_app_secret: str | None = None
    instagram_redirect_uri: str = "http://localhost:8000/oauth/instagram/callback"
    youtube_client_id: str | None = None
    youtube_client_secret: str | None = None
    youtube_redirect_uri: str = "http://localhost:8000/oauth/youtube/callback"
    dashboard_password: str | None = None

    def __repr__(self) -> str:  # pragma: no cover - defensive
        present = [k for k, v in self.__dict__.items() if v and not k.endswith("uri")]
        return f"Secrets(configured={present})"

    __str__ = __repr__


class Settings(BaseModel):
    mode: Mode = "review"
    quality_level: QualityLevel = "standard"
    data_dir: Path = ROOT / "data"
    database_url: str | None = None
    llm: LLMConfig = Field(default_factory=LLMConfig)
    production: ProductionConfig = Field(default_factory=ProductionConfig)
    render_presets: dict[str, RenderPreset] = Field(default_factory=dict)
    creative: CreativeConfig = Field(default_factory=CreativeConfig)
    audio: AudioConfig = Field(default_factory=AudioConfig)
    qa: QAConfig = Field(default_factory=QAConfig)
    budget: BudgetConfig = Field(default_factory=BudgetConfig)
    publishing: PublishingConfig = Field(default_factory=PublishingConfig)
    autonomous: AutonomousConfig = Field(default_factory=AutonomousConfig)
    secrets: Secrets = Field(default_factory=Secrets, exclude=True)

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{self.data_dir / 'studio.db'}"

    @property
    def productions_dir(self) -> Path:
        return self.data_dir / "productions"

    def resolve(self, p: str | Path) -> Path:
        p = Path(p)
        return p if p.is_absolute() else ROOT / p

    def preset(self, name: str) -> RenderPreset:
        return self.render_presets[name]


def _deep_merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text().splitlines():
        line = raw.split(" #", 1)[0].strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if value and key not in os.environ:
            os.environ[key] = value


def override_path(data_dir: Path) -> Path:
    return data_dir / "settings_override.yaml"


def load_settings(config_file: Path | None = None, env: dict[str, str] | None = None) -> Settings:
    _load_dotenv(ROOT / ".env")
    env = dict(os.environ if env is None else env)
    cfg_path = config_file or Path(env.get("STUDIO_CONFIG", ROOT / "config" / "studio.yaml"))
    data: dict[str, Any] = yaml.safe_load(Path(cfg_path).read_text()) if Path(cfg_path).exists() else {}

    data_dir = Path(env.get("STUDIO_DATA_DIR", data.get("data_dir", ROOT / "data")))
    if not data_dir.is_absolute():
        data_dir = ROOT / data_dir
    ov = override_path(data_dir)
    if ov.exists():
        data = _deep_merge(data, yaml.safe_load(ov.read_text()) or {})
    data["data_dir"] = data_dir

    if env.get("STUDIO_MODE"):
        data["mode"] = env["STUDIO_MODE"]
    if env.get("STUDIO_QUALITY_LEVEL"):
        data["quality_level"] = env["STUDIO_QUALITY_LEVEL"]
    if env.get("STUDIO_DATABASE_URL"):
        data["database_url"] = env["STUDIO_DATABASE_URL"]
    if env.get("STUDIO_LLM_MODEL"):
        data.setdefault("llm", {})["model"] = env["STUDIO_LLM_MODEL"]
    if env.get("STUDIO_LLM_PROVIDER"):
        data.setdefault("llm", {})["provider"] = env["STUDIO_LLM_PROVIDER"]
    if env.get("STUDIO_TTS_PROVIDER"):
        data.setdefault("audio", {})["tts_provider"] = env["STUDIO_TTS_PROVIDER"]

    settings = Settings.model_validate(data)
    settings.secrets = Secrets(
        anthropic_api_key=env.get("ANTHROPIC_API_KEY") or None,
        fal_key=env.get("FAL_KEY") or None,
        elevenlabs_api_key=env.get("ELEVENLABS_API_KEY") or None,
        comfyui_url=env.get("COMFYUI_URL") or None,
        studio_secret_key=env.get("STUDIO_SECRET_KEY") or None,
        instagram_app_id=env.get("INSTAGRAM_APP_ID") or None,
        instagram_app_secret=env.get("INSTAGRAM_APP_SECRET") or None,
        instagram_redirect_uri=env.get("INSTAGRAM_REDIRECT_URI") or Secrets().instagram_redirect_uri,
        youtube_client_id=env.get("YOUTUBE_CLIENT_ID") or None,
        youtube_client_secret=env.get("YOUTUBE_CLIENT_SECRET") or None,
        youtube_redirect_uri=env.get("YOUTUBE_REDIRECT_URI") or Secrets().youtube_redirect_uri,
        dashboard_password=env.get("STUDIO_DASHBOARD_PASSWORD") or None,
    )
    if not settings.render_presets:
        settings.render_presets = {
            "vertical": RenderPreset(width=1080, height=1920, fps=30),
            "horizontal": RenderPreset(width=1920, height=1080, fps=30),
            "test_vertical": RenderPreset(width=270, height=480, fps=15),
            "test_horizontal": RenderPreset(width=480, height=270, fps=15),
        }
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return settings


def save_override(settings: Settings, patch: dict[str, Any]) -> None:
    """Persist dashboard-edited (non-secret) settings."""
    path = override_path(settings.data_dir)
    current = yaml.safe_load(path.read_text()) if path.exists() else {}
    forbidden = {"secrets", "data_dir", "database_url"}
    if forbidden & set(patch):
        raise ValueError("secrets and paths cannot be set from the dashboard")
    path.write_text(yaml.safe_dump(_deep_merge(current or {}, patch), sort_keys=True))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()
