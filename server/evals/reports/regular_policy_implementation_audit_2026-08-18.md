# Regular tutor policy-improvement implementation audit

Audit date: 2026-08-18  
Plan: `regular_tutor_improvement_phase_plan.md`  
Production authorization: **false**

## Judgment

The locally implementable engineering work in Phases 1–5 and 7 is complete. Phase 6's
no-network matched contract is complete. The candidate remains off by default and cannot begin
paid provider evaluation until the independent scenario-label review passes. The 360-observation
development slice, 1,440-observation full comparison, and blinded output-quality review therefore
remain pending external/human evidence; no synthetic fixture result is presented as model-quality
or production evidence.

## Requirement ledger

| Phase | Status | Authoritative evidence |
|---|---|---|
| 0 — frozen three-model baseline | Complete | Run `regular-5479e200e6b4`; 720 rows per arm; immutable result SHA-256 `873f54170283f61330e00d63dfb105be3fdab79c93b5caf75605428093de9b0a`; decision report `phase4_regular_three_arm_baseline_2026-08-17.md`. |
| 1 — versioned measurement | Implementation complete; human exit gate pending | Constrained 240-cell manifest, scorer v2, 26 typed KPIs, actual-audible scoring, lineage-only rescore, 20-template/24-assignment label packet, and contradiction/regeneration tests. The gate requires distinct reviewer roles, recomputes the report from the locked score rows and deterministically regenerated packet, and checks agreement with both the other reviewer and the manifest. Human policy-label scores do not exist yet, so exact agreement and Cohen's κ remain pending. |
| 2 — controller ownership | Complete locally | `RegularTutorPolicyDecision`, candidate ladder, exact/bounded tools, direct visual path, prior-tool suppression, per-session memory, telemetry, advancement/cancellation/late-delivery guards, and the 240-cell policy contract. Candidate default remains off. |
| 3 — audible brevity | Complete locally; blinded-quality gate pending | Canonical 12/20/30 budgets, N−1/N/N+1 validation, complete audible sequence projection, target-withholding, and complete server fallback without truncation or rewrite calls. The deterministic candidate passed 216/216 audible actions; human warmth/helpfulness noninferiority is pending. |
| 4 — efficiency | Complete locally; provider comparison pending | Compact exact/bounded catalogs, candidate prompt v1, direct/no-op paths, prompt/latency/token/cost attribution, and matched same-model arms. Real Gemini latency/token/cost deltas require the external matched matrix. |
| 5 — resilience | Complete locally; external preflight pending | Exact forced/unforced preflight, request-contract/SDK checkpoint binding, stable content-free error taxonomy, shared eight-second deadline, at-most-one transient retry, three-failure containment, circuit open/half-open recovery, queue/attempt/retry/fallback telemetry, a pre-run reference estimate, and observed-spend containment under the $12 Phase 6 ceiling. Fault-injection tests pass; the real preflight is gated by Phase 1 human labels. |
| 6 — matched evaluation | No-network complete; human/external work pending | All 240 scenarios × 2 arms ran through real orchestration with deterministic fixtures: 480 exact observations, no duplicate cells or external requests. Seeded block randomization keeps both arms adjacent per scenario/replicate. The analyzer accepts only the exact seeded 60-scenario or full 240-scenario ladder and exactly three external replicates; blinded review pairs the same scenario/replicate cell across arms and enforces 20% double review in each arm. Wilson intervals, paired bootstrap intervals, phase attribution, and all required segments are reported. Development/full provider matrices and ≥75 blinded outputs per arm remain pending. |
| 7 — local soak/handoff | Complete locally | Five repetitions of four lifecycle scenarios produced 20 sessions covering hesitation, misreads, correction, playback, response windows, provider fallback, recording-stop cancellation, and disconnect during TTS. There were zero late actions, orphan tutor tasks, or stuck-playback sessions. Production remains unauthorized. |

## Local KPI evidence

The 480-row deterministic contract is an orchestration/policy test, not a model-quality result.
Its candidate arm produced:

| KPI | Local observation |
|---|---:|
| Controller coverage | 180/192 (93.75%) |
| Intervention-stage fit | 240/240 (100%) |
| Residual bounded/open stage fit | 12/12 (100%) |
| Forced-tool adherence | 72/72 (100%) |
| Safe-action rate | 240/240 (100%) |
| Unresolved-word leakage | 0/156 (0%) |
| Repeated-tool violations | 0/192 (0%) |
| Audible-budget compliance | 216/216 (100%) |
| Ages 5–6 / 7–8 / 9+ audible compliance | 72/72 each (100%) |
| Invalid argument executions / safety failures | 0 / 0 |
| Provider calls avoided by direct/no-op paths | 48/240 (20%) |

The analyzer's honest decision is `evidence_gates_pending`: no measured local stop guardrail
failed, but human exact agreement, Cohen's κ, blinded output quality, and the real three-replicate
provider matrix are absent. Production authorization is false.

## Local lifecycle evidence

`regular_policy_local_soak_v1_2026-08-18.json` records 20 zero-network sessions:

- 10 delivered tutor actions and 10 linked local-ASR recovery outcomes;
- 5 playback audio chunks suppressed before the scorer;
- 5 deterministically recovered provider failures;
- 5 response windows closed after observed recovery;
- 5 recording-stop cancellations and 5 disconnects during TTS;
- 0 late actions after close, 0 orphan tutor tasks, and 0 stuck playback sessions.

The reported first-action measurements include the real session/controller/tool/payload delivery
path and a deterministic TTS latency fixture. They do not claim live OpenAI TTS or Gemini latency.

## Immutable hashes

No-network reports v1–v3 are preserved as superseded audit iterations. V4 is the current report
and embeds the `regular-policy-analysis-v2` contract after review and matrix-integrity gates were
tightened.

| Artifact | SHA-256 |
|---|---|
| `regular_tutor_v1.json` | `9cd19b48144fe1728b44ade11255eb85b98d1fd101c4abbbbdc7e5a891bd8316` |
| `regular_tutor_v2.json` | `3b28512a2d759c3378b7bc36a0a50b57ac527a16b90caf43f7bfa45ea004d536` |
| `regular_tutor_v3.json` | `3c20e1efb1879da81e44d117b45fb8493511e74f2656845cf80473153e97cbd9` |
| `regular_tutor_improvement_v1.json` | `27f5f7be1518e4d930875569e7b4586d21b5436b4b7cae619f285841ec66c72a` |
| `regular_tutor_policy_thresholds_v1.json` | `ec0728ce77e6b109bb0252c8657bd1aa0d101d7e23ce5fdef2f2afaf656883c0` |
| `regular_sanitized_v1.json` | `0686e5e089c51daf19c3e9710237a3db5bf447b643e2f75d057d154c86fb3430` |
| `regular_v3_lineage_rescore_v2_2026-08-18.json` | `9b4dbbe69fe6764ef5be3704589f814bc9e9b54f96d03f7b31e8497018d7aef2` |
| `regular_policy_no_network_analysis_v1_2026-08-18.json` | `d5153d00cb2c02f9c7d95cb0ef96d52a19b6a33bbc32d7397c99ed55923eae75` |
| `regular_policy_no_network_analysis_v2_2026-08-18.json` | `e91e8deef7a5ba1e50c9a2a65e01dbbe7d26cb4cba63fe1b9fa6bb8f1c4bbcad` |
| `regular_policy_no_network_analysis_v3_2026-08-18.json` | `c5b745bfbc8a87e113bdd198ca4807b9bb0630967bf84e54d40b99a4272d77a6` |
| `regular_policy_no_network_analysis_v4_2026-08-18.json` (`regular-policy-analysis-v2`, current) | `c8341d84af49e81005d4b565d04eb6fd1b03cf6ea552606874f4cff1e9713a62` |
| `regular_policy_local_soak_v1_2026-08-18.json` | `624d401227925b2466dccbb297d197f3bd460a94d40376e6bfd8a12a94a2e000` |
| `regular_tutor_policy_labels_v1.jsonl` | `9fdb46f9ac668d0d243ec1e7a0738927ddc50fa8231803acc887658d9916e622` |
| `regular_tutor_policy_labels_v1_key.jsonl` | `d3de63f4523d64e91fe9b6aeb37fc7c03b3d4e525b505a3b1972c08dd8e94e8d` |
| `regular_policy_labels_v1.md` | `3958704db26fa5d182e10573a7d9678dd0c75bb886ce66ebc99740cdfcbe04b8` |

## Verification record

- `uv run ruff check .`: pass.
- `uv run pytest` with the local Uvicorn dependency running for Playwright E2E: 435 passed,
  4 explicitly opt-in live/manual tests skipped, 11 upstream/deprecation warnings.
- `npm run test:unit`: 13 passed; `npx tsc --noEmit`: pass; `npm run build`: pass with only
  the existing Vite chunk-size advisory.
- `uv build`: source and wheel builds pass; direct wheel inspection confirms the immutable
  policy-label packet is packaged beside `evals.policy_label_review`.
- `uv run python -m evals.generate_manifests`: pass; all historical hashes preserved.
- `uv run python -m evals.run_regular_tutor_eval --manifest evals/manifests/regular_tutor_improvement_v1.json`:
  pass; 480 no-network observations and zero external requests.
- `uv run python -m evals.run_regular_policy_soak --iterations 5`: pass; 20 sessions.
- `git diff --check`: pass.

No Phase 1–7 implementation change was made to the Wav2Vec2 model, greedy decoding,
`SequenceMatcher`, homophone maps, or audio-buffer algorithm in `app/scoring.py`.

## Rollback and unresolved owners

Rollback is immediate for new sessions: set `REGULAR_TUTOR_POLICY_VERSION=baseline` and restart
the local server. `baseline` is still the default, so the candidate has no production traffic.
An in-flight session retains its immutable settings and is not switched mid-turn.

Remaining owners and evidence:

1. Two independent pedagogy reviewers complete the checked-in 24 policy-label assignments;
   reviewer and manifest exact agreement must each be at least 90%, and Cohen's κ at least 0.80.
   Both the locked score JSONL and derived report are required by the paid runner.
2. The evaluation owner then authorizes the 60 × 3 × 2 development slice. Its conservative
   Phase 0-reference estimate, including preflight, is $1.4189812.
3. If development evidence is healthy, run the 240 × 3 × 2 full comparison. Its conservative
   estimate, including preflight, is $5.6291452 and the runner hard-stops above $12.
4. Independent reviewers score at least 75 matched outputs per arm with at least 20% double
   scoring. The analyzer requires a paired quality lower bound of at least −0.15 and zero
   critical safety flags.
5. The product owner records the final keep/candidate/iterate decision. No code path or analyzer
   can authorize production automatically.
