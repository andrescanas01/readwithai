import { useEffect, useMemo, useState } from "react";
import { useAudioStream } from "../hooks/useAudioStream";
import { useRealtimeTutor } from "../hooks/useRealtimeTutor";

interface ReadingSessionProps {
  storyId: string;
}

const STORIES: Record<string, string> = {
  flopsy:
    "Once upon a sunny morning, a curious bunny named Flopsy hopped out of her burrow. She loved exploring the garden, sniffing the sweet clover and greeting ladybugs. Today, Flopsy wanted to find the tallest sunflower so she could see the whole meadow.",
  river:
    "Milo skipped stones across the wide, whispering river. Each skipping stone sent ripples that shimmered like tiny stars. When a stone sank, Milo listened to the bubbling water and imagined it cheering him on to try again."
};

export default function ReadingSession({ storyId }: ReadingSessionProps) {
  const story = STORIES[storyId] ?? STORIES.flopsy;
  const words = useMemo(() => story.split(/\s+/), [story]);
  const [isRecording, setIsRecording] = useState(false);
  const {
    sendAudioChunk,
    commitAudio,
    tutorMessages,
    transcriptionEvents,
    currentIndex,
    isConnected,
    processingState,
    partialTranscript
  } = useRealtimeTutor({ storyId });
  const { start, stop, audioLevel, isMicActive } = useAudioStream(sendAudioChunk);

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
      commitAudio();
      return;
    }
    await start();
    setIsRecording(true);
  };

  return (
    <section className="reading-session">
      <div className="session-header">
        <h2>Story time</h2>
        <div className="status-indicators">
          <span className={`status ${isConnected ? "online" : "offline"}`}>
            {isConnected ? "Tutor online" : "Connecting..."}
          </span>
          {isRecording && (
            <span className={`processing-status ${processingState}`}>
              {processingState === "listening" && "🎤 Listening..."}
              {processingState === "processing" && "⚙️ Processing..."}
              {processingState === "transcribing" && "✍️ Transcribing..."}
              {processingState === "idle" && ""}
            </span>
          )}
        </div>
      </div>

      {/* Audio Level Meter */}
      {isRecording && isMicActive && (
        <div className="audio-meter-container">
          <div className="audio-meter-label">Audio level:</div>
          <div className="audio-meter">
            <div className="audio-meter-bar" style={{ width: `${audioLevel * 100}%` }} />
          </div>
        </div>
      )}

      {/* Partial Transcript Preview */}
      {partialTranscript && (
        <div className="transcript-preview">
          <div className="transcript-label">Hearing:</div>
          <div className="transcript-text">{partialTranscript}</div>
        </div>
      )}

      <p className="story-text">
        {words.map((word, index) => (
          <span key={`${word}-${index}`} className={index === currentIndex ? "highlight" : ""}>
            {word + " "}
          </span>
        ))}
      </p>
      <div className="controls">
        <button type="button" onClick={toggleRecording} className={isRecording ? "stop" : "start"}>
          {isRecording ? "Stop reading" : "Start reading"}
        </button>
      </div>
      <section className="coach-feed">
        <h3>Coach corner</h3>
        {tutorMessages.length === 0 ? (
          <p className="placeholder">Hints and celebrations will appear here.</p>
        ) : (
          <ul>
            {tutorMessages.map((msg, index) => (
              <li key={`${msg.helperType}-${index}`} className={`helper ${msg.helperType}`}>
                {msg.message}
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className="transcriptions">
        <h3>Recent attempts</h3>
        <ul>
          {transcriptionEvents.slice(-5).map((event, index) => (
            <li key={`${event.word}-${index}`} className={event.correct ? "correct" : "incorrect"}>
              <strong>{event.word}</strong> → {event.correct ? "✅" : "Let’s try again"}
            </li>
          ))}
        </ul>
      </section>
    </section>
  );
}
