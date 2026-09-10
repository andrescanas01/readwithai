import { useEffect, useRef } from "react";
import { MicrophoneCheck } from "./MicrophoneCheck";

export function MicrophoneCheckDialog({ onClose }: { onClose: () => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (!dialogRef.current?.open) dialogRef.current?.showModal();
  }, []);

  return (
    <dialog
      ref={dialogRef}
      className="microphone-check-dialog"
      aria-label="Microphone check"
      onClose={onClose}
    >
      <p className="microphone-check-eyebrow">
        Reading is paused · Your place stays here
      </p>
      <MicrophoneCheck />
      <button
        type="button"
        className="microphone-check-back"
        onClick={() => dialogRef.current?.close()}
      >
        Back to reading
      </button>
    </dialog>
  );
}
