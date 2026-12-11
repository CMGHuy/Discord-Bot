"""v264: the database reads and the one prune the housekeeping job runs."""
from datetime import datetime, timedelta, timezone

import pytest

from swingbot.core.db.repositories.market_shared import MarketSharedRepository
from swingbot.core.db.repositories.trades import TradeRepository

T0 = datetime(2026, 12, 4, 21, 0, tzinfo=timezone.utc)
CUTOFF = T0 - timedelta(days=90)


@pytest.fixture
def counts():
    return MarketSharedRepository()


def _count(hour, n=1, provider="alpaca"):
    return (hour, provider, "quote", "scan", "fetched", n)


def _all_count_hours(repo, conn):
    rows = repo.count_rows(T0 - timedelta(days=400), T0 + timedelta(days=1), conn=conn)
    return sorted(row["hour"] for row in rows)


def test_count_older_counts_only_rows_strictly_before_the_cutoff(counts, db_conn):
    counts.add_counts([_count(CUTOFF - timedelta(days=1)),
                       _count(CUTOFF - timedelta(hours=1), provider="yahoo"),
                       _count(CUTOFF),
                       _count(CUTOFF + timedelta(days=1))], conn=db_conn)
    assert counts.count_older(CUTOFF, conn=db_conn) == 2


def test_prune_counts_deletes_rows_before_the_cutoff_and_keeps_the_edge(counts, db_conn):
    counts.add_counts([_count(CUTOFF - timedelta(days=1)),
                       _count(CUTOFF),
                       _count(CUTOFF + timedelta(days=1))], conn=db_conn)
    assert counts.prune_counts(CUTOFF, conn=db_conn) == 1
    assert _all_count_hours(counts, db_conn) == [CUTOFF, CUTOFF + timedelta(days=1)]
    assert counts.count_older(CUTOFF, conn=db_conn) == 0


def test_prune_counts_on_nothing_old_removes_nothing(counts, db_conn):
    counts.add_counts([_count(T0)], conn=db_conn)
    assert counts.prune_counts(CUTOFF, conn=db_conn) == 0
    assert counts.count_older(CUTOFF, conn=db_conn) == 0
    assert _all_count_hours(counts, db_conn) == [T0]


def test_prune_counts_on_an_empty_table_is_zero(counts, db_conn):
    assert counts.count_older(CUTOFF, conn=db_conn) == 0
    assert counts.prune_counts(CUTOFF, conn=db_conn) == 0


def _trade(trade_id, ticker="MSFT", **overrides):
    trade = {"trade_id": trade_id, "ticker": ticker, "strategy": "swing",
             "horizon": "swing", "direction": "long", "status": "open",
             "opened_at": "2025-01-02T15:00:00+00:00"}
    trade.update(overrides)
    return trade


def test_chart_trades_lists_open_trades_and_trades_closed_since(db_conn):
    repo = TradeRepository()
    since = T0 - timedelta(days=365)
    repo.insert(_trade("T-OPEN-OLD", "AAPL"), conn=db_conn)                     # opened long ago
    repo.insert(_trade("T-RECENT", status="win",
                       closed_at=(T0 - timedelta(days=10)).isoformat()), conn=db_conn)
    repo.insert(_trade("T-EDGE", "NVDA", status="loss",
                       closed_at=since.isoformat()), conn=db_conn)                # inclusive
    repo.insert(_trade("T-STALE", status="win",
                       closed_at=(since - timedelta(seconds=1)).isoformat()), conn=db_conn)
    repo.insert(_trade("T-NOCLOSE", status="closed"), conn=db_conn)              # no closed_at
    got = repo.chart_trades(since, conn=db_conn)
    assert got == [{"ticker": "NVDA", "trade_id": "T-EDGE"},
                   {"ticker": "AAPL", "trade_id": "T-OPEN-OLD"},
                   {"ticker": "MSFT", "trade_id": "T-RECENT"}]


def test_chart_trades_on_an_empty_table_is_empty(db_conn):
    assert TradeRepository().chart_trades(T0, conn=db_conn) == []
