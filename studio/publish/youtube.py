"""YouTube Data API v3 publishing via the official google-api-python-client.

Uploads are resumable; every video is self-declared made for kids
(COPPA); scheduling uses status.publishAt (requires privacyStatus=private).
"""
from __future__ import annotations

import datetime as dt
import random
import time
from pathlib import Path

SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly",
          "https://www.googleapis.com/auth/yt-analytics.readonly"]
TOKEN_URI = "https://oauth2.googleapis.com/token"
RETRY_STATUS = {500, 502, 503, 504}


class YouTubeError(RuntimeError):
    def __init__(self, msg: str, retryable: bool = False, token_invalid: bool = False):
        super().__init__(msg)
        self.retryable, self.token_invalid = retryable, token_invalid


def client_config(client_id: str, client_secret: str, redirect_uri: str) -> dict:
    return {"web": {"client_id": client_id, "client_secret": client_secret, "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": TOKEN_URI, "redirect_uris": [redirect_uri]}}


def oauth_flow(client_id: str, client_secret: str, redirect_uri: str, state: str | None = None):
    from google_auth_oauthlib.flow import Flow
    flow = Flow.from_client_config(client_config(client_id, client_secret, redirect_uri), scopes=SCOPES, state=state)
    flow.redirect_uri = redirect_uri
    return flow


def authorize_url(client_id: str, client_secret: str, redirect_uri: str, state: str) -> str:
    url, _ = oauth_flow(client_id, client_secret, redirect_uri, state).authorization_url(
        access_type="offline", prompt="consent", include_granted_scopes="true")
    return url


def exchange_code(client_id: str, client_secret: str, redirect_uri: str, code: str, state: str) -> dict:
    flow = oauth_flow(client_id, client_secret, redirect_uri, state)
    flow.fetch_token(code=code)
    c = flow.credentials
    return {"token": c.token, "refresh_token": c.refresh_token, "expiry": c.expiry.isoformat() if c.expiry else None}


def build_snippet_status(title: str, description: str, tags: list[str], category_id: str, privacy: str,
                         made_for_kids: bool, publish_at: dt.datetime | None, language: str,
                         contains_synthetic_media: bool) -> dict:
    status: dict = {"privacyStatus": privacy, "selfDeclaredMadeForKids": made_for_kids, "embeddable": True,
                    "license": "youtube", "containsSyntheticMedia": contains_synthetic_media}
    if publish_at:
        status["privacyStatus"] = "private"  # required by the API for scheduled publishing
        status["publishAt"] = publish_at.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return {"snippet": {"title": title[:100], "description": description[:5000], "tags": tags, "categoryId": category_id,
                        "defaultLanguage": language, "defaultAudioLanguage": language}, "status": status}


class YouTubeClient:
    def __init__(self, token: dict, client_id: str, client_secret: str, service=None):
        self.token, self.client_id, self.client_secret = token, client_id, client_secret
        self._svc = service
        self._creds = None

    def credentials(self):
        if self._creds is None:
            from google.oauth2.credentials import Credentials
            self._creds = Credentials(token=self.token.get("token"), refresh_token=self.token.get("refresh_token"),
                                      token_uri=TOKEN_URI, client_id=self.client_id, client_secret=self.client_secret,
                                      scopes=SCOPES)
        return self._creds

    def service(self):
        if self._svc is None:
            from googleapiclient.discovery import build
            self._svc = build("youtube", "v3", credentials=self.credentials(), cache_discovery=False)
        return self._svc

    def upload(self, video: Path, body: dict, chunk_mb: int = 8, max_retries: int = 6) -> str:
        from googleapiclient.errors import HttpError
        from googleapiclient.http import MediaFileUpload
        media = MediaFileUpload(str(video), mimetype="video/mp4", chunksize=chunk_mb * 1024 * 1024, resumable=True)
        req = self.service().videos().insert(part="snippet,status", body=body, media_body=media, notifySubscribers=True)
        response, retry = None, 0
        while response is None:
            try:
                _, response = req.next_chunk()
            except HttpError as e:
                status = int(getattr(e.resp, "status", 0))
                if status in RETRY_STATUS and retry < max_retries:
                    retry += 1
                    time.sleep(min(64, 2 ** retry) * random.uniform(0.5, 1.0))
                    continue
                raise YouTubeError(f"upload failed: HTTP {status} {e}", retryable=status in RETRY_STATUS or status == 403,
                                   token_invalid=status == 401) from e
        if "id" not in response:
            raise YouTubeError(f"unexpected upload response: {response}")
        return response["id"]

    def set_thumbnail(self, video_id: str, image: Path) -> bool:
        from googleapiclient.errors import HttpError
        from googleapiclient.http import MediaFileUpload
        try:
            self.service().thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(image), mimetype="image/jpeg")).execute()
            return True
        except HttpError:
            return False  # custom thumbnails need a verified channel; non-fatal

    def status(self, video_id: str) -> dict:
        res = self.service().videos().list(part="status,processingDetails,statistics", id=video_id).execute()
        items = res.get("items", [])
        return items[0] if items else {}

    def statistics(self, video_id: str) -> dict:
        return self.status(video_id).get("statistics", {})

    def retention(self, video_id: str, start: str, end: str) -> dict:
        from googleapiclient.discovery import build
        yta = build("youtubeAnalytics", "v2", credentials=self.credentials(), cache_discovery=False)
        summary = yta.reports().query(ids="channel==MINE", startDate=start, endDate=end,
                                      metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage",
                                      filters=f"video=={video_id}").execute()
        curve = yta.reports().query(ids="channel==MINE", startDate=start, endDate=end, metrics="audienceWatchRatio",
                                    dimensions="elapsedVideoTimeRatio", filters=f"video=={video_id}").execute()
        return {"summary": summary.get("rows"), "headers": [h["name"] for h in summary.get("columnHeaders", [])],
                "retention_curve": curve.get("rows")}
