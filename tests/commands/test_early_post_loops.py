"""v263 V263-12: only the scheduled tick hands the scan a waker; early alerts
count against the per-scan cap and in the summary; the pre-kill listing."""
import asyncio
import contextlib
import inspect
import logging
import types

from swingbot.commands.scanning import loops as loops_mod, presence
from swingbot.core.scanning import engine as scan_engine, scan_run
from tests.commands.test_loops_cooldown import FakeChannel, _scan_tick_env

END = (types.SimpleNamespace(title="AAPL setup", footer=None), None, None, None)
EARLY = (types.SimpleNamespace(title="MSFT setup", footer=None), None, None, None)


def _env(monkeypatch, *, early=(), before_kill=(), funnel=None, returns=(END,)):
    seen = {"scan": [], "send": [], "listing": [], "wakers": []}

    async def fake_run_scan(**kwargs):
        seen["scan"].append(dict(kwargs, loop=asyncio.get_running_loop()))
        progress = kwargs.get("progress")
        if progress is not None:
            progress.early_alerts.extend(early)
            progress.posted_before_kill = list(before_kill)
            progress.funnel = funnel
        return list(returns)

    async def fake_send(channel, alerts, **kwargs):
        seen["send"].append((list(alerts), kwargs))
        return ["held-plan"]

    async def fake_listing(tickers):
        seen["listing"].append(list(tickers))

    _scan_tick_env(monkeypatch, fake_send)
    monkeypatch.setattr(scan_engine, "run_scan", fake_run_scan, raising=False)
    monkeypatch.setattr(loops_mod.alert_delivery, "waker",
                        lambda bot, loop: seen["wakers"].append((bot, loop)) or "WAKE")
    monkeypatch.setattr(loops_mod, "_post_kill_listing", fake_listing)
    return seen


def test_the_scheduled_tick_hands_the_scan_a_waker_on_its_own_loop(monkeypatch):
    seen = _env(monkeypatch)
    asyncio.run(loops_mod._session_scan_tick())
    scan = seen["scan"][0]
    assert scan["early_post_wake"] == "WAKE" and scan["step_shock"] is True
    assert seen["wakers"] == [(loops_mod.bot, scan["loop"])]


def test_every_other_caller_scans_without_a_waker(monkeypatch):
    seen = _env(monkeypatch)
    asyncio.run(loops_mod._run_scan_posting_partial("chan", require_confirmation=False))
    assert "early_post_wake" not in seen["scan"][0] and seen["wakers"] == []
    source = inspect.getsource(loops_mod)
    assert source.count("early_post=True") == 1
    assert "early_post=True" in inspect.getsource(loops_mod._scan_and_send)


def test_early_alerts_count_against_the_cap_and_join_the_summary(monkeypatch):
    seen = _env(monkeypatch, early=(EARLY, EARLY))
    progress = scan_engine.ScanProgress()
    out = asyncio.run(loops_mod._scan_and_send("chan", progress))
    assert out == ([EARLY, EARLY, END], ["held-plan"])
    alerts, kwargs = seen["send"][0]
    assert alerts == [END] and kwargs["cap_used"] == 2 and kwargs["apply_cooldown"] is True


def test_the_posted_before_kill_tickers_are_listed(monkeypatch):
    seen = _env(monkeypatch, before_kill=("AAPL", "MSFT"))
    asyncio.run(loops_mod._scan_and_send("chan", scan_engine.ScanProgress()))
    assert seen["listing"] == [["AAPL", "MSFT"]]


def test_an_early_only_scan_posts_the_summary_and_no_healthcheck(monkeypatch):
    healthchecks = []
    _env(monkeypatch, early=(EARLY,), returns=(), funnel={"tickers": 1, "scenarios_found": 1})

    async def record_healthcheck(channel, text):
        healthchecks.append(text)

    monkeypatch.setattr(presence, "_post_healthcheck", record_healthcheck, raising=False)
    summaries = []
    monkeypatch.setattr(loops_mod.notices, "scan_gap_note", lambda f: "")
    monkeypatch.setattr(loops_mod.notices, "scan_summary_embed",
                        lambda now, f, n, gap, prio: summaries.append(n) or "summary")
    monkeypatch.setattr(loops_mod.ui, "push_kwargs", lambda e: {"content": e})
    asyncio.run(loops_mod._session_scan_tick())
    assert summaries == [1] and healthchecks == []


def test_the_kill_listing_is_one_notifying_ops_line(monkeypatch):
    chan = FakeChannel()
    monkeypatch.setattr(loops_mod, "_ops_channel", lambda: chan)
    asyncio.run(loops_mod._post_kill_listing(["AAPL", "MSFT"]))
    assert chan.sent == [{"content": loops_mod._kill_listing_text(["AAPL", "MSFT"])}]
    assert "AAPL, MSFT" in chan.sent[0]["content"] and "not withdrawn" in chan.sent[0]["content"]


def test_no_tickers_post_no_listing(monkeypatch):
    looked_up = []
    monkeypatch.setattr(loops_mod, "_ops_channel", lambda: looked_up.append(1))
    asyncio.run(loops_mod._post_kill_listing([]))
    assert looked_up == []


def test_a_failing_listing_warns_and_never_raises(monkeypatch, caplog):
    monkeypatch.setattr(loops_mod, "_ops_channel", lambda: FakeChannel(fail=True))
    with caplog.at_level(logging.WARNING):
        asyncio.run(loops_mod._post_kill_listing(["AAPL"]))
    assert any("posted-before-kill listing" in r.getMessage() for r in caplog.records)


def test_run_scan_forwards_the_wake_to_the_scan_thread(monkeypatch):
    got = []

    def fake_sync(horizon, require_confirmation, progress, min_confluence, *,
                  step_shock=False, early_post_wake=None):
        got.append(early_post_wake)
        return [], [], []

    monkeypatch.setattr(scan_run, "_sync_run_scan", fake_sync)
    monkeypatch.setattr(scan_run.runstate, "_mark_running", lambda running: None)
    monkeypatch.setattr(scan_run.runstate, "_clear_stop", lambda: None)
    monkeypatch.setattr(scan_run.progress_store, "publishing",
                        lambda progress: contextlib.nullcontext())
    wake = object()
    asyncio.run(scan_run.run_scan(early_post_wake=wake))
    asyncio.run(scan_run.run_scan())
    assert got == [wake, None]


# --- branch review 8: the store-halt re-post respects the early posts' cap slots ---

def _halting(monkeypatch, early):
    from swingbot.core.db import write_failure
    sent = []

    async def fake_run_scan(**kwargs):
        kwargs["progress"].early_alerts.extend(early)
        raise write_failure.StoreWriteHalt("plan P2", alerts=["alert-1"])

    async def fake_send(channel, alerts, **kwargs):
        sent.append((list(alerts), kwargs))

    monkeypatch.setattr(scan_engine, "run_scan", fake_run_scan, raising=False)
    monkeypatch.setattr(loops_mod, "_send_alerts", fake_send)
    monkeypatch.setattr(loops_mod.alert_delivery, "waker", lambda bot, loop: "WAKE")
    return sent, write_failure.StoreWriteHalt


def test_an_early_scan_halt_reposts_within_the_remaining_cap(monkeypatch):
    import pytest
    sent, halt = _halting(monkeypatch, (EARLY, EARLY, EARLY))
    with pytest.raises(halt):
        asyncio.run(loops_mod._run_scan_posting_partial(
            "chan", early_post=True, require_confirmation=True,
            progress=scan_engine.ScanProgress()))
    assert sent == [(["alert-1"], {"route_by_confidence": True, "cap_used": 3})]


def test_an_end_of_scan_halt_reposts_as_today(monkeypatch):
    import pytest
    sent, halt = _halting(monkeypatch, ())
    with pytest.raises(halt):
        asyncio.run(loops_mod._run_scan_posting_partial(
            "chan", require_confirmation=True, progress=scan_engine.ScanProgress()))
    assert sent == [(["alert-1"], {"route_by_confidence": True})]
