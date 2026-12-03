# v260 — Production bug sweep, part 2: price-source telemetry and the market-data DB pool

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v260-production-bug-sweep-design.md](../specs/2026-12-02-v260-production-bug-sweep-design.md)
**Index:** [2026-12-03-v260-production-bug-sweep_0-index.md](2026-12-03-v260-production-bug-sweep_0-index.md) — Global Constraints, Contracts, Parallelisation and Handoff live there and bind every task below.

Tasks V260-7..V260-11: B2 (each live price is labelled from the layer
`Entry` that served it, so cache hits and stale fallbacks stop reading as
`none`) and B4 (restart-only pool keys, a role-sized side pool with its own
queue wait, and a startup connection-budget check in the bot).

Facts the pack did not carry, checked at plan time:

- `tests/marketdata/test_quote_layer.py::quotes` fakes `data._marked_quotes`
  with the signature `(tickers, *, asker, max_age_s=None)`. A new keyword on
  the `_marked_quotes` call inside `_price_batch_layer` would break that
  fixture, so V260-7 records labels as a thread-local side effect and keeps
  both the signature and the `(QuoteDetail, fresh)` return.
- Layer `Entry.outcome` values are `fetched`, `hit`, `shared-wait` and
  `budget-deferred`.
- `tests/scanning/test_scan_telemetry_sources.py:80-131` pins the exact
  five-key `price_sources` set in three tests; V260-8 rewrites them (file added
  to V260-8's Modify list).
- `tests/test_config_v171_keys.py::test_fields_sit_together_after_the_spot_quote_age`
  pins the v171 Field block as contiguous; the contract puts the nine pool keys
  directly after `MARKETDATA_PG_TIMEOUT_MS`, inside that block, so V260-9
  narrows that test to ignore `MARKETDATA_PG_POOL_*` (file added to V260-9's
  Modify list).
- A QueuePool wait raises `sqlalchemy.exc.TimeoutError`, which is neither
  `OperationalError` nor `InterfaceError`: `side_connection`'s back-off clause
  already lets it through; V260-10 pins that behaviour rather than adding code.

# Phase B2 — price-source labels

### Task V260-7: Per-ticker price labels from the layer `Entry`

**Model:** sonnet — a thread-local side record beside an existing read path, against a fixed contract; the one judgement (no signature change on `_marked_quotes`) is made here.

**Files:**
- Modify: `swingbot/core/marketdata/providers/base.py` (two constants after `SOURCE_SPOT_SCALED`, line 20)
- Modify: `swingbot/core/marketdata/data.py` (`_marked_quotes` :241-260, `get_current_price_batch` :263-270, `_price_batch_layer` :273-291; new helpers beside them; base import at :20)
- Create: `tests/marketdata/test_price_batch_sources.py` (suite `market-data`)

**Interfaces:**
- Consumes: `router.last_source(ticker) -> str | None` (`providers/router.py:573`); `Entry.outcome` (`shared/kinds.py:89-98`).
- Produces (index § Contracts, final):
  - `base.SOURCE_CACHE = "cache"`, `base.SOURCE_STALE = "stale"` — **not** added to `PRICE_SOURCES`.
  - `data._quote_sources(entries: dict) -> dict[str, str]` — per ticker: `SOURCE_CACHE` when `entry.outcome != "fetched"` (so `hit`, `shared-wait`, `budget-deferred`), else `router.last_source(t) or "none"`.
  - `data.price_batch_sources() -> dict[str, str]` — a copy of the labels the last `get_current_price_batch` call recorded **in this thread**; `{}` in a thread that never priced a batch.
  - Internal (tests reset it with `monkeypatch.setattr(data, "_batch_labels", threading.local())`): `_batch_labels = threading.local()` (attribute `sources: dict`), `_reset_batch_labels() -> dict`, `_note_labels(labels: dict) -> None`.

**Why.** `fetch._price_batch_with_sources` labels each price with
`router.last_source(t)`, which only the router's own fetch writes. A quote
the shared Postgres cache served, a `_stale_batch_fallback` answer, or any
price in a freshly spawned worker that did not fetch has no router record,
so it counts as `none` (spec § B2). The layer `Entry` already says whether
this call fetched it (`outcome == "fetched"`, `layer.py:171`); a fetched entry
keeps the router's label, which still tells Alpaca from a yfinance fallback
or an old print.

**Label rules** (Handoff § B2, binding):

| How the ticker was answered | Label |
|---|---|
| layer entry, `outcome == "fetched"` | `router.last_source(t) or "none"` |
| layer entry, any other outcome (`hit`, `shared-wait`, `budget-deferred`) | `cache` |
| spot metal (never reaches the layer) | `router.last_source(t) or "none"` (today `spot`) |
| `_count_mode_display_hit` short-circuit (count mode) | `cache` for every ticker |
| `_stale_batch_fallback` | `stale` (overrides an earlier layer label) |
| `MARKETDATA_LAYER=off` (legacy path) | nothing recorded — `price_batch_sources()` returns `{}` |

**Design constraint.** `_marked_quotes` keeps its signature and its
`{ticker: (QuoteDetail, fresh)}` return: `tests/marketdata/test_quote_layer.py::quotes`
replaces it with a fake of signature `(tickers, *, asker, max_age_s=None)`, and
its other callers (`data.py:192`, `:912`) must not change. It records labels
through `_note_labels`, which writes only into the dict the current thread's
latest `_price_batch_layer` call opened (`_reset_batch_labels`); with no open
dict (a thread that never priced a batch) it does nothing.

- [ ] **Step 1: Write the failing tests**

Create `tests/marketdata/test_price_batch_sources.py`:

```python
"""v260 B2: each live price is labelled by how it was served -- the layer
Entry's outcome, the count-mode short-circuit, or the last-good fallback."""
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from swingbot import config
from swingbot.core.marketdata import data
from swingbot.core.marketdata.providers import base, router
from swingbot.core.marketdata.shared import layer
from swingbot.core.marketdata.shared.kinds import Asker, Entry, QuoteDetail


def _q(sym, price=190.0, age=1.0, source="alpaca-iex"):
    at = datetime.now(timezone.utc) - timedelta(seconds=age)
    return QuoteDetail(symbol=sym, price=price, trade_at=at, bid=None, ask=None,
                       quote_at=None, source=source)


def _entry(sym, outcome, price=190.0):
    return Entry(value=_q(sym, price), fetched_at=datetime.now(timezone.utc),
                 source="alpaca", outcome=outcome)


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    monkeypatch.setattr(data, "_batch_labels", threading.local())
    data._last_good_batch_price.clear()
    data._price_cache.clear()
    yield
    data._last_good_batch_price.clear()
    data._price_cache.clear()


@pytest.fixture
def entries(monkeypatch):
    """layer.get answers from this dict; a symbol absent from it is a miss."""
    held: dict = {}
    monkeypatch.setattr(layer, "get",
                        lambda kind, symbols, fetch, **kw: {s: held[s] for s in symbols if s in held})
    return held


def _router_labels(monkeypatch, labels):
    monkeypatch.setattr(router, "last_source", lambda t: labels.get(t))


def test_cache_and_stale_are_not_router_price_sources():
    assert (base.SOURCE_CACHE, base.SOURCE_STALE) == ("cache", "stale")
    assert base.PRICE_SOURCES == ("alpaca", "yfinance", "yfinance-fallback", "yfinance-old-print")


def test_quote_sources_labels_every_outcome_but_fetched_as_cache(monkeypatch):
    _router_labels(monkeypatch, {"AAPL": "alpaca", "SAP.DE": "yfinance-old-print"})
    got = data._quote_sources({
        "AAPL": _entry("AAPL", "fetched"), "SAP.DE": _entry("SAP.DE", "fetched"),
        "ZZZ": _entry("ZZZ", "fetched"), "MSFT": _entry("MSFT", "hit"),
        "NVDA": _entry("NVDA", "shared-wait"), "AMD": _entry("AMD", "budget-deferred")})
    assert got == {"AAPL": "alpaca", "SAP.DE": "yfinance-old-print", "ZZZ": "none",
                   "MSFT": "cache", "NVDA": "cache", "AMD": "cache"}


def test_a_layer_hit_is_labelled_cache(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    entries["AAPL"] = _entry("AAPL", "hit")
    assert data.get_current_price_batch(["AAPL"]) == {"AAPL": 190.0}
    assert data.price_batch_sources() == {"AAPL": "cache"}


def test_a_miss_the_layer_fetched_keeps_the_router_label(entries, monkeypatch):
    _router_labels(monkeypatch, {"AAPL": "alpaca", "SAP.DE": "yfinance-fallback"})
    entries["AAPL"] = _entry("AAPL", "fetched")
    entries["SAP.DE"] = _entry("SAP.DE", "fetched", 50.0)
    data.get_current_price_batch(["AAPL", "SAP.DE"])
    assert data.price_batch_sources() == {"AAPL": "alpaca", "SAP.DE": "yfinance-fallback"}


def test_a_peer_fetch_waited_on_is_cache(entries, monkeypatch):
    _router_labels(monkeypatch, {"AAPL": "alpaca"})
    entries["AAPL"] = _entry("AAPL", "shared-wait")
    data.get_current_price_batch(["AAPL"])
    assert data.price_batch_sources() == {"AAPL": "cache"}


def test_a_last_good_fallback_is_labelled_stale(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    data._last_good_batch_price["MSFT"] = (410.0, time.monotonic())
    assert data.get_current_price_batch(["MSFT"]) == {"MSFT": 410.0}
    assert data.price_batch_sources() == {"MSFT": "stale"}


def test_a_trading_call_never_labels_a_ticker_it_did_not_price(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    data._last_good_batch_price["MSFT"] = (410.0, time.monotonic())
    assert data.get_current_price_batch(["MSFT"], allow_stale=False) == {}
    assert data.price_batch_sources() == {}


def test_ninety_two_cache_hits_are_ninety_two_cache_labels(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    symbols = [f"T{i:02d}" for i in range(92)]
    entries.update({s: _entry(s, "hit") for s in symbols})
    assert len(data.get_current_price_batch(symbols)) == 92
    labels = data.price_batch_sources()
    assert set(labels.values()) == {"cache"} and len(labels) == 92


def test_count_mode_display_short_circuit_is_cache(entries, monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "count")
    data._last_good_batch_price["AAPL"] = (190.0, time.monotonic())
    assert data.get_current_price_batch(["AAPL"]) == {"AAPL": 190.0}
    assert data.price_batch_sources() == {"AAPL": "cache"}


def test_a_spot_metal_keeps_the_router_label(entries, monkeypatch):
    _router_labels(monkeypatch, {"XAUUSD": "spot"})
    monkeypatch.setattr(router, "latest_quotes",
                        lambda syms, yf_fetch: {"XAUUSD": _q("XAUUSD", 2400.0, source="spot")})
    data.get_current_price_batch(["XAUUSD"])
    assert data.price_batch_sources() == {"XAUUSD": "spot"}


def test_off_mode_records_nothing(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    entries["AAPL"] = _entry("AAPL", "hit")
    data.get_current_price_batch(["AAPL"])
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    monkeypatch.setattr(data, "_price_batch_legacy", lambda tickers, allow_stale=True: {"AAPL": 1.0})
    data.get_current_price_batch(["AAPL"])
    assert data.price_batch_sources() == {}


def test_each_call_starts_a_new_record(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    entries["AAPL"] = _entry("AAPL", "hit")
    entries["MSFT"] = _entry("MSFT", "hit", 410.0)
    data.get_current_price_batch(["AAPL"])
    data.get_current_price_batch(["MSFT"])
    assert data.price_batch_sources() == {"MSFT": "cache"}


def test_labels_belong_to_the_thread_that_priced(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    entries["AAPL"] = _entry("AAPL", "hit")
    seen = {}

    def price_in_thread():
        data.get_current_price_batch(["AAPL"])
        seen.update(data.price_batch_sources())
    worker = threading.Thread(target=price_in_thread)
    worker.start()
    worker.join()
    assert seen == {"AAPL": "cache"}
    assert data.price_batch_sources() == {}


def test_the_returned_labels_are_a_copy(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    entries["AAPL"] = _entry("AAPL", "hit")
    data.get_current_price_batch(["AAPL"])
    data.price_batch_sources()["AAPL"] = "alpaca"
    assert data.price_batch_sources() == {"AAPL": "cache"}


def test_marked_quotes_return_shape_is_unchanged(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    entries["AAPL"] = _entry("AAPL", "hit")
    marked = data._marked_quotes(["AAPL"], asker=Asker.SCAN)
    assert set(marked) == {"AAPL"}
    quote, fresh = marked["AAPL"]
    assert quote.price == 190.0 and fresh is True


def test_marked_quotes_alone_records_nothing_in_a_thread_that_never_priced(entries, monkeypatch):
    _router_labels(monkeypatch, {})
    entries["AAPL"] = _entry("AAPL", "hit")
    data._marked_quotes(["AAPL"], asker=Asker.SCAN)
    assert data.price_batch_sources() == {}
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_price_batch_sources.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.marketdata.providers.base' has no attribute 'SOURCE_CACHE'` (and `data` has no `_batch_labels` / `price_batch_sources`).

- [ ] **Step 3: Add the constants to `providers/base.py`**

After `SOURCE_SPOT_SCALED` (line 20), above the `PRICE_SOURCES` comment:

```python
#: v260 B2: a live price the shared layer served without fetching it in this
#: call (hit, shared-wait, budget-deferred), and one answered by the in-process
#: last-good fallback. Scan telemetry labels only -- never a router tag, so
#: neither is in PRICE_SOURCES and neither enters a fallback / old-print rate.
SOURCE_CACHE = "cache"
SOURCE_STALE = "stale"
```

- [ ] **Step 4: Implement the label record in `data.py`**

1. Import `SOURCE_CACHE, SOURCE_STALE` beside `SOURCE_YF` on line 20.
2. Above `_marked_quotes`, add `_batch_labels = threading.local()` (comment: "v260 B2: {ticker: label} of the last get_current_price_batch in this thread") and:
   - `_reset_batch_labels() -> dict` — sets `_batch_labels.sources = {}` and returns that dict.
   - `_note_labels(labels: dict) -> None` — `current = getattr(_batch_labels, "sources", None)`; when not None, `current.update(labels)`.
   - `price_batch_sources() -> dict[str, str]` — `dict(getattr(_batch_labels, "sources", {}))`. Docstring: the labels of the last `get_current_price_batch` in this thread (the label table above, in prose); `{}` after an off-mode call or in a thread that never priced.
   - `_quote_sources(entries: dict) -> dict[str, str]` — the comprehension from the Interfaces line.
3. `_marked_quotes`: right after the spot read builds `out`, `_note_labels({t: router.last_source(t) or "none" for t in out})`; right after `layer.get` returns `entries`, `_note_labels(_quote_sources(entries))`. Return value and signature unchanged.
4. `_price_batch_layer`: first statement `labels = _reset_batch_labels()`; when `_count_mode_display_hit` answers, `labels.update(dict.fromkeys(current, SOURCE_CACHE))` before returning it; the last-good branch becomes

```python
    if missing and allow_stale:
        stale = _stale_batch_fallback(missing, now)
        labels.update(dict.fromkeys(stale, SOURCE_STALE))
        out.update(stale)
```

5. `get_current_price_batch`: in the `off` branch call `_reset_batch_labels()` before returning `_price_batch_legacy(...)` (off records nothing). Add one docstring line: "v260: this call's per-ticker labels are read back with price_batch_sources()."

- [ ] **Step 5: Run the new tests and the neighbours that fake this path**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_price_batch_sources.py`
Expected: PASS (16 passed, `0 failed`).

Run: `python scripts/dev/testrun.py file tests/marketdata/test_quote_layer.py`
Expected: PASS, `0 failed` (the `quotes` fake still matches `_marked_quotes`'s call).

Run: `python scripts/dev/testrun.py file tests/marketdata/test_data_spot.py`
Expected: PASS, `0 failed`.

- [ ] **Step 6: Complexity check**

Run: `python -m radon cc -s -n C swingbot/core/marketdata/data.py`
Expected: no line for `_price_batch_layer`, `_marked_quotes`, `_quote_sources`, `_note_labels` or `price_batch_sources`.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/marketdata/providers/base.py swingbot/core/marketdata/data.py tests/marketdata/test_price_batch_sources.py
git commit -m "fix(v260): label each live price from the layer Entry that served it"
```

### Task V260-8: Scan telemetry counts `cache` / `stale`; worker path; rates inert

**Model:** sonnet — a two-line label change in the worker body plus pinned telemetry tests; the rate formulas are read, not edited.

**Files:**
- Modify: `swingbot/core/scanning/fetch.py` (imports :22-28, `_PRICE_SOURCE_KEYS` :45, `_price_batch_with_sources` :75-87)
- Modify: `tests/scanning/test_scan_telemetry_sources.py` (three tests at :80-131 pin the old five-key set; **added to the ledger row**)
- Create: `tests/scanning/test_price_source_labels.py` (suite `scanning`)

**Interfaces:**
- Consumes (V260-7): `data.price_batch_sources() -> dict[str, str]`; `base.SOURCE_CACHE = "cache"`, `base.SOURCE_STALE = "stale"`.
- Produces (index § Contracts, final): `fetch._PRICE_SOURCE_KEYS = PRICE_SOURCES + (SOURCE_CACHE, SOURCE_STALE, "none")`, so `reset_fetch_stats()` seeds and `fetch_stats()["price_sources"]` carries `alpaca, yfinance, yfinance-fallback, yfinance-old-print, cache, stale, none`. v261's `quotes.summary` reads this dict (Handoff: `cache` = priced, `stale` = priced-but-stale).

**Why.** The live-price chunk runs in a spawned worker (`_run_bounded`), and
its `sources` dict is the only thing that travels back to `_fetch_stats`
besides the prices (`__counts__` rides in it already). Labelling from
`price_batch_sources()` in that same worker, inside the same thread that
priced, puts the Entry-based label into the existing carrier: nothing new
crosses the process boundary (spec § B2). `none` then means "no price at all".

**Rates stay unchanged by construction.** `telemetry.fallback_rate` and
`telemetry.old_print_rate` sum only `alpaca`, `yfinance-fallback` and
`yfinance-old-print`; cache hits were `none` before and are `cache` now, in
neither term. Neither function is edited (Global Constraints). The Risk API
pools `price_sources` through `fallback_rate` (`admin/api_v1/risk.py:72-75`);
no UI change (Handoff, partner 2026-12-03).

- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_price_source_labels.py`:

```python
"""v260 B2: scan telemetry counts cache hits as `cache` and last-good answers
as `stale`; `none` is a ticker with no price at all. The rates ignore both."""
import threading
import time
from datetime import datetime, timezone

import pytest

from swingbot import config
from swingbot.core.marketdata import data
from swingbot.core.marketdata.providers import router
from swingbot.core.marketdata.shared import counters, layer
from swingbot.core.marketdata.shared.kinds import Entry, QuoteDetail
from swingbot.core.scanning import fetch, telemetry


class _InlinePool:
    def __init__(self, max_workers=None, mp_context=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def submit(self, fn, *args):
        from concurrent.futures import Future
        fut = Future()
        try:
            fut.set_result(fn(*args))
        except Exception as exc:
            fut.set_exception(exc)
        return fut


def _entry(sym, outcome, price=190.0):
    now = datetime.now(timezone.utc)
    quote = QuoteDetail(symbol=sym, price=price, trade_at=now, bid=None, ask=None,
                        quote_at=None, source="alpaca-iex")
    return Entry(value=quote, fetched_at=now, source="alpaca", outcome=outcome)


@pytest.fixture(autouse=True)
def live_path(monkeypatch):
    """The real get_current_price_batch over a faked layer, run inline."""
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    monkeypatch.setattr(data, "_batch_labels", threading.local())
    monkeypatch.setattr(fetch, "ProcessPoolExecutor", _InlinePool)
    monkeypatch.setattr(counters, "merge", lambda rows: None)
    data._last_good_batch_price.clear()
    data._price_cache.clear()
    fetch.reset_fetch_stats()
    yield
    data._last_good_batch_price.clear()
    data._price_cache.clear()


@pytest.fixture
def entries(monkeypatch):
    held: dict = {}
    monkeypatch.setattr(layer, "get",
                        lambda kind, symbols, fetch_fn, **kw: {s: held[s] for s in symbols if s in held})
    return held


def _counts():
    return fetch.fetch_stats()["price_sources"]


def test_price_source_keys_add_cache_and_stale_before_none():
    assert fetch._PRICE_SOURCE_KEYS == (
        "alpaca", "yfinance", "yfinance-fallback", "yfinance-old-print", "cache", "stale", "none")
    assert set(_counts()) == set(fetch._PRICE_SOURCE_KEYS)


def test_a_layer_hit_counts_as_cache(entries, monkeypatch):
    monkeypatch.setattr(router, "last_source", lambda t: None)
    entries["AAPL"] = _entry("AAPL", "hit")
    assert fetch._fetch_live_prices(["AAPL"]) == {"AAPL": 190.0}
    assert _counts()["cache"] == 1 and _counts()["none"] == 0


def test_a_miss_answered_by_alpaca_counts_alpaca(entries, monkeypatch):
    monkeypatch.setattr(router, "last_source", lambda t: "alpaca")
    entries["AAPL"] = _entry("AAPL", "fetched")
    fetch._fetch_live_prices(["AAPL"])
    assert _counts()["alpaca"] == 1 and _counts()["cache"] == 0


def test_a_last_good_fallback_counts_as_stale(entries, monkeypatch):
    monkeypatch.setattr(router, "last_source", lambda t: None)
    data._last_good_batch_price["MSFT"] = (410.0, time.monotonic())
    assert fetch._fetch_live_prices(["MSFT"]) == {"MSFT": 410.0}
    assert _counts()["stale"] == 1 and _counts()["none"] == 0


def test_a_ninety_two_hit_batch_no_longer_reads_none(entries, monkeypatch):
    monkeypatch.setattr(router, "last_source", lambda t: None)
    symbols = [f"T{i:02d}" for i in range(92)]
    entries.update({s: _entry(s, "hit") for s in symbols})
    assert len(fetch._fetch_live_prices(symbols)) == 92
    assert _counts()["cache"] == 92 and _counts()["none"] == 0


def test_the_only_none_is_a_ticker_with_no_price(entries, monkeypatch):
    monkeypatch.setattr(router, "last_source", lambda t: None)
    entries["AAPL"] = _entry("AAPL", "hit")
    assert fetch._fetch_live_prices(["AAPL", "ZZZZ"]) == {"AAPL": 190.0}
    assert (_counts()["cache"], _counts()["none"]) == (1, 1)


def test_old_print_and_fallback_rates_over_a_cache_only_scan_are_none(entries, monkeypatch):
    monkeypatch.setattr(router, "last_source", lambda t: None)
    entries.update({s: _entry(s, "hit") for s in ("AAPL", "MSFT")})
    fetch._fetch_live_prices(["AAPL", "MSFT"])
    assert telemetry.old_print_rate(_counts()) is None
    assert telemetry.fallback_rate([_counts()]) is None


def test_the_worker_path_carries_cache_and_stale_through_the_counts_merge(monkeypatch):
    rows = [("2026-12-03T14:00:00+00:00", "alpaca", "quote", "SCAN", "fetched", 1)]
    merged = []
    monkeypatch.setattr(fetch, "get_current_price_batch",
                        lambda tickers: {"AAPL": 190.0, "MSFT": 410.0, "NVDA": 120.0})
    monkeypatch.setattr(fetch, "price_batch_sources",
                        lambda: {"AAPL": "cache", "MSFT": "stale", "NVDA": "alpaca"})
    monkeypatch.setattr(router, "last_source", lambda t: "yfinance")
    monkeypatch.setattr(counters, "snapshot_and_clear", lambda: list(rows))
    monkeypatch.setattr(counters, "merge", merged.extend)
    fetch._fetch_live_prices(["AAPL", "MSFT", "NVDA"])
    assert merged == rows
    counts = _counts()
    assert (counts["cache"], counts["stale"], counts["alpaca"], counts["yfinance"]) == (1, 1, 1, 0)
    assert "__counts__" not in counts


def test_an_unlabelled_price_falls_back_to_the_router(monkeypatch):
    monkeypatch.setattr(fetch, "get_current_price_batch", lambda tickers: {"AAPL": 190.0})
    monkeypatch.setattr(fetch, "price_batch_sources", lambda: {})
    monkeypatch.setattr(router, "last_source", lambda t: "yfinance-old-print")
    fetch._fetch_live_prices(["AAPL"])
    assert _counts()["yfinance-old-print"] == 1


def test_a_spot_label_still_lands_in_none(monkeypatch):
    monkeypatch.setattr(fetch, "get_current_price_batch", lambda tickers: {"XAUUSD": 2400.0})
    monkeypatch.setattr(fetch, "price_batch_sources", lambda: {"XAUUSD": "spot"})
    fetch._fetch_live_prices(["XAUUSD"])
    assert _counts()["none"] == 1


def test_the_pooled_fallback_rate_does_not_shift_when_old_and_new_rows_mix():
    daily = {"alpaca": 40, "yfinance-fallback": 4}
    old_row = {"alpaca": 8, "yfinance-fallback": 2, "yfinance-old-print": 1, "none": 81}
    new_row = {"alpaca": 8, "yfinance-fallback": 2, "yfinance-old-print": 1,
               "cache": 79, "stale": 2, "none": 0}
    old_only = telemetry.fallback_rate([daily, old_row, daily, old_row])
    mixed = telemetry.fallback_rate([daily, old_row, daily, new_row])
    assert mixed == old_only
    assert telemetry.old_print_rate(new_row) == telemetry.old_print_rate(old_row)


def test_the_risk_page_pooled_rate_is_the_same_over_mixed_rows(monkeypatch):
    from swingbot.admin.api_v1 import risk
    monkeypatch.setattr(router, "stats", lambda: {"breaker_open": False})
    daily = {"alpaca": 40, "yfinance-fallback": 4}
    old_row = {"data_sources": daily, "price_sources": {"alpaca": 8, "yfinance-fallback": 2, "none": 82}}
    new_row = {"data_sources": daily,
               "price_sources": {"alpaca": 8, "yfinance-fallback": 2, "cache": 80, "stale": 2, "none": 0}}
    before = risk._data_sources_summary([old_row, old_row])["fallback_rate"]
    after = risk._data_sources_summary([old_row, new_row])["fallback_rate"]
    assert before == after == round(12 / 108, 4)   # (4+2+4+2) / (44+10+44+10)
```

- [ ] **Step 2: Rewrite the three old key-set pins in `tests/scanning/test_scan_telemetry_sources.py`**

These tests monkeypatch `fetch.get_current_price_batch`, so the real label
record never runs; give them a fixture that keeps `price_batch_sources`
empty (the router label then decides, as they expect), and widen the pinned
key set:

- Add near `_InlinePool`:

```python
@pytest.fixture
def no_labels(monkeypatch):
    from swingbot.core.scanning import fetch
    monkeypatch.setattr(fetch, "price_batch_sources", lambda: {})
```

  (add `import pytest` at the top), and take `no_labels` as an argument in
  `test_live_prices_count_each_tickers_provider`,
  `test_a_failed_chunk_counts_its_tickers_as_none`,
  `test_live_price_worker_counts_travel_back_to_the_parent`,
  `test_an_old_print_answered_by_yfinance_gets_its_own_bucket` and
  `test_an_old_print_yfinance_also_failed_for_lands_in_none`.
- `test_live_prices_count_each_tickers_provider` expects
  `{"alpaca": 1, "yfinance": 1, "yfinance-fallback": 0, "yfinance-old-print": 0, "cache": 0, "stale": 0, "none": 1}`.
- `test_a_failed_chunk_counts_its_tickers_as_none` expects the key set
  `{"alpaca", "yfinance", "yfinance-fallback", "yfinance-old-print", "cache", "stale", "none"}`.
- `test_price_source_keys_are_the_provider_tags_plus_none` is renamed
  `test_price_source_keys_are_the_provider_tags_plus_cache_stale_none` and asserts
  `fetch._PRICE_SOURCE_KEYS == PRICE_SOURCES + ("cache", "stale", "none")` (the
  `PRICE_SOURCES` tuple assertion stays).

- [ ] **Step 3: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_price_source_labels.py`
Expected: FAIL — `AttributeError: <module 'swingbot.core.scanning.fetch'> has no attribute 'price_batch_sources'` in the worker tests, and the key-tuple assertion fails.

- [ ] **Step 4: Implement in `swingbot/core/scanning/fetch.py`**

1. Add `price_batch_sources` to the `from swingbot.core.marketdata.data import (...)` block (:22-24) and import `SOURCE_CACHE, SOURCE_STALE` beside `PRICE_SOURCES` (:28).
2. `_PRICE_SOURCE_KEYS = PRICE_SOURCES + (SOURCE_CACHE, SOURCE_STALE, "none")`; extend the comment above `_fetch_stats` (:39-43) with: "v260: `cache` = served by the shared layer without a fetch in this call, `stale` = the last-good fallback; `none` = no price at all."
3. `_price_batch_with_sources`, between the `get_current_price_batch` call and the `__counts__` line:

```python
    labels = price_batch_sources()
    sources = {t: labels.get(t) or router.last_source(t) or "none" for t in prices}
```

   and a docstring line: "v260: the label is the layer Entry's (price_batch_sources, same thread as the pricing call); the router's record only when no label was recorded (MARKETDATA_LAYER=off)."

`_record_price_sources` and `_merge_worker_counts` are unchanged.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_price_source_labels.py`
Expected: PASS (13 passed, `0 failed`).

Run: `python scripts/dev/testrun.py file tests/scanning/test_scan_telemetry_sources.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/scanning/test_provider_health.py`
Expected: PASS, `0 failed` (its dicts carry `none` and are unaffected by new keys).

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_risk.py`
Expected: PASS, `0 failed`.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/fetch.py tests/scanning/test_price_source_labels.py tests/scanning/test_scan_telemetry_sources.py
git commit -m "fix(v260): scan telemetry counts cache and stale live prices, not none"
```

# Phase B4 — the market-data DB pool

### Task V260-9: Side-pool config keys (restart-only)

**Model:** haiku — nine schema Fields and nine `.env.example` lines with every value pinned, plus a table-driven test.

**Files:**
- Modify: `swingbot/config.py` (insert directly after the `MARKETDATA_PG_TIMEOUT_MS` Field, :891-894, before `MARKETDATA_LEASE_SECONDS`)
- Modify: `.env.example` (insert directly after `MARKETDATA_PG_TIMEOUT_MS=250`, line 496)
- Modify: `tests/test_config_v171_keys.py` (`test_fields_sit_together_after_the_spot_quote_age` :53-56 ignores the v260 block; **added to the ledger row**)
- Create: `tests/test_config_v260_keys.py` (suite `config`)

**Interfaces:**
- Consumes: `config.Field` (`config.py:74-97`), `config._cast`.
- Produces (index § Contracts, final) — `config.<attr>` ints, key == attr, section `"Data Sources"`, `type="number"`, `hot_reloadable=False`, `search_class` left at `"excluded"`, help starting `"v260. Restart-only."`:

| attr | default | min | max | step |
|---|---|---|---|---|
| `MARKETDATA_PG_POOL_TIMEOUT_MS` | 1000 | 100 | 10000 | 50 |
| `MARKETDATA_PG_POOL_BOT_SIZE` | 2 | 1 | 10 | 1 |
| `MARKETDATA_PG_POOL_BOT_OVERFLOW` | 3 | 0 | 10 | 1 |
| `MARKETDATA_PG_POOL_ADMIN_SIZE` | 1 | 1 | 10 | 1 |
| `MARKETDATA_PG_POOL_ADMIN_OVERFLOW` | 3 | 0 | 10 | 1 |
| `MARKETDATA_PG_POOL_REFRESHER_SIZE` | 1 | 1 | 10 | 1 |
| `MARKETDATA_PG_POOL_REFRESHER_OVERFLOW` | 1 | 0 | 10 | 1 |
| `MARKETDATA_PG_POOL_WORKER_SIZE` | 1 | 1 | 10 | 1 |
| `MARKETDATA_PG_POOL_WORKER_OVERFLOW` | 1 | 0 | 10 | 1 |

  V260-10 reads them as `config.MARKETDATA_PG_POOL_<ROLE>_SIZE` / `_OVERFLOW` and `config.MARKETDATA_PG_POOL_TIMEOUT_MS`.

**Why.** The side pool is `(1, 1)` in bot and admin and `(1, 0)` in workers,
with a pool wait equal to the 250 ms statement timeout, against about ten
concurrent users; a wait past 250 ms fails open, which skips the cache and
lets a budget take pass unchecked (spec § B4). The sizes become schema keys
per container role, and the queue wait gets its own key. The engine is built
once, so the keys are restart-only: SIGHUP does not resize a live pool
(V260-10 enforces that by keeping them out of `_get`'s rebuild signature).
`PROCESS_ROLE` is **not** added here (v261's V261-1 owns it; Handoff).

- [ ] **Step 1: Write the failing tests**

Create `tests/test_config_v260_keys.py`:

```python
"""v260 B4: the market-data side pool's queue wait and per-role sizes --
restart-only schema keys (index "Contracts: config")."""
import pathlib

import pytest

from swingbot import config

REPO = pathlib.Path(__file__).resolve().parents[1]

#: attr -> (default, min, max, step). Dict order is the FIELDS order.
V260_FIELDS = {
    "MARKETDATA_PG_POOL_TIMEOUT_MS": ("1000", 100, 10000, 50),
    "MARKETDATA_PG_POOL_BOT_SIZE": ("2", 1, 10, 1),
    "MARKETDATA_PG_POOL_BOT_OVERFLOW": ("3", 0, 10, 1),
    "MARKETDATA_PG_POOL_ADMIN_SIZE": ("1", 1, 10, 1),
    "MARKETDATA_PG_POOL_ADMIN_OVERFLOW": ("3", 0, 10, 1),
    "MARKETDATA_PG_POOL_REFRESHER_SIZE": ("1", 1, 10, 1),
    "MARKETDATA_PG_POOL_REFRESHER_OVERFLOW": ("1", 0, 10, 1),
    "MARKETDATA_PG_POOL_WORKER_SIZE": ("1", 1, 10, 1),
    "MARKETDATA_PG_POOL_WORKER_OVERFLOW": ("1", 0, 10, 1),
}


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


@pytest.mark.parametrize("attr", sorted(V260_FIELDS))
def test_field_is_a_restart_only_data_sources_number(attr):
    field = _field(attr)
    default, low, high, step = V260_FIELDS[attr]
    assert (field.key, field.section, field.type, field.default) == (
        attr, "Data Sources", "number", default)
    assert (field.min, field.max, field.step) == (low, high, step)
    assert field.hot_reloadable is False
    assert field.search_class == "excluded"
    assert field.help.startswith("v260. Restart-only.")


def test_fields_sit_together_right_after_the_statement_timeout():
    attrs = [f.attr for f in config.FIELDS]
    start = attrs.index("MARKETDATA_PG_TIMEOUT_MS") + 1
    assert attrs[start:start + len(V260_FIELDS)] == list(V260_FIELDS)
    assert attrs[start + len(V260_FIELDS)] == "MARKETDATA_LEASE_SECONDS"


@pytest.mark.parametrize("attr", sorted(V260_FIELDS))
def test_default_casts_to_the_documented_int(attr):
    assert config._cast(_field(attr), _field(attr).default) == int(V260_FIELDS[attr][0])


@pytest.mark.parametrize("attr", sorted(V260_FIELDS))
def test_the_module_attribute_is_an_int(attr):
    assert isinstance(getattr(config, attr), int)


def test_pool_wait_is_its_own_key_not_the_statement_timeout():
    assert _field("MARKETDATA_PG_POOL_TIMEOUT_MS").default != _field("MARKETDATA_PG_TIMEOUT_MS").default


@pytest.mark.parametrize("attr", sorted(V260_FIELDS))
def test_env_example_lists_the_key_with_its_default(attr):
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    assert f"\n{attr}={V260_FIELDS[attr][0]}\n" in text

```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/test_config_v260_keys.py`
Expected: FAIL — `StopIteration` in `_field` (no such Field) and the `.env.example` lines are missing.

- [ ] **Step 3: Add the nine Fields to `swingbot/config.py`**

Directly after the `MARKETDATA_PG_TIMEOUT_MS` Field, one Field per table row,
`Field("<attr>", "<attr>", "Data Sources", "<label>", type="number", default="<default>", min=<min>, max=<max>, step=<step>, hot_reloadable=False, help=...)`.
Labels: `"Layer: pool wait (ms)"`, then `"Layer pool: bot size"`, `"Layer pool: bot overflow"`, `"Layer pool: admin size"`, … `"Layer pool: worker overflow"`. Help texts (exact openings, the rest free):

- `MARKETDATA_PG_POOL_TIMEOUT_MS`: `"v260. Restart-only. How long a shared-cache call waits for a free side-pool connection before it fails open; separate from the statement timeout above."`
- each `*_SIZE`: `"v260. Restart-only. Side-pool connections the <role> process keeps open (pool_size)."`
- each `*_OVERFLOW`: `"v260. Restart-only. Extra side-pool connections the <role> process may open under load (max_overflow)."`

with `<role>` one of `bot` / `admin (one gunicorn worker, 16 threads)` /
`refresher` / `spawned scan or quote worker`. Precede the block with the comment
`# v260 B4: side-pool sizes per container role (SWINGBOT_CONTAINER via config.PROCESS_ROLE, v261) -- built once, so restart-only.`

- [ ] **Step 4: Add the keys to `.env.example`**

Directly after `MARKETDATA_PG_TIMEOUT_MS=250`:

```text
# v260: side-pool queue wait and per-role pool sizes. Restart-only: SIGHUP does not resize a live pool.
MARKETDATA_PG_POOL_TIMEOUT_MS=1000
MARKETDATA_PG_POOL_BOT_SIZE=2
MARKETDATA_PG_POOL_BOT_OVERFLOW=3
MARKETDATA_PG_POOL_ADMIN_SIZE=1
MARKETDATA_PG_POOL_ADMIN_OVERFLOW=3
MARKETDATA_PG_POOL_REFRESHER_SIZE=1
MARKETDATA_PG_POOL_REFRESHER_OVERFLOW=1
MARKETDATA_PG_POOL_WORKER_SIZE=1
MARKETDATA_PG_POOL_WORKER_OVERFLOW=1
```

- [ ] **Step 5: Narrow the v171 contiguity pin**

In `tests/test_config_v171_keys.py::test_fields_sit_together_after_the_spot_quote_age`,
build the list without the v260 block so the v171 keys stay pinned in order
around it:

```python
def test_fields_sit_together_after_the_spot_quote_age():
    # v260 inserts the MARKETDATA_PG_POOL_* block after MARKETDATA_PG_TIMEOUT_MS
    attrs = [f.attr for f in config.FIELDS if not f.attr.startswith("MARKETDATA_PG_POOL_")]
    start = attrs.index("SPOT_QUOTE_MAX_AGE_SECONDS") + 1
    assert attrs[start:start + len(V171_FIELDS)] == list(V171_FIELDS)
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/test_config_v260_keys.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/test_config_v171_keys.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py`
Expected: PASS, `0 failed` (every schema key is in `.env.example` and none extra).

- [ ] **Step 7: Commit**

```bash
git add swingbot/config.py .env.example tests/test_config_v260_keys.py tests/test_config_v171_keys.py
git commit -m "feat(v260): restart-only side-pool size and pool-wait config keys"
```

### Task V260-10: Role-sized side pool, own pool timeout, no back-off on pool wait

**Model:** sonnet — a small module change against a fixed contract, but its DB-backed concurrency tests need care with timing and fixtures.

**Files:**
- Modify: `swingbot/core/db/side_engine.py` (module docstring :1-18, `pool_limits` :43-47, `_build` :59-66, `_get` :69-82, `side_connection` docstring :85-102)
- Modify: `tests/db/test_side_engine.py` (rewrite `test_pool_is_one_plus_one_in_the_parent_and_one_in_a_worker` :22-25)
- Create: `tests/db/test_side_engine_roles.py` (suite `storage`)

**Interfaces:**
- Consumes (V260-9): `config.MARKETDATA_PG_POOL_TIMEOUT_MS`, `config.MARKETDATA_PG_POOL_{BOT,ADMIN,REFRESHER,WORKER}_{SIZE,OVERFLOW}`. `config.PROCESS_ROLE` is v261's and may be absent: always `getattr(config, "PROCESS_ROLE", "local")`.
- Produces (index § Contracts, final; V260-11 consumes `role_limits`):
  - `ROLE_KEYS = {"bot": "BOT", "admin": "ADMIN", "refresher": "REFRESHER", "worker": "WORKER"}`
  - `role_limits(role: str) -> tuple[int, int]` — `(config.MARKETDATA_PG_POOL_<KEY>_SIZE, config.MARKETDATA_PG_POOL_<KEY>_OVERFLOW)` as ints; an unknown role (incl. `local`) uses `BOT`.
  - `pool_limits() -> tuple[int, int]` — `role_limits("worker")` when `multiprocessing.parent_process()` is not None, else `role_limits(getattr(config, "PROCESS_ROLE", "local"))`.
  - `_build(url: str, ms: int, size: int, overflow: int, pool_timeout_ms: int) -> Engine` — `pool_timeout=pool_timeout_ms / 1000.0`; `statement_timeout` / `lock_timeout` stay `ms`.
  - `_get()` rebuild signature `(url, ms)` only; `pool_limits()` and `MARKETDATA_PG_POOL_TIMEOUT_MS` are read when the engine is built.
  - `side_connection()`: a pool wait timeout (`sqlalchemy.exc.TimeoutError`) propagates **without** setting `_down_until`.

**Why.** Spec § B4: ten-odd concurrent users share a `(1, 1)` pool whose
250 ms wait fails open, so a cache read is skipped and a budget take passes
unchecked. Each role now sizes its own pool, and a short queue wait
(1000 ms) replaces failing open. This reverses the old "a busy pool fails
open, never queues" comment on purpose; it is safe once V260-14 has moved
every event-loop caller of `side_connection` onto `to_thread` (Parallelisation:
V260-14 must merge before release). Restart-only is enforced in code: the
pool keys are not in `_get`'s signature, so a SIGHUP reload never rebuilds
the live pool (Handoff). Today's `except (OperationalError, InterfaceError)`
around `engine.connect()` already lets `TimeoutError` through without the
30 s back-off; the test pins it so nobody widens that clause later.

- [ ] **Step 1: Write the failing tests**

Create `tests/db/test_side_engine_roles.py`:

```python
"""v260 B4: the side pool is sized per container role, waits on its own
pool timeout, and a pool wait never trips the database-down back-off."""
import multiprocessing
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
import sqlalchemy as sa

from swingbot import config
from swingbot.core.db import side_engine

SIZES = {"BOT": (2, 3), "ADMIN": (1, 3), "REFRESHER": (1, 1), "WORKER": (1, 1)}


@pytest.fixture
def pool_keys(monkeypatch):
    for key, (size, overflow) in SIZES.items():
        monkeypatch.setattr(config, f"MARKETDATA_PG_POOL_{key}_SIZE", size)
        monkeypatch.setattr(config, f"MARKETDATA_PG_POOL_{key}_OVERFLOW", overflow)
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_TIMEOUT_MS", 1000)
    monkeypatch.setattr(multiprocessing, "parent_process", lambda: None)


@pytest.fixture
def side_db(db_committed, db_engine, monkeypatch, pool_keys):
    monkeypatch.setattr(config, "DATABASE_URL", db_engine.url.render_as_string(hide_password=False))
    monkeypatch.setattr(config, "MARKETDATA_PG_TIMEOUT_MS", 250)
    monkeypatch.setattr(config, "PROCESS_ROLE", "bot", raising=False)
    side_engine.reset()
    yield db_committed
    side_engine.reset()


class _FakeEngine:
    def __init__(self, **kw):
        self.kw = kw
        self.disposed = False

    def dispose(self):
        self.disposed = True


@pytest.fixture
def built(monkeypatch, pool_keys):
    """Every create_engine call the side engine makes, without a database."""
    calls = []

    def fake_create_engine(url, **kw):
        calls.append(_FakeEngine(url=url, **kw))
        return calls[-1]
    monkeypatch.setattr(side_engine, "create_engine", fake_create_engine)
    monkeypatch.setattr(config, "DATABASE_URL", "postgresql+psycopg://u:p@127.0.0.1:1/none")
    monkeypatch.setattr(config, "MARKETDATA_PG_TIMEOUT_MS", 250)
    side_engine.reset()
    yield calls
    side_engine.reset()


def test_role_keys_name_the_four_roles():
    assert side_engine.ROLE_KEYS == {"bot": "BOT", "admin": "ADMIN",
                                     "refresher": "REFRESHER", "worker": "WORKER"}


@pytest.mark.parametrize("role,expected", [
    ("bot", (2, 3)), ("admin", (1, 3)), ("refresher", (1, 1)), ("worker", (1, 1)),
    ("local", (2, 3)), ("nonsense", (2, 3)), ("", (2, 3))])
def test_role_limits_reads_the_role_keys_and_sizes_unknown_like_bot(pool_keys, role, expected):
    assert side_engine.role_limits(role) == expected


def test_role_limits_follow_the_config_keys(pool_keys, monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_ADMIN_SIZE", 4)
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_ADMIN_OVERFLOW", 0)
    assert side_engine.role_limits("admin") == (4, 0)


@pytest.mark.parametrize("role,expected", [("bot", (2, 3)), ("admin", (1, 3)), ("refresher", (1, 1))])
def test_pool_limits_follow_the_process_role(pool_keys, monkeypatch, role, expected):
    monkeypatch.setattr(config, "PROCESS_ROLE", role, raising=False)
    assert side_engine.pool_limits() == expected


def test_an_unset_role_sizes_like_bot(pool_keys, monkeypatch):
    monkeypatch.delattr(config, "PROCESS_ROLE", raising=False)
    assert side_engine.pool_limits() == (2, 3)


def test_a_spawned_worker_uses_the_worker_sizes_whatever_the_role(pool_keys, monkeypatch):
    monkeypatch.setattr(config, "PROCESS_ROLE", "admin", raising=False)
    monkeypatch.setattr(multiprocessing, "parent_process", lambda: object())
    assert side_engine.pool_limits() == (1, 1)


@pytest.mark.parametrize("role,size,overflow", [("bot", 2, 3), ("admin", 1, 3), ("refresher", 1, 1)])
def test_each_role_builds_its_engine_with_its_own_sizes(built, monkeypatch, role, size, overflow):
    monkeypatch.setattr(config, "PROCESS_ROLE", role, raising=False)
    side_engine._get()
    assert (built[0].kw["pool_size"], built[0].kw["max_overflow"]) == (size, overflow)


def test_pool_wait_is_its_own_key_and_statements_keep_theirs(built):
    side_engine._get()
    kw = built[0].kw
    assert kw["pool_timeout"] == 1.0
    assert "statement_timeout=250" in kw["connect_args"]["options"]
    assert "lock_timeout=250" in kw["connect_args"]["options"]


def test_pool_keys_are_restart_only(built, monkeypatch):
    first = side_engine._get()
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_BOT_SIZE", 5)
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_TIMEOUT_MS", 3000)
    assert side_engine._get() is first and len(built) == 1


def test_a_new_statement_timeout_still_rebuilds(built, monkeypatch):
    first = side_engine._get()
    monkeypatch.setattr(config, "MARKETDATA_PG_TIMEOUT_MS", 300)
    second = side_engine._get()
    assert second is not first and first.disposed and len(built) == 2


def test_ten_threads_share_the_bot_pool_without_failing_open(side_db):
    def read(_):
        with side_engine.side_connection() as conn:
            return conn.execute(sa.text("select 1 from pg_sleep(0.05)")).scalar_one()

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(read, range(10)))
    assert results == [1] * 10
    assert side_engine._down_until == 0.0


def test_a_pool_wait_timeout_raises_without_the_down_back_off(side_db, monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_BOT_SIZE", 1)
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_BOT_OVERFLOW", 0)
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_TIMEOUT_MS", 100)
    with side_engine.side_connection():
        started = time.monotonic()
        with pytest.raises(sa.exc.TimeoutError):
            with side_engine.side_connection():
                pass
        waited = time.monotonic() - started
    assert 0.08 <= waited < 0.8
    assert side_engine._down_until == 0.0
    with side_engine.side_connection() as conn:
        assert conn.execute(sa.text("select 1")).scalar_one() == 1
```

- [ ] **Step 2: Rewrite the old size pin in `tests/db/test_side_engine.py`**

Replace `test_pool_is_one_plus_one_in_the_parent_and_one_in_a_worker` with:

```python
def test_pool_is_bot_sized_in_a_local_parent_and_worker_sized_in_a_child(monkeypatch):
    for key, (size, overflow) in {"BOT": (2, 3), "WORKER": (1, 1)}.items():
        monkeypatch.setattr(config, f"MARKETDATA_PG_POOL_{key}_SIZE", size)
        monkeypatch.setattr(config, f"MARKETDATA_PG_POOL_{key}_OVERFLOW", overflow)
    monkeypatch.setattr(config, "PROCESS_ROLE", "local", raising=False)
    monkeypatch.setattr(multiprocessing, "parent_process", lambda: None)
    assert side_engine.pool_limits() == (2, 3)
    monkeypatch.setattr(multiprocessing, "parent_process", lambda: object())
    assert side_engine.pool_limits() == (1, 1)
```

- [ ] **Step 3: Sync the local replica, then run the tests to verify they fail**

Run `/replicate-prod-db` first (shared `swing-db` container, port 56789; never
a per-task container; never print its URL).

Run: `python scripts/dev/testrun.py file tests/db/test_side_engine_roles.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.db.side_engine' has no attribute 'ROLE_KEYS'`; no test reports `skipped` with "test database unreachable" (a skip means the DB is not reachable: fix that first).

- [ ] **Step 4: Implement in `swingbot/core/db/side_engine.py`**

1. Add `ROLE_KEYS`, `role_limits` and the new `pool_limits` per Interfaces (the role lookup is `ROLE_KEYS.get(str(role), "BOT")`; read the two attributes with `int(getattr(config, f"MARKETDATA_PG_POOL_{key}_SIZE"))` and `..._OVERFLOW`).
2. `_build(url, ms, size, overflow, pool_timeout_ms)`: `pool_timeout=pool_timeout_ms / 1000.0` with the comment `# v260: a busy pool queues this long (MARKETDATA_PG_POOL_TIMEOUT_MS), then raises sa.exc.TimeoutError`; everything else unchanged.
3. `_get()`: `sig = (url, ms)`; on (re)build call `_build(url, ms, *pool_limits(), int(config.MARKETDATA_PG_POOL_TIMEOUT_MS))`. Docstring: "rebuilt when the URL or the statement timeout changes; pool sizes and the pool wait are restart-only (read at build)".
4. `side_connection()`: code unchanged; add to its docstring: "A pool wait past MARKETDATA_PG_POOL_TIMEOUT_MS raises sqlalchemy.exc.TimeoutError and does not start the down back-off -- the database is up, only busy."
5. Module docstring: replace the "pool timeout equal to the statement timeout (a busy pool fails open, never queues)" sentence and the "Connection budget" paragraph with: per-role sizes from the `MARKETDATA_PG_POOL_*` keys (bot 2+3, admin 1+3, refresher 1+1, spawned workers 1+1 by default; role from `config.PROCESS_ROLE`, unset = bot), a separate pool wait (`MARKETDATA_PG_POOL_TIMEOUT_MS`, 1000 ms) that queues instead of failing open, both restart-only; the bot checks the sum at startup (`check_connection_budget`, V260-11).

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/db/test_side_engine_roles.py`
Expected: PASS, `0 failed`, no DB skips.

Run: `python scripts/dev/testrun.py file tests/db/test_side_engine.py`
Expected: PASS, `0 failed`, no DB skips.

Run: `python scripts/dev/testrun.py file tests/db/test_shared_layer_postgres.py`
Expected: PASS, `0 failed` (the layer's own DB tests over the resized pool).

- [ ] **Step 6: Complexity check**

Run: `python -m radon cc -s -n C swingbot/core/db/side_engine.py`
Expected: no output.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/db/side_engine.py tests/db/test_side_engine.py tests/db/test_side_engine_roles.py
git commit -m "fix(v260): role-sized side pool with its own queue wait; pool wait never backs off"
```

### Task V260-11: Startup connection-budget check (bot role)

**Model:** sonnet — one arithmetic function, one logged check with an injected reader, and a guarded `setup_hook` call; all values pinned.

**Files:**
- Modify: `swingbot/core/db/side_engine.py` (new module logger, constants and two functions after `role_limits` / `pool_limits`)
- Modify: `swingbot/bot_core.py` (`setup_hook` :327-335; two helpers above it)
- Create: `tests/db/test_side_engine_budget.py` (suite `storage`)

**Interfaces:**
- Consumes (V260-10): `side_engine.role_limits(role) -> tuple[int, int]`; `engine._POOL_SIZE` (5), `engine._MAX_OVERFLOW` (5) in `swingbot/core/db/engine.py:22-23`; `engine.get_engine()`; `config.SCAN_WORKERS` (`config.py:1251`).
- Produces (index § Contracts, final):
  - `side_engine.MAIN_POOL_PER_PROCESS = engine._POOL_SIZE + engine._MAX_OVERFLOW` (10).
  - `side_engine.connection_budget(scan_workers: int) -> int` — `3 * MAIN_POOL_PER_PROCESS + sum(role_limits(r)) for r in ("bot", "admin", "refresher") + (scan_workers + 1) * sum(role_limits("worker"))`. With the defaults and `SCAN_WORKERS=1`: `30 + (5 + 4 + 2) + 2 * 2 = 45`.
  - `side_engine.check_connection_budget(show_max_connections: Callable[[], int], *, scan_workers: int) -> bool` — True and one WARNING when `budget > 0.8 * max_connections`; False and one INFO line otherwise (exactly 80 % is quiet); a raising callable is `swallowed(log, "ops.side_engine_budget", exc, ...)` and returns False. Both log lines state the assumption that bot, admin and refresher read the same `.env`.
  - `bot_core._show_max_connections() -> int` — `SHOW max_connections` on the main engine.
  - `bot_core._check_connection_budget() -> None` (async) — role `bot` only (`getattr(config, "PROCESS_ROLE", "local") == "bot"`); `await asyncio.to_thread(side_engine.check_connection_budget, _show_max_connections, scan_workers=int(config.SCAN_WORKERS))`. `setup_hook` awaits it after `views.register_persistent_views(bot)`.

**Why.** Spec § B4: bigger side pools must not quietly push the three
containers past Postgres `max_connections`. The bot role alone sums every
role's configured maxima (all three containers read the same `.env`, an
assumption the log line states), times their process counts, plus the main
engines, and warns above 80 %. Process counts (Handoff): one main engine each
in bot, admin (one gunicorn worker, `deploy/gunicorn.conf.py:20`) and
refresher; `SCAN_WORKERS + 1` spawned workers (one `_run_bounded` child per
scan thread, `fetch.py:219`, plus the trade monitor's quote worker,
`plan_manager.py:2061`). `local` (dev, tests) skips the check: there is no
three-container layout to sum. The `SHOW max_connections` read is injected
so tests never need a real server limit, and it runs on a thread so the
event loop never waits on the database.

- [ ] **Step 1: Write the failing tests**

Create `tests/db/test_side_engine_budget.py`:

```python
"""v260 B4: the bot checks, once at startup, that every role's side pool
plus the main engines fit in 80 % of Postgres max_connections."""
import asyncio
import logging
import threading

import pytest

from swingbot import config
from swingbot.core.db import engine as engine_mod
from swingbot.core.db import side_engine

SIZES = {"BOT": (2, 3), "ADMIN": (1, 3), "REFRESHER": (1, 1), "WORKER": (1, 1)}


@pytest.fixture
def pool_keys(monkeypatch):
    for key, (size, overflow) in SIZES.items():
        monkeypatch.setattr(config, f"MARKETDATA_PG_POOL_{key}_SIZE", size)
        monkeypatch.setattr(config, f"MARKETDATA_PG_POOL_{key}_OVERFLOW", overflow)


def _records(caplog, level):
    return [r for r in caplog.records if r.name == side_engine.log.name and r.levelno == level]


def test_main_pool_per_process_is_the_main_engine_maximum():
    assert side_engine.MAIN_POOL_PER_PROCESS == engine_mod._POOL_SIZE + engine_mod._MAX_OVERFLOW == 10


def test_budget_sums_three_main_engines_three_roles_and_the_workers(pool_keys):
    assert side_engine.connection_budget(1) == 30 + (5 + 4 + 2) + 2 * 2   # 45
    assert side_engine.connection_budget(3) == 49


def test_budget_follows_the_role_keys(pool_keys, monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_ADMIN_OVERFLOW", 5)
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_WORKER_OVERFLOW", 0)
    assert side_engine.connection_budget(1) == 30 + (5 + 6 + 2) + 2 * 1   # 45


def test_over_eighty_percent_warns_once_and_names_the_shared_env(pool_keys, caplog):
    with caplog.at_level(logging.INFO, logger=side_engine.log.name):
        assert side_engine.check_connection_budget(lambda: 50, scan_workers=1) is True
    [warning] = _records(caplog, logging.WARNING)
    text = warning.getMessage()
    assert "45" in text and "50" in text and "same .env" in text


def test_under_eighty_percent_stays_quiet(pool_keys, caplog):
    with caplog.at_level(logging.INFO, logger=side_engine.log.name):
        assert side_engine.check_connection_budget(lambda: 100, scan_workers=1) is False
    assert _records(caplog, logging.WARNING) == []
    [info] = _records(caplog, logging.INFO)
    assert "45" in info.getMessage() and "same .env" in info.getMessage()


def test_exactly_eighty_percent_is_quiet(pool_keys, monkeypatch, caplog):
    monkeypatch.setattr(config, "MARKETDATA_PG_POOL_REFRESHER_OVERFLOW", 2)
    assert side_engine.connection_budget(2) == 48
    with caplog.at_level(logging.INFO, logger=side_engine.log.name):
        assert side_engine.check_connection_budget(lambda: 60, scan_workers=2) is False
    assert _records(caplog, logging.WARNING) == []


def test_a_failing_reader_is_swallowed(pool_keys, caplog):
    def boom():
        raise RuntimeError("database down")
    with caplog.at_level(logging.INFO, logger=side_engine.log.name):
        assert side_engine.check_connection_budget(boom, scan_workers=1) is False
    assert [r.swallowed_tag for r in caplog.records
            if getattr(r, "swallowed_tag", None)] == ["ops.side_engine_budget"]


@pytest.fixture
def hook(monkeypatch):
    from swingbot import bot_core
    from swingbot.commands import views
    monkeypatch.setattr(views, "register_persistent_views", lambda bot: None)
    calls = []

    def record(reader, *, scan_workers):
        calls.append((reader, scan_workers, threading.current_thread() is threading.main_thread()))
        return False
    monkeypatch.setattr(side_engine, "check_connection_budget", record)
    monkeypatch.setattr(config, "SCAN_WORKERS", 3)
    return bot_core, calls


def test_setup_hook_runs_the_check_off_the_loop_in_the_bot_role(hook, monkeypatch):
    bot_core, calls = hook
    monkeypatch.setattr(config, "PROCESS_ROLE", "bot", raising=False)
    asyncio.run(bot_core.bot.setup_hook())
    assert calls == [(bot_core._show_max_connections, 3, False)]


@pytest.mark.parametrize("role", ["local", "admin", "refresher"])
def test_setup_hook_skips_the_check_outside_the_bot_role(hook, monkeypatch, role):
    bot_core, calls = hook
    monkeypatch.setattr(config, "PROCESS_ROLE", role, raising=False)
    asyncio.run(bot_core.bot.setup_hook())
    assert calls == []


def test_setup_hook_skips_the_check_when_no_role_is_defined(hook, monkeypatch):
    bot_core, calls = hook
    monkeypatch.delattr(config, "PROCESS_ROLE", raising=False)
    asyncio.run(bot_core.bot.setup_hook())
    assert calls == []


def test_show_max_connections_reads_the_server_setting(db_engine, monkeypatch):
    from swingbot import bot_core
    monkeypatch.setattr(engine_mod, "get_engine", lambda: db_engine)
    assert bot_core._show_max_connections() >= 1
```

- [ ] **Step 2: Sync the local replica, then run the tests to verify they fail**

Run `/replicate-prod-db` first unless V260-10 already synced it in this
session (shared `swing-db`, port 56789; never print its URL).

Run: `python scripts/dev/testrun.py file tests/db/test_side_engine_budget.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.db.side_engine' has no attribute 'MAIN_POOL_PER_PROCESS'`.

- [ ] **Step 3: Implement the budget in `swingbot/core/db/side_engine.py`**

1. Imports: `import logging`, `from typing import Callable, Iterator`, `from swingbot.core.db import engine as _main_engine` (beside the existing `DatabaseUnavailable` import), `from swingbot.core.infra.swallowed import swallowed`; `log = logging.getLogger(__name__)`.
2. Constants: `MAIN_POOL_PER_PROCESS = _main_engine._POOL_SIZE + _main_engine._MAX_OVERFLOW`, `_BUDGET_SHARE = 0.8`, `_CONTAINER_ROLES = ("bot", "admin", "refresher")`.
3. `connection_budget(scan_workers: int) -> int` per Interfaces.
4. `check_connection_budget(show_max_connections, *, scan_workers) -> bool`: compute the budget; read `max_connections = int(show_max_connections())` inside `try` / `except Exception as exc:` → `swallowed(log, "ops.side_engine_budget", exc, "Postgres connection budget not checked: %s", exc)`, return False; then compare `budget > _BUDGET_SHARE * max_connections`. Log lines (exact wording):

```python
_ASSUMPTION = "assumes bot, admin and refresher read the same .env"
log.warning("Postgres connection budget %d exceeds 80%% of max_connections %d "
            "(main engines + side pools for every role, %d scan workers; %s)",
            budget, max_connections, scan_workers, _ASSUMPTION)
log.info("Postgres connection budget %d within 80%% of max_connections %d (%s)",
         budget, max_connections, _ASSUMPTION)
```

- [ ] **Step 4: Wire it into `swingbot/bot_core.py`**

Above `setup_hook`, add `_show_max_connections() -> int` (lazy `import sqlalchemy as sa` and `from swingbot.core.db.engine import get_engine`; `with get_engine().connect() as conn: return int(conn.execute(sa.text("SHOW max_connections")).scalar_one())`) and `async def _check_connection_budget() -> None` per Interfaces (lazy `from swingbot.core.db import side_engine`). In `setup_hook`, after `views.register_persistent_views(bot)`, `await _check_connection_budget()`; extend its docstring: "v260 B4: the bot role also checks the Postgres connection budget once, off the event loop."

The module-level `get_engine` lookup must stay lazy (inside the function body) so the test's `monkeypatch.setattr(engine_mod, "get_engine", ...)` reaches it.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/db/test_side_engine_budget.py`
Expected: PASS, `0 failed`, no DB skips.

Run: `python scripts/dev/testrun.py file tests/commands/test_views_persistent.py`
Expected: PASS, `0 failed` (its `setup_hook` test runs with no role defined, so the check is skipped).

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS (the new `except Exception` calls `swallowed`; `BASELINE` does not rise).

- [ ] **Step 6: Complexity check**

Run: `python -m radon cc -s -n C swingbot/core/db/side_engine.py swingbot/bot_core.py`
Expected: no line for `connection_budget`, `check_connection_budget`, `_show_max_connections`, `_check_connection_budget` or `setup_hook`.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/db/side_engine.py swingbot/bot_core.py tests/db/test_side_engine_budget.py
git commit -m "feat(v260): bot warns at startup when DB pools exceed 80% of max_connections"
```
