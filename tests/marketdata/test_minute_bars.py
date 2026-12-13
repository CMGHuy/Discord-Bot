"""v267 V267-1: 1-minute Alpaca bars, router.minute_bars_since, the overnight feed check."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from alpaca.data.models import BarSet

from swingbot import config
from swingbot.core.marketdata.providers import alpaca_provider as ap
from swingbot.core.marketdata.providers import router

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ops"))
import overnight_feed_check as ofc  # noqa: E402

NOW = datetime(2026, 12, 8, 7, 15, tzinfo=timezone.utc)   # Tue 02:15 ET, overnight phase


def _raw(symbol, stamps):
    return {symbol: [{"t": t, "o": 10.0, "h": 10.5, "l": 9.5, "c": 10.2, "v": 300, "n": 3, "vw": 10.1}
                     for t in stamps]}


class FakeClient:
    def __init__(self, bars=None, exc=None):
        self.bars, self.exc, self.requests = bars, exc, []

    def get_stock_bars(self, req):
        self.requests.append(req)
        if self.exc:
            raise self.exc
        return self.bars


def _prov(client):
    return ap.AlpacaProvider("k", "s", "iex", client=client, now=lambda: NOW)


# --- provider ---------------------------------------------------------------
def test_1min_joins_the_history_timeframes():
    assert ap.HISTORY_TIMEFRAMES["1min"].value == "1Min"
    assert set(ap.HISTORY_TIMEFRAMES) == {"15min", "30min", "1d", "1min"}


def test_minute_bars_ask_the_live_feed_raw_without_the_sip_clamp():
    c = FakeClient(bars=_raw("AAPL", ["2026-12-08T07:13:00Z", "2026-12-08T07:14:00Z"]))
    out = _prov(c).minute_bars("AAPL", NOW - timedelta(minutes=2), NOW)
    req = c.requests[0]
    assert req.symbol_or_symbols == ["AAPL"] and req.timeframe.value == "1Min"
    assert str(req.feed.value) == "iex" and str(req.adjustment.value) == "raw"
    assert req.end == NOW.replace(tzinfo=None)          # not clamped to NOW - 16 min
    assert list(out.columns) == ["open", "high", "low", "close", "volume"]
    assert str(out.index.tz) == "UTC" and len(out) == 2


@pytest.mark.parametrize("bars", [{}, {"AAPL": []}, None])
def test_minute_bars_without_bars_is_none(bars):
    assert _prov(FakeClient(bars=bars)).minute_bars("AAPL", NOW - timedelta(minutes=2), NOW) is None


def test_minute_bars_class_share_uses_the_dotted_symbol():
    c = FakeClient(bars=_raw("BRK.B", ["2026-12-08T07:14:00Z"]))
    assert len(_prov(c).minute_bars("BRK-B", NOW - timedelta(minutes=2), NOW)) == 1
    assert c.requests[0].symbol_or_symbols == ["BRK.B"]


def test_minute_bars_errors_are_misses():
    with pytest.raises(ap.AlpacaMiss):
        _prov(FakeClient(exc=RuntimeError("500"))).minute_bars("AAPL", NOW - timedelta(minutes=2), NOW)
    err = Exception("forbidden")
    err.status_code = 403
    with pytest.raises(ap.AlpacaAuthError):
        _prov(FakeClient(exc=err)).minute_bars("AAPL", NOW - timedelta(minutes=2), NOW)


# --- router -----------------------------------------------------------------
def _frame(*minutes_before_now):
    idx = pd.DatetimeIndex([NOW - timedelta(minutes=m) for m in minutes_before_now], name="timestamp")
    return pd.DataFrame({"open": 10.0, "high": 10.5, "low": 9.5, "close": 10.2, "volume": 300.0}, index=idx)


class FakeProvider:
    def __init__(self, frame=None, exc=None):
        self.frame, self.exc, self.calls = frame, exc, []

    def minute_bars(self, ticker, start, end):
        self.calls.append((ticker, start, end))
        if self.exc:
            raise self.exc
        return self.frame


@pytest.fixture
def enabled(monkeypatch):
    for attr, value in (("ALPACA_ENABLED", True), ("ALPACA_API_KEY_ID", "k"), ("ALPACA_API_SECRET_KEY", "s"),
                        ("ALPACA_TIMEOUT_SECONDS", 0.5), ("ALPACA_BARS_TIMEOUT_SECONDS", 0.5),
                        ("ALPACA_BREAKER_FAILURES", 2), ("ALPACA_BREAKER_COOLDOWN_SECONDS", 60)):
        monkeypatch.setattr(config, attr, value)
    router.reset()
    yield
    router.reset()


def _use(monkeypatch, prov):
    monkeypatch.setattr(router, "_provider_factory", lambda *a: prov)
    return prov


def test_rows_since_the_last_poll_up_to_now(enabled, monkeypatch):
    prov = _use(monkeypatch, FakeProvider(_frame(3, 2, 1, 0)))
    out = router.minute_bars_since("AAPL", NOW - timedelta(minutes=3), NOW)
    # since < start <= now - 1 min: the 3-min bar was consumed, the NOW bar is still forming
    assert list(out.index) == [NOW - timedelta(minutes=2), NOW - timedelta(minutes=1)]
    assert out.attrs["source"] == "alpaca"
    assert prov.calls == [("AAPL", NOW - timedelta(minutes=3), NOW)]


def test_an_unsorted_answer_is_sorted_and_cut_at_the_last_completed_bar(enabled, monkeypatch):
    _use(monkeypatch, FakeProvider(_frame(1, -1, 3, 2)))     # -1: stamped after NOW
    out = router.minute_bars_since("AAPL", NOW - timedelta(minutes=4), NOW)
    assert list(out.index) == [NOW - timedelta(minutes=m) for m in (3, 2, 1)]


def test_a_bar_exactly_at_the_lag_limit_is_kept_one_second_older_is_not(enabled, monkeypatch):
    since = NOW - timedelta(minutes=10)
    _use(monkeypatch, FakeProvider(_frame(5, 2)))
    assert router.minute_bars_since("AAPL", since, NOW) is not None
    router.reset()      # the provider is cached per key; rebuild it for the second fake
    old = _frame(5).set_axis([NOW - router.MINUTE_BARS_MAX_LAG - timedelta(seconds=1)])
    _use(monkeypatch, FakeProvider(old))
    assert router.minute_bars_since("AAPL", since, NOW) is None
    assert router.MINUTE_BARS_MAX_LAG == timedelta(seconds=120)


def test_disabled_alpaca_is_none_without_a_call(monkeypatch):
    monkeypatch.setattr(config, "ALPACA_ENABLED", False)
    router.reset()
    prov = _use(monkeypatch, FakeProvider(_frame(0)))
    assert router.minute_bars_since("AAPL", NOW - timedelta(minutes=1), NOW) is None
    assert prov.calls == []


def test_an_ineligible_ticker_is_none_without_a_call(enabled, monkeypatch):
    prov = _use(monkeypatch, FakeProvider(_frame(0)))
    assert router.minute_bars_since("^VIX", NOW - timedelta(minutes=1), NOW) is None
    assert prov.calls == []


@pytest.mark.parametrize("prov", [FakeProvider(exc=ap.AlpacaMiss("500")), FakeProvider(None),
                                  FakeProvider(_frame(5, 4)), FakeProvider(_frame(0))])
def test_miss_empty_or_nothing_after_since_is_none(enabled, monkeypatch, prov):
    _use(monkeypatch, prov)
    assert router.minute_bars_since("AAPL", NOW - timedelta(minutes=2), NOW) is None


def test_naive_datetimes_are_refused(enabled):
    with pytest.raises(ValueError):
        router.minute_bars_since("AAPL", datetime(2026, 12, 8, 7, 0), NOW)


# --- ops check (decision logic, no network) ---------------------------------
def _probe(feed, trade_s=None, quote_s=None, bars=0, bar_s=None, error=""):
    at = lambda s: None if s is None else NOW - timedelta(seconds=s)
    return ofc.FeedProbe(feed, at(trade_s), at(quote_s), bars, at(bar_s), error)


def test_summary_names_the_first_feed_serving_fresh_quotes_and_bars():
    probes = [_probe("iex", trade_s=30000), _probe("sip", error="subscription does not permit"),
              _probe("overnight", trade_s=20, quote_s=5, bars=12, bar_s=60)]
    assert ofc.summarise(probes, NOW) == {"quotes_feed": "overnight", "bars_feed": "overnight",
                                          "trades_feed": "overnight"}


def test_summary_without_any_fresh_feed_is_all_none():
    probes = [_probe("iex", trade_s=30000, quote_s=30000, bars=0)]
    assert ofc.summarise(probes, NOW) == {"quotes_feed": None, "bars_feed": None, "trades_feed": None}


def test_results_table_has_one_row_per_feed_and_the_phase():
    text = ofc.results_table([_probe("iex", trade_s=30000), _probe("overnight", 20, 5, 12, 60)],
                             NOW, "overnight")
    assert "| iex |" in text and "| overnight |" in text and "phase `overnight`" in text
    assert ofc.FRESH_S == 300 and ofc.FEEDS == ("iex", "sip", "overnight", "boats")


def test_exit_code_is_2_outside_overnight_0_when_served_1_when_not():
    served = {"quotes_feed": "overnight", "bars_feed": "overnight", "trades_feed": "overnight"}
    assert ofc.exit_code("regular", served) == 2
    assert ofc.exit_code("overnight", served) == 0
    assert ofc.exit_code("overnight", {**served, "bars_feed": None}) == 1


class _ProbeClient:
    """The three reads probe_feed makes; bars come back as alpaca-py's real BarSet."""
    def __init__(self, bid=10.0, exc=None):
        self.bid, self.exc = bid, exc

    def get_stock_bars(self, req):
        if self.exc:
            raise self.exc
        return BarSet(_raw("AAPL", ["2026-12-08T07:14:00Z"]))

    def get_stock_latest_trade(self, req):
        return {"AAPL": SimpleNamespace(timestamp=NOW)}

    def get_stock_latest_quote(self, req):
        return {"AAPL": SimpleNamespace(timestamp=NOW, bid_price=self.bid, ask_price=10.1)}


def test_probe_feed_reads_trade_quote_and_bars():
    probe = ofc.probe_feed(_ProbeClient(), "overnight", "AAPL", NOW)
    assert probe == ofc.FeedProbe("overnight", NOW, NOW, 1, NOW - timedelta(minutes=1))


def test_probe_feed_ignores_a_one_sided_quote():
    assert ofc.probe_feed(_ProbeClient(bid=0), "iex", "AAPL", NOW).quote_at is None


def test_probe_feed_records_a_refusal_instead_of_raising():
    probe = ofc.probe_feed(_ProbeClient(exc=RuntimeError("not permitted")), "sip", "AAPL", NOW)
    assert probe == ofc.FeedProbe("sip", None, None, 0, None, "RuntimeError: not permitted")
