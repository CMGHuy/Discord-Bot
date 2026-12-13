"""v267 § 2: the print filter and the confirmation count outside regular."""
from __future__ import annotations

import dataclasses
import datetime as dt

import pytest

from swingbot import config
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.planning import ext_prints, market_open
from swingbot.core.planning.ext_prints import (ACCEPT, CONFIRM, REJECT_NBBO, PrintObs,
                                               band, confirm_step, quote_verdict)

NOW = dt.datetime(2026, 12, 7, 7, 14, tzinfo=dt.timezone.utc)  # Monday 02:14 ET, overnight
R = 5.0  # planned risk per share: band = 0.10 * 5 = 0.50


@pytest.fixture(autouse=True)
def _defaults(monkeypatch):
    monkeypatch.setattr(config, "EXT_PRINT_BAND_R", 0.10)
    monkeypatch.setattr(config, "EXT_QUOTE_MAX_AGE_S", 60)


def _quote(bid=99.9, ask=100.1, age_s=5.0, source="alpaca"):
    at = NOW - dt.timedelta(seconds=age_s) if age_s is not None else None
    return QuoteDetail(symbol="AAPL", price=100.0, trade_at=at, bid=bid, ask=ask,
                       quote_at=at, source=source)


def test_print_obs_to_doc_carries_the_audit_keys_only():
    obs = PrintObs(price=94.2, at="2026-12-07T07:14:00+00:00", source="alpaca-1m",
                   sampled=False, bar_open=94.5, quote_age_s=3.0, half_spread=0.02)
    assert obs.to_doc() == {"price": 94.2, "at": "2026-12-07T07:14:00+00:00",
                            "source": "alpaca-1m", "sampled": False,
                            "quote_age_s": 3.0, "half_spread": 0.02}


def test_print_obs_defaults_and_is_frozen():
    obs = PrintObs(price=1.0, at="t", source="poll", sampled=True)
    assert (obs.bar_open, obs.quote_age_s, obs.half_spread) == (None, None, None)
    with pytest.raises(dataclasses.FrozenInstanceError):
        obs.price = 2.0


def test_band_is_the_r_fraction_or_one_tick():
    assert band(100.0, R) == pytest.approx(0.50)
    assert band(100.0, 0.05) == 0.01          # 0.005 < one cent
    assert band(0.50, 0.0001) == 0.0001       # sub-dollar grid
    assert band(100.0, 0.0) == 0.01
    assert band(100.0, None) == 0.01


def test_band_follows_the_hot_reloaded_setting(monkeypatch):
    monkeypatch.setattr(config, "EXT_PRINT_BAND_R", 0.2)
    assert band(100.0, R) == pytest.approx(1.0)


@pytest.mark.parametrize("price", [99.9, 100.0, 100.1, 99.41, 100.59])
def test_a_print_inside_the_widened_nbbo_is_accepted(price):
    assert quote_verdict(price, _quote(), NOW, R) == ACCEPT


@pytest.mark.parametrize("price", [99.39, 100.61, 88.0])
def test_a_bad_print_outside_the_widened_nbbo_is_rejected(price):
    assert quote_verdict(price, _quote(), NOW, R) == REJECT_NBBO


def test_a_real_gap_three_atr_through_the_stop_is_accepted():
    """The quote moved with the print: a valid gap, not a bad tick."""
    assert quote_verdict(85.0, _quote(bid=84.9, ask=85.1), NOW, R) == ACCEPT


def test_quote_age_at_the_limit_is_fresh_one_second_over_is_not():
    assert quote_verdict(100.0, _quote(age_s=60.0), NOW, R) == ACCEPT
    assert quote_verdict(100.0, _quote(age_s=61.0), NOW, R) == CONFIRM


def test_quote_age_limit_follows_the_hot_reloaded_setting(monkeypatch):
    monkeypatch.setattr(config, "EXT_QUOTE_MAX_AGE_S", 120)
    assert quote_verdict(100.0, _quote(age_s=90.0), NOW, R) == ACCEPT


def test_a_slightly_future_quote_counts_as_fresh():
    assert quote_verdict(100.0, _quote(age_s=-2.0), NOW, R) == ACCEPT


@pytest.mark.parametrize("quote", [
    None,
    "no_bid", "no_ask", "no_stamp",
])
def test_no_usable_quote_needs_confirmation(quote):
    built = {None: None,
             "no_bid": _quote(bid=None), "no_ask": _quote(ask=None),
             "no_stamp": _quote(age_s=None)}[quote]
    assert quote_verdict(88.0, built, NOW, R) == CONFIRM


@pytest.mark.parametrize("bid, ask", [(100.1, 99.9), (100.0, 100.0), (0.0, 100.1)])
def test_crossed_or_empty_quote_needs_confirmation(bid, ask):
    """Index Review Focus 3: crossed, zero-width or zero-bid reads as no quote."""
    assert quote_verdict(100.0, _quote(bid=bid, ask=ask), NOW, R) == CONFIRM


def _naive_quote():
    at = (NOW - dt.timedelta(seconds=5)).replace(tzinfo=None)
    return QuoteDetail(symbol="AAPL", price=100.0, trade_at=at, bid=99.9, ask=100.1,
                       quote_at=at, source="alpaca")


def test_a_naive_quote_stamp_needs_confirmation_and_does_not_raise():
    """A quote_at without a timezone cannot be aged against an aware now: not fresh."""
    assert ext_prints._quote_age_s(_naive_quote(), NOW) is None
    assert ext_prints._usable_quote(_naive_quote(), NOW) is False
    assert quote_verdict(100.0, _naive_quote(), NOW, R) == CONFIRM


def test_quote_age_s_is_seconds_since_the_stamp_or_none():
    assert ext_prints._quote_age_s(_quote(age_s=7.5), NOW) == pytest.approx(7.5)
    assert ext_prints._quote_age_s(_quote(age_s=None), NOW) is None
    assert ext_prints._quote_age_s(None, NOW) is None


def test_confirm_step_needs_two_consecutive_polls():
    count, confirmed = confirm_step(0, True)
    assert (count, confirmed) == (1, False)       # one poll beyond: no fill
    assert confirm_step(count, True) == (2, True)  # two: confirmed
    assert confirm_step(2, True) == (3, True)      # stays confirmed


def test_confirm_step_resets_when_back_on_the_safe_side():
    assert confirm_step(1, False) == (0, False)
    assert confirm_step(5, False) == (0, False)


def test_confirm_step_reads_the_shared_constant(monkeypatch):
    monkeypatch.setattr(market_open, "PREMARKET_STOP_CONFIRM_POLLS", 3)
    assert confirm_step(1, True) == (2, False)
    assert confirm_step(2, True) == (3, True)


def test_module_is_pure():
    import inspect
    source = inspect.getsource(ext_prints)
    assert "plan_manager" not in source and "import logging" not in source
