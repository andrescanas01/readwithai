# ReadWithAI – Real-Time AI Reading Tutor

ReadWithAI is an AI-powered reading tutor that helps children learn to read using **Science of Reading** principles. It listens to children reading aloud, tracks their position in the story, detects errors and hesitations, and provides pedagogical interventions (visual cues, phonics hints, blending assists) via a multimodal interface.

## Features

- 📚 **Story streaming UI** with current word highlighting and celebratory visuals
- 🎤 **Real-time audio capture** streaming 16kHz PCM frames over WebSockets
- 🧠 **Local ASR** using Wav2Vec2 for low-latency speech recognition (no cloud ASR required)
- 🎯 **Phoneme-level assessment** via Azure Speech Services (optional) for targeted feedback
- 🗣️ **Dual Tutor Brain Architecture**:
  - **Regular Brain**: Gemini LLM + deterministic ladder + TTS
  - **Realtime Brain**: OpenAI Realtime API for conversational tutoring (experimental)
- 📈 **Progress persistence** scaffolding with Supabase
- 🚀 **Deployment ready** with Docker-friendly backend and modern frontend tooling

## Project Layout

```
readwithai/
├── client/           # Vite + React frontend
├── server/           # FastAPI backend with local ASR
├── architecture.md   # Detailed system architecture
├── agents.md         # AI agent development guidelines
└── CLAUDE.md         # Claude Code instructions
```

### Backend (`server/app/`)

| File | Description |
|------|-------------|
| `main.py` | FastAPI app, WebSocket handler, `TutorBrainMode` state machine |
| `scoring.py` | **CRITICAL** - Wav2Vec2 ASR, audio buffering, fuzzy matching |
| `tutor.py` | Regular brain - LLM pedagogical agent with tool-calling |
| `tutor_controller.py` | Deterministic intervention ladder + coaching episodes |
| `realtime/` | Realtime brain - provider abstraction (OpenAI, Gemini, client-side) |
| `realtime_routes.py` | REST endpoints for client-side realtime sessions |
| `azure_pronunciation.py` | Azure Speech Services for phoneme assessment |
| `phoneme_tracker.py` | Session-level phoneme history tracking |
| `audio.py` | Server-side TTS for tutor voice clips |
| `transcription.py` | Session state and attempt tracking |
| `stories.py` | Story catalog |
| `progress.py` | Supabase persistence |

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

API endpoints:
- `GET /health` - Health check
- `GET /stories` - Story catalog
- `GET /config` - Feature flags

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
- `GEMINI_API_KEY` - Gemini tutor LLM (recommended)
- `AZURE_SPEECH_KEY` - Azure phoneme assessment
- `AZURE_SPEECH_REGION` - Azure region (default: `eastus`)
- `AZURE_PRONUNCIATION_ENABLED` - Enable Azure (default: `false`)
- `ENABLE_REALTIME_TUTORING` - Enable Realtime brain (default: `false`)
- `REALTIME_CLIENT_SIDE` - Use client-side WebRTC (default: `true`)
- `SUPABASE_URL`, `SUPABASE_ANON_KEY` - Persistence

## Architecture

See `architecture.md` for detailed system diagrams and component breakdown.

### Dual Tutor Brain

The system has two tutor brains that share the same toolset:

1. **Regular Brain** (`TutorBrainMode.REGULAR`)
   - Gemini LLM for decision making
   - Deterministic intervention ladder
   - OpenAI TTS for voice
   - Async background tasks

2. **Realtime Brain** (`TutorBrainMode.REALTIME`)
   - Three provider options:
     - **Server-side OpenAI**: WebSocket to OpenAI Realtime API
     - **Server-side Gemini**: Google ADK bidi-streaming
     - **Client-side OpenAI**: WebRTC via Agents SDK (lowest latency)
   - Native voice with server VAD
   - Bidirectional audio streaming
   - Conversational tutoring

Only one brain is active at a time. When a child struggles (2+ failed attempts), the system can switch to the Realtime brain for more natural interaction.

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

See `CLAUDE.md` for development guidelines and `agents.md` for AI agent instructions.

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

# Frontend type checking
cd client
npx tsc --noEmit
```

## License

This project is provided as an educational platform. Customize and extend it to craft your own reading tutor!
