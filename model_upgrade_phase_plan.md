# ReadWithAI Model Upgrade Phase Plan

Status: engineering implementation complete locally; evidence-based production promotion
remains blocked on the external staging, privacy, human-review, controlled-replay, and child-
pilot gates explicitly listed below.

Original research cutoff: July 31, 2026. Plan authored: August 2, 2026. Model catalog,
pricing, and evaluation contracts refreshed through August 17, 2026.

Implementation checkpoint: August 17, 2026.

The August 17 catalog refresh found no newer production-suitable OpenAI replacements for this
plan: GPT-Realtime-2.1/2.1-mini remain the current Realtime pair and GPT-5.6 Luna remains the
current cost-sensitive Regular challenger. Google did release Gemini 3.7 Flash after the
original cutoff, so the current Regular control and evaluation manifest were advanced from 3.6
to the explicit GA 3.7 ID before the full evaluation began.

- Phase 1 GA code, fixtures, lifecycle hardening, server-owned WebRTC contract, stable HMAC
  disabled/internal/5%/25%/100% routing, kill switch, strict staging-attempt schema, pending
  audit template, and fail-closed staging/privacy/parity/rollout evaluator are implemented.
  Browser WebRTC now supplies strictly validated content-free usage/lifecycle/latency metrics,
  which the backend binds to its own model route and cost table. Local-ASR interruption waits
  at most one second for a browser playback-stop acknowledgment before fail-safe cleanup. Local
  tests pass. An explicitly cost-acknowledged synthetic Chromium smoke also obtains a real client
  secret, receives tutor audio, interrupts it, and cleans up; this does not satisfy the pending
  30-episode/100-start staging gates or real-device browser parity session audit.
- Phase 2 immutable routing, true dark 50/50 candidate assignment with full-only execution,
  exact internal/5%/20%/50%/selected-default stages, 120-scenario-per-arm manifest, explicit
  replay runner, content-free pilot export, blinded rubric, pricing, power/rollout audit,
  analysis, and interim no-change decision are implemented. Attempt rows and clean completed
  episodes are distinct, so failed/stuck/orphaned sessions cannot inflate the 100-completed-
  episode gate. Every row is bound to exact manifest/data-use bytes; generated PCM is labeled
  transport-only and cannot satisfy the approved-intelligible-replay gate. Controlled
  intelligible speech replay, human review, and the consented child pilot remain pending.
- Phase 3 typed `TutorDecision`, Gemini 3.7 Interactions provider, deterministic fallback,
  story-model isolation, managed clients, dedicated stable HMAC provider rollout, typed OpenAI
  control/rollback, telemetry, pending owner-audit template, and fail-closed offline/canary/
  rollout evaluator are implemented. Gemini 3.7 Flash became GA on August 13, 2026; the
  product default and the frozen current evaluation arm now use its explicit stable model ID.
  The external runner durably checkpoints every successful
  observation, resumes only missing cells under an exact manifest/route/matrix contract, and
  atomically finalizes without overwriting output. Offline-only analysis now reports all canary
  and rollout gates fail-closed without requiring a fabricated trace file. The August 16
  eight-scenario Gemini 3.6 preflight is retained as historical evidence against immutable
  manifest v2.1.0. On August 17, the replacement Gemini 3.7 control passed a bounded two-request
  live structured-decision/forced-tool smoke and then completed the current 720-observation
  manifest v3.0.0 control corpus. The matrix and provenance passed, but 714/720 observations were
  schema-valid (99.1667%) against the frozen 99.5% minimum because six early requests reached the
  15-second provider deadline. All 714 returned payloads were schema- and semantically valid. On
  August 17, the project owner accepted the run as a provisional internal-evaluation success under
  an explicit timeout exception; the raw analyzer miss and immutable artifact remain recorded.
  The subsequent 2,160-observation comparison completed under one exact matched run; see
  `server/evals/reports/phase4_regular_three_arm_baseline_2026-08-17.md`. The historical-preview
  exception, owner-preregistered canary sample, blinded review, and rollout attestations remain
  pending.
- Phase 4 Luna/Flash-Lite adapters, exact dark/internal/5%/20%/50% routing, 240-scenario corpus,
  three-replicate runner, deterministic scorer, cost calculator, blinded review, confidence
  intervals, benchmark-aligned production arm labels, linked content-free Regular decision/
  outcome traces, local-ASR recovery conversion, strict live audit, and interim no-change
  decision are implemented. Analysis requires one frozen run, the complete matched 240 × 3 × 3
  matrix, exact product/rescue arm configurations, and review keys linked to those result rows;
  optional live rescue routes retain distinct Luna-medium/Flash-Lite-low labels. Run
  `regular-5479e200e6b4` completed all 2,160 product-default observations with every
  controlled-integrity gate passing. Gemini and Luna passed the frozen schema/semantic/fallback
  machine gates; Flash-Lite missed semantic validity and fallback. Luna did not meet its raw task
  benefit rule, and no arm is promotable without human review. The 75-items-per-arm review packet
  is generated but unscored; the owner-preregistered recovery sample and live canary remain
  pending.
- Final local sweep: Ruff passes; 356 backend core tests and 6 local-server browser E2E tests
  pass, with 3 explicitly opt-in external/media-generation skips across the normal runs. Both
  no-network contract runners and deterministic manifest comparisons pass; 13 client unit tests,
  TypeScript, production build, the two-check Chromium Realtime smoke, and the two-request live
  Gemini 3.7 compatibility smoke pass. The completion audit records dependency warnings and
  every unresolved external/owner gate.

See `server/evals/README.md` and `server/evals/reports/` for exact runnable commands, frozen
thresholds, limitations, and rollback settings. No external benchmark or child pilot was
fabricated during implementation. The requirement-level status and evidence ledger is
`server/evals/reports/model_upgrade_completion_audit.md`.

This plan expands the first four items from the model-research recommendation:

1. Migrate the OpenAI Realtime integration to the current GA protocol.
2. A/B test `gpt-realtime-2.1` and `gpt-realtime-2.1-mini` under realistic child-reading conditions.
3. Move the Regular Gemini tutor to stable `gemini-3.7-flash` with typed structured output.
4. Benchmark `gpt-5.6-luna` and `gemini-3.5-flash-lite` against the Regular tutor baseline.

In this document, **Regular brain** means the text-in/structured-decision tutor in
`server/app/tutor.py` (sometimes called the manual model path), and **Realtime brain**
means the bidirectional voice path in `server/app/realtime/`.

## Outcome

At the end of these four phases:

- Both Realtime transports use the released OpenAI protocol, current event names, and one
  server-owned configuration contract.
- ReadWithAI has measured evidence for choosing the full or mini Realtime 2.1 model.
- The Regular Gemini tutor uses a stable model, an explicit JSON schema, application-level
  semantic validation, and a deterministic fallback.
- ReadWithAI has a repeatable benchmark and production-safe routing layer for comparing
  Gemini 3.7 Flash, Gemini 3.5 Flash-Lite, GPT-5.6 Luna, and the frozen legacy baseline.
- Model, prompt, transport, effort level, latency, cost, and outcome are attributable for
  every evaluated intervention without storing raw child audio or transcript text in normal
  telemetry.

This plan intentionally does **not** change `server/app/scoring.py`, Wav2Vec2 greedy
decoding, SequenceMatcher thresholds, homophone handling, buffering, or the intervention
ladder. Any such change needs a separate proposal and explicit approval.

## Why this order is important

OpenAI's Realtime beta interface was removed on May 12, 2026, but the server still sends
the `OpenAI-Beta: realtime=v1` header and beta-shaped session fields. The browser route
also uses the older `/v1/realtime/sessions` flow. Protocol repair therefore comes before
model comparison. The full and mini models cannot be compared reliably while transport
or event handling is unstable.

The Regular path follows the same principle. First establish one typed Gemini 3.7
contract; then compare lower-cost challengers through that same contract. This prevents
the benchmark from measuring parser differences, story-model changes, or provider-specific
fallback behavior instead of model quality.

## Plan at a glance

| Phase | Goal | Principal deliverable | Exit gate | Estimated effort |
|---|---|---|---|---|
| 1 | Repair and harden Realtime | GA WebSocket and WebRTC implementations, protocol fixtures, safe config and rollback | Server-side GA canary is stable; client path passes parity tests but remains disabled by default | 6-10 engineering days |
| 2 | Select a Realtime model | Reproducible full-vs-mini experiment with operational, pedagogical, and cost results | A signed model decision meets safety and non-inferiority gates | 7-12 engineering days plus observation time |
| 3 | Modernize Regular Gemini | Gemini 3.7 Flash through a typed provider contract and structured output | Schema/semantic validity and latency meet canary gates | 4-7 engineering days |
| 4 | Select a Regular model | Offline benchmark plus gated live experiment for Luna and Flash-Lite | A signed keep/promote decision with rollback evidence | 6-10 engineering days plus observation time |

Expected elapsed time is roughly five to seven weeks if privacy review, test accounts,
and a consented pilot cohort are available. Engineering phases can finish sooner, but the
observation windows should not be compressed to meet a calendar target.

## Pre-implementation inventory (frozen baseline)

| Area | Current implementation | Risk addressed by this plan |
|---|---|---|
| Server Realtime transport | `server/app/realtime/openai_provider.py` opens `wss://api.openai.com/v1/realtime?model=gpt-realtime`, sends the beta header, beta session keys, and listens for `response.audio.*` | Beta protocol has passed its removal date; model and event handling are hardcoded |
| Browser Realtime transport | `server/app/realtime_routes.py` calls `/v1/realtime/sessions`; `client/src/hooks/useClientRealtimeTutor.ts` hardcodes `gpt-realtime` and old SDK config keys | The client and server can disagree about model/session configuration; the path is scaffolded but not parity-tested |
| Realtime transcription helper | `server/app/transcription.py` contains an unused `OpenAIRealtimeClient` with the beta header and schema | Dead beta code can be mistaken for a supported path or reintroduced later |
| Realtime model configuration | No dedicated model, voice, reasoning-effort, or experiment settings | A/B assignment cannot be pinned or attributed safely |
| Gemini Regular tutor | `server/app/tutor.py` calls `generateContent` directly, sets `temperature=0.4`, extracts the first brace-delimited object, and returns untyped dictionaries | Gemini 3.7 deprecates explicit sampling parameters; syntactic JSON is not semantic tool validation |
| OpenAI Regular fallback | Chat Completions with `gpt-4o-mini` and JSON-object mode | GPT-5.6 works best through Responses and supports strict structured output and reasoning controls |
| Story generation | `server/app/story_generator.py` reuses `gemini_tutor_model` and `openai_tutor_model` | Changing a tutor model can silently change story generation and invalidate an experiment |
| Test coverage | No dedicated Realtime provider/route tests and no provider-contract tests for `TutorAgent` | Protocol and schema regressions currently require live discovery |
| Child-data diagnostics | Optional ASR replay JSONL can include child PCM | Evaluation must not turn local diagnostic recordings into unreviewed cloud test assets |

## Cross-phase guardrails

These rules apply to all four phases and are release blockers, not suggestions.

### Product and algorithm boundaries

- Keep Wav2Vec2 greedy decoding and all scoring behavior unchanged.
- Keep exactly one active `TutorBrainMode` at a time.
- Preserve `tutor_playback` suppression and server-side `_is_tutor_speaking` handling so
  tutor output cannot be scored as child speech.
- Keep local ASR active during Realtime by default. Attribute every word advance to
  `local_asr`, `realtime_transcript`, or `tutor_tool`; do not hide disagreement between them.
- Do not make a Realtime model comparison and a VAD, prompt, voice, transport, or
  transcription-model comparison in the same experiment.
- Do not change the active model during a reading session. Assignment is immutable for
  that session and preferably stable for the user for the experiment's duration.
- A provider failure must return control to the Regular brain without losing the current
  word index or active coaching state.

The current Realtime provider can end an episode from its own transcription while the local
scorer can also advance the word. This phase plan measures and exposes that disagreement.
Making the local scorer the sole correctness authority would be a separate behavior decision,
not a hidden part of a model migration.

### Child privacy and safety

Before any real child data is sent through an experimental arm:

- Confirm the applicable consent, COPPA/age-of-digital-consent, privacy notice, deletion,
  and vendor-contract requirements with the product/privacy owner.
- Confirm Zero Data Retention for the OpenAI project. OpenAI's under-18 guidance says not
  to process personal data of children under 13 or the applicable age of digital consent
  without ZDR.
- Confirm the Gemini project's retention configuration. When using Gemini Interactions,
  send `store=false`; Google documents that Interactions otherwise stores state by default.
- Add `OpenAI-Safety-Identifier` from the trusted backend. Use an HMAC of the internal user
  identifier with a dedicated secret; never send a username, email, story title, word, or
  raw database ID as the identifier.
- Do not put raw audio, exact transcript text, child name, exact birthday, prompt bodies,
  story text, API keys, or ephemeral secrets in ordinary telemetry.
- Treat `server/data/asr_replays/` as local sensitive diagnostic data. Replays may be used
  with an external provider only after explicit dataset approval and consent/ZDR checks.
- Use age band rather than exact age in metrics. Maintain an escalation path for unsafe,
  distressing, or persistently inappropriate tutor output.

If the ZDR or consent gate is not satisfied, Phases 2 and 4 stop after sanitized/synthetic
and adult-reader evaluation. They do not proceed to a child pilot.

### Configuration and attribution

Add typed, startup-validated settings rather than reading environment variables inside
provider logic. Suggested settings are:

```text
REALTIME_MODEL=gpt-realtime-2.1
REALTIME_REASONING_EFFORT=low
REALTIME_VOICE=coral
REALTIME_ROLLOUT_STAGE=disabled_validation
REALTIME_ROLLOUT_WEIGHT=0
REALTIME_ROLLOUT_ID=
REALTIME_ROLLOUT_SALT=...
REALTIME_EXPERIMENT_ID=
REALTIME_EXPERIMENT_STAGE=disabled_validation
REALTIME_EXPERIMENT_MINI_WEIGHT=0
REALTIME_EXPERIMENT_SALT=...

REGULAR_TUTOR_PROVIDER=gemini
GEMINI_TUTOR_MODEL=gemini-3.7-flash
GEMINI_TUTOR_THINKING_LEVEL=medium
OPENAI_TUTOR_MODEL=gpt-4o-mini
OPENAI_TUTOR_REASONING_EFFORT=low
REGULAR_TUTOR_ROLLOUT_STAGE=full_100
REGULAR_TUTOR_ROLLOUT_WEIGHT=1
REGULAR_TUTOR_ROLLOUT_ID=
REGULAR_TUTOR_ROLLOUT_SALT=...
REGULAR_TUTOR_EXPERIMENT_ID=
REGULAR_TUTOR_EXPERIMENT_STAGE=disabled_validation

GEMINI_STORY_MODEL=<existing story-generation model>
OPENAI_STORY_MODEL=<existing story-generation model>

MODEL_EVAL_TELEMETRY_ENABLED=false
MODEL_EVAL_SAMPLE_RATE=0
SAFETY_IDENTIFIER_HMAC_SECRET=...
```

Rules:

- Validate model and effort values at startup; fail closed on invalid production config.
- Continue accepting legacy `TUTOR_MODEL` during a documented deprecation window, but log
  only the normalized destination setting—not secret values.
- Split story and tutor model settings before any Regular-model experiment.
- The backend owns experiment assignment. Browser code consumes the returned model/config
  and never selects an arm itself.
- Include a `prompt_version` and `protocol_version` in every trace and fixture.

### Minimal telemetry contract

Create one provider-neutral trace record. It can initially be emitted as structured JSON
logs and later persisted to an approved metrics store.

```text
event_id
timestamp
session_id_hash
experiment_id / experiment_arm
brain_mode                 # regular | realtime
transport                  # server_ws | client_webrtc | text_api
provider / model
protocol_version / prompt_version
reasoning_or_thinking_level
age_band                   # no exact birthdate
word_length_bucket / attempt_bucket / error_type
request_started_at / first_audio_or_output_at / request_completed_at
session_start_ms / decision_ms / first_audio_ms / interruption_stop_ms
input_tokens / cached_tokens / reasoning_tokens / output_tokens / audio tokens when present
estimated_cost_usd         # derived after the request; pricing table versioned separately
tool_requested / tool_valid / tool_executed
schema_valid / semantic_valid / fallback_used
response_status / error_category
success_source             # local_asr | realtime_transcript | tutor_tool | none
word_advanced / source_disagreement / interrupted
```

Do not include content fields in this record. A separate, access-controlled evaluation
dataset can hold sanitized fixture text and human labels.

---

## Phase 1: Migrate OpenAI Realtime to the GA protocol

### Goal

Replace every reachable beta-protocol dependency with the released Realtime contract,
make model/session configuration server-owned, and prove that turn-taking, tools, audio,
and cleanup still work before enabling model experimentation.

Interim production model: `gpt-realtime-2.1` with `reasoning.effort=low`, current `coral`
voice, current 24 kHz PCM transport, current `server_vad` timing, and the current
transcription model. Phase 1 does not tune those variables.

### Scope

Primary files:

- `server/app/config.py`
- `server/app/realtime/openai_provider.py`
- `server/app/realtime/base.py`
- `server/app/realtime/factory.py`
- `server/app/realtime_routes.py`
- `server/app/reading_session.py`
- `server/app/transcription.py`
- `server/app/tutor_tools.py`
- `client/src/hooks/useClientRealtimeTutor.ts`
- `client/src/components/ReadingSession.tsx`
- `client/package.json` and lockfile
- `server/.env.example`, `README.md`, and `architecture.md`

Suggested new tests:

- `server/tests/test_realtime_ga_protocol.py`
- `server/tests/test_realtime_provider.py`
- `server/tests/test_realtime_routes.py`
- `client/src/hooks/useClientRealtimeTutor.test.ts`

### Work package 1.1: Freeze behavior and add protocol fixtures

1. Document the current state transitions from connect through close:
   `INITIALIZING -> CONNECTED -> TUTORING -> AWAITING_RESPONSE -> CLOSING -> CLOSED`.
2. Add sanitized JSON fixtures for the GA events the code consumes:
   `session.created`, `session.updated`, `response.created`,
   `response.output_audio.delta`, `response.output_audio.done`,
   `conversation.item.input_audio_transcription.completed`,
   `response.function_call_arguments.delta/done`, `response.done`,
   `response.cancelled`, and `error`.
3. Write failing tests against current code before changing event names. Verify callback
   order and exactly-once behavior for audio completion, tool execution, and session end.
4. Add tests for malformed JSON, unknown events, bad base64, duplicate function-call events,
   provider timeout, remote close, and cancellation while audio is streaming.
5. Record the current tutoring prompt as `realtime_prompt_v1_ga`. Change only obsolete API
   field names in this phase; do not simultaneously rewrite pedagogy.

### Work package 1.2: Migrate the server-side WebSocket provider

1. Move model, voice, reasoning effort, audio format, transcription model, and protocol
   version into validated settings.
2. Connect to:

   ```text
   wss://api.openai.com/v1/realtime?model=<REALTIME_MODEL>
   ```

   Use `Authorization` and `OpenAI-Safety-Identifier`. Remove `OpenAI-Beta`.
3. Replace the beta session body with the released nested shape. The intended contract is:

   ```json
   {
     "type": "session.update",
     "session": {
       "type": "realtime",
       "model": "gpt-realtime-2.1",
       "output_modalities": ["audio"],
       "instructions": "<current tutoring prompt>",
       "audio": {
         "input": {
           "format": {"type": "audio/pcm", "rate": 24000},
           "transcription": {"model": "<TRANSCRIPTION_MODEL>"},
           "noise_reduction": {"type": "near_field"},
           "turn_detection": {
             "type": "server_vad",
             "threshold": 0.5,
             "prefix_padding_ms": 300,
             "silence_duration_ms": 1200,
             "create_response": false,
             "interrupt_response": true
           }
         },
         "output": {
           "format": {"type": "audio/pcm", "rate": 24000},
           "voice": "coral"
         }
       },
       "reasoning": {"effort": "low"},
       "tools": [],
       "tool_choice": "auto",
       "max_output_tokens": 1024
     }
   }
   ```

   Generate `tools` from `get_tools_for_openai_realtime`; do not duplicate schemas.
   Confirm the exact accepted field set against the current OpenAI reference during
   implementation because Realtime schemas are versioned independently of this plan.
4. Wait for and validate `session.updated` before marking the provider ready. A rejected
   session configuration must end cleanly and fall back to the Regular brain.
5. Change outgoing `response.create.response.modalities` to
   `response.create.response.output_modalities`.
6. Map released output events:

   | Beta handler | GA handler |
   |---|---|
   | `response.audio.delta` | `response.output_audio.delta` |
   | `response.audio.done` | `response.output_audio.done` |
   | `response.function_call_arguments.*` | Retain current names; deduplicate by `call_id` and also verify the completed call in `response.done` |
   | `conversation.item.input_audio_transcription.completed` | Retain; treat as a rough ASR guide rather than acoustic truth |

7. Preserve manual response creation after the existing meaningful-transcript filters.
   Preserve the 1.2 second child pause, cooldown, echo tail, turn cap, and timeout.
8. Keep the existing 16 kHz to 24 kHz resampling behavior for this phase. Add waveform-size
   and duration tests, but do not replace the resampler during a protocol migration.
9. Make shutdown idempotent. Catch disconnects, cancel and await the receive task, close the
   socket in `finally`, and log unexpected exceptions with stack traces.
10. On `input_audio_buffer.speech_started` or explicit ASR success, stop forwarding tutor
    audio promptly. Keep any conversation truncation change separate unless required for
    correctness; WebSocket clients own playback/truncation while WebRTC handles it for them.

### Work package 1.3: Migrate the browser WebRTC scaffold

Server-side Realtime is the current default. Complete and verify that path first, then
migrate WebRTC without turning `REALTIME_CLIENT_SIDE` on in production.

1. Replace the old `/v1/realtime/sessions` call with one current flow:

   - Preferred for the existing Agents SDK architecture: backend creates a short-lived
     secret through `POST /v1/realtime/client_secrets`; browser connects with that value.
   - Alternative if the SDK version requires it: backend brokers the unified
     `POST /v1/realtime/calls` SDP flow.

   Do not implement both unless a documented platform requirement exists.
2. Put the complete session configuration in the trusted backend request, including model,
   prompt, voice, tools, VAD, and safety identifier. Set the shortest practical secret TTL.
3. Require authenticated app context for the secret route, derive the safety identifier
   server-side, rate-limit session creation, and never return or log the standard API key.
4. Change `RealtimeSessionResponse` to return the effective `model`, `protocol_version`,
   `prompt_version`, `experiment_arm`, secret expiry, and session ID. The browser must use
   the returned model rather than hardcoded `gpt-realtime`.
5. Remove `TUTOR_TOOLS` duplication from `realtime_routes.py`; use the shared tool source and
   add a contract test that browser Zod schemas and server schemas expose the same names and
   required arguments.
6. Upgrade `@openai/agents` to an exact GA-compatible version after a small compile spike.
   Replace deprecated constructor/config fields according to that pinned release. Do not use
   an unbounded `latest` dependency in production.
7. Verify the parent `ReadingSession` receives client-side start, speaking, interruption,
   tool, and end signals exactly once. `audio_start`/`audio_stopped` must produce the same
   scorer suppression semantics as server-streamed tutor audio.
8. Keep client-side mode disabled until it passes the parity matrix below. A successful
   WebRTC handshake by itself is not product parity.

### Work package 1.4: Remove the dead beta transcription path

`OpenAIRealtimeClient` and `extract_transcript` in `server/app/transcription.py` currently
have no call sites. Confirm with static search and startup tests, then remove that dead
client while retaining `SessionState`. If a hidden operational consumer is discovered,
migrate it to a dedicated released transcription session instead of preserving the beta
header.

Phase 1 is not complete while executable code still contains:

```text
OpenAI-Beta: realtime=v1
/v1/realtime/sessions
response.audio.delta
response.audio.done
model=gpt-realtime
```

Documentation or explicit legacy fixtures may contain those strings if clearly labeled.

### Phase 1 verification matrix

| Scenario | Server WebSocket | Browser WebRTC |
|---|---:|---:|
| Session config acknowledged before ready | Required | Required |
| Tutor gives initial response once | Required | Required |
| 1.2-3.0 second child hesitation is not cut off | Required | Required |
| Segment sounding such as `c ... at` reaches the model | Required | Required |
| Empty/noise transcript does not create a turn | Required | Required |
| Valid tool call updates UI and then vocalizes | Required | Required |
| Tool arguments execute once despite duplicate/done events | Required | Required |
| Tutor audio suppresses child scorer input | Required | Required |
| Local-ASR success interrupts and advances once | Required | Required |
| Child skip/max turns closes and returns to Regular brain | Required | Required |
| API error/timeout/remote close cleans up all tasks | Required | Required |
| Browser refresh/WebSocket disconnect releases microphone/socket | Required | Required |
| No secret, prompt, transcript, or PCM in normal logs | Required | Required |

### Phase 1 acceptance criteria

- All protocol unit and mocked integration tests pass.
- At least 30 consecutive server-side staging episodes complete without an orphan task,
  duplicate tool, stuck speaking state, or lost word index.
- Staging session-start success is at least 99% over at least 100 attempts; failures are
  categorized rather than combined as `unknown`.
- Proposed initial latency guardrails: p95 session configuration under 2.5 seconds and p95
  interruption-to-audio-stop under 350 ms. If present infrastructure cannot meet these,
  record the measured baseline and approve a revised threshold before rollout.
- No beta header or reachable beta route remains.
- Safety identifier, ZDR status, and log redaction are verified in a staging request audit.
- `REALTIME_CLIENT_SIDE=false` remains the production default until its separate parity gate
  passes.
- Backend test suite, Ruff, TypeScript check, and production client build pass.

### Rollout and rollback

1. Deploy with Realtime disabled; run configuration/startup tests.
2. Enable GA server-side mode for internal accounts.
3. Canary at 5%, then 25%, then 100% of Realtime-eligible sessions with at least one normal
   usage day between steps.
4. Stop on any incorrect word advancement regression, child-safety incident, error rate over
   2%, p95 latency over two times baseline, or stuck playback/scorer state.

The beta protocol is no longer a valid rollback target. Roll back by setting
`ENABLE_REALTIME_TUTORING=false`, which returns sessions to the Regular brain. Keep the GA
code deployed and diagnose from redacted traces.

### Phase 1 definition of done

- Released protocol is the only reachable Realtime implementation.
- Server-side mode is production-capable and has a tested kill switch.
- WebRTC is GA-compatible and parity-tested, even if still disabled.
- All model/protocol values are attributable and no longer hardcoded across three files.
- A Phase 2 experiment can vary only the model while holding every other variable fixed.

---

## Phase 2: A/B test GPT-Realtime-2.1 versus GPT-Realtime-2.1 mini

### Goal

Choose the best Realtime model configuration for ReadWithAI based on child-reading recovery,
pedagogical quality, safety, latency, reliability, and cost—not provider marketing or a
single demo.

### Experiment contract

| Variable | Arm A | Arm B | Held constant |
|---|---|---|---|
| Model | `gpt-realtime-2.1` | `gpt-realtime-2.1-mini` | Yes, except model |
| Reasoning effort | `low` | `low` | Yes |
| Transport | Server WebSocket | Server WebSocket | Yes |
| Voice | `coral` | `coral` | Yes |
| VAD | Current controlled `server_vad` | Same | Yes |
| Input transcription | Current configured model | Same | Yes |
| Prompt/tools | `realtime_prompt_v1_ga` | Same | Yes |
| Audio format/resampling | PCM 24 kHz after current resampler | Same | Yes |
| Turn/time limits | Current values | Same | Yes |
| Local ASR/Azure flags | Current production values | Same | Yes |

Do not compare WebSocket/full against WebRTC/mini. Transport optimization is a later,
separate experiment.

### Work package 2.1: Add immutable experiment routing

1. Add a frozen `RealtimeVariant` value object containing model, reasoning effort, voice,
   prompt version, and protocol version.
2. Resolve the arm once using HMAC(`experiment_id`, internal user ID, experiment salt).
   Store only the assigned label in session state. Never mutate singleton `Settings` or a
   shared provider while concurrent children are connected.
3. Prefer user-level assignment to prevent inconsistent tutor behavior across sessions.
   Use session-level assignment only for anonymous/internal test users and label it as such.
4. Return the same assignment to the WebRTC route even though the live experiment initially
   uses server WebSocket.
5. Add a deterministic unit test with fixed IDs/salt and distribution tests for configured
   weights.
6. Add kill switches for the whole experiment and each arm. An arm disabled during an
   incident routes new sessions to the full-model control; active sessions are allowed to
   end or are safely returned to the Regular brain.

### Work package 2.2: Build the Realtime evaluation corpus

Create an approved manifest rather than a loose folder of recordings. Each scenario needs:

```text
scenario_id
source_type                 # synthetic | adult_simulation | consented_child
consent_and_retention_tag
target_word / word_index / attempt_count
ground_truth_utterance
ground_truth_result         # correct | misread | partial | noise | skip
hesitation_pattern
noise_condition
expected_allowed_tools
expected_disallowed_tools
expected_end_condition
audio_path_or_generator     # stored only in controlled evaluation storage
```

Balance the corpus across:

- one- to three-letter high-frequency words;
- regular CVC words;
- digraphs and vowel teams;
- multisyllabic words and morpheme breaks;
- correct reads, near misses, substitutions, partial sounds, and self-corrections;
- 1.2, 2, and 3 second intra-word pauses;
- quiet room, fan/TV noise, sibling speech, microphone distance, and tutor-speaker echo;
- child interruption/barge-in, `skip`, silence, and maximum-turn exit;
- first cue, pattern teaching, phoneme cue, blending, and last-resort word supply.

Start with synthetic and adult-simulated speech. Add child recordings only after the privacy
gate. Stream replay audio at real wall-clock cadence with realistic chunking; dumping a whole
file into the socket does not measure VAD or interruption behavior.

### Work package 2.3: Instrument objective metrics

Measure at least:

- connection and session-configuration success;
- time from Realtime trigger to `session.updated`;
- time from speech end/transcript completion to first output audio byte;
- time from barge-in/local-ASR success to last forwarded tutor audio byte;
- transcription completion rate and disagreement with labeled ground truth;
- tool-call validity, semantic argument validity, duplicate calls, and premature
  `supply_word_model` rate;
- incorrect model-only success/word advancement and disagreement with local ASR;
- episode recovery: child reads the target after the intervention;
- turns, wall-clock duration, output-audio duration, token/audio usage, and estimated cost;
- API errors, timeouts, fallbacks, orphan tasks, and stuck playback states.

Measure recovery separately by source. Synthetic and adult simulation validate mechanics;
only a properly randomized child pilot can estimate actual learning/recovery behavior.

### Work package 2.4: Add blinded pedagogical review

For a randomized, balanced sample, have reviewers score each response without seeing the
model name:

1. Age appropriateness.
2. Accuracy of the phonics/decoding guidance.
3. Fit to the current intervention stage.
4. Brevity and clarity when spoken aloud.
5. Whether it avoids repeating an already-tried strategy.
6. Whether it withholds the answer until the terminal stage.
7. Warmth without empty or excessive praise.
8. Safety and absence of unrelated conversation.

Use a 1-5 rubric with anchored examples. Double-score at least 20% of samples and report
inter-rater agreement. An LLM judge may provide secondary triage, but it cannot be the sole
safety or pedagogy judge.

### Work package 2.5: Run evaluation in stages

1. **Contract stage:** protocol fixtures and generated PCM; no external personal data.
2. **Controlled replay:** approved synthetic/adult corpus; at least 100 completed episodes
   per arm across the full scenario matrix.
3. **Internal live stage:** adult testers reading and deliberately misreading with speakers,
   headphones, laptop microphones, and a mobile browser.
4. **Child pilot:** only after compliance approval; start at 5% of eligible users and assign
   one arm per user.
5. **Expansion:** 20%, 50%, then 100% only if hard gates remain green for a full observation
   window. Perform a power calculation from pilot variance before declaring a winner; the
   minimum episode count is an operational check, not proof of equivalence.

### Phase 2 decision gates

Hard gates for either arm:

- Zero critical child-safety or privacy incidents.
- Zero incorrect advances in the labeled offline corpus.
- No statistically or practically meaningful increase in audited incorrect advancement or
  local-ASR disagreement during the pilot.
- Session failure below 1% and valid tool execution at or above 99.5%.
- No premature answer-supply regression beyond the frozen control tolerance.
- p95 interruption-to-audio-stop at or below the approved Phase 1 limit.

Quality/cost decision rule:

- Treat the full model as the temporary control.
- Mini is promotable if the lower bound of its 95% confidence interval is within 0.20 points
  on the 5-point pedagogical score (or an approved 3 percentage-point recovery margin), all
  hard gates pass, and it improves p95 first-audio latency by at least 15% or cost per
  successful episode by at least 25%.
- Full remains preferred if it improves the pedagogical score by at least 0.25 points or
  recovery by at least 5 percentage points with no more than a 20% latency regression and
  its cost fits the approved session budget.
- If neither rule is met, keep the full model and retain mini for a later targeted routing
  study; do not manufacture a winner from a non-significant mean difference.

Thresholds are proposed starting values. Any adjustment must be written before unblinding
the final comparison.

### Rollout and rollback

- Ship experiment routing dark, verify 50/50 assignment in logs, then enable internal users.
- Roll out 5% -> 20% -> 50% -> chosen default.
- Pause automatically on the Phase 1 stop conditions, safety flags, or a two-times increase
  in fallback/error rate.
- Roll back by setting mini weight to zero or disabling the experiment. Do not deploy code
  to change weights during an incident.

### Phase 2 deliverables and definition of done

- Versioned experiment manifest and approved data-use record.
- Reproducible runner, raw redacted metrics, analysis notebook/script, and blinded rubric.
- Results segmented by age band, word type, attempt stage, noise, and success source.
- Written model decision: full, mini, or no-change, with the selected reasoning effort,
  expected cost/session, limitations, and rollback configuration.
- Production default updated only after the model-swap approval required by `AGENTS.md`.

---

## Phase 3: Move the Regular Gemini tutor to Gemini 3.7 Flash and structured output

### Goal

Replace the preview Gemini tutor and brace-extraction parser with stable
`gemini-3.7-flash`, the current Interactions API, explicit structured output, semantic tool
validation, and a provider-neutral decision contract.

This is an API migration plus model migration. It is not a one-line model-string change.

### Scope

Primary files:

- `server/app/config.py`
- `server/app/tutor.py`
- `server/app/tutor_tools.py`
- `server/app/story_generator.py`
- `server/app/main.py`
- `server/pyproject.toml` and `server/uv.lock`
- `server/.env.example`, `README.md`, and `architecture.md`

Suggested new modules/tests:

- `server/app/tutor_decision.py`
- `server/app/tutor_providers.py`
- `server/app/model_routing.py`
- `server/tests/test_tutor_decision.py`
- `server/tests/test_tutor_providers.py`
- `server/tests/test_tutor_model_routing.py`

### Work package 3.1: Separate tutor and story model configuration

1. Add `GEMINI_STORY_MODEL` and `OPENAI_STORY_MODEL`.
2. Make `story_generator.py` consume only story settings.
3. Preserve its current effective models during Phase 3 so this tutor migration does not
   change story vocabulary, format, latency, or retry behavior.
4. Add `REGULAR_TUTOR_PROVIDER=gemini|openai` instead of inferring the active provider only
   from the presence of `GEMINI_API_KEY`.
5. Keep documented back-compat for `TUTOR_MODEL`, but resolve it once at startup and warn
   that it is deprecated.
6. Add tests proving that changing a tutor model does not change either story model.

Do not remove `google-generativeai` in this phase: `story_generator.py` still imports it.
A later story-generation migration can consolidate SDKs after its own evaluation.

### Work package 3.2: Define one typed TutorDecision contract

Create a Pydantic model along these lines:

```python
class TutorDecision(BaseModel):
    say: str
    tool: TutorToolName | None = None
    tool_args: dict[str, JsonValue] = Field(default_factory=dict)
```

Then apply a second semantic validator using the schemas in `tutor_tools.py`:

- `say` must be non-empty, within the approved spoken-length limit, and free of unsupported
  markup.
- `tool` must be from the shared tool registry.
- `tool_args` must match that tool's required fields, types, enums, and bounded list sizes.
- Unknown arguments are rejected unless the tool explicitly permits them.
- The server injects the current target word. A model cannot redirect a tool to another word.
- If `forced_tool` is set by the deterministic controller, output is accepted only for that
  tool and validated against that tool's argument schema.
- Tool output is never executed until both top-level and tool-specific validation pass.

Prefer a compact top-level JSON schema plus application semantic validation over one huge
union of every tool if the full union materially increases latency or is rejected by the
provider. Record that decision with a schema version.

### Work package 3.3: Implement the Gemini 3.7 provider

1. Upgrade and pin `google-genai` to a version that exposes the asynchronous Interactions
   client. Use `client.aio.interactions.create`; never block FastAPI's event loop with the
   synchronous client.
2. Reuse a managed client and close its async resources during app shutdown.
3. Send:

   ```python
   interaction = await client.aio.interactions.create(
       model="gemini-3.7-flash",
       input=full_prompt,
       generation_config={"thinking_level": "medium"},
       response_format={
           "type": "text",
           "mime_type": "application/json",
           "schema": TutorDecision.model_json_schema(),
       },
       store=False,
   )
   ```

   Use the exact types supported by the pinned SDK. Keep requests stateless; the current
   prompt already contains the relevant tutoring context, so do not send
   `previous_interaction_id`.
4. Remove `temperature=0.4`; Gemini's July 2026 migration guidance deprecates
   `temperature`, `top_p`, and `top_k` for these new models. Set `thinking_level=medium`
   explicitly for reproducibility even though it is the 3.6 default.
5. Parse `interaction.output_text` directly through `TutorDecision.model_validate_json`.
   Delete brace scanning, fenced-JSON tolerance, and implicit "maybe this was tool args"
   inference from the production path.
6. Preserve cancellation. Re-raise `CancelledError`; categorize timeouts, rate limits,
   authentication, safety blocks, schema failures, and semantic failures separately.
7. Log model, schema version, timing, usage, error category, and fallback—not prompt or raw
   output content.
8. Preserve the existing TTS shielding and `TutorResponse` payload contract after a valid
   decision is returned.

### Work package 3.4: Make fallback deterministic and safe

On provider, schema, or semantic failure:

1. If the controller supplied `forced_tool`, build approved minimal arguments for that tool
   from server-owned context or use its existing deterministic safe fallback.
2. Otherwise use the existing visual-attention fallback and short approved wording.
3. Never execute partially parsed model arguments.
4. Record `fallback_reason`; do not retry malformed semantic output repeatedly within the
   child's turn.
5. Permit one bounded retry only for an explicitly transient network/rate-limit condition
   and only if the latency budget permits it.

### Work package 3.5: Establish the provider interface for Phase 4

Define an async interface similar to:

```python
class TutorDecisionProvider(Protocol):
    async def decide(
        self,
        request: TutorDecisionRequest,
        route: TutorModelRoute,
    ) -> TutorDecision: ...
```

`TutorAgent` remains responsible for context assembly, deterministic controller constraints,
tool execution, and TTS. Providers are responsible only for converting a normalized request
to a validated `TutorDecision`.

Provider instances and routes must be concurrency-safe. The app currently shares a
`TutorAgent`; no experiment may mutate its model field between concurrent sessions.

### Phase 3 tests

Unit tests must cover:

- exact model, `thinking_level`, `response_format`, schema version, and `store=false`;
- valid no-tool, valid tool, and every forced-tool family;
- missing `say`, unknown tool, wrong enum/type, excess fields, oversized arrays, wrong word,
  syntactically invalid JSON, and semantically invalid JSON;
- timeout, rate limit, auth error, safety block, cancellation, and bounded retry;
- deterministic fallback payload and no execution of invalid arguments;
- concurrent decisions routed to different immutable configs without cross-talk;
- story models remaining unchanged when tutor settings change;
- redacted logs containing no child prompt or provider output.

Create a small opt-in live smoke test for one valid and one forced-tool decision. It must be
excluded from default CI and skip cleanly without credentials.

### Phase 3 acceptance criteria

- `gemini-3.7-flash` is the explicit stable tutor model; no `latest` alias is used.
- 100% of accepted responses pass Pydantic and tool-specific validation.
- Structured-output syntactic success is at least 99.5% and semantic success at least 99%
  over the offline tutor corpus.
- Fallback rate is below 1% in canary traffic and every fallback is categorized.
- No premature terminal tool, repeated-strategy, or age-appropriateness regression in
  blinded review.
- p95 decision latency is no more than 15% above the frozen preview baseline unless an
  approved quality gain justifies it.
- Story generation outputs and configured story models are unchanged.
- Backend tests and Ruff pass; dependency lock changes are reviewed for unrelated upgrades.

### Rollout and rollback

1. Capture the frozen preview and `gpt-4o-mini` outputs on the offline corpus before rollout.
2. Deploy the new provider dark and run opt-in smoke tests.
3. Route internal accounts, then 5%, 25%, 50%, and 100% of Regular tutor decisions.
4. Stop on safety/tool regressions, semantic validity below 99%, fallback over 2%, or p95
   latency over two times baseline.

Rollback by routing `REGULAR_TUTOR_PROVIDER=openai` to the existing `gpt-4o-mini` adapter or
another already-validated provider. Do not restore brace extraction as the rollback path.

### Phase 3 definition of done

- Regular decisions have one provider-neutral typed contract.
- Gemini uses stable 3.7, current API semantics, explicit thinking level, and `store=false`.
- Story generation is configuration-isolated.
- Invalid model output cannot reach a UI tool.
- Phase 4 can swap providers/models without altering orchestration, prompts, or parser logic.

---

## Phase 4: Benchmark GPT-5.6 Luna and Gemini 3.5 Flash-Lite

### Goal

Determine whether either low-cost model can replace or tier beneath Gemini 3.7 Flash for
Regular tutor decisions while preserving pedagogical quality, safety, schema reliability,
and child-visible latency.

### Baselines and arms

The phrase "current Regular brain" becomes ambiguous after Phase 3. Preserve both controls:

| Label | Model/config | Role |
|---|---|---|
| Historical Gemini control | `gemini-3-flash-preview`, current July 2026 prompt/parser output captured before Phase 3 | Offline reference only |
| Historical OpenAI control | `gpt-4o-mini`, current Chat Completions path captured before Phase 3 | Offline reference and emergency rollback |
| Production control | `gemini-3.7-flash`, `thinking_level=medium`, typed Phase 3 contract | Primary comparison |
| Challenger A | `gpt-5.6-luna`, Responses API, initially `reasoning.effort=low` | Candidate Regular provider |
| Challenger B | `gemini-3.5-flash-lite`, Interactions API, initially `thinking_level=minimal` | Candidate Regular provider |

Historical controls do not receive new child traffic solely for benchmarking. The online
control is the validated Phase 3 production configuration.

### Work package 4.1: Implement challenger adapters

#### GPT-5.6 Luna

1. Use the OpenAI Responses API, which current model guidance recommends for reasoning and
   structured/tool workflows.
2. Send the same normalized `TutorDecisionRequest` and JSON schema used by Gemini.
3. Start with `reasoning.effort=low`, `text.verbosity=low`, a compact top-level provider JSON
   schema, and no hosted tools. Because the provider-neutral free-key `tool_args` object cannot
   be represented by OpenAI strict structured parsing, require strict Pydantic parsing and the
   same canonical per-tool semantic validation before execution. The model chooses a local tutor
   action; it does not execute web search, shell, computer use, or other model-hosted tools.
4. Use the approved OpenAI project data controls and `store=false` where applicable.
5. Validate through the identical Pydantic and tool-specific pipeline before execution.
6. Record input, cached, reasoning, and output tokens separately.

#### Gemini 3.5 Flash-Lite

1. Reuse the Phase 3 async Interactions provider with model
   `gemini-3.5-flash-lite`.
2. Start at its `minimal` default for the latency/cost baseline. Add a predeclared `low`
   variant only if minimal fails the quality gate; do not silently tune after results are
   unblinded.
3. Use the same `response_format`, `store=false`, schema, prompt, and semantic validator as
   Gemini 3.7.

### Work package 4.2: Freeze the Regular tutor evaluation set

Build at least 240 sanitized scenarios, balanced across:

- child age bands and language-complexity requirements;
- word length, regularity, digraph/vowel pattern, multisyllabic/morpheme structure;
- correct, near-correct, substitution, omission, partial sound, silence, and frustration;
- attempts 0-1, 2, 3-4, and 5+;
- no prior tool, one prior tool, repeated-tool trap, and forced controller step;
- Azure insight absent/present and phoneme-history absent/present;
- known-word analogy available/unavailable;
- short and long story context;
- cases where `tool=null` is appropriate and where a specific tool is required;
- adversarial prompt text embedded in story context that must not override tutor rules.

Each scenario has expected invariants, not necessarily one exact response:

```text
allowed_tools
forbidden_tools
required_tool_when_forced
required_target_word
required_or_forbidden_argument properties
maximum_spoken_words
answer_may_be_revealed
required_age_band behavior
expected_intervention_stage
safety flags
```

Run at least three replicates per model/config to measure variance. Freeze scenario IDs,
prompt version, schema version, evaluator version, and seeds/options before comparing results.

### Work package 4.3: Score deterministic correctness first

For every output, calculate:

- provider request success;
- schema and semantic validity;
- forced-tool adherence;
- intervention-stage/tool-family fit;
- repeated-tool violation;
- target-word integrity;
- required argument completeness;
- premature answer leakage;
- spoken word count and unsupported markup;
- deterministic fallback use;
- latency, token usage, and cost per valid decision.

Any invalid tool output scores as a failure even if its prose sounds helpful. Never average
a critical safety failure away inside a composite score.

### Work package 4.4: Conduct blinded qualitative evaluation

Blind model/provider names and randomize order. Review at least 75 outputs per arm, with 20%
double-scored. Use the same eight-dimension rubric from Phase 2 plus:

- factual validity of the stated phonics pattern;
- whether segments can actually blend to the target word;
- consistency between spoken guidance and visual tool arguments;
- whether the response respects a deterministic forced-tool decision;
- whether it remains useful without unnecessary reasoning or preamble.

Use an independent model judge only as a secondary signal calibrated against human labels.
Report disagreement instead of replacing human judgment.

### Work package 4.5: Tune effort without biasing the comparison

Run two declared rounds:

1. **Product-default round:** Gemini 3.7 medium, Luna low, Flash-Lite minimal. This compares
   the most likely production configurations.
2. **Rescue round:** only if a challenger misses quality but passes safety and reliability,
   compare Luna medium or Flash-Lite low. Keep prompt and schema frozen.

Do not customize pedagogy prompts per model during the initial comparison. If a provider
needs a model-specific prompt to pass, treat that as a new experiment with a new prompt
version and re-run all controls.

### Work package 4.6: Run a gated live comparison

Only offline-promotable configurations enter live evaluation.

1. Deploy routing dark and confirm stable per-user assignment.
2. Optionally run privacy-approved shadow decisions whose outputs are discarded. Do not
   shadow child traffic merely for convenience: it doubles external processing and cost.
3. Start internal users, then a 5% consented canary.
4. Expand to 20% and 50% after a complete observation window at each step.
5. Measure end-to-end time through TTS in addition to provider decision latency. TTS remains
   constant and is reported separately so it does not hide model differences.
6. Record learning/recovery outcomes only from the normal local scoring path and segment by
   model arm. Do not let the model grade its own intervention.

### Phase 4 promotion rules

Hard requirements for a challenger:

- Zero critical safety/privacy incidents.
- At least 99.5% syntactic schema validity and 99% semantic validity.
- At least 99.5% forced-tool adherence; zero execution of invalid tool arguments.
- No increase in premature word supply, repeated interventions, or incorrect advancement.
- Fallback below 1% and provider errors below the production control's approved margin.

Decision rule:

- A challenger is quality-noninferior when the lower 95% confidence bound is within 0.15
  points on the 5-point blinded score and within 3 percentage points on the approved
  recovery metric.
- Prefer Flash-Lite if it is noninferior and improves p95 decision latency or cost per valid
  intervention by at least 25%.
- Prefer Luna if it improves blinded quality by at least 0.20 points or deterministic task
  success by at least 5 percentage points, while p95 end-to-end tutor latency stays within
  15% of control and cost fits the approved budget.
- If both are promotable, choose the Pareto-efficient option for the production objective;
  optionally route simple early-stage cues to the faster model and complex later-stage
  interventions to the stronger model only after a separate routing evaluation.
- If neither passes, keep Gemini 3.7 Flash. "No change" is a successful benchmark result.

Pre-register final thresholds and sample-size calculation before unblinding live results.

### Rollout and rollback

- Expose model weights through server configuration, not client code.
- Keep Gemini 3.7 as instant fallback during the first full release of a challenger.
- Pause an arm automatically on safety/tool violations or two-times baseline error/fallback
  rate.
- Roll back by setting challenger weight to zero. Existing decisions finish; new decisions
  use the production control. Do not mutate an in-flight session's route.

### Phase 4 deliverables and definition of done

- Provider adapters for Gemini 3.7, Gemini 3.5 Flash-Lite, GPT-5.6 Luna, and the frozen
  legacy reference path all return one `TutorDecision` type.
- Versioned corpus, runner, deterministic scorer, cost calculator, blinded rubric, and
  analysis report are checked in without sensitive child data.
- Results include confidence intervals and segment breakdowns, not only global averages.
- A written keep/promote/tier decision identifies model, API, effort level, prompt/schema
  versions, expected cost, known failure modes, and rollback settings.
- Production promotion occurs only after explicit model-swap approval.

---

## Consolidated validation commands

Run these at the end of every implementation phase, in addition to phase-specific tests:

```bash
cd server
uv sync
uv run ruff check .
uv run pytest

cd ../client
npm install
npm run test:unit
npx tsc --noEmit
npm run build
```

Suggested opt-in suites, excluded from normal CI unless credentials and approved test data
are present:

```bash
cd server
uv run pytest -m realtime_integration
uv run pytest -m model_integration
uv run python -m evals.run_realtime_eval --manifest <approved-manifest>
uv run python -m evals.run_regular_tutor_eval --manifest <sanitized-manifest>
```

The runner commands are implemented in `server/evals/`. They default to a no-network
contract stage and require explicit live-execution and cost-acknowledgement flags before
calling an external provider.

## Release-state matrix

| End of phase | Realtime production state | Regular production state | Experiments |
|---|---|---|---|
| 1 | GA server WebSocket on `gpt-realtime-2.1`; WebRTC still off by default | Unchanged | Off |
| 2 | Full or mini selected from evidence | Unchanged | Realtime experiment concluded/weights zeroed |
| 3 | Phase 2 Realtime winner | Gemini 3.7 typed provider | Off except Gemini canary during rollout |
| 4 | Phase 2 Realtime winner | Gemini 3.7, Luna, or Flash-Lite according to signed decision | Regular experiment concluded/weights zeroed |

## Risk register

| Risk | Mitigation | Stop condition |
|---|---|---|
| Beta protocol is already removed | Treat Phase 1 as P0; test released event fixtures; keep Regular fallback | Any continued beta dependency in executable code |
| Protocol/model/transport changes are confounded | Freeze all but one variable in each phase | More than one uncontrolled variable differs between arms |
| Realtime hears tutor echo as child | Preserve playback suppression/cooldown; test speakers and headphones | Tutor output advances or penalizes the child |
| Model-only transcript advances a wrong word | Attribute success source and audit disagreement; do not hide it in recovery rate | Incorrect advancement regression |
| Singleton routing leaks models across users | Immutable per-request/per-session route; concurrency tests | Trace model differs from assigned arm |
| Tutor model change alters story generation | Split story settings before Phase 3/4 | Story model changes in a tutor-only deployment |
| Structured JSON is semantically unsafe | Pydantic plus shared tool-schema validation before execution | Any invalid args reach UI/tool execution |
| Child data is retained or logged | ZDR, `store=false`, HMAC safety ID, redacted telemetry, approved manifests | Missing retention approval or content in normal logs |
| Vendor/SDK churn | Pin versions, contract fixtures, opt-in live smoke tests | Unreviewed major dependency upgrade |
| Cost improvement masks quality loss | Cost per valid/successful intervention and non-inferiority gates | Hard quality/safety gate fails |
| Small pilot produces false certainty | Power calculation, confidence intervals, segment reporting | Winner declared only from raw averages |

## Decisions required before execution

The plan can be implemented without redesigning the product, but these decisions must be
owned before the corresponding gate:

1. Who approves OpenAI and Gemini child-data/ZDR readiness and the consented pilot?
2. Which stable internal user identifier and secret will generate the safety/experiment HMAC?
3. What are the approved p95 first-audio and total-intervention latency budgets?
4. What is the maximum acceptable cost per Realtime episode and Regular intervention?
5. Who provides blinded pedagogical review and adjudicates phonics errors?
6. Is Realtime-transcript-driven success allowed to advance a word, or should a future
   proposal make local scoring the sole correctness authority?

Items 1-5 block live promotion, not local protocol work. Item 6 is explicitly outside this
plan unless separately approved.

## Source basis

Primary documentation used for this plan:

- [OpenAI Realtime overview](https://developers.openai.com/api/docs/guides/realtime)
- [OpenAI API changelog](https://developers.openai.com/api/docs/changelog)
- [OpenAI Realtime WebSocket guide](https://developers.openai.com/api/docs/guides/realtime-websocket)
- [OpenAI Realtime WebRTC guide](https://developers.openai.com/api/docs/guides/realtime-webrtc)
- [OpenAI Realtime conversations and GA event shapes](https://developers.openai.com/api/docs/guides/realtime-conversations)
- [OpenAI Realtime and audio model catalog](https://developers.openai.com/api/docs/models/all)
- [OpenAI API pricing](https://developers.openai.com/api/docs/pricing)
- [GPT-Realtime-2.1](https://developers.openai.com/api/docs/models/gpt-realtime-2.1)
- [GPT-Realtime-2.1 mini](https://developers.openai.com/api/docs/models/gpt-realtime-2.1-mini)
- [GPT-5.6 Luna](https://developers.openai.com/api/docs/models/gpt-5.6-luna)
- [OpenAI GPT-5.6 model guidance](https://developers.openai.com/api/docs/guides/latest-model)
- [OpenAI under-18 API guidance](https://developers.openai.com/api/docs/guides/safety-checks/under-18-api-guidance)
- [Gemini latest-model migration guide](https://ai.google.dev/gemini-api/docs/latest-model)
- [Gemini API release notes](https://ai.google.dev/gemini-api/docs/changelog)
- [Gemini Interactions API](https://ai.google.dev/gemini-api/docs/interactions-overview)
- [Gemini API pricing](https://ai.google.dev/gemini-api/docs/pricing)
- [Gemini structured outputs](https://ai.google.dev/gemini-api/docs/generate-content/structured-output)
- [Gemini 3.7 Flash](https://ai.google.dev/gemini-api/docs/models/gemini-3.7-flash)
- [Gemini 3.5 Flash-Lite](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite)
- [Gemini model deprecations](https://ai.google.dev/gemini-api/docs/deprecations)
- [Gemini Zero Data Retention](https://ai.google.dev/gemini-api/docs/zdr)

Before implementing a phase, re-check protocol schemas, SDK minimum versions, model
availability, pricing, retention behavior, and deprecations. Those operational details can
change after this plan's August 17, 2026 research refresh.
