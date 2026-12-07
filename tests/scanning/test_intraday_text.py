"""v259: the intraday trend's words -- notice lines, alert lines (spec § 3, verbatim)."""
import pytest

from swingbot.core.presentation import intraday_text as words

UNCHANGED = "Alerts already sent and your resting orders are unchanged."
REISSUE = "Held setups may be re-issued at new prices if they still qualify."


def _payload(to_state="DOWN", flipped_at="2026-12-01T16:15:00+00:00", mode="on", count=1,
             choppy=False):
    return {"to_state": to_state, "flipped_at": flipped_at, "mode": mode, "count": count,
            "choppy": choppy, "from_state": "NEUTRAL"}


@pytest.mark.parametrize("iso, clock", [
    ("2026-12-01T16:15:00+00:00", "11:15 ET"),      # aware UTC, winter (UTC-5)
    ("2026-07-01T14:30:00+00:00", "10:30 ET"),      # aware UTC, summer (UTC-4)
    ("2026-12-01T10:45:00", "10:45 ET"),            # naive = New York already
])
def test_et_clock(iso, clock):
    assert words.et_clock(iso) == clock


def test_the_three_notices_word_for_word():
    assert words.notice_line(_payload()) == (
        f"Market turned DOWN 11:15 ET — new long alerts on hold. {UNCHANGED}")
    assert words.notice_line(_payload("UP", "2026-12-01T19:30:00+00:00")) == (
        f"Market turned UP 14:30 ET — new short alerts on hold. {UNCHANGED}")
    assert words.notice_line(_payload("NEUTRAL", "2026-12-01T20:00:00+00:00")) == (
        f"Market NEUTRAL 15:00 ET — no hold. {REISSUE}")


def test_shadow_says_would_hold_and_would_not_hold():
    assert words.notice_line(_payload(mode="shadow")) == (
        f"Market turned DOWN 11:15 ET — new long alerts would hold. {UNCHANGED}")
    assert words.notice_line(_payload("UP", "2026-12-01T19:30:00+00:00", mode="shadow")) == (
        f"Market turned UP 14:30 ET — new short alerts would hold. {UNCHANGED}")
    assert words.notice_line(_payload("NEUTRAL", "2026-12-01T20:00:00+00:00", mode="shadow")) == (
        f"Market NEUTRAL 15:00 ET — would not hold. {REISSUE}")


def test_the_choppy_line_wins_over_the_flip_line():
    assert words.notice_line(_payload(count=4, choppy=True)) == (
        "Choppy session: 4 flips so far — details on the site")


@pytest.mark.parametrize("stamp, line", [
    ({"state": "UP", "since": "2026-12-01T10:45:00"}, "Intraday market: Up since 10:45 ET"),
    ({"state": "DOWN", "since": "2026-12-01T11:15:00"}, "Intraday market: Down since 11:15 ET"),
    ({"state": "NEUTRAL", "since": None}, "Intraday market: Neutral"),
    ({"state": "UNKNOWN", "since": None}, "Intraday market: No data"),
    ({"state": "OFF_HOURS", "since": None}, "Intraday market: Off hours"),
    ({"state": "bogus"}, None), ({}, None), (None, None), ("UP", None),
])
def test_alert_line(stamp, line):
    assert words.alert_line(stamp) == line


HELD = {"state": "NEUTRAL", "since": "2026-12-01T14:30:00", "would_hold": False,
        "first_held_at": "2026-12-01T16:20:00+00:00", "first_entry": 142.1, "first_stop": 139.5,
        "released_at": "2026-12-01T19:35:00+00:00"}


def test_held_line_names_the_span_the_trend_and_the_first_entry():
    assert words.held_line(HELD, direction="bullish") == (
        "held back 11:20–14:35 while the market trend was down · first qualified at 142.10"
        " · expiry counts from now")
    assert "while the market trend was up" in words.held_line(HELD, direction="bearish")
    assert "while the market trend was against it" in words.held_line(HELD)


def test_held_line_without_a_release_time_or_an_entry():
    stamp = {**HELD, "released_at": None, "first_entry": None}
    assert words.held_line(stamp, direction="bullish") == (
        "held back 11:20 while the market trend was down · expiry counts from now")


@pytest.mark.parametrize("stamp", [None, {}, {"state": "UP", "since": None},
                                   {"first_held_at": None}, "first_held_at"])
def test_no_held_line_without_a_prior_hold(stamp):
    assert words.held_line(stamp, direction="bullish") is None


def test_labels_cover_every_reader_state():
    assert words.LABELS == {"UP": "Up", "DOWN": "Down", "NEUTRAL": "Neutral",
                            "UNKNOWN": "No data", "OFF_HOURS": "Off hours"}
