# v268 — Test consolidation, part 5: Phase 2 batches for the backtesting group (planning in part 5b)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-07-v268-test-consolidation-design.md](../specs/2026-12-07-v268-test-consolidation-design.md)
**Index:** [2026-12-07-v268-test-consolidation_0-index.md](2026-12-07-v268-test-consolidation_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Tasks V268-17..V268-20: one task per bucket for the **backtesting** group = suites `backtesting-arms`, `backtesting-a-k`, `backtesting-l-z`, `backtesting-scenarios` (V268-17 PARAM, V268-18 CONTRACT, V268-19 DUP/SUBSUMED, V268-20 fixtures). The **planning** group (suites `planning`, `planning-plans`; V268-21..V268-24, same buckets) is in `_5b-planning.md`, split off at the line cap; the decisions below bind it too. These are a per-group template: **the controller dispatches the groups in the order of the Phase 2 table in the spec's `## Results`** (V268-13, refreshed by V268-15), not in ledger order. Inside a group the bucket order is fixed (PARAM → CONTRACT → DUP/SUBSUMED → fixtures). Every task needs V268-15 (Phase 1 done); CONTRACT tasks also need V268-16. The two groups share no suite and may run as a pair; both append to `tests/.audit-keep.toml` and may touch `tests/suites.toml` and `scripts/dev/complexity_baseline.json`, so the second to commit rebases on the first. All work runs in the worktree `.claude/worktrees/v268-test-consolidation`; every path and command below is relative to that worktree's root. Commits carry author and committer `caominhgiahuy@gmail.com`.

Python listings below separate top-level definitions with one blank line to keep this file compact; write them to disk with PEP 8's two.

Parts 1–4 give these pieces (do not redefine them): `testaudit` (`REPO`, `AUDIT_DIR`, `KEEP_FILE`; importing it puts `scripts/dev` on `sys.path`); `report.load_analysis()`, `report.analyse`; `buckets.Candidate(bucket, suite, nodeids, survivor, removable, detail)` (`PARAM` detail `shape <hash> in <files>`; `CONTRACT` detail `shape <hash> across <n> classes/modules` or `name <test name> across <n> classes/modules`; `DUP`/`SUBSUMED` carry a `survivor`); `shapes.records_for_suite`; `collect.suite_file(suite, suffix)`, `collect.load_test_ids(path)`; `tests._contracts.registry_params`, `assert_registry_complete` (V268-16); the CLI `scripts/dev/test_audit.py`: `analyse [suite ...]`, `report [--top N]`, `collect <suite> --force`, `skips <suite>`, `gate <suite> --before .test-audit/<suite>.coverage --promote` (prints `GATE PASS`/`GATE FAIL`), `mutate <deleted> <survivor> --suite <suite>` (prints `PASS|FAIL|UNPROVABLE: counting=n killed=m`; exit 0/1/2), `inventory --check`.

Decisions this part fixes (beyond the index contracts):

- **A batch is one suite's candidates of one bucket, at most 10 candidates**, taken in report order (largest `removable` first); a suite with more is cut into several batches, each its own gate and commit. A fixture batch is one target `conftest.py` with up to 5 moved fixtures or builders; it is gated in every suite with a test file under that `conftest.py`'s directory.
- **Analysis is refreshed before every batch**: `python scripts/dev/test_audit.py analyse <suite>` (AST plus the promoted coverage; no test run). A promoted gate changes the suite's node ids and footprints, so a list printed before the previous batch is stale.
- **A stale collection is re-taken first**: when a suite's `.test-audit/<suite>.tests.json` differs from today's static node ids for a reason other than this plan's own batches (another plan landed tests), run `collect <suite> --force` and `skips <suite>` through the `test-runner` agent before the batch (the index's cross-plan rule). `baseline/` is never re-taken.
- **Edits never cross a group's boundary**, and a merge that moves tests from suite A into a file of suite B gates **B first** (`--promote`), then A: A's gate unions the other suites' stored coverage, so it only sees the merged test once B's after-run is promoted. Both gates pass before the one commit.
- **DB suites**: a suite whose `.skips.json` has `local != ci` reaches the local Postgres; run `/replicate-prod-db` once before the task's first gate run of such a suite.
- **`mutate` runs before any DUP/SUBSUMED edit** (it executes the deleted test and its survivor under mutants), by the implementer, not the `test-runner` agent: it runs single node ids, never a suite.
- **Results**: every task appends its rows to the spec's `## Results` → `### Phase 2 — batches` table (created by whichever Phase 2 task runs first), committed with the task's last batch. V268-50 sums them.
- **No candidates**: a bucket whose section lists nothing for any suite of the group gets `V268-<n>: no candidates` in `.superpowers/sdd/progress.md` and no commit.

# Phase 2 — Backtesting and planning groups

### Task V268-17: Backtesting group: PARAM (`backtesting-arms`, `backtesting-a-k`, `backtesting-l-z`, `backtesting-scenarios`)

**Model:** sonnet — mechanical merges of tests that differ only in literals, each checked by a scripted gate; the keep rules below cover the judgement calls.

**Files:**
- Modify: the test files under `tests/backtesting/` named by the group's `PARAM` candidates (which files is decided by Step 3, not in advance)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not merged, reason each)
- Modify: `tests/suites.toml` (only when a suite path stops matching any file)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/msg-<suite>-param-<k>.txt`

**Interfaces:**
- Consumes: `report.load_analysis` (V268-9); `collect.suite_file`, `collect.load_test_ids` (V268-6); `shapes.records_for_suite` (V268-2); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; `suites.problems`, `suites.count_tests`; the promoted `.test-audit/<suite>.coverage`/`.tests.json`/`.skips.json` from Phase 1.
- Produces: the four backtesting suites with no `PARAM` candidate outside `[keep]`; their working `.test-audit/` state promoted per batch (V268-18 gates against it); rows in `### Phase 2 — batches`.

- [ ] **Step 1: Check the preconditions and write the list helper**

```bash
git log --oneline -n 60 | grep -E "\(V268-15\)" | head -3
python scripts/dev/test_audit.py inventory --check
```

Expected: at least one V268-15 commit (or a `V268-15: no candidates` line in `tail -n 40 .superpowers/sdd/progress.md`); `--check` exits 0. Otherwise stop and report.

Create `.test-audit/phase2_list.py` (gitignored scratch; other Phase 2 tasks write the same file, overwrite it):

```python
"""v268 Phase 2: list one bucket's candidates for a suite group, flag stale collections.

Usage: python .test-audit/phase2_list.py <BUCKET> <suite> [<suite> ...]
"""
import sys

sys.path.insert(0, "scripts/dev")
import suites  # noqa: E402
from testaudit import report  # noqa: E402
from testaudit.collect import load_test_ids, suite_file  # noqa: E402
from testaudit.shapes import records_for_suite  # noqa: E402


def stale(suite: str) -> bool:
    saved = set(load_test_ids(suite_file(suite, ".tests.json")))
    return saved != {r.nodeid for r in records_for_suite(suite)}


def main(bucket: str, group: list[str]) -> None:
    analysis = report.load_analysis()
    for suite in group:
        cands = [c for c in analysis.get(suite, []) if c.bucket == bucket]
        skips = suite_file(suite, ".skips.json").read_text(encoding="utf-8").strip()
        funcs = suites.count_tests(suites.paths_for(suite))
        print(f"== {suite}: {len(cands)} {bucket} candidate(s), {sum(c.removable for c in cands)} removable;"
              f" functions {funcs}; skips {skips}; {'STALE' if stale(suite) else 'fresh'}")
        for i, c in enumerate(cands, 1):
            print(f"{i:3} removable={c.removable} survivor={c.survivor or '-'} | {c.detail}")
            for nodeid in c.nodeids:
                print(f"      {nodeid}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
```

Run:

```bash
python scripts/dev/test_audit.py analyse backtesting-arms backtesting-a-k backtesting-l-z backtesting-scenarios
python .test-audit/phase2_list.py PARAM backtesting-arms backtesting-a-k backtesting-l-z backtesting-scenarios
```

Expected: one `==` line per suite. A suite marked `STALE` (its test list changed outside this plan's batches) is re-collected first: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect <suite> --force && python scripts/dev/test_audit.py skips <suite>`, then re-run both commands above. A suite whose `skips` shows `local` ≠ `ci` reaches the local Postgres: run `/replicate-prod-db` once before its first gate (Step 5). Every suite at `0 PARAM candidate(s)`: append `V268-17: no candidates` to `.superpowers/sdd/progress.md` and stop (no commit).

Work suite by suite in the printed order; a batch is at most 10 candidates of one suite, in the printed order. Note each suite's `functions` number before its first batch.

- [ ] **Step 2: Refresh the batch's list**

Before every batch (the previous batch's `--promote` changed node ids and footprints):

```bash
python scripts/dev/test_audit.py analyse <suite>
python .test-audit/phase2_list.py PARAM <suite>
```

Take the first (up to) 10 candidates. Read every member test in full before editing.

- [ ] **Step 3: Merge each candidate into one parametrised test**

A `PARAM` candidate's members have the same shape hash: the same calls, attributes, fixtures and helpers, differing only in literals. For each candidate:

1. **Pick the home.** All members in one file: that file, at the first member's position. Members in two files: the file holding most members (tie: the file whose stem names the module under test). If the two files belong to different suites, the receiving suite is gated first in Step 5.
2. **Keep instead of merging** (add every member id to `[keep]` with the quoted reason) when: members sit in different classes whose `setup_method`/class fixtures differ (`"param: class setup differs"`); a member is already parametrised under different argnames (`"param: already parametrised with other argnames"`); the merge needs more than 6 argnames (`"param: <n> argnames; merged test unreadable"`); a member is `async def` and another is not (`"param: sync/async mix"`).
3. **Write the merged function.** Argnames are the literals that differ, named after their role; every case is a `pytest.param(..., id="<id>")`. The id is the member's name minus the members' common prefix (e.g. `test_clamp_rounds_half_down` → `rounds_half_down`), plus `-<plan id or bug>` when the member's docstring or name names one. A member's own marks (`skipif`, `slow`) move to `pytest.param(..., marks=...)`. The function's name is the members' common prefix with a trailing `_` removed, or the most general member's name when that prefix is too short to read (`test_`); it must not clash with a name already in the file. Its docstring lists every merged member with the first line of that member's docstring (provenance, spec §2). Members already parametrised under the same argnames: their cases join the list, ids unchanged.
4. **Delete the members**, then any import or module constant only they used.

Illustration (the names are not repo symbols; the shape is what to write):

```python
# before: tests/backtesting/test_example_knob.py
def test_clamp_rounds_half_down():
    """v104: a half-cent rounds toward the stop."""
    assert clamp_price(10.005, tick=0.01) == 10.0


def test_clamp_rounds_up_above_half():
    assert clamp_price(10.007, tick=0.01) == 10.01


# after
@pytest.mark.parametrize(("price", "expected"), [
    pytest.param(10.005, 10.0, id="rounds_half_down-v104"),
    pytest.param(10.007, 10.01, id="rounds_up_above_half"),
])
def test_clamp_rounds(price, expected):
    """Merged (v268) from test_clamp_rounds_half_down (v104: a half-cent rounds
    toward the stop) and test_clamp_rounds_up_above_half."""
    assert clamp_price(price, tick=0.01) == expected
```

After the batch's edits, read off the new case ids:

```bash
python -m pytest -o addopts= -p no:cacheprovider --collect-only -q <each edited file> | grep "::<merged name>\["
python scripts/dev/testrun.py file <each edited file>
```

Expected: one collected case per former member; every edited file `0 failed`, `0 xfailed`. Write one commit line per member into `.test-audit/msg-<suite>-param-<k>.txt` (`k` = batch number): `<old node id> -> <file>::<merged name>[<id>]`.

- [ ] **Step 4: Manifest and complexity**

```bash
python -c "import sys; sys.path.insert(0, 'scripts/dev'); import suites; print(suites.problems() or 'manifest sound')"
python scripts/dev/complexity_gate.py --update
```

Expected: `manifest sound` (a merge deletes functions, never whole files, so no `tests/suites.toml` edit is expected; a `matches nothing` problem means a file emptied: remove that path from its suite in `tests/suites.toml`, never raise `max_tests`). `--update` only drops entries. No file was deleted or moved, so gate step 5's reference sweep has nothing to check unless Step 3 emptied a file: then `git grep -n -e "<path>" -e "<stem>" -- scripts tests .claude .github docs ':!docs/superpowers' README.md AGENTS.md CLAUDE.md` and fix every hit.

- [ ] **Step 5: Gate the batch (gate steps 1, 4)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate <suite> --before .test-audit/<suite>.coverage --promote
```

and ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line. A batch that moved tests into a file of another suite gates that receiving suite first, then `<suite>`. Then, yourself:

```bash
python scripts/dev/testrun.py suite <suite>
python scripts/dev/testrun.py suites
python scripts/dev/testrun.py file tests/dev/test_suites.py
```

Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed`; its function count lower than before the batch (by the candidates' `removable` sum minus kept ones); `tests/dev/test_suites.py` `0 failed`.

**On any failure**, restore the batch's last green state and keep the candidate that caused it:

```bash
git checkout HEAD -- <every path this batch edited>
```

add the candidate's member ids to `[keep]` with `"gate: <first failing message>"` (e.g. `"gate: lost swingbot/core/backtesting/folds.py:88"`), redo Steps 3–5 for the batch's other candidates, and if none remain commit only the `[keep]` lines (`test(v268): keep <suite> PARAM candidates the gate refused (V268-17)`). The gate promotes only on a pass, so `.test-audit/<suite>.coverage` is still the pre-batch state.

- [ ] **Step 6: Commit the batch (gate step 2)**

Finish `.test-audit/msg-<suite>-param-<k>.txt`: first line `test(v268): parametrise <n> test groups in <suite> (V268-17)`, a blank line, the commit lines from Step 3, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-<suite>-param-<k>.txt
echo "V268-17 <suite> batch <k>: merged <m> groups (-<r> functions), kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py` or `.test-audit/`. Repeat Steps 2–6 until every suite of the group lists `0 PARAM candidate(s)` outside `[keep]`.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python scripts/dev/test_audit.py analyse backtesting-arms backtesting-a-k backtesting-l-z backtesting-scenarios
python .test-audit/phase2_list.py PARAM backtesting-arms backtesting-a-k backtesting-l-z backtesting-scenarios
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 PARAM candidate(s)` for every suite; `--check` exits 0 (a `MISSING` id means a protected test was edited away: restore it from the last commit that had it and report).

In the spec's `## Results`, under `### Phase 2 — batches` (add the heading and table header if no Phase 2 task has yet), append one row per suite that had candidates:

```markdown
### Phase 2 — batches

| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |
|---|---|---|---|---|---|---|---|
| V268-17 | <suite> | PARAM | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |
```

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 backtesting PARAM results (V268-17)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-18: Backtesting group: CONTRACT

**Model:** sonnet — moves one test body per contract into a shared base class with a builder per implementation; the decision rules (genuine contract, registry or not, host file) are fixed below.

**Files:**
- Create: `tests/_contracts/<feature>_contract.py`, one per accepted candidate (`<feature>` chosen in Step 3)
- Modify: the test files under `tests/backtesting/` holding the candidates' members (members deleted; the host file gains the `Test<Feature>Contract` class)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not merged, reason each)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/msg-<suite>-contract-<k>.txt`

**Interfaces:**
- Consumes: `tests._contracts.registry_params(names) -> list`, `tests._contracts.assert_registry_complete(registry, covered, *, what)` (V268-16); `report.load_analysis` (V268-9); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; the working `.test-audit/` state V268-17 promoted.
- Produces: `tests/_contracts/<feature>_contract.py` modules (base class `<Feature>Contract`, never named `Test*`); the four backtesting suites with no `CONTRACT` candidate outside `[keep]`; promoted `.test-audit/` state for V268-19; rows in `### Phase 2 — batches`.

- [ ] **Step 1: Check the preconditions and the list helper**

```bash
git log --oneline -n 80 | grep -E "\(V268-1[56]\)" | head -4
test -f tests/_contracts/__init__.py && echo "contracts package present"
grep -n "V268-17" .superpowers/sdd/progress.md | tail -n 3
python scripts/dev/test_audit.py inventory --check
```

Expected: V268-15 and V268-16 commits; `contracts package present`; V268-17 finished (its Results commit or `V268-17: no candidates`); `--check` exits 0. Otherwise stop and report (bucket order: PARAM before CONTRACT).

If `.test-audit/phase2_list.py` is missing, create it (the same file every Phase 2 task uses):

```python
"""v268 Phase 2: list one bucket's candidates for a suite group, flag stale collections.

Usage: python .test-audit/phase2_list.py <BUCKET> <suite> [<suite> ...]
"""
import sys

sys.path.insert(0, "scripts/dev")
import suites  # noqa: E402
from testaudit import report  # noqa: E402
from testaudit.collect import load_test_ids, suite_file  # noqa: E402
from testaudit.shapes import records_for_suite  # noqa: E402


def stale(suite: str) -> bool:
    saved = set(load_test_ids(suite_file(suite, ".tests.json")))
    return saved != {r.nodeid for r in records_for_suite(suite)}


def main(bucket: str, group: list[str]) -> None:
    analysis = report.load_analysis()
    for suite in group:
        cands = [c for c in analysis.get(suite, []) if c.bucket == bucket]
        skips = suite_file(suite, ".skips.json").read_text(encoding="utf-8").strip()
        funcs = suites.count_tests(suites.paths_for(suite))
        print(f"== {suite}: {len(cands)} {bucket} candidate(s), {sum(c.removable for c in cands)} removable;"
              f" functions {funcs}; skips {skips}; {'STALE' if stale(suite) else 'fresh'}")
        for i, c in enumerate(cands, 1):
            print(f"{i:3} removable={c.removable} survivor={c.survivor or '-'} | {c.detail}")
            for nodeid in c.nodeids:
                print(f"      {nodeid}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
```

```bash
python scripts/dev/test_audit.py analyse backtesting-arms backtesting-a-k backtesting-l-z backtesting-scenarios
python .test-audit/phase2_list.py CONTRACT backtesting-arms backtesting-a-k backtesting-l-z backtesting-scenarios
```

Expected: one `==` line per suite. `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect <suite> --force && python scripts/dev/test_audit.py skips <suite>`, then re-run both commands. `skips` with `local` ≠ `ci`: run `/replicate-prod-db` once before that suite's first gate. Every suite at `0 CONTRACT candidate(s)`: append `V268-18: no candidates` to `.superpowers/sdd/progress.md` and stop. Note each suite's `functions` number before its first batch.

- [ ] **Step 2: Refresh the batch's list**

Before every batch: `python scripts/dev/test_audit.py analyse <suite>` then `python .test-audit/phase2_list.py CONTRACT <suite>`. Take the first (up to) 10 candidates and read every member in full, plus the production module each one imports.

- [ ] **Step 3: Decide each candidate**

A `CONTRACT` candidate is one shape (`shape <hash> across <n> classes/modules`) or one test name sharing a repo import (`name <test> across <n> ...`) in three or more owners (file + class) of one suite. For each:

1. **Is it one contract?** Yes when every member checks the same promise of a different implementation of one interface (engines, arms, writers, replays sharing a base or protocol). No when the members share only a name or a helper and test unrelated behaviour: add every member id to `[keep]` with `"contract: name coincidence, unrelated behaviour"`. Also keep (`"contract: per-implementation setup beyond one builder"`) when building each implementation needs more than one expression plus `tmp_path`/`monkeypatch`.
2. **Feature name**: the interface's name in snake case (`fold_writer`, `replay_engine`); the module is `tests/_contracts/<feature>_contract.py`, the base class `<Feature>Contract` (never `Test*`, so pytest collects it only where subclassed). One module may hold several candidates' tests when they share the interface.
3. **Registry or not**: `git grep -n -E "^[A-Z_]*(REGISTRY|ENGINES|ARMS|WRITERS|STRATEGIES|MODULES)[A-Z_]* *[:=]" -- <directory of the members' shared import>`. A dict or tuple naming the implementations is the registry: **one host file** (the registry's natural test file in the same suite) runs every implementation, its parameter list derived from the registry, plus a completeness test. No registry: **each member's file** subclasses the base and gives its own implementation, `registry_params(["<name>"])` putting the name in the id.
4. **Provenance**: the base class's docstring lists every merged member (`<file>::<name>`) with the first line of its docstring (bug, plan id or reason).

Illustration (the names are not repo symbols; the shape is what to write):

```python
# tests/_contracts/fold_writer_contract.py
"""Shared contract: every fold writer (v268 CONTRACT bucket)."""
from __future__ import annotations


class FoldWriterContract:
    """Run by a Test* subclass that provides the ``impl`` fixture.

    Merged (v268) from tests/backtesting/test_csv_writer.py::test_round_trip
    (v88: header row written once), tests/backtesting/test_jsonl_writer.py::test_round_trip,
    tests/backtesting/test_pg_writer.py::test_round_trip.
    """

    def test_round_trip(self, impl):
        impl.write([{"fold": 1, "exp_r": 0.25}])
        assert impl.read() == [{"fold": 1, "exp_r": 0.25}]
```

Registry host (in the registry's test file):

```python
import pytest

from swingbot.core.backtesting.example_writers import WRITERS, CsvWriter, JsonlWriter, PgWriter
from tests._contracts import assert_registry_complete, registry_params
from tests._contracts.fold_writer_contract import FoldWriterContract

BUILDERS = {
    "csv": lambda tmp: CsvWriter(tmp / "folds.csv"),
    "jsonl": lambda tmp: JsonlWriter(tmp / "folds.jsonl"),
    "pg": lambda tmp: PgWriter(table="folds_test"),
}


class TestFoldWriterContract(FoldWriterContract):
    @pytest.fixture(params=registry_params(WRITERS))
    def impl(self, request, tmp_path):
        return BUILDERS[request.param](tmp_path)


def test_fold_writer_contract_covers_the_registry():
    assert_registry_complete(WRITERS, BUILDERS, what="fold writers")
```

No registry (in each member's file, its own implementation):

```python
class TestFoldWriterContract(FoldWriterContract):
    @pytest.fixture(params=registry_params(["csv"]))
    def impl(self, request, tmp_path):
        return CsvWriter(tmp_path / "folds.csv")
```

Then delete the members from their files, and any import or helper only they used. Member code that is specific to one implementation stays in that implementation's file as its own test.

After the edits:

```bash
python -m pytest -o addopts= -p no:cacheprovider --collect-only -q <each edited file> | grep "Contract::"
python scripts/dev/testrun.py file <each edited file>
python scripts/dev/testrun.py file tests/dev/test_contracts_pkg.py
```

Expected: one collected case per former member, each id naming its implementation (`...::TestFoldWriterContract::test_round_trip[csv]`); every file `0 failed`, `0 xfailed`. Write one commit line per member into `.test-audit/msg-<suite>-contract-<k>.txt`: `<old node id> -> <host file>::Test<Feature>Contract::<test>[<impl>]`.

- [ ] **Step 4: Manifest and complexity**

```bash
python -c "import sys; sys.path.insert(0, 'scripts/dev'); import suites; print(suites.problems() or 'manifest sound')"
python scripts/dev/complexity_gate.py --update
```

Expected: `manifest sound` (`tests/_contracts/` holds no `test_*.py`, so it needs no suite row). `--update` only drops entries; a new contract method at complexity ≥ 15 fails `python scripts/dev/complexity_gate.py`: split it into helpers. A member file left with no test is deleted (`git rm`) only after `git grep -n -e "<path>" -e "<stem>" -- scripts tests .claude .github docs ':!docs/superpowers' README.md AGENTS.md CLAUDE.md` is clean or every hit is fixed in this batch.

- [ ] **Step 5: Gate the batch (gate steps 1, 4, 5)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate <suite> --before .test-audit/<suite>.coverage --promote
```

and ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line. (The gate lists tests statically, so the moved members count as vanished; their lines must be covered by the contract cases the suite now runs.) Then, yourself:

```bash
python scripts/dev/testrun.py suite <suite>
python scripts/dev/testrun.py suites
python scripts/dev/testrun.py file tests/dev/test_suites.py
```

Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed`; its function count lower than before the batch (contract methods under `tests/_contracts/` are not counted; a completeness test adds one).

**On any failure**: `git checkout HEAD -- <every path this batch edited>` and `git clean -f tests/_contracts/<each new module>`, add the candidate's member ids to `[keep]` with `"gate: <first failing message>"`, redo Steps 3–5 for the batch's other candidates, and if none remain commit only the `[keep]` lines (`test(v268): keep <suite> CONTRACT candidates the gate refused (V268-18)`).

- [ ] **Step 6: Commit the batch (gate step 2)**

Finish `.test-audit/msg-<suite>-contract-<k>.txt`: first line `test(v268): <n> shared contracts in <suite> (V268-18)`, a blank line, the commit lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-<suite>-contract-<k>.txt
echo "V268-18 <suite> batch <k>: <m> contracts (-<r> functions), kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py` or `.test-audit/`. Repeat Steps 2–6 until every suite lists `0 CONTRACT candidate(s)` outside `[keep]`.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python scripts/dev/test_audit.py analyse backtesting-arms backtesting-a-k backtesting-l-z backtesting-scenarios
python .test-audit/phase2_list.py CONTRACT backtesting-arms backtesting-a-k backtesting-l-z backtesting-scenarios
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 CONTRACT candidate(s)` per suite; `--check` exits 0. Under `## Results` → `### Phase 2 — batches` (add heading and the header row `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` plus `|---|---|---|---|---|---|---|---|` if absent), append one row per suite that had candidates: `| V268-18 | <suite> | CONTRACT | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |`, and below the table one line per new module: `` `tests/_contracts/<feature>_contract.py` — <n> implementations, registry `<dotted name>` or "none" ``.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 backtesting CONTRACT results (V268-18)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-19: Backtesting group: DUP/SUBSUMED

**Model:** sonnet — each deletion is decided by reading two tests against fixed rules and proven by the mutation spot-check and the gate; no design calls.

**Files:**
- Modify: the test files under `tests/backtesting/` holding the group's `DUP`/`SUBSUMED` candidates (deleted tests removed; survivors gain any assertion only the deleted copy had)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not deleted, reason each)
- Modify: `tests/suites.toml` (only when a suite path stops matching any file)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/msg-<suite>-dup-<k>.txt`

**Interfaces:**
- Consumes: CLI `mutate <deleted> <survivor> --suite <suite>` (V268-12b: prints `PASS|FAIL|UNPROVABLE: counting=n killed=m`, exit 0/1/2; reads the deleted test's footprint from `.test-audit/<suite>.coverage`); `report.load_analysis` (V268-9); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; the working `.test-audit/` state V268-18 promoted.
- Produces: the four backtesting suites with no `DUP`/`SUBSUMED` candidate outside `[keep]`; promoted `.test-audit/` state for V268-20; rows in `### Phase 2 — batches`.

- [ ] **Step 1: Check the preconditions and the list helper**

```bash
grep -n "V268-18" .superpowers/sdd/progress.md | tail -n 3
python scripts/dev/test_audit.py inventory --check
```

Expected: V268-18 finished (its Results commit or `V268-18: no candidates`); `--check` exits 0. Otherwise stop and report (bucket order: CONTRACT before DUP/SUBSUMED).

If `.test-audit/phase2_list.py` is missing, create it (the same file every Phase 2 task uses):

```python
"""v268 Phase 2: list one bucket's candidates for a suite group, flag stale collections.

Usage: python .test-audit/phase2_list.py <BUCKET> <suite> [<suite> ...]
"""
import sys

sys.path.insert(0, "scripts/dev")
import suites  # noqa: E402
from testaudit import report  # noqa: E402
from testaudit.collect import load_test_ids, suite_file  # noqa: E402
from testaudit.shapes import records_for_suite  # noqa: E402


def stale(suite: str) -> bool:
    saved = set(load_test_ids(suite_file(suite, ".tests.json")))
    return saved != {r.nodeid for r in records_for_suite(suite)}


def main(bucket: str, group: list[str]) -> None:
    analysis = report.load_analysis()
    for suite in group:
        cands = [c for c in analysis.get(suite, []) if c.bucket == bucket]
        skips = suite_file(suite, ".skips.json").read_text(encoding="utf-8").strip()
        funcs = suites.count_tests(suites.paths_for(suite))
        print(f"== {suite}: {len(cands)} {bucket} candidate(s), {sum(c.removable for c in cands)} removable;"
              f" functions {funcs}; skips {skips}; {'STALE' if stale(suite) else 'fresh'}")
        for i, c in enumerate(cands, 1):
            print(f"{i:3} removable={c.removable} survivor={c.survivor or '-'} | {c.detail}")
            for nodeid in c.nodeids:
                print(f"      {nodeid}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
```

```bash
G="backtesting-arms backtesting-a-k backtesting-l-z backtesting-scenarios"
python scripts/dev/test_audit.py analyse $G
python .test-audit/phase2_list.py DUP $G
python .test-audit/phase2_list.py SUBSUMED $G
```

Expected: one `==` line per suite and bucket. `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect <suite> --force && python scripts/dev/test_audit.py skips <suite>`, then re-run the three commands (a stale coverage file would make `mutate` read the wrong footprint). `skips` with `local` ≠ `ci`: run `/replicate-prod-db` once before that suite's first `mutate` (mutants run DB tests too). Both buckets at `0 candidate(s)` in every suite: append `V268-19: no candidates` to `.superpowers/sdd/progress.md` and stop. Note each suite's `functions` number before its first batch.

Per suite, `DUP` batches come first, then `SUBSUMED`; each batch is at most 10 candidates of one bucket.

- [ ] **Step 2: Refresh the batch's list**

Before every batch: `python scripts/dev/test_audit.py analyse <suite>` then `python .test-audit/phase2_list.py <DUP|SUBSUMED> <suite>`. Take the first (up to) 10 candidates; skip one whose survivor this batch already deletes (it reappears re-paired in the next batch). Read both tests of every pair in full.

- [ ] **Step 3: Decide each pair, prove it, then delete**

A `DUP` candidate's `nodeids` share the survivor's footprint, inputs and asserted outcomes; a `SUBSUMED` candidate's one test covers a strict subset of its survivor's footprint, with the same inputs, and the survivor's outcome set holds every one of its outcomes. For each deleted id `D` and its survivor `S`:

1. **DUP: keep the stronger copy.** Count each test's distinct `assert` statements. The tool picked `S` by natural home; when `D` has more distinct assertions than `S`, swap them (`D` survives, `S` is deleted); on a tie keep the tool's choice. Copy every assertion only the deleted copy has into the survivor, adapted to the survivor's variable names, and run the survivor alone: `python -m pytest -o addopts= -p no:cacheprovider -q "<S>"` must pass.
2. **SUBSUMED: same outcome, or keep.** `S` must assert the same thing on the same value: same call, same expected literal or tolerance. When it asserts a weaker form (`len(rows) > 0` against `len(rows) == 3`, `is not None` against an exact value), keep `D`: `[keep]` `"subsumed: survivor asserts a weaker form; narrow test gives the precise failure"`.
3. **Mutation spot-check (gate step 3)**, before any deletion:

   ```bash
   python scripts/dev/test_audit.py mutate "<D>" "<S>" --suite <suite>
   ```

   Exit 0 (`PASS`): delete `D`. Exit 1 (`FAIL`): keep `D`, `[keep]` `"mutate: FAIL counting=<n> killed=<m> against <S>"`. Exit 2 (`UNPROVABLE`): keep `D`, `[keep]` `"mutate: unprovable against <S>"`. Undo any assertion you copied into `S` in step 1 when `D` is kept.
4. **Provenance**: when `D`'s name or docstring names a bug or plan id, add a line to `S`'s docstring: `Also covers (v268, merged from <D's name>): <D's first docstring line>.`
5. **Delete `D`**, then any import, fixture or constant only it used.

Record per pair, in `.test-audit/msg-<suite>-dup-<k>.txt`: `<D> -> <S>  (mutate PASS counting=<n> killed=<m>)`. A survivor that is parametrised is named with its case ids collapsed: `<S>[*]`.

```bash
python scripts/dev/testrun.py file <each edited file>
```

Expected: `0 failed`, `0 xfailed`.

- [ ] **Step 4: Manifest, references and complexity**

```bash
python -c "import sys; sys.path.insert(0, 'scripts/dev'); import suites; print(suites.problems() or 'manifest sound')"
python scripts/dev/complexity_gate.py --update
```

Expected: `manifest sound`. A file left with no test after the batch is deleted (`git rm <path>`) only after `git grep -n -e "<path>" -e "<stem>" -- scripts tests .claude .github docs ':!docs/superpowers' README.md AGENTS.md CLAUDE.md` is clean or every hit is fixed in this batch (a `DATA_READERS` row in `scripts/dev/select_tests.py` loses the target; `tests/dev/test_select_tests.py` cases naming the file point at the survivor's file); then a `matches nothing` problem removes that path from its suite in `tests/suites.toml` (never raise `max_tests`). `--update` only drops entries.

- [ ] **Step 5: Gate the batch (gate steps 1, 4, 5)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate <suite> --before .test-audit/<suite>.coverage --promote
```

and ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line. Then, yourself:

```bash
python scripts/dev/testrun.py suite <suite>
python scripts/dev/testrun.py suites
python scripts/dev/testrun.py file tests/dev/test_suites.py
```

plus `python scripts/dev/testrun.py file tests/dev/test_select_tests.py` when Step 4 touched `select_tests.py`. Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed`; its function count lower than before the batch by the number of deleted tests.

**On any failure**: `git checkout HEAD -- <every path this batch edited or deleted>`, add the pair's deleted id to `[keep]` with `"gate: <first failing message>"`, redo Steps 3–5 for the batch's other pairs (their `mutate` verdicts stand), and if none remain commit only the `[keep]` lines (`test(v268): keep <suite> DUP/SUBSUMED candidates the gate refused (V268-19)`).

- [ ] **Step 6: Commit the batch (gate step 2)**

Finish `.test-audit/msg-<suite>-dup-<k>.txt`: first line `test(v268): drop <n> duplicate/subsumed tests in <suite> (V268-19)`, a blank line, the pair lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/select_tests.py scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-<suite>-dup-<k>.txt
echo "V268-19 <suite> batch <k> (<DUP|SUBSUMED>): deleted <m>, kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py` or `.test-audit/`. Repeat Steps 2–6 until both buckets list `0 candidate(s)` in every suite outside `[keep]`.

- [ ] **Step 7: Record the task in `## Results`**

```bash
G="backtesting-arms backtesting-a-k backtesting-l-z backtesting-scenarios"
python scripts/dev/test_audit.py analyse $G
python .test-audit/phase2_list.py DUP $G
python .test-audit/phase2_list.py SUBSUMED $G
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 candidate(s)` for both buckets in every suite; `--check` exits 0. Under `## Results` → `### Phase 2 — batches` (add heading and the header row `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` plus `|---|---|---|---|---|---|---|---|` if absent), append one row per suite and bucket that had candidates: `| V268-19 | <suite> | DUP | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |` (and the `SUBSUMED` row), and below the table one line: `V268-19 mutate verdicts: <p> PASS, <f> FAIL, <u> UNPROVABLE`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 backtesting DUP/SUBSUMED results (V268-19)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-20: Backtesting group: fixtures to the narrowest shared `conftest.py`

**Model:** sonnet — a scripted scan finds setup copied into three or more files; each move follows fixed rules, including the fixture-shadowing check, and is gated in every suite under the new `conftest.py`.

**Files:**
- Create or modify: `tests/backtesting/conftest.py`, `tests/backtesting/arms/conftest.py`, `tests/backtesting/screen/conftest.py`, `tests/backtesting/instrument/conftest.py` (only the ones Step 2 names as a narrowest directory)
- Modify: the test files under `tests/backtesting/` whose copies move (copy deleted; tests calling a moved helper request its factory fixture instead)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/fixture_scan.py`, `.test-audit/msg-backtesting-fixtures-<k>.txt`

**Interfaces:**
- Consumes: `shapes.records_for_file(path, repo)` (V268-2: `TestRecord.nodeid`, `.markers`); `protect.load_keep()`, `protect.protection_reason(nodeid, markers, keep)` (V268-1); CLI `gate ... --promote`, `inventory --check`; the working `.test-audit/` state V268-19 promoted.
- Produces: shared fixtures and factory fixtures in the backtesting `conftest.py` files; promoted `.test-audit/` state; rows in `### Phase 2 — batches`. No `[keep]` entries (fixture groups are not report candidates).

- [ ] **Step 1: Check the preconditions**

```bash
grep -n "V268-19" .superpowers/sdd/progress.md | tail -n 3
python scripts/dev/test_audit.py inventory --check
ls tests/backtesting/conftest.py tests/backtesting/*/conftest.py 2>/dev/null || echo "no backtesting conftest yet"
```

Expected: V268-19 finished (its Results commit or `V268-19: no candidates`); `--check` exits 0. Otherwise stop and report (bucket order: fixtures last).

- [ ] **Step 2: Write and run the fixture scan**

Create `.test-audit/fixture_scan.py` (gitignored scratch; the planning task writes the same file):

```python
"""v268 Phase 2 fixtures: setup repeated in >= 3 test files (spec section 2, Fixtures).

Usage: python .test-audit/fixture_scan.py <dir> [<dir> ...]
Groups module-level fixtures and module-level helpers (names not starting with
"test") by arguments, decorators and body (docstring dropped, name ignored).
Files holding a protected test are left out: their setup is part of the guard.
Prints each group found in >= 3 files with the narrowest directory holding them.
"""
import ast
import hashlib
import os
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, "scripts/dev")
from testaudit import protect  # noqa: E402
from testaudit.shapes import records_for_file  # noqa: E402

REPO = Path.cwd()


def is_fixture(fn) -> bool:
    targets = [d.func if isinstance(d, ast.Call) else d for d in fn.decorator_list]
    return any(ast.unparse(t) in ("pytest.fixture", "fixture") for t in targets)


def body_key(fn) -> str:
    body = fn.body
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    parts = [ast.dump(fn.args), *map(ast.dump, fn.decorator_list), *map(ast.dump, body)]
    return hashlib.sha1("\n".join(parts).encode()).hexdigest()[:12]


def protected_file(path: Path, keep) -> bool:
    return any(protect.protection_reason(r.nodeid, r.markers, keep) for r in records_for_file(path, REPO))


def scan(dirs: list[str]) -> dict:
    keep = protect.load_keep()
    groups = defaultdict(list)
    for d in dirs:
        for path in sorted(Path(d).rglob("test_*.py")):
            if protected_file(path, keep):
                continue
            for fn in ast.parse(path.read_text(encoding="utf-8")).body:
                if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and not fn.name.startswith("test"):
                    kind = "fixture" if is_fixture(fn) else "helper"
                    groups[(kind, body_key(fn))].append((path.as_posix(), fn.lineno, fn.name))
    return groups


def main(dirs: list[str]) -> None:
    found = [(k, v) for k, v in scan(dirs).items() if len({p for p, _, _ in v}) >= 3]
    for (kind, key), sites in sorted(found, key=lambda kv: -len(kv[1])):
        files = sorted({p for p, _, _ in sites})
        narrow = Path(os.path.commonpath([str(Path(p).parent) for p in files])).as_posix()
        print(f"== {kind} {key}: {len(files)} files, names {sorted({n for _, _, n in sites})}, narrowest {narrow}")
        for path, line, name in sites:
            print(f"   {path}:{line} {name}")


if __name__ == "__main__":
    main(sys.argv[1:])
```

```bash
python .test-audit/fixture_scan.py tests/backtesting
```

Expected: zero or more `==` groups. No group: append `V268-20: no candidates` to `.superpowers/sdd/progress.md` and stop. Batch the groups by their `narrowest` directory (one batch = one target `<narrowest>/conftest.py`, up to 5 groups, most files first).

- [ ] **Step 3: Move each group of the batch**

Read every copy first; the scan matched bodies exactly, but check that each copy is used the same way.

1. **Shadowing check.** Pick the target name: the most common name in the group (a helper's factory fixture is the helper's name without a leading `_`, e.g. `_make_plan` → `make_plan`). Then:

   ```bash
   git grep -n -E "def <target name>\b" -- tests/conftest.py tests/backtesting
   git grep -l -w "<target name>" -- <narrowest dir>
   ```

   If any file under the narrowest directory uses `<target name>` without being one of the group's files, the new `conftest.py` fixture would replace whatever that file resolves today (a broader `conftest.py` fixture of that name, or a module of that name): pick another name (`<target name>_v268` is not allowed; use a descriptive one such as `make_fold_plan`) and re-run the check.
2. **Fixture group**: put one copy into `<narrowest>/conftest.py` under the target name (create the file with a module docstring `"""Shared fixtures for <narrowest>/ (v268: moved from <n> test files)."""` and `import pytest` plus the copy's imports). Delete every copy. In a file whose copy had another name, rename that parameter in each test requesting it.
3. **Helper group** (a plain function): move it into the `conftest.py` as a private module-level function, and add a factory fixture returning it:

   ```python
   def _make_plan(entry: float = 100.0, stop: float = 98.0, **overrides):
       ...  # the helper's body, unchanged


   @pytest.fixture
   def make_plan():
       """Factory (v268: moved from test_a.py, test_b.py, test_c.py)."""
       return _make_plan
   ```

   In each file, delete the copy, add `make_plan` to the parameters of every test (or fixture) calling it, and call `make_plan(...)`. A helper called at import time (inside a `parametrize` list or a module constant) or from a class's `setup_method` cannot take a fixture: leave every copy of that group in place and note `not moved: import-time use` for Step 7.
4. Remove any import a file no longer uses.

```bash
python scripts/dev/testrun.py file <each edited test file>
python -m py_compile <narrowest>/conftest.py
```

Expected: every edited file `0 failed`, `0 xfailed`. Write one line per group into `.test-audit/msg-backtesting-fixtures-<k>.txt`: `fixture <target name> -> <narrowest>/conftest.py (from <file>, <file>, <file>)`.

- [ ] **Step 4: Complexity and manifest**

```bash
python scripts/dev/complexity_gate.py --update
python scripts/dev/complexity_gate.py
python -c "import sys; sys.path.insert(0, 'scripts/dev'); import suites; print(suites.problems() or 'manifest sound')"
```

Expected: both gate runs exit 0 (a moved helper keeps its complexity; a new entry ≥ 15 is split into helpers); `manifest sound` (`conftest.py` is not a test file; no suite row changes).

- [ ] **Step 5: Gate the batch in every suite under the conftest (gate steps 1, 4)**

The suites under each target directory: `tests/backtesting/conftest.py` → all four (`backtesting-arms`, `backtesting-a-k`, `backtesting-l-z`, `backtesting-scenarios`); `tests/backtesting/{arms,instrument,screen}/conftest.py` → `backtesting-arms`. For each such suite in turn, dispatch the `test-runner` agent (one dispatch at a time) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate <suite> --before .test-audit/<suite>.coverage --promote
```

and ask for the messages and the final `GATE PASS`/`GATE FAIL` line. A suite with `.skips.json` `local` ≠ `ci` needs `/replicate-prod-db` first (once per task). Then, yourself, per suite:

```bash
python scripts/dev/testrun.py suite <suite>
python scripts/dev/testrun.py suites
```

Expected: `GATE PASS` in every suite (no test vanished; a rising skip count would show a fixture now failing to set up); each suite `0 failed`, `0 xfailed`; its function count unchanged (moves add or remove no `def test_`).

**On any failure**: `git checkout HEAD -- <every path this batch edited>` and `git clean -f <each new conftest.py>`, drop the group that caused it (note `not moved: gate <first failing message>` for Step 7), and redo Steps 3–5 for the rest of the batch.

- [ ] **Step 6: Commit the batch (gate step 2)**

Finish `.test-audit/msg-backtesting-fixtures-<k>.txt`: first line `test(v268): share <n> fixtures in <narrowest>/conftest.py (V268-20)`, a blank line, the group lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-backtesting-fixtures-<k>.txt
echo "V268-20 batch <k> (<narrowest>/conftest.py): moved <m> groups, not moved <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py` or `.test-audit/`. Repeat Steps 3–6 per batch, re-running `python .test-audit/fixture_scan.py tests/backtesting` before each.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python .test-audit/fixture_scan.py tests/backtesting
python scripts/dev/test_audit.py inventory --check
```

Expected: only groups noted `not moved` remain; `--check` exits 0. Under `## Results` → `### Phase 2 — batches` (add heading and the header row `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` plus `|---|---|---|---|---|---|---|---|` if absent), append `| V268-20 | backtesting (4 suites) | fixtures | <b> | unchanged | <m> groups moved | <q> not moved | <hash>..<hash> |`, and below the table one line per group not moved: `V268-20 not moved: <name> (<files>) — <reason>`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 backtesting fixtures results (V268-20)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

