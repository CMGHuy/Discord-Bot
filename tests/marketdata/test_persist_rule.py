"""v266 V266-3/3b: the daily cache persists bar D only after D's extended tape
closes (20:00 New York) plus SIP_DELAY -- Alpaca's daily Volume runs to 20:00,
so an earlier write would cache a partial bar for all of D+1 -- never "dated
before the calendar today". `today=` alone keeps the old rule, so every pre-v266 test still runs
under the cut it was written for."""
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.market import session
from swingbot.core.marketdata import daily_delta as dd, data_store
from swingbot.core.marketdata.providers import alpaca_provider, base
from swingbot.core.marketdata.shared.kinds import Asker
from tests.marketdata.daily_fakes import Market

ET = session.US_MARKET_TZ
T0, T1 = date(2026, 9, 30), date(2026, 10, 16)     # T1: Friday, the fake market's last bar


def _et(y, m, d, hh, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=ET)


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config, "ALPACA_ANCHOR_DATE", "2026-01-05")
    monkeypatch.setattr(config, "DELTA_WINDOW_MAX_DAYS", 30)
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    monkeypatch.setattr(dd, "basis_for", lambda t: dd.BASIS_ALPACA)
    data_store.clear_normalized_frame_cache()


def _last_cached(ticker="AAPL"):
    return dd.read_daily(ticker, dd.BASIS_ALPACA).index.max()


def _frame_through(day: date, n: int = 60) -> pd.DataFrame:
    """The fake market's last `n` bars re-dated onto the NYSE sessions ending on `day`."""
    days = session.nyse_calendar().sessions(day - timedelta(days=120), day)[-n:]
    frame = Market().frame(dd.BASIS_ALPACA, T1).iloc[-n:].copy()
    frame.index = pd.DatetimeIndex([pd.Timestamp(d) for d in days])
    frame.attrs["source"] = base.SOURCE_ALPACA
    return frame


def test_sip_delay_is_shared_by_base_and_the_alpaca_provider():
    assert base.SIP_DELAY == timedelta(minutes=16)
    assert alpaca_provider.SIP_DELAY is base.SIP_DELAY


@pytest.mark.parametrize("now, through", [
    (_et(2026, 10, 15, 22), date(2026, 10, 15)),          # 22:00 on D-1: bar D refused
    (_et(2026, 10, 16, 2), date(2026, 10, 15)),           # overnight prints dated D
    (_et(2026, 10, 16, 15), date(2026, 10, 15)),          # inside D's session
    (_et(2026, 10, 16, 16, 16), date(2026, 10, 15)),      # after-hours still trading
    (_et(2026, 10, 16, 20, 15), date(2026, 10, 15)),      # tape close + 15 min: SIP still delayed
    (_et(2026, 10, 16, 20, 16), date(2026, 10, 16)),      # tape close + SIP_DELAY: bar D persists
    (_et(2026, 10, 17, 12), date(2026, 10, 16)),          # Saturday
    (_et(2026, 10, 19, 8), date(2026, 10, 16)),           # Monday pre-market
    (_et(2026, 11, 26, 12), date(2026, 11, 25)),          # Thanksgiving (holiday)
    (_et(2026, 11, 27, 13, 16), date(2026, 11, 25)),      # early close: still waits for 20:00
    (_et(2026, 11, 27, 20, 16), date(2026, 11, 27)),
    (datetime(2026, 10, 16, 20, 16, tzinfo=timezone.utc), date(2026, 10, 15)),  # UTC clock, 16:16 EDT
    (datetime(2026, 10, 17, 0, 16, tzinfo=timezone.utc), date(2026, 10, 16)),   # UTC clock, 20:16 EDT
])
def test_last_persistable_follows_the_tape_close_plus_sip_delay(now, through):
    assert dd.last_persistable(now=now) == through


@pytest.mark.parametrize("today, through", [
    (date(2026, 10, 16), date(2026, 10, 15)),
    (date(2026, 10, 19), date(2026, 10, 18)),             # the old calendar rule, unchanged
])
def test_today_alone_keeps_the_old_before_today_rule(today, through):
    assert dd.last_persistable(today=today) == through


def test_now_wins_over_today():
    assert dd.last_persistable(now=_et(2026, 10, 16, 20, 30), today=date(2026, 10, 16)) == date(2026, 10, 16)


def test_no_argument_reads_the_module_clock(monkeypatch):
    monkeypatch.setattr(dd, "_utc_now", lambda: _et(2026, 10, 16, 20, 30).astimezone(timezone.utc))
    assert dd.last_persistable() == date(2026, 10, 16)
    assert dd._today_ny() == date(2026, 10, 16)


@pytest.mark.parametrize("now, last", [
    (_et(2026, 10, 15, 22), "2026-10-15"),                # refuses bar D at 22:00 on D-1
    (_et(2026, 10, 16, 15), "2026-10-15"),                # refuses bar D at 15:00 on D
    (_et(2026, 10, 16, 20, 30), "2026-10-16"),            # accepts it after tape close + SIP_DELAY
])
def test_write_daily_cuts_at_the_persistable_bar(now, last):
    fresh = Market().frame(dd.BASIS_ALPACA, T1)           # holds a bar dated 2026-10-16
    out = dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=True, now=now)
    assert out.index.max() == pd.Timestamp(last) == _last_cached()
    meta = dd.read_meta("AAPL", dd.BASIS_ALPACA)
    assert meta.last_verified == last
    assert meta.last_full_fetch == now.date().isoformat()   # today = the New York date of `now`


@pytest.mark.parametrize("now, last", [
    (_et(2026, 11, 27, 12), "2026-11-25"),                # before the 13:00 close: half-day bar held
    (_et(2026, 11, 27, 13, 20), "2026-11-25"),            # after-hours of a half day: still held
    (_et(2026, 11, 27, 20, 20), "2026-11-27"),            # after the tape close + SIP_DELAY
])
def test_write_daily_honours_the_early_close(now, last):
    dd.write_daily("AAPL", _frame_through(date(2026, 11, 27)), basis=dd.BASIS_ALPACA, full=True, now=now)
    assert _last_cached() == pd.Timestamp(last)


@pytest.mark.parametrize("now", [_et(2026, 10, 14, 9, 30), _et(2026, 10, 15, 12), _et(2026, 10, 16, 15, 59)])
def test_now_and_today_paths_agree_inside_the_regular_session(now):
    fresh = Market().frame(dd.BASIS_ALPACA, T1)
    by_now = dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=True, now=now)
    by_today = dd.write_daily("MSFT", fresh, basis=dd.BASIS_ALPACA, full=True, today=now.date())
    pd.testing.assert_frame_equal(by_now, by_today)
    assert dd.read_meta("AAPL", dd.BASIS_ALPACA) == dd.read_meta("MSFT", dd.BASIS_ALPACA)


def test_write_daily_without_a_clock_runs_the_close_based_rule(monkeypatch):
    monkeypatch.setattr(dd, "_utc_now", lambda: _et(2026, 10, 16, 20, 30).astimezone(timezone.utc))
    dd.write_daily("AAPL", Market().frame(dd.BASIS_ALPACA, T1), basis=dd.BASIS_ALPACA, full=True)
    assert _last_cached() == pd.Timestamp("2026-10-16")
    assert dd.read_meta("AAPL", dd.BASIS_ALPACA).last_full_fetch == "2026-10-16"


def test_a_naive_now_is_read_as_new_york():
    fresh = Market().frame(dd.BASIS_ALPACA, T1)
    dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=True, now=datetime(2026, 10, 16, 20, 30))
    assert _last_cached() == pd.Timestamp("2026-10-16")
    assert dd.read_meta("AAPL", dd.BASIS_ALPACA).last_full_fetch == "2026-10-16"


def _seed(m: Market) -> None:
    window, full = m.providers(T0)
    dd.delta_update(["AAPL"], asker=Asker.SCAN, today=T0, fetch_window=window, fetch_full=full)


@pytest.mark.parametrize("now, last", [
    (_et(2026, 10, 16, 10), "2026-10-15"),
    (_et(2026, 10, 16, 20, 30), "2026-10-16"),
])
def test_delta_update_passes_now_to_the_writer(now, last):
    m = Market()
    _seed(m)
    window, full = m.providers(T1)
    got = dd.delta_update(["AAPL"], asker=Asker.SCAN, now=now, fetch_window=window, fetch_full=full)["AAPL"]
    assert _last_cached() == pd.Timestamp(last)
    assert dd.read_meta("AAPL", dd.BASIS_ALPACA).last_verified == last
    assert got.index[-1] == pd.Timestamp(T1)              # the forming bar, in memory, keyed on today


def test_a_second_delta_after_the_close_writes_nothing_new():
    m = Market()
    _seed(m)
    window, full = m.providers(T1)
    now = _et(2026, 10, 16, 20, 30)
    dd.delta_update(["AAPL"], asker=Asker.SCAN, now=now, fetch_window=window, fetch_full=full)
    before = dd.read_daily("AAPL", dd.BASIS_ALPACA)
    dd.delta_update(["AAPL"], asker=Asker.SCAN, now=_et(2026, 10, 16, 21), fetch_window=window,
                    fetch_full=full)
    pd.testing.assert_frame_equal(dd.read_daily("AAPL", dd.BASIS_ALPACA), before)
    assert dd.read_meta("AAPL", dd.BASIS_ALPACA).last_verified == "2026-10-16"


def test_delta_update_without_a_clock_runs_the_close_based_rule(monkeypatch):
    m = Market()
    _seed(m)
    window, full = m.providers(T1)
    monkeypatch.setattr(dd, "_utc_now", lambda: _et(2026, 10, 16, 20, 30).astimezone(timezone.utc))
    dd.delta_update(["AAPL"], asker=Asker.SCAN, fetch_window=window, fetch_full=full)
    assert _last_cached() == pd.Timestamp("2026-10-16")


def test_delta_update_with_today_alone_keeps_the_old_cut():
    m = Market()
    _seed(m)
    window, full = m.providers(T1)
    dd.delta_update(["AAPL"], asker=Asker.SCAN, today=T1, fetch_window=window, fetch_full=full)
    assert _last_cached() == pd.Timestamp("2026-10-15")


def test_full_refetch_passes_now_to_the_writer():
    m = Market()
    _seed(m)
    window, full = m.providers(T1)
    dd.full_refetch(["AAPL"], asker=Asker.BACKGROUND, now=_et(2026, 10, 16, 20, 30),
                    fetch_full=full, fetch_window=window)
    assert _last_cached() == pd.Timestamp("2026-10-16")


def test_a_cold_alpaca_miss_falls_back_to_yfinance_under_the_same_cut():
    m = Market(missing={("full", dd.BASIS_ALPACA)})
    window, full = m.providers(T1)
    got = dd.delta_update(["AAPL"], asker=Asker.SCAN, now=_et(2026, 10, 16, 10),
                          fetch_window=window, fetch_full=full)["AAPL"]
    assert got.attrs["source"] == base.SOURCE_FALLBACK
    assert dd.read_daily("AAPL", dd.BASIS_YF).index.max() == pd.Timestamp("2026-10-15")


def test_a_bar_seen_during_after_hours_is_cached_with_its_final_volume():
    """The partial 16:30 Volume never reaches the file; D+1's delta caches D's final one."""
    m = Market()
    _seed(m)
    window, full = m.providers(T1)

    def partial(symbols, start, end, basis):
        frames = window(symbols, start, end, basis)
        for frame in frames.values():
            if pd.Timestamp(T1) in frame.index:        # the anchor fetch ends long before T1
                frame.loc[pd.Timestamp(T1), "Volume"] *= 0.9
        return frames

    dd.delta_update(["AAPL"], asker=Asker.SCAN, now=_et(2026, 10, 16, 16, 30),
                    fetch_window=partial, fetch_full=full)
    assert _last_cached() == pd.Timestamp("2026-10-15")
    dd.delta_update(["AAPL"], asker=Asker.SCAN, now=_et(2026, 10, 19, 10),
                    fetch_window=window, fetch_full=full)
    final = Market().frame(dd.BASIS_ALPACA, T1).loc[pd.Timestamp(T1), "Volume"]
    assert dd.read_daily("AAPL", dd.BASIS_ALPACA).loc[pd.Timestamp(T1), "Volume"] == final
