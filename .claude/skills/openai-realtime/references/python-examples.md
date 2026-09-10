# Python Examples for OpenAI Realtime API

## Table of Contents

- [Complete Voice Agent](#complete-voice-agent)
- [WebSocket with Raw Connection](#websocket-with-raw-connection)
- [Audio Recording and Streaming](#audio-recording-and-streaming)
- [Function Calling Agent](#function-calling-agent)
- [Transcription-Only Mode](#transcription-only-mode)

---

## Complete Voice Agent

Full bidirectional voice agent using the OpenAI Python SDK.

```python
import asyncio
import base64
import json
import numpy as np
import sounddevice as sd
from openai import AsyncOpenAI

SAMPLE_RATE = 24000
CHANNELS = 1
CHUNK_DURATION_MS = 100
CHUNK_SAMPLES = int(SAMPLE_RATE * CHUNK_DURATION_MS / 1000)

class RealtimeVoiceAgent:
    def __init__(self):
        self.client = AsyncOpenAI()
        self.conn = None
        self.audio_queue = asyncio.Queue()
        self.playback_queue = asyncio.Queue()
        self.is_playing = False
        self.is_recording = True

    async def connect(self):
        self.conn = await self.client.realtime.connect(model="gpt-realtime").__aenter__()

        await self.conn.session.update(session={
            "type": "realtime",
            "instructions": "You are a helpful voice assistant. Be concise.",
            "output_modalities": ["audio", "text"],
            "audio": {
                "input": {
                    "format": {"type": "audio/pcm", "rate": 24000},
                    "turn_detection": {
                        "type": "server_vad",
                        "threshold": 0.5,
                        "silence_duration_ms": 500,
                        "prefix_padding_ms": 300,
                        "create_response": True,
                        "interrupt_response": True
                    }
                },
                "output": {
                    "format": {"type": "audio/pcm", "rate": 24000},
                    "voice": "marin"
                }
            }
        })

    async def send_audio(self):
        """Stream microphone audio to the API."""
        def audio_callback(indata, frames, time, status):
            if self.is_recording:
                self.audio_queue.put_nowait(indata.copy())

        stream = sd.InputStream(
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype='float32',
            blocksize=CHUNK_SAMPLES,
            callback=audio_callback
        )

        with stream:
            while True:
                audio_chunk = await self.audio_queue.get()
                pcm16 = (audio_chunk * 32767).astype(np.int16)
                b64_audio = base64.b64encode(pcm16.tobytes()).decode()
                await self.conn.input_audio_buffer.append(audio=b64_audio)

    async def play_audio(self):
        """Play received audio chunks."""
        def audio_callback(outdata, frames, time, status):
            try:
                data = self.playback_queue.get_nowait()
                outdata[:len(data)] = data.reshape(-1, 1)
                if len(data) < frames:
                    outdata[len(data):] = 0
            except asyncio.QueueEmpty:
                outdata[:] = 0

        stream = sd.OutputStream(
            samplerate=SAMPLE_RATE,
            channels=CHANNELS,
            dtype='float32',
            blocksize=CHUNK_SAMPLES,
            callback=audio_callback
        )

        with stream:
            while True:
                await asyncio.sleep(0.01)

    async def handle_events(self):
        """Process incoming events from the API."""
        async for event in self.conn:
            match event.type:
                case "session.created":
                    print("Session created")

                case "session.updated":
                    print("Session configured")

                case "input_audio_buffer.speech_started":
                    print("\n[User speaking...]")
                    # Clear playback queue to stop assistant audio
                    while not self.playback_queue.empty():
                        try:
                            self.playback_queue.get_nowait()
                        except asyncio.QueueEmpty:
                            break

                case "input_audio_buffer.speech_stopped":
                    print("[User stopped]")

                case "response.audio.delta":
                    # Decode and queue audio for playback
                    audio_bytes = base64.b64decode(event.delta)
                    audio_np = np.frombuffer(audio_bytes, dtype=np.int16)
                    audio_float = audio_np.astype(np.float32) / 32767
                    await self.playback_queue.put(audio_float)

                case "response.audio_transcript.delta":
                    print(event.delta, end="", flush=True)

                case "response.done":
                    print("\n")

                case "error":
                    print(f"Error: {event.error.message}")

    async def run(self):
        await self.connect()
        print("Voice agent ready. Speak into your microphone...")

        await asyncio.gather(
            self.send_audio(),
            self.play_audio(),
            self.handle_events()
        )

if __name__ == "__main__":
    agent = RealtimeVoiceAgent()
    asyncio.run(agent.run())
```

---

## WebSocket with Raw Connection

Using websockets library directly for more control.

```python
import asyncio
import base64
import json
import os
import websockets

OPENAI_API_KEY = os.environ["OPENAI_API_KEY"]
WS_URL = "wss://api.openai.com/v1/realtime?model=gpt-realtime"

async def realtime_session():
    headers = {
        "Authorization": f"Bearer {OPENAI_API_KEY}",
        "OpenAI-Beta": "realtime=v1"
    }

    async with websockets.connect(WS_URL, extra_headers=headers) as ws:
        # Wait for session.created
        event = json.loads(await ws.recv())
        print(f"Connected: {event['type']}")

        # Configure session
        await ws.send(json.dumps({
            "type": "session.update",
            "session": {
                "type": "realtime",
                "instructions": "You are helpful.",
                "output_modalities": ["text", "audio"],
                "audio": {
                    "input": {"format": {"type": "audio/pcm", "rate": 24000}},
                    "output": {"format": {"type": "audio/pcm"}, "voice": "marin"}
                },
                "turn_detection": None  # Manual mode
            }
        }))

        # Wait for session.updated
        event = json.loads(await ws.recv())
        print(f"Configured: {event['type']}")

        # Send text message
        await ws.send(json.dumps({
            "type": "conversation.item.create",
            "item": {
                "type": "message",
                "role": "user",
                "content": [{"type": "input_text", "text": "Hello, how are you?"}]
            }
        }))

        # Request response
        await ws.send(json.dumps({"type": "response.create"}))

        # Handle response events
        while True:
            event = json.loads(await ws.recv())

            if event["type"] == "response.text.delta":
                print(event["delta"], end="", flush=True)
            elif event["type"] == "response.done":
                print("\nResponse complete")
                break
            elif event["type"] == "error":
                print(f"Error: {event['error']['message']}")
                break

asyncio.run(realtime_session())
```

---

## Audio Recording and Streaming

Utilities for handling audio input.

```python
import asyncio
import base64
import numpy as np
import sounddevice as sd
from scipy import signal

def resample_audio(audio: np.ndarray, orig_sr: int, target_sr: int = 24000) -> np.ndarray:
    """Resample audio to target sample rate."""
    if orig_sr == target_sr:
        return audio
    num_samples = int(len(audio) * target_sr / orig_sr)
    return signal.resample(audio, num_samples)

def float32_to_pcm16(audio: np.ndarray) -> bytes:
    """Convert float32 [-1, 1] to PCM16 bytes."""
    audio = np.clip(audio, -1.0, 1.0)
    return (audio * 32767).astype(np.int16).tobytes()

def pcm16_to_float32(pcm_bytes: bytes) -> np.ndarray:
    """Convert PCM16 bytes to float32."""
    return np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32767

def encode_audio_chunk(audio: np.ndarray) -> str:
    """Encode audio chunk as base64 for API."""
    pcm_bytes = float32_to_pcm16(audio)
    return base64.b64encode(pcm_bytes).decode()

class AudioRecorder:
    """Record audio from microphone with automatic chunking."""

    def __init__(self, sample_rate=24000, chunk_ms=100):
        self.sample_rate = sample_rate
        self.chunk_samples = int(sample_rate * chunk_ms / 1000)
        self.queue = asyncio.Queue()
        self.stream = None

    def _callback(self, indata, frames, time, status):
        if status:
            print(f"Audio status: {status}")
        self.queue.put_nowait(indata.copy().flatten())

    def start(self):
        self.stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype='float32',
            blocksize=self.chunk_samples,
            callback=self._callback
        )
        self.stream.start()

    def stop(self):
        if self.stream:
            self.stream.stop()
            self.stream.close()

    async def get_chunk(self) -> str:
        """Get next audio chunk as base64."""
        audio = await self.queue.get()
        return encode_audio_chunk(audio)

class AudioPlayer:
    """Play audio chunks with queue management."""

    def __init__(self, sample_rate=24000):
        self.sample_rate = sample_rate
        self.queue = asyncio.Queue()
        self.stream = None

    def _callback(self, outdata, frames, time, status):
        try:
            data = self.queue.get_nowait()
            if len(data) < frames:
                outdata[:len(data), 0] = data
                outdata[len(data):] = 0
            else:
                outdata[:, 0] = data[:frames]
        except asyncio.QueueEmpty:
            outdata[:] = 0

    def start(self):
        self.stream = sd.OutputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype='float32',
            callback=self._callback
        )
        self.stream.start()

    def stop(self):
        if self.stream:
            self.stream.stop()
            self.stream.close()

    async def play(self, b64_audio: str):
        """Queue base64 audio for playback."""
        audio = pcm16_to_float32(base64.b64decode(b64_audio))
        await self.queue.put(audio)

    def clear(self):
        """Clear playback queue (for interruption)."""
        while not self.queue.empty():
            try:
                self.queue.get_nowait()
            except asyncio.QueueEmpty:
                break
```

---

## Function Calling Agent

Voice agent with tool/function support.

```python
import asyncio
import json
from openai import AsyncOpenAI

# Define your functions
def get_weather(location: str) -> dict:
    # Mock implementation
    return {"location": location, "temperature": 72, "conditions": "sunny"}

def search_database(query: str) -> dict:
    # Mock implementation
    return {"results": [{"id": 1, "title": f"Result for: {query}"}]}

TOOLS = [
    {
        "type": "function",
        "name": "get_weather",
        "description": "Get current weather for a location",
        "parameters": {
            "type": "object",
            "properties": {
                "location": {"type": "string", "description": "City name"}
            },
            "required": ["location"]
        }
    },
    {
        "type": "function",
        "name": "search_database",
        "description": "Search the database for information",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query"}
            },
            "required": ["query"]
        }
    }
]

FUNCTION_MAP = {
    "get_weather": get_weather,
    "search_database": search_database
}

async def function_calling_agent():
    client = AsyncOpenAI()

    async with client.realtime.connect(model="gpt-realtime") as conn:
        await conn.session.update(session={
            "type": "realtime",
            "instructions": "You can check weather and search databases.",
            "output_modalities": ["text", "audio"],
            "tools": TOOLS,
            "tool_choice": "auto",
            "audio": {
                "output": {"voice": "marin"}
            }
        })

        # Send a test message
        await conn.conversation.item.create(item={
            "type": "message",
            "role": "user",
            "content": [{"type": "input_text", "text": "What's the weather in Tokyo?"}]
        })
        await conn.response.create()

        async for event in conn:
            match event.type:
                case "response.function_call_arguments.done":
                    # Execute the function
                    func = FUNCTION_MAP.get(event.name)
                    if func:
                        args = json.loads(event.arguments)
                        result = func(**args)
                        print(f"Function {event.name} returned: {result}")

                        # Send result back
                        await conn.conversation.item.create(item={
                            "type": "function_call_output",
                            "call_id": event.call_id,
                            "output": json.dumps(result)
                        })

                        # Request new response with function result
                        await conn.response.create()

                case "response.text.delta":
                    print(event.delta, end="", flush=True)

                case "response.done":
                    print("\n")
                    break

                case "error":
                    print(f"Error: {event.error.message}")
                    break

asyncio.run(function_calling_agent())
```

---

## Transcription-Only Mode

Use Realtime API for live transcription without voice responses.

```python
import asyncio
from openai import AsyncOpenAI

async def transcription_only():
    client = AsyncOpenAI()

    async with client.realtime.connect(model="gpt-realtime") as conn:
        await conn.session.update(session={
            "type": "transcription",  # Transcription-only mode
            "input_audio_format": "pcm16",
            "input_audio_transcription": {
                "model": "whisper-1"
            },
            "turn_detection": {
                "type": "server_vad",
                "threshold": 0.5,
                "silence_duration_ms": 500
            }
        })

        print("Transcription mode ready. Speak into microphone...")

        # Start audio streaming (use AudioRecorder from above)
        # ...

        async for event in conn:
            match event.type:
                case "conversation.item.input_audio_transcription.completed":
                    print(f"Transcript: {event.transcript}")

                case "conversation.item.input_audio_transcription.failed":
                    print(f"Transcription failed: {event.error.message}")

                case "input_audio_buffer.speech_started":
                    print("[Listening...]")

                case "input_audio_buffer.speech_stopped":
                    print("[Processing...]")

asyncio.run(transcription_only())
```
