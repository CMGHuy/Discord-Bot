# v273 — Simple-first alerts, part 2: delivery (`REHOLD`, simple phase, full-after-simple phase)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-15-v273-simple-first-alerts-design.md](../specs/2026-12-15-v273-simple-first-alerts-design.md)
**Index:** [2026-12-15-v273-simple-first-alerts_0-index.md](2026-12-15-v273-simple-first-alerts_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff decisions (phase marker `simple_done_at`, marks written by `rehold`, no-simple-channel and failed-simple-post rules) apply to every task below.

Tasks V273-5 → V273-6 → V273-7 are strictly sequential: all three edit `swingbot/commands/scanning/alert_delivery.py`.

No pytest-asyncio in this repo: coroutines run with `asyncio.run()`. Every test file below lands in the `commands` suite (`tests/commands/`).

# Phase 2 — Delivery

### Task V273-5: Delivery: `REHOLD` outcome mapped to `repo.rehold`

**Model:** sonnet — one new outcome string threaded through an existing drain, plus a mechanical count-dict update in two test files.

**Files:**
- Modify: `swingbot/commands/scanning/alert_delivery.py` (three constants under `MIRROR_POSTED` at :55)
- Modify: `swingbot/commands/scanning/lifecycle_delivery.py` (imports :14-20; new `_rehold` after `_reschedule` :85-99; `_deliver_one` :115-127; `deliver_lifecycle_tick` :130-148)
- Modify: `tests/commands/test_lifecycle_delivery.py` (six exact `counts == dict(...)` assertions at :67, :81, :107, :137, :148, :161 gain `reheld=0`)
- Modify: `tests/commands/test_lifecycle_delivery_integration.py` (three exact count dicts at :116, :129, :177 gain `reheld=0`)
- Create: `tests/commands/test_lifecycle_rehold.py` (suite `commands`)

The two existing lifecycle test files compare the tick's whole counts dict, so the new `reheld` key (index, controller notes) must be added to their expected dicts; no other assertion in them changes. They are not on the Global Constraints' byte-identical list. `test_lifecycle_delivery_integration.py` reaches Postgres (CI skips it); run it locally after `/replicate-prod-db`.

**Interfaces:**
- Consumes: V273-1 `config.ALERT_FULL_HOLD_S: int`; V273-2 `NotifyQueueRepository.rehold(self, event_id: str, token: str, *, now: datetime, hold_s: float, updates: dict | None = None, conn=None) -> bool` (owned row: merges `updates`, clears the lease, decrements `attempt_count`, due now when `full_pending` is already False, else at `now + hold_s`; False when not owned). Existing `lifecycle_delivery._acknowledge`, `_reschedule`, `swallowed`.
- Produces (V273-6 returns `REHOLD` and writes `event[REHOLD_UPDATES]`; V273-7 reads `SIMPLE_DONE_AT`):
  - `alert_delivery.REHOLD = "rehold"` — sender outcome: the simple phase posted, the row waits for its full part.
  - `alert_delivery.REHOLD_UPDATES = "rehold_updates"` — key in the **event dict** (not the payload) under which the sender leaves the payload marks `rehold` must write.
  - `alert_delivery.SIMPLE_DONE_AT = "simple_done_at"` — payload key: `time.time()` of the simple phase's ack (index Handoff 1).
  - `lifecycle_delivery._rehold(repo, event, clock) -> str | None` — `"reheld"` once `repo.rehold` committed; None (not counted) on a storage error or a lost lease.
  - `deliver_lifecycle_tick(...)` counts gain `reheld` (always present, 0 by default); the summary log line gains `reheld=%d`.

- [ ] **Step 1: Write the failing tests**

Create `tests/commands/test_lifecycle_rehold.py`:

```python
"""v273: the alert sender's REHOLD outcome (spec § Three-phase outbox). The simple
phase posted, so lifecycle_delivery re-holds the row through repo.rehold -- never
acknowledged (the full alert is still owed), never a failed attempt.

No pytest-asyncio in this repo -- coroutines run with asyncio.run()."""
import asyncio
import logging

import pytest

from swingbot import config
from swingbot.commands.scanning import alert_delivery
from swingbot.commands.scanning import lifecycle_delivery as delivery
from tests.commands.test_lifecycle_delivery import AT, Repo, claimed


class ReholdRepo(Repo):
    """test_lifecycle_delivery's fake, plus the v273 rehold."""

    def __init__(self, events=()):
        super().__init__(events)
        self.reholds = []
        self.rehold_result = True

    def rehold(self, event_id, token, *, now, hold_s, updates=None):
        self.trace.append(("rehold", event_id))
        self.reholds.append(dict(event_id=event_id, token=token, now=now, hold_s=hold_s,
                                 updates=updates))
        if isinstance(self.rehold_result, Exception):
            raise self.rehold_result
        return self.rehold_result


def _alert_row(index=1, attempt=1):
    return {**claimed(index, attempt), "kind": "alert"}


def _rehold_sender(updates):
    """An alert sender that ran the simple phase: marks on the event, REHOLD out."""
    async def send(bot, event):
        if updates is not None:
            event[alert_delivery.REHOLD_UPDATES] = updates
        return alert_delivery.REHOLD
    return send


def _tick(repo, monkeypatch, send):
    monkeypatch.setitem(delivery._SENDERS, "alert", send)
    return asyncio.run(delivery.deliver_lifecycle_tick(object(), repo=repo, now=lambda: AT))


@pytest.fixture(autouse=True)
def hold(monkeypatch):
    monkeypatch.setattr(config, "ALERT_FULL_HOLD_S", 150, raising=False)


def test_the_outcome_and_key_names():
    assert alert_delivery.REHOLD == "rehold"
    assert alert_delivery.REHOLD_UPDATES == "rehold_updates"
    assert alert_delivery.SIMPLE_DONE_AT == "simple_done_at"


def test_a_rehold_outcome_reholds_the_row_with_its_marks_and_never_acknowledges(monkeypatch):
    marks = {alert_delivery.MIRROR_POSTED: True, alert_delivery.SIMPLE_DONE_AT: 1010.0}
    repo = ReholdRepo([_alert_row()])
    counts = _tick(repo, monkeypatch, _rehold_sender(marks))
    assert counts == dict(attempted=1, acknowledged=0, retried=0, blocked=0, reheld=1)
    assert repo.reholds == [dict(event_id="E1", token="token1", now=AT, hold_s=150,
                                 updates=marks)]
    assert repo.acks == [] and repo.retries == []
    assert repo.trace == [("claim", "E1"), ("rehold", "E1"), ("claim", None)]


def test_a_rehold_without_marks_passes_none(monkeypatch):
    repo = ReholdRepo([_alert_row()])
    _tick(repo, monkeypatch, _rehold_sender(None))
    assert repo.reholds[0]["updates"] is None


def test_the_hold_is_read_from_config_at_each_rehold(monkeypatch):
    repo = ReholdRepo([_alert_row()])
    monkeypatch.setattr(config, "ALERT_FULL_HOLD_S", 240, raising=False)
    _tick(repo, monkeypatch, _rehold_sender({}))
    assert repo.reholds[0]["hold_s"] == 240


def test_a_lost_lease_is_logged_as_an_error_and_not_counted(monkeypatch, caplog):
    repo = ReholdRepo([_alert_row(1), _alert_row(2)])
    repo.rehold_result = False
    with caplog.at_level(logging.INFO, logger=delivery.__name__):
        counts = _tick(repo, monkeypatch, _rehold_sender({}))
    assert counts == dict(attempted=2, acknowledged=0, retried=0, blocked=0, reheld=0)
    assert repo.acks == [] and repo.retries == []
    stale = [r for r in caplog.records if "stale_rehold" in r.getMessage()]
    assert len(stale) == 2 and all(r.levelno == logging.ERROR for r in stale)


def test_a_rehold_storage_error_is_swallowed_without_its_details(monkeypatch, caplog):
    repo = ReholdRepo([_alert_row(1), _alert_row(2)])
    repo.rehold_result = RuntimeError("private db password")
    with caplog.at_level(logging.INFO, logger=delivery.__name__):
        counts = _tick(repo, monkeypatch, _rehold_sender({}))
    assert counts == dict(attempted=2, acknowledged=0, retried=0, blocked=0, reheld=0)
    assert len(repo.reholds) == 2          # the second row is still tried
    assert "rehold_storage_failed" in caplog.text
    assert "private db password" not in caplog.text


def test_a_message_id_is_still_acknowledged(monkeypatch):
    async def send(bot, event):
        return "777"

    repo = ReholdRepo([_alert_row()])
    counts = _tick(repo, monkeypatch, send)
    assert counts == dict(attempted=1, acknowledged=1, retried=0, blocked=0, reheld=0)
    assert repo.acks[0][:3] == ("E1", "token1", "777") and repo.reholds == []


def test_the_empty_tick_reports_reheld_zero(monkeypatch, caplog):
    with caplog.at_level(logging.INFO, logger=delivery.__name__):
        counts = _tick(ReholdRepo(), monkeypatch, _rehold_sender({}))
    assert counts == dict(attempted=0, acknowledged=0, retried=0, blocked=0, reheld=0)
    assert "attempted=0 acknowledged=0 retried=0 blocked=0 reheld=0" in caplog.text
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_rehold.py`
Expected: FAIL — `AttributeError: module 'swingbot.commands.scanning.alert_delivery' has no attribute 'REHOLD'` (every test, through `test_the_outcome_and_key_names` and the sender helper).

- [ ] **Step 3: Add the constants to `alert_delivery.py`**

In `swingbot/commands/scanning/alert_delivery.py`, directly after line 55 (`MIRROR_POSTED = "mirror_posted"   # payload key: ...`), insert:

```python
# v273, simple-first rows (ALERT_SIMPLE_FIRST): the simple phase posted and the row
# waits for its full part. `lifecycle_delivery` maps REHOLD to `repo.rehold`, which
# writes the payload marks the sender left in the event dict under REHOLD_UPDATES.
REHOLD = "rehold"
REHOLD_UPDATES = "rehold_updates"   # event-dict key, not a payload key
SIMPLE_DONE_AT = "simple_done_at"   # payload key: time.time() of the simple phase's ack
```

- [ ] **Step 4: Map the outcome in `lifecycle_delivery.py`**

In `swingbot/commands/scanning/lifecycle_delivery.py`:

1. Imports. After `import discord` (line 12) and its blank line, add `from swingbot import config` as the first `swingbot` import, and change line 20 to:

```python
from .alert_delivery import REHOLD, REHOLD_UPDATES, send_alert_event
```

2. Directly after `_reschedule` (ends at line 99), add:

```python
def _rehold(repo, event, clock):
    """v273: the simple phase posted and the row waits for its full part
    (ALERT_FULL_HOLD_S). Not delivered, so not acknowledged; not a failed
    attempt, so `rehold` gives the claim's attempt back. The marks the sender
    left (`REHOLD_UPDATES`) are written under the same owned-row lock."""
    try:
        committed = repo.rehold(event["event_id"], event["lease_token"], now=clock(),
                                hold_s=config.ALERT_FULL_HOLD_S,
                                updates=event.get(REHOLD_UPDATES))
    except Exception as exc:
        swallowed(log, "ops.lifecycle_rehold", exc,
                  "lifecycle delivery event=%s cause=rehold_storage_failed", event["event_id"],
                  level=logging.ERROR)
        return None
    if not committed:
        # The lease ran out under the simple post: the next claim finds the
        # cooldown row the simple phase wrote and holds the full alert.
        log.error("lifecycle delivery event=%s cause=stale_rehold: the simple alert posted "
                  "but the row was not re-held; its full alert may be held", event["event_id"])
        return None
    return "reheld"
```

3. Replace the last line of `_deliver_one` (`return _acknowledge(repo, event, message_id, clock)`, line 127) with:

```python
    if message_id == REHOLD:
        return _rehold(repo, event, clock)
    return _acknowledge(repo, event, message_id, clock)
```

4. In `deliver_lifecycle_tick`, replace the counts line (`counts = dict(attempted=0, acknowledged=0, retried=0, blocked=0)`, line 133) and the `finally` log call with:

```python
    counts = dict(attempted=0, acknowledged=0, retried=0, blocked=0, reheld=0)
```

```python
    finally:
        log.info("lifecycle delivery attempted=%d acknowledged=%d retried=%d blocked=%d "
                 "reheld=%d", counts["attempted"], counts["acknowledged"], counts["retried"],
                 counts["blocked"], counts["reheld"])
```

The swallowed tag `ops.lifecycle_rehold` is new; confirm it is unique: `git grep -n "ops.lifecycle_rehold"` must show only the line above.

- [ ] **Step 5: Add `reheld=0` to the existing exact count dicts**

```bash
sed -i 's/blocked=\([01]\))$/blocked=\1, reheld=0)/' tests/commands/test_lifecycle_delivery.py tests/commands/test_lifecycle_delivery_integration.py
git grep -n "blocked=[01])" -- tests/commands/test_lifecycle_delivery.py tests/commands/test_lifecycle_delivery_integration.py
git grep -c "reheld=0)" -- tests/commands/test_lifecycle_delivery.py tests/commands/test_lifecycle_delivery_integration.py
```

Expected: the first `git grep` prints nothing; the count is `6` for `test_lifecycle_delivery.py` and `3` for the integration file. The log-text assertion at `test_lifecycle_delivery.py:70` (`"attempted=0 acknowledged=0 retried=0 blocked=0" in caplog.text`) is a substring check and stays as it is. `tests/commands/test_manual_close_queue_dual.py:8` builds a fake return value, not an assertion; leave it.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_rehold.py`
Expected: PASS (8 tests).

Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_delivery.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery.py`
Expected: PASS unchanged (byte-identical list; `test_a_claimed_unacked_row_is_resent_once` drives the tick through its own fake `Repo`, which has no `rehold` and never needs one).

Run `/replicate-prod-db` if no sibling task in this session already synced the replica, then:
Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_delivery_integration.py`
Expected: PASS.

Run: `python scripts/dev/complexity_gate.py`
Expected: no new offender (`_deliver_one` 4, `_rehold` 3).

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS (the new handler is tagged; `BASELINE` unchanged).

- [ ] **Step 7: Commit**

```bash
git add swingbot/commands/scanning/alert_delivery.py swingbot/commands/scanning/lifecycle_delivery.py tests/commands/test_lifecycle_rehold.py tests/commands/test_lifecycle_delivery.py tests/commands/test_lifecycle_delivery_integration.py
git commit -m "feat(v273): REHOLD sender outcome re-holds an alert row after its simple post"
```

### Task V273-6: Delivery: the simple phase

**Model:** sonnet — a new branch in one async sender, reusing its existing gates and in-flight guard; the shapes are fixed by the index Handoff.

**Files:**
- Modify: `swingbot/commands/scanning/alert_delivery.py` (imports :28-47; module docstring :1-27; `_send_once` :159-168; `send_alert_event` :171-192; new `_phase`, `_stale_outcome`, `_gates`, `_shielded`, `_send_simple`, `_simple_post`, `_simple_phase`)
- Create: `tests/commands/test_alert_delivery_simple_first.py` (suite `commands`)

A row is in its simple phase when its payload has `full_pending: True` and no `simple_done_at` (index Handoff 1). The phase runs today's first-post gates in today's order (`already_posted` → `_stale_reason` → `suppressed`), posts **only** the simple mirror, records cooldown `posted`, emits `alert.simple_posted`, leaves the payload marks in the event dict under `REHOLD_UPDATES` and returns `REHOLD` (V273-5 turns that into `repo.rehold`). The post and its bookkeeping run inside the same per-plan shielded task as today's full send, so a drain timeout never re-posts it. A row without `full_pending` (v263, or the switch off) takes today's path unchanged: the existing `tests/commands/test_alert_delivery*.py` pass without edits.

Index Handoff 3 and 4, exactly:
- No simple channel configured (or no simple embed stored): nothing is posted, cooldown `posted` is still recorded, `REHOLD` with only `simple_done_at` in the marks; no `alert.simple_posted`. The full post then notifies (V273-7).
- A configured simple channel that refused the post (`alerts._mirror` returned False): `RuntimeError("simple_send_failed")`, so the drain reschedules; no cooldown record, no marks. A retry after the full part landed (`full_pending` False) takes the two-phase path and posts both.

Until V273-7 lands, a row already past its simple phase (`simple_done_at` set) would be held by its own cooldown row; V273-7 adds that branch and must merge before V273-16 releases anything. V273-7b then replaces `already_posted` → `HELD` on a simple-first row with a recovery (controller decision); it rewrites `test_a_plan_already_posted_is_held_before_the_simple_post` below.

**Interfaces:**
- Consumes: V273-3 `alert_outbox.FULL_PENDING = "full_pending"`; V273-4 `alerts._emit_simple_posted(plan, *, analysed_at: float | None) -> None`; V273-5 `alert_delivery.REHOLD`, `REHOLD_UPDATES`, `SIMPLE_DONE_AT`; existing `alerts._mirror(simple_channel, simple_embed, plan) -> bool`, `alerts._simple_alert_channel()`, `cooldown.already_posted`, `cooldown.suppressed`, `cooldown.record(plan, outcome)`, `_stale_reason`, `_forget`, `_IN_FLIGHT`, `embed_from_doc`.
- Produces (V273-7 calls `_phase`, `_stale_outcome`, `_shielded`):
  - `alert_delivery._phase(payload: dict) -> str` — `"full_after_simple"` when `payload.get("simple_done_at") is not None`; else `"simple"` when `payload.get("full_pending") is True`; else `"two_phase"`.
  - `alert_delivery._stale_outcome(plan) -> str | None` — `STALE` (and today's INFO line) for an ended or expired plan, else None.
  - `async alert_delivery._gates(plan) -> str | None` — today's three first-post gates: `HELD`, `STALE` or None (post).
  - `async alert_delivery._shielded(plan_id: str, start) -> object` — runs `start()` (a zero-argument coroutine factory) as one shielded task per plan id; `RuntimeError("alert_in_flight")` while one runs. `_send_once` now delegates to it.
  - `async alert_delivery._send_simple(plan, simple_embed) -> bool` — True once the mirror landed; False with no simple channel or no simple embed; raises `RuntimeError("simple_send_failed")` when a configured channel refused it.
  - `async alert_delivery._simple_phase(bot, event: dict, plan) -> str` — `REHOLD`, with `event[REHOLD_UPDATES]` set to `{SIMPLE_DONE_AT: <time.time() after the ack>}` plus `MIRROR_POSTED: True` when the mirror landed. `bot` is unused (the three phases share one signature).

- [ ] **Step 1: Write the failing tests**

Create `tests/commands/test_alert_delivery_simple_first.py`:

```python
"""v273: the simple phase of a simple-first alert row (spec § Three-phase outbox;
index Handoff 1-4). The phase runs today's first-post gates, posts the simple
mirror only, records cooldown 'posted', emits alert.simple_posted and returns
REHOLD with the payload marks in the event dict.

No pytest-asyncio in this repo -- coroutines run with asyncio.run()."""
import types

import pytest

from swingbot import config
from swingbot.commands.scanning import alert_delivery, alerts, lifecycle_delivery
from swingbot.core.scanning import alert_outbox as ob
from tests.commands.test_alert_delivery import (  # noqa: F401 -- sender is a fixture
    AT, MIRROR, Bot, Chan, Repo, _event, _run, sender,
)

MARKS = {alert_delivery.MIRROR_POSTED: True, alert_delivery.SIMPLE_DONE_AT: 1010.0}


def _simple_row(**over):
    """A stub after fill_simple: simple embed stored, full part pending."""
    event = _event(embed=None, chart=None)
    event["payload"][ob.FULL_PENDING] = True
    event["payload"].update(over)
    return event


@pytest.fixture
def simple(sender, monkeypatch):
    """`sender` (test_alert_delivery) plus a recorded mirror and simple-posted event."""
    sender.update(mirrors=[], emitted=[], mirror_ok=True, channel=Chan())

    async def fake_mirror(channel, embed, plan):
        sender["mirrors"].append((channel, embed, plan))
        return sender["mirror_ok"]

    monkeypatch.setattr(alerts, "_mirror", fake_mirror)
    monkeypatch.setattr(alerts, "_simple_alert_channel", lambda: sender["channel"])
    monkeypatch.setattr(alerts, "_emit_simple_posted",
                        lambda plan, *, analysed_at: sender["emitted"].append(
                            (plan.ticker, analysed_at)))
    monkeypatch.setattr(alert_delivery, "time", types.SimpleNamespace(time=lambda: 1010.0))
    alert_delivery._IN_FLIGHT.clear()
    yield sender
    alert_delivery._IN_FLIGHT.clear()


@pytest.mark.parametrize("payload,phase", [
    ({}, "two_phase"),
    ({"full_pending": False}, "two_phase"),
    ({"mirror_posted": True}, "two_phase"),                       # a v263 retry
    ({"full_pending": True}, "simple"),
    ({"full_pending": True, "mirror_posted": True}, "simple"),    # MIRROR_POSTED marks nothing
    ({"full_pending": True, "simple_done_at": 1010.0}, "full_after_simple"),
    ({"full_pending": False, "simple_done_at": 1010.0}, "full_after_simple"),
])
def test_the_phase_comes_from_full_pending_and_simple_done_at(payload, phase):
    assert alert_delivery._phase(payload) == phase


def test_the_simple_phase_posts_the_mirror_only_records_and_reholds(simple):
    event = _simple_row()
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), event)) == alert_delivery.REHOLD
    [(channel, embed, plan)] = simple["mirrors"]
    assert channel is simple["channel"] and plan is simple["plan"]
    assert embed.to_dict() == MIRROR.to_dict() and embed.push_text == MIRROR.push_text
    assert simple["calls"] == []                       # no full alert yet
    assert simple["recorded"] == ["posted"]
    assert simple["emitted"] == [("AAPL", 1000.5)]
    assert event[alert_delivery.REHOLD_UPDATES] == MARKS
    assert "p-AAPL" not in alert_delivery._IN_FLIGHT


def test_a_plan_already_posted_is_held_before_the_simple_post(simple):
    simple["posts"].posted.add(("AAPL", "p-AAPL"))
    event = _simple_row()
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), event)) == alert_delivery.HELD
    assert simple["mirrors"] == [] and simple["recorded"] == []
    assert alert_delivery.REHOLD_UPDATES not in event


def test_a_cooldown_hold_records_suppressed_and_posts_nothing(simple):
    simple["held"] = True
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), _simple_row())) == alert_delivery.HELD
    assert simple["recorded"] == ["suppressed"] and simple["mirrors"] == []


@pytest.mark.parametrize("status", ["CANCELLED", "CLOSED"])
def test_an_ended_plan_is_stale_before_the_simple_post(simple, status):
    simple["plan"].status = status
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), _simple_row())) == alert_delivery.STALE
    assert simple["mirrors"] == [] and simple["recorded"] == []


def test_a_refused_simple_post_retries_with_nothing_recorded(simple):
    simple["mirror_ok"] = False
    event = _simple_row()
    with pytest.raises(RuntimeError, match="simple_send_failed"):
        _run(alert_delivery.send_alert_event(Bot(Chan()), event))
    assert simple["recorded"] == [] and simple["emitted"] == []
    assert alert_delivery.REHOLD_UPDATES not in event
    assert "p-AAPL" not in alert_delivery._IN_FLIGHT


@pytest.mark.parametrize("channel,stored", [(None, True), ("chan", False)])
def test_no_simple_channel_or_embed_records_and_reholds_without_a_mirror(simple, channel, stored):
    simple["channel"] = Chan() if channel else None
    event = _simple_row() if stored else _simple_row(simple_embed=None)
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), event)) == alert_delivery.REHOLD
    assert simple["mirrors"] == [] and simple["emitted"] == []
    assert simple["recorded"] == ["posted"]
    assert event[alert_delivery.REHOLD_UPDATES] == {alert_delivery.SIMPLE_DONE_AT: 1010.0}


def test_a_plan_in_flight_backs_off_before_the_simple_post(simple):
    alert_delivery._IN_FLIGHT.add("p-AAPL")
    with pytest.raises(RuntimeError, match="alert_in_flight"):
        _run(alert_delivery.send_alert_event(Bot(Chan()), _simple_row()))
    assert simple["mirrors"] == []


def test_a_row_without_full_pending_takes_todays_path(simple):
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), _event())) == "777"
    assert simple["mirrors"] == [] and len(simple["calls"]) == 1
    assert simple["calls"][0][2]["mirror_landed"] is False


class DrainRepo(Repo):
    """test_alert_delivery's fake drain repo, plus the v273 rehold."""

    def __init__(self, events):
        super().__init__(events)
        self.reholds = []

    def rehold(self, event_id, token, *, now, hold_s, updates=None):
        self.reholds.append((event_id, hold_s, updates))
        return True


def _tick(repo):
    return _run(lifecycle_delivery.deliver_lifecycle_tick(Bot(Chan()), repo=repo, now=lambda: AT))


def test_the_drain_reholds_the_row_after_its_simple_post(simple, monkeypatch):
    monkeypatch.setattr(config, "ALERT_FULL_HOLD_S", 120, raising=False)
    repo = DrainRepo([_simple_row()])
    counts = _tick(repo)
    assert counts["reheld"] == 1 and counts["acknowledged"] == 0
    assert repo.reholds == [("E1", 120, MARKS)] and repo.acks == []


def test_a_failed_simple_post_posts_both_once_the_full_part_landed(simple):
    simple["mirror_ok"] = False
    repo = DrainRepo([_simple_row()])
    _tick(repo)
    assert repo.retries == [("E1", "send_failed")] and repo.reholds == []
    simple["mirror_ok"] = True
    landed = _event()                                   # the finisher filled the full part
    landed["payload"][ob.FULL_PENDING] = False
    repo.events.append(landed)
    _tick(repo)
    assert repo.acks == [("E1", "777")]
    [(_, alert, kwargs)] = simple["calls"]
    assert alert[3].to_dict() == MIRROR.to_dict()       # _deliver_alert posts mirror + full
    assert kwargs["mirror_landed"] is False and kwargs["apply_cooldown"] is True
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery_simple_first.py`
Expected: FAIL — `AttributeError: ... alert_delivery has no attribute '_phase'` for the phase table, and `module 'swingbot.commands.scanning.alert_delivery' has no attribute 'time'` from the fixture for the rest.

- [ ] **Step 3: Implement the simple phase**

In `swingbot/commands/scanning/alert_delivery.py`:

1. Imports: add `import time` after `import threading` (line 32), and change line 44 to:

```python
from swingbot.core.scanning.alert_outbox import FULL_PENDING, embed_from_doc
```

2. Module docstring: before its closing `"""` (line 27), add:

```text
- v273, simple-first rows (`full_pending` in the payload, ALERT_SIMPLE_FIRST):
  the first claim runs the gates above, posts only the simple mirror, records
  cooldown 'posted' and returns `REHOLD`; `lifecycle_delivery` re-holds the
  row with the marks the sender left under `REHOLD_UPDATES`. A row without
  `full_pending` is posted exactly as above.
```

3. Directly after `_stale_reason` (ends line 103), add:

```python
def _phase(payload: dict) -> str:
    """Which post a row owes (v273). `simple_done_at` marks a row past its
    simple post; `full_pending` without it is a simple-first row still owing
    its simple post; neither key is a v263 row, posted as it always was.
    MIRROR_POSTED alone marks nothing: a v263 retry sets it too."""
    if payload.get(SIMPLE_DONE_AT) is not None:
        return "full_after_simple"
    if payload.get(FULL_PENDING) is True:
        return "simple"
    return "two_phase"


def _stale_outcome(plan) -> str | None:
    """STALE (logged) for a plan that ended or expired, else None."""
    stale = _stale_reason(plan)
    if stale is None:
        return None
    log.info("alert for %s plan %s not posted: the plan is %s", plan.ticker, plan.plan_id, stale)
    return STALE
```

4. Replace `_send_once` and `send_alert_event` (lines 159-192) with:

```python
async def _shielded(plan_id: str, start):
    """`start()` as one task per plan, shielded from the drain's timeout: a
    send Discord already accepted runs on to its bookkeeping, and until it
    ends the row's retry backs off (`alert_in_flight`) rather than posting
    it a second time."""
    if plan_id in _IN_FLIGHT:
        raise RuntimeError("alert_in_flight")
    _IN_FLIGHT.add(plan_id)
    task = asyncio.ensure_future(start())
    task.add_done_callback(functools.partial(_forget, plan_id))
    return await asyncio.shield(task)


async def _send_once(bot, destination, event: dict, plan):
    """The full send, shielded (`_shielded`); a send that already landed
    records 'posted' even when the drain timed out."""
    return await _shielded(plan.plan_id,
                           functools.partial(_deliver, bot, destination, event, plan))


async def _gates(plan) -> str | None:
    """A first post's gates, in this order: this plan already posted (HELD),
    the plan ended (STALE), the symbol cooldown (HELD, 'suppressed'
    recorded). None = post."""
    if await asyncio.to_thread(cooldown.already_posted, plan):
        return HELD
    stale = _stale_outcome(plan)
    if stale is not None:
        return stale
    if await asyncio.to_thread(cooldown.suppressed, plan):
        await asyncio.to_thread(cooldown.record, plan, "suppressed")
        return HELD
    return None


async def _send_simple(plan, simple_embed) -> bool:
    """v273: the simple mirror alone. True once it landed; False with no simple
    channel or no simple embed (the full alert then notifies). A configured
    channel that refused it raises, so the drain retries the row."""
    channel = alerts._simple_alert_channel()
    if channel is None or simple_embed is None:
        return False
    if not await alerts._mirror(channel, simple_embed, plan):
        raise RuntimeError("simple_send_failed")
    return True


async def _simple_post(plan, payload: dict) -> dict:
    """The simple post and what follows Discord's ack: cooldown 'posted' (the
    first post the partner sees records it) and `alert.simple_posted`.
    Returns the payload marks `rehold` writes."""
    mirrored = await _send_simple(plan, embed_from_doc(payload.get("simple_embed")))
    await asyncio.to_thread(cooldown.record, plan, "posted")
    marks = {SIMPLE_DONE_AT: time.time()}
    if mirrored:
        alerts._emit_simple_posted(plan, analysed_at=payload.get("analysed_at"))
        marks[MIRROR_POSTED] = True
    return marks


async def _simple_phase(bot, event: dict, plan) -> str:
    """v273: a simple-first row's first claim, past its gates. Posts the simple
    alert (shielded, one per plan) and returns REHOLD with the payload marks
    under `REHOLD_UPDATES`. `bot` is unused: the phases share one signature."""
    event[REHOLD_UPDATES] = await _shielded(
        plan.plan_id, functools.partial(_simple_post, plan, event["payload"]))
    return REHOLD


async def send_alert_event(bot, event: dict) -> str:
    """Post one `alert` row; the Discord message id, `HELD`, `STALE`, or
    `REHOLD` after a simple-first row's simple post (v273)."""
    payload = event["payload"]
    plan = await asyncio.to_thread(_load_plan, payload["plan_id"])
    if plan is None:
        raise BlockedDelivery("malformed_payload")
    if plan.plan_id in _IN_FLIGHT:
        raise RuntimeError("alert_in_flight")   # the drain backs off and retries
    gate = await _gates(plan)
    if gate is not None:
        return gate
    if _phase(payload) == "simple":
        return await _simple_phase(bot, event, plan)
    destination = await _resolve_channel(bot, event)
    message = await _send_once(bot, destination, event, plan)
    if message is None:
        raise RuntimeError("alert_send_failed")  # the drain backs off and retries
    return str(message.id)
```

The gates, their order, their log line and their records are today's, moved into `_gates`/`_stale_outcome` unchanged, so the switch-off path is byte-identical in behaviour.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery_simple_first.py`
Expected: PASS (all tests).

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery.py`
Expected: PASS without edits.

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery_retry.py`
Expected: PASS without edits (the in-flight and timed-out-send tests now run through `_shielded`).

Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_rehold.py`
Expected: PASS.

Run: `python scripts/dev/complexity_gate.py`
Expected: no new offender (`send_alert_event` 6, `_gates` 4, every new helper ≤ 3).

- [ ] **Step 5: Commit**

```bash
git add swingbot/commands/scanning/alert_delivery.py tests/commands/test_alert_delivery_simple_first.py
git commit -m "feat(v273): simple phase posts the simple alert first and re-holds the row"
```

### Task V273-7: Delivery: full-after-simple phase, fallback, level mismatch

**Model:** sonnet — the second branch of the same sender, a refactor of `_deliver` into two shared helpers, and a one-line embed extra.

**Files:**
- Modify: `swingbot/commands/scanning/alert_delivery.py` (imports; `_deliver` :134-150 split into `_routing` + `_mapped`; new `_level_mismatch`, `_full_stages`, `_note_full`, `_deliver_full`, `_full_after_simple`; `send_alert_event`)
- Modify: `swingbot/core/scanning/alert_embeds.py` (`build_embed`: set `embed.entry_price = nums["entry"]` before `return embed`, :453)
- Modify: `tests/scanning/test_embeds_v3.py` (one new test at the end; suite `scanning`)
- Create: `tests/commands/test_alert_delivery_full_phase.py` (suite `commands`)

A row whose payload carries `simple_done_at` is past its simple post (index Handoff 1). Its full phase skips the cooldown gates (the simple phase recorded `posted`; re-checking would hold this very alert) and records no cooldown, keeps `_stale_reason`, and posts the full alert with **no simple embed** in the tuple and no simple channel, so no second mirror can ever post. It is silent exactly when the mirror landed (`mirror_landed=bool(MIRROR_POSTED)`); with no simple channel it notifies (index Handoff 3). A row still `full_pending` when its hold expired posts the plan's fallback embed with no chart (`_alert_tuple`'s `embed is None` branch), silent likewise, and is counted `fallback`. A plan that ended between the posts is acknowledged `STALE`; its own lifecycle row (cancelled/closed/expired) is delivered by the same drain, which a test pins (index Handoff 10; no lifecycle code changes).

**Why `alert_embeds.py` is touched (not in the ledger's file list).** The spec's level check compares the full embed's `entry_price` extra with the simple embed's, but today only the simple builders set it (`_legacy_simple_alert` :540 `nums["entry"]`, `execution_embeds.build_ticket_embed` `plan.trigger_price`); `build_embed` leaves it None, so the check would never fire. `build_embed` already computes `nums = plan_numbers_for_display(plan_v2, ...)`, whose `entry` is `plan_v2.trigger_price` with `PLAN_ENGINE_V2=on` and the scenario entry otherwise — the same value each simple branch sets. The extra is read only by `embed_to_doc` and the v227 feed (`record_feed_post`, called for the simple mirror only), so no post changes.

`simple_to_full_s` is `time.time()` at the full post's dispatch minus `simple_done_at` (the simple ack), both in the bot process, clamped at 0; the full ack follows its dispatch by one Discord round trip.

**Interfaces:**
- Consumes: V273-3 `alert_outbox.FULL_PENDING`, `alert_outbox.STAGES = "stages"` (the finisher's `render_queue_s`/`render_s`/`render_pickle_s`/`embed_s`); V273-4 `alerts._deliver_alert(..., stages: dict | None = None)` (extra `stages` keys such as `fallback`, `level_mismatch` are emitted as extra `alert.posted` fields; base fields win); V273-5 `SIMPLE_DONE_AT`; V273-6 `_phase`, `_stale_outcome`, `_shielded`; existing `_alert_tuple`, `_resolve_channel`, `_rejected`, `_note_mirror`, `embed_from_doc`.
- Produces:
  - `alert_delivery._level_mismatch(payload: dict) -> bool` — True when both stored embeds carry an `entry_price` and they differ (`abs_tol=1e-9`); False when either is missing.
  - `alert_delivery._full_stages(payload: dict, *, now: float) -> dict` — `dict(payload["stages"] or {})` plus `simple_to_full_s` (None without `simple_done_at`), `fallback` (`full_pending is True`) and `level_mismatch` (False on a fallback).
  - `async alert_delivery._full_after_simple(bot, event: dict, plan) -> str` — the message id or `STALE`; `RuntimeError("alert_send_failed")` when the post returned None.

- [ ] **Step 1: Write the failing tests**

Create `tests/commands/test_alert_delivery_full_phase.py`:

```python
"""v273: the full phase of a simple-first row (spec § Three-phase outbox, § Error
handling): no cooldown gates, silent full post with no second mirror, the fallback
after the hold, the level-mismatch check and the stage timings.

No pytest-asyncio in this repo -- coroutines run with asyncio.run()."""
import logging
import types

import discord
import pytest

from swingbot.commands.scanning import alert_delivery, alerts, lifecycle_delivery
from swingbot.core import presentation as ui
from swingbot.core.presentation.kinds import Kind
from swingbot.core.scanning import alert_outbox as ob
from swingbot.core.scanning.lifecycle_notifications import BlockedDelivery
from tests.commands.test_alert_delivery import (  # noqa: F401 -- sender is a fixture
    AT, Bot, Chan, Repo, _event, _run, sender,
)

STAGES = {"render_queue_s": 0.1, "render_s": 1.5, "render_pickle_s": 0.02, "embed_s": 0.3}


def _priced(kind, price):
    embed = ui.push_embed(kind, "AAPL", "bullish", "Lv4")
    embed.entry_price = price
    return embed


def _full_row(*, landed=True, mirror=True, full_entry=101.5, simple_entry=101.5, **over):
    """A row past its simple post (simple_done_at 1010.0), its full part landed or not."""
    event = _event(embed=_priced(Kind.SETUP_ALERT, full_entry),
                   simple=_priced(Kind.SETUP_SIMPLE, simple_entry))
    payload = event["payload"]
    payload.update({ob.FULL_PENDING: not landed, alert_delivery.SIMPLE_DONE_AT: 1010.0,
                    ob.STAGES: dict(STAGES)})
    if mirror:
        payload[alert_delivery.MIRROR_POSTED] = True
    if not landed:
        payload.update(embed=None, chart_path=None, **{ob.STAGES: None})
    payload.update(over)
    return event


@pytest.fixture
def full(sender, monkeypatch):
    monkeypatch.setattr(alert_delivery, "time", types.SimpleNamespace(time=lambda: 1012.0))
    alert_delivery._IN_FLIGHT.clear()
    sender["posts"].posted.add(("AAPL", "p-AAPL"))     # the simple phase recorded 'posted'
    yield sender
    alert_delivery._IN_FLIGHT.clear()


def test_the_full_phase_skips_the_cooldown_gates_and_posts_silently(full):
    full["held"] = True                                  # the symbol cooldown is running too
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), _full_row())) == "777"
    [(_, alert, kwargs)] = full["calls"]
    assert alert[0].to_dict() == _priced(Kind.SETUP_ALERT, 101.5).to_dict()
    assert alert[2] is full["plan"] and alert[3] is None          # never a second mirror
    assert kwargs["simple_channel"] is None and kwargs["mirror_landed"] is True
    assert kwargs["apply_cooldown"] is False and kwargs["reraise"] is True
    assert kwargs["analysed_at"] == 1000.5 and "on_mirrored" not in kwargs
    assert kwargs["stages"] == {**STAGES, "simple_to_full_s": 2.0, "fallback": False,
                                "level_mismatch": False}
    assert full["recorded"] == []                        # neither 'suppressed' nor 'posted'


def test_without_a_landed_mirror_the_full_alert_notifies_and_posts_no_mirror(full):
    _run(alert_delivery.send_alert_event(Bot(Chan()), _full_row(mirror=False)))
    [(_, alert, kwargs)] = full["calls"]
    assert kwargs["mirror_landed"] is False and alert[3] is None
    assert kwargs["simple_channel"] is None


def test_an_expired_hold_posts_the_fallback_without_a_chart(full, monkeypatch, caplog):
    monkeypatch.setattr(alert_delivery, "build_strategy_alert_embed", lambda plan: "FALLBACK")
    with caplog.at_level(logging.WARNING, logger=alert_delivery.log.name):
        assert _run(alert_delivery.send_alert_event(Bot(Chan()), _full_row(landed=False))) == "777"
    [(_, alert, kwargs)] = full["calls"]
    assert alert == ("FALLBACK", None, full["plan"], None)
    assert kwargs["mirror_landed"] is True
    assert kwargs["stages"] == {"simple_to_full_s": 2.0, "fallback": True,
                                "level_mismatch": False}
    assert any("fallback" in r.getMessage() and "p-AAPL" in r.getMessage()
               for r in caplog.records)


def test_a_level_mismatch_is_logged_counted_and_still_posted(full, caplog):
    with caplog.at_level(logging.ERROR, logger=alert_delivery.log.name):
        out = _run(alert_delivery.send_alert_event(
            Bot(Chan()), _full_row(full_entry=101.5, simple_entry=101.0)))
    assert out == "777"
    assert full["calls"][0][2]["stages"]["level_mismatch"] is True
    assert any(r.levelno == logging.ERROR and "level_mismatch" in r.getMessage()
               and "p-AAPL" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("status", ["CANCELLED", "CLOSED"])
def test_a_plan_ended_between_the_posts_skips_the_full_post(full, status):
    full["plan"].status = status
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), _full_row())) == alert_delivery.STALE
    assert full["calls"] == [] and full["recorded"] == []


def test_a_plan_in_flight_backs_off(full):
    alert_delivery._IN_FLIGHT.add("p-AAPL")
    with pytest.raises(RuntimeError, match="alert_in_flight"):
        _run(alert_delivery.send_alert_event(Bot(Chan()), _full_row()))


def test_a_failed_full_post_raises_so_the_drain_retries(full):
    full["msg_id"] = None
    with pytest.raises(RuntimeError, match="alert_send_failed"):
        _run(alert_delivery.send_alert_event(Bot(Chan()), _full_row()))
    assert "p-AAPL" not in alert_delivery._IN_FLIGHT


def test_a_rejected_full_post_is_blocked(full, monkeypatch):
    async def refuse(destination, alert, **kwargs):
        raise discord.Forbidden(types.SimpleNamespace(status=403, reason="no"), "denied")

    monkeypatch.setattr(alerts, "_deliver_alert", refuse)
    with pytest.raises(BlockedDelivery) as err:
        _run(alert_delivery.send_alert_event(Bot(Chan()), _full_row()))
    assert err.value.code == "permission_denied"


@pytest.mark.parametrize("full_entry,simple_entry,expected", [
    (101.5, 101.5, False), (101.5, 101.0, True), (None, 101.5, False), (101.5, None, False),
])
def test_level_mismatch_compares_the_stored_entries(full_entry, simple_entry, expected):
    payload = _full_row(full_entry=full_entry, simple_entry=simple_entry)["payload"]
    assert alert_delivery._level_mismatch(payload) is expected


def test_full_stages_without_a_simple_ack_or_stages():
    assert alert_delivery._full_stages({}, now=1012.0) == {
        "simple_to_full_s": None, "fallback": False, "level_mismatch": False}


def test_full_stages_clamp_a_backward_clock_to_zero():
    payload = {alert_delivery.SIMPLE_DONE_AT: 1015.0}
    assert alert_delivery._full_stages(payload, now=1012.0)["simple_to_full_s"] == 0.0


def test_the_plans_lifecycle_message_still_posts_after_a_stale_full_phase(full, monkeypatch):
    """Index Handoff 10: the alert row is acknowledged STALE, and the plan's own
    lifecycle row, queued behind it, is delivered by the same drain."""
    full["plan"].status = "CANCELLED"
    lifecycle = []

    async def send_lifecycle(bot, event):
        lifecycle.append(event["event_id"])
        return "901"

    monkeypatch.setattr(lifecycle_delivery, "send_lifecycle_notification", send_lifecycle)
    transition = dict(event_id="E2", kind="plan_transition", lease_token="tok2",
                      queued_at=AT.isoformat(), attempt_count=1,
                      payload={"plan_id": "p-AAPL", "transition": "CANCELLED"})
    repo = Repo([_full_row(), transition])
    _run(lifecycle_delivery.deliver_lifecycle_tick(Bot(Chan()), repo=repo, now=lambda: AT))
    assert repo.acks == [("E1", alert_delivery.STALE), ("E2", "901")]
    assert lifecycle == ["E2"] and full["calls"] == []
```

Append to `tests/scanning/test_embeds_v3.py`:

```python
@pytest.mark.parametrize("engine", ["off", "on"])
def test_the_full_embed_carries_the_entry_its_simple_embed_speaks(monkeypatch, engine):
    """v273 level check: build_embed sets the entry_price extra the simple builders set."""
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", engine)
    item = make_item(plan_v2=make_plan_v2() if engine == "on" else None)
    full, simple = _build(item), build_simple_alert(item)
    assert full.entry_price is not None and full.entry_price == simple.entry_price
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery_full_phase.py`
Expected: FAIL — the posting tests return `held` (the row takes the first-post gates and `already_posted` holds it); `_level_mismatch` / `_full_stages` raise `AttributeError`.

Run: `python scripts/dev/testrun.py file tests/scanning/test_embeds_v3.py`
Expected: FAIL — `test_the_full_embed_carries_the_entry_its_simple_embed_speaks`: `assert None is not None`.

- [ ] **Step 3: Set the full embed's entry extra**

In `swingbot/core/scanning/alert_embeds.py`, `build_embed`, directly before its final `return embed` (line 453, after the `ui.apply_chrome(...)` call):

```python
    embed.entry_price = nums["entry"]    # v273: the level check compares it with the simple embed's
```

- [ ] **Step 4: Implement the full phase**

In `swingbot/commands/scanning/alert_delivery.py`:

1. Imports: add `import math` after `import logging`, and change the `alert_outbox` import to:

```python
from swingbot.core.scanning.alert_outbox import FULL_PENDING, STAGES, embed_from_doc
```

2. Replace `_deliver` (lines 134-150) with:

```python
def _routing(bot, simple_channel) -> dict:
    """The channel keywords every outbox post hands `_deliver_alert`."""
    firehose_id = getattr(config, "DISCORD_CHANNEL_FIREHOSE_ID", "") or ""
    return dict(simple_channel=simple_channel,
                firehose_channel=bot.get_channel(int(firehose_id)) if firehose_id else None,
                firehose_id=firehose_id, route_by_confidence=True)


async def _mapped(send):
    """Await the post; a Discord refusal no retry can fix becomes BlockedDelivery."""
    try:
        return await send
    except discord.HTTPException as error:
        rejected = _rejected(error)
        if rejected is error:
            raise
        raise rejected from error


async def _deliver(bot, destination, event: dict, plan):
    payload = event["payload"]
    alert = _alert_tuple(payload, plan)
    return await _mapped(alerts._deliver_alert(
        destination, alert, **_routing(bot, alerts._simple_alert_channel()),
        apply_cooldown=True, analysed_at=payload.get("analysed_at"),
        mirror_landed=bool(payload.get(MIRROR_POSTED)),
        on_mirrored=functools.partial(_note_mirror, event["event_id"]), reraise=True))


async def _deliver_full(bot, destination, event: dict, plan, stages: dict):
    """v273: the full alert after its simple post. No simple embed and no simple
    channel (never a second mirror), no cooldown record (the simple phase wrote
    it), silent once the mirror landed."""
    payload = event["payload"]
    embed, chart, _plan, _simple = _alert_tuple(payload, plan)
    return await _mapped(alerts._deliver_alert(
        destination, (embed, chart, plan, None), **_routing(bot, None),
        apply_cooldown=False, analysed_at=payload.get("analysed_at"),
        mirror_landed=bool(payload.get(MIRROR_POSTED)), stages=stages, reraise=True))
```

The two-phase kwargs are exactly today's (`test_a_filled_row_posts_its_stored_embeds_with_the_scheduled_flags` compares them whole), and `_alert_tuple` still runs before `_simple_alert_channel()`.

3. Directly after `_stale_outcome` (added by V273-6), add:

```python
def _level_mismatch(payload: dict) -> bool:
    """v273: the full embed's entry differs from the simple embed's. Both come
    from the one stored plan, so any difference is a defect (pass rule 3).
    False when either embed carries no entry."""
    full = getattr(embed_from_doc(payload.get("embed")), "entry_price", None)
    simple = getattr(embed_from_doc(payload.get("simple_embed")), "entry_price", None)
    if full is None or simple is None:
        return False
    return not math.isclose(float(full), float(simple), rel_tol=0.0, abs_tol=1e-9)


def _full_stages(payload: dict, *, now: float) -> dict:
    """The full post's `alert.posted` stages: the finisher's timings, then
    simple_to_full_s (dispatch minus the simple ack, clamped at 0), fallback
    (the full part never landed within the hold) and level_mismatch."""
    stages = dict(payload.get(STAGES) or {})
    done = payload.get(SIMPLE_DONE_AT)
    stages["simple_to_full_s"] = None if done is None else round(max(0.0, now - float(done)), 3)
    fallback = payload.get(FULL_PENDING) is True
    stages["fallback"] = fallback
    stages["level_mismatch"] = not fallback and _level_mismatch(payload)
    return stages


def _note_full(plan, stages: dict) -> None:
    if stages["fallback"]:
        log.warning("alert for %s plan %s: full part not filled within the hold; "
                    "posting the fallback embed", plan.ticker, plan.plan_id)
    if stages["level_mismatch"]:
        log.error("alert for %s plan %s: level_mismatch -- the full embed's entry differs "
                  "from the simple embed's", plan.ticker, plan.plan_id)
```

4. After `_simple_phase` (added by V273-6), add:

```python
async def _full_after_simple(bot, event: dict, plan) -> str:
    """v273: the full alert of a row whose simple post landed. No cooldown
    gates (the simple phase recorded 'posted'), but an ended plan is STALE:
    its own lifecycle message tells the partner. Still pending once the hold
    expired: the plan's fallback embed, no chart."""
    stale = _stale_outcome(plan)
    if stale is not None:
        return stale
    stages = _full_stages(event["payload"], now=time.time())
    _note_full(plan, stages)
    destination = await _resolve_channel(bot, event)
    message = await _shielded(plan.plan_id, functools.partial(
        _deliver_full, bot, destination, event, plan, stages))
    if message is None:
        raise RuntimeError("alert_send_failed")  # the drain backs off and retries
    return str(message.id)
```

5. In `send_alert_event`, directly after the `_IN_FLIGHT` check and before `gate = await _gates(plan)`, insert:

```python
    if _phase(payload) == "full_after_simple":
        return await _full_after_simple(bot, event, plan)
```

6. Module docstring: extend the v273 bullet V273-6 added with: `The next claim (simple_done_at set) skips the cooldown gates and posts the full alert silent with no second mirror; still pending after the hold, the plan's fallback embed.`

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery_full_phase.py`
Expected: PASS (all tests).

Run: `python scripts/dev/testrun.py file tests/scanning/test_embeds_v3.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery.py`
Expected: PASS without edits.

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery_retry.py`
Expected: PASS without edits.

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery_simple_first.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/scanning/test_alert_outbox.py`
Expected: PASS without edits (a full embed's doc now stores a float `entry_price`; its round-trip tests build their own embeds).

Run: `python scripts/dev/complexity_gate.py`
Expected: no new offender (`send_alert_event` 7, `_full_stages` 3, every other new helper ≤ 3; `build_embed` unchanged).

- [ ] **Step 6: Commit**

```bash
git add swingbot/commands/scanning/alert_delivery.py swingbot/core/scanning/alert_embeds.py tests/scanning/test_embeds_v3.py tests/commands/test_alert_delivery_full_phase.py
git commit -m "feat(v273): full phase posts the full alert silently after the simple one, fallback and level check"
```

### Task V273-7b: Delivery: a simple post whose marks were lost is recovered, never HELD

**Model:** sonnet — one early branch in `send_alert_event` and a two-way helper, pinned by an end-to-end timeout test on the real `_deliver_alert`.

**Files:**
- Modify: `swingbot/commands/scanning/alert_delivery.py` (`_gates` and `send_alert_event` from V273-6/V273-7; new `_recovered_marks`, `_recover_simple`)
- Modify: `tests/commands/test_alert_delivery_simple_first.py` (replace `test_a_plan_already_posted_is_held_before_the_simple_post`, now obsolete)
- Create: `tests/commands/test_alert_delivery_recovery.py` (suite `commands`)

Controller decision (2026-12-15), closing the residual of index Handoff 2. A shielded simple post that outlives the drain's 30 s `wait_for` still records cooldown `posted`, but its marks never reach `rehold`; today's first gate (`already_posted` → `HELD`) would then acknowledge the row and lose its full alert. `cooldown.already_posted(plan)` is per `plan_id` (`alert_posts_repo().posted_for_plan(ticker, plan_id)`, `cooldown.py:52-61`) and only this row posts this plan, so on a **simple-first row** (its payload has the `full_pending` key, True or False, which only `fill_simple` writes; a row with `simple_done_at` already takes the full phase and never reads the cooldown) a `posted` row means: this row's simple post landed and its marks were lost. Such a row is never HELD:

- marks: `simple_done_at` = now; `MIRROR_POSTED: True` when a simple channel is configured and the row stores a simple embed (the only case where `_simple_post` records `posted` after a mirror; otherwise it recorded `posted` with no mirror);
- full part still pending: `REHOLD` with those marks (`rehold` holds the row to `ALERT_FULL_HOLD_S`);
- full part landed (`full_pending` False): the full alert posts at once through `_full_after_simple` on a copy of the payload with the marks merged: silent when the mirror landed, no simple embed (never a second simple post), no cooldown record, `STALE` for an ended plan. The acknowledgement delivers the row, so the marks are never written.

A row without the `full_pending` key (v263, switch off) keeps `already_posted` → `HELD` byte for byte; `already_posted` is still read once, first.

**Interfaces:**
- Consumes: V273-6 `_gates`, `_phase`, `_simple_phase`; V273-7 `_full_after_simple(bot, event, plan) -> str`; V273-5 `REHOLD`, `REHOLD_UPDATES`, `SIMPLE_DONE_AT`; V273-3 `alert_outbox.FULL_PENDING`.
- Produces:
  - `async alert_delivery._gates(plan, posted: bool) -> str | None` — signature change: the caller passes its one `already_posted` read.
  - `alert_delivery._recovered_marks(payload: dict) -> dict`.
  - `async alert_delivery._recover_simple(bot, event: dict, plan) -> str` — `REHOLD` (marks in `event[REHOLD_UPDATES]`) for a pending row; the full alert's message id or `STALE` for a landed one.

- [ ] **Step 1: Write the failing tests**

In `tests/commands/test_alert_delivery_simple_first.py`, replace `test_a_plan_already_posted_is_held_before_the_simple_post` (whole function) with:

```python
@pytest.mark.parametrize("channel,marks", [
    (True, MARKS), (False, {alert_delivery.SIMPLE_DONE_AT: 1010.0})])
def test_a_simple_row_whose_own_post_landed_is_recovered_not_held(simple, channel, marks):
    """Its marks were lost (a simple post that outlived the drain's timeout)."""
    simple["posts"].posted.add(("AAPL", "p-AAPL"))
    simple["channel"] = Chan() if channel else None
    event = _simple_row()
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), event)) == alert_delivery.REHOLD
    assert event[alert_delivery.REHOLD_UPDATES] == marks
    assert simple["mirrors"] == [] and simple["recorded"] == [] and simple["calls"] == []


def test_a_row_without_full_pending_already_posted_is_still_held(simple):
    simple["posts"].posted.add(("AAPL", "p-AAPL"))
    event = _event()
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), event)) == alert_delivery.HELD
    assert simple["calls"] == [] and alert_delivery.REHOLD_UPDATES not in event
```

Create `tests/commands/test_alert_delivery_recovery.py`:

```python
"""v273 controller decision: a simple-first row whose own plan already has a 'posted'
row lost the marks of a simple post that landed (one that outlived the drain's
timeout). It is never HELD, never posts a second simple alert, and posts its full
alert once the full part landed.

No pytest-asyncio in this repo -- coroutines run with asyncio.run()."""
import asyncio

import pytest

from swingbot.commands.scanning import alert_delivery, alerts
from swingbot.core.scanning import alert_outbox as ob
from tests.commands.test_alert_delivery import (  # noqa: F401 -- quiet, sender are fixtures
    Bot, Chan, _event, _run, quiet, sender,
)
from tests.commands.test_alert_delivery_full_phase import full  # noqa: F401 -- fixture
from tests.commands.test_alert_delivery_retry import Slow, live  # noqa: F401 -- fixture
from tests.commands.test_alert_delivery_simple_first import _simple_row


def _landed_row():
    """The finisher filled the full part; the simple phase's marks never reached the row."""
    event = _event()
    event["payload"][ob.FULL_PENDING] = False
    return event


def test_a_landed_row_already_posted_posts_its_full_alert_silently(full):
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), _landed_row())) == "777"
    [(_, alert, kwargs)] = full["calls"]
    assert alert[3] is None and kwargs["simple_channel"] is None     # no second simple post
    assert kwargs["mirror_landed"] is True and kwargs["apply_cooldown"] is False
    assert kwargs["stages"]["simple_to_full_s"] == 0.0
    assert full["recorded"] == []


def test_a_landed_row_without_a_simple_channel_notifies(full, monkeypatch):
    monkeypatch.setattr(alerts, "_simple_alert_channel", lambda: None)
    _run(alert_delivery.send_alert_event(Bot(Chan()), _landed_row()))
    assert full["calls"][0][2]["mirror_landed"] is False


def test_a_landed_row_whose_plan_ended_is_stale(full):
    full["plan"].status = "CANCELLED"
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), _landed_row())) == alert_delivery.STALE
    assert full["calls"] == []


def test_a_pending_row_already_posted_is_reheld_with_its_marks(full):
    event = _simple_row()
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), event)) == alert_delivery.REHOLD
    assert event[alert_delivery.REHOLD_UPDATES] == {
        alert_delivery.MIRROR_POSTED: True, alert_delivery.SIMPLE_DONE_AT: 1012.0}
    assert full["calls"] == []


@pytest.fixture
def recovering(live, monkeypatch):
    """`live` (the real _deliver_alert and _mirror) with both alert events muted."""
    monkeypatch.setattr(alerts, "_emit_alert_posted", lambda plan, **kwargs: None)
    monkeypatch.setattr(alerts, "_emit_simple_posted", lambda plan, **kwargs: None)
    yield live
    alert_delivery._IN_FLIGHT.clear()


def test_a_simple_post_that_outlived_the_timeout_still_gets_its_full_alert_once(recovering):
    simple, dest = Slow(), Chan()
    recovering["simple"] = simple

    async def scenario():
        simple.release = asyncio.Event()
        with pytest.raises(asyncio.TimeoutError):     # the drain gave up; the post runs on
            await asyncio.wait_for(alert_delivery.send_alert_event(Bot(dest), _simple_row()), 0.05)
        simple.release.set()
        for _ in range(200):                          # 'posted' is recorded on a worker thread
            if not alert_delivery._IN_FLIGHT:
                break
            await asyncio.sleep(0.01)
        # the finisher filled the full part; no marks reached the row
        return await asyncio.wait_for(alert_delivery.send_alert_event(Bot(dest), _landed_row()), 1)

    assert asyncio.run(scenario()) == "101"
    assert len(simple.sent) == 1                      # one simple post, never a second
    assert len(dest.sent) == 1 and dest.sent[0]["silent"] is True
    assert recovering["recorded"] == ["posted"]       # the full post records nothing
```

`full` (V273-7) adds the plan's `posted` row and fixes `time.time()` at 1012.0; `sender`'s simple channel is the string `"SIMPLE"`, so the recovered marks carry `MIRROR_POSTED`. `live` (`test_alert_delivery_retry.py`) runs the real `_deliver_alert`/`_mirror` against `Chan` fakes and makes `record(plan, "posted")` visible to `already_posted`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery_recovery.py`
Expected: FAIL — every test gets `held` from `already_posted`.

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery_simple_first.py`
Expected: FAIL — `test_a_simple_row_whose_own_post_landed_is_recovered_not_held` gets `held`.

- [ ] **Step 3: Implement the recovery**

In `swingbot/commands/scanning/alert_delivery.py`:

1. Change `_gates` (V273-6) to take the caller's read:

```python
async def _gates(plan, posted: bool) -> str | None:
    """A first post's gates, in this order: this plan already posted (HELD;
    `posted` is the caller's `already_posted` read), the plan ended (STALE),
    the symbol cooldown (HELD, 'suppressed' recorded). None = post."""
    if posted:
        return HELD
    stale = _stale_outcome(plan)
    if stale is not None:
        return stale
    if await asyncio.to_thread(cooldown.suppressed, plan):
        await asyncio.to_thread(cooldown.record, plan, "suppressed")
        return HELD
    return None
```

2. After `_full_after_simple` (V273-7), add:

```python
def _recovered_marks(payload: dict) -> dict:
    """The marks a landed simple post would have written: `_simple_post`
    records 'posted' after a mirror only when a channel and an embed exist."""
    marks = {SIMPLE_DONE_AT: time.time()}
    if alerts._simple_alert_channel() is not None and payload.get("simple_embed") is not None:
        marks[MIRROR_POSTED] = True
    return marks


async def _recover_simple(bot, event: dict, plan) -> str:
    """v273: a simple-first row whose plan already has a 'posted' row. Only
    this row posts this plan, so its simple post landed and its marks were
    lost (a send that outlived the drain's timeout): never HELD, never a
    second simple post. A pending full part re-holds with the marks; a
    landed one posts at once, as the full phase would."""
    log.warning("alert for %s plan %s: simple post landed without its marks; recovered",
                plan.ticker, plan.plan_id)
    marks = _recovered_marks(event["payload"])
    if event["payload"].get(FULL_PENDING) is True:
        event[REHOLD_UPDATES] = marks
        return REHOLD
    recovered = {**event, "payload": {**event["payload"], **marks}}
    return await _full_after_simple(bot, recovered, plan)
```

3. In `send_alert_event`, replace `gate = await _gates(plan)` (after the `full_after_simple` branch V273-7 inserted) with:

```python
    posted = await asyncio.to_thread(cooldown.already_posted, plan)
    if posted and FULL_PENDING in payload:
        return await _recover_simple(bot, event, plan)
    gate = await _gates(plan, posted)
```

4. Module docstring, v273 bullet: append `A simple-first row whose plan is already posted lost its marks: it is recovered (re-held, or its landed full part posted), never HELD.`

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery_recovery.py`
Expected: PASS (5 tests).

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery_simple_first.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery_full_phase.py`
Expected: PASS (a `simple_done_at` row returns before the cooldown read).

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery.py`
Expected: PASS without edits (`test_a_plan_already_posted_is_held_even_with_the_cooldown_off` has no `full_pending` key).

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery_retry.py`
Expected: PASS without edits (`test_a_timed_out_send_finishes_and_is_never_posted_twice` still ends `HELD`).

Run: `python scripts/dev/complexity_gate.py`
Expected: no new offender (`send_alert_event` 9, `_recover_simple` 2, `_recovered_marks` 3, `_gates` 4).

- [ ] **Step 5: Commit**

```bash
git add swingbot/commands/scanning/alert_delivery.py tests/commands/test_alert_delivery_simple_first.py tests/commands/test_alert_delivery_recovery.py
git commit -m "fix(v273): a simple post whose marks were lost is recovered, never held"
```

