# Repository Research

_Research date: 2026-11-28. Live metadata (stars, last push, licence, archived flag) was pulled from the GitHub search API on that date; scores and decisions are the studio architect's assessment. Raw data: [`research/repo_scores.csv`](research/repo_scores.csv). Regenerate tables with `python scripts/score_repos.py` and `python scripts/score_repos.py --ops`._

## 1. Method

1. **Discovery** – 90 candidate repositories across the 23 categories in the brief, chosen from prior knowledge of the 2024–2026 open-source media-AI landscape plus newer entrants (Wan 2.2, Qwen-Image, Chatterbox, IndexTTS, ACE-Step, HunyuanVideo-1.5, OmniGen2, FramePack).
2. **Live metadata** – GitHub search API (`repo:` qualifiers, batched). Four repositories (LivePortrait, idiap/coqui-ai-TTS, revideo, facebook-python-business-sdk, MM-StoryAgent) did not return from the scoped search endpoint; they are scored from prior knowledge and marked `n/a` stars.
3. **Licence verification** – model *weights* licences were checked separately from *code* licences, because that is where most commercial traps are (FLUX.1-dev, MusicGen, F5-TTS, XTTS, fish-speech, ChatTTS all have permissive code but non-commercial weights). See [LICENCE_AUDIT.md](LICENCE_AUDIT.md).
4. **Scoring** – each candidate scored 1–10 on six criteria, weighted as specified:

| Criterion | Weight | What a 10 means |
|---|---:|---|
| Production quality (PQ) | 25% | Output quality suitable for a commercial kids' channel |
| Automation capability (AU) | 20% | Fully headless, scriptable, deterministic seeds, no GUI |
| Integration capability (IN) | 20% | Clean Python/HTTP API, stable I/O formats, easy to wrap |
| Maintenance (MA) | 15% | Active commits in last 90 days, not archived, healthy issue flow |
| Cost efficiency (CE) | 10% | Free/local or cheap per output, runs on modest hardware |
| Licence suitability (LI) | 10% | Permissive for commercial use of code **and** weights/outputs |

5. **Selection rule** – one primary tool per function, plus at most one alternative where there is a clear reason (different cost tier or hardware tier). Tools whose licence blocks commercial use are rejected regardless of score.

## 2. Development-environment findings

| Item | Finding | Consequence |
|---|---|---|
| CPU / RAM | 4 vCPU, 15 GB RAM | CPU rendering of 1080p is feasible (~1–3 min per 60 s video) |
| GPU | **None** (`nvidia-smi` absent) | Self-hosted diffusion/video models cannot run here; GPU tier must be a remote ComfyUI host or cloud API |
| FFmpeg | 6.1.1 system build with `ffprobe` | Core media engine available; all QA filters (blackdetect, freezedetect, ebur128, astats, silencedetect) present |
| Python / Node | 3.13 / 22 | Python orchestration; Node available if Remotion is later adopted |
| Docker | Installed | Reproducible deployment image is practical |
| Network | PyPI, Hugging Face, GitHub, Meta Graph, Google APIs reachable | Kokoro weights can be fetched; API integrations testable once keys exist |
| Credentials | No Anthropic / fal / ElevenLabs / Meta / Google keys for the app | Pipeline must have a fully **offline provider tier** so it can be built and tested end-to-end now |

## 3. Key findings by category

**AI video & image-to-video.** Wan 2.2 (Apache-2.0 weights, actively maintained, 19k★) is the clear open leader and is also hosted on fal.ai, so the same model is reachable both as a cloud API (no GPU) and self-hosted via ComfyUI + `kijai/ComfyUI-WanVideoWrapper`. LTX-Video is the fast/cheap tier. HunyuanVideo is high quality but its community licence excludes the EU, UK and South Korea – unacceptable for a channel with a global audience. Mochi and CogVideoX are outclassed for stylised cartoon content. Closed models (Kling, Seedance, Veo) are available through fal.ai as a premium tier only.

**Image generation & character consistency.** The decisive 2025–2026 shift is that multi-reference *editing* models (Gemini "Nano Banana" family, Seedream 4/5, FLUX Kontext pro) accept 10–14 reference images and keep a character on-model far better than IP-Adapter/PuLID/InstantID, which were built for photoreal human faces and are mostly stale. So consistency is achieved by: (1) a generated character reference sheet, (2) passing the sheet as references to every scene render, (3) a QA similarity check. Self-hosted path: Qwen-Image (Apache) in ComfyUI. FLUX.1-dev / Kontext-dev weights are **non-commercial** – only the BFL/fal API versions carry commercial rights.

**2D / 3D animation.** No maintained open project animates arbitrary cartoon characters well: AnimatedDrawings is archived and humanoid-only; AnimateDiff is superseded. Two complementary approaches were chosen instead: (a) a **built-in parametric puppet animator** (layered vector characters with bones, blinking, visemes, squash-and-stretch, parallax backgrounds and virtual camera) – zero cost, CPU-only, perfectly consistent; (b) **image-to-video** (Wan 2.2) for hero shots in the cloud/GPU tiers. Blender (headless `bpy` as subprocess) is the Phase-2 route to true 3D/clay styles.

**Lip sync.** Rhubarb Lip Sync is purpose-built for 2D cartoon mouth shapes (Preston-Blair visemes) and maps directly onto the puppet rigs. Wav2Lip is research/non-commercial; SadTalker and LivePortrait target photoreal faces and carry non-commercial insightface dependencies. LatentSync (Apache) is kept optional for AI-video close-ups.

**TTS.** Kokoro-82M (Apache weights, CPU real-time via `kokoro-onnx`) is the default local narrator. Chatterbox (MIT, emotion control) is the expressive local tier when a GPU exists. ElevenLabs is the premium cloud tier (commercial licence on paid plans; we use only its pre-made/licensed voices). Rejected on licence: F5-TTS weights, XTTS, fish-speech weights, ChatTTS, IndexTTS (commercial use needs permission).

**Music & SFX.** MusicGen/AudioGen weights are CC-BY-NC – rejected. ACE-Step (Apache) is the GPU music tier; Stable Audio Open is optional for SFX (community licence, revenue cap). The default tier is a **built-in procedural composer and SFX synthesiser**, which makes provenance trivial (every note is generated by our own code) and costs nothing.

**Subtitles.** Because we author the script and synthesise the speech, subtitle text is known exactly; timing comes from the TTS engine's per-segment durations. faster-whisper (MIT, CPU int8) transcribes the final mix in QA to verify the audio actually says what the subtitles say (word-error-rate gate).

**Editing / rendering.** FFmpeg (subprocess) + a Python frame compositor (Pillow/NumPy, frames piped to FFmpeg) was chosen over MoviePy (slow per-frame Python), Remotion (excellent, but adds a Chromium/Node stack and a company licence once the team reaches 4 people) and MLT (XML-heavy). Remotion stays on the shortlist for typography-heavy styles.

**QA.** FFmpeg filters cover black/frozen frames, loudness (EBU R128), clipping and silence; PySceneDetect validates scene counts; faster-whisper validates speech; Claude vision reviews sampled keyframes for content safety and character consistency. VMAF needs a reference video, which we don't have. NudeNet is AGPL – replaced by LLM-vision review.

**Agent orchestration.** LangGraph, CrewAI and AutoGen (now archived) would duplicate what Claude Code subagents already provide and add an abstraction over what is really a fixed, typed DAG. Decision: our own small stage engine with JSON manifests (resume, per-stage retry) + Huey (SQLite-backed queue and periodic tasks) + Claude Code subagents for interactive/supervised orchestration.

**Publishing.** YouTube: official `google-api-python-client` (resumable upload, thumbnails, `publishAt`, `selfDeclaredMadeForKids`). Instagram: there is no official Python SDK for content publishing; the Instagram API with Instagram Login is a handful of REST calls, implemented directly with `httpx`. `instagrapi` (private API, password login) is rejected as a Terms-of-Service violation, as the brief requires.

**All-in-one "AI video" projects** (MoneyPrinterTurbo 146k★, MoneyPrinter, ShortGPT) were studied for ideas only. They are stock-footage + TTS slideshow generators – exactly what the brief asks us not to build.

## 4. Selected stack (summary)

| Function | Primary | Alternative / tier | Rejected highlights |
|---|---|---|---|
| Story, script, direction, review | Claude (Anthropic SDK, structured outputs) | Offline template engine (dev/tests) | — |
| Orchestration | Own stage engine + JSON manifests | Claude Code subagents (supervised), Claude Agent SDK (headless) | LangGraph, CrewAI, AutoGen |
| Job queue / schedule | Huey (SQLite) | RQ (when on Redis) | Celery, n8n |
| Images | fal.ai: Seedream / Nano Banana with references | ComfyUI + Qwen-Image (self-host GPU); procedural renderer (local) | A1111 (AGPL), FLUX-dev weights (NC) |
| Character consistency | Reference sheet → multi-reference generation; parametric rigs | IP-Adapter in ComfyUI | InstantID, PhotoMaker, PuLID |
| Animation | Built-in puppet + 2.5D camera animator | Wan 2.2 i2v (fal / ComfyUI), LTX-Video, Kling (premium) | AnimateDiff, AnimatedDrawings (archived), HunyuanVideo (licence) |
| Lip sync | Built-in amplitude/phoneme visemes → Rhubarb | LatentSync for AI video | Wav2Lip (NC), SadTalker |
| Voice | Kokoro-82M (local, Apache) | ElevenLabs (premium), Chatterbox (GPU) | XTTS, F5, fish-speech, ChatTTS, IndexTTS |
| Music | Built-in procedural composer | ACE-Step (GPU), licensed library import | MusicGen (NC) |
| SFX | Built-in synthesiser + CC0 library | Stable Audio Open | AudioLDM2 (NC) |
| Subtitles | Script-timed (exact text) | faster-whisper verification | whisper-timestamped (AGPL) |
| Compositing / encode | Python compositor → FFmpeg | Remotion (later) | MoviePy (perf), MLT |
| QA | FFmpeg filters, PySceneDetect, faster-whisper, Claude vision | — | VMAF, NudeNet (AGPL) |
| YouTube | google-api-python-client | — | youtube-upload |
| Instagram | Instagram API with Instagram Login via httpx | — | instagrapi (ToS) |
| Dashboard | FastAPI + Jinja2 + HTMX | — | Streamlit, Gradio |
| Data | SQLAlchemy (SQLite → PostgreSQL), Pydantic | — | — |

Detailed rationale: [TECHNOLOGY_DECISIONS.md](TECHNOLOGY_DECISIONS.md).

## 5. Scored comparison (all 90 candidates)

| Category | Repository | Stars | Last push | Licence | PQ | AU | IN | MA | CE | LI | **Score /10** | Decision |
|---|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| 2D animation | facebookresearch/AnimatedDrawings | 12,812 | 2025-09-03 | MIT | 6 | 6 | 6 | 2 | 10 | 10 | **6.2** | REJECT (archived) |
| 2D animation | Doubiiu/ToonCrafter | 6,074 | 2025-03-19 | Apache-2.0 | 7 | 5 | 5 | 4 | 7 | 10 | **6.05** | OPTIONAL (cartoon in-betweening) |
| 2D animation | guoyww/AnimateDiff | 12,305 | 2024-07-31 | Apache-2.0 | 5 | 6 | 6 | 2 | 8 | 10 | **5.75** | REJECT |
| 3D animation | blender/blender | 22,647 | 2026-11-28 | GPL-2.0+ (outputs unrestricted) | 10 | 7 | 6 | 10 | 9 | 8 | **8.3** | PHASE 2 (3D style via headless bpy subprocess) |
| All-in-one (reference only) | harry0703/MoneyPrinterTurbo | 146,081 | 2026-11-28 | MIT | 5 | 8 | 5 | 10 | 8 | 10 | **7.15** | REJECT (study only) |
| All-in-one (reference only) | RayVentura/ShortGPT | 8,215 | 2025-02-10 | MIT | 5 | 7 | 5 | 4 | 8 | 10 | **6.05** | REJECT (study only) |
| All-in-one (reference only) | FujiwaraChoki/MoneyPrinter | 14,254 | 2026-03-26 | MIT | 4 | 7 | 4 | 6 | 8 | 10 | **5.9** | REJECT (study only) |
| All-in-one (reference only) | X-PLUG/MM-StoryAgent | n/a | unknown | Apache-2.0 | 6 | 6 | 5 | 4 | 7 | 9 | **5.9** | STUDY |
| Character consistency | cubiq/ComfyUI_IPAdapter_plus | 6,192 | 2025-04-14 | GPL-3.0 | 8 | 8 | 8 | 4 | 9 | 6 | **7.3** | OPTIONAL (inside ComfyUI service) |
| Character consistency | tencent-ailab/IP-Adapter | 6,721 | 2024-06-28 | Apache-2.0 | 7 | 7 | 7 | 3 | 9 | 10 | **6.9** | OPTIONAL (via ComfyUI node) |
| Character consistency | ToTheBeginning/PuLID | 3,559 | 2025-07-31 | Apache-2.0 | 7 | 6 | 6 | 5 | 8 | 10 | **6.7** | REJECT |
| Character consistency | HVision-NKU/StoryDiffusion | 6,504 | 2024-09-26 | Apache-2.0 | 7 | 5 | 5 | 3 | 7 | 10 | **5.9** | REJECT |
| Character consistency | bytedance/UNO | 1,364 | 2025-09-12 | Apache-2.0 code / FLUX-dev base NC | 7 | 6 | 6 | 4 | 7 | 4 | **5.85** | REJECT |
| Character consistency | instantX-research/InstantID | 11,993 | 2024-07-18 | Apache-2.0 (insightface models NC) | 7 | 6 | 6 | 3 | 8 | 4 | **5.8** | REJECT |
| Character consistency | TencentARC/PhotoMaker | 10,080 | 2024-10-31 | Apache-2.0 / mixed | 6 | 6 | 6 | 3 | 8 | 5 | **5.65** | REJECT |
| Cloud inference | fal-ai/fal | 985 | 2026-11-27 | Apache-2.0 | 9 | 9 | 9 | 9 | 6 | 9 | **8.7** | SELECT (cloud image/video gateway) |
| Cloud inference | replicate/replicate-python | 918 | 2025-08-26 | Apache-2.0 | 8 | 9 | 9 | 6 | 6 | 9 | **8.0** | ALTERNATIVE |
| Content safety | notAI-tech/NudeNet | 2,511 | 2026-06-09 | AGPL-3.0 | 7 | 8 | 7 | 7 | 10 | 3 | **7.1** | REJECT (AGPL) |
| Dashboard | fastapi/fastapi | 104,987 | 2026-11-24 | MIT | 10 | 9 | 10 | 10 | 10 | 10 | **9.8** | SELECT (API + dashboard) |
| Dashboard | streamlit/streamlit | 46,531 | 2026-11-28 | Apache-2.0 | 7 | 6 | 6 | 10 | 10 | 10 | **7.65** | REJECT |
| Dashboard | gradio-app/gradio | 44,178 | 2026-11-27 | Apache-2.0 | 7 | 6 | 6 | 10 | 10 | 10 | **7.65** | REJECT |
| Data | pydantic/pydantic | 29,707 | 2026-11-25 | MIT | 10 | 10 | 10 | 10 | 10 | 10 | **10.0** | SELECT (all stage I/O schemas) |
| Data | sqlalchemy/sqlalchemy | 12,315 | 2026-11-24 | MIT | 10 | 9 | 10 | 10 | 10 | 10 | **9.8** | SELECT (SQLite -> PostgreSQL) |
| Image generation | Comfy-Org/ComfyUI | 148,981 | 2026-11-28 | GPL-3.0 | 9 | 9 | 9 | 10 | 9 | 6 | **8.85** | SELECT (as separate HTTP service only) |
| Image generation | huggingface/diffusers | 34,987 | 2026-11-28 | Apache-2.0 | 8 | 8 | 8 | 10 | 8 | 10 | **8.5** | OPTIONAL (in-process self-host path) |
| Image generation | QwenLM/Qwen-Image | 8,505 | 2026-02-10 | Apache-2.0 | 9 | 8 | 8 | 7 | 7 | 10 | **8.2** | SELECT (self-host image model) |
| Image generation | black-forest-labs/flux | 26,086 | 2025-07-31 | Apache-2.0 code / FLUX.1-dev non-commercial | 9 | 8 | 8 | 6 | 6 | 5 | **7.45** | API-only (Kontext pro)  |
| Image generation | VectorSpaceLab/OmniGen2 | 4,120 | 2026-03-20 | Apache-2.0 | 7 | 7 | 7 | 6 | 7 | 10 | **7.15** | WATCH |
| Image generation | Kwai-Kolors/Kolors | 4,592 | 2024-11-13 | Apache-2.0 code / Kolors licence | 6 | 6 | 6 | 3 | 8 | 5 | **5.65** | REJECT |
| Image generation | AUTOMATIC1111/stable-diffusion-webui | 165,400 | 2026-03-02 | AGPL-3.0 | 6 | 5 | 5 | 4 | 8 | 3 | **5.2** | REJECT |
| Instagram publishing | subzeroid/instagrapi | 7,201 | 2026-11-27 | MIT (unofficial) | 5 | 8 | 7 | 9 | 10 | 1 | **6.7** | REJECT (ToS violation) |
| Instagram publishing | facebook/facebook-python-business-sdk | n/a | unknown | Facebook Platform licence | 6 | 6 | 5 | 7 | 10 | 8 | **6.55** | REJECT |
| Job queue | celery/celery | 29,280 | 2026-11-28 | BSD-3-Clause | 9 | 9 | 8 | 10 | 8 | 10 | **8.95** | REJECT (overkill) |
| Job queue | rq/rq | 10,713 | 2026-11-28 | BSD-2-Clause | 8 | 9 | 9 | 9 | 9 | 10 | **8.85** | ALTERNATIVE (when on Redis) |
| Job queue | coleifer/huey | 6,068 | 2026-11-05 | MIT | 8 | 9 | 9 | 8 | 10 | 10 | **8.8** | SELECT (queue + periodic tasks on SQLite) |
| Lip sync | DanielSWolf/rhubarb-lip-sync | 2,820 | 2026-06-16 | MIT (bundled deps vary) | 8 | 9 | 9 | 7 | 10 | 9 | **8.55** | SELECT (2D viseme timing) |
| Lip sync | bytedance/LatentSync | 6,340 | 2025-06-20 | Apache-2.0 | 8 | 7 | 7 | 5 | 7 | 10 | **7.25** | OPTIONAL (lip-sync on generated video) |
| Lip sync | KwaiVGI/LivePortrait | n/a | unknown | MIT code / insightface NC deps | 8 | 6 | 6 | 6 | 8 | 4 | **6.5** | REJECT |
| Lip sync | Rudrabha/Wav2Lip | 13,292 | 2025-06-22 | Non-commercial (research) | 6 | 7 | 7 | 4 | 9 | 1 | **5.9** | REJECT |
| Lip sync | OpenTalker/SadTalker | 14,228 | 2024-06-26 | Apache-2.0 (mixed assets) | 6 | 6 | 6 | 2 | 8 | 6 | **5.6** | REJECT |
| Music | ace-step/ACE-Step | 5,121 | 2026-02-15 | Apache-2.0 | 8 | 7 | 7 | 6 | 8 | 10 | **7.5** | SELECT (GPU music tier) |
| Music | facebookresearch/audiocraft | 23,984 | 2026-03-03 | MIT code / CC-BY-NC weights | 8 | 7 | 7 | 5 | 8 | 2 | **6.55** | REJECT |
| Music/SFX | Stability-AI/stable-audio-tools | 3,923 | 2026-11-01 | MIT code / Stability Community licence | 8 | 7 | 7 | 8 | 8 | 6 | **7.4** | OPTIONAL (SFX tier) |
| Orchestration | langchain-ai/langgraph | 45,528 | 2026-11-26 | MIT | 8 | 8 | 7 | 10 | 9 | 10 | **8.4** | REJECT (unneeded abstraction) |
| Orchestration | crewAIInc/crewAI | 61,339 | 2026-11-28 | MIT | 7 | 7 | 6 | 10 | 9 | 10 | **7.75** | REJECT |
| Orchestration | microsoft/autogen | 61,967 | 2026-11-12 | CC-BY-4.0/MIT | 7 | 7 | 6 | 2 | 9 | 9 | **6.45** | REJECT (archived) |
| SFX | haoheliu/AudioLDM2 | 2,647 | 2024-09-29 | CC-BY-NC-SA (model) | 6 | 6 | 6 | 2 | 8 | 2 | **5.2** | REJECT |
| Scheduling | agronholm/apscheduler | 7,725 | 2026-11-21 | MIT | 8 | 9 | 9 | 8 | 10 | 10 | **8.8** | ALTERNATIVE |
| Story/agents | anthropics/anthropic-sdk-python | 4,120 | 2026-11-24 | Apache-2.0 | 10 | 10 | 10 | 10 | 7 | 10 | **9.7** | SELECT (runtime LLM) |
| Story/agents | anthropics/claude-agent-sdk-python | 8,661 | 2026-11-25 | MIT | 9 | 9 | 8 | 10 | 7 | 10 | **8.85** | OPTIONAL (headless Claude Code driver) |
| Subtitles/ASR | SYSTRAN/faster-whisper | 27,080 | 2026-11-25 | MIT | 9 | 9 | 9 | 9 | 10 | 10 | **9.2** | SELECT (QA transcription + alignment) |
| Subtitles/ASR | m-bain/whisperX | 26,041 | 2026-11-21 | BSD-2-Clause | 9 | 8 | 7 | 9 | 8 | 9 | **8.3** | OPTIONAL (word alignment upgrade) |
| Subtitles/ASR | openai/whisper | 113,631 | 2026-08-31 | MIT | 8 | 8 | 8 | 7 | 8 | 10 | **8.05** | superseded by faster-whisper |
| Subtitles/ASR | jianfch/stable-ts | 2,290 | 2026-05-30 | MIT (archived) | 7 | 8 | 8 | 2 | 9 | 10 | **7.15** | REJECT (archived) |
| Subtitles/ASR | linto-ai/whisper-timestamped | 2,859 | 2026-09-28 | AGPL-3.0 | 7 | 8 | 7 | 7 | 9 | 3 | **7.0** | REJECT |
| TTS | elevenlabs/elevenlabs-python | 3,196 | 2026-11-25 | MIT SDK / paid service | 10 | 9 | 9 | 9 | 5 | 9 | **8.85** | SELECT (premium cloud voices) |
| TTS | hexgrad/kokoro | 10,433 | 2025-08-06 | Apache-2.0 (weights Apache) | 8 | 9 | 9 | 7 | 10 | 10 | **8.65** | SELECT (default local narrator) |
| TTS | resemble-ai/chatterbox | 28,174 | 2026-11-04 | MIT | 9 | 8 | 8 | 9 | 8 | 9 | **8.5** | SELECT (expressive local tier; GPU) |
| TTS | OHF-Voice/piper1-gpl | 6,436 | 2026-11-28 | GPL-3.0 | 6 | 9 | 8 | 9 | 10 | 6 | **7.85** | FALLBACK (subprocess only) |
| TTS | index-tts/index-tts | 25,329 | 2026-09-29 | Custom (commercial needs permission) | 9 | 7 | 7 | 8 | 8 | 4 | **7.45** | REJECT |
| TTS | fishaudio/fish-speech | 33,901 | 2026-11-14 | Apache code / CC-BY-NC-SA weights | 9 | 7 | 7 | 9 | 7 | 3 | **7.4** | REJECT (self-host) |
| TTS | rhasspy/piper | 11,336 | 2025-08-26 | MIT (archived) | 6 | 9 | 9 | 2 | 10 | 10 | **7.4** | REJECT (archived) |
| TTS | SWivid/F5-TTS | 15,676 | 2026-11-26 | MIT code / CC-BY-NC weights | 8 | 7 | 7 | 9 | 8 | 3 | **7.25** | REJECT |
| TTS | idiap/coqui-ai-TTS | n/a | unknown | MPL-2.0 | 7 | 7 | 7 | 7 | 9 | 6 | **7.1** | WATCH |
| TTS | coqui-ai/TTS | 46,293 | 2024-08-16 | MPL-2.0 code / XTTS CPML (NC) | 7 | 7 | 7 | 2 | 9 | 4 | **6.15** | REJECT |
| TTS | 2noise/ChatTTS | 40,049 | 2026-04-10 | AGPL-3.0 code / CC-BY-NC weights | 7 | 6 | 6 | 7 | 8 | 1 | **6.1** | REJECT |
| TTS | suno-ai/bark | 39,427 | 2024-08-19 | MIT | 5 | 5 | 5 | 2 | 7 | 10 | **5.25** | REJECT |
| Video QA | Breakthrough/PySceneDetect | 5,678 | 2026-11-28 | BSD-3-Clause | 8 | 9 | 9 | 9 | 10 | 10 | **8.95** | SELECT (scene-cut & freeze QA) |
| Video QA | Netflix/vmaf | 5,664 | 2026-11-16 | BSD+Patent | 9 | 7 | 6 | 9 | 10 | 9 | **8.1** | REJECT (no reference video) |
| Video editing | remotion-dev/remotion | 76,256 | 2026-11-27 | Remotion licence (free <=3 people) | 9 | 9 | 7 | 10 | 7 | 6 | **8.25** | OPTIONAL (typography-heavy styles) |
| Video editing | Zulko/moviepy | 15,227 | 2026-08-26 | MIT | 6 | 8 | 8 | 7 | 9 | 10 | **7.65** | REJECT (perf) |
| Video editing | redotvideo/revideo | n/a | unknown | MIT | 7 | 8 | 7 | 5 | 9 | 10 | **7.4** | WATCH |
| Video editing | motion-canvas/motion-canvas | 20,448 | 2026-07-02 | MIT | 8 | 6 | 6 | 7 | 9 | 10 | **7.35** | REJECT |
| Video editing | kkroening/ffmpeg-python | 11,023 | 2024-08-04 | Apache-2.0 | 6 | 8 | 8 | 2 | 10 | 10 | **7.0** | REJECT |
| Video generation | Wan-Video/Wan2.2 | 18,985 | 2026-09-21 | Apache-2.0 | 9 | 8 | 8 | 8 | 7 | 10 | **8.35** | SELECT (cloud via fal; self-host via ComfyUI) |
| Video generation | Lightricks/LTX-Video | 11,517 | 2026-11-02 | Apache-2.0 code / LTXV open-weights licence | 7 | 8 | 8 | 9 | 9 | 7 | **7.9** | SELECT (fast/cheap tier) |
| Video generation | Wan-Video/Wan2.1 | 17,510 | 2026-03-05 | Apache-2.0 | 8 | 8 | 8 | 6 | 7 | 10 | **7.8** | superseded by 2.2 |
| Video generation | lllyasviel/FramePack | 17,409 | 2025-10-16 | Apache-2.0 | 7 | 6 | 6 | 5 | 9 | 10 | **6.8** | OPTIONAL (low-VRAM self-host) |
| Video generation | Tencent-Hunyuan/HunyuanVideo | 12,839 | 2026-10-08 | Tencent Hunyuan Community | 9 | 6 | 6 | 8 | 5 | 4 | **6.75** | REJECT |
| Video generation | Tencent-Hunyuan/HunyuanVideo-1.5 | 4,622 | 2026-04-10 | Tencent Hunyuan Community | 8 | 6 | 6 | 7 | 7 | 4 | **6.55** | REJECT |
| Video generation | genmoai/mochi | 3,769 | 2026-10-22 | Apache-2.0 | 7 | 6 | 6 | 6 | 5 | 10 | **6.55** | REJECT |
| Video generation | zai-org/CogVideo | 13,236 | 2025-11-04 | Apache-2.0 code / CogVideoX licence weights | 6 | 7 | 7 | 5 | 7 | 6 | **6.35** | REJECT |
| Video rendering | FFmpeg (system binary 6.1) | n/a | 2026 | LGPL/GPL build | 10 | 10 | 10 | 10 | 10 | 8 | **9.8** | SELECT (core media engine) |
| Video rendering | PyAV-Org/PyAV | 3,351 | 2026-11-27 | BSD-3-Clause | 8 | 8 | 8 | 9 | 10 | 10 | **8.55** | OPTIONAL |
| Video rendering | mltframework/mlt | 1,890 | 2026-11-27 | LGPL-2.1 | 8 | 6 | 5 | 9 | 10 | 8 | **7.35** | REJECT |
| Voice cloning | myshell-ai/OpenVoice | 38,352 | 2025-04-19 | MIT | 7 | 6 | 6 | 4 | 8 | 9 | **6.45** | NOT USED |
| Workflow | PrefectHQ/prefect | 24,255 | 2026-11-28 | Apache-2.0 | 9 | 9 | 8 | 10 | 8 | 10 | **8.95** | REJECT (for now) |
| Workflow | n8n-io/n8n | 212,368 | 2026-11-28 | Sustainable Use (fair-code) | 8 | 8 | 6 | 10 | 8 | 5 | **7.6** | REJECT |
| YouTube publishing | googleapis/google-api-python-client | 8,985 | 2026-11-24 | Apache-2.0 | 10 | 10 | 10 | 10 | 10 | 10 | **10.0** | SELECT |
| YouTube publishing | tokland/youtube-upload | 2,189 | 2024-04-25 | GPL-3.0? | 4 | 6 | 5 | 1 | 10 | 5 | **4.85** | REJECT |

## 6. Operational attributes (hardware, local execution, paid services, risks)

| Repository | Language | GPU / hardware | Local execution | Paid service | Pipeline notes / risks |
|---|---|---|---|---|---|
| facebookresearch/AnimatedDrawings | Python | CPU ok | yes | no | Archived; humanoid-only rigs; inspires our parametric puppet approach |
| Doubiiu/ToonCrafter | Python | 24GB VRAM | yes | no | Good for keyframe interpolation of 2D styles |
| guoyww/AnimateDiff | Python | 12GB+ VRAM | yes | no | Superseded by Wan/LTX |
| blender/blender | C++ | CPU/GPU | yes | no | Full 3D pipeline; run as subprocess so GPL does not attach to our code |
| harry0703/MoneyPrinterTurbo | Python | optional | yes | optional | Stock-footage slideshow generator - the anti-pattern the brief rejects |
| RayVentura/ShortGPT | Python | none | yes | optional | Stale |
| FujiwaraChoki/MoneyPrinter | Python | none | yes | optional | MoviePy + stock clips |
| X-PLUG/MM-StoryAgent | Python | GPU | yes | no | Multi-agent storybook research; validates our agent split |
| cubiq/ComfyUI_IPAdapter_plus | Python | 8GB+ VRAM | yes | no | Maintenance-only mode; GPL contained in ComfyUI process |
| tencent-ailab/IP-Adapter | Jupyter | 8GB+ VRAM | yes | no | Original repo stale but technique lives on in ComfyUI nodes |
| ToTheBeginning/PuLID | Python | 16-24GB VRAM | yes | no | Face-ID oriented (photoreal humans) - wrong fit for cartoons |
| HVision-NKU/StoryDiffusion | Jupyter | 24GB VRAM | yes | no | Research code; stale |
| bytedance/UNO | Python | 24GB VRAM | yes | no | Built on FLUX.1-dev (non-commercial) |
| instantX-research/InstantID | Python | 16GB VRAM | yes | no | Depends on non-commercial insightface models; photoreal faces |
| TencentARC/PhotoMaker | Jupyter | 16GB VRAM | yes | no | Photoreal humans; stale |
| fal-ai/fal | Python | none | no | yes (per output) | One key for Wan/Kling/Seedream/Nano Banana/LTX |
| replicate/replicate-python | Python | none | no | yes | Similar catalogue; slower SDK cadence |
| notAI-tech/NudeNet | Python | CPU | yes | no | Use Claude vision review of keyframes instead |
| fastapi/fastapi | Python | none | yes | no | Server-rendered Jinja2 + HTMX; no JS build |
| streamlit/streamlit | Python | none | yes | no | Rerun model awkward for long jobs/OAuth callbacks |
| gradio-app/gradio | Python | none | yes | no | Demo-oriented |
| pydantic/pydantic | Python | none | yes | no |  |
| sqlalchemy/sqlalchemy | Python | none | yes | no |  |
| Comfy-Org/ComfyUI | Python | 4-24GB VRAM | yes | no | Workflow-graph API; GPL OK because we call it over HTTP and never import/link it |
| huggingface/diffusers | Python | 6-24GB VRAM | yes | no | Library alternative to ComfyUI; more code per model |
| QwenLM/Qwen-Image | Python | 24GB+ VRAM | yes | no | Strong text rendering + editing; Apache weights |
| black-forest-labs/flux | Python | 16-24GB VRAM | yes | API paid | Open dev/Kontext-dev weights are non-commercial -> use BFL/fal API (commercial rights) or schnell |
| VectorSpaceLab/OmniGen2 | Python | 17GB+ VRAM | yes | no | Multi-reference generation; younger ecosystem |
| Kwai-Kolors/Kolors | Python | 12GB VRAM | yes | no | Stale |
| AUTOMATIC1111/stable-diffusion-webui | Python | 4-12GB VRAM | yes | no | AGPL + slowing maintenance; ComfyUI is the better API surface |
| subzeroid/instagrapi | Python | none | yes | no | Private-API/password automation - explicitly forbidden by brief |
| facebook/facebook-python-business-sdk | Python | none | yes | no | Marketing-API focused; IG publishing is 4 REST calls - use httpx directly |
| celery/celery | Python | none | yes | no | Broker + heavy ops for a single-node studio |
| rq/rq | Python | none | yes | no | Requires Redis |
| coleifer/huey | Python | none | yes | no | No Redis needed; swap to Redis backend later |
| DanielSWolf/rhubarb-lip-sync | C++ | CPU | yes | no | Purpose-built for cartoon mouth shapes; CLI binary |
| bytedance/LatentSync | Python | 18GB+ VRAM | yes | no | For AI-video close-ups only |
| KwaiVGI/LivePortrait | Python | 8GB VRAM | yes | no | Portrait reenactment; NC dependency (metadata API scoped off - from prior knowledge) |
| Rudrabha/Wav2Lip | Python | 4GB VRAM | yes | no | Licence forbids commercial use |
| OpenTalker/SadTalker | Python | 8GB VRAM | yes | no | Photoreal talking heads; stale |
| ace-step/ACE-Step | Python | 8-24GB VRAM | yes | no | Apache weights - safe for commercial background music |
| facebookresearch/audiocraft | Jupyter | 16GB VRAM | yes | no | MusicGen/AudioGen weights non-commercial |
| Stability-AI/stable-audio-tools | Python | 8-16GB VRAM | yes | no | Community licence free under revenue cap - verify |
| langchain-ai/langgraph | Python | none | yes | no | Our pipeline is a fixed DAG with typed stages |
| crewAIInc/crewAI | Python | none | yes | no | Role-play abstraction duplicates Claude Code subagents |
| microsoft/autogen | Python | none | yes | no | Archived |
| haoheliu/AudioLDM2 | Python | 8GB VRAM | yes | no | Non-commercial; stale |
| agronholm/apscheduler | Python | none | yes | no | Huey periodic tasks cover our needs |
| anthropics/anthropic-sdk-python | Python | none | no | yes (tokens) | Structured outputs + prompt caching |
| anthropics/claude-agent-sdk-python | Python | none | no | yes (tokens) | Can drive .claude/agents headlessly |
| SYSTRAN/faster-whisper | Python | CPU int8 ok | yes | no | 4x faster than whisper; CPU viable for QA |
| m-bain/whisperX | Python | GPU preferred | yes | no | Heavier deps (pyannote) - only if needed |
| openai/whisper | Python | CPU/GPU | yes | no | Same models slower runtime |
| jianfch/stable-ts | Python | CPU/GPU | yes | no |  |
| linto-ai/whisper-timestamped | Python | CPU/GPU | yes | no | AGPL |
| elevenlabs/elevenlabs-python | Python | none | no | yes ($6-99/mo) | Commercial licence on paid plans; pre-made/licensed voices only |
| hexgrad/kokoro | Python/JS | CPU real-time | yes | no | 82M params; runs on CPU via kokoro-onnx (MIT) |
| resemble-ai/chatterbox | Python | GPU recommended | yes | no | Emotion control; outputs carry Perth watermark |
| OHF-Voice/piper1-gpl | C++ | CPU | yes | no | Robotic for kids' stories; GPL as subprocess OK |
| index-tts/index-tts | Python | 8GB VRAM | yes | no | Licence requires separate commercial permission |
| fishaudio/fish-speech | Python | 8GB VRAM | yes | API paid | Weights NC; their paid API is an option but redundant with ElevenLabs |
| rhasspy/piper | C++ | CPU | yes | no | Moved to OHF-Voice/piper1-gpl (GPL-3) |
| SWivid/F5-TTS | Python | 8GB VRAM | yes | no | Pretrained weights non-commercial (Emilia data) |
| idiap/coqui-ai-TTS | Python | CPU/GPU | yes | no | Community fork of Coqui (metadata scoped off) |
| coqui-ai/TTS | Python | CPU/GPU | yes | no | Company shut down; XTTS weights non-commercial |
| 2noise/ChatTTS | Python | 4GB VRAM | yes | no | AGPL + NC weights |
| suno-ai/bark | Jupyter | 8GB VRAM | yes | no | Unstable/hallucinating output; abandoned |
| Breakthrough/PySceneDetect | Python | CPU | yes | no | Validates expected scene count and transitions |
| Netflix/vmaf | C | CPU | yes | no | Full-reference metric; we have no reference |
| remotion-dev/remotion | TypeScript | CPU (Chromium) | yes | company licence if 4+ staff | Excellent but adds Node+Chromium; licence changes with team size |
| Zulko/moviepy | Python | CPU | yes | no | Convenient but slow per-frame; we pipe frames to FFmpeg directly |
| redotvideo/revideo | TypeScript | CPU | yes | no | Headless Motion Canvas fork (metadata scoped off) |
| motion-canvas/motion-canvas | TypeScript | CPU | yes | no | Editor-centric; headless rendering less mature |
| kkroening/ffmpeg-python | Python | CPU | yes | no | Unmaintained; plain subprocess calls are clearer |
| Wan-Video/Wan2.2 | Python | 24-80GB VRAM (5B TI2V fits 24GB) | yes | no (fal/replicate hosted ~$0.04-0.08/s) | Best open image-to-video quality/licence ratio; MoE 14B + 5B TI2V |
| Lightricks/LTX-Video | Python | 12-24GB VRAM | yes | no | Very fast; weights licence has revenue threshold - verify |
| Wan-Video/Wan2.1 | Python | 8-80GB VRAM | yes | no | Keep only as fallback model id |
| lllyasviel/FramePack | Python | 6GB+ VRAM | yes | no | Long clips on small GPUs; Hunyuan-based weights |
| Tencent-Hunyuan/HunyuanVideo | Python | 45-80GB VRAM | yes | no | Licence excludes EU/UK/KR + MAU cap; heavy |
| Tencent-Hunyuan/HunyuanVideo-1.5 | Python | 14-24GB VRAM | yes | no | Same territorial licence issue |
| genmoai/mochi | Python | 24-60GB VRAM | yes | no | Photoreal bias; weak for cartoons |
| zai-org/CogVideo | Python | 12-24GB VRAM | yes | no | Outclassed by Wan 2.2; stale |
| FFmpeg (system binary 6.1) | C | CPU | yes | no | Invoked as subprocess - no linking |
| PyAV-Org/PyAV | Python | CPU | yes | no | In-process decode for QA frame sampling |
| mltframework/mlt | C | CPU | yes | no | Powerful but XML-heavy; FFmpeg filtergraphs suffice |
| myshell-ai/OpenVoice | Python | 8GB VRAM | yes | no | Cloning only with documented consent; not needed for original characters |
| PrefectHQ/prefect | Python | none | yes | optional cloud | Great but adds server; our manifest gives resume semantics |
| n8n-io/n8n | TypeScript | none | yes | optional | Low-code; licence limits; poor fit for media DAG |
| googleapis/google-api-python-client | Python | none | yes | no (free quota) | Official client; resumable uploads |
| tokland/youtube-upload | Python | none | yes | no | Unmaintained |

## 7. Security & dependency risk notes

- **Model downloads** are pinned by repo + revision/hash where possible and stored under `data/models/`; never executed as pickles from untrusted sources (prefer `safetensors` / ONNX).
- **GPL/AGPL tools** (ComfyUI, piper1-gpl, Blender) are only ever run as **separate processes/services** reached over HTTP or CLI – never imported – so their copyleft does not attach to studio code. AGPL tools that would need importing (NudeNet, whisper-timestamped, A1111) are rejected.
- **ComfyUI custom nodes** are a known supply-chain risk (arbitrary Python on install). The self-host profile pins an allow-list of nodes by commit and runs ComfyUI in its own container with no access to studio secrets.
- **Unofficial platform libraries** (instagrapi) are rejected for ToS and account-security reasons (they require storing the account password).
- **Cloud APIs** receive only prompts and generated assets – never children's personal data (there is none in the pipeline by design).
