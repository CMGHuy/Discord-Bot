"""v266 V266-14/14b: the alpaca-rth cache basis (RTH_BAR_SOURCE=rebuild) in
daily_delta: its own folder, routing by the switch per call, frames never
crossing the two Alpaca caches, no guard screen for rebuilt bars, and one
full refetch on a switch (no overlap-mismatch storm)."""
import os
from datetime import date, datetime, timezone

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata import daily_delta as dd, data_store
from swingbot.core.marketdata.providers import router
from tests.marketdata.daily_fakes import PRICE, Market

T0, T1 = date(2026, 9, 30), date(2026, 10, 16)
RTH, ALL = dd.BASIS_ALPACA_RTH, dd.BASIS_ALPACA


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config, "ALPACA_ANCHOR_DATE", "2026-01-05")
    monkeypatch.setattr(config, "DELTA_WINDOW_MAX_DAYS", 30)
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    monkeypatch.setattr(config, "ALPACA_ENABLED", True)
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", "provider", raising=False)
    data_store.clear_normalized_frame_cache()


def _switch(monkeypatch, value):
    monkeypatch.setattr(config, "RTH_BAR_SOURCE", value, raising=False)


def _rebuilt(df):
    """A provider frame as the rebuild serves it: tagged, prices 1 % off the
    alpaca-all bars (so any cross-cache overlap check would mismatch)."""
    out = df.copy()
    out[PRICE] = out[PRICE] * 1.01
    out.attrs = {"source": "alpaca", "bar_basis": RTH, "close_approx": ()}
    return out


def test_basis_for_follows_the_switch_on_every_call(monkeypatch):
    assert dd.basis_for("AAPL") == ALL
    _switch(monkeypatch, "rebuild")
    assert dd.basis_for("AAPL") == RTH and dd.basis_for("SAP.DE") == dd.BASIS_YF
    monkeypatch.setattr(config, "ALPACA_ENABLED", False)
    assert dd.basis_for("AAPL") == dd.BASIS_YF


def test_alpaca_rth_has_its_own_folder_and_sidecar():
    assert data_store.ALPACA_RTH_DAILY_DIR == os.path.join("market_data", "daily_alpaca_rth")
    assert dd.cache_file("aapl", RTH) == os.path.join("market_data", "daily_alpaca_rth", "AAPL_daily.csv")
    assert dd.meta_path("AAPL", RTH).endswith(os.path.join("daily_alpaca_rth", "AAPL_daily.meta.json"))
    assert dd.cache_file("AAPL", ALL) == os.path.join("market_data", "daily_alpaca", "AAPL_daily.csv")


def test_frames_never_cross_the_two_alpaca_caches():
    plain = Market().frame(ALL, T1)
    rebuilt = _rebuilt(plain)
    with pytest.raises(ValueError, match="cannot be written to the alpaca-all cache"):
        dd.write_daily("AAPL", rebuilt, basis=ALL, full=True, today=T1)
    with pytest.raises(ValueError, match="cannot be written to the alpaca-rth cache"):
        dd.write_daily("AAPL", plain, basis=RTH, full=True, today=T1)
    with pytest.raises(ValueError, match="cannot be written to the alpaca-rth cache"):
        dd.write_daily("AAPL", Market().frame(dd.BASIS_YF, T1), basis=RTH, full=True, today=T1)
    out = dd.write_daily("AAPL", rebuilt, basis=RTH, full=True, today=T1)
    assert out.index.max() == pd.Timestamp("2026-10-15")
    assert dd.read_meta("AAPL", RTH).basis == RTH
    assert not os.path.exists(dd.cache_file("AAPL", ALL))


def test_provider_fetchers_keep_only_frames_of_the_asked_basis(monkeypatch):
    plain = Market().frame(ALL, T1)
    answer = {"AAPL": _rebuilt(plain), "MSFT": plain}
    monkeypatch.setattr(router, "daily_bars_between", lambda tickers, start, end: dict(answer))
    monkeypatch.setattr(router, "daily_bars", lambda tickers, period, yf_fetch: dict(answer))
    assert set(dd.provider_window(["AAPL", "MSFT"], T0, T1, RTH)) == {"AAPL"}
    assert set(dd.provider_window(["AAPL", "MSFT"], T0, T1, ALL)) == {"MSFT"}
    assert set(dd.provider_full(["AAPL", "MSFT"], RTH)) == {"AAPL"}
    assert set(dd.provider_full(["AAPL", "MSFT"], ALL)) == {"MSFT"}


def test_rebuilt_bars_are_never_guard_screened(monkeypatch):
    calls = []
    monkeypatch.setattr(router, "halfhour_bins", lambda tickers, start, end: calls.append(list(tickers)))
    now = datetime(2026, 10, 16, 21, 0, tzinfo=timezone.utc)        # Fri 17:00 ET: Oct 16 persistable
    plain = Market().frame(ALL, T1)
    dd.write_daily("AAPL", _rebuilt(plain), basis=RTH, full=True, now=now)
    assert calls == [] and dd.read_daily("AAPL", RTH).index.max() == pd.Timestamp(T1)
    dd.write_daily("AAPL", plain, basis=ALL, full=True, now=now)   # control: alpaca-all is screened
    assert calls == [["AAPL"]]
