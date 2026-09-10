# ReadWithAI – Real-Time AI Reading Tutor

ReadWithAI is an AI-powered reading tutor that helps children learn to read using **Science of Reading** principles. It listens to children reading aloud, tracks their position in the story, detects errors and hesitations, and provides pedagogical interventions (visual cues, phonics hints, blending assists) via a multimodal interface.

## Features

- 📚 **Story streaming UI** with current word highlighting and celebratory visuals
- 🎤 **Real-time audio capture** streaming 16kHz PCM frames over WebSockets
- 🧠 **Local ASR** using Wav2Vec2 for low-latency speech recognition (no cloud ASR required)
- 🎯 **Phoneme-level assessment** via Azure Speech Services (optional) for targeted feedback
- 🗣️ **Dual Tutor Brain Architecture**:
  - **Regular Brain**: typed Gemini/OpenAI model providers + canonical tool validation + TTS
  - **Realtime Brain**: OpenAI Realtime GA over server WebSocket or browser WebRTC (experimental)
- 🧪 **Reproducible model evaluation** with frozen synthetic manifests, blinded rubrics,
  confidence intervals, cost accounting, immutable routing, and fail-closed rollout gates
- 📈 **Progress persistence** scaffolding with Supabase
- 🚀 **Deployment ready** with Docker-friendly backend and modern frontend tooling

## Project Layout

```
readwithai/
├── client/           # Vite + React frontend
├── server/           # FastAPI backend with local ASR
├── architecture.md   # Detailed system architecture
├── AGENTS.md         # AI agent development guidelines
└── CLAUDE.md         # Claude Code instructions
```

### Backend (`server/app/`)

| File | Description |
|------|-------------|
| `main.py` | FastAPI app, HTTP routes, auth/story/known-word endpoints, `/ws/session` entrypoint |
| `reading_session.py` | **CRITICAL** - WebSocket reading loop, `TutorBrainMode`, ASR/tutor/realtime coordination |
| `scoring.py` | **CRITICAL** - Wav2Vec2 ASR, audio buffering, fuzzy matching |
| `tutor.py` | Regular brain - LLM pedagogical agent with tool-calling |
| `tutor_decision.py` | Strict provider-neutral decision schema + canonical semantic validation |
| `tutor_providers.py` | Gemini Interactions, OpenAI Responses, and typed rollback adapters |
| `model_routing.py` | Immutable HMAC experiment assignment and kill switches |
| `model_telemetry.py` | Content-free provider-neutral experiment traces |
| `tutor_controller.py` | Deterministic intervention ladder + coaching episodes |
| `asr_replay.py` | Optional JSONL ASR replay diagnostics |
| `realtime/` | Server-side OpenAI realtime provider |
| `realtime_routes.py` | REST endpoints for client-side realtime sessions |
| `azure_pronunciation.py` | Azure Speech Services for phoneme assessment |
| `phoneme_tracker.py` | Session-level phoneme history tracking |
| `ocr.py` | Gemini Vision OCR for mastered-word sheet uploads |
| `word_bank.py` | Story and known-word normalization helpers |
| `audio.py` | Server-side TTS for tutor voice clips |
| `transcription.py` | Session state and attempt tracking |
| `stories.py` | Story catalog |
| `progress.py` | Supabase persistence |

Phase 2/4 benchmark code, frozen manifests, pricing, rubrics, and interim decisions live in
[`server/evals/`](server/evals/README.md).

### Frontend (`client/src/`)

| File | Description |
|------|-------------|
| `hooks/useRealtimeTutor.ts` | WebSocket state management |
| `hooks/useClientRealtimeTutor.ts` | Client-side OpenAI Agents SDK (WebRTC) |
| `hooks/useAudioStream.ts` | Microphone capture, downsampling, noise gating |
| `hooks/useTutorAudio.ts` | Audio playback queue with karaoke highlighting |
| `hooks/useRealtimeAudio.ts` | PCM16 playback for Realtime API |
| `components/ReadingSession.tsx` | Main reading experience UI |

## Getting Started

### Prerequisites

- Node.js 20+
- Python 3.10+
- An OpenAI API key (for TTS and Realtime API)
- Optional: Gemini API key (for tutor LLM)
- Optional: Azure Speech Services key (for phoneme assessment)
- Optional: Supabase credentials (for persistence)

### Backend Setup

```bash
cd server
uv sync                    # Install dependencies
cp .env.example .env       # Configure API keys
uv run uvicorn app.main:app --reload --port 8000
```

The WebSocket endpoint is available at `ws://localhost:8000/ws/session`.

While reading, press **Space** or **Right Arrow** to move past the highlighted word. The microphone stays on, and listening resets for the next word. Manual progress stops coaching for the previous word and does not count as a speech-recognition success. Shortcuts are inactive while typing or using other controls, when recording is stopped, and after story completion.

API endpoints:
- `GET /health` - Health check
- `GET /stories` - Story catalog
- `GET /config` - Feature flags
- `POST /auth/register`, `POST /auth/login`, `GET /auth/me` - Local auth
- `GET/POST /users/me/stories` - User story list and generation
- `GET/POST/DELETE /users/me/known-words` - Known-word management
- `POST /users/me/known-words/scan` - OCR scan of word-sheet images; returns candidates only

### Frontend Setup

```bash
cd client
npm install
cp .env.example .env
npm run dev
```

Open `http://localhost:5173` in a browser with microphone access enabled.

## Environment Variables

### Required
- `OPENAI_API_KEY` - For TTS, Realtime API, and fallback

### Optional
- `GEMINI_API_KEY` - Gemini tutor LLM and mastered-word OCR (recommended)
- `REGULAR_TUTOR_PROVIDER` - `gemini` or the typed `openai` rollback path
- `GEMINI_TUTOR_MODEL` - Regular tutor model (default: `gemini-3.7-flash`)
- `GEMINI_TUTOR_THINKING_LEVEL` - Regular Gemini thinking level (default: `medium`)
- `OPENAI_TUTOR_MODEL` / `OPENAI_TUTOR_REASONING_EFFORT` - OpenAI rollback settings
- `REGULAR_TUTOR_POLICY_VERSION` - `baseline` (default) or the local/evaluation-only `candidate_v1`
- `REGULAR_TUTOR_TIMEOUT_SECONDS` - shared Regular provider deadline (default: `8`)
- `REGULAR_TUTOR_CIRCUIT_FAILURE_THRESHOLD` / `REGULAR_TUTOR_CIRCUIT_RECOVERY_SECONDS` - clustered transient-failure containment
- `GEMINI_STORY_MODEL` / `OPENAI_STORY_MODEL` - independent story-generation settings
- `AZURE_SPEECH_KEY` - Azure phoneme assessment
- `AZURE_SPEECH_REGION` - Azure region (default: `eastus`)
- `AZURE_PRONUNCIATION_ENABLED` - Enable Azure (default: `false`)
- `ENABLE_ASR_REPLAY_RECORDING` - Enable JSONL ASR replay diagnostics
- `ENABLE_REALTIME_TUTORING` - Enable Realtime brain (default: `false`)
- `REALTIME_CLIENT_SIDE` - Use client-side WebRTC (default: `false`; server-side realtime is current default)
- `REALTIME_MODEL` - GA Realtime model (default: `gpt-realtime-2.1`)
- `REALTIME_VOICE`, `REALTIME_AUDIO_FORMAT`, `REALTIME_AUDIO_RATE_HZ`, `TRANSCRIPTION_MODEL` - startup-validated GA audio contract
- `REALTIME_ROLLOUT_*` / `REGULAR_TUTOR_ROLLOUT_*` - stable HMAC feature/provider rollout IDs, stages, weights, and salts
- `REALTIME_EXPERIMENT_*` - server-owned Phase 2 dark/internal/5%/20%/50%/selected-default routing
- `REGULAR_TUTOR_EXPERIMENT_*` - server-owned Phase 4 dark/internal/5%/20%/50% routing
- `REGULAR_TUTOR_LUNA_REASONING_EFFORT` / `REGULAR_TUTOR_FLASH_LITE_THINKING_LEVEL` -
  product defaults are `low`/`minimal`; the preregistered rescue round uses `medium`/`low`
- `MODEL_EVAL_TELEMETRY_ENABLED` / `MODEL_EVAL_SAMPLE_RATE` - sampled content-free traces
- `SAFETY_IDENTIFIER_HMAC_SECRET` - opaque provider safety and trace identifier secret
- `OPENAI_ZDR_APPROVED`, `GEMINI_ZDR_APPROVED`, `CHILD_MODEL_EXPERIMENTS_APPROVED` - explicit live experiment gates
- `SUPABASE_URL`, `SUPABASE_ANON_KEY` - Persistence

## Architecture

See `architecture.md` for detailed system diagrams and component breakdown.

### Dual Tutor Brain

The system has two tutor brains that share the same toolset:

1. **Regular Brain** (`TutorBrainMode.REGULAR`)
   - Gemini 3.7 Flash Interactions structured output by default when configured
   - Shared strict `TutorDecision` schema and semantic tool authorization
   - Optional Luna/Flash-Lite arms through immutable, stage-validated server routing (disabled with zero weights by default)
   - Deterministic intervention ladder
   - OpenAI TTS for voice
   - Async background tasks

2. **Realtime Brain** (`TutorBrainMode.REALTIME`)
   - Two OpenAI provider modes:
     - **Server-side OpenAI**: WebSocket to OpenAI Realtime API
     - **Client-side OpenAI**: WebRTC via Agents SDK (lowest latency)
   - Native voice with server VAD
   - Released nested GA session contract and current output-audio events
   - Bidirectional audio streaming
   - Conversational tutoring

Only one brain is active at a time. When a child struggles, timing and tutor-busy guards decide whether to use the Regular brain or switch to the Realtime brain for more natural interaction.

### Intervention Tools

| Tool | Description |
|------|-------------|
| `cue_visual_attention` | Pulse/highlight the word |
| `prompt_phonetic_sound` | Focus on specific grapheme/sound |
| `model_blending_assist` | Break word into segments with audio |
| `supply_word_model` | Read the word, ask for repetition |
| `normalize_struggle` | Empathetic response for tricky words |
| `celebrate_improvement` | Praise for progress |

## Development

See `CLAUDE.md` for development guidelines and `AGENTS.md` for AI agent instructions.

### Key Constraints

- **ALWAYS** use `uv` for Python dependency management
- **NEVER** commit secrets or API keys
- **NEVER** block the event loop in `scoring.py`
- **ASK FIRST** before changes to `scoring.py` or ASR model

### Testing

```bash
# Backend
cd server
uv run pytest
uv run ruff check .

# Safe model-evaluation contract checks (no provider calls)
uv run python -m evals.run_realtime_eval
uv run python -m evals.run_regular_tutor_eval
uv run python -m evals.run_regular_tutor_eval \
  --manifest evals/manifests/regular_tutor_improvement_v1.json
uv run python -m evals.run_regular_policy_soak --iterations 5

# Frontend type checking
cd client
npm run test:unit
npx tsc --noEmit
npm run build
```

## License

This project is provided as an educational platform. Customize and extend it to craft your own reading tutor!
