# StoryQuest Home Redesign Phase Plan

## Phase 1: Structure + Data Mapping

Status: implemented.

Goal: replace the basic home page with a production dashboard while preserving
the existing generate, read, manage-words, and logout flows.

- Keep `HomePage` as the existing `/home` route target.
- Fetch existing user stories and known-word count.
- Fall back to reference-style sample cards only when real data is unavailable.
- Add small typed view models for story cards, demo cards, and quick actions.

Validation:
- Existing buttons still call the existing handlers/routes.
- TypeScript build succeeds.

## Phase 2: StoryQuest Visual System

Status: implemented.

Goal: match the attached magical dashboard reference with scoped CSS.

- Add a dedicated `storyquest-home.css` stylesheet.
- Build a warm cream shell, storybook header/nav, full-width hero, mastered words card,
  story cards, quick actions, and demo story strip.
- Use supplied StoryQuest artwork for the hero header and corner library nook while
  preserving interactive overlays and local CSS thumbnails for story cards.
- Keep desktop layout close to the `1448 x 1086` reference and provide responsive breakpoints.

Validation:
- Playwright screenshot at `1448 x 1086` visually matches the reference layout and mood.
- Mobile/tablet widths remain usable without overflow.

## Phase 3: Visual Validation + Polish

Status: implemented.

Goal: use browser screenshots to tune spacing, hierarchy, and visual similarity.

- Run the frontend locally.
- Capture screenshots with Playwright at the reference viewport.
- Inspect screenshot output for layout, colors, card proportions, and section placement.
- Adjust CSS until the output is close to the supplied reference.

Validation:
- `npm run build` passes.
- Final screenshot is saved for review under `/tmp/storyquest-home-final.png`.
