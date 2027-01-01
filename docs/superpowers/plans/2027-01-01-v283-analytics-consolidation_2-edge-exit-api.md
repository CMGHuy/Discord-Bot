# v283 — Analytics consolidation — Part 2: Edge, trend and exit bodies

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2027-01-01-v283-analytics-consolidation-design.md](../specs/2027-01-01-v283-analytics-consolidation-design.md)
**Index:** [2027-01-01-v283-analytics-consolidation_0-index.md](2027-01-01-v283-analytics-consolidation_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Shared contracts, Task ledger and Handoff live there and bind every task below.

Scope: the JSON the two Edge views read (S4, S5) and the first two S6 blocks of Exits. Everything is computed on
request here; the refresher learns about edge and trend in V283-24.

Order: V283-9 is free of the others; V283-6, V283-7, V283-8 run in that order, after V283-2. Lines and names are of
`341a8b81d`: find the place by its text when it has moved.

Two conventions all four tasks share:

- Sum R with `math.fsum`, then round to 4 decimals, so the same book in any order gives the same bytes.
- Tests build trades with V283-2's `trade(i, **over)` (`tests/analytics/v283_book.py`) and pass every field they
  assert on, so they do not depend on that helper's defaults.

# Phase 1 — Bodies, continued

### Task V283-6: Edge grid: twelve strategies by four horizon bands

**Model:** sonnet — a new pure module with a pinned shape; the care is in the counts that must reconcile.

**Files:**
- Create: `swingbot/core/analytics/edge_body.py`
- Create: `tests/analytics/test_edge_grid.py`

**Interfaces:**
- Consumes: `ranges.MIN_TRADES` (20) and `ranges.strategy_tiers() -> dict[str, str]` (V283-2, S1); `metrics.r_multiple(trade) -> float | None`; `performance.primary_strategy_label(trade) -> str`.
- Produces, in `edge_body.py`:

```python
class HorizonBand(NamedTuple):
    id: str
    label: str
    short: str
    horizons: tuple[str, ...]

HORIZON_BANDS: tuple[HorizonBand, ...] = (
    HorizonBand("w2_4", "2 to 4 weeks", "2–4w", ("2w", "4w")),
    HorizonBand("m2_3", "2 to 3 months", "2–3m", ("2m", "3m")),
    HorizonBand("m4_6", "4 to 6 months", "4–6m", ("4m", "5m", "6m")),
    HorizonBand("m7_9", "7 to 9 months", "7–9m", ("7m", "8m", "9m")),
)
MAX_STRATEGIES = 12

def ranked_strategies(scoped: list[dict]) -> list[tuple[str, list[dict]]]   # by trade count down, then name; V283-8 reads it
def total_r(trades: list[dict]) -> float | None                             # None when no trade has a computable R
def result_grid(scoped: list[dict]) -> dict                                 # S4 "grid"
```

Do not reuse `view_bodies._by_strategy`: it drops trades whose horizon is not in `HORIZONS`, and this grid must count them.

- [ ] **Step 1: Write the failing tests** in `tests/analytics/test_edge_grid.py`

```python
"""v283 V283-6: the strategy by horizon-band grid, and that its counts reconcile."""
import json
import random

import pytest

from swingbot.core.analytics import edge_body
from swingbot.core.market.strategy_types import LEGACY_HORIZONS
from tests.analytics.v283_book import trade


def _trades(n, *, r=1.0, start=0, **over):
    fields = {"strategy": "RSI", "horizon_key": "2w", "direction": "bullish", "entry": 100.0,
              "stop_loss": 95.0, "exit_price": 100.0 + 5.0 * r, "status": "win" if r > 0 else "loss",
              "legs": [], "target_sources": [], "stop_sources": [], **over}
    return [trade(start + i, **fields) for i in range(n)]


def _row(grid, strategy):
    return next(row for row in grid["rows"] if row["strategy"] == strategy)


@pytest.fixture(autouse=True)
def tiers(monkeypatch):
    monkeypatch.setattr(edge_body, "strategy_tiers", lambda: {"RSI": "WEAK"})


def test_every_established_horizon_is_in_exactly_one_band():
    banded = [h for band in edge_body.HORIZON_BANDS for h in band.horizons]
    assert sorted(banded) == sorted(LEGACY_HORIZONS) and "1w" not in banded


def test_bands_are_sent_without_their_horizon_lists():
    bands = edge_body.result_grid([])["bands"]
    assert [b["id"] for b in bands] == ["w2_4", "m2_3", "m4_6", "m7_9"]
    assert bands[0] == {"id": "w2_4", "label": "2 to 4 weeks", "short": "2–4w"}


def test_trades_outside_the_bands_stay_in_the_totals_and_are_counted():
    book = (_trades(25) + _trades(3, start=25, horizon_key="1w")
            + _trades(2, start=28, horizon_key="1m") + _trades(1, start=30, horizon_key=None))
    grid = edge_body.result_grid(book)
    row = _row(grid, "RSI")
    assert row["n"] == 31 and row["total_r"] == 31.0
    assert [c["n"] for c in row["cells"]] == [25, 0, 0, 0]
    assert row["cells"][0]["avg_r"] == 1.0 and row["cells"][1]["avg_r"] is None
    assert grid["outside"] == {"short": 3, "none": 3}          # 1m is an old horizon: no band
    assert sum(c["n"] for c in grid["all"]["cells"]) + 3 + 3 == grid["all"]["n"] == len(book)


def test_a_cell_under_twenty_keeps_its_count_and_its_r_stays_in_the_row_total():
    row = _row(edge_body.result_grid(_trades(19, horizon_key="5m")), "RSI")
    assert row["cells"][2] == {"n": 19, "avg_r": None} and row["total_r"] == 19.0


@pytest.mark.parametrize("without_r,avg", [(5, 1.0), (6, None)])
def test_the_floor_counts_trades_with_a_computable_r(without_r, avg):
    book = _trades(25 - without_r) + _trades(without_r, start=50, exit_price=None)
    row = _row(edge_body.result_grid(book), "RSI")
    assert row["cells"][0] == {"n": 25, "avg_r": avg}
    assert row["n"] == 25 and row["total_r"] == float(25 - without_r)


def test_no_computable_r_is_unknown_not_zero():
    row = _row(edge_body.result_grid(_trades(3, exit_price=None)), "RSI")
    assert row["n"] == 3 and row["total_r"] is None


def test_the_thirteenth_strategy_onward_is_one_row():
    book = [t for i in range(14)                                # S00 has 14 trades ... S13 has 1
            for t in _trades(14 - i, start=100 * i, strategy=f"S{i:02d}")]
    grid = edge_body.result_grid(book)
    assert [row["strategy"] for row in grid["rows"]] == [f"S{i:02d}" for i in range(12)]
    others = grid["others"]
    assert (others["strategy"], others["tier"], others["n"], others["total_r"]) == (None, None, 3, 3.0)
    assert len(others["cells"]) == 4 and grid["others_strategies"] == 2
    assert sum(row["n"] for row in grid["rows"]) + others["n"] == grid["all"]["n"] == 105


def test_twelve_strategies_leave_no_others_row():
    grid = edge_body.result_grid([t for i in range(12) for t in _trades(1, start=i, strategy=f"S{i:02d}")])
    assert grid["others"] is None and grid["others_strategies"] == 0
    assert [row["strategy"] for row in grid["rows"]] == [f"S{i:02d}" for i in range(12)]   # a tie: by name


def test_tier_comes_from_the_registry_or_is_null():
    grid = edge_body.result_grid(_trades(2) + _trades(1, start=9, strategy="EMA35"))
    assert (_row(grid, "RSI")["tier"], _row(grid, "EMA35")["tier"]) == ("WEAK", None)
    assert grid["all"]["tier"] is None and grid["all"]["strategy"] is None


def test_a_confluence_trade_is_named_by_its_leading_method():
    grid = edge_body.result_grid(_trades(1, strategy="S/R Confluence", target_sources=["EMA20"]))
    assert [row["strategy"] for row in grid["rows"]] == ["EMA20"]


def test_an_empty_book_has_no_rows_and_no_zero_total():
    grid = edge_body.result_grid([])
    assert grid["rows"] == [] and grid["others"] is None
    assert grid["all"] == {"strategy": None, "tier": None, "n": 0, "total_r": None,
                           "cells": [{"n": 0, "avg_r": None}] * 4}
    assert grid["outside"] == {"short": 0, "none": 0}


def test_the_order_of_the_book_does_not_matter():
    book = [t for i in range(60) for t in _trades(1, start=i, r=(-1) ** i * (0.1 + i / 7),
                                                  strategy=f"S{i % 3}")]
    shuffled = random.Random(1).sample(book, len(book))
    assert json.dumps(edge_body.result_grid(book)) == json.dumps(edge_body.result_grid(shuffled))
```

- [ ] **Step 2: Run them and see them fail**

Run: `python scripts/dev/testrun.py file tests/analytics/test_edge_grid.py`
Expected: FAIL, `cannot import name 'edge_body'`.

- [ ] **Step 3: Implement `result_grid` in `swingbot/core/analytics/edge_body.py`**

Module docstring: v283 § 4, pure bodies for `/analytics/edge`, no admin import. Import `strategy_tiers` and
`MIN_TRADES` by name from `ranges`, `primary_strategy_label` by name from `core.tracking.performance`. Rules the
signatures do not show:

- One helper builds every row (`strategy`, `tier`, `n`, `total_r`, `cells`) for strategy rows, `others` and `all`. `others` and `all` are computed from their trades, never by adding up rounded rows.
- `avg_r` is null below `MIN_TRADES` trades **with a computable R**; `n` is all trades of the cell.
- `outside.short` counts `horizon_key == "1w"`; `outside.none` counts every other horizon that is in no band, missing included.
- `others` is null and `others_strategies` is 0 when nothing is folded.
- `strategy_tiers()` is called once per grid.

- [ ] **Step 4: Run them and see them pass**

Run: `python scripts/dev/testrun.py file tests/analytics/test_edge_grid.py`
Expected: `0 failed`.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new function at 15 or more.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/analytics/edge_body.py tests/analytics/test_edge_grid.py
git commit -m "feat(v283): strategy by horizon-band result grid"
```

### Task V283-7: Edge groups with likely ranges; `/analytics/edge` on request

**Model:** sonnet — assembles V283-2 and V283-6 behind a route that copies an existing one; five pin lists to keep in step.

**Files:**
- Modify: `swingbot/core/analytics/edge_body.py` (created by V283-6)
- Modify: `swingbot/admin/api_v1/analytics.py` (the `swingbot.core.analytics` import line; new route after `analytics_heat_grid`)
- Create: `tests/analytics/test_edge_groups.py`
- Modify: `tests/admin/test_api_v1_analytics.py` (`_PATHS`, `test_one_query_string_one_population`, new tests)
- Modify: `tests/admin/access_expectations.py` (`_VIEWER_GET`)
- Modify: `tests/admin_perf/test_read_scope_routes.py` (`ANALYTICS_GETS`) and `tests/admin_perf/test_conditional_routes.py` (`PREBUILT_ROUTE_KEYS`): both list every analytics route exactly, so a new route fails them until it is added.

**Interfaces:**
- Consumes: `result_grid(scoped) -> dict`, `MIN_TRADES` (V283-6); `ranges.trade_pairs(trades) -> list[tuple[str | None, float | None]]`, `ranges.mean_range(pairs) -> dict` (V283-2); `view_bodies._book`, `scope.closed_only`, `scope.select`, `scope.echo`; `calibration._decile_label(score)`, `aggregate._confluence_key(t)`, `aggregate._dow_key(t)`, `aggregate._DOW_NAMES`, `strategy_types.live_horizons()`.
- Produces: `range_groups(scoped: list[dict]) -> dict` and `edge_body(scope: BookScope, *, all_raw: list[dict] | None = None) -> dict`, both S4; `GET /api/v1/analytics/edge`, endpoint `api_v1.analytics_edge`, route key `analytics.edge`.

- [ ] **Step 1: Write the failing body tests** in `tests/analytics/test_edge_groups.py`

```python
"""v283 V283-7: average R by score, method count, weekday and direction, each with its likely range."""
import datetime as dt

import pytest

from swingbot.core.analytics import edge_body, ranges
from swingbot.core.analytics.scope import BookScope
from swingbot.core.market.strategy_types import live_horizons
from tests.analytics.v283_book import big_book, body_bytes, trade

MONDAY = dt.datetime(2026, 1, 5, 10, tzinfo=dt.timezone.utc)


def _t(i, *, r=1.0, week=None, **over):
    opened = MONDAY + dt.timedelta(weeks=i if week is None else week)
    fields = {"strategy": "RSI", "horizon_key": "2w", "direction": "bullish", "ledger": "main",
              "entry": 100.0, "stop_loss": 95.0, "exit_price": 100.0 + 5.0 * r,
              "status": "win" if r > 0 else "loss", "legs": [], "stop_sources": [],
              "target_sources": ["EMA20", "VWAP"], "quality_score": 72,
              "opened_at": opened.isoformat(), "closed_at": (opened + dt.timedelta(days=4)).isoformat(),
              **over}
    return trade(i, **fields)


def _keys(groups, name):
    return [row["key"] for row in groups[name]["rows"]]


def test_scores_are_grouped_by_ten_in_score_order_and_a_missing_score_is_counted():
    scores = [95, 100, 5, 45, 72, None, float("nan")]
    groups = edge_body.range_groups([_t(i, quality_score=s) for i, s in enumerate(scores)])
    assert _keys(groups, "score") == ["0-9", "40-49", "70-79", "90-100"]
    assert groups["score"]["rows"][-1]["n"] == 2 and groups["score"]["missing"] == 2


def test_method_counts_are_in_number_order_and_an_old_record_is_missing():
    old = _t(9)
    del old["target_sources"]
    book = [_t(0, target_sources=["EMA20"] * 10), _t(1), _t(2, target_sources=[]), old]
    groups = edge_body.range_groups(book)
    assert _keys(groups, "confluence") == ["0", "2", "10"] and groups["confluence"]["missing"] == 1


def test_weekdays_are_berlin_days_in_week_order():
    book = [_t(0, closed_at="2026-09-11T15:00:00+00:00"),       # Friday
            _t(1, closed_at="2026-09-06T22:30:00+00:00"),       # Sunday in UTC, Monday in Berlin
            _t(2, closed_at=None)]
    groups = edge_body.range_groups(book)
    assert _keys(groups, "dow") == ["Monday", "Friday"] and groups["dow"]["missing"] == 1


def test_direction_is_long_then_short():
    groups = edge_body.range_groups([_t(0, direction="bearish"), _t(1), _t(2, direction=None)])
    assert _keys(groups, "direction") == ["bullish", "bearish"] and groups["direction"]["missing"] == 1


def test_a_row_carries_the_range_of_its_own_trades():
    book = [_t(i, r=(-1.0, 2.0, 0.5)[i % 3]) for i in range(30)]
    row = edge_body.range_groups(book)["direction"]["rows"][0]
    assert row["range"] == ranges.mean_range(ranges.trade_pairs(book))
    assert row["range"]["quality"] == "ok" and row["range"]["lo"] < row["avg_r"] < row["range"]["hi"]
    assert set(row) == {"key", "n", "avg_r", "range"}


def test_the_average_is_over_the_same_trades_as_the_range():
    book = [_t(i) for i in range(21)] + [_t(50 + i, r=-1.0, opened_at=None) for i in range(4)]
    row = edge_body.range_groups(book)["direction"]["rows"][0]
    assert row["n"] == 25 and row["avg_r"] == 1.0
    assert row["range"]["n"] == 21 and row["range"]["excluded"] == 4


def test_under_twenty_usable_trades_shows_only_the_count():
    book = [_t(i) for i in range(19)] + [_t(50 + i, opened_at=None) for i in range(6)]
    row = edge_body.range_groups(book)["direction"]["rows"][0]
    assert row["n"] == 25 and row["avg_r"] is None
    assert row["range"]["quality"] == "none" and row["range"]["lo"] is None


def test_the_body_is_s4_and_counts_the_ranges_it_shows():
    body = edge_body.edge_body(BookScope(), all_raw=[_t(i) for i in range(20)])
    assert set(body) == {"grid", "groups", "ranges_shown", "horizons", "min_cell_n", "scope", "n"}
    assert set(body["groups"]) == {"score", "confluence", "dow", "direction"}
    assert body["ranges_shown"] == 4                            # one row per group, twenty weeks each
    assert body["horizons"] == list(live_horizons()) and body["min_cell_n"] == 20
    assert body["n"] == body["grid"]["all"]["n"] == 20


def test_a_rough_range_counts_as_shown_and_a_two_week_book_shows_none():
    rough = edge_body.edge_body(BookScope(), all_raw=[_t(i, week=i % 8) for i in range(24)])
    assert rough["groups"]["direction"]["rows"][0]["range"]["quality"] == "rough"
    assert rough["ranges_shown"] == 4
    young = edge_body.edge_body(BookScope(), all_raw=[_t(i, week=i % 2) for i in range(40)])
    assert young["ranges_shown"] == 0
    assert young["groups"]["direction"]["rows"][0]["avg_r"] == 1.0


def test_the_body_follows_the_scope_and_ignores_open_trades():
    book = [_t(0), _t(1, direction="bearish"), _t(2, ledger="weak"), _t(3, status="open", closed_at=None)]
    assert edge_body.edge_body(BookScope(), all_raw=book)["n"] == 2
    assert edge_body.edge_body(BookScope(direction="bearish"), all_raw=book)["n"] == 1


def test_an_empty_book_has_empty_groups():
    body = edge_body.edge_body(BookScope(), all_raw=[])
    assert body["n"] == 0 and body["ranges_shown"] == 0
    assert all(group == {"rows": [], "missing": 0} for group in body["groups"].values())


def test_the_book_is_read_once(monkeypatch):
    reads = []
    monkeypatch.setattr(edge_body, "_book", lambda raw: reads.append(raw) or [_t(0)])
    assert edge_body.edge_body(BookScope())["n"] == 1 and reads == [None]


def test_the_default_body_stays_inside_its_memory_budget():
    # big_book has no score or sources; a pattern name is never a strategy label, so the grid stays full.
    book = [{**t, "quality_score": i % 101, "target_sources": ["Bullish Engulfing"] * (i % 9)}
            for i, t in enumerate(big_book())]
    body = edge_body.edge_body(BookScope(), all_raw=book)
    assert len(body["grid"]["rows"]) == 12 and len(body["groups"]["score"]["rows"]) == 10
    assert body["n"] == 2000 and body_bytes(body) <= 20_000
```

Run: `python scripts/dev/testrun.py file tests/analytics/test_edge_groups.py`
Expected: FAIL, `module 'swingbot.core.analytics.edge_body' has no attribute 'range_groups'`.

- [ ] **Step 2: Implement `range_groups` and `edge_body`**

- Table-drive the four groups: name, a key function returning `str | None` (None = missing) and a sort key.
- `score`: None when `quality_score` is missing, not a number, or NaN; otherwise `_decile_label`. Sort by the number before the dash.
- `confluence`: `_confluence_key`, its `"unknown"` is missing; sort by `int`. An empty source list is a real group, `"0"`.
- `dow`: `_dow_key`, its `"unknown"` is missing; order of `_DOW_NAMES`. `direction`: only `bullish`, then `bearish`.
- A row's usable trades are the pairs with both a date and an R. `avg_r` is their mean, null when fewer than `MIN_TRADES`, so dot and bar always describe the same trades.
- `ranges_shown` counts rows whose range has `quality != "none"`.
- `edge_body` reads `scoped = select(closed_only(_book(all_raw)), scope)` once. Import `_book` by name from `view_bodies`. Never `scoped_closed`: it reads exchange rates, which the view will not declare as an input.

Run: `python scripts/dev/testrun.py file tests/analytics/test_edge_groups.py`, then the same for `tests/analytics/test_edge_grid.py`
Expected: `0 failed` in both.

- [ ] **Step 3: Write the failing route tests**

In `tests/admin/test_api_v1_analytics.py` add `"/api/v1/analytics/edge"` to `_PATHS`, add `"edge"` to the name tuple in
`test_one_query_string_one_population`, and add after `test_heat_grid_folds_thin_strategies_and_nulls_thin_cells`:

```python
def test_edge_serves_the_grid_and_the_groups(seed_trades, logged_in):
    book = [_closed(f"{i:016d}", strategy="MACD", horizon_key="4w") for i in range(21)]
    seed_trades(trades=book + [_closed("z" * 16, strategy="RSI", horizon_key="1m", direction="bearish")])
    body = logged_in.get("/api/v1/analytics/edge").get_json()
    macd = body["grid"]["rows"][0]
    assert macd["strategy"] == "MACD" and macd["n"] == 21 and macd["total_r"] == 24.5
    assert macd["cells"][0] == {"n": 21, "avg_r": 1.1667}
    assert body["grid"]["outside"] == {"short": 0, "none": 1}
    assert body["n"] == 22 and body["scope"]["ledger"] == "main"

    short = logged_in.get("/api/v1/analytics/edge?direction=bearish").get_json()
    assert short["n"] == 1 and short["scope"]["direction"] == "bearish"


def test_edge_rejects_non_scope_parameters(logged_in):
    assert_error(logged_in.get("/api/v1/analytics/edge?bins=3"), "invalid", 400)
```

In the pin lists:

- `access_expectations.py`, `_VIEWER_GET`: `"/analytics/edge"` after `"/analytics/daily-r"`.
- `test_read_scope_routes.py`, `ANALYTICS_GETS`: `"analytics_edge"`.
- `test_conditional_routes.py`, `PREBUILT_ROUTE_KEYS`: `"api_v1.analytics_edge": "analytics.edge"`.

These tests use the local database: run `/replicate-prod-db` first if this session has not.

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_analytics.py`
Expected: FAIL, the new path answers 404.

- [ ] **Step 4: Add the route**

In `api_v1/analytics.py`, add `edge_body` to `from swingbot.core.analytics import ...` and, after `analytics_heat_grid`:

```python
@api_v1.route("/analytics/edge", methods=["GET"])
@require_auth
@prebuilt_read.etagged("analytics.edge")
@single_flight.flight
@read_scope
def analytics_edge():
    """Strategy by horizon-band grid and four likely-range groups over the scoped book (v283 § 4)."""
    scope = _scope()
    return jsonify(prebuilt_read.serve("analytics.edge", lambda: edge_body.edge_body(scope), scope=scope))
```

No view is registered for the key yet, so `serve` computes the body and `etagged` sends no tag. V283-24 registers it;
do not touch `prebuilt_views.py` or `prebuilt_read.py` here.

- [ ] **Step 5: Run every file that pins routes**

Run `python scripts/dev/testrun.py file <path>` for each of `tests/admin/test_api_v1_analytics.py`,
`tests/admin/test_access_contract.py`, `tests/admin/test_viewer_route_matrix.py`,
`tests/admin_perf/test_read_scope_routes.py`, `tests/admin_perf/test_conditional_routes.py`,
`tests/admin_perf/test_single_flight.py`.
Expected: `0 failed` in all six.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new function at 15 or more.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/analytics/edge_body.py swingbot/admin/api_v1/analytics.py tests/analytics/test_edge_groups.py tests/admin/test_api_v1_analytics.py tests/admin/access_expectations.py tests/admin_perf/test_read_scope_routes.py tests/admin_perf/test_conditional_routes.py
git commit -m "feat(v283): edge route with likely-range groups"
```

### Task V283-8: Trend body: 100-trade series, six running totals; `/analytics/trend` on request

**Model:** sonnet — a small pure series function with exact edge cases, and a route that repeats V283-7's pattern.

**Files:**
- Create: `swingbot/core/analytics/trend_body.py`
- Create: `tests/analytics/test_trend_body.py`
- Modify: `swingbot/admin/api_v1/analytics.py` (import line; new route after `analytics_edge`)
- Modify: `tests/admin/test_api_v1_analytics.py`, `tests/admin/access_expectations.py`, `tests/admin_perf/test_read_scope_routes.py`, `tests/admin_perf/test_conditional_routes.py` (the same pin lists as V283-7)

**Interfaces:**
- Consumes: `edge_body.ranked_strategies(scoped) -> list[tuple[str, list[dict]]]`, `edge_body.total_r(trades) -> float | None` (V283-6); `ranges.strategy_tiers()` (V283-2); `view_bodies._book`; `scope.closed_only`, `select`, `echo`.
- Produces:

```python
ROLLING_WINDOW = 100
MAX_LINES = 6
def rolling_by_day(values: list[tuple[str, str, float]], window: int = 100) -> dict   # S5; V283-12 reads it
def trend_body(scope: BookScope, *, all_raw: list[dict] | None = None) -> dict        # S5
```

`GET /api/v1/analytics/trend`, endpoint `api_v1.analytics_trend`, route key `analytics.trend`.

A day is `closed_at[:10]`, as in the date filter (`metrics.in_date_range`) and the equity curve, so a point never falls
outside the chosen range. `metrics.rolling_win_rate` and `rolling_expectancy_r` stay as they are: other readers use
their 5-trade start.

- [ ] **Step 1: Write the failing body tests** in `tests/analytics/test_trend_body.py`

```python
"""v283 V283-8: 100-trade rolling series by closing day, and the six strategy running totals."""
import datetime as dt
import random

import pytest

from swingbot.core.analytics import edge_body, trend_body
from swingbot.core.analytics.scope import BookScope
from tests.analytics.v283_book import big_book, body_bytes, trade

START = dt.datetime(2026, 1, 5, 10, tzinfo=dt.timezone.utc)


def _t(i, *, r=1.0, day=None, **over):
    closed = START + dt.timedelta(days=i if day is None else day, seconds=i)
    fields = {"strategy": "RSI", "horizon_key": "2w", "direction": "bullish", "ledger": "main",
              "entry": 100.0, "stop_loss": 95.0, "exit_price": 100.0 + 5.0 * r,
              "status": "win" if r > 0 else "loss", "legs": [], "target_sources": [], "stop_sources": [],
              "opened_at": (closed - dt.timedelta(days=2)).isoformat(), "closed_at": closed.isoformat(),
              **over}
    return trade(i, **fields)


@pytest.fixture(autouse=True)
def tiers(monkeypatch):
    for module in (edge_body, trend_body):
        monkeypatch.setattr(module, "strategy_tiers", lambda: {"RSI": "WEAK"})


FIVE = [("2026-09-01T10:00:00+00:00", "a", 1.0), ("2026-09-01T11:00:00+00:00", "b", 2.0),
        ("2026-09-02T10:00:00+00:00", "c", 3.0), ("2026-09-02T12:00:00+00:00", "d", 6.0),
        ("2026-09-03T10:00:00+00:00", "e", 0.0)]


def test_one_point_per_closing_day_with_the_value_after_its_last_close():
    assert trend_body.rolling_by_day(FIVE, window=3) == {
        "window": 3, "needed": 0,
        "points": [{"date": "2026-09-02", "value": 3.6667}, {"date": "2026-09-03", "value": 3.0}]}


def test_the_input_order_does_not_matter_and_a_tie_is_broken_by_id():
    tied = [("2026-09-01T10:00:00+00:00", key, float(i)) for i, key in enumerate("abcd")]
    want = [{"date": "2026-09-01", "value": 2.5}]               # c and d are the last two
    for seed in range(5):
        shuffled = random.Random(seed).sample(tied, 4)
        assert trend_body.rolling_by_day(shuffled, window=2)["points"] == want


@pytest.mark.parametrize("n,needed,points", [(0, 100, 0), (99, 1, 0), (100, 0, 1), (101, 0, 2)])
def test_the_series_starts_at_the_hundredth_value(n, needed, points):
    values = [((START + dt.timedelta(days=i)).isoformat(), f"{i:04d}", 1.0) for i in range(n)]
    out = trend_body.rolling_by_day(values)
    assert (out["window"], out["needed"], len(out["points"])) == (100, needed, points)


def test_win_rate_counts_only_trades_that_won_or_lost():
    book = ([_t(i) for i in range(60)] + [_t(60 + i, r=-1.0) for i in range(40)]
            + [_t(100 + i, r=0.0, status="closed", close_reason="scratch exit") for i in range(30)])
    body = trend_body.trend_body(BookScope(), all_raw=book)
    assert [p["value"] for p in body["rolling_wr"]["points"]] == [60.0]
    assert len(body["rolling_exp"]["points"]) == 31             # all 130 trades have an R


def test_a_trade_without_an_r_is_in_the_win_rate_only():
    book = [_t(i) for i in range(99)] + [_t(99, exit_price=None, status="win")]
    body = trend_body.trend_body(BookScope(), all_raw=book)
    assert body["rolling_exp"]["needed"] == 1 and body["rolling_exp"]["points"] == []
    assert body["rolling_wr"]["needed"] == 0 and len(body["rolling_wr"]["points"]) == 1


def test_the_six_most_traded_strategies_with_one_point_per_day():
    book = [t for s in range(8) for t in (_t(100 * s + i, day=i // 2, strategy=f"S{s}") for i in range(10 - s))]
    lines = trend_body.trend_body(BookScope(), all_raw=book)["strategies"]
    assert [(line["strategy"], line["n"]) for line in lines] == [(f"S{s}", 10 - s) for s in range(6)]
    assert lines[0]["cum"] == [["2026-01-05", 2.0], ["2026-01-06", 4.0], ["2026-01-07", 6.0],
                               ["2026-01-08", 8.0], ["2026-01-09", 10.0]]
    assert all(line["cum"][-1][1] == line["total_r"] for line in lines)


def test_lines_agree_with_the_edge_grid():
    book = [_t(i, r=(-1.0, 2.0, 0.3)[i % 3], strategy=("RSI", "EMA35")[i % 2]) for i in range(30)]
    lines = trend_body.trend_body(BookScope(), all_raw=book)["strategies"]
    rows = edge_body.result_grid(book)["rows"]
    fields = ("strategy", "tier", "n", "total_r")
    assert [[line[f] for f in fields] for line in lines] == [[row[f] for f in fields] for row in rows]
    assert {line["strategy"]: line["tier"] for line in lines} == {"RSI": "WEAK", "EMA35": None}


def test_a_close_without_a_date_or_an_r_counts_but_has_no_point():
    book = [_t(0), _t(1, closed_at=None), _t(2, exit_price=None)]
    line = trend_body.trend_body(BookScope(), all_raw=book)["strategies"][0]
    assert line["n"] == 3 and line["total_r"] == 2.0 and line["cum"] == [["2026-01-05", 1.0]]


def test_a_strategy_with_no_computable_r_has_no_total():
    line = trend_body.trend_body(BookScope(), all_raw=[_t(0, exit_price=None)])["strategies"][0]
    assert line["total_r"] is None and line["cum"] == []


def test_an_empty_book_says_how_many_trades_are_missing():
    body = trend_body.trend_body(BookScope(), all_raw=[])
    empty = {"window": 100, "needed": 100, "points": []}
    assert body["rolling_exp"] == empty and body["rolling_wr"] == empty
    assert body["strategies"] == [] and body["n"] == 0


def test_the_body_follows_the_scope_and_reads_the_book_once(monkeypatch):
    reads = []
    book = [_t(0), _t(1, ledger="weak"), _t(2, status="open", closed_at=None)]
    monkeypatch.setattr(trend_body, "_book", lambda raw: reads.append(raw) or book)
    assert trend_body.trend_body(BookScope())["n"] == 1 and reads == [None]


def test_the_default_body_stays_inside_its_memory_budget():
    body = trend_body.trend_body(BookScope(), all_raw=big_book())
    assert body["n"] == 2000 and body_bytes(body) <= 100_000
```

Run: `python scripts/dev/testrun.py file tests/analytics/test_trend_body.py`
Expected: FAIL, `cannot import name 'trend_body'`.

- [ ] **Step 2: Implement `trend_body.py`**

- `rolling_by_day` sorts by `(closed_at, id)`. A day's point is the mean of the last `window` values up to that day's last close, rounded to 4; the first point is on the day the `window`-th value closes. `needed = max(0, window - len(values))`. Take the mean of the window slice only at a day's last close.
- `rolling_exp` is fed every dated trade with a computable R; `rolling_wr` every dated trade whose `status` is `win` (100.0) or `loss` (0.0), with or without an R. Pass `str(trade["id"])` as the id.
- `strategies` takes the first `MAX_LINES` of `ranked_strategies`. `cum` holds `[day, running total]` after each day's last close, in `(closed_at, id)` order, rounded to 4, for trades with a date and an R.
- Import `strategy_tiers`, `ranked_strategies`, `total_r` and `_book` by name; call `strategy_tiers()` once.

Run: `python scripts/dev/testrun.py file tests/analytics/test_trend_body.py`
Expected: `0 failed`.

- [ ] **Step 3: Write the failing route tests**

In `tests/admin/test_api_v1_analytics.py` add `"/api/v1/analytics/trend"` to `_PATHS`, `"trend"` to the name tuple in
`test_one_query_string_one_population`, and after the edge tests:

```python
def test_trend_serves_both_series_and_the_strategy_lines(seed_trades, logged_in):
    seed_trades(trades=[
        _closed(f"{i:016d}", strategy="MACD", closed_at=f"2026-08-{i + 1:02d}T15:00:00+00:00") for i in range(3)
    ])
    body = logged_in.get("/api/v1/analytics/trend").get_json()
    assert body["rolling_exp"] == {"window": 100, "needed": 97, "points": []}
    assert body["rolling_wr"]["needed"] == 97
    assert body["strategies"][0]["cum"] == [["2026-08-01", 1.1667], ["2026-08-02", 2.3333], ["2026-08-03", 3.5]]
    assert logged_in.get("/api/v1/analytics/trend?from=2026-08-02").get_json()["n"] == 2


def test_trend_rejects_non_scope_parameters(logged_in):
    assert_error(logged_in.get("/api/v1/analytics/trend?window=50"), "invalid", 400)
```

In the pin lists: `"/analytics/trend"` in `_VIEWER_GET` after `"/analytics/strategies"`; `"analytics_trend"` in
`ANALYTICS_GETS`; `"api_v1.analytics_trend": "analytics.trend"` in `PREBUILT_ROUTE_KEYS`.

These tests use the local database: run `/replicate-prod-db` first if this session has not.

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_analytics.py`
Expected: FAIL, the new path answers 404.

- [ ] **Step 4: Add the route**

Add `trend_body` to the `swingbot.core.analytics` import and, after `analytics_edge`:

```python
@api_v1.route("/analytics/trend", methods=["GET"])
@require_auth
@prebuilt_read.etagged("analytics.trend")
@single_flight.flight
@read_scope
def analytics_trend():
    """100-trade average R and win rate by closing day, and the six most traded strategies (v283 § 4)."""
    scope = _scope()
    return jsonify(prebuilt_read.serve("analytics.trend", lambda: trend_body.trend_body(scope), scope=scope))
```

As with edge, V283-24 registers the prebuilt view.

- [ ] **Step 5: Run every file that pins routes**

Run `python scripts/dev/testrun.py file <path>` for each of `tests/admin/test_api_v1_analytics.py`,
`tests/admin/test_access_contract.py`, `tests/admin/test_viewer_route_matrix.py`,
`tests/admin_perf/test_read_scope_routes.py`, `tests/admin_perf/test_conditional_routes.py`,
`tests/admin_perf/test_single_flight.py`.
Expected: `0 failed` in all six.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new function at 15 or more.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/analytics/trend_body.py swingbot/admin/api_v1/analytics.py tests/analytics/test_trend_body.py tests/admin/test_api_v1_analytics.py tests/admin/access_expectations.py tests/admin_perf/test_read_scope_routes.py tests/admin_perf/test_conditional_routes.py
git commit -m "feat(v283): trend route with 100-trade series"
```

### Task V283-9: Exit steps, unclear split, hold-time bins in exit-quality

**Model:** sonnet — pure functions with exact edges, merged into an existing body without changing what it already sends.

**Files:**
- Create: `swingbot/core/analytics/exit_views.py`
- Modify: `swingbot/core/analytics/view_bodies.py` (`exit_quality_body`: two added keys)
- Create: `tests/analytics/test_exit_views.py`
- Modify: `tests/admin_perf/golden/analytics_exit_quality.json` (re-recorded; keys added only)

**Interfaces:**
- Consumes: `metrics.exit_reason_split(closed)`, `exit_reason_bucket(trade)`, `close_reason_text(trade)`, `r_multiple(trade)`, `_holding_days(trade)`, `EXIT_REASONS`. None of them changes. V283-2's `trade`, `big_book`, `body_bytes` in the tests.
- Produces, in `exit_views.py` (S6; V283-10 adds `move_kept` and `losers_ahead` to the same file):

```python
FOLD_SHARE = 0.03
FIRST_HOLD_EDGE_MIN = 4
def exit_steps(closed: list[dict]) -> dict              # {"steps", "net_r", "unclear"}
def unclear_exit_counts(closed: list[dict]) -> dict     # {"no_reason", "unmapped"}, never capped
def hold_histogram(closed: list[dict]) -> dict          # {"bins", "winners", "losers", "missing"}
```

- [ ] **Step 1: Write the failing tests** in `tests/analytics/test_exit_views.py`

```python
"""v283 V283-9: how the result adds up by exit, and how long trades were held."""
import datetime as dt

import pytest

from swingbot.core.analytics import exit_views, view_bodies
from swingbot.core.analytics import metrics as m
from tests.analytics.v283_book import big_book, body_bytes, trade

OPENED = dt.datetime(2026, 9, 1, 10, tzinfo=dt.timezone.utc)


def _t(i, *, r=1.0, reason="", minutes=60.0, **over):
    fields = {"strategy": "RSI", "horizon_key": "2w", "direction": "bullish", "ledger": "main",
              "entry": 100.0, "stop_loss": 95.0, "exit_price": 100.0 + 5.0 * r,
              "status": "win" if r > 0 else "loss", "legs": [], "close_reason": reason,
              "target_sources": [], "stop_sources": [], "opened_at": OPENED.isoformat(),
              "closed_at": (OPENED + dt.timedelta(minutes=minutes)).isoformat(), **over}
    return trade(i, **fields)


def _closes(*groups):
    """(count, r, reason) groups as one list with unique ids."""
    flat = [(r, reason) for count, r, reason in groups for _ in range(count)]
    return [_t(i, r=r, reason=reason) for i, (r, reason) in enumerate(flat)]


MIXED = _closes((10, 3.0, "runner_tp2"), (5, 1.0, "runner_trail"), (1, 0.5, "tp1"), (1, 0.2, "runner_be"),
                (20, -1.0, "loss"), (1, -0.4, "time_exit"), (2, 0.1, ""), (1, -0.5, "auto (price monitor)"))


# --- exit steps ----------------------------------------------------------------

def test_gains_then_losses_with_small_reasons_folded_and_unclear_kept_apart():
    out = exit_views.exit_steps(MIXED)
    assert [(s["id"], s["n"], s["total_r"]) for s in out["steps"]] == [
        ("runner_tp2", 10, 30.0), ("runner_trail", 5, 5.0), ("other_gains", 2, 0.7),
        ("stop", 20, -20.0), ("other", 3, -0.3), ("other_losses", 1, -0.4)]
    gains = out["steps"][2]
    assert gains["avg_r"] == 0.35
    assert gains["folded"] == [{"id": "tp1", "n": 1, "total_r": 0.5}, {"id": "runner_be", "n": 1, "total_r": 0.2}]
    assert out["steps"][0]["folded"] == [] and out["steps"][0]["avg_r"] == 3.0


def test_the_steps_sum_to_the_net_and_hold_every_trade():
    out = exit_views.exit_steps(MIXED)
    assert out["net_r"] == 15.0 == round(sum(s["total_r"] for s in out["steps"]), 4)
    assert sum(s["n"] for s in out["steps"]) == len(MIXED)
    split = {row["reason"]: (row["n"], row["total_r"]) for row in m.exit_reason_split(MIXED) if row["n"]}
    parts = [p for s in out["steps"] for p in (s["folded"] or [s])]
    assert {p["id"]: (p["n"], p["total_r"]) for p in parts} == split


def test_exactly_three_percent_of_the_largest_is_its_own_step():
    ids = [s["id"] for s in exit_views.exit_steps(_closes((10, 10.0, "runner_tp2"), (1, 3.0, "tp1")))["steps"]]
    assert ids == ["runner_tp2", "tp1"]


def test_a_large_loss_is_the_measure_for_small_gains_too():
    steps = exit_views.exit_steps(_closes((100, -1.0, "loss"), (1, 2.0, "tp1")))["steps"]
    assert [s["id"] for s in steps] == ["other_gains", "stop"]


def test_a_positive_unclear_step_stands_among_the_gains():
    steps = exit_views.exit_steps(_closes((2, 1.0, "tp1"), (3, 1.0, ""), (1, -1.0, "loss")))["steps"]
    assert [s["id"] for s in steps] == ["other", "tp1", "stop"]


def test_unclear_exits_split_into_no_reason_and_not_mapped_without_a_cap():
    book = _closes(*[(1, 1.0, f"odd reason {i}") for i in range(12)], (4, -1.0, ""), (1, -1.0, "  "))
    assert exit_views.unclear_exit_counts(book) == {"no_reason": 5, "unmapped": 12}
    assert exit_views.exit_steps(book)["unclear"] == {"n": 17, "no_reason": 5, "unmapped": 12}


def test_a_reason_with_no_computable_r_keeps_its_count_and_has_no_average():
    out = exit_views.exit_steps([_t(0, reason="tp1", exit_price=None, status="win")])
    assert out["steps"] == [{"id": "tp1", "n": 1, "total_r": 0.0, "avg_r": None, "folded": []}]


def test_no_trades_give_no_steps():
    assert exit_views.exit_steps([]) == {"steps": [], "net_r": 0.0,
                                         "unclear": {"n": 0, "no_reason": 0, "unmapped": 0}}


# --- hold times ------------------------------------------------------------------

@pytest.mark.parametrize("minutes,edges", [(0, (0, 4)), (3.9, (0, 4)), (4, (4, 8)), (7.9, (4, 8)),
                                           (8, (8, 16)), (1440, (1024, 2048))])
def test_bins_double_and_a_lower_edge_belongs_to_its_bin(minutes, edges):
    bins = exit_views.hold_histogram([_t(0, minutes=minutes)])["bins"]
    assert [(b["from_min"], b["to_min"]) for b in bins] == [edges]


def test_bins_run_without_a_gap_and_each_side_has_its_own_share_and_median():
    book = [_t(0, minutes=5), _t(1, minutes=6), _t(2, minutes=40),
            _t(3, r=-1.0, minutes=33), _t(4, r=-1.0, minutes=50)]
    out = exit_views.hold_histogram(book)
    assert out["bins"] == [
        {"from_min": 4, "to_min": 8, "wins": 2, "losses": 0, "win_share": 66.7, "loss_share": 0.0},
        {"from_min": 8, "to_min": 16, "wins": 0, "losses": 0, "win_share": 0.0, "loss_share": 0.0},
        {"from_min": 16, "to_min": 32, "wins": 0, "losses": 0, "win_share": 0.0, "loss_share": 0.0},
        {"from_min": 32, "to_min": 64, "wins": 1, "losses": 2, "win_share": 33.3, "loss_share": 100.0}]
    assert out["winners"] == {"n": 3, "median_min": 6.0} and out["losers"] == {"n": 2, "median_min": 41.5}
    assert out["missing"] == 0


def test_only_won_or_lost_trades_count_and_unusable_times_are_missing():
    book = [_t(0), _t(1, status="closed", close_reason="scratch exit"),
            _t(2, opened_at=None), _t(3, r=-1.0, minutes=-5)]      # closed before it opened: a broken record
    out = exit_views.hold_histogram(book)
    assert out["winners"]["n"] == 1 and out["losers"] == {"n": 0, "median_min": None}
    assert out["missing"] == 2


def test_every_trade_is_counted_past_two_thousand():
    assert exit_views.hold_histogram([_t(i) for i in range(2500)])["winners"]["n"] == 2500


def test_no_trades_give_no_bins():
    side = {"n": 0, "median_min": None}
    assert exit_views.hold_histogram([]) == {"bins": [], "winners": side, "losers": side, "missing": 0}


# --- the body ----------------------------------------------------------------------

@pytest.fixture
def no_journal(monkeypatch):
    from swingbot.core.analytics.journal import JournalStore
    monkeypatch.setattr(JournalStore, "entries", lambda self, cohort=None: [])


def test_exit_quality_gains_both_blocks_over_the_scoped_book(no_journal):
    body = view_bodies.exit_quality_body(all_raw=MIXED + [_t(900, ledger="weak")])
    assert body["exit_steps"] == exit_views.exit_steps(MIXED)
    assert body["hold_histogram"] == exit_views.hold_histogram(MIXED)
    assert set(body) >= {"exit_reasons", "unmapped_reasons", "hold_by_outcome", "hold_points", "efficiency",
                         "mae", "scatter", "coverage", "excursion", "min_cell_n"}


def test_the_new_blocks_are_small(no_journal):
    body = view_bodies.exit_quality_body(all_raw=big_book())
    assert body_bytes({key: body[key] for key in ("exit_steps", "hold_histogram")}) <= 10_000
```

- [ ] **Step 2: Run them and see them fail**

Run: `python scripts/dev/testrun.py file tests/analytics/test_exit_views.py`
Expected: FAIL, `cannot import name 'exit_views'`.

- [ ] **Step 3: Implement `exit_views.py`**

Exit steps:

- Take `n`, `total_r` and `avg_r` per reason from `exit_reason_split`, without the rows at `n` 0, so this chart and the reasons table cannot disagree.
- A reason folds when it is not `other` and `abs(total_r) < FOLD_SHARE * largest`, where `largest` is the largest `abs(total_r)` of all reasons, `other` included. With every total at 0 nothing folds.
- A total of 0 or more belongs to the gains. Order: gains largest first, `other_gains`, losses most negative first, `other_losses`; ties keep `EXIT_REASONS` order. `folded` uses the same order as its side.
- A fold's `total_r` is the rounded sum of its parts' `total_r`. Its `avg_r` is the mean over the computable R of its trades (null when none), never a mean of averages.
- `net_r` is the rounded sum of the steps' rounded `total_r`, `0.0` with no steps.
- `unclear_exit_counts` looks only at trades whose `exit_reason_bucket` is `other`: `no_reason` when `close_reason_text(trade).strip()` is empty, else `unmapped`. Do not count from `unmapped_exit_reasons`; it stops at ten rows.

Hold times:

- Minutes are `round(_holding_days(trade) * 1440, 6)`: the detour through days must not push an exact edge into the lower bin.
- Only `status` `win` or `loss` counts. No duration, or a negative one, goes to `missing`.
- Bins are `[0, 4)`, `[4, 8)`, `[8, 16)` and so on, integers, from the first to the last used bin with empty ones in between.
- Shares are percent of that side's `n`, 1 decimal, and 0.0 when the side is empty. Medians are 1 decimal, null when the side is empty.

- [ ] **Step 4: Add the two keys to `exit_quality_body`**

Import `exit_views` beside the function's other lazy imports and add to the returned dict:
`"exit_steps": exit_views.exit_steps(scoped), "hold_histogram": exit_views.hold_histogram(scoped),`. Keep `hold_points` and
its 2,000 cap: today's page still reads it until V283-37 removes it.

Run `python scripts/dev/testrun.py file <path>` for `tests/analytics/test_exit_views.py` and
`tests/analytics/test_view_bodies_misc.py`
Expected: `0 failed` in both.

- [ ] **Step 5: Re-record the one golden that gains keys**

Needs the local database: run `/replicate-prod-db` first if this session has not. `write_golden` never overwrites, so
delete the file first:

```bash
rm tests/admin_perf/golden/analytics_exit_quality.json
ADMIN_PERF_RECORD=1 python -m pytest "tests/admin_perf/test_analytics_goldens.py::test_route_matches_its_characterization_golden[analytics_exit_quality]" -q
git diff --numstat -- tests/admin_perf/golden
```

Expected: 1 passed; `--numstat` names only `analytics_exit_quality.json` with **0** deleted lines. A deleted line means an
existing value moved: fix the code, do not keep the recording.

Run `python scripts/dev/testrun.py file <path>` for `tests/admin_perf/test_analytics_goldens.py`,
`tests/admin_perf/test_prebuilt_read.py` and `tests/admin/test_api_v1_analytics.py`
Expected: `0 failed` in all three.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new function at 15 or more.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/analytics/exit_views.py swingbot/core/analytics/view_bodies.py tests/analytics/test_exit_views.py tests/admin_perf/golden/analytics_exit_quality.json
git commit -m "feat(v283): exit steps and hold-time bins in exit-quality"
```
