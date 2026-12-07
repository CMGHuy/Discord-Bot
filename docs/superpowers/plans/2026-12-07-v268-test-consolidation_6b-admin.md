# v268 — Test consolidation, part 6b: Phase 2 batches for the admin group

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-07-v268-test-consolidation-design.md](../specs/2026-12-07-v268-test-consolidation-design.md)
**Index:** [2026-12-07-v268-test-consolidation_0-index.md](2026-12-07-v268-test-consolidation_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Tasks V268-29..V268-32, the **admin** group, one task per bucket: V268-29 PARAM, V268-30 CONTRACT, V268-31 DUP/SUBSUMED, V268-32 fixtures. Kept in their own file because part 6 (`_6-scanning-admin.md`, the scanning group V268-25..V268-28) would otherwise pass 1500 lines. **Two headers bind these tasks: part 5's (`_5-backtesting-planning.md`)** — a batch is at most 10 candidates of one suite and one bucket; analysis refreshed before every batch; stale collections re-taken; a merge into another suite gates the receiving suite first; `/replicate-prod-db` before the first gate of a suite with `local` ≠ `ci` skips; `mutate` before any DUP/SUBSUMED edit; rows in `## Results` → `### Phase 2 — batches`; a bucket with no candidates gets a progress line and no commit — **and part 6's (`_6-scanning-admin.md`)** — imported names stay (`git grep -n -w "<name>" -- tests ':!<file>'` before deleting, renaming or moving any module-level name); helper modules that are not `test_*.py` and every `golden/` file are never edited; existing conftest fixtures keep their names and bodies. The controller dispatches this group by the Phase 2 order table in the spec's `## Results`; it shares no suite with the scanning, backtesting or planning group and may run beside one of them (the second to commit rebases on the first). Every task needs V268-15; V268-30 also needs V268-16. All work runs in the worktree `.claude/worktrees/v268-test-consolidation`; every path and command below is relative to that worktree's root. Commits carry author and committer `caominhgiahuy@gmail.com`.

The group's layout (`tests/suites.toml`; `max_tests = 1200`):

| suite | paths | note |
|---|---|---|
| `admin` | `tests/admin/test_api*.py` | shares `tests/admin/` and its `conftest.py` with `admin-core` |
| `admin-core` | `tests/admin/test_[b-z]*.py`, `tests/admin/test_a[!p]*.py` | DB listener tests reach the local Postgres |
| `admin-perf` | `tests/admin_perf/` | imports `tests/admin/conftest.py` fixtures; goldens in `golden/`; `sql_counted` needs `db_engine` |
| `admin-snapshots` | `tests/admin_snapshots/` | no `conftest.py`; `golden_book.py` re-exports `tests/admin/conftest.py` fixtures; goldens in `golden/` |

Outside the group, `tests/live_api/conftest.py` (suite `live-api`) and `tests/admin_market/conftest.py` (suite `refresher`) import `tests/admin/conftest.py` fixtures, and `tests/live_api/`, `tests/admin_market/`, `tests/admin_perf/`, `tests/commands/` import helpers from `tests/admin/test_api_v1_trades.py` (`_plan`, `_trade`, `_open_pair`, `_OLD_ISO`, `_today_iso`), `tests/admin/test_badge_decay_surface.py` (`_reg`) and `tests/admin/api_v1_contract.py`. The file name decides the suite: a PARAM or CONTRACT home chosen in a `test_api*.py` file moves the other members from suite `admin-core` into suite `admin` (or the reverse), so that batch gates the receiving suite first.

Python listings below separate top-level definitions with one blank line to keep this file compact; write them to disk with PEP 8's two.

# Phase 2 — Admin group

### Task V268-29: Admin group: PARAM (`admin`, `admin-core`, `admin-perf`, `admin-snapshots`)

**Model:** sonnet — mechanical merges of tests that differ only in literals, each checked by a scripted gate; the keep rules below, including the imported-name check and the cross-suite gate order, cover the judgement calls.

**Files:**
- Modify: the test files under `tests/admin/`, `tests/admin_perf/`, `tests/admin_snapshots/` named by the group's `PARAM` candidates (which files is decided by Step 3, not in advance)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not merged, reason each)
- Modify: `tests/suites.toml` (only when a suite path stops matching any file)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/msg-<suite>-param-<k>.txt`

**Interfaces:**
- Consumes: `report.load_analysis` (V268-9); `collect.suite_file`, `collect.load_test_ids` (V268-6); `shapes.records_for_suite` (V268-2); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; `suites.problems`, `suites.count_tests`, `suites.paths_for`; the promoted `.test-audit/<suite>.coverage`/`.tests.json`/`.skips.json` from Phase 1.
- Produces: the four admin suites with no `PARAM` candidate outside `[keep]`; their working `.test-audit/` state promoted per batch (V268-30 gates against it); rows in `### Phase 2 — batches`.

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
G="admin admin-core admin-perf admin-snapshots"
python scripts/dev/test_audit.py analyse $G
python .test-audit/phase2_list.py PARAM $G
```

Expected: one `==` line per suite. A suite marked `STALE` is re-collected first: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect <suite> --force && python scripts/dev/test_audit.py skips <suite>`, then re-run the commands above. A suite whose `skips` shows `local` ≠ `ci` (expected for `admin-core` and `admin-perf`) reaches the local Postgres: run `/replicate-prod-db` once before the task's first gate of such a suite (Step 5). Every suite at `0 PARAM candidate(s)`: append `V268-29: no candidates` to `.superpowers/sdd/progress.md` and stop (no commit).

Work suite by suite in the printed order; a batch is at most 10 candidates of one suite, in the printed order. Note each suite's `functions` number before its first batch.

- [ ] **Step 2: Refresh the batch's list**

Before every batch (the previous batch's `--promote` changed node ids and footprints):

```bash
python scripts/dev/test_audit.py analyse <suite>
python .test-audit/phase2_list.py PARAM <suite>
```

Take the first (up to) 10 candidates. Read every member test in full before editing.

- [ ] **Step 3: Merge each candidate into one parametrised test**

A `PARAM` candidate's members have the same shape hash: the same calls, attributes, fixtures and helpers, differing only in literals (often the route, the query string or the expected status of a Flask `client` call). For each candidate:

1. **Imported-name check**: for every member, `git grep -n -w "<member name>" -- tests ':!<member file>'`. A hit importing it: add every member id to `[keep]` with `"param: imported by <importing file>"` and move on.
2. **Pick the home.** All members in one file: that file, at the first member's position. Members in two files: the file holding most members (tie: the file whose stem names the route or module under test). Members never leave their directory (`tests/admin/`, `tests/admin_perf/`, `tests/admin_snapshots/` each have their own fixtures). Inside `tests/admin/`, a home in a `test_api*.py` file is suite `admin`, any other is `admin-core`: when the members' files belong to both, the receiving suite is gated first in Step 5.
3. **Keep instead of merging** (add every member id to `[keep]` with the quoted reason) when: members sit in different classes whose `setup_method`/class fixtures differ (`"param: class setup differs"`); a member is already parametrised under different argnames (`"param: already parametrised with other argnames"`); the merge needs more than 6 argnames (`"param: <n> argnames; merged test unreadable"`); a member is `async def` and another is not (`"param: sync/async mix"`); members request different login fixtures (`client` with `auth` against `viewer_client`, or `logged_in`): the role is part of the promise (`"param: different role fixtures"`); members in `tests/admin_perf/` or `tests/admin_snapshots/` compare different golden files and one of them also asserts a timing or SQL-count budget the others do not (`"param: budget member"`).
4. **Write the merged function.** Argnames are the literals that differ, named after their role (`route`, `status`, `payload`); every case is a `pytest.param(..., id="<id>")`. The id is the member's name minus the members' common prefix (e.g. `test_trades_rejects_bad_limit` → `rejects_bad_limit`), plus `-<plan id or bug>` when the member's docstring or name names one. A member's own marks (`skipif`, `slow`) move to `pytest.param(..., marks=...)`. The function's name is the members' common prefix with a trailing `_` removed, or the most general member's name when that prefix is too short to read (`test_`); it must not clash with a name already in the file. Its docstring lists every merged member with the first line of that member's docstring (provenance, spec §2). Members already parametrised under the same argnames: their cases join the list, ids unchanged.
5. **Delete the members**, then any import or module constant only they used (each after the imported-name check: `tests/admin/test_api_v1_trades.py` and `tests/admin/test_badge_decay_surface.py` export helpers to other suites).

Illustration (the names are not repo symbols; the shape is what to write):

```python
# before: tests/admin/test_api_v1_example.py
def test_example_rejects_bad_limit(client, auth):
    """v211: a non-numeric limit is a 400, not a 500."""
    assert client.get("/api/v1/example?limit=abc", headers=auth).status_code == 400


def test_example_rejects_negative_limit(client, auth):
    assert client.get("/api/v1/example?limit=-1", headers=auth).status_code == 400


# after
@pytest.mark.parametrize("limit", [
    pytest.param("abc", id="bad_limit-v211"),
    pytest.param("-1", id="negative_limit"),
])
def test_example_rejects(client, auth, limit):
    """Merged (v268) from test_example_rejects_bad_limit (v211: a non-numeric limit
    is a 400, not a 500) and test_example_rejects_negative_limit."""
    assert client.get(f"/api/v1/example?limit={limit}", headers=auth).status_code == 400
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

Expected: `manifest sound` (a merge deletes functions, never whole files, so no `tests/suites.toml` edit is expected; a `matches nothing` problem means a glob emptied: remove that path from its suite, never raise `max_tests`). `--update` only drops entries. If Step 3 emptied a file, delete it only after `git grep -n -e "<path>" -e "<stem>" -- scripts tests .claude .github docs ':!docs/superpowers' README.md AGENTS.md CLAUDE.md` is clean or every hit is fixed in this batch; a file another suite imports from is never deleted.

- [ ] **Step 5: Gate the batch (gate steps 1, 4)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate <suite> --before .test-audit/<suite>.coverage --promote
```

and ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line. A batch that moved tests between `admin` and `admin-core` gates the receiving suite first, then `<suite>`. Then, yourself:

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

add the candidate's member ids to `[keep]` with `"gate: <first failing message>"` (e.g. `"gate: lost swingbot/admin/api_v1/equity.py:57"`), redo Steps 3–5 for the batch's other candidates, and if none remain commit only the `[keep]` lines (`test(v268): keep <suite> PARAM candidates the gate refused (V268-29)`). The gate promotes only on a pass, so `.test-audit/<suite>.coverage` is still the pre-batch state (a receiving suite already promoted in the failed batch is re-gated by the next batch from its promoted state; its tests are restored by the checkout).

- [ ] **Step 6: Commit the batch (gate step 2)**

Finish `.test-audit/msg-<suite>-param-<k>.txt`: first line `test(v268): parametrise <n> test groups in <suite> (V268-29)`, a blank line, the commit lines from Step 3, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-<suite>-param-<k>.txt
echo "V268-29 <suite> batch <k>: merged <m> groups (-<r> functions), kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/`, any `golden/` directory or the helper modules named in part 6's header. Repeat Steps 2–6 until every suite of the group lists `0 PARAM candidate(s)` outside `[keep]`.

- [ ] **Step 7: Record the task in `## Results`**

```bash
G="admin admin-core admin-perf admin-snapshots"
python scripts/dev/test_audit.py analyse $G
python .test-audit/phase2_list.py PARAM $G
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 PARAM candidate(s)` for every suite; `--check` exits 0 (a `MISSING` id means a protected test was edited away: restore it from the last commit that had it and report).

In the spec's `## Results`, under `### Phase 2 — batches` (add the heading and table header if no Phase 2 task has yet), append one row per suite that had candidates:

```markdown
### Phase 2 — batches

| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |
|---|---|---|---|---|---|---|---|
| V268-29 | <suite> | PARAM | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |
```

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 admin PARAM results (V268-29)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-30: Admin group: CONTRACT

**Model:** sonnet — moves one test body per contract into a shared base class with a builder per implementation; the decision rules (genuine contract, registry or not, host file, the admin suite's existing shared helpers) are fixed below.

**Files:**
- Create: `tests/_contracts/<feature>_contract.py`, one per accepted candidate (`<feature>` chosen in Step 3)
- Modify: the test files under `tests/admin/`, `tests/admin_perf/`, `tests/admin_snapshots/` holding the candidates' members (members deleted; the host file gains the `Test<Feature>Contract` class)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not merged, reason each)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/msg-<suite>-contract-<k>.txt`

**Interfaces:**
- Consumes: `tests._contracts.registry_params(names) -> list`, `tests._contracts.assert_registry_complete(registry, covered, *, what)` (V268-16); `report.load_analysis` (V268-9); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; the working `.test-audit/` state V268-29 promoted.
- Produces: `tests/_contracts/<feature>_contract.py` modules (base class `<Feature>Contract`, never named `Test*`); the four admin suites with no `CONTRACT` candidate outside `[keep]`; promoted `.test-audit/` state for V268-31; rows in `### Phase 2 — batches`.

- [ ] **Step 1: Check the preconditions and the list helper**

```bash
git log --oneline -n 80 | grep -E "\(V268-1[56]\)" | head -4
test -f tests/_contracts/__init__.py && echo "contracts package present"
grep -n "V268-29" .superpowers/sdd/progress.md | tail -n 3
python scripts/dev/test_audit.py inventory --check
```

Expected: V268-15 and V268-16 commits; `contracts package present`; V268-29 finished (its Results commit or `V268-29: no candidates`); `--check` exits 0. Otherwise stop and report (bucket order: PARAM before CONTRACT).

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
G="admin admin-core admin-perf admin-snapshots"
python scripts/dev/test_audit.py analyse $G
python .test-audit/phase2_list.py CONTRACT $G
```

Expected: one `==` line per suite. `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect <suite> --force && python scripts/dev/test_audit.py skips <suite>`, then re-run the commands. `skips` with `local` ≠ `ci`: run `/replicate-prod-db` once before that suite's first gate. Every suite at `0 CONTRACT candidate(s)`: append `V268-30: no candidates` to `.superpowers/sdd/progress.md` and stop. Note each suite's `functions` number before its first batch.

- [ ] **Step 2: Refresh the batch's list**

Before every batch: `python scripts/dev/test_audit.py analyse <suite>` then `python .test-audit/phase2_list.py CONTRACT <suite>`. Take the first (up to) 10 candidates and read every member in full, plus the route or module each one calls.

- [ ] **Step 3: Decide each candidate**

A `CONTRACT` candidate is one shape (`shape <hash> across <n> classes/modules`) or one test name sharing a repo import (`name <test> across <n> ...`) in three or more owners (file + class) of one suite. For each:

1. **Imported-name check** (part 6's header): `git grep -n -w "<member name>" -- tests ':!<member file>'` per member. A hit importing it: `[keep]` every member id with `"contract: imported by <importing file>"`.
2. **The admin suite's existing shared helpers.** `tests/admin/api_v1_contract.py` (`assert_shape`, `NULLABLE_*`) already shares the response-shape check, and `tests/admin/test_access_contract.py` already runs the viewer-role table (`tests/admin/access_expectations.py`) over every served rule. A candidate whose members each pin one endpoint's own shape through `assert_shape` is per-endpoint data, not one contract: `[keep]` `"contract: per-endpoint shape; shared helper is tests/admin/api_v1_contract.py"`. A candidate whose members each assert the viewer's 403 on one route repeats the table: `[keep]` `"contract: viewer-role table already in tests/admin/test_access_contract.py"` (V268-31's mutation spot-check decides whether they go). Neither helper module is edited.
3. **Is it one contract?** Yes when every member checks the same promise of a different implementation of one interface: every v1 endpoint refuses an anonymous call with 401; every snapshot builder writes a read-only bar; every prebuilt view honours the same ETag rule. No when the members share only a name or a helper and test unrelated behaviour: `[keep]` `"contract: name coincidence, unrelated behaviour"`. Also keep (`"contract: per-implementation setup beyond one builder"`) when building each implementation needs more than one expression plus the directory's fixtures (`client`, `auth`, `admin_app`, `tmp_path`, `monkeypatch`, and in `tests/admin_perf/` `golden_seed`, `frozen_clock`). Members in different directories are never merged (their fixtures differ): split the candidate by directory, and a part with fewer than three owners is kept with `"contract: fewer than 3 owners in <dir>"`.
4. **Feature name**: the interface's name in snake case (`v1_auth_door`, `snapshot_builder`); the module is `tests/_contracts/<feature>_contract.py`, the base class `<Feature>Contract` (never `Test*`, so pytest collects it only where subclassed). One module may hold several candidates' tests when they share the interface.
5. **Registry or not**: `git grep -n -E "^[A-Z_]*(REGISTRY|ENGINES|BUILDERS|VIEWS|ROUTES|ENDPOINTS|PRODUCERS)[A-Z_]* *[:=]" -- <directory of the members' shared import>` (for snapshot and golden members also `tests/admin_perf/golden_book.py`'s `ENDPOINTS`). A dict or tuple naming the implementations is the registry: **one host file** (the registry's natural test file in the same suite) runs every implementation, its parameter list derived from the registry, plus a completeness test. No registry: when the members differ only in the route they call, **one host file** (the file that tests that door: for 401 members `tests/admin/test_api_v1_session.py`) holds a module-level `ROUTES` tuple of exactly the members' `(method, path)` pairs and parametrises over it (no completeness test: `ROUTES` is not a registry, and widening it to every rule in `access_expectations.EXPECTATIONS` would add cases no member had); otherwise **each member's file** subclasses the base and gives its own implementation, `registry_params(["<name>"])` putting the name in the id.
6. **Provenance**: the base class's docstring lists every merged member (`<file>::<name>`) with the first line of its docstring (bug, plan id or reason).

Illustration (the names are not repo symbols; the shape is what to write):

```python
# tests/_contracts/v1_auth_door_contract.py
"""Shared contract: every /api/v1 route refuses an anonymous call (v268 CONTRACT bucket)."""
from __future__ import annotations


class V1AuthDoorContract:
    """Run by a Test* subclass that provides the ``route`` fixture: (method, path).

    Merged (v268) from tests/admin/test_api_v1_example.py::test_requires_login
    (v11: anonymous call leaked trades), tests/admin/test_api_v1_other.py::test_requires_login,
    tests/admin/test_api_v1_third.py::test_requires_login.
    """

    def test_requires_login(self, client, route):
        method, path = route
        assert client.open(path, method=method).status_code == 401
```

Host without a registry (in `tests/admin/test_api_v1_session.py`; `ROUTES` lists exactly the members' routes):

```python
import pytest

from tests._contracts.v1_auth_door_contract import V1AuthDoorContract

ROUTES = (
    ("GET", "/api/v1/example"),
    ("GET", "/api/v1/other"),
    ("POST", "/api/v1/third"),
)


class TestV1AuthDoorContract(V1AuthDoorContract):
    @pytest.fixture(params=ROUTES, ids=[f"{m} {p}" for m, p in ROUTES])
    def route(self, request):
        return request.param
```

Registry host (in the registry's test file):

```python
import pytest

from swingbot.admin.example_snapshots import PRODUCERS
from tests._contracts import assert_registry_complete, registry_params
from tests._contracts.snapshot_builder_contract import SnapshotBuilderContract

BUILDERS = {
    "daily": lambda tmp: PRODUCERS["daily"](out_dir=tmp),
    "risk": lambda tmp: PRODUCERS["risk"](out_dir=tmp),
}


class TestSnapshotBuilderContract(SnapshotBuilderContract):
    @pytest.fixture(params=registry_params(PRODUCERS))
    def impl(self, request, tmp_path):
        return BUILDERS[request.param](tmp_path)


def test_snapshot_builder_contract_covers_the_registry():
    assert_registry_complete(PRODUCERS, BUILDERS, what="snapshot producers")
```

Then delete the members from their files, and any import or helper only they used (each after the imported-name check). Member code that is specific to one implementation stays in that implementation's file as its own test. A host in a `test_api*.py` file is suite `admin`: members moved there from `admin-core` files gate `admin` first.

After the edits:

```bash
python -m pytest -o addopts= -p no:cacheprovider --collect-only -q <each edited file> | grep "Contract::"
python scripts/dev/testrun.py file <each edited file>
python scripts/dev/testrun.py file tests/dev/test_contracts_pkg.py
```

Expected: one collected case per former member, each id naming its implementation or route; every file `0 failed`, `0 xfailed`. Write one commit line per member into `.test-audit/msg-<suite>-contract-<k>.txt`: `<old node id> -> <host file>::Test<Feature>Contract::<test>[<impl>]`.

- [ ] **Step 4: Manifest and complexity**

```bash
python -c "import sys; sys.path.insert(0, 'scripts/dev'); import suites; print(suites.problems() or 'manifest sound')"
python scripts/dev/complexity_gate.py --update
```

Expected: `manifest sound` (`tests/_contracts/` holds no `test_*.py`, so it needs no suite row). `--update` only drops entries; a new contract method at complexity ≥ 15 fails `python scripts/dev/complexity_gate.py`: split it into helpers. A member file left with no test is deleted (`git rm`) only after `git grep -n -e "<path>" -e "<stem>" -- scripts tests .claude .github docs ':!docs/superpowers' README.md AGENTS.md CLAUDE.md` is clean or every hit is fixed in this batch; a file another suite imports from stays.

- [ ] **Step 5: Gate the batch (gate steps 1, 4, 5)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate <suite> --before .test-audit/<suite>.coverage --promote
```

and ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line (receiving suite first when members moved between `admin` and `admin-core`). (The gate lists tests statically, so the moved members count as vanished; their lines must be covered by the contract cases the suite now runs.) Then, yourself:

```bash
python scripts/dev/testrun.py suite <suite>
python scripts/dev/testrun.py suites
python scripts/dev/testrun.py file tests/dev/test_suites.py
```

Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed`; its function count lower than before the batch (contract methods under `tests/_contracts/` are not counted; a completeness test adds one).

**On any failure**: `git checkout HEAD -- <every path this batch edited>` and `git clean -f tests/_contracts/<each new module>`, add the candidate's member ids to `[keep]` with `"gate: <first failing message>"`, redo Steps 3–5 for the batch's other candidates, and if none remain commit only the `[keep]` lines (`test(v268): keep <suite> CONTRACT candidates the gate refused (V268-30)`).

- [ ] **Step 6: Commit the batch (gate step 2)**

Finish `.test-audit/msg-<suite>-contract-<k>.txt`: first line `test(v268): <n> shared contracts in <suite> (V268-30)`, a blank line, the commit lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-<suite>-contract-<k>.txt
echo "V268-30 <suite> batch <k>: <m> contracts (-<r> functions), kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/`, any `golden/` directory or the helper modules named in part 6's header. Repeat Steps 2–6 until every suite lists `0 CONTRACT candidate(s)` outside `[keep]`.

- [ ] **Step 7: Record the task in `## Results`**

```bash
G="admin admin-core admin-perf admin-snapshots"
python scripts/dev/test_audit.py analyse $G
python .test-audit/phase2_list.py CONTRACT $G
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 CONTRACT candidate(s)` per suite; `--check` exits 0. Under `## Results` → `### Phase 2 — batches` (add heading and the header row `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` plus `|---|---|---|---|---|---|---|---|` if absent), append one row per suite that had candidates: `| V268-30 | <suite> | CONTRACT | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |`, below the table one line per new module: `` `tests/_contracts/<feature>_contract.py` — <n> implementations, registry `<dotted name>`, `ROUTES` or "none" ``, and, if a `ROUTES` host was written, one line: `V268-30 follow-up (not done): drive <feature> from access_expectations.EXPECTATIONS for every non-public rule`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 admin CONTRACT results (V268-30)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-31: Admin group: DUP/SUBSUMED

**Model:** sonnet — each deletion is decided by reading two tests against fixed rules and proven by the mutation spot-check and the gate; no design calls.

**Files:**
- Modify: the test files under `tests/admin/`, `tests/admin_perf/`, `tests/admin_snapshots/` holding the group's `DUP`/`SUBSUMED` candidates (deleted tests removed; survivors gain any assertion only the deleted copy had)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not deleted, reason each)
- Modify: `tests/suites.toml` (only when a suite path stops matching any file)
- Modify: `scripts/dev/select_tests.py` (only when a deleted file is named in a `DATA_READERS` row)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/msg-<suite>-dup-<k>.txt`

**Interfaces:**
- Consumes: CLI `mutate <deleted> <survivor> --suite <suite>` (V268-12b: prints `PASS|FAIL|UNPROVABLE: counting=n killed=m`, exit 0/1/2; reads the deleted test's footprint from `.test-audit/<suite>.coverage`); `report.load_analysis` (V268-9); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; the working `.test-audit/` state V268-30 promoted.
- Produces: the four admin suites with no `DUP`/`SUBSUMED` candidate outside `[keep]`; promoted `.test-audit/` state for V268-32; rows in `### Phase 2 — batches`.

- [ ] **Step 1: Check the preconditions and the list helper**

```bash
grep -n "V268-30" .superpowers/sdd/progress.md | tail -n 3
python scripts/dev/test_audit.py inventory --check
```

Expected: V268-30 finished (its Results commit or `V268-30: no candidates`); `--check` exits 0. Otherwise stop and report (bucket order: CONTRACT before DUP/SUBSUMED).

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
G="admin admin-core admin-perf admin-snapshots"
python scripts/dev/test_audit.py analyse $G
python .test-audit/phase2_list.py DUP $G
python .test-audit/phase2_list.py SUBSUMED $G
```

Expected: one `==` line per suite and bucket. `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect <suite> --force && python scripts/dev/test_audit.py skips <suite>`, then re-run the four commands (a stale coverage file would make `mutate` read the wrong footprint). `skips` with `local` ≠ `ci`: run `/replicate-prod-db` once before that suite's first `mutate` (mutants run DB tests too). Both buckets at `0 candidate(s)` in every suite: append `V268-31: no candidates` to `.superpowers/sdd/progress.md` and stop. Note each suite's `functions` number before its first batch.

Per suite, `DUP` batches come first, then `SUBSUMED`; each batch is at most 10 candidates of one bucket.

- [ ] **Step 2: Refresh the batch's list**

Before every batch: `python scripts/dev/test_audit.py analyse <suite>` then `python .test-audit/phase2_list.py <DUP|SUBSUMED> <suite>`. Take the first (up to) 10 candidates; skip one whose survivor this batch already deletes (it reappears re-paired in the next batch). Read both tests of every pair in full.

- [ ] **Step 3: Decide each pair, prove it, then delete**

A `DUP` candidate's `nodeids` share the survivor's footprint, inputs and asserted outcomes; a `SUBSUMED` candidate's one test covers a strict subset of its survivor's footprint, with the same inputs, and the survivor's outcome set holds every one of its outcomes. For each deleted id `D` and its survivor `S`:

1. **Imported-name check** (part 6's header): `git grep -n -w "<D's function name>" -- tests ':!<D's file>'`. A hit importing it: keep `D`, `[keep]` `"dup: imported by <importing file>"`.
2. **Same role, same directory.** `D` and `S` must request the same login fixture (`client` + `auth`, `viewer_client`, `logged_in`) and live in the same directory; otherwise keep `D`: `[keep]` `"dup: different role or fixture set"`. A golden test (it reads `golden_path(...)`) and a budget test (it asserts SQL counts through `sql_counted` or a Server-Timing value) are never each other's duplicate: `[keep]` `"dup: golden vs budget"`.
3. **DUP: keep the stronger copy.** Count each test's distinct `assert` statements. The tool picked `S` by natural home; when `D` has more distinct assertions than `S`, swap them (`D` survives, `S` is deleted; run the imported-name check on the new `D`); on a tie keep the tool's choice. Copy every assertion only the deleted copy has into the survivor, adapted to the survivor's variable names, and run the survivor alone: `python -m pytest -o addopts= -p no:cacheprovider -q "<S>"` must pass.
4. **SUBSUMED: same outcome, or keep.** `S` must assert the same thing on the same value: same request, same expected status, field or literal. When it asserts a weaker form (`status_code < 500` against `== 400`, `"trades" in body` against the exact row count, `assert_shape` against an exact value), keep `D`: `[keep]` `"subsumed: survivor asserts a weaker form; narrow test gives the precise failure"`.
5. **Mutation spot-check (gate step 3)**, before any deletion:

   ```bash
   python scripts/dev/test_audit.py mutate "<D>" "<S>" --suite <suite>
   ```

   Exit 0 (`PASS`): delete `D`. Exit 1 (`FAIL`): keep `D`, `[keep]` `"mutate: FAIL counting=<n> killed=<m> against <S>"`. Exit 2 (`UNPROVABLE`): keep `D`, `[keep]` `"mutate: unprovable against <S>"`. Undo any assertion you copied into `S` in step 3 when `D` is kept. (`admin_app` reloads `swingbot.admin` modules; a reload re-reads the file the module was first imported from, which under `mutate` is the overlay copy. If every mutant of a route survives both tests, check that the control run printed by `mutate` imported from the overlay before trusting the verdict, and report rather than delete.)
6. **Provenance**: when `D`'s name or docstring names a bug or plan id, add a line to `S`'s docstring: `Also covers (v268, merged from <D's name>): <D's first docstring line>.`
7. **Delete `D`**, then any import, fixture or constant only it used (each after the imported-name check; `tests/admin/conftest.py`, `tests/admin_perf/conftest.py` fixtures are never deleted).

Record per pair, in `.test-audit/msg-<suite>-dup-<k>.txt`: `<D> -> <S>  (mutate PASS counting=<n> killed=<m>)`. A survivor that is parametrised is named with its case ids collapsed: `<S>[*]`. A pair whose `D` and `S` sit in different suites (`admin` and `admin-core`) is recorded in `D`'s suite's batch; `S`'s suite needs no gate (it lost nothing).

```bash
python scripts/dev/testrun.py file <each edited file>
```

Expected: `0 failed`, `0 xfailed`.

- [ ] **Step 4: Manifest, references and complexity**

```bash
python -c "import sys; sys.path.insert(0, 'scripts/dev'); import suites; print(suites.problems() or 'manifest sound')"
python scripts/dev/complexity_gate.py --update
```

Expected: `manifest sound`. A file left with no test after the batch is deleted (`git rm <path>`) only after `git grep -n -e "<path>" -e "<stem>" -- scripts tests .claude .github docs ':!docs/superpowers' README.md AGENTS.md CLAUDE.md` is clean or every hit is fixed in this batch (a `DATA_READERS` row in `scripts/dev/select_tests.py` loses the target; `tests/dev/test_select_tests.py` cases naming the file point at the survivor's file); a file another suite imports a helper from stays even with no test. A `matches nothing` problem then removes that path from its suite in `tests/suites.toml` (never raise `max_tests`). `--update` only drops entries.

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

**On any failure**: `git checkout HEAD -- <every path this batch edited or deleted>`, add the pair's deleted id to `[keep]` with `"gate: <first failing message>"`, redo Steps 3–5 for the batch's other pairs (their `mutate` verdicts stand), and if none remain commit only the `[keep]` lines (`test(v268): keep <suite> DUP/SUBSUMED candidates the gate refused (V268-31)`).

- [ ] **Step 6: Commit the batch (gate step 2)**

Finish `.test-audit/msg-<suite>-dup-<k>.txt`: first line `test(v268): drop <n> duplicate/subsumed tests in <suite> (V268-31)`, a blank line, the pair lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/select_tests.py scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-<suite>-dup-<k>.txt
echo "V268-31 <suite> batch <k> (<DUP|SUBSUMED>): deleted <m>, kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/`, any `golden/` directory or the helper modules named in part 6's header. Repeat Steps 2–6 until both buckets list `0 candidate(s)` in every suite outside `[keep]`.

- [ ] **Step 7: Record the task in `## Results`**

```bash
G="admin admin-core admin-perf admin-snapshots"
python scripts/dev/test_audit.py analyse $G
python .test-audit/phase2_list.py DUP $G
python .test-audit/phase2_list.py SUBSUMED $G
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 candidate(s)` for both buckets in every suite; `--check` exits 0. Under `## Results` → `### Phase 2 — batches` (add heading and the header row `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` plus `|---|---|---|---|---|---|---|---|` if absent), append one row per suite and bucket that had candidates: `| V268-31 | <suite> | DUP | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |` (and the `SUBSUMED` row), and below the table one line: `V268-31 mutate verdicts: <p> PASS, <f> FAIL, <u> UNPROVABLE`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 admin DUP/SUBSUMED results (V268-31)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-32: Admin group: fixtures to the narrowest shared `conftest.py`

**Model:** sonnet — a scripted scan finds setup copied into three or more files of one directory; each move follows fixed rules, including the fixture-shadowing and imported-name checks, and is gated in every suite under the target `conftest.py` with a smoke run of the suites that import it.

**Files:**
- Modify: `tests/admin/conftest.py`, `tests/admin_perf/conftest.py` (new fixtures appended; existing fixtures and constants untouched — other suites import them)
- Create (only if Step 2 names it): `tests/admin_snapshots/conftest.py`
- Modify: the test files under `tests/admin/`, `tests/admin_perf/`, `tests/admin_snapshots/` whose copies move (copy deleted; tests calling a moved helper request its factory fixture instead)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/fixture_scan.py`, `.test-audit/msg-admin-fixtures-<k>.txt`

**Interfaces:**
- Consumes: `shapes.records_for_file(path, repo)` (V268-2: `TestRecord.nodeid`, `.markers`); `protect.load_keep()`, `protect.protection_reason(nodeid, markers, keep)` (V268-1); CLI `gate ... --promote`, `inventory --check`; the working `.test-audit/` state V268-31 promoted.
- Produces: shared fixtures and factory fixtures in the admin directories' `conftest.py` files; promoted `.test-audit/` state; rows in `### Phase 2 — batches`. No `[keep]` entries (fixture groups are not report candidates).

- [ ] **Step 1: Check the preconditions**

```bash
grep -n "V268-31" .superpowers/sdd/progress.md | tail -n 3
python scripts/dev/test_audit.py inventory --check
git grep -n -E "^def |^async def |^[A-Z_]+ *=" -- tests/admin/conftest.py tests/admin_perf/conftest.py
ls tests/admin_snapshots/conftest.py 2>/dev/null || echo "no admin_snapshots conftest yet"
```

Expected: V268-31 finished (its Results commit or `V268-31: no candidates`); `--check` exits 0. Keep the printed names: they are the conftest names no move may reuse or edit. Otherwise stop and report (bucket order: fixtures last).

- [ ] **Step 2: Write and run the fixture scan, one directory at a time**

Create `.test-audit/fixture_scan.py` (gitignored scratch; other fixture tasks write the same file, overwrite it):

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

Run it per directory (never all three at once: a group spanning two of them would name `tests` as narrowest, and the root `conftest.py` is outside this group):

```bash
python .test-audit/fixture_scan.py tests/admin
python .test-audit/fixture_scan.py tests/admin_perf
python .test-audit/fixture_scan.py tests/admin_snapshots
```

Expected: zero or more `==` groups per directory, each `narrowest` equal to that directory. No group anywhere: append `V268-32: no candidates` to `.superpowers/sdd/progress.md` and stop. One batch = one target `<dir>/conftest.py`, up to 5 groups, most files first; directories in the order above.

- [ ] **Step 3: Move each group of the batch**

Read every copy first; the scan matched bodies exactly, but check that each copy is used the same way.

1. **Imported-name check.** For every copy: `git grep -n -w "<copy name>" -- tests ':!<copy file>'`. A hit importing it from that file (`tests/admin_market/`, `tests/admin_perf/`, `tests/admin_snapshots/`, `tests/live_api/`, `tests/commands/` import admin helpers today) means that copy stays in its file; if fewer than 3 files' copies remain movable, the whole group is `not moved: imported by <importing file>` (note it for Step 7).
2. **Shadowing check.** Pick the target name: the most common name in the group (a helper's factory fixture is the helper's name without a leading `_`, e.g. `_seed_trade` → `seed_trade`). Then:

   ```bash
   git grep -n -E "def <target name>\b|^<target name> *=" -- tests/conftest.py tests/admin/conftest.py tests/admin_perf/conftest.py tests/admin_snapshots/golden_book.py tests/admin_perf/golden_book.py
   git grep -l -w "<target name>" -- <dir>
   ```

   The name must not be in Step 1's list, in `tests/conftest.py`, or among the names `tests/admin_snapshots/golden_book.py` and `tests/admin_perf/conftest.py` import from `tests/admin/conftest.py`. If any file under `<dir>` uses `<target name>` without being one of the group's files, the new fixture would replace whatever that file resolves today: pick another name (`<target name>_v268` is not allowed; use a descriptive one such as `seed_open_trade`) and re-run the check.
3. **Fixture group**: append one copy to `<dir>/conftest.py` under the target name, with a docstring line `(v268: moved from <n> test files)` and any import it needs added to the import block. For `tests/admin_snapshots/conftest.py` (new), start the file with the module docstring `"""Shared fixtures for tests/admin_snapshots/ (v268: moved from <n> test files)."""` and `import pytest`; it must not import `tests/admin/conftest.py` fixtures (the test files already get them through `golden_book.py`). Delete every copy. In a file whose copy had another name, rename that parameter in each test requesting it.
4. **Helper group** (a plain function): move it into the conftest as a private module-level function, and add a factory fixture returning it:

   ```python
   def _seed_trade(ticker: str = "AAPL", status: str = "open", **overrides):
       ...  # the helper's body, unchanged


   @pytest.fixture
   def seed_trade():
       """Factory (v268: moved from test_a.py, test_b.py, test_c.py)."""
       return _seed_trade
   ```

   In each file, delete the copy, add `seed_trade` to the parameters of every test (or fixture) calling it, and call `seed_trade(...)`. A helper called at import time (inside a `parametrize` list or a module constant) or from a class's `setup_method` cannot take a fixture: leave every copy of that group in place and note `not moved: import-time use` for Step 7.
5. Remove any import a file no longer uses.

```bash
python scripts/dev/testrun.py file <each edited test file>
python -m py_compile <dir>/conftest.py
```

Expected: every edited file `0 failed`, `0 xfailed`. Write one line per group into `.test-audit/msg-admin-fixtures-<k>.txt`: `fixture <target name> -> <dir>/conftest.py (from <file>, <file>, <file>)`.

- [ ] **Step 4: Complexity and manifest**

```bash
python scripts/dev/complexity_gate.py --update
python scripts/dev/complexity_gate.py
python -c "import sys; sys.path.insert(0, 'scripts/dev'); import suites; print(suites.problems() or 'manifest sound')"
```

Expected: both gate runs exit 0 (a moved helper keeps its complexity; a new entry ≥ 15 is split into helpers); `manifest sound` (`conftest.py` is not a test file; no suite row changes).

- [ ] **Step 5: Gate the batch in every suite under the conftest (gate steps 1, 4) and smoke its importers**

Suites per target, gated in this order, then smoke-run:

| target | gate (`--promote`) | smoke run only (`testrun.py suite`) |
|---|---|---|
| `tests/admin/conftest.py` | `admin`, then `admin-core` | `admin-perf`, `admin-snapshots`, `live-api`, `refresher` (their conftests or `golden_book.py` import it) |
| `tests/admin_perf/conftest.py` | `admin-perf` | none |
| `tests/admin_snapshots/conftest.py` | `admin-snapshots` | none |

For each gated suite in turn, dispatch the `test-runner` agent (one dispatch at a time) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate <suite> --before .test-audit/<suite>.coverage --promote
```

and ask for the messages and the final `GATE PASS`/`GATE FAIL` line. A suite with `.skips.json` `local` ≠ `ci` needs `/replicate-prod-db` first (once per task). Then, yourself:

```bash
python scripts/dev/testrun.py suite <each gated suite>
python scripts/dev/testrun.py suite <each smoke suite>
python scripts/dev/testrun.py suites
```

Expected: `GATE PASS` in every gated suite (no test vanished; a rising skip count would show a fixture now failing to set up); every gated and smoke suite `0 failed`, `0 xfailed`; each gated suite's function count unchanged (moves add or remove no `def test_`). Smoke suites' `.test-audit/` state is not touched.

**On any failure**: `git checkout HEAD -- <every path this batch edited>` and `git clean -f tests/admin_snapshots/conftest.py` if this batch created it, drop the group that caused it (note `not moved: gate <first failing message>` for Step 7), and redo Steps 3–5 for the rest of the batch.

- [ ] **Step 6: Commit the batch (gate step 2)**

Finish `.test-audit/msg-admin-fixtures-<k>.txt`: first line `test(v268): share <n> fixtures in <dir>/conftest.py (V268-32)`, a blank line, the group lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-admin-fixtures-<k>.txt
echo "V268-32 batch <k> (<dir>/conftest.py): moved <m> groups, not moved <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/`, any `golden/` directory or the helper modules named in part 6's header. Repeat Steps 3–6 per batch, re-running the batch directory's `python .test-audit/fixture_scan.py <dir>` before each.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python .test-audit/fixture_scan.py tests/admin
python .test-audit/fixture_scan.py tests/admin_perf
python .test-audit/fixture_scan.py tests/admin_snapshots
python scripts/dev/test_audit.py inventory --check
```

Expected: only groups noted `not moved` remain; `--check` exits 0. Under `## Results` → `### Phase 2 — batches` (add heading and the header row `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` plus `|---|---|---|---|---|---|---|---|` if absent), append `| V268-32 | admin (4 suites) | fixtures | <b> | unchanged | <m> groups moved | <q> not moved | <hash>..<hash> |`, and below the table one line per group not moved: `V268-32 not moved: <name> (<files>) — <reason>`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 admin fixtures results (V268-32)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

