# v283 — Analytics consolidation — part 8: dead code out, release 2 check

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2027-01-01-v283-analytics-consolidation-design.md](../specs/2027-01-01-v283-analytics-consolidation-design.md) (§ 4, § 5, § 7, § 9)

Global constraints, shared contracts (S6, S9, S10, S12), the **v278 assumptions** table, **Where each old panel
goes**, parallelisation and the task ledger live in the index:
[2027-01-01-v283-analytics-consolidation_0-index.md](2027-01-01-v283-analytics-consolidation_0-index.md).
Order: V283-36, V283-37, V283-38, after V283-35. The client stops reading before the server stops sending; all three
ship in release 2, in one image.

Commands used below, from the repository root (never `cd frontend`):

- Angular spec: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include src/app/<path>.spec.ts`
- Spec type check: `frontend/node_modules/.bin/tsc -p frontend/tsconfig.spec.json --noEmit`

**What stays, although it looks unused.** None of these is removed in this part:

| Piece | Why |
|---|---|
| `strategies().contribution` and `strategies().strategies` | Tuning reads the first, the filter bar and Tuning the second |
| `exitQuality()` and its `min_cell_n` | `store.minCellN` reads it |
| `calibration` with `deciles` in `GET /analytics/calibration` | the block comes from the stored snapshot that Discord shares; only the client stops reading `deciles` |
| `?dims=` on `GET /analytics/by-dimension` | a tab still open on the release 1 client asks for it, and its bodies may not change |
| `mae` and `scatter` in exit-quality | not named by the spec; the controller decides |

# Phase 8 — Clean-up and release 2

### Task V283-36: Remove client code nothing reads after release 2

**Model:** sonnet — deletion across many pinned files; each removal is proved by a search first.

**Files** (`UI/` = `frontend/src/app/ui/`):
- Modify: `frontend/src/app/stores/analytics.store.ts`, `analytics.store.spec.ts`
- Modify: `frontend/src/app/api/models.ts`, `frontend/src/app/api/api-client.ts`, `api-client.spec.ts`
- Modify: `frontend/src/app/workspaces/analytics/analytics.columns.ts`, `tabs/tuning.ts`, `tabs/tuning.spec.ts` (the `GridRow` rename only), `analytics.loading.spec.ts`
- Delete: `UI/heat-grid.ts`, `heat-grid.component.scss`, `heat-grid.spec.ts`, `UI/dot-plot.ts`, `dot-plot.component.scss`, `dot-plot.spec.ts`
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts`, `UI/hit-area.spec.ts`, `UI/svg-colour.spec.ts`, `UI/motion/draw-in.spec.ts`, `UI/motion/draw-in.ts` and `UI/scroll-rail.ts` (one comment each), `frontend/eslint-suppressions.json`, `docs/claude/ui-design.md` (one word)

**Interfaces:**
- Consumes: V283-28 (no `attribution.ts`, no `analytics-breakdowns.ts`, `heatGrid` unread and never loaded), V283-29 (no reader of `cumulative` or the deciles), V283-34 (Exits reads the S6 blocks), V283-35.
- Produces: no client code reads `hold_points`, `efficiency.bins`, `cumulative`, `/analytics/heat-grid` or `?dims=`. V283-37 repeats the search before it touches the server. `AnalyticsExitQuality.efficiency` is `{ n: number; median: number | null }`. The Tuning row type of the store is `TuningGridRow`, so `GridRow` means only the S10 type; existing `GridRow as ResultRow` imports stay valid.

- [ ] **Step 1: Prove that nothing reads it**

```bash
git grep -nE "heatGrid|heatCell|HeatCell|HeatGrid|heat-grid" -- frontend/src ':!*.spec.ts'
git grep -nE "hold_points|efficiency\??\.bins|\.cumulative\b|\.deciles\b|deciles\(\)|decileHistogram" -- frontend/src ':!*.spec.ts'
git grep -nE "analyticsByDimensions|AnalyticsByDimensions|AnalyticsDimensionError|isDimensionError" -- frontend/src ':!*.spec.ts'
git grep -nE "sb-dot-plot|DotPlot\b|DotPoint|ui/dot-plot|\./dot-plot" -- frontend/src ':!*.spec.ts'
```

Expected, and nothing else:

| Search | Files named |
|---|---|
| 1 | `analytics.store.ts` (state, setter, `PanelKey`, `reload`), `models.ts`, `api-client.ts`, `UI/heat-grid.ts`, `UI/scroll-rail.ts` (comment), `gallery.ts` |
| 2 | `analytics.store.ts` (`deciles`, `decileHistogram`), `models.ts` (`hold_points`) |
| 3 | `models.ts`, `api-client.ts` |
| 4 | `UI/dot-plot.ts`, `gallery.ts` |

A reader under `workspaces/` other than the gallery stops the task: `BLOCKED:` with the line. V283-28 owns the grid and
the dot plot, V283-29 the deciles and running totals, V283-34 the exit blocks. If v278 or another plan gave
`sb-heat-grid` or `sb-dot-plot` a new caller, keep that component and its pins, remove the rest, and say so in the report.

- [ ] **Step 2: Write the failing tests**

`analytics.store.spec.ts`, inside 'tabs, views and screens (v283)':

```ts
it('holds nothing of the heat grid, the deciles or the heat measure any more (v283)', () => {
  const gone = ['heatGrid', 'heatGridError', 'heatCell', 'setHeatCell', 'deciles', 'decileHistogram'];
  expect(gone.filter((name) => name in store)).toEqual([]);
});

it('reads an exit-quality body without the removed keys, and keeps its sample floor (v283)', () => {
  store.setTab('execution', 'exits');
  backend.expectOne((r) => r.url === '/api/v1/analytics/exit-quality').flush(EXIT_QUALITY);
  backend.match(() => true);
  expect(Object.keys(EXIT_QUALITY)).not.toContain('hold_points');
  expect(store.exitQuality()?.efficiency).toEqual({ n: 0, median: null });
  expect(store.minCellN()).toBe(20);
  expect(store.exitQualityError()).toBeNull();
});
```

`api-client.spec.ts`: rename 'by-dimension and heat-grid carry the same scope' to 'by-dimension carries the scope' and drop
its heat-grid half; delete 'asks for several dimensions in one by-dimension request (v249)'; add:

```ts
it('has no call for the heat grid or for several dimensions at once (v283)', () => {
  expect(['analyticsHeatGrid', 'analyticsByDimensions'].filter((name) => name in api)).toEqual([]);
});
```

- [ ] **Step 3: Run both specs to see them fail**

Run the Angular spec command for `stores/analytics.store` and `api/api-client`.
Expected: FAIL. The first new test lists all six names, the client test both; the exit-quality test fails on `hold_points`.

- [ ] **Step 4: Take the client code out**

- **`analytics.store.ts`:** state and initial values `heatGrid`, `heatGridError`, `heatCell`; `'heatGrid'` in `PanelKey` and its `reload` entry; `setHeatCell`; the computeds `deciles` and `decileHistogram` (its `withComputed` block goes if it holds nothing else); `DecileRow`; imports left unused. Rename the exported `GridRow` to `TuningGridRow` here, in `analytics.columns.ts`, `tuning.ts` and `tuning.spec.ts`, with no other change in those three. `tiers`, `drift`, `liveLossWatch` and `minCellN` stay.
- **`models.ts`:** `AnalyticsHeatGrid`, `AnalyticsByDimensions`, `AnalyticsDimensionError`, `isDimensionError`, `AnalyticsStrategies.cumulative`, `AnalyticsCalibration.deciles`, `AnalyticsExitQuality.hold_points`, and `bins` in its `efficiency`. `mae.bins` stays.
- **`api-client.ts`:** `analyticsHeatGrid`, `analyticsByDimensions` and their imports.
- **`analytics.store.spec.ts`:** `HEAT_GRID`, and `BLOCKS` and `breakdownsRequest` if still there; `hold_points` and `efficiency.bins` in `EXIT_QUALITY`; `deciles` in `CALIBRATION`; `cumulative` in the strategies fixture; the two decile histogram tests. 'folds calibration into Edge …' keeps its `tiers` assertion and loses the decile one.
- **`analytics.loading.spec.ts`:** `heatGridError` out of `ERRORS`. Every other fixture the type check names (`analytics.swap.spec.ts`, `analytics.snapshot.spec.ts`, `tuning.spec.ts`, `execution.spec.ts`) loses the removed key and nothing else.

- [ ] **Step 5: Take the two components out**

Delete the six files. Then:

| File | Change |
|---|---|
| `gallery.ts` | both imports, both `imports:` entries, the panels "Dot plot -- …" and "Heat grid -- …", `dotPlotPoints`, `heatGridRows`, `heatGridCols`, `heatGridCells` |
| `hit-area.spec.ts` | the two `PADDED` rows; "and the dot plot's r=22 circle" in the comment above the waterfall row |
| `svg-colour.spec.ts` | `'heat-grid'` and `'dot-plot'` in `SVG_PRIMITIVES` |
| `motion/draw-in.spec.ts` | the import and the test 'sb-dot-plot reveals its svg left to right' (the sparkline test pins the same reveal) |
| `motion/draw-in.ts`, `scroll-rail.ts` | the name in the doc comment: `` `dot-plot:<yLabel>` `` goes; "`sb-heat-grid`'s scroll box uses the first." goes |
| `eslint-suppressions.json` | the `src/app/ui/heat-grid.ts` entry; eslint fails on a suppression without a file |
| `docs/claude/ui-design.md` | in "Not paged: fixed layouts (calendar grid, matrix, heat-grid)", `heat-grid` becomes `result grid` |

`frontend/scripts/layout-audit-lib.test.mjs` uses `sb-heat-grid` only as a made-up selector and a made-up endpoint name; leave it.

- [ ] **Step 6: Run the touched specs, the type check and the lint**

Run the Angular spec command for `stores/analytics.store`, `stores/analytics.snapshot`, `stores/analytics.page-memory`,
`api/api-client`, `workspaces/analytics/analytics`, `workspaces/analytics/analytics.loading`,
`workspaces/analytics/analytics.swap`, `workspaces/analytics/tabs/tuning`, `workspaces/analytics/tabs/execution`,
`workspaces/gallery/gallery`, `ui/hit-area`, `ui/svg-colour` and `ui/motion/draw-in`, then:

```bash
frontend/node_modules/.bin/tsc -p frontend/tsconfig.spec.json --noEmit
npm --prefix frontend run lint
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
git grep -nE "heatGrid|HeatGrid|sb-heat-grid|ui/heat-grid|hold_points|efficiency\??\.bins|\.cumulative\b|\.deciles\b|decileHistogram|analyticsByDimensions|DotPlot\b|sb-dot-plot" -- frontend/src ':!*.spec.ts'
```

Expected: every spec passes, no type error, no lint error, the mirror test passes, and the last command prints nothing.
The type check is the standing guard: reading a removed key no longer compiles.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/stores frontend/src/app/api frontend/src/app/workspaces/analytics
git commit -m "refactor(analytics): client stops carrying the heat grid, deciles and old exit blocks (v283)"
git add -A frontend/src/app/ui frontend/src/app/workspaces/gallery/gallery.ts frontend/eslint-suppressions.json docs/claude/ui-design.md
git commit -m "refactor(ui): heat grid and dot plot removed, no screen uses them (v283)"
```

### Task V283-37: Remove server blocks and the heat-grid view nothing reads

**Model:** sonnet — the recipe of V283-24 run backwards over many pins, plus one guard for rows left in the database.

**Files:**
- Modify: `swingbot/core/analytics/view_bodies.py` (`exit_quality_body`; `heat_grid_body` and its helpers go), `swingbot/core/analytics/exit_quality.py`
- Modify: `swingbot/admin/api_v1/analytics.py` (`analytics_heat_grid` goes; `analytics_strategies`)
- Modify, S9: `swingbot/core/analytics/prebuilt_views.py`, `swingbot/core/analytics/admin_snapshots.py`, `swingbot/core/marketdata/shared/admin_refresh.py`, `swingbot/admin/api_v1/prebuilt_read.py`, `docs/superpowers/results/2026-10-29-v204-measure-first.md`, `scripts/ops/admin_endpoint_timing.py`
- Delete: `tests/admin_perf/golden/analytics_heat_grid.json`; re-recorded: `analytics_exit_quality.json` and `analytics_strategies.json` in the same folder
- Modify, tests: the files of Step 2 and Step 6

**Interfaces:**
- Consumes: V283-36 (the client reads none of it), V283-24 (`analytics.edge` is prebuilt: same inputs `{"trades"}`, same default scope, one trades load, so it takes the heat grid's place as the example view).
- Produces: `exit_quality.efficiency_summary(entries: list[dict]) -> dict` (`{"n": int, "median": float | None}`) instead of `efficiency_histogram`; `GET /analytics/strategies` without `cumulative`; no `/analytics/heat-grid`, no key `analytics.heat_grid`. `/analytics/by-dimension` is untouched.

**What happens to a browser tab still open on the release 1 client.** It does not crash. Its Execution tab reads
`hold_points ?? []` and `efficiency.bins ?? []`, its Edge tab `cumulative ?? {}`: three charts show their empty state. Its
heat grid request gets the API's JSON 404, which that panel shows as its own error while the filter bar falls back to its
fixed horizon list. `PwaUpdateService` looks for a new version every five minutes and whenever the tab becomes visible,
then reloads. That short state is accepted. Step 6 pins the 404 body.

**What happens to the row already stored.** `admin_snapshots` keeps one row `analytics.heat_grid` and no one writes it
again. The worker builds only keys of `builders()`, a queued unknown key is dropped by `due_keys`, and the admin reads a
row only through a registered view. It is a few KB and stays: deleting it would be a new write path for nothing. One reader
is not safe today: `/market/updates` lists every row changed since the client's cursor and calls
`admin_refresh.snapshot_mark_key`, which **raises** for a key it does not know. A tab that slept through the deploy still
has a cursor older than the row's last write, so each of its polls would answer 500 and its cursor would never move.
Step 7 makes that list skip unknown keys.

These tests reach Postgres: run `/replicate-prod-db` first unless a sibling task already did in this session.

- [ ] **Step 1: Prove that nothing reads it**

```bash
git grep -nE "heatGrid|HeatGrid|analytics/heat-grid|hold_points|efficiency\??\.bins|\.cumulative\b" -- frontend/src ':!*.spec.ts'
git grep -nE "heat_grid|heat-grid|hold_points|efficiency_histogram|\"cumulative\"" -- swingbot scripts bot.py admin_ui.py
git grep -nE "_heat_cell|_by_strategy|_in_column|_folded" -- 'swingbot/core/analytics/*.py'
```

Expected: the first prints nothing. The second names only the files of this task (`view_bodies.py`, `exit_quality.py`,
`api_v1/analytics.py`, `prebuilt_read.py`, `admin_snapshots.py`, `prebuilt_views.py`, `admin_refresh.py`,
`admin_endpoint_timing.py`), no Discord command and no report. The third names the four helpers in `view_bodies.py` alone
(a same-named helper of `edge_body.py` is that module's own). Anything else: `BLOCKED:` with the line.

- [ ] **Step 2: Move the tests of the exit-quality and strategies blocks**

| File | Change |
|---|---|
| `tests/analytics/test_exit_quality.py` | both `efficiency_histogram` tests call `efficiency_summary` without `bins`; the first also asserts `result == {"n": 1, "median": 0.5}`; new: `efficiency_summary([]) == {"n": 0, "median": None}` |
| `tests/analytics/test_exit_views.py` | `eq.efficiency_histogram(entries)["median"]` becomes `eq.efficiency_summary(entries)["median"]`; `and body["hold_points"]` goes; `"hold_points"` leaves the key set |
| `tests/analytics/test_view_bodies_misc.py` | the `hold_points` length assertion goes, `"hold_points"` leaves the key set; add `assert "hold_points" not in body and set(body["efficiency"]) == {"n", "median"}` |
| `tests/admin/test_api_v1_analytics.py` | `test_exit_quality_is_scoped_and_echoes`: `assert "hold_points" not in body`; the empty book's efficiency is `{"n": 0, "median": None}`; `"cumulative": dict` leaves the shape; `test_strategies_carries_scoped_contribution_and_cumulative_and_no_heatmap` becomes `test_strategies_carries_scoped_contribution_and_no_running_totals` with the line below |

```python
    assert set(body) == {"strategies", "registry_scope", "contribution", "scope", "n"}
```

- [ ] **Step 3: Run them to see them fail**

Run `python scripts/dev/testrun.py file <path>` for `tests/analytics/test_exit_quality.py` and
`tests/admin/test_api_v1_analytics.py`.
Expected: FAIL. No attribute `efficiency_summary`; `hold_points` and `cumulative` are still sent.

- [ ] **Step 4: Remove the two blocks and re-record their goldens**

- `exit_quality.py`: `efficiency_summary` replaces `efficiency_histogram`: the same winners and the same `_values` filter on `exit_efficiency`, without the bins. `_distribution` stays for `mae_histogram`.
- `view_bodies.exit_quality_body`: the `hold_points` list, its comment and its key go; `"efficiency": eq.efficiency_summary(trusted)`.
- `analytics_strategies`: `cumulative`, `running` and `series` go, with the `sorted(...)` that only the running total needed; the docstring's second paragraph reads "Contribution and sparklines do obey BookScope (v94 D5/D9)." `contribution` keeps its values and order: Tuning reads it.

```bash
rm tests/admin_perf/golden/analytics_exit_quality.json tests/admin_perf/golden/analytics_strategies.json
ADMIN_PERF_RECORD=1 python -m pytest "tests/admin_perf/test_analytics_goldens.py::test_route_matches_its_characterization_golden[analytics_exit_quality]" "tests/admin_perf/test_analytics_goldens.py::test_route_matches_its_characterization_golden[analytics_strategies]" -q -n 0
git diff --numstat -- tests/admin_perf/golden
```

Expected: 2 passed; exactly those two files, each with **0** added lines. An added line means that a remaining value moved
(a different last digit in `contribution` is such a move: then keep the `sorted`): fix the code, delete the recording, record again.

- [ ] **Step 5: Commit the first half**

Run `python scripts/dev/testrun.py file <path>` for the four files of Step 2 and `tests/admin_perf/test_analytics_goldens.py`.
Expected: `0 failed` in all five.

```bash
git add swingbot/core/analytics/exit_quality.py swingbot/core/analytics/view_bodies.py swingbot/admin/api_v1/analytics.py tests/analytics tests/admin/test_api_v1_analytics.py tests/admin_perf/golden
git commit -m "refactor(v283): exit-quality and strategies stop sending blocks no screen reads"
```

- [ ] **Step 6: Move every test that uses the heat grid as its example view**

None is skipped or dropped unless the table says so; each keeps its assertions and changes only the view.

| File | Change |
|---|---|
| `tests/admin_perf/test_prebuilt_etag.py` | `HEAT` becomes `EDGE = "/api/v1/analytics/edge"` everywhere, `heat` names follow; the heat-grid URL leaves `URLS`; `"analytics.heat_grid"` becomes `"analytics.edge"`; `monkeypatch.setattr(view_bodies, "heat_grid_body", boom)` becomes `monkeypatch.setattr(edge_body, "edge_body", boom)`; the flight key starts with `api_v1.analytics_edge?#` |
| `tests/admin_perf/test_prebuilt_read.py` | the heat-grid row leaves `CASES` (edge has its own since V283-24); every other URL and key becomes edge, `heat` becomes `edge` |
| `tests/admin_perf/test_single_flight.py` | the URL in `test_a_forced_fresh_request_never_joins_a_normal_flight` |
| `tests/admin_perf/test_analytics_goldens.py` | `ae.masked("analytics_edge", payload) == payload` |
| `tests/admin_perf/analytics_endpoints.py` | `analytics_heat_grid` leaves `ANALYTICS_ENDPOINTS`; delete `golden/analytics_heat_grid.json` |
| `tests/admin_perf/test_read_scope_routes.py`, `test_conditional_routes.py`, `tests/admin/access_expectations.py` | the route leaves `ANALYTICS_GETS`, `PREBUILT_ROUTE_KEYS`, `_VIEWER_GET` |
| `tests/admin_snapshots/test_build_analytics.py` | `"analytics.heat_grid"` leaves `ROUTES` |
| `tests/admin_snapshots/test_prebuilt_views.py` | leaves `_expected_keys`; the made-up `ViewSpec`s and their assertions use `analytics.edge` |
| `tests/admin_snapshots/test_shared_trades.py`, `tests/db/test_v204_admin_snapshots.py` | the key becomes `analytics.edge` |
| `tests/admin_snapshots/test_snapshot_contract.py` | `"analytics.edge"` joins the accepted keys, `"analytics.heat_grid"` the rejected ones |
| `tests/analytics/test_view_bodies_dimension.py` | `test_heat_grid_folds_thin_strategies_and_reads_only_what_it_is_given` is deleted (`tests/analytics/test_edge_grid.py` pins the new grid); `live_horizons` and "and heat-grid" in the docstring go |
| `tests/scripts/test_admin_endpoint_timing.py` | the endpoint count falls by one (26 becomes 25) |

In `tests/admin/test_api_v1_analytics.py`, `"/api/v1/analytics/heat-grid"` leaves `_PATHS`, `"heat-grid"` leaves the tuple of
`test_one_query_string_one_population` (V283-7 put `edge` in both), `test_heat_grid_folds_thin_strategies_and_nulls_thin_cells`
is deleted (`test_edge_serves_the_grid_and_the_groups` covers its replacement), and:

```python
def test_the_retired_heat_grid_answers_a_json_404(logged_in):
    """v283: a tab still open on the release 1 client asks for it; its panel shows this error."""
    assert_error(logged_in.get("/api/v1/analytics/heat-grid"), "not_found", 404)
```

In `tests/admin_snapshots/test_market_updates_snapshots.py` add `{"snapshots": ["analytics.heat_grid"]}` to the bodies of
`test_refresh_rejects_bad_snapshot_bodies`, and:

```python
def test_a_row_left_by_a_retired_view_never_breaks_the_updates_poll(on_client, market, snapshot_store, changes):
    """v283: the heat grid's stored row outlives its view; a tab that slept through the deploy
    still asks from before that row's last write."""
    for key in ("analytics.heat_grid", "risk"):
        row = snapshot_row(key, {}, age_s=30)
        snapshot_store.rows[key] = row
        snapshot_store.changed.append({k: row[k] for k in ("key", "computed_at", "stale_inputs", "updated_at")})
    response = on_client.get("/api/v1/market/updates", query_string=SINCE)
    assert response.status_code == 200
    assert [item["key"] for item in response.get_json()["snapshots"]] == ["risk"]
```

Run `python scripts/dev/testrun.py file <path>` for `tests/admin_snapshots/test_market_updates_snapshots.py` and
`tests/admin/test_api_v1_analytics.py`.
Expected: FAIL. The refresh body gets 202, not 400; the poll lists both keys (still registered, so nothing raises yet);
the retired route answers 200.

- [ ] **Step 7: Remove the view and the route**

1. `api_v1/analytics.py`: `analytics_heat_grid` with its decorators.
2. `view_bodies.py`: `heat_grid_body`, `_heat_cell`, `_by_strategy`, `_in_column`, `_folded`.
3. `prebuilt_views._book_views`: the `analytics.heat_grid` entry, and "the heat grid over the whole main book" in the module docstring.
4. `admin_snapshots.SNAPSHOT_ROUTES`, `prebuilt_read._SCOPED_ROUTES`, and `heat_grid|` in `admin_refresh._SNAPSHOT_KEY`.
5. `scripts/ops/admin_endpoint_timing.py`: the `analytics_heat_grid` row.
6. `2026-10-29-v204-measure-first.md`: the line becomes `` - `analytics.heat_grid`: **snapshot** until v283, which removed the route (V283-37) ``.

The guard that lets the poll skip the heat grid's leftover row is already live since release 1 (V283-5b). Check it first:
`git grep -n "is_snapshot_key" swingbot/admin/api_v1/market_updates.py` names `_changed_snapshot_keys`; otherwise stop `BLOCKED:`.

- [ ] **Step 8: Run every touched file and the searches**

```bash
for f in tests/admin/test_api_v1_analytics.py tests/admin/test_access_contract.py tests/admin/test_viewer_route_matrix.py \
         tests/admin_market/test_market_updates.py \
         tests/admin_perf/test_analytics_goldens.py tests/admin_perf/test_analytics_loads.py tests/admin_perf/test_prebuilt_read.py \
         tests/admin_perf/test_prebuilt_etag.py tests/admin_perf/test_single_flight.py tests/admin_perf/test_read_scope_routes.py \
         tests/admin_perf/test_conditional_routes.py tests/admin_snapshots/test_build_analytics.py \
         tests/admin_snapshots/test_prebuilt_views.py tests/admin_snapshots/test_shared_trades.py \
         tests/admin_snapshots/test_snapshot_contract.py tests/admin_snapshots/test_market_updates_snapshots.py \
         tests/admin_snapshots/test_fingerprint_coverage.py tests/analytics/test_view_bodies_dimension.py \
         tests/db/test_v204_admin_snapshots.py tests/scripts/test_admin_endpoint_timing.py; do
  python scripts/dev/testrun.py file "$f" || break
done
python scripts/dev/complexity_gate.py
git grep -nE "heat_grid|heat-grid" -- swingbot scripts tests
git status --short tests/admin_perf/golden
git diff --stat HEAD~1 -- 'tests/admin_perf/golden/analytics_by_dimension_*.json'
```

Expected: every file passes, none skipped; the gate reports no new function at 15 or more; the search names only the 404
test, the rejected key in `test_snapshot_contract.py` and the two entries in `test_market_updates_snapshots.py`; the
status shows only `D …/analytics_heat_grid.json`; the last command prints nothing.

- [ ] **Step 9: Commit**

```bash
git add -A swingbot/core/analytics swingbot/core/marketdata/shared/admin_refresh.py swingbot/admin/api_v1 scripts/ops/admin_endpoint_timing.py docs/superpowers/results/2026-10-29-v204-measure-first.md tests/admin tests/admin_perf tests/admin_snapshots tests/analytics tests/db tests/scripts/test_admin_endpoint_timing.py
git commit -m "refactor(v283): heat-grid view and route removed"
```

### Task V283-38: Release 2 check

**Model:** sonnet — runs the release gate and judges each finding against the task that owns it; no page code changes here.

**Files:**
- Modify: `frontend/scripts/layout-audit.allow.json` only for a browser-native part, with reason and date
- Output, git-ignored: `logs/v283-release2/`, `logs/v252-shots/v283-release2/`; the verdict in the task report and in `.superpowers/sdd/progress.md` of the main checkout

**Interfaces:**
- Consumes: **V283-23 (part 5)**, whose commands, instance recipe and rules apply here unless a step says otherwise; V283-24 (`analytics.edge`, `analytics.trend` prebuilt); the index's **Release checks** and **Where each old panel goes**.
- Produces: the release 2 verdict. Steps 1 to 6 are the implementer's. **Step 7 is the controller's**, as Step 8 of V283-23 is.

A finding on a page is never fixed or allow-listed here. Stop `BLOCKED:` with route, width, theme, check, selector and owner:

| Where | Owner |
|---|---|
| result grid / range plot / Full breakdown | V283-25 / V283-26 / V283-27 |
| Edge, What pays / Still working? | V283-28 / V283-29 |
| histogram columns / vertical waterfall / mirrored histogram / flow | V283-30 / V283-31 / V283-32 / V283-33 |
| Execution, Exits / Runner | V283-34 / V283-35 |
| gallery, a missing component / an API answer | V283-36 / V283-37 |
| anything release 1 already shipped | the table in V283-23 |

- [ ] **Step 1: Gate, on the branch rebased on `main`**

```bash
git log main..HEAD --oneline | grep "v283"
git cat-file -e main:frontend/src/app/workspaces/analytics/tabs/ticker-board.ts && echo "release 1 is on main"
git grep -nE "sb-attribution-tab|sb-edge-tab\b|sb-heat-grid|sb-dot-plot" -- frontend/src ':!*.spec.ts'
git grep -nE "heat_grid|hold_points|efficiency_histogram" -- swingbot
```

Expected: commits for each of V283-24 to V283-37; `release 1 is on main` (else `BLOCKED:`); the last two print nothing.

- [ ] **Step 2: The narrow tests of this release, by file**

Step 2 of V283-23 as it stands: `main...HEAD` now holds only this release, and its filter leaves deleted tests out.
Expected as there: no `FAILED` line, no type error, no `by-dimension` golden in the diff. Also:

```bash
git diff --name-status main...HEAD -- tests/admin_perf/golden
```

Expected exactly: `A` `analytics_edge.json` and `analytics_trend.json`, `D` `analytics_heat_grid.json`, `M`
`analytics_exit_quality.json` and `analytics_strategies.json`.

- [ ] **Step 3: Layout audit**

Step 3 of V283-23, same three runs, one at a time. Expected: exit 0 three times, eleven Analytics routes for the admin,
ten for the viewer, no `STALE` line for an Analytics route.

- [ ] **Step 4: Both Edge views, all four Execution views, the keyboard and a finger**

Copy `logs/v283-release1/check.mjs` to `logs/v283-release2/check.mjs` (if it is gone, take it from V283-23 Step 4).
Replace `LINKS`:

```js
const LINKS = [
  [`${A}?tab=edge`, 'Edge', 'What pays', 'sb-edge-pays-tab'],
  [`${A}?tab=edge&view=still`, 'Edge', 'Still working?', 'sb-edge-still-tab'],
  [`${A}?tab=execution`, 'Execution', 'Exits', 'sb-execution-tab'],
  [`${A}?tab=execution&view=runner`, 'Execution', 'Runner', 'sb-partials-tab'],
  [`${A}?tab=execution&view=cancelled`, 'Execution', 'Cancelled', 'sb-cancels-tab'],
  [`${A}?tab=execution&view=rth`, 'Execution', '23h vs regular', 'sb-rth-cf-tab'],
  [`${A}?tab=attribution`, 'Edge', 'What pays', 'sb-edge-pays-tab'],
  [`${A}?tab=strategies`, 'Edge', 'What pays', 'sb-edge-pays-tab'],
  [`${A}?tab=calibration`, 'Edge', 'What pays', 'sb-edge-pays-tab'],
  [`${A}?tab=partials`, 'Execution', 'Runner', 'sb-partials-tab'],
  [`${A}?tab=cancels`, 'Execution', 'Cancelled', 'sb-cancels-tab'],
  ['/cancels', 'Execution', 'Cancelled', 'sb-cancels-tab'],
  ['/trades/cancels', 'Execution', 'Cancelled', 'sb-cancels-tab'],
  [`${A}?tab=rth-cf`, 'Execution', '23h vs regular', 'sb-rth-cf-tab'],
  [`${A}?tab=performance`, 'Overview', null, 'sb-overview-tab'],
  [`${A}?tab=tickers`, 'Tickers', null, 'sb-tickers-tab'],
];
// [screen, chart, the arrow key that must move its readout, or null where each mark is its own stop]
const CHARTS = [
  [`${A}?tab=edge`, 'sb-result-grid', 'ArrowDown'],
  [`${A}?tab=edge`, 'sb-range-plot', 'ArrowRight'],
  [`${A}?tab=edge&view=still`, 'sb-line-chart', 'ArrowLeft'],
  [`${A}?tab=execution`, 'sb-waterfall', null],
  [`${A}?tab=execution`, 'sb-mirrored-histogram', 'ArrowRight'],
  [`${A}?tab=execution`, 'sb-histogram', 'ArrowRight'],
  [`${A}?tab=execution&view=runner`, 'sb-flow', 'ArrowRight'],
];
const readout = (page, host) => page.locator(host).first().evaluate((el) =>
  (el.querySelector('.tooltip') ?? el.querySelector('[role="status"]'))?.textContent.trim() ?? '');
```

In the loop over both logins, the part from the `?tab=tickers` navigation to `context.close()` becomes:

```js
  for (const [screen, host, key] of CHARTS) {
    await page.goto(BASE + screen, { waitUntil: 'domcontentloaded' });
    const stop = page.locator(`${host} [tabindex="0"]`).first();
    await stop.waitFor({ timeout: 15_000 }).catch(() => {});
    await stop.focus({ timeout: 2000 }).catch(() => {});
    await page.waitForTimeout(200);
    const first = await readout(page, host).catch(() => '');
    check(`${role} ${host}: focus shows a readout`, first !== '', screen);
    if (!key) continue;
    await page.keyboard.press(key);
    await page.waitForTimeout(200);
    const next = await readout(page, host).catch(() => '');
    check(`${role} ${host}: ${key} moves it`, next !== '' && next !== first, `${first} -> ${next}`);
  }
  const old = await page.evaluate(async () => {
    const r = await fetch('/api/v1/analytics/heat-grid', { credentials: 'include' });
    return [r.status, (await r.json()).error?.code];
  });
  check(`${role} the retired heat grid answers a JSON 404`, String(old) === '404,not_found', String(old));
  await context.close();
```

The phone part keeps its login and then runs once per row of `CHARTS`: open the screen, scroll the first `host` into
view, tap it at 0.45 and at 0.95 of its width and half its height, wait 300 ms. If a `.tooltip` is shown, its box must lie
between 0 and 390. At least one of the two taps must show one, except on `sb-waterfall`, where a tap
can miss every bar. End each screen with the sideways-scroll check.

Run: `node logs/v283-release2/check.mjs`
Expected: only `ok` lines, exit 0. If a chart marks its stop or
its readout differently, take the selector from its own spec and correct the script, never the page. A chart that cannot
be reached by keyboard at all is a finding for its owner.

- [ ] **Step 5: Screenshots after, and every release 2 row found**

Step 5 of V283-23 with the label `v283-release2` and these routes, each `--record-har` first and `--replay-har` second:
`insights/analytics?tab=attribution`, `?tab=edge`, `?tab=edge&view=still`, `?tab=execution`, `?tab=partials`,
`?tab=execution&view=runner`, `?tab=cancels`, `?tab=rth-cf`, `?tab=execution&view=cancelled`, `?tab=execution&view=rth`.

Look at the images of both Edge views, Exits and Runner at all six widths in both themes; Cancelled and 23h vs regular
at 390 and 1440 in `desk`. Write down for each:

- What pays: the grid comes first without a box; the two closing rows and the total column are in view at 1440, and the total is under the name at 390; cells under 20 trades carry a count and no colour; range plots show bars crossing zero as such.
- Still working?: average R comes before win rate; only average R is washed; the six strategies share one scale.
- Exits: the waterfall is vertical from 1024 and horizontal below, ends at the net result, and shows Reason unclear as its own step; winners are above and losers below; no label collides at 1024.
- Runner: the sentence names its N and its range; the flow runs top to bottom at 390 with every ending readable.
- Everywhere: the caveat is visible on the first four views, no R / % / money switch, no text that reads as advice, gain and loss told by sign as well as colour, in `navy` too.

Then copy this list into the report and tick each row against the `v283-before` image of the old tab and the new one:

| Old panel (`v283-before` route) | Must be found in |
|---|---|
| Attribution: Contribution, sample-size dot plot, Strategy × horizon, By horizon (`?tab=attribution`) | What pays: the grid with totals and counts |
| Attribution: By direction, By weekday | What pays: Long and short, Day closed |
| Attribution: By month | What pays: Full breakdown, Group by Month (the timeline follows in release 3; `By month` is still on Overview) |
| Attribution: Breakdown with its measure switch | What pays: Full breakdown, thirteen groupings |
| Edge: Rolling ExpR, Rolling win rate, Strategy cumulative R (`?tab=edge`) | Still working?: windows of 100, six most traded |
| Edge: Calibration deciles | What pays: average R by score band |
| Edge: Live loss watch, Win-rate drift | Still working?, unchanged |
| Execution: Exit reasons, Hold time, Exit efficiency (`?tab=execution`) | Exits: waterfall with the unclear split, hold chart, move kept |
| Execution: verdict, Overrides vs engine, Journal | Exits, unchanged |
| Partials: Funnel, Does the runner pay? (`?tab=partials`) | Runner: flow and sentence |
| Partials: tiles, endings, TP2 ladder, split, giveback, holds, breakdown | Runner, unchanged |
| Cancels, 23h vs RTH (`?tab=cancels`, `?tab=rth-cf`) | Cancelled, 23h vs regular, unchanged; the 23h verdict still reads as pending |

Open the Full breakdown's Group by menu and choose Month and Ticker in the browser: a menu is not in a screenshot. Any
missing row stops the task `BLOCKED:`.

- [ ] **Step 6: Guide, report, and hand over**

Run: `python scripts/dev/guide_sources.py main..HEAD`
Expected: `guide: no chapter sources touched`. If it names a chapter, stop `BLOCKED:` with its name.

No commit is expected. Commit `layout-audit.allow.json` only if Step 3 changed it, as
`test(analytics): allow <part> in the layout audit (v283)`. Append to `.superpowers/sdd/progress.md` in the main checkout,
and put the same in the report:

```markdown
## v283 release 2 check (V283-38, <date>)
Audit: desk <exit>, navy <exit>, viewer <exit>. Links script: <n> ok. Screenshots: v283-release2, <n> images opened.
Old panels: all 12 rows found | missing: <rows>. Guide: no chapter. Verdict: READY | BLOCKED: <finding, owner>.
```

Stop the local instance that you started. The implementer's work ends here.

- [ ] **Step 7 (controller only): production look around the release**

Merge, push, CI watch and deploy as in V283-23 Step 8, with its two read-only commands just before the deploy and again
about 30 minutes after it in the same market session. In addition, after the deploy:

```bash
bash scripts/ops/ssh-hetzner.sh "docker logs --since 40m swing-refresher 2>&1 | grep -E 'prebuilt view=analytics\.(edge|trend|tickers|exit_quality)|abandoned' | tail -20"
```

Expected:

- refresher and admin each under 80% of their compose limit; the refresher no more than about 50 MB above the earlier look. This release adds two resampled views and removes one, so it is the heaviest build of the three.
- rows `analytics.edge` and `analytics.trend`, fresh and not stale; `analytics.tickers` and every other earlier row still fresh.
- the log shows both keys with `outcome=landed` and no `abandoned` line.
- the row `analytics.heat_grid` is still there with a `computed_at` from before the deploy. That is right (V283-37), not a finding; nothing deletes it.

Then open both Edge views, all four Execution views and the old link `?tab=attribution` on `https://bomeo-capital.com` with
Playwright. A miss on memory or freshness is a finding for V283-24, before wave 16 starts. Write both looks into
`progress.md`. Nothing on production is changed by this step.

If release 2 is rolled back: the older image does not know `analytics.edge` and `analytics.trend`, and its
`/market/updates` has no guard for unknown keys. A tab that slept across the rollback then needs one reload. Prebuilt
bodies are safe, because the older code never matches the newer code's fingerprint.
