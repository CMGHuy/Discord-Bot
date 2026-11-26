# v253 — Motion, attention glow and loading states: smooth transitions, glow only where you must look, never a blank table

**Version:** ui 1.51.0 · bot 2.20.2
**Bump:** ui minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** ux-designer, senior-engineer, veteran-trader

`Edge: none (integrity)`: no trading rule changes. `Bump: ui minor`: every
page enters, switches tabs, loads and signals events differently.

Panel choice: `veteran-trader` replaces the Admin UI default
`financial-advisor` because the glow vocabulary decides which trading events
(new alert, target, stop, near stop, stale price) pull the eye. Whether that
ranking matches what a trader acts on is that seat's lens. `senior-engineer`
replaces `staff-engineer`: the work is component code, not seams.

Second of four specs (v252 → **v253** → v254 → v255). **Depends on v252**:
keyframes and mixins are written in its SCSS partials. Mockups (animated):
`.superpowers/brainstorm/1313-1795703652/content/motion-glow-loading.html`.

## Why

The partner asked for "more smooth transitions, better loading state
indication, glowing to catch attention". v195 (Graphite) deliberately removed
the page entrance, the panel stagger, the hover lift, the primary-button glow
and the ambient drift, keeping only motion that carries information. The
partner chose **"purposeful richer"**: bring transitions back and add a glow,
but only on events that need attention. Nothing loops without a reason, and
hover and buttons never glow.

The partner also asked to **remove the Motion switch** (On/Reduced/Off in the
profile menu, v168) and to always run motion (brainstorm 2026-11-26).

## Decisions

| # | Decision | Rejected |
|---|---|---|
| D1 | Motion is always on. The Motion control, `MotionService`'s modes and every `[data-motion=…]` rule are deleted. `--motion-scale` stays at 1 and is removed in this spec's last part once nothing reads it. | Keep the switch; follow the OS reduce-motion setting |
| D2 | One glow shape: **halo ×3 then rest** (an expanding ring, 3 pulses over ~5s, then a dot that stays until the item is opened). | Breathing edge until seen (nags, noisy in bulk); light sweep (easy to miss) |
| D3 | Glow vocabulary: the four events in §2 and nothing else. | Glowing buttons or hover states |
| D4 | Loading: **shaped shimmer skeleton plus top progress bar** for first loads; **refresh in place** (old data stays, small spinner, an "updated Ns ago" chip) for every later load. | Today's generic pulse bars; skeleton on every poll |
| D5 | Page enter uses the **View Transitions API** via Angular's `withViewTransitions()`; panel fade-up stagger is CSS. | `@angular/animations` (deprecated path in Angular 21, heavier) |

## 1. Motion tokens

`_tokens.scss` keeps `--dur-instant` 90ms, `--dur-ui` 120ms, `--dur-base`
160ms and `--dur-slow` 260ms, and adds:

- `--dur-enter: 450ms`: page and panel entrance.
- `--dur-glow: 1600ms`: one halo pulse.
- `--stagger: 60ms`: delay between sibling panels, capped at 5 steps
  (300ms), so a long page never waits.
- `--ease-out` stays. `--ease-spring` is kept for the pop-in.

All new animations move only transform, opacity, filter, clip-path and
background-position (v168's rule, kept).

## 2. Attention glow

Mixins in `_mixins.scss`, keyframes in `_motion.scss`:

| Event | Where | Look | Duration |
|---|---|---|---|
| New alert, new open position | the row or card, the live dock, the toast (v254) | accent halo ×3, then an accent dot until the item is opened or the row is clicked | 3 × `--dur-glow` |
| Target hit (TP1, TP2) | position row, live dock | mint (`--pos`) glow ring, steady for 10s, then fades out over 1s | 11s |
| Stop hit | position row, live dock | coral (`--neg`) glow ring, steady for 10s, then fades out | 11s |
| Near stop: price within 0.25R of the stop | position row | steady 1px coral edge, no pulse, for as long as the condition holds | while true |
| Stale price: older than 2 × the poll interval | price cell and its row | **not a glow**: the row dims to 0.55 opacity, gets a dashed border and a `STALE <age>` amber chip | while true |

Rules:

- "Seen" state for the dot is per browser, in `localStorage` under one key
  (a set of alert ids, pruned to the last 500), wrapped in try/catch.
  Without storage the dot simply shows until reload.
- At most **three halos run at once**. A fourth event queues and starts
  when one ends, so a burst of alerts never turns into a light show.
- The near-stop threshold reads the plan's stop and entry. A plan without a
  stop never shows it, never treating the stop as zero (the plan-lines rule from SR36).
- The glow is applied by one attribute directive, `sbAttention`
  (`'new' | 'target' | 'stop' | 'near-stop' | 'stale'`), so no component
  writes glow CSS itself. A gate fails any `box-shadow` animation outside
  `_motion.scss`.

## 3. Loading states

`sb-async` (today: pulsing bars, v186) becomes:

- **First load:** a 3px indeterminate progress bar at the top of the panel
  (accent, soft glow) plus a **shaped skeleton**. The caller passes a shape:
  `table(rows, cols)`, `kpis(n)`, `chart`, `list(n)` or `text(lines)`. The
  skeleton shimmers (a background-position sweep, 1.4s, linear). Its size
  matches the loaded content, so the layout doesn't jump when data arrives
  (CLS ≈ 0 is checked in the screenshot run).
- **Refresh** (data already shown): the data stays. The panel header shows a
  12px spinner and an `updated 40s ago` chip; rows whose values changed
  flash as today. The table never blanks.
- **Error after data:** the old data stays dimmed, and an inline amber bar
  shows the error with a Retry button. Error with no data: today's error
  state with Retry.
- **Route change:** the shell's route spinner becomes the same top progress
  bar, on the shell's top edge.
- **v249 overlap:** v249 (client data layer) adds page memory and an "as of"
  mark. This spec's refresh chip **is** that mark's visual. If v249 lands
  first, this spec restyles its mark. If this spec lands first, v249 reuses
  the chip. The plan checks v249's state at its first task.

All 27 `sb-async` call sites get a `shape`. A gate fails an `sb-async`
without one.

## 4. Transitions

| Transition | Behaviour |
|---|---|
| Page enter | `withViewTransitions()` cross-fades the old route out. The new route's panels fade up 8px over `--dur-enter`, `--stagger` apart (max 5 steps). |
| Tab and segment switch | The active pill slides to the new tab (transform on one indicator element, `--dur-slow`); the new content slides in 16px from the side of travel and fades in. |
| List insert | A new row slides down 6px from above with a brief mint tint (600ms). It also gets the new-alert halo when it is an alert or position. |
| List remove | The row fades and its height collapses (`--dur-slow`), so rows below move up smoothly instead of jumping. |
| Value change | KPI numbers and R values count from the old value to the new one over 600ms (tabular numerals, no width jump), with a soft mint or coral text glow that fades. Today's cell price flash stays as is. |

Phone: the same transitions; tab content slides 12px. Every transition ends
in its final state if the element is removed mid-animation (no stuck
`will-change`).

## Tests

- `sbAttention`: each kind sets the right class; the halo ends after three
  pulses; the dot clears when opened; the 3-halo cap queues the fourth event;
  near-stop is hidden when the stop is null; stale toggles at exactly 2 ×
  the poll interval.
- Seen-store: works without `localStorage` (the accessor throws); prunes at
  500.
- `sb-async`: each shape renders the right skeleton; refresh keeps the data
  and shows the chip; error-after-data keeps the data; the shape gate fails
  a missing shape.
- Count-up: starts from the old value, lands exactly on the new one, and
  handles null to number and number to null without animating from zero.
- Motion switch removal: no `data-motion` attribute, no `MotionService`
  mode, profile menu without the control; the gates from v168 are updated
  to the new single mode.
- The v252 screenshot script runs at all three widths after each part, with
  animations frozen at their end state (`animation-play-state` via an
  injected style) so shots are comparable.

## Out of scope

- Dialog, drawer, sheet and toast motion: v254 (it reuses this spec's glow
  and tokens).
- Chart draw-in and the live price pill: v255.

## What follows

v254 builds the overlays on these tokens and the `sbAttention` directive.
