# v282 — Scan and issue a trade in under 30 seconds — Part 6b: the helper in the scan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2027-01-01-v282-scan-and-issue-under-30s-design.md](../specs/2027-01-01-v282-scan-and-issue-under-30s-design.md)
**Index:** [2027-01-01-v282-scan-and-issue-under-30s_0-index.md](2027-01-01-v282-scan-and-issue-under-30s_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: the base scan uses the helper of [part 6](2027-01-01-v282-scan-and-issue-under-30s_6-yahoo-helper.md),
and the profiler and the documents follow. That part's header holds for both tasks: what must be on `main` first, how
a request can end, the database rule and the commit identity.

Order: V282-22 (after V282-13 and V282-21) → V282-23 (also after V282-15).

# Phase B — Release B: the helper in the scan

### Task V282-22: The base scan uses the helper

**Model:** opus — moves the live scan's two fetch phases out of its largest function.

**Files:**
- Modify: `swingbot/core/scanning/scan_run.py` (`from . import (...)`, new code above `_sync_run_scan`, one place in it)
- Create: `tests/scanning/test_helper_in_scan.py` (suite `scanning`)
- Test: eight existing files, listed in Steps 2 and 3

**Interfaces:**
- Consumes: V282-20's `yahoo_helper.for_scan`, V282-21's `run=`, V282-13's `_admit_tickers`.
- Produces:
  - `scan_run._Fetched` (frozen dataclass): `fresh_data`, `shock_prices`, `live_prices`, `quotes_at`
  - `scan_run._fetch_phase(tickers: list, progress, step_shock: bool, finish_phase: Callable[[str], None]) -> _Fetched`

Decisions:
- **Call it after the admission.** V282-13 binds `tickers` to the ready ones. A metal that is left out starts no helper.
- The lines move as they are, with the same local names. Only `run=helper.run` is new. The phase `live_prices` ends after
  the helper has closed, so the telemetry charges that time to the fetch and not to the enrichment.
- A stop request needs no code here: each loop in `fetch.py` ends at its next check, and leaving the `with` ends the process.
- **Five existing tests read the source text of the moved lines.** They look in `_fetch_phase` now and assert the same order
  and the same expressions. Nothing else about an existing assertion may change.

- [ ] **Step 1: Write the failing test**

Create `tests/scanning/test_helper_in_scan.py`:

```python
"""v282: the base scan sends its Yahoo requests to one helper, which has ended before
the analysis; every other caller stays on _run_bounded. In-process throughout: the real
process is test_yahoo_helper.py's subject."""
import ast
from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata import async_mode, data, md_loop
from swingbot.core.scanning import fetch, fetch_async, scan_run, warming, yahoo_helper

REPO = Path(__file__).resolve().parents[2]
TICKERS = ["AAPL", "SAP.DE", "XAUUSD"]
PRICES = {"AAPL": 190.0, "SAP.DE": 200.0, "XAUUSD": 2400.0}


class _Halt(BaseException):
    """Ends _sync_run_scan right after the fetch phase."""


def _frame(close, **attrs):
    df = pd.DataFrame({"Open": [close], "High": [close], "Low": [close], "Close": [close], "Volume": [1.0]},
                      index=pd.DatetimeIndex(["2026-12-31"]))
    df.attrs.update(attrs)
    return df


SPOT = _frame(2400.0, spot_ratio=1.0, spot_price=2400.0, spot_underlying="GC=F", futures_price=2400.0)


@pytest.fixture
def env(monkeypatch):
    """Async on, as in production. AAPL is cached, SAP.DE is cold and only yfinance has
    it, XAUUSD is a spot metal. `log` holds what each process did, in order."""
    log = []

    class Pool:
        def __init__(self, max_workers=None, mp_context=None):
            self._processes = {1: SimpleNamespace(kill=lambda: log.append("helper ended"))}
            log.append("helper started")

        def submit(self, fn, *args):
            future = Future()
            if fn is yahoo_helper._clean_call:
                log.append(("helper", args[1].__name__))
            future.set_result(fn(*args))
            return future

        def shutdown(self, wait=False, cancel_futures=False):
            """Nothing to join."""

    def run_bounded(fn, args, timeout_seconds, label):
        log.append(("own process", fn.__name__))
        return fn(*args)

    def quotes(tickers, *, ask=None, yf_fetch=None):
        """The layer: Alpaca has AAPL; the rest goes to the yf_fetch it was given."""
        rest = yf_fetch([t for t in tickers if t != "AAPL"]) if yf_fetch else {}
        return {t: PRICES[t] for t in tickers if t == "AAPL" or t in rest or yf_fetch is None}

    monkeypatch.setattr(config, "DAILY_DELTA_FETCH", False)
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", "on")
    async_mode.reset_warned()
    monkeypatch.setattr(md_loop, "sync_fallback", lambda: False)
    monkeypatch.setattr(yahoo_helper, "_last_scan_used_it", False)
    monkeypatch.setattr(fetch, "ProcessPoolExecutor", Pool)
    monkeypatch.setattr(fetch, "_run_bounded", run_bounded)
    monkeypatch.setattr(fetch.runstate, "is_stop_requested", lambda: False)
    monkeypatch.setattr(fetch, "_load_cached_daily", lambda t: _frame(190.0) if t == "AAPL" else None)
    monkeypatch.setattr(fetch, "_with_cached_depth", lambda ticker, df: df)
    monkeypatch.setattr(fetch, "get_daily_data_batch", lambda tickers, period: {"XAUUSD": SPOT})
    monkeypatch.setattr(fetch_async, "get_daily_data_batch",
                        lambda tickers, period, ask_bars, yf_fetch: yf_fetch(tickers, period))
    monkeypatch.setattr(data, "_yf_daily_batch", lambda tickers, period: {t: _frame(PRICES[t]) for t in tickers})
    monkeypatch.setattr(data, "_yf_quote_details", lambda tickers: {t: PRICES[t] for t in tickers})
    for module in (fetch, fetch_async):
        monkeypatch.setattr(module, "get_current_price_batch", quotes)
        monkeypatch.setattr(module, "price_batch_sources", lambda: dict.fromkeys(TICKERS, "cache"))
        monkeypatch.setattr(module, "price_batch_quote_times", lambda: {})
    monkeypatch.setattr(scan_run.scan_events, "emit_quotes_summary", lambda *a: None)
    fetch.reset_fetch_stats()
    yield SimpleNamespace(log=log, phases=[])
    async_mode.reset_warned()


#: Today's order: the cold batch, the spot frames, then the quotes, spot last.
REQUESTS = ["_yf_daily_worker", "_spot_batch_worker", "_yf_quote_worker", "_price_batch_with_sources"]


def _phase(env, tickers=TICKERS):
    return scan_run._fetch_phase(list(tickers), None, False, env.phases.append)


def test_one_helper_serves_the_fetch_phase_in_todays_order(env):
    got = _phase(env)
    assert env.log == ["helper started", *(("helper", name) for name in REQUESTS), "helper ended"]
    assert sorted(got.fresh_data) == TICKERS and got.live_prices == got.shock_prices == PRICES
    assert got.quotes_at.tzinfo is not None and env.phases == ["crawl", "live_prices"]


def test_the_helper_changes_no_result(env):
    """The same frames, quotes and telemetry as one process per request."""
    got, stats = _phase(env), fetch.fetch_stats()
    fetch.reset_fetch_stats()
    env.log.clear()
    frames, prices = fetch._crawl_latest_data(list(TICKERS)), fetch._fetch_live_prices(list(TICKERS))
    assert env.log == [("own process", name) for name in REQUESTS]
    assert list(frames) == list(got.fresh_data) and prices == got.live_prices
    for ticker, frame in frames.items():
        pd.testing.assert_frame_equal(frame, got.fresh_data[ticker])
        assert frame.attrs == got.fresh_data[ticker].attrs
    assert stats["price_sources"] == fetch.fetch_stats()["price_sources"]
    assert len(stats["cold_fetch_s"]) == len(fetch.fetch_stats()["cold_fetch_s"]) == 1


def test_the_helper_has_ended_before_the_analysis(env, monkeypatch):
    """Breadth is the first step after the fetch phase."""
    def breadth(frames):
        env.log.append("breadth")
        raise _Halt
    monkeypatch.setattr(scan_run, "_reload_config_before_scan", lambda: {})
    monkeypatch.setattr(scan_run, "_scan_tickers", lambda: list(TICKERS))
    monkeypatch.setattr(scan_run, "_admit_tickers", lambda tickers: warming.Admission(list(tickers), ()))
    monkeypatch.setattr(scan_run.opex, "current_tier", lambda: None)
    monkeypatch.setattr(scan_run.rs_factors, "breadth_pct_above_50ema", breadth)
    with pytest.raises(_Halt):
        scan_run._sync_run_scan("all", True)
    assert env.log[0] == "helper started" and env.log[-2:] == ["helper ended", "breadth"]


def test_a_failing_crawl_ends_the_helper(env, monkeypatch):
    def boom(tickers, progress=None, run=None):
        raise RuntimeError("crawl failed")
    monkeypatch.setattr(fetch, "_crawl_latest_data", boom)
    with pytest.raises(RuntimeError, match="crawl failed"):
        _phase(env)
    assert env.log == ["helper started", "helper ended"]


def test_a_stop_request_ends_the_helper_without_another_request(env, monkeypatch):
    monkeypatch.setattr(fetch.runstate, "is_stop_requested", lambda: ("helper", REQUESTS[0]) in env.log)
    got = _phase(env)
    assert env.log == ["helper started", ("helper", REQUESTS[0]), "helper ended"]
    assert sorted(got.fresh_data) == ["AAPL", "SAP.DE"] and got.live_prices == {}


def test_other_callers_during_a_scan_keep_their_own_process(env, monkeypatch):
    """The stop monitor's fallback and the SHORT lane's quotes, while the helper runs."""
    def crawl(tickers, progress=None, run=None):
        assert run.__self__._pool is not None
        fetch_async.bounded_yf_quotes(["MSFT"], on_fail=lambda: None)
        fetch._fetch_live_prices(["XAUUSD"], None)
        return {}
    monkeypatch.setattr(data, "_yf_quote_details", lambda tickers: {})
    monkeypatch.setattr(fetch, "_crawl_latest_data", crawl)
    monkeypatch.setattr(scan_run.shock_scan, "quote_tickers", lambda tickers, step: [])
    _phase(env)
    assert env.log == ["helper started", ("own process", "_yf_quote_worker"),
                       ("own process", "_price_batch_with_sources"), "helper ended"]


def _imports_the_helper(path: Path) -> bool:
    return any("yahoo_helper" in (getattr(node, "module", None) or "")
               or any("yahoo_helper" in alias.name for alias in node.names)
               for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
               if isinstance(node, (ast.Import, ast.ImportFrom)))


def test_only_the_base_scan_can_reach_a_helper():
    """Passed down explicitly: no other module imports it, so none can pick it up."""
    users = [p.name for p in (REPO / "swingbot").rglob("*.py") if _imports_the_helper(p)]
    assert users == ["scan_run.py"]
```

- [ ] **Step 2: Let the fakes on the base scan's path accept `run`** (index Handoff 6; signatures only)

| File | Old | New |
|---|---|---|
| `tests/scanning/test_shock_step_gate.py`, `worker` | `lambda tickers, progress=None: dict(frames)` | `lambda tickers, progress=None, run=None: dict(frames)` |
| same | `def live(tickers, progress=None):` | `def live(tickers, progress=None, run=None):` |
| `tests/marketdata/test_frame_cache_capacity.py` | `def crawl(names, progress=None):` | `def crawl(names, progress=None, run=None):` |
| `tests/scanning/test_short_lane_split.py`, `_run_base_scan` | `lambda t, p=None: {s: base[s]` | `lambda t, p=None, run=None: {s: base[s]` |
| same | `"_fetch_live_prices", lambda *a: {})` | `"_fetch_live_prices", lambda *a, **k: {})` |
| `tests/scanning/test_new_tickers_scan.py`, `env` (V282-13) | `def crawl(tickers, progress=None):` | `def crawl(tickers, progress=None, run=None):` |
| same | `"_fetch_live_prices", lambda *a: {})` | `"_fetch_live_prices", lambda *a, **k: {})` |

In `tests/scanning/conftest.py`, `_InlineProcessPool` must survive the helper's `close`; otherwise every scan test that uses it
counts a `scan.yahoo_helper_close`:

```python
    def __init__(self, max_workers=None, mp_context=None):
        self._processes = {}      # v282: the scan's Yahoo helper ends its pool itself

    def shutdown(self, wait=True, cancel_futures=False):
        pass
```

- [ ] **Step 3: Point the five source checks at `_fetch_phase`**

`test_shadow_wiring.py`, `test_the_scan_wires_the_crawl_shadow_and_the_telemetry`:

```python
    source = inspect.getsource(scan_run._fetch_phase)
    crawl = source.index("fresh_data = fetch._crawl_latest_data(tickers, progress, run=helper.run)")
    assert source.index("crawl_at = datetime.now(timezone.utc)") < crawl
    assert source.index("fetch_async.shadow_crawl(tickers, fresh_data, crawl_at)") > crawl
    assert "**fetch_async.shadow_telemetry()," in inspect.getsource(scan_run._sync_run_scan)
```

`test_live_prices_async.py`, `test_the_scan_begins_an_md_loop_scan_and_passes_quote_ages`, everything below `begin = ...`:

```python
    assert reset < begin < source.index("_fetch_phase(tickers,")
    source = inspect.getsource(scan_run._fetch_phase)
    crawl = source.index("fetch._crawl_latest_data(")
    live = source.index('finish_phase("live_prices")')
    quotes = source.index(
        'scan_events.emit_quotes_summary(fetch.fetch_stats()["price_sources"], fetch.live_quote_ages())')
    assert crawl < live < quotes
```

`test_scan_events.py`, `test_the_scan_marks_its_start_emits_quotes_and_scan_finished`: `live` and `quotes` go, and the end is:

```python
    fetching = source.index("_fetch_phase(tickers,")
    row = source.index("telemetry.log_scan_telemetry(scan_stats)")
    finished = source.index("scan_events.emit_scan_finished(scan_stats, extra=_render_extras())")
    assert reset < mark < fetching < row < finished
    source = inspect.getsource(scan_run._fetch_phase)
    assert source.index('finish_phase("live_prices")') < source.index(
        'scan_events.emit_quotes_summary(fetch.fetch_stats()["price_sources"], fetch.live_quote_ages())')
```

`test_shock_step_gate.py`, in `test_the_label_is_bound_once_before_any_plan_is_built` the `quotes_at` line becomes:

```python
    assert src.index("live_prices, quotes_at = fetched.live_prices") < src.index("_shock_state_for_pass(")
    assert "quotes_at = datetime.now(timezone.utc)" in inspect.getsource(scan_run._fetch_phase)
```

and `test_the_scan_keeps_one_live_price_fetch_and_hands_the_pass_the_full_result`:

```python
    fetching, src = (inspect.getsource(fn) for fn in (scan_run._fetch_phase, scan_run._sync_run_scan))
    assert fetching.count("_fetch_live_prices(") == 1 and "_fetch_live_prices(" not in src
    assert "shock_scan.quote_tickers(tickers, step_shock), progress, run=helper.run)" in fetching
    assert "live_prices = shock_scan.scan_quotes(shock_prices, tickers)" in fetching
    assert "live_prices=shock_prices" in src
```

- [ ] **Step 4: Run the new test; it must fail**

```bash
python scripts/dev/testrun.py file tests/scanning/test_helper_in_scan.py
```

Expected: seven failures, among them `no attribute '_fetch_phase'`.

- [ ] **Step 5: Write `_fetch_phase`**

In `scan_run.py` add `yahoo_helper` at the end of the `from . import (alert_timing, ...)` block. Directly above
`_sync_run_scan`:

```python
@dataclass(frozen=True)
class _Fetched:
    """What the fetch phases hand to the rest of the scan."""
    fresh_data: dict       # {ticker: daily frame}
    shock_prices: dict     # every quote, the shock pass's SPY/QQQ extras included (v209)
    live_prices: dict      # the scanned tickers' quotes only
    quotes_at: datetime    # v209: live_prices carry no per-quote time


def _fetch_phase(tickers: list, progress, step_shock: bool, finish_phase: Callable[[str], None]) -> _Fetched:
    """Phase 1, the crawl: every ticker's daily data up front, sequentially,
    before any analysis runs (see fetch._crawl_latest_data for why). Phase 1b:
    one batched live-price fetch for the whole watchlist (v55), so that the
    ANALYZE phase stays pure dict lookups.

    v282: the Yahoo requests of both share one helper process, which has ended
    when this returns or raises."""
    with yahoo_helper.for_scan(tickers) as helper:
        crawl_at = datetime.now(timezone.utc)   # v262: the shadow's earlier fetch time
        fresh_data = fetch._crawl_latest_data(tickers, progress, run=helper.run)
        fetch_async.shadow_crawl(tickers, fresh_data, crawl_at)   # v262: no-op unless MARKETDATA_ASYNC=shadow
        finish_phase("crawl")
        shock_prices = fetch._fetch_live_prices(
            shock_scan.quote_tickers(tickers, step_shock), progress, run=helper.run)
        quotes_at = datetime.now(timezone.utc)
    live_prices = shock_scan.scan_quotes(shock_prices, tickers)   # v209: SPY/QQQ extras feed the shock pass only
    finish_phase("live_prices")
    scan_events.emit_quotes_summary(fetch.fetch_stats()["price_sources"], fetch.live_quote_ages())   # v262: quote ages
    return _Fetched(fresh_data, shock_prices, live_prices, quotes_at)
```

In `_sync_run_scan` replace everything from the comment `# Phase 1: crawl -- fetch every ticker's latest data up front,` to the
`scan_events.emit_quotes_summary(...)` line, both included, with:

```python
    # Phases 1 and 1b, and the only ones that fetch the watchlist's prices. The
    # Yahoo helper lives inside this call, so its memory is free for the analysis.
    fetched = _fetch_phase(tickers, progress, step_shock, _finish_phase)
    fresh_data, shock_prices = fetched.fresh_data, fetched.shock_prices
    live_prices, quotes_at = fetched.live_prices, fetched.quotes_at
```

- [ ] **Step 6: Run the tests; they must pass**

```bash
for t in tests/scanning/test_helper_in_scan.py tests/scanning/test_yahoo_helper.py tests/scanning/test_shock_step_gate.py \
         tests/scanning/test_shadow_wiring.py tests/scanning/test_live_prices_async.py tests/scanning/test_scan_events.py \
         tests/scanning/test_short_lane_split.py tests/marketdata/test_frame_cache_capacity.py \
         tests/scanning/test_new_tickers_scan.py tests/scanning/test_same_decisions_live_path.py \
         tests/scanning/test_engine_v2_plans.py tests/scanning/test_engine_quality_inputs.py \
         tests/scanning/test_early_post_scan.py tests/scanning/test_early_post_scenarios.py \
         tests/scanning/test_kill_split.py tests/scanning/test_mtf_gate.py tests/scanning/test_rs_gate_wiring.py \
         tests/scanning/test_gate_rejection_hooks.py tests/scanning/test_headroom_live.py \
         tests/scanning/test_pullback_dryup_live.py tests/scanning/test_scan_rebuild_wiring.py \
         tests/scanning/test_stale_frame_guard.py tests/scanning/test_store_write_halt_partial.py \
         tests/scanning/test_short_funnel.py tests/scanning/test_chart_worker_lifecycle.py \
         tests/scanning/test_context_block_callers.py tests/scanning/test_provider_health.py; do
  python scripts/dev/testrun.py file "$t" || break
done
python scripts/dev/complexity_gate.py
```

Expected: 0 failed, 0 skipped; `VERDICT: PASS` with `_sync_run_scan` at 25 or below (`--update` if the gate asks for a
lower baseline). Any other red test is a finding to report, not a test to edit.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/scan_run.py tests/scanning tests/marketdata/test_frame_cache_capacity.py
git commit -m "feat(v282): the scan's Yahoo requests share one helper that ends before the analysis"
```

### Task V282-23: Profiler and docs for release B

**Model:** sonnet — a small wrapper and exact texts.

**Files:**
- Modify: `scripts/dev/profile_scan_phases.py`
- Modify: `tests/dev/test_profile_scan_phases.py` (cases added at the end)
- Modify: `docs/claude/known-traps.md`
- Modify: `docs/claude/architecture.md`
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (V282-15's section)
- Modify: `AGENTS.md` (V282-15's clause)

**Interfaces:**
- Consumes: V282-20's `YahooHelper` and `for_scan`, V282-21's `run=`, V282-15's texts.
- Produces: `BoundedTally` counts each request once, also when the helper hands it to `_run_bounded`;
  `profile_scan_phases._fetch_phases(tickers, state, helper_open) -> dict`.

- [ ] **Step 1: Write the failing tests**

In `tests/dev/test_profile_scan_phases.py` add `import contextlib`, `import pytest` and
`from concurrent.futures import Future`, and at the end:

```python
# --- v282: the scan's Yahoo helper ----------------------------------------------------

@pytest.fixture
def helper_env(monkeypatch):
    """A helper whose process cannot start, so each request goes on to _run_bounded."""
    from swingbot.core.scanning import fetch, yahoo_helper

    def no_process(**kwargs):
        raise OSError("no process in this test")
    monkeypatch.setattr(fetch, "ProcessPoolExecutor", no_process)
    monkeypatch.setattr(fetch, "_run_bounded", _inline_bounded)
    monkeypatch.setattr(yahoo_helper, "_last_scan_used_it", False)
    return yahoo_helper


class _InlinePool:
    """A helper process that serves, in process."""
    def __init__(self, **kwargs):
        self._processes = {}

    def submit(self, fn, *args):
        future = Future()
        future.set_result(fn(*args))
        return future


@pytest.mark.parametrize("served", [True, False])
def test_a_helper_request_is_counted_once_served_or_fallen_back(helper_env, monkeypatch, served):
    from swingbot.core.scanning import fetch
    if served:
        monkeypatch.setattr(fetch, "ProcessPoolExecutor", _InlinePool)
    real = helper_env.YahooHelper.run
    helper = helper_env.YahooHelper()
    out = p.run_phases({"crawl": lambda: helper.run(_worker, (1,), 5, label="spot"),
                        "live_prices": lambda: helper.run(_worker, (2,), 5, "prices")}, p.BoundedTally())
    assert out["errors"] == {}
    assert {phase: row["_worker"]["calls"] for phase, row in out["bounded"].items()} == {
        "crawl": 1, "live_prices": 1}
    assert helper_env.YahooHelper.run is real


@pytest.mark.parametrize("live_fails", [False, True])
def test_the_crawl_opens_the_helper_and_the_live_prices_end_it(helper_env, monkeypatch, live_fails):
    from swingbot.core.scanning import fetch
    seen = []

    def live(tickers, run):
        seen.append(("live", run.__self__, run.__self__._closed))
        if live_fails:
            raise RuntimeError("feed down")
    monkeypatch.setattr(fetch, "_crawl_latest_data",
                        lambda tickers, run: seen.append(("crawl", run.__self__)) or {"AAPL": 1})
    monkeypatch.setattr(fetch, "_fetch_live_prices", live)
    state = {}
    with contextlib.ExitStack() as helper_open:
        out = p.run_phases(p._fetch_phases(["AAPL"], state, helper_open), p.BoundedTally())
        assert seen[1] == ("live", seen[0][1], False)         # the same helper, still open
        assert seen[0][1]._closed                              # ended before the next phase
    assert state["frames"] == {"AAPL": 1} and list(out["errors"]) == ["live_prices"] * live_fails
```

- [ ] **Step 2: Run them; they must fail**

```bash
python scripts/dev/testrun.py file tests/dev/test_profile_scan_phases.py
```

Expected: three failures: a request the helper serves is not counted at all (`[True]`), and `_fetch_phases` is missing
(twice). The fallen-back case passes: it is counted in `_run_bounded` today.

- [ ] **Step 3: Change the profiler**

Add `import contextlib`. In the module docstring "every fetch._run_bounded call grouped by phase and worker function
(count, seconds; each one is a spawned process)" becomes "every bounded worker call grouped by phase and worker function
(count, seconds)", and above "The crawl and the live-price phase write" goes:

```text
v282: as in a scan, the crawl and the live prices send their Yahoo requests to
one helper process. Each request is counted once, also when the helper hands it
to fetch._run_bounded; a call in the enrichment phase is a process of its own.
```

Replace `BoundedTally` with:

```python
class BoundedTally:
    """Wraps fetch._run_bounded and YahooHelper.run so every request is
    recorded once, under the phase that made it. install()/uninstall() swap
    the attributes, which every caller looks up at call time."""

    def __init__(self):
        self.calls: list = []
        self.phase = "unknown"
        self._real = None
        self._inside = False

    def _counted(self, real, *, fn_at: int):
        """`real`, recorded unless it runs inside a call already being
        recorded: a helper's fallback to _run_bounded is the same request."""
        def counted(*args, **kwargs):
            if self._inside:
                return real(*args, **kwargs)
            self._inside, started = True, time.perf_counter()
            try:
                return real(*args, **kwargs)
            finally:
                self._inside = False
                fn = args[fn_at]
                worker = getattr(fn, "__name__", type(fn).__name__)
                self.calls.append((self.phase, worker, time.perf_counter() - started))
        return counted

    def install(self) -> None:
        from swingbot.core.scanning import fetch
        from swingbot.core.scanning.yahoo_helper import YahooHelper
        self._real = fetch._run_bounded, YahooHelper.run
        fetch._run_bounded = self._counted(fetch._run_bounded, fn_at=0)
        YahooHelper.run = self._counted(YahooHelper.run, fn_at=1)     # args[0] is the helper

    def uninstall(self) -> None:
        from swingbot.core.scanning import fetch
        from swingbot.core.scanning.yahoo_helper import YahooHelper
        if self._real is not None:
            fetch._run_bounded, YahooHelper.run = self._real
            self._real = None
```

Above `main` add:

```python
def _fetch_phases(tickers: list, state: dict, helper_open: contextlib.ExitStack) -> dict:
    """The crawl and the live prices as scan_run._fetch_phase runs them: one
    Yahoo helper, started by the first and ended by the second."""
    from swingbot.core.scanning import fetch, yahoo_helper

    def crawl():
        state["run"] = helper_open.enter_context(yahoo_helper.for_scan(tickers)).run
        state["frames"] = fetch._crawl_latest_data(tickers, run=state["run"])

    def live_prices():
        with helper_open:
            fetch._fetch_live_prices(tickers, run=state.get("run"))

    return {"crawl": crawl, "live_prices": live_prices}
```

In `main` import only `scan_run`, and replace the `phases = {...}` and `report = run_phases(...)` statements with:

```python
    with contextlib.ExitStack() as helper_open:
        phases = {**_fetch_phases(tickers, state, helper_open),
                  "enrichment": lambda: _enrichment(tickers, state["frames"], steps)}
        report = run_phases(phases, BoundedTally(), top=args.top)
```

- [ ] **Step 4: Run the file again; it must pass**

Expected: 10 passed.

- [ ] **Step 5: `known-traps.md`**

In `## Async market-data path (v262)`, first bullet, `it goes through `fetch._run_bounded`.` becomes
`it goes through `fetch._run_bounded` or the base scan's Yahoo helper (v282).` Then add below
`## The trade digest (v282): checked on every use, or not used`:

```markdown
## The Yahoo helper (v282): one process per base scan

`scanning/yahoo_helper.py` keeps one spawned process for the base scan's Yahoo requests. It ends before the analysis.

- **It is passed down as `run=`, never looked up.** Only `scan_run._fetch_phase` opens one. The stop monitor, the SHORT
  lane, the re-quote and the sector frames start a process of their own. A module-level "current helper" would mix a
  monitor's request into a scan: do not add one.
- **Module state survives from request to request.** A worker function that caches anything, or that counts, must have
  that state cleared in `yahoo_helper._forget_last_request`. Else an old price answers a failed request, or a count
  comes home twice. The Alpaca provider, its bucket and its breaker stay on purpose.
- **One request at a time.** yfinance is not safe for concurrent downloads: never raise `max_workers`.
- **A timeout is final, a crash is not.** After a crash the same request goes to `_run_bounded`. After either, the rest
  of the scan does. Look for `scan.yahoo_helper_*` in the heartbeat's swallowed counts.
- **A pool worker does not notice that its parent died:** it waits for a job for ever. `_end_with_parent` ends it; any
  other long-lived worker needs the same.
```

- [ ] **Step 6: `architecture.md`, `DEPLOY_HETZNER.md` and `AGENTS.md`**

`architecture.md`: in the paragraph `**Async scan fetches (v262).**`, `yfinance stays in a spawned process
(`fetch._run_bounded`)` becomes `yfinance stays in a spawned process (`fetch._run_bounded`, or the base scan's helper)`.
Directly below the paragraph `**Scan speed (v282).**` add:

```markdown
**Yahoo helper (v282).** `scan_run._fetch_phase` runs the crawl and the live prices inside `yahoo_helper.for_scan(tickers)`: one spawned process for all their Yahoo requests, with the contract of `fetch._run_bounded` and passed down as `run=`. It starts with the scan when the watchlist holds a spot metal or the last scan needed it, else with the first request, and has ended before the breadth step. Every other caller has no `run` and keeps one process per request. Traps: `known-traps.md` § The Yahoo helper (v282).
```

`DEPLOY_HETZNER.md`, in `### v282 scan and issue under 30 seconds`, directly above `**Undo.**`:

````markdown
The Yahoo helper (release B). While a scan fetches there is one `spawn_main` process that lives for most of the phase,
and none of it is left during the analysis. The stop monitor and the SHORT lane still start short ones:

```bash
bash scripts/ops/ssh-hetzner.sh "docker top swing-bot -eo pid,etimes,rss,args | grep spawn_main"
```

| Swallowed tag | Meaning |
|---|---|
| `scan.yahoo_helper_timeout` | one request ran out of time; the rest of that scan used a process per request |
| `scan.yahoo_helper_crash` | the process died, often for lack of memory; the request was repeated the old way |
| `scan.yahoo_helper_start`, `scan.yahoo_helper_close` | the process could not be started or ended: look at the server's memory |
| `scan.yahoo_helper_request` | a fetch raised an error, as `scan.run_bounded` counted it before |

````

Its **Undo** sentence "The digest, the guard and the new-ticker rule have no switch" becomes "The digest, the guard, the
new-ticker rule and the Yahoo helper have no switch".

`AGENTS.md`: `v282 trade digest, new tickers (`warming`)` becomes `v282 trade digest, Yahoo helper, new tickers (`warming`)`,
14 bytes more.

- [ ] **Step 7: Verify**

```bash
python scripts/dev/doc_section.py docs/claude/known-traps.md "The Yahoo helper"
python -c "print(len(open('AGENTS.md', 'rb').read().replace(b'\r\n', b'\n')))"
git grep -n "yahoo_helper" -- docs/claude docs/deploy
git grep -ln "_run_bounded" -- .claude/skills .claude/agents docs/guide
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python scripts/dev/complexity_gate.py
```

Expected: the section; at most `32768`; hits in all three documents; no skill, agent or guide chapter to align; `0 failed`;
`VERDICT: PASS`.

- [ ] **Step 8: Commit**

```bash
git add scripts/dev/profile_scan_phases.py tests/dev/test_profile_scan_phases.py
git commit -m "feat(v282): the phase profiler counts each helper request once"
git add docs/claude/known-traps.md docs/claude/architecture.md docs/deploy/DEPLOY_HETZNER.md AGENTS.md
git commit -m "docs(v282): the Yahoo helper, what it may not share and how to watch it"
```
