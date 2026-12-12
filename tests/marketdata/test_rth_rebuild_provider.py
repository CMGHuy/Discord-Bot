"""v266 V266-13/13b: the bar-side kill switch RTH_BAR_SOURCE=rebuild -- the
switch itself, rth_guard.guard_frame (guard_bar for every day in one pass),
and the Alpaca provider building daily bars in the measured basis."""
import logging
from datetime import date, datetime, timezone

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata import rth_guard as g
from swingbot.core.marketdata.providers import alpaca_provider as ap, base, router
from tests.marketdata.test_provider_router import FakeProvider, _use, enabled  # noqa: F401 (fixture)
from tests.marketdata.test_rth_guard import DAY, EARLY, FLAT_GUARD, PREV, _bins, _set

FRI = date(2026, 10, 16)       # no closing-cross bin in its bins below
SAT = date(2026, 10, 17)       # weekend prints: no trading day
MON = date(2026, 10, 19)       # premarket only: no regular-session bin


#: --- the switch -------------------------------------------------------------------

@pytest.mark.parametrize("value, expected", [("provider", "provider"), ("rebuild", "rebuild"),
                                             ("REBUILD", "provider"), ("", "provider"),
                                             (None, "provider")])
def test_rth_bar_source_reads_config_per_call(monkeypatch, value, expected):
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", value, raising=False)
    assert base.rth_bar_source() == expected


def test_rth_bar_source_without_the_field_is_provider(monkeypatch):
    monkeypatch.delattr(config, "RTH_BAR_SOURCE", raising=False)
    assert base.rth_bar_source() == "provider"


def test_basis_names_are_fixed():
    assert (base.BASIS_ALPACA_RTH, base.BAR_BASIS_ATTR, base.CLOSE_APPROX_ATTR) == (
        "alpaca-rth", "bar_basis", "close_approx")


#: --- guard_frame ------------------------------------------------------------------

def _mixed_bins() -> pd.DataFrame:
    day = _set(_set(_set(_bins(DAY), "16:00", Open=101.0), "11:00", High=103.0, Low=97.0),
               "02:00", High=110.0)                       # the night print stays out
    day = _set(day, "21:00", Volume=99999.0)              # the evening volume stays out
    early = _set(_bins(EARLY), "13:00", EARLY, Open=99.0)       # 13:00 is the cross on an early close
    return pd.concat([_bins(PREV), day, _bins(FRI, end="15:30"), _bins(SAT),
                      _bins(MON, start="04:00", end="09:00"), early])


def test_guard_frame_equals_guard_bar_day_by_day():
    bins = _mixed_bins()
    frame = g.guard_frame(bins)
    assert [ts.date() for ts in frame.index] == [PREV, DAY, FRI, EARLY]
    assert frame.index.name == "Date" and list(frame.columns) == list(g.FIELDS)
    for ts, row in frame.iterrows():
        assert row.to_dict() == pytest.approx(g.guard_bar(bins, ts.date()))


def test_guard_frame_rules_on_the_mixed_day():
    frame = g.guard_frame(_mixed_bins())
    assert frame.loc[pd.Timestamp(PREV)].to_dict() == FLAT_GUARD
    assert frame.loc[pd.Timestamp(DAY)].to_dict() == {
        "Open": 100.0, "High": 103.0, "Low": 97.0, "Close": 101.0, "Volume": 32000.0}
    assert frame.loc[pd.Timestamp(FRI), "Close"] == 100.0           # last body Close, no cross
    early = frame.loc[pd.Timestamp(EARLY)]
    assert (early["Close"], early["Low"]) == (99.0, 99.0)


def test_guard_frame_is_the_same_on_a_utc_index():
    bins = _mixed_bins()
    pd.testing.assert_frame_equal(g.guard_frame(bins.tz_convert("UTC")), g.guard_frame(bins))


@pytest.mark.parametrize("bins", [None, _bins().iloc[:0], _bins(MON, start="04:00", end="09:00")])
def test_guard_frame_without_a_regular_bin_is_empty(bins):
    frame = g.guard_frame(bins)
    assert frame.empty and list(frame.columns) == list(g.FIELDS)


#: --- the provider rebuild (V266-13b) ---------------------------------------------

NOW = datetime(2026, 10, 16, 15, 0, tzinfo=timezone.utc)      # Fri 11:00 ET


def _raw_day(day, **values):
    """One raw daily bar stamped 00:00 New York (04:00Z in October)."""
    bar = {"o": 100.0, "h": 100.5, "l": 99.5, "c": 100.0, "v": 32000.0, **values}
    return {"t": f"{day}T04:00:00Z", **bar}


def _raw_bins(frame):
    return [{"t": ts.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ"), "o": r.Open,
             "h": r.High, "l": r.Low, "c": r.Close, "v": r.Volume} for ts, r in frame.iterrows()]


class _Client:
    """Answers a daily request with ``daily`` and a 30-minute one with ``bins``."""
    def __init__(self, daily, bins):
        self.daily, self.bins, self.requests = daily, bins, []

    def get_stock_bars(self, req):
        self.requests.append(req)
        return self.daily if str(req.timeframe) == "1Day" else self.bins


def _prov(client):
    return ap.AlpacaProvider("k", "s", "iex", client=client, now=lambda: NOW)


@pytest.fixture
def rebuild(monkeypatch):
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", "rebuild", raising=False)


def _leaky(**daily):
    """DAY's bins with a night High and evening volume, and a provider bar
    that took both (High 110, Volume 40000)."""
    bins = _set(_set(_bins(DAY), "02:00", High=110.0), "21:00", Volume=8000.0)
    vendor = {"o": 99.9, "h": 110.0, "c": 100.02, "v": 40000.0, **daily}
    return _Client({"AAPL": [_raw_day(DAY, **vendor)]}, {"AAPL": _raw_bins(bins)})


def test_provider_mode_serves_the_vendor_bar_with_one_request(monkeypatch):
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", "provider", raising=False)
    c = _leaky()
    df = _prov(c).daily_bars(["AAPL"], "1mo")["AAPL"]
    assert df.loc[pd.Timestamp(DAY), "High"] == 110.0 and len(c.requests) == 1
    assert base.BAR_BASIS_ATTR not in df.attrs


def test_rebuild_takes_ohl_from_rth_bins_and_volume_from_the_day_session(rebuild):
    c = _leaky()
    df = _prov(c).daily_bars(["AAPL"], "1mo")["AAPL"]
    assert df.loc[pd.Timestamp(DAY)].to_dict() == {
        "Open": 100.0, "High": 100.5, "Low": 99.5, "Close": 100.02, "Volume": 32000.0}
    assert df.attrs == {"bar_basis": "alpaca-rth", "close_approx": ()}
    daily_req, bins_req = c.requests
    assert str(daily_req.timeframe) == "1Day" and str(bins_req.timeframe) == "30Min"
    assert {str(r.feed.value) for r in c.requests} == {"sip"}
    assert {str(r.adjustment.value) for r in c.requests} == {"all"}


def test_a_close_outside_the_rth_range_takes_the_cross_and_is_flagged(rebuild, caplog):
    caplog.set_level(logging.INFO, logger=ap.__name__)
    df = _prov(_leaky(c=104.0)).daily_bars(["AAPL"], "1mo")["AAPL"]
    assert df.loc[pd.Timestamp(DAY), "Close"] == 100.0           # the 16:00 bin's Open
    assert df.attrs["close_approx"] == ("2026-10-15",)
    assert "rth rebuild AAPL: close_approx on 1 day(s), last 2026-10-15" in caplog.messages


def test_a_close_just_past_the_high_is_kept_and_widens_the_high(rebuild):
    df = _prov(_leaky(c=100.53)).daily_bars(["AAPL"], "1mo")["AAPL"]   # tolerance 0.05025
    row = df.loc[pd.Timestamp(DAY)]
    assert (row["Close"], row["High"]) == (100.53, 100.53) and df.attrs["close_approx"] == ()


def test_days_and_tickers_without_regular_bins_are_absent(rebuild):
    bins = pd.concat([_bins(PREV, start="04:00", end="09:00"), _bins(DAY)])
    c = _Client({"AAPL": [_raw_day(PREV), _raw_day(DAY)], "MSFT": [_raw_day(DAY)]},
                {"AAPL": _raw_bins(bins)})
    out = _prov(c).daily_bars(["AAPL", "MSFT"], "1mo")
    assert set(out) == {"AAPL"} and [ts.date() for ts in out["AAPL"].index] == [DAY]


def test_daily_bars_between_rebuilds_with_the_requested_adjustment(rebuild):
    c = _leaky()
    out = _prov(c).daily_bars_between(["AAPL"], DAY, DAY, adjustment=ap.Adjustment.RAW)
    assert out["AAPL"].attrs["bar_basis"] == "alpaca-rth"
    assert out["AAPL"].loc[pd.Timestamp(DAY), "High"] == 100.5
    assert {str(r.adjustment.value) for r in c.requests} == {"raw"}
    assert c.requests[1].start == datetime(2026, 10, 15, 0, 0)    # 20:00 ET the evening before


def test_the_switch_is_read_on_every_call(monkeypatch):
    prov = _prov(_leaky())
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", "provider", raising=False)
    assert base.BAR_BASIS_ATTR not in prov.daily_bars(["AAPL"], "1mo")["AAPL"].attrs
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", "rebuild", raising=False)
    assert prov.daily_bars(["AAPL"], "1mo")["AAPL"].attrs["bar_basis"] == "alpaca-rth"


def test_symbols_per_request_counts_the_bins_under_rebuild(monkeypatch):
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", "provider", raising=False)
    assert ap.symbols_per_request("2y", NOW) == 19                    # unchanged
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", "rebuild", raising=False)
    assert ap.symbols_per_request("10y", NOW) == 1
    assert ap.symbols_per_request("1mo", NOW) == 6                   # (21 + 10) * 48 = 1488 rows


def test_router_between_batches_count_the_bins_under_rebuild(enabled, monkeypatch):
    _use(monkeypatch, FakeProvider(daily={"AAPL"}))
    seen = []
    monkeypatch.setattr(router, "_attempt_many",
                        lambda method, batches, *args: seen.append(batches) or [])
    tickers = [f"T{chr(65 + i // 26)}{chr(65 + i % 26)}" for i in range(120)]
    start, end = date(2026, 9, 16), date(2026, 10, 16)               # 30 days
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", "provider", raising=False)
    router.daily_bars_between(tickers, start, end)
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", "rebuild", raising=False)
    router.daily_bars_between(tickers, start, end)
    plain, rebuilt = seen
    assert len(plain) == 1 and len(plain[0]) == 120
    assert max(len(b) for b in rebuilt) == ap.ROWS_PER_PAGE // ap.rows_per_symbol(30)
    assert sum(len(b) for b in rebuilt) == 120
