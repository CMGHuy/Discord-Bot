"""v267 § 8: fill and exit embeds show their session and print."""
import asyncio
from types import SimpleNamespace

import discord
import pytest

from swingbot.core.planning import plan_store
from swingbot.core.planning.plan_manager import PlanEvent
from swingbot.core.scanning import execution_embeds
from swingbot.core.scanning import lifecycle_embeds as le
from swingbot.core.scanning.embeds import build_plan_event_embed
from tests.planning.test_plan_manager_active import _active

PRINT = {"price": 41.2, "at": "2026-12-07T07:14:00+00:00", "source": "alpaca-1m",
         "sampled": False, "quote_age_s": 3.0, "half_spread": 0.02}


def test_the_spec_example():
    detail = {"phase": "overnight", "reason": "loss", "exit_price": 41.2,
              "leg": {"r": -1.35}, "print": PRINT}
    assert le.session_print_line("closed", detail) == "stopped · overnight 02:14 ET at 41.20 (−1.35R)"


@pytest.mark.parametrize("transition, detail, line", [
    ("filled", {"phase": "premarket", "entry_price": 100.05,
                "print": {**PRINT, "at": "2026-12-07T13:02:00+00:00"}},
     "filled · pre-market 08:02 ET at 100.05"),
    ("closed", {"phase": "afterhours", "reason": "win", "exit_price": 110.0, "leg": {"r": 2.0}},
     "target hit · after-hours at 110.00 (+2.00R)"),
    ("closed", {"phase": "overnight", "reason": "tp1_runner_trail", "exit_price": 104.0},
     "exited · overnight at 104.00"),
    ("filled", {"phase": "overnight", "entry_price": 99.5,
                "print": {**PRINT, "sampled": True, "at": "2026-12-07T07:14:00"}},
     "filled · overnight 02:14 ET at 99.50 · sampled"),
    ("closed", {"phase": "overnight", "reason": "loss", "exit_price": 94.0,
                "print": {**PRINT, "at": "garbled"}},
     "stopped · overnight at 94.00"),
    ("closed", {"phase": "weird", "reason": "scratch", "exit_price": 100.0},
     "stopped · weird at 100.00"),
    ("filled", {"phase": "pause", "entry_price": 100.0,
                "print": {"price": 100.0, "sampled": False}},          # print without "at"
     "filled · pause at 100.00"),
])
def test_the_line_per_phase_and_print(transition, detail, line):
    assert le.session_print_line(transition, detail) == line


@pytest.mark.parametrize("transition, detail", [
    ("filled", {"phase": "regular", "entry_price": 100.0}),
    ("closed", {"reason": "loss", "exit_price": 95.0}),            # pre-v267 event: no phase
    ("tp1_partial", {"phase": "overnight", "exit_price": 110.0}),
    ("near_stop", {"phase": "overnight"}),
])
def test_no_line_in_regular_hours_or_for_other_events(transition, detail):
    assert le.session_print_line(transition, detail) is None


def _session(embed):
    return [f.value for f in embed.fields if f.name == "Session"]


def test_the_close_embed_carries_the_session_field():
    detail = {"phase": "overnight", "reason": "loss", "exit_price": 94.0,
              "leg": {"r": -1.2}, "print": PRINT}
    embed = build_plan_event_embed(_active(), PlanEvent("p1", "closed", detail))
    assert _session(embed) == ["stopped · overnight 02:14 ET at 94.00 (−1.20R)"]


def test_the_fill_embed_carries_it_and_regular_hours_do_not():
    filled = PlanEvent("p1", "filled", {"phase": "overnight", "entry_price": 100.0})
    assert _session(build_plan_event_embed(_active(), filled)) == ["filled · overnight at 100.00"]
    regular = PlanEvent("p1", "filled", {"phase": "regular", "entry_price": 100.0})
    assert _session(build_plan_event_embed(_active(), regular)) == []


def test_the_feed_message_carries_the_session_field(monkeypatch):
    """The live path: fills and closes reach the feed as instruction embeds."""
    sent = []

    async def capture(feed, history, embed, plan, event):
        sent.append(embed)
        return False

    monkeypatch.setattr(plan_store, "PlanStore", lambda: SimpleNamespace(get=lambda pid: _active()))
    monkeypatch.setattr(execution_embeds, "build_instruction_embed", lambda p, e: discord.Embed())
    monkeypatch.setattr(le, "_resolve_channel", lambda bot, channel_id: None)
    monkeypatch.setattr(le, "_send_instruction", capture)
    filled = PlanEvent("p1", "filled", {"phase": "overnight", "entry_price": 100.0})
    asyncio.run(le.notify_plan_events(None, [filled]))
    assert _session(sent[0]) == ["filled · overnight at 100.00"]
