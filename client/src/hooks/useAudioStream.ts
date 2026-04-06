import { useCallback, useRef, useState } from "react";

const TARGET_SAMPLE_RATE = 16000;

// Configurable noise gate threshold via environment variable
// Lower = more sensitive (captures quieter speech but also more noise)
// Range: 0.02-0.08 recommended, default 0.03
const NOISE_GATE_THRESHOLD =
  parseFloat(import.meta.env.VITE_NOISE_GATE_THRESHOLD as string) || 0.03;

// Pre-onset buffering: Number of chunks to keep before threshold triggers
// Each chunk is ~256ms at 4096 samples @ 16kHz, so 2 chunks ≈ 512ms
// This captures word onsets (especially soft consonants like /h/, /w/, /m/)
const PRE_ONSET_CHUNKS = 2;

// Post-offset trailing: Continue sending audio for N chunks after level drops below threshold.
// This captures word-final soft consonants (/t/, /p/, /k/) that decay quickly.
// 2 chunks ≈ 512ms of trailing audio.
const POST_OFFSET_CHUNKS = 2;

function downsampleBuffer(buffer: Float32Array, sampleRate: number, targetRate: number) {
  if (targetRate === sampleRate) {
    return buffer;
  }
  const sampleRateRatio = sampleRate / targetRate;
  const newLength = Math.round(buffer.length / sampleRateRatio);
  const result = new Float32Array(newLength);
  let offsetResult = 0;
  let offsetBuffer = 0;

  while (offsetResult < result.length) {
    const nextOffsetBuffer = Math.round((offsetResult + 1) * sampleRateRatio);
    let accum = 0;
    let count = 0;
    for (let i = offsetBuffer; i < nextOffsetBuffer && i < buffer.length; i += 1) {
      accum += buffer[i];
      count += 1;
    }
    result[offsetResult] = accum / count;
    offsetResult += 1;
    offsetBuffer = nextOffsetBuffer;
  }
  return result;
}

function floatTo16BitPCM(buffer: Float32Array) {
  const output = new DataView(new ArrayBuffer(buffer.length * 2));
  for (let i = 0; i < buffer.length; i += 1) {
    const s = Math.max(-1, Math.min(1, buffer[i]));
    output.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return output.buffer;
}

function arrayBufferToBase64(buffer: ArrayBuffer) {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  for (let i = 0; i < bytes.byteLength; i += 1) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary);
}

function calculateAudioLevel(buffer: Float32Array): number {
  // Calculate RMS (Root Mean Square) of audio samples
  let sum = 0;
  for (let i = 0; i < buffer.length; i++) {
    sum += buffer[i] * buffer[i];
  }
  const rms = Math.sqrt(sum / buffer.length);
  // Normalize to 0-1 range (typical speech is around 0.1-0.3 RMS)
  return Math.min(1, rms * 3);
}

interface UseAudioStreamOptions {
  onChunk: (base64: string) => void;
  /** Bypass noise gate to send ALL audio (needed for OpenAI Realtime VAD) */
  bypassNoiseGate?: boolean;
}

export function useAudioStream({ onChunk, bypassNoiseGate = false }: UseAudioStreamOptions) {
  const audioContextRef = useRef<AudioContext | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const sourceRef = useRef<MediaStreamAudioSourceNode | null>(null);
  const streamRef = useRef<MediaStream | null>(null);

  // Use ref to make bypassNoiseGate reactive within the audio callback
  const bypassNoiseGateRef = useRef(bypassNoiseGate);
  bypassNoiseGateRef.current = bypassNoiseGate;

  // Pre-onset audio buffering: circular buffer to capture word onsets
  // before the noise gate triggers (soft consonants like /h/, /w/, /m/)
  const preOnsetBufferRef = useRef<string[]>([]);
  const lastLevelRef = useRef(0);
  // Post-offset trailing counter: continue sending chunks after level drops
  const postOffsetCounterRef = useRef(0);

  const [audioLevel, setAudioLevel] = useState(0);
  const [isMicActive, setIsMicActive] = useState(false);

  const stop = useCallback(() => {
    processorRef.current?.disconnect();
    sourceRef.current?.disconnect();
    audioContextRef.current?.close();
    streamRef.current?.getTracks().forEach((track) => track.stop());
    processorRef.current = null;
    sourceRef.current = null;
    audioContextRef.current = null;
    streamRef.current = null;
    // Clear pre-onset buffer and post-offset counter
    preOnsetBufferRef.current = [];
    lastLevelRef.current = 0;
    postOffsetCounterRef.current = 0;
    setAudioLevel(0);
    setIsMicActive(false);
  }, []);

  const start = useCallback(async () => {
    if (audioContextRef.current) {
      return;
    }
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const audioContext = new AudioContext({ sampleRate: TARGET_SAMPLE_RATE });
    const source = audioContext.createMediaStreamSource(stream);
    const processor = audioContext.createScriptProcessor(4096, 1, 1);

    processor.onaudioprocess = (event) => {
      const inputBuffer = event.inputBuffer.getChannelData(0);

      // Calculate and update audio level
      const level = calculateAudioLevel(inputBuffer);
      setAudioLevel(level);

      const downsampled = downsampleBuffer(inputBuffer, audioContext.sampleRate, TARGET_SAMPLE_RATE);
      const pcmBuffer = floatTo16BitPCM(downsampled);
      const base64 = arrayBufferToBase64(pcmBuffer);

      // Pre-onset buffering: Always store in circular buffer
      // This captures audio BEFORE the threshold triggers
      preOnsetBufferRef.current.push(base64);
      if (preOnsetBufferRef.current.length > PRE_ONSET_CHUNKS) {
        preOnsetBufferRef.current.shift();
      }

      // Detect threshold crossing: silent -> active
      const wasAboveThreshold = lastLevelRef.current > NOISE_GATE_THRESHOLD;
      const isAboveThreshold = level > NOISE_GATE_THRESHOLD;

      // Noise gate: Only emit chunks if audio level is above threshold.
      // HOWEVER: When bypassNoiseGate is true (realtime mode), send ALL audio.
      // OpenAI's server_vad needs continuous audio to detect silence.
      // Without continuous audio, it never sees "silence" and speech_stopped never fires.
      if (bypassNoiseGateRef.current) {
        // Bypass mode: send everything
        onChunk(base64);
      } else if (!wasAboveThreshold && isAboveThreshold) {
        // Crossing into active: send pre-onset buffer first (captures word onset)
        // This helps capture soft consonants like /h/, /w/, /m/ that start quiet
        for (const chunk of preOnsetBufferRef.current) {
          onChunk(chunk);
        }
        preOnsetBufferRef.current = [];
        onChunk(base64);
        postOffsetCounterRef.current = POST_OFFSET_CHUNKS;
      } else if (isAboveThreshold) {
        // Already active: send current chunk
        onChunk(base64);
        postOffsetCounterRef.current = POST_OFFSET_CHUNKS;
      } else if (postOffsetCounterRef.current > 0) {
        // Post-offset trailing: continue sending for a few chunks after level drops
        // to capture word-final soft consonants (/t/, /p/, /k/)
        onChunk(base64);
        postOffsetCounterRef.current -= 1;
      }

      lastLevelRef.current = level;
    };

    source.connect(processor);
    processor.connect(audioContext.destination);

    audioContextRef.current = audioContext;
    processorRef.current = processor;
    sourceRef.current = source;
    streamRef.current = stream;
    setIsMicActive(true);
  }, [onChunk]);

  return { start, stop, audioLevel, isMicActive };
}
