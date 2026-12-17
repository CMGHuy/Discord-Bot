"""v262: snapshot JSON -> alpaca-py Snapshot -> the sync provider's verdict
code, so the async path answers exactly what the sync path answers."""
import asyncio
import json
import pathlib
from datetime import datetime, timezone

import httpx
import pytest
from alpaca.data.historical.utils import parse_obj_as_symbol_dict
from alpaca.data.models.snapshots import Snapshot

from swingbot.core.marketdata.providers import alpaca_async as aa
from swingbot.core.marketdata.providers import alpaca_provider as ap
from swingbot.core.marketdata.shared.kinds import QuoteDetail

RAW = json.loads((pathlib.Path(__file__).parent / "fixtures" / "alpaca_snapshots.json")
                 .read_text(encoding="utf-8"))
UTC = timezone.utc
NOW = datetime(2026, 9, 25, 15, 0, tzinfo=UTC)          # Fri 11:00 ET, regular session
AFTER = datetime(2026, 9, 25, 21, 0, tzinfo=UTC)        # Fri 17:00 ET, after-hours, tape live
WEEKEND = datetime(2026, 9, 26, 15, 0, tzinfo=UTC)      # Sat, no tape
TICKERS = ["AAPL", "MSFT", "BRK-B", "NVDA", "TSLA", "ZZZZ", "GOOG"]


@pytest.fixture(autouse=True)
def calls(monkeypatch):
    seen = []
    monkeypatch.setattr(aa.call_events, "emit_call",
                        lambda provider, kind, symbols, started, outcome, status:
                        seen.append((provider, kind, symbols, outcome, status)))
    return seen


class Recorder:
    def __init__(self, body=RAW):
        self.requests, self.body = [], body

    def __call__(self, request):
        self.requests.append(request)
        return httpx.Response(200, json=self.body)


class SyncFake:
    """What StockHistoricalDataClient.get_stock_snapshot returns for RAW."""

    def get_stock_snapshot(self, req):
        return parse_obj_as_symbol_dict(Snapshot, RAW)


def _async(now, handler=None, **kw):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler or Recorder()))
    return aa.AsyncAlpaca("k", "s", "iex", client=client, now=lambda: now, **kw)


def _sync(now):
    return ap.AlpacaProvider("k", "s", "iex", client=SyncFake(), now=lambda: now)


def _run(coro):
    return asyncio.run(coro)


def test_snapshot_from_json_builds_the_alpaca_model():
    snap = aa.snapshot_from_json("AAPL", RAW["AAPL"])
    assert isinstance(snap, Snapshot)
    assert snap.latest_trade.price == 190.0
    assert snap.latest_trade.timestamp == datetime(2026, 9, 25, 14, 59, 30, tzinfo=UTC)
    assert (snap.latest_quote.bid_price, snap.latest_quote.ask_price) == (189.95, 190.05)
    assert aa.snapshot_from_json("NVDA", RAW["NVDA"]).latest_quote is None


@pytest.mark.parametrize("now", [NOW, AFTER, WEEKEND], ids=["regular", "after-hours", "weekend"])
def test_quote_answers_equal_the_sync_provider(now):
    assert _run(_async(now).latest_quote_answers(TICKERS, 300)) == \
        _sync(now).latest_quote_answers(TICKERS, 300)


@pytest.mark.parametrize("now", [NOW, AFTER, WEEKEND], ids=["regular", "after-hours", "weekend"])
def test_price_answers_equal_the_sync_provider(now):
    assert _run(_async(now).latest_price_answers(TICKERS, 300)) == \
        _sync(now).latest_price_answers(TICKERS, 300)


def test_regular_session_verdicts():
    details, old = _run(_async(NOW).latest_quote_answers(TICKERS, 300))
    assert old == frozenset()
    assert details["AAPL"] == QuoteDetail(
        symbol="AAPL", price=190.0, trade_at=datetime(2026, 9, 25, 14, 59, 30, tzinfo=UTC),
        bid=189.95, ask=190.05, quote_at=datetime(2026, 9, 25, 14, 59, 50, tzinfo=UTC),
        source="alpaca-iex")
    # a 20-min-old trade in session is a miss, but the fresh quote still makes a detail
    assert (details["MSFT"].price, details["MSFT"].trade_at, details["MSFT"].bid) == (None, None, 409.8)
    # one-sided quote: no quote_at, the fresh trade carries it (quote_at=None -> trade_at)
    assert (details["BRK-B"].price, details["BRK-B"].bid, details["BRK-B"].quote_at) == (470.5, None, None)
    assert set(details) == {"AAPL", "MSFT", "BRK-B"}       # NVDA old, TSLA zero, ZZZZ null, GOOG absent
    prices, old_p = _run(_async(NOW).latest_price_answers(TICKERS, 300))
    assert prices == {"AAPL": 190.0, "BRK-B": 470.5} and old_p == frozenset()


def test_after_hours_old_prints_are_flagged():
    prices, old = _run(_async(AFTER).latest_price_answers(TICKERS, 300))
    assert prices == {}
    assert old == frozenset({"AAPL", "MSFT", "BRK-B", "NVDA"})


def test_request_uses_the_live_feed_and_alpaca_symbols(calls):
    rec = Recorder()
    _run(_async(NOW, rec).latest_quote_answers(TICKERS, 300))
    (req,) = rec.requests
    assert req.url.host == "data.alpaca.markets" and req.url.path == "/v2/stocks/snapshots"
    assert req.url.params["symbols"] == "AAPL,MSFT,BRK.B,NVDA,TSLA,ZZZZ,GOOG"
    assert req.url.params["feed"] == "iex"
    assert calls == [("alpaca", "quotes", 7, "ok", None)]


def test_gate_sees_the_snapshots_kind_and_a_denial_sends_nothing():
    kinds = []

    async def deny(kind):
        kinds.append(kind)
        return False

    rec = Recorder()
    with pytest.raises(aa.BudgetDenied):
        _run(_async(NOW, rec, gate=deny).latest_price_answers(["AAPL"], 300))
    assert kinds == ["snapshots"] and rec.requests == []


def test_empty_response_is_an_empty_answer(calls):
    assert _run(_async(NOW, Recorder(body={})).latest_quote_answers(["AAPL"], 300)) == ({}, frozenset())
    assert calls[-1][3] == "empty"


def test_a_snapshot_that_fails_validation_fails_the_call():
    bad = {"AAPL": {"latestTrade": {"t": "not-a-time", "p": "x"}}}
    with pytest.raises(ap.AlpacaMiss, match="snapshot"):
        _run(_async(NOW, Recorder(body=bad)).latest_quote_answers(["AAPL"], 300))


@pytest.fixture
def verdicts(monkeypatch):
    from swingbot.core.marketdata.providers import router
    seen = []
    monkeypatch.setattr(router, "_record_verdict",
                        lambda ok, auth=False, reason="": seen.append((ok, auth, reason)))
    return seen


def test_a_good_request_records_a_breaker_success(verdicts):
    _run(_async(NOW).latest_price_answers(TICKERS, 300))
    assert verdicts == [(True, False, "")]


@pytest.mark.parametrize("status,auth", [(500, False), (401, True)])
def test_a_failed_request_records_a_breaker_failure(verdicts, status, auth):
    client = _async(NOW, lambda request: httpx.Response(status, json={}))
    with pytest.raises(ap.AlpacaMiss):
        _run(client.latest_price_answers(TICKERS, 300))
    assert len(verdicts) == 1 and verdicts[0][:2] == (False, auth) and str(status) in verdicts[0][2]


def test_a_denied_budget_token_records_no_verdict(verdicts):
    async def deny(kind):
        return False
    with pytest.raises(aa.BudgetDenied):
        _run(_async(NOW, gate=deny).latest_price_answers(TICKERS, 300))
    assert verdicts == []
