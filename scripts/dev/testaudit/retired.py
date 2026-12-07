"""Buckets RETIRED-DEAD and RETIRED-WITNESS (v268 spec section 1 and 2).

RETIRED-DEAD: a test imports a repo symbol that no longer exists, decided from
the target module's AST (nothing is imported). RETIRED-WITNESS: the test file
stem or test name carries a ``vN`` token of a no-lift plan or a closed
pre-registration row, or the file stem contains a no-lift plan's slug
(after ``vN-``, ``-`` -> ``_``). Witnesses go through the witness protocol.
"""
from __future__ import annotations

import ast
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from testaudit import REPO
from testaudit.buckets import Candidate

NO_LIFT_DIR = Path("docs") / "superpowers" / "plans" / "no-lift"
METHODOLOGY = Path("docs") / "claude" / "backtest-methodology.md"
CLOSED_HEADING = "### Closed pre-registrations — do not re-run these"
CLOSED_SOURCE = "closed pre-registration table"
MIN_SLUG = 8
_PLAN_NAME = re.compile(r"^\d{4}-\d{2}-\d{2}-(v\d+)-(.+?)(?:_\d+[a-z]?-[^.]*)?\.md$")
_TOKEN = re.compile(r"(?<![a-z0-9])v\d+(?![0-9])")
_SCOPE_BARRIERS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)


def _bound(node: ast.AST) -> set[str]:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return {node.name}
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return {(a.asname or a.name).split(".")[0] for a in node.names}
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
        return {node.id}
    return set()


@lru_cache(maxsize=None)
def _module_names(path: Path) -> frozenset[str]:
    """Names bound at module level (inside if/try too, never inside a def or class)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    stack: list[ast.AST] = list(tree.body)
    while stack:
        node = stack.pop()
        names |= _bound(node)
        if not isinstance(node, _SCOPE_BARRIERS):
            stack.extend(ast.iter_child_nodes(node))
    return frozenset(names)


def _module_path(parts: list[str], repo: Path) -> Path | None:
    base = repo.joinpath(*parts)
    for candidate in (base.parent / f"{parts[-1]}.py", base / "__init__.py"):
        if candidate.is_file():
            return candidate
    return base if base.is_dir() else None


def symbol_exists(dotted: str, repo: Path = REPO) -> bool:
    parts = dotted.split(".")
    for i in range(len(parts), 0, -1):
        found = _module_path(parts[:i], repo)
        if found is None:
            continue
        if i == len(parts):
            return True
        if found.is_dir():  # namespace package: the name would have been a submodule
            return False
        names = _module_names(found)
        return parts[i] in names or "*" in names or "__getattr__" in names
    return False


def _grouped(bucket: str, suite: str, reasons: dict[str, str], records) -> list[Candidate]:
    groups: dict = defaultdict(list)
    for rec in records:
        if rec.nodeid in reasons:
            groups[(rec.path, reasons[rec.nodeid])].append(rec.nodeid)
    out = [Candidate(bucket, suite, tuple(sorted(ids)), None, len(ids), detail)
           for (_, detail), ids in groups.items()]
    return sorted(out, key=lambda c: (-c.removable, c.nodeids[0]))


def find_dead(records, suite, repo: Path = REPO) -> list[Candidate]:
    reasons = {}
    for rec in records:
        missing = sorted(d for d in rec.imports if not symbol_exists(d, repo))
        if missing:
            reasons[rec.nodeid] = "missing: " + ", ".join(missing)
    return _grouped("RETIRED-DEAD", suite, reasons, records)


def _no_lift_stamps(folder: Path) -> dict[str, str]:
    stamps: dict[str, str] = {}
    for path in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        match = _PLAN_NAME.match(path.name)
        if not match:
            continue
        source = f"no-lift {path.name}"
        stamps.setdefault(match.group(1), source)
        slug = match.group(2).replace("-", "_")
        if len(slug) >= MIN_SLUG:
            stamps.setdefault(slug, source)
    return stamps


def _closed_table_tags(doc: Path) -> set[str]:
    """Same rule as tests/backtesting/test_preregistration_ledger_file.py::_closed_table_tags."""
    lines = doc.read_text(encoding="utf-8").splitlines() if doc.is_file() else []
    if CLOSED_HEADING not in lines:
        return set()
    tags: set[str] = set()
    for line in lines[lines.index(CLOSED_HEADING) + 1:]:
        if line.startswith("|"):
            tags.update(re.findall(r"\((v\d+)", line))
        elif line.strip():
            break
    return tags


def witness_stamps(repo: Path = REPO) -> dict[str, str]:
    stamps = _no_lift_stamps(repo / NO_LIFT_DIR)
    for tag in sorted(_closed_table_tags(repo / METHODOLOGY)):
        stamps.setdefault(tag, CLOSED_SOURCE)
    return stamps


def _witness_reason(rec, stamps: dict[str, str]) -> str | None:
    stem = Path(rec.path).stem.lower()
    for token in sorted(set(_TOKEN.findall(stem)) | set(_TOKEN.findall(rec.name.lower()))):
        if token in stamps:
            return f"{token} -> {stamps[token]}"
    for token, source in sorted(stamps.items()):
        if not token.startswith("v") or not token[1:].isdigit():
            if token in stem:
                return f"{token} -> {source}"
    return None


def find_witness(records, suite, stamps: dict[str, str]) -> list[Candidate]:
    reasons = {rec.nodeid: reason for rec in records if (reason := _witness_reason(rec, stamps))}
    return _grouped("RETIRED-WITNESS", suite, reasons, records)
