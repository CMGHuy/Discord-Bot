"""v250 (spec § B2, § B7): request bodies Phase B also prebuilds, moved unchanged from
the admin routes (the refresher may not import ``swingbot.admin``). Scope and first reads
arrive as arguments; routes validate parameters, V250-12's registry builds from here.
Nothing here imports the admin package or the refresher."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from swingbot.core.analytics import page_bodies
from swingbot.core.analytics.scope import BookScope, closed_only, echo, select
from swingbot.core.tracking.performance import TradeLog

#: by-dimension's rate fields, in body order: key -> `metrics` function name.
_RATES: tuple[tuple[str, str], ...] = (
    ("exp_r", "expectancy_r"), ("win_rate", "win_rate"), ("profit_factor", "profit_factor"),
    ("avg_win_r", "avg_win_r"), ("avg_loss_r", "avg_loss_r"),
)


def _book(all_raw: list[dict] | None) -> list[dict]:
    """The caller's already-read book, else every trade in every ledger."""
    return page_bodies._all_trades(TradeLog()) if all_raw is None else all_raw


def soak_for(strategy: str, plans: list) -> tuple[dict, Any]:
    """The strategy's soak verdict and badge over the regular strategy plans in ``plans``."""
    from swingbot.core.backtesting.registry import get_badge
    from swingbot.core.edge.strategy_soak import soak_verdict
    from swingbot.core.tracking.origin import is_regular
    picked = [plan for plan in plans
              if plan.source == "strategy" and plan.strategy == strategy and is_regular(plan)]
    badge = get_badge("strategy", strategy)
    return soak_verdict(picked, badge), badge


def _plans_once(plans: list | None) -> Callable[[], list]:
    """``plans``, else ``PlanStore().all()`` read on first call only (V250-3)."""
    box: list[list] = [] if plans is None else [plans]

    def load() -> list:
        if not box:
            from swingbot.core.planning.plan_store import PlanStore
            box.append(PlanStore().all())
        return box[0]

    return load


def _dimension_groups(scoped: list[dict], dim: str) -> dict:
    from swingbot.core.analytics.aggregate import group_by
    from swingbot.core.market.strategy_types import HORIZONS
    from swingbot.core.tracking.performance import primary_strategy_label
    if dim == "strategy":            # the real per-trade label, as before
        groups: dict[str, list[dict]] = {}
        for t in scoped:
            groups.setdefault(primary_strategy_label(t), []).append(t)
        return groups
    if dim == "horizon":
        return {k: v for k, v in group_by(scoped, dim).items() if k in HORIZONS}
    return group_by(scoped, dim)


def _dimension_keys(groups: dict, dim: str) -> list:
    from swingbot.core.market.strategy_types import HORIZONS
    if dim == "horizon":
        order = {h: i for i, h in enumerate(HORIZONS)}
        return sorted(groups, key=lambda k: order.get(k, len(order)))
    if dim == "month":
        return sorted(groups)
    return sorted(groups, key=lambda k: (-len(groups[k]), str(k)))


def _status_count(trades: list[dict], status: str) -> int:
    return sum(1 for t in trades if t.get("status") == status)


def _rates(trades: list[dict]) -> dict:
    """The `_RATES` fields, all None under the cell floor."""
    from swingbot.core.analytics import metrics as m
    from swingbot.core.analytics.aggregate import MIN_CELL_N
    thin = len(trades) < MIN_CELL_N
    return {field: None if thin else getattr(m, fn)(trades) for field, fn in _RATES}


def _dimension_row(key, trades: list[dict]) -> dict:
    from swingbot.core.analytics import metrics as m
    from swingbot.core.analytics.risk_metrics import max_drawdown_r
    ordered = sorted(trades, key=lambda t: t.get("closed_at") or "")
    rs = [r for t in ordered if (r := m.r_multiple(t)) is not None]
    return {
        "key": str(key), "n": len(trades),
        "wins": _status_count(trades, "win"),
        "losses": _status_count(trades, "loss"),
        **_rates(trades),
        "total_r": (round(sum(rs), 4) if rs else None),
        "total_pnl": round(sum(float(t.get("realized_pnl_amount") or 0.0) for t in trades), 2),
        "max_drawdown_r": max_drawdown_r(rs),
    }


def _soak_cell(strategy: str, plans: list) -> dict | None:
    verdict, _ = soak_for(strategy, plans)
    return {"pass": verdict["pass"], "n_closed": verdict["n_closed"],
            "clauses": verdict["clauses"]} if verdict["n_closed"] else None


def by_dimension_body(scope: BookScope, dim: str, *, all_raw: list[dict] | None = None,
                      plans: list | None = None) -> dict:
    """``/analytics/by-dimension``'s body (the route's docstring states the contract)."""
    from swingbot.core.analytics.aggregate import DIMENSIONS
    if dim not in DIMENSIONS:
        raise ValueError(f"dim must be one of {list(DIMENSIONS)}, got {dim!r}")
    return dimension_body(scoped_closed(scope, all_raw=all_raw), scope, dim, plans=plans)


def scoped_closed(scope: BookScope, *, all_raw: list[dict] | None = None) -> list[dict]:
    """The scoped closed trades in the account currency (v249: loaded once per ``dims=`` request)."""
    return select(page_bodies.to_account_currency(closed_only(_book(all_raw))), scope)


def dimension_body(scoped: list[dict], scope: BookScope, dim: str, *,
                   plans: list | None = None) -> dict:
    """One dimension's body over already-scoped trades: ``?dim=`` and each ``?dims=`` block alike."""
    from swingbot.core.analytics.aggregate import MIN_CELL_N
    from swingbot.core.backtesting.registry import get_badge
    groups = _dimension_groups(scoped, dim)
    load_plans = _plans_once(plans)
    rows = []
    for key in _dimension_keys(groups, dim):
        row = _dimension_row(key, groups[key])
        if dim == "strategy":
            row["badge"] = get_badge("strategy", key).status
            row["soak"] = _soak_cell(key, load_plans())
        rows.append(row)
    dated = [t["closed_at"][:10] for trades in groups.values() for t in trades if t.get("closed_at")]
    return {"rows": rows, "as_of": max(dated) if dated else None,
            "min_cell_n": MIN_CELL_N, "fx_missing_count": page_bodies.missing_count(scoped),
            **echo(scope, len(scoped))}


def _heat_cell(trades: list[dict]) -> dict:
    from swingbot.core.analytics import metrics as m
    from swingbot.core.analytics.aggregate import MIN_CELL_N
    thin = len(trades) < MIN_CELL_N
    return {"n": len(trades),
            "exp_r": None if thin else m.expectancy_r(trades),
            "win_rate": None if thin else m.win_rate(trades)}


def _by_strategy(scoped: list[dict]) -> dict[str, list[dict]]:
    from swingbot.core.market.strategy_types import HORIZONS
    from swingbot.core.tracking.performance import primary_strategy_label
    by_strategy: dict[str, list[dict]] = {}
    for trade in scoped:
        if trade.get("horizon_key") in HORIZONS:
            by_strategy.setdefault(primary_strategy_label(trade), []).append(trade)
    return by_strategy


def _in_column(trades: list[dict], horizon: str) -> list[dict]:
    return [trade for trade in trades if trade.get("horizon_key") == horizon]


def _folded(by_strategy: dict[str, list[dict]], fat: list[str], cols: list[str]) -> dict:
    names = [strategy for strategy in by_strategy if strategy not in fat]
    trades = [trade for strategy in names for trade in by_strategy[strategy]]
    return {"n_strategies": len(names),
            "cells": [{"c": column, **_heat_cell(_in_column(trades, horizon))}
                      for column, horizon in enumerate(cols)]}


def heat_grid_body(scope: BookScope, *, all_raw: list[dict] | None = None) -> dict:
    """``/analytics/heat-grid``'s body (the route's docstring states the contract)."""
    from swingbot.core.analytics.aggregate import MIN_CELL_N
    from swingbot.core.market.strategy_types import live_horizons
    scoped = select(closed_only(_book(all_raw)), scope)
    cols = list(live_horizons())
    by_strategy = _by_strategy(scoped)
    fat = sorted((s for s, trades in by_strategy.items() if len(trades) >= MIN_CELL_N),
                 key=lambda s: (-len(by_strategy[s]), s))
    cells = [{"r": row, "c": column, **_heat_cell(_in_column(by_strategy[strategy], horizon))}
             for row, strategy in enumerate(fat) for column, horizon in enumerate(cols)]
    return {"rows": fat, "cols": cols, "cells": cells,
            "folded": _folded(by_strategy, fat, cols), "min_cell_n": MIN_CELL_N,
            **echo(scope, len(scoped))}


def variance_band_body(*, all_raw: list[dict] | None = None) -> dict:
    """``/analytics/variance-band``'s body (v175): the whole closed book, every ledger, no
    scope -- the band does not follow the Analytics scope bar."""
    from swingbot.core.analytics import variance_band as vb
    return vb.variance_band(closed_only(_book(all_raw)))


def exit_quality_body(scope: BookScope | None = None, *, all_raw: list[dict] | None = None) -> dict:
    """``/analytics/exit-quality``'s body (spec v94 D8; the route's docstring states the
    contract). No scope = the default view, ``BookScope()``."""
    from swingbot.core.analytics import exit_quality as eq
    from swingbot.core.analytics import metrics as m
    from swingbot.core.analytics.aggregate import MIN_CELL_N
    from swingbot.core.analytics.journal import JournalStore
    from swingbot.core.tracking.origin import ALL
    scope = BookScope() if scope is None else scope
    scoped = select(closed_only(_book(all_raw)), scope)
    # The strip plot needs observations, not only the two aggregates in
    # hold_by_outcome.  Keep the same scoped population and cap the payload
    # so a long-lived book cannot turn an analytics view into a bulk export.
    hold_points = [
        {"outcome": m.resolve_outcome(trade), "days": round(days, 4)}
        for trade in scoped
        if (days := m._holding_days(trade)) is not None
    ][:2000]
    ids = {trade.get("id") for trade in scoped}
    entries = [entry for entry in JournalStore().entries(cohort=ALL) if entry.get("trade_id") in ids]
    # v228: short holds measured on daily bars overstate MFE/MAE; the
    # aggregates use trusted entries only and the excursion block says how
    # many were left out. Coverage keeps describing every scoped entry.
    trusted = [entry for entry in entries if eq.is_trusted(entry)]
    return {"exit_reasons": m.exit_reason_split(scoped),
            "unmapped_reasons": m.unmapped_exit_reasons(scoped),
            "hold_by_outcome": m.hold_by_outcome(scoped),
            "hold_points": hold_points,
            "efficiency": eq.efficiency_histogram(trusted),
            "mae": eq.mae_histogram(trusted),
            "scatter": eq.mfe_mae_points(trusted),
            "coverage": eq.coverage(entries),
            "excursion": eq.excursion_summary(entries),
            "min_cell_n": MIN_CELL_N,
            **echo(scope, len(scoped))}


def bar_loader(ticker: str):
    """Daily bars for cancel-precision's replay (v188): ``daily_delta.read_daily``, which
    follows the scan's Alpaca/yfinance basis; spot metals have no file."""
    from swingbot.core.marketdata import daily_delta, spot_metals
    if spot_metals.is_spot_metal(ticker):
        return None
    return daily_delta.read_daily(ticker)


def cancel_precision_body(*, generated_at: str, plans: list[dict] | None = None,
                          loader: Callable | None = None) -> dict:
    """``/cancel-precision``'s body (v188). ``plans`` defaults to ``PlanStore().records()``
    and ``loader`` to ``bar_loader``; the admin route passes its patchable seams."""
    from swingbot.core.analytics.cancel_precision import precision_payload
    if plans is None:
        from swingbot.core.planning.plan_store import PlanStore
        plans = PlanStore().records()
    return precision_payload(plans, bar_loader if loader is None else loader,
                             generated_at=generated_at)
