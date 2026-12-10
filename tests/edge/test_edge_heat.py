import datetime as dt

import pytest

from swingbot.core.edge.heat import heat_check, open_heat, trade_risk_pct

BALANCE = 10_000.0


def _trade(entry, stop, shares):
    return {"entry": entry, "stop_loss": stop, "shares": shares}


def test_trade_risk_pct_from_prices():
    # (100-98) * 100 shares = $200 = 2% of 10k
    assert trade_risk_pct(_trade(100.0, 98.0, 100), BALANCE) == pytest.approx(2.0)


def test_trade_risk_pct_prefers_recorded_value():
    assert trade_risk_pct({"risk_pct": 1.5}, BALANCE) == 1.5


def test_open_heat_sums():
    trades = [_trade(100.0, 98.0, 100)] * 3   # 3 x 2%
    assert open_heat(trades, BALANCE) == pytest.approx(6.0)


@pytest.mark.parametrize(("open_trades", "allowed", "remaining"), [
    pytest.param(3, False, 0.0, id="blocks_at_cap"),   # 3 x 2% = 6% open, at the 6% cap
    pytest.param(2, True, 2.0, id="closing_one_frees_heat"),   # 4% open
])
def test_heat_check(open_trades, allowed, remaining):
    """Merged (v268) from test_heat_check_blocks_at_cap and test_closing_one_frees_heat."""
    trades = [_trade(100.0, 98.0, 100)] * open_trades
    chk = heat_check(trades, BALANCE, candidate_risk_pct=1.0, cap_pct=6.0)
    assert chk["allowed"] is allowed
    assert chk["remaining"] == pytest.approx(remaining)


def test_horizon_capacity():
    from swingbot.core.edge.heat import horizon_check
    trades = [{"horizon_key": "4w"}] * 4 + [{"horizon_key": "2m"}]
    assert horizon_check(trades, "4w", max_per_horizon=4)["allowed"] is False
    assert horizon_check(trades, "2m", max_per_horizon=4)["allowed"] is True


def test_sector_heat_and_cap():
    from swingbot.core.edge.heat import sector_check, sector_heat
    sectors = {"AAA": "Energy", "BBB": "Energy", "CCC": "Utilities", "CAND": "Energy"}
    trades = [{"ticker": "AAA", "risk_pct": 2.0}, {"ticker": "BBB", "risk_pct": 1.0},
              {"ticker": "CCC", "risk_pct": 2.0}]
    heat = sector_heat(trades, BALANCE, sectors)
    assert heat["Energy"] == pytest.approx(3.0)
    chk = sector_check(trades, BALANCE, "CAND", 1.0, sectors, cap_pct=3.0)
    assert chk["allowed"] is False and chk["sector"] == "Energy"


def test_unknown_sector_never_blocks():
    from swingbot.core.edge.heat import sector_check
    chk = sector_check([], BALANCE, "MYSTERY", 1.0, sectors={}, cap_pct=3.0)
    assert chk["allowed"] is True


def test_portfolio_report_renders_every_section():
    from swingbot.commands.growth import portfolio_report
    state = {"open_heat": 4.5, "heat_cap": 6.0,
             "sector_heat": {"Energy": 3.0, "Tech": 1.5},
             "clusters": [["XOM", "CVX"]],
             "throttle_mult": 0.75, "paused": False,
             "kill": {"on": False, "reason": None},
             "growth": {"current_multiple": 1.32, "pct_to_target": 12.1}}
    out = portfolio_report(state)
    assert "+4.5% / +6.0%" in out
    assert "Energy" in out and "+3.0%" in out
    assert "XOM" in out and "CVX" in out
    assert "x0.75" in out
    assert "1.32x" in out


def test_portfolio_report_kill_state_prominent():
    from swingbot.commands.growth import portfolio_report
    state = {"open_heat": 0.0, "heat_cap": 6.0, "sector_heat": {}, "clusters": [],
             "throttle_mult": 0.0, "paused": True,
             "kill": {"on": True, "reason": "manual"}, "growth": {}}
    assert "KILL SWITCH ON" in portfolio_report(state)


def test_collect_portfolio_state_degrades_on_account_config_failure(monkeypatch):
    """An unavailable account leaves exposure unknown and preserves the report."""
    from swingbot.core.edge.portfolio_state import collect_portfolio_state
    from swingbot.core.planning import account as account_module

    def _boom():
        raise OSError("disk read failed")

    from swingbot.core.edge import throttle
    from swingbot.core.marketdata import universe
    from swingbot.core.tracking.performance import TradeLog

    monkeypatch.setattr(account_module, "load_account_config", _boom)
    monkeypatch.setattr(account_module, "get_balance_history_points", lambda: [])
    monkeypatch.setattr(TradeLog, "get_trades", lambda self, **kwargs: [])
    monkeypatch.setattr(universe, "sector_map", lambda name: {})
    monkeypatch.setattr(throttle, "kill_state", lambda: {"on": False, "reason": None})

    state = collect_portfolio_state()

    # Preserve the report without inventing measured exposure.
    assert isinstance(state, dict)
    assert state.get("growth") == {}
    assert state["open_heat"] is None
    assert state["sector_heat"] is None
    assert state["availability"]["heat"]["reason"] == "account_unavailable"


def test_weekly_risk_report_renders():
    from swingbot.commands.growth import weekly_risk_report
    out = weekly_risk_report({
        "heat_utilization_pct": 62.0,
        "biggest_cluster": ["NVDA", "AMD", "AVGO"],
        "throttle_activations": 1,
        "mc": {"max_dd_p95": 0.18, "p_ruin": 0.002, "p_10x": 0.11},
        "growth_delta": 0.014,
    })
    assert "62" in out and "NVDA" in out
    assert "p95 drawdown +18.0%" in out
    assert "+1.4%" in out


def test_collect_weekly_risk_stats_excludes_self_correlated_singleton(monkeypatch):
    """Task E53 review Finding (Important): _collect_weekly_risk_stats's
    biggest_cluster loop was missing the size->=2 filter that
    collect_portfolio_state (E52, core/edge/portfolio_state.py) has. correlation.cluster_exposure
    never excludes the candidate ticker from its own open_trades list, and
    returns_corr(df, df) (a ticker correlated with itself) always yields 1.0,
    which is > the 0.75 threshold once there are >=30 overlapping bars. With
    only a single open ticker (no other position to genuinely correlate
    against), the pre-fix loop produced a spurious singleton like ["AAPL"]
    instead of the correct empty result."""
    from tests.conftest import make_trend_df
    from swingbot.core.tracking import retrospective
    from swingbot.core.planning import account as account_module
    from swingbot.core.tracking.performance import TradeLog
    from swingbot.core.marketdata import universe
    from swingbot.core.marketdata import data as data_module

    df = make_trend_df(120, +0.20)  # >= MIN_OVERLAP_BARS(30) of valid price history

    monkeypatch.setattr(account_module, "load_account_config",
                         lambda: {"balance": 10_000.0, "base_balance": 10_000.0})
    monkeypatch.setattr(TradeLog, "get_trades",
                         lambda self, status=None, limit=None: [
                             {"ticker": "AAPL", "entry": 100.0, "stop_loss": 98.0, "shares": 10}
                         ])
    monkeypatch.setattr(universe, "sector_map", lambda universe_name: {})
    monkeypatch.setattr(data_module, "get_daily_data", lambda ticker: df)

    stats = retrospective._collect_weekly_risk_stats([], dt.date(2026, 7, 26))

    assert stats["biggest_cluster"] == []


def test_collect_weekly_risk_stats_excludes_uncorrelated_pair(monkeypatch):
    """Same finding as above, but with two open tickers whose price series
    are NOT correlated with each other (only self-correlated). Each
    candidate's own cluster_exposure call would spuriously include itself
    (corr(df, df) == 1.0); the fix must not let that self-match alone count
    as 'the biggest cluster' for either ticker."""
    from tests.conftest import make_trend_df
    from swingbot.core.tracking import retrospective
    from swingbot.core.planning import account as account_module
    from swingbot.core.tracking.performance import TradeLog
    from swingbot.core.marketdata import universe
    from swingbot.core.marketdata import data as data_module

    df_a = make_trend_df(120, +0.20, start_price=100.0)
    df_b = make_trend_df(120, -0.35, start_price=50.0, spread_pct=6.0)

    dfs = {"AAA": df_a, "BBB": df_b}
    trades = [
        {"ticker": "AAA", "entry": 100.0, "stop_loss": 98.0, "shares": 10},
        {"ticker": "BBB", "entry": 50.0, "stop_loss": 48.0, "shares": 10},
    ]

    monkeypatch.setattr(account_module, "load_account_config",
                         lambda: {"balance": 10_000.0, "base_balance": 10_000.0})
    monkeypatch.setattr(TradeLog, "get_trades",
                         lambda self, status=None, limit=None: trades)
    monkeypatch.setattr(universe, "sector_map", lambda universe_name: {})
    monkeypatch.setattr(data_module, "get_daily_data", lambda ticker: dfs[ticker])

    stats = retrospective._collect_weekly_risk_stats([], dt.date(2026, 7, 26))

    assert stats["biggest_cluster"] == []


def test_growth_command_reads_the_moved_collector():
    """v153 task P: one collector, re-exported under growth.py's old local name."""
    from swingbot.commands import growth
    from swingbot.core.edge import portfolio_state

    assert growth._collect_portfolio_state is portfolio_state.collect_portfolio_state


def test_admin_never_imports_the_growth_command_module():
    """v153 task P: the admin process reads the collector from core/edge,
    never from swingbot.commands.growth (a Discord command module)."""
    import ast
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[2] / "swingbot" / "admin"
    hits = []
    for path in sorted(root.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                names = {alias.name for alias in node.names}
                if node.module == "swingbot.commands.growth" or (
                        node.module == "swingbot.commands" and "growth" in names):
                    hits.append(f"{path.name}:{node.lineno}")
            elif isinstance(node, ast.Import):
                if any(alias.name == "swingbot.commands.growth" for alias in node.names):
                    hits.append(f"{path.name}:{node.lineno}")
    assert hits == []
