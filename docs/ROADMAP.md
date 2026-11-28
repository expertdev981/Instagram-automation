# Implementation Roadmap

Each milestone ends with: what was built, files created, dependencies, test results (including failures and fixes), and updated docs — recorded in [MILESTONE_REPORTS.md](MILESTONE_REPORTS.md).

| # | Milestone | Deliverables | Exit criteria |
|---|---|---|---|
| 1 | Research & architecture | REPOSITORY_RESEARCH, TECHNOLOGY_DECISIONS, LICENCE_AUDIT, ARCHITECTURE, SAFETY_POLICY, COSTS, CREDENTIALS, this roadmap | Docs reviewed; stack selected |
| 2 | Agents & skills | `.claude/agents/*` (orchestrator + 11 specialists), `.claude/skills/*`, `CLAUDE.md` | Every agent maps to a CLI stage command; skills reference real commands |
| 3 | Story & script pipeline | Config, DB, workspace/manifest, stage engine, LLM providers (Claude + offline), safety checks, stages 1–5 | Offline run produces valid TopicBrief → Storyboard; resume skips completed stages; unit tests green |
| 4 | Characters & scenes | Creative direction engine + style memory, style library (10 styles), character rigs, backgrounds, reference sheets, stage 6–7 | Different stories get different directions; same character renders identically across scenes (hash test) |
| 5 | Animation & audio | Puppet animator, camera, particles, Kokoro TTS + offline fallback, procedural music + SFX, mixer | Clips have motion energy; voice lines non-silent; loudness within target |
| 6 | Editing & rendering | Timeline, transitions, subtitles, FFmpeg encoder | Playable MP4s with burned subtitles and mixed audio |
| 7 | QA | Media checks, safety, consistency, provenance, correction routing | Deliberately broken renders are caught and routed to the right stage |
| 8 | Platform exports | 9:16 master (Reels + Shorts) and 16:9 long-form recomposed, covers, thumbnails, metadata | Presets validated by QA |
| 9 | Publishing | Instagram + YouTube clients, OAuth, token vault, gate, limits, dry run | Mocked-API tests green; live test once credentials exist |
| 10 | Analytics & dashboard | Insight collection, recommendations, dashboard pages | Dashboard renders every page against real production data |
| 11 | End-to-end tests | Full instruction → exports → dry-run publish | `studio make "..."` produces QA-passed videos |
| 12 | Autonomous operation | Huey periodic tasks, schedule, limits, mode C activation flow | Autonomous mode refuses until accounts authorised and enabled explicitly |

## Phase 2 (after launch)

- Self-hosted GPU profile (ComfyUI + Qwen-Image + Wan 2.2, ACE-Step music) in Docker Compose.
- Blender headless 3D / clay style.
- Hindi and other language narration (Kokoro includes Hindi voices).
- Recurring cast across episodes ("series bible").
- A/B testing of hooks/thumbnails driven by analytics.
