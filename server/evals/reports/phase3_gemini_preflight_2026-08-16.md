# Phase 3 Gemini control preflight — 2026-08-16

Decision: **preflight passed; full-corpus acceptance not claimed**

This was an explicitly cost-acknowledged live run over the first eight sanitized synthetic
scenarios, with one replicate per scenario. It validates the current runner and provider
instrumentation before the required 240-scenario × three-replicate Gemini control run. It is
too small and insufficiently replicated to satisfy any Phase 3 acceptance threshold.

## Frozen contract

- Run ID: `regular-a253493a3b4f`
- Provider/model: `gemini_interactions` / `gemini-3.6-flash`
- Thinking level: `medium`
- Manifest: `regular-tutor-three-arm-v2` version `2.1.0`
- Manifest SHA-256: `3b28512a2d759c3378b7bc36a0a50b57ac527a16b90caf43f7bfa45ea004d536`
- Data-use record: `regular-sanitized-v1` version `1.0.0`
- Data-use SHA-256: `0686e5e089c51daf19c3e9710237a3db5bf447b643e2f75d057d154c86fb3430`
- Prompt/schema/evaluator: `regular_tutor_prompt_v2` / `tutor_decision_v1` /
  `readwithai_model_eval_v1`
- Pricing version: `2026-07-31`

## Content-free result

| Measurement | Result |
|---|---:|
| Provider requests successful | 8 / 8 |
| Syntactically valid | 8 / 8 |
| Semantically valid | 8 / 8 |
| Deterministic task success | 8 / 8 |
| Input tokens | 21,395 |
| Billable output tokens, including thought tokens | 5,427 |
| Thought tokens (subset of billable output) | 4,759 |
| Measured cost | $0.072795 |
| Mean decision latency | 3,886.28 ms |
| Maximum decision latency | 5,149.55 ms |

The sample implies roughly $6.55 for the 720-call Gemini-only control if token use remains
similar, but that is a planning estimate, not a cost cap or observed full-run cost.

## Defects found before the passing run

1. The Gemini Interactions adapter read legacy GenerateContent usage field names, recording
   every paid call as zero tokens and zero cost. It now reads the Interactions `total_*` fields
   and includes thought tokens once in billable output.
2. The previous current corpus included forced or allowed tools that were already listed as
   tried, making some scenarios impossible to pass. It also rejected compound/morpheme and
   attempt-four phoneme strategies that the frozen tutor prompt explicitly prioritizes.
   Manifest v2.1.0 corrects those invariants. Historical v1 remains byte-identical at SHA-256
   `9cd19b48144fe1728b44ade11255eb85b98d1fd101c4abbbbdc7e5a891bd8316`.

The raw sanitized result rows remain in ignored local evaluation storage under
`server/data/eval_results/`. No production or child data was used. Promotion authorization is
false.
