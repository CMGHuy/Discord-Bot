# v281 — Production headroom — Part 4: spot metals and daily bars

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-22-v281-production-headroom-design.md](../specs/2026-12-22-v281-production-headroom-design.md)
**Index:** [2026-12-22-v281-production-headroom_0-index.md](2026-12-22-v281-production-headroom_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope: two independent savings. V281-12 fetches both spot metals in one worker process instead of one each. V281-13
stops the daily-bar writer from rewriting an Alpaca file whose bars did not change, which today makes the refresher
rebuild the admin's views for nothing.

Order: none. The files are disjoint and the tests each task owns need no database, so both may run at once. Phase 2 may
be built while release 1 is measured, on its own branch, but is not merged before V281-11 has recorded its session.
Line numbers are of `298b5a766`; find the place by its text when they have moved.

# Phase 2 — Spot fetch, bar writes and memory

### Task V281-12: Spot metals share one worker

**Model:** sonnet — one function split into four, with a crash path and a timeout path that must not be confused.

**Files:**
- Modify: `swingbot/core/scanning/fetch.py:469-513`
- Modify: `tests/scanning/test_crawl_spot.py`
- Modify: `tests/scanning/test_frames_async.py:27-74,115-120`

**Interfaces:**
- Consumes: `_run_bounded(fn, args, timeout_seconds, label)` (result, or `None` for a crash **and** for a timeout),
  `_spot_daily_worker(ticker, period) -> (frame or None, reason)`, `_log_spot_outcome`, `swallowed`; all unchanged.
- Produces, in `fetch.py`:
  - `_spot_batch_worker(tickers: tuple[str, ...], period: str) -> dict[str, tuple]`, `{ticker: (frame or None, reason)}`
  - `_spot_outcomes(tickers: list, period: str, timeout: int) -> dict[str, tuple]` (private to this file)
  - `_spot_one_by_one(tickers: list, period: str, timeout: int) -> dict[str, tuple]` (private to this file)
  - `_crawl_spot(tickers, progress=None) -> dict` keeps its signature and result.

**Rules:**
- The per-symbol fallback runs only after a **crash**. After a timeout both metals are skipped for that scan: a retry
  could cost another 180 s per symbol. `elapsed >= timeout` is a timeout, so a crash right at the limit is skipped too.
- A symbol that raises inside the worker is answered: counted, given its own reason, never retried.
- `_spot_batch_worker` stays a module-level function: `spawn` pickles it by name.
- Do not touch `_SPAWN_CTX`, `_counted_call`, `_run_bounded` or the live-price spot worker. No yfinance call moves into
  the bot process.
- `runstate.is_stop_requested` reads the database. The two fixtures below stub it, so these tests never skip.

- [ ] **Step 1: Write the failing tests**

In `tests/scanning/test_crawl_spot.py`, replace the import block with:

```python
import logging
import pickle
import types

import pandas as pd
import pytest

from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.marketdata import spot_metals as sm
from swingbot.core.scanning import fetch
```

In its `crawl` fixture, add one line below the `ProcessPoolExecutor` patch:

```python
    monkeypatch.setattr(fetch.runstate, "is_stop_requested", lambda: False)     # else it reads the database
```

The four existing tests stay as they are. Append:

```python
#: --- v281: the metals share one worker ------------------------------------------------------
METALS = ["XAUUSD", "XAGUSD"]
PERIOD = "2y"
SPOT_FRAME = sm.scale_frame(_frame(), READING)
NO_ANSWER = "spot quote unavailable (spot fetch failed or timed out)"


class _Workers:
    """fetch._run_bounded, faked on its own clock: records (worker, args); the
    shared worker answers ``shared`` after ``takes`` seconds, a one-symbol
    worker answers a frame."""
    def __init__(self):
        self.now, self.takes, self.shared, self.calls = 1000.0, 1.0, None, []

    def monotonic(self):
        return self.now

    def run(self, fn, args, timeout_seconds, label):
        self.calls.append((fn, args))
        self.now += self.takes
        return self.shared if fn is fetch._spot_batch_worker else (SPOT_FRAME, "")


@pytest.fixture
def workers(monkeypatch, caplog):
    fake = _Workers()
    monkeypatch.setattr(fetch, "_run_bounded", fake.run)
    monkeypatch.setattr(fetch, "time", types.SimpleNamespace(monotonic=fake.monotonic))
    monkeypatch.setattr(fetch.config, "COLD_FETCH_TIMEOUT_SECONDS", 180)
    monkeypatch.setattr(fetch.config, "DEFAULT_HISTORY_PERIOD", PERIOD)
    monkeypatch.setattr(fetch.runstate, "is_stop_requested", lambda: False)
    caplog.set_level(logging.INFO, logger=fetch.log.name)
    return fake


def _batch_call():
    return fetch._spot_batch_worker, (("XAUUSD", "XAGUSD"), PERIOD)


def _skips(caplog):
    return [r.getMessage() for r in caplog.records if "skipping new-signal scan" in r.getMessage()]


def test_two_metals_share_one_worker(workers):
    workers.shared = {t: (SPOT_FRAME, "") for t in METALS}
    assert set(fetch._crawl_spot(METALS)) == set(METALS)
    assert workers.calls == [_batch_call()]


def test_the_shared_worker_can_be_sent_to_a_spawned_process():
    assert pickle.loads(pickle.dumps(fetch._spot_batch_worker)) is fetch._spot_batch_worker


def test_one_raising_symbol_leaves_the_others_frame(monkeypatch, crawl, caplog):
    def batch(tickers, period):
        if tickers == ["XAUUSD"]:
            raise RuntimeError("quote feed down")
        return {"XAGUSD": SPOT_FRAME}
    monkeypatch.setattr(fetch, "get_daily_data_batch", batch)
    tag = "scan.spot_batch_worker"
    before = swallowed_mod.snapshot().get(tag, {}).get("count", 0)
    assert set(fetch._crawl_spot(METALS)) == {"XAGUSD"}
    assert swallowed_mod.snapshot()[tag]["count"] == before + 1
    assert _skips(caplog) == ["XAUUSD: skipping new-signal scan -- spot quote unavailable "
                              "(spot fetch failed: RuntimeError: quote feed down)"]


def test_each_symbol_keeps_its_own_miss_reason(monkeypatch, crawl, caplog):
    """The router's record is read right after each symbol's fetch, not after the last one."""
    from swingbot.core.marketdata.providers import router
    fetched = []
    monkeypatch.setattr(fetch, "get_daily_data_batch", lambda tickers, period: fetched.extend(tickers) or {})
    monkeypatch.setattr(router, "spot_miss_reason", lambda t: f"{t} after {len(fetched)} fetch(es)")
    assert fetch._crawl_spot(METALS) == {}
    assert [m.split("unavailable ")[1] for m in _skips(caplog)] == [
        "(XAUUSD after 1 fetch(es))", "(XAGUSD after 2 fetch(es))"]


def test_a_crashed_worker_falls_back_to_one_worker_per_symbol(workers):
    workers.takes = 179.0                                       # inside the budget: a crash
    assert set(fetch._crawl_spot(METALS)) == set(METALS)
    assert workers.calls == [_batch_call(), (fetch._spot_daily_worker, ("XAUUSD", PERIOD)),
                             (fetch._spot_daily_worker, ("XAGUSD", PERIOD))]


def test_a_timed_out_worker_skips_both_metals_without_a_fallback(workers, caplog):
    from swingbot.core.scanning.scan_run import ScanProgress
    workers.takes = 180.0
    progress = ScanProgress()
    assert fetch._crawl_spot(METALS, progress) == {}
    assert workers.calls == [_batch_call()]
    assert _skips(caplog) == [f"{t}: skipping new-signal scan -- {NO_ANSWER}" for t in METALS]
    assert progress.done == 2


def test_no_spot_symbols_means_no_worker(workers):
    assert fetch._crawl_spot([]) == {}
    assert workers.calls == []


def test_a_stop_request_before_the_worker_starts_none(workers, monkeypatch):
    monkeypatch.setattr(fetch.runstate, "is_stop_requested", lambda: True)
    assert fetch._crawl_spot(METALS) == {}
    assert workers.calls == []


@pytest.mark.parametrize("stop_after,served", [(1, set()), (2, {"XAUUSD"})])
def test_a_stop_request_ends_the_fallback(workers, monkeypatch, caplog, stop_after, served):
    """After the crash, and again between the two one-symbol workers."""
    monkeypatch.setattr(fetch.runstate, "is_stop_requested", lambda: len(workers.calls) >= stop_after)
    assert set(fetch._crawl_spot(METALS)) == served
    assert len(workers.calls) == stop_after
    assert _skips(caplog) == []                                 # not asked is not "unavailable"
```

In `tests/scanning/test_frames_async.py`:

```diff
--- a/tests/scanning/test_frames_async.py
+++ b/tests/scanning/test_frames_async.py
@@ -27,6 +27,7 @@
 @pytest.fixture(autouse=True)
 def _scan(monkeypatch):
     monkeypatch.setattr(config, "DAILY_DELTA_FETCH", False)
+    monkeypatch.setattr(fetch.runstate, "is_stop_requested", lambda: False)     # else it reads the database
     monkeypatch.setattr(config, "BATCH_FETCH_CHUNK_SIZE", 100)
     monkeypatch.setattr(fetch, "_with_cached_depth", lambda ticker, df: df)
     monkeypatch.setattr(fetch, "_load_cached_daily", lambda t: _frame("cache") if t == "WARM" else None)
@@ -65,8 +66,8 @@
         calls.append((fn, args))
         if fn is fetch._fetch_one_ticker:
             return args[0], _frame("yfinance")
-        if fn is fetch._spot_daily_worker:
-            return _spot_frame(), ""
+        if fn is fetch._spot_batch_worker:
+            return {t: (_spot_frame(), "") for t in args[0]}
         if fn is fetch._timed_daily_batch:
             return {t: _frame() for t in args[0]}, 0.5
         pytest.fail(f"unexpected worker {fn}")
@@ -116,7 +117,7 @@
     mode("on")
     out = fetch._crawl_latest_data(["XAUUSD", "AAPL"])
     assert set(out) == {"XAUUSD", "AAPL"}
-    assert spawned == [(fetch._spot_daily_worker, ("XAUUSD", config.DEFAULT_HISTORY_PERIOD))]
+    assert spawned == [(fetch._spot_batch_worker, (("XAUUSD",), config.DEFAULT_HISTORY_PERIOD))]
     assert frames == [(["AAPL"], config.DEFAULT_HISTORY_PERIOD)]
 
 
```

- [ ] **Step 2: Run the tests to see them fail**

```bash
python scripts/dev/testrun.py file tests/scanning/test_crawl_spot.py
python scripts/dev/testrun.py file tests/scanning/test_frames_async.py
```

Expected: 8 failures in the first file (`no attribute '_spot_batch_worker'`, or two one-symbol workers where one shared
worker is expected) and 4 in the second, all for the missing name. The four older crawl tests pass.

- [ ] **Step 3: Share the worker**

In `swingbot/core/scanning/fetch.py`:

```diff
--- a/swingbot/core/scanning/fetch.py
+++ b/swingbot/core/scanning/fetch.py
@@ -466,6 +466,10 @@
     return [(t, _with_cached_depth(t, resolved.get(t))) for t in tickers]
 
 
+#: The skip reason when a spot worker crashed or ran out of time.
+_SPOT_NO_ANSWER = "spot fetch failed or timed out"
+
+
 def _spot_daily_worker(ticker: str, period: str) -> tuple:
     """v109 worker body for one spot symbol: its spot-scaled frame, or None
     plus the reason the router recorded -- that record lives in this worker
@@ -489,21 +493,63 @@
              a["spot_price"], a["spot_underlying"], a["futures_price"])
 
 
+def _spot_batch_worker(tickers: tuple[str, ...], period: str) -> dict[str, tuple]:
+    """v281 worker body for the scan's spot metals: {ticker: (frame or None,
+    reason)}, every ticker answered. One worker process serves them all; a
+    symbol that raises is counted here (_counted_call carries the count home)
+    and becomes its own reason, so it cannot cost the others their frame.
+    Module-level so spawn can pickle it."""
+    out: dict[str, tuple] = {}
+    for ticker in tickers:
+        try:
+            out[ticker] = _spot_daily_worker(ticker, period)
+        except Exception as exc:
+            swallowed(log, "scan.spot_batch_worker", exc, "Crawl: spot fetch for %s failed: %s",
+                      ticker, exc, level=logging.ERROR, exc_info=True)
+            out[ticker] = None, f"spot fetch failed: {type(exc).__name__}: {exc}"
+    return out
+
+
+def _spot_one_by_one(tickers: list, period: str, timeout: int) -> dict[str, tuple]:
+    """The fallback after a crashed shared worker: one bounded worker per
+    symbol, once each. A stop request leaves the rest unanswered."""
+    out: dict[str, tuple] = {}
+    for ticker in tickers:
+        if runstate.is_stop_requested():
+            break
+        out[ticker] = _run_bounded(
+            _spot_daily_worker, (ticker, period), timeout,
+            label=f"Crawl: spot fetch for {ticker}") or (None, _SPOT_NO_ANSWER)
+    return out
+
+
+def _spot_outcomes(tickers: list, period: str, timeout: int) -> dict[str, tuple]:
+    """{ticker: (frame or None, reason)} from one shared worker (v281).
+    _run_bounded answers None for a crash and for a timeout alike, so the
+    elapsed time tells them apart: a crash falls back to one worker per
+    symbol, a timeout skips every metal for this scan (a retry would cost
+    another full budget per symbol)."""
+    if not tickers or runstate.is_stop_requested():
+        return {}
+    started = time.monotonic()
+    answered = _run_bounded(_spot_batch_worker, (tuple(tickers), period), timeout,
+                            label=f"Crawl: spot fetch for {', '.join(tickers)}")
+    if answered is not None:
+        return answered
+    if time.monotonic() - started >= timeout:
+        return dict.fromkeys(tickers, (None, _SPOT_NO_ANSWER))
+    return _spot_one_by_one(tickers, period, timeout)
+
+
 def _crawl_spot(tickers: list, progress: "ScanProgress" = None) -> dict:
     """v109: spot metals skip the disk cache (a scaled frame is never cached)
     and the cold path's single-ticker fallback (candidate_symbols() would
-    alias XAUUSD to UNSCALED GC=F). One bounded worker per symbol; the
-    outcome is logged here, in the scan's own process. A skipped symbol is
+    alias XAUUSD to UNSCALED GC=F). v281: one bounded worker for all of them;
+    the outcome is logged here, in the scan's own process. A skipped symbol is
     simply absent -- _scan_one's existing "no frame" path, never futures."""
-    period = config.DEFAULT_HISTORY_PERIOD
     timeout = int(getattr(config, "COLD_FETCH_TIMEOUT_SECONDS", 180))
     out: dict = {}
-    for ticker in tickers:
-        if runstate.is_stop_requested():
-            break
-        df, reason = _run_bounded(
-            _spot_daily_worker, (ticker, period), timeout,
-            label=f"Crawl: spot fetch for {ticker}") or (None, "spot fetch failed or timed out")
+    for ticker, (df, reason) in _spot_outcomes(tickers, config.DEFAULT_HISTORY_PERIOD, timeout).items():
         _log_spot_outcome(ticker, df, reason)
         if df is not None:
             out[ticker] = df
```

- [ ] **Step 4: Run the tests to see them pass**

```bash
python scripts/dev/testrun.py file tests/scanning/test_crawl_spot.py
python scripts/dev/testrun.py file tests/scanning/test_frames_async.py
python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py
python scripts/dev/testrun.py file tests/dev/test_profile_scan_phases.py
python scripts/dev/testrun.py file tests/scanning/test_crawl_delta_path.py
python scripts/dev/complexity_gate.py
```

Expected: `0 failed`, and the gate reports nothing new. Only the last test file needs the local database; if it reports
skips, start the container and run it again.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/fetch.py tests/scanning/test_crawl_spot.py tests/scanning/test_frames_async.py
git commit -m "perf(v281): spot metals share one fetch worker"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only.

### Task V281-13: No bar rewrite when nothing changed

**Model:** sonnet — a small change in the only writer of the daily bar files; a wrong "equal" would keep an old bar.

**Files:**
- Modify: `swingbot/core/marketdata/daily_delta.py:416-453`
- Create: `tests/marketdata/test_daily_delta_no_change.py`

**Interfaces:**
- Consumes: `rth_guard.REWRITE_RTOL` (`1e-9`), `read_daily`, `read_meta`, `_next_meta`, `data_store.atomic_write_csv`;
  all unchanged. From tests: the fixtures and helpers of `tests/marketdata/test_daily_delta_guard.py`.
- Produces, in `daily_delta.py`:
  - `_same_bars(existing: pd.DataFrame | None, merged: pd.DataFrame) -> bool`
  - `_persist(ticker: str, basis: str, existing: pd.DataFrame | None, merged: pd.DataFrame) -> None`
  - `write_daily` keeps its signature and still returns the merged frame.

**Why it happens:** a bar the guard **stays** holding is newer than the sidecar's `last_verified`, so `_apply_delta` calls
`write_daily` on every scan. The guard drops the bar, the merge equals the file, and the file is written again with
the same content. Its new mtime moves `fingerprints.bars_signature`, and the refresher rebuilds. Which production
tickers have a held bar is not verified; do not name any. The fixtures use an invented one.

**Rules:**
- The **yfinance-basis CSV is always written**: `data_refresh.is_stale` and `admin/freshness._daily_stale` read its mtime.
  Both Alpaca bases (`alpaca-all`, `alpaca-rth`) use the comparison.
- Equal means: same index, same columns, every value within `abs(new - old) <= 1e-9 * (1 + abs(old))`, NaN equal to NaN.
  Anything in doubt is different and is written, including a missing or unreadable file (`read_daily` returns `None`).
- The comparison runs under the lease, against the frame `write_daily` already read there. It adds no file read.
- The sidecar is written only when it differs from the stored one. A new `anchor_checked`, `last_verified` or
  `last_full_fetch` is a difference, so it still lands.
- `_mark_anchor_checked` stays as it is: at most one sidecar write per ticker and day.

- [ ] **Step 1: Write the failing tests**

Create `tests/marketdata/test_daily_delta_no_change.py`:

```python
"""v281: write_daily leaves an Alpaca file alone when its bars did not change.

The file and its sidecar are part of fingerprints.bars_signature, so a rewrite
of equal content makes the refresher rebuild the admin's views for nothing. The
held bar below is invented; frames are on the guard's FLAT_GUARD basis."""
import os
from datetime import date

import numpy as np
import pandas as pd
import pytest

from swingbot import config
from swingbot.core.analytics import fingerprints
from swingbot.core.marketdata import daily_delta as dd, data_store
from swingbot.core.marketdata.shared.kinds import Asker
from tests.marketdata.daily_fakes import Market
from tests.marketdata.test_daily_delta_guard import (
    D1, D2, D3, NOW, OHLCV, _cached, _days, _frame, _seed, _week, bins, env, repo)  # noqa: F401
from tests.marketdata.test_rth_guard import FLAT_GUARD, _set

D0 = date(2026, 10, 12)
OLD_NS = 1_700_000_000_000_000_000          # a stamp no write in this run can produce
LEAK = {**FLAT_GUARD, "High": 105.0}        # D2's night print: the guard holds it


@pytest.fixture(autouse=True)
def alpaca(monkeypatch):
    monkeypatch.setattr(dd, "basis_for", lambda ticker: dd.BASIS_ALPACA)


def _age(*paths):
    """Backdate the files, so that any later write shows whatever the clock's resolution."""
    for path in paths:
        os.utime(path, ns=(OLD_NS, OLD_NS))


def _paths(basis=dd.BASIS_ALPACA):
    return dd.cache_file("AAPL", basis), dd.meta_path("AAPL", basis)


def _untouched(path):
    return os.stat(path).st_mtime_ns == OLD_NS


def _meta(basis=dd.BASIS_ALPACA, **kw):
    base = dict(basis=basis, last_full_fetch="2026-10-12", last_verified=D1.isoformat(),
                anchor_date="2026-01-05", anchor_close=100.0, anchor_checked="2026-10-14")
    dd._write_meta("AAPL", basis, dd.DailyMeta(**{**base, **kw}))


def _stored(rows, **meta):
    """A cache file and sidecar holding ``rows``, both backdated."""
    _seed(rows)
    _meta(**meta)
    _age(*_paths())


def _write(rows, **kw):
    return dd.write_daily("AAPL", _frame(rows), basis=dd.BASIS_ALPACA,
                          **{"full": False, "now": NOW, **kw})


def test_a_held_bar_scanned_twice_moves_neither_the_file_nor_the_signature(bins, repo):
    _stored({D0: FLAT_GUARD, D1: FLAT_GUARD})
    bins({"AAPL": _set(_week(), "02:00", D2, High=105.0)})
    before = fingerprints.bars_signature(["AAPL"])
    for _ in range(2):
        out = _write({D0: FLAT_GUARD, D1: FLAT_GUARD, D2: LEAK, D3: FLAT_GUARD})
        assert _days(out) == [D0, D1]
    assert _untouched(_paths()[0]) and _untouched(_paths()[1])
    assert fingerprints.bars_signature(["AAPL"]) == before


def test_unrounded_floats_do_not_count_as_a_change(bins, repo):
    odd = {"Open": 100.0 / 3, "High": 0.1 + 33.3, "Low": 100.0 / 7, "Close": 200.0 / 7, "Volume": 1e6 / 3}
    _stored({D0: odd, D1: odd})
    bins({"AAPL": _week()})
    _write({D0: odd, D1: {k: v * (1 + 1e-12) for k, v in odd.items()}})
    assert _untouched(_paths()[0])


def test_a_genuinely_new_bar_still_writes(bins, repo):
    _stored({D1: FLAT_GUARD})
    bins({"AAPL": _week()})
    before = fingerprints.bars_signature(["AAPL"])
    _write({D1: FLAT_GUARD, D2: FLAT_GUARD})
    assert _days(_cached()) == [D1, D2]
    assert dd.read_meta("AAPL", dd.BASIS_ALPACA).last_verified == D2.isoformat()
    assert fingerprints.bars_signature(["AAPL"]) != before


def test_a_changed_value_still_writes(bins, repo):
    _stored({D1: FLAT_GUARD, D2: FLAT_GUARD})
    bins({"AAPL": _week()})
    _write({D1: FLAT_GUARD, D2: {**FLAT_GUARD, "Volume": 32100.0}})
    assert _cached().loc[pd.Timestamp(D2), "Volume"] == 32100.0
    assert not _untouched(_paths()[0])


def test_an_anchor_check_lands_without_a_csv_write(bins, repo):
    _stored({D1: FLAT_GUARD})
    bins({})
    _write({D1: FLAT_GUARD}, anchor_checked="2026-10-15")
    assert _untouched(_paths()[0])
    assert dd.read_meta("AAPL", dd.BASIS_ALPACA).anchor_checked == "2026-10-15"


def test_a_full_refetch_of_the_same_bars_records_its_date_only(bins, repo):
    _stored({D1: FLAT_GUARD, D2: FLAT_GUARD})
    bins({})
    _write({D1: FLAT_GUARD, D2: FLAT_GUARD}, full=True)
    assert _untouched(_paths()[0])
    meta = dd.read_meta("AAPL", dd.BASIS_ALPACA)
    assert (meta.last_full_fetch, meta.last_verified) == ("2026-10-15", D2.isoformat())


def test_the_yfinance_file_is_always_written(bins, repo):
    path, _ = _paths(dd.BASIS_YF)
    rows = {D1: FLAT_GUARD, D2: FLAT_GUARD}
    data_store.atomic_write_csv(_frame(rows), path)
    _age(path)
    dd.write_daily("AAPL", _frame(rows, source="yfinance"), basis=dd.BASIS_YF, full=False, now=NOW)
    assert not _untouched(path)


def test_an_unreadable_file_is_replaced(bins, repo):
    path, _ = _paths()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(b"")
    _age(path)
    bins({"AAPL": _week()})
    _write({D1: FLAT_GUARD}, full=True)
    assert _days(_cached()) == [D1]


def test_the_rebuilt_alpaca_basis_is_left_alone_too():
    rows = {D1: FLAT_GUARD, D2: FLAT_GUARD}
    path, _ = _paths(dd.BASIS_ALPACA_RTH)
    data_store.atomic_write_csv(_frame(rows), path)
    _age(path)
    fresh = _frame(rows)
    fresh.attrs[dd.BAR_BASIS_ATTR] = dd.BASIS_ALPACA_RTH
    dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA_RTH, full=False, now=NOW)
    assert _untouched(path)


def test_repeated_scans_with_a_held_bar_serve_the_same_frame(monkeypatch):
    """Through delta_update, with a guard that never lets the newest bar in."""
    today = date(2026, 10, 16)
    market = Market()
    window, full = market.providers(today)
    monkeypatch.setattr(dd, "_guarded", lambda t, closed, basis, now: closed[closed.index < pd.Timestamp(D3)])

    def scan():
        return dd.delta_update(["AAPL"], asker=Asker.SCAN, today=today,
                               fetch_window=window, fetch_full=full)["AAPL"]
    scan()
    first = scan()                       # the first warm scan also stamps the anchor check
    _age(*_paths())
    second = scan()
    assert _untouched(_paths()[0]) and _untouched(_paths()[1])
    pd.testing.assert_frame_equal(second, first, check_freq=False)
    assert pd.Timestamp(D3) not in second.index


def _pair(**new):
    old = _frame({D1: FLAT_GUARD, D2: FLAT_GUARD})
    return old, old.assign(**new)


@pytest.mark.parametrize("close,same", [
    ([100.0, 100.0], True),
    ([100.0, 100.0 + 1.0e-7], True),          # band: 1e-9 * (1 + 100) = 1.01e-7
    ([100.0, 100.0 + 1.1e-7], False),
    ([100.0, np.nan], False),
])
def test_same_bars_band(close, same):
    assert dd._same_bars(*_pair(Close=close)) is same


def test_same_bars_shape():
    old, new = _pair(Close=[100.0, np.nan])
    assert dd._same_bars(new, new.copy()) is True                    # NaN equals NaN
    assert dd._same_bars(None, old) is False
    assert dd._same_bars(old, old.iloc[:1]) is False
    assert dd._same_bars(old, old[OHLCV[:-1]]) is False
    moved = old.copy()
    moved.index = old.index + pd.Timedelta(days=1)
    assert dd._same_bars(old, moved) is False
```

- [ ] **Step 2: Run the tests to see them fail**

```bash
python scripts/dev/testrun.py file tests/marketdata/test_daily_delta_no_change.py
```

Expected: 11 failures. Six are files that were rewritten although nothing changed; five are
`no attribute '_same_bars'`. The four that guard today's behaviour already pass: a new bar, a changed value, the yfinance file and an
unreadable file.

- [ ] **Step 3: Compare before writing**

In `swingbot/core/marketdata/daily_delta.py`:

```diff
--- a/swingbot/core/marketdata/daily_delta.py
+++ b/swingbot/core/marketdata/daily_delta.py
@@ -413,6 +413,29 @@
     return rewritten.kept
 
 
+def _same_bars(existing: pd.DataFrame | None, merged: pd.DataFrame) -> bool:
+    """v281: `merged` holds what the file holds -- same index, same columns, every
+    value within rth_guard's float-noise band, NaN equal to NaN. A missing or
+    unreadable file (None) is different, so it is written."""
+    if existing is None or list(existing.columns) != list(merged.columns):
+        return False
+    if not existing.index.equals(merged.index):
+        return False
+    old, new = existing.astype(float), merged.astype(float)
+    same = ((new - old).abs() <= rth_guard.REWRITE_RTOL * (1.0 + old.abs())) | (new.isna() & old.isna())
+    return bool(same.to_numpy().all())
+
+
+def _persist(ticker: str, basis: str, existing: pd.DataFrame | None, merged: pd.DataFrame) -> None:
+    """Write the CSV unless an Alpaca file already holds these bars (v281): its
+    mtime is part of fingerprints.bars_signature, so a rewrite of equal content
+    makes the refresher rebuild views for nothing. The yfinance file is always
+    written: data_refresh.is_stale and the admin's freshness label read its mtime."""
+    if basis != BASIS_YF and _same_bars(existing, merged):
+        return
+    data_store.atomic_write_csv(merged, cache_file(ticker, basis))
+
+
 def write_daily(ticker: str, fresh: pd.DataFrame, *, basis: str, full: bool,
                 today: date | None = None, now: datetime | None = None,
                 anchor_checked: str | None = None) -> pd.DataFrame | None:
@@ -445,10 +468,11 @@
             merged = merge_adjusted(existing, closed, ticker, "daily", data_store._align_tz)
         if merged is None or merged.empty:
             return existing
-        data_store.atomic_write_csv(merged, cache_file(ticker, basis))
-        meta = _next_meta(read_meta(ticker, basis), merged, basis, full, today, anchor_checked,
+        _persist(ticker, basis, existing, merged)
+        stored = read_meta(ticker, basis)
+        meta = _next_meta(stored, merged, basis, full, today, anchor_checked,
                           vendor=closed, through=through)
-        if meta is not None:
+        if meta is not None and meta != stored:
             _write_meta(ticker, basis, meta)
     return merged
 
```

Also extend the `write` rule in the module docstring, after "never shallower than the file.":

```text
           v281: an Alpaca file that already holds these bars is not rewritten
           (its mtime is part of fingerprints.bars_signature); the yfinance
           file always is (data_refresh.is_stale reads its mtime).
```

- [ ] **Step 4: Run the tests to see them pass**

```bash
python scripts/dev/testrun.py file tests/marketdata/test_daily_delta_no_change.py
python scripts/dev/testrun.py file tests/marketdata/test_daily_delta.py
python scripts/dev/testrun.py file tests/marketdata/test_daily_delta_guard.py
python scripts/dev/testrun.py file tests/marketdata/test_daily_delta_parity.py
python scripts/dev/testrun.py file tests/marketdata/test_daily_delta_rth_basis.py
python scripts/dev/testrun.py file tests/marketdata/test_persist_rule.py
python scripts/dev/complexity_gate.py
```

Expected: `0 failed`, no skips, the five existing files unedited, and the gate reports nothing new (`write_daily` ends
at 11).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/marketdata/daily_delta.py tests/marketdata/test_daily_delta_no_change.py
git commit -m "perf(v281): daily bars are not rewritten when nothing changed"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only.
