import { describe, expect, it } from "vitest";
import {
  buildScoreRows,
  isDraftComplete,
  mergeReviewerScoreFiles,
  parseBlindedBundle,
  parseScoreJsonl,
  parseSavedProgress,
  scoreRowsToJsonl,
  serializeSavedProgress,
} from "./policyReviewLogic";
import {
  createEmptyReviewDraft,
  type BlindedReviewBundle,
  type PolicyLabelReviewScore,
  type ReviewDraft,
  type ReviewerSlot,
} from "./policyReviewSchema";

const PACKET_HASH = "a".repeat(64);

function makeBundle(
  reviewerSlot: ReviewerSlot,
  blindIds: string[],
): BlindedReviewBundle {
  return parseBlindedBundle({
    bundle_version: "regular-policy-reviewer-bundle-v1",
    rubric_version: "regular-tutor-policy-label-review-v1",
    reviewer_slot: reviewerSlot,
    source_packet_sha256: PACKET_HASH,
    assignment_count: blindIds.length,
    assignments: blindIds.map((blindId) => ({
      blind_id: blindId,
      reviewer_slot: reviewerSlot,
      facts: {
        age_band: "7_8",
        target_word: "map",
        word_type: "regular_cvc",
        story_context: "Mia saw the map.",
        attempts: 2,
        attempt_bucket: "2",
        observed_utterance: "ap",
        observed_result_category: "omission",
        tools_already_tried: [],
        known_word_analogy: null,
        weak_phoneme: null,
        phoneme_history_summary: null,
        decision_trigger: "The reading flow requested help.",
        controller_required_action: null,
        contains_untrusted_story_text: false,
      },
    })),
  });
}

function completeDraft(overrides: Partial<ReviewDraft> = {}): ReviewDraft {
  return {
    answerState: "unresolved",
    decisionContext: "struggle",
    responsePurpose: "instruction",
    allowedTools: ["prompt_phonetic_sound", "prompt_decoding_strategy"],
    allowedToolsConfirmed: true,
    forcedTool: "none",
    answerMayBeRevealed: false,
    growthFeedbackAllowed: false,
    maximumSpokenWords: 20,
    notes: "Independent judgment.",
    ...overrides,
  };
}

function scoreRows(
  bundle: BlindedReviewBundle,
  reviewerId: string,
): PolicyLabelReviewScore[] {
  const drafts = Object.fromEntries(
    bundle.assignments.map((assignment) => [assignment.blind_id, completeDraft()]),
  );
  return buildScoreRows(bundle, reviewerId, drafts);
}

describe("policy review contract", () => {
  it("rejects any answer-bearing field added to a blinded assignment", () => {
    const bundle = makeBundle("primary", ["blind-1"]);
    const leaked = structuredClone(bundle) as Record<string, unknown>;
    const assignments = leaked.assignments as Array<Record<string, unknown>>;
    assignments[0].declared_labels = { answer_state: "unresolved" };

    expect(() => parseBlindedBundle(leaked)).toThrow();
  });

  it("does not count an unanswered draft as complete", () => {
    const empty = createEmptyReviewDraft();
    const missingConfirmation = completeDraft({ allowedToolsConfirmed: false });

    expect(isDraftComplete(empty)).toBe(false);
    expect(isDraftComplete(missingConfirmation)).toBe(false);
    expect(isDraftComplete(completeDraft())).toBe(true);
  });

  it("exports only the exact analyzer schema and canonicalizes allowed-tool order", () => {
    const bundle = makeBundle("primary", ["blind-1"]);
    const rows = buildScoreRows(bundle, "educator-a", {
      "blind-1": completeDraft(),
    });

    expect(rows).toEqual([
      {
        blind_id: "blind-1",
        reviewer_slot: "primary",
        reviewer_id: "educator-a",
        selected_labels: {
          answer_state: "unresolved",
          decision_context: "struggle",
          response_purpose: "instruction",
          allowed_tools: ["prompt_decoding_strategy", "prompt_phonetic_sound"],
          forced_tool: null,
          answer_may_be_revealed: false,
          growth_feedback_allowed: false,
          maximum_spoken_words: 20,
        },
        notes: "Independent judgment.",
      },
    ]);
    expect(scoreRowsToJsonl(rows).split("\n")).toHaveLength(2);
    expect(scoreRowsToJsonl(rows)).not.toContain("allowedToolsConfirmed");
  });

  it("combines complete role files and rejects the same person in both roles", () => {
    const primary = makeBundle("primary", ["blind-1", "blind-2"]);
    const secondary = makeBundle("secondary", ["blind-2"]);
    const primaryText = scoreRowsToJsonl(scoreRows(primary, "educator-a"));
    const secondaryText = scoreRowsToJsonl(scoreRows(secondary, "educator-b"));

    const combined = mergeReviewerScoreFiles(
      primaryText,
      secondaryText,
      primary,
      secondary,
    );
    const combinedRows = parseScoreJsonl(combined);
    expect(combinedRows).toHaveLength(3);
    expect(combinedRows.map((row) => row.reviewer_slot)).toEqual([
      "primary",
      "primary",
      "secondary",
    ]);

    expect(() =>
      mergeReviewerScoreFiles(
        primaryText,
        scoreRowsToJsonl(scoreRows(secondary, "EDUCATOR-A")),
        primary,
        secondary,
      ),
    ).toThrow("different reviewer IDs");
  });

  it("rejects a role file with missing assignment coverage", () => {
    const primary = makeBundle("primary", ["blind-1", "blind-2"]);
    const secondary = makeBundle("secondary", ["blind-2"]);
    const incompletePrimary = scoreRowsToJsonl(
      scoreRows(makeBundle("primary", ["blind-1"]), "educator-a"),
    );

    expect(() =>
      mergeReviewerScoreFiles(
        incompletePrimary,
        scoreRowsToJsonl(scoreRows(secondary, "educator-b")),
        primary,
        secondary,
      ),
    ).toThrow("needs 2 rows");
  });

  it("restores only progress tied to the same packet and assigned blind IDs", () => {
    const bundle = makeBundle("primary", ["blind-1"]);
    const serialized = serializeSavedProgress(
      bundle,
      "educator-a",
      true,
      {
        "blind-1": completeDraft(),
        "stale-blind-id": completeDraft(),
      },
      new Date("2026-08-29T12:00:00.000Z"),
    );
    const restored = parseSavedProgress(serialized, bundle);

    expect(restored?.reviewer_id).toBe("educator-a");
    expect(Object.keys(restored?.drafts ?? {})).toEqual(["blind-1"]);

    const differentPacket = {
      ...bundle,
      source_packet_sha256: "b".repeat(64),
    };
    expect(parseSavedProgress(serialized, differentPacket)).toBeNull();
  });
});
