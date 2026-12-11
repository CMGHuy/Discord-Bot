"""v263 Part B: turn open trades and open plans into `WatchLevel` data.

The levels feed `stream_watch`, which never imports `planning`. A level only
wakes the existing monitors: the manager re-reads its own plans and quotes, so
a stale level costs at most one extra tick. Nothing here writes a trade or a
plan.

`mark_dirty` is called after a plan is stored (`scan_run._persist_plan_v2`)
and when the monitor closes or transitions anything (V263-18); the 60 s resync
in V263-19 catches the rest, admin-side writes included.
"""
from __future__ import annotations

import math
import threading

from swingbot.core.marketdata.asset_class import classify
from swingbot.core.marketdata.stream_watch import WatchLevel
from swingbot.core.planning.plan_types import PlanStatus, effective_stop

# Alpaca's IEX stream carries US stocks and ETFs only; the rest stays on the poll.
_STREAMABLE_CLASSES = ("equity", "etf")
_EXIT_SIDES = {"bullish": ("at_or_below", "at_or_above"),      # (stop, target)
               "bearish": ("at_or_above", "at_or_below")}
_ENTRY_SIDES = {("stop_entry", "bullish"): "at_or_above", ("stop_entry", "bearish"): "at_or_below",
                ("limit", "bullish"): "at_or_below", ("limit", "bearish"): "at_or_above"}
_EXIT_PRIORITY = 0
_ENTRY_PRIORITY = 1

_dirty_lock = threading.Lock()
_dirty = True  # so the first read after start-up loads the levels


def mark_dirty() -> None:
    global _dirty
    with _dirty_lock:
        _dirty = True


def take_dirty() -> bool:
    """Return the flag and clear it in one step."""
    global _dirty
    with _dirty_lock:
        flag, _dirty = _dirty, False
    return flag


def streamable(ticker: str) -> bool:
    return bool(ticker) and classify(ticker) in _STREAMABLE_CLASSES


def _positive(value) -> bool:
    return value is not None and math.isfinite(value) and value > 0


def _level(symbol: str, price, side: str, priority: int, prices: dict) -> WatchLevel | None:
    if not _positive(price):
        return None
    last = prices.get(symbol)
    distance = abs(last - price) / last * 100 if _positive(last) else math.inf
    return WatchLevel(symbol, price, side, priority, distance)


def _exit_levels(symbol: str, direction: str, stop, target, prices: dict) -> list:
    stop_side, target_side = _EXIT_SIDES[direction]
    return [_level(symbol, stop, stop_side, _EXIT_PRIORITY, prices),
            _level(symbol, target, target_side, _EXIT_PRIORITY, prices)]


def _plan_levels(plan, prices: dict) -> list:
    symbol = plan.ticker.upper()
    if plan.status == PlanStatus.PENDING:
        side = _ENTRY_SIDES.get((plan.entry_type, plan.direction))
        if side is None:  # market entry: no price to wait for
            return []
        return [_level(symbol, plan.trigger_price, side, _ENTRY_PRIORITY, prices)]
    target = {PlanStatus.ACTIVE: "tp1", PlanStatus.PARTIAL: "tp2"}.get(plan.status)
    if target is None:
        return []
    return _exit_levels(symbol, plan.direction, effective_stop(plan), getattr(plan, target), prices)


def _trade_levels(trade: dict, prices: dict) -> list:
    """Non-plan trades only: a plan-linked trade's frozen levels go stale."""
    if trade.get("plan_id") is not None:
        return []
    return _exit_levels(trade["ticker"].upper(), trade["direction"],
                        trade.get("stop_loss"), trade.get("take_profit"), prices)


def build_levels(open_trades: list[dict], plans: list, prices: dict | None = None) -> list[WatchLevel]:
    prices = prices or {}
    levels = [level for plan in plans for level in _plan_levels(plan, prices)]
    levels += [level for trade in open_trades for level in _trade_levels(trade, prices)]
    return [level for level in levels if level is not None and streamable(level.symbol)]


def current_levels(prices: dict | None = None) -> list[WatchLevel]:
    """Read both stores. A store error propagates, so the caller keeps its
    previous levels instead of unsubscribing everything."""
    from swingbot.core.planning.plan_store import PlanStore
    from swingbot.core.tracking.performance import TradeLog

    trades = TradeLog().get_trades(status="open", limit=None)
    return build_levels(trades, PlanStore().open_plans(), prices)
