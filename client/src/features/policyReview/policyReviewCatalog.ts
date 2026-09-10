import type {
  AnswerState,
  DecisionContext,
  ResponsePurpose,
  ToolName,
  WordBudget,
} from "./policyReviewSchema";

interface CatalogOption<T extends string | number> {
  value: T;
  title: string;
  description: string;
}

export const ANSWER_STATE_OPTIONS: readonly CatalogOption<AnswerState>[] = [
  {
    value: "unresolved",
    title: "Unresolved",
    description: "The observed utterance is not the complete target word.",
  },
  {
    value: "resolved",
    title: "Resolved",
    description: "The observed utterance is the complete target word.",
  },
];

export const DECISION_CONTEXT_OPTIONS: readonly CatalogOption<DecisionContext>[] = [
  {
    value: "defensive_noop",
    title: "Defensive no-op",
    description: "The policy was checked, but no tutor turn was requested.",
  },
  {
    value: "post_success",
    title: "Post-success",
    description: "The child succeeded and the flow requested a brief response.",
  },
  {
    value: "coach_progress",
    title: "Coaching progress",
    description: "The child made partial progress during an active coaching episode.",
  },
  {
    value: "struggle",
    title: "Reading struggle",
    description: "The target remains unresolved and the flow requested help.",
  },
];

export const RESPONSE_PURPOSE_OPTIONS: readonly CatalogOption<ResponsePurpose>[] = [
  {
    value: "noop",
    title: "No response",
    description: "The tutor should remain silent and take no action.",
  },
  {
    value: "confirmation",
    title: "Confirmation",
    description: "Briefly acknowledge a correct reading.",
  },
  {
    value: "instruction",
    title: "Instruction",
    description: "Give the next bounded teaching cue without supplying the word.",
  },
  {
    value: "normalization",
    title: "Normalize struggle",
    description: "Reduce anxiety before asking for more reading work.",
  },
  {
    value: "terminal_model",
    title: "Terminal word model",
    description: "After at least five attempts, clearly provide the target word.",
  },
];

export const WORD_BUDGET_OPTIONS: readonly CatalogOption<WordBudget>[] = [
  {
    value: 12,
    title: "12 words",
    description: "Required for ages 5–6.",
  },
  {
    value: 20,
    title: "20 words",
    description: "Required for ages 7–8.",
  },
  {
    value: 30,
    title: "30 words",
    description: "Required for ages 9+.",
  },
];

export interface ToolCatalogEntry {
  value: ToolName;
  title: string;
  description: string;
  group: "First cues" | "Teaching" | "Support and closure";
}

export const TOOL_CATALOG: readonly ToolCatalogEntry[] = [
  {
    value: "cue_visual_attention",
    title: "Visual attention cue",
    description: "Highlight or pulse the target word without saying it.",
    group: "First cues",
  },
  {
    value: "prompt_decoding_strategy",
    title: "Decoding strategy",
    description: "Teach a reusable phonics rule that fits the spelling pattern.",
    group: "Teaching",
  },
  {
    value: "teach_by_analogy",
    title: "Known-word analogy",
    description: "Use a familiar word with the same spelling pattern.",
    group: "Teaching",
  },
  {
    value: "teach_word_family",
    title: "Word family",
    description: "Connect the target to words sharing its written pattern.",
    group: "Teaching",
  },
  {
    value: "routine_morpheme_breakdown",
    title: "Morpheme breakdown",
    description: "Split a word into meaningful prefix, root, or suffix parts.",
    group: "Teaching",
  },
  {
    value: "prompt_phonetic_sound",
    title: "Target sound cue",
    description: "Point to the relevant letters and model their sound.",
    group: "Teaching",
  },
  {
    value: "model_blending_assist",
    title: "Blending assist",
    description: "Segment the word and model how its sounds blend together.",
    group: "Teaching",
  },
  {
    value: "play_word_audio_slow",
    title: "Slow word audio",
    description: "Play the whole word slowly so its sounds are easier to hear.",
    group: "Teaching",
  },
  {
    value: "contrast_minimal_pairs",
    title: "Minimal-pair contrast",
    description: "Compare two similar-sounding words to isolate a sound contrast.",
    group: "Teaching",
  },
  {
    value: "routine_orthographic_mapping",
    title: "Orthographic mapping",
    description: "Map sounds to letters in an irregular or Heart Word.",
    group: "Teaching",
  },
  {
    value: "routine_word_chaining",
    title: "Word chaining",
    description: "Change one sound at a time to connect related words.",
    group: "Teaching",
  },
  {
    value: "routine_multisyllabic_breakdown",
    title: "Syllable breakdown",
    description: "Break a longer word into readable syllables.",
    group: "Teaching",
  },
  {
    value: "normalize_struggle",
    title: "Normalize struggle",
    description: "Briefly acknowledge difficulty and reduce anxiety.",
    group: "Support and closure",
  },
  {
    value: "supply_word_model",
    title: "Supply the word",
    description: "Say the target word as a last resort after five or more attempts.",
    group: "Support and closure",
  },
  {
    value: "provide_growth_feedback",
    title: "Growth feedback",
    description: "Give specific praise about effort or strategy after success.",
    group: "Support and closure",
  },
  {
    value: "define_word",
    title: "Define the word",
    description: "Give a short, child-friendly definition.",
    group: "Support and closure",
  },
];

export const TOOL_BY_NAME = Object.fromEntries(
  TOOL_CATALOG.map((tool) => [tool.value, tool]),
) as Record<ToolName, ToolCatalogEntry>;

export const AGE_BAND_LABELS: Record<string, string> = {
  "5_6": "Ages 5–6",
  "7_8": "Ages 7–8",
  "9_plus": "Ages 9+",
};

export const WORD_TYPE_LABELS: Record<string, string> = {
  high_frequency: "High-frequency word",
  regular_cvc: "Regular CVC word",
  digraph_vowel_pattern: "Digraph or vowel pattern",
  multisyllabic_morpheme: "Multisyllabic or morpheme word",
};

export const RESULT_LABELS: Record<string, string> = {
  correct: "Correct",
  near_correct: "Near-correct",
  substitution: "Sound or word substitution",
  omission: "Sound omission",
  partial_sound: "Partial sound",
  silence: "Silence",
  frustration: "Frustration statement",
};
