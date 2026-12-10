"""v260 B1: one UTC parse for the intraday market_data cache."""
import io
from pathlib import Path

import pandas as pd
import pytest

from swingbot.core.marketdata import tz_index
from swingbot.core.marketdata.adjustments import _as_datetime_index
from swingbot.core.marketdata.tz_index import (
    COARSE_INTERVALS, is_intraday, to_naive_utc, to_utc_index, utc_for_write,
)

MIXED_CSV = ("Datetime,Open,High,Low,Close,Volume\n"
             "2026-10-30 09:30:00-04:00,1,1,1,1,10\n"
             "2026-11-02 09:30:00-05:00,2,2,2,2,20\n")
UTC_EXPECTED = pd.DatetimeIndex(["2026-10-30 13:30", "2026-11-02 14:30"], tz="UTC", name="Datetime")


def _read(text: str) -> pd.DataFrame:
    return pd.read_csv(io.StringIO(text), index_col=0, parse_dates=True)


def test_mixed_offsets_from_read_csv_become_utc():
    raw = _read(MIXED_CSV)
    assert not isinstance(raw.index, pd.DatetimeIndex)        # the shape that used to raise
    assert to_utc_index(raw.index).equals(UTC_EXPECTED)
    assert to_utc_index(raw.index).name == "Datetime"


def test_offset_strings_and_a_single_offset_become_utc():
    strings = pd.Index(["2026-11-02 09:30:00-05:00", "2026-11-02 10:30:00-05:00"])
    assert list(to_utc_index(strings).strftime("%H:%M")) == ["14:30", "15:30"]
    single = pd.DatetimeIndex(["2026-11-02 09:30"]).tz_localize("America/New_York")
    assert str(to_utc_index(single).tz) == "UTC"
    assert to_utc_index(single)[0] == pd.Timestamp("2026-11-02 14:30", tz="UTC")


def test_naive_input_is_read_as_utc_and_utc_passes_through():
    naive = pd.DatetimeIndex(["2026-11-02 14:30"])
    assert to_utc_index(naive)[0] == pd.Timestamp("2026-11-02 14:30", tz="UTC")
    assert to_utc_index(UTC_EXPECTED).equals(UTC_EXPECTED)


def test_an_empty_index_stays_empty():
    out = to_utc_index(pd.DatetimeIndex([]))
    assert len(out) == 0 and str(out.tz) == "UTC"


def test_to_naive_utc_drops_the_zone_after_converting():
    out = to_naive_utc(_read(MIXED_CSV).index)
    assert out.tz is None
    assert list(out.strftime("%Y-%m-%d %H:%M")) == ["2026-10-30 13:30", "2026-11-02 14:30"]


@pytest.mark.parametrize("interval", ["hourly", "1h", "60m", "5min", "15m", "90min", "1min"])
def test_intraday_intervals(interval):
    assert is_intraday(interval)


@pytest.mark.parametrize("interval", ["daily", "1d", "weekly", "1wk", "monthly", "1mo", " Daily "])
def test_coarse_intervals(interval):
    assert not is_intraday(interval)


def test_coarse_set_is_the_contract():
    assert COARSE_INTERVALS == frozenset({"daily", "weekly", "monthly", "1d", "1wk", "1mo"})


def test_utc_for_write_converts_intraday_and_leaves_the_input_alone():
    ny = pd.DatetimeIndex(["2026-10-30 09:30", "2026-11-02 09:30"], name="Datetime").tz_localize("America/New_York")
    frame = pd.DataFrame({"Close": [1.0, 2.0]}, index=ny)
    out = utc_for_write(frame, "hourly")
    assert out is not frame
    assert out.index.equals(UTC_EXPECTED) and out.index.name == "Datetime"
    assert str(frame.index.tz) == "America/New_York"


def test_utc_for_write_never_touches_coarse_or_empty_frames():
    aware_daily = pd.DataFrame({"Close": [1.0]},
                               index=pd.DatetimeIndex(["2026-11-02"]).tz_localize("America/New_York"))
    assert utc_for_write(aware_daily, "daily") is aware_daily
    empty = pd.DataFrame()
    assert utc_for_write(empty, "hourly") is empty
    assert utc_for_write(None, "hourly") is None


def test_as_datetime_index_still_follows_an_aware_like():
    """Unchanged by v260: the merge input takes `like`'s zone when `like` is aware."""
    like = pd.DataFrame({"Close": [1.0]},
                        index=pd.DatetimeIndex(["2026-11-03 09:30"]).tz_localize("America/New_York"))
    out = _as_datetime_index(_read(MIXED_CSV), like)
    assert str(out.index.tz) == "America/New_York"
    assert out.index[0].strftime("%H:%M") == "09:30"


def test_the_helper_imports_no_swingbot_module():
    source = Path(tz_index.__file__).read_text(encoding="utf-8")
    assert "import swingbot" not in source and "from swingbot" not in source
