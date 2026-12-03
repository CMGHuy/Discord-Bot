# v262 — Async fetch path and quote freshness, part 3b: the delta crawl on the async path

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v262-async-fetch-and-quote-freshness-design.md](../specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md)
**Index:** [2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md](2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md) — Global Constraints, Contracts, Parallelisation and Handoff live there and bind the task below.

Task V262-11b, split from V262-11 (part 3, `2026-12-03-v262-async-fetch-and-quote-freshness_3-scan-phases.md`), which runs first. Production runs `DAILY_DELTA_FETCH=true` and `MARKETDATA_LAYER=on` (read-only check, 2026-12-03), so these window and full fetches are the live crawl's network calls.

### Task V262-11b: Delta crawl on the async path (ranged async bars, alpaca-all window and full fetch)

**Model:** opus — production's crawl runs this path (`DAILY_DELTA_FETCH=true`); a window fetch that frames or counts differently from the sync one corrupts the delta caches' proof of continuity.

**Gate:** needs V262-11 merged (same `fetch.py`, ledger order).

**Split:** added while writing part 3. The index ledger had no async form of `daily_delta.provider_window` (Alpaca ranged bars through `router.daily_bars_between`, which has no V262-8 hook) or of `provider_full`, yet with the delta flag on these are the crawl's only network calls (index `## Handoff` 3: "every network sub-call of the crawl").

**Files:**
- Modify: `swingbot/core/marketdata/providers/alpaca_async.py` (`_bars` gains `end=None`; new `daily_bars_between`)
- Modify: `tests/marketdata/test_alpaca_async_bars.py` (append two tests)
- Modify: `swingbot/core/scanning/fetch_async.py` (imports; new `_between_batches`, `_ask_between`, `delta_window`, `delta_full`)
- Modify: `swingbot/core/scanning/fetch.py` (`_delta_window_fetch`, `_delta_full_fetch`; new `_async_alpaca_basis`, `_async_delta_full`)
- Create: `tests/scanning/test_delta_async.py` (suite `scanning`)

**Interfaces:**
- Consumes: V262-4b `AsyncAlpaca._bars(tickers, timeframe, start)`, `_paged_bars`, `to_yf_daily`; V262-9 `fetch_async._client(asker)`, `_deadline(key, default)`, `_batch_results(got)`, `ask_bars`, `async_on`; V262-8 `router.split_alpaca(tickers)`, `router.daily_bars(tickers, period, yf_fetch, *, ask_bars=None)`; existing `daily_delta.BASIS_ALPACA`, `daily_delta._alpaca_only(frames)`, `daily_delta._count(provider, asked, got)`, `alpaca_provider.ROWS_PER_PAGE`, `base.SOURCE_ALPACA`, `fetch._bounded_delta_call`.
- Produces:
  - `async AsyncAlpaca.daily_bars_between(tickers: list[str], start: date, end: date) -> dict[str, pd.DataFrame]` — same keys, columns and values as `AlpacaProvider.daily_bars_between` (Adjustment.ALL): bars dated `start..end` inclusive, the end clamped to `now - SIP_DELAY`.
  - `fetch_async.delta_window(tickers: list[str], start: date, end: date, *, asker: Asker = Asker.SCAN) -> dict` — `provider_window`'s alpaca-all answer on md_loop.
  - `fetch_async.delta_full(tickers: list[str], *, asker: Asker = Asker.SCAN) -> dict` — `provider_full`'s alpaca-all answer with the async bars hook.

**Design notes:**
- **Same answer as the sync worker.** `delta_window` copies `router.daily_bars_between`'s batching (`max(1, ROWS_PER_PAGE // rows)` symbols per request, `rows = days * 252 // 365 + 10`) and tags each frame `alpaca`. It then filters and counts with `daily_delta`'s own `_alpaca_only` and `_count`, so the counter rows are the ones `provider_window` writes. `delta_full` is `provider_full`'s body with `ask_bars=` passed to `router.daily_bars`. A test feeds both paths the same frames and asserts equal keys, tags and counter rows.
- **Routing guard.** `router.split_alpaca` admits only eligible symbols, and none at all when the provider is inactive or its breaker open, so the async window never routes round a disabled provider (`daily_bars_between` answers `{}` then too).
- **Only the alpaca-all basis moves.** The yfinance basis (`_yf_frames`, a `yf_safe.download`) keeps `_bounded_delta_call` in a spawned process (Global Constraints). So do `off`, `shadow` and a sync fallback.
- **Telemetry.** Today `cold_fetch_s` records only the full fetch's time (`_bounded_delta_call`), and so does the async path (`_async_delta_full`). Router `_stats["alpaca"]` was incremented inside the spawned delta worker and so never reached the scan's process. The async path does not add it either, so the visible numbers are unchanged.
- Counter rows land in this process directly and are flushed by `delta_update`'s own `finally: counters.flush()`. No `except` is added.

- [ ] **Step 1: Write the failing async-client tests** — append to `tests/marketdata/test_alpaca_async_bars.py`

Add `date` to the file's `from datetime import ...` line, then append:

```python
# --- V262-11b: ranged daily bars ----------------------------------------------

def test_ranged_bars_match_the_sync_provider_and_clamp_the_end():
    start, end = date(2026, 9, 1), date(2026, 9, 25)
    rec = Recorder(respond=_paged)
    got = _run(_async(rec).daily_bars_between(TICKERS, start, end))
    sync = ap.AlpacaProvider("k", "s", "iex", client=SyncFake(_merged_raw()), now=lambda: NOW)
    want = sync.daily_bars_between(TICKERS, start, end)
    assert set(got) == set(want) == {"AAPL", "MSFT", "BRK-B"}
    for ticker in want:
        pd.testing.assert_frame_equal(got[ticker], want[ticker])
    first = rec.requests[0].url.params
    assert first["start"] == datetime(2026, 9, 1, tzinfo=timezone.utc).isoformat()
    assert first["end"] == (NOW - ap.SIP_DELAY).isoformat()      # end + 1 day is past now - 16 min


def test_a_past_range_keeps_its_own_end():
    rec = Recorder()
    _run(_async(rec).daily_bars_between(["AAPL"], date(2026, 8, 3), date(2026, 8, 7)))
    assert rec.requests[0].url.params["end"] == datetime(2026, 8, 8, tzinfo=timezone.utc).isoformat()
```

- [ ] **Step 2: Write the failing scan tests** — `tests/scanning/test_delta_async.py`

```python
"""v262 V262-11b: the delta crawl's alpaca-all fetches on the async path."""
from __future__ import annotations

import inspect
from datetime import date

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata import async_mode, daily_delta, md_loop
from swingbot.core.marketdata.providers import alpaca_async, router
from swingbot.core.marketdata.shared import counters
from swingbot.core.marketdata.shared.kinds import Asker
from swingbot.core.scanning import fetch, fetch_async

START, END = date(2026, 11, 20), date(2026, 12, 3)
FRAMES = {"A": pd.DataFrame({"Close": [1.0]}), "B": pd.DataFrame({"Close": [2.0]})}


class FakeAsync:
    def __init__(self, fail=()):
        self.fail, self.calls = set(fail), []

    async def daily_bars_between(self, tickers, start, end):
        self.calls.append((list(tickers), start, end))
        if set(tickers) & self.fail:
            raise alpaca_async.AlpacaMiss("batch failed")
        return {t: FRAMES[t].copy() for t in tickers if t in FRAMES}

    async def daily_bars(self, tickers, period):
        self.calls.append((list(tickers), period))
        return {t: FRAMES[t].copy() for t in tickers if t in FRAMES}


@pytest.fixture
def client(monkeypatch, inline_md_loop):
    fake = FakeAsync()
    monkeypatch.setattr(alpaca_async, "from_config", lambda **kw: fake)
    monkeypatch.setattr(router, "split_alpaca",
                        lambda ts: ([t for t in ts if t != "SAP.DE"], [t for t in ts if t == "SAP.DE"]))
    return fake


@pytest.fixture
def counted(monkeypatch):
    rows = []
    monkeypatch.setattr(counters, "count", lambda *a, **k: rows.append((a, k)))
    return rows


@pytest.fixture
def mode(monkeypatch):
    def set_mode(value):
        monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
        monkeypatch.setattr(config, "MARKETDATA_ASYNC", value)
        async_mode.reset_warned()
    yield set_mode
    async_mode.reset_warned()


def _tagged(tickers):
    out = {t: FRAMES[t].copy() for t in tickers if t in FRAMES}
    for df in out.values():
        df.attrs["source"] = "alpaca"
    return out


def test_delta_window_answers_and_counts_like_provider_window(client, counted, monkeypatch):
    monkeypatch.setattr(router, "daily_bars_between", lambda ts, s, e: _tagged(ts))
    with router.asker_scope(Asker.SCAN):
        want = daily_delta.provider_window(["A", "B", "C"], START, END, daily_delta.BASIS_ALPACA)
        sync_rows = list(counted)
        counted.clear()
        got = fetch_async.delta_window(["A", "B", "C"], START, END)
    assert set(got) == set(want) == {"A", "B"}
    assert all(df.attrs["source"] == "alpaca" for df in got.values())
    assert counted == sync_rows                         # fetched 2, failed 1, same asker
    assert client.calls == [(["A", "B", "C"], START, END)]


def test_delta_window_batches_as_daily_bars_between_does(client, counted, monkeypatch):
    monkeypatch.setattr(fetch_async, "ROWS_PER_PAGE", 20)       # 13 days -> 18 rows -> 1 symbol each
    fetch_async.delta_window(["A", "B"], START, END)
    assert [c[0] for c in client.calls] == [["A"], ["B"]]


def test_a_failed_window_batch_counts_as_failed_and_keeps_the_rest(client, counted, monkeypatch):
    monkeypatch.setattr(fetch_async, "ROWS_PER_PAGE", 20)
    client.fail.add("B")
    assert set(fetch_async.delta_window(["A", "B"], START, END)) == {"A"}
    # daily_delta._count calls counters.count(provider, kind, asker, outcome, n=...)
    assert [(a[3], k["n"]) for a, k in counted] == [("fetched", 1), ("failed", 1)]


def test_delta_window_never_asks_for_spot_or_unroutable_symbols(client, counted):
    fetch_async.delta_window(["A", "XAUUSD", "SAP.DE"], START, END)
    assert client.calls == [(["A"], START, END)]


def test_delta_full_is_provider_full_with_the_async_bars_hook(client, counted, monkeypatch):
    seen = {}

    def fake_daily_bars(tickers, period, yf_fetch, *, ask_bars=None):
        seen.update(tickers=list(tickers), period=period, yf=yf_fetch(["X"], period))
        parts = ask_bars([["A"], ["B"]], period)
        out = {}
        for part in parts:
            out.update(part or {})
        out["A"].attrs["source"] = "alpaca"
        out["B"].attrs["source"] = "yfinance"           # never kept: alpaca-all only
        return out
    monkeypatch.setattr(router, "daily_bars", fake_daily_bars)
    got = fetch_async.delta_full(["A", "B"])
    assert set(got) == {"A"}
    assert seen == {"tickers": ["A", "B"], "period": config.DEFAULT_HISTORY_PERIOD, "yf": {}}
    assert sorted(c[0] for c in client.calls) == [["A"], ["B"]]


@pytest.mark.parametrize("value,basis,async_path", [
    ("on", daily_delta.BASIS_ALPACA, True),
    ("on", daily_delta.BASIS_YF, False),
    ("off", daily_delta.BASIS_ALPACA, False)])
def test_window_routing_by_mode_and_basis(mode, monkeypatch, value, basis, async_path):
    mode(value)
    seen = []
    monkeypatch.setattr(fetch_async, "delta_window", lambda ts, s, e: seen.append("async") or {})
    monkeypatch.setattr(fetch, "_run_bounded",
                        lambda fn, args, timeout, label: seen.append(fn.__name__) or ({}, [], 0.1))
    fetch._delta_window_fetch(["A"], START, END, basis)
    assert seen == (["async"] if async_path else ["_delta_provider_worker"])


def test_async_full_fetch_records_its_time(mode, monkeypatch):
    mode("on")
    monkeypatch.setattr(fetch_async, "delta_full", lambda ts: _tagged(ts))
    monkeypatch.setattr(fetch, "_run_bounded", lambda *a, **k: pytest.fail("spawned"))
    fetch.reset_fetch_stats()
    assert set(fetch._delta_full_fetch(["A"], daily_delta.BASIS_ALPACA)) == {"A"}
    assert len(fetch.fetch_stats()["cold_fetch_s"]) == 1


def test_the_delta_chunk_still_hands_both_fetchers_to_delta_update():
    src = inspect.getsource(fetch._delta_chunk)
    assert "fetch_window=_delta_window_fetch" in src and "fetch_full=_delta_full_fetch" in src
```

- [ ] **Step 3: Run the tests to verify they fail**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/marketdata/test_alpaca_async_bars.py` — Expected: FAIL — `AttributeError: 'AsyncAlpaca' object has no attribute 'daily_bars_between'`.
- `python scripts/dev/testrun.py file tests/scanning/test_delta_async.py` — Expected: FAIL — `AttributeError: module 'swingbot.core.scanning.fetch_async' has no attribute 'delta_window'`.

- [ ] **Step 4: Ranged bars** — `swingbot/core/marketdata/providers/alpaca_async.py`

The datetime import becomes `from datetime import date, datetime, timedelta, timezone`. Replace `_bars` and add `daily_bars_between` after `daily_bars`:

```python
    async def _bars(self, tickers, timeframe: str, start: datetime, end: datetime | None = None) -> dict:
        latest = self._now() - SIP_DELAY          # one clamp for the whole batch
        end = latest if end is None else min(end, latest)
        by_symbol = {to_alpaca_symbol(t): t for t in tickers}
        params = {"symbols": ",".join(by_symbol), "timeframe": timeframe,
                  "start": _iso(start), "end": _iso(end), "adjustment": "all",
                  "feed": "sip", "limit": ROWS_PER_PAGE}
        raw = await self._paged_bars(params, len(by_symbol))
        return {by_symbol[s]: df for s, df in _frames_from_raw(raw).items() if s in by_symbol}
```

```python
    async def daily_bars_between(self, tickers: list[str], start: date, end: date) -> dict[str, pd.DataFrame]:
        """Same keys, columns and values as AlpacaProvider.daily_bars_between
        (Adjustment.ALL): bars dated start..end inclusive, end clamped to
        now - SIP_DELAY."""
        lo = datetime(start.year, start.month, start.day, tzinfo=timezone.utc)
        hi = datetime(end.year, end.month, end.day, tzinfo=timezone.utc) + timedelta(days=1)
        raw = await self._bars(tickers, "1Day", lo, hi)
        return {t: to_yf_daily(df) for t, df in raw.items() if not df.empty}
```

- [ ] **Step 5: Window and full fetch** — `swingbot/core/scanning/fetch_async.py`

Add to the imports:

```python
from swingbot.core.marketdata import daily_delta
from swingbot.core.marketdata.providers.alpaca_provider import ROWS_PER_PAGE
from swingbot.core.marketdata.providers.base import SOURCE_ALPACA
```

Append:

```python
def _between_batches(tickers: list, start, end) -> list:
    """router.daily_bars_between's batching: as many symbols per request as
    one page of `rows` bars each holds."""
    rows = (end - start).days * 252 // 365 + 10
    n = max(1, ROWS_PER_PAGE // rows)
    return [tickers[i:i + n] for i in range(0, len(tickers), n)]


def _ask_between(batches: list, start, end, asker: Asker) -> list:
    async def call():
        client = _client(asker)
        if client is None:
            return None
        return await asyncio.gather(*(client.daily_bars_between(b, start, end) for b in batches),
                                    return_exceptions=True)

    got = md_loop.run(call, _deadline("COLD_FETCH_TIMEOUT_SECONDS", 180),
                      f"async ranged daily bars x{len(batches)} batch(es)")
    return [None] * len(batches) if got is None else _batch_results(list(got))


def delta_window(tickers: list, start, end, *, asker: Asker = Asker.SCAN) -> dict:
    """daily_delta.provider_window's alpaca-all answer on md_loop: ranged bars
    for the Alpaca-routable tickers (router.split_alpaca: eligible, provider
    active, breaker closed), tagged alpaca, filtered and counted with
    daily_delta's own helpers so the counter rows match the sync worker's."""
    tickers = list(tickers)
    wanted, _ = router.split_alpaca(spot_metals.split_spot(tickers)[1])
    got: dict = {}
    if wanted:
        for part in _ask_between(_between_batches(wanted, start, end), start, end, asker):
            got.update(part or {})
    for df in got.values():
        df.attrs["source"] = SOURCE_ALPACA
    got = daily_delta._alpaca_only(got)
    daily_delta._count(PROVIDER_ALPACA, len(tickers), len(got))
    return got


def delta_full(tickers: list, *, asker: Asker = Asker.SCAN) -> dict:
    """daily_delta.provider_full's alpaca-all answer with the async bars hook:
    router.daily_bars with no yfinance, Alpaca-sourced frames only."""
    tickers = list(tickers)
    frames = router.daily_bars(tickers, config.DEFAULT_HISTORY_PERIOD, lambda ts, p: {},
                               ask_bars=lambda batches, period: ask_bars(batches, period, asker=asker))
    got = daily_delta._alpaca_only(frames)
    daily_delta._count(PROVIDER_ALPACA, len(tickers), len(got))
    return got
```

- [ ] **Step 6: Route the delta fetchers** — `swingbot/core/scanning/fetch.py`

Replace `_delta_window_fetch` and `_delta_full_fetch` with:

```python
def _async_alpaca_basis(basis: str) -> bool:
    """v262: the alpaca-all basis takes the async path; the yfinance basis
    keeps the spawned worker (yfinance never runs in this process)."""
    return basis == daily_delta.BASIS_ALPACA and fetch_async.async_on()


def _delta_window_fetch(tickers, start: date, end: date, basis: str) -> dict:
    if _async_alpaca_basis(basis):
        return fetch_async.delta_window(list(tickers), start, end)
    return _bounded_delta_call("window", tickers, start, end, basis)


def _async_delta_full(tickers) -> dict:
    """The full fetch on the async path, timed like _bounded_delta_call's."""
    started = time.monotonic()
    frames = fetch_async.delta_full(list(tickers))
    _fetch_stats["cold_fetch_s"].append(round(time.monotonic() - started, 3))
    return frames


def _delta_full_fetch(tickers, basis: str) -> dict:
    if _async_alpaca_basis(basis):
        return _async_delta_full(tickers)
    return _bounded_delta_call("full", tickers, None, None, basis)
```

- [ ] **Step 7: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/marketdata/test_alpaca_async_bars.py` — Expected: PASS (the V262-4/4b tests unchanged).
- `python scripts/dev/testrun.py file tests/scanning/test_delta_async.py` — Expected: PASS (10 passed).
- `python scripts/dev/testrun.py file tests/scanning/test_frames_async.py` — Expected: PASS.
- `python scripts/dev/complexity_gate.py` — Expected: no function in the three modules at or above 15.

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/marketdata/providers/alpaca_async.py tests/marketdata/test_alpaca_async_bars.py swingbot/core/scanning/fetch_async.py swingbot/core/scanning/fetch.py tests/scanning/test_delta_async.py
git commit -m "feat(scanning): v262 delta crawl on the async path -- ranged async bars, alpaca-all window and full fetch (V262-11b)"
```

