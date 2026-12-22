"""v273: the alert sender's REHOLD outcome (spec § Three-phase outbox). The simple
phase posted, so lifecycle_delivery re-holds the row through repo.rehold -- never
acknowledged (the full alert is still owed), never a failed attempt.

No pytest-asyncio in this repo -- coroutines run with asyncio.run()."""
import asyncio
import logging

import pytest

from swingbot import config
from swingbot.commands.scanning import alert_delivery
from swingbot.commands.scanning import lifecycle_delivery as delivery
from tests.commands.test_lifecycle_delivery import AT, Repo, claimed


class ReholdRepo(Repo):
    """test_lifecycle_delivery's fake, plus the v273 rehold."""

    def __init__(self, events=()):
        super().__init__(events)
        self.reholds = []
        self.rehold_result = True

    def rehold(self, event_id, token, *, now, hold_s, updates=None):
        self.trace.append(("rehold", event_id))
        self.reholds.append(dict(event_id=event_id, token=token, now=now, hold_s=hold_s,
                                 updates=updates))
        if isinstance(self.rehold_result, Exception):
            raise self.rehold_result
        return self.rehold_result


def _alert_row(index=1, attempt=1):
    return {**claimed(index, attempt), "kind": "alert"}


def _rehold_sender(updates):
    """An alert sender that ran the simple phase: marks on the event, REHOLD out."""
    async def send(bot, event):
        if updates is not None:
            event[alert_delivery.REHOLD_UPDATES] = updates
        return alert_delivery.REHOLD
    return send


def _tick(repo, monkeypatch, send):
    monkeypatch.setitem(delivery._SENDERS, "alert", send)
    return asyncio.run(delivery.deliver_lifecycle_tick(object(), repo=repo, now=lambda: AT))


@pytest.fixture(autouse=True)
def hold(monkeypatch):
    monkeypatch.setattr(config, "ALERT_FULL_HOLD_S", 150, raising=False)


def test_the_outcome_and_key_names():
    assert alert_delivery.REHOLD == "rehold"
    assert alert_delivery.REHOLD_UPDATES == "rehold_updates"
    assert alert_delivery.SIMPLE_DONE_AT == "simple_done_at"


def test_a_rehold_outcome_reholds_the_row_with_its_marks_and_never_acknowledges(monkeypatch):
    marks = {alert_delivery.MIRROR_POSTED: True, alert_delivery.SIMPLE_DONE_AT: 1010.0}
    repo = ReholdRepo([_alert_row()])
    counts = _tick(repo, monkeypatch, _rehold_sender(marks))
    assert counts == dict(attempted=1, acknowledged=0, retried=0, blocked=0, reheld=1, handed_off=0, deferred=0)
    assert repo.reholds == [dict(event_id="E1", token="token1", now=AT, hold_s=150,
                                 updates=marks)]
    assert repo.acks == [] and repo.retries == []
    assert repo.trace == [("claim", "E1"), ("rehold", "E1"), ("claim", None)]


def test_a_rehold_without_marks_passes_none(monkeypatch):
    repo = ReholdRepo([_alert_row()])
    _tick(repo, monkeypatch, _rehold_sender(None))
    assert repo.reholds[0]["updates"] is None


def test_the_hold_is_read_from_config_at_each_rehold(monkeypatch):
    repo = ReholdRepo([_alert_row()])
    monkeypatch.setattr(config, "ALERT_FULL_HOLD_S", 240, raising=False)
    _tick(repo, monkeypatch, _rehold_sender({}))
    assert repo.reholds[0]["hold_s"] == 240


def test_a_lost_lease_is_logged_as_an_error_and_not_counted(monkeypatch, caplog):
    repo = ReholdRepo([_alert_row(1), _alert_row(2)])
    repo.rehold_result = False
    with caplog.at_level(logging.INFO, logger=delivery.__name__):
        counts = _tick(repo, monkeypatch, _rehold_sender({}))
    assert counts == dict(attempted=2, acknowledged=0, retried=0, blocked=0, reheld=0, handed_off=0, deferred=0)
    assert repo.acks == [] and repo.retries == []
    stale = [r for r in caplog.records if "stale_rehold" in r.getMessage()]
    assert len(stale) == 2 and all(r.levelno == logging.ERROR for r in stale)


def test_a_rehold_storage_error_is_swallowed_without_its_details(monkeypatch, caplog):
    repo = ReholdRepo([_alert_row(1), _alert_row(2)])
    repo.rehold_result = RuntimeError("private db password")
    with caplog.at_level(logging.INFO, logger=delivery.__name__):
        counts = _tick(repo, monkeypatch, _rehold_sender({}))
    assert counts == dict(attempted=2, acknowledged=0, retried=0, blocked=0, reheld=0, handed_off=0, deferred=0)
    assert len(repo.reholds) == 2          # the second row is still tried
    assert "rehold_storage_failed" in caplog.text
    assert "private db password" not in caplog.text


def test_a_message_id_is_still_acknowledged(monkeypatch):
    async def send(bot, event):
        return "777"

    repo = ReholdRepo([_alert_row()])
    counts = _tick(repo, monkeypatch, send)
    assert counts == dict(attempted=1, acknowledged=1, retried=0, blocked=0, reheld=0, handed_off=0, deferred=0)
    assert repo.acks[0][:3] == ("E1", "token1", "777") and repo.reholds == []


def test_the_empty_tick_reports_reheld_zero(monkeypatch, caplog):
    with caplog.at_level(logging.INFO, logger=delivery.__name__):
        counts = _tick(ReholdRepo(), monkeypatch, _rehold_sender({}))
    assert counts == dict(attempted=0, acknowledged=0, retried=0, blocked=0, reheld=0, handed_off=0, deferred=0)
    assert "attempted=0 acknowledged=0 retried=0 blocked=0 reheld=0" in caplog.text
