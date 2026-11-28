"""Instagram API with Instagram Login — official Content Publishing flow for Reels.

1. OAuth (instagram.com/oauth/authorize) -> short-lived token -> long-lived (60 days) -> refresh.
2. POST /{ig-user}/media  media_type=REELS, upload_type=resumable  -> container id
3. POST rupload.facebook.com/ig-api-upload/{ver}/{container}  (local file bytes; no public hosting needed)
4. Poll GET /{container}?fields=status_code until FINISHED
5. Check /{ig-user}/content_publishing_limit, then POST /{ig-user}/media_publish
6. GET /{media}?fields=permalink ; insights via /{media}/insights

Never uses passwords, private APIs, or engagement automation.
"""
from __future__ import annotations

import datetime as dt
import time
import urllib.parse
from pathlib import Path

import httpx

GRAPH = "https://graph.instagram.com"
RUPLOAD = "https://rupload.facebook.com/ig-api-upload"
API_VERSION = "v23.0"
SCOPES = ["instagram_business_basic", "instagram_business_content_publish", "instagram_business_manage_insights"]
REEL_METRICS = ["views", "reach", "likes", "comments", "shares", "saved", "total_interactions",
                "ig_reels_avg_watch_time", "ig_reels_video_view_total_time"]


class InstagramError(RuntimeError):
    def __init__(self, msg: str, code: int | None = None, retryable: bool = False, token_invalid: bool = False):
        super().__init__(msg)
        self.code, self.retryable, self.token_invalid = code, retryable, token_invalid


def _raise_for(resp: httpx.Response) -> dict:
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code >= 400 or "error" in data:
        err = data.get("error", {}) if isinstance(data, dict) else {}
        code = err.get("code")
        msg = err.get("message") or resp.text[:300]
        raise InstagramError(f"Instagram API error {code}: {msg}", code=code,
                             retryable=code in (1, 2, 4, 17, 32, 341, 613) or resp.status_code >= 500,
                             token_invalid=code == 190)
    return data


def authorize_url(app_id: str, redirect_uri: str, state: str) -> str:
    q = {"client_id": app_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": ",".join(SCOPES),
         "state": state, "enable_fb_login": "0", "force_authentication": "1"}
    return "https://www.instagram.com/oauth/authorize?" + urllib.parse.urlencode(q)


class InstagramClient:
    def __init__(self, access_token: str, user_id: str, http: httpx.Client | None = None, poll_s: float = 5.0,
                 max_wait_s: float = 600.0):
        self.token, self.user_id = access_token, user_id
        self.http = http or httpx.Client(timeout=120)
        self.poll_s, self.max_wait_s = poll_s, max_wait_s

    # ------------------------------------------------------------------ OAuth
    @staticmethod
    def exchange_code(app_id: str, app_secret: str, redirect_uri: str, code: str, http: httpx.Client | None = None) -> dict:
        http = http or httpx.Client(timeout=60)
        short = _raise_for(http.post("https://api.instagram.com/oauth/access_token",
                                     data={"client_id": app_id, "client_secret": app_secret, "grant_type": "authorization_code",
                                           "redirect_uri": redirect_uri, "code": code}))
        long = _raise_for(http.get(f"{GRAPH}/access_token", params={"grant_type": "ig_exchange_token",
                                                                    "client_secret": app_secret,
                                                                    "access_token": short["access_token"]}))
        me = _raise_for(http.get(f"{GRAPH}/{API_VERSION}/me", params={"fields": "user_id,username,account_type",
                                                                     "access_token": long["access_token"]}))
        return {"access_token": long["access_token"], "user_id": str(me.get("user_id") or short.get("user_id")),
                "username": me.get("username", ""), "account_type": me.get("account_type", ""),
                "expires_at": (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=int(long.get("expires_in", 5_184_000))))}

    def refresh(self) -> dict:
        data = _raise_for(self.http.get(f"{GRAPH}/refresh_access_token",
                                        params={"grant_type": "ig_refresh_token", "access_token": self.token}))
        self.token = data["access_token"]
        return {"access_token": self.token,
                "expires_at": dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=int(data.get("expires_in", 5_184_000)))}

    # ------------------------------------------------------------------ publishing
    def publishing_quota(self) -> dict:
        data = _raise_for(self.http.get(f"{GRAPH}/{API_VERSION}/{self.user_id}/content_publishing_limit",
                                        params={"fields": "quota_usage,config", "access_token": self.token}))
        row = (data.get("data") or [{}])[0]
        return {"used": row.get("quota_usage", 0), "total": (row.get("config") or {}).get("quota_total", 50)}

    def create_reel_container(self, caption: str, share_to_feed: bool = True, thumb_offset_ms: int | None = None) -> str:
        params = {"media_type": "REELS", "upload_type": "resumable", "caption": caption,
                  "share_to_feed": "true" if share_to_feed else "false", "access_token": self.token}
        if thumb_offset_ms is not None:
            params["thumb_offset"] = str(thumb_offset_ms)
        data = _raise_for(self.http.post(f"{GRAPH}/{API_VERSION}/{self.user_id}/media", data=params))
        return data["id"]

    def upload(self, container_id: str, video: Path) -> None:
        size = video.stat().st_size
        with open(video, "rb") as f:
            resp = self.http.post(f"{RUPLOAD}/{API_VERSION}/{container_id}", content=f.read(),
                                  headers={"Authorization": f"OAuth {self.token}", "offset": "0", "file_size": str(size)},
                                  timeout=600)
        data = _raise_for(resp)
        if data.get("success") is False:
            raise InstagramError(f"upload rejected: {data}", retryable=True)

    def wait_until_ready(self, container_id: str) -> str:
        deadline = time.monotonic() + self.max_wait_s
        while True:
            data = _raise_for(self.http.get(f"{GRAPH}/{API_VERSION}/{container_id}",
                                            params={"fields": "status_code,status", "access_token": self.token}))
            code = data.get("status_code")
            if code in ("FINISHED", "PUBLISHED"):
                return code
            if code in ("ERROR", "EXPIRED"):
                raise InstagramError(f"container {container_id} {code}: {data.get('status')}")
            if time.monotonic() > deadline:
                raise InstagramError(f"container {container_id} not ready after {self.max_wait_s}s", retryable=True)
            time.sleep(self.poll_s)

    def publish(self, container_id: str) -> dict:
        data = _raise_for(self.http.post(f"{GRAPH}/{API_VERSION}/{self.user_id}/media_publish",
                                         data={"creation_id": container_id, "access_token": self.token}))
        media_id = data["id"]
        info = _raise_for(self.http.get(f"{GRAPH}/{API_VERSION}/{media_id}",
                                        params={"fields": "permalink,timestamp", "access_token": self.token}))
        return {"id": media_id, "permalink": info.get("permalink"), "timestamp": info.get("timestamp")}

    def publish_reel(self, video: Path, caption: str, share_to_feed: bool = True, thumb_offset_ms: int | None = 1500) -> dict:
        quota = self.publishing_quota()
        if quota["used"] >= quota["total"]:
            raise InstagramError(f"publishing limit reached ({quota['used']}/{quota['total']} in 24h)", retryable=True)
        cid = self.create_reel_container(caption, share_to_feed, thumb_offset_ms)
        self.upload(cid, video)
        self.wait_until_ready(cid)
        res = self.publish(cid)
        res["container_id"] = cid
        return res

    def insights(self, media_id: str) -> dict:
        data = _raise_for(self.http.get(f"{GRAPH}/{API_VERSION}/{media_id}/insights",
                                        params={"metric": ",".join(REEL_METRICS), "access_token": self.token}))
        out = {}
        for row in data.get("data", []):
            vals = row.get("values") or [{}]
            out[row["name"]] = vals[0].get("value", row.get("total_value", {}).get("value"))
        return out
