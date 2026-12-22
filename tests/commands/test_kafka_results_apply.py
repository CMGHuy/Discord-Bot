"""v276: one delivery-result.v1 record applied to the queue (spec § Python side,
result table; § Fencing rule 4). A fake repository and a patched _prepare: no
broker, no database. Coroutines run with asyncio.run()."""
import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from swingbot import config
from swingbot.commands.scanning import alert_delivery
from swingbot.commands.scanning import kafka_envelope as env
from swingbot.commands.scanning import kafka_results as results
from swingbot.commands.scanning import ops_watch
from swingbot.commands.scanning.prepared_posts import MessageRef, Prepared, PreparedPost
from swingbot.core.db.repositories.notify_queue import MIRROR_POSTED_KEY
from tests.commands import delivery_capture as cap
from tests.commands.test_alert_prepare import _setup

NOW = datetime(2026, 12, 16, 15, 0, 30, tzinfo=timezone.utc)
T = "2026-12-16T15:00:00Z"
ACK1, ACK2 = "2026-12-16T15:00:01.250Z", "2026-12-16T15:00:02.500Z"
EPOCH1 = datetime(2026, 12, 16, 15, 0, 1, 250000, tzinfo=timezone.utc).timestamp()
EPOCH2 = datetime(2026, 12, 16, 15, 0, 2, 500000, tzinfo=timezone.utc).timestamp()


def _posted(role, message_id, acked_at=ACK1, channel_id="111"):
    return {"role": role, "channel_id": channel_id, "message_id": message_id,
            "acked_at": acked_at, "digest": "a" * 64}


BOTH = [_posted("mirror", "501"), _posted("full", "502", ACK2, "222")]


def _result(kind="delivered", phase="single", posts=None, **over):
    doc = {"schema_version": 1, "event_id": "E1", "plan_id": "p-AAPL", "lease_token": "tok",
           "phase": phase, "shadow": False, "kind": kind,
           "posts": list(BOTH) if posts is None else posts, "handed_off_at": T,
           "completed_at": T, "error": None, "retry_after_s": None, "reason": None}
    return {**doc, **over}


def _row(kind="alert", attempt_count=1, **payload):
    return {"event_id": "E1", "kind": kind, "lease_token": "tok",
            "attempt_count": attempt_count, "delivered_at": None,
            "payload": {"plan_id": "p-AAPL", **payload}}


class Repo:
    def __init__(self, row=None, *, write_ok=True):
        self.row, self.write_ok, self.calls = row, write_ok, []

    def get(self, event_id):
        self.calls.append(("get", event_id))
        return self.row

    def record_delivered(self, event_id, message_ids, *, now):
        self.calls.append(("record_delivered", event_id, list(message_ids), now))
        return self.write_ok

    def record_phase_delivered(self, event_id, message_ids, *, now, hold_s):
        self.calls.append(("record_phase_delivered", event_id, list(message_ids), now, hold_s))
        return self.write_ok

    def mark_payload(self, event_id, updates):
        self.calls.append(("mark_payload", event_id, dict(updates)))
        if self.write_ok:
            self.row["payload"].update(updates)
        return self.write_ok

    def reschedule_handoff(self, event_id, token, *, now, delay_s, error_code,
                           direct_once=False, updates=None):
        self.calls.append(("reschedule_handoff", event_id, token, delay_s, error_code,
                           direct_once, updates))
        return self.write_ok

    def writes(self):
        return [call for call in self.calls if call[0] != "get"]


@pytest.fixture
def rebuilt(monkeypatch):
    """Patches kafka_results._prepare; records the rows it saw and the hooks run."""
    state = SimpleNamespace(phase="single", posts=None, error=None, seen=[], hooks=[])

    def post(role, *, echoed=None, fails=False, after=True):
        async def hook(ref, acked_at):
            state.hooks.append((role, ref, acked_at))
            if fails:
                raise RuntimeError("hook broke")
        return PreparedPost(role=role, channel=SimpleNamespace(), channel_id=0, kwargs={},
                            after=hook if after else None, already_posted_message_id=echoed)

    async def prepare(bot, event):
        state.seen.append(json.loads(json.dumps(event)))
        if state.error is not None:
            raise state.error
        posts = [post("mirror"), post("full")] if state.posts is None else state.posts
        return Prepared(event=event, phase=state.phase, posts=posts)

    state.post = post
    monkeypatch.setattr(results, "_prepare", prepare)
    monkeypatch.setattr(config, "ALERT_FULL_HOLD_S", 150, raising=False)
    return state


def _apply(repo, result):
    return asyncio.run(results.apply_result(None, repo, result, now=NOW))


def _claimable(monkeypatch):
    """The plan is live and never posted; reaching the gates raises 'would post'."""
    async def gates(plan, posted):
        raise LookupError("would post")
    plan = SimpleNamespace(plan_id="p-AAPL", ticker="AAPL")
    monkeypatch.setattr(alert_delivery, "_load_plan", lambda plan_id: plan)
    monkeypatch.setattr(alert_delivery.cooldown, "already_posted", lambda plan: False)
    monkeypatch.setattr(alert_delivery, "_gates", gates)


def test_the_kinds_and_outcomes():
    assert results.RESULT_KINDS == ("delivered", "partial", "retryable", "expired", "rejected")
    assert results.OUTCOMES == ("delivered", "phase_delivered", "duplicate", "rescheduled",
                                "direct_once", "stale_token", "shadow_logged", "invalid")


def test_delivered_records_every_id_then_runs_the_hooks_in_order(rebuilt, caplog):
    caplog.set_level("INFO")
    repo = Repo(_row())
    assert _apply(repo, _result()) == "delivered"
    assert repo.writes() == [("mark_payload", "E1", {alert_delivery.FULL_MESSAGE_ID: "502"}),
                             ("record_delivered", "E1", ["501", "502"], NOW)]
    assert rebuilt.hooks == [("mirror", MessageRef(111, 501), EPOCH1),
                             ("full", MessageRef(222, 502), EPOCH2)]
    assert "kafka_results event=E1 kind=delivered phase=single outcome=delivered" in caplog.text


def test_a_delivered_result_beats_a_lease_python_took_back(rebuilt):
    repo = Repo({**_row(), "lease_token": "python-owner"})
    assert _apply(repo, _result()) == "delivered"
    assert repo.writes()[-1][0] == "record_delivered"


def test_a_late_delivered_after_a_direct_repost_is_a_duplicate(rebuilt):
    repo = Repo(_row(), write_ok=False)
    assert _apply(repo, _result()) == "duplicate"
    assert rebuilt.hooks == []


@pytest.mark.parametrize("row", [None, {**_row(), "delivered_at": T}], ids=["pruned", "delivered"])
def test_a_row_gone_or_delivered_is_a_duplicate_without_a_write(rebuilt, row):
    repo = Repo(row)
    assert _apply(repo, _result()) == "duplicate"
    assert repo.writes() == [] and rebuilt.seen == []


def test_delivered_simple_phase_applies_the_v273_simple_phase(rebuilt):
    rebuilt.phase, rebuilt.posts = "simple", [rebuilt.post("mirror")]
    repo = Repo(_row(full_pending=True))
    result = _result(phase="simple", posts=[_posted("mirror", "501")])
    assert _apply(repo, result) == "phase_delivered"
    assert repo.writes() == [("record_phase_delivered", "E1", ["501"], NOW, 150)]
    assert rebuilt.hooks == [("mirror", MessageRef(111, 501), EPOCH1)]
    assert rebuilt.seen[0]["payload"] == {"plan_id": "p-AAPL", "full_pending": True}


def test_a_replayed_simple_phase_runs_no_hook(rebuilt):
    rebuilt.phase, rebuilt.posts = "simple", [rebuilt.post("mirror")]
    repo = Repo(_row(full_pending=True), write_ok=False)
    assert _apply(repo, _result(phase="simple", posts=[_posted("mirror", "501")])) == "duplicate"
    assert rebuilt.hooks == []


def test_delivered_full_phase(rebuilt):
    rebuilt.phase, rebuilt.posts = "full", [rebuilt.post("full")]
    repo = Repo(_row(simple_done_at=1.0, mirror_posted=True))
    result = _result(phase="full", posts=[_posted("full", "502", ACK2, "222")])
    assert _apply(repo, result) == "delivered"
    assert repo.writes()[-1] == ("record_delivered", "E1", ["502"], NOW)
    assert [role for role, _, _ in rebuilt.hooks] == ["full"]


def test_a_simple_first_full_post_is_marked_before_it_is_recorded(rebuilt):
    rebuilt.phase, rebuilt.posts = "full", [rebuilt.post("full")]
    repo = Repo(_row(full_pending=False, simple_done_at=1.0, mirror_posted=True))
    result = _result(phase="full", posts=[_posted("full", "502", ACK2, "222")])
    assert _apply(repo, result) == "delivered"
    assert repo.writes() == [("mark_payload", "E1", {alert_delivery.FULL_MESSAGE_ID: "502"}),
                             ("record_delivered", "E1", ["502"], NOW)]


def test_a_simple_first_single_post_is_marked_as_two_phase(rebuilt):
    repo = Repo(_row(full_pending=False))
    assert _apply(repo, _result()) == "delivered"
    assert repo.writes() == [
        ("mark_payload", "E1", {alert_delivery.TWO_PHASE_AT: NOW.timestamp(),
                                alert_delivery.FULL_MESSAGE_ID: "502"}),
        ("record_delivered", "E1", ["501", "502"], NOW)]


def test_a_mark_refused_by_a_delivered_row_is_a_duplicate(rebuilt):
    repo = Repo(_row(full_pending=False), write_ok=False)
    assert _apply(repo, _result()) == "duplicate"
    assert rebuilt.hooks == []


@pytest.mark.parametrize("claim", ["prepare_alert_event", "send_alert_event"])
@pytest.mark.parametrize("phase, payload", [
    ("full", {"full_pending": False, "simple_done_at": 1.0, "mirror_posted": True}),
    ("single", {"full_pending": False}),
    ("single", {}),
], ids=["full", "single", "single-v263"])
def test_a_reclaim_after_a_failed_record_never_posts_the_full_alert_again(
        rebuilt, monkeypatch, claim, phase, payload):
    """The mark landed, the delivered write did not (so no hook recorded cooldown
    'posted'), and Python re-claims the row."""
    rebuilt.phase, rebuilt.posts = phase, [rebuilt.post("full")]
    repo = Repo(_row(**payload))

    def lost(*args, **kwargs):
        raise OSError("database gone")
    monkeypatch.setattr(repo, "record_delivered", lost)
    result = _result(phase=phase, posts=[_posted("full", "502", ACK2, "222")])
    with pytest.raises(OSError):
        _apply(repo, result)
    assert rebuilt.hooks == []
    _claimable(monkeypatch)
    assert asyncio.run(getattr(alert_delivery, claim)(None, repo.row)) == "502"


@pytest.mark.parametrize("claim", ["prepare_alert_event", "send_alert_event"])
def test_a_two_phase_mark_alone_never_acknowledges_an_unposted_row(monkeypatch, claim):
    _claimable(monkeypatch)
    row = _row(full_pending=False, two_phase_at=1.0)
    with pytest.raises(LookupError, match="would post"):
        asyncio.run(getattr(alert_delivery, claim)(None, row))


def test_an_echoed_mirror_runs_no_hook_a_second_time(rebuilt):
    rebuilt.posts = [rebuilt.post("mirror", echoed="501"), rebuilt.post("full")]
    assert _apply(Repo(_row(mirror_posted="501")), _result()) == "delivered"
    assert [role for role, _, _ in rebuilt.hooks] == ["full"]


def test_a_failing_hook_never_stops_the_next(rebuilt, caplog):
    rebuilt.posts = [rebuilt.post("mirror", fails=True), rebuilt.post("full")]
    assert _apply(Repo(_row()), _result()) == "delivered"
    assert [role for role, _, _ in rebuilt.hooks] == ["mirror", "full"]
    assert "mirror after-post hook failed" in caplog.text


@pytest.mark.parametrize("error", [RuntimeError("channel gone"), None])
def test_a_failed_rebuild_still_records_the_delivery(rebuilt, monkeypatch, caplog, error):
    rebuilt.error = error
    if error is None:                      # a gate string instead of a Prepared
        async def gate(bot, event):
            return "held"
        monkeypatch.setattr(results, "_prepare", gate)
    repo = Repo(_row())
    assert _apply(repo, _result()) == "delivered"
    assert repo.writes()[-1][0] == "record_delivered" and rebuilt.hooks == []
    assert "posts not rebuilt" in caplog.text


def test_a_rebuilt_role_that_did_not_land_runs_no_hook(rebuilt):
    result = _result(posts=[_posted("full", "502", ACK2, "222")])
    assert _apply(Repo(_row()), result) == "delivered"
    assert [role for role, _, _ in rebuilt.hooks] == ["full"]


def test_the_rebuild_skips_the_gates(monkeypatch):
    from swingbot.commands.scanning import lifecycle_delivery
    seen = []

    async def prepare_event(bot, event, *, gates=True):
        seen.append((bot, event, gates))
    monkeypatch.setattr(lifecycle_delivery, "prepare_event", prepare_event)
    asyncio.run(results._prepare("bot", {"event_id": "E1"}))
    assert seen == [("bot", {"event_id": "E1"}, False)]


def test_a_phase_mismatch_skips_the_hooks(rebuilt, caplog):
    rebuilt.phase = "full"
    assert _apply(Repo(_row()), _result()) == "delivered"
    assert rebuilt.hooks == [] and "cause=phase_mismatch" in caplog.text


def test_a_lifecycle_row_has_no_hooks(rebuilt):
    rebuilt.posts = [rebuilt.post("single", after=False)]
    repo = Repo(_row(kind="plan_transition"))
    assert _apply(repo, _result(posts=[_posted("single", "777")])) == "delivered"
    assert repo.writes() == [("record_delivered", "E1", ["777"], NOW)]


def test_a_shadow_result_only_reaches_the_shadow_log(rebuilt, monkeypatch, tmp_path):
    path = tmp_path / "shadow.jsonl"
    monkeypatch.setattr(env, "SHADOW_LOG", str(path))
    repo = Repo(_row())
    result = _result(shadow=True)
    assert _apply(repo, result) == "shadow_logged"
    assert repo.calls == []
    assert json.loads(path.read_text(encoding="utf-8")) == {"type": "shadow_result", **result}


@pytest.mark.parametrize("bad", [
    _result(posts=[{**_posted("mirror", "501"), "channel_id": 111}]),   # a JSON number
    _result(kind="lost"), _result(posts=[]), {"event_id": "E1"}, ["not", "an", "object"]])
def test_an_invalid_record_touches_nothing(rebuilt, caplog, bad):
    repo = Repo(_row())
    assert _apply(repo, bad) == "invalid"
    assert repo.calls == [] and "invalid result" in caplog.text


def test_partial_marks_the_landed_mirror_and_runs_its_hook_once(rebuilt):
    repo = Repo(_row())
    result = _result(kind="partial", posts=[_posted("mirror", "501")], error="discord 503")
    assert _apply(repo, result) == "rescheduled"
    assert repo.writes() == [("mark_payload", "E1", {MIRROR_POSTED_KEY: "501"}),
                             ("reschedule_handoff", "E1", "tok", 15.0, "dispatcher_partial",
                              False, None)]
    assert rebuilt.hooks == [("mirror", MessageRef(111, 501), EPOCH1)]


def test_a_landed_full_post_outside_the_single_phase_marks_no_mirror(rebuilt):
    rebuilt.phase, rebuilt.posts = "full", [rebuilt.post("full")]
    repo = Repo(_row())
    result = _result(kind="partial", phase="full", posts=[_posted("full", "502")])
    assert _apply(repo, result) == "rescheduled"
    mark, reschedule = repo.writes()
    assert mark == ("mark_payload", "E1", {alert_delivery.FULL_MESSAGE_ID: "502"})
    assert reschedule[6] is None
    assert [role for role, _, _ in rebuilt.hooks] == ["full"]


@pytest.mark.parametrize("write_ok", [True, False], ids=["owned", "stale"])
def test_a_partial_that_landed_the_mirror_never_leads_to_a_second(
        rebuilt, monkeypatch, write_ok):
    """The mark needs no lease: a late partial reaches the next claim too, on
    both the direct path and the relay's."""
    _trace, bot = _setup("two_phase", monkeypatch)
    repo = Repo(cap._row("two_phase"))
    monkeypatch.setattr(repo, "reschedule_handoff", lambda *args, **kwargs: write_ok)
    result = _result(kind="partial", posts=[_posted("mirror", "501")])
    assert _apply(repo, result) == ("rescheduled" if write_ok else "stale_token")
    mirror, full = asyncio.run(alert_delivery.prepare_alert_event(bot, repo.row)).posts
    assert (mirror.already_posted_message_id, full.already_posted_message_id) == ("501", None)
    cap.LAST_SENDS.clear()
    asyncio.run(alert_delivery.send_alert_event(bot, repo.row))
    assert [role for role, _ in cap.LAST_SENDS] == ["main"]


@pytest.mark.parametrize("claim", ["prepare_alert_event", "send_alert_event"])
@pytest.mark.parametrize("write_ok", [True, False], ids=["owned", "stale"])
@pytest.mark.parametrize("phase, payload", [
    ("full", {"full_pending": False, "simple_done_at": 1.0, "mirror_posted": True}),
    ("single", {"full_pending": False}),
    ("single", {}),
], ids=["full", "single", "single-v263"])
def test_a_failed_result_that_landed_the_full_post_never_leads_to_a_second(
        rebuilt, monkeypatch, claim, write_ok, phase, payload):
    """The mark needs no lease: it also stops the claim that made the token stale."""
    rebuilt.phase, rebuilt.posts = phase, [rebuilt.post("full")]
    repo = Repo(_row(**payload))
    monkeypatch.setattr(repo, "reschedule_handoff", lambda *args, **kwargs: write_ok)
    result = _result(kind="partial", phase=phase, posts=[_posted("full", "502", ACK2, "222")])
    assert _apply(repo, result) == ("rescheduled" if write_ok else "stale_token")
    _claimable(monkeypatch)
    assert asyncio.run(getattr(alert_delivery, claim)(None, repo.row)) == "502"


@pytest.mark.parametrize("retry_after, delay", [(None, 15.0), (40, 40.0), (3, 15.0)])
def test_retryable_waits_for_the_longer_of_the_hint_and_the_backoff(rebuilt, retry_after, delay):
    repo = Repo(_row())
    result = _result(kind="retryable", posts=[], retry_after_s=retry_after, error="429")
    assert _apply(repo, result) == "rescheduled"
    assert repo.writes() == [("reschedule_handoff", "E1", "tok", delay, "dispatcher_retryable",
                              False, None)]
    assert rebuilt.seen == []              # nothing landed: no rebuild


def test_a_retryable_alert_out_of_attempts_goes_direct_once(rebuilt):
    repo = Repo(_row(attempt_count=5))
    assert _apply(repo, _result(kind="retryable", posts=[])) == "direct_once"
    assert repo.writes()[0][5] is True


def test_a_retryable_lifecycle_row_never_runs_out_of_attempts(rebuilt):
    repo = Repo(_row(kind="plan_transition", attempt_count=9))
    assert _apply(repo, _result(kind="retryable", posts=[])) == "rescheduled"
    assert repo.writes()[0][3:6] == (900.0, "dispatcher_retryable", False)


def test_expired_posts_directly_now(rebuilt):
    repo = Repo(_row())
    assert _apply(repo, _result(kind="expired", posts=[])) == "direct_once"
    assert repo.writes() == [("reschedule_handoff", "E1", "tok", 0.0, "dispatcher_expired",
                              True, None)]


@pytest.fixture
def notes(monkeypatch):
    posted = []

    async def post(embed):
        posted.append(embed)
        return True

    monkeypatch.setattr(ops_watch, "_post", post)
    return posted


def test_rejected_posts_directly_now_and_notes_the_ops_channel(rebuilt, notes):
    repo = Repo(_row())
    result = _result(kind="rejected", posts=[], reason="bad_signature")
    assert _apply(repo, result) == "direct_once"
    assert repo.writes() == [("reschedule_handoff", "E1", "tok", 0.0, "dispatcher_rejected",
                              True, None)]
    [embed] = notes
    assert "E1" in embed.description and "bad_signature" in embed.description


@pytest.mark.parametrize("outcome", [False, RuntimeError("discord down")])
def test_a_failed_note_never_changes_the_outcome(rebuilt, monkeypatch, caplog, outcome):
    async def post(embed):
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(ops_watch, "_post", post)
    assert _apply(Repo(_row()), _result(kind="rejected", posts=[], reason="x")) == "direct_once"
    assert "rejected" in caplog.text


def test_a_stale_token_is_logged_and_dropped(rebuilt, notes, caplog):
    repo = Repo(_row(), write_ok=False)
    result = _result(kind="rejected", posts=[_posted("mirror", "501")], reason="x")
    assert _apply(repo, result) == "stale_token"
    assert rebuilt.hooks == [] and notes == []
    assert "cause=stale_result kind=rejected" in caplog.text


@pytest.mark.parametrize("kind", ["partial", "retryable", "expired", "rejected"])
def test_a_failed_result_for_a_delivered_row_is_a_duplicate(rebuilt, notes, kind):
    repo = Repo({**_row(), "delivered_at": T})
    assert _apply(repo, _result(kind=kind, posts=[])) == "duplicate"
    assert repo.writes() == [] and notes == []
