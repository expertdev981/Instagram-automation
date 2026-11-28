import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(settings, monkeypatch):
    import studio.config as cfg
    import studio.dashboard.app as dash
    monkeypatch.setattr(dash, "get_settings", lambda: settings)
    monkeypatch.setattr(cfg, "get_settings", lambda: settings)
    return TestClient(dash.app)


def test_pages_render(client, make_ctx):
    from studio.db import Production
    ctx = make_ctx("dash1")
    with ctx.db.session() as s:
        s.add(Production(id="dash1", title="T", instruction="i", mode="review", quality_level="draft", status="created"))
    for url in ["/", "/productions/dash1", "/topics", "/publications", "/analytics", "/audit", "/settings"]:
        r = client.get(url)
        assert r.status_code == 200, url


def test_media_path_traversal_blocked(client, make_ctx):
    make_ctx("dash2")
    assert client.get("/media/dash2/../../studio.db").status_code == 404
    assert client.get("/media/dash2/manifest.json").status_code == 200


def test_autonomous_requires_confirmation_and_accounts(client, settings):
    r = client.post("/settings", data={"mode": "autonomous", "quality_level": "standard", "daily_limit": 1, "weekly_limit": 5},
                    follow_redirects=False)
    assert r.status_code == 303 and "Autonomous" in r.headers["location"]
    assert settings.mode != "autonomous"


def test_oauth_callback_rejects_bad_state(client):
    assert client.get("/oauth/instagram/callback?code=x&state=forged").status_code == 400
