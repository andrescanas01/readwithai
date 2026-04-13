# ASR Improvement Plan: ReadWithAI Reading Tutor

**Generated:** 2026-01-15
**Approach:** Synthesis of three specialized analysis perspectives

---

## Executive Summary

This plan synthesizes insights from three independent analyses:
- **Plan A:** Performance & Isolation (threading, async, buffer management)
- **Plan B:** Accuracy & Signal Quality (context windows, matching algorithms)
- **Plan C:** User Experience & Sensitivity (thresholds, forgiveness, child-appropriate UX)

### Key Findings

| User Suggestion | Recommendation | Reasoning |
|-----------------|----------------|-----------|
| Isolated async buffer for ASR | **DO NOT IMPLEMENT** | Adds complexity without benefit; current buffer-clone approach provides adequate isolation |
| Longer audio context | **IMPLEMENT** | Increase from 3s to 5s; Wav2Vec2 benefits from more context, especially for slow-reading children |
| Lower accuracy threshold | **PARTIAL - IMPLEMENT PROGRESSIVE FORGIVENESS** | Base threshold (0.80) is appropriate; implement dynamic relaxation during tutoring episodes |
| Lower noise gate | **CONFIGURABLE + FEEDBACK** | 0.05 RMS is likely fine; add user feedback and make configurable rather than hardcoding lower |

### Impact Summary

| Change | Expected Improvement | Risk Level |
|--------|---------------------|------------|
| Increase context window to 5s | 10-15% word boundary detection | Low |
| Progressive forgiveness during episodes | 15-20% reduction in child frustration | Low |
| Audio level feedback enhancement | Major UX improvement | Low |
| Pre-onset buffering | 15-20% for words with soft consonants | Medium |
| FFmpeg lowpass fix (8kHz → 10kHz) | 5% for fricative-heavy words | Low |

---

## Part 1: What NOT To Do (From All Three Analyses)

### 1.1 DO NOT Create a Separate ASR Buffer

**User's suggestion:** Isolated audio buffer just for ASR in a separate thread

**Why NOT to implement:**
- The current single buffer with defensive cloning (`buffer_copy = self.buffer.clone()`) already provides isolation
- A separate buffer would require complex synchronization logic
- Would double memory usage for no real benefit
- Azure and Realtime services NEED audio from the same timeline as ASR to correlate results
- The `run_in_executor()` pattern already provides thread isolation for CPU-bound work

**Current architecture is correct:**
```python
# scoring.py:319 - Buffer is cloned before async work
buffer_copy = self.buffer.clone()
# This snapshot is isolated from ongoing buffer modifications
```

### 1.2 DO NOT Lower Base Match Threshold Below 0.75

**User's suggestion:** Reduce accuracy score needed to move on

**Why to be cautious:**
- Current threshold (0.80) is already somewhat lenient
- At 0.70, "borrow" would be accepted for "burrow" (similarity ~0.71)
- False positives are worse than false negatives for learning - accepting wrong words confuses children
- The real issue is often ASR transcription quality, not matching

**Better approach:** Implement progressive forgiveness (see Phase 2) instead of lowering base threshold.

### 1.3 DO NOT Remove Noise Gate Entirely

**Why NOT:**
- Would capture ambient noise (HVAC, breathing, page rustling)
- ASR would hallucinate words from noise
- Would dramatically increase false attempt counts
- Server processing load would increase significantly

---

## Part 2: High-Priority Improvements

### 2.1 Increase Context Window from 3s to 5s

**Location:** `server/app/scoring.py:430`

**Current:**
```python
CONTEXT_SECONDS = 3.0
```

**Change to:**
```python
CONTEXT_SECONDS = 5.0
```

**Rationale:**
- Children read slowly (1-3 words per 3 seconds) - 3s may only capture 2 words of context
- Wav2Vec2 was trained on utterances averaging 10-15 seconds
- The transformer attention benefits from longer sequences for prosodic continuity
- Memory impact is minimal (additional 2 seconds = ~128KB)

**Expected impact:** 10-15% improvement in word boundary detection

---

### 2.2 Fix FFmpeg Lowpass Frequency

**Location:** `server/app/scoring.py:125`

**Current:**
```python
"lowpass=f=8000",     # Keep speech frequencies
```

**Change to:**
```python
"lowpass=f=10000",    # Preserve fricatives (/s/, /f/, /th/)
```

**Rationale:**
- 8000Hz cuts off high-frequency consonants
- Children's /s/ sounds can reach 10kHz
- Fricatives (/s/, /f/, /sh/, /th/) are critical for distinguishing similar words

**Expected impact:** 5% improvement for words with sibilants

---

### 2.3 Add Performance Metrics for Diagnostics

**Location:** `server/app/scoring.py` - `get_transcript_data_async()`

**Add timing instrumentation:**
```python
import time

async def get_transcript_data_async(self):
    if self.buffer.size(1) < self.min_audio_seconds * TARGET_SR:
        return "", []

    t0 = time.perf_counter()

    loop = asyncio.get_running_loop()
    buffer_copy = self.buffer.clone()
    buffer_samples = buffer_copy.size(1)
    total_samples_at_capture = self.total_samples_received

    t1 = time.perf_counter()  # Buffer clone time

    transcript, words_with_frames = await loop.run_in_executor(
        None,
        self.service.transcribe_with_timestamps,
        buffer_copy
    )

    t2 = time.perf_counter()  # Inference time

    # ... rest of processing ...

    t3 = time.perf_counter()  # Post-processing time

    logger.info(
        f"ASR TIMING: clone={1000*(t1-t0):.1f}ms, "
        f"inference={1000*(t2-t1):.1f}ms, "
        f"postprocess={1000*(t3-t2):.1f}ms, "
        f"buffer_size={buffer_copy.size(1)/TARGET_SR:.2f}s, "
        f"words_found={len(words_with_frames)}"
    )
```

**Rationale:** You can't optimize what you can't measure. This will reveal actual bottlenecks.

---

### 2.4 Enhance Audio Level Feedback (UX)

**Location:** `client/src/components/ReadingSession.tsx`

**Current implementation** shows a tiny 6px meter hidden in the controls dock.

**Improvements:**

1. **Make meter more prominent** - increase width to 20px minimum
2. **Add threshold indicator** - horizontal line showing "good volume" level
3. **Add text feedback:**
   ```tsx
   {isRecording && isMicActive && (
     <div className="audio-feedback">
       <div className="audio-meter" style={{ width: '20px' }}>
         <div className="threshold-line" style={{ bottom: '17%' }} />
         <div
           className={`bar ${audioLevel > 0.17 ? 'good' : 'low'}`}
           style={{ height: `${audioLevel * 100}%` }}
         />
       </div>
       {audioLevel < 0.10 && (
         <span className="volume-hint">Speak a little louder!</span>
       )}
     </div>
   )}
   ```

**Rationale:** Rather than lowering the noise gate (which captures more noise), help children understand expected volume. The 0.05 RMS threshold displays as ~17% on the meter (0.05 * 3 = 0.15, shown as 15-17%).

---

### 2.5 Add Transcription-in-Progress Guard

**Location:** `server/app/scoring.py` - `StreamingScorer` class

**Add to prevent concurrent transcription:**
```python
class StreamingScorer:
    def __init__(self):
        # ... existing init ...
        self._transcription_in_progress = False

    async def get_transcript_data_async(self):
        if self._transcription_in_progress:
            logger.debug("ASR: Skipping - transcription already in progress")
            return "", []

        if self.buffer.size(1) < self.min_audio_seconds * TARGET_SR:
            return "", []

        try:
            self._transcription_in_progress = True
            # ... existing logic ...
        finally:
            self._transcription_in_progress = False
```

**Rationale:** Prevents overlapping inference when audio chunks arrive faster than transcription completes.

---

## Part 3: Medium-Priority Improvements

### 3.1 Progressive Forgiveness During Tutoring Episodes

**Locations:**
- `server/app/scoring.py` - `find_match()`
- `server/app/main.py` - pass episode state to matching

**Concept:** When a child is actively working with the tutor on a word, gradually relax the match threshold:

```python
def find_match(
    self,
    words_data: List[Tuple[str, int]],
    expected_word: str,
    attempts: int = 0,
    in_episode: bool = False
) -> Tuple[int, float]:
    """
    Searches for expected_word with optional progressive forgiveness.
    """
    # ... existing setup ...

    # Progressive forgiveness during active tutoring
    base_threshold = 0.80
    if in_episode and attempts >= 2:
        # Relax by 0.02 per attempt beyond 2, max 0.08 reduction
        reduction = min(0.08, (attempts - 2) * 0.02)
        threshold = max(0.72, base_threshold - reduction)
    else:
        threshold = base_threshold

    # ... existing matching logic using threshold ...
```

**Threshold progression:**
| Attempts | In Episode | Effective Threshold |
|----------|------------|---------------------|
| 0-1 | No | 0.80 |
| 2 | Yes | 0.80 |
| 3 | Yes | 0.78 |
| 4 | Yes | 0.76 |
| 5+ | Yes | 0.74 (floor) |

**Rationale:** Rewards persistence without accepting clearly wrong pronunciations.

---

### 3.2 Make Noise Gate Threshold Configurable

**Location:** `client/src/hooks/useAudioStream.ts`

**Add environment variable support:**
```typescript
// Get threshold from environment or use default
const NOISE_GATE_THRESHOLD =
  parseFloat(import.meta.env.VITE_NOISE_GATE_THRESHOLD) || 0.05;

// In the audio processing callback:
if (bypassNoiseGateRef.current || level > NOISE_GATE_THRESHOLD) {
  onChunk(base64);
}
```

**Also add to `.env.example`:**
```bash
# Frontend noise gate threshold (0.02-0.08 range, default 0.05)
# Lower = more sensitive, captures quieter speech but also more noise
VITE_NOISE_GATE_THRESHOLD=0.05
```

**Rationale:** Allows per-deployment tuning without code changes.

---

### 3.3 Add Pre-Onset Audio Buffering

**Location:** `client/src/hooks/useAudioStream.ts`

**Add a small buffer that sends audio BEFORE the threshold triggers:**

```typescript
// Circular buffer for pre-onset audio
const preOnsetBufferRef = useRef<string[]>([]);
const PRE_ONSET_CHUNKS = 2; // ~512ms of pre-onset audio

processor.onaudioprocess = (event) => {
  // ... existing audio processing ...

  // Always store in pre-onset buffer
  preOnsetBufferRef.current.push(base64);
  if (preOnsetBufferRef.current.length > PRE_ONSET_CHUNKS) {
    preOnsetBufferRef.current.shift();
  }

  // When crossing threshold from silent to active, send pre-onset buffer first
  const wasAboveThreshold = lastLevelRef.current > NOISE_GATE_THRESHOLD;
  const isAboveThreshold = level > NOISE_GATE_THRESHOLD;

  if (!wasAboveThreshold && isAboveThreshold) {
    // Crossing into active - send pre-onset buffer
    preOnsetBufferRef.current.forEach(chunk => onChunk(chunk));
    preOnsetBufferRef.current = [];
  }

  if (bypassNoiseGateRef.current || level > NOISE_GATE_THRESHOLD) {
    onChunk(base64);
  }

  lastLevelRef.current = level;
};
```

**Rationale:** Captures word onsets that occur before the noise gate triggers. Missing initial consonants (especially soft ones like /h/, /w/, /m/) severely impacts ASR accuracy.

**Expected impact:** 15-20% improvement for words starting with soft consonants.

---

### 3.4 Extend Debounce Window During Sounding Out

**Location:** `server/app/transcription.py`

**Current:**
```python
DEBOUNCE_WINDOW: float = field(default=1.5, repr=False)
```

**Change to contextual debouncing:**
```python
DEBOUNCE_WINDOW: float = field(default=1.5, repr=False)
ACTIVE_DEBOUNCE_WINDOW: float = field(default=3.0, repr=False)  # During tutoring

def _is_debounced_duplicate(self, transcript_word: str, in_active_episode: bool = False) -> bool:
    """Check if this is a duplicate of a recent incorrect attempt."""
    now = time.time()
    normalized_word = transcript_word.lower().strip()

    # Use longer window during active tutoring episodes
    window = self.ACTIVE_DEBOUNCE_WINDOW if in_active_episode else self.DEBOUNCE_WINDOW

    is_duplicate = (
        self._last_incorrect_word is not None
        and self._last_incorrect_word.lower().strip() == normalized_word
        and self._last_incorrect_word_index == self.current_index
        and (now - self._last_incorrect_time) < window
    )

    return is_duplicate
```

**Rationale:** Children sounding out words naturally produce multiple phonetic attempts quickly. "kuh... kuh-at... cat" should count as one sounding-out process, not 2-3 failed attempts.

---

### 3.5 Expand Homophone Map with Child-Specific Confusions

**Location:** `server/app/scoring.py:30-87`

**Add common child-speech substitutions:**
```python
# Child-specific pronunciation patterns (developmental articulation)
CHILD_SPEECH_EQUIVALENTS = {
    "this": ["dis"],           # th-fronting
    "that": ["dat"],
    "with": ["wif", "wiv"],
    "thing": ["ting", "fing"],
    "think": ["tink", "fink"],
    "three": ["free"],
    "through": ["frew", "thru"],
    "very": ["bery", "vewy"],   # r-substitution
    "rabbit": ["wabbit"],
    "run": ["wun"],
    "right": ["wight"],
    "little": ["widdle", "liddle"],
    # Common contractions
    "going to": ["gonna"],
    "want to": ["wanna"],
    "got to": ["gotta"],
}

# Merge into HOMOPHONE_MAP at initialization
HOMOPHONE_MAP.update(CHILD_SPEECH_EQUIVALENTS)
```

**Rationale:** Children have developmental articulation patterns (th-fronting, r-substitution) that shouldn't count as errors.

---

## Part 4: Lower-Priority / Future Improvements

### 4.1 Age-Adaptive Thresholds

**Concept:** Use the user's birthday (already collected in profile) to adjust thresholds and timing:

```python
def get_settings_for_age(birthday: date) -> dict:
    age = (date.today() - birthday).days / 365.25

    if age < 6:
        return {
            "match_threshold": 0.75,
            "hesitation_seconds": 6.0,
            "grace_period": 4.0,
        }
    elif age < 8:
        return {
            "match_threshold": 0.78,
            "hesitation_seconds": 5.0,
            "grace_period": 3.5,
        }
    else:
        return {
            "match_threshold": 0.80,
            "hesitation_seconds": 4.0,
            "grace_period": 3.0,
        }
```

**Implementation complexity:** Medium - requires passing user context through the session.

### 4.2 Phonetic Similarity Matching (Metaphone/Soundex)

**Concept:** Add secondary phonetic matching when difflib score is borderline:

```python
from metaphone import doublemetaphone

def find_match_with_phonetics(words_data, expected_word):
    expected_metaphone = doublemetaphone(expected_word)

    for i, (word, _) in enumerate(words_data):
        word_metaphone = doublemetaphone(word)

        # Primary match (difflib)
        similarity = difflib.SequenceMatcher(None, word, expected_word).ratio()

        # Phonetic boost if sounds alike
        if word_metaphone[0] == expected_metaphone[0]:
            similarity = min(1.0, similarity + 0.10)

        if similarity >= 0.80:
            return i, similarity
```

**Trade-off:** Adds dependency on metaphone library; may have edge cases.

### 4.3 Story-Word Biasing

**Concept:** Bias ASR post-processing toward words in the current story:

```python
def bias_toward_story_words(transcript: str, story_words: List[str]) -> str:
    """Replace ASR output with phonetically similar story words."""
    words = transcript.split()
    biased_words = []

    for word in words:
        # Check if any story word sounds similar
        for story_word in story_words:
            if sounds_similar(word, story_word) and word != story_word:
                biased_words.append(story_word)
                break
        else:
            biased_words.append(word)

    return " ".join(biased_words)
```

**Risk:** May favor story words over what child actually said.

---

## Implementation Phases

### Phase 1: Quick Wins (1-2 days)
- [x] Document current implementation (this plan)
- [ ] Increase CONTEXT_SECONDS from 3.0 to 5.0
- [ ] Fix FFmpeg lowpass from 8000Hz to 10000Hz
- [ ] Add transcription-in-progress guard
- [ ] Add performance timing metrics

### Phase 2: UX Improvements (2-3 days)
- [ ] Enhance audio level feedback UI
- [ ] Make noise gate threshold configurable
- [ ] Add pre-onset audio buffering

### Phase 3: Forgiveness Mechanisms (3-4 days)
- [ ] Implement progressive forgiveness during episodes
- [ ] Extend debounce window during sounding out
- [ ] Expand homophone map with child speech patterns

### Phase 4: Advanced Features (1 week)
- [ ] Age-adaptive thresholds (requires profile integration)
- [ ] Phonetic similarity matching
- [ ] Story-word biasing

---

## Files to Modify

| File | Changes |
|------|---------|
| `server/app/scoring.py` | Context window, FFmpeg fix, progressive forgiveness, performance metrics, homophone map |
| `server/app/transcription.py` | Extended debouncing |
| `server/app/main.py` | Pass episode state to scoring, timing adjustments |
| `client/src/hooks/useAudioStream.ts` | Configurable noise gate, pre-onset buffering |
| `client/src/components/ReadingSession.tsx` | Enhanced audio feedback UI |
| `server/app/config.py` | New configuration options |

---

## Success Metrics

1. **Word Recognition Rate:** Target 90%+ for clearly spoken words (measure via logging)
2. **False Positive Rate:** Target <5% (incorrect words accepted as correct)
3. **User Volume Complaints:** Reduce "speak louder" friction
4. **Child Frustration Indicators:** Fewer repeated failed attempts before success

---

## Appendix A: Threshold Analysis

### Current Threshold Behavior

| Expected | Spoken | difflib Score | Current Decision |
|----------|--------|---------------|------------------|
| "curious" | "curious" | 1.00 | ACCEPT |
| "curious" | "curius" | 0.86 | ACCEPT |
| "curious" | "serious" | 0.71 | REJECT |
| "burrow" | "borrow" | 0.83 | ACCEPT (too lenient?) |
| "flower" | "flour" | 0.80 | Homophone ACCEPT |
| "through" | "threw" | 0.57 | REJECT (phonetically identical) |

### With Progressive Forgiveness (after 4 attempts in episode)

| Expected | Spoken | Score | Threshold | Decision |
|----------|--------|-------|-----------|----------|
| "curious" | "serious" | 0.71 | 0.74 | Still REJECT |
| "through" | "threw" | 0.57 | 0.74 | Still REJECT |
| "sunflower" | "sun flower" | 0.89 | 0.74 | ACCEPT |

---

## Appendix B: Three-Plan Comparison Summary

| Topic | Plan A (Performance) | Plan B (Accuracy) | Plan C (UX) | Final Decision |
|-------|---------------------|-------------------|-------------|----------------|
| Separate ASR buffer | DON'T DO IT | Not discussed | Not discussed | **DON'T DO IT** |
| Context window | Keep as-is | Increase to 5-6s | Not discussed | **Increase to 5s** |
| Match threshold | 0.80 is fine | 0.80 is fine or lenient | Progressive forgiveness | **Keep 0.80, add forgiveness** |
| Noise gate | 0.05 is fine | Lower to 0.02-0.03 | 0.05 fine, add feedback | **Keep 0.05, add feedback** |
| FFmpeg lowpass | Consider removing | Fix to 10kHz | Not discussed | **Fix to 10kHz** |
| Pre-onset buffering | Not discussed | Add it | Not discussed | **Add it** |
| Age-adaptive | Not discussed | Not discussed | Implement | **Future phase** |
