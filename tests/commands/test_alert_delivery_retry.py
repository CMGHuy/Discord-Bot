"""v263 whole-branch review, finding 1: a retried `alert` row never re-posts its
simple-channel mirror, a permanent Discord 4xx blocks instead of retrying, an
`alert` row gives up after a capped number of attempts, and a send the drain's
timeout cancelled after Discord accepted it is never posted a second time.

No pytest-asyncio in this repo -- coroutines are driven with asyncio.run()."""
import asyncio
import logging
import types

import discord
import pytest

from swingbot import config
from swingbot.commands.scanning import alert_delivery, alerts, lifecycle_delivery
from swingbot.core.scanning.lifecycle_notifications import BlockedDelivery
from tests.commands.test_alert_delivery import (  # noqa: F401 (fixture)
    AT, Bot, Chan, FakePosts, Repo, View, _event, _plan, _run, quiet,
)


class Recorded(FakePosts):
    """alert_posts: `record(plan, "posted")` makes `already_posted` true."""
    def add_posted(self, plan):
        self.posted.add((plan.ticker, plan.plan_id))


def _http(cls, status):
    return cls(types.SimpleNamespace(status=status, reason="x"), "rejected")


class Failing(Chan):
    """A channel whose sends raise `error` (or succeed once `error` is None)."""
    def __init__(self, error):
        super().__init__()
        self.error, self.attempts = error, 0

    async def send(self, **kwargs):
        self.attempts += 1
        if self.error is not None:
            raise self.error
        return await super().send(**kwargs)


@pytest.fixture
def live(quiet, monkeypatch):
    """The real `_deliver_alert` behind send_alert_event; Discord, alert_posts
    and the outbox row's mirror mark are fakes."""
    from swingbot.commands import views
    state = {"posts": Recorded(), "recorded": [], "marked": [], "simple": Chan(),
             "row_marks": []}
    monkeypatch.setattr(views, "PlanActionView", View)
    monkeypatch.setattr(alerts, "record_feed_post", lambda embed, ticker: None)
    monkeypatch.setattr(alert_delivery, "_load_plan", lambda plan_id: _plan("AAPL"))
    monkeypatch.setattr(alert_delivery.cooldown, "alert_posts_repo", lambda: state["posts"])
    monkeypatch.setattr(alert_delivery.cooldown, "suppressed", lambda plan: False)

    def record(plan, outcome):
        state["recorded"].append(outcome)
        if outcome == "posted":
            state["posts"].add_posted(plan)

    monkeypatch.setattr(alert_delivery.cooldown, "record", record)
    monkeypatch.setattr(alerts, "_simple_alert_channel", lambda: state["simple"])
    monkeypatch.setattr(alert_delivery, "_mark_mirror",
                        lambda event_id: state["marked"].append(event_id))
    monkeypatch.setattr(alert_delivery, "_mark_row",
                        lambda event_id, updates: state["row_marks"].append(dict(updates)))
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_ID", "", raising=False)
    alert_delivery._IN_FLIGHT.clear()
    return state


def _marked(event, state):
    """The row as the next claim reads it once the mirror mark is stored."""
    if state["marked"]:
        event["payload"][alert_delivery.MIRROR_POSTED] = True
    return event


# --- the mirror is posted once per row ---------------------------------------------

def test_a_retried_row_never_reposts_the_mirror(live):
    dest = Failing(RuntimeError("discord down"))
    event = _event()
    with pytest.raises(RuntimeError):
        _run(alert_delivery.send_alert_event(Bot(dest), event))
    assert len(live["simple"].sent) == 1 and live["marked"] == ["E1"]
    dest.error = None
    out = _run(alert_delivery.send_alert_event(Bot(dest), _marked(event, live)))
    assert out == "101"
    assert len(live["simple"].sent) == 1                # still the one mirror
    assert dest.sent[0]["silent"] is True               # the mirror already pinged


def test_a_mirror_that_failed_is_tried_again_on_the_retry(live):
    live["simple"] = Chan(fail=True)
    dest = Failing(RuntimeError("discord down"))
    with pytest.raises(RuntimeError):
        _run(alert_delivery.send_alert_event(Bot(dest), _event()))
    assert live["marked"] == []


def test_a_lost_mirror_mark_never_costs_the_alert(live, monkeypatch, caplog):
    def broken(event_id):
        raise RuntimeError("db gone")

    monkeypatch.setattr(alert_delivery, "_mark_mirror", broken)
    dest = Chan()
    with caplog.at_level(logging.WARNING):
        assert _run(alert_delivery.send_alert_event(Bot(dest), _event())) == "101"
    assert len(dest.sent) == 1
    assert any("mirror" in r.getMessage() for r in caplog.records)


def test_deliver_alert_with_the_mirror_landed_posts_no_mirror(quiet):
    simple, main = Chan(), Chan()
    _run(alerts._deliver_alert(main, ("FULL", None, None, "MIRROR"), simple_channel=simple,
                               firehose_channel=None, firehose_id="",
                               route_by_confidence=False, apply_cooldown=False,
                               mirror_landed=True))
    assert simple.sent == [] and main.sent[0]["silent"] is True


def test_deliver_alert_reraises_only_when_asked(quiet):
    kwargs = dict(simple_channel=None, firehose_channel=None, firehose_id="",
                  route_by_confidence=False, apply_cooldown=False)
    assert _run(alerts._deliver_alert(Chan(fail=True), ("FULL", None, None), **kwargs)) is None
    with pytest.raises(RuntimeError, match="discord down"):
        _run(alerts._deliver_alert(Chan(fail=True), ("FULL", None, None), reraise=True, **kwargs))


# --- a permanent 4xx blocks ------------------------------------------------------------

@pytest.mark.parametrize("error,code", [
    (_http(discord.HTTPException, 400), "malformed_payload"),     # an oversized embed, "" field
    (_http(discord.HTTPException, 413), "malformed_payload"),
    (_http(discord.Forbidden, 403), "permission_denied"),
    (_http(discord.NotFound, 404), "channel_unavailable"),
])
def test_a_rejected_post_is_blocked(live, error, code):
    with pytest.raises(BlockedDelivery) as err:
        _run(alert_delivery.send_alert_event(Bot(Failing(error)), _event()))
    assert err.value.code == code


@pytest.mark.parametrize("status", [429, 500, 503])
def test_a_transient_http_error_still_retries(live, status):
    with pytest.raises(discord.HTTPException):
        _run(alert_delivery.send_alert_event(Bot(Failing(_http(discord.HTTPException, status))),
                                             _event()))


def test_the_drain_blocks_a_rejected_row(live):
    repo = Repo([_event()])
    dest = Failing(_http(discord.HTTPException, 400))
    counts = _run(lifecycle_delivery.deliver_lifecycle_tick(Bot(dest), repo=repo, now=lambda: AT))
    assert repo.retries == [("E1", "malformed_payload")] and counts["blocked"] == 1


# --- attempts are capped for alert rows -----------------------------------------------

class CapRepo(Repo):
    def __init__(self, events):
        super().__init__(events)
        self.blocked = []

    def reschedule(self, event_id, token, *, now, delay_s, error_code, blocked):
        self.blocked.append(blocked)
        return super().reschedule(event_id, token, now=now, delay_s=delay_s,
                                  error_code=error_code, blocked=blocked)


def _failing_row(attempt, kind="alert"):
    event = _event()
    event.update(attempt_count=attempt, kind=kind)
    return event


def test_an_alert_row_gives_up_after_the_last_attempt(live, caplog):
    repo = CapRepo([_failing_row(lifecycle_delivery.ALERT_MAX_ATTEMPTS)])
    with caplog.at_level(logging.ERROR):
        _run(lifecycle_delivery.deliver_lifecycle_tick(Bot(Failing(RuntimeError("down"))),
                                                       repo=repo, now=lambda: AT))
    assert repo.acks == [("E1", lifecycle_delivery.ABANDONED)] and repo.retries == []
    assert any("abandoned" in r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR)


def test_a_blocked_alert_row_gives_up_too(live):
    repo = CapRepo([_failing_row(lifecycle_delivery.ALERT_MAX_ATTEMPTS)])
    _run(lifecycle_delivery.deliver_lifecycle_tick(
        Bot(Failing(_http(discord.HTTPException, 400))), repo=repo, now=lambda: AT))
    assert repo.acks == [("E1", lifecycle_delivery.ABANDONED)]


def test_an_alert_row_below_the_cap_retries(live):
    repo = CapRepo([_failing_row(lifecycle_delivery.ALERT_MAX_ATTEMPTS - 1)])
    _run(lifecycle_delivery.deliver_lifecycle_tick(Bot(Failing(RuntimeError("down"))),
                                                   repo=repo, now=lambda: AT))
    assert repo.retries == [("E1", "send_failed")] and repo.acks == []


def test_a_lifecycle_row_is_never_capped(monkeypatch):
    async def fail(bot, event):
        raise RuntimeError("down")

    monkeypatch.setattr(lifecycle_delivery, "send_lifecycle_notification", fail)
    repo = CapRepo([_failing_row(50, kind="manual_close")])
    _run(lifecycle_delivery.deliver_lifecycle_tick(Bot(Chan()), repo=repo, now=lambda: AT))
    assert repo.retries == [("E1", "send_failed")] and repo.acks == []


# --- a send cancelled by the drain's timeout after Discord accepted it ----------------

class Slow(Chan):
    """Discord accepts the post only once `release` is set."""
    def __init__(self):
        super().__init__()
        self.release = None

    async def send(self, **kwargs):
        await self.release.wait()
        return await super().send(**kwargs)


def test_a_timed_out_send_finishes_and_is_never_posted_twice(live):
    dest = Slow()

    async def scenario():
        dest.release = asyncio.Event()
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(alert_delivery.send_alert_event(Bot(dest), _event()), 0.05)
        with pytest.raises(RuntimeError, match="alert_in_flight"):   # the retry backs off
            await asyncio.wait_for(alert_delivery.send_alert_event(Bot(dest), _event()), 1)
        dest.release.set()
        for _ in range(200):                     # 'posted' is recorded on a worker thread
            if not alert_delivery._IN_FLIGHT:
                break
            await asyncio.sleep(0.01)
        return await asyncio.wait_for(alert_delivery.send_alert_event(Bot(dest), _event()), 1)

    assert asyncio.run(scenario()) == alert_delivery.HELD     # 'posted' was recorded
    assert len(dest.sent) == 1 and live["recorded"] == ["posted"]
    assert alert_delivery._IN_FLIGHT == set()


def test_a_failed_send_clears_the_in_flight_mark(live):
    with pytest.raises(RuntimeError):
        _run(alert_delivery.send_alert_event(Bot(Failing(RuntimeError("down"))), _event()))
    assert alert_delivery._IN_FLIGHT == set()
