import datetime as dt
import json

import httpx
import pytest
import respx
from cryptography.fernet import Fernet

from studio.publish.instagram import API_VERSION, GRAPH, RUPLOAD, InstagramClient, InstagramError, authorize_url
from studio.publish.tokens import TokenVault, VaultError
from studio.publish.youtube import build_snippet_status


@respx.mock
def test_instagram_reel_publish_flow(tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"\x00" * 2048)
    respx.get(f"{GRAPH}/{API_VERSION}/42/content_publishing_limit").mock(
        return_value=httpx.Response(200, json={"data": [{"quota_usage": 3, "config": {"quota_total": 50}}]}))
    create = respx.post(f"{GRAPH}/{API_VERSION}/42/media").mock(return_value=httpx.Response(200, json={"id": "C1", "uri": "x"}))
    upload = respx.post(f"{RUPLOAD}/{API_VERSION}/C1").mock(return_value=httpx.Response(200, json={"success": True}))
    respx.get(f"{GRAPH}/{API_VERSION}/C1").mock(side_effect=[httpx.Response(200, json={"status_code": "IN_PROGRESS"}),
                                                           httpx.Response(200, json={"status_code": "FINISHED"})])
    respx.post(f"{GRAPH}/{API_VERSION}/42/media_publish").mock(return_value=httpx.Response(200, json={"id": "M9"}))
    respx.get(f"{GRAPH}/{API_VERSION}/M9").mock(return_value=httpx.Response(200, json={"permalink": "https://www.instagram.com/reel/abc/"}))
    res = InstagramClient("TOKEN", "42", poll_s=0).publish_reel(video, "A story #kids")
    assert res == {"id": "M9", "permalink": "https://www.instagram.com/reel/abc/", "timestamp": None, "container_id": "C1"}
    body = dict(httpx.QueryParams(create.calls[0].request.content.decode()))
    assert body["media_type"] == "REELS" and body["upload_type"] == "resumable"
    h = upload.calls[0].request.headers
    assert h["authorization"] == "OAuth TOKEN" and h["offset"] == "0" and h["file_size"] == "2048"


@respx.mock
def test_instagram_errors_classified(tmp_path):
    respx.get(f"{GRAPH}/{API_VERSION}/42/content_publishing_limit").mock(
        return_value=httpx.Response(400, json={"error": {"code": 190, "message": "Error validating access token"}}))
    with pytest.raises(InstagramError) as e:
        InstagramClient("T", "42").publishing_quota()
    assert e.value.token_invalid and not e.value.retryable


@respx.mock
def test_instagram_quota_exhausted_blocks(tmp_path):
    respx.get(f"{GRAPH}/{API_VERSION}/42/content_publishing_limit").mock(
        return_value=httpx.Response(200, json={"data": [{"quota_usage": 50, "config": {"quota_total": 50}}]}))
    with pytest.raises(InstagramError, match="publishing limit"):
        InstagramClient("T", "42").publish_reel(tmp_path / "missing.mp4", "c")


def test_authorize_url_scopes():
    url = authorize_url("APP", "http://localhost:8000/cb", "STATE")
    assert "instagram_business_content_publish" in url and "state=STATE" in url and "password" not in url


def test_youtube_body_made_for_kids_and_schedule():
    when = dt.datetime(2026, 12, 1, 11, 0, tzinfo=dt.timezone.utc)
    body = build_snippet_status("T" * 150, "d", ["a"], "1", "public", True, when, "en", False)
    assert body["status"]["selfDeclaredMadeForKids"] is True
    assert body["status"]["privacyStatus"] == "private" and body["status"]["publishAt"] == "2026-12-01T11:00:00.000Z"
    assert len(body["snippet"]["title"]) == 100
    assert build_snippet_status("t", "d", [], "27", "public", True, None, "en", False)["status"]["privacyStatus"] == "public"


def test_token_vault_roundtrip_and_key_required(settings, db):
    with pytest.raises(VaultError):
        TokenVault(settings, db)
    settings.secrets.studio_secret_key = Fernet.generate_key().decode()
    v = TokenVault(settings, db)
    v.save("instagram", {"access_token": "SECRET"}, "42", "kidsstudio", dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=60))
    assert v.load("instagram")["access_token"] == "SECRET"
    from studio.db import OAuthToken
    with db.session() as s:
        assert "SECRET" not in s.get(OAuthToken, "instagram").blob  # encrypted at rest
    assert v.status()["instagram"]["expired"] is False


def test_next_slot_respects_window(settings, db):
    from zoneinfo import ZoneInfo
    from studio.publish.service import next_slot
    now = dt.datetime(2026, 11, 28, 22, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
    slot = next_slot(settings, db, now).astimezone(ZoneInfo("Asia/Kolkata"))
    assert slot.date() == dt.date(2026, 11, 29) and slot.hour == 16
