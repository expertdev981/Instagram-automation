# Architecture

## 1. Overview

```mermaid
flowchart LR
    U[User instruction / schedule] --> O[Orchestrator<br/>studio engine or Claude Code]
    O --> R[Research Agent]
    R --> SW[Story Writer]
    SW --> SD[Script Director]
    SD --> CD[Creative Direction Engine<br/>+ Style Memory]
    CD --> CH[Character Designer]
    CH --> AD[Art Director]
    AD --> AN[Animation Agent]
    SD --> VA[Voice & Audio Agent]
    AN --> VE[Video Editor]
    VA --> VE
    VE --> QA[QA Agent]
    QA -- fail: route to stage/scene --> AD
    QA -- fail --> VA
    QA -- fail --> SW
    QA -- pass --> EX[Platform exports]
    EX --> GATE{Publishing gate<br/>mode · approval · limits · QA hash · provenance}
    GATE --> PB[Publishing Agent<br/>Instagram · YouTube]
    PB --> AA[Analytics Agent]
    AA -- insights --> R
    AA -- insights --> SW
```

Every box is a Python agent class (headless runtime) **and** a Claude Code subagent definition in `.claude/agents/` that drives the same code through the `studio` CLI.

## 2. Layers

| Layer | Package | Responsibility |
|---|---|---|
| Interface | `studio/cli.py`, `studio/dashboard/` | CLI, dashboard, OAuth callbacks, JSON API |
| Orchestration | `studio/pipeline/` | Stage graph, manifests, resume, retry, correction loop, audit |
| Agents | `studio/agents/` | One class per specialist; pure functions of (inputs, providers) → typed outputs |
| Creative | `studio/creative/` | Style library, direction engine, style memory |
| Providers | `studio/llm/`, `studio/providers/`, `studio/audio/` | LLM, image, video, TTS, music, SFX — tiered (`local` / `cloud` / `gpu`) |
| Rendering | `studio/render/` | Characters (rigs), backgrounds, camera, particles, textures, subtitles, compositor, FFmpeg encoder |
| QA & safety | `studio/qa/`, `studio/safety/` | Media checks, content safety, consistency, provenance verification |
| Distribution | `studio/export/`, `studio/publish/`, `studio/analytics/` | Presets, publishing clients, token vault, schedule & limits, insights |
| Core | `studio/config.py`, `studio/db.py`, `studio/storage.py`, `studio/costs.py`, `studio/audit.py` | Settings, persistence, workspace files, cost ledger, audit log |

## 3. Production workspace (resumable state)

```
data/productions/<production_id>/
  manifest.json            # stage states, input/output hashes, attempts, costs, mode, approvals
  01_topic.json            # TopicBrief
  02_research.json         # ResearchNotes
  03_story.json            # Story
  04_validation.json       # ValidationReport
  05_storyboard.json       # Storyboard (scenes + shots, per-format framing)
  05_direction.json        # CreativeDirection (locked)
  06_characters.json       # CharacterBible (locked specs + reference sheet paths)
  07_scene_art.json        # per scene: background layers, keyframes, asset ids
  08_animation.json        # per scene: rendered clip paths per format
  09_voice.json            # per line: wav path, duration, voice id
  10_audio.json            # music + sfx cue sheet, stems
  11_edit.json             # timeline (EDL) per format
  12_subtitles.json        # cues per format (+ .srt / .vtt files)
  13_render.json           # final file paths + hashes per format
  14_qa.json               # QAReport per format
  15_corrections.json      # correction log
  16_exports.json          # per platform: file, cover, thumbnail, metadata
  17_publish.json          # publication records
  18_analytics.json        # latest insight snapshot
  assets/ characters/ scenes/ audio/ renders/ exports/
```

A stage is **skipped on resume** when its output file exists, validates against its schema, and the recorded input hash equals the hash of its current inputs. Changing a scene invalidates only downstream artefacts for that scene (scene-level hashes in `07`–`12`).

## 4. Stage contracts

| # | Stage | Agent | Input | Output | Validation | Retry granularity |
|---|---|---|---|---|---|---|
| 1 | Topic selection | Research | Instruction, topic DB, analytics insights, style memory | `TopicBrief` | Not a near-duplicate of last 60 topics (Jaccard on keywords); age band set; safety lexicon clean; IP blocklist clean | Stage |
| 2 | Story research | Research | TopicBrief | `ResearchNotes` (themes, cultural notes, facts to verify, originality guardrails) | Facts list present for educational genres; sources are public-domain or general knowledge | Stage |
| 3 | Original script | Story Writer | TopicBrief, ResearchNotes | `Story` (title, logline, characters, scenes with narration + dialogue, moral) | 3-act structure, 5–14 scenes (short) / 12–30 (long), target word count ±15% of duration × WPM, moral present | Stage |
| 4 | Script validation | QA (text) | Story | `ValidationReport` | Safety rules, reading level for age band, no IP terms, no engagement bait, grammar heuristics; LLM review in cloud tier | Back to 3 (max 2) |
| 5 | Storyboard + direction | Script Director + Creative Engine | Story, style memory, preferences | `Storyboard`, `CreativeDirection` | Every scene has shots with duration, camera, action, background, transition; total duration within ±10% of target; direction differs from recent productions per repetition rules | Stage |
| 6 | Characters | Character Designer | Story, CreativeDirection | `CharacterBible` + reference sheets (PNG) | Every speaking character has a locked spec + voice; palette contrast vs. backgrounds; spec hashes recorded | Per character |
| 7 | Scene art | Art Director | Storyboard, Bible, Direction | Background layers + keyframes per scene per format | Image exists, correct size, not blank (std-dev > threshold), character spec hash matches bible | Per scene |
| 8 | Animation | Animation Agent | Scene art, storyboard, voice timings | Clips per scene per format | Frame count = duration × fps; motion energy > threshold (not static unless `static_ok`) | Per scene |
| 9 | Voice | Voice & Audio | Story lines, Bible voices | WAV per line + durations | Non-silent, peak < −1 dBFS, duration within bounds | Per line |
| 10 | Music & SFX | Voice & Audio | Direction, storyboard cues | Music stem, SFX stems, cue sheet | Stems exist, correct length, provenance recorded | Per stem |
| 11 | Edit | Video Editor | Clips, audio, storyboard | Timeline (EDL) per format | Timeline covers all scenes in order; audio/video lengths match ±1 frame | Per format |
| 12 | Subtitles | Video Editor | Timeline, lines | Cues + .srt/.vtt per format | Every spoken line has a cue; layout fits safe area at chosen font size | Per format |
| 13 | Render | Video Editor | Timeline, clips, mix, subtitles | Final MP4 per format | ffprobe readable; codec/profile/pix_fmt/fps/resolution match preset | Per format |
| 14 | QA | QA Agent | Final MP4s, manifest, provenance | `QAReport` per format | See §6 thresholds | — |
| 15 | Correction | Orchestrator | QAReport | Corrections log; re-run of failing stage/scene | Max `qa.max_corrections` rounds, then status `needs_human` | Targeted |
| 16 | Platform export | Publishing | Render, Story | Cover, thumbnail, title, caption, description, tags per platform | Lengths within platform limits; hashtags ≤ limit; no blocked terms | Per platform |
| 17 | Publishing | Publishing | Export, gate decision | Publication records (IDs, URLs) | Gate passed; API confirms published / scheduled | Per platform, idempotent |
| 18 | Analytics | Analytics | Publication records | Insight snapshots; recommendations | API data stored; recommendations fed to research | Periodic |

### Execution order vs. brief step numbers

Stages run in **dependency order**. Animation needs real voice durations for timing and lip-sync, so voice (step 9) runs before animation (step 8):

`topic(1) → research(2) → story(3) → validation(4) → storyboard+direction(5) → characters(6) → scene_art(7) → voice(9) → timing(11a) → animation(8) → edit/timeline(11b) → music+SFX+mix(10) → subtitles(12) → render(13) → qa(14) ⇄ corrections(15) → export(16) → publish(17) → analytics(18)`

Each stage declares the artefacts it reads as **direct** dependencies. Freshness is a hash over those files, and a test (`test_declared_dependencies_cover_artifacts_read`) fails if a stage loads an artefact it doesn't declare. Timelines bind clip **content hashes**, so a re-rendered scene always propagates to the final video.

## 5. Creative Direction Engine

```mermaid
flowchart TD
    S[Story: genre, mood, culture, age band, setting] --> C[Candidate generation<br/>style library × compatibility rules]
    P[User preferences<br/>allowed/blocked styles, weights] --> C
    C --> SC[Scoring: fit to story + novelty vs style memory + preference weight]
    M[(Style memory<br/>last N productions)] --> SC
    SC --> D[CreativeDirection<br/>visual style · palette · typography · composition grammar<br/>camera language · transitions · narration · music · SFX · pacing · subtitles]
    D --> L[Locked in manifest for this story]
    D --> M
```

Novelty is computed per dimension (style, palette family, typeface, transition set, camera language, music mode) with exponential recency decay, so a style can return after a few productions but never back-to-back unless the user pins it.

## 6. Quality thresholds (defaults, `config/studio.yaml`)

| Check | Threshold |
|---|---|
| Resolution / aspect / fps / codec | Exact match to preset (1080×1920 or 1920×1080, 30 fps, H.264 High, yuv420p, AAC 48 kHz) |
| Duration | Within ±10% of target and within platform max (Reels ≤ 180 s default cap; Shorts ≤ 180 s) |
| Black frames | No black segment ≥ 0.5 s except designated fade transitions (≤ 0.4 s) |
| Frozen frames | No freeze ≥ 2.5 s unless scene flagged `static_ok` |
| Audio present | Audio stream exists; no silence ≥ 2.0 s outside planned pauses |
| Loudness | −14 LUFS ±1.5; true peak ≤ −1.0 dBTP |
| Clipping | Sample peak < 0 dBFS (no clipped samples > 0.1%) |
| Subtitles | Every cue fits safe area; ≤ 2 lines; ≥ 1.0 s on screen; reading speed ≤ 17 chars/s |
| Scenes | Number of rendered scenes = storyboard scenes; order preserved |
| Character consistency | Spec hash per scene = bible hash; palette distance of character crops ≤ threshold (local); vision similarity ≥ 0.8 (cloud) |
| Speech ↔ script | WER ≤ 15% (when faster-whisper installed) |
| Safety | Zero critical findings |
| Provenance | Every asset has a provenance record and `publishable=true` |

## 7. Operating modes

| Mode | Behaviour |
|---|---|
| `development` (A) | Full pipeline; publishing stage is a dry run that writes the API payloads it *would* send |
| `review` (B, **default**) | Pipeline stops at `awaiting_approval`; dashboard/CLI approval records approver + file hash; then scheduled publishing |
| `autonomous` (C) | Requires `autonomous.enabled: true` **and** authorised accounts **and** a completed dry-run; publishes on schedule within daily/weekly limits |

The publishing gate refuses if: mode forbids, QA not passed for that exact file hash, any asset non-publishable (e.g. placeholder audio), approval missing in review mode, limits reached, tokens invalid, or the platform's own publishing limit is exhausted.

## 8. Data model (SQLite → PostgreSQL)

`topics` (id, title, genre, moral, keywords, age_band, status, score, source) · `productions` (id, topic_id, instruction, mode, status, quality_level, target_duration, created/updated) · `stage_runs` (production_id, stage, scene, attempt, status, started/ended, error, cost) · `assets` (id, production_id, kind, path, sha256, format, scene) · `provenance` (asset_id, generator, model, version, licence, prompt_hash, publishable, cost_usd) · `style_history` (production_id, style, palette, font, transitions, camera, music_mode, created) · `publications` (production_id, platform, format, remote_id, url, status, scheduled_for, published_at, payload_hash) · `analytics_snapshots` (publication_id, captured_at, metrics JSON) · `audit_log` (ts, actor, action, target, details) · `settings` (key, JSON value) · `oauth_tokens` (platform, account_id, encrypted blob, expires_at).

## 9. Security

- Secrets only from environment / `.env` (never committed); OAuth tokens encrypted with Fernet using `STUDIO_SECRET_KEY`.
- Logs redact tokens, keys and `Authorization` headers.
- Dashboard binds to localhost; optional basic auth; OAuth `state` parameter verified (CSRF).
- ComfyUI / GPU services isolated, no access to studio secrets.
