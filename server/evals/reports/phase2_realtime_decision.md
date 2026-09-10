# Phase 2 interim Realtime model decision

Status: **NO CHANGE / external evidence pending**  
Recorded: 2026-08-04  
Temporary production control: `gpt-realtime-2.1`, reasoning `low`, server WebSocket  
Challenger: `gpt-realtime-2.1-mini`, reasoning `low`, server WebSocket

## Decision

Retain `gpt-realtime-2.1` as the temporary control. Keep the experiment disabled and mini
weight at zero. This is not a finding that full is superior; it is the only valid decision
until controlled speech replay, blinded review, staging reliability, and the approved child
pilot produce the preregistered evidence.

## Engineering evidence completed

- The GA protocol contract and lifecycle fixtures pass locally.
- Arm assignment is immutable and HMAC-stable, with experiment and per-arm kill switches.
- Runtime stages are startup-validated. Dark mode computes a stable 50/50 candidate assignment
  while sending only the full control; active weights must match internal/5%/20%/50% exactly.
- The frozen synthetic manifest contains 120 scenarios per arm and covers all declared
  mechanics dimensions.
- The contract runner validates 20 ms PCM framing/cadence without external calls.
- Live runs write tutor-output-only review WAVs separately; blinded packets copy them under
  opaque IDs while arm/model/source mappings stay in the hidden key.
- Realtime tool arguments now pass the canonical semantic validator before any UI callback.
- Content-free metrics and versioned full/mini text/audio pricing are available.
- Episode completion is explicit. The 100-episode gate counts only configured sessions that
  reach exactly one clean end with no provider error, orphan task, or stuck playback; failed
  attempts remain in the failure-rate denominator and cannot inflate the completed sample.
- Content-free live episode conversion plus the pending Phase 2 audit require exact rollout
  attribution, a preregistered power calculation, privacy/monitoring attestations, and a signed
  decision before pilot evidence can be complete.

## Evidence not yet collected

- 100 completed, intelligible controlled replay episodes per arm.
- Thirty consecutive staging episodes and 99% start success over 100 staging attempts.
- At least 75 blinded human pedagogy reviews per arm, 20% double scoring, and inter-rater
  agreement.
- Privacy-approved internal live testing and randomized child pilot.
- Pilot-derived recovery variance, power calculation, and recovery confidence interval.
- Owner-approved maximum episode cost and final latency budgets.

No external API benchmark or child session is represented by this report.

## Frozen comparison and rollback

Both arms keep voice `coral`, server VAD, transcription model, prompt
`realtime_prompt_v1_ga`, protocol `openai_realtime_ga_2026_05`, 24 kHz output contract,
turn/time limits, local ASR, and Azure flags fixed.

Immediate arm rollback:

```text
REALTIME_EXPERIMENT_ENABLED=false
REALTIME_EXPERIMENT_STAGE=disabled_validation
REALTIME_EXPERIMENT_MINI_WEIGHT=0
```

System-wide Realtime rollback:

```text
ENABLE_REALTIME_TUTORING=false
```

The removed beta protocol is not a rollback target. Production default may change only after
all hard gates pass and the model swap receives the explicit approval required by `AGENTS.md`.
