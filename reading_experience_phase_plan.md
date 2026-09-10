# Reading Experience and School-Learning Sync Implementation Plan

Status: active; no phase is complete until its evidence gates pass.
Approved scope: the five-phase plan in this thread, September 7, 2026.
Implementation record: this file. Local only; no deployment or model swap.

Implementation snapshot (September 7): durable progress and outside-learning records
are implemented. Optional setup, draft skill-aware starter planning, bounded practice,
and separate parent/comprehension observations have initial implementations. Versioned
observer metrics and a read-only, cohort-scoped practice evidence report are implemented;
they do not invent family observations or a matched historical baseline. The full
plan is not complete: physical microphone/Safari, educator, authorized provider, family,
and real delayed-learning evidence remain pending. A shared-file removal of visible
Next word/Help controls needs clarification; previous touch-control results must not
be treated as current. Work was redirected to the user's reported completed-page
clipping defect; its browser evidence is recorded below.

## Goal

Deliver a reliable start/read/help/stop/resume journey, truthful saved progress,
parent-maintained outside-learning records, and a coherent first learning sequence.
Parent-reported school/home learning immediately informs personalization; children
do not have to re-earn it in the app. App observations supplement the report.

## Scope and invariants

- Preserve existing user data and concurrent work. Use additive SQLite migrations.
- Keep typed contracts, tutor playback suppression, single-brain ownership,
  stale-result cancellation, and manual advancement without an ASR success.
- No Wav2Vec2, greedy decoding, SequenceMatcher, homophone, or scoring changes
  without the separate approval required by AGENTS.md.
- No production rollout, new model comparison, broad redesign, or school integration.
- Existing candidate tutor-policy review/evaluation gates remain in force.
- Authenticated server state owns durable progress; no browser-invented success.
- Distinguish parent knowledge, independent/assisted app performance, manual
  advancement, and unscorable input. Completion is not universal word mastery.
- Additive, idempotent records; learner/story/content-version/attempt ownership.
- Persistence must not block the audio-processing event loop.
- Every test protects observable behavior under a plausible regression.

## Execution rules

1. Reproduce against the current application before fixing a defect.
2. Execute dependencies in order; failed gates block dependent work.
3. Use isolated accounts/databases; never reset real family data.
4. Fault injection complements, not replaces, actual browser/API/database checks.
5. Record mocks, physical-device tests, provider runs, educator review, and family
   evidence separately. Never present unrun checks as passed.
6. Run affected frontend unit tests, TypeScript, build, backend Ruff and tests.
   Run the full backend suite and complete browser matrix before final handoff.
7. Keep baseline/candidate metric definitions fixed; report misses and uncertainty.

## Phase 1: Dependable controls and failure states

### Feature 1.1: Microphone states and cleanup

- [ ] Permission denied, missing device, initialization failure, quiet input,
  pending permission, ready/listening/paused/helping states and recovery copy.
  Controlled-browser permission/device failures and quiet-input recovery are verified;
  physical devices and the complete helping-state matrix remain separate gates.
- [x] Safe repeated start/stop and late permission resolution after navigation.
- [ ] Cleanup of tracks, processors, contexts, playback and owned realtime resources.
  Local capture now cancels pending starts, times out stalled audio initialization,
  and pauses the server on a track/context interruption. Regular tutor clips release
  media resources and balance playback-ended signals on interruption. Physical/realtime
  coverage is not implied by these synthetic-input checks.
- [ ] Named Start/Pause/Help/manual controls, keyboard access, mobile reflow without overlap.
  Current shared-file removal of visible Help/manual controls prevents closing this item;
  keyboard-only progress works but is not equivalent to accessible touch controls.

PRACTICAL validation gate:
- [x] Deny then recover permission and start successfully (injected denial,
  browser-native MediaStream/WebAudio; physical permission prompt still pending).
- [x] Grant permission after leaving: zero live app-owned capture (synthetic MediaStream).
- [ ] Start/pause/resume/switch/exit: no duplicate streams or late playback.
  Controlled Chromium checks now cover Regular-tutor clips, queues, replay and capture
  across these transitions. Server/client realtime audio and physical-device checks
  remain separate; this is not a claim that all tutor modes are verified.
- [ ] 320px/390px controls reachable and named; reading content unobstructed.
- [ ] Real browser permission and physical microphone check (not synthetic only).

### Feature 1.2: Connection and story failures

- [x] Bounded connecting/connected/reconnecting/failed states with useful retry.
- [x] No audio/scoring while disconnected; discard stale socket/story events.
- [x] Missing/inaccessible stories never silently turn into unrelated text.
- [x] Displayed story and server session have matching identity/content.
- [x] Before durable resume exists, any restart is explicitly described.

PRACTICAL validation gate:
- [x] Actual isolated local backend interruption/restart has an actionable recovery path.
- [x] Missing/inaccessible story exposes retry/back; no unrelated text.
- [x] No outage/stale-event word advances; retries terminate in a usable screen.

## Phase 2: Durable reading and resume

### Feature 2.1: Checkpoints and outcomes

- [x] Additive SQLite attempts/checkpoints/provenance schema and migration.
- [x] Identity/version/index/sequence/completion and independent/assisted/manual/
  unscorable outcomes; unknown independence remains unknown.
- [x] Acknowledge only durable saves; idempotent writes outside audio hot path.
- [x] Enforce learner ownership in HTTP and WebSocket access.
- [x] Preserve existing data without inventing historical attempts.

PRACTICAL validation gate:
- [x] Populated migration preserves users/stories/words.
- [x] Duplicate outcomes/completions counted once; manual steps are not success.
- [x] Cross-account access denied; failed writes never claim Saved.

### Feature 2.2: Resume and completion

- [x] Typed shared checkpoint/resume contract and server-confirmed position.
- [x] No buffered PCM replay on reconnect; idempotent completion API integration.
- [x] Rereads create new attempts, preserving history.
- [x] Content changes and competing tabs cannot silently overwrite progress.
- [x] Remove child-facing debug completion; finished and independent stay distinct.

PRACTICAL validation gate:
- [x] Reload/backend restart/sign-out-in restores exact last acknowledged checkpoint.
  Current same-browser A → B → A and reload checks preserve attempt/sequence/index;
  a second account cannot fetch the first account's text or inherit its school words.
- [x] Abrupt worker restart after commit, with acknowledgment delivered or intercepted,
  resumes the durable word without duplicating work (isolated browser/API/SQLite).
- [x] Completion persists once; reread starts at zero with previous history intact.
- [x] Content-version and competing-tab checks pass through real local API/database.

## Phase 3: Outside-learning sync and accurate progress

### Feature 3.1: Parent-maintained knowledge

- [x] Preserve typing/pasting/scan-review-confirm; entry method separate from context.
- [x] Default parent report Known; optionally Currently learning, school/home/other.
- [x] Confirmed known words immediately inform generation, without mandatory retest.
- [x] Migrate legacy words without inventing school context or app mastery.
- [x] Correct/remove a report without silently erasing app evidence; explain status.
- [x] Later uncertain reading never overwrites parent knowledge; offer optional practice.
  Repository/API preservation and the school-known-word practice invitation are tested.
- [x] Record this enduring product requirement in AGENTS.md.

PRACTICAL validation gate:
- [x] School words/context/date survive restart and affect the next story plan.
  Twenty typed school-known reports survive an actual isolated worker restart;
  the next saved plan excludes the imported cat/sat from its new words, leaving mat.
- [x] Typed/OCR overlaps count once; canceled scan saves nothing (OCR response fixture).
- [x] Import creates no app attempts/points/independent-reading evidence.
- [x] Noisy attempts retain outside-learning reports (unscorable outcome fixture).

### Feature 3.2: Honest home and library

- [x] Replace fabricated points/progress/chapters with durable data or remove them.
- [x] Explain unique combined known count, parent reports, and app performance.
- [x] Separate loading/empty/error; label samples; Continue reading for returning users.
- [x] Visible actions work or are clearly unavailable; profile is not surprise logout.

PRACTICAL validation gate:
- [x] Empty account has no earned activity; 20 imported words have no fake app practice.
- [x] Parent + app evidence for one word counts once in the combined library.
- [x] Failed fetch never fabricates counts; UI matches DB after reload/second browser.
- [ ] Every visible action works or is explicitly unavailable.

## Phase 4: Starting point and skill-aligned stories

### Feature 4.1: Lightweight setup

- [ ] Reading comfort, optional word import, microphone check, skippable check-in.
- [ ] Parent adjustments persist without repeating onboarding.
- [ ] Empty library can start using reviewed starter content; no invented known words.
- [ ] Unclear input is not low ability; skipped assessment creates no results.

PRACTICAL validation gate:
- [ ] New family starts without import/check-in; returning family updates school words.
- [ ] Parent difficulty/knowledge persist; skipping/mic failures do not invent results.

### Feature 4.2: Skill and topic planning

- [ ] Small versioned initial decoding sequence with educator review.
- [ ] Story plan: target skill, familiar words/exceptions, new-word budget, length/topic.
- [ ] School-known advanced spellings allowed without inferring pattern mastery.
- [ ] Two/three real topic choices; validate actual generated text with bounded retries.
- [ ] Reviewed fallback for invalid output; persist plan version.

PRACTICAL validation gate:
- [ ] Known advanced word permitted, but its pattern not automatically mastered.
- [ ] Frozen vocabulary/skill constraints enforced; topic does not silently change level.
- [ ] Invalid generated responses rejected; educator checks instructional/age/meaning fit.
- [ ] Authorized bounded real-generation sample passes; fixtures alone insufficient.

## Phase 5: Practice, comprehension, and return

### Feature 5.1: Learning cycle

- [x] Small relevant practice set, independent retry, later-visit review and transfer.
  Transfer texts remain explicitly draft and separately require educator approval.
- [x] No compulsory retesting of every school word; imitation/manual are not success.
- [x] One optional story-grounded comprehension check, separate from completion/ASR.
- [x] Parent summary matches practice/help plus one useful next activity.
- [x] Reuse current tutor; candidate-policy changes remain gated by its own plan.

PRACTICAL validation gate:
- [x] Manual/assisted/independent outcomes stay distinct across visits (controlled evidence).
- [x] Due review is bounded; school knowledge influences next visit without requalification.
- [x] Comprehension references saved text and is not pronunciation-scored.
  Instructional quality and caregiver understanding still require educator/family review.
- [x] Parent summary faithfully reflects records and outside-learning provenance (controlled evidence).

### Feature 5.2: Whole-journey validation

- [x] Frozen new/returning/import/interruption/help/manual/completion/resume matrix.
  `server/evals/manifests/reading_experience_v1.json`: 21 cases / 32 required evidence checks.
- [ ] Real isolated frontend/backend/database runs and full automated suites.
- [ ] Chromium + physical Safari/iPad microphone/playback checks.
- [ ] Separately coordinated formative observations with about 8-12 child/caregiver pairs.
- [x] Starts/recovery/assistance/interruptions/summaries/sync measurement tools, including non-starters.
  Observer records supply UX timings; explicit read-only SQLite cohorts supply practice facts.
  Actual family values and an eligible matched baseline remain uncollected, not zero.
- [ ] Initial 24-hour/7-day practice evidence, clearly not an efficacy trial.
- [ ] Keep/fix/defer decision with frozen KPI results, failures, and pending evidence.

PRACTICAL validation gate:
- [ ] All controlled integrity/cleanup/ownership/recovery cases pass.
- [ ] No blocker to start/stop/save/resume/outside-learning import.
- [ ] Physical-device, educator, provider, and family checks explicitly passed or pending.
- [ ] Document task assistance/outcomes, missed targets and next experiment; no unsupported
  learning-effectiveness claim. Full completion requires every required gate, not just code.

## KPI contract

| Measure | First target |
| --- | --- |
| Controlled journey reliability | 100% frozen failure/recovery cases |
| Exit integrity | Zero live owned mic tracks or late playback after cleanup |
| Saved state | Exact last durable checkpoint, zero duplicate outcomes |
| Outside learning | Every confirmed import survives restart and informs planning |
| Progress | Zero fictional statistics/unsupported app-learning claims |
| Returning start time | Provisional p90 <=60s, report non-starters separately |
| Independent recovery after help | Seek +10 percentage points over matched baseline |
| Delayed practice | Measure independent 24h/7d performance; no imitation-as-retention |

Recovery: target + next word within 15 seconds after help ends, with no additional
hint, imitation-only response, manual advance, or caregiver assistance. Report
uncertainty/unscorable cases. Targets are proposals, not measured baselines or norms.

## Evidence log

- Implementation start: current local frontend HTTP 200; backend /health development/ok.
- Existing worktree contains user changes, including manual-advance cleanup. Reproduce
  current behavior before assuming every finding in the earlier report is still present.
- Physical devices, educator review, paid provider runs, and family sessions are not
  authorized or performed merely by creating this implementation record.
- September 7, foundations + parent sync: backend full suite **487 passed, 4 skipped**;
  skips are explicit opt-in provider/media calls. Repository-wide Ruff passed.
  Frontend **69 unit tests passed**, TypeScript/build passed, **6 browser failure/control
  cases passed**, and **7 isolated TCP browser/API/SQLite journeys passed**.
- Journey cases: save/reload/completion/reread; injected SQLite failure and recovery;
  explicit competing-tab takeover; school import/reload/correction/removal; photo-review
  cancel/confirm/overlap; honest Home + sign-out/sign-in resume; dashboard fetch failures.
- Additional authenticated route checks recreate the application over the same SQLite
  database, enforce story ownership/content versions, and verify generation receives
  school-known words immediately. Generation is stubbed: this is personalization-contract
  evidence, not a real-model instructional-quality result.
- Independent/assisted save acknowledgment is tested through the session loop with
  deterministic recognition results. This does not validate acoustic accuracy.
- Physical microphone/Safari and real process-interruption checks remain pending.
  Build warns about the existing large client bundle; Python dependencies warn about
  deprecated Graphiti/PyParsing APIs and the legacy story-generation Gemini SDK.
- Original local database backed up before additive migrations at
  `/tmp/readwithai-before-progress.KYpvy0/readwithai.db` (SQLite integrity check passed).
  Protected `scoring.py` SHA256 remains
  `e8d2255e8697ee75d115b505fb3db9d1afd1a465e2bfbec5145e369294ee73c6`.

### Later September 7 implementation and visual review

- Optional setup can be skipped without import, assessment results, or new known words;
  preferences persist, microphone checking is optional, and leaving a pending story
  save does not redirect the parent back. These paths passed browser/API/SQLite checks.
- Draft content is versioned `starter-practice-v1.1-draft`, not educator approved. The
  complete educator packet is `server/app/data/starter_text_review_packet.md`; its rubric
  is `server/app/data/starter_curriculum_review.md`. Provider output is validated against
  actual text with bounded attempts; invalid output falls back within the same plan.
  No live provider-generation quality result has been claimed.
- Optional practice is capped at three words. Source is app observations, never imports
  alone. Immediate retry, 24h/7d windows, manual/assisted/unclear outcomes, adult help,
  first-attempt-only evidence, and supported new-text practice remain distinct. Parent
  story-discussion reports are separate from ASR, completion, and parent known words.
  Time-controlled tests are scheduling evidence, not real delayed-learning evidence.
- Abrupt process restart checks now use an isolated supervised backend worker with the
  same temporary SQLite database. Both delivered-ACK and deliberately lost-ACK cases
  passed; neither uses a real acoustic model or a real child recording.
- The user's completed-page screenshot exposed a real layout defect: flexible panels
  competed for viewport height while a 480px video was clipped by a smaller parent.
  A browser regression reproduced `contained=false` before the fix.
- Completion now uses a single scrolling layout, a full contained player with native
  controls, and story/parent disclosures below the media. The obsolete reading dock
  is absent after completion. Saved completion remains distinct from reconnection.
- Browser inspection covered widths 1440, 1024, 390 and 320; playback/pause, failed-media
  retry, disclosure expansion, unmount cleanup, and actual local dog-and-cat video
  playback to completion, replay and fullscreen were verified in Chromium. Portable
  tests use a locally recorded canvas video; `READING_LAYOUT_REAL_MEDIA=1` opts into
  the existing local story-5 clip, without generating media or modifying its assets.
- Physical Safari/iPad remains untested. The separate candidate tutor-policy review
  gates and family observations are still pending. No deployment or scoring change.

### September 7 measurement and evidence-integrity work

- The frozen observer guide is `server/evals/rubrics/reading_experience_observer_v1.md`.
  It gives the coordinator and families distinct instructions, timed task cards, an
  observation form, 24-hour/7-day follow-up guidance and exact no-network commands.
  No family recruitment, physical-device review or paid model call was initiated.
- `uv run python -m evals.reading_experience template|analyze|practice` implements
  missing-evidence-aware KPI reports. The matrix is bound to a contract hash; duplicate
  rows, mixed builds, impossible timings and unsupported case/evidence combinations
  are rejected. Referenced artifacts must exist and are hashed; this does not replace
  human inspection of what those artifacts actually prove.
- Returning-start p90 is accompanied by non-starters and the unassisted-within-60s
  rate over all offered returning starts. Recovery requires target + next word within
  15s with no further hint, imitation or caregiver assistance. Paired differences are
  averaged within family, then across families, with a descriptive family bootstrap.
  Synthetic, adult and family records cannot be pooled in one batch.
- The practice export opens an explicit database read-only, in one transaction, and
  requires explicit cohort user IDs. It exports aggregate counts only, including due
  words without any review round, created-but-not-started reviews, missed windows,
  manual/assisted/uncertain observations and raw first-attempt outcomes. Later successful
  rereads cannot replace a first manual result. Cohort selection still needs checking
  against the enrollment list; the tool cannot infer who was invited.
- A real authenticated API/SQLite regression reproduced a timing bug: starting at
  24h and actually reading at 48h still qualified as one-day evidence. The shared
  `practice-evidence-v2` evaluator now checks both review start and target observation
  times. It also detects recent same-word help in another attempt after review start.
  Timing facts remain visible when caregiver support is missing or input is unclear.
  ASR outcomes, school knowledge and saved completion are unchanged by qualification.
- The actual browser → API → SQLite parent-discussion/practice/reload journey passed;
  its 390px screenshot was inspected. Frontend 69 unit tests and all 10 browser checks,
  TypeScript and build passed. Physical devices remain untested. The full older TCP
  journey suite is not declared green while its visible-manual-control dependency is
  unresolved; its keyboard-only practice case passed without weakening those checks.
- Build still reports the existing large client bundle and backend dependencies retain
  their deprecation warnings. No scoring algorithm, provider/model, deployment or real
  family data was changed for this measurement work.
- Final backend full run: **556 passed, 4 opt-in skipped**. The final focused
  measurement/practice/API selection passed **61 tests**, including API ownership and
  explicit manual-recovery exclusion. Detailed evidence and JUnit artifacts are in
  `tmp/reading-experience/measurement-review/verification.md`. Its generated report
  correctly retains null human KPIs and pending gates; no family rows were fabricated.

### September 7 microphone recovery and layout re-verification

- Three browser regressions reproduced before repair: a disconnected device sent no
  server pause, a suspended audio context still claimed to listen, and quiet input
  offered no voluntary recovery path while showing “Speak louder!” during pauses.
- Pending permission is now cancelable. Late grants are released even after another
  reading starts. Acquired-but-stalled audio initialization has an eight-second bound;
  a pending browser permission prompt has no forced deadline and can be canceled.
- Track end/mute and non-running audio-context transitions stop local capture and
  send the reading server its existing stop signal. The displayed word is preserved;
  a new reading start remains explicit. No PCM encoding, noise-gate/buffering policy,
  scoring algorithm or model configuration was changed by this repair.
- Quiet-input feedback waits eight seconds without detectable input and is suspended
  during tutor playback/realtime coaching. It offers an optional local-only check,
  not a reading judgment. Opening the check pauses reading; closing it stops the check
  stream and restores Start Reading focus. A native dialog supports Escape and stays
  within a 320px-wide viewport. The check sends no audio chunks to the reading server.
- Final client run: **76 unit tests**, **18 browser tests**, TypeScript and production
  build passed. All four completed-page tests also passed against the actual existing
  local dog-and-cat clip. Desktop, tablet and phone screenshots were visually inspected;
  the video remains contained and the completed page no longer has the reading dock.
- Four selected real browser/API/SQLite journeys passed: acknowledged/lost-ACK worker
  restart, optional settings microphone cleanup, and parent/practice persistence.
  The full older journey suite is still not declared green because of the unresolved
  shared-file Help/Next word removal. Those tests were not weakened.
- Backend verification: **556 passed, 4 opt-in skipped**, Ruff clean. Existing bundle
  size and dependency-deprecation warnings remain. Physical devices, educator review,
  authorized provider runs and family/real delayed-learning evidence remain pending.
  Evidence: `tmp/reading-experience/microphone-review/verification.md`.

### September 7 school-sync and account-isolation verification

- Added a real browser/API/SQLite 20-word import → abrupt worker restart → next saved
  plan regression. Every report/context/date survives exactly; the dashboard still has
  zero finished readings and independent observations, no attempts before story
  creation, and no practice entries. Imported cat/sat are familiar; only mat is new.
  School/dinosaur remain familiar exceptions without promoting the selected skill.
- Added same-browser A → B → A sign-in and reload coverage. B sees only B's known words,
  cannot fetch A's private story (404), has no inherited activity, and cannot start that
  story. A resumes the same attempt, sequence and word with one manual observation.
- Strengthened the existing new-family journey to actually start and stop native
  synthetic-input capture, verify track cleanup and an acknowledged started attempt;
  simply showing an enabled Start Reading button was insufficient start evidence.
- The account-isolation screenshot exposed a display defect: an unavailable story
  claimed to be Connecting above an empty notebook. It now shows Story unavailable
  and an actionable placeholder. The missing-story browser check verifies this state
  and the absence of unrelated reading text. The phone screenshot was inspected.
- Seven distinct selected isolated journeys passed across scoped runs. The new
  restart test initially needed two locator corrections to match the existing UI;
  those failures were not app data failures and were retained in the evidence folder.
  Final frontend: 76 unit tests, all 18 browser tests, application and journey TypeScript,
  and production build passed. The selected backend API/auth/model suite passed 68
  tests; repository Ruff passed. The earlier full backend result remains 556/4 opt-in.
- Visible Help/Next word controls still require the user's answer about the separate
  shared-file removal. Remaining work includes tutor playback lifecycle coverage,
  physical devices and the educator/provider/family evidence gates. No live provider,
  scoring, production deployment or real family-data change was made here.
  Evidence: `tmp/reading-experience/school-sync-review/verification.md`.

### September 7 Regular-tutor playback verification

- Reproduced and fixed a native-browser failure where a broken clip emitted both an
  error event and a rejected play promise. Both advanced the queue, overlapping the
  following clips and leaving one outside Stop Reading's ownership. Each clip now
  settles once; stop/replay/exit detach callbacks and release its media source.
- Reproduced and fixed a correct-word interruption that stopped audio but left the
  client reporting tutor playback as active. End notification is now owned, balanced,
  and sent on cancellation as well as normal completion. Callback changes do not
  interrupt a clip or reuse an obsolete callback. Scoring and model code are unchanged.
- Added seven meaningful hook regressions and six native-media browser checks.
  Verified stop/restart, ignored delayed messages, failed clips, replay, connection loss,
  leaving and selecting another story, and correct-word interruption. Existing socket
  guards already rejected tutor messages after pausing; they were preserved.
- Final verification: **83 client unit tests, all 24 browser tests, 31 focused backend
  tests**, application/browser-test TypeScript, formatting and production build passed.
  Four additional completion tests passed with the actual existing Dog and Cat video;
  desktop and phone screenshots were inspected. The video remains fully contained.
- These are local synthetic-input checks, not physical-device, live-model or family
  evidence. The full older journey suite is still not declared green; the separate
  visible Help/Next word removal remains unresolved. No deployment or provider calls.
  Evidence: `tmp/reading-experience/tutor-audio-review/verification.md`.

### September 8 completion-view design review

- Used design-runbook and oil-motion to redesign the finished reading as a warm,
  child-first endpaper. Removed duplicate play controls, redundant media instructions,
  the timed congratulations popup, heavy framing, and closed-by-default story/parent
  content. Phones have direct parent navigation and an initially reachable reread action.
- Added a short, cancellable completion entrance with reduced-motion support and no
  automatic video playback. Native video controls remain available after explicit play;
  original media is not cropped. Parent observations retain their original provenance.
- Four fresh-context screenshot critiques scored 6, 7, 8 and 8/10. The final plateau
  and remaining mobile/artwork tradeoffs are documented, not called perfect.
- Fixed an observed render-blocking external-font timeout by serving the existing
  font families locally, including their licenses and an external-font failure test.
- Verification: **83 unit tests, 29 browser tests, nine actual-video completion checks,
  two targeted browser/API/SQLite journeys**, TypeScript, formatting and production
  build pass. Existing dependency/chunk warnings and physical-device/family gates remain.
  No deployment, scoring, model, or real-family-data changes. Evidence and reproduction:
  `client/motion/reading-finale/qa/review.md`.

## Done when

All five phases and their gates are evidenced: dependable journeys, durable state,
respected school/home learning, truthful progress, reviewed skill-aware stories,
practice/comprehension continuity, and complete practical validation. Unrun gates stay
pending. No model swap, scoring rewrite, new deployment, or silent scope reduction.
