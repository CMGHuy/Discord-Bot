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
