"""Mutation spot-check (v268 spec section 1 mutate; section 3 step 3).

Mutants come only from lines in the deleted test's footprint under swingbot/,
bot.py and admin_ui.py (tests reach scripts/ through absolute sys.path inserts
an overlay cannot intercept). Each mutant is spliced into the original text of
one single-line node, so every other line keeps its number. A mutant counts
only when the deleted test fails on it; the pair passes when the survivor fails
every counting mutant, and is "unprovable" with no counting mutant. The mutated
copy lives in a temp overlay placed first on PYTHONPATH (python -P, cwd at the
repo root, pytest --import-mode=append); the working tree is never written. An
unmutated control run comes first: a pair failing it is unprovable.
"""
from __future__ import annotations

import ast
import io
import math
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from testaudit import REPO, collect
from testaudit.footprint import Footprint

OPERATORS = ("compare", "negate", "return_none", "const_pm1")
MUTABLE_ROOTS = ("swingbot/", "bot.py", "admin_ui.py")
MIN_COUNTING = 3
CANDIDATES_PER_MINIMUM = 4
_RECORD = "mutated.txt"
_TIMEOUT = 900  # seconds per pytest run; a hanging mutant counts as a failing test


@dataclass(frozen=True)
class Mutant:
    path: str
    line: int
    operator: str


@dataclass
class MutateResult:
    verdict: str  # "pass" | "fail" | "unprovable"
    counting: int
    killed: int
    mutants: list[Mutant] = field(default_factory=list)


def _covers(node: ast.AST, line: int) -> bool:
    start = getattr(node, "lineno", None)
    return start is None or start <= line <= node.end_lineno


def _nodes_on(tree: ast.AST, line: int) -> list[ast.AST]:
    """Single-line nodes on `line`, outer before inner, left to right; f-strings skipped."""
    found, stack = [], [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, ast.JoinedStr) or not _covers(node, line):
            continue
        if getattr(node, "lineno", None) == line == getattr(node, "end_lineno", None):
            found.append(node)
        stack.extend(reversed(list(ast.iter_child_nodes(node))))
    return found


def _compare(nodes, text, tests):
    for node in nodes:
        if isinstance(node, ast.Compare):
            return node, f"(not ({text(node)}))"
    return None


def _negate(nodes, text, tests):
    for node in nodes:
        if isinstance(node, ast.Constant) and isinstance(node.value, bool):
            return node, str(not node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return node, f"({text(node.operand)})"
        if id(node) in tests and not isinstance(node, ast.Compare):
            return node, f"(not ({text(node)}))"
    return None


def _return_none(nodes, text, tests):
    for node in nodes:
        if isinstance(node, ast.Return) and node.value is not None:
            is_none = isinstance(node.value, ast.Constant) and node.value.value is None
            return node.value, "0" if is_none else "None"
    return None


def _const_pm1(nodes, text, tests):
    for node in nodes:
        value = getattr(node, "value", None) if isinstance(node, ast.Constant) else None
        if type(value) in (int, float) and math.isfinite(value):
            return node, repr(value + 1)
    return None


_RULES = {"compare": _compare, "negate": _negate, "return_none": _return_none, "const_pm1": _const_pm1}


def _parse(source: str) -> ast.AST | None:
    try:
        return ast.parse(source)
    except SyntaxError:
        return None


def mutate_source(source: str, line: int, operator: str) -> str | None:
    """`source` with one node on `line` mutated, or None when nothing applies."""
    if operator not in _RULES:
        raise ValueError(f"unknown mutation operator {operator!r}; known: {', '.join(OPERATORS)}")
    tree = _parse(source)
    lines = io.StringIO(source, newline="").readlines()
    if tree is None or not 1 <= line <= len(lines):
        return None
    raw = lines[line - 1].encode("utf-8")
    tests = {id(n.test) for n in ast.walk(tree) if isinstance(n, (ast.If, ast.While, ast.IfExp))}
    hit = _RULES[operator](_nodes_on(tree, line),
                           lambda n: raw[n.col_offset:n.end_col_offset].decode("utf-8"), tests)
    if hit is None:
        return None
    node, replacement = hit
    lines[line - 1] = (raw[:node.col_offset] + replacement.encode("utf-8") + raw[node.end_col_offset:]).decode("utf-8")
    mutated = "".join(lines)
    return mutated if mutated != source and _parse(mutated) is not None else None


def _mutable(path: str) -> bool:
    return path.startswith(MUTABLE_ROOTS[0]) or path in MUTABLE_ROOTS[1:]


def _spread(items: list, k: int) -> list:
    """k evenly spaced items first, then the rest in order (deterministic)."""
    if len(items) <= k:
        return list(items)
    first = sorted({int(i * len(items) / k) for i in range(k)})
    chosen = set(first)
    return [items[i] for i in first] + [item for i, item in enumerate(items) if i not in chosen]


def _source(cache: dict, repo: Path, path: str) -> str | None:
    if path not in cache:
        file = repo / path
        cache[path] = file.read_text(encoding="utf-8") if file.is_file() else None
    return cache[path]


def _first_operator(source: str, line: int, index: int) -> str | None:
    for k in range(len(OPERATORS)):
        operator = OPERATORS[(index + k) % len(OPERATORS)]
        if mutate_source(source, line, operator) is not None:
            return operator
    return None


def pick_mutants(fp: Footprint, repo: Path = REPO, minimum: int = MIN_COUNTING) -> list[Mutant]:
    cap = minimum * CANDIDATES_PER_MINIMUM
    lines = sorted(item for item in fp.lines if _mutable(item[0]))
    cache: dict[str, str | None] = {}
    mutants: list[Mutant] = []
    for index, (path, line) in enumerate(_spread(lines, cap)):
        source = _source(cache, repo, path)
        operator = _first_operator(source, line, index) if source is not None else None
        if operator:
            mutants.append(Mutant(path, line, operator))
        if len(mutants) >= cap:
            break
    return mutants


def _ensure_copy(path: str, overlay: Path, repo: Path) -> None:
    root = path.split("/", 1)[0]
    source, target = repo / root, overlay / root
    if target.exists():
        return
    overlay.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__"))
    else:
        shutil.copy2(source, target)


def _restore(tmp: Path, overlay: Path, repo: Path) -> None:
    record = tmp / _RECORD
    if record.is_file():
        rel = record.read_text(encoding="utf-8").strip()
        shutil.copy2(repo / rel, overlay / rel)
        record.unlink()


def _clean_overlay(mutants: list[Mutant], tmp: Path, repo: Path) -> Path:
    overlay = tmp / "overlay"
    for mutant in mutants:
        _ensure_copy(mutant.path, overlay, repo)
    _restore(tmp, overlay, repo)
    return overlay


def build_overlay(mutant: Mutant, tmp: Path, repo: Path = REPO) -> Path:
    """tmp/overlay with the mutant applied; the previous mutant's file restored first."""
    overlay = _clean_overlay([mutant], tmp, repo)
    mutated = mutate_source((repo / mutant.path).read_text(encoding="utf-8"), mutant.line, mutant.operator)
    if mutated is None:
        raise ValueError(f"{mutant} no longer applies to {mutant.path}")
    (overlay / mutant.path).write_text(mutated, encoding="utf-8")
    (tmp / _RECORD).write_text(mutant.path, encoding="utf-8")
    return overlay


def node_passes(nodeid: str, overlay: Path | None, repo: Path = REPO) -> bool:
    """One test in a fresh interpreter: -P keeps cwd off sys.path, the overlay comes first,
    --import-mode=append stops pytest from putting the repo root ahead of it."""
    root = str(Path(repo).resolve())
    env = collect.collect_env(None)
    env["PYTHONPATH"] = root if overlay is None else f"{Path(overlay).resolve()}{os.pathsep}{root}"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    cmd = [sys.executable, "-P", "-m", "pytest", "-o", "addopts=", "-p", "no:cacheprovider", "-q", "-x",
           "--import-mode=append", nodeid]
    try:
        proc = subprocess.run(cmd, cwd=repo, env=env, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=_TIMEOUT)
    except subprocess.TimeoutExpired:
        return False
    return proc.returncode == 0


def _run_mutants(deleted: str, survivor: str, mutants: list[Mutant], tmp: Path, repo: Path) -> MutateResult:
    counting = killed = 0
    tried: list[Mutant] = []
    for mutant in mutants:
        tried.append(mutant)
        overlay = build_overlay(mutant, tmp, repo)
        if node_passes(deleted, overlay, repo):
            continue  # the deleted test does not see this mutant: it proves nothing
        counting += 1
        if node_passes(survivor, overlay, repo):
            return MutateResult("fail", counting, killed, tried)
        killed += 1
        if counting >= MIN_COUNTING:
            break
    return MutateResult("pass" if counting else "unprovable", counting, killed, tried)


def mutate_pair(deleted: str, survivor: str, fp: Footprint, repo: Path = REPO) -> MutateResult:
    mutants = pick_mutants(fp, repo)
    if not mutants:
        return MutateResult("unprovable", 0, 0, [])
    with tempfile.TemporaryDirectory(prefix="v268-mutate-") as td:
        tmp = Path(td)
        overlay = _clean_overlay(mutants, tmp, repo)
        if not (node_passes(deleted, overlay, repo) and node_passes(survivor, overlay, repo)):
            return MutateResult("unprovable", 0, 0, [])  # red under the overlay before any mutation
        return _run_mutants(deleted, survivor, mutants, tmp, repo)
