# v257 — Analytics overview charts: drawdown you can scale, the R distribution in half-R bins, daily R for review (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** ui minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-11-26-v255-chart-visualizations-design.md](../specs/2026-11-26-v255-chart-visualizations-design.md) — §2 (Analytics overview) and §4's toolbar on the overview's equity pair. This plan is the second half of spec v255, cut from plan v255 when its ledger passed 20 tasks (controller, 2026-11-29).
**Sibling plan:** [2026-11-29-v255-chart-visualizations_0-index.md](2026-11-29-v255-chart-visualizations_0-index.md) — its Handoff is the source of the entries copied below.
**Brief:** `.superpowers/briefs/2026-11-29-v255-chart-visualizations.md` (§0.1, §0.7, §3.9, §3.11, §6 cover this half).
**Depends on:** plan v255 merged — the endpoints and their bodies (V255-3, V255-3b), the models, store panels and captions (V255-4), `sb-chart-toolbar` (V255-11), `sb-chart-fullscreen` (V255-12), the `TradeChart` `.plot` template (V255-9b). v252, v253 and v254 come with it. V257-0 Step 1 stops with `BLOCKED` when a v255 symbol is missing.

## Goal

The Analytics overview already shows an equity curve, a synced drawdown
pane, a longest-losing-streak fact and a histogram of R per trade. What it
does not show is the scale and the honesty a reader needs to judge them:
the drawdown is given only in R and money, so a −4R drawdown cannot be
read against the account; the histogram's whole-R buckets hide whether
most trades land at −1R or −0.5R; nothing says whether the average is
carried by one big winner, how many trades it rests on, which ledger it
counts, or that it is before fees and tax; and there is no way to look
back over which days the book gained or lost. The financial-advisor panel
made each of these a requirement (spec v255 §2).

Once this ships, the equity header reads `max DD −4.1R ($1,230 · 4.9%) ·
longest losing streak 6 · N=782 · main ledger`, flags weak-ledger trades,
greys out its judgement below 30 trades, haloes the latest point when it
changes, and offers fullscreen. The R distribution uses 0.5R bins from −2R
to +4R with open, counted outer bins, signed labels, mean and median
markers, the mean without the single best trade, and the basis
`realised, before tax; gross of fees`. A new daily-R heatmap shows
realised R by close day (weeks as columns on desktop, as rows on a phone),
capped by the 95th percentile only once there are 20 closing days, with
each day a button that opens a small panel of that day's trades and a
"Show these trades" link into the trades list.

How it works: plan v255 ships the server side (`/analytics/r-histogram`,
`/analytics/daily-r`), the store panels and the shared caption helpers;
this plan adds pure figure modules beside `overview.ts` (so the 510-line
tab gains wiring, not logic), extends `sb-histogram` with markers and
count labels, adds `sb-daily-r-heatmap` and `sb-daily-r-day-panel`, and
teaches the trades route to read `closed_from`/`closed_to`. It also adds a
one-time canvas draw-in to the overview lines and the fullscreen trade
chart. What it leaves alone: every server payload, the rest of the trade chart, the scope bar, every trading
rule. Success is the spec's overview tests passing task by task, the
layout audit of the overview at 390, 768, 1023, 1024, 1440 and 1920 with
no sideways page scroll and ≥44px touch targets, and the histogram's mean
and median matching the journal for the same scope.

## Architecture

- **Draw-in (V257-0, moved from v255).** A `'canvas'` shape on v168's
  `DrawIn`, used by `sb-time-series` and the unframed fullscreen `TradeChart`.
- **Equity (V257-1).** `equity-header.ts` computes the header text, the
  small-N and weak-ledger flags and the one-line text summary from
  `EquityCurvePoint[]`; `sb-time-series` gains `haloLast`; the panel gets
  a fullscreen-only `sb-chart-toolbar` and opens a second synced pair in
  `sb-chart-fullscreen`.
- **R distribution (V257-2).** `r-distribution.ts` turns
  `AnalyticsRHistogram` into bins, markers and captions; `sb-histogram`
  gains `markers` and `showCounts`; the overview stops reading
  `performance.distributions.r_multiples`.
- **Daily R (V257-3, V257-4).** `ui/daily-r-grid.ts` (pure grid, cap,
  labels) and `sb-daily-r-heatmap`; `sb-daily-r-day-panel` with the
  trades link; `trades.routes.ts` `queryFor` reads the close window.
- **Release (V257-5).** Overview layout audit and screenshots, ui minor.

## Global Constraints

- Angular `~21.2.21`, vitest `^4.0.8`, `sass` `1.97.3`, lightweight-charts `5.2`; Node 22. No `@angular/animations`. No server change in this plan.
- Post-v252 paths only: component styles in sibling `<base>.component.scss` via `styleUrl`; never inline `styles:`; specs read styles through v252's `componentCss(tsSrcRelPath, selector?)` / `compileScssFile(rel)`. A `.component.scss` that v252 creates is listed as `- Modify (created by V252-n):`, not `- Modify:`.
- Breakpoints only through the `_breakpoints.scss` mixins; TS reads `ViewportService.isPhone` and `ViewportService.finePointer` (V254-2); tests use `viewportStub(viewport, { finePointer })` (V254-2) and `provideMotion(true | false | 'live')` (V253-4).
- Exactly **one** `@media (prefers-reduced-motion: reduce)` block exists (V253-5, `_motion.scss`); rules go inside it. The halo is skipped when `MotionService.animate()` is false.
- Phone is `≤639px`. Touch targets ≥44px. No sideways page scroll at any width; the heatmap scrolls inside its own container on ≥640 only, starting at the latest week.
- Copy (spec §2, Handoff 4): basis `realised, before tax; gross of fees` (`R_BASIS_LABEL`, V255-4); small N `< 30` (`SMALL_N`) → `N=<n>, too few trades to judge`, markers greyed, bars and points still drawn; empty `No closed trades in this scope. Widen the dates or ledger.` (`EMPTY_SCOPE_TEXT`); weak ledger adds `includes weak-ledger trades (unvalidated)` (`WEAK_LEDGER_NOTE`); heatmap caption `Realised R by close day. Open trades are not included; a close day is not the day the trade was taken.` No streak language on the heatmap.
- R histogram (from V255-3): 14 bins whenever `n > 0` — open `< −2R`, twelve 0.5R bins, open `≥ +4R` — and `[]` when `n == 0`. Heatmap: P95 of |R| cap only at `closing_days ≥ 20`, else fixed `±3R`; legend states the cap; desktop/tablet cells ≥28px, phone cells ≥44px (five across on 390px).
- Loading and error use v253's shaped skeleton (`shape="figure"`) and error state with Retry; every chart has an accessible name and a one-line text summary; histogram and heatmap each carry a visually hidden data table.
- Complexity < 15 for every function written or changed.
- Every task updates the unit tests it affects and adds new ones (edge and empty cases included). Per task: `node frontend/scripts/ng-test.mjs frontend --include <spec>`. **No task runs the full suite or the whole frontend run; CI does.**
- Browser work: Playwright only; `.env` `ADMIN_USERNAME`/`ADMIN_PASSWORD` loaded inside the script, never printed, echoed or logged; never `admin/admin`.
- Do not touch: `swingbot/**`, the trade chart (`ui/chart/trade-chart.ts` and its modules; V257-0's `.plot` binding is the one exception), the plan files of v252–v255.
- Commit in scoped commits on the plan's worktree branch; the controller reviews and merges.

## Review Focus

1. Below 30 trades the mean/median markers and the header's judgement are greyed and the caption reads `N=<n>, too few trades to judge`, while bars and points still draw (V257-1, V257-2).
2. The heatmap's P95 cap applies only at ≥20 closing days and the legend text matches the scale in use (V257-3).
3. On a 390px phone the heatmap is week rows of five ≥44px buttons, newest on top, with no sideways scroll; on ≥640 it scrolls inside its container from the latest week (V257-3).
4. Each day button has an `aria-label` like `Fri 21 Nov, +2.4R, 3 trades` and opens the day panel; the trades link carries a UTC day window (V257-3, V257-4).

## Parallelisation

Run strictly in id order, one task at a time (partner's standing rule: one
implementer at a time). Sequential edges:

- Plan v255 merged → V257-0: dependency check, fullscreen, `.plot` template.
- V257-0 → V257-1: needs the endpoints, store panels, captions, toolbar and draw-in.
- V257-1 → 1b → 1c → 1d → V257-2 → 2b → V257-3 → 3b → 3c → 3d → V257-4: the module tasks feed the panel tasks (1b, 1d, 2b, 3d), which all edit `workspaces/analytics/tabs/overview.ts` + `overview.spec.ts`; V257-1 and 1c also edit `ui/chart/time-series.ts` after V257-0.
- V257-3d → V257-4 → 4b → 4c: the day panel opens from the heatmap's `daySelected` output.
- V257-0..V257-4c → V257-5 → 5b → 5c → 5d: the audit measures the final tree; V257-5 to 5c edit the same audit files as V255-15, which merged first.

## Task ledger

| ID | Title | Part | Model | Files (C create, M modify) | Symbols for later tasks |
|---|---|---|---|---|---|
| V257-0 | Canvas draw-in on first load | 1 | sonnet | M `frontend/src/app/ui/motion/draw-in.ts` + `draw-in.spec.ts`, M (created by V252-4) `frontend/src/styles/_motion.scss`, M `ui/motion-css.spec.ts`, M `ui/chart/trade-chart.ts` + spec, M `ui/chart/time-series.ts` + `time-series.spec.ts` | `DrawShape` gains `'canvas'` (class `sb-draw-in-canvas`, keyframe `sb-canvas-reveal`, `DRAW_IN_CANVAS_MS = 600`); `sb-time-series` draw key `time-series:<label up to its first comma>` |
| V257-1 | Equity header figures and the halo on the latest point | 2 | sonnet | C `frontend/src/app/workspaces/analytics/tabs/equity-header.ts`, C `frontend/src/app/workspaces/analytics/tabs/equity-header.spec.ts`, M `frontend/src/app/ui/chart/time-series.ts`, M (created by V252) `frontend/src/app/ui/chart/time-series.component.scss`, M `frontend/src/app/ui/chart/time-series.spec.ts` | `interface EquityHeader {text: string; weakNote: string \| null; smallN: boolean; summary: string}`; `equityHeader(points: readonly EquityCurvePoint[], streak: number \| null, ledger: LedgerScope, n: number, currency: string): EquityHeader`; `maxDrawdownFigures(points): {r: number; money: number; pct: number \| null} \| null` (magnitudes, never negative); `peakToTrough(values: readonly number[]): number`; `TimeSeries.haloLast = input(false)`; `lastPointMoved(prev, next): boolean`. |
| V257-1b | The equity panel reads the header, with loading, error and empty states | 2 | sonnet | M `frontend/src/app/workspaces/analytics/tabs/overview.ts`, M (created by V252) `frontend/src/app/workspaces/analytics/tabs/overview.component.scss`, M `frontend/src/app/workspaces/analytics/tabs/overview.spec.ts` | `OverviewTab` protected `header: Signal<EquityHeader>`, protected `emptyScopeText`; exported `EQUITY_DRAWDOWN_ABOUT`; overview classes `.equity-bar`, `.equity-head`, `.thin`, `.weak-note` (V257-1d puts the toolbar in `.equity-bar`; V257-2b and V257-3d reuse `.thin`). |
| V257-1c | Synced hover across the equity and drawdown panes | 2 | sonnet | M `frontend/src/app/ui/chart/time-scale-sync.ts`, M `frontend/src/app/ui/chart/time-scale-sync.spec.ts`, M `frontend/src/app/ui/chart/time-series.ts`, M `frontend/src/app/ui/chart/time-series.spec.ts` | `TimeScaleSync.registerCrosshair(chart: IChartApi, series: () => ISeriesApi<SeriesType> \| null): () => void`. Every pair bound to one sync shares its crosshair from now on; `overview.ts` needs no change. |
| V257-1d | The equity pair in fullscreen, behind a fullscreen-only toolbar | 2 | sonnet | M `frontend/src/app/workspaces/analytics/tabs/equity-header.ts`, M `frontend/src/app/workspaces/analytics/tabs/equity-header.spec.ts`, M `frontend/src/app/workspaces/analytics/tabs/overview.ts`, M (created by V252) `frontend/src/app/workspaces/analytics/tabs/overview.component.scss`, M `frontend/src/app/workspaces/analytics/tabs/overview.spec.ts` | `fullscreenPairHeights(viewportHeight: number): {equity: number; drawdown: number}`; `OverviewTab` protected `fullscreen = signal(false)`; DOM: the only `sb-chart-toolbar` on the closed overview is `.equity-bar sb-chart-toolbar`, the fullscreen is `.equity-panel sb-chart-fullscreen` holding a toolbar and `.fs-pair` with two `sb-time-series`. |
| V257-2 | R distribution figures; histogram markers and counts | 2b | sonnet | C `frontend/src/app/workspaces/analytics/tabs/r-distribution.ts`, C `frontend/src/app/workspaces/analytics/tabs/r-distribution.spec.ts`, M `frontend/src/app/ui/histogram.ts`, M `frontend/src/app/ui/histogram.spec.ts`, M (created by V252) `frontend/src/app/ui/histogram.component.scss` | `binLabel(b: RHistogramBin): string`; `rPosition(r: number, bins: readonly RHistogramBin[]): number`; `rDistribution(h: AnalyticsRHistogram \| null, ledger: LedgerScope): RDistribution \| null`; `interface RDistribution {bins: HistogramBin[]; markers: HistogramMarker[]; caption: string; exTop: string \| null; smallN: boolean; summary: string}`; `isLossBin(bin: HistogramBin): boolean`; `Histogram.markers = input<readonly HistogramMarker[]>([])`; `Histogram.showCounts = input(false)`; `interface HistogramMarker {position: number; label: string; muted: boolean}`. |
| V257-2b | The overview draws the R distribution from its own endpoint | 2b | sonnet | M `frontend/src/app/workspaces/analytics/tabs/overview.ts`, M (created by V252) `frontend/src/app/workspaces/analytics/tabs/overview.component.scss`, M `frontend/src/app/workspaces/analytics/tabs/overview.spec.ts`, M `frontend/src/app/workspaces/analytics/tabs/overview-label-basis.spec.ts` | `OverviewTab` protected `rDist: Signal<RDistribution \| null>`; classes `.r-panel`, `.r-chart`, `.chart-caption` (with `.thin`; V257-3d reuses it) and the tab's `.sr-only`. |
| V257-3 | Daily-R grid, colour cap, labels and header | 2c | sonnet | C `frontend/src/app/ui/daily-r-grid.ts`, C `frontend/src/app/ui/daily-r-grid.spec.ts` | `interface WeekRow {monday: string; days: (DailyRDay \| null)[]}`; `weekRows(days: readonly DailyRDay[]): WeekRow[]` (ascending, Mon–Fri, weeks without closes included); `colourCap(days, closingDays: number): {cap: number; p95: boolean}`; `capLegend(c): string`; `cellStep(r: number, cap: number): number` (−4..4); `dayAriaLabel(d: DailyRDay): string`; `weekendCount(days): number`; `weekendNote(count): string \| null`; `weekLabel(monday): string`; `dayLabel(date): string`; `tradesText(n): string`; `moveIndex(key: string, index: number, count: number): number \| null`; `interface DailyRHeader {caption: string; summary: string; smallN: boolean}`; `dailyRHeader(d: AnalyticsDailyR \| null): DailyRHeader \| null`; `HEATMAP_CAPTION`. |
| V257-3b | The daily-R heatmap component | 2c | sonnet | C `frontend/src/app/ui/daily-r-heatmap.ts`, C `frontend/src/app/ui/daily-r-heatmap.component.scss`, C `frontend/src/app/ui/daily-r-heatmap.spec.ts` | `DailyRHeatmap` (`sb-daily-r-heatmap`): inputs `days: readonly DailyRDay[]`, `closingDays: number`, `label: string` (required; the accessible name); output `daySelected: DailyRDay`; each close day is `button.day[data-date]`. Nothing here imports V257-4's panel; V257-4 binds `daySelected`. |
| V257-3c | Heatmap keyboard and hover readout | 2c | sonnet | M `frontend/src/app/ui/daily-r-heatmap.ts`, M `frontend/src/app/ui/daily-r-heatmap.spec.ts` | one tab stop per heatmap (`button.day[tabindex="0"]`, the latest day until a key or a click moves it); the value and trade count in `sb-chart-tooltip` on hover and focus. `daySelected` is unchanged. |
| V257-3d | The daily-R panel on the overview | 2c | sonnet | M `frontend/src/app/workspaces/analytics/tabs/overview.ts`, M `frontend/src/app/workspaces/analytics/tabs/overview.spec.ts`, M `frontend/src/app/workspaces/analytics/tabs/overview-label-basis.spec.ts` | `OverviewTab` protected `dailyHeader: Signal<DailyRHeader \| null>`; the panel `.daily-panel`. **`daySelected` stays unbound here**: V257-4 binds it on `<sb-daily-r-heatmap>` and puts its panel after it, inside the same `@if (dailyHeader(); as head)` branch. Until then a day button shows its value on hover and focus, and activating it opens nothing. |
| V257-4 | The day panel and its "Show these trades" link | 3 | sonnet | C `frontend/src/app/ui/daily-r-day-panel.ts`, C `frontend/src/app/ui/daily-r-day-panel.component.scss`, C `frontend/src/app/ui/daily-r-day-panel.spec.ts` | `DailyRDayPanel` (`sb-daily-r-day-panel`): input `day: DailyRDay \| null`, output `closed: void`; `dayTradesQuery(date: string): {status: 'closed'; closed_from: string; closed_to: string}`; DOM `sb-daily-r-day-panel dialog[open]`, `ul.trades > li`, `.note`, `a.show`. |
| V257-4b | A heatmap day opens its panel and gets the focus back | 3 | sonnet | M `frontend/src/app/workspaces/analytics/tabs/overview.ts`, M `frontend/src/app/workspaces/analytics/tabs/overview.spec.ts` | `OverviewTab` protected `openDay: Signal<DailyRDay \| null>`, `openDayPanel(day)`, `closeDayPanel()`; `sb-daily-r-day-panel` as the last child of `.daily-panel`. |
| V257-4c | The trades list reads the close window, and says when it cannot | 3 | sonnet | C `frontend/src/app/workspaces/trades/closed-window.ts`, C `frontend/src/app/workspaces/trades/closed-window.spec.ts`, M `frontend/src/app/workspaces/trades/trades.routes.ts`, M `frontend/src/app/workspaces/trades/trades.routes.spec.ts`, M `frontend/src/app/workspaces/trades/trades.ts`, M (created by V252) `frontend/src/app/workspaces/trades/trades.component.scss`, M `frontend/src/app/workspaces/trades/trades.spec.ts`, M `frontend/src/app/stores/trades.store.ts`, M `frontend/src/app/stores/trades.store.spec.ts` | `readClosedWindow(from: RawParam, to: RawParam): ClosedWindow`, `closedWindowQuery(w: ClosedWindow): Pick<TradeQuery, 'closedFrom' \| 'closedTo'>`, `closedWindowLabel(w: ClosedWindow): string \| null`, `CLOSED_WINDOW_INVALID`; `queryFor` and the `Trades` page read `closed_from`/`closed_to` by the same rule; DOM `.close-window`, `.close-window button` (V257-5b reads it). |
| V257-5 | Overview audit rules: equity fullscreen, heatmap, day panel | 3b | sonnet | M `frontend/scripts/layout-audit-lib.mjs`, M `frontend/scripts/layout-audit-lib.test.mjs` | a fullscreen probe may carry `chart` (selector, default `sb-trade-chart`), `charts` (how many, default 1), `layers: false` (no Layers menu), `analytics: true` (routed analytics fixtures); a detail probe may carry `analytics` and `day: true`; `heatVerdict(facts)`, `dayVerdict(facts)`, each `{reason, selector}[]`. |
| V257-5b | Overview audit fixtures | 3b | sonnet | M `frontend/scripts/layout-audit-lib.mjs`, M `frontend/scripts/layout-audit-lib.test.mjs` | `analyticsFixture(name: 'equity-curve' \| 'r-histogram' \| 'daily-r')`; `ANALYTICS_API` (RegExp, group 1 is that name). |
| V257-5c | Overview audit probes in the browser | 3b | sonnet | M `frontend/scripts/layout-audit.mjs`, M `frontend/scripts/layout-audit-lib.test.mjs`, M `docs/claude/ui-design.md` | `--open detail,fullscreen` covers `/insights/analytics`; shots `<slug>@<width>-heatmap.png`, `…-open-detail.png` (the day panel), `…-day-list.png`, `…-open-fullscreen.png`. |
| V257-5d | Overview audit runs, screenshots, release | 3b | sonnet | M only if justified (Step 2) `frontend/scripts/layout-audit.allow.json`, M `docs/superpowers/specs/2026-11-26-v255-chart-visualizations-design.md`, M `VERSION.json` | the spec's `### V257-5` results and the ui minor release. |

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-11-29-v257-analytics-overview-charts_1-draw-in.md` | V257-0 | Canvas draw-in (moved from v255) |
| 2 | `2026-11-29-v257-analytics-overview-charts_2-overview-charts.md` | V257-1, V257-1b, V257-1c, V257-1d | Equity header, halo, states, synced hover, toolbar and fullscreen pair |
| 2b | `2026-11-29-v257-analytics-overview-charts_2b-r-distribution.md` | V257-2, V257-2b | R distribution, histogram markers and counts |
| 2c | `2026-11-29-v257-analytics-overview-charts_2c-daily-r.md` | V257-3, V257-3b, V257-3c, V257-3d | Daily-R heatmap and its overview panel |
| 3 | `2026-11-29-v257-analytics-overview-charts_3-day-panel-and-release.md` | V257-4, V257-4b, V257-4c | Day panel, its overview binding, the trades list's close window |
| 3b | `2026-11-29-v257-analytics-overview-charts_3b-overview-audit-and-release.md` | V257-5, V257-5b, V257-5c, V257-5d | Audit rules, fixtures, browser probes, runs and release |

## Handoff

Copied from plan v255's Handoff (its numbers in brackets); every part
honours them.

1. **[1] Partner, 2026-11-29 — backfill once.** Context only: plan v255's revision `v255_001` fills `mfe_price`/`mae_price`; nothing in this plan reads them.
2. **[2] Partner, 2026-11-29 — value flash under reduced motion.** v253's `[sbFlash]` stays colour-only and runs under reduced motion; motion (the halo, draw-in) is skipped when `MotionService.animate()` is false.
3. **[3] Partner, 2026-11-29 — fee basis.** `r_realized` = `metrics.r_multiple`, no fee handling; the basis label is `realised, before tax; gross of fees` (`R_BASIS_LABEL`).
4. **[4] Overview upgrades, not new charts (brief 0.1).** The equity `sb-time-series kind="area"`, the synced `kind="baseline"` drawdown pane (`TimeScaleSync`), the losing-streak fact and the `sb-histogram` stay; V257-1/V257-2 change their header, data source and markers. `performance.distributions.r_multiples` stays on the server (other readers may exist); the overview stops reading it.
5. **[5, overview part] Toolbar on the overview (controller, 2026-11-29).** Per spec §4 "the same on every full-size chart", the equity + drawdown panel gets `sb-chart-toolbar` showing only fullscreen ⤢: no range pills (its range is the scope bar), no overlay toggles (it has none). Fullscreen renders a second equity + drawdown pair synced by its own `TimeScaleSync` (V257-1). The overview keeps `sb-time-series`, not `TradeChart`.
6. **[10] Endpoint population (brief 0.7).** Both endpoints select `TradeLog` closed trades through `BookScope`, skip trades with no computable R (counted in `skipped_n`), and report `n` as the computable-R count, so bins sum to `n`. An empty scope is 200 with `bins: []` / `days: []`, an answer: render the empty state, never an error.
7. **[11] Daily-R trades (spec gap).** `daily_r_body` (V255-3) carries `trades: [{trade_id, ticker, strategy, r}]` per day so the day panel matches the heatmap's scope exactly. "Show these trades" opens `/trades?status=closed&closed_from=<date>T00:00:00+00:00&closed_to=<next date>T00:00:00+00:00` (UTC, matching `day_of`'s slice). The trades list does not carry the analytics scope, so the panel says `Trades list shows every close that day`.
8. **[16] Equity header figures.** R: `max(drawdown_r)`. Money: peak-to-trough of `cum_pnl` (existing `maxDrawdown` in `overview.ts`). Percent: peak-to-trough of `cum_pct`, which the server computes as `cum_pnl / window_balance × 100`, the dashboard's equity basis. One R is about 2% of the balance at sizing time under the 2% dollar-risk cap, so the R and percent figures differ by fills, smaller capped sizes and balance drift; the header's hint says so. The spec's "recovered in" text does not exist on the overview; nothing is added for it.
9. **Weekend close days.** The grid has Mon–Fri rows only; a close on a Saturday or Sunday date (UTC, rare manual closes) is left out of the grid, kept in the hidden data table, and the legend adds `<k> weekend close day(s) not drawn` when `k > 0` (`weekendCount`).
10. **Partner, 2026-11-30: canvas draw-in moved here from v255** (old V255-14 → V257-0; v255 Handoff 13 and 22). Draw keys are the chart label up to its first comma, claimed once per route activation: labels keep a stable head before the first comma (`Equity curve, N=782…`), paired charts use different heads, and the overview's fullscreen copies need their own heads only if a reveal is wanted there (V257-1 decides).
11. **From v255 part 5, for V257-5.** `OPEN_PROBES.fullscreen` entries are `{route, required, pill, open}`; V255-15's test pins exactly three, so update it when adding `/insights/analytics`. `fullscreenVerdict`, `measureFullscreen`, `markPage`, `measureBack` and `gotoWithChart` look for `sb-trade-chart`: the overview pair is `sb-time-series`, so they need a chart selector per probe. `layers-not-opened` needs an opt-out flag on the probe (no layers there). Re-check that `OPEN_SETTLE_MS` outlasts V257-0's 600 ms reveal.
12. **Part 2 (controller, 2026-11-30).** V257-1, 2 and 3 each passed 20 KB and became ten tasks in parts 2, 2b, 2c. Decisions: the fullscreen copies keep the page labels (no second reveal, Handoff 10); `sb-chart-fullscreen` sits outside the panel's state branches; the ledger is named from the payload's `scope.ledger`; `HistogramMarker.position` 0 is the **top** edge (`sb-histogram` lists bars downward); money reads in the house `amount()` format (`1,230 $`); `.pane-facts` is removed. V257-1c adds the crosshair sync spec §2.1 asks for and the tree lacks. The equity N (`points_n`) counts trades without a computable R, the histogram and heatmap N do not; their captions say how many are left out.
13. **For V257-4/V257-5.** V257-4b binds `(daySelected)` on `<sb-daily-r-heatmap>`; the day panel is the last child of `.daily-panel`, after the state branches (14). V257-5: open fullscreen with `.equity-bar sb-chart-toolbar .fullscreen`; dialog `.equity-panel sb-chart-fullscreen dialog` with `.fs-pair` and two `sb-time-series`, no layers menu, no pill, no reveal; heatmap cells `max(28px, var(--hit-min))`; scroller `.daily-panel .scroll` from 640 only. Check by eye: landscape phone, mean and median labels on one bar, the histogram label column at 390, the halo position.
14. **Part 3 (controller, 2026-11-30).** V257-4 and V257-5 passed 20 KB and became seven tasks in parts 3 and 3b (18 in all). The day panel is an `sb-drawer`, placed after the state branches so an error or empty answer cannot destroy it while open; focus returns to the opened day's button, else to the heatmap's tab stop. `trades.ts` must read the window too (its constructor effect rebuilds the query); a window it cannot read is sent as a refused pair, never dropped. 4c also counts the close window as one filter (the Dashboard's Closed range count drops from 2 to 1) and lights the Closed chip for `status=closed`. `OPEN_SETTLE_MS` goes 600 → 800. V257-4, 4b and 4c merge together. Handoff 13's V257-5 steps belong to 5, 5c and 5d.
