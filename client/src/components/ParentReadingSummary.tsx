import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { userApi } from "../api/client";
import type {
  LearningSummary,
  ParentObservation,
} from "../features/reading/practice";

const comprehensionLabels = {
  explained: "Explained from the story",
  with_support: "Explained with support",
  uncertain: "Not clear yet",
};
const supportLabels = {
  none: "No adult help or repeated model",
  helped: "An adult helped or modeled the word",
  uncertain: "Not sure / couldn't hear clearly",
};

export function ParentReadingSummary({
  attemptId,
  savedProgress,
}: {
  attemptId: string;
  savedProgress?: string;
}) {
  const [data, setData] = useState<LearningSummary | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [retry, setRetry] = useState(0);
  const epoch = useRef(0);
  const pending = useRef(false);
  useEffect(() => {
    const active = ++epoch.current;
    const controller = new AbortController();
    setData(null);
    setError("");
    userApi
      .getLearningSummary(attemptId, controller.signal)
      .then((result) => {
        if (epoch.current === active) setData(result);
      })
      .catch(() => {
        if (!controller.signal.aborted)
          setError(
            "The parent summary couldn't load. Your reading is still saved.",
          );
      });
    return () => {
      controller.abort();
      epoch.current += 1;
    };
  }, [attemptId, retry]);
  const save = async (observation: ParentObservation) => {
    if (pending.current) return;
    const active = epoch.current;
    pending.current = true;
    setBusy(true);
    setSaved(false);
    setError("");
    try {
      const result = await userApi.saveParentObservation(
        attemptId,
        observation,
      );
      if (epoch.current === active) {
        setData(result);
        setSaved(true);
      }
    } catch {
      if (epoch.current === active)
        setError(
          "Couldn't confirm that observation was saved. Reload the summary before trying again.",
        );
    } finally {
      pending.current = false;
      if (epoch.current === active) setBusy(false);
    }
  };
  return (
    <section
      className="parent-reading-summary"
      aria-labelledby="parent-summary-heading"
    >
      <header className="parent-summary-heading">
        <h2 id="parent-summary-heading" tabIndex={-1}>
          For parents
        </h2>
        <Link to="/practice">Optional word practice</Link>
      </header>
      {error && (
        <div role="alert">
          <p>{error}</p>
          <button
            disabled={busy}
            onClick={() => setRetry((value) => value + 1)}
          >
            Reload parent summary
          </button>
        </div>
      )}
      {!data && !error && <p role="status">Loading saved observations…</p>}
      {data && (
        <>
          <div className="parent-summary-overview">
            <div className="parent-reading-observations">
              {(data.counts.manual ?? 0) > 0 && (
                <p className="parent-observation-note">
                  {data.counts.manual}{" "}
                  {data.counts.manual === 1 ? "word was" : "words were"} moved
                  past manually. This doesn't show whether your child read{" "}
                  {data.counts.manual === 1 ? "it" : "them"} aloud.
                </p>
              )}
              <dl className="parent-observation-counts">
                <div>
                  <dt>Read without app help</dt>
                  <dd>{data.counts.independent ?? 0}</dd>
                </div>
                <div>
                  <dt>Read with app help</dt>
                  <dd>{data.counts.assisted ?? 0}</dd>
                </div>
                <div>
                  <dt>Moved past manually</dt>
                  <dd>{data.counts.manual ?? 0}</dd>
                </div>
              </dl>
              <p className="parent-summary-caveat">
                {data.counts.unscorable ?? 0} unclear-audio events. These
                observations are not a reading level or mastery score.
              </p>
            </div>
            {data.comprehension && (
              <div className="parent-discussion-preview">
                <h3>Talk together</h3>
                <p className="comprehension-question">
                  {data.comprehension.question}
                </p>
              </div>
            )}
          </div>
          <details className="parent-summary-details">
            <summary>Parent notes & next steps</summary>
            <p>{data.next_activity}</p>
            {data.practice && (
              <fieldset disabled={busy} className="parent-observation-options">
                <legend>
                  What support did this practice need? (optional parent report)
                </legend>
                {Object.entries(supportLabels).map(([value, label]) => (
                  <button
                    key={value}
                    type="button"
                    aria-pressed={
                      data.parent_observation?.caregiver_support === value
                    }
                    onClick={() =>
                      void save({
                        caregiver_support: value as NonNullable<
                          ParentObservation["caregiver_support"]
                        >,
                      })
                    }
                  >
                    {label}
                  </button>
                ))}
                <p>
                  Only later reviews without recorded help, unclear audio, or
                  adult modeling can be described as independent delayed
                  observations. An immediate retry is not retention evidence.
                </p>
                {data.practice.stage !== "retry" && (
                  <p>
                    {data.practice.stage === "transfer"
                      ? "Independent observations in this new text: "
                      : "Independent observations within the planned review window: "}
                    {(data.practice.stage === "transfer"
                      ? data.practice.independent_new_text_words
                      : data.practice.independent_delayed_words
                    ).length
                      ? (data.practice.stage === "transfer"
                          ? data.practice.independent_new_text_words
                          : data.practice.independent_delayed_words
                        ).join(", ")
                      : "none confirmed"}
                    . Only the first reading of a review counts. One-day and
                    one-week windows are 24–48 and 168–192 hours after the first
                    retry; later practice is still welcome. This is not a
                    validated learning score.
                  </p>
                )}
              </fieldset>
            )}
            {data.comprehension && (
              <section aria-label="Optional story discussion">
                <h3>Talk about the story (optional)</h3>
                <p>
                  A grown-up can read the question aloud. Listen to the answer
                  together; the app does not pronunciation-score it.
                </p>
                <details>
                  <summary>Show the story reference</summary>
                  <blockquote>{data.comprehension.evidence}</blockquote>
                </details>
                <fieldset
                  disabled={busy}
                  className="parent-observation-options"
                >
                  <legend>
                    Parent observation—not an automatic comprehension grade
                  </legend>
                  {Object.entries(comprehensionLabels).map(([value, label]) => (
                    <button
                      key={value}
                      type="button"
                      aria-pressed={
                        data.parent_observation?.comprehension === value
                      }
                      onClick={() =>
                        void save({
                          comprehension: value as NonNullable<
                            ParentObservation["comprehension"]
                          >,
                        })
                      }
                    >
                      {label}
                    </button>
                  ))}
                </fieldset>
                <p>
                  Skip by leaving these choices unanswered. It won't affect
                  completion or known words.
                </p>
              </section>
            )}
            {saved && (
              <p role="status">
                Parent observation saved separately from reading results.
              </p>
            )}
          </details>
        </>
      )}
      {savedProgress && (
        <p className="parent-saved-progress" role="status">
          {savedProgress}
        </p>
      )}
    </section>
  );
}
