# v276 — Java 25 + Kafka alert dispatcher, part 5: results

**Spec:** [2026-12-16-v276-java-kafka-alert-dispatcher-design.md](../specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md)
**Index:** [2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md](2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md) — Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V276-16..V276-18: the Python half of what comes back. V276-16 puts the
delayed banner on an alert whose hand-off result never arrived (fencing
rule 5) and posts such a row directly, in every mode. V276-17 applies one
`delivery-result.v1` record to the queue and runs the after-post hooks.
V276-18 runs the consumer thread that feeds it, measures its heartbeat and
lag, restarts it from the delivery tick, and passes its health to the claim
filter.

Module abbreviations (index): `LD` = `swingbot/commands/scanning/lifecycle_delivery.py`, `RS` = `swingbot/commands/scanning/kafka_results.py`.

Every test except one is a unit test with fakes (suite `discord`, `tests/commands/`); none needs the database. Coroutines run with `asyncio.run` (no pytest-asyncio). The one real-broker test (V276-18) carries `@pytest.mark.kafka` and the `kafka_bootstrap` fixture, and skips without `KAFKA_TEST_BOOTSTRAP`. Every task verifies with `python scripts/dev/testrun.py file <test>`; no task runs the full suite. The controller commits; the commit steps name the files and message only.

**Contracts from earlier parts these tasks consume** (rely on these names): `notify_queue.HANDED_OFF_AT`, `HELD_UNTIL`, `DIRECT_ONCE`, `MIRROR_POSTED_KEY` (V276-5); `NotifyQueueRepository.get`, `record_delivered`, `record_phase_delivered`, `reschedule_handoff`, `claim_one(..., results_healthy=)` (V276-5/V276-6); `prepared_posts.Prepared`, `PreparedPost`, `MessageRef`, `delay_banner`, `delivery_context` (V276-9); `lifecycle_delivery.prepare_event(bot, event, *, gates=True)` (V276-11), `_mode`, `_ever_handed_off`, `_direct`, `_relay`, `_dispatch`, `_fail` (V276-15b); `kafka_envelope.TOPIC_RESULTS`, `append_shadow_log` (V276-12); `alert_contracts.validate` (V276-4); `config.ALERT_HELD_MAX_S`, `KAFKA_BOOTSTRAP` (V276-1); v273's `config.ALERT_FULL_HOLD_S`.

**Swallowed-error tags** use an area `TAG_RE` accepts (`scan|marketdata|earnings|runstate|ops|infra`, `tests/infra/test_swallowed_ratchet.py:45`), so this part tags `ops.<name>`, as parts 3 and 4 do. Each new tag is checked unique with `git grep -n`.

# Phase 5 — Results

### Task V276-16: Held rows: the delayed banner after `ALERT_HELD_MAX_S`

**Model:** sonnet — one predicate and one branch in the tick, pinned by tests through the real delivery tick and the V276-8 capture harness.

**Files:**
- Modify: `swingbot/commands/scanning/lifecycle_delivery.py` (imports; new `_parse_instant`, `_held_over`, `_delay_minutes` before `_direct`; `_direct`; `_dispatch`)
- Create: `tests/commands/test_lifecycle_delivery_held.py` (suite `discord`)

**Interfaces:**
- Consumes: `notify_queue.HANDED_OFF_AT`, `HELD_UNTIL` (V276-5); `prepared_posts.delay_banner`, `delivery_context`, `nonce_for` (V276-9); `lifecycle_delivery._direct`, `_relay`, `_shadow`, `_dispatch`, `_ever_handed_off` (V276-15b); `config.ALERT_HELD_MAX_S` (V276-1); `tests/commands/delivery_capture.py` (`_Trace`, `CaptureChannel`, `CaptureBot`, `CaptureRepo`, `_patch`, `_row`, `LAST_SENDS`, `digest`, `MAIN_ID`, `NOTICE_ID`, `STATUS_ID`; V276-8); `alert_delivery.STALE`, `_load_plan`.
- Produces (ledger, final):
  - `lifecycle_delivery._delay_minutes(event: dict, now: datetime) -> int | None`. It returns `max(1, int(elapsed // 60))`, where `elapsed = now - payload handed_off_at`, when the row is an `alert`, is still held (`_held_over`), and `elapsed >= config.ALERT_HELD_MAX_S`. Otherwise it returns None.
  - private `_held_over(event) -> bool`: the payload's `held_until` is not None. The hand-off's result was never applied, because `reschedule_handoff` and `record_phase_delivered` drop the key and `record_delivered` ends the row.
  - private `_parse_instant(value) -> datetime | None`: an aware UTC datetime, or None for a missing or unreadable value. A naive value is read as UTC.

**Decisions this task pins:**
- **Banner condition** (Global Constraints, Delay banner): an `alert` row only, and only while it is still held. A row whose hand-off result was applied (a `retryable` result rescheduled it with backoff) is not "held", so a 300 s backoff never puts the banner on a re-post. `elapsed` counts from the payload's `handed_off_at`, which is the last hand-off.
- **Who posts a held row:** the bot, directly, in every mode. Before this task, a `java` tick sent a reclaimed handed-off row back to `relay_one`, which handed it off again with a fresh `held_until`. A dispatcher that is down would then be fed the same row every 35 s and never post it, against the error table's "Dispatcher down → rows reclaimed at ~35 s, posted with the same nonces". `_dispatch` now posts a row with `_held_over(event)` directly in `java` mode too, always with the envelope's nonces. Below `ALERT_HELD_MAX_S` it carries no banner. At or above that limit it carries the banner. The claim filter (V276-6, V276-18) already keeps such a row unclaimed until `lease_until` while the result consumer is healthy, and until `held_until` while it is not. So the bot posts it only once Java's deadline + 15 s has passed, or once the 300 s bound has run out.
- **Gates still run first:** `_direct` → `_deliver_one` → `send_alert_event`, whose gates call `cooldown.already_posted` and `_stale_reason` on the plan loaded now (fencing rule 5). An ended or expired plan is acknowledged `STALE` and posts nothing. The banner is only the delivery context's value, and `send_post` applies it to the posts that actually go out.
- One WARNING per banner row: `lifecycle delivery event=%s held %d min: a direct post carries the delayed banner`.

- [ ] **Step 1: Write the failing tests**

Create `tests/commands/test_lifecycle_delivery_held.py`:

```python
"""v276 fencing rule 5: a handed-off alert whose result never arrived is posted by
the bot with the envelope's nonces, and with the delayed banner once
ALERT_HELD_MAX_S has passed; the gates (cooldown, _stale_reason) run first.
No pytest-asyncio here -- coroutines run with asyncio.run()."""
import asyncio
import logging
import types
from datetime import datetime, timedelta, timezone

import pytest

from swingbot import config
from swingbot.commands.scanning import alert_delivery
from swingbot.commands.scanning import kafka_relay as relay
from swingbot.commands.scanning import lifecycle_delivery as delivery
from swingbot.commands.scanning.prepared_posts import delay_banner, nonce_for
from swingbot.core.db.repositories.notify_queue import HANDED_OFF_AT, HELD_UNTIL
from swingbot.core.planning.plan_types import PlanStatus
from tests.commands import delivery_capture as cap
from tests.commands.test_alert_delivery import _plan

NOW = datetime(2026, 12, 16, 15, 0, tzinfo=timezone.utc)
ROLE_OF_CHANNEL = {"simple": "mirror", "main": "full", "lifecycle": "single"}


@pytest.fixture(autouse=True)
def held_max(monkeypatch):
    monkeypatch.setattr(config, "ALERT_HELD_MAX_S", 300, raising=False)


def _held(event, *, seconds_ago, held=True):
    handed = NOW - timedelta(seconds=seconds_ago)
    event["payload"][HANDED_OFF_AT] = handed.isoformat()
    if held:
        event["payload"][HELD_UNTIL] = (handed + timedelta(seconds=300)).isoformat()
    return event


def _alert(**kwargs):
    return _held(cap._row("two_phase"), **kwargs)


def _relay_calls(monkeypatch):
    calls = []

    async def relay_one(bot, repo, event, clock, **_):
        calls.append(event["event_id"])
        return relay.HANDED_OFF

    monkeypatch.setattr(relay, "relay_one", relay_one)
    return calls


def _tick(monkeypatch, row, *, mode="python", plan=None):
    """One real delivery tick over `row` through the V276-8 capture harness."""
    trace, ids = cap._Trace(), iter(range(900001, 900100))
    main = cap.CaptureChannel("main", cap.MAIN_ID, trace, ids)
    simple = cap.CaptureChannel("simple", 9, trace, ids)
    notices = {cid: cap.CaptureChannel("lifecycle", cid, trace, ids)
               for cid in (cap.NOTICE_ID, cap.STATUS_ID)}
    bot = cap.CaptureBot({cap.MAIN_ID: main, **notices}, trace)
    cap._patch(monkeypatch, "two_phase", trace, bot, simple)
    monkeypatch.setattr(config, "ALERT_DELIVERY", mode)
    if plan is not None:
        monkeypatch.setattr(alert_delivery, "_load_plan", lambda plan_id: plan)
    cap.LAST_SENDS.clear()
    asyncio.run(delivery.deliver_lifecycle_tick(bot, repo=cap.CaptureRepo(row, trace),
                                                now=lambda: NOW))
    return trace, list(cap.LAST_SENDS)


def _first_line(sent):
    return (sent.get("content") or "").split("\n", 1)[0]


@pytest.mark.parametrize("seconds_ago, minutes", [(0, None), (299, None), (300, 5),
                                                  (359, 5), (754, 12)])
def test_delay_minutes_counts_from_the_hand_off(seconds_ago, minutes):
    assert delivery._delay_minutes(_alert(seconds_ago=seconds_ago), NOW) == minutes


def test_the_threshold_is_the_config_value(monkeypatch):
    monkeypatch.setattr(config, "ALERT_HELD_MAX_S", 120)
    assert delivery._delay_minutes(_alert(seconds_ago=120), NOW) == 2
    assert delivery._delay_minutes(_alert(seconds_ago=119), NOW) is None


@pytest.mark.parametrize("payload", [{}, {HANDED_OFF_AT: None, HELD_UNTIL: None},
                                     {HANDED_OFF_AT: "yesterday", HELD_UNTIL: "x"},
                                     {HELD_UNTIL: NOW.isoformat()}])
def test_no_banner_without_a_readable_hand_off(payload):
    event = cap._row("two_phase")
    event["payload"].update(payload)
    assert delivery._delay_minutes(event, NOW) is None


def test_a_naive_hand_off_time_is_read_as_utc():
    event = _alert(seconds_ago=600)
    event["payload"][HANDED_OFF_AT] = (NOW - timedelta(seconds=600)).replace(tzinfo=None).isoformat()
    assert delivery._delay_minutes(event, NOW) == 10


def test_no_banner_once_the_hand_off_result_was_applied():
    assert delivery._held_over(_alert(seconds_ago=900, held=False)) is False
    assert delivery._delay_minutes(_alert(seconds_ago=900, held=False), NOW) is None


def test_no_banner_on_a_lifecycle_row():
    assert delivery._delay_minutes(_held(cap._row("plan_transition"), seconds_ago=900), NOW) is None


def test_a_held_alert_posts_both_parts_with_the_banner_and_its_nonces(monkeypatch, caplog):
    row = _alert(seconds_ago=360)
    trace, sends = _tick(monkeypatch, row)
    assert [channel for channel, _ in sends] == ["simple", "main"]
    for channel, sent in sends:
        assert _first_line(sent) == delay_banner(6)
        assert sent["nonce"] == nonce_for(row["event_id"], ROLE_OF_CHANNEL[channel])
    assert trace[-1][:2] == ["hook", "repo.acknowledge"]
    assert f"event={row['event_id']} held 6 min" in caplog.text


def test_below_the_threshold_a_held_alert_posts_with_nonces_and_no_banner(monkeypatch):
    row = _alert(seconds_ago=299)
    _trace, sends = _tick(monkeypatch, row)
    assert len(sends) == 2
    assert not any(_first_line(sent).startswith("⚠ Delayed") for _, sent in sends)
    assert all("nonce" in sent for _, sent in sends)


def test_an_ended_plan_is_withheld_never_posted_with_a_banner(monkeypatch):
    row = _alert(seconds_ago=900)
    ended = types.SimpleNamespace(**vars(_plan("AAPL")), status=PlanStatus.CANCELLED)
    trace, sends = _tick(monkeypatch, row, plan=ended)
    assert sends == []
    assert trace[-1] == ["hook", "repo.acknowledge",
                         cap.digest([row["event_id"], alert_delivery.STALE])]


def test_a_held_lifecycle_row_posts_with_its_nonce_and_no_banner(monkeypatch):
    row = _held(cap._row("plan_transition"), seconds_ago=900)
    _trace, sends = _tick(monkeypatch, row)
    [(channel, sent)] = sends
    assert channel == "lifecycle" and not _first_line(sent).startswith("⚠ Delayed")
    assert sent["nonce"] == nonce_for(row["event_id"], "single")


@pytest.mark.parametrize("seconds_ago, banner", [(40, None), (400, delay_banner(6))])
def test_java_mode_posts_a_held_row_directly(monkeypatch, seconds_ago, banner):
    calls = _relay_calls(monkeypatch)
    row = _alert(seconds_ago=seconds_ago)
    _trace, sends = _tick(monkeypatch, row, mode="java")
    assert calls == [] and len(sends) == 2
    assert all("nonce" in sent for _, sent in sends)
    assert all((_first_line(sent) == banner) is (banner is not None) for _, sent in sends)


@pytest.mark.parametrize("row", [cap._row("two_phase"), _alert(seconds_ago=900, held=False)],
                         ids=["fresh", "result_applied"])
def test_java_mode_still_relays_a_row_that_is_not_held(monkeypatch, row):
    calls = _relay_calls(monkeypatch)
    _trace, sends = _tick(monkeypatch, row, mode="java")
    assert calls == [row["event_id"]] and sends == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_delivery_held.py`
Expected: FAIL — `AttributeError: module 'swingbot.commands.scanning.lifecycle_delivery' has no attribute '_delay_minutes'` (and `_held_over`). The java-mode held test fails because `relay_one` is called.

- [ ] **Step 3: Implement in `swingbot/commands/scanning/lifecycle_delivery.py`**

Imports: extend the `notify_queue` import to `DIRECT_ONCE, HANDED_OFF_AT, HELD_UNTIL, notify_queue_repo`. `config` is imported already (v273).

Before `_direct`:

```python
def _parse_instant(value) -> datetime | None:
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)


def _held_over(event) -> bool:
    """v276: the row's hand-off result was never applied (every write that applies
    one drops `held_until`), so Java may or may not have posted it."""
    return (event.get("payload") or {}).get(HELD_UNTIL) is not None


def _delay_minutes(event, now: datetime) -> int | None:
    """v276 fencing rule 5: minutes since the hand-off of a still-held `alert`
    row, once that reaches ALERT_HELD_MAX_S; None otherwise (no banner)."""
    if event.get("kind") != "alert" or not _held_over(event):
        return None
    handed = _parse_instant(event["payload"].get(HANDED_OFF_AT))
    if handed is None:
        return None
    elapsed = (now - handed).total_seconds()
    if elapsed < config.ALERT_HELD_MAX_S:
        return None
    return max(1, int(elapsed // 60))
```

`_direct` gains the banner (signature unchanged):

```python
async def _direct(bot, repo, event, clock, *, use_nonces: bool, sent: list | None = None):
    minutes = _delay_minutes(event, clock())
    banner = None if minutes is None else prepared_posts.delay_banner(minutes)
    if banner is not None:
        log.warning("lifecycle delivery event=%s held %d min: a direct post carries the "
                    "delayed banner", event["event_id"], minutes)
    with prepared_posts.delivery_context(event_id=event["event_id"], use_nonces=use_nonces,
                                         banner=banner, sent=sent):
        return await _deliver_one(bot, repo, event, clock)
```

`_dispatch` (a held row never goes back to `relay_one`):

```python
async def _dispatch(bot, repo, event, clock, mode):
    if mode == "java" and not _held_over(event):
        return await _relay(bot, repo, event, clock)
    if mode == "shadow":
        return await _shadow(bot, repo, event, clock)
    return await _direct(bot, repo, event, clock, use_nonces=_ever_handed_off(event))
```

A held row always has `handed_off_at`, so `_ever_handed_off` gives it its nonces in every mode. `except (TypeError, ValueError)` is not `except Exception`, so the swallowed ratchet does not apply.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_delivery_held.py`
Expected: PASS (21 tests).

Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_delivery_modes.py`, then `tests/commands/test_delivery_characterisation.py`
Expected: PASS each. Their rows carry no `held_until`, so the relay branch and the golden are unchanged.

Run: `python scripts/dev/complexity_gate.py`
Expected: nothing reported for `lifecycle_delivery.py`.

- [ ] **Step 5: Commit**

```bash
git add swingbot/commands/scanning/lifecycle_delivery.py tests/commands/test_lifecycle_delivery_held.py
git commit -m "feat(v276): held rows post directly, with the delayed banner after ALERT_HELD_MAX_S"
```

### Task V276-17: `apply_result`: every result kind and phase

**Model:** opus — applies another process's outcome to the queue; a wrong branch runs a hook twice or leaves a delivered alert looking undelivered.

First half of ledger row V276-17 (split at the 20 KB cap): validation, shadow results, duplicates and the three `delivered` phases with their hooks. V276-17b adds `partial`, `retryable`, `expired` and `rejected` to the same module.

**Files:**
- Create: `swingbot/commands/scanning/kafka_results.py`
- Create: `tests/commands/test_kafka_results_apply.py` (suite `discord`)

**Interfaces:**
- Consumes: `NotifyQueueRepository.get`, `record_delivered`, `record_phase_delivered` (V276-5/V276-6); `lifecycle_delivery.prepare_event(bot, event, *, gates=False)` (V276-11); `prepared_posts.MessageRef`, `Prepared`, `PreparedPost` (V276-9); `kafka_envelope.append_shadow_log`, `SHADOW_LOG` (V276-12); `alert_contracts.validate` (V276-4); v273 `config.ALERT_FULL_HOLD_S`.
- Produces (ledger, final):
  - `kafka_results.RESULT_KINDS = ("delivered", "partial", "retryable", "expired", "rejected")`.
  - `kafka_results.OUTCOMES = ("delivered", "phase_delivered", "duplicate", "rescheduled", "direct_once", "stale_token", "shadow_logged", "invalid")`.
  - `async kafka_results.apply_result(bot, repo, result: dict, *, now: datetime) -> str` — one of `OUTCOMES`. It raises only what the repository raises (a storage error), so V276-18 leaves the offset uncommitted and retries the record.
  - a shadow result appends `{"type": "shadow_result", **result}` to `kafka_envelope.SHADOW_LOG` and touches nothing else (V276-43 reads it).
  - private, consumed by V276-17b: `async _prepare(bot, event)` (imports `prepare_event` from `.lifecycle_delivery` **inside the call**, because V276-18 makes `lifecycle_delivery` import this module; tests patch `kafka_results._prepare`), `async _rebuild(bot, row) -> Prepared | None`, `async _run_hooks(prepared, result) -> None`, `async _apply_live(bot, repo, result, now) -> str`.
  - one INFO line per record: `kafka_results event=<id> kind=<kind> phase=<phase> outcome=<outcome>`.

**Decisions this task pins:**
- **Order:** read the row, then rebuild its posts with `prepare_event(gates=False)`, then the write, then the hooks. The rebuild uses the row **before** the write, because `record_phase_delivered` changes the row's phase. The hooks run only when the write returned True. A record replayed after a crash between the write and the offset commit therefore runs no hook twice, and neither does a late `delivered` after a direct re-post (Review Focus). Both cases return `duplicate`.
- **`duplicate` without a write:** the row is gone (pruned), or it already has `delivered_at`. Neither is rebuilt.
- **`delivered`:** phase `simple` → `record_phase_delivered(ids, hold_s=config.ALERT_FULL_HOLD_S)` → `phase_delivered`. Phase `single` or `full` → `record_delivered(ids)` → `delivered`. `ids` are the result's `message_id`s in post order. The lease is ignored (fencing rule 4). A `delivered` record with no posts is `invalid`.
- **Hooks:** each rebuilt post that has an `after` is called with the landed post of the same `role`, as `after(MessageRef(int(channel_id), int(message_id)), acked_at_epoch)`. A post with `already_posted_message_id` is skipped, because its hook ran when it landed (V276-17b). If the rebuilt phase differs from the result's phase, every hook is skipped with WARNING `cause=phase_mismatch`. A rebuild that raises, or returns a gate string, is swallowed as `ops.kafka_result_rebuild` and the write still happens. A hook that raises is swallowed as `ops.kafka_result_hook`, and the next hook still runs.
- **Invalid:** a record that fails `delivery-result.v1` (a snowflake sent as a JSON number, an unknown kind, a missing key, a non-object) is logged WARNING `kafka_results invalid result event=%s cause=%s` and touches nothing. The consumer commits it (V276-18): retrying a malformed record can never succeed.
- Repository calls run through `asyncio.to_thread`, because `apply_result` runs on the bot's event loop (V276-18 schedules it there).
- Until V276-17b lands, `_apply_live` raises `NotImplementedError(kind)` for the four non-delivered kinds. No caller exists before V276-18.

- [ ] **Step 1: Write the failing tests**

Create `tests/commands/test_kafka_results_apply.py`:

```python
"""v276: one delivery-result.v1 record applied to the queue (spec § Python side,
result table; § Fencing rule 4). A fake repository and a patched _prepare: no
broker, no database. Coroutines run with asyncio.run()."""
import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from swingbot import config
from swingbot.commands.scanning import kafka_envelope as env
from swingbot.commands.scanning import kafka_results as results
from swingbot.commands.scanning.prepared_posts import MessageRef, Prepared, PreparedPost

NOW = datetime(2026, 12, 16, 15, 0, 30, tzinfo=timezone.utc)
T = "2026-12-16T15:00:00Z"
ACK1, ACK2 = "2026-12-16T15:00:01.250Z", "2026-12-16T15:00:02.500Z"
EPOCH1 = datetime(2026, 12, 16, 15, 0, 1, 250000, tzinfo=timezone.utc).timestamp()
EPOCH2 = datetime(2026, 12, 16, 15, 0, 2, 500000, tzinfo=timezone.utc).timestamp()


def _posted(role, message_id, acked_at=ACK1, channel_id="111"):
    return {"role": role, "channel_id": channel_id, "message_id": message_id,
            "acked_at": acked_at, "digest": "a" * 64}


BOTH = [_posted("mirror", "501"), _posted("full", "502", ACK2, "222")]


def _result(kind="delivered", phase="single", posts=None, **over):
    doc = {"schema_version": 1, "event_id": "E1", "plan_id": "p-AAPL", "lease_token": "tok",
           "phase": phase, "shadow": False, "kind": kind,
           "posts": list(BOTH) if posts is None else posts, "handed_off_at": T,
           "completed_at": T, "error": None, "retry_after_s": None, "reason": None}
    return {**doc, **over}


def _row(kind="alert", attempt_count=1, **payload):
    return {"event_id": "E1", "kind": kind, "lease_token": "tok",
            "attempt_count": attempt_count, "delivered_at": None,
            "payload": {"plan_id": "p-AAPL", **payload}}


class Repo:
    def __init__(self, row=None, *, write_ok=True):
        self.row, self.write_ok, self.calls = row, write_ok, []

    def get(self, event_id):
        self.calls.append(("get", event_id))
        return self.row

    def record_delivered(self, event_id, message_ids, *, now):
        self.calls.append(("record_delivered", event_id, list(message_ids), now))
        return self.write_ok

    def record_phase_delivered(self, event_id, message_ids, *, now, hold_s):
        self.calls.append(("record_phase_delivered", event_id, list(message_ids), now, hold_s))
        return self.write_ok

    def reschedule_handoff(self, event_id, token, *, now, delay_s, error_code,
                           direct_once=False, updates=None):
        self.calls.append(("reschedule_handoff", event_id, token, delay_s, error_code,
                           direct_once, updates))
        return self.write_ok

    def writes(self):
        return [call for call in self.calls if call[0] != "get"]


@pytest.fixture
def rebuilt(monkeypatch):
    """Patches kafka_results._prepare; records the rows it saw and the hooks run."""
    state = SimpleNamespace(phase="single", posts=None, error=None, seen=[], hooks=[])

    def post(role, *, echoed=None, fails=False, after=True):
        async def hook(ref, acked_at):
            state.hooks.append((role, ref, acked_at))
            if fails:
                raise RuntimeError("hook broke")
        return PreparedPost(role=role, channel=SimpleNamespace(), channel_id=0, kwargs={},
                            after=hook if after else None, already_posted_message_id=echoed)

    async def prepare(bot, event):
        state.seen.append(json.loads(json.dumps(event)))
        if state.error is not None:
            raise state.error
        posts = [post("mirror"), post("full")] if state.posts is None else state.posts
        return Prepared(event=event, phase=state.phase, posts=posts)

    state.post = post
    monkeypatch.setattr(results, "_prepare", prepare)
    monkeypatch.setattr(config, "ALERT_FULL_HOLD_S", 150, raising=False)
    return state


def _apply(repo, result):
    return asyncio.run(results.apply_result(None, repo, result, now=NOW))


def test_the_kinds_and_outcomes():
    assert results.RESULT_KINDS == ("delivered", "partial", "retryable", "expired", "rejected")
    assert results.OUTCOMES == ("delivered", "phase_delivered", "duplicate", "rescheduled",
                                "direct_once", "stale_token", "shadow_logged", "invalid")


def test_delivered_records_every_id_then_runs_the_hooks_in_order(rebuilt, caplog):
    caplog.set_level("INFO")
    repo = Repo(_row())
    assert _apply(repo, _result()) == "delivered"
    assert repo.writes() == [("record_delivered", "E1", ["501", "502"], NOW)]
    assert rebuilt.hooks == [("mirror", MessageRef(111, 501), EPOCH1),
                             ("full", MessageRef(222, 502), EPOCH2)]
    assert "kafka_results event=E1 kind=delivered phase=single outcome=delivered" in caplog.text


def test_a_delivered_result_beats_a_lease_python_took_back(rebuilt):
    repo = Repo({**_row(), "lease_token": "python-owner"})
    assert _apply(repo, _result()) == "delivered"
    assert repo.writes()[0][0] == "record_delivered"


def test_a_late_delivered_after_a_direct_repost_is_a_duplicate(rebuilt):
    repo = Repo(_row(), write_ok=False)
    assert _apply(repo, _result()) == "duplicate"
    assert rebuilt.hooks == []


@pytest.mark.parametrize("row", [None, {**_row(), "delivered_at": T}], ids=["pruned", "delivered"])
def test_a_row_gone_or_delivered_is_a_duplicate_without_a_write(rebuilt, row):
    repo = Repo(row)
    assert _apply(repo, _result()) == "duplicate"
    assert repo.writes() == [] and rebuilt.seen == []


def test_delivered_simple_phase_applies_the_v273_simple_phase(rebuilt):
    rebuilt.phase, rebuilt.posts = "simple", [rebuilt.post("mirror")]
    repo = Repo(_row(full_pending=True))
    result = _result(phase="simple", posts=[_posted("mirror", "501")])
    assert _apply(repo, result) == "phase_delivered"
    assert repo.writes() == [("record_phase_delivered", "E1", ["501"], NOW, 150)]
    assert rebuilt.hooks == [("mirror", MessageRef(111, 501), EPOCH1)]
    assert rebuilt.seen[0]["payload"] == {"plan_id": "p-AAPL", "full_pending": True}


def test_a_replayed_simple_phase_runs_no_hook(rebuilt):
    rebuilt.phase, rebuilt.posts = "simple", [rebuilt.post("mirror")]
    repo = Repo(_row(full_pending=True), write_ok=False)
    assert _apply(repo, _result(phase="simple", posts=[_posted("mirror", "501")])) == "duplicate"
    assert rebuilt.hooks == []


def test_delivered_full_phase(rebuilt):
    rebuilt.phase, rebuilt.posts = "full", [rebuilt.post("full")]
    repo = Repo(_row(simple_done_at=1.0, mirror_posted=True))
    result = _result(phase="full", posts=[_posted("full", "502", ACK2, "222")])
    assert _apply(repo, result) == "delivered"
    assert repo.writes() == [("record_delivered", "E1", ["502"], NOW)]
    assert [role for role, _, _ in rebuilt.hooks] == ["full"]


def test_an_echoed_mirror_runs_no_hook_a_second_time(rebuilt):
    rebuilt.posts = [rebuilt.post("mirror", echoed="501"), rebuilt.post("full")]
    assert _apply(Repo(_row(mirror_posted="501")), _result()) == "delivered"
    assert [role for role, _, _ in rebuilt.hooks] == ["full"]


def test_a_failing_hook_never_stops_the_next(rebuilt, caplog):
    rebuilt.posts = [rebuilt.post("mirror", fails=True), rebuilt.post("full")]
    assert _apply(Repo(_row()), _result()) == "delivered"
    assert [role for role, _, _ in rebuilt.hooks] == ["mirror", "full"]
    assert "mirror after-post hook failed" in caplog.text


@pytest.mark.parametrize("error", [RuntimeError("channel gone"), None])
def test_a_failed_rebuild_still_records_the_delivery(rebuilt, monkeypatch, caplog, error):
    rebuilt.error = error
    if error is None:                      # a gate string instead of a Prepared
        async def gate(bot, event):
            return "held"
        monkeypatch.setattr(results, "_prepare", gate)
    repo = Repo(_row())
    assert _apply(repo, _result()) == "delivered"
    assert repo.writes()[0][0] == "record_delivered" and rebuilt.hooks == []
    assert "posts not rebuilt" in caplog.text


def test_a_phase_mismatch_skips_the_hooks(rebuilt, caplog):
    rebuilt.phase = "full"
    assert _apply(Repo(_row()), _result()) == "delivered"
    assert rebuilt.hooks == [] and "cause=phase_mismatch" in caplog.text


def test_a_lifecycle_row_has_no_hooks(rebuilt):
    rebuilt.posts = [rebuilt.post("single", after=False)]
    repo = Repo(_row(kind="plan_transition"))
    assert _apply(repo, _result(posts=[_posted("single", "777")])) == "delivered"
    assert repo.writes() == [("record_delivered", "E1", ["777"], NOW)]


def test_a_shadow_result_only_reaches_the_shadow_log(rebuilt, monkeypatch, tmp_path):
    path = tmp_path / "shadow.jsonl"
    monkeypatch.setattr(env, "SHADOW_LOG", str(path))
    repo = Repo(_row())
    result = _result(shadow=True)
    assert _apply(repo, result) == "shadow_logged"
    assert repo.calls == []
    assert json.loads(path.read_text(encoding="utf-8")) == {"type": "shadow_result", **result}


@pytest.mark.parametrize("bad", [
    _result(posts=[{**_posted("mirror", "501"), "channel_id": 111}]),   # a JSON number
    _result(kind="lost"), _result(posts=[]), {"event_id": "E1"}, ["not", "an", "object"]])
def test_an_invalid_record_touches_nothing(rebuilt, caplog, bad):
    repo = Repo(_row())
    assert _apply(repo, bad) == "invalid"
    assert repo.calls == [] and "invalid result" in caplog.text
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_kafka_results_apply.py`
Expected: FAIL — `ImportError: cannot import name 'kafka_results'`.

- [ ] **Step 3: Implement `swingbot/commands/scanning/kafka_results.py`**

Module docstring: `v276: the bot's side of delivery-results.v1 -- apply_result applies one record (spec § Python side, result table; § Fencing rule 4); V276-18 adds the consumer thread and its health.` Imports: `asyncio`, `functools`, `logging`, `from datetime import datetime`, `jsonschema`, `from swingbot import config`, `from swingbot.core.infra import alert_contracts`, `from swingbot.core.infra.swallowed import swallowed`, `from .kafka_envelope import append_shadow_log`, `from .prepared_posts import MessageRef, Prepared`. The constants are `RESULT_KINDS` and `OUTCOMES`, as in Interfaces.

Pieces (each well under complexity 15):

- `_valid(result) -> bool`: `alert_contracts.validate("delivery-result.v1", result)` inside `try`/`except jsonschema.ValidationError as exc`. On failure it logs WARNING `kafka_results invalid result event=%s cause=%s` (the event id only when `result` is a dict, and `exc.message`) and returns False. Then `kind == "delivered"` with an empty `posts` logs the same WARNING with `cause=delivered_without_posts` and returns False.
- `async _prepare(bot, event)`: `from .lifecycle_delivery import prepare_event` inside the function, then `return await prepare_event(bot, event, gates=False)`.
- `async _rebuild(bot, row) -> Prepared | None`: calls `_prepare` inside `try`. It re-raises `asyncio.CancelledError`. On `except Exception` it calls `swallowed(log, "ops.kafka_result_rebuild", exc, "kafka_results event=%s posts not rebuilt: after-post hooks skipped", row["event_id"])` and returns None. A non-`Prepared` return (a gate string) logs the same text at WARNING, with no exception, and returns None.
- `_acked(post) -> float`: `datetime.fromisoformat(post["acked_at"]).timestamp()`.
- `async _run_hooks(prepared, result) -> None`: it returns at once for `prepared is None`. On a phase mismatch it logs WARNING `kafka_results event=%s cause=phase_mismatch rebuilt=%s result=%s` and returns. It builds `landed = {post["role"]: post for post in result["posts"]}`, then follows the hook rule above. Each `await post.after(ref, _acked(match))` sits in a `try` that re-raises `CancelledError`; on `except Exception` it calls `swallowed(log, "ops.kafka_result_hook", exc, "kafka_results event=%s %s after-post hook failed", result["event_id"], post.role)`.
- `async _apply_delivered(bot, repo, row, result, now) -> str`:

```python
async def _apply_delivered(bot, repo, row, result, now) -> str:
    prepared = await _rebuild(bot, row)
    ids = [post["message_id"] for post in result["posts"]]
    if result["phase"] == "simple":
        write = functools.partial(repo.record_phase_delivered, row["event_id"], ids, now=now,
                                  hold_s=config.ALERT_FULL_HOLD_S)
        outcome = "phase_delivered"
    else:
        write = functools.partial(repo.record_delivered, row["event_id"], ids, now=now)
        outcome = "delivered"
    if not await asyncio.to_thread(write):
        return "duplicate"
    await _run_hooks(prepared, result)
    return outcome
```

- `async _apply_live(bot, repo, result, now) -> str`: `row = await asyncio.to_thread(repo.get, result["event_id"])`. It returns `"duplicate"` when `row is None or row.get("delivered_at")`. For `kind == "delivered"` it returns `await _apply_delivered(...)`; for any other kind it raises `NotImplementedError(result["kind"])`, which V276-17b replaces.

```python
async def apply_result(bot, repo, result: dict, *, now: datetime) -> str:
    """v276: apply one delivery-result.v1 record. Raises only a storage error, so
    the consumer leaves the offset uncommitted and retries the record."""
    if not _valid(result):
        return "invalid"
    if result["shadow"]:
        await asyncio.to_thread(append_shadow_log, {"type": "shadow_result", **result})
        outcome = "shadow_logged"
    else:
        outcome = await _apply_live(bot, repo, result, now)
    log.info("kafka_results event=%s kind=%s phase=%s outcome=%s", result["event_id"],
             result["kind"], result["phase"], outcome)
    return outcome
```

Confirm the tags are new: `git grep -n "ops.kafka_result_rebuild\|ops.kafka_result_hook"` shows only this module.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_kafka_results_apply.py`
Expected: PASS (21 tests).

Run: `python -m pytest tests/infra/test_swallowed_ratchet.py -q`
Expected: PASS (the two new tags match `TAG_RE` and are unique).

- [ ] **Step 5: Commit**

```bash
git add swingbot/commands/scanning/kafka_results.py tests/commands/test_kafka_results_apply.py
git commit -m "feat(v276): apply delivered results: record, phase, hooks once, shadow log, invalid"
```

### Task V276-17b: `apply_result`: `partial`, `retryable`, `expired`, `rejected`, stale tokens

**Model:** opus — attempt accounting and the hand-back to the bot's direct path; a wrong branch forgives a real failure or leaves an alert unposted.

Second half of ledger row V276-17 (split at the 20 KB cap). It replaces V276-17's `NotImplementedError` branch.

**Files:**
- Modify: `swingbot/commands/scanning/kafka_results.py` (imports; new `_next_attempt`, `_retry_plan`, `_landed_updates`, `_note_rejected`, `_apply_failed`; `_apply_live`)
- Modify: `tests/commands/test_kafka_results_apply.py` (append)

**Interfaces:**
- Consumes: V276-17's `_rebuild`, `_run_hooks`, `_apply_live`, the test module's `Repo`, `rebuilt`, `_row`, `_result`, `_posted`, `_apply`, `EPOCH1`; `NotifyQueueRepository.reschedule_handoff` and `notify_queue.MIRROR_POSTED_KEY` (V276-5/V276-6); `lifecycle_delivery._delay(event, error, blocked)`, `_out_of_attempts(event)` (existing); `ops_watch._post(embed) -> bool` (existing, `ops_watch.py:201`).
- Produces: `apply_result` covers every kind in `RESULT_KINDS`; the outcomes `rescheduled`, `direct_once`, `stale_token`. Private `_apply_failed(bot, repo, row, result, now) -> str`.

**Decisions this task pins (the spec's result table, plus what it leaves open):**
- Every kind goes through one `reschedule_handoff(event_id, result["lease_token"], now=now, delay_s=…, error_code=f"dispatcher_{kind}", direct_once=…, updates=…)`. The repository's `[a-z][a-z0-9_]{0,63}` rule refuses Java's free-text `error`, so the code is built from the kind. Java's `error`/`reason` text reaches the log line and the ops note only.

| kind | `delay_s` | `direct_once` | extra |
|---|---|---|---|
| `partial`, `retryable` | `lifecycle_delivery._delay(row with attempt_count + 1, retry_after=retry_after_s, blocked=False)`, i.e. `max(retry_after_s, next backoff)` | `_out_of_attempts(row with attempt_count + 1)` (index Handoff 4: the direct path then abandons on its own failure, as today) | — |
| `expired` | `0` | `True` | — |
| `rejected` | `0` | `True` | one ops-channel note |

  `attempt_count + 1` is the count `reschedule_handoff` writes. `hand_off` gave the claim's attempt back, so the stored count is the number of real failures so far.
- **A landed mirror** in a `single`-phase result goes into `updates={MIRROR_POSTED_KEY: <its message_id>}`. Part 3 echoes that id through `already_posted_message_id` on the next envelope. The mirror's hook runs now, once, after the write, which is why V276-17 skips echoed posts. The spec's table says only "mark the mirror id". This is the gap's fill: if the hook waited for the final `delivered`, the mirror's `log_posted`/`record_feed_post` would be lost whenever the bot, and not Java, finishes the row. The rebuild runs only when `result["posts"]` is non-empty.
- **Outcome:** `direct_once` when the write set it, else `rescheduled`. If the write returns False, Python re-claimed the row after its lease ran out. The outcome is then `stale_token`, with WARNING `kafka_results event=%s cause=stale_result kind=%s`, and neither a hook nor the note runs.
- **The ops note** (`rejected` only, after a True write) never changes the outcome. A send error is swallowed as `ops.kafka_result_rejected_note`, and no configured ops channel gives a WARNING.

- [ ] **Step 1: Write the failing tests**

Append to `tests/commands/test_kafka_results_apply.py`:

```python
from swingbot.commands.scanning import ops_watch
from swingbot.core.db.repositories.notify_queue import MIRROR_POSTED_KEY


def test_partial_marks_the_landed_mirror_and_runs_its_hook_once(rebuilt):
    repo = Repo(_row())
    result = _result(kind="partial", posts=[_posted("mirror", "501")], error="discord 503")
    assert _apply(repo, result) == "rescheduled"
    assert repo.writes() == [("reschedule_handoff", "E1", "tok", 15.0, "dispatcher_partial",
                              False, {MIRROR_POSTED_KEY: "501"})]
    assert rebuilt.hooks == [("mirror", MessageRef(111, 501), EPOCH1)]


def test_a_landed_post_outside_the_single_phase_marks_nothing(rebuilt):
    rebuilt.phase, rebuilt.posts = "full", [rebuilt.post("full")]
    repo = Repo(_row())
    result = _result(kind="partial", phase="full", posts=[_posted("full", "502")])
    assert _apply(repo, result) == "rescheduled"
    assert repo.writes()[0][6] is None


@pytest.mark.parametrize("retry_after, delay", [(None, 15.0), (40, 40.0), (3, 15.0)])
def test_retryable_waits_for_the_longer_of_the_hint_and_the_backoff(rebuilt, retry_after, delay):
    repo = Repo(_row())
    result = _result(kind="retryable", posts=[], retry_after_s=retry_after, error="429")
    assert _apply(repo, result) == "rescheduled"
    assert repo.writes() == [("reschedule_handoff", "E1", "tok", delay, "dispatcher_retryable",
                              False, None)]
    assert rebuilt.seen == []              # nothing landed: no rebuild


def test_a_retryable_alert_out_of_attempts_goes_direct_once(rebuilt):
    repo = Repo(_row(attempt_count=5))
    assert _apply(repo, _result(kind="retryable", posts=[])) == "direct_once"
    assert repo.writes()[0][5] is True


def test_a_retryable_lifecycle_row_never_runs_out_of_attempts(rebuilt):
    repo = Repo(_row(kind="plan_transition", attempt_count=9))
    assert _apply(repo, _result(kind="retryable", posts=[])) == "rescheduled"
    assert repo.writes()[0][3:6] == (900.0, "dispatcher_retryable", False)


def test_expired_posts_directly_now(rebuilt):
    repo = Repo(_row())
    assert _apply(repo, _result(kind="expired", posts=[])) == "direct_once"
    assert repo.writes() == [("reschedule_handoff", "E1", "tok", 0.0, "dispatcher_expired",
                              True, None)]


@pytest.fixture
def notes(monkeypatch):
    posted = []

    async def post(embed):
        posted.append(embed)
        return True

    monkeypatch.setattr(ops_watch, "_post", post)
    return posted


def test_rejected_posts_directly_now_and_notes_the_ops_channel(rebuilt, notes):
    repo = Repo(_row())
    result = _result(kind="rejected", posts=[], reason="bad_signature")
    assert _apply(repo, result) == "direct_once"
    assert repo.writes() == [("reschedule_handoff", "E1", "tok", 0.0, "dispatcher_rejected",
                              True, None)]
    [embed] = notes
    assert "E1" in embed.description and "bad_signature" in embed.description


@pytest.mark.parametrize("outcome", [False, RuntimeError("discord down")])
def test_a_failed_note_never_changes_the_outcome(rebuilt, monkeypatch, caplog, outcome):
    async def post(embed):
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(ops_watch, "_post", post)
    assert _apply(Repo(_row()), _result(kind="rejected", posts=[], reason="x")) == "direct_once"
    assert "rejected" in caplog.text


def test_a_stale_token_is_logged_and_dropped(rebuilt, notes, caplog):
    repo = Repo(_row(), write_ok=False)
    result = _result(kind="rejected", posts=[_posted("mirror", "501")], reason="x")
    assert _apply(repo, result) == "stale_token"
    assert rebuilt.hooks == [] and notes == []
    assert "cause=stale_result kind=rejected" in caplog.text


@pytest.mark.parametrize("kind", ["partial", "retryable", "expired", "rejected"])
def test_a_failed_result_for_a_delivered_row_is_a_duplicate(rebuilt, notes, kind):
    repo = Repo({**_row(), "delivered_at": T})
    assert _apply(repo, _result(kind=kind, posts=[])) == "duplicate"
    assert repo.writes() == [] and notes == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_kafka_results_apply.py`
Expected: FAIL — `NotImplementedError: partial` (and the other three kinds). V276-17's 21 tests still pass.

- [ ] **Step 3: Implement in `swingbot/commands/scanning/kafka_results.py`**

Imports: add `from types import SimpleNamespace`, `import discord`, `from swingbot.core.db.repositories.notify_queue import MIRROR_POSTED_KEY`. Add the module constant `_DIRECT_NOW = ("expired", "rejected")`.

```python
def _next_attempt(row) -> dict:
    return {**row, "attempt_count": int(row.get("attempt_count", 0)) + 1}


def _retry_plan(row, result) -> tuple[float, bool]:
    """(delay_s, direct_once) for a result that did not deliver (spec result table)."""
    if result["kind"] in _DIRECT_NOW:
        return 0.0, True
    from .lifecycle_delivery import _delay, _out_of_attempts   # it imports this module
    hint = SimpleNamespace(retry_after=result["retry_after_s"])
    return float(_delay(_next_attempt(row), hint, False)), _out_of_attempts(_next_attempt(row))


def _landed_updates(result) -> dict | None:
    if result["phase"] != "single":
        return None
    mirror = next((post for post in result["posts"] if post["role"] == "mirror"), None)
    return None if mirror is None else {MIRROR_POSTED_KEY: mirror["message_id"]}
```

`async _note_rejected(row, result) -> None`: import `from . import ops_watch` inside the function. Build `discord.Embed(title="Alert dispatcher rejected an envelope", description=f"Row {row['event_id']} ({row.get('kind')}) went to alerts.v1.dlq: {result['reason'] or result['error'] or 'no reason given'}. The bot posts it directly on its next claim.")`. Then `await ops_watch._post(embed)` inside `try`, which re-raises `CancelledError`; on `except Exception` call `swallowed(log, "ops.kafka_result_rejected_note", exc, "kafka_results event=%s rejected note not posted", row["event_id"])`. A False return logs WARNING `kafka_results event=%s rejected: no ops channel configured`.

```python
async def _apply_failed(bot, repo, row, result, now) -> str:
    delay_s, direct = _retry_plan(row, result)
    prepared = await _rebuild(bot, row) if result["posts"] else None
    write = functools.partial(repo.reschedule_handoff, row["event_id"], result["lease_token"],
                              now=now, delay_s=delay_s, error_code=f"dispatcher_{result['kind']}",
                              direct_once=direct, updates=_landed_updates(result))
    if not await asyncio.to_thread(write):
        log.warning("kafka_results event=%s cause=stale_result kind=%s", row["event_id"],
                    result["kind"])
        return "stale_token"
    await _run_hooks(prepared, result)
    if result["kind"] == "rejected":
        await _note_rejected(row, result)
    return "direct_once" if direct else "rescheduled"
```

In `_apply_live`, replace the `NotImplementedError` line with `return await _apply_failed(bot, repo, row, result, now)`.

Confirm the tag is new: `git grep -n "ops.kafka_result_rejected_note"` shows only this module.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_kafka_results_apply.py`
Expected: PASS (37 tests: V276-17's 21 and this task's 16).

Run: `python -m pytest tests/infra/test_swallowed_ratchet.py -q`
Expected: PASS.

Run: `python scripts/dev/complexity_gate.py`
Expected: nothing reported for `kafka_results.py`.

- [ ] **Step 5: Commit**

```bash
git add swingbot/commands/scanning/kafka_results.py tests/commands/test_kafka_results_apply.py
git commit -m "feat(v276): apply partial, retryable, expired and rejected results; stale tokens dropped"
```

### Task V276-18: Result consumer thread, supervisor, health; tick wiring

**Model:** opus — a thread feeding the event loop, offset commits after the DB write, and the health signal the fencing rules lean on.

First of three tasks for ledger row V276-18 (split at the 20 KB cap). This one covers one consumer step: apply, commit, seek back, lag, heartbeat and the health answer. V276-18b adds the thread, the supervisor and the real-broker test. V276-18c wires the delivery tick.

**Files:**
- Modify: `swingbot/commands/scanning/kafka_results.py` (imports; constants; `ConsumerHealth`, `ResultConsumer` with `config`/`step`, `consumer_health`, helpers, after `apply_result`)
- Create: `tests/commands/test_kafka_results_consumer.py` (suite `discord`)

**Interfaces:**
- Consumes: `kafka_results.apply_result` (V276-17/V276-17b); `kafka_envelope.TOPIC_RESULTS` (V276-12); `notify_queue_repo()` (existing); `confluent_kafka.TopicPartition` (V276-2's dependency).
- Produces (ledger, final):
  - `kafka_results.ConsumerHealth(healthy: bool, heartbeat_age_s: float | None, lag: int | None)` (NamedTuple).
  - `kafka_results.consumer_health(now: float | None = None) -> ConsumerHealth`. `now` is epoch seconds and defaults to `time.time()`. The answer is healthy iff the module's consumer exists, its heartbeat is under `HEARTBEAT_MAX_S = 30` seconds old, **and** its lag is exactly 0 (Global Constraints, Fencing numbers). With no consumer it is `ConsumerHealth(False, None, None)`.
  - `ResultConsumer(bot, *, bootstrap: str, group: str = "swingbot-bot", factory=None, topic: str = TOPIC_RESULTS, repo=None)`. It has `config() -> dict`, `step(consumer) -> str | None` and the attributes `bootstrap`, `heartbeat: float | None` and `lag: int | None`. `topic` and `repo` are additive: the real-broker test uses its own topic, and the unit tests pass a fake repository. V276-18b adds `start()`, `stop(timeout_s=5.0)` and `alive()`.
  - module state `_CONSUMER = None` (the supervised instance, V276-18b) and `_monotonic = time.monotonic` (patchable).
  - constants `CONSUMER_GROUP = "swingbot-bot"`, `HEARTBEAT_MAX_S = 30.0`, `POLL_S = 1.0`, `LAG_EVERY_S = 5.0`, `APPLY_TIMEOUT_S = 60.0`, `RETRY_S = 1.0`, `CONSUMER_CONFIG` (below).

**Decisions this task pins:**
- **`CONSUMER_CONFIG`** = `{"group.id": "swingbot-bot", "isolation.level": "read_committed", "enable.auto.commit": False, "auto.offset.reset": "earliest", "fetch.max.bytes": 4194304, "max.partition.fetch.bytes": 2621440}`. `config()` adds `bootstrap.servers` and the instance's `group`. `earliest` is safe here: the group starts with the first `shadow`/`java` tick, before any result exists.
- **One step:** `poll(POLL_S)`, then `heartbeat = time.time()`. A record is decoded as JSON. Bytes that cannot be decoded give WARNING `kafka_results undecodable record offset=%s/%s`, the outcome `invalid`, and a commit. A decoded record goes through `asyncio.run_coroutine_threadsafe(apply_result(bot, repo, result, now=<aware UTC now>), bot.loop).result(APPLY_TIMEOUT_S)`. The hooks therefore run on the bot loop and are awaited before the commit (spec). The commit is `commit(message=…, asynchronous=False)`. A record with `error()` set logs WARNING and is neither applied nor committed. Lag is measured at the end of a step, at most every `LAG_EVERY_S`.
- **Apply failure** (a storage error or the 60 s timeout; swallowed as `ops.kafka_results_apply` at ERROR): the step seeks back to that record's offset, commits nothing, waits `RETRY_S` on the stop event, and makes the next step measure lag. The consumer now lags and is unhealthy, so held rows stay held (rule 4) until the record applies or their `held_until` passes (rule 5).
- **Commit failure** is swallowed as `ops.kafka_results_commit`. After a restart the record is applied again, which is harmless: `apply_result` returns `duplicate` and runs no hook (V276-17).
- **Lag** = sum over the assigned partitions of `max(0, high − position)`, where a position not known yet (negative) counts from `low`. No assignment, or any error, gives `lag = None` (unhealthy). An error is swallowed as `ops.kafka_results_lag` at DEBUG: during a broker outage, the health signal and the ops watch report it, not a WARNING every 5 s.
- Health lives on the instance (`heartbeat`, `lag`), so a stopped thread can never write a stale heartbeat into the module's answer.

- [ ] **Step 1: Write the failing tests**

Create `tests/commands/test_kafka_results_consumer.py`:

```python
"""v276: the delivery-results.v1 consumer -- step, commit after apply, seek back on
failure, lag and heartbeat (V276-18); the thread, the supervisor and the one
real-broker test (V276-18b); the tick's wiring (V276-18c)."""
import asyncio
import json
import threading
import time
from types import SimpleNamespace
from uuid import uuid4

import pytest
from confluent_kafka import TopicPartition

from swingbot import config
from swingbot.commands.scanning import kafka_results as results
from swingbot.commands.scanning.kafka_envelope import TOPIC_RESULTS

RESULT = {"schema_version": 1, "event_id": "E1", "plan_id": "p-1", "lease_token": "tok",
          "phase": "single", "shadow": False, "kind": "delivered",
          "posts": [{"role": "single", "channel_id": "1", "message_id": "2",
                     "acked_at": "2026-12-16T10:00:01Z", "digest": "a" * 64}],
          "handed_off_at": "2026-12-16T10:00:00Z", "completed_at": "2026-12-16T10:00:01Z",
          "error": None, "retry_after_s": None, "reason": None}


class Msg:
    def __init__(self, value, offset=0, error=None):
        self._value, self._offset, self._error = value, offset, error

    def value(self):
        return self._value

    def error(self):
        return self._error

    def topic(self):
        return TOPIC_RESULTS

    def partition(self):
        return 0

    def offset(self):
        return self._offset


class FakeConsumer:
    def __init__(self, *messages, high=1, commit_error=None, poll_error=None):
        self.queue, self.high = list(messages), high
        self.commit_error, self.poll_error = commit_error, poll_error
        self.commits, self.seeks, self.position_of = [], [], -1001
        self.subscribed, self.closed, self.last = None, False, None

    def subscribe(self, topics):
        self.subscribed = topics

    def poll(self, timeout):
        if self.poll_error is not None:
            raise self.poll_error
        if not self.queue:
            time.sleep(min(timeout, 0.01))
            return None
        self.last = self.queue.pop(0)
        self.position_of = self.last.offset() + 1
        return self.last

    def commit(self, *, message, asynchronous):
        if self.commit_error is not None:
            raise self.commit_error
        self.commits.append(message.offset())

    def seek(self, partition):
        self.seeks.append((partition.topic, partition.partition, partition.offset))
        self.position_of = partition.offset
        self.queue.insert(0, self.last)

    def assignment(self):
        return [TopicPartition(TOPIC_RESULTS, 0)]

    def position(self, partitions):
        return [TopicPartition(p.topic, p.partition, self.position_of) for p in partitions]

    def get_watermark_offsets(self, partition, timeout=None, cached=False):
        return 0, self.high

    def close(self):
        self.closed = True


@pytest.fixture
def bot():
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    yield SimpleNamespace(loop=loop, loop_thread=thread.ident)
    loop.call_soon_threadsafe(loop.stop)
    thread.join(5)
    loop.close()


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(results, "_CONSUMER", None)
    monkeypatch.setattr(results, "RETRY_S", 0.0)


def _fake_apply(monkeypatch, *outcomes):
    applied, queue = [], list(outcomes)

    async def apply_result(bot, repo, result, *, now):
        applied.append((result, threading.get_ident(), now.tzinfo is not None))
        outcome = queue.pop(0) if queue else "delivered"
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(results, "apply_result", apply_result)
    return applied


def _consumer(bot, fake=None):
    return results.ResultConsumer(bot, bootstrap="b:1", repo=object(),
                                  factory=lambda conf: fake)


def _record(offset=0):
    return Msg(json.dumps(RESULT).encode(), offset)


def test_the_consumer_config(bot):
    conf = _consumer(bot).config()
    assert conf["bootstrap.servers"] == "b:1" and conf["group.id"] == "swingbot-bot"
    assert conf["isolation.level"] == "read_committed" and conf["enable.auto.commit"] is False
    assert conf["auto.offset.reset"] == "earliest"
    assert (conf["fetch.max.bytes"], conf["max.partition.fetch.bytes"]) == (4194304, 2621440)


def test_a_record_is_applied_on_the_bot_loop_then_committed(bot, monkeypatch):
    applied = _fake_apply(monkeypatch)
    fake = FakeConsumer(_record())
    consumer = _consumer(bot, fake)
    assert consumer.step(fake) == "delivered"
    assert applied == [(RESULT, bot.loop_thread, True)] and fake.commits == [0]
    assert abs(consumer.heartbeat - time.time()) < 5 and consumer.lag == 0


def test_a_failed_apply_seeks_back_and_commits_nothing(bot, monkeypatch, caplog):
    applied = _fake_apply(monkeypatch, RuntimeError("db down"), "delivered")
    fake = FakeConsumer(_record(), high=1)
    consumer = _consumer(bot, fake)
    assert consumer.step(fake) is None
    assert fake.seeks == [(TOPIC_RESULTS, 0, 0)] and fake.commits == [] and consumer.lag == 1
    assert "not applied: retried" in caplog.text
    assert consumer.step(fake) == "delivered"
    assert fake.commits == [0] and len(applied) == 2   # lag is re-measured within LAG_EVERY_S


def test_a_failed_commit_is_swallowed_and_the_replay_is_harmless(bot, monkeypatch, caplog):
    seen = []

    class Repo:
        def get(self, event_id):
            return {"event_id": event_id, "kind": "plan_transition", "delivered_at": None,
                    "payload": {}}

        def record_delivered(self, event_id, ids, *, now):
            seen.append(ids)
            return len(seen) == 1             # the replay finds the row delivered

    async def prepare(bot, event):
        return None

    monkeypatch.setattr(results, "_prepare", prepare)
    first = FakeConsumer(_record(), commit_error=RuntimeError("coordinator moved"))
    consumer = results.ResultConsumer(bot, bootstrap="b:1", repo=Repo(),
                                      factory=lambda conf: None)
    assert consumer.step(first) == "delivered" and "commit failed" in caplog.text
    replay = FakeConsumer(_record())          # after a restart, the same record again
    assert consumer.step(replay) == "duplicate" and replay.commits == [0]


def test_undecodable_bytes_are_committed_as_invalid(bot, monkeypatch, caplog):
    applied = _fake_apply(monkeypatch)
    fake = FakeConsumer(Msg(b"\xff not json"))
    assert _consumer(bot, fake).step(fake) == "invalid"
    assert applied == [] and fake.commits == [0] and "undecodable record" in caplog.text


def test_a_broker_error_record_is_neither_applied_nor_committed(bot, monkeypatch, caplog):
    applied = _fake_apply(monkeypatch)
    fake = FakeConsumer(Msg(None, error="_PARTITION_EOF"))
    assert _consumer(bot, fake).step(fake) is None
    assert applied == [] and fake.commits == [] and "consumer error" in caplog.text


@pytest.mark.parametrize("high, lag", [(0, 0), (4, 4)])   # empty topic; unknown position
def test_lag_counts_unread_records(bot, high, lag):
    fake = FakeConsumer(high=high)
    consumer = _consumer(bot, fake)
    consumer.step(fake)
    assert consumer.lag == lag


def test_lag_is_unknown_without_an_assignment_or_on_error(bot):
    fake = FakeConsumer()
    fake.assignment = lambda: []
    consumer = _consumer(bot, fake)
    consumer.step(fake)
    assert consumer.lag is None

    def down(*args, **kwargs):
        raise RuntimeError("broker down")

    broken = FakeConsumer()
    broken.get_watermark_offsets = down
    consumer = _consumer(bot, broken)
    consumer.step(broken)
    assert consumer.lag is None


@pytest.mark.parametrize("beat, lag, now, expected", [
    (100.0, 0, 110.0, (True, 10.0, 0)), (100.0, 0, 130.0, (False, 30.0, 0)),
    (100.0, 2, 101.0, (False, 1.0, 2)), (100.0, None, 101.0, (False, 1.0, None)),
    (None, 0, 101.0, (False, None, 0))])
def test_consumer_health(monkeypatch, beat, lag, now, expected):
    monkeypatch.setattr(results, "_CONSUMER", SimpleNamespace(heartbeat=beat, lag=lag))
    assert tuple(results.consumer_health(now)) == expected


def test_no_consumer_is_unhealthy():
    assert results.consumer_health() == results.ConsumerHealth(False, None, None)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_kafka_results_consumer.py`
Expected: FAIL — `AttributeError: module 'swingbot.commands.scanning.kafka_results' has no attribute 'ResultConsumer'`.

- [ ] **Step 3: Implement in `swingbot/commands/scanning/kafka_results.py`**

Imports: add `concurrent.futures`, `json`, `threading`, `time`, `from datetime import timezone`, `from typing import NamedTuple`, `from swingbot.core.db.repositories.notify_queue import notify_queue_repo`, and `TOPIC_RESULTS` on the `kafka_envelope` import line. `confluent_kafka` is imported only inside `_partition(message)` (`TopicPartition(message.topic(), message.partition(), message.offset())`), as `kafka_client` does, so `python` mode never loads librdkafka. Add the constants, `CONSUMER_CONFIG`, `ConsumerHealth`, `_CONSUMER = None` and `_monotonic = time.monotonic`.

`ResultConsumer.__init__` stores its arguments (`self._factory = factory`; V276-18b adds the default), and sets `heartbeat = lag = None`, `_thread = None`, `_stop = threading.Event()` and `_lag_due = 0.0`. `config()` returns `{**CONSUMER_CONFIG, "bootstrap.servers": self.bootstrap, "group.id": self._group}`.

```python
    def step(self, consumer) -> str | None:
        """One poll: apply and commit at most one record, refresh the heartbeat and,
        at most every LAG_EVERY_S, the lag."""
        message = consumer.poll(POLL_S)
        self.heartbeat = time.time()
        outcome = None
        if message is not None and message.error() is not None:
            log.warning("kafka_results consumer error=%s", message.error())
        elif message is not None:
            outcome = self._handle(consumer, message)
        if _monotonic() >= self._lag_due:
            self._lag_due = _monotonic() + LAG_EVERY_S
            self.lag = _lag(consumer)
        return outcome

    def _handle(self, consumer, message) -> str | None:
        result = _decode(message)
        try:
            outcome = "invalid" if result is None else self._apply(result)
        except Exception as exc:
            swallowed(log, "ops.kafka_results_apply", exc,
                      "kafka_results offset=%s/%s not applied: retried", message.partition(),
                      message.offset(), level=logging.ERROR)
            consumer.seek(_partition(message))
            self._stop.wait(RETRY_S)
            self._lag_due = 0.0
            return None
        self._commit(consumer, message)
        return outcome

    def _apply(self, result) -> str:
        repo = self._repo if self._repo is not None else notify_queue_repo()
        future = asyncio.run_coroutine_threadsafe(
            apply_result(self._bot, repo, result, now=datetime.now(timezone.utc)), self._bot.loop)
        try:
            return future.result(timeout=APPLY_TIMEOUT_S)
        except concurrent.futures.TimeoutError:
            future.cancel()
            raise
```

`apply_result` is looked up as a module global at call time, which lets the tests patch it. `_commit(consumer, message)` wraps `consumer.commit(message=message, asynchronous=False)` in a `try` whose `except Exception` calls `swallowed(log, "ops.kafka_results_commit", exc, "kafka_results offset=%s/%s commit failed: replayed on restart (harmless)", message.partition(), message.offset())`. Module helpers:

- `_decode(message) -> dict | None`: `json.loads(message.value())`. On `(TypeError, ValueError)` it logs WARNING `kafka_results undecodable record offset=%s/%s` and returns None. JSON that is not an object still goes to `apply_result`, which returns `invalid`.
- `_lag(consumer) -> int | None`: `parts = consumer.assignment()`; None when it is empty; otherwise the sum over `zip(parts, consumer.position(parts))` of `max(0, high - (pos.offset if pos.offset >= 0 else low))`, with `low, high = consumer.get_watermark_offsets(tp, timeout=1.0, cached=False)`. The whole body is in a `try` whose `except Exception` calls `swallowed(log, "ops.kafka_results_lag", exc, "kafka_results lag not measured", level=logging.DEBUG)` and returns None.

```python
def consumer_health(now: float | None = None) -> ConsumerHealth:
    consumer = _CONSUMER
    if consumer is None:
        return ConsumerHealth(False, None, None)
    beat, lag = consumer.heartbeat, consumer.lag
    age = None if beat is None else max(0.0, (time.time() if now is None else now) - beat)
    return ConsumerHealth(age is not None and age < HEARTBEAT_MAX_S and lag == 0, age, lag)
```

Confirm the tags are new: `git grep -n "ops.kafka_results_apply\|ops.kafka_results_commit\|ops.kafka_results_lag"` shows only this module.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_kafka_results_consumer.py`
Expected: PASS (15 tests).

Run: `python -m pytest tests/infra/test_swallowed_ratchet.py -q` and `python scripts/dev/complexity_gate.py`
Expected: PASS; nothing reported for `kafka_results.py`.

- [ ] **Step 5: Commit**

```bash
git add swingbot/commands/scanning/kafka_results.py tests/commands/test_kafka_results_consumer.py
git commit -m "feat(v276): delivery-results consumer step: apply on the bot loop, commit, seek back, lag"
```

### Task V276-18b: Result consumer thread, supervisor and the real-broker round trip

**Model:** opus — thread lifecycle and restart policy; a supervisor that restarts too eagerly churns threads, one that never restarts leaves held rows held.

Second of three tasks for ledger row V276-18 (split at the 20 KB cap).

**Files:**
- Modify: `swingbot/commands/scanning/kafka_results.py` (imports; `ResultConsumer.start`/`stop`/`alive`/`_run`/`_close`; `_default_factory`; `consumer_running`, `ensure_running`, `stop_consumer`; `atexit`)
- Modify: `tests/commands/test_kafka_results_consumer.py` (append; holds the plan's one `@pytest.mark.kafka` test)

**Interfaces:**
- Consumes: V276-18's `ResultConsumer`, `step`, `config`, `_CONSUMER`, `_monotonic`, `consumer_health`, and the test module's `FakeConsumer`, `bot`, `_fake_apply`, `_consumer`, `RESULT`; `config.KAFKA_BOOTSTRAP` (V276-1); the `kafka_bootstrap` fixture and `kafka` marker (V276-2).
- Produces (ledger, final):
  - `ResultConsumer.start() -> None`, `stop(timeout_s: float = 5.0) -> None`, `alive() -> bool`.
  - `kafka_results.ensure_running(bot) -> None` (the supervisor; the tick calls it, V276-18c) and `kafka_results.stop_consumer() -> None` (also registered with `atexit`).
  - additive: `kafka_results.consumer_running() -> bool`, which the tick uses in `python` mode (V276-18c).
  - constant `RESTART_BACKOFF_S = 30.0`; module state `_LAST_START = None` (a `_monotonic()` reading).

**Decisions this task pins:**
- **Thread:** `daemon=True`, named `kafka-results`. `start()` does nothing while `alive()`. `_run()` builds the consumer through the factory (`_default_factory(conf)` = `confluent_kafka.Consumer(conf)`, imported inside the function). A factory error is swallowed as `ops.kafka_results_start` at ERROR and ends the thread. Next come `subscribe([topic])` and `while not stop: step(consumer)`. A crash inside that loop is swallowed as `ops.kafka_results_thread` at ERROR and ends the thread. `close()` always runs in `finally`, and an error there is swallowed as `ops.kafka_results_close`.
- **Supervisor** (`ensure_running`):
  - It does nothing when `getattr(bot, "loop", None)` is None. Without a loop the hooks have nowhere to run, and this guard also covers every unit test that drives the tick with a fake bot or `None`, so no test starts a real consumer.
  - It does nothing while the consumer is alive on the current `config.KAFKA_BOOTSTRAP`.
  - Otherwise, at most once per `RESTART_BACKOFF_S`, it calls `stop_consumer()` and starts a new consumer. A broken config therefore costs one thread per 30 s, not one per tick.
  - A replaced consumer logs WARNING `kafka_results consumer restarted bootstrap=%s`; the first start logs INFO `kafka_results consumer started bootstrap=%s`.
- `stop_consumer()` clears `_CONSUMER` before it stops the old instance, so `consumer_health()` answers `(False, None, None)` at once.
- **The real-broker test** creates its own one-partition topic and consumer group, so it never touches `delivery-results.v1` on a shared broker. It deletes the topic in `finally`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/commands/test_kafka_results_consumer.py`:

```python
def test_the_thread_starts_subscribes_and_stops(bot):
    fake = FakeConsumer()
    consumer = _consumer(bot, fake)
    consumer.start()
    consumer.start()                          # already alive: no second thread
    time.sleep(0.1)
    assert consumer.alive() and fake.subscribed == [TOPIC_RESULTS]
    consumer.stop()
    assert not consumer.alive() and fake.closed


def _refuses(conf):
    raise RuntimeError("bad conf")


@pytest.mark.parametrize("factory, text", [
    (_refuses, "consumer not started"),
    (lambda conf: FakeConsumer(poll_error=RuntimeError("fatal")), "consumer thread died")])
def test_a_dying_thread_ends_and_says_why(bot, caplog, factory, text):
    consumer = results.ResultConsumer(bot, bootstrap="b:1", repo=object(), factory=factory)
    consumer.start()
    consumer._thread.join(5)
    assert not consumer.alive() and text in caplog.text


class Recorder:
    started = []

    def __init__(self, bot, *, bootstrap, **_):
        self.bootstrap, self.live, self.stopped = bootstrap, True, False
        self.heartbeat = self.lag = None

    def start(self):
        Recorder.started.append(self.bootstrap)

    def alive(self):
        return self.live

    def stop(self, timeout_s=5.0):
        self.stopped, self.live = True, False


@pytest.fixture
def supervised(monkeypatch):
    Recorder.started = []
    clock = SimpleNamespace(now=1000.0)
    monkeypatch.setattr(results, "ResultConsumer", Recorder)
    monkeypatch.setattr(results, "_LAST_START", None)
    monkeypatch.setattr(results, "_monotonic", lambda: clock.now)
    monkeypatch.setattr(config, "KAFKA_BOOTSTRAP", "kafka:9092")
    return clock


def test_the_supervisor_needs_a_bot_loop(supervised):
    results.ensure_running(SimpleNamespace())
    results.ensure_running(None)
    assert Recorder.started == [] and results.consumer_running() is False


def test_the_supervisor_starts_once_and_restarts_a_dead_consumer(supervised, bot, caplog):
    caplog.set_level("INFO")
    results.ensure_running(bot)
    results.ensure_running(bot)
    assert Recorder.started == ["kafka:9092"] and results.consumer_running()
    assert "consumer started bootstrap=kafka:9092" in caplog.text
    results._CONSUMER.live = False
    supervised.now += 10                      # inside the backoff: no restart yet
    results.ensure_running(bot)
    assert Recorder.started == ["kafka:9092"]
    supervised.now += 30
    results.ensure_running(bot)
    assert Recorder.started == ["kafka:9092", "kafka:9092"]
    assert "consumer restarted bootstrap=kafka:9092" in caplog.text


def test_a_new_bootstrap_restarts_the_consumer(supervised, bot, monkeypatch):
    results.ensure_running(bot)
    old = results._CONSUMER
    supervised.now += 31
    monkeypatch.setattr(config, "KAFKA_BOOTSTRAP", "kafka2:9092")
    results.ensure_running(bot)
    assert old.stopped and Recorder.started == ["kafka:9092", "kafka2:9092"]


def test_stop_consumer_clears_it(supervised, bot):
    results.ensure_running(bot)
    old = results._CONSUMER
    results.stop_consumer()
    results.stop_consumer()                   # idempotent
    assert old.stopped and results._CONSUMER is None
    assert results.consumer_health() == results.ConsumerHealth(False, None, None)


@pytest.mark.kafka
def test_a_result_round_trips_through_a_real_broker(kafka_bootstrap, bot, monkeypatch):
    from confluent_kafka import Consumer, Producer
    from confluent_kafka.admin import AdminClient, NewTopic

    topic, group = f"v276-results-{uuid4().hex[:8]}", f"v276-test-{uuid4().hex[:8]}"
    admin = AdminClient({"bootstrap.servers": kafka_bootstrap})
    admin.create_topics([NewTopic(topic, num_partitions=1, replication_factor=1)])[topic].result(15)
    try:
        applied = _fake_apply(monkeypatch)
        producer = Producer({"bootstrap.servers": kafka_bootstrap})
        producer.produce(topic, key=b"E1", value=json.dumps(RESULT).encode())
        assert producer.flush(10) == 0
        consumer = results.ResultConsumer(bot, bootstrap=kafka_bootstrap, group=group,
                                          topic=topic, repo=object())
        monkeypatch.setattr(results, "_CONSUMER", consumer)
        consumer.start()
        healthy, deadline = False, time.monotonic() + 30
        while time.monotonic() < deadline and not (applied and healthy):
            time.sleep(0.2)
            healthy = results.consumer_health().healthy
        consumer.stop()
        assert [result["event_id"] for result, _, _ in applied] == ["E1"] and healthy
        check = Consumer({"bootstrap.servers": kafka_bootstrap, "group.id": group})
        [committed] = check.committed([TopicPartition(topic, 0)], timeout=10)
        check.close()
        assert committed.offset == 1
    finally:
        admin.delete_topics([topic])
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_kafka_results_consumer.py`
Expected: FAIL — `AttributeError: 'ResultConsumer' object has no attribute 'start'`, and `module ... has no attribute 'ensure_running'` / `'_LAST_START'`. The `kafka` test is skipped without `KAFKA_TEST_BOOTSTRAP`.

- [ ] **Step 3: Implement in `swingbot/commands/scanning/kafka_results.py`**

Imports: add `atexit`. In `__init__`, use `self._factory = factory or _default_factory`. Add `RESTART_BACKOFF_S = 30.0` and `_LAST_START = None` beside `_CONSUMER`.

```python
def _default_factory(conf: dict):
    from confluent_kafka import Consumer   # python mode never loads librdkafka
    return Consumer(conf)
```

Methods on `ResultConsumer`: `start()` returns when `alive()`; otherwise it calls `self._stop.clear()` and starts `self._thread = threading.Thread(target=self._run, name="kafka-results", daemon=True)`. `stop(timeout_s=5.0)` calls `self._stop.set()` and joins `_thread` with that timeout when it exists. `alive()` returns `self._thread is not None and self._thread.is_alive()`.

```python
    def _run(self) -> None:
        try:
            consumer = self._factory(self.config())
        except Exception as exc:
            swallowed(log, "ops.kafka_results_start", exc,
                      "kafka_results consumer not started bootstrap=%s", self.bootstrap,
                      level=logging.ERROR)
            return
        try:
            consumer.subscribe([self._topic])
            while not self._stop.is_set():
                self.step(consumer)
        except Exception as exc:
            swallowed(log, "ops.kafka_results_thread", exc, "kafka_results consumer thread died",
                      level=logging.ERROR)
        finally:
            self._close(consumer)
```

`_close(consumer)` wraps `consumer.close()` in a `try` whose `except Exception` calls `swallowed(log, "ops.kafka_results_close", exc, "kafka_results consumer close failed")`.

Module functions:

```python
def consumer_running() -> bool:
    return _CONSUMER is not None and _CONSUMER.alive()


def ensure_running(bot) -> None:
    """v276 supervisor, called by the delivery tick outside python mode: start the
    consumer, or restart a dead one at most once per RESTART_BACKOFF_S."""
    global _CONSUMER, _LAST_START
    if getattr(bot, "loop", None) is None:
        return
    bootstrap = config.KAFKA_BOOTSTRAP
    if consumer_running() and _CONSUMER.bootstrap == bootstrap:
        return
    now = _monotonic()
    if _LAST_START is not None and now - _LAST_START < RESTART_BACKOFF_S:
        return
    replaced = _CONSUMER is not None
    stop_consumer()
    _CONSUMER, _LAST_START = ResultConsumer(bot, bootstrap=bootstrap), now
    _CONSUMER.start()
    if replaced:
        log.warning("kafka_results consumer restarted bootstrap=%s", bootstrap)
    else:
        log.info("kafka_results consumer started bootstrap=%s", bootstrap)


def stop_consumer() -> None:
    global _CONSUMER
    consumer, _CONSUMER = _CONSUMER, None
    if consumer is not None:
        consumer.stop()


atexit.register(stop_consumer)
```

Confirm the tags are new: `git grep -n "ops.kafka_results_start\|ops.kafka_results_thread\|ops.kafka_results_close"` shows only this module.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_kafka_results_consumer.py`
Expected: PASS (22 passed, 1 skipped: V276-18's 15 and this task's 7, plus the skipped `kafka` test).

With the local broker up (`KAFKA_TEST_BOOTSTRAP=localhost:29092`; the override lines are in `testing-cost.md`), run `python -m pytest tests/commands/test_kafka_results_consumer.py -m kafka -v`.
Expected: PASS (1 test). If no local broker exists, skip this run and say so in the task report.

Run: `python -m pytest tests/infra/test_swallowed_ratchet.py -q` and `python scripts/dev/complexity_gate.py`
Expected: PASS; nothing reported for `kafka_results.py`.

- [ ] **Step 5: Commit**

```bash
git add swingbot/commands/scanning/kafka_results.py tests/commands/test_kafka_results_consumer.py
git commit -m "feat(v276): results consumer thread, supervisor with restart backoff, broker round trip"
```

