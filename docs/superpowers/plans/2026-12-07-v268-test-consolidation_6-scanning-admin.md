# v268 — Test consolidation, part 6: Phase 2 batches for the scanning group (admin in part 6b)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-07-v268-test-consolidation-design.md](../specs/2026-12-07-v268-test-consolidation-design.md)
**Index:** [2026-12-07-v268-test-consolidation_0-index.md](2026-12-07-v268-test-consolidation_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Tasks V268-25..V268-28, the **scanning** group (suite `scanning`; one flat directory `tests/scanning/`, which already has a `conftest.py`), one task per bucket: V268-25 PARAM, V268-26 CONTRACT, V268-27 DUP/SUBSUMED, V268-28 fixtures. The **admin** group (suites `admin`, `admin-core`, `admin-perf`, `admin-snapshots`; V268-29..V268-32, same buckets) is in `_6b-admin.md`, split off at the line cap; the decisions below bind it too. **Read part 5's header (`_5-backtesting-planning.md`): the decisions it fixes bind these tasks** (a batch is at most 10 candidates of one suite and one bucket; analysis refreshed before every batch; stale collections re-taken; a merge into another suite gates the receiving suite first; `/replicate-prod-db` before the first gate of a suite with `local` ≠ `ci` skips; `mutate` before any DUP/SUBSUMED edit; rows in `## Results` → `### Phase 2 — batches`; a bucket with no candidates gets a progress line and no commit). The controller dispatches the groups by the Phase 2 order table in the spec's `## Results`, not in ledger order. The scanning and admin groups share no suite and may run as a pair, or beside the backtesting or planning group (the second to commit rebases on the first: all append to `tests/.audit-keep.toml`). Every task needs V268-15; CONTRACT tasks also need V268-16. All work runs in the worktree `.claude/worktrees/v268-test-consolidation`; every path and command below is relative to that worktree's root. Commits carry author and committer `caominhgiahuy@gmail.com`.

Python listings below separate top-level definitions with one blank line to keep this file compact; write them to disk with PEP 8's two.

Decisions this part adds (scanning and admin test files are imported by other groups' tests; part 5's rules did not need these):

- **Imported names stay.** Before deleting, renaming or moving any module-level name (test, helper, constant, fixture) of a file in the group, run `git grep -n -w "<name>" -- tests ':!<that file>'`. A hit that imports it (`from tests.<pkg>.<module> import ... <name>`, or a conftest re-exporting it) means the name stays where it is, unchanged: a PARAM or DUP member that is imported elsewhere is kept (`[keep]` `"imported by <importing file>"`), a fixture or helper group lists it as `not moved: imported by <importing file>`. Known importers today: `tests/analysis_cache/` (its `conftest.py` re-exports `_no_live_earnings`, `sample_scenario`, `stub_batch_fetch` from `tests/scanning/conftest.py`; its tests import `_structured_df`, `_scan_with_funnel`, `tests/scanning/v245_golden_cases.py`), `tests/backtesting/` (`_structured_df`, `_Log`, `_Store`), `tests/commands/` (`make_plan_v2`, `tests.admin.test_api_v1_trades._plan`/`_trade`), `tests/db/` (`_scenario`, `scenario_matrix`), `tests/market/test_frame_memo.py` (`v245_golden_cases`), and for admin: `tests/admin_perf/`, `tests/admin_snapshots/golden_book.py`, `tests/admin_market/`, `tests/live_api/` (they import `tests/admin/conftest.py` fixtures, `tests/admin/api_v1_contract.py` and helpers of `test_api_v1_trades.py` and `test_badge_decay_surface.py`). The gate is per suite and never runs those importers, so this check is the only guard.
- **Helper modules that are not `test_*.py` are not edited**: `tests/scanning/v245_golden_cases.py`, `tests/admin/api_v1_contract.py`, `tests/admin/access_expectations.py`, `tests/admin_perf/golden_book.py`, `tests/admin_perf/analytics_endpoints.py`, `tests/admin_perf/record_golden.py`, `tests/admin_snapshots/golden_book.py`, `tests/admin_snapshots/record_golden.py`, and every file under a `golden/` directory. `git status --short` before each commit shows none of them.
- **Existing conftest fixtures keep their names and bodies**: a fixture move adds to `tests/scanning/conftest.py` or `tests/admin/conftest.py`, never renames or edits what is there (other suites' conftests import those names).

# Phase 2 — Scanning group

### Task V268-25: Scanning group: PARAM (`scanning`)

**Model:** sonnet — mechanical merges of tests that differ only in literals, each checked by a scripted gate; the keep rules below, including the imported-name check, cover the judgement calls.

**Files:**
- Modify: the test files under `tests/scanning/` named by the suite's `PARAM` candidates (which files is decided by Step 3, not in advance)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not merged, reason each)
- Modify: `tests/suites.toml` (only if `suites.problems()` reports a path matching nothing; the suite's path is the directory, so this is not expected)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/msg-scanning-param-<k>.txt`

**Interfaces:**
- Consumes: `report.load_analysis` (V268-9); `collect.suite_file`, `collect.load_test_ids` (V268-6); `shapes.records_for_suite` (V268-2); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; `suites.problems`, `suites.count_tests`, `suites.paths_for`; the promoted `.test-audit/scanning.coverage`/`.tests.json`/`.skips.json` from Phase 1.
- Produces: suite `scanning` with no `PARAM` candidate outside `[keep]`; its working `.test-audit/` state promoted per batch (V268-26 gates against it); rows in `### Phase 2 — batches`.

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
python scripts/dev/test_audit.py analyse scanning
python .test-audit/phase2_list.py PARAM scanning
```

Expected: one `== scanning` line. `STALE` (its test list changed outside this plan's batches): dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect scanning --force && python scripts/dev/test_audit.py skips scanning`, then re-run both commands. `skips` with `local` ≠ `ci` (`tests/scanning/test_runstate_db.py` reaches the local Postgres): run `/replicate-prod-db` once before the first gate (Step 5). `0 PARAM candidate(s)`: append `V268-25: no candidates` to `.superpowers/sdd/progress.md` and stop (no commit).

A batch is at most 10 candidates, in the printed order. Note the `functions` number before the first batch.

- [ ] **Step 2: Refresh the batch's list**

Before every batch (the previous batch's `--promote` changed node ids and footprints):

```bash
python scripts/dev/test_audit.py analyse scanning
python .test-audit/phase2_list.py PARAM scanning
```

Take the first (up to) 10 candidates. Read every member test in full before editing.

- [ ] **Step 3: Merge each candidate into one parametrised test**

A `PARAM` candidate's members have the same shape hash: the same calls, attributes, fixtures and helpers, differing only in literals. For each candidate:

1. **Imported-name check** (this part's header): for every member, `git grep -n -w "<member name>" -- tests ':!<member file>'`. A hit importing it: add every member id to `[keep]` with `"param: imported by <importing file>"` and move on.
2. **Pick the home.** All members in one file: that file, at the first member's position. Members in two files: the file holding most members (tie: the file whose stem names the module under test). Every scanning file belongs to suite `scanning`, so no cross-suite gate order arises.
3. **Keep instead of merging** (add every member id to `[keep]` with the quoted reason) when: members sit in different classes whose `setup_method`/class fixtures differ (`"param: class setup differs"`); a member is already parametrised under different argnames (`"param: already parametrised with other argnames"`); the merge needs more than 6 argnames (`"param: <n> argnames; merged test unreadable"`); a member is `async def` and another is not (`"param: sync/async mix"`); a member reads a case from `tests/scanning/v245_golden_cases.py` by name and the others do not (`"param: golden-case member"`).
4. **Write the merged function.** Argnames are the literals that differ, named after their role; every case is a `pytest.param(..., id="<id>")`. The id is the member's name minus the members' common prefix (e.g. `test_gate_blocks_thin_volume` → `blocks_thin_volume`), plus `-<plan id or bug>` when the member's docstring or name names one. A member's own marks (`skipif`, `slow`) move to `pytest.param(..., marks=...)`. The function's name is the members' common prefix with a trailing `_` removed, or the most general member's name when that prefix is too short to read (`test_`); it must not clash with a name already in the file. Its docstring lists every merged member with the first line of that member's docstring (provenance, spec §2). Members already parametrised under the same argnames: their cases join the list, ids unchanged.
5. **Delete the members**, then any import or module constant only they used (run the imported-name check on each such constant first; an imported constant stays).

Illustration (the names are not repo symbols; the shape is what to write):

```python
# before: tests/scanning/test_example_gate.py
def test_gate_blocks_thin_volume(sample_scenario):
    """v137: a sub-threshold volume ratio drops the scenario."""
    assert volume_gate(sample_scenario, ratio=0.4) is False


def test_gate_passes_normal_volume(sample_scenario):
    assert volume_gate(sample_scenario, ratio=1.2) is True


# after
@pytest.mark.parametrize(("ratio", "expected"), [
    pytest.param(0.4, False, id="blocks_thin_volume-v137"),
    pytest.param(1.2, True, id="passes_normal_volume"),
])
def test_gate(sample_scenario, ratio, expected):
    """Merged (v268) from test_gate_blocks_thin_volume (v137: a sub-threshold volume
    ratio drops the scenario) and test_gate_passes_normal_volume."""
    assert volume_gate(sample_scenario, ratio=ratio) is expected
```

After the batch's edits, read off the new case ids:

```bash
python -m pytest -o addopts= -p no:cacheprovider --collect-only -q <each edited file> | grep "::<merged name>\["
python scripts/dev/testrun.py file <each edited file>
```

Expected: one collected case per former member; every edited file `0 failed`, `0 xfailed`. Write one commit line per member into `.test-audit/msg-scanning-param-<k>.txt` (`k` = batch number): `<old node id> -> <file>::<merged name>[<id>]`.

- [ ] **Step 4: Manifest and complexity**

```bash
python -c "import sys; sys.path.insert(0, 'scripts/dev'); import suites; print(suites.problems() or 'manifest sound')"
python scripts/dev/complexity_gate.py --update
```

Expected: `manifest sound` (a merge deletes functions, never whole files). `--update` only drops entries. If Step 3 emptied a file, delete it only after `git grep -n -e "<path>" -e "<stem>" -- scripts tests .claude .github docs ':!docs/superpowers' README.md AGENTS.md CLAUDE.md` is clean or every hit is fixed in this batch (a `DATA_READERS` row in `scripts/dev/select_tests.py`; `tests/dev/test_select_tests.py` cases naming the file).

- [ ] **Step 5: Gate the batch (gate steps 1, 4)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate scanning --before .test-audit/scanning.coverage --promote
```

and ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line. Then, yourself:

```bash
python scripts/dev/testrun.py suite scanning
python scripts/dev/testrun.py suites
python scripts/dev/testrun.py file tests/dev/test_suites.py
```

Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed`; its function count lower than before the batch (by the candidates' `removable` sum minus kept ones); `tests/dev/test_suites.py` `0 failed`.

**On any failure**, restore the batch's last green state and keep the candidate that caused it:

```bash
git checkout HEAD -- <every path this batch edited>
```

add the candidate's member ids to `[keep]` with `"gate: <first failing message>"` (e.g. `"gate: lost swingbot/core/scanning/scan_run.py:412"`), redo Steps 3–5 for the batch's other candidates, and if none remain commit only the `[keep]` lines (`test(v268): keep scanning PARAM candidates the gate refused (V268-25)`). The gate promotes only on a pass, so `.test-audit/scanning.coverage` is still the pre-batch state.

- [ ] **Step 6: Commit the batch (gate step 2)**

Finish `.test-audit/msg-scanning-param-<k>.txt`: first line `test(v268): parametrise <n> test groups in scanning (V268-25)`, a blank line, the commit lines from Step 3, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-scanning-param-<k>.txt
echo "V268-25 scanning batch <k>: merged <m> groups (-<r> functions), kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/` or the header's helper modules. Repeat Steps 2–6 until the suite lists `0 PARAM candidate(s)` outside `[keep]`.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python scripts/dev/test_audit.py analyse scanning
python .test-audit/phase2_list.py PARAM scanning
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 PARAM candidate(s)`; `--check` exits 0 (a `MISSING` id means a protected test was edited away: restore it from the last commit that had it and report).

In the spec's `## Results`, under `### Phase 2 — batches` (add the heading and table header if no Phase 2 task has yet), append one row:

```markdown
### Phase 2 — batches

| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |
|---|---|---|---|---|---|---|---|
| V268-25 | scanning | PARAM | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |
```

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 scanning PARAM results (V268-25)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-26: Scanning group: CONTRACT

**Model:** sonnet — moves one test body per contract into a shared base class with a builder per implementation; the decision rules (genuine contract, registry or not, host file, imported names) are fixed below.

**Files:**
- Create: `tests/_contracts/<feature>_contract.py`, one per accepted candidate (`<feature>` chosen in Step 3)
- Modify: the test files under `tests/scanning/` holding the candidates' members (members deleted; the host file gains the `Test<Feature>Contract` class)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not merged, reason each)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/msg-scanning-contract-<k>.txt`

**Interfaces:**
- Consumes: `tests._contracts.registry_params(names) -> list`, `tests._contracts.assert_registry_complete(registry, covered, *, what)` (V268-16); `report.load_analysis` (V268-9); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; the working `.test-audit/` state V268-25 promoted.
- Produces: `tests/_contracts/<feature>_contract.py` modules (base class `<Feature>Contract`, never named `Test*`); suite `scanning` with no `CONTRACT` candidate outside `[keep]`; promoted `.test-audit/` state for V268-27; rows in `### Phase 2 — batches`.

- [ ] **Step 1: Check the preconditions and the list helper**

```bash
git log --oneline -n 80 | grep -E "\(V268-1[56]\)" | head -4
test -f tests/_contracts/__init__.py && echo "contracts package present"
grep -n "V268-25" .superpowers/sdd/progress.md | tail -n 3
python scripts/dev/test_audit.py inventory --check
```

Expected: V268-15 and V268-16 commits; `contracts package present`; V268-25 finished (its Results commit or `V268-25: no candidates`); `--check` exits 0. Otherwise stop and report (bucket order: PARAM before CONTRACT).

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
python scripts/dev/test_audit.py analyse scanning
python .test-audit/phase2_list.py CONTRACT scanning
```

Expected: one `== scanning` line. `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect scanning --force && python scripts/dev/test_audit.py skips scanning`, then re-run both commands. `skips` with `local` ≠ `ci`: run `/replicate-prod-db` once before the first gate. `0 CONTRACT candidate(s)`: append `V268-26: no candidates` to `.superpowers/sdd/progress.md` and stop. Note the `functions` number before the first batch.

- [ ] **Step 2: Refresh the batch's list**

Before every batch: `python scripts/dev/test_audit.py analyse scanning` then `python .test-audit/phase2_list.py CONTRACT scanning`. Take the first (up to) 10 candidates and read every member in full, plus the production module each one imports.

- [ ] **Step 3: Decide each candidate**

A `CONTRACT` candidate is one shape (`shape <hash> across <n> classes/modules`) or one test name sharing a repo import (`name <test> across <n> ...`) in three or more owners (file + class) of the suite. For each:

1. **Imported-name check** (this part's header): `git grep -n -w "<member name>" -- tests ':!<member file>'` per member. A hit importing it: `[keep]` every member id with `"contract: imported by <importing file>"`.
2. **Is it one contract?** Yes when every member checks the same promise of a different implementation of one interface (strategy passes, scan stages, embed builders, alert formatters sharing a base, protocol or registry). No when the members share only a name or a helper and test unrelated behaviour: add every member id to `[keep]` with `"contract: name coincidence, unrelated behaviour"`. Also keep (`"contract: per-implementation setup beyond one builder"`) when building each implementation needs more than one expression plus `tmp_path`/`monkeypatch`/`sample_scenario`/`stub_batch_fetch`. Members that each drive a full scan through `tests/scanning/v245_golden_cases.py` are golden cases, not a contract: `"contract: golden-case replay, kept per case"`.
3. **Feature name**: the interface's name in snake case (`strategy_pass`, `alert_embed`); the module is `tests/_contracts/<feature>_contract.py`, the base class `<Feature>Contract` (never `Test*`, so pytest collects it only where subclassed). One module may hold several candidates' tests when they share the interface.
4. **Registry or not**: `git grep -n -E "^[A-Z_]*(REGISTRY|ENGINES|ARMS|WRITERS|STRATEGIES|MODULES|STAGES|BUILDERS)[A-Z_]* *[:=]" -- <directory of the members' shared import>` (scanning members often import `swingbot/core/scanning/` or `swingbot/core/market/strategy_types.py`; `HORIZONS` there is a tuple of horizons, a registry only when the members are one test per horizon). A dict or tuple naming the implementations is the registry: **one host file** (the registry's natural test file in `tests/scanning/`) runs every implementation, its parameter list derived from the registry, plus a completeness test. No registry: **each member's file** subclasses the base and gives its own implementation, `registry_params(["<name>"])` putting the name in the id.
5. **Provenance**: the base class's docstring lists every merged member (`<file>::<name>`) with the first line of its docstring (bug, plan id or reason).

Illustration (the names are not repo symbols; the shape is what to write):

```python
# tests/_contracts/alert_embed_contract.py
"""Shared contract: every alert embed builder (v268 CONTRACT bucket)."""
from __future__ import annotations


class AlertEmbedContract:
    """Run by a Test* subclass that provides the ``impl`` fixture.

    Merged (v268) from tests/scanning/test_embed_long.py::test_title_names_ticker
    (v52: ticker missing from the push preview), tests/scanning/test_embed_short.py::test_title_names_ticker,
    tests/scanning/test_embed_strategy.py::test_title_names_ticker.
    """

    def test_title_names_ticker(self, impl):
        embed = impl(ticker="ACME")
        assert "ACME" in embed.title
```

Registry host (in the registry's test file):

```python
import pytest

from swingbot.core.scanning.example_embeds import BUILDERS as EMBED_BUILDERS
from tests._contracts import assert_registry_complete, registry_params
from tests._contracts.alert_embed_contract import AlertEmbedContract

BUILDERS = {
    "long": lambda **kw: EMBED_BUILDERS["long"](direction="long", **kw),
    "short": lambda **kw: EMBED_BUILDERS["short"](direction="short", **kw),
    "strategy": lambda **kw: EMBED_BUILDERS["strategy"](strategy="RSI", **kw),
}


class TestAlertEmbedContract(AlertEmbedContract):
    @pytest.fixture(params=registry_params(EMBED_BUILDERS))
    def impl(self, request):
        return BUILDERS[request.param]


def test_alert_embed_contract_covers_the_registry():
    assert_registry_complete(EMBED_BUILDERS, BUILDERS, what="alert embed builders")
```

No registry (in each member's file, its own implementation):

```python
class TestAlertEmbedContract(AlertEmbedContract):
    @pytest.fixture(params=registry_params(["long"]))
    def impl(self, request):
        return build_long_embed
```

Then delete the members from their files, and any import or helper only they used (each after the imported-name check). Member code that is specific to one implementation stays in that implementation's file as its own test. The autouse `_no_live_earnings` fixture of `tests/scanning/conftest.py` still applies to the host classes (they live under `tests/scanning/`).

After the edits:

```bash
python -m pytest -o addopts= -p no:cacheprovider --collect-only -q <each edited file> | grep "Contract::"
python scripts/dev/testrun.py file <each edited file>
python scripts/dev/testrun.py file tests/dev/test_contracts_pkg.py
```

Expected: one collected case per former member, each id naming its implementation (`...::TestAlertEmbedContract::test_title_names_ticker[long]`); every file `0 failed`, `0 xfailed`. Write one commit line per member into `.test-audit/msg-scanning-contract-<k>.txt`: `<old node id> -> <host file>::Test<Feature>Contract::<test>[<impl>]`.

- [ ] **Step 4: Manifest and complexity**

```bash
python -c "import sys; sys.path.insert(0, 'scripts/dev'); import suites; print(suites.problems() or 'manifest sound')"
python scripts/dev/complexity_gate.py --update
```

Expected: `manifest sound` (`tests/_contracts/` holds no `test_*.py`, so it needs no suite row). `--update` only drops entries; a new contract method at complexity ≥ 15 fails `python scripts/dev/complexity_gate.py`: split it into helpers. A member file left with no test is deleted (`git rm`) only after `git grep -n -e "<path>" -e "<stem>" -- scripts tests .claude .github docs ':!docs/superpowers' README.md AGENTS.md CLAUDE.md` is clean or every hit is fixed in this batch (an importer in another group is not fixed: the file stays).

- [ ] **Step 5: Gate the batch (gate steps 1, 4, 5)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate scanning --before .test-audit/scanning.coverage --promote
```

and ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line. (The gate lists tests statically, so the moved members count as vanished; their lines must be covered by the contract cases the suite now runs.) Then, yourself:

```bash
python scripts/dev/testrun.py suite scanning
python scripts/dev/testrun.py suites
python scripts/dev/testrun.py file tests/dev/test_suites.py
```

Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed`; its function count lower than before the batch (contract methods under `tests/_contracts/` are not counted; a completeness test adds one).

**On any failure**: `git checkout HEAD -- <every path this batch edited>` and `git clean -f tests/_contracts/<each new module>`, add the candidate's member ids to `[keep]` with `"gate: <first failing message>"`, redo Steps 3–5 for the batch's other candidates, and if none remain commit only the `[keep]` lines (`test(v268): keep scanning CONTRACT candidates the gate refused (V268-26)`).

- [ ] **Step 6: Commit the batch (gate step 2)**

Finish `.test-audit/msg-scanning-contract-<k>.txt`: first line `test(v268): <n> shared contracts in scanning (V268-26)`, a blank line, the commit lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-scanning-contract-<k>.txt
echo "V268-26 scanning batch <k>: <m> contracts (-<r> functions), kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/` or the header's helper modules. Repeat Steps 2–6 until the suite lists `0 CONTRACT candidate(s)` outside `[keep]`.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python scripts/dev/test_audit.py analyse scanning
python .test-audit/phase2_list.py CONTRACT scanning
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 CONTRACT candidate(s)`; `--check` exits 0. Under `## Results` → `### Phase 2 — batches` (add heading and the header row `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` plus `|---|---|---|---|---|---|---|---|` if absent), append `| V268-26 | scanning | CONTRACT | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |`, and below the table one line per new module: `` `tests/_contracts/<feature>_contract.py` — <n> implementations, registry `<dotted name>` or "none" ``.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 scanning CONTRACT results (V268-26)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-27: Scanning group: DUP/SUBSUMED

**Model:** sonnet — each deletion is decided by reading two tests against fixed rules and proven by the mutation spot-check and the gate; no design calls.

**Files:**
- Modify: the test files under `tests/scanning/` holding the suite's `DUP`/`SUBSUMED` candidates (deleted tests removed; survivors gain any assertion only the deleted copy had)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not deleted, reason each)
- Modify: `scripts/dev/select_tests.py` (only when a deleted file is named in a `DATA_READERS` row)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/msg-scanning-dup-<k>.txt`

**Interfaces:**
- Consumes: CLI `mutate <deleted> <survivor> --suite <suite>` (V268-12b: prints `PASS|FAIL|UNPROVABLE: counting=n killed=m`, exit 0/1/2; reads the deleted test's footprint from `.test-audit/<suite>.coverage`); `report.load_analysis` (V268-9); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; the working `.test-audit/` state V268-26 promoted.
- Produces: suite `scanning` with no `DUP`/`SUBSUMED` candidate outside `[keep]`; promoted `.test-audit/` state for V268-28; rows in `### Phase 2 — batches`.

- [ ] **Step 1: Check the preconditions and the list helper**

```bash
grep -n "V268-26" .superpowers/sdd/progress.md | tail -n 3
python scripts/dev/test_audit.py inventory --check
```

Expected: V268-26 finished (its Results commit or `V268-26: no candidates`); `--check` exits 0. Otherwise stop and report (bucket order: CONTRACT before DUP/SUBSUMED).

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
python scripts/dev/test_audit.py analyse scanning
python .test-audit/phase2_list.py DUP scanning
python .test-audit/phase2_list.py SUBSUMED scanning
```

Expected: one `== scanning` line per bucket. `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect scanning --force && python scripts/dev/test_audit.py skips scanning`, then re-run the three commands (a stale coverage file would make `mutate` read the wrong footprint). `skips` with `local` ≠ `ci`: run `/replicate-prod-db` once before the first `mutate` (mutants run DB tests too). Both buckets at `0 candidate(s)`: append `V268-27: no candidates` to `.superpowers/sdd/progress.md` and stop. Note the `functions` number before the first batch.

`DUP` batches come first, then `SUBSUMED`; each batch is at most 10 candidates of one bucket.

- [ ] **Step 2: Refresh the batch's list**

Before every batch: `python scripts/dev/test_audit.py analyse scanning` then `python .test-audit/phase2_list.py <DUP|SUBSUMED> scanning`. Take the first (up to) 10 candidates; skip one whose survivor this batch already deletes (it reappears re-paired in the next batch). Read both tests of every pair in full.

- [ ] **Step 3: Decide each pair, prove it, then delete**

A `DUP` candidate's `nodeids` share the survivor's footprint, inputs and asserted outcomes; a `SUBSUMED` candidate's one test covers a strict subset of its survivor's footprint, with the same inputs, and the survivor's outcome set holds every one of its outcomes. For each deleted id `D` and its survivor `S`:

1. **Imported-name check** (this part's header): `git grep -n -w "<D's function name>" -- tests ':!<D's file>'`. A hit importing it: keep `D`, `[keep]` `"dup: imported by <importing file>"`.
2. **DUP: keep the stronger copy.** Count each test's distinct `assert` statements. The tool picked `S` by natural home; when `D` has more distinct assertions than `S`, swap them (`D` survives, `S` is deleted; run the imported-name check on the new `D`); on a tie keep the tool's choice. Copy every assertion only the deleted copy has into the survivor, adapted to the survivor's variable names, and run the survivor alone: `python -m pytest -o addopts= -p no:cacheprovider -q "<S>"` must pass.
3. **SUBSUMED: same outcome, or keep.** `S` must assert the same thing on the same value: same call, same expected literal or tolerance. When it asserts a weaker form (`len(alerts) > 0` against `len(alerts) == 2`, `is not None` against an exact value, a funnel-count check against the exact drop reason), keep `D`: `[keep]` `"subsumed: survivor asserts a weaker form; narrow test gives the precise failure"`.
4. **Mutation spot-check (gate step 3)**, before any deletion:

   ```bash
   python scripts/dev/test_audit.py mutate "<D>" "<S>" --suite scanning
   ```

   Exit 0 (`PASS`): delete `D`. Exit 1 (`FAIL`): keep `D`, `[keep]` `"mutate: FAIL counting=<n> killed=<m> against <S>"`. Exit 2 (`UNPROVABLE`): keep `D`, `[keep]` `"mutate: unprovable against <S>"`. Undo any assertion you copied into `S` in step 2 when `D` is kept.
5. **Provenance**: when `D`'s name or docstring names a bug or plan id, add a line to `S`'s docstring: `Also covers (v268, merged from <D's name>): <D's first docstring line>.`
6. **Delete `D`**, then any import, fixture or constant only it used (each after the imported-name check; `tests/scanning/conftest.py` fixtures are never deleted, other suites import them).

Record per pair, in `.test-audit/msg-scanning-dup-<k>.txt`: `<D> -> <S>  (mutate PASS counting=<n> killed=<m>)`. A survivor that is parametrised is named with its case ids collapsed: `<S>[*]`.

```bash
python scripts/dev/testrun.py file <each edited file>
```

Expected: `0 failed`, `0 xfailed`.

- [ ] **Step 4: Manifest, references and complexity**

```bash
python -c "import sys; sys.path.insert(0, 'scripts/dev'); import suites; print(suites.problems() or 'manifest sound')"
python scripts/dev/complexity_gate.py --update
```

Expected: `manifest sound`. A file left with no test after the batch is deleted (`git rm <path>`) only after `git grep -n -e "<path>" -e "<stem>" -- scripts tests .claude .github docs ':!docs/superpowers' README.md AGENTS.md CLAUDE.md` is clean or every hit is fixed in this batch (a `DATA_READERS` row in `scripts/dev/select_tests.py` loses the target; `tests/dev/test_select_tests.py` cases naming the file point at the survivor's file). A file another group imports a helper from is never deleted, even with no test left: it stays as the helper's home. `--update` only drops entries.

- [ ] **Step 5: Gate the batch (gate steps 1, 4, 5)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate scanning --before .test-audit/scanning.coverage --promote
```

and ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line. Then, yourself:

```bash
python scripts/dev/testrun.py suite scanning
python scripts/dev/testrun.py suites
python scripts/dev/testrun.py file tests/dev/test_suites.py
```

plus `python scripts/dev/testrun.py file tests/dev/test_select_tests.py` when Step 4 touched `select_tests.py`. Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed`; its function count lower than before the batch by the number of deleted tests.

**On any failure**: `git checkout HEAD -- <every path this batch edited or deleted>`, add the pair's deleted id to `[keep]` with `"gate: <first failing message>"`, redo Steps 3–5 for the batch's other pairs (their `mutate` verdicts stand), and if none remain commit only the `[keep]` lines (`test(v268): keep scanning DUP/SUBSUMED candidates the gate refused (V268-27)`).

- [ ] **Step 6: Commit the batch (gate step 2)**

Finish `.test-audit/msg-scanning-dup-<k>.txt`: first line `test(v268): drop <n> duplicate/subsumed tests in scanning (V268-27)`, a blank line, the pair lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/select_tests.py scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-scanning-dup-<k>.txt
echo "V268-27 scanning batch <k> (<DUP|SUBSUMED>): deleted <m>, kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/` or the header's helper modules. Repeat Steps 2–6 until both buckets list `0 candidate(s)` outside `[keep]`.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python scripts/dev/test_audit.py analyse scanning
python .test-audit/phase2_list.py DUP scanning
python .test-audit/phase2_list.py SUBSUMED scanning
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 candidate(s)` for both buckets; `--check` exits 0. Under `## Results` → `### Phase 2 — batches` (add heading and the header row `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` plus `|---|---|---|---|---|---|---|---|` if absent), append one row per bucket that had candidates: `| V268-27 | scanning | DUP | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |` (and the `SUBSUMED` row), and below the table one line: `V268-27 mutate verdicts: <p> PASS, <f> FAIL, <u> UNPROVABLE`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 scanning DUP/SUBSUMED results (V268-27)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-28: Scanning group: fixtures to the narrowest shared `conftest.py`

**Model:** sonnet — a scripted scan finds setup copied into three or more files; each move follows fixed rules, including the fixture-shadowing and imported-name checks, and is gated in the suite under `tests/scanning/conftest.py`.

**Files:**
- Modify: `tests/scanning/conftest.py` (exists: `stub_batch_fetch`, `sample_scenario`, autouse `_no_live_earnings`; new fixtures are appended, the existing three are not touched — `tests/analysis_cache/conftest.py` imports them by name)
- Modify: the test files under `tests/scanning/` whose copies move (copy deleted; tests calling a moved helper request its factory fixture instead)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/fixture_scan.py`, `.test-audit/msg-scanning-fixtures-<k>.txt`

**Interfaces:**
- Consumes: `shapes.records_for_file(path, repo)` (V268-2: `TestRecord.nodeid`, `.markers`); `protect.load_keep()`, `protect.protection_reason(nodeid, markers, keep)` (V268-1); CLI `gate ... --promote`, `inventory --check`; the working `.test-audit/` state V268-27 promoted.
- Produces: shared fixtures and factory fixtures appended to `tests/scanning/conftest.py`; promoted `.test-audit/` state; rows in `### Phase 2 — batches`. No `[keep]` entries (fixture groups are not report candidates).

- [ ] **Step 1: Check the preconditions**

```bash
grep -n "V268-27" .superpowers/sdd/progress.md | tail -n 3
python scripts/dev/test_audit.py inventory --check
git grep -n -E "^def |^async def " -- tests/scanning/conftest.py
```

Expected: V268-27 finished (its Results commit or `V268-27: no candidates`); `--check` exits 0; the conftest lists `stub_batch_fetch`, `sample_scenario`, `_no_live_earnings` (and nothing renamed). Otherwise stop and report (bucket order: fixtures last).

- [ ] **Step 2: Write and run the fixture scan**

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

```bash
python .test-audit/fixture_scan.py tests/scanning
```

Expected: zero or more `==` groups, each `narrowest tests/scanning` (the directory is flat). No group: append `V268-28: no candidates` to `.superpowers/sdd/progress.md` and stop. A batch is up to 5 groups, most files first, all into `tests/scanning/conftest.py`.

- [ ] **Step 3: Move each group of the batch**

Read every copy first; the scan matched bodies exactly, but check that each copy is used the same way.

1. **Imported-name check.** For every copy: `git grep -n -w "<copy name>" -- tests ':!<copy file>'`. A hit importing it from that file (`tests/analysis_cache/`, `tests/backtesting/`, `tests/commands/`, `tests/db/` import scanning helpers today) means that copy stays in its file; if fewer than 3 files' copies remain movable, the whole group is `not moved: imported by <importing file>` (note it for Step 7).
2. **Shadowing check.** Pick the target name: the most common name in the group (a helper's factory fixture is the helper's name without a leading `_`, e.g. `_make_bars` → `make_bars`). Then:

   ```bash
   git grep -n -E "def <target name>\b" -- tests/conftest.py tests/scanning
   git grep -l -w "<target name>" -- tests/scanning
   ```

   The name must not be one of the conftest's existing fixtures (`stub_batch_fetch`, `sample_scenario`, `_no_live_earnings`) nor a name in `tests/conftest.py`. If any file under `tests/scanning/` uses `<target name>` without being one of the group's files, the new fixture would replace whatever that file resolves today (a broader fixture of that name, or a module of that name): pick another name (`<target name>_v268` is not allowed; use a descriptive one such as `make_breakout_bars`) and re-run the check.
3. **Fixture group**: append one copy to `tests/scanning/conftest.py` under the target name, with a docstring line `(v268: moved from <n> test files)` and any import the copy needs added to the conftest's import block. Delete every copy. In a file whose copy had another name, rename that parameter in each test requesting it.
4. **Helper group** (a plain function): move it into the conftest as a private module-level function, and add a factory fixture returning it:

   ```python
   def _make_bars(n: int = 120, close: float = 100.0, **overrides):
       ...  # the helper's body, unchanged


   @pytest.fixture
   def make_bars():
       """Factory (v268: moved from test_a.py, test_b.py, test_c.py)."""
       return _make_bars
   ```

   In each file, delete the copy, add `make_bars` to the parameters of every test (or fixture) calling it, and call `make_bars(...)`. A helper called at import time (inside a `parametrize` list or a module constant) or from a class's `setup_method` cannot take a fixture: leave every copy of that group in place and note `not moved: import-time use` for Step 7.
5. Remove any import a file no longer uses.

```bash
python scripts/dev/testrun.py file <each edited test file>
python -m py_compile tests/scanning/conftest.py
```

Expected: every edited file `0 failed`, `0 xfailed`. Write one line per group into `.test-audit/msg-scanning-fixtures-<k>.txt`: `fixture <target name> -> tests/scanning/conftest.py (from <file>, <file>, <file>)`.

- [ ] **Step 4: Complexity and manifest**

```bash
python scripts/dev/complexity_gate.py --update
python scripts/dev/complexity_gate.py
python -c "import sys; sys.path.insert(0, 'scripts/dev'); import suites; print(suites.problems() or 'manifest sound')"
```

Expected: both gate runs exit 0 (a moved helper keeps its complexity; a new entry ≥ 15 is split into helpers); `manifest sound` (`conftest.py` is not a test file; no suite row changes).

- [ ] **Step 5: Gate the batch (gate steps 1, 4) and smoke the importing suite**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate scanning --before .test-audit/scanning.coverage --promote
```

and ask for the messages and the final `GATE PASS`/`GATE FAIL` line (`/replicate-prod-db` first if `scanning.skips.json` has `local` ≠ `ci` and it has not run this task). Then, yourself:

```bash
python scripts/dev/testrun.py suite scanning
python scripts/dev/testrun.py suite analysis-cache
python scripts/dev/testrun.py suites
```

Expected: `GATE PASS` (no test vanished; a rising skip count would show a fixture now failing to set up); `scanning` `0 failed`, `0 xfailed`, its function count unchanged (moves add or remove no `def test_`); `analysis-cache` `0 failed`, `0 xfailed` (its `conftest.py` imports `tests/scanning/conftest.py`, so a broken import there shows here; it is a smoke run, not a gate, and its `.test-audit/` state is not touched).

**On any failure**: `git checkout HEAD -- <every path this batch edited>`, drop the group that caused it (note `not moved: gate <first failing message>` for Step 7), and redo Steps 3–5 for the rest of the batch.

- [ ] **Step 6: Commit the batch (gate step 2)**

Finish `.test-audit/msg-scanning-fixtures-<k>.txt`: first line `test(v268): share <n> fixtures in tests/scanning/conftest.py (V268-28)`, a blank line, the group lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-scanning-fixtures-<k>.txt
echo "V268-28 batch <k> (tests/scanning/conftest.py): moved <m> groups, not moved <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/` or the header's helper modules. Repeat Steps 3–6 per batch, re-running `python .test-audit/fixture_scan.py tests/scanning` before each.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python .test-audit/fixture_scan.py tests/scanning
python scripts/dev/test_audit.py inventory --check
```

Expected: only groups noted `not moved` remain; `--check` exits 0. Under `## Results` → `### Phase 2 — batches` (add heading and the header row `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` plus `|---|---|---|---|---|---|---|---|` if absent), append `| V268-28 | scanning | fixtures | <b> | unchanged | <m> groups moved | <q> not moved | <hash>..<hash> |`, and below the table one line per group not moved: `V268-28 not moved: <name> (<files>) — <reason>`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 scanning fixtures results (V268-28)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

