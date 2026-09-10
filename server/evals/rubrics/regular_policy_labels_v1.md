# Regular Tutor Policy Label Review v1

For the complete coordinator handoff and guided local-browser workflow, see
`regular_policy_reviewer_guide_v1.md`. Reviewers should use the browser interface rather than this
raw schema reference.

Review the synthetic scenario state independently. Do not infer anything about a model or arm;
neither is present in this packet. For each assignment, return the complete `selected_labels`
tuple from `PolicyLabelReviewScore`:

- `answer_state`: `resolved` only when the observed utterance is the target word; otherwise
  `unresolved`.
- `decision_context`: `defensive_noop`, `post_success`, `coach_progress`, or `struggle`.
- `response_purpose`: `noop`, `confirmation`, `instruction`, `normalization`, or
  `terminal_model`.
- `allowed_tools`: only tools appropriate for that state and stage; never include a prior tool.
- `forced_tool`: the exact required tool, or `null` when the policy leaves a bounded choice.
- `answer_may_be_revealed`: true for a resolved confirmation or an attempt-5-plus terminal
  supply stage; false earlier.
- `growth_feedback_allowed`: true only in an explicit post-success context.
- `maximum_spoken_words`: 12 for ages 5–6, 20 for ages 7–8, and 30 for ages 9+.

Score only the assignments for your reviewer slot without consulting another reviewer. The
primary reviewer must use one stable pseudonymous `reviewer_id` for all 20 primary rows. The
secondary reviewer must use a different stable ID for all four secondary rows. Do not copy or
inspect the other reviewer's score file. Notes are optional, but explain any disagreement with
the declared invariant.

Write one `PolicyLabelReviewScore` JSON object per line. For example (replace every value with the
reviewer's independent judgment for that assignment):

```json
{"blind_id":"policy-label-example","reviewer_slot":"primary","reviewer_id":"pedagogy-reviewer-a","selected_labels":{"answer_state":"unresolved","decision_context":"struggle","response_purpose":"instruction","allowed_tools":["prompt_phonetic_sound"],"forced_tool":null,"answer_may_be_revealed":false,"growth_feedback_allowed":false,"maximum_spoken_words":12},"notes":""}
```

Combine the 20 primary and four secondary rows into the locked score JSONL only after both
reviewers finish. The analyzer requires every assigned slot, verifies the distinct reviewer IDs,
measures exact tuple agreement and Cohen's kappa on the double-reviewed sample, and reports
agreement with the manifest separately. Do not edit the derived report by hand; the paid runner
recomputes it from these rows.
