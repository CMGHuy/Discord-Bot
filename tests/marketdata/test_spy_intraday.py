"""v259 V259-3: the live SPY 15-minute adapter (spec § 1 Live input)."""
from __future__ import annotations

import logging
from datetime import date, datetime

import pandas as pd
import pytest

from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.marketdata import spy_intraday as si
from swingbot.core.marketdata.yf_safe import BudgetDeferred, DownloadBusy

TODAY = date(2026, 11, 25)
EARLY = date(2026, 11, 27)          # 13:00 close


@pytest.fixture(autouse=True)
def _fresh_memo():
    si.clear_memo()
    yield
    si.clear_memo()


def at(hh, mm, day=TODAY):
    return datetime(day.year, day.month, day.day, hh, mm)


def yahoo(first, last, *, tz="America/New_York", multi=True):
    """A yfinance-shaped frame: tz-aware bar-start index, (Price, Ticker) columns."""
    idx = pd.date_range(first, last, freq="15min").tz_localize(tz)
    n = len(idx)
    frame = pd.DataFrame({"Open": [100.0] * n, "High": [101.0] * n, "Low": [99.0] * n,
                          "Close": [100.5] * n, "Volume": [1e6] * n}, index=idx)
    if multi:
        frame.columns = pd.MultiIndex.from_product([frame.columns, ["SPY"]],
                                                   names=["Price", "Ticker"])
    return frame


class FakeDownload:
    """Returns (or raises) the queued items in order; the last one repeats."""

    def __init__(self, *items):
        self.items = list(items)
        self.calls = []

    def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        item = self.items.pop(0) if len(self.items) > 1 else self.items[0]
        if isinstance(item, BaseException):
            raise item
        return item


def test_constants():
    assert (si.SYMBOL, si.LIVE_PERIOD_DAYS, si.TIMEOUT_SECONDS, si.LOCK_WAIT_SECONDS) == (
        "SPY", 15, 10, 20.0)


def test_one_bounded_yahoo_call_for_spy_15m():
    fake = FakeDownload(yahoo(at(9, 30), at(10, 0)))
    si.download_spy_15m(15, download=fake)
    (args, kwargs), = fake.calls
    assert args == ("SPY",)
    assert kwargs == {"period": "15d", "interval": "15m", "auto_adjust": False,
                      "prepost": False, "progress": False, "timeout": 10, "lock_timeout": 20.0}


def test_yahoo_new_york_index_becomes_naive_new_york():
    frame = si.download_spy_15m(15, download=FakeDownload(yahoo(at(9, 30), at(10, 0))))
    assert frame.index.tz is None
    assert list(frame.index) == [pd.Timestamp(at(9, 30)), pd.Timestamp(at(9, 45)),
                                 pd.Timestamp(at(10, 0))]
    assert list(frame.columns) == ["Open", "High", "Low", "Close", "Volume"]
    assert frame.index.name == "Datetime"
    assert all(dtype == "float64" for dtype in frame.dtypes)


def test_a_utc_index_converts_to_new_york_wall_clock():
    utc = yahoo(datetime(2026, 11, 25, 14, 30), datetime(2026, 11, 25, 14, 45), tz="UTC",
                multi=False)
    frame = si.download_spy_15m(15, download=FakeDownload(utc))
    assert list(frame.index) == [pd.Timestamp(at(9, 30)), pd.Timestamp(at(9, 45))]   # EST


def test_duplicates_keep_the_last_row_and_the_index_is_sorted():
    raw = yahoo(at(9, 30), at(10, 0), multi=False)
    dup = raw.iloc[[2, 0, 1, 1]].copy()
    dup.iloc[3, dup.columns.get_loc("Close")] = 111.0
    frame = si.download_spy_15m(15, download=FakeDownload(dup))
    assert list(frame.index) == [pd.Timestamp(at(9, 30)), pd.Timestamp(at(9, 45)),
                                 pd.Timestamp(at(10, 0))]
    assert frame.loc[pd.Timestamp(at(9, 45)), "Close"] == 111.0


@pytest.mark.parametrize("outcome", [
    DownloadBusy("lock busy"),
    BudgetDeferred("budget short"),
    RuntimeError("network down"),
    None,
    pd.DataFrame(),
    pd.DataFrame({"Close": [1.0]}, index=pd.DatetimeIndex([at(9, 30)])),   # missing columns
])
def test_any_failure_gives_none(outcome):
    assert si.download_spy_15m(15, download=FakeDownload(outcome)) is None


def test_a_raised_failure_is_counted_and_logged_with_its_traceback(caplog):
    tag = "marketdata.spy_intraday.download"
    before = swallowed_mod.snapshot().get(tag, {}).get("count", 0)
    with caplog.at_level(logging.WARNING, logger=si.log.name):
        assert si.download_spy_15m(15, download=FakeDownload(RuntimeError("down"))) is None
    assert swallowed_mod.snapshot()[tag]["count"] == before + 1
    record = next(r for r in caplog.records if getattr(r, "swallowed_tag", None) == tag)
    assert record.exc_info is not None
    assert "SPY 15m download failed" in record.getMessage()


def test_fetch_reuses_the_memo_until_the_next_bar_is_due():
    fake = FakeDownload(yahoo(at(9, 30), at(11, 0)))       # 11:00 bar still forming at 11:05
    first = si.fetch_spy_15m(at(11, 5), download=fake)
    assert si.fetch_spy_15m(at(11, 10), download=fake) is first
    assert len(fake.calls) == 1
    si.fetch_spy_15m(at(11, 15), download=fake)             # the 11:00 bar has now closed
    assert len(fake.calls) == 2


def test_a_late_provider_is_asked_again_on_the_next_scan():
    fake = FakeDownload(yahoo(at(9, 30), at(10, 45)), yahoo(at(9, 30), at(11, 0)))
    si.fetch_spy_15m(at(11, 16), download=fake)             # no 11:00 bar yet
    si.fetch_spy_15m(at(11, 20), download=fake)
    assert len(fake.calls) == 2


def test_nothing_is_refetched_off_hours_or_before_the_first_bar_closes():
    fake = FakeDownload(yahoo(at(9, 30), at(15, 45)))
    si.fetch_spy_15m(at(16, 5), download=fake)
    si.fetch_spy_15m(at(19, 0), download=fake)
    si.fetch_spy_15m(at(9, 40, date(2026, 11, 26)), download=fake)    # Thanksgiving
    si.fetch_spy_15m(at(9, 40, EARLY), download=fake)                 # first bar not closed yet
    assert len(fake.calls) == 1
    si.fetch_spy_15m(at(9, 45, EARLY), download=fake)
    assert len(fake.calls) == 2


def test_an_early_close_stops_expecting_bars_at_13_00():
    fake = FakeDownload(yahoo(at(9, 30, EARLY), at(12, 45, EARLY)))
    si.fetch_spy_15m(at(13, 5, EARLY), download=fake)
    si.fetch_spy_15m(at(14, 30, EARLY), download=fake)
    assert len(fake.calls) == 1


def test_a_failure_returns_none_and_the_next_scan_asks_again():
    good = yahoo(at(9, 30), at(11, 0))
    fake = FakeDownload(good, RuntimeError("down"), good)
    assert si.fetch_spy_15m(at(11, 5), download=fake) is not None
    assert si.fetch_spy_15m(at(11, 15), download=fake) is None
    assert si.fetch_spy_15m(at(11, 16), download=fake) is not None
    assert len(fake.calls) == 3


def test_clear_memo_forces_a_new_call():
    fake = FakeDownload(yahoo(at(9, 30), at(11, 0)))
    si.fetch_spy_15m(at(11, 5), download=fake)
    si.clear_memo()
    si.fetch_spy_15m(at(11, 6), download=fake)
    assert len(fake.calls) == 2


def test_a_tz_aware_clock_is_refused():
    with pytest.raises(ValueError):
        si.fetch_spy_15m(pd.Timestamp("2026-11-25 11:05", tz="America/New_York"),
                         download=FakeDownload(yahoo(at(9, 30), at(11, 0))))


def test_the_download_runs_under_the_shared_intraday_lease(monkeypatch):
    from contextlib import contextmanager

    from swingbot.core.marketdata import spy_intraday
    from swingbot.core.marketdata.shared.kinds import DataKind

    events = []

    @contextmanager
    def fake_lease(kind, symbol, **kwargs):
        events.append(("enter", kind, symbol))
        yield True
        events.append(("exit", kind, symbol))

    monkeypatch.setattr(spy_intraday.layer, "lease", fake_lease)
    spy_intraday.download_spy_15m(15, download=lambda *a, **k: events.append("download"))

    assert events == [("enter", DataKind.INTRADAY_BARS, "SPY:15m"), "download",
                      ("exit", DataKind.INTRADAY_BARS, "SPY:15m")]
