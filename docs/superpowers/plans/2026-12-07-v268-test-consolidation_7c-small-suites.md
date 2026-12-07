# v268 — Test consolidation, part 7c: Phase 2 batches for the small suites

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-07-v268-test-consolidation-design.md](../specs/2026-12-07-v268-test-consolidation-design.md)
**Index:** [2026-12-07-v268-test-consolidation_0-index.md](2026-12-07-v268-test-consolidation_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Tasks V268-40 (PARAM then CONTRACT) and V268-40b (DUP/SUBSUMED then fixtures) for the small suites `config`, `infra`, `rollback`, `refresher`, `analysis-cache`, `live-api` (`dev-setup` is wholly protected and only checked). Split off from part 7 at the line cap, the same way as `_7b-market-storage-strategy.md`; V268-40 runs before V268-40b.

**Three headers bind these tasks: part 5's** (batch = at most 10 candidates of one suite and one bucket; analysis refreshed before every batch; stale collections re-taken; a merge into another suite gates the receiving suite first; `/replicate-prod-db` before the first gate of a suite with `local` ≠ `ci` skips; `mutate` before any DUP/SUBSUMED edit; rows in `## Results` → `### Phase 2 — batches`; no candidates → progress line, no commit), **part 6's** (imported names stay: `git grep -n -w "<name>" -- tests ':!<file>'` before deleting, renaming or moving any module-level name; helper modules that are not `test_*.py` are never edited; existing conftest fixtures keep their names and bodies) **and part 7's** (`_7-analytics-and-rest.md`: never into the root `tests/conftest.py`, a group whose narrowest directory is `tests` moves per directory or not at all; the listed helper modules and data directories are never edited; invariant-like members — `lookahead`, `look-ahead`, `future bar`, `later bars`, `truncat`, `parity`, `point-in-time` in the name or docstring — are kept with `"invariant-like: <word>; protect or clear in a V268-4 follow-up"`; the known-importers table). The controller dispatches this group by the Phase 2 order table in the spec's `## Results`; it shares no suite with any other group and may run beside one (the second to commit rebases on the first). V268-40 needs V268-15 and V268-16; V268-40b needs V268-40. All work runs in the worktree `.claude/worktrees/v268-test-consolidation`; every path and command below is relative to that worktree's root. Commits carry author and committer `caominhgiahuy@gmail.com`.

Python listings below separate top-level definitions with one blank line to keep this file compact; write them to disk with PEP 8's two.

# Phase 2 — Small suites

### Task V268-40: Small suites: PARAM + CONTRACT (`config`, `infra`, `rollback`, `refresher`, `analysis-cache`, `live-api`)

**Model:** sonnet — mechanical merges (literal-only differences into `parametrize`, one promise of several config keys, feed writers or refresher steps into a contract class), each proven by the scripted gate; the keep rules below cover the judgement calls.

The group (split from the ledger's all-bucket row; V268-40b does DUP/SUBSUMED + fixtures):

| suite | paths | note |
|---|---|---|
| `config` | `tests/test_*.py` | 119 functions; files `test_config_v<N>_*.py` per plan (the version goes into each case id) |
| `infra` | `tests/infra/` | 278 functions; helper `tests/infra/swallowed_probe.py` never edited |
| `rollback` | `tests/rollback/` | 159 functions; helper `tests/rollback/rollback_repo.py` never edited |
| `refresher` | `tests/refresher/`, `tests/admin_market/` | 104 functions; `tests/admin_market/conftest.py` imports `tests/admin/conftest.py` fixtures and is imported by `tests/admin_snapshots/` |
| `analysis-cache` | `tests/analysis_cache/` | 72 functions; its `conftest.py` re-exports `tests/scanning/conftest.py` fixtures; tests replay `tests/scanning/v245_golden_cases.py` |
| `live-api` | `tests/live_api/` | 54 functions; has a `conftest.py` |

`dev-setup` (`tests/hooks/`, `tests/dev/`) is wholly protected (`protect.PROTECTED_PREFIXES`): after Step 1, `python .test-audit/phase2_list.py PARAM dev-setup` (after `analyse dev-setup`) must show `0 candidate(s)`; a candidate there is a tool defect to report, never edited. Imported test modules: `tests/refresher/test_loop.py` (by `tests/db/`), `tests/admin_market/test_page_loads_never_fetch.py` and `tests/admin_market/conftest.py` (by `tests/admin_snapshots/`).

**Files:**
- Modify: the test files under `tests/test_*.py` (root), `tests/infra/`, `tests/rollback/`, `tests/refresher/`, `tests/admin_market/`, `tests/analysis_cache/` and `tests/live_api/` named by the suites' `PARAM` and `CONTRACT` candidates (decided in Steps 2–3)
- Create: `tests/_contracts/<feature>_contract.py`, one per accepted CONTRACT candidate
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not merged, reason each)
- Modify: `tests/suites.toml` (only if `suites.problems()` reports a path matching nothing; not expected)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/msg-<suite>-<param|contract>-<k>.txt`

**Interfaces:**
- Consumes: `report.load_analysis` (V268-9); `collect.suite_file`, `collect.load_test_ids` (V268-6); `shapes.records_for_suite` (V268-2); `tests._contracts.registry_params(names) -> list`, `tests._contracts.assert_registry_complete(registry, covered, *, what)` (V268-16); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; `suites.problems`, `suites.count_tests`, `suites.paths_for`; the promoted `.test-audit/<suite>.*` state from Phase 1.
- Produces: `config`, `infra`, `rollback`, `refresher`, `analysis-cache`, `live-api` with no `PARAM` or `CONTRACT` candidate outside `[keep]`; `tests/_contracts/<feature>_contract.py` modules (base `<Feature>Contract`, never `Test*`); promoted `.test-audit/` state per batch (V268-40b gates against it); rows in `### Phase 2 — batches`.

Order: Step 1; then, suite by suite (`config`, `infra`, `rollback`, `refresher`, `analysis-cache`, `live-api`) Step 2 → 4 → 5 → 6 per PARAM batch until none is left; then Step 3 → 4 → 5 → 6 per CONTRACT batch, again suite by suite; then Step 7.

- [ ] **Step 1: Check the preconditions and write the list helper**

```bash
git log --oneline -n 80 | grep -E "\(V268-1[56]\)" | head -4
test -f tests/_contracts/__init__.py && echo "contracts package present"
python scripts/dev/test_audit.py inventory --check
```

Expected: V268-15 and V268-16 commits (or `V268-15: no candidates` in `tail -n 40 .superpowers/sdd/progress.md`); `contracts package present`; `--check` exits 0. Otherwise stop and report.

Create `.test-audit/phase2_list.py` (gitignored scratch; every Phase 2 task writes this same file, overwrite it):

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
python scripts/dev/test_audit.py analyse config infra rollback refresher analysis-cache live-api
python .test-audit/phase2_list.py PARAM config infra rollback refresher analysis-cache live-api
python .test-audit/phase2_list.py CONTRACT config infra rollback refresher analysis-cache live-api
```

Expected: one `==` line per suite and bucket. A suite marked `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect <suite> --force && python scripts/dev/test_audit.py skips <suite>`, then re-run the commands. A suite whose `skips` has `local` ≠ `ci` reaches the local Postgres: run `/replicate-prod-db` once before that suite's the first gate. A suite and bucket at `0 candidate(s)`: append `V268-40 <suite> <PARAM|CONTRACT>: no candidates` to `.superpowers/sdd/progress.md` and skip it. Note each suite's `functions` number.


- [ ] **Step 2: PARAM — merge one batch of one suite into parametrised tests**

Refresh first (the previous batch's `--promote` changed node ids and footprints): `python scripts/dev/test_audit.py analyse <suite>` then `python .test-audit/phase2_list.py PARAM <suite>`. Take the first (up to) 10 candidates; read every member in full. A `PARAM` candidate's members share one shape hash: the same calls, attributes, fixtures and helpers, differing only in literals. For each:

1. **Imported-name check**: for every member, `git grep -n -w "<member name>" -- tests ':!<member file>'`. A hit importing it: `[keep]` every member id with `"param: imported by <importing file>"`.
2. **Keep instead of merging** (every member id into `[keep]`, quoted reason) when: a member is invariant-like (this part's header: `"invariant-like: <word>; protect or clear in a V268-4 follow-up"`) (every `analysis-cache` golden-case test counts as `parity`); members sit in classes whose `setup_method`/class fixtures differ (`"param: class setup differs"`); a member is already parametrised under other argnames (`"param: already parametrised with other argnames"`); the merge needs more than 6 argnames (`"param: <n> argnames; merged test unreadable"`); sync and `async def` members mix (`"param: sync/async mix"`); a member drives a real `git` repository through `rollback_repo` and another a fake (`"param: real and fake repository members"`).
3. **Home**: the file holding most members (tie: the newest `test_config_v<N>_*.py`, else the file naming the module under test), at the first member's position. Members are all of one suite (candidates are per suite).
4. **Write the merged function.** Argnames are the differing literals (an env key, its raw value, the parsed value, an expected error), named after their role; each case `pytest.param(..., id="<id>")`, the id being the member's name minus the common prefix, plus `-<plan id or bug>` when the member names one. A member's own marks move to `pytest.param(..., marks=...)`. The name is the members' common prefix with a trailing `_` removed (the most general member's name when the prefix is just `test_`), never clashing with a name in the file. The docstring lists every merged member with the first line of its docstring (provenance, spec §2). Members already parametrised under the same argnames: their cases join, ids unchanged.
5. **Delete the members**, then any import or module constant only they used (each after the imported-name check: an imported constant stays).

Illustration (names are not repo symbols; the shape is what to write):

```python
# before: tests/test_config_example_keys.py
def test_parses_scan_interval():
    """v205: the interval was read as a string."""
    assert load({"SCAN_INTERVAL": "30"}).scan_interval == 30


def test_parses_quote_interval():
    assert load({"QUOTE_INTERVAL": "5"}).quote_interval == 5


# after
@pytest.mark.parametrize(("key", "raw", "attr", "expected"), [
    pytest.param("SCAN_INTERVAL", "30", "scan_interval", 30, id="scan_interval-v205"),
    pytest.param("QUOTE_INTERVAL", "5", "quote_interval", 5, id="quote_interval"),
])
def test_parses(key, raw, attr, expected):
    """Merged (v268) from test_parses_scan_interval (v205: the interval was read as a
    string) and test_parses_quote_interval."""
    assert getattr(load({key: raw}), attr) == expected
```

```bash
python -m pytest -o addopts= -p no:cacheprovider --collect-only -q <each edited file> | grep "::<merged name>\["
python scripts/dev/testrun.py file <each edited file>
```

Expected: one collected case per former member; every edited file `0 failed`, `0 xfailed`. One line per member into `.test-audit/msg-<suite>-param-<k>.txt` (`k` = batch number): `<old node id> -> <file>::<merged name>[<id>]`.

- [ ] **Step 3: CONTRACT — move one batch of one suite into shared contract classes**

Refresh first: `python scripts/dev/test_audit.py analyse <suite>` then `python .test-audit/phase2_list.py CONTRACT <suite>`. Take the first (up to) 10 candidates; read every member and the production code it drives. A `CONTRACT` candidate is one shape (`shape <hash> across <n> classes/modules`) or one test name sharing a repo import (`name <test> across <n> ...`) in three or more owners (file + class). For each:

1. **Imported-name check** per member, as in Step 2 (`"contract: imported by <importing file>"`), and the Step 2 invariant-like keep.
2. **One contract?** Yes when every member checks the same promise of a different implementation of one interface (every config key group's default when unset, every rollback check's clean-repo verdict, every refresher step's no-network behaviour). No when they share only a name or helper: `[keep]` `"contract: name coincidence, unrelated behaviour"`. Keep when building an implementation needs more than one expression plus `tmp_path`/`monkeypatch`/the directory's own conftest fixtures (`no_network`, `logged_in`, `market`) (`"contract: per-implementation setup beyond one builder"`), or each member checks its own golden or fixture file (`"contract: golden-case replay, kept per case"`).
3. **Feature name**: the interface in snake case (`config_key_default`, `rollback_check`, `refresher_step`); module `tests/_contracts/<feature>_contract.py`, base `<Feature>Contract` (never `Test*`: pytest collects it only where subclassed). One module may hold several candidates' tests of one interface.
4. **Registry or not**: `git grep -n -E "^[A-Z_]*(REGISTRY|CHECKS|STEPS|WRITERS|KEYS|COMMANDS)[A-Z_]* *(:[^=]*)?=" -- swingbot/config.py swingbot/core/infra swingbot/refresher scripts/ops`. Today that finds `scripts/ops/rollback_plan.py:_CHECKS` and `scripts/ops/rollback_migrations.py:_OP_CHECKS`. A table naming the implementations is the registry: **one host file** (its natural test file) runs every implementation, parameters derived from the table, plus a completeness test. No registry: **each member's file** subclasses the base with its own implementation, `registry_params(["<name>"])` naming it in the id.
5. **Provenance**: the base class docstring lists every merged member (`<file>::<name>`) with the first line of its docstring.

```python
# tests/_contracts/rollback_check_contract.py  (illustration; names are not repo symbols)
"""Shared contract: every rollback check (v268 CONTRACT bucket)."""
from __future__ import annotations


class RollbackCheckContract:
    """Run by a Test* subclass that provides the ``impl`` fixture.

    Merged (v268) from tests/rollback/test_check_a.py::test_clean_repo_passes
    (v220: clean tree reported a blocker), tests/rollback/test_check_b.py::test_clean_repo_passes,
    tests/rollback/test_check_c.py::test_clean_repo_passes.
    """

    def test_clean_repo_passes(self, impl, tmp_path):
        assert impl(tmp_path) == []
```

Registry host (in the registry's test file):

```python
import pytest

from scripts.ops.example_rollback import CHECKS
from tests._contracts import assert_registry_complete, registry_params
from tests._contracts.rollback_check_contract import RollbackCheckContract

IMPLS = {name: CHECKS[name] for name in ("dirty_tree", "migrations")}


class TestRollbackCheckContract(RollbackCheckContract):
    @pytest.fixture(params=registry_params(CHECKS))
    def impl(self, request):
        return IMPLS[request.param]


def test_rollback_check_contract_covers_the_registry():
    assert_registry_complete(CHECKS, IMPLS, what="rollback checks")
```

No registry: in each member's file `class TestRollbackCheckContract(RollbackCheckContract):` with `@pytest.fixture(params=registry_params(["dirty_tree"]))` and `def impl(self, request): return check_dirty_tree`. (Import a script module the way the existing test file already does.)

Then delete the members and any import or helper only they used (each after the imported-name check). Code specific to one implementation stays in its file as its own test.

```bash
python -m pytest -o addopts= -p no:cacheprovider --collect-only -q <each edited file> | grep "Contract::"
python scripts/dev/testrun.py file <each edited file>
python scripts/dev/testrun.py file tests/dev/test_contracts_pkg.py
```

Expected: one collected case per former member, each id naming its implementation; every file `0 failed`, `0 xfailed`. One line per member into `.test-audit/msg-<suite>-contract-<k>.txt`: `<old node id> -> <host file>::Test<Feature>Contract::<test>[<impl>]`.

- [ ] **Step 4: Manifest and complexity (every batch)**

```bash
python -c "import sys; sys.path.insert(0, 'scripts/dev'); import suites; print(suites.problems() or 'manifest sound')"
python scripts/dev/complexity_gate.py --update
python scripts/dev/complexity_gate.py
```

Expected: `manifest sound` (`tests/_contracts/` holds no `test_*.py`); both gate runs exit 0 (`--update` only drops entries; a new contract method at complexity ≥ 15 is split into helpers). A file left with no test is deleted (`git rm`) only after `git grep -n -e "<path>" -e "<stem>" -- scripts tests .claude .github docs ':!docs/superpowers' README.md AGENTS.md CLAUDE.md` is clean or every hit is fixed in this batch (`DATA_READERS` row in `scripts/dev/select_tests.py`, `tests/dev/test_select_tests.py` cases); a file another file imports from is never deleted.

- [ ] **Step 5: Gate the batch (gate steps 1, 4, 5)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate <suite> --before .test-audit/<suite>.coverage --promote
```

`<suite>` being the batch's suite (`tests/test_*.py` → `config`, `tests/infra/` → `infra`, `tests/rollback/` → `rollback`, `tests/refresher/` and `tests/admin_market/` → `refresher`, `tests/analysis_cache/` → `analysis-cache`, `tests/live_api/` → `live-api`); ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line. Then, yourself: `python scripts/dev/testrun.py suite <suite>`, `python scripts/dev/testrun.py suites`, `python scripts/dev/testrun.py file tests/dev/test_suites.py` (plus `tests/dev/test_select_tests.py` when `select_tests.py` changed); after a batch touching `tests/admin_market/`, also `python scripts/dev/testrun.py suite admin-snapshots` (it imports that conftest and `test_page_loads_never_fetch.py`; a smoke run, its `.test-audit/` state untouched). Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed`; its function count lower than before the batch (contract methods count zero; a completeness test adds one).

**On any failure**: `git checkout HEAD -- <every path this batch edited>` and `git clean -f <each new tests/_contracts/ module>`, add the candidate's member ids to `[keep]` with `"gate: <first failing message>"`, redo the batch's step for its other candidates, and if none remain commit only the `[keep]` lines (`test(v268): keep <suite> <PARAM|CONTRACT> candidates the gate refused (V268-40)`). The gate promotes only on a pass.

- [ ] **Step 6: Commit the batch (gate step 2)**

First line `test(v268): parametrise <n> test groups in <suite> (V268-40)` (PARAM) or `test(v268): <n> shared contracts in <suite> (V268-40)` (CONTRACT), a blank line, the commit lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/select_tests.py scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-<suite>-<param|contract>-<k>.txt
echo "V268-40 <suite> <PARAM|CONTRACT> batch <k>: merged <m> groups (-<r> functions), kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/`, `tests/hooks/`, `tests/dev/`, `tests/infra/swallowed_probe.py` or `tests/rollback/rollback_repo.py`, and no existing fixture of the admin_market, analysis_cache or live_api conftests changed.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python scripts/dev/test_audit.py analyse config infra rollback refresher analysis-cache live-api
python .test-audit/phase2_list.py PARAM config infra rollback refresher analysis-cache live-api
python .test-audit/phase2_list.py CONTRACT config infra rollback refresher analysis-cache live-api
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 candidate(s)` everywhere; `--check` exits 0 (a `MISSING` id: restore the test from the last commit that had it and report). Under `## Results` → `### Phase 2 — batches` (add the heading, `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` and `|---|---|---|---|---|---|---|---|` if absent), append one row per suite and bucket that had candidates, e.g. `| V268-40 | config | PARAM | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |`; below the table one line per new contract module (`` `tests/_contracts/<feature>_contract.py` — <n> implementations, registry `<dotted name>` or "none" ``) and `V268-40 invariant-like keeps: <ids or "none">`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 small suites PARAM + CONTRACT results (V268-40)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-40b: Small suites: DUP/SUBSUMED + fixtures (split from V268-40)

**Model:** sonnet — each deletion is decided by reading two tests against fixed rules and proven by the mutation spot-check and the gate; each fixture move follows fixed shadowing and imported-name checks.

The group: suites `config` (`tests/test_*.py` at the root: its fixtures are never moved, per this part's header), `infra` (`tests/infra/`, helper `swallowed_probe.py`), `rollback` (`tests/rollback/`, helper `rollback_repo.py`), `refresher` (`tests/refresher/` + `tests/admin_market/`), `analysis-cache` (`tests/analysis_cache/`) and `live-api` (`tests/live_api/`). Existing conftests `tests/admin_market/conftest.py` (imported by `tests/admin_snapshots/`), `tests/analysis_cache/conftest.py` (re-exports `tests/scanning/conftest.py`) and `tests/live_api/conftest.py` are only appended to. `dev-setup` is wholly protected and not touched. Imported test modules: `tests/refresher/test_loop.py` (by `tests/db/`), `tests/admin_market/test_page_loads_never_fetch.py` (by `tests/admin_snapshots/`).

**Files:**
- Modify: the test files under `tests/test_*.py` (root), `tests/infra/`, `tests/rollback/`, `tests/refresher/`, `tests/admin_market/`, `tests/analysis_cache/` and `tests/live_api/` holding `DUP`/`SUBSUMED` candidates and the files whose fixture copies move
- Create or modify: `tests/admin_market/conftest.py`, `tests/analysis_cache/conftest.py`, `tests/live_api/conftest.py` (appended to; existing fixtures untouched), `tests/infra/conftest.py`, `tests/rollback/conftest.py`, `tests/refresher/conftest.py` (each new, only if Step 4 moves a group there)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every DUP/SUBSUMED candidate not deleted, reason each)
- Modify: `tests/suites.toml` (only if a deleted file leaves a path matching nothing; not expected)
- Modify: `scripts/dev/select_tests.py` (only when a deleted file is named in a `DATA_READERS` row)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/fixture_scan.py`, `.test-audit/msg-<suite>-<dup|fixtures>-<k>.txt`

**Interfaces:**
- Consumes: CLI `mutate <deleted> <survivor> --suite <suite>` (V268-12b: `PASS|FAIL|UNPROVABLE: counting=n killed=m`, exit 0/1/2); `report.load_analysis` (V268-9); `shapes.records_for_file(path, repo)` (V268-2); `protect.load_keep()`, `protect.protection_reason(nodeid, markers, keep)` (V268-1); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; the working `.test-audit/` state V268-40 promoted.
- Produces: `config`, `infra`, `rollback`, `refresher`, `analysis-cache`, `live-api` with no `DUP`/`SUBSUMED` candidate outside `[keep]`; shared fixtures in the group's `conftest.py` files; promoted `.test-audit/` state; rows in `### Phase 2 — batches`.

Order: Step 1; suite by suite (`config`, `infra`, `rollback`, `refresher`, `analysis-cache`, `live-api`), Step 2 → 3 → 5 → 6 per DUP batch, then per SUBSUMED batch; then Step 4 → 5 → 6 per fixture batch; then Step 7.

- [ ] **Step 1: Check the preconditions and write the list helper**

```bash
grep -n "V268-40 " .superpowers/sdd/progress.md | tail -n 3
python scripts/dev/test_audit.py inventory --check
```

Expected: V268-40 finished (its Results commit, or its `no candidates` lines); `--check` exits 0. Otherwise stop and report (bucket order).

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
python scripts/dev/test_audit.py analyse config infra rollback refresher analysis-cache live-api
python .test-audit/phase2_list.py DUP config infra rollback refresher analysis-cache live-api
python .test-audit/phase2_list.py SUBSUMED config infra rollback refresher analysis-cache live-api
```

Expected: one `==` line per suite and bucket. A suite marked `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect <suite> --force && python scripts/dev/test_audit.py skips <suite>`, then re-run the commands (a stale coverage file makes `mutate` read the wrong footprint). A suite whose `skips` has `local` ≠ `ci` reaches the local Postgres: run `/replicate-prod-db` once before that suite's the first `mutate`. A suite and bucket at `0 candidate(s)`: append `V268-40b <suite> <DUP|SUBSUMED>: no candidates` to `.superpowers/sdd/progress.md` and skip it. Note each suite's `functions` number.


- [ ] **Step 2: DUP/SUBSUMED — decide each pair of one batch, prove it, delete**

Refresh first: `python scripts/dev/test_audit.py analyse <suite>` then `python .test-audit/phase2_list.py <DUP|SUBSUMED> <suite>`. `DUP` batches come first, then `SUBSUMED`; take the first (up to) 10 candidates, skipping one whose survivor this batch already deletes. Read both tests of every pair. A `DUP` candidate shares its survivor's footprint, inputs and asserted outcomes; a `SUBSUMED` candidate covers a strict subset of its survivor's footprint with the same inputs, and the survivor asserts every one of its outcomes. For each deleted id `D` and survivor `S`:

1. **Imported-name check**: `git grep -n -w "<D's function name>" -- tests ':!<D's file>'`. A hit importing it: keep `D`, `[keep]` `"dup: imported by <importing file>"`. Keep also an invariant-like `D` (this part's header).
2. **Suite boundary.** `config` pairs whose two files carry different plan versions (`test_config_v152_*` against `test_config_v205_*`) may be deleted only when they read the same key; otherwise keep `D`, `[keep]` `"dup: different plan's keys"`. An `analysis-cache` pair is kept unless both replay the same golden case (`"dup: different golden case"`).
3. **DUP: keep the stronger copy.** Count each test's distinct `assert` statements; when `D` has more than `S`, swap them (re-run the checks above on the new `D`); a tie keeps the tool's choice. Copy every assertion only `D` has into `S`, adapted to `S`'s names; `python -m pytest -o addopts= -p no:cacheprovider -q "<S>"` must pass.
4. **SUBSUMED: same outcome, or keep.** `S` must assert the same thing on the same value (same call, same expected literal or tolerance). A weaker form (`value is not None` against the parsed value, `"error" in message` against the exact message, `rc != 0` against the exact exit code, `len(posts) > 0` against the posted rows) keeps `D`: `[keep]` `"subsumed: survivor asserts a weaker form; narrow test gives the precise failure"`.
5. **Mutation spot-check (gate step 3)**, before any deletion:

   ```bash
   python scripts/dev/test_audit.py mutate "<D>" "<S>" --suite <suite>
   ```

   Exit 0 (`PASS`): delete `D`. Exit 1: keep `D`, `[keep]` `"mutate: FAIL counting=<n> killed=<m> against <S>"`. Exit 2: keep `D`, `[keep]` `"mutate: unprovable against <S>"`. Undo any assertion copied into `S` when `D` is kept.
6. **Provenance**: when `D`'s name or docstring names a bug or plan id, add to `S`'s docstring: `Also covers (v268, merged from <D's name>): <D's first docstring line>.` Then **delete `D`** and any import, fixture or constant only it used (each after the imported-name check).

Record per pair in `.test-audit/msg-<suite>-dup-<k>.txt`: `<D> -> <S>  (mutate PASS counting=<n> killed=<m>)` (a parametrised survivor as `<S>[*]`). Then `python scripts/dev/testrun.py file <each edited file>`: `0 failed`, `0 xfailed`.

- [ ] **Step 3: Manifest, references and complexity (DUP/SUBSUMED batches)**

```bash
python -c "import sys; sys.path.insert(0, 'scripts/dev'); import suites; print(suites.problems() or 'manifest sound')"
python scripts/dev/complexity_gate.py --update
```

Expected: `manifest sound`; `--update` only drops entries. A file left with no test is deleted (`git rm`) only after `git grep -n -e "<path>" -e "<stem>" -- scripts tests .claude .github docs ':!docs/superpowers' README.md AGENTS.md CLAUDE.md` is clean or every hit is fixed in this batch (`DATA_READERS` row in `scripts/dev/select_tests.py`, `tests/dev/test_select_tests.py` cases); a file another file imports from is never deleted.

- [ ] **Step 4: Fixtures — scan, then move one batch into the narrowest `conftest.py`**

Create `.test-audit/fixture_scan.py` (gitignored; every fixture task writes this same file, overwrite it):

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

Run `python .test-audit/fixture_scan.py tests/infra tests/rollback tests/refresher tests/admin_market tests/analysis_cache tests/live_api`. No group: append `V268-40b fixtures: no candidates` to `.superpowers/sdd/progress.md` and go to Step 7. The scan leaves out the root `config` files (they are not under the scanned directories: their narrowest conftest would be `tests/conftest.py`, per this part's header never a target). A group with `narrowest tests` spans several directories: only the copies of one directory holding 3 or more move; the rest are `not moved: narrowest is tests/ root`. A batch is one target `conftest.py` with up to 5 groups, most files first. Read every copy; for each group:

1. **Imported-name check** per copy (`git grep -n -w "<copy name>" -- tests ':!<copy file>'`): an imported copy stays; with fewer than 3 movable copies left the group is `not moved: imported by <importing file>`.
2. **Shadowing check.** Target name: the most common name in the group (a helper's factory fixture drops the leading `_`: `_fake_clock` → `fake_clock`). `git grep -n -E "def <target>\b" -- tests/conftest.py <target dir>` and `git grep -l -w "<target>" -- <target dir>`: the name must not be in `tests/conftest.py` nor an existing fixture of the target conftest (`tests/admin_market/conftest.py`: `utcnow`, `quote_entry`, `market`, `session_is`, `refresher_on`, `on_client`; `tests/live_api/conftest.py`: `logged_in`, `no_network`, `fresh_risk_cache`; `tests/analysis_cache/conftest.py`: the scanning names it re-exports, `stub_batch_fetch`, `sample_scenario`, `_no_live_earnings`), and no file outside the group may already use it (it would now resolve to the new fixture); otherwise pick a descriptive name and re-check.
3. **Fixture group**: put one copy into `<target dir>/conftest.py` under the target name (the three existing conftests are appended to; a new `tests/infra/`, `tests/rollback/` or `tests/refresher/` `conftest.py` gets the docstring `"""Shared fixtures for <target dir>/ (v268: moved from test files)."""` and `import pytest`; nothing ever goes into `tests/conftest.py`), with a docstring line `(v268: moved from <n> test files)` and the imports it needs. Delete every copy; rename the parameter in tests that requested another name.
4. **Helper group** (plain function): move it into the conftest as a private function plus a factory fixture `@pytest.fixture def <target>(): return _<helper>` (docstring `Factory (v268: moved from <files>).`); in each file delete the copy, add `<target>` to the parameters of every test or fixture calling it, and call `<target>(...)`. A helper used at import time (a `parametrize` list, a module constant) or from `setup_method` cannot take a fixture: `not moved: import-time use`.
5. Remove imports a file no longer uses; `python -m py_compile <target dir>/conftest.py`; `python scripts/dev/testrun.py file <each edited file>`: `0 failed`, `0 xfailed`. Then `python scripts/dev/complexity_gate.py --update` and `python scripts/dev/complexity_gate.py` (both exit 0).

One line per group into `.test-audit/msg-<suite>-fixtures-<k>.txt`: `fixture <target> -> <target dir>/conftest.py (from <file>, <file>, <file>)`.

- [ ] **Step 5: Gate the batch (gate steps 1, 4, 5)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate <suite> --before .test-audit/<suite>.coverage --promote
```

`<suite>` being the batch's suite (`tests/test_*.py` → `config`, `tests/infra/` → `infra`, `tests/rollback/` → `rollback`, `tests/refresher/` and `tests/admin_market/` → `refresher`, `tests/analysis_cache/` → `analysis-cache`, `tests/live_api/` → `live-api`); ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line. Then, yourself: `python scripts/dev/testrun.py suite <suite>`, `python scripts/dev/testrun.py suites`, `python scripts/dev/testrun.py file tests/dev/test_suites.py` (plus `tests/dev/test_select_tests.py` when `select_tests.py` changed); after a batch touching `tests/admin_market/`, also `python scripts/dev/testrun.py suite admin-snapshots` (it imports that conftest and `test_page_loads_never_fetch.py`; a smoke run, its `.test-audit/` state untouched). Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed`; its function count lower by the deleted tests (DUP/SUBSUMED) or unchanged (fixtures; a rising skip count would show a fixture failing to set up).

**On any failure**: `git checkout HEAD -- <every path this batch edited or deleted>` (and `git clean -f <each conftest.py this batch created>`); DUP/SUBSUMED: the pair's `D` into `[keep]` with `"gate: <first failing message>"`, the other pairs redone (their `mutate` verdicts stand), and if none remain commit only the `[keep]` lines (`test(v268): keep <suite> DUP/SUBSUMED candidates the gate refused (V268-40b)`); fixtures: the group noted `not moved: gate <first failing message>`, the rest redone.

- [ ] **Step 6: Commit the batch (gate step 2)**

First line `test(v268): drop <n> duplicate/subsumed tests in <suite> (V268-40b)` or `test(v268): share <n> fixtures in <target dir>/conftest.py (V268-40b)`, a blank line, the batch's lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/select_tests.py scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-<suite>-<dup|fixtures>-<k>.txt
echo "V268-40b <suite> <DUP|SUBSUMED|fixtures> batch <k>: deleted/moved <m>, kept/not moved <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/`, `tests/hooks/`, `tests/dev/`, `tests/infra/swallowed_probe.py` or `tests/rollback/rollback_repo.py`, and no existing fixture of the admin_market, analysis_cache or live_api conftests changed.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python scripts/dev/test_audit.py analyse config infra rollback refresher analysis-cache live-api
python .test-audit/phase2_list.py DUP config infra rollback refresher analysis-cache live-api
python .test-audit/phase2_list.py SUBSUMED config infra rollback refresher analysis-cache live-api
python .test-audit/fixture_scan.py tests/infra tests/rollback tests/refresher tests/admin_market tests/analysis_cache tests/live_api
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 candidate(s)` everywhere; only `not moved` fixture groups remain; `--check` exits 0. Under `## Results` → `### Phase 2 — batches` (add the heading, `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` and `|---|---|---|---|---|---|---|---|` if absent), append one row per suite and bucket that had work, e.g. `| V268-40b | config | DUP | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |` and `| V268-40b | config | fixtures | <b> | unchanged | <m> groups moved | <q> not moved | <hash>..<hash> |`; below the table `V268-40b mutate verdicts: <p> PASS, <f> FAIL, <u> UNPROVABLE` and one line per group not moved: `V268-40b not moved: <name> (<files>) — <reason>`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 small suites DUP/SUBSUMED + fixtures results (V268-40b)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

