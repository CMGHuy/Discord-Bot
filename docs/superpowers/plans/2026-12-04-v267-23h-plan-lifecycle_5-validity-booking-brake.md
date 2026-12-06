# v267 — 23h plan lifecycle, part 5: validity, booking, brake (V267-14..V267-16)

**Spec:** [2026-12-04-v267-23h-plan-lifecycle-design.md](../specs/2026-12-04-v267-23h-plan-lifecycle-design.md)

Global constraints, Review Focus, parallelisation and the task ledger live in
the index, [`2026-12-04-v267-23h-plan-lifecycle_0-index.md`](2026-12-04-v267-23h-plan-lifecycle_0-index.md);
every task here implicitly includes them, and the index's `## Handoff`
decisions are fixed (item 1: the brake is the existing throttle plus the
`EXT_LOSS_STREAK` flip, no daily or weekly cap; item 2: the brake is the
`killswitch` row `ext_brake`, never a `.env` write; item 5: shares fixed at
issue; item 8: outlook plans rest from issue). This part finishes the
`PlanManager` chain: one-session validity on trade dates with the 20:00
New York end (V267-14), the live arm's net R booked once with the fill and
exit sessions stamped and shares fixed at issue (V267-15), and the brake's
bookkeeping with a Discord notice on every flip (V267-16).

**Clock constants used by the tests** (as in part 4). Under `23x5` (v266):
Friday 2026-12-04 19:30 ET is afterhours; Friday 20:00 closes the week;
Sunday 2026-12-06 21:00 ET opens it (overnight, trade date Monday
2026-12-07); Monday 02:13-02:15 is overnight; Monday 09:30-16:00 regular;
Monday 19:58-19:59 afterhours; Monday 20:30 pause; Monday 21:01 overnight
dated Tuesday 2026-12-08. December is EST (UTC−5).

**Test helpers reused** (created by part 4, do not redefine):
`tests/planning/test_plan_manager_ext_feed.py` gives `_Tape` (`at(price, now,
bid=None, ask=None)` sets the poll price and a quote whose `trade_at` is 5 s
before `now`; `bars` is a list of frames served one per poll), `_bars(*rows)`,
`_et(day, hh, mm, ss=0)` (December 2026, New York) and `_tr(events)`;
`tests/planning/test_plan_manager_ext_entries.py` gives `_limit(**kw)` (a
bullish limit plan, trigger 100, stop 95, tp1 110, `ext_eligible=True`),
`_outlook(**kw)` (the same as an outlook stop entry, `valid_session
2026-12-07`) and `_env(plan)` → `(tape, store, mgr)`. Both test modules pin
`SESSION_MODEL=23x5`, `INTRADAY_RTH_ONLY`, `EXT_PRINT_BAND_R=0.10` and
`EXT_QUOTE_MAX_AGE_S=60` in an autouse fixture; every new test module here
repeats that fixture.

# Phase 5 — Validity, booking, brake

### Task V267-14: Validity: trade-date sessions and 20:00 expiry

**Model:** sonnet — a contained clock change across four callers with byte-identical `rth` pins; the window logic is small but decides when resting orders die.

**Files:**
- Modify: `swingbot/core/planning/session_expiry.py` (new `EXT_SESSION_END`, `trade_date_end`, `issue_trade_date`, `today_trade_date`)
- Modify: `swingbot/core/planning/plan_manager.py` (`_session_window` :1119-1140, `_expire_window` :1142-1149, new `_window_at`, `_window_open`; module `_bars_since` :2110-2114)
- Modify: `swingbot/admin/api_v1/live.py` (`_session_expiry` :91-98)
- Modify: `swingbot/commands/views.py` (`_sessions_left` :154-159)
- Test (modify; created by V267-12): `tests/planning/test_plan_manager_ext_entries.py` (drop the `window_open` stub)
- Modify: `tests/planning/test_next_session_window.py`, `tests/planning/test_compression_short_fill.py`, `tests/live_api/test_live_endpoint.py` (pin `SESSION_MODEL=rth`: they encode the 16:00 close)
- Test: `tests/planning/test_v267_validity.py` (create; suite `planning-plans`)

**Interfaces:**
- Consumes:
  - v266: `session.session_model()`, `session.trade_date(now) -> date | None`.
  - V267-11/V267-12: `PlanManager._obs: PrintObs | None` (its `at` is an ISO stamp), `ExtFeedMixin._rests_entry(plan) -> bool`; the feeder steps a resting PENDING plan outside regular and returns `[]` for any other PENDING plan there.
  - Existing: `session_expiry.classify_expiry`, `_eligible_session`, `_window_reason`, `now_et`, `RTH_OPEN`, `session_close`, `nyse_calendar`, `market_today`.
- Produces (consumed by V267-15, V267-22):
  - `session_expiry.trade_date_end(day: dt.date) -> dt.datetime` — aware, New York: `datetime.combine(day, EXT_SESSION_END)` (20:00) under `23x5`, `datetime.combine(day, session_close(day))` under `rth`.
  - `session_expiry.issue_trade_date(stamp) -> dt.date` — the trade date a plan stamp belongs to (`23x5`); under `rth` `date.fromisoformat(str(stamp)[:10])`, today's `_sessions_left` rule.
  - `session_expiry.today_trade_date(now=None) -> dt.date` — `trade_date(now) or market_today(now)` under `23x5`, `market_today(now)` under `rth`.
  - `PlanManager._expire_window(plan, eligible, end: datetime)` — `expires_at` and the CANCELLED `at` are `end.isoformat()`.

**Rules this task fixes (spec § 4, Handoff 8).**
- A one-session plan (outlook `valid_session = D`, or the compression short's
  next session) ends at `trade_date_end(D)`: 20:00 New York under `23x5`, the
  official close under `rth` (unchanged, half-days included).
- The window of a plan whose entry rests (`_rests_entry`: an outlook stop
  entry or a limit, `ext_eligible`, `23x5`) opens at issue: every live print
  before the end may fill it, so a plan issued Friday 19:30 for Monday is
  resting at Sunday 21:00. Every other one-session plan keeps today's opening,
  D's 09:30 (`RTH_OPEN`), and gains only the later end.
- When the feeder steps an observation (`_obs` set) the window is judged at the
  observation's own time: a minute bar at 19:59 read by the 21:01 poll still
  fills; the 21:01 print itself expires the plan.
- Expiry delivery stays at-least-once: a non-resting plan is not stepped
  outside regular (V267-12), so its expiry lands on its next regular poll and
  `expires_at` still records D's 20:00.
- Session counts count trade dates under `23x5`: `_sessions_left` and the
  live bar-count expiry (`_bars_since`) count sessions after the issue's
  trade date (a plan issued Thursday 21:30 ET belongs to Friday). `rth` keeps
  both rules byte for byte. `DEFAULT_EXPIRY_BARS`, `LIMIT_EXPIRY_BARS` and
  `lifecycle.pending_expired` are unchanged (they compare counts).

- [ ] **Step 1: Write the failing tests** in `tests/planning/test_v267_validity.py`

```python
"""v267 § 4: validity on trade dates -- the 20:00 New York end, the window open at issue."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import pytest

from swingbot import config
from swingbot.admin.api_v1 import live
from swingbot.commands import views
from swingbot.core.market.session import US_MARKET_TZ
from swingbot.core.planning import plan_manager, session_expiry
from swingbot.core.planning.plan_engine import PlanStatus
from tests.planning.test_plan_engine_model import _plan
from tests.planning.test_plan_manager_ext_entries import _env, _outlook
from tests.planning.test_plan_manager_ext_feed import _bars, _et, _tr

UTC = dt.timezone.utc
MON = dt.date(2026, 12, 7)
FRI_1930 = "2026-12-05T00:30:00+00:00"            # Friday 2026-12-04 19:30 ET
END = "2026-12-07T20:00:00-05:00"


@pytest.fixture(autouse=True)
def _model(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "EXT_PRINT_BAND_R", 0.10)
    monkeypatch.setattr(config, "EXT_QUOTE_MAX_AGE_S", 60)


@pytest.fixture
def rth(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")


# --- the end of a trade date ---------------------------------------------------

@pytest.mark.parametrize("day", [MON, dt.date(2026, 11, 27)])     # a full day and a half-day
def test_one_session_ends_at_2000_new_york(day):
    assert session_expiry.trade_date_end(day) == dt.datetime.combine(
        day, dt.time(20, 0), tzinfo=US_MARKET_TZ)


@pytest.mark.parametrize("day, close", [(MON, dt.time(16, 0)), (dt.date(2026, 11, 27), dt.time(13, 0))])
def test_under_rth_it_ends_at_the_official_close(rth, day, close):
    assert session_expiry.trade_date_end(day) == dt.datetime.combine(day, close, tzinfo=US_MARKET_TZ)


def test_the_admin_expiry_is_2000_new_york_in_utc():
    assert live._session_expiry("2026-12-07") == dt.datetime(2026, 12, 8, 1, 0, tzinfo=UTC)


def test_the_admin_expiry_under_rth_is_the_close(rth):
    assert live._session_expiry("2026-12-07") == dt.datetime(2026, 12, 7, 21, 0, tzinfo=UTC)


# --- session counts on trade dates ---------------------------------------------

@pytest.mark.parametrize("stamp, day", [
    ("2026-12-04", dt.date(2026, 12, 4)),                      # date-only
    ("2026-12-04T00:00:00+00:00", dt.date(2026, 12, 4)),       # a stored date-only stamp
    ("2026-12-03T15:00:00+00:00", dt.date(2026, 12, 3)),       # Thursday 10:00 ET, regular
    ("2026-12-03T23:30:00-05:00", dt.date(2026, 12, 4)),       # Thursday 21:30 ET, overnight
    ("2026-12-05T01:30:00+00:00", dt.date(2026, 12, 4)),       # Friday 20:30 ET, week closed
])
def test_a_stamp_belongs_to_its_trade_date(stamp, day):
    assert session_expiry.issue_trade_date(stamp) == day


def test_under_rth_the_stamp_keeps_its_date_prefix(rth):
    assert session_expiry.issue_trade_date("2026-12-03T23:30:00-05:00") == dt.date(2026, 12, 3)


def test_sunday_night_is_already_mondays_trade_date():
    assert session_expiry.today_trade_date(_et(6, 21, 30)) == MON


def test_sunday_night_under_rth_is_sunday(rth):
    assert session_expiry.today_trade_date(_et(6, 21, 30)) == dt.date(2026, 12, 6)


def test_sessions_left_counts_from_the_issue_trade_date():
    plan = _plan(created_at="2026-12-03T23:30:00-05:00", expiry_bars=5)
    assert views._sessions_left(plan, _et(4, 10, 0)) == 5        # issued in Friday's trade date


def test_sessions_left_under_rth_is_unchanged(rth):
    plan = _plan(created_at="2026-12-03T23:30:00-05:00", expiry_bars=5)
    assert views._sessions_left(plan, _et(4, 10, 0)) == 4        # Friday spent, as today


def _daily_dec(monkeypatch):
    index = pd.DatetimeIndex(["2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08"])
    frame = pd.DataFrame({"Close": [1.0] * 5}, index=index)
    monkeypatch.setattr(plan_manager, "_manager_daily", lambda ticker: frame)


def test_the_live_bar_count_counts_sessions_after_the_issue_trade_date(monkeypatch):
    _daily_dec(monkeypatch)
    assert plan_manager._bars_since("AAPL", "2026-12-03T23:30:00-05:00") == 2   # Mon, Tue


def test_the_live_bar_count_under_rth_is_unchanged(monkeypatch, rth):
    _daily_dec(monkeypatch)
    assert plan_manager._bars_since("AAPL", "2026-12-03T23:30:00-05:00") == 3   # Fri, Mon, Tue


# --- the window of a resting plan ----------------------------------------------

def test_a_friday_1930_plan_is_still_resting_at_sunday_2100():
    tape, store, mgr = _env(_outlook(created_at=FRI_1930))
    assert _tr(mgr.poll(now=tape.at(99.5, _et(6, 21, 1), 99.4, 99.6))) == []
    assert store.get("p1").status == PlanStatus.PENDING
    events = mgr.poll(now=tape.at(100.4, _et(6, 21, 2), 100.3, 100.5))
    assert _tr(events) == ["filled"]
    assert events[0].detail["entry_price"] == 100.4


def test_the_window_ends_at_2000_new_york_on_d():
    tape, store, mgr = _env(_outlook(created_at=FRI_1930))
    assert _tr(mgr.poll(now=tape.at(99.5, _et(7, 19, 58), 99.4, 99.6))) == []
    events = mgr.poll(now=tape.at(99.5, _et(7, 21, 1), 99.4, 99.6))
    assert _tr(events) == ["cancelled_expired"]
    assert events[0].detail["expires_at"] == END
    plan = store.get("p1")
    assert plan.status == PlanStatus.CANCELLED
    assert plan.status_history[-1]["at"] == END
    assert plan.status_history[-1]["reason"] == "no_session_data"


def test_a_bar_before_2000_read_after_the_pause_still_fills():
    tape, store, mgr = _env(_outlook(created_at=FRI_1930))
    mgr.poll(now=tape.at(99.5, _et(7, 19, 58), 99.4, 99.6))
    tape.bars = [_bars((_et(7, 19, 59), 99.6, 100.2, 99.5, 99.7))]
    events = mgr.poll(now=tape.at(99.7, _et(7, 21, 1), 99.6, 99.8))
    assert _tr(events) == ["filled"]
    assert events[0].detail["entry_price"] == 100.0          # the bar opened below the trigger


def test_a_non_resting_outlook_plan_waits_for_regular_and_keeps_the_2000_stamp():
    tape, store, mgr = _env(_outlook(created_at=FRI_1930, ext_eligible=False))
    assert _tr(mgr.poll(now=tape.at(100.4, _et(6, 21, 2), 100.3, 100.5))) == []
    assert _tr(mgr.poll(now=tape.at(100.4, _et(7, 16, 30), 100.3, 100.5))) == []
    assert store.get("p1").status == PlanStatus.PENDING
    events = mgr.poll(now=tape.at(99.0, _et(8, 9, 31), 98.9, 99.1))
    assert _tr(events) == ["cancelled_expired"]
    assert events[0].detail["expires_at"] == END


def test_rth_keeps_the_pre_open_block_and_the_close(rth):
    tape, store, mgr = _env(_outlook(created_at=FRI_1930))
    assert _tr(mgr.poll(now=tape.at(100.4, _et(7, 9, 0), 100.3, 100.5))) == []
    events = mgr.poll(now=tape.at(99.0, _et(7, 16, 5), 98.9, 99.1))
    assert _tr(events) == ["cancelled_expired"]
    assert events[0].detail["expires_at"] == "2026-12-07T16:00:00-05:00"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/planning/test_v267_validity.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.planning.session_expiry' has no attribute 'trade_date_end'`.

- [ ] **Step 3: Add the trade-date helpers to `swingbot/core/planning/session_expiry.py`**

Import `market_today`, `session_model`, `trade_date` beside the existing
names from `swingbot.core.market.session`. Add `EXT_SESSION_END =
dt.time(20, 0)` (comment: "the end of a trade date under 23x5, v266
afterhours") and the three functions of the Interfaces block, each with a
one-line docstring. `issue_trade_date` is the one with a choice in it:

```python
def issue_trade_date(stamp) -> dt.date:
    text = str(stamp)
    if session_model() != "23x5":
        return dt.date.fromisoformat(text[:10])               # today's _sessions_left rule
    moment = dt.datetime.fromisoformat(text)
    if moment.tzinfo is None:
        if moment.time() == dt.time(0):
            return moment.date()                                # date-only
        moment = moment.replace(tzinfo=US_MARKET_TZ)
    elif moment.astimezone(dt.timezone.utc).time() == dt.time(0):
        return moment.astimezone(dt.timezone.utc).date()       # stored date-only (UTC midnight)
    return trade_date(moment) or moment.astimezone(US_MARKET_TZ).date()
```

Extend the module docstring by one paragraph: "v267: a one-session plan
ends at `trade_date_end(D)` (20:00 New York under 23x5, D's close under
rth); session counts run on trade dates (`issue_trade_date`,
`today_trade_date`). `classify_expiry` still judges D from its RTH bars."

- [ ] **Step 4: Rework the window in `swingbot/core/planning/plan_manager.py`**

```python
    def _session_window(self, plan: TradePlanV2, now) -> list[PlanEvent] | None:
        eligible = _eligible_session(plan)
        if eligible is None:
            return None
        at, end = self._window_at(now), session_expiry.trade_date_end(eligible)
        if at >= end:
            return self._expire_window(plan, eligible, end)
        return None if self._window_open(plan, eligible, at) else []
```

- `_window_at(self, now) -> datetime`: with `self._obs` set,
  `datetime.fromisoformat(self._obs.at)` (naive read as UTC); otherwise
  `now_et(now)`. Aware in both cases.
- `_window_open(self, plan, eligible, at) -> bool`: `True` when
  `self._rests_entry(plan)` (opened at issue); otherwise
  `at >= datetime.combine(eligible, RTH_OPEN, tzinfo=US_MARKET_TZ)`.
- `_expire_window(self, plan, eligible, end)`: `closed_at = end.isoformat()`;
  the rest unchanged.
- Docstring of `_session_window`: replace "The window ends at the session's
  official close (13:00 ET on a half-day, see session_close)" with "The
  window ends at `session_expiry.trade_date_end(D)`: 20:00 New York under
  23x5, the official close under rth (13:00 on a half-day). A plan whose
  entry rests (v267, `_rests_entry`) is open from issue; every other plan
  from D's 09:30. A fed observation is judged at its own time." Keep the
  at-least-once paragraph.
- `_bars_since`: under `session_model() == "23x5"` return
  `int((index.normalize() > pd.Timestamp(session_expiry.issue_trade_date(created_at))).sum())`
  (local `import pandas as pd`), otherwise today's body. Comment: "v267 § 4:
  sessions after the issue's trade date".

- [ ] **Step 5: Move the two other callers**

- `swingbot/admin/api_v1/live.py::_session_expiry`: keep the parse; return
  `trade_date_end(day).astimezone(timezone.utc)` with
  `from swingbot.core.planning.session_expiry import trade_date_end` inside
  the function (as today's import). Docstring: "The end of a plan's
  `valid_session` trade date (20:00 New York under 23x5, the close under
  rth), in UTC; None if unparseable."
- `swingbot/commands/views.py::_sessions_left`: `created =
  session_expiry.issue_trade_date(plan.created_at)` and the upper bound
  `session_expiry.today_trade_date(now)`; add `from swingbot.core.planning
  import session_expiry`. Docstring: "NYSE sessions after the issue's trade
  date up to today's trade date count as spent (v267: trade dates under
  23x5)."

- [ ] **Step 6: Update the tests that encode the old window**

- `tests/planning/test_plan_manager_ext_entries.py`: delete the
  `window_open` fixture and remove the `window_open` parameter from the
  three tests that take it; the outlook window now opens at issue, so they
  run unstubbed.
- `tests/planning/test_next_session_window.py` and
  `tests/planning/test_compression_short_fill.py`: add
  `from swingbot import config` and an autouse fixture
  `_rth(monkeypatch)` setting `config.SESSION_MODEL = "rth"`, with the
  module docstring line "Pinned to `SESSION_MODEL=rth`: the byte-identical
  pre-v267 window (09:30 open, official close); the 23x5 window is in
  `test_v267_validity.py`."
- `tests/live_api/test_live_endpoint.py::test_awaiting_counts_pending_plans_and_the_soonest_exact_expiry`:
  add `monkeypatch` and `monkeypatch.setattr(config, "SESSION_MODEL", "rth")`
  as its first line (`from swingbot import config` if absent); then append

```python
def test_the_soonest_expiry_is_2000_new_york_under_23x5(logged_in, monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    seed_store("plans", [_plan("p2", "PENDING", "2030-01-15")])
    assert _live(logged_in)["awaiting"]["next_expiry"] == "2030-01-16T01:00:00+00:00"
```

- [ ] **Step 7: Run the tests to verify they pass, and the neighbours**

Run:
```bash
python scripts/dev/testrun.py file tests/planning/test_v267_validity.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_ext_entries.py
python scripts/dev/testrun.py file tests/planning/test_next_session_window.py
python scripts/dev/testrun.py file tests/planning/test_compression_short_fill.py
python scripts/dev/testrun.py file tests/planning/test_session_expiry.py
python scripts/dev/testrun.py file tests/live_api/test_live_endpoint.py
python scripts/dev/testrun.py file tests/commands/test_views_following.py
python scripts/dev/complexity_gate.py
```
Expected: `0 failed`, `0 xfailed` on each; no complexity regression
(`_session_window` and every new helper < 15).

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/planning/session_expiry.py swingbot/core/planning/plan_manager.py swingbot/admin/api_v1/live.py swingbot/commands/views.py tests/planning/test_v267_validity.py tests/planning/test_plan_manager_ext_entries.py tests/planning/test_next_session_window.py tests/planning/test_compression_short_fill.py tests/live_api/test_live_endpoint.py
git commit -m "feat(v267): one-session plans end at 20:00 New York, windows open at issue (V267-14)"
```

### Task V267-15: Net R booked once, sessions stamped, shares fixed at issue

**Model:** opus — the live arm's R is the number the pre-registered verdict is decided on; frictions must land exactly once, and the share-count change moves real paper P&L.

**Files:**
- Modify: `swingbot/core/edge/frictions.py` (`net_r_legs` :71-95)
- Create: `swingbot/core/planning/net_r.py`
- Modify: `swingbot/core/planning/plan_manager.py` (`_feed_bookkeeping` :670-691; new `_stamp_booking`, `_stamp_close`; module `_event_phase`, `_held_days`)
- Modify: `swingbot/core/tracking/performance.py` (`TradeLog.record_plan_fill` :1010-1042)
- Modify: `tests/tracking/test_record_plan_fill.py`
- Test: `tests/edge/test_net_r_legs_fill_entry.py` (create; suite of `tests/edge/`)
- Test: `tests/planning/test_v267_net_r.py` (create; suite `planning-plans`)

**Interfaces:**
- Consumes:
  - V267-3: `TradePlanV2.activated_at`, `fill_session`, `exit_session`, `net_r_total`, `exit_print_r`, `fill_print: dict | None` (the `PrintObs.to_doc()` keys `price, at, source, sampled, quote_age_s, half_spread`).
  - V267-10/V267-12: exit and fill events carry `detail["print"]` (a `to_doc()`) when booked from an observation; legs booked from a quoted observation carry `"half_spread"` (dollars); `plan.fill_print` set on an observed fill.
  - V267-11: `plan_manager._poll_clock(now) -> datetime`.
  - v266: `session_phase(now) -> str` (imported by name in `plan_manager`, V267-8).
- Produces (consumed by V267-16, V267-23, V267-24):
  - `frictions.net_r_legs(entry, stop_loss, direction, legs, *, days, fill_entry: float | None = None, entry_slippage_bps: float | None = None) -> float` — risk stays `abs(entry - stop_loss)` (planned); the entry is priced from `fill_entry` when given (borrow too); a leg's optional `"slippage_bps"` replaces the model slippage on that leg; `entry_slippage_bps` on the entry. Defaults give today's value bit for bit.
  - `net_r.planned_risk(plan) -> float` = `abs(plan.trigger_price - plan.stop_loss)`.
  - `net_r.net_r_total(plan, *, days: float, final_leg: dict | None = None) -> float | None` — every realised leg plus `final_leg` (when not already among them), net through `net_r_legs` with `fill_entry=plan.entry_price`; a leg's `half_spread` becomes its `slippage_bps`, `plan.fill_print["half_spread"]` the entry's. None without an entry, with a zero planned risk, or when the legs do not price (no legs, fractions not summing to 1).
  - `net_r.exit_print_r(plan, exit_price: float) -> float | None` — gross `(exit_price - entry_price) × sign / planned_risk`; None without an entry, a price or a risk.
  - `filled` and `closed` events carry `detail["phase"]` (the v266 phase of the print, else of the poll); the plan stores `fill_session`, `exit_session`, `net_r_total`, `exit_print_r`.
  - `PlanManager._stamp_booking(plan, new_events, now=None) -> None` — called first in `_feed_bookkeeping` (V267-16 calls its brake step right after it).

**Rules this task fixes (spec § 1, § 6; Handoff 5).**
- One booking point: the live arm's net R is `net_r_total`, computed once at
  close through `frictions.net_r_legs`, the function the replay arms use.
  The per-leg `r` values and the trade-log rows are booked as today; nothing
  nets a leg twice.
- Denominator: planned risk (`|trigger − initial stop|`); numerator: the actual
  fills of every leg (TP1 partial and runner). A gap through the stop gives
  R below −1; `exit_print_r` records the gross R of the exit print itself.
- Half-spread replaces model slippage only on a leg (or the entry) booked from
  a quoted print outside regular; never both.
- `fill_session` / `exit_session` are copies of the v266 phase at the print
  (`detail["print"]["at"]`), else at the poll; a later boundary change never
  rewrites them. Under `rth` the stamps are additive; every existing value is
  unchanged.
- Shares are fixed at issue: `record_plan_fill` moves `entry` and
  `position_value = round(shares × fill, 2)`, keeping `shares` and
  `sizing_mode`. A placeholder without a positive share count is sized from
  the fill as today.

- [ ] **Step 1: Write the failing friction tests** in `tests/edge/test_net_r_legs_fill_entry.py`

```python
"""v267 § 6: net_r_legs prices the actual fill and a measured half-spread, risk stays planned."""
import pytest

from swingbot import config
from swingbot.core.edge.frictions import borrow_r, net_r_legs


@pytest.fixture(autouse=True)
def costs(monkeypatch):
    monkeypatch.setattr(config, "SLIPPAGE_BPS", 5.0, raising=False)
    monkeypatch.setattr(config, "COMMISSION_PER_TRADE", 1.0, raising=False)
    monkeypatch.setattr(config, "COMMISSION_RISK_BASIS", 100.0, raising=False)


def _leg(price, fraction=1.0, **kw):
    return {"fraction": fraction, "exit_price": price, "r": 0.0, **kw}


def test_without_the_new_arguments_the_value_is_unchanged():
    expected = (106.0 * (1 - 0.0005) - 100.0 * (1 + 0.0005)) / 3.0 - 0.02
    assert net_r_legs(100.0, 97.0, "long", [_leg(106.0)], days=4) == pytest.approx(expected, abs=1e-12)


def test_risk_stays_planned_when_the_fill_is_better():
    expected = (110.0 * (1 - 0.0005) - 98.0 * (1 + 0.0005)) / 5.0 - 0.02
    got = net_r_legs(100.0, 95.0, "bullish", [_leg(110.0)], days=1, fill_entry=98.0)
    assert got == pytest.approx(expected, abs=1e-12)


def test_a_leg_slippage_replaces_the_model_on_that_leg_only():
    legs = [_leg(110.0, 0.5, slippage_bps=1.0), _leg(105.0, 0.5)]
    expected = (0.5 * (110.0 * (1 - 0.0001) - 100.05) + 0.5 * (105.0 * (1 - 0.0005) - 100.05)) / 5.0 - 0.02
    assert net_r_legs(100.0, 95.0, "long", legs, days=1) == pytest.approx(expected, abs=1e-12)


def test_the_entry_slippage_replaces_the_model_on_the_entry():
    expected = (110.0 * (1 - 0.0005) - 100.0 * (1 + 0.0002)) / 5.0 - 0.02
    got = net_r_legs(100.0, 95.0, "long", [_leg(110.0)], days=1, entry_slippage_bps=2.0)
    assert got == pytest.approx(expected, abs=1e-12)


def test_a_gap_through_the_stop_books_below_minus_one_r():
    assert net_r_legs(100.0, 95.0, "long", [_leg(85.0)], days=1) < -3.0


def test_a_short_prices_its_fill_and_pays_borrow_on_it():
    expected = (102.0 * (1 - 0.0005) - 90.0 * (1 + 0.0005)) / 5.0 - 0.02 - borrow_r(102.0, 5.0, 10)
    got = net_r_legs(100.0, 105.0, "bearish", [_leg(90.0)], days=10, fill_entry=102.0)
    assert got == pytest.approx(expected, abs=1e-12)
```

- [ ] **Step 2: Write the failing booking tests** in `tests/planning/test_v267_net_r.py`

```python
"""v267 § 6: the live arm's net R booked once, the fill and exit sessions stamped."""
from __future__ import annotations

import datetime as dt

import pytest

from swingbot import config
from swingbot.core.planning import net_r, plan_manager
from swingbot.core.planning.plan_engine import PlanStatus
from tests.planning.test_plan_engine_model import _plan
from tests.planning.test_plan_manager_active import _active
from tests.planning.test_plan_manager_ext_entries import SUN, _env, _limit
from tests.planning.test_plan_manager_ext_feed import _bars, _et, _tr

T1, T2 = _et(7, 2, 13), _et(7, 2, 14)


@pytest.fixture(autouse=True)
def _model(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "EXT_PRINT_BAND_R", 0.10)
    monkeypatch.setattr(config, "EXT_QUOTE_MAX_AGE_S", 60)
    monkeypatch.setattr(config, "SLIPPAGE_BPS", 5.0, raising=False)
    monkeypatch.setattr(config, "COMMISSION_PER_TRADE", 1.0, raising=False)
    monkeypatch.setattr(config, "COMMISSION_RISK_BASIS", 100.0, raising=False)


def _leg(price, fraction=1.0, **kw):
    return {"fraction": fraction, "exit_price": price, "r": 0.0, "reason": "x", **kw}


# --- pure ---------------------------------------------------------------------

def test_planned_risk_is_trigger_to_initial_stop():
    assert net_r.planned_risk(_plan(trigger_price=100.0, stop_loss=95.0)) == 5.0


def test_net_r_uses_planned_risk_and_the_actual_fill():
    plan = _plan(entry_type="limit", entry_price=98.0)
    expected = (110.0 * 0.9995 - 98.0 * 1.0005) / 5.0 - 0.02
    assert net_r.net_r_total(plan, days=1.0, final_leg=_leg(110.0)) == pytest.approx(expected)


def test_tp1_and_runner_are_summed_and_the_final_leg_is_not_counted_twice():
    runner = _leg(104.0, 0.5)
    plan = _plan(entry_price=100.0, legs_realized=[_leg(110.0, 0.5), runner])
    expected = (0.5 * (110.0 * 0.9995 - 100.05) + 0.5 * (104.0 * 0.9995 - 100.05)) / 5.0 - 0.02
    assert net_r.net_r_total(plan, days=1.0, final_leg=runner) == pytest.approx(expected)


def test_quoted_prints_use_their_half_spread_not_the_model():
    plan = _plan(entry_price=100.0, fill_print={"half_spread": 0.02})
    expected = (109.95 - 100.02) / 5.0 - 0.02
    got = net_r.net_r_total(plan, days=1.0, final_leg=_leg(110.0, half_spread=0.05))
    assert got == pytest.approx(expected)


@pytest.mark.parametrize("kw", [dict(entry_price=None), dict(entry_price=100.0, stop_loss=100.0),
                                dict(entry_price=100.0, legs_realized=[_leg(110.0, 0.5)])])
def test_a_trade_that_cannot_be_priced_has_no_net_r(kw):
    assert net_r.net_r_total(_plan(**kw), days=1.0) is None


def test_exit_print_r_is_the_gross_r_of_the_print():
    assert net_r.exit_print_r(_plan(entry_price=100.0), 85.0) == pytest.approx(-3.0)
    short = _plan(direction="bearish", entry_price=100.0, stop_loss=105.0)
    assert net_r.exit_print_r(short, 110.0) == pytest.approx(-2.0)
    assert net_r.exit_print_r(_plan(entry_price=None), 85.0) is None


def test_days_held_run_from_activation():
    plan = _plan(activated_at="2026-12-07T07:14:00+00:00")
    assert plan_manager._held_days(plan, dt.datetime(2026, 12, 9, 7, 14, tzinfo=dt.timezone.utc)) == 2.0
    assert plan_manager._held_days(_plan(), T1) == 0.0


# --- booked by the manager ----------------------------------------------------

def test_an_overnight_gap_through_the_stop_books_its_true_net_r():
    tape, store, mgr = _env(_active())
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    events = mgr.poll(now=tape.at(85.0, T2, 84.9, 85.1))
    assert _tr(events) == ["closed"]
    assert events[0].detail["phase"] == "overnight"
    assert events[0].detail["leg"]["r"] == pytest.approx(-3.0)        # per-leg r as today
    plan = store.get("p1")
    assert plan.exit_session == "overnight"
    assert plan.exit_print_r == pytest.approx(-3.0)
    assert plan.net_r_total == pytest.approx((84.9 - 100.05) / 5.0 - 0.02)


def test_a_bracket_books_both_sessions_and_its_net():
    tape, store, mgr = _env(_limit())
    events = mgr.poll(now=tape.at(90.0, SUN, 89.9, 90.1))
    assert _tr(events) == ["filled", "closed"]
    assert [e.detail["phase"] for e in events if e.transition != "near_stop"] == ["overnight"] * 2
    plan = store.get("p1")
    assert (plan.fill_session, plan.exit_session) == ("overnight", "overnight")
    assert plan.exit_print_r == pytest.approx(0.0)
    assert plan.net_r_total == pytest.approx((89.9 - 90.1) / 5.0 - 0.02)


def test_the_phase_is_the_prints_not_the_polls():
    tape, store, mgr = _env(_active())
    mgr.poll(now=tape.at(99.0, _et(7, 19, 58), 98.9, 99.1))
    tape.bars = [_bars((_et(7, 19, 59), 99.0, 99.0, 94.0, 94.5))]
    events = mgr.poll(now=tape.at(94.5, _et(7, 21, 1), 94.4, 94.6))
    assert _tr(events) == ["closed"]
    assert events[0].detail["phase"] == "afterhours"
    assert store.get("p1").exit_session == "afterhours"


def test_a_regular_stop_keeps_todays_leg_and_adds_the_net():
    tape, store, mgr = _env(_active())
    events = mgr.poll(now=tape.at(94.0, _et(7, 9, 31), 93.9, 94.1))
    assert events[0].detail["exit_price"] == 94.0
    assert events[0].detail["leg"]["r"] == pytest.approx(-1.2)
    plan = store.get("p1")
    assert plan.exit_session == "regular" and plan.status == PlanStatus.CLOSED
    assert plan.net_r_total == pytest.approx((94.0 * 0.9995 - 100.05) / 5.0 - 0.02)


def test_rth_books_today_and_only_adds_the_stamps(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    tape, store, mgr = _env(_active())
    events = mgr.poll(now=tape.at(94.0, _et(7, 10, 0), 93.9, 94.1))
    assert events[0].detail["exit_price"] == 94.0
    assert events[0].detail["leg"]["r"] == pytest.approx(-1.2)
    assert store.get("p1").exit_session == "regular"
```

- [ ] **Step 3: Rewrite the shares test** in `tests/tracking/test_record_plan_fill.py`

Replace `test_record_plan_fill_resizes_shares_from_the_new_entry` (Handoff 5: a
deliberate spec change, updated, not deleted) with:

```python
def test_record_plan_fill_keeps_the_shares_fixed_at_issue(tlog):
    tlog.log_trade(
        ticker="QCOM", strategy="FVG (bullish)", horizon_key="6m",
        direction="bullish", confidence_level=5, confidence_label="Very High",
        entry=174.5, stop_loss=170.96, take_profit=180.47, plan_id="p1")
    before = dict(next(t for t in tlog.get_trades(status=None, limit=None)
                       if t["plan_id"] == "p1"))

    tlog.record_plan_fill("p1", 172.0)

    after = next(t for t in tlog.get_trades(status=None, limit=None)
                 if t["plan_id"] == "p1")
    assert after["shares"] == before["shares"], "v267: shares are fixed at issue"
    assert after["entry"] == 172.0
    assert after["position_value"] == pytest.approx(before["shares"] * 172.0, abs=0.01)
    assert after.get("sizing_mode") == before.get("sizing_mode")


def test_a_placeholder_without_shares_is_sized_from_the_fill(tlog):
    tlog.log_trade(
        ticker="QCOM", strategy="FVG (bullish)", horizon_key="6m",
        direction="bullish", confidence_level=5, confidence_label="Very High",
        entry=174.5, stop_loss=170.96, take_profit=180.47, plan_id="p1")
    placeholder = next(t for t in tlog.get_trades(status=None, limit=None) if t["plan_id"] == "p1")
    tlog._db_upsert({**placeholder, "shares": 0})

    tlog.record_plan_fill("p1", 174.72)

    after = next(t for t in tlog.get_trades(status=None, limit=None) if t["plan_id"] == "p1")
    assert after["shares"] > 0
```

- [ ] **Step 4: Run the tests to verify they fail**

Run:
```bash
python scripts/dev/testrun.py file tests/edge/test_net_r_legs_fill_entry.py
python scripts/dev/testrun.py file tests/planning/test_v267_net_r.py
python scripts/dev/testrun.py file tests/tracking/test_record_plan_fill.py
```
Expected: FAIL — `net_r_legs() got an unexpected keyword argument 'fill_entry'`;
`ModuleNotFoundError: No module named 'swingbot.core.planning.net_r'`;
`shares are fixed at issue`.

- [ ] **Step 5: Extend `net_r_legs` in `swingbot/core/edge/frictions.py`**

Keyword-only `fill_entry: float | None = None, entry_slippage_bps: float | None = None`.
`risk = abs(entry - stop_loss)` unchanged (planned); `filled = float(fill_entry) if fill_entry is not None else entry`;
`entry_fill = apply_frictions(filled, side, entry_slippage_bps)`; each leg
`apply_frictions(exit, side, leg.get("slippage_bps"))`; a short's borrow
`borrow_r(filled, risk, days)`. Docstring: add "v267: ``fill_entry`` prices
the actual fill (risk stays planned); a leg's ``slippage_bps`` and
``entry_slippage_bps`` replace the model slippage where a quoted half-spread
was measured. Omitted, the value is today's." Complexity stays < 15.

- [ ] **Step 6: Create `swingbot/core/planning/net_r.py`**

Module docstring: "v267 § 6: the live arm's R, booked once. Planned risk is
the denominator, the actual fills of every leg the numerator, frictions
through `frictions.net_r_legs` (the replay's function); a measured
half-spread replaces the model slippage on the leg it was measured for."
Imports `from swingbot.core.edge.frictions import net_r_legs` only (no
`plan_manager` import). The three public functions of the Interfaces block,
plus:

- `_bps(half_spread, price) -> float | None` — `half_spread / price × 10_000`, None when either is None or `price` is 0.
- `_priced(leg) -> dict` — `{"fraction", "exit_price"}` copied, plus `"slippage_bps"` when `_bps(leg.get("half_spread"), leg["exit_price"])` is not None.
- `net_r_total` catches `ValueError`, `KeyError`, `TypeError` from the pricing and returns None.

- [ ] **Step 7: Stamp the bookings in `swingbot/core/planning/plan_manager.py`**

- `from swingbot.core.planning import net_r` with the other planning imports.
- Module helpers:
  - `_event_phase(event, now=None) -> str` — `session_phase(at)` where `at` is
    `datetime.fromisoformat(event.detail["print"]["at"])` (naive read as UTC)
    when the event carries a print, else `_poll_clock(now)`; an unparseable
    stamp falls back to the poll clock.
  - `_held_days(plan, now=None) -> float` — `(_poll_clock(now) - activated_at)`
    in days (seconds / 86 400), never below 0; `0.0` when `activated_at` is
    None or unparseable (the test's `at="t0"`).
- Methods:

```python
    def _stamp_booking(self, plan: TradePlanV2, new_events: list[PlanEvent], now=None) -> None:
        """v267 § 6: stamp the phase on fills and closes and book the net once."""
        stamped = False
        for event in new_events:
            if event.transition == "filled":
                plan.fill_session = event.detail["phase"] = _event_phase(event, now)
                stamped = True
            elif event.transition == "closed":
                self._stamp_close(plan, event, now)
                stamped = True
        if stamped:
            self.store.update(plan)      # as the notice write below: the plan is already persisted
```

  `_stamp_close(plan, event, now)`: `plan.exit_session = event.detail["phase"]
  = _event_phase(event, now)`; `plan.net_r_total = net_r.net_r_total(plan,
  days=_held_days(plan, now), final_leg=event.detail.get("leg"))`;
  `plan.exit_print_r = net_r.exit_print_r(plan, event.detail.get("exit_price"))`.
- `_feed_bookkeeping`: first line `self._stamp_booking(plan, new_events, now)`;
  docstring gains "v267: the phase and the net R are stamped first."

- [ ] **Step 8: Fix the shares in `swingbot/core/tracking/performance.py::record_plan_fill`**

When `t.get("shares")` is a positive number: `t["entry"] = fill_price`,
`t["position_value"] = round(float(t["shares"]) * fill_price, 2)`, nothing
else moves. Otherwise today's `_paper_sizing` branch. Docstring: replace the
"Re-derives shares/position_value from the fill" paragraph with "v267:
shares are fixed at issue (spec § 1, § 3): the fill moves `entry` and
`position_value` only. A placeholder without a positive share count is sized
from the fill as before."

- [ ] **Step 9: Run the tests to verify they pass, and the neighbours**

Run:
```bash
python scripts/dev/testrun.py file tests/edge/test_net_r_legs_fill_entry.py
python scripts/dev/testrun.py file tests/edge/test_edge_frictions.py
python scripts/dev/testrun.py file tests/backtesting/arms/test_net_basis.py
python scripts/dev/testrun.py file tests/planning/test_v267_net_r.py
python scripts/dev/testrun.py file tests/tracking/test_record_plan_fill.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_ext_exits.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_ext_entries.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_exit_retry.py
python scripts/dev/complexity_gate.py
```
Expected: `0 failed`, `0 xfailed` on each; no complexity regression
(`net_r_legs`, `_feed_bookkeeping`, `record_plan_fill` < 15).

- [ ] **Step 10: Commit**

```bash
git add swingbot/core/edge/frictions.py swingbot/core/planning/net_r.py swingbot/core/planning/plan_manager.py swingbot/core/tracking/performance.py tests/edge/test_net_r_legs_fill_entry.py tests/planning/test_v267_net_r.py tests/tracking/test_record_plan_fill.py
git commit -m "feat(v267): live net R booked once, sessions stamped, shares fixed at issue (V267-15)"
```

### Task V267-16: Brake bookkeeping and flip notices

**Model:** sonnet — wiring an existing state module into the poll and the monitor loop, with fail-safe error handling and fixed notice copy; no new trading rule.

**Files:**
- Modify: `swingbot/core/planning/plan_manager.py` (`__init__` :598-610, `_feed_bookkeeping` :670-691; new `_brake_bookkeeping`, `take_ext_notices`; module `_outside_regular_stop`, `_ext_effective_now`, `_trip_text`, `_off_text`, `EXT_ON_TEXT`, `drain_ext_notices` beside `drain_exit_failures` :2142)
- Modify: `swingbot/commands/scanning/loops.py` (new `_post_ext_notices` beside `_post_exit_failures` :145; `_monitor_tick` :758-790)
- Test: `tests/planning/test_plan_manager_ext_brake.py` (create; suite `planning-plans`)
- Test: `tests/commands/test_ext_notices_post.py` (create; suite of `tests/commands/`)

**Interfaces:**
- Consumes:
  - V267-4: `ext_brake.record_exit(*, outside_regular_stop: bool) -> dict` (state + `tripped`, raises on a DB failure), `ext_brake.brake_state() -> dict` (`on`, `reason`, `at`, `streak`; raises on a DB failure).
  - V267-15: `plan.exit_session` stamped by `_stamp_booking`, which runs first in `_feed_bookkeeping`.
  - v266 / V267-8: `session_model`, `LIVE_PHASES`, `PHASE_REGULAR` (imported by name in `plan_manager`); `config.EXT_ENTRIES` (V267-2).
  - Existing: `loops._ops_channel()`, `swallowed`, `PlanManager.take_exit_failures` / `drain_exit_failures` (the pattern mirrored).
- Produces (consumed by V267-20, which edits `loops.py` after this task):
  - `PlanManager.take_ext_notices() -> list[str]` — the queued trip notices, plus one notice when the effective extended-hours entry state flipped since the last call (manual `EXT_ENTRIES` change, admin brake clear); drains the queue.
  - `plan_manager.drain_ext_notices() -> list[str]` — the process manager's notices; `[]` before its first tick.
  - `loops._post_ext_notices(notices: list[str]) -> None` — one message per notice on the ops channel (else the trades channel), not silent, never raises.

**Rules this task fixes (spec § 3, § 4; Handoff 1, 2).**
- Under `23x5` every `closed` event calls `ext_brake.record_exit` once:
  `outside_regular_stop=True` when the close is a protective stop-out
  (`reason == "loss"`) and `plan.exit_session` is a live phase other than
  `regular`; any other close (target, runner, break-even scratch, time exit,
  regular-hours stop) passes `False` and resets the streak. Under `rth`
  nothing is written.
- A failed brake write is logged (`swallowed`) and never breaks the poll; the
  close itself is already booked.
- On the off→on trip (`tripped`) the manager queues one notice naming the
  reason and the last plan. Resting plans keep `ext_eligible` as stamped; the
  bot never touches `.env`.
- Every flip posts one Discord notice: the trip from the bookkeeping; a manual
  `EXT_ENTRIES` change or the admin clear from the state watcher in
  `take_ext_notices` (first call after a start only records the state; an
  unreadable brake skips the check; a trip already noticed is not noticed
  twice). Under `rth` the watcher is idle.
- Handoff 1: the drawdown ladder, streak damper and kill switch already read
  no session, so they apply in every phase; this task adds no daily or weekly
  cap.

Notice copy (exact):
- Trip: `Extended-hours entries OFF for new plans: {reason} (last: {ticker} plan `{plan_id}`). Plans already resting keep their order line; every stop still rests 23h. Clear the brake on the Risk page.`
- Off (watcher): `Extended-hours entries OFF for new plans ({why}). Plans already resting keep their order line; every stop still rests 23h.` — `why` is `EXT_ENTRIES=off` or `brake: {reason}`.
- On: `Extended-hours entries ON for new plans: entries and targets rest 23h from the next alert. Plans already resting keep their order line.`

- [ ] **Step 1: Write the failing manager tests** in `tests/planning/test_plan_manager_ext_brake.py`

```python
"""v267 § 3: the EXT_LOSS_STREAK brake -- bookkeeping on every close, a notice on every flip."""
from __future__ import annotations

import logging

import pytest

from swingbot import config
from swingbot.core.edge import ext_brake
from swingbot.core.planning import plan_manager
from swingbot.core.planning.plan_manager import EXT_ON_TEXT, PlanEvent, PlanManager
from swingbot.core.planning.plan_store import PlanStore
from tests.planning.test_plan_engine_model import _plan
from tests.planning.test_plan_manager_active import _active
from tests.planning.test_plan_manager_ext_entries import _env
from tests.planning.test_plan_manager_ext_feed import _et, _tr

T1, T2, REG = _et(7, 2, 13), _et(7, 2, 14), _et(7, 9, 31)
REASON = "4 consecutive outside-regular stop-outs"
TRIP = (f"Extended-hours entries OFF for new plans: {REASON} (last: AAPL plan `p1`). "
        "Plans already resting keep their order line; every stop still rests 23h. "
        "Clear the brake on the Risk page.")


@pytest.fixture(autouse=True)
def _model(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(config, "EXT_PRINT_BAND_R", 0.10)
    monkeypatch.setattr(config, "EXT_QUOTE_MAX_AGE_S", 60)
    monkeypatch.setattr(config, "EXT_ENTRIES", "on")


@pytest.fixture
def brake(monkeypatch):
    """record_exit and brake_state doubles: `calls` collects the flags, `state` is served."""
    calls, state = [], {"on": False, "reason": None, "at": None, "streak": 0, "tripped": False}

    def record_exit(*, outside_regular_stop):
        calls.append(outside_regular_stop)
        return dict(state)

    monkeypatch.setattr(ext_brake, "record_exit", record_exit)
    monkeypatch.setattr(ext_brake, "brake_state",
                        lambda: {k: state[k] for k in ("on", "reason", "at", "streak")})
    return calls, state


def _stop_out_overnight(mgr, tape):
    mgr.poll(now=tape.at(99.0, T1, 98.9, 99.1))
    return mgr.poll(now=tape.at(85.0, T2, 84.9, 85.1))


def test_an_overnight_stop_out_counts_toward_the_streak(brake):
    calls, _ = brake
    tape, store, mgr = _env(_active())
    assert _tr(_stop_out_overnight(mgr, tape)) == ["closed"]
    assert calls == [True]


def test_a_regular_stop_out_resets_the_streak(brake):
    calls, _ = brake
    tape, store, mgr = _env(_active())
    mgr.poll(now=tape.at(94.0, REG, 93.9, 94.1))
    assert calls == [False]


def test_rth_writes_no_brake(brake, monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    calls, _ = brake
    tape, store, mgr = _env(_active())
    mgr.poll(now=tape.at(94.0, _et(7, 10, 0), 93.9, 94.1))
    assert calls == []
    assert mgr.take_ext_notices() == []


@pytest.mark.parametrize("reason, session, expected", [
    ("loss", "overnight", True), ("loss", "premarket", True), ("loss", "afterhours", True),
    ("loss", "regular", False), ("scratch", "overnight", False),
    ("tp1_runner_stop", "overnight", False), ("loss", None, False),
])
def test_only_a_protective_stop_outside_regular_counts(reason, session, expected):
    plan = _plan(exit_session=session)
    event = PlanEvent("p1", "closed", {"reason": reason})
    assert plan_manager._outside_regular_stop(plan, event) is expected


def test_the_trip_queues_one_notice_and_the_watcher_does_not_repeat_it(brake):
    _, state = brake
    state.update(on=True, reason=REASON, streak=4, tripped=True)
    tape, store, mgr = _env(_active())
    _stop_out_overnight(mgr, tape)
    assert mgr.take_ext_notices() == [TRIP]
    assert mgr.take_ext_notices() == []


def test_a_failed_brake_write_never_breaks_the_poll(brake, monkeypatch, caplog):
    def boom(*, outside_regular_stop):
        raise RuntimeError("db down")
    monkeypatch.setattr(ext_brake, "record_exit", boom)
    tape, store, mgr = _env(_active())
    with caplog.at_level(logging.WARNING):
        assert _tr(_stop_out_overnight(mgr, tape)) == ["closed"]
    assert any("extended-hours brake not updated" in r.getMessage() for r in caplog.records)


def test_a_manual_flip_posts_one_notice_each_way(brake, monkeypatch):
    mgr = PlanManager(PlanStore(), lambda t: 0.0)
    assert mgr.take_ext_notices() == []                       # the first call records the state
    monkeypatch.setattr(config, "EXT_ENTRIES", "off")
    assert mgr.take_ext_notices() == [
        "Extended-hours entries OFF for new plans (EXT_ENTRIES=off). "
        "Plans already resting keep their order line; every stop still rests 23h."]
    assert mgr.take_ext_notices() == []
    monkeypatch.setattr(config, "EXT_ENTRIES", "on")
    assert mgr.take_ext_notices() == [EXT_ON_TEXT]


def test_the_admin_clear_posts_the_on_notice(brake):
    _, state = brake
    state.update(on=True, reason=REASON)
    mgr = PlanManager(PlanStore(), lambda t: 0.0)
    assert mgr.take_ext_notices() == []
    state.update(on=False, reason=None)
    assert mgr.take_ext_notices() == [EXT_ON_TEXT]


def test_an_unreadable_brake_posts_nothing(brake, monkeypatch):
    mgr = PlanManager(PlanStore(), lambda t: 0.0)
    assert mgr.take_ext_notices() == []

    def boom():
        raise RuntimeError("db down")
    monkeypatch.setattr(ext_brake, "brake_state", boom)
    assert mgr.take_ext_notices() == []


def test_drain_before_the_first_tick_is_empty(monkeypatch):
    monkeypatch.setattr(plan_manager, "_MANAGER", None)
    assert plan_manager.drain_ext_notices() == []
```

- [ ] **Step 2: Write the failing loop tests** in `tests/commands/test_ext_notices_post.py`

```python
"""v267 § 4: every extended-hours flip posts a Discord notice from the monitor loop."""
import asyncio
import inspect
import logging

from swingbot.commands.scanning import loops


class _Channel:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    async def send(self, **kwargs):
        if self.fail:
            raise RuntimeError("discord down")
        self.sent.append(kwargs)


def test_each_notice_is_one_message_that_notifies(monkeypatch):
    chan = _Channel()
    monkeypatch.setattr(loops, "_ops_channel", lambda: chan)
    asyncio.run(loops._post_ext_notices(["first", "second"]))
    assert [m["content"] for m in chan.sent] == ["first", "second"]
    assert all(not m.get("silent") for m in chan.sent)


def test_no_notices_look_up_no_channel(monkeypatch):
    looked_up = []
    monkeypatch.setattr(loops, "_ops_channel", lambda: looked_up.append(1))
    asyncio.run(loops._post_ext_notices([]))
    assert looked_up == []


def test_without_a_channel_the_notice_is_logged(monkeypatch, caplog):
    monkeypatch.setattr(loops, "_ops_channel", lambda: None)
    with caplog.at_level(logging.ERROR):
        asyncio.run(loops._post_ext_notices(["first"]))
    assert any("no ops channel" in r.getMessage() for r in caplog.records)


def test_a_failing_send_warns_and_keeps_posting(monkeypatch, caplog):
    monkeypatch.setattr(loops, "_ops_channel", lambda: _Channel(fail=True))
    with caplog.at_level(logging.WARNING):
        asyncio.run(loops._post_ext_notices(["first", "second"]))
    assert sum("extended-hours notice" in r.getMessage() for r in caplog.records) == 2


def test_the_monitor_posts_the_notices_after_the_exit_failures():
    source = inspect.getsource(loops._monitor_tick)
    failures = source.index("await _post_exit_failures(plan_manager.drain_exit_failures())")
    notices = source.index("await _post_ext_notices(await asyncio.to_thread(plan_manager.drain_ext_notices))")
    assert failures < notices
```

- [ ] **Step 3: Run the tests to verify they fail**

Run:
```bash
python scripts/dev/testrun.py file tests/planning/test_plan_manager_ext_brake.py
python scripts/dev/testrun.py file tests/commands/test_ext_notices_post.py
```
Expected: FAIL — `ImportError: cannot import name 'EXT_ON_TEXT'` and
`AttributeError: module ... loops has no attribute '_post_ext_notices'`.

- [ ] **Step 4: Bookkeeping and the watcher in `swingbot/core/planning/plan_manager.py`**

- `from swingbot.core.edge import ext_brake` (module import, so tests patch
  `ext_brake.record_exit` / `ext_brake.brake_state`).
- `__init__`: `self._ext_notices: list[str] = []` and
  `self._ext_effective: bool | None = None` (comment: "v267: queued flip
  notices and the last effective extended-hours entry state seen, drained by
  take_ext_notices(); memory only, a start records the state without a
  notice").
- Module level, the copy of the Rules block:
  `EXT_ON_TEXT = "Extended-hours entries ON for new plans: entries and targets rest 23h from the next alert. Plans already resting keep their order line."`,
  `_off_text(why: str) -> str`, `_trip_text(state: dict, plan) -> str`.
- `_EXT_PHASES = LIVE_PHASES - {PHASE_REGULAR}` and
  `_outside_regular_stop(plan, event) -> bool` =
  `event.detail.get("reason") == "loss" and plan.exit_session in _EXT_PHASES`.
- `_ext_effective_now() -> tuple[bool, str | None] | None`:
  `config.EXT_ENTRIES != "on"` → `(False, "EXT_ENTRIES=off")` (no DB read);
  else `ext_brake.brake_state()` in a `try` — an exception →
  `swallowed(log, "scan.plan_manager.ext_brake_read", exc, "extended-hours brake unreadable; flip check skipped")`
  and `None`; brake on → `(False, f"brake: {state['reason']}")`; else `(True, None)`.
- Methods:

```python
    def _brake_bookkeeping(self, plan: TradePlanV2, new_events: list[PlanEvent]) -> None:
        """v267 § 3: every close feeds the EXT_LOSS_STREAK brake; a trip queues its notice."""
        if session_model() != "23x5":
            return
        for event in new_events:
            if event.transition != "closed":
                continue
            try:
                state = ext_brake.record_exit(outside_regular_stop=_outside_regular_stop(plan, event))
            except Exception as exc:
                swallowed(log, "scan.plan_manager.ext_brake", exc,
                          "plan %s: extended-hours brake not updated", plan.plan_id, exc_info=True)
                continue
            if state.get("tripped"):
                self._ext_notices.append(_trip_text(state, plan))
                self._ext_effective = False          # the watcher must not notice it again

    def take_ext_notices(self) -> list[str]:
        """The flip notices since the last call: queued trips, then a watched flip."""
        notices, self._ext_notices = self._ext_notices, []
        if session_model() != "23x5":
            self._ext_effective = None
            return notices
        seen = _ext_effective_now()
        if seen is None:
            return notices
        effective, why = seen
        if self._ext_effective is not None and effective != self._ext_effective:
            notices.append(EXT_ON_TEXT if effective else _off_text(why))
        self._ext_effective = effective
        return notices
```

- `_feed_bookkeeping`: second line, right after V267-15's
  `self._stamp_booking(plan, new_events, now)`:
  `self._brake_bookkeeping(plan, new_events)`.
- Module function beside `drain_exit_failures`:

```python
def drain_ext_notices() -> list[str]:
    """The process manager's extended-hours flip notices (v267 § 4), for the
    trade_monitor loop to post; [] before the manager's first tick."""
    if _MANAGER is None:
        return []
    return _MANAGER.take_ext_notices()
```

- [ ] **Step 5: Post them in `swingbot/commands/scanning/loops.py`**

`_post_ext_notices(notices: list[str]) -> None`, shaped as
`_post_exit_failures`: return at once on an empty list (no channel lookup);
`_ops_channel()` None → `log.error("extended-hours notice(s) not posted and no ops channel is configured: %s", " | ".join(notices))`;
each notice `await channel.send(content=notice)` (not silent: a flip must
notify); a failed send →
`swallowed(log, "scan.loops.ext_notice", exc, "could not post the extended-hours notice", exc_info=True)`
and the loop goes on. Docstring: "v267 § 4: every EXT_ENTRIES flip (the
brake's trip, a manual change, the admin clear) posts one line on the ops
channel (else the trades channel). Never raises into the monitor tick."

In `_monitor_tick`, directly below
`await _post_exit_failures(plan_manager.drain_exit_failures())` add
`await _post_ext_notices(await asyncio.to_thread(plan_manager.drain_ext_notices))`
(off the event loop: the watcher reads the brake row).

- [ ] **Step 6: Run the tests to verify they pass, and the neighbours**

Run:
```bash
python scripts/dev/testrun.py file tests/planning/test_plan_manager_ext_brake.py
python scripts/dev/testrun.py file tests/commands/test_ext_notices_post.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_exit_retry.py
python scripts/dev/testrun.py file tests/planning/test_v267_net_r.py
python scripts/dev/testrun.py file tests/edge/test_ext_brake.py
python scripts/dev/complexity_gate.py
```
Expected: `0 failed`, `0 xfailed` on each; no complexity regression
(`_monitor_tick` gains one line, `_feed_bookkeeping` one call; new functions < 15).

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/planning/plan_manager.py swingbot/commands/scanning/loops.py tests/planning/test_plan_manager_ext_brake.py tests/commands/test_ext_notices_post.py
git commit -m "feat(v267): extended-hours brake bookkeeping and a notice on every flip (V267-16)"
```
