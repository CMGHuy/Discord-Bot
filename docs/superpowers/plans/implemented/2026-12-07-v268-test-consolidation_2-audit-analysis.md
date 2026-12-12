# v268 — Test consolidation, part 2: audit analysis (coverage footprints, suite collection, the six buckets, analysis and report)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-07-v268-test-consolidation-design.md](../specs/2026-12-07-v268-test-consolidation-design.md)
**Index:** [2026-12-07-v268-test-consolidation_0-index.md](2026-12-07-v268-test-consolidation_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Tasks V268-5..V268-9. V268-5 needs only V268-1 (pair with V268-2). V268-6 needs V268-2 and V268-3 (it edits the CLI after V268-3). V268-7 needs V268-2 and V268-5; V268-8 needs V268-7; V268-9 needs V268-6, V268-7 and V268-8 and edits the CLI after V268-6. All work runs in the worktree `.claude/worktrees/v268-test-consolidation`; every path and command below is relative to that worktree's root. Commits carry author and committer `caominhgiahuy@gmail.com`.

Python listings below separate top-level definitions with one blank line to keep this file compact; write them to disk with PEP 8's two.

Part 1 gives these modules (do not redefine them): `testaudit` (`REPO`, `AUDIT_DIR`, `BASELINE_DIR`, `KEEP_FILE`; importing it puts `scripts/dev` on `sys.path`, so `import suites` works), `testaudit.protect` (`KeepList`, `load_keep`, `exclusion_reason`), `testaudit.shapes` (`TestRecord`, `records_for_suite`), `testaudit.inventory`, and the CLI `scripts/dev/test_audit.py` with `build_parser()` calling one `_add_<name>(sub)` helper per subcommand.

Decisions this part fixes (beyond the index contracts):

- **Footprints are read with `sqlite3`, not `coverage.CoverageData`**: one pass over the coverage 7 tables (`file`, `context`, `arc`, `line_bits`) loads every context at once. Under `--cov-branch` only arcs are stored; a line is covered when it is an arc endpoint `> 0` (what `CoverageData.lines()` does in arc mode). Arcs keep their negative entry/exit ends. Coverage recorded with an empty context (imports, collection) belongs to no test but counts in `suite_union`.
- **`collect_env(ci=True)` points `TEST_DATABASE_URL` at an unreachable server** (`collect.CI_DB_URL`, port 9) and drops `DATABASE_URL`. Dropping the variable alone would not mimic CI here: `scripts/dev/swing_db.py::local_url` then reads `.env`'s credentials and the DB tests would still run.
- **`<suite>.tests.json`** is `{"suite": "<name>", "tests": [sorted node ids]}`, written from `shapes.records_for_suite` (static, Handoff). `collect.load_test_ids(path)` reads it.
- **Empty footprints are never `DUP`/`SUBSUMED`** (a skipped test or one reaching no measured file would match everything).
- **Candidate shape per bucket**: `nodeids` are the tests a batch removes or merges; `survivor` is the test that stays (`DUP`, `SUBSUMED`) or `None` (merge buckets). `removable` is `len(nodeids) - 1` for `PARAM`/`CONTRACT` (n tests become one) and `len(nodeids)` otherwise (`buckets.removable_count`).
- **`PARAM` vs `CONTRACT`**: a shape group spanning ≥ 3 owners (owner = file + class) is `CONTRACT`, otherwise `PARAM`, so no shape group is counted twice. A name group (same test name in ≥ 3 owners) is `CONTRACT` only when its members share a repo import, and is dropped when a shape group already holds all its tests.
- **`DUP` survivor** = the member whose file stem names the most covered modules (the natural home), ties by node id; **`SUBSUMED` survivor** = the broadest container.
- **`RETIRED-*` candidates group per file and reason**: one candidate per (test file, missing symbols / stamp).
- **Exclusions after bucketing**: protected and `[keep]` tests are dropped from each candidate's `nodeids`; a candidate left below its floor (2 for merge buckets, 1 otherwise) is dropped. A protected test may still be a survivor.
- **Extra helpers (no ledger contract, available to part 3)**: `Footprint.size()`, `collect.suite_file(suite, suffix)` (reads `collect.AUDIT_DIR` at call time, so tests can monkeypatch it), `collect.load_test_ids`, `collect.write_versions()`, `collect.CI_DB_URL`, `buckets.removable_count(bucket, n)`, `buckets.MERGE_BUCKETS`, and the CLI helper `_unknown_suites(names)`.

# Phase 0 — Audit tool analysis

### Task V268-5: Coverage footprints from the coverage SQLite file

**Model:** sonnet — one self-contained reader module over a documented schema; the tests pin every assumption.

**Files:**
- Create: `scripts/dev/testaudit/footprint.py`
- Test: `tests/dev/test_audit_footprint.py`

**Interfaces:**
- Consumes: `testaudit.REPO` (V268-1).
- Produces: `@dataclass(frozen=True) Footprint(lines: frozenset[tuple[str, int]], arcs: frozenset[tuple[str, int, int]])` with `union(other) -> Footprint`, `issubset(other) -> bool`, `is_empty() -> bool`, `size() -> int`; `EMPTY`; `context_nodeid(context: str) -> str | None`; `load_footprints(cov_file: Path, repo: Path = REPO) -> dict[str, Footprint]`; `suite_union(cov_file: Path, repo: Path = REPO) -> Footprint`; `union_of(cov_files: Iterable[Path], repo: Path = REPO) -> Footprint` (a missing file raises `FileNotFoundError`); `by_module(fp: Footprint) -> dict[str, Footprint]`. Paths in a footprint are repo-relative posix.

- [ ] **Step 1: Write the failing tests**

Create `tests/dev/test_audit_footprint.py`:

```python
"""v268 audit: per-test coverage footprints (spec section 1, analyse: footprint).

The schema assumption is pinned twice: by a hand-built SQLite file, and by a
file coverage.py itself writes (and, marked slow, by a real pytest-cov + xdist run)."""
from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

from testaudit import footprint  # noqa: E402
from testaudit.footprint import Footprint  # noqa: E402

SCHEMA = """
create table file (id integer primary key, path text);
create table context (id integer primary key, context text);
create table arc (file_id integer, context_id integer, fromno integer, tono integer);
create table line_bits (file_id integer, context_id integer, numbits blob);
"""


def _db(path: Path, files: dict[int, str], contexts: dict[int, str], arcs=(), bits=()) -> Path:
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    con.executemany("insert into file values (?, ?)", files.items())
    con.executemany("insert into context values (?, ?)", contexts.items())
    con.executemany("insert into arc values (?, ?, ?, ?)", arcs)
    con.executemany("insert into line_bits values (?, ?, ?)", bits)
    con.commit()
    con.close()
    return path


@pytest.mark.parametrize("context, expected", [
    ("tests/a/test_x.py::test_one|run", "tests/a/test_x.py::test_one"),
    ("tests/a/test_x.py::test_one|setup", "tests/a/test_x.py::test_one"),
    ("tests/a/test_x.py::TestK::test_two[case-1]|teardown", "tests/a/test_x.py::TestK::test_two"),
    ("tests/a/test_x.py::test_p[a|b]|run", "tests/a/test_x.py::test_p"),
    ("tests/a/test_x.py::test_plain", "tests/a/test_x.py::test_plain"),
    ("", None),
], ids=["run", "setup", "class-param-teardown", "pipe-in-param", "no-phase", "empty"])
def test_context_nodeid_merges_phases_and_parametrize_cases(context, expected):
    assert footprint.context_nodeid(context) == expected


def test_arcs_give_lines_and_merge_phases_params_and_drop_outside_files(tmp_path):
    src = tmp_path / "swingbot" / "m.py"
    files = {1: str(src), 2: str(tmp_path.parent / "elsewhere.py")}
    contexts = {1: "", 2: "tests/t.py::test_a|run", 3: "tests/t.py::test_a[2]|setup",
                4: "tests/t.py::test_b|run"}
    arcs = [(1, 1, -1, 1), (1, 2, 1, 2), (1, 3, 2, -1), (2, 2, 5, 6), (1, 4, 1, 3)]
    fps = footprint.load_footprints(_db(tmp_path / "c.db", files, contexts, arcs), repo=tmp_path)
    assert set(fps) == {"tests/t.py::test_a", "tests/t.py::test_b"}
    assert fps["tests/t.py::test_a"] == Footprint(
        lines=frozenset({("swingbot/m.py", 1), ("swingbot/m.py", 2)}),
        arcs=frozenset({("swingbot/m.py", 1, 2), ("swingbot/m.py", 2, -1)}))
    assert footprint.suite_union(tmp_path / "c.db", repo=tmp_path).arcs >= {("swingbot/m.py", -1, 1)}


def test_line_bits_are_decoded_when_the_data_has_no_arcs(tmp_path):
    files = {1: str(tmp_path / "scripts" / "s.py")}
    contexts = {1: "tests/t.py::test_a|run"}
    bits = [(1, 1, bytes([0b00000110, 0b00000001]))]  # lines 1, 2 and 8
    fps = footprint.load_footprints(_db(tmp_path / "c.db", files, contexts, bits=bits), repo=tmp_path)
    assert fps["tests/t.py::test_a"].lines == {("scripts/s.py", 1), ("scripts/s.py", 2), ("scripts/s.py", 8)}


def test_footprint_algebra_and_by_module():
    a = Footprint(frozenset({("x.py", 1)}), frozenset({("x.py", 1, 2)}))
    b = Footprint(frozenset({("y.py", 3)}), frozenset())
    both = a.union(b)
    assert a.issubset(both) and not both.issubset(a)
    assert footprint.EMPTY.is_empty() and not a.is_empty()
    assert both.size() == 3
    assert footprint.by_module(both) == {"x.py": a, "y.py": b}


def test_union_of_refuses_a_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        footprint.union_of([tmp_path / "absent.coverage"], repo=tmp_path)


def test_a_file_written_by_coverage_itself_is_read(tmp_path):
    coverage = pytest.importorskip("coverage")
    src = str(tmp_path / "swingbot" / "m.py")
    data = coverage.CoverageData(basename=str(tmp_path / "real.coverage"))
    data.set_context("tests/t.py::test_a|run")
    data.add_arcs({src: {(-1, 1), (1, 2), (2, -1)}})
    data.set_context("tests/t.py::test_b|run")
    data.add_arcs({src: {(-1, 1), (1, -1)}})
    data.write()
    fps = footprint.load_footprints(tmp_path / "real.coverage", repo=tmp_path)
    assert fps["tests/t.py::test_b"].issubset(fps["tests/t.py::test_a"]) is False
    assert ("swingbot/m.py", 2) in fps["tests/t.py::test_a"].lines
    assert footprint.union_of([tmp_path / "real.coverage"], repo=tmp_path).lines == {
        ("swingbot/m.py", 1), ("swingbot/m.py", 2)}


def _clean_env(cov: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("COV_CORE_", "PYTEST_XDIST_", "COVERAGE_")) and k != "PYTEST_ADDOPTS"}
    return {**env, "COVERAGE_FILE": str(cov)}


@pytest.mark.slow
def test_pytest_cov_under_xdist_records_one_context_per_test(tmp_path):
    pytest.importorskip("pytest_cov")
    pytest.importorskip("xdist")
    (tmp_path / "pytest.ini").write_text("[pytest]\npythonpath = .\n")
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("")
    (tmp_path / "pkg" / "m.py").write_text(
        "def sign(x):\n    if x < 0:\n        return -1\n    return 1\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_m.py").write_text(
        "import pytest\nfrom pkg.m import sign\n\n\ndef test_neg():\n    assert sign(-2) == -1\n\n\n"
        "@pytest.mark.parametrize('x', [1, 2])\ndef test_pos(x):\n    assert sign(x) == 1\n")
    cov = tmp_path / "out.coverage"
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-o", "addopts=", "-p", "no:cacheprovider", "-n", "2",
         "--cov=pkg", "--cov-branch", "--cov-context=test", "--cov-report=", "-q", "tests"],
        cwd=tmp_path, env=_clean_env(cov), capture_output=True, text=True, timeout=300)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    fps = footprint.load_footprints(cov, repo=tmp_path)
    assert set(fps) == {"tests/test_m.py::test_neg", "tests/test_m.py::test_pos"}
    assert ("pkg/m.py", 3) in fps["tests/test_m.py::test_neg"].lines
    assert ("pkg/m.py", 3) not in fps["tests/test_m.py::test_pos"].lines
    assert ("pkg/m.py", 4) in fps["tests/test_m.py::test_pos"].lines
    assert ("pkg/m.py", 1) in footprint.suite_union(cov, repo=tmp_path).lines  # import time, no test
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_footprint.py`
Expected: FAIL at collection, `ImportError: cannot import name 'footprint' from 'testaudit'`.

- [ ] **Step 3: Write the implementation**

Create `scripts/dev/testaudit/footprint.py`:

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_footprint.py`
Expected: PASS, `0 failed` (the slow test runs too: `file` does not filter markers; it needs `pytest-cov`, installed by V268-1's `pip install -r requirements.txt`). If the coverage-written test fails on the schema, stop and report the coverage version: the module's whole reading rests on it.

Then `python scripts/dev/complexity_gate.py` exits 0.

- [ ] **Step 5: Commit**

```bash
git add scripts/dev/testaudit/footprint.py tests/dev/test_audit_footprint.py
git commit -m "test(audit): v268 per-test coverage footprints from the coverage SQLite file (V268-5)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-6: Collect: per-suite coverage run, checkpoint, skips, tool versions

**Model:** sonnet — subprocess plumbing with a fixed command and a file checkpoint; the CI-env detail is spelled out below.

**Files:**
- Create: `scripts/dev/testaudit/collect.py`
- Modify: `scripts/dev/test_audit.py` (imports, `_unknown_suites`, `collect` and `skips` subcommands)
- Test: `tests/dev/test_audit_collect.py`

**Interfaces:**
- Consumes: `testaudit.AUDIT_DIR`, `BASELINE_DIR`, `REPO` (V268-1); `shapes.records_for_suite` (V268-2); `test_audit.build_parser` (V268-3); `suites.paths_for`, `suites.names`.
- Produces: `PERF_DESELECT`, `CI_DB_URL`; `@dataclass RunResult(rc, passed, skipped, failed, seconds)`; `collect_command(suite, junit, *, coverage=True) -> list[str]`; `collect_env(cov_file, *, ci=False, base=None) -> dict[str, str]`; `skipped_count(junit) -> int`; `run_suite(suite, cov_file, junit, *, ci=False) -> RunResult`; `collect_suite(suite, *, force=False) -> RunResult`; `record_skips(suite) -> dict[str, int]`; `tool_versions() -> dict[str, str]`; extras `suite_file(suite, suffix) -> Path`, `load_test_ids(path) -> list[str]`, `write_versions() -> Path`. State files: `.test-audit/<suite>.coverage`, `.tests.json`, `.done.json`, `.junit.xml` (+ `.junit.log`), `.ci.junit.xml`, `.skips.json`, `baseline/<suite>.coverage`, `baseline/<suite>.tests.json`, `versions.json`. CLI `collect <suite>... | --all [--force]`, `skips <suite>...`.

- [ ] **Step 1: Write the failing tests**

Create `tests/dev/test_audit_collect.py`:

```python
"""v268 audit: suite collection with checkpoint, skips and tool versions (spec section 1, collect)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import suites  # noqa: E402
import test_audit  # noqa: E402
from testaudit import collect, shapes  # noqa: E402

JUNIT = ('<?xml version="1.0"?><testsuites><testsuite name="pytest" tests="9" failures="1" '
         'errors="1" skipped="3"/></testsuites>')


@pytest.fixture
def audit_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "AUDIT_DIR", tmp_path / "audit")
    monkeypatch.setattr(collect, "BASELINE_DIR", tmp_path / "audit" / "baseline")
    monkeypatch.setattr(collect, "records_for_suite", lambda suite, repo=REPO: [
        shapes.TestRecord(f"tests/x/test_{suite}.py::test_a", "tests/x", "test_a", None, 1, "s",
                          frozenset(), frozenset(), frozenset(), frozenset())])
    return tmp_path / "audit"


@pytest.fixture
def fake_runs(monkeypatch):
    calls = []

    def fake(suite, cov_file, junit, *, ci=False):
        calls.append((suite, cov_file, ci))
        if cov_file is not None:
            cov_file.write_bytes(f"run{len(calls)}".encode())
        return collect.RunResult(0, 5, 2 + ci, 0, 1.5)
    monkeypatch.setattr(collect, "run_suite", fake)
    return calls


def test_collect_command_is_the_pinned_coverage_run():
    cmd = collect.collect_command("config", Path("j.xml"))
    for flag in ("--cov=swingbot", "--cov=scripts", "--cov-branch", "--cov-context=test",
                 "--cov-report=", "--dist", "worksteal", "no:cacheprovider", "addopts=", "--junitxml=j.xml"):
        assert flag in cmd
    assert cmd[cmd.index("-n") + 1] == "4"
    assert cmd[cmd.index("--deselect") + 1] == "tests/analytics/test_analytics_perf.py"
    assert cmd[-len(suites.paths_for("config")):] == suites.paths_for("config")
    assert not [a for a in collect.collect_command("config", Path("j.xml"), coverage=False) if "--cov" in a]


def test_collect_env_pins_the_seed_and_ci_mode_makes_the_db_unreachable():
    base = {"TEST_DATABASE_URL": "postgresql://local", "DATABASE_URL": "x", "COV_CORE_SOURCE": "s",
            "PYTEST_XDIST_WORKER": "gw0", "PYTEST_ADDOPTS": "-x", "PATH": "p"}
    local = collect.collect_env(Path("a.coverage"), base=base)
    assert local == {"TEST_DATABASE_URL": "postgresql://local", "DATABASE_URL": "x", "PATH": "p",
                     "PYTHONHASHSEED": "0", "COVERAGE_FILE": "a.coverage"}
    ci = collect.collect_env(None, ci=True, base=base)
    assert ci["TEST_DATABASE_URL"] == collect.CI_DB_URL and ":9/" in collect.CI_DB_URL
    assert "DATABASE_URL" not in ci and "COVERAGE_FILE" not in ci
    assert base["TEST_DATABASE_URL"] == "postgresql://local"  # caller's mapping untouched


@pytest.mark.parametrize("xml", [JUNIT, JUNIT.replace("<testsuites>", "").replace("</testsuites>", "")],
                         ids=["testsuites-root", "testsuite-root"])
def test_skipped_count_reads_junit(tmp_path, xml):
    (tmp_path / "j.xml").write_text(xml)
    assert collect.skipped_count(tmp_path / "j.xml") == 3


def test_collect_suite_checkpoints_and_never_overwrites_the_baseline(audit_dir, fake_runs):
    first = collect.collect_suite("config")
    assert first.rc == 0 and len(fake_runs) == 1
    assert json.loads((audit_dir / "config.tests.json").read_text()) == {
        "suite": "config", "tests": ["tests/x/test_config.py::test_a"]}
    assert collect.load_test_ids(audit_dir / "config.tests.json") == ["tests/x/test_config.py::test_a"]
    assert (audit_dir / "baseline" / "config.coverage").read_bytes() == b"run1"
    assert collect.collect_suite("config") == first and len(fake_runs) == 1  # checkpoint
    collect.collect_suite("config", force=True)
    assert (audit_dir / "config.coverage").read_bytes() == b"run2"
    assert (audit_dir / "baseline" / "config.coverage").read_bytes() == b"run1"


def test_a_failing_suite_leaves_no_checkpoint(audit_dir, monkeypatch):
    monkeypatch.setattr(collect, "run_suite", lambda *a, **k: collect.RunResult(1, 3, 0, 1, 2.0))
    assert collect.collect_suite("config").rc == 1
    assert not (audit_dir / "config.done.json").exists()
    assert not (audit_dir / "baseline").exists()


def test_record_skips_reuses_the_local_junit_and_runs_the_ci_env(audit_dir, fake_runs):
    audit_dir.mkdir(parents=True)
    (audit_dir / "config.junit.xml").write_text(JUNIT)
    assert collect.record_skips("config") == {"local": 3, "ci": 3}
    assert fake_runs == [("config", None, True)]
    assert json.loads((audit_dir / "config.skips.json").read_text()) == {"local": 3, "ci": 3}


def test_tool_versions_name_the_tools_and_the_command():
    found = collect.tool_versions()
    assert {"python", "pytest", "pytest-cov", "coverage", "pytest-xdist", "command"} <= set(found)
    assert "PYTHONHASHSEED=0" in found["command"] and "--cov-context=test" in found["command"]


def test_cli_registers_collect_and_skips_and_refuses_an_unknown_suite(capsys):
    args = test_audit.build_parser().parse_args(["collect", "--all", "--force"])
    assert args.all and args.force and args.suites == []
    assert test_audit.build_parser().parse_args(["skips", "config"]).suites == ["config"]
    assert test_audit.main(["collect", "no-such-suite"]) == 2
    assert "unknown suite(s): no-such-suite" in capsys.readouterr().out
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_collect.py`
Expected: FAIL at collection, `ImportError: cannot import name 'collect' from 'testaudit'`.

- [ ] **Step 3: Write the collect module**

Create `scripts/dev/testaudit/collect.py`:

```python
"""Per-suite collection (v268 spec section 1, collect).

Runs one suite under pytest-cov with per-test contexts. pytest-cov gives each
xdist worker its own data file and combines them into COVERAGE_FILE. A finished
suite writes <suite>.done.json and a restart skips it (long-run checkpoint
rule); the first coverage and test list of each suite are copied once into
baseline/ and never overwritten. Dispatched one suite at a time through the
test-runner agent; DB suites after /replicate-prod-db.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from importlib import metadata
from pathlib import Path

from testaudit import AUDIT_DIR, BASELINE_DIR, REPO
from testaudit.shapes import records_for_suite

import suites  # scripts/dev, put on sys.path by the testaudit package

PERF_DESELECT = ("tests/analytics/test_analytics_perf.py",)
WORKERS = "4"
COV_SOURCES = ("swingbot", "scripts")
# CI has no test database: without TEST_DATABASE_URL, scripts/dev/swing_db.py
# reads .env here, so CI mode points it at a closed port and the DB tests skip.
CI_DB_URL = "postgresql+psycopg://ci:ci@127.0.0.1:9/swingbot_test"
TOOLS = ("pytest", "pytest-cov", "coverage", "pytest-xdist")
_DROP_PREFIXES = ("COV_CORE_", "PYTEST_XDIST_")
_DROP_KEYS = ("PYTEST_ADDOPTS", "COVERAGE_FILE", "COVERAGE_PROCESS_START")


@dataclass
class RunResult:
    rc: int
    passed: int
    skipped: int
    failed: int
    seconds: float


def suite_file(suite: str, suffix: str) -> Path:
    return AUDIT_DIR / f"{suite}{suffix}"


def _base_command(junit: Path, coverage: bool) -> list[str]:
    cmd = [sys.executable, "-m", "pytest", "-o", "addopts=", "-p", "no:cacheprovider", "-q",
           "--tb=short", "-n", WORKERS, "--dist", "worksteal", f"--junitxml={junit}"]
    if coverage:
        cmd += [*(f"--cov={src}" for src in COV_SOURCES), "--cov-branch", "--cov-context=test",
                "--cov-report="]
    for path in PERF_DESELECT:
        cmd += ["--deselect", path]
    return cmd


def collect_command(suite: str, junit: Path, *, coverage: bool = True) -> list[str]:
    return _base_command(junit, coverage) + suites.paths_for(suite)


def collect_env(cov_file: Path | None, *, ci: bool = False,
                base: dict[str, str] | None = None) -> dict[str, str]:
    source = os.environ if base is None else base
    env = {k: v for k, v in source.items() if not k.startswith(_DROP_PREFIXES) and k not in _DROP_KEYS}
    env["PYTHONHASHSEED"] = "0"
    if cov_file is not None:
        env["COVERAGE_FILE"] = str(cov_file)
    if ci:
        env["TEST_DATABASE_URL"] = CI_DB_URL
        env.pop("DATABASE_URL", None)
    return env


def _totals(junit: Path) -> dict[str, int]:
    root = ET.parse(junit).getroot()
    nodes = [root] if root.tag == "testsuite" else root.findall("testsuite")
    return {key: sum(int(n.get(key, 0)) for n in nodes) for key in ("tests", "failures", "errors", "skipped")}


def skipped_count(junit: Path) -> int:
    return _totals(junit)["skipped"]


def run_suite(suite: str, cov_file: Path | None, junit: Path, *, ci: bool = False) -> RunResult:
    """One pytest run; output to <junit>.log, counts from the JUnit XML."""
    junit.parent.mkdir(parents=True, exist_ok=True)
    for stale in (junit, cov_file):
        if stale is not None and stale.exists():
            stale.unlink()
    start = time.monotonic()
    with junit.with_suffix(".log").open("w", encoding="utf-8") as log:
        rc = subprocess.run(collect_command(suite, junit, coverage=cov_file is not None), cwd=REPO,
                            env=collect_env(cov_file, ci=ci), stdout=log, stderr=subprocess.STDOUT).returncode
    seconds = round(time.monotonic() - start, 1)
    if not junit.is_file():
        return RunResult(rc, 0, 0, 0, seconds)
    t = _totals(junit)
    failed = t["failures"] + t["errors"]
    return RunResult(rc, t["tests"] - failed - t["skipped"], t["skipped"], failed, seconds)


def load_test_ids(path: Path) -> list[str]:
    return json.loads(path.read_text(encoding="utf-8"))["tests"]


def _write_test_ids(suite: str, path: Path) -> None:
    ids = sorted({rec.nodeid for rec in records_for_suite(suite, REPO)})
    path.write_text(json.dumps({"suite": suite, "tests": ids}, indent=1) + "\n", encoding="utf-8")


def _seed_baseline(suite: str) -> None:
    BASELINE_DIR.mkdir(parents=True, exist_ok=True)
    for suffix in (".coverage", ".tests.json"):
        target = BASELINE_DIR / f"{suite}{suffix}"
        if not target.exists():
            shutil.copy2(suite_file(suite, suffix), target)


def collect_suite(suite: str, *, force: bool = False) -> RunResult:
    done = suite_file(suite, ".done.json")
    if done.is_file() and not force:
        return RunResult(**json.loads(done.read_text(encoding="utf-8"))["result"])
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    cov = suite_file(suite, ".coverage")
    result = run_suite(suite, cov, suite_file(suite, ".junit.xml"))
    if result.rc != 0 or not cov.is_file():
        return result
    _write_test_ids(suite, suite_file(suite, ".tests.json"))
    _seed_baseline(suite)
    stamp = dt.datetime.now().isoformat(timespec="seconds")
    done.write_text(json.dumps({"suite": suite, "finished": stamp, "result": asdict(result)}, indent=1) + "\n",
                    encoding="utf-8")
    return result


def _checked(result: RunResult, what: str) -> RunResult:
    if result.rc != 0:
        raise RuntimeError(f"{what} run failed (rc {result.rc}); see its .junit.log under {AUDIT_DIR}")
    return result


def record_skips(suite: str) -> dict[str, int]:
    """Skipped counts locally (the collect run's JUnit when present) and in the CI env."""
    local_junit = suite_file(suite, ".junit.xml")
    if local_junit.is_file():
        local = skipped_count(local_junit)
    else:
        local = _checked(run_suite(suite, None, local_junit), "local").skipped
    ci = _checked(run_suite(suite, None, suite_file(suite, ".ci.junit.xml"), ci=True), "CI-env").skipped
    counts = {"local": local, "ci": ci}
    suite_file(suite, ".skips.json").write_text(json.dumps(counts) + "\n", encoding="utf-8")
    return counts


def tool_versions() -> dict[str, str]:
    found = {"python": sys.version.split()[0]}
    for name in TOOLS:
        try:
            found[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            found[name] = "missing"
    cmd = ["python", *_base_command(Path(".test-audit/<suite>.junit.xml"), True)[1:], "<suite paths>"]
    found["command"] = "PYTHONHASHSEED=0 COVERAGE_FILE=.test-audit/<suite>.coverage " + " ".join(cmd)
    return found


def write_versions() -> Path:
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    path = AUDIT_DIR / "versions.json"
    path.write_text(json.dumps(tool_versions(), indent=1) + "\n", encoding="utf-8")
    return path
```

- [ ] **Step 4: Add the `collect` and `skips` subcommands**

In `scripts/dev/test_audit.py`, replace the import line `from testaudit import inventory, protect  # noqa: E402` with:

```python
from testaudit import collect, inventory, protect  # noqa: E402

import suites  # noqa: E402  (scripts/dev, on sys.path above)
```

Add these functions above `build_parser()`:

```python
def _unknown_suites(names: list[str]) -> list[str]:
    """Names not in tests/suites.toml; printed, so callers just return 2."""
    unknown = sorted(set(names) - set(suites.names()))
    if unknown:
        print(f"unknown suite(s): {', '.join(unknown)}; known: {', '.join(suites.names())}")
    return unknown


def _cmd_collect(args: argparse.Namespace) -> int:
    names = suites.names() if args.all else args.suites
    if not names:
        print("collect: name one or more suites, or pass --all")
        return 2
    if _unknown_suites(names):
        return 2
    print(f"versions: {collect.write_versions()}")
    failed = 0
    for name in names:
        r = collect.collect_suite(name, force=args.force)
        print(f"{name}: rc={r.rc} passed={r.passed} skipped={r.skipped} failed={r.failed} {r.seconds}s")
        failed += r.rc != 0
    return 1 if failed else 0


def _add_collect(sub) -> None:
    p = sub.add_parser("collect", help="per-test coverage of one or more suites (checkpointed)")
    p.add_argument("suites", nargs="*", help="suite names from tests/suites.toml")
    p.add_argument("--all", action="store_true", help="every suite, in manifest order")
    p.add_argument("--force", action="store_true", help="re-run a suite that has a .done.json")
    p.set_defaults(func=_cmd_collect)


def _cmd_skips(args: argparse.Namespace) -> int:
    if _unknown_suites(args.suites):
        return 2
    for name in args.suites:
        counts = collect.record_skips(name)
        print(f"{name}: skipped local={counts['local']} ci={counts['ci']}")
    return 0


def _add_skips(sub) -> None:
    p = sub.add_parser("skips", help="skipped counts locally and in the CI-equivalent env")
    p.add_argument("suites", nargs="+", help="suite names from tests/suites.toml")
    p.set_defaults(func=_cmd_skips)
```

In `build_parser()`, after `_add_inventory(sub)`, add:

```python
    _add_collect(sub)
    _add_skips(sub)
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_collect.py`
Expected: PASS, `0 failed`. Then `python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py` (the CLI file changed) is `0 failed`, and `python scripts/dev/complexity_gate.py` exits 0.

No real `collect` run here: V268-13 runs it suite by suite through `test-runner`.

- [ ] **Step 6: Commit**

```bash
git add scripts/dev/testaudit/collect.py scripts/dev/test_audit.py tests/dev/test_audit_collect.py
git commit -m "test(audit): v268 per-suite collection with checkpoint, skips and tool versions (V268-6)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-7: Buckets DUP, SUBSUMED, PARAM, CONTRACT

**Model:** sonnet — pure functions over in-memory records with every rule stated; tests build the inputs by hand.

**Files:**
- Create: `scripts/dev/testaudit/buckets.py`
- Test: `tests/dev/test_audit_buckets.py`

**Interfaces:**
- Consumes: `shapes.TestRecord` (V268-2); `footprint.Footprint` (V268-5).
- Produces: `BUCKET_ORDER`, `MERGE_BUCKETS = ("PARAM", "CONTRACT")`, `CONTRACT_MIN_OWNERS = 3`; `@dataclass(frozen=True) Candidate(bucket, suite, nodeids: tuple[str, ...], survivor: str | None, removable: int, detail: str)` with `to_dict()` / `Candidate.from_dict(d)`; `removable_count(bucket, n) -> int`; `find_dup(records, footprints, suite)`, `find_subsumed(records, footprints, suite)`, `find_param(records, suite)`, `find_contract(records, suite)`, each `-> list[Candidate]` sorted by removable (desc), then first node id.

- [ ] **Step 1: Write the failing tests**

Create `tests/dev/test_audit_buckets.py`:

```python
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_buckets.py`
Expected: FAIL at collection, `ImportError: cannot import name 'buckets' from 'testaudit'`.

- [ ] **Step 3: Write the implementation**

Create `scripts/dev/testaudit/buckets.py`:

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_buckets.py`
Expected: PASS, `0 failed`. Then `python scripts/dev/complexity_gate.py` exits 0.

- [ ] **Step 5: Commit**

```bash
git add scripts/dev/testaudit/buckets.py tests/dev/test_audit_buckets.py
git commit -m "test(audit): v268 buckets DUP, SUBSUMED, PARAM, CONTRACT (V268-7)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-8: Buckets RETIRED-DEAD and RETIRED-WITNESS

**Model:** sonnet — static AST lookups and filename matching with the matching rule fixed in the Handoff.

**Files:**
- Create: `scripts/dev/testaudit/retired.py`
- Test: `tests/dev/test_audit_retired.py`

**Interfaces:**
- Consumes: `buckets.Candidate` (V268-7); `shapes.TestRecord.imports` (dotted `module.symbol`, repo roots `swingbot`, `scripts`, `bot`, `admin_ui`; V268-2); the closed-table rule of `tests/backtesting/test_preregistration_ledger_file.py::_closed_table_tags` (heading `### Closed pre-registrations — do not re-run these`, tags `\((v\d+)` on the table lines below it).
- Produces: `symbol_exists(dotted, repo=REPO) -> bool`; `find_dead(records, suite, repo=REPO) -> list[Candidate]`; `witness_stamps(repo=REPO) -> dict[str, str]` (token → source; missing folder or file gives no tokens); `find_witness(records, suite, stamps) -> list[Candidate]`. One candidate per (test file, reason).

- [ ] **Step 1: Write the failing tests**

Create `tests/dev/test_audit_retired.py`:

```python
"""v268 audit: RETIRED-DEAD (imports a repo symbol that no longer exists) and
RETIRED-WITNESS (version stamp or slug of a no-lift plan or closed pre-registration)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

from testaudit import retired  # noqa: E402
from testaudit.shapes import TestRecord  # noqa: E402


def _rec(nodeid, imports=()):
    path, *rest = nodeid.split("::")
    return TestRecord(nodeid, path, rest[-1], None, 1, "s", frozenset(), frozenset(),
                      frozenset(imports), frozenset())


@pytest.fixture
def repo(tmp_path):
    pkg = tmp_path / "swingbot" / "core"
    pkg.mkdir(parents=True)
    (tmp_path / "swingbot" / "__init__.py").write_text("")
    (pkg / "__init__.py").write_text("from swingbot.core.sizing import size_for\n")
    (pkg / "sizing.py").write_text(
        "import os\nLIMIT = 2\ntry:\n    from fast import speed\nexcept ImportError:\n    speed = None\n"
        "if os.name:\n    def cap(x):\n        inner = 1\n        return x\nclass Plan:\n    field = 1\n"
        "def size_for(x):\n    return x\n")
    (pkg / "lazy.py").write_text("def __getattr__(name):\n    return name\n")
    (tmp_path / "scripts" / "dev").mkdir(parents=True)  # namespace package, no __init__
    (tmp_path / "scripts" / "dev" / "tool.py").write_text("def run():\n    pass\n")
    (tmp_path / "bot.py").write_text("def main():\n    pass\n")
    return tmp_path


@pytest.mark.parametrize("dotted, expected", [
    ("swingbot", True), ("swingbot.core.sizing", True), ("swingbot.core.sizing.LIMIT", True),
    ("swingbot.core.sizing.cap", True), ("swingbot.core.sizing.Plan", True),
    ("swingbot.core.sizing.speed", True), ("swingbot.core.size_for", True),
    ("swingbot.core.lazy.anything", True), ("scripts.dev.tool.run", True), ("bot.main", True),
    ("swingbot.core.sizing.inner", False), ("swingbot.core.sizing.field", False),
    ("swingbot.core.gone", False), ("swingbot.core.sizing.removed", False),
    ("scripts.dev.nothing", False), ("admin_ui.app", False),
], ids=lambda v: str(v))
def test_symbol_exists_reads_module_level_names_without_importing(repo, dotted, expected):
    assert retired.symbol_exists(dotted, repo) is expected


def test_find_dead_groups_per_file_and_names_the_missing_symbols(repo):
    recs = [_rec("tests/a/test_s.py::test_1", ("swingbot.core.sizing.LIMIT", "swingbot.core.gone.f")),
            _rec("tests/a/test_s.py::test_2", ("swingbot.core.gone.f",)),
            _rec("tests/a/test_t.py::test_3", ("swingbot.core.sizing.cap",))]
    [cand] = retired.find_dead(recs, "planning", repo)
    assert cand.bucket == "RETIRED-DEAD" and cand.removable == 2 and cand.survivor is None
    assert cand.nodeids == ("tests/a/test_s.py::test_1", "tests/a/test_s.py::test_2")
    assert cand.detail == "missing: swingbot.core.gone.f"


def _docs(root: Path) -> None:
    nolift = root / "docs" / "superpowers" / "plans" / "no-lift"
    nolift.mkdir(parents=True)
    for name in ("2026-08-16-v36-level-touch-strength.md", "2026-09-21-v98-downside-coverage_0-index.md",
                 "2026-09-21-v98-downside-coverage_2-wiring-and-verification.md", "2026-10-10-v156-ui.md"):
        (nolift / name).write_text("x")
    claude = root / "docs" / "claude"
    claude.mkdir(parents=True)
    (claude / "backtest-methodology.md").write_text(
        "intro\n### Closed pre-registrations — do not re-run these\n\n| Idea | Verdict |\n|---|---|\n"
        "| RSI gate (v84, 2026-09) | NO-LIFT |\n| Fib (v101 rescue) | NO-LIFT |\n\nAfter the table (v999).\n")


def test_witness_stamps_read_no_lift_plans_and_the_closed_table(tmp_path):
    _docs(tmp_path)
    stamps = retired.witness_stamps(tmp_path)
    assert stamps["v36"] == stamps["level_touch_strength"] == "no-lift 2026-08-16-v36-level-touch-strength.md"
    assert stamps["downside_coverage"].startswith("no-lift 2026-09-21-v98-downside-coverage")
    assert stamps["v84"] == stamps["v101"] == "closed pre-registration table"
    assert "ui" not in stamps and "v999" not in stamps  # short slug; line after the table
    assert retired.witness_stamps(tmp_path / "empty") == {}


def test_find_witness_matches_stamps_in_file_stems_and_test_names(tmp_path):
    _docs(tmp_path)
    stamps = retired.witness_stamps(tmp_path)
    recs = [_rec("tests/b/test_v36_touch.py::test_1"), _rec("tests/b/test_v36_touch.py::test_2"),
            _rec("tests/b/test_misc.py::test_v84_gate_blocks"), _rec("tests/b/test_misc.py::test_v840_unrelated"),
            _rec("tests/b/test_downside_coverage_arms.py::test_3"), _rec("tests/b/test_rev2.py::test_4")]
    found = {(c.nodeids, c.detail) for c in retired.find_witness(recs, "backtesting-arms", stamps)}
    assert found == {
        (("tests/b/test_v36_touch.py::test_1", "tests/b/test_v36_touch.py::test_2"),
         "v36 -> no-lift 2026-08-16-v36-level-touch-strength.md"),
        (("tests/b/test_misc.py::test_v84_gate_blocks",), "v84 -> closed pre-registration table"),
        (("tests/b/test_downside_coverage_arms.py::test_3",),
         "downside_coverage -> no-lift 2026-09-21-v98-downside-coverage_0-index.md"),
    }
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_retired.py`
Expected: FAIL at collection, `ImportError: cannot import name 'retired' from 'testaudit'`.

- [ ] **Step 3: Write the implementation**

Create `scripts/dev/testaudit/retired.py`:

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_retired.py`
Expected: PASS, `0 failed`. Then `python scripts/dev/complexity_gate.py` exits 0.

A real-tree check (static, seconds): `python -c "import sys; sys.path.insert(0, 'scripts/dev'); from testaudit import retired; s = retired.witness_stamps(); print(len(s), sorted(k for k in s if k.startswith('v'))[:8])"` prints a count above 30 and `v` tokens such as `v101`, `v105`. A count of 0 means the heading or folder moved: report it, do not continue.

- [ ] **Step 5: Commit**

```bash
git add scripts/dev/testaudit/retired.py tests/dev/test_audit_retired.py
git commit -m "test(audit): v268 buckets RETIRED-DEAD and RETIRED-WITNESS (V268-8)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

