# v266 — One 23/5 session clock, part 1: config switches and the phase clock

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-04-v266-23x5-session-clock-design.md](../../specs/2026-12-04-v266-23x5-session-clock-design.md)
**Index:** [2026-12-04-v266-23x5-session-clock_0-index.md](2026-12-04-v266-23x5-session-clock_0-index.md) — Global Constraints, Parallelisation, the task ledger and Handoff live there and bind every task below.

Tasks V266-1..V266-2: the two hot-reloadable mode switches (`SESSION_MODEL`,
`RTH_BAR_SOURCE`) in `swingbot/config.py`, and the additive six-phase clock in
`swingbot/core/market/session.py` (`SESSION_WINDOWS`, `session_phase`,
`trade_date`, `is_market_live`, `session_model`). Nothing existing changes:
`session_state`, `is_tape_open`, `session_date`, `market_today` and the other
helpers stay byte-identical, and no caller switches to the new API here.

# Phase 1 — Pre-launch clock

### Task V266-1: `SESSION_MODEL` and `RTH_BAR_SOURCE` config switches

**Model:** haiku — two `Field` rows, two mode-table entries and two `.env.example` lines following an existing select pattern; no design left open.

**Files:**
- Modify: `swingbot/config.py` (new `Field` rows directly after the `BENCHMARK_PROXY_SYMBOLS` field, ~line 1024, before the `# v148: ops alerts` comment; `_MODE_VALUES` ~line 1822; `_MODE_FALLBACK` ~line 1845)
- Modify: `.env.example` (two rows directly after `ADMIN_STALE_SNAPSHOT_EXTENDED_S=1800`, ~line 536)
- Create: `tests/test_config_v266_keys.py` (suite `config`, joins by the `tests/test_*.py` glob; no `suites.toml` edit)

**Interfaces:**
- Consumes: `config.Field` (exists, `swingbot/config.py:75`; plain-string `options` are normalised to `(value, label)` tuples in `__post_init__`); `config._MODE_VALUES`, `config._MODE_FALLBACK`, `config._cast(f, raw)` → `_cast_mode` for attrs listed in `_MODE_VALUES` (exists; unknown value → `_MODE_FALLBACK.get(attr, "off")`); `config.searchable_attrs()` (exists, `config.py:1809`).
- Produces (final, consumed by V266-2, V266-13, V266-15):
  - `config.SESSION_MODEL: str` — select `["23x5", "rth"]`, default `"23x5"`, section `"Data Sources"`, `hot_reloadable=True`, re-set as a module global on every `config.reload()` like every other `Field`.
  - `config.RTH_BAR_SOURCE: str` — select `["provider", "rebuild"]`, default `"provider"`, same section and flags.
  - `config._MODE_VALUES["SESSION_MODEL"] == ("23x5", "rth")`, `config._MODE_VALUES["RTH_BAR_SOURCE"] == ("provider", "rebuild")`.
  - `config._MODE_FALLBACK["SESSION_MODEL"] == "23x5"`, `config._MODE_FALLBACK["RTH_BAR_SOURCE"] == "provider"` (a typo must never land on `"off"`, which is not a valid value for either).
  - `tests/test_config_v266_keys.py` with `V266_MODES` (V266-15 appends `test_phase_cadence_fields` to this file).

Consumers read `config.SESSION_MODEL` / `config.RTH_BAR_SOURCE` **per call**
(`getattr(config, ..., default)`), never at import time; the reload paths
already exist (bot SIGHUP → `config.reload()`, admin
`_reload_env_if_changed` → `config.auto_reload_if_changed()` per request,
refresher `_reload_if_env_changed` per tick). This task adds no reader.

Placement: `tests/test_config_v208_keys.py` pins `BENCHMARK_PROXY_SYMBOLS`
directly after `ADMIN_STALE_SNAPSHOT_EXTENDED_S`, and no test pins what follows
`BENCHMARK_PROXY_SYMBOLS`, so the two new rows go right after it. Do **not**
insert anything inside the v171 block (after `SPOT_QUOTE_MAX_AGE_SECONDS`), the
v201 block (after `TAPE_PROXY_SYMBOLS`) or the v204 block (after
`ADMIN_STALE_PRICE_EXTENDED_S`): their ordering tests pin contiguous runs.

- [ ] **Step 1: Write the failing test**

Create `tests/test_config_v266_keys.py`:

```python
"""v266: the session-model and RTH-bar-source switches (spec § 1, § 3)."""
import pathlib

import pytest

from swingbot import config

REPO = pathlib.Path(__file__).resolve().parents[1]

#: attr -> (option values, default == typo fallback). Dict order is the FIELDS order.
V266_MODES = {
    "SESSION_MODEL": (("23x5", "rth"), "23x5"),
    "RTH_BAR_SOURCE": (("provider", "rebuild"), "provider"),
}


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


@pytest.mark.parametrize("attr", sorted(V266_MODES))
def test_field_is_a_hot_reloadable_data_sources_select(attr):
    field = _field(attr)
    options, default = V266_MODES[attr]
    assert (field.key, field.section, field.type, field.default) == (
        attr, "Data Sources", "select", default)
    assert [value for value, _label in field.options] == list(options)
    assert field.hot_reloadable is True
    assert field.sensitive is False
    assert field.search_class == "excluded"
    assert attr not in config.searchable_attrs()
    assert "v266" in field.help


def test_fields_sit_together_after_the_benchmark_proxies():
    attrs = [f.attr for f in config.FIELDS]
    start = attrs.index("BENCHMARK_PROXY_SYMBOLS") + 1
    assert attrs[start:start + len(V266_MODES)] == list(V266_MODES)


@pytest.mark.parametrize("attr", sorted(V266_MODES))
def test_mode_values_and_fallback_are_registered(attr):
    options, default = V266_MODES[attr]
    assert config._MODE_VALUES[attr] == options
    assert config._MODE_FALLBACK[attr] == default


@pytest.mark.parametrize("attr", sorted(V266_MODES))
def test_a_bad_value_falls_back_to_the_default_never_to_off(attr):
    field = _field(attr)
    options, default = V266_MODES[attr]
    assert config._cast(field, "off") == default
    assert config._cast(field, "bogus") == default
    assert config._cast(field, "") == default
    assert config._cast(field, options[1].upper()) == options[1]
    assert config._cast(field, field.default) == default


@pytest.mark.parametrize("attr", sorted(V266_MODES))
def test_env_example_lists_the_key_with_its_default(attr):
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    assert f"\n{attr}={V266_MODES[attr][1]}\n" in text


@pytest.mark.parametrize("attr", sorted(V266_MODES))
def test_the_module_attribute_exists_after_import(attr):
    # _apply_env sets every FIELDS entry as a module global at import, so the
    # per-call readers in session.py and providers/base.py always find it.
    assert getattr(config, attr) in V266_MODES[attr][0]
```

`search_class` defaults to `"excluded"`, so the new `Field` rows pass no
`search_class` argument.

- [ ] **Step 2: Run the test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/test_config_v266_keys.py`
Expected: FAIL — `StopIteration` in `_field` (no `SESSION_MODEL` field), `KeyError` on `_MODE_VALUES`, and the `.env.example` assertions.

- [ ] **Step 3: Add the two `Field` rows**

In `swingbot/config.py`, directly after the `BENCHMARK_PROXY_SYMBOLS` `Field(...)`
entry (which ends with `help="v208. ... The last '=' separates the ETF."),`) and
before the `# v148: ops alerts (spec O3/O4).` comment, insert:

```python
    # v266: one 23/5 session clock and RTH-only daily bars (spec § 1, § 3).
    Field("SESSION_MODEL", "SESSION_MODEL", "Data Sources",
          "Session clock model", type="select", default="23x5",
          options=["23x5", "rth"],
          help="v266. Selects the phase table behind session.session_phase / trade_date / "
               "is_market_live. '23x5' = the exchanges' overnight session: 21:00-04:00 New "
               "York is 'overnight' (dated the next trading day) and 20:00-21:00 is the "
               "maintenance 'pause'. 'rth' = the pre-v266 clock: 20:00-04:00 is 'closed', so "
               "every phase maps 1:1 onto session_state. Read per call; set 'rth' if the "
               "exchanges slip the overnight launch. Never touches daily bars "
               "(that is RTH_BAR_SOURCE). A bad value falls back to 23x5."),
    Field("RTH_BAR_SOURCE", "RTH_BAR_SOURCE", "Data Sources",
          "Daily bars: RTH source", type="select", default="provider",
          options=["provider", "rebuild"],
          help="v266. Bar-side kill switch. 'provider' = Alpaca's own daily bars, screened "
               "by the RTH guard before they are cached. 'rebuild' = the Alpaca provider "
               "builds each daily bar from 30-minute RTH bins (09:30 open through the "
               "closing cross) under the cache basis 'alpaca-rth' "
               "(market_data/daily_alpaca_rth/, one full refetch per symbol on the switch). "
               "Set 'rebuild' if overnight prints leak into the SIP daily bars. Read per "
               "call. A bad value falls back to provider."),
```

- [ ] **Step 4: Register both attrs as mode selects with their own fallback**

In `swingbot/config.py`, add two entries at the end of the `_MODE_VALUES` dict
(after `"BEAR_REGIME_MODE": ("off", "shadow", "live"),`):

```python
    "SESSION_MODEL": ("23x5", "rth"),
    "RTH_BAR_SOURCE": ("provider", "rebuild"),
```

and replace the `_MODE_FALLBACK` assignment with:

```python
_MODE_FALLBACK = {"CONFLUENCE_ATR_TARGET_MODE": "rechoose", "FVG_LEVELS_MODE": "all", "TRAINING_DATA_SOURCE": "alpaca",
                  "ADMIN_STORE_SNAPSHOT": "on", "ADMIN_PREBUILT_VIEWS": "on",
                  # v266: "off" is not a value of either switch; a typo keeps the default.
                  "SESSION_MODEL": "23x5", "RTH_BAR_SOURCE": "provider"}
```

(Only the last two keys and the comment are new; the existing five keys stay
exactly as they are.)

- [ ] **Step 5: Add the `.env.example` rows**

In `.env.example`, directly after the line `ADMIN_STALE_SNAPSHOT_EXTENDED_S=1800`
and before `# v148: ops alerts. ...`, insert:

```text
# v266: session clock model (23x5 = overnight session 21:00-04:00 NY, pause 20:00-21:00;
# rth = pre-v266 clock, 20:00-04:00 closed) and the daily-bar kill switch
# (provider = Alpaca daily bars behind the RTH guard; rebuild = bars built from RTH
# 30-minute bins under cache basis alpaca-rth). Both hot-reload; a typo keeps the default.
SESSION_MODEL=23x5
RTH_BAR_SOURCE=provider
```

- [ ] **Step 6: Run the tests to verify they pass, with the neighbouring config pins**

Run: `python scripts/dev/testrun.py file tests/test_config_v266_keys.py tests/test_config_v171_keys.py tests/test_config_v201_keys.py tests/test_config_v204_keys.py tests/test_config_v208_keys.py tests/test_config_v239_keys.py`
Expected: PASS, `0 failed`, `0 xfailed`. The v171/v201/v204/v208/v239 files
prove the insertion broke no ordering pin.

- [ ] **Step 7: Syntax and complexity check**

Run: `python -m py_compile swingbot/config.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression (no function changed).

- [ ] **Step 8: Commit**

```bash
git add swingbot/config.py .env.example tests/test_config_v266_keys.py
git commit -m "feat(v266): SESSION_MODEL and RTH_BAR_SOURCE hot-reloadable mode switches"
```

### Task V266-2: Additive session API: phases, window table, `trade_date`, `is_market_live`

**Model:** sonnet — a table-driven addition to one module with a fixed contract and an exhaustive boundary table; the edge rules are all spelled out below.

**Files:**
- Modify: `swingbot/core/market/session.py` (one new import line at the top; a new block appended after `nyse_calendar()` at the end of the file — every existing line stays byte-identical)
- Create: `tests/market/test_session_phase.py` (suite `market-signals`, joins by the `tests/market/` path; no `suites.toml` edit)

**Interfaces:**
- Consumes: `config.SESSION_MODEL` (V266-1; read per call with `getattr(config, "SESSION_MODEL", "23x5")`); existing `session.now_et`, `session.session_close(d)`, `session.NYSE_HOLIDAYS`, `session.TAPE_OPEN` (04:00), `session.TAPE_CLOSE` (20:00), `session.RTH_OPEN` (09:30), `session.RTH_CLOSE` (16:00), `session.US_MARKET_TZ`; for the tests only, `session.session_state` and `session.is_tape_open` (unchanged).
- Produces (final, consumed by V266-6, V266-7, V266-15..V266-17, V266-23 and by v267):
  - `PHASE_OVERNIGHT = "overnight"`, `PHASE_PREMARKET = "premarket"`, `PHASE_REGULAR = "regular"`, `PHASE_AFTERHOURS = "afterhours"`, `PHASE_PAUSE = "pause"`, `PHASE_CLOSED = "closed"`.
  - `PHASES: tuple[str, ...]` in exactly that order; `LIVE_PHASES: frozenset[str]` = overnight, premarket, regular, afterhours.
  - `class SessionWindow(NamedTuple)`: `phase: str`, `start: dt.time`, `end: dt.time`, `trade_offset: int`.
  - `SESSION_WINDOWS: dict[str, tuple[SessionWindow, ...]]` with keys `"23x5"` and `"rth"`; `DEFAULT_SESSION_MODEL = "23x5"`; `MIDNIGHT = dt.time(0, 0)`; `OVERNIGHT_OPEN = dt.time(21, 0)`.
  - `session_model() -> str` — `"23x5"` or `"rth"`, unknown/missing → `"23x5"`.
  - `session_phase(now: dt.datetime | None = None) -> str`.
  - `trade_date(now: dt.datetime | None = None) -> dt.date | None`.
  - `is_market_live(now: dt.datetime | None = None) -> bool`.

No existing caller changes in this task; `session_state`, `is_tape_open`,
`is_regular_session`, `is_nyse_regular_session`, `last_regular_close`,
`session_date`, `market_today`, `is_quiet_hours` and their tests
(`tests/market/test_session.py`, `tests/refresher/test_admin_refresh_contract.py`)
are not edited.

**The rules this task encodes** (index Global Constraints, restated so the
implementer needs nothing else):

| Phase | New York wall clock | Exists when | Trade date |
|---|---|---|---|
| `overnight` | 00:00 → 04:00 | today is a trading day | today |
| `premarket` | 04:00 → 09:30 | today is a trading day | today |
| `regular` | 09:30 → `session_close(today)` (13:00 on early-close days) | today is a trading day | today |
| `afterhours` | `session_close(today)` → 20:00 (also 20:00 on early-close days) | today is a trading day | today |
| `pause` | 20:00 → 21:00 | today **and** the next calendar day are trading days | `None` |
| `overnight` | 21:00 → 24:00 | the next calendar day is a trading day | the next calendar day |
| `closed` | everything else | — | `None` |

A trading day is `d.weekday() < 5 and d not in NYSE_HOLIDAYS` (the rule
`is_tape_open` uses). Consequences the tests pin: the week opens Sunday 21:00
(overnight dated Monday) and closes Friday 20:00; the evening before a holiday
is `closed` from 20:00; a holiday's own evening from 21:00 is `overnight` when
the next day trades. Under `SESSION_MODEL=rth` the table holds only the three
day rows, so 20:00-04:00 is `closed` and the phases map exactly onto
`session_state`: `regular`→`regular`, `premarket`/`afterhours`→`extended`,
`closed`→`closed`. All times are New York wall clock via `now_et`, so DST and
the EU-only DST weeks need no special case.

- [ ] **Step 1: Write the failing tests**

Create `tests/market/test_session_phase.py`:

```python
"""v266: the additive 23/5 phase clock (spec § 1)."""
import datetime as dt

import pytest

from swingbot import config
from swingbot.core.market import session
from swingbot.core.market.session import (
    BERLIN_TZ,
    LIVE_PHASES,
    MIDNIGHT,
    NYSE_HOLIDAYS,
    PHASES,
    SESSION_WINDOWS,
    TAPE_CLOSE,
    TAPE_OPEN,
    US_MARKET_TZ,
    is_market_live,
    is_tape_open,
    now_et,
    session_model,
    session_phase,
    session_state,
    trade_date,
)

UTC = dt.timezone.utc
D = dt.date


def _et(y, m, d, hh, mm):
    return dt.datetime(y, m, d, hh, mm, tzinfo=US_MARKET_TZ)


def _berlin(y, m, d, hh, mm):
    return dt.datetime(y, m, d, hh, mm, tzinfo=BERLIN_TZ)


@pytest.fixture(autouse=True)
def _model_23x5(monkeypatch):
    # The local .env may set either value; every test states its model.
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5", raising=False)


#: (moment, phase, trade date) under SESSION_MODEL=23x5.
CASES = [
    # Launch week: opens Sunday 21:00, Monday's full day, closes Friday 20:00.
    (_et(2026, 12, 6, 0, 30), "closed", None),
    (_et(2026, 12, 6, 20, 59), "closed", None),
    (_et(2026, 12, 6, 21, 0), "overnight", D(2026, 12, 7)),
    (_et(2026, 12, 6, 23, 59), "overnight", D(2026, 12, 7)),
    (_et(2026, 12, 7, 0, 0), "overnight", D(2026, 12, 7)),
    (_et(2026, 12, 7, 3, 59), "overnight", D(2026, 12, 7)),
    (_et(2026, 12, 7, 4, 0), "premarket", D(2026, 12, 7)),
    (_et(2026, 12, 7, 9, 29), "premarket", D(2026, 12, 7)),
    (_et(2026, 12, 7, 9, 30), "regular", D(2026, 12, 7)),
    (_et(2026, 12, 7, 15, 59), "regular", D(2026, 12, 7)),
    (_et(2026, 12, 7, 16, 0), "afterhours", D(2026, 12, 7)),
    (_et(2026, 12, 7, 19, 59), "afterhours", D(2026, 12, 7)),
    (_et(2026, 12, 7, 20, 0), "pause", None),
    (_et(2026, 12, 7, 20, 59), "pause", None),
    (_et(2026, 12, 7, 21, 0), "overnight", D(2026, 12, 8)),
    (_et(2026, 12, 11, 19, 59), "afterhours", D(2026, 12, 11)),
    (_et(2026, 12, 11, 20, 0), "closed", None),
    (_et(2026, 12, 11, 20, 59), "closed", None),
    (_et(2026, 12, 11, 21, 0), "closed", None),
    (_et(2026, 12, 12, 0, 30), "closed", None),
    (_et(2026, 12, 12, 12, 0), "closed", None),
    # Thanksgiving (Thu 2026-11-26 holiday, Fri 11-27 early close).
    (_et(2026, 11, 25, 19, 59), "afterhours", D(2026, 11, 25)),
    (_et(2026, 11, 25, 20, 0), "closed", None),
    (_et(2026, 11, 25, 21, 0), "closed", None),
    (_et(2026, 11, 26, 0, 30), "closed", None),
    (_et(2026, 11, 26, 12, 0), "closed", None),
    (_et(2026, 11, 26, 20, 30), "closed", None),
    (_et(2026, 11, 26, 21, 0), "overnight", D(2026, 11, 27)),
    (_et(2026, 11, 27, 3, 0), "overnight", D(2026, 11, 27)),
    (_et(2026, 11, 27, 12, 59), "regular", D(2026, 11, 27)),
    (_et(2026, 11, 27, 13, 0), "afterhours", D(2026, 11, 27)),
    (_et(2026, 11, 27, 19, 59), "afterhours", D(2026, 11, 27)),
    (_et(2026, 11, 27, 20, 0), "closed", None),
    # Early close Thu 2026-12-24, holiday Fri 12-25.
    (_et(2026, 12, 23, 21, 0), "overnight", D(2026, 12, 24)),
    (_et(2026, 12, 24, 0, 30), "overnight", D(2026, 12, 24)),
    (_et(2026, 12, 24, 12, 59), "regular", D(2026, 12, 24)),
    (_et(2026, 12, 24, 13, 0), "afterhours", D(2026, 12, 24)),
    (_et(2026, 12, 24, 19, 59), "afterhours", D(2026, 12, 24)),
    (_et(2026, 12, 24, 20, 0), "closed", None),
    (_et(2026, 12, 24, 21, 0), "closed", None),
    (_et(2026, 12, 25, 12, 0), "closed", None),
    (_et(2026, 12, 25, 21, 0), "closed", None),
    # US DST: spring forward Sun 2026-03-08, fall back Sun 2026-11-01.
    (_et(2026, 3, 8, 21, 0), "overnight", D(2026, 3, 9)),
    (_et(2026, 3, 9, 9, 30), "regular", D(2026, 3, 9)),
    (_et(2026, 11, 1, 21, 0), "overnight", D(2026, 11, 2)),
    (_et(2026, 11, 2, 4, 0), "premarket", D(2026, 11, 2)),
    # The pause is anchored to New York, not Berlin: EU-only DST weeks.
    (_berlin(2026, 3, 24, 1, 30), "pause", None),                  # 20:30 EDT Mon 03-23
    (_berlin(2026, 3, 24, 2, 0), "overnight", D(2026, 3, 24)),     # 21:00 EDT
    (_berlin(2026, 10, 27, 1, 30), "pause", None),                 # 20:30 EDT Mon 10-26
    (_berlin(2026, 12, 8, 2, 30), "pause", None),                  # 20:30 EST Mon 12-07
    # UTC and naive (= ET) inputs.
    (dt.datetime(2026, 12, 8, 2, 0, tzinfo=UTC), "overnight", D(2026, 12, 8)),
    (dt.datetime(2026, 12, 7, 20, 30), "pause", None),
]

_RTH_MAP = {"regular": "regular", "premarket": "extended",
            "afterhours": "extended", "closed": "closed"}


@pytest.mark.parametrize(("moment", "phase", "day"), CASES)
def test_phase_and_trade_date_at_every_boundary(moment, phase, day):
    assert session_phase(moment) == phase
    assert trade_date(moment) == day
    assert is_market_live(moment) is (phase in LIVE_PHASES)


@pytest.mark.parametrize(("moment", "_phase", "_day"), CASES)
def test_rth_model_maps_one_to_one_onto_session_state(monkeypatch, moment, _phase, _day):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    phase = session_phase(moment)
    assert phase not in ("overnight", "pause")
    assert _RTH_MAP[phase] == session_state(moment)
    assert is_market_live(moment) is is_tape_open(moment)
    expected = now_et(moment).date() if phase != "closed" else None
    assert trade_date(moment) == expected


def _sweep():
    """Every 15 minutes (UTC steps, so no ambiguous wall clock) over March
    2026 (US and EU spring DST) and 2026-10-20..2027-01-05 (fall DST, the
    EU-only week, Thanksgiving, both early closes, Christmas)."""
    for start, end in ((dt.datetime(2026, 3, 1, tzinfo=UTC), dt.datetime(2026, 4, 1, tzinfo=UTC)),
                       (dt.datetime(2026, 10, 20, tzinfo=UTC), dt.datetime(2027, 1, 5, tzinfo=UTC))):
        t = start
        while t < end:
            yield t
            t += dt.timedelta(minutes=15)


def test_sweep_rth_model_equals_session_state(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    for t in _sweep():
        assert _RTH_MAP[session_phase(t)] == session_state(t), t


def test_sweep_23x5_differs_from_session_state_only_in_the_closed_hours():
    for t in _sweep():
        phase, state = session_phase(t), session_state(t)
        if state == "closed":
            assert phase in ("overnight", "pause", "closed"), t
        else:
            assert _RTH_MAP[phase] == state, t


def _trading(d):
    return d.weekday() < 5 and d not in NYSE_HOLIDAYS


def test_sweep_trade_dates_are_trading_days_and_never_go_backwards():
    last = None
    for t in _sweep():
        day = trade_date(t)
        if day is None:
            continue
        et = now_et(t)
        assert _trading(day), t
        assert (day - et.date()).days == (1 if et.time() >= dt.time(21, 0) else 0), t
        if last is not None:
            assert day >= last[1], t
        last = (t, day)


def test_model_is_read_per_call(monkeypatch):
    moment = _et(2026, 12, 7, 22, 0)
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert session_model() == "rth"
    assert session_phase(moment) == "closed"
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    assert session_model() == "23x5"
    assert session_phase(moment) == "overnight"


@pytest.mark.parametrize("raw", ["bogus", "", "RTHX"])
def test_unknown_model_falls_back_to_23x5(monkeypatch, raw):
    monkeypatch.setattr(config, "SESSION_MODEL", raw)
    assert session_model() == "23x5"


def test_model_upper_case_is_accepted(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "RTH")
    assert session_model() == "rth"


def test_missing_config_attribute_falls_back_to_23x5(monkeypatch):
    monkeypatch.delattr(config, "SESSION_MODEL", raising=False)
    assert session_model() == "23x5"
    assert session_phase(_et(2026, 12, 7, 22, 0)) == "overnight"


def test_default_now_returns_a_known_phase():
    assert session_phase() in PHASES
    assert isinstance(is_market_live(), bool)
    assert trade_date() is None or isinstance(trade_date(), dt.date)


def test_phase_names_and_live_set():
    assert PHASES == ("overnight", "premarket", "regular", "afterhours", "pause", "closed")
    assert LIVE_PHASES == frozenset({"overnight", "premarket", "regular", "afterhours"})
    assert session.PHASE_REGULAR == session.SESSION_REGULAR == "regular"
    assert session.PHASE_CLOSED == session.SESSION_CLOSED == "closed"


def _contiguous(windows):
    return all(a.end == b.start for a, b in zip(windows, windows[1:]))


def test_23x5_table_covers_the_whole_day_without_gaps():
    windows = SESSION_WINDOWS["23x5"]
    assert windows[0].start == MIDNIGHT and windows[-1].end == MIDNIGHT
    assert _contiguous(windows)
    assert {w.phase for w in windows} == set(PHASES) - {"closed"}


def test_rth_table_is_the_live_tape_only():
    windows = SESSION_WINDOWS["rth"]
    assert [w.phase for w in windows] == ["premarket", "regular", "afterhours"]
    assert windows[0].start == TAPE_OPEN and windows[-1].end == TAPE_CLOSE
    assert _contiguous(windows)
    assert all(w.trade_offset == 0 for w in windows)
```

`monkeypatch.setattr(config, "SESSION_MODEL", ...)` follows the
`tests/market/test_session.py:86` pattern; the autouse fixture uses
`raising=False` so the file also runs before V266-1 has landed in a branch.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/market/test_session_phase.py`
Expected: FAIL — `ImportError: cannot import name 'LIVE_PHASES' from 'swingbot.core.market.session'`.

- [ ] **Step 3: Add the import**

In `swingbot/core/market/session.py`, below `from collections.abc import Iterable`, add:

```python
from typing import NamedTuple
```

- [ ] **Step 4: Append the phase clock at the end of the module**

Append after `nyse_calendar()` (the last function of `swingbot/core/market/session.py`):

```python


# --- v266: the 23/5 phase clock ---------------------------------------------
# Additive: nothing above changes meaning. session_state stays the three-state
# admin/frontend contract and is_tape_open stays 04:00-20:00 (the 2026-09-14
# gap-fill lesson); v267 moves the planning callers deliberately.

PHASE_OVERNIGHT = "overnight"
PHASE_PREMARKET = "premarket"
PHASE_REGULAR = "regular"
PHASE_AFTERHOURS = "afterhours"
PHASE_PAUSE = "pause"
PHASE_CLOSED = "closed"
PHASES: tuple[str, ...] = (PHASE_OVERNIGHT, PHASE_PREMARKET, PHASE_REGULAR,
                           PHASE_AFTERHOURS, PHASE_PAUSE, PHASE_CLOSED)
LIVE_PHASES: frozenset[str] = frozenset(
    {PHASE_OVERNIGHT, PHASE_PREMARKET, PHASE_REGULAR, PHASE_AFTERHOURS})

MIDNIGHT = dt.time(0, 0)
OVERNIGHT_OPEN = dt.time(21, 0)
DEFAULT_SESSION_MODEL = "23x5"


class SessionWindow(NamedTuple):
    """One row of the phase table, New York wall clock.

    ``start`` is inclusive and ``end`` exclusive; ``end == MIDNIGHT`` means
    the end of the calendar day. ``RTH_CLOSE`` in either bound stands for
    ``session_close(day)``, so an early close moves the regular/after-hours
    edge to 13:00. The window exists only when the day ``trade_offset`` days
    after the calendar day is a trading day and, for every phase except
    ``overnight``, the calendar day itself too. For a live phase that day is
    the trade date; ``pause`` has none.
    """

    phase: str
    start: dt.time
    end: dt.time
    trade_offset: int


_DAY_WINDOWS: tuple[SessionWindow, ...] = (
    SessionWindow(PHASE_PREMARKET, TAPE_OPEN, RTH_OPEN, 0),
    SessionWindow(PHASE_REGULAR, RTH_OPEN, RTH_CLOSE, 0),
    SessionWindow(PHASE_AFTERHOURS, RTH_CLOSE, TAPE_CLOSE, 0),
)

#: Phase tables per SESSION_MODEL, rows in clock order. "rth" is the pre-v266
#: clock: 20:00-04:00 falls through to closed.
SESSION_WINDOWS: dict[str, tuple[SessionWindow, ...]] = {
    "23x5": (
        SessionWindow(PHASE_OVERNIGHT, MIDNIGHT, TAPE_OPEN, 0),
        *_DAY_WINDOWS,
        SessionWindow(PHASE_PAUSE, TAPE_CLOSE, OVERNIGHT_OPEN, 1),
        SessionWindow(PHASE_OVERNIGHT, OVERNIGHT_OPEN, MIDNIGHT, 1),
    ),
    "rth": _DAY_WINDOWS,
}


def session_model() -> str:
    """The active phase table, read from config on every call (hot reload)."""
    model = str(getattr(config, "SESSION_MODEL", DEFAULT_SESSION_MODEL)).lower()
    return model if model in SESSION_WINDOWS else DEFAULT_SESSION_MODEL


def _is_trading_day(d: dt.date) -> bool:
    return d.weekday() < 5 and d not in NYSE_HOLIDAYS


def _bound(t: dt.time, day: dt.date) -> dt.time:
    return session_close(day) if t == RTH_CLOSE else t


def _contains(window: SessionWindow, day: dt.date, t: dt.time) -> bool:
    start, end = _bound(window.start, day), _bound(window.end, day)
    return start <= t and (end == MIDNIGHT or t < end)


def _window_open(window: SessionWindow, day: dt.date) -> bool:
    if not _is_trading_day(day + dt.timedelta(days=window.trade_offset)):
        return False
    return window.phase == PHASE_OVERNIGHT or _is_trading_day(day)


def _current_window(now: dt.datetime | None) -> tuple[SessionWindow | None, dt.date]:
    et = now_et(now)
    day, t = et.date(), et.time()
    for window in SESSION_WINDOWS[session_model()]:
        if _contains(window, day, t):
            return (window if _window_open(window, day) else None), day
    return None, day


def session_phase(now: dt.datetime | None = None) -> str:
    """v266: overnight | premarket | regular | afterhours | pause | closed."""
    window, _day = _current_window(now)
    return window.phase if window is not None else PHASE_CLOSED


def trade_date(now: dt.datetime | None = None) -> dt.date | None:
    """v266: the trade date a print at ``now`` carries; None in pause/closed.

    A night-session print after 21:00 carries the next calendar day. No
    existing caller uses this yet (v267 migrates the planning callers)."""
    window, day = _current_window(now)
    if window is None or window.phase not in LIVE_PHASES:
        return None
    return day + dt.timedelta(days=window.trade_offset)


def is_market_live(now: dt.datetime | None = None) -> bool:
    """v266: a live session (overnight, premarket, regular, afterhours)."""
    return session_phase(now) in LIVE_PHASES
```

Every new function is far below complexity 15 (the phase logic is the table,
not a conditional ladder).

- [ ] **Step 5: Run the new tests and the unchanged session tests**

Run: `python scripts/dev/testrun.py file tests/market/test_session_phase.py tests/market/test_session.py tests/refresher/test_admin_refresh_contract.py`
Expected: PASS, `0 failed`, `0 xfailed`. `test_session.py` and
`test_admin_refresh_contract.py` are unedited and green: the additivity proof.

- [ ] **Step 6: Prove the existing helpers are byte-identical**

Run: `git diff -U0 swingbot/core/market/session.py | grep "^-[^-]"`
Expected: no output (the diff only adds lines).

- [ ] **Step 7: Syntax and complexity check**

Run: `python -m py_compile swingbot/core/market/session.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression.

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/market/session.py tests/market/test_session_phase.py
git commit -m "feat(v266): additive 23/5 phase clock -- session_phase, trade_date, is_market_live"
```

