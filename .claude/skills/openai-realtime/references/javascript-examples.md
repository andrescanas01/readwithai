# JavaScript/TypeScript Examples for OpenAI Realtime API

## Table of Contents

- [WebRTC Browser Setup](#webrtc-browser-setup)
- [Node.js WebSocket Client](#nodejs-websocket-client)
- [React Hook for Realtime](#react-hook-for-realtime)
- [Audio Utilities](#audio-utilities)
- [Ephemeral Token Server](#ephemeral-token-server)

---

## WebRTC Browser Setup

Complete browser implementation using WebRTC for lowest latency.

### Step 1: Get Ephemeral Token (Server-Side)

```typescript
// Server endpoint to create ephemeral token
// POST /api/realtime/token
import OpenAI from 'openai';

const openai = new OpenAI();

export async function createEphemeralToken() {
  const response = await openai.realtime.sessions.create({
    model: 'gpt-realtime',
    voice: 'marin',
  });

  return {
    client_secret: response.client_secret.value,
    expires_at: response.expires_at,
  };
}
```

### Step 2: Browser WebRTC Client

```typescript
interface RealtimeConfig {
  onTranscript?: (text: string, isFinal: boolean) => void;
  onAudioResponse?: (audio: ArrayBuffer) => void;
  onSpeechStarted?: () => void;
  onSpeechStopped?: () => void;
  onError?: (error: Error) => void;
}

class RealtimeClient {
  private pc: RTCPeerConnection | null = null;
  private dc: RTCDataChannel | null = null;
  private audioElement: HTMLAudioElement | null = null;
  private config: RealtimeConfig;

  constructor(config: RealtimeConfig = {}) {
    this.config = config;
  }

  async connect(ephemeralToken: string): Promise<void> {
    // Create peer connection
    this.pc = new RTCPeerConnection();

    // Set up audio playback
    this.audioElement = document.createElement('audio');
    this.audioElement.autoplay = true;
    this.pc.ontrack = (e) => {
      this.audioElement!.srcObject = e.streams[0];
    };

    // Add microphone track
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    this.pc.addTrack(stream.getTracks()[0]);

    // Create data channel for events
    this.dc = this.pc.createDataChannel('oai-events');
    this.dc.onmessage = (e) => this.handleEvent(JSON.parse(e.data));

    // Create and set local offer
    const offer = await this.pc.createOffer();
    await this.pc.setLocalDescription(offer);

    // Exchange SDP with OpenAI
    const response = await fetch(
      'https://api.openai.com/v1/realtime?model=gpt-realtime',
      {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${ephemeralToken}`,
          'Content-Type': 'application/sdp',
        },
        body: offer.sdp,
      }
    );

    const answerSdp = await response.text();
    await this.pc.setRemoteDescription({ type: 'answer', sdp: answerSdp });

    // Wait for data channel to open
    await new Promise<void>((resolve) => {
      this.dc!.onopen = () => resolve();
    });

    // Configure session
    this.sendEvent({
      type: 'session.update',
      session: {
        type: 'realtime',
        instructions: 'You are a helpful voice assistant.',
        output_modalities: ['audio', 'text'],
        audio: {
          input: {
            turn_detection: {
              type: 'server_vad',
              threshold: 0.5,
              silence_duration_ms: 500,
              create_response: true,
              interrupt_response: true,
            },
          },
          output: { voice: 'marin' },
        },
      },
    });
  }

  private handleEvent(event: any): void {
    switch (event.type) {
      case 'input_audio_buffer.speech_started':
        this.config.onSpeechStarted?.();
        break;

      case 'input_audio_buffer.speech_stopped':
        this.config.onSpeechStopped?.();
        break;

      case 'response.audio_transcript.delta':
        this.config.onTranscript?.(event.delta, false);
        break;

      case 'response.audio_transcript.done':
        this.config.onTranscript?.(event.transcript, true);
        break;

      case 'error':
        this.config.onError?.(new Error(event.error.message));
        break;
    }
  }

  sendEvent(event: object): void {
    if (this.dc?.readyState === 'open') {
      this.dc.send(JSON.stringify(event));
    }
  }

  sendTextMessage(text: string): void {
    this.sendEvent({
      type: 'conversation.item.create',
      item: {
        type: 'message',
        role: 'user',
        content: [{ type: 'input_text', text }],
      },
    });
    this.sendEvent({ type: 'response.create' });
  }

  disconnect(): void {
    this.dc?.close();
    this.pc?.close();
    this.audioElement?.remove();
  }
}
```

---

## Node.js WebSocket Client

Server-side Node.js implementation.

```typescript
import WebSocket from 'ws';

const OPENAI_API_KEY = process.env.OPENAI_API_KEY!;

interface RealtimeEvent {
  type: string;
  [key: string]: any;
}

class RealtimeNodeClient {
  private ws: WebSocket | null = null;
  private eventHandlers: Map<string, (event: RealtimeEvent) => void> = new Map();

  async connect(): Promise<void> {
    return new Promise((resolve, reject) => {
      this.ws = new WebSocket(
        'wss://api.openai.com/v1/realtime?model=gpt-realtime',
        {
          headers: {
            'Authorization': `Bearer ${OPENAI_API_KEY}`,
            'OpenAI-Beta': 'realtime=v1',
          },
        }
      );

      this.ws.on('open', () => {
        console.log('Connected to Realtime API');
      });

      this.ws.on('message', (data) => {
        const event = JSON.parse(data.toString()) as RealtimeEvent;

        if (event.type === 'session.created') {
          resolve();
        }

        const handler = this.eventHandlers.get(event.type);
        if (handler) handler(event);
      });

      this.ws.on('error', reject);
      this.ws.on('close', () => console.log('Disconnected'));
    });
  }

  on(eventType: string, handler: (event: RealtimeEvent) => void): void {
    this.eventHandlers.set(eventType, handler);
  }

  send(event: object): void {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(event));
    }
  }

  async configureSession(config: object): Promise<void> {
    this.send({
      type: 'session.update',
      session: config,
    });
  }

  appendAudio(base64Audio: string): void {
    this.send({
      type: 'input_audio_buffer.append',
      audio: base64Audio,
    });
  }

  commitAudio(): void {
    this.send({ type: 'input_audio_buffer.commit' });
  }

  createResponse(): void {
    this.send({ type: 'response.create' });
  }

  close(): void {
    this.ws?.close();
  }
}

// Usage
async function main() {
  const client = new RealtimeNodeClient();

  client.on('response.text.delta', (event) => {
    process.stdout.write(event.delta);
  });

  client.on('response.done', () => {
    console.log('\n--- Response complete ---');
  });

  client.on('error', (event) => {
    console.error('Error:', event.error.message);
  });

  await client.connect();

  await client.configureSession({
    type: 'realtime',
    instructions: 'You are helpful.',
    output_modalities: ['text'],
    turn_detection: null, // Manual mode
  });

  // Send text message
  client.send({
    type: 'conversation.item.create',
    item: {
      type: 'message',
      role: 'user',
      content: [{ type: 'input_text', text: 'Hello!' }],
    },
  });

  client.createResponse();
}

main();
```

---

## React Hook for Realtime

Custom React hook for easy integration.

```tsx
import { useCallback, useEffect, useRef, useState } from 'react';

interface UseRealtimeOptions {
  onTranscript?: (text: string) => void;
  onAssistantText?: (text: string) => void;
  onError?: (error: Error) => void;
}

interface UseRealtimeReturn {
  isConnected: boolean;
  isListening: boolean;
  isSpeaking: boolean;
  connect: () => Promise<void>;
  disconnect: () => void;
  sendText: (text: string) => void;
}

export function useRealtime(options: UseRealtimeOptions = {}): UseRealtimeReturn {
  const [isConnected, setIsConnected] = useState(false);
  const [isListening, setIsListening] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);

  const pcRef = useRef<RTCPeerConnection | null>(null);
  const dcRef = useRef<RTCDataChannel | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const handleEvent = useCallback((event: any) => {
    switch (event.type) {
      case 'input_audio_buffer.speech_started':
        setIsListening(true);
        break;

      case 'input_audio_buffer.speech_stopped':
        setIsListening(false);
        break;

      case 'response.created':
        setIsSpeaking(true);
        break;

      case 'response.done':
        setIsSpeaking(false);
        break;

      case 'response.audio_transcript.delta':
        options.onAssistantText?.(event.delta);
        break;

      case 'conversation.item.input_audio_transcription.completed':
        options.onTranscript?.(event.transcript);
        break;

      case 'error':
        options.onError?.(new Error(event.error.message));
        break;
    }
  }, [options]);

  const connect = useCallback(async () => {
    // Fetch ephemeral token from your server
    const tokenResponse = await fetch('/api/realtime/token', { method: 'POST' });
    const { client_secret } = await tokenResponse.json();

    // Create peer connection
    const pc = new RTCPeerConnection();
    pcRef.current = pc;

    // Audio playback
    const audio = document.createElement('audio');
    audio.autoplay = true;
    audioRef.current = audio;
    pc.ontrack = (e) => { audio.srcObject = e.streams[0]; };

    // Microphone
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    pc.addTrack(stream.getTracks()[0]);

    // Data channel
    const dc = pc.createDataChannel('oai-events');
    dcRef.current = dc;
    dc.onmessage = (e) => handleEvent(JSON.parse(e.data));

    // SDP exchange
    const offer = await pc.createOffer();
    await pc.setLocalDescription(offer);

    const response = await fetch(
      'https://api.openai.com/v1/realtime?model=gpt-realtime',
      {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${client_secret}`,
          'Content-Type': 'application/sdp',
        },
        body: offer.sdp,
      }
    );

    const answerSdp = await response.text();
    await pc.setRemoteDescription({ type: 'answer', sdp: answerSdp });

    await new Promise<void>((resolve) => { dc.onopen = () => resolve(); });

    // Configure session
    dc.send(JSON.stringify({
      type: 'session.update',
      session: {
        type: 'realtime',
        output_modalities: ['audio', 'text'],
        input_audio_transcription: { model: 'whisper-1' },
        audio: {
          input: {
            turn_detection: {
              type: 'server_vad',
              create_response: true,
              interrupt_response: true,
            },
          },
        },
      },
    }));

    setIsConnected(true);
  }, [handleEvent]);

  const disconnect = useCallback(() => {
    dcRef.current?.close();
    pcRef.current?.close();
    audioRef.current?.remove();
    setIsConnected(false);
    setIsListening(false);
    setIsSpeaking(false);
  }, []);

  const sendText = useCallback((text: string) => {
    if (dcRef.current?.readyState !== 'open') return;

    dcRef.current.send(JSON.stringify({
      type: 'conversation.item.create',
      item: {
        type: 'message',
        role: 'user',
        content: [{ type: 'input_text', text }],
      },
    }));
    dcRef.current.send(JSON.stringify({ type: 'response.create' }));
  }, []);

  useEffect(() => {
    return () => disconnect();
  }, [disconnect]);

  return { isConnected, isListening, isSpeaking, connect, disconnect, sendText };
}
```

### Usage in Component

```tsx
function VoiceChat() {
  const [transcript, setTranscript] = useState('');

  const { isConnected, isListening, isSpeaking, connect, disconnect } = useRealtime({
    onTranscript: (text) => setTranscript((prev) => prev + text),
    onAssistantText: (text) => console.log('Assistant:', text),
    onError: (err) => console.error(err),
  });

  return (
    <div>
      <button onClick={isConnected ? disconnect : connect}>
        {isConnected ? 'Disconnect' : 'Connect'}
      </button>
      <p>Status: {isListening ? 'Listening...' : isSpeaking ? 'Speaking...' : 'Idle'}</p>
      <p>Transcript: {transcript}</p>
    </div>
  );
}
```

---

## Audio Utilities

Browser audio processing utilities.

```typescript
/**
 * Convert Float32Array audio to PCM16 base64.
 */
export function float32ToBase64Pcm16(float32: Float32Array): string {
  const pcm16 = new Int16Array(float32.length);
  for (let i = 0; i < float32.length; i++) {
    const s = Math.max(-1, Math.min(1, float32[i]));
    pcm16[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }
  return btoa(String.fromCharCode(...new Uint8Array(pcm16.buffer)));
}

/**
 * Convert base64 PCM16 to Float32Array for playback.
 */
export function base64Pcm16ToFloat32(base64: string): Float32Array {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  const pcm16 = new Int16Array(bytes.buffer);
  const float32 = new Float32Array(pcm16.length);
  for (let i = 0; i < pcm16.length; i++) {
    float32[i] = pcm16[i] / 0x8000;
  }
  return float32;
}

/**
 * Resample audio to target sample rate using AudioContext.
 */
export async function resampleAudio(
  audioData: Float32Array,
  originalSampleRate: number,
  targetSampleRate: number = 24000
): Promise<Float32Array> {
  if (originalSampleRate === targetSampleRate) return audioData;

  const offlineCtx = new OfflineAudioContext(
    1,
    Math.ceil(audioData.length * targetSampleRate / originalSampleRate),
    targetSampleRate
  );

  const buffer = offlineCtx.createBuffer(1, audioData.length, originalSampleRate);
  buffer.copyToChannel(audioData, 0);

  const source = offlineCtx.createBufferSource();
  source.buffer = buffer;
  source.connect(offlineCtx.destination);
  source.start();

  const renderedBuffer = await offlineCtx.startRendering();
  return renderedBuffer.getChannelData(0);
}

/**
 * Create an AudioWorklet for processing microphone input.
 */
export async function createAudioProcessor(
  onChunk: (base64: string) => void,
  sampleRate: number = 24000
): Promise<{ start: () => void; stop: () => void }> {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const ctx = new AudioContext({ sampleRate });
  const source = ctx.createMediaStreamSource(stream);

  // Simple processor using ScriptProcessor (deprecated but widely supported)
  const processor = ctx.createScriptProcessor(4096, 1, 1);

  processor.onaudioprocess = (e) => {
    const inputData = e.inputBuffer.getChannelData(0);
    const base64 = float32ToBase64Pcm16(inputData);
    onChunk(base64);
  };

  return {
    start: () => source.connect(processor).connect(ctx.destination),
    stop: () => {
      processor.disconnect();
      source.disconnect();
      stream.getTracks().forEach((t) => t.stop());
      ctx.close();
    },
  };
}
```

---

## Ephemeral Token Server

Express.js server for generating ephemeral tokens.

```typescript
import express from 'express';
import OpenAI from 'openai';

const app = express();
const openai = new OpenAI();

app.use(express.json());

// Generate ephemeral token for browser clients
app.post('/api/realtime/token', async (req, res) => {
  try {
    const session = await openai.realtime.sessions.create({
      model: 'gpt-realtime',
      voice: req.body.voice || 'marin',
    });

    res.json({
      client_secret: session.client_secret.value,
      expires_at: session.expires_at,
    });
  } catch (error) {
    console.error('Token creation failed:', error);
    res.status(500).json({ error: 'Failed to create token' });
  }
});

app.listen(3001, () => {
  console.log('Token server running on port 3001');
});
```
