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
