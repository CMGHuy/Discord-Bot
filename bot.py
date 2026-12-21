"""
Swing Trade Alert Bot -- entry point.
======================================
Scans a watchlist of stocks/ETFs throughout the trading session across
five swing horizons (2 weeks, 4 weeks, 2 months, 3 months, 6 months --
capped at 6 months max). For each ticker/horizon, finds the next
support and resistance level using every method at once (EMA, VWAP,
Fibonacci, rolling structure, zigzag pivots -- see swingbot/core/market/levels.py)
and, if either is at least MIN_REWARD_PCT (default 5%) away from today's
price, builds a trade plan: LONG toward resistance, SHORT toward
support, with a second target beyond that and both the continuation and
reversal outcome described. Only Level 3+ confidence scenarios are
shown, with Level 4-5 (High/Very High) prioritized -- quality over
quantity. Near-identical scenarios on the same ticker are merged into
one alert. `!check` gives a full snapshot of every current qualifying
scenario, not just newly-flipped ones.

Alerts only -- no orders are ever placed. Not financial advice.

This file just wires everything together -- the actual implementation
lives under swingbot/:
  - swingbot/config.py            all settings
  - swingbot/bot_core.py           shared bot instance, session window, error handling
  - swingbot/core/scanning/engine.py  the core scan/dedup/alert-building logic
  - swingbot/core/*/                indicators, levels, strategies, trade plans, charts, etc.,
                                     grouped by package (marketdata, market, planning,
                                     backtesting, tracking, infra, edge, charts, scanning, analytics)
  - swingbot/commands/*.py          Discord commands, grouped by area
  - swingbot/admin/app.py           the admin web UI (run via admin_ui.py)

Run `!commands` in Discord for the full command list.
"""
import logging

from swingbot import config
from swingbot.bot_core import bot, configure_bot_logging

configure_bot_logging()

log = logging.getLogger(__name__)

# Import each command module so its @bot.command()/@bot.group() decorators
# register on the shared bot instance. Order doesn't matter functionally,
# but commands.scanning defines on_ready/the scan loop so it's listed first.
# Not in a spawned worker: fetch._run_bounded starts its children with
# "spawn", which re-runs this file as __mp_main__, and a quote fetch needs no
# command module. Loading them all cost more CPU than the fetch's own imports.
if __name__ != "__mp_main__":
    from swingbot.commands import scanning   # noqa: F401
    from swingbot.commands import watchlist  # noqa: F401
    from swingbot.commands import info       # noqa: F401
    from swingbot.commands import trades     # noqa: F401
    from swingbot.commands import backtest   # noqa: F401
    from swingbot.commands import account    # noqa: F401
    from swingbot.commands import data       # noqa: F401
    from swingbot.commands import notify     # noqa: F401  — /notify settings
    from swingbot.commands import slash      # noqa: F401  — shared choice lists + tree error handler
    from swingbot.commands import history    # noqa: F401  — !plans command
    from swingbot.commands import plans      # noqa: F401  — !liveplans command (v2 lifecycle board)
    from swingbot.commands import stats      # noqa: F401  — !top ranked plans command
    from swingbot.commands import growth     # noqa: F401  — !growth compounding reality dashboard

if __name__ == "__main__":
    from swingbot.core.infra.deploy_marker import record_boot
    record_boot("bot")
    config.log_startup_config()
    if not config.TOKEN:
        raise SystemExit("DISCORD_TOKEN is not set. Create a .env file (see README.md).")
    try:
        bot.run(config.TOKEN, log_handler=None)
    except Exception as exc:
        log.critical("bot.run() failed — bot did not start: %s", exc, exc_info=True)
        raise
    finally:
        from swingbot.core.scanning import chart_worker
        chart_worker.shutdown(kill=True)   # v273: no render process outlives the bot
