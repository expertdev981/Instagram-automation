# Credentials & External Services

Nothing below is committed to the repository. Put API keys in `.env` (copy `.env.example`); OAuth tokens are obtained through the dashboard and stored encrypted in the database.

## Required for production use

| Credential | Env var | Used by | How to obtain | Without it |
|---|---|---|---|---|
| Anthropic API key | `ANTHROPIC_API_KEY` | All language/judgement agents | console.anthropic.com → API keys | Offline template stories only (draft quality, require approval) |
| Studio secret key | `STUDIO_SECRET_KEY` | Encrypting OAuth tokens | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` | Publishing disabled |

## Instagram (Instagram API with Instagram Login)

| Item | Env var / setting | Notes |
|---|---|---|
| Instagram **professional** account (Creator or Business) | — | Personal accounts cannot publish via API |
| Meta developer app (type *Business*) with the **Instagram** product | `INSTAGRAM_APP_ID`, `INSTAGRAM_APP_SECRET` | developers.facebook.com → My Apps |
| OAuth redirect URI | `INSTAGRAM_REDIRECT_URI` (default `http://localhost:8000/oauth/instagram/callback`) | Must be registered in the app; Meta requires HTTPS for non-localhost |
| Permissions | — | `instagram_business_basic`, `instagram_business_content_publish`, `instagram_business_manage_insights` |
| App Review | — | Needed for **Advanced Access** if anyone other than the app's own admins/testers will be authorised. Your own account added as a tester works in development mode |

## YouTube (YouTube Data API v3)

| Item | Env var / setting | Notes |
|---|---|---|
| Google Cloud project with **YouTube Data API v3** enabled | — | console.cloud.google.com |
| OAuth client (Web application) | `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET` | Redirect `http://localhost:8000/oauth/youtube/callback` |
| OAuth consent screen | — | Scopes `youtube.upload`, `youtube.readonly`, `yt-analytics.readonly`; add your Google account as test user |
| Quota | — | Default 10,000 units/day; an upload is expensive (quota calculator lists 1,600 units). Request more through the *YouTube API Services – Audit and Quota Extension* form |
| Compliance audit | — | Older Google docs state that uploads from **unverified** API projects are locked to private; newer docs are inconsistent. Plan for the audit before relying on public uploads |

## Optional (quality tiers)

| Credential | Env var | Enables |
|---|---|---|
| fal.ai key | `FAL_KEY` | Cloud images (Seedream / Nano Banana / FLUX Kontext pro) and image-to-video (Wan 2.2 / Kling / LTX) |
| ElevenLabs key | `ELEVENLABS_API_KEY` | Premium voices |
| ComfyUI URL | `COMFYUI_URL` | Self-hosted GPU image/video |
| S3-compatible storage | `STUDIO_S3_BUCKET`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `STUDIO_S3_ENDPOINT` | Object storage for media/backups |
| Dashboard password | `STUDIO_DASHBOARD_PASSWORD` | Basic auth when exposing the dashboard beyond localhost |

## Status in this environment (2026-11-28)

None of the application credentials above are configured yet. The pipeline therefore runs end-to-end with the `local` tier (offline stories, puppet animation, Kokoro voices, procedural audio) and publishing runs in dry-run mode.
