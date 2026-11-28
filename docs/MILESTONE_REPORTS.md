# Milestone Reports

_Session 1 — 2026-11-28. Environment: 4 vCPU, 15 GB RAM, no GPU, FFmpeg 6.1, Python 3.13. No application API keys configured, so everything below ran on the `local` tier (offline story engine, Kokoro TTS, procedural animation and audio)._

## Summary

| Milestone | Status | Evidence |
|---|---|---|
| 1 Research & architecture | ✅ Done | 90 repos scored with live GitHub metadata; 9 docs |
| 2 Agents & skills | ✅ Done | 11 subagents in `.claude/agents/`, 7 skills in `.claude/skills/`, `CLAUDE.md` |
| 3 Story & script pipeline | ✅ Done (offline tested; Claude path unit-tested with a fake client) | `tests/test_story_creative.py`, `tests/test_llm.py` |
| 4 Characters & scenes | ✅ Done | 18-species rig, 14 environments, reference sheets, consistency hashes |
| 5 Animation & audio | ✅ Done | puppet animator, Kokoro voices, composer, SFX, mixer |
| 6 Editing & rendering | ✅ Done | xfade transitions, ASS subtitles, H.264/AAC renders |
| 7 QA | ✅ Done | 29 checks plus a correction loop, verified on deliberately broken media |
| 8 Platform exports | ✅ Done | 9:16 master (Reels + Shorts) and recomposed 16:9 with cards and thumbnail |
| 9 Instagram & YouTube | ⚠️ Implemented; tested against mocked APIs only | `tests/test_publish.py`. **Not yet run against live accounts (no credentials)** |
| 10 Analytics & dashboard | ✅ Dashboard verified in a browser; analytics collection untested live | screenshots, `tests/test_dashboard.py` |
| 11 End-to-end tests | ✅ 47 tests pass (`pytest -q`, about 2.5 min) | see below |
| 12 Autonomous operation | ⚠️ Scheduler and refusals implemented and tested; needs live accounts to enable | `autonomous_tick` refuses while disabled or unauthorised |

## Measured end-to-end runs

| Run | Settings | Result |
|---|---|---|
| Honesty story, 9:16 | test preset 270×480@15, Kokoro | 58.4 s video, QA pass, 42 s wall |
| Bedtime/patience, 9:16 + 16:9 | test preset, placeholder TTS | short 53.1 s + long 72.5 s, QA pass (after fixes below) |
| Indian folktale/kindness, Reels + Shorts + long-form | **1080×1920 and 1920×1080 @30**, Kokoro | short 59.4 s, long 73.6 s, both QA pass, status `awaiting_approval` |

Full-HD stage timings (4 vCPU): voice 16 s · scene art 2 s · animation of both cuts 75 s · audio mix 15 s · final encodes 142 s (x264 `medium` with libass) · QA 15 s. That is **about 4.5 min per production with no corrections**. The first HD run took 16 min because two correction rounds each re-encoded both cuts; that run exposed the loudness bug below.

Automatic style choices across runs: watercolour storybook (honesty), paper-cut and Indian traditional (Indian folktales), soft pastel or watercolour (bedtime). Style memory prevented back-to-back repeats in tests.

## Failures found and fixed this session

| # | Symptom | Root cause | Fix | Guard |
|---|---|---|---|---|
| 1 | Engine crashed at stage 1 | Bound methods called with an extra arg | Call `stage.fn()` | e2e tests |
| 2 | Background trees swamped 9:16 frames | Scenery scaled to frame height | Scale to `min(unit, 0.3 × width)` | Visual check |
| 3 | Right arm crossed the body; stick-like tails | Sign convention; straight polyline | Symmetric outward angles; curved wagging tail | Visual check |
| 4 | Close-ups framed small species too low, under subtitles | Camera ignored character scale | Scale-aware head targeting, bias above the subtitle zone | Visual check |
| 5 | Subtitles too fast for young children | Adult TTS pace | Age-band speech pacing (0.88 / 0.93 / 1.0) | `subtitle_reading_speed` check |
| 6 | Long-form outro failed the motion check; loop wasted rounds | Static title cards; no correction route | Animated cards (zoom, hop/cheer) | e2e long-form test |
| 7 | A static scene still failed after corrections | The same fix was reapplied each round | Escalating per-scene correction levels | correction-plan test |
| 8 | **Re-rendered scenes never reached the final video** | Timeline stored clip paths, not content; render didn't declare `edit` | Timeline binds clip SHA-256; full dependency audit | `test_declared_dependencies_cover_artifacts_read` (mutation-verified) |
| 9 | Dependency-audit test passed even with the bug reintroduced | `rstrip()` char-set bug, and transitive deps accepted | Exact key normalisation; require *direct* deps | Mutation re-check |
| 10 | Final mix measured −15.3 LUFS (target −14) | FFmpeg `loudnorm` fell back from linear mode | Measured gain plus a true-peak limiter, with verify-and-correct | `test_ducking_and_loudnorm` (±0.5 LU) |
| 11 | The loudness correction lowered the music | Wrong correction direction | Music gain changes only for peaks, clipping or silence | correction-plan test |
| 12 | Backups could miss WAL pages | Tarred a live SQLite file | SQLite online-backup snapshot | `test_backup_restore_roundtrip` |

## Not yet verified (needs your credentials or input)

- Live **Claude** story generation (needs `ANTHROPIC_API_KEY`). The call shape (structured outputs, prompt caching, refusal fallbacks, cost ledger) is unit-tested against a fake client.
- Live **Instagram** and **YouTube** publishing, token refresh, insights and retention. All flows are implemented against the official endpoints and tested with mocked HTTP.
- Cloud image and video tiers (fal.ai: Seedream / Nano Banana / Wan 2.2) are designed (TD-01, COSTS.md) but **not implemented yet**. The `standard` and `premium` levels currently render with the local animator.
- ElevenLabs voices: client implemented, untested (no key).
- `faster-whisper` ASR check and Claude vision review: implemented, untested here (optional extra, no key).
- The Docker image has not been built in this session.

## Known limitations and next steps

1. Implement the fal.ai provider: reference-consistent hero stills plus Wan 2.2 image-to-video for `hero` shots, behind the budget guard.
2. Speed up final encodes (x264 `veryfast`/`fast` for Reels, or render subtitles in the compositor) to cut the 142 s.
3. Offline long-form stories run about 70–75 s, short of the 240 s target. Claude-written stories are prompted for the full length; the offline engine needs more `longform_only` scenes.
4. Hindi narration (Kokoro has Hindi voices), recurring cast across episodes, A/B testing of hooks and thumbnails.
