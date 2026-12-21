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
