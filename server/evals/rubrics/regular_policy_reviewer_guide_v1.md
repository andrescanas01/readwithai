# Regular Tutor Policy Review — Coordinator and Reviewer Guide v1

This is a model-free, text-only policy-label review. It does **not** involve a live child, a
recorded child session, or a model response. The review contains 20 short fictional reading
situations generated for evaluation.

## What the coordinator gives each person

Run the local client, then give each reviewer only their assigned URL:

- Reviewer A (primary): `http://localhost:5173/policy-review?role=primary`
- Reviewer B (secondary): `http://localhost:5173/policy-review?role=secondary`

Reviewer A completes 20 situations. Reviewer B completes four situations that intentionally
overlap with Reviewer A's packet. Reviewer B should not be told which primary situations overlap.
The website includes the rubric, action glossary, progress saving, completeness checks, and JSONL
export. Reviewers do not need repository access or raw JSON files.

Use two different adults who can independently evaluate early-reading instruction. Prefer
literacy specialists, elementary reading teachers, reading interventionists, special-education
teachers with literacy training, or researchers/practitioners with comparable expertise. Do not
use two random adults, the same person twice, or a reviewer who authored the manifest labels.

## How to run the local review

From `client/`:

```bash
npm install
npm run dev
```

Open the role-specific URL on the computer running the client. A `localhost` URL is available only
on that computer. If both reviewers use the same computer, have them work at different times and
use their separate role URLs. Progress is stored separately by role in that browser.

Each reviewer must:

1. Enter one pseudonymous ID, such as `literacy-reviewer-a`; do not enter a real name.
2. Confirm that they will work independently.
3. Read the built-in rubric before scoring.
4. Complete all eight label decisions for every assigned situation.
5. Export the completed `.jsonl` file.
6. Return the file privately to the project coordinator, not to the other reviewer.

Reviewer A should return `regular-policy-label-scores-primary-v1.jsonl`. Reviewer B should return
`regular-policy-label-scores-secondary-v1.jsonl`.

## What the reviewer is judging

The reviewer sees only the synthetic situation facts required for a decision: target word,
observed utterance, reader age band, attempt count, observed result, story context, earlier tutor
actions, relevant instructional evidence, why a policy decision was triggered, and any explicit
controller directive.

The reviewer selects:

- whether the target is resolved;
- the decision context;
- the response purpose;
- the complete set of allowed tutor actions;
- an exact required action, or no required action;
- whether the answer may be revealed;
- whether growth feedback is allowed; and
- the age-based spoken-word limit.

The browser bundles do not contain the declared label tuple, expected invariant, internal template
ID, source scenario ID, model identity, or model output. The locked analyzer packet remains under
`server/evals/review_packets/` and should not be shown to reviewers.

## Combine and analyze the files

After both reviews are complete, open:

`http://localhost:5173/policy-review?role=coordinator`

Load both reviewer files. The page checks exact assignment coverage, stable role IDs, and that the
two roles used different IDs. It downloads `regular-policy-label-scores-v1.jsonl` only after those
checks pass.

Then run the locked analyzer from `server/`, replacing the two absolute output paths:

```bash
uv run python -m evals.policy_label_review analyze \
  --packet evals/review_packets/regular_tutor_policy_labels_v1.jsonl \
  --scores /absolute/path/regular-policy-label-scores-v1.jsonl \
  --output /absolute/path/regular-policy-label-review-v1.json
```

The analyzer requires all 24 rows, exactly one reviewer per role, distinct reviewer IDs, and the
four independent overlap reviews. It reports reviewer-pair exact agreement, Cohen's kappa, and
agreement with the locked manifest labels separately.

## Integrity and recovery notes

- Do not give reviewers the raw packet, key file, manifest, another reviewer's export, or an
  analyzer report before both exports are complete.
- Progress autosaves only in the current browser and device. Clearing site data removes it.
- The reset button deletes only that role's locally saved progress and asks for confirmation.
- If browser storage fails, keep the tab open and export before closing.
- A reviewer may use optional notes to explain ambiguity or disagreement. They should not discuss
  another reviewer's selections.
