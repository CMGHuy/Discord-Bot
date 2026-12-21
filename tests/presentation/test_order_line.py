"""v267 § 4: the order line, its cancel-by time and the earnings warning."""
import datetime as dt
from types import SimpleNamespace

import pytest

from swingbot import config
from swingbot.core.market.session import US_MARKET_TZ as NY
from swingbot.core.presentation import order_line as ol
from tests.planning.test_plan_engine_model import _plan

UTC = dt.timezone.utc


@pytest.fixture(autouse=True)
def _model_23x5(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "23x5")


def _limit(**kw):
    base = dict(entry_type="limit", direction="bullish", trigger_price=100.0, entry_price=None,
                stop_loss=95.0, tp1=110.0, created_at="2026-12-04T19:30:00-05:00",
                expiry_bars=3, status="PENDING", ext_eligible=True)
    base.update(kw)
    return _plan(**base)


def _moo(**kw):
    return _limit(entry_type="market", waits_next_open=True, **kw)


@pytest.mark.parametrize("plan, mode", [
    (_limit(), "ext"), (_limit(ext_eligible=False), "rth"), (_limit(ext_eligible=None), "rth"),
    (_moo(), "moo"),
])
def test_mode_follows_the_resting_model(plan, mode):
    assert ol.order_mode(plan) == mode


def _stop_entry(**kw):
    return _limit(entry_type="stop_entry", **kw)


@pytest.mark.parametrize("plan, mode", [
    (_stop_entry(origin="confluence"), "rth"),            # steps only in regular
    (_stop_entry(origin="strategy", direction="bearish", stop_loss=105.0), "rth"),
    (_stop_entry(origin="next_session"), "ext"),          # an outlook stop entry rests
    (_stop_entry(origin="next_session", direction="bearish", stop_loss=105.0), "ext"),
    (_limit(origin="confluence"), "ext"),
    (_limit(direction="bearish", stop_loss=105.0), "ext"),
    (_limit(entry_type="market"), "rth"),
])
def test_mode_matches_what_the_bot_rests_outside_regular(plan, mode):
    assert ol.order_mode(plan) == mode


def test_rth_model_never_rests(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert ol.order_mode(_limit()) == "rth"


def test_bar_count_plan_cancels_at_the_end_of_its_last_trade_date():
    assert ol.cancel_by(_limit()) == dt.datetime(2026, 12, 9, 20, 0, tzinfo=NY)


def test_an_evening_issue_counts_from_the_next_trade_date(monkeypatch):
    evening = _limit(created_at="2026-12-07T21:30:00-05:00", expiry_bars=1)
    assert ol.cancel_by(evening) == dt.datetime(2026, 12, 9, 20, 0, tzinfo=NY)
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert ol.cancel_by(evening) == dt.datetime(2026, 12, 8, 16, 0, tzinfo=NY)


def test_a_one_session_plan_cancels_at_its_session_end():
    outlook = _limit(entry_type="stop_entry", valid_session="2026-12-07")
    assert ol.cancel_by(outlook) == dt.datetime(2026, 12, 7, 20, 0, tzinfo=NY)


@pytest.mark.parametrize("plan", [
    _limit(status="ACTIVE"), _limit(entry_type="market"), _moo(),
])
def test_no_resting_entry_has_no_cancel_time(plan):
    assert ol.cancel_by(plan) is None


def test_a_cancel_time_already_past_is_none():
    assert ol.cancel_by(_limit(), now=dt.datetime(2026, 12, 9, 20, 0, tzinfo=NY)) is None
    assert ol.cancel_by(_limit(), now=dt.datetime(2026, 12, 9, 19, 0, tzinfo=NY)) is not None


def test_the_ext_order_lines():
    assert ol.order_lines(_limit()) == [
        "Order: entry limit 100.00 · stop 95.00 · target 110.00",
        "extended-hours / 23h eligible · cancel by Wed 20:00 ET 2026-12-09",
    ]


def test_the_regular_hours_line_and_the_moo_line():
    assert ol.order_lines(_limit(ext_eligible=False))[1] == (
        "entry fills in regular hours only · stop rests 23h · cancel by Wed 20:00 ET 2026-12-09")
    assert ol.order_lines(_moo()) == [
        "Order: entry market-on-open 100.00 · stop 95.00 · target 110.00",
        "market-on-open: fills at the 09:30 auction",
    ]


CANCEL = dt.datetime(2026, 12, 9, 20, 0, tzinfo=NY)


@pytest.mark.parametrize("report, note", [
    (dt.datetime(2026, 12, 7, 21, 5, tzinfo=UTC), "entry order rests through earnings 2026-12-07 after close"),
    (dt.datetime(2026, 12, 8, 12, 0, tzinfo=UTC), "entry order rests through earnings 2026-12-08 before open"),
    (dt.datetime(2026, 12, 8, 15, 0, tzinfo=UTC), None),     # 10:00 New York: intraday
    (dt.datetime(2026, 12, 10, 12, 0, tzinfo=UTC), None),    # after the cancel time
    (dt.datetime(2026, 12, 3, 21, 5, tzinfo=UTC), None),     # before the issue
])
def test_earnings_note_names_a_report_while_the_entry_rests(report, note):
    assert ol.earnings_note(_limit(), (report,), CANCEL) == note


def test_no_window_no_note_and_the_note_joins_the_lines():
    report = dt.datetime(2026, 12, 7, 21, 5, tzinfo=UTC)
    assert ol.earnings_note(_limit(), (report,), None) is None
    assert ol.order_lines(_limit(), earnings_reports=(report,))[-1] == (
        "entry order rests through earnings 2026-12-07 after close")


def test_the_doc_shape():
    assert ol.order_line_doc(_limit()) == {
        "entry": 100.0, "stop": 95.0, "target": 110.0, "mode": "ext",
        "mode_text": ol.MODE_TEXT["ext"],
        "cancel_by": "2026-12-09T20:00:00-05:00", "earnings_note": None}


def test_ticket_earnings_reads_a_confirmed_snapshot_only(monkeypatch):
    from swingbot.core.market.events import EarningsSnapshot
    from swingbot.core.scanning import execution_embeds as ee
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    report = dt.datetime(2026, 12, 7, 21, 5, tzinfo=UTC)
    snap = EarningsSnapshot(report, (report,), True, "yfinance")
    monkeypatch.setattr(ee, "earnings_snapshot", lambda t, **kw: snap)
    assert ee._ticket_earnings(_limit()) == (report,)
    monkeypatch.setattr(ee, "earnings_snapshot",
                        lambda t, **kw: EarningsSnapshot(report, (report,), False, "yfinance"))
    assert ee._ticket_earnings(_limit()) == ()
    monkeypatch.setattr(ee, "earnings_snapshot", lambda t, **kw: 1 / 0)
    assert ee._ticket_earnings(_limit()) == ()



def _counting_snapshot(monkeypatch, *reports) -> list:
    """Patch the ticket's earnings read; returns the tickers it was asked for."""
    from swingbot.core.market.events import EarningsSnapshot
    from swingbot.core.scanning import execution_embeds as ee
    calls = []

    def read(ticker, **kw):
        calls.append(ticker)
        return EarningsSnapshot(dt.datetime.now(UTC), reports, True, "test-stub")

    monkeypatch.setattr(ee, "earnings_snapshot", read)
    return calls


def _item(*, logged=True):
    return SimpleNamespace(paper_logged=logged, not_logged_reason=None if logged else "already open",
                           conf=SimpleNamespace(level=4))


@pytest.mark.parametrize("layer", ["off", "count"])
def test_ticket_earnings_never_fetches_outside_the_marketdata_layer(monkeypatch, layer):
    """In off/count the read is a synchronous yfinance call on the alert path."""
    from swingbot.core.scanning import execution_embeds as ee
    calls = _counting_snapshot(monkeypatch, dt.datetime(2026, 12, 7, 21, 5, tzinfo=UTC))
    monkeypatch.setattr(config, "MARKETDATA_LAYER", layer)
    assert ee._ticket_earnings(_limit()) == ()
    assert calls == []


def test_only_a_logged_ticket_reads_earnings(monkeypatch):
    from swingbot.core.scanning import execution_embeds as ee
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    calls = _counting_snapshot(monkeypatch)
    ee.build_ticket_embed(_item(logged=False), _limit())
    assert calls == []
    ee.build_ticket_embed(_item(), _limit())
    assert calls == ["AAPL"]


MORNING_REPORT = dt.datetime(2026, 12, 7, 12, 0, tzinfo=UTC)     # 07:00 New York


def test_the_alert_moment_drops_a_report_already_out():
    plan = _limit(created_at="2026-12-07")
    posted = dt.datetime(2026, 12, 7, 15, 0, tzinfo=UTC)         # 10:00 New York
    note = "entry order rests through earnings 2026-12-07 before open"
    assert ol.order_lines(plan, earnings_reports=(MORNING_REPORT,))[-1] == note
    lines = ol.order_lines(plan, earnings_reports=(MORNING_REPORT,), now=posted)
    assert note not in lines
    assert lines[-1].endswith("cancel by Thu 20:00 ET 2026-12-10")


@pytest.mark.parametrize("now, warned", [
    (dt.datetime(2026, 12, 7, 11, 0, tzinfo=UTC), True),
    (dt.datetime(2026, 12, 7, 15, 0, tzinfo=UTC), False),
])
def test_the_ticket_warns_only_about_a_report_after_the_alert(monkeypatch, now, warned):
    from swingbot.core.scanning import execution_embeds as ee
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    _counting_snapshot(monkeypatch, MORNING_REPORT)
    embed = ee.build_ticket_embed(_item(), _limit(created_at="2026-12-07"), now=now)
    assert ("rests through earnings" in embed.description) is warned


def test_the_ticket_takes_the_clock_when_no_alert_moment_is_given(monkeypatch):
    from swingbot.core.scanning import execution_embeds as ee
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    _counting_snapshot(monkeypatch, dt.datetime(2020, 1, 6, 12, 0, tzinfo=UTC))
    embed = ee.build_ticket_embed(_item(), _limit(created_at="2020-01-06"))
    assert "Order: entry limit" in embed.description
    assert "rests through earnings" not in embed.description


def test_the_doc_carries_the_servers_mode_text():
    assert ol.order_line_doc(_limit(ext_eligible=False))["mode_text"] == ol.RTH_ENTRY_TEXT


def test_the_regular_hours_text_is_plain_under_the_rth_model(monkeypatch):
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")
    assert ol._mode_text("rth") == "regular hours only"
