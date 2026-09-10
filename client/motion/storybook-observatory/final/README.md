# Selected StoryQuest focal-art pilot

The production assets have one public source of truth:

- `/storyquest/brand-v2/storyquest-emblem-v2.png` — 384 × 384, rendered at 92 px.
- `/storyquest/brand-v2/athena-avatar-v2.png` — 256 × 256, rendered at 70 px desktop and 54 px mobile.
- `/storyquest/brand-v2/mastery-relic-v2.png` — 384 × 384, rendered at 112 px.

Full-resolution alpha masters remain under `source/generated/`. Runtime integration and static fallback behavior live in `client/src/pages/HomePage.tsx` and `client/src/styles/storyquest-home.css`. With motion reduced or unavailable, all three artifacts remain visible and retain the same information hierarchy.
