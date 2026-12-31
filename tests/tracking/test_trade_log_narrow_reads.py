"""v281: TradeLog fetches only the trades a question needs, and answers as before.

`seed_book` holds every status, both ledgers, both lanes, two tickers and scaled-out
trades. V281-7's tests use `seed_trade` and `seed_book` too."""
import pytest

from swingbot.core.db.repositories.trades import TradeRepository
from swingbot.core.infra import read_memo
from swingbot.core.tracking import performance
from swingbot.core.tracking.performance import TradeLog

WIN_LEG = {"fraction": 0.5, "exit_price": 110.0, "r": 2.0, "reason": "tp1"}
LOSS_LEG = {"fraction": 0.5, "exit_price": 95.0, "r": -1.0, "reason": "manual"}
SETTLED = ("win", "loss", "closed")

READS = {
    "open_count": lambda log: log.open_count(),
    "ticker_trades": lambda log: log.ticker_trades("AAPL"),
    "settled_trades": lambda log: log.settled_trades(3),
    "open_trade_for_ticker": lambda log: log.open_trade_for_ticker("AAPL"),
}


def seed_trade(trade_id, **over):
    """One trades row, written straight to the table: no account, no journal."""
    row = {"trade_id": trade_id, "ticker": "AAPL", "strategy": "RSI", "horizon": "2w",
           "direction": "bullish", "status": "win", "entry": 100.0, "stop_loss": 95.0,
           "shares": 10, "confidence_level": 3, "opened_at": "2026-01-02T15:00:00+00:00"}
    row.update(over)
    TradeRepository().upsert(row)


def seed_book():
    seed_trade("OPEN", status="open")
    seed_trade("OPEN-SCALED", ticker="MSFT", status="open", legs=[WIN_LEG])
    seed_trade("OPEN-WEAK", ticker="NVDA", status="open", ledger="weak")
    seed_trade("OPEN-OUTLOOK", status="open", origin="next_session")
    for level in (1, 3, 5):
        for status in SETTLED:
            seed_trade(f"{status}-{level}", status=status, confidence_level=level)
    seed_trade("SCALED", confidence_level=5, legs=[WIN_LEG, LOSS_LEG])
    seed_trade("SCALED-MANUAL", ticker="MSFT", status="closed", legs=[WIN_LEG, LOSS_LEG])
    seed_trade("WEAK", ledger="weak")
    seed_trade("OUTLOOK", origin="next_session")


def by_id(trades):
    return {trade["id"]: trade for trade in trades}


@pytest.fixture
def full_reads(monkeypatch):
    """The kwargs of every trades `list_all` that carries no filter."""
    seen, real = [], TradeRepository.list_all

    def spy(self, **kwargs):
        if kwargs.get("where") is None:
            seen.append(kwargs)
        return real(self, **kwargs)
    monkeypatch.setattr(TradeRepository, "list_all", spy)
    return seen


def test_every_narrow_read_equals_the_old_full_read():
    seed_book()
    log = TradeLog()
    whole = log._all()
    assert log.open_count() == log.get_stats()["open"] == 2
    for ticker in ("AAPL", "MSFT", "NVDA", "TSLA"):
        assert by_id(log.ticker_trades(ticker)) == by_id(t for t in whole if t["ticker"] == ticker)
    for level in range(1, 6):
        assert by_id(log.settled_trades(level)) == by_id(
            t for t in whole if t["status"] in SETTLED and t["confidence_level"] == level)
    assert len(log.ticker_trades("MSFT")) == 2 and len(log.settled_trades(3)) == 6


def test_open_count_is_zero_on_an_empty_table_and_on_a_settled_book():
    assert TradeLog().open_count() == 0 == TradeLog().get_stats()["open"]
    seed_trade("DONE", legs=[WIN_LEG, LOSS_LEG])
    assert TradeLog().open_count() == 0 == TradeLog().get_stats()["open"]


@pytest.mark.parametrize("legs", [None, [], [WIN_LEG], [WIN_LEG, LOSS_LEG]],
                         ids=["none", "empty", "tp1", "all-closed"])
def test_an_open_trade_counts_once_however_many_legs_it_banked(legs):
    seed_trade("T1", status="open", legs=legs)
    assert TradeLog().open_count() == 1 == TradeLog().get_stats()["open"]


def test_open_trade_for_ticker_keeps_its_lane_and_its_exact_match():
    seed_book()
    log = TradeLog()
    assert log.open_trade_for_ticker("AAPL")["id"] == "OPEN"
    assert log.open_trade_for_ticker("AAPL", origin="next_session")["id"] == "OPEN-OUTLOOK"
    assert log.open_trade_for_ticker("NVDA")["id"] == "OPEN-WEAK"      # the ledger does not matter here
    assert log.open_trade_for_ticker("MSFT", origin="next_session") is None
    assert log.open_trade_for_ticker("aapl") is None
    assert log.open_trade_for_ticker("TSLA") is None


def test_open_trade_for_ticker_without_a_ticker_finds_nothing():
    seed_book()
    log = TradeLog()
    assert log.open_trade_for_ticker(None) is None
    with read_memo.scope():
        assert log.open_trade_for_ticker(None) is None


def test_a_trade_without_a_level_is_in_no_level():
    seed_trade("NO-LEVEL", confidence_level=None)
    log = TradeLog()
    assert [log.settled_trades(level) for level in range(1, 6)] == [[]] * 5
    with read_memo.scope():
        assert [log.settled_trades(level) for level in range(1, 6)] == [[]] * 5


@pytest.mark.parametrize("read", READS.values(), ids=READS)
def test_no_read_loads_the_table_whole(full_reads, read):
    seed_book()
    assert read(TradeLog())
    assert full_reads == []


@pytest.mark.parametrize("read", READS.values(), ids=READS)
def test_inside_a_read_scope_every_read_filters_the_one_memoised_load(full_reads, monkeypatch, read):
    seed_book()
    log = TradeLog()
    direct = read(log)
    for loader in ("_load_open_trade_records", "_load_ticker_trade_records", "_load_settled_trade_records"):
        monkeypatch.setattr(performance, loader,
                            lambda *a, name=loader: pytest.fail(f"{name} ran inside a read scope"))
    with read_memo.scope():
        scoped = read(log)
        assert len(log._all()) == len(read_memo.peek(read_memo.TRADES)) == 17
    if isinstance(direct, list):
        direct, scoped = by_id(direct), by_id(scoped)
    assert scoped == direct
    assert len(full_reads) == 1


def test_a_failed_read_raises_and_is_never_an_empty_answer(monkeypatch):
    def down(self, **kwargs):
        raise RuntimeError("db down")
    monkeypatch.setattr(TradeRepository, "list_all", down)
    for read in READS.values():
        with pytest.raises(RuntimeError, match="db down"):
            read(TradeLog())
