# v267 — 23h plan lifecycle, part 7: callers and alerts (V267-20..V267-23)

**Spec:** [2026-12-04-v267-23h-plan-lifecycle-design.md](../specs/2026-12-04-v267-23h-plan-lifecycle-design.md)

Global constraints, Review Focus, parallelisation and the task ledger live in
the index, [`2026-12-04-v267-23h-plan-lifecycle_0-index.md`](2026-12-04-v267-23h-plan-lifecycle_0-index.md);
every task here implicitly includes them, and the index's `## Handoff`
decisions are fixed (the `bot_core.in_session` interpretation is the last
item of "Interpretations the part writers apply"). This part moves the
callers v266 deferred onto the one clock (V267-20 market activity, tape feed,
snapshots and the overnight feed status; V267-21 `in_session` and
`_today_ny`), gives every alert an order line the partner can place as is
(V267-22), and shows the session and the print on fill and exit embeds
(V267-23).

Every migrated caller keeps today's result under `SESSION_MODEL=rth`; each
task pins that with a test that sets `config.SESSION_MODEL = "rth"`.

# Phase 7 — callers and alerts

### Task V267-20: Deferred callers: market activity, tape feed, snapshots, feed status

**Model:** opus — four callers in three processes move onto the v266 clock at once, and the feed status has to cross from the bot process to the admin through the heartbeat row; a wrong phase rule silently feeds or starves the admin overnight.

**Files:**
- Modify: `swingbot/core/marketdata/data.py` (`is_us_market_active` :986-1002; new `_tape_hours_active`)
- Modify: `swingbot/commands/scanning/loops.py` (`tape_feed` :1355-1366; new `_tape_feed_due`, `_stamp_overnight_feed`, `_overnight_feed_stamped`; `_monitor_tick` one line)
- Modify: `swingbot/core/analytics/admin_snapshots.py` (`expected_bar_date` :110-120; new `_close_day_forming`)
- Modify: `swingbot/admin/api_v1/market_updates.py` (`status_block`; new `OVERNIGHT_QUOTES_NOTE`, `_FEED_KEYS`, `_overnight_feed`)
- Modify: `tests/commands/test_tape_feed_loop.py` (fixture lambdas take `now`; phase pinned to `regular`)
- Modify: `tests/marketdata/test_current_price_staleness.py` (`test_is_us_market_active_uses_the_real_new_york_clock` pins `rth`)
- Test: `tests/marketdata/test_v267_market_active.py` (create)
- Test: `tests/commands/test_tape_feed_overnight.py` (create)
- Test: `tests/admin_market/test_status_overnight_feed.py` (create)

**Interfaces:**
- Consumes:
  - v266 (`swingbot/core/market/session.py`): `session_model() -> str`, `session_phase(now=None) -> str`, `trade_date(now=None) -> date | None`, `is_market_live(now=None) -> bool`, `PHASE_OVERNIGHT`; `status_block(now)` as V266-17 left it (keys `session`, `phase`, `last_close_at`, `stale_price_s`, `stale_snapshot_s`, `heartbeat`).
  - V267-11: `plan_manager.overnight_feed_status() -> dict` (`quotes: bool | None, minute_bars: bool | None, at: str | None`), this process's last outside-regular read.
  - V267-16: `_monitor_tick` ends its post block with `await _post_ext_notices(await asyncio.to_thread(plan_manager.drain_ext_notices))`.
  - Existing: `plan_manager.last_poll_demand() -> PollDemand | None` (`.demanded: tuple[str, ...]`, the open-plan tickers of the last poll; no DB read); `runstate._update_heartbeat(fields: dict) -> bool` (key-wise merge, never raises), `runstate._read_heartbeat() -> dict` (`{}` when absent or unreadable).
- Produces:
  - `status_block(now)` gains top-level key `overnight_feed`: `{"quotes", "minute_bars", "at", "note"}`; `note` is `"overnight quotes unavailable"` exactly when `quotes is False`, else None.
  - Bot heartbeat row key `overnight_feed` (the `overnight_feed_status()` dict), written by the bot's monitor tick when it changed.
  - `data.is_us_market_active(now=None)`: `session.is_market_live(now)` under `23x5`, the old 04:00-20:00 New York weekday rule under `rth`. Its callers (`admin/api_v1/session.py:127`, `admin/freshness.py:133`, `admin/watchlist_rows.py:221,233,279`) need no edit: they now see overnight as live and the pause as closed.

**Rules this task fixes (spec § 5, § 7).**
- Market activity under `23x5` is v266's `is_market_live`: overnight counts, the 20:00-21:00 pause, holidays and the weekend do not.
- The tape feed keeps its in-session behaviour; in the overnight phase it feeds only while the last plan poll demanded a ticker (a plan resting or open), otherwise it does nothing, as when closed.
- `expected_bar_date` asks the one clock whether the last close's day is still the current trade date; under `23x5` that is identical to today's 20:00 grace rule, and `rth` keeps the old code path.
- The bot process owns the feed status; the admin reads it from the bot heartbeat row, so the ops status says "overnight quotes unavailable" after a read that found no usable quote.

- [ ] **Step 1: Write the failing tests**

`tests/marketdata/test_v267_market_active.py`:

```python
"""v267 § 5: market activity on the v266 clock; rth keeps the old rule."""
import datetime as dt

import pytest

from swingbot import config
from swingbot.admin import watchlist_rows
from swingbot.core.analytics import admin_snapshots
from swingbot.core.market import session
from swingbot.core.marketdata import data

NY = session.US_MARKET_TZ


def _et(m, d, hh, mm=0):
    return dt.datetime(2026, m, d, hh, mm, tzinfo=NY)


@pytest.fixture
def model(monkeypatch):
    def pin(value):
        monkeypatch.setattr(config, "SESSION_MODEL", value)
    pin("23x5")
    return pin


@pytest.mark.parametrize("now, active", [
    (_et(12, 6, 21, 30), True),     # Sunday 21:30: the week's first overnight
    (_et(12, 7, 2, 0), True),       # Monday 02:00 overnight
    (_et(12, 7, 10, 0), True),      # regular
    (_et(12, 7, 20, 30), False),    # the 20:00-21:00 pause
    (_et(12, 11, 20, 30), False),   # Friday after 20:00: the week is closed
    (_et(12, 12, 12, 0), False),    # Saturday
    (_et(11, 26, 12, 0), False),    # Thanksgiving
])
def test_23x5_activity_is_the_live_phase(model, now, active):
    assert data.is_us_market_active(now) is active


@pytest.mark.parametrize("now, active", [
    (_et(12, 6, 21, 30), False),
    (_et(12, 7, 2, 0), False),
    (_et(12, 7, 5, 0), True),
    (_et(12, 7, 19, 59), True),
    (_et(12, 7, 20, 30), False),
    (_et(11, 26, 12, 0), True),     # the old weekday rule knows no holidays
])
def test_rth_keeps_the_old_weekday_rule(model, now, active):
    model("rth")
    assert data.is_us_market_active(now) is active


def test_a_caller_sees_the_overnight_as_live(model, monkeypatch):
    monkeypatch.setattr(session, "is_market_live", lambda now=None: True)
    monkeypatch.setattr(watchlist_rows, "peek_cached_batch_price", lambda tickers: {"AAPL": 101.5})
    assert watchlist_rows._live_overlay(["AAPL"]) == {"AAPL": 101.5}


@pytest.mark.parametrize("now, expected", [
    (_et(12, 7, 10, 0), dt.date(2026, 12, 4)),     # Monday before the close: Friday's bar
    (_et(12, 7, 17, 0), dt.date(2026, 12, 4)),     # Monday's bar still within the grace
    (_et(12, 7, 20, 30), dt.date(2026, 12, 7)),    # pause: Monday's bar is due
    (_et(12, 7, 22, 0), dt.date(2026, 12, 7)),     # Tuesday's overnight
    (_et(12, 8, 2, 0), dt.date(2026, 12, 7)),
    (_et(12, 6, 21, 30), dt.date(2026, 12, 4)),    # Sunday night
    (_et(11, 27, 15, 0), dt.date(2026, 11, 25)),   # half day, after its 13:00 close
])
@pytest.mark.parametrize("value", ["23x5", "rth"])
def test_expected_bar_date_agrees_in_both_models(model, value, now, expected):
    model(value)
    assert admin_snapshots.expected_bar_date(now) == expected
```

`tests/commands/test_tape_feed_overnight.py`:

```python
"""v267 § 5: the tape feed polls overnight only while a plan rests or is open."""
import asyncio
import datetime as dt

import pytest

from swingbot import config
from swingbot.commands.scanning import loops as loops_mod
from swingbot.core.market import session
from swingbot.core.planning import plan_manager
from swingbot.core.planning.plan_manager import PollDemand
from swingbot.core.marketdata.shared import tape

NY = session.US_MARKET_TZ
MON_0200 = dt.datetime(2026, 12, 7, 2, 0, tzinfo=NY)
MON_0500 = dt.datetime(2026, 12, 7, 5, 0, tzinfo=NY)


@pytest.fixture
def feed(monkeypatch):
    monkeypatch.setattr(config, "TAPE_SHARED_ENABLED", True)
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(tape, "demanded_symbols", lambda now: ["^GSPC"])
    calls = []
    monkeypatch.setattr(tape, "refresh_tape",
                        lambda syms, *, asker, max_age_s=None: calls.append(syms) or {})
    return calls


def _demand(monkeypatch, demanded):
    value = None if demanded is None else PollDemand(tuple(demanded), frozenset(demanded))
    monkeypatch.setattr(plan_manager, "last_poll_demand", lambda: value)


@pytest.mark.parametrize("demanded, due", [(["AAPL"], True), ([], False), (None, False)])
def test_overnight_is_due_only_with_a_plan_resting_or_open(feed, monkeypatch, demanded, due):
    _demand(monkeypatch, demanded)
    assert loops_mod._tape_feed_due(MON_0200) is due


def test_premarket_feeds_without_any_plan(feed, monkeypatch):
    _demand(monkeypatch, None)
    assert loops_mod._tape_feed_due(MON_0500) is True


def test_the_pause_and_the_weekend_never_feed(feed, monkeypatch):
    _demand(monkeypatch, ["AAPL"])
    assert loops_mod._tape_feed_due(dt.datetime(2026, 12, 7, 20, 30, tzinfo=NY)) is False
    assert loops_mod._tape_feed_due(dt.datetime(2026, 12, 12, 12, 0, tzinfo=NY)) is False


def test_rth_keeps_the_old_hours(feed, monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    _demand(monkeypatch, ["AAPL"])
    assert loops_mod._tape_feed_due(MON_0200) is False
    assert loops_mod._tape_feed_due(MON_0500) is True


def test_the_loop_asks_the_due_rule(feed, monkeypatch):
    monkeypatch.setattr(loops_mod, "_tape_feed_due", lambda now: True)
    asyncio.run(loops_mod.tape_feed.coro())
    monkeypatch.setattr(loops_mod, "_tape_feed_due", lambda now: False)
    asyncio.run(loops_mod.tape_feed.coro())
    assert feed == [["^GSPC"]]
```

`tests/admin_market/test_status_overnight_feed.py`:

```python
"""v267 § 7: the bot stamps its overnight feed read; the admin status shows it."""
import datetime as dt
import inspect

import pytest

from swingbot import config
from swingbot.admin.api_v1 import market_updates
from swingbot.commands.scanning import loops, runstate
from swingbot.core.planning import plan_manager

NOW = dt.datetime(2026, 12, 7, 7, 15, tzinfo=dt.timezone.utc)      # 02:15 ET, overnight
READ = {"quotes": False, "minute_bars": True, "at": "2026-12-07T07:14:00+00:00"}


@pytest.fixture
def row(monkeypatch):
    doc = {}
    monkeypatch.setattr(runstate, "_read_heartbeat", lambda: dict(doc))
    monkeypatch.setattr(runstate, "_update_heartbeat", lambda fields: doc.update(fields) or True)
    monkeypatch.setattr(market_updates, "_heartbeat_row", lambda: {})
    monkeypatch.setattr(loops, "_overnight_feed_stamped", None)
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    return doc


def test_no_read_yet_is_all_none(row):
    assert market_updates.status_block(NOW)["overnight_feed"] == {
        "quotes": None, "minute_bars": None, "at": None, "note": None}


def test_a_stamped_read_without_quotes_carries_the_note(row, monkeypatch):
    monkeypatch.setattr(plan_manager, "overnight_feed_status", lambda: dict(READ))
    loops._stamp_overnight_feed()
    assert market_updates.status_block(NOW)["overnight_feed"] == {
        **READ, "note": "overnight quotes unavailable"}


def test_a_read_with_quotes_has_no_note(row, monkeypatch):
    monkeypatch.setattr(plan_manager, "overnight_feed_status", lambda: {**READ, "quotes": True})
    loops._stamp_overnight_feed()
    assert market_updates.status_block(NOW)["overnight_feed"]["note"] is None


def test_an_unchanged_or_empty_status_is_not_rewritten(row, monkeypatch):
    writes = []
    monkeypatch.setattr(runstate, "_update_heartbeat", lambda fields: writes.append(fields) or True)
    monkeypatch.setattr(plan_manager, "overnight_feed_status",
                        lambda: {"quotes": None, "minute_bars": None, "at": None})
    loops._stamp_overnight_feed()
    monkeypatch.setattr(plan_manager, "overnight_feed_status", lambda: dict(READ))
    loops._stamp_overnight_feed()
    loops._stamp_overnight_feed()
    assert writes == [{"overnight_feed": READ}]


def test_a_garbled_row_reads_as_no_read(row):
    row["overnight_feed"] = "junk"
    assert market_updates.status_block(NOW)["overnight_feed"]["at"] is None


def test_the_monitor_tick_stamps_after_the_notices():
    source = inspect.getsource(loops._monitor_tick)
    notices = source.index("await _post_ext_notices(")
    assert source.index("await asyncio.to_thread(_stamp_overnight_feed)") > notices
```

- [ ] **Step 2: Run them to verify they fail**

Run:
```bash
python scripts/dev/testrun.py file tests/marketdata/test_v267_market_active.py
python scripts/dev/testrun.py file tests/commands/test_tape_feed_overnight.py
python scripts/dev/testrun.py file tests/admin_market/test_status_overnight_feed.py
```
Expected: FAIL — the overnight rows of `test_23x5_activity_is_the_live_phase` are False, `AttributeError: ... loops has no attribute '_tape_feed_due'` / `'_stamp_overnight_feed'`, `KeyError: 'overnight_feed'`. The `expected_bar_date` table already passes (it guards the rewrite).

- [ ] **Step 3: `is_us_market_active` on the v266 clock (`swingbot/core/marketdata/data.py`)**

Rename today's body to `_tape_hours_active(now=None) -> bool` (unchanged, its
docstring keeps the DST note). `is_us_market_active(now=None) -> bool` becomes:

```python
    from swingbot.core.market import session
    if session.session_model() == "23x5":
        return session.is_market_live(now)
    return _tape_hours_active(now)
```

Docstring: "v267: under SESSION_MODEL=23x5 this is v266's `is_market_live`
(overnight counts; the 20:00-21:00 pause, holidays and the closed week do
not). Under rth, the old 04:00-20:00 New York weekday rule, unchanged."

- [ ] **Step 4: The tape feed and the feed stamp (`swingbot/commands/scanning/loops.py`)**

Above `tape_feed` add `_tape_feed_due(now: dt.datetime) -> bool`:

```python
    from swingbot.core.market import session
    from swingbot.core.marketdata import data
    if not data.is_us_market_active(now):
        return False
    if session.session_phase(now) != session.PHASE_OVERNIGHT:
        return True
    from swingbot.core.planning import plan_manager
    demand = plan_manager.last_poll_demand()
    return bool(demand and demand.demanded)
```

Docstring: "v267 § 5: in session as before; in the overnight phase only while
the last plan poll demanded a ticker (a plan resting or open); nothing
otherwise, as when the market is closed." In `tape_feed`, replace the
condition's `data.is_us_market_active()` with
`_tape_feed_due(dt.datetime.now(dt.timezone.utc))` and drop the now-unused
local `data` import; add one docstring sentence: "v267: overnight only while a
plan rests or is open."

Below `_post_exit_failures`, add the module global
`_overnight_feed_stamped: dict | None = None` and
`_stamp_overnight_feed() -> None`:

```python
    global _overnight_feed_stamped
    from swingbot.core.planning import plan_manager
    status = plan_manager.overnight_feed_status()
    if status.get("at") is None or status == _overnight_feed_stamped:
        return
    if runstate._update_heartbeat({"overnight_feed": status}):
        _overnight_feed_stamped = status
```

Docstring: "v267 § 7: copy this process's overnight feed read onto the bot
heartbeat row when it changed, for the admin's status block (the admin never
polls). Nothing before the first read; never raises." In `_monitor_tick`,
directly below the `_post_ext_notices` line (V267-16), add
`await asyncio.to_thread(_stamp_overnight_feed)`.

- [ ] **Step 5: `expected_bar_date` on the one clock (`swingbot/core/analytics/admin_snapshots.py`)**

Add `_close_day_forming(now: datetime, close_et: datetime) -> bool` above
`expected_bar_date`:

```python
    if session.session_model() == "23x5":
        return session.trade_date(now) == close_et.date()
    now_et = session.now_et(now)
    return now_et.date() == close_et.date() and now_et.hour < _SCAN_GRACE_HOUR_ET
```

Docstring: "True while the last close's day is still the current day, so its
bar may not be written yet. v267: the v266 trade date under 23x5 (it ends at
20:00, today's grace hour); the calendar-and-hour rule under rth." In
`expected_bar_date`, replace the `now_et` line and the `if` condition with
`if _close_day_forming(now, close_et):` (the body is unchanged).

- [ ] **Step 6: The status block reads the stamp (`swingbot/admin/api_v1/market_updates.py`)**

Above `status_block` add:

```python
#: v267 § 7: the ops wording when the bot's last overnight read had no usable quote.
OVERNIGHT_QUOTES_NOTE = "overnight quotes unavailable"
_FEED_KEYS = ("quotes", "minute_bars", "at")
```

and `_overnight_feed() -> dict`:

```python
    from swingbot.commands.scanning import runstate
    stamped = runstate._read_heartbeat().get("overnight_feed")
    stamped = stamped if isinstance(stamped, dict) else {}
    feed = {key: stamped.get(key) for key in _FEED_KEYS}
    feed["note"] = OVERNIGHT_QUOTES_NOTE if feed["quotes"] is False else None
    return feed
```

Docstring: "The bot's last outside-regular feed read, as its monitor tick
stamped it on the bot heartbeat row, plus the ops note; all None before the
first read or when the row is unreadable." In `status_block`'s returned dict
add `"overnight_feed": _overnight_feed(),` after `"heartbeat"`.

- [ ] **Step 7: Re-pin the two existing tests**

- `tests/commands/test_tape_feed_loop.py`: both `is_us_market_active`
  monkeypatches become `lambda now=None: True` / `lambda now=None: False`;
  in the `feed` fixture add `from swingbot.core.market import session` at the
  top of the file and `monkeypatch.setattr(session, "session_phase", lambda now=None: "regular")`
  (the real clock would make the tick overnight at night).
- `tests/marketdata/test_current_price_staleness.py`:
  `test_is_us_market_active_uses_the_real_new_york_clock` takes
  `monkeypatch` and first sets `config.SESSION_MODEL = "rth"` (its 03:30 EST
  row is overnight under 23x5); import `config` if the file lacks it.

- [ ] **Step 8: Run the tests to verify they pass, and the callers' tests**

Run:
```bash
python scripts/dev/testrun.py file tests/marketdata/test_v267_market_active.py
python scripts/dev/testrun.py file tests/commands/test_tape_feed_overnight.py
python scripts/dev/testrun.py file tests/admin_market/test_status_overnight_feed.py
python scripts/dev/testrun.py file tests/commands/test_tape_feed_loop.py
python scripts/dev/testrun.py file tests/marketdata/test_current_price_staleness.py
python scripts/dev/testrun.py file tests/admin_market/test_market_updates.py
python scripts/dev/testrun.py file tests/admin/test_watchlist_rows.py
python scripts/dev/testrun.py file tests/admin/test_admin_freshness.py
python scripts/dev/testrun.py file tests/commands/test_ext_notices_post.py
python scripts/dev/complexity_gate.py
```
Expected: `0 failed`, `0 xfailed` on each; no complexity regression (every new
function < 5; `expected_bar_date` and `tape_feed` shrink or stay).

- [ ] **Step 9: Commit**

```bash
git add swingbot/core/marketdata/data.py swingbot/commands/scanning/loops.py swingbot/core/analytics/admin_snapshots.py swingbot/admin/api_v1/market_updates.py tests/marketdata/test_v267_market_active.py tests/commands/test_tape_feed_overnight.py tests/admin_market/test_status_overnight_feed.py tests/commands/test_tape_feed_loop.py tests/marketdata/test_current_price_staleness.py
git commit -m "feat(v267): market activity, tape feed and feed status on the 23x5 clock (V267-20)"
```

### Task V267-21: Deferred callers: `in_session` and `_today_ny`

**Model:** sonnet — two small clock rewrites with fixed rules from the Handoff and boundary tables; no cross-module contract.

**Files:**
- Modify: `swingbot/bot_core.py` (import line :18; `in_session` :223-246; new `_market_week_open`)
- Modify: `swingbot/core/marketdata/daily_delta.py` (`_today_ny`, as V266-3 left it)
- Test: `tests/commands/test_in_session_v267.py` (create)
- Test: `tests/marketdata/test_today_trade_date.py` (create)

**Interfaces:**
- Consumes:
  - v266: `session.session_model()`, `session.session_phase(now=None)`, `session.trade_date(now=None) -> date | None`, `session.PHASE_CLOSED`.
  - V266-3: `daily_delta._utc_now() -> datetime` (the module clock tests pin), `daily_delta._today_ny()` reading it; `daily_delta` imports `session` and `NY`.
  - Existing: `swingbot/core/scanning/fetch.py:465` `stale_before = _previous_session(daily_delta._today_ny())`, `fetch._previous_session(today: date) -> date | None`.
- Produces: no new public names. `in_session(now)` keeps its Berlin hour window; its weekend guard reads the v266 phase under `23x5`. `_today_ny()` is today's trade date under `23x5`.

**Rules this task fixes (spec § 5, Handoff "Interpretations": `bot_core.in_session`).**
- `in_session`: the configured Berlin hour window (`SESSION_START_HOUR`/`SESSION_END_HOUR`, cross-midnight and always-on rules) is unchanged. Its weekend guard becomes "the v266 phase is not `closed`" under `23x5`: the 23h week runs Sunday 21:00 to Friday 20:00 New York, the 20:00-21:00 pause stays inside it, holidays are closed by the calendar. Under `rth` the old Berlin Monday-Friday rule stays.
- `_today_ny`: under `23x5` the v266 trade date (Tuesday from Monday 21:00 New York), falling back to the New York calendar date in the pause and when closed; under `rth` the calendar date. Its one caller, the crawl's stale warning, then asks for Monday's bar from Monday 21:00 instead of only from Tuesday 00:00. The persist cut (`last_persistable`, `_clock`) does not read `_today_ny` and is untouched.

- [ ] **Step 1: Check the precondition**

Run: `git grep -n "_today_ny()" swingbot`
Expected: exactly two hits, the `def` in `daily_delta.py` and `swingbot/core/scanning/fetch.py:465`. Any other caller (a writer's `today` default) means v266 left the persist path on `_today_ny`: stop and report, do not change it.

- [ ] **Step 2: Write the failing tests**

`tests/commands/test_in_session_v267.py`:

```python
"""v267 § 5: in_session's weekend guard on the v266 phase; rth unchanged."""
import datetime as dt

import pytest

from swingbot import config
from swingbot.bot_core import SESSION_TZ, in_session


def _berlin(m, d, hh, mm=0):
    return dt.datetime(2026, m, d, hh, mm, tzinfo=SESSION_TZ)


@pytest.fixture
def always_on(monkeypatch):
    monkeypatch.setattr(config, "SESSION_START_HOUR", 8)
    monkeypatch.setattr(config, "SESSION_END_HOUR", 8)
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    return monkeypatch


@pytest.mark.parametrize("now, active", [
    (_berlin(12, 7, 3, 30), True),     # Sunday 21:30 New York: the week's first overnight
    (_berlin(12, 7, 2, 30), False),    # Sunday 20:30 New York: not open yet
    (_berlin(12, 5, 1, 30), True),     # Saturday in Berlin, Friday 19:30 after-hours in New York
    (_berlin(12, 5, 3, 0), False),     # Friday 21:00 New York: the week is closed
    (_berlin(12, 8, 2, 30), True),     # Monday 20:30 New York: the pause stays in session
    (_berlin(12, 6, 12, 0), False),    # Sunday noon
    (_berlin(11, 26, 12, 0), False),   # Thanksgiving
])
def test_23x5_guard_is_the_phase(always_on, now, active):
    assert in_session(now) is active


@pytest.mark.parametrize("now, active", [
    (_berlin(12, 5, 1, 30), False),    # Saturday in Berlin: the old weekday rule
    (_berlin(12, 7, 2, 30), True),     # Monday in Berlin
    (_berlin(11, 26, 12, 0), True),    # the old rule knows no holidays
])
def test_rth_keeps_the_berlin_weekday_rule(always_on, now, active):
    always_on.setattr(config, "SESSION_MODEL", "rth")
    assert in_session(now) is active


def test_the_hour_window_still_applies_overnight(always_on):
    always_on.setattr(config, "SESSION_START_HOUR", 8)
    always_on.setattr(config, "SESSION_END_HOUR", 23)
    assert in_session(_berlin(12, 7, 3, 30)) is False      # overnight, but outside 08-23 Berlin
    assert in_session(_berlin(12, 7, 12, 0)) is True
```

`tests/marketdata/test_today_trade_date.py`:

```python
"""v267 § 5: daily_delta._today_ny is today's trade date under 23x5."""
import datetime as dt

import pytest

from swingbot import config
from swingbot.core.market import session
from swingbot.core.marketdata import daily_delta as dd
from swingbot.core.scanning import fetch

NY = session.US_MARKET_TZ


def _pin(monkeypatch, model, m, d, hh, mm=0):
    monkeypatch.setattr(config, "SESSION_MODEL", model)
    at = dt.datetime(2026, m, d, hh, mm, tzinfo=NY).astimezone(dt.timezone.utc)
    monkeypatch.setattr(dd, "_utc_now", lambda: at)


@pytest.mark.parametrize("when, trade, calendar", [
    ((12, 7, 21, 30), dt.date(2026, 12, 8), dt.date(2026, 12, 7)),    # Monday night: Tuesday's trade date
    ((12, 6, 21, 30), dt.date(2026, 12, 7), dt.date(2026, 12, 6)),    # Sunday night: Monday's
    ((12, 7, 20, 30), dt.date(2026, 12, 7), dt.date(2026, 12, 7)),    # pause: the calendar date
    ((12, 11, 21, 0), dt.date(2026, 12, 11), dt.date(2026, 12, 11)),  # Friday night, closed
    ((10, 16, 16, 30), dt.date(2026, 10, 16), dt.date(2026, 10, 16)), # V266-3's pinned instant
])
def test_today_is_the_trade_date_under_23x5_and_the_calendar_under_rth(monkeypatch, when,
                                                                       trade, calendar):
    _pin(monkeypatch, "23x5", *when)
    assert dd._today_ny() == trade
    _pin(monkeypatch, "rth", *when)
    assert dd._today_ny() == calendar


def test_the_crawl_wants_mondays_bar_from_monday_night(monkeypatch):
    _pin(monkeypatch, "23x5", 12, 7, 21, 30)
    assert fetch._previous_session(dd._today_ny()) == dt.date(2026, 12, 7)
    _pin(monkeypatch, "rth", 12, 7, 21, 30)
    assert fetch._previous_session(dd._today_ny()) == dt.date(2026, 12, 4)
```

- [ ] **Step 3: Run them to verify they fail**

Run:
```bash
python scripts/dev/testrun.py file tests/commands/test_in_session_v267.py
python scripts/dev/testrun.py file tests/marketdata/test_today_trade_date.py
```
Expected: FAIL — the Saturday-in-Berlin after-hours row, the Sunday-20:30 and Thanksgiving rows of `test_23x5_guard_is_the_phase`; the Monday- and Sunday-night rows of the trade-date table and the crawl test (the calendar date today).

- [ ] **Step 4: The weekend guard on the phase (`swingbot/bot_core.py`)**

Widen line 18 to
`from swingbot.core.market.session import BERLIN_TZ, PHASE_CLOSED, session_model, session_phase`
(`session` imports only `swingbot.config`: no cycle). Add above `in_session`
`_market_week_open(now: dt.datetime) -> bool`:

```python
    if session_model() == "23x5":
        return session_phase(now) != PHASE_CLOSED
    return now.weekday() < 5
```

Docstring: "The weekend guard. v267: under SESSION_MODEL=23x5 the v266 phase is
not closed (Sunday 21:00 to Friday 20:00 New York; holidays closed by the
calendar, the 20:00-21:00 pause inside the week); under rth the old Berlin
Monday-Friday rule." In `in_session`, replace
`if now.weekday() >= 5:` with `if not _market_week_open(now):`, and add to the
docstring: "v267: the weekend guard is the v266 phase under 23x5; the hour
window is unchanged."

- [ ] **Step 5: `_today_ny` on the trade date (`swingbot/core/marketdata/daily_delta.py`)**

Replace the body of `_today_ny()`:

```python
    now = _utc_now()
    if session.session_model() == "23x5":
        return session.trade_date(now) or now.astimezone(NY).date()
    return now.astimezone(NY).date()
```

Docstring: "Today for the crawl's stale check. v267: the v266 trade date under
SESSION_MODEL=23x5 (Tuesday from Monday 21:00 New York; the calendar date in
the pause and when closed); the New York calendar date under rth. The persist
cut does not read it (`last_persistable`)."

- [ ] **Step 6: Run the tests to verify they pass, and the callers' tests**

Run:
```bash
python scripts/dev/testrun.py file tests/commands/test_in_session_v267.py
python scripts/dev/testrun.py file tests/marketdata/test_today_trade_date.py
python scripts/dev/testrun.py file tests/infra/test_bot_core.py
python scripts/dev/testrun.py file tests/marketdata/test_persist_rule.py
python scripts/dev/testrun.py file tests/marketdata/test_daily_delta.py
python scripts/dev/testrun.py file tests/scanning/test_crawl_delta_path.py
python scripts/dev/testrun.py file tests/scanning/test_ops_watch.py
python scripts/dev/complexity_gate.py
```
Expected: `0 failed`, `0 xfailed` on each (`test_bot_core.py`'s four cases hold under 23x5: each weekday instant is in a live phase or the pause, each weekend one is closed); no complexity regression (`in_session` unchanged in branches, `_market_week_open` 2, `_today_ny` 2).

- [ ] **Step 7: Commit**

```bash
git add swingbot/bot_core.py swingbot/core/marketdata/daily_delta.py tests/commands/test_in_session_v267.py tests/marketdata/test_today_trade_date.py
git commit -m "feat(v267): in_session and the crawl's today on the 23x5 clock (V267-21)"
```

### Task V267-22: Order line, cancel-by and earnings warning

**Model:** sonnet — one pure presentation module with fixed copy, threaded into the ticket and the trades rows; the rules come from V267-14 and V267-8 predicates, not new trading logic.

**Files:**
- Create: `swingbot/core/presentation/order_line.py`
- Modify: `swingbot/core/presentation/instructions.py` (`_cancel_line` :257-266, `ticket_for` :287-328)
- Modify: `swingbot/core/scanning/execution_embeds.py` (`build_ticket_embed` :137-150; new `_ticket_earnings`)
- Modify: `swingbot/admin/api_v1/trades.py` (`_row_from_plan` :281-404, `_row_from_trade` :654-745; new `_order_line`)
- Modify: `tests/admin/test_api_v1_trades.py` (`TRADE_ROW` gains `order_line`; new tests)
- Modify: `tests/admin_perf/golden_book.py` (`ADDED_POINTERS` for `trades`, `trades_open`)
- Modify: `tests/presentation/test_instructions.py` (autouse 23x5 pin; exact `t.lines` tuples gain the order lines)
- Test: `tests/presentation/test_order_line.py` (create)

**Interfaces:**
- Consumes:
  - V267-8: `plan_manager.resting_model(plan) -> bool` (the only "is this plan resting 23h" predicate).
  - V267-13: `gap_reclaim.waits_for_open(plan)` True for Turtle Soup and v192 waiting market plans.
  - V267-14: `session_expiry.trade_date_end(day: date) -> datetime` (aware NY; 20:00 under `23x5`, the close under `rth`), `session_expiry.issue_trade_date(stamp) -> date`.
  - V267-17: `TradePlanV2.ext_eligible` stamped at issue.
  - Existing: `plan_manager._eligible_session(plan) -> date | None`, `plan_manager._has_session_window(plan) -> bool`, `instructions.approx_last_trigger_session(created_at: str, expiry_bars: int) -> date`, `tokens.fmt_price(x)`, `events.earnings_snapshot(ticker, *, now=None, asker=...) -> EarningsSnapshot` (`reports: tuple[datetime, ...]` UTC, `query_ok: bool`), `trades._AttrPlan(dict)`.
- Produces (V267-29 reads the row key):
  - `order_line.order_mode(plan) -> str`: `"moo"` when `waits_for_open(plan)`, `"ext"` when `resting_model(plan)`, else `"rth"`.
  - `order_line.last_entry_session(plan) -> date`: `approx_last_trigger_session(issue_trade_date(plan.created_at).isoformat(), plan.expiry_bars)`.
  - `order_line.cancel_by(plan, now=None) -> datetime | None`: the entry order's cancel time; None unless the plan is PENDING with a resting entry (not `market`, not `moo`); None when `now` is given and the time is at or before it.
  - `order_line.earnings_note(plan, reports, cancel_at, now=None) -> str | None`.
  - `order_line.order_lines(plan, *, earnings_reports=()) -> list[str]`.
  - `order_line.order_line_doc(plan, *, earnings_reports=()) -> dict`: keys `entry` (trigger price), `stop`, `target` (TP1), `mode`, `cancel_by` (ISO string or None), `earnings_note`.
  - `ticket_for(..., earnings_reports: tuple = ())`: a PLACE ticket's `lines` end with `order_lines(plan, ...)`; DO-NOT-PLACE tickets are unchanged.
  - Trades rows (`/api/v1/trades`, `/trades/<id>`, trade commands; all built by `_row_from_plan`): key `order_line` = `order_line_doc(plan)` as a dict, no earnings fetch (note None); legacy rows `None`.

**Rules and copy (spec § 4, § 8; Handoff 13).**
- Line 1: `Order: entry <kind> <trigger> · stop <stop> · target <tp1>`, kind `limit` / `stop` (entry type `stop_entry`) / `market` / `market-on-open` (mode `moo`), prices by `tokens.fmt_price`.
- Line 2 by mode: `extended-hours / 23h eligible`, `regular hours only`, or `market-on-open: fills at the 09:30 auction`; for the first two, ` · cancel by <Ddd> <HH:MM> ET <YYYY-MM-DD>` when `cancel_by` is not None (e.g. `cancel by Mon 20:00 ET 2026-12-07`).
- Line 3, only when a report falls while the entry rests: `entry order rests through earnings <YYYY-MM-DD> after close` (report at or after that day's `session_close`, New York) or `... before open` (before 09:30). An intraday report gives no line. The window is (issue moment, `cancel_at`]; the issue moment is `now` when given, else `created_at` (a date-only stamp is 00:00 New York that day). No window (`cancel_at` None) → None.
- `cancel_by`: a one-session plan (`_has_session_window`) ends at `trade_date_end(_eligible_session(plan))`; any other plan at `trade_date_end(last_entry_session(plan))`. `instructions._cancel_line` uses `last_entry_session` too, so the two cancel statements never disagree (identical to today for date-only stamps and under `rth`).

- [ ] **Step 1: Write the failing tests**

`tests/presentation/test_order_line.py`:

```python
"""v267 § 4: the order line, its cancel-by time and the earnings warning."""
import datetime as dt

import pytest

from swingbot import config
from swingbot.core.market.session import US_MARKET_TZ as NY
from swingbot.core.presentation import order_line as ol
from tests.planning.test_plan_engine_model import _plan

UTC = dt.timezone.utc


@pytest.fixture(autouse=True)
def _model_23x5(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")


def _limit(**kw):
    base = dict(entry_type="limit", direction="bullish", trigger_price=100.0, entry_price=None,
                stop_loss=95.0, tp1=110.0, created_at="2026-12-04T19:30:00-05:00",
                expiry_bars=3, status="PENDING", ext_eligible=True)
    base.update(kw)
    return _plan(**base)


def _moo(**kw):
    return _limit(entry_type="market", waits_next_open=True, **kw)


@pytest.mark.parametrize("plan, mode", [
    (_limit(), "ext"), (_limit(ext_eligible=False), "rth"), (_limit(ext_eligible=None), "rth"),
    (_moo(), "moo"),
])
def test_mode_follows_the_resting_model(plan, mode):
    assert ol.order_mode(plan) == mode


def test_rth_model_never_rests(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert ol.order_mode(_limit()) == "rth"


def test_bar_count_plan_cancels_at_the_end_of_its_last_trade_date():
    assert ol.cancel_by(_limit()) == dt.datetime(2026, 12, 9, 20, 0, tzinfo=NY)


def test_an_evening_issue_counts_from_the_next_trade_date(monkeypatch):
    evening = _limit(created_at="2026-12-07T21:30:00-05:00", expiry_bars=1)
    assert ol.cancel_by(evening) == dt.datetime(2026, 12, 9, 20, 0, tzinfo=NY)
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert ol.cancel_by(evening) == dt.datetime(2026, 12, 8, 16, 0, tzinfo=NY)


def test_a_one_session_plan_cancels_at_its_session_end():
    outlook = _limit(entry_type="stop_entry", valid_session="2026-12-07")
    assert ol.cancel_by(outlook) == dt.datetime(2026, 12, 7, 20, 0, tzinfo=NY)


@pytest.mark.parametrize("plan", [
    _limit(status="ACTIVE"), _limit(entry_type="market"), _moo(),
])
def test_no_resting_entry_has_no_cancel_time(plan):
    assert ol.cancel_by(plan) is None


def test_a_cancel_time_already_past_is_none():
    assert ol.cancel_by(_limit(), now=dt.datetime(2026, 12, 9, 20, 0, tzinfo=NY)) is None
    assert ol.cancel_by(_limit(), now=dt.datetime(2026, 12, 9, 19, 0, tzinfo=NY)) is not None


def test_the_ext_order_lines():
    assert ol.order_lines(_limit()) == [
        "Order: entry limit 100.00 · stop 95.00 · target 110.00",
        "extended-hours / 23h eligible · cancel by Wed 20:00 ET 2026-12-09",
    ]


def test_the_regular_hours_line_and_the_moo_line():
    assert ol.order_lines(_limit(ext_eligible=False))[1] == (
        "regular hours only · cancel by Wed 20:00 ET 2026-12-09")
    assert ol.order_lines(_moo()) == [
        "Order: entry market-on-open 100.00 · stop 95.00 · target 110.00",
        "market-on-open: fills at the 09:30 auction",
    ]


CANCEL = dt.datetime(2026, 12, 9, 20, 0, tzinfo=NY)


@pytest.mark.parametrize("report, note", [
    (dt.datetime(2026, 12, 7, 21, 5, tzinfo=UTC), "entry order rests through earnings 2026-12-07 after close"),
    (dt.datetime(2026, 12, 8, 12, 0, tzinfo=UTC), "entry order rests through earnings 2026-12-08 before open"),
    (dt.datetime(2026, 12, 8, 15, 0, tzinfo=UTC), None),     # 10:00 New York: intraday
    (dt.datetime(2026, 12, 10, 12, 0, tzinfo=UTC), None),    # after the cancel time
    (dt.datetime(2026, 12, 3, 21, 5, tzinfo=UTC), None),     # before the issue
])
def test_earnings_note_names_a_report_while_the_entry_rests(report, note):
    assert ol.earnings_note(_limit(), (report,), CANCEL) == note


def test_no_window_no_note_and_the_note_joins_the_lines():
    report = dt.datetime(2026, 12, 7, 21, 5, tzinfo=UTC)
    assert ol.earnings_note(_limit(), (report,), None) is None
    assert ol.order_lines(_limit(), earnings_reports=(report,))[-1] == (
        "entry order rests through earnings 2026-12-07 after close")


def test_the_doc_shape():
    assert ol.order_line_doc(_limit()) == {
        "entry": 100.0, "stop": 95.0, "target": 110.0, "mode": "ext",
        "cancel_by": "2026-12-09T20:00:00-05:00", "earnings_note": None}
```

In `tests/presentation/test_instructions.py`: add the same autouse `_model_23x5`
fixture (import `config`), a test

```python
def test_a_place_ticket_ends_with_the_order_line_and_do_not_place_has_none():
    t = ins.ticket_for(_long_pending(), logged=True, not_logged_reason=None)
    assert t.lines[-2:] == ("Order: entry stop 102.50 · stop 98.40 · target 106.00",
                            "regular hours only · cancel by Thu 20:00 ET 2026-09-17")
    no = ins.ticket_for(_long_pending(), logged=False, not_logged_reason="already open")
    assert not any(line.startswith("Order:") for line in no.lines)
```

and append those two lines to every exact `t.lines == (...)` tuple of a PLACE
ticket (`git grep -n "t.lines == (" tests/presentation/test_instructions.py`;
for `_short_pending`, created `2026-09-11` with 3 bars:
`"Order: entry stop 97.50 · stop 101.60 · target 94.00"`,
`"regular hours only · cancel by Wed 20:00 ET 2026-09-16"`).

In `tests/admin/test_api_v1_trades.py`: add `"order_line": (dict, type(None)),`
to `TRADE_ROW` after `"trigger_price"`, and:

```python
from swingbot.admin.api_v1 import trades as trades_mod  # noqa: E402


def test_a_plan_row_carries_its_order_line_and_a_legacy_row_none(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    row = trades_mod._row_from_plan(dict(_plan("p1"), ext_eligible=True, entry_type="limit"),
                                    None, set())
    assert row["order_line"]["mode"] == "ext"
    assert row["order_line"]["earnings_note"] is None
    legacy = trades_mod._row_from_trade(LEGACY_TRADE, set())     # the file's own legacy-row record
    assert legacy["order_line"] is None


def test_a_broken_order_line_never_breaks_the_row(monkeypatch):
    def boom(plan, **kw):
        raise ValueError("bad stamp")
    monkeypatch.setattr(trades_mod, "order_line_doc", boom)
    assert trades_mod._row_from_plan(_plan("p1"), None, set())["order_line"] is None
```

(import `config` from `swingbot` if the file lacks it; `LEGACY_TRADE` stands for the
legacy trade dict the file already seeds for its legacy-row tests, reuse it rather than a
hand-built one, since `_row_from_trade` reads many keys).

In `tests/admin_perf/golden_book.py`, extend the `trades` and `trades_open`
entries of `ADDED_POINTERS` with
`f"/items/{i}/order_line": "v267 V267-22 order line; tests/admin/test_api_v1_trades.py"`
for the same index ranges (merge the two comprehensions into one dict per endpoint).

- [ ] **Step 2: Run them to verify they fail**

Run:
```bash
python scripts/dev/testrun.py file tests/presentation/test_order_line.py
python scripts/dev/testrun.py file tests/presentation/test_instructions.py
python scripts/dev/testrun.py file tests/admin/test_api_v1_trades.py
```
Expected: FAIL — `ModuleNotFoundError: ... order_line`, the ticket tuples lack the order lines, `TRADE_ROW` missing key `order_line`.

- [ ] **Step 3: Create `swingbot/core/presentation/order_line.py`**

Module docstring: "v267 § 4: the order line an alert carries — entry, stop,
target, whether it rests 23h, when to cancel it, and an earnings warning. Pure
except `cancel_by`'s optional `now`; reads plan stamps, never fetches."
Imports: `datetime as dt`; `from swingbot.core.market.session import RTH_OPEN, US_MARKET_TZ, session_close`;
`from swingbot.core.planning import session_expiry`;
`from swingbot.core.planning.gap_reclaim import waits_for_open`;
`from swingbot.core.planning.plan_manager import _eligible_session, _has_session_window, resting_model`;
`from swingbot.core.planning.plan_types import PlanStatus`;
`from swingbot.core.presentation import tokens`;
`from swingbot.core.presentation.instructions import approx_last_trigger_session`
(`instructions` imports this module lazily inside functions: no cycle).

Constants: `MODE_TEXT = {"ext": "extended-hours / 23h eligible", "rth": "regular hours only", "moo": "market-on-open: fills at the 09:30 auction"}`;
`_ENTRY_KIND = {"limit": "limit", "stop_entry": "stop", "market": "market"}`.

Functions (signatures from Interfaces, one-line docstrings); the bodies with a choice:

```python
def cancel_by(plan, now=None) -> dt.datetime | None:
    if plan.status != PlanStatus.PENDING or plan.entry_type == "market":
        return None
    if _has_session_window(plan):
        day = _eligible_session(plan)
        end = session_expiry.trade_date_end(day) if day is not None else None
    else:
        end = session_expiry.trade_date_end(last_entry_session(plan))
    if end is None or (now is not None and end <= now):
        return None
    return end


def _issued_at(plan) -> dt.datetime:
    text = str(plan.created_at)
    moment = dt.datetime.fromisoformat(text)
    if len(text) <= 10 or moment.tzinfo is None:
        moment = moment.replace(tzinfo=US_MARKET_TZ)
    return moment


def _report_side(report: dt.datetime) -> str | None:
    local = report.astimezone(US_MARKET_TZ)
    if local.time() < RTH_OPEN:
        return "before open"
    return "after close" if local.time() >= session_close(local.date()) else None


def earnings_note(plan, reports, cancel_at, now=None) -> str | None:
    if cancel_at is None:
        return None
    start = now if now is not None else _issued_at(plan)
    for report in sorted(reports):
        side = _report_side(report)
        if start < report <= cancel_at and side is not None:
            return f"entry order rests through earnings {report.astimezone(US_MARKET_TZ):%Y-%m-%d} {side}"
    return None
```

`order_lines`: kind = `"market-on-open"` when the mode is `moo`, else
`_ENTRY_KIND.get(plan.entry_type, plan.entry_type)`; line 1 and line 2 per the
copy rules (line 2's cancel suffix formatted
`f" · cancel by {at:%a %H:%M} ET {at:%Y-%m-%d}"` on the New York time of
`cancel_by(plan)`); line 3 is `earnings_note(plan, earnings_reports, cancel_by(plan))`
when not None. `order_line_doc` returns the six keys, `cancel_by` as
`.isoformat()` or None.

- [ ] **Step 4: Thread it into the ticket (`swingbot/core/presentation/instructions.py`)**

- `_cancel_line`: replace the `approx_last_trigger_session(...)` call with
  `last_entry_session(plan)`, imported inside the function from
  `swingbot.core.presentation.order_line` (comment: "lazy: order_line imports
  this module").
- `ticket_for` gains keyword `earnings_reports: tuple = ()`; for a logged
  ticket, after the stop-entry cancel line, extend `lines` with
  `order_lines(plan, earnings_reports=earnings_reports)` (lazy import as
  above). Docstring: "v267: a PLACE ticket ends with the order line
  (`order_line.order_lines`)."

- [ ] **Step 5: Earnings into the ticket (`swingbot/core/scanning/execution_embeds.py`)**

Add `from swingbot.core.market.events import earnings_snapshot` and
`from swingbot.core.marketdata.shared.kinds import Asker`, and
`_ticket_earnings(plan) -> tuple`:

```python
    try:
        snap = earnings_snapshot(plan.ticker, asker=Asker.SCAN)
    except Exception as exc:  # noqa: BLE001 - a warning line must never block the alert
        swallowed(log, "scan.ticket_earnings", exc, "earnings read failed for %s", plan.ticker,
                  level=logging.DEBUG)
        return ()
    return snap.reports if snap.query_ok else ()
```

Docstring: "v267 § 4: the report times for the order line's earnings warning
(the scan already warmed this snapshot); () on a failed or unconfirmed query."
In `build_ticket_embed` pass
`earnings_reports=_ticket_earnings(plan) if item.paper_logged else ()` to
`ticket_for`. Add to `tests/presentation/test_order_line.py`:

```python
def test_ticket_earnings_reads_a_confirmed_snapshot_only(monkeypatch):
    from swingbot.core.market.events import EarningsSnapshot
    from swingbot.core.scanning import execution_embeds as ee
    report = dt.datetime(2026, 12, 7, 21, 5, tzinfo=UTC)
    snap = EarningsSnapshot(report, (report,), True, "yfinance")
    monkeypatch.setattr(ee, "earnings_snapshot", lambda t, **kw: snap)
    assert ee._ticket_earnings(_limit()) == (report,)
    monkeypatch.setattr(ee, "earnings_snapshot",
                        lambda t, **kw: EarningsSnapshot(report, (report,), False, "yfinance"))
    assert ee._ticket_earnings(_limit()) == ()
    monkeypatch.setattr(ee, "earnings_snapshot", lambda t, **kw: 1 / 0)
    assert ee._ticket_earnings(_limit()) == ()
```

- [ ] **Step 6: The trades rows (`swingbot/admin/api_v1/trades.py`)**

Import `from swingbot.core.presentation.order_line import order_line_doc`.
Add `_order_line(plan: dict) -> dict | None` beside `_close_reason`:

```python
    try:
        return order_line_doc(_AttrPlan(plan))
    except Exception as exc:  # noqa: BLE001 - one odd record must not fail the trades page
        swallowed(log, "admin.trades.order_line", exc, "order line failed for %s",
                  plan.get("plan_id"), level=logging.DEBUG)
        return None
```

(add the `logging`/`swallowed`/`log` imports the module lacks). In
`_row_from_plan` add `"order_line": _order_line(plan),` after
`"trigger_price"` (a call, no branch: the function stays at 15). In
`_row_from_trade` add `"order_line": None,` at the same place. No earnings
fetch: the row's `earnings_note` stays None (page loads never fetch).

- [ ] **Step 7: Run the tests to verify they pass, and the neighbours**

Run:
```bash
python scripts/dev/testrun.py file tests/presentation/test_order_line.py
python scripts/dev/testrun.py file tests/presentation/test_instructions.py
python scripts/dev/testrun.py file tests/admin/test_api_v1_trades.py
python scripts/dev/testrun.py file tests/admin_perf/test_trades_conditional_audit.py
python scripts/dev/testrun.py suite admin-perf
python scripts/dev/testrun.py file tests/admin_market/test_page_loads_never_fetch.py
python scripts/dev/testrun.py file tests/scanning/test_execution_embeds.py
python scripts/dev/complexity_gate.py
```
(`testrun.py suites` lists the exact name of the `tests/admin_perf/` suite if
it is not `admin-perf`; a missing `test_execution_embeds.py` is skipped.)
Expected: `0 failed`, `0 xfailed` on each; no complexity regression
(`_row_from_plan` stays 15, `ticket_for` +1, every new function < 8).

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/presentation/order_line.py swingbot/core/presentation/instructions.py swingbot/core/scanning/execution_embeds.py swingbot/admin/api_v1/trades.py tests/presentation/test_order_line.py tests/presentation/test_instructions.py tests/admin/test_api_v1_trades.py tests/admin_perf/golden_book.py
git commit -m "feat(v267): order line with cancel-by and earnings warning on alerts and trades rows (V267-22)"
```

### Task V267-23: Fill and exit embeds show session and print

**Model:** sonnet — one pure formatter over event detail keys fixed by V267-10/12/15, plus one field per embed builder; the copy is fixed by the spec.

**Files:**
- Modify: `swingbot/core/scanning/lifecycle_embeds.py` (`_filled_fields` :367-371, `_closed_fields` :403-409; new `session_print_line`, `_print_clock`, `_verb_and_price`, `_add_session_field`, `_PHASE_WORDS`, `_CLOSE_VERBS`)
- Test: `tests/scanning/test_lifecycle_session_print.py` (create)

**Interfaces:**
- Consumes:
  - V267-15: `filled` and `closed` events carry `detail["phase"]`, the v266 phase of the print (else of the poll): `overnight`, `premarket`, `regular`, `afterhours`, `pause`, `closed`. Under `rth` the same names (v266 maps them onto `session_state`). Events from before v267 have no `phase`.
  - V267-10 / V267-12: `detail["print"]` = `PrintObs.to_doc()` (`price, at, source, sampled, quote_age_s, half_spread`; `at` ISO, UTC) when booked from an observation.
  - Existing detail keys: `filled` → `entry_price`; `closed` → `exit_price`, `reason`, and `leg` (with `r`, the closing leg's R) on most closes.
- Produces: `lifecycle_embeds.session_print_line(transition: str, detail: dict) -> str | None`.

**Rules and copy (spec § 8; controller-accepted: outside regular only).**
- The line exists only for `filled` and `closed` with a `phase` other than `regular`; otherwise None, so every regular-hours embed and every pre-v267 event renders exactly as today.
- Shape: `<verb> · <phase word>[ <HH:MM> ET] at <price>[ (<R>)][ · sampled]`. Verb: `filled`; for `closed`, `stopped` (reasons `loss`, `scratch`), `target hit` (`win`), else `exited`. Phase words: `overnight`, `pre-market`, `after-hours`, `pause`, `closed`; an unknown phase is printed as is. Time: the print's `at` in New York, only when there is a readable print (a naive stamp is UTC). R: the closing leg's `r` as `+1.35R` / `−1.35R` (Unicode minus), closes only, when present. `· sampled` when the print is flagged `sampled`.
- Spec example, verbatim: `stopped · overnight 02:14 ET at 41.20 (−1.35R)`.
- The embeds add one field, name `Session`, `inline=False`, after their existing fields.

- [ ] **Step 1: Write the failing tests**

`tests/scanning/test_lifecycle_session_print.py`:

```python
"""v267 § 8: fill and exit embeds show their session and print."""
import pytest

from swingbot.core.planning.plan_manager import PlanEvent
from swingbot.core.scanning import lifecycle_embeds as le
from swingbot.core.scanning.embeds import build_plan_event_embed
from tests.planning.test_plan_manager_active import _active

PRINT = {"price": 41.2, "at": "2026-12-07T07:14:00+00:00", "source": "alpaca-1m",
         "sampled": False, "quote_age_s": 3.0, "half_spread": 0.02}


def test_the_spec_example():
    detail = {"phase": "overnight", "reason": "loss", "exit_price": 41.2,
              "leg": {"r": -1.35}, "print": PRINT}
    assert le.session_print_line("closed", detail) == "stopped · overnight 02:14 ET at 41.20 (−1.35R)"


@pytest.mark.parametrize("transition, detail, line", [
    ("filled", {"phase": "premarket", "entry_price": 100.05,
                "print": {**PRINT, "at": "2026-12-07T13:02:00+00:00"}},
     "filled · pre-market 08:02 ET at 100.05"),
    ("closed", {"phase": "afterhours", "reason": "win", "exit_price": 110.0, "leg": {"r": 2.0}},
     "target hit · after-hours at 110.00 (+2.00R)"),
    ("closed", {"phase": "overnight", "reason": "tp1_runner_trail", "exit_price": 104.0},
     "exited · overnight at 104.00"),
    ("filled", {"phase": "overnight", "entry_price": 99.5,
                "print": {**PRINT, "sampled": True, "at": "2026-12-07T07:14:00"}},
     "filled · overnight 02:14 ET at 99.50 · sampled"),
    ("closed", {"phase": "overnight", "reason": "loss", "exit_price": 94.0,
                "print": {**PRINT, "at": "garbled"}},
     "stopped · overnight at 94.00"),
    ("closed", {"phase": "weird", "reason": "scratch", "exit_price": 100.0},
     "stopped · weird at 100.00"),
])
def test_the_line_per_phase_and_print(transition, detail, line):
    assert le.session_print_line(transition, detail) == line


@pytest.mark.parametrize("transition, detail", [
    ("filled", {"phase": "regular", "entry_price": 100.0}),
    ("closed", {"reason": "loss", "exit_price": 95.0}),            # pre-v267 event: no phase
    ("tp1_partial", {"phase": "overnight", "exit_price": 110.0}),
    ("near_stop", {"phase": "overnight"}),
])
def test_no_line_in_regular_hours_or_for_other_events(transition, detail):
    assert le.session_print_line(transition, detail) is None


def _session(embed):
    return [f.value for f in embed.fields if f.name == "Session"]


def test_the_close_embed_carries_the_session_field():
    detail = {"phase": "overnight", "reason": "loss", "exit_price": 94.0,
              "leg": {"r": -1.2}, "print": PRINT}
    embed = build_plan_event_embed(_active(), PlanEvent("p1", "closed", detail))
    assert _session(embed) == ["stopped · overnight 02:14 ET at 94.00 (−1.20R)"]


def test_the_fill_embed_carries_it_and_regular_hours_do_not():
    filled = PlanEvent("p1", "filled", {"phase": "overnight", "entry_price": 100.0})
    assert _session(build_plan_event_embed(_active(), filled)) == ["filled · overnight at 100.00"]
    regular = PlanEvent("p1", "filled", {"phase": "regular", "entry_price": 100.0})
    assert _session(build_plan_event_embed(_active(), regular)) == []
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_lifecycle_session_print.py`
Expected: FAIL — `AttributeError: module ... lifecycle_embeds has no attribute 'session_print_line'`.

- [ ] **Step 3: Implement in `swingbot/core/scanning/lifecycle_embeds.py`**

Imports: `from datetime import datetime, timezone` (widen the existing
`datetime` import) and `from swingbot.core.market.session import US_MARKET_TZ`.
Below `CLOSE_REASON_STYLES` add:

```python
#: v267 § 8: how a v266 phase reads on an embed; "regular" never gets a line.
_PHASE_WORDS = {"overnight": "overnight", "premarket": "pre-market",
                "afterhours": "after-hours", "pause": "pause", "closed": "closed"}
_CLOSE_VERBS = {"loss": "stopped", "scratch": "stopped", "win": "target hit"}
```

Helpers, each with a one-line docstring:
- `_print_clock(doc: dict | None) -> str | None` — `f"{at:%H:%M} ET"` of
  `datetime.fromisoformat(doc["at"])` (naive → `replace(tzinfo=timezone.utc)`)
  in `US_MARKET_TZ`; None when `doc` is falsy, `at` missing or unparseable
  (`ValueError`, `TypeError`).
- `_verb_and_price(transition: str, detail: dict) -> tuple[str, float | None]` —
  `("filled", detail.get("entry_price"))` for a fill, else
  `(_CLOSE_VERBS.get(detail.get("reason"), "exited"), detail.get("exit_price"))`.

```python
def session_print_line(transition: str, detail: dict) -> str | None:
    """v267 § 8: "stopped · overnight 02:14 ET at 41.20 (−1.35R)" for a fill or
    close outside regular hours; None in regular hours and for every other event."""
    phase = detail.get("phase")
    if transition not in ("filled", "closed") or phase in (None, "regular"):
        return None
    verb, price = _verb_and_price(transition, detail)
    doc = detail.get("print") or {}
    head = " ".join(p for p in (f"{verb} · {_PHASE_WORDS.get(phase, phase)}", _print_clock(doc),
                                f"at {price:.2f}" if price is not None else None) if p)
    r = (detail.get("leg") or {}).get("r") if transition == "closed" else None
    if r is not None:
        head += " (" + f"{r:+.2f}R".replace("-", "−") + ")"
    return head + (" · sampled" if doc.get("sampled") else "")
```

- `_add_session_field(embed, transition: str, d: dict) -> None` — adds
  `name="Session", value=line, inline=False` when `session_print_line` gives a line.
- `_filled_fields`: last line `_add_session_field(embed, "filled", d)`.
- `_closed_fields`: last line `_add_session_field(embed, "closed", d)`.

- [ ] **Step 4: Run the tests to verify they pass, and the embed neighbours**

Run:
```bash
python scripts/dev/testrun.py file tests/scanning/test_lifecycle_session_print.py
python scripts/dev/testrun.py file tests/scanning/test_lifecycle_notifications.py
python scripts/dev/testrun.py file tests/scanning/test_lifecycle_push.py
python scripts/dev/testrun.py file tests/scanning/test_lifecycle_embeds_limit_cancels.py
python scripts/dev/complexity_gate.py
```
Expected: `0 failed`, `0 xfailed` on each (existing events carry no `phase` or a
`regular` one, so their fields are unchanged); no complexity regression
(`session_print_line` about 9, the helpers < 5).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/lifecycle_embeds.py tests/scanning/test_lifecycle_session_print.py
git commit -m "feat(v267): fill and exit embeds show their session and print (V267-23)"
```
