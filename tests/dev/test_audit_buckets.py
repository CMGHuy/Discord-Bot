"""v268 audit: the coverage and shape buckets (spec section 1 report table, section 2 rules)."""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

from testaudit import buckets  # noqa: E402
from testaudit.buckets import Candidate  # noqa: E402
from testaudit.footprint import Footprint  # noqa: E402
from testaudit.shapes import TestRecord  # noqa: E402


def _rec(nodeid, shape="s0", inputs=(), outcomes=("x == 1",), imports=()):
    path, *rest = nodeid.split("::")
    return TestRecord(nodeid, path, rest[-1], "::".join(rest[:-1]) or None, 1, shape,
                      frozenset(outcomes), frozenset(inputs), frozenset(imports), frozenset())


def _fp(*lines, module="swingbot/core/sizing.py"):
    return Footprint(frozenset((module, n) for n in lines), frozenset())


def test_candidate_round_trips_through_a_dict():
    cand = Candidate("DUP", "planning", ("a::t", "b::t"), "c::t", 2, "why")
    assert Candidate.from_dict(cand.to_dict()) == cand
    assert cand.to_dict()["nodeids"] == ["a::t", "b::t"]


def test_removable_counts_merges_as_n_minus_one():
    assert buckets.removable_count("PARAM", 4) == 3 and buckets.removable_count("CONTRACT", 3) == 2
    assert buckets.removable_count("DUP", 2) == 2 and buckets.removable_count("RETIRED-DEAD", 5) == 5


def test_dup_needs_same_footprint_inputs_and_outcomes_and_keeps_the_natural_home():
    recs = [_rec("tests/p/test_misc.py::test_a", shape="s1"), _rec("tests/p/test_sizing.py::test_b", shape="s2"),
            _rec("tests/p/test_other.py::test_c", shape="s3", inputs=("tmp_path",)),
            _rec("tests/p/test_more.py::test_d", shape="s4", outcomes=("x == 2",))]
    fps = {r.nodeid: _fp(1, 2) for r in recs}
    [cand] = buckets.find_dup(recs, fps, "planning")
    assert cand.survivor == "tests/p/test_sizing.py::test_b"  # file named after the covered module
    assert cand.nodeids == ("tests/p/test_misc.py::test_a",) and cand.removable == 1


def test_empty_or_missing_footprints_are_never_dup_or_subsumed():
    recs = [_rec("tests/p/test_x.py::test_a", shape="s1"), _rec("tests/p/test_x.py::test_b", shape="s2"),
            _rec("tests/p/test_x.py::test_c", shape="s3")]
    fps = {recs[0].nodeid: Footprint(), recs[1].nodeid: Footprint(), recs[2].nodeid: _fp(1)}
    assert buckets.find_dup(recs, fps, "s") == []
    assert buckets.find_subsumed(recs, fps, "s") == []


def test_subsumed_needs_a_strict_superset_same_inputs_and_every_outcome_and_picks_the_broadest():
    narrow = _rec("tests/p/test_x.py::test_narrow", shape="s1", outcomes=("x == 1",))
    mid = _rec("tests/p/test_x.py::test_mid", shape="s2", outcomes=("x == 1", "y"))
    broad = _rec("tests/p/test_x.py::test_broad", shape="s3", outcomes=("x == 1", "y", "z"))
    other_in = _rec("tests/p/test_x.py::test_in", shape="s4", inputs=("tmp_path",), outcomes=("x == 1", "y"))
    fewer = _rec("tests/p/test_x.py::test_fewer", shape="s5", outcomes=("q",))
    fps = {narrow.nodeid: _fp(1), mid.nodeid: _fp(1, 2), broad.nodeid: _fp(1, 2, 3),
           other_in.nodeid: _fp(1, 2, 3, 4), fewer.nodeid: _fp(1, 2, 3, 4, 5)}
    found = {c.nodeids[0]: c.survivor for c in
             buckets.find_subsumed([narrow, mid, broad, other_in, fewer], fps, "s")}
    assert found == {narrow.nodeid: broad.nodeid, mid.nodeid: broad.nodeid}


def test_param_groups_one_shape_within_fewer_than_three_owners():
    recs = [_rec("tests/p/test_x.py::test_a", shape="h1"), _rec("tests/p/test_x.py::test_b", shape="h1"),
            _rec("tests/p/test_y.py::test_c", shape="h1"), _rec("tests/p/test_x.py::test_d", shape="h2")]
    [cand] = buckets.find_param(recs, "s")
    assert cand.bucket == "PARAM" and cand.survivor is None and cand.removable == 2
    assert cand.nodeids == ("tests/p/test_x.py::test_a", "tests/p/test_x.py::test_b", "tests/p/test_y.py::test_c")


def test_a_shape_in_three_owners_is_contract_not_param():
    recs = [_rec(f"tests/p/test_x.py::Test{k}::test_round_trip", shape="h1") for k in "ABC"]
    assert buckets.find_param(recs, "s") == []
    [cand] = buckets.find_contract(recs, "s")
    assert cand.bucket == "CONTRACT" and cand.removable == 2 and "3 classes/modules" in cand.detail


def test_a_name_in_three_owners_is_contract_only_with_a_shared_import():
    shared = [_rec(f"tests/p/test_{k}.py::test_defaults", shape=f"h{k}", imports=("swingbot.core.store.Store",))
              for k in "abc"]
    unrelated = [_rec(f"tests/q/test_{k}.py::test_empty", shape=f"e{k}", imports=(f"swingbot.{k}.f",))
                 for k in "abc"]
    [cand] = buckets.find_contract(shared + unrelated, "s")
    assert cand.nodeids == tuple(sorted(r.nodeid for r in shared))
    assert cand.detail.startswith("name test_defaults")


def test_a_name_group_already_inside_a_shape_group_is_not_repeated():
    recs = [_rec(f"tests/p/test_{k}.py::test_same", shape="h1", imports=("swingbot.m.f",)) for k in "abc"]
    assert len(buckets.find_contract(recs, "s")) == 1
