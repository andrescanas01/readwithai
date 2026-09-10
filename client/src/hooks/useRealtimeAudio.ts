import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Hook for playing PCM16 audio from OpenAI Realtime API.
 *
 * The Realtime API sends audio as base64-encoded PCM16 (16-bit signed, mono, 24kHz).
 * This hook uses the Web Audio API to decode and play these chunks in real-time.
 */
export function useRealtimeAudio() {
  const [isPlaying, setIsPlaying] = useState(false);
  const audioContextRef = useRef<AudioContext | null>(null);
  const nextStartTimeRef = useRef(0);
  const isInitializedRef = useRef(false);
  const pendingChunksRef = useRef<Float32Array[]>([]);
  const isPlayingRef = useRef(false);
  const chunkCountRef = useRef(0);

  // Sample rate for OpenAI Realtime API PCM16 audio
  const SAMPLE_RATE = 24000;

  // Initialize AudioContext (must be done after user interaction)
  const initialize = useCallback(() => {
    if (isInitializedRef.current) return;

    try {
      audioContextRef.current = new AudioContext({ sampleRate: SAMPLE_RATE });
      isInitializedRef.current = true;
    } catch (e) {
      console.error("Failed to initialize AudioContext:", e);
    }
  }, []);

  // Convert PCM16 bytes to Float32 samples
  const pcm16ToFloat32 = useCallback((pcm16: Int16Array): Float32Array => {
    const float32 = new Float32Array(pcm16.length);
    for (let i = 0; i < pcm16.length; i++) {
      // Convert from 16-bit signed to -1.0 to 1.0 range
      float32[i] = pcm16[i] / 32768;
    }
    return float32;
  }, []);

  // Schedule audio buffer for playback
  const scheduleBuffer = useCallback(
    (samples: Float32Array) => {
      const ctx = audioContextRef.current;
      if (!ctx) {
        console.error("[RealtimeAudio] scheduleBuffer: no context");
        return;
      }
      if (ctx.state === "closed") {
        console.error("[RealtimeAudio] scheduleBuffer: context closed");
        return;
      }
      if (ctx.state === "suspended") {
        console.log("[RealtimeAudio] scheduleBuffer: resuming suspended context");
        ctx.resume();
      }

      const buffer = ctx.createBuffer(1, samples.length, SAMPLE_RATE);
      buffer.copyToChannel(samples as unknown as Float32Array<ArrayBuffer>, 0);

      const source = ctx.createBufferSource();
      source.buffer = buffer;
      source.connect(ctx.destination);

      // Schedule playback at the next available time
      const currentTime = ctx.currentTime;
      const startTime = Math.max(currentTime, nextStartTimeRef.current);
      source.start(startTime);

      // Update next start time for seamless playback
      nextStartTimeRef.current = startTime + buffer.duration;
    },
    []
  );

  // Process pending chunks
  const processPendingChunks = useCallback(() => {
    while (pendingChunksRef.current.length > 0) {
      const chunk = pendingChunksRef.current.shift();
      if (chunk) {
        scheduleBuffer(chunk);
      }
    }
  }, [scheduleBuffer]);

  // Play a base64-encoded PCM16 audio chunk
  const playChunk = useCallback(
    (base64Audio: string) => {
      chunkCountRef.current += 1;
      const chunkNum = chunkCountRef.current;
      console.log(`[RealtimeAudio] Chunk #${chunkNum}: ${base64Audio.length} chars, context: ${audioContextRef.current?.state ?? "null"}`);

      // Initialize if needed
      if (!isInitializedRef.current) {
        console.log(`[RealtimeAudio] Chunk #${chunkNum}: Initializing context`);
        initialize();
      }

      const ctx = audioContextRef.current;
      if (!ctx) {
        console.error(`[RealtimeAudio] Chunk #${chunkNum}: NO CONTEXT after init!`);
        return;
      }

      // Resume context if suspended (browser autoplay policy)
      if (ctx.state === "suspended") {
        console.log(`[RealtimeAudio] Chunk #${chunkNum}: Context suspended, resuming...`);
        ctx.resume().then(() => {
          console.log(`[RealtimeAudio] Chunk #${chunkNum}: Context resumed`);
          processPendingChunks();
        });
      }

      try {
        // Decode base64 to bytes
        const binaryString = atob(base64Audio);
        const bytes = new Uint8Array(binaryString.length);
        for (let i = 0; i < binaryString.length; i++) {
          bytes[i] = binaryString.charCodeAt(i);
        }

        // Convert to PCM16 (little-endian)
        const pcm16 = new Int16Array(bytes.buffer);
        const float32 = pcm16ToFloat32(pcm16);

        // If context is suspended, queue for later
        if (ctx.state === "suspended") {
          console.log(`[RealtimeAudio] Chunk #${chunkNum}: Queueing (context suspended)`);
          pendingChunksRef.current.push(float32);
        } else {
          scheduleBuffer(float32);
        }

        // Mark as playing
        if (!isPlayingRef.current) {
          isPlayingRef.current = true;
          setIsPlaying(true);
        }
      } catch (e) {
        console.error(`[RealtimeAudio] Chunk #${chunkNum}: Failed to play:`, e);
      }
    },
    [initialize, pcm16ToFloat32, processPendingChunks, scheduleBuffer]
  );

  // Stop playback and reset
  const stop = useCallback(() => {
    console.warn(`[RealtimeAudio] stop() called after ${chunkCountRef.current} chunks - closing context`);
    const ctx = audioContextRef.current;
    if (ctx && ctx.state !== "closed") {
      // Close and recreate context to stop all scheduled audio
      ctx.close();
      audioContextRef.current = null;
      isInitializedRef.current = false;
    }

    nextStartTimeRef.current = 0;
    pendingChunksRef.current = [];
    chunkCountRef.current = 0;
    isPlayingRef.current = false;
    setIsPlaying(false);
  }, []);

  // Mark playback as ended (called by parent when realtime session ends)
  const markEnded = useCallback(() => {
    console.log(`[RealtimeAudio] markEnded() called after ${chunkCountRef.current} chunks`);
    chunkCountRef.current = 0;
    isPlayingRef.current = false;
    setIsPlaying(false);
  }, []);

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      if (audioContextRef.current && audioContextRef.current.state !== "closed") {
        audioContextRef.current.close();
      }
    };
  }, []);

  return {
    playChunk,
    stop,
    markEnded,
    isPlaying,
    initialize,
  };
}
