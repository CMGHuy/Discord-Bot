"""v250 V250-1: the routes v250 touches, the book their goldens are recorded from, and masks.

Recorded ONCE from the unchanged tree (ADMIN_PERF_RECORD=1). Every later v250 task keeps
these bodies byte-identical except BAND_EDGE_POINTERS (resampled band edges, spec § B6
Resampling) and CLOCK_POINTERS (wall-clock fields a stored view replaces with its build
time, spec § B1). A pointer segment `*` matches every key of a dict or index of a list.
A failing golden means the code is fixed, never the golden."""
from __future__ import annotations

import datetime as _dt
import importlib
import sys
from decimal import Decimal

import pytest

from swingbot.core.planning.plan_engine import PlanStatus, plan_to_dict, record_transition
from tests.admin_perf import golden_book as gb
from tests.helpers import make_ohlcv
from tests.planning.test_plan_engine_model import _plan as _model_plan
from tests.store_seed import seed_store

ANALYTICS_ENDPOINTS: dict[str, str] = {
    "analytics_performance": "/api/v1/analytics/performance",
    # The SPA's 30d preset on FROZEN_NOW (frontend analytics.store.ts presetRange: today - 29 days).
    "analytics_performance_30d": "/api/v1/analytics/performance?from=2026-10-06&to=2026-11-04",
    "analytics_equity_curve": "/api/v1/analytics/equity-curve",
    "analytics_by_dimension_strategy": "/api/v1/analytics/by-dimension?dim=strategy",
    "analytics_by_dimension_horizon": "/api/v1/analytics/by-dimension?dim=horizon",
    "analytics_by_dimension_direction": "/api/v1/analytics/by-dimension?dim=direction",
    "analytics_by_dimension_dow": "/api/v1/analytics/by-dimension?dim=dow",
    "analytics_heat_grid": "/api/v1/analytics/heat-grid",
    "analytics_strategies": "/api/v1/analytics/strategies",
    "analytics_calibration": "/api/v1/analytics/calibration",
    "analytics_exit_quality": "/api/v1/analytics/exit-quality",
    "analytics_partials": "/api/v1/analytics/partials",
    "analytics_override_fidelity": "/api/v1/analytics/override-fidelity",
    "analytics_variance_band": "/api/v1/analytics/variance-band",
    "cancel_precision": "/api/v1/cancel-precision",
    "equity_candles_mtm": "/api/v1/equity/candles?tf=1D&basis=mtm",
    "equity_candles_realized": "/api/v1/equity/candles?tf=1D&basis=realized",
}

_CI_FIELDS = ("precision_ci", "net_r_ci")
BAND_EDGE_POINTERS: dict[str, tuple[str, ...]] = {
    "analytics_variance_band": (
        "/horizons/*/run/p95_lo", "/horizons/*/run/p95_hi",
        "/horizons/*/drawdown/p95_lo", "/horizons/*/drawdown/p95_hi", "/expr/ci"),
    "cancel_precision": tuple(
        f"{block}/{field}" for block in ("/headline/*", "/baseline", "/cards/*", "/splits/*/*")
        for field in _CI_FIELDS),
}
CLOCK_POINTERS: dict[str, tuple[str, ...]] = {
    "cancel_precision": ("/generated_at",),
    "equity_candles_mtm": ("/as_of",),
    "equity_candles_realized": ("/as_of",),
}

#: golden_book's clock modules plus the routes only these goldens reach.
#: test_clock_modules_cover_every_clock_read names any module missing here.
ANALYTICS_CLOCK_MODULES: tuple[str, ...] = gb.CLOCK_MODULES + (
    "swingbot.admin.api_v1.analytics",
    "swingbot.admin.api_v1.cancel_precision",
    "swingbot.admin.api_v1.equity",
    "swingbot.core.backtesting.registry",       # badge evidence decay is age-based
)
#: Imported lazily by the routes; loaded before freezing so the probe sees their clock reads.
LAZY_MODULES: tuple[str, ...] = (
    "swingbot.core.analytics.cancel_precision", "swingbot.core.analytics.cancel_rows",
    "swingbot.core.analytics.variance_band", "swingbot.core.analytics.override_fidelity",
    "swingbot.core.analytics.override_verdict", "swingbot.core.analytics.override_io",
    "swingbot.core.analytics.partials", "swingbot.core.analytics.exit_quality",
    "swingbot.core.analytics.runner_path", "swingbot.core.tracking.equity",
    "swingbot.core.tracking.equity_candles",
)


# --- masks -------------------------------------------------------------------

def _children(prefix: str, node, part: str) -> list[tuple[str, object]]:
    if isinstance(node, dict):
        keys = list(node) if part == "*" else [part] if part in node else []
        return [(f"{prefix}/{key}", node[key]) for key in keys]
    if isinstance(node, list):
        wanted = range(len(node)) if part == "*" else (
            [int(part)] if part.isdigit() and int(part) < len(node) else [])
        return [(f"{prefix}/{index}", node[index]) for index in wanted]
    return []


def expand(payload, pattern: str) -> list[str]:
    """The concrete pointers ``pattern`` names in ``payload``; [] when none exists."""
    found: list[tuple[str, object]] = [("", payload)]
    for part in pattern.split("/")[1:]:
        found = [child for prefix, node in found for child in _children(prefix, node, part)]
    return [pointer for pointer, _ in found]


def masked(name: str, payload):
    """``payload`` with every band-edge and clock pointer of ``name`` replaced by gb.MASK."""
    patterns = BAND_EDGE_POINTERS.get(name, ()) + CLOCK_POINTERS.get(name, ())
    return gb.mask(payload, [p for pattern in patterns for p in expand(payload, pattern)])


# --- the book ------------------------------------------------------------------

_R_CYCLE = (1.5, -1.0, -1.0, 2.0, -1.0, 0.5)
FLAT = (100.0, 100.5, 99.5, 100.0)
TRIGGER = (104.0, 106.0, 104.0, 105.0)
STOP_HIT = (100.0, 101.0, 94.0, 95.0)
TP_HIT = (105.0, 121.0, 105.0, 120.0)
CANCELLED_N = 12
FILLED_WEEKS = (0, 3, 6, 9)


def variance_book(days: int = 130) -> list[dict]:
    """One closed trade per weekday from Mon 2026-01-05 (130 days = 26 ISO weeks),
    the shape of tests/admin/test_api_v1_analytics_variance_band.py `_book`."""
    out, day = [], _dt.date(2026, 1, 5)
    while len(out) < days:
        if day.weekday() < 5:
            i, r = len(out), _R_CYCLE[len(out) % len(_R_CYCLE)]
            out.append({"id": f"vb-t{i}", "ticker": "AAPL", "direction": "bullish",
                        "entry": 100.0, "stop_loss": 95.0, "exit_price": 100.0 + 5.0 * r,
                        "status": "win" if r > 0 else "loss",
                        "closed_at": f"{day.isoformat()}T15:00:00+00:00",
                        "plan_id": f"vb-p{i}", "shares": 10.0, "horizon_key": "4w", "ledger": "main"})
        day += _dt.timedelta(days=1)
    return out


def _uuid(kind: str, i: int) -> str:
    return f"{kind * 8}-{kind * 4}-4{kind * 3}-8{kind * 3}-{i:012d}"


def _monday(week: int) -> _dt.date:
    return _dt.date(2026, 8, 3) + _dt.timedelta(weeks=week)


def _stamp(day: _dt.date) -> str:
    return f"{day.isoformat()}T15:00:00+00:00"


def _base(plan_id: str, ticker: str, day: _dt.date, **extra):
    return _model_plan(plan_id=plan_id, ticker=ticker,
                       created_at=f"{(day - _dt.timedelta(days=1)).isoformat()}T08:00:00+00:00",
                       entry_type="stop_entry", trigger_price=105.0, stop_loss=95.0, tp1=120.0,
                       horizon_key="2w", **extra)


def _cancel_plan(i: int) -> dict:
    plan = _base(_uuid("c", i), f"CPC{i:02d}", _monday(i), stop_ceiling_pct=2.0)
    record_transition(plan, PlanStatus.CANCELLED, reason="invalidated" if i % 3 else "expired",
                      at=_stamp(_monday(i)))
    return plan_to_dict(plan)


def _filled_plan(week: int) -> dict:
    day = _monday(week)
    plan = _base(_uuid("f", week), f"CPF{week:02d}", day)
    record_transition(plan, PlanStatus.ACTIVE, at=_stamp(day))
    record_transition(plan, PlanStatus.CLOSED, reason="stop", at=_stamp(day + _dt.timedelta(days=2)))
    return plan_to_dict(plan)


def cancel_plans() -> list[dict]:
    """Twelve cancelled plans, one per ISO week from 2026-08-03, and four filled ones."""
    return [_cancel_plan(i) for i in range(CANCELLED_N)] + [_filled_plan(w) for w in FILLED_WEEKS]


def _frame(week: int, outcome):
    start = (_monday(week) - _dt.timedelta(days=4)).isoformat()      # the Thursday before
    return make_ohlcv([FLAT, FLAT, FLAT, TRIGGER, outcome] + [FLAT] * 9, start=start)


def cancel_bars() -> dict:
    """Cancel i was right (stop hit after the trigger) unless i % 4 == 1 (TP hit)."""
    frames = {f"CPC{i:02d}": _frame(i, TP_HIT if i % 4 == 1 else STOP_HIT) for i in range(CANCELLED_N)}
    frames.update({f"CPF{w:02d}": _frame(w, TP_HIT if w % 2 else STOP_HIT) for w in FILLED_WEEKS})
    return frames


def extra_trades() -> list[dict]:
    """Two closed trades under other strategies, so dim=strategy has three rows."""
    fib = gb._trade("v250-t7-fib-win", "AAPL", status="win", entry=100.0, shares=10,
                    closed_at="2026-10-28T15:00:00+00:00", exit_price=106.0, pnl=60.0)
    rsi = gb._trade("v250-t8-rsi-loss", "SAP.DE", status="loss", entry=200.0, shares=5,
                    closed_at="2026-10-30T15:00:00+00:00", exit_price=192.0, pnl=-40.0)
    return [{**fib, "strategy": "Fibonacci", "source": "strategy"},
            {**rsi, "strategy": "RSI", "source": "strategy", "horizon_key": "2w"}]


def equity_rows() -> list[dict]:
    def row(at: str, value: int, source: str = "live") -> dict:
        return {"at": at, "realized_balance": Decimal(value), "unrealized_pnl": Decimal(0),
                "equity": Decimal(value), "open_n": 0, "skipped_n": 0, "source": source,
                "kind": "point",
                "backfill_run": "r1@bars-asof-2026-10-30" if source == "backfill" else None}
    return [row("2026-10-30T13:30:00+00:00", 9900, "backfill"),
            row("2026-10-30T20:00:00+00:00", 9920, "backfill"),
            row("2026-11-02T14:35:00+00:00", 9950), row("2026-11-02T20:55:00+00:00", 10010),
            row("2026-11-03T14:35:00+00:00", 10020), row("2026-11-03T20:55:00+00:00", 10080)]


# --- fixtures --------------------------------------------------------------------

@pytest.fixture
def analytics_seed(golden_seed, monkeypatch, tmp_path):
    """golden_seed plus the v250 extras; the band routes see their own books."""
    from swingbot.admin.api_v1 import analytics, cancel_precision
    from swingbot.core.db.repositories.equity_samples import equity_samples_repo
    from swingbot.core.marketdata import data_store
    # A mounted, empty daily cache: the FX as-of date must not depend on the host's market_data/.
    (tmp_path / "market_data" / data_store.timeframe_name("daily")).mkdir(parents=True)
    monkeypatch.setattr(data_store, "DATA_DIR", str(tmp_path / "market_data"))
    seed_store("plans", gb.plans() + cancel_plans())
    seed_store("trades", gb.trades() + extra_trades())
    equity_samples_repo().upsert_many(equity_rows())
    frames = {**gb.bars(), **cancel_bars()}
    monkeypatch.setattr(cancel_precision, "_bar_loader", lambda ticker: frames.get(ticker))
    monkeypatch.setattr(analytics, "_closed_book", variance_book)
    cancel_precision.reset_memo()
    yield golden_seed
    cancel_precision.reset_memo()


def _load_lazy() -> None:
    for name in LAZY_MODULES:
        importlib.import_module(name)


@pytest.fixture
def analytics_clock(admin_app, monkeypatch):
    _load_lazy()
    gb.freeze(monkeypatch, [importlib.import_module(n) for n in ANALYTICS_CLOCK_MODULES])


@pytest.fixture
def analytics_probe_clock(admin_app, monkeypatch):
    _load_lazy()
    gb.freeze(monkeypatch, [m for n, m in list(sys.modules.items()) if n.startswith("swingbot.") and m])
    gb.CALLERS.clear()
