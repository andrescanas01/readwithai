## Remaining Work: Phase B & Phase C (Tutor "Brain")

**Last Updated:** January 2025

This document lists what's **still left to implement** for the tutoring system beyond what's currently in place:

- **Phase A (done)**: deterministic intervention ladder + per-session memory, with LLM providing *tool arguments/content* and the server forcing tool choice.
- **Phase A.5 (done)**: Azure Pronunciation Assessment integration for phoneme-level feedback.
- **Phase B (partially done)**: "coach loop" continuity so a tutoring episode can progress step-by-step instead of issuing disconnected cards.
- **Phase C (partially done)**: optional realtime, voice-native tutor session for more natural interaction.

### What's Been Implemented

#### Phase A.5 - Azure Pronunciation Assessment ✅
- `azure_pronunciation.py` - Azure Speech Services integration
- Phoneme-level accuracy scores (0-100 per phoneme)
- Weakest phoneme identification for targeted feedback
- Integration with tutor controller and LLM prompts
- `phoneme_tracker.py` - Session-level phoneme history

#### Phase C - Realtime Tutor ✅ COMPLETE
- `realtime/` directory with provider abstraction
- Three provider modes:
  - Server-side OpenAI (`openai_provider.py`)
  - Server-side Gemini ADK (`gemini_provider.py`)
  - Client-side OpenAI Agents SDK (`useClientRealtimeTutor.ts`)
- Dual brain architecture (`TutorBrainMode` enum)
- Brain mode switching (REGULAR ↔ REALTIME)
- Audio resampling (16kHz → 24kHz for Realtime API)
- Tool calling support in realtime sessions
- Session lifecycle (start, end, timeout)
- VAD configured with `silence_duration_ms: 1200` for children
- Transcript filtering and cooldown to prevent rapid-fire responses

---

### Phase B — Coach Loop (remaining)

#### 1) Make tutoring episodes explicit in the protocol (backend → frontend)
- **Add `episode_id` + `step_index` to tutor actions** so the client can update an existing card instead of stacking new cards.
- **Add `expected_response` metadata** per step so the server can reliably interpret the child’s next utterance as:
  - “repeat the sound”
  - “blend these segments”
  - “say the whole word”

Suggested payload fields:
- `episode_id`: string
- `step_index`: number
- `step_type`: `"phonics" | "blend" | "model" | "praise" | ...`
- `expected_response`: `{ kind: "repeat" | "blend" | "whole_word", target?: string, targets?: string[] }`

Files likely impacted:
- `server/app/tutor_controller.py`
- `server/app/main.py`
- `client/src/components/ReadingSession.tsx`
- `client/src/hooks/useRealtimeTutor.ts`

#### 2) Multi-step phonics within a word (not just “one tip”)
Right now we can confirm a prompted sound and move to blending; what’s missing is richer step progression:
- **Support multiple graphemes/parts** for longer words (ex: `cu` → `ri` → `ous`)
- **Decide the next sub-target** based on what the child actually said (partial progress)
- **Keep “coach language” consistent** across steps (don’t reset tone each tool call)

Files likely impacted:
- `server/app/tutor_controller.py` (episode state machine)
- `server/app/tutor.py` (tool args/schema and “forced_tool” prompts)

#### 3) Multi-step blending: confirm each segment (true “teacher loop”)
Current blending is mostly “play segments then word”. Remaining:
- Require child to **repeat segment i** before advancing highlighting to segment i+1.
- Support barge‑in: if child starts reading the word, stop audio + switch to “whole word” confirmation.
- Add a **time budget** per episode (avoid infinite loops).

Files likely impacted:
- `server/app/tutor_controller.py`
- `server/app/main.py`
- `client/src/hooks/useTutorAudio.ts` (events/callbacks are currently “fire and forget”)

#### 4) Multisyllabic routine trigger + continuation
Implement a rule-based trigger (word length / morphology heuristic) to switch ladder rung:
- `routine_multisyllabic_breakdown` should become a first-class continuation path in episodes.
- Add a clear progression: `breakdown` → `blend parts` → `whole word`.

Files likely impacted:
- `server/app/tutor_controller.py`
- `server/app/tutor.py`
- `client/src/components/ReadingSession.tsx` (new card visuals)

#### 5) Exit criteria and escalation/de-escalation
Define consistent stop conditions so tutoring feels “intentional”:
- If child reads the word correctly → clear episode immediately.
- If child repeats the sound but can’t blend after N steps → escalate to `supply_word_model`.
- If child is close (high similarity) → de-escalate to a smaller cue instead of jumping to “give answer”.

Files likely impacted:
- `server/app/tutor_controller.py`
- `server/app/main.py`

#### 6) Observability / debugging
Add structured logs for episodes:
- `episode_id`, `step_index`, `forced_tool`, `child_utterance`, `decision_reason`
This makes it obvious why the system advanced (or didn’t).

---

### Phase C — Realtime Tutor Session ✅ COMPLETE

Goal: A **voice-native, low-latency, cancellable** tutor session that feels like a live teacher.

#### All Phase C items complete:
- ✅ Provider abstraction with three modes (OpenAI server, Gemini server, OpenAI client WebRTC)
- ✅ Session lifecycle (start/stop/cancel)
- ✅ Function/tool calling in realtime
- ✅ Streaming audio output + barge-in
- ✅ VAD tuned for children (silence_duration_ms: 1200)
- ✅ Transcript filtering (skip empty/meaningless)
- ✅ Post-speech cooldown (prevent rapid-fire responses)
- ✅ Session memory (phoneme insights, history)
- ✅ Fallback behavior (brain mode guards)

---

### Suggested milestone breakdown (practical)
- **B1**: episode_id + step_index protocol + UI "update card instead of stack"
- **B2**: multi-step blending confirmations (segment-by-segment)
- **B3**: multisyllabic routine as an episode path
- ~~**C1**: realtime session scaffold (start/stop + cancel)~~ ✅ DONE
- ~~**C2**: realtime tool-arg generation + barge‑in~~ ✅ DONE
- ~~**C3**: Fix realtime audio output~~ ✅ DONE
- ~~**C4**: Provider abstraction (OpenAI/Gemini/Client-side)~~ ✅ DONE

### Priority Next Steps
1. **Phase B episode protocol** - Add explicit step tracking to frontend
2. **Multi-step blending** - Segment-by-segment confirmation
3. **Client-side integration bug** - `startClientRealtimeSession()` not being called (see recent work)



