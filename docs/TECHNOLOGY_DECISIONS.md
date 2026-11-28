# Technology Decisions

Each decision records the choice, the alternatives considered, and why. Evidence and scores are in [REPOSITORY_RESEARCH.md](REPOSITORY_RESEARCH.md); licences in [LICENCE_AUDIT.md](LICENCE_AUDIT.md).

## TD-01 Provider tiers instead of a single toolchain

**Decision.** Every generative function (LLM, image, animation, voice, music, SFX) sits behind a provider interface with up to three tiers:

| Tier | When | Example |
|---|---|---|
| `local` | Always available, CPU-only, zero marginal cost | Procedural puppet animator, Kokoro TTS, procedural music |
| `cloud` | API keys present, quality justifies cost | Claude, fal.ai (Seedream / Nano Banana / Wan 2.2 / Kling), ElevenLabs |
| `gpu` | A self-hosted GPU host is configured | ComfyUI (Qwen-Image, Wan 2.2), ACE-Step, Chatterbox |

`quality_level` (`draft` / `standard` / `premium`) picks tiers per function, e.g. `standard` = Claude + local animation for most shots + Wan 2.2 for two hero shots + Kokoro.

**Why.** The dev environment has no GPU and no keys; the business needs predictable cost. Tiering lets the full pipeline be built and tested now, and quality to be bought per video rather than per architecture.

## TD-02 Own stage engine with JSON manifests (no LangGraph / CrewAI / Prefect)

**Decision.** A production is a directory `data/productions/<id>/` holding `manifest.json` plus one JSON artefact per stage. The engine runs the 18 stages in order, skips stages whose outputs are valid and whose input hash is unchanged, and retries only the failing stage (or a single scene inside it).

**Why.** The workflow is a fixed, typed DAG. Framework abstractions would hide the one property we need most — resumability with per-scene granularity — behind generic state graphs. Manifests are human-readable, diffable, and trivially backed up.

## TD-03 Two orchestration drivers over one implementation

**Decision.** The Python `studio` package implements every stage. It is driven either by:
1. **Headless runtime** – `studio make "..."` / Huey workers, for autonomous operation; agents are Python classes calling Claude with Pydantic-validated structured outputs.
2. **Claude Code** – `.claude/agents/*.md` specialist subagents that call the same stage commands (`studio stage run <stage> --production <id>`), inspect artefacts and decide on corrections. The orchestrator delegates; it never re-implements stage logic.

**Why.** The brief requires Claude Code subagents *and* genuine autonomy. Sharing one implementation keeps both honest.

## TD-04 Claude for all language and judgement work

**Decision.** Anthropic SDK, default model `claude-opus-5-5` (configurable per agent), `output_config.format` JSON-schema structured outputs generated from Pydantic models, automatic prompt caching on the stable system prompt, server-side refusal fallbacks enabled (`fallbacks: "default"`). Cheap judgement calls (hashtag generation, caption variants) can be routed to a cheaper model via config.

**Why.** Story quality and safety judgement are the core of the product. Structured outputs remove a whole class of parse failures.

**Offline provider.** A deterministic template-based story engine (original story skeletons × morals × characters × settings) lets the pipeline run with no key; its stories are flagged `generator=offline-template` and require human approval before publishing.

## TD-05 Parametric puppet characters as the consistency backbone

**Decision.** Each character is a locked `CharacterSpec` (species template, proportions, palette hex codes, outfit, accessories, eye/mouth style). The local renderer draws it identically in every scene; a SHA-256 of the spec is stored per scene and QA rejects any mismatch. In cloud tiers the same spec drives (a) a reference sheet render, (b) the text prompt, (c) reference images for multi-reference models.

**Why.** "Never randomly redesign an established character" becomes a verifiable invariant instead of a hope.

## TD-06 Animation = puppet animation + virtual camera, with AI video for hero shots

**Decision.** The local animator provides: idle breathing, blinking, walk cycles, jumps, waves, emotion poses, mouth visemes from audio, squash-and-stretch, multi-layer parallax backgrounds, camera moves (push, pull, pan, tilt, follow, gentle shake), particles (fireflies, leaves, rain, sparkles). Style-specific frame cadence (clay and paper-cut animate "on twos" at 12 fps inside a 30 fps container). Cloud/GPU tiers replace selected shots with Wan 2.2 image-to-video clips seeded from the rendered keyframe.

**Why.** No maintained open project animates arbitrary cartoon animals; image-to-video is costly per second and drifts off-model on long clips. Mixing both gives motion everywhere and spend only where it shows.

## TD-07 Dynamic creative direction engine with style memory

**Decision.** For each story the Creative Direction Engine chooses a coherent `CreativeDirection` (visual style, palette, typography, composition grammar, camera language, transition set, narration style, music style, SFX palette, pacing, subtitle style). Inputs: story genre/mood/culture/age band, user preferences, and **style memory** (last N productions). Scoring penalises recency of the same style, palette family, font, music mode and transition set; Claude may propose the direction in cloud mode, but the engine validates it against the style library and the repetition rules. The direction is locked in the manifest for the whole production.

**Why.** Prevents the "one template, new script" failure mode while guaranteeing intra-story consistency.

## TD-08 FFmpeg + Python compositor (no MoviePy, Remotion deferred)

**Decision.** Frames are composed with Pillow/NumPy and streamed as raw RGB into an `ffmpeg` subprocess (H.264 High, yuv420p, AAC 48 kHz, `+faststart`). Scenes render in parallel processes and are concatenated with transitions rendered by the compositor itself (so every transition is style-aware).

**Why.** Full control over per-frame drawing; deterministic; CPU-parallel; no Chromium. Remotion remains an option for typography-heavy styles (licence free for ≤3-person teams).

## TD-09 Aspect-ratio recomposition, not cropping

**Decision.** Scene layouts are authored in a normalised *stage* coordinate system (characters' positions, prop anchors, focal points). Each export format has a `FramingPolicy`: 9:16 uses tighter framing, vertically stacked subtitle-safe zones and closer character spacing; 16:9 shows more environment, adds establishing shots, intro and outro. Backgrounds are generated at the target aspect. Long-form adds scenes (the Script Director writes an extended cut) rather than stretching.

## TD-10 Audio: Kokoro default, ElevenLabs premium, procedural music

- Narration and dialogue: Kokoro-82M via `kokoro-onnx` (Apache weights, CPU). Distinct character voices from Kokoro's licensed voice set plus speed/pitch shaping. ElevenLabs pre-made voices in premium. **No voice cloning** unless a consent record exists in `data/consents/`.
- Music: procedural composer (mode, tempo, progression, instrumentation chosen by the creative direction; Indian-folktale directions use a drone + pentatonic raga-inspired scale and a tabla-like percussion synth). GPU tier: ACE-Step.
- SFX: procedural synthesiser (whoosh, chime, pop, footsteps, splash, birdsong, wind, boing, sparkle, knock) + optional CC0 library with provenance.
- Mix: speech-ducked music, EBU R128 loudness to −14 LUFS integrated, −1.5 dBTP true peak.

## TD-11 Subtitles from the script, verified by ASR

Subtitle text is the exact script line; timing comes from the synthesised segment durations. QA runs faster-whisper (when installed) on the final mix and fails the video if word error rate vs. script exceeds the threshold. Subtitle layout is measured with the actual font to guarantee no overflow inside the platform safe area.

## TD-12 QA as a gate, not a report

QA produces a machine-readable `qa_report.json` with per-check pass/fail, severity, the responsible stage and the affected scene. The engine routes failures back to that stage (scene-level when possible) up to `max_corrections` times. Publishing requires `qa.passed == true` on the exact file hash being published.

## TD-13 Data & storage

SQLAlchemy 2 with SQLite (WAL mode) for metadata; `STUDIO_DATABASE_URL` switches to PostgreSQL. Media lives on the filesystem under `data/` (content-addressed cache in `data/cache/`), with an S3-compatible backend slot for object storage. Backups: `studio backup` writes a timestamped tarball of the DB + manifests (+ optionally media).

## TD-14 Queue & scheduling: Huey on SQLite

Huey's SQLite storage gives background jobs and periodic tasks (autonomous production tick, publish-due check, analytics collection) with no Redis. Swappable to Redis/RQ when scaling to multiple workers.

## TD-15 Publishing via official APIs only

- **YouTube:** `google-api-python-client`, OAuth 2.0 (installed-app or web flow), resumable `videos.insert`, `thumbnails.set`, `status.privacyStatus`, `status.publishAt` (requires `private`), `status.selfDeclaredMadeForKids = true`, category 1 (Film & Animation) or 27 (Education).
- **Instagram:** Instagram API with Instagram Login (`graph.instagram.com`), scopes `instagram_business_basic`, `instagram_business_content_publish`, `instagram_business_manage_insights`; resumable upload of the local MP4 to `rupload.facebook.com` (no public hosting needed); container status polling; `media_publish`; publishing-limit check before each post. Long-lived tokens (60 days) refreshed automatically. Instagram has no API scheduling for Reels, so the studio schedules locally.
- Tokens encrypted at rest with Fernet (`STUDIO_SECRET_KEY`); never logged.
- No password automation, no engagement automation, no private APIs.

## TD-16 Dashboard: FastAPI + Jinja2 + HTMX

Server-rendered pages, no JS build chain, same process exposes a JSON API and the OAuth callback endpoints. Bound to `127.0.0.1` by default; optional HTTP basic auth for remote access.

## TD-17 Kids' safety by construction

Safety is enforced at four points: (1) topic/story generation prompts with an explicit content policy; (2) a deterministic lexicon + rules check on every text artefact; (3) a Claude safety review of story, script and sampled keyframes (cloud tier); (4) the publishing gate (made-for-kids flags, provenance completeness, no placeholder assets, no personal data). See [SAFETY_POLICY.md](SAFETY_POLICY.md).
