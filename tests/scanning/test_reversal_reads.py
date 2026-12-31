"""v281: the reversal path reads one ticker's trades and decides as before."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from swingbot import config
from swingbot.core.market.reversal import reversals_for_ticker
from swingbot.core.scanning import scan_run
from swingbot.core.tracking.performance import TradeLog
from tests.tracking.test_trade_log_narrow_reads import full_reads, seed_trade  # noqa: F401


def _ago(hours):
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()


def _flip(trade_id, hours, **over):
    seed_trade(trade_id, **{"status": "closed", "close_reason": "reversed", "closed_at": _ago(hours), **over})


def _item(ticker="AAPL", trend="bearish", ok=True):
    return SimpleNamespace(result=SimpleNamespace(ticker=ticker, trend=trend),
                           conf=SimpleNamespace(score=90), all_requirements_met=ok)


def _pass(require_confirmation=True):
    return SimpleNamespace(trade_log=TradeLog(), require_confirmation=require_confirmation, reversed_count=0)


@pytest.fixture
def flips(monkeypatch):
    """The `recent_flips` each decision was given; the settlement itself is stubbed."""
    for key, value in {"REVERSAL_ENABLED": True, "REVERSAL_MIN_HOLD_HOURS": 1.0, "REVERSAL_COOLDOWN_HOURS": 24.0,
                       "REVERSAL_MIN_CONF_MARGIN": 5.0, "REVERSAL_MAX_PER_DAY": 1}.items():
        monkeypatch.setattr(config, key, value)
    seen, real = [], scan_run.evaluate_reversal

    def spy(*args, **kwargs):
        seen.append(kwargs["recent_flips"])
        return real(*args, **kwargs)
    monkeypatch.setattr(scan_run, "evaluate_reversal", spy)
    monkeypatch.setattr(scan_run.fetch, "get_current_price", lambda *a, **k: 100.0)
    monkeypatch.setattr(scan_run, "_settle_reversal", lambda log, trade, price: {"id": trade["id"]})
    return seen


def _open_long(ticker="AAPL"):
    seed_trade(f"{ticker}-OPEN", ticker=ticker, status="open", confidence_score=60, opened_at=_ago(48))


def test_the_flip_history_equals_the_old_full_read(flips):
    _open_long()
    _flip("F1", 100)
    _flip("F2", 50)
    _flip("F3", 75, origin="next_session", ledger="weak")      # every lane and ledger, as before
    _flip("OTHER", 60, ticker="MSFT")
    seed_trade("STOPPED", status="loss", closed_at=_ago(10))
    ap = _pass()
    scan_run._try_reversal(_item(), ap, ap.trade_log.open_trade_for_ticker("AAPL"))
    [got] = flips
    assert [trade["id"] for trade in got] == ["F2", "F3", "F1"]
    assert got == reversals_for_ticker(TradeLog().get_trades(status=None, limit=None), "AAPL")


@pytest.mark.parametrize("flipped, reversed_", [("MSFT", True), ("AAPL", False)])
def test_the_cooldown_still_counts_only_this_tickers_flips(flips, flipped, reversed_):
    _open_long()
    _flip("RECENT", 2, ticker=flipped)
    ap = _pass()
    assert scan_run._already_open(_item(), ap) is not reversed_
    assert ap.reversed_count == int(reversed_)


def test_the_guards_answer_without_a_trade_on_the_ticker():
    _open_long("MSFT")
    seed_trade("DONE")
    assert scan_run._already_open(_item(), _pass()) is False
    assert scan_run._reversal_candidate(_item(), _pass()) is False


@pytest.mark.parametrize("trend, candidate", [("bearish", True), ("bullish", False)])
def test_a_reversal_candidate_is_an_open_trade_of_the_other_direction(trend, candidate):
    _open_long()
    assert scan_run._reversal_candidate(_item(trend=trend), _pass()) is candidate
    assert scan_run._reversal_candidate(_item(trend=trend), _pass(require_confirmation=False)) is False


def test_no_step_of_the_reversal_path_loads_the_table_whole(flips, full_reads):  # noqa: F811
    _open_long()
    _flip("OLD", 100)
    ap = _pass()
    assert scan_run._reversal_candidate(_item(), ap) is True
    assert scan_run._already_open(_item(), ap) is False
    assert len(flips) == 1 and ap.reversed_count == 1
    assert full_reads == []
