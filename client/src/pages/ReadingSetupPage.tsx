import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { userApi } from "../api/client";
import { ReadingPreferenceFields } from "../components/ReadingPreferenceFields";
import { MicrophoneCheck } from "../components/MicrophoneCheck";
import {
  defaultReadingPreferences,
  type ReadingPreferences,
  type ReadingSetup,
} from "../features/reading/setup";
import "./AuthPages.css";

export function ReadingSetupPage({
  createStory = false,
}: {
  createStory?: boolean;
}) {
  const navigate = useNavigate();
  const [setup, setSetup] = useState<ReadingSetup | null>(null);
  const [preferences, setPreferences] = useState<ReadingPreferences>(
    defaultReadingPreferences,
  );
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const [retry, setRetry] = useState(0);
  const actionEpoch = useRef(0);
  const saving = useRef(false);
  useEffect(() => {
    let disposed = false;
    setLoading(true);
    setError("");
    userApi
      .getReadingSetup()
      .then((data) => {
        if (disposed) return;
        setSetup(data);
        setPreferences(data.preferences);
      })
      .catch(() => {
        if (!disposed)
          setError("Your practice settings couldn't load. Try again.");
      })
      .finally(() => {
        if (!disposed) setLoading(false);
      });
    return () => {
      disposed = true;
      actionEpoch.current += 1;
      saving.current = false;
    };
  }, [retry, createStory]);
  const save = async (action: "save" | "starter" | "generate") => {
    if (saving.current) return;
    saving.current = true;
    const epoch = ++actionEpoch.current;
    const active = () => epoch === actionEpoch.current;
    setBusy(true);
    setError("");
    setSaved(false);
    try {
      await userApi.saveReadingPreferences(preferences);
      if (!active()) return;
      if (action === "save") setSaved(true);
      else {
        const story =
          action === "starter"
            ? await userApi.createStarterStory(preferences.topic)
            : await userApi.generateStory({ topic: preferences.topic });
        if (!active()) return;
        navigate(`/read/${story.story_id}`);
      }
    } catch (failure) {
      if (!active()) return;
      setError(
        failure instanceof Error
          ? failure.message
          : "Couldn't save your choice. Please try again.",
      );
    } finally {
      if (active()) {
        saving.current = false;
        setBusy(false);
      }
    }
  };
  return (
    <main className="onboarding-page">
      <div className="onboarding-container reading-setup-container">
        <Link to="/home">Back to home</Link>
        <h1>
          {createStory ? "Choose your next reading" : "Parent reading settings"}
        </h1>
        <p>
          School and home words stay in your{" "}
          <Link to="/words">Word Library</Link>. You never need to retest them
          to use these choices.
        </p>
        {loading && <p role="status">Loading practice choices…</p>}
        {error && (
          <div className="auth-error" role="alert">
            <p>{error}</p>
            {!setup && (
              <button onClick={() => setRetry((value) => value + 1)}>
                Retry settings
              </button>
            )}
          </div>
        )}
        {setup && (
          <>
            <ReadingPreferenceFields
              value={preferences}
              catalog={setup.catalog}
              disabled={busy}
              onChange={(value) => {
                setPreferences(value);
                setSaved(false);
              }}
            />
            {!busy && !createStory && <MicrophoneCheck />}
            <div className="button-group">
              {createStory ? (
                <>
                  <button
                    className="btn-primary"
                    disabled={busy}
                    onClick={() => void save("starter")}
                  >
                    {busy ? "Preparing your reading…" : "Start short practice"}
                  </button>
                  <button
                    className="btn-secondary"
                    disabled={busy}
                    onClick={() => void save("generate")}
                  >
                    Create a new story
                  </button>
                </>
              ) : (
                <button
                  className="btn-primary"
                  disabled={busy}
                  onClick={() => void save("save")}
                >
                  {busy ? "Saving…" : "Save reading settings"}
                </button>
              )}
            </div>
            {createStory && (
              <p className="words-hint">
                Short practice works with an empty library and needs no AI call.
                New stories use your familiar words and this focus; if
                generation cannot fit the plan, a short practice is offered
                instead.
              </p>
            )}
            {saved && <p role="status">Your reading settings are saved.</p>}
          </>
        )}
      </div>
    </main>
  );
}
