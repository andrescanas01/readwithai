# Real-World Testing Fix Plan

Issues surfaced from testing with a real child. 3 phases, 6 features, 14 tasks.

---

## Phase 1: Tutor Timing & Responsiveness

### Feature 1.1: Double Intervention Timing (Issue #1)
The tutor interjects too soon. Double all timing thresholds.

| Task | File | Change | Status |
|------|------|--------|--------|
| 1.1.1 | server/app/main.py:474 | `MIN_INTERVENTION_INTERVAL` 5.0 -> 10.0 | Pending |
| 1.1.2 | server/app/main.py:867 | Hesitation threshold 4.0 -> 8.0 | Pending |
| 1.1.3 | server/app/main.py:871 | Grace period 3.0 -> 6.0 | Pending |
| 1.1.4 | server/app/main.py:940,1302 | Realtime trigger grace 3.0 -> 6.0 | Pending |

**Validation gate:** All four timing constants are doubled. `grep` confirms no old values remain.

### Feature 1.2: Immediate Word Advancement During Tutor Speech (Issue #2)
Child says correct word while tutor is speaking -> should advance immediately.

| Task | File | Change | Status |
|------|------|--------|--------|
| 1.2.1 | client/src/components/ReadingSession.tsx | Remove audio gate — always send audio to backend | Pending |
| 1.2.2 | client/src/components/ReadingSession.tsx | Stop tutor audio immediately on correct word detection | Pending |

**Validation gate:** `gatedSendAudioChunk` always calls `sendAudioChunk`. Correct word event calls `stopTutorAudio()`.

---

## Phase 2: Tutor Behavior Quality

### Feature 2.1: Reduce Repetitive Positive Preamble (Issue #3)
First intervention: positive acknowledgment + teaching. Subsequent: skip to teaching.

| Task | File | Change | Status |
|------|------|--------|--------|
| 2.1.1 | server/app/tutor_tools.py | Add PACING_RULES to system prompt | Pending |
| 2.1.2 | server/app/tutor.py | Add intervention count to prompt; instruct LLM to skip preamble on 2nd+ | Pending |

**Validation gate:** System prompt contains pacing instructions. `decide()` prompt includes intervention count.

### Feature 2.2: Age-Aware Tutoring (Issue #4)
Pass child's age to the tutor for age-appropriate language.

| Task | File | Change | Status |
|------|------|--------|--------|
| 2.2.1 | server/app/main.py | Look up user profile birthday, calculate age, pass to tutor | Pending |
| 2.2.2 | server/app/tutor.py | Accept `child_age` param, add age-specific instructions to prompt | Pending |

**Validation gate:** Tutor prompt includes child's age. Language guidance adjusts for age.

### Feature 2.3: Tutor Reads Card Content Aloud (Issue #5)
When blending/phonics cards appear, tutor must vocalize the card content (segment sounds).

| Task | File | Change | Status |
|------|------|--------|--------|
| 2.3.1 | server/app/tutor.py:TutorResponse.payload | Don't prepend separate coach speech when tool has audio sequence | Pending |
| 2.3.2 | server/app/tutor.py:_execute_function | Remove redundant intro from blending; go straight to segments | Pending |

**Validation gate:** `model_blending_assist` audio sequence starts with segments, not coach speech. No duplicate intros.

---

## Phase 3: Story Completion

### Feature 3.1: Auto-Generate Video on Story Completion (Issue #6)
Story finishes -> auto-trigger illustration + animation generation.

| Task | File | Change | Status |
|------|------|--------|--------|
| 3.1.1 | server/app/main.py | After story complete, trigger background illustration/animation generation | Pending |
| 3.1.2 | client/src/components/ReadingSession.tsx | Ensure fetchMediaStatus polls until media arrives | Pending |

**Validation gate:** Completing a story triggers `generate_all_illustrations` background task. Frontend polls until video URL is available.
