"""v263: the per-alert body `_deliver_alert` shared by `_send_alerts` and the alert
outbox sender, `_post_alert` returning the message, and the per-scan cap credit.

No pytest-asyncio in this repo -- coroutines are driven with asyncio.run()."""
import asyncio
import logging
import types

import pytest

from swingbot import config
from swingbot.commands.scanning import alerts


def _run(coro):
    return asyncio.run(coro)


class Chan:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    async def send(self, **kwargs):
        if self.fail:
            raise RuntimeError("discord down")
        self.sent.append(kwargs)
        return types.SimpleNamespace(id=len(self.sent) + 100)


class Embed:
    """Enough of an embed for the overflow footer."""
    def __init__(self, title):
        self.title, self.footer = title, None

    def set_footer(self, *, text):
        self.footer = types.SimpleNamespace(text=text)


def _plan(ticker, score=50):
    return types.SimpleNamespace(plan_id=f"p-{ticker}", ticker=ticker, horizon_key="2w",
                                 direction="bullish", score=score)


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(config, "DISCORD_CHANNEL_FIREHOSE_ID", "", raising=False)
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_SIMPLE_ID", "", raising=False)
    monkeypatch.setattr(alerts, "bot", types.SimpleNamespace(get_channel=lambda _id: None),
                        raising=False)
    monkeypatch.setattr(alerts, "_ordered_alerts", lambda batch, today=None: list(batch))
    monkeypatch.setattr(alerts, "log_posted", lambda *a, **k: None)
    monkeypatch.setattr(alerts, "_emit_alert_posted", lambda plan, analysed_at=None: None)
    monkeypatch.setattr(alerts.ui, "push_kwargs", lambda embed, **kw: {"embed": embed})


class View:
    def __init__(self, plan_id, author_id=None):
        self.plan_id, self.message = plan_id, None


# --- _post_alert ----------------------------------------------------------------

def test_post_alert_returns_the_sent_message_and_forwards_the_stamp(quiet, monkeypatch):
    seen = []
    monkeypatch.setattr(alerts, "_emit_alert_posted",
                        lambda plan, analysed_at=None: seen.append((plan.ticker, analysed_at)))
    chan = Chan()
    msg = _run(alerts._post_alert(chan, "E", None, _plan("AAPL"), False, View,
                                  analysed_at=1000.5))
    assert msg.id == 101
    assert seen == [("AAPL", 1000.5)]


def test_post_alert_without_a_stamp_forwards_none(quiet, monkeypatch):
    seen = []
    monkeypatch.setattr(alerts, "_emit_alert_posted",
                        lambda plan, analysed_at=None: seen.append(analysed_at))
    _run(alerts._post_alert(Chan(), "E", None, _plan("AAPL"), False, View))
    assert seen == [None]


# --- _deliver_alert -------------------------------------------------------------

def _deliver(dest, alert, **over):
    kwargs = dict(simple_channel=None, firehose_channel=None, firehose_id="",
                  route_by_confidence=False, apply_cooldown=False)
    kwargs.update(over)
    return _run(alerts._deliver_alert(dest, alert, **kwargs))


def test_deliver_alert_mirrors_first_then_posts_silenced(quiet):
    simple, main = Chan(), Chan()
    msg = _deliver(main, ("FULL", None, None, "MIRROR"), simple_channel=simple)
    assert [s["embed"] for s in simple.sent] == ["MIRROR"]
    assert main.sent[0]["embed"] == "FULL" and main.sent[0]["silent"] is True
    assert msg.id == 101


def test_deliver_alert_tolerates_a_three_tuple(quiet):
    main = Chan()
    _deliver(main, ("FULL", None, None))
    assert main.sent[0]["silent"] is False


def test_a_failed_post_returns_none_and_logs_the_batch_line(quiet, caplog):
    with caplog.at_level(logging.WARNING):
        assert _deliver(Chan(fail=True), ("FULL", None, None)) is None
    assert any("rest of the batch" in r.getMessage() for r in caplog.records)


def test_deliver_alert_records_the_post_only_with_the_cooldown_flag(quiet, monkeypatch):
    recorded = []
    monkeypatch.setattr(alerts.cooldown, "record", lambda plan, outcome: recorded.append(outcome))
    monkeypatch.setattr(alerts, "_destination", lambda dest, *a: dest)
    from swingbot.commands import views
    monkeypatch.setattr(views, "PlanActionView", View)
    _deliver(Chan(), ("FULL", None, _plan("AAPL")), apply_cooldown=True)
    _deliver(Chan(), ("FULL", None, _plan("MSFT")), apply_cooldown=False)
    assert recorded == ["posted"]


def test_deliver_alert_forwards_the_analysed_stamp(quiet, monkeypatch):
    seen = []
    monkeypatch.setattr(alerts, "_emit_alert_posted",
                        lambda plan, analysed_at=None: seen.append(analysed_at))
    _deliver(Chan(), ("FULL", None, None), analysed_at=1000.5)
    assert seen == [1000.5]


# --- cap credit -----------------------------------------------------------------

@pytest.fixture
def capped(quiet, monkeypatch):
    monkeypatch.setattr(config, "MAX_ALERTS_PER_SCAN", 3, raising=False)
    sent = []

    async def fake_deliver(destination, alert, **kwargs):
        sent.append(alert[0].title)
        return types.SimpleNamespace(id=1)

    monkeypatch.setattr(alerts, "_deliver_alert", fake_deliver)
    from swingbot.core.analytics import rank
    monkeypatch.setattr(rank, "follow_score", lambda plan: plan.score)
    return sent


def _batch(n):
    return [(Embed(f"T{i}"), None, _plan(f"T{i}", score=90 - i), None) for i in range(n)]


def test_no_credit_keeps_todays_cap(capped):
    _run(alerts._send_alerts(Chan(), _batch(4)))
    assert capped == ["T0", "T1", "T2"]


def test_early_posts_shrink_the_end_pass_cap(capped):
    batch = _batch(3)
    _run(alerts._send_alerts(Chan(), batch, cap_used=2))
    assert capped == ["T0"]
    assert batch[0][0].footer.text == "+2 more: T1 (89), T2 (88)"


def test_a_spent_cap_sends_nothing_and_does_not_crash(capped, caplog):
    with caplog.at_level(logging.INFO):
        _run(alerts._send_alerts(Chan(), _batch(2), cap_used=5))
    assert capped == []
    assert any("alert cap used by early posts" in r.getMessage() for r in caplog.records)


def test_send_then_short_credits_the_base_alerts_only(monkeypatch):
    calls = {}

    async def fake_send(destination, batch, route_by_confidence=False, *, apply_cooldown=False,
                        cap_used=0):
        calls["base"] = cap_used
        return []

    async def fake_short(destination, **kwargs):
        calls["short"] = kwargs
        return []

    monkeypatch.setattr(alerts, "_send_alerts", fake_send)
    monkeypatch.setattr(alerts, "post_short_universe", fake_short)
    _run(alerts.send_then_short(Chan(), [], cap_used=4))
    assert calls["base"] == 4
    assert "cap_used" not in calls["short"]


def test_send_then_short_defaults_to_no_credit(monkeypatch):
    seen = []

    async def fake_send(destination, batch, route_by_confidence=False, *, apply_cooldown=False,
                        cap_used=0):
        seen.append(cap_used)
        return []

    async def fake_short(destination, **kwargs):
        return []

    monkeypatch.setattr(alerts, "_send_alerts", fake_send)
    monkeypatch.setattr(alerts, "post_short_universe", fake_short)
    _run(alerts.send_then_short(Chan(), []))
    assert seen == [0]
