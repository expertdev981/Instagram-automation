---
name: publish-safely
description: Checklist for publishing to Instagram and YouTube through official APIs, including OAuth setup, dry runs and limits. Use before any real publish or when connecting accounts.
---
# Publish safely

Prerequisites (docs/CREDENTIALS.md): STUDIO_SECRET_KEY; Instagram professional account + Meta app (INSTAGRAM_APP_ID/SECRET); Google Cloud OAuth client with YouTube Data API v3 (YOUTUBE_CLIENT_ID/SECRET). Connect accounts in dashboard Settings → Connect (OAuth; passwords are never used).

1. `studio publish <id> --dry-run` — inspect the exact payloads (made-for-kids flag, title, caption).
2. Gate must be clear: QA passed for this file hash, approval recorded (Review mode), no non-publishable assets, limits OK, tokens valid.
3. `studio publish <id>`; records with remote IDs/URLs go to `17_publish.json` and the `publications` table. Re-running is idempotent.
4. Instagram Reels are queued for the next publishing window and posted by `studio worker`; YouTube uploads immediately with `publishAt` scheduling.
5. Never automate likes, follows, comments or views. Never bypass platform limits.
