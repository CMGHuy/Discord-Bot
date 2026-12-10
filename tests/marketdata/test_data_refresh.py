import logging
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from swingbot.core.marketdata import data_refresh as refresh_mod, data_store
from swingbot.core.marketdata.data_refresh import _adjustment_ratio, _merge_save, _record
from swingbot.core.marketdata.data_store import cache_path


def _write_frame(base_dir, symbol, tf, start: str, end: str):
    idx = pd.date_range(start, end, freq="D")
    df = pd.DataFrame(
        {"Open": np.arange(len(idx), dtype=float),
         "High": np.arange(len(idx), dtype=float),
         "Low": np.arange(len(idx), dtype=float),
         "Close": np.arange(len(idx), dtype=float),
         "Volume": np.arange(len(idx), dtype=float)},
        index=idx,
    )
    data_store.save_to_disk(df, symbol, tf, base_dir=str(base_dir))


def test_record_logs_regression_but_still_adopts_the_new_earliest(tmp_path):
    """A ticker whose on-disk history genuinely shrank (a bug that has since
    been fixed, or Yahoo's rolling intraday window eroding a near-boundary
    archive) must be reported once -- but the stored `earliest` baseline
    must move to match reality, not freeze at a value the archive can never
    reach again. Freezing it is exactly what makes the alert repeat forever
    (production: AMD/hourly, CEG/hourly and ~50 others logging this on every
    4-hourly refresh tick since 2026-08-24, comparing against an unreachable
    2016 baseline against a CSV that has actually started at 2023-09-25 for
    months)."""
    _write_frame(tmp_path, "AAA", "daily", "2024-01-01", "2024-01-10")
    state = {"AAA|daily": {"earliest": "2016-01-01"}}

    with patch.object(refresh_mod.log, "error") as error:
        _record(state, "AAA", "daily", {"status": "fresh", "rows": 10}, str(tmp_path))

    assert "COVERAGE REGRESSION" in str(error.call_args)
    assert state["AAA|daily"]["earliest"] == "2024-01-01"


def test_record_does_not_repeat_the_same_regression_forever(tmp_path, caplog):
    """Once a regression has been reported and its new (shallower) earliest
    adopted as the baseline, an unchanged archive must not re-trigger the
    same alert on the next refresh tick -- that repeat-forever behavior is
    the actual production bug, not the initial detection."""
    _write_frame(tmp_path, "AAA", "daily", "2024-01-01", "2024-01-10")
    state = {"AAA|daily": {"earliest": "2016-01-01"}}

    with caplog.at_level(logging.ERROR, logger=refresh_mod.log.name):
        _record(state, "AAA", "daily", {"status": "fresh", "rows": 10}, str(tmp_path))
        first_pass_errors = len(caplog.records)
        _record(state, "AAA", "daily", {"status": "fresh", "rows": 10}, str(tmp_path))

    assert len(caplog.records) == first_pass_errors  # no new error on the second, unchanged pass
    assert state["AAA|daily"]["earliest"] == "2024-01-01"


def test_record_no_regression_when_earliest_holds_or_deepens(tmp_path, caplog):
    _write_frame(tmp_path, "AAA", "daily", "2015-01-01", "2015-01-10")
    state = {"AAA|daily": {"earliest": "2016-01-01"}}

    with caplog.at_level(logging.ERROR, logger=refresh_mod.log.name):
        _record(state, "AAA", "daily", {"status": "fresh", "rows": 10}, str(tmp_path))

    assert "COVERAGE REGRESSION" not in caplog.text
    assert state["AAA|daily"]["earliest"] == "2015-01-01"


# ---------------------------------------------------------------------------
# _merge_save / _adjustment_ratio -- v56: re-adjust cached bars on a split/
# dividend detected between refreshes, instead of blindly unioning old-basis
# and new-basis prices (the actual cause of universe.data_quality_issues'
# ">40% bar without volume spike" flags firing live in production 2026-08-24).
# ---------------------------------------------------------------------------

def _price_frame(start: str, end: str, close: float, volume: float = 1000.0):
    idx = pd.date_range(start, end, freq="D")
    return pd.DataFrame(
        {"Open": close, "High": close, "Low": close, "Close": close, "Volume": volume},
        index=idx,
    )


@pytest.mark.parametrize("fresh_close", [
    pytest.param(100.0, id="when_prices_agree_on_overlap"),
    # 0.3% apart -- well inside real-world EOD rounding, nowhere near a split.
    pytest.param(100.3, id="within_normal_eod_noise"),
])
def test_adjustment_ratio_none_when_prices_agree(fresh_close):
    """Merged (v268) from test_adjustment_ratio_none_when_prices_agree_on_overlap
    and test_adjustment_ratio_none_within_normal_eod_noise."""
    existing = _price_frame("2024-01-01", "2024-01-10", close=100.0)
    fresh = _price_frame("2024-01-08", "2024-01-15", close=fresh_close)
    assert _adjustment_ratio(existing, fresh, "AAA", "daily") is None


def test_adjustment_ratio_detects_a_2_for_1_split():
    existing = _price_frame("2024-01-01", "2024-01-10", close=100.0)
    fresh = _price_frame("2024-01-08", "2024-01-15", close=50.0)   # 2:1 split re-adjusted the whole series
    with patch.object(refresh_mod.log, "warning") as warning:
        ratio = _adjustment_ratio(existing, fresh, "AAA", "daily")
    assert ratio == 0.5
    assert "adjustment-basis mismatch" in str(warning.call_args)


def test_merge_save_rescales_pre_overlap_bars_to_the_new_basis(tmp_path):
    existing = _price_frame("2024-01-01", "2024-01-10", close=100.0)
    fresh = _price_frame("2024-01-08", "2024-01-15", close=50.0)

    merged, added = _merge_save(existing, fresh, "AAA", "daily", str(tmp_path))

    # Every bar -- the pre-split tail AND the new post-split bars -- must
    # end up on the SAME (new) basis; before this fix, 2024-01-01..07 would
    # have stayed at 100 while 2024-01-08 onward became 50, a single-bar
    # cliff exactly matching universe.data_quality_issues' ">40% bar
    # without volume spike" detector.
    assert (merged["Close"] == 50.0).all()
    assert added == 5   # 2024-01-11..15, the only genuinely new dates

    # And the rescale is durable -- written to disk, not just returned.
    reloaded = pd.read_csv(cache_path("AAA", "daily", base_dir=str(tmp_path)), index_col=0)
    assert (reloaded["Close"] == 50.0).all()


def test_merge_save_does_not_rescale_when_no_adjustment_changed(tmp_path):
    existing = _price_frame("2024-01-01", "2024-01-10", close=100.0)
    fresh = _price_frame("2024-01-08", "2024-01-15", close=100.0)

    merged, added = _merge_save(existing, fresh, "AAA", "daily", str(tmp_path))

    assert (merged["Close"] == 100.0).all()
    assert added == 5


def test_a_single_bar_overlap_is_never_read_as_an_adjustment(tmp_path):
    """The warm incremental path structurally overlaps ONE bar:
    refresh_symbol passes `start=existing.index.max()` and yfinance's
    date-only `start` is INCLUSIVE, so `fresh` re-fetches the last cached
    bar's own date and nothing older. The median of one ratio is that ratio.

    A refresh landing mid-session caches a partially-formed daily bar; the
    next refresh, after the close, sees the settled close for the same date.
    On any >1% intraday mover that difference exceeded the tolerance and
    rescaled the ENTIRE cached history to a basis no split ever produced --
    the exact two-basis corruption found on 8 production tickers (ABNB, AMD,
    AMZN, ARM, ASML, QBTS, RKLB, SNDK -- all >1% intraday names; slow movers
    were spared), which only a delete-and-cold-refetch could repair.
    """
    existing = _price_frame("2024-01-01", "2024-01-10", close=100.0)
    fresh = _price_frame("2024-01-10", "2024-01-12", close=101.4)

    assert len(existing.index.intersection(fresh.index)) == 1, \
        "fixture must reproduce the warm path's single-bar overlap"
    assert _adjustment_ratio(existing, fresh, "AAA", "daily") is None, \
        "one bar of intraday drift was mistaken for a corporate action"

    merged, _ = _merge_save(existing, fresh, "AAA", "daily", str(tmp_path))
    assert (merged.loc[:"2024-01-09", "Close"] == 100.0).all(), \
        "history was rescaled off a single overlapping bar"


def test_a_non_uniform_disagreement_is_not_an_adjustment(tmp_path):
    """A genuine split/dividend rescales EVERY bar by the SAME factor. If the
    overlapping bars disagree by different amounts, the cause is drifting
    prices (or an already-corrupted two-basis archive), not a corporate
    action -- rescaling on that median would smear the error across history.
    """
    existing = _price_frame("2024-01-01", "2024-01-10", close=100.0)
    fresh = _price_frame("2024-01-05", "2024-01-15", close=100.0)
    fresh.loc["2024-01-05":"2024-01-07", ["Open", "High", "Low", "Close"]] = 130.0
    fresh.loc["2024-01-08":"2024-01-10", ["Open", "High", "Low", "Close"]] = 118.0

    assert _adjustment_ratio(existing, fresh, "AAA", "daily") is None


def test_update_cache_rescales_a_split_across_its_overlap(tmp_path):
    existing = _price_frame("2024-01-01", "2024-01-10", close=100.0)
    data_store.save_to_disk(existing, "AAA", "daily", base_dir=str(tmp_path))
    fresh = _price_frame("2024-01-08", "2024-01-15", close=50.0)

    result = data_store.update_cache(
        ["AAA"], base_dir=str(tmp_path), fetch_fn=lambda _symbol, _start: fresh,
    )

    merged = data_store.load_from_disk("AAA", "daily", base_dir=str(tmp_path))
    assert result == {"AAA": 5}
    assert (merged["Close"] == 50.0).all()


def test_adjustment_seam_detector_flags_mixed_basis_and_ignores_clean_frame():
    from swingbot.core.marketdata.adjustments import adjustment_seam_issue

    mixed = _price_frame("2024-01-01", "2024-01-20", close=100.0)
    mixed.loc["2024-01-11":, ["Open", "High", "Low", "Close"]] = 50.0

    assert "likely adjustment-basis seam" in adjustment_seam_issue(mixed, "AAA", "daily")
    assert adjustment_seam_issue(_price_frame("2024-01-01", "2024-01-20", 100.0), "AAA", "daily") is None


def test_sub_hourly_archive_frames_state_a_24h_cadence():
    """v87: 15min/5min are archived forward. 24h against Yahoo's ~60-day
    window leaves ~59 days of slack; the value is stated, not inherited from
    DEFAULT_REFRESH_HOURS, so a later change to the default cannot silently
    stretch it."""
    assert refresh_mod.REFRESH_HOURS["15min"] == 24.0
    assert refresh_mod.REFRESH_HOURS["5min"] == 24.0
    assert "1min" not in refresh_mod.REFRESH_HOURS
    for tf in ("15min", "5min"):
        assert data_store.TIMEFRAMES[tf]["max_days"] >= 30 * refresh_mod.REFRESH_HOURS[tf] / 24


def test_is_stale_uses_the_sub_hourly_cadence(tmp_path):
    import os, time
    path = cache_path("AAPL", "5min", base_dir=str(tmp_path))
    with open(path, "w") as f:
        f.write("Datetime,Open,High,Low,Close,Volume\n")
    twenty_hours_ago = time.time() - 20 * 3600
    os.utime(path, (twenty_hours_ago, twenty_hours_ago))
    assert refresh_mod.is_stale("AAPL", "5min", base_dir=str(tmp_path)) is False
    thirty_hours_ago = time.time() - 30 * 3600
    os.utime(path, (thirty_hours_ago, thirty_hours_ago))
    assert refresh_mod.is_stale("AAPL", "5min", base_dir=str(tmp_path)) is True


def test_merge_save_survives_cached_csv_with_mixed_utc_offsets(tmp_path):
    """A cached hourly CSV spanning a DST change has both -05:00 and -04:00
    offsets, which read_csv returns as an object Index with no .tz -- the
    ARM/hourly refresh crashed on it hourly in production (2026-10-09)."""
    import io
    import pandas as pd
    from swingbot.core.marketdata.data_refresh import _merge_save

    rows = "".join(
        f"2026-03-{d:02d} 10:00:00{'-05:00' if d < 8 else '-04:00'},1,1,1,1,1\n"
        for d in range(2, 14))
    existing = pd.read_csv(io.StringIO("Datetime,Open,High,Low,Close,Volume\n" + rows),
                           index_col=0, parse_dates=True)
    assert not isinstance(existing.index, pd.DatetimeIndex)
    fresh = pd.DataFrame(
        {c: 1.0 for c in ["Open", "High", "Low", "Close", "Volume"]},
        index=pd.date_range("2026-03-10 10:00", periods=5, freq="D",
                            tz="America/New_York"))

    merged, added = _merge_save(existing, fresh, "ARM", "1h", str(tmp_path))

    assert isinstance(merged.index, pd.DatetimeIndex)
    assert merged.index.is_unique and merged.index.is_monotonic_increasing
    assert added == 1


# --- a fresh pair must cost no CSV parse (2026-10-15 budget-burn finding) ----------

def test_a_fresh_pair_is_not_parsed_off_disk(tmp_path):
    """Production hit its 120s market_data_refresh budget on every hourly wake
    while updating ~1 pair: refresh_symbol and _record each parsed the whole CSV
    for every pair even when it was inside its staleness window, so ~500 fresh
    pairs burned the budget without a single fetch. A fresh pair must read
    nothing from disk and must keep its stored coverage record."""
    data_store.save_to_disk(_price_frame("2024-01-01", "2024-01-10", close=100.0), "AAA", "daily",
                            base_dir=str(tmp_path))
    state = {refresh_mod._key("AAA", "daily"): {
        "last_status": "incremental", "rows": 10, "earliest": "2024-01-01",
        "latest": "2024-01-10", "fail_count": 0}}
    with patch.object(refresh_mod, "load_from_disk",
                      side_effect=AssertionError("fresh pair parsed its CSV")):
        r = refresh_mod.refresh_symbol("AAA", "daily", base_dir=str(tmp_path), state=state)
        _record(state, "AAA", "daily", r, str(tmp_path))
    rec = state[refresh_mod._key("AAA", "daily")]
    assert r["status"] == "fresh"
    assert (rec["rows"], rec["earliest"], rec["latest"]) == (10, "2024-01-01", "2024-01-10")
    assert rec["last_status"] == "fresh"
