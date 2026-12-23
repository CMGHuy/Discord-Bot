"""v266 V266-12c: write_daily runs the RTH guard on alpaca-all bars after the
persist-rule cut and before the lease. Frames are on the guard's FLAT_GUARD
basis (rth prices, 04:00-20:00 volume of the flat all-day bins), so a clean
bar is clean by construction (controller decision c)."""
import contextlib
import logging
from datetime import date, datetime, timezone

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata import daily_delta as dd, data_store
from swingbot.core.marketdata.providers import router
from tests.marketdata.test_rth_guard import FLAT_GUARD, FLAT_RTH, _Fetch, _bins, _set

D1, D2, D3, D4 = date(2026, 10, 13), date(2026, 10, 14), date(2026, 10, 15), date(2026, 10, 16)
NOW = datetime(2026, 10, 16, 1, 0, tzinfo=timezone.utc)      # Thu 21:00 ET: D3 persistable, D4 not
OHLCV = ["Open", "High", "Low", "Close", "Volume"]
GUARD_LOG = "swingbot.core.marketdata.rth_guard"


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config, "ALPACA_ANCHOR_DATE", "2026-01-05")
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    monkeypatch.setattr(dd, "_yf_frames", lambda tickers, **kw: {})      # Yahoo has no answer
    dd._second_opinions.clear()
    data_store.clear_normalized_frame_cache()


class _Repo:
    def __init__(self, exc=None):
        self.exc, self.calls = exc, []

    def add_rth_guard_mismatches(self, n, *, conn=None):
        if self.exc is not None:
            raise self.exc
        self.calls.append(("held", n))

    def add_rth_guard_unexplained(self, n, *, conn=None):
        self.calls.append(("unexplained", n))


@pytest.fixture
def repo(monkeypatch):
    from swingbot.core.db.repositories import market_refresh
    fake = _Repo()
    monkeypatch.setattr(market_refresh, "refresher_heartbeat_repo", lambda: fake)
    return fake


@pytest.fixture
def bins(monkeypatch):
    """bins(answer) installs a fake router.halfhour_bins and returns it."""
    def install(answer):
        fake = _Fetch(answer)
        monkeypatch.setattr(router, "halfhour_bins", fake)
        return fake
    return install


def _week(days=(D1, D2, D3)):
    return pd.concat([_bins(d) for d in days])


def _frame(rows, source="alpaca"):
    df = pd.DataFrame(list(rows.values()), columns=OHLCV,
                      index=pd.DatetimeIndex([pd.Timestamp(d) for d in rows], name="Date"))
    df.attrs["source"] = source
    return df


def _seed(rows):
    data_store.atomic_write_csv(_frame(rows), dd.cache_file("AAPL", dd.BASIS_ALPACA))
    data_store.clear_normalized_frame_cache()


def _cached():
    return dd.read_daily("AAPL", dd.BASIS_ALPACA)


def _days(df):
    return [ts.date() for ts in pd.DatetimeIndex(df.index)]


def _lines(caplog):
    return [(r.levelno, r.getMessage()) for r in caplog.records if r.name == GUARD_LOG]


def test_clean_new_bars_are_screened_once_after_the_persist_cut(bins, repo, caplog):
    fetch = bins({"AAPL": _week()})
    fresh = _frame({d: FLAT_GUARD for d in (D1, D2, D3, D4)})        # D4 is not persistable yet
    dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=False, now=NOW)
    assert _days(_cached()) == [D1, D2, D3]
    assert fetch.calls == [(["AAPL"], D1, D3)]
    assert repo.calls == [] and _lines(caplog) == []


def test_a_held_new_bar_and_every_later_one_stay_out_of_the_cache(bins, repo, caplog):
    _seed({D1: FLAT_GUARD})
    fetch = bins({"AAPL": _set(_week(), "02:00", D2, High=105.0)})   # D2's night print
    fresh = _frame({D1: FLAT_GUARD, D2: {**FLAT_GUARD, "High": 105.0}, D3: FLAT_GUARD})
    out = dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=False, now=NOW)
    assert _days(out) == [D1] and _days(_cached()) == [D1]
    assert fetch.calls == [(["AAPL"], D2, D3)]                        # D1 unchanged: not re-screened
    assert (logging.WARNING, "rth_guard mismatch AAPL 2026-10-14 High") in _lines(caplog)
    assert repo.calls == [("held", 1)]


def test_an_unexplained_field_is_logged_counted_and_persisted(bins, repo, caplog):
    caplog.set_level(logging.INFO, logger=GUARD_LOG)
    bins({"AAPL": _week()})
    fresh = _frame({D1: FLAT_GUARD, D2: FLAT_GUARD, D3: FLAT_RTH})   # RTH-only volume: unexplained
    dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=False, now=NOW)
    assert _days(_cached()) == [D1, D2, D3]
    assert _lines(caplog) == [(logging.INFO, "rth_guard unexplained AAPL 2026-10-15 Volume")]
    assert repo.calls == [("unexplained", 1)]


def test_a_failed_fetch_writes_no_new_bar(bins, repo, caplog):
    _seed({D1: FLAT_GUARD})
    bins({})
    fresh = _frame({d: FLAT_GUARD for d in (D1, D2, D3)})
    dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=False, now=NOW)
    assert _days(_cached()) == [D1]
    assert (logging.WARNING, "rth_guard fetch-failed AAPL: new bars held until the next write") in _lines(caplog)
    assert repo.calls == []


def test_when_every_bar_is_held_nothing_is_written(bins, repo):
    bins({})
    out = dd.write_daily("AAPL", _frame({d: FLAT_GUARD for d in (D1, D2, D3)}),
                         basis=dd.BASIS_ALPACA, full=True, now=NOW)
    assert out is None and _cached() is None
    assert dd.read_meta("AAPL", dd.BASIS_ALPACA) is None


def test_a_held_rewrite_keeps_the_whole_cached_frame_and_writes_nothing(bins, repo, caplog):
    _seed({d: FLAT_GUARD for d in (D1, D2, D3)})
    path = dd.cache_file("AAPL", dd.BASIS_ALPACA)
    before = open(path, "rb").read()
    fetch = bins({"AAPL": _set(_week(), "02:00", D2, High=105.0)})
    fresh = _frame({D1: FLAT_GUARD, D2: {**FLAT_GUARD, "High": 105.0}, D3: FLAT_GUARD})
    out = dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=True, now=NOW)
    assert _days(out) == [D1, D2, D3] and open(path, "rb").read() == before
    assert dd.read_meta("AAPL", dd.BASIS_ALPACA) is None              # no sidecar written either
    assert fetch.calls == [(["AAPL"], D2, D2)]
    assert _lines(caplog) == [
        (logging.WARNING, "rth_guard mismatch AAPL 2026-10-14 High (rewrite, cached bar kept)"),
        (logging.WARNING, "rth_guard rewrite held AAPL: 1 rewritten bar(s) kept from the cache, nothing written")]
    assert repo.calls == [("held", 1)]


def test_one_held_bar_of_a_dividend_re_adjustment_keeps_all_three_cached(bins, repo, caplog):
    _seed({d: FLAT_GUARD for d in (D1, D2, D3)})
    rebased = {"Open": 99.0, "High": 99.5, "Low": 98.5, "Close": 99.0, "Volume": 32000.0}
    week = pd.concat([_bins(d, price=99.0) for d in (D1, D2, D3)])      # bins re-adjusted alike
    bins({"AAPL": _set(week, "02:00", D2, High=104.0)})
    fresh = _frame({D1: rebased, D2: {**rebased, "High": 104.0}, D3: rebased, D4: rebased})
    dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=True, now=NOW)
    cached = _cached()
    assert _days(cached) == [D1, D2, D3]
    assert list(cached["Close"]) == [100.0, 100.0, 100.0]               # never a mix of bases
    assert (logging.WARNING, "rth_guard rewrite held AAPL: 3 rewritten bar(s) kept from the cache, "
            "nothing written") in _lines(caplog)
    assert repo.calls == [("held", 1)]


def test_a_clean_rewrite_lands_and_only_changed_bars_are_screened(bins, repo):
    _seed({d: FLAT_GUARD for d in (D1, D2, D3)})
    fetch = bins({"AAPL": _week()})
    fresh = _frame({D1: FLAT_GUARD, D2: {**FLAT_GUARD, "Volume": 32100.0}, D3: FLAT_GUARD})
    dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=True, now=NOW)
    assert _cached().loc[pd.Timestamp(D2), "Volume"] == 32100.0
    assert fetch.calls == [(["AAPL"], D2, D2)] and repo.calls == []


def test_an_unchanged_full_refetch_fetches_no_bins(bins, repo):
    _seed({d: FLAT_GUARD for d in (D1, D2, D3)})
    fetch = bins({"AAPL": _week()})
    dd.write_daily("AAPL", _frame({d: FLAT_GUARD for d in (D1, D2, D3)}),
                   basis=dd.BASIS_ALPACA, full=True, now=NOW)
    assert fetch.calls == [] and _days(_cached()) == [D1, D2, D3]


def test_the_yfinance_basis_is_never_screened(bins, repo):
    fetch = bins({"AAPL": _week()})
    fresh = _frame({D1: FLAT_GUARD, D2: {**FLAT_GUARD, "High": 999.0}}, source="yfinance")
    dd.write_daily("AAPL", fresh, basis=dd.BASIS_YF, full=False, now=NOW)
    assert fetch.calls == [] and _days(dd.read_daily("AAPL", dd.BASIS_YF)) == [D1, D2]


def test_without_a_provider_bars_pass_unchecked_and_silently(bins, repo, caplog):
    caplog.set_level(logging.INFO, logger=GUARD_LOG)
    bins(None)
    fresh = _frame({D1: FLAT_GUARD, D2: {**FLAT_GUARD, "High": 105.0}})
    dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=False, now=NOW)
    assert _days(_cached()) == [D1, D2]
    assert _lines(caplog) == [] and repo.calls == []


def test_the_guard_fetch_runs_before_the_lease(monkeypatch, repo):
    events = []

    def fetch(tickers, start, end):
        events.append("fetch")
        return {"AAPL": _week()}

    @contextlib.contextmanager
    def lease(*args, **kwargs):
        events.append("lease")
        yield True
        events.append("release")

    monkeypatch.setattr(router, "halfhour_bins", fetch)
    monkeypatch.setattr(dd.layer, "lease", lease)
    dd.write_daily("AAPL", _frame({D1: FLAT_GUARD}), basis=dd.BASIS_ALPACA, full=False, now=NOW)
    assert events == ["fetch", "lease", "release"]


def test_a_counter_failure_never_blocks_the_write(bins, monkeypatch):
    from swingbot.core.db.repositories import market_refresh
    monkeypatch.setattr(market_refresh, "refresher_heartbeat_repo",
                        lambda: _Repo(exc=RuntimeError("db down")))
    _seed({D1: FLAT_GUARD})
    bins({"AAPL": _set(_week(), "02:00", D2, High=105.0)})
    fresh = _frame({D1: FLAT_GUARD, D2: {**FLAT_GUARD, "High": 105.0}, D3: FLAT_GUARD})
    dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=False, now=NOW)
    assert _days(_cached()) == [D1]


#: --- the second opinion and the refill after a false hold ----------------------------------
LEAK = {**FLAT_GUARD, "High": 105.0}


def _yahoo(monkeypatch, answer):
    calls = []

    def frames(tickers, **kwargs):
        calls.append((tuple(tickers), kwargs["start"], kwargs["end"]))
        return answer
    monkeypatch.setattr(dd, "_yf_frames", frames)
    return calls


def _write_leak(now=NOW):
    return dd.write_daily("AAPL", _frame({D1: FLAT_GUARD, D2: LEAK, D3: FLAT_GUARD}),
                          basis=dd.BASIS_ALPACA, full=False, now=now)


def test_yahoo_agreeing_releases_the_bar_and_the_held_days_fill_in(bins, repo, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger=GUARD_LOG)
    _seed({D1: FLAT_GUARD})
    bins({"AAPL": _set(_week(), "02:00", D2, High=105.0)})
    _write_leak()
    assert _days(_cached()) == [D1]                                    # held: Yahoo is silent
    dd._second_opinions.clear()                                        # the retry window has passed
    calls = _yahoo(monkeypatch, {"AAPL": _frame({D2: LEAK}, source="yfinance")})
    _write_leak()
    assert _days(_cached()) == [D1, D2, D3]                            # no day is left behind
    assert _cached().loc[pd.Timestamp(D2), "High"] == 105.0
    assert calls == [(("AAPL",), "2026-10-14", "2026-10-15")]
    assert (logging.INFO, "rth_guard confirmed AAPL 2026-10-14 High (second provider agrees, bar kept)") in _lines(caplog)
    assert repo.calls == [("held", 1)]                                 # only the first write counted


def test_yahoo_disagreeing_keeps_the_hold_and_is_asked_once_per_window(bins, repo, monkeypatch):
    _seed({D1: FLAT_GUARD})
    bins({"AAPL": _set(_week(), "02:00", D2, High=105.0)})
    calls = _yahoo(monkeypatch, {"AAPL": _frame({D2: FLAT_GUARD}, source="yfinance")})
    _write_leak()
    _write_leak()
    assert _days(_cached()) == [D1] and len(calls) == 1


def test_an_agreeing_cached_yahoo_bar_needs_no_download(bins, repo, monkeypatch):
    _seed({D1: FLAT_GUARD})
    data_store.atomic_write_csv(_frame({D2: LEAK}, source="yfinance"), dd.cache_file("AAPL", dd.BASIS_YF))
    before = open(dd.cache_file("AAPL", dd.BASIS_YF), "rb").read()
    bins({"AAPL": _set(_week(), "02:00", D2, High=105.0)})
    calls = _yahoo(monkeypatch, {})
    _write_leak()
    assert _days(_cached()) == [D1, D2, D3] and calls == []
    assert open(dd.cache_file("AAPL", dd.BASIS_YF), "rb").read() == before     # compared, never written


def test_a_failing_second_opinion_keeps_the_hold(bins, repo, monkeypatch):
    def boom(tickers, **kwargs):
        raise dd.yf_safe.BudgetDeferred("budget")
    monkeypatch.setattr(dd, "_yf_frames", boom)
    _seed({D1: FLAT_GUARD})
    bins({"AAPL": _set(_week(), "02:00", D2, High=105.0)})
    _write_leak()
    assert _days(_cached()) == [D1]
