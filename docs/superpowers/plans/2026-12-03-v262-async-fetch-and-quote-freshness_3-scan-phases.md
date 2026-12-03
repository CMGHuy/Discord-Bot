# v262 — Async fetch path and quote freshness, part 3: scan phases on the async path

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v262-async-fetch-and-quote-freshness-design.md](../specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md)
**Index:** [2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md](2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md) — Global Constraints, Contracts, Parallelisation and Handoff live there and bind every task below.

Tasks V262-9, V262-9b, V262-10 and V262-11; V262-11b continues in part 3b (`2026-12-03-v262-async-fetch-and-quote-freshness_3b-delta-crawl.md`). V262-9b was split from V262-9 for size. V262-11b was split from V262-11 while writing: the delta crawl, which production runs, needs a ranged async bars call that no earlier task provides. They run in that order, because each edits `fetch.py` and/or `fetch_async.py` after the one before.

Production facts these tasks rest on (read-only check, 2026-12-03): `MARKETDATA_LAYER=on` and `DAILY_DELTA_FETCH=true`. With the delta flag on, the crawl reaches the network through `_delta_window_fetch` / `_delta_full_fetch` (V262-11b); `_cold_chunk` serves the flag-off crawl, the delta chunk's failure fallback and both `_fetch_frames` sites (V262-11).

### Task V262-9: `fetch_async`: md_loop-backed `ask` / `ask_bars` hooks, per-loop client, test fixture

**Model:** opus — the seam between the scan thread and the md_loop; a client bound to the wrong loop or a miss mistaken for an answer is a silent production fault.

**Gate:** needs V262-7, V262-8 and V262-8b merged. Check with `git grep -n "def gate_for" -- swingbot/core/marketdata/md_loop.py` and `git grep -n "def price_batch_quote_times" -- swingbot/core/marketdata/data.py`; no hit on either means stop and report.

**Split:** this task creates the module with the mode checks and the two Alpaca hooks; V262-9b appends the bounded yfinance workers, `live_prices` and `daily_frames`.

**Files:**
- Create: `swingbot/core/scanning/fetch_async.py`
- Modify: `tests/scanning/conftest.py` (imports; new `_InlineMdLoop` and fixture `inline_md_loop`)
- Create: `tests/scanning/test_fetch_async.py` (suite `scanning`, directory already in it)

**Interfaces:**
- Consumes: V262-2 `async_mode.effective_mode() -> str`, `async_mode.reset_warned()`; V262-4/V262-5 `alpaca_async.from_config(*, gate=None, slot=None, client=None) -> AsyncAlpaca | None`, `async AsyncAlpaca.latest_quote_answers(tickers, max_trade_age_s)`, `async AsyncAlpaca.latest_price_answers(tickers, max_trade_age_s)`, `async AsyncAlpaca.daily_bars(tickers, period)`; V262-6/V262-7 `md_loop.run(fn, deadline_s, label)`, `md_loop.submit(fn, label)`, `md_loop.sync_fallback()`, `md_loop.generation()`, `md_loop.slot()`, `md_loop.gate_for(provider, asker)`.
- Produces (index `## Contracts`, V262-9):
  - `async_on() -> bool` — `effective_mode() == "on" and not md_loop.sync_fallback()`; `shadow_on() -> bool` — `effective_mode() == "shadow"`.
  - `ask_quotes(kind: str, wanted: list[str], *, asker: Asker = Asker.SCAN) -> tuple[dict, frozenset]` — the router's `ask` hook (`kind` is `"quote"` or `"price"`); `({}, frozenset())` on a deadline, a failure or no active provider.
  - `ask_bars(batches: list[list[str]], period: str, *, asker: Asker = Asker.SCAN) -> list[dict | None]` — the router's `ask_bars` hook; batches gathered concurrently on the loop (the md_loop slot caps requests in flight), `None` for a failed batch, all `None` on a deadline.
  - `reset_clients() -> None` (tests); `_clients` (the per-loop client cache); private `_client(asker)`, `_deadline(key, default) -> float`, `_batch_results(got) -> list` (V262-11b reuses all three).
  - Fixture `inline_md_loop` (`tests/scanning/conftest.py`): `md_loop.run`/`submit` run the coroutine with `asyncio.run` in the test's thread, `gate_for` always allows and records its askers, `slot` is `contextlib.nullcontext`, `generation` bumps once per run. It yields an `_InlineMdLoop` with `labels`, `askers`, `errors`, `generation`. (V262-9b adds the `bounded_*` swaps.)

**Design notes:**
- **One client per loop generation and asker.** The `AsyncAlpaca` (and so its HTTP/2 keep-alive pool) is cached in `_clients` under `(md_loop.generation(), asker, ALPACA_API_KEY_ID, ALPACA_DATA_FEED_LIVE)`. It is built and read only inside the coroutines, on the loop thread, so the dict needs no lock. A restarted loop gets a fresh client, because an httpx pool belongs to the loop that opened it. When `from_config` answers `None` (provider disabled, no keys, breaker open), nothing is cached and the hook answers as an Alpaca miss.
- **A miss stays a miss.** `ask_quotes` on a deadline or failure answers `({}, frozenset())`: every wanted symbol is unpriced and none is an old print, so the router hands them all to its yfinance fallback, as after a sync `AlpacaMiss` (spec § Error handling). The trade-age window is `int(config.ALPACA_MAX_TRADE_AGE_SECONDS)`, as `router._ask_alpaca` reads it.
- **Deadlines** reuse the existing per-batch budgets: `LIVE_PRICE_TIMEOUT_SECONDS` (60) for quotes and `COLD_FETCH_TIMEOUT_SECONDS` (180) for bars, as `_run_bounded` used them.
- No `except` is added, so the swallowed ratchet's `BASELINE` does not move. A failed bars batch comes back from `asyncio.gather(..., return_exceptions=True)` as a value and is logged once at INFO.

- [ ] **Step 1: Add the `inline_md_loop` fixture** — `tests/scanning/conftest.py`

Replace the first line (`import pytest`) with:

```python
import asyncio
import concurrent.futures
import contextlib

import pytest
```

Append after the `stub_batch_fetch` fixture:

```python
class _InlineMdLoop:
    """What inline_md_loop records: run/submit labels, the askers whose budget
    gate was built, what fn raised, and the generation -- bumped once per run,
    so a cached client never outlives the asyncio.run loop it was built on."""

    def __init__(self):
        self.labels, self.askers, self.errors = [], [], []
        self.generation = 0

    def call(self, fn, label):
        self.labels.append(label)
        self.generation += 1
        return asyncio.run(fn())


@pytest.fixture
def inline_md_loop(monkeypatch):
    """v262: md_loop.run/submit run the coroutine in the test's own thread
    (asyncio.run), never on a loop thread; the budget gate always allows and
    the slot is a no-op. `run` keeps md_loop's contract: fn raising gives None."""
    from swingbot.core.marketdata import md_loop
    from swingbot.core.scanning import fetch_async
    state = _InlineMdLoop()

    def run(fn, deadline_s, label):
        try:
            return state.call(fn, label)
        except Exception as exc:
            state.errors.append(exc)
            return None

    def submit(fn, label):
        fut = concurrent.futures.Future()
        try:
            fut.set_result(state.call(fn, label))
        except Exception as exc:
            fut.set_exception(exc)
        return fut

    def gate_for(provider, asker):
        state.askers.append(asker)

        async def gate(kind):
            return True
        return gate

    monkeypatch.setattr(md_loop, "run", run)
    monkeypatch.setattr(md_loop, "submit", submit)
    monkeypatch.setattr(md_loop, "gate_for", gate_for)
    monkeypatch.setattr(md_loop, "slot", contextlib.nullcontext)
    monkeypatch.setattr(md_loop, "generation", lambda: state.generation)
    fetch_async.reset_clients()
    yield state
    fetch_async.reset_clients()
```

- [ ] **Step 2: Write the failing tests** — `tests/scanning/test_fetch_async.py`

```python
"""v262 V262-9 / V262-9b: fetch_async -- md_loop-backed router hooks."""
from __future__ import annotations

import asyncio
import threading

import pytest

from swingbot import config
from swingbot.core.marketdata import async_mode, md_loop
from swingbot.core.marketdata.providers import alpaca_async
from swingbot.core.marketdata.shared.kinds import Asker
from swingbot.core.scanning import fetch_async

AGE = int(config.ALPACA_MAX_TRADE_AGE_SECONDS)


class FakeAsync:
    """Stands in for AsyncAlpaca: answers from tables, records each call and
    the most bars requests it saw in flight at once."""

    def __init__(self):
        self.quotes = {"AAPL": "qA"}
        self.prices = {"AAPL": 1.0}
        self.bars = {"AAPL": "fA", "MSFT": "fM", "NVDA": "fN"}
        self.fail = set()
        self.calls, self.built = [], []
        self.active = self.max_active = 0

    async def latest_quote_answers(self, tickers, age):
        self.calls.append(("quote", list(tickers), age))
        if "quote" in self.fail:
            raise alpaca_async.AlpacaMiss("boom")
        return {t: self.quotes[t] for t in tickers if t in self.quotes}, frozenset({"OLD"} & set(tickers))

    async def latest_price_answers(self, tickers, age):
        self.calls.append(("price", list(tickers), age))
        return {t: self.prices[t] for t in tickers if t in self.prices}, frozenset()

    async def daily_bars(self, tickers, period):
        self.calls.append(("bars", list(tickers), period))
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        await asyncio.sleep(0.01)
        self.active -= 1
        if tickers[0] in self.fail:
            raise alpaca_async.AlpacaMiss("batch failed")
        return {t: self.bars[t] for t in tickers if t in self.bars}


@pytest.fixture(autouse=True)
def _fresh():
    fetch_async.reset_clients()
    yield
    fetch_async.reset_clients()
    async_mode.reset_warned()


@pytest.fixture
def client(monkeypatch):
    fake = FakeAsync()

    def from_config(**kw):
        fake.built.append(kw)
        return fake
    monkeypatch.setattr(alpaca_async, "from_config", from_config)
    return fake


@pytest.fixture
def mode(monkeypatch):
    def set_mode(value, layer="on"):
        monkeypatch.setattr(config, "MARKETDATA_ASYNC", value)
        monkeypatch.setattr(config, "MARKETDATA_LAYER", layer)
        async_mode.reset_warned()
    return set_mode


# --- mode -------------------------------------------------------------------

@pytest.mark.parametrize("value,layer,on,shadow", [
    ("off", "on", False, False), ("on", "on", True, False), ("shadow", "on", False, True),
    ("on", "off", False, False), ("shadow", "count", False, False)])
def test_async_on_and_shadow_on_follow_the_effective_mode(mode, value, layer, on, shadow):
    mode(value, layer)
    assert (fetch_async.async_on(), fetch_async.shadow_on()) == (on, shadow)


def test_a_sync_fallback_turns_async_off_for_the_rest_of_the_scan(mode, monkeypatch):
    mode("on")
    monkeypatch.setattr(md_loop, "sync_fallback", lambda: True)
    assert fetch_async.async_on() is False


# --- ask_quotes ---------------------------------------------------------------

def test_ask_quotes_runs_the_quote_answers_on_the_loop(inline_md_loop, client):
    got, old = fetch_async.ask_quotes("quote", ["AAPL", "OLD"])
    assert got == {"AAPL": "qA"} and old == frozenset({"OLD"})
    assert client.calls == [("quote", ["AAPL", "OLD"], AGE)]
    assert inline_md_loop.askers == [Asker.SCAN]
    assert inline_md_loop.labels == ["async quote answers x2"]


def test_ask_quotes_price_kind_at_another_asker(inline_md_loop, client):
    assert fetch_async.ask_quotes("price", ["AAPL"], asker=Asker.BACKGROUND) == (
        {"AAPL": 1.0}, frozenset())
    assert client.calls == [("price", ["AAPL"], AGE)]
    assert inline_md_loop.askers == [Asker.BACKGROUND]


def test_a_failed_call_leaves_every_symbol_unpriced(inline_md_loop, client):
    client.fail.add("quote")
    assert fetch_async.ask_quotes("quote", ["AAPL"]) == ({}, frozenset())
    assert len(inline_md_loop.errors) == 1


def test_no_active_provider_is_unpriced_and_never_cached(inline_md_loop, monkeypatch):
    monkeypatch.setattr(alpaca_async, "from_config", lambda **kw: None)
    assert fetch_async.ask_quotes("quote", ["AAPL"]) == ({}, frozenset())
    assert fetch_async._clients == {}


def test_one_client_per_loop_generation_and_asker(inline_md_loop, client, monkeypatch):
    gen = {"n": 1}
    monkeypatch.setattr(md_loop, "generation", lambda: gen["n"])
    fetch_async.ask_quotes("quote", ["AAPL"])
    fetch_async.ask_quotes("quote", ["AAPL"])
    assert len(client.built) == 1
    fetch_async.ask_quotes("quote", ["AAPL"], asker=Asker.BACKGROUND)
    assert len(client.built) == 2
    gen["n"] = 2                      # a restarted loop never reuses the old pool
    fetch_async.ask_quotes("quote", ["AAPL"])
    assert len(client.built) == 3
    assert client.built[0]["slot"] is md_loop.slot and callable(client.built[0]["gate"])


# --- ask_bars -------------------------------------------------------------------

def test_ask_bars_gathers_the_batches_concurrently_in_order(inline_md_loop, client):
    out = fetch_async.ask_bars([["AAPL"], ["MSFT"], ["NVDA"]], "2y")
    assert out == [{"AAPL": "fA"}, {"MSFT": "fM"}, {"NVDA": "fN"}]
    assert client.max_active == 3
    assert inline_md_loop.labels == ["async daily bars x3 batch(es)"]


def test_a_failed_batch_is_none_and_the_others_survive(inline_md_loop, client):
    client.fail.add("MSFT")
    assert fetch_async.ask_bars([["AAPL"], ["MSFT"]], "2y") == [{"AAPL": "fA"}, None]


def test_a_late_bars_call_is_none_for_every_batch(monkeypatch, client):
    monkeypatch.setattr(md_loop, "run", lambda fn, deadline_s, label: None)
    assert fetch_async.ask_bars([["AAPL"], ["MSFT"]], "2y") == [None, None]


def test_deadlines_reuse_the_existing_batch_budgets(monkeypatch, client):
    seen = []
    monkeypatch.setattr(md_loop, "run", lambda fn, deadline_s, label: seen.append(deadline_s))
    monkeypatch.setattr(config, "LIVE_PRICE_TIMEOUT_SECONDS", 42)
    monkeypatch.setattr(config, "COLD_FETCH_TIMEOUT_SECONDS", 99)
    fetch_async.ask_quotes("quote", ["AAPL"])
    fetch_async.ask_bars([["AAPL"]], "2y")
    assert seen == [42.0, 99.0]


def test_the_inline_fixture_starts_no_loop_thread(inline_md_loop, client):
    fetch_async.ask_quotes("quote", ["AAPL"])
    assert not any(t.name.startswith("md-loop-") for t in threading.enumerate())
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_fetch_async.py`
Expected: FAIL — `ImportError: cannot import name 'fetch_async' from 'swingbot.core.scanning'`.

- [ ] **Step 4: Write the module** — `swingbot/core/scanning/fetch_async.py`

```python
"""v262: the scan's async market-data glue (index Contracts, V262-9).

The scan thread calls these. Alpaca requests run on md_loop (one asyncio loop
per process, never the Discord loop) through the router's and data's hooks,
so cache reads, leases, write-back, old-print handling, fallback labels and
counters stay one code path; only the network call is swapped. yfinance never
runs in this process on the async path: the router's yfinance fallback is
handed bounded callables that run top-level workers through
fetch._run_bounded (a spawned process). The bounded call lives here, in
scanning, so marketdata never imports scanning.

Spot metals are never priced here (a spot quote can reach yfinance in
process); fetch keeps sending them to the spawned worker.
"""
from __future__ import annotations

import asyncio
import logging

from swingbot import config
from swingbot.core.marketdata import md_loop
from swingbot.core.marketdata.async_mode import effective_mode
from swingbot.core.marketdata.providers import alpaca_async
from swingbot.core.marketdata.shared.kinds import PROVIDER_ALPACA, Asker

log = logging.getLogger(__name__)

#: {(loop generation, asker, key id, live feed): AsyncAlpaca}. Read and written
#: only inside the coroutines, on the md_loop thread, so it needs no lock. A
#: client never outlives its loop: its HTTP/2 pool belongs to that loop.
_clients: dict = {}


def async_on() -> bool:
    """The scan takes the async path: mode `on`, and no sync fallback yet in
    this scan (two md_loop restarts turn it on until the next begin_scan)."""
    return effective_mode() == "on" and not md_loop.sync_fallback()


def shadow_on() -> bool:
    return effective_mode() == "shadow"


def reset_clients() -> None:
    """Tests: forget every cached client."""
    _clients.clear()


def _deadline(key: str, default: int) -> float:
    return float(getattr(config, key, default))


def _client(asker: Asker):
    """This loop's AsyncAlpaca for `asker`, built on first use. None, never
    cached, when the sync router has no active Alpaca provider."""
    key = (md_loop.generation(), asker, config.ALPACA_API_KEY_ID, config.ALPACA_DATA_FEED_LIVE)
    client = _clients.get(key)
    if client is None:
        client = alpaca_async.from_config(gate=md_loop.gate_for(PROVIDER_ALPACA, asker),
                                          slot=md_loop.slot)
        if client is not None:
            _clients[key] = client
    return client


def ask_quotes(kind: str, wanted: list[str], *, asker: Asker = Asker.SCAN) -> tuple[dict, frozenset]:
    """router.latest_quotes' `ask` hook: AsyncAlpaca.latest_<kind>_answers on
    md_loop. A deadline, a failure or no active provider answers
    ({}, frozenset()) -- every symbol unpriced, none an old print -- so the
    router's yfinance fallback takes them, as after a sync AlpacaMiss."""
    symbols = list(wanted)
    age = int(config.ALPACA_MAX_TRADE_AGE_SECONDS)

    async def call():
        client = _client(asker)
        if client is None:
            return None
        return await getattr(client, f"latest_{kind}_answers")(symbols, age)

    got = md_loop.run(call, _deadline("LIVE_PRICE_TIMEOUT_SECONDS", 60),
                      f"async {kind} answers x{len(symbols)}")
    if got is None:
        return {}, frozenset()
    answers, old = got
    return dict(answers or {}), frozenset(old or ())


def _batch_results(got: list) -> list:
    """gather(return_exceptions=True) results: a raised batch is None."""
    failed = [r for r in got if isinstance(r, BaseException)]
    if failed:
        log.info("async daily bars: %d of %d batch(es) failed (%s)", len(failed), len(got), failed[0])
    return [None if isinstance(r, BaseException) else (r or {}) for r in got]


def ask_bars(batches: list[list[str]], period: str, *, asker: Asker = Asker.SCAN) -> list:
    """router.daily_bars' `ask_bars` hook: every batch's AsyncAlpaca.daily_bars
    gathered on md_loop (the md_loop slot caps requests in flight). A failed
    batch is None, as _attempt_many answers it; a deadline makes them all None."""
    jobs = [list(b) for b in batches]

    async def call():
        client = _client(asker)
        if client is None:
            return None
        return await asyncio.gather(*(client.daily_bars(b, period) for b in jobs),
                                    return_exceptions=True)

    got = md_loop.run(call, _deadline("COLD_FETCH_TIMEOUT_SECONDS", 180),
                      f"async daily bars x{len(jobs)} batch(es)")
    if got is None:
        return [None] * len(jobs)
    return _batch_results(list(got))
```

- [ ] **Step 5: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/scanning/test_fetch_async.py` — Expected: PASS (16 passed).
- `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py` — Expected: PASS (no `except` added).
- `python scripts/dev/complexity_gate.py` — Expected: no function in `fetch_async.py` at or above 15.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/fetch_async.py tests/scanning/conftest.py tests/scanning/test_fetch_async.py
git commit -m "feat(scanning): v262 fetch_async -- md_loop ask/ask_bars hooks, per-loop client, inline_md_loop fixture (V262-9)"
```

### Task V262-9b: `fetch_async`: bounded yfinance workers, `live_prices`, `daily_frames`

**Model:** opus — yfinance must never run in-process on the async path, and the live-price labels must match the sync worker's bucket for bucket.

**Gate:** needs V262-9 merged (`swingbot/core/scanning/fetch_async.py` exists).

**Files:**
- Modify: `swingbot/core/scanning/fetch_async.py` (imports; append `_yf_quote_worker`, `_yf_daily_worker`, `_bounded`, `bounded_yf_quotes`, `bounded_yf_daily`, `live_prices`, `daily_frames`)
- Modify: `tests/scanning/conftest.py` (`inline_md_loop` swaps the two `bounded_*` callables)
- Modify: `tests/scanning/test_fetch_async.py` (imports; append tests)

**Interfaces:**
- Consumes: V262-8b `data.get_current_price_batch(tickers, *, allow_stale=True, asker=Asker.SCAN, ask=None, yf_fetch=None)`, `data.get_daily_data_batch(tickers, period="2y", *, ask_bars=None, yf_fetch=None)`, `data.price_batch_quote_times()`; V260-7 `data.price_batch_sources()`; V262-9 `ask_quotes`, `ask_bars`; existing `fetch._run_bounded(fn, args, timeout_seconds, label)`, `data._yf_quote_details(tickers) -> {ticker: QuoteDetail}`, `data._yf_daily_batch(tickers, period) -> {ticker: DataFrame}`, `counters.snapshot_and_clear() -> list`, `counters.merge(rows)`, `router.last_source(ticker)`, `spot_metals.split_spot(tickers)`.
- Produces (index `## Contracts`, V262-9):
  - `bounded_yf_quotes(tickers: list[str]) -> dict[str, QuoteDetail]`, `bounded_yf_daily(tickers: list[str], period: str) -> dict` — `fetch._run_bounded` over the top-level workers `_yf_quote_worker(tickers)` / `_yf_daily_worker(tickers, period)`, each returning `(result, counter rows)`; the rows are merged into this process's counters; `{}` on failure or timeout.
  - `live_prices(tickers: list[str]) -> tuple[dict[str, float], dict[str, str], dict[str, datetime | None]]` — prices, source labels, quote times, for the non-spot tickers only (spot is dropped; fetch prices it on the spawned worker).
  - `daily_frames(tickers: list[str], period: str) -> dict`.
  - Fixture `inline_md_loop` now also swaps `fetch_async.bounded_yf_quotes` / `bounded_yf_daily` for direct calls of the worker bodies (no spawned process).

**Design notes:**
- **yfinance stays in a process.** The workers are module-level so spawn can pickle them. Each returns its D9 counter rows (`counters.snapshot_and_clear()`), as `_price_batch_with_sources` does, because the child exits after the call; `_bounded` merges them. `fetch` is imported inside `_bounded`, so `fetch.py` can import this module at the top (V262-10) without a cycle. Timeouts reuse `LIVE_PRICE_TIMEOUT_SECONDS` (quotes) and `COLD_FETCH_TIMEOUT_SECONDS` (daily).
- **Labels as the sync worker builds them** (V260-8): the layer's label (`price_batch_sources()`, same thread as the pricing call), else `router.last_source(t)`, else `"none"`. Times are `price_batch_quote_times()`: each served quote's own time, `None` for unknown age.
- **Spot never priced here.** `data._marked_quotes`'s spot branch calls `router.latest_quotes(spot, _yf_quote_details)` in-process, which can reach yfinance. `live_prices` drops spot symbols and V262-10 sends them to the spawned worker (index `## Handoff`).
- **One behaviour difference to know about** (recorded for the shadow soak): the layer's last-good fallback (`data._stale_batch_fallback`, labelled `stale`) reads the in-process `_last_good_batch_price`. In the spawned sync worker that dict starts empty on every call; on the async path it lives in the bot process, so a ticker the layer cannot answer may be served its last good price (within `_LAST_GOOD_BATCH_PRICE_TTL_SECONDS`), labelled `stale` with no quote time. That is the fallback working as designed, not a new rule.
- No `except` is added.

- [ ] **Step 1: Swap the bounded callables in the fixture** — `tests/scanning/conftest.py`

In `inline_md_loop`, insert before the first `fetch_async.reset_clients()`:

```python
    monkeypatch.setattr(fetch_async, "bounded_yf_quotes",
                        lambda tickers: fetch_async._yf_quote_worker(tickers)[0])
    monkeypatch.setattr(fetch_async, "bounded_yf_daily",
                        lambda tickers, period: fetch_async._yf_daily_worker(tickers, period)[0])
```

and extend its docstring's first sentence with: "; fetch_async's bounded yfinance calls run their worker body directly, never in a spawned process".

- [ ] **Step 2: Write the failing tests** — `tests/scanning/test_fetch_async.py`

Add to the imports: `import inspect`, `import pickle`, `from datetime import datetime, timezone`, and change `from swingbot.core.scanning import fetch_async` to `from swingbot.core.scanning import fetch, fetch_async`. Below `AGE`, add `NOW = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)`. Append:

```python
# --- V262-9b: bounded yfinance -------------------------------------------------------

@pytest.fixture
def bounded(monkeypatch):
    seen, merged = [], []

    def fake_run_bounded(fn, args, timeout_seconds, label):
        seen.append((fn, args, timeout_seconds, label))
        return {"X": "answer"}, [("row",)]
    monkeypatch.setattr(fetch, "_run_bounded", fake_run_bounded)
    monkeypatch.setattr(fetch_async.counters, "merge", merged.append)
    monkeypatch.setattr(config, "LIVE_PRICE_TIMEOUT_SECONDS", 60)
    monkeypatch.setattr(config, "COLD_FETCH_TIMEOUT_SECONDS", 180)
    return seen, merged


def test_bounded_yf_quotes_runs_the_worker_in_a_spawned_process(bounded):
    seen, merged = bounded
    assert fetch_async.bounded_yf_quotes(["GC=F"]) == {"X": "answer"}
    assert seen == [(fetch_async._yf_quote_worker, (["GC=F"],), 60, "yfinance quotes for 1 ticker(s)")]
    assert merged == [[("row",)]]


def test_bounded_yf_daily_runs_the_worker_in_a_spawned_process(bounded):
    seen, merged = bounded
    assert fetch_async.bounded_yf_daily(["SAP.DE", "GC=F"], "2y") == {"X": "answer"}
    assert seen == [(fetch_async._yf_daily_worker, (["SAP.DE", "GC=F"], "2y"), 180,
                     "yfinance daily bars for 2 ticker(s)")]
    assert merged == [[("row",)]]


def test_a_failed_bounded_call_is_empty(monkeypatch):
    monkeypatch.setattr(fetch, "_run_bounded", lambda fn, args, timeout_seconds, label: None)
    assert fetch_async.bounded_yf_quotes(["X"]) == {}
    assert fetch_async.bounded_yf_daily(["X"], "2y") == {}


def test_workers_are_picklable_and_carry_their_counter_rows(monkeypatch):
    from swingbot.core.marketdata import data
    monkeypatch.setattr(data, "_yf_quote_details", lambda tickers: {t: "q" for t in tickers})
    monkeypatch.setattr(data, "_yf_daily_batch", lambda tickers, period: {t: period for t in tickers})
    for fn in (fetch_async._yf_quote_worker, fetch_async._yf_daily_worker):
        assert pickle.loads(pickle.dumps(fn)) is fn
    got, rows = fetch_async._yf_quote_worker(["X"])
    assert got == {"X": "q"} and isinstance(rows, list)
    assert fetch_async._yf_daily_worker(["X"], "2y")[0] == {"X": "2y"}


# --- V262-9b: live_prices / daily_frames -------------------------------------------

def test_live_prices_hooks_the_layer_and_reads_labels_and_times(monkeypatch):
    seen = {}

    def fake_batch(tickers, **kw):
        seen["tickers"], seen["kw"] = list(tickers), kw
        return {"AAPL": 1.0, "MSFT": 2.0, "NVDA": 3.0}
    monkeypatch.setattr(fetch_async, "get_current_price_batch", fake_batch)
    monkeypatch.setattr(fetch_async, "price_batch_sources", lambda: {"AAPL": "cache"})
    monkeypatch.setattr(fetch_async, "price_batch_quote_times", lambda: {"AAPL": NOW, "MSFT": None})
    monkeypatch.setattr(fetch_async.router, "last_source", lambda t: {"MSFT": "alpaca"}.get(t))
    prices, sources, times = fetch_async.live_prices(["AAPL", "XAUUSD", "MSFT", "NVDA"])
    assert seen["tickers"] == ["AAPL", "MSFT", "NVDA"]           # spot is never priced here
    assert seen["kw"] == {"ask": fetch_async.ask_quotes, "yf_fetch": fetch_async.bounded_yf_quotes}
    assert prices == {"AAPL": 1.0, "MSFT": 2.0, "NVDA": 3.0}
    assert sources == {"AAPL": "cache", "MSFT": "alpaca", "NVDA": "none"}
    assert times == {"AAPL": NOW, "MSFT": None, "NVDA": None}


def test_live_prices_of_only_spot_prices_nothing(monkeypatch):
    monkeypatch.setattr(fetch_async, "get_current_price_batch",
                        lambda *a, **k: pytest.fail("spot priced in-process"))
    assert fetch_async.live_prices(["XAUUSD"]) == ({}, {}, {})


def test_daily_frames_threads_both_hooks(monkeypatch):
    seen = {}

    def fake(tickers, period, **kw):
        seen.update(tickers=list(tickers), period=period, kw=kw)
        return {"AAPL": "f"}
    monkeypatch.setattr(fetch_async, "get_daily_data_batch", fake)
    assert fetch_async.daily_frames(["AAPL"], "2y") == {"AAPL": "f"}
    assert seen == {"tickers": ["AAPL"], "period": "2y",
                    "kw": {"ask_bars": fetch_async.ask_bars, "yf_fetch": fetch_async.bounded_yf_daily}}


def test_no_in_process_yfinance_and_marketdata_never_imports_scanning():
    src = inspect.getsource(fetch_async)
    assert "yf_safe" not in src and "import yfinance" not in src
    for mod in (md_loop, alpaca_async):
        assert "swingbot.core.scanning" not in inspect.getsource(mod)
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_fetch_async.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.scanning.fetch_async' has no attribute 'bounded_yf_quotes'` (from the fixture and the new tests; the V262-9 tests that do not use `inline_md_loop` still pass).

- [ ] **Step 4: Implement** — `swingbot/core/scanning/fetch_async.py`

Widen the imports to:

```python
from swingbot import config
from swingbot.core.marketdata import md_loop, spot_metals
from swingbot.core.marketdata.async_mode import effective_mode
from swingbot.core.marketdata.data import (
    get_current_price_batch, get_daily_data_batch, price_batch_quote_times, price_batch_sources)
from swingbot.core.marketdata.providers import alpaca_async, router
from swingbot.core.marketdata.shared import counters
from swingbot.core.marketdata.shared.kinds import PROVIDER_ALPACA, Asker
```

Append after `ask_bars`:

```python
def _yf_quote_worker(tickers: list) -> tuple:
    """Spawned-process body: yfinance quotes plus this child's D9 counter rows."""
    from swingbot.core.marketdata import data
    return data._yf_quote_details(list(tickers)), counters.snapshot_and_clear()


def _yf_daily_worker(tickers: list, period: str) -> tuple:
    """Spawned-process body: yfinance daily frames plus this child's counter rows."""
    from swingbot.core.marketdata import data
    return data._yf_daily_batch(list(tickers), period), counters.snapshot_and_clear()


def _bounded(worker, args: tuple, timeout_key: str, default: int, label: str):
    """worker(*args) in a spawned process (fetch._run_bounded); its counter
    rows merged here. None on failure or timeout."""
    from swingbot.core.scanning import fetch
    got = fetch._run_bounded(worker, args, int(getattr(config, timeout_key, default)), label=label)
    if got is None:
        return None
    result, rows = got
    counters.merge(rows)
    return result


def bounded_yf_quotes(tickers: list[str]) -> dict:
    """The router's quote `yf_fetch` on the async path: a spawned process."""
    tickers = list(tickers)
    return _bounded(_yf_quote_worker, (tickers,), "LIVE_PRICE_TIMEOUT_SECONDS", 60,
                    f"yfinance quotes for {len(tickers)} ticker(s)") or {}


def bounded_yf_daily(tickers: list[str], period: str) -> dict:
    """The router's daily `yf_fetch` on the async path: a spawned process."""
    tickers = list(tickers)
    return _bounded(_yf_daily_worker, (tickers, period), "COLD_FETCH_TIMEOUT_SECONDS", 180,
                    f"yfinance daily bars for {len(tickers)} ticker(s)") or {}


def live_prices(tickers: list[str]) -> tuple[dict, dict, dict]:
    """(prices, source labels, quote times) for the non-spot `tickers`, on the
    async path. Labels as the sync worker builds them (V260-8): the layer's
    label, else the router's record, else "none". Times are each served
    quote's own time (None: unknown age)."""
    _, plain = spot_metals.split_spot(list(tickers))
    if not plain:
        return {}, {}, {}
    prices = get_current_price_batch(plain, ask=ask_quotes, yf_fetch=bounded_yf_quotes)
    labels, stamped = price_batch_sources(), price_batch_quote_times()
    sources = {t: labels.get(t) or router.last_source(t) or "none" for t in prices}
    return prices, sources, {t: stamped.get(t) for t in prices}


def daily_frames(tickers: list[str], period: str) -> dict:
    """get_daily_data_batch on the async path: Alpaca on md_loop, yfinance for
    the rest in a spawned process."""
    return get_daily_data_batch(list(tickers), period, ask_bars=ask_bars, yf_fetch=bounded_yf_daily)
```

- [ ] **Step 5: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/scanning/test_fetch_async.py` — Expected: PASS (24 passed).
- `python scripts/dev/testrun.py file tests/scanning/test_scan_telemetry_sources.py` — Expected: PASS (the sync path is untouched).
- `python scripts/dev/complexity_gate.py` — Expected: no function in `fetch_async.py` at or above 15.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/fetch_async.py tests/scanning/conftest.py tests/scanning/test_fetch_async.py
git commit -m "feat(scanning): v262 fetch_async -- bounded yfinance workers, live_prices, daily_frames (V262-9b)"
```

### Task V262-10: Live-price phase on the async path; quote ages into `quotes.summary`; `begin_scan`

**Model:** opus — rewires the scan's live-price phase across two execution paths and a per-scan fallback; telemetry buckets must stay exactly as V260-8 counts them.

**Cross-plan gate:** needs **V260-8** merged (`_PRICE_SOURCE_KEYS` with `cache`/`stale`, `price_batch_sources` imported in `fetch.py`; check `git grep -n "SOURCE_STALE" -- swingbot/core/scanning/fetch.py`) and **V261-11** merged (the scan emits `quotes.summary`; check `git grep -n "emit_quotes_summary" -- swingbot/core/scanning/scan_run.py`). No hit on either means stop and report. Needs V262-9b merged.

**Files:**
- Modify: `swingbot/core/scanning/fetch.py` (imports; `_last_quote_ages`, `live_quote_ages`, `_utcnow`, `_iso`, `_take_quote_times`, `_ages`, `_sync_live_chunk`, `_async_live_chunk`, `_live_chunk`; `_price_batch_with_sources`; `_fetch_live_prices`)
- Modify: `swingbot/core/scanning/scan_run.py` (import; two one-line edits in `_sync_run_scan`)
- Modify (V261-11 creates it, plan v261): `tests/scanning/test_scan_events.py` (V261-11's source check names the new `emit_quotes_summary` call text)
- Create: `tests/scanning/test_live_prices_async.py` (suite `scanning`)

**Interfaces:**
- Consumes: V262-9 `fetch_async.async_on()`; V262-9b `fetch_async.live_prices(tickers) -> (prices, sources, times)`; V262-6 `md_loop.begin_scan()`; V262-8b `data.price_batch_quote_times() -> dict[str, datetime | None]`; V260-8's `_price_batch_with_sources` (labels from `price_batch_sources()`), `_record_price_sources`, `_merge_worker_counts`; V261-11 `scan_events.emit_quotes_summary(sources, ages_s=())`.
- Produces (index `## Contracts`, V262-10):
  - `fetch.live_quote_ages() -> list[float]` — ages in seconds (`now - quote time`, clamped at 0) of the last `_fetch_live_prices` call's timestamped quotes; a quote with no time is left out (unknown age). Reset at the start of every `_fetch_live_prices` call.
  - The sync worker `_price_batch_with_sources` returns its times under `sources["__quote_at__"]` (`{ticker: iso | None}` for every priced ticker); `_take_quote_times(sources)` pops them in the parent, so `_record_price_sources` never sees the key.
  - `_live_chunk(chunk, timeout) -> (prices, sources, times)` — one chunk, async or sync.

**Design notes:**
- **Per-chunk choice.** `_live_chunk` asks `fetch_async.async_on()` for every chunk, so a sync fallback raised mid-scan (two md_loop restarts) takes effect on the next chunk. Async: the non-spot tickers go to `fetch_async.live_prices` in this thread, and the spot tickers go to the existing spawned worker (index `## Handoff`). Sync: today's spawned worker for the whole chunk.
- **Buckets are V260-8's.** Both paths hand `_record_price_sources` a `{ticker: label}` dict; the async labels are built the way the worker builds them (V262-9b), so `price_sources` means the same in both modes. Async-path counters already live in this process; only the worker's ride back under `__counts__`.
- **Ages.** The quote's own time (`trade_at or quote_at`, V262-8b), never a cache-write time (Global Constraints). The worker sends ISO strings (pickle-safe and explicit), and the parent turns them back into datetimes. `now` is read once per chunk, when the chunk returns, through `_utcnow()` so tests can pin it.
- **`begin_scan`** is one line right after `fetch.reset_fetch_stats()`, so every scan starts with a zero restart count. `_sync_run_scan` gains no branch (Global Constraints: F 94 legacy must not get worse).
- No `except` is added.

- [ ] **Step 1: Write the failing tests** — `tests/scanning/test_live_prices_async.py`

```python
"""v262 V262-10: the live-price phase on the async path; quote ages."""
from __future__ import annotations

import inspect
from datetime import datetime, timedelta, timezone

import pytest

from swingbot import config
from swingbot.core.marketdata import async_mode, md_loop
from swingbot.core.marketdata.providers import router
from swingbot.core.marketdata.shared import counters
from swingbot.core.scanning import fetch, fetch_async, scan_run

T0 = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    monkeypatch.setattr(fetch, "_utcnow", lambda: T0)
    yield
    async_mode.reset_warned()


@pytest.fixture
def mode(monkeypatch):
    def set_mode(value):
        monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
        monkeypatch.setattr(config, "MARKETDATA_ASYNC", value)
        async_mode.reset_warned()
    return set_mode


@pytest.fixture
def worker(monkeypatch):
    """The spawned live-price worker, faked: every ticker priced 2400 by
    yfinance, quoted 90 s before T0. Records (fn, chunk) per call."""
    calls = []

    def fake_run_bounded(fn, args, timeout_seconds, label):
        chunk = list(args[0])
        calls.append((fn, chunk))
        sources = {t: "yfinance" for t in chunk}
        sources["__counts__"] = []
        sources["__quote_at__"] = {t: (T0 - timedelta(seconds=90)).isoformat() for t in chunk}
        return {t: 2400.0 for t in chunk}, sources
    monkeypatch.setattr(fetch, "_run_bounded", fake_run_bounded)
    return calls


@pytest.fixture
def live(monkeypatch):
    seen = []

    def fake_live(tickers):
        seen.append(list(tickers))
        return ({"AAPL": 1.0, "MSFT": 2.0}, {"AAPL": "alpaca", "MSFT": "cache"},
                {"AAPL": T0 - timedelta(seconds=30), "MSFT": None})
    monkeypatch.setattr(fetch_async, "live_prices", fake_live)
    return seen


def test_async_prices_plain_tickers_in_process_and_spot_on_the_worker(mode, worker, live):
    mode("on")
    fetch.reset_fetch_stats()
    prices = fetch._fetch_live_prices(["AAPL", "XAUUSD", "MSFT"])
    assert live == [["AAPL", "MSFT"]]
    assert worker == [(fetch._price_batch_with_sources, ["XAUUSD"])]
    assert prices == {"AAPL": 1.0, "MSFT": 2.0, "XAUUSD": 2400.0}
    counts = fetch.fetch_stats()["price_sources"]
    assert (counts["alpaca"], counts["cache"], counts["yfinance"], counts["none"]) == (1, 1, 1, 0)
    assert sorted(fetch.live_quote_ages()) == [30.0, 90.0]


def test_async_without_spot_never_spawns(mode, live, monkeypatch):
    mode("on")
    monkeypatch.setattr(fetch, "_run_bounded", lambda *a, **k: pytest.fail("spawned"))
    fetch.reset_fetch_stats()
    assert fetch._fetch_live_prices(["AAPL", "MSFT"]) == {"AAPL": 1.0, "MSFT": 2.0}


def test_a_sync_fallback_sends_the_whole_chunk_to_the_worker(mode, worker, monkeypatch):
    mode("on")
    monkeypatch.setattr(md_loop, "sync_fallback", lambda: True)
    monkeypatch.setattr(fetch_async, "live_prices", lambda t: pytest.fail("async after fallback"))
    fetch.reset_fetch_stats()
    assert fetch._fetch_live_prices(["AAPL", "XAUUSD"]) == {"AAPL": 2400.0, "XAUUSD": 2400.0}
    assert worker == [(fetch._price_batch_with_sources, ["AAPL", "XAUUSD"])]


def test_off_mode_keeps_the_worker_and_reads_its_quote_times(mode, worker, monkeypatch):
    mode("off")
    monkeypatch.setattr(fetch_async, "live_prices", lambda t: pytest.fail("async while off"))
    fetch.reset_fetch_stats()
    fetch._fetch_live_prices(["AAPL", "MSFT"])
    assert fetch.live_quote_ages() == [90.0, 90.0]
    assert "__quote_at__" not in fetch.fetch_stats()["price_sources"]


def test_ages_reset_on_every_call_and_skip_unknown_times(mode, worker, monkeypatch):
    mode("off")
    fetch._fetch_live_prices(["AAPL"])
    assert fetch.live_quote_ages() == [90.0]
    assert fetch._fetch_live_prices([]) == {}
    assert fetch.live_quote_ages() == []
    assert fetch._ages({"A": None, "B": T0 + timedelta(seconds=5), "C": T0 - timedelta(seconds=2)},
                       T0) == [0.0, 2.0]


def test_take_quote_times_pops_and_parses(monkeypatch):
    sources = {"AAPL": "alpaca", "__quote_at__": {"AAPL": T0.isoformat(), "MSFT": None}}
    assert fetch._take_quote_times(sources) == {"AAPL": T0, "MSFT": None}
    assert sources == {"AAPL": "alpaca"}
    assert fetch._take_quote_times({}) == {}


def test_the_sync_worker_ships_each_prices_quote_time(monkeypatch):
    monkeypatch.setattr(fetch, "get_current_price_batch", lambda tickers: {"AAPL": 1.0, "MSFT": 2.0})
    monkeypatch.setattr(fetch, "price_batch_sources", lambda: {})
    monkeypatch.setattr(fetch, "price_batch_quote_times", lambda: {"AAPL": T0, "ZZZ": T0})
    monkeypatch.setattr(router, "last_source", lambda t: "alpaca")
    monkeypatch.setattr(counters, "snapshot_and_clear", lambda: [])
    prices, sources = fetch._price_batch_with_sources(["AAPL", "MSFT"])
    assert prices == {"AAPL": 1.0, "MSFT": 2.0}
    assert sources["__quote_at__"] == {"AAPL": T0.isoformat(), "MSFT": None}
    assert (sources["AAPL"], sources["MSFT"], sources["__counts__"]) == ("alpaca", "alpaca", [])


def test_the_scan_begins_an_md_loop_scan_and_passes_quote_ages():
    source = inspect.getsource(scan_run._sync_run_scan)
    reset = source.index("fetch.reset_fetch_stats()")
    begin = source.index("md_loop.begin_scan()")
    crawl = source.index("fetch._crawl_latest_data(")
    live = source.index('_finish_phase("live_prices")')
    quotes = source.index(
        'scan_events.emit_quotes_summary(fetch.fetch_stats()["price_sources"], fetch.live_quote_ages())')
    assert reset < begin < crawl < live < quotes
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_live_prices_async.py`
Expected: FAIL — `AttributeError: <module 'swingbot.core.scanning.fetch'> has no attribute '_utcnow'` (from the autouse fixture).

- [ ] **Step 3: Implement in `swingbot/core/scanning/fetch.py`**

1. Imports: `from datetime import date, timedelta` becomes `from datetime import date, datetime, timedelta, timezone`; add `price_batch_quote_times` to the `from swingbot.core.marketdata.data import (...)` block (beside V260-8's `price_batch_sources`); `from . import runstate` becomes `from . import fetch_async, runstate`.

2. Below `fetch_stats()`:

```python
#: v262: ages (s) of the last _fetch_live_prices call's timestamped quotes, for
#: quotes.summary. A quote with no time has unknown age and is left out here
#: (the freshness rules count it stale, V262-15).
_last_quote_ages: list = []


def live_quote_ages() -> list:
    return list(_last_quote_ages)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment) -> str | None:
    return moment.isoformat() if moment is not None else None


def _take_quote_times(sources: dict) -> dict:
    """Pops the worker's {ticker: iso | None} quote times (v262) and parses them."""
    raw = sources.pop("__quote_at__", None) or {}
    return {t: datetime.fromisoformat(v) if v else None for t, v in raw.items()}


def _ages(times: dict, now: datetime) -> list:
    """Seconds since each timestamped quote, clamped at 0; unknown times skipped."""
    return [max(0.0, (now - ts).total_seconds()) for ts in times.values() if ts is not None]
```

3. `_price_batch_with_sources` (V260-8 shape): directly before the `sources["__counts__"] = ...` line add

```python
    times = price_batch_quote_times()
    sources["__quote_at__"] = {t: _iso(times.get(t)) for t in prices}
```

and append to its docstring: "v262: each priced ticker's quote time (ISO, None = unknown age) rides back under sources["__quote_at__"]."

4. Below `_record_price_sources`:

```python
def _sync_live_chunk(chunk: list, timeout: int) -> tuple:
    """One live-price chunk in the spawned worker (today's path)."""
    result, sources = _run_bounded(
        _price_batch_with_sources, (chunk,), timeout,
        label=f"Crawl: live-price batch of {len(chunk)} ticker(s)") or ({}, {})
    _merge_worker_counts(sources)
    return result or {}, sources, _take_quote_times(sources)


def _async_live_chunk(chunk: list, timeout: int) -> tuple:
    """v262: the non-spot tickers on the async path (this thread, md_loop for
    Alpaca); spot keeps the spawned worker, since a spot quote can reach
    yfinance in-process."""
    spot, plain = spot_metals.split_spot(chunk)
    prices, sources, times = (dict(part) for part in fetch_async.live_prices(plain))
    if spot:
        more = _sync_live_chunk(spot, timeout)
        for into, part in zip((prices, sources, times), more):
            into.update(part)
    return prices, sources, times


def _live_chunk(chunk: list, timeout: int) -> tuple:
    """(prices, {ticker: label}, {ticker: quote time}) for one chunk; the path
    is chosen per chunk, so a mid-scan sync fallback applies at once."""
    if fetch_async.async_on():
        return _async_live_chunk(chunk, timeout)
    return _sync_live_chunk(chunk, timeout)
```

5. `_fetch_live_prices`: make `_last_quote_ages.clear()` its first statement (before `if not tickers:`), and replace the loop body after the stop check with:

```python
        result, sources, times = _live_chunk(chunk, timeout)
        _record_price_sources(chunk, sources)
        _last_quote_ages.extend(_ages(times, _utcnow()))
        if result:
            prices.update(result)
```

Append to its docstring: "v262: with MARKETDATA_ASYNC=on each chunk's non-spot tickers are priced on the async path (fetch_async.live_prices); the quote ages of the timestamped answers are kept for live_quote_ages()."

- [ ] **Step 4: Wire `swingbot/core/scanning/scan_run.py`**

1. `from swingbot.core.marketdata import data_store, universe` becomes `from swingbot.core.marketdata import data_store, md_loop, universe`.
2. Directly after `fetch.reset_fetch_stats()          # v106: ...` in `_sync_run_scan`:

```python
    md_loop.begin_scan()               # v262: a fresh restart count for this scan's sync fallback
```

3. Replace V261-11's line after `_finish_phase("live_prices")`:

```python
    scan_events.emit_quotes_summary(fetch.fetch_stats()["price_sources"], fetch.live_quote_ages())   # v262: quote ages
```

- [ ] **Step 5: Update V261-11's source check** — `tests/scanning/test_scan_events.py`

In `test_the_scan_marks_its_start_emits_quotes_and_scan_finished`, the `quotes = source.index(...)` line becomes:

```python
    quotes = source.index(
        'scan_events.emit_quotes_summary(fetch.fetch_stats()["price_sources"], fetch.live_quote_ages())')
```

- [ ] **Step 6: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/scanning/test_live_prices_async.py` — Expected: PASS (8 passed).
- `python scripts/dev/testrun.py file tests/scanning/test_scan_telemetry_sources.py` — Expected: PASS (sync buckets unchanged).
- `python scripts/dev/testrun.py file tests/scanning/test_price_source_labels.py` — Expected: PASS (V260-8's worker labels unchanged).
- `python scripts/dev/testrun.py file tests/scanning/test_scan_events.py` — Expected: PASS.
- `python scripts/dev/complexity_gate.py` — Expected: `_sync_run_scan` not above its baseline; no new function at or above 15.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/fetch.py swingbot/core/scanning/scan_run.py tests/scanning/test_live_prices_async.py tests/scanning/test_scan_events.py
git commit -m "feat(scanning): v262 live prices on the async path, quote ages into quotes.summary, md_loop.begin_scan (V262-10)"
```

### Task V262-11: Cold chunks and both sector `_fetch_frames` sites on the async path

**Model:** opus — routes the crawl's batched daily fetch through a second execution path; a wrong fallback silently drops tickers from the scan.

**Gate:** needs V262-10 merged (`fetch.py` imports `fetch_async`). V262-1's profile (spec `## Results`) says which of these sub-calls spawn today; this task routes them regardless (index `## Handoff` 3) and claims no crawl saving.

**Split:** this task covers `_cold_chunk`: the flag-off crawl (`DAILY_DELTA_FETCH=false`), the delta chunk's failure fallback and both `_fetch_frames` sites. V262-11b covers the delta crawl's window/full fetches, which production runs (`DAILY_DELTA_FETCH=true`).

**Files:**
- Modify: `swingbot/core/scanning/fetch.py` (`_cold_chunk`; new `_async_cold_chunk`)
- Create: `tests/scanning/test_frames_async.py` (suite `scanning`)

**Interfaces:**
- Consumes: V262-9 `fetch_async.async_on()`; V262-9b `fetch_async.daily_frames(tickers, period) -> dict`; existing `_cold_chunk(chunk, period, timeout) -> dict`, `_fetch_cold_frames`, `_fetch_frames`, `_crawl_latest_data`, `_crawl_spot`, `_fetch_one_ticker`, `_spot_daily_worker`, `_timed_daily_batch`, `_fetch_stats["cold_fetch_s"]`.
- Produces: `_async_cold_chunk(chunk: list, period: str) -> dict` (private). No new contract.

**Design notes:**
- **One routing point.** Every cold batch of the scan goes through `_cold_chunk`: `_fetch_cold_frames` calls it per chunk, and `_fetch_frames` (sector ETFs in `_sync_run_scan`, `scan_run.py:761`, and `_short_reference`, `scan_run.py:238`) reaches the network only through `_fetch_cold_frames`. So routing `_cold_chunk` moves both sector sites without touching `scan_run.py`.
- **What stays on the spawned worker, on purpose:** the single-ticker remainder (`_fetch_one_ticker`, which tries `candidate_symbols()` aliases through `get_daily_data`, yfinance included) and spot metals (`_crawl_spot` / `_spot_daily_worker`, whose frames are scaled from yfinance futures). Both can reach yfinance in-process, which the async path never does (Global Constraints).
- **Timing.** `cold_fetch_s` keeps one entry per cold batch: on the async path it is the call's wall time in this thread (no spawn to exclude). A deadline inside `ask_bars` returns all-`None` batches, after which the router's yfinance fallback (bounded) still answers, so the async batch always records a time.
- `_cold_chunk` gains one branch (complexity 2 → 3); `_fetch_cold_frames` (C 13) is not edited. No `except` is added.

- [ ] **Step 1: Write the failing tests** — `tests/scanning/test_frames_async.py`

```python
"""v262 V262-11: cold chunks and the sector frame sites on the async path."""
from __future__ import annotations

import inspect

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata import async_mode, md_loop
from swingbot.core.scanning import fetch, fetch_async, scan_run


def _frame(source="alpaca"):
    df = pd.DataFrame({"Close": [1.0]})
    df.attrs["source"] = source
    return df


def _spot_frame():
    """What _spot_daily_worker hands back: the attrs _log_spot_outcome reads."""
    df = _frame("spot")
    df.attrs.update(spot_ratio=1.0, spot_price=2400.0, spot_underlying="GC=F", futures_price=2400.0)
    return df


@pytest.fixture(autouse=True)
def _scan(monkeypatch):
    monkeypatch.setattr(config, "DAILY_DELTA_FETCH", False)
    monkeypatch.setattr(config, "BATCH_FETCH_CHUNK_SIZE", 100)
    monkeypatch.setattr(fetch, "_with_cached_depth", lambda ticker, df: df)
    monkeypatch.setattr(fetch, "_load_cached_daily", lambda t: _frame("cache") if t == "WARM" else None)
    fetch.reset_fetch_stats()
    yield
    async_mode.reset_warned()


@pytest.fixture
def mode(monkeypatch):
    def set_mode(value):
        monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
        monkeypatch.setattr(config, "MARKETDATA_ASYNC", value)
        async_mode.reset_warned()
    return set_mode


@pytest.fixture
def frames(monkeypatch):
    """fetch_async.daily_frames, faked: answers every ticker but MISSING."""
    seen = []

    def fake(tickers, period):
        seen.append((list(tickers), period))
        return {t: _frame() for t in tickers if t != "MISSING"}
    monkeypatch.setattr(fetch_async, "daily_frames", fake)
    return seen


@pytest.fixture
def spawned(monkeypatch):
    """fetch._run_bounded, faked: records (worker, args) and answers like it."""
    calls = []

    def fake(fn, args, timeout_seconds, label):
        calls.append((fn, args))
        if fn is fetch._fetch_one_ticker:
            return args[0], _frame("yfinance")
        if fn is fetch._spot_daily_worker:
            return _spot_frame(), ""
        if fn is fetch._timed_daily_batch:
            return {t: _frame() for t in args[0]}, 0.5
        pytest.fail(f"unexpected worker {fn}")
    monkeypatch.setattr(fetch, "_run_bounded", fake)
    return calls


def test_async_crawl_fetches_the_cold_tickers_in_one_async_batch(mode, frames, spawned):
    mode("on")
    out = fetch._crawl_latest_data(["WARM", "AAPL", "MSFT"])
    assert set(out) == {"WARM", "AAPL", "MSFT"}
    assert frames == [(["AAPL", "MSFT"], config.DEFAULT_HISTORY_PERIOD)]
    assert spawned == []
    stats = fetch.fetch_stats()["cold_fetch_s"]
    assert len(stats) == 1 and stats[0] >= 0


def test_async_batches_follow_the_chunk_size(mode, frames, spawned, monkeypatch):
    mode("on")
    monkeypatch.setattr(config, "BATCH_FETCH_CHUNK_SIZE", 2)
    fetch._fetch_cold_frames(["A", "B", "C"])
    assert [t for t, _ in frames] == [["A", "B"], ["C"]]
    assert len(fetch.fetch_stats()["cold_fetch_s"]) == 2


def test_a_ticker_the_batch_missed_falls_back_to_the_spawned_single_fetch(mode, frames, spawned):
    mode("on")
    pairs = fetch._fetch_cold_frames(["AAPL", "MISSING"])
    assert [t for t, df in pairs if df is not None] == ["AAPL", "MISSING"]
    assert spawned == [(fetch._fetch_one_ticker, ("MISSING",))]


def test_sector_frames_take_the_async_batch(mode, frames, spawned):
    mode("on")
    out = fetch._fetch_frames(["WARM", "XLK", "XLF"])
    assert set(out) == {"WARM", "XLK", "XLF"}
    assert frames == [(["XLK", "XLF"], config.DEFAULT_HISTORY_PERIOD)]
    assert spawned == []


def test_both_scan_sector_sites_go_through_fetch_frames():
    assert "fetch._fetch_frames(etfs)" in inspect.getsource(scan_run._short_reference)
    assert "fetch._fetch_frames(needed_sector_etfs)" in inspect.getsource(scan_run._sync_run_scan)


def test_spot_metals_keep_the_spawned_worker_in_async_mode(mode, frames, spawned):
    mode("on")
    out = fetch._crawl_latest_data(["XAUUSD", "AAPL"])
    assert set(out) == {"XAUUSD", "AAPL"}
    assert spawned == [(fetch._spot_daily_worker, ("XAUUSD", config.DEFAULT_HISTORY_PERIOD))]
    assert frames == [(["AAPL"], config.DEFAULT_HISTORY_PERIOD)]


@pytest.mark.parametrize("value,fallback", [("off", False), ("shadow", False), ("on", True)])
def test_off_shadow_and_a_sync_fallback_keep_the_spawned_batch(mode, frames, spawned, monkeypatch,
                                                                value, fallback):
    mode(value)
    monkeypatch.setattr(md_loop, "sync_fallback", lambda: fallback)
    fetch._fetch_cold_frames(["AAPL", "MSFT"])
    assert frames == []
    assert spawned == [(fetch._timed_daily_batch, (["AAPL", "MSFT"], config.DEFAULT_HISTORY_PERIOD))]
    assert fetch.fetch_stats()["cold_fetch_s"] == [0.5]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_frames_async.py`
Expected: FAIL — the async tests see `fetch._timed_daily_batch` in `spawned` and an empty `frames` list (`_cold_chunk` still spawns); the off/shadow/fallback and source-check tests pass.

- [ ] **Step 3: Implement in `swingbot/core/scanning/fetch.py`**

Replace `_cold_chunk` with:

```python
def _cold_chunk(chunk: list, period: str, timeout: int) -> dict:
    """One bounded cold batch; records its in-worker wall time when it ran.

    v262: with MARKETDATA_ASYNC=on the batch takes the async path instead
    (Alpaca on md_loop, yfinance for the rest in a spawned process). Every
    cold batch of the scan passes here -- the crawl, the delta chunk's
    failure fallback and both _fetch_frames sites -- so this is the one
    routing point for them."""
    if fetch_async.async_on():
        return _async_cold_chunk(chunk, period)
    result, elapsed = _run_bounded(
        _timed_daily_batch, (chunk, period), timeout,
        label=f"Crawl: cold-fetch batch of {len(chunk)} ticker(s)") or ({}, None)
    if elapsed is not None:
        _fetch_stats["cold_fetch_s"].append(elapsed)
    return result or {}


def _async_cold_chunk(chunk: list, period: str) -> dict:
    """v262: one cold batch through fetch_async.daily_frames, timed in this
    thread (there is no spawn to leave out of the figure)."""
    started = time.monotonic()
    frames = fetch_async.daily_frames(chunk, period)
    _fetch_stats["cold_fetch_s"].append(round(time.monotonic() - started, 3))
    return frames or {}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/scanning/test_frames_async.py` — Expected: PASS (9 passed).
- `python scripts/dev/testrun.py file tests/scanning/test_scan_telemetry_sources.py` — Expected: PASS (`cold_fetch_s` per chunk unchanged on the sync path).
- `python scripts/dev/testrun.py file tests/scanning/test_cold_fetch_pool.py` — Expected: PASS.
- `python scripts/dev/complexity_gate.py` — Expected: no function in `fetch.py` above its baseline.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/fetch.py tests/scanning/test_frames_async.py
git commit -m "feat(scanning): v262 cold chunks and sector frames on the async path (V262-11)"
```

