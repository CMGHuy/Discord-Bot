"""v263: the per-alert body `_deliver_alert` shared by `_send_alerts` and the alert
outbox sender, `_post_alert` returning the message, and the per-scan cap credit.

No pytest-asyncio in this repo -- coroutines are driven with asyncio.run()."""
import asyncio
import logging
import threading
import types
from collections import deque
from datetime import datetime, timezone

import discord
import pytest

from swingbot import config
from swingbot.commands.scanning import alert_delivery, alerts, lifecycle_delivery
from swingbot.core import presentation as ui
from swingbot.core.presentation.kinds import Kind
from swingbot.core.scanning import alert_outbox as ob
from swingbot.core.scanning.lifecycle_notifications import BlockedDelivery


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
    monkeypatch.setattr(alerts, "bot", types.SimpleNamespace(
        get_channel=lambda _id: None, add_view=lambda view, *, message_id=None: None),
                        raising=False)
    monkeypatch.setattr(alerts, "_ordered_alerts", lambda batch, today=None: list(batch))
    monkeypatch.setattr(alerts, "log_posted", lambda *a, **k: None)
    monkeypatch.setattr(alerts, "_emit_alert_posted", lambda plan, analysed_at=None, acked_at=None: None)
    monkeypatch.setattr(alerts.ui, "push_kwargs", lambda embed, **kw: {"embed": embed})


class View:
    def __init__(self, plan_id, author_id=None):
        self.plan_id, self.message = plan_id, None


# --- _post_alert ----------------------------------------------------------------

def test_post_alert_returns_the_sent_message_and_forwards_the_stamp(quiet, monkeypatch):
    seen = []
    monkeypatch.setattr(alerts, "_emit_alert_posted",
                        lambda plan, analysed_at=None, acked_at=None: seen.append((plan.ticker, analysed_at)))
    chan = Chan()
    msg = _run(alerts._post_alert(chan, "E", None, _plan("AAPL"), False, View,
                                  analysed_at=1000.5))
    assert msg.id == 101
    assert seen == [("AAPL", 1000.5)]


def test_post_alert_without_a_stamp_forwards_none(quiet, monkeypatch):
    seen = []
    monkeypatch.setattr(alerts, "_emit_alert_posted",
                        lambda plan, analysed_at=None, acked_at=None: seen.append(analysed_at))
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
                        lambda plan, analysed_at=None, acked_at=None: seen.append(analysed_at))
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


# --- alert_delivery: the outbox sender and the waker ----------------------------

AT = datetime(2026, 12, 3, 15, tzinfo=timezone.utc)
FULL = ui.push_embed(Kind.SETUP_ALERT, "AAPL", "bullish", "Lv4")
MIRROR = ui.push_embed(Kind.SETUP_SIMPLE, "AAPL", "bullish", "Lv4")


def _event(*, embed=FULL, simple=MIRROR, chart=None, channel="42", analysed_at=1000.5):
    payload = dict(plan_id="p-AAPL", ticker="AAPL", occurred_at=AT.isoformat(),
                   analysed_at=analysed_at, embed=ob.embed_to_doc(embed),
                   simple_embed=ob.embed_to_doc(simple), chart_path=chart)
    return dict(event_id="E1", kind="alert", lease_token="tok", queued_at=AT.isoformat(),
                attempt_count=1, target_channel_id=channel, payload=payload)


class Bot:
    def __init__(self, channel=None, fetch_error=None):
        self.channel, self.fetch_error, self.fetched = channel, fetch_error, []

    def get_channel(self, channel_id):
        return self.channel

    async def fetch_channel(self, channel_id):
        self.fetched.append(channel_id)
        if self.fetch_error is not None:
            raise self.fetch_error
        return Chan()


class FakePosts:
    """alert_posts as the already-posted check reads it."""
    def __init__(self, *posted):
        self.posted = set(posted)

    def posted_for_plan(self, ticker, plan_id):
        return (ticker, plan_id) in self.posted


@pytest.fixture
def sender(monkeypatch):
    """Records what send_alert_event hands to _deliver_alert."""
    state = {"plan": _plan("AAPL"), "held": False, "recorded": [], "calls": [], "msg_id": 777,
             "posts": FakePosts(), "row_marks": []}
    monkeypatch.setattr(alert_delivery.cooldown, "alert_posts_repo", lambda: state["posts"])
    monkeypatch.setattr(alert_delivery, "_load_plan", lambda plan_id: state["plan"])
    monkeypatch.setattr(alert_delivery, "_mark_row",
                        lambda event_id, updates: state["row_marks"].append(dict(updates)))
    monkeypatch.setattr(alert_delivery.cooldown, "suppressed", lambda plan: state["held"])
    monkeypatch.setattr(alert_delivery.cooldown, "record",
                        lambda plan, outcome: state["recorded"].append(outcome))
    monkeypatch.setattr(alerts, "_simple_alert_channel", lambda: "SIMPLE")
    monkeypatch.setattr(config, "DISCORD_CHANNEL_FIREHOSE_ID", "", raising=False)

    async def fake_deliver(destination, alert, **kwargs):
        state["calls"].append((destination, alert, kwargs))
        return None if state["msg_id"] is None else types.SimpleNamespace(id=state["msg_id"])

    monkeypatch.setattr(alerts, "_deliver_alert", fake_deliver)
    return state


def test_a_filled_row_posts_its_stored_embeds_with_the_scheduled_flags(sender, tmp_path):
    chart = tmp_path / "a.png"
    chart.write_bytes(b"png")
    dest = Chan()
    assert _run(alert_delivery.send_alert_event(Bot(dest), _event(chart=str(chart)))) == "777"
    [(destination, alert, kwargs)] = sender["calls"]
    assert destination is dest
    assert alert[0].to_dict() == FULL.to_dict() and alert[0].push_text == FULL.push_text
    assert alert[1] == str(chart) and alert[2] is sender["plan"]
    assert alert[3].to_dict() == MIRROR.to_dict()
    on_mirrored = kwargs.pop("on_mirrored")
    assert on_mirrored.func is alert_delivery._note_mirror and on_mirrored.args == ("E1",)
    assert kwargs == dict(simple_channel="SIMPLE", firehose_channel=None, firehose_id="",
                          route_by_confidence=True, apply_cooldown=True, analysed_at=1000.5,
                          mirror_landed=False, reraise=True)


def test_a_purged_chart_posts_without_the_image(sender):
    _run(alert_delivery.send_alert_event(Bot(Chan()), _event(chart="/no/such/chart.png")))
    assert sender["calls"][0][1][1] is None


def test_an_unfilled_stub_posts_the_plan_fallback_after_the_hold(sender, monkeypatch):
    built = []
    monkeypatch.setattr(alert_delivery, "build_strategy_alert_embed",
                        lambda plan: built.append(plan) or "FALLBACK")
    out = _run(alert_delivery.send_alert_event(Bot(Chan()), _event(embed=None, simple=None)))
    assert out == "777" and built == [sender["plan"]]
    [(_, alert, _)] = sender["calls"]
    assert alert == ("FALLBACK", None, sender["plan"], None)


def test_a_cooldown_hold_acknowledges_without_posting(sender):
    sender["held"] = True
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), _event())) == alert_delivery.HELD
    assert sender["recorded"] == ["suppressed"] and sender["calls"] == []


def test_a_missing_plan_is_blocked_not_dropped(sender):
    sender["plan"] = None
    with pytest.raises(BlockedDelivery) as err:
        _run(alert_delivery.send_alert_event(Bot(Chan()), _event()))
    assert err.value.code == "malformed_payload"


@pytest.mark.parametrize("channel", [None, "", "abc", "0", "-5"])
def test_an_unresolvable_channel_id_is_blocked(sender, channel):
    with pytest.raises(BlockedDelivery) as err:
        _run(alert_delivery.send_alert_event(Bot(Chan()), _event(channel=channel)))
    assert err.value.code == "destination_unresolved"


@pytest.mark.parametrize("error,code", [
    (discord.NotFound(types.SimpleNamespace(status=404, reason="nf"), "gone"), "channel_unavailable"),
    (discord.Forbidden(types.SimpleNamespace(status=403, reason="no"), "denied"), "permission_denied"),
])
def test_an_uncached_channel_is_fetched_and_its_errors_block(sender, error, code):
    bot = Bot(channel=None, fetch_error=error)
    with pytest.raises(BlockedDelivery) as err:
        _run(alert_delivery.send_alert_event(bot, _event()))
    assert err.value.code == code and bot.fetched == [42]


def test_a_failed_post_raises_so_the_drain_retries(sender):
    sender["msg_id"] = None
    with pytest.raises(RuntimeError, match="alert_send_failed"):
        _run(alert_delivery.send_alert_event(Bot(Chan()), _event()))


class Repo:
    def __init__(self, events):
        self.events, self.acks, self.retries = deque(events), [], []

    def claim_one(self, owner, *, now, results_healthy=True):
        return self.events.popleft() if self.events else None

    def acknowledge(self, event_id, token, message_id, *, now):
        self.acks.append((event_id, message_id))
        return True

    def reschedule(self, event_id, token, *, now, delay_s, error_code, blocked):
        self.retries.append((event_id, error_code))
        return True

    def prune_delivered(self, *, now, publish_since=None):
        return 0


def test_a_claimed_unacked_row_is_resent_once(sender):
    """Discord down on the first claim: rescheduled, then delivered once on the next."""
    sender["msg_id"] = None
    repo = Repo([_event()])
    _run(lifecycle_delivery.deliver_lifecycle_tick(Bot(Chan()), repo=repo, now=lambda: AT))
    assert repo.retries == [("E1", "send_failed")] and repo.acks == []
    sender["msg_id"] = 778
    repo.events.append(_event())
    _run(lifecycle_delivery.deliver_lifecycle_tick(Bot(Chan()), repo=repo, now=lambda: AT))
    assert repo.acks == [("E1", "778")]
    assert len(sender["calls"]) == 2


def test_waker_coalesces_to_one_running_and_one_queued(monkeypatch):
    calls = []

    async def main():
        gate = asyncio.Event()

        async def fake_tick(bot, **kwargs):
            calls.append(bot)
            if len(calls) == 1:
                await gate.wait()
            return {}

        monkeypatch.setattr(lifecycle_delivery, "deliver_lifecycle_tick", fake_tick)
        wake = alert_delivery.waker("BOT", asyncio.get_running_loop())
        await asyncio.to_thread(wake)
        await asyncio.sleep(0.05)
        for _ in range(3):
            await asyncio.to_thread(wake)
        gate.set()
        await asyncio.sleep(0.1)
        await asyncio.to_thread(wake)            # idle again: a fresh wake runs a fresh tick
        await asyncio.sleep(0.1)

    asyncio.run(main())
    assert calls == ["BOT", "BOT", "BOT"]


def test_a_failing_tick_is_swallowed_and_the_waker_recovers(monkeypatch):
    calls = []

    async def main():
        async def boom(bot, **kwargs):
            calls.append(bot)
            raise RuntimeError("db down")

        monkeypatch.setattr(lifecycle_delivery, "deliver_lifecycle_tick", boom)
        wake = alert_delivery.waker("BOT", asyncio.get_running_loop())
        wake()
        await asyncio.sleep(0.05)
        wake()
        await asyncio.sleep(0.05)

    asyncio.run(main())
    assert calls == ["BOT", "BOT"]


def test_waking_a_closed_loop_never_raises():
    loop = asyncio.new_event_loop()
    loop.close()
    wake = alert_delivery.waker("BOT", loop)
    wake()
    assert wake._running is False                # a stuck flag would swallow every later wake
    wake()
    assert wake._running is False and wake._pending is False


def test_waker_is_safe_from_many_threads(monkeypatch):
    calls = []

    async def main():
        async def fake_tick(bot, **kwargs):
            calls.append(bot)
            await asyncio.sleep(0.2)
            return {}

        monkeypatch.setattr(lifecycle_delivery, "deliver_lifecycle_tick", fake_tick)
        wake = alert_delivery.waker("BOT", asyncio.get_running_loop())
        threads = [threading.Thread(target=wake) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            await asyncio.to_thread(t.join)
        await asyncio.sleep(0.6)

    asyncio.run(main())
    assert 1 <= len(calls) <= 3


def test_a_plan_already_posted_is_held_even_with_the_cooldown_off(sender, monkeypatch):
    monkeypatch.setattr(config, "ALERT_SYMBOL_COOLDOWN_HOURS", 0, raising=False)
    sender["posts"].posted.add(("AAPL", "p-AAPL"))
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), _event())) == alert_delivery.HELD
    assert sender["calls"] == [] and sender["recorded"] == []


class FetchingBot:
    """The alerts channel is either cached or has to be fetched."""
    def __init__(self, channel, cached):
        self.channel, self.cached = channel, cached

    def get_channel(self, channel_id):
        return self.channel if self.cached else None

    async def fetch_channel(self, channel_id):
        return self.channel


@pytest.mark.parametrize("cached", [True, False])
@pytest.mark.parametrize("mirror_fails", [True, False])
@pytest.mark.parametrize("trades_id,silent", [("42", True), ("43", False)])
def test_the_alerts_channel_never_pings_without_a_mirror(
        quiet, monkeypatch, cached, mirror_fails, trades_id, silent):
    """mirror_fails False = the mirror is unset: either way the post decides its own silence."""
    from swingbot.commands import views
    monkeypatch.setattr(views, "PlanActionView", View)
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_ID", trades_id, raising=False)
    monkeypatch.setattr(alert_delivery, "_load_plan", lambda plan_id: _plan("AAPL"))
    monkeypatch.setattr(alert_delivery.cooldown, "already_posted", lambda plan: False)
    monkeypatch.setattr(alert_delivery.cooldown, "suppressed", lambda plan: False)
    monkeypatch.setattr(alert_delivery.cooldown, "record", lambda plan, outcome: None)
    mirror = Chan(fail=True) if mirror_fails else None
    monkeypatch.setattr(alerts, "_simple_alert_channel", lambda: mirror)
    dest = Chan()
    _run(alert_delivery.send_alert_event(FetchingBot(dest, cached), _event()))
    [kwargs] = dest.sent
    assert kwargs["silent"] is silent


def test_a_configured_firehose_is_handed_to_the_delivery(sender, monkeypatch):
    monkeypatch.setattr(config, "DISCORD_CHANNEL_FIREHOSE_ID", "99", raising=False)
    dest, firehose = Chan(), Chan()

    class ByIdBot:
        def get_channel(self, channel_id):
            return {42: dest, 99: firehose}[channel_id]

    _run(alert_delivery.send_alert_event(ByIdBot(), _event()))
    [(_, _, kwargs)] = sender["calls"]
    assert kwargs["firehose_channel"] is firehose and kwargs["firehose_id"] == "99"


def test_a_channel_that_cannot_send_is_blocked(sender):
    with pytest.raises(BlockedDelivery) as err:
        _run(alert_delivery.send_alert_event(Bot(object()), _event()))
    assert err.value.code == "channel_unavailable" and sender["calls"] == []


def test_a_wake_after_a_cancelled_drain_runs_a_new_tick(monkeypatch):
    calls = []

    async def main():
        async def fake_tick(bot, **kwargs):
            calls.append(bot)
            if len(calls) == 1:
                await asyncio.Event().wait()
            return {}

        monkeypatch.setattr(lifecycle_delivery, "deliver_lifecycle_tick", fake_tick)
        async def until(condition, what):
            # poll the real condition, never a fixed sleep: a loaded CI runner can
            # stall the loop for longer than any guessed delay
            for _ in range(400):
                if condition():
                    return
                await asyncio.sleep(0.01)
            raise AssertionError(f"timed out waiting for {what}")

        wake = alert_delivery.waker("BOT", asyncio.get_running_loop())
        wake()
        await until(lambda: len(calls) == 1, "the first tick to start")
        [drain] = asyncio.all_tasks() - {asyncio.current_task()}
        wake()                                   # queued behind the drain about to die
        drain.cancel()
        await until(drain.done, "the cancelled drain to finish")
        assert drain.cancelled()
        wake()
        await until(lambda: len(calls) == 2, "the new tick to run")
        await asyncio.sleep(0.05)               # and nothing extra runs after it

    asyncio.run(main())
    assert calls == ["BOT", "BOT"]


# --- branch review 2: a plan that ended before its row was sent ------------------

@pytest.mark.parametrize("status", ["CANCELLED", "CLOSED"])
def test_a_plan_ended_before_delivery_is_acknowledged_without_posting(sender, status, caplog):
    sender["plan"].status = status
    with caplog.at_level(logging.INFO, logger=alert_delivery.log.name):
        assert _run(alert_delivery.send_alert_event(Bot(Chan()), _event())) == alert_delivery.STALE
    assert sender["calls"] == [] and sender["recorded"] == []
    assert any("p-AAPL" in r.getMessage() and status.lower() in r.getMessage()
               for r in caplog.records)


def test_an_outlook_plan_past_its_session_is_not_posted(sender, monkeypatch):
    import datetime as dt
    monkeypatch.setattr(alert_delivery, "market_today", lambda: dt.date(2026, 12, 4))
    sender["plan"].valid_session = "2026-12-03"
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), _event())) == alert_delivery.STALE
    assert sender["calls"] == []


@pytest.mark.parametrize("status,session", [("PENDING", "2026-12-04"), ("ACTIVE", None),
                                            ("PARTIAL", None), (None, None)])
def test_a_live_plan_still_posts(sender, monkeypatch, status, session):
    import datetime as dt
    monkeypatch.setattr(alert_delivery, "market_today", lambda: dt.date(2026, 12, 4))
    sender["plan"].status, sender["plan"].valid_session = status, session
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), _event())) == "777"
