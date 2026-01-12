import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useAudioStream } from "../hooks/useAudioStream";
import { useRealtimeTutor } from "../hooks/useRealtimeTutor";
import { useTutorAudio } from "../hooks/useTutorAudio";
import { useRealtimeAudio } from "../hooks/useRealtimeAudio";
import { useCelebration } from "../hooks/useCelebration";
import { BookOpen, ChevronRight, MessageCircle, Mic, RotateCcw, Sparkles, Square, Volume2 } from "lucide-react";
import { userApi } from "../api/client";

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

  // Realtime API audio playback (for conversational tutoring mode)
  const { playChunk: playRealtimeChunk, isPlaying: isRealtimePlaying, initialize: initRealtimeAudio, markEnded: markRealtimeEnded } = useRealtimeAudio();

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

  // Track last transcription event index to detect new events
  const lastTranscriptionIndexRef = useRef(-1);

  // Play celebration sound when word is read correctly (ASR mode only)
  useEffect(() => {
    const lastEvent = transcriptionEvents[transcriptionEvents.length - 1];
    const currentLength = transcriptionEvents.length;

    // Only process if this is a new event
    if (currentLength > 0 && currentLength !== lastTranscriptionIndexRef.current) {
      lastTranscriptionIndexRef.current = currentLength;

      // Play celebration if correct word AND celebrate flag is true (ASR mode)
      // Realtime mode sends celebrate=false because the tutor's voice provides celebration
      if (lastEvent?.correct && lastEvent?.celebrate) {
        playCelebration();
      }
    }
  }, [transcriptionEvents, playCelebration]);

  const [activeAudioActionKey, setActiveAudioActionKey] = useState<string | null>(null);

  const getActionKey = useCallback((actionMsg: any) => {
    const payload = actionMsg?.payload ?? {};
    return `${actionMsg?.action ?? "unknown"}|${JSON.stringify(payload)}`;
  }, []);

  // Prevent tutor audio from getting re-captured by mic while speaking (feedback loop).
  // This now includes both regular tutor audio AND realtime API audio.
  const tutorSpeakingRef = useRef(false);
  useEffect(() => {
    tutorSpeakingRef.current = isTutorSpeaking || isRealtimePlaying;
  }, [isTutorSpeaking, isRealtimePlaying]);

  // Clear active karaoke highlight when playback ends.
  useEffect(() => {
    if (!isTutorSpeaking) {
      setActiveAudioActionKey(null);
    }
  }, [isTutorSpeaking]);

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
  const { start, stop, audioLevel, isMicActive } = useAudioStream({
    onChunk: gatedSendAudioChunk,
    bypassNoiseGate: realtimeMode.active,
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

  // Effect: Clear visual cue when realtime tutoring session ends
  const prevRealtimeModeRef = useRef(realtimeMode.active);
  useEffect(() => {
    // If we just transitioned from active to inactive, clear visual cues
    if (prevRealtimeModeRef.current && !realtimeMode.active) {
      setVisualCue(null);
    }
    prevRealtimeModeRef.current = realtimeMode.active;
  }, [realtimeMode.active]);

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
      return;
    }
    // Initialize realtime audio context (requires user interaction)
    initRealtimeAudio();
    await start();
    setIsRecording(true);
    startRecordingSignal();
  };

  const hasTutorContent = tutorActions.length > 0 || tutorMessages.length > 0;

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
            {/* Deduplicate actions by action type + word to avoid stacking identical cues */}
            {relevantActions.filter((action, index, self) => 
                index === self.findIndex((t) => (
                    t.action === action.action && 
                    JSON.stringify(t.payload) === JSON.stringify(action.payload)
                ))
            ).map((msg, index) => (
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
          if (!p.grapheme && !p.sound_label && !p.message) {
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
          // Skip if no segments to display (empty payloads from API failures)
          if (segs.length === 0 && !p.word) {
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
      {/* Top Section: Story Text */}
      <section className="story-section">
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
      </section>

      {/* Bottom Section: Coach's Corner */}
      <section className="coach-section">
        {/* Realtime Mode Indicator */}
        {realtimeMode.active && (
          <div className="realtime-mode-indicator">
            <MessageCircle size={20} className="pulse-icon" />
            <span>Tutoring Mode: Let's work on "{realtimeMode.word}"</span>
          </div>
        )}

        {!hasTutorContent && !realtimeMode.active && (
            <div className="coach-header">
                <h3>Coach's Corner</h3>
            </div>
        )}
        <div className="coach-content">
            {renderTutorContent()}
        </div>

        {/* Optional: Transcript feedback / attempts could go here or be hidden */}
        {transcriptionEvents.length > 0 && (
            <div className="attempts-dock">
                {transcriptionEvents.slice(-3).map((event, index) => (
                    <span key={`${event.word}-${index}`} className={`attempt-pill ${event.correct ? "correct" : "incorrect"}`}>
                    {event.word} {event.correct ? "✅" : "❌"}
                    </span>
                ))}
            </div>
        )}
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

                {/* Audio Meter if active */}
                {isRecording && isMicActive && (
                    <div className="mini-audio-meter">
                    <div className="bar" style={{ height: `${audioLevel * 100}%` }} />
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