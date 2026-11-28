# Cost Model

_All prices are list prices gathered 2026-11-28 from vendor pages and third-party comparisons, several of which disagree. Treat them as planning estimates; the studio records **actual** spend per call in the cost ledger (`studio costs <production>`), which supersedes this table._

## 1. Unit prices used

| Item | Price assumed | Source / note |
|---|---|---|
| Claude Opus 5.5 | $4 / MTok in, $20 / MTok out, cache read $0.20 | Anthropic pricing (default model) |
| Claude Sonnet 5.5 | $2 / $10 per MTok | Cheaper option for metadata/captions |
| Claude Haiku 5.5 | $0.10 / $0.50 per MTok | Drafts, tagging |
| Image (Seedream 4.x via fal) | $0.03–0.04 / image | fal / aggregator listings |
| Image (Nano Banana 2 via fal) | $0.08 / image (1K) | fal listing |
| Image-to-video (Wan 2.2 A14B 720p via fal) | ~$0.08 / s (sources range $0.04–0.40/s by variant) | Verify on fal model page |
| Image-to-video (Kling std via fal) | ~$0.084–0.11 / s | Premium alternative |
| Image-to-video (Seedance 2.0 720p) | ~$0.30 / s | Not in default tiers |
| ElevenLabs | $0.10–0.30 / 1k chars, or Creator plan $22/mo | Premium voice tier |
| Kokoro TTS, procedural music/SFX, puppet animation, FFmpeg | $0 marginal (CPU time) | Local |

## 2. Per-video token budget (60 s short)

| Call | Input tok | Output tok (incl. thinking) |
|---|---:|---:|
| Topic + research | 7k | 4k |
| Story | 6k | 6k |
| Script validation review | 6k | 2k |
| Storyboard + direction | 13k | 9k |
| Character bible | 5k | 3k |
| Art/animation prompts (cloud tiers) | 6k | 4k |
| Keyframe safety & consistency review (8 images) | 16k | 2k |
| Platform metadata (titles, captions, tags) | 4k | 3k |
| **Total** | **~63k** | **~33k** |

Opus 5.5: 63k × $4/M + 33k × $20/M ≈ **$0.91** (≈ $0.80 with system-prompt caching). Sonnet 5.5 ≈ $0.45. Haiku 5.5 ≈ $0.02.

## 3. Per-video estimates

Instagram Reels and YouTube Shorts share the **same 9:16 master** (different metadata/cover), so a "short" below covers both platforms.

| Quality level | What it buys | One short (60 s) | One long-form (6 min, 16:9) |
|---|---|---:|---:|
| `draft` | Offline/Haiku text, local puppet animation, Kokoro, procedural audio | **$0.00–0.05** | **$0.05–0.15** |
| `standard` (default) | Opus text, local animation for most shots, 2 (short) / 6 (long) Wan 2.2 hero shots × 5 s, Kokoro | **~$1.70–2.20** | **~$5–7** |
| `premium` | Opus text, cloud reference-consistent stills for every shot, AI video for ~60% of runtime, ElevenLabs voices | **~$7–10** | **~$30–45** |

Assumes 20–25% regeneration overhead (QA corrections). Long-form premium is dominated by image-to-video seconds (216 s × $0.08 ≈ $17).

| Batch | `draft` | `standard` | `premium` |
|---|---:|---:|---:|
| 10 shorts | ≤ $0.50 | ~$17–22 | ~$70–100 |
| 30 shorts / month | ≤ $1.50 | ~$51–66 | ~$210–300 |
| 30 shorts + 4 long-form / month | ≤ $2 | ~$71–94 | ~$330–480 |

## 4. Fixed infrastructure (monthly, separate from per-video)

| Item | Cost | Required? |
|---|---:|---|
| Host for worker + dashboard (4 vCPU / 8–16 GB VPS) — or your own PC | $0–40 | Yes (one of them) |
| Object storage / backups (~5–10 GB/mo growth) | ~$0.10–1 | Recommended |
| ElevenLabs Creator plan | $22 | Only for premium voices |
| GPU host (on-demand 24 GB GPU, only when self-hosting ComfyUI/ACE-Step) | ~$5–30 variable | No |
| Meta Graph API, YouTube Data API | $0 | Yes (free, quota-limited) |
| Domain + TLS for remote dashboard | ~$1 | Optional |

## 5. Rendering compute (measured on this 4-vCPU dev box)

Measured on 2026-11-28, Indian folktale, Reels + Shorts master (59 s, 1080×1920) plus long-form (74 s, 1920×1080), Kokoro voices: **about 4.5 min of wall time per production without QA corrections** (voice 16 s, animation 75 s, mix 15 s, final encodes 142 s, QA 15 s). A 4-vCPU VPS can therefore render about 10 productions per hour, so 30 shorts a month need under an hour of compute. Details: [MILESTONE_REPORTS.md](MILESTONE_REPORTS.md).

## 6. Development effort estimate

| Milestone | Engineering days (senior, AI-assisted) | External lead time |
|---|---:|---|
| M1 Research & architecture | 2 | — |
| M2 Agents & skills | 1 | — |
| M3 Story & script pipeline | 3 | Anthropic key |
| M4 Characters & scenes | 4 | — |
| M5 Animation & audio | 6 | — |
| M6 Editing & rendering | 4 | — |
| M7 QA | 3 | — |
| M8 Platform exports | 2 | — |
| M9 Instagram & YouTube | 4 | **Meta App Review (days–weeks); YouTube API audit for quota/visibility (weeks)** |
| M10 Analytics & dashboard | 4 | — |
| M11 End-to-end tests | 3 | — |
| M12 Autonomous scheduling | 2 | Account authorisation |
| **Total** | **~38 days** | Start platform reviews early |

## 7. Cost controls built in

- Per-production **budget cap** (`budget.max_usd_per_short`, `budget.max_usd_per_long`); the engine refuses cloud calls that would exceed it and falls back to the local tier.
- Content-addressed **asset cache**: identical prompts/specs never regenerate.
- **Scene-level regeneration** instead of whole-video reruns.
- Character reference sheets generated **once per character** and reused across stories (recurring cast).
- Prompt caching on all agent system prompts.
- Monthly spend report in the dashboard.
