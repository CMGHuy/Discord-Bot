"""v260 B1: intraday writes store UTC; one _align_tz; daily files unchanged."""
import csv

import pandas as pd
import pytest

from swingbot.core.marketdata import data_refresh, data_store
from swingbot.core.marketdata.data_store import (
    _align_tz, _fetch_merge_intraday, atomic_write_csv, cache_path, load_from_disk,
    save_to_disk, update_cache,
)

COLS = ("Open", "High", "Low", "Close", "Volume")


def _frame(index: pd.DatetimeIndex) -> pd.DataFrame:
    index = index.rename("Datetime")
    return pd.DataFrame({c: [1.0] * len(index) for c in COLS}, index=index)


def _ny(day: str) -> pd.DatetimeIndex:
    return pd.date_range(f"{day} 09:30", periods=7, freq="h", tz="America/New_York")


def _stamps(path: str) -> list[str]:
    with open(path, newline="", encoding="utf-8") as fh:
        return [row[0] for row in list(csv.reader(fh))[1:]]


def _naive_utc_existing(base) -> pd.DataFrame:
    """An Alpaca-era file: naive stamps that are UTC (13:30 == 09:30 EDT)."""
    existing = _frame(_ny("2026-10-30").tz_convert("UTC").tz_localize(None))
    atomic_write_csv(existing, cache_path("AAPL", "hourly", base_dir=str(base)))
    return load_from_disk("AAPL", "hourly", base_dir=str(base))


def _fresh_ny() -> pd.DataFrame:
    """yfinance-style: New York offsets, overlapping the Friday, plus Monday."""
    return _frame(_ny("2026-10-30").append(_ny("2026-11-02")))


@pytest.fixture(autouse=True)
def _fresh_memo():
    data_store.clear_normalized_frame_cache()
    yield
    data_store.clear_normalized_frame_cache()


def test_align_tz_leaves_two_naive_frames_alone():
    a, b = _frame(pd.DatetimeIndex(["2026-11-02"])), _frame(pd.DatetimeIndex(["2026-11-03"]))
    out_a, out_b = _align_tz(a, b)
    assert out_a is a and out_b is b


def test_align_tz_converts_both_sides_to_utc():
    naive = _frame(pd.DatetimeIndex(["2026-11-02 14:30"]))
    ny = _frame(_ny("2026-11-02")[:1])
    a, b = _align_tz(naive, ny)
    assert str(a.index.tz) == "UTC" and str(b.index.tz) == "UTC"
    assert a.index[0] == b.index[0] == pd.Timestamp("2026-11-02 14:30", tz="UTC")
    assert naive.index.tz is None                       # inputs untouched


def test_there_is_one_align_tz():
    assert data_refresh._align_tz is data_store._align_tz


def test_update_cache_merges_naive_utc_and_new_york_one_row_per_instant(tmp_path):
    _naive_utc_existing(tmp_path)
    update_cache(["AAPL"], "hourly", base_dir=str(tmp_path), fetch_fn=lambda s, start: _fresh_ny())
    stamps = _stamps(cache_path("AAPL", "hourly", base_dir=str(tmp_path)))
    assert len(stamps) == 14 and len(set(stamps)) == 14
    assert all(s.endswith("+00:00") for s in stamps)
    assert stamps[0] == "2026-10-30 13:30:00+00:00" and stamps[7] == "2026-11-02 14:30:00+00:00"


def test_update_cache_first_write_is_utc(tmp_path):
    update_cache(["AAPL"], "hourly", base_dir=str(tmp_path), fetch_fn=lambda s, start: _fresh_ny())
    assert all(s.endswith("+00:00") for s in _stamps(cache_path("AAPL", "hourly", base_dir=str(tmp_path))))


@pytest.mark.parametrize("with_existing", [False, True])
def test_merge_save_writes_utc_and_returns_the_merged_frame(tmp_path, with_existing):
    existing = _naive_utc_existing(tmp_path) if with_existing else None
    merged, _added = data_refresh._merge_save(existing, _fresh_ny(), "AAPL", "hourly", str(tmp_path))
    stamps = _stamps(cache_path("AAPL", "hourly", base_dir=str(tmp_path)))
    assert len(stamps) == 14 and all(s.endswith("+00:00") for s in stamps)
    assert merged.index.tz is not None and len(merged) == 14


def test_fetch_merge_intraday_without_a_file_writes_utc(tmp_path):
    out = _fetch_merge_intraday("AAPL", "hourly", str(tmp_path), lambda s, iv: _fresh_ny())
    assert len(out) == 14
    assert all(s.endswith("+00:00") for s in _stamps(cache_path("AAPL", "hourly", base_dir=str(tmp_path))))


def test_save_to_disk_converts_intraday_and_leaves_the_frame_alone(tmp_path):
    fresh = _fresh_ny()
    path = save_to_disk(fresh, "AAPL", "hourly", base_dir=str(tmp_path))
    assert all(s.endswith("+00:00") for s in _stamps(path))
    assert str(fresh.index.tz) == "America/New_York"


def test_write_read_round_trip_is_byte_stable(tmp_path):
    path = save_to_disk(_fresh_ny(), "AAPL", "hourly", base_dir=str(tmp_path))
    first = open(path, "rb").read()
    save_to_disk(load_from_disk("AAPL", "hourly", base_dir=str(tmp_path)), "AAPL", "hourly",
                 base_dir=str(tmp_path))
    assert open(path, "rb").read() == first


def _daily_case(tmp_path):
    existing = _frame(pd.bdate_range("2026-10-26", "2026-10-30"))
    atomic_write_csv(existing, cache_path("AAPL", "1d", base_dir=str(tmp_path)))
    fresh = _frame(pd.bdate_range("2026-10-29", "2026-11-03").tz_localize("America/New_York"))
    # What the pre-v260 code wrote: the aware side made wall-naive, then unioned.
    loaded = load_from_disk("AAPL", "1d", base_dir=str(tmp_path))
    old = pd.concat([loaded, fresh.tz_localize(None)])
    old = old[~old.index.duplicated(keep="last")].sort_index()
    ref = tmp_path / "reference.csv"
    atomic_write_csv(old, str(ref))
    return fresh, ref.read_bytes()


def test_daily_update_cache_with_an_aware_fresh_frame_is_byte_identical(tmp_path):
    fresh, expected = _daily_case(tmp_path)
    update_cache(["AAPL"], "1d", base_dir=str(tmp_path), fetch_fn=lambda s, start: fresh)
    assert open(cache_path("AAPL", "1d", base_dir=str(tmp_path)), "rb").read() == expected


def test_daily_merge_save_with_an_aware_fresh_frame_is_byte_identical(tmp_path):
    fresh, expected = _daily_case(tmp_path)
    existing = load_from_disk("AAPL", "daily", base_dir=str(tmp_path))
    data_refresh._merge_save(existing, fresh, "AAPL", "daily", str(tmp_path))
    assert open(cache_path("AAPL", "daily", base_dir=str(tmp_path)), "rb").read() == expected
