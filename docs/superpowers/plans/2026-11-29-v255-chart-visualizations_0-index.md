# v255 — Chart visualizations, plan A: read a trade in R (journal prices, endpoints, trade chart, toolbar, fullscreen) (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** ui minor, bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-11-26-v255-chart-visualizations-design.md](../specs/2026-11-26-v255-chart-visualizations-design.md)
**Brief:** `.superpowers/briefs/2026-11-29-v255-chart-visualizations.md` — its §0 lists twelve spec claims the code contradicts; this plan follows the code (resolutions in the Handoff). The spec's `**Version:**` line is a forecast; V255-15c reads `VERSION.json` again.
**Split (controller, 2026-11-29):** the spec's §2 overview charts (equity header, R distribution, daily-R heatmap, day panel, overview audit) moved to plan v257 (`2026-11-29-v257-analytics-overview-charts_0-index.md`), which depends on this plan merged. This plan keeps §1, §3 and §4 and ships both endpoints.
**Depends on:** v252, v253 and v254 merged (all three plans written, none implemented when this index was written). V255-1 Step 1 and V255-4 Step 1 stop with `BLOCKED` when a marker is missing. Planned symbols are cited by their defining task id (brief §5).

## Goal

_Since the split (Handoff 18), this plan delivers the trade-chart half described below plus the two endpoints and the journal fields; the overview sentences describe plan v257's half of the same spec._

The partner asked for better visualizations on the chart layout. The trade
chart today draws candles, plan lines and indicator panes but says nothing
in the unit the book is judged in: a reader cannot see that a target is
+2R, that a trailed stop now protects +0.5R, how far a closed trade ran
for or against them, or where the current price sits between the stop and
the last target. The Analytics overview already has an equity curve, a
drawdown pane and a whole-R histogram, but its drawdown is shown only in
R and money without the scale that makes it readable, the histogram's
one-R buckets hide where most trades land, nothing says whether a mean is
carried by one trade, and there is no way to review which days the book
gained or lost.

Once this ships, the trade chart speaks R measured from the **original**
stop the position was sized against (`risk_stop`): every plan price tag
carries its R, a trailed or break-even stop is its own line (`BE 0R`,
`TS +0.5R`), fills carry text (`BUY 142.10`, `TP1 ½ +2.0R`,
`EXIT +1.1R · trade +1.6R`, `STOP −1R`, `GAP −1.4R`), closed trades show
dashed MFE/MAE boxes drawn from prices the server stores, a crosshair card
(desktop) or info strip (touch) reads date, hold day, OHLC, R and distance
to target, and an R ruler under the chart places the trade between −1R and
its last target. A compact variant (price pane, strip, ruler) fills v254's
detail drawer, with MFE/MAE boxes for closed trades. Every full-size chart gets one toolbar (range pills,
overlay toggles remembered per chart, fullscreen; the overview's equity
pair shows only fullscreen); trade charts also get a live price pill that flashes, goes amber when stale and
says `CLOSED` out of session. In plan v257 (canvas draw-in on first load,
overview charts), the equity header reads
`max DD −4.1R ($1,230 · 4.9%) · longest losing streak 6 · N=782 · main
ledger`, the R distribution moves to 0.5R bins with open outer bins, mean,
median and the mean without the best trade, and a new daily-R heatmap
reviews realised R by close day.

How it works: the server adds two stored journal fields (`mfe_price`,
`mae_price`, computed in `mfe_mae.py` from the same entry and stop as
`mfe_r`/`mae_r`, rewritten by the excursion upgrade, backfilled once for
old rows) and two read-only endpoints (`/analytics/r-histogram`,
`/analytics/daily-r`) that select closed trades through `BookScope` like
`/analytics/equity-curve`. The browser computes every R label from the
trade row it already has (`TradeRow.risk_stop`, `banked_r`,
`exit_price`) and the journal entry from `GET /trades/<id>/journal`;
`/market/chart` does not change. All label, box, ruler and grid geometry
lives in pure functions with their own specs; `TradeChart` only wires them
into the chart it creates once.

What it leaves alone: how MFE/MAE is measured (v228; the `stop_loss` basis
question is recorded in the spec's Out of scope), the Discord PNG's own
excursion markers (`lifecycle_embeds._excursion_markers`), `/market/chart`
and `trades.list_trades` (both at complexity baseline), every trading rule.
Success is measured by the spec's test list passing task by task, the
layout audit at 390, 768, 1023, 1024, 1440 and 1920 with no sideways page
scroll and ≥44px touch targets, and the R figures on the chart agreeing
with `r_realized` for the same trade.

## Architecture

- **Backend (Part 1).** `mfe_mae._result` gains the price pair through a
  public `excursion_prices(...)`, so `build_entry` and
  `excursion_upgrade._changes` write it with no route involvement (D2).
  Revision `v255_001` backfills old rows in SQL from `trades.entry`,
  `trades.stop_loss` and `trades.direction`. `page_bodies` gains
  `r_histogram_body` and `daily_r_body` (R only, no FX conversion); two
  thin routes in `api_v1/analytics.py` mirror `analytics_journal`.
- **Frontend data (V255-4).** Models, two `ApiClient` methods, two
  `AnalyticsStore` panels, and `ui/chart/aggregate-caption.ts` (N, ledger,
  basis, small-N and empty copy shared by all three overview charts).
- **Chart geometry (V255-5..V255-8).** Pure modules under `ui/chart/`:
  `r-basis.ts`, `fill-markers.ts`, `excursion-boxes.ts`, `r-ruler.ts`,
  `crosshair-info.ts`, `touch-crosshair.ts`; small DOM components
  (`sb-r-ruler`, `sb-chart-info-strip`, `sb-chart-card`).
- **Chart wiring (V255-9..V255-13b).** `TradeChart` gains `trade`,
  `journal`, `partialAt`, `compact`, `chartKey`, `live` inputs and draws the
  above; `PlanChart` sources them from `TradeDetailStore`; `TradeDrawer`
  (V254-16) embeds the compact chart. `ChartPrefs` gains per-chart keys;
  `sb-chart-toolbar`, `sb-chart-fullscreen` (nested `<dialog>` in the top
  layer, history entry for Back), `sb-live-pill`. The
  `'canvas'` draw shape moved to plan v257 (V257-0).
- **Overview (moved to plan v257).** The equity header, R distribution, daily-R heatmap and day panel consume V255-3/3b's endpoints, V255-4's store panels and captions, V255-11's toolbar and V255-12's fullscreen.
- **Release (V255-15, V255-15b, V255-15c).** Layout audit of the trade chart, compact drawer chart, toolbar and fullscreen; screenshots; version bump; rollback revision note.

## Global Constraints

- Angular `~21.2.21`, vitest `^4.0.8`, `sass` `1.97.3`, lightweight-charts `5.2`; Node 22; Python 3.11+. No `@angular/animations`.
- Post-v252 paths only: component styles in sibling `<base>.component.scss` via `styleUrl` (multi-component files: `<base>.<selector minus sb->.component.scss`); never inline `styles:`; specs read styles through v252's `componentCss(tsSrcRelPath, selector?)` / `compileScssFile(rel)`. A `.component.scss` that v252 creates is listed as `- Modify (created by V252-n):` in a task's Files block, not `- Modify:`, so `plan_lint.py` does not look for it on main.
- Breakpoints only through the `_breakpoints.scss` mixins (`phone`, `tablet-up`, `desktop-up`, `touch`, `no-hover`, …, plus V254-2's `fine-pointer`, `coarse-pointer`); TS reads `ViewportService.isPhone` and `ViewportService.finePointer` (V254-2); tests use `viewportStub(viewport, { finePointer })` (V254-2) and `provideMotion(true | false | 'live')` (V253-4).
- Exactly **one** `@media (prefers-reduced-motion: reduce)` block exists (V253-5, `_motion.scss`); v255 adds rules inside it, never a second block. TS motion gates read `MotionService.animate()` (V253-4).
- Phone is `≤639px` (`BREAKPOINTS.sm = 640`). Touch targets ≥44px. No sideways page scroll at any width; the heatmap scrolls inside its own container on ≥640 only.
- R basis (D1): `risk = |entry − (risk_stop ?? stop_loss)|`; no stop or zero risk → no R anywhere. R labels: sign always shown except `0R`; minus is U+2212 `−`; one decimal, trailing `.0` dropped for whole R in plan tags (`+2R`), kept in fill labels (`+2.0R`).
- MFE/MAE boxes: closed trades only, from `journal.mfe_price`/`mae_price`; zero R or null draws nothing; daily-sourced label keeps the existing `EXCURSION_EST_LABEL` wording `est. (daily bars)` (Handoff 6).
- Overview copy (spec §2, Handoff 4): basis `realised, before tax; gross of fees`; small N `< 30` → `N=<n>, too few trades to judge` and markers greyed; empty `No closed trades in this scope. Widen the dates or ledger.`; weak ledger adds `includes weak-ledger trades (unvalidated)`; heatmap caption `Realised R by close day. Open trades are not included; a close day is not the day the trade was taken.`
- R histogram bins: width `0.5`, from `−2.0` to `+4.0`, plus an open bin below and above: 14 bins whenever `n > 0`, `[]` when `n == 0`. Heatmap: P95 of |R| cap only at `closing_days ≥ 20`, else fixed `±3R`; desktop/tablet cells ≥28px, phone cells ≥44px.
- The value flash stays colour-only and runs under reduced motion (v253 behaviour, partner ruling 2026-11-29); draw-in is skipped under reduced motion.
- Complexity < 15 for every function written or changed; `market.chart` (24), `trades.list_trades` (32), `page_bodies.performance_body` (17) are not touched.
- Every task updates the unit tests it affects and adds new ones (edge and empty cases included). Per task: frontend `node frontend/scripts/ng-test.mjs frontend --include <spec>`; Python `python scripts/dev/testrun.py file <test>`. Tests that reach Postgres run `/replicate-prod-db` first in the shared `swing-db` container. **No task runs the full suite or the whole frontend run; CI does.**
- Browser work: Playwright only; `.env` `ADMIN_USERNAME`/`ADMIN_PASSWORD` loaded inside the script, never printed, echoed or logged; never `admin/admin`.
- Do not touch: `swingbot/admin/api_v1/market.py`, `swingbot/core/scanning/lifecycle_embeds.py`, `pnl_calendar.ROW_KEYS`, the plan files of v252–v254.
- Commit in scoped commits on the plan's worktree branch; the controller reviews and merges.

## Review Focus

1. A PARTIAL trade whose working stop has trailed to break-even shows the original stop at `−1R` and a separate `BE 0R` line — never the working stop relabelled `−1R` (V255-5 test `'draws a break-even working stop as its own BE 0R line'`).
2. An MFE/MAE box is never zero-height and never drawn for an open trade or a null price; a gap MAE box extends past the stop and widens the autoscale (V255-7).
3. Toggling a layer, opening fullscreen or a `trades` refetch never recreates the price chart (pan/zoom kept); fullscreen opens a second chart instance (V255-9, V255-12).
4. Back on a phone with fullscreen open over a v254 detail sheet closes only the fullscreen; the detail keeps its scroll position and selection (V255-12).
5. `r-histogram` bins sum to `n`; `mean_r_ex_top` drops exactly one trade; an empty scope is 200 with `bins: []` (V255-3).

## Parallelisation

Run strictly in id order, one task at a time (partner's standing rule: one
implementer at a time). Sequential edges:

- V255-1 → V255-2: the backfill writes the fields V255-1 defines and mirrors its rounding.
- V255-1 → V255-4: `JournalEntry.mfe_price`/`mae_price` mirror the server keys; V255-3 → V255-4: model types mirror the payloads.
- V255-1, V255-3 share no files; V255-3 edits `page_bodies.py`; V255-3 → V255-3b: the routes call its bodies. V255-3b edits `api_v1/analytics.py`, `tests/admin/access_expectations.py`, `tests/admin_market/test_page_loads_never_fetch.py`.
- V255-5 → V255-6, V255-7, V255-8: all consume `RBasis`, `rBasis`, `rAt`, `rLabel`.
- V255-6 → V255-7: the ruler and box labels reuse V255-6's `stackLabels`; the two tasks edit disjoint files.
- V255-5..V255-8 → V255-9: `TradeChart` wires every module.
- V255-9 → V255-10: hosts bind the new inputs. V255-10 edits `workspaces/dashboard/trade-drawer.ts` after V254-16.
- V255-9 → V255-11: the toolbar reads `TradeChart.availableLayers` and `chartKey`; V255-11 edits `chart-prefs.ts`, `trade-chart.ts`, `plan-chart.ts`, `ticker-detail.ts`, `gallery.ts`.
- V255-11 → V255-11b → V255-12 → V255-12b → V255-13 → V255-13b: 11b binds the toolbar into `plan-chart.ts`/`ticker-detail.ts`/`gallery.ts`; V255-12 builds `sb-chart-fullscreen`; V255-12b edits the same two host templates and binds `(fullscreen)`; V255-13b adds `[live]` there.
- V255-9 → V255-13b: edits `trade-chart.ts` (+ spec); V255-13 edits `ui/attention/attention.ts` (export only).
- V255-8 → V255-8b: `TouchCrosshair` feeds the crosshair whose surfaces V255-8 builds; V255-9 → V255-9b: both edit `trade-chart.ts` + `trade-chart.spec.ts`; V255-8b → V255-9b: 9b wires `TouchCrosshair`.
- V255-9b → V255-10, V255-11: hosts and toolbar work on the finished chart.
- V255-1..V255-13b → V255-15 → V255-15b → V255-15c: rules, then browser probes, then the runs and release on the final tree.
- Plan v257 starts only after this plan merges (it consumes V255-3, V255-3b, V255-4, V255-11, V255-12).

## Task ledger

| ID | Title | Part | Model | Files (C create, M modify) | Symbols for later tasks |
|---|---|---|---|---|---|
| V255-1 | Dependency check, fee basis, excursion prices on journal rows | 1 | sonnet | M `swingbot/core/analytics/mfe_mae.py`, M `swingbot/core/analytics/journal.py`, M `swingbot/core/analytics/excursion_upgrade.py`, M `tests/analytics/test_mfe_mae.py`, M `tests/analytics/test_journal.py`, M `tests/excursion/test_compute_excursion.py`, M `tests/excursion/test_excursion_upgrade.py`, M spec (`## Results` — dependency markers, fee-basis finding) | `excursion_prices(entry: float, risk: float, is_bull: bool, mfe_r: float \| None, mae_r: float \| None) -> tuple[float \| None, float \| None]` (bull: `entry + mfe_r*risk`, `entry - mae_r*risk`; bear mirrored; each rounded 4dp; None in → None out); `_result(mfe_r, mae_r, trade, source, inputs: _Inputs) -> dict` adds keys `mfe_price`, `mae_price`; journal doc keys `mfe_price: float \| None`, `mae_price: float \| None` (null whenever `mfe_r` is null); `_changes` returns eight keys (adds both) |
| V255-2 | Backfill revision `v255_001` for `mfe_price`/`mae_price` | 1 | opus | C `swingbot/core/db/migrations/versions/v255_001_excursion_prices.py`, C `tests/db/test_v255_excursion_prices_migration.py` | revision `v255_001`, `down_revision` = `python -m alembic heads` at implementation (`v239_001` when planned); `backfill(conn) -> tuple[int, int]` (priced rows, nulled rows); `ROLLBACK_SAFE` string; downgrade no-op |
| V255-3 | `/analytics/r-histogram` and `/analytics/daily-r` — bodies | 1 | sonnet | M `swingbot/core/analytics/page_bodies.py`, C `tests/analytics/test_page_bodies_r_views.py` | `R_BIN_WIDTH = 0.5`, `R_BIN_LO = -2.0`, `R_BIN_HI = 4.0`; `r_histogram_body(scope: BookScope, *, all_raw: list[dict] \| None = None) -> dict` → `{bins: [{lo: float \| None, hi: float \| None, n: int}], mean_r, median_r, mean_r_ex_top, skipped_n: int, as_of: str \| None, scope, n}` (`n` = trades with computable R; `mean_r_ex_top` None when n < 2); `daily_r_body(scope, *, all_raw=None) -> dict` → `{days: [{date: "YYYY-MM-DD", r: float, n: int, trades: [{trade_id, ticker, strategy, r}]}], closing_days: int, skipped_n: int, as_of: str \| None, scope, n}` (date via `pnl_calendar.day_of`, ascending); routes `analytics_r_histogram`, `analytics_daily_r` (GET, `require_auth`, `_scope()`) |
| V255-3b | `/analytics/r-histogram` and `/analytics/daily-r` — routes and access contract | 1 | sonnet | M `swingbot/admin/api_v1/analytics.py`, M `tests/admin/access_expectations.py`, M `tests/admin_market/test_page_loads_never_fetch.py`, C `tests/admin/test_api_analytics_r_views.py` | routes `analytics_r_histogram`, `analytics_daily_r` |
| V255-4 | Frontend models, API, store panels, aggregate captions | 2 | sonnet | M `frontend/src/app/api/models.ts`, M `frontend/src/app/api/api-client.ts` + `api-client.spec.ts`, M `frontend/src/app/stores/analytics.store.ts` + `analytics.store.spec.ts`, C `frontend/src/app/ui/chart/aggregate-caption.ts` + `aggregate-caption.spec.ts` | `RHistogramBin {lo: number \| null; hi: number \| null; n: number}`; `AnalyticsRHistogram extends Scoped {bins; mean_r; median_r; mean_r_ex_top; skipped_n; as_of}`; `DailyRTrade {trade_id; ticker; strategy; r}`; `DailyRDay {date; r; n; trades: DailyRTrade[]}`; `AnalyticsDailyR extends Scoped {days; closing_days; skipped_n; as_of}`; `JournalEntry.mfe_price?`, `mae_price?: number \| null`; `ApiClient.analyticsRHistogram(scope?)`, `analyticsDailyR(scope?)`; store state `rHistogram`, `rHistogramError`, `dailyR`, `dailyRError` (panel keys `'rHistogram' \| 'dailyR'`, retry like `equityCurve`); `SMALL_N = 30`; `R_BASIS_LABEL = 'realised, before tax; gross of fees'`; `EMPTY_SCOPE_TEXT`; `WEAK_LEDGER_NOTE`; `ledgerLabel(l: LedgerScope): string` (`main ledger` / `weak ledger` / `main + weak ledgers`); `isSmallN(n: number): boolean`; `nCaption(n: number): string`; `signedR(r: number \| null, digits?: number): string` |
| V255-5 | R basis, plan-tag R labels, working-stop line | 2 | sonnet | C `frontend/src/app/ui/chart/r-basis.ts` + `r-basis.spec.ts`, M `ui/chart/plan-lines.ts` + `plan-lines.spec.ts` | `interface RBasis {entry: number; risk: number; dir: 1 \| -1}`; `rBasis(row: Pick<TradeRow,'entry'\|'risk_stop'\|'stop_loss'\|'direction'> \| null): RBasis \| null`; `rAt(price: number, b: RBasis): number`; `rLabel(r: number, opts?: {fixed?: boolean}): string`; `levelsWithBasis(levels: ChartLevels, row: TradeRow \| null): ChartLevels` (stop = original, working_stop = trailed stop or null); `workingStopTag(working: number \| null, b: RBasis): {kind: 'BE' \| 'TS'; r: number; text: string} \| null`; `planStripText(levels: ChartLevels, b: RBasis \| null): string \| null` (`E 142.10 0R · SL 137.80 −1R · TP1 150.40 +2R`); `planLineSpecs(levels, palette, basis: RBasis \| null = null, rOnPlot = true)` |
| V255-6 | Fill markers with text and label stacking | 2 | sonnet | C `frontend/src/app/ui/chart/fill-markers.ts` + `fill-markers.spec.ts`, M `ui/chart/primitives/marker-primitive.ts`, C `marker-primitive.spec.ts`, M (created by V253-11) `ui/attention/attention.ts` (export `STOPPED_REASONS` only, if V253-11 left it private) | `type FillKind = 'entry' \| 'tp1' \| 'exit'`; `interface FillMarker {kind: FillKind; time: UTCTimestamp; price: number; text: string; tone: 'up' \| 'down' \| 'neutral'; above: boolean}`; `fillMarkers(row: TradeRow, basis: RBasis \| null, bars: readonly ChartBar[], partialAt: string \| null): FillMarker[]`; `barTimeFor(iso: string, bars): UTCTimestamp \| null`; `stackLabels(ys: readonly number[], gapPx: number): number[]`; `MarkerSpec.text?: string`, `MarkerSpec.textVisible?: boolean`, `MarkerSpec.labelOffsetPx?: number` |
| V255-7 | MFE/MAE boxes and the R ruler | 2 | sonnet | C `frontend/src/app/ui/chart/excursion-boxes.ts` + `excursion-boxes.spec.ts`, M `ui/chart/primitives/box-primitive.ts` (`BoxSpec.dash?`), C `ui/chart/r-ruler.ts` + `r-ruler.component.scss` + `r-ruler.spec.ts` | `interface ExcursionBox {kind: 'mfe' \| 'mae'; spec: BoxSpec; label: string; estimate: boolean}`; `excursionBoxes(row: TradeRow, journal: JournalEntry \| null, palette: ChartPalette): ExcursionBox[]`; `excursionPrices(boxes: readonly ExcursionBox[]): number[]`; `interface RulerTick {r: number; pct: number; label: string}`; `interface RulerGeometry {ticks: RulerTick[]; dot: {pct: number; r: number; overflow: 'low' \| 'high' \| null; label: string} \| null}`; `rulerGeometry(b: RBasis, levels: ChartLevels, dotR: number \| null): RulerGeometry \| null`; `RRuler` (`sb-r-ruler`, `geometry = input<RulerGeometry \| null>(null)`) |
| V255-8 | Crosshair fields, info strip, desktop card | 3 | sonnet | C `frontend/src/app/ui/chart/crosshair-info.ts` + `crosshair-info.spec.ts`, C `ui/chart/chart-info.ts` + `chart-info.info-strip.component.scss` + `chart-info.card.component.scss` + `chart-info.spec.ts` | `interface CrosshairFields {date: string; holdDay: number \| null; holdTotal: number \| null; open; high; low; close: number; rFromEntry: number \| null; toTargetPct: number \| null}`; `crosshairFields(bar: ChartBar, row: TradeRow \| null, b: RBasis \| null, levels: ChartLevels \| null): CrosshairFields`; `crosshairLines(f: CrosshairFields): string[]`; `cardSide(x: number, width: number, cardW: number): 'left' \| 'right'`; `ChartInfoStrip` (`sb-chart-info-strip`, inputs `fields`, `planStrip: string \| null`); `ChartCard` (`sb-chart-card`, inputs `fields`, `x`, `y`, `side`) |
| V255-8b | Touch long-press crosshair | 3 | sonnet | C `frontend/src/app/ui/chart/touch-crosshair.ts` + `touch-crosshair.spec.ts` | `LONG_PRESS_MS = 450`, `MOVE_TOLERANCE_PX = 8`; `interface CrosshairTarget {show(x: number): void; move(x: number): void; clear(): void}`; `class TouchCrosshair {constructor(el: HTMLElement, target: CrosshairTarget); destroy(): void}` (a plain vertical swipe still scrolls the page; release keeps the crosshair until a tap elsewhere) |
| V255-9 | `TradeChart` R overlay: inputs, basis, plan levels, markers, boxes, ruler, repaint-only effect | 3 | sonnet | M `frontend/src/app/ui/chart/trade-chart.ts` + `trade-chart.spec.ts`, M `ui/chart/price-pane.ts` (`createPricePane` extra-prices argument), M `ui/chart/chart-prefs.ts` (export `ChartKey` only) | `TradeChart` inputs `trade = input<TradeRow \| null>(null)`, `journal = input<JournalEntry \| null>(null)`, `partialAt = input<string \| null>(null)`, `compact = input(false)` (read once at creation), `chartKey = input<ChartKey>('trade')`; `type ChartKey = 'trade' \| 'ticker' \| 'gallery' \| 'compact' \| 'fullscreen'` (in `chart-prefs.ts`); protected `basis`, `planLevels`, `markers`, `boxes`, `ruler`, `visible` (fixed layers in compact; V255-11 switches it to `visibleFor(chartKey)`); public `availableLayers: Signal<ChartLayer[]>` (`[]` in compact); `markSpecs`, `pricePaneReferences`, `renderMarks`/`clearMarks` (exact signatures in part 3); a repaint-only effect that never recreates the chart |
| V255-9b | `TradeChart` crosshair surfaces: strip, card, ruler, phone strip, touch wiring | 3 | sonnet | M `frontend/src/app/ui/chart/trade-chart.ts` + `trade-chart.spec.ts`, M (created by V252) `ui/chart/trade-chart.component.scss` | template renders `sb-chart-info-strip` above the pane, `sb-chart-card` on a fine pointer, `sb-r-ruler` below; protected `showStrip`, `showCard`, `crosshair: Signal<CrosshairFields \| null>`, `rOnPlot: Signal<boolean>`, `planStrip` (phone strip extras); `onCrosshair`, `crosshairAtX`, `clearCrosshair`; on a coarse pointer the chart disables its own touch drags (pinch stays) and `TouchCrosshair` drives the crosshair |
| V255-10 | Hosts: plan chart sources trade, journal and TP1 time; compact chart in the detail fetches its journal | 3 | sonnet | M `frontend/src/app/workspaces/trades/why/plan-chart.ts` + `plan-chart.spec.ts`, M `workspaces/trades/trade-detail.ts` + `trade-detail.spec.ts`, M `workspaces/plans/plan-detail.ts` + `plan-detail.spec.ts`, M `workspaces/dashboard/trade-drawer.ts` + `trade-drawer.spec.ts` (after V254-16) | `PlanChart` inputs `trade = input<TradeRow \| null>(null)`, `journal = input<JournalEntry \| null>(null)`, `partialAt = input<string \| null>(null)`, `compact = input(false)`; `partialTime(timeline: readonly StatusEvent[]): string \| null` (first `PARTIAL` `at`); `TradeDrawer` provides `ChartStore`, fetches `ApiClient.tradeJournal(row.id)` for a CLOSED row (re-fetched when the selected id changes, stale replies for an earlier id dropped, error or `journaled: false` → `null`) and renders `<sb-plan-chart [compact]="true" [journal]="journal()">`; compact draws MFE/MAE boxes whenever a journal is given (layer forced on, no toggle) |
| V255-11 | Per-chart layer prefs and `sb-chart-toolbar` | 3 | sonnet | M `frontend/src/app/ui/chart/chart-prefs.ts` + `chart-prefs.spec.ts`, C `ui/chart/chart-toolbar.ts` + `chart-toolbar.component.scss` + `chart-toolbar.spec.ts`, M `ui/chart/trade-chart.ts` + spec (reads `visibleFor(chartKey)`), M `workspaces/trades/why/plan-chart.ts` + spec, M `workspaces/watchlist/ticker-detail.ts` + spec, M `workspaces/gallery/gallery.ts` | `ChartLayer` gains `'mfeMae'` (default true); `ChartPrefs.visibleFor(key: ChartKey): Signal<Record<ChartLayer, boolean>>`; `ChartPrefs.toggleFor(key: ChartKey, layer: ChartLayer): void`; storage `sb.chart.layers.<key>` seeded from `sb.chart.layers`; `interface ChartRange {key: string; label: string; window: number}`; `CHART_RANGES` (`3M` 63, `6M` 120, `1Y` 252, `2Y` 500); `ChartToolbar` (`sb-chart-toolbar`): inputs `chartKey = input<ChartKey \| null>(null)` (null only with empty `layers`), `layers: readonly ChartLayer[]`, `ranges: readonly ChartRange[]`, `range: string \| null`; outputs `rangeChange: string`, `fullscreen: void`; empty `layers` hides the toggles and the `Layers` button, empty `ranges` hides the pills (fullscreen-only bar, used by V257-1); `LAYER_LABELS: Record<ChartLayer, string>` |
| V255-11b | Toolbar in the chart hosts | 3 | sonnet | M `frontend/src/app/workspaces/trades/why/plan-chart.ts` + `plan-chart.spec.ts`, M `workspaces/watchlist/ticker-detail.ts` + `ticker-detail.spec.ts`, M `workspaces/gallery/gallery.ts` | `PlanChart`/`TickerDetail`: private `tradeChart = viewChild(TradeChart)`, protected `layers`, `ranges = CHART_RANGES`, `range = computed(() => rangeKeyFor(chart.window()))`, `setRange(key)`; toolbar directly above the chart container (ticker page: second `page-primary` child) |
| V255-12 | Fullscreen overlay and phone sheet stacked over the detail, Back closes only it | 4 | sonnet | C `frontend/src/app/ui/chart/chart-fullscreen.ts` + `chart-fullscreen.component.scss` + `chart-fullscreen.spec.ts` | `ChartFullscreen` (`sb-chart-fullscreen`): `open = model(false)`, `label = input.required<string>()`; projects content only while open; `<dialog>` via `showModal()`; history entry `{ sbChartFullscreen: true }`; `FULLSCREEN_STATE_KEY = 'sbChartFullscreen'` |
| V255-12b | Fullscreen in the trade/plan chart and the ticker chart | 4 | sonnet | M `frontend/src/app/workspaces/trades/why/plan-chart.ts` + `plan-chart.spec.ts`, M `workspaces/watchlist/ticker-detail.ts` + `ticker-detail.spec.ts` | `PlanChart`/`TickerDetail`: protected `fullscreen = signal(false)`, `noRanges: readonly ChartRange[] = []`; the second `<sb-trade-chart [chartKey]="'fullscreen'">` inside `sb-chart-fullscreen`'s `<ng-template>`, its toolbar without range pills |
| V255-13 | Live price pill: rules and component | 4 | sonnet | C `frontend/src/app/ui/chart/live-pill.ts` + `live-pill.component.scss` + `live-pill.spec.ts`, M (created by V253-11) `ui/attention/attention.ts` (export `staleChip`) | `interface LivePillInput {price: number \| null; prior: number \| null; ageS: number \| null; status: MarketStatus \| null; windowS: number}`; `interface LivePillState {text: string; arrow: '▲' \| '▼' \| null; state: 'live' \| 'stale' \| 'closed'; chip: string \| null}`; `livePill(i): LivePillState \| null`; `PriceTick`, `nextTick(source, previous)`, `quoteAgeS(asOf, nowMs)`; `LivePill` (`sb-live-pill`, inputs `state`, `price`, `y`) |
| V255-13b | Live price pill on the trade, plan and ticker charts | 4 | sonnet | M `frontend/src/app/ui/chart/trade-chart.ts` + spec, M `workspaces/trades/why/plan-chart.ts` + spec, M `workspaces/watchlist/ticker-detail.ts` + spec | `TradeChart.live = input(false)`; protected `tick`, `pill`, `pillAt`; `PlanChart` protected `liveChart` (true only for PENDING/ACTIVE/PARTIAL, never compact); ticker page and fullscreen copies bound in both hosts |
| V255-15 | Layout audit rules: compact chart, Layers menu, fullscreen, live pill | 5 | sonnet | M `frontend/scripts/layout-audit-lib.mjs` + `layout-audit-lib.test.mjs` | open kind `'fullscreen'`; `OPEN_PROBES.fullscreen: {route, required, pill, open}[]`; `fullscreenVerdict`, `compactVerdict`, `pillVerdict` (facts → `{reason, selector}[]`); `chartFixture(ticker, row, nowMs)`, `quoteFixture(ticker, price, state, nowMs)`, `PILL_CHIPS` |
| V255-15b | Layout audit probes in the browser; the Layers menu stays on screen in fullscreen | 5 | sonnet | M `frontend/scripts/layout-audit.mjs` + `layout-audit-lib.test.mjs`, M (created by V255-11) `ui/chart/chart-toolbar.component.scss` + `chart-toolbar.spec.ts`, M `docs/claude/ui-design.md` | CLI `--open detail,dialog,fullscreen` |
| V255-15c | Trade-chart audit runs, screenshots, rollback note, release | 5 | sonnet | M `frontend/scripts/layout-audit.allow.json` only if justified, M spec (`## Results`), M `docs/deploy/DEPLOY_HETZNER.md` (§ Rolling back: new v255_001 paragraph), M `VERSION.json` (ui minor, bot patch), M `swingbot/admin/version_history.json`, M a guide chapter or skill only if the checks name one | audit and screenshots at 390, 768, 1023, 1024, 1440, 1920, both themes, checkpointed per run |

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-11-29-v255-chart-visualizations_1-backend.md` | V255-1, V255-2, V255-3, V255-3b | Dependency check and fee basis, stored excursion prices, backfill revision, two analytics endpoints |
| 2 | `2026-11-29-v255-chart-visualizations_2-chart-geometry.md` | V255-4, V255-5, V255-6 | Frontend data and captions; R basis, plan-tag R, fill markers |
| 2b | `2026-11-29-v255-chart-visualizations_2b-boxes-and-ruler.md` | V255-7 | MFE/MAE boxes, R ruler (split from part 2 for the 1500-line cap) |
| 3 | `2026-11-29-v255-chart-visualizations_3-chart-wiring.md` | V255-8, V255-8b, V255-9, V255-9b | Crosshair strip/card, touch long-press, `TradeChart` R overlay and crosshair surfaces |
| 3b | `2026-11-29-v255-chart-visualizations_3b-hosts-and-toolbar.md` | V255-10, V255-11, V255-11b | Hosts and compact drawer chart, per-chart prefs and toolbar, toolbar in hosts (split for the 1500-line cap) |
| 4 | `2026-11-29-v255-chart-visualizations_4-fullscreen-pill-draw-in.md` | V255-12, V255-12b, V255-13, V255-13b | Fullscreen over the detail, live price pill |
| 5 | `2026-11-29-v255-chart-visualizations_5-audit-and-release.md` | V255-15, V255-15b, V255-15c | Trade-chart layout audit, screenshots, release |

## Handoff

Partner rulings (1–3, spec's final section) and the index writer's
resolutions of the brief's §0 contradictions (4–16); every part honours them.

1. **Partner, 2026-11-29 — backfill once.** V255-2 adds data revision `v255_001` that writes `mfe_price`/`mae_price` on every stored journal row (prices where computable, explicit JSON null otherwise), so the field is always present (no read-time upcasting).
2. **Partner, 2026-11-29 — value flash under reduced motion.** The pill uses v253's `[sbFlash]` (`ui/flash.ts`, colour only after V253-4) and flashes under reduced motion. Draw-in is still skipped.
3. **Partner, 2026-11-29 — fee basis.** `r_realized` = `metrics.r_multiple`, no fee handling; the basis label is `realised, before tax; gross of fees`. V255-1 Step 1 re-runs `git grep -n "fee" swingbot/core/analytics/metrics.py` and records the result in the spec's `## Results`; a hit that applies a fee to `r_multiple` stops the task with `BLOCKED`.
4. **Overview upgrades, not new charts (brief 0.1; applies to plan v257).** The equity `sb-time-series kind="area"`, the synced `kind="baseline"` drawdown pane (`TimeScaleSync`), the losing-streak fact and the `sb-histogram` stay; V257-1/V257-2 (plan v257) change their header, data source and markers. `performance.distributions.r_multiples` stays on the server (other readers may exist); the overview stops reading it.
5. **TradeChart users (brief 0.2); toolbar everywhere (controller, 2026-11-29).** (The overview half now lives in plan v257; its V257-1 carries the overview toolbar.) TradeChart hosts: `plan-chart.ts`, `ticker-detail.ts`, `gallery.ts` (two demos); the overview keeps `sb-time-series`. Per spec §4 "the same on every full-size chart", the overview's equity + drawdown panel also gets `sb-chart-toolbar`, showing only fullscreen ⤢: no range pills (its range is the scope bar) and no overlay toggles (it has none). Fullscreen there renders a second equity + drawdown pair synced by its own `TimeScaleSync` (V257-1).
6. **Daily-estimate label (brief 0.12 / §5).** The box label keeps the existing wording: `MFE ≈ +1.4R est. (daily bars)` using `EXCURSION_EST_LABEL`. Rule: any `excursion_source === 'daily'` row is an estimate on the chart (spec §1.3: daily bars include range before the fill and after the exit), which is wider than `isDailyEstimate(source, heldDays)` (hold < 2 days) used by the trade-detail rows; that function is not changed.
7. **Per-chart memory (brief 0.4).** `ChartPrefs` keeps `visible`/`toggle` (the global record under `sb.chart.layers`) and adds `visibleFor(key)`/`toggleFor(key, layer)` under `sb.chart.layers.<key>`; a key with nothing stored inherits the global record. `mfeMae` joins `ChartLayer`. The loader keeps validating known keys only.
8. **Chart data source (brief 0.5).** `/market/chart` is unchanged. R basis, fills and excursion come from `TradeRow` (`TradeDetailStore.trade()`), the journal entry (`TradeDetailStore.journal()`, already loaded from `GET /trades/<id>/journal`) and the TP1 time from `TradeDetailStore.timeline()` (first `PARTIAL` event's `at`). When `partialAt` is null the TP1 marker snaps to the first bar after entry whose range reaches `banked_exit_price`. The plan line for the stop is drawn at `risk_stop` when the row carries it (`levelsWithBasis`), and `levels.stop` otherwise.
9. **Journal writers (brief 0.6).** Prices are computed inside `mfe_mae` (`excursion_prices`, called by `_result`), so `build_entry` needs no new branch and `_changes` adds two keys. `pnl_calendar.ROW_KEYS` and `CalendarTrade` do not change.
10. **Endpoint population (brief 0.7).** Both bodies select `TradeLog` closed trades through `select(closed_only(...), scope)` and compute `metrics.r_multiple`; trades with no computable R are skipped and counted in `skipped_n`; `n` is the computable-R count, so bins sum to `n`. No `to_account_currency` (R only; avoids FX fetches). The routes compute directly like `analytics_journal`; v250 had not landed when planned, and both bodies use the `(scope, *, all_raw=None)` signature its view registry (V250-12) expects, so registering them there is a later one-line follow-up, not v255 work.
11. **Daily-R trades (spec gap; the body is V255-3 here, the panel and link are plan v257).** The day panel needs that day's trades; `daily_r_body` adds `trades: [{trade_id, ticker, strategy, r}]` per day so the panel matches the heatmap's scope exactly. The "Show these trades" link opens `/trades?status=closed&closed_from=<date>T00:00:00+00:00&closed_to=<next date>T00:00:00+00:00` (UTC, matching `day_of`'s slice); the trades list does not carry the analytics scope, so the panel says `Trades list shows every close that day`. Flagged for the controller.
12. **Fullscreen and Back (brief 0.10).** v255 owns it: `sb-chart-fullscreen` renders a `<dialog>` opened with `showModal()`, which stacks above v254's drawer `<dialog>` in the top layer. Opening pushes a history entry; `popstate` closes the dialog; ✕ or Esc closes and calls `history.back()` only when its own entry is on top. The fullscreen chart is a second `TradeChart` created on open (`chartKey="fullscreen"`), so the page chart keeps its zoom and the detail keeps its scroll and selection.
13. **Canvas draw-in (brief 0.11; applies to plan v257).** `DrawIn` gains drawShape `'canvas'`: a `clip-path` reveal of the chart host, once per key (its existing no-replay gate), skipped when `MotionService.animate()` is false, with the keyframe added under the one reduced-motion block. Never re-run on a refetch.
14. **Compact chart in the detail (controller, 2026-11-29).** `TradeDrawer` (V254-16) provides its own `ChartStore`, fetches the trade's journal from `GET /trades/<id>/journal` (`ApiClient.tradeJournal`, the same source as the full chart) for a CLOSED row, and renders `<sb-plan-chart [ticker] [tradeId] [trade]="row()" [journal]="journal()" [compact]="true">`. Closed trades therefore get MFE/MAE boxes (spec §1.3, on by default; compact has no toolbar, so the layer is forced on there) and the ruler shows the exit R (Handoff 15). Open rows skip the fetch. A reply for an earlier selection is dropped; an error or `journaled: false` gives `null` (no boxes, never an error state on the chart). Compact = price pane, info strip, ruler; no indicator panes, no toolbar.
15. **Ruler dot.** Open trades: `rAt(current_price)`; closed trades in a detail view: `rAt(runner_exit_price ?? exit_price)` (the exit's price position on the same scale as the ticks), labelled with that R. No target → no ruler.
16. **Equity header figures (applies to plan v257).** R: `max(drawdown_r)`. Money: peak-to-trough of `cum_pnl` (existing `maxDrawdown`). Percent: peak-to-trough of `cum_pct`, which the server computes as `cum_pnl / window_balance × 100`, the dashboard's equity basis. One R is about 2% of the balance at sizing time under the 2% dollar-risk cap, so the R and percent figures differ by fills, smaller capped sizes and balance drift; the header's hint says so. The spec's "recovered in" text does not exist on the overview; nothing is added for it.
17. **Part 2 interface additions (for V255-9).** `excursionBoxes(row, journal, palette, bars: readonly ChartBar[] = [])` (the third parameter is the palette, as committed in part 2b) — V255-9 passes `data.ohlcv` so box corners sit on bar times (otherwise `timeToCoordinate` is null and nothing draws). `BoxSpec.dash?: readonly number[]` in `box-primitive.ts`. `PlanLines.render(…, basis = null, rOnPlot = true)` gains two optional trailing parameters; V255-9 passes the R basis and `rOnPlot = !phone`. MFE/MAE rounding to 0.0R draws no box.
18. **Split (controller, 2026-11-29).** Part 3 split V255-8 and V255-9 (each over 20 KB), which took the ledger past 20; the plan is cut along the spec seam. Old V255-15..V255-19 (overview charts and overview audit) became V257-1..V257-5 in plan v257; Handoff 4, 11 and 16 apply there and are copied into its index. New V255-15 audits and releases the trade-chart half (ui minor, bot patch); plan v257 bumps ui minor on its own.
19. **Part 3 writer's notes (controller-accepted, 2026-11-29).**
    - V255-9 adds protected `visible`: compact uses fixed layers; V255-11 switches it to `visibleFor(chartKey)` with `mfeMae` forced on in compact. `availableLayers` is `[]` in compact.
    - On a coarse pointer the chart disables its own touch drags (pinch zoom stays) so `TouchCrosshair` (V255-8b) drives the crosshair (V255-9b).
    - V255-11 binds the range pills through `ChartStore.setWindow` with exported `rangeKeyFor` and `windowFor`; a null window shows `6M` active (server default 120 bars).
    - The toolbar's ⤢ emits `fullscreen` with no listener until V255-12 wires it.
    - V255-10 rewrites the drawer spec case `'summarises the loaded row without requesting data'` (the drawer now fetches `/market/chart` and, for CLOSED rows, `/trades/<id>/journal`) and adds a fake `EventStream` provider.
20. **Part 3 interface additions (for parts 4/5 and v257).** V255-9 exports `markSpecs(markers, boxes, toY, textVisible, palette)`, `pricePaneReferences(levels, extra)`, `createPricePane(…, paneIndex = 0, extra = () => [])`; `availableLayers` order `plan, (mfeMae), rsi, macd, keltner, volumeProfile`. V255-9b fixes template order strip → `.plot` (canvas + card) → ruler and adds private `touch: TouchCrosshair | null`; **V255-13's pill goes inside `.plot`**. V255-10: `COMPACT_CHART_HEIGHT = 300` (full 520), exported `partialTime(timeline)`, `chartKey` `'compact'`/`'trade'`; `TradeDrawer` has its own `ChartStore` and protected `journal` (switchMap, `startWith(null)`). V255-11: `DEFAULT_RANGE_KEY = '6M'`, `rangeKeyFor`, `windowFor`, `LAYER_LABELS`, `TradeChart.shownBoxes`; `COMPACT_LAYERS.mfeMae = true`; toolbar `aria-label` "Chart controls". **V255-12** binds `(fullscreen)` on the toolbars in `plan-chart.ts` and `ticker-detail.ts` and gives the fullscreen `TradeChart` `[chartKey]="'fullscreen'"`. v257's overview bar is `ChartToolbar` with no inputs (renders only ⤢; pinned in the toolbar spec). Drawer hosts (`dashboard.spec.ts`, `trades.spec.ts`) may need the fake `EventStream` provider (V255-10 Step 5).
21. **Split (controller, 2026-11-30).** V255-12 passed 20 KB: V255-12 builds `sb-chart-fullscreen`, V255-12b binds it into `plan-chart.ts` and `ticker-detail.ts`. Where Handoff 20 says V255-12 binds `(fullscreen)`, read V255-12b. (The 20-task plan cap was removed by the partner later on 2026-11-30: a further split is a `b` row.)
22. **Partner, 2026-11-30: draw-in moves to plan v257.** V255-13 passed 20 KB and is split into V255-13 (rules, component) and V255-13b (wiring, per-host `live` table), which made 21 rows; old V255-14 (canvas draw-in) became V257-0 and the id V255-14 is retired. Handoff 13 applies there. Until v257 ships, the fullscreen chart and `sb-time-series` appear with no reveal. V255-15 checks that the pill (`.plot > sb-live-pill`, `pointer-events: none`) leaves plan tags readable at 390 px with the `STALE 3m` and `CLOSED` chips.
23. **Part 5 (controller, 2026-11-30).** V255-15 (42 KB whole) is split into 15 (audit rules), 15b (browser probes), 15c (runs, release); the plan has 22 tasks. 15b also fixes a V255-11 defect: in fullscreen at 390 the `Layers` menu opened about 90 px past the left edge. Known and left alone: toolbar targets are 44 px on phone or coarse pointer only, so a mouse window at 640–1023 gets 32 px; Handoff 12's fullscreen over a v254 sheet is reachable only in V255-12's unit test, because the compact chart has no toolbar. At 390 the pill never covers the axis price numbers but can cover a plan line's title at nearly the same price; the info strip repeats the level. **Partner, 2026-11-30: accepted as written.**
24. **Deviation (controller, 2026-12-08).** V255-11b's "toolbar as a second `page-primary` child" of `TickerDetail` breaks `workspace-consistency.spec.ts` (one element per page slot). The gate wins: toolbar and chart container share one `page-primary` wrapper, toolbar first. Same screen result; V255-12b and V255-13b select inside that wrapper.
