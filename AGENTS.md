# AI Agent Project Brief: ReadWithAI

## Role & Goal
**Persona:** Senior Full-Stack Engineer specializing in Real-time Audio Processing and EdTech.
**Objective:** Maintain and evolve an AI-powered reading tutor that listens to children read aloud, provides real-time feedback using local acoustic models (Wav2Vec2), and offers pedagogical interventions via LLM.

## Project Context
### Tech Stack
- **Frontend:** React 18, Vite, TypeScript, CSS (`src/styles/global.css`), Supabase Client.
- **Backend:** Python 3.10+, FastAPI (WebSockets), PyTorch/Torchaudio (Wav2Vec2), Google Gemini API (Tutor LLM), OpenAI API (TTS), Supabase Python Client.
- **Tooling:** `uv` (Package Management).
- **Architecture:** Client streams raw audio -> Server buffers & scores (Wav2Vec2 + SequenceMatcher) -> Server pushes updates/interventions via WebSocket.
- **Documentation:** See `architecture.md` for a comprehensive system diagram and component breakdown.

### Key Directories
- `client/src/`: Frontend source (Components, Hooks).
- `server/app/`: Backend source.
  - `main.py`: FastAPI entry point, WebSocket handler, `TutorBrainMode` state machine.
  - `scoring.py`: **CRITICAL**. Real-time audio buffering & scoring logic.
  - `tutor.py`: LLM-based pedagogical agent (Regular brain).
  - `tutor_controller.py`: Deterministic intervention ladder + active coaching episode tracking.
  - `realtime/`: Realtime tutor provider abstraction (OpenAI, Gemini, client-side).
  - `realtime_routes.py`: REST endpoints for client-side WebRTC sessions.
  - `azure_pronunciation.py`: Azure Speech Services for phoneme-level assessment.
  - `phoneme_tracker.py`: Session-level phoneme history tracking.
  - `audio.py`: Server-side Text-to-Speech (TTS) for tutor voice audio clips.

## Executable Commands

### Frontend (`client/`)
```bash
npm install          # Install dependencies
npm run dev          # Start development server
npm run build        # Build for production
```

### Backend (`server/`)
```bash
uv sync              # Install dependencies using uv
uv run uvicorn app.main:app --reload --port 8000  # Start backend server
```

## Code & Style Guidelines

### Python (Backend)
- **Async/Await:** Use for all I/O (DB, OpenAI, WebSockets).
- **Typing:** Enforce strict type hints (`def func(a: str) -> int:`).

### TypeScript (Frontend)
- **Components:** Functional components with Hooks.
- **Naming:** `PascalCase` for Components/Interfaces, `camelCase` for variables/functions.
- **Strict Mode:** No `any`. Define interfaces for all props and WebSocket payloads.

## Constraints & Boundaries

### ALWAYS
- **Log Errors:** detailed stack traces in backend logs.
- **Handle Disconnects:** Ensure `WebSocketDisconnect` is caught and resources (tasks) are cleaned up in `finally` blocks.
- **Type Check:** Run `tsc` (client) or type checkers (server) before finishing complex refactors.
- **Use `uv`:** Always use `uv sync` and `uv run` for backend dependency management and execution.

### NEVER
- **Commit Secrets:** Check for `.env` or hardcoded keys.
- **Use "Auto-Correct" Models:** We use **Greedy Decoding** (No LM) to catch user mistakes. Do not implement Beam Search or Language Models for the speech recognition pipeline without explicit approval.
- **Block the Event Loop:** Keep audio processing in `scoring.py` optimized.

### ASK FIRST
- **Core Algorithm Changes:** Modifications to `scoring.py` (SequenceMatcher, homophone maps, buffer logic) affect accuracy significantly.
- **Model Swaps:** Changing the Wav2Vec2 model requires performance validation.

## Operational Details
- **Environment Variables:** (in `server/.env`)
  - `OPENAI_API_KEY` (required; TTS, Realtime API, OpenAI fallback)
  - `GEMINI_API_KEY` (optional; tutor LLM)
  - `OPENAI_TUTOR_MODEL` / `GEMINI_TUTOR_MODEL` (optional; override defaults)
  - Back-compat: `TUTOR_MODEL` still works for the OpenAI tutor model unless it starts with `gemini-`
  - `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY` (optional; persistence)
  - **Azure (optional):**
    - `AZURE_SPEECH_KEY` - Azure Speech Services subscription key
    - `AZURE_SPEECH_REGION` - Azure region (default: `eastus`)
    - `AZURE_PRONUNCIATION_ENABLED` - Enable phoneme-level assessment
  - **Realtime (experimental):**
    - `ENABLE_REALTIME_TUTORING` - Enable Realtime brain
    - `REALTIME_CLIENT_SIDE` - Use client-side WebRTC (default: true)
    - `REALTIME_MAX_DURATION_SECONDS` - Max session duration
    - `REALTIME_MAX_TURNS` - Max conversation turns
- **Dual Tutor Brain:** The system has two tutor brains (Regular + Realtime) controlled by `TutorBrainMode` enum. Only one is active at a time. Realtime has two provider modes: server-side OpenAI and client-side OpenAI (WebRTC).
- **Gemini Tutor:** Set `GEMINI_API_KEY` to enable the tutor LLM to use `gemini-3-flash-preview` (default) for tool-argument generation.
- **API:**
  - `WS /ws/session`: Main real-time loop.
  - `GET /stories`: Fetch reading materials.
  - `GET /config`: Feature flags (realtime enabled, azure enabled).
- **Realtime Tutor Audio:** Tutor interventions may include base64-encoded TTS audio. The client sends `tutor_playback` messages to avoid hesitation re-triggers while tutor audio is playing.
- **Secrets:** Managed via `.env` (locally) or platform secrets (production).

## Best Practices
- **Latency is King:** Optimization in `scoring.py` takes precedence over "clean code" if it saves milliseconds.
- **Context is Key:** When debugging tutor logic, look at `server/app/tutor.py` and the `messages` log.
- **Living Document:** Update this file if you change build steps or architectural patterns.

