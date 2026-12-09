"""v260 B1: hourly files spanning the 2026-11-01 DST change read as UTC."""
import warnings

import pandas as pd
import pytest

from swingbot.core.analytics.mfe_mae import _naive_index
from swingbot.core.marketdata import data_store
from swingbot.core.marketdata.data_store import _normalize_cached, load_from_disk, load_normalized
from swingbot.core.planning.session_expiry import _et_index

HEADER = "Datetime,Open,High,Low,Close,Volume\n"
DAYS = ("2026-10-30", "2026-11-02")          # Friday on -04:00, Monday on -05:00


def _ny_hours(day: str) -> pd.DatetimeIndex:
    return pd.date_range(f"{day} 09:30", periods=7, freq="h", tz="America/New_York")


def _write(base, interval: str, stamps: list[str], ticker: str = "AAPL") -> str:
    rows = "".join(f"{s},1,1,1,1,{i}\n" for i, s in enumerate(stamps))
    path = data_store.cache_path(ticker, interval, base_dir=str(base))
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(HEADER + rows)
    return path


def _mixed_hourly(base) -> str:
    stamps = [ts.isoformat(sep=" ") for day in DAYS for ts in _ny_hours(day)]
    return _write(base, "hourly", stamps)


@pytest.fixture(autouse=True)
def _fresh_memo():
    data_store.clear_normalized_frame_cache()
    yield
    data_store.clear_normalized_frame_cache()


def test_the_fixture_really_mixes_offsets(tmp_path):
    """Proof the fixture exercises the bug: a plain parse yields no DatetimeIndex."""
    raw = pd.read_csv(_mixed_hourly(tmp_path), index_col=0, parse_dates=True)
    assert not isinstance(raw.index, pd.DatetimeIndex)


def test_load_from_disk_reads_mixed_offsets_as_utc_without_warning(tmp_path):
    _mixed_hourly(tmp_path)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = load_from_disk("AAPL", "hourly", base_dir=str(tmp_path))
    assert isinstance(df.index, pd.DatetimeIndex) and str(df.index.tz) == "UTC"
    firsts = [df.index[df.index.normalize() == pd.Timestamp(d, tz="UTC")][0] for d in DAYS]
    assert [t.strftime("%H:%M") for t in firsts] == ["13:30", "14:30"]


def test_load_normalized_returns_naive_utc_for_a_mixed_file(tmp_path):
    _mixed_hourly(tmp_path)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = load_normalized("AAPL", "hourly", base_dir=str(tmp_path))
    assert df is not None and df.index.tz is None and len(df) == 14
    assert df.index[0] == pd.Timestamp("2026-10-30 13:30")
    assert df.index[7] == pd.Timestamp("2026-11-02 14:30")


def test_normalize_cached_parses_a_raw_mixed_frame(tmp_path):
    raw = pd.read_csv(_mixed_hourly(tmp_path), index_col=0, parse_dates=True)
    df = _normalize_cached(raw, "AAPL/hourly")
    assert df is not None and df.index.tz is None
    assert df.index[7] == pd.Timestamp("2026-11-02 14:30")


def test_normalize_cached_turns_a_single_offset_into_its_utc_instant():
    idx = _ny_hours("2026-11-02")
    raw = pd.DataFrame({c: 1.0 for c in ("Open", "High", "Low", "Close", "Volume")}, index=idx)
    assert _normalize_cached(raw, "AAPL/hourly").index[0] == pd.Timestamp("2026-11-02 14:30")


def test_normalize_cached_still_drops_an_unparseable_index():
    raw = pd.DataFrame({c: [1.0] for c in ("Open", "High", "Low", "Close", "Volume")},
                       index=pd.Index(["not a date"]))
    assert _normalize_cached(raw, "BAD/hourly") is None


def test_an_already_utc_file_reads_unchanged(tmp_path):
    stamps = [ts.tz_convert("UTC").isoformat(sep=" ") for ts in _ny_hours("2026-11-02")]
    path = _write(tmp_path, "hourly", stamps)
    plain = pd.read_csv(path, index_col=0, parse_dates=True)
    assert load_from_disk("AAPL", "hourly", base_dir=str(tmp_path)).equals(plain)


def test_a_naive_hourly_file_stays_naive(tmp_path):
    _write(tmp_path, "hourly", ["2026-11-02 14:30:00", "2026-11-02 15:30:00"])
    assert load_from_disk("AAPL", "hourly", base_dir=str(tmp_path)).index.tz is None


@pytest.mark.parametrize("stamps", [["2026-10-30", "2026-11-02"],
                                    ["2026-10-30 00:00:00-04:00", "2026-11-02 00:00:00-05:00"]])
def test_daily_files_are_returned_exactly_as_read_csv_gives_them(tmp_path, stamps):
    path = _write(tmp_path, "daily", stamps)
    plain = pd.read_csv(path, index_col=0, parse_dates=True)
    out = load_from_disk("AAPL", "daily", base_dir=str(tmp_path))
    assert out.equals(plain) and out.index.equals(plain.index)


def test_session_expiry_maps_the_0930_bar_to_0930_et_on_both_sides(tmp_path):
    _mixed_hourly(tmp_path)
    et = _et_index(load_from_disk("AAPL", "hourly", base_dir=str(tmp_path)))
    for day in DAYS:
        on_day = et[et.strftime("%Y-%m-%d") == day]
        assert on_day[0].strftime("%H:%M") == "09:30"
        assert on_day[-1].strftime("%H:%M") == "15:30"


def test_mfe_mae_reads_the_raw_frame_as_naive_utc(tmp_path):
    _mixed_hourly(tmp_path)
    idx = _naive_index(load_from_disk("AAPL", "hourly", base_dir=str(tmp_path)))
    assert idx.tz is None
    assert idx[0] == pd.Timestamp("2026-10-30 13:30") and idx[7] == pd.Timestamp("2026-11-02 14:30")
