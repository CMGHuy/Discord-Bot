"""v266 V266-13/13b: the bar-side kill switch RTH_BAR_SOURCE=rebuild -- the
switch itself, rth_guard.guard_frame (guard_bar for every day in one pass),
and the Alpaca provider building daily bars in the measured basis."""
from datetime import date

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata import rth_guard as g
from swingbot.core.marketdata.providers import base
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
