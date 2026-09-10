# Architecture Documentation

## Overview
ReadWithAI is a real-time, AI-powered reading tutor designed to scaffold a child's literacy journey using principles from the **Science of Reading (SoR)**. The system listens to a child read aloud, tracks their position in the text, detects errors or hesitations, and provides pedagogical interventions (visual cues, phonics hints, modeling) via a multimodal interface.

## System High-Level Design

The application follows a **Client-Server** architecture with real-time bidirectional communication over WebSockets.

### Dual Tutor Brain Architecture

The system has **two tutor brains** that share the same toolset but use different decision-making and voice mechanisms:

```
┌─────────────────────────────────────────────────────────────────────┐
│                        SHARED TUTORING TOOLS                        │
│  • cue_visual_attention     • model_blending_assist                 │
│  • prompt_phonetic_sound    • supply_word_model                     │
│  • normalize_struggle       • play_word_audio_slow                  │
│  • contrast_minimal_pairs   • celebrate_improvement                 │
└────────────────────────────────┬────────────────────────────────────┘
                                 │
        ┌────────────────────────┼────────────────────────────────────┐
        │                        │                                    │
        ▼                        │                                    ▼
┌───────────────────┐            │                        ┌───────────────────┐
│  REGULAR TUTOR    │            │                        │  REALTIME TUTOR   │
│     BRAIN         │      EITHER/OR                      │      BRAIN        │
├───────────────────┤   (mutually exclusive)              ├───────────────────┤
│ • Typed providers │            │                        │ Two Transports:   │
│ • Ladder logic    │            │                        │ • OpenAI (server) │
│ • TTS for voice   │            │                        │ • OpenAI (WebRTC) │
│ • Async tasks     │            │                        │                   │
└───────────────────┘            │                        └───────────────────┘
                                 │
                    ┌────────────┴────────────┐
                    │   ACTIVE TUTOR BRAIN    │
                    │  (only one at a time)   │
                    └─────────────────────────┘
```

### Component Diagram

```mermaid
graph TD
    User[Student] -->|Voice Input| Client[React Client]
    Client -->|Audio Stream (WebSocket)| Server[FastAPI Server]

    subgraph Server_Side
        Server -->|Raw Audio| Scorer[StreamingScorer]
        Scorer -->|Waveform| ASR[Wav2Vec2 Model]
        ASR -->|Transcript| Scorer
        Scorer -->|Match/Mismatch| Session[SessionState]

        Session -->|State Snapshot| BrainSwitch{TutorBrainMode?}

        BrainSwitch -->|REGULAR| Tutor[TutorAgent]
        Tutor -->|Typed request| LLM[Gemini Interactions / OpenAI Responses]
        LLM -->|TutorDecision JSON| Tutor
        Tutor -->|TTS Request| TTS[OpenAI TTS]

        BrainSwitch -->|REALTIME| Realtime[RealtimeProvider]
        Realtime <-->|GA server WebSocket| RealtimeAPI[OpenAI Realtime API]
        Client <-->|Client-side WebRTC| OpenAIAgents[OpenAI Agents SDK]

        Session -->|Struggle Audio| Azure[Azure Pronunciation]
        Azure -->|Phoneme Insights| Tutor
        Azure -->|Phoneme Insights| Realtime
    end

    Tutor -->|Intervention Action| Server
    Realtime -->|Audio + Tool Calls| Server
    Server -->|Tutor Action / Audio / Transcript| Client
    Client -->|Audio Playback + Visual Sync| User
```

---

## Core Components

### 1. Frontend (Client)
*   **Tech Stack:** React, Vite, TypeScript.
*   **Responsibility:** 
    *   Captures microphone audio (PCM 16-bit, 16kHz).
    *   Renders the story text and manages the "Coach Corner" UI.
    *   Visualizes real-time feedback (highlighting words, displaying cards).
    *   Plays tutor voice audio and synchronizes highlighting (\"karaoke\" style) to audio clip boundaries.
*   **Key Files:**
    *   `src/components/ReadingSession.tsx`: Main game loop component. Handles rendering of story, visual cues, and tutor cards.
    *   `src/hooks/useAudioStream.ts`: Manages WebAudio API, noise gating (client-side silence filtering), and downsampling.
    *   `src/hooks/useRealtimeTutor.ts`: Manages the WebSocket connection, state synchronization, and incoming message dispatch.
    *   `src/hooks/useTutorAudio.ts`: Plays tutor audio as a queue and exposes the active segment index for karaoke highlighting.

### 2. Backend (Server)
*   **Tech Stack:** Python, FastAPI, WebSockets, PyTorch, Torchaudio, Gemini, OpenAI Realtime API.
*   **Responsibility:**
    *   Processes audio streams.
    *   Performs speech-to-text (ASR).
    *   Aligns speech to the target text.
    *   Orchestrates the AI Tutor logic (dual brain architecture).
    *   Manages Azure pronunciation assessment.
*   **Key Files:**
    *   `app/main.py`: Application entry point. Creates the FastAPI app, registers HTTP routes, and starts `/ws/session`.
    *   `app/reading_session.py`: Per-session WebSocket loop. Manages `TutorBrainMode`, recording state, tutor playback turn-taking, hesitation checks, struggle detection, brain mode switching, ASR/realtime coordination, and optional ASR replay recording.
    *   `app/scoring.py`: The ASR engine. Wraps `Wav2Vec2`, manages the sliding audio buffer (context window), and performs fuzzy string matching (`difflib`) to align transcripts with the story.
    *   `app/transcription.py`: Defines the `SessionState` data model, tracking which word is current, attempt counts, and error types.
    *   `app/tutor_controller.py`: Rule-based sequencing and session memory (deterministic escalation ladder + active coaching episode tracking for multi-step hints).
    *   `app/tutor.py`: The Regular Tutor brain orchestrator. Builds one normalized request, resolves one immutable route, validates one typed decision, executes only authorized local tool arguments, and hydrates the result with server-side TTS.
    *   `app/tutor_decision.py`: Strict `TutorDecision` schema, forced-tool/target-word enforcement, canonical tool-schema validation, and deterministic server-owned fallback.
    *   `app/tutor_providers.py`: Stateless Gemini Interactions (`store=false`), GPT-5.6 Luna Responses, and typed OpenAI rollback adapters. Provider output never executes hosted tools.
    *   `app/model_routing.py`: HMAC-stable feature/provider rollout and model-experiment assignment. Phase 1 first determines Realtime eligibility, then Phase 2 chooses full/mini. Phase 3 first chooses Gemini 3.7 versus the typed OpenAI control, and only a completed Phase 3 rollout may enter the Phase 4 challenger experiment. Settings remain immutable across concurrent sessions.
    *   `app/model_telemetry.py`: Sampled content-free decision and outcome traces with model,
        versions, timing, usage, validity, local-scorer recovery source, and cost—never
        prompt/transcript/PCM fields. Each delivered Regular intervention carries an opaque
        decision event ID; its later outcome trace references that ID exactly once.
    *   `app/realtime/`: The Realtime Tutor brain providers.
        *   `base.py`: Abstract `RealtimeTutorProvider` and `TutoringContext`.
        *   `openai_provider.py`: Server-side OpenAI Realtime GA via WebSocket, including acknowledgement gating, current audio events, exactly-once lifecycle handling, canonical tool validation, and content-free metrics.
        *   `protocol.py`: Single nested GA session configuration shared by server WebSocket and browser client-secret flows.
        *   `factory.py`: Provider factory.
    *   `app/realtime_routes.py`: Authenticated, rate-limited GA client-secret endpoint for browser WebRTC sessions. The backend owns model assignment and returns the trusted session contract.
    *   `evals/`: Frozen synthetic/sanitized manifests, explicit external-call runners,
        deterministic scoring, versioned pricing, blinded review tooling, confidence intervals,
        and fail-closed evidence reports for Phase 1 staging, Phase 2 model selection, Phase 3
        canary rollout, and Phase 4 offline/live comparison.
    *   `app/azure_pronunciation.py`: Azure Speech Services integration for phoneme-level pronunciation assessment. Provides targeted feedback based on which specific sounds the child struggles with.
    *   `app/phoneme_tracker.py`: Session-level phoneme history tracking. Identifies patterns in pronunciation struggles across the session.
    *   `app/asr_replay.py`: Optional JSONL diagnostics for PCM chunks, ASR output, filtered candidates, thresholds, and scoring decisions.
    *   `app/ocr.py`: Gemini Vision OCR for mastered-word sheet uploads.
    *   `app/word_bank.py`: Shared word normalization helpers used by story generation and known-word management.
    *   `app/audio.py`: Server-side Text-to-Speech (TTS). Generates short audio clips (base64) so the client can play tutor voice without exposing API keys.

---

## Key Workflows

### A. The Audio Pipeline (The "Ear")
1.  **Capture:** Browser captures audio -> Downsampled to 16kHz -> Base64 encoded.
2.  **Transmission:** Sent via WebSocket (`audio_chunk`) to Server.
3.  **Buffering:** `StreamingScorer` adds chunk to a rolling buffer.
    *   **Context Window:** Retains up to 5 seconds of previous audio around matches to preserve prosody and acoustic context for the ASR model.
4.  **Inference:** `Wav2Vec2` (local CPU/GPU inference) transcribes the buffer.
    *   One background task runs inference while the WebSocket loop continues accepting audio and controls. Audio arriving during inference is coalesced in the scorer's existing buffer. Results are discarded after a manual reset, recording stop, or word change, and while tutor audio is playing.
5.  **Filtering:** Already-committed and already-processed acoustic spans are filtered using absolute sample-position watermarks.

### B. The Matching Engine (The "Eye")
1.  **Target:** `SessionState` provides the `expected_word` (e.g., "burrow").
2.  **Homophone Check:** Input is checked against a static `HOMOPHONE_MAP` (e.g., allow "borough" for "burrow").
3.  **Fuzzy Match:** `difflib` calculates similarity.
    *   **Match:** User advances when the score clears length-aware thresholds, with exact homophone/child-speech/ASR-confusion alternatives accepted.
    *   **No Match:** Recorded as an attempt once per consumed acoustic span, preventing one repeated ASR candidate from creating many failed attempts.

**Manual progress:** During active reading, Space or Right Arrow sends `manual_advance` with the displayed `currentIndex`. The server advances exactly that word and replies with `manual_progress` (`currentIndex`, `complete`, `advanced`). A stale or duplicate request only resynchronizes the client, so simultaneous ASR progress cannot skip an extra word. Manual steps do not record a recognition success or failed attempt. They discard buffered audio, move sample-position watermarks to the latest received sample, clear debounce state, active coaching and response windows, and restart the hesitation grace period. The browser clears its pre-onset audio buffer and stops tutor playback while keeping the microphone open. In-flight inference finishes without applying its old result; Realtime shutdown runs without blocking controls. Keyboard shortcuts ignore held-key repeats, modifier combinations, and interactive/editable controls, and are disabled when recording stops or the story finishes.

### C. The Tutor Loop (The "Brain")
The system uses a **Hybrid Architecture** combining static rules for detection, a deterministic **intervention ladder** for sequencing (teacher-like escalation), and an LLM for generating the *content* of each intervention.

**Brain Mode Switching:** The system maintains a `TutorBrainMode` enum (`REGULAR`, `REALTIME`) that controls which tutor brain handles interventions. Guards at every entry point prevent overlapping responses.

1.  **Detection (Static Rules in `reading_session.py`):**
    *   **Hesitation:** Silence > 8 seconds, with a 6-second grace period after arriving on a word.
    *   **Struggle:** 2+ failed attempts on the same word.
    *   Guards check `tutor_brain_mode == REGULAR` before processing.
2.  **Sequencing (Deterministic Ladder in `tutor_controller.py`):**
    *   With `REGULAR_TUTOR_POLICY_VERSION=candidate_v1`, the server chooses an exact tool or a bounded two-tool set from a fixed escalation ladder (visual cue → phonics/pattern → blending → terminal model) and avoids repeating a tool for the same word index. The production/local default remains `baseline`, where the provider retains open tool selection.
    *   Direct visual cues and defensive no-ops avoid a provider call. All other candidate paths retain server-owned target arguments and canonical semantic validation.
3.  **Continuity (Active Coaching Episode in `tutor_controller.py` + `reading_session.py`):**
    *   When a phonics/blending hint is active, the server treats short segment repeats (e.g., child repeats the prompted grapheme/sound) as **progress**, not as a new whole-word failure.
    *   The server consumes the short utterance and advances to the next step (e.g., phonics → forced blending) rather than switching to an unrelated new card.
4.  **Content (LLM in `tutor.py`):**
    *   Server sends a normalized stateless request (word, attempts, transcript, context, age, insights, and recent interventions) through the session's immutable provider route.
    *   Gemini 3.7 uses typed Interactions output; GPT-5.6 Luna uses typed Responses output; the rollback path is typed as well. A forced controller step is enforced when present, while unforced decisions may select at most one local action.
    *   Pydantic validation is followed by canonical, tool-specific semantic validation. Target words are server-injected, extra/invalid arguments are rejected, and only a fully server-owned deterministic fallback can execute after a provider failure.
    *   Candidate requests use only the exact/bounded tool catalog, a versioned compact prompt, and canonical 12/20/30-word audible budgets. The complete projected tool-audio sequence is checked before delivery; an over-budget or leaking action becomes a complete server template without truncation or a rewrite call.
    *   Regular provider calls share an eight-second deadline, retry only one transient failure when useful time remains, and use route/model circuit breakers. Content-free observations retain request-contract/SDK versions, attempts, retries, queue wait, deadline, fallback readiness, and stable error category/subcode/status/allowlisted parameter.
    *   **Azure insights** (phoneme-level accuracy scores) are included when available to target specific sounds.
5.  **Intervention (Tools + TTS):**
    *   `cue_visual_attention`: Pulses the word or shows it large (Visual).
    *   `prompt_phonetic_sound`: Focuses attention on letters (grapheme) and provides a kid-friendly sound label plus a spoken script (no IPA slash notation in UI).
    *   `model_blending_assist`: Returns small segments (letters/digraphs) and a **chained audio sequence** for karaoke-style highlighting (Elkonin-style dots/boxes).
    *   `supply_word_model`: The "Terminal Prompt". Reads the word and asks for repetition.
    *   The server generates TTS audio clips and includes them in the tool payload for client playback and visual sync.
    *   See `pending_tutor_functions.md` for a full list of implemented and planned pedagogical functions and their research backing.

### D. Realtime Tutor Brain (Experimental)

When `ENABLE_REALTIME_TUTORING=true` and a child struggles (2+ attempts), the system can switch to the Realtime brain for more conversational tutoring.

**Two Provider Modes:**

| Mode | Config | How it Works |
|------|--------|--------------|
| Server-side OpenAI | `REALTIME_CLIENT_SIDE=false` | Server manages WebSocket to OpenAI, audio routed through server |
| Client-side OpenAI | `REALTIME_CLIENT_SIDE=true` | Frontend uses direct WebRTC for the OpenAI media path; the backend remains the trusted control plane |

**Common Flow:**
1.  **Mode Switch:**
    *   `tutor_brain_mode` is set to `REALTIME`
    *   Any in-flight regular brain tasks are cancelled
    *   Audio routing depends on provider mode
2.  **Session Lifecycle:**
    *   Server-side: GA `v1/realtime?model=...` WebSocket; waits for `session.updated` before tutoring
    *   Client-side: authenticated backend creates a GA client secret; browser connects by WebRTC with the returned model/session contract. The browser consumes backend-owned output modalities, tool choice, output-token cap, audio/VAD configuration, prompt, voice, model, and tool schemas, then requests the initial response through the pinned Agents SDK transport.
    *   The server lifecycle is explicit and monotonic during normal operation:
        `INITIALIZING → CONNECTED → TUTORING → AWAITING_RESPONSE → CLOSING → CLOSED`.
        Configuration rejection can transition through `ERROR` before idempotent cleanup.
    *   Mocked server and browser contract tests cover configuration ownership, strict tool
        validation, duplicate tool/event suppression, speaking-state parity, transport failure,
        local-ASR interruption, and refresh/unmount cleanup, including cancellation while the
        secret request or WebRTC connection is still in flight. An explicitly enabled synthetic
        Chromium smoke covers the real client-secret, WebRTC, tutor-audio, interruption, and
        cleanup path. A real-device WebRTC staging audit remains a release gate before
        `REALTIME_CLIENT_SIDE` can be enabled.
    *   Browser speaking state follows the WebRTC playout lifecycle
        (`output_audio_buffer.started`, `.stopped`, and `.cleared`). Generation completion is not
        treated as playback completion, so local scoring remains suppressed while queued tutor
        audio is still playing.
    *   Browser WebRTC reports only bounded lifecycle, token/audio-usage, tool-validity, and
        latency measurements. The backend validates them, binds them to its own immutable model
        assignment, derives versioned cost, and emits the same content-free episode trace used
        by the server transport.
    *   Server VAD (Voice Activity Detection) for turn-taking
    *   Bidirectional audio streaming (child speaks, tutor responds with voice)
3.  **Tool Calling:**
    *   Realtime brain can call the same tutoring tools (visual cues, etc.)
    *   Arguments pass the same canonical target/type/enum/required-field validator before a frontend callback
    *   Function-call completion is deduplicated across delta/done events
4.  **Session End:**
    *   Word correct, timeout, or max turns reached
    *   For a local-ASR WebRTC interruption, the word/brain transition happens immediately;
        the backend then allows at most one second for the browser to acknowledge that playback
        stopped. The acknowledgment supplies the browser stop measurement, while timeout forces
        idempotent cleanup and marks the episode as stuck rather than leaving an orphan session.
    *   `tutor_brain_mode` switches back to `REGULAR`
    *   Normal ASR processing resumes

### E. Azure Pronunciation Assessment

When enabled, Azure provides phoneme-level pronunciation insights during struggle:

1.  **Trigger:** Called when `attempts >= 2` on a word
2.  **Input:** Recent audio from the scoring buffer (last 3-5 seconds)
3.  **Output:** `WordAssessment` with:
    *   Overall accuracy, fluency, completeness scores (0-100)
    *   Per-phoneme accuracy scores
    *   Weakest phoneme identification
4.  **Usage:**
    *   Tutor LLM receives phoneme insights for targeted feedback
    *   Episode creation targets the weakest phoneme
    *   Exit criteria can use improvement thresholds

### F. Cancellation & Latency Management
*   **Decoupled Execution:** The LLM call runs in an asynchronous background task (`asyncio.create_task`). The ASR loop *never* blocks waiting for the LLM.
*   **Smart Cancellation:** If the user successfully reads the word while the Tutor is "thinking", the background task is immediately cancelled to prevent stale feedback.
*   **Late-delivery guard:** Word advancement, recording-stop cancellation, or session close invalidates a completed action even when provider/TTS cleanup absorbs cancellation; no response window or WebSocket action is created afterward.
*   **Playback-Aware Hesitation:** While the tutor voice is playing, the client notifies the server so hesitation checks don't retrigger mid-prompt.

### G. Model attribution and evaluation

1. The backend resolves an experiment arm once per user/session via HMAC and stores an immutable
   variant; the browser never chooses a model.
2. Normal telemetry is content-free and records prompt/protocol/schema versions, latency,
   token/audio usage, estimated cost, tool validity, fallback, and the source that advanced a
   word (`local_asr`, `realtime_transcript`, or `tutor_tool`). For the Regular brain, a delivered
   decision and its later local-scorer recovery/non-recovery observation are linked by opaque
   event IDs. A disconnect with no observable outcome is censored, not mislabeled as failure.
3. Checked-in Phase 2/4 manifests contain no child recordings. External runners default to a
   no-network contract stage and require explicit data-use and cost acknowledgement flags.
   Every controlled result binds the exact manifest/data-use bytes and evaluator/prompt/schema/
   protocol versions. Generated Realtime PCM is labeled transport-only and cannot satisfy the
   approved-intelligible-replay gate.
4. Every phase has a strict pending audit contract. Phase 2 counts completed episodes
   separately from attempts, exports content-free pilot episodes, and requires a power
   calculation plus exact dark/internal/5%/20%/50%/selected-default checkpoints. Phase 4
   consumes linked content-free outcomes for local-ASR recovery and validates its separate
   dark/internal/5%/20%/50% experiment stages.
5. Blinded human review, confidence intervals, segment analysis, privacy approvals, staging,
   owner-preregistered live sample sizes, and explicit model-swap approval remain required;
   review keys must resolve to the same frozen result rows, and analysis code always leaves
   production authorization false.

---

## Data Models

### `SessionState`
Tracks the reading progress.
*   `story_id`: ID of current story.
*   `words`: List of all words in the story.
*   `current_index`: Pointer to the word the user *should* be reading.
*   `attempts`: Dictionary mapping word indices to retry counts.
*   `last_activity_time`: Timestamp of last valid audio or interaction.

### `TutorResponse`
Standardized payload sent to the client.
*   `type`: The action type (e.g., `cue_visual_attention`).
*   `payload`: Specific data for the UI (e.g., `{"word": "flopsy", "style": "pulse"}`).
    *   For voice-enabled actions, payloads may also include an `audio` object:
        *   `format`: e.g., `mp3`
        *   `sequence`: ordered list of `{ kind, text, audio_base64, segment_index? }` for chained playback
        *   `autoplay`: whether the client should auto-play on receipt

---

## Deployment & Configuration
*   **Environment:** managed via `.env`.
    *   Required: `OPENAI_API_KEY` (server-side TTS, Realtime API).
    *   Optional: `GEMINI_API_KEY` (Regular tutor and OCR).
    *   Regular tutor: `REGULAR_TUTOR_PROVIDER`, `OPENAI_TUTOR_MODEL`, `OPENAI_TUTOR_REASONING_EFFORT`, `GEMINI_TUTOR_MODEL` (default `gemini-3.7-flash`), `GEMINI_TUTOR_THINKING_LEVEL`, `REGULAR_TUTOR_POLICY_VERSION` (default `baseline`), `REGULAR_TUTOR_TIMEOUT_SECONDS`, and the Regular circuit threshold/recovery settings. Back-compat: deprecated `TUTOR_MODEL` still maps to the corresponding tutor setting.
    *   Story generation is isolated through `OPENAI_STORY_MODEL` and `GEMINI_STORY_MODEL`.
    *   **Azure (optional):** `AZURE_SPEECH_KEY`, `AZURE_SPEECH_REGION`, `AZURE_PRONUNCIATION_ENABLED`
    *   **Realtime (experimental):** `ENABLE_REALTIME_TUTORING`, `REALTIME_MODEL`, `REALTIME_REASONING_EFFORT`, `REALTIME_VOICE`, `REALTIME_AUDIO_FORMAT`, `REALTIME_AUDIO_RATE_HZ`, `TRANSCRIPTION_MODEL`, `REALTIME_PROTOCOL_VERSION`, `REALTIME_PROMPT_VERSION`, `REALTIME_CLIENT_SIDE`, `REALTIME_MAX_DURATION_SECONDS`, `REALTIME_MAX_TURNS`. Model/audio/protocol values are startup allowlisted so the fixed 16-to-24 kHz transport cannot drift through environment changes.
    *   **Regular experiment:** challenger weights plus startup-allowlisted Luna effort and Flash-Lite thinking level. Defaults remain the product round (`low`/`minimal`); the declared rescue round uses `medium`/`low` only after offline qualification.
    *   **Rollouts and experiments:** Phase 1/3 `*_ROLLOUT_*` settings and Phase 2/4 `*_EXPERIMENT_*` settings use separate IDs/stages. Startup validates exact stage weights, prerequisite rollouts, transport, privacy approvals, and per-arm kill switches. Defaults are disabled with zero challenger weights.
    *   **Privacy/telemetry:** `SAFETY_IDENTIFIER_HMAC_SECRET`, `MODEL_EVAL_TELEMETRY_ENABLED`, `MODEL_EVAL_SAMPLE_RATE`, ZDR approval flags, and `CHILD_MODEL_EXPERIMENTS_APPROVED`.
*   **Model:** Uses `torchaudio` pipelines. Defaults to `WAV2VEC2_ASR_LARGE_LV60K_960H`.
*   **Hardware:** optimized for CUDA if available, falls back to CPU.
