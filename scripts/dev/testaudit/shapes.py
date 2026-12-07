"""Per-test AST records (v268 spec section 1, ``analyse``).

Static only: no test module is imported or run. One TestRecord per test
function; parametrize cases are one record (the unit suites.count_tests counts).
Discovery follows pytest's defaults: functions ``test*``, classes ``Test*``.
"""
from __future__ import annotations

import ast
import copy
import hashlib
from dataclasses import dataclass
from pathlib import Path

from testaudit import REPO

import suites  # scripts/dev, put on sys.path by the testaudit package

REPO_ROOTS = ("swingbot", "scripts", "bot", "admin_ui")
LITERAL = "<lit>"
_RAISES = ("raises", "warns", "deprecated_call")
FuncDef = ast.FunctionDef | ast.AsyncFunctionDef


@dataclass(frozen=True)
class TestRecord:
    __test__ = False  # not a pytest test class
    nodeid: str
    path: str
    name: str
    cls: str | None
    lineno: int
    shape: str
    outcomes: frozenset[str]
    inputs: frozenset[str]
    imports: frozenset[str]
    markers: frozenset[str]


def _all_args(args: ast.arguments) -> list[ast.arg]:
    found = [*args.posonlyargs, *args.args, *args.kwonlyargs]
    return found + [a for a in (args.vararg, args.kwarg) if a]


def _without_docstring(body: list[ast.stmt]) -> list[ast.stmt]:
    first = body[0] if body else None
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) \
            and isinstance(first.value.value, str):
        return body[1:]
    return body


def _bound_names(fn: FuncDef) -> list[str]:
    """Names the test binds itself, in a deterministic first-binding order."""
    params = {a.arg for a in _all_args(fn.args)}
    seen: dict[str, None] = {}
    for node in ast.walk(fn):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and node.id not in params:
            seen.setdefault(node.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            seen.setdefault(node.name)
    return list(seen)


class _Normaliser(ast.NodeTransformer):
    def __init__(self, local_names: list[str]):
        self.rename = {name: f"_v{i}" for i, name in enumerate(local_names)}

    def visit_Constant(self, node: ast.Constant) -> ast.AST:
        return ast.copy_location(ast.Constant(value=LITERAL), node)

    def visit_JoinedStr(self, node: ast.JoinedStr) -> ast.AST:
        return ast.copy_location(ast.Constant(value=LITERAL), node)

    def visit_UnaryOp(self, node: ast.UnaryOp) -> ast.AST:
        if isinstance(node.op, (ast.USub, ast.UAdd)) and isinstance(node.operand, ast.Constant):
            return ast.copy_location(ast.Constant(value=LITERAL), node)
        return self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> ast.AST:
        node.id = self.rename.get(node.id, node.id)
        return node


def shape_hash(fn: FuncDef) -> str:
    """Hash of the normalised test (see module doc); equal hashes = PARAM candidates."""
    node = copy.deepcopy(fn)
    node.name = "_"
    node.decorator_list = []
    node.returns = None
    node.body = _without_docstring(node.body) or [ast.Pass()]
    node = _Normaliser(_bound_names(node)).visit(node)
    dumped = ast.dump(node, annotate_fields=False, include_attributes=False)
    return hashlib.sha1(dumped.encode("utf-8")).hexdigest()[:16]


def _call_args_text(node: ast.Call) -> str:
    parts = [ast.unparse(a) for a in node.args]
    parts += [f"{k.arg}={ast.unparse(k.value)}" if k.arg else f"**{ast.unparse(k.value)}"
              for k in node.keywords]
    return ", ".join(parts)


def _call_outcome(node: ast.Call) -> str | None:
    short = ast.unparse(node.func).rsplit(".", 1)[-1]
    if short in _RAISES:
        return f"{short}:{_call_args_text(node)}"
    if isinstance(node.func, ast.Attribute) and node.func.attr.startswith("assert"):
        return ast.unparse(node)
    return None


def asserted_outcomes(fn: FuncDef) -> frozenset[str]:
    """Each assert's expression (with its compared value), raises/warns, mock asserts."""
    out: set[str] = set()
    for node in ast.walk(fn):
        if isinstance(node, ast.Assert):
            out.add(ast.unparse(node.test))
        elif isinstance(node, ast.Call):
            text = _call_outcome(node)
            if text:
                out.add(text)
    return frozenset(out)


def _usefixtures(fn: FuncDef) -> set[str]:
    found: set[str] = set()
    for deco in fn.decorator_list:
        if isinstance(deco, ast.Call) and ast.unparse(deco.func).endswith("usefixtures"):
            found |= {a.value for a in deco.args
                      if isinstance(a, ast.Constant) and isinstance(a.value, str)}
    return found


def requested_inputs(fn: FuncDef) -> frozenset[str]:
    """Fixtures and parametrize arguments the test requests (self/cls dropped)."""
    names = {a.arg for a in _all_args(fn.args)} - {"self", "cls"}
    return frozenset(names | _usefixtures(fn))


def _marker_name(node: ast.expr) -> str | None:
    text = ast.unparse(node.func if isinstance(node, ast.Call) else node)
    for prefix in ("pytest.mark.", "mark."):
        if text.startswith(prefix):
            return text[len(prefix):].split(".")[0]
    return None


def _markers_of(nodes: list[ast.expr]) -> set[str]:
    return {name for node in nodes if (name := _marker_name(node))}


def _module_markers(tree: ast.Module) -> set[str]:
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "pytestmark" for t in stmt.targets):
            value = stmt.value
            return _markers_of(value.elts if isinstance(value, (ast.List, ast.Tuple)) else [value])
    return set()


def _is_repo_module(dotted: str) -> bool:
    return dotted.split(".")[0] in REPO_ROOTS


def _from_import(node: ast.ImportFrom) -> set[str]:
    if node.level or not node.module or not _is_repo_module(node.module):
        return set()
    return {f"{node.module}.{a.name}" for a in node.names if a.name != "*"}


def _importorskip(node: ast.Call) -> set[str]:
    arg = node.args[0] if node.args else None
    if not ast.unparse(node.func).endswith("importorskip"):
        return set()
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and _is_repo_module(arg.value):
        return {arg.value}
    return set()


def _import_names(node: ast.AST) -> set[str]:
    if isinstance(node, ast.Import):
        return {a.name for a in node.names if _is_repo_module(a.name)}
    if isinstance(node, ast.ImportFrom):
        return _from_import(node)
    if isinstance(node, ast.Call):
        return _importorskip(node)
    return set()


def _imports_in(nodes) -> set[str]:
    found: set[str] = set()
    for node in nodes:
        found |= _import_names(node)
    return found


def _module_level_nodes(tree: ast.Module) -> list[ast.AST]:
    """Every node outside a function body (class bodies and try blocks included)."""
    found: list[ast.AST] = []
    stack: list[ast.AST] = list(tree.body)
    while stack:
        node = stack.pop()
        found.append(node)
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            stack.extend(ast.iter_child_nodes(node))
    return found


def _walk_tests(body: list[ast.stmt], owner: list[str], marks: set[str]):
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            yield node, owner, marks
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            yield from _walk_tests(node.body, [*owner, node.name],
                                   marks | _markers_of(node.decorator_list))


def _record(rel: str, fn: FuncDef, owner: list[str], marks: set[str],
            module_imports: set[str]) -> TestRecord:
    return TestRecord(
        nodeid="::".join([rel, *owner, fn.name]), path=rel, name=fn.name,
        cls="::".join(owner) or None, lineno=fn.lineno, shape=shape_hash(fn),
        outcomes=asserted_outcomes(fn), inputs=requested_inputs(fn),
        imports=frozenset(module_imports | _imports_in(ast.walk(fn))),
        markers=frozenset(marks | _markers_of(fn.decorator_list)))


def records_for_file(path: Path, repo: Path = REPO) -> list[TestRecord]:
    rel = path.resolve().relative_to(repo.resolve()).as_posix()
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
    module_imports = _imports_in(_module_level_nodes(tree))
    module_marks = _module_markers(tree)
    return [_record(rel, fn, owner, marks, module_imports)
            for fn, owner, marks in _walk_tests(tree.body, [], module_marks)]


def records_for_suite(suite: str, repo: Path = REPO) -> list[TestRecord]:
    """Every test record of one suite in tests/suites.toml (static, no pytest run)."""
    _, defined = suites.load(repo / "tests" / "suites.toml")
    if suite not in defined:
        raise KeyError(f"unknown suite {suite!r}; known: {', '.join(defined)}")
    files = [f for p in defined[suite]["paths"] for f in suites.test_files(p, repo)]
    return [rec for f in files for rec in records_for_file(f, repo)]
