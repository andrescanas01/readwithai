import { useLayoutEffect, useRef } from "react";
import { ParentReadingSummary } from "./ParentReadingSummary";
import { StoryCompletionMedia } from "./StoryCompletionMedia";
import "./ReadingFinale.css";

interface ReadingFinaleProps {
  storyId: string;
  title: string;
  story: string;
  attemptId?: string;
  justFinished: boolean;
  savedProgress?: string;
  onReadAgain?: () => void;
  canReadAgain: boolean;
}

export function ReadingFinale({
  storyId,
  title,
  story,
  attemptId,
  justFinished,
  savedProgress,
  onReadAgain,
  canReadAgain,
}: ReadingFinaleProps) {
  const finaleRef = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const finale = finaleRef.current;
    if (!finale) return;
    const page = finale.closest<HTMLElement>(".reading-layout");
    const heading = page?.querySelector<HTMLElement>(
      ".reading-finish-actions h1",
    );
    if (page) page.scrollTop = 0;
    heading?.focus({ preventScroll: true });
    if (
      !justFinished ||
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ||
      !finale.animate
    )
      return;

    const animations = [
      heading?.animate(
        [
          { opacity: 0, transform: "translateY(6px)" },
          { opacity: 1, transform: "none" },
        ],
        {
          duration: 280,
          easing: "ease-out",
          fill: "backwards",
        },
      ),
      finale.animate(
        [
          { opacity: 0, transform: "translateY(14px)" },
          { opacity: 1, transform: "none" },
        ],
        {
          duration: 520,
          delay: 120,
          easing: "cubic-bezier(.16,1,.3,1)",
          fill: "backwards",
        },
      ),
    ];
    return () => animations.forEach((animation) => animation?.cancel());
  }, [justFinished]);

  return (
    <div className="reading-finale" ref={finaleRef}>
      <section className="finale-film" aria-label="Story artwork and animation">
        <div className="finale-film-frame">
          <StoryCompletionMedia storyId={storyId} title={title} />
        </div>
      </section>
      <section
        className="completion-story"
        aria-labelledby="completed-story-heading"
      >
        <div className="completion-story-heading">
          <h2 id="completed-story-heading">Read the story</h2>
          {onReadAgain && (
            <button
              type="button"
              className="completion-reread"
              onClick={onReadAgain}
              disabled={!canReadAgain}
            >
              Read again
            </button>
          )}
        </div>
        <p>{story}</p>
        <div className="completion-actions">
          <a className="completion-next-link" href="/stories/new">
            Choose another story <span aria-hidden="true">→</span>
          </a>
        </div>
      </section>
      {attemptId && (
        <ParentReadingSummary
          key={attemptId}
          attemptId={attemptId}
          savedProgress={savedProgress}
        />
      )}
    </div>
  );
}
