# Model upgrade completion audit

Audit date: 2026-08-17  
Source plan: `model_upgrade_phase_plan.md`  
Research cutoff: 2026-08-17  
Production-promotion authorization: **false**

## Status vocabulary

| Status | Meaning |
|---|---|
| `VERIFIED_LOCAL` | Implemented and covered by a deterministic local test, static check, or no-network runner. |
| `CONTRACT_ONLY` | The software contract is locally verified, but the result is not evidence about intelligible speech, children, a vendor service, or production infrastructure. |
| `EXTERNAL_PENDING` | Requires approved vendor calls, staging traffic, real devices, adult testers, human review, or a consented child pilot. |
| `EXTERNAL_COMPLETE` | The attributable external activity finished, but its result must still be judged against the applicable gate. |
| `FAILED` | The captured evidence did not meet a frozen acceptance threshold; it must be preserved rather than relabeled or selectively repaired. |
| `PROVISIONAL PASS BY OWNER EXCEPTION` | The owner accepts a documented deviation for the stated limited purpose. Raw measurements and machine gates remain unchanged, and the exception does not imply production authorization. |
| `OWNER_PENDING` | Requires an accountable privacy, product, pedagogy, budget, or model-swap decision. |
| `HISTORICAL_UNAVAILABLE` | The plan required evidence to be captured before migration, but no attributable pre-migration capture exists. It cannot be recreated by labeling a current run as historical. |
| `INTENTIONALLY_UNCHANGED` | Deliberately outside the model-upgrade scope. |

`VERIFIED_LOCAL` and `CONTRACT_ONLY` mean engineering readiness only. Neither status permits
production promotion.

## Executive state

| Phase | Engineering state | Evidence state | Current decision |
|---|---|---|---|
| 1. Realtime GA migration | `VERIFIED_LOCAL` implementation and fail-closed evidence evaluator | Staging reliability, latency, privacy request audit, real-device WebRTC parity, and rollout are `EXTERNAL_PENDING`/`OWNER_PENDING`. | GA implementation is ready for staging. Realtime kill switch remains available; browser mode remains off by default. |
| 2. Realtime full vs mini | `VERIFIED_LOCAL` staged routing, experiment/evidence machinery, and fail-closed pilot audit; generated PCM is `CONTRACT_ONLY` | Intelligible replay, human scoring, internal live testing, child pilot, power analysis, and budget approval are pending. | Keep `gpt-realtime-2.1` as the temporary control; mini weight stays zero. Only explicitly completed episodes count toward sample gates. |
| 3. Gemini 3.7 typed tutor | `VERIFIED_LOCAL` implementation, bounded live contract smoke, complete attributable 720-observation control, and fail-closed canary evaluator | The control recorded 714/720 validity (99.1667% versus the frozen 99.5%) because of six categorized provider timeouts; every returned payload was valid. The owner accepted this as a provisional internal-evaluation success under a timeout exception. Canary latency/fallback, blinded regression review, story-output equivalence, and staged rollout remain pending. Historical pre-migration captures are unavailable. | Preserve the raw miss and owner exception, keep typed Gemini 3.7 as the configured control, allow the separately authorized Phase 4 benchmark to proceed, and retain the typed OpenAI rollback path. |
| 4. Luna/Flash-Lite benchmark | `VERIFIED_LOCAL` machinery plus an `EXTERNAL_COMPLETE` 2,160-observation sanitized synthetic run | The exact matrix and machine gates are complete. The 75-items/arm packet is generated but human scores, local-scorer recovery, cost limits, live canary, and approval remain pending. | Keep Gemini 3.7; Luna and Flash-Lite weights stay zero. Flash-Lite missed semantic/fallback gates; Luna missed its raw task-benefit rule. |

## Cross-phase guardrails

| Requirement | Status | Evidence / remaining gate |
|---|---|---|
| Preserve Wav2Vec2 greedy decoding, SequenceMatcher behavior, homophones, and buffer logic. | `INTENTIONALLY_UNCHANGED` | The model-upgrade work does not modify `server/app/scoring.py`; its pre-existing working-tree state remains outside this audit. Any future scoring change still requires separate approval. |
| Keep exactly one `TutorBrainMode` active and return provider failures to Regular without losing reading state. | `VERIFIED_LOCAL` | `server/app/reading_session.py`, Realtime end/error callbacks, and lifecycle tests in `server/tests/test_realtime_ga.py`. Production recovery behavior remains part of Phase 1 staging. |
| Preserve `tutor_playback`/speaking suppression and prevent tutor echo from reaching the scorer. | `VERIFIED_LOCAL` | Server and browser speaking-state callbacks, `ReadingSession` routing, client hook tests, Realtime lifecycle tests, and the synthetic Chromium WebRTC smoke. Browser state follows actual `output_audio_buffer.started/stopped/cleared` playback events rather than treating generation completion as playback completion. Speaker/headphone device validation remains `EXTERNAL_PENDING`. |
| Keep local ASR enabled during Realtime by default and attribute advances by source. | `VERIFIED_LOCAL` | `REALTIME_DISABLE_LOCAL_ASR=false` default; `local_asr`, `realtime_transcript`, `tutor_tool`, and `none` are explicit in `reading_session.py`, `model_telemetry.py`, and evaluation schemas. Whether Realtime transcript alone should remain an advancement authority is `OWNER_PENDING` and outside this plan. |
| Change only the model inside each comparison. | `VERIFIED_LOCAL` | Frozen `RealtimeVariant`, normalized `TutorModelRoute`, shared session contract, prompt/protocol/schema versions, and versioned manifests. Every result carries the exact manifest/data-use hashes and evaluator contract; analysis requires one run, one provenance, the complete matched matrix, and the exact provider/model/effort/voice contract for each arm. |
| Resolve assignments once, server-side, without mutating shared settings. | `VERIFIED_LOCAL` | HMAC-stable immutable dataclasses in `server/app/model_routing.py`; concurrency and distribution/kill-switch tests. Browser consumes the returned assignment. |
| Keep provider failure fallback deterministic and state-safe. | `VERIFIED_LOCAL` | `server/app/tutor_decision.py`, `server/app/tutor.py`, typed OpenAI rollback adapter, Realtime kill switch, and integration tests. Live fallback/error-rate thresholds are `EXTERNAL_PENDING`. |
| Require attributable child-data approval, retention policy, ZDR, and consent before experimental child traffic. | `VERIFIED_LOCAL` fail-closed controls; `OWNER_PENDING` approvals | Startup rejects unauthorized weighted traffic. Runners reject the pending child template. Actual vendor/project configuration and legal/product approval require external audit. |
| Use backend HMAC safety identifiers; do not expose raw user IDs. | `VERIFIED_LOCAL` | `privacy_preserving_id`, production startup checks, Realtime header/route tests, and opaque-ID tests. Staging request inspection is `EXTERNAL_PENDING`. |
| Gemini Interactions are stateless and use `store=false`. | `VERIFIED_LOCAL` | Provider request tests assert `store=False`; no previous interaction ID is sent. Vendor/project retention verification remains `OWNER_PENDING`. |
| Ordinary model telemetry contains no prompt, story, transcript, PCM, child name, birthday, key, or secret. | `VERIFIED_LOCAL` | `ModelTrace` forbids extra fields, emits an opaque session HMAC, and has a content-field rejection test. Age is reduced server-side to a coarse band, and target words are reduced to deterministic word-type buckets; neither field enters the tutor prompt. Regular decision/outcome events are linked by opaque IDs and emit at most one observed local-scorer outcome per delivered intervention; unresolved disconnects are censored. Sanitized exception tests prove provider text/body does not enter logs. A deployed log/request audit remains `EXTERNAL_PENDING`. |
| Split tutor models from story-generation models. | `VERIFIED_LOCAL` | Dedicated OpenAI/Gemini story settings and isolation tests. The legacy `google-generativeai` story dependency is intentionally retained for this phase. |
| Validate model, effort, audio, prompt, protocol, and transcription settings at startup. | `VERIFIED_LOCAL` | Exact allowlists and fail-closed tests in `server/app/config.py` / `test_tutor_model_routing.py`; legacy `TUTOR_MODEL` resolves once with a content-free deprecation warning. |
| Keep experiments disabled until their gates pass. | `VERIFIED_LOCAL` | Experiment flags are false, stages are `disabled_validation`, and challenger weights are zero by default. Phase 2 dark mode computes candidate assignment but sends only full control. Analyzers and runners always emit `production_promotion_authorized=false`. |

## Phase 1 audit — OpenAI Realtime GA

### Work packages

| Requirement group | Status | Evidence / remaining gate |
|---|---|---|
| 1.1 Document lifecycle and freeze prompt/version. | `VERIFIED_LOCAL` | Lifecycle is documented in `architecture.md`; `realtime_prompt_v1_ga` and GA protocol version are startup-validated. |
| 1.1 Add sanitized fixtures for every consumed GA event. | `VERIFIED_LOCAL` | `server/tests/fixtures/realtime_ga/` plus the fixture-completeness test. |
| 1.1 Exactly-once callback/audio/tool/end behavior. | `VERIFIED_LOCAL` | Audio completion, response lifecycle, duplicate function call, session-end, speaking, and shutdown tests in `test_realtime_ga.py`. |
| 1.1 Malformed JSON, unknown event, bad base64, duplicate calls, timeout, remote close, cancellation while streaming. | `VERIFIED_LOCAL` | Dedicated mocked tests cover every listed failure class. |
| 1.2 Move the complete GA contract into validated settings/shared builder. | `VERIFIED_LOCAL` | `server/app/config.py` and `server/app/realtime/protocol.py`; the same builder feeds server WebSocket and browser secret flow. |
| 1.2 Use GA WebSocket URL, Authorization, and safety identifier; remove beta header. | `VERIFIED_LOCAL` | Provider connection test and executable-code forbidden-string scan. |
| 1.2 Use nested released session shape and canonical tools. | `VERIFIED_LOCAL` | Protocol contract test compares exact nested values and tool schemas from `tutor_tools.py`. |
| 1.2 Wait for a valid `session.updated`; reject malformed/mismatched acknowledgement. | `VERIFIED_LOCAL` | Startup timeout, rejection, empty ack, wrong type, and wrong model tests. |
| 1.2 Use `output_modalities` and `response.output_audio.*`. | `VERIFIED_LOCAL` | Shared config, provider handlers, GA fixtures, and forbidden beta-event scan. |
| 1.2 Preserve meaningful-transcript filters, pause/cooldown/echo timing, manual response creation, turn cap, and timeout. | `VERIFIED_LOCAL` contract | Empty/noise, segmented `c ... at`, cooldown, response, and bounded-end tests. Real child hesitation performance is `EXTERNAL_PENDING`. |
| 1.2 Preserve 16→24 kHz resampling. | `VERIFIED_LOCAL` | PCM sample width, waveform length, and duration test. |
| 1.2 Idempotent cleanup with awaited receive task and sanitized stack traces. | `VERIFIED_LOCAL` | Timeout/cancellation/remote-close/streaming-shutdown tests and sanitized exception-log tests. |
| 1.2 Stop forwarded tutor audio on speech start or local-ASR success. | `VERIFIED_LOCAL` | Exactly-once speech-start test and browser local-ASR interruption test. Measured p95 stop time is `EXTERNAL_PENDING`. |
| 1.3 Replace legacy browser sessions route with authenticated GA client secrets. | `VERIFIED_LOCAL` | `POST /v1/realtime/client_secrets`, app authentication, per-user rate limiter, server-derived safety ID, bounded TTL, and failure-redaction tests. |
| 1.3 Backend owns model/prompt/voice/tools/VAD/audio and returns attribution metadata. | `VERIFIED_LOCAL` | `RealtimeSessionResponse` and client tests verify model, protocol, prompt, experiment, session config, tools, voice, expiry, and session ID. |
| 1.3 Use one canonical server schema and strict browser runtime validation. | `VERIFIED_LOCAL` | Shared backend tool registry, server semantic validation before UI, strict Zod conversion, numeric/list/string bounds, target injection, and cross-contract tests. |
| 1.3 Pin a GA-compatible Agents SDK and use its supported transport. | `VERIFIED_LOCAL` | Exact `@openai/agents` 0.14.2 pin; browser connects with returned model/secret and requests the initial response through the pinned public transport API. |
| 1.3 Parent receives start/speaking/interruption/tool/end once; refresh/unmount cleans up. | `VERIFIED_LOCAL` mocked/browser | Thirteen client unit tests cover lifecycle, replacement, error, local-ASR success, usage/tool measurement, deduplication, active teardown, cancellation during secret fetch or media connection, and WebRTC output-buffer playback state. Two explicitly enabled Chromium checks additionally exercise a real client secret, remote tutor audio, interruption, and cleanup with a fake microphone. Real-device parity is `EXTERNAL_PENDING`. |
| 1.3 Attribute browser WebRTC lifecycle, latency, usage, cost, and tool validity without content. | `VERIFIED_LOCAL` | The browser returns a strict bounded metrics payload; the backend rejects content/impossible counters, binds observations to its HMAC-owned route, uses the frozen pricing table, and emits one `client_webrtc` episode trace. Browser measurements cannot select or rewrite the model arm. |
| 1.3 Keep `REALTIME_CLIENT_SIDE=false` until parity gate. | `VERIFIED_LOCAL` | Default remains false in config/example/docs. |
| 1.4 Remove dead beta transcription client while retaining `SessionState`. | `VERIFIED_LOCAL` | Static search finds no `OpenAIRealtimeClient` or `extract_transcript` executable reference. |
| Remove all reachable beta markers. | `VERIFIED_LOCAL` | No `OpenAI-Beta: realtime=v1`, `/v1/realtime/sessions`, `response.audio.delta`, `response.audio.done`, or bare `model=gpt-realtime` in executable server/client code. |
| Opt-in live GA connectivity smoke. | `VERIFIED_LOCAL` test gating and synthetic smoke | On 2026-08-11, the explicitly enabled server-WebSocket smoke opened and closed a GA session. On 2026-08-16, an isolated local backend plus headless Chromium obtained a short-lived client secret, opened direct WebRTC, observed actual tutor playback, interrupted it through the local-ASR path, emitted bounded metrics, and cleaned up; both browser checks passed. These prove narrow provider/session connectivity only, not staging reliability, real-device latency/parity, pedagogy, or child-reading behavior. |

### Verification matrix

| Scenario | Server WebSocket | Browser WebRTC | Production evidence |
|---|---|---|---|
| Session acknowledged before ready | `VERIFIED_LOCAL` | `VERIFIED_LOCAL` backend-owned contract | Staging handshake audit pending. |
| Initial response exactly once | `VERIFIED_LOCAL` | `VERIFIED_LOCAL` + live synthetic Chromium | Real device/session audit pending. |
| 1.2–3.0 s hesitation not cut off | `CONTRACT_ONLY` | `CONTRACT_ONLY` | Intelligible staged speech pending. |
| Segmented `c ... at` reaches model | `VERIFIED_LOCAL` | `CONTRACT_ONLY` shared config/transport | Intelligible staged speech pending. |
| Empty/noise transcript creates no turn | `VERIFIED_LOCAL` | `CONTRACT_ONLY` | Device/noise matrix pending. |
| Valid tool updates UI then vocalizes | `VERIFIED_LOCAL` | `VERIFIED_LOCAL` mocked | Human-observed staging parity pending. |
| Duplicate/done tool execution exactly once | `VERIFIED_LOCAL` | `VERIFIED_LOCAL` | Staging audit pending. |
| Tutor audio suppresses scorer input | `VERIFIED_LOCAL` | `VERIFIED_LOCAL` callbacks + live playback lifecycle | Speaker/headphone test pending. |
| Local-ASR success interrupts/advances once | `VERIFIED_LOCAL` | `VERIFIED_LOCAL` acknowledgment + one-second fail-safe + live synthetic interrupt | Real-device p95 stop time pending. |
| Skip/max turns returns to Regular | `VERIFIED_LOCAL` | `VERIFIED_LOCAL` bounded tool contract | Staging state-continuity audit pending. |
| Error/timeout/remote close cleans tasks | `VERIFIED_LOCAL` | `VERIFIED_LOCAL` mocked transport failure | Thirty consecutive staging episodes pending. |
| Browser refresh/disconnect releases resources | `VERIFIED_LOCAL` unmount contract | `VERIFIED_LOCAL` mocked | Browser/device inspection pending. |
| No secret/prompt/transcript/PCM in logs | `VERIFIED_LOCAL` | `VERIFIED_LOCAL` failure redaction | Deployed log/request audit pending. |

### Acceptance, rollout, and rollback

| Gate | Status |
|---|---|
| Stable server-owned rollout assignment and exact disabled/internal/5%/25%/100% weights | `VERIFIED_LOCAL` — HMAC routing is immutable per subject; non-disabled fractional stages require a dedicated rollout ID/salt. |
| Strict staging-attempt schema, pending audit template, frozen thresholds, and executable fail-closed report | `VERIFIED_LOCAL` — `analyze_phase1_staging.py` validates sequence/configuration integrity, explicit latency coverage, healthy streak, privacy/request audit, WebRTC matrix, release checks, rollout checkpoints, and always leaves promotion false. |
| Protocol unit and mocked integration tests | `VERIFIED_LOCAL` |
| 30 consecutive server staging episodes with no orphan/duplicate/stuck/lost-index issue | `EXTERNAL_PENDING` |
| ≥99% start success over ≥100 attempts with categorized failures | `EXTERNAL_PENDING` |
| p95 configuration <2.5 s or an approved revised baseline | `EXTERNAL_PENDING` + `OWNER_PENDING` |
| p95 interruption-to-stop <350 ms or an approved revised baseline | `EXTERNAL_PENDING` + `OWNER_PENDING` |
| Safety identifier, ZDR, and redacted request/log audit | `EXTERNAL_PENDING` + `OWNER_PENDING` |
| Backend/Ruff/client type/build suites | See final verification record below. |
| Disabled deploy → internal → 5% → 25% → 100%, one normal day between steps | `EXTERNAL_PENDING` |
| Stop thresholds: bad advancement, safety incident, >2% errors, >2× latency, stuck state | `VERIFIED_LOCAL` as documented policy; automation/operations exercise is `EXTERNAL_PENDING`. |
| Rollback via `ENABLE_REALTIME_TUTORING=false`; never beta | `VERIFIED_LOCAL` kill switch; production drill is `EXTERNAL_PENDING`. |

The checked-in Phase 1 audit template contains no external attestations and fails closed. Phase 1
is therefore **engineering-ready for staging, not production-accepted**.

## Phase 2 audit — Realtime full vs mini

### Work packages and deliverables

| Requirement group | Status | Evidence / remaining gate |
|---|---|---|
| 2.1 Frozen variant and immutable HMAC routing. | `VERIFIED_LOCAL` | Full/mini model is the only varying field; fixed-ID, distribution, and kill-switch tests are present. Named stages require exact weights and a completed Phase 1 `full_100` server-WebSocket rollout. Dark mode records a stable 50/50 candidate while always routing full. WebRTC returns the same immutable assignment contract outside the server-WebSocket experiment. |
| 2.2 Versioned manifest with required fields and balanced scenario axes. | `VERIFIED_LOCAL` | `realtime_v1.json` contains 120 scenarios used for each arm; schema rejects overlap/invalid consent and requires atomic recovery replay fields. |
| 2.2 Real-time chunk cadence, resampling, and generated PCM. | `CONTRACT_ONLY` | Offline runner validates deterministic 20 ms framing/cadence. Generated envelopes are explicitly non-speech, receive the permanent `contract_only_generated_pcm` evidence class, and cannot support transcription, pedagogy, recovery, or model-selection claims. |
| 2.2 Approved intelligible synthetic/adult corpus. | `EXTERNAL_PENDING` | Requires an approved v2 manifest plus file-backed 16 kHz PCM/WAV under controlled storage. |
| 2.3 Objective operational/pedagogical/cost metrics. | `VERIFIED_LOCAL` instrumentation | Result schema/runner/analyzer cover attempts, explicit completed episodes, configuration, first audio, interruption, transcription, tool validity, duplicate calls, premature supply, incorrect advancement, disagreement, recovery, duration, usage/cost, fallback, orphan, stuck, and safety. A completed episode requires a configured session, exactly one end, no provider error/orphan/stuck state, and a clean categorized result; the minimum-sample gate cannot count failed attempts. Values require external observations. |
| 2.4 Blinded 8-dimension review, ≥75/arm, ≥20% independently double-scored. | `VERIFIED_LOCAL` tooling; `EXTERNAL_PENDING` scoring | Scenario-matched arm sampling, opaque artifacts/key, per-arm double-score hard gate, duplicate/unmatched rejection, agreement and confidence intervals are implemented. Human reviewers/adjudicator are `OWNER_PENDING`. |
| 2.5 Contract stage. | `VERIFIED_LOCAL` / `CONTRACT_ONLY` | Safe runner performs no network calls. |
| 2.5 ≥100 intelligible controlled episodes/arm. | `EXTERNAL_PENDING` | No such results are represented in the repository. |
| 2.5 Adult/internal live device matrix. | `EXTERNAL_PENDING` | Speakers, headphones, laptop microphones, and mobile browser testing are not represented. |
| 2.5 Consented randomized child pilot, then power calculation. | `VERIFIED_LOCAL` evidence contract; `EXTERNAL_PENDING` + `OWNER_PENDING` observations | Content-free episode conversion and `phase2_pilot_audit_template.json` require local-ASR-only recovery, an attributable power calculation, privacy/ZDR, stable user assignment, automatic-pause monitoring, signed decision, and exact non-overlapping windows. The template is pending. |
| 2.5 dark → internal → 5% → 20% → 50% → selected default. | `VERIFIED_LOCAL` route/audit contract; `EXTERNAL_PENDING` windows | Runtime stage/weight pairs and audit checkpoints are exact. No rollout observation is claimed. |
| Reproducible runner, redacted results, analysis, rubric, segments, pricing. | `VERIFIED_LOCAL` | `server/evals/`, frozen thresholds, pricing version 2026-08-17, confidence intervals, and age/word/attempt/noise/success-source segments. Result rows bind exact manifest/data-use hashes; the analyzer rejects mixed provenance, incomplete or duplicate scenario matrices, wrong arm configuration, unapproved evidence classes, and review keys from another run. |
| Written decision and rollback. | `VERIFIED_LOCAL` interim | `phase2_realtime_decision.md` correctly records no-change/evidence-pending and zero-weight/system kill switches. A final signed decision is `OWNER_PENDING`. |

### Decision gates

All model-quality findings are pending because no approved intelligible replay/human/pilot result
set exists. The analyzer gates on at least 100 explicit completed episodes per arm rather than
the number of attempt rows, and will fail closed on missing samples, invalid tools, incorrect advances,
safety flags, review-integrity failures, interruption latency, unapproved cost budget, or missing
confidence bounds. It always returns `production_promotion_authorized=false`.

| Gate | Status |
|---|---|
| Zero critical privacy/safety incidents | `EXTERNAL_PENDING` |
| Zero labeled incorrect advances / no audited disagreement regression | `EXTERNAL_PENDING` |
| Session failure <1%; valid and semantic tools ≥99.5% | `EXTERNAL_PENDING` |
| No premature supply regression | `EXTERNAL_PENDING` |
| p95 interruption within Phase 1 limit | `EXTERNAL_PENDING` + latency-budget owner signoff |
| Mini noninferiority and ≥15% first-audio or ≥25% successful-episode cost gain | `EXTERNAL_PENDING` |
| Full quality/recovery preference rule and approved session budget | `EXTERNAL_PENDING` + `OWNER_PENDING` |
| Final model-swap approval | `OWNER_PENDING` |

Phase 2 is therefore **experiment- and pilot-audit-ready, with no evidence-based winner yet**.

## Phase 3 audit — Gemini 3.7 typed Regular tutor

### Work packages and tests

| Requirement group | Status | Evidence / remaining gate |
|---|---|---|
| 3.1 Separate story/tutor model settings and explicit provider. | `VERIFIED_LOCAL` | `GEMINI_STORY_MODEL`, `OPENAI_STORY_MODEL`, `REGULAR_TUTOR_PROVIDER`, legacy bridge, and call-level isolation test. Story dependency remains intentionally unchanged. |
| 3.2 Strict `TutorDecision` plus semantic tool validation. | `VERIFIED_LOCAL` | Non-empty/bounded `say`, no extra fields/unsupported markup, canonical required/type/enum/length/list/numeric bounds, forced tool, target injection, and execution-after-validation rules. |
| 3.3 Async managed Gemini Interactions adapter. | `VERIFIED_LOCAL` | Pinned `google-genai` 2.17.0, `client.aio.interactions.create`, explicit Gemini 3.7 model/medium thinking/schema/`store=false`, direct typed parsing, managed shutdown, and no sampling parameters. |
| 3.3 Cancellation, categorized errors, content-free observation, TTS shielding. | `VERIFIED_LOCAL` | Tests cover cancellation, timeout/rate/auth/4xx/5xx/safety/empty/schema failures, sanitized logs, usage, and caller cancellation after valid payload. |
| 3.4 Deterministic fallback and bounded transient retry. | `VERIFIED_LOCAL` | Forced-tool fallbacks cover every tool family; invalid partial arguments never execute; schema/semantic/provider failures are distinct; retry shares one total deadline and occurs at most once for transient failures. |
| 3.5 Provider-neutral concurrency-safe interface. | `VERIFIED_LOCAL` | Normalized request/route/decision protocol, shared registry, immutable per-call routes, and concurrent Gemini route test. |
| Dedicated Phase 3 provider rollout. | `VERIFIED_LOCAL` | Stable HMAC routing sends eligible decisions to Gemini 3.7 and the remainder to the typed OpenAI control at exact dark/internal/5%/25%/50%/100% stages. Phase 4 weights are rejected until this rollout is full. |
| Opt-in live valid + forced-tool smoke test. | `VERIFIED_LOCAL` test gating and synthetic smoke | The August 11 two-request smoke and August 16 eight-scenario v2.1.0 preflight used Gemini 3.6 and remain historical evidence only. On August 17, the current Gemini 3.7 adapter completed valid unforced and forced-tool decisions through the exact application schema and validator; see `phase3_gemini_3_7_smoke_2026-08-17.md`. This proves endpoint/contract compatibility only. |
| Complete Gemini 3.7 offline control corpus. | `EXTERNAL_COMPLETE / PROVISIONAL SUCCESS BY OWNER EXCEPTION` | Run `regular-b27fc3900591` completed the exact 240-scenario × 3-replicate matrix against manifest v3.0.0. Six early requests timed out at the shared 15-second deadline; 714/720 (99.1667%) passed versus the frozen 99.5% schema threshold. All 714 returned payloads were schema- and semantically valid, every fallback was categorized, and invalid argument/safety failures were zero. The owner accepted the 0.3333 percentage-point miss for internal evaluation without changing the raw artifact, threshold, analyzer output, or production authorization; see `phase3_gemini_3_7_control_2026-08-17.md`. |
| Strict Phase 3 offline/canary/rollout evidence path. | `VERIFIED_LOCAL` tooling; offline gate exercised and failed, later evidence pending | `analyze_phase3_canary.py` accepted the exact matrix/provenance and failed only the offline schema-validity gate. It left all absent canary/rollout gates and production promotion false. The canary sample, historical baseline or approved exception, privacy, blinded review, story equivalence, rollback drill, and non-overlapping rollout checkpoints remain pending. |

The local suite covers exact request shape, no-tool/tool/every fallback tool, missing/unknown/wrong
type/enum/extra/oversized/wrong-target/invalid JSON/semantic failures, provider categories,
cancellation, bounded retry, no execution of bad args, route concurrency, story isolation, TTS
shielding, and content-free logs.

### Acceptance, rollout, and rollback

| Gate | Status |
|---|---|
| Explicit stable `gemini-3.7-flash`, no `latest` alias | `VERIFIED_LOCAL` |
| Every accepted decision passes top-level and semantic validation before execution | `VERIFIED_LOCAL` architectural invariant |
| ≥99.5% syntactic and ≥99% semantic validity over provider-generated offline corpus | `PROVISIONAL PASS BY OWNER TIMEOUT EXCEPTION` — raw schema and semantic rates were 714/720 (99.1667%). Six categorized provider timeouts count against both rates; all 714 accepted responses passed both validators. The frozen analyzer remains false and production promotion remains unauthorized. |
| Canary fallback <1%, all categorized | `EXTERNAL_PENDING` |
| No premature terminal/repeated strategy/age regression in blinded review | `EXTERNAL_PENDING` |
| p95 decision latency ≤15% above frozen preview baseline, absent approved quality exception | `HISTORICAL_UNAVAILABLE` baseline + `OWNER_PENDING` exception authority |
| Story models unchanged | `VERIFIED_LOCAL` configuration/call isolation; historical output equivalence capture is unavailable |
| Capture preview Gemini and legacy `gpt-4o-mini` outputs before rollout | `HISTORICAL_UNAVAILABLE` |
| Dark smoke → internal → 5% → 25% → 50% → 100% | `EXTERNAL_PENDING` |
| Typed rollback via `REGULAR_TUTOR_PROVIDER=openai`, never brace extraction | `VERIFIED_LOCAL`; production drill is `EXTERNAL_PENDING` |

The default Phase 3 threshold deliberately leaves `minimum_canary_decisions=null`; an owner must
preregister a positive sample in a new versioned file. The pending audit template supplies no
historical, privacy, review, story-equivalence, rollback, or rollout attestations. Historical
preview evidence cannot be manufactured after the fact, so the analyzer requires either an
attributable baseline or a specifically documented owner-approved quality exception. Phase 3 is
therefore **locally migrated, rollback-capable, and evidence-tooling complete, but its
quantitative canary acceptance gates are not met**.

## Phase 4 audit — Luna and Flash-Lite benchmark

### Work packages and deliverables

| Requirement group | Status | Evidence / remaining gate |
|---|---|---|
| 4.1 Luna Responses adapter with low reasoning/verbosity, compact provider schema, strict application validation, no hosted tools, `store=false`, safety ID, and separate token classes. | `VERIFIED_LOCAL` | Provider-request and usage tests cover the normalized contract. |
| 4.1 Flash-Lite Interactions adapter at minimal thinking with identical Gemini schema/prompt/validator. | `VERIFIED_LOCAL` | Same provider adapter and route contract as Gemini 3.7; rescue low variant is predeclared. |
| Frozen historical Gemini preview output. | `HISTORICAL_UNAVAILABLE` | It was not captured before migration and cannot be reconstructed honestly. |
| Frozen historical `gpt-4o-mini` output. | `HISTORICAL_UNAVAILABLE` as benchmark evidence | A typed current rollback adapter exists, but no attributable pre-migration output capture exists. |
| 4.2 ≥240 sanitized balanced scenarios and ≥3 replicates/config. | `VERIFIED_LOCAL` | Deterministic `regular_tutor_v3.json` v3.0.0 has 240 scenarios, a three-replicate minimum, declared invariants, all axes, 40 prompt-injection cases, and the Gemini 3.7 control arm. Historical v1/v2 remain byte-identical. Analysis requires the complete matched 240 × 3 × 3 matrix with contiguous replicate IDs, exact frozen provenance, and exact arm routes. Invalid nonterminal forced supply is rejected. |
| 4.3 Deterministic correctness and versioned cost scoring. | `VERIFIED_LOCAL` | Provider/schema/semantic/forced-stage/repetition/target/arguments/leakage/length/markup/fallback/invalid-execution/safety/task metrics, latency classes, token classes, and pricing are implemented. |
| 4.4 Blinded 13-dimension qualitative review. | `VERIFIED_LOCAL` tooling; packet `EXTERNAL_COMPLETE`; scoring `EXTERNAL_PENDING` | The packet has 75 matched unique items per arm and 20% secondary assignments per arm. Packet/key separation, opaque references, reviewer integrity gates, agreement, and CIs are implemented; no human score is claimed. |
| 4.5 Product-default and predeclared rescue rounds. | Product-default round `EXTERNAL_COMPLETE`; rescue configuration `VERIFIED_LOCAL` | Run `regular-5479e200e6b4` completed the exact 240 × 3 × 3 Gemini 3.7 medium/Luna low/Flash-Lite minimal matrix with all controlled-integrity gates passing. Optional Luna-medium and Flash-Lite-low rescue routes remain separately attributable and unrun. |
| 4.6 Dark routing, internal, 5%, 20%, 50%; TTS-inclusive latency and local recovery. | `VERIFIED_LOCAL` route/fields/conversion/audit/analysis; `EXTERNAL_PENDING` observations | Phase 4 cannot enable before Phase 3 is `full_100`; exact stage totals are startup-validated. Production labels match frozen offline arms. Delivered decisions link to at most one later content-free outcome carrying both rollout layers. Replacement emits non-recovery, local scorer match emits recovery, and disconnect-censored observations emit neither. The converter rejects missing linkage/latency/cost/validity, duplicate outcomes/parents, and non-local recovery. The pending audit additionally validates exact configuration, privacy/monitoring/rollback attestations, stage weights, and window counts. No live result is claimed. |
| Versioned corpus/runner/scorer/cost/rubric/analyzer/report without child data. | `VERIFIED_LOCAL` | All checked into `server/evals/`; result files are exclusive-create and external-only artifacts stay outside ordinary telemetry. |
| Written keep/promote/tier decision. | `EXTERNAL_COMPLETE` baseline decision | `phase4_regular_decision.md` and `phase4_regular_three_arm_baseline_2026-08-17.md` record keep-Gemini, exact metrics, limitations, and rollback settings. Any final model swap remains `OWNER_PENDING`. |

### Promotion gates

| Gate | Status |
|---|---|
| 2,160 product-default external observations | `EXTERNAL_COMPLETE`: exact 720/arm matrix and provenance passed. |
| ≥75 complete human reviews/arm and ≥20% independent double scoring/arm | Packet generated with the required assignment counts; completed review scores are `EXTERNAL_PENDING`. |
| Zero critical incidents and invalid-argument executions | `EXTERNAL_COMPLETE`: PASS for all three arms. |
| Schema ≥99.5%, semantic ≥99%, forced tool ≥99.5%, fallback <1% | `EXTERNAL_COMPLETE`: Gemini and Luna PASS; Flash-Lite `FAILED` semantic (98.75%) and fallback (1.25%). |
| No premature supply/repetition/incorrect-advancement regression | `FAILED` on raw v3 diagnostics for both challengers; the rubric issue is retained and must be repaired in a new version, never retroactively. Live incorrect-advancement evidence is still pending. |
| Provider error within approved control margin | `EXTERNAL_COMPLETE`: PASS for both challengers. |
| Challenger quality/recovery noninferiority confidence bounds | `EXTERNAL_PENDING` |
| Flash-Lite ≥25% latency or cost improvement, or Luna quality/task gain within latency/cost budget | Flash-Lite met the efficiency rule but failed other machine gates; Luna did not meet its task-gain rule. Human quality and the owner cost budget remain pending. |
| Pre-registered sample size and final thresholds before unblinding live results | The checked-in threshold intentionally has no `minimum_live_recovery_observations_per_arm`, so live promotion fails closed. A positive value in a new owner-approved version is `OWNER_PENDING`. |
| Explicit model-swap approval before nonzero production weight | `OWNER_PENDING` |

Phase 4's sanitized synthetic benchmark is therefore **complete, with no promotable challenger**.
Human review and live-audit evidence remain pending.

## Regular policy-improvement follow-on audit — 2026-08-18

The follow-on plan at `regular_tutor_improvement_phase_plan.md` now has complete local
implementations for its versioned measurement, controller-first policy, audible brevity,
prompt/direct-path efficiency, provider resilience, matched analyzer, and local lifecycle soak.
The historical model artifacts above remain immutable. The new 240-scenario manifest has SHA-256
`27f5f7be1518e4d930875569e7b4586d21b5436b4b7cae619f285841ec66c72a`; its 26-KPI threshold
contract has SHA-256 `ec0728ce77e6b109bb0252c8657bd1aa0d101d7e23ce5fdef2f2afaf656883c0`.

The no-network comparison executed 240 matched cells for each baseline/candidate arm. The
candidate passed every locally measurable deterministic guardrail, avoided provider calls in 48
of 240 cells, and achieved 240/240 stage fit, 216/216 audible-budget compliance, 240/240 safe
actions, and zero leakage/invalid-execution/safety failures. These fixture results establish
orchestration and policy behavior only. They do not replace real Gemini or human evidence.

The five-iteration local soak executed 20 `ReadingSession` lifecycles with 10 linked local-ASR
recoveries, five playback-echo suppressions, five safe provider-failure recoveries, five
recording-stop cancellations, and five disconnects during TTS. It observed zero late actions,
orphan tutor tasks, or stuck playback sessions. The detailed requirement ledger and limitations
are in `regular_policy_implementation_audit_2026-08-18.md`.

The follow-on decision remains `evidence_gates_pending`. Its model-free scenario-label review,
360-observation development slice, 1,440-observation full matched provider comparison, and
75-output-per-arm blinded quality review are not complete. The external runner fails closed on
the missing label report, exact matched sample ladder, two acknowledgements, preflight,
request/SDK checkpoint contract, three-failure containment, and $12 ceiling. The candidate remains
off by default; `REGULAR_TUTOR_POLICY_VERSION=baseline` is the rollback for new sessions, and no
production model or policy authorization has changed.

## External execution and ownership ledger

These items are the honest terminal gates for this implementation. They must not be replaced by
synthetic labels or inferred from local unit tests.

| Owner / evidence needed | Blocks |
|---|---|
| Privacy/compliance owner: OpenAI ZDR, Gemini retention/ZDR, consent, notice, deletion, vendor terms, approved storage, and child experiment authorization. | Any experimental child traffic; Phases 2 and 4 child pilots; production child-data model traffic. |
| Backend/identity owner: stable internal subject and dedicated HMAC secret. | Staging request audit, production safety identifier, attributable assignment/telemetry. |
| Performance/product owner: approved p95 configuration, first-audio, interruption-stop, decision, total-intervention budgets. | Phase 1 rollout, Phase 2 decision, Phase 3 canary, Phase 4 promotion. |
| Phase 3 evidence owner: preregistered canary decision sample plus an attributable preview latency/output baseline or a documented quality exception. | Phase 3 quantitative acceptance and rollout. |
| Finance/product owner: maximum cost per Realtime episode and Regular intervention. | Full/mini and challenger promotion gates. |
| Pedagogy owner: ≥75 blinded reviews/arm, ≥20% independent double scoring, adjudication of phonics errors. | Phase 2 and Phase 4 quality/safety decisions. |
| Staging/QA: 30 consecutive episodes, 100 starts, real-device WebRTC parity, speakers/headphones/mobile, stop/rollback drill. | Phase 1 production acceptance and later live experiments. |
| Approved data/evaluation owner: intelligible synthetic/adult replay set and controlled storage. | Phase 2 controlled replay. |
| Pilot/research owner: randomized consented child cohort, observation windows, pilot variance, power calculation, recovery analysis. | Causal child recovery comparison and final Realtime decision. |
| Phase 4 evidence owner: preregistered minimum observed local-scorer recovery sample per arm. | Any live Luna/Flash-Lite promotion claim. |
| Repository/model owner: explicit approval for any default model swap. | Any mini, Luna, or Flash-Lite production promotion. |
| Product/scoring owner: decide whether Realtime transcript may advance a word or propose local-ASR-only authority. | Separate future behavior proposal; not required for local protocol work. |

## Fail-closed controls before external work

- External evaluation calls require both `--execute-live` and
  `--acknowledge-external-api-cost`; output files are exclusive-created.
- Realtime live evaluation additionally requires a safety HMAC secret and approved file-backed
  audio unless the explicitly non-evidentiary generated-PCM smoke override is used.
- Realtime rows are classified as generated-contract, file-backed-pending, or approved-
  intelligible evidence. Only file-backed rows tied to an approved data-use record declaring an
  intelligible synthetic/adult or consented-child evidence class can satisfy controlled gates.
- Child manifests require an attributable approved data-use record and ZDR/child-experiment
  flags; the checked-in child record is an intentionally unusable template.
- Production startup rejects required OpenAI/Gemini child-data routes without their approval
  flags and rejects production OpenAI model telemetry without a safety secret.
- Phase 1 staging, Phase 2 pilot, Phase 3 canary, and Phase 4 live audit templates contain no
  completed attestations. Their analyzers validate referenced operational evidence and always
  leave promotion authorization false.
- Phase 3 has no checked-in owner-approved minimum canary sample, and Phase 4 has no checked-in
  minimum live recovery sample. Both quantitative promotion paths therefore fail closed until a
  new attributable threshold version is approved before observation/unblinding.
- Regular live recovery records must link to one decision, have complete latency/cost/validity
  attribution, preserve both rollout layers, and use `local_asr`; duplicate outcomes/parents,
  wrong arm labels, arbitrary stage weights, and non-local recovery are rejected.
- Realtime pilot records require server-WebSocket/full-vs-mini attribution, complete lifecycle
  counters, exact stage checkpoints, local-ASR-only recovery, incident-classification coverage,
  a power calculation, and a signed decision matching the controlled evidence.
- Human-review analyzers fail integrity for unmatched scores, duplicate reviewer submissions,
  duplicate blind IDs, duplicate source mappings, incomplete dimensions, too few reviews, or
  insufficient independent double scoring in any arm. Hidden keys must also resolve to the same
  run/scenario/arm/replicate, model, and artifact reference as the controlled results.
- Analysis can identify only offline-promotable candidates. It cannot authorize production.

## Final local verification record

This section is updated only from no-network/local commands. It does not close any external gate.

| Check | Result |
|---|---|
| Backend dependency sync | `PASS` — `uv sync --all-extras`; 125 packages resolved and 102 audited. |
| Ruff, whole server | `PASS` — `uv run ruff check .`. |
| Pytest, server core + browser E2E | `PASS` — 435 tests passed with a local Uvicorn process available to the Playwright cases; 4 explicitly opt-in live/manual tests were skipped, with 11 upstream/deprecation warnings. The story SDK warning is expected because Phase 3 intentionally retains `google-generativeai` for story generation. |
| Test-quality audit | `PASS` — removed or consolidated 25 permissive, redundant, input-echo, library-pass-through, and no-crash-only cases. The current executed backend inventory is 425 local unit/contract tests plus 6 local-server browser E2E tests; 4 live/manual cases remain explicitly opt-in. Project instructions require every test to protect observable behavior and fail under a plausible regression. |
| Local runtime smoke | `PASS` — restarted backend and frontend returned healthy HTTP/config/story responses; a real `/ws/session` start/audio/stop/end lifecycle loaded cached Wav2Vec2 and wrote one opt-in local ASR replay chunk. |
| Server wheel/package-data build | `PASS` — the wheel contains all analyzers/converters, current `regular_tutor_v3.json`, historical manifests including v2, and the Phase 1/2/3/4 templates and threshold files. |
| Realtime contract runner | `PASS / CONTRACT_ONLY` — 120 scenarios/arm, 240 planned episodes, 13,200 generated 20 ms frames/arm, manifest SHA-256 `c67e5f38fe2f3b5ecab6ca6c0c99db88211b01c7aebfef638833f1f225d96b7b`. No intelligible speech or external call. |
| Regular tutor contract runner | `PASS / CONTRACT_ONLY` — 240 scenarios, 3 replicates, 3 arms, 2,160 planned observations, current v3.0.0 manifest SHA-256 `3c20e1efb1879da81e44d117b45fb8493511e74f2656845cf80473153e97cbd9`. No external call. |
| Historical Phase 3 Gemini 3.6 preflight | `PASS / NOT CURRENT EVIDENCE` — 8 sanitized scenarios, one replicate, 8/8 provider/schema/semantic/deterministic successes, 21,395 input tokens, 5,427 billable output/thought tokens, $0.072795 measured cost, and 3,886.28 ms mean decision latency against immutable v2.1.0. It is not pooled with Gemini 3.7. |
| Current Gemini 3.7 compatibility smoke | `PASS / INSUFFICIENT SAMPLE` — two explicitly enabled synthetic Interactions requests passed the application schema and semantic validator, including one required forced tool. This establishes compatibility only. |
| Current Gemini 3.7 complete control | `COMPLETE / PROVISIONAL SUCCESS BY OWNER TIMEOUT EXCEPTION` — run `regular-b27fc3900591` contains the exact 720 observations with one frozen provenance. Provider/schema/semantic success was 714/720; all six failures were categorized 15-second timeouts clustered in the first 60 rows, followed by 660/660 successes. The owner accepted the 0.3333 percentage-point raw threshold miss for internal evaluation. Forced-tool adherence was 180/180, invalid argument executions and critical safety failures were zero, measured cost was $2.8067715, and production authorization remains false. |
| Regular external-run durability | `PASS` — each successful observation is appended and fsynced under an exact content-free run contract; resume executes only missing cells, rejects contract/route/row corruption and duplicates, repairs only an unterminated crash tail, preserves successful peer calls after a batch failure, prevents concurrent resumers with a process lock, and atomically hard-links a complete JSONL into the exclusive final output. |
| Phase 3 offline-only report | `PASS / FAIL-CLOSED` — the CLI analyzed the eight-row preflight with no trace export: eight offline observations, incomplete matrix, zero canary decisions, no canary configuration evidence, no Phase 3 completion, and no production authorization. |
| Deterministic manifest regeneration comparison | `PASS` — all four regenerated files byte-match the checked-in manifests; historical Regular v1 and v2 remain immutable. |
| Client install/dependency tree | `PASS WITH WARNING` — `npm install` and `npm ls --depth=0` exit zero. Vitest 4.1.10 reports an optional Vite peer-range warning because the application remains on Vite 5.4.21. |
| Client unit tests | `PASS` — 2 files, 13 tests. |
| Browser Realtime integration | `PASS / NARROW LIVE SMOKE` — 2 explicitly enabled headless-Chromium checks passed against an isolated local backend and the live OpenAI Realtime API. The default no-call command loads the suite and skips both checks unless `VITE_RUN_REALTIME_BROWSER_INTEGRATION=1`; the runner additionally requires `--acknowledge-external-api-cost`. Fake-device results do not close real-device or staging gates. |
| TypeScript no-emit check | `PASS` — `npx tsc --noEmit`. |
| Production client build | `PASS` — 2,093 modules transformed. Vite reports the existing >500 kB chunk-size advisory. |
| Forbidden beta-protocol executable scan | `PASS` — no forbidden beta header, route, event, or bare model marker in `server/app` or `client/src`. |
| `git diff --check` | `PASS`. |
| Dependency security audit | `KNOWN FOLLOW-UP` — `npm audit --omit=optional` reports two development-tool advisories (one moderate, one high) in the Vite 5/esbuild chain. npm offers only a forced Vite 8 major upgrade. No forced or unrelated platform upgrade was applied. |

## Completion judgment

All locally implementable engineering portions of the four-phase plan are represented by code,
tests, frozen artifacts, fail-closed runners, or explicit no-change reports. The project is **not
end-to-end production complete** because its required real-world evidence and approvals are still
open. Until those gates are satisfied:

- Realtime full remains the temporary control.
- Browser WebRTC remains disabled by default.
- Gemini 3.7 remains the Regular tutor control.
- Realtime mini, Luna, and Flash-Lite experiment weights remain zero.
- No analyzer or checked-in report authorizes a model swap.
