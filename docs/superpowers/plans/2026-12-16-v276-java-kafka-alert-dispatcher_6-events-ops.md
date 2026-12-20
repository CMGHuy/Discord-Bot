# v276 — Java 25 + Kafka alert dispatcher, part 6: domain events, fixtures and the ops watch

**Spec:** [2026-12-16-v276-java-kafka-alert-dispatcher-design.md](../specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md)
**Index:** [2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md](2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md) — Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V276-19..V276-23. V276-19 maps one `notify_queue` row to a `plan-event.v1` domain fact. V276-20 publishes those facts from their own 5 s loop, independent of the delivery tick, and marks each row once it is out. V276-21 writes the committed cross-language fixtures that pytest and JUnit both validate. V276-22 and V276-23 add the three `java`-mode ops-watch rules in a sibling module of `ops_watch.py`: held rows, overdue rows, and the dispatcher's stats endpoint.

Module abbreviations (index): `PEV` = `swingbot/core/infra/plan_events.py`, `PUB` = `swingbot/commands/scanning/plan_event_publisher.py`, `OWD` = `swingbot/commands/scanning/ops_watch_dispatcher.py`, `LP` = `swingbot/commands/scanning/loops.py`.

**Contracts from other parts these tasks consume (ledger; rely on these names):**
- V276-1: `config.PLAN_EVENTS_PUBLISH` (`"off"`/`"on"`), `config.plan_events_since() -> datetime | None` (aware UTC; None when empty, naive or unparseable), `config.ALERT_DELIVERY`.
- V276-3: `envelope_signing.sign(value: bytes, secret: str) -> str`, `topic_key(secret: str) -> bytes`.
- V276-4: `alert_contracts.validate(name, doc)` (raises `jsonschema.ValidationError`), `CONTRACTS_DIR`. The `plan-event.v1` field names are fixed there: `{schema_version, event_id, type, plan_id, queued_at, data}`. `data` is closed per type. `risk_r` is `abs(entry - stop)`. `MarketStatusChanged` has `plan_id` null and `data = {status_kind, state}`.
- V276-6: `NotifyQueueRepository.handoff_status(*, now, conn=None) -> {"handed_off", "in_flight", "held", "oldest_due_s"}`. `held` counts rows with `held_until > now` and no live lease; whether they are really held depends on the consumer's health, which the caller passes in.
- V276-7: `NotifyQueueRepository.unpublished(*, since, limit=50, conn=None) -> list[dict]` (`(queued_at, event_id)` order), `mark_event_published(event_id, *, now, conn=None) -> bool`.
- V276-8: `tests/commands/delivery_capture.py` (`_row(case)`, `_patch(monkeypatch, case, trace, bot, simple)`, `_Trace`, `CaptureChannel`, `CaptureBot`, `MAIN_ID`, `NOTICE_ID`, `STATUS_ID`). V276-21 reuses this harness so the fixtures come from the same rows as the golden.
- V276-11: `async lifecycle_delivery.prepare_event(bot, event, *, gates=True) -> Prepared | str`.
- V276-12: `kafka_envelope.TOPIC_PLAN_EVENTS`, `build_envelope(...)`, `encode(doc)`, `post_digest(post_wire)`.
- V276-13: `kafka_client.PublishError`, `kafka_client.publisher() -> Publisher` with `async publish(topic, key, value, headers, *, timeout_s=2.0)`.
- V276-18 (part 5, written in parallel): `kafka_results.ConsumerHealth(healthy: bool, heartbeat_age_s: float | None, lag: int | None)` and `kafka_results.consumer_health(now: float | None = None) -> ConsumerHealth`.
- V276-34 (part 9): `GET /stats/delivery?minutes=N` → `{"window_minutes", "from", "to", "started_at", "counts": {kind: n}, "p95_ms", "p99_ms", "by_role": {...}}`; a store that is restoring answers 503 `{"status": "unavailable", "started_at"}`.

**Swallowed-error tags** use an area `TAG_RE` accepts (`tests/infra/test_swallowed_ratchet.py:45`). This part adds two: `ops.plan_event_publish` (V276-20) and `ops.dispatcher_watch` (V276-22). Neither is in the tree today (`git grep -n` finds neither).

Every Python test here is a unit test with fakes. No test needs a broker or the database. Coroutines run with `asyncio.run` (no pytest-asyncio). Every task verifies with `python scripts/dev/testrun.py file <test>`; no task runs the full suite. The controller commits; each commit step names the files and the message only.

# Phase 6 — Domain events, fixtures and the ops watch

### Task V276-19: Domain-event mapping, pinned per kind

**Model:** sonnet — a pure mapping from six queue kinds to five closed event types, checked against a pinned schema.

**Files:**
- Create: `swingbot/core/infra/plan_events.py`
- Create: `tests/infra/test_plan_events.py`

**Interfaces:**
- Consumes: V276-4 `alert_contracts.validate("plan-event.v1", doc)`; `lifecycle_events.KINDS`; `swingbot.core.tracking.performance.closed_r_multiple(trade) -> float | None` (existing, imported lazily inside the function, because `swingbot.core.analytics`'s package `__init__` imports modules that import `performance`).
- Produces (ledger, final):
  - `EVENT_TYPES = ("PlanCreated", "PlanEnded", "PlanCancelled", "TradeClosed", "MarketStatusChanged")`. This is the schema's `type` enum, in the same order.
  - `STATUS_KINDS = ("market_shock", "bear_regime", "intraday_trend")`
  - `is_complete(row: dict) -> bool`
  - `to_plan_event(row: dict, plan=None) -> dict | None`. It returns a document that has passed `alert_contracts.validate("plan-event.v1", ...)`, or None when `is_complete(row)` is False.
  - V276-20 consumes all four. V276-21 consumes `to_plan_event`. V276-45 consumes `EVENT_TYPES` and `STATUS_KINDS`.

**The mapping (spec § Domain events; the same table is pinned in JUnit by V276-25):**

| Row `kind` | `type` | `plan_id` | `data` |
|---|---|---|---|
| `alert` (filled) | `PlanCreated` | payload `plan_id` | `ticker`, `direction`, `strategy` from the plan; `entry` = `plan.entry_price`, or `plan.trigger_price` when that is None (a stop entry); `stop` = `plan.stop_loss`; `targets` = `[tp1]` plus `tp2` when not None; `risk_r` = `abs(entry - stop)`; `horizon` = `plan.horizon_key or None`; `analysed_at` = payload `analysed_at` (epoch seconds) as UTC ISO, or None |
| `plan_transition`, `new_status` `CLOSED` | `PlanEnded` | payload `plan_id` | `new_status`, `reason` (payload `reason`, empty → None) |
| `plan_transition`, `new_status` `CANCELLED` | `PlanCancelled` | payload `plan_id` | as `PlanEnded` |
| `trade_closed` | `TradeClosed` | payload `plan_id` | `ticker`, `direction` from the payload; `outcome` = `trade["status"]`; `entry` = `float(trade["entry"])`; `exit` = `trade.get("exit_price")` as float or None; `realised_r` = `closed_r_multiple(trade)` |
| `market_shock` / `bear_regime` / `intraday_trend` | `MarketStatusChanged` | `null` | `status_kind` = the row kind; `state` = the payload as JSON (a JSON round-trip copy; `date`/`datetime` values become ISO strings) |

The top level is `schema_version` 1, `event_id` = the row's `event_id` (consumers dedupe on it; V276-20 also puts it in the `event_id` header), `type`, `plan_id`, `queued_at` = the row's `queued_at` as UTC ISO, and `data`.

**Decisions this task pins:**
- "Complete" (index Handoff decision 9): an `alert` row is complete once `simple_embed` or `embed` is non-empty, which means the first fill has landed. Every other kind is complete at enqueue.
- The plan facts come from the plan store (`plan`, passed in by the publisher), never from the embed. When a complete `alert` row's plan is None, the function raises `ValueError("plan_missing")`.
- A `trade_closed` row with no `plan_id` (a manually closed unlinked trade, `admin/api_v1/lifecycle_commands.py::_enqueue_trade`) raises `ValueError("trade_without_plan")`. `plan-event.v1` allows `plan_id` null only for `MarketStatusChanged`, and an unlinked trade is no plan's fact. V276-20 marks such a row published without an event, so it never blocks pruning.
- A kind outside the table raises `ValueError("unmapped_kind")`. Prices pass through `float()`. A non-finite price raises `ValueError("non_finite_price")`, because JSON has no NaN.
- `_utc_iso(value)` accepts an aware `datetime`, an ISO string with an offset, or epoch seconds (`int`/`float`, not `bool`), and returns `astimezone(timezone.utc).isoformat()`. None stays None. A naive value raises `ValueError("naive_timestamp")`. This is the same rule as `kafka_envelope._utc_iso`, restated here because `swingbot/core` never imports `swingbot/commands`.

- [ ] **Step 1: Write the failing tests**

Create `tests/infra/test_plan_events.py`:

```python
"""v276: one notify_queue row -> one plan-event.v1 domain fact (spec § Domain
events). The kind -> type table is pinned here and, for Java, in V276-25."""
from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from swingbot.core.infra import alert_contracts, plan_events
from swingbot.core.infra.lifecycle_events import KINDS, make_event
from tests.infra.test_lifecycle_events_bear_regime import event as bear_regime_event
from tests.infra.test_lifecycle_events_intraday_trend import event as intraday_event
from tests.scanning.test_lifecycle_notifications import event as notice_event
from tests.scanning.test_shock_notice_render import queued as shock_event

AT = "2026-12-16T15:00:00+00:00"
ANALYSED = datetime(2026, 12, 16, 14, 59, 30, tzinfo=timezone.utc)


def _plan(**over):
    base = dict(plan_id="P-1", ticker="AAPL", direction="bullish", strategy="RSI",
                horizon_key="2w", entry_price=100.0, trigger_price=99.5, stop_loss=95.5,
                tp1=106.0, tp2=112.0)
    return SimpleNamespace(**(base | over))


def _alert(*, embed=True, simple=False, analysed_at=ANALYSED.timestamp()):
    payload = dict(plan_id="P-1", ticker="AAPL", occurred_at=AT, analysed_at=analysed_at,
                   embed={"title": "full"} if embed else None,
                   simple_embed={"title": "simple"} if simple else None, chart_path=None)
    return make_event(transition_id="P-1", kind="alert", target_channel_id="42",
                      occurred_at=AT, payload=payload)


ROWS = {
    "alert": lambda: _alert(),
    "plan_transition": lambda: notice_event("plan_transition", "CLOSED"),
    "trade_closed": lambda: notice_event("trade_closed", "closed"),
    "market_shock": shock_event,
    "bear_regime": bear_regime_event,
    "intraday_trend": intraday_event,
}
TYPES = {"alert": "PlanCreated", "plan_transition": "PlanEnded", "trade_closed": "TradeClosed",
         "market_shock": "MarketStatusChanged", "bear_regime": "MarketStatusChanged",
         "intraday_trend": "MarketStatusChanged"}


def _map(kind):
    row = ROWS[kind]()
    return row, plan_events.to_plan_event(row, _plan() if kind == "alert" else None)


def test_event_types_are_the_schema_enum_in_order():
    enum = alert_contracts.schema("plan-event.v1")["properties"]["type"]["enum"]
    assert plan_events.EVENT_TYPES == tuple(enum)
    assert plan_events.STATUS_KINDS == ("market_shock", "bear_regime", "intraday_trend")


def test_every_queue_kind_is_mapped():
    assert set(ROWS) == set(KINDS)


@pytest.mark.parametrize("kind", sorted(TYPES))
def test_each_kind_maps_to_its_pinned_type_and_validates(kind):
    row, doc = _map(kind)
    assert doc["type"] == TYPES[kind]
    assert (doc["schema_version"], doc["event_id"]) == (1, row["event_id"])
    alert_contracts.validate("plan-event.v1", doc)


def test_a_cancelled_transition_is_plan_cancelled():
    doc = plan_events.to_plan_event(notice_event("plan_transition", "CANCELLED"))
    assert (doc["type"], doc["plan_id"]) == ("PlanCancelled", "P1")
    assert doc["data"] == {"new_status": "CANCELLED", "reason": "manual"}


def test_plan_created_carries_the_plan_store_facts_only():
    _row, doc = _map("alert")
    assert doc["plan_id"] == "P-1"
    assert doc["data"] == {"ticker": "AAPL", "direction": "bullish", "strategy": "RSI",
                           "entry": 100.0, "stop": 95.5, "targets": [106.0, 112.0],
                           "risk_r": 4.5, "horizon": "2w",
                           "analysed_at": "2026-12-16T14:59:30+00:00"}


def test_a_stop_entry_uses_the_trigger_and_a_missing_tp2_is_left_out():
    doc = plan_events.to_plan_event(_alert(analysed_at=None),
                                    _plan(entry_price=None, tp2=None, horizon_key=""))
    data = doc["data"]
    assert (data["entry"], data["targets"], data["risk_r"]) == (99.5, [106.0], 4.0)
    assert (data["horizon"], data["analysed_at"]) == (None, None)


def test_an_unfilled_stub_is_incomplete_and_maps_to_none():
    stub = _alert(embed=False)
    assert not plan_events.is_complete(stub)
    assert plan_events.to_plan_event(stub, _plan()) is None


def test_the_simple_embed_alone_completes_an_alert():
    assert plan_events.is_complete(_alert(embed=False, simple=True))


@pytest.mark.parametrize("kind", ["plan_transition", "trade_closed", "market_shock",
                                  "bear_regime", "intraday_trend"])
def test_every_other_kind_is_complete_at_enqueue(kind):
    assert plan_events.is_complete(ROWS[kind]())


def test_trade_closed_reads_the_trade_snapshot():
    row, doc = _map("trade_closed")
    assert doc["plan_id"] == "P1"
    assert doc["data"] == {"ticker": "NVDA", "direction": "bullish", "outcome": "closed",
                           "entry": 100.0, "exit": 110.0, "realised_r": 2.0}


def test_a_status_notice_is_keyed_by_nothing_and_carries_its_payload():
    row, doc = _map("bear_regime")
    assert doc["plan_id"] is None
    assert doc["data"] == {"status_kind": "bear_regime", "state": row["payload"]}
    assert doc["data"]["state"] is not row["payload"]


def test_a_status_state_is_json_safe():
    _row, doc = _map("market_shock")
    assert doc["data"]["state"]["reading"]["as_of"] == "2026-11-05T14:45:00+00:00"
    assert doc["data"]["state"]["reading"]["session_date"] == "2026-11-05"


def test_queued_at_is_utc_iso():
    row = deepcopy(ROWS["plan_transition"]())
    row["queued_at"] = "2026-12-16T16:00:00+01:00"
    assert plan_events.to_plan_event(row)["queued_at"] == "2026-12-16T15:00:00+00:00"


def test_mapping_never_mutates_the_row():
    row = ROWS["market_shock"]()
    before = deepcopy(row)
    plan_events.to_plan_event(row)
    assert row == before


@pytest.mark.parametrize("row, plan, code", [
    (lambda: _alert(), None, "plan_missing"),
    (lambda: {**notice_event("trade_closed", "closed"),
              "payload": {**notice_event("trade_closed", "closed")["payload"], "plan_id": None}},
     None, "trade_without_plan"),
    (lambda: {**ROWS["plan_transition"](), "kind": "fill"}, None, "unmapped_kind"),
    (lambda: _alert(), _plan(stop_loss=float("nan")), "non_finite_price"),
])
def test_rows_that_cannot_become_a_fact_raise(row, plan, code):
    with pytest.raises(ValueError, match=code):
        plan_events.to_plan_event(row(), plan)


def test_a_naive_queued_at_is_refused():
    row = ROWS["plan_transition"]()
    row["queued_at"] = "2026-12-16T15:00:00"
    with pytest.raises(ValueError, match="naive_timestamp"):
        plan_events.to_plan_event(row)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/infra/test_plan_events.py`
Expected: FAIL at collection: `ImportError: cannot import name 'plan_events' from 'swingbot.core.infra'`.

- [ ] **Step 3: Implement `swingbot/core/infra/plan_events.py`**

Module docstring: `v276: the domain fact one notify_queue row stands for, as a plan-event.v1 document (spec § Domain events). Facts only, never an order instruction: the schema closes every data object. Pure: no database, no network; the publisher (commands/scanning/plan_event_publisher.py) loads the plan and publishes.`

Imports: `json`, `math`, `datetime`/`date`/`timezone`, `from swingbot.core.infra import alert_contracts`.

Constants: `EVENT_TYPES`, `STATUS_KINDS` (Interfaces), `SCHEMA = "plan-event.v1"`.

Functions, each well under complexity 15:
- `is_complete(row: dict) -> bool`: `row["kind"] != "alert"` or `bool(payload.get("simple_embed") or payload.get("embed"))`.
- `to_plan_event(row: dict, plan=None) -> dict | None`: returns None when not complete. Otherwise it looks up `_BUILDERS.get(row["kind"])`, raising `ValueError("unmapped_kind")` when it is missing. The builder returns `(type_, plan_id, data)`. Build the top-level dict (the payload is never touched), call `alert_contracts.validate(SCHEMA, doc)`, and return the dict.
- `_plan_created(row, plan) -> tuple`: raises `plan_missing` when `plan is None`. `entry = _price(plan.entry_price if plan.entry_price is not None else plan.trigger_price)`, `stop = _price(plan.stop_loss)`, targets via `_price`, `risk_r = abs(entry - stop)`, `analysed_at = _utc_iso(payload.get("analysed_at"))`.
- `_plan_transition(row, _plan) -> tuple`: the type is `"PlanEnded"` for `CLOSED` and `"PlanCancelled"` for `CANCELLED` (the only two statuses `_validate_plan_transition` admits). `reason = payload.get("reason") or None`.
- `_trade_closed(row, _plan) -> tuple`: raises `trade_without_plan` when `not payload.get("plan_id")`. The `closed_r_multiple` import goes inside the function. `exit = None if trade.get("exit_price") is None else _price(trade["exit_price"])`.
- `_status(row, _plan) -> tuple`: `("MarketStatusChanged", None, {"status_kind": row["kind"], "state": json.loads(json.dumps(row["payload"], default=_iso_default))})`. `_iso_default(value)` returns `value.isoformat()` for a `date`/`datetime` and raises `TypeError` otherwise. A row read back from Postgres is JSON already, so this only matters for in-memory rows (the fixture generator's shock row carries `datetime` and `date` in its `reading`). Without it, `kafka_envelope.encode` would raise on the event.
- `_BUILDERS = {"alert": _plan_created, "plan_transition": _plan_transition, "trade_closed": _trade_closed, **{kind: _status for kind in STATUS_KINDS}}`.
- `_price(value) -> float`: `float(value)`, and `ValueError("non_finite_price")` unless `math.isfinite`.
- `_utc_iso(value) -> str | None`: Decisions. `bool` is rejected before the epoch branch, raising `ValueError("invalid_timestamp")`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_plan_events.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (every new function is under 15).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/infra/plan_events.py tests/infra/test_plan_events.py
git commit -m "feat(v276): plan-event.v1 mapping from notify_queue rows, pinned per kind"
```

### Task V276-20: Plan-event publisher task

**Model:** sonnet — one loop over a repository and a publisher, both faked; the ordering and back-off rules are pinned below.

**Files:**
- Create: `swingbot/commands/scanning/plan_event_publisher.py`
- Modify: `swingbot/commands/scanning/loops.py` (`_always_on_loops`, lines 1610-1619)
- Create: `tests/commands/test_plan_event_publisher.py`

**Interfaces:**
- Consumes: V276-1 `config.PLAN_EVENTS_PUBLISH`, `config.plan_events_since()`; V276-7 `repo.unpublished(*, since, limit=50)`, `repo.mark_event_published(event_id, *, now)`; V276-12 `kafka_envelope.TOPIC_PLAN_EVENTS`, `kafka_envelope.encode`; V276-13 `kafka_client.PublishError`, `kafka_client.publisher()`; V276-19 `plan_events.is_complete`, `plan_events.to_plan_event`; existing `alert_delivery._load_plan(plan_id)` (`alert_delivery.py:59`), `notify_queue_repo()`, `loop_guard.restart_on_error`, `swallowed`.
- Produces (ledger, final):
  - `BACKOFF_S = 60`, `BATCH = 50`, `PUBLISH_TIMEOUT_S = 2.0`
  - `async publish_tick(*, repo=None, publisher=None, now=None) -> int`: the number of events published in this pass.
  - `publish_loop`: `tasks.loop(seconds=5)`, guarded by `loop_guard.restart_on_error(publish_loop, "plan_event_publish")`.
  - private `_load_plan(plan_id)`: it imports `alert_delivery._load_plan` inside the call, and tests patch `plan_event_publisher._load_plan`. Module state `_RESUME_AT: float` (a `time.monotonic()` instant).

**Rules this task pins (spec § Domain events):**
- **Gate.** The pass does nothing, and reads nothing, unless `config.PLAN_EVENTS_PUBLISH == "on"` and `config.plan_events_since()` is not None. The publisher runs in every `ALERT_DELIVERY` mode. It is never a step of the delivery tick: `lifecycle_delivery.py` never imports this module.
- **Order.** The pass reads `repo.unpublished(since=cutoff, limit=BATCH)` in `(queued_at, event_id)` order and handles the rows one at a time. The per-key order matters to a consumer (a plan's `PlanCreated` before its `PlanCancelled`). The key is payload `plan_id`, or `kind` for a status row. An incomplete row (an `alert` stub waiting for its fill) is skipped without being marked, and **every later row with the same key in this pass is skipped too**. Rows with other keys go on.
- **Publish, then mark.** Each event is published to `plan-events.v1` with the record key `doc["plan_id"]`, or `doc["data"]["status_kind"]` for `MarketStatusChanged`, a header `{"event_id": row["event_id"]}`, the value `kafka_envelope.encode(doc)` and `timeout_s=PUBLISH_TIMEOUT_S`. After the broker's ack, `repo.mark_event_published(event_id, now=now)` runs. A crash between the two re-publishes the event on the next pass. Consumers dedupe on `event_id`, so delivery is at least once.
- **A row that can never become a fact** (`to_plan_event` raises `ValueError`, such as `plan_missing` or `trade_without_plan`, or the document fails the schema with `jsonschema.ValidationError`) is marked published without an event. It logs one WARNING `plan_event skipped event=<id> reason=<error>`. A poison row must not stop every later row, and it must not block pruning for good.
- **Failure.** A `PublishError`, or any other exception, propagates out of `publish_tick`. That stops the pass, and the rows after the failed one stay unmarked. `publish_loop` catches it with `swallowed(log, "ops.plan_event_publish", exc, "plan-event publisher failed; backing off %d s", BACKOFF_S)` (WARNING) and sets `_RESUME_AT = time.monotonic() + BACKOFF_S`. Until then `publish_tick` returns 0 without reading the repository. A broker outage therefore costs one 2 s wait every 60 s, on this task only.
- **Off the event loop.** `unpublished`, `mark_event_published` and `_load_plan` run through `asyncio.to_thread`, and the producer already runs on its worker thread (V276-13).
- **Registration.** `_always_on_loops` imports `plan_event_publisher` inside the function, as it does `stream_monitor`, and puts `plan_event_publisher.publish_loop` directly after `ops_watch.held_price_watch`. `tape_feed` stays second to last and `stream_wake` stays last (`tests/commands/test_override_verdict_loop.py:111`, `test_scheduled_jobs.py:133`).

- [ ] **Step 1: Write the failing tests**

Create `tests/commands/test_plan_event_publisher.py`:

```python
"""v276: the plan-event publisher (spec § Domain events): its own 5 s loop, rows
in queued_at order, marked once the broker acked, per-key order kept, a broker
outage backs it off 60 s and never touches the delivery tick."""
import asyncio
import inspect
import json
import logging
import threading
from copy import deepcopy
from datetime import datetime, timezone

import pytest

from swingbot import config
from swingbot.commands.scanning import (kafka_client, kafka_envelope, lifecycle_delivery, loops,
                                        ops_watch)
from swingbot.commands.scanning import plan_event_publisher as pub
from tests.infra.test_plan_events import ROWS, _alert, _plan

SINCE = datetime(2026, 12, 1, tzinfo=timezone.utc)
NOW = datetime(2026, 12, 16, 15, 0, 5, tzinfo=timezone.utc)


class Repo:
    def __init__(self, *rows):
        self.rows, self.marked, self.reads, self.threads = list(rows), [], [], set()

    def unpublished(self, *, since, limit=50, conn=None):
        self.reads.append((since, limit))
        self.threads.add(threading.current_thread() is threading.main_thread())
        done = {event_id for event_id, _ in self.marked}
        return [row for row in self.rows if row["event_id"] not in done][:limit]

    def mark_event_published(self, event_id, *, now, conn=None):
        self.threads.add(threading.current_thread() is threading.main_thread())
        self.marked.append((event_id, now))
        return True


class Publisher:
    def __init__(self, fail_on=None):
        self.sent, self.fail_on = [], fail_on

    async def publish(self, topic, key, value, headers, *, timeout_s=2.0):
        doc = json.loads(value)
        if doc["event_id"] == self.fail_on:
            raise kafka_client.PublishError("publish_timeout")
        self.sent.append(dict(topic=topic, key=key, doc=doc, headers=headers,
                              timeout_s=timeout_s, raw=value))


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(config, "PLAN_EVENTS_PUBLISH", "on", raising=False)
    monkeypatch.setattr(config, "plan_events_since", lambda: SINCE)
    monkeypatch.setattr(pub, "_load_plan", lambda plan_id: _plan())
    monkeypatch.setattr(pub, "_RESUME_AT", 0.0)


def _tick(repo, publisher):
    return asyncio.run(pub.publish_tick(repo=repo, publisher=publisher, now=NOW))


def _with_plan(row, plan_id):
    row = deepcopy(row)
    row["payload"]["plan_id"] = plan_id
    row["event_id"] = f"{row['event_id']}-{plan_id}"
    return row


def test_constants():
    assert (pub.BACKOFF_S, pub.BATCH, pub.PUBLISH_TIMEOUT_S) == (60, 50, 2.0)
    assert pub.publish_loop.seconds == 5


@pytest.mark.parametrize("mode, since", [("off", SINCE), ("on", None)])
def test_nothing_is_read_unless_on_with_a_cutoff(mode, since, monkeypatch):
    monkeypatch.setattr(config, "PLAN_EVENTS_PUBLISH", mode, raising=False)
    monkeypatch.setattr(config, "plan_events_since", lambda: since)
    repo = Repo(ROWS["plan_transition"]())
    assert _tick(repo, Publisher()) == 0
    assert repo.reads == []


def test_rows_publish_in_order_with_key_header_and_mark(on):
    rows = [ROWS["plan_transition"](), ROWS["trade_closed"](), ROWS["market_shock"]()]
    repo, publisher = Repo(*rows), Publisher()
    assert _tick(repo, publisher) == 3
    assert repo.reads == [(SINCE, pub.BATCH)]
    assert [sent["key"] for sent in publisher.sent] == ["P1", "P1", "market_shock"]
    assert [sent["doc"]["type"] for sent in publisher.sent] == [
        "PlanEnded", "TradeClosed", "MarketStatusChanged"]
    assert {sent["topic"] for sent in publisher.sent} == {kafka_envelope.TOPIC_PLAN_EVENTS}
    assert [sent["headers"] for sent in publisher.sent] == [
        {"event_id": row["event_id"]} for row in rows]
    assert {sent["timeout_s"] for sent in publisher.sent} == {2.0}
    assert publisher.sent[0]["raw"] == kafka_envelope.encode(publisher.sent[0]["doc"])
    assert repo.marked == [(row["event_id"], NOW) for row in rows]


def test_marked_rows_are_not_published_again(on):
    repo, publisher = Repo(ROWS["plan_transition"]()), Publisher()
    assert _tick(repo, publisher) == 1
    assert _tick(repo, publisher) == 0
    assert len(publisher.sent) == 1


def test_a_filled_alert_publishes_plan_created_from_the_plan_store(on, monkeypatch):
    seen = []
    monkeypatch.setattr(pub, "_load_plan", lambda plan_id: seen.append(
        threading.current_thread() is threading.main_thread()) or _plan())
    repo, publisher = Repo(_alert()), Publisher()
    assert _tick(repo, publisher) == 1
    assert publisher.sent[0]["doc"]["data"]["entry"] == 100.0
    assert seen == [False]                                   # plan read off the event loop


def test_a_stub_waits_and_holds_back_later_rows_of_its_plan_only(on):
    stub = _alert(embed=False)
    same_plan = _with_plan(ROWS["plan_transition"](), "P-1")
    other = ROWS["trade_closed"]()
    repo, publisher = Repo(stub, same_plan, other), Publisher()
    assert _tick(repo, publisher) == 1
    assert [sent["doc"]["event_id"] for sent in publisher.sent] == [other["event_id"]]
    assert [event_id for event_id, _ in repo.marked] == [other["event_id"]]


@pytest.mark.parametrize("make, plan", [
    (lambda: _alert(), None),                                                 # plan_missing
    (lambda: _with_plan(ROWS["trade_closed"](), None), _plan()),              # trade_without_plan
])
def test_a_row_that_cannot_become_a_fact_is_marked_and_skipped(make, plan, on, monkeypatch,
                                                                caplog):
    monkeypatch.setattr(pub, "_load_plan", lambda plan_id: plan)
    row = make()
    later = ROWS["market_shock"]()
    repo, publisher = Repo(row, later), Publisher()
    with caplog.at_level(logging.WARNING, logger=pub.log.name):
        assert _tick(repo, publisher) == 1
    assert [event_id for event_id, _ in repo.marked] == [row["event_id"], later["event_id"]]
    assert any(r.getMessage().startswith(f"plan_event skipped event={row['event_id']} reason=")
               for r in caplog.records)


def test_a_publish_error_stops_the_pass_and_marks_nothing_after_it(on):
    rows = [ROWS["plan_transition"](), ROWS["trade_closed"](), ROWS["market_shock"]()]
    repo, publisher = Repo(*rows), Publisher(fail_on=rows[1]["event_id"])
    with pytest.raises(kafka_client.PublishError):
        _tick(repo, publisher)
    assert [event_id for event_id, _ in repo.marked] == [rows[0]["event_id"]]


def test_the_loop_swallows_a_failure_and_backs_off_60_s(on, monkeypatch, caplog):
    clock = {"t": 1000.0}
    monkeypatch.setattr(pub.time, "monotonic", lambda: clock["t"])
    repo = Repo(ROWS["plan_transition"]())
    monkeypatch.setattr(pub, "notify_queue_repo", lambda: repo)
    monkeypatch.setattr(kafka_client, "publisher",
                        lambda: Publisher(fail_on=repo.rows[0]["event_id"]))
    with caplog.at_level(logging.WARNING, logger=pub.log.name):
        asyncio.run(pub.publish_loop.coro())                 # never raises
    assert pub._RESUME_AT == 1060.0
    assert any("plan-event publisher failed; backing off 60 s" in r.getMessage()
               for r in caplog.records)
    clock["t"] = 1059.0
    assert asyncio.run(pub.publish_tick(repo=repo, publisher=Publisher(), now=NOW)) == 0
    assert len(repo.reads) == 1                              # backing off: not even read
    clock["t"] = 1060.5
    assert asyncio.run(pub.publish_tick(repo=repo, publisher=Publisher(), now=NOW)) == 1


def test_repository_calls_run_off_the_event_loop(on):
    repo = Repo(ROWS["plan_transition"]())
    _tick(repo, Publisher())
    assert repo.threads == {False}


def test_the_delivery_tick_never_touches_the_publisher():
    assert "plan_event_publisher" not in inspect.getsource(lifecycle_delivery)


def test_the_loop_is_always_on_and_guarded():
    started = loops._always_on_loops()
    assert started.index(pub.publish_loop) == started.index(ops_watch.held_price_watch) + 1
    assert started[-2] is loops.tape_feed                    # v263 order kept
    assert getattr(pub.publish_loop._error, "__loop_guard__", False) is True
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_plan_event_publisher.py`
Expected: FAIL at collection: `ImportError: cannot import name 'plan_event_publisher'`.

- [ ] **Step 3: Implement `swingbot/commands/scanning/plan_event_publisher.py`**

Module docstring: `v276: publishes one plan-event.v1 fact per notify_queue row queued at or after PLAN_EVENTS_SINCE (spec § Domain events). Its own loop, never a step of the delivery tick; any failure backs it off BACKOFF_S. At least once: publish, then mark; consumers dedupe on the event_id header.`

Imports: `asyncio`, `logging`, `time`, `datetime`/`timezone`, `jsonschema`, `from discord.ext import tasks`, `from swingbot import config`, `from swingbot.core.db.repositories.notify_queue import notify_queue_repo`, `from swingbot.core.infra import plan_events`, `from swingbot.core.infra.swallowed import swallowed`, `from . import kafka_client, kafka_envelope, loop_guard`. `kafka_client.publisher` is looked up through the module at call time, so tests can patch it.

Helpers, each under complexity 15:
- `_cutoff() -> datetime | None`: the Gate rule.
- `_backing_off() -> bool` (`time.monotonic() < _RESUME_AT`); `_back_off() -> None` (`global _RESUME_AT`).
- `_row_key(row) -> str`: `str((row.get("payload") or {}).get("plan_id") or row["kind"])`.
- `_record_key(doc) -> str`: `doc["plan_id"] or doc["data"]["status_kind"]`.
- `async _event_for(row) -> dict | None`: for an `alert` row, `plan = await asyncio.to_thread(_load_plan, row["payload"]["plan_id"])`; other kinds pass `plan=None`. Returns `plan_events.to_plan_event(row, plan)`.
- `async _publish_row(row, repo, publisher, now) -> bool`: catches `(ValueError, jsonschema.ValidationError)` from `_event_for` and takes the skip path (WARNING, mark, `False`). Otherwise it publishes, marks and returns `True`. `PublishError` is not caught here.

```python
async def publish_tick(*, repo=None, publisher=None, now=None) -> int:
    """One pass over the unpublished rows; the number published."""
    since = _cutoff()
    if since is None or _backing_off():
        return 0
    repo = repo or notify_queue_repo()
    publisher = publisher or kafka_client.publisher()
    now = now or datetime.now(timezone.utc)
    rows = await asyncio.to_thread(repo.unpublished, since=since, limit=BATCH)
    published, waiting = 0, set()
    for row in rows:
        key = _row_key(row)
        if key in waiting or not plan_events.is_complete(row):
            waiting.add(key)
            continue
        published += await _publish_row(row, repo, publisher, now)
    return published


@tasks.loop(seconds=5)
async def publish_loop():
    """Never raises: a failure backs the publisher off BACKOFF_S."""
    try:
        await publish_tick()
    except Exception as exc:
        swallowed(log, "ops.plan_event_publish", exc,
                  "plan-event publisher failed; backing off %d s", BACKOFF_S)
        _back_off()


loop_guard.restart_on_error(publish_loop, "plan_event_publish")
```

- [ ] **Step 4: Register the loop in `swingbot/commands/scanning/loops.py`**

In `_always_on_loops`, under the `stream_monitor` import, add `from . import plan_event_publisher   # v276; imported here like stream_monitor`. Insert `plan_event_publisher.publish_loop,` right after `ops_watch.held_price_watch,` in the returned tuple.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_plan_event_publisher.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/commands/test_override_verdict_loop.py`
Expected: PASS (the `tape_feed` / `stream_wake` order holds).

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS (`ops.plan_event_publish` is a new, unique tag, and `BASELINE` is unchanged).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 6: Commit**

```bash
git add swingbot/commands/scanning/plan_event_publisher.py swingbot/commands/scanning/loops.py tests/commands/test_plan_event_publisher.py
git commit -m "feat(v276): plan-event publisher loop, per-key order, 60 s back-off"
```

### Task V276-21: Fixture generator and committed fixtures

**Model:** sonnet — a deterministic script that drives existing renderers through the V276-8 harness; every output is schema-validated before it is written.

**Files:**
- Create: `scripts/dev/gen_alert_fixtures.py`
- Create: `contracts/fixtures/` (every file Step 4's run writes: 8 + 5 + 5 + 1 + 1 = 20 files)
- Modify: `.gitattributes` (one line; see Decisions)
- Create: `tests/scripts/test_gen_alert_fixtures.py` (suite `tooling-e-z`)

**Interfaces:**
- Consumes: V276-8 `tests/commands/delivery_capture.py` (`_row`, `_patch`, `_Trace`, `CaptureChannel`, `CaptureBot`, `MAIN_ID`, `NOTICE_ID`, `STATUS_ID`); `tests/scanning/test_lifecycle_notifications.py::event` (the `CLOSED` transition); V276-11 `lifecycle_delivery.prepare_event(bot, event, *, gates=False)`; V276-12 `kafka_envelope.build_envelope`, `encode`, `post_digest`; V276-3 `envelope_signing.sign`, `topic_key`; V276-4 `alert_contracts.validate`; V276-19 `plan_events.to_plan_event`, `EVENT_TYPES`.
- Produces (ledger, final; V276-25 and the later JUnit tests read these files):
  - `contracts/fixtures/alert-event/<kind>-<phase>.json`: exactly `alert-single`, `alert-simple`, `alert-full`, `trade_closed-single`, `plan_transition-single`, `market_shock-single`, `bear_regime-single`, `intraday_trend-single`.
  - `contracts/fixtures/plan-event/<Type>.json`, one per `EVENT_TYPES` entry.
  - `contracts/fixtures/delivery-result/<kind>.json` for `delivered`, `partial`, `retryable`, `expired` and `rejected`. All five belong to the `alert-single` envelope.
  - `contracts/fixtures/signed/alert-event.signed.json` = `{"secret", "value_b64", "x-sig", "key_hex"}`. `value_b64` is the base64 of `encode(alert-single envelope)`, `x-sig` is `sign(value, secret)` and `key_hex` is `topic_key(secret).hex()`.
  - `contracts/fixtures/digest/posts.json` = `[{"post": <wire post>, "digest": post_digest(post)}]`, covering every post of every alert-event fixture in file-name order, then post order.
  - `gen_alert_fixtures.render() -> dict[str, bytes]` (relative POSIX path → file bytes), `drift(files, root=FIXTURES) -> list[str]`, `write(files, root=FIXTURES) -> None`, `main(argv=None) -> int` (`--check` exits 1 on drift; `--out <dir>` defaults to `FIXTURES`).

**Decisions this task pins:**
- **The rows are the golden's rows.** `delivery_capture._row(case)` builds every row under the patches of `delivery_capture._patch`, so the fixtures, the characterisation golden and the relay tests all describe the same posts. The generator runs `_patch` inside `pytest.MonkeyPatch.context()`, and every patch is undone when `render()` returns. Importing from `tests` follows the precedent of `scripts/dev/record_scan_fixture.py` and `scripts/reports/parity_sizing.py`. The script inserts the repo root into `sys.path` first.
- **Frozen clock.** `FROZEN = datetime(2026, 12, 16, 15, 0, tzinfo=timezone.utc)`; `discord.utils.utcnow` is patched to return it for the whole render (`components.apply_chrome` stamps embeds with it). `HANDED_OFF = FROZEN + 5 s`, `DEADLINE = HANDED_OFF + 20 s` (the `ALERT_HANDOFF_DEADLINE_S` default), `LEASE_TOKEN = "fixture-lease-token"`. Alert rows get `payload["analysed_at"] = (FROZEN - 30 s).timestamp()`.
- **Chart.** Any row with a `chart_path` has it replaced by a file named `AAPL_2w.png` (the name `delivery_capture._chart` uses) holding `PNG_1X1`, a fixed 1×1 PNG: `base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")`. The file lives in a `tempfile.TemporaryDirectory()` that stays open until every envelope is built (`post_to_wire` reads the bytes).
- **Cases.** The envelopes come from `ENVELOPE_CASES = ("trade_closed", "plan_transition", "market_shock", "bear_regime", "intraday_trend", "two_phase", "simple", "full_after_simple")`. Each is prepared with `gates=False` (no cooldown read, no record) and named `f"{row['kind']}-{prepared.phase}"`. `render()` raises `RuntimeError("fixture_set_changed:<names>")` unless the names are exactly the eight in Produces.
- **Plan events.** `FIXTURE_PLAN = SimpleNamespace(plan_id="p-AAPL", ticker="AAPL", direction="bullish", strategy="RSI", horizon_key="2w", entry_price=187.5, trigger_price=187.2, stop_loss=182.0, tp1=196.0, tp2=204.0)`. The rows are `two_phase` (→ `PlanCreated`), `notice_event("plan_transition", "CLOSED")` (→ `PlanEnded`), `plan_transition` (→ `PlanCancelled`), `trade_closed` and `market_shock`. Each file is named by `doc["type"]`.
- **Results.** All five results start from one base: `schema_version` 1, the `alert-single` envelope's `event_id`, `plan_id`, `lease_token` and `phase`, `shadow` False, `handed_off_at` = `HANDED_OFF`, `completed_at` = `HANDED_OFF + 3 s`, and `error`, `retry_after_s` and `reason` None. Landed post `i` (0-based) is `{"role", "channel_id"}` from the envelope post, plus `message_id = str(1300000000000000001 + i)`, `acked_at = HANDED_OFF + (i + 1) s` and `digest = post_digest(post)`. Per kind:
  - `delivered`: both posts.
  - `partial`: the first post, and `error` `"discord_503"`.
  - `retryable`: no posts, `error` `"discord_429"`, `retry_after_s` 2.5.
  - `expired`: no posts, `reason` `"deadline_passed"`.
  - `rejected`: no posts, `error` `"discord_400"`, `reason` `"discord_4xx"`.
  Each result is passed through `alert_contracts.validate("delivery-result.v1", doc)`.
- **Bytes.** Each file is `(json.dumps(doc, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")`, written with `Path.write_bytes`, so it is LF on Windows too. This host has `core.autocrlf=true`, so `.gitattributes` gains `contracts/fixtures/** -text` with the comment `# v276: cross-language fixtures (pytest + JUnit) pinned byte for byte; no line-ending conversion.`, next to the v262 fixture rule. Without it, a checkout turns the files into CRLF and `--check` drifts.
- **Drift.** `drift` lists, sorted, each rendered path that is missing or has different bytes under `root`, and each `*.json` under `root` that `render()` does not produce. `write` creates the folders, writes every file and deletes those stale `*.json` files. `main` prints `drift: <path>` per entry and returns 1, or prints `fixtures up to date (<n> files)` and returns 0. Without `--check` it writes and prints `wrote <n> files to <root>`.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_gen_alert_fixtures.py`:

```python
"""v276: the cross-language fixtures (spec § Kafka topology, Fixtures): rendered
from the real renderers under a frozen clock, schema-valid, committed, drift-checked."""
import base64
import json
import subprocess

import discord
import pytest

from scripts.dev import gen_alert_fixtures as gen
from swingbot import config
from swingbot.commands.scanning import kafka_envelope
from swingbot.core.infra import alert_contracts, envelope_signing, plan_events

ENVELOPES = ("alert-full", "alert-simple", "alert-single", "bear_regime-single",
             "intraday_trend-single", "market_shock-single", "plan_transition-single",
             "trade_closed-single")
RESULTS = ("delivered", "expired", "partial", "rejected", "retryable")


@pytest.fixture(scope="module")
def files():
    return gen.render()


def _doc(files, path):
    return json.loads(files[path].decode("utf-8"))


def test_the_file_set_is_pinned(files):
    expected = ({f"alert-event/{name}.json" for name in ENVELOPES}
                | {f"plan-event/{t}.json" for t in plan_events.EVENT_TYPES}
                | {f"delivery-result/{kind}.json" for kind in RESULTS}
                | {"signed/alert-event.signed.json", "digest/posts.json"})
    assert set(files) == expected


def test_rendering_is_deterministic_and_restores_every_patch(files):
    utcnow, mode = discord.utils.utcnow, config.ALERT_DELIVERY
    assert gen.render() == files
    assert (discord.utils.utcnow, config.ALERT_DELIVERY) == (utcnow, mode)


def test_files_are_lf_utf8_json_ending_in_a_newline(files):
    for path, data in files.items():
        assert b"\r" not in data and data.endswith(b"\n"), path
        json.loads(data.decode("utf-8"))


@pytest.mark.parametrize("name", ENVELOPES)
def test_each_envelope_validates_with_its_roles(name, files):
    doc = _doc(files, f"alert-event/{name}.json")
    alert_contracts.validate("alert-event.v1", doc)
    roles = {"alert-single": ["mirror", "full"], "alert-simple": ["mirror"],
             "alert-full": ["full"]}.get(name, ["single"])
    assert [post["role"] for post in doc["posts"]] == roles
    assert doc["phase"] == name.rsplit("-", 1)[1]
    assert (doc["handed_off_at"], doc["lease_token"]) == (gen.HANDED_OFF.isoformat(),
                                                         gen.LEASE_TOKEN)
    assert len({post["nonce"] for post in doc["posts"]}) == len(doc["posts"])
    assert all(isinstance(post["channel_id"], str) and post["channel_id"].isdigit()
               for post in doc["posts"])


def test_the_full_alert_carries_the_fixed_png(files):
    full = _doc(files, "alert-event/alert-single.json")["posts"][1]
    assert full["attachment"] == {"filename": "AAPL_2w.png",
                                  "png_base64": base64.b64encode(gen.PNG_1X1).decode("ascii")}
    assert full["components"]                                  # the plan buttons travel


@pytest.mark.parametrize("type_", plan_events.EVENT_TYPES)
def test_each_plan_event_validates_and_is_named_by_its_type(type_, files):
    doc = _doc(files, f"plan-event/{type_}.json")
    alert_contracts.validate("plan-event.v1", doc)
    assert doc["type"] == type_


def test_plan_created_comes_from_the_fixture_plan(files):
    data = _doc(files, "plan-event/PlanCreated.json")["data"]
    assert (data["entry"], data["stop"], data["targets"], data["risk_r"]) == (
        187.5, 182.0, [196.0, 204.0], 5.5)


@pytest.mark.parametrize("kind", RESULTS)
def test_each_result_validates_against_the_single_envelope(kind, files):
    doc = _doc(files, f"delivery-result/{kind}.json")
    alert_contracts.validate("delivery-result.v1", doc)
    envelope = _doc(files, "alert-event/alert-single.json")
    assert (doc["kind"], doc["event_id"], doc["lease_token"]) == (
        kind, envelope["event_id"], envelope["lease_token"])
    landed = {"delivered": 2, "partial": 1}.get(kind, 0)
    assert [post["digest"] for post in doc["posts"]] == [
        kafka_envelope.post_digest(post) for post in envelope["posts"][:landed]]


def test_the_signed_fixture_verifies_with_its_secret(files):
    signed = _doc(files, "signed/alert-event.signed.json")
    value = base64.b64decode(signed["value_b64"])
    assert envelope_signing.verify(value, signed["x-sig"], [signed["secret"]])
    assert not envelope_signing.verify(value + b" ", signed["x-sig"], [signed["secret"]])
    assert signed["key_hex"] == envelope_signing.topic_key(signed["secret"]).hex()
    assert json.loads(value) == _doc(files, "alert-event/alert-single.json")
    assert value == kafka_envelope.encode(json.loads(value))


def test_every_post_digest_is_listed(files):
    pairs = _doc(files, "digest/posts.json")
    count = sum(len(_doc(files, f"alert-event/{name}.json")["posts"]) for name in ENVELOPES)
    assert len(pairs) == count
    assert all(kafka_envelope.post_digest(p["post"]) == p["digest"] for p in pairs)


def test_check_reports_a_changed_a_missing_and_a_stale_file(files, tmp_path):
    gen.write(files, root=tmp_path)
    assert gen.drift(files, root=tmp_path) == []
    (tmp_path / "plan-event" / "PlanEnded.json").write_bytes(b"{}\n")
    (tmp_path / "digest" / "posts.json").unlink()
    (tmp_path / "plan-event" / "PlanFilled.json").write_bytes(b"{}\n")
    assert gen.drift(files, root=tmp_path) == [
        "digest/posts.json", "plan-event/PlanEnded.json", "plan-event/PlanFilled.json"]
    assert gen.main(["--check", "--out", str(tmp_path)]) == 1
    assert gen.main(["--out", str(tmp_path)]) == 0
    assert not (tmp_path / "plan-event" / "PlanFilled.json").exists()
    assert gen.main(["--check", "--out", str(tmp_path)]) == 0


def test_the_committed_fixtures_are_current():
    assert gen.main(["--check"]) == 0


def test_git_never_converts_fixture_line_endings():
    out = subprocess.run(["git", "check-attr", "text", "contracts/fixtures/digest/posts.json"],
                         capture_output=True, text=True, check=True, cwd=gen.REPO).stdout
    assert out.strip().endswith("text: unset")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_gen_alert_fixtures.py`
Expected: FAIL at collection: `ImportError: cannot import name 'gen_alert_fixtures' from 'scripts.dev'`.

- [ ] **Step 3: Implement `scripts/dev/gen_alert_fixtures.py`**

Module docstring: the first line is `v276 V276-21: write the cross-language fixtures under contracts/fixtures/.`, followed by the two usage lines (`python scripts/dev/gen_alert_fixtures.py` and `... --check`) and one paragraph: `Rendered from the real renderers (prepare_event over the characterisation rows of tests/commands/delivery_capture.py) under a frozen clock with a fixed 1x1 PNG; validated against contracts/*.schema.json before writing. Regenerate only when a renderer, the envelope builder or a schema changes, and commit the result: pytest (tests/scripts/test_gen_alert_fixtures.py) and JUnit both read these bytes.`

Constants: `REPO = Path(__file__).resolve().parents[2]`, `FIXTURES = REPO / "contracts" / "fixtures"`, and the Decisions' `FROZEN`, `HANDED_OFF`, `DEADLINE`, `LEASE_TOKEN`, `SIGNING_SECRET = "fixture-secret"`, `PNG_1X1`, `ENVELOPE_CASES`, `ENVELOPE_NAMES` (the eight, sorted), `RESULT_KINDS`, `FIXTURE_PLAN`.

Functions, each under complexity 15. Imports of `swingbot` and `tests` go inside `render()`'s helpers, after `sys.path.insert(0, str(REPO))`:
- `dump(doc) -> bytes`: the Bytes rule.
- `_bot(cap, case)`: returns `(trace, bot, simple)` built exactly as `delivery_capture.run_case` builds them (ids `iter(range(900001, 900100))`; `simple` None for `two_phase_no_simple_channel`, which `ENVELOPE_CASES` does not use).
- `_envelope(cap, mp, case, png_path) -> tuple[str, dict]`: `trace, bot, simple = _bot(cap, case)`; `cap._patch(mp, case, trace, bot, simple)`; `row = cap._row(case)`. For an `alert` row it sets `analysed_at`, and swaps `chart_path` for `png_path` when one is set. Then `prepared = asyncio.run(lifecycle_delivery.prepare_event(bot, row, gates=False))`. It raises `RuntimeError(f"not_prepared:{case}:{prepared}")` when that is a str. Returns `(f"{row['kind']}-{prepared.phase}", build_envelope(row, prepared.phase, prepared.posts, lease_token=LEASE_TOKEN, deadline=DEADLINE, handed_off_at=HANDED_OFF))`.
- `alert_events() -> dict[str, dict]`: one `pytest.MonkeyPatch.context()` holds the `discord.utils.utcnow` patch for the whole render, around the temporary PNG folder and every case, plus the name-set check.
- `plan_event_docs() -> dict[str, dict]`: the Decisions' five rows, inside the same kind of frozen-clock context, keyed by `doc["type"]`; checks the key set equals `plan_events.EVENT_TYPES`.
- `delivery_results(envelope) -> dict[str, dict]`, `signed(envelope) -> dict`, `digests(envelopes) -> list[dict]`: the Decisions.
- `render() -> dict[str, bytes]`: assembles the 20 paths with `dump`.
- `drift`, `write`, `main`: the Drift rule; `argparse` with `--check` (store_true) and `--out` (`type=Path`, default `FIXTURES`).

- [ ] **Step 4: Add the `.gitattributes` rule and generate the fixtures**

Add the Decisions' two lines to `.gitattributes`, directly under the `tests/fixtures/v262_recorded_scan/*.csv -text` rule.

Run: `python scripts/dev/gen_alert_fixtures.py`
Expected: `wrote 20 files to .../contracts/fixtures`.

Run: `python scripts/dev/gen_alert_fixtures.py --check`
Expected: `fixtures up to date (20 files)`, exit 0. Run it twice: the second run must print the same thing, which shows the output does not depend on the clock.

Open `contracts/fixtures/alert-event/alert-single.json` and check by eye that there are two posts, `mirror` then `full`, that the `full` post carries the PNG attachment and the plan buttons in `components`, and that every `channel_id` is a quoted string. (A wall-clock timestamp left in an embed shows up as `test_rendering_is_deterministic_and_restores_every_patch` failing.)

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_gen_alert_fixtures.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 6: Commit**

```bash
git add .gitattributes scripts/dev/gen_alert_fixtures.py contracts/fixtures tests/scripts/test_gen_alert_fixtures.py
git commit -m "feat(v276): committed cross-language fixtures and their generator"
```

### Task V276-22: Ops watch: held rows and overdue rows

**Model:** sonnet — two pure verdicts over a status dict, a per-key throttle and a guarded loop, in the shape of `ops_watch.py`.

**Files:**
- Create: `swingbot/commands/scanning/ops_watch_dispatcher.py`
- Modify: `swingbot/commands/scanning/loops.py` (`_always_on_loops`, after V276-20's line)
- Create: `tests/scanning/test_ops_watch_dispatcher.py` (suite `scanning`)

**Interfaces:**
- Consumes: V276-6 `notify_queue_repo().handoff_status(*, now)` (`handed_off`, `in_flight`, `held`, `oldest_due_s`); V276-18 `kafka_results.ConsumerHealth(healthy, heartbeat_age_s, lag)`, `kafka_results.consumer_health()`; V276-1 `config.ALERT_DELIVERY`, `config.ALERT_HELD_MAX_S`; existing `ops_watch._post(embed) -> bool` (`ops_watch.py:201`; False with no ops channel, raises on a failed send), `notices.system_embed(Kind.HEALTH_ALERT, detail, description)`, `loop_guard.restart_on_error`, `swallowed`.
- Produces (ledger, final; V276-23 extends the tick):
  - `WARN_EVERY = timedelta(minutes=15)`, `OVERDUE_S = 180`
  - `queue_verdicts(now, status: dict, health: ConsumerHealth) -> list[str]`: a sublist of `["held", "overdue"]`, in that order.
  - `async dispatcher_watch_tick(now=None) -> list[str]`: the verdict keys actually posted by this tick.
  - `dispatcher_watch`: `tasks.loop(seconds=60)`, guarded by `loop_guard.restart_on_error(dispatcher_watch, "dispatcher_watch")`.
  - private: `_WARNED: dict[str, datetime]` (key → last successful post), `async _warn(key, embed, now) -> bool`, `_EMBEDS: dict[str, Callable]` (key → `(status, health) -> embed`). V276-23 adds a `_STATS_EMBEDS` table beside it, keyed the same way but built from a `StatsReading`, and reuses `_warn`.

**Rules this task pins (spec § Error handling summary, Ops watch; Global Constraints, Ops watch):**
- **java mode only.** The tick returns `[]` without reading anything unless `config.ALERT_DELIVERY == "java"`. In `python` and `shadow` mode the bot posts every row itself, so these rules do not apply.
- **`held`**: `status["held"] > 0` and `not health.healthy`. A handed-off row is waiting on a stalled result consumer. It pings **at once**: the first tick that sees it posts, with no grace period. With a healthy consumer, rows counted in `held` are about to resolve, so the rule says nothing.
- **`overdue`**: `status["oldest_due_s"]` is not None and `> OVERDUE_S` (strictly more than 180 s). Some row has been due and undelivered for more than 3 minutes, whatever the reason.
- `now` is in the signature so every verdict function takes the tick's instant (`stats_verdict` in V276-23 needs it). The two queue rules do not read it.
- **Throttle, per key.** A key posts when it has never posted or its last successful post is at least `WARN_EVERY` old. The instant is recorded only after `ops_watch._post` returns True. No ops channel (False) logs a WARNING `dispatcher watch: <key> verdict but no ops channel configured; not posted` and records nothing. A send that raises propagates to the loop, which swallows it, so the next tick retries, as `ops_watch` escalation does. There is no recovery post, and the 15 min repeat is the reminder.
- **Embeds** (`Kind.HEALTH_ALERT`):
  - `held`: detail `alert dispatcher: results stalled`. Description `{held} handed-off alert row(s) wait on the result consumer (heartbeat {age}, lag {lag}). Each posts directly with the delay banner once ALERT_HELD_MAX_S ({held_max} s) has passed.` Here `{age}` is `f"{heartbeat_age_s:.0f} s"` or `n/a`, and `{lag}` is the int or `n/a`.
  - `overdue`: detail `alert delivery overdue`. Description `The oldest due notify_queue row has waited {due} s (limit {OVERDUE_S} s). Handed off {handed_off}, in flight {in_flight}, held {held}.` Here `{due}` is `int(oldest_due_s)`.
- `handoff_status` runs through `asyncio.to_thread`. `consumer_health()` is in-process and cheap, so it is called directly.
- **Loop.** `dispatcher_watch` wraps the tick in `try`/`except Exception` and calls `swallowed(log, "ops.dispatcher_watch", exc, "dispatcher watch tick failed", level=logging.ERROR, exc_info=True)`. It never raises. `ops_watch_dispatcher` never imports `loops` at module level, by `ops_watch.py`'s rule.
- **Registration.** `_always_on_loops` imports `ops_watch_dispatcher` inside the function, next to `plan_event_publisher`, and puts `ops_watch_dispatcher.dispatcher_watch` directly after `plan_event_publisher.publish_loop`.

- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_ops_watch_dispatcher.py`:

```python
"""v276: the dispatcher's ops-watch rules in java mode (spec § Error handling
summary): held rows ping at once, overdue rows warn, each key at most once per
15 minutes; never a crash."""
import asyncio
import datetime as dt
import logging
import threading

import pytest

from swingbot import config
from swingbot.commands.scanning import kafka_results, loops, ops_watch
from swingbot.commands.scanning import ops_watch_dispatcher as owd
from swingbot.commands.scanning import plan_event_publisher

NOW = dt.datetime(2026, 12, 16, 15, 0, tzinfo=dt.timezone.utc)
HEALTHY = kafka_results.ConsumerHealth(healthy=True, heartbeat_age_s=2.0, lag=0)
STALLED = kafka_results.ConsumerHealth(healthy=False, heartbeat_age_s=95.0, lag=7)
QUIET = dict(handed_off=0, in_flight=0, held=0, oldest_due_s=None)


def _status(**over):
    return QUIET | over


@pytest.fixture
def watch(monkeypatch):
    state = {"status": _status(), "health": HEALTHY, "posted": [], "channel": True,
             "reads": [], "fail": False}

    class Repo:
        def handoff_status(self, *, now, conn=None):
            state["reads"].append((now, threading.current_thread() is threading.main_thread()))
            return dict(state["status"])

    async def post(embed):
        if state["fail"]:
            raise RuntimeError("discord down")
        if state["channel"]:
            state["posted"].append(embed)
        return state["channel"]

    monkeypatch.setattr(config, "ALERT_DELIVERY", "java", raising=False)
    monkeypatch.setattr(config, "ALERT_HELD_MAX_S", 300, raising=False)
    monkeypatch.setattr(owd, "notify_queue_repo", lambda: Repo())
    monkeypatch.setattr(kafka_results, "consumer_health", lambda now=None: state["health"])
    monkeypatch.setattr(ops_watch, "_post", post)
    monkeypatch.setattr(owd, "_WARNED", {})
    return state


def _tick(at=NOW):
    return asyncio.run(owd.dispatcher_watch_tick(at))


def test_constants():
    assert owd.WARN_EVERY == dt.timedelta(minutes=15)
    assert owd.OVERDUE_S == 180
    assert owd.dispatcher_watch.seconds == 60


@pytest.mark.parametrize("status, health, expected", [
    (_status(), HEALTHY, []),
    (_status(held=2), STALLED, ["held"]),
    (_status(held=2), HEALTHY, []),                      # a healthy consumer resolves them
    (_status(held=0), STALLED, []),
    (_status(oldest_due_s=180.0), HEALTHY, []),          # more than 180 s, not at
    (_status(oldest_due_s=180.5), HEALTHY, ["overdue"]),
    (_status(held=1, oldest_due_s=400.0), STALLED, ["held", "overdue"]),
])
def test_queue_verdicts(status, health, expected):
    assert owd.queue_verdicts(NOW, status, health) == expected


@pytest.mark.parametrize("mode", ["python", "shadow"])
def test_outside_java_mode_nothing_is_read_or_posted(mode, watch, monkeypatch):
    monkeypatch.setattr(config, "ALERT_DELIVERY", mode, raising=False)
    watch["status"], watch["health"] = _status(held=3, oldest_due_s=900.0), STALLED
    assert _tick() == []
    assert (watch["reads"], watch["posted"]) == ([], [])


def test_a_held_row_pings_at_once_then_once_per_15_minutes(watch):
    watch["status"], watch["health"] = _status(handed_off=2, held=2), STALLED
    assert _tick() == ["held"]
    assert _tick(NOW + dt.timedelta(minutes=14, seconds=59)) == []
    assert _tick(NOW + dt.timedelta(minutes=15)) == ["held"]
    assert len(watch["posted"]) == 2
    text = watch["posted"][0].description
    assert text.startswith("2 handed-off alert row(s) wait on the result consumer "
                           "(heartbeat 95 s, lag 7).")
    assert "ALERT_HELD_MAX_S (300 s)" in text


def test_unknown_heartbeat_and_lag_read_n_a(watch):
    watch["status"] = _status(held=1)
    watch["health"] = kafka_results.ConsumerHealth(healthy=False, heartbeat_age_s=None, lag=None)
    assert _tick() == ["held"]
    assert "(heartbeat n/a, lag n/a)" in watch["posted"][0].description


def test_an_overdue_row_warns_with_its_age(watch):
    watch["status"] = _status(handed_off=3, in_flight=1, held=0, oldest_due_s=400.7)
    assert _tick() == ["overdue"]
    assert watch["posted"][0].description == (
        "The oldest due notify_queue row has waited 400 s (limit 180 s). "
        "Handed off 3, in flight 1, held 0.")


def test_each_key_has_its_own_throttle(watch):
    watch["status"], watch["health"] = _status(held=1), STALLED
    assert _tick() == ["held"]
    watch["status"] = _status(held=1, oldest_due_s=200.0)
    assert _tick(NOW + dt.timedelta(minutes=1)) == ["overdue"]


def test_no_ops_channel_records_nothing_so_the_next_tick_retries(watch, caplog):
    watch["status"], watch["health"], watch["channel"] = _status(held=1), STALLED, False
    with caplog.at_level(logging.WARNING, logger=owd.log.name):
        assert _tick() == []
    assert any(r.getMessage() == "dispatcher watch: held verdict but no ops channel "
               "configured; not posted" for r in caplog.records)
    watch["channel"] = True
    assert _tick(NOW + dt.timedelta(seconds=60)) == ["held"]


def test_the_loop_never_raises(watch, caplog):
    watch["status"], watch["health"], watch["fail"] = _status(held=1), STALLED, True
    with caplog.at_level(logging.ERROR, logger=owd.log.name):
        asyncio.run(owd.dispatcher_watch.coro())
    assert any(r.getMessage() == "dispatcher watch tick failed" for r in caplog.records)
    assert owd._WARNED == {}                              # the failed send is retried


def test_the_status_is_read_off_the_event_loop_at_the_tick_instant(watch):
    _tick()
    assert watch["reads"] == [(NOW, False)]


def test_the_watch_is_always_on_and_guarded():
    started = loops._always_on_loops()
    assert started.index(owd.dispatcher_watch) == started.index(
        plan_event_publisher.publish_loop) + 1
    assert started[-2] is loops.tape_feed
    assert getattr(owd.dispatcher_watch._error, "__loop_guard__", False) is True
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_ops_watch_dispatcher.py`
Expected: FAIL at collection: `ImportError: cannot import name 'ops_watch_dispatcher'`.

- [ ] **Step 3: Implement `swingbot/commands/scanning/ops_watch_dispatcher.py`**

Module docstring: `v276: the alert dispatcher's ops-watch rules, java mode only (spec § Error handling summary). A sibling of ops_watch.py (index Handoff decision 6): it reuses ops_watch._post, and like ops_watch it never imports loops at module level. Each rule key warns at most once per WARN_EVERY; nothing here ever raises out of the loop.`

Imports: `asyncio`, `logging`, `datetime as dt`, `from typing import Callable`, `from discord.ext import tasks`, `from swingbot import config`, `from swingbot.core.db.repositories.notify_queue import notify_queue_repo`, `from swingbot.core.infra.swallowed import swallowed`, `from swingbot.core.presentation.kinds import Kind`, `from . import kafka_results, loop_guard, notices, ops_watch`. `ops_watch._post` and `kafka_results.consumer_health` are looked up through their modules at call time, so tests can patch them.

Functions, each under complexity 15:
- `queue_verdicts(now, status, health) -> list[str]`: the two rules, `held` first.
- `_age(health) -> str`, `_lag(health) -> str`: the `n/a` rendering.
- `_held_embed(status, health)`, `_overdue_embed(status, health)`: `notices.system_embed(Kind.HEALTH_ALERT, <detail>, <description>)` with the exact copy above. `_EMBEDS = {"held": _held_embed, "overdue": _overdue_embed}`.
- `_due(key, now) -> bool`: `key not in _WARNED or now - _WARNED[key] >= WARN_EVERY`.
- `async _warn(key, embed, now) -> bool`: returns False when not `_due`. Otherwise it awaits `ops_watch._post(embed)`. On False it logs the no-channel WARNING and returns False. On True it sets `_WARNED[key] = now`, logs a WARNING `dispatcher watch: <key> posted` and returns True.

```python
async def dispatcher_watch_tick(now=None) -> list[str]:
    """One pass of the java-mode rules; the keys it posted."""
    now = now or dt.datetime.now(dt.timezone.utc)
    if config.ALERT_DELIVERY != "java":
        return []
    status = await asyncio.to_thread(lambda: notify_queue_repo().handoff_status(now=now))
    health = kafka_results.consumer_health()
    posted = []
    for key in queue_verdicts(now, status, health):
        if await _warn(key, _EMBEDS[key](status, health), now):
            posted.append(key)
    return posted


@tasks.loop(seconds=60)
async def dispatcher_watch():
    """v276: never raises; a failed post is retried next tick."""
    try:
        await dispatcher_watch_tick()
    except Exception as exc:
        swallowed(log, "ops.dispatcher_watch", exc, "dispatcher watch tick failed",
                  level=logging.ERROR, exc_info=True)


loop_guard.restart_on_error(dispatcher_watch, "dispatcher_watch")
```

- [ ] **Step 4: Register the loop in `swingbot/commands/scanning/loops.py`**

In `_always_on_loops`, add `from . import ops_watch_dispatcher   # v276; imported here like stream_monitor` under the `plan_event_publisher` import, and insert `ops_watch_dispatcher.dispatcher_watch,` right after `plan_event_publisher.publish_loop,`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_ops_watch_dispatcher.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/scanning/test_ops_watch.py`
Expected: PASS (`ops_watch.py` is unchanged; this confirms the sibling import causes no cycle).

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS (`ops.dispatcher_watch` is new and unique).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 6: Commit**

```bash
git add swingbot/commands/scanning/ops_watch_dispatcher.py swingbot/commands/scanning/loops.py tests/scanning/test_ops_watch_dispatcher.py
git commit -m "feat(v276): ops watch for held and overdue rows in java mode"
```

### Task V276-23: Ops watch: dispatcher stats, unreachable endpoint, 503 grace

**Model:** sonnet — one stdlib HTTP read and a truth table over its result, added to V276-22's tick.

**Files:**
- Modify: `swingbot/commands/scanning/ops_watch_dispatcher.py`
- Modify: `tests/scanning/test_ops_watch_dispatcher.py`

**Interfaces:**
- Consumes: V276-22 `_warn(key, embed, now)`, `dispatcher_watch_tick`, the `watch` fixture; V276-34's endpoint contract (part 9): `GET /stats/delivery?minutes=5` answers 200 `{"window_minutes", "from", "to", "started_at", "counts": {kind: n}, "p95_ms", "p99_ms", "by_role"}`. While a store is restoring it answers 503 `{"status": "unavailable", "started_at"}` with `Retry-After: 5`. Also the existing `ops_watch.parse_moment(iso)` (naive is read as UTC, unreadable is None).
- Produces (ledger, final):
  - `STATS_URL = "http://alert-dispatcher:8080/stats/delivery?minutes=5"`, `SLOW_HOP_MS = 5000`, `START_GRACE_S = 120`
  - `StatsReading(status: int | None, body: dict | None)` (a `NamedTuple`). `status` None means no HTTP answer at all.
  - `fetch_stats(url: str = STATS_URL, timeout_s: float = 3.0) -> StatsReading`
  - `stats_verdict(now, reading: StatsReading) -> str | None`: one of `"rejected"`, `"slow_hop"`, `"unreachable"`, or None.
  - private `_STATS_EMBEDS: dict[str, Callable[[StatsReading], embed]]`

**Rules this task pins (spec § Error handling summary; Global Constraints, Ops watch):**
- **`fetch_stats`** uses the stdlib only (`urllib.request.urlopen(url, timeout=timeout_s)`; the bot has no HTTP client dependency to reuse). It never raises:
  - 2xx: `StatsReading(resp.status, _json(body))`.
  - `urllib.error.HTTPError` (caught before `URLError`, its parent): `StatsReading(exc.code, _json(exc.read()))`.
  - `URLError`, `OSError` (which covers a timeout) or `ValueError`: `StatsReading(None, None)`, logged at INFO `dispatcher stats unreachable: <error>`.
  - `_json(raw)` returns the decoded object when it is a `dict`, else None. A `ValueError` (which includes `UnicodeDecodeError`) also gives None.
  These handlers catch specific types, not `Exception`, so they need no `swallowed` tag.
- **`stats_verdict`**, in this order:
  1. `status is None` → `unreachable`.
  2. `status == 503`: read `started = ops_watch.parse_moment((body or {}).get("started_at"))`. When it is not None and `(now - started).total_seconds() < START_GRACE_S`, return None: a freshly restarted dispatcher restoring its stores is not an incident. Otherwise → `unreachable`.
  3. Any other non-200 status, or a 200 with no usable body → `unreachable`.
  4. `counts.get("rejected", 0) > 0` → `rejected`. A dead-lettered envelope outranks latency.
  5. `p95_ms` is not None and `> SLOW_HOP_MS` (strictly more) → `slow_hop`.
  6. Otherwise None. An empty window (`p95_ms` null, no counts) is quiet.
- **Embeds** (`Kind.HEALTH_ALERT`, via `notices.system_embed`):
  - `slow_hop`: detail `alert dispatcher slow`. Description `Hand-off to Discord ack p95 {p95_ms} ms over the last {window_minutes} min (limit 5000 ms); p99 {p99_ms} ms.`
  - `rejected`: detail `alert dispatcher rejected alerts`. Description `{n} envelope(s) rejected and dead-lettered in the last {window_minutes} min; the bot posted each directly. Inspect alerts.v1.dlq with ReplayDlq.`
  - `unreachable`: detail `alert dispatcher unreachable`. Description `GET {STATS_URL} answered {status or "nothing"}. Delivery goes on: a hand-off with no result is posted directly after its lease.`
- **Tick.** After the queue rules, and only in java mode, the tick runs `reading = await asyncio.to_thread(fetch_stats)` and then `key = stats_verdict(now, reading)`. A non-None key goes through `_warn(key, _STATS_EMBEDS[key](reading), now)`, so it shares the per-key 15 min throttle and the no-channel handling. The posted list is the queue keys first, then the stats key.

- [ ] **Step 1: Write the failing tests**

In `tests/scanning/test_ops_watch_dispatcher.py`, first add these imports: `import http.server`, `import json`, `import socket`, `import time`. Then:

1. Add a constant under `QUIET`:

```python
OK_BODY = {"window_minutes": 5, "from": "2026-12-16T14:55:00Z", "to": "2026-12-16T15:00:00Z",
           "started_at": "2026-12-16T09:00:00Z", "counts": {"delivered": 40},
           "p95_ms": 900, "p99_ms": 2100, "by_role": {}}
```

2. In the `watch` fixture, add `"stats": None, "stats_threads": []` to `state`. Before the `return state`, add:

```python
    def fetch(*args, **kwargs):
        state["stats_threads"].append(threading.current_thread() is threading.main_thread())
        return state["stats"] or owd.StatsReading(200, dict(OK_BODY))

    monkeypatch.setattr(owd, "fetch_stats", fetch)
```

(V276-22's tests keep passing: a healthy reading gives no verdict.)

3. Append:

```python
def _reading(status=200, **over):
    return owd.StatsReading(status, OK_BODY | over)


def test_stats_constants():
    assert owd.STATS_URL == "http://alert-dispatcher:8080/stats/delivery?minutes=5"
    assert (owd.SLOW_HOP_MS, owd.START_GRACE_S) == (5000, 120)


@pytest.mark.parametrize("reading, expected", [
    (owd.StatsReading(None, None), "unreachable"),
    (_reading(), None),
    (_reading(counts={"delivered": 3, "rejected": 1}), "rejected"),
    (_reading(p95_ms=5000), None),                                   # more than, not at
    (_reading(p95_ms=5001), "slow_hop"),
    (_reading(p95_ms=9000, counts={"rejected": 2}), "rejected"),     # rejected outranks latency
    (_reading(p95_ms=None, p99_ms=None, counts={}), None),           # an empty window is quiet
    (owd.StatsReading(200, None), "unreachable"),
    (owd.StatsReading(503, {"status": "unavailable",
                            "started_at": "2026-12-16T14:58:01+00:00"}), None),   # 119 s
    (owd.StatsReading(503, {"status": "unavailable",
                            "started_at": "2026-12-16T14:58:00+00:00"}), "unreachable"),
    (owd.StatsReading(503, None), "unreachable"),
    (owd.StatsReading(500, {}), "unreachable"),
    (owd.StatsReading(404, None), "unreachable"),
])
def test_stats_verdict(reading, expected):
    assert owd.stats_verdict(NOW, reading) == expected


def test_an_unreachable_endpoint_warns_once_per_15_minutes(watch):
    watch["stats"] = owd.StatsReading(None, None)
    assert _tick() == ["unreachable"]
    assert _tick(NOW + dt.timedelta(minutes=5)) == []
    assert _tick(NOW + dt.timedelta(minutes=15)) == ["unreachable"]
    assert watch["posted"][0].description.startswith(f"GET {owd.STATS_URL} answered nothing.")


def test_a_503_inside_the_start_grace_is_ignored(watch):
    watch["stats"] = owd.StatsReading(503, {"status": "unavailable",
                                            "started_at": "2026-12-16T14:59:00+00:00"})
    assert _tick() == []
    assert _tick(NOW + dt.timedelta(minutes=2)) == ["unreachable"]
    assert "answered 503." in watch["posted"][0].description


def test_rejected_and_slow_hop_warnings_carry_their_numbers(watch):
    watch["stats"] = _reading(counts={"rejected": 2})
    assert _tick() == ["rejected"]
    assert watch["posted"][-1].description.startswith(
        "2 envelope(s) rejected and dead-lettered in the last 5 min;")
    watch["stats"] = _reading(p95_ms=6400, p99_ms=9100)
    assert _tick(NOW + dt.timedelta(minutes=1)) == ["slow_hop"]
    assert watch["posted"][-1].description == (
        "Hand-off to Discord ack p95 6400 ms over the last 5 min (limit 5000 ms); p99 9100 ms.")


def test_queue_and_stats_keys_post_in_one_tick(watch):
    watch["status"], watch["health"] = _status(held=1), STALLED
    watch["stats"] = owd.StatsReading(None, None)
    assert _tick() == ["held", "unreachable"]


def test_stats_are_fetched_off_the_event_loop_and_only_in_java_mode(watch, monkeypatch):
    _tick()
    assert watch["stats_threads"] == [False]
    monkeypatch.setattr(config, "ALERT_DELIVERY", "shadow", raising=False)
    _tick(NOW + dt.timedelta(minutes=1))
    assert watch["stats_threads"] == [False]


class _Handler(http.server.BaseHTTPRequestHandler):
    routes = {}

    def do_GET(self):
        status, body, delay = self.routes[self.path]
        time.sleep(delay)
        self.send_response(status)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def test_fetch_stats_reads_200_503_and_a_non_json_body(server):
    _Handler.routes = {"/ok": (200, json.dumps(OK_BODY).encode(), 0),
                       "/busy": (503, b'{"status": "unavailable", "started_at": "x"}', 0),
                       "/html": (500, b"<html>oops</html>", 0)}
    assert owd.fetch_stats(f"{server}/ok") == owd.StatsReading(200, OK_BODY)
    assert owd.fetch_stats(f"{server}/busy") == owd.StatsReading(
        503, {"status": "unavailable", "started_at": "x"})
    assert owd.fetch_stats(f"{server}/html") == owd.StatsReading(500, None)


def test_fetch_stats_times_out_to_no_answer(server):
    _Handler.routes = {"/slow": (200, b"{}", 1.0)}
    assert owd.fetch_stats(f"{server}/slow", timeout_s=0.2) == owd.StatsReading(None, None)


def test_fetch_stats_on_a_closed_port_is_no_answer():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    assert owd.fetch_stats(f"http://127.0.0.1:{port}/stats", timeout_s=1.0) == owd.StatsReading(
        None, None)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_ops_watch_dispatcher.py`
Expected: FAIL. The `watch` fixture raises `AttributeError: ... has no attribute 'StatsReading'` (every tick test errors at setup), and the new tests fail on `owd.STATS_URL` / `owd.stats_verdict`.

- [ ] **Step 3: Implement the stats rule in `swingbot/commands/scanning/ops_watch_dispatcher.py`**

1. Imports: add `json`, `urllib.error`, `urllib.request`, `from typing import NamedTuple`.
2. Constants and `StatsReading` (Interfaces), placed under `OVERDUE_S`.
3. Functions, each under complexity 15:
   - `_json(raw: bytes) -> dict | None`, and `fetch_stats(url=STATS_URL, timeout_s=3.0) -> StatsReading` (the rule above).
   - `_in_start_grace(now, body) -> bool`: rule 2's test.
   - `stats_verdict(now, reading) -> str | None`: rules 1-6, with early returns. Read `counts = body.get("counts") or {}` and `p95 = body.get("p95_ms")`.
   - `_slow_embed(reading)`, `_rejected_embed(reading)`, `_unreachable_embed(reading)` with the exact copy above. `_STATS_EMBEDS = {"slow_hop": ..., "rejected": ..., "unreachable": ...}`.
4. Module docstring: add the sentence `V276-23: the dispatcher's GET /stats/delivery?minutes=5 -- a hop p95 over 5 s, any rejected envelope, or no answer warns; a 503 under 120 s after the dispatcher's start is ignored.`
5. In `dispatcher_watch_tick`, after the queue loop and before `return posted`:

```python
    reading = await asyncio.to_thread(fetch_stats)
    key = stats_verdict(now, reading)
    if key is not None and await _warn(key, _STATS_EMBEDS[key](reading), now):
        posted.append(key)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scanning/test_ops_watch_dispatcher.py`
Expected: PASS, `0 failed` (V276-22's tests included).

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS (no new `except Exception`; `BASELINE` unchanged).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (`dispatcher_watch_tick` stays under 15 with the added branch).

- [ ] **Step 5: Commit**

```bash
git add swingbot/commands/scanning/ops_watch_dispatcher.py tests/scanning/test_ops_watch_dispatcher.py
git commit -m "feat(v276): ops watch reads the dispatcher's delivery stats, 503 start grace"
```

