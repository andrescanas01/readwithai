import { useCallback, useRef } from "react";

/**
 * Hook for playing celebration sounds when words are read correctly.
 * Uses Web Audio API to generate pleasant chime sounds without external files.
 */
export function useCelebration() {
  const audioContextRef = useRef<AudioContext | null>(null);

  const getAudioContext = useCallback(() => {
    if (!audioContextRef.current) {
      audioContextRef.current = new AudioContext();
    }
    return audioContextRef.current;
  }, []);

  // Play a pleasant rising chime sound
  const playChime = useCallback((baseFreq: number, duration: number) => {
    const ctx = getAudioContext();
    const now = ctx.currentTime;

    // Create a quick rising arpeggio (happy sound)
    const frequencies = [baseFreq, baseFreq * 1.25, baseFreq * 1.5]; // Major chord

    frequencies.forEach((freq, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();

      osc.type = "sine";
      osc.frequency.value = freq;

      // Quick attack, sustain, decay
      gain.gain.setValueAtTime(0, now + i * 0.05);
      gain.gain.linearRampToValueAtTime(0.06, now + i * 0.05 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.001, now + i * 0.05 + duration);

      osc.connect(gain);
      gain.connect(ctx.destination);

      osc.start(now + i * 0.05);
      osc.stop(now + i * 0.05 + duration);
    });
  }, [getAudioContext]);

  const playCelebration = useCallback(() => {
    // Randomize base frequency slightly for variety
    const baseFrequencies = [523.25, 587.33, 659.25]; // C5, D5, E5
    const baseFreq = baseFrequencies[Math.floor(Math.random() * baseFrequencies.length)];
    playChime(baseFreq, 0.3);
  }, [playChime]);

  return { playCelebration };
}
