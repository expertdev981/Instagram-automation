# Kids Animation Studio

An autonomous, multi-agent AI studio that researches, writes, designs, animates, voices, scores, edits, quality-checks and publishes **original animated children's stories** to Instagram Reels and YouTube (Shorts and long-form) through their official APIs.

One instruction produces a complete video:

```bash
studio make "Create a 60-second animated moral story about honesty for children aged 5-8 and publish it to Instagram Reels and YouTube Shorts"
```

It is not a template slideshow. Each story gets its own creative direction: one of 10 visual styles, a palette, typography, camera language, transitions, music mode and pacing. A style memory stops consecutive videos from looking alike, and the direction stays locked within a story so characters never drift.

## What happens

```
topic → research → story → validation → storyboard + creative direction → characters (locked) → scene art
      → voice → timing → animation → edit → music/SFX/mix → subtitles → render → QA (+ targeted corrections)
      → platform exports → publishing gate → Instagram / YouTube → analytics → back into research
```

- **Agents**: Research, Story Writer, Script Director, Character Designer, Art Director, Animation, Voice & Audio, Video Editor, QA, Publishing, Analytics. They exist both as Python classes (headless runtime) and as Claude Code subagents in `.claude/agents/`; skills live in `.claude/skills/`.
- **Resumable**: every stage writes typed JSON into `data/productions/<id>/`. Fresh stages are skipped on resume, and one scene can be regenerated without re-rendering the whole video.
- **QA is a gate**: resolution, fps, codec, black or frozen frames, silence, loudness (−14 LUFS), clipping, durations, scene completeness, motion, character-consistency hashes, subtitle fit and reading speed, text safety, provenance and file integrity. Failures route back to the responsible stage or scene with concrete fixes.
- **Safe by default**: Review mode is the default. Nothing is published without QA passing on the exact file hash, human approval of that hash, publishable provenance, platform limits and authorised OAuth accounts. YouTube uploads are always self-declared *made for kids*.

## Quick start

```bash
uv venv && . .venv/bin/activate
uv pip install -e ".[dev]"              # optional extras: .[qa] (faster-whisper, PySceneDetect), .[cloud], .[s3]
scripts/fetch_models.sh                 # Kokoro-82M TTS (Apache-2.0), ~350 MB
cp .env.example .env                    # add ANTHROPIC_API_KEY etc. (see docs/CREDENTIALS.md)

studio make "A bedtime story about patience for ages 2-4" --preset test   # fast low-res preview (~1 min)
studio make "An Indian folktale about kindness for ages 5-8" --formats reels,shorts,longform
studio dashboard                         # http://127.0.0.1:8000
studio worker                            # background queue + schedules (publishing, analytics, token refresh)
```

Without an Anthropic key the studio runs fully offline. Stories then come from an original template engine and are flagged `offline-template`; those always need human approval before publishing.

## Commands

| Command | Purpose |
|---|---|
| `studio make "<instruction>" [--formats reels,shorts,longform] [--duration 60] [--age 5-8] [--preset test]` | Produce end to end |
| `studio status [<id>]` | Stage table, QA summary, output paths |
| `studio resume <id> [--force stage,...]` | Continue after interruption or failure |
| `studio regenerate <id> --scene s03` / `--line s03_l2` | Targeted regeneration |
| `studio stage run <stage> -p <id>` | Run one stage (used by Claude Code agents) |
| `studio approve <id> --by NAME` | Approve the exact rendered files |
| `studio publish <id> [--dry-run]` | Publish or schedule through the official APIs |
| `studio analytics` | Collect insights and refresh recommendations |
| `studio costs <id>` · `studio styles` · `studio backup` · `studio restore <tar>` | Operations |

## Modes

| Mode | Behaviour |
|---|---|
| A `development` | Never publishes; writes the exact payloads it would send |
| B `review` (default) | Stops at `awaiting_approval`; you approve in the dashboard or CLI |
| C `autonomous` | Daily production and scheduled publishing. Needs `autonomous.enabled`, `publishing.auto_publish`, explicit confirmation in Settings, and authorised accounts |

## Documentation

- [docs/REPOSITORY_RESEARCH.md](docs/REPOSITORY_RESEARCH.md): 90 repositories scored
- [docs/TECHNOLOGY_DECISIONS.md](docs/TECHNOLOGY_DECISIONS.md) · [docs/LICENCE_AUDIT.md](docs/LICENCE_AUDIT.md) · [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/SAFETY_POLICY.md](docs/SAFETY_POLICY.md) · [docs/COSTS.md](docs/COSTS.md) · [docs/CREDENTIALS.md](docs/CREDENTIALS.md)
- [docs/ROADMAP.md](docs/ROADMAP.md) · [docs/MILESTONE_REPORTS.md](docs/MILESTONE_REPORTS.md) · [docs/OPERATIONS.md](docs/OPERATIONS.md)

## Tests

```bash
pytest -q -m "not slow"     # unit tests (seconds)
pytest -q                   # + end-to-end renders at the tiny test preset (~2.5 min on 4 vCPU)
TEST_TTS=kokoro pytest -q   # e2e with real Kokoro voices
```
