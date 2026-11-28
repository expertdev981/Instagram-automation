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
