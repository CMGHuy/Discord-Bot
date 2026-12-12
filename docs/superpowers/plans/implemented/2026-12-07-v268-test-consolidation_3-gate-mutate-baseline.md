# v268 — Test consolidation, part 3: safety gate, mutation spot-check, Phase 0 baseline

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-07-v268-test-consolidation-design.md](../specs/2026-12-07-v268-test-consolidation-design.md)
**Index:** [2026-12-07-v268-test-consolidation_0-index.md](2026-12-07-v268-test-consolidation_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Tasks V268-10..V268-12b (V268-13, the Phase 0 run, is in `_3b-phase0-baseline.md`). V268-10 needs only V268-5 (it may run beside V268-6..V268-9). V268-11 needs V268-6, V268-9 and V268-10 and edits the CLI after V268-9. V268-12 needs only V268-5. V268-12b needs V268-12, V268-6 and V268-11 and edits the CLI after V268-11. All work runs in the worktree `.claude/worktrees/v268-test-consolidation`; every path and command below is relative to that worktree's root. Commits carry author and committer `caominhgiahuy@gmail.com`.

Python listings below separate top-level definitions with one blank line to keep this file compact; write them to disk with PEP 8's two.

Parts 1, 2 and 2b give these modules (do not redefine them): `testaudit` (`REPO`, `AUDIT_DIR`, `BASELINE_DIR`, `KEEP_FILE`); `testaudit.shapes` (`records_for_suite`); `testaudit.inventory`; `testaudit.footprint` (`Footprint` with `union`, `issubset`, `is_empty`, `size`; `EMPTY`; `context_nodeid`; `load_footprints`; `suite_union`; `union_of`, which raises `FileNotFoundError` on a missing file; `by_module`); `testaudit.collect` (`AUDIT_DIR`, read at call time through `collect.suite_file(suite, suffix)`; `RunResult(rc, passed, skipped, failed, seconds)`; `run_suite(suite, cov_file, junit, *, ci=False)`; `collect_env(cov_file, *, ci=False, base=None)`, where `ci=True` points `TEST_DATABASE_URL` at the unreachable `collect.CI_DB_URL` and drops `DATABASE_URL`; `load_test_ids(path)`; `<suite>.tests.json` = `{"suite", "tests": [node ids]}`; `<suite>.skips.json` = `{"local": n, "ci": m}`); `testaudit.report` (`analyse`, `load_analysis`, `suite_order`, `write_report`); the CLI `scripts/dev/test_audit.py` with `build_parser()` calling one `_add_<name>(sub)` helper per subcommand, `_unknown_suites(names)` and, after V268-9, the import line `from testaudit import collect, inventory, protect, report  # noqa: E402`.

Decisions this part fixes (beyond the index contracts):

- **The gate compares only what the vanished tests covered.** `lost = (union of the vanished tests' before-footprints) − still`, where `still` = the after-run's whole suite union (empty context included) ∪ every other suite's stored `.test-audit/<other>.coverage`. A vanished test with no before-footprint contributes nothing. Lost lines and arcs are reported per source module.
- **Exemptions** (`--exempt FILE`, RETIRED-WITNESS dead-code lines only, spec §2): one entry per line, `path` (every line and arc of that file) or `path:line` (that line and every arc with an end at that line); blank lines and `#` comments ignored.
- **Skip counts** are compared per environment (`local`, `ci`); a key present on one side only fails the gate (a missing count is not a pass). The before counts are the suite's `<suite>.skips.json`, written by V268-13 and replaced only by `--promote`; a suite without one fails the gate with a message naming the `skips` command.
- **A red re-run fails the gate**: a local or CI-env run with `rc != 0` makes the result not ok (its coverage is incomplete); gate step 4's green check is still run separately with `testrun.py suite`.
- **`--promote`** on a pass replaces `<suite>.coverage`, `<suite>.tests.json`, `<suite>.skips.json` and `<suite>.junit.xml` with the after-run's files; it never touches `baseline/`.
- **Mutants are spliced into the original text** (single-line nodes only, UTF-8 byte offsets), so every other line keeps its number; `compare` wraps the comparison as `(not (<expr>))`, `negate` flips a `True`/`False`, drops a `not`, or wraps a non-comparison `if`/`while`/conditional-expression test, `return_none` replaces a return value with `None` (or `0` when it already is `None`), `const_pm1` adds 1 to an int or float literal (the spec's "constant ±1" applied as +1, so the choice stays deterministic). Nodes inside f-strings are never mutated. A result that does not parse is discarded.
- **Mutant choice is deterministic**: the deleted test's footprint lines under `swingbot/`, `bot.py` and `admin_ui.py`, sorted, spread evenly, one mutant per line, operator order rotated per line; at most `minimum * CANDIDATES_PER_MINIMUM` (= 12) mutants are offered, and evaluation stops once `minimum` (3) count.
- **Every pair gets an unmutated control run first** under the same overlay: if the deleted test or the survivor fails there (a module that locates files through `Path(__file__)` now sees the temp copy), the verdict is `unprovable`. An overlay that does not take effect can only make the deleted test pass its mutants (→ `unprovable`) or the survivor pass them (→ `fail`), never a false `pass`.
- **`node_passes`** adds `--import-mode=append` to the ledger's command, so pytest never puts the repo root ahead of the overlay on `sys.path` even when path spellings differ; `PYTHONDONTWRITEBYTECODE=1`, environment from `collect.collect_env(None)`.
- **Extra helpers (no ledger contract, available to later parts)**: `gate.parse_exempt(text) -> list[str]`, `gate.lost_messages(fp) -> list[str]`, `gate_run.read_exempt(path) -> list[str]`, `mutate.MUTABLE_ROOTS`, `mutate.CANDIDATES_PER_MINIMUM`.

# Phase 0 — Safety gate, mutation spot-check and the baseline

### Task V268-10: Gate logic: vanished tests, lost lines/arcs, exemptions, skip rise, coverage drop

**Model:** opus — the one comparison every batch's safety rests on; a wrong set difference passes a batch that lost coverage.

**Files:**
- Create: `scripts/dev/testaudit/gate.py`
- Test: `tests/dev/test_audit_gate.py` (suite `dev-setup`, which owns `tests/dev/`)

**Interfaces:**
- Consumes: `footprint.Footprint`, `footprint.EMPTY`, `footprint.by_module` (V268-5).
- Produces: `vanished(before_tests: Iterable[str], after_tests: Iterable[str]) -> set[str]`; `lost(before: dict[str, Footprint], gone: set[str], still: Footprint) -> Footprint`; `parse_exempt(text: str) -> list[str]`; `apply_exemptions(lost: Footprint, exempt: Iterable[str]) -> Footprint` (entries `path` or `path:line`); `skip_rise(before: dict[str, int], after: dict[str, int]) -> list[str]` (one message per environment that rose or is missing on one side); `lost_messages(fp: Footprint) -> list[str]` (one `LOST <path>: ...` line per module); `@dataclass GateResult(ok: bool, lost: Footprint, messages: list[str])` (`messages[0]` is the summary line); `evaluate(before, before_tests, after_tests, still, skips_before, skips_after, exempt=()) -> GateResult`; `coverage_drop(before: Footprint, after: Footprint) -> dict[str, tuple[int, int]]` (module → (lines lost, arcs lost), modules with no loss omitted, sorted by path).

- [ ] **Step 1: Write the failing tests**

Create `tests/dev/test_audit_gate.py`:

```python
"""v268 audit: the safety gate's comparison (spec section 3 step 1, section 1 gate). Pure functions."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

from testaudit import gate  # noqa: E402
from testaudit.footprint import EMPTY, Footprint  # noqa: E402

A = "swingbot/a.py"
B = "swingbot/b.py"


def fp(path: str, lines=(), arcs=()) -> Footprint:
    return Footprint(frozenset((path, n) for n in lines), frozenset((path, x, y) for x, y in arcs))


BEFORE = {
    "tests/t.py::test_old": fp(A, [1, 2, 3], [(1, 2), (2, 3)]),
    "tests/t.py::test_keep": fp(A, [1, 2], [(1, 2)]),
    "tests/t.py::test_other_module": fp(B, [7], [(-7, 7)]),
}


def test_vanished_is_the_before_list_minus_the_after_list():
    assert gate.vanished(["a", "b", "c"], ["a", "c", "d"]) == {"b"}
    assert gate.vanished(["a"], ["a"]) == set()
    assert gate.vanished([], ["new"]) == set()


def test_lost_keeps_only_what_nothing_still_covers():
    still = fp(A, [1, 2], [(1, 2)])
    assert gate.lost(BEFORE, {"tests/t.py::test_old"}, still) == fp(A, [3], [(2, 3)])
    assert gate.lost(BEFORE, {"tests/t.py::test_old"}, fp(A, [1, 2, 3], [(1, 2), (2, 3)])) == EMPTY


def test_a_vanished_test_without_a_footprint_contributes_nothing():
    assert gate.lost(BEFORE, {"tests/t.py::test_never_reached_a_measured_file"}, EMPTY) == EMPTY


def test_lost_unions_every_vanished_test():
    gone = {"tests/t.py::test_old", "tests/t.py::test_other_module"}
    assert gate.lost(BEFORE, gone, EMPTY) == fp(A, [1, 2, 3], [(1, 2), (2, 3)]).union(fp(B, [7], [(-7, 7)]))


def test_parse_exempt_skips_blanks_and_comments_and_normalises_slashes():
    text = "# dead code of v120\nswingbot\\old.py\n\n  swingbot/a.py:3  # the dead branch\n"
    assert gate.parse_exempt(text) == ["swingbot/old.py", "swingbot/a.py:3"]


def test_exempt_path_drops_the_file_and_path_line_drops_the_line_and_its_arcs():
    lost = fp(A, [3, 4], [(2, 3), (3, -1), (4, 5)]).union(fp(B, [7], [(-7, 7)]))
    assert gate.apply_exemptions(lost, [B]) == fp(A, [3, 4], [(2, 3), (3, -1), (4, 5)])
    assert gate.apply_exemptions(lost, [f"{A}:3"]) == fp(A, [4], [(4, 5)]).union(fp(B, [7], [(-7, 7)]))
    assert gate.apply_exemptions(lost, [f"{B}:7"]) == fp(A, [3, 4], [(2, 3), (3, -1), (4, 5)])
    assert gate.apply_exemptions(lost, []) == lost


@pytest.mark.parametrize("before, after, expected", [
    ({"local": 3, "ci": 9}, {"local": 3, "ci": 9}, 0),
    ({"local": 3, "ci": 9}, {"local": 1, "ci": 8}, 0),
    ({"local": 3, "ci": 9}, {"local": 3, "ci": 10}, 1),
    ({"local": 3, "ci": 9}, {"local": 4, "ci": 10}, 2),
    ({"local": 3}, {"local": 3, "ci": 0}, 1),
], ids=["equal", "fell", "ci-rose", "both-rose", "missing-before"])
def test_skip_rise_flags_a_rise_or_a_missing_count(before, after, expected):
    assert len(gate.skip_rise(before, after)) == expected


def test_skip_rise_message_names_the_env_and_the_counts():
    assert gate.skip_rise({"ci": 9}, {"ci": 11}) == ["skipped tests rose in the ci env: 9 -> 11"]


def test_evaluate_passes_when_the_survivor_still_covers_the_deleted_tests_lines():
    result = gate.evaluate(BEFORE, list(BEFORE), ["tests/t.py::test_keep", "tests/t.py::test_other_module"],
                           fp(A, [1, 2, 3], [(1, 2), (2, 3)]).union(fp(B, [7], [(-7, 7)])),
                           {"local": 1, "ci": 2}, {"local": 1, "ci": 2})
    assert result.ok and result.lost == EMPTY
    assert result.messages == ["vanished tests: 1; lost lines: 0, arcs: 0"]


def test_evaluate_fails_and_names_the_module_and_its_lines():
    result = gate.evaluate(BEFORE, list(BEFORE), ["tests/t.py::test_keep"], fp(A, [1, 2], [(1, 2)]),
                           {"local": 0, "ci": 0}, {"local": 0, "ci": 0})
    assert not result.ok
    assert result.lost == fp(A, [3], [(2, 3)]).union(fp(B, [7], [(-7, 7)]))
    assert result.messages[1:] == ["LOST swingbot/a.py: 1 line(s), 1 arc(s); lines 3",
                                   "LOST swingbot/b.py: 1 line(s), 1 arc(s); lines 7"]


def test_evaluate_counts_another_suites_coverage_and_honours_exemptions():
    gone_only = ["tests/t.py::test_keep", "tests/t.py::test_other_module"]
    other_suite = fp(A, [3], [(2, 3)])
    ok = gate.evaluate(BEFORE, list(BEFORE), gone_only, fp(A, [1, 2], [(1, 2)]).union(other_suite), {}, {})
    assert ok.ok
    exempted = gate.evaluate(BEFORE, list(BEFORE), gone_only, fp(A, [1, 2], [(1, 2)]), {}, {}, exempt=[A])
    assert exempted.ok


def test_evaluate_fails_on_a_skip_rise_alone():
    result = gate.evaluate(BEFORE, list(BEFORE), list(BEFORE), EMPTY, {"ci": 2}, {"ci": 3})
    assert not result.ok and result.lost == EMPTY
    assert result.messages[-1] == "skipped tests rose in the ci env: 2 -> 3"


def test_lost_messages_truncate_long_line_lists():
    msg = gate.lost_messages(fp(A, range(1, 21)))
    assert msg == ["LOST swingbot/a.py: 20 line(s), 0 arc(s); lines 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12 ..."]
    assert gate.lost_messages(EMPTY) == []


def test_coverage_drop_reports_only_modules_that_lost_something():
    before = fp(A, [1, 2], [(1, 2)]).union(fp(B, [7], [(-7, 7)]))
    after = fp(A, [1], []).union(fp(B, [7], [(-7, 7)])).union(fp("bot.py", [1]))
    assert gate.coverage_drop(before, after) == {A: (1, 1)}
    assert gate.coverage_drop(before, before) == {}
    assert list(gate.coverage_drop(before, EMPTY)) == [A, B]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_gate.py`
Expected: FAIL at collection, `ImportError: cannot import name 'gate' from 'testaudit'`.

- [ ] **Step 3: Write the implementation**

Create `scripts/dev/testaudit/gate.py`:

```python
"""Safety-gate comparison (v268 spec section 3 step 1; section 1, gate). Pure: no I/O.

A batch passes when every line and arc its vanished tests covered before is
still covered, by the suite's re-run or by another suite's stored coverage,
and no environment's skipped count rose. Exemptions drop the lines of code
that is itself dead (RETIRED-WITNESS batches only, spec section 2). The
runner that produces the inputs is gate_run.py.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from testaudit.footprint import EMPTY, Footprint, by_module

_SHOWN_LINES = 12


@dataclass
class GateResult:
    ok: bool
    lost: Footprint
    messages: list[str] = field(default_factory=list)


def vanished(before_tests: Iterable[str], after_tests: Iterable[str]) -> set[str]:
    """Deleted or merged tests: in the before list, gone from the after list."""
    return set(before_tests) - set(after_tests)


def lost(before: dict[str, Footprint], gone: set[str], still: Footprint) -> Footprint:
    """What the gone tests covered that nothing still covers."""
    covered = EMPTY
    for nodeid in sorted(gone):
        covered = covered.union(before.get(nodeid, EMPTY))
    return Footprint(covered.lines - still.lines, covered.arcs - still.arcs)


def parse_exempt(text: str) -> list[str]:
    """`path` or `path:line` per line; `#` starts a comment."""
    entries = []
    for raw in text.splitlines():
        entry = raw.split("#", 1)[0].strip()
        if entry:
            entries.append(entry.replace("\\", "/"))
    return entries


def _split(entry: str) -> tuple[str, int | None]:
    path, sep, tail = entry.rpartition(":")
    if sep and tail.isdigit():
        return path, int(tail)
    return entry, None


def _arc_kept(arc: tuple[str, int, int], files: set[str], lines: set[tuple[str, int]]) -> bool:
    path, start, end = arc
    return path not in files and (path, abs(start)) not in lines and (path, abs(end)) not in lines


def apply_exemptions(lost: Footprint, exempt: Iterable[str]) -> Footprint:
    files: set[str] = set()
    lines: set[tuple[str, int]] = set()
    for entry in exempt:
        path, line = _split(entry)
        if line is None:
            files.add(path)
        else:
            lines.add((path, line))
    kept_lines = frozenset(item for item in lost.lines if item[0] not in files and item not in lines)
    kept_arcs = frozenset(arc for arc in lost.arcs if _arc_kept(arc, files, lines))
    return Footprint(kept_lines, kept_arcs)


def skip_rise(before: dict[str, int], after: dict[str, int]) -> list[str]:
    problems = []
    for env in sorted(set(before) | set(after)):
        if env not in before or env not in after:
            side = "before" if env not in before else "after"
            problems.append(f"skip count for the {env} env missing {side} the batch")
        elif after[env] > before[env]:
            problems.append(f"skipped tests rose in the {env} env: {before[env]} -> {after[env]}")
    return problems


def lost_messages(fp: Footprint) -> list[str]:
    messages = []
    for path, part in by_module(fp).items():
        nums = sorted({n for _, n in part.lines})
        text = f"LOST {path}: {len(part.lines)} line(s), {len(part.arcs)} arc(s)"
        if nums:
            more = " ..." if len(nums) > _SHOWN_LINES else ""
            text += "; lines " + ", ".join(str(n) for n in nums[:_SHOWN_LINES]) + more
        messages.append(text)
    return messages


def evaluate(before: dict[str, Footprint], before_tests: Iterable[str], after_tests: Iterable[str],
             still: Footprint, skips_before: dict[str, int], skips_after: dict[str, int],
             exempt: Iterable[str] = ()) -> GateResult:
    gone = vanished(before_tests, after_tests)
    missing = apply_exemptions(lost(before, gone, still), exempt)
    problems = lost_messages(missing) + skip_rise(skips_before, skips_after)
    summary = f"vanished tests: {len(gone)}; lost lines: {len(missing.lines)}, arcs: {len(missing.arcs)}"
    return GateResult(not problems, missing, [summary, *problems])


def coverage_drop(before: Footprint, after: Footprint) -> dict[str, tuple[int, int]]:
    """Per module, how many lines and arcs `before` covered that `after` does not."""
    drops = {}
    for path, part in by_module(before).items():
        n_lines, n_arcs = len(part.lines - after.lines), len(part.arcs - after.arcs)
        if n_lines or n_arcs:
            drops[path] = (n_lines, n_arcs)
    return drops
```

`lost_messages` on an arc-only loss (a module whose lines are all still covered but a branch is not) prints `LOST <path>: 0 line(s), 1 arc(s)`: a lost branch fails the gate as a lost line does.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_gate.py`
Expected: PASS, `0 failed`. Then `python scripts/dev/complexity_gate.py` exits 0.

- [ ] **Step 5: Commit**

```bash
git add scripts/dev/testaudit/gate.py tests/dev/test_audit_gate.py
git commit -m "test(audit): v268 safety-gate comparison: lost lines/arcs, exemptions, skip rise (V268-10)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-11: Gate runner and CLI: `gate`, `coverage-diff`, promote

**Model:** sonnet — wiring over finished pieces (`collect.run_suite`, `gate.evaluate`, footprints); every file it reads and writes is named below.

**Files:**
- Create: `scripts/dev/testaudit/gate_run.py`
- Modify: `scripts/dev/test_audit.py` (import `gate_run`; `gate` and `coverage-diff` subcommands)
- Test: `tests/dev/test_audit_gate_cli.py` (suite `dev-setup`)

**Interfaces:**
- Consumes: `collect.run_suite`, `collect.suite_file`, `collect.load_test_ids`, `collect.RunResult`, `collect.AUDIT_DIR` (V268-6); `footprint.load_footprints`, `suite_union`, `union_of`, `EMPTY` (V268-5); `gate.evaluate`, `gate.coverage_drop`, `gate.parse_exempt`, `gate.GateResult` (V268-10); `shapes.records_for_suite` (V268-2); `suites.names`; `test_audit._unknown_suites`, `build_parser` (V268-3, V268-6, V268-9).
- Produces: `SKIPS_MISSING: str`; `read_exempt(path: Path | None) -> list[str]`; `run_gate(suite: str, before: Path, *, exempt: Iterable[str] = (), promote: bool = False) -> GateResult` (before test list = the `<suite>.tests.json` beside `before`; re-runs into `<suite>.after.coverage` / `.after.junit.xml` and the CI env into `.after.ci.junit.xml`; `still` = after-run union ∪ every other suite's `.test-audit/<other>.coverage`; `promote` on a pass replaces `<suite>.coverage`, `.tests.json`, `.skips.json`, `.junit.xml`); `coverage_diff(before_dir: Path, after_dir: Path) -> dict[str, tuple[int, int]]` (unions every `*.coverage` except `*.after.coverage` on each side; `FileNotFoundError` when `before_dir` holds none). CLI `gate <suite> --before <cov> [--exempt FILE] [--promote]` (prints the messages then `GATE PASS` / `GATE FAIL`; exit 0 pass, 1 fail, 2 unknown suite or missing file) and `coverage-diff --before-dir DIR --after-dir DIR` (prints `DROP <path>: n line(s), m arc(s)` per module; exit 1 on any drop, 2 when the before dir holds no coverage).

- [ ] **Step 1: Write the failing tests**

Create `tests/dev/test_audit_gate_cli.py`:

```python
"""v268 audit: the gate runner, promotion and the gate / coverage-diff CLI (spec section 3 step 1)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import coverage
import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import test_audit  # noqa: E402
from testaudit import collect, footprint, gate_run, shapes  # noqa: E402

SRC = str(REPO / "swingbot" / "_v268_gate_fixture.py")  # never created: only its path is recorded
REL = "swingbot/_v268_gate_fixture.py"
OLD = "tests/x/test_c.py::test_old"
KEEP = "tests/x/test_c.py::test_keep"
FULL = {(-1, 1), (1, 2), (2, 3)}
SHORT = {(-1, 1), (1, 2)}


def write_cov(path: Path, contexts: dict[str, set]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)  # CoverageData would open an existing file and add to it
    data = coverage.CoverageData(basename=str(path))
    for context, arcs in contexts.items():
        data.set_context(context)
        data.add_arcs({SRC: set(arcs)})
    data.write()
    return path


def _record(nodeid: str) -> shapes.TestRecord:
    return shapes.TestRecord(nodeid, "tests/x/test_c.py", nodeid.rpartition("::")[2], None, 1, "s",
                             frozenset(), frozenset(), frozenset(), frozenset())


@pytest.fixture
def audit(tmp_path, monkeypatch):
    """Pre-batch state of suite `config`: test_old covers line 3, test_keep does not."""
    root = tmp_path / "audit"
    monkeypatch.setattr(collect, "AUDIT_DIR", root)
    write_cov(root / "config.coverage", {f"{OLD}|run": FULL, f"{KEEP}|run": SHORT})
    (root / "config.tests.json").write_text(json.dumps({"suite": "config", "tests": [KEEP, OLD]}))
    (root / "config.skips.json").write_text(json.dumps({"local": 1, "ci": 4}))
    (root / "config.junit.xml").write_text("old junit")
    (root / "baseline").mkdir()
    (root / "baseline" / "config.coverage").write_bytes(b"baseline")
    monkeypatch.setattr(gate_run, "records_for_suite", lambda suite, repo=None: [_record(KEEP)])
    return root


def fake_runs(monkeypatch, after_arcs, skipped=(1, 4), rc=(0, 0)) -> list:
    """collect.run_suite stand-in: the after-run where only test_keep is left."""
    calls = []

    def fake(suite, cov_file, junit, *, ci=False):
        calls.append((suite, ci))
        junit.write_text("new junit")
        if cov_file is not None:
            write_cov(cov_file, {f"{KEEP}|run": after_arcs})
        return collect.RunResult(rc[ci], 5, skipped[ci], 0, 1.0)
    monkeypatch.setattr(collect, "run_suite", fake)
    return calls


def test_gate_passes_and_promote_replaces_the_working_files_never_the_baseline(audit, monkeypatch):
    calls = fake_runs(monkeypatch, FULL)
    result = gate_run.run_gate("config", audit / "config.coverage", promote=True)
    assert result.ok, result.messages
    assert calls == [("config", False), ("config", True)]
    assert (audit / "config.coverage").read_bytes() == (audit / "config.after.coverage").read_bytes()
    assert collect.load_test_ids(audit / "config.tests.json") == [KEEP]
    assert json.loads((audit / "config.skips.json").read_text()) == {"local": 1, "ci": 4}
    assert (audit / "config.junit.xml").read_text() == "new junit"
    assert (audit / "baseline" / "config.coverage").read_bytes() == b"baseline"


def test_gate_fails_on_a_lost_line_and_promotes_nothing(audit, monkeypatch):
    fake_runs(monkeypatch, SHORT)
    result = gate_run.run_gate("config", audit / "config.coverage", promote=True)
    assert not result.ok
    assert f"LOST {REL}: 1 line(s), 1 arc(s); lines 3" in result.messages
    assert collect.load_test_ids(audit / "config.tests.json") == [KEEP, OLD]
    assert (audit / "config.junit.xml").read_text() == "old junit"


def test_another_suites_stored_coverage_keeps_the_line_covered(audit, monkeypatch):
    fake_runs(monkeypatch, SHORT)
    write_cov(audit / "infra.coverage", {"tests/y/test_i.py::test_i|run": {(2, 3)}})
    assert gate_run.run_gate("config", audit / "config.coverage").ok


def test_exempted_dead_code_lines_do_not_fail_the_gate(audit, monkeypatch, tmp_path):
    fake_runs(monkeypatch, SHORT)
    exempt_file = tmp_path / "exempt.txt"
    exempt_file.write_text(f"# dead branch of a retired witness\n{REL}:3\n")
    assert gate_run.read_exempt(exempt_file) == [f"{REL}:3"] and gate_run.read_exempt(None) == []
    assert gate_run.run_gate("config", audit / "config.coverage", exempt=gate_run.read_exempt(exempt_file)).ok


def test_a_rise_in_the_ci_env_skip_count_fails(audit, monkeypatch):
    fake_runs(monkeypatch, FULL, skipped=(1, 5))
    result = gate_run.run_gate("config", audit / "config.coverage")
    assert not result.ok and result.messages[-1] == "skipped tests rose in the ci env: 4 -> 5"


def test_without_a_skips_file_the_gate_fails_before_running(audit, monkeypatch):
    calls = fake_runs(monkeypatch, FULL)
    (audit / "config.skips.json").unlink()
    result = gate_run.run_gate("config", audit / "config.coverage")
    assert not result.ok and calls == []
    assert "test_audit.py skips config" in result.messages[0]


def test_a_red_rerun_fails_the_gate(audit, monkeypatch):
    fake_runs(monkeypatch, FULL, rc=(0, 1))
    result = gate_run.run_gate("config", audit / "config.coverage", promote=True)
    assert not result.ok and result.messages[0].startswith("CI-env re-run of config failed (rc 1)")
    assert (audit / "config.junit.xml").read_text() == "old junit"


def test_a_baseline_coverage_file_reads_its_own_test_list(audit, monkeypatch):
    fake_runs(monkeypatch, FULL)
    base = audit / "baseline"
    write_cov(base / "config.coverage", {f"{OLD}|run": FULL})
    (base / "config.tests.json").write_text(json.dumps({"suite": "config", "tests": [OLD]}))
    assert gate_run.run_gate("config", base / "config.coverage").ok


def test_coverage_diff_unions_each_side_and_ignores_after_files(tmp_path):
    before, after = tmp_path / "before", tmp_path / "after"
    write_cov(before / "config.coverage", {f"{OLD}|run": FULL})
    write_cov(before / "config.after.coverage", {f"{OLD}|run": {(7, 8)}})
    write_cov(after / "config.coverage", {f"{KEEP}|run": SHORT})
    assert gate_run.coverage_diff(before, after) == {REL: (1, 1)}
    assert gate_run.coverage_diff(before, before) == {}
    with pytest.raises(FileNotFoundError):
        gate_run.coverage_diff(tmp_path / "empty", after)


def test_cli_parses_gate_and_coverage_diff():
    args = test_audit.build_parser().parse_args(
        ["gate", "config", "--before", ".test-audit/config.coverage", "--exempt", "e.txt", "--promote"])
    assert (args.suite, args.before, args.exempt, args.promote) == (
        "config", Path(".test-audit/config.coverage"), Path("e.txt"), True)
    args = test_audit.build_parser().parse_args(["coverage-diff", "--before-dir", "a", "--after-dir", "b"])
    assert (args.before_dir, args.after_dir) == (Path("a"), Path("b"))


def test_cli_gate_exit_codes(audit, monkeypatch, capsys):
    assert test_audit.main(["gate", "no-such-suite", "--before", str(audit / "config.coverage")]) == 2
    assert test_audit.main(["gate", "config", "--before", str(audit / "absent.coverage")]) == 2
    fake_runs(monkeypatch, FULL)
    assert test_audit.main(["gate", "config", "--before", str(audit / "config.coverage")]) == 0
    assert capsys.readouterr().out.rstrip().endswith("GATE PASS")
    fake_runs(monkeypatch, SHORT)
    assert test_audit.main(["gate", "config", "--before", str(audit / "config.coverage")]) == 1
    assert "GATE FAIL" in capsys.readouterr().out


def test_cli_coverage_diff_exit_codes(tmp_path, capsys):
    write_cov(tmp_path / "b" / "config.coverage", {f"{OLD}|run": FULL})
    write_cov(tmp_path / "a" / "config.coverage", {f"{KEEP}|run": SHORT})
    argv = ["coverage-diff", "--before-dir", str(tmp_path / "b"), "--after-dir"]
    assert test_audit.main([*argv, str(tmp_path / "b")]) == 0
    assert test_audit.main([*argv, str(tmp_path / "a")]) == 1
    assert f"DROP {REL}: 1 line(s), 1 arc(s)" in capsys.readouterr().out
    assert test_audit.main(["coverage-diff", "--before-dir", str(tmp_path / "none"),
                            "--after-dir", str(tmp_path / "a")]) == 2
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_gate_cli.py`
Expected: FAIL at collection, `ImportError: cannot import name 'gate_run' from 'testaudit'`.

- [ ] **Step 3: Write the gate runner**

Create `scripts/dev/testaudit/gate_run.py`:

```python
"""Gate runner (v268 spec section 3 step 1; section 1, gate).

Re-runs one suite after a batch, with coverage locally and without coverage in
the CI-equivalent env (collect.collect_env(ci=True): the test database is
unreachable, as in CI), then hands both to gate.evaluate. Lines the batch's
vanished tests covered may still be covered by another suite: every other
suite's stored .test-audit/<other>.coverage joins the union. --promote turns a
passing after-run into the suite's new working state; baseline/ is never
written here.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Iterable

from testaudit import collect, footprint, gate
from testaudit.gate import GateResult
from testaudit.shapes import records_for_suite

import suites  # scripts/dev, put on sys.path by the testaudit package

SKIPS_MISSING = ("no {name}.skips.json under .test-audit/: run `python scripts/dev/test_audit.py skips {name}` "
                 "on the pre-batch tree first")


def read_exempt(path: Path | None) -> list[str]:
    return [] if path is None else gate.parse_exempt(path.read_text(encoding="utf-8"))


def _failed(message: str) -> GateResult:
    return GateResult(False, footprint.EMPTY, [message])


def _other_coverage(suite: str) -> list[Path]:
    files = (collect.suite_file(name, ".coverage") for name in suites.names() if name != suite)
    return [path for path in files if path.is_file()]


def _load_skips(suite: str) -> dict[str, int] | None:
    path = collect.suite_file(suite, ".skips.json")
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _rerun(suite: str) -> tuple[collect.RunResult, collect.RunResult]:
    local = collect.run_suite(suite, collect.suite_file(suite, ".after.coverage"),
                              collect.suite_file(suite, ".after.junit.xml"))
    ci = collect.run_suite(suite, None, collect.suite_file(suite, ".after.ci.junit.xml"), ci=True)
    return local, ci


def _red_run(suite: str, local: collect.RunResult, ci: collect.RunResult) -> str | None:
    for label, log, run in (("local", ".after.junit.log", local), ("CI-env", ".after.ci.junit.log", ci)):
        if run.rc != 0:
            return f"{label} re-run of {suite} failed (rc {run.rc}); see {collect.suite_file(suite, log)}"
    return None


def _promote(suite: str, after_tests: list[str], skips_after: dict[str, int]) -> None:
    shutil.copy2(collect.suite_file(suite, ".after.coverage"), collect.suite_file(suite, ".coverage"))
    shutil.copy2(collect.suite_file(suite, ".after.junit.xml"), collect.suite_file(suite, ".junit.xml"))
    collect.suite_file(suite, ".tests.json").write_text(
        json.dumps({"suite": suite, "tests": after_tests}, indent=1) + "\n", encoding="utf-8")
    collect.suite_file(suite, ".skips.json").write_text(json.dumps(skips_after) + "\n", encoding="utf-8")


def run_gate(suite: str, before: Path, *, exempt: Iterable[str] = (), promote: bool = False) -> GateResult:
    tests_file = before.with_name(f"{suite}.tests.json")
    if not before.is_file() or not tests_file.is_file():
        return _failed(f"missing {before} or {tests_file}: run `python scripts/dev/test_audit.py collect {suite}` first")
    skips_before = _load_skips(suite)
    if skips_before is None:
        return _failed(SKIPS_MISSING.format(name=suite))
    local, ci = _rerun(suite)
    red = _red_run(suite, local, ci)
    if red:
        return _failed(red)
    after_tests = sorted({rec.nodeid for rec in records_for_suite(suite)})
    still = footprint.suite_union(collect.suite_file(suite, ".after.coverage"))
    still = still.union(footprint.union_of(_other_coverage(suite)))
    skips_after = {"local": local.skipped, "ci": ci.skipped}
    result = gate.evaluate(footprint.load_footprints(before), collect.load_test_ids(tests_file), after_tests,
                           still, skips_before, skips_after, exempt)
    if result.ok and promote:
        _promote(suite, after_tests, skips_after)
        result.messages.append(f"promoted the after-run to {collect.suite_file(suite, '.coverage')}")
    return result


def _suite_files(directory: Path) -> list[Path]:
    return sorted(p for p in directory.glob("*.coverage") if not p.name.endswith(".after.coverage"))


def coverage_diff(before_dir: Path, after_dir: Path) -> dict[str, tuple[int, int]]:
    """Per module, lines/arcs the before side covered that the after side does not."""
    before = _suite_files(before_dir)
    if not before:
        raise FileNotFoundError(f"no *.coverage under {before_dir}")
    return gate.coverage_drop(footprint.union_of(before), footprint.union_of(_suite_files(after_dir)))
```

- [ ] **Step 4: Add the `gate` and `coverage-diff` subcommands**

In `scripts/dev/test_audit.py`, change the import line to `from testaudit import collect, gate_run, inventory, protect, report  # noqa: E402`, and add above `build_parser()`:

```python
def _cmd_gate(args: argparse.Namespace) -> int:
    if _unknown_suites([args.suite]):
        return 2
    if not args.before.is_file():
        print(f"no such coverage file: {args.before}")
        return 2
    if args.exempt is not None and not args.exempt.is_file():
        print(f"no such exempt file: {args.exempt}")
        return 2
    result = gate_run.run_gate(args.suite, args.before, exempt=gate_run.read_exempt(args.exempt),
                               promote=args.promote)
    for line in result.messages:
        print(line)
    print("GATE PASS" if result.ok else "GATE FAIL")
    return 0 if result.ok else 1


def _add_gate(sub) -> None:
    p = sub.add_parser("gate", help="safety gate for one batch: lost lines/arcs and skip counts")
    p.add_argument("suite", help="suite name from tests/suites.toml")
    p.add_argument("--before", type=Path, required=True, help="pre-batch .test-audit/<suite>.coverage")
    p.add_argument("--exempt", type=Path, help="dead-code lines (path or path:line per line); witness batches")
    p.add_argument("--promote", action="store_true", help="on a pass, make the after-run the working state")
    p.set_defaults(func=_cmd_gate)


def _cmd_coverage_diff(args: argparse.Namespace) -> int:
    try:
        drops = gate_run.coverage_diff(args.before_dir, args.after_dir)
    except FileNotFoundError as exc:
        print(exc)
        return 2
    for path, (n_lines, n_arcs) in drops.items():
        print(f"DROP {path}: {n_lines} line(s), {n_arcs} arc(s)")
    print(f"modules with a drop: {len(drops)}")
    return 1 if drops else 0


def _add_coverage_diff(sub) -> None:
    p = sub.add_parser("coverage-diff", help="per-module line+branch drop between two collections")
    p.add_argument("--before-dir", type=Path, required=True, help="e.g. .test-audit/baseline")
    p.add_argument("--after-dir", type=Path, required=True, help="e.g. .test-audit")
    p.set_defaults(func=_cmd_coverage_diff)
```

In `build_parser()`, after `_add_report(sub)`, add:

```python
    _add_gate(sub)
    _add_coverage_diff(sub)
```

`Path` is already imported at the top of `test_audit.py` (V268-3).

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_gate_cli.py`
Expected: PASS, `0 failed`. Then the other CLI tests, each `0 failed`: `python scripts/dev/testrun.py file tests/dev/test_audit_gate.py`, `... file tests/dev/test_audit_report.py`, `... file tests/dev/test_audit_collect.py`, `... file tests/dev/test_audit_inventory.py`. `python scripts/dev/complexity_gate.py` exits 0.

No real gate run here: the first one is a Phase 1 batch (V268-14), after V268-13 wrote every suite's `.skips.json`.

- [ ] **Step 6: Commit**

```bash
git add scripts/dev/testaudit/gate_run.py scripts/dev/test_audit.py tests/dev/test_audit_gate_cli.py
git commit -m "test(audit): v268 gate runner with CI-env re-run and promote; gate and coverage-diff CLI (V268-11)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-12: Mutation spot-check module: operators, mutant choice, overlay

**Model:** opus — source splicing at byte offsets and a `sys.path` overlay that must never yield a false `pass`; subtle in ways tests only partly reach.

V268-12 is split for the 20 KB task cap: this task creates `scripts/dev/testaudit/mutate.py` with the mutant side (operators, choice, overlay) and its unit tests; V268-12b appends the runner side (`node_passes`, `MutateResult`, `mutate_pair`), the CLI `mutate` subcommand and an end-to-end check with real pytest runs.

**Files:**
- Create: `scripts/dev/testaudit/mutate.py`
- Test: `tests/dev/test_audit_mutate.py` (suite `dev-setup`)

**Interfaces:**
- Consumes: `testaudit.REPO` (V268-1); `footprint.Footprint` (V268-5).
- Produces: `OPERATORS = ("compare", "negate", "return_none", "const_pm1")`; `MUTABLE_ROOTS = ("swingbot/", "bot.py", "admin_ui.py")`; `MIN_COUNTING = 3`; `CANDIDATES_PER_MINIMUM = 4`; `@dataclass(frozen=True) Mutant(path: str, line: int, operator: str)`; `mutate_source(source: str, line: int, operator: str) -> str | None` (ValueError on an unknown operator); `pick_mutants(fp: Footprint, repo: Path = REPO, minimum: int = 3) -> list[Mutant]`; `build_overlay(mutant: Mutant, tmp: Path, repo: Path = REPO) -> Path` (returns `tmp / "overlay"`, the previous mutant's file restored first; ValueError when the mutant no longer applies); `_clean_overlay(mutants: list[Mutant], tmp: Path, repo: Path) -> Path` (every mutant's package copied, no mutation applied). V268-12b consumes `pick_mutants`, `build_overlay`, `_clean_overlay`, `MIN_COUNTING`, `Mutant`.

- [ ] **Step 1: Write the failing tests**

Create `tests/dev/test_audit_mutate.py`:

```python
"""v268 audit: mutation spot-check (spec section 1 mutate, section 3 step 3)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

from testaudit import mutate  # noqa: E402
from testaudit.footprint import Footprint  # noqa: E402
from testaudit.mutate import Mutant  # noqa: E402

SRC = '''def sign(x):
    if x < 0:
        return -1
    return 1


def ok(flag, items):
    if not flag:
        return None
    while True:
        break
    label = "é" if len(items) > 2 else ""
    return f"{len(items) + 1}"


def wrap(flag):
    if flag:
        return 1
    return 0
'''

CASES = [
    (2, "compare", "    if (not (x < 0)):\n"),
    (2, "negate", None),
    (2, "const_pm1", "    if x < 1:\n"),
    (2, "return_none", None),
    (3, "return_none", "        return None\n"),
    (3, "const_pm1", "        return -2\n"),
    (4, "compare", None),
    (8, "negate", "    if (flag):\n"),
    (9, "return_none", "        return 0\n"),
    (10, "negate", "    while False:\n"),
    (12, "compare", '    label = "é" if (not (len(items) > 2)) else ""\n'),
    (12, "const_pm1", '    label = "é" if len(items) > 3 else ""\n'),
    (12, "negate", None),
    (13, "const_pm1", None),
    (13, "return_none", "    return None\n"),
    (17, "negate", "    if (not (flag)):\n"),
    (18, "const_pm1", "        return 2\n"),
    (5, "compare", None),
    (99, "compare", None),
]


@pytest.mark.parametrize("line, op, expected", CASES, ids=[f"{c[0]}-{c[1]}" for c in CASES])
def test_mutate_source_splices_one_line_and_keeps_every_other(line, op, expected):
    out = mutate.mutate_source(SRC, line, op)
    if expected is None:
        assert out is None
        return
    before, after = SRC.splitlines(keepends=True), out.splitlines(keepends=True)
    assert after[line - 1] == expected
    assert after[:line - 1] + after[line:] == before[:line - 1] + before[line:]


def test_mutate_source_rejects_unknown_operators_and_unparsable_source():
    with pytest.raises(ValueError):
        mutate.mutate_source(SRC, 2, "swap_args")
    assert mutate.mutate_source("def (:\n", 1, "compare") is None


def lines_fp(path: str, lines) -> Footprint:
    return Footprint(frozenset((path, n) for n in lines), frozenset())


M_LINES = lines_fp("swingbot/m.py", range(1, 20))


@pytest.fixture
def tree(tmp_path):
    """A miniature repo: a swingbot package, a scripts file and bot.py."""
    (tmp_path / "swingbot" / "sub").mkdir(parents=True)
    (tmp_path / "swingbot" / "__init__.py").write_text("")
    (tmp_path / "swingbot" / "m.py").write_text(SRC, encoding="utf-8")
    (tmp_path / "swingbot" / "sub" / "x.py").write_text("Y = 1\n")
    (tmp_path / "swingbot" / "__pycache__").mkdir()
    (tmp_path / "swingbot" / "__pycache__" / "m.cpython-311.pyc").write_bytes(b"stale")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "s.py").write_text("X = 1 < 2\n")
    (tmp_path / "bot.py").write_text("LIMIT = 5\n")
    return tmp_path


def test_pick_mutants_is_deterministic_and_mutates_only_production_lines(tree):
    fp = M_LINES.union(lines_fp("scripts/s.py", [1])).union(lines_fp("swingbot/gone.py", [1]))
    picked = mutate.pick_mutants(fp, repo=tree)
    assert picked == mutate.pick_mutants(fp, repo=tree)
    assert len(picked) == 11  # every line of SRC some operator applies to; under the cap of 12
    assert {m.path for m in picked} == {"swingbot/m.py"}
    assert len({m.line for m in picked}) == len(picked)  # one mutant per line
    assert all(mutate.mutate_source(SRC, m.line, m.operator) is not None for m in picked)
    assert mutate.pick_mutants(lines_fp("scripts/s.py", [1]), repo=tree) == []
    assert len(mutate.pick_mutants(M_LINES, repo=tree, minimum=1)) == mutate.CANDIDATES_PER_MINIMUM
    assert mutate.pick_mutants(lines_fp("bot.py", [1]), repo=tree) == [Mutant("bot.py", 1, "const_pm1")]


def test_build_overlay_copies_the_package_mutates_one_file_and_restores_the_last(tree):
    work = tree / "work"
    overlay = mutate.build_overlay(Mutant("swingbot/m.py", 2, "compare"), work, repo=tree)
    assert overlay == work / "overlay"
    assert "if (not (x < 0)):" in (overlay / "swingbot" / "m.py").read_text(encoding="utf-8")
    assert (overlay / "swingbot" / "sub" / "x.py").is_file()
    assert not (overlay / "swingbot" / "__pycache__").exists()
    assert (tree / "swingbot" / "m.py").read_text(encoding="utf-8") == SRC  # the tree is never touched
    mutate.build_overlay(Mutant("swingbot/m.py", 3, "const_pm1"), work, repo=tree)
    text = (overlay / "swingbot" / "m.py").read_text(encoding="utf-8")
    assert "if x < 0:" in text and "return -2" in text
    mutate.build_overlay(Mutant("bot.py", 1, "const_pm1"), work, repo=tree)
    assert (overlay / "bot.py").read_text() == "LIMIT = 6\n"
    assert (overlay / "swingbot" / "m.py").read_text(encoding="utf-8") == SRC
    with pytest.raises(ValueError):
        mutate.build_overlay(Mutant("swingbot/m.py", 5, "compare"), work, repo=tree)

```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_mutate.py`
Expected: FAIL at collection, `ImportError: cannot import name 'mutate' from 'testaudit'`.

- [ ] **Step 3: Write the implementation**

Create `scripts/dev/testaudit/mutate.py`:

```python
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
import shutil
from dataclasses import dataclass
from pathlib import Path

from testaudit import REPO
from testaudit.footprint import Footprint

OPERATORS = ("compare", "negate", "return_none", "const_pm1")
MUTABLE_ROOTS = ("swingbot/", "bot.py", "admin_ui.py")
MIN_COUNTING = 3
CANDIDATES_PER_MINIMUM = 4
_RECORD = "mutated.txt"


@dataclass(frozen=True)
class Mutant:
    path: str
    line: int
    operator: str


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

```

Notes for the implementer:
- `_RULES` functions share one signature `(nodes, text, tests)`; `text(node)` is the node's source slice and `tests` holds the ids of `if`/`while`/conditional-expression tests. Keep them table-driven (complexity gate).
- `node_passes`, `MutateResult` and `mutate_pair` arrive in V268-12b (appended to this file); the module docstring already describes them.
- `M_LINES` in the tests yields 11 mutants (lines 2, 3, 4, 8, 9, 10, 12, 13, 17, 18, 19 of `SRC`); if a parse detail changes that count, check the line against the operator rules above before touching the expected number.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_mutate.py`
Expected: PASS, `0 failed`. Then `python scripts/dev/complexity_gate.py` exits 0.

- [ ] **Step 5: Commit**

```bash
git add scripts/dev/testaudit/mutate.py tests/dev/test_audit_mutate.py
git commit -m "test(audit): v268 mutation spot-check: operators, mutant choice, overlay (V268-12)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-12b: Mutation runner, pair verdict and the CLI `mutate`

**Model:** opus — the counting rule and the control run decide whether a deletion is proven; the end-to-end test is the only proof the overlay really shadows the package.

Second half of V268-12 (split for the 20 KB task cap). Needs V268-12 (same files) and V268-11 (edits the CLI after it).

**Files:**
- Modify: `scripts/dev/testaudit/mutate.py` (imports; `MutateResult`, `node_passes`, `mutate_pair`)
- Modify: `scripts/dev/test_audit.py` (import `footprint`, `mutate`; `mutate` subcommand)
- Test: `tests/dev/test_audit_mutate.py` (append)

**Interfaces:**
- Consumes: `pick_mutants`, `build_overlay`, `_clean_overlay`, `MIN_COUNTING`, `Mutant` (V268-12); `collect.collect_env`, `collect.suite_file`, `collect.AUDIT_DIR` (V268-6); `footprint.load_footprints`, `context_nodeid`, `EMPTY` (V268-5); `test_audit._unknown_suites` (V268-6).
- Produces: `@dataclass MutateResult(verdict: str, counting: int, killed: int, mutants: list[Mutant])` (`verdict` is `"pass"`, `"fail"` or `"unprovable"`; `mutants` = the mutants tried); `node_passes(nodeid: str, overlay: Path | None, repo: Path = REPO) -> bool` (`python -P -m pytest -o addopts= -p no:cacheprovider -q -x --import-mode=append <nodeid>`, `PYTHONPATH=<overlay>{pathsep}<repo>`, `PYTHONDONTWRITEBYTECODE=1`, env from `collect.collect_env(None)`, cwd repo root, a timeout counts as a failing run); `mutate_pair(deleted: str, survivor: str, fp: Footprint, repo: Path = REPO) -> MutateResult`. CLI `mutate <deleted> <survivor> --suite <suite>`: the deleted test's footprint comes from `.test-audit/<suite>.coverage` (its parametrize suffix stripped); prints one `mutant <path>:<line> <operator>` line per mutant tried, then `PASS|FAIL|UNPROVABLE: counting=n killed=m`; exit 0 pass, 1 fail, 2 unprovable, unknown suite or missing coverage. Phase 2 DUP/SUBSUMED tasks (V268-19, V268-23, V268-27, V268-31, V268-34..V268-40) run it before each deletion.

- [ ] **Step 1: Write the failing tests**

In `tests/dev/test_audit_mutate.py`, replace the import block (from `import sys` to the last `# noqa: E402` line) with:

```python
import os
import subprocess
import sys
from pathlib import Path

import coverage
import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import test_audit  # noqa: E402
from testaudit import collect, mutate  # noqa: E402
from testaudit.footprint import Footprint  # noqa: E402
from testaudit.mutate import Mutant  # noqa: E402
```

Then append to the end of the file:

```python
def test_node_passes_runs_pytest_with_the_overlay_first(tmp_path, monkeypatch):
    seen, rcs = {}, [0, 1]

    def fake_run(cmd, **kw):
        seen.update(cmd=cmd, **kw)
        return subprocess.CompletedProcess(cmd, rcs.pop(0))
    monkeypatch.setattr(subprocess, "run", fake_run)
    overlay = tmp_path / "overlay"
    assert mutate.node_passes("tests/t.py::test_a", overlay, repo=tmp_path) is True
    cmd = seen["cmd"]
    assert cmd[1:4] == ["-P", "-m", "pytest"] and cmd[-1] == "tests/t.py::test_a"
    assert {"--import-mode=append", "addopts=", "no:cacheprovider"} <= set(cmd)
    assert seen["env"]["PYTHONPATH"] == f"{overlay.resolve()}{os.pathsep}{tmp_path.resolve()}"
    assert seen["env"]["PYTHONDONTWRITEBYTECODE"] == "1" and seen["env"]["PYTHONHASHSEED"] == "0"
    assert seen["cwd"] == tmp_path
    assert mutate.node_passes("tests/t.py::test_a", None, repo=tmp_path) is False
    assert seen["env"]["PYTHONPATH"] == str(tmp_path.resolve())

    def timeout(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 1)
    monkeypatch.setattr(subprocess, "run", timeout)
    assert mutate.node_passes("tests/t.py::test_a", overlay, repo=tmp_path) is False


@pytest.fixture
def runner(tree, monkeypatch):
    """node_passes stand-in: `sees`/`strong` fail on any mutant, `weak`/`blind` never, `broken` always."""
    calls = []

    def fake(nodeid, overlay, repo=None):
        mutated = (overlay / "swingbot" / "m.py").read_text(encoding="utf-8") != SRC
        calls.append((nodeid, mutated))
        return {"sees": not mutated, "strong": not mutated, "weak": True, "blind": True, "broken": False}[nodeid]
    monkeypatch.setattr(mutate, "node_passes", fake)
    return calls


def test_pass_when_the_survivor_kills_every_counting_mutant(tree, runner):
    result = mutate.mutate_pair("sees", "strong", M_LINES, repo=tree)
    assert (result.verdict, result.counting, result.killed, len(result.mutants)) == ("pass", 3, 3, 3)
    assert runner[:2] == [("sees", False), ("strong", False)]  # the unmutated control comes first
    assert (tree / "swingbot" / "m.py").read_text(encoding="utf-8") == SRC


def test_fail_when_the_survivor_misses_a_counting_mutant(tree, runner):
    result = mutate.mutate_pair("sees", "weak", M_LINES, repo=tree)
    assert (result.verdict, result.counting, result.killed, len(result.mutants)) == ("fail", 1, 0, 1)


def test_unprovable_when_the_deleted_test_sees_no_mutant(tree, runner):
    result = mutate.mutate_pair("blind", "strong", M_LINES, repo=tree)
    assert (result.verdict, result.counting, result.killed) == ("unprovable", 0, 0)
    assert result.mutants == mutate.pick_mutants(M_LINES, repo=tree)  # every offered mutant was tried


def test_unprovable_when_the_unmutated_control_fails(tree, runner):
    result = mutate.mutate_pair("sees", "broken", M_LINES, repo=tree)
    assert (result.verdict, result.counting, result.mutants) == ("unprovable", 0, [])
    assert runner == [("sees", False), ("broken", False)]


def test_unprovable_without_a_mutable_line_and_nothing_runs(tree, runner):
    result = mutate.mutate_pair("sees", "strong", lines_fp("scripts/s.py", [1]), repo=tree)
    assert (result.verdict, result.mutants) == ("unprovable", []) and runner == []


E2E_MODULE = "def sign(x):\n    if x < 0:\n        return -1\n    return 1\n"
E2E_TESTS = '''from swingbot.m import sign


def test_strict():
    assert sign(-2) == -1
    assert sign(3) == 1


def test_same():
    assert sign(-5) == -1
    assert sign(0) == 1


def test_weak():
    sign(-1)
'''


@pytest.fixture
def mini_repo(tmp_path):
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    for package in ("swingbot", "tests"):
        (tmp_path / package).mkdir()
        (tmp_path / package / "__init__.py").write_text("")
    (tmp_path / "swingbot" / "m.py").write_text(E2E_MODULE)
    (tmp_path / "tests" / "test_m.py").write_text(E2E_TESTS)
    return tmp_path


@pytest.mark.slow
@pytest.mark.parametrize("deleted, survivor, verdict", [
    ("tests/test_m.py::test_strict", "tests/test_m.py::test_same", "pass"),
    ("tests/test_m.py::test_strict", "tests/test_m.py::test_weak", "fail"),
    ("tests/test_m.py::test_weak", "tests/test_m.py::test_strict", "unprovable"),
], ids=["survivor-kills", "survivor-blind", "deleted-blind"])
def test_mutate_pair_end_to_end_with_real_pytest_runs(mini_repo, deleted, survivor, verdict):
    """Real subprocess runs: proves the overlay shadows the package (else every verdict is unprovable)."""
    result = mutate.mutate_pair(deleted, survivor, lines_fp("swingbot/m.py", [1, 2, 3, 4]), repo=mini_repo)
    assert result.verdict == verdict, result
    assert (mini_repo / "swingbot" / "m.py").read_text() == E2E_MODULE


def test_cli_mutate_reads_the_deleted_tests_footprint_and_maps_the_verdict(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(collect, "AUDIT_DIR", tmp_path)
    assert test_audit.main(["mutate", "a", "b", "--suite", "no-such-suite"]) == 2
    assert test_audit.main(["mutate", "a", "b", "--suite", "config"]) == 2  # no coverage collected yet
    rel = "swingbot/_v268_mutate_fixture.py"  # never created: only its path is recorded
    data = coverage.CoverageData(basename=str(tmp_path / "config.coverage"))
    data.set_context("tests/x/test_c.py::test_old[case-1]|run")
    data.add_arcs({str(REPO / rel): {(-1, 1), (1, 2)}})
    data.write()
    seen, verdicts = [], ["pass", "fail", "unprovable"]

    def fake_pair(deleted, survivor, fp, repo=None):
        seen.append((deleted, survivor, fp))
        return mutate.MutateResult(verdicts.pop(0), 1, 1, [Mutant(rel, 2, "compare")])
    monkeypatch.setattr(mutate, "mutate_pair", fake_pair)
    argv = ["mutate", "tests/x/test_c.py::test_old[case-1]", "tests/x/test_c.py::test_new", "--suite", "config"]
    assert [test_audit.main(argv) for _ in range(3)] == [0, 1, 2]
    deleted, survivor, fp = seen[0]
    assert (deleted, survivor) == ("tests/x/test_c.py::test_old", "tests/x/test_c.py::test_new")
    assert fp.lines == {(rel, 1), (rel, 2)}
    out = capsys.readouterr().out
    assert f"mutant {rel}:2 compare" in out and "UNPROVABLE: counting=1 killed=1" in out
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_mutate.py`
Expected: FAIL — the V268-12 tests pass; the new ones fail with `AttributeError: module 'testaudit.mutate' has no attribute 'node_passes'` / `'mutate_pair'` and `invalid choice: 'mutate'`.

- [ ] **Step 3: Add the runner side to `mutate.py`**

In `scripts/dev/testaudit/mutate.py`, replace the import block (from `import ast` to `from testaudit.footprint import Footprint`) with:

```python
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
```

Below `_RECORD = "mutated.txt"` add `_TIMEOUT = 900  # seconds per pytest run; a hanging mutant counts as a failing test`, and below the `Mutant` dataclass add:

```python
@dataclass
class MutateResult:
    verdict: str  # "pass" | "fail" | "unprovable"
    counting: int
    killed: int
    mutants: list[Mutant] = field(default_factory=list)
```

Append to the end of the file:

```python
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
```

- [ ] **Step 4: Add the `mutate` subcommand**

In `scripts/dev/test_audit.py`, change the import line to `from testaudit import collect, footprint, gate_run, inventory, mutate, protect, report  # noqa: E402`, and add above `build_parser()`:

```python
_MUTATE_EXIT = {"pass": 0, "fail": 1}


def _cmd_mutate(args: argparse.Namespace) -> int:
    if _unknown_suites([args.suite]):
        return 2
    cov = collect.suite_file(args.suite, ".coverage")
    if not cov.is_file():
        print(f"no {cov}: run `python scripts/dev/test_audit.py collect {args.suite}` first")
        return 2
    deleted = footprint.context_nodeid(args.deleted) or args.deleted
    fp = footprint.load_footprints(cov).get(deleted, footprint.EMPTY)
    result = mutate.mutate_pair(deleted, args.survivor, fp)
    for m in result.mutants:
        print(f"mutant {m.path}:{m.line} {m.operator}")
    print(f"{result.verdict.upper()}: counting={result.counting} killed={result.killed}")
    return _MUTATE_EXIT.get(result.verdict, 2)


def _add_mutate(sub) -> None:
    p = sub.add_parser("mutate", help="mutation spot-check of a DUP/SUBSUMED deletion against its survivor")
    p.add_argument("deleted", help="node id of the test to delete")
    p.add_argument("survivor", help="node id of the test that stays")
    p.add_argument("--suite", required=True, help="suite whose .test-audit/<suite>.coverage holds the footprint")
    p.set_defaults(func=_cmd_mutate)
```

In `build_parser()`, after `_add_coverage_diff(sub)`, add `    _add_mutate(sub)`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_mutate.py`
Expected: PASS, `0 failed` (the three slow end-to-end cases run too: `file` does not filter markers; about half a minute). If `survivor-kills` comes back `unprovable`, the overlay is not shadowing the package: stop and report, do not loosen the test.

Then the other CLI tests, each `0 failed`: `python scripts/dev/testrun.py file tests/dev/test_audit_gate_cli.py`, `... file tests/dev/test_audit_report.py`, `... file tests/dev/test_audit_collect.py`, `... file tests/dev/test_audit_inventory.py`. `python scripts/dev/complexity_gate.py` exits 0.

- [ ] **Step 6: Commit**

```bash
git add scripts/dev/testaudit/mutate.py scripts/dev/test_audit.py tests/dev/test_audit_mutate.py
git commit -m "test(audit): v268 mutation runner, pair verdict and the mutate CLI (V268-12b)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

