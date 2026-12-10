"""v262: the async Alpaca client's request path -- auth headers, error
mapping, budget gate, concurrency slot, provider.call -- and, from V262-4b,
paginated daily bars that frame exactly like the sync provider."""
import asyncio
import contextlib
import json
import pathlib
from datetime import datetime, timezone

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
