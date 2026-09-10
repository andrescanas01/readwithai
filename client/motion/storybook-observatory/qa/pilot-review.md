# Storybook Observatory pilot review

Date: 2026-08-24

Decision: pass for the generated focal-art pilot.

## Contract regression

- The static page remains complete and readable without motion.
- The hero illustration remains the dominant artwork.
- Plum ink, teal guidance, violet imagination, and warm gold achievement are consistent across the generated emblem, Athena portrait, mastery relic, and compact functional glyphs.
- The former flat book/crown, initial avatar, and conventional shield have been replaced by directly generated true-alpha artwork.
- Every action keeps visible text; icons and animation never carry meaning alone.
- Motion is limited to a pointer-guided pool of light, a quiet story route, short surface entrances, and one meaning-specific response per hovered artifact.

## Runtime evidence

- Desktop visual review: 1920 × 900.
- Mobile visual review: 390 × 844, including the top-level header/hero and lower story-card stack.
- At 390 px, the document and page have no horizontal overflow; the primary navigation remains intentionally horizontally scrollable.
- Pointer input is coalesced through `requestAnimationFrame`; rapid updates render only the latest position.
- Intersection and document visibility suspend the autonomous ambient route.
- `prefers-reduced-motion: reduce` selects the centered static state, disables pointer work, and removes ambient loops.
- The browser accessibility audit reports zero WCAG 2 A/AA violations. Its one incomplete item is the expected manual contrast review for image- and gradient-backed text.
- Local development vitals: CLS 0, FCP 268 ms, LCP 312 ms, TTFB 197.7 ms.
- All three selected derivatives load successfully: 384 px emblem, 256 px portrait, and 384 px relic.
- All three PNGs have real alpha (`alpha_min=0`, `alpha_max=1`) and fully transparent corners.
- Logo awakening and mastery glint animations activate on hover; reduced motion collapses their durations to `0.001 ms`.

## Automated evidence

```text
npm run test:unit  -> 4 files, 18 tests passed
npx tsc --noEmit   -> passed
npm run build      -> passed
git diff --check   -> passed
oil-motion tests   -> 64 tests passed
```

The production build retains the repository's existing large-chunk warning. This pilot adds no runtime dependency. The three optimized public PNGs total approximately 460 KB; full-resolution masters remain in the motion source directory.

## Media boundary

The selected focal artwork was produced with the built-in OpenAI image-generation tool, which required no project API key. The repository-local Oil Motion installation still has no configured ZenMux key. No AI video, keyframe chain, delivery selection, timeline, or pilot approval JSON was fabricated. Runtime motion remains page-owned CSS light, glint, and shadow geometry around rigid alpha PNGs.

## Next expansion

Use this focal-art direction as the approval gate before generating the remaining navigation and feature artifacts. Then apply the validated material, reduced-motion policy, and semantic hover grammar to authentication, onboarding, mastered words, and reading-session controls. Generated video should remain a separate gated pilot rather than being added to every surface.
