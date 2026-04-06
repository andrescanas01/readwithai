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
│ • Gemini LLM      │            │                        │ Two Providers:    │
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
        Tutor -->|Prompt| LLM[Gemini Tutor LLM]
        LLM -->|Tool Call| Tutor
        Tutor -->|TTS Request| TTS[OpenAI TTS]

        BrainSwitch -->|REALTIME| Realtime[RealtimeProvider]
        Realtime <-->|Server-side| RealtimeAPI[OpenAI/Gemini API]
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
*   **Tech Stack:** Python, FastAPI, WebSockets, PyTorch, Torchaudio, OpenAI Realtime API.
*   **Responsibility:**
    *   Processes audio streams.
    *   Performs speech-to-text (ASR).
    *   Aligns speech to the target text.
    *   Orchestrates the AI Tutor logic (dual brain architecture).
    *   Manages Azure pronunciation assessment.
*   **Key Files:**
    *   `app/main.py`: Application entry point. Manages WebSocket lifecycle, `TutorBrainMode` state machine, recording state, and the main event loop (hesitation checks, struggle detection, brain mode switching).
    *   `app/scoring.py`: The ASR engine. Wraps `Wav2Vec2`, manages the sliding audio buffer (context window), and performs fuzzy string matching (`difflib`) to align transcripts with the story.
    *   `app/transcription.py`: Defines the `SessionState` data model, tracking which word is current, attempt counts, and error types.
    *   `app/tutor_controller.py`: Rule-based sequencing and session memory (deterministic escalation ladder + active coaching episode tracking for multi-step hints).
    *   `app/tutor.py`: The Regular Tutor brain orchestrator. Uses Gemini (when `GEMINI_API_KEY` is set) to generate arguments for a **server-forced** pedagogical tool, with OpenAI tool-calling fallback. Hydrates tutor actions with server-side TTS audio sequences for client playback + karaoke highlighting.
    *   `app/realtime/`: The Realtime Tutor brain providers.
        *   `base.py`: Abstract `RealtimeTutorProvider` and `TutoringContext`.
        *   `openai_provider.py`: Server-side OpenAI Realtime API via WebSocket.
        *   `factory.py`: Provider factory.
    *   `app/realtime_routes.py`: REST endpoints for client-side WebRTC sessions (ephemeral secrets).
    *   `app/azure_pronunciation.py`: Azure Speech Services integration for phoneme-level pronunciation assessment. Provides targeted feedback based on which specific sounds the child struggles with.
    *   `app/phoneme_tracker.py`: Session-level phoneme history tracking. Identifies patterns in pronunciation struggles across the session.
    *   `app/audio.py`: Server-side Text-to-Speech (TTS). Generates short audio clips (base64) so the client can play tutor voice without exposing API keys.

---

## Key Workflows

### A. The Audio Pipeline (The "Ear")
1.  **Capture:** Browser captures audio -> Downsampled to 16kHz -> Base64 encoded.
2.  **Transmission:** Sent via WebSocket (`audio_chunk`) to Server.
3.  **Buffering:** `StreamingScorer` adds chunk to a rolling buffer.
    *   **Context Window:** Maintains ~3 seconds of *previous* audio to preserve prosody and acoustic context for the ASR model.
4.  **Inference:** `Wav2Vec2` (local CPU/GPU inference) transcribes the buffer.
5.  **Filtering:** Words belonging to the "context" (history) are filtered out using `context_offset_frames`.

### B. The Matching Engine (The "Eye")
1.  **Target:** `SessionState` provides the `expected_word` (e.g., "burrow").
2.  **Homophone Check:** Input is checked against a static `HOMOPHONE_MAP` (e.g., allow "borough" for "burrow").
3.  **Fuzzy Match:** `difflib` calculates similarity.
    *   **Match (>80%):** User advances. Buffer is trimmed up to the match point.
    *   **No Match:** Recorded as an "Attempt".

### C. The Tutor Loop (The "Brain")
The system uses a **Hybrid Architecture** combining static rules for detection, a deterministic **intervention ladder** for sequencing (teacher-like escalation), and an LLM for generating the *content* of each intervention.

**Brain Mode Switching:** The system maintains a `TutorBrainMode` enum (`REGULAR`, `REALTIME`, `DISABLED`) that controls which tutor brain handles interventions. Guards at every entry point prevent overlapping responses.

1.  **Detection (Static Rules in `main.py`):**
    *   **Hesitation:** Silence > 4 seconds.
    *   **Struggle:** 2+ failed attempts on the same word.
    *   Guards check `tutor_brain_mode == REGULAR` before processing.
2.  **Sequencing (Deterministic Ladder in `tutor_controller.py`):**
    *   Server chooses the *next* tool from a fixed escalation ladder (e.g., visual cue → phonics → blending → model) and avoids repeating the same tool for the same word index.
    *   This preserves pedagogical context and makes interventions feel consistent and teacher-like.
3.  **Continuity (Active Coaching Episode in `tutor_controller.py` + `main.py`):**
    *   When a phonics/blending hint is active, the server treats short segment repeats (e.g., child repeats the prompted grapheme/sound) as **progress**, not as a new whole-word failure.
    *   The server consumes the short utterance and advances to the next step (e.g., phonics → forced blending) rather than switching to an unrelated new card.
4.  **Content (LLM in `tutor.py`):**
    *   Server sends state (Word, Attempts, Transcript, Context, and recent interventions) to the tutor LLM (Gemini when `GEMINI_API_KEY` is set).
    *   The server **forces** the selected tool, and the LLM fills in the tool arguments (what to say, what grapheme to focus on, how to segment for blending).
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
| Client-side OpenAI | `REALTIME_CLIENT_SIDE=true` | Frontend connects directly via WebRTC (lowest latency) |

**Common Flow:**
1.  **Mode Switch:**
    *   `tutor_brain_mode` is set to `REALTIME`
    *   Any in-flight regular brain tasks are cancelled
    *   Audio routing depends on provider mode
2.  **Session Lifecycle:**
    *   Server-side: WebSocket from server to provider
    *   Client-side: WebRTC from browser directly to OpenAI
    *   Server VAD (Voice Activity Detection) for turn-taking
    *   Bidirectional audio streaming (child speaks, tutor responds with voice)
3.  **Tool Calling:**
    *   Realtime brain can call the same tutoring tools (visual cues, etc.)
    *   Tool calls are forwarded to the frontend via WebSocket
4.  **Session End:**
    *   Word correct, timeout, or max turns reached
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
*   **Playback-Aware Hesitation:** While the tutor voice is playing, the client notifies the server so hesitation checks don't retrigger mid-prompt.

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
    *   Optional: `GEMINI_API_KEY` (Tutor LLM argument generation).
    *   Optional models: `OPENAI_TUTOR_MODEL` (OpenAI fallback) and `GEMINI_TUTOR_MODEL` (Gemini). Back-compat: `TUTOR_MODEL` still works as an OpenAI tutor model unless it starts with `gemini-`.
    *   **Azure (optional):** `AZURE_SPEECH_KEY`, `AZURE_SPEECH_REGION`, `AZURE_PRONUNCIATION_ENABLED`
    *   **Realtime (experimental):** `ENABLE_REALTIME_TUTORING`, `REALTIME_CLIENT_SIDE`, `REALTIME_MAX_DURATION_SECONDS`, `REALTIME_MAX_TURNS`
*   **Model:** Uses `torchaudio` pipelines. Defaults to `WAV2VEC2_ASR_LARGE_LV60K_960H`.
*   **Hardware:** optimized for CUDA if available, falls back to CPU.
