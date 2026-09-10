import { useId } from "react";
import { useAudioStream } from "../hooks/useAudioStream";
const discardCheckAudio = () => undefined;

export function MicrophoneCheck() {
  const titleId = useId();
  const {
    start,
    stop,
    isMicActive,
    isStarting,
    error,
    audioLevel,
    inputState,
  } = useAudioStream({ onChunk: discardCheckAudio });
  return (
    <section className="microphone-check" aria-labelledby={titleId}>
      <h2 id={titleId}>Optional microphone check</h2>
      <p>
        Say anything and watch the meter move. This checks your microphone—not
        your child’s reading. Nothing from this check is uploaded or saved.
      </p>
      <meter
        min={0}
        max={1}
        value={audioLevel}
        aria-label="Microphone input level"
      />
      {error && <p role="alert">{error}</p>}
      <button
        type="button"
        className={`microphone-check-action ${isMicActive || isStarting ? "is-active" : ""}`}
        onClick={() => (isMicActive || isStarting ? stop() : void start())}
      >
        {isStarting
          ? "Cancel microphone request"
          : isMicActive
            ? "Stop microphone check"
            : "Check microphone"}
      </button>
      <p role="status">
        {isStarting
          ? "Choose Allow in your browser's microphone prompt, or cancel this check."
          : !isMicActive
            ? "The microphone is off. You can skip this check."
            : inputState === "sound_detected"
              ? "Sound is reaching the microphone. This does not assess reading."
              : inputState === "quiet"
                ? "No sound detected yet. Try moving closer or checking which microphone your browser is using."
                : "Microphone open. Say something to see the meter move."}
      </p>
    </section>
  );
}
