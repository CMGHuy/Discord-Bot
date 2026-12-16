# v273 — Simple-first alerts, part 1: config keys, repository methods, outbox and sink fills, telemetry fields

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-15-v273-simple-first-alerts-design.md](../specs/2026-12-15-v273-simple-first-alerts-design.md)
**Index:** [2026-12-15-v273-simple-first-alerts_0-index.md](2026-12-15-v273-simple-first-alerts_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, `## Handoff` and the task ledger live there; every task below implicitly carries the Global Constraints.

This part builds the leaves the later parts consume: the four `.env` keys (V273-1), the two repository methods that make the three-phase outbox row safe against the lease (V273-2), the outbox and `EarlySink` fills (V273-3), and the telemetry fields (V273-4). Nothing here changes behaviour while `ALERT_SIMPLE_FIRST` and `CHART_RENDER_PROCESS` stay `off`: no caller reaches the new methods yet, and `alert.posted` only gains nullable fields.

# Phase 1 — Leaves

### Task V273-1: Config: four v273 keys, hold floor, simple-first warning

**Model:** sonnet — four schema rows plus two small post-load rules in one module, patterned on the v263 keys.

**Files:**
- Modify: `swingbot/config.py` (four `Field` rows directly after `ALERT_EARLY_POST` at :192; `_MODE_VALUES` at :2073; three new functions after `enforce_gap_reclaim_coupling`; two calls at the end of `_apply_env`)
- Modify: `.env.example` (four keys directly after `ALERT_EARLY_POST=off`, line 88)
- Create: `tests/test_config_v273_keys.py` (root config test, suite picks it up by its `tests/test_*.py` name)

**Interfaces:**
- Consumes: nothing new. Existing: `config.Field`, `config._cast`, `config._MODE_VALUES`, `config._settle_change(changed, attr, before)`, `config.log`.
- Produces (read by V273-5, V273-9, V273-10, V273-12, V273-13):
  - `config.ALERT_SIMPLE_FIRST: str` — `"off"` | `"on"`, default `"off"`, typo → `"off"`.
  - `config.ALERT_FULL_HOLD_S: int` — default `120`, raised by the floor rule below.
  - `config.CHART_RENDER_PROCESS: str` — `"off"` | `"on"`, default `"off"`, typo → `"off"`.
  - `config.CHART_RENDER_TIMEOUT_S: int` — default `20`.
  - `config.full_hold_floor() -> int` — `2 * CHART_RENDER_TIMEOUT_S + 30`.
  - `config.enforce_full_hold_floor() -> None` — below the floor, `ALERT_FULL_HOLD_S` becomes `max(120, floor)` with one WARNING naming the floor.
  - `config.warn_simple_first_without_early() -> bool` — True (and one WARNING) when `ALERT_SIMPLE_FIRST == "on"` and `ALERT_EARLY_POST != "on"`.
  - Both rules run at the end of `_apply_env`, so import, `reload()` (SIGHUP) and `auto_reload_if_changed()` all apply them; `changed` reports the effective hold value.

- [ ] **Step 1: Write the failing test**

Create `tests/test_config_v273_keys.py`:

```python
"""v273: the simple-first and chart-render-process switches, the full-hold floor and
the simple-first-without-early-post warning (spec § Configuration, § Three-phase outbox)."""
import logging
import os
import pathlib

import pytest

from swingbot import config

REPO = pathlib.Path(__file__).resolve().parents[1]

#: attr -> (section, type, default, anchor field it follows).
V273_FIELDS = {
    "ALERT_SIMPLE_FIRST": ("Scanning & Session", "select", "off", "ALERT_EARLY_POST"),
    "ALERT_FULL_HOLD_S": ("Scanning & Session", "number", "120", "ALERT_SIMPLE_FIRST"),
    "CHART_RENDER_PROCESS": ("Scanning & Session", "select", "off", "ALERT_FULL_HOLD_S"),
    "CHART_RENDER_TIMEOUT_S": ("Scanning & Session", "number", "20", "CHART_RENDER_PROCESS"),
}
_ENV_KEYS = ("ALERT_SIMPLE_FIRST", "ALERT_FULL_HOLD_S", "CHART_RENDER_PROCESS",
             "CHART_RENDER_TIMEOUT_S", "ALERT_EARLY_POST")


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


@pytest.fixture
def env(monkeypatch):
    """Set .env keys, run _apply_env, then put every FIELDS global and the env back."""
    saved = {f.attr: getattr(config, f.attr) for f in config.FIELDS}
    saved_env = {key: os.environ.get(key) for key in _ENV_KEYS}

    def apply(**values):
        for key, value in values.items():
            os.environ[key] = value
        return config._apply_env()

    yield apply
    for key, value in saved_env.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    for attr, value in saved.items():
        setattr(config, attr, value)


@pytest.mark.parametrize("attr", sorted(V273_FIELDS))
def test_field_is_a_hot_reloadable_excluded_knob(attr):
    field = _field(attr)
    section, kind, default, _anchor = V273_FIELDS[attr]
    assert (field.key, field.section, field.type, field.default) == (attr, section, kind, default)
    assert field.hot_reloadable is True
    assert field.search_class == "excluded"
    assert attr not in config.searchable_attrs()
    assert field.help.startswith("v273.")


@pytest.mark.parametrize("attr", sorted(V273_FIELDS))
def test_field_sits_directly_after_its_anchor(attr):
    attrs = [f.attr for f in config.FIELDS]
    assert attrs[attrs.index(V273_FIELDS[attr][3]) + 1] == attr


def test_the_v263_anchor_order_is_unchanged():
    attrs = [f.attr for f in config.FIELDS]
    assert attrs[attrs.index("HEALTH_ALERT_AFTER_FAILURES") + 1] == "ALERT_EARLY_POST"
    assert attrs[attrs.index("CHART_RENDER_TIMEOUT_S") + 1] == "INTRADAY_TREND_MODE"


@pytest.mark.parametrize("attr", ["ALERT_SIMPLE_FIRST", "CHART_RENDER_PROCESS"])
def test_switch_is_off_or_on_and_a_typo_falls_back_to_off(attr):
    field = _field(attr)
    assert [value for value, _label in field.options] == ["off", "on"]
    assert config._MODE_VALUES[attr] == ("off", "on")
    assert config._cast(field, "ON") == "on"
    assert config._cast(field, "off") == "off"
    assert config._cast(field, "shadow") == "off"
    assert config._cast(field, "") == "off"


@pytest.mark.parametrize("attr,raw,expected", [
    ("ALERT_FULL_HOLD_S", "120", 120), ("ALERT_FULL_HOLD_S", "300", 300),
    ("CHART_RENDER_TIMEOUT_S", "20", 20), ("CHART_RENDER_TIMEOUT_S", "45", 45),
])
def test_the_seconds_keys_cast_to_int(attr, raw, expected):
    value = config._cast(_field(attr), raw)
    assert value == expected and isinstance(value, int)


@pytest.mark.parametrize("attr", sorted(V273_FIELDS))
def test_env_example_lists_the_key_with_its_default(attr):
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    assert f"\n{attr}={V273_FIELDS[attr][2]}\n" in text


def test_the_env_example_keys_follow_alert_early_post_in_order():
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    spots = [text.index(f"\n{key}=") for key in
             ("ALERT_EARLY_POST", "ALERT_SIMPLE_FIRST", "ALERT_FULL_HOLD_S",
              "CHART_RENDER_PROCESS", "CHART_RENDER_TIMEOUT_S", "INTRADAY_TREND_MODE")]
    assert spots == sorted(spots)


def test_module_attributes_hold_valid_values():
    assert config.ALERT_SIMPLE_FIRST in ("off", "on")
    assert config.CHART_RENDER_PROCESS in ("off", "on")
    assert isinstance(config.ALERT_FULL_HOLD_S, int)
    assert isinstance(config.CHART_RENDER_TIMEOUT_S, int)
    assert config.ALERT_FULL_HOLD_S >= config.full_hold_floor()


# --- the full-hold floor -------------------------------------------------------

@pytest.mark.parametrize("timeout,floor", [(20, 70), (45, 120), (60, 150)])
def test_the_floor_is_twice_the_render_timeout_plus_30(monkeypatch, timeout, floor):
    monkeypatch.setattr(config, "CHART_RENDER_TIMEOUT_S", timeout)
    assert config.full_hold_floor() == floor


def test_the_defaults_pass_the_floor_untouched(env, caplog):
    with caplog.at_level(logging.WARNING, logger=config.log.name):
        env(ALERT_FULL_HOLD_S="120", CHART_RENDER_TIMEOUT_S="20")
    assert config.ALERT_FULL_HOLD_S == 120
    assert "ALERT_FULL_HOLD_S" not in caplog.text


def test_a_hold_exactly_at_the_floor_is_kept(env):
    env(ALERT_FULL_HOLD_S="70", CHART_RENDER_TIMEOUT_S="20")
    assert config.ALERT_FULL_HOLD_S == 70


def test_a_hold_below_the_floor_becomes_120_when_the_floor_is_lower(env, caplog):
    with caplog.at_level(logging.WARNING, logger=config.log.name):
        env(ALERT_FULL_HOLD_S="60", CHART_RENDER_TIMEOUT_S="20")
    assert config.ALERT_FULL_HOLD_S == 120
    floor_lines = [r for r in caplog.records if "ALERT_FULL_HOLD_S" in r.getMessage()]
    assert len(floor_lines) == 1 and "70" in floor_lines[0].getMessage()


def test_a_hold_below_a_floor_above_120_becomes_the_floor(env, caplog):
    with caplog.at_level(logging.WARNING, logger=config.log.name):
        env(ALERT_FULL_HOLD_S="100", CHART_RENDER_TIMEOUT_S="50")
    assert config.ALERT_FULL_HOLD_S == 130
    assert "130" in caplog.text


def test_changed_reports_the_effective_hold(env):
    env(ALERT_FULL_HOLD_S="200", CHART_RENDER_TIMEOUT_S="20")
    changed = env(ALERT_FULL_HOLD_S="60")
    assert changed["ALERT_FULL_HOLD_S"] == (200, 120)


def test_a_rejected_value_reapplied_reports_no_change(env):
    env(ALERT_FULL_HOLD_S="60", CHART_RENDER_TIMEOUT_S="20")
    changed = env(ALERT_FULL_HOLD_S="60")
    assert "ALERT_FULL_HOLD_S" not in changed and config.ALERT_FULL_HOLD_S == 120


def test_raising_the_render_timeout_on_reload_lifts_the_hold(env):
    env(ALERT_FULL_HOLD_S="120", CHART_RENDER_TIMEOUT_S="20")
    env(CHART_RENDER_TIMEOUT_S="60")
    assert config.ALERT_FULL_HOLD_S == 150


# --- simple-first without early post -------------------------------------------

def test_simple_first_alone_warns_once_per_load(env, caplog):
    with caplog.at_level(logging.WARNING, logger=config.log.name):
        env(ALERT_SIMPLE_FIRST="on", ALERT_EARLY_POST="off")
    lines = [r for r in caplog.records if "ALERT_SIMPLE_FIRST" in r.getMessage()]
    assert len(lines) == 1 and "ALERT_EARLY_POST" in lines[0].getMessage()
    assert config.ALERT_SIMPLE_FIRST == "on"          # the value is kept; it simply does nothing


@pytest.mark.parametrize("simple,early", [("on", "on"), ("off", "off"), ("off", "on")])
def test_no_warning_for_a_coherent_pair(env, caplog, simple, early):
    with caplog.at_level(logging.WARNING, logger=config.log.name):
        env(ALERT_SIMPLE_FIRST=simple, ALERT_EARLY_POST=early)
    assert "ALERT_SIMPLE_FIRST" not in caplog.text


def test_the_warning_helper_answers_whether_it_warned(monkeypatch):
    monkeypatch.setattr(config, "ALERT_EARLY_POST", "off")
    monkeypatch.setattr(config, "ALERT_SIMPLE_FIRST", "on")
    assert config.warn_simple_first_without_early() is True
    monkeypatch.setattr(config, "ALERT_EARLY_POST", "on")
    assert config.warn_simple_first_without_early() is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/test_config_v273_keys.py`
Expected: FAIL — `StopIteration` in `_field` (no such field) and `AttributeError: module 'swingbot.config' has no attribute 'full_hold_floor'`.

- [ ] **Step 3: Add the four fields**

In `swingbot/config.py`, directly after the `Field("ALERT_EARLY_POST", ...)` row (ends at the `help=` string closing `... a SIGHUP never changes it mid-scan."),`) and before `Field("INTRADAY_TREND_MODE", ...`, insert:

```python
    Field("ALERT_SIMPLE_FIRST", "ALERT_SIMPLE_FIRST", "Scanning & Session",
          "Post the simple alert before the chart", type="select", default="off",
          options=["off", "on"],
          help="v273. Needs ALERT_EARLY_POST=on (alone it does nothing and each config load "
               "logs one warning). 'on' = once the plan is stored and the paper trade logged, the "
               "simple alert posts at once; the full alert with its chart follows from the same "
               "stored plan, silent. A full part not filled within ALERT_FULL_HOLD_S posts the "
               "plan's fallback embed without a chart. Read once per scan."),
    Field("ALERT_FULL_HOLD_S", "ALERT_FULL_HOLD_S", "Scanning & Session",
          "Seconds the full alert may wait for its chart", type="number", default="120",
          min=30, max=900, step=10,
          help="v273. With ALERT_SIMPLE_FIRST=on, how long the outbox row waits for the chart and "
               "the full embed after the simple post before the fallback embed posts. A value "
               "below 2 x CHART_RENDER_TIMEOUT_S + 30 is rejected: the hold becomes the larger of "
               "120 and that floor, with a warning."),
    Field("CHART_RENDER_PROCESS", "CHART_RENDER_PROCESS", "Scanning & Session",
          "Render alert charts in a worker process", type="select", default="off",
          options=["off", "on"],
          help="v273. 'on' = every alert chart (early and end-of-scan) renders in one persistent "
               "spawn-context worker process, off the scan's GIL. A render that runs past "
               "CHART_RENDER_TIMEOUT_S is killed and redone in-thread; after 3 worker failures in "
               "one scan the rest of that scan renders in-thread. Read per render; turning it off "
               "with a SIGHUP shuts the worker down."),
    Field("CHART_RENDER_TIMEOUT_S", "CHART_RENDER_TIMEOUT_S", "Scanning & Session",
          "Chart worker timeout (seconds)", type="number", default="20",
          min=5, max=120, step=1,
          help="v273. Seconds one chart may render in the worker process, counted from the "
               "moment it starts (time queued behind another chart does not count). "
               "ALERT_FULL_HOLD_S must be at least 2 x this + 30."),
```

In `_MODE_VALUES`, directly after `"ALERT_EARLY_POST": ("off", "on"),` add:

```python
    "ALERT_SIMPLE_FIRST": ("off", "on"),
    "CHART_RENDER_PROCESS": ("off", "on"),
```

(No `_MODE_FALLBACK` entry: a typo falls back to `"off"`, the default.)

- [ ] **Step 4: Add the floor and warning rules**

In `swingbot/config.py`, directly after `enforce_gap_reclaim_coupling` (before `_settle_change`), add:

```python
def full_hold_floor() -> int:
    """v273: the smallest ALERT_FULL_HOLD_S that leaves room for one worker
    timeout, one in-thread re-render and the embed build."""
    return 2 * int(globals().get("CHART_RENDER_TIMEOUT_S", 20)) + 30


def enforce_full_hold_floor() -> None:
    """v273: an ALERT_FULL_HOLD_S below the floor is rejected -- the hold
    becomes max(120, floor), with one warning naming the floor."""
    g = globals()
    floor = full_hold_floor()
    hold = g.get("ALERT_FULL_HOLD_S", 120)
    if hold >= floor:
        return
    g["ALERT_FULL_HOLD_S"] = max(120, floor)
    log.warning("ALERT_FULL_HOLD_S=%s is below its floor %s (2 x CHART_RENDER_TIMEOUT_S + 30) "
                "-- using %s (v273)", hold, floor, g["ALERT_FULL_HOLD_S"])


def warn_simple_first_without_early() -> bool:
    """v273: ALERT_SIMPLE_FIRST=on needs ALERT_EARLY_POST=on; alone it does
    nothing. One warning per config load; True when it warned."""
    g = globals()
    if g.get("ALERT_SIMPLE_FIRST") != "on" or g.get("ALERT_EARLY_POST") == "on":
        return False
    log.warning("ALERT_SIMPLE_FIRST=on needs ALERT_EARLY_POST=on -- it does nothing "
                "while early post is off (v273)")
    return True
```

In `_apply_env`, record the hold before the loop and apply both rules after the existing couplings. The function's head and tail become:

```python
    changed = {}
    g = globals()
    floor_before = g.get("CONFLUENCE_ATR_STOP_FLOOR")
    gap_before = g.get("GAP_RECLAIM_ATR")
    hold_before = g.get("ALERT_FULL_HOLD_S")
    for f in FIELDS:
        ...                                   # unchanged loop body
    if enforce_atr_band_coupling():
        _note_floor_change(changed, floor_before)
    if enforce_gap_reclaim_coupling():
        _settle_change(changed, "GAP_RECLAIM_ATR", gap_before)
    enforce_full_hold_floor()
    _settle_change(changed, "ALERT_FULL_HOLD_S", hold_before)
    warn_simple_first_without_early()
    return changed
```

`_settle_change` pops the key when the effective value equals the one before the load and otherwise writes `(before, now)`, so a rejected value re-applied reports no change and a lifted one reports the effective value. No new branch is added to `_apply_env` itself (complexity unchanged).

- [ ] **Step 5: Add the keys to `.env.example`**

Directly after line 88 `ALERT_EARLY_POST=off` (before the blank line and the `# v259: the intraday market trend gate` comment), insert:

```text
# v273: 'on' (needs ALERT_EARLY_POST=on) posts the simple alert as soon as the plan is
# stored and the paper trade logged; the full alert with its chart follows silently from
# the same stored plan. Alone it does nothing (one warning per config load). Read once per scan.
ALERT_SIMPLE_FIRST=off
# v273: seconds the full alert may wait for its chart before the plan's fallback embed
# (no chart) posts. Below 2 x CHART_RENDER_TIMEOUT_S + 30 it becomes max(120, that floor).
ALERT_FULL_HOLD_S=120
# v273: 'on' renders every alert chart in one persistent spawn-context worker process.
# A hang is killed after CHART_RENDER_TIMEOUT_S and redone in-thread. Read per render.
CHART_RENDER_PROCESS=off
# v273: seconds one chart may render in the worker, from the moment it starts.
CHART_RENDER_TIMEOUT_S=20
```

Edit `.env.example` with the Edit tool on the `ALERT_EARLY_POST=off` line; never print or touch `.env` itself.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/test_config_v273_keys.py`
Expected: PASS (all tests).

Run: `python scripts/dev/testrun.py file tests/test_config_v263_keys.py`
Expected: PASS unchanged (`ALERT_EARLY_POST` still directly follows `HEALTH_ALERT_AFTER_FAILURES`).

Run: `python scripts/dev/complexity_gate.py`
Expected: no new offender (`_apply_env` and the three new functions stay < 15).

- [ ] **Step 7: Commit**

```bash
git add swingbot/config.py .env.example tests/test_config_v273_keys.py
git commit -m "feat(v273): config keys for simple-first alerts and the chart worker, hold floor"
```

### Task V273-2: Repository: `fill_full_payload` and `rehold`

**Model:** sonnet — two locked read-modify-write methods beside four existing ones, tested against Postgres.

**Files:**
- Modify: `swingbot/core/db/repositories/notify_queue.py` (two methods on `NotifyQueueRepository`, after `mark_payload` at :155-170)
- Create: `tests/db/test_notify_queue_simple_first.py` (suite `db`)

**Interfaces:**
- Consumes: existing `NotifyQueueRepository._tx`, `_record`, `_write`, `_owned(connection, event_id, token, now)`, module helpers `_check_now`, `_clear_lease`, `validate_payload`.
- Produces:
  - `NotifyQueueRepository.fill_full_payload(self, event_id: str, updates: dict, *, now: datetime, conn=None) -> bool` — merges `updates` into an **undelivered** row whose payload has `full_pending is True`, **whatever its lease**; sets payload `full_pending=False` and `full_ready_at=now.isoformat()`, and `next_attempt_at=now` (the row is due at once, as `fill_payload` makes it; a lease holder's `rehold`/`acknowledge`/`reschedule` overwrites the schedule anyway). Never changes `lease_*` or `attempt_count`. Returns False for a delivered row, an unknown row, or one whose payload has no `full_pending` or `full_pending` False. Consumed by V273-3 (`alert_outbox.fill_full`).
  - `NotifyQueueRepository.rehold(self, event_id: str, token: str, *, now: datetime, hold_s: float, updates: dict | None = None, conn=None) -> bool` — on the owned row (`_owned`: token matches, lease unexpired, undelivered) merges `updates` into the payload (validated), clears the lease, sets `attempt_count = max(0, attempt_count - 1)`, and `next_attempt_at = now + hold_s` while the payload's `full_pending is True`, else `now`. False when the row is not owned. `ValueError("invalid_retry_state")` for an empty token or `hold_s < 0`; `ValueError("timezone_required")` for a naive `now`. Consumed by V273-5 (`lifecycle_delivery._rehold`).

- [ ] **Step 1: Write the failing tests**

These reach Postgres. Run `/replicate-prod-db` first if no sibling task in this session already synced the replica (shared `swing-db`, port 56789; CI skips this suite).

Create `tests/db/test_notify_queue_simple_first.py`:

```python
"""v273: NotifyQueueRepository.fill_full_payload and rehold -- the three-phase
alert row (spec § Three-phase outbox) against Postgres."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from swingbot.core.db.repositories.notify_queue import NotifyQueueRepository
from swingbot.core.db.schema import manual_close_notify as queue
from swingbot.core.infra.lifecycle_events import make_event

NOW = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)
LEASE_UNTIL = NOW + timedelta(seconds=60)
FULL = {"embed": {"title": "AAPL full"}, "chart_path": "/c/a.png",
        "stages": {"render_s": 4.2, "embed_s": 0.3}}


def _at(value):
    return value if isinstance(value, datetime) else datetime.fromisoformat(value)


def _row(repo, conn, event_id):
    return repo.list_all(conn=conn, where=queue.c.event_id == event_id)[0]


def _alert_row(db_conn, *, full_pending=True, leased=False, attempt_count=0, **event_over):
    """An alert row past fill_simple (full_pending True) or a plain v263 row
    (full_pending=None leaves the key out). leased=True gives it lease token "t1"."""
    repo, plan_id, stamp = NotifyQueueRepository(), f"v273-{uuid4()}", NOW.isoformat()
    payload = dict(plan_id=plan_id, ticker="AAPL", occurred_at=stamp, analysed_at=1000.5,
                   embed=None, simple_embed={"title": "AAPL simple"}, chart_path=None)
    if full_pending is not None:
        payload["full_pending"] = full_pending
    event = make_event(transition_id=plan_id, kind="alert", target_channel_id="42",
                       occurred_at=stamp, payload=payload)
    event.update(next_attempt_at=NOW.isoformat(), attempt_count=attempt_count)
    if leased:
        event.update(lease_token="t1", lease_owner="w", lease_until=LEASE_UNTIL.isoformat())
    event.update(event_over)
    repo.enqueue(event, conn=db_conn)
    return repo, event["event_id"]


# --- fill_full_payload -----------------------------------------------------------

def test_the_full_part_lands_on_a_leased_row_and_leaves_its_lease_alone(db_conn):
    repo, event_id = _alert_row(db_conn, leased=True, attempt_count=2)
    at = NOW + timedelta(seconds=5)
    assert repo.fill_full_payload(event_id, FULL, now=at, conn=db_conn) is True
    row = _row(repo, db_conn, event_id)
    assert row["payload"]["embed"] == {"title": "AAPL full"}
    assert row["payload"]["chart_path"] == "/c/a.png"
    assert row["payload"]["stages"] == {"render_s": 4.2, "embed_s": 0.3}
    assert row["payload"]["full_pending"] is False
    assert row["payload"]["full_ready_at"] == at.isoformat()
    assert (row["lease_token"], row["lease_owner"]) == ("t1", "w")
    assert _at(row["lease_until"]) == LEASE_UNTIL
    assert row["attempt_count"] == 2


def test_the_full_part_keeps_the_simple_embed_and_the_analysed_stamp(db_conn):
    repo, event_id = _alert_row(db_conn)
    assert repo.fill_full_payload(event_id, FULL, now=NOW, conn=db_conn) is True
    payload = _row(repo, db_conn, event_id)["payload"]
    assert payload["simple_embed"] == {"title": "AAPL simple"}
    assert payload["analysed_at"] == 1000.5 and payload["ticker"] == "AAPL"


def test_an_unleased_held_row_becomes_due_when_the_full_part_lands(db_conn):
    held = (NOW + timedelta(seconds=120)).isoformat()
    repo, event_id = _alert_row(db_conn, next_attempt_at=held)
    at = NOW + timedelta(seconds=8)
    assert repo.fill_full_payload(event_id, FULL, now=at, conn=db_conn) is True
    assert _at(_row(repo, db_conn, event_id)["next_attempt_at"]) == at


def test_a_delivered_row_refuses_the_full_part(db_conn):
    repo, event_id = _alert_row(db_conn, delivered_at=NOW.isoformat(), delivered_message_id="9")
    assert repo.fill_full_payload(event_id, FULL, now=NOW, conn=db_conn) is False


def test_a_v263_row_without_full_pending_refuses_the_full_part(db_conn):
    repo, event_id = _alert_row(db_conn, full_pending=None)
    assert repo.fill_full_payload(event_id, FULL, now=NOW, conn=db_conn) is False
    payload = _row(repo, db_conn, event_id)["payload"]
    assert payload["embed"] is None and "full_pending" not in payload


def test_a_second_full_fill_is_refused_and_the_first_stays(db_conn):
    repo, event_id = _alert_row(db_conn)
    assert repo.fill_full_payload(event_id, FULL, now=NOW, conn=db_conn) is True
    later = NOW + timedelta(seconds=30)
    assert repo.fill_full_payload(event_id, {"embed": {"title": "other"}}, now=later,
                                  conn=db_conn) is False
    payload = _row(repo, db_conn, event_id)["payload"]
    assert payload["embed"] == {"title": "AAPL full"} and payload["full_ready_at"] == NOW.isoformat()


def test_an_unknown_event_refuses_the_full_part(db_conn):
    assert NotifyQueueRepository().fill_full_payload("nope", FULL, now=NOW, conn=db_conn) is False


def test_a_full_part_that_breaks_the_payload_writes_nothing(db_conn):
    repo, event_id = _alert_row(db_conn)
    with pytest.raises(ValueError, match="invalid_alert_payload"):
        repo.fill_full_payload(event_id, {"embed": "x"}, now=NOW, conn=db_conn)
    assert _row(repo, db_conn, event_id)["payload"]["full_pending"] is True


def test_a_naive_clock_is_refused_by_the_full_fill(db_conn):
    repo, event_id = _alert_row(db_conn)
    with pytest.raises(ValueError, match="timezone_required"):
        repo.fill_full_payload(event_id, FULL, now=NOW.replace(tzinfo=None), conn=db_conn)


# --- rehold ------------------------------------------------------------------

MARKS = {"mirror_posted": True, "simple_done_at": 1004.5}


def test_rehold_holds_a_pending_row_and_gives_the_attempt_back(db_conn):
    repo, event_id = _alert_row(db_conn, leased=True, attempt_count=1)
    assert repo.rehold(event_id, "t1", now=NOW, hold_s=120, updates=MARKS, conn=db_conn) is True
    row = _row(repo, db_conn, event_id)
    assert _at(row["next_attempt_at"]) == NOW + timedelta(seconds=120)
    assert row["attempt_count"] == 0
    assert (row["lease_token"], row["lease_owner"], row["lease_until"]) == (None, None, None)
    assert row["payload"]["mirror_posted"] is True and row["payload"]["simple_done_at"] == 1004.5
    assert row["delivered_at"] is None


def test_rehold_is_due_now_when_the_full_part_landed_during_the_post(db_conn):
    repo, event_id = _alert_row(db_conn, leased=True, attempt_count=1)
    assert repo.fill_full_payload(event_id, FULL, now=NOW, conn=db_conn) is True
    at = NOW + timedelta(seconds=2)
    assert repo.rehold(event_id, "t1", now=at, hold_s=120, updates=MARKS, conn=db_conn) is True
    row = _row(repo, db_conn, event_id)
    assert _at(row["next_attempt_at"]) == at
    assert row["payload"]["embed"] == {"title": "AAPL full"} and row["payload"]["mirror_posted"] is True


def test_rehold_never_takes_the_attempt_count_below_zero(db_conn):
    repo, event_id = _alert_row(db_conn, leased=True, attempt_count=0)
    assert repo.rehold(event_id, "t1", now=NOW, hold_s=120, conn=db_conn) is True
    assert _row(repo, db_conn, event_id)["attempt_count"] == 0


def test_rehold_without_updates_leaves_the_payload(db_conn):
    repo, event_id = _alert_row(db_conn, leased=True, attempt_count=3)
    before = _row(repo, db_conn, event_id)["payload"]
    assert repo.rehold(event_id, "t1", now=NOW, hold_s=90, conn=db_conn) is True
    row = _row(repo, db_conn, event_id)
    assert row["payload"] == before and row["attempt_count"] == 2


@pytest.mark.parametrize("token,at", [("other", NOW), ("t1", LEASE_UNTIL + timedelta(seconds=1))])
def test_rehold_of_a_row_it_does_not_own_changes_nothing(db_conn, token, at):
    repo, event_id = _alert_row(db_conn, leased=True, attempt_count=1)
    assert repo.rehold(event_id, token, now=at, hold_s=120, updates=MARKS, conn=db_conn) is False
    row = _row(repo, db_conn, event_id)
    assert row["lease_token"] == "t1" and row["attempt_count"] == 1
    assert "mirror_posted" not in row["payload"]


def test_rehold_of_a_delivered_row_is_refused(db_conn):
    repo, event_id = _alert_row(db_conn, leased=True, delivered_at=NOW.isoformat(),
                                delivered_message_id="9")
    assert repo.rehold(event_id, "t1", now=NOW, hold_s=120, conn=db_conn) is False


@pytest.mark.parametrize("token,hold_s", [("", 120), ("t1", -1)])
def test_rehold_refuses_a_bad_retry_state(db_conn, token, hold_s):
    repo, event_id = _alert_row(db_conn, leased=True)
    with pytest.raises(ValueError, match="invalid_retry_state"):
        repo.rehold(event_id, token, now=NOW, hold_s=hold_s, conn=db_conn)


def test_rehold_refuses_a_naive_clock(db_conn):
    repo, event_id = _alert_row(db_conn, leased=True)
    with pytest.raises(ValueError, match="timezone_required"):
        repo.rehold(event_id, "t1", now=NOW.replace(tzinfo=None), hold_s=120, conn=db_conn)


def test_rehold_with_a_bad_update_writes_nothing(db_conn):
    repo, event_id = _alert_row(db_conn, leased=True, attempt_count=1)
    with pytest.raises(ValueError, match="invalid_alert_payload"):
        repo.rehold(event_id, "t1", now=NOW, hold_s=120, updates={"embed": 5}, conn=db_conn)
    row = _row(repo, db_conn, event_id)
    assert row["lease_token"] == "t1" and row["attempt_count"] == 1
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/db/test_notify_queue_simple_first.py`
Expected: FAIL — `AttributeError: 'NotifyQueueRepository' object has no attribute 'fill_full_payload'` (and `rehold`). If every test reports SKIPPED, the shared `swing-db` is not reachable: start it / run `/replicate-prod-db` and re-run; a skip is not a pass.

- [ ] **Step 3: Implement the two methods**

In `swingbot/core/db/repositories/notify_queue.py`, directly after `mark_payload`, add:

```python
    def fill_full_payload(self, event_id: str, updates: dict, *, now: datetime, conn=None) -> bool:
        """v273: merge the full part into a row still waiting for it (payload
        ``full_pending`` True), whatever its lease, and make the row due.

        Clears ``full_pending``, stamps ``full_ready_at``; never touches the lease
        or ``attempt_count``, so a render that finishes while the simple post holds
        the lease still lands (the holder's ``rehold`` then makes the row due).
        False for a delivered or unknown row, or one not waiting for a full part."""
        _check_now(now)
        statement = sa.select(queue).where(queue.c.event_id == event_id,
                                           queue.c.delivered_at.is_(None)).with_for_update()
        with self._tx(conn) as connection:
            row = connection.execute(statement).one_or_none()
            if row is None:
                return False
            event = self._record(row)
            if event["payload"].get("full_pending") is not True:
                return False
            merged = {**event["payload"], **updates, "full_pending": False,
                      "full_ready_at": now.isoformat()}
            validate_payload(event["kind"], merged)
            event.update(payload=merged, next_attempt_at=now.isoformat())
            self._write(connection, event)
        return True

    def rehold(self, event_id: str, token: str, *, now: datetime, hold_s: float,
               updates: dict | None = None, conn=None) -> bool:
        """v273: release an owned row after its simple post without spending an attempt.

        Merges ``updates`` (the simple phase's marks), clears the lease, gives the
        claim's attempt back (floor 0: ALERT_MAX_ATTEMPTS keeps counting failures
        only) and holds the row ``hold_s`` while its full part is pending, else
        makes it due now. False when the row is not owned (lease lost or delivered)."""
        _check_now(now)
        if not token or hold_s < 0:
            raise ValueError("invalid_retry_state")
        with self._tx(conn) as connection:
            event = self._owned(connection, event_id, token, now)
            if event is None:
                return False
            payload = {**event["payload"], **(updates or {})}
            validate_payload(event["kind"], payload)
            pending = payload.get("full_pending") is True
            due = now + timedelta(seconds=hold_s) if pending else now
            event.update(payload=payload, next_attempt_at=due.isoformat(),
                         attempt_count=max(0, int(event.get("attempt_count", 0)) - 1))
            _clear_lease(event)
            self._write(connection, event)
        return True
```

`fill_payload` is not touched: it still refuses leased rows (Global Constraints).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/db/test_notify_queue_simple_first.py`
Expected: PASS, none skipped.

Run: `python scripts/dev/testrun.py file tests/db/test_notify_queue_alert_kind.py`
Expected: PASS unchanged.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/db/repositories/notify_queue.py tests/db/test_notify_queue_simple_first.py
git commit -m "feat(v273): notify queue fill_full_payload and rehold for the three-phase alert row"
```

### Task V273-3: Outbox `fill_simple`/`fill_full` and `EarlySink` fills

**Model:** sonnet — two thin outbox wrappers and two sink methods copying the existing `fill` halt contract.

**Files:**
- Modify: `swingbot/core/scanning/alert_outbox.py` (two constants after `_EXTRAS_KEY`; `fill_simple` and `fill_full` after `fill_alert` at :48-57; module docstring paragraph)
- Modify: `swingbot/core/scanning/early_post.py` (`EarlySink.__init__`, new `fill_simple`, `fill_full`, `_keep`; class docstring)
- Create: `tests/scanning/test_early_simple_first_outbox.py` (suite `scanning-early-post` by its `test_early*` name)

**Interfaces:**
- Consumes: V273-2 `NotifyQueueRepository.fill_full_payload(event_id, updates, *, now, conn=None) -> bool`; existing `NotifyQueueRepository.fill_payload`, `alert_outbox.embed_to_doc`, `early_post._as_halt`, `write_failure.halts_issuance`, `EarlySink._wake`.
- Produces:
  - `alert_outbox.FULL_PENDING = "full_pending"`, `alert_outbox.STAGES = "stages"` (payload keys; V273-6/V273-7 read them).
  - `alert_outbox.fill_simple(event_id: str, simple_embed, *, repo=None, now=None) -> bool` — `repo.fill_payload(event_id, {"simple_embed": embed_to_doc(simple_embed), "full_pending": True}, now=now)`: stores the simple embed and makes the (still unleased) stub due now. False = stub already claimed or delivered.
  - `alert_outbox.fill_full(event_id: str, alert: tuple, *, stages: dict | None = None, repo=None, now=None) -> bool` — `repo.fill_full_payload(event_id, {"embed": ..., "chart_path": ..., ["stages": dict(stages)]}, now=now)`. Never writes `simple_embed` or `analysed_at` (the simple phase's embed and the analysed stamp stay as stored).
  - `EarlySink.fill_simple(self, event_id: str, simple_embed, plan) -> None` — records `(None, None, plan, simple_embed)` in `self.posted` (index Handoff 9), wakes delivery; a storage error raises `StoreWriteHalt` with `alerts=[]`; a claimed/delivered row only logs.
  - `EarlySink.fill_full(self, event_id: str, alert: tuple, stages: dict | None = None) -> None` — replaces that event's `posted` slot with the full tuple (appends when the sink never saw the event), wakes; same halt contract. Called from the `alert-finisher` thread (V273-12), so slot updates hold a lock.

- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_early_simple_first_outbox.py`:

```python
"""v273: the simple-first outbox fills (alert_outbox.fill_simple / fill_full) and the
EarlySink methods that call them. No DB: repositories are fakes, outbox calls are
monkeypatched for the sink tests."""
import logging
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import sqlalchemy.exc as sa_exc

from swingbot.core import presentation as ui
from swingbot.core.db.write_failure import StoreWriteHalt
from swingbot.core.infra import lifecycle_events as le
from swingbot.core.presentation.kinds import Kind
from swingbot.core.scanning import alert_outbox as ob
from swingbot.core.scanning import early_post
from swingbot.core.scanning.early_post import EarlySink

NOW = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)
PLAN = SimpleNamespace(plan_id="plan-abc", ticker="AAPL")


def _db_error():
    return sa_exc.OperationalError("UPDATE", {}, Exception("db down"))


def _embeds():
    return (ui.push_embed(Kind.SETUP_ALERT, "AAPL", "bullish", "Lv4"),
            ui.push_embed(Kind.SETUP_SIMPLE, "AAPL", "bullish", "Lv4"))


class MergingRepo:
    """Keeps one payload and merges the way NotifyQueueRepository does (V273-2)."""

    def __init__(self):
        self.payload, self.calls = None, []

    def enqueue(self, event):
        self.payload = dict(event["payload"])

    def fill_payload(self, event_id, updates, *, now):
        self.calls.append(("fill_payload", event_id, updates, now))
        self.payload = {**self.payload, **updates}
        le.validate_payload("alert", self.payload)
        return True

    def fill_full_payload(self, event_id, updates, *, now):
        self.calls.append(("fill_full_payload", event_id, updates, now))
        if self.payload.get("full_pending") is not True:
            return False
        self.payload = {**self.payload, **updates, "full_pending": False,
                        "full_ready_at": now.isoformat()}
        le.validate_payload("alert", self.payload)
        return True


# --- alert_outbox ------------------------------------------------------------------

def test_the_new_payload_keys():
    assert ob.FULL_PENDING == "full_pending" and ob.STAGES == "stages"


def test_fill_simple_stores_the_simple_embed_and_marks_the_full_part_pending():
    repo = MergingRepo()
    ob.stub_alert(PLAN, analysed_at=1000.5, channel_id="42", repo=repo, now=NOW)
    _full, mirror = _embeds()
    assert ob.fill_simple("E1", mirror, repo=repo, now=NOW) is True
    [(method, event_id, updates, at)] = repo.calls
    assert (method, event_id, at) == ("fill_payload", "E1", NOW)
    assert updates == {"simple_embed": ob.embed_to_doc(mirror), "full_pending": True}


def test_fill_full_stores_the_embed_chart_and_stages_only():
    repo = MergingRepo()
    ob.stub_alert(PLAN, analysed_at=1000.5, channel_id="42", repo=repo, now=NOW)
    full, mirror = _embeds()
    ob.fill_simple("E1", mirror, repo=repo, now=NOW)
    stages = {"render_s": 4.25, "embed_s": 0.5}
    assert ob.fill_full("E1", (full, "/charts/a.png", PLAN, mirror), stages=stages,
                        repo=repo, now=NOW + timedelta(seconds=9)) is True
    method, event_id, updates, _at = repo.calls[-1]
    assert (method, event_id) == ("fill_full_payload", "E1")
    assert updates == {"embed": ob.embed_to_doc(full), "chart_path": "/charts/a.png",
                       "stages": {"render_s": 4.25, "embed_s": 0.5}}


def test_fill_full_without_stages_or_chart_writes_nones_and_no_stages_key():
    repo = MergingRepo()
    ob.stub_alert(PLAN, analysed_at=None, channel_id="42", repo=repo, now=NOW)
    full, mirror = _embeds()
    ob.fill_simple("E1", mirror, repo=repo, now=NOW)
    ob.fill_full("E1", (full, "", PLAN), repo=repo, now=NOW)
    updates = repo.calls[-1][2]
    assert updates["chart_path"] is None and "stages" not in updates


def test_stub_simple_full_keeps_the_analysed_stamp_and_the_simple_embed():
    repo = MergingRepo()
    ob.stub_alert(PLAN, analysed_at=1000.5, channel_id="42", repo=repo, now=NOW)
    full, mirror = _embeds()
    ob.fill_simple("E1", mirror, repo=repo, now=NOW)
    assert repo.payload["analysed_at"] == 1000.5 and repo.payload["full_pending"] is True
    assert repo.payload["embed"] is None
    later = NOW + timedelta(seconds=20)
    other_mirror = ui.push_embed(Kind.SETUP_SIMPLE, "AAPL", "bullish", "Lv5")
    ob.fill_full("E1", (full, "/c/a.png", PLAN, other_mirror), repo=repo, now=later)
    assert repo.payload["analysed_at"] == 1000.5
    assert repo.payload["simple_embed"] == ob.embed_to_doc(mirror)        # never rewritten
    assert repo.payload["embed"] == ob.embed_to_doc(full)
    assert repo.payload["full_pending"] is False
    assert repo.payload["full_ready_at"] == later.isoformat()


def test_fill_full_returns_the_repository_refusal():
    repo = MergingRepo()
    ob.stub_alert(PLAN, analysed_at=None, channel_id="42", repo=repo, now=NOW)
    full, _mirror = _embeds()
    assert ob.fill_full("E1", (full, None, PLAN), repo=repo, now=NOW) is False


def test_fill_alert_is_unchanged_for_the_switch_off_path():
    repo = MergingRepo()
    ob.stub_alert(PLAN, analysed_at=None, channel_id="42", repo=repo, now=NOW)
    full, mirror = _embeds()
    ob.fill_alert("E1", (full, "/c/a.png", PLAN, mirror), repo=repo, now=NOW)
    assert "full_pending" not in repo.payload


# --- EarlySink ---------------------------------------------------------------------

SIMPLE = "simple-embed"
FULL_ALERT = ("full-embed", "chart.png", PLAN, SIMPLE)


@pytest.fixture
def outbox(monkeypatch):
    calls = {"simple": [], "full": [], "result": True, "exc": None}

    def fill_simple(event_id, simple_embed, *, repo=None, now=None):
        if calls["exc"]:
            raise calls["exc"]
        calls["simple"].append((event_id, simple_embed))
        return calls["result"]

    def fill_full(event_id, alert, *, stages=None, repo=None, now=None):
        if calls["exc"]:
            raise calls["exc"]
        calls["full"].append((event_id, alert, stages))
        return calls["result"]

    monkeypatch.setattr(ob, "fill_simple", fill_simple)
    monkeypatch.setattr(ob, "fill_full", fill_full)
    return calls


def test_the_simple_fill_records_a_chartless_entry_and_wakes(outbox):
    wakes = []
    sink = EarlySink("42", wake=lambda: wakes.append(1))
    sink.fill_simple("ev-1", SIMPLE, PLAN)
    assert outbox["simple"] == [("ev-1", SIMPLE)]
    assert sink.posted == [(None, None, PLAN, SIMPLE)] and wakes == [1]


def test_the_full_fill_replaces_its_own_slot_and_passes_the_stages(outbox):
    other = SimpleNamespace(plan_id="plan-xyz", ticker="MSFT")
    sink = EarlySink("42", wake=None)
    sink.fill_simple("ev-1", SIMPLE, PLAN)
    sink.fill_simple("ev-2", "simple-2", other)
    sink.fill_full("ev-1", FULL_ALERT, {"render_s": 3.0})
    assert sink.posted == [FULL_ALERT, (None, None, other, "simple-2")]
    assert outbox["full"] == [("ev-1", FULL_ALERT, {"render_s": 3.0})]


def test_a_full_fill_for_an_unseen_event_is_appended(outbox):
    sink = EarlySink("42", wake=None)
    sink.fill_full("ev-9", FULL_ALERT)
    assert sink.posted == [FULL_ALERT] and outbox["full"] == [("ev-9", FULL_ALERT, None)]


def test_a_simple_fill_on_a_claimed_row_only_logs(outbox, caplog):
    outbox["result"] = False
    sink = EarlySink("42", wake=None)
    with caplog.at_level(logging.WARNING, logger=early_post.log.name):
        sink.fill_simple("ev-1", SIMPLE, PLAN)
    assert sink.posted == [(None, None, PLAN, SIMPLE)]
    assert "already claimed or delivered" in caplog.text


def test_a_full_fill_on_a_row_no_longer_pending_only_logs(outbox, caplog):
    sink = EarlySink("42", wake=None)
    sink.fill_simple("ev-1", SIMPLE, PLAN)
    outbox["result"] = False
    with caplog.at_level(logging.WARNING, logger=early_post.log.name):
        sink.fill_full("ev-1", FULL_ALERT)
    assert sink.posted == [FULL_ALERT] and "no longer waits for its full part" in caplog.text


@pytest.mark.parametrize("method,args", [("fill_simple", ("ev-1", SIMPLE, PLAN)),
                                         ("fill_full", ("ev-1", FULL_ALERT))])
def test_a_storage_error_halts_without_carrying_an_alert(outbox, method, args):
    outbox["exc"] = _db_error()
    sink = EarlySink("42", wake=None)
    with pytest.raises(StoreWriteHalt) as info:
        getattr(sink, method)(*args)
    assert info.value.alerts == [] and "ev-1" in str(info.value)
    assert len(sink.posted) == 1                   # counted once, as `fill` does


@pytest.mark.parametrize("method,args", [("fill_simple", ("ev-1", SIMPLE, PLAN)),
                                         ("fill_full", ("ev-1", FULL_ALERT))])
def test_a_non_halting_error_propagates_unchanged(outbox, method, args):
    outbox["exc"] = ValueError("bad embed")
    with pytest.raises(ValueError, match="bad embed"):
        getattr(EarlySink("42", wake=None), method)(*args)


def test_a_failing_wake_is_swallowed_for_both_fills(outbox):
    def wake():
        raise RuntimeError("loop closed")
    sink = EarlySink("42", wake=wake)
    sink.fill_simple("ev-1", SIMPLE, PLAN)
    sink.fill_full("ev-1", FULL_ALERT)
    assert sink.posted == [FULL_ALERT]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_simple_first_outbox.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.scanning.alert_outbox' has no attribute 'FULL_PENDING'` (and `fill_simple`, `fill_full`, `EarlySink.fill_simple`).

- [ ] **Step 3: Implement the outbox fills**

In `swingbot/core/scanning/alert_outbox.py`, after `_EXTRAS_KEY = "swingbot_push"` add:

```python
FULL_PENDING = "full_pending"   # v273 payload key: simple part stored, full part still to come
STAGES = "stages"               # v273 payload key: the finisher's stage timings for alert.posted
```

After `fill_alert` add:

```python
def fill_simple(event_id: str, simple_embed, *, repo=None, now: datetime | None = None) -> bool:
    """v273 simple-first: store the simple embed on the stub, mark the full part
    pending and make the row due now. The stub is unleased until its hold expires,
    so this goes through ``fill_payload``. False = already claimed or delivered."""
    repo = repo or notify_queue_repo()
    now = now or datetime.now(timezone.utc)
    updates = {"simple_embed": embed_to_doc(simple_embed), FULL_PENDING: True}
    return repo.fill_payload(event_id, updates, now=now)


def fill_full(event_id: str, alert: tuple, *, stages: dict | None = None, repo=None,
              now: datetime | None = None) -> bool:
    """v273 simple-first: store the full embed, chart and stage timings on a row
    whose full part is pending, whatever its lease (``fill_full_payload``). The
    stored simple embed and ``analysed_at`` are never rewritten. False = the row
    was delivered or no longer waits for its full part."""
    repo = repo or notify_queue_repo()
    now = now or datetime.now(timezone.utc)
    updates = {"embed": embed_to_doc(alert[0]), "chart_path": alert[1] or None}
    if stages:
        updates[STAGES] = dict(stages)
    return repo.fill_full_payload(event_id, updates, now=now)
```

Append to the module docstring, after the paragraph that ends "...posts the plan's fallback embed.":

```text
v273 simple-first (ALERT_SIMPLE_FIRST=on) splits the fill: `fill_simple`
stores the simple embed with `full_pending` and makes the row due, the bot posts
the simple mirror and re-holds the row, and `fill_full` adds the full embed,
chart and stage timings later, whatever the row's lease. `fill_alert` stays for
the switch-off path. A row without `full_pending` is a v263 row.
```

- [ ] **Step 4: Implement the sink fills**

In `swingbot/core/scanning/early_post.py`, `EarlySink.__init__` becomes:

```python
    def __init__(self, channel_id, wake: Callable[[], None] | None):
        self.channel_id = channel_id
        self.wake = wake
        self.posted: list[tuple] = []
        self._slots: dict[str, int] = {}     # v273: event id -> its index in `posted`
        self._lock = threading.Lock()        # fill_full runs on the alert-finisher thread
```

After `fill` (before `_wake`) add:

```python
    def fill_simple(self, event_id: str, simple_embed, plan) -> None:
        """v273: store the simple embed on its stub and wake the delivery side.

        `posted` gets a chart-less `(None, None, plan, simple_embed)` entry that
        `fill_full` later replaces. Halt contract as `fill`: a storage error halts
        with no alerts (the stub's hold posts the fallback embed); a claimed or
        delivered row only logs."""
        entry = (None, None, plan, simple_embed)
        try:
            filled = alert_outbox.fill_simple(event_id, simple_embed)
        except Exception as exc:
            self._keep(event_id, entry)
            if write_failure.halts_issuance(exc):
                raise _as_halt(exc, f"alert outbox simple fill for event {event_id} failed",
                               alerts=[]) from exc
            raise
        self._keep(event_id, entry)
        if not filled:
            log.warning("Alert outbox row %s was already claimed or delivered; the simple fill "
                        "is a no-op and the plan's fallback embed posts instead", event_id)
        self._wake()

    def fill_full(self, event_id: str, alert: tuple, stages: dict | None = None) -> None:
        """v273: store the full alert (embed, chart, stage timings) on a row whose
        simple part is stored, and wake the delivery side. Same halt contract."""
        try:
            filled = alert_outbox.fill_full(event_id, alert, stages=stages)
        except Exception as exc:
            self._keep(event_id, alert)
            if write_failure.halts_issuance(exc):
                raise _as_halt(exc, f"alert outbox full fill for event {event_id} failed",
                               alerts=[]) from exc
            raise
        self._keep(event_id, alert)
        if not filled:
            log.warning("Alert outbox row %s no longer waits for its full part; nothing stored "
                        "(already delivered, or its hold posted the fallback)", event_id)
        self._wake()

    def _keep(self, event_id: str, entry: tuple) -> None:
        """Put `entry` in the event's slot of `posted`, appending on first sight."""
        with self._lock:
            slot = self._slots.get(event_id)
            if slot is None:
                self._slots[event_id] = len(self.posted)
                self.posted.append(entry)
            else:
                self.posted[slot] = entry
```

Both `except Exception` handlers re-raise, so the swallowed ratchet needs no new tag. `stub` and `fill` are not touched (switch-off path byte-identical). Update the class docstring line to: `"""`_build_alert`'s sink: the outbox writes (v263 two-phase, v273 simple-first) plus the delivery wake."""`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_simple_first_outbox.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post.py`
Expected: PASS unchanged (no edit to that file).

Run: `python scripts/dev/testrun.py file tests/scanning/test_alert_outbox.py`
Expected: PASS unchanged.

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS (the new handlers re-raise).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/alert_outbox.py swingbot/core/scanning/early_post.py tests/scanning/test_early_simple_first_outbox.py
git commit -m "feat(v273): outbox fill_simple/fill_full and the EarlySink simple-first fills"
```

### Task V273-4: Telemetry: `alert.simple_posted`, `alert.posted` stage fields

**Model:** sonnet — one catalogue row, six nullable fields and a keyword passed through two existing functions.

**Files:**
- Modify: `swingbot/core/infra/event_catalogue.py` (`alert.posted` required set; new `alert.simple_posted` row)
- Modify: `swingbot/commands/scanning/alerts.py` (`POSTED_STAGE_KEYS`; `_signal_clock`; `_signal_to_post_s` delegates; `_emit_alert_posted` and new `_emit_simple_posted` at :246-267; `stages` keyword on `_post_alert` :270 and `_deliver_alert` :294)
- Modify: `tests/infra/test_event_catalogue.py` (`SPEC` dict — it must equal the catalogue exactly)
- Modify: `tests/commands/test_latency_events_v263.py` (`test_the_explicit_stamp_gives_signal_to_post`: exact field dict)
- Modify: `tests/commands/test_latency_events.py` (`test_a_posted_plan_alert_is_one_event_with_the_scan_start_latency`: exact field dict)
- Create: `tests/commands/test_latency_events_v273.py` (suite `commands`)

The two existing latency tests compare the whole `alert.posted` field dict, so the six new required fields (index Handoff 7) must be added to their expected dicts; no other assertion in them changes. They are not on the Global Constraints' byte-identical list (`tests/commands/test_alert_delivery*.py` is, and it is not edited).

**Interfaces:**
- Consumes: existing `alerts._signal_to_post_s`, `scan_events.analysed_at(plan_id)`, `scan_events.seconds_since_scan_start()`, `events.emit(name, **fields)`, `event_catalogue.problem`.
- Produces (V273-6 and V273-7 call these; V273-14's report reads the fields):
  - `event_catalogue.CATALOGUE["alert.simple_posted"] == frozenset({"ticker", "horizon", "direction", "simple_signal_to_post_s", "clamped"})`.
  - `event_catalogue.CATALOGUE["alert.posted"]` gains `render_queue_s`, `render_s`, `render_pickle_s`, `embed_s`, `simple_to_full_s`, `clamped` (all nullable; `clamped` is a bool).
  - `alerts.POSTED_STAGE_KEYS = ("render_queue_s", "render_s", "render_pickle_s", "embed_s", "simple_to_full_s")`.
  - `alerts._signal_clock(plan, analysed_at: float | None) -> tuple[float | None, bool]` — `(seconds, clamped)`: the passed stamp, else the registry's; `(None, False)` with neither; a negative wall-clock difference is `(0.0, True)`.
  - `alerts._emit_alert_posted(plan, *, analysed_at=None, stages: dict | None = None) -> None` — each `POSTED_STAGE_KEYS` key from `stages` (None when absent), `clamped`, and every other `stages` key passed through as an extra field (V273-7 sends `fallback` and `level_mismatch` this way); the five base fields win over a clashing extra.
  - `alerts._emit_simple_posted(plan, *, analysed_at: float | None) -> None` — one `alert.simple_posted`; nothing for a plan-less alert.
  - `alerts._post_alert(..., stages: dict | None = None)` and `alerts._deliver_alert(..., stages: dict | None = None)` — passed through to `_emit_alert_posted`; default None keeps every current caller unchanged.

- [ ] **Step 1: Write the failing tests**

Create `tests/commands/test_latency_events_v273.py`:

```python
"""v273: alert.simple_posted, the alert.posted stage fields and the clamped flag
(spec § Telemetry). No pytest-asyncio in this repo -- coroutines run with asyncio.run()."""
import asyncio
from collections import OrderedDict
from types import SimpleNamespace

import pytest

from swingbot.commands.scanning import alerts
from swingbot.core.infra import event_catalogue, events
from swingbot.core.scanning import scan_events

PLAN = SimpleNamespace(plan_id="v273-p1", ticker="AAPL", horizon_key="2w", direction="bullish")
NULL_STAGES = {"render_queue_s": None, "render_s": None, "render_pickle_s": None,
               "embed_s": None, "simple_to_full_s": None}


@pytest.fixture(autouse=True)
def clean_registry(monkeypatch):
    monkeypatch.setattr(scan_events, "_analysed", OrderedDict())


@pytest.fixture
def emitted(monkeypatch):
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen


@pytest.fixture
def at_1010(monkeypatch):
    monkeypatch.setattr(alerts, "time", SimpleNamespace(time=lambda: 1010.0))
    monkeypatch.setattr(scan_events, "seconds_since_scan_start", lambda now=None: 95.0)


# --- catalogue ---------------------------------------------------------------------

def test_the_simple_posted_row_is_catalogued():
    assert event_catalogue.CATALOGUE["alert.simple_posted"] == frozenset(
        {"ticker", "horizon", "direction", "simple_signal_to_post_s", "clamped"})


def test_alert_posted_requires_the_stage_fields_and_clamped():
    required = event_catalogue.CATALOGUE["alert.posted"]
    assert set(alerts.POSTED_STAGE_KEYS) | {"clamped"} <= required
    assert alerts.POSTED_STAGE_KEYS == ("render_queue_s", "render_s", "render_pickle_s",
                                        "embed_s", "simple_to_full_s")


# --- the signal clock ----------------------------------------------------------------

def test_the_clock_reads_the_passed_stamp(at_1010):
    assert alerts._signal_clock(PLAN, 1000.0) == (10.0, False)


def test_the_clock_falls_back_to_the_registry(at_1010):
    scan_events.note_analysed("v273-p1", 1004.25)
    assert alerts._signal_clock(PLAN, None) == (5.75, False)


def test_no_stamp_is_null_and_not_clamped(at_1010):
    assert alerts._signal_clock(PLAN, None) == (None, False)


def test_a_stepped_back_clock_clamps_to_zero_and_says_so(at_1010):
    assert alerts._signal_clock(PLAN, 1020.0) == (0.0, True)


def test_the_old_helper_still_returns_the_seconds_only(at_1010):
    assert alerts._signal_to_post_s(PLAN, 1020.0) == 0.0
    assert alerts._signal_to_post_s(PLAN, 1000.0) == 10.0


# --- alert.posted --------------------------------------------------------------------

def test_without_stages_every_stage_field_is_null(emitted, at_1010):
    alerts._emit_alert_posted(PLAN, analysed_at=1000.0)
    assert emitted == [("alert.posted", {"ticker": "AAPL", "horizon": "2w", "direction": "bullish",
                                         "signal_to_post_s": 10.0, "scan_start_to_post_s": 95.0,
                                         "clamped": False, **NULL_STAGES})]


def test_the_stages_fill_their_fields_and_missing_ones_stay_null(emitted, at_1010):
    alerts._emit_alert_posted(PLAN, analysed_at=1000.0,
                              stages={"render_s": 4.5, "embed_s": 0.25, "simple_to_full_s": 18.0})
    fields = emitted[0][1]
    assert (fields["render_s"], fields["embed_s"], fields["simple_to_full_s"]) == (4.5, 0.25, 18.0)
    assert fields["render_queue_s"] is None and fields["render_pickle_s"] is None


def test_other_stage_keys_ride_along_as_extras(emitted, at_1010):
    alerts._emit_alert_posted(PLAN, analysed_at=1000.0,
                              stages={"fallback": True, "level_mismatch": False})
    fields = emitted[0][1]
    assert fields["fallback"] is True and fields["level_mismatch"] is False


def test_an_extra_never_overrides_a_base_field(emitted, at_1010):
    alerts._emit_alert_posted(PLAN, analysed_at=1000.0, stages={"ticker": "MSFT", "clamped": True})
    assert emitted[0][1]["ticker"] == "AAPL" and emitted[0][1]["clamped"] is False


def test_a_future_stamp_sets_clamped_on_alert_posted(emitted, at_1010):
    alerts._emit_alert_posted(PLAN, analysed_at=1020.0)
    assert emitted[0][1]["signal_to_post_s"] == 0.0 and emitted[0][1]["clamped"] is True


def test_a_plan_less_full_alert_emits_nothing(emitted, at_1010):
    alerts._emit_alert_posted(None, analysed_at=1000.0, stages={"render_s": 1.0})
    assert emitted == []


# --- alert.simple_posted -------------------------------------------------------------

def test_the_simple_post_emits_its_own_clock(emitted, at_1010):
    alerts._emit_simple_posted(PLAN, analysed_at=1003.5)
    assert emitted == [("alert.simple_posted", {"ticker": "AAPL", "horizon": "2w",
                                                "direction": "bullish",
                                                "simple_signal_to_post_s": 6.5,
                                                "clamped": False})]


def test_the_simple_post_uses_the_registry_and_clamps(emitted, at_1010):
    scan_events.note_analysed("v273-p1", 1012.0)
    alerts._emit_simple_posted(PLAN, analysed_at=None)
    assert emitted[0][1]["simple_signal_to_post_s"] == 0.0 and emitted[0][1]["clamped"] is True


def test_the_simple_post_with_no_stamp_is_null(emitted, at_1010):
    alerts._emit_simple_posted(PLAN, analysed_at=None)
    assert emitted[0][1]["simple_signal_to_post_s"] is None and emitted[0][1]["clamped"] is False


def test_a_plan_less_simple_post_emits_nothing(emitted, at_1010):
    alerts._emit_simple_posted(None, analysed_at=1000.0)
    assert emitted == []


# --- stages through _post_alert and _deliver_alert -----------------------------------

class _Channel:
    def __init__(self):
        self.sent = []

    async def send(self, **kwargs):
        self.sent.append(kwargs)
        return SimpleNamespace(id=1)


class _View:
    def __init__(self, plan_id, author_id=None):
        self.plan_id, self.message = plan_id, None


@pytest.fixture
def quiet_post(monkeypatch):
    monkeypatch.setattr(alerts.ui, "push_kwargs", lambda embed, **kw: {"embed": embed})
    monkeypatch.setattr(alerts, "log_posted", lambda *a, **k: None)


def test_post_alert_hands_the_stages_to_the_event(emitted, at_1010, quiet_post):
    asyncio.run(alerts._post_alert(_Channel(), "EMBED", None, PLAN, True, _View,
                                   analysed_at=1000.0, stages={"render_s": 2.0}))
    assert emitted[0][0] == "alert.posted" and emitted[0][1]["render_s"] == 2.0


def test_post_alert_without_stages_is_unchanged(emitted, at_1010, quiet_post):
    asyncio.run(alerts._post_alert(_Channel(), "EMBED", None, PLAN, False, _View,
                                   analysed_at=1000.0))
    assert {key: emitted[0][1][key] for key in NULL_STAGES} == NULL_STAGES


def test_deliver_alert_passes_the_stages_to_the_post(monkeypatch):
    seen = {}

    async def post(send_to, embed, chart_path, plan, mirrored, view_cls, **kwargs):
        seen.update(kwargs)
        return SimpleNamespace(id=5)

    async def no_mirror(simple_channel, simple_embed, plan):
        return False

    monkeypatch.setattr(alerts, "_post_alert", post)
    monkeypatch.setattr(alerts, "_mirror", no_mirror)
    monkeypatch.setattr(alerts, "_destination", lambda *a: "DEST")
    msg = asyncio.run(alerts._deliver_alert(
        "DEST", ("EMBED", None, PLAN, None), simple_channel=None, firehose_channel=None,
        firehose_id="", route_by_confidence=False, apply_cooldown=False,
        analysed_at=1000.0, mirror_landed=True, stages={"embed_s": 0.5}))
    assert msg.id == 5
    assert seen["stages"] == {"embed_s": 0.5} and seen["analysed_at"] == 1000.0
```

Update `tests/infra/test_event_catalogue.py`: the `SPEC` dict's `alert.posted` row and one new row become

```python
    "alert.posted": {"ticker", "horizon", "direction", "signal_to_post_s", "scan_start_to_post_s",
                     "render_queue_s", "render_s", "render_pickle_s", "embed_s",
                     "simple_to_full_s", "clamped"},                    # v273 stage fields
    "alert.simple_posted": {"ticker", "horizon", "direction", "simple_signal_to_post_s",
                            "clamped"},                                  # v273
```

(the `alert.simple_posted` line goes directly after the `alert.posted` row).

Update `tests/commands/test_latency_events_v263.py::test_the_explicit_stamp_gives_signal_to_post` — its expected list becomes:

```python
    assert emitted == [("alert.posted", {"ticker": "AAPL", "horizon": "2w", "direction": "bullish",
                                         "signal_to_post_s": 10.0, "scan_start_to_post_s": 95.0,
                                         "clamped": False, "render_queue_s": None,
                                         "render_s": None, "render_pickle_s": None,
                                         "embed_s": None, "simple_to_full_s": None})]
```

Update `tests/commands/test_latency_events.py::test_a_posted_plan_alert_is_one_event_with_the_scan_start_latency` — its expected list becomes:

```python
    assert emitted == [("alert.posted", {"ticker": "AAPL", "horizon": "2w",
                                         "direction": "bullish", "signal_to_post_s": None,
                                         "scan_start_to_post_s": 42.5, "clamped": False,
                                         "render_queue_s": None, "render_s": None,
                                         "render_pickle_s": None, "embed_s": None,
                                         "simple_to_full_s": None})]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_latency_events_v273.py`
Expected: FAIL — `AttributeError: module 'swingbot.commands.scanning.alerts' has no attribute 'POSTED_STAGE_KEYS'` and `KeyError: 'alert.simple_posted'`.

- [ ] **Step 3: Extend the catalogue**

In `swingbot/core/infra/event_catalogue.py`, replace the `alert.posted` row and add the new row after it:

```python
    "alert.posted": frozenset({"ticker", "horizon", "direction", "signal_to_post_s",
                               "scan_start_to_post_s",
                               # v273: per-stage timings (monotonic, one process) and the clamp flag
                               "render_queue_s", "render_s", "render_pickle_s", "embed_s",
                               "simple_to_full_s", "clamped"}),
    "alert.simple_posted": frozenset({"ticker", "horizon", "direction",
                                      "simple_signal_to_post_s", "clamped"}),   # v273
```

Add one sentence to the module docstring: `v273 added the alert.posted stage fields and alert.simple_posted (the simple-first post).`

- [ ] **Step 4: Implement the clock, the two emitters and the pass-through**

In `swingbot/commands/scanning/alerts.py`, replace `_signal_to_post_s` and `_emit_alert_posted` (:246-267) with:

```python
#: v273: alert.posted's per-stage timings, measured with time.monotonic() in one
#: process (simple_to_full_s is two time.time() acks in the bot). Null when absent.
POSTED_STAGE_KEYS = ("render_queue_s", "render_s", "render_pickle_s", "embed_s",
                     "simple_to_full_s")


def _signal_clock(plan, analysed_at: float | None) -> tuple[float | None, bool]:
    """(seconds from "frame analysed" to now, clamped). The passed stamp, else the
    registry's, else (None, False). A wall clock that stepped back gives (0.0, True)."""
    at = analysed_at
    if at is None:
        at = scan_events.analysed_at(getattr(plan, "plan_id", None))
    if at is None:
        return None, False
    raw = time.time() - at
    return round(max(0.0, raw), 3), raw < 0


def _signal_to_post_s(plan, analysed_at: float | None) -> float | None:
    """Seconds from "frame analysed" to now: the passed stamp, else the registry's,
    else None. Never negative (a wall clock can step backwards)."""
    return _signal_clock(plan, analysed_at)[0]


def _emit_alert_posted(plan, *, analysed_at: float | None = None,
                       stages: dict | None = None) -> None:
    """One `alert.posted` per full alert Discord accepted. signal_to_post_s is
    frame analysed -> Discord ack (None with no stamp); scan_start_to_post_s is
    time since the last scan started. v273: the POSTED_STAGE_KEYS from `stages`
    (None when absent), `clamped`, and any other `stages` key as an extra field
    (fallback, level_mismatch). Plan-less legacy alerts emit nothing."""
    if plan is None:
        return
    stages = stages or {}
    seconds, clamped = _signal_clock(plan, analysed_at)
    base = {"ticker": getattr(plan, "ticker", None),
            "horizon": getattr(plan, "horizon_key", None),
            "direction": getattr(plan, "direction", None),
            "signal_to_post_s": seconds,
            "scan_start_to_post_s": scan_events.seconds_since_scan_start(),
            "clamped": clamped,
            **{key: stages.get(key) for key in POSTED_STAGE_KEYS}}
    events.emit("alert.posted", **{**stages, **base})


def _emit_simple_posted(plan, *, analysed_at: float | None) -> None:
    """v273: one `alert.simple_posted` per simple-first mirror Discord accepted;
    simple_signal_to_post_s is frame analysed -> that ack. Plan-less: nothing."""
    if plan is None:
        return
    seconds, clamped = _signal_clock(plan, analysed_at)
    events.emit("alert.simple_posted", ticker=getattr(plan, "ticker", None),
                horizon=getattr(plan, "horizon_key", None),
                direction=getattr(plan, "direction", None),
                simple_signal_to_post_s=seconds, clamped=clamped)
```

`{**stages, **base}` puts the extras in and lets every base field win over a clashing stage key.

In `_post_alert`, add the keyword and pass it on — the signature and the emit line become:

```python
async def _post_alert(send_to, embed, chart_path, plan, mirrored: bool, view_cls,
                      *, record_post: bool = False,
                      analysed_at: float | None = None,
                      stages: dict | None = None) -> "discord.Message":
```

```python
    if stages is None:
        _emit_alert_posted(plan, analysed_at=analysed_at)   # v261 call, byte-identical
    else:
        _emit_alert_posted(plan, analysed_at=analysed_at, stages=stages)   # v273 stages
```

The two-branch call keeps the switch-off path calling `_emit_alert_posted` exactly as today: `tests/commands/test_alert_delivery.py` patches it with `lambda plan, analysed_at=None: ...` (its `quiet` fixture and two `_post_alert` tests), and that file is on the byte-identical list. Add a test here that `_post_alert` without `stages` calls the emitter with no `stages` keyword.

Add to its docstring: `stages (v273) carries the simple-first row's stage timings into alert.posted.`

In `_deliver_alert`, add `stages: dict | None = None` after `reraise: bool = False` in the keyword list, add to the docstring paragraph about the outbox sender's keywords: `` `stages` (v273) is handed to `alert.posted`. ``, and change the post call to:

```python
        return await _post_alert(send_to, embed, chart_path, plan, mirrored, PlanActionView,
                                 record_post=apply_cooldown, analysed_at=analysed_at,
                                 stages=stages)
```

No other line in either function changes; `_send_alerts` (the end-of-scan batch) passes no `stages`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_latency_events_v273.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/commands/test_latency_events_v263.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/commands/test_latency_events.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/infra/test_event_catalogue.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery.py`
Expected: PASS unchanged (no edit; its recorder replaces `_deliver_alert`).

Run: `python scripts/dev/complexity_gate.py`
Expected: no new offender (`_emit_alert_posted` has one branch).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/infra/event_catalogue.py swingbot/commands/scanning/alerts.py tests/infra/test_event_catalogue.py tests/commands/test_latency_events_v263.py tests/commands/test_latency_events.py tests/commands/test_latency_events_v273.py
git commit -m "feat(v273): alert.simple_posted and the alert.posted stage fields"
```

