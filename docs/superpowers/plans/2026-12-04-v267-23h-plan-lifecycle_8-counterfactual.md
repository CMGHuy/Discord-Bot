# v267 — 23h plan lifecycle, part 8: RTH counterfactual (V267-24..V267-27)

**Spec:** [2026-12-04-v267-23h-plan-lifecycle-design.md](../specs/2026-12-04-v267-23h-plan-lifecycle-design.md)

Global constraints, Review Focus, parallelisation and the task ledger live in
the index, [`2026-12-04-v267-23h-plan-lifecycle_0-index.md`](2026-12-04-v267-23h-plan-lifecycle_0-index.md);
every task here implicitly includes them, and the index's `## Handoff`
decisions are fixed. This part builds the measurement half of spec § 6:
every plan issued under v267 is replayed on completed RTH daily bars under
today's model (`exit_sim_v2`, net instrument `resolve("v2")`), and the row is
written once, when that walk terminates (V267-24); the refresher runs the
replay once per completed session (V267-25); the live arm and the replay are
paired, the union population is drawn and the pre-registered week-clustered
bootstrap decides once at N = 100 (V267-26); the admin API serves both arms
for the Insights tab of part 9 (V267-27).

**Definitions every task here uses** (Handoff interpretations, fixed):

- *v267 plan*: a stored plan with `ext_eligible is not None` (V267-17/V267-18
  stamp every issue path). Plans issued before v267 have no counterfactual
  and no pair.
- *Signal bar*: the daily bar dated `plan.created_at[:10]` (the creating
  bar's date, `plan_types.py:25`); the replay starts at its index.
- *Counterfactual R*: the replay's own `ExitResult.r_total` (net, through
  `costs.book` once inside `exit_sim_v2._booked`); unfilled → `0.0`.
- *Live R*: `plan.net_r_total` (V267-15, planned risk, net once through
  `net_r_legs`); a live arm that never went ACTIVE scores `0.0`.
- *Live terminal*: status `CLOSED` or `CANCELLED`. *Pair complete*: live
  terminal, live R known, and a `plan_rth_cf` row present.
- *Sampled pair*: `plan.fill_print["sampled"] is True` or
  `plan.exit_print["sampled"] is True` (spec § 2): reported, never in the CI.
- *Union population* (`in_population`): the live fill or exit session is set
  and is not `"regular"`, or the arms disagree on whether the plan filled.

**Test helpers reused:** `tests/helpers.make_ohlcv` (business-day index from
2024-01-02), `tests/backtesting/test_pullback_dryup_witness.pin_code_defaults`
(autouse in every replay test, as in `tests/planning/test_exit_sim_v2_entry.py`),
`tests/refresher/test_benchmarks_step.py` (the `_ctx` shape), `tests/store_seed.seed_store`.

# Phase: RTH counterfactual

### Task V267-24: RTH counterfactual replay, written on termination

**Model:** opus — termination rules over the replay's walk decide which rows the one-shot verdict ever sees; a wrong rule biases the pre-registration silently.

**Files:**
- Create: `swingbot/core/analytics/rth_counterfactual.py`
- Test: `tests/analytics/test_rth_counterfactual.py` (create; suite `analytics`)

**Interfaces:**
- Consumes:
  - V267-3: `TradePlanV2.ext_eligible`; `swingbot.core.db.repositories.plan_rth_cf.plan_rth_cf_repo() -> PlanRthCfRepository` with `write_once(row: dict, *, conn=None) -> bool` (refuses a second row for a plan, returns False) and `plan_ids(*, conn=None) -> set[str]`; a row is `{plan_id, rth_cf_filled, rth_cf_outcome, rth_cf_net_r, terminated_at (tz-aware datetime), replay_version, doc}`.
  - Existing: `exit_sim_v2.simulate_exit_v2(df, signal_index, plan, instrument, *, scale_out=False, max_holding_days=None, touch_fill=False) -> ExitResult` (`exit_sim_v2.py:437`); `exit_sim.ExitResult` (`outcome, runner_outcome, entry_index, exit_index, entry_price, r_total, legs, cancel_reason`); `exit_sim._hold_cap_bars(plan, max_holding_days) -> int` (`exit_sim.py:836`); `strategy_types.HORIZONS[hk]["max_holding_days"]`; `contract.resolve("v2")`; `strategy_pass.completed_frame(df, now)` (v266 body: rows up to the NY date of `last_regular_close(now)`); `PlanStore().all() -> list[TradePlanV2]`; `swallowed(log, tag, exc, msg, *args, level=...)`.
- Produces (consumed by V267-25, V267-26):
  - `REPLAY_VERSION = "v267-1"`; `INSTRUMENT = resolve("v2")` (net).
  - `signal_index(df, plan) -> int | None` — position of the bar dated `plan.created_at[:10]`; None when absent or the frame is empty.
  - `replay(plan, df) -> ExitResult` — `simulate_exit_v2` on a fresh PENDING copy; ValueError without a signal bar; the passed plan is never mutated.
  - `cf_terminated(result, n_bars: int, signal_index: int, plan) -> bool`.
  - `cf_row(plan, df, now) -> dict | None` — the repository row once terminated, else None; reads `completed_frame(df, now)` only.
  - `run_pending(now: datetime, *, frame_fn=None, store=None, repo=None) -> int` — rows written this call.

**Rules this task fixes (spec § 6, no-lookahead):**
- The replay is today's model end to end: `simulate_exit_v2` with the net v2
  instrument (Open[t+1] market fills and their gap cancel, limit and stop
  entries, breakeven, chandelier, giveback, time exit), frictions booked once
  inside `exit_sim_v2._booked`. No second copy of any fill rule here.
- Only completed RTH daily bars: `completed_frame(df, now)` before anything
  reads the frame. The forming bar never decides a row.
- Terminated means a further bar cannot change the result:
  - unfilled (`entry_index is None` or outcome `not_triggered`): the entry
    window's last bar is in the data: `n_bars - 1 >= signal_index + window`,
    `window = 1` for `entry_type == "market"`, else `plan.expiry_bars`
    (`params.DEFAULT_EXPIRY_BARS` when None). An invalidated stop entry waits
    out its window too: same row, a little later, never a different one.
  - `no_trade` (zero risk): terminated.
  - filled: every exit except a data-capped timeout is final. A timeout
    (outcome `timeout`, or `runner_outcome == "runner_timeout"`) is final only
    when `entry_index + cap <= n_bars - 1`, `cap = _hold_cap_bars(plan,
    HORIZONS[plan.horizon_key]["max_holding_days"])`.
- Written once: `run_pending` skips every plan already in `repo.plan_ids()`,
  and `write_once` refuses a second row. A pending walk writes nothing.
- One failure never stops the run: a frame error skips that ticker (tag
  `analytics.rth_cf.frame`), a replay error skips that plan (tag
  `analytics.rth_cf.plan`), both at WARNING.

- [ ] **Step 1: Write the failing tests** in `tests/analytics/test_rth_counterfactual.py`

```python
"""v267 V267-24: the RTH counterfactual arm -- replayed on completed daily bars
under today's model, net of frictions once, written only once its walk terminates."""
import dataclasses
from datetime import datetime, timezone

import pytest

from swingbot.core.analytics import rth_counterfactual as cf
from swingbot.core.backtesting.instrument import costs
from swingbot.core.backtesting.instrument.contract import ZERO_COSTS, resolve
from swingbot.core.infra import swallowed as sw
from swingbot.core.market.strategy_types import HORIZONS
from swingbot.core.planning import exit_sim_v2
from swingbot.core.planning.exit_sim import ExitResult, _hold_cap_bars
from swingbot.core.planning.plan_types import PlanStatus, TradePlanV2
from tests.backtesting.test_pullback_dryup_witness import pin_code_defaults
from tests.helpers import make_ohlcv

UTC = timezone.utc
V2 = resolve("v2")
FREE = dataclasses.replace(V2, cost_model=ZERO_COSTS)
SIGNAL = (100.0, 100.5, 99.5, 100.0)     # 2024-01-02, the signal bar
FILL = (100.5, 101.0, 100.0, 100.8)      # a market plan fills at this open
FLAT = (100.6, 101.0, 100.2, 100.6)      # touches neither stop, target nor breakeven
STOP = (99.0, 99.5, 94.0, 94.5)          # trades through the 95 stop
AFTER = datetime(2024, 1, 10, 22, 0, tzinfo=UTC)   # long after every frame here


@pytest.fixture(autouse=True)
def _pinned(monkeypatch):
    pin_code_defaults(monkeypatch)


def _plan(**kw):
    base = dict(plan_id="p1", ticker="T", created_at="2024-01-02", source="strategy",
                strategy="Probe", horizon_key="4w", direction="bullish", entry_type="market",
                trigger_price=100.0, entry_price=None, expiry_bars=3, stop_loss=95.0,
                tp1=110.0, tp1_fraction=1.0, tp2=None, breakeven_trigger_fraction=0.5,
                trail_atr_mult=1.0, quality_score=0, quality_breakdown=[], badge="WEAK",
                badge_stats={}, status=PlanStatus.PENDING, status_history=[],
                ext_eligible=True)
    base.update(kw)
    return TradePlanV2(**base)


class FakeStore:
    def __init__(self, plans):
        self.plans = plans

    def all(self):
        return list(self.plans)


class FakeRepo:
    def __init__(self, done=()):
        self.rows = {plan_id: {"plan_id": plan_id} for plan_id in done}

    def plan_ids(self):
        return set(self.rows)

    def write_once(self, row):
        if row["plan_id"] in self.rows:
            return False
        self.rows[row["plan_id"]] = row
        return True


def test_signal_index_is_the_created_at_bar():
    df = make_ohlcv([SIGNAL, FILL, FLAT])
    assert cf.signal_index(df, _plan()) == 0
    assert cf.signal_index(df, _plan(created_at="2024-01-03")) == 1
    assert cf.signal_index(df, _plan(created_at="2023-12-29")) is None
    assert cf.signal_index(df.iloc[:0], _plan()) is None


def test_the_replay_is_exit_sim_v2_on_a_fresh_pending_copy():
    df = make_ohlcv([SIGNAL, FILL, STOP])
    live = _plan(status=PlanStatus.CLOSED, working_stop=97.0,
                 status_history=[{"status": "ACTIVE", "reason": "market_entry", "at": "t0"}],
                 legs_realized=[{"fraction": 1.0, "exit_price": 94.0}])
    expected = exit_sim_v2.simulate_exit_v2(df, 0, _plan(), V2)
    got = cf.replay(live, df)
    assert (got.outcome, got.entry_index, got.exit_index) == (expected.outcome, 1, 2)
    assert got.r_total == pytest.approx(expected.r_total)
    assert live.status == PlanStatus.CLOSED and live.working_stop == 97.0   # never mutated
    with pytest.raises(ValueError):
        cf.replay(_plan(created_at="2023-12-29"), df)


def test_rth_cf_net_r_equals_the_replay_and_books_frictions_once():
    df = make_ohlcv([SIGNAL, FILL, STOP])
    row = cf.cf_row(_plan(), df, AFTER)
    assert (row["plan_id"], row["rth_cf_filled"], row["rth_cf_outcome"]) == ("p1", True, "loss")
    assert row["rth_cf_net_r"] == pytest.approx(cf.replay(_plan(), df).r_total)
    gross = exit_sim_v2.simulate_exit_v2(df, 0, _plan(), FREE)
    once, _ = costs.book(V2.cost_model, direction="bullish", entry_price=gross.entry_price,
                         stop_loss=95.0, legs=[{"fraction": 1.0, "reason": "stop", "kind": "stop",
                                                "exit_price": gross.legs[0]["exit_price"]}])
    assert row["rth_cf_net_r"] == pytest.approx(once)
    assert once < gross.r_total                      # net, and netted exactly once


def test_an_unfilled_limit_scores_zero_once_its_window_has_passed():
    plan = _plan(entry_type="limit", trigger_price=98.0, expiry_bars=2, stop_loss=93.0)
    assert cf.cf_row(plan, make_ohlcv([SIGNAL, FLAT]), AFTER) is None        # window still open
    row = cf.cf_row(plan, make_ohlcv([SIGNAL, FLAT, FLAT]), AFTER)
    assert (row["rth_cf_filled"], row["rth_cf_net_r"]) == (False, 0.0)
    assert row["rth_cf_outcome"] == "not_triggered"


def test_a_market_plan_without_its_fill_bar_is_pending():
    assert cf.cf_row(_plan(), make_ohlcv([SIGNAL]), AFTER) is None


def test_a_walk_still_open_on_the_last_bar_is_pending():
    plan, df = _plan(), make_ohlcv([SIGNAL, FILL, FLAT, FLAT])
    result = cf.replay(plan, df)
    assert result.outcome == "timeout" and result.exit_index == len(df) - 1
    assert cf.cf_terminated(result, len(df), 0, plan) is False
    assert cf.cf_row(plan, df, AFTER) is None


def test_a_timeout_terminates_once_the_hold_cap_lies_inside_the_data():
    plan = _plan()
    cap = _hold_cap_bars(plan, HORIZONS[plan.horizon_key]["max_holding_days"])
    capped = ExitResult(outcome="timeout", runner_outcome=None, entry_index=1,
                        exit_index=1 + cap, entry_price=100.5, r_total=0.02, legs=[])
    assert cf.cf_terminated(capped, 2 + cap, 0, plan) is True
    truncated = dataclasses.replace(capped, exit_index=cap - 1)
    assert cf.cf_terminated(truncated, cap, 0, plan) is False
    runner = dataclasses.replace(truncated, outcome="win", runner_outcome="runner_timeout")
    assert cf.cf_terminated(runner, cap, 0, plan) is False
    stopped = dataclasses.replace(truncated, outcome="loss")
    assert cf.cf_terminated(stopped, cap, 0, plan) is True


def test_zero_risk_no_trade_is_terminated():
    no_trade = ExitResult(outcome="no_trade", runner_outcome=None, entry_index=1,
                          exit_index=1, entry_price=95.0, r_total=0.0, legs=[])
    assert cf.cf_terminated(no_trade, 2, 0, _plan()) is True


def test_a_stop_on_the_last_available_bar_terminates():
    assert cf.cf_row(_plan(), make_ohlcv([SIGNAL, FILL, STOP]), AFTER)["rth_cf_outcome"] == "loss"


def test_the_forming_bar_is_never_read():
    df = make_ohlcv([SIGNAL, FILL, STOP])                  # 01-02, 01-03, 01-04
    during = datetime(2024, 1, 4, 15, 0, tzinfo=UTC)       # Thu 10:00 ET: 01-04 still forming
    assert cf.cf_row(_plan(), df, during) is None          # walk open on 01-03 -> pending
    closed = datetime(2024, 1, 4, 22, 0, tzinfo=UTC)
    assert cf.cf_row(_plan(), df, closed)["rth_cf_outcome"] == "loss"


def test_the_row_carries_the_repository_columns_and_the_walk():
    row = cf.cf_row(_plan(), make_ohlcv([SIGNAL, FILL, STOP]), AFTER)
    assert set(row) == {"plan_id", "rth_cf_filled", "rth_cf_outcome", "rth_cf_net_r",
                        "terminated_at", "replay_version", "doc"}
    assert row["terminated_at"] == AFTER and row["replay_version"] == cf.REPLAY_VERSION == "v267-1"
    assert (row["doc"]["signal_index"], row["doc"]["exit_index"]) == (0, 2)
    assert row["doc"]["last_bar"] == "2024-01-04"


def test_a_naive_clock_is_refused():
    with pytest.raises(ValueError):
        cf.cf_row(_plan(), make_ohlcv([SIGNAL, FILL, STOP]), datetime(2024, 1, 10, 22, 0))


def test_run_pending_writes_terminated_walks_once_and_skips_the_rest():
    frames = {"T": make_ohlcv([SIGNAL, FILL, STOP]), "U": make_ohlcv([SIGNAL])}
    asked = []

    def frame_fn(ticker):
        asked.append(ticker)
        return frames[ticker]

    plans = [_plan(), _plan(plan_id="old", ext_eligible=None), _plan(plan_id="done"),
             _plan(plan_id="open", ticker="U")]
    repo = FakeRepo(done=["done"])
    assert cf.run_pending(AFTER, frame_fn=frame_fn, store=FakeStore(plans), repo=repo) == 1
    assert set(repo.rows) == {"p1", "done"} and sorted(asked) == ["T", "U"]
    assert repo.rows["p1"]["replay_version"] == "v267-1"
    assert cf.run_pending(AFTER, frame_fn=frame_fn, store=FakeStore(plans), repo=repo) == 0


def test_a_failing_ticker_or_plan_never_stops_the_others(monkeypatch):
    real = cf.cf_row

    def cf_row(plan, df, now):
        if plan.plan_id == "b":
            raise ValueError("replay blew up")
        return real(plan, df, now)

    def frame_fn(ticker):
        if ticker == "BAD":
            raise RuntimeError("feed down")
        return make_ohlcv([SIGNAL, FILL, STOP])

    monkeypatch.setattr(cf, "cf_row", cf_row)
    before = {tag: sw.snapshot().get(tag, {}).get("count", 0)
              for tag in ("analytics.rth_cf.frame", "analytics.rth_cf.plan")}
    plans = [_plan(plan_id="a", ticker="BAD"), _plan(plan_id="b"), _plan(plan_id="c")]
    repo = FakeRepo()
    assert cf.run_pending(AFTER, frame_fn=frame_fn, store=FakeStore(plans), repo=repo) == 1
    assert set(repo.rows) == {"c"}
    for tag, count in before.items():
        assert sw.snapshot()[tag]["count"] == count + 1
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/analytics/test_rth_counterfactual.py`
Expected: collection error, `ModuleNotFoundError: No module named 'swingbot.core.analytics.rth_counterfactual'`.

- [ ] **Step 3: Create `swingbot/core/analytics/rth_counterfactual.py`**

Module docstring: v267 spec § 6 — the RTH arm of every plan issued under
v267, replayed on completed RTH daily bars under today's model
(`exit_sim_v2`, net v2 instrument, frictions booked once in `_booked`); the
walk can outlive the live plan, so a row is written only once the walk
terminates and is never rewritten; NO-LOOKAHEAD: `completed_frame` before
any read. Imports: `copy`, `logging`, `datetime`/`timezone`, `HORIZONS`,
`resolve`, `exit_sim_v2`, `ExitResult` and `_hold_cap_bars` from
`exit_sim`, `DEFAULT_EXPIRY_BARS` from `planning.params`, `PlanStatus`,
`completed_frame` from `swingbot.core.scanning.strategy_pass`, `swallowed`.
Keep `PlanStore`, `plan_rth_cf_repo` and `data` as lazy imports inside the
default helpers (the scanning and DB layers must not load at import).

Module constants and private helpers:

```python
REPLAY_VERSION = "v267-1"
INSTRUMENT = resolve("v2")
_NO_FILL = ("not_triggered",)
_TIMEOUTS = ("timeout",)


def _fresh(plan):
    """A PENDING copy for the replay, as reconcile/records.rehydrate resets one:
    working_stop, legs_realized, status_history, runner_high_close,
    be_armed_session, runner_floor_session cleared; entry_price None unless a
    market plan that does not wait for the open. Returns (copy, scale_out)."""
```

`_fresh` deep-copies (`copy.deepcopy`), applies the resets above, and returns
`(copy, copy.tp1_fraction < 1.0)`. `signal_index` normalises the index
(`pd.DatetimeIndex(df.index).normalize()`) and compares against
`pd.Timestamp(plan.created_at[:10])`; first hit or None. `replay` raises
`ValueError(f"plan {plan.plan_id}: no signal bar {plan.created_at[:10]}")`
when `signal_index` is None, else calls `exit_sim_v2.simulate_exit_v2(df,
index, fresh, INSTRUMENT, scale_out=scale_out)`.

`cf_terminated` (the rule this task exists for; split into the two helpers so
each stays small):

```python
def _filled(result: ExitResult) -> bool:
    return result.entry_index is not None and result.outcome not in _NO_FILL + ("no_trade",)


def _window(plan) -> int:
    if plan.entry_type == "market":
        return 1
    return int(plan.expiry_bars if plan.expiry_bars is not None else DEFAULT_EXPIRY_BARS)


def cf_terminated(result: ExitResult, n_bars: int, signal_index: int, plan) -> bool:
    """Whether one more completed bar could still change this replay."""
    last = n_bars - 1
    if result.outcome == "no_trade":
        return True
    if not _filled(result):
        return last >= signal_index + _window(plan)
    timed_out = result.outcome in _TIMEOUTS or result.runner_outcome == "runner_timeout"
    if not timed_out:
        return True
    cap = _hold_cap_bars(plan, HORIZONS[plan.horizon_key]["max_holding_days"])
    return result.entry_index + cap <= last
```

`cf_row(plan, df, now) -> dict | None`: `ValueError` when `now.tzinfo is
None`; `frame = completed_frame(df, now)`; `index = signal_index(frame,
plan)`; None when the index is None; `result = replay(plan, frame)`; None
unless `cf_terminated(result, len(frame), index, plan)`. The row:
`plan_id`; `rth_cf_filled = _filled(result)`; `rth_cf_outcome =
result.outcome`; `rth_cf_net_r = float(result.r_total) if filled else 0.0`;
`terminated_at = now.astimezone(timezone.utc)`; `replay_version`; `doc =
{"signal_index", "entry_index", "exit_index", "entry_price",
"runner_outcome", "cancel_reason", "legs", "last_bar"}` (`last_bar` = the
ISO date of `frame.index[-1]`; `legs` = `[dict(leg) for leg in
result.legs]`).

`run_pending(now, *, frame_fn=None, store=None, repo=None) -> int`:

```python
def run_pending(now: datetime, *, frame_fn=None, store=None, repo=None) -> int:
    """Replay every v267 plan without a row; write the terminated walks once."""
    frame_fn = frame_fn or _default_frame
    store = store if store is not None else _default_store()
    repo = repo if repo is not None else _default_repo()
    done = repo.plan_ids()
    by_ticker: dict[str, list] = {}
    for plan in store.all():
        if getattr(plan, "ext_eligible", None) is not None and plan.plan_id not in done:
            by_ticker.setdefault(plan.ticker, []).append(plan)
    return sum(_run_ticker(ticker, plans, now, frame_fn, repo)
               for ticker, plans in sorted(by_ticker.items()))
```

`_run_ticker` fetches the frame once (an exception → `swallowed(log,
"analytics.rth_cf.frame", exc, "rth counterfactual: no frame for %s: %s",
ticker, exc, level=logging.WARNING)`, return 0), then per plan calls
`cf_row` through the module attribute (the test patches it), counts
`repo.write_once(row) is True`, and swallows a per-plan exception under
`analytics.rth_cf.plan`. `_default_frame(ticker)` returns
`data.get_daily_data(ticker)`; `_default_store()` returns `PlanStore()`;
`_default_repo()` returns `plan_rth_cf_repo()`. Every function under
complexity 8.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/analytics/test_rth_counterfactual.py`
Expected: all passed, `0 failed`. Then the replay neighbours, unchanged:
`python scripts/dev/testrun.py file tests/planning/test_exit_sim_v2_entry.py` — all passed.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/analytics/rth_counterfactual.py tests/analytics/test_rth_counterfactual.py
git commit -m "feat(v267): RTH counterfactual replay, written once its walk terminates (V267-24)"
```

### Task V267-25: Refresher step: counterfactuals after the close

**Model:** sonnet — a once-per-session refresher step on the `benchmarks_step` pattern, with fakes for every dependency.

**Files:**
- Create: `swingbot/refresher/rth_cf.py`
- Modify: `swingbot/refresher/loop.py` (import; `STEPS` :66 gains `rth_cf.rth_cf_step` last; module docstring)
- Test: `tests/refresher/test_rth_cf_step.py` (create; suite `refresher`)

**Interfaces:**
- Consumes: V267-24 `rth_counterfactual.run_pending(now: datetime, *, frame_fn=None, store=None, repo=None) -> int`; `benchmarks.last_completed_session(now) -> date` (`refresher/benchmarks.py`, the NY date of `session.last_regular_close(now)`); `loop.CycleContext` (`now`, `scan_running`, `report`); `router.asker_scope(Asker.ADMIN_REFRESH)`; `swallowed`.
- Produces: `rth_cf.rth_cf_step(ctx: CycleContext) -> None`; `rth_cf.RETRY_S = 900`; `rth_cf.reset_state() -> None` (test seam).

**Rules this task fixes (spec § 6 "a daily job (refresher, after the close)"):**
- The step runs `run_pending` once per completed session: the first cycle
  whose `last_completed_session(ctx.now)` is newer than the last session it
  finished. That is the first cycle after each close; a process started
  mid-session catches up on the previous session once.
- A running scan skips it (the scan owns the provider budget).
- A failure is swallowed (`ops.refresher.rth_cf`, WARNING), leaves the session
  unfinished, and is retried no sooner than `RETRY_S` later.
- Walks still pending after the close (the provider's bar not in yet) stay
  pending and are picked up after the next close: `run_pending` writes only
  terminated walks, so a late run never changes a row.
- The guard is process memory only (like `benchmarks._last_try`): a restart
  re-runs `run_pending`, which is idempotent (`write_once`, `plan_ids`).

- [ ] **Step 1: Write the failing tests** in `tests/refresher/test_rth_cf_step.py`

```python
"""v267 V267-25: the refresher replays pending RTH counterfactuals once per completed session."""
from datetime import datetime, timedelta, timezone

import pytest

from swingbot.core.infra import swallowed as sw
from swingbot.core.marketdata.providers import router
from swingbot.core.marketdata.shared.kinds import Asker
from swingbot.refresher import loop, rth_cf, snapshot_job
from swingbot.refresher.symbols import SymbolSet

UTC = timezone.utc
AFTER_CLOSE = datetime(2026, 11, 4, 22, 0, tzinfo=UTC)          # Wed 17:00 ET
LATER_SAME_EVENING = AFTER_CLOSE + timedelta(hours=2)
NEXT_MORNING = datetime(2026, 11, 5, 15, 0, tzinfo=UTC)         # Thu 10:00 ET, last close Wed
NEXT_CLOSE = datetime(2026, 11, 5, 21, 5, tzinfo=UTC)           # Thu 16:05 ET


@pytest.fixture
def runs(monkeypatch):
    rth_cf.reset_state()
    seen = []

    def run_pending(now, **kw):
        seen.append((now, router.current_asker()))
        return 2

    monkeypatch.setattr(rth_cf.rth_counterfactual, "run_pending", run_pending)
    yield seen
    rth_cf.reset_state()


def _ctx(now, scan_running=False):
    return loop.CycleContext(now, "closed", SymbolSet((), ()), [], [], scan_running,
                             loop.CycleReport("closed", 30.0))


def test_the_step_runs_last_after_snapshots():
    assert loop.STEPS[-1] is rth_cf.rth_cf_step
    assert loop.STEPS.index(snapshot_job.snapshot_step) < loop.STEPS.index(rth_cf.rth_cf_step)


def test_the_first_cycle_after_the_close_replays_once_as_the_admin_refresher(runs):
    rth_cf.rth_cf_step(_ctx(AFTER_CLOSE))
    rth_cf.rth_cf_step(_ctx(LATER_SAME_EVENING))
    rth_cf.rth_cf_step(_ctx(NEXT_MORNING))
    assert runs == [(AFTER_CLOSE, Asker.ADMIN_REFRESH)]


def test_the_next_close_replays_again(runs):
    rth_cf.rth_cf_step(_ctx(AFTER_CLOSE))
    rth_cf.rth_cf_step(_ctx(NEXT_CLOSE))
    assert [now for now, _ in runs] == [AFTER_CLOSE, NEXT_CLOSE]


def test_a_process_started_mid_session_catches_up_on_the_previous_session(runs):
    rth_cf.rth_cf_step(_ctx(NEXT_MORNING))
    rth_cf.rth_cf_step(_ctx(NEXT_MORNING + timedelta(minutes=5)))
    assert [now for now, _ in runs] == [NEXT_MORNING]


def test_a_running_scan_skips_the_step(runs):
    rth_cf.rth_cf_step(_ctx(AFTER_CLOSE, scan_running=True))
    assert runs == []
    rth_cf.rth_cf_step(_ctx(LATER_SAME_EVENING))
    assert [now for now, _ in runs] == [LATER_SAME_EVENING]


def test_a_failure_is_swallowed_and_retried_only_after_the_retry_window(monkeypatch):
    rth_cf.reset_state()
    calls = []

    def boom(now, **kw):
        calls.append(now)
        if len(calls) == 1:
            raise RuntimeError("db down")
        return 0

    monkeypatch.setattr(rth_cf.rth_counterfactual, "run_pending", boom)
    before = sw.snapshot().get("ops.refresher.rth_cf", {}).get("count", 0)
    rth_cf.rth_cf_step(_ctx(AFTER_CLOSE))
    assert sw.snapshot()["ops.refresher.rth_cf"]["count"] == before + 1
    rth_cf.rth_cf_step(_ctx(AFTER_CLOSE + timedelta(seconds=rth_cf.RETRY_S - 1)))
    rth_cf.rth_cf_step(_ctx(AFTER_CLOSE + timedelta(seconds=rth_cf.RETRY_S)))
    rth_cf.rth_cf_step(_ctx(LATER_SAME_EVENING))
    assert calls == [AFTER_CLOSE, AFTER_CLOSE + timedelta(seconds=rth_cf.RETRY_S)]
    rth_cf.reset_state()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/refresher/test_rth_cf_step.py`
Expected: collection error, `ImportError: cannot import name 'rth_cf' from 'swingbot.refresher'`.

- [ ] **Step 3: Create `swingbot/refresher/rth_cf.py`**

Module docstring: v267 spec § 6 — once per completed session (the first
cycle after each close) replay every pending RTH counterfactual
(`analytics.rth_counterfactual.run_pending`) and write the walks that
terminated; skipped while a scan runs; the guard is process memory and the
run is idempotent, so a restart only repeats harmless work. Imports:
`logging`, `date`, `datetime`, `TYPE_CHECKING`, `swingbot.core.analytics.rth_counterfactual`
(as the module, the tests patch `run_pending` on it), `swallowed`,
`router`, `Asker`, and `last_completed_session` from
`swingbot.refresher.benchmarks`.

```python
RETRY_S = 900

_done_for: date | None = None          # the last session whose replay finished
_last_try: datetime | None = None


def rth_cf_step(ctx: CycleContext) -> None:
    try:
        _run(ctx)
    except Exception as exc:  # noqa: BLE001 - a missed replay never fails the cycle
        swallowed(log, "ops.refresher.rth_cf", exc, "rth counterfactual step failed: %s", exc,
                  level=logging.WARNING)


def _run(ctx: CycleContext) -> None:
    global _done_for, _last_try
    if ctx.scan_running:
        return
    session_day = last_completed_session(ctx.now)
    if _done_for is not None and _done_for >= session_day:
        return
    if _last_try is not None and (ctx.now - _last_try).total_seconds() < RETRY_S:
        return
    _last_try = ctx.now
    with router.asker_scope(Asker.ADMIN_REFRESH):
        written = rth_counterfactual.run_pending(ctx.now)
    _done_for = session_day
    log.info("rth counterfactual: %d row(s) written after the %s close", written, session_day)
```

`reset_state()` sets both globals back to None.

- [ ] **Step 4: Register the step in `swingbot/refresher/loop.py`**

Import `rth_cf` beside `benchmarks, lock, quotes, snapshot_job` (alphabetical:
`benchmarks, lock, quotes, rth_cf, snapshot_job`) and append
`rth_cf.rth_cf_step` as the last entry of `STEPS`. Add one sentence to the
module docstring after the snapshot sentence: "v267: the last step replays
pending RTH counterfactuals once per completed session (`rth_cf`)."

- [ ] **Step 5: Run the tests to verify they pass, and the neighbours**

Run: `python scripts/dev/testrun.py file tests/refresher/test_rth_cf_step.py`
Expected: all passed, `0 failed`. Then
`python scripts/dev/testrun.py file tests/refresher/test_benchmarks_step.py` and
`python scripts/dev/testrun.py file tests/refresher/test_loop.py` — all passed (the
benchmarks order assertions still hold; `test_loop.py` empties `STEPS`).

- [ ] **Step 6: Commit**

```bash
git add swingbot/refresher/rth_cf.py swingbot/refresher/loop.py tests/refresher/test_rth_cf_step.py
git commit -m "feat(v267): refresher replays RTH counterfactuals after each close (V267-25)"
```

### Task V267-26: Pairing, union population and decisive CI

**Model:** opus — the pre-registered one-shot comparison: population, ordering and bootstrap must be exactly right the first time, there is no re-run.

**Files:**
- Create: `swingbot/core/analytics/rth_pairs.py`
- Test: `tests/analytics/test_rth_pairs.py` (create; suite `analytics`)

**Interfaces:**
- Consumes: V267-3 plan fields (`ext_eligible`, `fill_session`, `exit_session`, `net_r_total`, `fill_print`, `exit_print`), `plan_rth_cf_repo().rows()` (rows `{plan_id, rth_cf_filled, rth_cf_outcome, rth_cf_net_r, terminated_at, replay_version, doc}`); `stats.week_sums(items, columns)`, `stats.week_cluster_bootstrap_sums(week_sums, statistic, *, n_resamples, seed)`, `stats.WEEK_BOOTSTRAP_RESAMPLES`; `risk_metrics.max_drawdown_r(r_multiples) -> float | None` (`swingbot/core/analytics/risk_metrics.py:174`, not the tracking module).
- Produces (consumed by V267-26b, V267-27):
  - `FIXED_RISK_DOLLARS = 100.0`; `N_REQUIRED = 100`.
  - `@dataclass(frozen=True) class Pair` with fields `plan_id: str`, `ticker: str`, `entry_date: str`, `live_terminal: bool`, `live_filled: bool`, `live_r: float | None`, `cf_filled: bool | None`, `cf_r: float | None`, `fill_session: str | None`, `exit_session: str | None`, `sampled: bool`, `decided_at: datetime | None`; properties `complete -> bool`, `diff -> float | None`.
  - `build_pairs(plans: list, cf_rows: list[dict]) -> list[Pair]`; `in_population(pair: Pair) -> bool`; `arm_summary(pairs: list[Pair]) -> dict`; `decisive(pairs: list[Pair], *, seed: int = 42, n_required: int = 100) -> dict`.

**Rules this task fixes (spec § 6, Handoff interpretations):**
- One pair per v267 plan (`ext_eligible is not None`). Live arm: filled when
  any `status_history` entry has status `ACTIVE`; `live_r = net_r_total` when
  filled (None = unpriced, never complete), `0.0` when not. Terminal = status
  `CLOSED`/`CANCELLED`. CF arm: from the row; no row → `cf_filled`/`cf_r` None.
- `complete` = live terminal, `live_r` known, `cf_r` known. `diff = live_r −
  cf_r`. `decided_at` = the later of the live terminal stamp (the last
  `status_history` `at`, parsed to UTC) and the row's `terminated_at`; None
  unless complete. `entry_date = created_at[:10]` (the ISO-week cluster key).
- `in_population`: fill or exit session set and not `"regular"`, or
  `cf_filled is not None and live_filled != cf_filled`.
- `decisive`: eligible = complete, in population, not sampled, sorted by
  `(decided_at, plan_id)`. Under `n_required` → `verdict "pending"`. Otherwise
  the **first** `n_required` only (a later pair never moves a decided
  verdict), per-week sums of `(diff, 1)`, `week_cluster_bootstrap_sums` with
  statistic `totals[:, 0] / totals[:, 1]` (the mean paired diff), `seed`,
  10,000 resamples, 95 % CI = 2.5th/97.5th percentiles. `ci_high < 0` →
  `"off"`, else `"stay"`.
- `arm_summary` reports, never decides: per arm `n`, `filled`, `exp_r` (mean
  over all pairs, unfilled = 0R), `win_rate` (wins / filled; None with none
  filled), `dollars` at `FIXED_RISK_DOLLARS` per R, `worst_r` (min over filled),
  `max_dd_r` (in `decided_at` order); for all complete pairs, the population
  only, and split by fill and by exit session (`"unfilled"` when None).

- [ ] **Step 1: Write the failing pairing tests** in `tests/analytics/test_rth_pairs.py`

```python
"""v267 V267-26: live vs RTH pairs, the union population and the one-shot decisive CI."""
from datetime import date, datetime, timedelta, timezone

import pytest

from swingbot.core.analytics import rth_pairs as rp
from swingbot.core.planning.plan_types import PlanStatus
from tests.analytics.test_rth_counterfactual import _plan

UTC = timezone.utc
T0 = datetime(2026, 12, 9, 21, 30, tzinfo=UTC)
ACTIVE = {"status": "ACTIVE", "reason": "limit_fill", "at": "2026-12-08T07:14:00+00:00"}


def _closed(plan_id, net, *, fill="overnight", exit_="regular", at="2026-12-09T15:00:00+00:00", **kw):
    return _plan(plan_id=plan_id, status=PlanStatus.CLOSED, net_r_total=net, fill_session=fill,
                 exit_session=exit_, status_history=[ACTIVE, {"status": "CLOSED", "reason": "stop",
                                                              "at": at}], **kw)


def _row(plan_id, r, *, filled=True, at=T0):
    return {"plan_id": plan_id, "rth_cf_filled": filled, "rth_cf_outcome": "loss" if r < 0 else "win",
            "rth_cf_net_r": r, "terminated_at": at, "replay_version": "v267-1", "doc": {}}


def _pair(i, diff, **kw):
    base = dict(plan_id=f"p{i:03d}", ticker="T", entry_date=str(date(2026, 12, 7) + timedelta(weeks=i % 25)),
                live_terminal=True, live_filled=True, live_r=diff, cf_filled=True, cf_r=0.0,
                fill_session="overnight", exit_session="regular", sampled=False,
                decided_at=T0 + timedelta(hours=i))
    base.update(kw)
    return rp.Pair(**base)


def test_a_closed_plan_and_its_row_make_a_complete_pair():
    [pair] = rp.build_pairs([_closed("A", -1.6)], [_row("A", -1.07)])
    assert (pair.live_filled, pair.live_r, pair.cf_filled, pair.cf_r) == (True, -1.6, True, -1.07)
    assert pair.complete and pair.diff == pytest.approx(-0.53)
    assert pair.decided_at == T0 and pair.entry_date == "2024-01-02"
    assert rp.in_population(pair)                                  # live filled overnight


def test_an_unfilled_live_arm_scores_zero_and_a_fill_disagreement_is_in_the_population():
    cancelled = _plan(plan_id="B", status=PlanStatus.CANCELLED,
                      status_history=[{"status": "CANCELLED", "reason": "expired", "at": "2026-12-10T01:00:00+00:00"}])
    [pair] = rp.build_pairs([cancelled], [_row("B", 0.8)])
    assert (pair.live_filled, pair.live_r, pair.diff) == (False, 0.0, pytest.approx(-0.8))
    assert rp.in_population(pair)
    assert pair.decided_at == datetime(2026, 12, 10, 1, 0, tzinfo=UTC)   # the later stamp


def test_regular_hours_on_both_arms_with_both_filled_is_outside_the_population():
    [pair] = rp.build_pairs([_closed("C", 0.4, fill="regular", exit_="regular")], [_row("C", 0.5)])
    assert pair.complete and not rp.in_population(pair)


def test_a_counterfactual_still_open_when_the_live_plan_closed_is_pending_and_not_counted():
    [pair] = rp.build_pairs([_closed("D", -1.6)], [])
    assert not pair.complete and pair.diff is None and pair.decided_at is None
    assert rp.arm_summary([pair])["n"] == 0
    assert rp.decisive([pair])["eligible"] == 0


def test_live_still_open_pre_v267_plans_and_unpriced_closes():
    open_ = _plan(plan_id="E", status=PlanStatus.ACTIVE, status_history=[ACTIVE])
    old = _closed("F", 1.0, ext_eligible=None)
    unpriced = _closed("G", None)
    pairs = rp.build_pairs([open_, old, unpriced], [_row("E", 1.0), _row("G", 1.0)])
    assert sorted(p.plan_id for p in pairs) == ["E", "G"]
    assert not any(p.complete for p in pairs)
    assert rp.arm_summary(pairs)["unpriced"] == 1


def test_a_sampled_print_flags_the_pair():
    plan = _closed("H", -1.2, exit_print={"price": 94.1, "source": "poll", "sampled": True})
    [pair] = rp.build_pairs([plan], [_row("H", -1.0)])
    assert pair.sampled is True


def test_arm_summary_reports_both_arms_and_the_session_splits():
    pairs = [_pair(1, -1.6, cf_r=-1.07), _pair(2, 0.0, live_filled=False, cf_r=0.8, fill_session=None,
                                                exit_session=None),
             _pair(3, 2.0, cf_r=1.0, fill_session="regular", exit_session="afterhours")]
    out = rp.arm_summary(pairs)
    assert (out["n"], out["population"]["n"], out["unpriced"]) == (3, 3, 0)
    live, cf = out["live"], out["cf"]
    assert (live["n"], live["filled"], live["win_rate"]) == (3, 2, 0.5)
    assert live["exp_r"] == pytest.approx(0.4 / 3) and live["dollars"] == pytest.approx(40.0)
    assert (live["worst_r"], live["max_dd_r"]) == (-1.6, pytest.approx(1.6))
    assert cf["exp_r"] == pytest.approx(0.73 / 3) and cf["win_rate"] == pytest.approx(2 / 3)
    assert (cf["worst_r"], cf["dollars"]) == (-1.07, pytest.approx(73.0))
    assert set(out["by_fill_session"]) == {"overnight", "unfilled", "regular"}
    assert out["by_exit_session"]["afterhours"]["n"] == 1


def test_an_empty_book_summarises_to_nothing_not_zeroes():
    out = rp.arm_summary([])
    assert out["n"] == 0 and out["by_fill_session"] == {}
    assert {k: out["live"][k] for k in ("exp_r", "win_rate", "worst_r", "max_dd_r")} == \
        dict.fromkeys(("exp_r", "win_rate", "worst_r", "max_dd_r"))


def test_decisive_is_pending_below_one_hundred_eligible_pairs():
    pairs = [_pair(i, -0.5) for i in range(99)] + [_pair(200, -0.5, sampled=True),
                                                    _pair(201, -0.5, fill_session="regular"),
                                                    _pair(202, -0.5, cf_r=None)]
    out = rp.decisive(pairs)
    assert (out["verdict"], out["eligible"], out["n_required"]) == ("pending", 99, 100)
    assert out["mean_diff"] is None and out["ci_low"] is None and out["ci_high"] is None


def test_a_clearly_negative_book_turns_extended_entries_off():
    pairs = [_pair(i, -0.5 + 0.02 * (i % 5)) for i in range(100)]
    out = rp.decisive(pairs)
    assert out["verdict"] == "off" and out["n"] == 100 and out["ci_high"] < 0
    assert out["mean_diff"] == pytest.approx(-0.46)
    assert (out["seed"], out["resamples"], out["weeks"]) == (42, 10_000, 25)
    assert out["window"] == {"first": (T0).isoformat(), "last": (T0 + timedelta(hours=99)).isoformat()}


def test_a_book_around_zero_keeps_23h():
    pairs = [_pair(i, 1.0 if i % 2 else -1.0) for i in range(100)]
    assert rp.decisive(pairs)["verdict"] == "stay"


def test_only_the_first_hundred_decide_and_the_run_is_reproducible():
    first = [_pair(i, -0.5 + 0.02 * (i % 5)) for i in range(100)]
    late = _pair(150, 50.0)                                   # decided after the hundredth
    core = lambda out: {k: v for k, v in out.items() if k != "eligible"}   # noqa: E731
    assert core(rp.decisive(list(reversed(first)) + [late])) == core(rp.decisive(first))
    assert rp.decisive(first) == rp.decisive(first)
    assert rp.decisive(first, seed=7)["ci_low"] != rp.decisive(first)["ci_low"]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/analytics/test_rth_pairs.py`
Expected: collection error, `ModuleNotFoundError: No module named 'swingbot.core.analytics.rth_pairs'`.

- [ ] **Step 3: Create `swingbot/core/analytics/rth_pairs.py`**

Module docstring: v267 spec § 6 — pair each v267 plan's live arm with its
RTH counterfactual, draw the union population (not conditioned on the live
arm alone), and decide once at N = 100 with the seeded week-clustered
bootstrap (Sunday gaps and earnings hit many plans at once, so pairs are
clustered by ISO week); sampled pairs are reported, never decisive; the
first `n_required` eligible pairs decide and a later pair never moves the
verdict. Imports: `math`, `dataclass`, `datetime`/`timezone`, `numpy as np`,
`stats` from `swingbot.core.backtesting.instrument`, `max_drawdown_r` from
`swingbot.core.analytics.risk_metrics`, `PlanStatus`.

Helpers (each under complexity 8): `_utc(value) -> datetime | None` (a
datetime made aware-UTC, an ISO string parsed with `Z` → `+00:00`, naive
read as UTC, anything else or unparsable → None); `_live_filled(plan)`;
`_live_r(plan, filled)`; `_sampled(plan)` (`(plan.fill_print or
{}).get("sampled") is True or (plan.exit_print or {}).get("sampled") is
True`); `_decided_at(plan, row)` (max of the two parsed stamps, None when the
pair is not complete); `_order_key(pair)` = `(pair.decided_at is None,
pair.decided_at or datetime.min.replace(tzinfo=timezone.utc), pair.plan_id)`.
`build_pairs` returns the pairs sorted by `_order_key`.

`_arm(rs: list[float], filled: list[bool]) -> dict` returns `{"n", "filled",
"exp_r", "win_rate", "dollars", "worst_r", "max_dd_r"}` with `dollars =
round(sum(rs) * FIXED_RISK_DOLLARS, 2)` and `max_dd_r = max_drawdown_r(rs)`.
`_block(pairs) -> dict` = `{"n": len(pairs), "live": _arm(...live...), "cf":
_arm(...cf...)}`. `arm_summary`:

```python
def arm_summary(pairs: list[Pair]) -> dict:
    complete = sorted((p for p in pairs if p.complete), key=_order_key)
    population = [p for p in complete if in_population(p)]
    unpriced = sum(1 for p in pairs if p.live_terminal and p.live_r is None)
    return {**_block(complete), "unpriced": unpriced, "population": _block(population),
            "by_fill_session": _split(complete, "fill_session"),
            "by_exit_session": _split(complete, "exit_session")}
```

`_split(pairs, attr)` groups by `getattr(p, attr) or "unfilled"` into
`_block`s (insertion order). `decisive`:

```python
def _mean_of_sums(totals: np.ndarray) -> np.ndarray:
    return totals[:, 0] / totals[:, 1]


def decisive(pairs: list[Pair], *, seed: int = 42, n_required: int = N_REQUIRED) -> dict:
    eligible = sorted((p for p in pairs if p.complete and in_population(p) and not p.sampled),
                      key=_order_key)
    out = {"n": min(len(eligible), n_required), "n_required": n_required,
           "eligible": len(eligible), "seed": seed, "resamples": stats.WEEK_BOOTSTRAP_RESAMPLES,
           "mean_diff": None, "ci_low": None, "ci_high": None, "weeks": None, "window": None,
           "verdict": "pending"}
    if len(eligible) < n_required:
        return out
    used = eligible[:n_required]
    sums = stats.week_sums(used, lambda p: (p.diff, 1.0))
    boot = stats.week_cluster_bootstrap_sums(sums, _mean_of_sums,
                                             n_resamples=stats.WEEK_BOOTSTRAP_RESAMPLES, seed=seed)
    low, high = (float(v) for v in np.percentile(boot, [2.5, 97.5]))
    return {**out, "mean_diff": float(np.mean([p.diff for p in used])), "ci_low": low,
            "ci_high": high, "weeks": int(sums.shape[0]),
            "window": {"first": used[0].decided_at.isoformat(),
                       "last": used[-1].decided_at.isoformat()},
            "verdict": "off" if high < 0 else "stay"}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/analytics/test_rth_pairs.py`
Expected: all passed, `0 failed`. Then
`python scripts/dev/testrun.py file tests/analytics/test_week_bootstrap_sums.py` — unchanged, all passed.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/analytics/rth_pairs.py tests/analytics/test_rth_pairs.py
git commit -m "feat(v267): live vs RTH pairs, union population and the decisive CI (V267-26)"
```

### Task V267-26b: Verdict script and the one-shot ledger row

**Model:** sonnet — a thin CLI over V267-26's functions and the existing ledger writer; the decision logic is already pinned.

**Files:**
- Create: `scripts/reports/rth_cf_verdict.py`
- Test: `tests/scripts/test_rth_cf_verdict.py` (create; suite of `tests/scripts/`)

**Interfaces:**
- Consumes: V267-26 `rth_pairs.build_pairs`, `arm_summary`, `decisive` (result keys `n, n_required, eligible, seed, resamples, mean_diff, ci_low, ci_high, weeks, window, verdict`), `tests/analytics/test_rth_pairs._pair` (test helper); V267-3 `plan_rth_cf_repo().rows()`; `stats.append_ledger_row(row, path=...)` (refuses a duplicate id with `ValueError`), `stats.LEDGER_PATH`, `stats.LEDGER_FIELDS`.
- Produces (consumed by V267-33 and the partner at N = 100): `scripts/reports/rth_cf_verdict.py` with `LEDGER_ID = "v267-23h-vs-rth-verdict"`, `load_inputs() -> tuple[list, list[dict]]`, `load_pairs() -> list[Pair]` (the test seam), `report(pairs) -> dict`, `ledger_row(result: dict, *, today: str) -> dict | None`, `main(argv=None) -> int`. V267-33's OPEN row keeps its own id (`v267-23h-vs-rth`); the verdict is a second row, never an edit.

**Rules this task fixes (spec § 6, `backtest-methodology.md` closed pre-registrations):**
- The verdict script appends the ledger row only with `--append`, only once
  decided; the ledger refuses a duplicate id, so a second run is refused
  (exit 2). The window, seed, resamples and CI ride in `hypothesis`
  (the ledger has fixed fields). Mapping: `off` → `FAIL`; `stay` with
  `ci_low > 0` → `PASS`; else `INCONCLUSIVE`.

- [ ] **Step 1: Write the failing script tests** in `tests/scripts/test_rth_cf_verdict.py`

```python
"""v267 V267-26: the one-shot verdict script -- pending writes nothing, a decided
verdict appends one ledger row, and a second append is refused."""
import json

import pytest

from scripts.reports import rth_cf_verdict as script
from tests.analytics.test_rth_pairs import _pair


def _decided(verdict, ci_low, ci_high):
    return {"verdict": verdict, "n": 100, "mean_diff": -0.46, "ci_low": ci_low, "ci_high": ci_high,
            "seed": 42, "resamples": 10_000, "window": {"first": "2026-12-09T21:30:00+00:00",
                                                       "last": "2026-12-13T21:30:00+00:00"}}


@pytest.mark.parametrize("verdict,lo,hi,expected", [("off", -0.7, -0.2, "FAIL"),
                                                    ("stay", 0.1, 0.6, "PASS"),
                                                    ("stay", -0.3, 0.4, "INCONCLUSIVE")])
def test_the_ledger_verdict_mapping(verdict, lo, hi, expected):
    row = script.ledger_row(_decided(verdict, lo, hi), today="2027-03-01")
    assert (row["id"], row["verdict"], row["instrument"], row["n"], row["p"]) == \
        ("v267-23h-vs-rth-verdict", expected, "v2", 100, None)
    assert "seed 42" in row["hypothesis"] and "2026-12-09" in row["hypothesis"]


def test_a_pending_result_has_no_ledger_row():
    assert script.ledger_row({"verdict": "pending", "eligible": 40}, today="2027-03-01") is None


def test_pending_append_writes_nothing(monkeypatch, tmp_path):
    ledger = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(script, "load_pairs", lambda: [_pair(i, -0.5) for i in range(10)])
    assert script.main(["--append", "--ledger", str(ledger)]) == 1
    assert not ledger.exists()


def test_a_decided_verdict_is_appended_once_and_a_rerun_is_refused(monkeypatch, tmp_path, capsys):
    ledger = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(script, "load_pairs",
                        lambda: [_pair(i, -0.5 + 0.02 * (i % 5)) for i in range(100)])
    assert script.main(["--append", "--ledger", str(ledger)]) == 0
    [row] = [json.loads(line) for line in ledger.read_text().splitlines()]
    assert row["verdict"] == "FAIL" and row["n"] == 100
    assert script.main(["--append", "--ledger", str(ledger)]) == 2
    assert len(ledger.read_text().splitlines()) == 1


def test_without_append_it_prints_the_report(monkeypatch, capsys):
    monkeypatch.setattr(script, "load_pairs", lambda: [])
    assert script.main([]) == 0
    body = json.loads(capsys.readouterr().out)
    assert set(body) == {"summary", "decisive"} and body["decisive"]["verdict"] == "pending"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_rth_cf_verdict.py`
Expected: collection error, `ModuleNotFoundError: No module named 'scripts.reports.rth_cf_verdict'`.

- [ ] **Step 3: Create `scripts/reports/rth_cf_verdict.py`**

Shebang and docstring in the `preregistration_ledger.py` style: the v267
one-shot comparison (spec § 6); prints `{"summary", "decisive"}` as JSON;
`--append` writes the verdict row once N = 100 is reached, and the ledger
refuses a second row with the same id, so the comparison is never re-run;
usage line `python scripts/reports/rth_cf_verdict.py [--append] [--ledger PATH]`.
Same `ROOT` / `sys.path` preamble. Constants: `LEDGER_ID =
"v267-23h-vs-rth-verdict"`; `SPEC_RECORD =
"docs/superpowers/specs/2026-12-04-v267-23h-plan-lifecycle-design.md"`;
`HYPOTHESIS = "23h resting orders vs the RTH counterfactual: paired net R
(live - RTH) over the union population, week-clustered 95% CI; CI wholly
below zero turns EXT_ENTRIES off"`.

- `load_pairs() -> list` = `rth_pairs.build_pairs(*load_inputs())`;
  `load_inputs()` = `(PlanStore().all(), plan_rth_cf_repo().rows())` (lazy imports).
- `report(pairs) -> dict` = `{"summary": arm_summary(pairs), "decisive": decisive(pairs)}`.
- `ledger_row(result, *, today)`: None when `result["verdict"] == "pending"`;
  else the nine `LEDGER_FIELDS` with `instrument "v2"`, `n`, `exp_r =
  round(result["mean_diff"], 4)`, `p None`, `record SPEC_RECORD`, verdict per
  the mapping, and `hypothesis = f"{HYPOTHESIS}; window {first}..{last},
  seed {seed}, {resamples} resamples, CI [{ci_low:.4f}, {ci_high:.4f}]"`.
- `main(argv=None) -> int`: `--append`, `--ledger` (default
  `stats.LEDGER_PATH`). Without `--append`: print `json.dumps(report(pairs),
  default=str, indent=2)`, return 0. With it: pending → print `pending:
  {eligible} of {n_required} eligible pairs; nothing written`, return 1;
  `stats.append_ledger_row(row, path=args.ledger)` raising `ValueError` →
  print `refused: ...` to stderr, return 2; else print the row, return 0.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_rth_cf_verdict.py`
Expected: all passed, `0 failed`.

- [ ] **Step 5: Commit**

```bash
git add scripts/reports/rth_cf_verdict.py tests/scripts/test_rth_cf_verdict.py
git commit -m "feat(v267): one-shot verdict script for the 23h vs RTH comparison (V267-26b)"
```

### Task V267-27: Analytics route `/analytics/rth-cf`

**Model:** sonnet — one read-only GET route projecting V267-26's functions, on the `analytics_partials` pattern.

**Files:**
- Modify: `swingbot/admin/api_v1/analytics.py` (new `_rth_cf_body` and route `analytics_rth_cf` after `analytics_partials` ~:441)
- Modify: `tests/admin/access_expectations.py` (`_VIEWER_GET` gains `"/analytics/rth-cf"`, alphabetical after `"/analytics/registry"`)
- Test: `tests/admin/test_api_rth_cf.py` (create; suite `admin`)

**Interfaces:**
- Consumes: V267-26 `rth_pairs.build_pairs(plans, cf_rows) -> list[Pair]`, `rth_pairs.arm_summary(pairs) -> dict`, `rth_pairs.decisive(pairs) -> dict`, `Pair.complete`, `Pair.sampled`, `Pair.live_terminal`, `Pair.live_r`; V267-3 `plan_rth_cf.plan_rth_cf_repo().rows()`; `PlanStore().all()`.
- Produces (consumed by V267-30, the Insights tab): `GET /api/v1/analytics/rth-cf` (viewer-readable, auth required) →
  `{"summary": <arm_summary>, "decisive": <decisive>, "pending": int, "sampled": int}`, where
  - `summary` = `{"n", "unpriced", "live", "cf", "population", "by_fill_session", "by_exit_session"}`; `live`/`cf` = `{"n", "filled", "exp_r", "win_rate", "dollars", "worst_r", "max_dd_r"}` (numbers or null); `population` = `{"n", "live", "cf"}`; each `by_*` maps a session label (`overnight`, `premarket`, `regular`, `afterhours`, `unfilled`) to `{"n", "live", "cf"}`;
  - `decisive` = `{"n", "n_required", "eligible", "seed", "resamples", "mean_diff", "ci_low", "ci_high", "weeks", "window", "verdict"}` (`window` null or `{"first", "last"}` ISO strings; `verdict` `"pending"|"off"|"stay"`);
  - `pending` = v267 plans whose pair is not complete yet (live still open, or the counterfactual walk not terminated), unpriced closes excluded;
  - `sampled` = complete pairs flagged sampled (shown, never in the CI).

**Rules this task fixes (spec § 6, § 8):**
- The route projects; it computes nothing `rth_pairs` does not. No scope
  parameters: the decisive comparison is pre-registered over the whole v267
  book, and a filtered CI would be a second, unregistered test.
- Empty book → `summary.n == 0` with null figures, `decisive.verdict ==
  "pending"`, `pending == 0`, `sampled == 0` (the tab's empty state, part 9).

- [ ] **Step 1: Write the failing tests** in `tests/admin/test_api_rth_cf.py`

```python
"""v267 V267-27: GET /api/v1/analytics/rth-cf -- both arms, the decisive block, pending and sampled."""
from datetime import datetime, timezone

import pytest

from swingbot.core.db.repositories import plan_rth_cf
from swingbot.core.planning.plan_engine import plan_to_dict
from tests.admin.api_v1_contract import assert_error
from tests.analytics.test_rth_pairs import _closed, _row
from tests.store_seed import seed_store

_LOGIN = {"username": "admin", "password": "admin"}
_URL = "/api/v1/analytics/rth-cf"


class FakeRows:
    def __init__(self, rows):
        self._rows = rows

    def rows(self, *, conn=None):
        return list(self._rows)


@pytest.fixture
def seed(admin_app, monkeypatch):
    def _seed(plans=(), rows=()):
        seed_store("plans", [plan_to_dict(plan) for plan in plans])
        monkeypatch.setattr(plan_rth_cf, "plan_rth_cf_repo", lambda: FakeRows(rows))
    return _seed


@pytest.fixture
def logged_in(client):
    client.post("/api/v1/session", json=_LOGIN)
    return client


def test_requires_auth(client):
    assert_error(client.get(_URL), "auth", 401)


def test_an_empty_book_is_pending_with_null_figures(seed, logged_in):
    seed()
    body = logged_in.get(_URL).get_json()
    assert set(body) == {"summary", "decisive", "pending", "sampled"}
    assert set(body["summary"]) == {"n", "unpriced", "live", "cf", "population",
                                    "by_fill_session", "by_exit_session"}
    assert body["summary"]["n"] == 0 and body["summary"]["live"]["exp_r"] is None
    assert (body["decisive"]["verdict"], body["decisive"]["eligible"]) == ("pending", 0)
    assert (body["pending"], body["sampled"]) == (0, 0)


def test_one_complete_pair_and_one_still_open_counterfactual(seed, logged_in):
    seed(plans=[_closed("A", -1.6), _closed("D", 0.5), _closed("OLD", 2.0, ext_eligible=None)],
         rows=[_row("A", -1.07)])
    body = logged_in.get(_URL).get_json()
    assert body["summary"]["n"] == 1 and body["pending"] == 1
    assert body["summary"]["live"]["exp_r"] == pytest.approx(-1.6)
    assert body["summary"]["cf"]["exp_r"] == pytest.approx(-1.07)
    assert body["summary"]["by_fill_session"]["overnight"]["n"] == 1
    assert body["decisive"]["eligible"] == 1 and body["decisive"]["verdict"] == "pending"


def test_a_sampled_pair_is_counted_but_never_eligible(seed, logged_in):
    plan = _closed("S", -1.2, exit_print={"price": 94.1, "source": "poll", "sampled": True})
    seed(plans=[plan], rows=[_row("S", -1.0)])
    body = logged_in.get(_URL).get_json()
    assert (body["sampled"], body["summary"]["n"], body["decisive"]["eligible"]) == (1, 1, 0)


def test_a_viewer_may_read_it():
    from tests.admin import access_expectations
    assert "/analytics/rth-cf" in access_expectations._VIEWER_GET
```

- [ ] **Step 2: Run the tests to verify they fail**

Run `/replicate-prod-db` first (the admin tests seed the shared Postgres replica).
Run: `python scripts/dev/testrun.py file tests/admin/test_api_rth_cf.py`
Expected: FAIL — the route answers 404 (`body` is not the payload; `KeyError`/`AssertionError`), and `test_a_viewer_may_read_it` fails.

- [ ] **Step 3: Add the route to `swingbot/admin/api_v1/analytics.py`**

After `analytics_partials`:

```python
def _rth_cf_body(pairs: list) -> dict:
    """The 23h-vs-RTH payload (v267 spec § 6, § 8): both arms, the one-shot
    decisive block, and how many pairs wait or are sampled."""
    from swingbot.core.analytics import rth_pairs

    pending = sum(1 for p in pairs
                  if not p.complete and not (p.live_terminal and p.live_r is None))
    return {"summary": rth_pairs.arm_summary(pairs), "decisive": rth_pairs.decisive(pairs),
            "pending": pending, "sampled": sum(1 for p in pairs if p.complete and p.sampled)}


@api_v1.route("/analytics/rth-cf", methods=["GET"])
@require_auth
@single_flight.flight
@read_scope
def analytics_rth_cf():
    """v267: the live book against its RTH counterfactual on the same plans,
    with the pre-registered N = 100 decisive block. Unscoped by design: the
    comparison is registered over the whole v267 book."""
    from swingbot.core.analytics import rth_pairs
    from swingbot.core.db.repositories import plan_rth_cf
    from swingbot.core.planning.plan_store import PlanStore

    pairs = rth_pairs.build_pairs(PlanStore().all(), plan_rth_cf.plan_rth_cf_repo().rows())
    return jsonify(_rth_cf_body(pairs))
```

The repository is read through the module attribute (`plan_rth_cf.plan_rth_cf_repo`) so the test's monkeypatch reaches it.

- [ ] **Step 4: List the route for viewers** in `tests/admin/access_expectations.py`: add `"/analytics/rth-cf"` to `_VIEWER_GET` right after `"/analytics/registry"`.

- [ ] **Step 5: Run the tests to verify they pass, and the access contract**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_rth_cf.py`
Expected: all passed, `0 failed`. Then
`python scripts/dev/testrun.py file tests/admin/test_access_contract.py` and
`python scripts/dev/testrun.py file tests/admin/test_viewer_route_matrix.py` — all passed (the new route is classified).

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/api_v1/analytics.py tests/admin/access_expectations.py tests/admin/test_api_rth_cf.py
git commit -m "feat(v267): analytics route for the 23h vs RTH comparison (V267-27)"
```
