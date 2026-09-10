# Reading-experience observation guide — first improvement attempt

Status: prepared, not conducted. This is not the separate tutor-policy label review.
Do not recruit families, change the app's model, or run paid providers just because
this packet exists. The project owner coordinates participation and approves those
activities. The starter texts still need the educator review in
`server/app/data/starter_curriculum_review.md`.

## Who gets what

- The coordinator gets this guide, the frozen matrix in
  `server/evals/manifests/reading_experience_v1.json`, and an empty observation packet.
- A child/caregiver pair gets the short task instructions below and the local app.
  They do not need code, JSON, the developer test suite, or the model-review packet.
- An observer records what actually happens. Prefer someone other than the person
  who implemented the feature. A reading educator reviews instructional fit;
  observing usability does not by itself qualify someone to approve literacy content.
- An engineer performs the failure-injection, database, device-resource and ownership
  checks. Do not ask children to trigger failures or keep trying through frustration.

Aim to coordinate about 8–12 pairs with a mix of new and returning app experience.
This is formative observation, not a representative sample or an efficacy trial.
Record each offered start, including a declined or failed start. Never replace a
non-starter with a successful participant in the analysis denominator.

## Before a session

1. Finish the relevant controlled safety/recovery checks first. Physical microphone
   checks mean a real device and microphone, not a browser-emulated phone viewport.
2. Assign aliases such as `family01` and `visit01`; keep identities outside the packet.
   Record device/browser/OS, local app build, date and observer in the session notes.
3. Use the intended test account and saved story. Do not reset family learning records.
4. Set a stopwatch. Explain: “We're checking whether the app is easy to use, not testing
   you. You can ask for help, skip something, or stop whenever you want.”
5. Lock the contract hash and the baseline/candidate build identifiers. Assign any
   recovery `match_id` before observing outcomes; use comparable difficulty and task
   context agreed with the educator. Do not invent a historical baseline, reuse a
   memorized answer as an independent comparison, or relabel a later try as the first.
   Without a credible matched baseline, report candidate observations only.

## Task cards to read aloud

### A. Start a reading

For a new family: “Choose a short reading to try. You can skip adding words or checking
the microphone if you want.” First observe setup separately; the timed start below
begins from signed-in Home so setup/auth time is not silently mixed with returning use.

From Home, say: “Start the story you'd like to read.” Start the stopwatch on the word
“start.” Stop it when the intended text is visible and listening is confirmed. Record
help you give; don't quietly guide them and label the start independent. Observe up to
120 seconds, then offer help or stop. A start after assistance is still recorded with
its actual time and assistance flag. If no start is observed, record `not_started` or
`unknown`, a reason, the observed duration, and no invented start time.

### B. School/home learning

“Add some words your child already learned at school or at home.” Use genuine words
the caregiver chooses; don't require the child to prove them. Ask the parent to find
them again after leaving and returning. Check that their source remains clear and
that importing them did not claim app-earned reading success. The controlled engineer
case separately tests a fixed 20-word import, restart and next-story plan.

### C. Read, pause and ask for help

“Read for a little while. Pause or ask for help whenever you want.” Do not manufacture
mistakes or discourage help. If audible tutor help occurs naturally, start a separate
15-second timer when its audio ends. Record when the target and next word are read,
whether either was imitated, any extra hint, adult help, or uncertainty. If you cannot
hear enough to judge, mark unscorable/unknown. Manual advancement is not independent
reading. Record every observed help episode, not only successful recovery.

### D. Leave and return

“Stop, go back home, and return to this story.” Note whether the family can do it and
whether the saved place matches. For a planned adult-controlled network interruption,
record the interruption even if it never recovers. Confirm that capture stays paused
until explicitly restarted. An engineer inspects owned tracks and late playback;
an observer who has not inspected them records unknown, not zero.

### E. Understand the summary and optionally practise

“What does this summary tell you? What would you choose next?” Compare the answer and
display to the actual manual/help/independent/unclear records. Offer, but do not require,
the short practice or story discussion. A parent's story-discussion response stays
separate from pronunciation and word knowledge. A skipped question has no result.

## One-page session record (copy for each visit)

Family alias: ______  Visit alias: ______  Build: ______  Baseline / candidate: ______

New / returning: ______  Device/browser/OS: ______  Observer/date: ______

Start: started / not started / unknown. Observed seconds: ______

If started: seconds to confirmed listening: ______  Assistance: none / helped / unknown

Otherwise reason: declined / permission / device / connection / app error / other / unknown

Number of task-assistance interventions: ______ (unknown is allowed)

| Help episode | Preassigned match | Audible end observed? | Target seconds | Next-word seconds | Extra hint? | Imitation? | Adult help? | Scorable? |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ______ | ______ | ______ | ______ | ______ | ______ | ______ | ______ | ______ |

Times are relative to audible help ending. Leave unobserved times unknown. A repeated
model, additional hint, manual step or adult help cannot be confirmed independent recovery.
For each episode also record manual advancement: yes / no / unknown. The JSON field
`manual_advance` is required; it must explicitly be `false` for independent recovery.

| Interruption | Seconds to explicit recovery, or unknown | Audio/scoring during outage? | Exact checkpoint restored? |
| --- | --- | --- | --- |
| ______ | ______ | ______ | ______ |

After exit: owned live tracks ______ (or unknown); late playback yes / no / unknown.

Summary matches records: yes / no / unknown. Outside learning in sync: yes / no / unknown.

Task assistance, failure, confusing wording, and optional next improvement: ______

The coordinator transcribes this into the versioned JSON packet. `null` means unknown
or not observed; it does not mean false. Keep narrative notes as a referenced artifact,
not child names, raw voice or transcripts in the metrics file.

## One-day and one-week follow-ups

- Participation is optional. Coordinate return times, not automated messages from this
  tool. A missed visit remains missing; it is not silently dropped or labeled failure.
- Windows are 24–48 and 168–192 hours after completing the initial retry. Read before
  giving a model if the child is comfortable; offer help whenever needed and record it.
- Both the first review start and all target-word observations must be inside the
  window. Opening the page on time and reading much later does not qualify.
- Only the first started review attempt counts for the initial evidence. Rereads are
  welcome practice, not replacements for that first observation.
- Parent-reported school knowledge is never revoked by unclear audio, a missed return,
  or a practice result. A new-text activity is a different-context observation, not
  proof of general reading ability or a standardized score.

## Coordinator commands

Run from `server/`. Choose a new output filename for each artifact; existing results
are never overwritten. The commands do not start a provider, record audio, or write
to the app database.

```bash
uv run python -m evals.reading_experience template \
  --evidence-kind family_observation --cohort-id first-family-round \
  --output /path/to/new-observations.json

uv run python -m evals.reading_experience analyze \
  --observations /path/to/completed-observations.json \
  --evidence-root /path/to/session-artifacts \
  --output /path/to/new-ux-report.json

uv run python -m evals.reading_experience practice \
  --database /path/to/approved-cohort.db --user-id 12 --user-id 19 \
  --evidence-kind family_observation --cohort-id first-family-round \
  --output /path/to/new-practice-report.json
```

Replace the paths, aliases and illustrative IDs with the approved cohort's actual
values. Select every enrolled account, including non-returners. Do not choose only
successful participants. This selection is manual and must be checked against the
enrollment list. The export omits names, individual words, credentials and audio.
Never relabel synthetic fixtures or an adult simulation as family observations.

For each controlled case, record a result only after inspecting its required evidence.
Artifacts are relative files inside `--evidence-root`; their content hashes are added
to the report. The analyzer checks presence and integrity, not the truth of a handwritten
“passed” statement. Screenshots cannot prove SQLite ownership or physical mic cleanup.
No-network API checks likewise cannot approve generated instructional content.

## Read the result and choose the next experiment

Report raw counts and denominators alongside rates. Returning-start p90 excludes
non-starters by necessity, so always show the separately reported non-starter count
and the unassisted-within-60-seconds rate over all offered returning starts.

Keep an observed improvement for the next iteration only when evidence supports it;
fix observed integrity/UX failures; defer conclusions when evidence is missing. The
family-weighted paired recovery change and bootstrap interval are descriptive: a
small, non-randomized formative sample cannot establish learning efficacy.

Record: which target was met or missed, what evidence is missing, one change to try,
what stays fixed, and the next measurement date. Any changed task/threshold/qualification
rule needs a new version and cohort; do not silently rescore the frozen comparison.
