# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

ReadWithAI is a real-time AI-powered reading tutor that helps children learn to read using the Science of Reading principles. It listens to children reading aloud, provides real-time feedback using local ASR (Wav2Vec2), and offers pedagogical interventions via LLM.

### Dual Tutor Brain Architecture

The system has **two tutor brains** that share the same toolset (visual cues, phonics prompts, blending assists, etc.):

1. **Regular Brain** (`TutorBrainMode.REGULAR`): Gemini LLM + ladder logic + OpenAI TTS for voice
2. **Realtime Brain** (`TutorBrainMode.REALTIME`): Conversational voice tutoring (experimental)

Only ONE brain is active at a time. When a child struggles, the system can switch to the Realtime brain for more conversational, low-latency tutoring after timing and tutor-busy guards pass. Mode switching is controlled by the `TutorBrainMode` enum in `reading_session.py`.

### Realtime Brain Provider Options

The Realtime brain supports **two OpenAI modes** controlled by environment variables:

| Mode | Config | Description |
|------|--------|-------------|
| Server-side OpenAI | `REALTIME_CLIENT_SIDE=false` | Server manages WebSocket to OpenAI Realtime API |
| Client-side OpenAI | `REALTIME_CLIENT_SIDE=true` | Frontend uses OpenAI Agents SDK with WebRTC (lowest latency) |

## First Time Setup

```bash
# 1. Set up backend
cd server
uv sync
cp .env.example .env  # Add your API keys to .env

# 2. Set up frontend
cd client
npm install

# 3. Run backend (in one terminal)
cd server
uv run uvicorn app.main:app --reload --port 8000

# 4. Run frontend (in another terminal)
cd client
npm run dev
```

## Common Development Commands

### Backend (server/)
```bash
# Install dependencies
cd server
uv sync

# Run development server
uv run uvicorn app.main:app --reload --port 8000

# Run tests
uv run pytest

# Run linter
uv run ruff check .
uv run ruff format .

# Run specific test file
uv run pytest tests/test_audio_tutor_reliability.py
```

### Frontend (client/)
```bash
# Install dependencies
cd client
npm install

# Run development server
npm run dev

# Build for production
npm run build

# Type checking
npx tsc --noEmit

# Preview production build
npm run preview
```

## High-Level Architecture

The system uses a **Client-Server WebSocket architecture** with real-time bidirectional communication:

- **Client**: React app that captures audio, renders story text, and provides visual/audio feedback
- **Server**: FastAPI backend with Wav2Vec2 ASR, fuzzy text matching, and LLM-powered tutoring
- **Communication**: WebSocket for streaming audio and real-time interventions

For a comprehensive system diagram and detailed component breakdown, refer to `architecture.md`.

## Important Documentation

- **`architecture.md`**: Contains detailed system architecture, component interactions, data flow diagrams, and technical implementation details
- **`AGENTS.md`**: Contains important operational notes, executable commands, and guidelines for AI agents working with this codebase

## Critical Files

### Backend (server/app/)
- `main.py`: FastAPI app factory, HTTP routes, auth/story/known-word endpoints, and `/ws/session` entrypoint
- `reading_session.py`: **CRITICAL** - Per-session WebSocket loop, `TutorBrainMode` state machine, hesitation/struggle detection, tutor turn-taking, ASR/realtime coordination
- `scoring.py`: **CRITICAL** - Real-time audio buffering & ASR scoring logic. Optimization here is paramount.
- `tutor_controller.py`: Deterministic intervention ladder & active coaching episode tracking
- `tutor.py`: LLM-based pedagogical agent with tool-calling interface
- `asr_replay.py`: Optional JSONL diagnostics for PCM chunks, ASR output, and scoring decisions
- `realtime/`: Realtime tutoring provider abstraction
  - `base.py`: Abstract base class and `TutoringContext`
  - `openai_provider.py`: Server-side OpenAI Realtime API provider
  - `factory.py`: Provider factory
- `realtime_routes.py`: REST endpoints for client-side realtime (ephemeral secrets)
- `azure_pronunciation.py`: Azure Speech Services for phoneme-level pronunciation assessment
- `phoneme_tracker.py`: Session-level phoneme history tracking
- `ocr.py`: Gemini Vision OCR for mastered-word sheet uploads
- `word_bank.py`: Shared story/known-word normalization helpers

### Frontend
- `client/src/components/ReadingSession.tsx`: Main reading UI and audio/tutor playback coordination
- `client/src/pages/MasteredWordsPage.tsx`: Manage mastered words, manual add/remove, and OCR scan review
- `client/src/api/client.ts`: Auth, story, known-word, OCR, and media API client
- `useRealtimeTutor.ts`: WebSocket state management, brain mode awareness
- `useClientRealtimeTutor.ts`: Client-side OpenAI Agents SDK with WebRTC
- `useTutorAudio.ts`: Audio playback queue with karaoke-style highlighting sync
- `useRealtimeAudio.ts`: PCM16 audio playback for Realtime API output

## Development Constraints

### ALWAYS
- Use `uv` for Python dependency management (not pip directly)
- Clean up and remove old code when implementing replacement features (only keep old code if explicitly asked to preserve it)
- Respect tutor playback gating: the client sends `tutor_playback`, and the backend suppresses local ASR/realtime routing while tutor audio is playing

### NEVER
- Commit secrets or API keys (check `.env` files)
- Block the event loop in `scoring.py` (latency is critical)
- Add beam search or language-model autocorrection to the Wav2Vec2 ASR pipeline without explicit approval. The tutor relies on greedy acoustic decoding to catch child mistakes.
- Treat ASR replay JSONL files as shareable assets; they may contain child voice PCM

### ASK FIRST
- Changes to `scoring.py` (affects accuracy significantly)
- Swapping the Wav2Vec2 model
- Major architectural changes

## Environment Configuration

Required environment variables in `server/.env`:
- `OPENAI_API_KEY` - Required for TTS, Realtime API, and OpenAI fallback
- `GEMINI_API_KEY` - Optional for Gemini tutor LLM and mastered-word OCR (recommended)
- `SUPABASE_URL`, `SUPABASE_ANON_KEY` - Optional for persistence
- `OPENAI_TUTOR_MODEL`, `GEMINI_TUTOR_MODEL`, `TRANSCRIPTION_MODEL` - Optional model overrides

### Azure Pronunciation Assessment (Optional)
- `AZURE_SPEECH_KEY` - Azure Speech Services subscription key
- `AZURE_SPEECH_REGION` - Azure region (default: `eastus`)
- `AZURE_PRONUNCIATION_ENABLED` - Enable/disable Azure (default: `false`; requires a valid key)
- `AZURE_TIMEOUT_SECONDS` - Azure request timeout

Azure is fail-closed. If a configured service returns HTTP 401/403, the singleton disables itself for the current process to avoid repeated latency and auth-error spam.

### Audio / ASR Diagnostics
- `ENABLE_AUDIO_ENHANCEMENT` - Optional FFmpeg preprocessing for ASR input
- `ENABLE_ASR_REPLAY_RECORDING` - Write JSONL replay files with PCM chunks, ASR candidates, thresholds, and decisions
- `ASR_REPLAY_DIR` - Replay output directory (default: `data/asr_replays`)

### Realtime Tutoring (Experimental)
- `ENABLE_REALTIME_TUTORING` - Enable Realtime brain (default: `false`)
- `REALTIME_CLIENT_SIDE` - Use client-side WebRTC (default: `false`; server-side realtime is current default)
- `REALTIME_MAX_DURATION_SECONDS` - Max session duration (default: `45`)
- `REALTIME_MAX_TURNS` - Max conversation turns (default: `5`)
- `REALTIME_DISABLE_LOCAL_ASR` - Disable local ASR while realtime is active (default: `false`)
- `REALTIME_DISABLE_AZURE` - Disable Azure while realtime is active (default: `true`)

### Memory (Experimental)
- `MEMORY_ENABLED`, `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD` - Graphiti/Neo4j personalized learning memory

## Key Technical Details

- **ASR Model**: Wav2Vec2 greedy decode with a 5-second retained context window for acoustic continuity
- **Matching**: Difflib fuzzy matching with length-aware thresholds, homophone/child-speech/ASR-confusion support, conservative progressive forgiveness, and processed-span gating to avoid counting one acoustic span as many attempts
- **Intervention Tools**: `cue_visual_attention`, `prompt_phonetic_sound`, `model_blending_assist`, `supply_word_model`, `normalize_struggle`, `celebrate_improvement`
- **Latency Management**: LLM calls run in background tasks, cancelled if child progresses
- **Tutor Audio Turn-Taking**: Tutor audio playback pauses backend ASR/realtime routing, so speaker echo does not advance or penalize the child
- **Known Words**: `/users/me/known-words` supports add/list/delete; `/users/me/known-words/scan` uses Gemini OCR and returns candidates only until the user confirms save
- **Audio Formats**:
  - ASR input: 16-bit PCM @ 16kHz
  - Realtime API: 16-bit PCM @ 24kHz (resampled from 16kHz)
  - TTS playback: base64-encoded MP3
- **Brain Mode Guards**: Tutor entry points check brain mode, tutor task state, and playback state to prevent overlapping responses

### Realtime Tutor Critical Implementation Notes

The Realtime API conversational flow requires **two critical components working together**:

1. **Server VAD (NOT Semantic VAD)**
   - Use `server_vad` with `silence_duration_ms: 1200` for children's reading
   - `semantic_vad` waits for "semantically complete" utterances (full sentences)
   - Children making phonetic sounds like "kuh" aren't semantically complete, so `speech_stopped` never fires
   - `server_vad` uses simple silence detection - when audio amplitude drops for N milliseconds, it triggers

2. **Continuous Audio Stream (Bypass Noise Gate)**
   - OpenAI's VAD needs continuous audio to detect silence (low-amplitude periods)
   - Frontend noise gate (0.05 RMS threshold) filters silence, creating **gaps** in audio
   - When no audio is sent during quiet periods, VAD sees nothing and `speech_stopped` never fires
   - During realtime mode: `bypassNoiseGate: true` sends ALL audio including silence
   - This allows VAD to see actual silence patterns and detect speech end

**Key files:**
- `server/app/realtime/openai_provider.py` - VAD configuration for server-side OpenAI
- `client/src/hooks/useClientRealtimeTutor.ts` - Client-side OpenAI Agents SDK
- `client/src/hooks/useAudioStream.ts` - `bypassNoiseGate` option
- `client/src/components/ReadingSession.tsx` - passes `bypassNoiseGate: realtimeMode.active`
- `server/app/reading_session.py` - suppresses local ASR/realtime routing during tutor playback and coordinates ASR success interruptions

**Tuning parameters:**
- `silence_duration_ms: 1200` - How long to wait after speech ends (adjust if too slow/fast)
- `threshold: 0.5` - VAD sensitivity (lower = more sensitive to quiet speech)

## Testing Approach

- Backend: Use `pytest` for unit tests (run with `uv run pytest`)
- Frontend: TypeScript compilation serves as primary validation (`npx tsc --noEmit`)
- Integration: Test WebSocket flow with real audio streaming

## Documentation Updates

After significant code changes, review and update:
- `architecture.md` - System design and component interactions
- `AGENTS.md` - Development guidelines and operational details

Only update if changes affect project structure, tech stack, or architectural patterns.
