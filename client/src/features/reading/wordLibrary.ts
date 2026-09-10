import type { ReadingOutcomeKind } from "./contracts";

export type LearningContext = "school" | "home" | "other" | "unspecified";
export type ParentWordStatus = "known" | "learning";
export interface ParentWordMetadata {
  learning_context: LearningContext;
  learning_status: ParentWordStatus;
  learned_on: string | null;
}
export interface WordLibraryEntry {
  word: string;
  familiar: boolean;
  parent_report: {
    status: ParentWordStatus;
    context: LearningContext;
    entry_method: string;
    learned_on: string | null;
    reported_at: string;
    updated_at: string;
  } | null;
  app_observations: Partial<Record<ReadingOutcomeKind, number>>;
  last_observed_at: string | null;
}
export interface WordLibrary {
  entries: WordLibraryEntry[];
  familiar_count: number;
  parent_known_count: number;
  app_independent_word_count: number;
}
