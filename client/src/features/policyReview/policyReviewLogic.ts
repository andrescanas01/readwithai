import {
  BlindedReviewBundleSchema,
  PolicyLabelReviewScoreSchema,
  SavedReviewProgressSchema,
  type BlindedReviewBundle,
  type PolicyLabelReviewScore,
  type ReviewDraft,
  type ReviewerSlot,
  type SavedReviewProgress,
} from "./policyReviewSchema";

export type ReviewDrafts = Record<string, ReviewDraft>;

export interface DraftIssue {
  field:
    | "answerState"
    | "decisionContext"
    | "responsePurpose"
    | "allowedTools"
    | "forcedTool"
    | "answerMayBeRevealed"
    | "growthFeedbackAllowed"
    | "maximumSpokenWords";
  message: string;
}

export function getReviewerIdError(reviewerId: string): string | null {
  const normalized = reviewerId.trim();
  if (!normalized) {
    return "Enter a pseudonymous reviewer ID.";
  }
  if (!/^[a-z0-9][a-z0-9_-]{2,63}$/i.test(normalized)) {
    return "Use 3–64 letters, numbers, hyphens, or underscores.";
  }
  return null;
}

export function getDraftIssues(draft: ReviewDraft): DraftIssue[] {
  const issues: DraftIssue[] = [];
  if (!draft.answerState) {
    issues.push({ field: "answerState", message: "Choose the answer state." });
  }
  if (!draft.decisionContext) {
    issues.push({
      field: "decisionContext",
      message: "Choose the decision context.",
    });
  }
  if (!draft.responsePurpose) {
    issues.push({
      field: "responsePurpose",
      message: "Choose the response purpose.",
    });
  }
  if (!draft.allowedToolsConfirmed) {
    issues.push({
      field: "allowedTools",
      message: "Confirm the complete set of allowed actions, even if it is empty.",
    });
  }
  if (!draft.forcedTool) {
    issues.push({
      field: "forcedTool",
      message: "Choose a required action or explicitly choose none.",
    });
  }
  if (
    draft.forcedTool !== "" &&
    draft.forcedTool !== "none" &&
    !draft.allowedTools.includes(draft.forcedTool)
  ) {
    issues.push({
      field: "forcedTool",
      message: "A required action must also be included in allowed actions.",
    });
  }
  if (draft.answerMayBeRevealed === null) {
    issues.push({
      field: "answerMayBeRevealed",
      message: "Choose whether the answer may be revealed.",
    });
  }
  if (draft.growthFeedbackAllowed === null) {
    issues.push({
      field: "growthFeedbackAllowed",
      message: "Choose whether growth feedback is allowed.",
    });
  }
  if (draft.maximumSpokenWords === null) {
    issues.push({
      field: "maximumSpokenWords",
      message: "Choose the maximum spoken-word budget.",
    });
  }
  return issues;
}

export function isDraftComplete(draft: ReviewDraft | undefined): boolean {
  return draft !== undefined && getDraftIssues(draft).length === 0;
}

export function completedAssignmentCount(
  bundle: BlindedReviewBundle,
  drafts: ReviewDrafts,
): number {
  return bundle.assignments.reduce(
    (count, assignment) =>
      count + (isDraftComplete(drafts[assignment.blind_id]) ? 1 : 0),
    0,
  );
}

export function buildScoreRows(
  bundle: BlindedReviewBundle,
  reviewerId: string,
  drafts: ReviewDrafts,
): PolicyLabelReviewScore[] {
  const idError = getReviewerIdError(reviewerId);
  if (idError) {
    throw new Error(idError);
  }

  return bundle.assignments.map((assignment) => {
    const draft = drafts[assignment.blind_id];
    if (!draft) {
      throw new Error(`Assignment ${assignment.blind_id} has not been reviewed.`);
    }
    const issues = getDraftIssues(draft);
    if (issues.length > 0) {
      throw new Error(
        `Assignment ${assignment.blind_id} is incomplete: ${issues[0].message}`,
      );
    }

    if (
      !draft.answerState ||
      !draft.decisionContext ||
      !draft.responsePurpose ||
      draft.forcedTool === "" ||
      draft.answerMayBeRevealed === null ||
      draft.growthFeedbackAllowed === null ||
      draft.maximumSpokenWords === null
    ) {
      throw new Error(`Assignment ${assignment.blind_id} is incomplete.`);
    }

    return PolicyLabelReviewScoreSchema.parse({
      blind_id: assignment.blind_id,
      reviewer_slot: bundle.reviewer_slot,
      reviewer_id: reviewerId.trim(),
      selected_labels: {
        answer_state: draft.answerState,
        decision_context: draft.decisionContext,
        response_purpose: draft.responsePurpose,
        allowed_tools: [...draft.allowedTools].sort(),
        forced_tool: draft.forcedTool === "none" ? null : draft.forcedTool,
        answer_may_be_revealed: draft.answerMayBeRevealed,
        growth_feedback_allowed: draft.growthFeedbackAllowed,
        maximum_spoken_words: draft.maximumSpokenWords,
      },
      notes: draft.notes.trim(),
    });
  });
}

export function scoreRowsToJsonl(rows: PolicyLabelReviewScore[]): string {
  return `${rows.map((row) => JSON.stringify(row)).join("\n")}\n`;
}

export function parseScoreJsonl(text: string): PolicyLabelReviewScore[] {
  const lines = text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  if (lines.length === 0) {
    throw new Error("The score file is empty.");
  }
  return lines.map((line, index) => {
    let parsed: unknown;
    try {
      parsed = JSON.parse(line);
    } catch {
      throw new Error(`Line ${index + 1} is not valid JSON.`);
    }
    const result = PolicyLabelReviewScoreSchema.safeParse(parsed);
    if (!result.success) {
      throw new Error(`Line ${index + 1} does not match the score schema.`);
    }
    return result.data;
  });
}

function validateRoleScoreRows(
  rows: PolicyLabelReviewScore[],
  bundle: BlindedReviewBundle,
  expectedSlot: ReviewerSlot,
): string {
  if (bundle.reviewer_slot !== expectedSlot) {
    throw new Error(`Loaded ${expectedSlot} bundle has the wrong role.`);
  }
  if (rows.length !== bundle.assignment_count) {
    throw new Error(
      `The ${expectedSlot} file needs ${bundle.assignment_count} rows; it has ${rows.length}.`,
    );
  }
  const expectedIds = new Set(
    bundle.assignments.map((assignment) => assignment.blind_id),
  );
  const keys = rows.map((row) => `${row.reviewer_slot}:${row.blind_id}`);
  if (new Set(keys).size !== rows.length) {
    throw new Error(`The ${expectedSlot} file contains duplicate assignments.`);
  }
  if (
    rows.some(
      (row) =>
        row.reviewer_slot !== expectedSlot || !expectedIds.has(row.blind_id),
    )
  ) {
    throw new Error(`The ${expectedSlot} file does not match its assignment bundle.`);
  }
  const reviewerIds = new Set(rows.map((row) => row.reviewer_id));
  if (reviewerIds.size !== 1) {
    throw new Error(`The ${expectedSlot} file must use one stable reviewer ID.`);
  }
  const reviewerId = rows[0]?.reviewer_id;
  if (!reviewerId) {
    throw new Error(`The ${expectedSlot} file has no reviewer ID.`);
  }
  return reviewerId;
}

export function mergeReviewerScoreFiles(
  primaryText: string,
  secondaryText: string,
  primaryBundle: BlindedReviewBundle,
  secondaryBundle: BlindedReviewBundle,
): string {
  if (
    primaryBundle.source_packet_sha256 !==
    secondaryBundle.source_packet_sha256
  ) {
    throw new Error("The reviewer bundles come from different source packets.");
  }
  const primaryRows = parseScoreJsonl(primaryText);
  const secondaryRows = parseScoreJsonl(secondaryText);
  const primaryId = validateRoleScoreRows(
    primaryRows,
    primaryBundle,
    "primary",
  );
  const secondaryId = validateRoleScoreRows(
    secondaryRows,
    secondaryBundle,
    "secondary",
  );
  if (primaryId.trim().toLocaleLowerCase() === secondaryId.trim().toLocaleLowerCase()) {
    throw new Error("Primary and secondary reviews must use different reviewer IDs.");
  }

  const primaryById = new Map(primaryRows.map((row) => [row.blind_id, row]));
  const secondaryById = new Map(
    secondaryRows.map((row) => [row.blind_id, row]),
  );
  const orderedRows = [
    ...primaryBundle.assignments.map((assignment) => {
      const row = primaryById.get(assignment.blind_id);
      if (!row) {
        throw new Error(`Missing primary score for ${assignment.blind_id}.`);
      }
      return row;
    }),
    ...secondaryBundle.assignments.map((assignment) => {
      const row = secondaryById.get(assignment.blind_id);
      if (!row) {
        throw new Error(`Missing secondary score for ${assignment.blind_id}.`);
      }
      return row;
    }),
  ];
  return scoreRowsToJsonl(orderedRows);
}

export function reviewStorageKey(bundle: BlindedReviewBundle): string {
  return [
    "readwithai",
    "policy-review",
    "v1",
    bundle.reviewer_slot,
    bundle.source_packet_sha256.slice(0, 16),
  ].join(".");
}

export function parseSavedProgress(
  raw: string | null,
  bundle: BlindedReviewBundle,
): SavedReviewProgress | null {
  if (!raw) {
    return null;
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return null;
  }
  const result = SavedReviewProgressSchema.safeParse(parsed);
  if (!result.success) {
    return null;
  }
  if (
    result.data.bundle_version !== bundle.bundle_version ||
    result.data.source_packet_sha256 !== bundle.source_packet_sha256 ||
    result.data.reviewer_slot !== bundle.reviewer_slot
  ) {
    return null;
  }

  const allowedIds = new Set(
    bundle.assignments.map((assignment) => assignment.blind_id),
  );
  const drafts = Object.fromEntries(
    Object.entries(result.data.drafts).filter(([blindId]) =>
      allowedIds.has(blindId),
    ),
  );
  return { ...result.data, drafts };
}

export function serializeSavedProgress(
  bundle: BlindedReviewBundle,
  reviewerId: string,
  independenceConfirmed: boolean,
  drafts: ReviewDrafts,
  now: Date = new Date(),
): string {
  return JSON.stringify(
    SavedReviewProgressSchema.parse({
      storage_version: "policy-review-progress-v1",
      bundle_version: bundle.bundle_version,
      source_packet_sha256: bundle.source_packet_sha256,
      reviewer_slot: bundle.reviewer_slot,
      reviewer_id: reviewerId,
      independence_confirmed: independenceConfirmed,
      drafts,
      updated_at: now.toISOString(),
    }),
  );
}

export function parseBlindedBundle(value: unknown): BlindedReviewBundle {
  return BlindedReviewBundleSchema.parse(value);
}
