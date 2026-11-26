# v252 — SCSS foundation: move the SPA's styles to SCSS, then a spacing and corner refresh

**Version:** ui 1.51.0 · bot 2.20.2
**Bump:** ui minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** senior-engineer, staff-engineer, ux-designer

`Edge: none (integrity)`: no entry, exit, stop, sizing or alert rule changes.
`Bump: ui minor`: Part 2 changes how every panel and table looks on all three
devices. Part 1 alone would be a patch (no pixel changes).

Panel choice: the Admin UI default swaps `financial-advisor` for
`senior-engineer`, because nothing here changes a figure or how it is framed.
The risk is a 169-file mechanical move (senior-engineer), a build-tool change
and its effect on every open frontend branch (staff-engineer), and the refresh
on phone, tablet and desktop (ux-designer).

First of four specs from the 2026-11-26 UI polish brainstorm, built in the
order the partner chose: **v252 (this) → v253 motion, glow and loading → v254
modals → v255 charts**. Mockups: `.superpowers/brainstorm/1313-1795703652/content/spacing-radius.html`.

## Why

The partner asked for "consistent SCSS styling, better spacing, border
radius". What exists today (measured 2026-11-26):

- **Plain CSS, no SCSS.** Global styles live in `frontend/src/styles.css` and
  `frontend/src/styles/{tokens,palette,motion,fonts}.css`. All 169 components
  keep their styles inline in the `.ts` file (`styles: [...]`); 4 use
  `styleUrl`.
- **Tokens are already well used.** 865 `var(--space-*)` uses against 30 raw
  px spacings. Every corner is one of four radius tokens (v240), and
  `ui/primitives.spec.ts` fails a raw px corner.
- **Breakpoints are hard-coded.** `639px` and `1023px` appear about 80 times
  in four spellings (`@media (max-width: 639px)`, `@media(max-width:639px)`,
  `(pointer: coarse), (max-width: 1023px)`, …). CSS custom properties can't
  be used inside `@media`, so tokens can't fix this; SCSS mixins can.
- **Transitions are written by hand** in about 20 combinations
  (`color var(--transition), border-color var(--transition)`, …).
- **Corners don't nest.** Controls are 12px (`--control-radius`) and the
  panels that hold them are 10px (`--panel-radius`), so a button looks rounder
  than its container.

The partner chose **SCSS**, rather than staying on CSS with tighter gates, and
**external `.component.scss` files** rather than inline SCSS (brainstorm
2026-11-26).

## Decisions

| # | Decision | Rejected |
|---|---|---|
| D1 | Tokens stay **CSS custom properties**. The Navy/Graphite theme switch, the text-size control and the motion scale change them at runtime; SCSS variables are compile-time only. | Replacing tokens with SCSS `$variables` (breaks runtime theming) |
| D2 | SCSS adds only what CSS can't do: breakpoint mixins, repeated declaration groups as mixins, and partials. | SCSS colour functions (`darken()`, `mix()`) over tokens: they can't read runtime vars |
| D3 | Every component moves to its own `x.component.scss` via `styleUrl`. | Inline SCSS (no editor support); hybrid move-on-touch (leaves the codebase mixed) |
| D4 | Part 1 changes **no pixels**, proven by a screenshot diff. Part 2 then changes spacing and corners on purpose. | Changing values during the move (a regression can't be told apart from a migration bug) |
| D5 | Spacing and corners follow **option C, "airy frame, dense data"**, stepping down by device. | A: keep v240 values; B: roomy everywhere (tables lose ~35% of their rows) |
| D6 | **Start gate:** implementation starts only when `git worktree list` shows no open branch that touches `frontend/src/`, so the move merges cleanly. | Moving while frontend branches are open (every one of them would conflict) |

## Part 1 — SCSS move, no pixel changes

### 1.1 Build

- Add `sass` as a dev dependency, pinned to an exact version.
- `angular.json`: `"styles": ["src/styles.scss"]`, set `inlineStyleLanguage`
  to `scss` (covers any leftover inline style and the test builder), and
  `stylePreprocessorOptions.includePaths: ["src/styles"]` so a component
  writes `@use 'sb' as *;`.

### 1.2 Global files

| Today | Becomes | Holds |
|---|---|---|
| `styles/palette.css` | `styles/_palette.scss` | Unchanged custom properties |
| `styles/tokens.css` | `styles/_tokens.scss` | Unchanged custom properties |
| `styles/motion.css` | `styles/_motion.scss` | Every `@keyframes` and mode rule (v253 rewrites its content) |
| `styles/fonts.css` | `styles/_fonts.scss` | Unchanged |
| `styles.css` | `styles.scss` | `@use` of the partials, then the global rules |
| — | `styles/_breakpoints.scss` | New, see 1.3 |
| — | `styles/_mixins.scss` | New, see 1.3 |
| — | `styles/_sb.scss` | Forwards `breakpoints` and `mixins` only (the one module components import) |

Each partial's comment block moves across unchanged; the rationale those
comments carry (v54 one-shadow law, v195 motion trim, v240 radius tiers) is
the record.

### 1.3 Mixins

`_breakpoints.scss`, the only place a breakpoint px value may appear:

```scss
$phone-max: 639px;
$tablet-max: 1023px;
$wide-min: 1440px;
@mixin phone       { @media (max-width: $phone-max) { @content; } }
@mixin tablet-up   { @media (min-width: $phone-max + 1) { @content; } }
@mixin tablet-down { @media (max-width: $tablet-max) { @content; } }
@mixin touch       { @media (pointer: coarse), (max-width: $tablet-max) { @content; } }
@mixin wide        { @media (min-width: $wide-min) { @content; } }
```

The plan reads every existing `@media` query and maps each one onto a mixin.
A query that maps onto none is listed in the plan with its file and gets a
named mixin, never a raw value.

`_mixins.scss`:

- `transition($props...)`: emits `transition: <p> var(--transition), …` for
  each property. Replaces every hand-written transition list.
- `focus-ring`: the existing `:focus-visible` outline, now in one place.
- `panel`: background, border, `--panel-radius`, `--panel-pad`,
  `--panel-shadow` (what `.sb-panel` sets today; `.sb-panel` stays as a
  global class and is built from the mixin).
- `elevation($level)`: `overlay` → `--shadow-overlay`, `panel` →
  `--panel-shadow`; the only way to write a non-inset shadow.

### 1.4 Components

All 169 components move their `styles: [...]` into `<name>.component.scss`
next to the `.ts`, switch to `styleUrl`, add `@use 'sb' as *;` where they use
a mixin, and replace raw media queries and transition lists with mixins. The
move is mechanical and scripted (`scripts/dev/` one-shot, deleted after use),
batched by workspace folder so each commit stays reviewable.

### 1.5 Gates

`ui/primitives.spec.ts`, `ui/motion-home.spec.ts`, `ui/motion-css.spec.ts`
and `ui/testing/style-rules.spec.ts` read `.scss` files instead of `.ts`
style strings and the `.css` partials. The rules they enforce today stay
unchanged. New rules, each failing with the file and line:

1. A raw px value inside `@media` outside `_breakpoints.scss`.
2. A `transition:` declaration outside `_mixins.scss` and `_motion.scss`
   (use the mixin).
3. A non-inset `box-shadow` outside `_mixins.scss` and `_tokens.scss`.
4. A component still declaring inline `styles:`.

### 1.6 Proof: no pixels changed

A Playwright script (`scripts/dev/ui_screenshot_diff.py`, reusable by v253–v255)
captures every route at **390, 820 and 1440px** in **both themes**, against a
local instance built from `.env` credentials (CLAUDE.md, never `admin/admin`)
and seeded fixtures. Run once on `main` before the move, once after.
**Pass: every pair differs by ≤ 0.1% of pixels** (pixelmatch threshold 0.1,
which ignores anti-aliasing). Live-data regions (price tape, clocks) are
masked by selector. The before and after sets are kept under
`logs/v252-shots/` (git-ignored) and the summary table is committed to the
plan's results.

## Part 2 — Spacing and corner refresh (option C)

### 2.1 Values

| | Panel padding | Section gap | Panel corner | Inner card / control corner |
|---|---|---|---|---|
| Desktop (≥1024px) | 16 | 24 | 14 | 8 |
| Tablet (640–1023px) | 14 | 20 | 12 | 8 |
| Phone (≤639px) | 12 | 16 | 12, top corners only; panels run edge to edge | 8 |

- **Concentric corners:** an element inside a padded panel takes
  `--inner-radius` (8px), so inner corners follow the panel's curve. The
  tokens become `--panel-radius` (per breakpoint), `--inner-radius` (8px,
  which replaces `--control-radius` 12px and the card use of `--radius-sm`)
  and `--pill-radius` (chips, unchanged). `--radius-sm` (6px) stays only for
  bars and tracks under 6px tall.
- **Tables stay dense:** cell padding becomes 6px / 10px (was 4/8), with a row
  hover tint (`--surface-2`) on pointer devices. Touch devices keep 44px
  minimum touch targets (`ui-design.md`).
- **Panel header:** gets 12px below it and a 1px `--line` divider.
- New space tokens `--space-12`, `--space-16` and `--space-24` join the scale.
  `--space-14` stays for tablet padding.

### 2.2 Review

Part 2 reruns the screenshot script and saves new reference shots. The
partner reviews a side-by-side before/after page (one per route group, three
widths) before Part 2 merges. Any route the partner flags is fixed in Part 2,
not deferred.

## Tests

- The gate specs in 1.5 get a fixture for each new rule: one failing input
  and one passing input.
- `_breakpoints.scss` and `_mixins.scss` get a compile test: a fixture SCSS
  file is compiled with `sass` and its CSS output compared.
- Existing component specs must pass unchanged after Part 1. A spec that
  reads a style string from the `.ts` is changed to read the `.scss`.
- Part 2 updates the specs that pin padding or radius values (`layout.spec.ts`,
  `elevation.spec.ts`, `primitives.spec.ts`).

## Out of scope

- Animation content: v253. `_motion.scss` is only renamed here.
- Dialog and drawer layout: v254. Chart internals: v255.
- Colour or font changes. v240's palette and Jost stay.

## What follows

v253 (motion, glow and loading) writes its keyframes and mixins in the SCSS
this spec creates.
