import { useCallback, useEffect, useRef, useState } from "react";

const TARGET_SAMPLE_RATE = 16000;
const QUIET_INPUT_MS = 8000;
const AUDIO_INITIALIZATION_MS = 8000;
export type MicrophoneInputState = "waiting" | "sound_detected" | "quiet";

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

function downsampleBuffer(
  buffer: Float32Array,
  sampleRate: number,
  targetRate: number,
) {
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
    for (
      let i = offsetBuffer;
      i < nextOffsetBuffer && i < buffer.length;
      i += 1
    ) {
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
  /** Suspend quiet-input feedback during tutor playback and realtime coaching. */
  monitorInput?: boolean;
}

function microphoneErrorMessage(error: unknown): string {
  const name =
    typeof error === "object" && error !== null && "name" in error
      ? error.name
      : "";
  if (name === "NotAllowedError" || name === "SecurityError") {
    return "Allow microphone permission in your browser's site settings, then try again.";
  }
  if (name === "NotFoundError")
    return "No microphone was found. Connect a microphone, then try again.";
  if (name === "NotReadableError")
    return "The microphone is busy or unavailable. Close other recording apps, then try again.";
  if (name === "TimeoutError")
    return "The microphone took too long to start. Check your device or close other audio apps, then try again.";
  return "We couldn't start the microphone. Check that it is connected and try again.";
}

function closeMicrophoneContext(context: AudioContext | null) {
  if (!context || context.state === "closed") return;
  try {
    void Promise.resolve(context.close()).catch((cause) =>
      console.error("Microphone audio context cleanup failed", cause),
    );
  } catch (cause) {
    console.error("Microphone audio context cleanup failed", cause);
  }
}

export function useAudioStream({
  onChunk,
  bypassNoiseGate = false,
  monitorInput = true,
}: UseAudioStreamOptions) {
  const audioContextRef = useRef<AudioContext | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const sourceRef = useRef<MediaStreamAudioSourceNode | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const lifecycleRef = useRef(0);
  const mountedRef = useRef(true);
  const pendingStartRef = useRef<Promise<boolean> | null>(null);
  const startControllerRef = useRef<AbortController | null>(null);
  const removeListenersRef = useRef<(() => void)[]>([]);
  const captureReadyRef = useRef(false);
  const signalRef = useRef<{ openedAt: number; lastSoundAt: number | null }>({
    openedAt: 0,
    lastSoundAt: null,
  });
  const onChunkRef = useRef(onChunk);
  onChunkRef.current = onChunk;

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
  const [isStarting, setIsStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [inputState, setInputState] = useState<MicrophoneInputState>("waiting");

  const resetPendingAudio = useCallback(() => {
    preOnsetBufferRef.current = [];
    lastLevelRef.current = 0;
    postOffsetCounterRef.current = 0;
  }, []);

  const stop = useCallback(() => {
    lifecycleRef.current += 1;
    captureReadyRef.current = false;
    startControllerRef.current?.abort();
    startControllerRef.current = null;
    pendingStartRef.current = null;
    removeListenersRef.current.forEach((remove) => remove());
    removeListenersRef.current = [];
    if (processorRef.current) processorRef.current.onaudioprocess = null;
    processorRef.current?.disconnect();
    sourceRef.current?.disconnect();
    closeMicrophoneContext(audioContextRef.current);
    streamRef.current?.getTracks().forEach((track) => track.stop());
    processorRef.current = null;
    sourceRef.current = null;
    audioContextRef.current = null;
    streamRef.current = null;
    // Clear pre-onset buffer and post-offset counter
    preOnsetBufferRef.current = [];
    lastLevelRef.current = 0;
    postOffsetCounterRef.current = 0;
    if (mountedRef.current) {
      setAudioLevel(0);
      setIsMicActive(false);
      setIsStarting(false);
      setInputState("waiting");
    }
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      stop();
    };
  }, [stop]);

  useEffect(() => {
    signalRef.current = { openedAt: performance.now(), lastSoundAt: null };
    setInputState("waiting");
    if (!isMicActive || !monitorInput) return;
    const interval = setInterval(() => {
      const { openedAt, lastSoundAt } = signalRef.current;
      setInputState(
        performance.now() - (lastSoundAt ?? openedAt) >= QUIET_INPUT_MS
          ? "quiet"
          : lastSoundAt === null
            ? "waiting"
            : "sound_detected",
      );
    }, 500);
    return () => clearInterval(interval);
  }, [isMicActive, monitorInput]);

  const start = useCallback((): Promise<boolean> => {
    if (!mountedRef.current) return Promise.resolve(false);
    if (pendingStartRef.current) return pendingStartRef.current;
    if (captureReadyRef.current && audioContextRef.current?.state === "running")
      return Promise.resolve(true);
    const lifecycle = ++lifecycleRef.current;
    const controller = new AbortController();
    startControllerRef.current = controller;
    setIsStarting(true);
    setError(null);
    const pending = Promise.resolve().then(async () => {
      let stream: MediaStream | null = null;
      let audioContext: AudioContext | null = null;
      let initializationTimer: ReturnType<typeof setTimeout> | undefined;
      let onAbort: () => void = () => undefined;
      try {
        if (!mountedRef.current || lifecycle !== lifecycleRef.current)
          return false;
        if (!navigator.mediaDevices?.getUserMedia)
          throw new Error("Microphone capture unavailable");
        const canceled = new Promise<never>((_, reject) => {
          onAbort = () => reject(controller.signal.reason);
          controller.signal.addEventListener("abort", onAbort, { once: true });
        });
        const requestedStream = Promise.resolve()
          .then(() => {
            if (controller.signal.aborted) throw controller.signal.reason;
            return navigator.mediaDevices.getUserMedia({ audio: true });
          })
          .then((acquired) => {
            if (
              controller.signal.aborted ||
              !mountedRef.current ||
              lifecycle !== lifecycleRef.current
            ) {
              acquired.getTracks().forEach((track) => track.stop());
              throw new DOMException(
                "Microphone request canceled",
                "AbortError",
              );
            }
            return acquired;
          });
        stream = await Promise.race([requestedStream, canceled]);
        if (!mountedRef.current || lifecycle !== lifecycleRef.current) {
          stream.getTracks().forEach((track) => track.stop());
          return false;
        }
        streamRef.current = stream;
        if (
          !stream.getAudioTracks().some((track) => track.readyState === "live")
        )
          throw new DOMException("No live microphone track", "NotFoundError");
        initializationTimer = setTimeout(
          () =>
            controller.abort(
              new DOMException("Audio initialization expired", "TimeoutError"),
            ),
          AUDIO_INITIALIZATION_MS,
        );
        audioContext = new AudioContext({ sampleRate: TARGET_SAMPLE_RATE });
        audioContextRef.current = audioContext;
        const source = audioContext.createMediaStreamSource(stream);
        sourceRef.current = source;
        const processor = audioContext.createScriptProcessor(4096, 1, 1);
        processorRef.current = processor;

        processor.onaudioprocess = (event) => {
          if (
            lifecycle !== lifecycleRef.current ||
            !mountedRef.current ||
            !captureReadyRef.current
          )
            return;
          const inputBuffer = event.inputBuffer.getChannelData(0);

          // Calculate and update audio level
          const level = calculateAudioLevel(inputBuffer);
          setAudioLevel(level);
          if (level > NOISE_GATE_THRESHOLD)
            signalRef.current.lastSoundAt = performance.now();

          const downsampled = downsampleBuffer(
            inputBuffer,
            audioContext!.sampleRate,
            TARGET_SAMPLE_RATE,
          );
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
            onChunkRef.current(base64);
          } else if (!wasAboveThreshold && isAboveThreshold) {
            // Crossing into active: send pre-onset buffer first (captures word onset)
            // This helps capture soft consonants like /h/, /w/, /m/ that start quiet
            for (const chunk of preOnsetBufferRef.current) {
              onChunkRef.current(chunk);
            }
            preOnsetBufferRef.current = [];
            onChunkRef.current(base64);
            postOffsetCounterRef.current = POST_OFFSET_CHUNKS;
          } else if (isAboveThreshold) {
            // Already active: send current chunk
            onChunkRef.current(base64);
            postOffsetCounterRef.current = POST_OFFSET_CHUNKS;
          } else if (postOffsetCounterRef.current > 0) {
            // Post-offset trailing: continue sending for a few chunks after level drops
            // to capture word-final soft consonants (/t/, /p/, /k/)
            onChunkRef.current(base64);
            postOffsetCounterRef.current -= 1;
          }

          lastLevelRef.current = level;
        };

        source.connect(processor);
        processor.connect(audioContext.destination);

        if (audioContext.state !== "running")
          await Promise.race([audioContext.resume(), canceled]);
        if (!mountedRef.current || lifecycle !== lifecycleRef.current)
          return false;
        if (audioContext.state !== "running")
          throw new DOMException("Audio did not resume", "NotReadableError");
        const failCapture = (message: string) => {
          if (lifecycle !== lifecycleRef.current || !mountedRef.current) return;
          stop();
          setError(message);
        };
        const watch = (
          target: EventTarget,
          type: string,
          listener: () => void,
        ) => {
          target.addEventListener(type, listener);
          removeListenersRef.current.push(() =>
            target.removeEventListener(type, listener),
          );
        };
        for (const track of stream.getAudioTracks()) {
          if (track.readyState !== "live" || track.muted)
            throw new DOMException(
              "Microphone is not available",
              "NotReadableError",
            );
          watch(track, "ended", () =>
            failCapture(
              "The microphone disconnected. Reconnect it, then try again.",
            ),
          );
          watch(track, "mute", () =>
            failCapture(
              "Microphone input was interrupted. Check your device or browser permissions, then try again.",
            ),
          );
        }
        watch(audioContext, "statechange", () => {
          if (audioContext?.state !== "running")
            failCapture(
              "Microphone audio was interrupted. Check your device, then try again when you're ready.",
            );
        });
        captureReadyRef.current = true;
        setIsMicActive(true);
        return true;
      } catch (cause) {
        if (lifecycle === lifecycleRef.current && mountedRef.current) {
          stop();
          setError(microphoneErrorMessage(cause));
        }
        return false;
      } finally {
        clearTimeout(initializationTimer);
        controller.signal.removeEventListener("abort", onAbort);
        if (startControllerRef.current === controller)
          startControllerRef.current = null;
        if (pendingStartRef.current === pending) {
          pendingStartRef.current = null;
          if (mountedRef.current) setIsStarting(false);
        }
      }
    });
    pendingStartRef.current = pending;
    return pending;
  }, [stop]);

  return {
    start,
    stop,
    resetPendingAudio,
    audioLevel,
    isMicActive,
    isStarting,
    inputState,
    error,
  };
}
