# OpenAI Realtime API Events Reference

## Table of Contents

- [Client Events](#client-events)
- [Server Events](#server-events)
- [Event Flow Diagrams](#event-flow-diagrams)

---

## Client Events

Events sent from your application to the Realtime API.

### Session Events

| Event | Description |
|-------|-------------|
| `session.update` | Update session configuration (instructions, voice, tools, VAD) |

```json
{
  "type": "session.update",
  "session": {
    "instructions": "You are helpful.",
    "voice": "marin",
    "turn_detection": {"type": "server_vad"},
    "tools": []
  }
}
```

### Input Audio Buffer Events

| Event | Description |
|-------|-------------|
| `input_audio_buffer.append` | Append base64 PCM16 audio chunk (max 15MB) |
| `input_audio_buffer.commit` | Commit buffer as user message (manual mode) |
| `input_audio_buffer.clear` | Discard buffered audio |

```json
{"type": "input_audio_buffer.append", "audio": "base64..."}
{"type": "input_audio_buffer.commit"}
{"type": "input_audio_buffer.clear"}
```

### Conversation Events

| Event | Description |
|-------|-------------|
| `conversation.item.create` | Add message/function result to conversation |
| `conversation.item.delete` | Remove item from conversation |
| `conversation.item.truncate` | Truncate assistant audio (for interruption) |

**Add text message:**
```json
{
  "type": "conversation.item.create",
  "item": {
    "type": "message",
    "role": "user",
    "content": [{"type": "input_text", "text": "Hello"}]
  }
}
```

**Add function result:**
```json
{
  "type": "conversation.item.create",
  "item": {
    "type": "function_call_output",
    "call_id": "call_abc123",
    "output": "{\"temperature\": 72}"
  }
}
```

**Truncate for interruption:**
```json
{
  "type": "conversation.item.truncate",
  "item_id": "item_xyz",
  "content_index": 0,
  "audio_end_ms": 1500
}
```

### Response Events

| Event | Description |
|-------|-------------|
| `response.create` | Request model to generate response |
| `response.cancel` | Cancel in-progress response |

```json
{"type": "response.create"}
{"type": "response.create", "response": {"output_modalities": ["text"]}}
{"type": "response.cancel"}
```

---

## Server Events

Events received from the Realtime API.

### Session Events

| Event | Description |
|-------|-------------|
| `session.created` | First event on connection, contains defaults |
| `session.updated` | Confirms session.update was applied |

### Input Audio Buffer Events

| Event | Description |
|-------|-------------|
| `input_audio_buffer.committed` | Buffer committed as user message |
| `input_audio_buffer.cleared` | Buffer was cleared |
| `input_audio_buffer.speech_started` | VAD detected speech start |
| `input_audio_buffer.speech_stopped` | VAD detected speech end |

**Speech detection (critical for interruption):**
```json
{
  "type": "input_audio_buffer.speech_started",
  "audio_start_ms": 1000,
  "item_id": "msg_003"
}
```

### Conversation Events

| Event | Description |
|-------|-------------|
| `conversation.created` | New conversation started |
| `conversation.item.created` | Item added to conversation |
| `conversation.item.deleted` | Item removed |
| `conversation.item.truncated` | Item was truncated |
| `conversation.item.input_audio_transcription.completed` | User speech transcribed |
| `conversation.item.input_audio_transcription.failed` | Transcription failed |

### Response Events

| Event | When | Key Fields |
|-------|------|------------|
| `response.created` | Response started | `response.id`, `response.status` |
| `response.output_item.added` | New output item | `item.id`, `item.type` |
| `response.output_item.done` | Output item complete | `item` |
| `response.content_part.added` | Content part started | `part.type` |
| `response.content_part.done` | Content part complete | `part` |
| `response.audio.delta` | Audio chunk | `delta` (base64) |
| `response.audio.done` | Audio complete | - |
| `response.audio_transcript.delta` | Transcript chunk | `delta` (text) |
| `response.audio_transcript.done` | Transcript complete | `transcript` |
| `response.text.delta` | Text chunk | `delta` |
| `response.text.done` | Text complete | `text` |
| `response.function_call_arguments.delta` | Args chunk | `delta` |
| `response.function_call_arguments.done` | Args complete | `name`, `arguments`, `call_id` |
| `response.done` | Response finished | `response` |

### Error Events

| Event | Description |
|-------|-------------|
| `error` | Error occurred |

```json
{
  "type": "error",
  "error": {
    "type": "invalid_request_error",
    "code": "invalid_value",
    "message": "Invalid session configuration",
    "param": "turn_detection.threshold"
  }
}
```

### Rate Limit Events

| Event | Description |
|-------|-------------|
| `rate_limits.updated` | Current rate limit status |

---

## Event Flow Diagrams

### Basic Voice Conversation (Server VAD)

```
Client                          Server
  |                               |
  |-------- session.update ------>|
  |<------- session.updated ------|
  |                               |
  |-- input_audio_buffer.append ->| (streaming audio)
  |-- input_audio_buffer.append ->|
  |<-- speech_started ------------|
  |-- input_audio_buffer.append ->|
  |<-- speech_stopped ------------|
  |<-- input_audio_buffer.committed|
  |                               |
  |<------- response.created -----|
  |<------- response.audio.delta -| (streaming)
  |<------- response.audio.delta -|
  |<------- response.audio.done --|
  |<------- response.done --------|
```

### Interruption Flow

```
Client                          Server
  |                               |
  |<------- response.audio.delta -| (playing)
  |<------- response.audio.delta -|
  |                               |
  |-- input_audio_buffer.append ->| (user speaks)
  |<-- speech_started ------------|
  |                               |
  | [Stop playback immediately]   |
  |                               |
  |<-- response cancelled --------|
  |                               |
  |-- input_audio_buffer.append ->|
  |<-- speech_stopped ------------|
  |<-- input_audio_buffer.committed|
  |<------- response.created -----|
```

### Function Calling Flow

```
Client                          Server
  |                               |
  |<- function_call_arguments.delta|
  |<- function_call_arguments.done | (name, args, call_id)
  |                               |
  | [Execute function locally]    |
  |                               |
  |-- conversation.item.create -->| (function_call_output)
  |-- response.create ----------->|
  |                               |
  |<------- response.created -----|
  |<------- response.audio.delta -|
```

### Manual Mode (No VAD)

```
Client                          Server
  |                               |
  |-------- session.update ------>| (turn_detection: null)
  |<------- session.updated ------|
  |                               |
  |-- input_audio_buffer.append ->|
  |-- input_audio_buffer.append ->|
  |-- input_audio_buffer.commit ->|
  |<-- input_audio_buffer.committed|
  |                               |
  |-------- response.create ----->|
  |<------- response.created -----|
  |<------- response.audio.delta -|
```
