# v256 — Page, tab and list transitions: panels fade up, tabs slide, rows enter and leave without jumps

**Version:** ui 1.51.0 · bot 2.20.2
**Bump:** ui minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** ux-designer, senior-engineer

`Edge: none (integrity)`: no trading rule changes. `Bump: ui minor`: pages,
tabs and lists move differently. No server change.

**Split from v253** (2026-11-27). v253's plan needed 21 tasks against the
20-task cap, so the partner moved §4's in-page transitions here. v253 keeps
the Motion-switch removal, the reduced-motion block, the tokens
(`--dur-enter`, `--stagger`), loading states, the route cross-fade and the
route top bar, and all of the attention cues. The design below is v253 §4 as
the partner approved it and the panel reviewed it (v253 `## Panel review`,
ux-designer 7/8/9, senior-engineer 3/9); it is not re-decided here.

Panel choice: `veteran-trader` drops off, because nothing here changes which
real-money events pull the eye. `ux-designer` and `senior-engineer` stay:
the work is component motion and its layout risk.

**Depends on v253** (which depends on v252): `MotionService.animate`, the
single `prefers-reduced-motion` block in `_motion.scss`, the tokens, the
`sbAttention` directive (a new row's cue), and the route cross-fade hook
`onViewTransitionCreated` all exist before this plan starts. Builds before
v254 only if the partner wants overlays to slide with the same tokens;
otherwise the order is free.

## Why

The partner asked for "more smooth transitions". v253 delivers the route
cross-fade and the loading bar; what is still abrupt is everything inside
a page: panels pop in at once, a tab switch swaps content with no sense of
direction, a new row appears with a jump and a removed row leaves a hole
that snaps shut.

## Decisions

| # | Decision | Rejected |
|---|---|---|
| D1 | Transitions are CSS plus Angular 21's native `animate.enter`/`animate.leave`; no `@angular/animations`. | `@angular/animations` (v253 D5) |
| D2 | Movement honours the OS setting through v253's one `prefers-reduced-motion` block: slides and fade-up become plain fades or nothing; colour tints stay. | An in-app switch (v253 D1) |
| D3 | Every animation ends in its final state if its element is removed or re-rendered mid-animation. | Letting a re-render cut an animation |

## 1. Transitions

| Transition | Behaviour |
|---|---|
| Page enter | On a new route (not a background refresh or same-URL reload; v253's `RouteLoadingService.entering` already excludes those), panels fade up 8px over `--dur-enter`, `--stagger` apart, capped at 5 steps (300ms). |
| Tab and segment switch | The active pill slides to the new tab (one indicator, transform, `--dur-slow`). The new content slides 16px (12px on phone) from the side of travel inside a container with `overflow: clip`, so the page never widens. |
| List insert | A new row slides down 6px with a brief mint tint (600ms), plus its attention cue if it has one. |
| List remove | The row fades, and its height collapses via `grid-template-rows: 1fr → 0fr` (v253 §1's named exception, confined to `_motion.scss`). |
| Value change | The existing `count-up` directive (`ui/motion/count-up.ts`) is kept as is: 900ms, counting from 0 only on a fresh route claim (`count-first`), easing from the old value on later changes (`count-change`). Its tie to `RouteEntryService` is untouched. Added on `count-change` only: a soft mint or coral `text-shadow` that fades over the same 900ms. The cell price flash stays. |

Animations move only transform, opacity, filter, clip-path and
background-position, plus the height collapse above. No `will-change` is
left on an element after its animation ends.

## 2. Reduced motion

Inside v253's block: the fade-up, the content slide and the row slide
become `none` (the content swaps; the row appears); the pill moves without
sliding; the list removal skips the collapse; the mint tint and the
count-change glow stay (colour only).

## Tests

- Stagger: capped at 5 steps; skipped for background refreshes and
  same-URL reloads.
- Tab slide: direction follows travel; the container clips; the pill is one
  element.
- List insert and remove: removal mid-animation leaves the final state, no
  half-faded row and no stuck `will-change`; the `sb-row-out` keyframes are
  the only `grid-template-rows` animation (v253 §2.3 gate,
  `COLLAPSE_KEYFRAMES`).
- Count-up: the existing specs still pass unchanged; the text glow appears
  on `count-change` only.
- Reduced motion: the compiled block sets each new transform keyframe to
  `none` and keeps the tints.
- **Layout:** `frontend/scripts/layout-audit.mjs` at 390, 820, 1023, 1024
  and 1440, once frozen and once **mid-transition** (tab slide, list insert,
  page enter) to check for sideways overflow while moving; v253 adds the
  `--mid-transition` mode for the route cross-fade, and this plan adds these
  three cases to it. The v252 screenshot script runs at the same widths.

## Out of scope

- Route cross-fade, route top bar, loading states, attention cues: v253.
- Dialog, drawer, sheet and toast motion: v254.
- Chart draw-in: v255.

## What follows

Nothing queued.
