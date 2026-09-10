# Gemini 3.7 Regular-tutor compatibility smoke

Status: **PASS / narrow compatibility evidence only**  
Run date: 2026-08-17  
Provider/model: `gemini_interactions` / `gemini-3.7-flash`  
Thinking level: `medium`  
Current manifest contract: `regular-tutor-three-arm-v3` version `3.0.0`

Google released `gemini-3.7-flash` to general availability on August 13, 2026. The official
model and Interactions documentation lists structured outputs and `low`, `medium`, and `high`
thinking support. The live Gemini model catalog also exposed the exact stable ID to this project.

The opt-in synthetic integration test made exactly two external Interactions requests through
the production provider adapter:

1. An unforced reading-tutor decision.
2. A decision forced to `cue_visual_attention`.

Both requests returned a schema-valid and semantically valid `TutorDecision`; the forced request
selected the required canonical tool. The adapter used the application's real response schema,
`store=false`, no hosted tools, and the same semantic validator used before tool execution.

Command:

```bash
cd server
RUN_MODEL_INTEGRATION=1 uv run pytest \
  tests/test_live_model_integration.py -m model_integration -q
```

Observed result: `1 passed, 1 deselected in 4.46s`.

This smoke proves endpoint and contract compatibility only. It does not replace the frozen
720-observation Gemini control run, the 2,160-observation three-arm benchmark, blinded review,
latency analysis, staging canary, or model-promotion approval. The August 16 Gemini 3.6 preflight
remains a historical artifact and is not pooled with Gemini 3.7 results.
