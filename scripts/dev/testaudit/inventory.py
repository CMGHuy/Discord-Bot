"""Protected-test inventory (v268 spec section 1 and Done when).

The inventory is committed (``.test-audit/`` is gitignored) so the done-when
check -- every protected test still exists, by node id or recorded rename --
survives the worktree.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from testaudit import REPO
from testaudit.protect import INVARIANT_MARKER, KeepList, protection_reason
from testaudit.shapes import TestRecord, records_for_suite

import suites  # scripts/dev, put on sys.path by the testaudit package

INVENTORY_FILE = REPO / "docs" / "superpowers" / "results" / "2026-12-07-v268-protected-inventory.json"


def all_records(repo: Path = REPO) -> list[TestRecord]:
    """Records of every suite in tests/suites.toml (static parse, no pytest run)."""
    _, defined = suites.load(repo / "tests" / "suites.toml")
    return [rec for name in defined for rec in records_for_suite(name, repo)]


def protected_inventory(records: list[TestRecord], keep: KeepList) -> dict[str, str]:
    found = {}
    for rec in records:
        reason = protection_reason(rec.nodeid, rec.markers, keep)
        if reason:
            found[rec.nodeid] = reason
    return dict(sorted(found.items()))


def marker_count(records: list[TestRecord]) -> int:
    return sum(1 for rec in records if INVARIANT_MARKER in rec.markers)


def missing(saved: dict[str, str], records: list[TestRecord], keep: KeepList) -> list[str]:
    """Saved ids absent from the tree, after following [renamed]."""
    current = {rec.nodeid for rec in records}
    return sorted(old for old in saved
                  if old not in current and keep.renamed.get(old) not in current)


def inventory_payload(records: list[TestRecord], keep: KeepList, today: dt.date | None = None) -> dict:
    return {"generated": (today or dt.date.today()).isoformat(),
            "marker_count": marker_count(records),
            "tests": protected_inventory(records, keep)}


def load_inventory(path: Path | None = None) -> dict[str, str]:
    path = path or INVENTORY_FILE
    return json.loads(path.read_text(encoding="utf-8"))["tests"]


def write_inventory(payload: dict, path: Path | None = None) -> Path:
    path = path or INVENTORY_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path
