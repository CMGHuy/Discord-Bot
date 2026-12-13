"""v267 § 1/§ 2: minute-bar observations and fill prices outside regular."""
from __future__ import annotations

import datetime as dt

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.backtesting.instrument import fills
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.planning.ext_prints import (MINUTE_SOURCE, POLL_SOURCE, PrintObs,
                                               bar_observations, limit_fill_price,
                                               poll_observation, stop_fill_price)

NOW = dt.datetime(2026, 12, 7, 7, 14, tzinfo=dt.timezone.utc)
ENTRY, STOP, TARGET = 100.0, 95.0, 110.0
RISK = ENTRY - STOP


@pytest.fixture(autouse=True)
def _defaults(monkeypatch):
    monkeypatch.setattr(config, "EXT_PRINT_BAND_R", 0.10)
    monkeypatch.setattr(config, "EXT_QUOTE_MAX_AGE_S", 60)


def _bars(rows):
    index = pd.DatetimeIndex([NOW - dt.timedelta(minutes=len(rows) - i)
                              for i in range(len(rows))])
    return pd.DataFrame(rows, columns=["open", "high", "low", "close", "volume"],
                        index=index)


def _poll(price, quote=None):
    return poll_observation(price, NOW.isoformat(), quote, NOW)


def _bar_obs(price, bar_open):
    return PrintObs(price=price, at=NOW.isoformat(), source=MINUTE_SOURCE,
                    sampled=False, bar_open=bar_open)


# --- bar observations ---------------------------------------------------------

def test_no_bars_give_no_observations():
    assert bar_observations(None, "bullish") == []
    assert bar_observations(_bars([]), "bullish") == []


def test_each_bar_yields_the_adverse_extreme_first_for_a_long():
    obs = bar_observations(_bars([[100.5, 101.0, 99.0, 100.2, 10],
                                  [100.2, 100.8, 99.8, 100.4, 12]]), "bullish")
    assert [o.price for o in obs] == [99.0, 101.0, 99.8, 100.8]
    assert [o.bar_open for o in obs] == [100.5, 100.5, 100.2, 100.2]
    assert all(o.source == MINUTE_SOURCE and o.sampled is False for o in obs)
    assert obs[0].at < obs[2].at                      # time order kept


def test_each_bar_yields_the_high_first_for_a_short():
    obs = bar_observations(_bars([[100.5, 101.0, 99.0, 100.2, 10]]), "bearish")
    assert [o.price for o in obs] == [101.0, 99.0]


def test_rows_out_of_order_are_read_in_time_order():
    bars = _bars([[1.0, 1.0, 1.0, 1.0, 1], [2.0, 2.0, 2.0, 2.0, 1]]).iloc[::-1]
    assert [o.price for o in bar_observations(bars, "bullish")] == [1.0, 1.0, 2.0, 2.0]


def test_one_bar_touching_stop_and_target_reaches_the_stop_first():
    obs = bar_observations(_bars([[100.0, 111.0, 94.0, 105.0, 50]]), "bullish")
    first_hit = next(o for o in obs if fills.stop_reached(o.price, STOP, "bullish")
                     or o.price >= TARGET)
    assert first_hit.price == 94.0
    assert stop_fill_price(first_hit, STOP, "bullish") == STOP   # bar opened safe side


def test_a_bar_dipping_through_the_entry_and_recovering_fills_it():
    obs = bar_observations(_bars([[100.4, 100.6, 99.9, 100.5, 8]]), "bullish")
    hit = next(o for o in obs if fills.limit_through(o.price, ENTRY, "buy"))
    assert hit.price == 99.9
    assert limit_fill_price(hit, ENTRY, "buy", continuous=True) == ENTRY


# --- poll observations --------------------------------------------------------

def test_a_poll_observation_is_sampled_and_carries_the_quote():
    quote = QuoteDetail(symbol="AAPL", price=99.0, trade_at=NOW, bid=98.98, ask=99.02,
                        quote_at=NOW - dt.timedelta(seconds=4.04), source="alpaca")
    obs = _poll(99.0, quote)
    assert obs.sampled is True and obs.bar_open is None
    assert obs.source == "alpaca"
    assert obs.quote_age_s == 4.0
    assert obs.half_spread == pytest.approx(0.02)


def test_a_poll_without_a_quote_is_sourced_poll_and_has_no_spread():
    obs = _poll(99.0)
    assert (obs.source, obs.quote_age_s, obs.half_spread) == (POLL_SOURCE, None, None)


def test_a_stale_quote_keeps_its_age_but_gives_no_spread():
    quote = QuoteDetail(symbol="AAPL", price=99.0, trade_at=NOW, bid=98.98, ask=99.02,
                        quote_at=NOW - dt.timedelta(seconds=300), source="alpaca")
    obs = _poll(99.0, quote)
    assert obs.quote_age_s == 300.0 and obs.half_spread is None


# --- stop fill prices ---------------------------------------------------------

def test_a_bar_that_opened_beyond_the_stop_books_its_open():
    assert stop_fill_price(_bar_obs(84.0, bar_open=85.0), STOP, "bullish") == 85.0
    assert stop_fill_price(_bar_obs(106.0, bar_open=105.5), 105.0, "bearish") == 105.5


def test_a_sampled_print_three_atr_through_the_stop_books_the_print():
    """The poll_stop_fill regression: a poll above the stop at 02:13, then a print
    3 ATR below at 02:14, is a gap, not continuity -- R below -1."""
    price = stop_fill_price(_poll(85.0), STOP, "bullish")
    assert price == 85.0
    assert (price - ENTRY) / RISK < -1


def test_a_stop_never_books_better_than_the_stop():
    assert stop_fill_price(_poll(95.004), STOP, "bullish") == STOP
    assert stop_fill_price(_bar_obs(94.0, bar_open=96.0), STOP, "bullish") == STOP


def test_float_noise_at_the_stop_books_the_stop():
    assert stop_fill_price(_poll(STOP - 1e-9), STOP, "bullish") == STOP
    assert stop_fill_price(_bar_obs(94.0, bar_open=STOP - 1e-9), STOP, "bullish") == STOP


# --- limit fill prices (entry and target) -------------------------------------

def test_a_continuous_poll_through_the_limit_fills_at_the_limit():
    assert limit_fill_price(_poll(99.9), ENTRY, "buy", continuous=True) == ENTRY


def test_the_first_print_after_a_gap_below_a_buy_limit_fills_at_the_print():
    assert limit_fill_price(_poll(97.0), ENTRY, "buy", continuous=False) == 97.0


def test_a_gap_target_fills_at_the_better_print_for_a_sell():
    assert limit_fill_price(_poll(112.0), TARGET, "sell", continuous=False) == 112.0
    assert limit_fill_price(_poll(112.0), TARGET, "sell", continuous=True) == TARGET


def test_a_bar_that_opened_through_the_limit_fills_at_its_open():
    assert limit_fill_price(_bar_obs(96.5, bar_open=97.0), ENTRY, "buy", continuous=True) == 97.0
    assert limit_fill_price(_bar_obs(99.0, bar_open=100.5), ENTRY, "buy", continuous=False) == ENTRY


def test_a_limit_never_fills_worse_than_its_level():
    assert limit_fill_price(_poll(101.0), ENTRY, "buy", continuous=False) == ENTRY
    assert limit_fill_price(_poll(108.0), TARGET, "sell", continuous=False) == TARGET


def test_float_noise_at_the_limit_fills_at_the_limit():
    assert limit_fill_price(_poll(ENTRY - 1e-9), ENTRY, "buy", continuous=False) == ENTRY


def test_sub_dollar_limit_uses_the_fine_grid():
    assert limit_fill_price(_poll(0.4998), 0.5, "buy", continuous=False) == 0.4998


def test_unknown_side_raises():
    with pytest.raises(ValueError):
        limit_fill_price(_poll(99.0), ENTRY, "bullish", continuous=True)
