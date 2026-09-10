import { useCallback, useEffect, useRef, useState } from "react";
import { Play } from "lucide-react";
import { API_BASE_URL, mediaApi } from "../api/client";

function mediaUrl(path: string | null): string | null {
  if (!path) return null;
  const url = new URL(path, API_BASE_URL);
  return ["http:", "https:"].includes(url.protocol) ? url.href : null;
}

export function StoryCompletionMedia({
  storyId,
  title,
}: {
  storyId: string;
  title: string;
}) {
  const [illustration, setIllustration] = useState<string | null>(null);
  const [animation, setAnimation] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [playback, setPlayback] = useState<"ready" | "active" | "ended">(
    "ready",
  );
  const playbackEpoch = useRef(0);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const setVideo = useCallback((video: HTMLVideoElement | null) => {
    if (videoRef.current !== video) {
      playbackEpoch.current += 1;
      videoRef.current?.pause();
      videoRef.current = video;
    }
  }, []);

  const play = async () => {
    const video = videoRef.current;
    if (!video) return;
    const epoch = playbackEpoch.current;
    video.focus({ preventScroll: true });
    setPlayback("active");
    try {
      await video.play();
      if (epoch !== playbackEpoch.current || document.hidden) video.pause();
    } catch {
      if (epoch === playbackEpoch.current) {
        setPlayback("ready");
        setError("The animation couldn't play. You can try again.");
      }
    }
  };

  useEffect(() => {
    const pauseWhenHidden = () => {
      if (document.hidden) videoRef.current?.pause();
    };
    document.addEventListener("visibilitychange", pauseWhenHidden);
    return () =>
      document.removeEventListener("visibilitychange", pauseWhenHidden);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let pollTimer: ReturnType<typeof setTimeout> | undefined;
    setError("");
    setLoading(true);
    const deadline = setTimeout(() => {
      controller.abort();
      clearTimeout(pollTimer);
      setLoading(false);
      setError(
        "The artwork is taking longer than expected. Your reading is saved.",
      );
    }, 60_000);
    const poll = async () => {
      try {
        const status = await mediaApi.getMediaStatus(
          storyId,
          1,
          controller.signal,
        );
        if (controller.signal.aborted) return;
        setIllustration(mediaUrl(status.illustration_url));
        setAnimation(mediaUrl(status.animation_url));
        const pending = [
          status.illustration_status,
          status.animation_status,
        ].includes("generating");
        setLoading(pending);
        if (pending) pollTimer = setTimeout(() => void poll(), 2000);
        else clearTimeout(deadline);
      } catch {
        if (!controller.signal.aborted) {
          setLoading(false);
          setError("The artwork couldn't load. Your reading is still saved.");
        }
        clearTimeout(deadline);
      }
    };
    void poll();
    return () => {
      controller.abort();
      clearTimeout(pollTimer);
      clearTimeout(deadline);
    };
  }, [storyId, retry]);

  return (
    <div className="media-display completion-media">
      {animation ? (
        <div className="immersive-video-container">
          <video
            key={`${animation}:${retry}`}
            ref={setVideo}
            src={animation}
            poster={illustration ?? undefined}
            className="immersive-video"
            controls={playback === "active"}
            playsInline
            preload="auto"
            tabIndex={playback === "active" ? 0 : -1}
            aria-label={`${title} story animation`}
            onPlay={() => {
              setPlayback("active");
              setError("");
            }}
            onEnded={() => setPlayback("ended")}
            onError={() => {
              setError(
                "The animation couldn't load. Your reading is saved; you can retry the artwork.",
              );
            }}
          />
          {playback !== "active" && !error && (
            <button
              type="button"
              className="finale-video-play"
              onClick={() => void play()}
            >
              <Play size={24} fill="currentColor" aria-hidden="true" />
              <span>
                {playback === "ended" ? "Watch again" : "Watch the story"}
              </span>
            </button>
          )}
        </div>
      ) : illustration ? (
        <img
          className="completion-illustration"
          src={illustration}
          alt={`Illustration for ${title}`}
          onError={() => {
            setIllustration(null);
            setError(
              "The illustration couldn't load. Your reading is still saved.",
            );
          }}
        />
      ) : (
        <div className="completion-media-empty">
          {loading ? (
            <>
              <div className="loading-spinner" aria-hidden="true" />
              <p role="status">Checking your story artwork…</p>
            </>
          ) : (
            <>
              <h2>You reached the end.</h2>
              <p>Your story is here whenever you want to read it again.</p>
            </>
          )}
        </div>
      )}
      {loading && (animation || illustration) && (
        <p className="completion-media-status" role="status">
          More story artwork is still preparing.
        </p>
      )}
      {error && (
        <div className="completion-media-error" role="alert">
          <p>{error}</p>
          <button
            type="button"
            disabled={loading}
            onClick={() => {
              setPlayback("ready");
              setRetry((value) => value + 1);
            }}
          >
            Retry artwork
          </button>
        </div>
      )}
    </div>
  );
}
