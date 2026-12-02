# v252 — SCSS foundation: move the SPA's styles to SCSS, then a spacing and corner refresh

**Version:** ui 1.51.0 · bot 2.20.2
**Bump:** ui patch (Part 1), then ui minor (Part 2)
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** senior-engineer, staff-engineer, ux-designer

`Edge: none (integrity)`: no entry, exit, stop, sizing or alert rule changes.
`Bump:` two separate UI releases so each can be rolled back alone (see
Rollback). Part 1 is a patch because it changes no pixels. Part 2 is a minor
because it changes how every panel and table looks.

Panel choice: the Admin UI default swaps `financial-advisor` for
`senior-engineer`, because nothing here changes a figure or how it is framed.
The risk is a mechanical move of every component's styles (senior-engineer),
a build-tool change and its effect on open frontend branches
(staff-engineer), and the refresh on phone, tablet and desktop (ux-designer).

First of four specs from the 2026-11-26 UI polish brainstorm, built in the
order the partner chose: **v252 (this) → v253 motion, glow and loading → v254
modals → v255 charts**. Mockups: `.superpowers/brainstorm/1313-1795703652/content/spacing-radius.html`.

## Why

The partner asked for "consistent SCSS styling, better spacing, border
radius". What exists today (measured 2026-11-26; the plan re-derives every
count at its first task):

- **Plain CSS, no SCSS.** Global styles live in `frontend/src/styles.css` and
  `frontend/src/styles/{tokens,palette,motion,fonts}.css`. About 164 of 170
  non-spec components keep their styles inline (`styles: [...]`); 4 use
  `styleUrl`.
- **Tokens are already well used.** 865 `var(--space-*)` uses against 30 raw
  px spacings. Every corner is one of four radius tokens (v240), and
  `ui/primitives.spec.ts` fails a raw px corner.
- **Breakpoints are hard-coded** as literals in roughly 80 media queries,
  written four different ways. `ui/breakpoints.ts` (`BREAKPOINTS = {sm 640,
  md 1024, lg 1440, xl 1920}`) and `ui/breakpoint-guard.spec.ts` keep them
  honest today. CSS custom properties can't be used inside `@media`; SCSS
  mixins can.
- **Transitions are written by hand** in about 20 combinations.
- **Corners don't nest.** Controls are 12px (`--control-radius`) and the
  panels that hold them 10px (`--panel-radius`), so a button looks rounder
  than its container.

The partner chose **SCSS**, rather than staying on CSS with tighter gates, and
**external `.component.scss` files** rather than inline SCSS (brainstorm
2026-11-26).

## Decisions

| # | Decision | Rejected |
|---|---|---|
| D1 | Tokens stay **CSS custom properties**. The Navy/Graphite theme switch, the text size, the density setting and the motion scale change them at runtime; SCSS variables are compile-time only. | Replacing tokens with SCSS `$variables` (breaks runtime theming) |
| D2 | SCSS adds only what CSS can't do: breakpoint mixins, repeated declaration groups as mixins, and partials. | SCSS colour functions over tokens (they can't read runtime vars) |
| D3 | Every component moves to its own `x.component.scss` via `styleUrl`. | Inline SCSS (no editor support); hybrid move-on-touch (leaves the codebase mixed) |
| D4 | Part 1 changes **no pixels**, proven by a screenshot diff. Part 2 then changes spacing and corners on purpose. | Changing values during the move (a regression can't be told apart from a migration bug) |
| D5 | Spacing and corners follow **option C, "airy frame, dense data"**, scoped per density and pointer context (§2.1). | A: keep v240 values; B: roomy everywhere (tables lose ~35% of their rows) |
| D6 | **Start gate and freeze:** see §1.7. | Moving while frontend branches are open |
| D7 | Gates **compile SCSS with `sass` first**, then parse the flat CSS output. Source-level rules (raw values, inline `styles:`) still read the `.scss` text. | A no-nesting rule (gives up SCSS's main readability gain); a hand-written SCSS parser |

## Part 1 — SCSS move, no pixel changes (ui patch)

### 1.1 Build

- **No separate `sass` pin.** `@angular/build` already brings `sass`
  (1.97.3 in `frontend/package-lock.json` at 2026-11-26). The gates and the
  compile test import that same package, so they check the compiler the
  Docker and CI build runs. When the builder is bumped, Sass moves with it.
- `angular.json`: `"styles": ["src/styles.scss"]`,
  `inlineStyleLanguage: "scss"` and
  `stylePreprocessorOptions.includePaths: ["src/styles"]`, so a component
  writes `@use 'sb' as *;`. The plan verifies whether the test builder
  (`@angular/build:unit-test` with `vitest.config.ts`) needs the same
  options, and adds them only if it does.
- **The budget is never raised.** `angular.json` sets
  `anyComponentStyle` to an 8kB error. Mixins expand at every `@include`, and
  Sass doesn't merge repeated `@media` blocks, so the plan records every
  component's compiled style size before and after (largest today:
  `data-table.ts`, `settings-tab.ts`). A component near the budget groups
  its `@include phone { … }` blocks into one per breakpoint.

### 1.2 Global files

| Today | Becomes | Holds |
|---|---|---|
| `styles/palette.css` | `styles/_palette.scss` | Unchanged custom properties |
| `styles/tokens.css` | `styles/_tokens.scss` | Unchanged custom properties |
| `styles/motion.css` | `styles/_motion.scss` | Every `@keyframes` and mode rule (v253 rewrites its content) |
| `styles/fonts.css` | `styles/_fonts.scss` | Unchanged; `url()` paths re-checked against the entry file, since Sass resolves them from `styles.scss`, not the partial |
| `styles.css` | `styles.scss` | `@use` of the partials first (Sass requires `@use` before any rule), then the global rules |
| — | `styles/_breakpoints.scss` | New, see 1.3 |
| — | `styles/_mixins.scss` | New, see 1.3 |
| — | `styles/_sb.scss` | Forwards `breakpoints` and `mixins` only (the one module components import) |

**`_palette.scss` and `_tokens.scss` stay CSS-only syntax**: no `//`
comments, nesting, `$variables` or `@include`. Python reads them:
`scripts/dev/dump_tokens.py` resolves tokens for the Discord chart palette
contract (`swingbot/core/charts/chart_style.py`, `tests/charts/test_chart_theme.py`),
and its comment stripper handles only `/* */`. A gate enforces this.

**Readers outside `frontend/src/`** that name the old files and move in the
same commit:

- `scripts/dev/dump_tokens.py` (`STYLE_FILES`)
- `tests/dev/test_vendored_fonts.py`
- `frontend/chart-harness/index.html`
- the `?raw` `.css` imports in `frontend/src/test-setup.ts`
- `tests/scripts/test_testrun_escalation.py` (chart and template escalation paths)

The plan greps for every other `palette.css`, `tokens.css`, `motion.css`,
`fonts.css` and `styles.css` reference across the repo (code, tests, docs
cited by skills) before the rename.

Each partial's comment block moves across unchanged: the rationale it
carries (v54 one-shadow law, v195 motion trim, v240 radius tiers) is the
record.

### 1.3 Mixins

`_breakpoints.scss` is the only place a breakpoint px value may appear, and it
mirrors `BREAKPOINTS` exactly:

```scss
$sm: 640px;  $md: 1024px;  $lg: 1440px;  $xl: 1920px;   // = ui/breakpoints.ts BREAKPOINTS
@mixin phone       { @media (max-width: $sm - 1) { @content; } }   // ≤639
@mixin tablet-up   { @media (min-width: $sm) { @content; } }       // ≥640
@mixin tablet-down { @media (max-width: $md - 1) { @content; } }   // ≤1023
@mixin desktop-up  { @media (min-width: $md) { @content; } }       // ≥1024
@mixin touch       { @media (pointer: coarse), (max-width: $md - 1) { @content; } }
@mixin fine-desktop{ @media (min-width: $md) and (pointer: fine) { @content; } }
@mixin below-wide  { @media (max-width: $lg - 1) { @content; } }   // ≤1439
@mixin wide        { @media (min-width: $lg) { @content; } }       // ≥1440
@mixin below-xl    { @media (max-width: $xl - 1) { @content; } }   // ≤1919
@mixin xl          { @media (min-width: $xl) { @content; } }       // ≥1920
```

A compile test asserts that each `$` value equals its `BREAKPOINTS` entry,
so the two can't drift. The plan maps every existing `@media` query onto a
mixin. A query that maps onto none is listed in the plan with its file and
gets a named mixin, never a raw value.

`_mixins.scss`:

- `transition($props...)`: emits `transition: <p> var(--transition), …`.
  **Before writing it**, the plan inventories every existing `transition:`
  declaration. Forms that aren't `<prop> var(--transition)` (other duration
  tokens, `none`, `all`, `!important` overrides) get their own named
  mixin or argument, so the move never changes a duration.
- `focus-ring`: the existing `:focus-visible` outline, now in one place.
- `panel`: background, border, `--panel-radius`, `--panel-pad`,
  `--panel-shadow` (what `.sb-panel` sets today; `.sb-panel` stays as a global
  class built from the mixin).
- `elevation($level)`: `overlay` → `--shadow-overlay`, `panel` →
  `--panel-shadow`; the only way to write a non-inset shadow.

The mixin bodies are the one place gates can't see through `@include`, so
each mixin has a compile test pinning its CSS output.

### 1.4 Components, and green at every commit

All inline-styled components move their `styles: [...]` into
`<name>.component.scss` next to the `.ts`, switch to `styleUrl`, add `@use
'sb' as *;` where they use a mixin, and replace raw media queries and
transition lists with mixins. A one-shot script under `scripts/dev/` (deleted
after use) does the move, batched by workspace folder so each commit stays
reviewable.

**Transitional mode** keeps every commit green: during the move, gates read
**both** `.ts` inline styles and `.scss` files. Rule 4 (no inline
`styles:`) and dropping the `.ts` reader land in the **last** commit of
Part 1.

### 1.5 Gates

These all move to the compile-then-parse model (D7), and their existing rules
stay unchanged:

- `ui/primitives.spec.ts`
- `ui/motion-home.spec.ts`
- `ui/motion-css.spec.ts`
- `ui/testing/style-rules.ts` with its spec (the flat-CSS parser now receives
  `sass`-compiled output)
- **`ui/breakpoint-guard.spec.ts`**: its walk widens to `.scss`. Its EXEMPT
  path `shell/tape/tape.css` is renamed with the file. An assertion that the
  walk found at least N files stops it passing vacuously on zero matches.
- every spec that `readFileSync`s a component's source to check a style (the
  plan lists them: `shell.spec.ts`, `nav.spec.ts`, `app.routes.spec.ts`, …)

Each walking gate also asserts a minimum file count, so none can pass on
zero matches.

New rules, each failing with the file and line:

1. A raw px value inside `@media` outside `_breakpoints.scss`.
2. A `transition:` declaration outside `_mixins.scss` and `_motion.scss`.
3. A non-inset `box-shadow` outside `_mixins.scss` and `_tokens.scss`.
4. A component still declaring inline `styles:` (lands last, §1.4).
5. `//` comments, nesting or `@include` in `_palette.scss` or `_tokens.scss`.

### 1.6 Proof: no pixels changed

A Playwright script (`scripts/dev/ui_screenshot_diff.py`, reusable by
v253–v255) runs against a local instance built from `.env` credentials
(CLAUDE.md, never `admin/admin`) with seeded fixtures. It captures:

- every route at **390, 820, 1023, 1024 and 1440px**, in **both themes**,
  plus a `(pointer: coarse)` run at 1440 and a **comfortable-density** run
  at 1440
- these **states**, each with its own shot:
  - hover and focus on one primary button, row and input per route group
  - an open confirm dialog, drawer, live sheet, More sheet and toast
  - empty and error states (fixtures with no rows, and a forced 500)
  - the profile menu open

The script runs once on `main` before the move and once after.
**Comparison is per region**: each `.sb-panel`, each overlay and the shell
are cropped and diffed separately. **Pass: every region differs by ≤ 0.1%
of its pixels** (pixelmatch threshold 0.1), so one broken component can't
hide inside a tall page. Live-data regions (price tape, clocks) are masked
by selector. Shots stay under `logs/v252-shots/` (git-ignored); the summary
table is committed with the plan's results.

### 1.7 Start gate and freeze

- **Gate:** for every entry in `git worktree list`, including Codex
  worktrees on a detached HEAD, run `git diff --quiet main...<HEAD> --
  frontend/src/`. Part 1 starts only when none differs.
- **If it doesn't open within a week of v252's plan being ready:** the
  partner names a freeze window (no frontend merges). Part 1 lands inside
  it, and every open frontend branch then rebases onto it, re-running its
  own move with the same script.
- **v249 overlap:** v249 part 3 writes `as-of-mark.ts` with inline `styles:`
  and cites `styles.css`/`tokens.css`. If v252 Part 1 lands first, that task
  writes `as-of-mark.component.scss` and cites the new partials. The v249
  plan gets a one-line note when v252's plan is written. If v249 lands
  first, its component is moved by the script like the rest.
- v253–v255 are all written after Part 1 and write SCSS from the start.

## Part 2 — Spacing and corner refresh, option C (ui minor)

### 2.1 Values

Today there are three spacing contexts, set in `tokens.css`. Part 2 changes
each one deliberately:

| Context (selector in `_tokens.scss`) | Cell pad y / x | Row height | Panel pad | Section gap |
|---|---|---|---|---|
| Dense, fine pointer, ≥1024 (`:root` default) | 4/8 → **6/10** | 28 (kept) | 14 → **16** | 20 → **24** |
| Comfortable, fine pointer, ≥1024 (`html[data-density=comfortable]`) | 10/14 → **12/16** | 44 (kept) | 20 (kept) | 20 → **24** |
| Touch or ≤1023 (`@include touch`) | 10/10 (kept) | 44 (kept) | 14 (kept) | 20 (kept) |
| Phone ≤639 (`@include phone`, on top of touch) | 10/10 (kept) | 44 (kept) | 14 → **12** | 14 → **16** |

- Dense rows stay at 28px. 6px + 6px of padding leaves 16px for 13px table
  text, so a dense table shows the same number of rows. Comfortable widens to
  12/16 so it stays clearly roomier than dense at 6/10.
- The touch context keeps its 44px rows and 10px padding: the touch-target
  rule in `ui-design.md` is untouched.

**Corners:**

| Token | Today | Part 2 |
|---|---|---|
| `--panel-radius` | 10 | **14** at ≥1024, **12** below |
| `--inner-radius` (new) | — | **8**: cards, inputs, buttons and selects inside a padded panel |
| `--control-radius` | 12 | removed, replaced by `--inner-radius` |
| `--pill-radius` | 999 | kept: chips, tags, pill segmented controls (excluded from the 8px change) |
| `--radius-sm` | 6 | kept, only for bars and tracks under 6px tall |

Buttons at 8px look squarer than today's 12px. Hit areas are unchanged, and
touch controls stay ≥44px.

**Phone panels run edge to edge** with only their top corners rounded. Their
acceptance checks:

- table and chart content keeps a 12px inner gutter and never touches the
  viewport edge
- focus rings aren't clipped (2px outline offset inside the panel)
- wide tables still scroll sideways inside their own container, never the page
- nested panels inside an edge-to-edge panel take `--inner-radius` on all
  corners
- drawers and sheets keep their own radius (v254)

**Panel header:** 12px below it and a 1px `--line` divider (8px below it on
phone, so the header adds 9px, not 13px). Sticky headers keep their current
offset; the plan checks every sticky header against the divider.

New space tokens `--space-12`, `--space-16` and `--space-24` join the scale.

### 2.2 Review and gates

- **Layout audit:** `node frontend/scripts/layout-audit.mjs` runs at 390, 820,
  1023, 1024 and 1440 for every route and must report no sideways scroll and
  no touch target under 44px on touch widths. It is part of Part 2's
  acceptance, not optional.
- The screenshot script (§1.6, same widths and states) saves new reference
  shots. The partner reviews a side-by-side before/after page (one per route
  group, every width) before Part 2 merges. Any route the partner flags is
  fixed in Part 2, not deferred.
- `tests/charts/resolved_tokens.json` is regenerated (`dump_tokens.py`) for
  the new tokens, and the Discord chart palette contract test still passes.

## Rollback

- Part 1 and Part 2 ship as two UI releases, each a separate image, so each
  can be rolled back alone with `scripts/ops/rollback_to.sh`.
- Part 2 can always be reverted on its own (it only changes token values and
  a few panel-header rules).
- **Part 1 is forward-fix only once v253 merges**, because v253–v255 build
  on its partials. Until then, reverting Part 1 is a clean revert of its
  merge.

## Tests

- Gate specs: a failing and a passing fixture for each new rule (1–5), and a
  minimum-file-count assertion on every walking gate.
- Compile tests: `_breakpoints.scss` values equal `BREAKPOINTS`, and each
  mixin's CSS output is pinned.
- Component specs that read style source move to the `.scss` file in the same
  commit as their component.
- Per-component compiled style size, before and after, stays under the 8kB
  budget.
- Part 2 updates the specs that pin padding or radius values
  (`layout.spec.ts`, `elevation.spec.ts`, `primitives.spec.ts`) and adds
  one for each density and pointer context in §2.1.

## Out of scope

- Animation content (v253); `_motion.scss` is only renamed here.
- Dialog and drawer layout (v254). Chart internals (v255).
- Colour or font changes; v240's palette and Jost stay.

## What follows

v253 (motion, glow and loading) writes its keyframes and mixins in the SCSS
this spec creates.

## Panel review

Run 2026-11-26 on the spec as committed (2c2b997a).

- senior-engineer 1: `breakpoint-guard.spec.ts` would pass vacuously on `.scss` -- applied (§1.5, plus min-file-count on every walking gate)
- senior-engineer 2: `_breakpoints.scss` a third unpinned copy of BREAKPOINTS, missing lg/xl forms -- applied (§1.3 full set + compile test)
- senior-engineer 3: flat-CSS gate parser can't read SCSS nesting -- applied (D7: compile with sass, then parse)
- senior-engineer 4: batched commits vs rule 4 -- applied (§1.4 transitional mode, rule 4 last)
- senior-engineer 5: non-`--transition` forms would change behaviour -- applied (§1.3 inventory first)
- senior-engineer 6 / ux-designer 2: cell-padding baseline stated wrongly -- applied (§2.1 per-context table)
- senior-engineer 7: screenshot proof too thin; whole-page 0.1% hides regressions -- applied (§1.6 states list, per-region diff)
- senior-engineer 8 / staff-engineer 6: start gate may never open; misses detached Codex worktrees -- applied (§1.7 diff-based gate + freeze window)
- senior-engineer 9: `@use` order, font `url()` resolution, test builder options -- applied (§1.1, §1.2)
- senior-engineer 10: component counts approximate -- applied (re-derived at the plan's first task)
- staff-engineer 1: readers outside `frontend/src/`; `dump_tokens.py` can't read `//` comments -- applied (§1.2 list, CSS-only partials, gate rule 5, §2.2 regenerate tokens)
- staff-engineer 2: separate `sass` pin = second compiler -- applied (§1.1 use the builder's sass)
- staff-engineer 3: 8kB component budget can be crossed by mixin expansion -- applied (§1.1 size check, budget never raised)
- staff-engineer 4: v249 part 3 writes inline styles -- applied (§1.7 v249 overlap)
- staff-engineer 5: no rollback; one bump for both parts -- applied (split Bump, Rollback section)
- ux-designer 1 (BLOCKING): 6/10 globally would shrink touch padding -- applied (§2.1 scoped to dense fine-pointer)
- ux-designer 3 (BLOCKING): comfortable and touch panel pad undecided -- applied (§2.1 table)
- ux-designer 4 (BLOCKING): no overflow or target-size gate for Part 2 -- applied (§2.2 layout audit)
- ux-designer 5: edge-to-edge phone panels lack acceptance checks -- applied (§2.1 list)
- ux-designer 6: 12→8px controls look less tappable; pills excluded? -- applied (§2.1 corners table and note)
- ux-designer 7: header divider adds ~13px on phone -- applied (8px below on phone, sticky check)
- ux-designer 8: review widths skip 1023/1024, coarse pointer and comfortable -- applied (§1.6 and §2.2 widths)

## Results (Part 1)

### Inventory (V252-1, 2026-11-30, main @ 6c459296)

| Measure | Count |
|---|---|
| Inline-styled components | 172 (in 163 files) |
| `styleUrl` components | 4 |
| Interpolating components (moved by hand, V252-8) | 12 |
| Distinct `@media` forms / uses | 16 / 63 |
| Distinct `transition:` forms / uses | 14 / 35 |
| Non-inset `box-shadow` sites | 3 |
| Components warned over 5 kB in `ng build` | 4 |
| Start gate | open |

### Build size (V252-14, 2026-12-01, worktree @ d48a70d)

| Measure | Before (V252-1) | After (V252-14) |
|---|---|---|
| `ng build` exit | 0 | 0 |
| Components warned over 5 kB (`anyComponentStyle`) | 4 | 4 (same four) |
| Components over the 8 kB error budget (never raised) | 0 | 0 |
| Largest warned component | settings-tab 5.57 kB | settings-tab 5.59 kB |
| Components whose compiled CSS grew | — | 6 by 2 to 6 bytes, none by content (see below) |
| Components styled through a `.component.scss` | 0 | 177 `styleUrl` lines (176 components compiled) |
| Inline `styles:` left (rule 4) | 172 | 0 |

The six growths (button, pagination, panel-grid, runner-endings,
cancels-summary, equity-candles) are whitespace only: Sass's expanded output puts
each selector of a list on its own line, the batch snapshots did not. Compared with
all whitespace removed, the compiled CSS is identical. The four warned components
each moved by +0.01 to +0.02 kB and the initial bundle warning by +0.21 kB
(542.89 to 543.10 kB, already over its 500 kB budget before the plan), so no
budget warning is new or heavier beyond that noise.

### No-pixel proof (V252-15, 2026-12-01, worktree @ 914bb3b3)

`before` (V252-2, unmoved tree) against `after-p1` (this tree), both replayed
from the V252-2 HAR recording with the clock frozen and live regions hidden;
every `.sb-panel`, overlay and the shell cropped and diffed on its own
(pixelmatch YIQ threshold 0.1, pass at <= 0.1% of a region's pixels).

208 shots, 12 states, 1798 regions, 0 over 0.1%, max 0.0867%

| Variant | Width | Regions | Max differs | Over 0.1% |
|---|---|---|---|---|
| base | 390 | 274 | 0.0000% | 0 |
| base | 820 | 234 | 0.0000% | 0 |
| base | 1023 | 234 | 0.0000% | 0 |
| base | 1024 | 234 | 0.0620% | 0 |
| base | 1440 | 352 | 0.0000% | 0 |
| coarse | 1440 | 236 | 0.0867% | 0 |
| comfortable | 1440 | 234 | 0.0000% | 0 |

Fixes needed during the proof: none. The first full compare showed one region over
the limit (`insights-analytics@1440-graphite-base/page.png`, 0.232%; its six
panel regions and the navy twin were at 0%); deleting and re-shooting that one shot
directory from the same HAR gave 0 over 0.1%, so it was capture noise, not the
move, and no source file changed. Evidence: the re-shot page.png is byte-identical
(same SHA-1) in `before`, `before-check` and `after-p1`; the flagged original came
from a capture run that ended in a Playwright `TargetClosedError` and was resumed;
and the capture's own noise floor (`before` vs `before-check`) has the same maximum,
0.0867%, on the same ui page.png.
Gaps: `before` was captured partly in slices (V252-2), and the ui@390 page.png is
tiled past 16384 px (Chromium paints nothing beyond it), so those are proven per tile.
Masks: the plan JSON's `hidden` list (`sb-tape`, `sb-equity-candles .readout`,
`sb-equity-candles .stage`), unchanged since V252-2. Not pixel-proven because of
it: the equity-candles chart stage and readout, hidden in both labels.

### Screenshot proof (V252-2)

Shots with state steps (overlay states) are taken at the fixed 900 px viewport with regions cut to it, so an overlay is proven at the height a user sees; other shots grow the viewport to the content (16384 px cap, scrolled `page-tile` PNGs below it) because a resize during capture raced the app's responsive layout; moving elements are hidden by screenshot style, not masked (a mask paints over overlays); added helpers: `prune_har`, `_match`, `_act`, `_grow`, `tile_spans`, `clip_to_viewport`, `_unfinished`.

## Results (Part 2)

Measured 2026-12-02 on the worktree @ 2fdebc3b, served locally with `.env`
credentials against the replica database, API replayed from the V252-2 HAR
recording with the clock frozen.

### Values shipped (V252-16..V252-18)

| Context | Cell pad y/x | Row | Panel pad | Section gap | Panel corner |
|---|---|---|---|---|---|
| Dense, fine pointer, >=1024 | 6/10 | 28 | 16 | 24 | 14 |
| Comfortable, fine pointer, >=1024 | 12/16 | 44 | 20 | 24 | 14 |
| Touch (coarse, or <=1023) | 10/10 | 44 | 14 | 20 | 14 at >=1024, 12 below |
| Phone <=639 | 10/10 | 44 | 12 | 16 | 12, top corners only |

Controls inside panels round 8px (`--panel-inner-radius`; `--control-radius`
retired, pills unchanged). Every panel header carries a 1px `--border`
divider.

### Acceptance (2.2)

- Layout audit, 390/820/1023/1024/1440, both themes: **not clean**. Matched
  finding by finding against a Part 1 build: 0 findings only on Part 2, 54 on
  both builds, 9 only on Part 1 (a finding = one route, check, selector, width
  and theme; some Part 1-only rows are likely tables not yet rendered). No
  allow-list row added. `/ui` was re-audited at 390 after its fix: 0 findings
  in both themes (graphite reported `rendered=false`, so navy is the proof).
- The 54 older findings include two touch targets under 44px (the Analytics
  partials "Funnel" header hint, 35x17; guide pipeline nodes, 112x42), so 2.2's
  target bar is not met app-wide. They predate this refresh.
- Phone panels (2.1 checks, 390px): `0 problems on 12 routes`, after the `/ui`
  fix (2fdebc3b). `/trades`, `/system/versions` and `/insights/reports` have no
  panel, so only sideways scroll was checked there.
- Shots: `after-p1` vs `after-p2`, 1802 regions compared, 1428 changed by
  design (counted before the `/ui` fix). Build: no component over the 8 kB
  error budget; the same warning-level budget lines as before.
- Partner side-by-side review: signed off 2026-12-02. Flagged: `/ui` phone
  side padding, fixed in 2fdebc3b.

### Follow-up (not in v252)

Older audit findings, present on Part 1 too: `tap` on Analytics partials and
guide pipeline; `clipped` breadcrumb on `/calendar/:date` and guide pipeline at
1024 and the log toolbar on `/system?tab=logs` at 820; `vcenter` on `/trades`
and the partials runner-endings table; `baseline` on `/watchlist`,
`/system?tab=logs`, Analytics benchmark and `/ui`.

### Close-out panel, Part 2 (2026-12-02)

Seats senior-engineer, staff-engineer and ux-designer, run in the controller
session at the partner's request (no background agents), so **not independent
reviews**. Diff `7e6000e7..2fdebc3b` plus the release commits. No BLOCKING.

- ADVISORY (ux): the layout audit is not clean app-wide; see the follow-up list
  above, including two touch targets under 44px that predate Part 2.
- ADVISORY (ux): `/ui` after its fix is proven at 390 by the phone probe and a
  navy audit; the graphite audit cell reported `rendered=false`.
- ADVISORY (senior): the `sb-panel-header` divider applies to every use of the
  header; a host that already rules itself must suppress it, as tuning does.
- ADVISORY (staff): the phone bleed assumes the shell's 14px gutter; a page
  that adds its own side padding must drop it on a phone, as `/ui` does.
