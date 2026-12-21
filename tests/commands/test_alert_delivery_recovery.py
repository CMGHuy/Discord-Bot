"""v273 controller decision: a simple-first row whose own plan already has a 'posted'
row lost the marks of a simple post that landed (one that outlived the drain's
timeout). It is never HELD, never posts a second simple alert, and posts its full
alert once the full part landed.

No pytest-asyncio in this repo -- coroutines run with asyncio.run()."""
import asyncio
import logging

import pytest

from swingbot.commands.scanning import alert_delivery, alerts
from swingbot.commands.scanning import lifecycle_delivery as delivery
from swingbot.core.scanning import alert_outbox as ob
from tests.commands.test_alert_delivery import (  # noqa: F401 -- quiet, sender are fixtures
    AT, Bot, Chan, _event, _run, quiet, sender,
)
from tests.commands.test_alert_delivery_full_phase import full  # noqa: F401 -- fixture
from tests.commands.test_alert_delivery_retry import Slow, live  # noqa: F401 -- fixture
from tests.commands.test_alert_delivery_simple_first import _simple_row
from tests.commands.test_lifecycle_delivery import Repo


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
    assert recovering["recorded"] == ["posted"]       # the full post records no cooldown row
    assert recovering["row_marks"] == [{alert_delivery.FULL_MESSAGE_ID: "101"}]   # but its mark


def _stored(event, state):
    """The row as the next claim reads it: every payload mark the sender wrote."""
    for marks in state["row_marks"]:
        event["payload"].update(marks)
    return event


def _past_simple():
    """A row past its simple post, its full part landed."""
    event = _landed_row()
    event["payload"].update({alert_delivery.SIMPLE_DONE_AT: 1010.0,
                             alert_delivery.MIRROR_POSTED: True})
    return event


async def _settle():
    for _ in range(200):                              # the shielded send ends on its own
        if not alert_delivery._IN_FLIGHT:
            return
        await asyncio.sleep(0.01)


def test_a_full_post_that_outlived_the_timeout_is_acknowledged_with_its_stored_id(recovering):
    dest = Slow()

    async def scenario():
        dest.release = asyncio.Event()
        with pytest.raises(asyncio.TimeoutError):     # the drain gave up; the post runs on
            await asyncio.wait_for(alert_delivery.send_alert_event(Bot(dest), _past_simple()), 0.05)
        dest.release.set()
        await _settle()
        # the drain rescheduled the row before the post landed: claimed again
        return await asyncio.wait_for(
            alert_delivery.send_alert_event(Bot(dest), _stored(_past_simple(), recovering)), 1)

    assert asyncio.run(scenario()) == "101"
    assert len(dest.sent) == 1                        # never a second full post
    assert recovering["row_marks"] == [{alert_delivery.FULL_MESSAGE_ID: "101"}]


def test_a_landed_two_phase_post_whose_ack_was_lost_never_posts_again(recovering):
    dest = Chan()
    assert _run(alert_delivery.send_alert_event(Bot(dest), _landed_row())) == "101"
    assert [list(m) for m in recovering["row_marks"]] == [
        [alert_delivery.TWO_PHASE_AT], [alert_delivery.FULL_MESSAGE_ID]]   # before, after
    again = _stored(_landed_row(), recovering)        # the ack was lost: claimed again
    assert _run(alert_delivery.send_alert_event(Bot(dest), again)) == "101"
    assert len(dest.sent) == 1 and len(recovering["simple"].sent) == 1


def test_a_landed_two_phase_post_whose_id_mark_was_lost_is_held(recovering):
    dest = Chan()
    _run(alert_delivery.send_alert_event(Bot(dest), _landed_row()))
    recovering["row_marks"] = recovering["row_marks"][:1]   # only the pre-send mark stored
    again = _stored(_landed_row(), recovering)
    assert _run(alert_delivery.send_alert_event(Bot(dest), again)) == alert_delivery.HELD
    assert len(dest.sent) == 1 and len(recovering["simple"].sent) == 1


def test_a_two_phase_post_that_failed_after_its_pre_send_mark_retries(recovering):
    dest = Chan(fail=True)
    with pytest.raises(RuntimeError):
        _run(alert_delivery.send_alert_event(Bot(dest), _landed_row()))
    dest.fail = False                                 # no 'posted' row: the retry posts
    again = _stored(_landed_row(), recovering)
    assert _run(alert_delivery.send_alert_event(Bot(dest), again)) == "101"
    assert len(dest.sent) == 1


def test_a_failed_pre_send_mark_posts_nothing(recovering, monkeypatch):
    def broken(event_id, updates):
        raise RuntimeError("db down")
    monkeypatch.setattr(alert_delivery, "_mark_row", broken)
    dest = Chan()
    with pytest.raises(RuntimeError, match="db down"):
        _run(alert_delivery.send_alert_event(Bot(dest), _landed_row()))
    assert dest.sent == [] and recovering["recorded"] == []


def test_a_lost_id_mark_still_returns_the_landed_post(full, monkeypatch, caplog):
    def broken(event_id, updates):
        raise RuntimeError("db down")
    monkeypatch.setattr(alert_delivery, "_mark_row", broken)
    with caplog.at_level(logging.WARNING, logger=alert_delivery.log.name):
        assert _run(alert_delivery.send_alert_event(Bot(Chan()), _past_simple())) == "777"
    assert any("E1" in r.getMessage() and "not recorded" in r.getMessage()
               for r in caplog.records)


def test_a_full_post_whose_acknowledge_failed_is_acknowledged_again_unposted(full):
    repo = Repo([_past_simple()])
    repo.ack_result = RuntimeError("db down")
    asyncio.run(delivery.deliver_lifecycle_tick(Bot(Chan()), repo=repo, now=lambda: AT))
    assert len(full["calls"]) == 1 and full["row_marks"] == [{alert_delivery.FULL_MESSAGE_ID: "777"}]
    repo.ack_result = True
    repo.events.append(_stored(_past_simple(), full))     # the row is claimed again
    asyncio.run(delivery.deliver_lifecycle_tick(Bot(Chan()), repo=repo, now=lambda: AT))
    assert len(full["calls"]) == 1                    # never a second full post
    assert [ack[2] for ack in repo.acks] == ["777", "777"]


def test_a_stored_id_is_acknowledged_even_once_the_plan_ended(full):
    full["plan"].status = "CANCELLED"
    event = _past_simple()
    event["payload"][alert_delivery.FULL_MESSAGE_ID] = "555"
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), event)) == "555"
    assert full["calls"] == []


def test_a_v263_row_writes_no_marks(full):
    full["posts"].posted.clear()
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), _event())) == "777"
    assert full["row_marks"] == []
