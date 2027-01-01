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


def test_a_delivered_unfilled_stub_publishes_and_releases_its_key(on):
    stub = {**_alert(embed=False), "delivered_at": NOW.isoformat()}
    same_plan = _with_plan(ROWS["plan_transition"](), "P-1")
    repo, publisher = Repo(stub, same_plan), Publisher()
    assert _tick(repo, publisher) == 2
    assert [sent["doc"]["type"] for sent in publisher.sent] == ["PlanCreated", "PlanEnded"]
    assert [event_id for event_id, _ in repo.marked] == [stub["event_id"], same_plan["event_id"]]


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


def test_a_fact_with_a_nan_is_skipped_and_never_blocks_the_queue(on, monkeypatch, caplog):
    bad, later = ROWS["plan_transition"](), ROWS["market_shock"]()
    build = pub.plan_events.to_plan_event

    def to_plan_event(row, plan):
        doc = build(row, plan)
        return {**doc, "nan": float("nan")} if row is bad else doc

    monkeypatch.setattr(pub.plan_events, "to_plan_event", to_plan_event)
    repo, publisher = Repo(bad, later), Publisher()
    assert _tick(repo, publisher) == 1
    assert [event_id for event_id, _ in repo.marked] == [bad["event_id"], later["event_id"]]
    assert f"plan_event skipped event={bad['event_id']}" in caplog.text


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
