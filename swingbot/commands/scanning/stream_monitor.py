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

from discord.ext import tasks

from swingbot import config
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.marketdata import stream_watch
from swingbot.core.planning import plan_manager, stream_levels

from . import loop_guard, loops

log = logging.getLogger(__name__)

DEBOUNCE_S = 2.0          # one woken pass per symbol per 2 s (spec Part B)
DOWN_NOTICE_S = 300.0     # one ops notice once the stream has been down > 5 min in session
_wall = time.time         # decision clock (wall epoch, same base as Touch.print_ts)
_clock = time.monotonic                  # debounce and resync clock
_last_pass: dict[str, float] = {}        # symbol -> _clock() of its last woken pass
_levels_read_at = -math.inf              # _clock() of the last level read
_noticed_outage: float | None = None     # down_since of the outage already noticed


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
        plan_events, _ = await loops._run_plan_manager_tick(woken=True)
        await loops._publish_monitor_results(closed, plan_events, source="stream",
                                             touches=touched, decided_at=_wall())


# --- V263-19b: the stream_wake loop ---------------------------------------------

def _active() -> bool:
    """On only in the bot container with the switch on; read every tick so a
    SIGHUP applies within a second."""
    return config.STREAM_MONITOR == "on" and config.PROCESS_ROLE == "bot"


def _read_levels() -> list:
    """The watcher's levels. Over SYMBOL_CAP symbols the pending entries are
    priced once so the nearest-to-entry ones win the cap; at or under it the
    order cannot matter and no quote is fetched."""
    levels = stream_levels.current_levels()
    if len({lv.symbol for lv in levels}) <= stream_watch.SYMBOL_CAP:
        return levels
    pending = sorted({lv.symbol for lv in levels if lv.priority == 1})
    quotes = plan_manager.monitor_quotes(pending)
    return stream_levels.current_levels({t: q.price for t, q in quotes.items() if q.price})


async def _sync_levels(watcher, now: float) -> None:
    """Re-read the levels when a plan persisted (dirty) or every RESYNC_S. A
    read error keeps the previous set; the retry comes at the next resync."""
    global _levels_read_at
    dirty = stream_levels.take_dirty()
    if not dirty and now - _levels_read_at < stream_watch.RESYNC_S:
        return
    _levels_read_at = now
    try:
        levels = await asyncio.to_thread(_read_levels)
    except Exception as exc:  # noqa: BLE001 -- keep the previous set, carry on to the touches
        swallowed(log, "scan.stream_monitor.levels", exc,
                  "stream monitor: could not read levels; keeping the previous set: %s", exc,
                  level=logging.WARNING, exc_info=True)
        return
    watcher.set_levels(levels)


async def _notice_if_down(status: dict, now_wall: float) -> None:
    """One ops notice per outage once the stream has been down DOWN_NOTICE_S."""
    global _noticed_outage
    down_since = status.get("down_since")
    if down_since is None or down_since == _noticed_outage or now_wall - down_since < DOWN_NOTICE_S:
        return
    _noticed_outage = down_since
    text = (f"Stream monitor down for {int((now_wall - down_since) // 60)} min "
            f"({status.get('reconnects', 0)} failed connects); the 60 s poll covers every symbol.")
    channel = loops._ops_channel()
    if channel is None:
        log.error("stream monitor: %s (no ops channel)", text)
        return
    try:
        await channel.send(text)
    except Exception as exc:  # noqa: BLE001 -- a lost notice never stops the wake loop
        swallowed(log, "scan.stream_monitor.notice", exc,
                  "stream monitor: could not post the down notice: %s", exc, level=logging.WARNING)


async def _wake_once(watcher) -> None:
    """One wake: start the watcher, sync its levels, notice an outage, then one
    debounced woken pass over the drained touches."""
    watcher.start()
    now = _clock()
    await _sync_levels(watcher, now)
    await _notice_if_down(watcher.status(), _wall())
    await woken_pass(debounce(watcher.touches.drain(), _last_pass, now))


@tasks.loop(seconds=1)
async def stream_wake():
    """v263 Part B: drain the stream watcher's touches once a second and run a
    woken pass for them (debounced per symbol). Does nothing unless
    STREAM_MONITOR=on in the bot container. Never raises: a tasks.loop whose
    body raises stops for good, and the 60 s trade_monitor covers any miss."""
    if not _active():
        return
    try:
        await _wake_once(stream_watch.get_watcher())
    except Exception as exc:  # noqa: BLE001 -- the loop must outlive any one pass
        swallowed(log, "scan.stream_monitor.wake", exc,
                  "stream monitor: woken pass failed; the 60 s poll covers it: %s", exc,
                  level=logging.WARNING, exc_info=True)


# Belt and braces: anything escaping the body's own handler restarts the loop.
loop_guard.restart_on_error(stream_wake, "stream_wake")
