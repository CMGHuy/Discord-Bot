# v259 Plan A, part 2: config, decision module, storage

**Spec:** [2026-11-30-v259-intraday-market-trend-gate-design.md](../specs/2026-11-30-v259-intraday-market-trend-gate-design.md)
**Index:** [2026-11-30-v259-intraday-trend-shadow_0-index.md](2026-11-30-v259-intraday-trend-shadow_0-index.md) -- Global Constraints, Contracts and Parallelisation apply to every task here.

This part adds the three `.env` switches (and the deploy doc section for the whole plan), the pure decision module every call site uses (`swingbot/core/scanning/intraday_gate.py`), the Alembic revision for the two write-once tables, and their repositories. Nothing here is wired into the scan yet: part 3 composes these names into the pass, part 4 into the call sites. Every name below is fixed by the index's Contracts section.

# Phase 3: Switches and the decision

### Task V259-5: Config keys, `.env.example`, test pin, deploy doc

**Model:** haiku — three Field entries, a test pin and a doc section copied from the v239 pattern, no logic

**Files:**
- Modify: `swingbot/config.py` (section "Scanning & Session", after the `HEALTH_ALERT_AFTER_FAILURES` Field, ~line 172; `_MODE_VALUES`, ~line 1840)
- Modify: `.env.example` (after `HEALTH_ALERT_AFTER_FAILURES=3`, ~line 80)
- Modify: `tests/conftest.py` (`_pin_dotenv_settings`, ~line 139, next to the `BEAR_REGIME_MODE` pin)
- Create: `tests/test_config_v259_keys.py` (suite `config`, which owns loose `tests/test_*.py`)
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (new section directly above `### v239: bear-regime engine (`market_regime_days`)`, ~line 457)

**Interfaces:**
- Consumes: `config.Field`, `config.FIELDS`, `config._MODE_VALUES`, `config._MODE_FALLBACK`, `config._cast`, `config._apply_env`, `config.searchable_attrs` (existing, unchanged).
- Produces (index Contracts, final): `config.INTRADAY_TREND_MODE` (`str`, one of `"off"`, `"shadow"`, `"on"`; default `"off"`; a typo falls back to `"off"`), `config.INTRADAY_TREND_LONG` (`bool`, default `False`), `config.INTRADAY_TREND_SHORT` (`bool`, default `False`). All three hot-reloadable, `search_class == "excluded"`.

`off` is the shipped default and must be byte-identical to today. `on` holds a direction only when its boolean is true; a false boolean makes that direction behave as `shadow` (spec § 2 "Mode switch"). The mode is normalised by the existing `_cast_mode`, so `"SHADOW"` reads `"shadow"` and `"live"` (the word the v209/v239 switches use) reads `"off"`. The deploy doc section covers the whole plan (tables from V259-7, the notice kind from V259-9, the flag) so production has one place to read.

- [ ] **Step 1: Write the failing test**

Create `tests/test_config_v259_keys.py`:

```python
"""v259: INTRADAY_TREND_MODE / _LONG / _SHORT (spec § 2 "Mode switch")."""
import pathlib

import pytest

from swingbot import config

REPO = pathlib.Path(__file__).resolve().parents[1]
MODE, LONG, SHORT = "INTRADAY_TREND_MODE", "INTRADAY_TREND_LONG", "INTRADAY_TREND_SHORT"
ATTRS = (MODE, LONG, SHORT)


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


def test_the_mode_is_a_hot_reloadable_excluded_select_in_scanning_and_session():
    field = _field(MODE)
    assert (field.key, field.section, field.type, field.default) == (
        MODE, "Scanning & Session", "select", "off")
    assert field.hot_reloadable is True
    assert field.sensitive is False
    assert field.search_class == "excluded"
    assert "v259" in field.help
    assert "falls back to off" in field.help


@pytest.mark.parametrize("attr", [LONG, SHORT])
def test_the_direction_switches_are_checkboxes_defaulting_to_false(attr):
    field = _field(attr)
    assert (field.key, field.section, field.type, field.default) == (
        attr, "Scanning & Session", "checkbox", "false")
    assert field.hot_reloadable is True
    assert field.search_class == "excluded"
    assert "v259" in field.help
    assert "INTRADAY_TREND_MODE=on" in field.help


def test_none_of_the_three_is_a_search_knob():
    assert not set(ATTRS) & set(config.searchable_attrs())


def test_the_three_sit_together_after_the_health_alert_and_close_the_section():
    attrs = [f.attr for f in config.FIELDS]
    at = attrs.index(MODE)
    assert attrs[at - 1] == "HEALTH_ALERT_AFTER_FAILURES"
    assert attrs[at:at + 3] == list(ATTRS)
    assert attrs[at + 3] == "MIN_REWARD_PCT"


def test_mode_is_off_shadow_on_and_a_typo_falls_back_to_off():
    field = _field(MODE)
    assert [value for value, _label in field.options] == ["off", "shadow", "on"]
    assert config._MODE_VALUES[MODE] == ("off", "shadow", "on")
    assert MODE not in config._MODE_FALLBACK
    assert config._cast(field, "SHADOW") == "shadow"
    assert config._cast(field, "on") == "on"
    assert config._cast(field, "off") == "off"
    assert config._cast(field, "live") == "off"
    assert config._cast(field, "") == "off"


@pytest.mark.parametrize("raw, value", [("true", True), ("TRUE", True), ("false", False),
                                        ("", False), ("yes", False)])
def test_direction_switches_cast_to_bool(raw, value):
    assert config._cast(_field(LONG), raw) is value
    assert config._cast(_field(SHORT), raw) is value


def test_module_attrs_on_a_clean_env(monkeypatch):
    for attr in ATTRS:
        monkeypatch.delenv(attr, raising=False)
    try:
        config._apply_env()
        assert (config.INTRADAY_TREND_MODE, config.INTRADAY_TREND_LONG,
                config.INTRADAY_TREND_SHORT) == ("off", False, False)
    finally:
        monkeypatch.undo()
        config._apply_env()


def test_the_autouse_pin_keeps_every_test_off():
    assert (config.INTRADAY_TREND_MODE, config.INTRADAY_TREND_LONG,
            config.INTRADAY_TREND_SHORT) == ("off", False, False)


def test_env_example_lists_the_keys_with_their_defaults():
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    for line in (f"\n{MODE}=off\n", f"\n{LONG}=false\n", f"\n{SHORT}=false\n"):
        assert line in text


def test_deploy_doc_names_the_flags_the_tables_the_kind_and_the_rollback():
    text = (REPO / "docs/deploy/DEPLOY_HETZNER.md").read_text(encoding="utf-8")
    heading = "### v259: intraday trend gate (`intraday_trend_flips`, `intraday_trend_holds`)"
    assert heading in text
    assert text.index(heading) < text.index("### v239: bear-regime engine")
    assert f"python3 scripts/ops/env_set.py {MODE} shadow" in text
    assert f"python3 scripts/ops/env_set.py {MODE} off" in text
    assert "alembic downgrade v239_001" in text
    assert "%intraday_trend%" in text
    assert "intraday_vendor_agreement.py" in text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/test_config_v259_keys.py`
Expected: FAIL — `StopIteration` in `_field` (no such Field) and `AttributeError: module 'swingbot.config' has no attribute 'INTRADAY_TREND_MODE'`.

- [ ] **Step 3: Add the three Fields**

In `swingbot/config.py`, directly after the `HEALTH_ALERT_AFTER_FAILURES` Field (the last one before `# --- Trade filters & risk ---`), insert:

```python
    Field("INTRADAY_TREND_MODE", "INTRADAY_TREND_MODE", "Scanning & Session",
          "Intraday market trend gate (v259)",
          type="select", default="off",
          options=[("off", "Off -- no fetch, no stamp, no row, no notice; behaviour as before"),
                   ("shadow", "Shadow -- read SPY 15-minute trend, stamp, record and show "
                              "would-holds, notify flips; hold nothing"),
                   ("on", "On -- hold new entries against the trend, per enabled direction")],
          help="v259. Every scan pass reads SPY's 15-minute bars and classifies the session "
               "Up / Down / Neutral (close vs session VWAP, EMA 9 vs EMA 21, two closed bars "
               "to confirm). shadow: every new plan's entry_context gains intraday_trend, "
               "would-holds are recorded in intraday_trend_holds, flips in "
               "intraday_trend_flips, flips post to the simple channel (at most 3 per "
               "session) and the site shows the trend -- no plan is held. on: a new long is "
               "held while SPY is Down when INTRADAY_TREND_LONG is true, a new short while "
               "SPY is Up when INTRADAY_TREND_SHORT is true; a direction whose switch is "
               "false behaves as shadow. Open trades and sent alerts are never touched. off: "
               "a byte-identical kill switch. An unknown value falls back to off."),
    Field("INTRADAY_TREND_LONG", "INTRADAY_TREND_LONG", "Scanning & Session",
          "Hold new longs while SPY trends down", type="checkbox", default="false",
          help="v259. Acts only with INTRADAY_TREND_MODE=on; otherwise longs are shadowed "
               "(stamped and recorded, never held). Stays off until the pre-registered "
               "intraday replay shot passes for longs."),
    Field("INTRADAY_TREND_SHORT", "INTRADAY_TREND_SHORT", "Scanning & Session",
          "Hold new shorts while SPY trends up", type="checkbox", default="false",
          help="v259. Acts only with INTRADAY_TREND_MODE=on; otherwise shorts are shadowed "
               "(stamped and recorded, never held). Independent of INTRADAY_TREND_LONG. Stays "
               "off until the pre-registered intraday replay shot passes for shorts."),
```

In `_MODE_VALUES`, add the entry after `"BEAR_REGIME_MODE": ("off", "shadow", "live"),`:

```python
    "INTRADAY_TREND_MODE": ("off", "shadow", "on"),
```

Do not add it to `_MODE_FALLBACK` (the default fallback is `"off"`, which is what we want). The checkbox caster (`str(v).lower() == "true"`) already turns the two switches into module bools through `_apply_env`.

- [ ] **Step 4: Add the keys to `.env.example`**

After the `HEALTH_ALERT_AFTER_FAILURES=3` line (end of `# --- Scanning & Session ---`), insert:

```text

# v259: the intraday market trend gate (hot-reloadable). Every scan reads
# SPY's 15-minute trend (Up / Down / Neutral). off (default) = byte-identical,
# nothing fetched. shadow = stamp plans, record would-holds and flips, post
# flips to the simple channel, hold nothing. on = hold new longs while SPY is
# Down (INTRADAY_TREND_LONG=true) and new shorts while SPY is Up
# (INTRADAY_TREND_SHORT=true); a direction left false behaves as shadow.
INTRADAY_TREND_MODE=off
INTRADAY_TREND_LONG=false
INTRADAY_TREND_SHORT=false
```

`tests/infra/test_env_example_sync.py` checks every Field key appears in `.env.example` and the reverse; this keeps it green.

- [ ] **Step 5: Pin the switches off in every test**

In `tests/conftest.py`, inside `_pin_dotenv_settings`, directly after the `BEAR_REGIME_MODE` pin, add:

```python
    # v259: the intraday trend pass fetches SPY 15-minute bars and writes
    # intraday_trend_flips / _holds; off for every test, the intraday tests
    # switch it on with their own fakes.
    monkeypatch.setattr(config, "INTRADAY_TREND_MODE", "off")
    monkeypatch.setattr(config, "INTRADAY_TREND_LONG", False)
    monkeypatch.setattr(config, "INTRADAY_TREND_SHORT", False)
```

- [ ] **Step 6: Write the deploy doc section**

In `docs/deploy/DEPLOY_HETZNER.md`, directly above the line `### v239: bear-regime engine (`market_regime_days`)`, insert the block below (between the `~~~` fences, which are not part of the text):

~~~markdown
### v259: intraday trend gate (`intraday_trend_flips`, `intraday_trend_holds`)

Revision `v259_001` (down revision `v239_001`) creates two write-once tables.
`intraday_trend_flips` holds one row per confirmed change of SPY's intraday
trend, keyed `(session_date, flipped_at)`; `intraday_trend_holds` holds one
row per hold (mode `on`), would-hold (mode `shadow`) or release, keyed
`(session_date, ticker, direction, strategy, horizon, held_at)`. Both are
written only with `INSERT ... ON CONFLICT DO NOTHING`, never updated, never
backfilled, and raise no SSE events. Under `INTRADAY_TREND_MODE=off` nothing
is fetched and neither table is written.

Each scan pass reads Yahoo SPY 15-minute bars (one `yf_safe.download`, not
the 4-hour intraday cache), classifies the session, writes new flips and
enqueues at most three `intraday_trend` notices per session (a fourth flip
posts one "Choppy session" line, later flips nothing) in the v197 notify
queue (`manual_close_notify`), delivered to `DISCORD_CHANNEL_TRADES_SIMPLE_ID`
only. A blank simple-channel id leaves the event blocked
(`destination_unresolved`); there is no fallback channel.

| Flag | Production value | Set |
|---|---|---|
| `INTRADAY_TREND_MODE` | `shadow` (stamp, record, show, notify; **no plan held**) | explicitly in `.env` after the v259 deploy |
| `INTRADAY_TREND_LONG` | `false` | default; only Plan B's passed shot may change it |
| `INTRADAY_TREND_SHORT` | `false` | default; only Plan B's passed shot may change it |

After the deploy, through `mirror-prod`:
`python3 scripts/ops/env_set.py INTRADAY_TREND_MODE shadow` plus
`docker compose kill -s HUP bot`, then mirror and commit.

Shadow stamps count as evidence only while the Yahoo-vs-store agreement is at
least 95%: `python scripts/reports/intraday_vendor_agreement.py --json logs/intraday_vendor_agreement.json`.

**Read-back:**

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT session_date, flipped_at, from_state, to_state, spy_close FROM intraday_trend_flips ORDER BY flipped_at DESC LIMIT 10\""
    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT session_date, held_at, ticker, direction, strategy, reason, mode FROM intraday_trend_holds ORDER BY held_at DESC LIMIT 20\""

**Rollback, in this order:**
1. Behaviour: `python3 scripts/ops/env_set.py INTRADAY_TREND_MODE off`, then `docker compose restart bot admin`. That means no fetch, no stamp, no row, no notice, no banner segment.
2. Schema: § Rolling back (`alembic downgrade v239_001` from the new image).
3. Queue: the previous image does not know the `intraday_trend` kind. After an image rollback check `SELECT count(*) FROM manual_close_notify WHERE delivered_at IS NULL AND doc::text LIKE '%intraday_trend%'` and, if it is not `0`, ask before deleting those rows.

The tables stay after a behaviour rollback; dropping them is never needed to roll back.
~~~

- [ ] **Step 7: Run tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/test_config_v259_keys.py`
Expected: PASS (all tests).

Run: `python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/test_config_v239_keys.py`
Expected: PASS (the v239 field order and section are untouched).

- [ ] **Step 8: Commit**

```bash
git add swingbot/config.py .env.example tests/conftest.py tests/test_config_v259_keys.py docs/deploy/DEPLOY_HETZNER.md
git commit -m "feat(v259): INTRADAY_TREND_MODE/_LONG/_SHORT switches, test pin, deploy section"
```

### Task V259-6: Decision module: `decide`, context, stamp

**Model:** sonnet — a small pure module with a fixed contract; the care is the table, the long/short independence and the stamp shape

**Files:**
- Create: `swingbot/core/scanning/intraday_gate.py`
- Create: `tests/scanning/test_intraday_gate.py` (suite `scanning`, which owns `tests/scanning/`)

**Interfaces:**
- Consumes: `swingbot.core.market.intraday_trend` — `IntradayTrend` (frozen dataclass: `state`, `since` naive-NY `datetime | None`, `last_bar_close`, `vwap`, `ema_fast`, `ema_slow`, `raw_state`, `reason`) and the state names `UP`, `DOWN`, `NEUTRAL`, `UNKNOWN`, `OFF_HOURS` (V259-1).
- Produces (index Contracts, final): `HOLD`, `PASS`, `REASON_DOWN`, `REASON_UP`, `REASON_RELEASED`, `WOULD_DOWN`, `WOULD_UP`, `STAMP_KEY`, `MODES`; `Decision(action, would_hold, reason)`; `decide(direction, trend, mode, long_on, short_on) -> Decision`; `HoldRef(held_at, entry, stop)`; `IntradayContext(trend, mode, long_on, short_on, now, session_date, prior_holds={})`; `hold_key(plan) -> tuple[str, str, str]`; `decide_for(plan, ctx) -> Decision`; `stamp_plan(plan, ctx, decision) -> None`; `funnel_reason(decision) -> str | None`.

The module is pure: no config, no clock, no store, no logging. Part 3 builds one `IntradayContext` per scan pass (`intraday_scan.context_for_pass`, never under `off`) and every call site does `decision = decide_for(plan, ctx)` then `stamp_plan(plan, ctx, decision)`. With `ctx is None` (mode `off`) both are inert: `decide_for` returns PASS with `would_hold=False` and `stamp_plan` does not touch the plan, so `off` stays byte-identical.

The spec § 2 table, verbatim as code:

| Direction | State | `on`, direction enabled | `shadow`, or `on` with the direction disabled |
|---|---|---|---|
| bullish | `DOWN` | HOLD, `intraday_trend_down` | PASS, `would_hold=True` |
| bearish | `UP` | HOLD, `intraday_trend_up` | PASS, `would_hold=True` |
| any | `NEUTRAL`, `UNKNOWN`, `OFF_HOURS`, `None` | PASS | PASS |

The short rule is its own row: `long_on` never changes a bearish decision and `short_on` never changes a bullish one (pinned below; V259-15 pins it again end to end). Off-hours and opening-window alerts pass because the reader reports `OFF_HOURS` or the session's starting `NEUTRAL` there.

The stamp lives at `plan.entry_context["intraday_trend"]`, next to `bear_regime`. A PASS for a key that was held earlier this session in mode `on` (`ctx.prior_holds`, loaded by part 3) adds the release lineage the alert line reads ("held back 11:20–14:35 … first qualified at 142.10"). Numbers are plain floats (numpy scalars converted, NaN becomes None) so the stamp is JSON.

- [ ] **Step 1: Write the failing test**

Create `tests/scanning/test_intraday_gate.py`:

```python
"""v259: intraday_gate -- the pure decision, the pass context and the entry-context stamp."""
import dataclasses
import json
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pytest

from swingbot.core.market import intraday_trend as it
from swingbot.core.scanning import intraday_gate as ig

NOW = datetime(2026, 11, 27, 19, 35, tzinfo=timezone.utc)     # 14:35 ET
DAY = date(2026, 11, 27)
STATES = (it.UP, it.DOWN, it.NEUTRAL, it.UNKNOWN, it.OFF_HOURS, None)


def _trend(state, *, since=datetime(2026, 11, 27, 10, 45), vwap=650.25, fast=651.5,
           slow=650.75):
    return it.IntradayTrend(state=state, since=since, last_bar_close=datetime(2026, 11, 27, 11, 15),
                            vwap=vwap, ema_fast=fast, ema_slow=slow, raw_state=state, reason=None)


def _plan(direction="bullish", strategy="Confluence", ticker="AAPL", ctx=None):
    return SimpleNamespace(ticker=ticker, direction=direction, strategy=strategy,
                           entry_context={"bear_regime": "NORMAL"} if ctx is None else ctx)


def _ctx(state=it.DOWN, mode="shadow", long_on=False, short_on=False, prior=None, trend="build"):
    trend = _trend(state) if trend == "build" else trend
    return ig.IntradayContext(trend=trend, mode=mode, long_on=long_on, short_on=short_on,
                              now=NOW, session_date=DAY, prior_holds=prior or {})


def test_constants_are_the_contract():
    assert (ig.HOLD, ig.PASS) == ("HOLD", "PASS")
    assert (ig.REASON_DOWN, ig.REASON_UP, ig.REASON_RELEASED) == (
        "intraday_trend_down", "intraday_trend_up", "released")
    assert (ig.WOULD_DOWN, ig.WOULD_UP) == ("would_hold_down", "would_hold_up")
    assert ig.STAMP_KEY == "intraday_trend"
    assert ig.MODES == ("shadow", "on")


@pytest.mark.parametrize("direction, state, mode, long_on, short_on, expected", [
    ("bullish", it.DOWN, "on", True, False, ("HOLD", True, "intraday_trend_down")),
    ("bullish", it.DOWN, "on", False, True, ("PASS", True, "intraday_trend_down")),
    ("bullish", it.DOWN, "shadow", True, True, ("PASS", True, "intraday_trend_down")),
    ("bearish", it.UP, "on", False, True, ("HOLD", True, "intraday_trend_up")),
    ("bearish", it.UP, "on", True, False, ("PASS", True, "intraday_trend_up")),
    ("bearish", it.UP, "shadow", True, True, ("PASS", True, "intraday_trend_up")),
    ("bullish", it.UP, "on", True, True, ("PASS", False, None)),
    ("bearish", it.DOWN, "on", True, True, ("PASS", False, None)),
    ("bullish", it.DOWN, "off", True, True, ("PASS", False, None)),
    ("sideways", it.DOWN, "on", True, True, ("PASS", False, None)),
])
def test_the_spec_table(direction, state, mode, long_on, short_on, expected):
    got = ig.decide(direction, _trend(state), mode, long_on, short_on)
    assert (got.action, got.would_hold, got.reason) == expected


@pytest.mark.parametrize("state", [it.NEUTRAL, it.UNKNOWN, it.OFF_HOURS])
@pytest.mark.parametrize("direction", ["bullish", "bearish"])
@pytest.mark.parametrize("mode", ["shadow", "on"])
def test_neutral_unknown_and_off_hours_always_pass(state, direction, mode):
    assert ig.decide(direction, _trend(state), mode, True, True) == ig.Decision("PASS", False, None)


@pytest.mark.parametrize("direction", ["bullish", "bearish"])
def test_no_trend_passes(direction):
    assert ig.decide(direction, None, "on", True, True) == ig.Decision("PASS", False, None)


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("mode", ["shadow", "on"])
@pytest.mark.parametrize("own", [True, False])
def test_longs_and_shorts_are_independent(state, mode, own):
    trend = None if state is None else _trend(state)
    assert ig.decide("bullish", trend, mode, own, True) == ig.decide("bullish", trend, mode, own, False)
    assert ig.decide("bearish", trend, mode, True, own) == ig.decide("bearish", trend, mode, False, own)


def test_decision_is_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        ig.decide("bullish", _trend(it.DOWN), "on", True, False).action = "PASS"


@pytest.mark.parametrize("decision, reason", [
    (ig.Decision("HOLD", True, "intraday_trend_down"), "intraday_trend_down"),
    (ig.Decision("HOLD", True, "intraday_trend_up"), "intraday_trend_up"),
    (ig.Decision("PASS", True, "intraday_trend_down"), "would_hold_down"),
    (ig.Decision("PASS", True, "intraday_trend_up"), "would_hold_up"),
    (ig.Decision("PASS", False, None), None),
])
def test_funnel_reason_only_on_a_hold_or_a_would_hold(decision, reason):
    assert ig.funnel_reason(decision) == reason


def test_hold_key_is_ticker_direction_strategy():
    assert ig.hold_key(_plan("bearish", "RSI", "MSFT")) == ("MSFT", "bearish", "RSI")


def test_decide_for_without_a_context_passes():
    assert ig.decide_for(_plan(), None) == ig.Decision("PASS", False, None)


def test_decide_for_reads_the_plan_direction_and_the_context():
    ctx = _ctx(it.DOWN, mode="on", long_on=True)
    assert ig.decide_for(_plan("bullish"), ctx).action == "HOLD"
    assert ig.decide_for(_plan("bearish"), ctx) == ig.Decision("PASS", False, None)


def test_the_context_is_frozen_never_off_and_aware():
    ctx = _ctx()
    assert ctx.prior_holds == {}
    with pytest.raises(dataclasses.FrozenInstanceError):
        ctx.mode = "on"
    with pytest.raises(ValueError, match="mode"):
        _ctx(mode="off")
    with pytest.raises(ValueError, match="aware"):
        ig.IntradayContext(trend=None, mode="shadow", long_on=False, short_on=False,
                           now=datetime(2026, 11, 27, 14, 35), session_date=DAY)


def test_no_context_leaves_the_plan_untouched():
    plan = _plan()
    before = plan.entry_context
    ig.stamp_plan(plan, None, ig.Decision("PASS", False, None))
    assert plan.entry_context is before and plan.entry_context == {"bear_regime": "NORMAL"}


def test_a_shadow_would_hold_stamp():
    plan, ctx = _plan(), _ctx(it.DOWN)
    original = plan.entry_context
    ig.stamp_plan(plan, ctx, ig.decide_for(plan, ctx))
    assert plan.entry_context == {
        "bear_regime": "NORMAL",
        "intraday_trend": {"state": "DOWN", "since": "2026-11-27T10:45:00", "would_hold": True,
                           "vwap": 650.25, "ema_fast": 651.5, "ema_slow": 650.75}}
    assert "intraday_trend" not in original          # a new dict, the old one is not mutated


def test_no_trend_stamps_unknown_with_nulls():
    plan, ctx = _plan(ctx={}), _ctx(trend=None)
    ig.stamp_plan(plan, ctx, ig.decide_for(plan, ctx))
    assert plan.entry_context == {"intraday_trend": {
        "state": "UNKNOWN", "since": None, "would_hold": False, "vwap": None,
        "ema_fast": None, "ema_slow": None}}


def test_numpy_numbers_become_floats_and_nan_becomes_none():
    trend = _trend(it.UP, vwap=float("nan"), fast=np.float64(651.5), slow=np.float32(650.5))
    plan, ctx = _plan(), _ctx(trend=trend)
    ig.stamp_plan(plan, ctx, ig.decide_for(plan, ctx))
    stamp = plan.entry_context["intraday_trend"]
    assert stamp["vwap"] is None
    assert type(stamp["ema_fast"]) is float and type(stamp["ema_slow"]) is float
    json.dumps(plan.entry_context, allow_nan=False)


def test_a_plan_without_an_entry_context_gets_one():
    plan, ctx = _plan(), _ctx(it.NEUTRAL)
    plan.entry_context = None
    ig.stamp_plan(plan, ctx, ig.decide_for(plan, ctx))
    assert set(plan.entry_context) == {"intraday_trend"}


def test_a_pass_after_an_earlier_hold_stamps_the_release():
    held_at = NOW - timedelta(hours=3, minutes=15)                     # 11:20 ET
    prior = {("AAPL", "bullish", "Confluence"): ig.HoldRef(held_at=held_at, entry=142.10, stop=139.5)}
    plan, ctx = _plan(), _ctx(it.NEUTRAL, mode="on", long_on=True, prior=prior)
    decision = ig.decide_for(plan, ctx)
    ig.stamp_plan(plan, ctx, decision)
    stamp = plan.entry_context["intraday_trend"]
    assert decision.action == "PASS"
    assert (stamp["first_held_at"], stamp["first_entry"], stamp["first_stop"], stamp["released_at"]) == (
        "2026-11-27T16:20:00+00:00", 142.10, 139.5, "2026-11-27T19:35:00+00:00")


def test_a_hold_or_another_key_never_stamps_a_release():
    prior = {("AAPL", "bullish", "Confluence"): ig.HoldRef(held_at=NOW, entry=1.0, stop=0.5)}
    held = _plan()
    ctx = _ctx(it.DOWN, mode="on", long_on=True, prior=prior)
    ig.stamp_plan(held, ctx, ig.decide_for(held, ctx))
    other = _plan(strategy="RSI")
    ig.stamp_plan(other, _ctx(it.NEUTRAL, mode="on", prior=prior),
                  ig.Decision("PASS", False, None))
    for plan in (held, other):
        assert "first_held_at" not in plan.entry_context["intraday_trend"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/scanning/test_intraday_gate.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'swingbot.core.scanning.intraday_gate'`.

- [ ] **Step 3: Write the module**

Create `swingbot/core/scanning/intraday_gate.py`:

```python
"""v259: the intraday market trend gate's decision (spec § 2).

Pure: no config, no clock, no store. `decide` is the spec table; `IntradayContext`
is one immutable snapshot per scan pass, built by scanning/intraday_scan (never
under mode off); `stamp_plan` writes plan.entry_context["intraday_trend"].
With ctx None (mode off) `decide_for` passes and `stamp_plan` is a no-op, which
is what keeps off byte-identical at every call site.
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from swingbot.core.market.intraday_trend import DOWN, UNKNOWN, UP, IntradayTrend

HOLD, PASS = "HOLD", "PASS"
REASON_DOWN, REASON_UP, REASON_RELEASED = "intraday_trend_down", "intraday_trend_up", "released"
WOULD_DOWN, WOULD_UP = "would_hold_down", "would_hold_up"
STAMP_KEY = "intraday_trend"
MODES = ("shadow", "on")


@dataclass(frozen=True)
class Decision:
    action: str               # HOLD | PASS
    would_hold: bool          # the trend is against the direction (true for a HOLD too)
    reason: str | None        # REASON_DOWN | REASON_UP when would_hold, else None


_PASS = Decision(PASS, False, None)

#: direction -> (the confirmed state against it, its hold reason). One row per
#: direction keeps the long rule and the short rule independent.
_AGAINST = {"bullish": (DOWN, REASON_DOWN), "bearish": (UP, REASON_UP)}
_WOULD = {REASON_DOWN: WOULD_DOWN, REASON_UP: WOULD_UP}


def decide(direction: str, trend: IntradayTrend | None, mode: str, long_on: bool,
           short_on: bool) -> Decision:
    against = _AGAINST.get(direction)
    if against is None or trend is None or mode not in MODES or trend.state != against[0]:
        return _PASS
    enabled = long_on if direction == "bullish" else short_on
    return Decision(HOLD if mode == "on" and enabled else PASS, True, against[1])


def funnel_reason(decision: Decision) -> str | None:
    """The funnel row's reason: a hold's own reason, a would-hold's WOULD_*, else None."""
    if not decision.would_hold:
        return None
    return decision.reason if decision.action == HOLD else _WOULD[decision.reason]


@dataclass(frozen=True)
class HoldRef:
    held_at: datetime         # aware UTC, earliest mode-"on" hold of the key this session
    entry: float
    stop: float


@dataclass(frozen=True)
class IntradayContext:
    trend: IntradayTrend | None
    mode: str                 # "shadow" | "on" (never built under "off")
    long_on: bool
    short_on: bool
    now: datetime             # aware UTC, the scan pass time
    session_date: date | None
    prior_holds: Mapping[tuple[str, str, str], HoldRef] = field(default_factory=dict)

    def __post_init__(self):
        if self.mode not in MODES:
            raise ValueError(f"intraday context mode must be one of {MODES}, not {self.mode!r}")
        if self.now.tzinfo is None:
            raise ValueError("intraday context time must be timezone-aware")


def hold_key(plan) -> tuple[str, str, str]:
    return (plan.ticker, plan.direction, plan.strategy)


def decide_for(plan, ctx: IntradayContext | None) -> Decision:
    if ctx is None:
        return _PASS
    return decide(plan.direction, ctx.trend, ctx.mode, ctx.long_on, ctx.short_on)


def _number(value) -> float | None:
    if value is None:
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _utc_iso(stamp: datetime) -> str:
    return stamp.astimezone(timezone.utc).isoformat()


def _trend_fields(trend: IntradayTrend | None) -> dict:
    if trend is None:
        return {"state": UNKNOWN, "since": None, "vwap": None, "ema_fast": None, "ema_slow": None}
    return {"state": trend.state,
            "since": None if trend.since is None else trend.since.isoformat(),
            "vwap": _number(trend.vwap), "ema_fast": _number(trend.ema_fast),
            "ema_slow": _number(trend.ema_slow)}


def _release_fields(plan, ctx: IntradayContext, decision: Decision) -> dict:
    prior = ctx.prior_holds.get(hold_key(plan)) if decision.action == PASS else None
    if prior is None:
        return {}
    return {"first_held_at": _utc_iso(prior.held_at), "first_entry": _number(prior.entry),
            "first_stop": _number(prior.stop), "released_at": _utc_iso(ctx.now)}


def stamp_plan(plan, ctx: IntradayContext | None, decision: Decision) -> None:
    """Merge the intraday stamp into plan.entry_context (a new dict); ctx None -> no-op."""
    if ctx is None:
        return
    fields = _trend_fields(ctx.trend)
    stamp = {"state": fields["state"], "since": fields["since"], "would_hold": decision.would_hold,
             "vwap": fields["vwap"], "ema_fast": fields["ema_fast"], "ema_slow": fields["ema_slow"],
             **_release_fields(plan, ctx, decision)}
    plan.entry_context = {**(plan.entry_context or {}), STAMP_KEY: stamp}
```

`REASON_RELEASED` is used by part 3 for the `released` row in `intraday_trend_holds`; it is defined here so every reason string lives in one module.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_intraday_gate.py`
Expected: PASS (all tests).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0; every function in `intraday_gate.py` is A-rank (well under 15).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/intraday_gate.py tests/scanning/test_intraday_gate.py
git commit -m "feat(v259): intraday_gate -- decide table, pass context, entry-context stamp"
```

# Phase 4: Storage

### Task V259-7: Alembic `v259_001`: flips and holds tables

**Model:** opus — a schema change with a composite six-column key, write-once semantics and a downgrade path production depends on

**Files:**
- Create: `swingbot/core/db/migrations/versions/v259_001_intraday_trend.py`
- Modify: `swingbot/core/db/schema.py` (register both tables directly after `market_regime_days`, ~line 556; two `PROMOTION_REASONS` entries after the `"market_regime_days"` entry, before the closing `}` at ~line 830)
- Modify: `tests/db/test_unknown_field_round_trip.py` (`NOT_REPOSITORY_BACKED`, after the `"market_regime_days"` line, ~line 130)
- Create: `tests/db/test_v259_intraday_trend_schema.py` (suite `storage`, which owns `tests/db/`)

**Interfaces:**
- Consumes: `schema.register`, `schema.standard_columns`, `schema.METADATA`, `schema.PROMOTION_REASONS`, `schema.contract_violations`, `schema.promoted_for`, `events.TABLE_CHANNELS` (existing, unchanged). Alembic head before this task: `v239_001`.
- Produces (index Contracts, final): `schema.intraday_trend_flips` and `schema.intraday_trend_holds` (`sa.Table`), Alembic revision `"v259_001"` with `down_revision = "v239_001"`.

```text
intraday_trend_flips  PK (session_date, flipped_at)
  session_date date, flipped_at timestamptz, from_state text, to_state text, spy_close double,
  vwap double NULL, ema_fast double, ema_slow double, computed_at timestamptz, doc jsonb, updated_at timestamptz
  CHECK from_state/to_state IN ('UP','DOWN','NEUTRAL')
intraday_trend_holds  PK (session_date, ticker, direction, strategy, horizon, held_at)
  session_date date, held_at timestamptz, ticker text, direction text, strategy text, horizon text,
  reason text, mode text, sector text NULL, entry double, stop double, computed_at timestamptz, doc, updated_at
  CHECK reason IN ('intraday_trend_down','intraday_trend_up','released'); mode IN ('shadow','on');
        direction IN ('bullish','bearish')
```

Rows are write-once (V259-8 inserts with `ON CONFLICT DO NOTHING` and has no update path), so neither table carries an index beyond its primary key: every read is "one session" (`WHERE session_date = :d`), which the primary key's leading column serves. Neither raises SSE events (not in `events.TABLE_CHANNELS`): the site polls on scan events. Every non-standard column is promoted (the repository reads and writes flat columns; `doc` carries only fields added later), so each gets a `PROMOTION_REASONS` line. The holds key is declared with an explicit `sa.PrimaryKeyConstraint` so its column order is the contract's, not the column declaration order.

**Before you start:** run `python -m alembic heads`. It must print `v239_001 (head)`. If another revision has landed since, stop and report it: `down_revision`, `PREVIOUS` in the test and the deploy doc's `alembic downgrade v239_001` (V259-5) must all name that head together. Then run `/replicate-prod-db` (Global Constraints: tests reaching Postgres use the one shared `swing-db` container, port 56789).

- [ ] **Step 1: Write the failing test**

Create `tests/db/test_v259_intraday_trend_schema.py`:

```python
"""v259: revision v259_001 -- intraday_trend_flips and intraday_trend_holds, write-once."""
import pathlib

import pytest
import sqlalchemy as sa
from alembic.command import downgrade, upgrade
from alembic.config import Config
from alembic.script import ScriptDirectory

from swingbot.core.db import events, schema

REPO = pathlib.Path(__file__).resolve().parents[2]
PREVIOUS = "v239_001"   # = python -m alembic heads before this revision
FLIPS, HOLDS = "intraday_trend_flips", "intraday_trend_holds"
PROMOTED = {
    FLIPS: ("session_date", "flipped_at", "from_state", "to_state", "spy_close", "vwap",
            "ema_fast", "ema_slow", "computed_at"),
    HOLDS: ("session_date", "held_at", "ticker", "direction", "strategy", "horizon", "reason",
            "mode", "sector", "entry", "stop", "computed_at"),
}
KEYS = {FLIPS: ["session_date", "flipped_at"],
        HOLDS: ["session_date", "ticker", "direction", "strategy", "horizon", "held_at"]}
NULLABLE = {FLIPS: {"vwap"}, HOLDS: {"sector"}}
CHECKS = {
    FLIPS: {"intraday_trend_flips_from_state": "from_state IN ('UP', 'DOWN', 'NEUTRAL')",
            "intraday_trend_flips_to_state": "to_state IN ('UP', 'DOWN', 'NEUTRAL')"},
    HOLDS: {"intraday_trend_holds_reason":
            "reason IN ('intraday_trend_down', 'intraday_trend_up', 'released')",
            "intraday_trend_holds_mode": "mode IN ('shadow', 'on')",
            "intraday_trend_holds_direction": "direction IN ('bullish', 'bearish')"},
}


@pytest.mark.parametrize("name", [FLIPS, HOLDS])
def test_registered_with_reasons_contract_and_no_sse(name):
    table = schema.METADATA.tables[name]
    assert schema.promoted_for(name) == PROMOTED[name]
    assert set(schema.PROMOTION_REASONS[name]) == set(PROMOTED[name])
    assert all(len(reason) <= 100 for reason in schema.PROMOTION_REASONS[name].values())
    assert schema.contract_violations(table) == []
    assert name not in events.TABLE_CHANNELS


@pytest.mark.parametrize("name", [FLIPS, HOLDS])
def test_key_nullability_and_no_indexes(name):
    table = schema.METADATA.tables[name]
    assert [c.name for c in table.primary_key.columns] == KEYS[name]
    for column in PROMOTED[name]:
        assert table.c[column].nullable is (column in NULLABLE[name]), column
    assert list(table.indexes) == []


@pytest.mark.parametrize("name", [FLIPS, HOLDS])
def test_check_constraints(name):
    table = schema.METADATA.tables[name]
    checks = {c.name: str(c.sqltext) for c in table.constraints
              if isinstance(c, sa.CheckConstraint)}
    assert checks == CHECKS[name]


def test_column_types():
    flips, holds = schema.intraday_trend_flips, schema.intraday_trend_holds
    assert isinstance(flips.c.session_date.type, sa.Date)
    assert isinstance(holds.c.session_date.type, sa.Date)
    for column in (flips.c.flipped_at, flips.c.computed_at, holds.c.held_at, holds.c.computed_at):
        assert isinstance(column.type, sa.TIMESTAMP) and column.type.timezone is True, column.name
    for column in ("spy_close", "vwap", "ema_fast", "ema_slow"):
        assert isinstance(flips.c[column].type, sa.Float), column
    for column in ("entry", "stop"):
        assert isinstance(holds.c[column].type, sa.Float), column
    for column in ("ticker", "direction", "strategy", "horizon", "reason", "mode", "sector"):
        assert isinstance(holds.c[column].type, sa.Text), column


def test_v259_001_sits_on_the_previous_head_and_keeps_one_head():
    scripts = ScriptDirectory.from_config(Config(str(REPO / "alembic.ini")))
    revision = scripts.get_revision("v259_001")
    assert revision.down_revision == PREVIOUS
    assert revision.module.ROLLBACK_SAFE
    heads = scripts.get_heads()
    assert len(heads) == 1
    assert "v259_001" in {r.revision for r in scripts.iterate_revisions(heads[0], "base")}


def test_downgrade_drops_both_tables_and_upgrade_restores_them(db_engine_empty):
    cfg = Config(str(REPO / "alembic.ini"))
    with db_engine_empty.begin() as connection:
        cfg.attributes["connection"] = connection
        upgrade(cfg, "head")
        downgrade(cfg, PREVIOUS)
        remaining = set(sa.inspect(connection).get_table_names())
        assert not {FLIPS, HOLDS} & remaining
        assert "market_regime_days" in remaining
        upgrade(cfg, "head")    # leave the shared empty-schema engine at head
        assert {FLIPS, HOLDS} <= set(sa.inspect(connection).get_table_names())


def test_the_database_enforces_the_checks(db_conn):
    with pytest.raises(sa.exc.IntegrityError):
        with db_conn.begin_nested():
            db_conn.execute(sa.text(
                "INSERT INTO intraday_trend_flips (session_date, flipped_at, from_state, to_state, "
                "spy_close, ema_fast, ema_slow, computed_at) VALUES ('2026-11-27', "
                "'2026-11-27T16:15:00+00:00', 'NEUTRAL', 'OFF_HOURS', 1, 1, 1, now())"))
    with pytest.raises(sa.exc.IntegrityError):
        with db_conn.begin_nested():
            db_conn.execute(sa.text(
                "INSERT INTO intraday_trend_holds (session_date, held_at, ticker, direction, "
                "strategy, horizon, reason, mode, entry, stop, computed_at) VALUES ('2026-11-27', "
                "now(), 'AAPL', 'bullish', 'Confluence', '4w', 'intraday_trend_down', 'off', 1, 1, now())"))
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/db/test_v259_intraday_trend_schema.py`
Expected: FAIL — `KeyError: 'intraday_trend_flips'` (not registered) and `get_revision("v259_001")` raising `alembic.util.exc.CommandError` (no such revision).

- [ ] **Step 3: Write the Alembic revision**

Create `swingbot/core/db/migrations/versions/v259_001_intraday_trend.py`:

```python
"""v259: intraday_trend_flips and intraday_trend_holds -- the intraday trend gate's records.

Additive: rollback is this revision's downgrade (drop both tables); leaving them
after a code rollback is also safe (older code never reads them). An image-only
rollback to an older image must run `alembic downgrade v239_001` from this image
first (docs/deploy/DEPLOY_HETZNER.md § v259).

Revision ID: v259_001
Revises: v239_001
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "v259_001"
down_revision = "v239_001"   # = python -m alembic heads on the branch at implementation time
branch_labels = None
ROLLBACK_SAFE = "Older code does not read or write intraday_trend_flips or intraday_trend_holds."
depends_on = None

_TS = sa.TIMESTAMP(timezone=True)
_STATES = "('UP', 'DOWN', 'NEUTRAL')"


def _standard():
    return [sa.Column("doc", postgresql.JSONB(), nullable=False,
                      server_default=sa.text("'{}'::jsonb")),
            sa.Column("updated_at", _TS, nullable=False, server_default=sa.func.now())]


def upgrade() -> None:
    op.create_table("intraday_trend_flips",
        sa.Column("session_date", sa.Date, primary_key=True),
        sa.Column("flipped_at", _TS, primary_key=True),
        sa.Column("from_state", sa.Text, nullable=False),
        sa.Column("to_state", sa.Text, nullable=False),
        sa.Column("spy_close", sa.Float(53), nullable=False),
        sa.Column("vwap", sa.Float(53)),
        sa.Column("ema_fast", sa.Float(53), nullable=False),
        sa.Column("ema_slow", sa.Float(53), nullable=False),
        sa.Column("computed_at", _TS, nullable=False),
        *_standard(),
        sa.CheckConstraint(f"from_state IN {_STATES}", name="intraday_trend_flips_from_state"),
        sa.CheckConstraint(f"to_state IN {_STATES}", name="intraday_trend_flips_to_state"))
    op.create_table("intraday_trend_holds",
        sa.Column("session_date", sa.Date, nullable=False),
        sa.Column("held_at", _TS, nullable=False),
        sa.Column("ticker", sa.Text, nullable=False),
        sa.Column("direction", sa.Text, nullable=False),
        sa.Column("strategy", sa.Text, nullable=False),
        sa.Column("horizon", sa.Text, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("mode", sa.Text, nullable=False),
        sa.Column("sector", sa.Text),
        sa.Column("entry", sa.Float(53), nullable=False),
        sa.Column("stop", sa.Float(53), nullable=False),
        sa.Column("computed_at", _TS, nullable=False),
        *_standard(),
        sa.PrimaryKeyConstraint("session_date", "ticker", "direction", "strategy", "horizon",
                                "held_at", name="intraday_trend_holds_pkey"),
        sa.CheckConstraint("reason IN ('intraday_trend_down', 'intraday_trend_up', 'released')",
                           name="intraday_trend_holds_reason"),
        sa.CheckConstraint("mode IN ('shadow', 'on')", name="intraday_trend_holds_mode"),
        sa.CheckConstraint("direction IN ('bullish', 'bearish')",
                           name="intraday_trend_holds_direction"))


def downgrade() -> None:
    op.drop_table("intraday_trend_holds")
    op.drop_table("intraday_trend_flips")
```

- [ ] **Step 4: Register both tables in `schema.py`**

In `swingbot/core/db/schema.py`, directly after the `market_regime_days = register(...)` statement (and before the `PROMOTION_REASONS` comment block), insert:

```python
# v259: the intraday trend gate's records (core/scanning/intraday_scan). Both
# write-once, inserted only by repositories/intraday_trend (ON CONFLICT DO
# NOTHING); never updated, never backfilled; mode off writes neither. flips: one
# row per confirmed change of SPY's 15-minute trend, keyed by the confirming
# bar's close. holds: one row per hold (mode on), would-hold (shadow) or
# release, keyed per setup and instant. No SSE trigger on either.
_INTRADAY_STATES = "('UP', 'DOWN', 'NEUTRAL')"
intraday_trend_flips = register(sa.Table("intraday_trend_flips", METADATA,
    sa.Column("session_date", sa.Date, primary_key=True),
    sa.Column("flipped_at", sa.TIMESTAMP(timezone=True), primary_key=True),
    sa.Column("from_state", sa.Text, nullable=False),
    sa.Column("to_state", sa.Text, nullable=False),
    sa.Column("spy_close", sa.Float(53), nullable=False),
    sa.Column("vwap", sa.Float(53)),
    sa.Column("ema_fast", sa.Float(53), nullable=False),
    sa.Column("ema_slow", sa.Float(53), nullable=False),
    sa.Column("computed_at", sa.TIMESTAMP(timezone=True), nullable=False),
    *standard_columns(),
    sa.CheckConstraint(f"from_state IN {_INTRADAY_STATES}", name="intraday_trend_flips_from_state"),
    sa.CheckConstraint(f"to_state IN {_INTRADAY_STATES}", name="intraday_trend_flips_to_state")),
    ("session_date", "flipped_at", "from_state", "to_state", "spy_close", "vwap",
     "ema_fast", "ema_slow", "computed_at"))

intraday_trend_holds = register(sa.Table("intraday_trend_holds", METADATA,
    sa.Column("session_date", sa.Date, nullable=False),
    sa.Column("held_at", sa.TIMESTAMP(timezone=True), nullable=False),
    sa.Column("ticker", sa.Text, nullable=False),
    sa.Column("direction", sa.Text, nullable=False),
    sa.Column("strategy", sa.Text, nullable=False),
    sa.Column("horizon", sa.Text, nullable=False),
    sa.Column("reason", sa.Text, nullable=False),
    sa.Column("mode", sa.Text, nullable=False),
    sa.Column("sector", sa.Text),
    sa.Column("entry", sa.Float(53), nullable=False),
    sa.Column("stop", sa.Float(53), nullable=False),
    sa.Column("computed_at", sa.TIMESTAMP(timezone=True), nullable=False),
    *standard_columns(),
    sa.PrimaryKeyConstraint("session_date", "ticker", "direction", "strategy", "horizon",
                            "held_at", name="intraday_trend_holds_pkey"),
    sa.CheckConstraint("reason IN ('intraday_trend_down', 'intraday_trend_up', 'released')",
                       name="intraday_trend_holds_reason"),
    sa.CheckConstraint("mode IN ('shadow', 'on')", name="intraday_trend_holds_mode"),
    sa.CheckConstraint("direction IN ('bullish', 'bearish')",
                       name="intraday_trend_holds_direction")),
    ("session_date", "held_at", "ticker", "direction", "strategy", "horizon", "reason",
     "mode", "sector", "entry", "stop", "computed_at"))
```

In `PROMOTION_REASONS`, after the `"market_regime_days": {...},` entry, add (each reason at most 100 characters):

```python
    "intraday_trend_flips": {
        "session_date": "primary key (session_date, flipped_at); every read is one session's flips",
        "flipped_at": "primary key: the confirming bar's close; write-once dedup of a flip and its notice",
        "from_state": "NOT NULL UP/DOWN/NEUTRAL; the flips card and the notice wording",
        "to_state": "NOT NULL UP/DOWN/NEUTRAL; the API's current state and the notice wording",
        "spy_close": "NOT NULL SPY close at the flip; flips card and notice payload",
        "vwap": "session VWAP at the flip; NULL when volume was zero; flips card and audit",
        "ema_fast": "NOT NULL EMA 9 of 15-minute closes at the flip; audit and the readback",
        "ema_slow": "NOT NULL EMA 21 of 15-minute closes at the flip; audit and the readback",
        "computed_at": "NOT NULL time the scan pass wrote the flip; read-back and audit",
    },
    "intraday_trend_holds": {
        "session_date": "primary key lead; every read is one session's holds",
        "held_at": "primary key: the scan pass instant of the hold, would-hold or release",
        "ticker": "primary key; the held-back list and the alert's first-qualified lookup",
        "direction": "primary key; NOT NULL bullish/bearish; per-direction readback counts",
        "strategy": "primary key; one setup = ticker + direction + strategy",
        "horizon": "primary key; separates the same setup on two horizons",
        "reason": "NOT NULL intraday_trend_down/up or released; hold vs release in one table",
        "mode": "NOT NULL shadow/on; would-hold vs real hold in the readback and the site",
        "sector": "sector at the hold; the held-back list column, NULL when unknown",
        "entry": "NOT NULL entry at the hold (first-qualified) or at release (re-issued)",
        "stop": "NOT NULL stop at the hold or release; first-qualified vs issued geometry",
        "computed_at": "NOT NULL time the row was written; read-back and audit",
    },
```

- [ ] **Step 5: Excuse both tables in the unknown-field round trip**

In `tests/db/test_unknown_field_round_trip.py`, add to `NOT_REPOSITORY_BACKED` after the `"market_regime_days"` entry:

```python
    "intraday_trend_flips": "write-once (insert_flip only, ON CONFLICT DO NOTHING); promoted columns plus "
                            "doc {}; its round trip is tests/db/test_intraday_trend_repository.py",
    "intraday_trend_holds": "write-once (insert only, ON CONFLICT DO NOTHING); promoted columns plus "
                            "doc {}; its round trip is tests/db/test_intraday_trend_repository.py",
```

(`tests/db/test_intraday_trend_repository.py` is created by V259-8.)

- [ ] **Step 6: Run tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/db/test_v259_intraday_trend_schema.py`
Expected: PASS (all tests; the Postgres ones run against `swing-db`, they must not skip).

Run: `python scripts/dev/testrun.py file tests/db/test_migrations.py`
Expected: PASS (`test_migrations_produce_exactly_the_declared_schema` finds no diff between `schema.py` and the revisions).

Run: `python scripts/dev/testrun.py file tests/db/test_schema_contract.py`
Expected: PASS (one reason per promoted column).

Run: `python scripts/dev/testrun.py file tests/db/test_unknown_field_round_trip.py`
Expected: PASS (`test_every_table_is_covered_or_excused`).

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/db/migrations/versions/v259_001_intraday_trend.py swingbot/core/db/schema.py tests/db/test_unknown_field_round_trip.py tests/db/test_v259_intraday_trend_schema.py
git commit -m "feat(v259): Alembic v259_001 -- intraday_trend_flips and intraday_trend_holds"
```


### Task V259-8: Flips repository (and the module's shared row checks)

**Model:** sonnet — a write-once repository on the v239 `insert_once` pattern; the one new idea is the count passed to `notice_for` inside the winning transaction

**Files:**
- Create: `swingbot/core/db/repositories/intraday_trend.py`
- Create: `tests/db/test_intraday_trend_repository.py` (suite `storage`)

**Interfaces:**
- Consumes: `schema.intraday_trend_flips`, `schema.intraday_trend_holds` (V259-7); `Repository` (`repositories/base.py`, `_tx(conn)`), `NotifyQueueRepository.enqueue(event, *, conn)` (`repositories/notify_queue.py:56`, validates the event and raises `ValueError` on a bad one), `codec.sanitise_non_finite` (existing, unchanged).
- Produces (index Contracts, final):
  - `IntradayFlipsRepository.insert_flip(row: dict, *, notice_for: Callable[[int], dict | None] | None = None, conn=None) -> bool`
  - `IntradayFlipsRepository.flips_on(day: date, *, conn=None) -> list[dict]` (ordered by `flipped_at`)
  - `intraday_flips_repo() -> IntradayFlipsRepository` (process singleton)
  - module constants `STATES`, `REASONS`, `MODES`, `DIRECTIONS`, `FLIP_COLUMNS`, `HOLD_COLUMNS`; private helpers `_day`, `_instant`, `_number`, `_one_of`, `_common`, `_read` that V259-8b reuses for the holds repository.
  - Row dict on write = the table's column names minus `doc`/`updated_at` (an optional `"doc"` dict is stored too). Rows read back carry the same keys plus `"doc"`. Dates come back as `date`, instants as aware `datetime`.
- V259-8b adds `IntradayHoldsRepository` and `intraday_holds_repo()` to this same module and appends its tests to this same test file.

How part 3 uses this: `intraday_scan.context_for_pass` calls `insert_flip(row, notice_for=intraday_notices.notice_for(row, mode=...))` for each new flip. On a won insert the repository counts today's flips, this one included (`n`), and calls `notice_for(n)`. When it returns an event, that event is enqueued **in the same transaction**, so a notice never outlives a rolled-back row and a lost insert (restart, second process) never reposts. `notice_for` decides the cap (3 notices, a 4th "choppy" line, then None). The repository knows nothing about notices beyond "enqueue what it returns".

Rows are validated before the database is touched (unknown state, a naive or missing instant, a missing date or a missing/non-finite required number all raise `ValueError`), the same as `MarketRegimeRepository`. The database CHECKs (V259-7) are the second line.

Two concurrent writers of *different* flips in the same session could both count the same `n` (READ COMMITTED). Only one bot process runs a scan pass at a time, so the cap may at worst post one extra line in that race. This is accepted and written in the module docstring; the same-key race is exact (one row, one notice).

Run `/replicate-prod-db` before the first test run (shared `swing-db`, port 56789).

- [ ] **Step 1: Write the failing test**

Create `tests/db/test_intraday_trend_repository.py`:

```python
"""v259: intraday trend flips/holds repositories -- write-once; the flip notice only from the
winning insert, in its transaction, told how many flips the session has."""
import math
import threading
from datetime import date, datetime, timedelta, timezone

import pytest
import sqlalchemy as sa

from swingbot.core.db import schema
from swingbot.core.db.repositories import intraday_trend as itr
from swingbot.core.db.repositories.notify_queue import NotifyQueueRepository
from swingbot.core.infra.lifecycle_events import make_event

D0 = date(2026, 11, 27)
T0 = datetime(2026, 11, 27, 16, 15, tzinfo=timezone.utc)        # 11:15 ET
PROBE = {"nested": {"list": [1, {"deep": "x"}, None]}, "ratio": 0.125}


def _flip(at=T0, day=D0, from_state="NEUTRAL", to_state="DOWN", **over) -> dict:
    base = dict(session_date=day, flipped_at=at, from_state=from_state, to_state=to_state,
                spy_close=650.5, vwap=651.25, ema_fast=650.75, ema_slow=651.0,
                computed_at=at + timedelta(minutes=1))
    return {**base, **over}


def _notice(transition, at=T0):
    payload = {"ticker": "AAPL", "direction": "bullish", "prior_status": "PENDING",
               "new_status": "CANCELLED", "reason": "probe", "occurred_at": at.isoformat(),
               "plan_id": "P-1"}
    return make_event(transition_id=transition, kind="plan_transition",
                      target_channel_id="123", occurred_at=at.isoformat(), payload=payload)


class _NoticeFor:
    """Records each count it is called with; returns an event unless told not to."""

    def __init__(self, name, *, give=True):
        self.name, self.give, self.calls = name, give, []

    def __call__(self, count):
        self.calls.append(count)
        return _notice(f"{self.name}-{count}") if self.give else None


@pytest.fixture
def flips():
    return itr.IntradayFlipsRepository()


def test_the_flips_singleton_is_reused():
    assert itr.intraday_flips_repo() is itr.intraday_flips_repo()


def test_constants_match_the_schema_and_the_gate():
    assert itr.STATES == ("UP", "DOWN", "NEUTRAL")
    assert itr.REASONS == ("intraday_trend_down", "intraday_trend_up", "released")
    assert itr.MODES == ("shadow", "on")
    assert itr.DIRECTIONS == ("bullish", "bearish")
    assert itr.FLIP_COLUMNS == schema.promoted_for("intraday_trend_flips")
    assert itr.HOLD_COLUMNS == schema.promoted_for("intraday_trend_holds")


def test_an_empty_flips_table_reads_as_nothing(flips, db_conn):
    assert flips.flips_on(D0, conn=db_conn) == []


def test_a_flip_round_trips_with_its_doc(flips, db_conn):
    assert flips.insert_flip({**_flip(), "doc": {"_probe": PROBE}}, conn=db_conn) is True
    [got] = flips.flips_on(D0, conn=db_conn)
    assert {k: got[k] for k in itr.FLIP_COLUMNS} == _flip()
    assert got["doc"] == {"_probe": PROBE}


def test_iso_strings_and_a_null_vwap_are_accepted(flips, db_conn):
    flips.insert_flip(_flip(day="2026-11-27", at=T0.isoformat(), vwap=None,
                            computed_at=T0.isoformat()), conn=db_conn)
    [got] = flips.flips_on(D0, conn=db_conn)
    assert (got["session_date"], got["flipped_at"], got["vwap"]) == (D0, T0, None)


@pytest.mark.parametrize("over, error", [
    ({"flipped_at": None}, "flipped_at_required"),
    ({"flipped_at": datetime(2026, 11, 27, 11, 15)}, "timezone_required"),
    ({"computed_at": None}, "computed_at_required"),
    ({"to_state": "OFF_HOURS"}, "unknown state"),
    ({"from_state": "UNKNOWN"}, "unknown state"),
    ({"session_date": None}, "session_date_required"),
    ({"spy_close": None}, "spy_close_required"),
    ({"ema_slow": math.nan}, "ema_slow_required"),
])
def test_a_bad_flip_is_refused_before_the_database(flips, over, error):
    with pytest.raises(ValueError, match=error):
        flips.insert_flip(_flip(**over), conn=object())   # never reached: not a connection


def test_a_second_insert_of_the_same_flip_is_refused_and_changes_nothing(flips, db_conn):
    assert flips.insert_flip(_flip(), conn=db_conn) is True
    assert flips.insert_flip(_flip(to_state="UP", spy_close=1.0), conn=db_conn) is False
    [got] = flips.flips_on(D0, conn=db_conn)
    assert (got["to_state"], got["spy_close"]) == ("DOWN", 650.5)


def test_flips_on_is_one_session_in_time_order(flips, db_conn):
    times = [T0 + timedelta(minutes=m) for m in (90, 0, 45)]
    for at in times:
        flips.insert_flip(_flip(at), conn=db_conn)
    flips.insert_flip(_flip(T0 - timedelta(days=1), day=D0 - timedelta(days=1)), conn=db_conn)
    assert [r["flipped_at"] for r in flips.flips_on(D0, conn=db_conn)] == sorted(times)


def test_notice_for_is_told_the_session_count_and_its_event_is_enqueued(flips, db_conn):
    queue = NotifyQueueRepository()
    before = queue.count(conn=db_conn)
    flips.insert_flip(_flip(T0 - timedelta(days=1), day=D0 - timedelta(days=1)), conn=db_conn)
    seen = []
    for minutes in (0, 45, 90):
        notice = _NoticeFor(f"n{minutes}")
        assert flips.insert_flip(_flip(T0 + timedelta(minutes=minutes)), notice_for=notice,
                                 conn=db_conn) is True
        seen += notice.calls
    assert seen == [1, 2, 3]                       # yesterday's flip is not counted
    assert queue.count(conn=db_conn) == before + 3


def test_a_lost_insert_never_asks_for_a_notice(flips, db_conn):
    flips.insert_flip(_flip(), conn=db_conn)
    notice = _NoticeFor("again")
    assert flips.insert_flip(_flip(), notice_for=notice, conn=db_conn) is False
    assert notice.calls == []


def test_a_none_notice_enqueues_nothing_but_keeps_the_row(flips, db_conn):
    queue = NotifyQueueRepository()
    before = queue.count(conn=db_conn)
    notice = _NoticeFor("capped", give=False)
    assert flips.insert_flip(_flip(), notice_for=notice, conn=db_conn) is True
    assert notice.calls == [1] and queue.count(conn=db_conn) == before
    assert len(flips.flips_on(D0, conn=db_conn)) == 1


def test_a_notice_that_fails_rolls_the_flip_back_with_it(flips, db_conn):
    def bad(_count):
        return {**_notice("bad"), "event_id": "not-the-identity"}
    with pytest.raises(ValueError):
        flips.insert_flip(_flip(), notice_for=bad, conn=db_conn)
    assert flips.flips_on(D0, conn=db_conn) == []


def test_two_concurrent_writers_insert_one_flip_and_enqueue_one_notice(db_engine, db_committed):
    repo, barrier, results = itr.IntradayFlipsRepository(), threading.Barrier(2), {}

    def writer(name, spy_close):
        with db_engine.connect() as connection:
            barrier.wait(timeout=10)
            with connection.begin():
                results[name] = repo.insert_flip(_flip(spy_close=spy_close),
                                                 notice_for=_NoticeFor(name), conn=connection)

    threads = [threading.Thread(target=writer, args=args) for args in (("a", 650.0), ("b", 651.0))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert sorted(results.values()) == [False, True]
    winner = "a" if results["a"] else "b"
    assert repo.flips_on(D0, conn=db_committed)[0]["spy_close"] == {"a": 650.0, "b": 651.0}[winner]
    assert NotifyQueueRepository().count(conn=db_committed) == 1
    assert db_committed.execute(sa.text("SELECT count(*) FROM intraday_trend_flips")).scalar() == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/db/test_intraday_trend_repository.py`
Expected: FAIL — `ImportError: cannot import name 'intraday_trend' from 'swingbot.core.db.repositories'`.

- [ ] **Step 3: Write the module with the flips repository**

Create `swingbot/core/db/repositories/intraday_trend.py`:

```python
"""v259: the intraday trend gate's stores (intraday_trend_flips, intraday_trend_holds).

Writer: core/scanning/intraday_scan, once per scan pass under mode shadow/on
(mode off writes neither). Both tables are write-once: INSERT ... ON CONFLICT
DO NOTHING RETURNING, never updated, never backfilled.

A won flip insert counts the session's flips, this one included, and hands
the count to `notice_for`; the event it returns is enqueued in the same
transaction, so a notice never outlives a rolled-back row and a lost insert (a
restart, a second process) never reposts. Two concurrent writers of
*different* flips in one session may both see the same count (READ
COMMITTED); the cap may then post one extra line -- accepted, one bot process
runs a pass at a time. The same-flip race is exact: one row, one notice.

The base Repository is keyed on session_date only, so its generic get/upsert/
patch/delete do not fit these composite keys and are never used here.
"""
from __future__ import annotations

import datetime as dt
import math
from collections.abc import Callable

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert

from swingbot.core.db.codec import sanitise_non_finite
from swingbot.core.db.repositories.base import Repository
from swingbot.core.db.repositories.notify_queue import NotifyQueueRepository
from swingbot.core.db.schema import intraday_trend_flips as flips

#: Restated from core/market/intraday_trend and core/scanning/intraday_gate so the
#: db layer imports nothing from core/market or core/scanning.
STATES = ("UP", "DOWN", "NEUTRAL")
REASONS = ("intraday_trend_down", "intraday_trend_up", "released")
MODES = ("shadow", "on")
DIRECTIONS = ("bullish", "bearish")
FLIP_COLUMNS = ("session_date", "flipped_at", "from_state", "to_state", "spy_close", "vwap",
                "ema_fast", "ema_slow", "computed_at")
HOLD_COLUMNS = ("session_date", "held_at", "ticker", "direction", "strategy", "horizon", "reason",
                "mode", "sector", "entry", "stop", "computed_at")


def _day(value) -> dt.date:
    if value is None:
        raise ValueError("session_date_required")
    if isinstance(value, dt.datetime):
        return value.date()
    return value if isinstance(value, dt.date) else dt.date.fromisoformat(value)


def _instant(value, name: str) -> dt.datetime:
    if value is None:
        raise ValueError(f"{name}_required")
    stamp = value if isinstance(value, dt.datetime) else dt.datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("timezone_required")
    return stamp


def _number(value, name: str, *, required: bool) -> float | None:
    number = None if value is None else float(value)
    if number is not None and math.isfinite(number):
        return number
    if required:
        raise ValueError(f"{name}_required")
    return None


def _one_of(value, allowed: tuple, name: str) -> str:
    if value not in allowed:
        raise ValueError(f"unknown {name} {value!r}")
    return value


def _common(row: dict, values: dict, instants: tuple) -> dict:
    """The date, the aware instants, doc and updated_at -- shared by both tables."""
    values["session_date"] = _day(row.get("session_date"))
    for name in instants:
        values[name] = _instant(row.get(name), name)
    values.update(doc=sanitise_non_finite(dict(row.get("doc") or {})),
                  updated_at=sa.func.clock_timestamp())
    return values


def _flip_values(row: dict) -> dict:
    values = {"from_state": _one_of(row.get("from_state"), STATES, "state"),
              "to_state": _one_of(row.get("to_state"), STATES, "state"),
              "vwap": _number(row.get("vwap"), "vwap", required=False)}
    for name in ("spy_close", "ema_fast", "ema_slow"):
        values[name] = _number(row.get(name), name, required=True)
    return _common(row, values, ("flipped_at", "computed_at"))


def _read(row, columns: tuple) -> dict:
    mapping = row._mapping
    return {**{name: mapping[name] for name in columns}, "doc": dict(mapping["doc"] or {})}


class IntradayFlipsRepository(Repository):
    def __init__(self):
        super().__init__(flips, key="session_date")
        self._queue = NotifyQueueRepository()

    def insert_flip(self, row: dict, *, notice_for: Callable[[int], dict | None] | None = None,
                    conn=None) -> bool:
        """Insert the flip unless its key exists; on a win, enqueue notice_for(n) if not None."""
        values = _flip_values(row)
        statement = (pg_insert(flips).values(**values)
                     .on_conflict_do_nothing(index_elements=[flips.c.session_date, flips.c.flipped_at])
                     .returning(flips.c.session_date))
        # Preserve row/notice atomicity if a caller catches an enqueue error.
        with self._tx(conn) as connection, connection.begin_nested():
            won = connection.execute(statement).scalar_one_or_none() is not None
            if won and notice_for is not None:
                event = notice_for(self._count_on(values["session_date"], connection))
                if event is not None:
                    self._queue.enqueue(event, conn=connection)
        return won

    @staticmethod
    def _count_on(day: dt.date, connection) -> int:
        statement = (sa.select(sa.func.count()).select_from(flips)
                     .where(flips.c.session_date == day))
        return int(connection.execute(statement).scalar_one())

    def flips_on(self, day: dt.date, *, conn=None) -> list[dict]:
        statement = (sa.select(flips).where(flips.c.session_date == _day(day))
                     .order_by(flips.c.flipped_at))
        with self._tx(conn) as connection:
            rows = connection.execute(statement).all()
        return [_read(row, FLIP_COLUMNS) for row in rows]


_flips_repo: IntradayFlipsRepository | None = None


def intraday_flips_repo() -> IntradayFlipsRepository:
    global _flips_repo
    if _flips_repo is None:
        _flips_repo = IntradayFlipsRepository()
    return _flips_repo
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/db/test_intraday_trend_repository.py`
Expected: PASS (all tests; none skipped — a skip means the test database is not reachable, fix that rather than accept it).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/db/repositories/intraday_trend.py tests/db/test_intraday_trend_repository.py
git commit -m "feat(v259): intraday trend flips repository -- write-once, counted flip notice"
```

