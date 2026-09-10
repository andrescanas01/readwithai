# AI Agent Project Brief: ReadWithAI

## Role & Goal
**Persona:** Senior Full-Stack Engineer specializing in Real-time Audio Processing and EdTech.
**Objective:** Maintain and evolve an AI-powered reading tutor that listens to children read aloud, provides real-time feedback using local acoustic models (Wav2Vec2), and offers pedagogical interventions via LLM.

## Project Context
### Tech Stack
- **Frontend:** React 18, Vite, TypeScript, CSS (`src/styles/global.css`), Supabase Client.
- **Backend:** Python 3.10+, FastAPI (HTTP + WebSockets), PyTorch/Torchaudio (Wav2Vec2), SQLite/local auth, optional Supabase persistence, Google Gemini API (Tutor LLM + OCR), OpenAI API (TTS + Realtime), optional Azure Speech Services.
- **Tooling:** `uv` (Package Management).
- **Architecture:** Client streams raw PCM audio -> Server `ReadingSession` buffers & scores (Wav2Vec2 greedy decode + SequenceMatcher) -> Server pushes word progress, tutor actions, and playback state over WebSocket.
- **Documentation:** See `architecture.md` for a comprehensive system diagram and component breakdown.

### Key Directories
- `client/src/`: Frontend source (Components, Hooks).
- `server/app/`: Backend source.
  - `main.py`: FastAPI app factory, HTTP routes, auth/story/known-word endpoints, and the `/ws/session` entrypoint.
  - `reading_session.py`: **CRITICAL**. Per-session WebSocket loop, tutor turn-taking, `TutorBrainMode` state machine, ASR/tutor/realtime coordination.
  - `scoring.py`: **CRITICAL**. Real-time audio buffering & scoring logic.
  - `tutor.py`: LLM-based pedagogical agent (Regular brain).
  - `tutor_decision.py`: Strict provider-neutral decision contract and canonical semantic validation.
  - `tutor_providers.py`: Gemini Interactions, OpenAI Responses, and typed rollback adapters.
  - `model_routing.py`: Immutable HMAC model-experiment assignment and kill switches.
  - `model_telemetry.py`: Content-free provider/model evaluation trace.
  - `tutor_controller.py`: Deterministic intervention ladder + active coaching episode tracking.
  - `asr_replay.py`: Optional JSONL diagnostics for replaying ASR chunks and scoring decisions.
  - `realtime/`: Server-side OpenAI realtime provider abstraction.
  - `realtime_routes.py`: REST endpoints for client-side WebRTC sessions.
  - `azure_pronunciation.py`: Azure Speech Services for phoneme-level assessment.
  - `phoneme_tracker.py`: Session-level phoneme history tracking.
  - `ocr.py`: Gemini Vision OCR for mastered-word sheet uploads.
  - `word_bank.py`: Story/known-word normalization helpers.
  - `audio.py`: Server-side Text-to-Speech (TTS) for tutor voice audio clips.
- `server/evals/`: Frozen Phase 2/4 manifests, explicit external-call runners, pricing,
  deterministic scoring, blinded rubrics, analysis, and interim decision reports.

## Executable Commands

### Frontend (`client/`)
```bash
npm install          # Install dependencies
npm run dev          # Start development server
npm run test:unit    # Run client Realtime contract/lifecycle unit tests
npm run test:browser # Browser fault-injection checks (local frontend)
npm run test:journey # Isolated browser -> API -> SQLite journeys; no model calls
npx tsc --noEmit     # Type check
npm run build        # Build for production
```

### Backend (`server/`)
```bash
uv sync              # Install dependencies using uv
uv run uvicorn app.main:app --reload --port 8000  # Start backend server
uv run pytest        # Run backend tests
uv run ruff check .  # Lint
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
- **Respect Tutor Turn-Taking:** Tutor playback state is meaningful. The client sends `tutor_playback`; the backend suppresses local ASR/realtime routing while tutor audio is playing so tutor speech does not feed the scorer.
- **Write Meaningful Tests:** Every test must protect an observable requirement and contribute to project robustness. A test should fail under a plausible regression in the behavior named by the test. Use exact outcomes and side effects where practical; remove or strengthen tautologies, permissive success-or-failure assertions, no-crash-only checks, redundant input-echo checks, and skips that hide application failures.
- **Respect Outside Learning:** Parents add words learned at school or elsewhere to keep personalization in sync. Accept those reports as familiar vocabulary without requiring an app retest. Preserve their provenance separately from app-observed independent or assisted performance; imports must not fabricate app attempts or rewards, and uncertain audio must not erase parent knowledge.

### NEVER
- **Commit Secrets:** Check for `.env` or hardcoded keys.
- **Use "Auto-Correct" Models:** We use **Greedy Decoding** (No LM) to catch user mistakes. Do not implement Beam Search or Language Models for the speech recognition pipeline without explicit approval.
- **Block the Event Loop:** Keep audio processing in `scoring.py` optimized.
- **Bypass Review Data:** If `ENABLE_ASR_REPLAY_RECORDING=true`, replay files may contain child voice PCM. Treat `server/data/asr_replays/` as local diagnostic data, not product assets.

### ASK FIRST
- **Core Algorithm Changes:** Modifications to `scoring.py` (SequenceMatcher, homophone maps, buffer logic) affect accuracy significantly.
- **Model Swaps:** Changing the Wav2Vec2 model requires performance validation.

## Operational Details
- **Environment Variables:** (in `server/.env`)
  - `OPENAI_API_KEY` (required; TTS, Realtime API, OpenAI fallback)
  - `GEMINI_API_KEY` (optional; tutor LLM and mastered-words image OCR)
  - `OPENAI_TUTOR_MODEL` / `GEMINI_TUTOR_MODEL` (optional; override defaults)
  - `REGULAR_TUTOR_PROVIDER`, `OPENAI_TUTOR_REASONING_EFFORT`,
    `GEMINI_TUTOR_THINKING_LEVEL` (optional; typed Regular provider configuration)
  - `OPENAI_STORY_MODEL` / `GEMINI_STORY_MODEL` (story configuration is isolated from tutor models)
  - `TRANSCRIPTION_MODEL` (optional; OpenAI transcription fallback / realtime transcription config)
  - Back-compat: `TUTOR_MODEL` still works for the OpenAI tutor model unless it starts with `gemini-`
  - `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY` (optional; persistence)
  - **Audio / ASR diagnostics:**
    - `ENABLE_AUDIO_ENHANCEMENT` - optional FFmpeg preprocessing for ASR input
    - `ENABLE_ASR_REPLAY_RECORDING` - write JSONL replay files with PCM chunks and decisions
    - `ASR_REPLAY_DIR` - replay output directory (default: `data/asr_replays`)
  - **Azure (optional):**
    - `AZURE_SPEECH_KEY` - Azure Speech Services subscription key
    - `AZURE_SPEECH_REGION` - Azure region (default: `eastus`)
    - `AZURE_PRONUNCIATION_ENABLED` - Enable phoneme-level assessment (default false; requires a valid key)
    - `AZURE_TIMEOUT_SECONDS` - Azure request timeout
  - **Realtime (experimental):**
    - `ENABLE_REALTIME_TUTORING` - Enable Realtime brain
    - `REALTIME_CLIENT_SIDE` - Use client-side WebRTC (default: false; server-side realtime is current default)
    - `REALTIME_MAX_DURATION_SECONDS` - Max session duration
    - `REALTIME_MAX_TURNS` - Max conversation turns
    - `REALTIME_DISABLE_LOCAL_ASR` - Disable local ASR while realtime is active (default: false)
    - `REALTIME_DISABLE_AZURE` - Disable Azure while realtime is active (default: true)
    - `REALTIME_MODEL`, `REALTIME_REASONING_EFFORT`, `REALTIME_VOICE`,
      `REALTIME_PROTOCOL_VERSION`, `REALTIME_PROMPT_VERSION`
  - **Model experiments (off/zero-weight by default):**
    - `REALTIME_ROLLOUT_ID`, `REALTIME_ROLLOUT_STAGE`,
      `REALTIME_ROLLOUT_WEIGHT`, `REALTIME_ROLLOUT_SALT`
    - `REALTIME_EXPERIMENT_ENABLED`, `REALTIME_EXPERIMENT_ID`,
      `REALTIME_EXPERIMENT_STAGE`, `REALTIME_EXPERIMENT_SALT`,
      `REALTIME_EXPERIMENT_MINI_WEIGHT`
    - `REGULAR_TUTOR_ROLLOUT_ID`, `REGULAR_TUTOR_ROLLOUT_STAGE`,
      `REGULAR_TUTOR_ROLLOUT_WEIGHT`, `REGULAR_TUTOR_ROLLOUT_SALT`
    - `REGULAR_TUTOR_EXPERIMENT_ENABLED`, `REGULAR_TUTOR_EXPERIMENT_ID`,
      `REGULAR_TUTOR_EXPERIMENT_STAGE`, `REGULAR_TUTOR_EXPERIMENT_SALT`,
      `REGULAR_TUTOR_LUNA_WEIGHT`, `REGULAR_TUTOR_FLASH_LITE_WEIGHT`,
      `REGULAR_TUTOR_LUNA_REASONING_EFFORT`,
      `REGULAR_TUTOR_FLASH_LITE_THINKING_LEVEL`
    - `MODEL_EVAL_TELEMETRY_ENABLED`, `MODEL_EVAL_SAMPLE_RATE`,
      `SAFETY_IDENTIFIER_HMAC_SECRET`
    - `OPENAI_ZDR_APPROVED`, `GEMINI_ZDR_APPROVED`,
      `CHILD_MODEL_EXPERIMENTS_APPROVED`
  - **Memory (experimental):**
    - `MEMORY_ENABLED`, `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`
- **Dual Tutor Brain:** The system has two tutor brains (Regular + Realtime) controlled by `TutorBrainMode` enum. Only one is active at a time. Realtime has two provider modes: server-side OpenAI and client-side OpenAI (WebRTC).
- **Gemini Tutor:** Set `GEMINI_API_KEY` to use typed, stateless Gemini Interactions with
  `gemini-3.7-flash` and `thinking_level=medium` by default. Story generation retains its
  separately configured model.
- **API:**
  - `WS /ws/session`: Main real-time loop.
  - `GET /stories`: Fetch reading materials.
  - `POST /auth/register`, `POST /auth/login`, `GET /auth/me`: Local auth.
  - `GET/POST /users/me/stories`: User story list and generation.
  - `GET/POST/DELETE /users/me/known-words`: Known-word management.
  - `POST /users/me/known-words/scan`: OCR scan of word-sheet images. Returns candidate words only; it does not save them.
  - `GET /config`: Feature flags (realtime enabled, azure enabled).
- **Realtime Tutor Audio:** Tutor interventions may include base64-encoded TTS audio. The client sends `tutor_playback` messages; the server uses them to avoid hesitation re-triggers and to prevent tutor speaker echo from advancing or penalizing the child.
- **Manual Word Progress:** While recording, Space and Right Arrow send `manual_advance` with the displayed `currentIndex`; `manual_progress` acknowledges the server position. Requests are conditional on that index to prevent duplicate/racing advances. Manual progress clears old audio and coaching without recording an ASR success. Inference and hesitation checks run in tracked background tasks so the WebSocket can accept controls immediately; discard stale results and clean up tasks on disconnect.
- **Durable Reading:** Signed-in clients request `progress_version=1`. `reading_progress.py` owns SQLite attempts, fenced session leases, idempotent outcome sequences and content-versioned checkpoints. Save before acknowledgment, run repository work off the event loop, and restore only server-confirmed positions. Rereads preserve history; manual completion is not independent reading. `READWITHAI_DB_PATH` can isolate a test database. The journey runner uses temporary database/media directories and model-free dependencies on ports 8001/5174.
- **Outside Learning:** `learning_words.py` keeps parent context/status/date separate from entry method and `reading_outcomes`. `GET /users/me/word-library` combines provenance without double-counting words. Familiar means parent-reported Known or an app-observed independent reading, not validated mastery or retention. Explicit corrections/removals affect only the parent report. Currently-learning reports are not automatically Known; imports do not downgrade existing reports.
- **Practice Evidence:** `reading_practice_evidence.py` is the shared qualification contract for parent summaries and the read-only `uv run python -m evals.reading_experience` reports. Only first-attempt, independent-only target observations inside the 24–48/168–192-hour windows with reported no caregiver help qualify; page-open time alone is insufficient. Keep non-starters, missed/late reviews and uncertainty in the measurement record. These observations are not validated retention or reading ability. The frozen observer guide is `server/evals/rubrics/reading_experience_observer_v1.md`; do not pool synthetic, adult and family evidence or silently change frozen KPI definitions.
- **Azure Behavior:** Azure is optional and disabled unless both `AZURE_PRONUNCIATION_ENABLED=true` and `AZURE_SPEECH_KEY` are present. HTTP 401/403 disables the Azure singleton for the current process.
- **Secrets:** Managed via `.env` (locally) or platform secrets (production).

## Best Practices
- **Latency is King:** Optimization in `scoring.py` takes precedence over "clean code" if it saves milliseconds.
- **Context is Key:** When debugging tutor logic, look at `server/app/tutor.py` and the `messages` log.
- **Living Document:** Update this file if you change build steps or architectural patterns.
