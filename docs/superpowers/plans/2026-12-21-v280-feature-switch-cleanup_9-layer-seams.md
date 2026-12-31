# v280 — Feature-switch cleanup — Part 9: the suite on the shared market-data layer

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v280-feature-switch-cleanup-design.md](../specs/2026-12-21-v280-feature-switch-cleanup-design.md)
**Index:** [2026-12-21-v280-feature-switch-cleanup_0-index.md](2026-12-21-v280-feature-switch-cleanup_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: production runs `MARKETDATA_LAYER=on`, the test suite runs it `off`. So the suite tests code that
parts 10 and 11 delete. V280-34 builds the seam, a layer over a store that keeps nothing, and changes no test's result.
V280-34b turns the layer on for every test. V280-35 and V280-35b do the same for the admin suites: their pages answer
from stored quotes, bars and views, as in production. No file under `swingbot/` changes.

Order: V280-34 → V280-34b → V280-35 → V280-35b. V280-34 needs V280-33 (not V280-33b), V280-27 and part 3's parity files. V280-35
also needs V280-14.

Rules for every task here:

- **A sweep keeps what each test proves.** No expected money, price or count changes unless the task names it. A test
  that goes green because its subject went quiet is a failed task.
- **Never put a test back on `off`** beyond the pins a task lists. Part 11 (V280-40) deletes every pin that is left.
- **Goldens are frozen.** `tests/admin_perf/golden/`, `golden_prod/`, `tests/admin_snapshots/golden/` and the fetch,
  posting and stream goldens are never regenerated. `git status --short` shows none of them.
- **The four parity test files** of part 3 get one marker line in V280-34 and no other edit.
- **Code and lists are of 2026-12-31**, before v281 and parts 1 to 8. Find an anchor by its text; repeat each task's
  `git grep`. A file that is not on a list gets the same rule and is named in the report.
- **Database.** Most of these tests use the shared `swing-db` container. Run `/replicate-prod-db` once per session first
  and one pytest process at a time per checkout. A run that reports many skips had no database: it proves nothing. Never
  create a container, never print a database URL.

The tasks were prototyped on 2026-12-31 on a copy of `main` with V280-27's test pins added by hand. What was run, and
what could not be, is said in each task.

# Phase 19 — The suite runs with the layer on

### Task V280-34: Layer seam: a shared layer over a store that keeps nothing

**Model:** opus — one fixture stands in for the shared store of every test; a wrong seam opens the machine's own database or hides a test's subject.

**Files:**
- Create: `tests/marketdata_passthrough.py`, `tests/marketdata/test_marketdata_passthrough.py`
- Modify: `tests/conftest.py` (new fixture `_marketdata_passthrough`), `pytest.ini`
- Modify (marker): `tests/marketdata/test_fetch_parity.py`, `tests/scanning/test_posting_parity.py`, `tests/commands/test_stream_tape_parity.py`, `tests/admin_perf/test_production_mode_goldens.py`, `tests/db/test_shared_layer_postgres.py`, `tests/marketdata/test_refresh_quote_batch.py`, `tests/marketdata/test_shared_budget.py`, `tests/marketdata/test_yf_backoff.py`, `tests/commands/test_trade_monitor_shared_quote.py`

**Interfaces:**
- Consumes (V280-33): the pin `DAILY_DELTA_FETCH=True`, the `pytestmark` list of `test_fetch_parity.py`. Consumes
  (V262-26b): `_scan_fetches_through_fetch_names`.
- Produces: `tests/marketdata_passthrough.py::install(monkeypatch) -> None`; autouse fixture
  `_marketdata_passthrough(request, monkeypatch)`; marker `real_marketdata_layer`. The root pin stays `"off"`: a test that
  does not switch the layer on itself runs exactly as before.

**How the seam works.** It sits one level below the layer. `layer`, `budget`, `counters`, `tape` and `yf_backoff` run as
in production; only `market_shared_repo` and `side_connection`, the two names each of them opens the store with, are
replaced by a store that keeps nothing. A read finds no row and calls its own `fetch`, so the provider name a test
patches still decides what the test sees. None of the private names part 10 deletes (`_passthrough`, `_store_on`,
`_on`, `_shared`, `_bucket`) is patched. A test that gives a module its own fake repository patches the same two names
later and wins.

- [ ] **Step 1: The gate of this task**

No setting is removed, so the 14 days do not apply.

```bash
grep -n "Release A (V280-30)" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
git log --oneline --grep="V280-33)"
git log --oneline --grep="V280-27"
grep -nE "_scan_fetches_through_fetch_names|_no_daily_delta|MARKETDATA_LAYER" tests/conftest.py
grep -nE "real_fetch_async|real_daily_delta" pytest.ini
ls tests/marketdata/test_fetch_parity.py tests/scanning/test_posting_parity.py tests/commands/test_stream_tape_parity.py tests/admin_perf/test_production_mode_goldens.py
```

Expected: a hit for each, and four files. Something missing: add the `Skipped removals` line
(`V280-34: <what> not merged`) to the index and stop.

**V262-26b was not merged when this was written.** Read its fixture now: it routes the scan's async fetches through
`fetch.get_daily_data_batch` and `fetch.get_current_price_batch`. It must stay independent of this one, that is, not
patch `layer`, `budget`, `counters`, `tape` or `yf_backoff`. If it does, stop and return `BLOCKED` with the lines.

- [ ] **Step 2: The parity nets are green before the edit**

```bash
python scripts/dev/testrun.py file tests/marketdata/test_fetch_parity.py
python scripts/dev/testrun.py file tests/scanning/test_posting_parity.py
python scripts/dev/testrun.py file tests/commands/test_stream_tape_parity.py
python scripts/dev/testrun.py file tests/admin_perf/test_production_mode_goldens.py
```

Expected: `0 failed`, nothing skipped.

- [ ] **Step 3: Write the failing test**

Create `tests/marketdata/test_marketdata_passthrough.py`:

```python
"""v280: tests/marketdata_passthrough.py: the layer runs, its shared store does not."""
import inspect

import pytest

from swingbot import config
from swingbot.core.db import side_engine
from swingbot.core.db.repositories import market_shared
from swingbot.core.marketdata import yf_backoff
from swingbot.core.marketdata.shared import budget, layer, tape
from swingbot.core.marketdata.shared.kinds import PROVIDER_ALPACA, PROVIDER_YF, Asker, DataKind
from tests import marketdata_passthrough


@pytest.fixture(autouse=True)
def _layer_on(monkeypatch):
    """The suite itself still runs off; V280-34b turns it on and deletes this fixture."""
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")


@pytest.fixture
def no_postgres(monkeypatch):
    def refuse():
        raise AssertionError("the side engine was opened")
    monkeypatch.setattr(side_engine, "_get", refuse)


def _get(fetch):
    return layer.get(DataKind.QUOTE, ["AAPL", "SPY"], fetch, asker=Asker.SCAN, provider=PROVIDER_ALPACA)


def test_every_read_calls_the_fetch_with_the_layer_on(no_postgres):
    calls = []

    def fetch(symbols):
        calls.append(sorted(symbols))
        return {"AAPL": {"price": 1.0}, "SPY": None}

    assert config.MARKETDATA_LAYER == "on"
    first, second = _get(fetch), _get(fetch)
    assert calls == [["AAPL", "SPY"]] * 2                       # nothing is shared between two reads
    assert [first["AAPL"].outcome, second["AAPL"].outcome] == ["fetched", "fetched"]
    assert layer.last_cached(DataKind.QUOTE, ["AAPL"]) == {}


def test_leases_tokens_breaker_backoff_and_demand_never_stop_a_call(no_postgres):
    with layer.lease(DataKind.DAILY_BARS, "AAPL", asker=Asker.SCAN) as held:
        assert held is True
    assert budget.take(PROVIDER_YF, Asker.ADMIN_PAGE) is True
    budget.breaker_record(PROVIDER_ALPACA, False)
    assert budget.breaker_allows(PROVIDER_ALPACA) is True
    batch = yf_backoff.partition(["AAPL", "MSFT"])
    yf_backoff.record(batch, [])
    assert yf_backoff.partition(["AAPL", "MSFT"]).fetch == ["AAPL", "MSFT"]
    tape.record_demand(["^RUT"])
    assert tape.demanded_symbols(tape._now()) == list(tape.TAPE_FIXED)


@pytest.mark.real_marketdata_layer
def test_the_marker_keeps_the_real_store():
    assert layer.market_shared_repo is market_shared.market_shared_repo
    assert yf_backoff.side_connection is side_engine.side_connection


def test_the_null_store_answers_the_repositorys_own_calls():
    for name, fake in inspect.getmembers(marketdata_passthrough.NullStore, inspect.isfunction):
        real = getattr(market_shared.MarketSharedRepository, name)
        assert list(inspect.signature(fake).parameters) == list(inspect.signature(real).parameters), name
```

Run: `python scripts/dev/testrun.py file tests/marketdata/test_marketdata_passthrough.py`
Expected: FAIL at import (`cannot import name 'marketdata_passthrough'`).

- [ ] **Step 4: Write the seam, register the marker**

Create `tests/marketdata_passthrough.py`:

```python
"""v280: the shared market-data layer without its Postgres.

Production runs the layer on. A test runs the same code over a store that keeps
nothing: a layer read finds no row and calls its own ``fetch``, every lease is
granted, every budget token too, the breaker stays closed, no symbol is backed
off and nobody asked for a tape symbol. The names a test patches (the provider
functions in ``data``, ``yf_safe``, ``router``) therefore decide what it sees.

``tests/conftest.py`` installs this for every test. A test that gives one of
these modules its own store patches the same names and wins. A test on the real
store carries ``@pytest.mark.real_marketdata_layer``.
"""
from __future__ import annotations

import importlib
from contextlib import nullcontext

#: Every module of the layer that opens the shared store, each by its own name.
STORE_USERS = tuple(f"swingbot.core.marketdata.{name}" for name in (
    "shared.layer", "shared.budget", "shared.counters", "shared.tape", "yf_backoff"))


class NullStore:
    """What the layer calls on ``MarketSharedRepository``, keeping nothing."""

    def read_entries(self, keys, *, conn) -> dict:
        return {}

    def write_entries(self, rows, *, conn) -> None:
        return None

    def try_lease(self, key, holder, seconds, *, kind, symbol, conn) -> bool:
        return True

    def release_lease(self, key, holder, *, conn) -> None:
        return None

    def take_token(self, provider, capacity, per_minute, reserve, *, conn) -> bool:
        return True

    def breaker_state(self, provider, *, conn) -> tuple:
        return 0, None

    def breaker_record(self, provider, ok, failures_to_open, cooldown_s, *, conn) -> None:
        return None

    def add_counts(self, rows, *, conn) -> None:
        return None


def install(monkeypatch) -> None:
    """Point the layer, its budget, counters, tape demand and yfinance backoff at a ``NullStore``."""
    store = NullStore()
    for name in STORE_USERS:
        module = importlib.import_module(name)
        monkeypatch.setattr(module, "market_shared_repo", lambda: store)
        monkeypatch.setattr(module, "side_connection", nullcontext)
```

`pytest.ini`, directly after the `real_daily_delta:` line:

```ini
    real_marketdata_layer: runs the shared market-data layer on its real store (the test database, or the test's own connection); opts out of the autouse `_marketdata_passthrough`
```

`tests/conftest.py`, directly before the fixture `_repin_dotenv_settings`. The pin `MARKETDATA_LAYER="off"` stays.

```python
@pytest.fixture(autouse=True)
def _marketdata_passthrough(request, monkeypatch):
    """v280: the shared layer runs over a store that keeps nothing in every test
    (tests/marketdata_passthrough.py). Tests of the store itself carry
    ``@pytest.mark.real_marketdata_layer`` and bring their own database."""
    if request.node.get_closest_marker("real_marketdata_layer"):
        return
    from tests import marketdata_passthrough
    marketdata_passthrough.install(monkeypatch)
```

Run: `python scripts/dev/testrun.py file tests/marketdata/test_marketdata_passthrough.py`
Expected: `0 failed`.

- [ ] **Step 5: Mark the tests that bring their own store**

These files turn the layer on themselves and give it a store: the test database, or one connection of their own.
Without the marker the null store answers instead, and they fail or prove nothing.

Below the last import, a blank line, then `pytestmark = pytest.mark.real_marketdata_layer`, in the marker
files of the list above, with three exceptions:

| File | Change |
|---|---|
| `tests/marketdata/test_fetch_parity.py` | append `pytest.mark.real_marketdata_layer` to its existing `pytestmark` list |
| `tests/scanning/test_posting_parity.py` | `pytestmark = [pytest.mark.real_requote, pytest.mark.real_marketdata_layer]` |
| `tests/admin_perf/test_production_mode_goldens.py` | also needs `import pytest` after `import os` |

- [ ] **Step 6: Run what turns the layer on by itself**

```bash
for f in tests/marketdata/test_fetch_parity.py tests/scanning/test_posting_parity.py tests/commands/test_stream_tape_parity.py tests/admin_perf/test_production_mode_goldens.py; do python scripts/dev/testrun.py file $f || break; done
for s in market-data market-signals storage planning discord scanning refresher admin admin-core admin-perf admin-snapshots; do python scripts/dev/testrun.py suite $s || break; done
python scripts/dev/testrun.py file tests/dev/test_suites.py
git status --short
```

Expected: `0 failed`; no golden and nothing under `swingbot/` in `git status`.
Measured on a copy of the tree with exactly this task applied, without V280-1..33: `tests/marketdata`, `tests/refresher`,
`tests/commands`, `test_shared_layer_postgres.py`, `test_early_post_scenarios.py`, `test_crawl_delta_path.py`, 16 files of
`tests/admin` that price or convert, and two golden files of `tests/admin_perf`: no failure. The other three parity
files of part 3 did not exist there, and the rest of the suites above was not run in that form.
A failure is a test with a store of its own that this list misses: it gets the marker, and the report names it.

- [ ] **Step 7: Commit**

```bash
git add pytest.ini tests/conftest.py tests/marketdata_passthrough.py tests/marketdata/test_marketdata_passthrough.py tests/marketdata/test_fetch_parity.py tests/scanning/test_posting_parity.py tests/commands/test_stream_tape_parity.py tests/admin_perf/test_production_mode_goldens.py tests/db/test_shared_layer_postgres.py tests/marketdata/test_refresh_quote_batch.py tests/marketdata/test_shared_budget.py tests/marketdata/test_yf_backoff.py tests/commands/test_trade_monitor_shared_quote.py
git -c user.email=caominhgiahuy@gmail.com commit -m "test(v280): the shared market-data layer runs over a store that keeps nothing in the suite (V280-34)"
```

### Task V280-34b: Layer seam: the suite runs with the layer on

**Model:** opus — one line changes the path of every price in the suite; a test that silently lost its subject stays green.

**Files:**
- Modify: `tests/conftest.py` (`_pin_dotenv_settings`, one docstring), `tests/marketdata/test_marketdata_passthrough.py`, `docs/claude/known-traps.md`
- Modify (pin deleted): the ten files of Step 3
- Modify (repaired): `tests/marketdata/test_provider_router.py`, `test_provider_router_robust.py`, `test_current_price_staleness.py`, `test_data.py`, `test_data_alpaca_routing.py`, `test_data_spot.py`; `tests/market/test_events.py`, `tests/market/test_swallowed_tags_oh14.py`, `tests/commands/test_equity_recorder.py`, `tests/commands/test_trade_monitor_task.py`, `tests/scanning/test_log_levels_v111.py`

`tests/admin/conftest.py` and `tests/admin_snapshots/golden_book.py` are in the index's ledger row but need no edit here:
both already pin `"off"` themselves (`admin_app`, `_pin_admin_refresher_off`, `golden_book`), and V280-35 takes that out.

**Interfaces:**
- Consumes (V280-34): `marketdata_passthrough.install`, the autouse fixture `_marketdata_passthrough`, the marker
  `real_marketdata_layer`. Consumes (V280-27): `_pin_admin_refresher_off` pins `MARKETDATA_LAYER`.
- Produces: root pin `"on"`; helper `tests/marketdata/test_provider_router.py::_tokens(monkeypatch, n)`.

**What changes for a test.** A price now takes the layer's path: `router.latest_quotes`, then `data._yf_quote_details`,
then the old single-ticker walk over `yf.Ticker`. A test that fakes `yf.Ticker` only, or `data._yf_batch_prices`, no
longer controls the first answer. On a machine with a network such a test can reach Yahoo and even pass. Step 4 checks it.

The pin and the repairs are one commit: the repairs patch names that only the `"on"` path asks, so they fail before the
flip, and the tests fail after it without them.

- [ ] **Step 1: Turn the pin, and see what breaks**

`git log --oneline --grep="V280-34)"` lists the seam's commit; without it, stop.

In `tests/marketdata/test_marketdata_passthrough.py` delete the fixture `_layer_on`.

Run: `python scripts/dev/testrun.py file tests/marketdata/test_marketdata_passthrough.py`
Expected: FAIL (`assert 'off' == 'on'`).

- [ ] **Step 2: The root pin**

`tests/conftest.py`, in `_pin_dotenv_settings`:

```python
    # As in production; `_marketdata_passthrough` keeps the layer off its Postgres.
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
```

In the docstring of `_no_provider_settings_from_dotenv`, the words `production's` and `=count` go: the sentence reads "with
real Alpaca keys, or another MARKETDATA_LAYER, would" (the setting keeps its double backticks), and `both to the shipped defaults` becomes `both to fixed values`.
A module- or session-scoped fixture runs outside the
new function-scoped fixture: one that asks for a price needs its own `pytest.MonkeyPatch` and `install`. The prototype
found none.

Run: `python scripts/dev/testrun.py file tests/marketdata/test_marketdata_passthrough.py`
Expected: `0 failed`.

- [ ] **Step 3: Unpin, repair**

**Setup pins that only kept the old path**: delete the line `monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")` in
`tests/marketdata/`: `test_daily_delta.py`, `test_daily_delta_guard.py`, `test_daily_delta_parity.py`,
`test_daily_delta_rth_basis.py`, `test_persist_rule.py`, `test_router_ask_hooks.py`, `test_router_call_events.py`,
`test_v267_market_active.py` (fixture `overlay`), `test_yf_safe_call_events.py` (its `config` import goes too); and the
entry `"MARKETDATA_LAYER": "off", ` in `tests/scanning/test_crawl_delta_path.py`.

**Repairs:**

- `test_provider_router.py`: after the class `FakeProvider`

  ```python
  def _tokens(monkeypatch, n):
      """The shared budget grants `n` tokens, then refuses."""
      left = [n]

      def take(provider, asker):
          left[0] -= 1
          return left[0] >= 0
      monkeypatch.setattr(router.budget, "take", take)
  ```

  In `test_bucket_exhausted_is_a_miss` the two `router._bucket` lines become `_tokens(monkeypatch, 0)`; in
  `test_each_batch_takes_a_bucket_token` the line becomes `_tokens(monkeypatch, 2)`.
- `test_provider_router_robust.py`: import `_tokens` with the other helpers; the three `router._bucket.tokens, …` lines
  become, in file order, `_tokens(monkeypatch, 1)`, `_tokens(monkeypatch, 0)`, `_tokens(monkeypatch, 1)`.
- The keyless price-detail test (`test_alpaca_killswitch.py::test_price_detail_unchanged_when_disabled`, moved by V280-21 to
  `test_provider_router.py::test_price_detail_keyless_asks_yfinance_as_before_v106`): before the
  `get_current_price_detail` assertion add
  `monkeypatch.setattr(data_mod, "_yf_quote_details", lambda tickers: {})     # no one-minute batch`.
- `test_current_price_staleness.py`, fixture `_isolated_cache`, last lines:

  ```python
      # The shared quote layer is asked first and has nothing: what is tested is the fallback after it.
      monkeypatch.setattr(data_mod, "_marked_quotes", lambda tickers, **_kw: {})
  ```
- `test_data.py::test_prefetch_prices_batches_once_and_warms_the_single_price_cache`, after the `prefetch_prices` call:

  ```python
      # Neither the layer nor Yahoo answers now: the warmed price is the last one known.
      monkeypatch.setattr(data_mod, "_marked_quotes", lambda tickers, **_kw: {})

      def no_yahoo(_symbol):
          raise RuntimeError("yahoo down")
      monkeypatch.setattr(data_mod.yf, "Ticker", no_yahoo)
  ```
- `test_data_alpaca_routing.py`: imports `from datetime import datetime, timezone` and
  `from swingbot.core.marketdata.shared.kinds import QuoteDetail`; `FakeProvider` gains

  ```python
      def latest_quotes(self, tickers, max_age):
          at = datetime.now(timezone.utc)
          return {t: QuoteDetail(symbol=t, price=p, trade_at=at, bid=None, ask=None,
                                 quote_at=None, source="alpaca-iex")
                  for t, p in self.prices.items() if t in tickers}
  ```

  The assertion on `PriceQuote(190.0, False)` becomes
  `detail = data_mod.get_current_price_detail("AAPL", allow_stale=False)` and
  `assert (detail.price, detail.stale) == (190.0, False) and detail.age_s < 60`. Before the assertion on
  `PriceQuote(55.0, False)`: `monkeypatch.setattr(data_mod, "_yf_quote_details", lambda tickers: {})`.
- `test_data_spot.py::test_batch_price_is_the_spot_quote`: import `QuoteDetail`; the `_yf_batch_prices` patch becomes

  ```python
      monkeypatch.setattr(data_mod, "_yf_quote_details", lambda ts: asked.append(list(ts)) or {
          "AAPL": QuoteDetail(symbol="AAPL", price=190.0, trade_at=datetime.now(timezone.utc),
                              bid=None, ask=None, quote_at=None, source="yfinance")})
  ```
- `tests/market/test_events.py::test_warm_earnings_cache_background_survives_a_failing_ticker`: the two peeks are
  `is events._NOT_CACHED`, with the comment
  `# A failed walk leaves no doc, so the page keeps showing "unknown for now".`
- `tests/commands/test_equity_recorder.py`: import `QuoteDetail`; `_fake_price_batch_aapl_110` becomes

  ```python
  def _quotes_aapl_110(tickers):
      """What the monitor and the plan manager share each tick (v171 D8)."""
      return {"AAPL": QuoteDetail(symbol="AAPL", price=110.0, trade_at=None, bid=None,
                                  ask=None, quote_at=None, source="alpaca-iex")}
  ```

  and `_patch_monitor` patches `"swingbot.core.planning.plan_manager.monitor_quotes"` with it instead of
  `loops.get_current_price_batch`.
- `tests/commands/test_trade_monitor_task.py`: the same: `_fake_price_batch_aapl_100` becomes `_quotes_aapl_100` with
  `price=100.0`, and every `loops.get_current_price_batch` patch becomes a patch of `monitor_quotes`, with
  `_quotes_aapl_100` where the fake returned AAPL at 100 and with the counting lambda, now `lambda tickers: …`, in
  `test_no_open_trades_skips_price_checks_but_still_ticks_the_plan_manager`. These tests stay green without the edit,
  because a worker process asks Yahoo for a real price: that is the trap of this task.
- `tests/scanning/test_log_levels_v111.py`: the two `loops._run_bounded` patches become patches of
  `"swingbot.core.planning.plan_manager.monitor_quotes"`, with the same `boom` and the same counting lambda.

**Tests of the old readers keep running on them.** Nine tests assert what only `off` does. Each gets the pin as its first
line (and a `monkeypatch` argument, a `config` import where missing), with the task that deletes it:

```python
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")     # the old reader; goes with it in V280-36
```

| Test | Goes in |
|---|---|
| `test_events.py`: `test_get_earnings_datetimes_is_cached`, `test_a_second_call_within_the_ttl_does_not_refetch` | V280-36 |
| `test_swallowed_tags_oh14.py`: `test_next_date_counts_per_candidate`, `test_datetimes_counts`, `test_snapshot_counts`, `test_warmup_counts` | V280-36 |
| `test_current_price_staleness.py::test_a_fresh_cached_price_is_served_to_both`; `test_data.py`: `test_get_current_price_batch_reuses_a_short_lived_display_quote`, `test_fresh_only_single_price_uses_a_fresh_display_cache` | V280-37b |

Tests whose name says `off` or `count` set the mode themselves and stay as they are until parts 10 and 11.

`docs/claude/known-traps.md` § Shared market-data layer, one bullet at the end:

```markdown
- **Tests run the layer on, over a store that keeps nothing (v280).** `tests/conftest.py::_marketdata_passthrough` replaces the store, never the layer: a read calls its own `fetch`, leases and tokens are granted. Steer a test's price with `data._yf_quote_details` or a fake provider's `latest_quotes`; a fake `yf.Ticker` alone is asked last, so the test may reach Yahoo and pass. A test of the store carries `@pytest.mark.real_marketdata_layer`; without the marker it passes while testing nothing.
```

- [ ] **Step 4: Run everything, and prove nothing reaches the network**

```bash
for f in tests/marketdata/test_fetch_parity.py tests/scanning/test_posting_parity.py tests/commands/test_stream_tape_parity.py tests/admin_perf/test_production_mode_goldens.py; do python scripts/dev/testrun.py file $f || break; done
for s in market-data market-signals storage planning planning-plans discord discord-alert-delivery infra refresher scanning scanning-early-post scanning-short-shock scanning-intraday analysis-cache analytics analytics-metrics excursion edge config admin admin-core admin-perf admin-snapshots live-api; do python scripts/dev/testrun.py suite $s || break; done
python scripts/dev/testrun.py file tests/dev/test_suites.py
git status --short
```

Expected: `0 failed`; no golden and nothing under `swingbot/` in `git status`.

Then the network. A green run is no proof: a test that lost its fake can get a real price, also from a worker process
where no pytest plugin sees it. A dead proxy stops every HTTP client, children included:

```bash
export HTTPS_PROXY=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 NO_PROXY=localhost,127.0.0.1
for s in market-data market-signals planning planning-plans discord discord-alert-delivery scanning scanning-early-post scanning-short-shock; do python scripts/dev/testrun.py suite $s; done
unset HTTPS_PROXY HTTP_PROXY NO_PROXY
```

Expected: `0 failed`, except these six tests of the short lane, which reach Yahoo's session cookie call and need it
answered. They fail the same way on the tree without this phase, so they are no finding of this task:

- `tests/scanning/test_short_funnel.py::test_a_stranded_open_symbol_is_counted_once_at_candidate` (both cases)
- `tests/scanning/test_short_lane_admission.py`: `test_admitted_mode_still_reaches_the_alert_stage`,
  `test_isolated_candidate_dropped_when_only_broad_is_admitted`, `test_selector_firing_for_a_non_admitted_mode_emits_nothing`
- `tests/scanning/test_short_lane_scan.py::test_extra_pass_scans_bearish_only_and_never_refreshes_the_base_rs_cache`

What the prototype measured, on a tree without V280-1..33:

- Dead proxy, `tests/marketdata tests/market tests/planning tests/commands`: 7,566 tests passed and none failed before the
  run was cut off in its last percent, so there is no closing summary for it.
- Dead proxy, `tests/scanning`: 2,597 passed, 6 failed, the six above. Their three files on the unmodified tree behind the
  same proxy: the same six. With the network open on this phase's tree: none.
- HTTP refused inside the test process only, on 15 more directories (regime, presentation, refresher, tracking, db, infra,
  edge, reports, scripts and others): no failure that names the network. Worker processes were not covered there.
- Four company-name lookups in `tests/commands/test_trades_display.py` try the network here and did not before. They
  pass without an answer.

A failure outside the lists is one of four things: the test needs the marker (its own store through `side_engine`); it
fakes a name the layer path does not ask (patch `_yf_quote_details` or `latest_quotes`); it counts provider calls that
the old in-process cache saved (assert the layer's call, or it is a test of the old reader: pin and name it); or it runs
in a fixture wider than a function. Name every such file in the report.

- [ ] **Step 5: Commit**

```bash
git add docs/claude/known-traps.md tests
git status --short
git -c user.email=caominhgiahuy@gmail.com commit -m "test(v280): the suite runs with the shared market-data layer on (V280-34b)"
```

`git add tests` is allowed only because this task touches many test files: check that `git status` lists no golden, no
`__pycache__` and no file you did not edit.

# Phase 20 — The admin suites read through the door

### Task V280-35: Layer seam: the frozen admin goldens are served from stored values

**Model:** opus — frozen money goldens change the path that serves them; a wrong mask hides a wrong figure.

**Files:**
- Modify: `tests/admin/conftest.py` (`admin_app`, new `market_door`, `stored_codes_follow_the_quote_fake`), `tests/live_api/conftest.py` (`fresh_risk_cache`)
- Modify: `tests/admin_perf/conftest.py`, `tests/admin_perf/golden_book.py`, `tests/admin_perf/test_golden_endpoints.py`, `tests/admin_perf/test_snapshot_goldens.py`, `tests/admin_perf/test_memo_isolation.py`, `tests/admin_perf/test_today_block.py`, `tests/admin_perf/test_budgets.py`, `tests/admin_perf/test_trades_conditional_audit.py`
- Modify: `tests/admin_snapshots/golden_book.py` (new `store_views` only)
- Test: `tests/admin/test_market_door.py` (new)

`tests/admin_market/conftest.py` is in the index's ledger row and needs no edit: it switches the layer on itself and does
not import the new autouse fixture, because its tests prove that a page load asks for no quote currency.

**Interfaces:**
- Consumes (V280-34b): the root pin `"on"`, the marker `real_marketdata_layer`. Consumes (V280-27): `refresher_on()` is
  `config.MARKETDATA_LAYER == "on"`; `layer_quotes`, `overlay` and `shared` patch `refresher_on` to False. Consumes
  (V280-14): `production_mode`, `golden_prod/`.
- Produces: fixture `market_door(prices: dict[str, float], frames: dict[str, DataFrame]) -> None` in
  `tests/admin/conftest.py`; `stored_codes_follow_the_quote_fake(monkeypatch) -> None` and the autouse fixture
  `_stored_codes_follow_the_quote_fake` there; `tests/admin_perf/conftest.py::stored_views` (a callable that stores the
  month again); `tests/admin_perf/golden_book.py::unpinned(name, money) -> list[str]`, `AGE_POINTERS`;
  `tests/admin_snapshots/golden_book.py::store_views(*keys) -> None`.
- `tests/admin/` and the golden book of `tests/admin_snapshots/` still run `"off"` after this task, by their own pins
  (`_pin_admin_refresher_off`, the loop in `golden_book`). V280-35b takes both out.

**What the pages read.** With the layer on, a page takes its price from the shared quote rows, its daily bars from the
files under `market_data/`, its quote currency from the `quote_currencies` table, and Calendar, Analytics and Risk from the
stored view. `market_door` is the first two. The third follows the test's own fake of `fx.quote_currency_code`. The
fourth is built with the refresher's own worker, from the book the test seeded. A test that seeds none of them sees
nulls, as a page does before the refresher's first cycle.

- [ ] **Step 1: The gate, and the goldens before the edit**

```bash
git log --oneline --grep="V280-34b)"
git log --oneline --grep="V280-14"
git log --oneline --grep="V280-27"
grep -n "MARKETDATA_LAYER" tests/admin/conftest.py tests/admin_snapshots/golden_book.py tests/admin_snapshots/test_file_producer_parity.py
grep -o '"net_pnl_amount": [^,}]*' tests/admin_perf/golden_prod/calendar_month.json | sort | uniq -c | head -5
for s in admin-perf admin-snapshots live-api; do python scripts/dev/testrun.py suite $s || break; done
```

Expected: the three commits; a pin in `admin_app`, in `_pin_admin_refresher_off`, in the loop of `golden_book`, and the
assertion in `same_currency`; `0 failed`.

The money line must show numbers, not only `null` (V280-14 stores the quote currencies for that). Only `null`: return
`BLOCKED: golden_prod holds null money`. This task never records a golden.

- [ ] **Step 2: Write the failing test**

Create `tests/admin/test_market_door.py`:

```python
"""v280: the `market_door` fixture is what a page reads: stored quotes and daily files, never a fetch."""
import pandas as pd

from swingbot.core.marketdata.shared.kinds import DataKind


def _bars(*closes):
    idx = pd.bdate_range("2026-01-01", periods=len(closes))
    return pd.DataFrame({"Open": closes, "High": closes, "Low": closes, "Close": closes, "Volume": [1000] * len(closes)},
                        index=idx)


def test_a_seeded_price_is_a_fresh_stored_quote(admin_app, market_door):
    from swingbot.admin import market_values
    market_door({"aapl": 110.0}, {})
    quote = market_values.read_quotes(["AAPL"], enqueue=False)["AAPL"]
    assert (quote.price, quote.source, quote.refreshing) == (110.0, "alpaca-iex", False)
    assert quote.age_s < 60


def test_an_unseeded_symbol_is_one_the_refresher_has_not_reached(admin_app, market_door):
    from swingbot.admin import market_values
    market_door({"AAPL": 110.0}, {})
    quote = market_values.read_quotes(["MSFT"], enqueue=False)["MSFT"]
    assert (quote.price, quote.refreshing) == (None, True)


def test_a_second_call_adds_and_overwrites(admin_app, market_door):
    from swingbot.admin import market_values
    market_door({"AAPL": 110.0, "MSFT": 50.0}, {})
    market_door({"AAPL": 90.0}, {})
    quotes = market_values.read_quotes(["AAPL", "MSFT"], enqueue=False)
    assert [quotes[s].price for s in ("AAPL", "MSFT")] == [90.0, 50.0]


def test_an_index_symbol_is_a_tape_row(admin_app, market_door):
    from swingbot.admin import market_values
    market_door({"^GSPC": 6000.0}, {})
    assert market_values.read_quotes(["^GSPC"], kind=DataKind.INDEX_QUOTE, enqueue=False)["^GSPC"].price == 6000.0
    assert market_values.read_quotes(["^GSPC"], enqueue=False)["^GSPC"].price is None


def test_a_frame_is_the_daily_file_the_pages_read(admin_app, market_door, tmp_path):
    from swingbot.admin import freshness
    market_door({}, {"AAPL": _bars(100.0, 105.0)})
    frame = freshness.page_daily(["AAPL", "MSFT"], read_only=True)
    assert list(frame["AAPL"]["Close"]) == [100.0, 105.0]
    assert frame.get("MSFT") is None
    assert (tmp_path / "market_data").is_dir()                  # under the test's directory, never the checkout's


def test_the_stored_codes_follow_a_faked_quote_currency(monkeypatch):
    from swingbot.core.marketdata import fx
    monkeypatch.setattr(fx, "_quote_codes", {"AAPL": "EUR"})
    assert fx.stored_codes(["aapl"]) == {"AAPL": "EUR"}         # not faked: the refresher's own answer
    monkeypatch.setattr(fx, "quote_currency_code", lambda ticker, **_kw: "USD")
    assert fx.stored_codes(["aapl"]) == {"AAPL": "USD"}
```

Run: `python scripts/dev/testrun.py file tests/admin/test_market_door.py`
Expected: FAIL (`fixture 'market_door' not found`).

- [ ] **Step 3: The door**

`tests/admin/conftest.py`: `import pathlib` after `import json`. In `admin_app` the comment
`# Likewise production's MARKETDATA_LAYER=count …` and the pin below it (V280-27 may have reworded the comment) become

```python
    # Pages read daily bars from market_data/ under the working directory: the
    # checkout's own cache must not leak into a test.
    monkeypatch.chdir(tmp_path)
```

Directly before `_pin_admin_refresher_off`:

```python
@pytest.fixture
def market_door(monkeypatch):
    """What the refresher stored, for a page to read: `market_door(prices, frames)`.

    `prices` ({symbol: price}) become quote rows fetched now; an index symbol gets
    a tape row. `frames` ({symbol: daily DataFrame}) are written to the daily cache
    the pages read, under the test's own directory (`admin_app` makes it the
    working directory). A second call adds to the first; no call is a page whose
    symbols the refresher has not reached."""
    from datetime import timezone

    from swingbot.admin import market_values
    from swingbot.core.marketdata import data_store
    from swingbot.core.marketdata.shared import layer, tape
    from swingbot.core.marketdata.shared.kinds import DataKind, Entry, QuoteDetail

    priced: dict = {}                                    # (kind, SYMBOL) -> price
    rows: dict = {}                                      # (kind, SYMBOL) -> Entry, stamped on first read

    def row(kind, symbol):
        if (kind, symbol) not in rows:
            at = market_values.datetime.now(timezone.utc)          # the pages' own clock, frozen or not
            doc = QuoteDetail(symbol=symbol, price=priced[(kind, symbol)], trade_at=at, bid=None,
                              ask=None, quote_at=None, source="alpaca-iex").to_doc()
            rows[(kind, symbol)] = Entry(doc, at, "alpaca-iex", "ok")
        return rows[(kind, symbol)]

    monkeypatch.setattr(layer, "last_cached", lambda kind, symbols, params="": {
        s: row(kind, s) for s in symbols if (kind, s) in priced})

    def door(prices, frames):
        for symbol, price in prices.items():
            key = (DataKind.INDEX_QUOTE if tape.is_tape_symbol(symbol) else DataKind.QUOTE, symbol.upper())
            priced[key] = price
            rows.pop(key, None)
        folder = pathlib.Path(data_store.DATA_DIR) / data_store.timeframe_name("daily")
        folder.mkdir(parents=True, exist_ok=True)
        for symbol, frame in frames.items():
            frame.to_csv(folder / f"{data_store.safe_symbol(symbol.upper())}.csv")
        data_store.clear_normalized_frame_cache()
    return door


def stored_codes_follow_the_quote_fake(monkeypatch) -> None:
    """A page converts money with the quote currencies the refresher stored. A test that
    fakes `fx.quote_currency_code` means those too, so both answer the same."""
    from swingbot.core.marketdata import fx
    real_stored = fx.stored_codes

    def stored_codes(tickers):
        if fx.quote_currency_code.__module__ == fx.__name__:      # not faked: the stored rows
            return real_stored(tickers)
        keys = (str(t or "").upper().strip() for t in tickers)
        return {key: fx.quote_currency_code(key) for key in keys if key}
    monkeypatch.setattr(fx, "stored_codes", stored_codes)


@pytest.fixture(autouse=True)
def _stored_codes_follow_the_quote_fake(request, monkeypatch):
    if not request.node.get_closest_marker("real_marketdata_layer"):     # those tests store their own codes
        stored_codes_follow_the_quote_fake(monkeypatch)
```

Run: `python scripts/dev/testrun.py file tests/admin/test_market_door.py`
Expected: `0 failed`.

- [ ] **Step 4: `tests/admin_perf/`: a seeded door, stored views, two masks**

`conftest.py`: the import becomes

```python
from tests.admin.conftest import (  # noqa: F401
    _clear_login_limiter, _stored_codes_follow_the_quote_fake, admin_app, auth, client, market_door)
```

`golden_seed` takes `request` as its last argument, imports `admin_snapshot_repo` from
`swingbot.core.db.repositories.admin_snapshots` and `admin_refresh` from `swingbot.core.marketdata.shared`, and has,
directly before its line `set_fx(1.0)`:

```python
    if not request.node.get_closest_marker("real_marketdata_layer"):       # that test stores its own
        request.getfixturevalue("market_door")(gb.PRICES, {})
        admin_snapshot_repo().put(admin_refresh.SNAPSHOT_ANALYTICS, snapshots.build_snapshot([], 10000.0, []),
                                  {}, computed_at=gb.FROZEN_NOW, stale_inputs=False)
```

The analytics document is the one `golden_seed` already writes to `analytics_snapshot.json`; a page now reads the stored
row.

First `tests/admin_snapshots/golden_book.py`, before the fixture `golden_book`:

```python
def store_views(*keys) -> None:
    """What the refresher does: the given views (none: all of them), built and stored by its own worker."""
    from swingbot.core.analytics import admin_snapshots
    from swingbot.refresher import snapshot_job
    keys = list(keys or admin_snapshots.builders())
    landed = snapshot_job.SnapshotWorker(publish=lambda _message: None).run_batch(keys)
    assert sorted(landed) == sorted(keys), f"not stored: {sorted(set(keys) - set(landed))}"
```

It is the refresher's own worker, so a view is stored exactly as in production. Then, in `tests/admin_perf/conftest.py`
directly before `probe_clock`:

```python
@pytest.fixture
def stored_views(golden_seed, frozen_clock):
    """The month the calendar endpoint reads, as the refresher left it on the frozen clock.
    Call it to store the month again after a change to the book."""
    import sqlalchemy as sa

    from swingbot.core.db import engine, schema
    from swingbot.core.marketdata.shared import admin_refresh
    from tests.admin_perf import golden_book as gb
    from tests.admin_snapshots.golden_book import store_views
    key = admin_refresh.calendar_key(gb.MONTH)

    def store():
        with engine.get_engine().begin() as conn:       # a row as old as the new one is never replaced
            conn.execute(sa.delete(schema.admin_snapshots).where(schema.admin_snapshots.c.key == key))
        store_views(key)
    store()
    return store
```

`golden_book.py`: `CLOCK_MODULES` gains, after `"swingbot.admin.dashboard",`,
`"swingbot.admin.market_values",              # v201: the age of a stored quote`. After `VOLATILE_KEYS`:

```python
#: What the stored quote adds to a priced row (v280 V280-35, was a request-time price before).
_DOOR_FIELDS = (
    ("price_kind", "names the source: a live quote or a last close; tests/admin_market/test_trades_market.py"),
    ("price_refreshing", "whether the refresher has the symbol in work; tests/admin_market/test_trades_market.py"),
    ("price_error", "the refresher's last error for the symbol; tests/admin_market/test_trades_market.py"),
    ("price_error_at", "when that error happened; tests/admin_market/test_trades_market.py"))

#: Values that only say how old a stored value is, endpoint -> pointer -> why. A request-time
#: price had no age, so the goldens hold null. Masked on both sides; the price itself is pinned.
AGE_POINTERS: dict[str, dict[str, str]] = {
    **{name: {"/market_meta/as_of": "age of the oldest stored quote behind the page (v280)"}
       for name in ("dashboard", "dashboard_today")},
    **{name: {"/market_meta/as_of": "age of the oldest stored quote behind the page (v280)",
              **{f"/items/{i}/{key}": why for i in rows for key, why in (
                  ("price_as_of", "when the row's stored quote was made (v280)"),
                  ("price_age_s", "the age of the row's stored quote (v280)"))}}
       for name, rows in (("trades", (0, 5, 6)), ("trades_open", (0, 1)))},
}
```

In `ADDED_POINTERS`, the tuple of `"trades"` and that of `"trades_open"` each end in
`("closed_fills", "v255 chart fill markers; tests/admin/test_trades_partial_row.py"),` and then `*_DOOR_FIELDS)},`. After
`without_added`:

```python
def unpinned(name: str, money) -> list[str]:
    """The pointers a golden comparison masks: the money fields and the ages."""
    return [*money, *AGE_POINTERS.get(name, {})]
```

Nothing else joins a mask. The price, the P&L, the progress figures and every money field are compared as before.

Tests: these take `stored_views` directly after `frozen_clock`; every other test needs only `golden_seed`:

| File | Tests |
|---|---|
| `test_golden_endpoints.py` | `test_endpoint_matches_its_frozen_golden`, `test_money_fields_match_the_hand_computed_reference`, `test_money_pointers_are_exactly_the_fx_sensitive_fields` |
| `test_snapshot_goldens.py` | all four: `..._on_the_snapshot`, `..._with_the_listener_down` (V280-25's name; it was `..._with_the_switch_off`), `test_a_warm_request_loads_fewer_stores_than_the_budget`, `test_a_warm_trades_page_loads_no_trades_or_plans` |
| `test_memo_isolation.py` | `test_endpoint_writes_into_no_memoised_record`, `test_all_eight_endpoints_in_one_scope_match_their_goldens`, `test_endpoint_writes_into_no_snapshot_record_across_two_requests` |
| `test_today_block.py` | `test_mode_all_with_the_block_stays_within_the_dashboard_budget` |
| `test_budgets.py` | `test_endpoint_stays_within_its_budget` |

`pointers = list(mr.EXPECTED_MONEY[name])` becomes `pointers = gb.unpinned(name, mr.EXPECTED_MONEY[name])` in
`test_golden_endpoints.py`, `test_snapshot_goldens.py` and `test_memo_isolation.py`. In
`test_money_pointers_are_exactly_the_fx_sensitive_fields` the line `stored_views()` follows
`golden_seed.set_fx(2.0)   # every USDEUR=X close doubled`: the refresher rebuilds the month when a rate moves. The last
assertion of `test_endpoint_matches_its_frozen_golden_on_the_snapshot` becomes

```python
    # calendar_month answers from its stored view and loads no store at all.
    loaded = any(snapshot_on.stored(key) is not None for key in snapshot_on.SNAPSHOT_KEYS)
    assert loaded is (name != "calendar_month")
```

and that of `test_endpoint_writes_into_no_snapshot_record_across_two_requests`

```python
    # calendar_month answers from its stored view and never asks the store snapshot.
    assert snap_states[-2:] == (["off", "off"] if name == "calendar_month" else ["miss", "hit"]), snap_states
```

`test_trades_conditional_audit.py::test_closed_only_query_needs_the_refresher` takes `monkeypatch`, and its first line is

```python
    monkeypatch.setattr("swingbot.core.marketdata.shared.admin_refresh.refresher_on", lambda: False)
```

`test_budgets.py`, the statement counts of three endpoints, measured on this book:

```python
    "trades": (5, 3),
    "trades_open": (5, 3),
    "calendar_month": (3, 2),
```

(the comments behind them stay). The two more on Trades are the door's reads of the refresh marks and of the last errors;
Calendar reads its stored view. The `list_all` numbers do not move, and no other endpoint's count does. In the module
docstring `(statements unchanged); nothing else edits BUDGETS.` becomes `(statements unchanged). V280-35 raised three
statement counts when` / `the pages began to read stored quotes and views; nothing else edits BUDGETS.` A count above
these is a finding: look at what the page read, do not raise the number again.

- [ ] **Step 5: `tests/live_api/`**

Its `/risk` test compares the live heat with the page's on a book that has no stored view. In `conftest.py`
`fresh_risk_cache` takes `monkeypatch` and starts with

```python
    monkeypatch.setattr("swingbot.core.marketdata.shared.admin_refresh.refresher_on", lambda: False)
    monkeypatch.setattr("swingbot.admin.freshness.layer_on", lambda: False)
```

- [ ] **Step 6: Run**

```bash
for s in admin-perf admin-snapshots live-api refresher admin admin-core; do python scripts/dev/testrun.py suite $s || break; done
git status --short
```

Expected: `0 failed`, and no file under a `golden` directory in `git status`.

What the prototype gave, on a tree without V280-1..33 and with in-process HTTP refused:

- This task alone (the pins of Step 1 still in): `tests/admin_snapshots` and the 17 files of `tests/admin` that price, convert
  or read bars, 1,154 passed; the one failure needs a results document the copy did not have.
- `tests/admin_perf` and `tests/live_api`: run with V280-35b's changes as well, none failed after the last two repairs above
  (the analytics document, `snap_states`). The repairs were re-run on `test_memo_isolation.py`, the goldens and the budgets.

A golden that differs in any other field is a finding, not a mask: compare the two values, and if the stored path shows
another price, amount or count, return `BLOCKED` with both.

- [ ] **Step 7: Commit**

```bash
git add tests/admin/conftest.py tests/admin/test_market_door.py tests/live_api/conftest.py tests/admin_perf/conftest.py tests/admin_perf/golden_book.py tests/admin_perf/test_golden_endpoints.py tests/admin_perf/test_snapshot_goldens.py tests/admin_perf/test_memo_isolation.py tests/admin_perf/test_today_block.py tests/admin_perf/test_budgets.py tests/admin_perf/test_trades_conditional_audit.py tests/admin_snapshots/golden_book.py
git -c user.email=caominhgiahuy@gmail.com commit -m "test(v280): the frozen admin goldens are served from stored quotes and views (V280-35)"
```

### Task V280-35b: Layer seam: the admin tests and the snapshot goldens read stored values

**Model:** opus — some 60 tests change what feeds them; one whose patch goes unread stays green and proves nothing.

**Files:**
- Modify: `tests/admin/conftest.py` (`_pin_admin_refresher_off` deleted)
- Modify (converted to the door): `tests/admin/test_api_v1_dashboard.py`, `tests/admin/test_api_v1_trades.py`, `tests/admin/test_api_v1_trade_detail.py`, `tests/admin/test_api_v1_tape.py`, `tests/admin/test_api_v1_watchlist.py`, `tests/admin/test_watchlist_rows.py`
- Modify (kept on the request path): `tests/admin/test_api_v1_risk.py`, `tests/admin/test_risk_of_loss_api.py`
- Modify (built views): `tests/admin_snapshots/golden_book.py`, `tests/admin_snapshots/test_file_producer_parity.py`, `tests/admin_snapshots/test_risk_route.py`
- Modify (comment): `tests/admin_market/conftest.py`
- Modify (fakes take the never-fetch keywords): `tests/admin/test_risk_read_model.py`, `tests/admin/test_trades_golden_rows.py`

**Interfaces:**
- Consumes (V280-35): `market_door(prices, frames)`, `stored_codes_follow_the_quote_fake(monkeypatch)` and its autouse
  fixture, `tests/admin_snapshots/golden_book.py::store_views(*keys)`.
- Produces: no fixture pins the layer in any admin suite. A test that sets `"off"` in its own body tests a branch that
  V280-38 to V280-39 delete, and goes with it. `tests/admin/test_api_v1_trades.py::QUOTE_FIELDS`.

- [ ] **Step 1: Delete the pin, and see what breaks**

`git log --oneline --grep="V280-35)"` lists the door's commit; without it, stop.

Delete `_pin_admin_refresher_off` from `tests/admin/conftest.py`.

Run: `python scripts/dev/testrun.py suite admin` and `python scripts/dev/testrun.py suite admin-core`
Expected: FAIL, in the files listed above. A failure in another file belongs to a neighbour's merge: convert it by the
rules below and name it in the report.

**The rules.** A test of what a page *shows* gets its price or bars from `market_door`. A test of *how the old path
fetched* stays on that path until its task deletes both, with these lines and the id of that task in a comment or
docstring:

```python
    monkeypatch.setattr("swingbot.core.marketdata.shared.admin_refresh.refresher_on", lambda: False)
    monkeypatch.setattr("swingbot.admin.freshness.layer_on", lambda: False)
```

The second line is only needed where the test feeds `data.get_daily_data_batch` or another provider function. A patch of a
provider function that a converted test no longer reads is removed with the conversion.

- [ ] **Step 2: Dashboard and Trades**

`test_api_v1_dashboard.py`: three tests take `market_door` instead of `monkeypatch`; their `import swingbot.admin.dashboard
as dash` and the two `dash` patches go:

| Test | Instead |
|---|---|
| `test_open_side_excludes_weak_ledger_trades` | `market_door({"AAPL": 110.0, "MSFT": 50.0}, {})   # +10% main, -50% weak` |
| `test_open_pnl_amount_sums_shares_times_move` | `market_door({"AAPL": 110.0, "MSFT": 210.0}, {})   # +100 long, -20 short` |
| `test_open_pnl_card_matches_the_positions_table` | `market_door({"AAA": 110.0, "BBB": 110.0, "CCC": 110.0}, {})` |

`test_api_v1_trades.py`: `assert_shape` joins the import from `api_v1_contract`; after `TRADE_ROW`

```python
#: What the stored quote adds to a row that is still open (v201). A held row with a price
#: also names its kind (v248); a closed row carries neither.
QUOTE_FIELDS = {"price_refreshing": bool, "price_error": NULLABLE_STR, "price_error_at": NULLABLE_STR}
```

The fixture `priced` becomes

```python
@pytest.fixture
def priced(market_door):
    """Pin the live price the door serves for every ticker this file seeds."""
    def _at(value):
        tickers = ("AAPL", "MSFT", "NEAR", "FAR", "LIVE", "DEAD")
        market_door({} if value is None else dict.fromkeys(tickers, value), {})
    return _at
```

`_open_pair` seeds `MSFT` unless told otherwise: a door that serves `AAPL` alone leaves `current_price` at None.
In `test_a_pending_plan_appears_with_its_plan_status` the contract becomes `{**TRADE_ROW, **QUOTE_FIELDS}`: a pending row
is open and has no price to name. `test_no_internal_bookkeeping_fields_leak_onto_the_wire`: its `assert_collection` line becomes

```python
    leg, runner = body["items"]
    assert (leg["leg_exit_reason"], runner["leg_exit_reason"]) == ("tp1", None)
    assert_shape(leg, TRADE_ROW, where="banked leg")
    assert_shape(runner, {**TRADE_ROW, **QUOTE_FIELDS, "price_kind": str}, where="runner")
```

Delete `test_current_price_stale_flag_is_true_for_a_fallback_price`: the door serves stored quotes and never a
`fast_info` fallback, and `current_price_stale` of an old quote is pinned in `tests/admin_market/test_market_values.py`.
The test is in neither `tests/.audit-keep.toml` nor the protected inventory (checked 2026-12-31; check again).

`test_api_v1_trade_detail.py`: `QUOTE_FIELDS` joins the import; `test_detail_is_the_list_row_plus_detail` asserts
`assert_shape(body, {**DETAIL_ROW, **QUOTE_FIELDS})`. The legacy row stays `DETAIL_ROW`: it is closed.

- [ ] **Step 3: The tape**

`test_api_v1_tape.py`. The daily files are read with the shape checks of the real cache, so `_frame` writes whole bars:

```python
def _frame(prev_close: float, last_close: float) -> pd.DataFrame:
    """A 2-row daily file -- only `Close` matters to `_tape_change_pct`."""
    idx = pd.bdate_range("2026-01-01", periods=2)
    closes = [prev_close, last_close]
    return pd.DataFrame({"Open": closes, "High": closes, "Low": closes, "Close": closes, "Volume": [1000, 1000]},
                        index=idx)
```

These replace the first three price tests:

```python
def test_tape_prices_only_requested_symbols(logged_in, market_door):
    market_door({"NVDA": 182.4, "AMD": 160.0}, {})
    body = logged_in.get("/api/v1/market/tape?symbols=NVDA").get_json()
    assert [(r["symbol"], r["price"]) for r in body["rows"]] == [("NVDA", 182.4)]


def test_the_tape_reads_its_quotes_in_one_door_call(logged_in, monkeypatch):
    """The regression this whole fix round exists for: N symbols must cost
    ONE read, never N."""
    from swingbot.admin import market_values
    calls = []
    monkeypatch.setattr(market_values, "read_quotes", lambda syms, **kw: calls.append(list(syms)) or {})
    logged_in.get("/api/v1/market/tape?symbols=NVDA,AMD,AAPL")
    assert calls == [["NVDA", "AMD", "AAPL"]]


def test_tape_symbols_are_deduped_uppercased_and_capped(logged_in):
    body = logged_in.get("/api/v1/market/tape?symbols=nvda,NVDA,amd").get_json()
    assert [r["symbol"] for r in body["rows"]] == ["NVDA", "AMD"]
```

In `test_tape_symbol_cap_is_actually_enforced_on_the_response` and `test_tape_unpriced_symbol_still_returns_a_row` the
`patch` of `get_current_price_batch` goes, and the request moves one level out. The docstring of the first ends after
`never actually checking it.` The next six take `market_door`; the call replaces the price `patch`, and every other
`patch` and assertion stays:

| Test | First line |
|---|---|
| `test_tape_change_pct_is_computed_from_the_previous_close` | `market_door({"NVDA": 110.0}, {"NVDA": _frame(prev_close=100.0, last_close=105.0)})` (its `patch` of the daily batch goes too) |
| `test_tape_open_position_outranks_plan` | `market_door({"NVDA": 182.0}, {})` |
| `test_tape_bearish_position_r_multiple_sign_is_correct` | `market_door({"NVDA": 175.0}, {})` |
| `test_tape_plan_only_row_shows_pct_to_entry` | `market_door({"AMD": 190.0}, {})` |
| `test_tape_earnings_context_shown_alone`, `test_tape_no_context_when_nothing_applies` | `market_door({"NVDA": 182.0}, {})` |

`test_concurrent_tape_requests_share_one_download` and `test_flag_off_rows_carry_the_default_proxy_fields` test the
self-fetch that V280-38 deletes: both take `monkeypatch` and start with the `refresher_on` line. The first's `slow_prices`
takes `**_kw`, because the layer names its asker. The second loses
`assert batch.call_args.kwargs == {}`: that is the layer's `"off"` call, and `MARKETDATA_LAYER` is `"on"` here.

- [ ] **Step 4: The watchlist**

`test_watchlist_rows.py`: `bars` is replaced by three fixtures:

```python
@pytest.fixture
def bars(monkeypatch):
    """Canned daily files; the market is shut, so no overlay."""
    store: dict[str, pd.DataFrame] = {}
    monkeypatch.setattr("swingbot.admin.watchlist_rows._cached_daily", lambda t: None)
    monkeypatch.setattr("swingbot.admin.watchlist_rows._disk_frames",
                        lambda tickers: {t: store[t] for t in tickers if t in store})
    monkeypatch.setattr("swingbot.admin.watchlist_rows.is_us_market_active", lambda *a, **k: False)
    return store


@pytest.fixture
def live_quote(monkeypatch):
    """An open market whose door serves `price` for AAPL."""
    from swingbot.admin import market_values

    def serve(price, source="alpaca-iex"):
        monkeypatch.setattr("swingbot.admin.watchlist_rows.is_us_market_active", lambda *a, **k: True)
        quote = market_values.MarketQuote("AAPL", price, "2026-09-14T15:00:00+00:00", 3.0,
                                          False, None, source=source)
        monkeypatch.setattr(market_values, "read_quotes", lambda tickers, **kw: {"AAPL": quote})
    return serve


@pytest.fixture
def request_overlay(bars, monkeypatch):
    """The overlay a page fetched by itself; V280-39 deletes it with its two tests."""
    monkeypatch.setattr("swingbot.core.marketdata.shared.admin_refresh.refresher_on", lambda: False)
    monkeypatch.setattr("swingbot.admin.freshness.layer_on", lambda: False)
    monkeypatch.setattr("swingbot.admin.watchlist_rows.get_daily_data_batch",
                        lambda tickers, period="2y": {t: bars[t] for t in tickers if t in bars})
```

- `test_an_intraday_quote_overrides_the_close_while_the_market_is_open`,
  `test_as_of_names_today_when_the_price_is_the_live_overlay` and
  `test_a_live_price_carries_the_provider_it_came_from` take `live_quote`; the call `live_quote(173.25)` replaces their
  `is_priced_session_active` and `peek_cached_batch_price` patches. The last one calls
  `live_quote(173.25, source="alpaca")` and drops its `router.last_source` patch: the source now travels with the quote.
- `test_a_cold_price_cache_falls_back_to_the_close_without_blocking` and
  `test_a_warm_price_cache_does_not_trigger_another_background_warm` take `request_overlay`, unchanged otherwise.
- `test_an_empty_watchlist_makes_no_batch_call` becomes

  ```python
  def test_an_empty_watchlist_reads_nothing(bars, monkeypatch):
      called = []
      monkeypatch.setattr("swingbot.admin.watchlist_rows._disk_frames",
                          lambda tickers: called.append(tickers) or {})
      assert build_market_rows([]) == {}
      assert called == []
  ```

`test_api_v1_watchlist.py::test_list_shape`: its bars come from `"swingbot.admin.watchlist_rows._disk_frames"`, patched with
a one-argument lambda, and `is_priced_session_active` becomes `is_us_market_active` with `lambda *a, **k: False`. The
contract stays as it is: a shut market shows closes, and the five quote fields of an open one are pinned in
`tests/admin_market/test_tape_watchlist_market.py`.

- [ ] **Step 5: Risk and the row helpers**

`test_api_v1_risk.py` and `test_risk_of_loss_api.py`: the autouse fixture `fresh_risk_cache` takes `monkeypatch` and has,
before its first `risk._invalidate_cache()`, the two lines of Step 1. Some 60 tests feed `get_daily_data_batch` with their
own bars; V280-38b gives them a snapshot (`computed_risk`) and takes both lines out.

`test_risk_read_model.py`: a stored-value read passes `fetch=False` or `refresh=False` to the FX functions, so every fake
of `fx.quote_currency_code` and `fx.fx_rate` takes `**_kw`: `lambda ticker, **_kw: …`, `lambda source, target, on, **_kw: …`,
`lambda *args, **_kw: rate`, `def rate(source, target, on, **_kw):`. `test_trades_golden_rows.py::_same_currency`: the same,
`lambda ticker, **_kw: fx.account_currency_code()`.

- [ ] **Step 6: `tests/admin_snapshots/`: the views are built, not computed on request**

`golden_book.py`: the import becomes

```python
from tests.admin.conftest import (  # noqa: F401
    _clear_login_limiter, admin_app, client, stored_codes_follow_the_quote_fake)
```

In `golden_book`, `stored_codes_follow_the_quote_fake(monkeypatch)` follows `monkeypatch.chdir(tmp_path)`; the loop below it
loses its `("MARKETDATA_LAYER", "off")` entry and keeps the other two; `store_views()` follows `risk._invalidate_cache()`,
before the login. The analytics, calendar and Risk goldens now come out of the views the refresher's worker wrote.

`test_file_producer_parity.py`: `store_views` joins the import from `golden_book`; `from swingbot import config` goes; in
`same_currency` the assertion on `config.MARKETDATA_LAYER == "off"` is deleted, and its line becomes

```python
    store_views()                                              # again: golden_book built them with its own codes
```

The assertion only said which path ran. What the test compares, the file Discord reads against the routes, is unchanged;
without the second `store_views()` the routes would answer with `golden_book`'s mixed currencies.

`test_risk_route.py`: before `test_risk_off_all_account_currency_book_dates_market_meta_by_its_bars`

```python
def _request_path(monkeypatch):
    """The Risk page computed on request; V280-38b deletes the path with its tests."""
    monkeypatch.setattr("swingbot.core.marketdata.shared.admin_refresh.refresher_on", lambda: False)
    monkeypatch.setattr("swingbot.admin.freshness.layer_on", lambda: False)
```

It is the first line of the three `test_risk_off_*` tests. In `test_snapshot_body_matches_the_off_body_and_the_golden` the
`off` request becomes

```python
    with monkeypatch.context() as kill_switch:
        _request_path(kill_switch)
        off = golden_book.client.get("/api/v1/risk").get_json()
```

- [ ] **Step 7: Run, with the network and without it**

```bash
for s in admin admin-core admin-perf admin-snapshots live-api refresher; do python scripts/dev/testrun.py suite $s || break; done
python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py
git grep -n "_pin_admin_refresher_off" -- tests
git grep -nE '"MARKETDATA_LAYER", "(off|count)"' -- tests/admin tests/admin_perf tests/admin_snapshots tests/live_api tests/admin_market
export HTTPS_PROXY=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 NO_PROXY=localhost,127.0.0.1
for s in admin admin-core admin-perf admin-snapshots live-api; do python scripts/dev/testrun.py suite $s; done
unset HTTPS_PROXY HTTP_PROXY NO_PROXY
git status --short
```

Expected: `0 failed`, also behind the dead proxy; the first grep prints only the comment in
`tests/admin_market/conftest.py` (change it to `` `_stored_codes_follow_the_quote_fake` is deliberately NOT imported: a page
load here must ask for no quote currency. ``); the second prints only lines inside tests that parts 10 and 11 name; no
golden in `git status`.

What the prototype gave, on a tree without V280-1..33 and with in-process HTTP refused: `tests/admin` and
`tests/admin_market` 2,906 passed, 11 failed, all 11 on files the copy did not have (`frontend/`, `docs/`, the ledger);
`tests/admin_perf`, `tests/admin_snapshots` and `tests/live_api` 1,131 passed and none failed after two repairs. The dead
proxy above was not run on these suites.

A page load may still *try* Yahoo from its background thread: `warm_earnings_cache_background` did so before this phase,
and with nothing kept between tests more tests now start it. It changes no answer.

- [ ] **Step 8: Commit**

```bash
git add tests/admin tests/admin_market/conftest.py tests/admin_snapshots/golden_book.py tests/admin_snapshots/test_file_producer_parity.py tests/admin_snapshots/test_risk_route.py
git status --short
git -c user.email=caominhgiahuy@gmail.com commit -m "test(v280): the admin tests read stored quotes and bars; no admin fixture pins the layer (V280-35b)"
```
