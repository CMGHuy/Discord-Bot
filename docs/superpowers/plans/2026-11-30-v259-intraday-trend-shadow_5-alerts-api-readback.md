# v259 Plan A, part 5: alert lines, admin endpoint, shadow readback

**Spec:** [2026-11-30-v259-intraday-market-trend-gate-design.md](../specs/2026-11-30-v259-intraday-market-trend-gate-design.md)
**Index:** [2026-11-30-v259-intraday-trend-shadow_0-index.md](2026-11-30-v259-intraday-trend-shadow_0-index.md) -- Global Constraints, Contracts and Parallelisation apply to every task here.

This part turns what parts 1-4 record into things the partner reads. V259-16 adds the intraday line (and, after a hold, the "held back" line) to every alert builder, reading only the plan's own `entry_context["intraday_trend"]` stamp. V259-17 serves `GET /api/v1/market/intraday` (current state, today's flips, today's holds grouped per setup) for the Angular part 6. V259-18 is the live-book shadow readback (spec § 4.4): would-hold counts and outcomes per direction, the share of alerts issued inside the gated window, and the vendor agreement verdict. None of the three changes what the scan decides.

Facts the three tasks rely on (from parts 2, 2b, 3 and 4):

- The posted plan carries `entry_context["intraday_trend"]` on every alert path (confluence, SHORT, strategy) whenever the mode is not `off`; requote rebuilds are re-stamped. The stamp is `{"state", "since" (naive New York ISO or None), "would_hold", "vwap", "ema_fast", "ema_slow"}`, plus `first_held_at`, `first_entry`, `first_stop`, `released_at` only on the first PASS after a mode-`on` hold. With no trend (fetch failed) the state is `"UNKNOWN"`. Numbers are plain floats; NaN is None.
- `intraday_text.alert_line(stamp)` and `intraday_text.held_line(stamp, *, direction=None)` (V259-9). The stamp has no direction, so `held_line` is always called with `direction=plan.direction`.
- Repository rows read back carry an extra `"doc"` key. Hold rows of one scan pass share `held_at`; a setup held on five passes writes five rows. `released` rows sit in `intraday_trend_holds` too and mean "came free", not "was sent". Rows may come from `!check` manual checks. A SHORT-lane hold may have `sector` None.
- The flip notice's mode is the effective mode per direction; nothing here assumes the notice mode equals `INTRADAY_TREND_MODE`.

# Phase 5: surfaces

### Task V259-16: Alert embed intraday lines

**Model:** sonnet — four builders gain one branch-free call each, on the v239 `regime_fields` pattern; the care is keeping `build_embed` (E 33) no worse and every unstamped alert byte-identical

**Files:**
- Modify: `swingbot/core/scanning/alert_embeds.py` (imports; new `INTRADAY_FIELD`, `intraday_fields`, `_add_intraday_field` after `_add_regime_field` at :51-53; one line each in `build_strategy_alert_embed` :77, `build_strategy_simple_embed` :86-88, `build_embed` :246, `build_simple_alert` :420)
- Create: `tests/scanning/test_intraday_alert_lines.py` (suite `scanning`)

**Interfaces:**
- Consumes: `intraday_text.alert_line(stamp) -> str | None` and `intraday_text.held_line(stamp, *, direction=None) -> str | None` (V259-9, `swingbot/core/presentation/intraday_text.py`); `intraday_gate.STAMP_KEY == "intraday_trend"` (V259-6). Test builders `make_item`, `make_plan_v2`, `PERF_STATS_EMPTY` from `tests/scanning/test_embeds_v3.py` (exist).
- Produces (index ledger, final): `alert_embeds.intraday_fields(plan) -> list[tuple[str, str, bool]]` — `[("Intraday", value, False)]` when the plan's own stamp yields an alert line, else `[]`. `value` is the alert line, plus `"\n" + held_line` when the stamp carries a release. Also `alert_embeds.INTRADAY_FIELD = "Intraday"`.

Spec § 3: "When mode is not `off`, every alert carries one line: 'Intraday market: Up since 10:45 ET'. An alert issued after a hold of the same ticker+direction+strategy that session adds 'held back 11:20–14:35 while the market trend was down · first qualified at 142.10 · expiry counts from now'." Both lines come from the plan's own stamp, never today's live state (Global Constraints), so an old plan keeps the reading it was issued under and a plan without the stamp (mode `off`, or a record from before v259) renders exactly as before.

Placement mirrors the v239 `Trend` field and sits directly after it on each builder:

| Builder | Where the intraday line goes |
|---|---|
| `build_embed` (full confluence/SHORT alert) | one more `sections["plan"].extend(intraday_fields(plan_v2))` right after the `regime_fields` line; it becomes the last plan-table field |
| `build_simple_alert` (simple channel, v2 ticket and legacy mirror) | `_add_intraday_field(embed, plan_v2)` after `_add_regime_field` |
| `build_strategy_alert_embed` | `_add_intraday_field(embed, plan)` after `_add_regime_field` (after the ledger) |
| `build_strategy_simple_embed` | the field value joins the description after the regime line (this embed has no fields) |

Complexity: `build_embed` gains a plain call statement (no branch, no comprehension), so it stays E 33. `build_strategy_simple_embed` gains one generator expression (+1) on a function far under 15. `intraday_fields` itself has two conditionals.

The `direction` passed to `held_line` is the plan's own (`"bullish"` reads "while the market trend was down", `"bearish"` "... was up"), because the stamp does not say which way the trend ran (V259-9 contract note).

- [ ] **Step 1: Write the failing test**

Create `tests/scanning/test_intraday_alert_lines.py`:

```python
"""v259 V259-16: the intraday line (and the held-back line) on every alert builder.

Read from the plan's OWN entry_context["intraday_trend"] stamp; a plan without
it renders byte-identical to pre-v259 (spec § 3, Global Constraints)."""
import itertools
from types import SimpleNamespace

import pytest

from swingbot import config
from swingbot.core.presentation import ansi
from swingbot.core.scanning import alert_embeds, snapshots
from swingbot.core.scanning.alert_embeds import (INTRADAY_FIELD, REGIME_FIELD, build_embed,
                                                 build_simple_alert, build_strategy_alert_embed,
                                                 build_strategy_simple_embed, intraday_fields)
from tests.scanning.test_embeds_v3 import PERF_STATS_EMPTY, make_item, make_plan_v2

UP = {"state": "UP", "since": "2026-12-01T10:45:00", "would_hold": False,
      "vwap": 650.25, "ema_fast": 651.5, "ema_slow": 650.75}
DOWN_SHADOW = {**UP, "state": "DOWN", "since": "2026-12-01T11:15:00", "would_hold": True}
RELEASED = {**UP, "state": "NEUTRAL", "since": "2026-12-01T14:30:00",
            "first_held_at": "2026-12-01T16:20:00+00:00", "first_entry": 142.1,
            "first_stop": 139.5, "released_at": "2026-12-01T19:35:00+00:00"}
UNKNOWN = {"state": "UNKNOWN", "since": None, "would_hold": False, "vwap": None,
           "ema_fast": None, "ema_slow": None}
HELD_LONG = ("held back 11:20–14:35 while the market trend was down · first qualified at 142.10"
             " · expiry counts from now")
CASES = [  # (stamp, plan direction, the field's value)
    (UP, "bullish", "Intraday market: Up since 10:45 ET"),
    (DOWN_SHADOW, "bullish", "Intraday market: Down since 11:15 ET"),
    (UNKNOWN, "bearish", "Intraday market: No data"),
    (RELEASED, "bullish", f"Intraday market: Neutral since 14:30 ET\n{HELD_LONG}"),
    (RELEASED, "bearish", "Intraday market: Neutral since 14:30 ET\n"
                          + HELD_LONG.replace("was down", "was up")),
]
_paths = itertools.count()


def _v2(stamp=None, direction="bullish", regime=False):
    plan = make_plan_v2(direction=direction)
    plan.entry_context = {"atr_pct": 3.1}
    if regime:
        plan.entry_context.update(bear_regime="BEAR", regime_action="would_veto")
    if stamp is not None:
        plan.entry_context["intraday_trend"] = dict(stamp)
    return plan


def _strategy_plan(ctx=None, direction="bullish"):
    plan = SimpleNamespace(plan_id="0123456789ab", ticker="AAPL", strategy="Fibonacci",
                           direction=direction, horizon_key="4w", trigger_price=100.0,
                           stop_loss=94.0, tp1=110.0, tp2=None, badge="WEAK", ledger="weak",
                           confidence_level=4)
    if ctx is not None:
        plan.entry_context = ctx
    return plan


def _full(plan, monkeypatch, tmp_path):
    # a fresh snapshot file per build, so no "what changed" field appears
    monkeypatch.setattr(snapshots, "_SNAPSHOT_PATH", str(tmp_path / f"s{next(_paths)}.json"))
    return build_embed(make_item(plan_v2=plan), "why", PERF_STATS_EMPTY, None, None)


def _fields(embed):
    return [(f.name, f.value) for f in embed.fields]


def _bytes(embed):
    doc = embed.to_dict()
    doc.pop("timestamp", None)     # apply_chrome stamps the wall clock
    return doc


@pytest.mark.parametrize("stamp, direction, value", CASES)
def test_the_field_reads_the_plans_own_stamp(stamp, direction, value):
    assert intraday_fields(_v2(stamp, direction)) == [(INTRADAY_FIELD, value, False)]
    assert INTRADAY_FIELD == "Intraday"


@pytest.mark.parametrize("ctx", [None, {}, {"atr_pct": 3.1}, {"intraday_trend": None},
                                 {"intraday_trend": "UP"}, {"intraday_trend": {"state": "bogus"}},
                                 {"intraday_trend": {}}])
def test_no_field_without_a_readable_stamp(ctx):
    plan = make_plan_v2()
    plan.entry_context = ctx
    assert intraday_fields(plan) == []


@pytest.mark.parametrize("plan", [None, SimpleNamespace(), SimpleNamespace(entry_context="x")])
def test_no_field_for_an_absent_or_odd_plan(plan):
    assert intraday_fields(plan) == []


def test_a_held_line_without_a_readable_state_is_not_shown():
    assert intraday_fields(_v2({**RELEASED, "state": "bogus"})) == []


@pytest.mark.parametrize("stamp, direction, value", CASES)
def test_the_full_embed_puts_the_field_right_after_the_trend_line(
        monkeypatch, tmp_path, stamp, direction, value):
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "on")
    plain = _full(_v2(direction=direction, regime=True), monkeypatch, tmp_path)
    stamped = _full(_v2(stamp, direction, regime=True), monkeypatch, tmp_path)
    names = [name for name, _ in _fields(stamped)]
    assert names.index(INTRADAY_FIELD) == names.index(REGIME_FIELD) + 1
    assert [f for f in _fields(stamped) if f[0] != INTRADAY_FIELD] == _fields(plain)
    assert (INTRADAY_FIELD, value) in _fields(stamped)
    assert stamped.description == plain.description and stamped.footer.text == plain.footer.text


def test_a_short_alert_carries_the_field_too(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "on")
    embed = _full(_v2(DOWN_SHADOW, "bearish"), monkeypatch, tmp_path)
    assert (INTRADAY_FIELD, "Intraday market: Down since 11:15 ET") in _fields(embed)


@pytest.mark.parametrize("engine", ["on", "shadow"])          # the v2 ticket, the legacy mirror
@pytest.mark.parametrize("stamp, direction, value", CASES)
def test_the_simple_alert_ends_with_the_field_on_both_branches(
        monkeypatch, engine, stamp, direction, value):
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", engine)
    plain = build_simple_alert(make_item(plan_v2=_v2(direction=direction, regime=True)))
    stamped = build_simple_alert(make_item(plan_v2=_v2(stamp, direction, regime=True)))
    assert _fields(stamped) == [*_fields(plain), (INTRADAY_FIELD, value)]
    assert _fields(plain)[-1][0] == REGIME_FIELD
    assert stamped.description == plain.description


@pytest.mark.parametrize("stamp, direction, value", CASES)
def test_the_strategy_embed_puts_the_field_after_the_trend_line(stamp, direction, value):
    ctx = {"bear_regime": "BEAR", "regime_action": "would_veto", "intraday_trend": dict(stamp)}
    embed = build_strategy_alert_embed(_strategy_plan(ctx, direction))
    assert [name for name, _ in _fields(embed)][-3:] == ["Ledger", REGIME_FIELD, INTRADAY_FIELD]
    assert _fields(embed)[-1] == (INTRADAY_FIELD, value)


def test_the_strategy_embed_without_a_regime_line_ends_with_the_field():
    embed = build_strategy_alert_embed(_strategy_plan({"intraday_trend": dict(UP)}))
    assert [name for name, _ in _fields(embed)][-2:] == ["Ledger", INTRADAY_FIELD]


@pytest.mark.parametrize("stamp, direction, value", CASES)
def test_the_strategy_simple_embed_ends_its_description_with_the_lines(stamp, direction, value):
    plain = build_strategy_simple_embed(_strategy_plan(direction=direction))
    embed = build_strategy_simple_embed(_strategy_plan({"intraday_trend": dict(stamp)}, direction))
    assert embed.description == f"{plain.description}\n{value}"
    lines = value.splitlines()
    assert ansi._ESCAPE_RE.sub("", embed.description).splitlines()[-len(lines):] == lines
    assert not embed.fields


@pytest.mark.parametrize("engine", ["on", "shadow"])
@pytest.mark.parametrize("ctx", [None, {}, {"atr_pct": 3.1},
                                 {"bear_regime": "BEAR", "regime_action": "would_veto"}])
def test_without_a_stamp_every_builder_is_byte_identical_to_pre_v259(monkeypatch, tmp_path, engine, ctx):
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", engine)

    def build_all():
        v2 = make_plan_v2()
        if ctx is not None:
            v2.entry_context = dict(ctx)
        strategy = _strategy_plan(None if ctx is None else dict(ctx))
        return [_bytes(_full(v2, monkeypatch, tmp_path)), _bytes(build_simple_alert(make_item(plan_v2=v2))),
                _bytes(build_strategy_alert_embed(strategy)), _bytes(build_strategy_simple_embed(strategy))]

    now = build_all()
    monkeypatch.setattr(alert_embeds, "intraday_fields", lambda plan: [])     # the pre-v259 builders
    assert now == build_all()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/scanning/test_intraday_alert_lines.py`
Expected: FAIL — `ImportError: cannot import name 'INTRADAY_FIELD' from 'swingbot.core.scanning.alert_embeds'`.

- [ ] **Step 3: Add the field helpers**

In `swingbot/core/scanning/alert_embeds.py`, change the presentation import line (:12) to:

```python
from swingbot.core.presentation import intraday_text, kinds, regime_text
```

and add below the existing `from swingbot.core.presentation.short_notice import ...` line:

```python
from swingbot.core.scanning.intraday_gate import STAMP_KEY as INTRADAY_STAMP_KEY
```

(`intraday_gate` imports only `intraday_trend` and the standard library, so this adds no import cycle.)

Insert directly after `_add_regime_field` (after line 53):

```python
#: v259: the alert's intraday line, read from the plan's own stamp (spec § 3).
INTRADAY_FIELD = "Intraday"


def intraday_fields(plan) -> list:
    """``[("Intraday", value, False)]`` from the plan's OWN intraday stamp, else [].

    The value is "Intraday market: Up since 10:45 ET", plus a second line
    "held back 11:20–14:35 while the market trend was down · first qualified at
    142.10 · expiry counts from now" when the stamp carries a release. Never
    today's state; a plan without the stamp (INTRADAY_TREND_MODE off, or a
    record from before v259) gets nothing, so every builder renders as before."""
    ctx = getattr(plan, "entry_context", None)
    stamp = ctx.get(INTRADAY_STAMP_KEY) if isinstance(ctx, Mapping) else None
    line = intraday_text.alert_line(stamp)
    if line is None:
        return []
    held = intraday_text.held_line(stamp, direction=getattr(plan, "direction", None))
    return [(INTRADAY_FIELD, f"{line}\n{held}" if held else line, False)]


def _add_intraday_field(embed, plan) -> None:
    for name, value, inline in intraday_fields(plan):
        embed.add_field(name=name, value=value, inline=inline)
```

- [ ] **Step 4: Wire the four builders**

`build_strategy_alert_embed` — replace

```python
    _add_regime_field(embed, plan)   # v239: after the ledger
    return embed
```

with

```python
    _add_regime_field(embed, plan)   # v239: after the ledger
    _add_intraday_field(embed, plan)   # v259: after the regime line
    return embed
```

`build_strategy_simple_embed` — replace

```python
    description = "\n".join([description, *market_on_open_lines(plan),
                             *(line for _, line, _ in regime_fields(plan))])
```

with

```python
    description = "\n".join([description, *market_on_open_lines(plan),
                             *(line for _, line, _ in regime_fields(plan)),
                             *(value for _, value, _ in intraday_fields(plan))])   # v259
```

`build_embed` — replace

```python
    sections["plan"].extend(regime_fields(plan_v2))   # v239: the last plan-table field
```

with

```python
    sections["plan"].extend(regime_fields(plan_v2))   # v239
    sections["plan"].extend(intraday_fields(plan_v2))   # v259: the last plan-table field
```

`build_simple_alert` — replace

```python
    _add_regime_field(embed, plan_v2)   # v239: both branches
    return embed
```

with

```python
    _add_regime_field(embed, plan_v2)   # v239: both branches
    _add_intraday_field(embed, plan_v2)   # v259: both branches, after the regime line
    return embed
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_intraday_alert_lines.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/regime/test_regime_embeds.py`
Expected: PASS (the v239 pins are untouched: an unstamped plan gains no field).

Run: `python scripts/dev/testrun.py file tests/scanning/test_embeds_v3.py`
Expected: PASS.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0; `build_embed` is not reported as worse than its E 33 baseline.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/alert_embeds.py tests/scanning/test_intraday_alert_lines.py
git commit -m "feat(v259): intraday line and held-back line on every alert builder, read from the plan's own stamp"
```

### Task V259-17: Intraday payload: derived state, flips, holds per setup

**Model:** sonnet — one read-only payload builder on the v239 `market_regime.py` pattern; the care is the derived state and the per-setup grouping of hold rows

V259-17 passed the 20 KB cap and is split: this task builds `intraday_payload` in the new endpoint module and pins it against fake repositories; **V259-17b** (next) adds the route, registers the module and its access row, and pins the HTTP surface.

**Files:**
- Create: `swingbot/admin/api_v1/intraday_trend.py`
- Create: `tests/admin/test_api_v1_intraday_trend.py` (suite `admin`)

**Interfaces:**
- Consumes: `intraday_trend.session_hours(day) -> SessionHours | None` with naive New York `open`/`close` (13:00 on an early close) (V259-1); `session.is_early_close(d)` and `session.US_MARKET_TZ` (`swingbot/core/market/session.py:215`, `:12`, exist); `intraday_scan.intraday_mode() -> str` (`"off"|"shadow"|"on"`, unknown -> `"off"`) (V259-10); the `intraday_trend` repositories (V259-8, V259-8b): `intraday_flips_repo().flips_on(day, *, conn=None)` ordered by `flipped_at`, `intraday_holds_repo().holds_on(day, *, conn=None)` ordered by `held_at`, then ticker, direction, strategy, horizon. Rows carry the column names plus `"doc"`; dates are `date`, instants aware `datetime`. From `swingbot.admin.api_v1`: `iso` (exists); `swallowed` from `swingbot.core.infra.swallowed` (exists).
- Produces (index Contracts, final): `intraday_payload(now: datetime | None = None, *, flips_repo=None, holds_repo=None) -> dict` and the module-private `_utc_now()` (V259-17b's HTTP test pins the clock through it). The body:

```json
{"mode": "off|shadow|on",
 "session": {"date": "YYYY-MM-DD", "open": "<iso>", "close": "<iso>", "early_close": false},
 "state": {"state": "UP|DOWN|NEUTRAL|OFF_HOURS", "since": "<iso>|null"},
 "flips": [{"flipped_at": "<iso>", "from_state": "", "to_state": "", "spy_close": 0.0,
            "vwap": null, "ema_fast": 0.0, "ema_slow": 0.0}],
 "holds": [{"ticker": "", "direction": "bullish|bearish", "strategy": "", "horizon": "",
            "sector": null, "mode": "shadow|on", "reason": "intraday_trend_down|intraday_trend_up",
            "first_held_at": "<iso>", "last_held_at": "<iso>", "first_entry": 0.0, "first_stop": 0.0,
            "released_at": null, "released_entry": null}]}
```

Rules (index Contracts):

- **Off** (or an unknown mode) answers `{"mode": "off", "session": null, "state": null, "flips": [], "holds": []}` and reads nothing.
- **Today** is the New York calendar date of `now` (default `_utc_now()`). Today's flips and holds are read even on a non-session day (a `!check` manual check can write rows any time); `session` is null when `session_hours(today)` is None.
- **State** is derived, never fetched (the admin process never pulls market data, as v239's endpoint): `OFF_HOURS` (since null) outside `[open, close)` or on a non-session day; else the `to_state` of today's last flip with `since` = its `flipped_at`; else `NEUTRAL` with `since` null.
- **Holds** are grouped per `(ticker, direction, strategy, horizon)` over the non-`released` rows: first and last hold row (`first_held_at`, `last_held_at`), the first row's `entry`/`stop`, the first row's `reason`, the **last** row's `mode` (the current switch if it changed mid-session), the first non-null `sector` (a SHORT-lane hold may have none), and the earliest `released` row of that key at or after the first hold (`released_at`, `released_entry`; both null when none). A `released` row means the setup came free, not that an alert was sent. A `released` row with no hold of its key is not listed. Groups keep the order of their first hold. Several setups held on one pass share one `held_at`; a setup held on five passes writes five rows and is one group.
- An unreadable store answers the empty shape with the live mode (`swallowed` tag `ops.admin.intraday_trend.read`), never a partial body.
- `iso()` turns every instant into UTC ISO with offset; the session's naive New York open/close are made aware with `US_MARKET_TZ` first. Numbers are plain floats or null; `doc` never reaches the wire.

The module is imported by tests only after `admin_app` has loaded (the circular-import note in `api_v1/__init__.py`), exactly as `tests/admin/test_api_v1_market_regime.py` does; it needs no route to be tested here.

- [ ] **Step 1: Write the failing test**

Create `tests/admin/test_api_v1_intraday_trend.py`:

```python
"""v259 V259-17: GET /api/v1/market/intraday -- derived state, today's flips, today's holds."""
from datetime import date, datetime, timezone

import pytest

from swingbot import config
from swingbot.admin.api_v1 import iso

D = date(2026, 12, 1)                                          # a Tuesday, EST (UTC-5)
NOW = datetime(2026, 12, 1, 19, 40, tzinfo=timezone.utc)       # 14:40 ET, in session
EMPTY_OFF = {"mode": "off", "session": None, "state": None, "flips": [], "holds": []}
SESSION = {"date": "2026-12-01", "open": "2026-12-01T14:30:00+00:00",
           "close": "2026-12-01T21:00:00+00:00", "early_close": False}


def _utc(hour, minute=0, day=D):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=timezone.utc)


def _flip(hour, minute, from_state, to_state, vwap=650.25):
    at = _utc(hour, minute)
    return {"session_date": D, "flipped_at": at, "from_state": from_state, "to_state": to_state,
            "spy_close": 651.0, "vwap": vwap, "ema_fast": 651.5, "ema_slow": 650.75,
            "computed_at": at, "doc": {}}


FLIPS = [_flip(15, 30, "NEUTRAL", "UP"), _flip(16, 15, "UP", "DOWN", vwap=None),
         _flip(19, 30, "DOWN", "UP")]


def _hold(hour, minute, ticker="AAPL", reason="intraday_trend_down", entry=142.10, stop=139.5,
          **over):
    at = _utc(hour, minute)
    row = {"session_date": D, "held_at": at, "ticker": ticker, "direction": "bullish",
           "strategy": "Confluence", "horizon": "4w", "reason": reason, "mode": "on",
           "sector": "Technology", "entry": entry, "stop": stop, "computed_at": at,
           "doc": {"_probe": "x"}}
    row.update(over)
    return row


class _Repo:
    def __init__(self, rows=(), fail=False):
        self.rows, self.fail, self.calls = list(rows), fail, []

    def _read(self, day):
        self.calls.append(day)
        if self.fail:
            raise RuntimeError("db down")
        return list(self.rows)

    def flips_on(self, day, *, conn=None):
        return self._read(day)

    def holds_on(self, day, *, conn=None):
        return self._read(day)


@pytest.fixture
def shadow(monkeypatch):
    monkeypatch.setattr(config, "INTRADAY_TREND_MODE", "shadow")


@pytest.fixture(autouse=True)
def _app_loaded(admin_app):
    """app.py's body runs first, so register() imports the endpoint module whole."""
    yield


def _api():
    # endpoint modules load after app.py's body (circular-import note in api_v1/__init__.py)
    from swingbot.admin.api_v1 import intraday_trend
    return intraday_trend


def _payload(flips=(), holds=(), now=NOW):
    return _api().intraday_payload(now=now, flips_repo=_Repo(flips), holds_repo=_Repo(holds))


@pytest.mark.parametrize("mode", ["off", "bogus", ""])
def test_off_or_an_unknown_mode_sends_the_empty_shape_and_reads_nothing(monkeypatch, mode):
    monkeypatch.setattr(config, "INTRADAY_TREND_MODE", mode)
    flips, holds = _Repo(FLIPS), _Repo([_hold(16, 20)])
    assert _api().intraday_payload(now=NOW, flips_repo=flips, holds_repo=holds) == EMPTY_OFF
    assert flips.calls == [] and holds.calls == []


@pytest.mark.parametrize("mode", ["shadow", "on"])
def test_the_mode_is_reported(monkeypatch, mode):
    monkeypatch.setattr(config, "INTRADAY_TREND_MODE", mode)
    assert _payload()["mode"] == mode


def test_an_empty_session_is_neutral_with_no_flips_and_no_holds(shadow):
    assert _payload() == {"mode": "shadow", "session": SESSION,
                          "state": {"state": "NEUTRAL", "since": None}, "flips": [], "holds": []}


def test_today_is_the_new_york_date_of_now(shadow):
    flips, holds = _Repo(), _Repo()
    late = datetime(2026, 12, 2, 3, 0, tzinfo=timezone.utc)        # 22:00 ET on 12-01
    _api().intraday_payload(now=late, flips_repo=flips, holds_repo=holds)
    assert flips.calls == [D] and holds.calls == [D]


def test_the_state_is_the_last_flip_and_flips_are_wired_in_order(shadow):
    body = _payload(FLIPS)
    assert body["state"] == {"state": "UP", "since": "2026-12-01T19:30:00+00:00"}
    assert [(f["from_state"], f["to_state"]) for f in body["flips"]] == [
        ("NEUTRAL", "UP"), ("UP", "DOWN"), ("DOWN", "UP")]
    assert body["flips"][1] == {"flipped_at": iso(_utc(16, 15)), "from_state": "UP",
                                "to_state": "DOWN", "spy_close": 651.0, "vwap": None,
                                "ema_fast": 651.5, "ema_slow": 650.75}


@pytest.mark.parametrize("now", [datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc),   # 09:00 ET
                                 datetime(2026, 12, 1, 21, 0, tzinfo=timezone.utc),   # 16:00 ET close
                                 datetime(2026, 12, 1, 23, 0, tzinfo=timezone.utc)])  # 18:00 ET
def test_outside_the_session_the_state_is_off_hours_even_with_flips(shadow, now):
    body = _payload(FLIPS, now=now)
    assert body["state"] == {"state": "OFF_HOURS", "since": None}
    assert body["session"] == SESSION and len(body["flips"]) == 3


def test_an_early_close_ends_at_13_00_et(shadow):
    now = datetime(2026, 11, 27, 18, 30, tzinfo=timezone.utc)      # day after Thanksgiving, 13:30 ET
    body = _payload(now=now)
    assert body["session"] == {"date": "2026-11-27", "open": "2026-11-27T14:30:00+00:00",
                               "close": "2026-11-27T18:00:00+00:00", "early_close": True}
    assert body["state"] == {"state": "OFF_HOURS", "since": None}


def test_a_non_session_day_has_no_session_and_is_off_hours(shadow):
    saturday = datetime(2026, 12, 5, 16, 0, tzinfo=timezone.utc)
    body = _payload(now=saturday)
    assert (body["session"], body["state"]) == (None, {"state": "OFF_HOURS", "since": None})


def test_holds_are_grouped_per_setup_with_the_first_release_after_the_first_hold(shadow):
    rows = [_hold(16, 20), _hold(16, 20, ticker="MSFT", direction="bearish",
                                 reason="intraday_trend_up", mode="shadow", sector=None,
                                 entry=410.0, stop=418.0),
            _hold(16, 35, entry=142.5, stop=139.9), _hold(19, 0, entry=142.8, stop=140.0),
            _hold(19, 35, reason="released", entry=143.2, stop=140.1),
            _hold(19, 50, reason="released", entry=144.0, stop=141.0)]
    holds = _payload(holds=rows)["holds"]
    assert [h["ticker"] for h in holds] == ["AAPL", "MSFT"]
    assert holds[0] == {"ticker": "AAPL", "direction": "bullish", "strategy": "Confluence",
                        "horizon": "4w", "sector": "Technology", "mode": "on",
                        "reason": "intraday_trend_down", "first_held_at": iso(_utc(16, 20)),
                        "last_held_at": iso(_utc(19, 0)), "first_entry": 142.1,
                        "first_stop": 139.5, "released_at": iso(_utc(19, 35)),
                        "released_entry": 143.2}
    assert holds[1]["sector"] is None and holds[1]["mode"] == "shadow"
    assert (holds[1]["released_at"], holds[1]["released_entry"]) == (None, None)
    assert holds[1]["first_held_at"] == holds[1]["last_held_at"] == iso(_utc(16, 20))


def test_strategy_and_horizon_split_groups(shadow):
    rows = [_hold(16, 20), _hold(16, 20, strategy="RSI"), _hold(16, 20, horizon="2w")]
    holds = _payload(holds=rows)["holds"]
    assert [(h["strategy"], h["horizon"]) for h in holds] == [
        ("Confluence", "4w"), ("RSI", "4w"), ("Confluence", "2w")]


def test_a_release_before_the_first_hold_or_without_a_hold_is_not_used(shadow):
    rows = [_hold(15, 0, reason="released", entry=1.0), _hold(16, 0),
            _hold(17, 0, ticker="NVDA", reason="released")]
    holds = _payload(holds=rows)["holds"]
    assert [h["ticker"] for h in holds] == ["AAPL"]
    assert holds[0]["released_at"] is None


def test_the_last_rows_mode_wins_and_a_later_sector_fills_a_missing_one(shadow):
    rows = [_hold(16, 0, mode="shadow", sector=None), _hold(17, 0, mode="on")]
    hold = _payload(holds=rows)["holds"][0]
    assert (hold["mode"], hold["sector"]) == ("on", "Technology")


def test_no_doc_reaches_the_wire(shadow):
    body = _payload(FLIPS, [_hold(16, 20)])
    assert all("doc" not in row for row in (*body["flips"], *body["holds"]))


@pytest.mark.parametrize("broken", ["flips", "holds"])
def test_an_unreadable_store_sends_the_empty_shape_with_the_mode(shadow, broken):
    flips = _Repo(FLIPS, fail=broken == "flips")
    holds = _Repo([_hold(16, 20)], fail=broken == "holds")
    body = _api().intraday_payload(now=NOW, flips_repo=flips, holds_repo=holds)
    assert body == {"mode": "shadow", "session": None, "state": None, "flips": [], "holds": []}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_intraday_trend.py`
Expected: FAIL — `ImportError: cannot import name 'intraday_trend' from 'swingbot.admin.api_v1'`.

- [ ] **Step 3: Write the payload module**

Create `swingbot/admin/api_v1/intraday_trend.py`:

```python
"""v259: GET /market/intraday -- the intraday trend's derived state, today's flips and
today's holds grouped per setup (spec § 3). Read-only: the admin process never fetches
market data or runs the reader; the state is derived from today's stored flips. Core
imports live inside the functions (the circular-import note in api_v1/__init__.py).
"""
from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone

from . import iso

log = logging.getLogger(__name__)

RELEASED = "released"
OFF_HOURS, NEUTRAL = "OFF_HOURS", "NEUTRAL"
_FLIP_NUMBERS = ("spy_close", "vwap", "ema_fast", "ema_slow")


def _empty(mode: str) -> dict:
    return {"mode": mode, "session": None, "state": None, "flips": [], "holds": []}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _number(value) -> float | None:
    return None if value is None else float(value)


def _aware(naive_ny: datetime) -> datetime:
    from swingbot.core.market.session import US_MARKET_TZ
    return naive_ny.replace(tzinfo=US_MARKET_TZ)


def _session_wire(hours) -> dict | None:
    from swingbot.core.market import session
    if hours is None:
        return None
    return {"date": hours.day.isoformat(), "open": iso(_aware(hours.open)),
            "close": iso(_aware(hours.close)), "early_close": session.is_early_close(hours.day)}


def _state(hours, now_et: datetime, flips: Sequence[Mapping]) -> dict:
    """OFF_HOURS outside the session, else today's last flip, else NEUTRAL."""
    if hours is None or not hours.open <= now_et < hours.close:
        return {"state": OFF_HOURS, "since": None}
    if flips:
        return {"state": flips[-1]["to_state"], "since": iso(flips[-1]["flipped_at"])}
    return {"state": NEUTRAL, "since": None}


def _flip_wire(row: Mapping) -> dict:
    return {"flipped_at": iso(row["flipped_at"]), "from_state": row["from_state"],
            "to_state": row["to_state"], **{name: _number(row.get(name)) for name in _FLIP_NUMBERS}}


def _key(row: Mapping) -> tuple:
    return (row["ticker"], row["direction"], row["strategy"], row["horizon"])


def _by_key(rows: Sequence[Mapping], *, released: bool) -> dict[tuple, list]:
    """Hold rows (or release rows) per setup, in read order (held_at first)."""
    groups: dict[tuple, list] = {}
    for row in rows:
        if (row["reason"] == RELEASED) == released:
            groups.setdefault(_key(row), []).append(row)
    return groups


def _hold_wire(held: list, releases: Sequence[Mapping]) -> dict:
    first, last = held[0], held[-1]
    release = next((row for row in releases if row["held_at"] >= first["held_at"]), None)
    return {"ticker": first["ticker"], "direction": first["direction"],
            "strategy": first["strategy"], "horizon": first["horizon"],
            "sector": next((row["sector"] for row in held if row.get("sector")), None),
            "mode": last["mode"], "reason": first["reason"],
            "first_held_at": iso(first["held_at"]), "last_held_at": iso(last["held_at"]),
            "first_entry": _number(first["entry"]), "first_stop": _number(first["stop"]),
            "released_at": None if release is None else iso(release["held_at"]),
            "released_entry": None if release is None else _number(release["entry"])}


def _holds(rows: Sequence[Mapping]) -> list[dict]:
    releases = _by_key(rows, released=True)
    return [_hold_wire(held, releases.get(key, ()))
            for key, held in _by_key(rows, released=False).items()]


def intraday_payload(now: datetime | None = None, *, flips_repo=None, holds_repo=None) -> dict:
    """The /market/intraday body. `off` (or an unknown mode) reads nothing; an
    unreadable store answers the empty shape, never a partial one."""
    from swingbot.core.db.repositories import intraday_trend as intraday_repo
    from swingbot.core.infra.swallowed import swallowed
    from swingbot.core.market.intraday_trend import session_hours
    from swingbot.core.market.session import US_MARKET_TZ
    from swingbot.core.scanning.intraday_scan import intraday_mode

    mode = intraday_mode()
    if mode == "off":
        return _empty("off")
    now_et = (now or _utc_now()).astimezone(US_MARKET_TZ).replace(tzinfo=None)
    today = now_et.date()
    try:
        flips = list((flips_repo or intraday_repo.intraday_flips_repo()).flips_on(today))
        holds = list((holds_repo or intraday_repo.intraday_holds_repo()).holds_on(today))
    except Exception as exc:
        swallowed(log, "ops.admin.intraday_trend.read", exc,
                  "intraday: store unreadable: %s", exc)
        return _empty(mode)
    hours = session_hours(today)
    return {"mode": mode, "session": _session_wire(hours), "state": _state(hours, now_et, flips),
            "flips": [_flip_wire(row) for row in flips], "holds": _holds(holds)}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_intraday_trend.py`
Expected: PASS (the module imports even though nothing registers it yet: the test imports it directly after `admin_app`).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (every new function A/B-rank).

- [ ] **Step 5: Commit**

```bash
git add swingbot/admin/api_v1/intraday_trend.py tests/admin/test_api_v1_intraday_trend.py
git commit -m "feat(v259): intraday payload -- derived state, today's flips, holds grouped per setup"
```

### Task V259-17b: Route `GET /market/intraday`, registration and access row

**Model:** sonnet — a route decorator, one import-list entry and one access row, pinned by HTTP tests; the care is the access contract (a served rule without its row fails `test_access_contract.py`)

**Files:**
- Modify: `swingbot/admin/api_v1/intraday_trend.py` (created by V259-17; add the route)
- Modify: `swingbot/admin/api_v1/__init__.py` (the endpoint import list inside `register()`, lines 212-215)
- Modify: `tests/admin/access_expectations.py` (`_VIEWER_GET`: one new row)
- Modify: `tests/admin/test_api_v1_intraday_trend.py` (created by V259-17; append)

**Interfaces:**
- Consumes: `intraday_payload(now=None, *, flips_repo=None, holds_repo=None)` and `_utc_now()` (V259-17); `intraday_trend.intraday_flips_repo()` / `intraday_holds_repo()` (V259-8, V259-8b); `api_v1` from `swingbot.admin.api_v1` and `require_auth` from `swingbot.admin.api_v1.auth` (exist); test helpers `NULLABLE_NUMBER`, `NULLABLE_STR`, `assert_error`, `assert_shape` from `tests/admin/api_v1_contract.py` (exist); the fixtures `client`, `auth`, `admin_app` (exist, used the same way by `tests/admin/test_api_v1_market_regime.py`).
- Produces (index Contracts, final): `GET /api/v1/market/intraday`, auth required, viewer-readable. Part 6 (V259-19) calls it as `marketIntraday()`.

`swingbot/admin/api_v1/__init__.py` changed since the brief (V250-6: `ApiError` may carry headers); the import list inside `register()` at :212-215 is still the place. Re-read those lines before editing.

A viewer may read the endpoint: like `/market/regime` it reads stored market state and never changes the book. `tests/admin/access_expectations.py` says "Adding a route means adding its row here: decide, don't default"; the decision is `viewer`. `swingbot/admin/access.py` needs no change (`/market/...` is not an admin-only prefix).

- [ ] **Step 1: Write the failing test**

Append to `tests/admin/test_api_v1_intraday_trend.py`, and add the two imports to its import block:

```python
from swingbot.core.db.repositories import intraday_trend as intraday_repo
from tests.admin.api_v1_contract import NULLABLE_NUMBER, NULLABLE_STR, assert_error, assert_shape
```

```python
URL = "/api/v1/market/intraday"
FLIP_WIRE = {"flipped_at": str, "from_state": str, "to_state": str, "spy_close": (int, float),
             "vwap": NULLABLE_NUMBER, "ema_fast": (int, float), "ema_slow": (int, float)}
HOLD_WIRE = {"ticker": str, "direction": str, "strategy": str, "horizon": str,
             "sector": NULLABLE_STR, "mode": str, "reason": str, "first_held_at": str,
             "last_held_at": str, "first_entry": (int, float), "first_stop": (int, float),
             "released_at": NULLABLE_STR, "released_entry": NULLABLE_NUMBER}


def test_the_endpoint_requires_auth(client):
    assert_error(client.get(URL), "auth", 401)


def test_the_endpoint_shape(client, auth, shadow, monkeypatch):
    monkeypatch.setattr(intraday_repo, "intraday_flips_repo", lambda: _Repo(FLIPS))
    monkeypatch.setattr(intraday_repo, "intraday_holds_repo",
                        lambda: _Repo([_hold(16, 20), _hold(19, 35, reason="released")]))
    monkeypatch.setattr(_api(), "_utc_now", lambda: NOW)
    response = client.get(URL, headers=auth)
    assert response.status_code == 200
    body = response.get_json()
    assert_shape(body, {"mode": str, "session": dict, "state": dict, "flips": list, "holds": list})
    assert_shape(body["session"], {"date": str, "open": str, "close": str, "early_close": bool},
                 where="session")
    assert_shape(body["state"], {"state": str, "since": NULLABLE_STR}, where="state")
    assert len(body["flips"]) == 3 and len(body["holds"]) == 1
    for flip in body["flips"]:
        assert_shape(flip, FLIP_WIRE, where="flip")
    for hold in body["holds"]:
        assert_shape(hold, HOLD_WIRE, where="hold")
    assert body["holds"][0]["released_at"] == iso(_utc(19, 35))


def test_the_endpoint_under_off_reads_nothing(client, auth, monkeypatch):
    monkeypatch.setattr(config, "INTRADAY_TREND_MODE", "off")
    monkeypatch.setattr(intraday_repo, "intraday_flips_repo", lambda: pytest.fail("off read flips"))
    monkeypatch.setattr(intraday_repo, "intraday_holds_repo", lambda: pytest.fail("off read holds"))
    assert client.get(URL, headers=auth).get_json() == EMPTY_OFF


def test_a_store_failure_over_http_is_the_empty_shape(client, auth, shadow, monkeypatch):
    monkeypatch.setattr(intraday_repo, "intraday_flips_repo", lambda: _Repo(fail=True))
    monkeypatch.setattr(intraday_repo, "intraday_holds_repo", lambda: _Repo())
    response = client.get(URL, headers=auth)
    assert response.status_code == 200
    assert response.get_json() == {"mode": "shadow", "session": None, "state": None,
                                   "flips": [], "holds": []}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_intraday_trend.py`
Expected: FAIL — the new HTTP tests get 404 `not_found` (no route yet); `test_the_endpoint_requires_auth` fails on the code `not_found` instead of `auth`.

- [ ] **Step 3: Add the route**

In `swingbot/admin/api_v1/intraday_trend.py`, replace

```python
from . import iso
```

with

```python
from flask import jsonify

from . import api_v1, iso
from .auth import require_auth
```

(keep `from flask import jsonify` in the third-party group above `from . import ...`, as `market_regime.py` does), and append at the end of the module:

```python
@api_v1.route("/market/intraday", methods=["GET"])
@require_auth
def market_intraday_view():
    return jsonify(intraday_payload())
```

- [ ] **Step 4: Register the module and its access row**

In `swingbot/admin/api_v1/__init__.py`, inside `register()`, replace

```python
                   equity, feed_posts, guide, jobs, live, market, market_regime,
```

with

```python
                   equity, feed_posts, guide, intraday_trend, jobs, live, market, market_regime,
```

(the rest of the tuple is unchanged).

In `tests/admin/access_expectations.py`, `_VIEWER_GET`, replace

```python
    "/market/chart/<ticker>", "/market/regime", "/market/tape", "/market/updates",
```

with

```python
    "/market/chart/<ticker>", "/market/intraday", "/market/regime", "/market/tape",
    "/market/updates",
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_intraday_trend.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/admin/test_access_contract.py`
Expected: PASS (the new rule has its row, and `swingbot.admin.access` agrees it is viewer-readable).

Run: `python scripts/dev/testrun.py file tests/admin/test_viewer_route_matrix.py`
Expected: PASS (a viewer reads `/market/intraday`; under the conftest pin `INTRADAY_TREND_MODE="off"` it answers the empty shape without a store read).

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/api_v1/intraday_trend.py swingbot/admin/api_v1/__init__.py tests/admin/access_expectations.py tests/admin/test_api_v1_intraday_trend.py
git commit -m "feat(v259): GET /api/v1/market/intraday route, registration and viewer access row"
```

### Task V259-18: Shadow readback report: gated window and would-hold outcomes

**Model:** sonnet — a monitoring script on the v244 `regime_shadow_report.py` pattern; the care is that nothing it prints reads as licence

V259-18 passed the 20 KB cap and is split: this task writes the report over the stamps (window share, outcomes, coverage); **V259-18b** (next) adds the vendor agreement verdict and its `--agreement` flag.

**Files:**
- Create: `scripts/reports/intraday_trend_shadow_report.py`
- Create: `tests/regime/test_intraday_trend_shadow_report.py` (suite `market-signals`, which owns `tests/regime/`; never `tests/scripts/`, whose suite is near `max_tests`)

**Interfaces:**
- Consumes: `intraday_gate.STAMP_KEY == "intraday_trend"` (V259-6). Existing, unchanged: `closed_r_multiple(trade)` (`swingbot/core/tracking/performance.py:411`), `ledger.is_main(trade)` (`swingbot/core/tracking/ledger.py:28`), `analytics.scope.CLOSED_STATUSES == ("win", "loss", "closed")`, `TradeLog().get_trades(status=None, limit=None, ledger="main")`.
- Produces (used by V259-18b only; nothing in another part): `MIN_N = 30`, `SIDES`, `ROWS`, `NO_STAMPS`, `window(trades) -> list[dict]`, `summarise(trades) -> list[dict]`, `coverage(trades) -> dict`, `render(window_rows, rows, cover) -> str`, `main(argv) -> int`, private `_trades(path)`.

Spec § 4.4: "Live-book readback (monitoring, licenses nothing): Plan A ships a report over shadow stamps — would-hold count per direction, outcomes of would-hold trades vs the rest, share of alerts issued inside the gated window, vendor agreement — printed next to the replay result so the backtest claim carries its live-book gap."

What it reads and prints:

- **Trades:** main-ledger trade records (every status) from the trades table, or from `--trades FILE` (a JSON list) for tests and offline runs. A trade is **stamped** when its `entry_context["intraday_trend"]` is a mapping and its direction is `bullish`/`bearish`. Its group is `would_hold` when the stamp's `would_hold` is `True`, else `rest` (an `UNKNOWN` stamp is `rest`: it never held).
- **Gated window** (`window`): per side, stamped alerts, would-hold alerts and their share. Every status counts: an alert that never filled was still issued inside the window.
- **Outcomes** (`summarise`): per `(side, group)`, closed trades (`status` in `CLOSED_STATUSES`) with a realised R: N, win rate, ExpR, sum R; below `MIN_N` the row prints "too few" and no figure (pooled-numbers discipline, as v244).
- **Coverage:** records, stamped, closed stamped, closed stamped without an R. With no stamp at all it says so.
- The header says it is live monitoring, not a screen, and that no figure licenses a gate (the Plan B replay shot does).

In mode `on`, a held direction's alerts never post while held, so `would_hold` stamps come from shadow (or from the direction whose boolean is off); a released alert carries `first_held_at` but `would_hold` false and counts as `rest`. The report never reads `intraday_trend_holds`: hold rows are not alerts, and `!check` manual checks write them too.

Not in scope: `scripts/reports/market_day_report.py` `_stage_pairs` will show an "intraday_trend pass" figure with 0 ok rows once the funnel stage exists (V259-11). It is cosmetic and left alone; noted for close-out.

- [ ] **Step 1: Write the failing test**

Create `tests/regime/test_intraday_trend_shadow_report.py`:

```python
"""v259 V259-18: the intraday trend shadow readback -- live monitoring, never a screen."""
import json

import pytest

from scripts.reports import intraday_trend_shadow_report as itr

STAMP = {"state": "DOWN", "since": "2026-12-01T11:15:00", "would_hold": True,
         "vwap": 650.25, "ema_fast": 651.5, "ema_slow": 650.75}


def _trade(direction="bullish", would_hold=True, r=1.0, *, stamp=True, **extra):
    """A closed trade whose closed_r_multiple is exactly ``r`` (risk = 5)."""
    long = direction == "bullish"
    ctx = {"intraday_trend": {**STAMP, "would_hold": would_hold}} if stamp else {"atr_pct": 3.1}
    trade = {"direction": direction, "entry": 100.0, "stop_loss": 95.0 if long else 105.0,
             "exit_price": 100.0 + (5.0 * r if long else -5.0 * r),
             "status": "closed", "entry_context": ctx}
    trade.update(extra)
    return trade


def _row(rows, direction, group):
    return next(r for r in rows if (r["direction"], r["group"]) == (direction, group))


def _side(rows, direction):
    return next(r for r in rows if r["direction"] == direction)


def _text(trades):
    return itr.render(itr.window(trades), itr.summarise(trades), itr.coverage(trades))


def test_rows_and_floor_are_the_spec():
    assert itr.MIN_N == 30 and itr.SIDES == ("LONG", "SHORT")
    assert itr.ROWS == (("LONG", "would_hold"), ("LONG", "rest"),
                        ("SHORT", "would_hold"), ("SHORT", "rest"))


def test_the_window_counts_every_status_and_skips_unstamped():
    trades = ([_trade()] * 3 + [_trade(would_hold=False)] * 5 + [_trade(status="open")]
              + [_trade(stamp=False)] * 4 + [_trade("bearish", would_hold=False)] * 2
              + [_trade("sideways")])
    rows = itr.window(trades)
    assert _side(rows, "LONG") == {"direction": "LONG", "stamped": 9, "would_hold": 4,
                                   "share": round(4 / 9, 4)}
    assert _side(rows, "SHORT") == {"direction": "SHORT", "stamped": 2, "would_hold": 0,
                                    "share": 0.0}


def test_an_empty_window_has_no_share():
    assert itr.window([]) == [{"direction": side, "stamped": 0, "would_hold": 0, "share": None}
                              for side in itr.SIDES]


@pytest.mark.parametrize("ctx", [None, {}, {"intraday_trend": None}, {"intraday_trend": "DOWN"},
                                 "intraday_trend"])
def test_an_unreadable_stamp_is_not_stamped(ctx):
    trade = _trade()
    trade["entry_context"] = ctx
    assert all(row["stamped"] == 0 for row in itr.window([trade]))


def test_only_a_true_would_hold_is_a_would_hold():
    trade = _trade()
    trade["entry_context"]["intraday_trend"]["would_hold"] = "yes"
    assert _side(itr.window([trade]), "LONG")["would_hold"] == 0


def test_every_outcome_row_is_present_even_when_empty():
    rows = itr.summarise([])
    assert [(r["direction"], r["group"]) for r in rows] == list(itr.ROWS)
    assert all(r["n"] == 0 and r["too_few"] and r["sum_r"] == 0.0 for r in rows)


def test_outcomes_compare_would_hold_with_the_rest_on_closed_trades_only():
    trades = ([_trade(r=2.0)] * 10 + [_trade(r=-1.0)] * 20 + [_trade(r=5.0, status="open")] * 4
              + [_trade(would_hold=False, r=1.0)] * 30 + [_trade("bearish", True, 1.5)] * 2)
    rows = itr.summarise(trades)
    held = _row(rows, "LONG", "would_hold")
    assert (held["n"], held["win_rate"], held["expectancy_r"], held["sum_r"], held["too_few"]) == (
        30, 33.33, 0.0, 0.0, False)
    rest = _row(rows, "LONG", "rest")
    assert (rest["n"], rest["expectancy_r"], rest["win_rate"]) == (30, 1.0, 100.0)
    assert _row(rows, "SHORT", "would_hold")["n"] == 2


def test_every_closed_status_counts_and_an_unpriced_trade_does_not():
    trades = [_trade(status=s) for s in ("win", "loss", "closed")] + [_trade(exit_price=None)]
    assert _row(itr.summarise(trades), "LONG", "would_hold")["n"] == 3


def test_coverage():
    trades = [_trade(), _trade(status="open"), _trade(stamp=False), _trade(exit_price=None)]
    assert itr.coverage(trades) == {"records": 4, "stamped": 3, "closed_stamped": 2, "no_r": 1}


def test_below_thirty_prints_too_few_instead_of_stats():
    line = next(l for l in _text([_trade()] * 29).splitlines() if l.startswith("LONG  would_hold"))
    assert "too few" in line and "29" in line and "ExpR" not in line


def test_thirty_prints_the_stats():
    line = next(l for l in _text([_trade()] * 30).splitlines() if l.startswith("LONG  would_hold"))
    assert "too few" not in line and "ExpR +1.00R" in line and "WR 100.00%" in line


def test_render_says_it_is_not_a_screen_and_shows_the_window():
    text = _text([_trade()] * 3 + [_trade(would_hold=False)])
    assert "live monitoring, not a screen" in text and "licenses" in text
    assert "LONG  stamped 4 · would hold 3 (75.0%)" in text
    assert "SHORT stamped 0 · would hold 0" in text
    assert "records 4 · stamped 4 · closed stamped 4 · no R 0" in text


def test_no_stamps_yet_says_so():
    assert itr.NO_STAMPS in _text([_trade(stamp=False)] * 3)
    assert itr.NO_STAMPS not in _text([_trade()])


def test_main_reads_a_trades_file_and_keeps_the_main_ledger(tmp_path, capsys):
    trades = [_trade()] * 3 + [_trade(ledger="weak")] * 5 + [_trade(status="open")] * 2
    path = tmp_path / "trades.json"
    path.write_text(json.dumps(trades), encoding="utf-8")
    assert itr.main(["--trades", str(path)]) == 0
    assert "records 5 · stamped 5 · closed stamped 3" in capsys.readouterr().out


def test_main_on_an_empty_trades_file_exits_zero(tmp_path, capsys):
    path = tmp_path / "trades.json"
    path.write_text("[]", encoding="utf-8")
    assert itr.main(["--trades", str(path)]) == 0
    assert itr.NO_STAMPS in capsys.readouterr().out


def test_the_table_read_keeps_every_status_of_the_main_ledger(monkeypatch, capsys):
    from swingbot.core.tracking import performance
    seen = {}

    class FakeLog:
        def get_trades(self, **kwargs):
            seen.update(kwargs)
            return [_trade(status=s) for s in ("win", "loss", "closed", "open", "cancelled")]

    monkeypatch.setattr(performance, "TradeLog", FakeLog)
    assert itr.main([]) == 0
    assert seen == {"status": None, "limit": None, "ledger": "main"}
    assert "records 5 · stamped 5 · closed stamped 3" in capsys.readouterr().out
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/regime/test_intraday_trend_shadow_report.py`
Expected: FAIL — `ImportError: cannot import name 'intraday_trend_shadow_report' from 'scripts.reports'`.

- [ ] **Step 3: Write the script**

Create `scripts/reports/intraday_trend_shadow_report.py`:

```python
"""v259: the intraday trend shadow readback (spec § 4.4 Live-book readback).

    python scripts/reports/intraday_trend_shadow_report.py [--trades trades.json]

Reads main-ledger trades and their entry_context["intraday_trend"] stamp and
prints, per side: the share of alerts issued inside the gated window (stamp
would_hold true), and N, WR, ExpR and sum R of closed would-hold trades vs the
rest. Below MIN_N a row prints "too few". This is LIVE MONITORING, NOT A
SCREEN: no figure from it licenses a gate (the Plan B replay shot does;
pooled-numbers skill).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from swingbot.core.analytics.scope import CLOSED_STATUSES  # noqa: E402
from swingbot.core.scanning.intraday_gate import STAMP_KEY  # noqa: E402
from swingbot.core.tracking import ledger as _ledger  # noqa: E402
from swingbot.core.tracking.performance import closed_r_multiple  # noqa: E402

MIN_N = 30
SIDES = ("LONG", "SHORT")
ROWS = tuple((side, group) for side in SIDES for group in ("would_hold", "rest"))
_SIDE = {"bullish": "LONG", "bearish": "SHORT"}
NO_STAMPS = f"No stamped trades yet: no main-ledger trade carries entry_context.{STAMP_KEY}."


def _key(trade: Mapping) -> tuple[str, str] | None:
    ctx = trade.get("entry_context")
    stamp = ctx.get(STAMP_KEY) if isinstance(ctx, Mapping) else None
    side = _SIDE.get(trade.get("direction"))
    if side is None or not isinstance(stamp, Mapping):
        return None
    return side, "would_hold" if stamp.get("would_hold") is True else "rest"


def _closed(trade: Mapping) -> bool:
    return trade.get("status") in CLOSED_STATUSES


def window(trades: Iterable[Mapping]) -> list[dict]:
    """Per side: stamped alerts (any status), would-hold alerts, their share."""
    counts = {side: [0, 0] for side in SIDES}
    for trade in trades:
        key = _key(trade)
        if key is not None:
            counts[key[0]][0] += 1
            counts[key[0]][1] += key[1] == "would_hold"
    return [{"direction": side, "stamped": stamped, "would_hold": held,
             "share": round(held / stamped, 4) if stamped else None}
            for side, (stamped, held) in counts.items()]


def _stats(direction: str, group: str, rs: list[float]) -> dict:
    n = len(rs)
    return {"direction": direction, "group": group, "n": n,
            "win_rate": round(100.0 * sum(1 for r in rs if r > 0) / n, 2) if n else 0.0,
            "expectancy_r": round(sum(rs) / n, 4) if n else 0.0,
            "sum_r": round(sum(rs), 2), "too_few": n < MIN_N}


def summarise(trades: Iterable[Mapping]) -> list[dict]:
    """Closed would-hold trades vs the rest, per side."""
    buckets: dict[tuple[str, str], list[float]] = {key: [] for key in ROWS}
    for trade in trades:
        key = _key(trade) if _closed(trade) else None
        r = closed_r_multiple(dict(trade)) if key else None
        if r is not None:
            buckets[key].append(r)
    return [_stats(direction, group, buckets[(direction, group)]) for direction, group in ROWS]


def coverage(trades: Iterable[Mapping]) -> dict:
    trades = list(trades)
    stamped = [t for t in trades if _key(t)]
    closed = [t for t in stamped if _closed(t)]
    return {"records": len(trades), "stamped": len(stamped), "closed_stamped": len(closed),
            "no_r": sum(1 for t in closed if closed_r_multiple(dict(t)) is None)}


def _window_line(row: dict) -> str:
    share = "" if row["share"] is None else f" ({row['share']:.1%})"
    return f"{row['direction']:<6}stamped {row['stamped']} · would hold {row['would_hold']}{share}"


def _line(row: dict) -> str:
    head = f"{row['direction']:<6}{row['group']:<12}{row['n']:>5}"
    if row["too_few"]:
        return f"{head}  too few"
    return (f"{head}  WR {row['win_rate']:>6.2f}%  ExpR {row['expectancy_r']:+.2f}R"
            f"  sum {row['sum_r']:+.2f}R")


def _coverage_lines(cover: dict) -> list[str]:
    lines = [f"records {cover['records']} · stamped {cover['stamped']} · closed stamped "
             f"{cover['closed_stamped']} · no R {cover['no_r']}"]
    return lines + ([NO_STAMPS] if cover["stamped"] == 0 else [])


def render(window_rows: list[dict], rows: list[dict], cover: dict) -> str:
    lines = ["Intraday trend shadow report -- live monitoring, not a screen.",
             f"Rows below N = {MIN_N} show no figures. No figure here licenses a gate.", "",
             *_coverage_lines(cover), "",
             "Alerts inside the gated window (stamp would_hold):",
             *[_window_line(row) for row in window_rows], "",
             f"{'side':<6}{'group':<12}{'N':>5}", *[_line(row) for row in rows]]
    return "\n".join(lines) + "\n"


def _trades(path: str | None) -> list[dict]:
    """Main-ledger trade records of every status, from a JSON file when ``path`` is given."""
    if path:
        loaded = json.loads(Path(path).read_text(encoding="utf-8"))
        return [t for t in loaded if _ledger.is_main(t)]
    from swingbot.core.tracking.performance import TradeLog
    return list(TradeLog().get_trades(status=None, limit=None, ledger="main"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Intraday trend shadow report (monitoring only).")
    parser.add_argument("--trades", help="JSON list of trade dicts instead of the trades table")
    args = parser.parse_args(argv)
    trades = _trades(args.trades)
    sys.stdout.write(render(window(trades), summarise(trades), coverage(trades)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python scripts/dev/testrun.py file tests/regime/test_intraday_trend_shadow_report.py`
Expected: PASS.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (every new function under 15).

- [ ] **Step 5: Commit**

```bash
git add scripts/reports/intraday_trend_shadow_report.py tests/regime/test_intraday_trend_shadow_report.py
git commit -m "feat(v259): intraday trend shadow readback -- gated-window share and would-hold outcomes"
```

### Task V259-18b: Shadow readback: vendor agreement verdict

**Model:** sonnet — one reader for a known JSON file and one verdict line; the care is that an unmeasured or below-floor check never reads as evidence

**Files:**
- Modify: `scripts/reports/intraday_trend_shadow_report.py` (created by V259-18)
- Modify: `tests/regime/test_intraday_trend_shadow_report.py` (created by V259-18; append)

**Interfaces:**
- Consumes: from V259-18 in the same module: `render(window_rows, rows, cover)`, `main(argv)`, `window`, `summarise`, `coverage`, `_trades`, `MIN_N`, and the test file's `_trade`, `_text` helpers. The vendor agreement JSON written by `scripts/reports/intraday_vendor_agreement.py` (V259-4): exactly `{"sessions", "bars", "agreeing", "share", "floor", "passes", "computed_at"}`, with `share` null and `passes` false whenever Yahoo or `15min/SPY.csv` was missing (exit 2); `intraday_vendor_agreement.AGREEMENT_FLOOR = 0.95` (V259-4).
- Produces: `DEFAULT_AGREEMENT` (`<repo>/logs/v259-vendor-agreement.json`, where V259-4's production run writes it), `load_agreement(path) -> dict | None`, `agreement_line(doc) -> str`; `render` gains a keyword `agreement: Mapping | None = None` (V259-18's three-argument calls keep working); `main` gains `--agreement PATH` (default `DEFAULT_AGREEMENT`). Nothing in another part consumes these.

Spec § 1 Live input: "Shadow stamps count as monitoring evidence only once agreement is ≥ 95%; below that the gap is recorded and the shadow readback says so." The verdict, printed under the header:

| Agreement JSON | Line |
|---|---|
| no file, unreadable, or not a JSON object | "Vendor agreement: not measured (run … on the VM) -- shadow stamps are not monitoring evidence." |
| `share` null (an input was missing; `passes` false) | "Vendor agreement: unmeasured (an input was missing) -- shadow stamps are not monitoring evidence." |
| `passes` true and a numeric `share` | "Vendor agreement: 97.0% >= 95% over 45 sessions -- shadow stamps count as monitoring evidence." |
| otherwise | "Vendor agreement: 91.0% below the 95% floor over 45 sessions -- gap recorded; shadow stamps are not monitoring evidence." |

Only `passes is True` with a numeric share counts; a hand-edited `passes: true` with `share: null` stays unmeasured. The floor printed is the file's `floor`, else `AGREEMENT_FLOOR`.

- [ ] **Step 1: Write the failing test**

Append to `tests/regime/test_intraday_trend_shadow_report.py`:

```python
PASSING = {"sessions": 45, "bars": 1100, "agreeing": 1067, "share": 0.97, "floor": 0.95,
           "passes": True, "computed_at": "2026-12-01T22:00:00+00:00"}


def test_the_default_agreement_path_is_where_the_vendor_check_writes():
    assert itr.DEFAULT_AGREEMENT.parts[-2:] == ("logs", "v259-vendor-agreement.json")


@pytest.mark.parametrize("doc, words", [
    (None, "not measured"),
    ({**PASSING, "share": None, "passes": False, "sessions": 0}, "unmeasured"),
    ({**PASSING, "share": None, "passes": True}, "unmeasured"),
    ({**PASSING, "share": 0.91, "passes": False}, "91.0% below the 95% floor over 45 sessions"),
    ({**PASSING, "floor": None}, "97.0% >= 95% over 45 sessions"),
    (PASSING, "97.0% >= 95% over 45 sessions"),
])
def test_the_agreement_line(doc, words):
    line = itr.agreement_line(doc)
    assert line.startswith("Vendor agreement: ") and words in line
    counts = doc is not None and doc.get("passes") is True and doc.get("share") is not None
    assert ("count as monitoring evidence" in line) is counts
    assert ("not monitoring evidence" in line) is (not counts)


def test_load_agreement(tmp_path):
    path = tmp_path / "agreement.json"
    assert itr.load_agreement(path) is None
    path.write_text("{not json", encoding="utf-8")
    assert itr.load_agreement(path) is None
    path.write_text("[1, 2]", encoding="utf-8")
    assert itr.load_agreement(path) is None
    path.write_text(json.dumps(PASSING), encoding="utf-8")
    assert itr.load_agreement(path) == PASSING


def test_render_prints_the_verdict_under_the_header():
    trades = [_trade()]
    text = itr.render(itr.window(trades), itr.summarise(trades), itr.coverage(trades),
                      agreement=PASSING)
    lines = text.splitlines()
    assert lines[3].startswith("Vendor agreement: 97.0%")
    assert lines.index(lines[3]) < next(i for i, l in enumerate(lines) if l.startswith("records"))


def test_render_without_an_agreement_says_not_measured():
    assert "Vendor agreement: not measured" in _text([_trade()])


def test_main_reads_the_agreement_file(tmp_path, capsys):
    path, agreement = tmp_path / "trades.json", tmp_path / "agreement.json"
    path.write_text(json.dumps([_trade()]), encoding="utf-8")
    agreement.write_text(json.dumps(PASSING), encoding="utf-8")
    assert itr.main(["--trades", str(path), "--agreement", str(agreement)]) == 0
    assert "count as monitoring evidence" in capsys.readouterr().out


def test_main_with_an_unmeasured_agreement_says_so(tmp_path, capsys):
    path, agreement = tmp_path / "trades.json", tmp_path / "agreement.json"
    path.write_text("[]", encoding="utf-8")
    agreement.write_text(json.dumps({**PASSING, "share": None, "passes": False}), encoding="utf-8")
    assert itr.main(["--trades", str(path), "--agreement", str(agreement)]) == 0
    out = capsys.readouterr().out
    assert "unmeasured" in out and "count as monitoring evidence" not in out


def test_main_without_an_agreement_file_says_not_measured(tmp_path, capsys):
    path = tmp_path / "trades.json"
    path.write_text("[]", encoding="utf-8")
    assert itr.main(["--trades", str(path), "--agreement", str(tmp_path / "none.json")]) == 0
    assert "not measured" in capsys.readouterr().out
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/regime/test_intraday_trend_shadow_report.py`
Expected: FAIL — `AttributeError: module 'scripts.reports.intraday_trend_shadow_report' has no attribute 'DEFAULT_AGREEMENT'` (and `agreement_line`, `load_agreement`).

- [ ] **Step 3: Add the agreement reader and verdict**

In `scripts/reports/intraday_trend_shadow_report.py`:

1. In the module docstring, replace the usage line with

```python
    python scripts/reports/intraday_trend_shadow_report.py [--trades trades.json]
        [--agreement logs/v259-vendor-agreement.json]
```

and add before "This is LIVE MONITORING": "It also prints the Yahoo vs v162-store vendor agreement (scripts/reports/intraday_vendor_agreement.py): shadow stamps count as monitoring evidence only at share >= 95%."

2. Add to the imports, first in the `# noqa: E402` block:

```python
from scripts.reports.intraday_vendor_agreement import AGREEMENT_FLOOR  # noqa: E402
```

3. Below `NO_STAMPS = ...` add:

```python
DEFAULT_AGREEMENT = ROOT / "logs" / "v259-vendor-agreement.json"
_NOT_EVIDENCE = "shadow stamps are not monitoring evidence."
```

4. Above `_window_line` add:

```python
def load_agreement(path: Path | str) -> dict | None:
    """The vendor agreement JSON, or None when it is missing or unreadable."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def agreement_line(doc: Mapping | None) -> str:
    """One line: not measured / unmeasured / below the floor / counts as evidence."""
    if doc is None:
        return ("Vendor agreement: not measured (run scripts/reports/intraday_vendor_agreement.py"
                f" --json logs/v259-vendor-agreement.json on the VM) -- {_NOT_EVIDENCE}")
    share, floor = doc.get("share"), doc.get("floor") or AGREEMENT_FLOOR
    if share is None:
        return f"Vendor agreement: unmeasured (an input was missing) -- {_NOT_EVIDENCE}"
    sessions = doc.get("sessions", 0)
    if doc.get("passes") is True:
        return (f"Vendor agreement: {share:.1%} >= {floor:.0%} over {sessions} sessions"
                " -- shadow stamps count as monitoring evidence.")
    return (f"Vendor agreement: {share:.1%} below the {floor:.0%} floor over {sessions} sessions"
            f" -- gap recorded; {_NOT_EVIDENCE}")
```

5. Replace `render` with:

```python
def render(window_rows: list[dict], rows: list[dict], cover: dict,
           agreement: Mapping | None = None) -> str:
    lines = ["Intraday trend shadow report -- live monitoring, not a screen.",
             f"Rows below N = {MIN_N} show no figures. No figure here licenses a gate.", "",
             agreement_line(agreement), "", *_coverage_lines(cover), "",
             "Alerts inside the gated window (stamp would_hold):",
             *[_window_line(row) for row in window_rows], "",
             f"{'side':<6}{'group':<12}{'N':>5}", *[_line(row) for row in rows]]
    return "\n".join(lines) + "\n"
```

6. Replace `main` with:

```python
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Intraday trend shadow report (monitoring only).")
    parser.add_argument("--trades", help="JSON list of trade dicts instead of the trades table")
    parser.add_argument("--agreement", default=str(DEFAULT_AGREEMENT),
                        help="vendor agreement JSON (intraday_vendor_agreement.py --json)")
    args = parser.parse_args(argv)
    trades = _trades(args.trades)
    sys.stdout.write(render(window(trades), summarise(trades), coverage(trades),
                            agreement=load_agreement(args.agreement)))
    return 0
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python scripts/dev/testrun.py file tests/regime/test_intraday_trend_shadow_report.py`
Expected: PASS (V259-18's tests included: their three-argument `render` calls now print "not measured", which none of them asserts against).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 5: Commit**

```bash
git add scripts/reports/intraday_trend_shadow_report.py tests/regime/test_intraday_trend_shadow_report.py
git commit -m "feat(v259): shadow readback prints the vendor agreement verdict; unmeasured is never evidence"
```

Production use (monitoring, not a plan task): after the vendor agreement run (V259-4), `docker compose exec -T bot python scripts/reports/intraday_trend_shadow_report.py`.
