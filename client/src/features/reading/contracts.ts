import { z } from "zod";

export const readingCheckpointSchema = z
  .object({
    attempt_id: z.string().uuid(),
    story_id: z.string().min(1),
    story_version: z.string().regex(/^[a-f0-9]{64}$/),
    word_count: z.number().int().positive(),
    current_index: z.number().int().nonnegative(),
    sequence: z.number().int().nonnegative(),
    complete: z.boolean(),
    started: z.boolean(),
    saved_at: z.string().datetime({ offset: true }),
  })
  .refine(
    (value) =>
      value.current_index <= value.word_count &&
      value.complete === (value.current_index === value.word_count),
  );

export type ReadingCheckpoint = z.infer<typeof readingCheckpointSchema>;
export type ReadingOutcomeKind =
  "independent" | "assisted" | "manual" | "incorrect" | "unscorable" | "help";
export interface ReadingSummary {
  stories: (ReadingCheckpoint & { title: string })[];
  completed_attempts: number;
  outcomes: Partial<Record<ReadingOutcomeKind, number>>;
}
export interface ReadingOutcome {
  event_id: string;
  attempt_id: string;
  sequence: number;
  word_index: number;
  word: string;
  kind: ReadingOutcomeKind;
  attempts_count: number;
  created_at: string;
}

const resumeSchema = z.object({
  attempt_id: z.string().uuid(),
  resume_token: z.string().min(16).max(128),
});
export type ResumeCredentials = z.infer<typeof resumeSchema>;
const resumeKey = (learnerId: number, storyId: string) =>
  `reading-resume:${learnerId}:${storyId}`;

export function readResume(
  learnerId: number,
  storyId: string,
): ResumeCredentials | null {
  try {
    const parsed = resumeSchema.safeParse(
      JSON.parse(
        sessionStorage.getItem(resumeKey(learnerId, storyId)) ?? "null",
      ),
    );
    return parsed.success ? parsed.data : null;
  } catch {
    return null;
  }
}

export function storeResume(
  learnerId: number,
  storyId: string,
  credentials: ResumeCredentials | null,
): void {
  // Storage is only a reconnect credential cache. SQLite owns the reading result.
  try {
    const key = resumeKey(learnerId, storyId);
    if (credentials) sessionStorage.setItem(key, JSON.stringify(credentials));
    else sessionStorage.removeItem(key);
  } catch {
    // With storage unavailable, reconnect can require explicit "Continue here".
  }
}

export const progressErrors: Record<string, string> = {
  session_in_use:
    "This story is open in another tab or device. Choose Continue here to pause reading there and keep your saved place.",
  attempt_replaced:
    "Reading continued in another tab or a new attempt. Choose Continue here to open the latest saved place.",
  attempt_unavailable:
    "This saved attempt is no longer available. Choose Continue here to open the latest reading.",
  story_changed:
    "This story's text has changed. Start the updated story as a new reading; your earlier history will be kept.",
  save_failed:
    "We couldn't save the latest reading step, so reading is paused. Retry connection to check your last saved place.",
  stale_position:
    "Your saved place changed. Retry connection to open the latest saved place.",
  invalid_checkpoint:
    "We couldn't verify your saved place. Retry connection before continuing.",
};
