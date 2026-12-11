"""v271 § 2: an empty provider reply no longer makes a daily file look fresh."""
import datetime as dt
import os
import time

import pytest

from swingbot import config
from swingbot.core.marketdata import data_refresh as refresh_mod
from swingbot.core.marketdata.data_store import cache_path

AS_OF = dt.datetime(2026, 1, 20, 15, 0, tzinfo=dt.timezone.utc)   # expected session: Fri 16th
HEADER = "Date,Close,High,Low,Open,Volume\n"


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setattr(config, "FRESHNESS_BY_DATE", "on")
    monkeypatch.setattr(config, "EMPTY_REPLY_RETRY_MINUTES", 30)


def _write(tmp_path, symbol, tail, tf="daily", minutes_old=31):
    path = cache_path(symbol, tf, base_dir=str(tmp_path))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(HEADER + "2026-01-14,1,1,1,1,0\n" + tail)
    stamp = time.time() - minutes_old * 60
    os.utime(path, (stamp, stamp))
    return path


def _stale(tmp_path, symbol="AAPL", tf="daily", **kw):
    return refresh_mod.is_stale(symbol, tf, base_dir=str(tmp_path), as_of=AS_OF, date_check=True, **kw)


def test_touched_but_old_daily_file_is_stale_after_the_retry_window(tmp_path):
    _write(tmp_path, "AAPL", "2026-01-15,1,1,1,1,0\n", minutes_old=31)
    assert _stale(tmp_path) is True


def test_touched_but_old_daily_file_is_not_retried_before_the_window(tmp_path):
    _write(tmp_path, "AAPL", "2026-01-15,1,1,1,1,0\n", minutes_old=10)
    assert _stale(tmp_path) is False


def test_a_current_file_is_not_stale(tmp_path):
    _write(tmp_path, "AAPL", "2026-01-16,1,1,1,1,0\n", minutes_old=31)
    assert _stale(tmp_path) is False


def test_date_check_false_is_todays_mtime_rule(tmp_path):
    _write(tmp_path, "AAPL", "2026-01-15,1,1,1,1,0\n", minutes_old=31)
    assert refresh_mod.is_stale("AAPL", "daily", base_dir=str(tmp_path), as_of=AS_OF) is False


def test_freshness_by_date_off_is_todays_mtime_rule(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "FRESHNESS_BY_DATE", "off")
    _write(tmp_path, "AAPL", "2026-01-15,1,1,1,1,0\n", minutes_old=31)
    assert _stale(tmp_path) is False


@pytest.mark.parametrize("tf", ["weekly", "monthly", "hourly"])
def test_other_timeframes_keep_the_mtime_rule(tmp_path, tf):
    _write(tmp_path, "AAPL", "2025-06-02,1,1,1,1,0\n", tf=tf, minutes_old=31)
    assert _stale(tmp_path, tf=tf) is False


def test_mtime_rule_still_wins_when_the_file_is_old(tmp_path):
    _write(tmp_path, "AAPL", "2026-01-16,1,1,1,1,0\n", minutes_old=13 * 60)
    assert _stale(tmp_path) is True


def test_non_us_file_gets_the_three_session_tolerance(tmp_path):
    _write(tmp_path, "SAP.DE", "2026-01-13,1,1,1,1,0\n", minutes_old=31)
    assert _stale(tmp_path, symbol="SAP.DE") is False


@pytest.mark.parametrize("replies, stale", [(2, True), (3, False), (7, False)])
def test_backoff_after_three_empty_replies(tmp_path, replies, stale):
    _write(tmp_path, "AAPL", "2026-01-15,1,1,1,1,0\n", minutes_old=31)
    state = {"AAPL|daily": {"last_status": "fresh", "empty_replies": replies}}
    assert _stale(tmp_path, state=state) is stale


@pytest.mark.parametrize("tail", ["", "\n\n", "not-a-date,1,1,1,1,0\n"])
def test_a_broken_tail_falls_back_to_the_mtime_rule(tmp_path, tail):
    path = cache_path("AAPL", "daily", base_dir=str(tmp_path))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(HEADER + tail)
    stamp = time.time() - 31 * 60
    os.utime(path, (stamp, stamp))
    assert _stale(tmp_path) is False


def test_tail_read_skips_trailing_blank_lines_and_reads_new_york_dates(tmp_path):
    path = _write(tmp_path, "AAPL", "2026-01-16 00:00:00+00:00,1,1,1,1,0\n\n")
    assert refresh_mod._tail_bar_date(path) == dt.date(2026, 1, 15)


def test_refresher_paths_pass_date_check(tmp_path, monkeypatch):
    _write(tmp_path, "AAPL", "2026-01-15,1,1,1,1,0\n", minutes_old=31)
    seen = []
    real = refresh_mod.is_stale
    monkeypatch.setattr(refresh_mod, "is_stale", lambda *a, **k: seen.append(k.get("date_check")) or real(*a, **k))
    monkeypatch.setattr(refresh_mod, "_default_ranged_fetch", lambda *a, **k: None)
    assert refresh_mod._due_pairs(["AAPL"], "daily", str(tmp_path), {}) == ["AAPL"]
    refresh_mod.refresh_symbol("AAPL", "daily", base_dir=str(tmp_path), state={})   # touches the file: last
    assert seen == [True, True]
