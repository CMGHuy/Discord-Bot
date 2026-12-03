# v262 — Async fetch path and quote freshness, part 1b: async Alpaca snapshots

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v262-async-fetch-and-quote-freshness-design.md](../specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md)
**Index:** [2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md](2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Contracts`, `## Parallelisation`, `## Handoff` and the task ledger live there; every task below implicitly includes the Global Constraints.

Part 1's last task, split out of
`2026-12-03-v262-async-fetch-and-quote-freshness_1-async-client.md` only to
keep that file under the 1500-line cap. V262-5 extends the async Alpaca client
that V262-4 and V262-4b build there.

# Phase 2 (continued) — Async Alpaca client

### Task V262-5: Async Alpaca client: snapshots via alpaca-py models and the sync verdict code

**Model:** sonnet — extends the V262-4 module along a fixed contract; parity with the sync provider is pinned by recorded JSON.

**Cross-plan gate:** needs **V261-8** merged (check: `git grep -n "def emit_call" -- swingbot/core/marketdata/call_events.py`; no hit means stop and report), and V262-4 and V262-4b merged.

**Files:**
- Modify: `swingbot/core/marketdata/providers/alpaca_async.py` (imports, `SNAPSHOTS_URL`, `snapshot_from_json`, `AsyncAlpaca.__init__` gains `self._verdicts`, three new methods)
- Create: `tests/marketdata/test_alpaca_async_snapshots.py` (suite `market-data`)
- Create: `tests/marketdata/fixtures/alpaca_snapshots.json`

**Interfaces:**
- Consumes: `AsyncAlpaca`, `_get`, `BudgetDenied` (V262-4); the `alpaca_provider` import line as V262-4b left it; `AlpacaProvider._detail(ticker, snap, now, max_age_s)` and `AlpacaProvider._price_verdict(snap, now, max_age_s)` (`alpaca_provider.py:161,189`, unchanged); `alpaca.data.models.snapshots.Snapshot(symbol, raw_data)` (alpaca-py 0.44.0); `QuoteDetail` (`shared/kinds.py:110`).
- Produces (index `## Contracts`, V262-5):
  - `snapshot_from_json(symbol: str, raw: dict) -> Snapshot`.
  - `async AsyncAlpaca.latest_quote_answers(tickers: list[str], max_trade_age_s: float) -> tuple[dict[str, QuoteDetail], frozenset[str]]`.
  - `async AsyncAlpaca.latest_price_answers(tickers: list[str], max_trade_age_s: float) -> tuple[dict[str, float], frozenset[str]]`.
  Both have the sync methods' exact shapes and values (keys are our tickers, `BRK-B` not `BRK.B`).

**One verdict path:** the async client never classifies a trade itself. `__init__` builds a private `AlpacaProvider` (an injected placeholder client, so no alpaca-py HTTP client is created) whose `_detail` / `_price_verdict` judge every parsed snapshot, exactly as the sync `latest_quote_answers` / `latest_price_answers` do (`alpaca_provider.py:215-240`). JSON goes through alpaca-py's own `Snapshot` model, the same model the sync client builds with `parse_obj_as_symbol_dict` (null entries skipped). A snapshot that fails model validation fails the whole call as an `AlpacaMiss`, as the sync client's parse error does inside `_call`.

- [ ] **Step 1: Add the recorded response** — `tests/marketdata/fixtures/alpaca_snapshots.json`

AAPL fresh trade and two-sided quote; MSFT a 20-minute-old trade with a fresh quote; BRK.B a one-sided quote; NVDA an old trade and no quote; TSLA a zero-price trade; ZZZZ null.

```json
{
  "AAPL": {
    "latestTrade": {"t": "2026-09-25T14:59:30Z", "x": "V", "p": 190.0, "s": 100, "c": ["@"], "i": 101, "z": "C"},
    "latestQuote": {"t": "2026-09-25T14:59:50Z", "ax": "V", "ap": 190.05, "as": 2, "bx": "V", "bp": 189.95, "bs": 3, "c": ["R"], "z": "C"},
    "minuteBar": {"t": "2026-09-25T14:58:00Z", "o": 189.9, "h": 190.1, "l": 189.8, "c": 190.0, "v": 1200, "n": 14, "vw": 189.97},
    "dailyBar": {"t": "2026-09-25T04:00:00Z", "o": 188.0, "h": 190.5, "l": 187.5, "c": 190.0, "v": 250000, "n": 3100, "vw": 189.2},
    "prevDailyBar": {"t": "2026-09-24T04:00:00Z", "o": 187.0, "h": 188.5, "l": 186.0, "c": 188.0, "v": 310000, "n": 3500, "vw": 187.4}
  },
  "MSFT": {
    "latestTrade": {"t": "2026-09-25T14:40:00Z", "x": "V", "p": 410.0, "s": 50, "c": ["@"], "i": 102, "z": "C"},
    "latestQuote": {"t": "2026-09-25T14:59:55Z", "ax": "V", "ap": 410.2, "as": 1, "bx": "V", "bp": 409.8, "bs": 1, "c": ["R"], "z": "C"}
  },
  "BRK.B": {
    "latestTrade": {"t": "2026-09-25T14:59:00Z", "x": "V", "p": 470.5, "s": 10, "c": ["@"], "i": 103, "z": "A"},
    "latestQuote": {"t": "2026-09-25T14:59:58Z", "ax": "V", "ap": 470.6, "as": 1, "bx": "V", "bp": 0, "bs": 0, "c": ["R"], "z": "A"}
  },
  "NVDA": {
    "latestTrade": {"t": "2026-09-25T12:00:00Z", "x": "V", "p": 120.0, "s": 5, "c": ["@"], "i": 104, "z": "C"}
  },
  "TSLA": {
    "latestTrade": {"t": "2026-09-25T14:59:59Z", "x": "V", "p": 0, "s": 1, "c": ["@"], "i": 105, "z": "C"}
  },
  "ZZZZ": null
}
```

- [ ] **Step 2: Write the failing tests** — `tests/marketdata/test_alpaca_async_snapshots.py`

```python
"""v262: snapshot JSON -> alpaca-py Snapshot -> the sync provider's verdict
code, so the async path answers exactly what the sync path answers."""
import asyncio
import json
import pathlib
from datetime import datetime, timezone

import httpx
import pytest
from alpaca.data.historical.utils import parse_obj_as_symbol_dict
from alpaca.data.models.snapshots import Snapshot

from swingbot.core.marketdata.providers import alpaca_async as aa
from swingbot.core.marketdata.providers import alpaca_provider as ap
from swingbot.core.marketdata.shared.kinds import QuoteDetail

RAW = json.loads((pathlib.Path(__file__).parent / "fixtures" / "alpaca_snapshots.json")
                 .read_text(encoding="utf-8"))
UTC = timezone.utc
NOW = datetime(2026, 9, 25, 15, 0, tzinfo=UTC)          # Fri 11:00 ET, regular session
AFTER = datetime(2026, 9, 25, 21, 0, tzinfo=UTC)        # Fri 17:00 ET, after-hours, tape live
WEEKEND = datetime(2026, 9, 26, 15, 0, tzinfo=UTC)      # Sat, no tape
TICKERS = ["AAPL", "MSFT", "BRK-B", "NVDA", "TSLA", "ZZZZ", "GOOG"]


@pytest.fixture(autouse=True)
def calls(monkeypatch):
    seen = []
    monkeypatch.setattr(aa.call_events, "emit_call",
                        lambda provider, kind, symbols, started, outcome, status:
                        seen.append((provider, kind, symbols, outcome, status)))
    return seen


class Recorder:
    def __init__(self, body=RAW):
        self.requests, self.body = [], body

    def __call__(self, request):
        self.requests.append(request)
        return httpx.Response(200, json=self.body)


class SyncFake:
    """What StockHistoricalDataClient.get_stock_snapshot returns for RAW."""

    def get_stock_snapshot(self, req):
        return parse_obj_as_symbol_dict(Snapshot, RAW)


def _async(now, handler=None, **kw):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler or Recorder()))
    return aa.AsyncAlpaca("k", "s", "iex", client=client, now=lambda: now, **kw)


def _sync(now):
    return ap.AlpacaProvider("k", "s", "iex", client=SyncFake(), now=lambda: now)


def _run(coro):
    return asyncio.run(coro)


def test_snapshot_from_json_builds_the_alpaca_model():
    snap = aa.snapshot_from_json("AAPL", RAW["AAPL"])
    assert isinstance(snap, Snapshot)
    assert snap.latest_trade.price == 190.0
    assert snap.latest_trade.timestamp == datetime(2026, 9, 25, 14, 59, 30, tzinfo=UTC)
    assert (snap.latest_quote.bid_price, snap.latest_quote.ask_price) == (189.95, 190.05)
    assert aa.snapshot_from_json("NVDA", RAW["NVDA"]).latest_quote is None


@pytest.mark.parametrize("now", [NOW, AFTER, WEEKEND], ids=["regular", "after-hours", "weekend"])
def test_quote_answers_equal_the_sync_provider(now):
    assert _run(_async(now).latest_quote_answers(TICKERS, 300)) == \
        _sync(now).latest_quote_answers(TICKERS, 300)


@pytest.mark.parametrize("now", [NOW, AFTER, WEEKEND], ids=["regular", "after-hours", "weekend"])
def test_price_answers_equal_the_sync_provider(now):
    assert _run(_async(now).latest_price_answers(TICKERS, 300)) == \
        _sync(now).latest_price_answers(TICKERS, 300)


def test_regular_session_verdicts():
    details, old = _run(_async(NOW).latest_quote_answers(TICKERS, 300))
    assert old == frozenset()
    assert details["AAPL"] == QuoteDetail(
        symbol="AAPL", price=190.0, trade_at=datetime(2026, 9, 25, 14, 59, 30, tzinfo=UTC),
        bid=189.95, ask=190.05, quote_at=datetime(2026, 9, 25, 14, 59, 50, tzinfo=UTC),
        source="alpaca-iex")
    # a 20-min-old trade in session is a miss, but the fresh quote still makes a detail
    assert (details["MSFT"].price, details["MSFT"].trade_at, details["MSFT"].bid) == (None, None, 409.8)
    # one-sided quote: no quote_at, the fresh trade carries it (quote_at=None -> trade_at)
    assert (details["BRK-B"].price, details["BRK-B"].bid, details["BRK-B"].quote_at) == (470.5, None, None)
    assert set(details) == {"AAPL", "MSFT", "BRK-B"}       # NVDA old, TSLA zero, ZZZZ null, GOOG absent
    prices, old_p = _run(_async(NOW).latest_price_answers(TICKERS, 300))
    assert prices == {"AAPL": 190.0, "BRK-B": 470.5} and old_p == frozenset()


def test_after_hours_old_prints_are_flagged():
    prices, old = _run(_async(AFTER).latest_price_answers(TICKERS, 300))
    assert prices == {}
    assert old == frozenset({"AAPL", "MSFT", "BRK-B", "NVDA"})


def test_request_uses_the_live_feed_and_alpaca_symbols(calls):
    rec = Recorder()
    _run(_async(NOW, rec).latest_quote_answers(TICKERS, 300))
    (req,) = rec.requests
    assert req.url.host == "data.alpaca.markets" and req.url.path == "/v2/stocks/snapshots"
    assert req.url.params["symbols"] == "AAPL,MSFT,BRK.B,NVDA,TSLA,ZZZZ,GOOG"
    assert req.url.params["feed"] == "iex"
    assert calls == [("alpaca", "quotes", 7, "ok", None)]


def test_gate_sees_the_snapshots_kind_and_a_denial_sends_nothing():
    kinds = []

    async def deny(kind):
        kinds.append(kind)
        return False

    rec = Recorder()
    with pytest.raises(aa.BudgetDenied):
        _run(_async(NOW, rec, gate=deny).latest_price_answers(["AAPL"], 300))
    assert kinds == ["snapshots"] and rec.requests == []


def test_empty_response_is_an_empty_answer(calls):
    assert _run(_async(NOW, Recorder(body={})).latest_quote_answers(["AAPL"], 300)) == ({}, frozenset())
    assert calls[-1][3] == "empty"


def test_a_snapshot_that_fails_validation_fails_the_call():
    bad = {"AAPL": {"latestTrade": {"t": "not-a-time", "p": "x"}}}
    with pytest.raises(ap.AlpacaMiss, match="snapshot"):
        _run(_async(NOW, Recorder(body=bad)).latest_quote_answers(["AAPL"], 300))
```

- [ ] **Step 3: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_alpaca_async_snapshots.py`
Expected: FAIL — `AttributeError: module ... has no attribute 'snapshot_from_json'`.

- [ ] **Step 4: Extend the client** — `swingbot/core/marketdata/providers/alpaca_async.py`

Imports: add `from alpaca.data.models.snapshots import Snapshot`; extend the `alpaca_provider` import with `AlpacaProvider`; add `QuoteDetail` to the `shared.kinds` import:

```python
from alpaca.data.models.snapshots import Snapshot
...
from swingbot.core.marketdata.providers.alpaca_provider import (
    ROWS_PER_PAGE, SIP_DELAY, AlpacaAuthError, AlpacaMiss, AlpacaProvider, _frames_from_raw,
    _start_for)
...
from swingbot.core.marketdata.shared.kinds import PROVIDER_ALPACA, QuoteDetail
```

Constants, below `BARS_URL`:

```python
SNAPSHOTS_URL = f"{DATA_URL}/v2/stocks/snapshots"
_NO_HTTP = object()        # the verdict provider is never asked to fetch
```

Module function, above `class AsyncAlpaca`:

```python
def snapshot_from_json(symbol: str, raw: dict) -> Snapshot:
    """alpaca-py's own model, built exactly as its client builds it
    (parse_obj_as_symbol_dict -> Snapshot(symbol, raw_data))."""
    return Snapshot(symbol, raw)
```

In `AsyncAlpaca.__init__`, after `self._now = ...`:

```python
        # One verdict path (spec): the sync provider's _detail/_price_verdict
        # judge every snapshot. A placeholder client means no alpaca-py HTTP
        # client is built; this provider never fetches.
        self._verdicts = AlpacaProvider(key_id, secret, live_feed, client=_NO_HTTP, now=self._now)
```

New methods on `AsyncAlpaca`, after `daily_bars`:

```python
    async def _snapshots(self, tickers) -> tuple[list, datetime]:
        """One snapshots request: ([(our ticker, Snapshot), ...], now)."""
        by_symbol = {to_alpaca_symbol(t): t for t in tickers}
        params = {"symbols": ",".join(by_symbol), "feed": self._live_feed}
        body = await self._get(SNAPSHOTS_URL, params, "snapshots", len(by_symbol))
        try:
            pairs = [(by_symbol[s], snapshot_from_json(s, raw))
                     for s, raw in body.items() if s in by_symbol and raw is not None]
        except ValueError as exc:            # pydantic ValidationError is a ValueError
            raise AlpacaMiss(f"snapshot parse failed: {exc}") from exc
        return pairs, self._now()

    async def latest_quote_answers(self, tickers: list[str], max_trade_age_s: float
                                   ) -> tuple[dict[str, QuoteDetail], frozenset[str]]:
        """Same shape and values as AlpacaProvider.latest_quote_answers."""
        pairs, now = await self._snapshots(tickers)
        out, old = {}, set()
        for ticker, snap in pairs:
            detail, old_print = self._verdicts._detail(ticker, snap, now, max_trade_age_s)
            if detail is not None:
                out[ticker] = detail
            if old_print:
                old.add(ticker)
        return out, frozenset(old)

    async def latest_price_answers(self, tickers: list[str], max_trade_age_s: float
                                   ) -> tuple[dict[str, float], frozenset[str]]:
        """Same shape and values as AlpacaProvider.latest_price_answers."""
        pairs, now = await self._snapshots(tickers)
        out, old = {}, set()
        for ticker, snap in pairs:
            price, old_print = self._verdicts._price_verdict(snap, now, max_trade_age_s)
            if price is not None:
                out[ticker] = price
            elif old_print:
                old.add(ticker)
        return out, frozenset(old)
```

Update the module docstring's "snapshots (V262-5)" phrase to "snapshots".

- [ ] **Step 5: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/marketdata/test_alpaca_async_snapshots.py` — Expected: PASS
- `python scripts/dev/testrun.py file tests/marketdata/test_alpaca_async_bars.py` — Expected: PASS (V262-4/V262-4b unchanged)
- `python scripts/dev/testrun.py file tests/marketdata/test_alpaca_provider.py` — Expected: PASS
- `python scripts/dev/complexity_gate.py` — Expected: no function in `alpaca_async.py` at or above 15.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/marketdata/providers/alpaca_async.py tests/marketdata/test_alpaca_async_snapshots.py tests/marketdata/fixtures/alpaca_snapshots.json
git commit -m "feat(marketdata): v262 async Alpaca snapshots through alpaca-py models and the sync verdict code (V262-5)"
```
