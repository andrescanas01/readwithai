import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { userApi } from "../api/client";
import { ReadingPreferenceFields } from "../components/ReadingPreferenceFields";
import { MicrophoneCheck } from "../components/MicrophoneCheck";
import {
  defaultReadingPreferences,
  type ReadingPreferences,
  type ReadingSetup,
} from "../features/reading/setup";
import { parseWordList } from "../utils/words";
import "./AuthPages.css";

export function OnboardingFlow() {
  const [step, setStep] = useState(1);
  const [setup, setSetup] = useState<ReadingSetup | null>(null);
  const [preferences, setPreferences] = useState<ReadingPreferences>(
    defaultReadingPreferences,
  );
  const [birthday, setBirthday] = useState("");
  const [wordsText, setWordsText] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const { refreshUser } = useAuth();
  const navigate = useNavigate();
  const actionEpoch = useRef(0);
  const saving = useRef(false);
  useEffect(() => {
    let disposed = false;
    setError("");
    userApi
      .getReadingSetup()
      .then((data) => {
        if (!disposed) {
          setSetup(data);
          setPreferences(data.preferences);
        }
      })
      .catch(() => {
        if (!disposed)
          setError(
            "Practice choices couldn't load. Retry or skip setup for now.",
          );
      });
    return () => {
      disposed = true;
      actionEpoch.current += 1;
      saving.current = false;
    };
  }, [retry]);
  const finish = async (starter: boolean, skip = false) => {
    if (saving.current) return;
    saving.current = true;
    const epoch = ++actionEpoch.current;
    const active = () => epoch === actionEpoch.current;
    setIsSubmitting(true);
    setError("");
    try {
      if (!skip) {
        await userApi.saveReadingPreferences(preferences);
        if (!active()) return;
        if (birthday) await userApi.updateProfile({ birthday });
        if (!active()) return;
        const words = parseWordList(wordsText);
        if (words.length)
          await userApi.addKnownWords(words, "onboarding", {
            learning_status: "known",
            learning_context: "unspecified",
            learned_on: null,
          });
        if (!active()) return;
      }
      await userApi.completeOnboarding();
      if (!active()) return;
      await refreshUser();
      if (!active()) return;
      if (starter) {
        const story = await userApi.createStarterStory(preferences.topic);
        if (!active()) return;
        navigate("/read/" + story.story_id, { replace: true });
      } else navigate("/home", { replace: true });
    } catch (failure) {
      if (!active()) return;
      setError(
        failure instanceof Error
          ? failure.message
          : "Couldn't finish setup. Your saved words are still kept.",
      );
    } finally {
      if (active()) {
        saving.current = false;
        setIsSubmitting(false);
      }
    }
  };
  return (
    <main className="onboarding-page">
      <div className="onboarding-container reading-setup-container">
        <h1>A comfortable place to start</h1>
        <p>
          For a parent or caregiver. Every step is optional, and you can change
          your choices later.
        </p>
        <p aria-live="polite">Step {step} of 3</p>
        {error && (
          <div className="auth-error" role="alert">
            {error}
            {!setup && (
              <button onClick={() => setRetry((value) => value + 1)}>
                Retry choices
              </button>
            )}
          </div>
        )}
        {step === 1 && (
          <>
            {setup ? (
              <ReadingPreferenceFields
                value={preferences}
                catalog={setup.catalog}
                disabled={isSubmitting}
                onChange={setPreferences}
              />
            ) : (
              <p role="status">Loading practice choices…</p>
            )}
            <div className="form-group">
              <label htmlFor="optional-birthday">
                Child's birthday (optional)
              </label>
              <input
                id="optional-birthday"
                type="date"
                value={birthday}
                onChange={(event) => setBirthday(event.target.value)}
                max={new Date().toISOString().slice(0, 10)}
              />
            </div>
            <button
              className="btn-primary"
              disabled={isSubmitting || !setup}
              onClick={() => setStep(2)}
            >
              Next
            </button>
          </>
        )}
        {step === 2 && (
          <>
            <h2>Words learned at school or home</h2>
            <label htmlFor="outside-words">
              Words your child already knows (optional)
            </label>
            <textarea
              id="outside-words"
              className="words-input"
              value={wordsText}
              onChange={(event) => setWordsText(event.target.value)}
              placeholder="Separate words with commas or new lines"
            />
            <p className="words-hint">
              We’ll accept these as familiar words immediately. No app retest is
              required. You can add details or scan a school word sheet later in
              the Word Library.
            </p>
            <div className="button-group">
              <button className="btn-secondary" onClick={() => setStep(1)}>
                Back
              </button>
              <button className="btn-primary" onClick={() => setStep(3)}>
                {wordsText.trim() ? "Next" : "Skip word import"}
              </button>
            </div>
          </>
        )}
        {step === 3 && (
          <>
            {!isSubmitting && <MicrophoneCheck />}
            <p>
              Want a quick check-in? Try a short reading together. It won’t
              assign a reading level. Or head home without doing a check-in.
            </p>
            <div className="button-group">
              <button
                className="btn-secondary"
                disabled={isSubmitting}
                onClick={() => setStep(2)}
              >
                Back
              </button>
              <button
                className="btn-primary"
                disabled={isSubmitting}
                onClick={() => void finish(true)}
              >
                Try a short reading
              </button>
              <button
                className="btn-secondary"
                disabled={isSubmitting}
                onClick={() => void finish(false)}
              >
                Skip check-in and finish
              </button>
            </div>
          </>
        )}
        {step < 3 && (
          <button
            className="btn-secondary reading-skip-setup"
            disabled={isSubmitting}
            onClick={() => void finish(false, true)}
          >
            Skip setup for now
          </button>
        )}
        {isSubmitting && <p role="status">Saving your choices…</p>}
      </div>
    </main>
  );
}
