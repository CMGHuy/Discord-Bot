# v268 — Test consolidation, part 1: audit foundations (dependency, marker, `testaudit` package, protect + keep list, AST records, inventory + CLI, protected seed)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-07-v268-test-consolidation-design.md](../specs/2026-12-07-v268-test-consolidation-design.md)
**Index:** [2026-12-07-v268-test-consolidation_0-index.md](2026-12-07-v268-test-consolidation_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Tasks V268-1..V268-4. V268-1 first; V268-2 needs V268-1; V268-3 needs V268-1 and V268-2 and creates the CLI; V268-4 needs V268-3 (it writes the inventory through the CLI). All work runs in the worktree `.claude/worktrees/v268-test-consolidation`; every path and command below is relative to that worktree's root. Commits carry author and committer `caominhgiahuy@gmail.com`.

Python listings below separate top-level definitions with one blank line to keep this file compact; write them to disk with PEP 8's two.

Decisions this part fixes (beyond the index contracts):

- **Key matching in `tests/.audit-keep.toml`** (`protect.key_matches`): a key equals the node id, or is a class id (`path::Class`) matching `path::Class::...`, or (no `::`) is a path prefix. A node-id key never matches a longer test name (`::test_x` does not match `::test_x_more`).
- **Reason order** in `protection_reason`: path allowlist, then `[protected]` (its reason is the informative one), then the `invariant` marker.
- **`[protected]` reasons start with a category word**: `lookahead:`, `parity:`, `cache:`, `pit:`, `seed:`, `measured-empty:` (V268-4 pins this).
- **Test discovery** follows pytest's defaults: functions named `test*`, classes named `Test*` (nested classes recurse). One record per function; parametrize cases are one record.
- **`TestRecord.imports`** = repo imports at module level (outside any function, `try:` blocks included) plus imports and `pytest.importorskip("...")` inside that test. Repo roots: `swingbot`, `scripts`, `bot`, `admin_ui`; modules reached through `sys.path.insert` (`import suites`) are not seen.
- **Extra helpers in part 1** (no ledger contract, available to later parts): `protect.key_matches`, `inventory.all_records(repo)`, `inventory.inventory_payload(records, keep, today=None)`, `inventory.load_inventory(path=None)`, `inventory.write_inventory(payload, path=None)`.

# Phase 0 — Audit tool foundations

### Task V268-1: Foundations: pytest-cov, `.test-audit/` ignore, `invariant` marker, `testaudit` package, protect + keep list

**Model:** sonnet — new small module with a clear contract and config one-liners; no judgement calls.

**Files:**
- Modify: `requirements.txt` (test-only block, after `pytest-xdist>=3.8`, lines ~101–104)
- Modify: `.gitignore` (append)
- Modify: `pytest.ini` (`markers =` block, after `real_engine`)
- Create: `scripts/dev/testaudit/__init__.py`
- Create: `scripts/dev/testaudit/protect.py`
- Create: `tests/.audit-keep.toml`
- Create: `tests/dev/test_audit_protect.py` (test) (suite `dev-setup`, which owns `tests/dev/`)

**Interfaces:**
- Consumes: nothing.
- Produces: `testaudit.REPO: Path`, `testaudit.DEV_DIR`, `testaudit.AUDIT_DIR = REPO / ".test-audit"`, `testaudit.BASELINE_DIR = AUDIT_DIR / "baseline"`, `testaudit.KEEP_FILE = REPO / "tests" / ".audit-keep.toml"`; importing `testaudit` puts `scripts/dev` on `sys.path` (so `import suites` works inside the package). `protect.PROTECTED_PREFIXES: tuple[str, ...]`, `protect.INVARIANT_MARKER = "invariant"`, `@dataclass(frozen=True) protect.KeepList(protected: dict[str, str], keep: dict[str, str], renamed: dict[str, str])`, `protect.load_keep(path: Path = KEEP_FILE) -> KeepList`, `protect.key_matches(nodeid: str, key: str) -> bool`, `protect.protection_reason(nodeid: str, markers: frozenset[str], keep: KeepList) -> str | None`, `protect.exclusion_reason(nodeid: str, markers: frozenset[str], keep: KeepList) -> str | None`. Keep file tables `[protected]`, `[keep]`, `[renamed]`.

- [ ] **Step 1: Write the failing tests**

Create `tests/dev/test_audit_protect.py`:

```python
"""v268 audit: protected tests and the keep list (spec section 1, "Protected tests").

A protected test is never a candidate in any bucket; a [keep] entry is a reviewed
candidate excluded from later reports. Both are decided here, in code."""
from __future__ import annotations

import configparser
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import testaudit  # noqa: E402
from testaudit import protect  # noqa: E402

NONE = frozenset()


def _keep(protected=None, keep=None, renamed=None):
    return protect.KeepList(protected or {}, keep or {}, renamed or {})


def test_package_paths_point_at_this_repo():
    assert testaudit.REPO == REPO
    assert testaudit.AUDIT_DIR == REPO / ".test-audit"
    assert testaudit.BASELINE_DIR == REPO / ".test-audit" / "baseline"
    assert testaudit.KEEP_FILE == REPO / "tests" / ".audit-keep.toml"
    assert str(REPO / "scripts" / "dev") in sys.path


@pytest.mark.parametrize("nodeid", [
    "tests/hooks/test_codex_mirror.py::test_x",
    "tests/dev/test_suites.py::test_y",
    "tests/backtesting/test_preregistration_ledger_file.py::test_every_record_points_at_a_file_in_the_repo",
], ids=["hooks", "dev", "closed-table-ledger-guard"])
def test_allowlisted_paths_are_protected(nodeid):
    assert protect.protection_reason(nodeid, NONE, _keep()).startswith("protected path ")


def test_the_invariant_marker_protects():
    reason = protect.protection_reason("tests/a/test_b.py::test_c", frozenset({"invariant", "slow"}), _keep())
    assert reason == "marker: invariant"


def test_protected_table_reason_wins_over_the_marker():
    keep = _keep(protected={"tests/a/test_b.py": "seed: pins the bootstrap draws"})
    reason = protect.protection_reason("tests/a/test_b.py::test_c", frozenset({"invariant"}), keep)
    assert reason == "protected: seed: pins the bootstrap draws"


@pytest.mark.parametrize("key, nodeid, hit", [
    ("tests/a/test_b.py::test_c", "tests/a/test_b.py::test_c", True),
    ("tests/a/test_b.py::test_c", "tests/a/test_b.py::test_c_more", False),
    ("tests/a/test_b.py::TestX", "tests/a/test_b.py::TestX::test_c", True),
    ("tests/a/test_b.py::TestX", "tests/a/test_b.py::TestXY::test_c", False),
    ("tests/a/test_b.py", "tests/a/test_b.py::TestX::test_c", True),
    ("tests/a/test_override_fidelity_", "tests/a/test_override_fidelity_arms.py::test_c", True),
    ("tests/a/", "tests/b/test_a.py::test_c", False),
], ids=["exact", "longer-name", "class", "longer-class", "file", "prefix", "other-dir"])
def test_key_matching(key, nodeid, hit):
    assert protect.key_matches(nodeid, key) is hit


def test_keep_entry_excludes_but_does_not_protect():
    keep = _keep(keep={"tests/a/test_b.py::test_c": "reviewed: asserts a distinct rounding edge"})
    assert protect.protection_reason("tests/a/test_b.py::test_c", NONE, keep) is None
    assert protect.exclusion_reason("tests/a/test_b.py::test_c", NONE, keep) == \
        "keep: reviewed: asserts a distinct rounding edge"


def test_exclusion_reason_reports_protection_first():
    keep = _keep(keep={"tests/dev/test_x.py::test_y": "reviewed"})
    assert protect.exclusion_reason("tests/dev/test_x.py::test_y", NONE, keep) == "protected path tests/dev/"


def test_an_ordinary_test_has_no_reason():
    assert protect.exclusion_reason("tests/a/test_b.py::test_c", frozenset({"slow"}), _keep()) is None


def test_load_keep_of_a_missing_file_is_empty(tmp_path):
    assert protect.load_keep(tmp_path / "absent.toml") == protect.KeepList()


def test_load_keep_reads_all_three_tables(tmp_path):
    path = tmp_path / "keep.toml"
    path.write_text(
        '[protected]\n"tests/a.py" = "parity: live and replay agree"\n'
        '[keep]\n"tests/b.py::test_x" = "reviewed: distinct edge"\n'
        '[renamed]\n"tests/c.py::test_old" = "tests/c.py::test_new"\n', encoding="utf-8")
    keep = protect.load_keep(path)
    assert keep.protected == {"tests/a.py": "parity: live and replay agree"}
    assert keep.keep == {"tests/b.py::test_x": "reviewed: distinct edge"}
    assert keep.renamed == {"tests/c.py::test_old": "tests/c.py::test_new"}


@pytest.mark.parametrize("body, message", [
    ('[keep]\n"tests/a.py" = ""\n', "needs a one-line reason"),
    ('[keep]\n"tests/a.py" = """two\nlines"""\n', "needs a one-line reason"),
    ('[keep]\n"tests/a.py" = 3\n', "needs a one-line reason"),
    ('[other]\n"tests/a.py" = "x"\n', "unknown table"),
    ('keep = "x"\n', "must be a table"),
], ids=["empty", "multi-line", "not-a-string", "unknown-table", "not-a-table"])
def test_load_keep_rejects_a_malformed_file(tmp_path, body, message):
    path = tmp_path / "keep.toml"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        protect.load_keep(path)


def test_the_repo_keep_file_parses():
    assert isinstance(protect.load_keep(), protect.KeepList)


def test_the_invariant_marker_is_registered():
    ini = configparser.ConfigParser()
    ini.read(REPO / "pytest.ini", encoding="utf-8")
    names = [line.split(":")[0].strip() for line in ini["pytest"]["markers"].splitlines() if line.strip()]
    assert "invariant" in names


def test_audit_state_is_gitignored():
    lines = (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".test-audit/" in lines


def test_pytest_cov_is_a_test_dependency():
    lines = (REPO / "requirements.txt").read_text(encoding="utf-8").splitlines()
    assert any(line.startswith("pytest-cov") for line in lines)
```

The `not-a-table` case writes `keep = "x"` at the top level: `keep` is a known table name, so it passes the unknown-table check and `_table` rejects the string value.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_protect.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'testaudit'`.

- [ ] **Step 3: Add the dependency, the ignore entry and the marker**

`requirements.txt`, directly after the `pytest-xdist>=3.8` line:

```text
# v268 test audit: per-test coverage (--cov-context=test) for scripts/dev/test_audit.py.
# Not used by testrun.py or CI's suite jobs; only the audit's collect/gate runs pass --cov.
pytest-cov>=6.0
```

Append to `.gitignore`:

```text

# v268 test audit working state (coverage data, analysis, report); the committed
# outputs are tests/.audit-keep.toml and docs/superpowers/results/2026-12-07-v268-protected-inventory.json
.test-audit/
```

`pytest.ini`, `markers =` block becomes:

```ini
markers =
    slow: heavy render/backtest test (~85% of suite runtime); excluded from the fast tier
    real_engine: exercises swingbot.core.db.engine.get_engine itself; opts out of the autouse test-database patch
    invariant: guards an invariant coverage cannot see (lookahead, parity, cache choice, PIT, seed, measured answer); never a v268 audit candidate
```

Install and confirm the plugin offers per-test contexts:

```bash
python -m pip install "pytest-cov>=6.0"
python -m pytest --help | grep -c -- "--cov-context"
```
Expected: the second command prints `1` (or more). If it prints `0`, stop and report `BLOCKED: pytest-cov has no --cov-context` — every later collect task depends on it.

- [ ] **Step 4: Create the package and the protect module**

`scripts/dev/testaudit/__init__.py`:

```python
"""v268 test audit: read-only analysis of the backend test tree.

Paths shared by every module. Nothing in this package edits a test; humans act
on its report in gated batches (spec docs/superpowers/specs/2026-12-07-v268-...).
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
DEV_DIR = REPO / "scripts" / "dev"
AUDIT_DIR = REPO / ".test-audit"
BASELINE_DIR = AUDIT_DIR / "baseline"
KEEP_FILE = REPO / "tests" / ".audit-keep.toml"

if str(DEV_DIR) not in sys.path:  # suites.py lives beside this package
    sys.path.insert(0, str(DEV_DIR))
```

`scripts/dev/testaudit/protect.py`:

```python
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
```

- [ ] **Step 5: Create the keep file**

`tests/.audit-keep.toml`:

```toml
# v268 test audit keep list (spec docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md).
# Read by scripts/dev/testaudit/protect.py and frontend/scripts/test-audit-lib.mjs
# (which parses only: [table] headers, "key" = "value" lines, # comments -- keep it that way).
#
# Keys: a node id "path::[Class::]name", a class id "path::Class", or a path prefix.
# Values: a one-line reason.
#
# [protected] -- never a candidate. Reasons start with a category word:
#   lookahead: / parity: / cache: / pit: / seed: / measured-empty:
# [keep]      -- reviewed candidates, excluded from every later report.
# [renamed]   -- inventoried node id -> its new node id (Done-when inventory check).
# tests/hooks/, tests/dev/ and the closed-table ledger guard are protected in code
# (protect.PROTECTED_PREFIXES) and need no entry here.

[protected]

[keep]

[renamed]
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_protect.py`
Expected: PASS, `0 failed`.

Also: `python scripts/dev/complexity_gate.py` exits 0 (every new function < 15), and `python -c "import sys; sys.path.insert(0, 'scripts/dev'); import suites; print(suites.problems())"` prints `[]` — `tests/dev/` already belongs to `dev-setup`.

- [ ] **Step 7: Commit**

```bash
git add requirements.txt .gitignore pytest.ini scripts/dev/testaudit/__init__.py scripts/dev/testaudit/protect.py tests/.audit-keep.toml tests/dev/test_audit_protect.py
git commit -m "test(audit): v268 foundations -- pytest-cov, invariant marker, testaudit protect + keep list (V268-1)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-2: AST records: shape hash, asserted outcomes, inputs, imports, markers

**Model:** sonnet — self-contained AST code against a precise contract; the normalisation rules are spelled out below.

**Files:**
- Create: `scripts/dev/testaudit/shapes.py`
- Create: `tests/dev/test_audit_shapes.py` (test)

**Interfaces:**
- Consumes: `testaudit.REPO` (V268-1); `suites.load(manifest) -> tuple[int, dict[str, dict]]` and `suites.test_files(path, repo) -> list[Path]` (existing, `scripts/dev/suites.py`).
- Produces: `@dataclass(frozen=True) shapes.TestRecord(nodeid: str, path: str, name: str, cls: str | None, lineno: int, shape: str, outcomes: frozenset[str], inputs: frozenset[str], imports: frozenset[str], markers: frozenset[str])` — `nodeid` = `path::[Class::[Inner::]]name` with no parametrize suffix, `path` repo-relative posix, `cls` the `::`-joined class chain or None, `imports` dotted `module.symbol` for repo modules only, `markers` the marker names from the function, its classes and module `pytestmark`. `shapes.shape_hash(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> str` (16 hex chars), `shapes.asserted_outcomes(fn) -> frozenset[str]`, `shapes.requested_inputs(fn) -> frozenset[str]`, `shapes.records_for_file(path: Path, repo: Path = REPO) -> list[TestRecord]`, `shapes.records_for_suite(suite: str, repo: Path = REPO) -> list[TestRecord]` (KeyError for an unknown suite), `shapes.REPO_ROOTS = ("swingbot", "scripts", "bot", "admin_ui")`.

Normalisation (spec section 1, *shape hash*): literals (including `-1` and f-strings) become one placeholder; locally bound names become `_v0`, `_v1`, … in first-binding order; the test's own name, docstring and decorators are dropped. **Kept as-is:** called function names, attribute names, argument (fixture) names, imported helper names — so tests of different functions never hash alike.

- [ ] **Step 1: Write the failing tests**

Create `tests/dev/test_audit_shapes.py`:

```python
"""v268 audit: per-test AST records (spec section 1, analyse: shape, outcomes, inputs, imports)."""
from __future__ import annotations

import ast
import sys
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

from testaudit import shapes  # noqa: E402


def _fn(src: str, name: str = "test_a"):
    tree = ast.parse(textwrap.dedent(src))
    return next(n for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name)


def _same(src_a: str, src_b: str) -> bool:
    return shapes.shape_hash(_fn(src_a)) == shapes.shape_hash(_fn(src_b))


def test_shape_ignores_literals_locals_test_names_and_docstrings():
    a = _fn('''
        def test_a(tmp_path):
            """First case."""
            result = compute(tmp_path, 3, "x")
            assert result == 9
        ''')
    b = _fn('''
        @pytest.mark.slow
        def test_other(tmp_path):
            value = compute(tmp_path, -4, f"y{tmp_path}")
            assert value == 16
        ''', "test_other")
    assert shapes.shape_hash(a) == shapes.shape_hash(b)
    assert len(shapes.shape_hash(a)) == 16


@pytest.mark.parametrize("src_a, src_b", [
    ("def test_a():\n    assert compute(1) == 2\n", "def test_a():\n    assert other(1) == 2\n"),
    ("def test_a(obj):\n    assert obj.alpha == 1\n", "def test_a(obj):\n    assert obj.beta == 1\n"),
    ("def test_a(tmp_path):\n    run(tmp_path)\n", "def test_a(monkeypatch):\n    run(monkeypatch)\n"),
    ("def test_a():\n    assert f(1) == 1\n", "def test_a():\n    assert f(1) != 1\n"),
], ids=["called-function", "attribute", "fixture", "operator"])
def test_shape_keeps_what_distinguishes_tests(src_a, src_b):
    assert not _same(src_a, src_b)


def test_shape_numbers_locals_by_first_binding():
    assert _same("def test_a():\n    x = f()\n    y = g(x)\n    assert y\n",
                 "def test_a():\n    p = f()\n    q = g(p)\n    assert q\n")
    assert not _same("def test_a():\n    x = f()\n    y = g(x)\n    assert y\n",
                     "def test_a():\n    x = f()\n    y = g(x)\n    assert x\n")


def test_asserted_outcomes_cover_assert_raises_and_mock_asserts():
    fn = _fn('''
        def test_a(mock):
            assert run(1) == pytest.approx(2.5)
            with pytest.raises(ValueError, match="bad"):
                run(-1)
            mock.assert_called_once_with(3)
            helper(4)
        ''')
    assert shapes.asserted_outcomes(fn) == frozenset({
        "run(1) == pytest.approx(2.5)",
        "raises:ValueError, match='bad'",
        "mock.assert_called_once_with(3)",
    })


def test_asserted_outcomes_keep_the_compared_values():
    one = shapes.asserted_outcomes(_fn("def test_a():\n    assert f(1) == 2\n"))
    two = shapes.asserted_outcomes(_fn("def test_a():\n    assert f(1) == 3\n"))
    assert one != two


def test_requested_inputs_are_arguments_and_usefixtures():
    fn = _fn('''
        class TestX:
            @pytest.mark.usefixtures("clean_db")
            def test_a(self, tmp_path, value):
                pass
        ''')
    assert shapes.requested_inputs(fn) == frozenset({"tmp_path", "value", "clean_db"})


SAMPLE = '''\
import os
import pytest
from swingbot.core.market import signals
from swingbot.core.scanning.engine import scan, run as run_scan
import swingbot.core.db.engine
from . import helpers

try:
    from swingbot.core.edge.old import gone
except ImportError:
    gone = None

pytestmark = [pytest.mark.slow, pytest.mark.invariant]


def helper():
    from swingbot.core.planning import inside_helper


def test_top(tmp_path):
    from swingbot.core.planning.plan import build
    pytest.importorskip("swingbot.core.edge.maybe")
    assert build(tmp_path) is not None


@pytest.mark.real_engine
class TestGroup:
    @pytest.mark.parametrize("v", [1, 2])
    def test_method(self, v):
        assert v

    class TestInner:
        async def test_deep(self):
            assert True


def not_a_test():
    pass
'''

MODULE_IMPORTS = {
    "swingbot.core.market.signals", "swingbot.core.scanning.engine.scan",
    "swingbot.core.scanning.engine.run", "swingbot.core.db.engine", "swingbot.core.edge.old.gone",
}


@pytest.fixture
def sample_repo(tmp_path):
    (tmp_path / "tests" / "pkg").mkdir(parents=True)
    (tmp_path / "tests" / "pkg" / "test_sample.py").write_text(SAMPLE, encoding="utf-8")
    (tmp_path / "tests" / "suites.toml").write_text(
        'max_tests = 10\n[suites.one]\ndescription = "x"\npaths = ["tests/pkg/"]\n', encoding="utf-8")
    return tmp_path


def test_records_for_file_walks_functions_classes_and_nested_classes(sample_repo):
    recs = shapes.records_for_file(sample_repo / "tests" / "pkg" / "test_sample.py", sample_repo)
    assert [r.nodeid for r in recs] == [
        "tests/pkg/test_sample.py::test_top",
        "tests/pkg/test_sample.py::TestGroup::test_method",
        "tests/pkg/test_sample.py::TestGroup::TestInner::test_deep",
    ]
    assert [r.cls for r in recs] == [None, "TestGroup", "TestGroup::TestInner"]
    assert {r.path for r in recs} == {"tests/pkg/test_sample.py"}
    assert recs[0].lineno == SAMPLE.splitlines().index("def test_top(tmp_path):") + 1


def test_records_carry_module_class_and_function_markers(sample_repo):
    top, method, deep = shapes.records_for_file(sample_repo / "tests" / "pkg" / "test_sample.py", sample_repo)
    assert top.markers == frozenset({"slow", "invariant"})
    assert method.markers == frozenset({"slow", "invariant", "real_engine", "parametrize"})
    assert deep.markers == frozenset({"slow", "invariant", "real_engine"})


def test_records_carry_repo_imports_only(sample_repo):
    top, method, _ = shapes.records_for_file(sample_repo / "tests" / "pkg" / "test_sample.py", sample_repo)
    assert method.imports == frozenset(MODULE_IMPORTS)
    assert top.imports == frozenset(MODULE_IMPORTS | {
        "swingbot.core.planning.plan.build", "swingbot.core.edge.maybe"})


def test_records_for_suite_reads_the_manifest(sample_repo):
    recs = shapes.records_for_suite("one", sample_repo)
    assert len(recs) == 3
    with pytest.raises(KeyError, match="unknown suite"):
        shapes.records_for_suite("nope", sample_repo)


def test_records_for_this_repo_find_this_test():
    recs = shapes.records_for_suite("dev-setup")
    ids = [r.nodeid for r in recs]
    assert "tests/dev/test_audit_shapes.py::test_records_for_this_repo_find_this_test" in ids
    assert len(ids) == len(set(ids))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_shapes.py`
Expected: FAIL — `ImportError: cannot import name 'shapes' from 'testaudit'`.

- [ ] **Step 3: Write the implementation**

Create `scripts/dev/testaudit/shapes.py`:

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_shapes.py`
Expected: PASS, `0 failed`. Then `python scripts/dev/complexity_gate.py` exits 0.

- [ ] **Step 5: Commit**

```bash
git add scripts/dev/testaudit/shapes.py tests/dev/test_audit_shapes.py
git commit -m "test(audit): v268 AST test records -- shape hash, outcomes, inputs, imports, markers (V268-2)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-3: Protected inventory and the CLI's `inventory` command

**Model:** sonnet — a thin module over V268-1/V268-2 plus an argparse CLI with one subcommand.

**Files:**
- Create: `scripts/dev/testaudit/inventory.py`
- Create: `scripts/dev/test_audit.py` (the CLI; later tasks add subcommands in ledger order V268-6 → V268-9 → V268-11 → V268-12)
- Create: `tests/dev/test_audit_inventory.py` (test)

**Interfaces:**
- Consumes: `testaudit.REPO`, `protect.KeepList`, `protect.load_keep`, `protect.protection_reason`, `protect.INVARIANT_MARKER` (V268-1); `shapes.TestRecord`, `shapes.records_for_suite` (V268-2); `suites.load` (existing).
- Produces: `inventory.INVENTORY_FILE = REPO / "docs/superpowers/results/2026-12-07-v268-protected-inventory.json"`; `inventory.all_records(repo: Path = REPO) -> list[TestRecord]` (every suite in `tests/suites.toml`); `inventory.protected_inventory(records: list[TestRecord], keep: KeepList) -> dict[str, str]` (node id → reason, sorted by id); `inventory.marker_count(records) -> int`; `inventory.missing(saved: dict[str, str], records, keep) -> list[str]` (saved ids absent now after following `keep.renamed`, sorted); `inventory.inventory_payload(records, keep, today: date | None = None) -> dict` (`{"generated": "<iso date>", "marker_count": int, "tests": {nodeid: reason}}`); `inventory.load_inventory(path: Path | None = None) -> dict[str, str]` (the `tests` map; FileNotFoundError when absent); `inventory.write_inventory(payload: dict, path: Path | None = None) -> Path`. `test_audit.build_parser() -> argparse.ArgumentParser` (subparsers `dest="command"`, required; each subcommand registered by an `_add_<name>(sub)` helper that sets `func`); `test_audit.main(argv: list[str] | None = None) -> int`. Subcommand `inventory [--write] [--check]`: prints `protected tests: N, invariant marker: M`; `--check` compares the saved file first and exits 1 on a missing id (printing `MISSING <id>`) or when no file exists; `--write` then rewrites the file.

`load_inventory`/`write_inventory` default `path=None` and read the module global `INVENTORY_FILE` at call time, so a test can point them at `tmp_path` with `monkeypatch.setattr(inventory, "INVENTORY_FILE", ...)`. The CLI calls everything through module attributes (`inventory.all_records()`, `protect.load_keep()`) for the same reason.

- [ ] **Step 1: Write the failing tests**

Create `tests/dev/test_audit_inventory.py`:

```python
"""v268 audit: the protected-test inventory and the CLI's inventory command
(spec section 1 "Protected tests" and Done when: an empty report must never
mean a protected test was deleted)."""
from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "dev" / "test_audit.py"
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import test_audit  # noqa: E402
from testaudit import inventory, protect, shapes  # noqa: E402


def _rec(nodeid: str, markers=()) -> shapes.TestRecord:
    return shapes.TestRecord(
        nodeid=nodeid, path=nodeid.split("::")[0], name=nodeid.rsplit("::", 1)[-1], cls=None,
        lineno=1, shape="0" * 16, outcomes=frozenset(), inputs=frozenset(), imports=frozenset(),
        markers=frozenset(markers))


RECORDS = [
    _rec("tests/dev/test_x.py::test_dev"),
    _rec("tests/a/test_b.py::test_marked", {"invariant"}),
    _rec("tests/a/test_b.py::test_plain"),
    _rec("tests/c/test_d.py::test_seeded"),
]
KEEP = protect.KeepList(protected={"tests/c/test_d.py": "seed: pins the draws"},
                        keep={"tests/a/test_b.py::test_plain": "reviewed"})
EXPECTED = {
    "tests/a/test_b.py::test_marked": "marker: invariant",
    "tests/c/test_d.py::test_seeded": "protected: seed: pins the draws",
    "tests/dev/test_x.py::test_dev": "protected path tests/dev/",
}


def test_inventory_file_path():
    assert inventory.INVENTORY_FILE == \
        REPO / "docs" / "superpowers" / "results" / "2026-12-07-v268-protected-inventory.json"


def test_protected_inventory_lists_protected_tests_only_sorted():
    found = inventory.protected_inventory(RECORDS, KEEP)
    assert found == EXPECTED
    assert list(found) == sorted(found)


def test_marker_count_counts_the_invariant_marker():
    assert inventory.marker_count(RECORDS) == 1


def test_missing_follows_renames():
    saved = {"tests/a/test_b.py::test_marked": "x", "tests/old.py::test_gone": "x",
             "tests/old.py::test_moved": "x"}
    keep = protect.KeepList(renamed={"tests/old.py::test_moved": "tests/c/test_d.py::test_seeded"})
    assert inventory.missing(saved, RECORDS, keep) == ["tests/old.py::test_gone"]


def test_payload_shape_and_round_trip(tmp_path):
    payload = inventory.inventory_payload(RECORDS, KEEP, today=dt.date(2026, 12, 7))
    assert payload == {"generated": "2026-12-07", "marker_count": 1, "tests": EXPECTED}
    path = inventory.write_inventory(payload, tmp_path / "sub" / "inv.json")
    assert inventory.load_inventory(path) == EXPECTED


@pytest.fixture
def fake_tree(monkeypatch, tmp_path):
    monkeypatch.setattr(inventory, "all_records", lambda repo=None: list(RECORDS))
    monkeypatch.setattr(protect, "load_keep", lambda path=None: KEEP)
    monkeypatch.setattr(inventory, "INVENTORY_FILE", tmp_path / "inv.json")
    return tmp_path / "inv.json"


def test_cli_inventory_prints_counts_and_writes_nothing(fake_tree, capsys):
    assert test_audit.main(["inventory"]) == 0
    assert "protected tests: 3, invariant marker: 1" in capsys.readouterr().out
    assert not fake_tree.exists()


def test_cli_inventory_write_then_check_passes(fake_tree):
    assert test_audit.main(["inventory", "--write"]) == 0
    assert json.loads(fake_tree.read_text(encoding="utf-8"))["tests"] == EXPECTED
    assert test_audit.main(["inventory", "--check"]) == 0


def test_cli_check_fails_when_a_protected_test_is_gone(fake_tree, monkeypatch, capsys):
    test_audit.main(["inventory", "--write"])
    monkeypatch.setattr(inventory, "all_records", lambda repo=None: RECORDS[1:])
    assert test_audit.main(["inventory", "--check", "--write"]) == 1
    assert "MISSING tests/dev/test_x.py::test_dev" in capsys.readouterr().out
    assert "tests/dev/test_x.py::test_dev" in json.loads(fake_tree.read_text(encoding="utf-8"))["tests"]


def test_cli_check_without_a_saved_inventory_fails(fake_tree, capsys):
    assert test_audit.main(["inventory", "--check"]) == 1
    assert "no inventory at" in capsys.readouterr().out


def test_cli_requires_a_subcommand():
    with pytest.raises(SystemExit) as exc:
        test_audit.main([])
    assert exc.value.code == 2


def test_cli_runs_as_a_script():
    proc = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True,
                          cwd=REPO, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert b"inventory" in proc.stdout
```

The `--check --write` case pins the order: a failing check returns before anything is written, so a lost protected test can never be "fixed" by rewriting the inventory in the same call.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'test_audit'`.

- [ ] **Step 3: Write the inventory module**

Create `scripts/dev/testaudit/inventory.py`:

```python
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
```

- [ ] **Step 4: Write the CLI**

Create `scripts/dev/test_audit.py`:

```python
#!/usr/bin/env python
"""v268 test audit CLI -- read-only: it never edits a test.

Subcommands arrive task by task: inventory (V268-3); collect, skips (V268-6);
analyse, report (V268-9); gate, coverage-diff (V268-11); mutate (V268-12).
Each is registered by an ``_add_<name>(sub)`` helper called from build_parser().
Spec: docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from testaudit import inventory, protect  # noqa: E402


def _check_inventory(records, keep) -> int:
    try:
        saved = inventory.load_inventory()
    except FileNotFoundError:
        print(f"no inventory at {inventory.INVENTORY_FILE}; run `inventory --write` first")
        return 1
    gone = inventory.missing(saved, records, keep)
    for nodeid in gone:
        print(f"MISSING {nodeid}")
    print(f"inventory check: {len(saved) - len(gone)}/{len(saved)} protected tests present")
    return 1 if gone else 0


def _cmd_inventory(args: argparse.Namespace) -> int:
    records = inventory.all_records()
    keep = protect.load_keep()
    payload = inventory.inventory_payload(records, keep)
    print(f"protected tests: {len(payload['tests'])}, invariant marker: {payload['marker_count']}")
    if args.check and _check_inventory(records, keep):
        return 1
    if args.write:
        print(f"wrote {inventory.write_inventory(payload)}")
    return 0


def _add_inventory(sub) -> None:
    p = sub.add_parser("inventory", help="list protected tests (path allowlist, marker, [protected])")
    p.add_argument("--write", action="store_true", help="write the committed inventory JSON")
    p.add_argument("--check", action="store_true",
                   help="exit 1 when an inventoried test is gone (renames followed); runs before --write")
    p.set_defaults(func=_cmd_inventory)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="test_audit.py", description="v268 test audit (read-only)")
    sub = parser.add_subparsers(dest="command", required=True)
    _add_inventory(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py`
Expected: PASS, `0 failed`.

Then a real-tree smoke run (parses every test file once, no pytest run):

Run: `python scripts/dev/test_audit.py inventory` (about a minute: ~16.7k records)
Expected: exit 0 and one line `protected tests: N, invariant marker: 0`, where N is at least the `dev-setup` suite's function count (all of `tests/hooks/` and `tests/dev/` are protected in code). A `SyntaxError` or `UnicodeDecodeError` here names a test file `shapes` cannot read — report it, do not skip the file.

`python scripts/dev/complexity_gate.py` exits 0.

- [ ] **Step 6: Commit**

```bash
git add scripts/dev/testaudit/inventory.py scripts/dev/test_audit.py tests/dev/test_audit_inventory.py
git commit -m "test(audit): v268 protected inventory and the test_audit.py CLI (V268-3)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-4: Seed the protected list and tag invariant tests in place

**Model:** opus — membership is a judgement per test (does it guard lookahead, parity, cache choice, PIT, a seed or a measured answer?); a wrong "no" exposes an invariant to deletion.

**Files:**
- Modify: `tests/.audit-keep.toml` (`[protected]` seed, one entry per guard, category-prefixed reason)
- Modify: the test files carrying those guards — add `@pytest.mark.invariant` (single tests) or `pytestmark` (whole files); no other line of a test changes
- Create: `docs/superpowers/results/2026-12-07-v268-protected-inventory.json` (written by the CLI)
- Modify: `tests/dev/test_audit_inventory.py` (append the committed-inventory guards below)

**Interfaces:**
- Consumes: `protect.load_keep`, `protect.PROTECTED_PREFIXES`, `shapes.records_for_file`, `inventory.INVENTORY_FILE`, `inventory.missing`, CLI `inventory --write` (V268-1..V268-3).
- Produces: the committed inventory file `{"generated": "<date>", "marker_count": int, "tests": {nodeid: reason}}`, read by V268-13 (refresh) and V268-50 (`inventory --check`); the `[protected]` seed every later report excludes.

Rules (index `## Handoff` item 4): protected tests are never candidates; **when unsure, protect**. `tests/hooks/`, `tests/dev/` and `tests/backtesting/test_preregistration_ledger_file.py` are already protected in code — skip them here. Each guard gets **both** the marker (protection travels with the test if its file moves) **and** a `[protected]` entry (the reason the inventory records). Reason prefixes: `lookahead:`, `parity:`, `cache:`, `pit:`, `seed:`, `measured-empty:`.

What counts, per category (spec section 1):

| Category | Protect a test that … | Not this |
|---|---|---|
| `lookahead` | asserts a value at bar k is unchanged when bars after k are removed/appended, or that a feature/signal/level never reads a bar after its timestamp | text truncation in embeds/components, truncated logs or files |
| `parity` | asserts live, replay and backtest paths agree (scan-replay gate, entry-signal single source, `test_override_fidelity_*`, exit/sizing/headroom/runner parity) | UI progress or snapshot parity unrelated to trading decisions — read and decide |
| `cache` | pins which OHLCV cache a path reads (`backtest_cache` vs `data_store`, `docs/claude/known-traps.md` § Two OHLCV caches) | tests that only seed a cache as a fixture |
| `pit` | pins training-data-store point-in-time cuts, freeze or reproducibility | ordinary store CRUD |
| `seed` | pins `WEEK_BOOTSTRAP_SEED` draws or another seed's exact output | tests that merely pass a seed |
| `measured-empty` | pins an empty table / default-off flag that is a measured answer (`known-traps.md` § Measured-empty tables, e.g. `REGIME_ALLOW`) | — |

- [ ] **Step 1: Write the failing tests**

Append to `tests/dev/test_audit_inventory.py`:

```python
CATEGORIES = ("lookahead:", "parity:", "cache:", "pit:", "seed:", "measured-empty:")


def _committed() -> dict:
    return json.loads(inventory.INVENTORY_FILE.read_text(encoding="utf-8"))


def _key_exists(key: str) -> bool:
    path = key.split("::")[0]
    return (REPO / path).is_file() or any(REPO.glob(path + "*.py"))


def test_committed_inventory_has_the_payload_shape():
    data = _committed()
    assert set(data) == {"generated", "marker_count", "tests"}
    assert data["marker_count"] > 0
    assert all(isinstance(v, str) and v for v in data["tests"].values())
    assert "tests/backtesting/test_week_bootstrap_pin.py::test_the_paired_draws_are_pinned_bit_for_bit" \
        in data["tests"]


def test_every_inventoried_guard_still_exists():
    """Done when: a protected test is never deleted, only renamed through [renamed].
    tests/hooks/ and tests/dev/ are skipped here (protected in code; parsing them all is slow)."""
    saved = {k: v for k, v in _committed()["tests"].items()
             if not k.startswith(protect.PROTECTED_PREFIXES)}
    keep = protect.load_keep()
    paths = sorted({nid.split("::")[0] for nid in [*saved, *keep.renamed.values()]})
    records = [r for p in paths if (REPO / p).is_file() for r in shapes.records_for_file(REPO / p)]
    assert inventory.missing(saved, records, keep) == []


def test_every_protected_reason_names_a_category():
    reasons = list(protect.load_keep().protected.values())
    assert reasons
    assert [r for r in reasons if not r.startswith(CATEGORIES)] == []


def test_the_protected_seed_covers_every_category():
    reasons = list(protect.load_keep().protected.values())
    assert [c for c in CATEGORIES if not any(r.startswith(c) for r in reasons)] == []


def test_every_protected_key_names_an_existing_file():
    assert [k for k in protect.load_keep().protected if not _key_exists(k)] == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py`
Expected: FAIL — `FileNotFoundError` for the inventory JSON and `assert reasons` (empty `[protected]`).

- [ ] **Step 3: Gather the candidates**

Write each list to the session scratchpad (not the repo); read every test it names before deciding.

```bash
S="<scratchpad>/v268-seed"; mkdir -p "$S"
# lookahead / truncation (~70 test names, ~127 files mention it)
git grep -nE "def test_\w*(lookahead|look_ahead|truncat|later_bars|future_bar|no_future|unchanged_when)" -- 'tests/**/test_*.py' 'tests/test_*.py' > "$S/lookahead-names.txt"
git grep -lE "later bars|future bar|lookahead|look-ahead|truncat" -- 'tests/**/test_*.py' 'tests/test_*.py' > "$S/lookahead-files.txt"
# parity: files named *parity*, scan-replay gate, entry-signal single source, override fidelity
git ls-files 'tests/**/test_*parity*.py' 'tests/**/test_override_fidelity_*.py' > "$S/parity-files.txt"
git grep -nE "scan_replay|replay_gate|single source|same (function|code path) as" -- 'tests/**/test_*.py' > "$S/parity-grep.txt"
# cache choice: files naming both caches
git grep -l "backtest_cache" -- 'tests/**/test_*.py' | sort > "$S/bc.txt"
git grep -l "data_store" -- 'tests/**/test_*.py' | sort > "$S/ds.txt"
comm -12 "$S/bc.txt" "$S/ds.txt" > "$S/cache-files.txt"
# training-data PIT and seeds
git ls-files 'tests/history_store/test_training_data*.py' > "$S/pit-files.txt"
git grep -l "WEEK_BOOTSTRAP_SEED" -- 'tests/**/test_*.py' > "$S/seed-files.txt"
# measured-empty tables: the doc's list, then the tests naming each entry
python scripts/dev/doc_section.py docs/claude/known-traps.md "Measured-empty tables" > "$S/measured-empty-doc.txt"
git grep -nE "REGIME_ALLOW|REGIME_GATES_ENABLED" -- 'tests/**/test_*.py' > "$S/measured-empty-grep.txt"
wc -l "$S"/*.txt
```

Drop any line under `tests/hooks/` or `tests/dev/`. Starting points already confirmed to exist (read them; protect unless the reading says otherwise):

- `parity:` — `tests/backtesting/test_exit_parity.py`, `tests/backtesting/test_headroom_parity.py`, `tests/backtesting/test_pullback_dryup_parity.py`, `tests/backtesting/test_runner_structure_parity.py`, `tests/backtesting/test_sizing_parity.py`, `tests/backtesting/instrument/test_constructor_parity.py`, `tests/marketdata/test_spot_scaling_parity.py`, the five `tests/analytics/test_override_fidelity_*.py` (key `tests/analytics/test_override_fidelity_` as a path prefix), and the scan-replay files `tests/scanning/test_gate_rejection_hooks.py`, `tests/scanning/test_shock_short_lane.py`, `tests/regime/test_regime_wiring.py`, `tests/backtesting/test_measure_short_universe.py` (per test: only the replay-gate tests).
- `pit:` — `tests/history_store/test_training_data_pit.py` (whole file); `tests/history_store/test_training_data.py` per test.
- `seed:` — `tests/backtesting/test_week_bootstrap_pin.py` (whole file), `tests/analytics/test_week_bootstrap_sums.py`, `tests/backtesting/test_instrument_stats_bootstrap.py`, then the rest of `seed-files.txt` per test.
- `measured-empty:` — `tests/edge/test_fill_regime_allow.py` and the `REGIME_ALLOW` assertions in `measured-empty-grep.txt`.

If a category ends with no test at all after reading, stop and report `BLOCKED: no <category> guard found` — do not invent an entry to satisfy the coverage test.

- [ ] **Step 4: Tag the tests**

Whole file (every test in it guards the invariant): add the module marker by hand after the imports — `pytestmark = pytest.mark.invariant`; if the file already has `pytestmark = X`, make it `pytestmark = [X, pytest.mark.invariant]`; if it is a list, append to it. Add `import pytest` if the file lacks it.

Single tests: list their node ids (`path::[Class::]name`, one per line) in `$S/tag-ids.txt` and run this one-off helper from the scratchpad (never committed); it inserts the decorator above the test's first decorator, keeping each file's line endings:

```python
"""v268 V268-4 one-off: add @pytest.mark.invariant above each listed test. Not committed.
Usage: python tag_invariant.py <ids file>   (run from the worktree root)"""
import ast
import sys
from collections import defaultdict
from pathlib import Path


def _target(tree: ast.Module, parts: list[str]) -> tuple[int, int, bool]:
    body = tree.body
    for name in parts[:-1]:
        body = next(n for n in body if isinstance(n, ast.ClassDef) and n.name == name).body
    fn = next(n for n in body
              if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == parts[-1])
    first = min([fn.lineno, *(d.lineno for d in fn.decorator_list)])
    done = any(ast.unparse(d) == "pytest.mark.invariant" for d in fn.decorator_list)
    return first, fn.col_offset, done


def _tag(path: str, items: list[list[str]]) -> None:
    with open(path, encoding="utf-8", newline="") as fh:
        src = fh.read()
    if "\nimport pytest" not in "\n" + src:
        print(f"SKIP {path}: add `import pytest` by hand, then re-run")
        return
    tree, lines = ast.parse(src), src.splitlines(keepends=True)
    eol = "\r\n" if lines and lines[0].endswith("\r\n") else "\n"
    for first, col, done in sorted((_target(tree, p) for p in items), reverse=True):
        if not done:
            lines.insert(first - 1, " " * col + "@pytest.mark.invariant" + eol)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write("".join(lines))
    print(f"tagged {len(items)} in {path}")


by_file: dict[str, list[list[str]]] = defaultdict(list)
for nodeid in Path(sys.argv[1]).read_text(encoding="utf-8").split():
    path, *parts = nodeid.split("::")
    by_file[path].append(parts)
for path, items in sorted(by_file.items()):
    _tag(path, items)
```

Then confirm only marker lines changed and every touched file still collects:

```bash
git diff -U0 -- tests | grep -E '^[+-][^+-]' | grep -vE 'pytest\.mark\.invariant|pytestmark|^\+import pytest$' ; echo "extra lines above: must be none"
git diff --name-only -- tests > "$S/touched.txt"
python -m pytest -o addopts= -p no:cacheprovider --collect-only -q $(cat "$S/touched.txt") | tail -3
python -m pytest --markers | grep -c "invariant:"
```
Expected: no extra diff lines; collection reports no error; the marker count line prints `1`. Then run each hand-edited (`pytestmark`) file: `python scripts/dev/testrun.py file <path>` — `0 failed`.

- [ ] **Step 5: Seed `[protected]`**

One entry per guard, the same tests you tagged: whole files by path, single tests by node id, the override-fidelity family by prefix. Example shape (reasons are one line, category first):

```toml
[protected]
"tests/analytics/test_override_fidelity_" = "parity: override replay reproduces the live bar-by-bar decisions"
"tests/backtesting/test_exit_parity.py" = "parity: backtest exit simulation equals the live plan manager"
"tests/history_store/test_training_data_pit.py" = "pit: training-data store point-in-time cut, freeze and worker reselection"
"tests/backtesting/test_week_bootstrap_pin.py" = "seed: WEEK_BOOTSTRAP_SEED draws pinned bit for bit"
"tests/edge/test_fill_regime_allow.py" = "measured-empty: REGIME_ALLOW is the v17 P2a measured answer, not a stub"
```

Write each reason from what the test actually asserts. Keep the comment header from V268-1.

- [ ] **Step 6: Write the inventory and run the tests**

```bash
python scripts/dev/test_audit.py inventory --write
python scripts/dev/test_audit.py inventory --check
python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py
python scripts/dev/testrun.py file tests/dev/test_audit_protect.py
```
Expected: `--write` prints `protected tests: N, invariant marker: M` with M equal to the number of tests you tagged (module `pytestmark` counts each test in the file); `--check` exits 0; both test files `0 failed`. Record N and M for the commit message (V268-13 copies them into the spec's `## Results`).

- [ ] **Step 7: Commit (two scoped commits)**

```bash
git add $(cat "$S/touched.txt")
git commit -m "test(audit): v268 tag invariant guards with @pytest.mark.invariant (V268-4)

Marker lines only: lookahead/truncation, live/replay parity, cache choice,
training-data PIT, seed and measured-empty guards. <M> tests.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git add tests/.audit-keep.toml docs/superpowers/results/2026-12-07-v268-protected-inventory.json tests/dev/test_audit_inventory.py
git commit -m "test(audit): v268 protected seed and committed inventory (V268-4)

[protected] seed with category reasons; inventory: <N> protected tests,
invariant marker <M>.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

