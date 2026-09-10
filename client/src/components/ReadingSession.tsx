import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useAudioStream } from "../hooks/useAudioStream";
import { useManualWordAdvance } from "../hooks/useManualWordAdvance";
import { useRealtimeTutor } from "../hooks/useRealtimeTutor";
import { useTutorAudio } from "../hooks/useTutorAudio";
import { useRealtimeAudio } from "../hooks/useRealtimeAudio";
import { useCelebration } from "../hooks/useCelebration";
import {
  useClientRealtimeTutor,
  type ClientRealtimeSessionMetrics,
  type ToolCallEvent,
} from "../hooks/useClientRealtimeTutor";
import { BookOpen, ChevronRight, MessageCircle, Mic, Play, RotateCcw, Sparkles, Square, Volume2 } from "lucide-react";
import { userApi, API_BASE_URL } from "../api/client";
import type { StoryLearningPlan } from "../features/reading/setup";
import { ReadingFinale } from "./ReadingFinale";
import { MicrophoneCheckDialog } from "./MicrophoneCheckDialog";

interface Story {
  id: string;
  title: string;
}

interface ReadingSessionProps {
  storyId: string;
  learnerId?: number;
  setStoryId: (id: string) => void;
  stories: Story[];
}

const DEMO_STORIES: Record<string, string> = {
  flopsy:
    "Once upon a sunny morning, a curious bunny named Flopsy hopped out of her burrow. She loved exploring the garden, sniffing the sweet clover and greeting ladybugs. Today, Flopsy wanted to find the tallest sunflower so she could see the whole meadow.",
  river:
    "Milo skipped stones across the wide, whispering river. Each skipping stone sent ripples that shimmered like tiny stars. When a stone sank, Milo listened to the bubbling water and imagined it cheering him on to try again."
};

export default function ReadingSession({ storyId, learnerId, setStoryId, stories }: ReadingSessionProps) {
  const [storyResult, setStoryResult] = useState<{
    id: string; content?: string; title?: string; error?: string; learningPlan?: StoryLearningPlan | null;
  } | null>(null);
  const [storyLoadAttempt, setStoryLoadAttempt] = useState(0);
  const isNumericId = /^\d+$/.test(storyId);
  const resultForStory = storyResult?.id === storyId ? storyResult : null;
  const isLoadingStory = isNumericId && resultForStory === null;
  const storyError = isNumericId ? resultForStory?.error
    : DEMO_STORIES[storyId] ? null : "This story is not available. Choose another story or go back home.";

  // Fetch user story content for numeric IDs
  useEffect(() => {
    let disposed = false;
    if (isNumericId) {
      userApi.getStory(parseInt(storyId, 10))
        .then((data) => {
          if (!disposed) setStoryResult({ id: storyId, content: data.content, title: data.title, learningPlan: data.learning_plan });
        })
        .catch(() => {
          if (!disposed) setStoryResult({ id: storyId, error: "We couldn't load this story. Try again or go back home." });
        });
    }
    return () => { disposed = true; };
  }, [storyId, isNumericId, storyLoadAttempt]);

  // Use fetched content for user stories, or demo stories for hardcoded IDs
  const story = isNumericId ? resultForStory?.content ?? "" : DEMO_STORIES[storyId] ?? "";
  const currentTitle = resultForStory?.title || stories.find(s => s.id === storyId)?.title || "Reading Session";
  const words = useMemo(() => story.trim().split(/\s+/).filter(Boolean), [story]);
  const [isRecording, setIsRecording] = useState(false);
  const [isDockCollapsed, setIsDockCollapsed] = useState(false);
  const recordingEpochRef = useRef(0);
  const recordingButtonRef = useRef<HTMLButtonElement>(null);
  const [microphoneCheckStory, setMicrophoneCheckStory] = useState<string | null>(null);
  const isCheckingMicrophone = microphoneCheckStory === storyId;
  const wasCheckingMicrophoneRef = useRef(false);
  useEffect(() => {
    if (wasCheckingMicrophoneRef.current && !isCheckingMicrophone) {
      recordingButtonRef.current?.focus({ preventScroll: true });
    }
    wasCheckingMicrophoneRef.current = isCheckingMicrophone;
  }, [isCheckingMicrophone]);

  // Story completion and media display state
  const [completionError, setCompletionError] = useState<string | null>(null);
  const [completionRetry, setCompletionRetry] = useState(0);

  // Realtime API audio playback (for conversational tutoring mode)
  const { playChunk: playRealtimeChunk, isPlaying: isRealtimePlaying, initialize: initRealtimeAudio, markEnded: markRealtimeEnded, stop: stopRealtimeAudio } = useRealtimeAudio();

  const handleRealtimeAudio = useCallback((base64Audio: string) => {
    playRealtimeChunk(base64Audio);
  }, [playRealtimeChunk]);

  // Called when backend signals tutor finished speaking - resume audio capture
  const handleRealtimeAudioDone = useCallback(() => {
    console.log("[ReadingSession] Tutor finished speaking - marking realtime audio ended");
    markRealtimeEnded();
  }, [markRealtimeEnded]);

  const {
    sendAudioChunk,
    advanceCurrentWord,
    isAdvancingManually,
    commitAudio,
    startRecordingSignal,
    stopRecordingSignal,
    sendTutorPlaybackState,
    tutorMessages,
    tutorActions,
    transcriptionEvents,
    currentIndex,
    isConnected,
    connectionState,
    connectionError,
    connectionIssue,
    checkpoint,
    resumedComplete,
    takeOverReading,
    rereadStory,
    retryConnection,
    processingState,
    partialTranscript,
    realtimeMode,
    sessionConfig,
    clientRealtimeStart,
    clientRealtimeInterruptToken,
    clientRealtimeInterruptReason,
    sendClientRealtimeStarted,
    sendClientRealtimeTool,
    sendClientRealtimeEnd,
  } = useRealtimeTutor({ storyId, learnerId, enabled: words.length > 0 && !storyError, expectedStory: story, onRealtimeAudio: handleRealtimeAudio, onRealtimeAudioDone: handleRealtimeAudioDone });
  const storyComplete = learnerId === undefined
    ? words.length > 0 && currentIndex >= words.length
    : checkpoint?.story_id === storyId && checkpoint.complete;
  const attemptId = checkpoint?.attempt_id;

  // Playback state callbacks for response window synchronization
  const handlePlaybackStarted = useCallback(() => {
    sendTutorPlaybackState(true);
  }, [sendTutorPlaybackState]);

  const handlePlaybackEnded = useCallback(() => {
    sendTutorPlaybackState(false);
  }, [sendTutorPlaybackState]);

  const {
    playSequence,
    queueAction,
    stop: stopTutorAudio,
    isSpeaking: isTutorSpeaking,
    currentSegmentIndex
  } = useTutorAudio(handlePlaybackStarted, handlePlaybackEnded);

  const { playCelebration } = useCelebration();

  // Client-side realtime tutor (OpenAI Agents SDK with WebRTC)
  // Used when sessionConfig.realtimeClientSide is true
  const handleClientToolCall = useCallback((event: ToolCallEvent) => {
    // The backend applies the canonical semantic validator and returns an ordinary
    // tutor_action. Never mutate child-visible UI directly from untrusted model args.
    sendClientRealtimeTool(event.name, event.args);
  }, [sendClientRealtimeTool]);

  const handleClientSessionEnd = useCallback((
    success: boolean,
    reason: string,
    successSource: string,
    metrics: ClientRealtimeSessionMetrics,
  ) => {
    sendClientRealtimeEnd(success, reason, successSource, metrics);
    // Notify the user if word was read correctly
    if (success && reason === "word_correct") {
      playCelebration();
    }
    // Reset visual cue when session ends
    setVisualCue(null);
  }, [playCelebration, sendClientRealtimeEnd]);

  const {
    isActive: isClientRealtimeActive,
    isConnecting: isClientRealtimeConnecting,
    isTutorSpeaking: isClientTutorSpeaking,
    currentWord: clientRealtimeWord,
    error: clientRealtimeError,
    startSession: startClientRealtimeSession,
    endSession: endClientRealtimeSession,
    interruptForSuccess: interruptClientRealtimeForSuccess,
  } = useClientRealtimeTutor({
    onSessionStart: sendClientRealtimeStarted,
    onToolCall: handleClientToolCall,
    onSessionEnd: handleClientSessionEnd,
    onSpeakingChange: sendTutorPlaybackState,
  });

  const clientStartKeyRef = useRef("");
  useEffect(() => {
    if (!sessionConfig.realtimeClientSide || !clientRealtimeStart) {
      clientStartKeyRef.current = "";
      return;
    }
    const startKey = `${clientRealtimeStart.wordIndex}:${clientRealtimeStart.attempts}`;
    if (clientStartKeyRef.current === startKey || isClientRealtimeActive || isClientRealtimeConnecting) {
      return;
    }
    clientStartKeyRef.current = startKey;
    void startClientRealtimeSession(clientRealtimeStart);
  }, [
    clientRealtimeStart,
    isClientRealtimeActive,
    isClientRealtimeConnecting,
    sessionConfig.realtimeClientSide,
    startClientRealtimeSession,
  ]);

  const lastClientInterruptRef = useRef(0);
  useEffect(() => {
    if (clientRealtimeInterruptToken === lastClientInterruptRef.current) return;
    lastClientInterruptRef.current = clientRealtimeInterruptToken;
    if (isClientRealtimeActive || isClientRealtimeConnecting) {
      if (clientRealtimeInterruptReason === "asr_detected_correct") {
        interruptClientRealtimeForSuccess();
      } else {
        endClientRealtimeSession(clientRealtimeInterruptReason);
      }
    }
  }, [
    clientRealtimeInterruptToken,
    clientRealtimeInterruptReason,
    endClientRealtimeSession,
    interruptClientRealtimeForSuccess,
    isClientRealtimeActive,
    isClientRealtimeConnecting,
  ]);

  // Combined realtime mode state (either server-side or client-side)
  const isAnyRealtimeActive = realtimeMode.active || isClientRealtimeActive;
  const realtimeWord = realtimeMode.active ? realtimeMode.word : clientRealtimeWord;

  // Track last transcription event index to detect new events
  const lastTranscriptionIndexRef = useRef(-1);

  // Handle correct word detection: stop tutor audio immediately and celebrate
  useEffect(() => {
    const lastEvent = transcriptionEvents[transcriptionEvents.length - 1];
    const currentLength = transcriptionEvents.length;

    // Only process if this is a new event
    if (currentLength > 0 && currentLength !== lastTranscriptionIndexRef.current) {
      lastTranscriptionIndexRef.current = currentLength;

      if (lastEvent?.correct) {
        // CRITICAL: Stop tutor audio immediately so the child isn't waiting
        // for the tutor to finish before the word advances visually
        stopTutorAudio();

        // Play celebration if celebrate flag is true (ASR mode)
        // Realtime mode sends celebrate=false because the tutor's voice provides celebration
        if (lastEvent?.celebrate) {
          playCelebration();
        }
      }
    }
  }, [transcriptionEvents, playCelebration, stopTutorAudio]);

  const [activeAudioActionKey, setActiveAudioActionKey] = useState<string | null>(null);

  const getActionKey = useCallback((actionMsg: any) => {
    const payload = actionMsg?.payload ?? {};
    return `${actionMsg?.action ?? "unknown"}|${JSON.stringify(payload)}`;
  }, []);

  // Prevent tutor audio from getting re-captured by mic while speaking (feedback loop).
  // This now includes both regular tutor audio AND realtime API audio (server or client side).
  const tutorSpeakingRef = useRef(false);
  useEffect(() => {
    tutorSpeakingRef.current = isTutorSpeaking || isRealtimePlaying || isClientTutorSpeaking;
  }, [isTutorSpeaking, isRealtimePlaying, isClientTutorSpeaking]);

  // Clear active karaoke highlight when playback ends.
  useEffect(() => {
    if (!isTutorSpeaking) {
      setActiveAudioActionKey(null);
    }
  }, [isTutorSpeaking]);

  // Pause backend ASR while tutor audio is playing so the tutor can finish
  // a complete thought and speaker echo cannot advance the highlighter.
  const gatedSendAudioChunk = useCallback(
    (base64: string) => {
      if (tutorSpeakingRef.current) {
        return;
      }
      sendAudioChunk(base64);
    },
    [sendAudioChunk]
  );

  // During realtime mode, bypass noise gate to send continuous audio.
  // OpenAI's server_vad needs continuous audio to detect silence and trigger speech_stopped.
  // For client-side realtime, WebRTC handles audio directly so we don't need to send chunks.
  const { start, stop, resetPendingAudio, audioLevel, isMicActive, isStarting = false, inputState, error: microphoneError } = useAudioStream({
    onChunk: gatedSendAudioChunk,
    bypassNoiseGate: realtimeMode.active || isClientRealtimeActive,
    monitorInput: !isAnyRealtimeActive && !isTutorSpeaking && !isRealtimePlaying && !isClientTutorSpeaking,
  });

  // Visual Cue State
  const [visualCue, setVisualCue] = useState<{ word: string; style: string } | null>(null);
  const storyTextRef = useRef<HTMLParagraphElement>(null);
  const canAdvanceWord = isRecording && isConnected && !isLoadingStory
    && !storyComplete && currentIndex < words.length;
  const handleManualAdvance = useCallback(() => {
    if (!canAdvanceWord || !advanceCurrentWord()) return;
    resetPendingAudio();
    stopTutorAudio();
    stopRealtimeAudio();
    if (isClientRealtimeActive || isClientRealtimeConnecting) {
      endClientRealtimeSession("manual");
    }
    sendTutorPlaybackState(false);
    setVisualCue(null);
    setActiveAudioActionKey(null);
    storyTextRef.current?.focus({ preventScroll: true });
  }, [
    canAdvanceWord, advanceCurrentWord, resetPendingAudio, stopTutorAudio,
    stopRealtimeAudio, isClientRealtimeActive, isClientRealtimeConnecting,
    endClientRealtimeSession, sendTutorPlaybackState,
  ]);
  useManualWordAdvance(canAdvanceWord, handleManualAdvance);

  useEffect(() => {
    setIsRecording(false);
    return () => {
      recordingEpochRef.current += 1;
      stop();
      stopTutorAudio();
      stopRealtimeAudio();
      endClientRealtimeSession("new_session");
    };
  }, [storyId, stop, stopTutorAudio, stopRealtimeAudio, endClientRealtimeSession]);

  useEffect(() => {
    if ((!isConnected && (isRecording || isStarting)) || (isRecording && !isMicActive)) {
      recordingEpochRef.current += 1;
      stop();
      stopTutorAudio();
      stopRealtimeAudio();
      stopRecordingSignal();
      sendTutorPlaybackState(false);
      endClientRealtimeSession("connection_lost");
      setIsRecording(false);
    }
  }, [isConnected, isRecording, isStarting, isMicActive, stop, stopTutorAudio, stopRealtimeAudio, stopRecordingSignal, sendTutorPlaybackState, endClientRealtimeSession]);

  // Effect: Handle incoming tutor actions
  useEffect(() => {
    if (tutorActions.length > 0) {
      const lastAction = tutorActions[tutorActions.length - 1];
      if (lastAction.action === "cue_visual_attention") {
        setVisualCue({
          word: lastAction.payload.word,
          style: lastAction.payload.style
        });
      } else {
        // Clear visual cue if a different action comes in (like a verbal prompt)
        // or keep it? Maybe keep it.
        // But if we move to next word, we definitely clear it.
      }
    }
  }, [tutorActions]);

  // Effect: Auto-play tutor audio on new action (karaoke sync driven by audio clip boundaries).
  // Uses queueAction to prevent audio overlap - new actions wait for previous audio to complete.
  // NOTE: Realtime source tool calls do NOT have audio in payload - the Realtime API handles voice.
  const lastPlayedRef = useRef<string>("");
  useEffect(() => {
    if (tutorActions.length === 0) {
      return;
    }
    const lastAction = tutorActions[tutorActions.length - 1] as any;
    const payload = lastAction?.payload ?? {};
    const audio = payload?.audio;
    const key = getActionKey(lastAction);
    if (key === lastPlayedRef.current) {
      return;
    }
    lastPlayedRef.current = key;

    // Skip audio queueing for realtime source - voice comes from Realtime API stream
    const isRealtimeSource = lastAction?.source === "realtime";
    if (isRealtimeSource) {
      // Realtime API handles voice - just render the visual (already happens)
      return;
    }

    if (audio?.autoplay) {
      setActiveAudioActionKey(key);
      // Use queueAction instead of playSequence to prevent audio overlap
      // Actions will play sequentially, waiting for previous audio to complete
      queueAction(audio, key);
    }
  }, [getActionKey, queueAction, tutorActions]);

  // Effect: Clear visual cue when moving to next word
  useEffect(() => {
    setVisualCue(null);
  }, [currentIndex]);

  useEffect(() => {
    if (!storyComplete) return;
    recordingEpochRef.current += 1;
    stop();
    stopTutorAudio();
    stopRealtimeAudio();
    stopRecordingSignal();
    sendTutorPlaybackState(false);
    endClientRealtimeSession("story_complete");
    setIsRecording(false);
  }, [storyComplete, stop, stopTutorAudio, stopRealtimeAudio, stopRecordingSignal, sendTutorPlaybackState, endClientRealtimeSession]);

  useEffect(() => {
    let disposed = false;
    setCompletionError(null);
    if (storyComplete && isNumericId && attemptId) {
      userApi.completeStory(Number(storyId), [], attemptId).catch(() => {
        if (!disposed) setCompletionError("Your reading is saved, but the completion summary couldn't refresh.");
      });
    }
    return () => { disposed = true; };
  }, [storyComplete, isNumericId, storyId, attemptId, completionRetry]);

  // Effect: Clean up when realtime tutoring session ends (server-side or client-side)
  const prevRealtimeModeRef = useRef(isAnyRealtimeActive);
  useEffect(() => {
    // If we just transitioned from active to inactive, clean up
    if (prevRealtimeModeRef.current && !isAnyRealtimeActive) {
      setVisualCue(null);
      // STOP any playing audio immediately when session ends
      // This prevents tutor audio from continuing after child succeeds
      stopRealtimeAudio();
      console.log("[ReadingSession] Realtime mode ended - stopped audio playback");
    }
    prevRealtimeModeRef.current = isAnyRealtimeActive;
  }, [isAnyRealtimeActive, stopRealtimeAudio]);

  // Auto-scroll to current word
  const currentWordRef = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (currentWordRef.current) {
      currentWordRef.current.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [currentIndex]);

  useEffect(() => {
    if (!isRecording) {
      return;
    }
    const timer = setInterval(() => {
      commitAudio();
    }, 4000);
    return () => clearInterval(timer);
  }, [commitAudio, isRecording]);

  const toggleRecording = async () => {
    if (isRecording || isStarting) {
      recordingEpochRef.current += 1;
      stop();
      stopTutorAudio();
      stopRealtimeAudio();
      sendTutorPlaybackState(false);
      setIsRecording(false);
      stopRecordingSignal();
      // End any active client-side realtime session
      if (isClientRealtimeActive || isClientRealtimeConnecting) {
        endClientRealtimeSession("recording_stopped");
      }
      return;
    }
    if (isCheckingMicrophone || !isConnected || isLoadingStory || storyError || storyComplete) return;
    const epoch = ++recordingEpochRef.current;
    // Initialize realtime audio context (requires user interaction)
    initRealtimeAudio();
    const started = await start();
    if (recordingEpochRef.current !== epoch) return;
    if (started === false) {
      stopRealtimeAudio();
      return;
    }
    setIsRecording(true);
    startRecordingSignal();
    storyTextRef.current?.focus({ preventScroll: true });
  };

  const openMicrophoneCheck = () => {
    recordingEpochRef.current += 1;
    stop();
    stopTutorAudio();
    stopRealtimeAudio();
    sendTutorPlaybackState(false);
    if (isRecording) stopRecordingSignal();
    endClientRealtimeSession("microphone_check");
    setIsRecording(false);
    setMicrophoneCheckStory(storyId);
  };

  /**
   * Checks if an action has valid content that should be rendered.
   * Used to filter out actions with empty or invalid payloads before rendering.
   */
  const hasValidActionContent = (msg: any): boolean => {
    const p = msg.payload || {};

    // Empty payload = no content
    if (!p || Object.keys(p).length === 0) {
      return false;
    }

    // Check action-specific requirements
    switch (msg.action) {
      case "cue_visual_attention":
        // Only render if display_word_large is true
        return !!p.display_word_large;
      case "prompt_phonetic_sound":
        // Require grapheme to be present and non-empty
        return !!(p.grapheme && p.grapheme.length > 0);
      case "model_blending_assist": {
        // Need at least 2 segments for meaningful blending
        const segs = p.segments ?? p.syllables ?? [];
        return segs.length >= 2;
      }
      case "routine_orthographic_mapping":
        // Require word and some mapping info
        return !!(p.word && (p.sounds_count || p.tricky_part));
      case "supply_word_model":
        // Require word to be present
        return !!(p.word);
      default:
        // For unknown actions, require a message or audio
        return !!(p.message || p.audio?.sequence?.length > 0);
    }
  };

  // Only count actions that have valid, renderable content
  const validActions = tutorActions.filter(hasValidActionContent);
  const hasTutorContent = validActions.length > 0 || tutorMessages.length > 0;

  const renderTutorContent = () => {
    // Prioritize Tutor Actions if available
    const relevantActions = tutorActions.slice(-3).reverse(); // Show last 3
    
    if (!hasTutorContent) {
        return (
          <div className="empty-state">
             <div className="mascot-placeholder">🦊</div>
             <p className="placeholder-text" role="status">
               {storyError ? "Choose a story from home, or try loading this one again."
                 : isLoadingStory ? "Loading your story…"
                 : microphoneError ? "Let's get your microphone ready."
                 : isStarting ? "Choose Allow when your browser asks to use the microphone."
                 : !isConnected ? "Waiting for the reading connection."
                 : isRecording ? "I'm listening. It's your turn to read."
                 : "Ready when you are. Choose Start Reading."}
             </p>
          </div>
        );
    }

    return (
        <ul className="tutor-feed">
            {/* Filter out invalid/empty actions, then deduplicate by action type + payload */}
            {relevantActions
              .filter(hasValidActionContent)
              .filter((action, index, self) =>
                index === self.findIndex((t) => (
                    t.action === action.action &&
                    JSON.stringify(t.payload) === JSON.stringify(action.payload)
                ))
              )
              .map((msg, index) => (
                <li key={`action-${index}`} className={`helper-card ${msg.action}`}>
                    {renderActionPayload(msg)}
                </li>
              ))}
            {tutorMessages.map((msg, index) => (
                <li key={`msg-${index}`} className={`helper-card ${msg.helperType}`}>
                    <div className="card-icon">
                       <Sparkles size={20} />
                    </div>
                    <div className="card-content">
                       {msg.message}
                    </div>
                </li>
            ))}
        </ul>
    );
  };

  const renderActionPayload = (msg: any) => {
      const p = msg.payload || {};

      // Skip rendering if payload is empty or has no meaningful content
      if (!p || (Object.keys(p).length === 0)) {
        return null;
      }

      if (msg.action === "cue_visual_attention") {
          if (p.display_word_large) {
              return (
                  <div className="visual-cue-card">
                      <div className="large-word">{p.word}</div>
                  </div>
              );
          }
          return null; // Invisible cue
      }
      if (msg.action === "prompt_phonetic_sound") {
          // Skip if missing required visual fields (empty payloads from API failures)
          // Require grapheme to be present and non-empty for a meaningful visual
          if (!p.grapheme || p.grapheme.length === 0) {
            return null;
          }
          return (
              <div className="pedagogical-card">
                  <div className="card-header">
                      <Volume2 size={18} />
                      <strong>Phonics Tip</strong>
                  </div>
                  <p>{p.message || p.say_this}</p>
                  {(p.grapheme || p.sound_label) && (
                    <div className="phonics-visual">
                        <span className="grapheme">{p.grapheme}</span> ➡️ <span className="phoneme">{p.sound_label}</span>
                    </div>
                  )}
                  {p.audio?.sequence?.length > 0 && (
                      <button
                        type="button"
                        className="tutor-audio-replay"
                        onClick={() => void playSequence(p.audio)}
                        title="Hear that again"
                      >
                        <RotateCcw size={16} /> Hear again
                      </button>
                  )}
              </div>
          );
      }
      if (msg.action === "model_blending_assist") {
          const segs: string[] = p.segments ?? p.syllables ?? [];
          // Skip if not enough segments for meaningful blending (need at least 2)
          // A single segment isn't useful for teaching blending
          if (segs.length < 2) {
            return null;
          }
          const isActive = activeAudioActionKey === getActionKey(msg);
          return (
              <div className="pedagogical-card">
                  <div className="card-header">
                       <Sparkles size={18} />
                       <strong>Sound It Out</strong>
                  </div>
                  <div className="blending-visual elkonin">
                      <div className="elkonin-word" aria-label={`Word: ${p.word}`}>
                        {segs.map((s: string, i: number) => (
                          <span
                            key={i}
                            className={`elkonin-seg ${isActive && i === currentSegmentIndex ? "active" : ""}`}
                          >
                            {s}
                          </span>
                        ))}
                      </div>
                      <div className="elkonin-dots" aria-hidden="true">
                        {segs.map((_: string, i: number) => (
                          <span key={i} className={`dot ${isActive && i === currentSegmentIndex ? "active" : ""}`} />
                        ))}
                      </div>
                      <div className="elkonin-arrow">➡️ <span className="elkonin-final">{p.word}</span></div>
                  </div>
                  {p.audio?.sequence?.length > 0 && (
                      <button
                        type="button"
                        className="tutor-audio-replay"
                        onClick={() => {
                          setActiveAudioActionKey(getActionKey(msg));
                          void playSequence(p.audio);
                        }}
                        title="Hear that again"
                      >
                        <RotateCcw size={16} /> Hear again
                      </button>
                  )}
              </div>
          );
      }
      if (msg.action === "routine_orthographic_mapping") {
          return (
              <div className="pedagogical-card">
                  <div className="card-header">
                      <BookOpen size={18} />
                      <strong>Word Mapping</strong>
                  </div>
                  <p>{p.message}</p>
                  <div className="mapping-visual">
                      Word: {p.word} | Sounds: {p.sounds_count} | Tricky: <span className="tricky">{p.tricky_part}</span>
                  </div>
              </div>
          );
      }
       if (msg.action === "supply_word_model") {
          return (
              <div className="pedagogical-card">
                  <div className="card-header">
                       <Volume2 size={18} />
                       <strong>Read With Me</strong>
                  </div>
                  <div className="word-model">"{p.word}"</div>
                  <small>{p.message}</small>
                  {p.audio?.sequence?.length > 0 && (
                      <button
                        type="button"
                        className="tutor-audio-replay"
                        onClick={() => void playSequence(p.audio)}
                        title="Hear that again"
                      >
                        <RotateCcw size={16} /> Hear again
                      </button>
                  )}
              </div>
          );
      }
      
      // Default fallback
      return (
        <div className="pedagogical-card">
          <p>{p.message || "Listen to the tutor..."}</p>
          {p.audio?.sequence?.length > 0 && (
            <button
              type="button"
              className="tutor-audio-replay"
              onClick={() => void playSequence(p.audio)}
              title="Hear that again"
            >
              <RotateCcw size={16} /> Hear again
            </button>
          )}
        </div>
      );
  };

  return (
    <div className={`reading-layout ${storyComplete ? "reading-layout-complete" : ""}`}>
      {/* Floating paper scrap decorations */}
      {!storyComplete && <><div className="paper-scrap paper-scrap--1" aria-hidden="true" />
      <div className="paper-scrap paper-scrap--2" aria-hidden="true" />
      <div className="paper-scrap paper-scrap--3" aria-hidden="true" />
      <div className="paper-scrap paper-scrap--4" aria-hidden="true" /></>}

      <div className="reading-status-area">
        <a href="/home" className="reading-home-link">Back to home</a>
        {!storyComplete && resultForStory?.learningPlan && <div className="reading-plan-note">
          <p>Practice words: {resultForStory.learningPlan.plan.target_words.join(", ")}</p>
          {resultForStory.learningPlan.content_source === "fallback" && <p>The new story wasn't ready, so here is a short practice for the same focus.</p>}
          <details><summary>Parent practice note</summary>
            <p>This local practice sequence is awaiting educator review. It is not a reading-level test.</p>
            <p>Support words an adult can introduce: {resultForStory.learningPlan.plan.support_words.join(", ")}. They have not been added to your child's known words.</p>
          </details>
        </div>}
        {learnerId !== undefined && !storyError && !storyComplete && <p className="reading-save-status" role="status">
          {connectionIssue === "save_failed" ? "Latest step not confirmed saved"
            : !isConnected && !storyComplete ? "Checking your saved place…"
            : isAdvancingManually ? "Saving your place…"
            : checkpoint?.started ? `Saved · ${checkpoint.current_index} of ${checkpoint.word_count} words moved through`
            : "Your place will save as you read"}
        </p>}
        {isLoadingStory && <p role="status">Loading your story…</p>}
        {storyError && <div className="reading-notice" role="alert">
          <p>{storyError}</p>
          <button type="button" onClick={() => { setStoryResult(null); setStoryLoadAttempt(value => value + 1); }}>Retry story</button>
        </div>}
        {microphoneError && <p className="reading-notice" role="alert">{microphoneError}</p>}
        {isRecording && inputState === "quiet" && <div className="microphone-input-notice">
          <p role="status">Taking a moment is okay. If you’re speaking and nothing moves, you can check the microphone.</p>
          <button type="button" onClick={openMicrophoneCheck}>Pause and check microphone</button>
        </div>}
        {connectionError && !storyError && <div className="reading-notice" role="status">
          <p>{storyComplete && connectionIssue === null
            ? isConnected ? "Your reading is saved. The connection is ready for another reading."
              : connectionState === "failed" ? "Your reading is saved. Reconnect when you're ready to read again."
                : "Your reading is saved. Reconnecting for your next reading."
            : connectionError}</p>
          {connectionState === "failed" && (
            ["session_in_use", "attempt_replaced", "attempt_unavailable"].includes(connectionIssue ?? "")
              ? <button type="button" onClick={takeOverReading}>Continue here</button>
              : connectionIssue === "story_changed"
                ? <button type="button" onClick={() => {
                    setStoryResult(null); setStoryLoadAttempt(value => value + 1); rereadStory();
                  }}>Start updated story</button>
                : <button type="button" onClick={retryConnection}>Retry connection</button>
          )}
        </div>}
        {completionError && <div className="reading-notice" role="alert">
          <p>{completionError}</p>
          <button type="button" onClick={() => setCompletionRetry(value => value + 1)}>Retry summary</button>
        </div>}
        {storyComplete && <div className="reading-finish-actions">
          <div><h1 tabIndex={-1}>The end.</h1><p className="finale-story-title">{currentTitle}</p></div>
          {learnerId !== undefined && <a className="finale-parent-anchor" href="#parent-summary-heading">For parents ↓</a>}
        </div>}
      </div>

      {/* Top Section: Story Text on Notebook Paper */}
      {!storyComplete && <section className="story-section">
        <div className="notebook-card">
          <div className="notebook-lines" aria-hidden="true" />
          {storyError ? <div className="story-unavailable">
            <h2>No story to read yet</h2>
            <p>You can retry above, or go home and choose another story.</p>
          </div> : <p className="story-text" ref={storyTextRef} tabIndex={0} aria-label={currentTitle}
            aria-keyshortcuts={canAdvanceWord ? "Space ArrowRight" : undefined}>
              {words.map((word, index) => {
                  const isCurrent = index === currentIndex;
                  const cleanWord = word.toLowerCase().replace(/[.,!?;:"']/g, '');
                  const cleanCue = visualCue ? visualCue.word.toLowerCase().replace(/[.,!?;:"']/g, '') : "";
                  const isTargeted = visualCue && cleanWord === cleanCue && isCurrent;
                  const cueClass = isTargeted ? `visual-cue-${visualCue.style}` : "";

                  return (
                      <span
                          key={`${word}-${index}`}
                          ref={isCurrent ? currentWordRef : null}
                          className={`${isCurrent ? "highlight" : ""} ${cueClass}`}
                      >
                          {word + " "}
                      </span>
                  );
              })}
          </p>}
        </div>
      </section>}

      {/* Bottom Section: Coach's Corner (Cartoonish Whiteboard) */}
      {!storyComplete && <section className={`coach-section ${!hasTutorContent && !isAnyRealtimeActive ? "coach-section-idle" : ""}`} aria-label="Reading coach">
        {/* AI-generated cartoon decorations */}
        <img src="/whiteboard/star.png" className="wb-deco wb-deco-star" alt="" aria-hidden="true" draggable={false} />
        <img src="/whiteboard/star.png" className="wb-deco wb-deco-star-sm" alt="" aria-hidden="true" draggable={false} />
        <img src="/whiteboard/star.png" className="wb-deco wb-deco-star-sm-2" alt="" aria-hidden="true" draggable={false} />
        <img src="/whiteboard/tray-items.png" className="wb-deco wb-deco-tray" alt="" aria-hidden="true" draggable={false} />

        {/* White board surface */}
        <div className="whiteboard-surface">
          {/* AI-generated pinned notes decoration */}
          {!storyComplete && <img src="/whiteboard/pinned-notes.png" className="wb-deco wb-deco-notes" alt="" aria-hidden="true" draggable={false} />}

          {/* Regular Coach's Corner during reading */}
            <>
              {/* Realtime Mode Indicator */}
              {isAnyRealtimeActive && (
                <div className="realtime-mode-indicator">
                  <MessageCircle size={20} className="pulse-icon" />
                  <span>Tutoring Mode: Let's work on "{realtimeWord}"</span>
                </div>
              )}

              {!hasTutorContent && !isAnyRealtimeActive && (
                <div className="coach-header">
                  <h3>Coach's Corner</h3>
                </div>
              )}
              <div className="coach-content">
                {renderTutorContent()}
              </div>

              {transcriptionEvents.length > 0 && (
                <div className="attempts-dock">
                  {transcriptionEvents.slice(-3).map((event, index) => (
                    <span key={`${event.word}-${index}`} className={`attempt-pill ${event.correct ? "correct" : "incorrect"}`}>
                      {event.word} {event.correct ? "✅" : "❌"}
                    </span>
                  ))}
                </div>
              )}
            </>
        </div>
      </section>}

      {storyComplete && <ReadingFinale key={`${storyId}:${attemptId ?? "sample"}`} storyId={storyId} title={currentTitle}
        story={story} attemptId={learnerId !== undefined ? attemptId : undefined} justFinished={!resumedComplete}
        savedProgress={checkpoint?.started ? `Saved · ${checkpoint.current_index} of ${checkpoint.word_count} words moved through` : undefined}
        onReadAgain={learnerId !== undefined ? rereadStory : undefined} canReadAgain={isConnected} />}

      {/* Bottom Right Controls Dock */}
      {!storyComplete && <div className={`controls-dock ${isDockCollapsed ? 'collapsed' : ''}`}>
        {isDockCollapsed ? (
            <button 
                className="dock-toggle-btn collapsed" 
                onClick={() => setIsDockCollapsed(false)}
                title="Expand controls"
            >
                <span className={`dot ${isConnected ? "online" : "offline"}`}></span>
            </button>
        ) : (
            <>
                <button 
                    className="dock-toggle-btn" 
                    onClick={() => setIsDockCollapsed(true)}
                    title="Minimize controls"
                >
                    <ChevronRight size={20} />
                </button>

                {/* Input activity is device feedback, not a reading assessment. */}
                {isRecording && isMicActive && (
                    <div className="audio-feedback">
                      <div className="audio-meter" role="meter" aria-label="Microphone input level"
                        aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(audioLevel * 100)}>
                        <div
                          className="bar"
                          style={{ height: `${audioLevel * 100}%` }}
                        />
                      </div>
                    </div>
                )}

                {/* Status */}
                <div className="status-indicator">
                    <span className={`dot ${isConnected ? "online" : "offline"}`}></span>
                    <span className="label">{storyError ? "Story unavailable" : isLoadingStory ? "Loading story" : isConnected ? "Ready" : connectionState === "failed" ? "Connection lost" : "Connecting"}</span>
                </div>

                {/* Story Selector */}
                <div className="story-selector">
                    <BookOpen className="icon-small" />
                    {/^\d+$/.test(storyId) ? (
                      // User-generated story - show title directly
                      <span className="story-title-display">{currentTitle}</span>
                    ) : (
                      // Demo story - show dropdown
                      <select
                      aria-label="Choose a story"
                      value={storyId}
                      onChange={(e) => setStoryId(e.target.value)}
                      className="story-select"
                      >
                      {stories.map((s) => (
                          <option key={s.id} value={s.id}>{s.title}</option>
                      ))}
                      </select>
                    )}
                </div>

                {/* Main Action Button */}
                <button type="button" className="microphone-check-link" onClick={openMicrophoneCheck}>
                  Check microphone
                </button>
                <button 
                    ref={recordingButtonRef}
                    type="button" 
                    onClick={toggleRecording} 
                    className={`action-button ${isRecording ? "stop" : "start"}`}
                    disabled={isCheckingMicrophone || (!isStarting && !isRecording && (!isConnected || isLoadingStory || !!storyError || storyComplete))}
                    aria-label={isStarting ? "Cancel microphone request" : isRecording ? "Stop Reading" : "Start Reading"}
                >
                {isRecording ? <Square fill="currentColor" size={20} /> : <Mic size={20} />}
                <span>{isStarting ? "Cancel microphone request" : isRecording ? "Stop Reading" : "Start Reading"}</span>
                </button>
            </>
        )}
      </div>}
      {isCheckingMicrophone && !storyComplete && <MicrophoneCheckDialog onClose={() => setMicrophoneCheckStory(null)} />}
    </div>
  );
}
