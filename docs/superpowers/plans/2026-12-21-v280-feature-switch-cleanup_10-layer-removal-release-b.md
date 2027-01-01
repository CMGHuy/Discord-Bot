# v280 — Feature-switch cleanup — Part 10: the layer switch and release B

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v280-feature-switch-cleanup-design.md](../specs/2026-12-21-v280-feature-switch-cleanup-design.md)
**Index:** [2026-12-21-v280-feature-switch-cleanup_0-index.md](2026-12-21-v280-feature-switch-cleanup_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: Group 2 ends. `MARKETDATA_LAYER` loses its `off` and `count` modes from the outside in: the bot's
callers (V280-36), the layer (V280-37, V280-37b), then the admin's request-time fetching (V280-38, V280-38b, V280-39).
The next part file continues: V280-39b, the setting (V280-40), release B (V280-41); the rules below bind it too.
Production runs `on` today, so nothing a user sees changes; what goes away is the way back without an image rollback.

Order: V280-36 → V280-37 → V280-37b → V280-38 → V280-38b → V280-39 → V280-39b → V280-40 → V280-41, strictly. Each commit
leaves `MARKETDATA_LAYER=on` working. While they land, `off` and `count` stop meaning anything one area at a time; no
one runs them.

Rules for every task here:

- **Release A first.** The index's `## Handoff` holds a paragraph `**Release A (V280-30):**` with a first full session
  read back. Without it no task of this part starts.
- **One gate for the whole switch.** Step 1 of V280-36 is the eligibility gate (index § Eligibility gate). Closed gate:
  no edit, V280-36 to V280-40 are all skipped with one line under the index's `### Skipped removals`, only that line is
  committed, and V280-41 releases what is merged:

  ```markdown
  - `MARKETDATA_LAYER` (V280-36..40): check <1|2|3> failed -- <what was found>; earliest <YYYY-MM-DD>.
  ```

- **The parity tests and their goldens run unedited**, the frozen admin goldens included. They are green before the
  first edit and green after the last one. A red one after the edit means the code is wrong; never regenerate.
  `git status --short` shows no golden and no parity test of v280.
- **Code is quoted as of 2026-12-31.** v281, V262-26/26b and parts 1 to 9 land first, so find every anchor by its text.
  When a quoted line differs only by one of their edits, keep their text and take out the switch.
- **The suite already runs `on`.** V280-34b set the root pin to `"on"` and V280-35b took the admin's layer pins out. A
  test that still sets `"off"` or `"count"` does so to test a branch these tasks delete. Pins to `"on"` are harmless and
  stay until V280-40. A test listed here that V280-34b, V280-35 or V280-35b already changed or deleted is done: go on.
- **Neighbours.** v272, v277 and v279 may have merged in between and touch the same admin files. Start V280-38, 38b, 39
  and 39b with the re-check in their Step 1; never edit another worktree.
- **Production's `.env` keeps the key.** No task edits it. The loader ignores a key that is not in the schema (V280-2),
  and an image rollback still finds it.
- **`tests/parity.py` keeps its row** for the switch and the `GUARDS` tuples stay.
- **A deleted test** is looked up in `tests/.audit-keep.toml` and in
  `docs/superpowers/results/2026-12-07-v268-protected-inventory.json`. Only two tests of this part are listed there
  (V280-37b); any other hit means someone protected it since 2026-12-31: remove its row by hand in both files and say so
  in the commit body.
- **`AGENTS.md` never grows** (126 bytes left under its 32,768-byte cap, counted with LF line endings).
- **Database.** Run `/replicate-prod-db` once per session first and one pytest process at a time per checkout. Never
  create a container, never print a database URL.
- **Nothing is pushed** before the partner's answer in V280-41. Any push to `main` deploys.

# Phase 21 — The bot and the layer know one mode

### Task V280-36: The bot's callers stop asking for the layer's mode

**Model:** opus — the stop monitor's price path and the earnings gate; a wrong cut leaves open trades unchecked.

**Files:**
- Modify: `swingbot/core/market/events.py`, `swingbot/core/planning/plan_manager.py` (`_legacy_price_batch`, `monitor_quotes`, `_monitor_quotes_bounded`, `_price_batch_fn`)
- Modify: `swingbot/core/scanning/execution_embeds.py` (`_ticket_earnings`), `swingbot/commands/scanning/loops.py` (`_live_price_batch`, `_legacy_live_price_batch`, `tape_feed`, imports)
- Modify: `tests/market/test_events.py`, `tests/market/test_events_shared_cache.py`, `tests/market/test_swallowed_tags_oh14.py`, `tests/planning/test_monitor_batch_status.py`, `tests/planning/test_plan_manager_shared_quote.py`, `tests/planning/test_monitor_quotes_async.py`, `tests/commands/test_trade_monitor_shared_quote.py`, `tests/commands/test_trade_monitor_liveness.py`, `tests/commands/test_equity_recorder.py`, `tests/commands/test_trade_monitor_task.py`, `tests/scanning/test_log_levels_v111.py`, `tests/commands/test_tape_feed_loop.py`, `tests/presentation/test_order_line.py`

**Interfaces:**
- Consumes (V280-34b): root pin `"on"`. Consumes (V280-34): `tests/marketdata_passthrough.py::install(monkeypatch) -> None`, marker
  `real_marketdata_layer`. Consumes (V280-12b): `tests/commands/test_stream_tape_parity.py` and its golden.
- Produces: `events._count_legacy`, `plan_manager._legacy_price_batch` and `loops._legacy_live_price_batch` are gone.
  `plan_manager.monitor_quotes(tickers) -> dict[str, QuoteDetail]` keeps its signature. No file under
  `swingbot/commands/`, `swingbot/core/planning/`, `swingbot/core/market/` or `swingbot/core/scanning/` reads the switch.

- [ ] **Step 1: The eligibility gate, for V280-36 to V280-40**

```bash
date -u +%F
grep -n "Release A (V280-30)" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
ls docs/superpowers/plans/implemented/2026-10-16-v171-shared-market-data-fetch_0-index.md
grep -n "MARKETDATA_LAYER" docs/superpowers/plans/2026-12-21-v280-feature-switch-cleanup_0-index.md
git log --format="%h %cs %s" --grep="V262-26b"
grep -n "real_marketdata_layer" pytest.ini
for f in get lease; do echo "== $f"; git log -s --since="21 days ago" --format="%h %cs %s" -L ":def $f(:swingbot/core/marketdata/shared/layer.py"; done
git log -s --since="21 days ago" --format="%h %cs %s" -L ":def get_current_price_batch(:swingbot/core/marketdata/data.py"
git log -s --since="21 days ago" --format="%h %cs %s" -L ":def monitor_quotes(:swingbot/core/planning/plan_manager.py"
```

The gate is open when all of these hold:

1. The release A paragraph exists and names a first full session. The v171 plan file is listed under `implemented/`.
2. The read-back table's row for the switch says `on`, with no rollback in the last 14 days, and the read-back is at
   most three days old. Older: repeat V280-1's read-only read-back first.
3. V262-26b's commit is listed **and has been live for 14 days**. Its release is the first line of
   `git log --reverse --format="%h %cs %s" --grep="^release(bot)" <commit>..main`; the deploy time is in the read-back's
   deploy list. V262-26b deletes the scan's sync Alpaca branches, the last large change to the layer's callers.
4. The marker is in `pytest.ini` (V280-34) and V280-35b's commit is on `main`
   (`git log --oneline --grep="V280-35b"`).
5. The newest commit of the loop above that is not a `(v280)` commit has been live for 14 days, by the same lookup.

Earliest expected: second half of January 2027. Closed: write the one line for V280-36 to V280-40, commit it, go to
V280-41.

- [ ] **Step 2: Run the proof before the edit**

```bash
python scripts/dev/testrun.py file tests/commands/test_stream_tape_parity.py
python scripts/dev/testrun.py file tests/planning/test_monitor_batch_status.py
python scripts/dev/testrun.py file tests/market/test_events_shared_cache.py
```

Expected: `0 failed`.

- [ ] **Step 3: Change the tests first**

`tests/market/test_swallowed_tags_oh14.py`: the five tests from `test_next_date_counts_per_candidate` to
`test_warmup_counts` become

```python
@pytest.mark.parametrize("tag", ["earnings.walk_calendar", "earnings.walk_dates"])
def test_a_failed_doc_counts_per_candidate_under_its_walk(tag):
    """v280: one doc per symbol; each of its two Yahoo walks counts its own failures."""
    assert events._fetch_one_doc("AAPL") is None
    assert sw.snapshot()[tag]["count"] == len(candidate_symbols("AAPL"))


def test_a_failed_warm_up_counts_once(monkeypatch):
    monkeypatch.setattr(events, "_earnings_docs", _boom)
    events.warm_earnings_cache_background(["AAPL", "MSFT"]).join(5)
    assert sw.snapshot()["earnings.warmup_thread"]["count"] == 1
```

`tests/market/test_events.py`: delete `test_get_earnings_datetimes_is_cached` and
`test_a_second_call_within_the_ttl_does_not_refetch`, pinned to `"off"` by V280-34b: the layer's window does this now.

`tests/market/test_events_shared_cache.py`: delete `test_off_mode_is_the_legacy_path` and
`test_count_mode_counts_each_legacy_fetch`; `counters` leaves the import. Add

```python
def test_no_mode_reads_yahoo_around_the_layer(on_layer, monkeypatch):
    """v280: every reader takes the shared doc; none has a direct Yahoo path."""
    monkeypatch.setattr(events.yf, "Ticker", lambda s: pytest.fail("direct Yahoo read"))
    assert events.get_next_earnings_date("AAPL") == FUTURE.date()
    assert events.get_next_earnings_datetime("AAPL") == FUTURE
    assert events.get_earnings_datetimes("AAPL") == [PAST, FUTURE]
    assert events.earnings_snapshot("AAPL").query_ok is True
    assert [c["kind"] for c in on_layer] == [DataKind.EARNINGS] * 4
```

`tests/planning/test_monitor_batch_status.py`: `test_monitor_quotes_marks_failed_on_a_failed_batch` loses its
parametrize, the `layer` argument and the pin; its docstring becomes `"""_run_bounded answers None when the worker
failed or timed out."""`. Delete `test_legacy_price_batch_marks_failed_on_none`,
`test_legacy_price_batch_empty_success_is_not_a_failure`, the four `test_legacy_live_price_batch_*` tests and the
section comments that announce them; `(layer on/count)` leaves the comment above the parametrized test.

`tests/planning/test_plan_manager_shared_quote.py`: delete `test_price_batch_fn_off_mode_is_unchanged`. The helper
`_count_mode_monitor` tests flushing, not the mode: rename it `_flushing_monitor` at the definition and both callers and
delete its `"count"` pin.

`tests/planning/test_monitor_quotes_async.py`: delete `test_layer_off_is_the_legacy_branch_untouched`.
`tests/commands/test_trade_monitor_shared_quote.py`: delete `test_count_mode_still_makes_one_call_each_as_today` and
`test_off_mode_keeps_the_legacy_monitor_path`.
`tests/commands/test_tape_feed_loop.py`: delete `test_a_layer_that_is_not_on_does_nothing` (V280-22's name; before it
`test_flag_off_or_layer_not_on_does_nothing`).
`tests/presentation/test_order_line.py`: delete `test_ticket_earnings_never_fetches_outside_the_marketdata_layer` with
its parametrize.

`tests/commands/test_trade_monitor_liveness.py::test_a_failed_bounded_fetch_sets_fetch_failed`: the first and third
patch go; the test starts

```python
def test_a_failed_bounded_fetch_sets_fetch_failed(env, monkeypatch):
    from swingbot.core.scanning import fetch, fetch_async
    monkeypatch.setattr(fetch_async, "async_on", lambda: False)
    monkeypatch.setattr(loops, "_live_price_batch", REAL_LIVE_PRICE_BATCH)
    monkeypatch.setattr(fetch, "_run_bounded", lambda *a, **k: None)
```

`tests/commands/test_trade_monitor_task.py`: `_fake_price_batch_aapl_100` becomes

```python
def _quotes_aapl_100(tickers):
    """What the monitor and the plan manager share each tick (v171 D8)."""
    return {"AAPL": QuoteDetail(symbol="AAPL", price=100.0, trade_at=None, bid=None,
                                ask=None, quote_at=None, source="alpaca-iex")}
```

with `from swingbot.core.marketdata.shared.kinds import QuoteDetail`. The four `monkeypatch.setattr(loops, "get_current_price_batch", …)` lines patch
`"swingbot.core.planning.plan_manager.monitor_quotes"` instead: with `_quotes_aapl_100` where the fake returned AAPL at
100, and with the counting lambda (`lambda tickers: calls.__setitem__("price", calls["price"] + 1) or {}`) in
`test_no_open_trades_skips_price_checks_but_still_ticks_the_plan_manager`.

`tests/commands/test_equity_recorder.py`: the same change; `_fake_price_batch_aapl_110` becomes `_quotes_aapl_110`
with `price=110.0`, and `_patch_monitor` patches `plan_manager.monitor_quotes`.

`tests/scanning/test_log_levels_v111.py`: both `monkeypatch.setattr(loops, "_run_bounded", …)` lines become

```python
    monkeypatch.setattr("swingbot.core.planning.plan_manager.monitor_quotes", boom)
```

and, in the second test,

```python
    monkeypatch.setattr("swingbot.core.planning.plan_manager.monitor_quotes",
                        lambda *args, **kwargs: calls.append(args))
```

Run: `python scripts/dev/testrun.py file tests/market/test_swallowed_tags_oh14.py`
Expected: PASS already (both walks exist today). These tests pin what stays; the red proof is Step 5's grep.

- [ ] **Step 4: Cut the branches**

`swingbot/core/market/events.py`:

```python
def get_next_earnings_date(ticker: str, *, asker: Asker = Asker.BACKGROUND) -> dt.date | None:
    """Returns the next known earnings date for a ticker, or None if unavailable.

    Reads the shared earnings doc (6 h window)."""
    if _never_reports(ticker):
        return None  # funds don't report earnings; never gate or fetch
    return _next_date(_earnings_doc(ticker, asker=asker))
```

`get_next_earnings_datetime`: in the docstring the sentence from ` -- kept independent of` to `shift its behaviour.`
becomes a full stop (both read one doc since v171), the paragraph `Cached in-memory per ticker …` and the `v171:` line
become `Reads the shared earnings doc (6 h window) and primes the peek cache.`; the body becomes

```python
    ticker_key = ticker.upper().strip()
    if _never_reports(ticker_key):
        return None
    return _next_datetime(_earnings_doc(ticker_key, asker=asker))
```

`warm_earnings_cache_background`: the paragraph about the per-ticker pool and the `v171:` line become

```python
    One daemon thread makes one `_earnings_docs` call, which walks the symbols on a
    small pool (`_fetch_earnings_docs`). A sequential walk over 75+ tickers took over a
    minute and starved the frontend's one bounded refresh (`EARNINGS_REFRESH_DELAY_MS`
    in `watchlist.store.ts`): the Earnings calendar rendered near-empty until a reload.
    """
    return _start_warm_thread(lambda: _earnings_docs(tickers, asker=asker))
```

`get_earnings_datetimes` ends, after the `_never_reports` answer, in
`return _datetimes(_earnings_doc(ticker, asker=asker, max_age_s=0.0 if refresh else None))`.

`earnings_snapshot`: first docstring line `"""Typed earnings observation, up to the shared doc's 6 h window old. The
display API above is untouched.`; the body after `observed = …` is

```python
    if _never_reports(ticker):
        return EarningsSnapshot(observed, (), True, "nonreporting_instrument")
    return _snapshot_from_doc(_earnings_doc(ticker, asker=asker), now)
```

Delete `_next_earnings_date_legacy`, `_warm_legacy`, `_fetch_next_earnings_datetime`, `_datetimes_will_fetch`,
`_earnings_datetimes_legacy`, `_snapshot_legacy` and `_count_legacy`. `config`, `counters` and `as_completed` leave the
imports. Both peek caches, their TTL, `peek_cached_*`, `ThreadPoolExecutor` and `yf` stay in use. In the comment above
the TTL, `each call is a live` / `Yahoo round trip with no local-data fallback` describes 2026-08 and stays.

`swingbot/core/planning/plan_manager.py`: delete `_legacy_price_batch`. Its incident record moves to the function that
still needs it:

```python
def _monitor_quotes_bounded(tickers: list, on_fail=None) -> dict:
    """The shared quote batch in a killable worker; also the spot-metal leg of the
    async path. A failure calls `on_fail()`, by default mark_monitor_batch_failed
    (the sync path's global flag).

    Bounded since 2026-09-17: a hung Yahoo call raises nothing and uses no CPU, and
    trade_monitor's 60 s loop does not schedule its next tick until this one returns.
    Two positions (AXON, NBIS) sat open more than an hour past their stop with nothing
    logged. A PROCESS, not a thread: it can be killed, and it cannot race yfinance's
    module global. Quotes are fresh only; a cached print never confirms a level."""
```

(body unchanged) and

```python
def monitor_quotes(tickers: list) -> dict:
    """v171 D8: the one quote fetch trade_monitor and the plan manager share.
    v263: on v262's md_loop when fetch_async.async_on(); process-bounded
    otherwise (_monitor_quotes_bounded)."""
    if not tickers:
        return {}
    from swingbot.core.scanning import fetch_async
    if fetch_async.async_on():
        return _monitor_quotes_async(list(tickers))
    return _monitor_quotes_bounded(list(tickers))
```

```python
def _price_batch_fn(tickers):
    """Fresh-only price map for plan transitions; keeps each price's QuoteDetail."""
    details = monitor_quotes(tickers)
    return QuotePrices({t: q.price for t, q in details.items() if _usable_price(q.price)}, details)
```

`config` is still used there.

`swingbot/core/scanning/execution_embeds.py::_ticket_earnings`: delete `if config.MARKETDATA_LAYER != "on":` /
`return ()`; the docstring becomes

```python
    """v267 § 4: the report times for the order line's earnings warning, from the
    snapshot the scan already warmed. () on a failed or unconfirmed query."""
```

`swingbot/commands/scanning/loops.py`: delete `_legacy_live_price_batch`; then

```python
async def _live_price_batch(tickers: list) -> dict:
    """Fresh-only live prices for the trade monitor, or {} on failure, through
    plan_manager.monitor_quotes: the fetch the plan manager's tick then reuses from
    the shared cache.

    A failure is a WARNING (was DEBUG until v111): while it lasts, no open trade is
    checked against its stop or target."""
    if not tickers:
        return {}
    from swingbot.core.planning import plan_manager
```

(the `try` block below stays as it is). `import functools`, `get_current_price_batch` and `_run_bounded` have no other
use in the file: delete the three imports. `tape_feed`'s condition and docstring become

```python
    """v171 D7: feeds the admin's index tape from one shared copy, once a minute in
    session. Max age is half the period: each tick refetches, and a second process
    ticking at once shares the fetch. v267: overnight only while a plan rests or is
    open."""
    if not _tape_feed_due(dt.datetime.now(dt.timezone.utc)):
        return
```

- [ ] **Step 5: Run the tests and the leftover check**

```bash
for f in tests/commands/test_stream_tape_parity.py tests/market/test_events.py tests/market/test_events_shared_cache.py tests/market/test_events_non_equity.py tests/market/test_events_spot.py tests/market/test_swallowed_tags_oh14.py tests/planning/test_monitor_batch_status.py tests/planning/test_plan_manager_shared_quote.py tests/planning/test_monitor_quotes_async.py tests/commands/test_trade_monitor_shared_quote.py tests/commands/test_trade_monitor_liveness.py tests/commands/test_trade_monitor_task.py tests/commands/test_equity_recorder.py tests/commands/test_tape_feed_loop.py tests/scanning/test_log_levels_v111.py tests/scanning/test_days_to_earnings_stamp.py tests/presentation/test_order_line.py; do python scripts/dev/testrun.py file $f || break; done
python scripts/dev/testrun.py suite market-signals
python scripts/dev/complexity_gate.py
git status --short
git grep -n "MARKETDATA_LAYER" -- swingbot/commands swingbot/core/planning swingbot/core/market swingbot/core/scanning
git grep -nE "_legacy_price_batch|_legacy_live_price_batch|_count_legacy|_fetch_next_earnings_datetime|_earnings_datetimes_legacy|_snapshot_legacy" -- swingbot tests scripts
```

Expected: `0 failed`, the gate passes, no golden and no parity test in `git status`. The last grep prints nothing. The
one before it prints one docstring line of `swingbot/core/scanning/fetch.py::_price_batch_with_sources`,
`(MARKETDATA_LAYER=off).`: the parenthesis goes, so the sentence ends `only when no label was recorded.` If V262-26b
already rewrote it, the grep is empty and `fetch.py` is not in this commit.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/market/events.py swingbot/core/planning/plan_manager.py swingbot/core/scanning/execution_embeds.py swingbot/core/scanning/fetch.py swingbot/commands/scanning/loops.py tests/market/test_events.py tests/market/test_events_shared_cache.py tests/market/test_swallowed_tags_oh14.py tests/planning/test_monitor_batch_status.py tests/planning/test_plan_manager_shared_quote.py tests/planning/test_monitor_quotes_async.py tests/commands/test_trade_monitor_shared_quote.py tests/commands/test_trade_monitor_liveness.py tests/commands/test_equity_recorder.py tests/commands/test_trade_monitor_task.py tests/commands/test_tape_feed_loop.py tests/scanning/test_log_levels_v111.py tests/presentation/test_order_line.py
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): the monitor, earnings and tape loop always use the market-data layer (V280-36)"
```

### Task V280-37: The layer, the budget and the router have one mode

**Model:** opus — the shared provider budget and breaker guard the stop monitor's calls; a wrong cut spends or refuses tokens silently.

**Files:**
- Modify: `swingbot/core/marketdata/shared/layer.py`, `swingbot/core/marketdata/shared/budget.py`, `swingbot/core/marketdata/shared/counters.py`, `swingbot/core/marketdata/shared/tape.py`
- Modify: `swingbot/core/marketdata/providers/router.py`, `swingbot/core/marketdata/yf_safe.py`, `swingbot/core/marketdata/yf_backoff.py`, `swingbot/core/marketdata/async_mode.py`, `swingbot/core/marketdata/data_refresh.py`, `swingbot/core/marketdata/data_store.py`
- Modify: `tests/marketdata_passthrough.py`, `tests/marketdata/test_shared_layer.py`, `tests/marketdata/test_shared_budget.py`, `tests/marketdata/test_shared_counters.py`, `tests/marketdata/test_yf_backoff.py`, `tests/marketdata/test_async_mode.py`, `tests/marketdata/test_router_shared_budget.py`, `tests/marketdata/test_provider_router.py`, `tests/marketdata/test_provider_router_robust.py`, `tests/marketdata/test_refresh_all_batched.py`, `tests/marketdata/test_metadata_layer.py`, `tests/scanning/test_delta_async.py`, `tests/scanning/test_fetch_async.py`, `tests/scanning/test_frames_async.py`, `tests/scanning/test_live_prices_async.py`, `tests/scanning/test_shadow_wiring.py`, `tests/test_config_v280_keys.py`

**Interfaces:**
- Consumes (V280-36): no bot caller tests the mode. Consumes (V280-34): `tests/marketdata_passthrough.py::install`.
- Produces: `layer.get`, `layer.lease`, `layer.last_cached`, `layer.put`, `budget.take`, `budget.breaker_allows`,
  `budget.breaker_record`, `counters.count`, `tape.record_demand`, `tape.demanded_symbols`, `yf_backoff.partition` and
  `yf_backoff.record` keep their signatures and never read the switch. `async_mode.effective_mode() -> str` reads
  `MARKETDATA_ASYNC` only; `reset_warned` is gone. `router._Bucket`, `router._bucket`, `router._shared` are gone. The
  counter store stays.

- [ ] **Step 1: Check the start**

```bash
git log --oneline --grep="V280-36"
grep -nE "_passthrough|_store_on|_shared\b|_on\b|_bucket|_take_token|layer\.config" tests/marketdata_passthrough.py
git grep -nE "reset_warned|router\._bucket|router\._shared|yf_backoff\._store_on|budget\._on|layer\._passthrough|_Bucket" -- tests
```

V280-36's commit is there; else the gate was closed and this task is skipped with it. The second grep decides Step 3's
first item. The third lists every test line that must change; compare it with Step 3 and treat an extra hit the same way.

- [ ] **Step 2: Run the proof before the edit**

```bash
python scripts/dev/testrun.py file tests/marketdata/test_fetch_parity.py
python scripts/dev/testrun.py suite market-data
```

Expected: `0 failed`.

- [ ] **Step 3: Change the tests first**

`tests/marketdata_passthrough.py`: `install` must not patch a name this task deletes. Where Step 1 found one, patch the
public function instead; the effect is the same (no store is touched, every call is allowed):

```python
    monkeypatch.setattr(budget, "take", lambda provider, asker: True)
    monkeypatch.setattr(budget, "breaker_allows", lambda provider: True)
    monkeypatch.setattr(budget, "breaker_record", lambda provider, ok: None)
    monkeypatch.setattr(yf_backoff, "partition",
                        lambda tickers, now=None: yf_backoff.BackoffBatch(list(tickers), [], {}))
    monkeypatch.setattr(yf_backoff, "record", lambda batch, got, now=None: None)
```

Keep the lines whose target survives.

`tests/marketdata/test_async_mode.py`: rename `test_layer_on_passes_the_mode_through` to
`test_a_known_mode_passes_through` and delete its layer pin; delete `test_layer_not_on_refuses_with_one_error`,
`test_off_with_layer_off_logs_nothing` and `test_a_fixed_then_broken_layer_logs_again`; delete the `reset_warned` call
or fixture. `test_unknown_value_is_off` (listed in `.audit-keep.toml`) and `test_mode_is_read_at_call_time` stay. Add

```python
def test_the_mode_depends_on_nothing_but_its_own_setting(monkeypatch):
    """v280: the shared budget is always enforced, so no second switch can refuse a mode."""
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", "ON")
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off", raising=False)
    assert async_mode.effective_mode() == "on"
```

Run: `python scripts/dev/testrun.py file tests/marketdata/test_async_mode.py`
Expected: FAIL on the new test (`'off' == 'on'`). V280-40 deletes its second line with the setting.

Delete the `async_mode.reset_warned()` lines in `tests/scanning/test_delta_async.py`, `test_fetch_async.py`,
`test_frames_async.py`, `test_live_prices_async.py` and `test_shadow_wiring.py` (V262-26 may have deleted the last file),
and an `async_mode` import they alone used. `tests/test_config_v280_keys.py::test_the_async_default_runs_without_an_error`
uses `reset_warned` and `async_mode.log`: rename it `test_the_async_default_is_the_mode_that_runs`, keep its `for` loop and
`assert async_mode.effective_mode() == "on"` (out of the `with`), delete the rest, `caplog` and `import logging`.

`tests/marketdata/test_provider_router.py`: after the `FakeProvider` class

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
`tests/marketdata/test_provider_router_robust.py` imports `_tokens` beside the helpers it already takes from
`test_provider_router`; its three `router._bucket.tokens, router._bucket.refill_per_s = N, 0.0` lines become
`_tokens(monkeypatch, 1)`, `_tokens(monkeypatch, 0)`, `_tokens(monkeypatch, 1)` in file order.

`tests/marketdata/test_router_shared_budget.py`: delete `test_off_and_count_use_the_local_bucket_and_never_the_budget`
and the `_mode` helper with its calls; delete the `router._bucket.tokens = 0.0` line in
`test_on_takes_one_shared_token_at_the_current_asker`; a mention of `off`/`count` leaves the module docstring.

Delete, with nothing in their place:

| File | Test |
|---|---|
| `test_shared_layer.py` | `test_off_mode_is_a_plain_pass_through`, `test_count_mode_fetches_every_time_and_counts` |
| `test_shared_budget.py` | `test_off_and_count_never_touch_the_store` |
| `test_shared_counters.py` | `test_off_mode_counts_nothing` |
| `test_yf_backoff.py` | `test_layer_off_never_touches_the_store` |
| `test_refresh_all_batched.py` | `test_layer_off_keeps_the_per_symbol_path` |
| `test_metadata_layer.py` | `test_off_mode_intraday_takes_no_lease` |

In `test_shared_layer.py::test_lease_for_bar_writers` the last three lines (the off half) go, with the `monkeypatch`
argument if nothing else uses it. The `"count"` pins in the base fixtures of `test_shared_counters.py` and
`test_refresh_all_batched.py` go.

- [ ] **Step 4: One mode in `shared/`**

`shared/layer.py`. Module docstring: ``` ``get`` (mode ``on``) serves``` becomes ``` ``get`` serves```; the sentence
``Mode ``off`` is a plain pass-through; mode ``count`` is the same call plus a count per symbol.`` goes. Then

```python
    unique = list(dict.fromkeys(symbols))
    try:
        return _get_on(call, unique)
    finally:
        counters.flush()
```

`lease`: `if is_spot_metal(symbol):` / `yield True` / `return`. `last_cached`: delete the check and its `return {}`; the
docstring reads `any age per symbol; fail open ``{}``."""`. `put`: `if not values:` / `return`; the docstring ends
`reads find them; best effort like every layer write."""`. Delete `_passthrough` and the heading
`# -- modes off / count ---`; `_count_split` stays, directly under a heading `# -- serving ---`, which also replaces
`# -- mode on ---`. Rename nothing: `_get_on` is patched by no test but is named in tracebacks and docs. `config` stays
(`MARKETDATA_LEASE_SECONDS`).

`shared/budget.py`: delete `_on` and the three checks in `take`, `breaker_allows`, `breaker_record`. The docstring's last
paragraph becomes `Any store error fails open (allow) with a rate-limited warning.`

`shared/counters.py::count`: delete the check and its `return`. `config` has no other use there: delete the import.

`shared/tape.py`: `record_demand` tests `if not wanted:`; `demanded_symbols` loses the check and its `return fixed`.
`config` stays (`TAPE_PROXY_SYMBOLS`).

- [ ] **Step 5: One mode in the providers' callers**

`providers/router.py`: delete the class `_Bucket`, the module global `_bucket = _Bucket()` and `_shared`; then

```python
def _take_token() -> bool:
    """One token of the shared budget for one provider call, at the caller's tier."""
    return budget.take(PROVIDER_ALPACA, current_asker())


def _shared_breaker_allows() -> bool:
    now = time.monotonic()
    stamp = _shared_breaker_memo["stamp"]
    if stamp is not None and now - stamp < _SHARED_BREAKER_MEMO_S:
        return _shared_breaker_memo["allows"]
    allows = budget.breaker_allows(PROVIDER_ALPACA)
    _shared_breaker_memo.update(stamp=now, allows=allows)
    return allows


def _record_verdict(ok: bool, auth: bool = False, reason: str = "") -> None:
    """The local breaker and the shared one."""
    _breaker.record(ok, auth=auth, reason=reason)
    budget.breaker_record(PROVIDER_ALPACA, ok)
    _shared_breaker_memo["stamp"] = None


def reset() -> None:
    global _provider, _provider_key, _breaker, _warn_gate
    _provider, _provider_key = None, None
    _breaker, _warn_gate = _Breaker(), _WarnGate()
```

(the rest of `reset` stays). `_round`'s docstring says `bucket token`: it becomes `budget token`. `_WarnGate`,
`_NotSent` and `_Breaker` stay.

`yf_safe.py`:

```python
def _take_yf_token() -> None:
    """v171 D6: one yfinance token per download at the caller's tier.
    Tiers 1-3 (stops, re-quote, scan) are never denied."""
    from swingbot.core.marketdata.providers.router import current_asker  # lazy: router imports data paths
```

(the three lines below stay). `from swingbot import config` has no other use there: delete it.

`yf_backoff.py`: delete `_store_on`; `partition` tests `if not tickers:`; `record` tests `if not batch.known:`; the
docstring's last sentence becomes `It fails open (a busy or down side pool never stops yfinance); Alpaca is never touched
here.`

`async_mode.py`, whole file. If V262-26 dropped `"shadow"`, keep its tuple and its wording:

```python
"""v262: the effective MARKETDATA_ASYNC mode.

Every async Alpaca request takes a token from the shared Postgres budget first, like
every other provider call. An unknown value reads as `off`. Read at call time, so a
SIGHUP reload applies on the next call.
"""
from __future__ import annotations

from swingbot import config

MODES = ("off", "shadow", "on")


def effective_mode() -> str:
    mode = str(getattr(config, "MARKETDATA_ASYNC", "off")).lower()
    return mode if mode in MODES else "off"
```

`data_refresh.py::_prefetch`: `if force:` / `return {}`; the docstring reads
`"""Batched results for one timeframe; {} on force."""`.

`data_store.py::get_intraday`: delete `if config.MARKETDATA_LAYER == "off":` and its `return _fetch_merge_intraday(…)`.
`config` stays in both files.

- [ ] **Step 6: Run the tests and the leftover check**

```bash
python scripts/dev/testrun.py file tests/marketdata/test_fetch_parity.py
python scripts/dev/testrun.py file tests/commands/test_stream_tape_parity.py
python scripts/dev/testrun.py suite market-data
for f in tests/scanning/test_delta_async.py tests/scanning/test_fetch_async.py tests/scanning/test_frames_async.py tests/scanning/test_live_prices_async.py tests/scanning/test_shadow_wiring.py; do [ -f $f ] && { python scripts/dev/testrun.py file $f || break; }; done
python scripts/dev/testrun.py suite refresher
python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py && python scripts/dev/testrun.py file tests/test_config_v280_keys.py
python scripts/dev/complexity_gate.py
git status --short
git grep -n "MARKETDATA_LAYER" -- swingbot/core/marketdata
git grep -nE "reset_warned|_bucket\b|_Bucket|_store_on|_passthrough\(" -- swingbot tests
```

Expected: `0 failed`; the gate passes; no golden and no parity test in `git status`. The first grep hits only `data.py`
(V280-37b) and `shared/admin_refresh.py` (V280-39b). The second hits nothing under `swingbot/`; in `tests/` only a name
of V280-34's own fixture `_marketdata_passthrough`.

A test outside the market-data suite that turns red here ran the provider code with the budget allowed by the old
`off`/`count` answer. It needs `marketdata_passthrough.install`, which the autouse fixture gives it unless it carries
the marker `real_marketdata_layer`; never a pin.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/marketdata/shared/layer.py swingbot/core/marketdata/shared/budget.py swingbot/core/marketdata/shared/counters.py swingbot/core/marketdata/shared/tape.py swingbot/core/marketdata/providers/router.py swingbot/core/marketdata/yf_safe.py swingbot/core/marketdata/yf_backoff.py swingbot/core/marketdata/async_mode.py swingbot/core/marketdata/data_refresh.py swingbot/core/marketdata/data_store.py tests/marketdata_passthrough.py tests/marketdata tests/scanning/test_delta_async.py tests/scanning/test_fetch_async.py tests/scanning/test_frames_async.py tests/scanning/test_live_prices_async.py tests/scanning/test_shadow_wiring.py tests/test_config_v280_keys.py
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): the market-data layer, budget and breaker are always shared (V280-37)"
```

(Leave `test_shadow_wiring.py` out if the file is gone.)

### Task V280-37b: `data.py` reads prices, names and currencies through the layer only

**Model:** opus — every live price of the bot goes through this file; the contract text and the stale rules must survive the cut.

**Files:**
- Modify: `swingbot/core/marketdata/data.py`
- Modify: `tests/marketdata/test_quote_layer.py`, `tests/marketdata/test_price_batch_sources.py`, `tests/marketdata/test_price_batch_quote_times.py`, `tests/marketdata/test_metadata_layer.py`, `tests/marketdata/test_info_fields_layer.py`, `tests/marketdata/test_ticker_meta_cache_persist.py`, `tests/marketdata/test_data.py`, `tests/marketdata/test_current_price_staleness.py`, `tests/admin_snapshots/test_time_admin_routes.py`
- Modify: `tests/.audit-keep.toml`, `docs/superpowers/results/2026-12-07-v268-protected-inventory.json`

**Interfaces:**
- Consumes (V280-37): `layer.get(kind, symbols, fetch, *, asker, provider, …) -> dict[str, Entry]` with one mode.
- Produces: `get_current_price_batch(tickers, *, allow_stale=True, asker=Asker.SCAN, ask=None, yf_fetch=None) -> dict`
  unchanged; `get_current_price_detail(ticker, *, allow_stale=True, asker=Asker.ADMIN_PAGE) -> PriceQuote | None` and
  `get_current_price(ticker, *, allow_stale=True, asker=Asker.SCAN) -> float | None` lose `ttl_seconds`, which the
  layer path never read and no caller passes. No function of `data.py` reads the switch.

`_yf_batch_prices` looks like part of the old path and **stays**: `scripts/ops/data_sources_check.py` and
`scripts/reports/provider_parity_report.py` call it. `_last_good_batch_price` and `_stale_batch_fallback` stay too: they
are the layer path's last fallback for display callers.

- [ ] **Step 1: Check the start and run the proof**

```bash
git log --oneline --grep="V280-37)"
git grep -nE "ttl_seconds|_price_batch_legacy|_price_detail_legacy|_count_mode_display_hit|_fresh_batch_prices|_BATCH_PRICE_CACHE_TTL|_PRICE_CACHE_TTL_SECONDS|_company_name_legacy|_resolve_currency_code|_count_meta_fetch|_cached_or_alpaca_quote" -- swingbot tests scripts
python scripts/dev/testrun.py file tests/marketdata/test_fetch_parity.py
python scripts/dev/testrun.py file tests/marketdata/test_quote_layer.py
```

Expected: the hits are `data.py`, a comment in `swingbot/admin/tape_cache.py` (deleted in V280-38) and the test files
listed above; `0 failed`. A hit in another product file means a new caller: keep its function and say so in the commit.

- [ ] **Step 2: Change the tests first**

`tests/marketdata/test_quote_layer.py`: delete `test_off_mode_price_batch_is_the_pre_v171_function`,
`test_count_mode_keeps_the_in_process_display_short_circuit`, `test_price_detail_off_mode_is_the_pre_v171_function` and
`test_price_detail_count_mode_cache_hit_never_asks_the_layer`. Delete the `mode` fixture, every `mode("on")` line and the
`mode` argument. `; off mode is pre-v171` leaves the module docstring. Add what the count tests implied about today:

```python
def test_a_display_call_always_asks_the_layer(quotes):
    """v280: the layer's own window is the only short-circuit; a last-good price is a fallback."""
    data._last_good_batch_price["AAPL"] = (190.0, time.monotonic())
    data.get_current_price_batch(["AAPL"])
    assert len(quotes["calls"]) == 1


def test_price_detail_asks_the_layer_with_a_cached_price_in_process(quotes):
    data._price_cache["AAPL"] = (190.0, time.monotonic(), False)
    data.get_current_price_detail("AAPL")
    assert len(quotes["calls"]) == 1
```

Two of the deleted tests are protected as parity evidence for the off mode, which no longer exists. Delete their rows by
hand in `tests/.audit-keep.toml` (two lines, next to each other) and in the protected map of
`docs/superpowers/results/2026-12-07-v268-protected-inventory.json` (two lines). `generated` and `marker_count` record
2026-12-07 and stay; a `[renamed]` entry would claim a successor that does not exist.

`tests/marketdata/test_price_batch_sources.py`: delete `test_count_mode_display_short_circuit_is_cache` and
`test_off_mode_records_nothing`. `tests/marketdata/test_price_batch_quote_times.py`: delete
`test_off_mode_records_no_times`. `tests/marketdata/test_metadata_layer.py`: delete
`test_off_mode_keeps_the_legacy_slow_path` and `test_count_mode_counts_each_metadata_fetch`; `counters` leaves the import
if nothing else uses it. `tests/marketdata/test_info_fields_layer.py`: delete `test_off_mode_fetches_directly`.

`tests/marketdata/test_ticker_meta_cache_persist.py`: the parametrized currency test describes the lookup production
runs, which stops at the first candidate that answers:

```python
@pytest.mark.parametrize("candidates, fast_infos, expected", [
    (["X"], [RuntimeError("yf down")], None),                                 # the only candidate fails
    (["X", "X.AS"], [RuntimeError("yf down"), {"currency": "eur"}], "EUR"),  # a failure moves on to the next
    (["X", "X.AS"], [{"currency": ""}, {"currency": "usd"}], None),          # an answer without a code ends the walk
    (["X"], [{}], None),                                                      # no currency at all
])
def test_currency_lookup_moves_past_failures_and_stops_at_the_first_answer(
        monkeypatch, candidates, fast_infos, expected):
    monkeypatch.setattr(data, "candidate_symbols", lambda t: list(candidates))
    monkeypatch.setattr(data.yf_safe, "_take_yf_token", lambda: None)
    queue = list(fast_infos)

    def fake_ticker(symbol):
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(info={}, fast_info=item)
    monkeypatch.setattr(data.yf, "Ticker", fake_ticker)
    assert (data._meta_for("X") or {}).get("currency") == expected
```

`tests/marketdata/test_data.py`: in the ZZFB1 test, `Move past the display-cache TTL but remain` becomes `Move on a
little but remain` and the expression becomes `data_mod.time.monotonic() + 16`. Delete
`test_get_current_price_batch_reuses_a_short_lived_display_quote`, `test_fresh_only_single_price_uses_a_fresh_display_cache`
and `test_current_price_staleness.py::test_a_fresh_cached_price_is_served_to_both` (the layer's window does this now;
`test_shared_layer.py` pins it).

Run: `python scripts/dev/testrun.py file tests/marketdata/test_quote_layer.py`
Expected: PASS already under the root pin `on`. The red proof is Step 4's grep.

- [ ] **Step 3: Cut `data.py`**

`get_current_price_batch` takes over the contract text of `_price_batch_legacy`:

```python
def get_current_price_batch(tickers: list, *, allow_stale: bool = True,
                            asker: Asker = Asker.SCAN, ask=None, yf_fetch=None) -> dict:
    """{ticker: price} for many tickers in one read of the shared layer at `asker`.

    A ticker absent from the result falls back to today's daily close in the caller.
    No candidate_symbols() aliasing (see get_daily_data_batch).

    ``allow_stale=False`` is for trading decisions: fresh quotes only, no last-known-good
    fallback, because an old quote must never confirm a stop/target fill or a debounce
    transition. Display callers keep the resilient default.

    Deliberately NOT wrapped in with_retry, unlike get_daily_data_batch (tried 2026-09-14,
    reverted the same day): /api/v1/watchlist/tickers must answer in under a second even
    for a ticker nothing has cached. A missed ticker gets its own last known-good price
    instead; one failed batch used to blank every ticker of the tape.

    v260: this call's per-ticker labels are read back with price_batch_sources().
    v262: ask / yf_fetch swap the Alpaca and yfinance calls; price_batch_quote_times()
    reads back each served quote's time."""
    try:
        return _price_batch_layer(tickers, allow_stale=allow_stale, asker=asker,
                                  **_hook_kwargs(ask, yf_fetch))
    finally:
        _close_batch_labels()
```

`_price_batch_layer`: delete the six lines from `current = _count_mode_display_hit(tickers, now, allow_stale)` to
`return current`.

Delete `_count_mode_display_hit`, `_price_batch_legacy`, `_fresh_batch_prices`, `_BATCH_PRICE_CACHE_TTL_SECONDS` with its
three comment lines, `_company_name_legacy`, `_resolve_currency_code`, `_count_meta_fetch`, `_cached_or_alpaca_quote` and
`_price_detail_legacy`. Then

```python
def _provider_company_name(key: str) -> tuple:
    meta = _ticker_meta(key)
    return meta.get("name"), bool(meta)


def _provider_currency_code(key: str) -> tuple:
    meta = _ticker_meta(key)
    return meta.get("currency"), bool(meta)
```

`get_current_price_detail(ticker, *, allow_stale=True, asker=Asker.ADMIN_PAGE)`: the body is
`return _price_detail_layer(ticker, allow_stale, asker)`. In its docstring `Primary source: …`, `Fallback: …`,
`Cached in-memory per ticker for …` and the `v171:` lines become

```text
    The shared quote layer answers first, at `asker`, with as_of/age_s stamped. When it has
    nothing for the ticker: 1-minute history with prepost=True, then fast_info
    (`_detail_from_yfinance`), then the last known price.
```

`_price_detail_layer(ticker, allow_stale, asker)`: delete the `count` test and its `return`.
`get_current_price(ticker, *, allow_stale=True, asker=Asker.SCAN)` calls
`get_current_price_detail(ticker, allow_stale=allow_stale, asker=asker)`. `_PRICE_CACHE_TTL_SECONDS` has no reader left:
delete it with the comment that explains it, not the comment about the third `stale` element of `_price_cache`.

Docstrings: `price_batch_sources`: `for a layer answer it did not fetch or the count-mode short-circuit,` / ``  `stale`
for the last-good fallback. {} after an off-mode call or in a`` becomes ``for a layer answer it did not fetch, `stale`
for the last-good fallback. {} in a``. `price_batch_quote_times`: `None for a last-good (stale) answer: unknown age, which callers treat as stale.
{} in a thread that never priced.`
`_yf_batch_prices`: `get_current_price_batch's yfinance path (pre-v106, unchanged): one` becomes
`The plain yfinance price batch, for the provider check scripts: one`. `_detail_from_yfinance`: `-- moved verbatim from
get_current_price_detail` goes. `PriceQuote`: `` `None` before v171 and on the off path`` becomes `` `None` when the
yfinance fallback answered``.

Imports: `from swingbot import config` and `counters` have no other use in the file; delete both. One test reaches
`config` through this module: in `tests/admin_snapshots/test_time_admin_routes.py`, `monkeypatch.setattr(data.config, …)`
becomes `monkeypatch.setattr(config, …)` with `from swingbot import config` at its top. `is_alpaca_eligible` and `candidate_symbols` stay in use.

- [ ] **Step 4: Run the tests and the leftover check**

```bash
python scripts/dev/testrun.py file tests/marketdata/test_fetch_parity.py
python scripts/dev/testrun.py file tests/commands/test_stream_tape_parity.py
python scripts/dev/testrun.py suite market-data
python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py
python scripts/dev/testrun.py file tests/commands/test_trade_monitor_shared_quote.py
python scripts/dev/testrun.py file tests/admin/test_api_v1_watchlist.py
python scripts/dev/testrun.py file tests/admin_snapshots/test_time_admin_routes.py
python scripts/dev/testrun.py changed
python scripts/dev/complexity_gate.py
git status --short
git grep -n "MARKETDATA_LAYER" -- swingbot/core/marketdata scripts/ops scripts/reports
git grep -nE "_price_batch_legacy|_price_detail_legacy|_count_mode_display_hit|_fresh_batch_prices|_company_name_legacy|_resolve_currency_code|_count_meta_fetch|_cached_or_alpaca_quote|_price_cache_ttl|ttl_seconds" -- swingbot tests scripts
```

Expected: `0 failed`, the gate passes, no golden and no parity test in `git status`. The first grep hits only
`shared/admin_refresh.py`; the second nothing. If `changed` widens to the full suite, stop it and run
`suite discord` and `suite admin` instead: CI runs the full suite.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/marketdata/data.py tests/marketdata tests/admin_snapshots/test_time_admin_routes.py tests/.audit-keep.toml docs/superpowers/results/2026-12-07-v268-protected-inventory.json
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): prices, names and currencies come from the shared layer only (V280-37b)"
```

# Phase 22 — The admin has no request-time fetching

### Task V280-38: The tape, the stored views and the money helpers read stored values only

**Model:** opus — seven request paths lose their second branch; a kept fetch would bring back the page loads v201 to v204 removed.

**Files:**
- Modify: `swingbot/admin/api_v1/analytics.py`, `swingbot/admin/api_v1/benchmark.py`, `swingbot/core/analytics/benchmark_view.py`, `swingbot/admin/api_v1/market.py`, `swingbot/admin/api_v1/market_updates.py`, `swingbot/admin/api_v1/money.py`
- Delete: `swingbot/admin/tape_cache.py`, `tests/admin/test_tape_cache.py`
- Modify: `swingbot/config.py`, `.env.example` (`TAPE_STALE_FALLBACK_S`), `frontend/src/app/api/models.ts` (one comment), `docs/deploy/DEPLOY_HETZNER.md`
- Modify: `tests/analytics/test_benchmark_response.py`, `tests/analytics/test_benchmark_view.py`, `tests/admin/test_api_v1_tape.py`, `tests/admin/test_api_v1_tape_shock.py`, `tests/admin_market/test_market_updates.py`, `tests/admin_market/test_page_loads_never_fetch.py`, `tests/admin_perf/test_calendar_day_conditional_audit.py`, `tests/marketdata/test_fx_persisted.py`, `tests/test_config_v171_keys.py`, `tests/test_config_v280_keys.py`

**Interfaces:**
- Consumes (V280-35): fixture `market_door(prices, frames) -> None`. Consumes (V280-35b): no admin fixture pins the layer.
- Produces: `market._tape_quotes(symbols) -> tuple[dict, dict, dict]` is the door read; `tape_cache` is gone.
  `benchmark_view.benchmarks_status(bars) -> tuple[str, date | None]`; `BenchmarkInputs` has no `refresher_on` field.
  `TAPE_STALE_FALLBACK_S` is no setting any more and joins `tests/test_config_v280_keys.py::REMOVED`.

Two files are outside the index's ledger row: `core/analytics/benchmark_view.py` carries the flag as a field, and
`TAPE_STALE_FALLBACK_S` loses its only reader here, so it would stay on the Settings page doing nothing.

- [ ] **Step 1: Check the start and the neighbours**

```bash
git log --oneline --grep="V280-37b"
git log --oneline --grep="V280-35b"
grep -c "_pin_admin_refresher_off" tests/admin/conftest.py
git log --oneline --grep="(v272)\|(v277)\|(v279)\|V272-\|V277-\|V279-" -- swingbot/admin swingbot/core/analytics | head
git grep -nE "refresher_on|layer_on|TAPE_STALE_FALLBACK_S|tape_cache" -- swingbot frontend/src scripts
```

Both commits are listed and the count is `0`. If a neighbour merged, compare the last grep with this task and V280-38b,
V280-39, V280-39b: a call in a file none of them names is cut here in the same way (keep the `True` branch) and named in
the commit body.

- [ ] **Step 2: Run the proof before the edit**

```bash
python scripts/dev/testrun.py suite admin-snapshots
python scripts/dev/testrun.py suite admin-perf
```

Expected: `0 failed`. The frozen admin goldens are in these two suites.

- [ ] **Step 3: Change the tests first**

`tests/test_config_v280_keys.py`: `"TAPE_STALE_FALLBACK_S"` joins `REMOVED`. `tests/test_config_v171_keys.py`: its row
goes.

`tests/analytics/test_benchmark_response.py`: `_inputs` loses the `refresher_on` parameter and argument, so does
`_inputs` in `test_benchmark_view.py`. The status tests become

```python
def test_benchmark_status_is_empty_without_bars_and_ok_with_them():
    empty = _body(_inputs(bars=[]))
    assert (empty["benchmarks_status"], empty["benchmarks_last_session"]) == ("empty", None)
    assert empty["stats"]["SPY"]["total_pct"] == {"value": None, "n": 0, "reason": None}
    ok = _body(_inputs())
    assert (ok["benchmarks_status"], ok["benchmarks_last_session"]) == ("ok", THU.isoformat())
    behind = [b for b in _bars() if b["session"] != THU]
    late = _body(_inputs(bars=behind))                      # the refresher catches up in one cycle
    assert (late["benchmarks_status"], late["benchmarks_last_session"]) == ("ok", SESS[-2].isoformat())


def test_provisional_only_benchmark_status_keeps_no_final_session():
    assert bv.benchmarks_status([_bar('SPY', FRI, 0.01, False)]) == ('ok', None)
    assert bv.benchmarks_status([_bar('SPY', THU, 0.01)]) == ('ok', None)


def test_the_last_session_waits_for_every_index():
    bars = [b for b in _bars(fri=False) if not (b['symbol'] == 'QQQ' and b['session'] == THU)]
    assert bv.benchmarks_status(bars) == ('ok', SESS[-2])
```

in place of `test_benchmark_status_empty_stale_ok`, `test_provisional_only_benchmark_status_keeps_no_final_session` and
`test_status_requires_each_index_to_reach_the_latest_closed_session`. Delete
`test_last_closed_session_uses_the_official_half_day_close`: its function goes. The three lookahead tests of this file
are protected and stay untouched.

`tests/admin_market/test_market_updates.py`: delete `test_heartbeat_not_stalled_when_the_refresher_is_off` and
`test_health_reports_off_when_the_flag_is_off`.

`tests/marketdata/test_fx_persisted.py::test_money_wrapper_passes_fetch_from_the_kill_switch` and
`tests/admin_perf/test_calendar_day_conditional_audit.py::test_the_day_converts_with_a_fetch_flag_that_follows_the_refresher`
become one test, in the first file:

```python
def test_the_money_wrapper_never_fetches(monkeypatch):
    from swingbot.admin.api_v1 import money
    seen = []
    monkeypatch.setattr(fx_convert, "to_account_currency",
                        lambda rows, *, account=None, fetch=True: seen.append(fetch) or rows)
    monkeypatch.setattr(fx_convert, "convert_amount",
                        lambda amount, ticker, on, *, account=None, fetch=True: seen.append(fetch) or (amount, False))
    money.to_account_currency([])
    money.convert_amount(10.0, "AAPL", date(2026, 10, 28))
    assert seen == [False, False]
```

`tests/admin/test_api_v1_tape.py`: delete the `shared` fixture, `_entry`, `_tape_row`, the five tests that take
`shared` or test its flag (from `test_shared_tape_rows_carry_the_proxy_label_and_age` to
`test_flag_off_rows_carry_the_default_proxy_fields`), `test_the_self_fetch_runs_once_at_admin_page` and
`test_concurrent_tape_requests_share_one_download`: they test the single-flight cache and the self-fetch. In the
autouse fixture here and in `test_api_v1_tape_shock.py` the two `tape_cache` lines go. V280-35b has done part of
this. The remaining tape tests seed prices with `market_door`; one that still patches
`data.get_current_price_batch` to give the tape a price did so for the deleted branch:

```python
def test_tape_prices_only_requested_symbols(logged_in, market_door):
    market_door({"NVDA": 182.4, "AMD": 160.0}, {})
    body = logged_in.get("/api/v1/market/tape?symbols=NVDA").get_json()
    assert [(r["symbol"], r["price"]) for r in body["rows"]] == [("NVDA", 182.4)]
```

`test_tape_prices_are_one_batched_call_not_one_per_symbol` asserts on the deleted batch: it becomes

```python
def test_the_tape_reads_its_quotes_in_one_door_call(logged_in, monkeypatch):
    from swingbot.admin import market_values
    calls = []
    monkeypatch.setattr(market_values, "read_quotes", lambda syms, **kw: calls.append(list(syms)) or {})
    logged_in.get("/api/v1/market/tape?symbols=NVDA,AMD,AAPL")
    assert calls == [["NVDA", "AMD", "AAPL"]]
```

Proxy label, age and never-fetch behaviour of the kept path are pinned in
`tests/admin_market/test_tape_watchlist_market.py`. Delete `tests/admin/test_tape_cache.py`.

`tests/admin_market/test_page_loads_never_fetch.py`: the two `("swingbot.admin.tape_cache", …)` rows of `FORBIDDEN` go.
The list is patched with a raising `setattr`, so a row for a deleted name breaks every test of the file.

Run: `python scripts/dev/testrun.py file tests/analytics/test_benchmark_response.py`
Expected: FAIL (`BenchmarkInputs.__init__() missing … 'refresher_on'`).

- [ ] **Step 4: Cut the branches**

`api_v1/analytics.py::_stored_view`: the condition becomes
`if key is None or route not in admin_snapshots.SNAPSHOT_ROUTES:`; the docstring says `Both None when the view has no key
or the route is not snapshotted;`. In `default_view_body`'s docstring `(which never fetches` / `while the refresher is
on)` becomes `(which never fetches)`. `admin_refresh` leaves the imports if this was its last use (`git grep -n
admin_refresh swingbot/admin/api_v1/analytics.py`).

`core/analytics/benchmark_view.py`: the field `refresher_on: bool` goes from `BenchmarkInputs`; `last_closed_session`
goes; `benchmarks_status` becomes

```python
def benchmarks_status(bars: list[dict]) -> tuple[str, date | None]:
    """('empty' | 'ok', the newest session every index has a final bar for)."""
    if not bars:
        return 'empty', None
    latest = {symbol: max((bar['session'] for bar in bars
                           if bar['symbol'] == symbol and bar['final']), default=None)
              for symbol in BENCHMARK_SYMBOLS}
    return 'ok', (min(latest.values()) if all(latest.values()) else None)
```

and its call `status, last = benchmarks_status(inputs.bars)`. Imports only `last_closed_session` used go (`session_close`,
`US_MARKET_TZ`, `Sequence`: check each). `api_v1/benchmark.py`: `refresher_on=…` and the `admin_refresh` import go. The
frontend keeps its `'stale'` case: removing it is a visible-text change for no gain, and an older image can still send
it.

`api_v1/market.py`: delete `_SELF_FETCH_LOCK`, `_tape_shared`, `_tape_quotes_direct`, `_tape_extras`, `_needs_refresh`,
`_shared_tape_quotes`, `_run_tape_self_fetch`, `_tape_self_fetch` and the old `_tape_quotes`. Rename `_door_tape_quotes`
to `_tape_quotes`, with the docstring `"""v201: every tape price from the cache through the never-fetch door."""`.
`import threading` goes. `_NO_EXTRAS`, `_door_extras`, `_disk_frames` and `_tape_change_pct` stay; in the docstring of
the last one the paragraph about `get_daily_data_batch` becomes ```frames` is the `{symbol: DataFrame}` dict
`_tape_quotes` read off disk once, never a per-symbol fetch from here.``

Delete `swingbot/admin/tape_cache.py` (`git rm`); `market.py` was its only importer.

`api_v1/market_updates.py`: `stalled = admin_refresh.heartbeat_stalled(beat_at, cadence, now)`; `refresher_health` loses
its `if not admin_refresh.refresher_on():` and the `off` answer.

`api_v1/money.py`: both calls pass `fetch=False`; the `admin_refresh` import goes; the docstring's last sentence becomes
``` `swingbot.core.marketdata.fx_convert` holds the conversion (v201); this wrapper never fetches: the refresher keeps the
rates.```

`frontend/src/app/api/models.ts`, the comment on `is_proxy`: any clause that names a server setting goes; the field is
always sent.

- [ ] **Step 5: Remove `TAPE_STALE_FALLBACK_S`**

Delete its `Field(…)` in `swingbot/config.py` and its line in `.env.example`. In `docs/deploy/DEPLOY_HETZNER.md`
§ Settings removed by v280 one row:

```markdown
| `TAPE_STALE_FALLBACK_S` | its value (`180` unless changed) | V280-38 |
```

Same file, found by text: `With the refresher off, benchmark writes stop and the tab says "Benchmarks not updating".` and
`With `ADMIN_REFRESHER=off` the tab says "Benchmarks not updating -- refresher is off"; nothing else is needed.`
(V280-27's wording may name the layer) are deleted.

- [ ] **Step 6: Run the tests and the leftover check**

```bash
for f in tests/analytics/test_benchmark_response.py tests/analytics/test_benchmark_view.py tests/marketdata/test_fx_persisted.py tests/test_config_v171_keys.py tests/test_config_v280_keys.py tests/infra/test_config_flags.py tests/infra/test_env_example_sync.py tests/dev/test_audit_inventory.py; do python scripts/dev/testrun.py file $f || break; done
python scripts/dev/testrun.py suite admin
python scripts/dev/testrun.py suite refresher
python scripts/dev/testrun.py suite admin-snapshots
python scripts/dev/testrun.py suite admin-perf
cd frontend && npx tsc --noEmit -p tsconfig.app.json; cd ..
python scripts/dev/complexity_gate.py
git status --short
git grep -nE "tape_cache|TAPE_STALE_FALLBACK_S|_tape_self_fetch|last_closed_session|_door_tape_quotes" -- . ':!docs/superpowers'
git grep -nE "refresher_on|layer_on" -- swingbot/admin/api_v1
```

Expected: `0 failed`; `tsc` prints nothing; no golden in `git status`. The first grep hits the runbook row and
`tests/test_config_v280_keys.py`; the second only `risk.py` and `trades.py` (V280-38b).

- [ ] **Step 7: Commit**

```bash
git add swingbot/admin/api_v1/analytics.py swingbot/admin/api_v1/benchmark.py swingbot/core/analytics/benchmark_view.py swingbot/admin/api_v1/market.py swingbot/admin/api_v1/market_updates.py swingbot/admin/api_v1/money.py swingbot/admin/tape_cache.py swingbot/config.py .env.example frontend/src/app/api/models.ts docs/deploy/DEPLOY_HETZNER.md tests/analytics/test_benchmark_response.py tests/analytics/test_benchmark_view.py tests/admin/test_api_v1_tape.py tests/admin/test_api_v1_tape_shock.py tests/admin/test_tape_cache.py tests/admin_market/test_market_updates.py tests/admin_market/test_page_loads_never_fetch.py tests/admin_perf/test_calendar_day_conditional_audit.py tests/marketdata/test_fx_persisted.py tests/test_config_v171_keys.py tests/test_config_v280_keys.py
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): the admin tape, stored views and money helpers never fetch; TAPE_STALE_FALLBACK_S removed (V280-38)"
```

### Task V280-38b: Risk and Trades answer from the snapshot and the door only

**Model:** opus — the Risk page's money figures and the kill-switch route; a test-side fixture replaces the request compute under some 60 tests.

**Files:**
- Modify: `swingbot/admin/api_v1/risk.py`, `swingbot/admin/api_v1/trades.py`
- Modify: `tests/admin/conftest.py`, `tests/admin/test_api_v1_risk.py`, `tests/admin/test_risk_of_loss_api.py`, `tests/live_api/conftest.py`, `tests/admin_perf/test_fx_day.py`, `tests/admin_snapshots/test_risk_payload.py`, `tests/admin_snapshots/test_risk_route.py`, `tests/admin/test_admin_layer_readers.py`
- Modify: `tests/admin/test_admin_freshness.py`, `tests/admin/test_api_quote_fields.py`, `tests/admin/test_api_v1_trades.py`, `tests/admin_market/test_trades_market.py`, `tests/admin_perf/conftest.py`, `tests/admin_perf/test_trades_conditional_audit.py`, `tests/admin_perf/test_memo_isolation.py`

**Interfaces:**
- Consumes (V280-38): `money.to_account_currency` never fetches. Consumes (V280-35): `market_door(prices, frames)`.
- Produces: fixture `computed_risk` in `tests/admin/conftest.py`, a `dict[str, DataFrame]` of daily bars; with it
  `GET /risk` serves a snapshot built from the test's own book on every read. `risk._invalidate_cache() -> None` stays
  (it clears the last known kill-switch observation; nine test files call it). No file under
  `swingbot/admin/api_v1/` calls `refresher_on()` or `layer_on()`.

The numbers do not move: the refresher builds the snapshot with the same `risk_payload` functions the request path
calls, and production serves the snapshot today. The writer ran the conversion of `test_api_v1_risk.py` below against
the code of 2026-12-31 with the refresher forced on: 2 tests of the file did not survive it, both listed.

- [ ] **Step 1: Check the start and the neighbours**

```bash
git log --oneline --grep="V280-38)"
git log --oneline --grep="V272-\|V277-\|V279-" -- swingbot/admin/api_v1/risk.py swingbot/admin/api_v1/trades.py swingbot/core/analytics/risk_payload.py | head
git grep -nE "refresher_on|layer_on" -- swingbot/admin/api_v1
git grep -nE "risk\._(risk_bars|risk_metrics|risk_metrics_and_correlation|distribution_metrics|closed_metrics|closed_history|max_drawdown_amount|DISTRIBUTION_KEYS|cached|cache)\b|layer_quotes|_attach_layer_prices" -- tests | cut -d: -f1 | sort | uniq -c
```

The third command prints only `risk.py` and `trades.py`. A test file in the last list that is not named above came with
a neighbour: convert it by the same rules.

- [ ] **Step 2: Give the risk tests a snapshot**

`tests/admin/conftest.py`: delete the fixture `layer_quotes`; add

```python
@pytest.fixture
def computed_risk(monkeypatch):
    """GET /risk served from a snapshot of the test's own book, built on every read.

    Returns the daily bars it reads, `{ticker: DataFrame}`; a ticker without one is
    missing, like a symbol with no daily file."""
    from swingbot.admin import market_values
    from swingbot.core.analytics import admin_snapshots
    from swingbot.core.marketdata import daily_readonly, fx, fx_convert
    from swingbot.core.marketdata.shared import admin_refresh
    frames: dict = {}

    def read_cached_daily(tickers, *, period="2y", min_rows=1):
        names = daily_readonly._unique(tickers)
        found = {t: frames[t] for t in names if t in frames}
        return daily_readonly.ReadOnlyBars(
            frames=found, missing={t: "no_file" for t in names if t not in found},
            fingerprints={t: {"path": t, "mtime": 0.0, "rows": len(df),
                              "last_bar": df.index[-1].strftime("%Y-%m-%d")}
                          for t, df in found.items()})

    real = market_values.read_snapshot

    def read_snapshot(key, **kw):
        if key != admin_refresh.SNAPSHOT_RISK:
            return real(key, **kw)
        built = admin_snapshots.build_risk()
        return {"key": key, "doc": built.doc, "inputs": built.inputs,
                "computed_at": built.inputs["computed_at"], "stale_inputs": built.stale_inputs,
                "refreshing": False, "error": None}

    monkeypatch.setattr(daily_readonly, "read_cached_daily", read_cached_daily)
    monkeypatch.setattr(market_values, "read_snapshot", read_snapshot)
    monkeypatch.setattr(fx_convert, "_stored_quotes", lambda tickers: {
        t: fx.quote_currency_code(t, fetch=False) for t in tickers if t})
    return frames
```

`tests/admin/test_api_v1_risk.py` and `tests/admin/test_risk_of_loss_api.py`: the autouse fixture `fresh_risk_cache`
takes `computed_risk` as an argument. `tests/live_api/conftest.py`: its `fresh_risk_cache` does the same after
`from tests.admin.conftest import computed_risk  # noqa: F401`. In these three files the patches of
`admin_refresh.refresher_on` and of `freshness.layer_on` go (V280-35 and V280-35b), with a `monkeypatch` left unused.

- [ ] **Step 3: Convert `tests/admin/test_api_v1_risk.py`**

FX fakes take the never-fetch keywords, because the kept path always passes them:

- `fake_rate(from_code, to_code, on)` and both `rate(quote, account, on)` gain `**_kw`.
- `lambda ticker: quotes.get(ticker)`, `lambda ticker: "EUR"`, `lambda ticker: None if ticker == "NOFX" else "USD"`,
  `lambda *args: 1.0` and `lambda *args: None` gain `**_kw`.
- `isolated_eur_account` patches the stored codes too, before its `fx_rate` line:

```python
    monkeypatch.setattr("swingbot.core.marketdata.fx_convert._stored_quotes",
                        lambda tickers: {t: fx.quote_currency_code(t) for t in tickers if t})
```

`open_book(client, computed_risk)`: its last statement, the `monkeypatch.setattr` on `get_daily_data_batch`, becomes
`computed_risk.update(fake_bars)`; the docstring says the bars go into `computed_risk`.

Collector fakes take the reader: `lambda: state`, `lambda: {"sector_heat": {}, "unmapped_count": 8}` and `lambda: {}`
become `lambda **_kw: …`. The two `monkeypatch.setattr(risk, "_risk_metrics", lambda: risk_payload.RiskMetrics(…))`
become `monkeypatch.setattr(risk_payload, "metrics_and_correlation", lambda *a, **k: risk_payload.RiskMetrics(…))`.

The distribution tests call the maths with their own bars. In front of `distribution_inputs`:

```python
class _RiskMath:
    """`risk_payload` with this test's daily bars (`bars` is swapped per test)."""

    def __init__(self, bars):
        self.bars = bars

    def __getattr__(self, name):
        from swingbot.core.analytics import risk_payload
        return getattr(risk_payload, name)

    def _distribution_metrics(self, open_trades, benchmark, checked):
        from swingbot.core.analytics import risk_payload
        return risk_payload._distribution_metrics(open_trades, benchmark, checked, self.bars)

    def _risk_metrics_and_correlation(self):
        from swingbot.core.analytics import risk_payload
        result = risk_payload.metrics_and_correlation(self.bars)
        return result.metrics, result.correlation, result.availability
```

`distribution_inputs` drops its `risk` import and the `_risk_bars` patch and ends
`return _RiskMath(lambda symbols: {symbol: frame for symbol in symbols}), frame`. In the tests that use it,
`monkeypatch.setattr(risk, "_risk_bars", X)` becomes `risk.bars = X`. In the `test_closed_projection_*` tests
`from swingbot.admin.api_v1 import risk` becomes `from swingbot.core.analytics import risk_payload as risk`, and
`test_pnl_amounts_sorts_by_close_and_skips_unpriced_rows` imports `_pnl_amounts` from
`swingbot.core.analytics.risk_payload`.

Two tests end with the path they test:

- `test_concurrent_risk_reads_share_one_portfolio_build` is deleted (the 15 s request cache goes).
- `test_a_market_data_failure_degrades_the_metrics_not_the_page` becomes the missing-file case: it takes
  `computed_risk` instead of `monkeypatch`, `_boom` and its patch become `computed_risk.clear()  # no daily file for any
  symbol`, the first paragraph of its docstring becomes `A symbol without a daily file blanks the figures that need
  bars, never the page the killswitch lives on.`, and the correlation assertion reads
  `assert body["correlation"]["values"] == [[None]]`. A read that raises keeps the last snapshot; that is
  `tests/admin_snapshots/test_build_risk.py`.

`test_account_balance_is_positive_or_null`: the `on_request` column, argument and the loop go:

```python
    assert logged_in.get("/api/v1/risk").get_json()["account"]["balance"] == expected
```

with `expected` holding today's `from_snapshot` column, and the docstring's second paragraph
`On a non-positive live balance the page falls back to base_balance.`

- [ ] **Step 4: The other tests**

- `tests/admin_perf/test_fx_day.py::test_risk_weights_take_the_berlin_day_of_the_check`: the `_risk_bars` patch goes;
  the call is `risk_payload._distribution_metrics([{"ticker": "AAPL"}], "QQQ", "2026-11-02T23:30:00+00:00", no_bars)`
  with `from swingbot.core.analytics import risk_payload, risk_read_model`.
- `tests/admin_snapshots/test_risk_payload.py`: delete `test_compat_names_still_answer_from_risk_py`.
- `tests/admin_snapshots/test_risk_route.py`: `heavy_forbidden` keeps its first two entries. Delete `_request_path`,
  `test_risk_off_runs_todays_code_and_adds_the_meta_keys`,
  `test_risk_off_all_account_currency_book_dates_market_meta_by_its_bars` and
  `test_risk_off_fx_inputs_failure_is_swallowed`. `test_snapshot_body_matches_the_off_body_and_the_golden` becomes
  `test_the_built_snapshot_matches_the_golden`: the `AtGoldenNow` class, the `off` request and the assertions that
  compare with `off` go; `assert_matches_golden("risk", on)`, the `source` assertion and `network_calls == []` stay.
  The golden file is not touched. The module docstring becomes `"""v204: GET /risk serves its snapshot."""`.
- `tests/admin/test_admin_layer_readers.py`: delete
  `test_risk_bars_reads_page_daily_read_only_when_the_refresher_is_on`; in
  `test_chart_risk_and_watchlist_read_page_daily_when_on` the `risk` import, the `_risk_bars` line and
  `(["AAPL", "SPY"], "2y")` go.
- `tests/admin/test_admin_freshness.py`: delete the four tests that take `layer_quotes` and
  `test_layer_off_keeps_todays_prefetch_path`. `tests/admin_market/test_trades_market.py` pins price, age and
  never-fetch for the kept path; delete `test_refresher_off_keeps_the_now_stamp` there.
- `tests/admin/test_api_quote_fields.py`: the `refresher_on` patch in `door` goes. The `refresher_on` fixtures of
  `tests/admin_perf/test_trades_conditional_audit.py` keep only the `.env` reload line; delete
  `test_closed_only_query_needs_the_refresher` there: the condition goes in Step 6.
- `tests/admin/test_api_v1_trades.py`: nothing to do. V280-35b's fixture `priced` already seeds the door, for every ticker
  the file uses.
- `tests/admin_perf/conftest.py`: the `data.prefetch_prices` and `data.get_current_price_detail` patches go (dead for
  Trades; the `dash` pair goes in V280-39). `test_memo_isolation.py`, docstring: `_attach_layer_prices, ` goes.

- [ ] **Step 5: Cut `risk.py`**

Delete `_RISK_TTL_S` with its comment, `_cache_lock`, `_cache`, `_key_locks`, `_cached`, `_risk_bars`, the alias block
from `# v204: the risk maths lives in core` to `_DISTRIBUTION_KEYS = …`, `_risk_metrics`,
`_risk_metrics_and_correlation`, `_distribution_metrics`, `_request_inputs` and `_risk_on_request`. Then

```python
def _invalidate_cache() -> None:
    """Forget the last confirmed kill-switch observation (tests)."""
    with _kill_observation_lock:
        _last_known_kill.clear()
```

`_market_meta(meta, inputs)` and `_meta_keys(snap, *, balance)` lose `source`: `snapshot_meta` already says
`"snapshot"`, so `_market_meta` returns `meta` when a quote or FX date exists and `{**meta, "as_of": oldest_bar}`
otherwise. `set_killswitch` and `clear_ext_brake` lose the two lines `with _cache_lock:` / `_cache.clear()` and the
comment above them. `get_risk` ends in `return jsonify(_risk_from_snapshot())`; its docstring paragraph
`Two paths, one payload (v204). …` becomes

```text
    The market half is the stored `risk` snapshot (v204, `_risk_from_snapshot`): nothing
    is computed or fetched, `market_meta.source` is "snapshot" and `computed_at` is the
    snapshot's clock. The killswitch and scan health are read live. `lower_bound` names
    the figures computed without at least one held position; `account.balance` is null,
    never 0, when unknown.
```

and `cached with the rest of `collect_portfolio_state` (`_cached`, `_RISK_TTL_S`); ` goes from its last paragraph. In the
module docstring `today's Risk page` / `obtain fresh control state on every request` still hold. `_meta_keys` says
`The six clock / completeness keys `GET /risk` adds.` Imports: `time`, `Any` and `Callable` go; `threading`,
`admin_refresh` (`SNAPSHOT_RISK`) and `risk_payload` (`empty_body`) stay.

- [ ] **Step 6: Cut `trades.py`**

```python
    return (_closed_filter(args) and not _priced_sort(args)
            and session.market_today() == fx_convert.berlin_today())
```

in `closed_only_query`, whose docstring says `One more condition comes from the audit (v206 `### Plan 3 route audits`):
the ET date must equal the Berlin date: …` without the refresher sentence.

```python
def _prices_as_of(page_rows: list[dict]) -> str | None:
    """v201: the OLDEST input's as-of among the priced rows (the page is only as
    fresh as its stalest price)."""
    stamps = [row["price_as_of"] for row in page_rows
              if row.get("current_price") is not None and row.get("price_as_of")]
    return min(stamps, key=datetime.fromisoformat, default=None)


def _page_market_meta(rows: list[dict]) -> dict:
    """`MarketMeta` for a page: unpriced positions and FX gaps count as missing."""
    from swingbot.admin.market_values import total_meta
    pos = _position_rows(rows)
    return total_meta([_row_quote(r) for r in pos], extra_missing=missing_count(pos))
```

Delete `_attach_layer_prices`. `_attach_current_prices` keeps the first and the `A price failure` paragraph of its
docstring; the `Prefetching …` and `current_price_stale` paragraphs become `One read of the never-fetch door for the
page's tickers, never the pages nobody asked for.` Its body:

```python
    live = [r for r in rows if r["status"] not in _TERMINAL and r.get("ticker")]
    if live:
        _attach_door_prices(live)
```

`timezone` leaves the imports if this was its last use.

- [ ] **Step 7: Run the tests and the leftover check**

```bash
for f in tests/admin/test_api_v1_risk.py tests/admin/test_risk_of_loss_api.py tests/admin/test_api_v1_trades.py tests/admin/test_api_quote_fields.py; do python scripts/dev/testrun.py file $f || break; done
for s in admin admin-core live-api admin-perf admin-snapshots refresher; do python scripts/dev/testrun.py suite $s || break; done
python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py
python scripts/dev/complexity_gate.py
git status --short
git grep -nE "refresher_on|layer_on" -- swingbot/admin/api_v1
git grep -nE "_risk_on_request|_request_inputs|_attach_layer_prices|layer_quotes|_RISK_TTL_S" -- swingbot tests
```

Expected: `0 failed`; no golden in `git status`; the first grep prints nothing; the second at most the comment in
`tests/admin_snapshots/golden_book.py::WALL_CLOCK_PATHS`: reword it to `the snapshot's own clock (v204)`, the paths stay.

- [ ] **Step 8: Commit**

```bash
git add swingbot/admin/api_v1/risk.py swingbot/admin/api_v1/trades.py tests/admin tests/live_api/conftest.py tests/admin_market/test_trades_market.py tests/admin_perf tests/admin_snapshots/test_risk_payload.py tests/admin_snapshots/test_risk_route.py tests/admin_snapshots/golden_book.py
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): Risk serves its snapshot and Trades its door prices, never a request-time fetch (V280-38b)"
```

### Task V280-39: The dashboard, the watchlist and the snapshot reader have one path

**Model:** opus — six admin modules lose a branch each and `freshness` half of its functions; the chart's refresh must survive.

**Files:**
- Modify: `swingbot/admin/app.py`, `swingbot/admin/dashboard.py`, `swingbot/admin/queries.py`, `swingbot/admin/watchlist_rows.py`, `swingbot/admin/freshness.py`, `swingbot/admin/market_values.py` (docstring)
- Modify: `tests/admin/test_admin_layer_readers.py`, `tests/admin/test_admin_freshness.py`, `tests/admin/test_api_v1_dashboard.py`, `tests/admin/test_watchlist_rows.py`, `tests/admin/test_api_v1_watchlist.py`, `tests/admin/test_viewer_route_matrix.py`, `tests/admin/test_badge_decay_surface.py`, `tests/admin_market/test_dashboard_market.py`, `tests/admin_market/test_page_loads_never_fetch.py`, `tests/admin_perf/conftest.py`, `tests/admin_snapshots/test_no_request_refresh_snapshot.py`, `tests/admin_snapshots/test_sparkline_and_snapshot_route.py`, `tests/backtesting/test_registry_data_source.py`, `tests/marketdata/test_v267_market_active.py`, `tests/scanning/test_gap_sizing_resize_sites.py`, `tests/scanning/test_long_gap_sizing_parity.py`

**Interfaces:**
- Consumes (V280-38b): no reader under `api_v1/` uses `freshness.page_quotes`, `layer_on` or `quote_age`. Consumes
  (V280-35): `market_door(prices, frames)`.
- Produces: `freshness.layer_on` is gone, with `from_dashboard`, `page_asker`, `page_quotes`, `cached_quotes`,
  `warm_quotes_background`, `quote_age`. `freshness.page_window_s() -> float` takes no argument.
  `queries.analytics_snapshot_read(*, fresh=False) -> tuple[dict, dict]` and
  `dashboard._open_trade_market(open_trades) -> tuple[dict, dict]` keep their signatures.

- [ ] **Step 1: Check the start and the neighbours**

```bash
git log --oneline --grep="V280-38b"
git log --oneline --grep="V272-\|V277-\|V279-" -- swingbot/admin | head
git grep -nE "refresher_on|layer_on" -- swingbot/admin
git grep -nE "page_quotes|cached_quotes|warm_quotes_background|quote_age|from_dashboard|page_asker|_open_trade_prices|_live_overlay|_layer_overlay|_snapshot_read_o" -- swingbot tests
```

A product hit outside the six modules above belongs to a neighbour: cut it by the same rule and name it in the commit.

- [ ] **Step 2: Change the tests first**

Dashboard: a price comes from the door. In `test_api_v1_dashboard.py` each pair of `dash.prefetch_prices` /
`dash.get_current_price` patches becomes `market_door(prices, {})`, and in the last one
`market_door({"AAA": 110.0, "BBB": 110.0, "CCC": 110.0}, {})` (V280-35b has done it). In
`tests/admin_perf/conftest.py` the two `dash` patches go. In the two `tests/scanning/` files the patch becomes
`monkeypatch.setattr(dashboard, "_open_trade_market", lambda trades: ({}, {}))`; `test_long_gap_sizing_parity.py` is a
sizing test of v181, not one of v280's parity tests. Delete
`test_dashboard_market.py::test_refresher_off_restores_the_request_time_fetch` and
`test_admin_freshness.py::test_the_dashboard_summary_prices_at_the_dashboard_tier`.

Snapshot reader: `test_badge_decay_surface.py` and `test_registry_data_source.py` replace their two
`queries.load_snapshot` / `queries.refresh_snapshot` patches by
`patch("swingbot.admin.queries.analytics_snapshot_read", return_value=({}, {}))`. In
`test_sparkline_and_snapshot_route.py` the two `swingbot.admin.queries.…` entries of `REBUILDERS` go and the two
`test_kill_switch_off_…` tests are deleted. In `test_no_request_refresh_snapshot.py` the
`("swingbot.admin.queries", "refresh_snapshot")` row and `test_the_shared_reader_branches_on_the_kill_switch` go, and
`test_only_the_kill_switch_reader_names_refresh_snapshot_in_the_admin_package` becomes
`test_no_admin_module_names_refresh_snapshot`, ending in `assert hits == {}`.

Watchlist: V280-35b gave `test_watchlist_rows.py` these two fixtures. Its third, `request_overlay`, goes:

```python
@pytest.fixture
def bars(monkeypatch):
    """Canned daily frames; the market is shut, so no overlay."""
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
```

The tests
`test_an_intraday_quote_overrides_the_close_while_the_market_is_open`,
`test_as_of_names_today_when_the_price_is_the_live_overlay` and
`test_a_live_price_carries_the_provider_it_came_from` call `live_quote(173.25)` in place of their
`is_priced_session_active` / `peek_cached_batch_price` patches; the test that imports `_stamp_door` imports `_stamp`. Delete
`test_a_cold_price_cache_falls_back_to_the_close_without_blocking` and
`test_a_warm_price_cache_does_not_trigger_another_background_warm`.
`test_an_empty_watchlist_makes_no_batch_call` patches `_disk_frames` and is renamed `…_reads_nothing`.

`test_api_v1_watchlist.py` and `test_viewer_route_matrix.py`: `watchlist_rows.get_daily_data_batch` patches become
`watchlist_rows._disk_frames` patches with a one-argument lambda, `is_priced_session_active` becomes
`is_us_market_active`. `test_v267_market_active.py`: delete the `overlay` fixture and the three tests from
`test_page_views_neither_read_nor_warm_quotes_overnight` to `test_the_layer_overlay_does_not_warm_overnight`.
`test_admin_freshness.py`: delete `overlay`, its two tests and
`test_quote_age_reads_the_trade_then_the_quote_time`; imports nothing uses any more go.
`test_admin_layer_readers.py`: delete `test_off_mode_keeps_the_live_readers`; rename
`test_chart_risk_and_watchlist_read_page_daily_when_on` to `test_the_chart_reads_page_daily`, keeping the
`_ohlcv_frame` assertion and `asked == [(["AAPL"], "2y")]`.

`test_page_loads_never_fetch.py::FORBIDDEN` (raising `setattr`): the rows for `freshness.page_quotes`,
`freshness.warm_quotes_background`, `dashboard.get_current_price`, `dashboard.prefetch_prices`,
`watchlist_rows.get_daily_data_batch`, `watchlist_rows.warm_batch_price_cache_background` and
`queries.refresh_snapshot` go.

- [ ] **Step 3: Cut the branches**, `app.py` first

```python
def _live_daily(ticker: str):
    """The chart's daily frame: the shared daily file, brought up to date under its lease."""
    return freshness.page_daily([ticker]).get(ticker.upper().strip())
```

The chart is the one page read that may still refresh its file. That is production's path today and stays.
In `dashboard.py`, `_open_trade_prices` and the import of `get_current_price, prefetch_prices` go:

```python
def _open_trade_market(open_trades: list) -> tuple[dict, dict]:
    """(price per open ticker, the door's quote per ticker); never fetches."""
    from swingbot.admin import market_values
```

(the four lines below it stay). In `build_open_trade_views`'s docstring ` ({} with the refresher off)` goes.
In `queries.py`, `_snapshot_read_on`, `_snapshot_read_off` and the `load_snapshot, refresh_snapshot` import go:

```python
def analytics_snapshot_read(*, fresh: bool = False) -> tuple[dict, dict]:
    """The stored analytics snapshot doc (never None) and its MarketMeta, never a rebuild.
    `fresh` asks the refresher for a new one."""
    from swingbot.admin import market_values
    from swingbot.core.marketdata.shared import admin_refresh

    if fresh:
        market_values.request_refresh([], snapshots=[admin_refresh.SNAPSHOT_ANALYTICS])
    snap = market_values.read_snapshot(admin_refresh.SNAPSHOT_ANALYTICS)
    return snap["doc"] or {}, market_values.snapshot_meta(snap)
```

`watchlist_rows.py`: `fetched = _disk_frames(cold) if cold else {}`; delete `_cold_frames`, `_layer_overlay`,
`_live_overlay` and the old `_overlay`; `_door_overlay` becomes `_overlay`, its docstring starting
`v201: cached quotes through the never-fetch door.`; and

```python
def _stamp(row: dict, quote) -> dict:
    """The door's row quote fields, and the provider behind a live price."""
    if quote is None:
        return row
    from swingbot.admin import market_values
    row.update(market_values.quote_fields(quote))
    if row["price"] is not None and quote.price is not None:
        row["price_source"] = _quote_provider(quote.source or "")
    return row
```

replaces `_stamp` and `_stamp_door`. From the `data` import only `is_us_market_active` stays. The comment
`Still one batch call` becomes `One disk read per cold symbol; nothing is fetched on a page view.`

`freshness.py`: delete the seven functions named in Produces; then

```python
def page_window_s() -> float:
    """How old the daily file behind a page may be while a priced session runs."""
    window = kinds.resolve_asker(Asker.ADMIN_PAGE).window_s(DataKind.QUOTE)
    return 0.0 if window is None else float(window)
```

`install` stays (the fresh header still shortens the chart's window), so do `_daily_*`, `_refresh_yf_daily`,
`_read_yf` and `page_daily`. Imports `contextvars`, `threading`, `datetime`, `Optional`, `urlparse`,
`has_request_context`, `Entry` and `QuoteDetail` go. The module docstring's first two paragraphs become

```python
"""v171 D2: the fresh-reload mark and the daily bars behind the admin's chart.

A reload carries `X-Swingbot-Fresh: 1` and asks for a fresh daily file; in-app
navigation reuses one up to `QUOTE_MAX_AGE_ADMIN_S` old. Prices come from
`market_values`, which never fetches.
```

`Asker.ADMIN_DASHBOARD` and `QUOTE_MAX_AGE_DASHBOARD_S` have no reader left but the asker table and its contract tests;
they stay (index § Handoff). `market_values.py`, docstring: `When ``admin_refresh.refresher_on()`` this is the only door
page handlers use` / `for prices.` becomes `The only door page handlers use for prices.`

- [ ] **Step 4: Run the tests and the leftover check**

```bash
for s in admin admin-core admin-perf admin-snapshots refresher live-api; do python scripts/dev/testrun.py suite $s || break; done
for f in tests/marketdata/test_v267_market_active.py tests/scanning/test_gap_sizing_resize_sites.py tests/scanning/test_long_gap_sizing_parity.py tests/backtesting/test_registry_data_source.py tests/dev/test_audit_inventory.py; do python scripts/dev/testrun.py file $f || break; done
python scripts/dev/complexity_gate.py
git status --short
git grep -nE "refresher_on|layer_on|MARKETDATA_LAYER" -- swingbot/admin
```

Expected: `0 failed`; no golden in `git status`; the grep prints nothing (`swingbot/admin/version_history.json` is
history and may match).

- [ ] **Step 5: Commit**

```bash
git add swingbot/admin/app.py swingbot/admin/dashboard.py swingbot/admin/queries.py swingbot/admin/watchlist_rows.py swingbot/admin/freshness.py swingbot/admin/market_values.py tests/admin tests/admin_market tests/admin_perf/conftest.py tests/admin_snapshots tests/backtesting/test_registry_data_source.py tests/marketdata/test_v267_market_active.py tests/scanning/test_gap_sizing_resize_sites.py tests/scanning/test_long_gap_sizing_parity.py
git -c user.email=caominhgiahuy@gmail.com commit -m "refactor(v280): the dashboard, watchlist and snapshot reader never fetch on a request (V280-39)"
```
