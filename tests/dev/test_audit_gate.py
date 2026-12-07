"""v268 audit: the safety gate's comparison (spec section 3 step 1, section 1 gate). Pure functions."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

from testaudit import gate  # noqa: E402
from testaudit.footprint import EMPTY, Footprint  # noqa: E402

A = "swingbot/a.py"
B = "swingbot/b.py"


def fp(path: str, lines=(), arcs=()) -> Footprint:
    return Footprint(frozenset((path, n) for n in lines), frozenset((path, x, y) for x, y in arcs))


BEFORE = {
    "tests/t.py::test_old": fp(A, [1, 2, 3], [(1, 2), (2, 3)]),
    "tests/t.py::test_keep": fp(A, [1, 2], [(1, 2)]),
    "tests/t.py::test_other_module": fp(B, [7], [(-7, 7)]),
}


def test_vanished_is_the_before_list_minus_the_after_list():
    assert gate.vanished(["a", "b", "c"], ["a", "c", "d"]) == {"b"}
    assert gate.vanished(["a"], ["a"]) == set()
    assert gate.vanished([], ["new"]) == set()


def test_lost_keeps_only_what_nothing_still_covers():
    still = fp(A, [1, 2], [(1, 2)])
    assert gate.lost(BEFORE, {"tests/t.py::test_old"}, still) == fp(A, [3], [(2, 3)])
    assert gate.lost(BEFORE, {"tests/t.py::test_old"}, fp(A, [1, 2, 3], [(1, 2), (2, 3)])) == EMPTY


def test_a_vanished_test_without_a_footprint_contributes_nothing():
    assert gate.lost(BEFORE, {"tests/t.py::test_never_reached_a_measured_file"}, EMPTY) == EMPTY


def test_lost_unions_every_vanished_test():
    gone = {"tests/t.py::test_old", "tests/t.py::test_other_module"}
    assert gate.lost(BEFORE, gone, EMPTY) == fp(A, [1, 2, 3], [(1, 2), (2, 3)]).union(fp(B, [7], [(-7, 7)]))


def test_parse_exempt_skips_blanks_and_comments_and_normalises_slashes():
    text = "# dead code of v120\nswingbot\\old.py\n\n  swingbot/a.py:3  # the dead branch\n"
    assert gate.parse_exempt(text) == ["swingbot/old.py", "swingbot/a.py:3"]


def test_exempt_path_drops_the_file_and_path_line_drops_the_line_and_its_arcs():
    lost = fp(A, [3, 4], [(2, 3), (3, -1), (4, 5)]).union(fp(B, [7], [(-7, 7)]))
    assert gate.apply_exemptions(lost, [B]) == fp(A, [3, 4], [(2, 3), (3, -1), (4, 5)])
    assert gate.apply_exemptions(lost, [f"{A}:3"]) == fp(A, [4], [(4, 5)]).union(fp(B, [7], [(-7, 7)]))
    assert gate.apply_exemptions(lost, [f"{B}:7"]) == fp(A, [3, 4], [(2, 3), (3, -1), (4, 5)])
    assert gate.apply_exemptions(lost, []) == lost


@pytest.mark.parametrize("before, after, expected", [
    ({"local": 3, "ci": 9}, {"local": 3, "ci": 9}, 0),
    ({"local": 3, "ci": 9}, {"local": 1, "ci": 8}, 0),
    ({"local": 3, "ci": 9}, {"local": 3, "ci": 10}, 1),
    ({"local": 3, "ci": 9}, {"local": 4, "ci": 10}, 2),
    ({"local": 3}, {"local": 3, "ci": 0}, 1),
], ids=["equal", "fell", "ci-rose", "both-rose", "missing-before"])
def test_skip_rise_flags_a_rise_or_a_missing_count(before, after, expected):
    assert len(gate.skip_rise(before, after)) == expected


def test_skip_rise_message_names_the_env_and_the_counts():
    assert gate.skip_rise({"ci": 9}, {"ci": 11}) == ["skipped tests rose in the ci env: 9 -> 11"]


def test_evaluate_passes_when_the_survivor_still_covers_the_deleted_tests_lines():
    result = gate.evaluate(BEFORE, list(BEFORE), ["tests/t.py::test_keep", "tests/t.py::test_other_module"],
                           fp(A, [1, 2, 3], [(1, 2), (2, 3)]).union(fp(B, [7], [(-7, 7)])),
                           {"local": 1, "ci": 2}, {"local": 1, "ci": 2})
    assert result.ok and result.lost == EMPTY
    assert result.messages == ["vanished tests: 1; lost lines: 0, arcs: 0"]


def test_evaluate_fails_and_names_the_module_and_its_lines():
    result = gate.evaluate(BEFORE, list(BEFORE), ["tests/t.py::test_keep"], fp(A, [1, 2], [(1, 2)]),
                           {"local": 0, "ci": 0}, {"local": 0, "ci": 0})
    assert not result.ok
    assert result.lost == fp(A, [3], [(2, 3)]).union(fp(B, [7], [(-7, 7)]))
    assert result.messages[1:] == ["LOST swingbot/a.py: 1 line(s), 1 arc(s); lines 3",
                                   "LOST swingbot/b.py: 1 line(s), 1 arc(s); lines 7"]


def test_evaluate_counts_another_suites_coverage_and_honours_exemptions():
    gone_only = ["tests/t.py::test_keep", "tests/t.py::test_other_module"]
    other_suite = fp(A, [3], [(2, 3)])
    ok = gate.evaluate(BEFORE, list(BEFORE), gone_only, fp(A, [1, 2], [(1, 2)]).union(other_suite), {}, {})
    assert ok.ok
    exempted = gate.evaluate(BEFORE, list(BEFORE), gone_only, fp(A, [1, 2], [(1, 2)]), {}, {}, exempt=[A])
    assert exempted.ok


def test_evaluate_fails_on_a_skip_rise_alone():
    result = gate.evaluate(BEFORE, list(BEFORE), list(BEFORE), EMPTY, {"ci": 2}, {"ci": 3})
    assert not result.ok and result.lost == EMPTY
    assert result.messages[-1] == "skipped tests rose in the ci env: 2 -> 3"


def test_lost_messages_truncate_long_line_lists():
    msg = gate.lost_messages(fp(A, range(1, 21)))
    assert msg == ["LOST swingbot/a.py: 20 line(s), 0 arc(s); lines 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12 ..."]
    assert gate.lost_messages(EMPTY) == []


def test_coverage_drop_reports_only_modules_that_lost_something():
    before = fp(A, [1, 2], [(1, 2)]).union(fp(B, [7], [(-7, 7)]))
    after = fp(A, [1], []).union(fp(B, [7], [(-7, 7)])).union(fp("bot.py", [1]))
    assert gate.coverage_drop(before, after) == {A: (1, 1)}
    assert gate.coverage_drop(before, before) == {}
    assert list(gate.coverage_drop(before, EMPTY)) == [A, B]
