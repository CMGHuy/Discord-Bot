# v271 — Plan data freshness, part 2: refresher and the plan's own price (V271-6..V271-10)

**Spec:** [2026-12-11-v271-plan-data-freshness-design.md](../specs/2026-12-11-v271-plan-data-freshness-design.md)
**Index:** [2026-12-11-v271-plan-data-freshness_0-index.md](2026-12-11-v271-plan-data-freshness_0-index.md) — Global Constraints, Review Focus, Parallelisation and the ledger live there.

# Phase 3 — Refresher freshness by data date

### Task V271-6: `is_stale` date check for daily files, and its callers

**Model:** opus — crosses `marketdata` and `scanning` (refresher plus the scan's legacy cache gate); reads production cache files

**Files:**
- Modify: `swingbot/core/marketdata/data_refresh.py` (`is_stale`, `refresh_symbol`, `_due_pairs`; new `_tail_bar_date`, `_date_stale`, `_date_retry_hours`, `EMPTY_REPLY_BACKOFF_AFTER`)
- Modify: `swingbot/core/scanning/fetch.py::_load_cached_daily`
- Create: `tests/marketdata/test_data_refresh_date_check.py` (suite `market-data`)
- Create: `tests/scanning/test_stale_cache_gate.py` (suite `scanning`)

**Interfaces:**
- Consumes: `config.FRESHNESS_BY_DATE`, `config.EMPTY_REPLY_RETRY_MINUTES` (V271-1); `freshness_dates.date_is_stale(last, as_of, *, us_listed) -> bool`, `freshness_dates.bar_date(ts) -> date` (V271-2); `providers.base.is_alpaca_eligible`.
- Produces:
  - `is_stale(symbol, timeframe, base_dir=DATA_DIR, max_age_hours=None, state=None, *, as_of=None, date_check=False) -> bool`. With `date_check=True`, timeframe `daily` and `config.FRESHNESS_BY_DATE == "on"`, it is also True when the file's last bar is date-stale **and** the mtime is at least `_date_retry_hours(...)` old. `as_of=None` means `datetime.now(timezone.utc)` (live callers only).
  - `EMPTY_REPLY_BACKOFF_AFTER = 3`
  - `_tail_bar_date(path: str) -> date | None` reads the last non-blank line from a seek at the end (at most 4 KiB) and parses its first CSV field with `pd.Timestamp`, then `freshness_dates.bar_date`. It returns None for a header-only file, an unparsable field or an `OSError`.
  - `_date_retry_hours(state: dict | None, symbol: str) -> float` gives `config.EMPTY_REPLY_RETRY_MINUTES / 60`, or `REFRESH_HOURS["daily"]` once the pair's state record has `empty_replies >= EMPTY_REPLY_BACKOFF_AFTER`. V271-7 writes that field.
  - `_date_stale(symbol: str, path: str, state: dict | None, as_of) -> bool`

**Spec note (author's call, flagged in the index's Handoff):** § 2 says the backoff escalates "to `FAILED_RETRY_HOURS`", but that constant is 0.5 h, the same as the 30-minute retry. The spec's stated aim ("a few calls a day, not one per 30 min") is met by escalating to the daily cadence `REFRESH_HOURS["daily"]` (12 h). Once backed off, the date rule adds nothing beyond today's mtime rule.

- [ ] **Step 1: Write the failing tests** `tests/marketdata/test_data_refresh_date_check.py`

```python
"""v271 § 2: an empty provider reply no longer makes a daily file look fresh."""
import datetime as dt
import os
import time

import pytest

from swingbot import config
from swingbot.core.marketdata import data_refresh as refresh_mod
from swingbot.core.marketdata.data_store import cache_path

AS_OF = dt.datetime(2026, 1, 20, 15, 0, tzinfo=dt.timezone.utc)   # expected session: Fri 16th
HEADER = "Date,Close,High,Low,Open,Volume\n"


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setattr(config, "FRESHNESS_BY_DATE", "on")
    monkeypatch.setattr(config, "EMPTY_REPLY_RETRY_MINUTES", 30)


def _write(tmp_path, symbol, tail, tf="daily", minutes_old=31):
    path = cache_path(symbol, tf, base_dir=str(tmp_path))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(HEADER + "2026-01-14,1,1,1,1,0\n" + tail)
    stamp = time.time() - minutes_old * 60
    os.utime(path, (stamp, stamp))
    return path


def _stale(tmp_path, symbol="AAPL", tf="daily", **kw):
    return refresh_mod.is_stale(symbol, tf, base_dir=str(tmp_path), as_of=AS_OF, date_check=True, **kw)


def test_touched_but_old_daily_file_is_stale_after_the_retry_window(tmp_path):
    _write(tmp_path, "AAPL", "2026-01-15,1,1,1,1,0\n", minutes_old=31)
    assert _stale(tmp_path) is True


def test_touched_but_old_daily_file_is_not_retried_before_the_window(tmp_path):
    _write(tmp_path, "AAPL", "2026-01-15,1,1,1,1,0\n", minutes_old=10)
    assert _stale(tmp_path) is False


def test_a_current_file_is_not_stale(tmp_path):
    _write(tmp_path, "AAPL", "2026-01-16,1,1,1,1,0\n", minutes_old=31)
    assert _stale(tmp_path) is False


def test_date_check_false_is_todays_mtime_rule(tmp_path):
    _write(tmp_path, "AAPL", "2026-01-15,1,1,1,1,0\n", minutes_old=31)
    assert refresh_mod.is_stale("AAPL", "daily", base_dir=str(tmp_path), as_of=AS_OF) is False


def test_freshness_by_date_off_is_todays_mtime_rule(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "FRESHNESS_BY_DATE", "off")
    _write(tmp_path, "AAPL", "2026-01-15,1,1,1,1,0\n", minutes_old=31)
    assert _stale(tmp_path) is False


@pytest.mark.parametrize("tf", ["weekly", "monthly", "hourly"])
def test_other_timeframes_keep_the_mtime_rule(tmp_path, tf):
    _write(tmp_path, "AAPL", "2025-06-02,1,1,1,1,0\n", tf=tf, minutes_old=31)
    assert _stale(tmp_path, tf=tf) is False


def test_mtime_rule_still_wins_when_the_file_is_old(tmp_path):
    _write(tmp_path, "AAPL", "2026-01-16,1,1,1,1,0\n", minutes_old=13 * 60)
    assert _stale(tmp_path) is True


def test_non_us_file_gets_the_three_session_tolerance(tmp_path):
    _write(tmp_path, "SAP.DE", "2026-01-13,1,1,1,1,0\n", minutes_old=31)
    assert _stale(tmp_path, symbol="SAP.DE") is False


@pytest.mark.parametrize("replies, stale", [(2, True), (3, False), (7, False)])
def test_backoff_after_three_empty_replies(tmp_path, replies, stale):
    _write(tmp_path, "AAPL", "2026-01-15,1,1,1,1,0\n", minutes_old=31)
    state = {"AAPL|daily": {"last_status": "fresh", "empty_replies": replies}}
    assert _stale(tmp_path, state=state) is stale


@pytest.mark.parametrize("tail", ["", "\n\n", "not-a-date,1,1,1,1,0\n"])
def test_a_broken_tail_falls_back_to_the_mtime_rule(tmp_path, tail):
    path = cache_path("AAPL", "daily", base_dir=str(tmp_path))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(HEADER + tail)
    stamp = time.time() - 31 * 60
    os.utime(path, (stamp, stamp))
    assert _stale(tmp_path) is False


def test_tail_read_skips_trailing_blank_lines_and_reads_new_york_dates(tmp_path):
    path = _write(tmp_path, "AAPL", "2026-01-16 00:00:00+00:00,1,1,1,1,0\n\n")
    assert refresh_mod._tail_bar_date(path) == dt.date(2026, 1, 15)


def test_refresher_paths_pass_date_check(tmp_path, monkeypatch):
    _write(tmp_path, "AAPL", "2026-01-15,1,1,1,1,0\n", minutes_old=31)
    seen = []
    real = refresh_mod.is_stale
    monkeypatch.setattr(refresh_mod, "is_stale", lambda *a, **k: seen.append(k.get("date_check")) or real(*a, **k))
    monkeypatch.setattr(refresh_mod, "_default_ranged_fetch", lambda *a, **k: None)
    assert refresh_mod._due_pairs(["AAPL"], "daily", str(tmp_path), {}) == ["AAPL"]
    refresh_mod.refresh_symbol("AAPL", "daily", base_dir=str(tmp_path), state={})   # touches the file: last
    assert seen == [True, True]
```

Create `tests/scanning/test_stale_cache_gate.py`:

```python
"""v271 § 2: the scan's legacy cache gate treats a touched-but-old daily file as cold."""
import os
import time

from swingbot import config
from swingbot.core.marketdata import data_refresh
from swingbot.core.marketdata.data_store import cache_path
from swingbot.core.scanning import fetch


def _gate(tmp_path, monkeypatch, last_day):
    monkeypatch.setattr(config, "FRESHNESS_BY_DATE", "on")
    monkeypatch.setattr(config, "SCAN_CACHE_MAX_AGE_HOURS", 6)
    path = cache_path("AAPL", "daily", base_dir=str(tmp_path))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"Date,Close,High,Low,Open,Volume\n{last_day},1,1,1,1,0\n")
    stamp = time.time() - 40 * 60
    os.utime(path, (stamp, stamp))
    calls, real = [], data_refresh.is_stale
    monkeypatch.setattr(fetch.data_refresh, "is_stale",
                        lambda *a, **k: calls.append(k) or real(*a, base_dir=str(tmp_path), **k))
    monkeypatch.setattr(fetch.data_store, "load_normalized", lambda t, tf: "CACHED")
    return fetch._load_cached_daily("AAPL"), calls


def test_a_touched_but_old_file_is_cold(tmp_path, monkeypatch):
    got, calls = _gate(tmp_path, monkeypatch, "2020-01-02")
    assert got is None
    assert calls[0]["date_check"] is True


def test_a_current_file_is_served(tmp_path, monkeypatch):
    from swingbot.core.market.session import market_today
    got, _ = _gate(tmp_path, monkeypatch, market_today().isoformat())
    assert got == "CACHED"
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_data_refresh_date_check.py`
Expected: FAIL — `TypeError: is_stale() got an unexpected keyword argument 'as_of'`.
Run: `python scripts/dev/testrun.py file tests/scanning/test_stale_cache_gate.py`
Expected: FAIL — `KeyError: 'date_check'` (the gate does not pass it yet).

- [ ] **Step 3: Implement**

In `data_refresh.py`, import `datetime`/`timezone`, `freshness_dates`, and `is_alpaca_eligible` from `swingbot.core.marketdata.providers.base`, and check that no import cycle appears (`python -c "import swingbot.core.marketdata.data_refresh"`). Keep `is_stale`'s mtime body as it is; after it:

```python
    if (time.time() - os.path.getmtime(path)) / 3600.0 >= max_age_hours:
        return True
    if not (date_check and tf == "daily" and config.FRESHNESS_BY_DATE == "on"):
        return False
    return _date_stale(symbol, path, state, as_of)
```

`_date_stale` returns False when `_tail_bar_date(path)` is None. Otherwise it returns `freshness_dates.date_is_stale(last, as_of or datetime.now(timezone.utc), us_listed=is_alpaca_eligible(symbol))` and the mtime age in hours `>= _date_retry_hours(state, symbol)`. Any exception from the tail read is swallowed (`swallowed(log, "marketdata.date_stale", exc, level=logging.DEBUG)`) and read as not stale. The refresher must never die on one bad file. Extend `is_stale`'s docstring with § 2's rule and the reason the admin watchlist keeps `date_check=False` (no tail read and no fetch from a page view).

Callers: `refresh_symbol` (`not is_stale(symbol, tf, base_dir=base_dir, state=state, date_check=True)`) and `_due_pairs` (same keyword; update its docstring "(mtime only)" to "(mtime, plus the v271 data-date rule for daily files)"). In `fetch._load_cached_daily`, add `date_check=True` to the `is_stale` call. Leave `swingbot/admin/watchlist_rows.py` unchanged.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_data_refresh_date_check.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_stale_cache_gate.py`
Run: `python scripts/dev/testrun.py file tests/marketdata/test_data_refresh.py`
Run: `python scripts/dev/testrun.py file tests/marketdata/test_universe.py`
Run: `python scripts/dev/testrun.py file tests/admin_market/test_page_loads_never_fetch.py`
Expected: all PASS.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new offender (`is_stale` stays under 15).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/marketdata/data_refresh.py swingbot/core/scanning/fetch.py tests/marketdata/test_data_refresh_date_check.py tests/scanning/test_stale_cache_gate.py
git commit -m "feat(v271): daily cache freshness judged by data date, not only mtime"
```

### Task V271-7: Empty-reply backoff counter in the refresh state

**Model:** sonnet — one helper inside `data_refresh._record`, behaviour given by § 2

**Files:**
- Modify: `swingbot/core/marketdata/data_refresh.py` (`_record` calls a new `_note_empty_reply`)
- Create: `tests/marketdata/test_data_refresh_backoff.py` (suite `market-data`)

**Interfaces:**
- Consumes: `_tail_bar_date`, `_date_retry_hours`, `EMPTY_REPLY_BACKOFF_AFTER` (V271-6); `freshness_dates.date_is_stale` (V271-2).
- Produces: `_note_empty_reply(rec: dict, symbol: str, tf: str, r: dict, base_dir: str) -> None` maintains `rec["empty_replies"]: int`, the count of consecutive empty replies on a date-stale daily file:
  - not `daily`, `r.get("unchanged")`, or `r["status"] == "failed"`: the record is not touched (nothing was asked, or it was a failure rather than an empty reply);
  - `r.get("added", 0) > 0`: reset to 0;
  - otherwise (asked, no new row): +1 when the file's tail is date-stale now, else reset to 0. An empty weekend reply on a current file therefore never builds up a count that would back off Monday's first real miss.
  The field persists with the rest of the record through `save_state`. It is additive, so no migration is needed (`market_data_state` stores a document per pair). Confirm with `git grep -n "market_data_state" swingbot/core/db` that the record is stored whole.

- [ ] **Step 1: Write the failing tests** `tests/marketdata/test_data_refresh_backoff.py`

```python
"""v271 § 2: consecutive empty replies on a date-stale daily file back off to the daily cadence."""
import os
import time

import pytest

from swingbot import config
from swingbot.core.market.session import market_today
from swingbot.core.marketdata import data_refresh as refresh_mod
from swingbot.core.marketdata.data_store import cache_path

EMPTY = {"symbol": "AAPL", "timeframe": "daily", "rows": 2, "added": 0, "status": "fresh"}
ADDED = {**EMPTY, "status": "incremental", "rows": 3, "added": 1}


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setattr(config, "FRESHNESS_BY_DATE", "on")
    monkeypatch.setattr(config, "EMPTY_REPLY_RETRY_MINUTES", 30)


def _write(tmp_path, last_day, minutes_old=31, symbol="AAPL", tf="daily"):
    path = cache_path(symbol, tf, base_dir=str(tmp_path))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"Date,Close,High,Low,Open,Volume\n2019-12-31,1,1,1,1,0\n{last_day},1,1,1,1,0\n")
    stamp = time.time() - minutes_old * 60
    os.utime(path, (stamp, stamp))


def _count(state, symbol="AAPL", tf="daily"):
    return state[f"{symbol}|{tf}"].get("empty_replies")


def test_empty_replies_on_a_date_stale_file_count_up(tmp_path):
    _write(tmp_path, "2020-01-02")
    state = {}
    for n in (1, 2, 3):
        refresh_mod._record(state, "AAPL", "daily", dict(EMPTY), str(tmp_path))
        assert _count(state) == n


def test_a_reply_with_rows_resets_the_count(tmp_path):
    _write(tmp_path, "2020-01-02")
    state = {"AAPL|daily": {"empty_replies": 5}}
    refresh_mod._record(state, "AAPL", "daily", dict(ADDED), str(tmp_path))
    assert _count(state) == 0


def test_an_empty_reply_on_a_current_file_does_not_build_a_count(tmp_path):
    _write(tmp_path, market_today().isoformat())
    state = {"AAPL|daily": {"empty_replies": 2}}
    refresh_mod._record(state, "AAPL", "daily", dict(EMPTY), str(tmp_path))
    assert _count(state) == 0


@pytest.mark.parametrize("r", [{**EMPTY, "unchanged": True}, {**EMPTY, "status": "failed", "error": "x"}])
def test_unchanged_and_failed_leave_the_count_alone(tmp_path, r):
    _write(tmp_path, "2020-01-02")
    state = {"AAPL|daily": {"empty_replies": 2}}
    refresh_mod._record(state, "AAPL", "daily", dict(r), str(tmp_path))
    assert _count(state) == 2


def test_other_timeframes_never_count(tmp_path):
    _write(tmp_path, "2020-01-02", tf="weekly")
    state = {}
    refresh_mod._record(state, "AAPL", "weekly", {**EMPTY, "timeframe": "weekly"}, str(tmp_path))
    assert _count(state, tf="weekly") is None


def test_three_empty_replies_then_the_file_waits_the_daily_cadence(tmp_path, monkeypatch):
    monkeypatch.setattr(refresh_mod, "_default_ranged_fetch", lambda *a, **k: None)
    state = {}
    for _ in range(3):
        _write(tmp_path, "2020-01-02", minutes_old=31)
        assert refresh_mod.is_stale("AAPL", "daily", base_dir=str(tmp_path), state=state, date_check=True)
        r = refresh_mod.refresh_symbol("AAPL", "daily", base_dir=str(tmp_path), state=state)
        refresh_mod._record(state, "AAPL", "daily", r, str(tmp_path))
    _write(tmp_path, "2020-01-02", minutes_old=31)
    assert refresh_mod.is_stale("AAPL", "daily", base_dir=str(tmp_path), state=state, date_check=True) is False
    _write(tmp_path, "2020-01-02", minutes_old=13 * 60)
    assert refresh_mod.is_stale("AAPL", "daily", base_dir=str(tmp_path), state=state, date_check=True) is True
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_data_refresh_backoff.py`
Expected: FAIL — `_count(state)` is None (no counter yet).

- [ ] **Step 3: Implement `_note_empty_reply` and call it from `_record`**

Add it under `_record`, per the Interfaces block. For "date-stale now", reuse V271-6's pieces: `last = _tail_bar_date(cache_path(symbol, tf, base_dir=base_dir))`, then `last is not None and freshness_dates.date_is_stale(last, datetime.now(timezone.utc), us_listed=is_alpaca_eligible(symbol))`. In `_record`, call `_note_empty_reply(rec, symbol, tf, r, base_dir)` once, unconditionally, directly before `state[k] = rec`. Do not add a branch to `_record`. Its docstring gains one line: "v271: `empty_replies` counts consecutive empty replies on a date-stale daily file (`_note_empty_reply`); `is_stale` backs off on it."

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_data_refresh_backoff.py`
Run: `python scripts/dev/testrun.py file tests/marketdata/test_data_refresh.py`
Run: `python scripts/dev/testrun.py file tests/marketdata/test_data_refresh_date_check.py`
Expected: all PASS.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new offender.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/marketdata/data_refresh.py tests/marketdata/test_data_refresh_backoff.py
git commit -m "feat(v271): refresher backs off a daily file after three empty replies"
```

# Phase 4 — Score at the plan's own price

### Task V271-8: Trigger distance at the plan's own price

**Model:** opus — crosses `scanning` and `planning`, adds a persisted plan-document key, and must stay byte-identical on the replay lane

**Files:**
- Modify: `swingbot/core/scanning/analyze.py` (`_build_quality_inputs`, `attach_plan_v2`; new `_price_or_close`)
- Modify: `swingbot/core/scanning/scan_run.py` (`_attach_item_plan`, its merge-loop call in `_sync_run_scan`, the lambda in `_rebuild_item`)
- Modify: `swingbot/core/planning/params.py::_apply_quality`
- Modify: `swingbot/core/planning/plan_types.py` (`TradePlanV2` field, `_OMIT_WHEN_NONE`)
- Modify: `tests/scanning/test_engine_v2_plans.py` (the key-set pin in `test_build_quality_inputs_never_duplicates_direction_or_badge_status`)
- Create: `tests/scanning/test_trigger_distance_price.py`

**Interfaces:**
- Consumes: nothing from earlier tasks. It runs after V271-4 only because both edit `analyze.py` and `scan_run.py`.
- Produces:
  - `analyze._price_or_close(price: float | None, df) -> float` returns `float(price)` when it is not None, finite and > 0, else `float(df["Close"].iloc[-1])`. V271-9 reuses it.
  - `_build_quality_inputs(item, scenario, df, horizon_key, *, regime=None, rs_percentile=None, breadth=None, price=None) -> dict` sets `"trigger_distance_pct"` at `_price_or_close(price, df)` and the new, always-present `"trigger_distance_bar_pct"` at the frame close. The two are equal when `price` is None.
  - `attach_plan_v2(..., regime_day=None, price=None)` forwards `price` to `_build_quality_inputs` only.
  - `scan_run._attach_item_plan(item, scenario, df, regimes, regime, shock_state=None, regime_day=None, price=None)`. The merge loop passes `price=item.scan_price`, and `_rebuild_item` passes `price=price.price` (the `RebuildPrice` it rebuilds at).
  - `TradePlanV2.trigger_distance_bar_pct: float | None = None`, listed in `_OMIT_WHEN_NONE`. A plan without quality inputs therefore keeps today's document, and old plans read back with None.
  - `_apply_quality` pops `"trigger_distance_bar_pct"` onto the plan next to the `confidence_*` pops, before `score_plan(**quality_inputs)`.
- Unchanged by design: `qualify._attach_plan` (replay) passes no price; `fvg_diagnostic` builds its own inputs (the pop defaults to None); `factors.factor_trigger_distance` is not wired on the live path; the recap recomputes its own display distance.

- [ ] **Step 1: Write the failing tests**

In `tests/scanning/test_engine_v2_plans.py`, the exact key-set assertion gains exactly one key:

```python
    assert set(out) == {"regime", "htf_bias", "confluence_count", "volume_ratio",
                        "atr_pct", "trigger_distance_pct", "trigger_distance_bar_pct",
                        "rs_percentile", "breadth", "confidence_level", "confidence_points",
                        "confidence_unevaluated"}
```

Create `tests/scanning/test_trigger_distance_price.py`:

```python
"""v271 § 3: the plan's quality score measures trigger distance at the price the plan is built on."""
import math
from types import SimpleNamespace

import pytest

import swingbot.config as config
from swingbot.core.planning import params as plan_params
from swingbot.core.planning.plan_types import PlanStatus, TradePlanV2, plan_from_dict, plan_to_dict
from swingbot.core.scanning import analyze, scan_run
from tests.helpers import make_ohlcv

CLOSE = 100.0


def _df():
    return make_ohlcv([CLOSE] * 60)


def _scenario(entry=102.0):
    return SimpleNamespace(direction="bullish", entry=entry, stop_loss=98.0, take_profit=110.0,
                           target_sources=["EMA21"], stop_sources=["Rolling support"])


def _item():
    return SimpleNamespace(target_confluence=(2, ["EMA21", "Fib"]))


def _inputs(price=None):
    return analyze._build_quality_inputs(_item(), _scenario(), _df(), "4w", price=price)


def test_no_price_is_todays_distance_and_the_bar_distance_equals_it():   # (a)
    out = _inputs()
    assert out["trigger_distance_pct"] == pytest.approx(2.0)
    assert out["trigger_distance_bar_pct"] == out["trigger_distance_pct"]


def test_a_price_equal_to_the_close_gives_equal_distances():   # (b)
    out = _inputs(CLOSE)
    assert out["trigger_distance_pct"] == out["trigger_distance_bar_pct"] == pytest.approx(2.0)


def test_a_live_price_scores_from_it_and_keeps_the_bar_distance():   # (c)
    out = _inputs(101.0)
    assert out["trigger_distance_pct"] == pytest.approx(abs(102.0 - 101.0) / 101.0 * 100)
    assert out["trigger_distance_bar_pct"] == pytest.approx(2.0)


@pytest.mark.parametrize("bad", [math.nan, math.inf, 0.0, -5.0])
def test_a_bad_price_falls_back_to_the_close(bad):   # (d)
    assert analyze._price_or_close(bad, _df()) == CLOSE
    assert _inputs(bad)["trigger_distance_pct"] == pytest.approx(2.0)


def test_apply_quality_stores_the_bar_distance_and_never_passes_it_to_score_plan():
    plan = SimpleNamespace(direction="bullish", badge="WEAK")
    plan_params._apply_quality(plan, _inputs(101.0))
    assert plan.trigger_distance_bar_pct == pytest.approx(2.0)
    assert isinstance(plan.quality_score, int)


def test_apply_quality_without_the_key_leaves_none():
    inputs = _inputs()
    inputs.pop("trigger_distance_bar_pct")             # e.g. fvg_diagnostic's own inputs
    plan = SimpleNamespace(direction="bullish", badge="WEAK")
    plan_params._apply_quality(plan, inputs)
    assert plan.trigger_distance_bar_pct is None


def _plan(**kw):
    base = dict(plan_id="p1", ticker="AAPL", created_at="2024-01-04", source="confluence",
                strategy="Fibonacci", horizon_key="2w", direction="bullish", entry_type="market",
                trigger_price=100.0, entry_price=100.0, expiry_bars=3, stop_loss=95.0, tp1=102.0,
                tp1_fraction=0.5, tp2=105.0, breakeven_trigger_fraction=0.5, trail_atr_mult=2.5,
                quality_score=0, quality_breakdown=[], badge="WEAK", badge_stats={},
                status=PlanStatus.CLOSED, status_history=[])
    base.update(kw)
    return TradePlanV2(**base)


def test_the_plan_document_carries_the_key_only_when_set():
    assert "trigger_distance_bar_pct" not in plan_to_dict(_plan())
    doc = plan_to_dict(_plan(trigger_distance_bar_pct=1.25))
    assert doc["trigger_distance_bar_pct"] == 1.25
    assert plan_from_dict(doc).trigger_distance_bar_pct == 1.25


def _spy_build(monkeypatch):
    seen = {}

    def fake_build(scenario, df, **kw):
        seen.update(kw["quality_inputs"])
        return None

    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "shadow")
    monkeypatch.setattr(analyze, "build_confluence_plan", fake_build)
    return seen


def test_attach_plan_v2_forwards_the_price(monkeypatch):
    seen = _spy_build(monkeypatch)
    analyze.attach_plan_v2(_item(), _scenario(), _df(), "AAPL", "4w", price=101.0)
    assert seen["trigger_distance_bar_pct"] == pytest.approx(2.0)
    assert seen["trigger_distance_pct"] == pytest.approx(1 / 101.0 * 100)


def test_replay_lane_without_a_price_is_unchanged(monkeypatch):   # (f)
    seen = _spy_build(monkeypatch)
    analyze.attach_plan_v2(_item(), _scenario(), _df(), "AAPL", "4w")
    assert seen["trigger_distance_pct"] == seen["trigger_distance_bar_pct"] == pytest.approx(2.0)


def test_live_merge_loop_scores_at_the_items_scan_price(monkeypatch):
    seen = {}
    monkeypatch.setattr(analyze, "attach_plan_v2", lambda *a, **k: seen.update(k))
    item = SimpleNamespace(result=SimpleNamespace(ticker="AAPL", horizon_key="4w"), level_map=None,
                           rs_percentile=None, breadth=None, plan_v2=None, htf_info=None, scan_price=101.0)
    scan_run._attach_item_plan(item, _scenario(), _df(), {}, None, price=item.scan_price)
    assert seen["price"] == 101.0
```

Also pin the two `scan_run` call sites in the same file, because a missed call site would silently keep the bar close:

```python
def test_both_scan_run_call_sites_pass_a_price():
    import inspect
    merge = inspect.getsource(scan_run._sync_run_scan)
    assert "price=item.scan_price" in merge
    assert "price=price.price" in inspect.getsource(scan_run._rebuild_item)
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_trigger_distance_price.py`
Expected: FAIL — `TypeError: _build_quality_inputs() got an unexpected keyword argument 'price'`.

- [ ] **Step 3: Implement**

`analyze.py`: add `import math` and `_price_or_close` next to `_build_quality_inputs`. Replace line 317's `current_price = float(df["Close"].iloc[-1])` with `close = float(df["Close"].iloc[-1])` and `at = _price_or_close(price, df)`, then return both distances:
`"trigger_distance_pct": abs(scenario.entry - at) / at * 100` and
`"trigger_distance_bar_pct": abs(scenario.entry - close) / close * 100`.
Document both in the docstring, including that the bar distance is stored so the switch stays measurable (v271 Results). Add `price=None` as the last parameter of `attach_plan_v2`. Forward it only to `_build_quality_inputs`, and add one docstring sentence: "`price` (v271) is the price the plan is built at; it changes only the quality score's trigger distance; None keeps the frame close (replay)."

`scan_run.py`: add `price=None` to `_attach_item_plan` and pass it on. In `_sync_run_scan`'s merge-loop call, add `price=item.scan_price` as a keyword. That is an argument, not a branch, so the complexity score does not move. In `_rebuild_item`'s `attach=` lambda, pass `price=price.price`.

`params.py::_apply_quality`: add `plan.trigger_distance_bar_pct = quality_inputs.pop("trigger_distance_bar_pct", None)` after the `confidence_unevaluated` pop.

`plan_types.py`: add the field after `confidence_unevaluated`, with a comment: "v271 § 3: trigger distance from the frame's last close, beside the quality score's distance at the plan's own price; None when no quality inputs were scored and on plans before v271." Append `"trigger_distance_bar_pct"` to `_OMIT_WHEN_NONE`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_trigger_distance_price.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_engine_v2_plans.py`
Run: `python scripts/dev/testrun.py file tests/tracking/test_log_trade_confidence_points.py`
Run: `python scripts/dev/testrun.py file tests/db/test_unknown_field_round_trip.py`
Run: `python scripts/dev/testrun.py suite planning`
Expected: all PASS. Every plan scored with quality inputs (live and replay alike) now carries the new key; its quality score is unchanged when no price is given. A plan-document golden built that way may gain exactly this one key. Add only that key by hand, never by regenerating blindly, and list each such golden in your report.
Run: `python scripts/dev/complexity_gate.py`
Expected: no regression.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/analyze.py swingbot/core/scanning/scan_run.py swingbot/core/planning/params.py swingbot/core/planning/plan_types.py tests/scanning/test_engine_v2_plans.py tests/scanning/test_trigger_distance_price.py
git commit -m "feat(v271): quality score measures trigger distance at the plan's own price"
```

### Task V271-9: Near-close warning at the plan's own price

**Model:** sonnet — an optional argument on one function and its two callers, inside `scanning`

**Files:**
- Modify: `swingbot/core/scanning/analyze.py` (`_check_near_close`, `_live_monitor_scan`, `monitor_open_only`)
- Modify: `tests/scanning/test_engine_v2_plans.py` (`_spy_check_near_close` in the illiquid-ticker test)
- Create: `tests/scanning/test_near_close_price.py`

**Interfaces:**
- Consumes: `analyze._price_or_close(price, df) -> float` (V271-8).
- Produces: `_check_near_close(ticker: str, df, current_price: float | None = None) -> list` measures at `_price_or_close(current_price, df)`. None, NaN or a value <= 0 keeps today's frame close. The `engine` facade re-export (`engine.py:25,44`) keeps working because the argument is optional. Spies written as `lambda *a, **k: []` (`test_short_lane_scan.py:53`, `test_short_qualify.py:70`) need no change.

- [ ] **Step 1: Write the failing tests** `tests/scanning/test_near_close_price.py`

```python
"""v271 § 3: the near-close warning measures at the price the scan used, not the frame close."""
import math

import pandas as pd
import pytest

import swingbot.config as config
from swingbot.core.scanning import analyze
from tests.helpers import make_ohlcv

TRADE = {"id": "t1", "ticker": "AAPL", "stop_loss": 90.0, "take_profit": 120.0, "near_close_alerted": False}


class _Log:
    def __init__(self, trades):
        self.trades, self.marks, self.updates = trades, [], []

    def get_trades(self, status=None, limit=None):
        return [dict(t) for t in self.trades]

    def mark_near_close(self, trade_id, flag):
        self.marks.append((trade_id, flag))

    def update_open_trades(self, ticker, df, live_price=None):
        self.updates.append(live_price)
        return []


@pytest.fixture
def log_(monkeypatch):
    monkeypatch.setattr(config, "NEAR_CLOSE_ALERTS_ENABLED", True)
    monkeypatch.setattr(config, "NEAR_CLOSE_THRESHOLD_PCT", 2.0)
    fake = _Log([TRADE])
    monkeypatch.setattr(analyze, "trade_log", fake)
    return fake


def _df(close=100.0):
    return make_ohlcv([close] * 30)


def test_no_price_is_todays_frame_close(log_):   # (e) part 1
    assert analyze._check_near_close("AAPL", _df()) == []          # 10% from the stop
    assert log_.marks == []


def test_the_live_price_fires_the_warning(log_):   # (e) part 2
    out = analyze._check_near_close("AAPL", _df(), 91.0)          # 1.1% from the stop
    assert len(out) == 1
    assert out[0]["current_price"] == 91.0 and out[0]["near_which"] == "stop-loss"
    assert log_.marks == [("t1", True)]


@pytest.mark.parametrize("bad", [math.nan, 0.0, -1.0])
def test_a_bad_price_falls_back_to_the_close(log_, bad):
    assert analyze._check_near_close("AAPL", _df(), bad) == []


def test_live_monitor_scan_passes_the_scan_price(log_, monkeypatch):
    seen = []
    monkeypatch.setattr(analyze, "_check_near_close", lambda t, d, current_price=None: seen.append(current_price) or [])
    analyze._live_monitor_scan("AAPL", _df(), 91.0)
    assert seen == [91.0] and log_.updates == [91.0]


@pytest.mark.parametrize("live, expected", [(91.0, 91.0), (None, 100.0), (0.0, 100.0)])
def test_monitor_open_only_passes_its_price(log_, monkeypatch, live, expected):
    seen = []
    monkeypatch.setattr(analyze, "_check_near_close", lambda t, d, current_price=None: seen.append(current_price) or [])
    analyze.monitor_open_only("AAPL", _df(), live)
    assert seen == [expected]
```

In `tests/scanning/test_engine_v2_plans.py`, give the spy the optional argument and forward it:

```python
    def _spy_check_near_close(ticker, df, current_price=None):
        calls["check_near_close"].append(ticker)
        return real_check_near_close(ticker, df, current_price)
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_near_close_price.py`
Expected: FAIL — `TypeError: _check_near_close() takes 2 positional arguments but 3 were given`.

- [ ] **Step 3: Implement**

In `_check_near_close`, add the parameter and replace `current_price = float(df["Close"].iloc[-1])` with `current_price = _price_or_close(current_price, df)`. Keep the per-trade `if current_price <= 0: continue` guard for a zero close. Add one docstring line: "`current_price` (v271) is the price the scan used; None keeps the frame's last close." `_live_monitor_scan` calls `_check_near_close(ticker, df, current_price)`, and `monitor_open_only` calls `_check_near_close(ticker, df, price)` with the `price` it already computes.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_near_close_price.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_engine_v2_plans.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_short_lane_scan.py`
Run: `python scripts/dev/testrun.py changed --dry-run`, then run each other test file it lists that references `_check_near_close` or `monitor_open_only` (`git grep -ln "monitor_open_only\|_check_near_close" -- tests`)
Expected: all PASS.
Run: `python scripts/dev/complexity_gate.py`
Expected: `_check_near_close` stays at or below its baseline.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/analyze.py tests/scanning/test_engine_v2_plans.py tests/scanning/test_near_close_price.py
git commit -m "feat(v271): near-close warning measures at the scan's own price"
```

# Phase 5 — Documentation

### Task V271-10: Known-traps entry and Codex mirror

**Model:** haiku — fixed doc text; the content is given below

**Files:**
- Modify: `docs/claude/known-traps.md` (new section after `## Analysis prefix cache (v245): exact, and rollback by off only before growth`)
- Modify: `AGENTS.md` (the `known-traps.md` bullet under "Read the `docs/claude/` file")

**Interfaces:**
- Consumes: the merged behaviour of V271-4 (guard), V271-6/V271-7 (refresher) and V271-8 (bar distance key).
- Produces: nothing code reads.

- [ ] **Step 1: Check the doc names nothing that does not exist**

Run: `git grep -n "def _stale_frame\|def _skip_new_signals\|def stale_dates\|def _note_empty_reply\|def check_stale_frames\|trigger_distance_bar_pct" -- swingbot`
Expected: one hit each for the six symbols (the field may hit more than once). If any is missing, stop and report: the task it belongs to has not merged.

- [ ] **Step 2: Append the section to `docs/claude/known-traps.md`**

```markdown
## Stale daily frames (v271): one definition, live lane only, tests run with it off

- **One rule.** `swingbot/core/marketdata/freshness_dates.py` is the only
  definition of a stale daily frame. The expected session is the last NYSE
  session strictly before `as_of`'s New York date (an after-close scan may
  still miss today's bar). A US listing is stale one session behind; any
  other ticker gets 3 sessions. Telemetry (`stale_symbols`,
  `stale_frame_tickers`), the delta-crawl warning, the scan guard and the
  refresher all call it. Never add a fourth copy, and never `.date()` a
  tz-aware index.
- **Live lane only.** `_scan_one` checks staleness only when it is given
  `now`, which only `scan_run._scan_ticker` passes. Replay, outlook, the
  extra-candidate lane and the perf script pass none and never skip. Do not
  default `now` to the wall clock.
- **Every test runs with `STALE_FRAME_GUARD=off` and `FRESHNESS_BY_DATE=off`**
  (`tests/conftest.py::_pin_dotenv_settings`), because the live-lane scan
  tests feed `make_ohlcv` frames dated 2024. A new test of the guard or
  the refresher's date rule sets the switch itself with `monkeypatch`. If a
  new live-lane test "finds no items", the pin was undone (`config.reload()`).
- **A stale skip is not a data-quality failure.** It never feeds the E47
  `data_fail_frac` kill switch. Its one alarm is the ops notice
  (`ops_watch.check_stale_frames`, two scans above `STALE_FRAME_ALERT_PCT`).
  Open trades on the ticker are still monitored.
- **`data_refresh.is_stale(date_check=True)`** reads one CSV tail line for
  daily files only. The admin watchlist keeps `date_check=False`, so a page
  view never reads a tail and never fetches. After 3 empty replies in a row on
  a date-stale file (`empty_replies` in the pair's state record), the date
  rule backs off to the daily cadence.
- **Rollback without a redeploy:** `STALE_FRAME_GUARD=log` (log, keep
  scanning) and/or `FRESHNESS_BY_DATE=off` via `env_set.py`. Mirror the change
  into the repo.
- **Quality score at the plan's price.** `trigger_distance_pct` is measured
  at the price the plan is built at. `trigger_distance_bar_pct` on the plan
  document is the frame-close distance, kept so the change stays measurable.
  Neither one gates posting.
```

- [ ] **Step 3: Mirror it in `AGENTS.md`**

In the `known-traps.md` bullet, after "the v245 analysis prefix cache (`ANALYSIS_CACHE`)", add: `, the v271 stale daily frame guard (one rule in `freshness_dates`, live lane only, tests pin `STALE_FRAME_GUARD`/`FRESHNESS_BY_DATE` off)`. Keep the bullet's line wrapping style.

- [ ] **Step 4: Run the mirror test**

Run: `python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py`
Expected: PASS. If it reports drift, run `python scripts/dev/sync_codex.py` and re-run.

- [ ] **Step 5: Commit**

```bash
git add docs/claude/known-traps.md AGENTS.md
git commit -m "docs(v271): known traps for the stale daily frame guard"
```

