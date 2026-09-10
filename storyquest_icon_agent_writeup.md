# StoryQuest Icon System Writeup for Codex Agent

This document explains how to source and implement the nice, relevant icons for the StoryQuest homepage redesign using the existing frontend stack:

- React 18
- TypeScript
- Vite
- React Router
- CSS files, mainly `client/src/styles/global.css` plus page/component CSS

The goal is to make the StoryQuest UI feel magical and kid-friendly while keeping the icons crisp, scalable, accessible, and maintainable.

---

## 1. Core recommendation

Use an SVG React icon library for functional UI icons, and use generated image assets only for illustrated artwork.

### Use generated image assets for:

- Hero artwork
- Story thumbnails
- Demo story thumbnails
- Athena avatar
- Bottom-right decorative book/lantern/crystal vignette
- Potentially the logo mark, if using a painterly illustrated brand mark

### Use SVG icons for:

- Home
- My Journey
- Word Library
- Progress
- Reading points
- Settings
- Dropdown arrows
- Card arrows
- Calendar/date markers
- Status chips
- Quick action icons
- Wand/sparkle CTA icon
- Shield/achievement/goal icons

Do **not** crop small icons out of the AI mockup image. They will be blurry, inconsistent, difficult to resize, and hard to maintain.

---

## 2. Preferred icon library

Use `lucide-react` as the primary icon source.

Reasons:

- It provides React components for SVG icons.
- It works well with TypeScript.
- Icons are lightweight and tree-shakable when imported individually.
- Icons can be customized with `size`, `color`, `strokeWidth`, and normal SVG props.
- The visual style is clean, rounded, and friendly enough for the StoryQuest dashboard.
- The license is permissive enough for app/product usage, but keep the license notice in the project.

Official docs:

- Lucide React docs: https://lucide.dev/guide/react
- Lucide license: https://lucide.dev/license

### Installation

First inspect the project package manager:

- If `package-lock.json` exists, use npm.
- If `pnpm-lock.yaml` exists, use pnpm.
- If `yarn.lock` exists, use yarn.

Then install only if `lucide-react` is not already present in `package.json`:

```bash
npm install lucide-react
```

or:

```bash
pnpm add lucide-react
```

or:

```bash
yarn add lucide-react
```

---

## 3. Fallback icon library

If the team does not want to add `lucide-react`, use Heroicons as the fallback.

Official docs:

- Heroicons: https://heroicons.com/

Heroicons is clean and production-ready, but the StoryQuest design benefits from Lucide because Lucide has a broader set of playful icons like `WandSparkles`, `Sparkles`, `BookOpen`, `ScrollText`, `ShieldCheck`, `Trophy`, and similar fantasy-compatible choices.

---

## 4. Important implementation rule

Import icons individually. Do **not** import the entire library.

Good:

```tsx
import {
  BookOpen,
  CalendarDays,
  CheckCircle,
  ChevronDown,
  ChevronRight,
  CircleArrowRight,
  Clock3,
  House,
  Map,
  Settings,
  ShieldCheck,
  Sparkles,
  Star,
  Target,
  Trophy,
  UserPlus,
  WandSparkles,
} from 'lucide-react';
```

Avoid:

```tsx
import * as Icons from 'lucide-react';
```

The first approach keeps bundle size lower and makes it obvious which icons are actually used.

---

## 5. StoryQuest icon style guide

The reference image uses icons that feel:

- Rounded
- Simple
- Slightly magical
- Clear at small sizes
- Consistent across the dashboard
- Mostly line-based, with occasional filled or badge-like backgrounds

### Recommended default icon settings

Use these defaults for Lucide icons:

```tsx
size={20}
strokeWidth={2.25}
absoluteStrokeWidth={true}
```

For larger feature icons inside cards:

```tsx
size={24}
strokeWidth={2.25}
absoluteStrokeWidth={true}
```

For tiny metadata icons, such as calendar and clock:

```tsx
size={14}
strokeWidth={2}
absoluteStrokeWidth={true}
```

### Icon colors

Add these or similar design tokens in `client/src/styles/global.css`:

```css
:root {
  --sq-icon-purple: #5b35d5;
  --sq-icon-purple-dark: #2d145f;
  --sq-icon-teal: #147f84;
  --sq-icon-teal-dark: #0f5f66;
  --sq-icon-gold: #f4a62a;
  --sq-icon-gold-dark: #bf6f10;
  --sq-icon-mint: #0f9f78;
  --sq-icon-blue: #3368d8;
  --sq-icon-pink: #e95f9e;
  --sq-icon-muted: #8b91a8;
}
```

Use `currentColor` for icons wherever possible so the icon inherits from the parent class:

```tsx
<BookOpen className="sq-icon" />
```

```css
.sq-icon {
  color: var(--sq-icon-purple);
}
```

Do not hard-code a different hex color into every icon component unless necessary.

---

## 6. Homepage icon mapping

Use the following icons for the StoryQuest homepage.

### Header navigation

| UI item | Icon | Library | Notes |
|---|---|---|---|
| Home | `House` | Lucide | Use in active nav pill. |
| My Journey | `Map` or `Route` | Lucide | `Map` is closer to a quest/journey feel. |
| Word Library | `BookOpen` | Lucide | Use consistently across nav, quick action, and mastered words. |
| Progress | `Star` | Lucide | Use gold color. |
| Reading Points | `Star` | Lucide | Use inside a small gold/cream point badge. |
| Account dropdown | `ChevronDown` | Lucide | Place beside username. |
| Settings button | `Settings` | Lucide | Icon-only button requires `aria-label="Settings"`. |

### Hero section

| UI item | Icon | Library | Notes |
|---|---|---|---|
| Generate New Story CTA | `WandSparkles` | Lucide | Use white icon on purple button. |
| Small magical accent | `Sparkles` | Lucide | Decorative only; `aria-hidden="true"`. |

### Mastered Words card

| UI item | Icon | Library | Notes |
|---|---|---|---|
| Mastered words badge | custom shield-star composite | Inline SVG or Lucide combo | The reference shows a shield with a star. Build custom SVG or use `ShieldCheck` plus a star background. |
| Manage Mastered Words | `BookOpen` | Lucide | Use teal. |
| Button arrow | `ChevronRight` | Lucide | Use teal/dark teal. |

### Your Stories section

| UI item | Icon | Library | Notes |
|---|---|---|---|
| Section decoration | `Sparkles` or tiny leaf flourish | Lucide or CSS | Decorative. Keep subtle. |
| Date | `CalendarDays` | Lucide | Small muted icon. |
| In Progress status | `Clock3` | Lucide | Orange/gold chip. |
| Completed status | `CheckCircle` | Lucide | Green chip. |
| Draft status | `PencilLine` or `FileText` | Lucide | Blue chip. |
| Card action | `ArrowRight` or `CircleArrowRight` | Lucide | Reference uses circular arrow button. |
| Carousel next | `ChevronRight` | Lucide | White circular floating button. |

### Quick Actions column

| UI item | Icon | Library | Notes |
|---|---|---|---|
| Word Library | `BookOpen` | Lucide | Purple tile. |
| Reading Goals | `Target` or `Star` | Lucide | Gold tile. `Target` is clearer for goals; `Star` matches reference more closely. |
| Achievements | `Trophy` or `ShieldCheck` | Lucide | Green tile. Use `ShieldCheck` if matching the reference badge. |
| Invite a Friend | `UserPlus` | Lucide | Pink tile. |
| Tile arrow | `ChevronRight` | Lucide | Match tile tone. |

### Demo Stories section

| UI item | Icon | Library | Notes |
|---|---|---|---|
| Section icon | `WandSparkles` | Lucide | Small gold/purple. |
| Read time | `Clock3` | Lucide | Small muted icon. |
| Launch/open story | `ArrowRight` | Lucide | Circular button. |
| More demos link | `ChevronRight` | Lucide | Purple. |

---

## 7. Custom shield-star icon

The shield icon in the reference has a more illustrated look than a normal line icon. There are two acceptable options.

### Option A: Use Lucide only

Use `ShieldCheck` or `Shield` in a soft rounded square.

```tsx
<div className="sq-icon-tile sq-icon-tile--mint">
  <ShieldCheck size={26} strokeWidth={2.25} absoluteStrokeWidth aria-hidden="true" />
</div>
```

This is simplest and good enough for production.

### Option B: Create a custom inline SVG

If matching the reference more closely, create a custom `ShieldStarIcon.tsx` component.

File:

```txt
client/src/components/icons/ShieldStarIcon.tsx
```

Example structure:

```tsx
import type { SVGProps } from 'react';

export function ShieldStarIcon(props: SVGProps<SVGSVGElement>) {
  return (
    <svg
      viewBox="0 0 64 64"
      role="img"
      aria-hidden="true"
      focusable="false"
      {...props}
    >
      <defs>
        <linearGradient id="sq-shield" x1="12" y1="8" x2="52" y2="58" gradientUnits="userSpaceOnUse">
          <stop stopColor="#62d6c3" />
          <stop offset="1" stopColor="#147f84" />
        </linearGradient>
        <linearGradient id="sq-star" x1="22" y1="18" x2="44" y2="45" gradientUnits="userSpaceOnUse">
          <stop stopColor="#ffd879" />
          <stop offset="1" stopColor="#f4a62a" />
        </linearGradient>
      </defs>
      <path
        d="M32 6 52 14v15c0 13.5-8.1 23.6-20 29C20.1 53.6 12 43.5 12 29V14L32 6Z"
        fill="url(#sq-shield)"
        stroke="#8c5a18"
        strokeWidth="3"
        strokeLinejoin="round"
      />
      <path
        d="m32 17 4.2 8.5 9.4 1.4-6.8 6.6 1.6 9.3L32 38.4l-8.4 4.4 1.6-9.3-6.8-6.6 9.4-1.4L32 17Z"
        fill="url(#sq-star)"
        stroke="#fff3bf"
        strokeWidth="2"
        strokeLinejoin="round"
      />
    </svg>
  );
}
```

Important: avoid repeating the same gradient IDs if this component is rendered many times on one page. Either use unique IDs with React `useId`, or avoid gradients and use flat colors.

---

## 8. Suggested component architecture

Create a small icon wrapper so the app has one place to control icon defaults.

Recommended file:

```txt
client/src/components/icons/StoryQuestIcon.tsx
```

Example:

```tsx
import type { LucideIcon, LucideProps } from 'lucide-react';
import {
  ArrowRight,
  BookOpen,
  CalendarDays,
  CheckCircle,
  ChevronDown,
  ChevronRight,
  CircleArrowRight,
  Clock3,
  FileText,
  House,
  Map,
  PencilLine,
  Settings,
  ShieldCheck,
  Sparkles,
  Star,
  Target,
  Trophy,
  UserPlus,
  WandSparkles,
} from 'lucide-react';

const icons = {
  arrowRight: ArrowRight,
  bookOpen: BookOpen,
  calendarDays: CalendarDays,
  checkCircle: CheckCircle,
  chevronDown: ChevronDown,
  chevronRight: ChevronRight,
  circleArrowRight: CircleArrowRight,
  clock: Clock3,
  draft: PencilLine,
  fileText: FileText,
  home: House,
  journey: Map,
  settings: Settings,
  shield: ShieldCheck,
  sparkles: Sparkles,
  star: Star,
  target: Target,
  trophy: Trophy,
  userPlus: UserPlus,
  wand: WandSparkles,
} satisfies Record<string, LucideIcon>;

export type StoryQuestIconName = keyof typeof icons;

type StoryQuestIconProps = LucideProps & {
  name: StoryQuestIconName;
  decorative?: boolean;
};

export function StoryQuestIcon({
  name,
  decorative = true,
  size = 20,
  strokeWidth = 2.25,
  absoluteStrokeWidth = true,
  ...props
}: StoryQuestIconProps) {
  const Icon = icons[name];

  return (
    <Icon
      size={size}
      strokeWidth={strokeWidth}
      absoluteStrokeWidth={absoluteStrokeWidth}
      aria-hidden={decorative ? 'true' : undefined}
      focusable="false"
      {...props}
    />
  );
}
```

Usage:

```tsx
<StoryQuestIcon name="wand" className="home-hero__cta-icon" />
```

For an icon-only button:

```tsx
<button className="topbar__settings" type="button" aria-label="Settings">
  <StoryQuestIcon name="settings" />
</button>
```

For icons next to visible text, the icon can be decorative because the text gives the accessible name:

```tsx
<a className="topbar__nav-link" href="/word-library">
  <StoryQuestIcon name="bookOpen" />
  <span>Word Library</span>
</a>
```

---

## 9. CSS patterns for icon tiles

Use CSS to create the beautiful colored icon tiles seen in the reference.

```css
.sq-icon-tile {
  width: 48px;
  height: 48px;
  display: inline-grid;
  place-items: center;
  flex: 0 0 auto;
  border-radius: 16px;
  border: 1px solid rgba(68, 43, 118, 0.08);
  box-shadow: 0 8px 18px rgba(54, 36, 102, 0.08);
}

.sq-icon-tile--purple {
  color: #5b35d5;
  background: linear-gradient(180deg, #f3ecff 0%, #eadfff 100%);
}

.sq-icon-tile--gold {
  color: #bf6f10;
  background: linear-gradient(180deg, #fff4ce 0%, #ffe6a6 100%);
}

.sq-icon-tile--mint {
  color: #147f84;
  background: linear-gradient(180deg, #e5fbf3 0%, #d5f3ea 100%);
}

.sq-icon-tile--pink {
  color: #c6427b;
  background: linear-gradient(180deg, #ffe8f3 0%, #ffd5e9 100%);
}
```

Example Quick Action markup:

```tsx
<button className="quick-action-card" type="button">
  <span className="sq-icon-tile sq-icon-tile--purple">
    <StoryQuestIcon name="bookOpen" size={24} />
  </span>
  <span className="quick-action-card__copy">
    <span className="quick-action-card__title">Word Library</span>
    <span className="quick-action-card__subtitle">Explore new words</span>
  </span>
  <StoryQuestIcon name="chevronRight" className="quick-action-card__arrow" />
</button>
```

---

## 10. Status chip icon CSS

The story cards need small status chips.

```css
.story-status {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  width: fit-content;
  border-radius: 999px;
  padding: 0.25rem 0.6rem;
  font-size: 0.78rem;
  font-weight: 700;
  line-height: 1;
}

.story-status--progress {
  color: #a95008;
  background: #fff0c8;
}

.story-status--complete {
  color: #08734f;
  background: #dcf8ea;
}

.story-status--draft {
  color: #235ab7;
  background: #e4eeff;
}
```

Example:

```tsx
<span className="story-status story-status--progress">
  <StoryQuestIcon name="clock" size={14} strokeWidth={2} />
  In Progress
</span>
```

---

## 11. Accessibility requirements

The agent must implement icons accessibly.

### Decorative icons

Most icons next to visible text should be decorative:

```tsx
<StoryQuestIcon name="star" aria-hidden="true" />
```

The wrapper already sets `aria-hidden="true"` by default.

### Icon-only buttons

Buttons that contain only an icon must have an accessible label:

```tsx
<button type="button" aria-label="Open settings">
  <StoryQuestIcon name="settings" />
</button>
```

### Do not rely on icons alone for meaning

For statuses, include text:

Good:

```tsx
<span>
  <StoryQuestIcon name="checkCircle" />
  Completed
</span>
```

Bad:

```tsx
<StoryQuestIcon name="checkCircle" />
```

---

## 12. What not to do

The agent should avoid these mistakes:

1. Do not crop icons from the AI-generated screenshot.
2. Do not generate separate raster images for every tiny UI icon.
3. Do not mix three or four icon libraries on the same page.
4. Do not import the entire icon library.
5. Do not use emoji as permanent production icons.
6. Do not use filled cartoon icons for functional controls unless they are custom-designed and consistent.
7. Do not hard-code inline styles for each icon.
8. Do not make icons the only indicator of status or action.
9. Do not use the illustrated logo as a substitute for all UI icons.
10. Do not use low-resolution PNG icons for navigation or controls.

---

## 13. Agent implementation checklist

The agent should do the following:

1. Inspect `package.json` to see if `lucide-react` is installed.
2. Install `lucide-react` if missing.
3. Add or update a reusable icon wrapper component:
   - `client/src/components/icons/StoryQuestIcon.tsx`
4. Add optional custom icon component:
   - `client/src/components/icons/ShieldStarIcon.tsx`
5. Add icon color/tile CSS tokens to:
   - `client/src/styles/global.css`
6. Use icons in the homepage components:
   - Header nav
   - Hero CTA
   - Mastered words card
   - Story cards
   - Quick actions
   - Demo stories
7. Confirm icon-only buttons have `aria-label`.
8. Confirm decorative icons have `aria-hidden="true"`.
9. Confirm all icons inherit color from CSS through `currentColor`.
10. Confirm no screenshot-cropped icons are used.
11. Confirm only individually imported icons are used.
12. Add license acknowledgement if the project has a third-party notices file.

---

## 14. Recommended file structure

```txt
client/src/
  assets/
    storyquest/
      hero-reading-nook.webp
      reading-nook-corner-books.webp
      logo-storyquest.svg
      story-big-dog-cat.webp
      story-hidden-river.webp
      story-whispering-treehouse.webp
      demo-flopsy-garden.webp
      demo-river-sparkles.webp
      demo-little-dragon.webp
      avatar-athena.webp
  components/
    icons/
      StoryQuestIcon.tsx
      ShieldStarIcon.tsx
    storyquest/
      QuickActionCard.tsx
      StoryCard.tsx
      StatusChip.tsx
  pages/
    HomePage.tsx
  styles/
    global.css
    home.css
```

---

## 15. Final icon selection table

Use this as the source of truth for the homepage.

| Purpose | Icon name | Tone |
|---|---|---|
| Home nav | `House` | teal |
| My Journey nav | `Map` | purple |
| Word Library nav | `BookOpen` | purple |
| Progress nav | `Star` | gold |
| Reading Points | `Star` | gold |
| Settings | `Settings` | dark purple |
| Account dropdown | `ChevronDown` | dark purple |
| Generate New Story | `WandSparkles` | white |
| Decorative magic | `Sparkles` | gold/purple |
| Mastered Words icon | custom `ShieldStarIcon` or `ShieldCheck` | teal/gold |
| Manage Mastered Words | `BookOpen` | teal |
| Story date | `CalendarDays` | muted blue-gray |
| In Progress | `Clock3` | orange/gold |
| Completed | `CheckCircle` | green |
| Draft | `PencilLine` | blue |
| Story card open | `ArrowRight` or `CircleArrowRight` | purple |
| Quick action: Word Library | `BookOpen` | purple |
| Quick action: Reading Goals | `Target` or `Star` | gold |
| Quick action: Achievements | `Trophy` or `ShieldCheck` | green |
| Quick action: Invite Friend | `UserPlus` | pink |
| Demo read time | `Clock3` | muted blue-gray |
| More links | `ChevronRight` | purple |

---

## 16. Acceptance criteria

The icon work is complete when:

- The homepage visually matches the StoryQuest reference closely.
- Icons are crisp on high-DPI screens.
- All functional icons are SVG, not cropped raster screenshots.
- The icon set feels consistent across the page.
- The UI uses one primary icon library.
- Icon colors are controlled by CSS tokens/classes.
- Icon-only controls are accessible.
- The final build does not include unnecessary icon-library bloat.
- The icons support the magical/kid-friendly brand without sacrificing clarity.
