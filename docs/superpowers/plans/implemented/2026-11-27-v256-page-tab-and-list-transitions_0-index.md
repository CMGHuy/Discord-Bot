# v256 — Page, tab and list transitions: panels fade up, tabs slide, rows enter and leave without jumps (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** ui minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-11-27-v256-page-tab-and-list-transitions-design.md](../../specs/implemented/2026-11-27-v256-page-tab-and-list-transitions-design.md)
**Brief:** `.superpowers/briefs/2026-11-27-v256-page-tab-and-list-transitions.md` (§0 contradictions, §2 contracts from v252/v253, §3 current code, §6 hazards).
**Depends on:** plans v252 and v253 merged (v253 needs v252). V256-1 Step 1 stops with `BLOCKED` when a v252/v253 marker is missing. Order against v254, v255 and v257 is free (brief §7); whichever lands second rebases the shared files listed under Parallelisation.

## Goal

The partner asked for smoother transitions. Plan v253 gives the app a
route cross-fade and a loading bar, so moving between pages already feels
continuous. Everything inside a page is still abrupt: all panels pop in on
the same frame, a tab switch swaps one block of content for another with
no sense of which way the reader moved, a new row in a live table appears
with a jump, and a closed position leaves a hole in the list that snaps
shut a frame later. On a live book that last one matters most: rows move
under the reader's finger or cursor at the moment they are trying to read
or tap them.

Once this ships, a new route's page sections fade up 8px in order
(header, scope, figures, main, side), 60ms apart and never more than
300ms in total. A tab strip has one indicator that slides to the chosen
tab, and the tab's content slides in 16px (12px on a phone) from the side
the reader moved towards, inside a container that clips so the page never
scrolls sideways. In the live tables (open positions, trades, risk,
watchlist, ticker detail) a new row slides down 6px with a brief mint
tint, and a removed row fades while its height closes, so the rows below
glide up instead of jumping. A figure that changes value on a later
update glows softly mint (up) or coral (down) for the same 900ms as its
count. Under the operating system's reduced-motion setting the movement
goes away (content swaps, rows appear and vanish at once, the indicator
jumps) while the colour cues stay.

How it works: all of it is CSS keyframes in v253's `_motion.scss` plus
Angular 21's native `animate.enter`/`animate.leave` hooks; no
`@angular/animations`. Page entry keys off v253's
`RouteLoadingService.entering`, so background refreshes and same-URL
reloads never animate. Tabs share one indicator helper and one
`sbTabSlide` directive. `sb-data-table` gains an opt-in `rowMotion` input
and animates only rows that are new or gone relative to its previous
render of the same set, so first loads, page changes, sorting and scope
changes stay still. What it leaves alone: the route cross-fade, loading
states and attention cues (v253), dialogs, drawers and toasts (v254),
chart draw-in (v255/v257), the existing count-up timing and the cell
price flash, and every server payload and trading rule.

Success is measured by the spec's tests passing task by task (stagger cap,
travel direction, one indicator element, row diff, collapse gate,
reduced-motion entries, glow only on later changes) and by the layout
audit at 390, 820, 1023, 1024 and 1440 showing no sideways overflow both
frozen and paused half-way through a page enter, a tab slide and a row
insert, with v252's screenshot compare showing no region over 0.1% once
motion has settled.

## Architecture

- **Page enter (V256-1).** `shell.html` binds `[attr.data-route-enter]`
  on `.workspace-content` to `routeLoading.entering()`. `_motion.scss`
  gives `[data-route-enter] sb-page > .slot` the `sb-enter-up` keyframe
  (opacity 0 → 1, `translateY(8px)` → 0, `var(--dur-enter)`,
  `backwards` fill) with `animation-delay: calc(var(--stagger) * N)` for
  the five slots in DOM order (`.bar` 0, `.scope` 1, `.kpis` 2, `.primary`
  3, `.secondary` 4; the cap `STAGGER_STEPS = 5` means no delay exceeds
  `5 × --stagger` = 300ms). `sb-section-tabs` (persistent shell chrome)
  is not a target.
- **Tab primitives (V256-2, V256-3).** `ui/motion/indicator.ts` holds the
  pure helpers (`travelOf`, `indicatorTransform`, `measureIndicator`).
  The indicator is one absolutely positioned `span.sb-indicator` inside
  the scrolling strip, base width 1px, moved by
  `transform: translateX(<left>px) scaleX(<width>)`; it gets the class
  `ready` after its first measure, and only `.sb-indicator.ready`
  transitions (`transform var(--dur-slow) var(--ease-out)`, rule in
  `_motion.scss`), so it never slides in from 0 on mount.
  `ui/motion/tab-slide.ts` is the `[sbTabSlide]` directive: its host is
  the clip container (`.sb-tab-slide { overflow: clip;
  overflow-clip-margin: var(--space-10) }`, `--slide-dx: 16px`, 12px on
  phone); on a change of its active key it sets `data-travel` and
  restarts `sb-slide-from-right`/`sb-slide-from-left` on its element
  children.
- **Tab components (V256-4, V256-5).** `TabBar` gets an underline
  indicator (replacing the per-tab `border-bottom` accent), `Segmented`
  and `SectionTabs` get a filled pill indicator (replacing `.current`'s
  `background: var(--accent-soft)`); all three re-measure on their
  existing `ResizeObserver` or on `afterRenderEffect`.
- **Tab call sites (V256-6 … V256-10).** `sbTabSlide` wraps the tab body
  only (never the strip) in Analytics, Reports, System, Watchlist, Trade
  detail, the dashboard's positions table and market movers, and the
  calendar day's breakdown. `sb-segmented` call sites are filters that
  refetch: the pill slides, the content does not.
- **List motion (V256-11 … V256-15).** `_motion.scss` adds `sb-row-in`
  (transform/opacity), `sb-row-tint` (background-position sweep of a
  mint gradient) and `sb-row-out` (`grid-template-rows: 1fr → 0fr` plus
  opacity, the only collapse keyframe). `ui/data-table/row-motion.ts`
  holds `rowMotionDiff` (pure), `playRowEnter`, `foldForLeave` and
  `playRowLeave` (built on v168's `playExit`). `DataTable.rowMotion`
  (default `false`) drives `(animate.enter)` and `(animate.leave)` on
  `tr.row`, `tr.expansion` and `li.compact-row`; the diff is a
  `linkedSignal` over the shown keys, so only a live change (old and new
  sets overlap) animates. Five live tables opt in; the gallery gets a
  demo with Add/Remove buttons that the layout audit drives.
- **Value glow (V256-16).** `CountUp` adds `count-glow-up` /
  `count-glow-down` on its host for every later value change (motion on
  or off), removed at `animationend`, on the next change and on destroy.
  The keyframes animate `filter: drop-shadow(...)`.
- **Audit and release (V256-17, V256-18).** `layout-audit-lib.mjs` gains
  `MID_MOTION_CASES` and pure helpers; `layout-audit.mjs` gains
  `pauseCssAnimations` and an `auditMotionMid` pass under v253's
  `--mid-transition`. Release runs the audit and v252's screenshot
  compare at the five widths and bumps ui minor.

## Global Constraints

- Angular `~21.2.21` (native `animate.enter`/`animate.leave`; the callback type is `AnimationCallbackEvent { target: Element; animationComplete: Function }` from `@angular/core`), vitest 4 via `ng test`, `sass` `1.97.3`, Node 22. **No `@angular/animations`.** No server change; nothing under `swingbot/**` is touched except `swingbot/admin/version_history.json` (V256-18).
- Post-v252 paths only: component styles in sibling `<base>.component.scss` via `styleUrl` (several components in one `.ts`: `<base>.<selector minus sb->.component.scss`, e.g. `ui/layout.tab-bar.component.scss`); never inline `styles:`; specs read styles through v252's `componentCss(tsSrcRelPath, selector?)`. Each task confirms the file name with `git ls-files` before editing.
- **All keyframes live in `frontend/src/styles/_motion.scss`** and are appended to the `KEYFRAMES` list in `ui/motion-css.spec.ts`. New keyframes animate only `transform`, `opacity`, `filter`, `clip-path`, `background-position`; the single exception is `sb-row-out` (`grid-template-rows`), named in `COLLAPSE_KEYFRAMES = ['sb-row-out']`. No `text-shadow`, `background-color`, `box-shadow`, `height` or `padding` in any new keyframe.
- Exactly **one** `@media (prefers-reduced-motion: reduce)` block (v253, `_motion.scss`); every new selector inside it starts with `:root `, and the comment above the block gains one line per new rule. Under reduced motion: fade-up, content slide and row slide → `none`; indicator transition → `none`; row removal is immediate (no fold); the mint tint and the count glow stay.
- No `will-change` is added by this plan anywhere (fills are `backwards` or the class comes off at `animationend`); V256-11 adds a gate test for that.
- Breakpoints only through v252's mixins (`phone` = `max-width: 639px`); transitions outside `_motion.scss` only through `@include transition(...)`/`transition-list(...)`.
- Budgets: `anyComponentStyle` 5kB warn / 8kB error, never raised. A task adding CSS to a `.component.scss` measures it first: `node frontend/node_modules/sass/sass.js --no-source-map --load-path=frontend/src/styles <file> | wc -c`.
- Test default is `MotionService.animate() === false` (v253); a spec that needs motion passes `provideMotion(true)`. TestBed skips `animate.enter/leave` unless `TestBed.configureTestingModule({ animationsEnabled: true, ... })`.
- Complexity < 15 for every function written or changed; keep new TS functions short (no TS complexity tool; the reviewer checks by eye).
- Every task updates the unit tests it affects and adds new ones (edge and empty cases). Per task: `node frontend/scripts/ng-test.mjs frontend --include <spec>` (repeatable `--include`), plus `npm --prefix frontend run build` when a `.component.scss` grows. **No task runs the full suite or the whole frontend run; CI does.**
- After any regex edit, `grep -cP "\x08" <files>` must print 0 (literal-backspace trap).
- Browser work: Playwright only; `.env` `ADMIN_USERNAME`/`ADMIN_PASSWORD` loaded inside the script, never printed, echoed or logged; never `admin/admin`. Every UI change is checked at 390, 820, 1023, 1024 and 1440.
- Do not touch: the route cross-fade rules, `sb-load-bar`, the attention directive and its CSS (v253), dialog/drawer/toast motion (v254), chart draw-in (v255/v257), `COUNT_MS`, `RouteEntryService`, `[sbFlash]`.
- Commit in scoped commits on the plan's worktree branch; the controller reviews and merges.

## Review Focus

1. A background refresh, a same-URL reload, a first table load, a page or sort change and an analytics scope change animate nothing (V256-1, V256-13).
2. Removing a row mid-animation, or re-rendering the table while a row leaves, ends with the row gone, no half-faded row, the filler rows correct and no `will-change` left (V256-12, V256-13).
3. A tab slide never widens the page at 390px, and the indicator does not slide in from the left edge on first paint (V256-3, V256-4, V256-17).
4. Under OS reduced motion only colour moves: the tint and the glow stay, everything else swaps (V256-1, V256-2, V256-11, V256-16).

## Parallelisation

Run strictly in id order, one task at a time (partner's standing rule: one
implementer at a time). Sequential edges:

- v252 + v253 merged → V256-1 (dependency check; `entering`, `_motion.scss`, the reduced-motion block, `componentCss`).
- V256-1 → V256-2 → V256-11 → V256-16: each appends keyframes and reduced-motion lines to `styles/_motion.scss` and edits `ui/motion-css.spec.ts` (`KEYFRAMES`, block entries); one writer at a time on both files.
- V256-2 → V256-3 → V256-4 → V256-5: the directive and the tab components consume `indicator.ts` and the `.sb-indicator`/`.sb-tab-slide` rules.
- V256-3 → V256-6 … V256-10: every call site imports `TabSlide`. V256-6 … V256-10 touch disjoint files and have no contract between them, but stay serial under the one-implementer rule.
- V256-9 → V256-14: both edit `workspaces/dashboard/positions-table.ts` + spec.
- V256-11 → V256-12 → V256-13 → V256-14 → V256-15: CSS classes → helpers → `DataTable.rowMotion` → call sites → gallery demo.
- V256-15 → V256-17: the audit's list-insert case clicks the gallery demo's `Add row` button.
- V256-1 … V256-17 → V256-18 (release reads every result).
- Files other plans also edit (whichever merges second rebases): `_motion.scss` + `motion-css.spec.ts` (v254 V254-3, v257 V257-0), `ui/layout.ts` (v254 V254-9/11/11b), `data-table.ts` (v254 V254-15), `positions-table.ts`, `trades.ts`, `trade-detail.ts` (v254, v255), the layout-audit files (v254 V254-18, v255 V255-15/15b, v257 V257-5..5c), `VERSION.json` + `version_history.json`. V256-17 adds only new exports and its own `describe` blocks so it rebases cleanly.

## Task ledger

| Id | Title | Part | Model | Files (C create, M modify) | Creates for later tasks |
|---|---|---|---|---|---|
| V256-1 | Dependency check; page enter: route sections fade up in order | 1 | sonnet | M `frontend/src/app/shell/shell.html` + `shell/shell.spec.ts`, M `frontend/src/styles/_motion.scss` (`sb-enter-up`, stagger rules, reduced line), M `frontend/src/app/ui/motion-css.spec.ts` | `[attr.data-route-enter]` on `.workspace-content` (`''` while `RouteLoadingService.entering()`, else absent); keyframe `sb-enter-up`; `STAGGER_STEPS = 5` (const in `motion-css.spec.ts`) |
| V256-2 | Indicator helpers; indicator and slide CSS | 1 | sonnet | C `frontend/src/app/ui/motion/indicator.ts` + `indicator.spec.ts`, M `styles/_motion.scss` (`.sb-indicator`, `.sb-indicator.ready`, `.sb-tab-slide`, `sb-slide-from-left`, `sb-slide-from-right`, reduced lines), M `ui/motion-css.spec.ts` | `type Travel = 'left' \| 'right'`; `travelOf(previous: number, next: number): Travel \| null` (null when either < 0 or equal); `indicatorTransform(box: IndicatorBox): string` → `translateX(<left>px) scaleX(<width>)`; `interface IndicatorBox { left: number; width: number }`; `measureIndicator(active: HTMLElement \| null): IndicatorBox \| null` (`offsetLeft`/`offsetWidth`; null for null or width 0); classes `sb-indicator`, `ready`, `sb-tab-slide`, `slide-left`, `slide-right`; CSS var `--slide-dx` |
| V256-3 | `sbTabSlide` directive: clip container, travel, restart | 1 | sonnet | C `frontend/src/app/ui/motion/tab-slide.ts` + `tab-slide.spec.ts` | `TabSlide` (selector `[sbTabSlide]`, `sbTabSlide = input.required<string>()` active key, `slideOrder = input.required<readonly string[]>()`, host class `sb-tab-slide`, host attr `data-travel` = last `Travel` or absent; first value never slides; unknown key = no slide) |
| V256-4 | `sb-tab-bar`: one sliding underline indicator | 1 | sonnet | M `frontend/src/app/ui/layout.ts` (`TabBar`), M (created by V252-10) `ui/layout.tab-bar.component.scss`, M `ui/layout.spec.ts` | `TabBar` template gains `span.sb-indicator.tab-indicator[aria-hidden=true]` inside `.tabs`; `TabBar.indicator: Signal<IndicatorBox \| null>` (protected); no public API change |
| V256-5 | `sb-segmented` and `sb-section-tabs`: one sliding pill | 1 | sonnet | M `frontend/src/app/ui/segmented.ts` + (created by V252-10) `ui/segmented.component.scss` + `ui/segmented.spec.ts`, M `frontend/src/app/shell/section-tabs.ts` + (created by V252-11) `shell/section-tabs.component.scss` + `shell/section-tabs.spec.ts` | `span.sb-indicator.segment-indicator` inside `.track` of both; `.current` loses its `background` (the pill carries `var(--accent-soft)`) |
| V256-6 | Analytics and Reports tab bodies slide | 2 | sonnet | M `frontend/src/app/workspaces/analytics/analytics.ts` + `analytics.spec.ts`, M `workspaces/reports/reports.ts` + `reports.spec.ts` | none |
| V256-7 | System and Watchlist tab bodies slide | 2 | sonnet | M `frontend/src/app/workspaces/system/system.ts` + `system.spec.ts`, M `workspaces/watchlist/watchlist.ts` + `watchlist.spec.ts` | none |
| V256-8 | Trade detail tab body slides (strip stays put) | 2 | sonnet | M `frontend/src/app/workspaces/trades/trade-detail.ts` + `trade-detail.spec.ts` | none |
| V256-9 | Dashboard: positions-table lifecycle tabs and market movers slide | 2 | sonnet | M `frontend/src/app/workspaces/dashboard/positions-table.ts` + `positions-table.spec.ts`, M `workspaces/dashboard/panels/market-movers.ts` + `market-movers.spec.ts` | none |
| V256-10 | Calendar day breakdown slides | 2 | haiku | M `frontend/src/app/workspaces/calendar/day/calendar-day.ts` + `calendar-day.spec.ts` | none |
| V256-11 | Row motion CSS: `sb-row-in`, `sb-row-tint`, `sb-row-out`, collapse gate, no-`will-change` gate | 3 | sonnet | M `styles/_motion.scss` (keyframes, `.row-enter`, `.row-leave`, `.row-fold`, `.row-fold-inner`, `.row-fold .att-chip`, reduced lines), M `ui/motion-css.spec.ts` (`COLLAPSE_KEYFRAMES = ['sb-row-out']`, no `will-change` outside v253's list) | keyframes `sb-row-in`, `sb-row-tint`, `sb-row-out`; classes `row-enter` (600ms), `row-leave`, `row-fold`, `row-fold-inner` |
| V256-12 | Row motion helpers: diff, enter, fold, leave | 3 | sonnet | C `frontend/src/app/ui/data-table/row-motion.ts` + `row-motion.spec.ts` | `interface RowMotionDiff { live: boolean; entering: ReadonlySet<string>; leaving: ReadonlySet<string> }`; `EMPTY_ROW_DIFF: RowMotionDiff`; `rowMotionDiff(previous: readonly string[], next: readonly string[]): RowMotionDiff` (live iff both non-empty and they share a key); `ROW_ENTER_MS = 600`; `playRowEnter(el: Element): () => void` (adds `row-enter`, removes at `animationend` or after `ROW_ENTER_MS + 100`); `foldForLeave(el: HTMLElement): void` (wraps each `td`'s children, or an `li`'s, in `div.row-fold > div.row-fold-inner` carrying the measured padding and height; idempotent); `playRowLeave(el: HTMLElement, animate: boolean, done: () => void): () => void` (`foldForLeave` + `playExit(el, 'row-leave', animate, done)`; animate false = `done()` at once, no fold) |
| V256-13 | `sb-data-table` `rowMotion`: enter/leave hooks, live-only diff, filler hold, inert leaving rows | 3 | opus | M `frontend/src/app/ui/data-table/data-table.ts`, M (created by V252-10) `ui/data-table/data-table.component.scss` only if needed, M `ui/data-table/data-table.spec.ts` | `DataTable.rowMotion = input(false)`; protected `rowDiff` (`linkedSignal` over shown keys → `RowMotionDiff`), `leavingCount` (`linkedSignal`, decremented per finished leave), `onRowEnter(event: AnimationCallbackEvent, row: T): void`, `onRowLeave(event: AnimationCallbackEvent, row: T, counts = true): void` (protected, template-only; `tr.expansion` passes `counts = false`); `fillerRows` subtracts `leavingCount()` while `rowMotion() && motion.animate()` |
| V256-14 | Live tables opt in: positions, trades, risk, watchlist, ticker detail | 3 | haiku | M `frontend/src/app/workspaces/dashboard/positions-table.ts` + spec, M `workspaces/trades/trades.ts` + spec, M `workspaces/risk/risk.ts` + spec, M `workspaces/watchlist/watchlist.ts` + spec, M `workspaces/watchlist/ticker-detail.ts` + spec | `[rowMotion]="true"` on their `sb-data-table` |
| V256-15 | Gallery: row-motion and tab-slide demo (audit fixture) | 3 | sonnet | M `frontend/src/app/workspaces/gallery/gallery.ts` + `gallery.spec.ts` (+ its `.component.scss` only if needed) | gallery section `#motion-demo` with `button[data-demo=add-row]` (`Add row`), `button[data-demo=remove-row]` (`Remove row`), a `sb-data-table[rowMotion]` keyed by id, and an `sb-tab-bar` + `[sbTabSlide]` body |
| V256-16 | Count-change glow on `sbCountUp` | 4 | sonnet | M `frontend/src/app/ui/motion/count-up.ts` + `count-up.spec.ts` (new `describe` only; existing tests unchanged), M `styles/_motion.scss` (`sb-count-glow-up`, `sb-count-glow-down`, `.count-glow-up`, `.count-glow-down`), M `ui/motion-css.spec.ts` | `glowFor(previous: number \| null, value: number): 'count-glow-up' \| 'count-glow-down' \| null` exported from `count-up.ts`; classes `count-glow-up`, `count-glow-down` |
| V256-17 | Layout audit: mid-motion cases (page enter, tab slide, row insert) | 4 | sonnet | M `frontend/scripts/layout-audit-lib.mjs` + `layout-audit-lib.test.mjs`, M `frontend/scripts/layout-audit.mjs` | `MID_MOTION_CASES` (frozen: `{ id: 'page-enter' \| 'tab-slide' \| 'row-insert', route: string, animations: readonly string[] }`); `motionCaseShot(caseId, width, theme): string` → `<case>@<width>[-navy]-motion.png`; `motionMidFindings(raw, paused)`; driver `pauseCssAnimations(page, names, fraction)` → paused count, `auditMotionMid(page, kase, width, opts, limits)` run inside `--mid-transition` |
| V256-18 | Audit and screenshots at five widths, docs, results, release | 4 | haiku | M `frontend/scripts/layout-audit.allow.json` only if justified, M `docs/claude/ui-design.md` + M `AGENTS.md` (Codex mirror, one sentence), M `.claude/skills/ux-designer/SKILL.md` + `python scripts/dev/sync_codex.py` mirror (only if it cites the audit modes), M spec (`## Results`), M `VERSION.json`, M `swingbot/admin/version_history.json` | none |

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | [2026-11-27-v256-page-tab-and-list-transitions_1-page-enter-and-tab-primitives.md](2026-11-27-v256-page-tab-and-list-transitions_1-page-enter-and-tab-primitives.md) | V256-1 … V256-5 | Dependency check, page-enter stagger, indicator helpers and CSS, `sbTabSlide`, tab bar / segmented / section-tabs indicators |
| 2 | [2026-11-27-v256-page-tab-and-list-transitions_2-tab-call-sites.md](2026-11-27-v256-page-tab-and-list-transitions_2-tab-call-sites.md) | V256-6 … V256-10 | `sbTabSlide` on every tab body: Analytics, Reports, System, Watchlist, Trade detail, positions table, market movers, calendar day |
| 3 | [2026-11-27-v256-page-tab-and-list-transitions_3-list-motion.md](2026-11-27-v256-page-tab-and-list-transitions_3-list-motion.md) | V256-11 … V256-15 | Row keyframes and gates, `row-motion.ts`, `DataTable.rowMotion`, live tables opt in, gallery demo |
| 4 | [2026-11-27-v256-page-tab-and-list-transitions_4-glow-audit-release.md](2026-11-27-v256-page-tab-and-list-transitions_4-glow-audit-release.md) | V256-16 … V256-18 | Count-change glow, mid-motion layout audit, five-width run and release |

## Handoff

Decisions this index takes on the brief's open points (brief §0 numbers in brackets). Part writers follow them; a part that finds one wrong returns `BLOCKED`, never changes it silently.

1. **[0.1] No third gate exception.** The spec's "mint tint" is a `background-position` sweep: `.row-enter` paints `background-image: linear-gradient(to bottom, color-mix(in srgb, var(--pos) 18%, transparent) 50%, transparent 50%)` at `background-size: 100% 200%` and `sb-row-tint` moves `background-position` from `0 0` to `0 100%` over 600ms. The spec's count-change `text-shadow` becomes `filter: drop-shadow(0 0 6px var(--pos|--neg))` → `drop-shadow(0 0 0 transparent)`. Both pass v253's compositor gate unchanged; `COLLAPSE_KEYFRAMES = ['sb-row-out']` is the only gate edit. The tint sits on the `<tr>`/`<li>`, never on `tr > td`, so it never overrides v253's `tr.att-halo > td { animation }`. Opaque pinned cells (`.pin`, phone) hide the tint in that cell: accepted.
2. **[0.2, 0.3] Indicators.** `TabBar`: an underline bar (2px, `var(--accent)`) replaces the per-tab `border-bottom-color`; `.tab` keeps its transparent 2px border so heights do not change. `Segmented` and `SectionTabs`: a filled pill (`var(--accent-soft)`) behind the buttons; `.current` keeps its text colour only. Base width 1px with `transform-origin: 0 0` and `scaleX(width)`; the segment cells are square (the track's radius clips the ends), so scaling distorts nothing. Section tabs' content change is a route change (v253's cross-fade), so only their pill slides.
3. **[0.4] One entry signal.** Page enter reads `RouteLoadingService.entering` only. `RouteEntryService` is untouched; `MotionStarts` records nothing new.
4. **[3.4 timing] No first-frame flash.** The router creates the routed component and emits `NavigationEnd` in the same task; zoneless change detection renders both the new page and `data-route-enter` in the next render, and `backwards` fill holds slots at the `from` state through their delay. V256-1's browser step confirms there is no full-opacity frame; if there is one, the task returns `BLOCKED` with the trace rather than moving the trigger. The fade-up runs alongside v253's 260ms root cross-fade (the new snapshot is live), no extra delay. Panels rendered after `entering` ends (late `sb-async` data, a tab opened later) do not fade up.
5. **[0.5, 6.1, 6.2] Rows animate only on live changes.** `rowMotionDiff(previous, next)` is live only when both key lists are non-empty and share at least one key; then `entering` = next minus previous and `leaving` = previous minus next. A first render, a skeleton-to-table swap, a page change, a server sort that replaces the page, a scope change and a phone/desktop swap are not live (no shared key or no previous), so nothing animates. A key that changes during a refresh both leaves and enters: accepted (it is a real change of row identity). The diff is a `linkedSignal({ source: shownKeys, computation: (next, prev) => rowMotionDiff(prev?.source ?? [], next) })`, pure, no effect writes.
6. **[0.5] Enter is a callback, not a bound class.** `(animate.enter)="onRowEnter($event, row)"` calls `playRowEnter(event.target)` when `rowMotion()` and the row's key is in `rowDiff().entering`, and calls `event.animationComplete()` at once in every case (enter never blocks). The class is added regardless of `motion.animate()`, so the tint survives reduced motion while the block turns the slide off.
7. **[0.7, 0.8, 6.4] Leave folds imperatively.** `(animate.leave)="onRowLeave($event)"` sits on `tr.row`, `tr.expansion` and `li.compact-row`. Angular evaluates it at removal time, after `rowDiff` already reflects the new set: when `rowMotion() && motion.animate() && rowDiff().live`, `playRowLeave(target, true, done)`; otherwise `done()` at once. `foldForLeave` moves each cell's children into `div.row-fold > div.row-fold-inner` (inner gets the cell's computed padding and `min-height` = the cell's height; `tr.row-leave > td` is zeroed by CSS), so the `grid-template-rows` collapse works for table rows and compact cards without changing the steady-state DOM or any padding pin. The leaving row gets `inert` and `pointer-events: none`. `done` is `event.animationComplete` plus `leavingCount` decrement; `playExit`'s `EXIT_FALLBACK_MS` (300ms) guarantees removal even with no `animationend`. `sb-row-out` runs `var(--dur-slow)` (260ms) so it ends inside the fallback.
8. **[6.5] Filler hold.** While `rowMotion() && motion.animate()`, `fillerRows` subtracts `leavingCount()` (a `linkedSignal` over `rowDiff` that ADDS each diff's folding rows to the previous remainder, floored at 0; it counts only rows that will actually fold -- live diff, `rowMotion` on, `animate` on, read untracked -- and is decremented per finished leave; `onRowLeave` reads it first so every diff is counted under the gate of its removal), so a collapsing row is not joined by a new filler row until it is gone.
9. **[0.6, 6.15] Glow on every later change.** `glowFor(previous, value)` returns the class for `previous !== null && previous !== value` (up = `to > from`), applied in `render()` after the first value, whether or not the count animates, because spec §2 keeps the glow under reduced motion. The class is removed at `animationend`, before the next glow (removed, reflow, re-added) and in `cancel()`/destroy. The existing count-up specs stay byte-identical except v253's `provideMotion` form; new tests go in a new `describe`.
10. **[3.1 call sites] Content slide only where a tab swaps a branch.** Analytics, Reports, System, Watchlist and Trade detail wrap their `@switch`/`@if` tab body; the positions table wraps its `sb-async` (rows change on a tab switch); market movers wrap `ul.movers`; calendar day wraps `.table-wrap`. The 14 `sb-segmented` call sites are filters that refetch: pill only, no call-site change. The gallery's demos are rewired in V256-15.
11. **[6.10] Clip margin.** `.sb-tab-slide { overflow: clip; overflow-clip-margin: var(--space-10) }` keeps v253's 10px halo and focus rings visible and adds no scroll width; `overflow: clip` keeps `thead th { position: sticky }` working. Before wiring, V256-3 re-greps `position: fixed` under the tab bodies (none expected).
12. **Audit.** v253's default run already freezes animations at their end state, which covers the "frozen" half of the spec's layout test. V256-17 adds `MID_MOTION_CASES` run inside v253's `--mid-transition` mode (graphite only, no `--prune`): `page-enter` (navigate in-app to `/analytics`, pause `sb-enter-up`), `tab-slide` (on `/analytics`, click the second tab, pause `sb-slide-from-right`), `row-insert` (on `/ui`, the gallery's route in `app.routes.ts` -- there is no `/gallery` path -- click `Add row`, pause `sb-row-in`), each paused at `MID_TRANSITION_FRACTION` and checked with `overflow` and `offscreen` only.
13. **Version.** V256-18 bumps `VERSION.json` ui minor (no bot change) reading the current values at task time (v252 bumps twice, v253 once, v254/v255/v257 may have landed), regenerates `swingbot/admin/version_history.json` with `python scripts/dev/build_version_matrix.py`, and the close-out records `guide: no reader-visible change` (no guide `sources:` overlap, brief §1).
