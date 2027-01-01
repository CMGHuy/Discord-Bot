"""v276: prepare_alert_event -- the alert gates, then the phase's posts, without a
send. Prepare + send_post + after must replay V276-8's golden for every v273 phase.
No pytest-asyncio in this repo -- coroutines run with asyncio.run()."""
import asyncio
import types

import pytest

from swingbot.commands.scanning import alert_delivery as ad
from swingbot.commands.scanning import prepared_posts as pp
from swingbot.core.planning.plan_types import PlanStatus
from swingbot.core.scanning.alert_outbox import FULL_PENDING
from swingbot.core.scanning.lifecycle_notifications import BlockedDelivery
from tests.commands import delivery_capture as cap
from tests.commands.test_alert_delivery import _plan


def _run(coro):
    return asyncio.run(coro)


def _setup(case, monkeypatch):
    trace, ids = cap._Trace(), iter(range(900001, 900100))
    main = cap.CaptureChannel("main", cap.MAIN_ID, trace, ids)
    simple = (None if case == "two_phase_no_simple_channel"
              else cap.CaptureChannel("simple", 9, trace, ids))
    bot = cap.CaptureBot({cap.MAIN_ID: main}, trace)
    cap._patch(monkeypatch, case, trace, bot, simple)
    return trace, bot


async def _send_all(prepared):
    for post in prepared.posts:
        sent = await pp.send_post(post)
        if post.after is not None:
            await post.after(sent.ref, sent.acked_at)


def test_the_phase_map():
    assert ad.ENVELOPE_PHASE == {"two_phase": "single", "simple": "simple",
                                 "full_after_simple": "full"}
    assert ad.envelope_phase({}) == "single"
    assert ad.envelope_phase({FULL_PENDING: True}) == "simple"
    assert ad.envelope_phase({FULL_PENDING: False, ad.SIMPLE_DONE_AT: 1.0}) == "full"


@pytest.mark.parametrize("case", cap.ALERT_CASES)
def test_prepare_send_and_after_replay_the_golden(case, monkeypatch):
    trace, bot = _setup(case, monkeypatch)
    prepared = _run(ad.prepare_alert_event(bot, cap._row(case)))
    assert isinstance(prepared, pp.Prepared) and trace == []   # nothing sent, no hook ran
    _run(_send_all(prepared))
    expected = [entry for entry in cap.golden()[case]
                if entry[1] not in ("mark_mirror", "mark_row")   # the python send's own row marks
                and not entry[1].startswith("repo.")]
    assert trace == expected


@pytest.mark.parametrize("case, phase, roles, silent", [
    ("two_phase", "single", ["mirror", "full"], [False, True]),
    ("two_phase_mirror_landed", "single", ["full"], [True]),
    ("two_phase_no_simple_channel", "single", ["full"], [True]),   # the trades channel
    ("simple", "simple", ["mirror"], [False]),
    ("full_after_simple", "full", ["full"], [True]),
])
def test_each_phase_prepares_its_posts(case, phase, roles, silent, monkeypatch):
    _trace, bot = _setup(case, monkeypatch)
    row = cap._row(case)
    prepared = _run(ad.prepare_alert_event(bot, row))
    assert (prepared.phase, ad.envelope_phase(row["payload"])) == (phase, phase)
    assert [post.role for post in prepared.posts] == roles
    assert [pp.is_silent(post) for post in prepared.posts] == silent
    assert prepared.plan.plan_id == cap.PLAN_ID and prepared.event is row
    assert all(post.already_posted_message_id is None for post in prepared.posts)


def test_a_mirror_id_from_a_partial_result_is_echoed(monkeypatch):
    _trace, bot = _setup("two_phase", monkeypatch)
    row = cap._row("two_phase")
    row["payload"][ad.MIRROR_POSTED] = "123456789012345678"
    mirror, full = _run(ad.prepare_alert_event(bot, row)).posts
    assert (mirror.role, mirror.already_posted_message_id) == ("mirror", "123456789012345678")
    assert pp.is_silent(full)


def test_the_simple_phase_never_resolves_the_target_channel(monkeypatch):
    _trace, bot = _setup("simple", monkeypatch)
    row = cap._row("simple")
    row["target_channel_id"] = "not-a-channel"
    assert [post.role for post in _run(ad.prepare_alert_event(bot, row)).posts] == ["mirror"]


def test_already_posted_is_held_and_records_nothing(monkeypatch):
    trace, bot = _setup("two_phase", monkeypatch)
    monkeypatch.setattr(ad.cooldown, "already_posted", lambda plan: True)
    assert _run(ad.prepare_alert_event(bot, cap._row("two_phase"))) == ad.HELD
    assert trace == []


def test_a_cooldown_hold_records_suppressed(monkeypatch):
    trace, bot = _setup("two_phase", monkeypatch)
    monkeypatch.setattr(ad.cooldown, "suppressed", lambda plan: True)
    assert _run(ad.prepare_alert_event(bot, cap._row("two_phase"))) == ad.HELD
    assert [entry[1] for entry in trace] == ["cooldown.record"]


@pytest.mark.parametrize("case", ["two_phase", "full_after_simple"])
def test_an_ended_plan_is_stale(case, monkeypatch):
    trace, bot = _setup(case, monkeypatch)
    ended = types.SimpleNamespace(**vars(_plan("AAPL")), status=PlanStatus.CLOSED)
    monkeypatch.setattr(ad, "_load_plan", lambda plan_id: ended)
    assert _run(ad.prepare_alert_event(bot, cap._row(case))) == ad.STALE
    assert trace == []


def test_a_missing_plan_is_blocked_and_one_in_flight_backs_off(monkeypatch):
    _trace, bot = _setup("two_phase", monkeypatch)
    ad._IN_FLIGHT.add(cap.PLAN_ID)
    try:
        with pytest.raises(RuntimeError, match="alert_in_flight"):
            _run(ad.prepare_alert_event(bot, cap._row("two_phase")))
    finally:
        ad._IN_FLIGHT.discard(cap.PLAN_ID)
    monkeypatch.setattr(ad, "_load_plan", lambda plan_id: None)
    with pytest.raises(BlockedDelivery, match="malformed_payload"):
        _run(ad.prepare_alert_event(bot, cap._row("two_phase")))


def test_a_simple_phase_with_nothing_to_post_reholds_as_today(monkeypatch):
    trace, bot = _setup("two_phase_no_simple_channel", monkeypatch)   # no simple channel
    monkeypatch.setattr(ad.time, "time", lambda: 5000.0)
    row = cap._row("simple")
    assert _run(ad.prepare_alert_event(bot, row)) == ad.REHOLD
    assert row[ad.REHOLD_UPDATES] == {ad.SIMPLE_DONE_AT: 5000.0}
    assert [entry[1] for entry in trace] == ["cooldown.record"]
    assert _run(ad.prepare_alert_event(bot, cap._row("simple"), gates=False)).posts == []


def test_a_recovered_simple_post_reholds_while_the_full_part_is_pending(monkeypatch):
    trace, bot = _setup("simple", monkeypatch)
    monkeypatch.setattr(ad.cooldown, "already_posted", lambda plan: True)
    row = cap._row("simple")
    assert _run(ad.prepare_alert_event(bot, row)) == ad.REHOLD
    assert set(row[ad.REHOLD_UPDATES]) == {ad.SIMPLE_DONE_AT, ad.MIRROR_POSTED}
    assert trace == []


def test_a_recovered_simple_post_prepares_the_landed_full_part(monkeypatch):
    _trace, bot = _setup("two_phase", monkeypatch)
    monkeypatch.setattr(ad.cooldown, "already_posted", lambda plan: True)
    row = cap._row("two_phase")
    row["payload"][FULL_PENDING] = False
    prepared = _run(ad.prepare_alert_event(bot, row))
    assert (prepared.phase, [post.role for post in prepared.posts]) == ("full", ["full"])
    assert pp.is_silent(prepared.posts[0])
    assert ad.SIMPLE_DONE_AT in prepared.event["payload"]
    assert ad.SIMPLE_DONE_AT not in row["payload"]            # the stored row is not touched


def test_the_result_path_rebuilds_past_every_gate(monkeypatch):
    trace, bot = _setup("two_phase", monkeypatch)
    monkeypatch.setattr(ad.cooldown, "already_posted", lambda plan: True)
    monkeypatch.setattr(ad.cooldown, "suppressed", lambda plan: pytest.fail("suppressed read"))
    ad._IN_FLIGHT.add(cap.PLAN_ID)
    try:
        prepared = _run(ad.prepare_alert_event(bot, cap._row("two_phase"), gates=False))
    finally:
        ad._IN_FLIGHT.discard(cap.PLAN_ID)
    assert [post.role for post in prepared.posts] == ["mirror", "full"]
    assert trace == []


@pytest.mark.parametrize("gates, noted", [(True, 1), (False, 0)])
def test_the_full_phase_logs_its_note_only_when_gated(gates, noted, monkeypatch):
    _trace, bot = _setup("full_after_simple", monkeypatch)
    seen = []
    monkeypatch.setattr(ad, "_note_full", lambda plan, stages: seen.append(stages))
    _run(ad.prepare_alert_event(bot, cap._row("full_after_simple"), gates=gates))
    assert len(seen) == noted


def test_a_landed_full_alert_returns_its_id_even_for_an_ended_plan(monkeypatch):
    trace, bot = _setup("full_after_simple", monkeypatch)
    ended = types.SimpleNamespace(**vars(_plan("AAPL")), status=PlanStatus.CLOSED)
    monkeypatch.setattr(ad, "_load_plan", lambda plan_id: ended)
    row = cap._row("full_after_simple")
    row["payload"][ad.FULL_MESSAGE_ID] = "555"
    assert _run(ad.prepare_alert_event(bot, row)) == "555"
    assert trace == []


@pytest.mark.parametrize("marks, outcome", [
    ({"full_message_id": "555", "two_phase_at": 1.0}, "555"),   # the stored id wins
    ({"two_phase_at": 1.0}, ad.HELD),
])
@pytest.mark.parametrize("pending", [True, False])
def test_a_landed_two_phase_post_is_never_prepared_again(marks, outcome, pending, monkeypatch):
    trace, bot = _setup("two_phase_filled", monkeypatch)
    monkeypatch.setattr(ad.cooldown, "already_posted", lambda plan: True)
    row = cap._row("two_phase_filled")
    row["payload"].update({FULL_PENDING: pending, **marks})
    assert _run(ad.prepare_alert_event(bot, row)) == outcome
    assert ad.REHOLD_UPDATES not in row
    assert trace == []


def test_the_simple_event_measures_to_the_ack_not_to_the_hook(monkeypatch):
    _trace, bot = _setup("simple", monkeypatch)
    seen = {}
    monkeypatch.setattr(ad.alerts.events, "emit", lambda name, **fields: seen.update({name: fields}))
    row = cap._row("simple")
    row["payload"]["analysed_at"] = 1000.0
    post, = _run(ad.prepare_alert_event(bot, row)).posts
    _run(post.after(pp.MessageRef(9, 900001), 1002.5))   # the hook runs years after the ack
    assert seen["alert.simple_posted"]["simple_signal_to_post_s"] == 2.5
    assert seen["alert.simple_posted"]["clamped"] is False


@pytest.mark.parametrize("case", ["simple", "two_phase"])
def test_a_rebuilt_posts_hooks_leave_the_cooldown_to_the_result_consumer(case, monkeypatch):
    trace, bot = _setup(case, monkeypatch)
    prepared = _run(ad.prepare_alert_event(bot, cap._row(case), gates=False))
    for post in prepared.posts:
        _run(post.after(pp.MessageRef(9, 900001), 1002.5))
    assert "record_feed_post" in [entry[1] for entry in trace]
    assert "cooldown.record" not in [entry[1] for entry in trace]


def test_the_result_path_can_name_the_phase_that_was_published(monkeypatch):
    _trace, bot = _setup("two_phase_filled", monkeypatch)
    row = cap._row("two_phase_filled")
    prepared = _run(ad.prepare_alert_event(bot, row, gates=False, phase="simple"))
    assert (prepared.phase, [post.role for post in prepared.posts]) == ("simple", ["mirror"])
