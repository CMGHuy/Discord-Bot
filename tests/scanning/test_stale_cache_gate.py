"""v271 § 2: the scan's legacy cache gate treats a touched-but-old daily file as cold."""
import os
import time

from swingbot import config
from swingbot.core.marketdata import data_refresh
from swingbot.core.marketdata.data_store import cache_path
from swingbot.core.scanning import fetch


def _gate(tmp_path, monkeypatch, last_day):
    monkeypatch.setattr(config, "FRESHNESS_BY_DATE", "on")
    monkeypatch.setattr(config, "SCAN_CACHE_MAX_AGE_HOURS", 6)
    path = cache_path("AAPL", "daily", base_dir=str(tmp_path))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"Date,Close,High,Low,Open,Volume\n{last_day},1,1,1,1,0\n")
    stamp = time.time() - 40 * 60
    os.utime(path, (stamp, stamp))
    calls, real = [], data_refresh.is_stale
    monkeypatch.setattr(fetch.data_refresh, "is_stale",
                        lambda *a, **k: calls.append(k) or real(*a, base_dir=str(tmp_path), **k))
    monkeypatch.setattr(fetch.data_store, "load_normalized", lambda t, tf: "CACHED")
    return fetch._load_cached_daily("AAPL"), calls


def test_a_touched_but_old_file_is_cold(tmp_path, monkeypatch):
    got, calls = _gate(tmp_path, monkeypatch, "2020-01-02")
    assert got is None
    assert calls[0]["date_check"] is True


def test_a_current_file_is_served(tmp_path, monkeypatch):
    from swingbot.core.market.session import market_today
    got, _ = _gate(tmp_path, monkeypatch, market_today().isoformat())
    assert got == "CACHED"
