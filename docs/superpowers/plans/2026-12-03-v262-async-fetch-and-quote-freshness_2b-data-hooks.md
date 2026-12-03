# v262 — Async fetch path and quote freshness, part 2b: data hooks and per-quote times

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v262-async-fetch-and-quote-freshness-design.md](../specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md)
**Index:** [2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md](2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Contracts`, `## Parallelisation`, `## Handoff` and the task ledger live there; every task below implicitly includes the Global Constraints.

Part 2's last task, split out of
`2026-12-03-v262-async-fetch-and-quote-freshness_2-md-loop.md` because V262-8
passed the 20 KB task cap (and the part the 1500-line cap). V262-8b threads the
router hooks V262-8 adds there through `data.py`.

# Phase 4 (continued) — Router and data hooks

### Task V262-8b: Data threads `ask` / `ask_bars` / `yf_fetch` to the router; per-quote times

**Model:** sonnet — keyword-only hooks threaded through four `data.py` functions plus one thread-local, on top of V260-7's shape; mechanical, pinned by fakes.

**Cross-plan gate:** needs **V260-7** merged (`data.price_batch_sources`, `_batch_labels`, `_reset_batch_labels`, `_note_labels`, `SOURCE_CACHE`/`SOURCE_STALE` in `data.py`). Check with `git grep -n "def price_batch_sources" -- swingbot/core/marketdata/data.py`; no hit means stop and report. Needs V262-8 merged (`router.latest_quotes(..., ask=)`, `router.daily_bars(..., ask_bars=)`).

**Files:**
- Modify: `swingbot/core/marketdata/data.py` (`get_daily_data_batch`, `_marked_quotes`, `get_current_price_batch`, `_price_batch_layer`; new `_hook_kwargs`, `_reset_batch_times`, `_quote_times`, `price_batch_quote_times`)
- Create: `tests/marketdata/test_price_batch_quote_times.py` (suite `market-data`)

**Interfaces:**
- Consumes: V262-8 `router.latest_quotes(tickers, yf_fetch, *, ask=None)`, `router.daily_bars(tickers, period, yf_fetch, *, ask_bars=None)`; V260-7's `data._batch_labels` (a `threading.local`), `_reset_batch_labels() -> dict`, `_note_labels(labels)`, `SOURCE_CACHE`, `SOURCE_STALE`.
- Produces (index `## Contracts`, V262-8):
  - `data.get_daily_data_batch(tickers, period="2y", *, ask_bars=None, yf_fetch=None)`; `data.get_current_price_batch(tickers, *, allow_stale=True, asker=Asker.SCAN, ask=None, yf_fetch=None)`; `_price_batch_layer(..., ask=None, yf_fetch=None)`; `_marked_quotes(..., ask=None, yf_fetch=None)`. The hooks act on the layer path only; `MARKETDATA_LAYER=off` ignores them (async refuses unless the layer is `on`, V262-2).
  - `data.price_batch_quote_times() -> dict[str, datetime | None]` — thread-local like `price_batch_sources()`: per ticker of the last `_price_batch_layer` call in this thread, the served quote's `trade_at or quote_at`; `None` for a last-good (`stale`) answer or a count-mode display hit (unknown age, which counts as stale); reset at the start of each `_price_batch_layer` call and by an off-mode `get_current_price_batch`.

**Design notes:**
- **A default call stays today's call, byte for byte.** A hook is forwarded only when given (`_hook_kwargs` drops `None`s; `router.latest_quotes`/`router.daily_bars` get `ask=`/`ask_bars=` only when set). Existing fakes with fixed signatures (`tests/marketdata/test_quote_layer.py`'s `quotes` fixture fakes `_marked_quotes(tickers, *, asker, max_age_s=None)`; its `layer.get` fake hands the fetch lambda back) keep passing untouched.
- The spot branch of `_marked_quotes` takes no hook: spot quotes never reach Alpaca, and the scan keeps them on the spawned worker (index `## Handoff`).
- The times live on V260-7's `_batch_labels` thread-local as a second attribute (`times`), so one object holds the last batch's labels and times.
- No `except` is added.

- [ ] **Step 1: Write the failing tests** — `tests/marketdata/test_price_batch_quote_times.py`

```python
"""v262 V262-8b: data's hooks reach the router; per-quote times per thread."""
from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from swingbot import config
from swingbot.core.marketdata import data
from swingbot.core.marketdata.providers import router
from swingbot.core.marketdata.shared import layer
from swingbot.core.marketdata.shared.kinds import Asker, QuoteDetail

T_TRADE = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)
T_QUOTE = T_TRADE - timedelta(seconds=30)


def _q(sym, price, trade_at, quote_at=None):
    return QuoteDetail(symbol=sym, price=price, trade_at=trade_at, bid=None, ask=None,
                       quote_at=quote_at, source="alpaca-iex")


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    data._last_good_batch_price.clear()
    data._price_cache.clear()
    yield
    data._last_good_batch_price.clear()
    data._price_cache.clear()


@pytest.fixture
def marked(monkeypatch):
    rec = {"kw": [], "answer": {}}

    def fake(tickers, *, asker, max_age_s=None, **kw):
        rec["kw"].append(kw)
        return {t: v for t, v in rec["answer"].items() if t in tickers}
    monkeypatch.setattr(data, "_marked_quotes", fake)
    return rec


def test_quote_times_carry_trade_at_else_quote_at(marked):
    marked["answer"] = {"AAPL": (_q("AAPL", 190.0, T_TRADE, T_QUOTE), True),
                        "MSFT": (_q("MSFT", 410.0, None, T_QUOTE), True)}
    assert data.get_current_price_batch(["AAPL", "MSFT"]) == {"AAPL": 190.0, "MSFT": 410.0}
    assert data.price_batch_quote_times() == {"AAPL": T_TRADE, "MSFT": T_QUOTE}


def test_a_served_non_fresh_layer_value_keeps_its_own_time(marked):
    marked["answer"] = {"AAPL": (_q("AAPL", 190.0, T_TRADE), False)}
    assert data.get_current_price_batch(["AAPL"]) == {"AAPL": 190.0}
    assert data.price_batch_quote_times() == {"AAPL": T_TRADE}


def test_a_fresh_only_call_drops_the_non_fresh_value_and_its_time(marked):
    marked["answer"] = {"AAPL": (_q("AAPL", 190.0, T_TRADE), False)}
    assert data.get_current_price_batch(["AAPL"], allow_stale=False) == {}
    assert data.price_batch_quote_times() == {}


def test_a_last_good_fallback_price_has_no_time(marked):
    data._last_good_batch_price["NVDA"] = (120.0, time.monotonic())
    assert data.get_current_price_batch(["NVDA"]) == {"NVDA": 120.0}
    assert data.price_batch_quote_times() == {"NVDA": None}


def test_times_reset_on_every_call(marked):
    marked["answer"] = {"AAPL": (_q("AAPL", 190.0, T_TRADE), True),
                        "MSFT": (_q("MSFT", 410.0, T_QUOTE), True)}
    data.get_current_price_batch(["AAPL"])
    data.get_current_price_batch(["MSFT"])
    assert data.price_batch_quote_times() == {"MSFT": T_QUOTE}


def test_times_are_per_thread(marked):
    marked["answer"] = {"AAPL": (_q("AAPL", 190.0, T_TRADE), True)}
    data.get_current_price_batch(["AAPL"])
    other = {}
    t = threading.Thread(target=lambda: other.update(data.price_batch_quote_times()))
    t.start()
    t.join()
    assert other == {}
    assert data.price_batch_quote_times() == {"AAPL": T_TRADE}


def test_off_mode_records_no_times(marked, monkeypatch):
    marked["answer"] = {"AAPL": (_q("AAPL", 190.0, T_TRADE), True)}
    data.get_current_price_batch(["AAPL"])
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    monkeypatch.setattr(data, "_price_batch_legacy", lambda tickers, allow_stale=True: {"AAPL": 1.0})
    assert data.get_current_price_batch(["AAPL"]) == {"AAPL": 1.0}
    assert data.price_batch_quote_times() == {}


def test_a_default_call_forwards_no_hook(marked):
    data.get_current_price_batch(["AAPL"])
    assert marked["kw"] == [{}]


def test_given_hooks_reach_marked_quotes(marked):
    ask, yf = object(), object()
    data.get_current_price_batch(["AAPL"], ask=ask, yf_fetch=yf)
    assert marked["kw"] == [{"ask": ask, "yf_fetch": yf}]


def test_marked_quotes_hands_the_hooks_to_router_latest_quotes(monkeypatch):
    seen = []

    def fake_latest(tickers, yf_fetch, **kw):
        seen.append((list(tickers), yf_fetch, kw))
        return {}

    def fake_get(kind, symbols, fetch, **kw):
        fetch(list(symbols))
        return {}
    monkeypatch.setattr(router, "latest_quotes", fake_latest)
    monkeypatch.setattr(layer, "get", fake_get)

    def ask(kind, wanted):
        return {}, frozenset()

    def yf(tickers):
        return {}

    data._marked_quotes(["AAPL"], asker=Asker.SCAN, ask=ask, yf_fetch=yf)
    assert seen == [(["AAPL"], yf, {"ask": ask})]
    seen.clear()
    data._marked_quotes(["AAPL"], asker=Asker.SCAN)
    assert seen == [(["AAPL"], data._yf_quote_details, {})]


def test_daily_batch_hooks_reach_the_router(monkeypatch):
    seen = []

    def fake_daily(tickers, period, yf_fetch, **kw):
        seen.append((list(tickers), period, yf_fetch, kw))
        return {}
    monkeypatch.setattr(router, "daily_bars", fake_daily)

    def ask_bars(batches, period):
        return []

    def yf(tickers, period):
        return {}

    data.get_daily_data_batch(["aapl"], "1y", ask_bars=ask_bars, yf_fetch=yf)
    assert seen == [(["AAPL"], "1y", yf, {"ask_bars": ask_bars})]
    seen.clear()
    data.get_daily_data_batch(["AAPL"])
    assert seen == [(["AAPL"], "2y", data._yf_daily_batch, {})]
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_price_batch_quote_times.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.marketdata.data' has no attribute 'price_batch_quote_times'` and `TypeError: ... unexpected keyword argument 'ask'`.

- [ ] **Step 3: Thread the hooks and record the times** — `swingbot/core/marketdata/data.py`

Every V260-7 line stays (`_reset_batch_labels`, `_note_labels`, `labels.update(...)`); the v262 additions are marked `# v262`.

1. Beside V260-7's `price_batch_sources`, add:

```python
def _hook_kwargs(ask, yf_fetch) -> dict:
    """v262: only the hooks a caller gave, so a default call is today's call exactly."""
    return {k: v for k, v in (("ask", ask), ("yf_fetch", yf_fetch)) if v is not None}


def _reset_batch_times() -> dict:
    _batch_labels.times = {}
    return _batch_labels.times


def _quote_times(marked: dict, served: dict) -> dict:
    """v262: {ticker: trade_at or quote_at} for the marked quotes this call served."""
    return {t: (q.trade_at or q.quote_at) for t, (q, _ok) in marked.items() if t in served}


def price_batch_quote_times() -> dict:
    """v262: per ticker of the last get_current_price_batch in this thread, the
    served quote's print or quote time (trade_at, else quote_at). None for a
    last-good (stale) answer or a count-mode display hit -- unknown age, which
    callers treat as stale. {} after an off-mode call or in a thread that never
    priced."""
    return dict(getattr(_batch_labels, "times", {}))
```

2. `get_daily_data_batch` — the signature, one docstring line and the last line:

```python
def get_daily_data_batch(tickers: list, period: str = "2y", *, ask_bars=None,
                         yf_fetch=None) -> dict:
```

Add to its docstring: `v262: ask_bars / yf_fetch (the scan's async path) replace the Alpaca batches and the yfinance batch; omitted, the call is unchanged.` Replace the final `return router.daily_bars(tickers, period, _yf_daily_batch)` with:

```python
    hooks = {"ask_bars": ask_bars} if ask_bars is not None else {}   # v262
    return router.daily_bars(tickers, period, yf_fetch or _yf_daily_batch, **hooks)
```

3. `_marked_quotes` — the signature and the `layer.get` fetch lambda:

```python
def _marked_quotes(tickers, *, asker, max_age_s=None, ask=None, yf_fetch=None) -> dict:
```

and, inside the `with router.asker_scope(asker):` block, replace the `entries = layer.get(...)` statement with:

```python
        hooks = {"ask": ask} if ask is not None else {}   # v262
        fetch_yf = yf_fetch or _yf_quote_details
        entries = layer.get(DataKind.QUOTE, rest,
                            lambda syms: router.latest_quotes(list(syms), fetch_yf, **hooks),
                            asker=asker, provider=PROVIDER_ALPACA, max_age_s=max_age_s,
                            encode=QuoteDetail.to_doc, decode=QuoteDetail.from_doc)
```

The spot read above it stays `router.latest_quotes(spot, _yf_quote_details)`.

4. `get_current_price_batch`:

```python
def get_current_price_batch(tickers: list, *, allow_stale: bool = True,
                            asker: Asker = Asker.SCAN, ask=None, yf_fetch=None) -> dict:
    """{ticker: price}. See _price_batch_legacy for the contract (unchanged).
    v171: MARKETDATA_LAYER off is that function exactly; count/on read
    get_quote_batch at `asker`, fresh-only when allow_stale=False.
    v260: this call's per-ticker labels are read back with price_batch_sources().
    v262: ask / yf_fetch (layer path only) swap the Alpaca and yfinance calls;
    price_batch_quote_times() reads back each served quote's time."""
    if config.MARKETDATA_LAYER == "off":
        _reset_batch_labels()
        _reset_batch_times()   # v262
        return _price_batch_legacy(tickers, allow_stale=allow_stale)
    return _price_batch_layer(tickers, allow_stale=allow_stale, asker=asker,
                              **_hook_kwargs(ask, yf_fetch))
```

5. `_price_batch_layer`:

```python
def _price_batch_layer(tickers, *, allow_stale: bool, asker, ask=None, yf_fetch=None) -> dict:
    labels = _reset_batch_labels()
    times = _reset_batch_times()   # v262
    tickers = _normalise_tickers(tickers)
    if not tickers:
        return {}
    now = time.monotonic()
    current = _count_mode_display_hit(tickers, now, allow_stale)
    if current is not None:
        labels.update(dict.fromkeys(current, SOURCE_CACHE))
        times.update(dict.fromkeys(current))   # v262: unknown age
        return current
    marked = _marked_quotes(tickers, asker=asker, **_hook_kwargs(ask, yf_fetch))
    out, served_stale = _split_fresh_prices(marked)
    # Only a fresh value is a new observation; a deferred / over-window one
    # is never re-stamped `now`, so the last-good TTL keeps counting.
    for ticker, price in out.items():
        _last_good_batch_price[ticker] = (price, now)
    if allow_stale:
        out.update(served_stale)
    times.update(_quote_times(marked, out))   # v262
    missing = [t for t in tickers if t not in out]
    if missing and allow_stale:
        stale = _stale_batch_fallback(missing, now)
        labels.update(dict.fromkeys(stale, SOURCE_STALE))
        times.update(dict.fromkeys(stale))   # v262: unknown age
        out.update(stale)
    return out
```

- [ ] **Step 4: Run the new tests and the neighbours that fake these paths**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_price_batch_quote_times.py`
Expected: PASS (11 passed, `0 failed`).

Run: `python scripts/dev/testrun.py file tests/marketdata/test_quote_layer.py`
Expected: PASS, `0 failed` (its fixed-signature fakes see today's calls).

Run: `python scripts/dev/testrun.py file tests/marketdata/test_price_batch_sources.py`
Expected: PASS, `0 failed` (V260-7's labels unchanged).

Run: `python scripts/dev/testrun.py file tests/marketdata/test_data_spot.py`
Expected: PASS, `0 failed`.

- [ ] **Step 5: Complexity check**

Run: `python -m radon cc -s -n C swingbot/core/marketdata/data.py`
Expected: no line for `_price_batch_layer`, `_marked_quotes`, `get_current_price_batch`, `get_daily_data_batch`, `_quote_times`, `_hook_kwargs`, `_reset_batch_times` or `price_batch_quote_times` (any line printed is a function this task did not touch, at its old grade).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/marketdata/data.py tests/marketdata/test_price_batch_quote_times.py
git commit -m "feat(marketdata): v262 data hooks and per-quote times for the layer price batch (V262-8b)"
```

