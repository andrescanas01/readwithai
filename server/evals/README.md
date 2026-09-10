# ReadWithAI model evaluations

## Reading-experience measurements

The separate local UX plan uses `reading_experience` (no model calls). Start with
[`rubrics/reading_experience_observer_v1.md`](rubrics/reading_experience_observer_v1.md):
it contains participant task cards, a printable observation record, exact KPI definitions,
and commands for a blank packet, analysis and an explicitly scoped read-only practice export.
`manifests/reading_experience_v1.json` freezes 21 journeys with 32 required evidence checks.
Unknown/missed/non-started evidence stays visible. Synthetic, adult and family results
are separate, and imported school words never become invented app-learning outcomes.
This workflow neither replaces tutor-policy review nor completes unrun physical,
educator, provider or family gates.

## Model-upgrade evaluations

This package implements the reproducible evidence paths for all four phases in
`model_upgrade_phase_plan.md`: Phase 1 staging/parity/rollout, Phase 2 Realtime comparison,
Phase 3 typed-Gemini canary, and Phase 4 Regular-model comparison. It does not turn synthetic
speech into evidence about children, does not authorize external child-data processing, and
never promotes a production model by itself.

## Frozen inputs

- `manifests/realtime_v1.json`: 120 synthetic scenarios, run once against each Realtime arm
  for a minimum controlled total of 240 episodes. It covers word type, result type, 1.2/2/3
  second hesitation, noise, interruption/exit condition, and intervention stage.
- `manifests/regular_tutor_v3.json`: current version 3.0.0 240-scenario corpus for
  `regular_tutor_prompt_v2`, with at least three replicates per configuration. The default
  three-arm round therefore produces 2,160 observations. Current manifests reject any tool
  that is simultaneously allowed and already tried; the historical v1/v2 bytes remain unchanged.
- `manifests/regular_tutor_v2.json`: immutable Gemini 3.6 control contract used by the
  August 16 preflight; do not use it for new runs.
- `manifests/regular_tutor_v1.json`: immutable historical metadata for the retired
  `regular_tutor_prompt_v1`; do not use it for new runs.
- `data_use/`: attributable policies for the checked-in synthetic data plus a deliberately
  unusable child-data template.
- `thresholds/model_decision_thresholds_v1.json`: frozen hard gates and non-inferiority rules.
- `templates/phase2_pilot_audit_template.json`: pending Phase 2 privacy, power-analysis,
  signed-decision, rollback, and dark/internal/5%/20%/50%/selected-default evidence contract.
- `thresholds/phase1_staging_thresholds_v1.json` and
  `templates/phase1_staging_audit_template.json`: Phase 1 staging, privacy, WebRTC parity,
  release-check, and staged-rollout evidence contracts.
- `thresholds/phase3_canary_thresholds_v1.json` and
  `templates/phase3_canary_audit_template.json`: Phase 3 offline, canary, historical-latency,
  privacy, blinded-review, story-isolation, rollback, and rollout evidence contracts. The
  owner-defined minimum canary sample is deliberately `null` in the checked-in threshold file.
- `templates/phase4_live_audit_template.json`: pending Phase 4 privacy, routing, automatic-pause
  monitoring, rollback, and dark/internal/5%/20%/50% live evidence contract.
- `app/data/model_pricing_2026-08-17.json`: pricing snapshot used by every new cost
  calculation. It includes Gemini 3.7's introductory rates through December 31, 2026 and
  OpenAI's July 30 Luna price reduction.

Every controlled result row carries the exact manifest and data-use record SHA-256 hashes plus
their manifest/evaluator/prompt/schema/protocol versions. Analysis reloads the authoritative
manifest passed with `--manifest` and rejects mixed runs, mixed provenance, duplicate rows,
unknown scenarios, mismatched metadata, wrong arm configurations, or incomplete scenario/
replicate matrices.

Regenerate all four manifests deterministically and inspect any diff. The generator preserves
the historical Regular v1/v2 artifacts while producing the current Regular v3 artifact:

```bash
cd server
uv run python -m evals.generate_manifests
```

## Safe contract stage

These commands validate manifests and generated PCM framing without sending network requests:

```bash
cd server
uv run python -m evals.run_realtime_eval \
  --manifest evals/manifests/realtime_v1.json
uv run python -m evals.run_regular_tutor_eval \
  --manifest evals/manifests/regular_tutor_v3.json
```

The Realtime generator produces deterministic PCM envelopes/noise, not intelligible speech.
It can exercise chunking, resampling, cadence, and lifecycle contracts only. Transcription,
pedagogy, or recovery claims require approved synthetic/adult speech and eventually a properly
approved, randomized child pilot. Generated rows are permanently labeled
`contract_only_generated_pcm`; the analyzer will not count them as controlled replay evidence.

## Regular policy-improvement evidence

`manifests/regular_tutor_improvement_v1.json` and
`thresholds/regular_tutor_policy_thresholds_v1.json` are the versioned Phase 1–7 policy contract.
They preserve the historical v1/v2/v3 corpus and compare `policy_baseline` with
`policy_candidate_v1` on the same Gemini 3.7 medium route. The safe command runs all 240
scenarios through both real orchestration paths with deterministic provider/TTS fixtures: 480
observations and no external requests.

```bash
uv run python -m evals.run_regular_tutor_eval \
  --manifest evals/manifests/regular_tutor_improvement_v1.json

uv run python -m evals.analyze_regular_policy \
  --no-network-contract \
  --manifest evals/manifests/regular_tutor_improvement_v1.json \
  --thresholds evals/thresholds/regular_tutor_policy_thresholds_v1.json \
  --output /tmp/regular-policy-no-network.json \
  --markdown-output /tmp/regular-policy-no-network.md

uv run python -m evals.run_regular_policy_soak --iterations 5
```

The no-network analyzer must report `evidence_gates_pending`; fixture decisions cannot establish
provider quality. The local soak uses `ReadingSession`, greedy match semantics, controller/tool
execution, audible payload delivery, response windows, and cancellation cleanup. Its ASR
transcripts, provider, and TTS network boundary are deterministic fixtures, so its latency is a
local lifecycle measurement rather than live Gemini/OpenAI TTS evidence.

Before any paid policy run, independent reviewers must complete every assignment in
`review_packets/regular_tutor_policy_labels_v1.jsonl`. The hidden key is not supplied to
reviewers. Save `PolicyLabelReviewScore` rows outside the packet, then produce the mandatory gate:

```bash
uv run python -m evals.policy_label_review analyze \
  --packet evals/review_packets/regular_tutor_policy_labels_v1.jsonl \
  --scores /approved/review/regular-policy-label-scores.jsonl \
  --output /approved/review/regular-policy-label-report.json
```

The report must cover all 20 templates and 24 assignments, use one primary reviewer and a
different secondary reviewer, include the four independent secondary assignments, reach at
least 90% exact reviewer agreement and Cohen's κ of 0.80, and retain at least 90% exact agreement
with the declared manifest labels. Keep both the locked score JSONL and derived report. The paid
runner regenerates the packet from the manifest and recomputes the report from those score rows;
detached, edited, or stale evidence is rejected.

The only permitted paid primary matrices are the matched 60 × 3 × 2 development slice and the
240 × 3 × 2 full comparison. Both use seeded scenario/replicate blocks with randomized arm order,
an exact forced/unforced preflight per arm, two explicit acknowledgements, resumable checkpoints,
three-failure containment, a pre-run conservative estimate, and observed-spend containment under
the $12 ceiling:

```bash
# Development: 360 matrix observations plus four preflight calls.
uv run python -m evals.run_regular_tutor_eval \
  --manifest evals/manifests/regular_tutor_improvement_v1.json \
  --limit 60 --replicates 3 \
  --execute-live \
  --acknowledge-external-api-cost \
  --acknowledge-synthetic-data-policy \
  --label-review-report /approved/review/regular-policy-label-report.json \
  --label-review-scores /approved/review/regular-policy-label-scores.jsonl \
  --output /approved/eval-storage/regular-policy-development.jsonl

# Full: 1,440 matrix observations plus four preflight calls.
uv run python -m evals.run_regular_tutor_eval \
  --manifest evals/manifests/regular_tutor_improvement_v1.json \
  --replicates 3 \
  --execute-live \
  --acknowledge-external-api-cost \
  --acknowledge-synthetic-data-policy \
  --label-review-report /approved/review/regular-policy-label-report.json \
  --label-review-scores /approved/review/regular-policy-label-scores.jsonl \
  --output /approved/eval-storage/regular-policy-full.jsonl
```

Generate the matched qualitative packet only from the completed full run. It requires 75 unique
items per arm, the same scenario/replicate cell in each arm, and 20% independent double scoring
in each arm:

```bash
uv run python -m evals.blind_review \
  --kind regular \
  --results /approved/eval-storage/regular-policy-full.jsonl \
  --per-arm 75 --double-score-fraction 0.2 \
  --packet-output /approved/review/regular-policy-output-packet.jsonl \
  --key-output /approved/review/regular-policy-output-key.jsonl

uv run python -m evals.analyze_regular_policy \
  --results /approved/eval-storage/regular-policy-full.jsonl \
  --manifest evals/manifests/regular_tutor_improvement_v1.json \
  --thresholds evals/thresholds/regular_tutor_policy_thresholds_v1.json \
  --label-review-report /approved/review/regular-policy-label-report.json \
  --label-review-scores /approved/review/regular-policy-label-scores.jsonl \
  --review-key /approved/review/regular-policy-output-key.jsonl \
  --review-scores /approved/review/regular-policy-output-scores.jsonl \
  --output /approved/eval-storage/regular-policy-analysis.json \
  --markdown-output /approved/eval-storage/regular-policy-decision.md
```

The analyzer reports paired/Wilson/bootstrap results and all declared segments but always leaves
`production_authorization=false`. Roll back new sessions with
`REGULAR_TUTOR_POLICY_VERSION=baseline`; that is still the default.

## Phase 1 staging evidence

Copy the pending audit template into approved evidence storage and complete it only from
attributable staging, request-inspection, real-device, release-check, and rollout records. Each
attempt row is strict and content-free; `session_id_hash` must be a 64-character HMAC-SHA256
value. The evaluator requires 100 starts, a 99% start rate, a 30-episode healthy streak,
complete latency coverage, the privacy/request audit, real-device WebRTC parity, the kill-switch
drill, and all rollout checkpoints:

```bash
uv run python -m evals.analyze_phase1_staging \
  --attempts /approved/eval-storage/phase1-staging-attempts.jsonl \
  --audit /approved/eval-storage/phase1-staging-audit.json \
  --output /approved/eval-storage/phase1-staging-report.json
```

The checked-in template is intentionally pending and fails every external gate. Even a complete
report leaves `production_promotion_authorized=false`; a release owner must review the evidence.

## Phase 3 canary evidence

First run the Gemini 3.7 control alone on the frozen Regular corpus using the external safeguards
below. During canary windows, enable content-free telemetry with a dedicated HMAC secret and a
sample rate of `1.0`; export only the structured `MODEL_EVAL` records to approved storage. The
Phase 3 analyzer selects Regular decision traces, checks the exact provider/model/effort and
protocol/prompt/schema/experiment contract, and rejects raw session identifiers, duplicate event
IDs, missing latency/validity attribution, and uncategorized fallback.

The exact offline control command is:

```bash
uv run python -m evals.run_regular_tutor_eval \
  --manifest evals/manifests/regular_tutor_v3.json \
  --arms gemini_3_7_control \
  --replicates 3 \
  --execute-live \
  --acknowledge-external-api-cost \
  --output /approved/eval-storage/phase3-gemini-control.jsonl
```

Add `--resume` to that same command after an interruption. Do not change its arms, manifest,
scenario limit, or replicate count.

Before collecting results, an accountable owner must create a new versioned threshold file and
set a positive `minimum_canary_decisions`. The audit must reference an attributable frozen
preview p95 latency baseline or a specifically approved quality exception. It must also carry
privacy/retention, blinded non-regression, story-output equivalence, release/rollback, and staged
rollout attestations.

```bash
uv run python -m evals.analyze_phase3_canary \
  --offline-results /approved/eval-storage/phase3-gemini-control.jsonl \
  --manifest evals/manifests/regular_tutor_v3.json \
  --trace-export /approved/eval-storage/phase3-model-traces.log \
  --audit /approved/eval-storage/phase3-canary-audit.json \
  --thresholds /approved/thresholds/phase3-canary-thresholds-v2.json \
  --output /approved/eval-storage/phase3-canary-report.json
```

Before canary collection begins, omit `--trace-export` to produce an offline-only report. The
offline gates are still evaluated, while every canary, live-stop, rollout, and promotion gate
fails closed rather than requiring a fabricated empty trace file.

Rollout checkpoint decision counts are non-overlapping stage-window counts and must be covered by
the supplied trace export. The offline control must also be one complete, duplicate-free,
three-replicate manifest matrix with matching byte-frozen provenance. Missing historical, owner,
review, privacy, provenance, or rollout evidence fails closed. The analyzer never authorizes
production.

The bounded 2026-08-16 live preflight is recorded in
`reports/phase3_gemini_preflight_2026-08-16.md`. Its eight one-replicate scenarios validate the
runner, current token/cost accounting, and corrected manifest only; they do not count toward the
complete 720-observation offline gate.

## Explicit external execution

External calls are impossible without both `--execute-live` and
`--acknowledge-external-api-cost`. Outputs are created exclusively, so an existing result file
is not silently overwritten. The Regular runner durably checkpoints each successful observation
to `<output>.partial`, with an exact content-free run contract in
`<output>.partial.meta.json`. If a provider call or process fails, repeat the exact command with
`--resume`; the runner rejects changed manifests, routes, arms, scenario subsets, replicate
counts, pricing versions, duplicate/corrupt rows, and executes only missing matrix cells. Once
the matrix is complete, the partial JSONL is linked atomically into the requested output without
an overwrite window and both sidecars are removed. A non-blocking process lock prevents two
resumers from paying for the same missing cells concurrently. Live execution also requires
`SAFETY_IDENTIFIER_HMAC_SECRET`; child-data manifests additionally require the documented ZDR
and child-experiment approvals.

The narrow browser transport smoke starts an isolated local backend and a headless Chromium
instance with Playwright's synthetic microphone, obtains a backend-issued short-lived secret,
opens the real WebRTC transport, waits for initial tutor audio, interrupts it, and verifies
bounded lifecycle metrics and cleanup:

```bash
uv run python -m evals.run_browser_realtime_smoke \
  --acknowledge-external-api-cost
```

The acknowledgment is mandatory and the command makes a small external OpenAI Realtime call.
It proves only the current Chromium/SDK/client-secret connection contract. A fake device is not
a real microphone, speaker/headphone/mobile parity run, staging reliability result, pedagogical
evaluation, or model-selection observation, and this smoke must never be counted toward those
gates.

Regular product-default round:

```bash
uv run python -m evals.run_regular_tutor_eval \
  --manifest evals/manifests/regular_tutor_v3.json \
  --execute-live \
  --acknowledge-external-api-cost \
  --output /approved/eval-storage/regular-default-round.jsonl
```

Resume that exact run after an interruption without repeating completed paid observations:

```bash
uv run python -m evals.run_regular_tutor_eval \
  --manifest evals/manifests/regular_tutor_v3.json \
  --execute-live \
  --acknowledge-external-api-cost \
  --resume \
  --output /approved/eval-storage/regular-default-round.jsonl
```

The rescue configurations are predeclared but should run only if a challenger passes safety
and reliability while missing quality:

```bash
uv run python -m evals.run_regular_tutor_eval \
  --manifest evals/manifests/regular_tutor_v3.json \
  --arms gemini_3_7_control luna_medium_rescue flash_lite_low_rescue \
  --execute-live \
  --acknowledge-external-api-cost \
  --output /approved/eval-storage/regular-rescue-round.jsonl
```

The runner rejects ad hoc arm mixtures. The analyzer accepts the exact product-default round,
the control plus either rescue challenger, or the control plus both rescue challengers, and
requires the same complete scenario/replicate matrix for whichever declared round is selected.

The August 17 product-default round is complete as run `regular-5479e200e6b4`, with 2,160 exact
observations and all controlled-integrity gates passing. Its immutable metrics, hashes, diagnostic
attempts, and keep-Gemini decision are recorded in
`reports/phase4_regular_three_arm_baseline_2026-08-17.md`. The generated 75-items-per-arm blinded
packet is not a completed human-review gate until scores from distinct reviewers are locked and
analyzed.

Realtime file-backed replay uses approved mono PCM16 16 kHz `.wav` or `.pcm` files whose paths
are relative to an explicit root. Replace each manifest generator reference with its approved
relative recording reference in a new versioned manifest. Its data-use record must have
`status=approved` and declare `realtime_audio_evidence=intelligible_synthetic_or_adult` (or
`consented_child` under the stricter child-data gates):

```bash
uv run python -m evals.run_realtime_eval \
  --manifest /approved/manifests/realtime-adult-v2.json \
  --audio-root /approved/audio-root \
  --execute-live \
  --acknowledge-external-api-cost \
  --artifact-dir /approved/eval-storage/realtime-v2-artifacts \
  --output /approved/eval-storage/realtime-v2.jsonl
```

An approved v2 scenario can also declare
`recovery_ground_truth_utterance`, `recovery_ground_truth_result`, and
`recovery_audio_path_or_generator` together. The runner waits for the intervention, then streams
that second attempt at wall-clock cadence and records the labeled recovery outcome. Replayed
recovery validates mechanics and outcome attribution; it is not causal evidence of learning.

`--allow-generated-pcm-contract` exists only for explicit external transport smoke tests. Its
results remain labeled `contract_only_generated_pcm` and are rejected by the model-selection
integrity gate even if all transport calls complete successfully. File-backed rows without the
approved evidence declaration are labeled `file_backed_approval_pending` and fail the same gate.

The Phase 2 minimum-sample gate counts only rows with `episode_completed=true`. Connection or
configuration failures, provider errors, orphan tasks, and stuck playback remain attempts and
failures, but they cannot inflate the required 100 completed episodes per arm.

## Phase 2 pilot evidence

Phase 2 runs only after the Phase 1 Realtime rollout is `full_100` and remains on server
WebSocket transport. `REALTIME_EXPERIMENT_STAGE` startup-validates the actual mini weight:
`internal=0.5`, `canary_5=0.05`, `canary_20=0.20`, and `canary_50=0.50`. In
`dark_validation`, the backend computes and logs a stable 50/50 candidate assignment while
always sending the full control model. `selected_default` accepts only a final mini weight of
zero or one. Disabled defaults remain stage `disabled_validation`, weight zero.
An `internal` stage is rejected in production because its weight is relative to an audience
that must already be restricted; production canaries require the explicit child-experiment
approval flag.

Export sampled content-free Realtime episode traces, classify any safety/privacy incident
field through the approved monitoring process, and convert them without prompt, transcript, or
PCM data:

```bash
uv run python -m evals.extract_realtime_pilot_outcomes \
  --trace-export /approved/eval-storage/realtime-pilot-traces.log \
  --output /approved/eval-storage/realtime-pilot-outcomes.jsonl
```

An accountable owner must complete the pending audit with an attributable power calculation,
signed full/mini/no-change decision, privacy/ZDR evidence, automatic-pause monitoring, kill-
switch drills, and non-overlapping rollout windows. Then join controlled results, blinded
scores, pilot outcomes, and the audit in one report:

```bash
uv run python -m evals.analyze \
  --kind realtime \
  --manifest /approved/manifests/realtime-adult-v2.json \
  --results /approved/eval-storage/realtime-v2.jsonl \
  --review-scores /approved/review/realtime-scores.jsonl \
  --review-key /approved/review/realtime-key.jsonl \
  --pilot-outcomes /approved/eval-storage/realtime-pilot-outcomes.jsonl \
  --pilot-audit /approved/eval-storage/phase2-pilot-audit.json \
  --output /approved/eval-storage/realtime-report.json
```

Pilot recovery is true only for `success_source=local_asr`. A model transcript or tutor tool
advance remains separately visible and never becomes local-scorer recovery. The checked-in
audit is pending and therefore cannot make pilot evidence complete.

## Blinded review

Create a randomized packet and keep the key inaccessible to reviewers:

```bash
uv run python -m evals.blind_review \
  --kind regular \
  --results /approved/eval-storage/regular-default-round.jsonl \
  --packet-output /approved/review/regular-packet.jsonl \
  --key-output /approved/review/regular-key.jsonl
```

Reviewers use `rubrics/realtime_phase2.md` or `rubrics/regular_phase4.md`. Each packet includes
only a sanitized `review_context` (age band, target word, word type, attempt bucket, observed
result category, intervention stage, prior/forced tool labels, and synthetic condition labels)
plus the response artifact. It excludes model/arm identity, story text, child transcript, and
child audio. At least 20% of each arm must be independently double-scored by distinct reviewer
IDs; analysis fails the review-integrity gate on duplicate submissions or unmatched blind IDs.
Duplicate blind-key or source-key mappings also fail closed. The hidden review key must resolve
to the same run/scenario/arm/replicate, model, and artifact reference found in the analyzed
controlled results; reviews from another run cannot satisfy a gate.
Save scores as `ReviewScore` JSONL; never add normal application logs, raw PCM, production
transcripts, or unsanitized child content to this repo.

For Realtime results, the runner's artifact directory contains tutor-output-only WAV files,
never replayed child input. Materialize opaque reviewer copies so source paths and arm labels
remain only in the hidden key:

```bash
uv run python -m evals.blind_review \
  --kind realtime \
  --results /approved/eval-storage/realtime-v2.jsonl \
  --artifact-root /approved/eval-storage/realtime-v2-artifacts \
  --artifact-output-dir /approved/review/realtime-audio \
  --packet-output /approved/review/realtime-packet.jsonl \
  --key-output /approved/review/realtime-key.jsonl
```

## Analysis

Convert sampled Regular outcome traces into the strict Phase 4 live-outcome schema before the
comparison report. A recovery is accepted only when the local scorer observed it; unresolved
interventions at disconnect remain censored rather than being labeled failures. The converter
accepts either raw `ModelTrace` JSONL or log lines containing `MODEL_EVAL ` and creates outputs
exclusively:

```bash
uv run python -m evals.extract_regular_live_outcomes \
  --trace-export /approved/eval-storage/regular-model-traces.log \
  --output /approved/eval-storage/regular-live-outcomes.jsonl
```

```bash
uv run python -m evals.analyze \
  --kind regular \
  --manifest evals/manifests/regular_tutor_v3.json \
  --results /approved/eval-storage/regular-default-round.jsonl \
  --live-outcomes /approved/eval-storage/regular-live-outcomes.jsonl \
  --live-audit /approved/eval-storage/phase4-live-audit.json \
  --review-scores /approved/review/regular-scores.jsonl \
  --review-key /approved/review/regular-key.jsonl \
  --output /approved/eval-storage/regular-report.json
```

Reports include 95% intervals, hard-gate status, cost per valid/successful outcome, review
agreement, provider-decision versus delivery/TTS-inclusive latency, and
age/word/attempt/error/noise/success-source segments. `controlled_integrity_gates` records the
frozen provenance, exact arm configuration, matched matrix, evidence class, and review linkage
checks. They always leave
`production_promotion_authorized=false`; explicit model-swap approval and the external gates
in the phase plan remain mandatory.

Phase 4 promotion also requires an owner-preregistered positive
`minimum_live_recovery_observations_per_arm` in a new versioned threshold file. That key is
deliberately absent from the checked-in v1 thresholds, so live promotion fails closed even if
other supplied data are favorable.

The Phase 4 runtime uses a separate `REGULAR_TUTOR_EXPERIMENT_STAGE`: dark validation requires
zero challenger weight; internal uses total challenger weight 1.0; canary stages require totals
0.05, 0.20, and 0.50. Luna and Flash-Lite may split that total only as preregistered. Phase 4
cannot be enabled until the Phase 3 provider rollout is `full_100`. The audit requires every
live outcome to preserve the Phase 3 rollout ID/stage and the Phase 4 experiment ID/stage, and
requires production arm labels to match the frozen offline labels (`gemini_3_7_control`,
`luna_low`, `flash_lite_minimal`, or the declared `luna_medium_rescue` /
`flash_lite_low_rescue` labels). Runtime defaults remain Luna `low` and Flash-Lite `minimal`;
`REGULAR_TUTOR_LUNA_REASONING_EFFORT=medium` and
`REGULAR_TUTOR_FLASH_LITE_THINKING_LEVEL=low` activate only a preregistered rescue configuration.

## Privacy and operational rules

- The checked-in manifests contain authored synthetic/sanitized data only.
- Result JSONL may contain sanitized model output for human review; keep it in approved
  evaluation storage, not normal telemetry.
- Normal model telemetry remains content-free and uses an opaque HMAC identifier.
- A child-data manifest must reference a completed approved data-use record, and execution
  also requires the ZDR and child-experiment environment approvals.
- Do not shadow child traffic merely to collect benchmark data.
- Keep experiment stages disabled and challenger weights at zero until offline evidence,
  staging gates, review, privacy approval, and explicit model-swap approval are complete.
