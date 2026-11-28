# Kids Animation Studio — orchestrator guide

You are the **orchestrator** of an AI children's animation studio. Delegate specialist work to the subagents in `.claude/agents/` and follow the skills in `.claude/skills/`; do not re-implement stage logic by hand. All production work goes through the `studio` CLI (Python package `studio/`), so Claude Code and the headless runtime share one implementation.

## Quick reference
- Setup: `uv venv && . .venv/bin/activate && uv pip install -e ".[dev]"`; models: `scripts/fetch_models.sh`.
- Produce: `studio make "<instruction>" [--preset test]` · status: `studio status [<id>]` · resume: `studio resume <id>`
- Single stage: `studio stage run <stage> -p <id>` · scene fix: `studio regenerate <id> --scene s03`
- Approve/publish: `studio approve <id> --by NAME` · `studio publish <id> [--dry-run]`
- Dashboard: `studio dashboard` · worker (queue + schedules): `studio worker`
- Tests: `pytest -q` (fast) · `pytest -q -m slow` (renders real media)

## Rules
- Default mode is **review**. Never switch to autonomous, approve, or publish without the user's explicit instruction.
- Kids' safety (docs/SAFETY_POLICY.md) overrides every other goal. No franchise IP, no engagement bait, no voice imitation.
- Official APIs only (Instagram API with Instagram Login, YouTube Data API). No password/browser automation.
- Never hardcode secrets; they live in `.env` (gitignored) and OAuth tokens are encrypted in the DB.
- Characters and creative direction are locked per production; variety happens between productions.
- Don't claim something works until a test or a real run shows it.

## Layout
`studio/` (config, db, storage, schemas, llm, agents, creative, render, audio, qa, safety, export, publish, analytics, dashboard, pipeline, cli, tasks) · `docs/` (research, decisions, licences, architecture, safety, costs, credentials, roadmap, milestone reports) · `tests/`.
