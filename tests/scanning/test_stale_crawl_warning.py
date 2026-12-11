"""v271 § 0: the delta crawl's stale warning reads the shared helper (tz-safe, non-US tolerance)."""
import datetime as dt
import logging

import pandas as pd

from swingbot.core.scanning import fetch

TUE_AFTER_MLK = dt.date(2026, 1, 20)


def _frame(*stamps, tz=None):
    index = pd.DatetimeIndex([pd.Timestamp(s) for s in stamps])
    if tz:
        index = index.tz_localize(tz)
    return pd.DataFrame({"Close": [1.0] * len(index)}, index=index)


def _warnings(caplog):
    return [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]


def test_a_us_frame_one_session_behind_is_warned(caplog):
    with caplog.at_level(logging.WARNING, logger=fetch.log.name):
        fetch._warn_if_stale("AAPL", _frame("2026-01-15"), TUE_AFTER_MLK)
    assert any("AAPL" in m and "2026-01-15" in m and "2026-01-16" in m for m in _warnings(caplog))


def test_a_non_us_frame_within_three_sessions_is_not_warned(caplog):
    with caplog.at_level(logging.WARNING, logger=fetch.log.name):
        fetch._warn_if_stale("SAP.DE", _frame("2026-01-13"), TUE_AFTER_MLK)
    assert _warnings(caplog) == []


def test_a_utc_stamped_bar_is_read_as_its_new_york_date(caplog):
    # 21:00 UTC on the 16th is 16:00 ET on the 16th: fresh (the old .date() path agreed;
    # 00:00 UTC on the 16th is the 15th in New York: stale, which .date() missed).
    with caplog.at_level(logging.WARNING, logger=fetch.log.name):
        fetch._warn_if_stale("AAPL", _frame("2026-01-16 21:00", tz="UTC"), TUE_AFTER_MLK)
        assert _warnings(caplog) == []
        fetch._warn_if_stale("AAPL", _frame("2026-01-16 00:00", tz="UTC"), TUE_AFTER_MLK)
    assert len(_warnings(caplog)) == 1


def test_a_cold_fetched_frame_is_never_warned(caplog):
    frame = _frame("2026-01-12")
    frame.attrs["source"] = "alpaca"
    with caplog.at_level(logging.WARNING, logger=fetch.log.name):
        fetch._warn_if_stale("AAPL", frame, TUE_AFTER_MLK)
    assert _warnings(caplog) == []
