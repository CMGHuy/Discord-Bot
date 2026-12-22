"""v276: characterisation of today's Discord sends and after-post hooks, per
lifecycle kind and v273 alert phase, driven through the real delivery tick in
`python` mode. The split (V276-9..V276-11) must reproduce `golden()` exactly.

Regenerate only on an intended behaviour change:
    V276_WRITE_GOLDEN=1 python -m pytest \
        tests/commands/test_delivery_characterisation.py::test_the_golden_covers_every_case
"""
import asyncio
import hashlib
import json
import os
import tempfile
import types
from datetime import datetime, timezone
from pathlib import Path

import pytest

from swingbot import config
from swingbot.commands import views
from swingbot.commands.scanning import alert_delivery, alerts, lifecycle_delivery
from swingbot.core.infra import events
from swingbot.core.scanning import alert_outbox, lifecycle_embeds, scan_events
from tests.commands.test_alert_delivery import AT, FULL, MIRROR, _event, _plan
from tests.infra.test_lifecycle_events_bear_regime import event as bear_regime_event
from tests.infra.test_lifecycle_events_intraday_trend import event as intraday_event
from tests.scanning.test_lifecycle_notifications import event as notice_event
from tests.scanning.test_shock_notice_render import queued as shock_event

GOLDEN_PATH = Path(__file__).with_name("delivery_characterisation.json")
WRITE_ENV = "V276_WRITE_GOLDEN"
LIFECYCLE_CASES = ("trade_closed", "plan_transition", "market_shock", "bear_regime",
                   "intraday_trend")
ALERT_CASES = ("two_phase", "two_phase_mirror_landed", "two_phase_no_simple_channel",
               "two_phase_filled", "simple", "full_after_simple")
CASES = LIFECYCLE_CASES + ALERT_CASES
MAIN_ID, NOTICE_ID, STATUS_ID = 42, 5, 7
PLAN_ID = "00000000-0000-4000-8000-000000000276"   # a UUID: "p-AAPL" would post without buttons
CHART_BYTES = b"\x89PNG\r\n\x1a\nv276-characterisation"
_TIMING = ("signal_to_post_s", "scan_start_to_post_s", "simple_signal_to_post_s", "simple_to_full_s")
_PLAN_VIEW = views.PlanActionView      # the real class, captured once: runs never stack subclasses
LAST_SENDS: list = []


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, default=str).encode("utf-8")


def digest(value) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()[:16]


def _embed(embed):
    data = embed.to_dict() if hasattr(embed, "to_dict") else {"repr": repr(embed)}
    return {key: value for key, value in data.items() if key != "timestamp"}


def _file(file):
    position = file.fp.tell()
    data = file.fp.read()
    file.fp.seek(position)
    return {"filename": file.filename, "sha256": hashlib.sha256(data).hexdigest()}


_NORMALISE = {"embed": _embed, "embeds": lambda items: [_embed(e) for e in items],
              "file": _file, "view": lambda view: view.to_components(),
              "content": lambda v: v, "silent": lambda v: v, "nonce": lambda v: v}


def normalise_send(kwargs: dict) -> dict:
    return {key: _NORMALISE.get(key, lambda v: type(v).__name__)(value)
            for key, value in sorted(kwargs.items())}


class _Trace(list):
    def hook(self, name, value):
        self.append(["hook", name, digest(value)])


class CaptureChannel:
    def __init__(self, role, channel_id, trace, ids):
        self.role, self.id, self._trace, self._ids = role, channel_id, trace, ids

    async def send(self, **kwargs):
        sent = normalise_send(kwargs)
        LAST_SENDS.append((self.role, sent))
        self._trace.append(["send", self.role, digest(sent)])
        return types.SimpleNamespace(id=next(self._ids), channel=self)

    def get_partial_message(self, message_id):
        return types.SimpleNamespace(id=int(message_id), channel=self)


class CaptureBot:
    def __init__(self, channels, trace):
        self._channels, self._trace = channels, trace

    def get_channel(self, channel_id):
        return self._channels.get(int(channel_id))

    async def fetch_channel(self, channel_id):
        return self._channels[int(channel_id)]

    def add_view(self, view, *, message_id=None):
        self._trace.hook("view.bind", str(message_id))


class CaptureRepo:
    """The tick's repository: hands out one row, records what the tick did with it."""
    def __init__(self, event, trace):
        self._events, self._trace = [event], trace

    def claim_one(self, owner, *, now, **_):
        return self._events.pop() if self._events else None

    def prune_delivered(self, **_):
        return 0

    def acknowledge(self, event_id, token, message_id, *, now, **_):
        self._trace.hook("repo.acknowledge", [event_id, str(message_id)])
        return True

    def reschedule(self, event_id, token, *, now, delay_s, error_code, blocked, **_):
        self._trace.hook("repo.reschedule", [event_id, error_code, bool(blocked)])
        return True

    def rehold(self, event_id, token, *, now, hold_s, updates=None, **_):
        self._trace.hook("repo.rehold", [event_id, sorted(updates or {})])
        return True


def _binding_view(trace):
    class BindingView(_PLAN_VIEW):
        def __setattr__(self, name, value):
            if name == "message" and value is not None:
                trace.hook("view.bind", str(value.id))
            super().__setattr__(name, value)
    return BindingView


def _chart():
    folder = tempfile.mkdtemp(prefix="v276-capture-")
    path = os.path.join(folder, "AAPL_2w.png")
    Path(path).write_bytes(CHART_BYTES)
    return path


def _stored_plan(plan_id):
    plan = _plan("AAPL")
    plan.plan_id = plan_id
    return plan


def _alert_event(case):
    """The row each alert case claims; `_event` is test_alert_delivery's builder."""
    if case == "simple":                   # v273 stub: the simple embed only, full part pending
        event = _event(embed=FULL, simple=MIRROR, chart=None, channel=str(MAIN_ID))
        event["payload"].update({"embed": None, alert_outbox.FULL_PENDING: True})
        return event
    event = _event(embed=FULL, simple=MIRROR, chart=_chart(), channel=str(MAIN_ID))
    if case == "two_phase_filled":         # filled before its first claim (fill_full_payload)
        event["payload"][alert_outbox.FULL_PENDING] = False
    if case == "two_phase_mirror_landed":
        event["payload"][alert_delivery.MIRROR_POSTED] = True
    if case == "full_after_simple":
        event["payload"].update({alert_outbox.FULL_PENDING: False,
                                 alert_delivery.SIMPLE_DONE_AT: AT.timestamp(),   # v273 stores a float
                                 alert_delivery.MIRROR_POSTED: True})
    return event


_LIFECYCLE = {"trade_closed": lambda: notice_event("trade_closed", "closed"),
              "plan_transition": lambda: notice_event("plan_transition", "CANCELLED"),
              "market_shock": shock_event, "bear_regime": bear_regime_event,
              "intraday_trend": intraday_event}


def _row(case):
    event = _LIFECYCLE[case]() if case in _LIFECYCLE else _alert_event(case)
    if case in ALERT_CASES:
        event["payload"]["plan_id"] = PLAN_ID
    event.update(lease_token="tok", attempt_count=1)
    return event


def _emit(trace):
    def emit(name, **fields):
        shown = {key: ("<float>" if key in _TIMING and value is not None else value)
                 for key, value in fields.items()}
        trace.hook(f"emit:{name}", shown)
    return emit


def _patch(monkeypatch, case, trace, bot, simple):
    trades_id = str(MAIN_ID) if case == "two_phase_no_simple_channel" else ""
    for key, value in (("ALERT_DELIVERY", "python"), ("DISCORD_CHANNEL_TRADES_ID", trades_id),
                       ("DISCORD_CHANNEL_FIREHOSE_ID", ""),
                       ("ADMIN_PUBLIC_URL", ""), ("CURRENCY_SYMBOL", "$"),   # .env values, absent in CI
                       ("DISCORD_CHANNEL_TRADES_SIMPLE_ID", "" if simple is None else "9")):
        monkeypatch.setattr(config, key, value, raising=False)
    monkeypatch.setattr(alerts, "bot", bot, raising=False)
    monkeypatch.setattr(alerts, "_simple_alert_channel", lambda: simple)
    monkeypatch.setattr(alerts, "log_posted", lambda embed, ticker, channel: trace.hook(
        "log_posted", [_embed(embed), ticker, getattr(channel, "role", None)]))
    monkeypatch.setattr(alerts, "record_feed_post", lambda embed, ticker: trace.hook(
        "record_feed_post", [_embed(embed), ticker]))
    monkeypatch.setattr(events, "emit", _emit(trace))
    monkeypatch.setattr(scan_events, "seconds_since_scan_start", lambda now=None: None)
    monkeypatch.setattr(lifecycle_embeds, "get_currency_symbol", lambda ticker, default="$": "$")
    monkeypatch.setattr(alert_delivery.cooldown, "already_posted", lambda plan: False)
    monkeypatch.setattr(alert_delivery.cooldown, "suppressed", lambda plan: False)
    monkeypatch.setattr(alert_delivery.cooldown, "record", lambda plan, outcome: trace.hook(
        "cooldown.record", [plan.plan_id, outcome]))
    monkeypatch.setattr(alert_delivery, "_load_plan", _stored_plan)
    monkeypatch.setattr(alert_delivery, "_mark_mirror",
                        lambda event_id: trace.hook("mark_mirror", event_id))
    monkeypatch.setattr(alert_delivery, "_mark_row", lambda event_id, updates: trace.hook(
        "mark_row", [event_id, sorted(updates)]))
    monkeypatch.setattr(views, "PlanActionView", _binding_view(trace))
    alert_delivery._IN_FLIGHT.clear()


def run_case(case: str, monkeypatch) -> list[list]:
    """Claim one row of `case` through the real tick and return the ordered trace."""
    if case not in CASES:
        raise KeyError(case)
    LAST_SENDS.clear()
    trace, ids = _Trace(), iter(range(900001, 900100))
    main = CaptureChannel("main", MAIN_ID, trace, ids)
    simple = None if case == "two_phase_no_simple_channel" else CaptureChannel(
        "simple", 9, trace, ids)
    notices = {cid: CaptureChannel("lifecycle", cid, trace, ids) for cid in (NOTICE_ID, STATUS_ID)}
    bot = CaptureBot({MAIN_ID: main, **notices}, trace)
    _patch(monkeypatch, case, trace, bot, simple)
    repo = CaptureRepo(_row(case), trace)
    clock = lambda: datetime(2026, 12, 3, 15, 0, 5, tzinfo=timezone.utc)  # noqa: E731
    asyncio.run(lifecycle_delivery.deliver_lifecycle_tick(bot, repo=repo, now=clock))
    if not trace or not trace[-1][1].startswith("repo."):
        raise AssertionError(f"{case}: the tick ended without a repository outcome: {trace}")
    return [list(entry) for entry in trace]


def golden() -> dict[str, list]:
    return json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))["cases"]


def write_golden() -> None:
    cases = {}
    for case in CASES:
        with pytest.MonkeyPatch.context() as monkeypatch:
            cases[case] = run_case(case, monkeypatch)
    GOLDEN_PATH.write_text(json.dumps({"schema": 1, "cases": cases}, indent=1,
                                      sort_keys=True) + "\n", encoding="utf-8", newline="\n")
