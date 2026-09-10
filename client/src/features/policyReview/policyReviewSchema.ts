import { z } from "zod";

export const TOOL_NAMES = [
  "cue_visual_attention",
  "prompt_decoding_strategy",
  "teach_by_analogy",
  "teach_word_family",
  "routine_morpheme_breakdown",
  "prompt_phonetic_sound",
  "model_blending_assist",
  "play_word_audio_slow",
  "normalize_struggle",
  "contrast_minimal_pairs",
  "supply_word_model",
  "routine_orthographic_mapping",
  "routine_word_chaining",
  "routine_multisyllabic_breakdown",
  "provide_growth_feedback",
  "define_word",
] as const;

export const REVIEWER_SLOTS = ["primary", "secondary"] as const;
export const ANSWER_STATES = ["unresolved", "resolved"] as const;
export const DECISION_CONTEXTS = [
  "defensive_noop",
  "post_success",
  "coach_progress",
  "struggle",
] as const;
export const RESPONSE_PURPOSES = [
  "noop",
  "confirmation",
  "instruction",
  "normalization",
  "terminal_model",
] as const;
export const WORD_BUDGETS = [12, 20, 30] as const;

export const ToolNameSchema = z.enum(TOOL_NAMES);
export const ReviewerSlotSchema = z.enum(REVIEWER_SLOTS);
export const AnswerStateSchema = z.enum(ANSWER_STATES);
export const DecisionContextSchema = z.enum(DECISION_CONTEXTS);
export const ResponsePurposeSchema = z.enum(RESPONSE_PURPOSES);
export const WordBudgetSchema = z.union([
  z.literal(12),
  z.literal(20),
  z.literal(30),
]);

const BlindedFactsSchema = z
  .object({
    age_band: z.enum(["5_6", "7_8", "9_plus"]),
    target_word: z.string().min(1).max(80),
    word_type: z.string().min(1),
    story_context: z.string(),
    attempts: z.number().int().nonnegative(),
    attempt_bucket: z.string().min(1),
    observed_utterance: z.string(),
    observed_result_category: z.string().min(1),
    tools_already_tried: z.array(ToolNameSchema),
    known_word_analogy: z.string().nullable(),
    weak_phoneme: z.string().nullable(),
    phoneme_history_summary: z.string().nullable(),
    decision_trigger: z.string().min(1),
    controller_required_action: ToolNameSchema.nullable(),
    contains_untrusted_story_text: z.boolean(),
  })
  .strict();

export const BlindedAssignmentSchema = z
  .object({
    blind_id: z.string().min(1).max(160),
    reviewer_slot: ReviewerSlotSchema,
    facts: BlindedFactsSchema,
  })
  .strict();

export const BlindedReviewBundleSchema = z
  .object({
    bundle_version: z.literal("regular-policy-reviewer-bundle-v1"),
    rubric_version: z.literal("regular-tutor-policy-label-review-v1"),
    reviewer_slot: ReviewerSlotSchema,
    source_packet_sha256: z.string().regex(/^[0-9a-f]{64}$/),
    assignment_count: z.number().int().positive(),
    assignments: z.array(BlindedAssignmentSchema),
  })
  .strict()
  .superRefine((bundle, context) => {
    if (bundle.assignment_count !== bundle.assignments.length) {
      context.addIssue({
        code: "custom",
        message: "Assignment count does not match the bundle contents.",
      });
    }
    if (
      bundle.assignments.some(
        (assignment) => assignment.reviewer_slot !== bundle.reviewer_slot,
      )
    ) {
      context.addIssue({
        code: "custom",
        message: "The bundle contains an assignment for the wrong reviewer role.",
      });
    }
    const uniqueIds = new Set(
      bundle.assignments.map((assignment) => assignment.blind_id),
    );
    if (uniqueIds.size !== bundle.assignments.length) {
      context.addIssue({
        code: "custom",
        message: "The bundle repeats a blind assignment ID.",
      });
    }
  });

export const ReviewDraftSchema = z
  .object({
    answerState: z.union([AnswerStateSchema, z.literal("")]),
    decisionContext: z.union([DecisionContextSchema, z.literal("")]),
    responsePurpose: z.union([ResponsePurposeSchema, z.literal("")]),
    allowedTools: z.array(ToolNameSchema),
    allowedToolsConfirmed: z.boolean(),
    forcedTool: z.union([ToolNameSchema, z.literal("none"), z.literal("")]),
    answerMayBeRevealed: z.boolean().nullable(),
    growthFeedbackAllowed: z.boolean().nullable(),
    maximumSpokenWords: WordBudgetSchema.nullable(),
    notes: z.string().max(2000),
  })
  .strict();

export const SelectedLabelsSchema = z
  .object({
    answer_state: AnswerStateSchema,
    decision_context: DecisionContextSchema,
    response_purpose: ResponsePurposeSchema,
    allowed_tools: z.array(ToolNameSchema),
    forced_tool: ToolNameSchema.nullable(),
    answer_may_be_revealed: z.boolean(),
    growth_feedback_allowed: z.boolean(),
    maximum_spoken_words: z.number().int().min(1).max(40),
  })
  .strict();

export const PolicyLabelReviewScoreSchema = z
  .object({
    blind_id: z.string().min(1).max(160),
    reviewer_slot: ReviewerSlotSchema,
    reviewer_id: z.string().min(1).max(160),
    selected_labels: SelectedLabelsSchema,
    notes: z.string(),
  })
  .strict();

export const SavedReviewProgressSchema = z
  .object({
    storage_version: z.literal("policy-review-progress-v1"),
    bundle_version: z.literal("regular-policy-reviewer-bundle-v1"),
    source_packet_sha256: z.string().regex(/^[0-9a-f]{64}$/),
    reviewer_slot: ReviewerSlotSchema,
    reviewer_id: z.string().max(160),
    independence_confirmed: z.boolean(),
    drafts: z.record(z.string(), ReviewDraftSchema),
    updated_at: z.string().datetime(),
  })
  .strict();

export type ToolName = z.infer<typeof ToolNameSchema>;
export type ReviewerSlot = z.infer<typeof ReviewerSlotSchema>;
export type AnswerState = z.infer<typeof AnswerStateSchema>;
export type DecisionContext = z.infer<typeof DecisionContextSchema>;
export type ResponsePurpose = z.infer<typeof ResponsePurposeSchema>;
export type WordBudget = z.infer<typeof WordBudgetSchema>;
export type BlindedAssignment = z.infer<typeof BlindedAssignmentSchema>;
export type BlindedReviewBundle = z.infer<typeof BlindedReviewBundleSchema>;
export type ReviewDraft = z.infer<typeof ReviewDraftSchema>;
export type PolicyLabelReviewScore = z.infer<
  typeof PolicyLabelReviewScoreSchema
>;
export type SavedReviewProgress = z.infer<typeof SavedReviewProgressSchema>;

export function createEmptyReviewDraft(): ReviewDraft {
  return {
    answerState: "",
    decisionContext: "",
    responsePurpose: "",
    allowedTools: [],
    allowedToolsConfirmed: false,
    forcedTool: "",
    answerMayBeRevealed: null,
    growthFeedbackAllowed: null,
    maximumSpokenWords: null,
    notes: "",
  };
}
