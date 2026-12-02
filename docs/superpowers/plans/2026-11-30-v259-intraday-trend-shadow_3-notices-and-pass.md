# v259 Plan A, part 3: flip notices and the pass

**Spec:** [2026-11-30-v259-intraday-market-trend-gate-design.md](../specs/2026-11-30-v259-intraday-market-trend-gate-design.md)
**Index:** [2026-11-30-v259-intraday-trend-shadow_0-index.md](2026-11-30-v259-intraday-trend-shadow_0-index.md) -- Global Constraints, Contracts and Parallelisation apply to every task here.

Tasks V259-9, V259-9b, V259-10 and V259-10b (V259-11 is in part 3b, `2026-11-30-v259-intraday-trend-shadow_3b-qualify-gate.md`). V259-9 is the wording module, and V259-9b adds the `intraday_trend` lifecycle kind with the notice payload, event and embed. V259-10 and V259-10b are the one place that touches the clock, the network and the stores per scan pass. Part 4 wires the call sites onto these and onto part 3b's qualify gate.

# Phase 5: Notices and the pass

### Task V259-9: Intraday wording module (notice lines, alert lines, labels)

**Model:** sonnet — one pure presentation module, but every string is verbatim spec wording the partner reads

V259-9 passed the 20 KB cap and is split: this task is the wording module; **V259-9b** (next) adds the queue kind, the notice payload/event/embed and the renderer, and consumes this module.

**Files:**
- Create: `swingbot/core/presentation/intraday_text.py`
- Create: `tests/scanning/test_intraday_text.py`

**Interfaces:**
- Consumes: `session.US_MARKET_TZ` (`swingbot/core/market/session.py:12`, a `ZoneInfo("America/New_York")`).
- Produces (index Contracts, final): `et_clock(iso: str) -> str`, `notice_line(payload: Mapping) -> str`, `alert_line(stamp: Mapping | None) -> str | None`, `held_line(stamp: Mapping | None, *, direction: str | None = None) -> str | None`, plus `LABELS` (`{"UP": "Up", "DOWN": "Down", "NEUTRAL": "Neutral", "UNKNOWN": "No data", "OFF_HOURS": "Off hours"}`), which V259-9b uses for the embed title.
- `notice_line` reads payload keys `to_state`, `flipped_at` (aware ISO), `mode` (the **effective** mode: `"on"` words "on hold" / "no hold", `"shadow"` words "would hold" / "would not hold"), `choppy`, `count`. These are the keys `intraday_notices.payload` (V259-9b) writes.
- `alert_line` / `held_line` read the `entry_context["intraday_trend"]` stamp V259-6 writes: `state`, `since` (naive New York ISO), and after a hold `first_held_at` and `released_at` (UTC ISO), `first_entry`.

**Contract note for V259-16:** `held_line` takes a keyword-only `direction` (pass the plan's own `direction`), because the stamp does not say which way the trend ran against the setup: `"bullish"` reads "while the market trend was down", `"bearish"` "... was up". Without it the line reads "... was against it". The positional form `held_line(stamp)` the index names still works.

Clock rule: an aware ISO string is converted to New York wall time; a naive one is New York already (the stamp's `since` is naive New York by V259-6's contract). The hold span "11:20–14:35" carries no "ET" suffix, matching the spec's shape.

- [ ] **Step 1: Write the failing test**

Create `tests/scanning/test_intraday_text.py`:

```python
"""v259: the intraday trend's words -- notice lines, alert lines (spec § 3, verbatim)."""
import pytest

from swingbot.core.presentation import intraday_text as words

UNCHANGED = "Alerts already sent and your resting orders are unchanged."
REISSUE = "Held setups may be re-issued at new prices if they still qualify."


def _payload(to_state="DOWN", flipped_at="2026-12-01T16:15:00+00:00", mode="on", count=1,
             choppy=False):
    return {"to_state": to_state, "flipped_at": flipped_at, "mode": mode, "count": count,
            "choppy": choppy, "from_state": "NEUTRAL"}


@pytest.mark.parametrize("iso, clock", [
    ("2026-12-01T16:15:00+00:00", "11:15 ET"),      # aware UTC, winter (UTC-5)
    ("2026-07-01T14:30:00+00:00", "10:30 ET"),      # aware UTC, summer (UTC-4)
    ("2026-12-01T10:45:00", "10:45 ET"),            # naive = New York already
])
def test_et_clock(iso, clock):
    assert words.et_clock(iso) == clock


def test_the_three_notices_word_for_word():
    assert words.notice_line(_payload()) == (
        f"Market turned DOWN 11:15 ET — new long alerts on hold. {UNCHANGED}")
    assert words.notice_line(_payload("UP", "2026-12-01T19:30:00+00:00")) == (
        f"Market turned UP 14:30 ET — new short alerts on hold. {UNCHANGED}")
    assert words.notice_line(_payload("NEUTRAL", "2026-12-01T20:00:00+00:00")) == (
        f"Market NEUTRAL 15:00 ET — no hold. {REISSUE}")


def test_shadow_says_would_hold_and_would_not_hold():
    assert words.notice_line(_payload(mode="shadow")) == (
        f"Market turned DOWN 11:15 ET — new long alerts would hold. {UNCHANGED}")
    assert words.notice_line(_payload("UP", "2026-12-01T19:30:00+00:00", mode="shadow")) == (
        f"Market turned UP 14:30 ET — new short alerts would hold. {UNCHANGED}")
    assert words.notice_line(_payload("NEUTRAL", "2026-12-01T20:00:00+00:00", mode="shadow")) == (
        f"Market NEUTRAL 15:00 ET — would not hold. {REISSUE}")


def test_the_choppy_line_wins_over_the_flip_line():
    assert words.notice_line(_payload(count=4, choppy=True)) == (
        "Choppy session: 4 flips so far — details on the site")


@pytest.mark.parametrize("stamp, line", [
    ({"state": "UP", "since": "2026-12-01T10:45:00"}, "Intraday market: Up since 10:45 ET"),
    ({"state": "DOWN", "since": "2026-12-01T11:15:00"}, "Intraday market: Down since 11:15 ET"),
    ({"state": "NEUTRAL", "since": None}, "Intraday market: Neutral"),
    ({"state": "UNKNOWN", "since": None}, "Intraday market: No data"),
    ({"state": "OFF_HOURS", "since": None}, "Intraday market: Off hours"),
    ({"state": "bogus"}, None), ({}, None), (None, None), ("UP", None),
])
def test_alert_line(stamp, line):
    assert words.alert_line(stamp) == line


HELD = {"state": "NEUTRAL", "since": "2026-12-01T14:30:00", "would_hold": False,
        "first_held_at": "2026-12-01T16:20:00+00:00", "first_entry": 142.1, "first_stop": 139.5,
        "released_at": "2026-12-01T19:35:00+00:00"}


def test_held_line_names_the_span_the_trend_and_the_first_entry():
    assert words.held_line(HELD, direction="bullish") == (
        "held back 11:20–14:35 while the market trend was down · first qualified at 142.10"
        " · expiry counts from now")
    assert "while the market trend was up" in words.held_line(HELD, direction="bearish")
    assert "while the market trend was against it" in words.held_line(HELD)


def test_held_line_without_a_release_time_or_an_entry():
    stamp = {**HELD, "released_at": None, "first_entry": None}
    assert words.held_line(stamp, direction="bullish") == (
        "held back 11:20 while the market trend was down · expiry counts from now")


@pytest.mark.parametrize("stamp", [None, {}, {"state": "UP", "since": None},
                                   {"first_held_at": None}, "first_held_at"])
def test_no_held_line_without_a_prior_hold(stamp):
    assert words.held_line(stamp, direction="bullish") is None


def test_labels_cover_every_reader_state():
    assert words.LABELS == {"UP": "Up", "DOWN": "Down", "NEUTRAL": "Neutral",
                            "UNKNOWN": "No data", "OFF_HOURS": "Off hours"}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/scanning/test_intraday_text.py`
Expected: FAIL — `ImportError: cannot import name 'intraday_text' from 'swingbot.core.presentation'`.

- [ ] **Step 3: Write the module**

Create `swingbot/core/presentation/intraday_text.py`:

```python
"""v259: the intraday trend's words (spec § 3) -- notices, alert lines, labels.

One vocabulary for every surface: the flip notice (scanning/intraday_notices),
the alert lines (alert_embeds, V259-16) and the labels. Clock times are New
York wall time ("11:15 ET"): an aware ISO string is converted, a naive one is
New York already (the stamp's `since`). Pure: no config, no clock.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

from swingbot.core.market.session import US_MARKET_TZ

LABELS = {"UP": "Up", "DOWN": "Down", "NEUTRAL": "Neutral", "UNKNOWN": "No data",
          "OFF_HOURS": "Off hours"}
UNCHANGED = "Alerts already sent and your resting orders are unchanged."
REISSUE = "Held setups may be re-issued at new prices if they still qualify."
CHOPPY = "Choppy session: {count} flips so far — details on the site"
#: confirmed state -> the side whose new alerts it holds
_HELD_SIDE = {"DOWN": "long", "UP": "short"}
#: plan direction -> the trend that held it
_AGAINST = {"bullish": "down", "bearish": "up"}


def _ny(iso: str) -> datetime:
    stamp = datetime.fromisoformat(iso)
    return stamp if stamp.tzinfo is None else stamp.astimezone(US_MARKET_TZ).replace(tzinfo=None)


def _hm(iso: str) -> str:
    return _ny(iso).strftime("%H:%M")


def et_clock(iso: str) -> str:
    """'11:15 ET' for an aware ISO instant or a naive New York ISO time."""
    return f"{_hm(iso)} ET"


def _turned(payload: Mapping) -> str:
    to_state, clock = payload["to_state"], et_clock(payload["flipped_at"])
    shadow = payload.get("mode") == "shadow"
    if to_state in _HELD_SIDE:
        hold = "would hold" if shadow else "on hold"
        return (f"Market turned {to_state} {clock} — new {_HELD_SIDE[to_state]} alerts {hold}."
                f" {UNCHANGED}")
    hold = "would not hold" if shadow else "no hold"
    return f"Market NEUTRAL {clock} — {hold}. {REISSUE}"


def notice_line(payload: Mapping) -> str:
    """The flip notice's one line (verbatim spec § 3), or the choppy line."""
    if payload.get("choppy"):
        return CHOPPY.format(count=payload["count"])
    return _turned(payload)


def alert_line(stamp: Mapping | None) -> str | None:
    """'Intraday market: Up since 10:45 ET' from a plan's own stamp; None without one."""
    if not isinstance(stamp, Mapping) or stamp.get("state") not in LABELS:
        return None
    line = f"Intraday market: {LABELS[stamp['state']]}"
    since = stamp.get("since")
    return f"{line} since {et_clock(since)}" if since else line


def held_line(stamp: Mapping | None, *, direction: str | None = None) -> str | None:
    """The released setup's line; None unless the stamp carries `first_held_at`."""
    if not isinstance(stamp, Mapping) or not stamp.get("first_held_at"):
        return None
    released = stamp.get("released_at")
    span = _hm(stamp["first_held_at"]) + (f"–{_hm(released)}" if released else "")
    trend = _AGAINST.get(direction, "against it")
    parts = [f"held back {span} while the market trend was {trend}"]
    if stamp.get("first_entry") is not None:
        parts.append(f"first qualified at {float(stamp['first_entry']):.2f}")
    parts.append("expiry counts from now")
    return " · ".join(parts)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python scripts/dev/testrun.py file tests/scanning/test_intraday_text.py`
Expected: PASS.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (every function A-rank).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/presentation/intraday_text.py tests/scanning/test_intraday_text.py
git commit -m "feat(v259): intraday_text -- verbatim flip notice lines, alert and held lines"
```

### Task V259-9b: Lifecycle kind, notice payload/event/embed, renderer

**Model:** opus — a new queue kind touches the shared validator two pinned tests guard, and the cap and the simple-channel routing are partner-facing

Second half of the V259-9 split. Runs after V259-9 (it imports `intraday_text`).

**Files:**
- Modify: `swingbot/core/infra/lifecycle_events.py` (`KINDS`, new validator, `_STATUS_VALIDATORS`)
- Modify: `swingbot/core/scanning/lifecycle_notifications.py` (`_STATUS_RENDERERS`)
- Create: `swingbot/core/scanning/intraday_notices.py`
- Modify: `tests/infra/test_lifecycle_events_market_shock.py` (the `KINDS` pin)
- Modify: `tests/infra/test_lifecycle_events_bear_regime.py` (the `KINDS[-1]` pin)
- Create: `tests/infra/test_lifecycle_events_intraday_trend.py`
- Create: `tests/scanning/test_intraday_notices.py`

**Interfaces:**
- Consumes: `make_event`, `validate_event`, `_aware`, `_iso_day` (existing, `lifecycle_events.py`); `ui.status_embed(title, description, colour)` (`from swingbot.core import presentation as ui`, as `regime_notices.py` uses it); `kinds.HEALTH_RED`, `kinds.HEALTH_GREEN`, `kinds.RESULT_GREY`; `config.DISCORD_CHANNEL_TRADES_SIMPLE_ID` (a string, blank when unset); from V259-9: `intraday_text.notice_line`, `intraday_text.LABELS`.
- Produces (index Contracts, final):
  - `lifecycle_events.KINDS = ("trade_closed", "plan_transition", "market_shock", "bear_regime", "intraday_trend")`, plus `INTRADAY_STATES = ("UP", "DOWN", "NEUTRAL")` and `INTRADAY_MODES = ("shadow", "on")`.
  - `intraday_notices.KIND = "intraday_trend"`, `NOTICE_CAP = 3`, `payload(flip_row, *, mode, count) -> dict | None`, `notice_event(payload, *, session_date: str) -> dict`, `notice_for(flip_row, *, mode) -> Callable[[int], dict | None]`, `build_intraday_embed(event) -> discord.Embed`.
  - `flip_row` is the flips-table row dict V259-10 builds: `session_date` (date), `flipped_at` and `computed_at` (aware datetimes), `from_state`, `to_state`, `spy_close`, `vwap`, `ema_fast`, `ema_slow`. `mode` is the **effective** mode for that flip, which V259-10 works out per direction.

Why `notice_event` reads its own channel: the v239/v210 notices route to the ops or trades channel (`regime_notices.py:83`). This one goes to the simple channel only. A blank `DISCORD_CHANNEL_TRADES_SIMPLE_ID` leaves `target_channel_id=None`, so `make_event` stores the event blocked with `destination_unresolved`. It never falls back to another channel. The queue delivery (`commands/scanning/lifecycle_delivery.py`) sends wherever `target_channel_id` says, so delivery needs no change.

The cap is computed from the session's flip count, which V259-8's `insert_flip` hands to `notice_for` (the new flip included). Counts 1 to 3 build the flip notice, count 4 builds the one "Choppy session" notice, and counts 5 and up return None, so nothing is enqueued. The transition id is the flips key, so the same flip always has the same event id.

**A dead pin:** in `tests/infra/test_lifecycle_events_market_shock.py` the `KINDS == (...)` assert (lines 33-34) is indented under `def event(...)`, after its `return`, so it has never run. This task replaces it with a real test function.

- [ ] **Step 1: Write the failing tests**

Create `tests/infra/test_lifecycle_events_intraday_trend.py`:

```python
"""v259: the intraday_trend kind of the v197 notify queue -- validation only."""
import pytest

from swingbot.core.infra import lifecycle_events
from swingbot.core.infra.lifecycle_events import make_event, validate_event

AT = "2026-12-01T16:16:00+00:00"
FLIP = "2026-12-01T16:15:00+00:00"


def payload(**over):
    return dict(occurred_at=AT, session_date="2026-12-01", flipped_at=FLIP,
                from_state="NEUTRAL", to_state="DOWN", mode="shadow", count=1, choppy=False,
                spy_close=650.5) | over


def event(target="7", **over):
    return make_event(transition_id=f"intraday_trend:2026-12-01:{FLIP}", kind="intraday_trend",
                      target_channel_id=target, occurred_at=AT, payload=payload(**over))


def test_kinds_gain_intraday_trend_last():
    assert lifecycle_events.KINDS[-1] == "intraday_trend"
    assert lifecycle_events.INTRADAY_STATES == ("UP", "DOWN", "NEUTRAL")
    assert lifecycle_events.INTRADAY_MODES == ("shadow", "on")


def test_flip_and_choppy_events_pass():
    validate_event(event())
    validate_event(event(from_state="DOWN", to_state="UP", mode="on", count=3))
    validate_event(event(count=4, choppy=True, spy_close=651))


def test_a_blank_channel_is_stored_blocked_never_rerouted():
    built = event(target=None)
    assert built["target_channel_id"] is None
    assert built["blocked"] is True and built["last_error"] == "destination_unresolved"


@pytest.mark.parametrize("over", [
    {"from_state": "UNKNOWN"}, {"to_state": "OFF_HOURS"}, {"to_state": "NEUTRAL"},
    {"mode": "off"}, {"mode": None}, {"count": 0}, {"count": True}, {"count": "2"},
    {"choppy": "no"}, {"choppy": None}, {"spy_close": None}, {"spy_close": float("nan")},
    {"spy_close": True}, {"occurred_at": "2026-12-01T16:16:00"},
    {"flipped_at": "2026-12-01T11:15:00"}, {"flipped_at": None}, {"session_date": "12/01/2026"},
])
def test_a_malformed_payload_is_refused(over):
    with pytest.raises(ValueError):
        event(**over)


def test_the_regime_kind_still_validates_its_own_payload():
    with pytest.raises(ValueError, match="invalid_regime_notice_kind"):
        make_event(transition_id="t", kind="bear_regime", target_channel_id="7",
                   occurred_at=AT, payload=payload())
```

Create `tests/scanning/test_intraday_notices.py`:

```python
"""v259: the flip notice -- payload, cap, simple-channel event, embed (spec § 3)."""
from datetime import date, datetime, timedelta, timezone

import pytest

from swingbot import config
from swingbot.core.presentation import intraday_text
from swingbot.core.scanning import intraday_notices as notices
from swingbot.core.scanning import lifecycle_notifications

DAY = date(2026, 12, 1)
AT_1115 = datetime(2026, 12, 1, 16, 15, tzinfo=timezone.utc)
AT_1430 = datetime(2026, 12, 1, 19, 30, tzinfo=timezone.utc)


def _row(to_state="DOWN", from_state="NEUTRAL", at=AT_1115):
    return {"session_date": DAY, "flipped_at": at, "from_state": from_state, "to_state": to_state,
            "spy_close": 650.5, "vwap": 651.25, "ema_fast": 650.75, "ema_slow": 651.0,
            "computed_at": at + timedelta(minutes=1)}


@pytest.fixture(autouse=True)
def _channels(monkeypatch):
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_SIMPLE_ID", "555")
    monkeypatch.setattr(config, "DISCORD_CHANNEL_OPS_ID", "111")
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_ID", "222")


def test_payload_shape():
    assert notices.payload(_row(), mode="shadow", count=1) == {
        "occurred_at": "2026-12-01T16:16:00+00:00", "session_date": "2026-12-01",
        "flipped_at": "2026-12-01T16:15:00+00:00", "from_state": "NEUTRAL", "to_state": "DOWN",
        "mode": "shadow", "count": 1, "choppy": False, "spy_close": 650.5}
    assert notices.NOTICE_CAP == 3 and notices.KIND == "intraday_trend"


@pytest.mark.parametrize("count, choppy", [(1, False), (2, False), (3, False), (4, True)])
def test_three_flip_notices_then_one_choppy_line(count, choppy):
    assert notices.payload(_row(), mode="on", count=count)["choppy"] is choppy


@pytest.mark.parametrize("count", [5, 6, 12])
def test_nothing_after_the_choppy_line(count):
    assert notices.payload(_row(), mode="on", count=count) is None
    assert notices.notice_for(_row(), mode="on")(count) is None


def test_the_event_goes_to_the_simple_channel_keyed_by_the_flip():
    built = notices.notice_for(_row(), mode="on")(1)
    assert built["kind"] == "intraday_trend" and built["target_channel_id"] == "555"
    assert built["transition_id"] == "intraday_trend:2026-12-01:2026-12-01T16:15:00+00:00"
    assert built["blocked"] is False and built["payload"]["mode"] == "on"
    again = notices.notice_for(_row(), mode="on")(2)
    assert again["event_id"] == built["event_id"]           # one flip, one identity
    other = notices.notice_for(_row("UP", "DOWN", AT_1430), mode="on")(2)
    assert other["event_id"] != built["event_id"]


def test_a_blank_simple_channel_blocks_and_never_falls_back(monkeypatch):
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_SIMPLE_ID", "")
    built = notices.notice_for(_row(), mode="on")(1)
    assert built["target_channel_id"] is None and built["blocked"] is True
    assert built["last_error"] == "destination_unresolved"


def test_iso_string_rows_build_the_same_event():
    row = {**_row(), "session_date": "2026-12-01", "flipped_at": AT_1115.isoformat(),
           "computed_at": (AT_1115 + timedelta(minutes=1)).isoformat()}
    assert notices.notice_for(row, mode="on")(1) == notices.notice_for(_row(), mode="on")(1)


def test_the_queue_renders_the_flip_embed():
    built = notices.notice_for(_row(), mode="on")(1)
    embed = lifecycle_notifications.build_lifecycle_notification(built)
    assert embed.title == "Intraday market: Down"
    assert embed.description == intraday_text.notice_line(built["payload"])
    assert embed.description.startswith("Market turned DOWN 11:15 ET — new long alerts on hold.")
    assert embed.footer.text == f"Event {built['event_id']}"
    assert embed.timestamp == datetime(2026, 12, 1, 16, 16, tzinfo=timezone.utc)


def test_the_choppy_embed():
    embed = notices.build_intraday_embed(notices.notice_for(_row(), mode="shadow")(4))
    assert embed.title == "Intraday market: choppy session"
    assert embed.description == "Choppy session: 4 flips so far — details on the site"
```

Edit `tests/infra/test_lifecycle_events_market_shock.py`. Delete the dead lines 33-34 (indented under `event()`, after its `return`):

```python
    assert lifecycle_events.KINDS == ("trade_closed", "plan_transition", "market_shock",
                                      "bear_regime")   # v239 appends bear_regime
```

and put this real test at module level in their place (two blank lines after `event()`):

```python
def test_kinds_list_every_queue_kind_in_order():
    assert lifecycle_events.KINDS == ("trade_closed", "plan_transition", "market_shock",
                                      "bear_regime", "intraday_trend")   # v259 appends intraday_trend
```

Edit `tests/infra/test_lifecycle_events_bear_regime.py`. Replace:

```python
def test_kinds_gain_bear_regime_last():
    assert lifecycle_events.KINDS[-1] == "bear_regime"
```

with:

```python
def test_kinds_gain_bear_regime_before_intraday_trend():
    assert lifecycle_events.KINDS[3:] == ("bear_regime", "intraday_trend")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/infra/test_lifecycle_events_intraday_trend.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.infra.lifecycle_events' has no attribute 'INTRADAY_STATES'`, and `make_event` refuses kind `intraday_trend` (`invalid_event_kind_or_identity`).

Run: `python scripts/dev/testrun.py file tests/scanning/test_intraday_notices.py`
Expected: FAIL — `ImportError: cannot import name 'intraday_notices'`.

- [ ] **Step 3: Add the kind and its validator**

In `swingbot/core/infra/lifecycle_events.py`:

1. Add `import math` above `from copy import deepcopy`.
2. Replace the `KINDS` block (its comment, `KINDS`, `REGIME_NOTICE_KINDS`) with:

```python
#: v210/v239/v259: the v197 queue's event kinds; market_shock, bear_regime and
#: intraday_trend are status notices, not lifecycle events.
KINDS = ("trade_closed", "plan_transition", "market_shock", "bear_regime", "intraday_trend")
REGIME_NOTICE_KINDS = ("transition", "pullback")
#: Restated from core/market/intraday_trend (confirmed states only) and
#: core/scanning/intraday_gate so this module imports neither.
INTRADAY_STATES = ("UP", "DOWN", "NEUTRAL")
INTRADAY_MODES = ("shadow", "on")
```

3. After `_validate_regime_payload`, add:

```python
def _validate_intraday_flip(payload):
    states = (payload.get("from_state"), payload.get("to_state"))
    if any(state not in INTRADAY_STATES for state in states):
        raise ValueError("invalid_intraday_state")
    if states[0] == states[1]:
        raise ValueError("intraday_notice_without_flip")
    if payload.get("mode") not in INTRADAY_MODES:
        raise ValueError("invalid_intraday_mode")


def _validate_intraday_payload(payload):
    """v259: an intraday trend flip notice (intraday_notices.payload)."""
    _validate_intraday_flip(payload)
    count = payload.get("count")
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        raise ValueError("invalid_intraday_count")
    if not isinstance(payload.get("choppy"), bool):
        raise ValueError("invalid_choppy_flag")
    spy = payload.get("spy_close")
    if isinstance(spy, bool) or not isinstance(spy, (int, float)) or not math.isfinite(spy):
        raise ValueError("invalid_spy_close")
    _aware(payload.get("occurred_at"))
    _aware(payload.get("flipped_at"))
    _iso_day(payload.get("session_date"))
```

4. Replace `_STATUS_VALIDATORS` with:

```python
_STATUS_VALIDATORS = {"market_shock": _validate_shock_payload,
                      "bear_regime": _validate_regime_payload,
                      "intraday_trend": _validate_intraday_payload}
```

- [ ] **Step 4: Write the notices module and register its renderer**

Create `swingbot/core/scanning/intraday_notices.py`:

```python
"""v259: intraday trend flip notices for the v197 notify queue (spec § 3).

Payload half: one payload per stored flip, told the session's flip count by
the flips repository (V259-8), so the cap lives here: counts 1..NOTICE_CAP
post the flip line, NOTICE_CAP + 1 posts the one choppy line, later counts
build nothing. Event half: the simple channel only
(DISCORD_CHANNEL_TRADES_SIMPLE_ID); blank leaves the event blocked, never
rerouted to the ops or trades channel the regime notices use. Renderer half:
one plain status embed. WHEN to notify is intraday_scan's call (V259-10).
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import discord

from swingbot import config
from swingbot.core import presentation as ui
from swingbot.core.infra.lifecycle_events import make_event
from swingbot.core.presentation import intraday_text, kinds

KIND = "intraday_trend"
NOTICE_CAP = 3
CHOPPY_TITLE = "Intraday market: choppy session"
COLOURS = {"DOWN": kinds.HEALTH_RED, "UP": kinds.HEALTH_GREEN, "NEUTRAL": kinds.RESULT_GREY}


def _iso(value) -> str:
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def payload(flip_row: dict, *, mode: str, count: int) -> dict | None:
    """The notice payload for the session's `count`-th flip; None past the choppy line."""
    if count > NOTICE_CAP + 1:
        return None
    return {"occurred_at": _iso(flip_row["computed_at"]),
            "session_date": _iso(flip_row["session_date"]),
            "flipped_at": _iso(flip_row["flipped_at"]),
            "from_state": flip_row["from_state"], "to_state": flip_row["to_state"],
            "mode": mode, "count": count, "choppy": count == NOTICE_CAP + 1,
            "spy_close": float(flip_row["spy_close"])}


def notice_event(payload: dict, *, session_date: str) -> dict:
    """The queue event, keyed by the flip, so a restart never reposts it."""
    channel = config.DISCORD_CHANNEL_TRADES_SIMPLE_ID or None
    return make_event(transition_id=f"{KIND}:{session_date}:{payload['flipped_at']}", kind=KIND,
                      target_channel_id=channel, occurred_at=payload["occurred_at"],
                      payload=payload)


def notice_for(flip_row: dict, *, mode: str) -> Callable[[int], dict | None]:
    """The `notice_for` callback `IntradayFlipsRepository.insert_flip` calls on a won insert."""
    def build(count: int) -> dict | None:
        built = payload(flip_row, mode=mode, count=count)
        return None if built is None else notice_event(built, session_date=built["session_date"])
    return build


def _title(payload: dict) -> str:
    if payload["choppy"]:
        return CHOPPY_TITLE
    return f"Intraday market: {intraday_text.LABELS[payload['to_state']]}"


def build_intraday_embed(event: dict) -> discord.Embed:
    """The status embed for one validated intraday_trend event."""
    payload = event["payload"]
    colour = kinds.RESULT_GREY if payload["choppy"] else COLOURS[payload["to_state"]]
    embed = ui.status_embed(_title(payload), intraday_text.notice_line(payload), colour)
    embed.set_footer(text=f"Event {event['event_id']}")
    embed.timestamp = datetime.fromisoformat(payload["occurred_at"])
    return embed
```

In `swingbot/core/scanning/lifecycle_notifications.py`, change the scanning import line to:

```python
from swingbot.core.scanning import intraday_notices, regime_notices, shock_notices
```

and `_STATUS_RENDERERS` (with its comment) to:

```python
#: v210/v239/v259: status notices render as plain status embeds, without transition fields.
_STATUS_RENDERERS = {"market_shock": shock_notices.build_shock_embed,
                     "bear_regime": regime_notices.build_regime_embed,
                     "intraday_trend": intraday_notices.build_intraday_embed}
```

- [ ] **Step 5: Run the tests to verify they pass**

```bash
python scripts/dev/testrun.py file tests/infra/test_lifecycle_events_intraday_trend.py
python scripts/dev/testrun.py file tests/infra/test_lifecycle_events_market_shock.py
python scripts/dev/testrun.py file tests/infra/test_lifecycle_events_bear_regime.py
python scripts/dev/testrun.py file tests/scanning/test_intraday_notices.py
python scripts/dev/testrun.py file tests/scanning/test_lifecycle_notifications.py
```

Expected: PASS each (the market-shock file gains one test, the revived pin).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (`_validate_intraday_payload` is the largest new function, under 10).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/infra/lifecycle_events.py swingbot/core/scanning/lifecycle_notifications.py \
  swingbot/core/scanning/intraday_notices.py tests/infra/test_lifecycle_events_market_shock.py \
  tests/infra/test_lifecycle_events_bear_regime.py \
  tests/infra/test_lifecycle_events_intraday_trend.py tests/scanning/test_intraday_notices.py
git commit -m "feat(v259): intraday_trend queue kind -- simple-channel flip notice and cap"
```

### Task V259-10: Pass wiring: `intraday_mode`, `context_for_pass`, the flips writer

**Model:** opus — the one module that touches the clock, the network and two stores per scan pass; timezone and degrade-never-raise mistakes here are silent

V259-10 is split before writing (the two halves together pass 20 KB). This task is the pass itself: mode, snapshot, flips writer. **V259-10b** (next) adds the hold lineage to the same module and test file: the prior holds `context_for_pass` loads, `gate_plan` and `record_verdict`. Until V259-10b lands, the context carries no prior holds and `holds_repo` is accepted but not read.

**Files:**
- Create: `swingbot/core/scanning/intraday_scan.py`
- Create: `tests/scanning/test_intraday_scan.py`

**Interfaces:**
- Consumes: V259-1/V259-2 `intraday_trend` (`session_hours`, `usable_bars` and `classify` (both accept None bars), `flips(bars, session)`, `Flip` with naive-New-York `at`, `IntradayTrend`, the state and reason constants); V259-3 `spy_intraday.fetch_spy_15m(now_et)` (naive New York); V259-5 `config.INTRADAY_TREND_MODE` / `_LONG` / `_SHORT`; V259-6 `IntradayContext` (raises unless mode is `shadow`/`on` and `now` is aware); V259-8/V259-8b `intraday_flips_repo().insert_flip(row, *, notice_for)` (refuses naive instants; calls `notice_for(n)` only on a won insert) ; V259-9b `intraday_notices.notice_for(row, *, mode)`; `swallowed` (`swingbot/core/infra/swallowed.py:62`); `session.US_MARKET_TZ`.
- Produces (index Contracts, final): `intraday_mode() -> str` (`"off"` for anything unknown) and `context_for_pass(now=None, *, fetch=None, flips_repo=None, holds_repo=None) -> IntradayContext | None`. V259-12 calls it once per short-lane run (`_lane_state`), and V259-13 once per scan pass beside `regime_scan.regime_for_pass()`.

**Decisions the code encodes (see the module docstring for the order):**
- `off` returns None before the clock, the fetch, the reader or a store is touched. This keeps `off` byte-identical at every call site.
- **No forming bar.** The flips writer passes `usable_bars(bars, now_et=now_et)` to `flips()`, because `flips()` clocks at the session close and would otherwise count a still-forming Yahoo bar.
- **Write-once flips.** `flipped_at` is the confirming bar's close converted to aware UTC, and `computed_at` is the pass time. A flip seen again, after a restart, or on a bar Yahoo later revises loses its insert, posts nothing and is never rewritten (spec § 1, Revisions).
- **Notice mode per flip.** A flip to `DOWN` words "on hold" only in mode `on` with `INTRADAY_TREND_LONG`. A flip to `UP` needs `INTRADAY_TREND_SHORT`, and a flip to `NEUTRAL` either switch. Otherwise it words "would hold", because in `on` a disabled direction behaves as shadow (spec § 2).
- **Never raises.** A failed fetch gives None bars (`UNKNOWN`/`stale`). A failed flips write is logged and skipped. Any other failure, such as a naive `now`, returns None, which every call site treats as `off`.

The tests use in-memory repositories with V259-8/V259-8b's method signatures, so this task needs no Postgres (the SQL is pinned by V259-8/V259-8b).

- [ ] **Step 1: Write the failing test**

Create `tests/scanning/test_intraday_scan.py`:

```python
"""v259: the intraday trend pass -- off builds nothing, flips once, never raises."""
from datetime import date, datetime, timezone

import pytest

from swingbot import config
from swingbot.core.market import intraday_trend as it
from swingbot.core.scanning import intraday_gate as ig
from swingbot.core.scanning import intraday_scan as isc

NOW = datetime(2026, 12, 1, 16, 20, tzinfo=timezone.utc)          # Tuesday 11:20 ET
NOW_ET = datetime(2026, 12, 1, 11, 20)
DAY = date(2026, 12, 1)
FRAME = object()                                                  # stands in for the bars
TREND = it.IntradayTrend(state=it.DOWN, since=datetime(2026, 12, 1, 11, 15),
                         last_bar_close=datetime(2026, 12, 1, 11, 15), vwap=651.25,
                         ema_fast=650.5, ema_slow=651.0, raw_state=it.DOWN, reason=None)
FLIPS = [it.Flip(datetime(2026, 12, 1, 10, 45), it.NEUTRAL, it.UP, 652.0, 651.5, 652.2, 651.9),
         it.Flip(datetime(2026, 12, 1, 11, 15), it.UP, it.DOWN, 650.5, 651.25, 650.5, 651.0)]


class Boom:
    def __getattr__(self, name):
        raise AssertionError(f"touched under off: {name}")


class FakeFlips:
    """insert_flip as V259-8: write-once on (session_date, flipped_at), counted notice."""

    def __init__(self, fail=False):
        self.rows, self.events, self.fail = {}, [], fail

    def insert_flip(self, row, *, notice_for=None):
        if self.fail:
            raise RuntimeError("db down")
        key = (row["session_date"], row["flipped_at"])
        if key in self.rows:
            return False
        self.rows[key] = row
        count = sum(1 for day, _ in self.rows if day == row["session_date"])
        event = notice_for(count) if notice_for is not None else None
        if event is not None:
            self.events.append(event)
        return True


class FakeHolds:
    """holds_on / insert as V259-8b, over a list."""

    KEY = ("session_date", "ticker", "direction", "strategy", "horizon", "held_at")

    def __init__(self, rows=(), fail=False):
        self.rows, self.fail, self.reads = list(rows), fail, []

    def holds_on(self, day):
        self.reads.append(day)
        if self.fail:
            raise RuntimeError("db down")
        return [dict(row, doc={}) for row in self.rows if row["session_date"] == day]

    def insert(self, row):
        if self.fail:
            raise RuntimeError("db down")
        key = tuple(row[k] for k in self.KEY)
        if any(tuple(r[k] for k in self.KEY) == key for r in self.rows):
            return False
        self.rows.append(dict(row))
        return True


@pytest.fixture
def shadow(monkeypatch):
    monkeypatch.setattr(config, "INTRADAY_TREND_MODE", "shadow")
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_SIMPLE_ID", "555")


@pytest.fixture
def trend_down(monkeypatch):
    seen = {}

    def classify(bars, *, now_et, session):
        seen.update(bars=bars, now_et=now_et, session=session)
        return TREND
    monkeypatch.setattr(it, "classify", classify)
    return seen


@pytest.fixture
def two_flips(monkeypatch):
    seen = {}

    def usable(bars, *, now_et):
        seen.update(bars=bars, now_et=now_et)
        return "USABLE"

    def flips(bars, session):
        assert bars == "USABLE"            # never the raw frame: a forming bar must not count
        seen["session"] = session
        return list(FLIPS)
    monkeypatch.setattr(it, "usable_bars", usable)
    monkeypatch.setattr(it, "flips", flips)
    return seen


def _pass(**over):
    kwargs = dict(fetch=lambda now_et: FRAME, flips_repo=FakeFlips(), holds_repo=FakeHolds())
    kwargs.update(over)
    return isc.context_for_pass(NOW, **kwargs)


@pytest.mark.parametrize("raw, mode", [("off", "off"), ("bogus", "off"), ("", "off"),
                                       (None, "off"), (" SHADOW ", "shadow"), ("on", "on")])
def test_mode_is_normalised_and_unknown_is_off(monkeypatch, raw, mode):
    monkeypatch.setattr(config, "INTRADAY_TREND_MODE", raw)
    assert isc.intraday_mode() == mode


def test_off_builds_nothing_and_fetches_nothing():
    assert config.INTRADAY_TREND_MODE == "off"       # the autouse pin (V259-5)

    def fetch(now_et):
        raise AssertionError("fetched under off")
    assert isc.context_for_pass(NOW, fetch=fetch, flips_repo=Boom(), holds_repo=Boom()) is None


def test_the_shadow_context_is_one_snapshot(shadow, trend_down, monkeypatch):
    monkeypatch.setattr(config, "INTRADAY_TREND_LONG", True)
    ctx = _pass()
    assert (ctx.trend, ctx.mode, ctx.long_on, ctx.short_on) == (TREND, "shadow", True, False)
    assert (ctx.now, ctx.session_date, dict(ctx.prior_holds)) == (NOW, DAY, {})
    assert trend_down["bars"] is FRAME and trend_down["now_et"] == NOW_ET
    assert trend_down["now_et"].tzinfo is None and trend_down["session"].day == DAY


def test_a_failed_fetch_reads_unknown_and_writes_no_flip(shadow):
    flips = FakeFlips()

    def fetch(now_et):
        raise TimeoutError("yahoo")
    ctx = _pass(fetch=fetch, flips_repo=flips)
    assert ctx.trend.state == it.UNKNOWN and ctx.trend.reason == it.REASON_STALE
    assert flips.rows == {}


def test_flips_are_cut_to_closed_bars_stored_in_utc_and_noticed_once(shadow, trend_down,
                                                                     two_flips):
    flips = FakeFlips()
    _pass(flips_repo=flips)
    assert two_flips["bars"] is FRAME and two_flips["now_et"] == NOW_ET
    assert two_flips["session"].day == DAY
    rows = list(flips.rows.values())
    assert [r["flipped_at"] for r in rows] == [datetime(2026, 12, 1, 15, 45, tzinfo=timezone.utc),
                                               datetime(2026, 12, 1, 16, 15, tzinfo=timezone.utc)]
    assert rows[1] == {"session_date": DAY, "flipped_at": datetime(2026, 12, 1, 16, 15,
                                                                   tzinfo=timezone.utc),
                       "from_state": "UP", "to_state": "DOWN", "spy_close": 650.5,
                       "vwap": 651.25, "ema_fast": 650.5, "ema_slow": 651.0, "computed_at": NOW}
    assert [(e["payload"]["count"], e["payload"]["mode"]) for e in flips.events] == [
        (1, "shadow"), (2, "shadow")]
    assert {e["target_channel_id"] for e in flips.events} == {"555"}
    _pass(flips_repo=flips)                                     # next pass, same flips
    assert len(flips.events) == 2                               # a lost insert never reposts


@pytest.mark.parametrize("to_state, long_on, short_on, mode, words", [
    (it.DOWN, True, False, "on", "on"), (it.DOWN, False, True, "on", "shadow"),
    (it.UP, False, True, "on", "on"), (it.UP, True, False, "on", "shadow"),
    (it.NEUTRAL, True, False, "on", "on"), (it.NEUTRAL, False, False, "on", "shadow"),
    (it.DOWN, True, True, "shadow", "shadow"),
])
def test_the_notice_words_the_mode_its_direction_runs_in(to_state, long_on, short_on, mode,
                                                         words):
    assert isc._notice_mode(to_state, mode, long_on, short_on) == words


def test_a_flips_store_failure_keeps_the_trend(shadow, trend_down, two_flips):
    ctx = _pass(flips_repo=FakeFlips(fail=True))
    assert ctx is not None and ctx.trend is TREND


def test_a_non_session_day_reads_no_store_and_has_no_session(shadow):
    saturday = datetime(2026, 12, 5, 16, 20, tzinfo=timezone.utc)
    flips, holds = FakeFlips(), FakeHolds()
    ctx = isc.context_for_pass(saturday, fetch=lambda now_et: None, flips_repo=flips,
                               holds_repo=holds)
    assert ctx.trend.state == it.OFF_HOURS and ctx.session_date is None
    assert flips.rows == {} and dict(ctx.prior_holds) == {}


def test_pre_market_is_off_hours_with_the_day_known(shadow):
    early = datetime(2026, 12, 1, 8, 9, tzinfo=timezone.utc)      # 03:09 ET
    ctx = isc.context_for_pass(early, fetch=lambda now_et: None, flips_repo=FakeFlips(),
                               holds_repo=FakeHolds())
    assert ctx.trend.state == it.OFF_HOURS and ctx.session_date == DAY


def test_any_other_failure_is_none_never_raised(shadow, monkeypatch):
    def broken(day):
        raise RuntimeError("calendar")
    monkeypatch.setattr(it, "session_hours", broken)
    assert _pass() is None


def test_a_naive_clock_is_refused_as_none(shadow, trend_down):
    assert isc.context_for_pass(datetime(2026, 12, 1, 16, 20), fetch=lambda now_et: FRAME,
                                flips_repo=FakeFlips(), holds_repo=FakeHolds()) is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/scanning/test_intraday_scan.py`
Expected: FAIL — `ImportError: cannot import name 'intraday_scan' from 'swingbot.core.scanning'`.

- [ ] **Step 3: Write the pass half of the module**

Create `swingbot/core/scanning/intraday_scan.py`:

```python
"""v259: the intraday trend pass -- every wiring decision of the gate (spec §§ 1-3).

Once per scan pass, beside regime_scan.regime_for_pass(): `off` builds nothing
and fetches nothing. Else SPY 15-minute bars are fetched (spy_intraday,
memoised), classified at the pass time, every confirmed flip of today's
session is written once (its capped simple-channel notice enqueued in the
same transaction), and today's mode-on holds are loaded as prior holds. The
result is one immutable IntradayContext every call site shares.

Never raises: a failed fetch reads UNKNOWN, a failed store step is logged and
skipped, and any other failure returns None, which every call site treats as
off. `gate_plan` / `record_verdict` (V259-10b) are the DB half; qualify.py
stays pure (it decides and stamps), so the replay runs it with no store.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timezone

from swingbot import config
from swingbot.core.db.repositories.intraday_trend import intraday_flips_repo, intraday_holds_repo
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.market import intraday_trend as it
from swingbot.core.market.session import US_MARKET_TZ
from swingbot.core.marketdata import spy_intraday
from swingbot.core.scanning import intraday_gate as ig
from swingbot.core.scanning import intraday_notices

log = logging.getLogger(__name__)

MODES = ("off", "shadow", "on")


def intraday_mode() -> str:
    mode = str(getattr(config, "INTRADAY_TREND_MODE", "off") or "off").strip().lower()
    return mode if mode in MODES else "off"


def _utc(naive_ny: datetime) -> datetime:
    return naive_ny.replace(tzinfo=US_MARKET_TZ).astimezone(timezone.utc)


def _guarded(tag: str, fn: Callable, *args):
    """fn(*args), or None after logging: a store step never costs the pass its trend."""
    try:
        return fn(*args)
    except Exception as exc:
        swallowed(log, tag, exc, "intraday: %s failed: %s", tag, exc)
        return None


def _bars(fetch: Callable, now_et: datetime):
    return _guarded("scan.intraday.fetch", fetch, now_et)


def _notice_mode(to_state: str, mode: str, long_on: bool, short_on: bool) -> str:
    """'on' only when the side the flip holds (either side, for NEUTRAL) is enabled in mode
    on; else 'shadow' -- in mode on a disabled direction behaves as shadow (spec § 2)."""
    enabled = {it.DOWN: long_on, it.UP: short_on}.get(to_state, long_on or short_on)
    return "on" if mode == "on" and enabled else "shadow"


def _flip_row(flip: it.Flip, session: it.SessionHours, now: datetime) -> dict:
    return {"session_date": session.day, "flipped_at": _utc(flip.at),
            "from_state": flip.from_state, "to_state": flip.to_state, "spy_close": flip.close,
            "vwap": flip.vwap, "ema_fast": flip.ema_fast, "ema_slow": flip.ema_slow,
            "computed_at": now}


def _write_flips(found: list, session: it.SessionHours, now: datetime, switches: tuple,
                 repo) -> int:
    """Offer every flip to the write-once table; returns how many this pass stored."""
    won = 0
    for flip in found:
        row = _flip_row(flip, session, now)
        notice = intraday_notices.notice_for(row, mode=_notice_mode(flip.to_state, *switches))
        won += bool(repo.insert_flip(row, notice_for=notice))
    return won


def _todays_flips(bars, session, now_et: datetime) -> list:
    if bars is None or session is None:
        return []
    # flips() clocks at the session close; the cut keeps a forming bar out.
    return it.flips(it.usable_bars(bars, now_et=now_et), session)


def _build(now: datetime, mode: str, fetch: Callable, flips_repo, holds_repo) -> ig.IntradayContext:
    now_et = now.astimezone(US_MARKET_TZ).replace(tzinfo=None)
    session = it.session_hours(now_et.date())
    bars = _bars(fetch, now_et)
    trend = it.classify(bars, now_et=now_et, session=session)
    long_on, short_on = bool(config.INTRADAY_TREND_LONG), bool(config.INTRADAY_TREND_SHORT)
    found = _guarded("scan.intraday.flips_found", _todays_flips, bars, session, now_et) or []
    _guarded("scan.intraday.flips", _write_flips, found, session, now, (mode, long_on, short_on),
             flips_repo)
    return ig.IntradayContext(trend=trend, mode=mode, long_on=long_on, short_on=short_on,
                              now=now, session_date=None if session is None else session.day)


def context_for_pass(now: datetime | None = None, *, fetch=None, flips_repo=None,
                     holds_repo=None) -> ig.IntradayContext | None:
    """The pass's intraday snapshot; None under off (nothing fetched) or on any failure."""
    mode = intraday_mode()
    if mode == "off":
        return None
    try:
        if now is not None and now.tzinfo is None:
            raise ValueError("the pass clock must be timezone-aware")
        stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        return _build(stamp, mode, fetch or spy_intraday.fetch_spy_15m,
                      flips_repo or intraday_flips_repo(), holds_repo or intraday_holds_repo())
    except Exception as exc:
        swallowed(log, "scan.intraday.pass", exc,
                  "intraday pass failed; scanning without it: %s", exc, exc_info=True)
        return None
```


- [ ] **Step 4: Run test to verify it passes**

Run: `python scripts/dev/testrun.py file tests/scanning/test_intraday_scan.py`
Expected: PASS.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (every function A-rank).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/intraday_scan.py tests/scanning/test_intraday_scan.py
git commit -m "feat(v259): intraday_scan pass -- off fetches nothing, write-once capped flips"
```

### Task V259-10b: Hold lineage: prior holds, `gate_plan`, `record_verdict`

**Model:** opus — the hold/would-hold/release rows are the shadow evidence and the "first qualified at" source; a wrong mode or a missing release key is silent

Second half of the V259-10 split. Runs after V259-10 (same module and test file) and V259-8b.

**Files:**
- Modify: `swingbot/core/scanning/intraday_scan.py` (created by V259-10)
- Modify: `tests/scanning/test_intraday_scan.py` (created by V259-10; append)

**Interfaces:**
- Consumes: from V259-10, in the same module: `_build`, `_guarded`, `log`, the repository imports; in the test file: `NOW`, `DAY`, `TREND`, `Boom`, `FakeHolds`, `_pass`, fixtures `shadow`, `trend_down`. V259-6: `decide_for`, `stamp_plan`, `hold_key`, `HoldRef`, `Decision`, `HOLD`, `PASS`, `REASON_DOWN`, `REASON_UP`, `REASON_RELEASED`, `STAMP_KEY`. V259-8b: `intraday_holds_repo().holds_on(day)` and `.insert(row) -> bool` (write-once on `(session_date, ticker, direction, strategy, horizon, held_at)`; refuses a naive `held_at`). `qualify.Accepted` / `qualify.Rejected` (existing, `qualify.py:30/35`) in the tests only.
- Produces (index Contracts, final):
  - `context_for_pass(...)` now fills `IntradayContext.prior_holds`.
  - `gate_plan(plan, ctx, *, sector, repo=None) -> Decision`: `decide_for` + `stamp_plan` + the row. With `ctx` None it returns PASS (`would_hold` False) and touches nothing. V259-13 (base lane, both the merge loop and `_rebuild_item`) and V259-14 (strategy pass) call it. V259-12 calls it for the short requote rebuild.
  - `record_verdict(verdict, ctx, *, sector_of) -> bool`: the DB half for a qualify verdict that V259-11 already decided and stamped. It reads `verdict.item.intraday_decision` and `verdict.item.plan_v2`. A `Rejected` with stage `"intraday_trend"` writes the hold row, an `Accepted` writes the would-hold or release row, and any other verdict writes nothing. V259-12 calls it in `short_run._qualified_items` beside `qualify.record_verdict`.
  - `STAGE = "intraday_trend"`.

**Row rules (`intraday_trend_holds`, one per call at most):**

| Decision | Row `reason` | Row `mode` |
|---|---|---|
| HOLD (mode `on`, direction enabled) | `decision.reason` | `on` |
| PASS with `would_hold` (shadow, or `on` with the direction disabled) | `decision.reason` | `shadow` |
| PASS, not would-hold, `hold_key(plan)` in `ctx.prior_holds` | `released` | `on` |
| anything else | no row | |

`held_at` and `computed_at` are `ctx.now` (aware UTC), `entry`/`stop` are the plan's current `trigger_price`/`stop_loss`, and `horizon` is `plan.horizon_key`. No row is written when `ctx.session_date` is None. The table key includes `held_at`, so the base lane gating the same plan in the merge loop and again in `_rebuild_item` within one pass writes one row: the second insert loses. A store failure is logged and swallowed, and the decision is returned unchanged; a hold never depends on the store.

**Prior holds** are, per `(ticker, direction, strategy)`, the earliest mode-`on` hold of the session as `HoldRef(held_at, entry, stop)`. A key whose latest mode-`on` row is `released` is dropped, so a release is stamped and recorded once, and a later hold re-opens the key (with `first_held_at` still the session's first hold). Shadow rows never make a prior hold, because only a real hold delays an alert. A failed read gives no prior holds.

- [ ] **Step 1: Write the failing test**

Append to `tests/scanning/test_intraday_scan.py`:

```python
# --- V259-10b: hold lineage ------------------------------------------------------------

from dataclasses import replace                                   # noqa: E402
from types import SimpleNamespace                                 # noqa: E402

from swingbot.core.scanning import qualify                        # noqa: E402

KEY = ("AAPL", "bullish", "Confluence")
T1120 = datetime(2026, 12, 1, 16, 20, tzinfo=timezone.utc)


def _hold(ticker, minute, *, reason="intraday_trend_down", mode="on", entry=142.1,
          direction="bullish", strategy="Confluence"):
    at = datetime(2026, 12, 1, 16, minute, tzinfo=timezone.utc)
    return dict(session_date=DAY, held_at=at, ticker=ticker, direction=direction,
                strategy=strategy, horizon="4w", reason=reason, mode=mode, sector=None,
                entry=entry, stop=139.5, computed_at=at)


def _plan(direction="bullish", entry=142.1, stop=139.5):
    return SimpleNamespace(ticker="AAPL", direction=direction, strategy="Confluence",
                           horizon_key="4w", trigger_price=entry, stop_loss=stop,
                           entry_context={"atr": 1.0})


def _ctx(state=it.DOWN, mode="shadow", long_on=False, short_on=False, prior=None,
         session_date=DAY):
    return ig.IntradayContext(trend=replace(TREND, state=state), mode=mode, long_on=long_on,
                              short_on=short_on, now=NOW, session_date=session_date,
                              prior_holds=prior or {})


def _row(reason, mode, entry=142.1, sector="Technology"):
    return dict(session_date=DAY, held_at=NOW, ticker="AAPL", direction="bullish",
                strategy="Confluence", horizon="4w", reason=reason, mode=mode, sector=sector,
                entry=entry, stop=139.5, computed_at=NOW)


def test_prior_holds_are_the_first_on_hold_of_each_unreleased_key(shadow, trend_down):
    rows = [_hold("AAPL", 20), _hold("AAPL", 25, entry=143.0),
            _hold("MSFT", 21, mode="shadow"),
            _hold("NVDA", 22), _hold("NVDA", 30, reason="released", entry=150.0),
            _hold("AMD", 23), _hold("AMD", 31, reason="released"), _hold("AMD", 40, entry=99.0),
            _hold("TSLA", 24, direction="bearish", reason="intraday_trend_up")]
    holds = FakeHolds(rows)
    ctx = _pass(holds_repo=holds)
    assert dict(ctx.prior_holds) == {
        KEY: ig.HoldRef(T1120, 142.1, 139.5),
        ("AMD", "bullish", "Confluence"): ig.HoldRef(T1120.replace(minute=23), 142.1, 139.5),
        ("TSLA", "bearish", "Confluence"): ig.HoldRef(T1120.replace(minute=24), 142.1, 139.5)}
    assert holds.reads == [DAY]


def test_a_holds_store_failure_gives_no_prior_holds(shadow, trend_down):
    ctx = _pass(holds_repo=FakeHolds(fail=True))
    assert ctx is not None and dict(ctx.prior_holds) == {}


def test_a_non_session_day_reads_no_holds(shadow):
    holds = FakeHolds([_hold("AAPL", 20)])
    isc.context_for_pass(datetime(2026, 12, 5, 16, 20, tzinfo=timezone.utc),
                         fetch=lambda now_et: None, flips_repo=FakeFlips(), holds_repo=holds)
    assert holds.reads == []


def test_gate_plan_without_a_context_passes_and_touches_nothing():
    plan = _plan()
    assert isc.gate_plan(plan, None, sector="Technology", repo=Boom()) == ig.Decision(
        ig.PASS, False, None)
    assert plan.entry_context == {"atr": 1.0}


@pytest.mark.parametrize("mode, long_on, action, row_mode", [
    ("shadow", False, ig.PASS, "shadow"),
    ("shadow", True, ig.PASS, "shadow"),
    ("on", True, ig.HOLD, "on"),
    ("on", False, ig.PASS, "shadow"),
])
def test_a_long_against_a_down_trend_is_stamped_and_recorded(mode, long_on, action, row_mode):
    holds, plan = FakeHolds(), _plan()
    decision = isc.gate_plan(plan, _ctx(mode=mode, long_on=long_on), sector="Technology",
                             repo=holds)
    assert (decision.action, decision.would_hold) == (action, True)
    assert plan.entry_context[ig.STAMP_KEY]["would_hold"] is True
    assert plan.entry_context["atr"] == 1.0
    assert holds.rows == [_row("intraday_trend_down", row_mode)]


def test_a_release_is_stamped_and_recorded_once_per_pass():
    holds, plan = FakeHolds(), _plan(entry=143.05)
    ctx = _ctx(state=it.NEUTRAL, mode="on", long_on=True, prior={KEY: ig.HoldRef(T1120, 142.1, 139.5)})
    decision = isc.gate_plan(plan, ctx, sector="Technology", repo=holds)
    assert decision == ig.Decision(ig.PASS, False, None)
    stamp = plan.entry_context[ig.STAMP_KEY]
    assert (stamp["first_entry"], stamp["released_at"]) == (142.1, NOW.isoformat())
    isc.gate_plan(plan, ctx, sector="Technology", repo=holds)      # requote, same pass
    assert holds.rows == [_row("released", "on", entry=143.05)]


def test_a_pass_without_a_prior_hold_stamps_but_writes_nothing():
    holds, plan = FakeHolds(), _plan()
    isc.gate_plan(plan, _ctx(state=it.NEUTRAL), sector=None, repo=holds)
    assert plan.entry_context[ig.STAMP_KEY]["state"] == it.NEUTRAL and holds.rows == []


def test_a_short_against_an_up_trend_records_the_up_reason():
    holds, plan = FakeHolds(), _plan(direction="bearish")
    isc.gate_plan(plan, _ctx(state=it.UP), sector=None, repo=holds)
    assert [(r["direction"], r["reason"], r["mode"]) for r in holds.rows] == [
        ("bearish", "intraday_trend_up", "shadow")]


def test_no_session_date_no_row():
    holds = FakeHolds()
    isc.gate_plan(_plan(), _ctx(session_date=None), sector=None, repo=holds)
    assert holds.rows == []


def test_a_store_failure_never_changes_the_decision():
    decision = isc.gate_plan(_plan(), _ctx(mode="on", long_on=True), sector=None,
                             repo=FakeHolds(fail=True))
    assert decision.action == ig.HOLD


@pytest.fixture
def default_holds(monkeypatch):
    holds = FakeHolds()
    monkeypatch.setattr(isc, "intraday_holds_repo", lambda: holds)
    return holds


def test_gate_plan_defaults_to_the_holds_singleton(default_holds):
    isc.gate_plan(_plan(), _ctx(), sector="Technology")
    assert default_holds.rows == [_row("intraday_trend_down", "shadow")]


def _item(decision, plan=None):
    return SimpleNamespace(plan_v2=plan or _plan(), intraday_decision=decision)


HOLD_DOWN = ig.Decision(ig.HOLD, True, ig.REASON_DOWN)
WOULD_DOWN = ig.Decision(ig.PASS, True, ig.REASON_DOWN)
PLAIN = ig.Decision(ig.PASS, False, None)
PRIOR = {KEY: ig.HoldRef(T1120, 142.1, 139.5)}


@pytest.mark.parametrize("verdict, prior, row", [
    (lambda: qualify.Rejected(_item(HOLD_DOWN), "intraday_trend", ig.REASON_DOWN), None,
     ("intraday_trend_down", "on")),
    (lambda: qualify.Accepted(_item(WOULD_DOWN)), None, ("intraday_trend_down", "shadow")),
    (lambda: qualify.Accepted(_item(PLAIN)), PRIOR, ("released", "on")),
    (lambda: qualify.Accepted(_item(PLAIN)), None, None),
    (lambda: qualify.Rejected(_item(WOULD_DOWN), "trade_decision", "existing_trade"), None, None),
    (lambda: qualify.Accepted(SimpleNamespace(plan_v2=_plan())), None, None),
    (lambda: qualify.Accepted(SimpleNamespace(plan_v2=None, intraday_decision=WOULD_DOWN)),
     None, None),
])
def test_record_verdict_writes_the_row_the_verdict_earned(default_holds, verdict, prior, row):
    ctx = _ctx(mode="on", long_on=True, prior=prior)
    written = isc.record_verdict(verdict(), ctx, sector_of={"AAPL": "Technology"})
    assert written is (row is not None)
    assert default_holds.rows == ([] if row is None else [_row(*row)])


def test_record_verdict_without_a_context_does_nothing(monkeypatch):
    monkeypatch.setattr(isc, "intraday_holds_repo", Boom)
    verdict = qualify.Rejected(_item(HOLD_DOWN), "intraday_trend", ig.REASON_DOWN)
    assert isc.record_verdict(verdict, None, sector_of={}) is False


def test_record_verdict_reads_the_sector_or_none(default_holds):
    isc.record_verdict(qualify.Accepted(_item(WOULD_DOWN)), _ctx(), sector_of={})
    assert default_holds.rows[0]["sector"] is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/scanning/test_intraday_scan.py`
Expected: FAIL — the prior-holds test (`prior_holds` is empty) and `AttributeError: module 'swingbot.core.scanning.intraday_scan' has no attribute 'gate_plan'`. The V259-10 tests still pass.

- [ ] **Step 3: Add the hold lineage**

In `swingbot/core/scanning/intraday_scan.py`:

1. Change `from collections.abc import Callable` to `from collections.abc import Callable, Mapping`.
2. After `MODES = ...`, add `STAGE = "intraday_trend"`.
3. After `_todays_flips`, add:

```python
def _prior_holds(rows: list) -> dict:
    """First mode-on hold per (ticker, direction, strategy), unless its latest row is a release."""
    first, released = {}, set()
    for row in rows:                                   # holds_on: ordered by held_at
        if row["mode"] != "on":
            continue
        key = (row["ticker"], row["direction"], row["strategy"])
        if row["reason"] == ig.REASON_RELEASED:
            released.add(key)
            continue
        released.discard(key)
        first.setdefault(key, ig.HoldRef(row["held_at"], float(row["entry"]), float(row["stop"])))
    return {key: ref for key, ref in first.items() if key not in released}


def _load_prior(session, repo) -> dict:
    return {} if session is None else _prior_holds(repo.holds_on(session.day))
```

4. In `_build`, replace the final `return ig.IntradayContext(...)` statement with:

```python
    prior = _guarded("scan.intraday.holds", _load_prior, session, holds_repo) or {}
    return ig.IntradayContext(trend=trend, mode=mode, long_on=long_on, short_on=short_on,
                              now=now, session_date=None if session is None else session.day,
                              prior_holds=prior)
```

5. At the end of the module, add:

```python
def _row_kind(plan, ctx: ig.IntradayContext, decision: ig.Decision) -> tuple[str, str] | None:
    """(reason, mode) of the row this decision earns; None when it earns none."""
    if decision.action == ig.HOLD:
        return decision.reason, "on"
    if decision.would_hold:
        return decision.reason, "shadow"      # in mode on, a disabled direction is shadow
    if ig.hold_key(plan) in ctx.prior_holds:
        return ig.REASON_RELEASED, "on"
    return None


def _record(plan, ctx: ig.IntradayContext, decision: ig.Decision, sector, repo) -> bool:
    kind = _row_kind(plan, ctx, decision)
    if kind is None or ctx.session_date is None:
        return False
    row = {"session_date": ctx.session_date, "held_at": ctx.now, "ticker": plan.ticker,
           "direction": plan.direction, "strategy": plan.strategy, "horizon": plan.horizon_key,
           "reason": kind[0], "mode": kind[1], "sector": sector,
           "entry": float(plan.trigger_price), "stop": float(plan.stop_loss),
           "computed_at": ctx.now}
    stored = _guarded("scan.intraday.hold_row", lambda: (repo or intraday_holds_repo()).insert(row))
    return bool(stored)


def gate_plan(plan, ctx: ig.IntradayContext | None, *, sector: str | None,
              repo=None) -> ig.Decision:
    """Decide, stamp and record one attached plan; ctx None (off) -> PASS, nothing touched."""
    decision = ig.decide_for(plan, ctx)
    if ctx is None:
        return decision
    ig.stamp_plan(plan, ctx, decision)
    _record(plan, ctx, decision, sector, repo)
    return decision


def record_verdict(verdict, ctx: ig.IntradayContext | None, *, sector_of: Mapping) -> bool:
    """The DB half of a qualify verdict qualify.py already decided and stamped."""
    item = getattr(verdict, "item", None)
    decision = getattr(item, "intraday_decision", None)
    plan = getattr(item, "plan_v2", None)
    if ctx is None or decision is None or plan is None:
        return False
    if getattr(verdict, "stage", STAGE) != STAGE:      # Accepted has no stage
        return False
    return _record(plan, ctx, decision, (sector_of or {}).get(plan.ticker), None)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python scripts/dev/testrun.py file tests/scanning/test_intraday_scan.py`
Expected: PASS (V259-10 and V259-10b tests).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (`_prior_holds` and `record_verdict` are the largest, about 5).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/intraday_scan.py tests/scanning/test_intraday_scan.py
git commit -m "feat(v259): intraday_scan hold lineage -- prior holds, gate_plan, record_verdict"
```

