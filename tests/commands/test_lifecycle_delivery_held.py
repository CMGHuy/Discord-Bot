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
