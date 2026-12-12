# v271 — Plan data freshness, part 1: detection (V271-1..V271-5)

**Spec:** [2026-12-11-v271-plan-data-freshness-design.md](../specs/2026-12-11-v271-plan-data-freshness-design.md)
**Index:** [2026-12-11-v271-plan-data-freshness_0-index.md](2026-12-11-v271-plan-data-freshness_0-index.md) — Global Constraints, Review Focus, Parallelisation and the ledger live there.

# Phase 1 — Foundations

### Task V271-1: Config keys and the test-session pin

**Model:** sonnet — copied config-schema pattern, but the conftest pin changes every scan test's environment

**Files:**
- Modify: `swingbot/config.py` (four `Field`s after `EMPTY_SYMBOLS_ALERT_PCT`, `_MODE_VALUES`, `_MODE_FALLBACK`)
- Modify: `.env.example` (after the `EMPTY_SYMBOLS_ALERT_PCT=5` line)
- Modify: `tests/conftest.py::_pin_dotenv_settings`
- Create: `tests/test_config_v271_keys.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `config.STALE_FRAME_GUARD` (`"on"`/`"log"`/`"off"`, default `"on"`, a typo falls back to `"on"`), `config.STALE_FRAME_ALERT_PCT` (int, default 10), `config.FRESHNESS_BY_DATE` (`"on"`/`"off"`, default `"on"`, a typo falls back to `"on"`), `config.EMPTY_REPLY_RETRY_MINUTES` (int, default 30). Every test session starts with `STALE_FRAME_GUARD == "off"` and `FRESHNESS_BY_DATE == "off"`.

- [ ] **Step 1: Write the failing test** `tests/test_config_v271_keys.py`

```python
"""v271: plan data freshness switches (spec § 1, § 2, Rollout)."""
import pytest

from swingbot import config
from tests._contracts import registry_params
from tests._contracts.config_key_default_cast_contract import ConfigKeyDefaultCastContract
from tests._contracts.config_key_env_example_contract import ConfigKeyEnvExampleContract

#: attr -> (type, default), in FIELDS order. Key == attr.
V271_FIELDS = {
    "STALE_FRAME_GUARD": ("select", "on"),
    "STALE_FRAME_ALERT_PCT": ("number", "10"),
    "FRESHNESS_BY_DATE": ("select", "on"),
    "EMPTY_REPLY_RETRY_MINUTES": ("number", "30"),
}
CAST_DEFAULTS = {"STALE_FRAME_GUARD": "on", "STALE_FRAME_ALERT_PCT": 10,
                 "FRESHNESS_BY_DATE": "on", "EMPTY_REPLY_RETRY_MINUTES": 30}


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


@pytest.mark.parametrize("attr", sorted(V271_FIELDS))
def test_field_is_a_hot_reloadable_data_sources_knob(attr):
    field = _field(attr)
    kind, default = V271_FIELDS[attr]
    assert (field.key, field.section, field.type, field.default) == (
        attr, "Data Sources", kind, default)
    assert field.hot_reloadable is True
    assert field.sensitive is False
    assert attr not in config.searchable_attrs()
    assert "v271" in field.help


def test_fields_sit_together_after_the_provider_alert_keys():
    attrs = [f.attr for f in config.FIELDS]
    start = attrs.index("EMPTY_SYMBOLS_ALERT_PCT") + 1
    assert attrs[start:start + len(V271_FIELDS)] == list(V271_FIELDS)


def test_guard_modes_and_a_typo_lands_on_the_shipped_default():
    field = _field("STALE_FRAME_GUARD")
    assert [value for value, _label in field.options] == ["on", "log", "off"]
    assert config._MODE_VALUES["STALE_FRAME_GUARD"] == ("on", "log", "off")
    assert config._MODE_FALLBACK["STALE_FRAME_GUARD"] == "on"
    assert config._cast(field, "LOG") == "log"
    assert config._cast(field, "offf") == "on"


def test_freshness_modes_and_a_typo_lands_on_the_shipped_default():
    field = _field("FRESHNESS_BY_DATE")
    assert [value for value, _label in field.options] == ["on", "off"]
    assert config._MODE_VALUES["FRESHNESS_BY_DATE"] == ("on", "off")
    assert config._MODE_FALLBACK["FRESHNESS_BY_DATE"] == "on"
    assert config._cast(field, "nope") == "on"


@pytest.mark.parametrize("attr, lo, hi", [("STALE_FRAME_ALERT_PCT", 1, 100),
                                          ("EMPTY_REPLY_RETRY_MINUTES", 5, 720)])
def test_number_bounds(attr, lo, hi):
    field = _field(attr)
    assert (field.min, field.max) == (lo, hi)


def test_the_test_session_runs_with_both_switches_off():
    # tests/conftest.py::_pin_dotenv_settings: the live-lane scan tests feed
    # old-dated make_ohlcv frames; the guard and refresher tests switch on.
    assert config.STALE_FRAME_GUARD == "off"
    assert config.FRESHNESS_BY_DATE == "off"


class TestConfigKeyDefaultCastContract(ConfigKeyDefaultCastContract):
    @pytest.fixture(params=registry_params(sorted(V271_FIELDS)))
    def default_cast(self, request):
        return (request.param, CAST_DEFAULTS[request.param])


class TestConfigKeyEnvExampleContract(ConfigKeyEnvExampleContract):
    @pytest.fixture(params=registry_params(sorted(V271_FIELDS)))
    def env_line(self, request):
        return f"{request.param}={V271_FIELDS[request.param][1]}"
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/test_config_v271_keys.py`
Expected: FAIL — `StopIteration` in `_field` (no such field).

- [ ] **Step 3: Add the four fields, the mode entries and the pin**

In `swingbot/config.py`, directly after the `EMPTY_SYMBOLS_ALERT_PCT` `Field`, add a `# v271: plan data freshness (spec § 1, § 2).` comment and four `Field`s in the ledger's order, section `"Data Sources"`. Copy the `PROVIDER_FALLBACK_ALERT_PCT` shape for the numbers and the `MARKETDATA_ASYNC` shape for the selects:

| key | type | default | options / bounds | label | help (must contain "v271") |
|---|---|---|---|---|---|
| `STALE_FRAME_GUARD` | select | `on` | `["on", "log", "off"]` | `Stale daily frame guard (live scan)` | v271. on: the live scan skips new signals for a ticker whose daily frame misses a session it should contain (open trades are still monitored). log: log it, scan anyway. off: no check. |
| `STALE_FRAME_ALERT_PCT` | number | `10` | min 1, max 100, step 1 | `Ops alert: stale daily frames above (%)` | v271. Two scans in a row with more than this share of tickers on a stale daily frame post one ops-channel notice, and one when a scan is back under. |
| `FRESHNESS_BY_DATE` | select | `on` | `["on", "off"]` | `Refresher: judge daily files by data date` | v271. on: the hourly refresher and the scan's legacy cache gate also treat a daily file whose last bar misses a session as stale, so an empty provider reply no longer makes it look fresh. off: mtime only. |
| `EMPTY_REPLY_RETRY_MINUTES` | number | `30` | min 5, max 720, step 5 | `Refresher: retry a date-stale daily file after (min)` | v271. A daily file missing a session is asked again after this many minutes; after 3 empty replies in a row it waits the normal daily cadence. |

Register `"STALE_FRAME_GUARD": ("on", "log", "off")` and `"FRESHNESS_BY_DATE": ("on", "off")` in `_MODE_VALUES`, and `"STALE_FRAME_GUARD": "on", "FRESHNESS_BY_DATE": "on"` in `_MODE_FALLBACK`: a typo must land on the shipped protection, not switch it off.

In `.env.example`, after `EMPTY_SYMBOLS_ALERT_PCT=5`:

```text
# v271: plan data freshness. Rollback without a redeploy: STALE_FRAME_GUARD=log
# and/or FRESHNESS_BY_DATE=off (env_set.py, then mirror the change into the repo).
STALE_FRAME_GUARD=on
STALE_FRAME_ALERT_PCT=10
FRESHNESS_BY_DATE=on
EMPTY_REPLY_RETRY_MINUTES=30
```

In `tests/conftest.py::_pin_dotenv_settings`, after the v259 intraday lines, add:

```python
    # v271: about 39 test files drive the live scan lane with old-dated
    # make_ohlcv frames, and the live lane passes `now`, so the stale-frame
    # guard would skip every ticker. The refresher's date rule would likewise
    # re-mark fixture files stale. Off for every test; the v271 guard and
    # refresher tests switch them on themselves.
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", "off")
    monkeypatch.setattr(config, "FRESHNESS_BY_DATE", "off")
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/test_config_v271_keys.py`
Expected: PASS (all).
Run: `python scripts/dev/testrun.py suite config`
Expected: `0 failed` (the schema-wide contract tests, e.g. section/ordering and `.env.example` coverage, see the new keys).

- [ ] **Step 5: Commit**

```bash
git add swingbot/config.py .env.example tests/conftest.py tests/test_config_v271_keys.py
git commit -m "feat(v271): stale frame guard and date freshness config keys"
```

### Task V271-2: Shared staleness helper (`freshness_dates`)

**Model:** opus — no-lookahead territory: the one definition of "stale" every lane shares, with a truncation invariant

**Files:**
- Create: `swingbot/core/marketdata/freshness_dates.py`
- Create: `tests/marketdata/test_freshness_dates.py` (suite `market-data`)

**Interfaces:**
- Consumes: `swingbot.core.market.session.nyse_calendar()` (`SessionCalendar.sessions(start, end) -> list[date]`, frozen 2018-01-01..2030-12-31), `session.market_today(now: datetime) -> date`, `swingbot.core.marketdata.providers.base.is_alpaca_eligible(ticker) -> bool`.
- Produces (used by V271-3, V271-4, V271-6, V271-7):
  - `NON_US_TOLERANCE_SESSIONS = 3`
  - `as_of_date(as_of: date | datetime) -> date`: an aware `datetime` goes through `session.market_today(as_of)`. A naive `datetime` is taken as New York wall time (`.date()`). A `date` is returned as is. Check `datetime` before `date`, because it is a subclass.
  - `expected_session(as_of) -> date | None`: the last NYSE session strictly before `as_of_date(as_of)`, searched over the 14 calendar days before. None outside the calendar.
  - `bar_date(ts: pd.Timestamp) -> date`: a tz-aware stamp is converted to `America/New_York` first; a naive stamp is already a market date.
  - `last_bar_date(df) -> date | None`: None for None, an empty frame or a non-`DatetimeIndex`.
  - `date_is_stale(last: date, as_of, *, us_listed: bool) -> bool`
  - `frame_is_stale(df, as_of, *, us_listed: bool) -> bool`
  - `stale_dates(ticker: str, df, as_of) -> tuple[date, date] | None`: `(last, expected)` when stale, else None. `us_listed = is_alpaca_eligible(ticker)`.

- [ ] **Step 1: Write the failing tests** `tests/marketdata/test_freshness_dates.py`

```python
"""v271 § 0: one staleness definition for telemetry, crawl warning, scan guard and refresher."""
import datetime as dt

import pandas as pd
import pytest

from swingbot.core.marketdata import freshness_dates as fd

TUE_AFTER_MLK = dt.date(2026, 1, 20)      # Mon 2026-01-19 is an NYSE holiday
FRI = dt.date(2026, 1, 16)


def _frame(*days, tz=None):
    index = pd.DatetimeIndex([pd.Timestamp(d) for d in days])
    if tz:
        index = index.tz_localize(tz)
    return pd.DataFrame({"Close": [1.0] * len(index)}, index=index)


def test_expected_session_skips_the_holiday_and_the_weekend():
    assert fd.expected_session(TUE_AFTER_MLK) == FRI
    assert fd.expected_session(dt.date(2026, 1, 24)) == dt.date(2026, 1, 23)   # Saturday
    assert fd.expected_session(dt.date(2026, 1, 25)) == dt.date(2026, 1, 23)   # Sunday


def test_expected_session_reads_the_new_york_date_of_an_aware_moment():
    # 03:00 UTC on the 21st is 22:00 ET on the 20th
    as_of = dt.datetime(2026, 1, 21, 3, 0, tzinfo=dt.timezone.utc)
    assert fd.as_of_date(as_of) == TUE_AFTER_MLK
    assert fd.expected_session(as_of) == FRI


def test_expected_session_is_none_outside_the_frozen_calendar():
    assert fd.expected_session(dt.date(2035, 6, 5)) is None


def test_a_fresh_us_frame_is_not_stale():
    assert not fd.frame_is_stale(_frame("2026-01-15", "2026-01-16"), TUE_AFTER_MLK, us_listed=True)


def test_one_session_behind_is_stale_for_a_us_listing():
    assert fd.frame_is_stale(_frame("2026-01-14", "2026-01-15"), TUE_AFTER_MLK, us_listed=True)
    assert fd.stale_dates("AAPL", _frame("2026-01-15"), TUE_AFTER_MLK) == (dt.date(2026, 1, 15), FRI)


def test_weekend_and_holiday_scans_never_mark_friday_stale():
    friday = _frame("2026-01-15", "2026-01-16")
    for day in (dt.date(2026, 1, 17), dt.date(2026, 1, 18), dt.date(2026, 1, 19), TUE_AFTER_MLK):
        assert not fd.frame_is_stale(friday, day, us_listed=True), day


def test_after_close_the_session_that_just_closed_may_still_be_missing():
    # 17:00 ET on Wednesday the 21st: the 21st's bar is not required yet
    as_of = dt.datetime(2026, 1, 21, 22, 0, tzinfo=dt.timezone.utc)
    assert not fd.frame_is_stale(_frame("2026-01-16", "2026-01-20"), as_of, us_listed=True)


@pytest.mark.parametrize("last, stale", [("2026-01-13", False), ("2026-01-12", True)])
def test_non_us_listing_gets_three_sessions_of_tolerance(last, stale):
    # sessions after the 13th up to the 16th: 14, 15, 16 -> 3, not stale; after the 12th -> 4
    assert fd.frame_is_stale(_frame(last), TUE_AFTER_MLK, us_listed=False) is stale


@pytest.mark.parametrize("ticker, us", [("SAP.DE", False), ("EURUSD=X", False), ("GC=F", False)])
def test_stale_dates_uses_the_non_us_rule_for_non_us_tickers(ticker, us):
    assert fd.stale_dates(ticker, _frame("2026-01-13"), TUE_AFTER_MLK) is None


def test_utc_midnight_index_is_read_as_the_new_york_date():
    frame = _frame("2026-01-16 00:00", tz="UTC")     # 19:00 ET on the 15th
    assert fd.last_bar_date(frame) == dt.date(2026, 1, 15)
    assert fd.frame_is_stale(frame, TUE_AFTER_MLK, us_listed=True)
    assert not fd.frame_is_stale(_frame("2026-01-16 21:00", tz="UTC"), TUE_AFTER_MLK, us_listed=True)


def test_empty_none_and_non_datetime_frames_are_never_stale():
    assert not fd.frame_is_stale(None, TUE_AFTER_MLK, us_listed=True)
    assert not fd.frame_is_stale(_frame(), TUE_AFTER_MLK, us_listed=True)
    assert not fd.frame_is_stale(pd.DataFrame({"Close": [1.0]}), TUE_AFTER_MLK, us_listed=True)
    assert fd.last_bar_date(None) is None


def test_outside_the_calendar_nothing_is_stale():
    assert not fd.frame_is_stale(_frame("2034-01-02"), dt.date(2035, 6, 5), us_listed=True)


def test_verdict_ignores_bars_after_as_of_truncation_invariant():
    # A gapped frame: bars stop on the 13th, resume on the 26th.
    days = list(pd.bdate_range("2026-01-02", "2026-01-13")) + list(pd.bdate_range("2026-01-26", "2026-02-06"))
    full = _frame(*days)
    for as_of in pd.bdate_range("2026-01-05", "2026-02-06"):
        day = as_of.date()
        cut = full.loc[: pd.Timestamp(day)]
        for us in (True, False):
            assert fd.frame_is_stale(cut, day, us_listed=us) == fd.frame_is_stale(full, day, us_listed=us), (day, us)
    assert fd.frame_is_stale(full, dt.date(2026, 1, 16), us_listed=True)   # the gap is seen, not the future bars

```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_freshness_dates.py`
Expected: FAIL — `ImportError: cannot import name 'freshness_dates'`.

- [ ] **Step 3: Create `swingbot/core/marketdata/freshness_dates.py`**

Import `datetime as dt`, `bisect`, `pandas as pd`, `nyse_calendar` and `market_today` from `swingbot.core.market.session`, and `is_alpaca_eligible` from `swingbot.core.marketdata.providers.base`. Check with `python -c "import swingbot.core.marketdata.freshness_dates"` that the import closes no cycle. Module docstring: § 0's definition, and the line "Callers pass `as_of`; this module never reads the clock."

The no-lookahead rule (the truncation test) is the only part the signatures leave open:

```python
_MARKET_TZ = "America/New_York"


def _last_on_or_before(df, day: dt.date) -> dt.date | None:
    """The last bar dated on or before `day` (New York dates). Bars after
    `day` are ignored, so a historical `as_of` never sees the future."""
    last = last_bar_date(df)
    if last is None or last <= day:
        return last
    dates = [bar_date(ts) for ts in df.index]
    i = bisect.bisect_right(dates, day)
    return dates[i - 1] if i else None


def date_is_stale(last: dt.date, as_of, *, us_listed: bool) -> bool:
    expected = expected_session(as_of)
    if expected is None or last >= expected:
        return False
    if us_listed:
        return True
    lag = len(nyse_calendar().sessions(last + dt.timedelta(days=1), expected))
    return lag > NON_US_TOLERANCE_SESSIONS


def frame_is_stale(df, as_of, *, us_listed: bool) -> bool:
    last = _last_on_or_before(df, as_of_date(as_of))
    return last is not None and date_is_stale(last, as_of, us_listed=us_listed)
```

`stale_dates` computes `last` the same way (`_last_on_or_before`) and returns `(last, expected_session(as_of))` when `date_is_stale` holds. `last_bar_date` guards `df is None or df.empty or not isinstance(df.index, pd.DatetimeIndex)` before reading `df.index[-1]`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_freshness_dates.py`
Expected: PASS. If `is_alpaca_eligible` treats one of the non-US parametrised tickers as US, fix the parameter, not the rule. Name the case in your report.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new offender.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/marketdata/freshness_dates.py tests/marketdata/test_freshness_dates.py
git commit -m "feat(v271): shared daily-frame staleness helper"
```

### Task V271-3: Telemetry and the crawl warning on the shared helper

**Model:** sonnet — a behaviour-preserving swap onto V271-2's helper inside two scanning modules, plus one new row field

**Files:**
- Modify: `swingbot/core/scanning/telemetry.py` (`_previous_session`, `_last_bar_date`, `_is_stale`, `_stale_count`, `provider_health`)
- Modify: `swingbot/core/scanning/fetch.py` (`_delta_chunk`, `_previous_session`, `_warn_if_stale`)
- Modify: `tests/scanning/test_provider_health.py`
- Create: `tests/scanning/test_stale_crawl_warning.py`

**Interfaces:**
- Consumes: `freshness_dates.stale_dates(ticker, df, as_of) -> tuple[date, date] | None`, `freshness_dates.expected_session(as_of) -> date | None` (V271-2).
- Produces: `telemetry.provider_health(tickers, frames, data_sources, price_sources, today)` returns six fields. `"stale_symbols"` stays `int | None`, and the new `"stale_frame_tickers"` is a sorted `list[str]` (`[]` when the calendar cannot say). V271-5 reads both. `fetch._warn_if_stale(ticker: str, df, as_of: date) -> None`.
- Removed: `telemetry._previous_session`, `telemetry._last_bar_date`, `telemetry._is_stale`, `telemetry._stale_count`, `fetch._previous_session` (`git grep` shows no other caller; `benchmarks._previous_session` stays, it is not a freshness check).

- [ ] **Step 1: Write the failing tests**

In `tests/scanning/test_provider_health.py`, change `test_the_fields_are_json_ready`'s key set to include `"stale_frame_tickers"`, and append:

```python
def test_stale_frame_tickers_lists_the_stale_names_sorted():
    frames = {"MSFT": _frame("2026-01-14", "2026-01-15"), "AAPL": _frame("2026-01-15"),
              "NVDA": _frame("2026-01-16"), "ZERO": None}
    health = _health(frames)
    assert health["stale_frame_tickers"] == ["AAPL", "MSFT"]
    assert health["stale_symbols"] == 2


def test_a_non_us_listing_gets_the_shared_three_session_tolerance():
    # The 13th is 3 sessions before the 16th: tolerated for SAP.DE, stale for AAPL.
    frames = {"SAP.DE": _frame("2026-01-13"), "AAPL": _frame("2026-01-13")}
    assert _health(frames)["stale_frame_tickers"] == ["AAPL"]


def test_outside_the_calendar_the_list_is_empty_and_the_count_unknown():
    health = _health({"A": _frame("2031-05-30")}, today=dt.date(2031, 6, 2))
    assert (health["stale_symbols"], health["stale_frame_tickers"]) == (None, [])
```

Create `tests/scanning/test_stale_crawl_warning.py`:

```python
"""v271 § 0: the delta crawl's stale warning reads the shared helper (tz-safe, non-US tolerance)."""
import datetime as dt
import logging

import pandas as pd

from swingbot.core.scanning import fetch

TUE_AFTER_MLK = dt.date(2026, 1, 20)


def _frame(*stamps, tz=None):
    index = pd.DatetimeIndex([pd.Timestamp(s) for s in stamps])
    if tz:
        index = index.tz_localize(tz)
    return pd.DataFrame({"Close": [1.0] * len(index)}, index=index)


def _warnings(caplog):
    return [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]


def test_a_us_frame_one_session_behind_is_warned(caplog):
    with caplog.at_level(logging.WARNING, logger=fetch.log.name):
        fetch._warn_if_stale("AAPL", _frame("2026-01-15"), TUE_AFTER_MLK)
    assert any("AAPL" in m and "2026-01-15" in m and "2026-01-16" in m for m in _warnings(caplog))


def test_a_non_us_frame_within_three_sessions_is_not_warned(caplog):
    with caplog.at_level(logging.WARNING, logger=fetch.log.name):
        fetch._warn_if_stale("SAP.DE", _frame("2026-01-13"), TUE_AFTER_MLK)
    assert _warnings(caplog) == []


def test_a_utc_stamped_bar_is_read_as_its_new_york_date(caplog):
    # 21:00 UTC on the 16th is 16:00 ET on the 16th: fresh (the old .date() path agreed;
    # 00:00 UTC on the 16th is the 15th in New York: stale, which .date() missed).
    with caplog.at_level(logging.WARNING, logger=fetch.log.name):
        fetch._warn_if_stale("AAPL", _frame("2026-01-16 21:00", tz="UTC"), TUE_AFTER_MLK)
        assert _warnings(caplog) == []
        fetch._warn_if_stale("AAPL", _frame("2026-01-16 00:00", tz="UTC"), TUE_AFTER_MLK)
    assert len(_warnings(caplog)) == 1


def test_a_cold_fetched_frame_is_never_warned(caplog):
    frame = _frame("2026-01-12")
    frame.attrs["source"] = "alpaca"
    with caplog.at_level(logging.WARNING, logger=fetch.log.name):
        fetch._warn_if_stale("AAPL", frame, TUE_AFTER_MLK)
    assert _warnings(caplog) == []
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_provider_health.py`
Expected: FAIL — `KeyError: 'stale_frame_tickers'` and the key-set assertion.
Run: `python scripts/dev/testrun.py file tests/scanning/test_stale_crawl_warning.py`
Expected: FAIL — `_warn_if_stale` still compares against a `previous` date (the date passed is treated as the previous session, so the tolerance and tz cases fail).

- [ ] **Step 3: Implement**

`telemetry.py`: delete the four private helpers and add
`_stale_tickers(tickers: list, frames: dict, today: dt.date) -> list[str] | None`.
It returns None when `freshness_dates.expected_session(today)` is None, and
otherwise `sorted(t for t in tickers if freshness_dates.stale_dates(t, frames.get(t), today))`.
`provider_health` computes it once and returns
`"stale_symbols": None if stale is None else len(stale)` and
`"stale_frame_tickers": stale or []`. Update its docstring's
`stale_symbols` bullet: "frames whose last bar misses a session they should
contain (`freshness_dates`, § 0 of v271), `stale_frame_tickers` names them;
the stale-frame ops notice (v271) reads both". Drop the `nyse_calendar` and
`_MARKET_TZ` imports if nothing else uses them (`git grep -n` in the file).

`fetch.py`: `_warn_if_stale(ticker, df, as_of)` keeps its early return for
`df.empty or df.attrs.get("source")`, then calls `freshness_dates.stale_dates(ticker, df, as_of)`.
On a hit it logs the existing warning text with `(last, expected)` from the
tuple. Its docstring keeps "A window miss serves the cached frame with no
age limit (D3)" and adds that the scan guard (v271) acts on the same verdict.
`_delta_chunk` passes `daily_delta._today_ny()` as `as_of`. Delete
`fetch._previous_session`, and drop the `session`/`timedelta` imports only if
unused.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_provider_health.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_stale_crawl_warning.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_crawl_delta_path.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_ops_health.py`
Expected: all PASS (the admin panel and `_PROVIDER_KEYS` still read an int `stale_symbols`).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/telemetry.py swingbot/core/scanning/fetch.py tests/scanning/test_provider_health.py tests/scanning/test_stale_crawl_warning.py
git commit -m "refactor(v271): telemetry and crawl warning share one staleness rule"
```

# Phase 2 — Live scan guard and its alarm

### Task V271-4: Stale frame guard on the live scan lane

**Model:** opus — changes `_scan_one` (complexity 35) and `_sync_run_scan` (90) in no-lookahead territory; behaviour-preserving extraction plus a new skip

**Files:**
- Modify: `swingbot/core/scanning/analyze.py` (`_scan_one`'s E12 liquidity and E16 data-quality screens move into a helper; two new helpers)
- Modify: `swingbot/core/scanning/scan_run.py` (`_stale_skipped`, one key in the telemetry row literal of `_sync_run_scan`)
- Create: `tests/scanning/test_stale_frame_guard.py`

**Interfaces:**
- Consumes: `config.STALE_FRAME_GUARD` (V271-1); `freshness_dates.stale_dates(ticker, df, as_of) -> tuple[date, date] | None` (V271-2).
- Produces:
  - `analyze._stale_frame(ticker: str, df, now) -> tuple[date, date] | None` returns `(last, expected)` only when `now is not None`, the mode is `"on"` and the frame is stale. In `"log"` mode it logs a WARNING and returns None.
  - `analyze._new_signal_skip_reason(ticker: str, df, stats: dict, now) -> str | None` checks E12, then E16 (sets `stats["data_quality_failed"] = True`), then the stale frame (sets `stats["stale_frame"] = True`). It returns the log reason.
  - `analyze._skip_new_signals(ticker, df, horizons_to_scan, progress, stats, now) -> bool` logs `"%s: skipping new-signal scan -- %s"`, advances `progress.done += max(1, len(horizons_to_scan))` and returns True on a skip.
  - `scan_run._stale_skipped(tickers: list, per_ticker_results: list) -> list[str]` gives the tickers whose per-ticker stats carry `stale_frame`, sorted.
  - The telemetry row gains `"stale_skipped": list[str]` (V271-5's notice does not read it; the Results section does).

- [ ] **Step 1: Write the failing tests** `tests/scanning/test_stale_frame_guard.py`

```python
"""v271 § 1: the stale daily frame guard runs on the live lane only, skips new signals,
keeps monitoring, never feeds the E47 data-quality kill switch."""
import datetime as dt
import logging

import numpy as np
import pandas as pd
import pytest

import swingbot.config as config
from swingbot.core.scanning import analyze, dedup, engine, fetch, runstate, scan_run
from swingbot.core.scanning.engine import ScanProgress
from swingbot.core.tracking.performance import TradeLog
from tests.helpers import make_ohlcv
from tests.store_seed import seed_store

NOW = dt.datetime(2026, 1, 20, 15, 0, tzinfo=dt.timezone.utc)   # Tue after MLK; expected = Fri 16th
SAT = dt.datetime(2026, 1, 24, 15, 0, tzinfo=dt.timezone.utc)


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    seed_store("account", {"balance": 10000.0, "risk_pct": 1.0, "max_position_pct": 20.0,
                           "sizing_mode": "risk_pct",
                           "balance_history": [{"ts": "2026-08-01T00:00:00+00:00", "balance": 10000.0}]})


def _ending(day: str, n: int = 60) -> pd.DataFrame:
    df = make_ohlcv([100.0] * n)
    df.index = pd.bdate_range(end=day, periods=n)
    return df


@pytest.mark.parametrize("mode", ["on", "log"])
def test_no_now_never_skips_replay_and_outlook_lanes(monkeypatch, mode):
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", mode)
    assert analyze._stale_frame("AAPL", _ending("2025-06-02"), None) is None


def test_off_mode_never_checks(monkeypatch):
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", "off")
    assert analyze._stale_frame("AAPL", _ending("2025-06-02"), NOW) is None


def test_on_mode_returns_last_and_expected(monkeypatch):
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", "on")
    assert analyze._stale_frame("AAPL", _ending("2026-01-15"), NOW) == (dt.date(2026, 1, 15), dt.date(2026, 1, 16))
    assert analyze._stale_frame("AAPL", _ending("2026-01-16"), NOW) is None
    assert analyze._stale_frame("AAPL", _ending("2026-01-23"), SAT) is None      # weekend scan


def test_log_mode_logs_and_does_not_skip(monkeypatch, caplog):
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", "log")
    with caplog.at_level(logging.WARNING, logger=analyze.log.name):
        assert analyze._stale_frame("AAPL", _ending("2026-01-15"), NOW) is None
    assert any("AAPL" in r.getMessage() and "STALE_FRAME_GUARD=log" in r.getMessage() for r in caplog.records)


def test_skip_sets_stale_frame_advances_progress_and_not_data_quality(monkeypatch, caplog):
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", "on")
    monkeypatch.setattr(analyze.universe, "liquidity_reason", lambda df, symbol=None: None)
    monkeypatch.setattr(analyze.universe, "data_quality_issues", lambda df, symbol: [])
    stats, progress = {"data_quality_failed": False}, ScanProgress()
    with caplog.at_level(logging.INFO, logger=analyze.log.name):
        assert analyze._skip_new_signals("AAPL", _ending("2026-01-15"), ["2w", "4w"], progress, stats, NOW)
    assert stats == {"data_quality_failed": False, "stale_frame": True}
    assert progress.done == 2
    assert ("AAPL: skipping new-signal scan -- stale daily frame (last bar 2026-01-15, expected 2026-01-16)"
            in [r.getMessage() for r in caplog.records])


def test_a_fresh_frame_is_not_skipped_and_stats_stay_untouched(monkeypatch):
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", "on")
    monkeypatch.setattr(analyze.universe, "liquidity_reason", lambda df, symbol=None: None)
    monkeypatch.setattr(analyze.universe, "data_quality_issues", lambda df, symbol: [])
    stats = {"data_quality_failed": False}
    assert not analyze._skip_new_signals("AAPL", _ending("2026-01-16"), ["4w"], None, stats, NOW)
    assert stats == {"data_quality_failed": False}


def test_data_quality_still_wins_over_the_stale_check(monkeypatch):
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", "on")
    monkeypatch.setattr(analyze.universe, "liquidity_reason", lambda df, symbol=None: None)
    monkeypatch.setattr(analyze.universe, "data_quality_issues", lambda df, symbol: ["frozen feed"])
    stats = {"data_quality_failed": False}
    assert analyze._skip_new_signals("AAPL", _ending("2026-01-15"), ["4w"], None, stats, NOW)
    assert stats == {"data_quality_failed": True}


def test_stale_skipped_lists_the_flagged_tickers_sorted():
    results = [{"stale_frame": True}, None, {"data_quality_failed": True}, {"stale_frame": True}]
    assert scan_run._stale_skipped(["MSFT", "X", "Y", "AAPL"], results) == ["AAPL", "MSFT"]


def _structured_df():
    rng = np.random.RandomState(7)
    trend = list(100 * np.cumprod(1 + rng.normal(0.002, 0.01, 120)))
    box = [trend[-1] * (1 + 0.05 * np.sin(i / 4)) for i in range(60)]
    return make_ohlcv(trend + box)        # dated from 2024-01-02: stale against the live clock


def _run_live_scan(monkeypatch, mode):
    monkeypatch.setattr(config, "STALE_FRAME_GUARD", mode)
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "shadow")
    df = _structured_df()
    monkeypatch.setattr(scan_run, "load_watchlist", lambda: ["TEST"])
    monkeypatch.setattr(fetch, "get_daily_data", lambda t, period=None: df.copy() if t == "TEST" else None)
    monkeypatch.setattr(runstate, "is_stop_requested", lambda: False)
    log_ = TradeLog()
    for mod in (engine, scan_run, analyze):
        monkeypatch.setattr(mod, "trade_log", log_)
    monitored, rows, captured = [], [], {}
    real_update = log_.update_open_trades
    monkeypatch.setattr(log_, "update_open_trades",
                        lambda t, d, live_price=None: monitored.append(t) or real_update(t, d, live_price=live_price))
    monkeypatch.setattr(scan_run.telemetry, "log_scan_telemetry", lambda stats, path=None: rows.append(stats))
    monkeypatch.setattr(dedup, "dedup_scan_items", lambda items: captured.setdefault("items", list(items)) and [])
    engine._sync_run_scan("4w", require_confirmation=False, progress=None, min_confluence=0)
    return monitored, rows[-1], captured.get("items", [])


def test_live_scan_skips_a_stale_ticker_but_still_monitors_it(monkeypatch, stub_batch_fetch):
    monitored, row, items = _run_live_scan(monkeypatch, "on")
    assert monitored == ["TEST"]
    assert items == []
    assert row["stale_skipped"] == ["TEST"]
    assert row["data_skips"] == 0                   # not fed to the E47 kill switch
    assert row["stale_symbols"] == 1                # the pre-v271 count field, same value


@pytest.mark.parametrize("mode", ["log", "off"])
def test_log_and_off_modes_still_build_signals(monkeypatch, stub_batch_fetch, mode):
    monitored, row, items = _run_live_scan(monkeypatch, mode)
    assert monitored == ["TEST"] and items, "the fixture builds real scenarios when not skipped"
    assert row["stale_skipped"] == []
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_stale_frame_guard.py`
Expected: FAIL — `AttributeError: module ... has no attribute '_stale_frame'`.

- [ ] **Step 3: Implement**

In `analyze.py`, import `freshness_dates` from `swingbot.core.marketdata`. Write the three helpers next to `_scan_one`, per the Interfaces block. `_stale_frame` reads `config.STALE_FRAME_GUARD` on each call. Its log-mode line is
`log.warning("%s: stale daily frame (last bar %s, expected %s) -- STALE_FRAME_GUARD=log, scanning anyway", ticker, last, expected)`.
In `_new_signal_skip_reason`, the reasons are rendered exactly as today's log lines rendered them: the liquidity reason verbatim; `"data quality: " + "; ".join(issues)`; `f"stale daily frame (last bar {last}, expected {expected})"`.

In `_scan_one`, replace the whole block from `illiquid_reason = universe.liquidity_reason(...)` through the data-quality `return stats` (keep `bars_available = len(df)` and every comment that explains the ordering, especially the one placing monitoring before the screens) with:

```python
    if _skip_new_signals(ticker, df, horizons_to_scan, progress, stats, now):
        return stats
```

`stats` keeps its literal: `stale_frame` is added only on a skip, so `tests/fixtures/scanning/v245_scan_one_golden.json` is unchanged. Do not regenerate it.

In `scan_run.py`, add `_stale_skipped` beside `_provider_health_fields`. In `_sync_run_scan`'s `scan_stats = {...}` literal, add `"stale_skipped": _stale_skipped(tickers, per_ticker_results),` after `"data_skips"`. First confirm that `tickers` at that point is the same list passed to `fetch.map_tickers` (it is not reassigned between, per `grep -n "tickers = " swingbot/core/scanning/scan_run.py`).

- [ ] **Step 4: Run the tests to verify they pass, and the gates**

Run: `python scripts/dev/testrun.py file tests/scanning/test_stale_frame_guard.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_v245_scan_one_golden.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_engine_v2_plans.py`
Run: `python scripts/dev/testrun.py file tests/scanning/test_scan_events.py`
Expected: all PASS. The golden and the illiquid-ticker test prove that the extraction changed nothing.
Run: `python scripts/dev/complexity_gate.py`
Expected: no regression. `_scan_one` drops below its baseline, and `_sync_run_scan` is unchanged (a dict entry adds no branch). If the gate reports a lower score, run `python scripts/dev/complexity_gate.py --update` to shrink the baseline.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/analyze.py swingbot/core/scanning/scan_run.py tests/scanning/test_stale_frame_guard.py complexity_baseline.json
git commit -m "feat(v271): live scan skips new signals on a stale daily frame"
```

### Task V271-5: Stale-frame ops notice

**Model:** sonnet — mirrors the v148 provider alert inside the commands layer; a pure truth table plus one wiring line

**Files:**
- Modify: `swingbot/commands/scanning/ops_watch.py` (beside `provider_verdict` / `_provider_check` / `check_provider_health`)
- Modify: `swingbot/commands/scanning/runstate.py` (beside `get/set_provider_alert_active`)
- Modify: `swingbot/commands/scanning/notices.py` (beside `provider_degraded_embed` / `provider_recovered_embed`)
- Modify: `swingbot/commands/scanning/loops.py::_session_scan_tick` (one line)
- Modify: `tests/scanning/test_ops_watch.py`, `tests/commands/test_presence_off_loop.py`, `tests/infra/test_silent_alerts_channel.py`

**Interfaces:**
- Consumes: `config.STALE_FRAME_ALERT_PCT` (V271-1). The row fields `stale_symbols: int | None`, `tickers: int` and `stale_frame_tickers: list[str]` come from V271-3; `stale_skipped: list[str]` comes from V271-4 and may be missing on older rows. `telemetry.recent_scan_telemetry(n) -> list` (scan rows only, oldest first).
- Produces:
  - `ops_watch.stale_frame_verdict(rows: list[dict], *, pct: float, alert_active: bool) -> str | None` returns `"alert"`, `"recover"` or None.
  - `async ops_watch.check_stale_frames(rows: list[dict] | None = None) -> str | None` never raises.
  - `runstate.get_stale_frame_alert_active() -> bool` and `runstate.set_stale_frame_alert_active(active: bool) -> None` use the heartbeat key `"stale_frame_alert_active"`. It is distinct from the scan-watchdog key `stale_alert_active`.
  - `notices.stale_frames_embed(row: dict, pct: float)` builds a `Kind.HEALTH_ALERT` embed titled `"stale daily frames"`. `notices.stale_frames_recovered_embed(row: dict)` builds a `Kind.HEALTH_RECOVERED` embed titled `"daily frames fresh again"`.

- [ ] **Step 1: Write the failing tests** (append to `tests/scanning/test_ops_watch.py`)

```python
# --- v271 § 1: stale daily frames -------------------------------------------------

STALE_OK = {"at": "2026-12-11T15:00:00+00:00", "tickers": 100, "stale_symbols": 3,
            "stale_frame_tickers": ["A", "B", "C"], "stale_skipped": ["A", "B", "C"]}
STALE_BAD = {**STALE_OK, "stale_symbols": 12,
             "stale_frame_tickers": [f"T{i:02d}" for i in range(12)], "stale_skipped": []}
STALE_NO_FIELD = {"at": "2026-12-11T15:00:00+00:00", "tickers": 100}
STALE_UNKNOWN = {**STALE_OK, "stale_symbols": None}


@pytest.mark.parametrize("rows, active, expected", [
    ([STALE_BAD], False, None),                       # one breaching row: no alert
    ([STALE_OK, STALE_BAD], False, None),
    ([STALE_BAD, STALE_BAD], False, "alert"),         # two in a row
    ([STALE_BAD, STALE_BAD], True, None),             # once per incident
    ([STALE_BAD, STALE_OK], True, "recover"),
    ([STALE_OK], True, "recover"),                    # recovery needs the newest row only
    ([STALE_OK, STALE_OK], False, None),
    ([STALE_BAD, STALE_NO_FIELD], True, None),        # rows without the field: neither
    ([STALE_NO_FIELD, STALE_BAD], False, None),
    ([STALE_BAD, STALE_UNKNOWN], True, None),
    ([], False, None),
    ([{**STALE_BAD, "tickers": 0}, {**STALE_BAD, "tickers": 0}], False, None),
])
def test_stale_frame_verdict(rows, active, expected):
    assert ops_watch.stale_frame_verdict(rows, pct=10, alert_active=active) == expected


def test_exactly_the_threshold_does_not_breach():
    at_ten = {**STALE_OK, "stale_symbols": 10}
    assert ops_watch.stale_frame_verdict([at_ten, at_ten], pct=10, alert_active=False) is None


def test_stale_frames_alert_once_then_recover_once(heartbeat, channel, monkeypatch):
    monkeypatch.setattr(config, "STALE_FRAME_ALERT_PCT", 10)
    assert asyncio.run(ops_watch.check_stale_frames([STALE_BAD, STALE_BAD])) == "alert"
    assert asyncio.run(ops_watch.check_stale_frames([STALE_BAD, STALE_BAD])) is None
    embed = channel.sent[0]["embed"]
    assert "stale daily frames" in embed.title
    assert "12 of 100" in embed.description
    assert "T00, T01" in embed.description and "T09" in embed.description
    assert "T10" not in embed.description and "+2 more" in embed.description
    assert heartbeat["stale_frame_alert_active"] is True
    assert "provider_alert_active" not in heartbeat

    assert asyncio.run(ops_watch.check_stale_frames([STALE_BAD, STALE_OK])) == "recover"
    assert "daily frames fresh again" in channel.sent[1]["embed"].title
    assert heartbeat["stale_frame_alert_active"] is False


def test_the_newest_two_scan_rows_are_read_when_none_are_given(heartbeat, channel, monkeypatch):
    monkeypatch.setattr(config, "STALE_FRAME_ALERT_PCT", 10)
    asked = []
    monkeypatch.setattr(telemetry, "recent_scan_telemetry",
                        lambda n=50, path=None: asked.append(n) or [STALE_BAD, STALE_BAD])
    assert asyncio.run(ops_watch.check_stale_frames()) == "alert"
    assert asked == [2]


def test_a_failing_stale_check_never_raises(heartbeat, channel, monkeypatch):
    def broken(n=50, path=None):
        raise OSError("disk gone")

    monkeypatch.setattr(telemetry, "recent_scan_telemetry", broken)
    assert asyncio.run(ops_watch.check_stale_frames()) is None
    assert swallowed_mod.snapshot()["ops.stale_frames"]["count"] == 1


def test_the_scan_tick_runs_the_stale_check_right_before_the_provider_check():
    lines = [line.strip() for line in inspect.getsource(loops._session_scan_tick).splitlines()]
    i = lines.index("await ops_watch.check_provider_health()")
    assert lines[i - 1] == "await ops_watch.check_stale_frames()"
```

Add `import inspect` (and `config`, `telemetry`, `loops`, if not imported already) at the top of the file. Check the names the file already uses (`loops` vs `loops_mod`) and use those.

In `tests/commands/test_presence_off_loop.py` and `tests/infra/test_silent_alerts_channel.py`, patch the new check next to the existing `check_provider_health` patch:
`monkeypatch.setattr(<same module object>.ops_watch / ops_watch, "check_stale_frames", _noop)`.

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_ops_watch.py`
Expected: FAIL — `AttributeError: ... 'stale_frame_verdict'`.

- [ ] **Step 3: Implement**

`ops_watch.py`:

```python
def _stale_share(row: dict | None) -> float | None:
    """stale_symbols / tickers; None for a row without the field, an unknown
    count (outside the calendar) or no tickers."""
    count, total = (row or {}).get("stale_symbols"), (row or {}).get("tickers")
    if not isinstance(count, int) or not total:
        return None
    return count / total


def stale_frame_verdict(rows, *, pct, alert_active):
    """v271 § 1: alert when the newest two scan rows both breach, recover once
    when the newest is back under; a row without the field does neither."""
    share = _stale_share(rows[-1]) if rows else None
    if share is None:
        return None
    breach = share > pct / 100
    if alert_active:
        return None if breach else "recover"
    previous = _stale_share(rows[-2]) if len(rows) >= 2 else None
    return "alert" if breach and previous is not None and previous > pct / 100 else None
```

`_stale_frame_check(rows)` follows `_provider_check`'s shape. With `rows is None` it reads `await asyncio.to_thread(telemetry.recent_scan_telemetry, 2)`, and `pct = float(config.STALE_FRAME_ALERT_PCT)`. It posts the embed through `_post`, then `runstate.set_stale_frame_alert_active(verdict == "alert")`. `check_stale_frames` wraps it like `check_provider_health`, with swallowed key `"ops.stale_frames"`.

`notices.py`: the alert body, one line each, is:
`• Stale daily frames: {stale_symbols} of {tickers} tickers, alert above {pct:g}%`;
`• Tickers: <first 10 of stale_frame_tickers, comma-separated>` plus ` (+N more)` when there are more than 10 (`—` when the list is missing);
`• Skipped for new signals: {len(stale_skipped)}` (`—` when missing);
`• Scan at: {at}`;
`Open trades are still monitored. Check the refresher and the delta crawl.`
The recovery body is the first and the scan-at line. Reuse the module's `_value` helper for missing values.

`loops.py::_session_scan_tick`: add `await ops_watch.check_stale_frames()` on the line directly **before** `await ops_watch.check_provider_health()`. `tests/commands/test_book_status_latch.py` pins the line after it.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_ops_watch.py`
Run: `python scripts/dev/testrun.py file tests/commands/test_book_status_latch.py`
Run: `python scripts/dev/testrun.py file tests/commands/test_presence_off_loop.py`
Run: `python scripts/dev/testrun.py file tests/infra/test_silent_alerts_channel.py`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add swingbot/commands/scanning/ops_watch.py swingbot/commands/scanning/runstate.py swingbot/commands/scanning/notices.py swingbot/commands/scanning/loops.py tests/scanning/test_ops_watch.py tests/commands/test_presence_off_loop.py tests/infra/test_silent_alerts_channel.py
git commit -m "feat(v271): ops notice when many daily frames are stale two scans running"
```

