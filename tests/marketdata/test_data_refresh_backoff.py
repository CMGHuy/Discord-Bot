"""v271 § 2: consecutive empty replies on a date-stale daily file back off to the daily cadence."""
import os
import time

import pytest

from swingbot import config
from swingbot.core.market.session import market_today
from swingbot.core.marketdata import data_refresh as refresh_mod
from swingbot.core.marketdata.data_store import cache_path

EMPTY = {"symbol": "AAPL", "timeframe": "daily", "rows": 2, "added": 0, "status": "fresh"}
ADDED = {**EMPTY, "status": "incremental", "rows": 3, "added": 1}


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setattr(config, "FRESHNESS_BY_DATE", "on")
    monkeypatch.setattr(config, "EMPTY_REPLY_RETRY_MINUTES", 30)


def _write(tmp_path, last_day, minutes_old=31, symbol="AAPL", tf="daily"):
    path = cache_path(symbol, tf, base_dir=str(tmp_path))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"Date,Close,High,Low,Open,Volume\n2019-12-31,1,1,1,1,0\n{last_day},1,1,1,1,0\n")
    stamp = time.time() - minutes_old * 60
    os.utime(path, (stamp, stamp))


def _count(state, symbol="AAPL", tf="daily"):
    return state[f"{symbol}|{tf}"].get("empty_replies")


def test_empty_replies_on_a_date_stale_file_count_up(tmp_path):
    _write(tmp_path, "2020-01-02")
    state = {}
    for n in (1, 2, 3):
        refresh_mod._record(state, "AAPL", "daily", dict(EMPTY), str(tmp_path))
        assert _count(state) == n


def test_a_reply_with_rows_resets_the_count(tmp_path):
    _write(tmp_path, "2020-01-02")
    state = {"AAPL|daily": {"empty_replies": 5}}
    refresh_mod._record(state, "AAPL", "daily", dict(ADDED), str(tmp_path))
    assert _count(state) == 0


def test_an_empty_reply_on_a_current_file_does_not_build_a_count(tmp_path):
    _write(tmp_path, market_today().isoformat())
    state = {"AAPL|daily": {"empty_replies": 2}}
    refresh_mod._record(state, "AAPL", "daily", dict(EMPTY), str(tmp_path))
    assert _count(state) == 0


@pytest.mark.parametrize("r", [{**EMPTY, "unchanged": True}, {**EMPTY, "status": "failed", "error": "x"}])
def test_unchanged_and_failed_leave_the_count_alone(tmp_path, r):
    _write(tmp_path, "2020-01-02")
    state = {"AAPL|daily": {"empty_replies": 2}}
    refresh_mod._record(state, "AAPL", "daily", dict(r), str(tmp_path))
    assert _count(state) == 2


def test_other_timeframes_never_count(tmp_path):
    _write(tmp_path, "2020-01-02", tf="weekly")
    state = {}
    refresh_mod._record(state, "AAPL", "weekly", {**EMPTY, "timeframe": "weekly"}, str(tmp_path))
    assert _count(state, tf="weekly") is None


def test_three_empty_replies_then_the_file_waits_the_daily_cadence(tmp_path, monkeypatch):
    monkeypatch.setattr(refresh_mod, "_default_ranged_fetch", lambda *a, **k: None)
    state = {}
    for _ in range(3):
        _write(tmp_path, "2020-01-02", minutes_old=31)
        assert refresh_mod.is_stale("AAPL", "daily", base_dir=str(tmp_path), state=state, date_check=True)
        r = refresh_mod.refresh_symbol("AAPL", "daily", base_dir=str(tmp_path), state=state)
        refresh_mod._record(state, "AAPL", "daily", r, str(tmp_path))
    _write(tmp_path, "2020-01-02", minutes_old=31)
    assert refresh_mod.is_stale("AAPL", "daily", base_dir=str(tmp_path), state=state, date_check=True) is False
    _write(tmp_path, "2020-01-02", minutes_old=13 * 60)
    assert refresh_mod.is_stale("AAPL", "daily", base_dir=str(tmp_path), state=state, date_check=True) is True
