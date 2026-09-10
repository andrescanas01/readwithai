# Codex Implementation Brief — StoryQuest Home Page Redesign

## Goal

Replace the current basic kid-reading-app home page with the **StoryQuest magical adventure dashboard** shown in the attached reference image. The page should feel fantastical and kid-friendly while still being efficient, readable, and usable as a real production dashboard.

**Reference image to give Codex with this brief:** `storyquest_home_reference.png`

Build the UI as real React components. Do **not** set the full screenshot as a static page background. The screenshot is the visual target for layout, hierarchy, colors, spacing, copy, and mood.

---

## Existing frontend stack

Use the app’s existing stack and conventions:

- React 18
- TypeScript
- Vite
- React Router
- CSS files, mainly `client/src/styles/global.css` plus page/component CSS
- Web Audio API exists elsewhere for microphone capture and tutor audio playback
- OpenAI Agents SDK dependency exists for scaffolded client-side realtime path
- Supabase JS dependency is installed, but the app currently uses backend/local auth flow for most user operations

Do **not** add Tailwind, MUI, Chakra, Framer Motion, icon packages, or other new UI dependencies unless the project already uses them.

---

## Non-negotiable implementation constraints

1. **Preserve existing app behavior.**  
   The current home page already has working actions for generating stories, managing mastered words, opening stories, settings/account access, and sign out. Keep those routes/click handlers intact. Replace the UI, not the product flow.

2. **Do not touch tutor/audio/realtime code.**  
   This is a home/dashboard redesign only. Leave Web Audio, AI tutor, OpenAI Agents SDK, and reading-session flows unchanged unless routing requires a normal link.

3. **Use TypeScript React components and CSS.**  
   Prefer a dedicated stylesheet such as `client/src/styles/storyquest-home.css` or a nearby page CSS file, imported by the home page component.

4. **Use existing auth/user data when available.**  
   The screenshot says `Athena`, but the implemented page should use the current user’s display name when available. Fallback to `Athena` or `Reader`.

5. **Use existing story/mastered-word data when available.**  
   Render the user’s real stories if the current home page already fetches them. If the current page uses local/mock data, preserve that data source and restyle it. The screenshot’s sample cards are acceptable fallbacks.

6. **Make it responsive, but optimize first for desktop.**  
   The reference target is a desktop web app at about `1448 × 1086`.

---

## Visual target summary

The target is a warm, magical storybook dashboard called **StoryQuest**. The design uses:

- Warm cream background
- Soft rounded cards
- Deep storybook purple text
- Teal/mint secondary accents
- Gold star accents
- Magical fantasy illustrations: lanterns, books, castle, glowing reading nook, cat, stars
- A strong purple “Generate New Story” CTA
- A visible “Mastered Words” progress card
- Real dashboard sections for stories, demo stories, and quick actions

The page should look premium and whimsical, but not cluttered.

---

## Exact visible page content

### Header / top navigation

Left logo block:

- Illustrated logo mark: open book/castle/star motif. Use an inline SVG or simple CSS/SVG approximation if no asset exists.
- App name: `StoryQuest`
- Subtitle: `AI Reading Tutor`

Top nav items, left to right:

- `Home` — active, rounded pale pill, small home icon
- `My Journey` — small book/map icon
- `Word Library` — small book icon
- `Progress` — small star icon

Right side:

- Reading points pill: star icon, `245`, small label `Reading Points`
- Vertical divider
- Circular avatar illustration or fallback initials/avatar
- User name, e.g. `Athena`, with down chevron
- Gear/settings icon button

Behavior:

- `Home` links to current home route.
- `My Journey` should link to the existing stories/journey/library route if present.
- `Word Library` should link to the existing mastered-words/word-library route.
- `Progress` should link to an existing progress route if present; otherwise render it as a non-breaking placeholder button.
- User/avatar menu can reuse the current account/settings/sign-out behavior if it exists.
- Gear button should go to existing settings/account page.

---

## Main layout

Use a centered shell with generous margins.

Desktop target:

```txt
Page background: warm cream
Outer shell padding: 32px 38px 28px
Header height: ~82px
Hero: full width, ~325px high, rounded 28px
Below hero: two-column content grid
  Left/main: Your Stories + Demo Stories
  Right/aside: Quick Actions
```

Recommended CSS structure:

```tsx
<main className="storyquest-home">
  <div className="storyquest-shell">
    <HeaderNav />
    <HeroDashboard />
    <section className="storyquest-content-grid">
      <div className="storyquest-main-column">
        <YourStories />
        <DemoStories />
      </div>
      <QuickActions />
    </section>
  </div>
</main>
```

---

## Hero section

The hero is the main visual centerpiece.

### Layout

Large rounded banner spanning page width, with:

- Left side: welcome text and CTA
- Center/right: illustrated reading nook feel
- Far right inside the hero: mastered words card

### Hero copy

Headline:

```txt
Welcome, Athena! ✨
```

Subtext:

```txt
Ready for a new adventure?
Let's create a magical story together.
```

Primary CTA button:

```txt
🪄 Generate New Story
```

Button styling:

- Purple gradient background
- Gold border/glow
- Large rounded pill
- White text
- Wand/star icon on left
- Slight hover lift
- Strong focus ring

Behavior:

- Use the exact same generate-story route/click behavior from the current home page.

### Hero background/art

The reference image has a magical reading nook: tree/lanterns on the left, a child in a purple cloak reading a glowing book, a white cat, books/cup, arched window, castle in the distance.

Implementation options, in priority order:

1. If project has suitable assets, use them.
2. If the reference image or generated assets are available and permitted, crop only decorative areas into assets such as `hero-bg.png`; do not use the whole screenshot as the UI.
3. If no art assets exist, use layered CSS gradients, pseudo-elements, inline SVG icons, and simple illustrated panels. The functional layout, colors, typography, and spacing are more important than perfect painterly art.

Suggested fallback hero background:

```css
background:
  radial-gradient(circle at 68% 38%, rgba(255, 212, 126, 0.28), transparent 25%),
  radial-gradient(circle at 82% 20%, rgba(113, 73, 221, 0.42), transparent 30%),
  linear-gradient(100deg, #fff5df 0%, #f7e9d4 33%, #b89af6 58%, #143a64 100%);
```

Add decorative absolute elements:

- hanging lantern circles/lines on left
- star dots in hero sky
- castle silhouettes in the right background
- book/cat/card shapes near center

---

## Mastered Words card

Position: inside hero on the right.

Card copy:

```txt
Mastered Words
128
words mastered
Manage Mastered Words
```

Visual details:

- Cream card, rounded 26px
- Teal heading
- Small leaf flourishes around heading
- Shield/star badge icon
- Big teal number `128`
- Mint button with book icon and chevron

Behavior:

- The `Manage Mastered Words` button must use the existing manage-mastered-words route/click behavior.
- If actual mastered word count is available, render it. Otherwise fallback to `128` only for the mock/demo state.

---

## Your Stories section

Large rounded panel under hero, left side of the page.

Header:

```txt
Your Stories
View All Stories
```

Visual:

- White/cream card panel
- Rounded 24px
- Subtle border `#f0dfc8`
- Soft shadow
- Three story cards in a row on desktop
- A small circular right-chevron control near the right edge, matching screenshot

### Story card 1

Status: `In Progress`  
Title: `The Big Dog and the Cat`  
Date: `Mar 28, 2026`  
Progress text: `3/7 chapters`  
Progress bar: purple, partially filled  
Thumbnail: dog and cat in garden / sunny cottage scene

### Story card 2

Status: `Completed`  
Title: `Luna and the Hidden River`  
Date: `Mar 20, 2026`  
Progress text: `7/7 chapters`  
Progress bar: green, full  
Thumbnail: child in boat on glowing river/firefly forest

### Story card 3

Status: `Draft`  
Title: `The Whispering Treehouse`  
Date: `Mar 15, 2026`  
Progress text: `1/5 chapters`  
Progress bar: blue, partial  
Thumbnail: magical treehouse with warm lights

Behavior:

- Story cards should be clickable and route to the existing story/reading page.
- Preserve current story IDs and navigation if real data exists.
- `View All Stories` should link to the existing story list route, if present.

Fallback thumbnail strategy:

Create reusable decorative thumbnail classes if no images exist:

```tsx
<div className="story-card__thumb story-scene story-scene--dog-cat" />
<div className="story-card__thumb story-scene story-scene--river" />
<div className="story-card__thumb story-scene story-scene--treehouse" />
```

The fallback thumbnails should use gradients, pseudo-elements, and small inline emoji/SVG motifs. Avoid remote images.

---

## Quick Actions section

Right column panel titled:

```txt
Quick Actions
```

Four vertical action tiles:

1. `Word Library`  
   Subtitle: `Explore new words`  
   Icon: purple book

2. `Reading Goals`  
   Subtitle: `Set and track goals`  
   Icon: gold star

3. `Achievements`  
   Subtitle: `See your badges`  
   Icon: green shield

4. `Invite a Friend`  
   Subtitle: `Share the magic`  
   Icon: pink cute creature/avatar

Behavior:

- Use existing routes where available.
- If a route does not exist yet, use a safe placeholder button with `aria-disabled="true"` or link to the closest existing page. Do not break the app.

---

## Demo Stories section

Bottom full-width section under story cards, matching screenshot.

Header:

```txt
Demo Stories
Try these sample adventures!
More Demos
```

Cards:

### Demo 1

Title: `Flopsy’s Garden Adventure`  
Description: `A curious bunny discovers the wonder of growing things.`  
Read time: `5 min read`  
Thumbnail: bunny in garden

### Demo 2

Title: `River of Sparkles`  
Description: `Follow the shimmering river to a magical surprise.`  
Read time: `6 min read`  
Thumbnail: waterfall/river forest

### Demo 3

Title: `The Little Dragon’s Wish`  
Description: `A tiny dragon with a big dream learns the power of courage.`  
Read time: `7 min read`  
Thumbnail: small dragon

Behavior:

- If existing demo stories have IDs/routes, wire these cards to them.
- Otherwise render as presentational cards or route to the closest existing demo-story flow.

---

## Suggested file changes

Codex should inspect the codebase first and adapt names to the existing structure. Likely changes:

```txt
client/src/pages/HomePage.tsx
client/src/components/home/HeaderNav.tsx
client/src/components/home/HeroDashboard.tsx
client/src/components/home/StoryCard.tsx
client/src/components/home/DemoStoryCard.tsx
client/src/components/home/QuickActions.tsx
client/src/styles/storyquest-home.css
```

If the app already has a home/dashboard component, modify that instead of creating duplicate routes.

Import the new CSS once from the page or from `global.css`:

```ts
import '../styles/storyquest-home.css';
```

Use the correct relative path for the project structure.

---

## TypeScript data shapes

Use or adapt existing app types. If no suitable types exist, define local view models like this:

```ts
type StoryStatus = 'In Progress' | 'Completed' | 'Draft';

type HomeStoryCard = {
  id: string;
  title: string;
  dateLabel: string;
  status: StoryStatus;
  progressLabel: string;
  progressPercent: number;
  scene: 'dog-cat' | 'river' | 'treehouse';
};

type DemoStoryCard = {
  id: string;
  title: string;
  description: string;
  readTimeLabel: string;
  scene: 'bunny' | 'sparkles' | 'dragon';
};

type QuickAction = {
  label: string;
  description: string;
  icon: 'book' | 'star' | 'shield' | 'friend';
  to?: string;
  disabled?: boolean;
};
```

Do not force these types if the codebase already has better types.

---

## Example component skeleton

This is a structural guide, not mandatory exact code.

```tsx
import { Link, NavLink, useNavigate } from 'react-router-dom';
import '../styles/storyquest-home.css';

export function HomePage() {
  const navigate = useNavigate();

  // Replace these with existing app auth/story hooks or props.
  const displayName = user?.displayName || user?.username || 'Athena';
  const masteredWordsCount = masteredWords?.length ?? 128;

  const handleGenerateStory = () => {
    // Preserve current behavior from existing homepage.
    navigate(existingGenerateStoryPath);
  };

  return (
    <main className="storyquest-home">
      <div className="storyquest-shell">
        <HeaderNav displayName={displayName} />

        <section className="sq-hero" aria-labelledby="sq-hero-title">
          <div className="sq-hero__decor" aria-hidden="true" />
          <div className="sq-hero__copy">
            <h1 id="sq-hero-title">Welcome, {displayName}! <span aria-hidden="true">✨</span></h1>
            <p>Ready for a new adventure?</p>
            <p>Let&apos;s create a magical story together.</p>
            <button className="sq-primary-cta" onClick={handleGenerateStory}>
              <span aria-hidden="true">🪄</span>
              Generate New Story
            </button>
          </div>

          <MasteredWordsCard
            count={masteredWordsCount}
            onManage={handleManageMasteredWords}
          />
        </section>

        <section className="storyquest-content-grid">
          <div className="storyquest-main-column">
            <YourStories stories={storiesForHome} />
            <DemoStories demos={demoStories} />
          </div>
          <QuickActions />
        </section>
      </div>
    </main>
  );
}
```

---

## Design tokens

Add tokens to the dedicated page CSS. Keep names scoped to avoid disturbing the rest of the app.

```css
:root {
  --sq-bg: #fff7e8;
  --sq-surface: #fffaf1;
  --sq-surface-strong: #ffffff;
  --sq-ink: #271457;
  --sq-muted: #6f6388;
  --sq-purple: #6f35e8;
  --sq-purple-dark: #4d22b5;
  --sq-purple-soft: #eee4ff;
  --sq-teal: #067f83;
  --sq-teal-soft: #e7fbf3;
  --sq-gold: #f5ad31;
  --sq-gold-soft: #fff0c9;
  --sq-green: #13a86b;
  --sq-blue: #4b6fe8;
  --sq-pink-soft: #ffe1e8;
  --sq-border: #efddc4;
  --sq-shadow: 0 18px 44px rgba(54, 31, 105, 0.10);
  --sq-shadow-soft: 0 10px 24px rgba(54, 31, 105, 0.08);
  --sq-radius-xl: 30px;
  --sq-radius-lg: 24px;
  --sq-radius-md: 18px;
}
```

Recommended font stack:

```css
.storyquest-home {
  font-family: "Nunito", "Quicksand", "Inter", system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
}

.storyquest-home h1,
.storyquest-home h2,
.storyquest-logo__title {
  font-family: "Nunito", "Quicksand", Georgia, serif;
  letter-spacing: -0.02em;
}
```

Use existing project fonts if already defined. Do not add an external font service unless the app already uses it.

---

## Core CSS layout guide

```css
.storyquest-home {
  min-height: 100vh;
  background:
    radial-gradient(circle at 88% 95%, rgba(255, 207, 105, 0.22), transparent 22rem),
    radial-gradient(circle at 8% 92%, rgba(53, 139, 120, 0.12), transparent 18rem),
    var(--sq-bg);
  color: var(--sq-ink);
}

.storyquest-shell {
  width: min(100%, 1480px);
  margin: 0 auto;
  padding: 32px 38px 28px;
}

.storyquest-header {
  display: flex;
  align-items: center;
  gap: 28px;
  min-height: 82px;
}

.storyquest-logo {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 280px;
}

.storyquest-nav {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 34px;
  flex: 1;
}

.storyquest-nav__item {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  border-radius: 18px;
  padding: 13px 18px;
  color: var(--sq-ink);
  text-decoration: none;
  font-weight: 800;
}

.storyquest-nav__item--active {
  background: #fff4df;
  border: 1px solid var(--sq-border);
  color: var(--sq-teal);
  box-shadow: var(--sq-shadow-soft);
}

.sq-hero {
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 360px;
  gap: 28px;
  min-height: 325px;
  border-radius: 30px;
  padding: 48px 40px;
  overflow: hidden;
  border: 1px solid rgba(255, 255, 255, 0.75);
  box-shadow: var(--sq-shadow);
}

.sq-primary-cta {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 14px;
  min-height: 66px;
  min-width: 360px;
  border: 3px solid #ffd36a;
  border-radius: 999px;
  background: linear-gradient(180deg, #7d48ff 0%, #5f2bd7 100%);
  color: #fff;
  box-shadow: 0 10px 0 rgba(61, 26, 137, 0.18), 0 0 22px rgba(255, 214, 110, 0.55);
  font-size: 1.35rem;
  font-weight: 900;
  cursor: pointer;
}

.storyquest-content-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 360px;
  gap: 22px;
  margin-top: 24px;
}

.sq-panel {
  background: rgba(255, 250, 241, 0.94);
  border: 1px solid var(--sq-border);
  border-radius: 26px;
  box-shadow: var(--sq-shadow-soft);
}
```

The CSS above is not complete. Use it as a starting point and complete all component states.

---

## Status chip styling

Use these visual treatments:

```css
.status-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border-radius: 999px;
  padding: 7px 12px;
  font-size: 0.78rem;
  font-weight: 900;
}

.status-chip--in-progress {
  background: #fff0c9;
  color: #a45a00;
}

.status-chip--completed {
  background: #dff8e8;
  color: #087c4b;
}

.status-chip--draft {
  background: #e9efff;
  color: #3159c9;
}
```

---

## Thumbnail fallback classes

If no illustration assets are available, create CSS-only thumbnails with whimsical gradients.

```css
.story-scene {
  position: relative;
  overflow: hidden;
  border-radius: 18px 18px 0 0;
  min-height: 150px;
}

.story-scene::after {
  position: absolute;
  inset: auto 16px 14px auto;
  font-size: 2.25rem;
  filter: drop-shadow(0 4px 8px rgba(0,0,0,0.18));
}

.story-scene--dog-cat {
  background:
    radial-gradient(circle at 20% 20%, #fff9b8 0 10%, transparent 12%),
    linear-gradient(145deg, #8bd38d 0%, #dff3a1 45%, #86c6e9 100%);
}
.story-scene--dog-cat::after { content: "🐶 🐱"; }

.story-scene--river {
  background:
    radial-gradient(circle at 70% 30%, rgba(255,244,156,.9), transparent 10%),
    linear-gradient(145deg, #043c59 0%, #0f8b89 50%, #91e3c5 100%);
}
.story-scene--river::after { content: "🚣 ✨"; }

.story-scene--treehouse {
  background:
    radial-gradient(circle at 65% 35%, rgba(255,189,93,.9), transparent 18%),
    linear-gradient(145deg, #251149 0%, #603c8f 45%, #ee8f54 100%);
}
.story-scene--treehouse::after { content: "🏡 ✨"; }
```

These should be treated as fallback approximations. Prefer real assets if the repo has them.

---

## Responsive behavior

Desktop `>= 1180px`:

- Match reference layout.
- Header in one line.
- Hero uses two columns.
- Content grid uses main column + right quick actions column.
- Three story cards visible.

Tablet `768px–1179px`:

- Header nav can wrap or horizontally scroll.
- Hero stacks mastered-words card under/over the art area.
- Quick Actions moves below Your Stories.
- Story cards use two columns.

Mobile `< 768px`:

- Header becomes compact.
- Hide or collapse secondary nav items if necessary.
- Hero copy/CTA centered.
- CTA full width.
- Cards stack one column.
- Quick Actions becomes a 2-column icon grid or vertical list.

Do not sacrifice accessibility or existing routing for pixel matching.

---

## Accessibility requirements

- Every clickable icon-only button must have an `aria-label`.
- Use semantic `button` for actions and `Link/NavLink` for navigation.
- Keyboard focus must be visible.
- Do not rely on color alone for status; include text labels.
- Decorative stars/illustrations should use `aria-hidden="true"`.
- Maintain readable contrast, especially on purple CTA and status chips.

---

## Acceptance checklist

The implementation is complete when:

- [ ] Home page visually matches the StoryQuest reference image closely.
- [ ] Current “Generate New Story” behavior still works.
- [ ] Current “Manage Mastered Words” behavior still works.
- [ ] Existing user stories still render and open correctly.
- [ ] Account/settings/sign-out access still works.
- [ ] No unrelated backend, auth, tutor, microphone, or audio code was changed.
- [ ] No new UI dependencies were added.
- [ ] CSS is scoped and does not break other pages.
- [ ] Page is usable at desktop, tablet, and mobile widths.
- [ ] TypeScript passes.
- [ ] Vite build passes.

Run the project’s normal checks, for example:

```bash
npm run build
```

or the equivalent command for this repo/package layout.

---

## Final instruction for Codex

Inspect the existing home page, routes, auth helpers, and story data hooks first. Then implement this redesign in the smallest safe set of frontend changes. Match the provided StoryQuest reference image as closely as possible while preserving all current product behavior.
