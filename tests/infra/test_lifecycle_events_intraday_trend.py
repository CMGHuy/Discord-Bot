"""v259: the intraday_trend kind of the v197 notify queue -- validation only."""
import pytest

from swingbot.core.infra import lifecycle_events
from swingbot.core.infra.lifecycle_events import make_event, validate_event

AT = "2026-12-01T16:16:00+00:00"
FLIP = "2026-12-01T16:15:00+00:00"


def payload(**over):
    return dict(occurred_at=AT, session_date="2026-12-01", flipped_at=FLIP,
                from_state="NEUTRAL", to_state="DOWN", mode="shadow", count=1, choppy=False,
                spy_close=650.5) | over


def event(target="7", **over):
    return make_event(transition_id=f"intraday_trend:2026-12-01:{FLIP}", kind="intraday_trend",
                      target_channel_id=target, occurred_at=AT, payload=payload(**over))


def test_kinds_gain_intraday_trend_after_bear_regime():
    assert lifecycle_events.KINDS[4] == "intraday_trend"
    assert lifecycle_events.INTRADAY_STATES == ("UP", "DOWN", "NEUTRAL")
    assert lifecycle_events.INTRADAY_MODES == ("shadow", "on")


def test_flip_and_choppy_events_pass():
    validate_event(event())
    validate_event(event(from_state="DOWN", to_state="UP", mode="on", count=3))
    validate_event(event(count=4, choppy=True, spy_close=651))


def test_a_blank_channel_is_stored_blocked_never_rerouted():
    built = event(target=None)
    assert built["target_channel_id"] is None
    assert built["blocked"] is True and built["last_error"] == "destination_unresolved"


@pytest.mark.parametrize("over", [
    {"from_state": "UNKNOWN"}, {"to_state": "OFF_HOURS"}, {"to_state": "NEUTRAL"},
    {"mode": "off"}, {"mode": None}, {"count": 0}, {"count": True}, {"count": "2"},
    {"choppy": "no"}, {"choppy": None}, {"spy_close": None}, {"spy_close": float("nan")},
    {"spy_close": True}, {"occurred_at": "2026-12-01T16:16:00"},
    {"flipped_at": "2026-12-01T11:15:00"}, {"flipped_at": None}, {"session_date": "12/01/2026"},
])
def test_a_malformed_payload_is_refused(over):
    with pytest.raises(ValueError):
        event(**over)


def test_the_regime_kind_still_validates_its_own_payload():
    with pytest.raises(ValueError, match="invalid_regime_notice_kind"):
        make_event(transition_id="t", kind="bear_regime", target_channel_id="7",
                   occurred_at=AT, payload=payload())
