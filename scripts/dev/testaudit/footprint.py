"""Per-test coverage footprints (v268 spec section 1, analyse: footprint).

Read with sqlite3 straight from the coverage 7 data file (tables file, context,
arc, line_bits): one pass loads every context, where coverage.CoverageData
would need one query per context. Under --cov-branch only arcs are stored and a
line is covered when it is an arc endpoint > 0 (CoverageData.lines() in arc
mode). Paths become repo-relative posix; files outside the repo are dropped.
The |setup/|run/|teardown phases and parametrize ids merge into one test
function, the unit suites.count_tests counts. Coverage with an empty context
(imports, collection) belongs to no test but counts in suite_union.
"""
from __future__ import annotations

import os
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from testaudit import REPO

_PHASES = ("setup", "run", "teardown")


@dataclass(frozen=True)
class Footprint:
    lines: frozenset[tuple[str, int]] = frozenset()
    arcs: frozenset[tuple[str, int, int]] = frozenset()

    def union(self, other: "Footprint") -> "Footprint":
        return Footprint(self.lines | other.lines, self.arcs | other.arcs)

    def issubset(self, other: "Footprint") -> bool:
        return self.lines <= other.lines and self.arcs <= other.arcs

    def is_empty(self) -> bool:
        return not self.lines and not self.arcs

    def size(self) -> int:
        return len(self.lines) + len(self.arcs)


EMPTY = Footprint()


def context_nodeid(context: str) -> str | None:
    """`path::[Class::]name` of a dynamic context; None for the empty context."""
    if not context:
        return None
    base, sep, phase = context.rpartition("|")
    if sep and phase in _PHASES:
        context = base
    cut = context.find("[")
    if cut > 0 and context.endswith("]"):
        context = context[:cut]
    return context or None


def _rel(path: str, repo: Path) -> str | None:
    root = os.path.abspath(repo)
    full = os.path.abspath(path)
    if not os.path.normcase(full).startswith(os.path.normcase(root) + os.sep):
        return None
    return full[len(root) + 1:].replace(os.sep, "/")


def _nums(blob: bytes) -> list[int]:
    """coverage.numbits decoding: bit j of byte i set means number i*8+j."""
    return [i * 8 + bit for i, byte in enumerate(blob) for bit in range(8) if byte & (1 << bit)]


def _connect(cov_file: Path) -> sqlite3.Connection:
    if not cov_file.is_file():
        raise FileNotFoundError(cov_file)
    return sqlite3.connect(f"{cov_file.resolve().as_uri()}?mode=ro", uri=True)


def _tables(con: sqlite3.Connection) -> set[str]:
    return {row[0] for row in con.execute("select name from sqlite_master where type = 'table'")}


def _files(con: sqlite3.Connection, repo: Path) -> dict[int, str]:
    found = {}
    for fid, path in con.execute("select id, path from file"):
        rel = _rel(path, repo)
        if rel:
            found[fid] = rel
    return found


def _add_arcs(con, files, contexts, lines, arcs) -> None:
    for fid, cid, start, end in con.execute("select file_id, context_id, fromno, tono from arc"):
        path = files.get(fid)
        if path is None:
            continue
        key = contexts.get(cid)
        arcs[key].add((path, start, end))
        lines[key].update((path, n) for n in (start, end) if n > 0)


def _add_line_bits(con, files, contexts, lines) -> None:
    for fid, cid, blob in con.execute("select file_id, context_id, numbits from line_bits"):
        path = files.get(fid)
        if path is not None:
            lines[contexts.get(cid)].update((path, n) for n in _nums(blob))


def _load(cov_file: Path, repo: Path) -> dict[str | None, Footprint]:
    """Footprint per test node id; key None holds the empty-context coverage."""
    con = _connect(cov_file)
    try:
        tables = _tables(con)
        files = _files(con, repo)
        contexts = {cid: context_nodeid(ctx) for cid, ctx in con.execute("select id, context from context")}
        lines: dict = defaultdict(set)
        arcs: dict = defaultdict(set)
        if "arc" in tables:
            _add_arcs(con, files, contexts, lines, arcs)
        if "line_bits" in tables:
            _add_line_bits(con, files, contexts, lines)
    finally:
        con.close()
    return {key: Footprint(frozenset(lines[key]), frozenset(arcs[key])) for key in set(lines) | set(arcs)}


def load_footprints(cov_file: Path, repo: Path = REPO) -> dict[str, Footprint]:
    return {key: fp for key, fp in _load(cov_file, repo).items() if key is not None}


def suite_union(cov_file: Path, repo: Path = REPO) -> Footprint:
    """Everything the suite's run covered, empty context included."""
    total = EMPTY
    for fp in _load(cov_file, repo).values():
        total = total.union(fp)
    return total


def union_of(cov_files: Iterable[Path], repo: Path = REPO) -> Footprint:
    """Union of several suites' data files; the caller filters missing ones."""
    total = EMPTY
    for cov_file in cov_files:
        total = total.union(suite_union(cov_file, repo))
    return total


def by_module(fp: Footprint) -> dict[str, Footprint]:
    lines: dict = defaultdict(set)
    arcs: dict = defaultdict(set)
    for item in fp.lines:
        lines[item[0]].add(item)
    for item in fp.arcs:
        arcs[item[0]].add(item)
    return {path: Footprint(frozenset(lines[path]), frozenset(arcs[path]))
            for path in sorted(set(lines) | set(arcs))}
