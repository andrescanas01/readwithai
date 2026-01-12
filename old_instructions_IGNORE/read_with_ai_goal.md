# ReadWithAI Technical Context & Progress

## Project Goal
Building an AI-powered reading tutor for children that listens to them read aloud in real-time, follows along in the text, and provides instant feedback and help.

## Core Architecture
- **Frontend:** React + Vite + TypeScript
- **Backend:** FastAPI (Python) + WebSockets
- **AI Model:** Wav2Vec 2.0 (Local Inference via Torchaudio)
- **Communication:** Real-time WebSocket streaming of raw PCM audio chunks (base64 encoded)

## Recent Implementations & Improvements

### 1. Audio Pipeline (Robustness)
*   **Noise Gate (Client-Side):** Implemented a volume threshold in `useAudioStream.ts`.
    *   *Logic:* Discards audio frames below 2% volume.
    *   *Benefit:* Prevents background hiss/silence from being sent to the server, reducing model hallucinations.
*   **Sliding Context Window (Server-Side):** Updated `trim_buffer_at_word` in `scoring.py`.
    *   *Old Behavior:* Deleted all audio up to the matched word immediately.
    *   *New Behavior:* Retains the last **0.5 seconds** of audio *before* the cut point.
    *   *Benefit:* Provides the model with acoustic context (prosody/silence) for the *next* word, significantly improving accuracy for word-by-word recognition without needing a language model.

### 2. Scoring & Recognition (Accuracy)
*   **Algorithm:** Uses `difflib.SequenceMatcher` on the output of Wav2Vec2's Greedy Decoder.
*   **Homophone Handling:** Implemented a manual `HOMOPHONE_MAP` in `scoring.py`.
    *   *Problem:* The model correctly hears "borough" phonetically, but string matching fails against the expected text "burrow".
    *   *Solution:* A zero-latency lookup table allows specific accepted homophones (e.g., "burrow" -> "borough", "read" -> "red") without loosening strictness for other words.
*   **Anti-Hallucination Strategy:**
    *   We deliberately **avoid** using a Language Model (LM) or Beam Search for decoding.
    *   *Reasoning:* An LM would "autocorrect" user mistakes (e.g., hearing "funny" but correcting it to "sunny" because of context). We want the tutor to catch those mistakes, so we rely purely on the Acoustic Model (Greedy Decoding).

### 3. UI/UX Refinements
*   **Static Story Box:** Fixed the story text container to a set height with internal scrolling (`client/src/styles/global.css`). Prevents the page from jumping as text grows.
*   **Persistent Hearing Box:** The "Hearing: [text]" box is now always rendered (using `visibility: hidden` when empty) instead of conditionally removed. This stops layout shifts when the user starts/stops speaking.

## Current Status of `scoring.py`
The file `server/app/scoring.py` contains the critical logic for:
1.  Loading the Wav2Vec2 model.
2.  Streaming audio buffering.
3.  Transcribing with `transcribe_with_timestamps`.
4.  Matching logic with `find_match` (including Homophone Map).
5.  Buffer management with `trim_buffer_at_word` (Sliding Window).

## Next Steps (Roadmap)
1.  **Tutor Logic:** Implement the "Coach" that intervenes when a user struggles or mispronounces a word multiple times.
2.  **Latency Optimization:** Continue tuning the buffer size and chunk rates for tighter real-time response.
3.  **Session Persistence:** Saving reading progress and error logs to a database.

