# Phase 4 Regular-tutor model decision

Status: **KEEP GEMINI / SYNTHETIC BENCHMARK COMPLETE / HUMAN AND LIVE EVIDENCE PENDING**  
Recorded: 2026-08-17  
Production control: `gemini-3.7-flash`, thinking `medium`, Interactions API  
Challengers: `gpt-5.6-luna` low and `gemini-3.5-flash-lite` minimal

## Decision

Keep Gemini 3.7 Flash as the Regular tutor control. Keep Luna and Flash-Lite experiment weights
at zero. The exact 2,160-observation comparison is complete, but neither challenger is
promotable: human quality and live recovery evidence are absent, Flash-Lite missed semantic and
fallback gates, and Luna did not meet its raw task-benefit rule.

## Engineering evidence completed

- All current providers return one strict `TutorDecision` and use the same semantic validator.
- Gemini uses stateless Interactions structured output; Luna uses a compact Responses JSON schema
  followed by authoritative Pydantic and canonical per-tool validation; Flash-Lite reuses the
  same Gemini adapter. `store=false` and no hosted tools are configured.
- Invalid model arguments are replaced by a fully server-owned fallback before tool execution.
- Story generation has separate model settings and a call-level isolation test.
- The frozen corpus contains 240 sanitized scenarios across every declared axis, requires three
  replicates, and includes 40 story-context prompt-injection cases.
- The current v3.0.0 contract replaces Gemini 3.6 with GA Gemini 3.7 while preserving the
  historical v1/v2 manifests byte-for-byte. The full matched benchmark completed as run
  `regular-5479e200e6b4`: 240 scenarios × 3 replicates × 3 arms, with every controlled-integrity
  gate passing and no selective row replacement.
- Gemini and Luna passed the frozen schema, semantic, forced-tool, fallback, provider-margin,
  invalid-execution, and machine-safety gates. Flash-Lite passed schema and forced-tool gates but
  missed semantic validity (711/720) and fallback (9/720). All arms had zero invalid-argument
  executions and zero critical safety failures.
- The generated blinded packet contains 75 matched items per arm with 20% secondary assignments.
  It is unscored, so quality noninferiority remains unknown. Exact metrics and artifact hashes are
  recorded in `phase4_regular_three_arm_baseline_2026-08-17.md`.
- Deterministic scoring, versioned pricing, blinded rubrics, confidence intervals, review
  agreement, opaque artifact references, and segment reporting are checked in.
- Every delivered Regular intervention can emit one content-free outcome linked to its decision
  event ID. Only local-ASR scorer recovery is accepted; censored disconnects are omitted. A
  strict converter and live analyzer report recovery confidence bounds separately from offline
  model quality.
- Runtime route labels now match the frozen benchmark arms exactly, and every live outcome
  preserves both the completed Phase 3 rollout and the separate Phase 4 experiment stage. The
  pending live audit rejects arbitrary or mislabeled dark/internal/5%/20%/50% weights.
- The optional rescue round is separately attributable as Luna `medium` and Flash-Lite `low`;
  ad hoc arm mixtures are rejected and runtime rescue labels cannot masquerade as product-
  default evidence.

## Evidence not yet collected

- Frozen pre-migration output captures for the July preview Gemini path and the historical
  `gpt-4o-mini` path; neither is represented as benchmark evidence in the checked-in corpus.
- At least 75 blinded human-reviewed outputs per arm and 20% double scoring.
- Privacy-approved internal use and a 5% consented live canary.
- Recovery and end-to-end TTS latency confidence intervals.
- An owner-preregistered minimum number of live recovery observations per arm; the checked-in
  v1 threshold intentionally omits this value and therefore fails live promotion closed.
- Owner-approved maximum cost per intervention and explicit model-swap approval.

The external sanitized synthetic model benchmark is represented by this report. No shadow child
traffic, production experiment, or child pilot is represented.

## Rollback configuration

Keep the benchmark dark:

```text
REGULAR_TUTOR_EXPERIMENT_ENABLED=false
REGULAR_TUTOR_EXPERIMENT_STAGE=disabled_validation
REGULAR_TUTOR_LUNA_WEIGHT=0
REGULAR_TUTOR_FLASH_LITE_WEIGHT=0
REGULAR_TUTOR_LUNA_REASONING_EFFORT=low
REGULAR_TUTOR_FLASH_LITE_THINKING_LEVEL=minimal
REGULAR_TUTOR_PROVIDER=gemini
GEMINI_TUTOR_MODEL=gemini-3.7-flash
GEMINI_TUTOR_THINKING_LEVEL=medium
```

If the typed Gemini control itself must be rolled back, use the tested OpenAI structured
rollback provider with `OPENAI_TUTOR_MODEL=gpt-4o-mini`. A challenger can enter production
only after offline promotion, staged live gates, a signed evidence report, and explicit model
swap approval.
