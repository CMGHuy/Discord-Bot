"""Candidate buckets DUP, SUBSUMED, PARAM, CONTRACT (v268 spec section 1 and 2).

Pure functions over TestRecords (shapes.py) and per-test Footprints
(footprint.py); exclusions (protected, [keep]) are applied later by report.py.
``nodeids`` are the tests a batch removes or merges; ``survivor`` is the test
that stays (DUP, SUBSUMED) or None (merge buckets). Never auto-applied.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

from testaudit.footprint import Footprint
from testaudit.shapes import TestRecord

BUCKET_ORDER = ("RETIRED-DEAD", "RETIRED-WITNESS", "PARAM", "CONTRACT", "DUP", "SUBSUMED")
MERGE_BUCKETS = ("PARAM", "CONTRACT")
CONTRACT_MIN_OWNERS = 3


@dataclass(frozen=True)
class Candidate:
    bucket: str
    suite: str
    nodeids: tuple[str, ...]
    survivor: str | None
    removable: int
    detail: str

    def to_dict(self) -> dict:
        data = asdict(self)
        data["nodeids"] = list(self.nodeids)
        return data

    @classmethod
    def from_dict(cls, d: dict) -> "Candidate":
        return cls(d["bucket"], d["suite"], tuple(d["nodeids"]), d.get("survivor"),
                   int(d["removable"]), d.get("detail", ""))


def removable_count(bucket: str, n: int) -> int:
    """Tests a batch removes: a merge turns n tests into one."""
    return max(n - 1, 0) if bucket in MERGE_BUCKETS else n


def _sorted(cands: list[Candidate]) -> list[Candidate]:
    return sorted(cands, key=lambda c: (-c.removable, c.nodeids[0]))


def _covered(rec: TestRecord, footprints: dict[str, Footprint]) -> Footprint | None:
    fp = footprints.get(rec.nodeid)
    return fp if fp is not None and not fp.is_empty() else None


def _home_score(rec: TestRecord, modules: set[str]) -> int:
    stem = Path(rec.path).stem.removeprefix("test_")
    return sum(1 for module in modules if module in stem)


def _natural_home(members: list[TestRecord], fp: Footprint) -> TestRecord:
    modules = {Path(path).stem for path, _ in fp.lines} - {"__init__", ""}
    return min(members, key=lambda r: (-_home_score(r, modules), r.nodeid))


def find_dup(records, footprints, suite) -> list[Candidate]:
    """Identical footprint, identical inputs, equal asserted-outcome sets."""
    groups: dict = defaultdict(list)
    for rec in records:
        fp = _covered(rec, footprints)
        if fp is not None:
            groups[(fp, rec.inputs, rec.outcomes)].append(rec)
    out = []
    for (fp, _, _), members in groups.items():
        if len(members) < 2:
            continue
        keep = _natural_home(members, fp)
        gone = tuple(sorted(r.nodeid for r in members if r is not keep))
        out.append(Candidate("DUP", suite, gone, keep.nodeid, len(gone),
                             f"identical footprint ({fp.size()} lines+arcs), inputs and outcomes"))
    return _sorted(out)


def _containers(i: int, pool: list, by_inputs: dict, by_outcome: dict) -> set[int]:
    rec, _ = pool[i]
    found = set(by_inputs[rec.inputs])
    for outcome in rec.outcomes:
        found &= by_outcome[outcome]
    found.discard(i)
    return found


def _broadest(i: int, pool: list, others: set[int]) -> int | None:
    _, fp = pool[i]
    wider = [j for j in others if pool[j][1].size() > fp.size() and fp.issubset(pool[j][1])]
    return min(wider, key=lambda j: (-pool[j][1].size(), pool[j][0].nodeid), default=None)


def find_subsumed(records, footprints, suite) -> list[Candidate]:
    """Footprint strictly inside another's, same inputs, the other asserts every outcome."""
    pool = [(rec, fp) for rec in records if (fp := _covered(rec, footprints)) is not None]
    by_inputs: dict = defaultdict(set)
    by_outcome: dict = defaultdict(set)
    for i, (rec, _) in enumerate(pool):
        by_inputs[rec.inputs].add(i)
        for outcome in rec.outcomes:
            by_outcome[outcome].add(i)
    out = []
    for i, (rec, fp) in enumerate(pool):
        j = _broadest(i, pool, _containers(i, pool, by_inputs, by_outcome))
        if j is not None:
            wide = pool[j]
            out.append(Candidate("SUBSUMED", suite, (rec.nodeid,), wide[0].nodeid, 1,
                                 f"footprint {fp.size()} inside {wide[1].size()}; same inputs; "
                                 f"survivor asserts all {len(rec.outcomes)} outcomes"))
    return _sorted(out)


def _owners(members: list[TestRecord]) -> set[tuple[str, str | None]]:
    return {(r.path, r.cls) for r in members}


def _group(records, attr: str) -> dict[str, list[TestRecord]]:
    groups: dict = defaultdict(list)
    for rec in records:
        groups[getattr(rec, attr)].append(rec)
    return groups


def find_param(records, suite) -> list[Candidate]:
    """Same shape hash in >= 2 tests and < CONTRACT_MIN_OWNERS owners (file + class)."""
    out = []
    for shape, members in _group(records, "shape").items():
        if len(members) < 2 or len(_owners(members)) >= CONTRACT_MIN_OWNERS:
            continue
        ids = tuple(sorted(r.nodeid for r in members))
        files = ", ".join(sorted({r.path for r in members}))
        out.append(Candidate("PARAM", suite, ids, None, len(ids) - 1, f"shape {shape} in {files}"))
    return _sorted(out)


def _shared_import(members: list[TestRecord]) -> bool:
    return bool(frozenset.intersection(*(r.imports for r in members)))


def _contract_groups(records):
    for shape, members in _group(records, "shape").items():
        yield f"shape {shape}", members, False
    for name, members in _group(records, "name").items():
        yield f"name {name}", members, True


def find_contract(records, suite) -> list[Candidate]:
    """One shape, or one name sharing a repo import, across >= CONTRACT_MIN_OWNERS owners."""
    out: list[Candidate] = []
    claimed: set[str] = set()
    for label, members, needs_import in _contract_groups(records):
        owners = len(_owners(members))
        if owners < CONTRACT_MIN_OWNERS or (needs_import and not _shared_import(members)):
            continue
        ids = tuple(sorted(r.nodeid for r in members))
        if set(ids) <= claimed:
            continue
        claimed.update(ids)
        out.append(Candidate("CONTRACT", suite, ids, None, len(ids) - 1,
                             f"{label} across {owners} classes/modules"))
    return _sorted(out)
