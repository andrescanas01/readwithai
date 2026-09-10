---
name: openai-realtime
description: |
  Build real-time voice agents and conversational AI using OpenAI's Realtime API. Use this skill when:
  (1) Creating voice-to-voice applications with bidirectional audio streaming
  (2) Building voice agents that listen and respond in real-time
  (3) Implementing WebSocket or WebRTC connections to OpenAI for audio
  (4) Working with turn detection (VAD), audio input/output buffers, or response streaming
  (5) Adding function calling/tools to realtime voice sessions
  (6) Handling real-time transcription with the Realtime API
  (7) Debugging or optimizing existing realtime implementations
---

# OpenAI Realtime API

Build low-latency, bidirectional voice agents with speech-to-speech capabilities.

## Quick Reference

| Aspect | Details |
|--------|---------|
| **Endpoint** | `wss://api.openai.com/v1/realtime?model=gpt-realtime` |
| **Audio Format** | PCM16, 24kHz, mono, little-endian |
| **Session Types** | `realtime` (speech-to-speech), `transcription` (audio-to-text) |
| **Connection Methods** | WebSocket (server), WebRTC (browser) |
| **VAD Modes** | `server_vad`, `semantic_vad`, or disabled (manual) |

## Connection Methods

### WebSocket (Server-Side Python)

```python
import asyncio
from openai import AsyncOpenAI

async def main():
    client = AsyncOpenAI()
    async with client.realtime.connect(model="gpt-realtime") as conn:
        await conn.session.update(session={
            "type": "realtime",
            "model": "gpt-realtime",
            "output_modalities": ["audio", "text"],
            "audio": {
                "input": {"format": {"type": "audio/pcm", "rate": 24000}},
                "output": {"format": {"type": "audio/pcm"}, "voice": "marin"}
            }
        })
        # Handle events in loop
        async for event in conn:
            handle_event(event)
```

### WebRTC (Browser)

1. Get ephemeral token from server
2. Create RTCPeerConnection with data channel
3. Add local audio track (microphone)
4. Exchange SDP with OpenAI

See [references/javascript-examples.md](references/javascript-examples.md) for complete WebRTC setup.

## Session Configuration

Send `session.update` immediately after connection:

```json
{
  "type": "session.update",
  "session": {
    "type": "realtime",
    "model": "gpt-realtime",
    "instructions": "You are a helpful voice assistant.",
    "output_modalities": ["audio", "text"],
    "audio": {
      "input": {
        "format": {"type": "audio/pcm", "rate": 24000},
        "turn_detection": {
          "type": "server_vad",
          "threshold": 0.5,
          "silence_duration_ms": 500,
          "prefix_padding_ms": 300,
          "create_response": true,
          "interrupt_response": true
        }
      },
      "output": {
        "format": {"type": "audio/pcm", "rate": 24000},
        "voice": "marin"
      }
    },
    "tools": []
  }
}
```

### Turn Detection Modes

| Mode | Best For | Configuration |
|------|----------|---------------|
| `server_vad` | General use | `threshold`, `silence_duration_ms`, `prefix_padding_ms` |
| `semantic_vad` | Conversational | `eagerness`: low/medium/high |
| Disabled | Manual control | Call `input_audio_buffer.commit` + `response.create` manually |

### Available Voices

`alloy`, `ash`, `ballad`, `coral`, `echo`, `marin`, `sage`, `shimmer`, `verse`

## Core Workflow

### 1. Stream Audio Input

```python
# Append base64-encoded PCM16 audio chunks (max 15MB per chunk)
await conn.input_audio_buffer.append(audio=base64_encoded_chunk)
```

### 2. Commit Buffer (Manual Mode Only)

```python
# Only needed when turn_detection is disabled
await conn.input_audio_buffer.commit()
```

### 3. Request Response

```python
# Only needed when create_response=false
await conn.response.create()

# Or with specific modalities
await conn.response.create(response={"output_modalities": ["text"]})
```

### 4. Handle Events

```python
async for event in conn:
    match event.type:
        case "session.created" | "session.updated":
            pass
        case "input_audio_buffer.speech_started":
            stop_audio_playback()  # Interrupt
        case "response.audio.delta":
            play_audio(base64.b64decode(event.delta))
        case "response.audio_transcript.delta":
            print(event.delta, end="")
        case "response.function_call_arguments.done":
            handle_function_call(event)
        case "error":
            print(f"Error: {event.error.message}")
```

## Function Calling

### Define Tools

```python
await conn.session.update(session={
    "tools": [{
        "type": "function",
        "name": "get_weather",
        "description": "Get current weather for a location",
        "parameters": {
            "type": "object",
            "properties": {"location": {"type": "string"}},
            "required": ["location"]
        }
    }],
    "tool_choice": "auto"
})
```

### Handle Function Calls

```python
case "response.function_call_arguments.done":
    result = execute_function(event.name, json.loads(event.arguments))
    await conn.conversation.item.create(item={
        "type": "function_call_output",
        "call_id": event.call_id,
        "output": json.dumps(result)
    })
    await conn.response.create()
```

## Audio Format Conversion

```python
import numpy as np
import base64

def float32_to_pcm16_base64(audio: np.ndarray) -> str:
    """Convert float32 [-1,1] audio to base64 PCM16."""
    pcm16 = (audio * 32767).astype(np.int16)
    return base64.b64encode(pcm16.tobytes()).decode()

def pcm16_base64_to_float32(b64: str) -> np.ndarray:
    """Convert base64 PCM16 to float32 for playback."""
    pcm16 = np.frombuffer(base64.b64decode(b64), dtype=np.int16)
    return pcm16.astype(np.float32) / 32767
```

### Resample to 24kHz

```python
import librosa
audio_24k = librosa.resample(audio, orig_sr=16000, target_sr=24000)
```

## Interruption Handling

When `interrupt_response: true` and user speaks during response:

1. `input_audio_buffer.speech_started` fires
2. Current response auto-cancels
3. Stop playback immediately
4. New user input processed

```python
case "input_audio_buffer.speech_started":
    playback_queue.clear()
    audio_player.stop()
```

## Best Practices

1. **Chunk Size**: Send 100-200ms audio chunks for optimal latency
2. **Voice Lock**: Set voice in first `session.update`; cannot change after first audio response
3. **Error Recovery**: Reconnect with exponential backoff on WebSocket close
4. **Browser Tokens**: Use ephemeral tokens (15-min expiry) for WebRTC clients
5. **Transcription**: Enable `input_audio_transcription` in session config for user speech text

## Reference Files

- **[references/events.md](references/events.md)**: Complete client/server event reference
- **[references/python-examples.md](references/python-examples.md)**: Full Python patterns
- **[references/javascript-examples.md](references/javascript-examples.md)**: Browser/Node.js with WebRTC
