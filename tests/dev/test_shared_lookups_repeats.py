"""shared_lookups: the repeated share and pack re-reads (V258-2)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "dev" / "shared_lookups.py"
_SPEC = importlib.util.spec_from_file_location("shared_lookups", SCRIPT)
shared_lookups = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = shared_lookups
_SPEC.loader.exec_module(shared_lookups)

PLAN = "2026-11-30-v900-demo"
ONE = "first line of shared code"   # 25 characters
TWO = "second line of shared code"  # 26 characters


def key(line):
    return shared_lookups.line_keys(line)[0][0]


def run(run_id, *texts, plan=PLAN, started="2026-11-30T09", delivered=()):
    lookups = tuple(shared_lookups.Lookup(shared_lookups.line_keys(t), len(t)) for t in texts)
    return shared_lookups.Run(run_id, "task-implementer", "-", plan, "", started, lookups, 0,
                              frozenset(key(line) for line in delivered), 0, shared_lookups.Outcomes())


def test_a_line_an_earlier_run_received_is_repeated():
    found = shared_lookups.repeats([run("a", ONE), run("b", f"{ONE}\n{TWO}", started="2026-11-30T10")])
    assert found == {"a": (25, 0, 0), "b": (51, 25, 0)}


def test_order_is_start_time_not_list_order():
    found = shared_lookups.repeats([run("late", ONE, started="2026-11-30T10"), run("early", ONE)])
    assert found["early"].repeated == 0
    assert found["late"].repeated == 25


def test_equal_start_times_order_by_run_id():
    found = shared_lookups.repeats([run("b", ONE), run("a", ONE)])
    assert (found["a"].repeated, found["b"].repeated) == (0, 25)


def test_an_agent_repeating_itself_never_counts():
    assert shared_lookups.repeats([run("a", ONE, ONE, f"{ONE}\n{ONE}")])["a"] == (100, 0, 0)


def test_every_occurrence_of_an_earlier_line_counts():
    found = shared_lookups.repeats([run("a", ONE), run("b", ONE, ONE)])
    assert found["b"] == (50, 50, 0)


def test_other_plans_and_unattributed_runs_never_match():
    found = shared_lookups.repeats([
        run("a", ONE), run("b", ONE, plan="2026-11-30-v901-other"),
        run("c", ONE, plan=shared_lookups.UNATTRIBUTED), run("d", ONE, plan=shared_lookups.UNATTRIBUTED)])
    assert found["b"] == (25, 0, 0)
    assert found["c"] == found["d"] == (0, 0, 0)


def test_a_delivered_line_looked_up_again_is_a_pack_re_read():
    found = shared_lookups.repeats([run("a", f"{ONE}\n{TWO}", delivered=[ONE])])
    assert found["a"] == (51, 25, 25)


def test_a_line_both_delivered_and_seen_earlier_counts_once():
    found = shared_lookups.repeats([run("a", ONE), run("b", ONE, delivered=[ONE])])
    assert found["b"] == (25, 25, 25)


def test_delivery_alone_is_not_a_repeat_for_anyone():
    found = shared_lookups.repeats([run("a", delivered=[ONE]), run("b", ONE)])
    assert found == {"a": (0, 0, 0), "b": (25, 0, 0)}


def test_no_runs_and_short_lines():
    assert shared_lookups.repeats([]) == {}
    assert shared_lookups.repeats([run("a", "x = 1"), run("b", "x = 1")])["b"] == (0, 0, 0)
