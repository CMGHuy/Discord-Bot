"""v263: the notify_queue `alert` kind -- its payload validator (V263-3) and the
two-phase stub/fill outbox with the PushEmbed round trip (V263-3b). No database."""
from datetime import datetime, timezone

import pytest

from swingbot.core.infra import lifecycle_events as le

NOW = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)


def _payload(**over):
    base = dict(plan_id="plan-abc", ticker="AAPL", occurred_at=NOW.isoformat(),
                analysed_at=1000.5, embed=None, simple_embed=None, chart_path=None)
    return {**base, **over}


def test_alert_is_appended_to_the_kinds():
    assert le.KINDS == ("trade_closed", "plan_transition", "market_shock", "bear_regime",
                        "intraday_trend", "alert")


def test_a_stub_and_a_filled_payload_are_valid():
    le.validate_payload("alert", _payload())
    le.validate_payload("alert", _payload(analysed_at=None, embed={"title": "x"},
                                          simple_embed={"title": "y"}, chart_path="/c/a.png"))
    le.validate_payload("alert", _payload(analysed_at=1000))


@pytest.mark.parametrize("over", [
    {"plan_id": ""}, {"plan_id": None}, {"ticker": ""}, {"ticker": 5},
    {"analysed_at": True}, {"analysed_at": "1000"}, {"analysed_at": float("nan")},
    {"analysed_at": float("inf")}, {"embed": "x"}, {"embed": []}, {"simple_embed": 3},
    {"chart_path": 7},
])
def test_a_malformed_alert_payload_is_rejected(over):
    with pytest.raises(ValueError, match="invalid_alert_payload"):
        le.validate_payload("alert", _payload(**over))


@pytest.mark.parametrize("stamp", ["2026-12-03T15:00:00", "not a time", None])
def test_an_alert_needs_an_aware_occurred_at(stamp):
    with pytest.raises(ValueError, match="invalid_transition_time"):
        le.validate_payload("alert", _payload(occurred_at=stamp))


def test_a_payload_missing_a_key_is_rejected():
    payload = _payload()
    del payload["plan_id"]
    with pytest.raises(ValueError, match="invalid_alert_payload"):
        le.validate_payload("alert", payload)


def test_a_whole_alert_event_validates_through_make_event():
    event = le.make_event(transition_id="plan-abc", kind="alert", target_channel_id="42",
                          occurred_at=NOW.isoformat(), payload=_payload())
    assert event["event_id"] == le._identity("plan-abc", "alert")
    assert event["blocked"] is False


def test_the_existing_kinds_still_validate_their_own_shapes():
    with pytest.raises(ValueError, match="incomplete_payload"):
        le.validate_payload("plan_transition", _payload())
