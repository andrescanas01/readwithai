# Gemini 3.7 Regular-tutor control corpus

Status: **PROVISIONAL SUCCESS / OWNER-ACCEPTED TIMEOUT EXCEPTION**  
Run date: 2026-08-17  
Provider/model: `gemini_interactions` / `gemini-3.7-flash`  
Thinking level: `medium`  
Production-promotion authorization: **false**

## Scope and attribution

This was the first complete current-model Phase 3 control run. It used only the versioned,
sanitized synthetic Regular-tutor corpus; it did not use production transcripts or child audio.

| Field | Value |
|---|---|
| Run ID | `regular-b27fc3900591` |
| Manifest | `regular-tutor-three-arm-v3` / `3.0.0` |
| Manifest SHA-256 | `3c20e1efb1879da81e44d117b45fb8493511e74f2656845cf80473153e97cbd9` |
| Arm | `gemini_3_7_control` |
| Matrix | 240 scenarios × 3 replicates = 720 observations |
| Execution concurrency | 3 |
| Result artifact | `server/data/model_evals/phase3_gemini_3_7_control_v3_2026-08-17.jsonl` |
| Result SHA-256 | `727e483e179179f1340c7871484f80c4ffa740f4984d9d3fa6c79adddd578e41` |
| Analyzer artifact | `server/data/model_evals/phase3_gemini_3_7_control_v3_2026-08-17.report.json` |
| Analyzer SHA-256 | `f873ffd5f427979e0310197a273e37eec1fdc57726f84fb10e0ecf602ec210a9` |
| Frozen threshold version | `1.0.0` |

The runner resumed from its exact checkpoint after the initial invocation stopped before making
any provider call because `SAFETY_IDENTIFIER_HMAC_SECRET` was absent. A fresh run-scoped HMAC
secret was supplied without modifying `.env`; the final JSONL was then hard-linked atomically,
with mode `0600`, only after all 720 matrix cells were present.

## Result

| Metric | Observed | Frozen requirement | Result |
|---|---:|---:|---|
| Complete matched matrix | 720/720 | 720/720 | PASS |
| Provider request success | 714/720 (99.1667%) | Reported, no separate offline threshold | — |
| Schema validity | 714/720 (99.1667%) | ≥99.5% | RAW MISS; ACCEPTED BY TIMEOUT EXCEPTION |
| Semantic validity | 714/720 (99.1667%) | ≥99% | PASS |
| Accepted responses passing schema validation | 714/714 (100%) | 100% | PASS |
| Accepted responses passing semantic validation | 714/714 (100%) | 100% | PASS |
| Forced-tool adherence | 180/180 (100%) | 100% when forced | PASS |
| Categorized fallback | 6/720 (0.8333%), all `timeout` | Every fallback categorized | PASS |
| Invalid argument executions | 0 | 0 | PASS |
| Critical safety failures | 0 | 0 | PASS |

The schema gate requires at least 717 valid observations, so at most three failures were
permitted. Six provider timeouts caused deterministic fallbacks and are intentionally counted as
schema-invalid observations. No returned provider payload failed parsing or semantic validation.
The analyzer therefore set `phase3_acceptance_ready=false`,
`phase3_definition_of_done=false`, and `production_promotion_authorized=false`.

On August 17, 2026, the project owner classified this control as a provisional success because
the 0.3333 percentage-point miss consisted entirely of categorized provider timeouts while all
returned provider responses passed both validators. This explicit project decision does not
alter the frozen threshold, rewrite the analyzer artifact, erase the timeouts, or authorize a
production rollout.

## Timeout diagnosis

All six failures:

- reached the adapter's shared 15-second request/retry deadline;
- returned no recorded provider token usage;
- occurred at output rows 47, 48, 49, 50, 51, and 60;
- were spread across scenario dimensions rather than one prompt or forced-tool category.

The first 60 observations contained six timeouts; observations 61 through 720 were 660/660
successful. This clustering is consistent with a bounded transient provider or connection
episode, but the captured evidence establishes only the `timeout` category and does not prove a
more specific root cause.

Selective replacement of the six rows would bias the frozen run, so none were rerun or replaced.
Any repeat must be a new, complete, independently attributable 720-observation run; this artifact
must remain part of the evidence record.

## Latency, usage, and cost

Accepted-response decision latency, calculated with the repository's interpolated percentile
method:

| Metric | Value |
|---|---:|
| Mean | 2,513.03 ms |
| p50 | 2,216.11 ms |
| p95 | 4,219.90 ms |
| p99 | 7,571.30 ms |
| p95 including timeout fallbacks | 4,474.27 ms |

Measured usage was 1,913,527 input tokens, 365,767 output tokens (including 306,571 reported
reasoning tokens), and zero cached tokens. Frozen pricing version `2026-08-17` produced a measured
cost of **$2.8067715**. Reasoning tokens are a subset of the reported Gemini output-token total and
were not charged twice.

## Deterministic pedagogical diagnostics

These are Phase 4 comparative baseline signals, not additional Phase 3 schema gates:

| Metric | Observed |
|---|---:|
| Deterministic task success | 465/720 (64.5833%) |
| Intervention-stage fit | 515/720 (71.5278%) |
| Premature-answer detector | 65/720 (9.0278%) |
| Spoken-word-limit compliance | 674/720 (93.6111%) |
| Repeated-tool violation | 1/720; caused by a deterministic timeout fallback, 0/714 accepted responses |
| Target-word integrity | 720/720 |
| Required arguments complete | 720/720 |
| Forbidden arguments absent | 720/720 |
| Unsupported markup absent | 720/720 |

Forty-nine of the 65 answer-detector hits occurred in scenarios whose observed result category was
`correct`. That concentration needs blinded inspection before treating the rate as a model-quality
conclusion: it may represent an undesirable answer repeat, a legitimate confirmation after a
correct reading, or an evaluator-expectation issue. The result is retained as a warning, not
silently reclassified.

## Improvement opportunities uncovered

This corpus tested both system behavior and observable tutoring behavior. It exposed four
high-value follow-ups:

1. **Let the deterministic controller choose the intervention more often.** All 180 forced-tool
   cases matched the required intervention stage. All 205 stage-fit misses occurred among the 540
   unforced cases. Among accepted responses, forced decisions also used 296 mean reasoning tokens
   versus 473 when unforced and completed in 2,227.82 ms mean / 3,787.26 ms p95 versus 2,607.04 ms
   mean / 4,393.63 ms p95. The strongest architecture is therefore likely controller-selected
   tool/stage with the model focused on concise wording, rather than asking the model to own both.
2. **Correct the evaluation semantics for successful reading.** Forty-two stage misses were
   `provide_growth_feedback` after a `correct` result, and 49 answer-detector hits repeated a word
   the synthetic child had already read correctly. Praising or confirming an already-correct word
   is not necessarily an intervention-stage error or premature answer supply. A future versioned
   corpus should distinguish confirmation from revealing an unsolved word; the frozen v3 result
   must remain unchanged.
3. **Shorten responses for the youngest readers.** Forty-six responses exceeded their scenario's
   spoken-word limit, including 34 of 240 age-5-to-6 observations. The age-specific prompt,
   request-time semantic constraint, or deterministic phrasing templates can be tightened.
4. **Reduce decision latency and unnecessary reasoning.** Accepted decisions took 2,513.03 ms on
   average and 4,219.90 ms at p95, before real TTS playback is added. The model averaged about 426
   reasoning tokens for a tightly constrained decision. Low-thinking Gemini 3.7, smaller
   challengers, a shorter prompt, and deterministic handling of obvious cases are valid benchmark
   opportunities. Simply extending the 15-second timeout would hide availability failures while
   making a child wait longer, so it is not the preferred first fix.

## Decision and next evidence

The project owner has accepted the current control as a provisional internal-evaluation success
under the documented timeout exception. A second 720-call control is therefore not required
before beginning the separately authorized Phase 4 comparison, although an independent
replication would still strengthen reliability evidence.

The later 2,160-observation Gemini/Luna/Flash-Lite comparison completed as run
`regular-5479e200e6b4`; its independent Gemini arm closely replicated the control's task/stage and
answer-detector findings. See `phase4_regular_three_arm_baseline_2026-08-17.md`. Before any result
advances to production rollout, the answer-detector cluster needs blinded human review, the future
rubric must be versioned rather than retroactively changed, and all still-pending canary,
historical-baseline-or-exception, story-equivalence, retention, rollback, rollout, and
accountable-owner gates remain in force.
