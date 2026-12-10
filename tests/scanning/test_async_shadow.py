"""v262 V262-12 / V262-12b: the shadow comparator -- frame rule (completed-bar
hash, live-bar containment, buckets); price rule, tally and log (V262-12b)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from swingbot.core.scanning import async_shadow as sh

UTC = timezone.utc
SYNC_AT = datetime(2026, 12, 3, 18, 0, tzinfo=UTC)        # Thu 13:00 ET
ASYNC_AT = SYNC_AT + timedelta(seconds=5)


def _bars(end="2026-12-03", n=25):
    idx = pd.bdate_range(end=end, periods=n)
    close = 124.0 - np.arange(n)[::-1]          # a date's values do not depend on n
    return pd.DataFrame({"Open": close - 0.5, "High": close + 1.0, "Low": close - 1.0,
                         "Close": close, "Volume": np.full(n, 1_000_000.0)}, index=idx)


def _cmp(a, b, source=None, sync_at=SYNC_AT, async_at=ASYNC_AT):
    return sh.compare_frames("AAPL", a, b, sync_at=sync_at, async_at=async_at,
                             interval="1d", sync_source=source)


def test_completed_bars_drop_the_bar_still_in_progress():
    df = _bars()
    done = sh.completed_bars(df, SYNC_AT, "1d")
    assert done.index[-1] == pd.Timestamp("2026-12-02") and len(done) == len(df) - 1


def test_hourly_bars_end_one_hour_after_their_start():
    idx = pd.date_range("2026-12-03 11:00", periods=3, freq="h", tz=sh.NY)
    df = pd.DataFrame({c: [1.0, 2.0, 3.0] for c in sh.COLUMNS}, index=idx)
    done = sh.completed_bars(df, SYNC_AT, "1h")     # 13:00 ET: 11:00 and 12:00 have ended
    assert list(done.index.hour) == [11, 12]


def test_equal_frames_are_one_pair_and_no_diff():
    assert _cmp(_bars(), _bars()) == [{"kind": "frame", "ticker": "AAPL", "bucket": "cache",
                                       "sync_source": "cache", "interval": "1d", "verdict": "pair"}]


def test_a_changed_completed_close_is_one_diff_naming_the_bar():
    other = _bars()
    other.loc[pd.Timestamp("2026-11-20"), "Close"] += 0.01
    rows = _cmp(_bars(), other, source="alpaca")
    assert [r["verdict"] for r in rows] == ["pair", "diff"]
    assert rows[1]["first_diff_at"].startswith("2026-11-20") and rows[1]["columns"] == ["Close"]
    assert rows[1]["bucket"] == "fetched" and rows[1]["sync_source"] == "alpaca"


def test_the_in_progress_bar_is_excluded_from_the_hash():
    later = _bars()
    later.loc[pd.Timestamp("2026-12-03"), ["Close", "High", "Volume"]] += [0.7, 0.9, 5_000.0]
    assert [r["verdict"] for r in _cmp(_bars(), later)] == ["pair"]


def test_a_live_bar_that_shrank_is_a_containment_violation():
    later = _bars()
    later.loc[pd.Timestamp("2026-12-03"), ["High", "Volume"]] -= [0.5, 10.0]
    rows = _cmp(_bars(), later)
    assert rows[-1]["verdict"] == "containment" and rows[-1]["fields"] == ["High", "Volume"]
    assert rows[-1]["bar"].startswith("2026-12-03")


def test_containment_reads_the_earlier_fetch_as_the_baseline():
    earlier = _bars()
    earlier.loc[pd.Timestamp("2026-12-03"), "Low"] -= 0.4        # the async side came first
    rows = sh.compare_frames("AAPL", _bars(), earlier, sync_at=ASYNC_AT, async_at=SYNC_AT,
                             interval="1d", sync_source=None)
    assert rows[-1]["verdict"] == "containment" and rows[-1]["fields"] == ["Low"]
    assert [r["verdict"] for r in _cmp(earlier, _bars())] == ["pair", "containment"]
    assert [r["verdict"] for r in _cmp(_bars(), earlier)] == ["pair"]


def test_extra_history_on_one_side_is_outside_the_overlap():
    assert [r["verdict"] for r in _cmp(_bars(n=40), _bars(n=25))] == ["pair"]


def test_a_missing_completed_bar_is_a_diff():
    gappy = _bars().drop(pd.Timestamp("2026-11-25"))
    assert [r["verdict"] for r in _cmp(_bars(), gappy)] == ["pair", "diff"]


def test_an_empty_side_is_no_pair():
    assert _cmp(_bars(), _bars().iloc[:0]) == [] and _cmp(None, _bars()) == []


def test_frame_hash_ignores_rounding_noise_and_index_timezone():
    df = _bars()
    aware = df.copy()
    aware.index = aware.index.tz_localize(sh.NY)
    assert sh.frame_hash(df) == sh.frame_hash(df + 1e-9) == sh.frame_hash(aware)
    assert sh.frame_hash(df) != sh.frame_hash(df.iloc[:-1])


def test_the_log_path_is_under_the_log_dir():
    assert sh.SHADOW_LOG_PATH.endswith("async_shadow.jsonl")
    assert sh.SHADOW_LOG_PATH.startswith(sh.config.LOG_DIR)


def _hourly(start, n):
    idx = pd.date_range(start, periods=n, freq="h")          # naive New York wall time
    return pd.DataFrame({c: np.arange(1.0, n + 1) for c in sh.COLUMNS}, index=idx)


def test_the_ambiguous_fall_back_hour_is_never_complete():
    df = _hourly("2026-11-01 00:00", 4)                       # 01:00 ET occurs twice on 2026-11-01
    done = sh.completed_bars(df, datetime(2026, 11, 1, 12, 0, tzinfo=UTC), "1h")
    assert list(done.index.hour) == [0, 2, 3]


def test_the_nonexistent_spring_forward_hour_shifts_forward():
    df = _hourly("2026-03-08 00:00", 4)                       # 02:00 ET does not exist on 2026-03-08
    cutoff = datetime(2026, 3, 8, 7, 30, tzinfo=UTC)          # 03:30 EDT
    assert list(sh.completed_bars(df, cutoff, "1h").index.hour) == [0, 1]
    late = datetime(2026, 3, 8, 12, 0, tzinfo=UTC)
    assert list(sh.completed_bars(df, late, "1h").index.hour) == [0, 1, 2, 3]
