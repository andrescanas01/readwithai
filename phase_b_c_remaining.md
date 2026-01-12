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

#### Phase C - Realtime Tutor (Partial) 🔶
- `realtime_tutor.py` - OpenAI Realtime API session manager
- Dual brain architecture (`TutorBrainMode` enum)
- Brain mode switching (REGULAR ↔ REALTIME)
- Audio resampling (16kHz → 24kHz for Realtime API)
- Tool calling support in realtime sessions
- Session lifecycle (start, end, timeout)

**Known Issues:**
- Audio output not working correctly (see `server/REALTIME_TUTOR_DEBUG_NOTES.md`)
- Need to verify `response.audio.delta` events are handled
- VAD may be interrupting model responses too early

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

### Phase C — Realtime Tutor Session (remaining)

Goal: A **voice-native, low-latency, cancellable** tutor session that feels like a live teacher.

Constraint from earlier discussion: **only start the tutor session on struggle/hesitation** (no constant streaming tutor).

#### 1) Define the realtime provider + session lifecycle ✅ DONE
- Using **OpenAI Realtime API** with server VAD
- Session lifecycle implemented in `realtime_tutor.py`:
  - Start on struggle (2+ failed attempts)
  - Short-lived per coaching episode
  - Cancel/close on success, timeout, or max turns

#### 2) Function/tool calling in realtime (server authoritative) ✅ DONE
- Realtime model can call tutoring tools
- Tool calls forwarded to frontend via WebSocket
- Server maintains control via `TutorBrainMode` guards

#### 3) Streaming audio output + barge‑in 🔶 PARTIAL
- Audio chunks sent via `realtime_audio` WebSocket messages
- Client playback implemented in `useRealtimeAudio.ts`
- **ISSUE**: Audio output not working correctly
  - See `server/REALTIME_TUTOR_DEBUG_NOTES.md` for debug notes
  - Need to verify `response.audio.delta` event handling
  - VAD may be interrupting responses prematurely

#### 4) Realtime session memory (teacher continuity) ✅ DONE
- System prompt includes:
  - Current word and phoneme insights
  - Session history summary
  - Reading level context
- Phoneme tracker provides patterns across session

#### 5) Fallback behavior ✅ DONE
- If realtime fails to start, falls back to regular brain
- Brain mode guard prevents overlapping responses

---

### Suggested milestone breakdown (practical)
- **B1**: episode_id + step_index protocol + UI "update card instead of stack"
- **B2**: multi-step blending confirmations (segment-by-segment)
- **B3**: multisyllabic routine as an episode path
- ~~**C1**: realtime session scaffold (start/stop + cancel)~~ ✅ DONE
- ~~**C2**: realtime tool-arg generation + barge‑in~~ ✅ DONE (tools working, barge-in needs testing)
- **C3**: Fix realtime audio output (debug `response.audio.delta` handling)
- **C4**: move tutor voice fully to realtime streaming (optional; may reduce OpenAI TTS use)

### Priority Next Steps
1. **Fix realtime audio output** - See `server/REALTIME_TUTOR_DEBUG_NOTES.md`
2. **Test barge-in behavior** - Verify audio stops when child speaks
3. **Phase B episode protocol** - Add explicit step tracking to frontend



