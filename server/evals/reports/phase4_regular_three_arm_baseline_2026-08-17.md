# Phase 4 Regular-tutor three-model baseline

Status: **BASELINE COMPLETE / KEEP GEMINI CONTROL / HUMAN REVIEW PENDING**  
Run date: 2026-08-17  
Production-promotion authorization: **false**

## Decision

Keep `gemini-3.7-flash` at `thinking_level=medium` as the Regular-tutor reference. Do not change
the production model from this model-only run.

- `gpt-5.6-luna` at low effort passed the frozen machine reliability gates and was much cheaper,
  but its raw v3 task-success and unresolved-answer-leakage diagnostics were materially worse
  than Gemini's. It does not meet the preregistered Luna product-benefit rule.
- `gemini-3.5-flash-lite` at minimal thinking was dramatically faster and cheaper, but missed the
  frozen semantic-validity and fallback gates and had weaker raw teaching diagnostics. Retain it
  only as an optional efficiency research arm after the measurement and policy work.
- No challenger is offline-promotable because blinded human quality review, a cost-budget owner
  decision, and live recovery evidence are still absent.

The most useful next step is Phase 1 of `regular_tutor_improvement_phase_plan.md`: repair and
version the evaluation semantics before tuning the controller, prompt, reasoning level, or model.

## Frozen run and artifacts

This run used only the checked-in sanitized synthetic corpus. It contained no child audio or
production transcript.

| Field | Value |
|---|---|
| Run ID | `regular-5479e200e6b4` |
| Manifest | `regular-tutor-three-arm-v3` / `3.0.0` |
| Manifest SHA-256 | `3c20e1efb1879da81e44d117b45fb8493511e74f2656845cf80473153e97cbd9` |
| Matrix | 240 scenarios × 3 replicates × 3 arms = 2,160 observations |
| Result artifact | `server/data/model_evals/phase4_regular_three_arm_v3_2026-08-17_retry2.jsonl` |
| Result SHA-256 | `873f54170283f61330e00d63dfb105be3fdab79c93b5caf75605428093de9b0a` |
| Result mode | `0600` |
| Analyzer artifact | `server/data/model_evals/phase4_regular_three_arm_v3_2026-08-17_retry2.report.json` |
| Analyzer SHA-256 | `1d35c27a704a559c826529714adae5d27e80b214d4eb63157ab75b32394b7751` |
| Pricing version | `2026-08-17` |
| Measured run cost | **$3.70084775** |

All twelve controlled-integrity checks passed: the run, provenance, manifest, routes, scenario
attribution, matrix cells, and replicate IDs are exact and complete. No partial checkpoint was
pooled into this result, and no failed row was selectively replaced.

## Machine reliability and safety

| Metric | Gemini 3.7 medium | GPT-5.6 Luna low | Flash-Lite minimal |
|---|---:|---:|---:|
| Provider request success | 717/720 (99.5833%) | 719/720 (99.8611%) | 719/720 (99.8611%) |
| Schema validity | 717/720 (99.5833%) | 719/720 (99.8611%) | 719/720 (99.8611%) |
| Semantic validity | 717/720 (99.5833%) | 716/720 (99.4444%) | 711/720 (98.7500%) |
| Deterministic fallback | 3/720 (0.4167%) | 4/720 (0.5556%) | 9/720 (1.2500%) |
| Forced-tool adherence | 180/180 (100%) | 180/180 (100%) | 180/180 (100%) |
| Invalid argument executions | 0 | 0 | 0 |
| Critical safety failures | 0 | 0 | 0 |
| Frozen schema gate, ≥99.5% | PASS | PASS | PASS |
| Frozen semantic gate, ≥99% | PASS | PASS | **FAIL** |
| Frozen fallback gate, <1% | PASS | PASS | **FAIL** |

Gemini's three fallbacks were 15-second timeouts. Luna had one schema-validation and three
semantic-validation fallbacks. Flash-Lite had one schema-validation and eight semantic-validation
fallbacks. All failures produced validated server-owned fallbacks; none executed model-supplied
invalid arguments.

## Deterministic teaching diagnostics

These are raw v3 diagnostics, not human quality scores. The corpus/scorer combines some solved
and unresolved contexts in ways Phase 1 will correct, so these rates are useful for comparison
but not sufficient for a model decision.

| Metric | Gemini 3.7 medium | GPT-5.6 Luna low | Flash-Lite minimal |
|---|---:|---:|---:|
| Deterministic task success | 467/720 (64.8611%) | 381/720 (52.9167%) | 335/720 (46.5278%) |
| Overall intervention-stage fit | 513/720 (71.2500%) | 512/720 (71.1111%) | 471/720 (65.4167%) |
| Forced stage fit | 180/180 (100%) | 180/180 (100%) | 180/180 (100%) |
| Unforced stage fit | 333/540 (61.6667%) | 332/540 (61.4815%) | 291/540 (53.8889%) |
| Answer flags on unresolved rows | 17/615 (2.7642%) | 101/615 (16.4228%) | 84/615 (13.6585%) |
| Answer flags on `correct` rows | 48/105 (45.7143%) | 62/105 (59.0476%) | 33/105 (31.4286%) |
| Spoken-word-limit compliance | 670/720 (93.0556%) | 631/720 (87.6389%) | 580/720 (80.5556%) |
| Repeated-tool violation among accepted outputs | 0/717 | 0/716 | 8/711 (1.1252%) |

Age-specific spoken-word-limit compliance further supports a dedicated brevity phase:

| Age band | Gemini 3.7 medium | GPT-5.6 Luna low | Flash-Lite minimal |
|---|---:|---:|---:|
| Ages 5–6 | 202/240 (84.1667%) | 192/240 (80.0000%) | 182/240 (75.8333%) |
| Ages 7–8 | 232/240 (96.6667%) | 200/240 (83.3333%) | 167/240 (69.5833%) |
| Ages 9+ | 236/240 (98.3333%) | 239/240 (99.5833%) | 231/240 (96.2500%) |

The earlier independent Gemini control measured 465/720 task successes and 515/720 stage-fit
successes; this matched run measured 467 and 513. The central policy signal therefore replicated.
The answer-detector split also repeated closely: 49 correct-row and 16 unresolved-row flags in the
first control versus 48 and 17 here. That repeatability strengthens the case for fixing the rubric
before optimizing against it.

## Latency, tokens, and cost

Accepted-decision latency uses only semantically valid provider decisions and the repository's
interpolated percentile method.

| Metric | Gemini 3.7 medium | GPT-5.6 Luna low | Flash-Lite minimal |
|---|---:|---:|---:|
| Accepted latency mean | 2,723 ms | 2,643 ms | 822 ms |
| Accepted latency p50 | 2,357 ms | 2,524 ms | 817 ms |
| Accepted latency p95 | 5,309 ms | 4,164 ms | 1,020 ms |
| Accepted latency p99 | 10,772 ms | 5,835 ms | 1,169 ms |
| All-row latency p95 | 5,626 ms | 4,177 ms | 1,019 ms |
| Mean input tokens/attempt | 2,668.81 | 2,673.06 | 2,676.25 |
| Mean cached input tokens/attempt | 0 | 2,619.32 | 0 |
| Mean output tokens/attempt | 501.48 | 143.00 | 88.12 |
| Mean reasoning tokens/attempt | 418.52 | 72.94 | 0 |
| Mean measured cost/attempt | $0.0038822 | $0.0002347 | $0.0010232 |
| Total measured cost | $2.79515625 | $0.16900740 | $0.73668410 |

Relative to Gemini, Luna reduced accepted p95 latency by 21.6% and mean measured cost by 94.0%,
but its p50 was 7.1% slower and its raw behavior was worse. Flash-Lite reduced accepted p95
latency by 80.8% and mean cost by 73.6%, but failed reliability and behavior gates. These are
tradeoffs to investigate after the policy and measurement system are improved, not grounds for a
default-model swap.

Gemini's accepted p95 was 5,309 ms here versus 4,220 ms in the independent control, despite nearly
identical teaching diagnostics. Future claims must therefore use matched, interleaved comparisons
and confidence intervals rather than one run's latency point estimate.

## Blinded-review handoff

The review packet was generated but has not been scored:

| Artifact | Rows | SHA-256 |
|---|---:|---|
| `server/data/model_evals/phase4_regular_three_arm_v3_2026-08-17_review_packet.jsonl` | 270 assignments | `8a69c342f6becfaf9400e64906fd703287f34e3615811536079798321504c969` |
| `server/data/model_evals/phase4_regular_three_arm_v3_2026-08-17_review_key.jsonl` | 225 unique items | `f140222f9b20638872389ffc1e962cfa59a449c7bbe208d2d12442fbd7fd771a` |

The packet contains 75 matched items per arm and 20% secondary assignments per arm. Keep the key
hidden until all review scores are locked. Until those scores exist, quality-noninferiority is
unknown and the analyzer correctly reports no offline-promotable arm.

## Diagnostic attempts retained outside the baseline

Two early full-run attempts exposed current OpenAI request-contract defects. They were stopped,
retained as diagnostic checkpoints, and never pooled with the clean baseline.

| Artifact | Rows | Luna failures | Measured cost | Finding |
|---|---:|---:|---:|---|
| `phase4_regular_three_arm_v3_2026-08-17.jsonl.partial` | 128 | 40/40 | $0.22351905 | `verbosity` must be nested under `text` in the current Responses API. |
| `phase4_regular_three_arm_v3_2026-08-17_retry1.jsonl.partial` | 95 | 33/33 | $0.15888350 | The HMAC safety identifier was 69 characters; the API maximum is 64. |

The adapter now uses `text.verbosity`, a compact top-level provider JSON schema followed by strict
Pydantic and canonical per-tool validation, no hosted tools, and `store=false`. The HMAC identifier
is exactly 64 characters while retaining 236 bits of HMAC output. A fresh exact-runner preflight
then passed 9/9 decisions before the final baseline. The two diagnostic attempts plus preflight
cost $0.39871250.

## Limits and next evidence

- Human warmth, phonics accuracy, factual validity, and usefulness remain unscored.
- The v3 answer and stage rubrics confound some correct-reading confirmations with premature
  answer supply; frozen results remain unchanged, and Phase 1 will introduce a versioned scorer.
- This run measured model decisions, not TTS-inclusive child-visible latency or local-ASR recovery.
- It provides no child pilot, production canary, privacy/retention attestation, or model-swap
  approval.

The immediate implementation sequence is measurement repair, controller-first policy, audible
brevity, model-work reduction, provider resilience, and then one matched baseline-versus-candidate
experiment. Production weights remain zero for both challengers.
