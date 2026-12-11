"""v264: the parsed-frame cache is sized to the scanned watchlist.

frame_cache_capacity(n) = max(256, 3 * n); a resize below the current
size evicts the least-recently-used frames, a resize above it only raises
the cap; returned frames stay deep copies.
"""
import pytest

from swingbot.core.marketdata import data_store
from swingbot.core.scanning import fetch, scan_run
from tests.helpers import make_ohlcv


@pytest.fixture
def cache_dir(tmp_path):
    data_store.clear_normalized_frame_cache()
    yield str(tmp_path / "market_data")
    data_store.set_normalized_frame_cache_capacity(data_store.FRAME_CACHE_FLOOR)
    data_store.clear_normalized_frame_cache()


def _store(cache_dir, tickers):
    for i, ticker in enumerate(tickers):
        data_store.save_to_disk(make_ohlcv([100.0 + i, 101.0 + i, 102.0 + i]), ticker, "daily",
                                base_dir=cache_dir)


def _load(cache_dir, ticker):
    return data_store.load_normalized(ticker, "daily", base_dir=cache_dir)


@pytest.mark.parametrize("n_tickers,expected", [(0, 256), (85, 256), (86, 258), (150, 450), (-4, 256)])
def test_capacity_is_three_per_ticker_with_a_floor_of_256(n_tickers, expected):
    assert data_store.frame_cache_capacity(n_tickers) == expected


def test_constants_match_the_spec():
    assert (data_store.FRAME_CACHE_FLOOR, data_store.FRAME_CACHE_PER_TICKER) == (256, 3)


def test_stats_report_the_capacity(cache_dir):
    assert data_store.normalized_frame_cache_stats()["capacity"] == 256
    data_store.set_normalized_frame_cache_capacity(450)
    assert data_store.normalized_frame_cache_stats()["capacity"] == 450


def test_shrinking_evicts_the_least_recently_used_frames(cache_dir):
    tickers = ["AAA", "BBB", "CCC", "DDD", "EEE"]
    _store(cache_dir, tickers)
    data_store.set_normalized_frame_cache_capacity(10)
    for ticker in tickers:
        _load(cache_dir, ticker)                    # five misses, AAA oldest
    _load(cache_dir, "AAA")                         # a hit: AAA becomes the newest
    assert data_store.normalized_frame_cache_stats()["entries"] == 5

    evicted = data_store.set_normalized_frame_cache_capacity(3)

    assert evicted == 2                             # BBB and CCC, the two oldest
    stats = data_store.normalized_frame_cache_stats()
    assert (stats["entries"], stats["capacity"]) == (3, 3)
    hits, misses = stats["hits"], stats["misses"]
    for ticker in ("DDD", "EEE", "AAA"):
        _load(cache_dir, ticker)
    assert data_store.normalized_frame_cache_stats()["hits"] == hits + 3
    _load(cache_dir, "BBB")
    assert data_store.normalized_frame_cache_stats()["misses"] == misses + 1


def test_growing_only_raises_the_cap(cache_dir):
    _store(cache_dir, ["AAA", "BBB", "CCC"])
    data_store.set_normalized_frame_cache_capacity(3)
    for ticker in ("AAA", "BBB", "CCC"):
        _load(cache_dir, ticker)

    assert data_store.set_normalized_frame_cache_capacity(300) == 0

    stats = data_store.normalized_frame_cache_stats()
    assert (stats["entries"], stats["capacity"]) == (3, 300)


def test_the_cap_holds_on_later_inserts(cache_dir):
    tickers = ["AAA", "BBB", "CCC", "DDD"]
    _store(cache_dir, tickers)
    data_store.set_normalized_frame_cache_capacity(2)
    for ticker in tickers:
        _load(cache_dir, ticker)
    assert data_store.normalized_frame_cache_stats()["entries"] == 2


def test_a_capacity_below_one_is_clamped_to_one(cache_dir):
    _store(cache_dir, ["AAA", "BBB"])
    data_store.set_normalized_frame_cache_capacity(5)
    _load(cache_dir, "AAA")
    _load(cache_dir, "BBB")
    assert data_store.set_normalized_frame_cache_capacity(0) == 1
    assert data_store.normalized_frame_cache_stats()["capacity"] == 1


def test_frames_stay_deep_copies_after_a_resize(cache_dir):
    _store(cache_dir, ["AAA"])
    first = _load(cache_dir, "AAA")
    data_store.set_normalized_frame_cache_capacity(450)
    first["Close"] = 0.0
    again = _load(cache_dir, "AAA")
    assert again["Close"].iloc[-1] == 102.0
    again["Close"] = -1.0
    assert _load(cache_dir, "AAA")["Close"].iloc[-1] == 102.0


def test_size_frame_cache_sets_three_per_scanned_ticker(cache_dir):
    scan_run._size_frame_cache([f"T{i}" for i in range(150)])
    assert data_store.normalized_frame_cache_stats()["capacity"] == 450
    scan_run._size_frame_cache(["ONE"])
    assert data_store.normalized_frame_cache_stats()["capacity"] == 256


class _Halt(BaseException):
    """Stops _sync_run_scan at the crawl, right after the scan-start resize."""


def test_scan_start_resizes_the_cache_before_the_crawl(cache_dir, monkeypatch):
    seen = {}
    tickers = [f"T{i}" for i in range(120)]
    monkeypatch.setattr(scan_run, "_reload_config_before_scan", lambda: {})
    monkeypatch.setattr(scan_run, "_scan_tickers", lambda: list(tickers))
    monkeypatch.setattr(scan_run.opex, "current_tier", lambda: None)

    def crawl(names, progress=None):
        seen["capacity"] = data_store.normalized_frame_cache_stats()["capacity"]
        raise _Halt

    monkeypatch.setattr(fetch, "_crawl_latest_data", crawl)
    with pytest.raises(_Halt):
        scan_run._sync_run_scan("all", True, None, None)
    assert seen["capacity"] == 360
