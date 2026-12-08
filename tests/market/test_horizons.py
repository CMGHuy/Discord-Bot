import numpy as np
import pytest

from swingbot.core.market import strategy_types as st
from swingbot.core.market.strategy_types import HORIZONS, horizon_order
from tests.helpers import make_ohlcv
from tests.horizon_iteration import ROOT, iterations, offenders

LEGACY = ("2w", "4w", "2m", "3m", "4m", "5m", "6m", "7m", "8m", "9m")

# Deliberate: an ORDER map (1w first is harmless), the MTF ladder (1w sits below
# 2w and never becomes anyone's "next horizon up"), and an analytics filter's
# accepted values (a real 1w trade must be filterable once one exists).
ALLOWED = {
    # v250 moved this body from the admin route into core/analytics/view_bodies.py.
    ("swingbot/core/analytics/view_bodies.py", "order = {h: i for i, h in enumerate(HORIZONS)}"),
    ("swingbot/core/market/mtf.py", "_LADDER = list(HORIZONS.keys())"),
    ("swingbot/core/analytics/scope.py", 'horizon=_choice(args, "horizon", tuple(HORIZONS), None),'),
}


def test_every_horizon_defines_an_rs_window():
    for key, settings in HORIZONS.items():
        assert "rs_window" in settings, f"{key} is missing rs_window"


def test_rs_windows_increase_with_horizon_length():
    """A 2w setup asks 'strong lately?'; a 9m setup asks 'strong for months?'.
    A laggard-over-6-months says little about a two-week swing.

    `rs_window` has no live consumer in production -- the scan gate runs the
    flat `RS_WINDOW=63` (edge/factors.py) for every horizon regardless of
    this table. These assertions guard the table's shape only;
    `scripts/backtest/measure_rs_gate_effect.py` consumes it for a
    secondary/non-primary measurement arm."""
    windows = [HORIZONS[k]["rs_window"] for k in HORIZONS]
    assert windows == sorted(windows)


def test_shortest_and_longest_windows_are_sane():
    assert HORIZONS["2w"]["rs_window"] == 21      # ~1 trading month
    assert HORIZONS["9m"]["rs_window"] == 189     # ~9 trading months


def test_horizon_order_is_every_horizon_key_in_vocabulary_order():
    """Live loss watch rows sort by this; a masked key like 1w must stay in it."""
    assert horizon_order() == tuple(HORIZONS)
    assert "1w" in horizon_order()


def test_1w_values_are_the_spec_table():
    """From the v113 no-lift witness: the masked 1w horizon's spec-table values."""
    assert st.HORIZONS["1w"] == {
        "label": "3-7 day swing", "ema_fast": 5, "ema_slow": 8, "vwap_window": 5,
        "fib_lookback": 10, "sr_lookback": 5, "atr_stop_multiple": 1.5,
        "max_risk_pct": 2.0, "sr_stop_pct": 2.0, "sr_target_min_pct": 2.0,
        "sr_target_max_pct": 5.0, "max_holding_days": 7, "rs_window": 10,
        "min_reward_pct": 2.0,
    }
    assert st.MIN_BARS["1w"] == 20


def test_1w_is_first_and_the_legacy_order_is_unchanged():
    """From the v113 no-lift witness: 1w leads HORIZONS, is the only masked horizon, and the legacy order is unchanged."""
    assert list(st.HORIZONS)[0] == "1w"
    assert st.LEGACY_HORIZONS == LEGACY
    assert st.MASKED_BY_DEFAULT_HORIZONS == ("1w",)
    assert all("min_reward_pct" not in st.HORIZONS[hk] for hk in LEGACY)


def test_iteration_finder_catches_every_form(tmp_path):
    """From the v113 no-lift witness: the HORIZONS-iteration finder behind the no-iteration guards catches every form."""
    source = "\n".join([
        "a = [k for k in HORIZONS]",
        "for k, h in HORIZONS.items(): pass",
        "b = list(HORIZONS.keys())",
        "c = {'all', *HORIZONS.keys()}",
        "d = len(HORIZONS)",
        "e = HORIZONS['2w']",
        "f = 'x' in HORIZONS",
        "g = {k: v for k, v in other.items() if k in HORIZONS}",
    ])
    path = tmp_path / "probe.py"
    path.write_text(source, encoding="utf-8")
    assert [n for n, _ in iterations(path)] == [1, 2, 3, 4, 5]


def _package_files():
    files = sorted((ROOT / "swingbot").rglob("*.py")) + [ROOT / "bot.py", ROOT / "admin_ui.py"]
    return [f for f in files if f.name != "strategy_types.py"]


def test_no_swingbot_code_iterates_horizons():
    """From the v113 no-lift witness: no swingbot/ code iterates HORIZONS (which holds masked 1w)."""
    assert offenders(_package_files(), ALLOWED) == []


def test_slash_horizon_choices_are_the_live_vocabulary():
    """From the v113 no-lift witness: the slash-command horizon choices are the legacy vocabulary."""
    from swingbot.commands import slash
    assert [choice.value for choice in slash.HORIZON_CHOICES] == [*st.LEGACY_HORIZONS, "all"]


def test_evaluate_all_never_reports_1w():
    """From the v113 no-lift witness: evaluate_all never reports the masked 1w horizon."""
    from swingbot.core.market.strategy import evaluate_all
    rng = np.random.default_rng(7)
    df = make_ohlcv(100 * np.cumprod(1 + rng.normal(0.0005, 0.015, 420)))
    assert "1w" not in {result.horizon_key for result in evaluate_all("X", df)}


def test_arm_producer_vocabulary_stays_legacy():
    """From the v113 no-lift witness: the arms harness walks the legacy horizons only."""
    from swingbot.core.backtesting.arms import windows
    assert windows.ALL_HORIZONS == st.LEGACY_HORIZONS
