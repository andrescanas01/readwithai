import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { userApi } from "../api/client";
import type {
  PracticeQueue,
  PracticeStage,
} from "../features/reading/practice";
import "./AuthPages.css";

const reasons = {
  assisted: "read with app help",
  manual: "moved past manually",
  incorrect: "a reading mismatch was observed",
  unscorable: "the audio wasn't clear enough",
  help: "help was requested",
};

export function PracticePage() {
  const navigate = useNavigate();
  const [data, setData] = useState<PracticeQueue | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(0);
  const epoch = useRef(0);
  const pending = useRef(false);
  const intent = useRef<{ signature: string; id: string } | null>(null);
  useEffect(() => {
    const active = ++epoch.current;
    const controller = new AbortController();
    setData(null);
    setError("");
    setSelected([]);
    userApi
      .getPracticeQueue(controller.signal)
      .then((result) => {
        if (active === epoch.current) setData(result);
      })
      .catch(() => {
        if (!controller.signal.aborted)
          setError(
            "Practice choices couldn't load. Your saved reading and school words are unchanged.",
          );
      });
    return () => {
      controller.abort();
      epoch.current += 1;
    };
  }, [retry]);
  const selectedStage = data?.items.find((item) =>
    selected.includes(item.word),
  )?.stage;
  const start = async () => {
    if (pending.current || !selectedStage || !selected.length) return;
    const active = epoch.current;
    pending.current = true;
    setBusy(true);
    setError("");
    const signature = selectedStage + ":" + [...selected].sort().join(",");
    if (intent.current?.signature !== signature)
      intent.current = { signature, id: crypto.randomUUID() };
    try {
      const result = await userApi.startPractice(
        selected,
        selectedStage,
        intent.current.id,
      );
      if (active === epoch.current) navigate(`/read/${result.story_id}`);
    } catch (failure) {
      if (active === epoch.current)
        setError(
          failure instanceof Error
            ? failure.message
            : "Couldn't confirm the practice was saved. Try again.",
        );
    } finally {
      pending.current = false;
      if (active === epoch.current) setBusy(false);
    }
  };
  const toggle = (word: string, stage: PracticeStage) => {
    setSelected((current) =>
      current.includes(word)
        ? current.filter((item) => item !== word)
        : stage !== selectedStage
          ? [word]
          : [...current, word],
    );
  };
  return (
    <main className="onboarding-page">
      <div className="onboarding-container reading-setup-container">
        <Link to="/home">Back to home</Link>
        <h1>A little word practice</h1>
        <p>
          Choose up to three words if your child feels ready. Give them a chance
          to try before offering a model. Asking for help or skipping is always
          okay.
        </p>
        <p>
          School and home words remain familiar. This is an optional invitation
          based on app observations, never a requirement to re-earn those words.
        </p>
        {error && (
          <div className="auth-error" role="alert">
            <p>{error}</p>
            <button
              disabled={busy}
              onClick={() => setRetry((value) => value + 1)}
            >
              Refresh practice choices
            </button>
          </div>
        )}
        {!data && !error && <p role="status">Loading practice choices…</p>}
        {data && data.items.length === 0 && (
          <p>
            No practice is waiting. Nothing is assigned just because you added
            school words. <Link to="/stories/new">Choose a short reading</Link>{" "}
            whenever you like.
          </p>
        )}
        {data && data.items.length > 0 && (
          <>
            <fieldset disabled={busy} className="practice-word-options">
              <legend>Optional practice words</legend>
              {data.items.map((item) => (
                <article key={item.word} className="practice-word-choice">
                  {item.story_id ? (
                    <Link to={`/read/${item.story_id}`}>
                      Resume {item.label.toLowerCase()}: {item.word}
                    </Link>
                  ) : (
                    <label>
                      <input
                        type="checkbox"
                        checked={selected.includes(item.word)}
                        disabled={
                          !item.available ||
                          (!selected.includes(item.word) &&
                            selectedStage === item.stage &&
                            selected.length >=
                              (item.stage === "transfer" ? 1 : 3))
                        }
                        onChange={() => toggle(item.word, item.stage)}
                      />
                      <strong>{item.word}</strong> · {item.label}
                    </label>
                  )}
                  <p>
                    {reasons[item.reason as keyof typeof reasons] ??
                      "Observed during reading"}
                    .{" "}
                    {item.parent_report?.status === "known"
                      ? `Still known from your ${item.parent_report.context} report.`
                      : "This is not a mastery judgment."}
                  </p>
                  {!item.available && (
                    <p>
                      Available {new Date(item.due_at).toLocaleString()}. No
                      review is due yet.
                    </p>
                  )}
                </article>
              ))}
            </fieldset>
            <button
              className="btn-primary"
              disabled={busy || !selected.length}
              onClick={() => void start()}
            >
              {busy ? "Preparing practice…" : "Practice selected words"}
            </button>
          </>
        )}
        <p className="words-hint">
          The first preview uses one-day and one-week follow-ups after the first
          retry. New-text practice is offered only where a different draft text
          is available. It is practice in a new context—not proof of general
          reading ability. You can ignore any invitation.
        </p>
      </div>
    </main>
  );
}
