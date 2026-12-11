import pytest

from tests.conftest import make_ohlcv
from swingbot.core.analytics.mfe_mae import compute_mfe_mae, excursion_prices


@pytest.mark.parametrize(("direction", "closes", "stop_loss", "exit_price"), [
    pytest.param("bullish", [100, 108, 98, 104], 96.0, 104.0, id="bullish_mfe_mae_and_exit_efficiency"),
    pytest.param("bearish", [100, 92, 102, 96], 104.0, 96.0, id="bearish_mirror"),
])
def test_mfe_mae_and_exit_efficiency(direction, closes, stop_loss, exit_price):
    """Merged (v268) from test_bullish_mfe_mae_and_exit_efficiency (flat bars put the swing
    high 108 and swing low 98 on separate bars) and test_bearish_mirror (the same figures
    mirrored for a short)."""
    # Flat bars (spread_pct=0.0) so High == Low == Close on every bar.
    # Bars: 2026-03-02..03-05 (bdate_range skips the weekend).
    df = make_ohlcv(closes, spread_pct=0.0, start="2026-03-02")
    t = {"direction": direction, "entry": 100.0, "stop_loss": stop_loss, "exit_price": exit_price,
         "opened_at": "2026-03-02T15:00:00+00:00", "closed_at": "2026-03-05T15:00:00+00:00",
         "status": "win"}
    m = compute_mfe_mae(t, df)
    assert m["mfe_r"] == 2.0            # 8 of price move over risk 4
    assert m["mae_r"] == 0.5            # 2 of adverse move over risk 4
    assert m["exit_efficiency"] == 0.5  # realized r=1.0 of a 2.0R max move


def test_zero_risk_returns_none():
    df = make_ohlcv([100, 100], start="2026-03-02")
    t = {"entry": 100, "stop_loss": 100, "direction": "bullish",
         "opened_at": "2026-03-02T00:00:00+00:00", "closed_at": "2026-03-03T00:00:00+00:00"}
    assert compute_mfe_mae(t, df) is None


def test_missing_dates_or_empty_df_returns_none():
    from swingbot.core.analytics.mfe_mae import compute_mfe_mae as f
    df = make_ohlcv([100, 101], start="2026-03-02")
    t = {"entry": 100.0, "stop_loss": 96.0, "direction": "bullish"}  # no opened_at/closed_at
    assert f(t, df) is None
    assert f(dict(t, opened_at="2026-03-02T00:00:00+00:00",
                  closed_at="2026-03-03T00:00:00+00:00"), None) is None


def test_same_day_trade_with_nonmidnight_times():
    """Regression test for Bug #1: same-day trades with non-midnight times.
    Before the fix, the entry-day bar (indexed at midnight) would be excluded
    because the comparison would be 2026-03-02 00:00:00 >= 2026-03-02 15:00:00,
    which is False. This caused same-day trades to spuriously return None.

    With spread_pct=1.0, the bar has High/Low ±0.5% around the close, giving
    us measurable favorable/adverse movement on the single day."""
    df = make_ohlcv([100], spread_pct=1.0, start="2026-03-02")
    # For close=100, spread_pct=1.0: High=100.5, Low=99.5
    t = {
        "direction": "bullish",
        "entry": 100.0,
        "stop_loss": 99.0,
        "exit_price": 100.5,
        "opened_at": "2026-03-02T15:00:00+00:00",
        "closed_at": "2026-03-02T18:00:00+00:00",  # same day as opened_at
        "status": "win",
    }
    m = compute_mfe_mae(t, df)
    # After the fix, this should return a real result instead of None
    assert m is not None
    risk = 100.0 - 99.0  # 1.0
    assert m["mfe_r"] == 0.5  # (100.5 - 100) / 1.0
    assert m["mae_r"] == 0.5  # (100 - 99.5) / 1.0


def test_entry_day_bar_contains_price_extreme():
    """Regression test for Bug #1: entry-day bar contains the trade's real extreme.
    Create a scenario where the entry-day bar holds the trade's maximum (for bullish)
    or minimum (for bearish). Before the fix, the entry-day bar would be excluded
    from the slice, causing mfe_r to be understated."""
    # Bars: [100 (entry), 99, 101]
    # Trade opens at bar 1 (100), closes at bar 3 (101)
    # The real max is 101 on the close day, but the entry day itself is 100
    df = make_ohlcv([100, 99, 101], spread_pct=0.0, start="2026-03-02")
    t = {
        "direction": "bullish",
        "entry": 100.0,
        "stop_loss": 96.0,
        "exit_price": 101.0,
        "opened_at": "2026-03-02T10:00:00+00:00",
        "closed_at": "2026-03-04T14:00:00+00:00",
        "status": "win",
    }
    m = compute_mfe_mae(t, df)
    # After the fix, mfe_r should correctly reflect the maximum encountered
    assert m is not None
    # Max high across bars is 101, entry is 100, risk is 4
    assert m["mfe_r"] == 0.25  # (101-100)/4
    # Min low across bars is 99, entry is 100, risk is 4
    assert m["mae_r"] == 0.25  # (100-99)/4


@pytest.mark.parametrize(("entry", "risk", "is_long", "mfe_r", "mae_r", "expected"), [
    pytest.param(100.0, 2.0, True, 2.0, 0.25, (104.0, 99.5), id="long"),
    pytest.param(100.0, 2.0, False, 2.0, 0.25, (96.0, 100.5), id="short_mirror"),
    pytest.param(142.1, 4.3, True, 0.0, 0.0, (142.1, 142.1), id="zero_r_is_the_entry_price"),
])
def test_excursion_prices(entry, risk, is_long, mfe_r, mae_r, expected):
    """Merged (v268) from test_excursion_prices_long (entry 100, risk 2: +2R high is 104,
    a 0.25R adverse move is 99.5), test_excursion_prices_short_mirror and
    test_excursion_prices_zero_r_is_the_entry_price."""
    assert excursion_prices(entry, risk, is_long, mfe_r, mae_r) == expected


def test_excursion_prices_none_in_none_out():
    assert excursion_prices(100.0, 2.0, True, None, 0.5) == (None, 99.0)
    assert excursion_prices(100.0, 2.0, True, 1.0, None) == (102.0, None)
    assert excursion_prices(100.0, 2.0, True, None, None) == (None, None)


def test_excursion_prices_round_to_four_places():
    mfe, mae = excursion_prices(101.37, 1.234567, True, 1.3333, 0.1111)
    assert mfe == round(101.37 + 1.3333 * 1.234567, 4)
    assert mae == round(101.37 - 0.1111 * 1.234567, 4)


def test_compute_mfe_mae_keeps_its_three_key_contract():
    df = make_ohlcv([100, 108, 98, 104], spread_pct=0.0, start="2026-03-02")
    t = {"direction": "bullish", "entry": 100.0, "stop_loss": 96.0, "exit_price": 104.0,
         "opened_at": "2026-03-02T15:00:00+00:00", "closed_at": "2026-03-05T15:00:00+00:00",
         "status": "win"}
    assert set(compute_mfe_mae(t, df)) == {"mfe_r", "mae_r", "exit_efficiency"}
