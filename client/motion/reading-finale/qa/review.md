# Completion-view design review — 2026-09-08

## Brief and scope

A restrained illustrated storybook endpaper. The child should recognize the ending,
see the entire animation, and choose between watching and rereading. A parent should
find actual observations without confusing manually finishing with independent reading.
The user's explicit requirement to keep the story and parent sections open takes
precedence over a critic's suggestion to collapse the story on mobile.

This is local UI work. No deployment, provider calls, scoring changes, new story-media
generation, or real child recordings were needed. Existing API data and parent-report
provenance are preserved. The saved-place and parent-practice journeys use isolated
SQLite storage and synthetic microphone input.

## Independent critique loop

Four fresh-context agents inspected only screenshots at 1440×900, 390×844 and 320×640.
Each received the same aesthetic/user-goal brief and critic questions. They were not
given code, earlier scores, implementation rationale, or a target score. These are AI
design critiques, not family usability studies. Main-agent browser inspection also
covered 1024×768, playback, failure, parent navigation, and recorded entrance frames.

| Round | Score | Key finding and response |
| --- | --- | --- |
| 1 | 6/10 | The next-story CTA dominated; parent material preceded the child's text; native controls covered the still. Reduced navigation emphasis, restored child-first order, introduced mutually exclusive ready/native play controls. |
| 2 | 7/10 | The phone watch pill obscured the characters; the next-story link occupied an empty strip; framing mixed visual materials. Used a compact corner control on phones, grouped follow-up actions with the story, simplified the frame and warm paper. |
| 3 | 8/10 | Reread was too far down on phones, the parent divider was tall, and saved status displaced the meaningful observation. Moved reread alongside the story heading, fitted the divider to its content, led with manual-evidence meaning. |
| 4 | 8/10 | Remaining gaps are open-story scroll length, the icon-only mobile watch invitation, dense parent context, and existing illustration/matte styling. Stopped at the honest plateau; did not hide the story, crop arbitrary media, or claim a perfect result. |

Final critic's closing assessment: restrained typography and color, useful mobile
parent access, truthful manual-progress explanation; the illustration still has a
generic polished-animation style. The design is materially improved, not fully bespoke.

## Objective checks

- Exactly one visible play interface: watch/replay invitation while resting, native
  controls while active or paused. Play, keyboard pause/resume, end, replay, fullscreen,
  navigation cleanup, hidden-document pause, and no automatic return playback pass.
- Full 16:9 media containment and no horizontal overflow at 1440, 1024, 390 and 320px.
  Actual Dog and Cat footage was inspected, not only a placeholder.
- Read-the-story heading and reread control are initially reachable on narrow phones.
  Desktop exposes both content sections in the initial viewport. Phone parent access
  is one top-level anchor to an already open section; the entire long story is not
  forced into the first phone viewport or collapsed into a disclosure.
- An acknowledged final word releases native synthetic microphone tracks, removes
  the old reading dock, focuses the ending, resets page scroll, and reveals a paused
  film. The normal and reduced-motion variants are browser tested and recorded.
- Entrance animation reaches its final opaque/untransformed layout and is canceled
  on unmount. Restored completed stories do not intentionally replay the entrance.
- Artwork failure leaves the story available and offers a working retry.
- Parent reports persist through reload; rereading creates a new attempt without
  changing known words or counting the old completion twice.

## Verification results

- 83/83 client unit tests pass.
- 29/29 browser tests pass, including nine completion-view checks.
- 9/9 completion checks also pass against the actual existing local video.
- Two targeted real browser/API/SQLite journeys pass: durable completion/reread and
  parent discussion/practice/outside-learning knowledge persistence.
- Application and touched-browser/journey TypeScript checks pass; production build
  passes; focused formatting and repository diff whitespace checks pass.
- Oil-motion strict delivery budget passes for the inspected 1280×720, 96-frame pilot
  at a maximum 640×360 CSS video size and DPR 2. No frame atlas is generated.

Failures were investigated, not suppressed: an outdated unit-test popup assertion
was updated to check focus on the new ending; browser callbacks received explicit
video types. The animation-settle assertion was corrected to recognize StrictMode's
already-canceled animation handles instead of awaiting their renewed pending promises.
One navigation timeout was traced to a pending Google Fonts stylesheet
before DOMContentLoaded. Fonts now ship locally with licenses; a browser regression
blocks Google font hosts and asserts no request to them and loaded Fredoka/Poppins.

## Evidence and reproduction

Evidence root: `tmp/reading-experience/finale-design/`.

- `before/`: reproduced old completion view.
- `round-1/` through `round-4/`: screenshot iterations; round 4 is the reviewed result.
- `final-browser/`: complete browser regression run with portable synthetic video.
- `final-journey/`: actual isolated backend/database journeys.
- `final-media/`: all nine actual-video checks, including the recorded completion
  entrance with and without reduced motion. Earlier failed attempts remain available.

From `client/`:

```sh
npm run test:unit
npm run test:browser -- --workers=1
READING_LAYOUT_REAL_MEDIA=1 npm run test:browser -- tests/browser/reading-completion.spec.ts --workers=1
npm run test:journey -- tests/journey/reading-progress.spec.ts --grep 'real reading saves|optional practice and parent discussion'
npm run build
```

Pilot audit from repository root:

```sh
node client/motion/reading-finale/source/inspect-media.mjs server/data/animations/5_page_1.mp4
```

Strict budget from `server/`:

```sh
uv run python ../.codex/skills/oil-motion/scripts/motion_budget.py --frames 96 --display 640x360 --dpr 2 --source 1280x720 --driver state --time-control autonomous --parameter-space linear --access sequential --background-owner video --report ../client/motion/reading-finale/build/motion-budget.json --strict --json
```

## Remaining limits

- The original clip contains 10px black side mattes in its encoded pixels. FFmpeg
  crop detection consistently reports `1260:720:10:0` across the 96-frame video.
  The UI preserves the whole video; it does not apply a story-specific crop to every clip.
- Physical Safari/iOS/Android media-control and child/parent usability checks remain
  pending. Emulated phone viewports do not establish physical-device behavior.
- Existing production chunk-size warning (~995kB entry chunk), old Google SDK warning
  in the isolated backend, and npm's five existing dependency advisories remain.
  The advisories concern esbuild, Vite, fast-uri, nanoid, and qs, not the added font
  packages. No unrelated forced dependency upgrade was performed.
- The broader research/educator/family-evidence plan is not completed by this UI work.
