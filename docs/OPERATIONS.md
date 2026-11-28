# Operations

## Install

Requirements: Python ≥ 3.11, FFmpeg ≥ 6 built with libass + libx264 (most distro builds are), about 2 GB of disk for models and working media, 4+ vCPU recommended.

```bash
uv venv && . .venv/bin/activate && uv pip install -e ".[dev]"
scripts/fetch_models.sh
cp .env.example .env && $EDITOR .env
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"   # -> STUDIO_SECRET_KEY
```

## Docker

```bash
docker build -t kids-studio .
docker run --rm -p 127.0.0.1:8000:8000 --env-file .env -v $PWD/data:/app/data kids-studio            # dashboard
docker run --rm --env-file .env -v $PWD/data:/app/data kids-studio studio worker                        # worker
```

## Processes

| Process | Command | Notes |
|---|---|---|
| Dashboard | `studio dashboard` | Binds to 127.0.0.1. Set `STUDIO_DASHBOARD_PASSWORD` and put TLS in front before exposing it |
| Worker | `studio worker` | Huey on SQLite: productions queue, publish-due (every 10 min), analytics (every 6 h), token refresh (daily), autonomous tick (daily, only in Mode C) |

## Logging and monitoring

- JSON logs go to stderr and `data/logs/studio.log`. Tokens, API keys and `Authorization` values are redacted.
- Every stage attempt is recorded in the `stage_runs` table (status, error, timing). Every decision (approvals, publishing, corrections, settings changes) is in `audit_log`, visible at `/audit`.
- Costs per call are in the `cost_ledger` table; see `studio costs <id>` and the dashboard.
- Health signals to alert on: productions stuck in `running` for more than an hour, `needs_human` or `failed` statuses, `publications.status = failed`, and Instagram token expiry under 7 days (the worker refreshes it 20 days ahead).

## Backup and recovery

```bash
studio backup                    # data/backups/studio-backup-<ts>.tar.gz : DB + settings + all JSON manifests
studio backup --media            # also renders, clips, audio, covers
studio restore data/backups/studio-backup-<ts>.tar.gz
```

- Resume after a crash with `studio resume <id>`. Completed stages are skipped by input hash and failed stages retry.
- Lost media can be re-rendered deterministically from the manifests (same inputs give identical output files).
- Losing `STUDIO_SECRET_KEY` makes stored OAuth tokens undecryptable. Re-connect the accounts in Settings.
- For PostgreSQL, set `STUDIO_DATABASE_URL=postgresql+psycopg://...` and use `pg_dump` alongside `studio backup`.

## Scaling

- Rendering parallelises across scenes (`production.render_workers`).
- For multiple machines, switch Huey to Redis (or RQ) and the DB to PostgreSQL, and put `data/productions` on shared or object storage.
- The GPU tier (ComfyUI with Wan 2.2 / Qwen-Image) runs as a separate service reached via `COMFYUI_URL`.

## Security checklist

- `.env` is gitignored and never committed. OAuth tokens are encrypted at rest (Fernet).
- The OAuth `state` is verified on callbacks, and media serving is confined to the production directory.
- Publishing uses official APIs only. No passwords, no private APIs, no engagement automation.
