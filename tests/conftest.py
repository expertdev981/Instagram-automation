import os
import pytest

from studio.config import load_settings
from studio.context import StudioContext
from studio.db import Database


@pytest.fixture
def settings(tmp_path, monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "FAL_KEY", "ELEVENLABS_API_KEY", "STUDIO_SECRET_KEY", "STUDIO_MODE"):
        monkeypatch.delenv(k, raising=False)
    env = {"STUDIO_DATA_DIR": str(tmp_path / "data"), "STUDIO_MODE": "development", "STUDIO_LLM_PROVIDER": "offline",
           "STUDIO_TTS_PROVIDER": os.environ.get("TEST_TTS", "placeholder")}
    s = load_settings(env=env)
    s.production.render_workers = 2
    return s


@pytest.fixture
def db(settings):
    return Database(settings)


@pytest.fixture
def make_ctx(settings, db):
    def _make(pid="p1", preset="test"):
        return StudioContext.create(pid, settings=settings, db=db, preset_override=preset)
    return _make
