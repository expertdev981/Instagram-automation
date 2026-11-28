import pytest

from studio.config import load_settings, save_override
from studio.safety import reading_level_ok, scan_text


def test_env_overrides_and_secret_isolation(tmp_path):
    s = load_settings(env={"STUDIO_DATA_DIR": str(tmp_path), "STUDIO_MODE": "autonomous", "ANTHROPIC_API_KEY": "sk-test-123"})
    assert s.mode == "autonomous"
    assert s.secrets.anthropic_api_key == "sk-test-123"
    assert "sk-test-123" not in s.model_dump_json()  # secrets excluded from serialisation
    assert "sk-test-123" not in repr(s.secrets)


def test_default_mode_is_review(tmp_path):
    assert load_settings(env={"STUDIO_DATA_DIR": str(tmp_path)}).mode == "review"


def test_dashboard_cannot_write_secrets(tmp_path):
    s = load_settings(env={"STUDIO_DATA_DIR": str(tmp_path)})
    with pytest.raises(ValueError):
        save_override(s, {"secrets": {"anthropic_api_key": "x"}})
    save_override(s, {"publishing": {"daily_limit": 1}})
    assert load_settings(env={"STUDIO_DATA_DIR": str(tmp_path)}).publishing.daily_limit == 1


@pytest.mark.parametrize("text,check", [
    ("The fox grabbed a knife.", "lexicon"),
    ("Pikachu visits the forest.", "ip_blocklist"),
    ("Comment below and tag a friend!", "engagement_bait"),
    ("Email me at kid@example.com", "personal_data"),
    ("Visit https://example.com now", "personal_data"),
])
def test_unsafe_text_is_flagged(text, check):
    findings = scan_text(text)
    assert any(f.check == check and f.severity == "critical" for f in findings)


def test_clean_story_text_passes():
    assert not [f for f in scan_text("Pip the rabbit shared her berries with Luna. They laughed together.") if f.severity == "critical"]
    assert not scan_text("The lake was frozen and Elsa the duck skated happily.")  # common words are not IP hits


def test_reading_level():
    ok, _ = reading_level_ok(["Pip ran. Pip smiled."], "2-4")
    assert ok
    bad, _ = reading_level_ok(["Notwithstanding extraordinarily complicated circumstances, the anthropomorphic creatures deliberated interminably about philosophical considerations."], "2-4")
    assert not bad


def test_backup_restore_roundtrip(settings, db, tmp_path):
    from studio.db import Production
    from studio.storage import backup, restore
    with db.session() as s:
        s.add(Production(id="bk1", title="Backup me", instruction="i", mode="review", quality_level="draft"))
    (settings.productions_dir / "bk1").mkdir(parents=True)
    (settings.productions_dir / "bk1" / "manifest.json").write_text("{}")
    archive = backup(settings.data_dir, tmp_path / "bk")
    target = tmp_path / "restored"
    restore(archive, target)
    import sqlite3
    rows = sqlite3.connect(target / "studio.db").execute("select title from productions").fetchall()
    assert rows == [("Backup me",)] and (target / "productions/bk1/manifest.json").exists()
