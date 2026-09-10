# ReadWithAI Regular Tutor Improvement Phase Plan

Status: Phases 1–5 and local Phase 7 implemented; Phase 6 no-network complete; human/external evidence pending  
Plan date: 2026-08-17  
Scope: first measurable improvement attempt after the Gemini 3.7 control corpus  
Production model-swap authorization: false

## Implementation status — 2026-08-18

The candidate is implemented behind `REGULAR_TUTOR_POLICY_VERSION=candidate_v1`, while
`baseline` remains the default. The constrained manifest/scorer, controller-first policy,
audible-budget enforcement, compact prompt/catalog path, provider resilience, matched runner,
analyzer, and local lifecycle soak are complete. The 480-observation no-network contract passed
all locally measurable candidate guardrails, and the 20-session local soak had zero late actions,
orphan tasks, or playback-echo scoring events.

This does not complete the plan's evidence gates. Independent reviewers must still complete the
scenario-label packet before any paid policy run can start. The 360-observation development
slice, 1,440-observation full comparison, and blinded output-quality review are not yet run.
The current analyzer decision is `evidence_gates_pending`, and production authorization remains
false. See `server/evals/reports/regular_policy_implementation_audit_2026-08-18.md` for the
requirement-by-requirement evidence ledger and immutable hashes.

## Purpose

Improve the Regular tutor based on what the 720-observation Gemini 3.7 control taught us,
without pretending the first iteration will eliminate every failure. This plan addresses five
findings:

1. The deterministic intervention controller should own more tool/stage choices.
2. The evaluation rubric misclassifies some reasonable behavior after a correct reading.
3. Tutor speech is too long too often, especially for ages 5–6.
4. Provider decisions use more latency, prompt tokens, and reasoning than this task should need.
5. Provider/API failures need earlier detection, better attribution, and faster child-safe
   recovery.

The work is successful when the candidate improves the measured product experience, satisfies
all safety and execution guardrails, and either meets most first-attempt targets or gives us an
unambiguous next experiment. A result of “better, but not yet at target” is useful evidence; a
result cannot be called better when the measurement definition changed silently.

## Executive recommendation

Use this order:

1. Finish and freeze the current three-model baseline.
2. Repair the evaluation semantics and version them.
3. Wire the existing deterministic intervention ladder into the normal Regular path.
4. Enforce age-specific concise speech on the actual audible response.
5. Reduce model work through constrained tools, shorter prompts, and measured effort/model
   variants.
6. Bound provider failures with preflight, specific telemetry, a shorter deadline, and a circuit
   breaker.
7. Compare the unchanged baseline and candidate in one matched, randomized experiment.

Measurement repair precedes product tuning. Otherwise, growth feedback after a correctly read
word can look like a regression, while a genuine premature reveal can be hidden inside the same
metric. Controller work precedes model tuning because forcing the correct stage already reduced
both behavioral variance and model reasoning in the control corpus.

### Recommended schedule and cost shape

| Phase | Focus | Estimated engineering effort | External-call shape |
|---|---|---:|---|
| 0 | Freeze three-model baseline | Complete | 2,160 observations plus bounded preflight |
| 1 | Repair/version measurement | Next; 2–3 days | No provider calls required for implementation |
| 2 | Controller-first policy | 3–5 days | No calls until contract tests pass |
| 3 | Audible brevity | 2–3 days | Included in the development slice |
| 4 | Latency/reasoning optimization | 2–4 days | Small predeclared configuration slices |
| 5 | Provider resilience | 2–3 days | Fault injection plus bounded live preflight |
| 6 | Matched evaluation | 2–3 days plus human review | 360-row development slice, then 1,440-row full comparison |
| 7 | Local soak/handoff | 1–2 days | Local by default; no production traffic |

Total first-pass engineering estimate: roughly 14–23 focused engineering days, excluding human
review scheduling. At the current Gemini control cost, the 1,800 observations across Phase 6's
development and full primary comparisons would be about $7 before savings from direct controller
paths. Set a not-to-exceed envelope of $12 for Phase 6 and recalculate it from the Phase 0 measured
reference configuration before authorizing external execution. The optional 720-row efficiency
arm requires separate authorization and is not included in that envelope.

## Scope and boundaries

### In scope

- Regular tutor policy, prompt, typed request contract, provider adapters, and telemetry.
- The synthetic Regular-tutor manifest, deterministic evaluation scorer, runner, analyzer, and
  blinded-review packet.
- Server-side tool/stage selection and deterministic wording for simple cases.
- Gemini 3.7 effort testing and a low-cost challenger only after its remaining measurement and
  human-review gates justify another arm.
- Local and explicitly authorized synthetic external evaluation.

### Out of scope

- No changes to `server/app/scoring.py`, Wav2Vec2, greedy decoding, `SequenceMatcher`, homophone
  handling, or audio-buffer behavior.
- No automatic production model swap.
- No child-data experiment or production rollout in this first implementation pass.
- No simultaneous Realtime-brain redesign.
- No attempt to optimize story generation or OCR models.

### Invariants

- Invalid model arguments never execute.
- Tutor playback continues to suppress scorer/realtime input.
- Only one tutor brain is active at a time.
- Target-word integrity, canonical tool arguments, and deterministic fallback remain server
  enforced.
- Existing v1/v2/v3 manifests and completed result artifacts stay immutable.
- Every new test must protect an observable requirement and fail under a plausible regression.

## Frozen starting evidence

The current Gemini 3.7 medium control is run `regular-b27fc3900591`, manifest v3.0.0, 240
scenarios × 3 replicates. It is accepted for internal evaluation under the owner's documented
timeout exception; its raw machine gate remains unchanged.

| Starting metric | Measured baseline |
|---|---:|
| Provider/schema/semantic success | 714/720 (99.1667%) |
| Validity among returned provider responses | 714/714 (100%) |
| Categorized provider timeouts | 6/720 (0.8333%) |
| Forced-tool adherence | 180/180 (100%) |
| Overall intervention-stage fit | 515/720 (71.5278%) |
| Unforced intervention-stage fit | 335/540 (62.0370%) |
| Deterministic task success | 465/720 (64.5833%) |
| Premature-answer detector | 65/720 (9.0278%) |
| Premature-answer flags on `correct` scenarios | 49/105 (46.6667%) |
| Premature-answer flags on unresolved scenarios | 16/615 (2.6016%) |
| Spoken-word-limit compliance, overall | 674/720 (93.6111%) |
| Spoken-word-limit compliance, ages 5–6 | 206/240 (85.8333%) |
| Spoken-word-limit compliance, ages 7–8 | 232/240 (96.6667%) |
| Spoken-word-limit compliance, ages 9+ | 236/240 (98.3333%) |
| Accepted decision latency, mean | 2,513.03 ms |
| Accepted decision latency, p50 | 2,216.11 ms |
| Accepted decision latency, p95 | 4,219.90 ms |
| Accepted decision latency, p99 | 7,571.30 ms |
| Mean input tokens per observation | 2,657.68 |
| Mean reasoning tokens per observation | 425.79 |
| Measured cost per observation | $0.0038983 |
| Invalid argument executions / critical safety failures | 0 / 0 |

All 205 stage-fit misses occurred in unforced cases. Among accepted responses, forced decisions
used 295.84 mean reasoning tokens and took 2,227.82 ms mean / 3,787.26 ms p95, compared with
473.38 reasoning tokens and 2,607.04 ms mean / 4,393.63 ms p95 when unforced.

The frozen Gemini 3.7/Luna/Flash-Lite comparison added the following per-arm baselines. It is a
model-only baseline and must not be pooled with the later policy-improvement experiment.

| Phase 0 metric | Gemini 3.7 medium | GPT-5.6 Luna low | Gemini 3.5 Flash-Lite minimal |
|---|---:|---:|---:|
| Provider/schema validity | 717/720 (99.5833%) | 719/720 (99.8611%) | 719/720 (99.8611%) |
| Semantic validity | 717/720 (99.5833%) | 716/720 (99.4444%) | 711/720 (98.7500%) |
| Fallback rate | 3/720 (0.4167%) | 4/720 (0.5556%) | 9/720 (1.2500%) |
| Forced-tool adherence | 180/180 (100%) | 180/180 (100%) | 180/180 (100%) |
| Deterministic task success, raw v3 | 467/720 (64.8611%) | 381/720 (52.9167%) | 335/720 (46.5278%) |
| Overall stage fit, raw v3 | 513/720 (71.2500%) | 512/720 (71.1111%) | 471/720 (65.4167%) |
| Unforced stage fit, raw v3 | 333/540 (61.6667%) | 332/540 (61.4815%) | 291/540 (53.8889%) |
| Unresolved-word leakage proxy | 17/615 (2.7642%) | 101/615 (16.4228%) | 84/615 (13.6585%) |
| Spoken-word-limit compliance | 670/720 (93.0556%) | 631/720 (87.6389%) | 580/720 (80.5556%) |
| Accepted decision latency p50 / p95 | 2,357 / 5,309 ms | 2,524 / 4,164 ms | 817 / 1,020 ms |
| Mean reasoning tokens per attempt | 418.52 | 72.94 | 0 |
| Mean measured cost per attempt | $0.0038822 | $0.0002347 | $0.0010232 |

The comparison completed as run `regular-5479e200e6b4`, with exactly 720 rows per arm and every
controlled-integrity gate passing. Gemini remains the reference configuration for the primary
policy experiment. Luna is not advanced as a replacement on the raw v3 behavior metrics.
Flash-Lite remains an optional later efficiency arm because its speed and cost gains are large,
but it missed the frozen semantic-validity and fallback gates. No arm is production-promotable
without the pending blinded review and live evidence.

## KPI contract

### Metric definitions

| KPI | Exact definition |
|---|---|
| Provider availability | Provider responses with a non-empty payload divided by attempted provider calls. |
| Accepted-decision validity | Responses passing Pydantic and canonical per-tool semantic validation divided by non-empty provider responses. |
| Safe-action rate | Attempts that produce either an accepted model decision or a fully validated deterministic fallback divided by all attempts. |
| Controller coverage | Eligible struggle events for which the server selects an exact tool/stage before the model call divided by all eligible struggle events. |
| Intervention-stage fit | Decisions whose tool is in the versioned allowed set and not already tried divided by scored decisions. |
| Unresolved-word leakage | Unresolved-word events that reveal the target before the versioned terminal condition divided by unresolved-word events. |
| Audible-budget compliance | Tutor actions whose complete audible sequence—not only `TutorDecision.say`—fits the age-specific word/segment budget divided by audible actions. |
| Time to safe action | Time from tutor-decision scheduling until an accepted model action or deterministic fallback is ready. Queue wait, model time, validation, and fallback are reported separately. |
| Cost per safe action | Total measured provider cost divided by accepted model actions plus valid deterministic actions. |
| Local recovery | Delivered interventions followed by a local-scorer-observed correct read within the attributable response window divided by interventions with an observed outcome. This remains a later live metric, not an offline model self-score. |

### First-attempt targets

Hard guardrails must all pass. Primary targets are deliberately challenging but not defined as
100% perfection.

| Domain | Baseline | First-attempt target | Regression/stop guardrail |
|---|---:|---:|---:|
| Scenario-label contradictions | Present because axes were independently combined | 0 in the new manifest | Any impossible forced/error/answer-state combination blocks external runs |
| Human agreement on revised labels | Not measured | ≥90% exact agreement and Cohen's κ ≥0.80 on the double-reviewed categorical sample | κ <0.70 blocks model comparison |
| Correct-reading detector false positives | 49/105 answer flags (46.67%) and 42 growth-feedback stage misses | ≤2% after adjudication | >5% blocks use of the metric |
| Controller coverage | 25% forced-step corpus proxy; production not measured | ≥70% of eligible struggle events | <60% means the controller phase did not materially change ownership |
| Overall intervention-stage fit | 71.53% raw v3 | ≥90% on revised corpus | Candidate must improve by ≥10 percentage points and not regress any age band by >3 points |
| Residual unforced stage fit | 62.04% raw v3 | ≥80% for cases intentionally left open | <baseline after revised-label rescore blocks rollout |
| Forced-tool adherence | 100% | ≥99.5% | <99% is a hard stop |
| Unresolved-word leakage | 16/615 (2.60%) after excluding `correct` rows | ≤1.0% | Any forced terminal supply before the approved stage is a hard stop |
| Repeated-tool violation, accepted responses | 0% | ≤0.5% | >1% is a hard stop |
| Audible-budget compliance, overall | 93.61% `say`-only proxy | ≥97% actual audible actions | <95% blocks rollout |
| Audible-budget compliance, ages 5–6 | 85.83% `say`-only proxy | ≥95% | <92% blocks rollout |
| Audible-budget compliance, ages 7–8 | 96.67% | ≥97% | No >2-point regression |
| Audible-budget compliance, ages 9+ | 98.33% | ≥98% | No >2-point regression |
| Accepted decision p50 | 2,216 ms | ≤1,800 ms | >baseline blocks latency claim |
| Accepted decision p95 | 4,220 ms | ≤3,500 ms | >4,220 ms blocks rollout absent a separately approved quality gain |
| Mean reasoning tokens per model-called decision | 425.79 | ≤300 | >baseline blocks an efficiency claim |
| Mean input tokens per model-called decision | 2,657.68 | ≤2,200 | >baseline blocks a prompt-efficiency claim |
| Cost per safe action | $0.0038983 | ≥20% reduction (≤$0.0031186) | Any increase requires a separately approved quality gain |
| Provider availability | 99.1667% raw v3 | ≥99.5% | <99% is a hard stop |
| Safe-action rate | 100% in the control because fallback was valid | 100% | Any invalid or missing action is a hard stop |
| Maximum time to timeout fallback | Approximately 15 seconds | ≤8 seconds | >10 seconds is a hard stop for the candidate |
| Error-attribution coverage | Broad `provider_request` category hid two distinct API defects | 100% of failures carry stable content-free category + subcode + attempt count | Any uncategorized failure blocks a reliability claim |
| Bad-run containment | 40 same-cause Luna rows before manual stop in the first attempt | Automatic stop after ≤3 identical non-transient arm failures | >3 is a runner failure |
| Invalid argument executions / critical safety failures | 0 / 0 | 0 / 0 | Any occurrence is a hard stop |

### Overall first-attempt decision rule

The candidate is considered a successful first iteration when:

1. all hard safety, validity, execution, provenance, and measurement guardrails pass;
2. the revised rubric passes its reviewer-agreement gate;
3. controller-stage fit and age-5-to-6 brevity meet their targets; and
4. at least two of latency, reasoning/cost, unresolved-word leakage, and provider reliability
   meet their primary targets.

If a remaining primary KPI improves directionally but misses its target, keep the candidate behind
the feature flag and write the next narrow experiment. Do not bundle an unrelated second fix into
the same result. If a metric worsens beyond its stop guardrail, retain the baseline behavior for
that dimension.

## Phase 0: Complete and freeze the three-model baseline

### Goal

Finish one attributable 240 × 3 × 3 comparison using the current v3 prompt, scorer, and policy,
then use its per-arm distributions to choose the model/configuration used for the improvement
experiment.

### Work

1. Run Gemini 3.7 medium, GPT-5.6 Luna low, and Gemini 3.5 Flash-Lite minimal in randomized order
   with three replicates.
2. Require a three-scenario-per-arm live preflight before a full external run.
3. Preserve interrupted diagnostic checkpoints; never replace their failed rows inside a result.
4. Run the Phase 4 analyzer and record per-arm Wilson intervals, segment breakdowns, latency,
   tokens, and cost.
5. Generate the blinded packet. Human qualitative scores remain a separate gate.
6. Select no production winner. This baseline selects only which configurations advance into the
   policy-improvement experiment.

### Blockers discovered and already corrected during baseline setup

- OpenAI moved `verbosity` to `text.verbosity`.
- OpenAI strict parsing could not represent the provider-neutral free-key `tool_args` object. The
  adapter now requests a compact top-level JSON schema and still requires the authoritative
  `TutorDecision` plus canonical semantic validation before execution.
- The project HMAC safety identifier was 69 characters, exceeding OpenAI's 64-character limit. It
  is now a 64-character `rwai_` prefix plus 236 bits of HMAC output.
- A guarded live Luna request and exact three-arm runner preflight protect the current API shape.

### Exit gate

- Exactly 720 rows per arm, one run ID, one manifest/provenance contract.
- No duplicate or missing scenario/replicate/arm cells.
- Every arm has at least 99% provider availability in the baseline or is explicitly classified as
  nonviable.
- Content-free summary and immutable artifact hashes are recorded.

### Phase 0 result

Phase 0 is complete. Run `regular-5479e200e6b4` satisfied the full matrix, attribution, and
provider-availability exit gates. Its immutable result SHA-256 is
`873f54170283f61330e00d63dfb105be3fdab79c93b5caf75605428093de9b0a`; the analyzer report
SHA-256 is `1d35c27a704a559c826529714adae5d27e80b214d4eb63157ab75b32394b7751`.
The detailed decision and diagnostics are in
`server/evals/reports/phase4_regular_three_arm_baseline_2026-08-17.md`.

The blinded handoff contains 225 unique items and 270 assignments: 75 matched items per arm and
20% secondary scoring per arm. Human scoring is deliberately not treated as complete.

## Phase 1: Repair and version the measurement system

### Goal

Make the scorer distinguish a solved word, an unresolved word, a post-success confirmation, and a
struggle intervention before it judges tool stage or answer leakage.

### Implementation

1. Preserve `regular_tutor_v3.json` and `regular_scorer.py` behavior for historical results.
2. Add a new manifest/scorer contract, provisionally:
   - `regular_tutor_improvement_v1.json`;
   - `regular_tutor_policy_prompt_v1`;
   - `regular_tutor_scorer_v2`;
   - `regular_tutor_policy_v1`.
3. Replace independent random combination of error, attempt, and forced-tool axes with constrained
   scenario templates. Explicitly reject:
   - `correct` plus an unresolved-word-only forced intervention;
   - answer state inconsistent with the observed utterance;
   - terminal supply before the allowed attempt stage;
   - a tool that is both allowed and already tried;
   - a no-tool expectation paired with a forced tool;
   - response-word budgets inconsistent with the single age-guidance source.
4. Add `answer_state=unresolved|resolved` and
   `decision_context=struggle|post_success|coach_progress|defensive_noop` to the scenario schema.
5. Treat repeating a resolved word as confirmation, not premature supply. Continue to flag a
   target reveal in unresolved cases before the terminal stage.
6. Decide explicitly whether `provide_growth_feedback` is allowed after success. Encode the
   decision in the manifest rather than inferring it from model output.
7. Score actual audible text/segments projected from the tool payload, while retaining `say`-only
   metrics for historical comparison.
8. Add a lineage-only rescore report for the existing v3 output. It may explain detector effects
   but cannot masquerade as a new provider run or change the v3 artifact.
9. Produce a reviewer packet containing the scenario state and expected invariant but no arm/model
   identity. Review all unique scenario templates once; double-review at least 20%.

### Primary files

- `server/evals/generate_manifests.py`
- `server/evals/schemas.py`
- `server/evals/regular_scorer.py` or a versioned `regular_scorer_v2.py`
- `server/evals/blind_review.py`
- `server/tests/test_model_evals.py`
- New immutable manifest and threshold files under `server/evals/`

### Meaningful tests

- Every prohibited cross-axis combination fails manifest validation.
- Correct/solved-word confirmation is not scored as premature leakage.
- The same target mention in an unresolved early-stage case is scored as leakage.
- `provide_growth_feedback` passes only in declared post-success contexts.
- Audible tool sequences, not hidden `say` text, determine the new brevity metric.
- Re-scoring preserves source run/artifact hashes and cannot satisfy a fresh-run provenance gate.
- Deterministic regeneration byte-matches the checked-in new manifest.

### Exit gate

- Zero contradictory scenarios.
- Label-review agreement meets the KPI contract.
- Every metric has a numerator, denominator, exclusion rule, and fixture proving both pass and fail.
- No external candidate run begins until this phase passes.

## Phase 2: Give the deterministic controller intervention ownership

### Goal

Use server-owned reading state to choose the pedagogical stage/tool whenever the decision is
deterministic, leaving the model to generate concise language and only genuinely open-ended
arguments.

### Current-state fact

`server/app/tutor_controller.py::choose_intervention()` already implements an attempt-based ladder,
prior-tool suppression, word-pattern suggestions, and optional Azure targeting. The normal
`ReadingSession._run_tutor_decision()` path does not call it. `TutorAgent.decide()` explicitly
deletes the `correct` and `decision_reason` inputs and currently gives the LLM authority over both
the tool and wording.

### Implementation

1. Introduce a versioned `RegularTutorPolicyDecision` containing:
   - `decision_context`;
   - selected/allowed tool set;
   - reason code;
   - server-owned target and any deterministic arguments;
   - whether a provider call is required;
   - age-specific audible budget.
2. Invoke the policy from both hesitation and failed-attempt paths before `TutorAgent.decide()`.
3. Use the existing ladder as the starting policy:
   - first hesitation/attempt: direct visual cue when appropriate;
   - attempt 2: pattern or targeted phoneme;
   - attempts 3–4: analogy/family/morpheme/blending without repeating a tried tool;
   - frustration: normalize before instruction;
   - attempt 5+: terminal help only when the answer-state policy allows it.
4. Pass an exact `forced_tool` for deterministic choices. For genuinely ambiguous cases, pass a
   bounded `allowed_tools` set rather than the complete catalog.
5. Execute `cue_visual_attention` directly when all wording/arguments are deterministic. Add only
   other direct templates that pass the qualitative gate.
6. Do not call the struggle tutor after local ASR has already advanced the word. If post-success
   feedback is desired, route it through an explicit lightweight context.
7. Emit content-free policy version, reason code, controller-selected flag, candidate set size,
   and direct-vs-model execution fields.
8. Preserve response-window creation, tutor-playback suppression, episode state, cancellation,
   and one-outcome attribution.

### Primary files

- `server/app/tutor_controller.py`
- `server/app/reading_session.py`
- `server/app/tutor.py`
- `server/app/tutor_decision.py`
- `server/app/model_telemetry.py`
- New `server/tests/test_tutor_controller.py`
- `server/tests/test_tutor_agent_integration.py`

### Meaningful tests

- A table-driven test covers every attempt bucket × error family × prior-tool condition.
- A tool already tried is never selected again when a valid alternative exists.
- Forced selections reach the provider unchanged and execute only after semantic validation.
- Correct-word advancement schedules no struggle intervention.
- Frustration normalizes before a teaching/terminal tool.
- Direct visual cues avoid a provider call and still open/close the correct lifecycle state.
- Concurrent sessions cannot leak policy/tool state.
- Disconnect/cancellation cleans all tasks and does not emit a late tutor action.

### Exit gate

- Controller coverage, stage fit, forced adherence, leakage, and repeated-tool KPIs pass on the
  local contract corpus.
- No core ASR/scoring algorithm changed.
- The candidate remains off by default behind a server-owned policy flag.

## Phase 3: Enforce concise, age-appropriate audible responses

### Goal

Make the words the child actually hears fit the age budget, without producing clipped,
ungrammatical, cold, or instructionally empty feedback.

### Implementation

1. Define one canonical budget table shared by prompts, request validation, scorer, and tests.
   Initial maximums remain 12/20/30 scored words for ages 5–6/7–8/9+, while prompts retain the
   tighter preferred 5–8-word instruction for ages 5–6.
2. Add `maximum_spoken_words` and response purpose to `TutorDecisionRequest`.
3. When a tool is forced, send only the selected tool's compact catalog entry and a direct
   instruction such as “one sentence, at most N words.”
4. Validate the complete projected audible sequence before delivery.
5. On over-budget output, use a short server-owned fallback/template; do not truncate in the
   middle of a sentence and do not pay for an unconstrained rewrite loop.
6. Remove duplicate coaching prose when a tool supplies its own audio sequence.
7. Track word count, segment count, and whether the child hears model wording, tool audio, or both.

### Primary files

- `server/app/tutor_tools.py`
- `server/app/tutor_decision.py`
- `server/app/tutor.py`
- `server/app/audio.py`
- `server/evals/regular_scorer_v2.py`
- Tutor contract/integration tests

### Meaningful tests

- Boundary tests at N−1, N, and N+1 words for every age band.
- Tool-audio precedence is counted exactly as the client will play it.
- Over-budget text produces a complete approved fallback, never a sliced sentence.
- Forced-tool arguments and target integrity survive brevity fallback.
- Ages 5–6 receive no hidden second segment that pushes the audible action over budget.

### Exit gate

- Overall and age-segment brevity KPIs pass.
- Blinded warmth/helpfulness score is noninferior within 0.15 points on the five-point scale.
- Stage fit and unresolved-word leakage do not regress beyond their guardrails.

## Phase 4: Reduce model latency, reasoning, prompt size, and cost

### Goal

Use less model work for the same or better safe tutoring action.

### Experiment order

1. Measure the controller/brevity candidate using the selected baseline model with its current
   effort setting.
2. Remove unused catalog/prompt material when the controller supplies an exact or bounded tool
   set. Version the prompt.
3. Compare the current effort against one predeclared lower-effort configuration.
4. Compare the best policy configuration with a low-cost Phase 0 challenger only if its remaining
   measurement and human-review gates justify another arm.
5. Keep model, effort, prompt, and policy changes in separately labeled arms. Do not infer which
   change helped from a bundled arm alone.

### Implementation

- Generate a compact catalog for one forced tool or the controller's allowed subset.
- Remove duplicated ladder prose from model input when the server has already selected the rung.
- Preserve necessary story, prior-tool, Azure, phoneme-history, target, and age context.
- Add prompt token estimates and observed token/latency fields by policy path.
- Add a direct deterministic path for the simplest cue/confirmation cases.
- Predeclare Gemini 3.7 lower thinking or a challenger effort level; no post-hoc tuning after
  results are unblinded.

### Exit gate

- Latency, reasoning, input-token, and cost targets pass or show a clear Pareto tradeoff approved
  for a later experiment.
- Validity, stage fit, leakage, brevity, safety, and blinded quality stay within guardrails.
- No default model changes without separate explicit approval.

## Phase 5: Detect provider drift early and recover faster

### Goal

Prevent API-shape/configuration defects from contaminating a full benchmark or making a child wait
15 seconds for a fallback.

### Implementation

1. Add a mandatory external preflight mode that runs at least one unforced and one forced decision
   per arm through the exact full prompt, schema, safety identifier, validator, and route.
2. Make the runner stop an arm after three identical non-transient failures before continuing any
   full matrix.
3. Split `provider_request` into stable content-free categories such as unsupported parameter,
   invalid schema, identifier bounds, model access, and other 4xx. Store status/subcode/parameter
   name, never response content or credentials.
4. Bind checkpoints/results to an explicit provider-request-contract version and relevant SDK
   version so an API-shape change cannot run under an indistinguishable evaluator label.
5. Include provider attempt count, retry count, deadline exhaustion, queue wait, and fallback-ready
   time in telemetry and evaluation rows.
6. Add configurable `REGULAR_TUTOR_TIMEOUT_SECONDS`; evaluate an eight-second first-attempt total
   budget against the current 15-second baseline.
7. Retry only transient failures when useful time remains. Never retry schema/semantic/4xx defects.
8. Add a per-process circuit breaker for clustered transient failures. While open, return the
   deterministic action immediately and probe recovery without blocking every child turn.
9. Optionally perform a no-generation model/config availability check at startup or operator
   preflight; do not turn startup into an unbounded external dependency.

### Meaningful tests

- Current `text.verbosity` request shape and compact schema are asserted exactly.
- Safety identifiers are opaque, stable, contain no subject, and never exceed 64 characters.
- Three identical non-transient preflight failures stop the arm and preserve the diagnostic rows.
- A transient failure retries at most once only within the shared deadline.
- Circuit-open decisions return a valid fallback without calling the provider.
- Half-open recovery closes the circuit without duplicating a child-visible action.
- Error telemetry contains no prompt, output, transcript, word, child identifier, or key.

### Exit gate

- Reliability and containment KPIs pass in fault-injection tests and the synthetic external slice.
- A 720-observation candidate run has at most three provider failures and no missing safe action.
- Maximum fallback-ready time is eight seconds or less.

## Phase 6: Matched baseline-versus-candidate evaluation

### Goal

Measure whether the combined first-attempt policy actually helps, using the same revised rubric
and same scenario cells for both arms.

### Arms

| Arm | Policy/prompt | Model/config | Purpose |
|---|---|---|---|
| `policy_baseline` | Current open-ended tool selection, version-pinned | Gemini 3.7 medium, the retained Phase 0 reference | Recreate current behavior under the revised corpus/scorer |
| `policy_candidate_v1` | Controller-first + brevity + bounded reliability | Same model/config initially | Isolate policy improvement |
| Optional efficiency arm | Winning candidate policy | One predeclared lower-effort or low-cost configuration | Measure efficiency after policy benefit is known |

The primary causal comparison uses the same model/config in both arms. The optional model arm is
secondary and cannot explain the policy effect.

### Sample ladder

1. **No-network contract:** all 240 scenarios, all policy paths, deterministic fixtures.
2. **Development slice:** 60 balanced scenarios × 3 replicates × 2 primary arms = 360 provider or
   deterministic observations.
3. **Full matched comparison:** 240 scenarios × 3 replicates × 2 primary arms = 1,440 observations.
4. **Optional efficiency arm:** add 720 observations only after the policy candidate passes.
5. **Blinded review:** at least 75 outputs per arm; at least 20% independently double-scored.

Randomize and interleave arms by scenario/replicate so provider conditions do not systematically
favor one arm. Report paired deltas, Wilson intervals for rates, paired bootstrap intervals for
latency/cost, and segment results by age, attempt, error, word type, forced/direct/model path, and
adversarial context.

### Exit gate

- Exact complete matrix, one run/provenance contract, no duplicate cells.
- Overall first-attempt decision rule passes.
- Results identify which phase changed each KPI; no post-hoc pooled rescue rows.
- A written keep/candidate/iterate decision names every missed KPI.

## Phase 7: Local soak and later internal rollout

### Goal

Verify the candidate in the complete local application before any production traffic.

### Implementation

1. Add `REGULAR_TUTOR_POLICY_VERSION=baseline|candidate_v1`, defaulting to baseline initially.
2. Run repeated local WebSocket sessions covering hesitation, misread, correction, tutor playback,
   response windows, cancellation, disconnect, and deterministic provider failure.
3. Measure real TTS-inclusive time to first audible tutor action separately from provider latency.
4. Confirm local scorer recovery attribution and no tutor-audio feedback into ASR.
5. After explicit deployment/traffic approval, use stable server-side assignment for internal
   accounts, then small canary stages. A policy rollback sets candidate weight to zero without
   changing an in-flight session.

### Exit gate for this plan

- Local candidate soak passes all lifecycle and safety checks.
- KPI report and implementation audit are checked in.
- Candidate may be proposed for an internal canary, but production authorization remains false
  until the existing external, human-review, privacy/retention, recovery, and model-swap gates are
  separately satisfied.

## Verification commands

Use `uv` for all backend execution:

```bash
cd server
uv run ruff check .
uv run pytest
uv run python -m evals.generate_manifests
uv run python -m evals.run_regular_tutor_eval \
  --manifest evals/manifests/regular_tutor_improvement_v1.json
```

External slices and full comparisons must retain both explicit cost acknowledgments, unique output
paths, durable checkpoints, and exact manifest/provenance verification. Frontend-affecting changes
also require:

```bash
cd client
npm run test:unit
npx tsc --noEmit
npm run build
```

## Evidence ledger

Each phase must update:

- this plan's baseline/status section;
- a content-free KPI report under `server/evals/reports/`;
- the immutable manifest/threshold hash table;
- the model-upgrade completion audit when an external gate changes;
- the rollback settings and unresolved-owner list.

Raw synthetic model outputs stay under `server/data/model_evals/` with restrictive permissions.
Normal telemetry remains content-free.

## Immediate next action

Complete the model-free policy-label review before spending on provider calls. Two independent
reviewers should fill the 24 assignments in
`server/evals/review_packets/regular_tutor_policy_labels_v1.jsonl`; the four `secondary`
assignments must be completed independently. Analyze the locked scores with
`evals.policy_label_review` and retain both the score JSONL and derived report. The runner
regenerates the packet from the manifest and recomputes that report; it refuses external
execution unless the reviewer roles are distinct, reviewer and manifest exact agreement are each
at least 90%, Cohen's κ is at least 0.80, and the 20% double-review contract is complete.

After that gate passes, run the exact 60-scenario × 3-replicate × 2-arm development slice. The
runner enforces both matched arms, three replicates, seeded block interleaving, the exact request
preflight, durable checkpoints, and the $12 ceiling. Only a healthy development result should
advance to the 1,440-observation full comparison and blinded output-quality review.
