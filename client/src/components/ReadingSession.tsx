import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useAudioStream } from "../hooks/useAudioStream";
import { useRealtimeTutor } from "../hooks/useRealtimeTutor";
import { useTutorAudio } from "../hooks/useTutorAudio";
import { useRealtimeAudio } from "../hooks/useRealtimeAudio";
import { useCelebration } from "../hooks/useCelebration";
import { useClientRealtimeTutor, type ToolCallEvent } from "../hooks/useClientRealtimeTutor";
import { BookOpen, ChevronRight, MessageCircle, Mic, Play, RotateCcw, Sparkles, Square, Volume2 } from "lucide-react";
import { userApi, mediaApi, API_BASE_URL } from "../api/client";

interface Story {
  id: string;
  title: string;
}

interface ReadingSessionProps {
  storyId: string;
  setStoryId: (id: string) => void;
  stories: Story[];
}

const DEMO_STORIES: Record<string, string> = {
  flopsy:
    "Once upon a sunny morning, a curious bunny named Flopsy hopped out of her burrow. She loved exploring the garden, sniffing the sweet clover and greeting ladybugs. Today, Flopsy wanted to find the tallest sunflower so she could see the whole meadow.",
  river:
    "Milo skipped stones across the wide, whispering river. Each skipping stone sent ripples that shimmered like tiny stars. When a stone sank, Milo listened to the bubbling water and imagined it cheering him on to try again."
};

export default function ReadingSession({ storyId, setStoryId, stories }: ReadingSessionProps) {
  const [fetchedStoryContent, setFetchedStoryContent] = useState<string | null>(null);
  const [storyTitle, setStoryTitle] = useState<string>("");
  const [isLoadingStory, setIsLoadingStory] = useState(false);

  // Fetch user story content for numeric IDs
  useEffect(() => {
    const isNumericId = /^\d+$/.test(storyId);
    if (isNumericId) {
      setIsLoadingStory(true);
      userApi.getStory(parseInt(storyId, 10))
        .then((data) => {
          setFetchedStoryContent(data.content);
          setStoryTitle(data.title);
        })
        .catch((err) => {
          console.error("Failed to fetch story:", err);
          setFetchedStoryContent(null);
        })
        .finally(() => setIsLoadingStory(false));
    } else {
      setFetchedStoryContent(null);
      setStoryTitle("");
    }
  }, [storyId]);

  // Use fetched content for user stories, or demo stories for hardcoded IDs
  const story = fetchedStoryContent ?? DEMO_STORIES[storyId] ?? DEMO_STORIES.flopsy;
  const currentTitle = storyTitle || stories.find(s => s.id === storyId)?.title || "Reading Session";
  const words = useMemo(() => story.split(/\s+/), [story]);
  const [isRecording, setIsRecording] = useState(false);
  const [isDockCollapsed, setIsDockCollapsed] = useState(false);

  // Story completion and media display state
  const [storyComplete, setStoryComplete] = useState(false);
  const [showCongrats, setShowCongrats] = useState(false);
  const [illustrationUrl, setIllustrationUrl] = useState<string | null>(null);
  const [animationUrl, setAnimationUrl] = useState<string | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [mediaLoading, setMediaLoading] = useState(false);
  const videoRef = useRef<HTMLVideoElement>(null);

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
    commitAudio,
    startRecordingSignal,
    stopRecordingSignal,
    sendTutorPlaybackState,
    tutorMessages,
    tutorActions,
    transcriptionEvents,
    currentIndex,
    isConnected,
    processingState,
    partialTranscript,
    realtimeMode,
    sessionConfig
  } = useRealtimeTutor({ storyId, onRealtimeAudio: handleRealtimeAudio, onRealtimeAudioDone: handleRealtimeAudioDone });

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
    console.log("[ReadingSession] Client-side tool call:", event);
    // Add to tutorActions so the UI renders them the same way
    // This creates a synthetic tutor_action message
    const syntheticAction = {
      type: "tutor_action" as const,
      action: event.name,
      payload: event.args,
      source: "client_realtime",
    };
    // Note: This doesn't update tutorActions directly - need to handle separately
    // For now, handle visual cues directly
    if (event.name === "cue_visual_attention") {
      setVisualCue({
        word: event.args.word as string,
        style: event.args.style as string,
      });
    }
  }, []);

  const handleClientSessionEnd = useCallback((success: boolean, reason: string) => {
    console.log("[ReadingSession] Client-side session ended:", success, reason);
    // Notify the user if word was read correctly
    if (success && reason === "word_correct") {
      playCelebration();
    }
    // Reset visual cue when session ends
    setVisualCue(null);
  }, [playCelebration]);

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
    onToolCall: handleClientToolCall,
    onSessionEnd: handleClientSessionEnd,
  });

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

  // Always send audio to backend so ASR can detect correct words even while
  // tutor is speaking. The risk of echo (ASR picking up tutor's speech from
  // speakers) is low because find_match() only matches the specific expected
  // word, and the tutor rarely says the exact expected word verbatim.
  const gatedSendAudioChunk = useCallback(
    (base64: string) => {
      sendAudioChunk(base64);
    },
    [sendAudioChunk]
  );

  // During realtime mode, bypass noise gate to send continuous audio.
  // OpenAI's server_vad needs continuous audio to detect silence and trigger speech_stopped.
  // For client-side realtime, WebRTC handles audio directly so we don't need to send chunks.
  const { start, stop, audioLevel, isMicActive } = useAudioStream({
    onChunk: gatedSendAudioChunk,
    bypassNoiseGate: realtimeMode.active || isClientRealtimeActive,
  });

  // Visual Cue State
  const [visualCue, setVisualCue] = useState<{ word: string; style: string } | null>(null);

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

  // Fetch media status for story completion
  const fetchMediaStatus = useCallback(async () => {
    setMediaLoading(true);
    try {
      // Page 1 for single-page stories (most stories are single page)
      const status = await mediaApi.getMediaStatus(storyId, 1);
      console.log("[ReadingSession] Media status:", status);

      if (status.illustration_url) {
        setIllustrationUrl(`${API_BASE_URL}${status.illustration_url}`);
      }
      if (status.animation_url) {
        setAnimationUrl(`${API_BASE_URL}${status.animation_url}`);
      }

      // Poll every 2 seconds if media isn't ready yet (generation runs in background)
      const needsPolling =
        status.illustration_status === "generating" || status.animation_status === "generating" ||
        status.illustration_status === "not_started" || status.animation_status === "not_started";
      if (needsPolling) {
        const pollInterval = setInterval(async () => {
          try {
            const pollStatus = await mediaApi.getMediaStatus(storyId, 1);
            if (pollStatus.illustration_url) {
              setIllustrationUrl(`${API_BASE_URL}${pollStatus.illustration_url}`);
            }
            if (pollStatus.animation_url) {
              setAnimationUrl(`${API_BASE_URL}${pollStatus.animation_url}`);
            }
            // Stop polling when both are ready or failed
            if (
              (pollStatus.illustration_status === "completed" || pollStatus.illustration_status === "failed") &&
              (pollStatus.animation_status === "completed" || pollStatus.animation_status === "failed")
            ) {
              clearInterval(pollInterval);
              setMediaLoading(false);
            }
          } catch (err) {
            console.error("Media polling error:", err);
            clearInterval(pollInterval);
            setMediaLoading(false);
          }
        }, 2000);

        // Clean up interval after 60 seconds max
        setTimeout(() => {
          clearInterval(pollInterval);
          setMediaLoading(false);
        }, 60000);
      } else {
        setMediaLoading(false);
      }
    } catch (err) {
      console.error("Failed to fetch media status:", err);
      setMediaLoading(false);
    }
  }, [storyId]);

  // Effect: Detect story completion and fetch media
  useEffect(() => {
    // Story is complete when currentIndex reaches or exceeds total words
    // Also check that recording has started at some point (to avoid triggering on initial load)
    const isComplete = currentIndex >= words.length && words.length > 0;

    if (isComplete && !storyComplete) {
      setStoryComplete(true);
      setShowCongrats(true);
      console.log("[ReadingSession] Story complete! Fetching media...");

      // Auto-hide congrats popup after 3 seconds
      setTimeout(() => setShowCongrats(false), 3000);

      fetchMediaStatus();
    }
  }, [currentIndex, words.length, storyComplete, fetchMediaStatus]);

  // Reset story completion state when story changes
  useEffect(() => {
    setStoryComplete(false);
    setShowCongrats(false);
    setIllustrationUrl(null);
    setAnimationUrl(null);
    setIsPlaying(false);
    setMediaLoading(false);
  }, [storyId]);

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
    if (isRecording) {
      stop();
      setIsRecording(false);
      stopRecordingSignal();
      commitAudio();
      // End any active client-side realtime session
      if (isClientRealtimeActive) {
        endClientRealtimeSession("recording_stopped");
      }
      return;
    }
    // Initialize realtime audio context (requires user interaction)
    initRealtimeAudio();
    await start();
    setIsRecording(true);
    startRecordingSignal();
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
             <p className="placeholder-text">I'm listening! Start reading to begin.</p>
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
    <div className="reading-layout">
      {/* Floating paper scrap decorations */}
      <div className="paper-scrap paper-scrap--1" aria-hidden="true" />
      <div className="paper-scrap paper-scrap--2" aria-hidden="true" />
      <div className="paper-scrap paper-scrap--3" aria-hidden="true" />
      <div className="paper-scrap paper-scrap--4" aria-hidden="true" />

      {/* Top Section: Story Text on Notebook Paper */}
      <section className="story-section">
        <div className="notebook-card">
          <div className="notebook-lines" aria-hidden="true" />
          <p className="story-text">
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
          </p>
        </div>
      </section>

      {/* Congratulations Popup (fixed position) */}
      {showCongrats && (
        <div className="congrats-popup">
          <span>Congratulations! Story Complete!</span>
        </div>
      )}

      {/* Bottom Section: Coach's Corner (Cartoonish Whiteboard) */}
      <section className="coach-section">
        {/* AI-generated cartoon decorations */}
        <img src="/whiteboard/star.png" className="wb-deco wb-deco-star" alt="" aria-hidden="true" draggable={false} />
        <img src="/whiteboard/star.png" className="wb-deco wb-deco-star-sm" alt="" aria-hidden="true" draggable={false} />
        <img src="/whiteboard/tray-items.png" className="wb-deco wb-deco-tray" alt="" aria-hidden="true" draggable={false} />

        {/* White board surface */}
        <div className="whiteboard-surface">
          {/* AI-generated pinned notes decoration */}
          <img src="/whiteboard/pinned-notes.png" className="wb-deco wb-deco-notes" alt="" aria-hidden="true" draggable={false} />

          {storyComplete ? (
            /* Story Complete: Immersive Animation Display */
            <div className="media-display">
              {mediaLoading && !animationUrl && (
                <div className="media-loading">
                  <div className="loading-spinner"></div>
                  <span>Creating your story animation...</span>
                </div>
              )}

              {animationUrl ? (
                <div className={`immersive-video-container ${isPlaying ? 'playing' : ''}`}>
                  <video
                    ref={videoRef}
                    src={animationUrl}
                    poster={illustrationUrl || undefined}
                    className="immersive-video"
                    playsInline
                    onPlay={() => setIsPlaying(true)}
                    onPause={() => setIsPlaying(false)}
                    onEnded={() => {
                      setIsPlaying(false);
                      if (videoRef.current) {
                        videoRef.current.currentTime = 0;
                      }
                    }}
                    onClick={() => {
                      if (videoRef.current) {
                        if (videoRef.current.paused) {
                          videoRef.current.play();
                        } else {
                          videoRef.current.pause();
                        }
                      }
                    }}
                  />
                  <div className="video-edge-blend" />
                </div>
              ) : !mediaLoading ? (
                <div className="media-fallback">
                  <span>Great job finishing the story!</span>
                </div>
              ) : null}
            </div>
          ) : (
            /* Regular Coach's Corner during reading */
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
          )}
        </div>
      </section>

      {/* Bottom Right Controls Dock */}
      <div className={`controls-dock ${isDockCollapsed ? 'collapsed' : ''}`}>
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

                {/* Enhanced Audio Meter with threshold indicator */}
                {isRecording && isMicActive && (
                    <div className="audio-feedback">
                      <div className="audio-meter">
                        {/* Threshold line at ~17% (0.05 RMS * 3 normalization) */}
                        <div className="threshold-line" />
                        <div
                          className={`bar ${audioLevel > 0.17 ? 'good' : 'low'}`}
                          style={{ height: `${audioLevel * 100}%` }}
                        />
                      </div>
                      {/* Volume hint for quiet speakers */}
                      {audioLevel < 0.10 && (
                        <span className="volume-hint">Speak louder!</span>
                      )}
                    </div>
                )}

                {/* Status */}
                <div className="status-indicator">
                    <span className={`dot ${isConnected ? "online" : "offline"}`}></span>
                    <span className="label">{isConnected ? "Online" : "Connecting"}</span>
                </div>

                {/* Realtime Tutoring Status */}
                {sessionConfig.realtimeTutoringEnabled && (
                    <div className="feature-badge realtime-enabled" title="Realtime tutoring will activate when struggling">
                        <MessageCircle size={14} />
                        <span>RT</span>
                    </div>
                )}

                {/* Video Play/Pause Button (shown when story is complete) */}
                {storyComplete && animationUrl && (
                  <button
                    className="video-control-btn"
                    onClick={() => {
                      if (videoRef.current) {
                        if (videoRef.current.paused) {
                          videoRef.current.play();
                        } else {
                          videoRef.current.pause();
                        }
                      }
                    }}
                    title={isPlaying ? "Pause animation" : "Play animation"}
                  >
                    {isPlaying ? <Square size={16} fill="currentColor" /> : <Play size={16} fill="currentColor" />}
                  </button>
                )}

                {/* Debug: Trigger Story Completion */}
                <button
                  className="debug-complete-btn"
                  onClick={() => {
                    setStoryComplete(true);
                    setShowCongrats(true);
                    setTimeout(() => setShowCongrats(false), 3000);
                    fetchMediaStatus();
                  }}
                  title="Debug: Complete Story"
                >
                  🎬
                </button>

                {/* Story Selector */}
                <div className="story-selector">
                    <BookOpen className="icon-small" />
                    {/^\d+$/.test(storyId) ? (
                      // User-generated story - show title directly
                      <span className="story-title-display">{currentTitle}</span>
                    ) : (
                      // Demo story - show dropdown
                      <select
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
                <button 
                    type="button" 
                    onClick={toggleRecording} 
                    className={`action-button ${isRecording ? "stop" : "start"}`}
                >
                {isRecording ? <Square fill="currentColor" size={20} /> : <Mic size={20} />}
                <span>{isRecording ? "Stop Reading" : "Start Reading"}</span>
                </button>
            </>
        )}
      </div>
    </div>
  );
}