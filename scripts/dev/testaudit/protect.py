"""Protected tests and the keep list (v268 spec section 1).

Protected tests are never a candidate in any bucket: the path allowlist below,
the ``@pytest.mark.invariant`` marker, and ``[protected]`` entries in
tests/.audit-keep.toml. ``[keep]`` entries are reviewed candidates, excluded
from every later report. ``[renamed]`` maps an inventoried node id to its new
id so the done-when inventory check follows a rename.

Keys are a node id (``path::[Class::]name``), a class id (``path::Class``) or
a path prefix (no ``::``). Values are one-line reasons.
"""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from testaudit import KEEP_FILE

PROTECTED_PREFIXES: tuple[str, ...] = (
    "tests/hooks/",
    "tests/dev/",
    "tests/backtesting/test_preregistration_ledger_file.py",
)
INVARIANT_MARKER = "invariant"
_TABLES = ("protected", "keep", "renamed")


@dataclass(frozen=True)
class KeepList:
    protected: dict[str, str] = field(default_factory=dict)
    keep: dict[str, str] = field(default_factory=dict)
    renamed: dict[str, str] = field(default_factory=dict)


def _table(data: dict, name: str) -> dict[str, str]:
    table = data.get(name, {})
    if not isinstance(table, dict):
        raise ValueError(f"[{name}] must be a table")
    for key, value in table.items():
        if not isinstance(value, str) or not value.strip() or "\n" in value:
            raise ValueError(f"[{name}] {key!r} needs a one-line reason")
    return dict(table)


def load_keep(path: Path = KEEP_FILE) -> KeepList:
    """The keep file's three tables; a missing file is an empty list."""
    if not path.is_file():
        return KeepList()
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    unknown = sorted(set(data) - set(_TABLES))
    if unknown:
        raise ValueError(f"unknown table(s) in {path.name}: {', '.join(unknown)}")
    return KeepList(*(_table(data, name) for name in _TABLES))


def key_matches(nodeid: str, key: str) -> bool:
    """Node id, class id or path prefix; a node-id key never matches a longer name."""
    if nodeid == key:
        return True
    if "::" in key:
        return nodeid.startswith(key + "::")
    return nodeid.startswith(key)


def _lookup(nodeid: str, table: dict[str, str]) -> str | None:
    for key, reason in table.items():
        if key_matches(nodeid, key):
            return reason
    return None


def protection_reason(nodeid: str, markers: frozenset[str], keep: KeepList) -> str | None:
    """Why this test may never be a candidate, or None."""
    for prefix in PROTECTED_PREFIXES:
        if nodeid.startswith(prefix):
            return f"protected path {prefix}"
    reason = _lookup(nodeid, keep.protected)
    if reason:
        return f"protected: {reason}"
    return "marker: invariant" if INVARIANT_MARKER in markers else None


def exclusion_reason(nodeid: str, markers: frozenset[str], keep: KeepList) -> str | None:
    """Protection, else a [keep] entry; None means the test may be a candidate."""
    reason = protection_reason(nodeid, markers, keep)
    if reason:
        return reason
    kept = _lookup(nodeid, keep.keep)
    return f"keep: {kept}" if kept else None
