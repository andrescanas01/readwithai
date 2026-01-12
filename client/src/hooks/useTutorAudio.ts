import { useCallback, useEffect, useRef, useState } from "react";

export type TutorAudioSequenceItem = {
  kind?: string;
  text?: string;
  audio_base64: string;
  segment_index?: number;
  // Back-compat: tolerate camelCase or string indices from older payloads.
  segmentIndex?: number;
};

export type TutorAudioPayload = {
  format?: "mp3" | string;
  sequence?: TutorAudioSequenceItem[];
  autoplay?: boolean;
};

// Queued action with metadata
type QueuedAction = {
  payload: TutorAudioPayload;
  actionKey: string;
};

function base64ToDataUrl(base64: string, format: string) {
  const safeFormat = format || "mp3";
  return `data:audio/${safeFormat};base64,${base64}`;
}

/**
 * Hook for managing tutor audio playback with queue support.
 *
 * Key features:
 * - Queue-based: Actions wait for previous audio to complete (no overlap)
 * - Callbacks for playback state changes (for backend synchronization)
 * - Manual replay via playSequence (clears queue and plays immediately)
 */
export function useTutorAudio(
  onPlaybackStarted?: () => void,
  onPlaybackEnded?: () => void
) {
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [currentSegmentIndex, setCurrentSegmentIndex] = useState<number | null>(null);
  const [isQueueProcessing, setIsQueueProcessing] = useState(false);

  // Action queue - holds actions waiting to be played
  const actionQueueRef = useRef<QueuedAction[]>([]);
  // Current playback queue (sequence items for current action)
  const currentSequenceRef = useRef<TutorAudioSequenceItem[]>([]);
  const audioElRef = useRef<HTMLAudioElement | null>(null);
  const playTokenRef = useRef(0);
  const isProcessingRef = useRef(false);
  const formatRef = useRef("mp3");

  // Stop all playback immediately (for urgent interruptions only)
  const stop = useCallback(() => {
    playTokenRef.current += 1;
    actionQueueRef.current = [];
    currentSequenceRef.current = [];
    setCurrentSegmentIndex(null);
    setIsSpeaking(false);
    setIsQueueProcessing(false);
    isProcessingRef.current = false;
    if (audioElRef.current) {
      audioElRef.current.pause();
      audioElRef.current.src = "";
    }
  }, []);

  // Process the next item in the current sequence
  const playNextInSequence = useCallback(
    async (myToken: number) => {
      if (playTokenRef.current !== myToken) {
        return; // superseded / stopped
      }

      const next = currentSequenceRef.current.shift();
      if (!next) {
        // Current action's sequence is done
        setCurrentSegmentIndex(null);

        // Notify playback ended for this action
        onPlaybackEnded?.();

        // Process next action in queue
        processNextAction(myToken);
        return;
      }

      // Karaoke highlight: only highlight when playing a segment clip.
      const rawIndex = (next as any)?.segment_index ?? (next as any)?.segmentIndex;
      const idx =
        typeof rawIndex === "number"
          ? rawIndex
          : typeof rawIndex === "string"
            ? Number(rawIndex)
            : null;
      setCurrentSegmentIndex(typeof idx === "number" && Number.isFinite(idx) ? idx : null);

      const audio = new Audio(base64ToDataUrl(next.audio_base64, formatRef.current));
      audioElRef.current = audio;

      audio.onended = () => {
        void playNextInSequence(myToken);
      };
      audio.onerror = () => {
        // Skip broken clip and continue.
        void playNextInSequence(myToken);
      };

      try {
        await audio.play();
      } catch {
        // Autoplay might be blocked. Continue to next item.
        void playNextInSequence(myToken);
      }
    },
    [onPlaybackEnded]
  );

  // Process the next action in the queue
  const processNextAction = useCallback(
    (myToken: number) => {
      if (playTokenRef.current !== myToken) {
        return;
      }

      const nextAction = actionQueueRef.current.shift();
      if (!nextAction) {
        // Queue empty
        setIsSpeaking(false);
        setIsQueueProcessing(false);
        isProcessingRef.current = false;
        return;
      }

      const sequence = nextAction.payload?.sequence ?? [];
      const format = nextAction.payload?.format ?? "mp3";
      const filtered = sequence.filter((s) => Boolean(s?.audio_base64));

      if (filtered.length === 0) {
        // No audio in this action, move to next
        processNextAction(myToken);
        return;
      }

      currentSequenceRef.current = filtered;
      formatRef.current = format;

      // Notify playback starting
      onPlaybackStarted?.();

      void playNextInSequence(myToken);
    },
    [playNextInSequence, onPlaybackStarted]
  );

  // Queue an action for playback (does NOT interrupt current playback)
  const queueAction = useCallback(
    (payload: TutorAudioPayload | undefined | null, actionKey?: string) => {
      if (!payload?.sequence?.length) {
        return;
      }

      actionQueueRef.current.push({
        payload,
        actionKey: actionKey ?? "",
      });

      // Start processing if not already
      if (!isProcessingRef.current) {
        isProcessingRef.current = true;
        setIsSpeaking(true);
        setIsQueueProcessing(true);
        const myToken = playTokenRef.current;
        processNextAction(myToken);
      }
    },
    [processNextAction]
  );

  // Play immediately, replacing queue (for manual replay button)
  const playSequence = useCallback(
    async (payload: TutorAudioPayload | undefined | null) => {
      // Clear queue and play this immediately
      actionQueueRef.current = [];
      currentSequenceRef.current = [];

      const sequence = payload?.sequence ?? [];
      const format = payload?.format ?? "mp3";

      if (audioElRef.current) {
        audioElRef.current.pause();
        audioElRef.current.src = "";
      }

      const filtered = sequence.filter((s) => Boolean(s?.audio_base64));
      if (filtered.length === 0) {
        return;
      }

      currentSequenceRef.current = filtered;
      formatRef.current = format;
      setIsSpeaking(true);
      isProcessingRef.current = true;
      setIsQueueProcessing(true);

      const myToken = ++playTokenRef.current;

      onPlaybackStarted?.();
      await playNextInSequence(myToken);
    },
    [playNextInSequence, onPlaybackStarted]
  );

  // Cleanup on unmount.
  useEffect(() => stop, [stop]);

  return {
    playSequence,
    queueAction,
    stop,
    isSpeaking,
    isQueueProcessing,
    currentSegmentIndex,
  };
}
