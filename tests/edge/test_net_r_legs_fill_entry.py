"""v267 § 6: net_r_legs prices the actual fill and a measured half-spread, risk stays planned."""
import pytest

from swingbot import config
from swingbot.core.edge.frictions import borrow_r, net_r_legs


@pytest.fixture(autouse=True)
def costs(monkeypatch):
    monkeypatch.setattr(config, "SLIPPAGE_BPS", 5.0, raising=False)
    monkeypatch.setattr(config, "COMMISSION_PER_TRADE", 1.0, raising=False)
    monkeypatch.setattr(config, "COMMISSION_RISK_BASIS", 100.0, raising=False)


def _leg(price, fraction=1.0, **kw):
    return {"fraction": fraction, "exit_price": price, "r": 0.0, **kw}


def test_without_the_new_arguments_the_value_is_unchanged():
    expected = (106.0 * (1 - 0.0005) - 100.0 * (1 + 0.0005)) / 3.0 - 0.02
    assert net_r_legs(100.0, 97.0, "long", [_leg(106.0)], days=4) == pytest.approx(expected, abs=1e-12)


def test_risk_stays_planned_when_the_fill_is_better():
    expected = (110.0 * (1 - 0.0005) - 98.0 * (1 + 0.0005)) / 5.0 - 0.02
    got = net_r_legs(100.0, 95.0, "bullish", [_leg(110.0)], days=1, fill_entry=98.0)
    assert got == pytest.approx(expected, abs=1e-12)


def test_a_leg_slippage_replaces_the_model_on_that_leg_only():
    legs = [_leg(110.0, 0.5, slippage_bps=1.0), _leg(105.0, 0.5)]
    expected = (0.5 * (110.0 * (1 - 0.0001) - 100.05) + 0.5 * (105.0 * (1 - 0.0005) - 100.05)) / 5.0 - 0.02
    assert net_r_legs(100.0, 95.0, "long", legs, days=1) == pytest.approx(expected, abs=1e-12)


def test_the_entry_slippage_replaces_the_model_on_the_entry():
    expected = (110.0 * (1 - 0.0005) - 100.0 * (1 + 0.0002)) / 5.0 - 0.02
    got = net_r_legs(100.0, 95.0, "long", [_leg(110.0)], days=1, entry_slippage_bps=2.0)
    assert got == pytest.approx(expected, abs=1e-12)


def test_a_gap_through_the_stop_books_below_minus_one_r():
    assert net_r_legs(100.0, 95.0, "long", [_leg(85.0)], days=1) < -3.0


def test_a_short_prices_its_fill_and_pays_borrow_on_it():
    expected = (102.0 * (1 - 0.0005) - 90.0 * (1 + 0.0005)) / 5.0 - 0.02 - borrow_r(102.0, 5.0, 10)
    got = net_r_legs(100.0, 105.0, "bearish", [_leg(90.0)], days=10, fill_entry=102.0)
    assert got == pytest.approx(expected, abs=1e-12)
