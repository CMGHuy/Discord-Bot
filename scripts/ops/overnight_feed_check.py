#!/usr/bin/env python3
"""Read-only: does Alpaca serve quotes and 1-minute bars overnight? (v267 V267-1)

Run during an `overnight` phase as

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - AAPL SPY NVDA" < scripts/ops/overnight_feed_check.py

Probes every feed for the first ticker and prints the table for the v267
spec's `## Results`. Exit 0 = a feed serves fresh quotes and 1-minute bars,
1 = none does, 2 = not run in the overnight phase.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

# Under `python -` __file__ is "<stdin>", which does not exist: the container root.
ROOT = "/app" if not os.path.exists(__file__) else os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from alpaca.data.enums import DataFeed  # noqa: E402
from alpaca.data.historical import StockHistoricalDataClient  # noqa: E402
from alpaca.data.requests import (  # noqa: E402
    StockBarsRequest, StockLatestQuoteRequest, StockLatestTradeRequest)
from alpaca.data.timeframe import TimeFrame  # noqa: E402

from swingbot import config  # noqa: E402
from swingbot.core.market import session  # noqa: E402

FEEDS = ("iex", "sip", "overnight", "boats")
FRESH_S = 300
TICKERS = ("AAPL", "SPY", "NVDA")
BARS_WINDOW = timedelta(minutes=30)


@dataclass
class FeedProbe:
    feed: str
    trade_at: datetime | None
    quote_at: datetime | None
    bars: int
    last_bar_at: datetime | None
    error: str = ""


def fresh(ts, now) -> bool:
    return ts is not None and (now - ts).total_seconds() <= FRESH_S


def _trade_at(client, feed, ticker):
    req = StockLatestTradeRequest(symbol_or_symbols=[ticker], feed=DataFeed(feed))
    trade = client.get_stock_latest_trade(req).get(ticker)
    return None if trade is None else trade.timestamp


def _quote_at(client, feed, ticker):
    """The latest quote's time; a one-sided quote does not count."""
    req = StockLatestQuoteRequest(symbol_or_symbols=[ticker], feed=DataFeed(feed))
    quote = client.get_stock_latest_quote(req).get(ticker)
    if quote is None or not (quote.bid_price and quote.bid_price > 0):
        return None
    return quote.timestamp if quote.ask_price and quote.ask_price > 0 else None


def _minute_bars(client, feed, ticker, now):
    req = StockBarsRequest(symbol_or_symbols=[ticker], timeframe=TimeFrame.Minute,
                           start=now - BARS_WINDOW, end=now, feed=DataFeed(feed))
    return client.get_stock_bars(req).data.get(ticker) or []


def probe_feed(client, feed: str, ticker: str, now: datetime) -> FeedProbe:
    """One feed's answers for one ticker; a refusal is recorded, never raised."""
    try:
        bars = _minute_bars(client, feed, ticker, now)
        return FeedProbe(feed, _trade_at(client, feed, ticker), _quote_at(client, feed, ticker),
                         len(bars), bars[-1].timestamp if bars else None)
    except Exception as exc:
        return FeedProbe(feed, None, None, 0, None, f"{type(exc).__name__}: {exc}")


def _first_feed(probes, served):
    by_feed = {p.feed: p for p in probes}
    return next((f for f in FEEDS if f in by_feed and served(by_feed[f])), None)


def summarise(probes, now) -> dict:
    return {
        "quotes_feed": _first_feed(probes, lambda p: fresh(p.quote_at, now)),
        "bars_feed": _first_feed(probes, lambda p: p.bars > 0 and fresh(p.last_bar_at, now)),
        "trades_feed": _first_feed(probes, lambda p: fresh(p.trade_at, now)),
    }


def _age(ts, now) -> str:
    return "-" if ts is None else f"{(now - ts).total_seconds():.0f}"


def _row(probe, now) -> str:
    error = " ".join(probe.error.split()).replace("|", "/") or "-"
    cells = (probe.feed, _age(probe.trade_at, now), _age(probe.quote_at, now),
             str(probe.bars), _age(probe.last_bar_at, now), error)
    return "| " + " | ".join(cells) + " |"


def results_table(probes, now, phase) -> str:
    lines = [f"Run {now.isoformat()} UTC, phase `{phase}`.", "",
             "| feed | trade age s | quote age s | 1-min bars (30 min) | last bar age s | error |",
             "|---|---|---|---|---|---|"]
    return "\n".join(lines + [_row(p, now) for p in probes])


def exit_code(phase, summary) -> int:
    if phase != session.PHASE_OVERNIGHT:
        return 2
    return 0 if summary["quotes_feed"] and summary["bars_feed"] else 1


def main(argv) -> int:
    client = StockHistoricalDataClient(config.ALPACA_API_KEY_ID, config.ALPACA_API_SECRET_KEY)
    now = datetime.now(timezone.utc)
    ticker = (argv or TICKERS)[0]     # a feed either carries the session or not
    probes = [probe_feed(client, feed, ticker, now) for feed in FEEDS]
    phase = session.session_phase(now)
    summary = summarise(probes, now)
    print(results_table(probes, now, phase))
    print()
    for key, value in summary.items():
        print(f"{key}: {value}")
    return exit_code(phase, summary)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
