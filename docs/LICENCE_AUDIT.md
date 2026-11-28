# Licence Audit

_Audited 2026-11-28. This is an engineering assessment, not legal advice. Re-verify any licence before a commercial launch and whenever a dependency or model version changes._

## 1. Principles

1. **Code licence ≠ weights licence ≠ output rights.** Each is checked separately.
2. **Copyleft tools run as separate processes** (CLI subprocess or HTTP service). Studio code never imports GPL/AGPL modules.
3. **Non-commercial (NC) weights are never used** in any tier that can publish, because a monetised channel is commercial use.
4. **Every generated or sourced asset gets a provenance record** (generator, model + version, licence, prompt hash, timestamp, cost). Publishing is blocked if any asset lacks one or has `publishable: false`.

## 2. Components in use

| Component | Role | Code licence | Weights / service terms | Commercial use | How used | Obligations |
|---|---|---|---|---|---|---|
| FFmpeg 6.1 (Ubuntu build) | Encode, filters, QA | LGPL-2.1+ / GPL-2+ (build enables GPL parts e.g. x264) | — | Yes | Subprocess only | Keep it as an external binary; if redistributed in a Docker image, ship licence + source offer |
| Kokoro-82M | Local TTS | Apache-2.0 | Apache-2.0 | Yes | In-process via `kokoro-onnx` (MIT) | Attribution notice; training data includes CC-BY corpora — keep model-card attribution in NOTICE |
| espeakng-loader / espeak-ng | Phonemiser for Kokoro | GPL-3.0 (espeak-ng) | — | Yes | Loaded as a shared library by `phonemizer` / `kokoro-onnx` | **Review**: dynamic loading of a GPL library. Acceptable for internal SaaS use (no distribution); if the studio is ever *distributed*, swap to a non-GPL G2P or isolate Kokoro into a subprocess service. Tracked as RISK-01 |
| anthropic SDK | LLM client | Apache-2.0 | Anthropic Commercial Terms | Yes (outputs owned by customer per commercial terms) | In-process | API key required |
| google-api-python-client, google-auth-oauthlib | YouTube | Apache-2.0 | YouTube API Services ToS | Yes | In-process | Comply with YouTube API ToS + developer policies; audit for quota increase |
| httpx | HTTP / Instagram | BSD-3 | Meta Platform Terms | Yes | In-process | App Review for `instagram_business_content_publish` |
| Pillow, NumPy | Rendering | MIT-CMU (HPND) / BSD-3 | — | Yes | In-process | Notices |
| SQLAlchemy, Pydantic, FastAPI, Jinja2, Typer, Huey, tenacity, cryptography | Core | MIT / BSD / Apache | — | Yes | In-process | Notices |
| Fonts: Fredoka, Andika, Baloo 2, Patrick Hand, Mali, Comic Neue, Kalam, Nunito, Cinzel Decorative | Subtitles / titles | SIL OFL 1.1 | — | Yes (embedding in video is allowed) | Rendered into frames | Keep OFL text in `assets/fonts/`; don't sell the fonts standalone |
| faster-whisper (optional) | QA ASR | MIT | Whisper weights MIT | Yes | In-process, optional extra | Notices |
| PySceneDetect (optional) | QA | BSD-3 | — | Yes | In-process, optional | Notices |

## 3. Cloud services (per-output terms)

| Service | Used for | Output rights (as published by vendor; verify on signup) | Notes |
|---|---|---|---|
| Anthropic API | Stories, scripts, direction, review | Customer owns outputs under commercial terms | — |
| fal.ai | Image & video model gateway | Depends on underlying model: Wan 2.2 (Apache), Seedream / Kling / Seedance (vendor commercial terms via fal), FLUX Kontext **pro** (commercial via API). **FLUX.1 dev/Kontext dev weights are non-commercial — never selected** | Model allow-list enforced in config |
| ElevenLabs | Premium voices | Commercial licence on paid plans (Starter and above); not on Free | Use library/pre-made voices only; no cloning without written consent |
| Black Forest Labs API | Optional image editing | Commercial usage rights for API outputs | — |

## 4. Optional / future self-hosted components

| Component | Licence | Status | Condition |
|---|---|---|---|
| ComfyUI | GPL-3.0 | Allowed as separate service | HTTP API only; own container; pinned custom nodes |
| Wan 2.2 weights | Apache-2.0 | Allowed | — |
| Qwen-Image weights | Apache-2.0 | Allowed | — |
| LTX-Video weights | LTXV Open Weights licence | Allowed with check | Verify revenue threshold at launch |
| ACE-Step | Apache-2.0 | Allowed | — |
| Chatterbox | MIT | Allowed | Outputs contain an inaudible watermark (fine, arguably desirable) |
| Stable Audio Open | Stability AI Community licence | Allowed with check | Free below revenue threshold; verify |
| Rhubarb Lip Sync | MIT (bundled third-party libs have own permissive licences) | Allowed | Subprocess |
| Blender | GPL-2.0+ | Allowed as subprocess | Rendered outputs are not covered by GPL |
| Remotion | Remotion licence | Allowed while team ≤ 3 people | Company licence required at 4+ people |
| LatentSync | Apache-2.0 | Allowed | — |

## 5. Rejected for licence reasons

| Component | Problem |
|---|---|
| FLUX.1-dev / FLUX.1 Kontext-dev weights (and UNO, built on them) | Non-commercial licence |
| MusicGen / AudioGen (audiocraft) weights | CC-BY-NC 4.0 |
| F5-TTS pretrained weights | CC-BY-NC (training data) |
| Coqui XTTS-v2 | Coqui Public Model Licence (non-commercial) |
| fish-speech weights | CC-BY-NC-SA |
| ChatTTS | AGPL code + CC-BY-NC weights |
| IndexTTS | Custom licence requiring separate commercial authorisation |
| Wav2Lip | Research / non-commercial only |
| AudioLDM2 | CC-BY-NC-SA |
| InstantID / LivePortrait | Depend on non-commercial insightface models |
| HunyuanVideo / HunyuanVideo-1.5 | Territorial exclusions (EU, UK, South Korea) and usage caps |
| NudeNet, whisper-timestamped, A1111 WebUI | AGPL-3.0 and would require in-process use |
| instagrapi | Not a licence issue — violates Instagram Terms of Use (private API, password login) |

## 6. Third-party story and character IP

- The Research Agent may study *themes* and *public-domain* folklore (Panchatantra, Jataka tales, Aesop, Hitopadesha, Grimm, Andersen); stories are always retold originally — new characters, new settings, new dialogue.
- A **protected-IP blocklist** (`studio/safety/ip_blocklist.txt`) rejects known franchise character names (e.g. Disney, Pixar, DreamWorks, Nickelodeon, Peppa Pig, Bluey, Cocomelon, Pokémon properties) in topics, prompts, titles and tags.
- Image prompts never reference living artists or studios' styles by name.

## 7. Open risks

| ID | Risk | Mitigation |
|---|---|---|
| RISK-01 | espeak-ng (GPL-3) loaded in-process by Kokoro's phonemiser | Fine for non-distributed SaaS; isolate into a subprocess TTS service before any distribution |
| RISK-02 | Cloud vendor terms change | Provenance records store vendor + terms version; quarterly review |
| RISK-03 | Kokoro training-data attribution (CC-BY corpora) | NOTICE file carries model-card attribution |
| RISK-04 | LTX-Video / Stable Audio revenue thresholds | Both disabled by default; enable only after licence check |
