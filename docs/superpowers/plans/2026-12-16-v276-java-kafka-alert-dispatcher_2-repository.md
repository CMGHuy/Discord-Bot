# v276 — Java 25 + Kafka alert dispatcher, part 2: repository and characterisation golden

**Spec:** [2026-12-16-v276-java-kafka-alert-dispatcher-design.md](../specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md)
**Index:** [2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md](2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md) — Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V276-5..V276-8. V276-5..V276-7 add fenced writes to
`swingbot/core/db/repositories/notify_queue.py` (`NQ`); every one
read-modify-writes under `with_for_update()` (`_write` replaces the whole
`doc`), and no task adds an Alembic migration: the new keys are payload/doc
JSONB fields, and a missing key reads as "not handed off" / "not published".
V276-8 freezes today's sends and hooks into a golden before part 3 splits the
senders.

DB tests (`tests/db/`, suite `storage`) need `/replicate-prod-db` first and run
against the shared `swing-db` through the `db_conn` fixture. Every task verifies
with `python scripts/dev/testrun.py file <test>`; no task runs the full suite.
The controller commits; the commit steps below name the files and message only.

# Phase 2 — Repository and golden

### Task V276-5: Repository: `hand_off`, `record_delivered`, `record_phase_delivered`

**Model:** sonnet — three fenced Postgres writes on a known pattern, with real-DB tests.

**Files:**
- Modify: `swingbot/core/db/repositories/notify_queue.py` (constants under `DESTINATION_ERRORS`; helpers beside `_clear_lease`; methods after `acknowledge`)
- Create: `tests/db/test_notify_queue_handoff.py`

**Interfaces:**
- Consumes: v273's `NotifyQueueRepository.rehold` semantics (`docs/superpowers/plans/2026-12-15-v273-simple-first-alerts_1-config-outbox.md` Task V273-2) and payload keys `full_pending`, `mirror_posted`, `simple_done_at`; `alert_delivery.MIRROR_POSTED` (exists, `alert_delivery.py:55`) and `alert_delivery.SIMPLE_DONE_AT` (v273, V273-5). If V276-0 recorded a different realised name in the index `## Handoff`, use that.
- Produces (ledger, final):
  - `NotifyQueueRepository.hand_off(self, event_id: str, token: str, *, now: datetime, deadline: datetime, held_max_s: float, conn=None) -> bool`
  - `NotifyQueueRepository.record_delivered(self, event_id: str, message_ids: Sequence[str], *, now: datetime, conn=None) -> bool`
  - `NotifyQueueRepository.record_phase_delivered(self, event_id: str, message_ids: Sequence[str], *, now: datetime, hold_s: float, conn=None) -> bool`
  - module constants `HANDOFF_GRACE_S = 15`, `HANDED_OFF_AT = "handed_off_at"`, `HANDOFF_DEADLINE = "handoff_deadline"`, `HELD_UNTIL = "held_until"`, `DIRECT_ONCE = "direct_once"`, `MIRROR_MESSAGE_ID = "mirror_message_id"`, `MIRROR_POSTED_KEY = "mirror_posted"`, `SIMPLE_DONE_AT_KEY = "simple_done_at"` (payload keys) and `DELIVERED_MESSAGE_IDS = "delivered_message_ids"` (doc key).
  - private `NotifyQueueRepository._undelivered(self, connection, event_id) -> dict | None` (row lock, any lease) and module `_message_ids(message_ids) -> list[str]`, reused by V276-6/V276-7.

**Decisions this task pins (the spec leaves them open):**
- `hand_off` keeps `lease_token`/`lease_owner` (the result carries that token; `reschedule_handoff`, V276-6, is fenced on it) and **replaces** `lease_until` with `deadline + HANDOFF_GRACE_S`, never extends it. It stores `held_until = now + held_max_s` (index Handoff decision 3), so `claim_one` needs only a boolean later.
- `record_delivered` stores the last landed post's id in `delivered_message_id` (the full alert or the single post, as `acknowledge` does today) and every id, in post order, in doc `delivered_message_ids`.
- `record_phase_delivered` does **not** decrement `attempt_count` a second time: `hand_off` already gave the claim's attempt back, and the result is never applied to a row that was not handed off. Decrementing twice would forgive a real earlier failure, breaking `ALERT_MAX_ATTEMPTS`. Otherwise it does what `rehold` does. It also returns False, changing nothing, when the payload already carries `simple_done_at`, so a replayed simple-phase result, after a crash between the DB write and the offset commit, runs no hook twice. It drops `held_until`, because the hand-off's result has been applied.

- [ ] **Step 1: Write the failing tests**

Create `tests/db/test_notify_queue_handoff.py`:

```python
"""v276: hand-off fencing, delivered results that beat an expired lease, and the
v273 simple phase applied from a Java result -- against Postgres."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from swingbot.commands.scanning import alert_delivery
from swingbot.core.db.repositories import notify_queue as nq
from swingbot.core.db.repositories.notify_queue import NotifyQueueRepository
from swingbot.core.db.schema import manual_close_notify as queue
from swingbot.core.infra.lifecycle_events import make_event

NOW = datetime(2026, 12, 16, 15, tzinfo=timezone.utc)
DEADLINE = NOW + timedelta(seconds=20)


def _at(value):
    return value if isinstance(value, datetime) else datetime.fromisoformat(value)


def _row(repo, conn, event_id):
    return repo.list_all(conn=conn, where=queue.c.event_id == event_id)[0]


def _transition(stamp=NOW):
    at = stamp.isoformat()
    return make_event(transition_id=str(uuid4()), kind="plan_transition",
        target_channel_id="5", occurred_at=at,
        payload=dict(ticker="AAPL", direction="bullish", plan_id="P1", trade_id=None,
                     prior_status="PENDING", new_status="CANCELLED", reason="manual",
                     occurred_at=at))


def _alert(full_pending=True, stamp=NOW):
    plan_id, at = f"v276-{uuid4()}", stamp.isoformat()
    return make_event(transition_id=plan_id, kind="alert", target_channel_id="42",
        occurred_at=at,
        payload=dict(plan_id=plan_id, ticker="AAPL", occurred_at=at, analysed_at=1000.5,
                     embed=None, simple_embed=None, chart_path=None,
                     full_pending=full_pending))


def _handed_off(repo, conn, event):
    repo.enqueue(event, conn=conn)
    claim = repo.claim_one("relay", now=NOW, conn=conn)
    assert repo.hand_off(event["event_id"], claim["lease_token"], now=NOW,
                         deadline=DEADLINE, held_max_s=300, conn=conn)
    return claim


def test_keys_match_the_delivery_module():
    assert nq.MIRROR_POSTED_KEY == alert_delivery.MIRROR_POSTED
    assert nq.SIMPLE_DONE_AT_KEY == alert_delivery.SIMPLE_DONE_AT
    assert nq.HANDOFF_GRACE_S == 15


def test_hand_off_replaces_the_claim_lease_and_gives_the_attempt_back(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    claim = _handed_off(repo, db_conn, event)
    row = _row(repo, db_conn, event["event_id"])
    assert _at(row["lease_until"]) == DEADLINE + timedelta(seconds=15)   # not NOW + 120
    assert row["lease_token"] == claim["lease_token"]
    assert row["attempt_count"] == 0
    assert row["payload"][nq.HANDED_OFF_AT] == NOW.isoformat()
    assert row["payload"][nq.HANDOFF_DEADLINE] == DEADLINE.isoformat()
    assert row["payload"][nq.HELD_UNTIL] == (NOW + timedelta(seconds=300)).isoformat()
    assert row["payload"]["reason"] == "manual"                  # merged, not replaced
    assert repo.claim_one("other", now=NOW + timedelta(seconds=34), conn=db_conn) is None


def test_hand_off_is_fenced_on_token_lease_and_delivery(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    repo.enqueue(event, conn=db_conn)
    claim = repo.claim_one("relay", now=NOW, conn=db_conn)
    assert not repo.hand_off(event["event_id"], "not-the-token", now=NOW,
                             deadline=DEADLINE, held_max_s=300, conn=db_conn)
    late = NOW + timedelta(seconds=121)
    assert not repo.hand_off(event["event_id"], claim["lease_token"], now=late,
                             deadline=late + timedelta(seconds=20), held_max_s=300, conn=db_conn)
    assert _row(repo, db_conn, event["event_id"])["attempt_count"] == 1   # untouched


@pytest.mark.parametrize("now, deadline, held", [
    (NOW.replace(tzinfo=None), DEADLINE, 300), (NOW, NOW, 300), (NOW, DEADLINE, -1)])
def test_hand_off_rejects_bad_arguments(db_conn, now, deadline, held):
    with pytest.raises(ValueError):
        NotifyQueueRepository().hand_off("E", "tok", now=now, deadline=deadline,
                                         held_max_s=held, conn=db_conn)


def test_record_delivered_wins_over_an_expired_lease(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    _handed_off(repo, db_conn, event)
    later = NOW + timedelta(seconds=60)                          # lease ended at +35 s
    assert repo.record_delivered(event["event_id"], ["m1", 222], now=later, conn=db_conn)
    row = _row(repo, db_conn, event["event_id"])
    assert _at(row["delivered_at"]) == later
    assert row["delivered_message_id"] == "222"
    assert row[nq.DELIVERED_MESSAGE_IDS] == ["m1", "222"]
    assert row["lease_token"] is None and row["lease_until"] is None
    assert row["blocked"] is False and row["last_error"] is None
    assert repo.pending(conn=db_conn) == 0


def test_record_delivered_beats_a_reclaim_by_another_worker(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    _handed_off(repo, db_conn, event)
    later = NOW + timedelta(seconds=40)
    second = repo.claim_one("python", now=later, conn=db_conn)
    assert repo.record_delivered(event["event_id"], ["m1"], now=later, conn=db_conn)
    assert not repo.acknowledge(event["event_id"], second["lease_token"], "dup",
                                now=later, conn=db_conn)
    assert _row(repo, db_conn, event["event_id"])["delivered_message_id"] == "m1"


def test_record_delivered_is_idempotent_and_needs_ids(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    _handed_off(repo, db_conn, event)
    assert repo.record_delivered(event["event_id"], ["m1"], now=NOW, conn=db_conn)
    before = _row(repo, db_conn, event["event_id"])
    assert not repo.record_delivered(event["event_id"], ["m9"], now=NOW, conn=db_conn)
    assert _row(repo, db_conn, event["event_id"]) == before
    assert not repo.record_delivered("no-such-event", ["m1"], now=NOW, conn=db_conn)
    for bad in ([], [""], ["m1", " "]):
        with pytest.raises(ValueError, match="ack_identity_required"):
            repo.record_delivered(event["event_id"], bad, now=NOW, conn=db_conn)


def test_record_phase_delivered_holds_the_row_for_its_full_part(db_conn):
    repo, event = NotifyQueueRepository(), _alert(full_pending=True)
    _handed_off(repo, db_conn, event)
    acked = NOW + timedelta(seconds=50)                          # past the lease: still applied
    assert repo.record_phase_delivered(event["event_id"], ["mirror-1"], now=acked,
                                       hold_s=45, conn=db_conn)
    row = _row(repo, db_conn, event["event_id"])
    assert row["payload"][nq.MIRROR_POSTED_KEY] is True
    assert row["payload"][nq.MIRROR_MESSAGE_ID] == "mirror-1"
    assert row["payload"][nq.SIMPLE_DONE_AT_KEY] == acked.timestamp()   # v273 stores a float
    assert nq.HELD_UNTIL not in row["payload"]
    assert row["payload"][nq.HANDED_OFF_AT] == NOW.isoformat()   # "ever handed off" stays
    assert _at(row["next_attempt_at"]) == acked + timedelta(seconds=45)
    assert row["lease_token"] is None and row["delivered_at"] is None
    assert row["attempt_count"] == 0


def test_record_phase_delivered_is_due_at_once_when_the_full_part_is_ready(db_conn):
    repo, event = NotifyQueueRepository(), _alert(full_pending=False)
    _handed_off(repo, db_conn, event)
    assert repo.record_phase_delivered(event["event_id"], ["mirror-1"], now=NOW,
                                       hold_s=45, conn=db_conn)
    assert _at(_row(repo, db_conn, event["event_id"])["next_attempt_at"]) == NOW


def test_record_phase_delivered_keeps_earlier_failures_counted(db_conn):
    repo, event = NotifyQueueRepository(), _alert()
    repo.enqueue(event, conn=db_conn)
    first = repo.claim_one("relay", now=NOW, conn=db_conn)
    assert repo.reschedule(event["event_id"], first["lease_token"], now=NOW, delay_s=0,
                           error_code="timeout", blocked=False, conn=db_conn)
    second = repo.claim_one("relay", now=NOW, conn=db_conn)
    assert second["attempt_count"] == 2
    assert repo.hand_off(event["event_id"], second["lease_token"], now=NOW,
                         deadline=DEADLINE, held_max_s=300, conn=db_conn)
    assert repo.record_phase_delivered(event["event_id"], ["mirror-1"], now=NOW,
                                       hold_s=45, conn=db_conn)
    assert _row(repo, db_conn, event["event_id"])["attempt_count"] == 1   # the one failure


def test_record_phase_delivered_replay_and_delivered_rows_change_nothing(db_conn):
    repo, event = NotifyQueueRepository(), _alert()
    _handed_off(repo, db_conn, event)
    assert repo.record_phase_delivered(event["event_id"], ["mirror-1"], now=NOW,
                                       hold_s=45, conn=db_conn)
    before = _row(repo, db_conn, event["event_id"])
    later = NOW + timedelta(seconds=5)
    assert not repo.record_phase_delivered(event["event_id"], ["mirror-1"], now=later,
                                           hold_s=45, conn=db_conn)
    assert _row(repo, db_conn, event["event_id"]) == before
    assert repo.record_delivered(event["event_id"], ["full-1"], now=later, conn=db_conn)
    assert not repo.record_phase_delivered(event["event_id"], ["mirror-2"], now=later,
                                           hold_s=45, conn=db_conn)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run `/replicate-prod-db` first (skip it if a sibling task in this session already synced the replica).
Run: `python scripts/dev/testrun.py file tests/db/test_notify_queue_handoff.py`
Expected: FAIL — `AttributeError: module ... has no attribute 'MIRROR_POSTED_KEY'` / `'NotifyQueueRepository' object has no attribute 'hand_off'`.

- [ ] **Step 3: Implement in `swingbot/core/db/repositories/notify_queue.py`**

Module constants, under `DESTINATION_ERRORS` (the repository never imports `swingbot.commands`, so the two delivery keys are restated and pinned by `test_keys_match_the_delivery_module`):

```python
#: v276 hand-off to the Java dispatcher (payload keys unless noted).
HANDOFF_GRACE_S = 15                       # Java's 10 s Discord read timeout, plus margin
HANDED_OFF_AT = "handed_off_at"            # last hand-off; kept: "this row was ever handed off"
HANDOFF_DEADLINE = "handoff_deadline"      # Java starts no post after this
HELD_UNTIL = "held_until"                  # claim waits for the result consumer until then
DIRECT_ONCE = "direct_once"                # the next claim posts directly in Python
MIRROR_MESSAGE_ID = "mirror_message_id"    # the simple-channel mirror's Discord id
MIRROR_POSTED_KEY = "mirror_posted"        # = alert_delivery.MIRROR_POSTED
SIMPLE_DONE_AT_KEY = "simple_done_at"      # = alert_delivery.SIMPLE_DONE_AT (v273)
DELIVERED_MESSAGE_IDS = "delivered_message_ids"   # doc key: every landed post, in order
```

Helper beside `_clear_lease`:

```python
def _message_ids(message_ids) -> list[str]:
    ids = [str(value).strip() for value in (message_ids or ())]
    if not ids or not all(ids):
        raise ValueError("ack_identity_required")
    return ids
```

Methods after `acknowledge`. `_undelivered` is the row lock `mark_payload` already takes; switch `mark_payload` to call it (behaviour-preserving, same statement):

```python
    def _undelivered(self, connection, event_id):
        statement = sa.select(queue).where(queue.c.event_id == event_id,
                                           queue.c.delivered_at.is_(None)).with_for_update()
        row = connection.execute(statement).one_or_none()
        return None if row is None else self._record(row)

    def hand_off(self, event_id: str, token: str, *, now: datetime, deadline: datetime,
                 held_max_s: float, conn=None) -> bool:
        """v276: the relay published the row and the broker acked it. The claim's
        120 s lease is replaced by `deadline + HANDOFF_GRACE_S` (fencing rule 2);
        the claim's attempt is given back (a hand-off is not a failed attempt).
        False when the row is not owned (stale token, lease lost, delivered)."""
        _check_now(now)
        _check_now(deadline)
        if not token or deadline <= now or held_max_s < 0:
            raise ValueError("invalid_handoff")
        with self._tx(conn) as connection:
            event = self._owned(connection, event_id, token, now)
            if event is None:
                return False
            payload = {**event["payload"], HANDED_OFF_AT: now.isoformat(),
                       HANDOFF_DEADLINE: deadline.isoformat(),
                       HELD_UNTIL: (now + timedelta(seconds=held_max_s)).isoformat()}
            validate_payload(event["kind"], payload)
            event.update(payload=payload,
                         lease_until=(deadline + timedelta(seconds=HANDOFF_GRACE_S)).isoformat(),
                         attempt_count=max(0, int(event.get("attempt_count", 0)) - 1))
            self._write(connection, event)
        return True
```

`record_delivered(self, event_id: str, message_ids: Sequence[str], *, now: datetime, conn=None) -> bool`: `_check_now(now)`, `ids = _message_ids(message_ids)` (before the transaction), lock with `_undelivered` (never `_owned`: fencing rule 4), False when None; then `event.update(delivered_message_id=ids[-1], delivered_at=now.isoformat(), blocked=False, last_error=None)`, `event[DELIVERED_MESSAGE_IDS] = ids`, `_clear_lease(event)`, `_write`, True.

`record_phase_delivered(self, event_id: str, message_ids: Sequence[str], *, now: datetime, hold_s: float, conn=None) -> bool`: `_check_now(now)`; `ids = _message_ids(message_ids)`; `hold_s < 0` raises `ValueError("invalid_retry_state")` (as `rehold`); lock with `_undelivered`; False when None **or** `SIMPLE_DONE_AT_KEY in event["payload"]`. Then build `payload` = the stored payload without `HELD_UNTIL`, updated with `{MIRROR_POSTED_KEY: True, MIRROR_MESSAGE_ID: ids[0], SIMPLE_DONE_AT_KEY: now.timestamp()}` (a float, as v273 writes `time.time()`: `_full_stages` calls `float()` on it); `validate_payload(event["kind"], payload)`; due = `now + timedelta(seconds=hold_s)` when `payload.get("full_pending") is True`, else `now`; `event.update(payload=payload, next_attempt_at=due.isoformat())`; `_clear_lease(event)`; `_write`; True. Leave `attempt_count` alone (Decisions above). `Sequence` comes from `collections.abc`.

Every method stays well under complexity 15. No `except` is added.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/db/test_notify_queue_handoff.py`
Expected: PASS, `0 failed`.
Run: `python scripts/dev/testrun.py file tests/db/test_notify_queue_delivery.py` and `python scripts/dev/testrun.py file tests/db/test_notify_queue_alert_kind.py` (the `mark_payload` switch to `_undelivered`)
Expected: PASS, `0 failed`, with no change to their pass counts.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/db/repositories/notify_queue.py tests/db/test_notify_queue_handoff.py
git commit -m "feat(v276): notify_queue hand_off, record_delivered, record_phase_delivered"
```

### Task V276-6: Repository: held-row claim filter, `get`, `defer`, `reschedule_handoff`, `handoff_status`, `earlier_undelivered`, `direct_once` spent on ack

**Model:** sonnet — SQL filters on JSONB paths with real-row tests; the legacy-row case is pinned.

**Files:**
- Modify: `swingbot/core/db/repositories/notify_queue.py` (`claim_one`, `acknowledge`, `reschedule`; new methods after `record_phase_delivered`)
- Create: `tests/db/test_notify_queue_claim_hold.py`

**Interfaces:**
- Consumes: V276-5's constants `HANDED_OFF_AT`, `HANDOFF_DEADLINE`, `HELD_UNTIL`, `DIRECT_ONCE`, `MIRROR_MESSAGE_ID`, `HANDOFF_GRACE_S`, `NotifyQueueRepository.hand_off`, `NotifyQueueRepository._undelivered`.
- Produces (ledger, final):
  - `claim_one(self, owner: str, *, now, results_healthy: bool = True, conn=None) -> dict | None`. While `results_healthy` is False, it skips a row whose payload `held_until` is later than `now`. A missing key or JSON null is "not held". With True it is today's statement, unchanged.
  - `get(self, event_id: str, *, conn=None) -> dict | None` (any row, delivered or not; no lock)
  - `defer(self, event_id: str, token: str, *, now, delay_s: float, conn=None) -> bool`. It is fenced like `reschedule`. It sets `next_attempt_at = now + delay_s`, takes `attempt_count` down by 1 (floor 0) and clears the lease. It leaves `last_error`, `blocked` and the payload alone.
  - `reschedule_handoff(self, event_id: str, token: str, *, now, delay_s: float, error_code: str, direct_once: bool = False, updates: dict | None = None, conn=None) -> bool`. It is fenced, merges `updates` into the payload, drops `held_until`, sets `direct_once: True` when asked, takes `attempt_count` up by 1, sets `last_error=error_code` and `blocked=False`, and clears the lease.
  - `handoff_status(self, *, now, conn=None) -> dict` with keys `handed_off`, `in_flight`, `held` (ints) and `oldest_due_s` (float or None). It counts undelivered rows only.
  - `earlier_undelivered(self, event: dict, *, conn=None) -> bool`
  - `acknowledge` and `reschedule` drop payload `direct_once` in the same write.

**Definitions this task pins (consumers: V276-14 relay, V276-17 results, V276-18 consumer, V276-22/23 ops watch):**
- `handed_off`: undelivered rows whose payload has `handed_off_at`.
- `in_flight`: handed-off rows with `held_until` set and `now < lease_until <= handoff_deadline + 15 s`, so Java still owns them. A row Python re-claimed after the hand-off lease ran out (a 120 s lease) does not count.
- `held`: rows with `held_until > now` and no live lease. These wait only on the result consumer. Whether they are actually held depends on the consumer's health, which the caller knows.
- `oldest_due_s`: `now − min(next_attempt_at)` over undelivered rows already due, else None.
- `earlier_undelivered(event)` is True iff another undelivered row has the same payload `plan_id` and an earlier `(queued_at, event_id)`. It is False, with no query, when the payload has no `plan_id` (the status kinds).
- `held_until` is dropped by every write that applies the hand-off's result (`reschedule_handoff` here, `record_phase_delivered` in V276-5). A row whose result has been applied is never held.

- [ ] **Step 1: Write the failing tests**

Create `tests/db/test_notify_queue_claim_hold.py`:

```python
"""v276: the held-row claim filter (fencing rules 4-5), the hand-off status the
ops watch reads, the ordering-gate query and the one-cycle `direct_once`."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from swingbot.core.db.repositories import notify_queue as nq
from swingbot.core.db.repositories.notify_queue import NotifyQueueRepository
from swingbot.core.db.schema import manual_close_notify as queue
from swingbot.core.infra.lifecycle_events import make_event

NOW = datetime(2026, 12, 16, 15, tzinfo=timezone.utc)
DEADLINE = NOW + timedelta(seconds=20)          # lease_until = NOW + 35 s


def _at(value):
    return value if isinstance(value, datetime) else datetime.fromisoformat(value)


def _row(repo, conn, event_id):
    return repo.list_all(conn=conn, where=queue.c.event_id == event_id)[0]


def _transition(stamp=NOW, plan_id="P1"):
    at = stamp.isoformat()
    return make_event(transition_id=str(uuid4()), kind="plan_transition",
        target_channel_id="5", occurred_at=at,
        payload=dict(ticker="AAPL", direction="bullish", plan_id=plan_id, trade_id=None,
                     prior_status="PENDING", new_status="CANCELLED", reason="manual",
                     occurred_at=at))


def _handed_off(repo, conn, event, *, at=NOW, deadline=DEADLINE):
    repo.enqueue(event, conn=conn)
    claim = repo.claim_one("relay", now=at, conn=conn)
    assert claim["event_id"] == event["event_id"]
    assert repo.hand_off(event["event_id"], claim["lease_token"], now=at,
                         deadline=deadline, held_max_s=300, conn=conn)
    return claim


def test_an_unhealthy_consumer_holds_a_handed_off_row_up_to_held_until(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    _handed_off(repo, db_conn, event)
    after_lease = NOW + timedelta(seconds=40)
    assert repo.claim_one("python", now=after_lease, results_healthy=False, conn=db_conn) is None
    bounded = NOW + timedelta(seconds=300)                       # rule 5: the wait is bounded
    claim = repo.claim_one("python", now=bounded, results_healthy=False, conn=db_conn)
    assert claim["event_id"] == event["event_id"]


def test_a_healthy_consumer_reclaims_after_the_lease(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    _handed_off(repo, db_conn, event)
    assert repo.claim_one("python", now=NOW + timedelta(seconds=34), conn=db_conn) is None
    claim = repo.claim_one("python", now=NOW + timedelta(seconds=35), conn=db_conn)
    assert claim["event_id"] == event["event_id"]


@pytest.mark.parametrize("held_value", ["absent", None])
def test_legacy_rows_stay_claimable_while_the_consumer_is_unhealthy(db_conn, held_value):
    repo, event = NotifyQueueRepository(), _transition()
    repo.enqueue(event, conn=db_conn)
    if held_value is None:
        assert repo.mark_payload(event["event_id"], {nq.HELD_UNTIL: None}, conn=db_conn)
    claim = repo.claim_one("python", now=NOW, results_healthy=False, conn=db_conn)
    assert claim is not None and claim["event_id"] == event["event_id"]


def test_a_held_row_never_blocks_the_rows_behind_it(db_conn):
    repo = NotifyQueueRepository()
    held = _transition(stamp=NOW - timedelta(seconds=10), plan_id="P-held")
    _handed_off(repo, db_conn, held, at=NOW - timedelta(seconds=10),
                deadline=NOW + timedelta(seconds=10))
    behind = _transition(plan_id="P-behind")
    repo.enqueue(behind, conn=db_conn)
    claim = repo.claim_one("python", now=NOW + timedelta(seconds=30),
                           results_healthy=False, conn=db_conn)
    assert claim["event_id"] == behind["event_id"]


def test_get_reads_any_row(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    assert repo.get(event["event_id"], conn=db_conn) is None
    repo.enqueue(event, conn=db_conn)
    assert repo.get(event["event_id"], conn=db_conn)["payload"]["plan_id"] == "P1"


def test_defer_spends_no_attempt_and_keeps_the_error(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    repo.enqueue(event, conn=db_conn)
    claim = repo.claim_one("relay", now=NOW, conn=db_conn)
    assert not repo.defer(event["event_id"], "stale", now=NOW, delay_s=1, conn=db_conn)
    assert repo.defer(event["event_id"], claim["lease_token"], now=NOW, delay_s=1, conn=db_conn)
    row = _row(repo, db_conn, event["event_id"])
    assert row["attempt_count"] == 0
    assert _at(row["next_attempt_at"]) == NOW + timedelta(seconds=1)
    assert row["lease_token"] is None and row["last_error"] is None
    with pytest.raises(ValueError):
        repo.defer(event["event_id"], "tok", now=NOW, delay_s=-1, conn=db_conn)


def test_reschedule_handoff_counts_the_attempt_and_releases_the_hold(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    claim = _handed_off(repo, db_conn, event)
    at = NOW + timedelta(seconds=10)
    assert repo.reschedule_handoff(event["event_id"], claim["lease_token"], now=at,
        delay_s=15, error_code="discord_5xx", direct_once=True,
        updates={nq.MIRROR_MESSAGE_ID: "m1"}, conn=db_conn)
    row = _row(repo, db_conn, event["event_id"])
    assert row["attempt_count"] == 1                 # claim +1, hand_off -1, failed result +1
    assert row["payload"][nq.DIRECT_ONCE] is True
    assert row["payload"][nq.MIRROR_MESSAGE_ID] == "m1"
    assert nq.HELD_UNTIL not in row["payload"]
    assert row["payload"][nq.HANDED_OFF_AT] == NOW.isoformat()
    assert row["last_error"] == "discord_5xx" and row["blocked"] is False
    assert _at(row["next_attempt_at"]) == at + timedelta(seconds=15)
    assert row["lease_token"] is None
    claim = repo.claim_one("python", now=at + timedelta(seconds=15),
                           results_healthy=False, conn=db_conn)
    assert claim["event_id"] == event["event_id"]   # the result was applied: not held


def test_reschedule_handoff_is_fenced_and_validated(db_conn):
    repo, event = NotifyQueueRepository(), _transition()
    _handed_off(repo, db_conn, event)
    assert not repo.reschedule_handoff(event["event_id"], "stale", now=NOW, delay_s=0,
                                       error_code="expired", conn=db_conn)
    with pytest.raises(ValueError, match="invalid_retry_state"):
        repo.reschedule_handoff(event["event_id"], "tok", now=NOW, delay_s=0,
                                error_code="Bad Code", conn=db_conn)


def test_direct_once_is_spent_by_acknowledge_and_reschedule_but_not_defer(db_conn):
    repo = NotifyQueueRepository()
    acked, retried = _transition(plan_id="P-a"), _transition(plan_id="P-r")
    for event in (acked, retried):
        repo.enqueue(event, conn=db_conn)
        assert repo.mark_payload(event["event_id"], {nq.DIRECT_ONCE: True}, conn=db_conn)
    first = repo.claim_one("python", now=NOW, conn=db_conn)
    assert repo.defer(first["event_id"], first["lease_token"], now=NOW, delay_s=0, conn=db_conn)
    assert _row(repo, db_conn, first["event_id"])["payload"][nq.DIRECT_ONCE] is True
    by_id = {}
    for _ in range(2):
        claim = repo.claim_one("python", now=NOW, conn=db_conn)
        by_id[claim["event_id"]] = claim["lease_token"]
    assert repo.acknowledge(acked["event_id"], by_id[acked["event_id"]], "m1",
                            now=NOW, conn=db_conn)
    assert repo.reschedule(retried["event_id"], by_id[retried["event_id"]], now=NOW,
                           delay_s=5, error_code="timeout", blocked=False, conn=db_conn)
    for event in (acked, retried):
        assert nq.DIRECT_ONCE not in _row(repo, db_conn, event["event_id"])["payload"]


def test_handoff_status_counts_in_flight_held_and_the_oldest_due(db_conn):
    repo = NotifyQueueRepository()
    assert repo.handoff_status(now=NOW, conn=db_conn) == dict(
        handed_off=0, in_flight=0, held=0, oldest_due_s=None)
    done = _transition(plan_id="P-done")
    _handed_off(repo, db_conn, done)
    assert repo.record_delivered(done["event_id"], ["m1"], now=NOW, conn=db_conn)
    reclaimed = _transition(plan_id="P-reclaimed")
    _handed_off(repo, db_conn, reclaimed)                        # lease ends NOW + 35 s
    one = NOW + timedelta(seconds=1)
    held = _transition(stamp=one, plan_id="P-held")
    _handed_off(repo, db_conn, held, at=one, deadline=one + timedelta(seconds=20))  # lease +36 s
    again = repo.claim_one("python", now=NOW + timedelta(seconds=35), conn=db_conn)
    assert again["event_id"] == reclaimed["event_id"]           # Python re-claims: 120 s lease
    at = NOW + timedelta(seconds=40)
    flying = _transition(stamp=at, plan_id="P-flying")
    repo.enqueue(flying, conn=db_conn)
    claim = repo.claim_one("relay", now=at, results_healthy=False, conn=db_conn)
    assert claim["event_id"] == flying["event_id"]              # `held` is held, so skipped
    assert repo.hand_off(flying["event_id"], claim["lease_token"], now=at,
                         deadline=at + timedelta(seconds=20), held_max_s=300, conn=db_conn)
    late = _transition(stamp=NOW - timedelta(seconds=200), plan_id="P-late")
    repo.enqueue(late, conn=db_conn)                             # due since NOW - 200 s
    assert repo.handoff_status(now=at, conn=db_conn) == dict(
        handed_off=3, in_flight=1, held=1, oldest_due_s=240.0)
```

The rows at `at = NOW + 40 s` are as follows:
- `held` was handed off, its lease ended at +36 s and its `held_until` is +301 s, so it counts in `held`.
- `reclaimed` was handed off, then re-claimed by Python with a 120 s lease, so it counts as handed off only.
- `flying` was handed off at +40 s with its lease ending at +75 s, which is `handoff_deadline` + 15 s, so it counts in `in_flight`.
- `late` was never claimed and has been due since −200 s, so `oldest_due_s` is 240.
- The delivered `done` row counts nowhere.

```python
def test_earlier_undelivered_orders_rows_of_one_plan(db_conn):
    repo, plan = NotifyQueueRepository(), f"P-{uuid4()}"
    first = _transition(stamp=NOW, plan_id=plan)
    second = _transition(stamp=NOW + timedelta(seconds=1), plan_id=plan)
    other = _transition(stamp=NOW - timedelta(seconds=5), plan_id=f"P-{uuid4()}")
    for event in (first, second, other):
        repo.enqueue(event, conn=db_conn)
    assert repo.earlier_undelivered(second, conn=db_conn)
    assert not repo.earlier_undelivered(first, conn=db_conn)
    assert not repo.earlier_undelivered(other, conn=db_conn)
    claim = repo.claim_one("python", now=NOW, conn=db_conn)      # `other` is oldest
    assert repo.acknowledge(claim["event_id"], claim["lease_token"], "m0", now=NOW, conn=db_conn)
    claim = repo.claim_one("python", now=NOW, conn=db_conn)
    assert claim["event_id"] == first["event_id"]
    assert repo.acknowledge(first["event_id"], claim["lease_token"], "m1", now=NOW, conn=db_conn)
    assert not repo.earlier_undelivered(second, conn=db_conn)


def test_earlier_undelivered_breaks_a_queued_at_tie_by_event_id(db_conn):
    repo, plan = NotifyQueueRepository(), f"P-{uuid4()}"
    pair = [_transition(stamp=NOW, plan_id=plan) for _ in range(2)]
    for event in pair:
        repo.enqueue(event, conn=db_conn)
    assert sorted(repo.earlier_undelivered(e, conn=db_conn) for e in pair) == [False, True]


def test_rows_without_a_plan_are_never_ordered(db_conn):
    status = dict(event_id="S1", kind="bear_regime", queued_at=NOW.isoformat(), payload={})
    assert NotifyQueueRepository().earlier_undelivered(status, conn=db_conn) is False
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/db/test_notify_queue_claim_hold.py`
Expected: FAIL — `TypeError: claim_one() got an unexpected keyword argument 'results_healthy'` and `AttributeError` for `get` / `defer` / `reschedule_handoff` / `handoff_status` / `earlier_undelivered`.

- [ ] **Step 3: Implement in `swingbot/core/db/repositories/notify_queue.py`**

JSONB path helpers at module level (`#>>` of a missing key or JSON null is SQL NULL, which keeps legacy rows claimable):

```python
_TS = sa.TIMESTAMP(timezone=True)


def _payload_text(key):
    return queue.c.doc[("payload", key)].astext


def _payload_time(key):
    return sa.cast(_payload_text(key), _TS)


def _not_held(now):
    """v276 fencing rule 4/5: a handed-off row waits for the result consumer
    until its `held_until`; a row without the key (JSON null) is not held."""
    held = _payload_time(HELD_UNTIL)
    return sa.or_(held.is_(None), held <= now)


def _without(payload: dict, *keys) -> dict:
    return {key: value for key, value in payload.items() if key not in keys}
```

- `claim_one`: add `results_healthy: bool = True`. Build `available` as today, then `if not results_healthy: available = sa.and_(available, _not_held(now))`. Nothing else changes.
- `acknowledge` and `reschedule`: just before `_clear_lease(event)`, set `event["payload"] = _without(event["payload"], DIRECT_ONCE)`.
- `get`: `self.list_all(conn=conn, where=queue.c.event_id == event_id)`, the first item or None.
- `defer`: `_check_now(now)`; raise `ValueError("invalid_retry_state")` when `not token or delay_s < 0`; lock it with `_owned`, which returns False when None; set `next_attempt_at` and `attempt_count = max(0, n - 1)`; `_clear_lease`; `_write`; True.
- `reschedule_handoff`: check the arguments exactly as `reschedule` does (the same regex on `error_code`); lock with `_owned` (False when None); `payload = _without({**event["payload"], **(updates or {})}, HELD_UNTIL)`; when `direct_once`, `payload[DIRECT_ONCE] = True`; `validate_payload(event["kind"], payload)`; `event.update(payload=payload, next_attempt_at=…, last_error=error_code, blocked=False, attempt_count=int(event.get("attempt_count", 0)) + 1)`; `_clear_lease`; `_write`; True. It never logs `lifecycle blocked` (it never blocks).
- `handoff_status`: one `select` of four filtered aggregates over `delivered_at IS NULL`. The interval below is a bound parameter: psycopg adapts `timedelta` to `interval`.

```python
    def handoff_status(self, *, now, conn=None) -> dict:
        _check_now(now)
        handed = _payload_text(HANDED_OFF_AT).is_not(None)
        held_until = _payload_time(HELD_UNTIL)
        grace = _payload_time(HANDOFF_DEADLINE) + timedelta(seconds=HANDOFF_GRACE_S)
        live = queue.c.lease_until > now
        statement = sa.select(
            sa.func.count().filter(handed),
            sa.func.count().filter(sa.and_(held_until.is_not(None), live,
                                           queue.c.lease_until <= grace)),
            sa.func.count().filter(sa.and_(held_until > now, sa.not_(live)
                                           | queue.c.lease_until.is_(None))),
            sa.func.min(queue.c.next_attempt_at).filter(queue.c.next_attempt_at <= now),
        ).select_from(queue).where(queue.c.delivered_at.is_(None))
        with self._tx(conn) as connection:
            handed_off, in_flight, held, oldest = connection.execute(statement).one()
        due = None if oldest is None else max(0.0, (now - oldest).total_seconds())
        return dict(handed_off=int(handed_off), in_flight=int(in_flight), held=int(held),
                    oldest_due_s=due)
```

- `earlier_undelivered`: `plan_id = (event.get("payload") or {}).get("plan_id")`; return False when it is falsy. Otherwise `queued = _instant(event["queued_at"])`, then `sa.select(sa.literal(True)).select_from(queue).where(queue.c.delivered_at.is_(None), _payload_text("plan_id") == str(plan_id), queue.c.event_id != event["event_id"], sa.or_(queue.c.queued_at < queued, sa.and_(queue.c.queued_at == queued, queue.c.event_id < event["event_id"]))).limit(1)`, giving `scalar_one_or_none() is not None`.

Each method stays under complexity 15. No `except` is added.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/db/test_notify_queue_claim_hold.py`
Expected: PASS, `0 failed`.
Run: `python scripts/dev/testrun.py file tests/db/test_notify_queue_delivery.py` and `python scripts/dev/testrun.py file tests/db/test_notify_queue_handoff.py`
Expected: PASS, `0 failed` (the default `results_healthy=True` keeps today's claim).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/db/repositories/notify_queue.py tests/db/test_notify_queue_claim_hold.py
git commit -m "feat(v276): notify_queue held-row claim filter, defer, reschedule_handoff, handoff_status"
```

### Task V276-7: Repository: `mark_event_published`, `unpublished`, prune cutoff

**Model:** sonnet — two plain queries and one added prune clause, with real-DB tests and one tick fake.

**Files:**
- Modify: `swingbot/core/db/repositories/notify_queue.py` (`EVENT_PUBLISHED_AT` beside the V276-5 constants; `prune_delivered`; new methods after `handoff_status`)
- Modify: `swingbot/commands/scanning/lifecycle_delivery.py` (`_prune`, new `_publish_cutoff`, import `config`)
- Modify: `tests/commands/test_lifecycle_delivery.py` (the `Repo.prune_delivered` fake, the `fail` stub at line 206, two new tests)
- Modify: `tests/commands/test_alert_delivery.py:357` (its `Repo.prune_delivered` fake gains `publish_since=None`. Otherwise the tick's prune raises `TypeError`, which `_prune` swallows silently.)
- Create: `tests/db/test_notify_queue_events.py`

**Interfaces:**
- Consumes: V276-1 `config.PLAN_EVENTS_PUBLISH: str` (`"off"`/`"on"`) and `config.plan_events_since() -> datetime | None`; V276-5/V276-6 repository (no new symbol needed).
- Produces (ledger, final):
  - doc key `EVENT_PUBLISHED_AT = "event_published_at"` (top-level `doc`, outside `payload` and its validator)
  - `mark_event_published(self, event_id: str, *, now, conn=None) -> bool`: writes `doc.event_published_at = now.isoformat()` on any row, delivered or not. It returns False when the row is absent or already marked, and the first mark stands.
  - `unpublished(self, *, since: datetime, limit: int = 50, conn=None) -> list[dict]`: rows with `queued_at >= since` and no `event_published_at`, delivered or not, in `(queued_at, event_id)` order. Whether the payload is complete is decided by the publisher (V276-20), not here.
  - `prune_delivered(self, *, now, publish_since: datetime | None = None, conn=None) -> int`. With `publish_since` set, a row is pruned only when `queued_at < publish_since` or it carries `event_published_at`. With None it is today's statement.
  - `lifecycle_delivery._publish_cutoff() -> datetime | None`: `config.plan_events_since()` while `config.PLAN_EVENTS_PUBLISH == "on"`, else None.

- [ ] **Step 1: Write the failing tests**

Create `tests/db/test_notify_queue_events.py`:

```python
"""v276: the publish marks the plan-event publisher writes, the rows it reads,
and the prune cutoff that keeps an unpublished row until its event is out."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from swingbot.core.db.repositories import notify_queue as nq
from swingbot.core.db.repositories.notify_queue import NotifyQueueRepository
from swingbot.core.db.schema import manual_close_notify as queue
from swingbot.core.infra.lifecycle_events import make_event

NOW = datetime(2026, 12, 16, 15, tzinfo=timezone.utc)
LATER = NOW + timedelta(hours=1)
PRUNE_AT = LATER + timedelta(days=8)


def _row(repo, conn, event_id):
    return repo.list_all(conn=conn, where=queue.c.event_id == event_id)[0]


def _transition(stamp):
    at = stamp.isoformat()
    return make_event(transition_id=str(uuid4()), kind="plan_transition",
        target_channel_id="5", occurred_at=at,
        payload=dict(ticker="AAPL", direction="bullish", plan_id=f"P-{uuid4()}",
                     trade_id=None, prior_status="PENDING", new_status="CANCELLED",
                     reason="manual", occurred_at=at))


def _delivered(repo, conn, stamp):
    event = _transition(stamp)
    repo.enqueue(event, conn=conn)
    claim = repo.claim_one("python", now=LATER, conn=conn)
    assert claim["event_id"] == event["event_id"]
    assert repo.acknowledge(event["event_id"], claim["lease_token"], "m1", now=LATER, conn=conn)
    return event


def test_mark_event_published_marks_any_row_once(db_conn):
    repo = NotifyQueueRepository()
    done = _delivered(repo, db_conn, NOW - timedelta(seconds=1))  # first: the claim sees only it
    pending = _transition(NOW)
    repo.enqueue(pending, conn=db_conn)
    payload = _row(repo, db_conn, pending["event_id"])["payload"]
    assert repo.mark_event_published(pending["event_id"], now=NOW, conn=db_conn)
    row = _row(repo, db_conn, pending["event_id"])
    assert row[nq.EVENT_PUBLISHED_AT] == NOW.isoformat()
    assert row["payload"] == payload                             # outside payload
    assert not repo.mark_event_published(pending["event_id"], now=LATER, conn=db_conn)
    assert _row(repo, db_conn, pending["event_id"])[nq.EVENT_PUBLISHED_AT] == NOW.isoformat()
    assert repo.mark_event_published(done["event_id"], now=LATER, conn=db_conn)
    assert not repo.mark_event_published("no-such-event", now=NOW, conn=db_conn)


def test_unpublished_reads_from_the_cutoff_in_queue_order(db_conn):
    repo = NotifyQueueRepository()
    delivered = _delivered(repo, db_conn, NOW + timedelta(seconds=1))  # first: the claim sees only it
    before = _transition(NOW - timedelta(seconds=10))
    first, published = _transition(NOW), _transition(NOW + timedelta(seconds=2))
    for event in (before, first, published):
        repo.enqueue(event, conn=db_conn)
    assert repo.mark_event_published(published["event_id"], now=NOW, conn=db_conn)
    since = NOW - timedelta(seconds=5)
    rows = repo.unpublished(since=since, conn=db_conn)
    assert [row["event_id"] for row in rows] == [first["event_id"], delivered["event_id"]]
    assert [r["event_id"] for r in repo.unpublished(since=since, limit=1, conn=db_conn)] == [
        first["event_id"]]
    assert repo.unpublished(since=NOW + timedelta(days=1), conn=db_conn) == []


@pytest.mark.parametrize("since, limit", [(NOW.replace(tzinfo=None), 50), (NOW, 0)])
def test_unpublished_rejects_bad_arguments(db_conn, since, limit):
    with pytest.raises(ValueError):
        NotifyQueueRepository().unpublished(since=since, limit=limit, conn=db_conn)


def test_prune_keeps_unpublished_rows_at_or_after_the_cutoff(db_conn):
    repo = NotifyQueueRepository()
    old = _delivered(repo, db_conn, NOW - timedelta(hours=1))     # before the cutoff
    at_cutoff = _delivered(repo, db_conn, NOW)                    # unpublished: kept
    published = _delivered(repo, db_conn, NOW + timedelta(seconds=1))
    assert repo.mark_event_published(published["event_id"], now=LATER, conn=db_conn)
    assert repo.prune_delivered(now=PRUNE_AT, publish_since=NOW, conn=db_conn) == 2
    left = repo.list_all(conn=db_conn, where=queue.c.event_id.in_(
        [old["event_id"], at_cutoff["event_id"], published["event_id"]]))
    assert [row["event_id"] for row in left] == [at_cutoff["event_id"]]
    assert repo.prune_delivered(now=PRUNE_AT, conn=db_conn) == 1  # publishing off: today's rule
```

In `tests/commands/test_lifecycle_delivery.py`, give the `Repo` fake a cutoff list and the new keyword (existing assertions on `repo.prunes` keep working), and make the `fail` stub at line 206 `def fail(*, now, publish_since=None):`:

```python
        self.prune_cutoffs = []          # in __init__

    def prune_delivered(self, *, now, publish_since=None):
        self.prunes.append(now)
        self.prune_cutoffs.append(publish_since)
        return 0
```

Add `from swingbot import config` to the file's imports, and the two tick tests:

```python
def test_prune_passes_no_cutoff_while_plan_events_are_off(monkeypatch):
    monkeypatch.setattr(config, "PLAN_EVENTS_PUBLISH", "off", raising=False)
    monkeypatch.setattr(config, "PLAN_EVENTS_SINCE", "2026-12-20T00:00:00+00:00", raising=False)
    repo = Repo()
    run(repo, monkeypatch, AsyncMock())
    assert repo.prune_cutoffs == [None]


def test_prune_keeps_rows_after_the_cutoff_while_plan_events_publish(monkeypatch):
    monkeypatch.setattr(config, "PLAN_EVENTS_PUBLISH", "on", raising=False)
    monkeypatch.setattr(config, "PLAN_EVENTS_SINCE", "2026-12-20T00:00:00+00:00", raising=False)
    repo = Repo()
    run(repo, monkeypatch, AsyncMock())
    assert repo.prune_cutoffs == [datetime(2026, 12, 20, tzinfo=timezone.utc)]
```

In `tests/commands/test_alert_delivery.py:357`, change the fake to `def prune_delivered(self, *, now, publish_since=None):`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/db/test_notify_queue_events.py`
Expected: FAIL — `AttributeError: module ... has no attribute 'EVENT_PUBLISHED_AT'` / no `mark_event_published`.
Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_delivery.py`
Expected: FAIL in `test_prune_keeps_rows_after_the_cutoff_while_plan_events_publish` only (`[None] != [datetime(2026, 12, 20, ...)]`: `_prune` does not pass the cutoff yet); the `off` test already passes.

- [ ] **Step 3: Implement**

`swingbot/core/db/repositories/notify_queue.py`:

```python
EVENT_PUBLISHED_AT = "event_published_at"          # doc key (v276 plan-events publisher)
```

- `mark_event_published`: `_check_now(now)`; lock the row with `sa.select(queue).where(queue.c.event_id == event_id).with_for_update()`, with no delivery filter (any row). It returns False when the row is absent or `event.get(EVENT_PUBLISHED_AT)` is already set. Otherwise it sets `event[EVENT_PUBLISHED_AT] = now.isoformat()`, then `_write` and returns True. It never touches `payload`, so no `validate_payload` runs.
- `unpublished`:

```python
    def unpublished(self, *, since: datetime, limit: int = 50, conn=None) -> list[dict]:
        """v276: rows the plan-event publisher has not marked, oldest first, from
        `PLAN_EVENTS_SINCE` on -- delivered or not (older rows are never published)."""
        _check_now(since)
        if limit <= 0:
            raise ValueError("invalid_limit")
        statement = sa.select(queue).where(
            queue.c.queued_at >= since, queue.c.doc[EVENT_PUBLISHED_AT].astext.is_(None)
        ).order_by(queue.c.queued_at, queue.c.event_id).limit(limit)
        with self._tx(conn) as connection:
            return [self._record(row) for row in connection.execute(statement)]
```

- `prune_delivered`: add `publish_since: datetime | None = None`. Keep the three existing conditions. When `publish_since` is not None, `_check_now(publish_since)` and add `sa.or_(queue.c.queued_at < publish_since, queue.c.doc[EVENT_PUBLISHED_AT].astext.is_not(None))`.

`swingbot/commands/scanning/lifecycle_delivery.py`: add `from swingbot import config` with the other `swingbot` imports, and:

```python
def _publish_cutoff():
    """v276: while plan events publish, a delivered row at or after the cutoff is
    kept until its event is out; None prunes by today's rule."""
    if getattr(config, "PLAN_EVENTS_PUBLISH", "off") != "on":
        return None
    return config.plan_events_since()


def _prune(repo, clock):
    try:
        repo.prune_delivered(now=clock(), publish_since=_publish_cutoff())
    except Exception as exc:
        swallowed(log, "ops.lifecycle_prune", exc, "lifecycle delivery cause=prune_storage_failed",
                  level=logging.ERROR)
```

`_publish_cutoff` runs inside `_prune`'s existing `try`, so a config failure is swallowed under the existing tag. No new `except` is added.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/db/test_notify_queue_events.py`
Expected: PASS, `0 failed`.
Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_delivery.py` and `python scripts/dev/testrun.py file tests/commands/test_alert_delivery.py`
Expected: PASS, `0 failed`.
Run: `python scripts/dev/testrun.py file tests/db/test_notify_queue_delivery.py`
Expected: PASS (the prune without a cutoff is unchanged).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/db/repositories/notify_queue.py swingbot/commands/scanning/lifecycle_delivery.py \
        tests/db/test_notify_queue_events.py tests/commands/test_lifecycle_delivery.py \
        tests/commands/test_alert_delivery.py
git commit -m "feat(v276): notify_queue publish marks, unpublished rows and the prune cutoff"
```

### Task V276-8: Characterisation golden of today's sends and hooks, with two mutation checks

**Model:** opus — a behaviour-freezing harness across two senders, five lifecycle kinds and the v273 phases; a wrong seam silently weakens every later proof.

**Files:**
- Create: `tests/commands/delivery_capture.py` (harness; not collected, no `test_` prefix)
- Create: `tests/commands/delivery_characterisation.json` (generated by Step 3, committed)
- Create: `tests/commands/test_delivery_characterisation.py`

**Interfaces:**
- Consumes: today's `lifecycle_delivery.deliver_lifecycle_tick(bot, *, repo=None, now=None)`, `alert_delivery.send_alert_event`, `alerts._deliver_alert` / `_mirror` / `_post_alert`, `send_lifecycle_notification`, `silence()`, `PlanActionView`; v273's phases (`alert_outbox.FULL_PENDING`, `alert_delivery.SIMPLE_DONE_AT`, `MIRROR_POSTED`, `repo.rehold(..., updates=)`). Builders: `tests/commands/test_alert_delivery.py` (`AT`, `FULL`, `MIRROR`, `_event`, `_plan`); `tests/scanning/test_lifecycle_notifications.py::event`; `tests/scanning/test_shock_notice_render.py::queued`; `tests/infra/test_lifecycle_events_bear_regime.py::event`; `tests/infra/test_lifecycle_events_intraday_trend.py::event`.
- Produces (ledger, final): `delivery_capture.CASES: tuple[str, ...]`; `delivery_capture.run_case(case: str, monkeypatch) -> list[list]`; `delivery_capture.golden() -> dict[str, list]`; `delivery_capture.GOLDEN_PATH: pathlib.Path`. Also `LIFECYCLE_CASES`, `ALERT_CASES`, `LAST_SENDS: list[tuple[str, dict]]` (role and normalised kwargs of the last run, for readable assertions), `write_golden() -> None`, `normalise_send(kwargs: dict) -> dict`.

**What the trace is (consumers: V276-9..V276-11 must reproduce it byte for byte in `python` mode):**
- `["send", role, digest]`: one per `channel.send`, where `role` is `simple`, `main` or `lifecycle`. The digest covers the normalised kwargs: `content`, embed dicts without `timestamp`, the file as `{filename, sha256}`, `silent`, the view's `to_components()`, and any other key by type name. A `nonce` key would change it.
- `["hook", name, digest]` with `name` one of:
  - `log_posted`, `record_feed_post`;
  - `emit:<event>`, for any `events.emit`, with the timing fields `signal_to_post_s` / `scan_start_to_post_s` / `simple_signal_to_post_s` / `simple_to_full_s` reduced to `"<float>"` or None;
  - `cooldown.record`, `mark_mirror`, `view.bind`;
  - `repo.acknowledge`, `repo.reschedule`, `repo.rehold` (the last with its sorted `updates` keys).
- `view.bind` is recorded both for today's `view.message = msg` and for `bot.add_view(view, message_id=…)`, the spec's replacement in V276-9, so that change keeps the golden.
- `digest(value) = sha256(canonical JSON).hexdigest()[:16]`, where canonical JSON is the wire-bytes rule in Global Constraints.

- [ ] **Step 1: Write the harness and the failing tests**

Create `tests/commands/delivery_capture.py`:

```python
"""v276: characterisation of today's Discord sends and after-post hooks, per
lifecycle kind and v273 alert phase, driven through the real delivery tick in
`python` mode. The split (V276-9..V276-11) must reproduce `golden()` exactly.

Regenerate only on an intended behaviour change:
    V276_WRITE_GOLDEN=1 python -m pytest \
        tests/commands/test_delivery_characterisation.py::test_the_golden_covers_every_case
"""
import asyncio
import hashlib
import json
import os
import tempfile
import types
from datetime import datetime, timezone
from pathlib import Path

import pytest

from swingbot import config
from swingbot.commands import views
from swingbot.commands.scanning import alert_delivery, alerts, lifecycle_delivery
from swingbot.core.infra import events
from swingbot.core.scanning import alert_outbox
from tests.commands.test_alert_delivery import AT, FULL, MIRROR, _event, _plan
from tests.infra.test_lifecycle_events_bear_regime import event as bear_regime_event
from tests.infra.test_lifecycle_events_intraday_trend import event as intraday_event
from tests.scanning.test_lifecycle_notifications import event as notice_event
from tests.scanning.test_shock_notice_render import queued as shock_event

GOLDEN_PATH = Path(__file__).with_name("delivery_characterisation.json")
WRITE_ENV = "V276_WRITE_GOLDEN"
LIFECYCLE_CASES = ("trade_closed", "plan_transition", "market_shock", "bear_regime",
                   "intraday_trend")
ALERT_CASES = ("two_phase", "two_phase_mirror_landed", "two_phase_no_simple_channel",
               "simple", "full_after_simple")
CASES = LIFECYCLE_CASES + ALERT_CASES
MAIN_ID, NOTICE_ID, STATUS_ID = 42, 5, 7
CHART_BYTES = b"\x89PNG\r\n\x1a\nv276-characterisation"
_TIMING = ("signal_to_post_s", "scan_start_to_post_s", "simple_signal_to_post_s", "simple_to_full_s")
_PLAN_VIEW = views.PlanActionView      # the real class, captured once: runs never stack subclasses
LAST_SENDS: list = []


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, default=str).encode("utf-8")


def digest(value) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()[:16]


def _embed(embed):
    data = embed.to_dict() if hasattr(embed, "to_dict") else {"repr": repr(embed)}
    return {key: value for key, value in data.items() if key != "timestamp"}


def _file(file):
    position = file.fp.tell()
    data = file.fp.read()
    file.fp.seek(position)
    return {"filename": file.filename, "sha256": hashlib.sha256(data).hexdigest()}


_NORMALISE = {"embed": _embed, "embeds": lambda items: [_embed(e) for e in items],
              "file": _file, "view": lambda view: view.to_components(),
              "content": lambda v: v, "silent": lambda v: v, "nonce": lambda v: v}


def normalise_send(kwargs: dict) -> dict:
    return {key: _NORMALISE.get(key, lambda v: type(v).__name__)(value)
            for key, value in sorted(kwargs.items())}


class _Trace(list):
    def hook(self, name, value):
        self.append(["hook", name, digest(value)])


class CaptureChannel:
    def __init__(self, role, channel_id, trace, ids):
        self.role, self.id, self._trace, self._ids = role, channel_id, trace, ids

    async def send(self, **kwargs):
        sent = normalise_send(kwargs)
        LAST_SENDS.append((self.role, sent))
        self._trace.append(["send", self.role, digest(sent)])
        return types.SimpleNamespace(id=next(self._ids), channel=self)

    def get_partial_message(self, message_id):
        return types.SimpleNamespace(id=int(message_id), channel=self)


class CaptureBot:
    def __init__(self, channels, trace):
        self._channels, self._trace = channels, trace

    def get_channel(self, channel_id):
        return self._channels.get(int(channel_id))

    async def fetch_channel(self, channel_id):
        return self._channels[int(channel_id)]

    def add_view(self, view, *, message_id=None):
        self._trace.hook("view.bind", str(message_id))


class CaptureRepo:
    """The tick's repository: hands out one row, records what the tick did with it."""
    def __init__(self, event, trace):
        self._events, self._trace = [event], trace

    def claim_one(self, owner, *, now, **_):
        return self._events.pop() if self._events else None

    def prune_delivered(self, **_):
        return 0

    def acknowledge(self, event_id, token, message_id, *, now, **_):
        self._trace.hook("repo.acknowledge", [event_id, str(message_id)])
        return True

    def reschedule(self, event_id, token, *, now, delay_s, error_code, blocked, **_):
        self._trace.hook("repo.reschedule", [event_id, error_code, bool(blocked)])
        return True

    def rehold(self, event_id, token, *, now, hold_s, updates=None, **_):
        self._trace.hook("repo.rehold", [event_id, sorted(updates or {})])
        return True
```

Continue the same file with the view recorder, the case table and `run_case`:

```python
def _binding_view(trace):
    class BindingView(_PLAN_VIEW):
        def __setattr__(self, name, value):
            if name == "message" and value is not None:
                trace.hook("view.bind", str(value.id))
            super().__setattr__(name, value)
    return BindingView


def _chart():
    folder = tempfile.mkdtemp(prefix="v276-capture-")
    path = os.path.join(folder, "AAPL_2w.png")
    Path(path).write_bytes(CHART_BYTES)
    return path


def _alert_event(case):
    """The row each alert case claims; `_event` is test_alert_delivery's builder."""
    if case == "simple":                   # v273 stub: the simple embed only, full part pending
        event = _event(embed=FULL, simple=MIRROR, chart=None, channel=str(MAIN_ID))
        event["payload"].update({"embed": None, alert_outbox.FULL_PENDING: True})
        return event
    event = _event(embed=FULL, simple=MIRROR, chart=_chart(), channel=str(MAIN_ID))
    if case == "two_phase_mirror_landed":
        event["payload"][alert_delivery.MIRROR_POSTED] = True
    if case == "full_after_simple":
        event["payload"].update({alert_outbox.FULL_PENDING: False,
                                 alert_delivery.SIMPLE_DONE_AT: AT.timestamp(),   # v273 stores a float
                                 alert_delivery.MIRROR_POSTED: True})
    return event


_LIFECYCLE = {"trade_closed": lambda: notice_event("trade_closed", "closed"),
              "plan_transition": lambda: notice_event("plan_transition", "CANCELLED"),
              "market_shock": shock_event, "bear_regime": bear_regime_event,
              "intraday_trend": intraday_event}


def _row(case):
    event = _LIFECYCLE[case]() if case in _LIFECYCLE else _alert_event(case)
    event.update(lease_token="tok", attempt_count=1)
    return event


def _emit(trace):
    def emit(name, **fields):
        shown = {key: ("<float>" if key in _TIMING and value is not None else value)
                 for key, value in fields.items()}
        trace.hook(f"emit:{name}", shown)
    return emit


def _patch(monkeypatch, case, trace, bot, simple):
    trades_id = str(MAIN_ID) if case == "two_phase_no_simple_channel" else ""
    for key, value in (("ALERT_DELIVERY", "python"), ("DISCORD_CHANNEL_TRADES_ID", trades_id),
                       ("DISCORD_CHANNEL_FIREHOSE_ID", ""),
                       ("DISCORD_CHANNEL_TRADES_SIMPLE_ID", "" if simple is None else "9")):
        monkeypatch.setattr(config, key, value, raising=False)
    monkeypatch.setattr(alerts, "bot", bot, raising=False)
    monkeypatch.setattr(alerts, "_simple_alert_channel", lambda: simple)
    monkeypatch.setattr(alerts, "log_posted", lambda embed, ticker, channel: trace.hook(
        "log_posted", [_embed(embed), ticker, getattr(channel, "role", None)]))
    monkeypatch.setattr(alerts, "record_feed_post", lambda embed, ticker: trace.hook(
        "record_feed_post", [_embed(embed), ticker]))
    monkeypatch.setattr(events, "emit", _emit(trace))
    monkeypatch.setattr(alert_delivery.cooldown, "already_posted", lambda plan: False)
    monkeypatch.setattr(alert_delivery.cooldown, "suppressed", lambda plan: False)
    monkeypatch.setattr(alert_delivery.cooldown, "record", lambda plan, outcome: trace.hook(
        "cooldown.record", [plan.plan_id, outcome]))
    monkeypatch.setattr(alert_delivery, "_load_plan", lambda plan_id: _plan("AAPL"))
    monkeypatch.setattr(alert_delivery, "_mark_mirror",
                        lambda event_id: trace.hook("mark_mirror", event_id))
    monkeypatch.setattr(views, "PlanActionView", _binding_view(trace))
    alert_delivery._IN_FLIGHT.clear()


def run_case(case: str, monkeypatch) -> list[list]:
    """Claim one row of `case` through the real tick and return the ordered trace."""
    if case not in CASES:
        raise KeyError(case)
    LAST_SENDS.clear()
    trace, ids = _Trace(), iter(range(900001, 900100))
    main = CaptureChannel("main", MAIN_ID, trace, ids)
    simple = None if case == "two_phase_no_simple_channel" else CaptureChannel(
        "simple", 9, trace, ids)
    notices = {cid: CaptureChannel("lifecycle", cid, trace, ids) for cid in (NOTICE_ID, STATUS_ID)}
    bot = CaptureBot({MAIN_ID: main, **notices}, trace)
    _patch(monkeypatch, case, trace, bot, simple)
    repo = CaptureRepo(_row(case), trace)
    clock = lambda: datetime(2026, 12, 3, 15, 0, 5, tzinfo=timezone.utc)  # noqa: E731
    asyncio.run(lifecycle_delivery.deliver_lifecycle_tick(bot, repo=repo, now=clock))
    if not trace or not trace[-1][1].startswith("repo."):
        raise AssertionError(f"{case}: the tick ended without a repository outcome: {trace}")
    return [list(entry) for entry in trace]


def golden() -> dict[str, list]:
    return json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))["cases"]


def write_golden() -> None:
    cases = {}
    for case in CASES:
        with pytest.MonkeyPatch.context() as monkeypatch:
            cases[case] = run_case(case, monkeypatch)
    GOLDEN_PATH.write_text(json.dumps({"schema": 1, "cases": cases}, indent=1,
                                      sort_keys=True) + "\n", encoding="utf-8", newline="\n")
```

If v273 gates its phases on a config switch as well as on the payload, check with `git grep -n "ALERT_SIMPLE_FIRST" swingbot/commands/scanning/`. In that case `_patch` also sets that key to its "on" value for `simple` and `full_after_simple`, and the switch is recorded in this file's docstring. If a case's tick ends with a swallowed storage error, `run_case` raises: a repository method the real tick calls is missing from `CaptureRepo`. Add it there with a `trace.hook("repo.<name>", …)`, never a silent stub.

Create `tests/commands/test_delivery_characterisation.py`:

```python
"""v276: today's Discord sends and hooks, frozen before the prepare/send split."""
import os

import pytest

from swingbot.commands.scanning import alerts
from swingbot.core.infra.lifecycle_events import KINDS
from tests.commands import delivery_capture as cap


def test_the_golden_covers_every_case():
    if os.environ.get(cap.WRITE_ENV) == "1":
        cap.write_golden()
    assert sorted(cap.golden()) == sorted(cap.CASES)


def test_every_lifecycle_kind_has_a_case():
    assert set(cap.LIFECYCLE_CASES) == set(KINDS) - {"alert"}


@pytest.mark.parametrize("case", cap.CASES)
def test_sends_and_hooks_match_the_golden(case, monkeypatch):
    assert cap.run_case(case, monkeypatch) == cap.golden()[case]


@pytest.mark.parametrize("case", ["two_phase", "market_shock"])
def test_the_capture_is_deterministic(case, monkeypatch):
    assert cap.run_case(case, monkeypatch) == cap.run_case(case, monkeypatch)


def test_two_phase_posts_the_mirror_first_and_the_full_alert_silent(monkeypatch):
    cap.run_case("two_phase", monkeypatch)
    roles = [role for role, _ in cap.LAST_SENDS]
    assert roles == ["simple", "main"]
    full = cap.LAST_SENDS[1][1]
    assert full["silent"] is True
    assert full["file"]["filename"] == "AAPL_2w.png"
    assert full["view"]                                      # the plan buttons ride along
    assert all("nonce" not in sent for _, sent in cap.LAST_SENDS)


def test_no_simple_channel_on_the_trades_channel_is_still_silent(monkeypatch):
    cap.run_case("two_phase_no_simple_channel", monkeypatch)
    assert [(role, sent["silent"]) for role, sent in cap.LAST_SENDS] == [("main", True)]


def test_a_full_alert_that_loses_its_silence_fails_the_golden(monkeypatch):
    original = alerts._post_alert

    async def loud(send_to, embed, chart_path, plan, mirrored, *rest, **kwargs):
        return await original(send_to, embed, chart_path, plan, False, *rest, **kwargs)

    monkeypatch.setattr(alerts, "_post_alert", loud)
    trace = cap.run_case("two_phase", monkeypatch)
    expected = cap.golden()["two_phase"]
    assert trace != expected
    assert [e for e in trace if e[:2] == ["send", "main"]] != [
        e for e in expected if e[:2] == ["send", "main"]]


def test_posting_the_full_alert_before_the_mirror_fails_the_golden(monkeypatch):
    original_post, original_mirror, pending = alerts._post_alert, alerts._mirror, []

    async def late_mirror(simple_channel, simple_embed, plan):
        pending.append((simple_channel, simple_embed, plan))
        return True

    async def post_then_mirror(*args, **kwargs):
        message = await original_post(*args, **kwargs)
        for call in pending:
            await original_mirror(*call)
        return message

    monkeypatch.setattr(alerts, "_mirror", late_mirror)
    monkeypatch.setattr(alerts, "_post_alert", post_then_mirror)
    trace = cap.run_case("two_phase", monkeypatch)
    assert [e[1] for e in trace if e[0] == "send"] == ["main", "simple"]
    assert trace != cap.golden()["two_phase"]
```

The two mutation tests patch today's seams (`_post_alert`, `_mirror`). When V276-9 moves the send into `prepare_*`/`after_*_post`, it re-aims each mutant at the new seam so the mutant still drops the silence and still reorders the posts. It never edits the golden.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_delivery_characterisation.py`
Expected: FAIL — `FileNotFoundError: ...delivery_characterisation.json` (no golden yet). `test_every_lifecycle_kind_has_a_case` and the `LAST_SENDS` tests pass already, which shows the harness drives the real tick.

- [ ] **Step 3: Generate the golden from today's code and read it**

Run: `V276_WRITE_GOLDEN=1 python -m pytest tests/commands/test_delivery_characterisation.py::test_the_golden_covers_every_case -q`
Expected: `1 passed`; `tests/commands/delivery_characterisation.json` exists with ten cases.
Check the file by eye against today's behaviour before trusting it:
- `two_phase` runs simple send → `log_posted` → `record_feed_post` → `mark_mirror` → main send → `log_posted` → `emit:alert.posted` → `view.bind` → `cooldown.record` → `repo.acknowledge`.
- `two_phase_mirror_landed` has no simple send.
- `simple` ends in `repo.rehold` and has no main send.
- `full_after_simple` has one main send and no `cooldown.record`. v273 records none after the simple phase; if the realised v273 differs, the golden follows the code, and the difference is noted in the index `## Handoff`.
- Each lifecycle kind is one `lifecycle` send plus `repo.acknowledge`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_delivery_characterisation.py`
Expected: PASS, `0 failed`, including both mutation tests.
Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery.py`
Expected: PASS (the harness imports its builders and changes nothing in it).

- [ ] **Step 5: Commit**

```bash
git add tests/commands/delivery_capture.py tests/commands/delivery_characterisation.json \
        tests/commands/test_delivery_characterisation.py
git commit -m "test(v276): characterisation golden of today's alert and lifecycle sends"
```

