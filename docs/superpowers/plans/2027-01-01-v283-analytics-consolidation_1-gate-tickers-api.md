# v283 — Analytics consolidation — part 1: start gate, likely range, luck band, Tickers body and route

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2027-01-01-v283-analytics-consolidation-design.md](../specs/2027-01-01-v283-analytics-consolidation-design.md) (§ Start gate, § 1, § 3, § 6, § 7)

Global constraints, shared contracts (S1, S2, S3, S9), the **v278 assumptions** table, parallelisation and the
task ledger live in the index: [2027-01-01-v283-analytics-consolidation_0-index.md](2027-01-01-v283-analytics-consolidation_0-index.md).
Every task runs on the plan's worktree branch, after v278 release 1 is merged. Order: V283-1, V283-2, V283-3, V283-4, V283-5.

# Phase 1 — Gate and the Tickers backend

### Task V283-1: Start gate: v278 assumptions on merged code, `v283-before` screenshots

**Model:** sonnet — a gate checklist, a small screenshot-tool fix and a scripted capture; no design judgement.

**Files:**
- Modify: `scripts/dev/ui_screenshot_plan.json` (`routes`: the nine Analytics `?tab=` routes beside `insights/analytics`, which is Overview)
- Modify: `scripts/dev/ui_screenshot_diff.py` (`_check` only: it refuses every route that has a query today)
- Modify: `tests/dev/test_ui_screenshot_diff.py` (two new tests)
- Append: `.superpowers/sdd/progress.md` in the main checkout (git-ignored, never committed)
- Output, never committed: `logs/v252-shots/v283-before/`, HAR files under `logs/v252-shots/har/`

**Interfaces:**
- Consumes: the index's **v278 assumptions** table, rows B1 to B12.
- Produces: a verdict per row; `L` (number of audit routes, read by V283-17); screenshot label `v283-before` at widths 390, 640, 768, 1023, 1024, 1440 in `desk` and `navy` (read by V283-23, V283-38, V283-45).

No application code changes in this task.

- [ ] **Step 1: Run the gate**

On the worktree branch, rebased on `main`, from the repository root:

```bash
git log main --oneline --grep "v278" | head -20                                                    # B12
grep -n "V278-26" docs/superpowers/plans/*v278*_0-index.md docs/superpowers/plans/implemented/*v278*_0-index.md   # B12
git grep -n "page-toolbar\|page-scope\|page-primary" frontend/src/app/ui/page.ts                   # B1
git grep -n "sb-span-12\|sb-prose" frontend/src/styles.scss                                        # B2
git grep -n "MORE_TAB_LABEL\|more = input" frontend/src/app/ui/layout.ts                           # B3
git grep -n "ANALYTICS_PRIMARY_TABS\|moreAnalyticsTabs\|page-toolbar" frontend/src/app/workspaces/analytics/analytics.ts   # B4
git grep -n "scopeChange = output\|unitChange = output\|tuning = input\|benchmark = input" frontend/src/app/workspaces/analytics/scope-bar.ts   # B5
git grep -n "selector: 'sb-toolbar'" frontend/src/app/ui/toolbar.ts                                # B6
git grep -n "ALL_FIGURES_TITLE\|OVERVIEW_PHONE_FIGURES\|analytics-all-figures" frontend/src/app/workspaces/analytics/tabs/overview.ts   # B7
git grep -ln "gridSpans\|GRID_TABS" frontend/src/app                                               # B8
git grep -n "PRIMARY_TOP_BUDGET\|export function primaryTopProblem\|export const THEMES" frontend/scripts/layout-audit-lib.mjs   # B9
node -e "import('./frontend/scripts/layout-audit-lib.mjs').then(m=>console.log(m.ROUTES.length, m.ROUTES.filter(r=>typeof r==='string'&&r.startsWith('/insights/analytics')).length))"   # B10
git grep -n "hero = input\|phone = input" frontend/src/app/ui/stat-tile.ts                         # B11
```

| Row | Passes when |
|---|---|
| B12 | the log names the release-1 merge, and the v278 index `## Handoff` records V278-26 as done |
| B1 | all three slots, in the order toolbar, scope, primary |
| B2, B3, B9, B11 | every name in the pattern has a line |
| B4, B7 | all three names |
| B5 | four lines |
| B6 | one line |
| B8 | names `ui/testing/grid-spans.ts` and `tabs/tab-grid.spec.ts` |
| B10 | the second number is 10; the first is `L` |

Then read the two contracts a grep cannot prove: `TabBar.more` renders `button.more-item[data-id]` (B3), and the
scope bar is the only content of `[page-scope]` in `analytics.ts` (B5).

**Any mismatch stops the task `BLOCKED:`** with the command and its output. Never substitute a renamed piece: the
controller edits the table and the consuming tasks.

- [ ] **Step 2: Write the failing tests**

Append to `tests/dev/test_ui_screenshot_diff.py` (add `from types import SimpleNamespace` if it is missing):

```python
ANALYTICS_ROUTES = {"insights/analytics"} | {f"insights/analytics?tab={tab}" for tab in (
    "attribution", "execution", "edge", "pipeline", "tuning", "partials", "cancels", "rth-cf", "benchmark")}


def test_the_plan_shoots_every_old_analytics_tab():
    """v283: `v283-before` proves that no panel of the ten old tabs is lost."""
    routes = [r for r in sh.load_plan()["routes"] if r.startswith("insights/analytics")]
    assert set(routes) >= ANALYTICS_ROUTES and len(routes) == len(set(routes))


def test_check_compares_the_path_and_ignores_the_query():
    """The app may rewrite an old `?tab=`; landing on another page is still a bounce."""
    shot = sh.Shot("insights/analytics?tab=attribution", 1440, "desk", "base", None)
    sh._check(SimpleNamespace(url="http://h/insights/analytics?tab=attribution"), shot)
    sh._check(SimpleNamespace(url="http://h/insights/analytics?tab=edge"), shot)
    with pytest.raises(sh.CannotShoot, match="route bounced"):
        sh._check(SimpleNamespace(url="http://h/login?next=insights/analytics"), shot)
```

- [ ] **Step 3: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_ui_screenshot_diff.py`
Expected: FAIL in both new tests (missing routes; `route bounced` raised on the first `_check`).

- [ ] **Step 4: Make them pass**

- `ui_screenshot_plan.json`: after `"insights/analytics"`, add the nine `"insights/analytics?tab=<tab>"` strings in the test's order. Keep the file's wrapping style and every state.
- `ui_screenshot_diff.py::_check`: compare `page.url` without its query with `shot.route` without its query. Nothing else changes.

- [ ] **Step 5: Run the file again**

Run: `python scripts/dev/testrun.py file tests/dev/test_ui_screenshot_diff.py`
Expected: PASS, including `test_the_plan_covers_every_width_theme_and_variant` (its count follows the JSON).

- [ ] **Step 6: Capture `v283-before`**

Bring up the local instance: run `/replicate-prod-db`, then `npm --prefix frontend run build`, then
`python admin_ui.py` (port 1234, login from `.env`, never printed). Then, per route, record once and replay for the
second theme:

```bash
W=390,640,768,1023,1024,1440
for r in "insights/analytics" "insights/analytics?tab=attribution" "insights/analytics?tab=execution" \
         "insights/analytics?tab=edge" "insights/analytics?tab=pipeline" "insights/analytics?tab=tuning" \
         "insights/analytics?tab=partials" "insights/analytics?tab=cancels" "insights/analytics?tab=rth-cf" \
         "insights/analytics?tab=benchmark"; do
  python scripts/dev/ui_screenshot_diff.py capture --label v283-before --record-har --widths $W --only "$r" || break
  python scripts/dev/ui_screenshot_diff.py capture --label v283-before --replay-har --widths $W --only "$r" || break
done
```

Expected: each run ends on a `100% …` line and exits 0; finished shots are skipped on a restart. Open one 1440 and
one 390 image of each tab and confirm it shows that tab's own panels, not a loading state or Overview. Stop the
local instance that you started.

- [ ] **Step 7: Record the result**

Append to `.superpowers/sdd/progress.md` in the main checkout:

```markdown
## v283 start gate (V283-1, <date>)
v278 release-1 merge: <sha>. B1 to B12: all as expected. L = <number of audit routes>.
Screenshots: label v283-before, ten Analytics routes, widths 390/640/768/1023/1024/1440, desk and navy.
```

- [ ] **Step 8: Commit**

```bash
git add scripts/dev/ui_screenshot_plan.json scripts/dev/ui_screenshot_diff.py tests/dev/test_ui_screenshot_diff.py
git commit -m "test(v283): screenshot plan covers the ten old Analytics tabs"
```

### Task V283-2: Likely range of an average, and the synthetic book

**Model:** sonnet — a thin layer over an existing bootstrap with pinned values; the statistics are decided here.

**Files:**
- Create: `swingbot/core/analytics/ranges.py`
- Create: `tests/analytics/v283_book.py` (helpers, no tests)
- Test: `tests/analytics/test_ranges.py`

**Interfaces:**
- Consumes: `stats.iso_week_key`, `stats.week_sums(items, columns)`, `stats.week_cluster_bootstrap_sums(week_sums, statistic)` (10,000 draws and seed 42 are its defaults; the module is called, never edited); `variance_band._mean_of`, `variance_band.EXPR_CI_PCT` = `(2.5, 97.5)`, `variance_band.MIN_WEEKS` = 20; `calibration.berlin_entry_date(trade)`; `metrics.r_multiple(trade)`; `registry.active_rows(preferred="yfinance")`.
- Produces (S1, used by V283-4, 6, 7, 8, 11, 12):
  - `MIN_TRADES = 20`, `MIN_WEEKS_OK = variance_band.MIN_WEEKS`, `MIN_WEEKS_ROUGH = 8`
  - `class RangeItem(NamedTuple): entry_date: str; r: float`
  - `mean_range(pairs: Iterable[tuple[str | None, float | None]]) -> dict` with keys `lo, hi, n, excluded, weeks, quality`
  - `trade_pairs(trades: list[dict]) -> list[tuple[str | None, float | None]]`
  - `evidence_level(n: int) -> str`
  - `strategy_tiers() -> dict[str, str]`
- Produces (test helpers, used by every later backend task): `trade(i, **over) -> dict`, `big_book(n=2000, tickers=100, days=365) -> list[dict]`, `body_bytes(body) -> int`.

- [ ] **Step 1: Write the synthetic book**

`tests/analytics/v283_book.py`, exactly as below: later tasks pin values that depend on it. `r=` is the one keyword
that is not a trade field; `stop_loss=100.0` gives a trade with no computable R.

```python
"""v283: the synthetic closed book the new Analytics bodies are tested on."""
from __future__ import annotations

import datetime as dt
import json
import random

HORIZON_MIX = ("2w", "4w", "2m", "3m", "4m", "5m", "6m", "7m", "8m", "9m", "1w")
R_MIX = (-1.0, -1.0, -1.0, 0.37, 1.24, 3.15)
STRATEGY_COUNT = 30


def trade(i: int, **over) -> dict:
    """One closed main-ledger trade worth ``r`` (default 2.0). Any field in ``over`` wins."""
    r = over.pop("r", 2.0)
    direction = over.get("direction", "bullish")
    sign = 1 if direction == "bullish" else -1
    row = {"id": f"t{i:05d}", "ticker": "AAPL", "strategy": "RSI", "source": "strategy",
           "horizon_key": "4w", "direction": direction, "status": "win" if r > 0 else "loss",
           "ledger": "main", "entry": 100.0, "stop_loss": 100.0 - 5 * sign,
           "exit_price": 100.0 + 5 * r * sign, "shares": 10, "realized_pnl_amount": round(50 * r, 2),
           "legs": [], "opened_at": "2026-08-03T10:00:00+00:00", "closed_at": "2026-08-10T15:00:00+00:00"}
    return {**row, **over}


def big_book(n: int = 2000, tickers: int = 100, days: int = 365) -> list[dict]:
    """``n`` closes spread evenly over ``days`` from 2026-01-05, the same on every call."""
    rng = random.Random(42)
    start = dt.datetime(2026, 1, 5, 15, tzinfo=dt.timezone.utc)
    out = []
    for i in range(n):
        closed = start + dt.timedelta(days=i * days // n)
        out.append(trade(
            i, ticker=f"T{i % tickers:03d}", strategy=f"Strategy {rng.randrange(STRATEGY_COUNT):02d}",
            horizon_key=rng.choice(HORIZON_MIX), direction=rng.choice(("bullish", "bearish")),
            r=rng.choice(R_MIX), confidence_score=float(rng.randrange(40, 100)),
            opened_at=(closed - dt.timedelta(days=rng.randrange(1, 30))).isoformat(),
            closed_at=closed.isoformat()))
    return out


def body_bytes(body) -> int:
    """The size the index's memory budget is stated in."""
    return len(json.dumps(body).encode())
```

- [ ] **Step 2: Write the failing tests**

`tests/analytics/test_ranges.py`:

```python
"""v283 V283-2: the likely range of an average (spec § 6)."""
import datetime as dt
import random

import pytest

from swingbot.core.analytics import ranges
from swingbot.core.analytics.metrics import r_multiple
from swingbot.core.backtesting import registry
from tests.analytics.v283_book import big_book, body_bytes, trade

MONDAY = dt.date(2026, 1, 5)


def _weekly(weeks: int, per_week: int = 3) -> list[tuple[str, float]]:
    return [((MONDAY + dt.timedelta(weeks=i)).isoformat(), (-1.0, 2.0, 0.5)[(i + j) % 3] + i * 0.01)
            for i in range(weeks) for j in range(per_week)]


@pytest.mark.parametrize("weeks, lo, hi, quality", [
    (20, 0.5695, 0.62, "ok"), (19, 0.5647, 0.6147, "rough"), (8, 0.5188, 0.5512, "rough"),
    (7, None, None, "none")])
def test_quality_follows_the_distinct_entry_weeks(weeks, lo, hi, quality):
    assert ranges.mean_range(_weekly(weeks)) == {
        "lo": lo, "hi": hi, "n": weeks * 3, "excluded": 0, "weeks": weeks, "quality": quality}


def test_trades_of_one_week_move_together():
    """Same 100 results: one sign per week is wide, both signs in every week is a point."""
    days = [(MONDAY + dt.timedelta(weeks=i)).isoformat() for i in range(20)]
    together = ranges.mean_range([(days[i], 1.0 if i % 2 else -1.0) for i in range(20) for _ in range(5)])
    mixed = ranges.mean_range([(d, r) for d in days for r in (1.0, -1.0) * 2])
    assert (together["lo"], together["hi"]) == (-0.4, 0.4)
    assert (mixed["lo"], mixed["hi"]) == (0.0, 0.0)


def test_fewer_than_twenty_usable_trades_give_no_range():
    pairs = _weekly(19, 1) + [(None, 1.0), ("2026-06-01", None)]      # no entry date; no computable R
    assert ranges.mean_range(pairs) == {
        "lo": None, "hi": None, "n": 19, "excluded": 2, "weeks": 19, "quality": "none"}
    assert ranges.mean_range([])["n"] == 0


def test_left_out_trades_are_counted_and_change_nothing():
    clean = ranges.mean_range(_weekly(20))
    assert ranges.mean_range([*_weekly(20), (None, 9.0), ("2026-01-05", None)]) == {**clean, "excluded": 2}


def test_any_order_gives_the_same_range():
    pairs = ranges.trade_pairs(big_book(400))
    shuffled = random.Random(1).sample(pairs, len(pairs))
    assert ranges.mean_range(shuffled) == ranges.mean_range(pairs)


def test_trade_pairs_use_the_berlin_entry_day_and_the_shared_r():
    late = trade(1, opened_at="2026-08-02T22:30:00+00:00", r=1.5)         # 00:30 Berlin, 3 Aug
    assert ranges.trade_pairs([late, trade(2, opened_at=None), trade(3, stop_loss=100.0)]) == [
        ("2026-08-03", 1.5), (None, 2.0), ("2026-08-03", None)]


@pytest.mark.parametrize("n, level", [(0, "very_few"), (4, "very_few"), (5, "few"), (19, "few"), (20, "enough")])
def test_evidence_level(n, level):
    assert ranges.evidence_level(n) == level


def test_strategy_tiers_hold_pooled_strategy_rows_only(monkeypatch):
    def row(source, strategy, horizon, status, **over):
        return {"source": source, "strategy": strategy, "horizon": horizon, "status": status, **over}
    monkeypatch.setattr(registry, "load_registry", lambda: [
        row("strategy", "MACD", None, "VALIDATED"), row("strategy", "RSI", "4w", "VALIDATED"),
        row("confluence", "ALL", None, "WEAK"),
        row("strategy", "VWAP", None, "VALIDATED", data_source="alpaca")])
    assert ranges.strategy_tiers() == {"MACD": "VALIDATED"}     # no row: absent, never WEAK


def test_the_synthetic_book_is_stable_and_has_the_budget_shape():
    book = big_book()
    assert len(book) == 2000 and len({t["ticker"] for t in book}) == 100
    days = sorted(t["closed_at"][:10] for t in book)
    assert (dt.date.fromisoformat(days[-1]) - dt.date.fromisoformat(days[0])).days == 364
    assert book == big_book() and body_bytes({"a": 1}) == 8


def test_a_book_trade_has_the_r_it_was_asked_for():
    assert r_multiple(trade(1, r=-1.0)) == -1.0
    assert r_multiple(trade(2, r=1.5, direction="bearish")) == 1.5
    assert trade(3, r=-1.0)["status"] == "loss" and trade(4, r=-1.0, status="closed")["status"] == "closed"
```

- [ ] **Step 3: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/analytics/test_ranges.py`
Expected: collection error, `cannot import name 'ranges'`.

- [ ] **Step 4: Implement `ranges.py`**

The module docstring says that the range describes past results, is not an acceptance test and feeds no gate. The
algorithm, whose order of operations the pinned values depend on:

```python
def _quality(n: int, weeks: int) -> str:
    if n < MIN_TRADES or weeks < MIN_WEEKS_ROUGH:
        return "none"
    return "ok" if weeks >= MIN_WEEKS_OK else "rough"


def mean_range(pairs: Iterable[tuple[str | None, float | None]]) -> dict:
    """The 95% week-clustered bootstrap range of the mean R (spec v283 § 6)."""
    pairs = list(pairs)
    items = sorted(RangeItem(day, float(r)) for day, r in pairs if day is not None and r is not None)
    weeks = len({stats.iso_week_key(item.entry_date) for item in items})
    quality = _quality(len(items), weeks)
    lo = hi = None
    if quality != "none":
        sums = stats.week_sums(items, lambda item: (1.0, item.r))
        draws = stats.week_cluster_bootstrap_sums(sums, variance_band._mean_of)
        lo, hi = (round(float(v), 4) for v in np.percentile(draws, variance_band.EXPR_CI_PCT))
    return {"lo": lo, "hi": hi, "n": len(items), "excluded": len(pairs) - len(items),
            "weeks": weeks, "quality": quality}
```

- The sort is the canonical order: float sums are only identical when the trades arrive in one order.
- `trade_pairs`: `(berlin_entry_date(t), r_multiple(t))` per trade, in the given order.
- `evidence_level`: `"very_few"` under 5, `"few"` from 5 to 19, `"enough"` from 20.
- `strategy_tiers`: strategy to `status` for the `active_rows(preferred="yfinance")` rows whose `source` is `"strategy"` and whose `horizon` is None. A strategy without such a row is absent: `get_badge` answers WEAK for it, which would label it.

- [ ] **Step 5: Run the tests**

Run: `python scripts/dev/testrun.py file tests/analytics/test_ranges.py`
Expected: PASS. The bootstrap pin is untouched: `python scripts/dev/testrun.py file tests/backtesting/test_week_bootstrap_pin.py` passes too.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/analytics/ranges.py tests/analytics/v283_book.py tests/analytics/test_ranges.py
git commit -m "feat(v283): likely range of an average, clustered by entry week"
```

### Task V283-3: Luck band by trade count

**Model:** sonnet — one short seeded simulation whose algorithm and values are fixed below.

**Files:**
- Create: `swingbot/core/analytics/luck.py`
- Test: `tests/analytics/test_luck.py`

**Interfaces:**
- Consumes: `stats.WEEK_BOOTSTRAP_SEED` (42) and `stats.WEEK_BOOTSTRAP_RESAMPLES` (10,000) from `swingbot/core/backtesting/instrument/stats.py`.
- Produces (S2, used by V283-4):
  - `class Luck(NamedTuple): lo: float; hi: float; outside_share: float`, unrounded
  - `luck_band(rs: list[float], counts: Iterable[int]) -> dict[int, Luck]`, keys ascending; empty when there is no result or no count of at least 1
  - `side_of(value: float, luck: Luck) -> str | None`: `"above"`, `"below"` or None. The one definition of "strictly outside", for the share here and for the tickers in V283-4.

Two things a plain version gets wrong:

- **Float noise.** The same three results added in another order differ in the last digit, so a ticker that sits exactly on the edge could be named as an outlier. Outside means beyond the edge by more than `EPS` = 1e-9, in `side_of` and in the share alike.
- **Memory.** A draws × counts matrix for 2,000 trades would hold 20 million floats. One running sum of 10,000 floats is enough.

- [ ] **Step 1: Write the failing tests**

`tests/analytics/test_luck.py`:

```python
"""v283 V283-3: the spread luck alone gives an average, per trade count (spec § 3, § 6)."""
import random

import pytest

from swingbot.core.analytics.luck import Luck, luck_band, side_of

BOOK = [-1.0] * 60 + [1.5] * 25 + [4.0] * 15          # mean 0.375, skewed to the right


def test_the_band_keeps_the_skew_and_narrows_with_the_count():
    band = luck_band(BOOK, [1, 23, 100])
    assert list(band) == [1, 23, 100]
    assert (band[1].lo, band[1].hi) == (-1.0, 4.0)
    assert band[23] == pytest.approx((-0.347826, 1.173913, 0.0368), abs=1e-6)
    assert band[100] == pytest.approx((0.025, 0.725, 0.0459), abs=1e-6)
    assert band[23].hi - 0.375 > 0.375 - band[23].lo          # the longer side is the winning one


def test_outside_is_strictly_outside():
    """One trade can only be a value of the book, so no single trade is ever outside."""
    band = luck_band(BOOK, [1])[1]
    assert band.outside_share == 0.0
    assert side_of(4.0, band) is None and side_of(-1.0, band) is None
    assert side_of(4.01, band) == "above" and side_of(-1.01, band) == "below"


def test_float_noise_is_not_outside():
    assert side_of(0.1 + 0.2, Luck(-1.0, 0.3, 0.0)) is None


def test_a_book_of_winners_has_a_band_above_zero():
    band = luck_band([0.5, 1.0, 2.0] * 10, [3, 30])
    assert band[3].lo == 0.5 and band[30].lo > 0.5


def test_a_book_of_one_result_has_no_spread():
    for count, luck in luck_band([0.1] * 50, [1, 3, 7, 100]).items():
        assert luck == pytest.approx((0.1, 0.1, 0.0)), count


def test_any_order_and_any_set_of_counts_give_the_same_band():
    shuffled = random.Random(1).sample(BOOK, len(BOOK))
    assert luck_band(shuffled, [23, 5, 23]) == luck_band(BOOK, [5, 23])
    assert luck_band(BOOK, [23])[23] == luck_band(BOOK, range(1, 60))[23]


@pytest.mark.parametrize("rs, counts", [([], [1, 2]), (BOOK, []), (BOOK, [0])])
def test_nothing_to_compare_gives_no_band(rs, counts):
    assert luck_band(rs, counts) == {}
```

- [ ] **Step 2: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/analytics/test_luck.py`
Expected: collection error, `No module named 'swingbot.core.analytics.luck'`.

- [ ] **Step 3: Implement `luck.py`**

The module docstring says what the band is (the spread of the average of `n` results drawn at random, with
replacement, from the same filtered book) and its limit: it treats trades as independent, so the real spread is wider.

```python
BAND_PCT = (2.5, 97.5)
EPS = 1e-9


def side_of(value: float, luck: Luck) -> str | None:
    if value > luck.hi + EPS:
        return "above"
    return "below" if value < luck.lo - EPS else None


def _luck(means: np.ndarray) -> Luck:
    lo, hi = (float(v) for v in np.percentile(means, BAND_PCT))
    outside = (means > hi + EPS) | (means < lo - EPS)
    return Luck(lo, hi, float(outside.mean()))


def luck_band(rs: list[float], counts: Iterable[int]) -> dict[int, Luck]:
    wanted = {int(count) for count in counts if count >= 1}
    if not rs or not wanted:
        return {}
    book = np.sort(np.asarray(rs, dtype=float))                # canonical order: same book, same bytes
    rng = np.random.default_rng(stats.WEEK_BOOTSTRAP_SEED)
    running = np.zeros(stats.WEEK_BOOTSTRAP_RESAMPLES)
    out: dict[int, Luck] = {}
    for count in range(1, max(wanted) + 1):                    # every count draws, so a band never
        running += book[rng.integers(0, len(book), size=running.size)]    # depends on which were asked for
        if count in wanted:
            out[count] = _luck(running / count)
    return out
```

- [ ] **Step 4: Run the tests**

Run: `python scripts/dev/testrun.py file tests/analytics/test_luck.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/analytics/luck.py tests/analytics/test_luck.py
git commit -m "feat(v283): luck band of an average by trade count"
```

### Task V283-4: Tickers body

**Model:** sonnet — one pure body over known helpers; every rule and figure is pinned by the tests.

**Files:**
- Create: `swingbot/core/analytics/ticker_body.py`
- Test: `tests/analytics/test_ticker_body.py`

**Interfaces:**
- Consumes: `ranges.evidence_level(n)` (V283-2); `luck.luck_band(rs, counts)`, `luck.side_of(value, luck)` (V283-3); `view_bodies.scoped_closed(scope, *, all_raw=None) -> list[dict]` (scoped closed trades, money in the account currency; loads the book once); `scope.echo(scope, n)`; `metrics.r_multiple(trade)`, `metrics.win_rate(trades)`; test helpers `trade`, `big_book`, `body_bytes` from `tests/analytics/v283_book.py`.
- Produces (S3, used by V283-5, V283-12 and, as JSON, V283-13, 21, 22): `tickers_body(scope: BookScope, *, all_raw: list[dict] | None = None) -> dict`.

- [ ] **Step 1: Write the failing tests**

`tests/analytics/test_ticker_body.py`:

```python
"""v283 V283-4: one row per ticker, the evidence behind it, and the luck band (spec § 3, § 7)."""
import json
import random

import pytest

from swingbot.core.analytics import page_bodies
from swingbot.core.analytics.scope import BookScope
from swingbot.core.analytics.ticker_body import tickers_body
from tests.analytics.v283_book import big_book, body_bytes, trade


@pytest.fixture(autouse=True)
def halved_money(monkeypatch):
    """Stands in for the FX conversion (no store read); halving proves the copies are used."""
    def convert(rows):
        return [{**t, "realized_pnl_amount": None if t["realized_pnl_amount"] is None
                 else t["realized_pnl_amount"] / 2} for t in rows]
    monkeypatch.setattr(page_bodies, "to_account_currency", convert)


def _book(results: dict[str, list[float]]) -> list[dict]:
    pairs = [(ticker, r) for ticker, rs in results.items() for r in rs]
    return [trade(i, ticker=ticker, r=r) for i, (ticker, r) in enumerate(pairs)]


def _body(book, scope=BookScope()):
    return tickers_body(scope, all_raw=book)


def _rows(body):
    return {row["ticker"]: row for row in body["rows"]}


def test_a_row_carries_its_figures_unblanked_under_twenty_trades():
    book = [trade(1, r=2.0, closed_at="2026-08-10T15:00:00+00:00"),
            trade(2, r=-1.0, closed_at="2026-08-12T15:00:00+00:00", direction="bearish"),
            trade(3, r=0.5, closed_at="2026-08-12T19:00:00+00:00", status="closed")]
    assert _body(book)["rows"] == [{
        "ticker": "AAPL", "n": 3, "n_r": 3, "wins": 1, "losses": 1, "total_r": 1.5, "total_pnl": 37.5,
        "avg_r": 0.5, "win_rate": 50.0, "long_r": 2.5, "short_r": -1.0, "last_close": "2026-08-12",
        "evidence": "very_few", "outside": None, "cum": [["2026-08-10", 2.0], ["2026-08-12", 1.5]]}]


def test_rows_run_best_to_worst_and_an_unknown_total_is_last():
    book = _book({"LOW": [-1.0], "TIEB": [1.0], "TIEA": [1.0], "TOP": [3.0]})
    book.append(trade(90, ticker="OLD", stop_loss=100.0))                # no computable R
    body = _body(book)
    assert [row["ticker"] for row in body["rows"]] == ["TOP", "TIEA", "TIEB", "LOW", "OLD"]
    old = body["rows"][-1]
    assert (old["n"], old["n_r"], old["total_r"], old["avg_r"], old["long_r"], old["cum"]) == (
        1, 0, None, None, None, [])
    assert old["wins"] == 1 and old["outside"] is None                   # still counted as a trade
    assert body["n"] == 5 == sum(row["n"] for row in body["rows"])


def test_the_running_total_ends_on_the_total_even_with_an_undated_close():
    row = _body([trade(1, r=1.0, closed_at=None), trade(2, r=2.0)])["rows"][0]
    assert row["cum"] == [["2026-08-10", 3.0]] and row["total_r"] == 3.0


def test_unknown_money_is_null_and_a_part_known_sum_adds_what_it_knows():
    rows = _rows(_body([trade(1, ticker="X", realized_pnl_amount=None),
                        trade(2, ticker="Y", realized_pnl_amount=None), trade(3, ticker="Y", r=1.0)]))
    assert rows["X"]["total_pnl"] is None and rows["Y"]["total_pnl"] == 25.0


@pytest.mark.parametrize("totals, ahead, best, worst", [
    (range(-4, 5), 4, 10.0, -10.0),                  # nine: five best (4..0), four worst
    (range(-5, 7), 6, 20.0, -15.0),                  # twelve: five and five
    ([2], 1, 2.0, None)])
def test_the_best_and_worst_five_never_count_a_ticker_twice(totals, ahead, best, worst):
    body = _body(_book({f"T{i:02d}": [float(v)] for i, v in enumerate(totals)}))
    assert body["summary"] == {"ahead": ahead, "tickers": len(totals), "best5_r": best, "worst5_r": worst}


def test_tickers_outside_the_luck_band_are_marked_and_counted():
    body = _body(_book({"HOT": [2.0] * 30, "AVG": [2.0, -1.0] * 15, "COLD": [-1.0] * 30}))
    assert {t: row["outside"] for t, row in _rows(body).items()} == {"HOT": "above", "AVG": None, "COLD": "below"}
    assert body["luck"] == {"band": [{"n": 30, "lo": 0.0, "hi": 1.0}], "outside_n": 2, "chance_n": 0.1}


def test_equal_tickers_are_never_outside():
    luck = _body(_book({"A": [1.1] * 3, "B": [1.1] * 7}))["luck"]
    assert [point["n"] for point in luck["band"]] == [3, 4, 5, 6, 7]     # own counts, then between
    assert luck["outside_n"] == 0 and luck["chance_n"] == 0.0


def test_the_band_holds_every_own_count_and_at_most_forty_between():
    counts = {"A": 1, "B": 7, "C": 150}
    band = _body(_book({t: ([1.0, -1.0] * n)[:n] for t, n in counts.items()}))["luck"]["band"]
    ns = [point["n"] for point in band]
    assert ns == sorted(set(ns)) and set(counts.values()) <= set(ns) and len(ns) <= 43


def test_a_filter_to_one_ticker_or_to_winners_still_reads():
    one = _body(_book({"ONLY": [1.0, -1.0, 2.0]}))
    assert one["luck"] is None and one["summary"]["worst5_r"] is None and len(one["rows"]) == 1
    unusable = [*_book({"ONLY": [1.0]}), trade(9, ticker="OLD", stop_loss=100.0)]
    assert _body(unusable)["luck"] is None                               # one ticker with a computable R
    winners = _body(_book({"A": [1.0, 2.0], "B": [3.0]}))
    assert winners["summary"]["ahead"] == 2 and all(p["lo"] > 0 for p in winners["luck"]["band"])


def test_an_empty_book_has_no_rows_and_no_zeros():
    body = _body([])
    assert body["rows"] == [] and body["luck"] is None and body["n"] == 0
    assert body["summary"] == {"ahead": 0, "tickers": 0, "best5_r": None, "worst5_r": None}


def test_the_scope_filters_and_is_echoed():
    book = [trade(1), trade(2, ledger="weak"), trade(3, status="open", closed_at=None),
            trade(4, direction="bearish")]
    body = _body(book, BookScope(direction="bullish"))
    assert body["n"] == 1 and body["scope"]["direction"] == "bullish" and body["scope"]["ledger"] == "main"


def test_any_order_gives_the_same_bytes_inside_the_size_cap():
    book = big_book()
    body = _body(book)
    assert json.dumps(_body(random.Random(1).sample(book, len(book)))) == json.dumps(body)
    assert body["n"] == 2000 and len(body["rows"]) == 100
    assert body_bytes(body) <= 100_000                                   # index § Memory budget
```

- [ ] **Step 2: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/analytics/test_ticker_body.py`
Expected: collection error, `No module named 'swingbot.core.analytics.ticker_body'`.

- [ ] **Step 3: Implement `tickers_body`**

Call `view_bodies.scoped_closed` through the module, so the book is read once and tests can replace the conversion.
Group by `str(ticker or "Unknown")`, build a row per group, sort, then add the summary and the luck block, each in
its own helper. What the contract leaves open:

- **Order inside a ticker:** by `closed_at` (missing first), then `str(id)`. The running total adds in this order; `total_r`, `avg_r` and the luck input sum the R values sorted ascending, so the book's order never changes a byte.
- **Closing day** is `closed_at[:10]`, as in `metrics.in_date_range` and the rolling series. `cum` holds one point per closing day on which a trade with a computable R closed. An undated close adds to the running total and gets no point, so the last point always equals `total_r`.
- **`evidence`** is `evidence_level(n)`, the trade count the table shows.
- **`win_rate`** is `metrics.win_rate` rounded to 1 decimal. R is rounded to 4 decimals, money to 2.
- **`total_pnl`** sums the known amounts and is null when none is known (an amount is null when its currency has no rate).
- **`long_r` / `short_r`** sum the `bullish` / `bearish` trades with a computable R, null when there is none.
- **Summary:** of `m` rows with a computable R, `best5_r` sums the first `min(5, (m + 1) // 2)` and `worst5_r` the last `min(5, m // 2)`, null when that is none. `ahead` counts totals above zero; `tickers` counts all rows.
- **Luck:** null under two tickers with a computable R. The counts are each ticker's `n_r` plus the 40 inner points of `np.linspace(min, max, 42)` rounded to whole numbers, as a set. `outside` is `side_of` of the unrounded average at the ticker's own `n_r`. `chance_n` is the sum over those tickers of `outside_share` at their own count, rounded to 1 decimal. `band` is ascending by `n`, `lo` and `hi` rounded to 4.

- [ ] **Step 4: Run the tests**

Run: `python scripts/dev/testrun.py file tests/analytics/test_ticker_body.py`
Expected: PASS. If the size test fails, stop and report it: the shape changes with the controller, never the cap.

- [ ] **Step 5: Check complexity**

Run: `python scripts/dev/complexity_gate.py`
Expected: no new entry; every function in the three new modules is below 15.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/analytics/ticker_body.py tests/analytics/test_ticker_body.py
git commit -m "feat(v283): tickers body ranks every ticker with its evidence and luck band"
```

### Task V283-5: `/analytics/tickers` route, prebuilt default view

**Model:** sonnet — wiring by a fixed recipe over many small files; the pin tests name any file missed.

**Files:**
- Modify: `swingbot/admin/api_v1/analytics.py` (new view after `analytics_exit_quality`)
- Modify: `swingbot/admin/api_v1/prebuilt_read.py` (`_SCOPED_ROUTES`)
- Modify: `swingbot/core/analytics/prebuilt_views.py` (`_book_views`, module docstring)
- Modify: `swingbot/core/analytics/admin_snapshots.py` (`SNAPSHOT_ROUTES`)
- Modify: `swingbot/core/marketdata/shared/admin_refresh.py` (`_SNAPSHOT_KEY`)
- Modify: `docs/superpowers/results/2026-10-29-v204-measure-first.md` (one verdict line, parsed by a test)
- Modify: `scripts/ops/admin_endpoint_timing.py` (`analytics_endpoints`)
- Modify, tests: `tests/admin/access_expectations.py`, `tests/admin/test_api_v1_analytics.py`, `tests/admin_perf/analytics_endpoints.py`, `tests/admin_perf/test_prebuilt_read.py`, `tests/admin_perf/test_conditional_routes.py`, `tests/admin_perf/test_prebuilt_etag.py`, `tests/admin_perf/test_read_scope_routes.py`, `tests/admin_snapshots/test_build_analytics.py`, `tests/admin_snapshots/test_prebuilt_views.py`, `tests/scripts/test_admin_endpoint_timing.py`
- Create: `tests/admin_perf/golden/analytics_tickers.json` (recorded, not written by hand)

**Interfaces:**
- Consumes: `ticker_body.tickers_body(scope, *, all_raw=None) -> dict` (V283-4).
- Produces (S9): `GET /api/v1/analytics/tickers`, viewer access, all `BookScope` parameters, Flask endpoint `api_v1.analytics_tickers`; snapshot key `analytics.tickers`, variant `""`, inputs `{"trades", "fx"}`, rank 22, default scope only.
- Produces: the **registration recipe** of step 4, which V283-24 (edge, trend) and V283-39 (overview) repeat.

These tests reach Postgres: run `/replicate-prod-db` first unless a sibling task already did in this session.

- [ ] **Step 1: Write the failing route tests**

In `tests/admin/test_api_v1_analytics.py`, add `"/api/v1/analytics/tickers"` to `_PATHS` (covers login and the empty
store) and, after `test_exit_quality_is_scoped_and_echoes`:

```python
def test_tickers_is_scoped_and_never_blanks_a_small_ticker(seed_trades, logged_in):
    seed_trades(trades=[
        _closed("a" * 16),                                                   # entry 101, stop 95, exit 108
        _closed("b" * 16, ticker="MSFT", status="loss", exit_price=95.0, realized_pnl_amount=-60.0),
        _closed("c" * 16, ticker="NVDA", closed_at="2026-07-01T15:00:00+00:00"),
    ])
    body = logged_in.get("/api/v1/analytics/tickers?from=2026-08-01").get_json()
    assert body["n"] == 2 and body["scope"]["from"] == "2026-08-01"
    assert [(r["ticker"], r["total_r"]) for r in body["rows"]] == [("AAPL", 1.1667), ("MSFT", -1.0)]
    first = body["rows"][0]
    assert (first["avg_r"], first["win_rate"], first["evidence"]) == (1.1667, 100.0, "very_few")
    assert first["cum"] == [["2026-08-04", 1.1667]]
    assert body["summary"] == {"ahead": 1, "tickers": 2, "best5_r": 1.1667, "worst5_r": -1.0}
    assert [point["n"] for point in body["luck"]["band"]] == [1] and body["luck"]["outside_n"] == 0


def test_tickers_rejects_an_unknown_parameter(seed_trades, logged_in):
    seed_trades()
    assert_error(logged_in.get("/api/v1/analytics/tickers?sort=r"), "invalid", 400)
```

- [ ] **Step 2: Move the pins**

| File | Change |
|---|---|
| `tests/admin/access_expectations.py` | `"/analytics/tickers"` in `_VIEWER_GET`, after `"/analytics/strategies"` |
| `tests/admin_perf/analytics_endpoints.py` | `"analytics_tickers": "/api/v1/analytics/tickers"` in `ANALYTICS_ENDPOINTS`, after `analytics_heat_grid` |
| `tests/scripts/test_admin_endpoint_timing.py` | `len(both) == 23` becomes `24` |
| `tests/admin_perf/test_prebuilt_read.py` | `"/api/v1/analytics/tickers": "analytics.tickers"` in `CASES`; the URL in the parameter list of `test_a_hit_loads_no_trade_plan_or_journal_table` |
| `tests/admin_perf/test_prebuilt_etag.py` | the URL in `URLS` |
| `tests/admin_perf/test_conditional_routes.py` | `"api_v1.analytics_tickers": "analytics.tickers"` in `PREBUILT_ROUTE_KEYS` |
| `tests/admin_perf/test_read_scope_routes.py` | `"analytics_tickers"` in `ANALYTICS_GETS` |
| `tests/admin_snapshots/test_build_analytics.py` | `"analytics.tickers"` in `ROUTES` |
| `tests/admin_snapshots/test_prebuilt_views.py` | in `_expected_keys`, `"analytics.tickers"` directly after `"analytics.heat_grid"`; the new test below |

```python
def test_tickers_is_prebuilt_for_the_default_scope_only():
    """v283 S9: money is in the account currency, so FX is an input."""
    spec = pv.view_for("analytics.tickers", scope=BookScope())
    assert (spec.key, spec.variant, spec.cost_rank) == ("analytics.tickers", "", 22)
    assert spec.inputs == {"trades", "fx"}
    assert pv.view_for("analytics.tickers", scope=BookScope(ledger="both")) is None
```

- [ ] **Step 3: Run two files to see them fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_analytics.py`
Expected: FAIL, the new path answers 404.
Run: `python scripts/dev/testrun.py file tests/admin_snapshots/test_prebuilt_views.py`
Expected: FAIL, `view_for` returns None and the key list differs.

- [ ] **Step 4: Register the view — the recipe V283-24 and V283-39 repeat**

1. `swingbot/admin/api_v1/analytics.py` (import `ticker_body` beside `view_bodies`):

```python
@api_v1.route("/analytics/tickers", methods=["GET"])
@require_auth
@prebuilt_read.etagged("analytics.tickers")
@single_flight.flight
@read_scope
def analytics_tickers():
    """Every ticker ranked by total R, with its evidence level and the luck band (spec v283 § 3)."""
    scope = _scope()
    return jsonify(prebuilt_read.serve("analytics.tickers",
                                       lambda: ticker_body.tickers_body(scope), scope=scope))
```

2. `prebuilt_read._SCOPED_ROUTES`: add `"analytics.tickers"`.
3. `admin_refresh._SNAPSHOT_KEY`: add `tickers` to the group `analytics\.(?:heat_grid|variance_band|exit_quality|cancel_precision)`.
4. `admin_snapshots.SNAPSHOT_ROUTES`: add `"analytics.tickers"`.
5. `prebuilt_views._book_views`, directly after the heat grid so that the list stays cheapest first:

```python
    out.append(_spec("analytics.tickers", "", {"trades", "fx"},
                     functools.partial(ticker_body.tickers_body, book), 22, book))
```

   and one line in the module docstring's list: the tickers over the whole main book, reading trades and FX.
6. `docs/superpowers/results/2026-10-29-v204-measure-first.md`, at the end of the `## v250 prebuilt views` list:

```markdown
- `analytics.tickers`: **snapshot** (v283, `2027-01-01-v283-analytics-consolidation`, V283-5)
```

7. `scripts/ops/admin_endpoint_timing.py::analytics_endpoints`: `"analytics_tickers": "/api/v1/analytics/tickers"`, after `analytics_heat_grid`.
8. The pins of step 2, for the new key.

`ticker_body` is imported from core only; the refresher must never import `swingbot.admin`.

- [ ] **Step 5: Record the golden, once**

```bash
ADMIN_PERF_RECORD=1 python -m pytest "tests/admin_perf/test_analytics_goldens.py::test_route_matches_its_characterization_golden[analytics_tickers]" -q -n 0
git status --short tests/admin_perf/golden
```

Expected: 1 passed; the status shows exactly `?? tests/admin_perf/golden/analytics_tickers.json`. Open it: at least
two tickers (`AAPL`, `SAP.DE`), `luck` not null, and `sum(rows.n)` equal to `n`. A wrong figure means the body is
fixed and the unrecorded file deleted and recorded again before the commit. No other golden may change, and
`analytics_by_dimension_*.json` never.

- [ ] **Step 6: Run the touched files**

```bash
for f in tests/admin/test_api_v1_analytics.py tests/admin/test_access_contract.py \
         tests/admin_perf/test_analytics_goldens.py tests/admin_perf/test_analytics_loads.py \
         tests/admin_perf/test_prebuilt_read.py tests/admin_perf/test_prebuilt_etag.py \
         tests/admin_perf/test_conditional_routes.py tests/admin_perf/test_read_scope_routes.py \
         tests/admin_snapshots/test_build_analytics.py tests/admin_snapshots/test_prebuilt_views.py \
         tests/admin_snapshots/test_fingerprint_coverage.py tests/scripts/test_admin_endpoint_timing.py; do
  python scripts/dev/testrun.py file "$f" || break
done
```

Expected: every file passes, none skipped. `test_fingerprint_coverage.py` builds the new key by itself and proves
that it reads only `trades` and `fx`; `test_analytics_loads.py` proves that the book is loaded once.

- [ ] **Step 7: Commit**

```bash
git add swingbot/admin/api_v1/analytics.py swingbot/admin/api_v1/prebuilt_read.py \
        swingbot/core/analytics/prebuilt_views.py swingbot/core/analytics/admin_snapshots.py \
        swingbot/core/marketdata/shared/admin_refresh.py scripts/ops/admin_endpoint_timing.py \
        docs/superpowers/results/2026-10-29-v204-measure-first.md tests/admin tests/admin_perf \
        tests/admin_snapshots tests/scripts/test_admin_endpoint_timing.py
git commit -m "feat(v283): /analytics/tickers, prebuilt for the default scope"
```

### Task V283-5b: The updates poll skips rows of views that no longer exist

**Model:** sonnet — one line on a route every open page polls.

**Files:**
- Modify: `swingbot/admin/api_v1/market_updates.py` (`_changed_snapshot_keys`)
- Modify: `tests/admin_snapshots/test_market_updates_snapshots.py`

**Interfaces:**
- Consumes: `admin_refresh.is_snapshot_key(key) -> bool` (exists).
- Produces: a poll that is safe when a release removes a view (V283-37) or is rolled back after adding one.

A stored row outlives its view. `_changed_snapshot_keys` passes every changed row's key to `snapshot_mark_key`, which
raises for a key it does not know, so one leftover row fails the whole poll for a tab that last asked before that row's
last write. It ships in release 1 so that it is live before release 2 removes the heat grid. Rolling release 1 itself
back to the version before it is not covered: such a tab needs one reload.

- [ ] **Step 1: Write the failing test** in `tests/admin_snapshots/test_market_updates_snapshots.py`, after `test_snapshot_store_failure_fails_open`

```python
def test_a_row_left_by_a_removed_view_never_breaks_the_poll(on_client, market, snapshot_store, changes):
    """v283: a stored row outlives its view; a tab that slept through the deploy still asks from before its last write."""
    for key in ("analytics.retired_view", "risk"):
        row = snapshot_row(key, {}, age_s=30)
        snapshot_store.rows[key] = row
        snapshot_store.changed.append({k: row[k] for k in ("key", "computed_at", "stale_inputs", "updated_at")})
    response = on_client.get("/api/v1/market/updates", query_string=SINCE)
    assert response.status_code == 200
    assert [item["key"] for item in response.get_json()["snapshots"]] == ["risk"]
```

- [ ] **Step 2: Run it to see it fail**

Run: `python scripts/dev/testrun.py file tests/admin_snapshots/test_market_updates_snapshots.py`
Expected: FAIL on the new test only, because of `not a snapshot key: 'analytics.retired_view'`.

- [ ] **Step 3: Guard the stored rows**

In `_changed_snapshot_keys`, take from `changed_since(since)` only rows whose key passes `admin_refresh.is_snapshot_key`.
The docstring says that a row can outlive its view. The marks need nothing: `snapshot_key_of` already returns None.

- [ ] **Step 4: Run the tests**

Run the command of Step 2, then `python scripts/dev/testrun.py file tests/admin_market/test_market_updates.py`.
Expected: `0 failed` in both.

- [ ] **Step 5: Commit**

```bash
git add swingbot/admin/api_v1/market_updates.py tests/admin_snapshots/test_market_updates_snapshots.py
git commit -m "fix(admin): the updates poll skips rows of views that no longer exist"
```
