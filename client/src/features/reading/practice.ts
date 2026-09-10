import type { ReadingOutcome } from "./contracts";
export type PracticeStage = "retry" | "day1" | "day7" | "transfer";
export type CaregiverSupport = "none" | "helped" | "uncertain";
export type ComprehensionObservation =
  "explained" | "with_support" | "uncertain";
export interface PracticeItem {
  word: string;
  stage: PracticeStage;
  label: string;
  due_at: string;
  available: boolean;
  story_id: number | null;
  reason: ReadingOutcome["kind"];
  parent_report: { status: "known" | "learning"; context: string } | null;
}
export interface PracticeQueue {
  items: PracticeItem[];
  max_words: number;
  schedule_version: string;
}
export interface ParentObservation {
  caregiver_support?: CaregiverSupport | null;
  comprehension?: ComprehensionObservation | null;
}
export interface PracticeWordEvidence {
  word: string;
  stage: PracticeStage;
  first_attempt: boolean;
  complete: boolean;
  caregiver_support: CaregiverSupport | null;
  outcomes: Partial<Record<ReadingOutcome["kind"], number>>;
  started_elapsed_hours: number | null;
  elapsed_hours: number | null;
  last_elapsed_hours: number | null;
  in_window: boolean | null;
  qualified: boolean;
  exclusions: (
    | "immediate_retry" | "not_started" | "not_first_attempt" | "incomplete"
    | "no_retry_anchor" | "caregiver_help" | "caregiver_support_unknown"
    | "no_word_observation" | "outside_window" | "recent_model_or_help"
    | `observed_${Exclude<ReadingOutcome["kind"], "independent">}`
  )[];
}
export interface LearningSummary {
  attempt_id: string;
  complete: boolean;
  counts: Partial<Record<ReadingOutcome["kind"], number>>;
  parent_observation: ParentObservation | null;
  practice: {
    stage: PracticeStage;
    targets: string[];
    independent_delayed_words: string[];
    independent_new_text_words: string[];
    elapsed_hours: Record<string, number>;
    first_attempt: boolean;
    evidence_version: "practice-evidence-v2";
    word_evidence: PracticeWordEvidence[];
  } | null;
  comprehension: { question: string; evidence: string } | null;
  next_activity: string;
}
