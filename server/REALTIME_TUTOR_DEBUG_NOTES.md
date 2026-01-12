# Realtime Tutor Debug Notes

## Log Analysis - Session from 2026-01-07 19:04

### What's Working

1. **Brain mode switching works correctly**:
   - `19:04:17,670` - "Switching to REALTIME tutor brain"
   - `19:04:44,488` - "Switching back to REGULAR tutor brain"

2. **Realtime session connects and configures**:
   - WebSocket connected successfully
   - `session.created` and `session.updated` events received
   - Session ID: `rt_7b600e8f`

3. **Child's speech IS being transcribed**:
   - `19:04:24,868` - "Child said: 'cry'" (final=True)
   - The Realtime API is receiving and processing audio input

4. **VAD (Voice Activity Detection) is working**:
   - `SPEECH DETECTED` event received
   - `Speech ended` and `Audio buffer committed` events received

### What's NOT Working

1. **No audio output being sent to client**:
   - No `realtime_audio` messages visible in logs
   - The `on_realtime_audio_output` callback should log when audio is forwarded, but there's no evidence of it

2. **Suspiciously fast "Model finished speaking" events**:
   - First response: Speech detected at `19:04:18,175`, Model finished at `19:04:18,178` (3ms later!)
   - This is WAY too fast for actual audio generation
   - Suggests the model is generating empty or minimal audio

3. **Missing `response.audio.delta` events**:
   - These events deliver the actual audio bytes from the model
   - Not a single one appears in the logs
   - Either they're not being generated, not being received, or not being logged

---

## Potential Root Causes

### Theory 1: Session Modality Misconfiguration

The Realtime API session might not be configured to output audio.

**Check in `realtime_tutor.py`**:
- Is `"modalities": ["text", "audio"]` being sent in session config?
- Is the `voice` parameter being set correctly?
- Is `output_audio_format` configured?

**Evidence**: No `response.audio.delta` events despite `response.created` events

### Theory 2: Audio Delta Events Not Being Handled

The `_handle_event()` method might not be receiving or processing `response.audio.delta` events.

**Check**:
- Is there a `case "response.audio.delta":` handler?
- Is `self._audio_callback` being set correctly?
- Is the callback actually being invoked?

**Suggestion**: Add explicit logging like:
```python
elif event_type == "response.audio.delta":
    logger.info(f"REALTIME {self._session_id}: Received audio delta ({len(event.get('delta', ''))} bytes)")
```

### Theory 3: Response Being Interrupted by VAD

The first `Model finished speaking` was only 3ms after `SPEECH DETECTED`.

**Possible cause**:
- Server VAD detected child's ambient noise/voice
- This interrupted the model's response before audio was generated
- The model completed a "turn" with no meaningful output

**Check**:
- VAD sensitivity settings
- Whether `response.audio.done` vs `response.done` events are being distinguished

### Theory 4: Audio Output Format Mismatch

Even if audio is generated, it might not be in the expected format.

**Check**:
- `output_audio_format` in session config (should be `pcm16`)
- Client's `useRealtimeAudio.ts` expects 24kHz PCM16
- Is resampling still in place for input? (we added 16k→24k for input, but output is already 24k)

### Theory 5: Async Callback Chain Broken

The audio callback path:
```
RealtimeTutoringManager._handle_event()
  → self._audio_callback(audio_bytes)  # sync wrapper
    → asyncio.create_task(on_realtime_audio_output(audio_bytes))
      → websocket.send_json({"type": "realtime_audio", ...})
```

**Potential issues**:
- The sync wrapper might be losing events
- `asyncio.create_task()` might be failing silently
- The websocket might be closed or in a bad state

---

## Debugging Steps

### Step 1: Add Verbose Audio Event Logging

In `realtime_tutor.py`, add logging for ALL audio-related events:
```python
# In _handle_event()
if event_type.startswith("response.audio"):
    logger.info(f"REALTIME {self._session_id}: {event_type} - {event.keys()}")
```

### Step 2: Verify Session Configuration

Log the exact session configuration being sent:
```python
logger.info(f"REALTIME: Session config: {json.dumps(session_config, indent=2)}")
```

Ensure it includes:
- `modalities: ["text", "audio"]`
- `voice: "alloy"` (or other valid voice)
- `input_audio_format: "pcm16"`
- `output_audio_format: "pcm16"`

### Step 3: Test Audio Callback

In the audio callback, log that it's being called:
```python
async def on_realtime_audio_output(audio_bytes: bytes) -> None:
    logger.info(f"AUDIO CALLBACK: Received {len(audio_bytes)} bytes for playback")
    # ... rest of function
```

### Step 4: Check Response Content Type

Log whether responses are text-only or include audio:
```python
elif event_type == "response.created":
    response_obj = event.get("response", {})
    output = response_obj.get("output", [])
    logger.info(f"REALTIME: Response created with output types: {[o.get('type') for o in output]}")
```

### Step 5: Investigate First Response Interruption

The 3ms response time suggests immediate interruption. Check:
- Is there a `response.cancelled` event?
- Is `turn_detection` configured with appropriate thresholds?
- Should we disable VAD during model output?

---

## Quick Fixes to Try

1. **Disable server VAD temporarily** to see if model completes responses:
   ```python
   "turn_detection": None  # Disable VAD for testing
   ```

2. **Force audio output in instructions**:
   ```
   "IMPORTANT: Always respond with spoken audio, even if brief."
   ```

3. **Add response.audio.delta handler if missing**:
   ```python
   elif event_type == "response.audio.delta":
       delta = event.get("delta", "")
       if delta and self._audio_callback:
           audio_bytes = base64.b64decode(delta)
           logger.info(f"REALTIME: Forwarding {len(audio_bytes)} audio bytes")
           self._audio_callback(audio_bytes)
   ```

---

## Files to Investigate

1. `server/app/realtime_tutor.py`:
   - `_configure_session()` - session config
   - `_handle_event()` - event handling
   - Audio callback invocation

2. `client/src/hooks/useRealtimeAudio.ts`:
   - Verify `playChunk()` is being called
   - Check AudioContext initialization

3. `client/src/hooks/useRealtimeTutor.ts`:
   - Verify `onRealtimeAudio` callback is set up
   - Check `realtime_audio` message handling
