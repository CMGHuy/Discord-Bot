# v252 — SCSS foundation: move the SPA's styles to SCSS, then a spacing and corner refresh (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** ui patch (Part 1, tasks V252-1..V252-15), then ui minor (Part 2, tasks V252-16..V252-19)
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md](../specs/2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md)
**Brief:** `.superpowers/briefs/2026-11-26-v252-scss-foundation-and-spacing-refresh.md` — its §1-§9 inventories and excerpts override the spec's counts and file cites wherever they disagree (the spec's §1.2 `?raw` bullet is wrong: see Handoff 2). The spec's `**Version:**` line (ui 1.51.0 · bot 2.20.2) is read again from `VERSION.json` at V252-15.

## Goal

The admin SPA's styles are plain CSS written into about 170 components as
inline `styles:` strings. Tokens are already used well, but three things CSS
alone cannot fix keep drifting: breakpoints are px literals in roughly 80
media queries written four different ways (CSS custom properties cannot be
used inside `@media`), transitions are hand-written in about 20
combinations, and the shadow, focus-ring and panel declarations are copied
by hand. On top of that the corners do not nest — a 12px button sits inside
a 10px panel — and the spacing is the same tight v240 grid everywhere. The
partner asked for "consistent SCSS styling, better spacing, border radius"
and chose SCSS with one external `.component.scss` per component.

Once Part 1 ships, every component's styles live in their own
`.component.scss` file next to the `.ts`; breakpoints, transitions, the
focus ring, panel chrome and elevation each have exactly one home in
`styles/_breakpoints.scss` and `styles/_mixins.scss`; and a gate fails any
raw media px, hand-written `transition:`, raw non-inset shadow, inline
`styles:` or SCSS syntax in the two partials Python reads. Not one pixel
changes, and a screenshot diff proves it. Once Part 2 ships, the frame gets
airier while the data stays dense: dense fine-pointer tables keep their 28px
rows but gain 6/10 cell padding, panels get 14px corners on desktop and 12px
below, controls inside panels drop to 8px so corners nest, phone panels run
edge to edge, and every panel header gets a divider.

The idea is that SCSS adds only what CSS cannot do. Tokens stay CSS custom
properties, because theme, text size, density and motion change them at
runtime. A component writes `@use 'sb' as *;` and gets the mixins; the
mixins compile to the very declarations the code has today. The gates
compile SCSS with the same `sass` the Angular builder uses, then parse the
flat CSS, so nesting is allowed and the existing rules keep working
unchanged. The move itself is done by a one-shot script in five reviewable
batches. During the move the gates read both inline `.ts` styles and
`.scss` files, so every commit is green; the rule that forbids inline
`styles:` lands last.

What it leaves alone: no colour, font or animation content changes (v253
owns motion, v254 dialogs and drawers, v255 chart internals); token names
and values do not change in Part 1; touch rows stay 44px with 10px padding
and the touch-target rule is untouched; the Discord chart palette contract
still resolves from the same two CSS-only partials. Success is measured,
not asserted: every screenshot region at 390/820/1023/1024/1440px in both
themes, plus a coarse-pointer and a comfortable-density run, differs by at
most 0.1% of its pixels between `main` before the move and after it; no
component's compiled style crosses the unchanged 8kB budget; and for Part 2
the layout audit reports no sideways scroll and no touch target under 44px,
and the partner signs off a side-by-side before/after page.

## Architecture

- **Build (V252-3, V252-4).** `sass` becomes a direct devDependency at
  exactly `1.97.3`, the version `@angular/build ~21.2.21` pins. `angular.json`
  gets `inlineStyleLanguage: "scss"`, `stylePreprocessorOptions.includePaths:
  ["src/styles"]` and `"styles": ["src/styles.scss"]`. The test builder
  inherits `build.options` (`unit-test` sets no `buildTarget`); V252-3 probes
  it and adds options to `test` only if the probe fails.
- **Partials (V252-3, V252-4).** `src/styles/_palette.scss`, `_tokens.scss`
  (both CSS-only syntax, read by `scripts/dev/dump_tokens.py` and the TS
  resolver), `_motion.scss`, `_fonts.scss`; new `_breakpoints.scss`,
  `_mixins.scss`, and `_sb.scss` which forwards those two only.
  `src/styles.scss` `@use`s fonts, palette, tokens, motion in that order,
  then holds today's global rules.
- **Test helpers (V252-3, V252-5, V252-6).** `ui/testing/compile-scss.ts`
  compiles SCSS with `sass.compileString` and `loadPaths: ['src/styles']`
  (read with `readFileSync`, never `?raw`). `style-rules.ts` gains a `.scss`
  branch that compiles first, then parses (D7). `component-css.ts` gives a
  spec one component's compiled CSS whether its styles are still inline or
  already moved, so a spec switched to it never breaks across the move.
  `scss-rules.ts` holds the five new source-level rules.
- **Move (V252-7..V252-13).** `scripts/dev/v252_move_styles.py` extracts each
  `@Component`'s `styles:` into `<base>.component.scss`, writes `styleUrl`,
  rewrites media queries, transitions and shadows into mixins, adds
  `@use 'sb' as *;` when it emitted an `@include`, and runs prettier on the
  new file. It refuses any file with a `${` interpolation; the 12 such files
  move by hand first (V252-8). Five batches follow, each switching the specs
  that read its components' style text to `componentCss()`.
- **Proof (V252-2, V252-15).** `scripts/dev/ui_screenshot_diff.py`
  (Python Playwright + numpy port of pixelmatch) records HAR files on the
  before run and replays them on every later run, freezes the clock, masks
  live regions, crops per region and fails any region over 0.1%.
- **Refresh (V252-16..V252-19).** Token values per density and pointer
  context, the `--control-radius` → `--panel-inner-radius` swap, panel
  chrome on phone and the header divider, then the layout audit and the
  partner's side-by-side review.

## Global Constraints

- Python 3.11+; Node 22 (CI); Angular `@angular/build ~21.2.21`; vitest `^4.0.8`; `sass` devDependency **exactly `1.97.3`** (no caret, no tilde), and it moves whenever `@angular/build` is bumped.
- **D1:** tokens stay CSS custom properties; no SCSS `$variable` stands in for a token. The only `$` variables in the codebase are `$sm $md $lg $xl` in `_breakpoints.scss` (plus mixin parameters).
- **D2:** no SCSS colour function (`lighten`, `darken`, `mix`, `color.adjust`, …) anywhere.
- **D4:** Part 1 (V252-1..V252-15) changes **no pixel**. No token value, selector specificity or declaration order changes in Part 1; a mixin compiles to exactly the declarations it replaces.
- `_palette.scss` and `_tokens.scss` stay **CSS-only syntax**: `/* */` comments only, no `//`, no nesting, no `$`, no `@include`, no `@use`. The Navy block `:root[data-theme="navy"] {` stays un-nested with no `}` inside its comments.
- `_breakpoints.scss` is the only file with a breakpoint px value outside the two CSS-only partials; its `$sm/$md/$lg/$xl` equal `BREAKPOINTS` in `frontend/src/app/ui/breakpoints.ts` (`{ sm: 640, md: 1024, lg: 1440, xl: 1920 }`).
- Breakpoint mixins (V252-3, final names): `phone` `(max-width: 639px)`; `tablet-up` `(min-width: 640px)`; `tablet-down` `(max-width: 1023px)`; `desktop-up` `(min-width: 1024px)`; `touch` `(pointer: coarse), (max-width: 1023px)`; `fine-desktop` `(min-width: 1024px) and (pointer: fine)`; `below-wide` `(max-width: 1439px)`; `wide` `(min-width: 1440px)`; `below-xl` `(max-width: 1919px)`; `xl` `(min-width: 1920px)`; plus the five named extras `no-hover` `(hover: none)`, `tablet-only` `(min-width: 640px) and (max-width: 1023px)`, `tablet-landscape` `(min-width: 640px) and (orientation: landscape)`, `earnings-narrow` `(max-width: 720px)`, `tape-narrow` `(max-width: 640px)`.
- Mixins in `_mixins.scss` (V252-3, final names): `transition($props...)` → `transition: <p1> var(--transition), <p2> var(--transition), …` in argument order; `transition-list($entries...)` → `transition: <e1>, <e2>, …` verbatim (for `var(--dur-*)`, `linear` and mixed lists); `no-transition` → `transition: none`; `focus-ring` → `outline: 2px solid var(--accent); outline-offset: 1px;`; `panel($pad: false)` → `background: var(--panel-bg); border: var(--panel-border); border-radius: var(--panel-radius);` then `@include elevation(panel)`, plus `padding: var(--panel-pad)` only when `$pad: true`; `elevation($level)` → `box-shadow: var(--shadow-overlay)` for `overlay`, `box-shadow: var(--panel-shadow)` for `panel`, `@error` otherwise.
- Component style files are named `<base>.component.scss` beside `<base>.ts`; a `.ts` declaring more than one styled `@Component` gets `<base>.<selector minus the sb- prefix>.component.scss` per component. The four existing `styleUrl` files follow the same rule (`shell.css` → `shell.component.scss`, `tape.css` → `tape.component.scss`, `login.css` → `login.component.scss`, `scan-progress.css` → `scan-progress.component.scss`).
- Every spec reads source with `readFileSync(join(process.cwd(), …))`; `process.cwd()` is `frontend/`. Never `?raw` (the Angular compiler returns `''` for style imports).
- Every walking gate asserts a minimum file count (`toBeGreaterThan(N)` with N = 80% of the count measured when the assertion is written), so none passes on zero matches.
- The `anyComponentStyle` budget (`maximumWarning: 5kB`, `maximumError: 8kB`) is **never raised**. A component near it groups its `@include phone { … }` blocks into one per breakpoint.
- Frontend checks per task: `node frontend/scripts/ng-test.mjs frontend --include <spec>` (repeatable `--include`); Python: `python scripts/dev/testrun.py file <test>`. **No task runs the full suite or the whole frontend test run; CI does.**
- Browser work: Playwright only; credentials from `.env` (`ADMIN_USERNAME`/`ADMIN_PASSWORD`) loaded inside the script, never printed, echoed, logged or passed on a command line; a local instance is built from those `.env` values, never `admin/admin`.
- Every new or changed Python function stays under cyclomatic complexity 15 (`scripts/dev/complexity_gate.py`).
- Do not touch: `docs/superpowers/plans/2026-11-25-v249-*` beyond the one-line note (Handoff 11), `swingbot/core/**`, any colour or font value, `@keyframes` content.
- Each task commits in scoped commits on the plan's worktree branch; the controller reviews and merges.

## Parallelisation

Run strictly in id order, one task at a time. The partner's standing rule is
at most one subagent at a time, so part writers and task implementers are
dispatched serially in any case. Beyond that rule, the sequential edges are
real:

- V252-1 → everything: the start gate must pass (Handoff 10) before any move.
- V252-2 → V252-4: the before-shots must be captured on the unmoved tree.
- V252-3 → V252-4..V252-19: every later task compiles with its partials, mixins and `compileScss`.
- V252-4 → V252-5: the gates read the renamed partials.
- V252-5 → V252-6..V252-13: `componentCss`, the `.scss` branch of `styleRules` and `allStyleSources` are what the batches switch specs onto.
- V252-6 → V252-7: the move script emits exactly the mixins the rules require.
- V252-7 → V252-8..V252-13: the batches run the script; V252-8 reuses its `convert_css` for the hand moves.
- V252-9..V252-13 share spec files (`motion-css.spec.ts` `fallbackSites`, `breakpoint-guard.spec.ts` `EXEMPT`, `primitives.spec.ts` allow-lists, `radius.spec.ts` `PILLS`, `motion-home.spec.ts` names), so they are sequential although their component files are disjoint.
- V252-14 → V252-15: the proof runs on the final Part 1 tree.
- V252-15 → V252-16: Part 1 ships as its own release before Part 2 starts (spec § Rollback).
- V252-16 → V252-17 → V252-18 → V252-19: all edit `_tokens.scss`, `layout.ts`'s styles or `tests/charts/resolved_tokens.json`.

## Task ledger

| ID | Title | Part | Model | Files (C create, M modify, R rename, D delete) | Symbols for later tasks |
|---|---|---|---|---|---|
| V252-1 | Start gate script, style inventory, build-size baseline | 1 | sonnet | C `scripts/dev/frontend_start_gate.py`, C `tests/dev/test_frontend_start_gate.py`, C `scripts/dev/v252_style_inventory.py`, C `tests/dev/test_v252_style_inventory.py`, M spec (`## Results (Part 1)` inventory table) | `open_frontend_worktrees(main: str = "main") -> list[WorktreeDiff]` (`WorktreeDiff = NamedTuple(path: str, head: str, files: int)`), CLI exit 0 open / 1 blocked; `StyleBlock = NamedTuple(selector: str, start: int, end: int, text: str)`; `inline_style_blocks(ts_text: str) -> list[StyleBlock]`; `media_forms(css: str) -> Counter[str]`; `transition_forms(css: str) -> Counter[str]`; `unescape_template(text: str) -> str`; artefacts `logs/v252/inventory.md`, `logs/v252/build-before.txt` |
| V252-2 | Screenshot diff tool and the before-shots | 1 | sonnet | C `scripts/dev/ui_screenshot_diff.py`, C `scripts/dev/ui_screenshot_plan.json`, C `tests/dev/test_ui_screenshot_diff.py` | CLI `capture --label L [--base URL] [--record-har \| --replay-har] [--only ROUTE]`, `compare --before L1 --after L2` (exit 1 on any region > 0.1%), `review --before L1 --after L2` (writes `logs/v252-shots/review/index.html`); `diff_ratio(a: np.ndarray, b: np.ndarray, threshold: float = 0.1) -> float`; `SHOT_WIDTHS = (390, 820, 1023, 1024, 1440)`; `THEMES = ("graphite", "navy")`; `VARIANTS = ("base", "coarse", "comfortable")`; shots under `logs/v252-shots/<label>/`, HAR under `logs/v252-shots/har/`; label `before` captured here |
| V252-3 | `sass` devDependency, angular.json SCSS options, `_breakpoints`/`_mixins`/`_sb` partials, compile tests | 1 | sonnet | M `frontend/package.json`, M `frontend/package-lock.json`, M `frontend/angular.json`, C `frontend/src/styles/_breakpoints.scss`, C `frontend/src/styles/_mixins.scss`, C `frontend/src/styles/_sb.scss`, C `frontend/src/app/ui/testing/compile-scss.ts`, C `frontend/src/app/ui/scss-foundation.spec.ts` | `compileScss(source: string): string` (expanded CSS, `loadPaths: ['src/styles']`); `compileScssFile(srcRelPath: string): string`; the mixin names in Global Constraints |
| V252-4 | Rename the global CSS files to SCSS partials and move every reader | 1 | sonnet | R `frontend/src/styles.css`→`styles.scss`, R `frontend/src/styles/{palette,tokens,motion,fonts}.css`→`_{palette,tokens,motion,fonts}.scss`, M `frontend/angular.json`, M `frontend/src/app/ui/testing/resolve-token.ts`, M `frontend/src/app/ui/testing/theme-tokens.ts`, M every `frontend/src/**/*.spec.ts` naming those paths (git grep list in the task), M `scripts/dev/dump_tokens.py`, M `tests/dev/test_dump_tokens.py`, M `tests/dev/test_vendored_fonts.py`, M `tests/scripts/test_testrun_escalation.py`, C `frontend/chart-harness/tokens.scss`, M `frontend/chart-harness/index.html`, M `frontend/chart-harness/README.md`, M `frontend/.gitignore`, M comment/doc cites (brief §1 list) | `STYLE_FILES = ['src/styles/_palette.scss', 'src/styles/_tokens.scss']` (TS) and `(_STYLES / "_palette.scss", _STYLES / "_tokens.scss")` (Python); `src/styles.scss` opening `@use 'styles/fonts'; @use 'styles/palette'; @use 'styles/tokens'; @use 'styles/motion';` |
| V252-5 | Transitional gate readers: `.scss` walk, compile-then-parse, `componentCss`, widened breakpoint guard, min-file counts | 2 | sonnet | M `frontend/src/app/ui/testing/all-sources.ts` (+ `.spec.ts`), M `frontend/src/app/ui/testing/style-rules.ts` (+ `.spec.ts`), C `frontend/src/app/ui/testing/component-css.ts`, C `frontend/src/app/ui/testing/component-css.spec.ts`, M `frontend/src/app/ui/breakpoint-guard.spec.ts`, M `frontend/src/app/ui/motion-home.spec.ts`, M every spec looping over `allSources()` (min-count) | `allSources()` now also yields `.scss` files; `allStyleSources(): Source[]` (every `.scss` under `src/` incl. `styles/`); `styleRules(name, source)` `.scss` branch; `componentCss(tsSrcRelPath: string, selector?: string): string` (compiled CSS, sibling `.component.scss` if present else inline literal) |
| V252-5b | Own-walker specs read `.scss` with minimum file counts (breakpoint guard to all of `src/`, motion-home, spacing count, tokens gradient gate) | 2 | sonnet | M `frontend/src/app/ui/breakpoint-guard.spec.ts`, M `frontend/src/app/ui/motion-home.spec.ts`, M `frontend/src/app/ui/spacing.spec.ts`, M `frontend/src/app/ui/tokens.spec.ts` | none new; breakpoint-guard `EXEMPT` = `styles/_breakpoints.scss`, `shell/tape/tape.css`, `workspaces/watchlist/earnings-calendar.ts` |
| V252-6 | New source rules 1, 2, 3, 5 and the globals onto mixins | 2 | sonnet | C `frontend/src/app/ui/testing/scss-rules.ts`, C `frontend/src/app/ui/scss-rules.spec.ts`, M `frontend/src/styles.scss`, M `frontend/src/app/ui/elevation.spec.ts`, M `frontend/src/app/ui/primitives.spec.ts` | `rawMediaPx(name: string, scss: string): string[]`; `rawTransitions(name, scss): string[]`; `rawShadows(name, scss): string[]`; `cssOnlyViolations(name, scss): string[]`; `inlineStyles(name: string, ts: string): string[]` (rule 4, asserted in V252-14); each returns `"<name>:<line>"` offenders; homes in `RULE_HOMES` |
| V252-7 | One-shot move script with fixture tests | 2 | sonnet | C `scripts/dev/v252_move_styles.py`, C `tests/dev/test_v252_move_styles.py` | `MEDIA_TO_MIXIN: dict[str, str]`; `convert_css(css: str) -> tuple[str, bool]`; `scss_name(ts_path: Path, selector: str, styled_count: int) -> Path`; `move_file(ts_path: Path, dry_run: bool = False) -> list[Path]`; CLI `python scripts/dev/v252_move_styles.py <path-or-glob>... [--dry-run]` (exit 2 on a refused file) |
| V252-8 | Hand-move the 12 interpolating components | 2 | sonnet | M+C `frontend/src/app/ui/{bar-list,chart-tooltip,dot-plot,gauge,histogram,line-chart,market-value,position-price,share-bar,sparkline,strip-plot,waterfall}.ts` + `.component.scss`, M their specs | host bindings `--chart-stroke-w`, `--chart-stroke-thin`, `--chart-bar-gap` (unitless numbers from `SVG_CHART_TOKENS`) where a numeric constant was interpolated |
| V252-9 | Move batch 1: `ui/` files `a`–`k` | 3 | sonnet | M+C remaining `frontend/src/app/ui/[a-k]*.ts` + `.component.scss`, M their style-reading specs | none new |
| V252-10 | Move batch 2: `ui/` files `l`–`z`, `ui/chart`, `ui/data-table`, `ui/testing` | 3 | sonnet | M+C remaining `frontend/src/app/ui/[l-z]*.ts`, `ui/chart/**`, `ui/data-table/**`, `ui/testing/**` + `.component.scss`, M their specs | none new |
| V252-11 | Move batch 3: `shell/` incl. the four `styleUrl` CSS files | 3 | sonnet | M+C `frontend/src/app/shell/**/*.ts` + `.component.scss`, R `shell.css`, `tape/tape.css`, `login/login.css`, `scan-progress.css` → `.component.scss`, M shell specs, `motion-css.spec.ts`, `motion-home.spec.ts`, `breakpoint-guard.spec.ts` | none new |
| V252-12 | Move batch 4: workspaces analytics, dashboard, calendar, guide, reports, watchlist | 3 | sonnet | M+C those `frontend/src/app/workspaces/**/*.ts` + `.component.scss`, M their specs, M `breakpoint-guard.spec.ts` | none new |
| V252-13 | Move batch 5: workspaces system, trades, cancels, gallery, plans, research, risk, versions | 3 | sonnet | M+C those `frontend/src/app/workspaces/**/*.ts` + `.component.scss`, M their specs | none new |
| V252-14 | Close the move: rule 4, drop the `.ts` style readers, delete the one-shot scripts, build-size check | 4 | sonnet | M `scss-rules.spec.ts`, M `style-rules.ts` (+ spec), M `component-css.ts` (+ spec), M `all-sources.spec.ts`, D `scripts/dev/v252_move_styles.py`, D `tests/dev/test_v252_move_styles.py`, D `scripts/dev/v252_style_inventory.py`, D `tests/dev/test_v252_style_inventory.py`, M spec Results | `withChartTokens` deleted if unused; artefact `logs/v252/build-after.txt` |
| V252-15 | Part 1 proof and release: after-shots, per-region diff, results, ui patch | 4 | sonnet | M spec (`## Results (Part 1)`), M `VERSION.json`, M `swingbot/admin/version_history.json` | label `after-p1` shots; HAR set reused by V252-19 |
| V252-16 | Spacing and radius token values per context (§2.1) | 5 | sonnet | M `frontend/src/styles/_tokens.scss`, M `tests/charts/resolved_tokens.json`, M `frontend/src/app/ui/tokens.spec.ts`, M `frontend/src/app/ui/hit-area.spec.ts`, C `frontend/src/app/ui/spacing-contexts.spec.ts` | `--space-12`, `--space-16`, `--space-24`; `--panel-radius` 14px / 12px at `tablet-down`; `--panel-inner-radius` (8px, the spec's `--inner-radius`) |
| V252-17 | Replace `--control-radius` with `--panel-inner-radius` and delete it | 5 | sonnet | M the 38 files using `--control-radius` (git grep list in the task), M `_tokens.scss`, M `tests/charts/resolved_tokens.json`, M token/primitives/style-rules specs | `--control-radius` no longer exists |
| V252-18 | Panel chrome: phone edge-to-edge panels, header divider, nested corners, sticky check | 5 | sonnet | M `frontend/src/app/ui/layout.ts`'s panel `.component.scss`, M `frontend/src/app/ui/panel-header.component.scss`, M `frontend/src/app/ui/layout.spec.ts`, M `frontend/src/app/ui/elevation.spec.ts`, M `frontend/src/app/ui/primitives.spec.ts` | none |
| V252-19 | Part 2 acceptance: layout audit at five widths, new shots, partner side-by-side, flagged fix | 5 | sonnet | M `frontend/scripts/layout-audit.allow.json` only if an entry is justified, M spec (`## Results (Part 2)`), M the one flagged page's `.component.scss`, M `VERSION.json`, M `swingbot/admin/version_history.json` | label `after-p2` shots; `logs/v252-shots/review/index.html` |

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-11-26-v252-scss-foundation-and-spacing-refresh_1-tooling-and-foundation.md` | V252-1, V252-2, V252-3, V252-4 | Start gate, inventory and size baseline, screenshot tool and before-shots, Sass build and new partials, global file rename with every reader |
| 2 | `2026-11-26-v252-scss-foundation-and-spacing-refresh_2-gates-and-move-script.md` | V252-5, V252-6, V252-7, V252-8 | Transitional gates, rules 1/2/3/5, the move script, the 12 interpolating components |
| 3 | `2026-11-26-v252-scss-foundation-and-spacing-refresh_3-component-move.md` | V252-9, V252-10, V252-11, V252-12, V252-13 | The five scripted move batches with their spec switches |
| 4 | `2026-11-26-v252-scss-foundation-and-spacing-refresh_4-part1-close.md` | V252-14, V252-15 | Rule 4 and reader clean-up, build-size check, no-pixel proof, ui patch release |
| 5 | `2026-11-26-v252-scss-foundation-and-spacing-refresh_5-spacing-refresh.md` | V252-16, V252-17, V252-18, V252-19 | Part 2: token values, radius swap, panel chrome, audit and partner review |

## Handoff

Decisions the controller made from the brief on 2026-11-26 (1-13) and the index writer's resolutions (14-18); every part honours them.

1. **TS interpolations inside `styles:`** (12 files, brief §1). `${BREAKPOINTS…}` becomes the matching `_breakpoints.scss` mixin. `${SVG_CHART_TOKENS.x}` / `${CHART_CHROME.x}` become the CSS custom property the constant names (`var(${SVG_CHART_TOKENS.pos})` → `var(--pos)`). A numeric constant (`strokeWidth` 2, `strokeWidthThin` 1, `barGap` 2) stays a literal in TS (SVG attributes consume it) and is bound onto the host as a unitless custom property (`--chart-stroke-w`, `--chart-stroke-thin`, `--chart-bar-gap`), used in SCSS as `var(--chart-stroke-thin)` or `calc(var(--chart-stroke-thin) * 1px)`. Only if V252-8 finds no TS consumer of a numeric constant does it become a `_tokens.scss` token with the constant pointing at it. Specs asserting interpolated source text change in the same commit.
2. **`test-setup.ts` has no `?raw` CSS imports** (spec §1.2 is wrong). The real CSS readers are `ui/testing/resolve-token.ts` `STYLE_FILES`, `ui/testing/theme-tokens.ts`, the per-spec `readFileSync` calls, `tests/dev/test_dump_tokens.py` and `scripts/dev/select_tests.py` (whose prefix `frontend/src/styles/` still matches; only `tests/scripts/test_testrun_escalation.py`'s pinned names change).
3. **Chart harness** links raw CSS in a browser. Simplest fix: `frontend/chart-harness/tokens.scss` `@use`s the two partials; the README's run steps gain `npx sass --no-source-map chart-harness/tokens.scss chart-harness/tokens.css`; `index.html` links `./tokens.css` (git-ignored).
4. **`--inner-radius` is `--panel-inner-radius`**, which already exists at 8px. Part 2 adds no new name; V252-17 replaces every `--control-radius` use (38 files) with it, then deletes `--control-radius`. `--pill-radius` sites are never touched.
5. **Five media forms with no spec mixin** get named mixins: `no-hover`, `tablet-only`, `tablet-landscape`, `earnings-narrow` (720px), `tape-narrow` (640px). **Partner check:** `earnings-narrow` and `tape-narrow` are off the `BREAKPOINTS` grid; Part 1 keeps them as named mixins with behaviour unchanged, and any pixel change to them is a later spec's call.
6. `all-sources.spec.ts` pins ".ts/.css/.html only": V252-5 adds `.scss`.
7. `breakpoint-guard.spec.ts` walks `src/app` only: V252-5 widens it to all of `src/` and to `.scss`, exempting `styles/_breakpoints.scss` (pinned by the compile test instead).
8. **`sass` 1.97.3 is hoisted, not direct.** V252-3 adds it as a devDependency at exactly `1.97.3` so the specs' `import * as sass from 'sass'` resolves deterministically to the builder's compiler. This departs from the spec's "no separate pin" wording in letter only: the version is the builder's, and it must move with `@angular/build`.
9. **Screenshot tooling does not exist.** V252-2 builds `scripts/dev/ui_screenshot_diff.py` on Python Playwright (installed, already used by `scripts/dev/guide_layout_check.py`) with a numpy port of pixelmatch's YIQ colour distance (threshold 0.1), so no new npm dependency. `.env` credentials load in-script and are never printed. "Seeded fixtures" are HAR recordings: the `before` run records every `/api/` response per route; every later run replays them, so data cannot drift between runs. The clock is frozen with `page.clock`; empty states replay list endpoints as empty bodies and the error state fulfils a route with 500.
10. **Start gate:** on 2026-11-26, 12 of 13 worktrees are clean; `.claude/worktrees/2026-10-05-v132-admin-download-pileup` differs in 5 non-style files (`api/event-stream.ts`, its spec, `stores/{chart,market-index,tape}.store.ts`). **The partner must decide (merge, abandon, or rebase it after Part 1) before V252-4**, the first task that moves a style file. V252-1 re-runs the diff-based check and stops with `BLOCKED` while any worktree differs and the partner has not ruled.
11. **v249 overlap:** the controller adds one line to the v249 part 3 plan when this plan commits: "If v252 Part 1 has landed, `as-of-mark.ts` writes `as-of-mark.component.scss` via `styleUrl` and cites `styles/_tokens.scss`/`styles.scss`." If v249 lands first, its component is moved by the script with the rest.
12. No task runs the full suite (CI does). Frontend vitest runs only per file through `frontend/scripts/ng-test.mjs --include`.
13. At most one subagent at a time (partner's standing rule): part writers and implementers are dispatched serially.
14. **Rule 1 vs rule 5:** `_tokens.scss` and `_palette.scss` must stay CSS-only (rule 5, no `@include`), yet `_tokens.scss` holds the density/touch/phone `@media` blocks. Those two files are exempt from rule 1 and keep raw `@media` whose values the widened breakpoint guard pins to `BREAKPOINTS`. Spec §2.1's "`@include touch`" / "`@include phone`" labels are read as "the touch / phone context": V252-16 edits the raw `@media (pointer: coarse), (max-width: 1023px)` and `@media (max-width: 639px)` blocks.
15. **`panel` mixin and D4:** today's global `.sb-panel` only sets `box-shadow`, and the visible chrome sits on `layout.ts` `.panel` (the same element carries both classes). The mixin emits background, border, radius and the panel elevation; `padding: var(--panel-pad)` only with `$pad: true`, because adding padding to `.panel` would move pixels. Global `.sb-panel` stays `@include elevation(panel)` only.
16. **No `--line` token exists.** The §2.1 header divider uses `--border`, the colour `header.ruled` already uses.
17. **Two releases.** V252-15 bumps `VERSION.json` ui patch and regenerates `swingbot/admin/version_history.json` (`python scripts/dev/build_version_matrix.py`); the controller merges and deploys Part 1 as its own image before V252-16 starts. `/close-out` resolves the Part 2 ui minor.
18. **Flagged routes in V252-19:** the task fixes at most one flagged page (one page per task, `ui-design.md`). If the partner flags more, the controller splits the remainder into a follow-up rather than pushing the ledger past 20.
19. **Results go into the spec**, as `## Results (Part 1)` (V252-1 inventory, V252-14 sizes, V252-15 diff summary) and `## Results (Part 2)` (V252-19).
20. **Ledger is now at the 20-task cap** (V252-5b added by the part 2 writer, 2026-11-26). No further `b` split is possible; a task that outgrows 20 KB is shortened by moving explanation into the Handoff, never by cutting code, or the controller asks the partner to split the plan.
21. **Controller fix:** V252-4 Step 8b widens `spacing.spec.ts`'s walker filter to `.scss` so V252-4's commit is green (it could no longer see `_tokens.scss` after the rename); V252-5b only adds that spec's minimum count.
22. **Part 2 writer's departures (accepted):** `_motion.scss` is exempt from rule 1 (its one raw `@media` stays, v252 only renames it; the guard still pins the value); V252-6 also edits `stat-strip.spec.ts`; numeric chart constants become host bindings, not tokens (`chart-theme.spec.ts` pins them as numbers); the min-file-count lives in `allSources()` (`MIN_SOURCES`); V252-5 exports `compileOwnScss`, `globalCss`, `ruleBody`, `componentCssOf`, `stylesLiterals` beyond the ledger.
23. **Part 3 writer's additions (accepted):** V252-12 Step 1 also makes `spacing.spec.ts`, `tokens.spec.ts` and `workspace-consistency.spec.ts` read the sibling `.component.scss` with minimum styled-file counts (56/15/28), as its own green commit; V252-12/13 rename entries in `headings`, `contrast`, `hit-area`, `primitives` (`PROMOTED_ALLOWLIST` → `trade-detail.component.scss`) and switch `vertical-centre.spec.ts`; negative checks copied from one-line text are rewritten with `\s*` so they can't pass on compiled CSS by default. V252-14 may drop `stylesOf`.
24. **Part 4 contract change (accepted):** from V252-14, `componentCssOf` reads only `styleUrl` and throws `/rule 4/` on inline `styles:`; `styleRules` returns `[]` for `.ts`; `withChartTokens` and `stylesLiterals` are deleted (V252-14 also edits `money-colour.spec.ts`, `type-gates.spec.ts`). V252-14 Step 5 closes part-3 gaps in `guide-link.spec.ts`, `page.spec.ts`, `toolbar.spec.ts` and `layout.spec.ts`. Part 5 tasks use `componentCss` only.
25. **Part 5 readings (accepted):** V252-19 Step 9 does the ui minor bump and regenerates `version_history.json` (so `/close-out` finds it applied). The phone token block sits below the touch block; the 12px panel corner is the one `@media (max-width: 1023px)` block tier 3 allows (`tokens.spec.ts` relaxed to exactly that); the header divider is a `sb-panel-header` bottom border, and `.body.tight` top padding goes 4→12 (8 on phone); edge-to-edge phone panels use a negative inline margin on `sb-panel` against the 14px shell gutter. `sb-chart-container` and `sb-figure-strip` are not edge-to-edge; V252-19's review may flag them. Coarse and comfortable runs come from screenshot variants plus `spacing-contexts.spec.ts` (the audit has no pointer/density switch).
