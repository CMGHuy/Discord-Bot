"""v263 Part B: each qualifying IEX print that crosses a level (`stream_watch`)
becomes a wake-up here, never a fill.

A woken pass runs the existing monitors early under `loops._MONITOR_LOCK`:
non-plan trades go through `_check_open_ticker` on a fresh `monitor_quotes`
price, and plan trades and pending entries go through `run_manager_tick`, the
only path allowed to close them. Close rules, fill prices and quiet hours are
therefore exactly the poll's. Only how soon a touch is checked changes.

The 60 s `trade_monitor` stays the backstop.
"""
import asyncio
import logging
import math
import time

from swingbot.core.planning import plan_manager

from . import loops

log = logging.getLogger(__name__)

DEBOUNCE_S = 2.0          # one woken pass per symbol per 2 s (spec Part B)
DOWN_NOTICE_S = 300.0     # one ops notice once the stream has been down > 5 min in session
_wall = time.time         # decision clock (wall epoch, same base as Touch.print_ts)


def debounce(touches: list, last: dict[str, float], now: float) -> list:
    """Keep a touch when its symbol last woke DEBOUNCE_S or more ago (monotonic
    `now`); `last` is updated in place. Touches are walked in print order."""
    kept = []
    for t in touches:
        if now - last.get(t.symbol, -math.inf) >= DEBOUNCE_S:
            last[t.symbol] = now
            kept.append(t)
    return kept


def _touch_map(touches: list) -> dict[str, float]:
    """Earliest print_ts per symbol: the print touch_to_detect_s is measured from."""
    out: dict[str, float] = {}
    for t in touches:
        out[t.symbol] = min(out.get(t.symbol, t.print_ts), t.print_ts)
    return out


async def _check_non_plan(touched: dict[str, float]) -> list:
    """Touched non-plan trades, checked on the manager's fresh quote -- never
    the print's price. A ticker without a usable quote is left to the poll."""
    trades = await asyncio.to_thread(loops.trade_log.get_trades, status="open", limit=200)
    tickers = sorted({t["ticker"] for t in trades
                      if t.get("plan_id") is None and t.get("ticker") in touched})
    if not tickers:
        return []
    quotes = await asyncio.to_thread(plan_manager.monitor_quotes, tickers)
    closed_all: list = []
    for ticker in tickers:
        quote = quotes.get(ticker)
        price = getattr(quote, "price", None)
        if not price or price <= 0:
            continue
        closed, _errored = await loops._check_open_ticker(
            ticker, price, source="stream",
            touch_to_detect_s=round(_wall() - touched[ticker], 3))
        closed_all.extend(closed)
    return closed_all


async def woken_pass(touches: list) -> None:
    """One stream-woken monitor pass under the shared monitor lock. Catches
    nothing: the caller logs, and the 60 s poll covers a miss."""
    if not touches:
        return
    touched = _touch_map(touches)
    async with loops._MONITOR_LOCK:
        closed = await _check_non_plan(touched)
        plan_events, _ = await loops._run_plan_manager_tick()
        await loops._publish_monitor_results(closed, plan_events, source="stream",
                                             touches=touched, decided_at=_wall())
