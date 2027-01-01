# v283 — Analytics consolidation: seven tabs, better charts, a Tickers tab (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** ui minor · bot none
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2027-01-01-v283-analytics-consolidation-design.md](../specs/2027-01-01-v283-analytics-consolidation-design.md)
**Brief:** `.superpowers/briefs/2027-01-01-v283-analytics-consolidation.md` (code as on `341a8b81d`)
**Mockup:** `docs/superpowers/specs/v283-mockups/1-analytics-tabs.html` (chart reference; the spec text wins)
**Tech stack:** Python 3.11, Flask, numpy, Postgres-backed stores; Angular (zoneless, signals), SVG, vitest, pytest.

## Goal

The partner wants one page that answers two questions: how is the bot doing, and what should change.
Analytics does neither well today. It has ten tabs, several answering the same question. Ticker results
sit behind the last entry of a menu, and on 2027-01-01 the 20-trade floor blanked the average and win rate
of 56 of 89 tickers. Several charts hide their own answer: one outlier puts nearly every trade in one bar
of the exit-efficiency chart, exit reasons show how often but not how much R, and the hold-time chart is
about to drop trades without saying so, because it stops at 2,000 and the book held 1,894.

Once this ships, Analytics has seven tabs, each named by the question it answers: Overview, Tickers, Edge,
Execution and Benchmark in the row, Pipeline and Tuning under More. Edge and Execution have a small view
switch. A new Tickers tab ranks every ticker by total R and shows how much evidence stands behind each
one. Each tab leads with one large chart. Every old link opens the tab and view that now holds its content.

It works by letting the server compute every new figure in a few small read-only bodies, one trade load
per view and no per-trade lists, while the browser only draws them with a handful of new shared charts.
Averages get a likely range that respects trades of one week moving together, and the ticker chart shows
the spread that luck alone would give, so a ranking is never mistaken for proof.

It does not change what the bot scans, alerts, sizes or trades, the exit-reason mapping, the 23h
comparison's "Not filled" grouping, any table in the database, or the page frame, tokens and motion that
v277 and v278 own. Benchmark, Pipeline, Tuning, Cancelled and 23h vs regular move or stay as they are.

It worked when the partner can name the best and worst tickers, and the evidence behind each, from the
Tickers tab without opening a menu; when no information from the ten old tabs is missing except the panels
the spec replaces; and when the layout audit exits 0 at all six widths in both themes for each release.

## Architecture

- **Start gate.** Nothing is built until v278 release 1 is merged. V283-1 re-runs every row of
  **v278 assumptions** on merged code; a task that consumes a row repeats its gate command as step 1.
- **Bodies in core, routes thin.** New modules under `swingbot/core/analytics/` hold pure bodies; the admin
  routes only parse scope and serve. The refresher must never import `swingbot.admin`.
- **Four new bodies, two extended.** `/analytics/tickers`, `/analytics/edge`, `/analytics/trend`,
  `/analytics/overview` are new. `/analytics/exit-quality` and `/analytics/partials` gain blocks.
  `performance_body` (complexity 17, baselined) gains nothing: months and the 100-trade series live in the new bodies.
- **Prebuilt one release at a time.** All routes exist from the backend group on, computed on request; the
  default view of each is registered with the refresher only in the release whose page reads it, so the
  VM never builds a view nobody opens.
- **Tab and view are one pure contract** (`stores/analytics-tabs.ts`): URL parsing, old links, the screen a
  tab and view open, which screens take filters. Store, shell, palette and redirects all read it.
- **Release 1 re-homes, later releases redraw.** In release 1 the old tab components are mounted unchanged
  inside the new tabs and views. Releases 2 and 3 replace them screen by screen.

## Global Constraints

- **Shapes live once.** JSON and TypeScript shapes, component inputs and module signatures are final in `## Shared contracts` of this index. Read the block your ledger row names (`S1` to `S12`, `C1` to `C12`) before writing; never restate one differently.
- **Implementation waits for the v278 release 1 merge.** Worktree only; no feature code in V283-1.
- **Caveat.** `PERFORMANCE_CAVEAT` ("Paper trades (simulated fills), gross of commissions and slippage, pre-tax.") is visible text under the lead of Overview, Tickers, both Edge views, Exits and Runner, and is in the hint of every new panel that shows a result.
- **Small samples.** Ticker and strategy rankings show averages with their trade count and a mark under 20 trades; cells, group averages and ranges elsewhere keep the 20-trade floor (`aggregate.MIN_CELL_N`) and show only the count.
- **R.** Every R goes through `metrics.r_multiple`. A trade with no computable R counts in the trade total and adds nothing to R. None is never 0. Win rate is wins ÷ (wins + losses).
- **Resampling** is seeded (`stats.WEEK_BOOTSTRAP_SEED` = 42), 10,000 draws, inputs put in canonical order first, so the same book in any order gives the same bytes. `instrument/stats.py` is called, never edited.
- **Wording.** Past tense; no text may read as advice to buy, drop or favour a ticker; no group is "proven"; the 23h verdict is never worded as a conclusion. Plain words, a unit in words on every chart.
- **Units.** The R / % / money switch is shown on Overview only (and on Tuning if v278 left it there) and hidden on every other screen, which reads in R.
- **Money** figures (Tickers, Overview) use account-currency copies (`view_bodies.scoped_closed`). Edge and trend hold no money and read `select(closed_only(_book(all_raw)), scope)`: `scoped_closed` also reads exchange rates, an input their `ViewSpec` does not declare.
- **No** schema change, migration, new write path, scan, alert, plan or exit change. `exit_reason_bucket` and the rth "Not filled" grouping stay as they are. `/analytics/by-dimension` bodies stay byte-identical (`tests/admin_perf/golden/analytics_by_dimension_*.json` never re-recorded).
- **Memory budget, made concrete.** No per-trade list in a new body (series have at most one point per closing day); the closed book is read once per body; `len(json.dumps(body).encode())` on the 2,000-trade, 100-ticker, 365-day synthetic book stays at or below: tickers 100,000, edge 20,000, trend 100,000, overview 40,000, the four new exit-quality blocks together 10,000, `flow` + `hold_on` 3,000. Over a cap: change the shape with the controller, never the cap. A read-only refresher memory look follows each deploy.
- **Complexity** of every function written or changed is below 15; `performance_body` may not grow past 17.
- **Look.** v277 tokens only; `--pos` / `--neg` mean gain and loss, always with a sign or position too; neutral series use ink; amber stays interactive. One lead chart per tab on the page ground without a box; supporting panels are `sb-panel`. Grid is v278's `.sb-grid-12` with `.sb-span-6` / `.sb-span-12`; one column below 1024.
- **Charts.** SVG drawn at the box's own width (`chartWidth`), round ticks, text at least 12.5px, touch targets and phone/tablet rows at least 44px, tooltip on hover, tap and keyboard focus, a table or labelled equivalent for screen readers, `sbDrawIn` for motion. Labels never overlap or leave the chart: the less important one drops and stays in the tooltip.
- **States.** Each panel keeps its own loading, error with retry and empty state. An empty filter result never renders as zeros and says to widen the filters; a one-sided result says so in its empty half; a filter change keeps the old chart until the new one arrives.
- **Widths** 390, 640, 768, 1023, 1024, 1440, both themes (`desk`, `navy`); nothing scrolls the page sideways.
- **A new `sb-` component** in `frontend/src/app/ui/` ships its spec, a gallery entry and, for SVG, an `SVG_PRIMITIVES` entry in `ui/svg-colour.spec.ts`. An existing component is extended only through optional inputs whose defaults leave today's DOM unchanged, pinned by a test.
- **Tests** of a removed panel are deleted or rewritten in the same task, never skipped. Narrow runs only: `python scripts/dev/testrun.py file <path>`; `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/<path>.spec.ts`. No task runs a full suite; CI does, and Claude watches the run after each push. Database-backed tests run after `/replicate-prod-db`.
- **Traps.** `Tuning` reads `strategies().contribution` (`tabs/tuning.ts:280`): that block stays. `store.minCellN` reads `exitQuality()`. `store.heatGrid()?.cols` feeds the filter bar's horizon list until V283-27 moves it to the edge body. A prebuilt builder may read only the inputs its `ViewSpec` declares.

## Review Focus

- **A bookmark to an old tab, then a click on another view** (`?tab=cancels`, then Exits): the URL must become `?tab=execution` with no leftover old id, or the click appears to do nothing — test in V283-14 and V283-16.
- **A filter that leaves one ticker, or only winners:** rankings show each name once, the empty half says so, and no luck band is drawn for a comparison of one — tests in V283-3, V283-4, V283-21 and V283-40.
- **A young or old-format book** (no entry date, horizon `1m`, no score, closes older than the R fields): left-out trades are counted in the text, totals still reconcile, no range is drawn from fewer than 20 usable trades — tests in V283-2, V283-6 and V283-7.
- **A plan closed in full at the first target** (`tp1_fraction` 1.0, no PARTIAL in its history) counts as having reached the target, not as "did not reach it" — test in V283-11.
- **Money selected, then the tab is changed or the page reloaded:** the other tabs read in R with no money label, and Overview still shows money on return — tests in V283-16 and V283-42.

## Parallelisation

One implementer runs at a time (partner's standing rule), so the waves are an order, not a fan-out. Tasks in one wave share no file and no unmet contract.

| Wave | Tasks | Why this order |
|---|---|---|
| 1 | V283-1 | start gate on merged v278 code |
| 2 | V283-2, V283-9 | new pure modules; V283-9 also edits `view_bodies.exit_quality_body` |
| 3 | V283-3, V283-6, V283-10, V283-11 | 3, 6, 11 consume `mean_range` or the test book of V283-2; 10 edits the same `exit_views.py` as 9 |
| 4 | V283-4, V283-7, V283-8 | 4 needs 3; 7 edits 6's `edge_body.py`; 8 needs the book only, but shares `api_v1/analytics.py` with 7 (7, then 8) |
| 5 | V283-5, V283-5b, V283-12 | 5 and 12 edit `api_v1/analytics.py` (5, then 12); 12 needs 4 and 8; 5b is free |
| 6 | V283-13, V283-14, V283-18 | client models / pure tab contract / chart kit: disjoint |
| 7 | V283-15, then V283-16, then V283-17 | `analytics.store.ts`, `analytics.ts`, then the links that point at the result |
| 8 | V283-19, V283-20 | both edit `gallery.ts` and `svg-colour.spec.ts` (19, then 20) |
| 9 | V283-21, then V283-22 | both edit `tabs/tickers.ts` |
| 10 | V283-23 | release 1 check; merge and deploy before wave 11 |
| 11 | V283-24, V283-25, V283-26, V283-30, V283-31, V283-32, V283-33 | the component tasks share `gallery.ts`: run in id order |
| 12 | V283-27, V283-28, V283-29 | 28 mounts 27's panel; 28 and 29 edit `analytics.ts` and the store |
| 13 | V283-34, V283-34b, V283-35 | 34 needs 30 to 32; 34b draws 34's functions; 35 needs 33 and edits the same loading and coverage specs as 34b |
| 14 | V283-36, then V283-37 | the client stops reading before the server stops sending |
| 15 | V283-38 | release 2 check; merge and deploy before wave 16 |
| 16 | V283-39, V283-40, V283-41 | registration / two components (`gallery.ts`: 40, then 41) |
| 17 | V283-42, then V283-43 | both edit `tabs/overview.ts` |
| 18 | V283-44 | removes what the old Overview read |
| 19 | V283-45 | release 3 check |

## v278 assumptions

v278's Analytics tasks (V278-19 to V278-22) were not built when this plan was written. V283-1 re-runs every
row on merged code; a mismatch stops it `BLOCKED:` with the command's output. A renamed piece is a one-line
edit here and in the consuming tasks' gate steps, never a silent substitution.

| ID | v278 piece (task) | Contract v283 relies on | Gate command (expected result) | Consumed by |
|---|---|---|---|---|
| B1 | page toolbar slot (V278-4) | `sb-page` slots `[page-toolbar]`, `[page-scope]`, `[page-primary]` in this order | `git grep -n "page-toolbar" frontend/src/app/ui/page.ts` (non-empty) | V283-16 |
| B2 | 12-column grid (V278-4) | global `.sb-grid-12`, `.sb-span-4/6/8/12`, one column below 1024; `.sb-prose` | `git grep -n "sb-span-12\|sb-prose" frontend/src/styles.scss` (both) | V283-21, 22, 27, 28, 29, 34, 35, 42, 43 |
| B3 | tab bar More menu (V278-19) | `TabBar.more = input<readonly Tab[]>([])`, `MORE_TAB_LABEL`, `button.more-item[data-id]` | `git grep -n "MORE_TAB_LABEL\|more = input" frontend/src/app/ui/layout.ts` (both) | V283-15, V283-16 |
| B4 | Analytics tab lists (V278-19b) | `ANALYTICS_PRIMARY_TABS`, `primaryAnalyticsTabs()`, `moreAnalyticsTabs(isAdmin)`, `ANALYTICS_TAB_LIST` in `analytics.ts`; the tab bar carries `page-toolbar` | `git grep -n "ANALYTICS_PRIMARY_TABS\|moreAnalyticsTabs\|page-toolbar" frontend/src/app/workspaces/analytics/analytics.ts` (all three) | V283-15, V283-16 |
| B5 | filter bar (V278-20) | `sb-scope-bar` keeps its inputs and outputs (`scope, unit, n, allTimePanels, strategies, horizons, asOf, tuning, benchmark, fxMissing; scopeChange, unitChange, cleared`) and is alone in `[page-scope]` | `git grep -n "scopeChange = output\|unitChange = output\|tuning = input\|benchmark = input" frontend/src/app/workspaces/analytics/scope-bar.ts` (four lines) | V283-16 |
| B6 | filter bar primitive is `sb-toolbar`, not `sb-filter-bar` (v277 R2) | `selector: 'sb-toolbar'`, control list with an `inlineFrom` per control | `git grep -n "selector: 'sb-toolbar'" frontend/src/app/ui/toolbar.ts` (non-empty) | V283-16 |
| B7 | Overview composition (V278-21) | exports `ALL_FIGURES_TITLE`, `OVERVIEW_PHONE_FIGURES`; `kpiTiles()`; "All figures" is an `sb-data-table` with `clientPaging="analytics-all-figures"`, columns figure, value, money, n | `git grep -n "ALL_FIGURES_TITLE\|OVERVIEW_PHONE_FIGURES\|analytics-all-figures" frontend/src/app/workspaces/analytics/tabs/overview.ts` (all three) | V283-42, V283-43 |
| B8 | tab grids and their pins (V278-22) | `gridSpans(root)` in `ui/testing/grid-spans.ts`; `tabs/tab-grid.spec.ts` with `GRID_TABS`; Edge draws Rolling ExpR first | `git grep -ln "gridSpans\|GRID_TABS" frontend/src/app` (names both files) | V283-27, 28, 29, 34, 35, 43 |
| B9 | audit flags (V278-2) | `--only`, `--widths`, `--theme`, `--open`, `--measure primary-top`; `PRIMARY_TOP_BUDGET`, `primaryTopProblem({ route, width, height, top, hasFigures })` | `git grep -n "PRIMARY_TOP_BUDGET\|export function primaryTopProblem\|export const THEMES" frontend/scripts/layout-audit-lib.mjs` (all three) | V283-17, 23, 38, 45 |
| B10 | audit route list (V278-26) | the ten Analytics routes of `341a8b81d` are still in `ROUTES`; record the merged length `L` | `node -e "import('./frontend/scripts/layout-audit-lib.mjs').then(m=>console.log(m.ROUTES.length, m.ROUTES.filter(r=>typeof r==='string'&&r.startsWith('/insights/analytics')).length))"` (`L 10`) | V283-17 |
| B11 | figure flags (V278-6) | `StatTile.phone`, `StatTile.hero` inputs; `figureCounts(root)` | `git grep -n "hero = input\|phone = input" frontend/src/app/ui/stat-tile.ts` (both) | V283-42 |
| B12 | v278 release 1 is merged | the release-1 check is done and on `main` | `git log main --oneline --grep "v278" \| head -20` names the release-1 merge; the v278 index `## Handoff` records V278-26 | V283-1 |

## Where each old panel goes

V283-23, V283-38 and V283-45 check this table line by line against the screenshots of V283-1.

| Old tab | Panel | New home | Release |
|---|---|---|---|
| Overview | figure tiles | lead figures; all of them in All figures | 3 |
| Overview | Equity, Drawdown, By month | timeline (fullscreen chart stays) | 3 |
| Overview | Outcome | bar removed; every other figure in All figures | 3 |
| Overview | R distribution, Daily R, variance band | Overview, same content | 3 |
| Attribution | Contribution, sample-size dot plot, Strategy × horizon, By horizon | Edge, What pays: the grid | 2 |
| Attribution | By direction, By weekday | Edge, What pays: Long and short, Day closed | 2 |
| Attribution | By month | Overview timeline; Month in the Full breakdown | 2, 3 |
| Attribution | Breakdown, measure switch | Edge, What pays: Full breakdown | 2 |
| Edge | Rolling ExpR, Rolling win rate | Edge, Still working?, window 100 | 2 |
| Edge | Strategy cumulative R | Edge, Still working?, six most traded | 2 |
| Edge | Calibration deciles | Edge, What pays: score bands | 2 |
| Edge | Live loss watch, Win-rate drift | Edge, Still working?, unchanged | 1 |
| Execution | Execution verdict, Overrides vs engine, Journal | Execution, Exits, unchanged | 1 |
| Execution | Exit reasons, Hold time, Exit efficiency | Execution, Exits: waterfall, hold chart, move kept | 2 |
| Partials | Funnel, Does the runner pay? | Execution, Runner: flow and sentence | 2 |
| Partials | tiles, endings, TP2 ladder, split, giveback, holds, breakdown | Execution, Runner, unchanged | 1 |
| Cancels / 23h vs RTH | all | Execution, Cancelled / 23h vs regular, unchanged | 1 |

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2027-01-01-v283-analytics-consolidation_1-gate-tickers-api.md` | V283-1 to V283-5b | start gate, likely range, luck band, Tickers body and route, poll guard |
| 2 | `2027-01-01-v283-analytics-consolidation_2-edge-exit-api.md` | V283-6 to V283-9 | Edge grid and groups, trend, exit steps and hold bins |
| 3 | `2027-01-01-v283-analytics-consolidation_3-runner-overview-api.md` | V283-10 to V283-13 | move kept, losers ahead, runner flow, Overview body, client models |
| 4 | `2027-01-01-v283-analytics-consolidation_4-tabs.md` | V283-14 to V283-17 | tab contract, store, shell, old links |
| 5 | `2027-01-01-v283-analytics-consolidation_5-tickers.md` | V283-18 to V283-23 | chart kit, skyline, scatter band, Tickers tab, release 1 check |
| 6 | `2027-01-01-v283-analytics-consolidation_6-edge.md` | V283-24 to V283-29 | prebuilt edge and trend, grid, range plot, both Edge views |
| 7 | `2027-01-01-v283-analytics-consolidation_7-execution.md` | V283-30 to V283-35 | columns, vertical waterfall, mirrored histogram, flow, Exits, Runner |
| 8 | `2027-01-01-v283-analytics-consolidation_8-cleanup-release2.md` | V283-36 to V283-38 | dead client and server code, release 2 check |
| 9 | `2027-01-01-v283-analytics-consolidation_9-overview.md` | V283-39 to V283-45 | prebuilt overview, two charts, Overview tab, cleanup, release 3 check |

## Handoff

Decisions made before or while this index was written. Partner decisions are final.

- **Partner, 2027-01-01:** the plan is written before v278 release 1 merges; implementation waits for that merge. Hence **v278 assumptions** and V283-1.
- **Partner:** tickers are ranked by total R; structure and look as in the approved mockup. The spec text wins over the mockup. Chart tasks cite the mockup's render function and line range.
- **Partner:** the unclear exit reasons and the 23h "Not filled" group are separate fixes. v283 changes neither; it splits "Reason unclear" into "no reason saved" and "saved but not mapped" with an uncapped count, because `unmapped_exit_reasons` stops at 10 rows.
- **Controller, 2027-01-01:** backend first as its own group, still behind V283-1. Releases: 1 = tab structure, old links, Tickers (V283-1 to V283-23); 2 = Edge and Execution (V283-24 to V283-38); 3 = Overview (V283-39 to V283-45). Each merges and deploys on its own. In release 1 old panels are mounted unchanged, so no interim state loses information or has a dead link.
- **Controller:** the spec's "production memory budget" had no number in the code; Global Constraints makes it concrete.
- **Controller:** no guide chapter lists any file this plan touches, so close-out records `guide: no reader-visible change` unless `guide_sources.py` says otherwise at release time.
- **Controller:** the Overview timeline is `sb-result-timeline`; `sb-timeline` is taken by `ui/timeline.ts`.

Author's calls, **check in review**:

1. **Overview's cost and earned sides are limited by sign** ("Cost most" holds only groups below zero, "Earned most" only groups above), up to five each. This also guarantees no group is on both sides. The Tickers boards rank regardless of sign, as their titles allow; under 16 tickers the better half goes to Best and the rest to Worst.
2. **Rankings at money** are ranked by money, not by R, so a bar's side always matches its sign. At % they stay in R and say so. The lead sentence is always in R, because the spec lists only the large figure, the running total and the month columns as following the switch.
3. **Series have one point per closing day** (the value after that day's last close), starting on the day the 100th usable trade closes. This keeps per-trade lists out of the new bodies.
4. **Last three months** are the three full calendar months before today's Berlin month. They are shown only when the filter covers all three and the book's first scoped close falls in or before the first of them; otherwise the sentence states the total and the distance only.
5. **Flow endings:** Second target, Trailing stop, Protected stop, Ran out of time (time and stall), Closed by hand, No second target set, Closed in full at the first target, Still open. The remaining bucket `other` is the "no mapped final ending" count in the sub-line, and unreadable plans are counted there too.
6. **Runner stays computed on request**, as `/analytics/partials` is today. It reads plans, not trades, so it is not one of the new views the refresher builds.
7. **The view switch adds a row**, which breaks v278's 176px primary-top budget on Edge and Execution. V283-17 gives those routes their own budget kind `views` (plain + 48) instead of moving the switch below the filters, which the spec forbids.
8. **No luck band under two tickers** with a computable R: the comparison would be a ticker with itself.
9. **`/analytics/heat-grid` is removed** in release 2 once the new grid replaces its only reader; about ten test files use its key as their example view and switch to `analytics.edge`. `sb-heat-grid` and `sb-dot-plot` go with it if the gallery is their last caller.
10. **Tier** is the pooled `strategy` row of the badge registry (`active_rows(preferred="yfinance")`), or none. `get_badge` is not used: it answers WEAK for a strategy that has no row, and would label it.

Found while the parts were written (binding for later parts):

- **Every new route** also joins `ANALYTICS_GETS` in `tests/admin_perf/test_read_scope_routes.py` and `PREBUILT_ROUTE_KEYS` in `tests/admin_perf/test_conditional_routes.py` in the task that adds the route (V283-5, 7, 8, 12): those lists must match the routes exactly.
- **V283-8** imports `ranked_strategies` and `total_r` from `edge_body.py` (V283-6).
- **Floors.** A grid cell's 20-trade floor counts trades with a computable R; a group's average uses the same trades as its range.
- **Empty book:** `net_r` is 0.0 and shares are 0.0, so a page tests for empty `steps` or `n` 0, never for null.
- **Trend days** are UTC `closed_at[:10]`, matching the date filter.
- **Re-recording a golden:** `record_golden.write_golden` never overwrites; delete the file first, and only the files the task names.
- **Every new route** also bumps the endpoint count in `tests/scripts/test_admin_endpoint_timing.py` when it joins the timing script, and `tests/admin_perf/test_prebuilt_etag.py` when it is prebuilt (V283-5, 24, 39).
- **V283-1** also edits `scripts/dev/ui_screenshot_diff.py::_check`, which today rejects every `?tab=` route as bounced.
- **Luck:** `luck.py` also exports `side_of(value, luck)` with a 1e-9 tolerance; the tickers and the simulated share use the same rule.
- **Tickers:** `evidence` follows `n`, not `n_r`; `total_pnl` is null when no amount is known; `worst5_r` is null for a single ticker.
- **Release screenshots** (V283-23, 38, 45): capture with `--widths 390,640,768,1023,1024,1440` and a fresh `--record-har`; a replay aborts API calls the old recording does not know.
- **`hold_on`** leaves out trades closed in full at the first target, so its N can be below today's tiles (controller, 2027-01-01). V283-35 says "whose remainder has closed" and does not expect the tile's N.
- **`gap_target`** (opened at or past the first target, closed there) counts as reached, under `tp1_full`; the old funnel and `tp1_rate` may differ by a few trades.
- **Overview sentence:** `last_months.r` is null with `n` 0 after three quiet months; the page then says no trade closed in them.
- **`GridRow`** exists in both `models.ts` and `analytics.store.ts` until V283-36: import the new one as `ResultRow` where both are needed.
- **Browser Back** keeps today's rule: tab and view clicks replace the URL, so Back leaves Analytics in one press and returning restores tab, view and filters.
- **V283-21** deletes the `INTERIM_NOTE` sentence V283-15 leaves on the Tickers tab, with a test that it is gone; release 1 never ships it.
- **V283-28 and V283-29** update the `READY` selectors in `scripts/dev/admin_data_layer_timing.py` (and its test) when they replace the attribution and edge tabs.
- **`v283-before`** keeps the old `?tab=` routes in `ui_screenshot_plan.json`; release checks compare each new screen with the old tab it replaces.
- **Scatter:** named dots are coloured by the sign of their average (colour means gain or loss everywhere); the tooltip says which side of the band they are on. `detail` may hold several lines.
- **Chance count** is printed with one decimal, never rounded to a whole ticker.
- **V283-28** deletes `ST/analytics-breakdowns.ts` (the ledger says modify): only the three removed bar lists used it. V283-36 then removes `ApiClient.analyticsByDimensions` and the `AnalyticsByDimensions` model if nothing else calls them.
- **Keep the `strategies` request on both Edge views:** the filter bar's strategy list reads it. V283-36 and V283-37 may drop `cumulative` only.
- **V283-29** adds opt-in inputs (`wash`, `focusable`, default off) to `ui/line-chart.ts` and `ui/small-multiples.ts`; V283-43 reuses them with `rollingSubline` and `latestLine` from `tabs/rolling-text.ts`.
- **Full breakdown** (V283-27): the measure switch picks the first figure column after Trades; "Followed vs paper" keeps its fixed v152 order.
- **Tooltip text in tests:** value and label are adjacent spans with no space; join the text nodes (the `tip()` / `clean` helpers of V283-19 and V283-25), never match `textContent` directly.
- **Stored rows outlive their view.** `/market/updates` raised for an unknown key, so V283-5b adds the guard in release 1, before V283-37 removes `analytics.heat_grid` in release 2. The leftover row stays in `admin_snapshots`, unread.
- **V283-36** renames the store's Tuning type `GridRow` to `TuningGridRow`, ending the name clash.
- **Kept on purpose after release 2:** calibration `deciles`, `?dims=`, and `mae` / `scatter` in exit-quality. The spec does not name them.
- **Endpoint-timing count** is 25 after V283-37; V283-39 raises it to 26.
- **Flow labels:** "All closed at first target" (`tp1_full`) and "Open, not there yet" (still open before the first target), shortened to fit. All bars share one scale, and the flow runs top to bottom in any box under 640px.
- **The partials `funnel` key** has no client reader after V283-35 and stays on the server, like the other blocks kept on purpose.
- **Overview labels:** "ExpR" and "Total R" read "Average per trade" and "Total result" there. "Open the calendar" moves beside the Compare link.
- **All figures:** Wins, Losses and Avg holding are labelled "whole main book, filters ignored", because that is what `relocated` in `performance_body` holds.
- **V283-42** also exports `OverviewFigure`, `FigureKey` and `AsOfLine` from `overview-lead.ts`; V283-43 uses them.
- **V283-44** stops `BLOCKED:` if a report, a Discord command or a snapshot reads `calendar`, `rolling_wr` or `rolling_exp_r` of the performance body (none did on 2027-01-01).
- **Plan complete, 2027-01-01:** 47 tasks, lint PASS. Next: wait for the v278 release 1 merge, then V283-1 in a worktree.

## Shared contracts

Every R is rounded to 4 decimals, money to 2, shares to 1. `null` means not known or withheld, never zero.

**S1 `Range`** (`core/analytics/ranges.py`). `quality`: `ok` from 20 distinct entry weeks, `rough` from 8 to 19, `none` otherwise (`lo` and `hi` null). `n` = usable trades, `excluded` = no entry date or no computable R.

```python
MIN_TRADES = 20; MIN_WEEKS_OK = variance_band.MIN_WEEKS; MIN_WEEKS_ROUGH = 8
class RangeItem(NamedTuple): entry_date: str; r: float            # read by stats.group_by_week
def mean_range(pairs: Iterable[tuple[str | None, float | None]]) -> dict   # {"lo","hi","n","excluded","weeks","quality"}
def trade_pairs(trades: list[dict]) -> list[tuple[str | None, float | None]]  # (berlin_entry_date, r_multiple)
def evidence_level(n: int) -> str                                 # "very_few" <5, "few" 5-19, "enough" >=20
def strategy_tiers() -> dict[str, str]                            # {"Fibonacci": "WEAK"}; absent = no tier
```

**S2 `LuckBand`** (`core/analytics/luck.py`): `luck_band(rs: list[float], counts: Iterable[int]) -> dict[int, Luck]`, `Luck(lo: float, hi: float, outside_share: float)`, all unrounded. 10,000 simulated means per count, percentiles 2.5 and 97.5, a running sum of 10,000 floats (never a draws × counts matrix). "Outside" is strictly outside for the band, the tickers and the share.

**S3 `GET /analytics/tickers`** (`core/analytics/ticker_body.py::tickers_body(scope, *, all_raw=None) -> dict`)

```json
{"rows": [{"ticker": "AAPL", "n": 24, "n_r": 23, "wins": 12, "losses": 10, "total_r": 9.1, "total_pnl": 412.5,
           "avg_r": 0.3957, "win_rate": 54.5, "long_r": 8.0, "short_r": 1.1, "last_close": "2026-12-30",
           "evidence": "enough", "outside": null, "cum": [["2026-09-01", 1.25]]}],
 "summary": {"ahead": 41, "tickers": 89, "best5_r": 120.0, "worst5_r": -60.5},
 "luck": {"band": [{"n": 1, "lo": -1.0, "hi": 3.1}], "outside_n": 6, "chance_n": 3.8},
 "scope": {}, "n": 1894}
```

Rows by `total_r` descending, then ticker; a row with `total_r` null is last. `avg_r` and `win_rate` are not blanked under 20. `outside` is `"above"`, `"below"` or null. `long_r` / `short_r` are null with no trade on that side. `luck` is null under two tickers with a computable R. `best5_r` / `worst5_r` sum the first and last five of the rows with a computable R; under ten such tickers the two halves (the odd one goes to best), so none counts twice. `band` holds each count a ticker has plus at most 40 evenly spaced counts between.

**S4 `GET /analytics/edge`** (`core/analytics/edge_body.py::edge_body(scope, *, all_raw=None) -> dict`)

```json
{"grid": {"bands": [{"id": "w2_4", "label": "2 to 4 weeks", "short": "2–4w"}],
          "rows": [{"strategy": "RSI", "tier": "WEAK", "n": 120, "total_r": 4.2, "cells": [{"n": 40, "avg_r": 0.1}]}],
          "others": {"strategy": null, "tier": null, "n": 300, "total_r": -8.0, "cells": []},
          "all": {"strategy": null, "tier": null, "n": 1894, "total_r": 50.0, "cells": []},
          "others_strategies": 21, "outside": {"short": 3, "none": 12}},
 "groups": {"score": {"rows": [{"key": "40-49", "n": 302, "avg_r": 0.258, "range": {}}], "missing": 17},
            "confluence": {}, "dow": {}, "direction": {}},
 "ranges_shown": 24, "horizons": ["2w", "4w"], "min_cell_n": 20, "scope": {}, "n": 1894}
```

`HORIZON_BANDS`: `w2_4` (`2w`,`4w`), `m2_3` (`2m`,`3m`), `m4_6` (`4m`,`5m`,`6m`), `m7_9` (`7m`,`8m`,`9m`). `cells` always has four entries (shortened above). At most twelve rows, by `n` then name. `others` is null when no strategy is folded. `outside.short` = `1w`; `outside.none` = any other horizon or none. Per row: cell counts + that row's outside trades = `n`; over the book: `sum(all.cells.n) + outside.short + outside.none == n`. Group rows are in natural order (score ascending, count ascending, Mon to Sun, `bullish` then `bearish`); `avg_r` is the mean over usable trades, null under 20 usable.

**S5 `GET /analytics/trend`** (`core/analytics/trend_body.py::trend_body(scope, *, all_raw=None) -> dict`)

```json
{"rolling_exp": {"window": 100, "needed": 0, "points": [{"date": "2026-10-01", "value": 0.12}]},
 "rolling_wr": {"window": 100, "needed": 0, "points": []},
 "strategies": [{"strategy": "EMA35", "tier": null, "n": 210, "total_r": 12.5, "cum": [["2026-07-06", -0.8]]}],
 "scope": {}, "n": 1894}
```

`rolling_by_day(values: list[tuple[str, str, float]], window: int = 100) -> dict` takes `(closed_at, trade id, value)`; win rate feeds 100.0 / 0.0 for won or lost trades only. `needed` = trades still missing to the first point.

**S6 exit-quality additions** (`core/analytics/exit_views.py`), keys merged into `exit_quality_body`

```json
{"exit_steps": {"steps": [{"id": "runner_tp2", "n": 162, "total_r": 483.8, "avg_r": 3.07, "folded": []}],
                "net_r": 50.0, "unclear": {"n": 610, "no_reason": 271, "unmapped": 339}},
 "hold_histogram": {"bins": [{"from_min": 4, "to_min": 8, "wins": 30, "losses": 20, "win_share": 6.5, "loss_share": 3.6}],
                    "winners": {"n": 800, "median_min": 210.0}, "losers": {"n": 774, "median_min": 150.0}, "missing": 2},
 "move_kept": {"bins": [{"lo_pct": 0, "hi_pct": 10, "n": 4}], "n": 632, "below": 1, "above": 3, "median": 0.71},
 "losers_ahead": {"bins": [{"from_r": 0, "to_r": 0.25, "n": 444}], "n": 774,
                  "reached_1r": {"n": 500, "won": 430, "lost": 55, "other": 15}}}
```

Functions: `exit_steps(closed)`, `unclear_exit_counts(closed) -> {"no_reason", "unmapped"}`, `hold_histogram(closed)`, `move_kept(trusted)`, `losers_ahead(trusted)`. Step ids: the `EXIT_REASONS` names, plus `other_gains` and `other_losses`; `folded` lists the reasons inside those two as `{"id","n","total_r"}`. Reasons with `n` 0 are left out. `other` is never folded. Order: gains largest first, `other_gains`, then losses largest first, `other_losses`. `net_r` is the rounded sum of the rounded steps. Hold bins: the first is 0 to 4 minutes, each next one doubles; contiguous from the first to the last one used; only trades won or lost. Losers-ahead edges: 0, 0.25, 0.5, 0.75, 1, 1.5, 2, open (`to_r` null).

**S7 partials additions** (`core/analytics/runner_flow.py`), keys added by `partials.build_report`

```json
{"flow": {"filled": 1310, "open_before": 40, "not_reached": 855, "reached": 415,
          "endings": [{"id": "tp2", "n": 170, "r_n": 168, "vs_all_out": 0.51}], "unmapped": 18, "unreadable": 0},
 "hold_on": {"n": 405, "actual_r": 1.84, "all_out_r": 1.79, "avg_diff": 0.05, "range": {}}}
```

Ending ids in order: `tp2`, `trail`, `floor`, `time`, `manual`, `no_tp2`, `tp1_full`, `open`; `n` 0 is left out. `filled = open_before + not_reached + reached`; `reached = sum(endings.n) + unmapped + unreadable`. `hold_on` covers measured runners that kept a part (`PartialTrade.measured` and `1.0 - fraction > 1e-6`); its range is `mean_range` of `delta_r` by `PartialTrade.fill_date` (new field, Berlin date of the fill, default None); null with no such runner.

**S8 `GET /analytics/overview`** (`core/analytics/overview_body.py::overview_body(scope, *, all_raw=None, today=None) -> dict`)

```json
{"lead": {"total_r": 50.0, "below_peak_r": 12.5, "last_months": {"from": "2026-10", "to": "2026-12", "r": 8.1, "n": 410}},
 "months": [{"month": "2026-12", "r": 3.2, "n": 140, "pnl": 210.5, "return_pct": 1.1}],
 "rolling": {"window": 100, "needed": 0, "points": []},
 "rankings": {"tickers": {"groups": 89, "r": {"cost": [], "earned": []}, "money": {"cost": [], "earned": []}}, "strategies": {}},
 "scope": {}, "n": 1894}
```

Ranking row: `{"key", "tier", "n", "total_r", "total_pnl", "evidence"}`; `tier` is null for tickers. `cost` is most negative first, `earned` largest first, five at most. `below_peak_r` equals the last point's `drawdown_r` of `equity_curve_body`; `return_pct` and `pnl` equal `calendar_returns` for that month, null when it has none.

**S9 routes and fingerprints.** All four take the `BookScope` parameters, the decorator stack of `/analytics/exit-quality`, viewer access. Keys `analytics.tickers`, `analytics.edge`, `analytics.trend`, `analytics.overview`, variant `""`, default scope only. Inputs: tickers `trades, fx`; edge `trades`; trend `trades`; overview `trades, fx, account, berlin_date`. Ranks 22, 24, 26, 55. Registering one key = `prebuilt_views._book_views`, `admin_snapshots.SNAPSHOT_ROUTES`, `admin_refresh._SNAPSHOT_KEY`, `prebuilt_read._SCOPED_ROUTES`, a verdict line in `docs/superpowers/results/2026-10-29-v204-measure-first.md`, and the pins in `tests/admin_snapshots/test_build_analytics.py`, `test_prebuilt_views.py`, `tests/admin_perf/test_prebuilt_read.py`, `test_conditional_routes.py`.

**S10 TypeScript models** (`frontend/src/app/api/models.ts`): `LikelyRange`, `TickerRow`, `AnalyticsTickers`, `GridCell`, `GridRow`, `RangeGroupRow`, `RangeGroup`, `AnalyticsEdge`, `RollingSeries`, `StrategyTrend`, `AnalyticsTrend`, `ExitStep`, `HoldHistogram`, `MoveKept`, `LosersAhead`, `RunnerFlow`, `HoldOn`, `RankingRow`, `RankingSides`, `Ranking`, `AnalyticsOverview`, field for field as S1 and S3 to S8 (snake_case, `extends Scoped`). `AnalyticsExitQuality` and the partials type gain the S6 and S7 keys. Client: `analyticsTickers(scope?)`, `analyticsEdge(scope?)`, `analyticsTrend(scope?)`, `analyticsOverview(scope?)`.

**S11 tab contract** (`frontend/src/app/stores/analytics-tabs.ts`, pure)

```ts
export type AnalyticsTab = 'overview' | 'tickers' | 'edge' | 'execution' | 'benchmark' | 'pipeline' | 'tuning';
export type AnalyticsView = 'pays' | 'still' | 'exits' | 'runner' | 'cancelled' | 'rth';
export type AnalyticsScreen = Exclude<AnalyticsTab, 'edge' | 'execution'> | AnalyticsView;
export interface ViewOption { value: AnalyticsView; label: string }
export const ANALYTICS_TABS: readonly AnalyticsTab[];
export const TAB_VIEWS: Readonly<Partial<Record<AnalyticsTab, readonly ViewOption[]>>>;   // first = default
export const LEGACY_TABS: Record<string, AnalyticsTab>;                                    // current entries, unchanged
export const MOVED_TABS: Record<string, { tab: AnalyticsTab; view: AnalyticsView }>;       // attribution, partials, cancels, rth-cf
export function resolveTabView(tab: string | null, view: string | null): { tab: AnalyticsTab; view: AnalyticsView | null };
export function screenOf(tab: AnalyticsTab, view: AnalyticsView | null): AnalyticsScreen;
export function tabViewParams(tab: AnalyticsTab, view: AnalyticsView | null): { tab: string | null; view: string | null };
export const UNSCOPED_SCREENS: ReadonlySet<AnalyticsScreen>;                               // cancelled, rth
export const UNIT_SCREENS: ReadonlySet<AnalyticsScreen>;                                   // overview, tuning
```

Labels: `What pays`, `Still working?`, `Exits`, `Runner`, `Cancelled`, `23h vs regular`. A moved tab ignores a `view` beside it. An unknown view gives the default; the default view writes `view: null`. `stores/analytics.store.ts` re-exports the names it exported before.

**S12 store** (`AnalyticsStore`): state `view: AnalyticsView | null`; computed `screen`; `setTab(tab, view, loadNow = true)`, `resolveTab(tab, view)`; `LOADERS` / `RESOLVERS` keyed by `AnalyticsScreen`; state and `PanelKey` pairs `tickers`, `edge`, `trend`, `overview` with `<key>Error`. `scopeFromParams` and `scopePatchFromParams` return `view` beside `tab`; `scopeToQueryParams(tab, view, scope, unit)`.

**Components.** `frontend/src/app/ui/`, all `OnPush`, signal inputs. Chart values are numbers; text comes from `format` functions.

| ID | Selector (file) | New or extended | Inputs and outputs |
|---|---|---|---|
| C1 | marks kit (`chart/marks.ts`, no component) | new | `nearestMark(marks: readonly { x: number; y?: number }[], x: number, y?: number): number` (−1 when empty); `stepMark(current: number, count: number, key: string): number \| null` (arrows, Home, End; null = not handled); `fitLabels(labels: readonly { x: number; width: number; anchor: 'start' \| 'middle' \| 'end'; priority: number; y?: number; height?: number }[], box: { left: number; right: number }, gap?: number): boolean[]` (higher `priority` wins); `flipWidth(width: number): number` keeps a tooltip inside a phone chart |
| C2 | `sb-caveat-line` (`caveat-line.ts`) | new | none; shows `PERFORMANCE_CAVEAT` |
| C3 | `sb-skyline` (`skyline.ts`) | new | `columns!: { key: string; value: number; n: number; faded: boolean; detail: string }[]`, `unit!: string`, `label!: string`, `format` |
| C4 | `sb-scatter` (`scatter.ts`) | extended; gallery demo unchanged with defaults | adds `band: readonly { x: number; lo: number; hi: number }[] \| null = null`, `signedY = false`, `selectable = false`; `ScatterPoint` gains `detail?: string`, `named?: boolean` |
| C5 | `sb-result-grid` (`result-grid.ts`) | new (`sb-heat-grid` has no totals) | `cols!: { id: string; label: string; short: string }[]`, `rows!: ResultGridRow[]` (`{ key, label, tag: string \| null, cells: { n: number; value: number \| null }[], total: number \| null, n: number, kind: 'row' \| 'rest' \| 'all' }`), `floor = 20`, `unit!`, `totalLabel!`, `label!`, `format` |
| C6 | `sb-range-plot` (`range-plot.ts`) | new | `rows!: { key: string; label: string; n: number; value: number \| null; lo: number \| null; hi: number \| null; quality: 'ok' \| 'rough' \| 'none'; note: string }[]`, `unit!`, `label!`, `format` |
| C7 | `sb-histogram` (`histogram.ts`) | extended; default `bars` unchanged | adds `orientation: 'bars' \| 'columns' = 'bars'`, `tone: 'auto' \| 'pos' \| 'neg' \| 'ink' = 'auto'` |
| C8 | `sb-waterfall` (`waterfall.ts`) | extended; default `rows` unchanged | adds `layout: 'rows' \| 'auto' = 'rows'` (`auto` = vertical from 1024) |
| C9 | `sb-mirrored-histogram` (`mirrored-histogram.ts`) | new | `bins!: { label: string; up: number; down: number; detail: string }[]`, `upLabel!`, `downLabel!`, `upMedian: { at: number; label: string } \| null`, `downMedian` (`at` in bin units), `unit!`, `label!` |
| C10 | `sb-flow` (`flow.ts`) | new | `source!: { label: string; n: number }`, `branches!: { id: string; label: string; n: number; tone: 'ink' \| 'muted'; endings: { id: string; label: string; n: number; value: number \| null }[] }[]`, `valueUnit!`, `label!`, `format` |
| C11 | `sb-back-to-back` (`back-to-back.ts`) | new | `left!: BackToBackRow[]`, `right!: BackToBackRow[]` (`{ key, label, tag: string \| null, value: number, n: number, few: boolean }`), `leftTitle!`, `rightTitle!`, `leftEmpty!`, `rightEmpty!`, `unit!`, `format` |
| C12 | `sb-result-timeline` (`result-timeline.ts`) | new (`sb-time-series` has no month columns) | `points!: { date: string; value: number }[]`, `months!: { month: string; value: number \| null; n: number }[]`, `lineUnit!`, `barUnit!`, `label!`, `lineFormat`, `barFormat` |

`sb-segmented` gains `wrapPhone = input(false)` (two by two below 640, full labels), default unchanged. Workspace pieces under `workspaces/analytics/tabs/`: `tickers.ts` (`sb-tickers-tab`), `ticker-board.ts` (`sb-ticker-board`: `rows!: TickerRow[]`, `label!`), `full-breakdown.ts` (`sb-full-breakdown`), `edge-pays.ts` (`sb-edge-pays-tab`), `edge-still.ts` (`sb-edge-still-tab`). `execution.ts` and `partials.ts` keep file and selector.

## Task ledger

Paths: `CA` = `swingbot/core/analytics`, `AP` = `swingbot/admin/api_v1`, `UI` = `frontend/src/app/ui`, `ST` = `frontend/src/app/stores`, `WA` = `frontend/src/app/workspaces/analytics`, `TB` = `WA/tabs`, `LA` = `frontend/scripts/layout-audit-lib.mjs`. C = create, M = modify, D = delete. "+ spec" = its `.spec.ts`; "+ SCSS" = its `.component.scss`. Every `ui/` task also edits `frontend/src/app/workspaces/gallery/gallery.ts`.

| ID | Title | Part | Model | Files | Creates (consumed later) |
|---|---|---|---|---|---|
| V283-1 | Start gate: v278 assumptions on merged code, `v283-before` screenshots | 1 | sonnet | M `scripts/dev/ui_screenshot_plan.json` (the ten `?tab=` routes), M `tests/dev/test_ui_screenshot_diff.py` if it pins the list; results in the task report and `.superpowers/sdd/progress.md`; no feature code | verdict per row B1 to B12; `L` (audit route count); label `v283-before` |
| V283-2 | Likely range of an average, and the synthetic book | 1 | sonnet | C `CA/ranges.py`, C `tests/analytics/v283_book.py`, C `tests/analytics/test_ranges.py` | S1; test helpers `trade(i, **over) -> dict`, `big_book(n=2000, tickers=100, days=365) -> list[dict]`, `body_bytes(body) -> int` |
| V283-3 | Luck band by trade count | 1 | sonnet | C `CA/luck.py`, C `tests/analytics/test_luck.py` | S2 |
| V283-4 | Tickers body | 1 | sonnet | C `CA/ticker_body.py`, C `tests/analytics/test_ticker_body.py` | S3 |
| V283-5 | `/analytics/tickers` route, prebuilt default view | 1 | sonnet | M `AP/analytics.py`, M `AP/prebuilt_read.py`, M `CA/prebuilt_views.py`, M `CA/admin_snapshots.py`, M `swingbot/core/marketdata/shared/admin_refresh.py`, M the v204 results doc, M `tests/admin/access_expectations.py`, M `tests/admin/test_api_v1_analytics.py`, M `tests/admin_perf/analytics_endpoints.py` (+ golden), M `scripts/ops/admin_endpoint_timing.py`, M the four S9 pin tests | S9 for tickers; the registration recipe V283-24 and V283-39 repeat |
| V283-5b | The updates poll skips rows of views that no longer exist | 1 | sonnet | M `AP/market_updates.py` (`_changed_snapshot_keys`), M `tests/admin_snapshots/test_market_updates_snapshots.py` | the guard V283-37 relies on |
| V283-6 | Edge grid: twelve strategies by four horizon bands | 2 | sonnet | C `CA/edge_body.py`, C `tests/analytics/test_edge_grid.py` | `HORIZON_BANDS`, `result_grid(scoped) -> dict` (S4 `grid`) |
| V283-7 | Edge groups with likely ranges; `/analytics/edge` on request | 2 | sonnet | M `CA/edge_body.py`, M `AP/analytics.py`, M `tests/admin/access_expectations.py`, M `tests/admin/test_api_v1_analytics.py`, C `tests/analytics/test_edge_groups.py` | S4 `edge_body`, `range_groups(scoped) -> dict` |
| V283-8 | Trend body: 100-trade series, six running totals; `/analytics/trend` on request | 2 | sonnet | C `CA/trend_body.py`, M `AP/analytics.py`, M `tests/admin/access_expectations.py`, M `tests/admin/test_api_v1_analytics.py`, C `tests/analytics/test_trend_body.py` | S5, `rolling_by_day` |
| V283-9 | Exit steps, unclear split, hold-time bins in exit-quality | 2 | sonnet | C `CA/exit_views.py`, M `CA/view_bodies.py` (`exit_quality_body`), C `tests/analytics/test_exit_views.py`, M `tests/admin_perf/golden/analytics_exit_quality.json` (re-recorded, keys added only) | S6 `exit_steps`, `hold_histogram` |
| V283-10 | Move kept and losers ahead in exit-quality | 3 | sonnet | M `CA/exit_views.py`, M `CA/view_bodies.py`, C `tests/analytics/test_exit_views_journal.py`, M the same golden | S6 `move_kept`, `losers_ahead` |
| V283-11 | Runner flow and hold-on comparison in partials | 3 | sonnet | C `CA/runner_flow.py`, M `CA/partials.py` (`PartialTrade.fill_date`, `build_report`), C `tests/analytics/test_runner_flow.py`, M `tests/admin_perf/golden/analytics_partials.json` (keys added only) | S7 |
| V283-12 | Overview body; `/analytics/overview` on request | 3 | sonnet | C `CA/overview_body.py`, M `AP/analytics.py`, M `tests/admin/access_expectations.py`, M `tests/admin/test_api_v1_analytics.py`, C `tests/analytics/test_overview_body.py` | S8 |
| V283-13 | TypeScript models and client methods | 3 | haiku | M `frontend/src/app/api/models.ts`, M `frontend/src/app/api/api-client.ts` + spec | S10 |
| V283-14 | Tab, view and old-link contract | 4 | sonnet | C `ST/analytics-tabs.ts` + spec | S11 |
| V283-15 | Store, URL and shell on seven tabs; old panels mounted unchanged | 4 | sonnet | M `ST/analytics.store.ts` + spec, M `ST/analytics.partials.spec.ts`, M `WA/scope-url.ts` + spec, M `WA/analytics.routes.ts`, M `WA/analytics.ts` + spec, C `TB/tickers.ts` + spec (loading, error, empty, caveat), M `WA/analytics.loading.spec.ts`, `analytics.memory.spec.ts`, `analytics.swap.spec.ts` as they pin tabs | S12; `sb-tickers-tab`; screen to component map: `pays` attribution, `still` edge, `exits` execution, `runner` partials, `cancelled` cancels, `rth` rth-cf |
| V283-16 | View switch, hidden filters, units on Overview only | 4 | sonnet | M `WA/analytics.ts` + SCSS + spec, M `WA/scope-bar.ts` + spec (`showUnits = input(true)`), M `UI/segmented.ts` + SCSS + spec (`wrapPhone`) | `ScopeBar.showUnits`, `Segmented.wrapPhone`; `.view-switch-row` first in `[page-scope]` |
| V283-17 | Old links everywhere: redirects, palette, audit routes, budget kind | 4 | sonnet | M `frontend/src/app/app.routes.ts` + spec, M `frontend/src/app/shell/palette/palette-items.ts` + spec, M `LA` + `frontend/scripts/layout-audit-lib.test.mjs`, M `scripts/dev/ui_screenshot_plan.json` | audit routes: tickers, edge, edge still, execution, runner, cancelled, rth, benchmark, pipeline, tuning beside the bare path (`L` + 1); `PRIMARY_TOP_BUDGET.views`; audit fixture for tickers |
| V283-18 | Chart kit: nearest mark, arrow keys, label fitting; caveat line | 5 | sonnet | C `UI/chart/marks.ts` + spec, C `UI/caveat-line.ts` + SCSS + spec | C1, C2 |
| V283-19 | `sb-skyline` | 5 | sonnet | C `UI/skyline.ts` + SCSS + spec, M `UI/svg-colour.spec.ts` | C3 |
| V283-20 | `sb-scatter`: band, values below zero, nearest-point selection | 5 | sonnet | M `UI/scatter.ts` + SCSS + spec | C4 |
| V283-21 | Tickers tab: sentence, skyline, best and worst boards | 5 | sonnet | M `TB/tickers.ts` + SCSS + spec, C `TB/ticker-board.ts` + SCSS + spec | `tickerSentence(body: AnalyticsTickers): string`, `boards(rows): { best: TickerRow[]; worst: TickerRow[] }` |
| V283-22 | Tickers tab: Skill or luck, All tickers table | 5 | sonnet | M `TB/tickers.ts` + spec, M `WA/analytics.columns.ts` + spec (`tickerColumns`) | `EVIDENCE_LABELS` |
| V283-23 | Release 1 check | 5 | sonnet | M `frontend/scripts/layout-audit.allow.json` only for a browser-native finding; `docs/claude/ui-design.md` and `AGENTS.md` if a rule changed; results in the report | release 1 verdict |
| V283-24 | Prebuild the default Edge and trend views | 6 | sonnet | the registration files of S9 for `analytics.edge` and `analytics.trend`, M `AP/prebuilt_read.py`, M `tests/admin_perf/analytics_endpoints.py` (+ goldens), M `scripts/ops/admin_endpoint_timing.py` | S9 for edge and trend |
| V283-25 | `sb-result-grid` | 6 | sonnet | C `UI/result-grid.ts` + SCSS + spec | C5 |
| V283-26 | `sb-range-plot` | 6 | sonnet | C `UI/range-plot.ts` + SCSS + spec, M `UI/svg-colour.spec.ts` | C6 |
| V283-27 | Full breakdown as its own panel; horizon list from the edge body | 6 | sonnet | C `TB/full-breakdown.ts` + SCSS + spec, M `TB/attribution.ts` + spec, M `WA/analytics.ts` + spec, M `ST/analytics.store.ts` + spec (`edge` loads on `pays`) | `sb-full-breakdown`, the moved `TAKEN_CAPTION`, `rLabel`, `rateLabel` |
| V283-28 | Edge, What pays | 6 | sonnet | C `TB/edge-pays.ts` + SCSS + spec, D `TB/attribution.ts` + SCSS + spec, M `WA/analytics.ts`, M `ST/analytics.store.ts` + spec, M `ST/analytics-breakdowns.ts`, M `TB/tab-grid.spec.ts` (v278) | `sb-edge-pays-tab`; `rangeRows(group: RangeGroup, labels): RangePlotRow[]` |
| V283-29 | Edge, Still working? | 6 | sonnet | C `TB/edge-still.ts` + SCSS + spec, D `TB/edge.ts` + SCSS + spec, M `WA/analytics.ts`, M `ST/analytics.store.ts` + spec (`allTimePanelCount`: still 2, pipeline 4, else 0), M `TB/tab-grid.spec.ts` | `sb-edge-still-tab`; `rollingSubline(series: RollingSeries): string` in `TB/rolling-text.ts` (+ spec), reused by V283-43 |
| V283-30 | `sb-histogram`: columns | 7 | sonnet | M `UI/histogram.ts` + SCSS + spec, M `UI/hit-area.spec.ts` | C7 |
| V283-31 | `sb-waterfall`: vertical from 1024 | 7 | sonnet | M `UI/waterfall.ts` + SCSS + spec, M `UI/hit-area.spec.ts` | C8 |
| V283-32 | `sb-mirrored-histogram` | 7 | sonnet | C `UI/mirrored-histogram.ts` + SCSS + spec, M `UI/svg-colour.spec.ts` | C9 |
| V283-33 | `sb-flow` | 7 | sonnet | C `UI/flow.ts` + SCSS + spec, M `UI/svg-colour.spec.ts` | C10 |
| V283-34 | Execution, Exits: wording and pure functions | 7 | sonnet | M `TB/execution.ts` + spec (exported functions only) | `EXIT_STEP_LABELS`, `holdLabel(minutes: number): string` |
| V283-34b | Execution, Exits: the tab | 7 | sonnet | M `TB/execution.ts` + SCSS + spec, M `UI/async-coverage.spec.ts`, M `TB/tab-grid.spec.ts`, M `WA/analytics.loading.spec.ts`, M `scripts/dev/admin_data_layer_timing.py` + test | none |
| V283-35 | Execution, Runner | 7 | sonnet | M `TB/partials.ts` + SCSS + spec, M `TB/partials.fixture.ts`, M `TB/tab-grid.spec.ts` | `holdOnSentence(h: HoldOn): string`, `flowBranches(f: RunnerFlow)` |
| V283-36 | Remove client code nothing reads after release 2 | 8 | sonnet | M `ST/analytics.store.ts` + spec (`heatGrid`, `heatMetric`, `calibration.deciles` readers), M `frontend/src/app/api/models.ts`, M `frontend/src/app/api/api-client.ts` + spec, D `UI/heat-grid.ts`, D `UI/dot-plot.ts` (+ SCSS, specs) if only the gallery calls them, M their pins (`hit-area`, `svg-colour`, `gallery`) | the proof, by `git grep`, that no client code reads `hold_points`, `efficiency.bins`, `cumulative` or `heat-grid` |
| V283-37 | Remove server blocks and the heat-grid view nothing reads | 8 | sonnet | M `CA/view_bodies.py` (heat grid, `hold_points`), M `CA/exit_quality.py` (efficiency keeps `n` and `median`, drops `bins`), M `AP/analytics.py` (`heat-grid` route; `cumulative` in strategies), M S9's files, M the tests that use `analytics.heat_grid` as their example view (to `analytics.edge`), goldens re-recorded for the changed routes only | none |
| V283-38 | Release 2 check | 8 | sonnet | as V283-23 | release 2 verdict |
| V283-39 | Prebuild the default Overview view | 9 | sonnet | the registration files of S9 for `analytics.overview` (+ golden) | S9 for overview |
| V283-40 | `sb-back-to-back` | 9 | sonnet | C `UI/back-to-back.ts` + SCSS + spec | C11 |
| V283-41 | `sb-result-timeline` | 9 | sonnet | C `UI/result-timeline.ts` + SCSS + spec, M `UI/svg-colour.spec.ts` | C12 |
| V283-42 | Overview lead: large figure, sentence, figures, timeline | 9 | sonnet | C `TB/overview-lead.ts` + SCSS + spec, M `TB/overview.ts` + SCSS + spec, M `ST/analytics.store.ts` + spec (`overview` loads), M `LA` + test (fullscreen probe and fixture) | `sb-overview-lead`; `leadSentence(lead): string` |
| V283-43 | Overview panels: rankings, rolling average, columns, All figures | 9 | sonnet | M `TB/overview.ts` + SCSS + spec, M `TB/overview-label-basis.spec.ts`, M `UI/async-coverage.spec.ts`, M `UI/hit-area.spec.ts` | none |
| V283-44 | Remove what the old Overview read | 9 | sonnet | M `CA/page_bodies.py` (`rolling_wr`, `rolling_exp_r`; `calendar` if unread), M `ST/analytics.store.ts` + spec (`monthBars`), M `frontend/src/app/api/models.ts`, M goldens of `performance` | none |
| V283-45 | Release 3 check and docs | 9 | sonnet | as V283-23, M `docs/claude/ui-design.md` (Analytics entry) and `AGENTS.md` if it mirrors it; input for `/close-out` | release 3 verdict |

## Context refs

```text
V283-1 | part: 1 | code: scripts/dev/ui_screenshot_plan.json, tests/dev/test_ui_screenshot_diff.py, scripts/dev/ui_screenshot_diff.py | spec: Start gate; 1. Tabs, views and old links | needs: -
V283-2 | part: 1 | code: +swingbot/core/analytics/ranges.py, +tests/analytics/v283_book.py, +tests/analytics/test_ranges.py, swingbot/core/analytics/calibration.py::berlin_entry_date, swingbot/core/analytics/calibration.py::_canonical, swingbot/core/analytics/variance_band.py::_mean_of, swingbot/core/backtesting/instrument/stats.py::week_sums, swingbot/core/backtesting/instrument/stats.py::week_cluster_bootstrap_sums, swingbot/core/backtesting/registry.py::active_rows, tests/analytics/test_view_bodies_dimension.py::_trade | spec: 6. Statistics and wording | needs: V283-1
V283-3 | part: 1 | code: +swingbot/core/analytics/luck.py, +tests/analytics/test_luck.py | spec: 6. Statistics and wording; 3. Tickers | needs: V283-2
V283-4 | part: 1 | code: +swingbot/core/analytics/ticker_body.py, +tests/analytics/test_ticker_body.py, swingbot/core/analytics/view_bodies.py::_dimension_row, swingbot/core/analytics/view_bodies.py::scoped_closed, swingbot/core/analytics/scope.py::echo, swingbot/core/analytics/metrics.py::r_multiple, swingbot/core/analytics/metrics.py::win_rate | spec: 3. Tickers; 7. API and data | needs: V283-2, V283-3
V283-5 | part: 1 | code: swingbot/admin/api_v1/analytics.py::analytics_exit_quality, swingbot/admin/api_v1/prebuilt_read.py::_request_view, swingbot/core/analytics/prebuilt_views.py::_book_views, swingbot/core/analytics/admin_snapshots.py, swingbot/core/marketdata/shared/admin_refresh.py::view_key, docs/superpowers/results/2026-10-29-v204-measure-first.md, tests/admin/access_expectations.py, tests/admin/test_api_v1_analytics.py, tests/admin_perf/analytics_endpoints.py, tests/admin_perf/test_prebuilt_read.py, tests/admin_perf/test_conditional_routes.py, tests/admin_snapshots/test_build_analytics.py, tests/admin_snapshots/test_prebuilt_views.py, scripts/ops/admin_endpoint_timing.py::analytics_endpoints | spec: 7. API and data | needs: V283-4
V283-5b | part: 1 | code: swingbot/admin/api_v1/market_updates.py::_changed_snapshot_keys, tests/admin_snapshots/test_market_updates_snapshots.py | spec: 7. API and data | needs: -
V283-6 | part: 2 | code: +swingbot/core/analytics/edge_body.py, +tests/analytics/test_edge_grid.py, swingbot/core/analytics/view_bodies.py::_heat_cell, swingbot/core/analytics/view_bodies.py::heat_grid_body, swingbot/core/market/strategy_types.py::live_horizons, swingbot/core/tracking/performance.py::primary_strategy_label, tests/analytics/test_view_bodies_dimension.py::_trade | spec: 4. Edge; 6. Statistics and wording | needs: V283-2
V283-7 | part: 2 | code: swingbot/core/analytics/edge_body.py::edge_body, +tests/analytics/test_edge_groups.py, swingbot/core/analytics/calibration.py::_decile_label, swingbot/core/analytics/aggregate.py::_confluence_key, swingbot/core/analytics/aggregate.py::_dow_key, swingbot/admin/api_v1/analytics.py::analytics_exit_quality, tests/admin/access_expectations.py, tests/admin/test_api_v1_analytics.py | spec: 4. Edge; 6. Statistics and wording; 7. API and data | needs: V283-2, V283-6
V283-8 | part: 2 | code: +swingbot/core/analytics/trend_body.py, +tests/analytics/test_trend_body.py, swingbot/core/analytics/metrics.py::rolling_expectancy_r, swingbot/core/analytics/metrics.py::rolling_win_rate, swingbot/admin/api_v1/analytics.py::analytics_exit_quality, tests/admin/access_expectations.py, tests/admin/test_api_v1_analytics.py | spec: 4. Edge; 7. API and data | needs: V283-2
V283-9 | part: 2 | code: +swingbot/core/analytics/exit_views.py, +tests/analytics/test_exit_views.py, swingbot/core/analytics/view_bodies.py::exit_quality_body, swingbot/core/analytics/metrics.py::exit_reason_split, swingbot/core/analytics/metrics.py::exit_reason_bucket, swingbot/core/analytics/metrics.py::unmapped_exit_reasons, swingbot/core/analytics/metrics.py::close_reason_text, swingbot/core/analytics/metrics.py::_holding_days, tests/analytics/test_view_bodies_misc.py | spec: 5. Execution; Out of scope | needs: V283-2
V283-10 | part: 3 | code: swingbot/core/analytics/exit_views.py::move_kept, +tests/analytics/test_exit_views_journal.py, swingbot/core/analytics/view_bodies.py::exit_quality_body, swingbot/core/analytics/exit_quality.py::is_trusted, swingbot/core/analytics/exit_quality.py::_values, tests/analytics/test_exit_quality.py | spec: 5. Execution | needs: V283-9
V283-11 | part: 3 | code: +swingbot/core/analytics/runner_flow.py, +tests/analytics/test_runner_flow.py, swingbot/core/analytics/partials.py::PartialTrade, swingbot/core/analytics/partials.py::partial_trade, swingbot/core/analytics/partials.py::outcome_bucket, swingbot/core/analytics/partials.py::build_report, swingbot/core/analytics/runner_path.py::close_reason, tests/analytics/test_partials.py | spec: 5. Execution; 6. Statistics and wording | needs: V283-2
V283-12 | part: 3 | code: +swingbot/core/analytics/overview_body.py, +tests/analytics/test_overview_body.py, swingbot/core/analytics/page_bodies.py::equity_curve_body, swingbot/core/analytics/page_bodies.py::to_account_currency, swingbot/core/analytics/metrics.py::calendar_returns, swingbot/core/analytics/metrics.py::balance_at, swingbot/admin/api_v1/analytics.py::analytics_exit_quality, tests/admin/access_expectations.py, tests/admin/test_api_v1_analytics.py | spec: 2. Overview; 7. API and data | needs: V283-2, V283-4, V283-8
V283-13 | part: 3 | code: frontend/src/app/api/models.ts, frontend/src/app/api/api-client.ts, frontend/src/app/api/api-client.spec.ts | spec: 7. API and data | needs: V283-4, V283-7, V283-8, V283-9, V283-10, V283-11, V283-12
V283-14 | part: 4 | code: +frontend/src/app/stores/analytics-tabs.ts, +frontend/src/app/stores/analytics-tabs.spec.ts, frontend/src/app/workspaces/analytics/scope-url.ts, frontend/src/app/stores/analytics.store.ts | spec: 1. Tabs, views and old links | needs: V283-1
V283-15 | part: 4 | code: frontend/src/app/stores/analytics.store.ts, frontend/src/app/stores/analytics.store.spec.ts, frontend/src/app/stores/analytics.partials.spec.ts, frontend/src/app/workspaces/analytics/scope-url.ts, frontend/src/app/workspaces/analytics/scope-url.spec.ts, frontend/src/app/workspaces/analytics/analytics.routes.ts, frontend/src/app/workspaces/analytics/analytics.ts, frontend/src/app/workspaces/analytics/analytics.spec.ts, +frontend/src/app/workspaces/analytics/tabs/tickers.ts, +frontend/src/app/workspaces/analytics/tabs/tickers.spec.ts | spec: 1. Tabs, views and old links; 8. Look and behaviour | needs: V283-13, V283-14
V283-16 | part: 4 | code: frontend/src/app/workspaces/analytics/analytics.ts, frontend/src/app/workspaces/analytics/analytics.component.scss, frontend/src/app/workspaces/analytics/analytics.spec.ts, frontend/src/app/workspaces/analytics/scope-bar.ts, frontend/src/app/workspaces/analytics/scope-bar.spec.ts, frontend/src/app/ui/segmented.ts, frontend/src/app/ui/segmented.component.scss, frontend/src/app/ui/segmented.spec.ts | spec: 1. Tabs, views and old links; 8. Look and behaviour | needs: V283-15
V283-17 | part: 4 | code: frontend/src/app/app.routes.ts, frontend/src/app/app.routes.spec.ts, frontend/src/app/shell/palette/palette-items.ts, frontend/src/app/shell/palette/palette-items.spec.ts, frontend/scripts/layout-audit-lib.mjs, frontend/scripts/layout-audit-lib.test.mjs, scripts/dev/ui_screenshot_plan.json | spec: 1. Tabs, views and old links; 9. Testing and acceptance | needs: V283-14, V283-16
V283-18 | part: 5 | code: +frontend/src/app/ui/chart/marks.ts, +frontend/src/app/ui/chart/marks.spec.ts, +frontend/src/app/ui/caveat-line.ts, +frontend/src/app/ui/caveat-line.spec.ts, frontend/src/app/ui/stat-tile.ts, frontend/src/app/workspaces/gallery/gallery.ts | spec: 8. Look and behaviour; 6. Statistics and wording | needs: V283-1
V283-19 | part: 5 | code: +frontend/src/app/ui/skyline.ts, +frontend/src/app/ui/skyline.spec.ts, frontend/src/app/ui/chart/svg-axis.ts, frontend/src/app/ui/chart/chart-width.ts, frontend/src/app/ui/chart-tooltip.ts, frontend/src/app/ui/motion/draw-in.ts, frontend/src/app/ui/svg-colour.spec.ts, frontend/src/app/workspaces/gallery/gallery.ts | spec: 3. Tickers; 8. Look and behaviour | needs: V283-18
V283-20 | part: 5 | code: frontend/src/app/ui/scatter.ts, frontend/src/app/ui/scatter.component.scss, frontend/src/app/ui/scatter.spec.ts, frontend/src/app/workspaces/gallery/gallery.ts | spec: 3. Tickers; 8. Look and behaviour | needs: V283-18
V283-21 | part: 5 | code: frontend/src/app/workspaces/analytics/tabs/tickers.ts, +frontend/src/app/workspaces/analytics/tabs/ticker-board.ts, +frontend/src/app/workspaces/analytics/tabs/ticker-board.spec.ts, frontend/src/app/ui/sparkline.ts, frontend/src/app/ui/panel-header.ts | spec: 3. Tickers; 6. Statistics and wording | needs: V283-15, V283-18, V283-19
V283-22 | part: 5 | code: frontend/src/app/workspaces/analytics/tabs/tickers.ts, frontend/src/app/workspaces/analytics/analytics.columns.ts, frontend/src/app/workspaces/analytics/analytics.columns.spec.ts, frontend/src/app/ui/data-table/data-table.types.ts | spec: 3. Tickers; 6. Statistics and wording | needs: V283-20, V283-21
V283-23 | part: 5 | code: frontend/scripts/layout-audit.mjs, frontend/scripts/layout-audit.allow.json, scripts/dev/ui_screenshot_diff.py, scripts/dev/guide_sources.py | spec: 9. Testing and acceptance; 1. Tabs, views and old links; 3. Tickers | needs: V283-1, V283-5, V283-17, V283-22
V283-24 | part: 6 | code: swingbot/admin/api_v1/prebuilt_read.py::_request_view, swingbot/core/analytics/prebuilt_views.py::_book_views, swingbot/core/analytics/admin_snapshots.py, swingbot/core/marketdata/shared/admin_refresh.py::view_key, docs/superpowers/results/2026-10-29-v204-measure-first.md, tests/admin_perf/analytics_endpoints.py, tests/admin_perf/test_prebuilt_read.py, tests/admin_perf/test_conditional_routes.py, tests/admin_snapshots/test_build_analytics.py, tests/admin_snapshots/test_prebuilt_views.py, scripts/ops/admin_endpoint_timing.py::analytics_endpoints | spec: 7. API and data | needs: V283-5, V283-7, V283-8
V283-25 | part: 6 | code: +frontend/src/app/ui/result-grid.ts, +frontend/src/app/ui/result-grid.spec.ts, frontend/src/app/ui/heat-grid.ts, frontend/src/app/ui/chart-tooltip.ts, frontend/src/app/workspaces/gallery/gallery.ts | spec: 4. Edge; 8. Look and behaviour | needs: V283-18
V283-26 | part: 6 | code: +frontend/src/app/ui/range-plot.ts, +frontend/src/app/ui/range-plot.spec.ts, frontend/src/app/ui/chart/svg-axis.ts, frontend/src/app/ui/svg-colour.spec.ts, frontend/src/app/workspaces/gallery/gallery.ts | spec: 4. Edge; 6. Statistics and wording; 8. Look and behaviour | needs: V283-18
V283-27 | part: 6 | code: +frontend/src/app/workspaces/analytics/tabs/full-breakdown.ts, +frontend/src/app/workspaces/analytics/tabs/full-breakdown.spec.ts, frontend/src/app/workspaces/analytics/tabs/attribution.ts, frontend/src/app/workspaces/analytics/tabs/attribution.spec.ts, frontend/src/app/workspaces/analytics/analytics.ts, frontend/src/app/stores/analytics.store.ts | spec: 4. Edge | needs: V283-15, V283-24
V283-28 | part: 6 | code: +frontend/src/app/workspaces/analytics/tabs/edge-pays.ts, +frontend/src/app/workspaces/analytics/tabs/edge-pays.spec.ts, frontend/src/app/workspaces/analytics/tabs/attribution.ts, frontend/src/app/workspaces/analytics/analytics.ts, frontend/src/app/stores/analytics.store.ts, frontend/src/app/stores/analytics-breakdowns.ts | spec: 4. Edge; 6. Statistics and wording; 8. Look and behaviour | needs: V283-25, V283-26, V283-27
V283-29 | part: 6 | code: +frontend/src/app/workspaces/analytics/tabs/edge-still.ts, +frontend/src/app/workspaces/analytics/tabs/edge-still.spec.ts, +frontend/src/app/workspaces/analytics/tabs/rolling-text.ts, +frontend/src/app/workspaces/analytics/tabs/rolling-text.spec.ts, frontend/src/app/workspaces/analytics/tabs/edge.ts, frontend/src/app/workspaces/analytics/tabs/edge.spec.ts, frontend/src/app/ui/small-multiples.ts, frontend/src/app/ui/chart/time-series.ts, frontend/src/app/stores/analytics.store.ts | spec: 4. Edge; 2. Overview | needs: V283-18, V283-24, V283-28
V283-30 | part: 7 | code: frontend/src/app/ui/histogram.ts, frontend/src/app/ui/histogram.component.scss, frontend/src/app/ui/histogram.spec.ts, frontend/src/app/ui/hit-area.spec.ts, frontend/src/app/workspaces/gallery/gallery.ts | spec: 5. Execution; 2. Overview; 8. Look and behaviour | needs: V283-18
V283-31 | part: 7 | code: frontend/src/app/ui/waterfall.ts, frontend/src/app/ui/waterfall.component.scss, frontend/src/app/ui/waterfall.spec.ts, frontend/src/app/ui/hit-area.spec.ts, frontend/src/app/workspaces/gallery/gallery.ts | spec: 5. Execution; 8. Look and behaviour | needs: V283-18
V283-32 | part: 7 | code: +frontend/src/app/ui/mirrored-histogram.ts, +frontend/src/app/ui/mirrored-histogram.spec.ts, frontend/src/app/ui/chart/svg-axis.ts, frontend/src/app/ui/svg-colour.spec.ts, frontend/src/app/workspaces/gallery/gallery.ts | spec: 5. Execution; 8. Look and behaviour | needs: V283-18
V283-33 | part: 7 | code: +frontend/src/app/ui/flow.ts, +frontend/src/app/ui/flow.spec.ts, frontend/src/app/ui/chart/chart-width.ts, frontend/src/app/ui/svg-colour.spec.ts, frontend/src/app/workspaces/gallery/gallery.ts | spec: 5. Execution; 8. Look and behaviour | needs: V283-18
V283-34 | part: 7 | code: frontend/src/app/workspaces/analytics/tabs/execution.ts, frontend/src/app/workspaces/analytics/tabs/execution.component.scss, frontend/src/app/workspaces/analytics/tabs/execution.spec.ts, frontend/src/app/ui/async-coverage.spec.ts | spec: 5. Execution; 6. Statistics and wording; 8. Look and behaviour | needs: V283-9, V283-10, V283-30, V283-31, V283-32
V283-34b | part: 7 | code: frontend/src/app/workspaces/analytics/tabs/execution.ts, frontend/src/app/workspaces/analytics/tabs/execution.component.scss, frontend/src/app/workspaces/analytics/tabs/execution.spec.ts, frontend/src/app/ui/async-coverage.spec.ts | spec: 5. Execution; 6. Statistics and wording; 8. Look and behaviour | needs: V283-34
V283-35 | part: 7 | code: frontend/src/app/workspaces/analytics/tabs/partials.ts, frontend/src/app/workspaces/analytics/tabs/partials.spec.ts, frontend/src/app/workspaces/analytics/tabs/partials.fixture.ts, frontend/src/app/workspaces/analytics/tabs/runner-endings.ts | spec: 5. Execution; 6. Statistics and wording | needs: V283-11, V283-33
V283-36 | part: 8 | code: frontend/src/app/stores/analytics.store.ts, frontend/src/app/stores/analytics.store.spec.ts, frontend/src/app/api/models.ts, frontend/src/app/api/api-client.ts, frontend/src/app/api/api-client.spec.ts, frontend/src/app/ui/heat-grid.ts, frontend/src/app/ui/dot-plot.ts, frontend/src/app/ui/hit-area.spec.ts, frontend/src/app/ui/svg-colour.spec.ts, frontend/src/app/workspaces/gallery/gallery.ts | spec: 7. API and data; 9. Testing and acceptance | needs: V283-28, V283-29, V283-34b, V283-35
V283-37 | part: 8 | code: swingbot/core/analytics/view_bodies.py::heat_grid_body, swingbot/core/analytics/view_bodies.py::exit_quality_body, swingbot/core/analytics/exit_quality.py::efficiency_histogram, swingbot/admin/api_v1/analytics.py::analytics_heat_grid, swingbot/admin/api_v1/analytics.py::analytics_strategies, swingbot/core/analytics/prebuilt_views.py::_book_views, swingbot/core/analytics/admin_snapshots.py, tests/admin_perf/test_prebuilt_read.py, tests/admin_perf/test_prebuilt_etag.py, tests/admin_perf/test_single_flight.py, tests/admin_snapshots/test_prebuilt_views.py, tests/admin_snapshots/test_shared_trades.py, scripts/dev/admin_data_layer_timing.py | spec: 7. API and data; 9. Testing and acceptance | needs: V283-24, V283-36
V283-38 | part: 8 | code: frontend/scripts/layout-audit.mjs, frontend/scripts/layout-audit.allow.json, scripts/dev/ui_screenshot_diff.py, scripts/dev/guide_sources.py | spec: 9. Testing and acceptance; 4. Edge; 5. Execution | needs: V283-36, V283-37
V283-39 | part: 9 | code: swingbot/core/analytics/prebuilt_views.py::_book_views, swingbot/core/analytics/admin_snapshots.py, swingbot/core/marketdata/shared/admin_refresh.py::view_key, docs/superpowers/results/2026-10-29-v204-measure-first.md, tests/admin_perf/analytics_endpoints.py, tests/admin_perf/test_prebuilt_read.py, tests/admin_perf/test_conditional_routes.py, tests/admin_snapshots/test_build_analytics.py, tests/admin_snapshots/test_prebuilt_views.py, tests/admin_snapshots/test_fingerprint_coverage.py | spec: 7. API and data | needs: V283-5, V283-12
V283-40 | part: 9 | code: +frontend/src/app/ui/back-to-back.ts, +frontend/src/app/ui/back-to-back.spec.ts, frontend/src/app/ui/bar-list.ts, frontend/src/app/workspaces/gallery/gallery.ts | spec: 2. Overview; 8. Look and behaviour | needs: V283-18
V283-41 | part: 9 | code: +frontend/src/app/ui/result-timeline.ts, +frontend/src/app/ui/result-timeline.spec.ts, frontend/src/app/ui/chart/svg-axis.ts, frontend/src/app/ui/chart/chart-width.ts, frontend/src/app/ui/svg-colour.spec.ts, frontend/src/app/workspaces/gallery/gallery.ts | spec: 2. Overview; 8. Look and behaviour | needs: V283-18
V283-42 | part: 9 | code: +frontend/src/app/workspaces/analytics/tabs/overview-lead.ts, +frontend/src/app/workspaces/analytics/tabs/overview-lead.spec.ts, frontend/src/app/workspaces/analytics/tabs/overview.ts, frontend/src/app/workspaces/analytics/tabs/overview.spec.ts, frontend/src/app/workspaces/analytics/tabs/equity-header.ts, frontend/src/app/stores/analytics.store.ts, frontend/scripts/layout-audit-lib.mjs | spec: 2. Overview; 6. Statistics and wording; 8. Look and behaviour | needs: V283-12, V283-16, V283-18, V283-41
V283-43 | part: 9 | code: frontend/src/app/workspaces/analytics/tabs/overview.ts, frontend/src/app/workspaces/analytics/tabs/overview.component.scss, frontend/src/app/workspaces/analytics/tabs/overview.spec.ts, frontend/src/app/workspaces/analytics/tabs/r-distribution.ts, frontend/src/app/ui/async-coverage.spec.ts, frontend/src/app/ui/hit-area.spec.ts | spec: 2. Overview; 6. Statistics and wording; 8. Look and behaviour | needs: V283-29, V283-30, V283-40, V283-42
V283-44 | part: 9 | code: swingbot/core/analytics/page_bodies.py::performance_body, frontend/src/app/stores/analytics.store.ts, frontend/src/app/api/models.ts, tests/admin_perf/test_analytics_goldens.py | spec: 7. API and data; 9. Testing and acceptance | needs: V283-43
V283-45 | part: 9 | code: frontend/scripts/layout-audit.mjs, frontend/scripts/layout-audit.allow.json, scripts/dev/ui_screenshot_diff.py, scripts/dev/guide_sources.py, docs/claude/ui-design.md | spec: 9. Testing and acceptance; 2. Overview | needs: V283-39, V283-43, V283-44
```

## Release checks

V283-23, V283-38 and V283-45 share this list. Each writes its result to the task report and `.superpowers/sdd/progress.md`; none schedules a full suite.

1. Layout audit, every Analytics route, `--widths 390,640,768,1023,1024,1440`, themes `desk` and `navy`, `--open detail,dialog,fullscreen --measure primary-top`; exit 0. A finding goes back to the task that owns the page, never to the allow-list, except a browser-native part.
2. Viewer session: no Tuning, no dead More entry; every old link of spec §1 opened in the browser.
3. Screenshots after, compared with `v283-before`; the page is looked at in both themes, and the rows of **Where each old panel goes** due in this release are ticked one by one.
4. The narrow specs and tests of the release's tasks, run once more by file.
5. `python scripts/dev/guide_sources.py <base>..HEAD`; expected no chapter, else the chapter is updated.
6. After the deploy, read-only on production: refresher and admin memory (`docker stats --no-stream` through `scripts/ops/ssh-hetzner.sh`) against their compose limits, and the new views' rows present and fresh. Compared with the same look taken just before the deploy.
