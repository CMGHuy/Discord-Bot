"""v262: the async Alpaca client's request path -- auth headers, error
mapping, budget gate, concurrency slot, provider.call -- and, from V262-4b,
paginated daily bars that frame exactly like the sync provider."""
import asyncio
import contextlib
import json
import pathlib
from datetime import date, datetime, timezone

import httpx
import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata.providers import alpaca_async as aa
from swingbot.core.marketdata.providers import alpaca_provider as ap

FIX = pathlib.Path(__file__).parent / "fixtures"
NOW = datetime(2026, 9, 25, 15, 0, tzinfo=timezone.utc)
TICKERS = ["AAPL", "MSFT", "BRK-B"]
OK_BODY = {"bars": {"AAPL": []}, "next_page_token": None}


@pytest.fixture(autouse=True)
def calls(monkeypatch):
    seen = []
    monkeypatch.setattr(aa.call_events, "emit_call",
                        lambda provider, kind, symbols, started, outcome, status:
                        seen.append((provider, kind, symbols, outcome, status)))
    return seen


class Recorder:
    """MockTransport handler; `respond` overrides the default answer."""

    def __init__(self, respond=None):
        self.requests = []
        self.respond = respond

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.respond is not None:
            return self.respond(request)
        return httpx.Response(200, json=OK_BODY)


def _client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _async(handler, **kw):
    return aa.AsyncAlpaca("k", "s", "iex", client=_client(handler), now=lambda: NOW, **kw)


def _run(coro):
    return asyncio.run(coro)


def _get(alp):
    return alp._get(aa.BARS_URL, {"symbols": "AAPL"}, "bars", 1)


def test_get_sends_the_keys_and_returns_the_body(calls):
    rec = Recorder()
    assert _run(_get(_async(rec))) == OK_BODY
    (req,) = rec.requests
    assert (req.url.host, req.url.path) == ("data.alpaca.markets", "/v2/stocks/bars")
    assert req.url.params["symbols"] == "AAPL"
    assert (req.headers["APCA-API-KEY-ID"], req.headers["APCA-API-SECRET-KEY"]) == ("k", "s")
    assert calls == [("alpaca", "bars", 1, "ok", None)]


@pytest.mark.parametrize("status", [401, 403])
def test_auth_status_raises_auth_error(calls, status):
    rec = Recorder(respond=lambda r: httpx.Response(status, json={"message": "forbidden"}))
    with pytest.raises(ap.AlpacaAuthError) as info:
        _run(_get(_async(rec)))
    assert info.value.status_code == status
    assert calls == [("alpaca", "bars", 1, "error", status)]


def test_429_is_a_ratelimited_miss(calls):
    rec = Recorder(respond=lambda r: httpx.Response(429, json={"message": "too many"}))
    with pytest.raises(ap.AlpacaMiss) as info:
        _run(_get(_async(rec)))
    assert not isinstance(info.value, ap.AlpacaAuthError)
    assert calls == [("alpaca", "bars", 1, "ratelimited", 429)]


def test_server_error_is_a_miss(calls):
    rec = Recorder(respond=lambda r: httpx.Response(503, text="unavailable"))
    with pytest.raises(ap.AlpacaMiss) as info:
        _run(_get(_async(rec)))
    assert info.value.status_code == 503
    assert calls == [("alpaca", "bars", 1, "error", 503)]


def test_timeout_raises_a_miss_with_the_timeout_as_cause(calls):
    def respond(request):
        raise httpx.ReadTimeout("read timed out", request=request)

    with pytest.raises(ap.AlpacaMiss) as info:
        _run(_get(_async(Recorder(respond=respond))))
    assert isinstance(info.value.__cause__, httpx.ReadTimeout)
    assert calls == [("alpaca", "bars", 1, "timeout", None)]


def test_transport_error_is_a_miss():
    def respond(request):
        raise httpx.ConnectError("dns failure", request=request)

    with pytest.raises(ap.AlpacaMiss):
        _run(_get(_async(Recorder(respond=respond))))


@pytest.mark.parametrize("respond", [
    lambda r: httpx.Response(200, text="<html>gateway</html>"),
    lambda r: httpx.Response(200, json=["not", "an", "object"]),
], ids=["not-json", "not-an-object"])
def test_unusable_body_is_a_miss(respond):
    with pytest.raises(ap.AlpacaMiss):
        _run(_get(_async(Recorder(respond=respond))))


def test_gate_runs_first_and_a_denial_sends_nothing(calls):
    kinds = []

    async def allow(kind):
        kinds.append(kind)
        return True

    async def deny(kind):
        return False

    _run(_get(_async(Recorder(), gate=allow)))
    assert kinds == ["bars"]
    rec = Recorder()
    calls.clear()
    with pytest.raises(aa.BudgetDenied):
        _run(_get(_async(rec, gate=deny)))
    assert rec.requests == [] and calls == []
    assert issubclass(aa.BudgetDenied, ap.AlpacaMiss)


def test_slot_wraps_the_request():
    entered = []

    @contextlib.asynccontextmanager
    async def slot():
        entered.append("in")
        yield
        entered.append("out")

    _run(_get(_async(Recorder(), slot=slot)))
    assert entered == ["in", "out"]


def _cancel_when(alp, reached):
    """Run one _get, cancel it once `reached` is set, and await the cancellation."""
    async def go():
        task = asyncio.create_task(_get(alp))
        await reached.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    _run(go())


def test_cancel_in_flight_emits_a_timeout(calls):
    reached = asyncio.Event()

    async def hang(request):
        reached.set()
        await asyncio.Event().wait()

    _cancel_when(_async(hang), reached)
    assert calls == [("alpaca", "bars", 1, "timeout", None)]


def test_cancel_while_waiting_for_the_slot_emits_nothing(calls):
    reached = asyncio.Event()
    rec = Recorder()

    @contextlib.asynccontextmanager
    async def full_slot():
        reached.set()
        await asyncio.Event().wait()
        yield

    _cancel_when(_async(rec, slot=full_slot), reached)
    assert rec.requests == [] and calls == []


def test_latency_clock_starts_after_the_slot_wait(monkeypatch):
    starts, acquired = [], []
    monkeypatch.setattr(aa.call_events, "emit_call",
                        lambda provider, kind, symbols, started, outcome, status:
                        starts.append(started))

    @contextlib.asynccontextmanager
    async def slow_slot():
        await asyncio.sleep(0.1)
        acquired.append(aa.time.monotonic())
        yield

    _run(_get(_async(Recorder(), slot=slow_slot)))
    assert starts[0] >= acquired[0]


def test_a_slot_that_fails_to_open_still_reports_the_miss(calls):
    @contextlib.asynccontextmanager
    async def broken_slot():
        raise ap.AlpacaMiss("no slot")
        yield

    with pytest.raises(ap.AlpacaMiss, match="no slot"):
        _run(_get(_async(Recorder(), slot=broken_slot)))
    assert calls == [("alpaca", "bars", 1, "error", None)]


@pytest.mark.parametrize("kind, body, outcome", [
    ("bars", {"bars": {}, "next_page_token": None}, "empty"),
    ("bars", {"bars": None, "next_page_token": None}, "empty"),
    ("snapshots", {}, "empty"),
    ("snapshots", {"AAPL": {}}, "ok"),
], ids=["no-bars", "null-bars", "no-snapshots", "snapshot"])
def test_emptiness_is_judged_on_the_payload(calls, kind, body, outcome):
    alp = _async(Recorder(respond=lambda r: httpx.Response(200, json=body)))
    assert _run(alp._get(aa.BARS_URL, {"symbols": "AAPL"}, kind, 1)) == body
    assert [c[3] for c in calls] == [outcome]


def test_injected_client_is_not_closed_by_aclose():
    client = _client(Recorder())
    alp = aa.AsyncAlpaca("k", "s", client=client, now=lambda: NOW)
    _run(alp.aclose())
    assert client.is_closed is False


def test_built_client_uses_http2_and_the_spec_timeouts():
    alp = aa.AsyncAlpaca("k", "s")
    timeout = alp._client.timeout
    assert (timeout.connect, timeout.read) == (aa.CONNECT_TIMEOUT_S, aa.READ_TIMEOUT_S)
    assert (aa.CONNECT_TIMEOUT_S, aa.READ_TIMEOUT_S) == (3.0, 10.0)
    _run(alp.aclose())
    assert alp._client.is_closed is True


def test_from_config_follows_the_routers_active_provider(monkeypatch):
    from swingbot.core.marketdata.providers import router
    monkeypatch.setattr(config, "ALPACA_API_KEY_ID", "kid")
    monkeypatch.setattr(config, "ALPACA_API_SECRET_KEY", "sec")
    monkeypatch.setattr(config, "ALPACA_DATA_FEED_LIVE", "IEX")
    monkeypatch.setattr(router, "_active_provider", lambda: None)
    assert aa.from_config(client=_client(Recorder())) is None
    monkeypatch.setattr(router, "_active_provider", lambda: object())
    alp = aa.from_config(client=_client(Recorder()))
    assert isinstance(alp, aa.AsyncAlpaca)
    assert alp._live_feed == "iex"
    assert alp._headers == {"APCA-API-KEY-ID": "kid", "APCA-API-SECRET-KEY": "sec"}


# --- V262-4b: paginated daily bars ---------------------------------------

def _page(n):
    return json.loads((FIX / f"alpaca_bars_page{n}.json").read_text(encoding="utf-8"))


def _paged(request):
    """Page 1 without a token, page 2 with it."""
    return httpx.Response(200, json=_page(2 if request.url.params.get("page_token") else 1))


def _merged_raw():
    raw = {}
    for n in (1, 2):
        for sym, bars in _page(n)["bars"].items():
            raw.setdefault(sym, []).extend(bars)
    return raw


class SyncFake:
    """The sync bars client (raw_data=True) answering with every page merged."""

    def __init__(self, raw):
        self.raw = raw

    def get_stock_bars(self, req):
        return self.raw


def test_split_symbol_frames_identically_to_the_sync_provider():
    got = _run(_async(Recorder(respond=_paged)).daily_bars(TICKERS, "2y"))
    sync = ap.AlpacaProvider("k", "s", "iex", client=SyncFake(_merged_raw()), now=lambda: NOW)
    want = sync.daily_bars(TICKERS, "2y")
    assert set(got) == set(want) == {"AAPL", "MSFT", "BRK-B"}
    for ticker in want:
        pd.testing.assert_frame_equal(got[ticker], want[ticker])
    assert len(got["MSFT"]) == 3          # two bars on page 1, one on page 2


def test_pages_share_one_end_clamp_and_the_sip_all_parameters():
    rec = Recorder(respond=_paged)
    _run(_async(rec).daily_bars(TICKERS, "2y"))
    assert len(rec.requests) == 2
    first, second = (r.url.params for r in rec.requests)
    assert first["symbols"] == second["symbols"] == "AAPL,MSFT,BRK.B"
    assert (first["timeframe"], first["adjustment"], first["feed"], first["limit"]) == (
        "1Day", "all", "sip", "10000")
    assert first["end"] == second["end"] == (NOW - ap.SIP_DELAY).isoformat()
    assert first["start"] == second["start"] == ap._start_for("2y", NOW).isoformat()
    assert "page_token" not in first
    assert second["page_token"] == _page(1)["next_page_token"]


def test_each_page_takes_a_token_enters_the_slot_and_emits(calls):
    kinds, entered = [], []

    async def gate(kind):
        kinds.append(kind)
        return True

    @contextlib.asynccontextmanager
    async def slot():
        entered.append(1)
        yield

    _run(_async(Recorder(respond=_paged), gate=gate, slot=slot).daily_bars(TICKERS, "2y"))
    assert kinds == ["bars", "bars"] and len(entered) == 2
    assert calls == [("alpaca", "bars", 3, "ok", None), ("alpaca", "bars", 3, "ok", None)]


def test_a_denied_second_page_fails_the_batch():
    answers = iter([True, False])

    async def gate(kind):
        return next(answers)

    with pytest.raises(aa.BudgetDenied):
        _run(_async(Recorder(respond=_paged), gate=gate).daily_bars(TICKERS, "2y"))


def test_symbol_absent_from_every_page_is_absent():
    got = _run(_async(Recorder(respond=_paged)).daily_bars(["AAPL", "ZZZZ"], "1y"))
    assert set(got) == {"AAPL"}


def test_endless_pagination_is_a_miss(monkeypatch):
    monkeypatch.setattr(aa, "MAX_PAGES", 3)
    rec = Recorder(respond=lambda r: httpx.Response(200, json={"bars": {}, "next_page_token": "again"}))
    with pytest.raises(ap.AlpacaMiss, match="pages"):
        _run(_async(rec).daily_bars(["AAPL"], "1y"))
    assert len(rec.requests) == 3


# --- V262-11b: ranged daily bars ----------------------------------------------

def test_ranged_bars_match_the_sync_provider_and_clamp_the_end():
    start, end = date(2026, 9, 1), date(2026, 9, 25)
    rec = Recorder(respond=_paged)
    got = _run(_async(rec).daily_bars_between(TICKERS, start, end))
    sync = ap.AlpacaProvider("k", "s", "iex", client=SyncFake(_merged_raw()), now=lambda: NOW)
    want = sync.daily_bars_between(TICKERS, start, end)
    assert set(got) == set(want) == {"AAPL", "MSFT", "BRK-B"}
    for ticker in want:
        pd.testing.assert_frame_equal(got[ticker], want[ticker])
    first = rec.requests[0].url.params
    assert first["start"] == datetime(2026, 9, 1, tzinfo=timezone.utc).isoformat()
    assert first["end"] == (NOW - ap.SIP_DELAY).isoformat()      # end + 1 day is past now - 16 min


def test_a_past_range_keeps_its_own_end():
    rec = Recorder()
    _run(_async(rec).daily_bars_between(["AAPL"], date(2026, 8, 3), date(2026, 8, 7)))
    assert rec.requests[0].url.params["end"] == datetime(2026, 8, 8, tzinfo=timezone.utc).isoformat()
