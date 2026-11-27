# v253 — Motion, attention glow and loading states: smooth transitions, persistent cues for real-money events, never a blank table (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** ui minor, bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-11-26-v253-motion-attention-glow-and-loading-design.md](../specs/2026-11-26-v253-motion-attention-glow-and-loading-design.md)
**Brief:** `.superpowers/briefs/2026-11-26-v253-motion-attention-glow-and-loading.md` — its §0 corrections override the spec's counts and cites wherever they disagree (resolutions in the Handoff). The spec's `**Version:**` line (ui 1.51.0 · bot 2.20.2) is a forecast; V253-19 reads `VERSION.json` again.
**Depends on:** v252 ([index](2026-11-26-v252-scss-foundation-and-spacing-refresh_0-index.md)) fully merged — V253-1 stops with `BLOCKED` otherwise.

## Goal

The admin SPA moves too little and says too little when it matters. v195
(Graphite) stripped the page entrance, panel stagger and every glow; today a
first load shows grey pulse bars, a background refresh shows nothing at all,
and a stop that was hit while the partner was away looks exactly like a row
that is fine. There is also an in-app Motion switch (On/Reduced/Off, v168)
that defaults phones to Off. The partner asked for "more smooth transitions,
better loading state indication, glowing to catch attention", chose
"purposeful richer", and asked for the switch to go.

Once this ships, routes cross-fade (the in-page transitions — panel
stagger, tab slide, row insert and remove — moved to v256 at the spec
split, 2026-11-27). A
first load shows a shaped, shimmering skeleton under a thin top bar; a
refresh keeps the data on screen with a small spinner and an `as of
14:32:05` chip carrying the **price** time; an error after data keeps the
data, turns that chip amber and offers a 44px Retry. Real-money events —
entry filled, TP1/TP2, stop hit, gap through the stop (with its realised R),
plan expired — draw a steady 2px ring plus a text chip that stays until the
partner opens that position, so nothing is lost while away; a new alert gets
three halo pulses then a "new" dot; a position within 0.25R of its stop gets
a coral edge; a price older than the server's stale limit dims, but only
while the US market is open. Screen readers hear each event once, stops and
gaps assertively. The Motion switch is gone; the operating system's "reduce
motion" setting is honoured in CSS only.

The idea: one `MotionService.animate` signal replaces the switch; all
keyframes, the reduced-motion block and the two named animation exceptions
(box-shadow glow, grid-row collapse) live in `styles/_motion.scss` that v252
created; one root `AttentionService` owns a per-browser seen-store, the halo
queue and the event-to-cue mapping, and one `sbAttention` directive draws
every cue, so components write no glow CSS. `sb-async` is extended, not
replaced: `shape` becomes required, `size`, `refreshing`, `stale` and `asOf`
are added. The only server change is a read-only `close_reason` on each
trade row, because the client cannot tell a stop from an expiry or a manual
close today.

What it leaves alone: no trading rule, alert, sizing or exit logic changes;
dialogs, drawers, toasts (v254) and chart draw-in (v255) keep their motion;
the cell price flash and the count-up directive's timing stay; v249's
page-level "as of" mark (fetch time) is a separate element that this plan
neither builds nor replaces. Success is measured: every new behaviour has a
unit test (boundaries included: exactly 0.25R, exactly the stale limit, the
3-halo cap); the gates fail any `box-shadow`/`grid-template-rows` animation
outside `_motion.scss`, any `<sb-async` without `shape` and any second
`prefers-reduced-motion` block; and the layout audit at 390, 820, 1023, 1024
and 1440px reports no sideways scroll, both frozen and mid-transition (the route cross-fade).

## Architecture

- **Start gate (V253-1).** `scripts/dev/v253_start_gate.py` checks v252's
  merge markers, reports v249's state, re-derives the Motion-switch
  footprint and the event-source map into the spec's `## Results`.
- **Server (V253-2).** `swingbot/admin/api_v1/trades.py` adds
  `close_reason` (the last `status_history` transition's `reason` on a
  CLOSED/CANCELLED plan row, `null` on a legacy row, per Handoff 10) to
  every trade row. `TradeRow.close_reason?: string | null` on the client.
- **Motion switch removal (V253-3, V253-4, V253-5, V253-6).** The control
  and `data-motion` go first (V253-3); `MotionService` shrinks to
  `animate` with the `globalThis.__sbMotionTestDefault = false` test default
  (V253-4); the `[data-motion=…]` rules fold into one
  `@media (prefers-reduced-motion: reduce)` block in `_motion.scss` and the
  three gates that forbade it are inverted (V253-5); `--motion-scale` goes
  last and the duration tokens become plain values, plus `--dur-enter`,
  `--dur-glow`, `--stagger` (V253-6).
- **Loading (V253-7, V253-8, V253-9).** `sb-load-bar` (`ui/load-bar.ts`)
  is the 3px indeterminate bar used by `sb-async` and the shell; the
  skeleton shimmers by `background-position` and takes a `size`; `shape`
  becomes required at all 23 call sites with a coverage gate; `asyncInputs`
  reports `refreshing`, `stale` and the price-time `asOf`.
- **Route entry (V253-10).** `withViewTransitions` with
  `onViewTransitionCreated` (`routing/view-transitions.ts`) skips background
  refreshes and same-URL reloads; the shell's route overlay becomes a
  `sb-load-bar` with its own `view-transition-name`; `RouteLoadingService.entering`
  is exported for v256's panel stagger.
- **Attention (V253-11..V253-15, V253-13b).** `ui/attention/attention.ts` (pure cue
  functions), `attention.service.ts` (seen-store, announcements,
  off-screen registry), `halo-queue.ts`, `attention.directive.ts`
  (`[sbAttention]`), `attention-count.ts` and `market-chip.ts`; the CSS
  lives in `_motion.scss`. `sb-data-table` gains `rowAttention`; the
  dashboard positions table, the trades list, plan detail and the shell's
  awaiting section are wired.
- **Transitions** (page-enter stagger, tab slide, list insert/remove,
  count-change glow) moved to **v256** (spec split, 2026-11-27).
- **Release (V253-19).** Layout audit frozen and mid-transition at five
  widths, Guide paragraph, `VERSION.json` ui minor + bot patch,
  `version_history.json`.

## Global Constraints

- Angular `~21.2.21` (core and `@angular/build`), vitest `^4.0.8`, `sass` exactly `1.97.3` (v252); Python 3.11+; Node 22 (CI). **No `@angular/animations`**; insert/leave use the native `animate.enter`/`animate.leave` template attributes.
- All post-v252 paths: component styles in sibling `<base>.component.scss` (`styleUrl`, never inline `styles:` — `componentCssOf` throws `/rule 4/`); global partials `frontend/src/styles/_motion.scss`, `_tokens.scss`, `_palette.scss`, `_mixins.scss`, `_breakpoints.scss`, `_sb.scss`; `frontend/src/styles.scss`; `shell/shell.component.scss`, `shell/scan-progress.component.scss`. Specs read styles with `componentCss(tsPath, selector?)`, `allStyleSources()`, `compileScssFile()` (`ui/testing/component-css.ts`, `all-sources.ts`, `compile-scss.ts`) or `readFileSync(join(process.cwd(), …))`; never `?raw`.
- v252 bindings: tokens stay CSS custom properties (no `$var` for a token); no SCSS colour function; `_palette.scss`/`_tokens.scss` stay CSS-only syntax (`/* */` comments, no nesting, `$`, `@include`, `@use`); new component transitions use the `transition(...)`/`transition-list(...)` mixins; breakpoints only through the mixins (`phone`, `tablet-up`, `tablet-down`, `desktop-up`, `touch`, …); `anyComponentStyle` budget 5kB warn / 8kB error is never raised (measure `async.component.scss` and the `layout.ts` styles before adding to them).
- Tokens (spec §1): keep `--dur-instant` 90ms, `--dur-ui` 120ms, `--dur-base` 160ms, `--dur-slow` 260ms; add `--dur-enter: 450ms`, `--dur-glow: 1600ms`, `--stagger: 60ms` (cap 5 steps = 300ms). `--dur-count` 900ms and `--dur-draw` 1200ms become plain values too. `--motion-scale` is deleted.
- Animations move only `transform`, `opacity`, `filter`, `clip-path`, `background-position`. **Two named exceptions, both confined to `_motion.scss`:** glow rings animate `box-shadow`; list removal collapses via `grid-template-rows: 1fr → 0fr`.
- Exactly **one** `@media (prefers-reduced-motion: reduce)` block in the codebase, in `_motion.scss`: it sets the transform-based keyframes to `none` (slides, fade-up, count-up, view transition, shimmer sweep, halo expansion), makes the halo a static 2px ring, and keeps fades and colour flashes.
- Attention vocabulary (spec §2.1), final kinds: `new`, `filled`, `tp1`, `tp2`, `stop`, `gap`, `expired`, `near`, `stale`. Chips: `NEW`, `FILLED`, `TP1`, `TP2`, `STOP`, `GAP −1.4R` (U+2212 minus, one decimal, realised R from the fill price), `EXPIRED`, `NEAR`, `STALE 3m`; header chip `MARKET CLOSED`. Ring width 2px everywhere. Hover and buttons never glow.
- Persistent kinds (`new`, `filled`, `tp1`, `tp2`, `stop`, `gap`, `expired`) last until the row is **opened** (row activate, drawer or detail open) — never written on render. `near` and `stale` last while their condition holds.
- Near stop: open position (ACTIVE/PARTIAL), price fresh, stop present, distance to the working stop ≤ **0.25R** (inclusive) of the original risk. Stale: only while `MarketStatus.session === 'regular'`, age ≥ the threshold in Handoff 8 (inclusive), dim 0.55 opacity + dashed border.
- Halo: ×3 at `--dur-glow` each, at most **3** at once, only in the viewport (IntersectionObserver); priority stop = gap > tp1 = tp2 > filled > expired > new.
- Seen-store: `localStorage` key `sb.attention.seen`, a JSON array of `<kind>:<id>` strings, pruned to the last **500**, synced by the `storage` event, every access in try/catch.
- Live region: one polite and one assertive region in the shell; stop and gap go assertive; each event announced once per page load.
- Loading: top bar 3px, accent; shimmer `background-position` sweep 1.4s; refresh spinner 12px; Retry 44px tall on touch with `role="alert"` on the bar; the refresh chip wraps under the panel title on phone, never beside it.
- Transitions in this plan: the route cross-fade only (V253-10). The in-page transitions are v256's. Every animation ends in its final state if the element is removed or re-rendered mid-way.
- Every task updates the unit tests it affects and adds new ones (frontend and backend, empty and edge cases included) in the same commit set. Every UI change is checked at phone (390), tablet (820) and desktop (1440) widths, plus 1023/1024 for the boundary.
- Frontend checks per task: `node frontend/scripts/ng-test.mjs frontend --include <spec>` (repeatable `--include`); Python: `python scripts/dev/testrun.py file <test>`. **No task runs the full suite or the whole frontend run; CI does.**
- Browser work: Playwright only; credentials from `.env` (`ADMIN_USERNAME`/`ADMIN_PASSWORD`) loaded inside the script, never printed, echoed, logged or passed on a command line; a local instance is built from those `.env` values, never `admin/admin`.
- Every new or changed function stays under cyclomatic complexity 15 (`scripts/dev/complexity_gate.py` for Python; same style for TS). `trades.py` `_row_from_plan` is pinned at 15: add no branch to it.
- Do not touch: `swingbot/core/**`, any trading/exit/sizing logic, `docs/superpowers/plans/2026-11-25-v249-*`, `docs/superpowers/plans/2026-11-26-v252-*`, the cell price flash timing, `ui/motion/exit.ts` behaviour (v254), `DrawIn` behaviour beyond the `animate()` rename (v255).
- Each task commits in scoped commits on the plan's worktree branch; the controller reviews and merges.

## Parallelisation

Run strictly in id order, one task at a time (partner's standing rule: at
most one subagent at a time; part writers and implementers are dispatched
serially). The sequential edges are real:

- V253-1 → everything: the start gate must pass (v252 merged) before any edit.
- V253-2 → V253-11: `eventCue` reads `TradeRow.close_reason`. V253-2 touches only `swingbot/admin/api_v1/trades.py`, its tests and `models.ts`, so it is file-disjoint from V253-3..V253-10, but keep id order.
- V253-3 → V253-4: the shell and profile menu stop calling `MotionService.mode()`/`set()` before the service loses them.
- V253-4 → V253-5: the CSS fold assumes no TS writes `data-motion`; V253-4 rewrites `motion-css.spec.ts`'s TS-side imports that V253-5 then edits.
- V253-5 → V253-6: both edit `_motion.scss`, `_tokens.scss` comments and `tokens.spec.ts`; `--motion-scale` deletion is last by spec.
- V253-6 → V253-7: the shimmer keyframe and `async.component.scss` duration read the plain tokens.
- V253-7 → V253-8 → V253-9: all three edit `ui/async.ts`, `async.component.scss`, `async.spec.ts`; V253-8 and V253-9 both edit the 17 call-site files.
- V253-7 → V253-10: the route bar is `sb-load-bar`.
- V253-11 → V253-12 → V253-13 → V253-13b → V253-14 → V253-15: each consumes the previous one's exports (`AttentionCue`, `SbAttention`, `rowCue`/`MarketChip`, `AttentionCount`/`announce`/`offscreen`, `DataTable.rowAttention`).
- V253-12, V253-13 and V253-13b all edit `motion-css.spec.ts` or the attention files, so they are sequential.
- V253-19 then V253-19b last: they audit the final tree and bump the version.

## Task ledger

| ID | Title | Part | Model | Files (C create, M modify, D delete) | Symbols for later tasks |
|---|---|---|---|---|---|
| V253-1 | Start gate: v252 merged, v249 state, footprint and event-source map | 1 | sonnet | C `scripts/dev/v253_start_gate.py`, C `tests/dev/test_v253_start_gate.py`, M spec (`## Results` — footprint, event-source map, v249 state, trade-id check) | `v252_missing(root: Path) -> list[str]`; `v249_state(root: Path) -> str` (`"unbuilt"` / `"built"`); `motion_footprint(root: Path) -> dict[str, int]` (file → count of `MotionService`/`provideMotion`/`data-motion`/`--motion-scale`/`MotionMode`/`MotionState` refs); CLI exit 0 pass / 1 blocked; artefact `logs/v253/footprint.txt` |
| V253-2 | Bot patch: read-only `close_reason` on every trade row | 1 | sonnet | M `swingbot/admin/api_v1/trades.py`, M `tests/admin/test_api_v1_trades.py`, M `tests/admin/test_trades_golden_rows.py` (+ its golden data if it pins key sets), M `frontend/src/app/api/models.ts`, M any spec/test that pins the TradeRow key list (found by `git grep -n runner_exit_reason tests frontend/src`) | Python `_close_reason(plan: dict) -> str \| None`; row key `"close_reason"`; TS `TradeRow.close_reason?: string \| null` (values: `win`, `tp1_runner_tp2`, `loss`, `scratch`, `tp1_runner_be`, `tp1_runner_trail`, `expired`, `invalidated`, `gap_through_stop`, `open_through_stop`, `gap_no_reclaim`, `risk_cap`, `limit`, `trade_deleted`, `manual`, other strings pass through) |
| V253-3 | Remove the Motion control: profile menu, shell `data-motion` effect, `index.html` | 1 | sonnet | M `frontend/src/app/shell/profile-menu.ts` + `profile-menu.component.scss` + `profile-menu.spec.ts`, M `frontend/src/app/shell/shell.ts` + `shell.html` + `shell.spec.ts`, M `frontend/src/index.html` | `ProfileMenu` loses `motion` input, `motionChanged` output, `motionOptions`, `onMotion()`, `MOTION_OPTIONS`; `Shell` loses `motionMode`, `applyMotion`, `setMotion()`; no element carries `data-motion` |
| V253-4 | `MotionService` shrinks to `animate`; test default; every caller moves | 1 | sonnet | M `frontend/src/app/ui/motion/motion.service.ts` + `motion.service.spec.ts`, M `frontend/src/test-setup.ts`, M `ui/flash.ts`, `ui/motion/count-up.ts`, `ui/motion/draw-in.ts`, `ui/confirm-dialog.ts`, `ui/layout.ts`, M every spec naming `provideMotion`/`MotionMode`/`MotionState` (list in the task) | `MotionService.animate: Signal<boolean>`; `REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)'`; `MOTION_FIXED: InjectionToken<boolean \| null>`; `MOTION_TEST_DEFAULT_KEY = '__sbMotionTestDefault'` (test-setup sets `false`); `provideMotion(animate: boolean \| 'live'): Provider`; deleted: `MotionMode`, `MotionState`, `MOTION_MODES`, `MOTION_PREF_KEY`, `parseMotion`, `defaultMotion`, `mode`, `full`, `active`, `set` |
| V253-5 | One `prefers-reduced-motion` block in `_motion.scss` (`:root`-prefixed) and the motion-css/motion-home gates inverted | 2 | sonnet | M `frontend/src/styles/_motion.scss`, M the component `.component.scss` files holding `[data-motion=…]` fallbacks (`scan-progress`, `shell`, `data-table`, `chart-container`, `status-indicator`, `status-cell`, `spinner`, `button`), M `ui/motion-css.spec.ts`, M `ui/motion-home.spec.ts`, M `ui/tokens.spec.ts`, M `ui/button.spec.ts`, M `ui/spinner.spec.ts`, M `ui/scss-rules.spec.ts` + `ui/testing/scss-rules.ts` (allow-list line), M `styles/_tokens.scss` (D2 comment only) | `reducedMotionBlock(css: string): string` (exported helper in `ui/testing/style-rules.ts`, returns the one block's body or throws if 0 or >1); no `[data-motion` anywhere in `src/` |
| V253-5b | Delete the `[data-motion]` rules, plain `_motion.scss` durations, satellite gates and the browser check | 2 | sonnet | M `frontend/src/styles/_motion.scss`, M `styles/_tokens.scss` (comments only), M `ui/motion-css.spec.ts`, M `ui/motion-home.spec.ts`, M `ui/tokens.spec.ts`, M `ui/button.spec.ts`, M `ui/spinner.spec.ts`, M `ui/scss-rules.spec.ts` (+ `ui/testing/scss-rules.ts` only if it holds a `data-motion` literal), M `ui/data-table/data-table.ts` (comment) | no `[data-motion` and no `--motion-scale` read anywhere in `src/`, comments included |
| V253-6 | Plain duration tokens, `--dur-enter`/`--dur-glow`/`--stagger`, delete `--motion-scale` | 2 | sonnet | M `frontend/src/styles/_tokens.scss`, M `frontend/src/app/ui/async.component.scss`, M `ui/tokens.spec.ts`, M `ui/async.spec.ts`, M `tests/charts/resolved_tokens.json` (regenerated by `python scripts/dev/dump_tokens.py`), M `tests/dev/test_dump_tokens.py` if it pins the old values | tokens `--dur-enter: 450ms`, `--dur-glow: 1600ms`, `--stagger: 60ms`; `--dur-*`, `--dur-count: 900ms`, `--dur-draw: 1200ms` plain |
| V253-7 | `sb-load-bar`, shimmering shaped skeleton and the `size` input | 2 | sonnet | C `frontend/src/app/ui/load-bar.ts` + `load-bar.component.scss` + `load-bar.spec.ts`, M `ui/async.ts` + `async.component.scss` + `async.spec.ts`, M `styles/_motion.scss` (`sb-shimmer`, `sb-load-bar` keyframes; `sb-skeleton-pulse` deleted), M `ui/motion-css.spec.ts`, M `ui/motion-home.spec.ts` if it names keyframes | `LoadBar` (`sb-load-bar`, `label = input('Loading')`, `role="progressbar"`, no value); `export interface SkeletonSize { rows?: number; cols?: number; n?: number }`; `Async.size = input<SkeletonSize>({})`; `skeletonSize(shape: SkeletonShape, size: SkeletonSize): Required<SkeletonSize>` (defaults rows 6, cols 4, n 4) |
| V253-8 | `shape` required at all 23 call sites, `skeletonRows`/`skeletonCols` replaced by `size`, coverage gate | 3 | sonnet | M `ui/async.ts`, M `ui/async.spec.ts`, M `ui/async-coverage.spec.ts`, M the 17 call-site files (`workspaces/analytics/tabs/cancels.ts`, `calendar/calendar.ts`, `dashboard/dashboard.ts`, `dashboard/panels/equity-candles.ts`, `dashboard/positions-table.ts`, `gallery/gallery.ts`, `guide/guide.ts`, `plans/plan-detail.ts`, `reports/reports.ts`, `research/research.ts`, `risk/risk.ts`, `system/logs-tab.ts`, `system/settings-tab.ts`, `trades/trade-detail.ts`, `trades/trades.ts`, `versions/versions.ts`, `watchlist/watchlist.ts`) | `Async.shape = input.required<SkeletonShape>()`; `skeletonRows`/`skeletonCols` deleted; coverage helper `asyncTags(source: string): string[]` in `async-coverage.spec.ts` |
| V253-9 | Refresh in place and error after data: `refreshing`, `stale`, price-time `asOf`, Retry bar | 3 | sonnet | M `ui/async.ts` + `async.component.scss` + `async.spec.ts`, M every file binding `staleAsOf` (16 bindings in 15 files: the 9 first listed — `cancels.ts`, `calendar.ts`, `dashboard.ts`, `positions-table.ts`, `guide.ts`, `plan-detail.ts`, `reports.ts`, `research.ts`, `risk.ts` — plus `logs-tab`, `settings-tab`, `trade-detail`, `trades`, `versions`, `watchlist`) + their specs that assert the badge, M `workspace-consistency.spec.ts` (freshness regex), M `gallery.ts` + `gallery.spec.ts` (refreshing/stale demo states), M `positions-table.spec.ts` | `AsyncInputs { loading: boolean; error: string \| null; empty: boolean; refreshing: boolean; stale: boolean; asOf: string \| null }` (`staleAsOf` deleted); `asyncInputs<T>(source, opts: { isEmpty: (d: T) => boolean; priceTime?: (d: T) => string \| null })`; `priceClock(iso: string \| null): string \| null` (`HH:MM:SS` local); `Async.refreshing = input(false)`, `Async.stale = input(false)`, `Async.asOf = input<string \| null>(null)`; `.refresh-chip`, `.retry-bar` classes |
| V253-10 | Route top bar and view transitions | 3 | sonnet | C `frontend/src/app/routing/view-transitions.ts` + `view-transitions.spec.ts`, M `routing/route-loading.service.ts` + `route-loading.service.spec.ts`, M `app.config.ts`, M `shell/shell.ts` (imports `LoadBar`) + `shell.html` + `shell.component.scss` + `shell.spec.ts`, M `styles/_motion.scss` (`::view-transition-*` rules, `sb-route-spin` deleted), M `ui/motion-css.spec.ts` | `export function isBackgroundRefresh(info: unknown): boolean` (route-loading.service.ts); `RouteLoadingService.entering: Signal<boolean>` (true for `ROUTE_ENTER_MS` after a non-background `NavigationEnd`); `ROUTE_ENTER_MS = 750` (450 + 5 × 60); `onViewTransitionCreated(info: ViewTransitionInfo): void`; `view-transition-name: route-bar` |
| V253-11 | Attention core: cue functions, vocabulary, seen-store service | 4 | sonnet | C `frontend/src/app/ui/attention/attention.ts` + `attention.spec.ts`, C `ui/attention/attention.service.ts` + `attention.service.spec.ts` | `AttentionKind`; `ATTENTION_KINDS: readonly AttentionKind[]`; `PERSISTENT_KINDS: ReadonlySet<AttentionKind>`; `ATTENTION_PRIORITY: Record<AttentionKind, number>` (stop 5, gap 5, tp1 4, tp2 4, filled 3, expired 2, new 1, near 0, stale 0); `interface AttentionCue { kind: AttentionKind; id: string; chip: string; announce: string \| null; assertive: boolean }`; `seenKey(cue: Pick<AttentionCue, 'kind' \| 'id'>): string`; `eventCue(row: TradeRow): AttentionCue \| null`; `realisedR(row: TradeRow): number \| null`; `isGapStop(row: TradeRow): boolean`; `nearStopCue(row, status: MarketStatus \| null, nowMs: number, windowS: number): AttentionCue \| null`; `staleCue(row, status, nowMs, windowS): AttentionCue \| null`; `marketClosed(status: MarketStatus \| null): boolean`; `staleThresholdS(status: MarketStatus \| null, windowS: number): number`; `rowCue(row, status, nowMs, windowS): AttentionCue \| null`; `SEEN_STORE_KEY = 'sb.attention.seen'`; `SEEN_LIMIT = 500`; `AttentionService { seen: Signal<ReadonlySet<string>>; isSeen(cue): boolean; markSeen(cue): void; seedIfFirstRun(cues: readonly AttentionCue[]): void; visible(cue: AttentionCue \| null): AttentionCue \| null }`; moved to V253-13: `nearStopCue`, `staleCue`, `marketClosed`, `staleThresholdS`, `rowCue`; added: `CHIP_TEXT`, `formatR(r)`, `SeenStorage`, `ATTENTION_STORAGE` (InjectionToken, localStorage default, `null` when access throws), `parseSeen`, `pruneSeen` (part 4 writer) |
| V253-12 | Halo queue, `sbAttention` directive, glow CSS and the §2.3 gate | 4 | sonnet | C `ui/attention/halo-queue.ts` + `halo-queue.spec.ts`, C `ui/attention/attention.directive.ts` + `attention.directive.spec.ts`, M `ui/attention/attention.service.ts` + spec (queue + off-screen registry), M `styles/_motion.scss` (`.att*` rules, `sb-att-halo` keyframe), M `ui/motion-css.spec.ts`, M `ui/primitives.spec.ts`, M `ui/scss-rules.spec.ts` / `ui/testing/scss-rules.ts` (rawShadows home for `_motion.scss` `.att` rules) | `HALO_LIMIT = 3`; `class HaloQueue { request(key: string, priority: number, start: () => void): void; release(key: string): void; active(): readonly string[]; waiting(): readonly string[] }`; `SbAttention` (selector `[sbAttention]`, `sbAttention = input<AttentionCue \| null>(null)`, `kind = input<AttentionKind \| null>(null)`); host classes `att`, `att-<kind>`, `att-halo`, `att-dot`, `att-ring`, `att-edge`, `att-stale`; chip `span.att-chip`; `AttentionService.offscreen: Signal<ReadonlyMap<string, Element>>`, `offscreenIn(scope: Element): number`, `jumpTo(scope: Element): void`, `requestHalo(...)`, `releaseHalo(key)`; as written: `HALO_MS = 5000`, `AttentionService.hasHaloed(cue)`, `requestHalo(cue: AttentionCue, start: () => void)`, `releaseHalo(key: string, played: boolean)`; `offscreen`/`offscreenIn`/`jumpTo` move to V253-13b; `attention.service.spec.ts` not modified (halo slots tested via the directive spec); adds `styles/_motion.scss` to `RULE_HOMES.rawShadows` |
| V253-13 | Session and stale cues, `MARKET CLOSED` chip, the rest of the §2.3 gate | 4 | sonnet | M `ui/attention/attention.ts` + `attention.spec.ts`, C `ui/attention/market-chip.ts` + `.component.scss` + `.spec.ts`, M `ui/motion-css.spec.ts` (box-shadow/grid-template-rows animations only in `_motion.scss`, no box-shadow transitions elsewhere, ring colour tokens, inset 2px rings, no hover glow, halo + reduced-motion check, template-kind vocabulary scan) | `nearStopCue`, `staleCue`, `marketClosed`, `staleThresholdS`, `rowCue(…, seen?)` (order: near stop, unseen event, stale); `MarketChip` (`sb-market-chip`, reads `LiveValuesStore.status`, renders `MARKET CLOSED` while closed) |
| V253-13b | Off-screen count chip, announcements, shell live regions | 4 | sonnet | M `ui/attention/attention.service.ts` + spec (off-screen registry, announce), M `ui/attention/attention.directive.ts` + spec (registers off-screen, calls `announce`), C `ui/attention/attention-count.ts` + `.component.scss` + `.spec.ts`, M `shell/shell.ts` + `shell.html` + `shell.component.scss` + `shell.spec.ts` (two live regions) | `AttentionService.offscreen`, `setOffscreen`, `offscreenIn`, `jumpTo`, `announce(cue: AttentionCue): void`, `politeMessage: Signal<string>`, `assertiveMessage: Signal<string>`; `AttentionCount` (`sb-attention-count`, `scope = input.required<Element>()`, renders `N new ↓`, hidden at 0, 44px touch) |
| V253-14 | Attention helpers: `row-cue.ts`, `sbAttention` chip cell, `DataTable.rowAttention` | 5 | sonnet | C `ui/attention/row-cue.ts` + spec, M `ui/attention/attention.directive.ts` + spec, M `ui/data-table/data-table.ts` + spec (`rowAttention`), M `styles/_motion.scss` | `DataTable.rowAttention = input<((row: T) => AttentionCue \| null) \| null>(null)` |
| V253-14b | Positions table and trade drawer on `rowAttention`, the panel's header chips, the browser check | 5 | sonnet | M `workspaces/dashboard/positions-table.ts` + spec, M `workspaces/dashboard/trade-drawer.ts` + spec, M `workspaces/dashboard/dashboard.ts` + spec | positions-table `cueFor(row: TradeRow): AttentionCue \| null` |
| V253-15 | Wire the trades list, plan detail and the shell's awaiting section | 5 | sonnet | M `workspaces/trades/trades.ts` + spec, M `workspaces/trades/trade-detail.ts` + spec, M `workspaces/plans/plan-detail.ts` + spec, M `shell/live/live-awaiting-section.ts` + spec | none new |
| V253-19 | Layout audit freezes animations; `--mid-transition` route cross-fade check | 6 | sonnet | M `frontend/scripts/layout-audit.mjs` + `layout-audit-lib.mjs` + `layout-audit-lib.test.mjs` (`--mid-transition`, `transition` check) | CLI `node frontend/scripts/layout-audit.mjs [--mid-transition]` |
| V253-19b | Audit runs at five widths, screenshots, Guide paragraph, release | 6 | sonnet | M `frontend/scripts/layout-audit.allow.json` only if justified, M `docs/guide/07-trade-plan.md` (+ `reviewed_for`), M `tests/admin/test_guide_chapter_text.py`, M spec (`## Results`), M `VERSION.json`, M `swingbot/admin/version_history.json` | CLI `node frontend/scripts/layout-audit.mjs --widths 390,820,1023,1024,1440 [--mid-transition]` |

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-11-26-v253-motion-attention-glow-and-loading_1-gate-and-switch.md` | V253-1, V253-2, V253-3, V253-4 | Start gate and event map, `close_reason` bot patch, Motion control removal, `MotionService.animate` |
| 2 | `2026-11-26-v253-motion-attention-glow-and-loading_2-reduced-motion-and-skeleton.md` | V253-5, V253-5b, V253-6, V253-7 | The one reduced-motion block and gate inversions, plain tokens, `sb-load-bar` and the shimmering sized skeleton |
| 3 | `2026-11-26-v253-motion-attention-glow-and-loading_3-loading-and-route.md` | V253-8, V253-9, V253-10 | `shape` required at every call site, refresh/stale/price-time chip, route bar and view transitions |
| 4 | `2026-11-26-v253-motion-attention-glow-and-loading_4-attention-core.md` | V253-11, V253-12, V253-13 | Cue functions and seen-store, halo queue and directive, session/stale cues with the full glow gate and market chip |
| 4b | `2026-11-26-v253-motion-attention-glow-and-loading_4b-attention-shell.md` | V253-13b | Off-screen count chip, announcements and the shell's live regions (own file only for the 1500-line cap) |
| 5 | `2026-11-26-v253-motion-attention-glow-and-loading_5-attention-wiring.md` | V253-14, V253-14b, V253-15 | Positions table, trades list, plan detail and awaiting section wired to `sbAttention` |
| 6 | `2026-11-26-v253-motion-attention-glow-and-loading_6-release.md` | V253-19, V253-19b | Layout audit frozen and mid-transition (route cross-fade), Guide, release |

## Handoff

Partner decisions (1-3), the index writer's resolutions of the brief's §0
contradictions (4-14) and implementation readings (15-26); every part
honours them.

1. **Partner, 2026-11-27 — correction to spec §3 "v249 overlap".** The spec says the refresh chip "**is**" v249's as-of mark. It is not: the v253 per-panel refresh/stale chip (price time, inside `sb-async`) and v249's page-level `sb-as-of-mark` (fetch time, `PageMemoryService.served.fetchedAt`, inside `sb-page`'s heading) are **separate components and both stay**. Neither adapts its time semantics to the other. If v249 has landed when V253-9 runs, V253-9 checks that both render without overlap on a page that has both (phone: the mark is in the heading, the chip in the panel body). v249's golden harness strips `sb-as-of-mark`; the v253 chip renders only while `refreshing` or `stale`, so settled goldens never show it — if a V249-15 golden captures a refreshing state, add `.refresh-chip` to its strip list in the same task.
2. **Partner, 2026-11-26 (spec D1):** reduced motion is honoured only through the OS `prefers-reduced-motion` media query in CSS (and `MotionService.animate` reading the same query for TS-driven motion). No in-app switch, no stored preference. Today phones default to Off; after v253 phones animate unless the OS asks otherwise — the Guide paragraph (V253-19) says so.
3. **Partner, 2026-11-26 (spec D2):** fill/target/stop/gap/expiry cues persist until the position (or plan) is opened. No timed fade for them.
4. **Test default (brief C2).** `test-setup.ts` keeps the `globalThis` route: `(globalThis as Record<string, unknown>)['__sbMotionTestDefault'] = false;`, read by `MOTION_FIXED`'s root factory, because under `ng test` test-setup is a separate module copy and a TestBed provider there silently no-ops. `provideMotion(true | false | 'live')` stays as the per-spec override (`'live'` = follow `matchMedia`).
5. **`isBackgroundRefresh` (brief C3)** is exported as the module-level function it already is (`export function isBackgroundRefresh(info: unknown): boolean`), not a service member; `view-transitions.ts` imports it.
6. **`MotionService.active()` (brief C6)** maps to `animate()`: `confirm-dialog.ts` and `layout.ts` call `playExit(el, cls, this.motion.animate(), done)`. `full()` (count-up, draw-in) also maps to `animate()`. **Controller fix:** the cell price flash (`flash.ts`) does NOT map to `animate()`: spec §1 and Global Constraints keep colour flashes under OS reduced motion, and `animate()` reads that query. `flash.ts` drops its motion check entirely (the flash is colour only, always shown); specs that relied on the old `'off'` default to suppress flash classes assert or tolerate them explicitly instead. The `[sbFlash]` hosts `shell/tape/tape.spec.ts`, `workspaces/dashboard/dashboard.spec.ts`, `workspaces/gallery/gallery.spec.ts`, `workspaces/risk/risk.spec.ts` and `workspaces/trades/trades.spec.ts` make no exact-class or `MotionStarts` assertion on a flashing element (`grep -n "className\|classList).toEqual\|MotionStarts"` finds none), so they tolerate a `flash-up`/`flash-down` class with no edit; if one fails on a flash class in V253-4 Step 6, assert the class explicitly in that case, never re-pin motion to hide it.
7. **Footprint (brief C7)**: V253-1 re-derives the reader list into `logs/v253/footprint.txt` and the spec's `## Results`; V253-4's spec list is that output.
8. **Stale threshold (brief C10/§3).** The spec's "2 × the poll interval" maps to the server's own limit, `MarketStatus.stale_price_s` (set by `admin_refresh.stale_after_s("price", …)`), used inclusively (`age >= limit`). Only when it is `null` does the fallback `2 × windowS` apply, where `windowS` is the page's existing price window from `ui/age-hint.ts` (`DASHBOARD_PRICE_WINDOW_S = 15` for the dashboard, `PAGE_PRICE_WINDOW_S = 60` elsewhere). A row with `current_price_stale === true` is stale while the market is open regardless of age. No new poll constant. The spec test "STALE at exactly 2 × the poll interval" is written as "STALE at exactly the threshold" for both branches. `marketAgeLabel` (strict `>`) is not changed.
9. **Market session (spec D6).** `marketClosed(status)` is `status !== null && status.session !== 'regular'` — extended hours count as closed, matching `marketAgeLabel`'s `closed` tone. `status === null` (unknown) shows neither STALE nor MARKET CLOSED.
10. **§2.4 event sources and the bot patch (brief C9).** Client-visible today: `TradeRow.status` (`PENDING`, `ACTIVE`, `PARTIAL`, `CLOSED`, `CANCELLED`), `entry`, `stop_loss` (working stop), `risk_stop` (original), `exit_price`, `current_price`, `current_price_stale`, `price_as_of`, `direction`, `id` (= `plan_id` for `origin: 'plan'`). Missing: why a row closed or was cancelled. So the bot patch branch is taken: **`close_reason`** = the `reason` of the last `status_history` entry when the plan status is `CLOSED` or `CANCELLED`, else `null`; legacy rows (`origin: 'legacy'`) carry `null` (they never get a cue). It is computed by a helper called inside the dict literal, so `_row_from_plan` gains no branch. The map V253-11 implements:

    | Event | Source |
    |---|---|
    | New alert | `status === 'PENDING'` |
    | Entry filled | `status === 'ACTIVE'` |
    | TP1 | `status === 'PARTIAL'`, or `CLOSED` with `close_reason === 'win'` (no-TP2 plan closed whole at TP1) |
    | TP2 | `CLOSED` with `close_reason === 'tp1_runner_tp2'` |
    | Stop hit | `CLOSED` with `close_reason` in `loss`, `scratch`, `tp1_runner_be`, `tp1_runner_trail` (plan_manager `_STOPPED_REASONS`) and not a gap |
    | Gap through stop | a stop-hit row whose `exit_price` is beyond the working `stop_loss` by more than 0.01 (long: below, short: above); chip R = `(exit_price − entry) / (entry − (risk_stop ?? stop_loss))`, sign flipped for shorts |
    | Expired / invalidated | `status === 'CANCELLED'` (any reason) |
    | Near stop | open row (`ACTIVE`/`PARTIAL`) + fresh price + stop, distance rule above |
    | Stale | open row + market open + age rule (Handoff 8) |

    `CLOSED` with any other reason (`manual`, `timeout`, …) gets no cue. V253-1 confirms each source against code and records the table in the spec's `## Results`; a mismatch is a `BLOCKED:` for the controller, not a silent change.
11. **Id uniqueness (brief C11).** Seen keys use `TradeRow.id`, which is the `plan_id` (`str(uuid.uuid4())`, `swingbot/core/planning/builders.py`) on every plan-origin row, so it is unique across bot restarts. Leg rows of a split position share the plan id — the cue attaches to leg 0 only (`leg_index === 0`). V253-1 records the check.
12. **`resolved_tokens.json` (brief C8)** is regenerated by `python scripts/dev/dump_tokens.py` in V253-6 after the plain-value change (`"dur-base": "160ms"`, no `motion-scale` key), never hand-edited.
13. **Gate inversions (brief §2, §5).** `motion-home.spec.ts`'s "no `(prefers-reduced-motion` anywhere" becomes "exactly one, in `styles/_motion.scss`"; `tokens.spec.ts`'s "ignores the OS reduced-motion setting: no media block" becomes "the only reduced-motion block is in `_motion.scss`" and its `calc(Nms * var(--motion-scale))` pins become plain-value pins (V253-5 for the media test, V253-6 for the values); `primitives.spec.ts`'s "motion casts no shadow" gets a named carve-out for `.att*` selectors only (V253-12); `button.spec.ts` keeps forbidding `--glow-accent` in `_motion.scss` — attention rings use the existing `--accent`, `--pos`, `--neg`, `--warn` tokens, never `--glow-accent`; the `scss-rules` `rawTransitions` allow line for `[data-motion=off] * { transition: none !important; }` becomes the reduced-motion block's line (V253-5).
14. **Order deviation from spec §1.1 (steps 1-3).** The control goes first (V253-3), then the service (V253-4), because deleting `mode()`/`set()` breaks the shell and profile menu that call them; each commit stays green either way. Spec step 4 (`--motion-scale` last) is kept (V253-6). Between V253-3 and V253-5 the `[data-motion=…]` rules are inert (nothing writes the attribute), which only matters on the branch.
15. **Seen-store and the v21 "never localStorage" rule.** That rule governs persisted preferences (`PreferencesStore`); the seen-store is per-browser by spec §2.2, so `localStorage` is a stated carve-out, written in the service's doc comment. A stored `shell.motion` value in `ui_preferences` becomes inert: no migration, no read-time upcast (`schema-evolution.md`).
16. **First-run seeding (gap fill — controller check).** Without it, the first load after deploy would ring every historical CLOSED/CANCELLED row. `AttentionService.seedIfFirstRun(cues)` marks every current persistent cue as seen **only when the storage key is absent**; from then on only new events show. If storage throws, nothing is seeded and cues show until reload (spec).
17. **Chip placement.** `sb-async` cannot project into `sb-panel`'s header, so the refresh/stale chip is the first line of `sb-async`'s content: top-right (absolute, as today's `.stale-badge`) at `tablet-up`, its own line above the data at `phone` — i.e. under the panel title. `MARKET CLOSED` and the `N new ↓` count chip go into `sb-panel`'s existing `[panel-actions]` slot (which wraps on phone).
18. **Rings on table rows.** `box-shadow` on a `<tr>` is unreliable, so on table rows the ring paints on the row's cells (top/bottom inset shadows on every `td`, left on the first, right on the last); compact `<li>` cards and other hosts take it directly. The chip is appended into the first cell (`tr`) or the host (`li`, other elements).
19. **`staleAsOf` is replaced**, not renamed: `AsyncInputs`/`sb-async` gain `refreshing`, `stale` and `asOf` (price time only). `asyncInputs`'s `now` option goes (it fed the client-clock stamp). A page whose payload has no price time passes no `priceTime`, and its chip reads `updating` (refreshing) or `not updated` (stale) with no time — never the fetch time. The positions table reads `TradeCollection.prices_as_of`; others are wired in V253-9 only where the payload has a price field (`git grep -n "as_of" frontend/src/app/api/models.ts`).
20. **`sb-load-bar`** is one component for the `sb-async` first load and the shell's route bar (V253-7, V253-10). It sits on the shell's top edge with `view-transition-name: route-bar`, above `sb-scan-progress`'s strip; V253-10 checks both are visible together at all widths.
21. **Shimmer** (`sb-shimmer`, background-position, 1.4s) replaces `sb-skeleton-pulse`; under reduced motion the skeleton is a static tint.
22. **List removal** uses Angular 21's native `animate.leave` (no `@angular/animations`): compact cards collapse through a `grid-template-rows` wrapper; table rows collapse through a wrapper inside each cell. If a `row-leave` element is destroyed early, Angular removes it at `animationend` or the fallback; nothing is left half-faded.
23. **v252 interplay — files both plans touch** (v253 always edits the post-v252 form): `src/styles/_motion.scss` (v252 renames only; its `rawTransitions` allow line pins `[data-motion=off] *`, which V253-5 replaces), `src/styles/_tokens.scss` (V252-16/17 spacing and radius; v253 the `--dur-*`/`--motion-scale` lines), `tests/charts/resolved_tokens.json`, `ui/tokens.spec.ts`, `ui/motion-css.spec.ts`, `ui/motion-home.spec.ts`, `ui/spinner.spec.ts`, `ui/button.spec.ts`, `ui/primitives.spec.ts`, `ui/stat-strip.spec.ts`, `ui/toast-host.spec.ts`, `ui/scss-rules.spec.ts` + `ui/testing/scss-rules.ts`, `ui/async.ts` + `async.component.scss`, `shell/profile-menu.ts` + `profile-menu.component.scss`, `shell/shell.component.scss` (was `shell.css`), `ui/layout.ts` + its `.component.scss` (V252-17/18 panel chrome), `frontend/scripts/layout-audit.mjs` + `layout-audit.allow.json` (V252-19). `src/index.html` is v253 only.
24. **Budgets.** Before adding CSS to `async.component.scss` or `layout.ts`'s style file, the task measures the compiled size (`npx ng build` output or `compileScssFile`) and keeps it under 8kB; attention and motion CSS go to `_motion.scss` (global, not budgeted per component).
25. **Spec split (partner, 2026-11-27).** V253-13 outgrew 20 KB and its `b` row would have made 21 tasks, so the spec was split: §4's in-page transitions (old V253-16 page-enter stagger, V253-17 tab/segment slide, V253-18 list insert/remove and count-change glow) moved to **v256** (`docs/superpowers/specs/2026-11-27-v256-page-tab-and-list-transitions-design.md`); their ledger rows are in git history at 53ed2691 for v256's plan writer. The ledger is now 18 rows; V253-14, V253-15 and V253-19 keep their ids (no renumbering; ids 16-18 are retired). Handoff 22 (`animate.leave`) and the part 4 writer's `COLLAPSE_KEYFRAMES` (`'sb-row-out'`) note pass to v256. A task over 20 KB still moves explanation into this Handoff, never cuts code.
26. **Version.** V253-19 bumps `VERSION.json` ui minor and bot patch (V253-2 changed the payload) and regenerates `swingbot/admin/version_history.json` with `python scripts/dev/build_version_matrix.py`, reading the current versions at task time (v252 bumps ui twice before).
27. **Part 2 writer's decisions (accepted):** reduced-motion rules are `:root`-prefixed so they outweigh Angular's emulated component selectors; opacity/colour loops (bot-status halo blink, status pulses, earnings-week row blink, scan strip fade-in) keep running under OS reduced motion per spec §1; no component `.component.scss` holds a `[data-motion]` rule, so V253-5 edits only `_motion.scss`. **Controller fix:** V253-4 exempts `ui/motion/motion.service.ts` from motion-home's reduced-motion gate so its commit stays green until V253-5 replaces the gate.
28. **The V253-9 note (part 3 writer, accepted).** The chip shows the price time, never the fetch time. Dashboard, risk and calendar read `market_meta.as_of`; trades reads `prices_as_of`; the positions table reads `TradesStore.pricesAsOf()`; trade and plan detail read `market_meta.as_of ?? price_as_of`. Other pages pass no `priceTime` and their chip says `updating` / `not updated`. The chip is the first line of `sb-async`'s content: top-right from 640px (where `.stale-badge` was), its own line on phone; its spinner is `aria-hidden`. The Retry bar text is fixed ("Refresh failed. Showing the last data.") because `asyncInputs` keeps `error: null` while data is on screen, so no binding can blank the data. The Retry button uses `min-height: max(var(--control-h), var(--hit-min))` (44px on touch).
29. **The V253-10 note (part 3 writer, accepted).** Routes cross-fade through `withViewTransitions({ skipInitialTransition: true, onViewTransitionCreated })`; the hook skips a background refresh and any navigation whose path does not change (same-URL reload, filter or pager change), and `entering` skips the same cases. The 24px veil spinner becomes the 3px `sb-load-bar` on the sticky top bar's top edge; the scan strip stays at the bottom edge, and the workspace dim plus `inert` stay. The route label is announced from a polite `.route-status` region that is always in the DOM. Under OS reduced motion the cross-fade is dropped: `:root::view-transition-*(*)` goes in the block, and V253-5's `:root ` gate is widened to accept those selectors. Overflow mid-transition is measured in a real browser by V253-19's `--mid-transition` audit; V253-10's own browser step is manual, and since v201 resolvers beat the 1s threshold it forces the route bar from the console on a dev build (accepted as the three-width proof).

30. **The V253-8 shape map (controller ruling, 2026-11-27).** Spec §3/D4: each skeleton matches its content, so V253-8 picks the shape from what the panel renders, not a blanket `table`. Paths under `frontend/src/app/workspaces/`; line numbers are pre-v252; table sizes keep today's `skeletonRows`/`skeletonCols`. V253-8's script `logs/v253/shape-sites.py` holds the same map as data. Part 2's V253-7 browser step (3x4 skeleton in the gallery four-state demo) runs before V253-8 and is unaffected.

| File | Tag | Shape | Size | Reason |
|---|---|---|---|---|
| `analytics/tabs/cancels.ts` | :30 summary | panel | (default) | summary — already set, no edit |
| `calendar/calendar.ts` | :167 month | table | rows 6, cols 7 | grid |
| `dashboard/dashboard.ts` | :255 `performance-async` | tiles | n 6 | KPIs (six `sb-metric-card`s) |
| `dashboard/dashboard.ts` | :361 `activity-async` | table | rows 4, cols 3 | feed |
| `dashboard/dashboard.ts` | :367 `movers-async` | table | rows 4, cols 2 | list |
| `dashboard/panels/equity-candles.ts` | :193 `states` | figure | (none) | chart |
| `dashboard/positions-table.ts` | :64 | table | rows 3, cols 5 | table |
| `gallery/gallery.ts` | :501 four-state demo | panel | rows 3 | prose (`<p>Loaded content.</p>`) |
| `gallery/gallery.ts` | :890 announce demo | panel | (default) | demo — never loads |
| `guide/guide.ts` | :64 | panel | (default) | prose — already set, no edit |
| `plans/plan-detail.ts` | :183 | panel | rows 3 | cards |
| `reports/reports.ts` | :49 | panel | rows 8 | tabs |
| `research/research.ts` | :75 ledger | table | rows 10, cols 6 | table |
| `research/research.ts` | :89 registry | table | (default) | table (`sb-data-table`) — never loads |
| `risk/risk.ts` | :307 `heat-async` | panel | rows 6 | heat figure plus more panel content |
| `risk/risk.ts` | :480 `metrics-async` | tiles | n 5 | KPIs (`sb-stat-strip` of `metricTiles`) |
| `system/logs-tab.ts` | :121 | panel | rows 15 | log (`<pre>`) |
| `system/settings-tab.ts` | :59 | panel | rows 10 | form |
| `trades/trade-detail.ts` | :277 | panel | rows 3 | cards |
| `trades/trades.ts` | :399 | table | rows 12, cols 8 | table |
| `versions/versions.ts` | :69 | panel | rows 8 | timeline |
| `watchlist/watchlist.ts` | :288 tickers | table | rows 10, cols 4 | table |
| `watchlist/watchlist.ts` | :330 earnings | table | rows 5, cols 7 | grid |
31. **The V253-11 note (part 4 writer, accepted).** "First run" is decided once, when `AttentionService` starts (the storage key is absent at that moment); every `seedIfFirstRun` call during that page load seeds, so Part 5 callers seed with each source's first loaded rows only. `rowCue` (V253-13) takes an optional fifth argument `seen` and returns, in order: near stop, then an unseen event, then stale. `realisedR` puts the signed risk in the denominator, which flips the sign for shorts (Handoff 10's formula). Part 5 specs provide `ATTENTION_STORAGE` with a memory store so they never write jsdom's localStorage.
32. **The V253-12 note (part 4 writer; controller accepted the reading).** Every persistent kind gets the 3-pulse halo the first time it is visible in a page load, then rests: `new` as the dot, the others as the steady ring. This reconciles spec §2.1 (halo listed for a new alert) with §2.2 (halo-queue priority stop/gap > target > fill > expired > new, which only makes sense if those kinds halo). Steady rings are inset so a clipping table wrapper cannot cut them; only the `sb-att-halo` keyframes cast an outer shadow. V253-14's browser step checks rings, chips and halo at 390, 820 and 1440 and under emulated reduced motion, because no page renders a cue before Part 5. The `.att-chip` CSS assumes `--radius-sm`, `--text-chip`, `--space-4`/`--space-6` exist after v252; V253-12 verifies with `git grep` before use and uses the nearest v252 token if one was renamed.
33. **Part 4b.** V253-13b lives in `_4b-attention-shell.md` only because Part 4 would have passed the 1500-line cap; it is still Part 4 (same parallelisation and exit criteria).
34. **V253-13b additions (part 4 writer, accepted).** `ANNOUNCE_CLEAR_MS = 4000`: announcements made close together are joined with ". " in their region, and both regions clear after 4s with no new announcement. `jumpTo` scrolls to the first off-screen row in document order, smoothly only when `MotionService.animate()` is true. `AttentionCount` is a `button[sb-button] variant="chip"` with the global `.sb-hit` class (44px touch target). The shell's two `.att-live` regions share V253-10's visually hidden `.route-status` rule.
35. **Part 5 (V253-14) must** pass `AttentionCount` the panel element itself as `[scope]` (a template reference or `viewChild(…)().nativeElement`); put `sb-attention-count` and `sb-market-chip` in `[panel-actions]`; and run the browser check V253-12, V253-13 and V253-13b deferred: rings, chips, halo and both header chips at 390, 820 and 1440, and under emulated reduced motion.
36. **Part 6 split (part 6 writer, accepted).** V253-19 came to 27.6 KB, so it split: V253-19 is the audit tool change only, V253-19b the five-width runs, screenshots, Guide and release; the ledger is 19 rows. The default audit run now freezes every animation (finite ones finished, infinite ones such as shimmer and pulses cancelled, shots with `animations: 'disabled'`). `--mid-transition` loads `/dashboard` (`/trades` when the dashboard is the target), navigates in-app with `pushState` + `popstate`, catches the transition by wrapping `Document.prototype.startViewTransition`, pauses the `::view-transition-*` animations at 50% and re-measures overflow and offscreen only; a route whose cross-fade never ran fails the new `transition` check (added to `CHECKS`, so the CHECKS and countByCheck tests change). The mid run is graphite only, refuses `--prune`, and judges allow-list entries for its three checks only (`inScope` gains an optional `checks` argument). The Guide paragraph sits inside `## How a plan closes` (no new heading, `CH7_ANCHORS` unchanged) and is pinned in `tests/admin/test_guide_chapter_text.py`. A layout-audit finding on an app control makes V253-19b return `BLOCKED: layout audit findings on <n> pages`; only one more fix task fits under the 20-task cap. `/close-out` Step 5b adds `--mid-transition` to `ui-design.md` and the ux-designer skill/agent docs that cite `layout-audit.mjs`.
37. **Paused 2026-11-27 (partner: stop after V253-19b) — resume point.** Part 6 (V253-19, V253-19b) is complete. Part 5 holds V253-14 (17.5 KB) and V253-14b (15.4 KB), split by the part 5 writer for the 20 KB cap; the writer was stopped before **V253-15**, which is the only missing task. Resume with `plan-writer mode=part 5`, appending V253-15 after V253-14b (re-read both first for consistency), then `plan_lint.py` and commit "plan complete". The ledger is now 20 rows, at the cap: V253-15 must fit 20 KB without a `b` row (move explanation into this Handoff, never cut code), and a layout-audit `BLOCKED` from V253-19b (Handoff 36) has no free task slot. Fix tasks then need a follow-on plan or a partner ruling.
