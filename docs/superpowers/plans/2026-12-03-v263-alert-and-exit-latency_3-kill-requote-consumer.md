# v263 — Alert and exit latency, part 3: kill split, per-ticker requote, consumer thread

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v263-alert-and-exit-latency-design.md](../specs/2026-12-02-v263-alert-and-exit-latency-design.md) § Part A: post each alert as soon as it is built, § Error handling
**Index:** [2026-12-03-v263-alert-and-exit-latency_0-index.md](2026-12-03-v263-alert-and-exit-latency_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and Handoff live there and bind every task below.

This part builds the three pieces the early path (part 4, V263-11) wires
together, each without changing what an `off` scan does:

- **V263-8** splits the kill switch. Drawdown and the SPY move need no
  ticker results, so `_kill_inputs(spy_df)` computes them on their own, and
  `_KillWatch` checks the triggers against a *running* count of
  data-quality failures over the scan's full ticker count (Handoff item 13).
  `_sync_run_scan` uses both at today's position, once, so the `off` scan is
  unchanged; V263-11 calls `check` after every ticker on the early path.
- **V263-9** lets each ticker carry its own `Requote` (the consumer re-quotes
  one ticker at a time, and a held item keeps its `Requote` for the end pass,
  Handoff item 15) and sums their stats into the one `rebuild` telemetry
  block.
- **V263-10** adds `early_post.py`: the bounded queue and the single consumer
  thread (`EarlyPoster`) that serialises every heat check and store write of
  an early scan, and the outbox sink (`EarlySink`) that `_build_alert`
  (V263-7) calls to stub, fill and wake.

**Shapes from part 2 (committed).** After V263-5 the merge counters live on
`tally: _MergeTally` and `tally.data_quality_failed` is the old
`data_quality_failed_count`; the merge context is the local `mctx`. After
V263-6/V263-7 the alert-loop body is `_build_alert(item, ap, requote)` with
`ap: _AlertPass`. V263-7 calls `ap.sink.stub(plan_v2, analysed_at) -> str`
before `log_trade` and `ap.sink.fill(event_id, alert)` after the embed is
built; early alerts go to the sink, never to `ap.alerts`.

**Code shape.** Written against `scan_run.py` blob `aaa91ec48ae9` (kill block
l.1012-1029 before part 2's extraction) and `requote.py` blob
`e179d5dca4aa`. V263-9 needs V262-16 (`Requote.stats()` gains
`stale_refetches`, `stale_after`, both counts); V263-8 needs V263-7 and the
Cross-plan edges in the index (V261-11, V262-10, V262-13, V262-22). An
implementer whose sibling task is not merged stops.

### Task V263-8: Kill switch split: pre-analysis inputs and running watch

**Model:** sonnet — a behaviour-preserving extraction of one 15-line block into a pure helper and a small stateful class; the contract is fixed in the index.

**Files:**
- Modify: `swingbot/core/scanning/scan_run.py` (the kill block in `_sync_run_scan`, today l.1012-1029; add `_kill_inputs` and `_KillWatch` beside `_rebuild_stats`)
- Create: `tests/scanning/test_kill_split.py`

**Interfaces:**
- Consumes: `throttle.drawdown_pct(equity_points) -> float`, `throttle.check_kill_triggers(dd_pct, spy_move_pct, data_fail_frac) -> str | None`, `throttle.set_kill(on, reason) -> dict`, `throttle.KILL_DATA_FAIL_FRAC = 0.20` (`swingbot/core/edge/throttle.py`); `account_module.get_balance_history_points() -> list[(when, balance)]` (imported in `scan_run` as `account_module`); V263-5's `tally.data_quality_failed: int`.
- Produces (index Contracts, V263-8), consumed by V263-11:
  - `_kill_inputs(spy_df) -> tuple[float, float]` — `(dd_pct, spy_move_pct)`, computed exactly as today.
  - `class _KillWatch: __init__(self, dd_pct: float, spy_move_pct: float, total_tickers: int)`; `check(failed_so_far: int) -> str | None`; attribute `engaged: bool` (False until `check` first returns a reason).
- V263-11 builds the watch **before** `map_tickers` on the early path and calls `check(tally.data_quality_failed)` after each ticker's merge. This task keeps one call at today's position, so the `off` scan is unchanged.

**Design.**

- `_kill_inputs` holds today's statements verbatim: `spy_move_pct = 0.0`, the `spy_df is not None and len(spy_df) >= 2` close-over-close percent, and `dd_pct = throttle.drawdown_pct(equity_points) if equity_points else 0.0` from `[bal for _, bal in account_module.get_balance_history_points()]`. It reads no ticker result, so it may run before analysis.
- `_KillWatch.check(failed_so_far)`:
  - `data_fail_frac = failed_so_far / self.total if self.total else 0.0` — the full denominator, never the count seen so far (Handoff item 13), so the running value crosses `KILL_DATA_FAIL_FRAC` exactly at the ticker where the end-of-scan value would.
  - `reason = throttle.check_kill_triggers(self.dd_pct, self.spy_move_pct, data_fail_frac)`.
  - The first time `reason` is truthy and `self.engaged` is False: `throttle.set_kill(True, reason)`, then today's warning with the same format and arguments (`"Kill switch engaged: %s (dd=%.1f%% spy_move=%.1f%% data_fail=%.0f%%)"`, last argument `data_fail_frac * 100.0`), then `self.engaged = True`. Later calls return the reason but never call `set_kill` or log again (one engagement per scan; release stays manual).
  - It returns `reason` (None while no trigger holds).
- `_sync_run_scan`: the block from `data_fail_frac = ...` to the `log.warning(...)` becomes three lines (keep the E47 comment above them, reworded to name the helpers):

```python
    dd_pct, spy_move_pct = _kill_inputs(spy_df)
    kill_watch = _KillWatch(dd_pct, spy_move_pct, len(tickers))
    kill_watch.check(tally.data_quality_failed)
```

  `len(tickers) == 0` gives `data_fail_frac = 0.0`, as today's `if tickers else 0.0`. The telemetry line `"data_skips": tally.data_quality_failed` is untouched. `_sync_run_scan` loses four branches, so its complexity only drops and `complexity_baseline.json` is not edited (the gate accepts a lower score).

- [ ] **Step 1: Write the failing tests** in `tests/scanning/test_kill_split.py`

```python
"""v263 V263-8: the kill switch split into pre-analysis inputs and a running watch."""
import logging
from datetime import date

import pandas as pd
import pytest

from swingbot.core.edge import throttle
from swingbot.core.scanning import engine, scan_run
from swingbot.core.scanning.scan_run import _KillWatch, _kill_inputs
from tests.scanning.test_scan_rebuild_wiring import _scan_env


def _spy(prev, last):
    return pd.DataFrame({"Close": [prev, last]})


@pytest.fixture
def kills(monkeypatch):
    calls = []
    monkeypatch.setattr(throttle, "set_kill",
                        lambda on, reason="manual": calls.append((on, reason)) or {})
    return calls


@pytest.fixture
def balance(monkeypatch):
    def set_points(*values):
        monkeypatch.setattr(scan_run.account_module, "get_balance_history_points",
                            lambda: [(date(2026, 12, 1), v) for v in values])
    set_points()
    return set_points


def test_inputs_read_drawdown_and_the_spy_move(balance):
    balance(100.0, 120.0, 90.0)
    dd, move = _kill_inputs(_spy(500.0, 470.0))
    assert dd == pytest.approx(25.0)                  # (120 - 90) / 120
    assert move == pytest.approx(-6.0)


@pytest.mark.parametrize("spy_df", [None, pd.DataFrame({"Close": [500.0]})])
def test_inputs_without_two_spy_closes_or_history_are_zero(balance, spy_df):
    assert _kill_inputs(spy_df) == (0.0, 0.0)


def test_a_drawdown_trigger_engages_before_any_ticker(kills, caplog):
    watch = _KillWatch(25.0, 0.0, total_tickers=100)
    with caplog.at_level(logging.WARNING, logger=scan_run.log.name):
        assert watch.check(0) == "drawdown >20%"
    assert kills == [(True, "drawdown >20%")] and watch.engaged
    assert "Kill switch engaged: drawdown >20% (dd=25.0% spy_move=0.0% data_fail=0%)" in caplog.text


def test_the_running_fraction_uses_the_full_denominator(kills):
    watch = _KillWatch(0.0, 0.0, total_tickers=100)
    assert watch.check(1) is None                      # 1 of 2 seen would read 50 %
    assert watch.check(20) is None                     # 20 % is not above 20 %
    assert kills == [] and not watch.engaged
    assert watch.check(21) == "21% of universe failed data quality"
    assert kills == [(True, "21% of universe failed data quality")]


def test_it_engages_once_per_scan(kills):
    watch = _KillWatch(0.0, 6.0, total_tickers=10)
    assert watch.check(0) == watch.check(5) == "SPY moved 6.0% in a day"
    assert kills == [(True, "SPY moved 6.0% in a day")]


def test_no_tickers_never_divides(kills):
    assert _KillWatch(0.0, 0.0, total_tickers=0).check(3) is None
    assert kills == []


@pytest.mark.usefixtures("no_short_interest_queue")
def test_the_scan_engages_from_the_split_inputs(monkeypatch, stub_batch_fetch, kills):
    """Wiring pin: `_sync_run_scan` reads `_kill_inputs` and engages once.
    DB-backed (a real TradeLog): run /replicate-prod-db first."""
    _scan_env(monkeypatch, rebuild_on=False)
    monkeypatch.setattr(scan_run, "_kill_inputs", lambda spy_df: (25.0, 0.0))
    engine._sync_run_scan("4w", require_confirmation=False, progress=None, min_confluence=0)
    assert kills == [(True, "drawdown >20%")]
```

`no_short_interest_queue` and `stub_batch_fetch` are the fixtures `tests/scanning/test_scan_rebuild_wiring.py` already uses (conftest). If `engine._sync_run_scan` is a facade re-export, monkeypatching `scan_run._kill_inputs` still reaches it because `_sync_run_scan` looks the name up in `scan_run`'s globals.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_kill_split.py`
Expected: FAIL at collection with `ImportError: cannot import name '_KillWatch'`.

- [ ] **Step 3: Implement `_kill_inputs` and `_KillWatch` in `scan_run.py`; replace the kill block in `_sync_run_scan`** as in Design. `_KillWatch` is a plain class storing `dd_pct`, `spy_move_pct`, `total` and `engaged = False`. It needs no lock: only the scan thread (`off`) or only the consumer thread (early path) ever calls it.

- [ ] **Step 4: Run the new tests and the scan drivers that read the kill label**

Run: `python scripts/dev/testrun.py file tests/scanning/test_kill_split.py tests/edge/test_risk_of_loss.py tests/edge/test_edge_throttle.py tests/scanning/test_scan_rebuild_wiring.py tests/scanning/test_build_alert_checks.py`
Expected: PASS, `0 failed`, `0 xfailed`.

- [ ] **Step 5: Check complexity**

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0; `_sync_run_scan` at or below its baseline; `_KillWatch.check` and `_kill_inputs` far under 15.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/scan_run.py tests/scanning/test_kill_split.py
git commit -m "refactor(v263): split the kill switch into pre-analysis inputs and a running watch"
```

### Task V263-9: Per-ticker `Requote` and summed rebuild stats

**Model:** sonnet — two small, fully specified changes in one module plus a one-function widening in `scan_run.py`; the subtle point (re-quote once per pass, not once per lifetime) is spelled out below.

**Files:**
- Modify: `swingbot/core/scanning/requote.py` (add `sum_stats`; `iter_fresh` clears the per-pass re-quote guard)
- Modify: `swingbot/core/scanning/scan_run.py` (`_rebuild_stats` only, and its `from .requote import` line)
- Create: `tests/scanning/test_requote_per_ticker.py`

**Interfaces:**
- Consumes: `Requote(items, *, quote_fn=None, clock=time.monotonic, now_fn=None)`, `iter_fresh(items, *, rebuild)`, `stats() -> dict` (after V262-16 the keys are `kept`, `dropped`, `misses`, `stale_refetches`, `stale_after`, every value an `int` count), `enabled: bool`.
- Produces (index Contracts, V263-9), consumed by V263-11:
  - `requote.sum_stats(stats: Iterable[dict]) -> dict` — a key-wise sum over the union of keys, keys in first-seen order. A key whose value is not an `int`/`float` (or is a `bool`) is skipped in that dict. `sum_stats([]) == {}`.
  - `scan_run._rebuild_stats(requotes: Requote | list[Requote]) -> dict` — `{}` when no given `Requote` is enabled (or the list is empty), else `{"rebuild": sum_stats(r.stats() for r in the enabled ones)}`. With one `Requote` the result is exactly today's.
  - A `Requote` may be iterated more than once: each `iter_fresh` call re-quotes a symbol at most once **within that call** when its quote aged past `QUOTE_MAX_AGE_REQUOTE_S`. V263-11 builds one `Requote([item])` per early item, keeps it on a held item, and passes it again at the end pass, so a held plan is re-quoted only if its quote is older than the limit (Handoff item 15). V263-11 always also builds the end pass's batch `Requote`, so the list it passes to `_rebuild_stats` is never empty on a real scan.

**Design.**

- **Why `requote.py` changes.** `_ensure_fresh` adds a symbol to `self._requoted` on its one re-quote and never re-quotes it again for the object's lifetime. Today a `Requote` lives for one `iter_fresh` call, so "once per lifetime" equals "once per pass". A held item reused at the end pass, minutes later, would keep a stale quote if its first pass had already re-quoted it. So `iter_fresh` clears `self._requoted` at the start of the flag-on branch (after the `if not self.enabled` early return, inside the generator). On a fresh `Requote` the set is already empty, so today's single-pass behaviour and `test_a_symbol_whose_quote_aged_past_5s_is_requoted_once` are unchanged. Do not reset `_ages` (the persist-age freeze) or `_batched`, and do not touch V262-16's stale-refetch bookkeeping.
- `kept` and `dropped` count rebuilds, so a held item that passes both passes counts `kept` twice. That is the true number of rebuilds; the summed block says so in its docstring.
- `_rebuild_stats` keeps its name and docstring line, widened to accept a list:

```python
def _rebuild_stats(requotes) -> dict:
    """The scan telemetry's `rebuild` block, present only with the flag on;
    v263: summed over the per-ticker Requotes of an early scan."""
    group = requotes if isinstance(requotes, list) else [requotes]
    live = [r for r in group if r.enabled]
    if not live:
        return {}
    return {"rebuild": sum_stats(r.stats() for r in live)}
```

  The import becomes `from .requote import Requote, sum_stats`. The `_sync_run_scan` call `**_rebuild_stats(requote)` is unchanged in this task.

- [ ] **Step 1: Write the failing tests** in `tests/scanning/test_requote_per_ticker.py`

```python
"""v263 V263-9: a Requote per ticker, reusable across the early and end passes,
and the summed `rebuild` telemetry block."""
import pytest

from swingbot.core.scanning import scan_run
from swingbot.core.scanning.requote import Requote, sum_stats
from tests.scanning.test_requote import NOW, Clock, Quotes, _item, _keep, on  # noqa: F401
from tests.scanning.test_scan_rebuild_wiring import _FakeRequote


def test_sum_stats_adds_key_wise_over_the_union():
    got = sum_stats([{"kept": 1, "dropped": 0, "misses": 0},
                     {"kept": 2, "misses": 1, "stale_refetches": 1, "stale_after": 0}])
    assert got == {"kept": 3, "dropped": 0, "misses": 1, "stale_refetches": 1, "stale_after": 0}
    assert list(got) == ["kept", "dropped", "misses", "stale_refetches", "stale_after"]


def test_sum_stats_of_nothing_is_empty_and_skips_non_numbers():
    assert sum_stats([]) == {}
    assert sum_stats(iter([{"kept": 1, "note": "x", "flag": True}])) == {"kept": 1}


def test_a_per_ticker_requote_fetches_only_its_ticker(on):
    item = _item("AAPL")
    quotes, seen = Quotes(), []
    rq = Requote([item], quote_fn=quotes, clock=Clock(), now_fn=lambda: NOW)
    assert list(rq.iter_fresh([item], rebuild=_keep(seen))) == [item]
    assert quotes.calls == [["AAPL"]]


def test_a_held_item_is_not_requoted_at_the_end_pass_while_fresh(on):
    item, clock, quotes, seen = _item("AAPL"), Clock(), Quotes(), []
    rq = Requote([item], quote_fn=quotes, clock=clock, now_fn=lambda: NOW)
    list(rq.iter_fresh([item], rebuild=_keep(seen)))         # early pass: held after this
    clock.t += 4.0                                           # under the 5 s limit
    assert list(rq.iter_fresh([item], rebuild=_keep(seen))) == [item]
    assert quotes.calls == [["AAPL"]]


def test_a_held_item_is_requoted_once_at_the_end_pass_when_stale(on):
    items = [_item("AAPL"), _item("AAPL", horizon="2w")]
    clock, quotes, seen = Clock(), Quotes(), []
    rq = Requote(items, quote_fn=quotes, clock=clock, now_fn=lambda: NOW)
    it = rq.iter_fresh(items, rebuild=_keep(seen))
    next(it)
    clock.t += 6.0
    next(it)                                                 # re-quoted once in the early pass
    clock.t += 120.0                                         # the scan ends two minutes later
    list(rq.iter_fresh(items, rebuild=_keep(seen)))
    assert quotes.calls == [["AAPL"], ["AAPL"], ["AAPL"]]    # once more at the end pass, not twice
    assert rq.stats()["kept"] == 4                           # rebuilds, both passes


def test_rebuild_stats_sums_a_list_and_keeps_the_single_shape():
    one = _FakeRequote()
    off = _FakeRequote()
    off.enabled = False
    assert scan_run._rebuild_stats(one) == {"rebuild": {"kept": 1, "dropped": 0, "misses": 0}}
    assert scan_run._rebuild_stats([one, _FakeRequote(), off]) == {
        "rebuild": {"kept": 2, "dropped": 0, "misses": 0}}
    assert scan_run._rebuild_stats([off]) == {}
    assert scan_run._rebuild_stats([]) == {}
```

(`on` is a fixture imported from `test_requote.py`; pytest resolves an imported fixture by name. If the linter flags the re-import, copy the three-line fixture instead.)

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_requote_per_ticker.py`
Expected: FAIL at collection with `ImportError: cannot import name 'sum_stats'`.

- [ ] **Step 3: Implement `sum_stats(stats: Iterable[dict]) -> dict` in `requote.py`** (add `Iterable` to the `typing` import; `isinstance(v, (int, float)) and not isinstance(v, bool)` decides "numeric"), **clear `self._requoted` at the start of `iter_fresh`'s flag-on branch**, and **widen `scan_run._rebuild_stats`** as in Design.

- [ ] **Step 4: Run the new tests, the existing requote tests and the scan wiring**

Run: `python scripts/dev/testrun.py file tests/scanning/test_requote_per_ticker.py tests/scanning/test_requote.py tests/scanning/test_requote_stale.py tests/scanning/test_scan_rebuild_wiring.py`
Expected: PASS, `0 failed`, `0 xfailed` (`test_scan_rebuild_wiring.py` is DB-backed: `/replicate-prod-db` first).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/requote.py swingbot/core/scanning/scan_run.py tests/scanning/test_requote_per_ticker.py
git commit -m "feat(v263): reusable per-ticker Requote and summed rebuild stats"
```

### Task V263-10: `EarlyPoster` consumer thread and `EarlySink`

**Model:** opus — a new concurrency primitive on the scan's issuance path: halt propagation, no deadlock once halted, context carry-over and the one-writer guarantee must all hold together.

**Files:**
- Create: `swingbot/core/scanning/early_post.py`
- Create: `tests/scanning/test_early_post.py`

**Interfaces:**
- Consumes: `write_failure.StoreWriteHalt(*args, alerts=None)`, `write_failure.halts_issuance(exc) -> bool` (`swingbot/core/db/write_failure.py`; `StoreWriteHalt` itself counts as halting); `alert_outbox.stub_alert(plan, *, analysed_at, channel_id, repo=None, now=None) -> str` and `alert_outbox.fill_alert(event_id, alert, *, repo=None, now=None) -> bool` (**created by V263-3b**, part 1; storage errors propagate from both); `swallowed(log, tag, exc, msg, *args, level=..., exc_info=...)` (`swingbot/core/infra/swallowed.py`).
- Produces (index Contracts, V263-10), consumed by V263-7's `_build_alert` (through `ap.sink`) and V263-11's wiring:
  - `class EarlyPoster: __init__(self, process: Callable[[dict | None, float], None], *, maxsize: int = 256)`; `start() -> None`; `submit(per_ticker: dict | None, analysed_at: float) -> None`; `finish() -> None`. Attributes `halted: StoreWriteHalt | None`, `fallback: list[dict | None]`, `processed: int`.
  - `class EarlySink: __init__(self, channel_id, wake: Callable[[], None] | None)`; `stub(plan, analysed_at: float | None) -> str`; `fill(event_id: str, alert: tuple) -> None`; attribute `posted: list[tuple]`.
- **Contract with V263-11's `_early_process`.** `EarlyPoster` puts a `per_ticker` in `fallback` whenever `process` raises a non-halting exception. It cannot tell where inside `process` the raise happened, so `_early_process` must catch its own exceptions **after** the merge step and route that ticker's items to the end pass itself. Only a raise before or during the merge may reach `EarlyPoster`; the end pass re-merges `fallback` entries.

**Design.**

- **One consumer, a bounded queue.** `queue.Queue(maxsize=maxsize)` holds `(per_ticker, analysed_at)` tuples; a module sentinel `_STOP = object()` ends the drain. The worker callback that `map_tickers` runs calls only `submit`, so pool threads analyse and enqueue, and every heat check and store write happens on the one `early-post` thread (spec: one consumer thread; Review Focus 2).
- **`start()`** builds `ctx = contextvars.copy_context()` in the caller (the scan thread, which carries the scan id, v111) and starts `threading.Thread(target=ctx.run, args=(self._drain,), name="early-post", daemon=True)`. A second `start()` is a no-op.
- **`_drain()`** loops on `self._queue.get()` until `_STOP`. For each item:
  - Once `self.halted` is set, the item is discarded (the drain keeps reading so a producer blocked in `put` is always released; this is what makes `submit` "drop once halted" without a deadlock).
  - Otherwise `self._process(per_ticker, analysed_at)`, then `self.processed += 1`.
  - On an exception with `write_failure.halts_issuance(exc)`: `self.halted = exc` when it is already a `StoreWriteHalt`, else `StoreWriteHalt(f"early post store write failed: {type(exc).__name__}: {exc}"[:300])` raised-from `exc` (set `__cause__`), mirroring `outlook_run.as_halt`. Log at ERROR once: `"Early post halted: %s -- draining without processing"`.
  - On any other exception: `swallowed(log, "scan.early_post.process", exc, "Early post failed for %s; it falls back to the end pass", _ticker_of(per_ticker), level=logging.ERROR, exc_info=True)` and `self.fallback.append(per_ticker)`. `_ticker_of` returns `per_ticker.get("ticker")` for a dict, else `"?"`.
  - Keep `_drain` under complexity 15 by putting the per-item try/except in `_run_one(per_ticker, analysed_at)`.
- **`submit`** returns at once when `self.halted is not None`; otherwise a blocking `self._queue.put((per_ticker, analysed_at))`. It never raises a halt into the pool (`map_tickers.safe` would swallow it).
- **`finish()`**: when started, `put(_STOP)`, then `join()`; idempotent (a second call does nothing). Then `if self.halted is not None: raise self.halted`. Not started: it only re-raises a halt (never set in practice). V263-11 calls it after `map_tickers` returns, so the halt is raised by `_sync_run_scan`, exactly as the end-of-scan loop halts today.
- **`EarlySink`** is what `_build_alert` sees as `ap.sink`:
  - `stub(plan, analysed_at)` calls `alert_outbox.stub_alert(plan, analysed_at=analysed_at, channel_id=self.channel_id)` and returns the event id. An exception with `halts_issuance` becomes `StoreWriteHalt(f"alert outbox stub for plan {plan.plan_id} failed")` from the original; any other exception (e.g. `ValueError("conflicting_event")`, a double-build bug) propagates unchanged. Called before `log_trade` (V263-7), so a halt here leaves no trade.
  - `fill(event_id, alert)` calls `alert_outbox.fill_alert(event_id, alert)`, appends `alert` to `self.posted` whatever it returns, and then wakes. `False` (the 120 s hold expired and the stub was already claimed, or it was delivered) logs a WARNING `"Alert outbox row %s was already claimed; the plan's fallback embed posts instead"`. A halting exception becomes `StoreWriteHalt(...)` with `alerts=[]`: the trade is already logged and the stub row will post the plan's fallback embed when the database returns, so the alert must not ride on the halt (the halt path would post it a second time). The alert is still appended to `posted` before the raise, so the summary counts it.
  - Waking: `if self.wake is not None` call it inside `try`; an exception is `swallowed(log, "scan.early_post.wake", exc, "Alert outbox wake failed; the 30 s drain delivers it")` (the coalescing waker is V263-4's; the 30 s lifecycle tick stays the retry path, Handoff item 10).

- [ ] **Step 1: Write the failing tests** in `tests/scanning/test_early_post.py`

```python
"""v263 V263-10: the early-post consumer thread and its outbox sink. No DB:
the outbox calls are monkeypatched; only threads are real."""
import contextvars
import logging
import threading
from types import SimpleNamespace

import pytest
import sqlalchemy.exc as sa_exc

from swingbot.core.db.write_failure import StoreWriteHalt
from swingbot.core.scanning import alert_outbox, early_post
from swingbot.core.scanning.early_post import EarlyPoster, EarlySink

SCAN_ID = contextvars.ContextVar("test_scan_id", default="-")


def _db_error():
    return sa_exc.OperationalError("INSERT", {}, Exception("db down"))


def test_items_are_processed_in_order_on_one_named_thread():
    seen = []
    poster = EarlyPoster(lambda pt, at: seen.append((pt["ticker"], at, threading.current_thread().name)))
    poster.start()
    for i, t in enumerate(["AAPL", "MSFT", "NVDA"]):
        poster.submit({"ticker": t}, 1000.0 + i)
    poster.finish()
    assert seen == [("AAPL", 1000.0, "early-post"), ("MSFT", 1001.0, "early-post"),
                    ("NVDA", 1002.0, "early-post")]
    assert poster.processed == 3 and poster.fallback == [] and poster.halted is None


def test_the_consumer_carries_the_scan_context():
    token = SCAN_ID.set("scan-42")
    try:
        got = []
        poster = EarlyPoster(lambda pt, at: got.append(SCAN_ID.get()))
        poster.start()
        poster.submit({"ticker": "AAPL"}, 1.0)
        poster.finish()
    finally:
        SCAN_ID.reset(token)
    assert got == ["scan-42"]


def test_concurrent_producers_never_run_process_in_parallel():
    active, peak, lock = [0], [0], threading.Lock()

    def process(pt, at):
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        threading.Event().wait(0.001)
        with lock:
            active[0] -= 1

    poster = EarlyPoster(process, maxsize=4)
    poster.start()
    producers = [threading.Thread(target=lambda n=n: [poster.submit({"ticker": f"T{n}{i}"}, 0.0)
                                                      for i in range(25)]) for n in range(4)]
    for p in producers:
        p.start()
    for p in producers:
        p.join()
    poster.finish()
    assert poster.processed == 100 and peak[0] == 1


def test_a_failing_ticker_falls_back_and_the_rest_continue(caplog):
    def process(pt, at):
        if pt["ticker"] == "BAD":
            raise KeyError("boom")

    poster = EarlyPoster(process)
    poster.start()
    for t in ["AAPL", "BAD", "MSFT"]:
        poster.submit({"ticker": t}, 0.0)
    with caplog.at_level(logging.ERROR, logger=early_post.log.name):
        poster.finish()
    assert poster.fallback == [{"ticker": "BAD"}] and poster.processed == 2
    assert "Early post failed for BAD" in caplog.text


@pytest.mark.parametrize("make", [lambda: StoreWriteHalt("plan p-1 could not be stored"), _db_error])
def test_a_halt_stops_processing_and_is_raised_by_finish(make):
    seen = []

    def process(pt, at):
        if pt["ticker"] == "HALT":
            raise make()
        seen.append(pt["ticker"])

    poster = EarlyPoster(process, maxsize=1)
    poster.start()
    for t in ["AAPL", "HALT", "MSFT", "NVDA", "AMD"]:          # maxsize 1: puts after the halt never block
        poster.submit({"ticker": t}, 0.0)
    with pytest.raises(StoreWriteHalt):
        poster.finish()
    assert seen == ["AAPL"] and poster.fallback == []
    assert isinstance(poster.halted, StoreWriteHalt)


def test_submit_after_a_halt_drops_without_blocking():
    poster = EarlyPoster(lambda pt, at: None, maxsize=1)
    poster.halted = StoreWriteHalt("x")
    for _ in range(5):                                         # never started: a put would block
        poster.submit({"ticker": "AAPL"}, 0.0)
    with pytest.raises(StoreWriteHalt):
        poster.finish()


def test_finish_is_idempotent():
    poster = EarlyPoster(lambda pt, at: None)
    poster.start()
    poster.finish()
    poster.finish()
    assert poster.processed == 0


PLAN = SimpleNamespace(plan_id="p-AAPL", ticker="AAPL")
ALERT = ("embed", "chart.png", PLAN, "simple")


@pytest.fixture
def outbox(monkeypatch):
    calls = {"stub": [], "fill": [], "fill_result": True, "stub_exc": None, "fill_exc": None}

    def stub(plan, *, analysed_at, channel_id, repo=None, now=None):
        if calls["stub_exc"]:
            raise calls["stub_exc"]
        calls["stub"].append((plan.plan_id, analysed_at, channel_id))
        return "ev-" + plan.plan_id

    def fill(event_id, alert, *, repo=None, now=None):
        if calls["fill_exc"]:
            raise calls["fill_exc"]
        calls["fill"].append((event_id, alert))
        return calls["fill_result"]

    monkeypatch.setattr(alert_outbox, "stub_alert", stub)
    monkeypatch.setattr(alert_outbox, "fill_alert", fill)
    return calls


def test_sink_stubs_fills_records_and_wakes(outbox):
    wakes = []
    sink = EarlySink("42", wake=lambda: wakes.append(1))
    event_id = sink.stub(PLAN, 1000.5)
    sink.fill(event_id, ALERT)
    assert outbox["stub"] == [("p-AAPL", 1000.5, "42")]
    assert outbox["fill"] == [("ev-p-AAPL", ALERT)]
    assert sink.posted == [ALERT] and wakes == [1]


def test_a_stub_storage_error_halts_before_the_trade(outbox):
    outbox["stub_exc"] = _db_error()
    with pytest.raises(StoreWriteHalt) as info:
        EarlySink("42", wake=None).stub(PLAN, None)
    assert info.value.alerts == [] and "p-AAPL" in str(info.value)


def test_a_conflicting_stub_is_a_bug_not_a_halt(outbox):
    outbox["stub_exc"] = ValueError("conflicting_event")
    with pytest.raises(ValueError, match="conflicting_event"):
        EarlySink("42", wake=None).stub(PLAN, None)


def test_a_fill_on_a_claimed_stub_warns_and_still_counts(outbox, caplog):
    outbox["fill_result"] = False
    sink = EarlySink("42", wake=None)
    with caplog.at_level(logging.WARNING, logger=early_post.log.name):
        sink.fill("ev-p-AAPL", ALERT)
    assert sink.posted == [ALERT] and "already claimed" in caplog.text


def test_a_fill_storage_error_halts_without_carrying_the_alert(outbox):
    outbox["fill_exc"] = _db_error()
    sink = EarlySink("42", wake=None)
    with pytest.raises(StoreWriteHalt) as info:
        sink.fill("ev-p-AAPL", ALERT)
    assert info.value.alerts == [] and sink.posted == [ALERT]


def test_a_failing_wake_is_swallowed(outbox):
    def wake():
        raise RuntimeError("loop closed")
    sink = EarlySink("42", wake=wake)
    sink.fill("ev-p-AAPL", ALERT)                              # no raise
    assert sink.posted == [ALERT]
```

`EarlySink` must call `alert_outbox.stub_alert` / `alert_outbox.fill_alert` through the module attribute (`from swingbot.core.scanning import alert_outbox`), not a `from ... import` of the functions, so these monkeypatches reach it.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post.py`
Expected: FAIL at collection with `ModuleNotFoundError: No module named 'swingbot.core.scanning.early_post'`.

- [ ] **Step 3: Implement `swingbot/core/scanning/early_post.py`** as in Design: module docstring (spec § Part A "one consumer thread", the halt rule, the fallback contract with `_early_process`), `log = logging.getLogger(__name__)`, `_STOP`, `_ticker_of`, `EarlyPoster` (`start`, `submit`, `_drain`, `_run_one`, `finish`) and `EarlySink` (`stub`, `fill`, `_wake`). Imports: `contextvars`, `logging`, `queue`, `threading`, `typing.Callable`, `write_failure` from `swingbot.core.db`, `alert_outbox` from `swingbot.core.scanning`, `swallowed`. No import of `scan_run` (it imports this module in V263-11).

- [ ] **Step 4: Run the tests until they pass, then the outbox tests beside them**

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post.py tests/scanning/test_alert_outbox.py`
Expected: PASS, `0 failed`, `0 xfailed`. Re-run `test_early_post.py` twice more to catch a thread race (each run takes well under a second; a hang means a blocked `put` or a missing sentinel).

- [ ] **Step 5: Check complexity**

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0; every function in `early_post.py` under 15.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/early_post.py tests/scanning/test_early_post.py
git commit -m "feat(v263): early-post consumer thread and outbox sink"
```

