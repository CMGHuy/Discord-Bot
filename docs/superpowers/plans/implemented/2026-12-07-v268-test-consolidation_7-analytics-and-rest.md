# v268 — Test consolidation, part 7: Phase 2 batches for analytics and the remaining groups

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-07-v268-test-consolidation-design.md](../specs/2026-12-07-v268-test-consolidation-design.md)
**Index:** [2026-12-07-v268-test-consolidation_0-index.md](2026-12-07-v268-test-consolidation_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Tasks V268-33..V268-40 (with the `b` halves listed below): the **analytics** group in two tasks (V268-33 PARAM + CONTRACT, V268-34 DUP/SUBSUMED + fixtures) and every remaining suite group. A group task that held all four buckets would pass the 20 KB task cap, so each one is split the same way as analytics: `<id>` = PARAM then CONTRACT, `<id>b` = DUP/SUBSUMED then fixtures (V268-35/35b scripts, V268-36/36b discord, V268-37/37b market, V268-38/38b storage, V268-39/39b strategy, V268-40/40b small suites). The tasks that do not fit here continue in `_7b-*.md` (see the index's Parts table). The bucket order inside a group is fixed: `<id>` runs before `<id>b`.

**Two headers bind these tasks.** **Part 5's (`_5-backtesting-planning.md`)**: a batch is at most 10 candidates of one suite and one bucket; analysis refreshed before every batch; stale collections re-taken; a merge into another suite gates the receiving suite first; `/replicate-prod-db` before the first gate of a suite with `local` ≠ `ci` skips; `mutate` before any DUP/SUBSUMED edit; rows in `## Results` → `### Phase 2 — batches`; a bucket with no candidates gets a progress line and no commit. **Part 6's (`_6-scanning-admin.md`)**, adopted for every part-7 group by the controller: imported names stay (`git grep -n -w "<name>" -- tests ':!<file>'` before deleting, renaming or moving any module-level name; a hit that imports it keeps the name where it is); helper modules that are not `test_*.py` are never edited; existing conftest fixtures keep their names and bodies. The controller dispatches the groups by the Phase 2 order table in the spec's `## Results`, not in ledger order; two groups sharing no suite may run as a pair (the second to commit rebases on the first: all append to `tests/.audit-keep.toml`). Every task needs V268-15; every `<id>` task (it does CONTRACT) also needs V268-16. All work runs in the worktree `.claude/worktrees/v268-test-consolidation`; every path and command below is relative to that worktree's root. Commits carry author and committer `caominhgiahuy@gmail.com`.

Python listings below separate top-level definitions with one blank line to keep this file compact; write them to disk with PEP 8's two.

Decisions this part adds:

- **Never into the root conftest.** `tests/conftest.py` is loaded by every suite, and a per-suite gate cannot run them all. A fixture group whose narrowest directory is `tests` (copies in two group directories, or the `config` suite's `tests/test_*.py` files) is split per directory: the copies inside one directory move into that directory's `conftest.py` only when that directory alone holds 3 or more; the rest are `not moved: narrowest is tests/ root`.
- **Helper modules and data directories are never edited**: `tests/analytics/frozen_book_v250.py`, `tests/scripts/v229_fixtures.py`, `tests/commands/reply_harness.py`, every file under `tests/commands/parity_cases/`, `tests/market/fib_leg_fixtures.py`, `tests/market/fvg_frames.py`, `tests/market/structure_fixtures.py`, `tests/marketdata/daily_fakes.py`, `tests/edge/pullback_frames.py`, `tests/infra/swallowed_probe.py`, `tests/rollback/rollback_repo.py`, and everything under `tests/scripts/fixtures/`, `tests/backtest_scripts/golden/`, `tests/scout/fixtures/`. `git status --short` before each commit shows none of them.
- **Existing conftest fixtures stay as they are** (names and bodies): `tests/db/conftest.py` (root `tests/conftest.py` and `tests/dev/test_testrun_db_preflight.py` import it), `tests/history_store/conftest.py`, `tests/backtest_scripts/conftest.py`, `tests/admin_market/conftest.py` (`tests/admin_snapshots/` imports it), `tests/live_api/conftest.py`, `tests/analysis_cache/conftest.py` (re-exports `tests/scanning/conftest.py`). A fixture move appends to them.
- **Invariant-like tests are kept, not merged.** The report already leaves out tests V268-4 protected. A candidate member that is not protected but whose name or docstring says `lookahead`, `look-ahead`, `future bar`, `later bars`, `truncat` (on bars or frames, not display text), `parity` or `point-in-time` is kept: `[keep]` `"invariant-like: <word>; protect or clear in a V268-4 follow-up"`, and the id goes into the task's Results note for the controller (Handoff 4: when unsure, protect).
- **The timing test is never touched**: `tests/analytics/test_analytics_perf.py` is deselected from every collection (`collect.PERF_DESELECT`), so it has no footprint; a candidate naming it is kept (`"perf: deselected from collection, no footprint"`).

Known importers (from `git grep` on 2026-12-07; the per-candidate check is still run, these only say where hits are expected):

| group | imported test modules (importing directories) |
|---|---|
| analytics | `test_golden_partial_trade_metrics` (admin, tracking, edge, analytics), `test_override_fidelity_replay` (admin, scripts, analytics), `test_cancel_rows` (admin_snapshots), `test_runner_path` (planning, scripts), `test_partials` (admin), `test_stop_width_report`, `test_expectancy_attribution_report`, `test_expectancy_attribution_stats`, `test_override_fidelity_sessions`, `test_override_summary`, `test_view_bodies_dimension` (analytics) |
| scripts | `tests.scripts.test_export_json` (db), `test_heartbeat_watch` (scripts); `tests.backtest_scripts.test_emit_cohort_registry` (scripts), `test_replicate_idea`, `test_screen_level_context`, `test_measure_confluence_limit_clauses` (backtest_scripts) |
| discord | `tests.commands.test_trades_display` (scanning); `tests.presentation.test_risk_notice_lines` (admin, scanning), `test_feed_guards`, `test_gap_risk_line`, `test_market_on_open_alert` (presentation) |
| market | `tests.market.test_atr_band`, `test_fib_sr_confluence`, `test_squeeze_release_series`, `test_fade_entries`, `test_short_entries`, `test_fib_continuation`, `test_rescue_ema` (backtesting, planning, scanning, market); `tests.marketdata.test_fx_snap` (refresher, scripts), `test_fx`, `test_alpaca_provider`, `test_provider_router` (marketdata) |
| storage | `tests.tracking.test_account_reset` (scripts); `tests.history_store.test_fetch_alpaca_history` (history_store); `tests.db.conftest` (root conftest, dev) |
| strategy | `tests.scout.test_book_autopsy` (scripts), `test_export_script`, `test_reconcile_layer1_run`, `test_reconcile_records`, `test_reconcile_table` (scout) |
| small | `tests.refresher.test_loop` (db, refresher); `tests.admin_market.test_page_loads_never_fetch` and `tests.admin_market.conftest` (admin_market, admin_snapshots) |

# Phase 2 — Analytics and the remaining groups

### Task V268-33: Analytics: PARAM + CONTRACT (`analytics`)

**Model:** sonnet — mechanical merges (literal-only differences into `parametrize`, one promise of several implementations into a contract class), each proven by the scripted gate; the keep rules below cover the judgement calls.

The group: suite `analytics` = `tests/analytics/` (flat, about 76 test files, no `conftest.py`, 1,189 functions against the 1,200 cap — merges only lower it). Helper module `tests/analytics/frozen_book_v250.py` is never edited. Other groups import helpers from `test_golden_partial_trade_metrics.py` (`closed_case`, `load_golden`), `test_override_fidelity_replay.py` (`LAST_DAY`, `STOP_BAR`, `frame`, `plan`), `test_cancel_rows.py`, `test_runner_path.py`, `test_partials.py`; analytics files import each other too (this part's header table).

**Files:**
- Modify: the test files under `tests/analytics/` named by the suite's `PARAM` and `CONTRACT` candidates (which files is decided in Steps 2–3, not in advance)
- Create: `tests/_contracts/<feature>_contract.py`, one per accepted CONTRACT candidate (`<feature>` chosen in Step 3)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not merged, reason each)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/msg-analytics-<param|contract>-<k>.txt`

**Interfaces:**
- Consumes: `report.load_analysis` (V268-9); `collect.suite_file`, `collect.load_test_ids` (V268-6); `shapes.records_for_suite` (V268-2); `tests._contracts.registry_params(names) -> list`, `tests._contracts.assert_registry_complete(registry, covered, *, what)` (V268-16); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; `suites.problems`, `suites.count_tests`, `suites.paths_for`; the promoted `.test-audit/analytics.coverage`/`.tests.json`/`.skips.json` from Phase 1.
- Produces: suite `analytics` with no `PARAM` or `CONTRACT` candidate outside `[keep]`; `tests/_contracts/<feature>_contract.py` modules (base class `<Feature>Contract`, never `Test*`); the working `.test-audit/` state promoted per batch (V268-34 gates against it); rows in `### Phase 2 — batches`.

Order: Step 1; then Step 2 → 4 → 5 → 6 per PARAM batch until none is left; then Step 3 → 4 → 5 → 6 per CONTRACT batch until none is left; then Step 7.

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
python scripts/dev/test_audit.py analyse analytics
python .test-audit/phase2_list.py PARAM analytics
python .test-audit/phase2_list.py CONTRACT analytics
```

Expected: one `== analytics` line per bucket. `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect analytics --force && python scripts/dev/test_audit.py skips analytics`, then re-run the three commands. `skips` with `local` ≠ `ci` (some analytics readers reach the local Postgres): run `/replicate-prod-db` once before the first gate. A bucket at `0 candidate(s)`: append `V268-33 <PARAM|CONTRACT>: no candidates` to `.superpowers/sdd/progress.md` and skip that bucket's step. Note the `functions` number before the first batch.

- [ ] **Step 2: PARAM — merge one batch into parametrised tests**

Refresh first (the previous batch's `--promote` changed node ids and footprints): `python scripts/dev/test_audit.py analyse analytics` then `python .test-audit/phase2_list.py PARAM analytics`. Take the first (up to) 10 candidates; read every member in full. A `PARAM` candidate's members share one shape hash: the same calls, attributes, fixtures and helpers, differing only in literals. For each candidate:

1. **Imported-name check**: for every member, `git grep -n -w "<member name>" -- tests ':!<member file>'`. A hit importing it: `[keep]` every member id with `"param: imported by <importing file>"`.
2. **Keep instead of merging** (every member id into `[keep]`, quoted reason) when: a member is in `tests/analytics/test_analytics_perf.py` (`"perf: deselected from collection, no footprint"`); a member is invariant-like (this part's header: `"invariant-like: <word>; protect or clear in a V268-4 follow-up"`); members sit in classes whose `setup_method`/class fixtures differ (`"param: class setup differs"`); a member is already parametrised under other argnames (`"param: already parametrised with other argnames"`); the merge needs more than 6 argnames (`"param: <n> argnames; merged test unreadable"`); sync and `async def` members mix (`"param: sync/async mix"`); a member compares against a golden file (`load_golden`, a `golden/` path) and the others do not (`"param: golden-case member"`).
3. **Home**: the file holding most members (tie: the file whose stem names the module under test), at the first member's position.
4. **Write the merged function.** Argnames are the differing literals, named after their role; each case is `pytest.param(..., id="<id>")`, the id being the member's name minus the members' common prefix, plus `-<plan id or bug>` when the member's name or docstring names one. A member's own marks move to `pytest.param(..., marks=...)`. The function's name is the members' common prefix with a trailing `_` removed (the most general member's name when the prefix is just `test_`), never clashing with a name in the file. Its docstring lists every merged member with the first line of its docstring (provenance, spec §2). Members already parametrised under the same argnames: their cases join the list, ids unchanged.
5. **Delete the members**, then any import or module constant only they used (each after the imported-name check: an imported constant stays).

Illustration (names are not repo symbols; the shape is what to write):

```python
# before: tests/analytics/test_example_rate.py
def test_win_rate_counts_breakeven_as_loss():
    """v190: breakeven closes are losses for the win rate."""
    assert win_rate([0.0, 1.0]) == 0.5


def test_win_rate_all_winners():
    assert win_rate([1.0, 2.0]) == 1.0


# after
@pytest.mark.parametrize(("rs", "expected"), [
    pytest.param([0.0, 1.0], 0.5, id="counts_breakeven_as_loss-v190"),
    pytest.param([1.0, 2.0], 1.0, id="all_winners"),
])
def test_win_rate(rs, expected):
    """Merged (v268) from test_win_rate_counts_breakeven_as_loss (v190: breakeven
    closes are losses for the win rate) and test_win_rate_all_winners."""
    assert win_rate(rs) == expected
```

```bash
python -m pytest -o addopts= -p no:cacheprovider --collect-only -q <each edited file> | grep "::<merged name>\["
python scripts/dev/testrun.py file <each edited file>
```

Expected: one collected case per former member; every edited file `0 failed`, `0 xfailed`. Write one line per member into `.test-audit/msg-analytics-param-<k>.txt` (`k` = batch number): `<old node id> -> <file>::<merged name>[<id>]`.

- [ ] **Step 3: CONTRACT — move one batch into shared contract classes**

Refresh first: `python scripts/dev/test_audit.py analyse analytics` then `python .test-audit/phase2_list.py CONTRACT analytics`. Take the first (up to) 10 candidates; read every member and the production module it imports. A `CONTRACT` candidate is one shape (`shape <hash> across <n> classes/modules`) or one test name sharing a repo import (`name <test> across <n> ...`) in three or more owners (file + class). For each:

1. **Imported-name check** per member, as in Step 2 (`"contract: imported by <importing file>"`), and the Step 2 perf and invariant-like keeps.
2. **One contract?** Yes when every member checks the same promise of a different implementation of one interface (report renderers, view-body builders, metric calculators sharing a signature, markdown sections). No when they share only a name or helper: `[keep]` `"contract: name coincidence, unrelated behaviour"`. Keep also when building an implementation needs more than one expression plus `tmp_path`/`monkeypatch` (`"contract: per-implementation setup beyond one builder"`), or when each member checks its own golden file (`"contract: golden-case replay, kept per case"`).
3. **Feature name**: the interface in snake case; module `tests/_contracts/<feature>_contract.py`, base class `<Feature>Contract` (never `Test*`: pytest collects it only where subclassed). One module may hold several candidates' tests of one interface.
4. **Registry or not**: `git grep -n -E "^[A-Z_]*(REGISTRY|ENGINES|ARMS|WRITERS|STRATEGIES|MODULES|STAGES|BUILDERS|SECTIONS|VIEWS|REPORTS)[A-Z_]* *(:[^=]*)?=" -- swingbot/core/analytics scripts/reports`. A dict or tuple naming the implementations is the registry: **one host file** (the registry's natural test file) runs every implementation, its parameter list derived from the registry, plus a completeness test. A tuple of stage or label names (`swingbot/core/analytics/partials.py:FUNNEL_STAGES`) is a registry only when the members are one test per name. No registry: **each member's file** subclasses the base with its own implementation, `registry_params(["<name>"])` putting the name in the id.
5. **Provenance**: the base class docstring lists every merged member (`<file>::<name>`) with the first line of its docstring.

```python
# tests/_contracts/report_section_contract.py  (illustration; names are not repo symbols)
"""Shared contract: every analytics report section renderer (v268 CONTRACT bucket)."""
from __future__ import annotations


class ReportSectionContract:
    """Run by a Test* subclass that provides the ``impl`` fixture.

    Merged (v268) from tests/analytics/test_report_a.py::test_empty_rows_render_placeholder
    (v201: empty book crashed the report), tests/analytics/test_report_b.py::test_empty_rows_render_placeholder,
    tests/analytics/test_report_c.py::test_empty_rows_render_placeholder.
    """

    def test_empty_rows_render_placeholder(self, impl):
        assert "no rows" in impl([]).lower()
```

Registry host (in the registry's test file):

```python
import pytest

from swingbot.core.analytics.example_sections import SECTIONS
from tests._contracts import assert_registry_complete, registry_params
from tests._contracts.report_section_contract import ReportSectionContract

IMPLS = {"summary": SECTIONS["summary"], "by_month": SECTIONS["by_month"], "by_horizon": SECTIONS["by_horizon"]}


class TestReportSectionContract(ReportSectionContract):
    @pytest.fixture(params=registry_params(SECTIONS))
    def impl(self, request):
        return IMPLS[request.param]


def test_report_section_contract_covers_the_registry():
    assert_registry_complete(SECTIONS, IMPLS, what="analytics report sections")
```

No registry (in each member's file): `class TestReportSectionContract(ReportSectionContract):` with `@pytest.fixture(params=registry_params(["summary"]))` and `def impl(self, request): return render_summary`.

Then delete the members and any import or helper only they used (each after the imported-name check). Code specific to one implementation stays in its file as its own test.

```bash
python -m pytest -o addopts= -p no:cacheprovider --collect-only -q <each edited file> | grep "Contract::"
python scripts/dev/testrun.py file <each edited file>
python scripts/dev/testrun.py file tests/dev/test_contracts_pkg.py
```

Expected: one collected case per former member, each id naming its implementation; every file `0 failed`, `0 xfailed`. Write one line per member into `.test-audit/msg-analytics-contract-<k>.txt`: `<old node id> -> <host file>::Test<Feature>Contract::<test>[<impl>]`.

- [ ] **Step 4: Manifest and complexity (every batch)**

```bash
python -c "import sys; sys.path.insert(0, 'scripts/dev'); import suites; print(suites.problems() or 'manifest sound')"
python scripts/dev/complexity_gate.py --update
python scripts/dev/complexity_gate.py
```

Expected: `manifest sound` (`tests/_contracts/` holds no `test_*.py`); both gate runs exit 0 (`--update` only drops entries; a new contract method at complexity ≥ 15 is split into helpers). A file left with no test is deleted (`git rm`) only after `git grep -n -e "<path>" -e "<stem>" -- scripts tests .claude .github docs ':!docs/superpowers' README.md AGENTS.md CLAUDE.md` is clean or every hit is fixed in this batch (a `DATA_READERS` row in `scripts/dev/select_tests.py`; `tests/dev/test_select_tests.py` cases naming the file); a file another file imports from is never deleted.

- [ ] **Step 5: Gate the batch (gate steps 1, 4, 5)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate analytics --before .test-audit/analytics.coverage --promote
```

and ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line. Then, yourself:

```bash
python scripts/dev/testrun.py suite analytics
python scripts/dev/testrun.py suites
python scripts/dev/testrun.py file tests/dev/test_suites.py
```

plus `python scripts/dev/testrun.py file tests/dev/test_select_tests.py` when Step 4 touched `select_tests.py`. Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed` (`testrun.py suite` runs `test_analytics_perf.py` too; a timing failure there under load is re-run alone once, per `docs/claude/testing-cost.md`); its function count lower than before the batch (contract methods under `tests/_contracts/` count zero; a completeness test adds one).

**On any failure**: `git checkout HEAD -- <every path this batch edited>` and `git clean -f <each new tests/_contracts/ module>`, add the candidate's member ids to `[keep]` with `"gate: <first failing message>"` (e.g. `"gate: lost swingbot/core/analytics/partials.py:212"`), redo the batch's step for its other candidates, and if none remain commit only the `[keep]` lines (`test(v268): keep analytics <PARAM|CONTRACT> candidates the gate refused (V268-33)`). The gate promotes only on a pass.

- [ ] **Step 6: Commit the batch (gate step 2)**

Finish the batch's message file: first line `test(v268): parametrise <n> test groups in analytics (V268-33)` (PARAM) or `test(v268): <n> shared contracts in analytics (V268-33)` (CONTRACT), a blank line, the commit lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/select_tests.py scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-analytics-<param|contract>-<k>.txt
echo "V268-33 analytics <PARAM|CONTRACT> batch <k>: merged <m> groups (-<r> functions), kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/` or this part's helper modules.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python scripts/dev/test_audit.py analyse analytics
python .test-audit/phase2_list.py PARAM analytics
python .test-audit/phase2_list.py CONTRACT analytics
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 candidate(s)` for both buckets; `--check` exits 0 (a `MISSING` id means a protected test was edited away: restore it from the last commit that had it and report). Under `## Results` → `### Phase 2 — batches` (add the heading, the header row `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` and `|---|---|---|---|---|---|---|---|` if absent), append one row per bucket that had candidates, e.g. `| V268-33 | analytics | PARAM | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |`; below the table one line per new module (`` `tests/_contracts/<feature>_contract.py` — <n> implementations, registry `<dotted name>` or "none" ``) and one line `V268-33 invariant-like keeps: <ids or "none">`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 analytics PARAM + CONTRACT results (V268-33)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-34: Analytics: DUP/SUBSUMED + fixtures

**Model:** sonnet — each deletion is decided by reading two tests against fixed rules and proven by the mutation spot-check and the gate; each fixture move follows fixed shadowing and imported-name checks.

The group: suite `analytics` = `tests/analytics/` (flat, no `conftest.py` today; this task may create one). Helper module `tests/analytics/frozen_book_v250.py` is never edited; `tests/analytics/test_analytics_perf.py` is never edited (deselected from collection, no footprint). Other groups import helpers from `test_golden_partial_trade_metrics.py`, `test_override_fidelity_replay.py`, `test_cancel_rows.py`, `test_runner_path.py`, `test_partials.py` (this part's header table).

**Files:**
- Modify: the test files under `tests/analytics/` holding the suite's `DUP`/`SUBSUMED` candidates (deleted tests removed; survivors gain any assertion only the deleted copy had) and the files whose fixture copies move
- Create or modify: `tests/analytics/conftest.py` (only if Step 4 moves a group; new file)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every DUP/SUBSUMED candidate not deleted, reason each)
- Modify: `scripts/dev/select_tests.py` (only when a deleted file is named in a `DATA_READERS` row)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/fixture_scan.py`, `.test-audit/msg-analytics-<dup|fixtures>-<k>.txt`

**Interfaces:**
- Consumes: CLI `mutate <deleted> <survivor> --suite <suite>` (V268-12b: prints `PASS|FAIL|UNPROVABLE: counting=n killed=m`, exit 0/1/2); `report.load_analysis` (V268-9); `shapes.records_for_file(path, repo)` (V268-2); `protect.load_keep()`, `protect.protection_reason(nodeid, markers, keep)` (V268-1); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; the working `.test-audit/` state V268-33 promoted.
- Produces: suite `analytics` with no `DUP`/`SUBSUMED` candidate outside `[keep]`; shared fixtures in `tests/analytics/conftest.py`; promoted `.test-audit/` state; rows in `### Phase 2 — batches`.

Order: Step 1; Step 2 → 3 → 5 → 6 per DUP batch, then per SUBSUMED batch; then Step 4 → 5 → 6 per fixture batch; then Step 7.

- [ ] **Step 1: Check the preconditions and write the list helper**

```bash
grep -n "V268-33" .superpowers/sdd/progress.md | tail -n 3
python scripts/dev/test_audit.py inventory --check
```

Expected: V268-33 finished (its Results commit or both its `no candidates` lines); `--check` exits 0. Otherwise stop and report (bucket order).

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
python scripts/dev/test_audit.py analyse analytics
python .test-audit/phase2_list.py DUP analytics
python .test-audit/phase2_list.py SUBSUMED analytics
```

Expected: one `== analytics` line per bucket. `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect analytics --force && python scripts/dev/test_audit.py skips analytics`, then re-run the three commands (a stale coverage file makes `mutate` read the wrong footprint). `skips` with `local` ≠ `ci`: run `/replicate-prod-db` once before the first `mutate`. A bucket at `0 candidate(s)`: append `V268-34 <DUP|SUBSUMED>: no candidates` to `.superpowers/sdd/progress.md` and skip it. Note the `functions` number.

- [ ] **Step 2: DUP/SUBSUMED — decide each pair of one batch, prove it, delete**

Refresh first: `python scripts/dev/test_audit.py analyse analytics` then `python .test-audit/phase2_list.py <DUP|SUBSUMED> analytics`. `DUP` batches come first, then `SUBSUMED`; take the first (up to) 10 candidates, skipping one whose survivor this batch already deletes. Read both tests of every pair. A `DUP` candidate shares its survivor's footprint, inputs and asserted outcomes; a `SUBSUMED` candidate covers a strict subset of its survivor's footprint with the same inputs, and the survivor asserts every one of its outcomes. For each deleted id `D` and survivor `S`:

1. **Imported-name check**: `git grep -n -w "<D's function name>" -- tests ':!<D's file>'`. A hit importing it: keep `D`, `[keep]` `"dup: imported by <importing file>"`. Keep also when `D` or `S` is in `test_analytics_perf.py` (`"perf: deselected from collection, no footprint"`) or `D` is invariant-like (this part's header).
2. **DUP: keep the stronger copy.** Count each test's distinct `assert` statements; when `D` has more than `S`, swap them (re-run step 1 on the new `D`); a tie keeps the tool's choice. Copy every assertion only `D` has into `S`, adapted to `S`'s names, and run `python -m pytest -o addopts= -p no:cacheprovider -q "<S>"`: it must pass.
3. **SUBSUMED: same outcome, or keep.** `S` must assert the same thing on the same value (same call, same expected literal or tolerance). A weaker form (`> 0` against `== 2`, `is not None` against an exact value, a row count against exact row values, `pytest.approx` with a wider tolerance) keeps `D`: `[keep]` `"subsumed: survivor asserts a weaker form; narrow test gives the precise failure"`.
4. **Mutation spot-check (gate step 3)**, before any deletion:

   ```bash
   python scripts/dev/test_audit.py mutate "<D>" "<S>" --suite analytics
   ```

   Exit 0 (`PASS`): delete `D`. Exit 1: keep `D`, `[keep]` `"mutate: FAIL counting=<n> killed=<m> against <S>"`. Exit 2: keep `D`, `[keep]` `"mutate: unprovable against <S>"`. Undo any assertion copied into `S` when `D` is kept.
5. **Provenance**: when `D`'s name or docstring names a bug or plan id, add to `S`'s docstring: `Also covers (v268, merged from <D's name>): <D's first docstring line>.`
6. **Delete `D`**, then any import, fixture or constant only it used (each after the imported-name check).

Record per pair in `.test-audit/msg-analytics-dup-<k>.txt`: `<D> -> <S>  (mutate PASS counting=<n> killed=<m>)` (a parametrised survivor as `<S>[*]`). Then `python scripts/dev/testrun.py file <each edited file>`: `0 failed`, `0 xfailed`.

- [ ] **Step 3: Manifest, references and complexity (DUP/SUBSUMED batches)**

```bash
python -c "import sys; sys.path.insert(0, 'scripts/dev'); import suites; print(suites.problems() or 'manifest sound')"
python scripts/dev/complexity_gate.py --update
```

Expected: `manifest sound`; `--update` only drops entries. A file left with no test is deleted (`git rm`) only after `git grep -n -e "<path>" -e "<stem>" -- scripts tests .claude .github docs ':!docs/superpowers' README.md AGENTS.md CLAUDE.md` is clean or every hit is fixed in this batch (`DATA_READERS` row in `scripts/dev/select_tests.py`, `tests/dev/test_select_tests.py` cases); a file another file imports from is never deleted.

- [ ] **Step 4: Fixtures — scan, then move one batch into `tests/analytics/conftest.py`**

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

Run `python .test-audit/fixture_scan.py tests/analytics`. No group: append `V268-34 fixtures: no candidates` to `.superpowers/sdd/progress.md` and go to Step 7. A batch is up to 5 groups, most files first. Read every copy; for each group:

1. **Imported-name check** per copy (`git grep -n -w "<copy name>" -- tests ':!<copy file>'`): an imported copy stays in its file; with fewer than 3 movable copies left the group is `not moved: imported by <importing file>`. Copies in `test_analytics_perf.py` never move.
2. **Shadowing check.** Target name: the most common name in the group (a helper's factory fixture drops the leading `_`: `_closed_trade` → `closed_trade`). `git grep -n -E "def <target>\b" -- tests/conftest.py tests/analytics` and `git grep -l -w "<target>" -- tests/analytics`: the name must not be in `tests/conftest.py`, and no file outside the group may already use it (it would now resolve to the new fixture); otherwise pick a descriptive name and re-check.
3. **Fixture group**: put one copy into `tests/analytics/conftest.py` under the target name (create the file with the docstring `"""Shared fixtures for tests/analytics/ (v268: moved from test files)."""` and `import pytest`), with a docstring line `(v268: moved from <n> test files)` and the imports it needs. Delete every copy; rename the parameter in tests that requested another name.
4. **Helper group** (plain function): move it into the conftest as a private function plus a factory fixture `@pytest.fixture def <target>(): return _<helper>` (docstring `Factory (v268: moved from <files>).`); in each file delete the copy, add `<target>` to the parameters of every test or fixture calling it, and call `<target>(...)`. A helper used at import time (a `parametrize` list, a module constant) or from `setup_method` cannot take a fixture: `not moved: import-time use`.
5. Remove imports a file no longer uses; `python -m py_compile tests/analytics/conftest.py`; `python scripts/dev/testrun.py file <each edited file>`: `0 failed`, `0 xfailed`. Then `python scripts/dev/complexity_gate.py --update` and `python scripts/dev/complexity_gate.py` (both exit 0).

Write one line per group into `.test-audit/msg-analytics-fixtures-<k>.txt`: `fixture <target> -> tests/analytics/conftest.py (from <file>, <file>, <file>)`.

- [ ] **Step 5: Gate the batch (gate steps 1, 4, 5)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate analytics --before .test-audit/analytics.coverage --promote
```

and ask for the messages and the final `GATE PASS`/`GATE FAIL` line. Then, yourself: `python scripts/dev/testrun.py suite analytics`, `python scripts/dev/testrun.py suites`, `python scripts/dev/testrun.py file tests/dev/test_suites.py` (plus `tests/dev/test_select_tests.py` when `select_tests.py` changed). Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed` (a `test_analytics_perf.py` timing failure under load is re-run alone once); its function count lower by the deleted tests (DUP/SUBSUMED) or unchanged (fixtures; a rising skip count would show a fixture failing to set up).

**On any failure**: `git checkout HEAD -- <every path this batch edited or deleted>` (and `git clean -f tests/analytics/conftest.py` if this batch created it); DUP/SUBSUMED: the pair's `D` into `[keep]` with `"gate: <first failing message>"`, the batch's other pairs redone (their `mutate` verdicts stand), and if none remain commit only the `[keep]` lines (`test(v268): keep analytics DUP/SUBSUMED candidates the gate refused (V268-34)`); fixtures: the group noted `not moved: gate <first failing message>`, the rest redone.

- [ ] **Step 6: Commit the batch (gate step 2)**

First line `test(v268): drop <n> duplicate/subsumed tests in analytics (V268-34)` or `test(v268): share <n> fixtures in tests/analytics/conftest.py (V268-34)`, a blank line, the batch's lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/select_tests.py scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-analytics-<dup|fixtures>-<k>.txt
echo "V268-34 analytics <DUP|SUBSUMED|fixtures> batch <k>: deleted/moved <m>, kept/not moved <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/` or this part's helper modules.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python scripts/dev/test_audit.py analyse analytics
python .test-audit/phase2_list.py DUP analytics
python .test-audit/phase2_list.py SUBSUMED analytics
python .test-audit/fixture_scan.py tests/analytics
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 candidate(s)` for both buckets; only `not moved` fixture groups remain; `--check` exits 0. Under `## Results` → `### Phase 2 — batches` (add the heading, `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` and `|---|---|---|---|---|---|---|---|` if absent), append one row per bucket that had work, e.g. `| V268-34 | analytics | DUP | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |` and `| V268-34 | analytics | fixtures | <b> | unchanged | <m> groups moved | <q> not moved | <hash>..<hash> |`; below the table `V268-34 mutate verdicts: <p> PASS, <f> FAIL, <u> UNPROVABLE` and one line per group not moved: `V268-34 not moved: <name> (<files>) — <reason>`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 analytics DUP/SUBSUMED + fixtures results (V268-34)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-35: Scripts group: PARAM + CONTRACT (`tooling`, `backtest-scripts`)

**Model:** sonnet — mechanical merges (literal-only differences into `parametrize`, one promise of several script commands or writers into a contract class), each proven by the scripted gate; the keep rules below cover the judgement calls.

The group (split from the ledger's all-bucket row; V268-35b does DUP/SUBSUMED + fixtures):

| suite | paths | note |
|---|---|---|
| `tooling` | `tests/scripts/` | 1,057 functions; no `conftest.py`; helper `tests/scripts/v229_fixtures.py` and data `tests/scripts/fixtures/` never edited |
| `backtest-scripts` | `tests/backtest_scripts/` | 946 functions; `conftest.py` holds `screen_null_v1` (kept as is); data `tests/backtest_scripts/golden/` never edited |

Many of these tests run a script through `subprocess`; coverage measures only the pytest process, so such a test's footprint is small. That does not matter for PARAM or CONTRACT (every case still runs), and `mutate` in V268-35b keeps such pairs as unprovable. Imported test modules: `tests/scripts/test_export_json.py` (by `tests/db/`), `test_heartbeat_watch.py`; `tests/backtest_scripts/test_emit_cohort_registry.py` (by `tests/scripts/`), `test_replicate_idea.py`, `test_screen_level_context.py`, `test_measure_confluence_limit_clauses.py`.

**Files:**
- Modify: the test files under `tests/scripts/` and `tests/backtest_scripts/` named by the suites' `PARAM` and `CONTRACT` candidates (decided in Steps 2–3)
- Create: `tests/_contracts/<feature>_contract.py`, one per accepted CONTRACT candidate
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not merged, reason each)
- Modify: `tests/suites.toml` (only if `suites.problems()` reports a path matching nothing; not expected, both suites are directories)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/msg-<suite>-<param|contract>-<k>.txt`

**Interfaces:**
- Consumes: `report.load_analysis` (V268-9); `collect.suite_file`, `collect.load_test_ids` (V268-6); `shapes.records_for_suite` (V268-2); `tests._contracts.registry_params(names) -> list`, `tests._contracts.assert_registry_complete(registry, covered, *, what)` (V268-16); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; `suites.problems`, `suites.count_tests`, `suites.paths_for`; the promoted `.test-audit/<suite>.*` state from Phase 1.
- Produces: suites `tooling` and `backtest-scripts` with no `PARAM` or `CONTRACT` candidate outside `[keep]`; `tests/_contracts/<feature>_contract.py` modules (base `<Feature>Contract`, never `Test*`); promoted `.test-audit/` state per batch (V268-35b gates against it); rows in `### Phase 2 — batches`.

Order: Step 1; then, suite by suite (`tooling` first), Step 2 → 4 → 5 → 6 per PARAM batch until none is left; then Step 3 → 4 → 5 → 6 per CONTRACT batch, again suite by suite; then Step 7.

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
python scripts/dev/test_audit.py analyse tooling backtest-scripts
python .test-audit/phase2_list.py PARAM tooling backtest-scripts
python .test-audit/phase2_list.py CONTRACT tooling backtest-scripts
```

Expected: one `==` line per suite and bucket. A suite marked `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect <suite> --force && python scripts/dev/test_audit.py skips <suite>`, then re-run the three commands. A suite whose `skips` has `local` ≠ `ci` (database-backed script tests): run `/replicate-prod-db` once before its first gate. A suite and bucket at `0 candidate(s)`: append `V268-35 <suite> <PARAM|CONTRACT>: no candidates` to `.superpowers/sdd/progress.md` and skip it. Note each suite's `functions` number.

- [ ] **Step 2: PARAM — merge one batch of one suite into parametrised tests**

Refresh first: `python scripts/dev/test_audit.py analyse <suite>` then `python .test-audit/phase2_list.py PARAM <suite>`. Take the first (up to) 10 candidates; read every member in full. A `PARAM` candidate's members share one shape hash: the same calls, attributes, fixtures and helpers, differing only in literals. For each:

1. **Imported-name check**: for every member, `git grep -n -w "<member name>" -- tests ':!<member file>'`. A hit importing it: `[keep]` every member id with `"param: imported by <importing file>"`.
2. **Keep instead of merging** (every member id into `[keep]`, quoted reason) when: a member is invariant-like (this part's header: `"invariant-like: <word>; protect or clear in a V268-4 follow-up"`); members sit in classes whose `setup_method`/class fixtures differ (`"param: class setup differs"`); a member is already parametrised under other argnames (`"param: already parametrised with other argnames"`); the merge needs more than 6 argnames (`"param: <n> argnames; merged test unreadable"`); sync and `async def` members mix (`"param: sync/async mix"`); a member compares output against a file under `golden/` or `fixtures/` and the others do not (`"param: golden-case member"`).
3. **Home**: the file holding most members (tie: the file whose stem names the script under test), at the first member's position. Members are all of one suite (candidates are per suite).
4. **Write the merged function.** Argnames are the differing literals (often a CLI argv list and an expected exit code or output line), named after their role; each case `pytest.param(..., id="<id>")`, the id being the member's name minus the common prefix, plus `-<plan id or bug>` when the member names one. A member's own marks move to `pytest.param(..., marks=...)`. The name is the members' common prefix with a trailing `_` removed (the most general member's name when the prefix is just `test_`), never clashing with a name in the file. The docstring lists every merged member with the first line of its docstring (provenance, spec §2). Members already parametrised under the same argnames: their cases join, ids unchanged.
5. **Delete the members**, then any import or module constant only they used (each after the imported-name check).

Illustration (names are not repo symbols; the shape is what to write):

```python
# before: tests/scripts/test_example_report.py
def test_cli_rejects_unknown_window():
    """v178: a typo in --window crashed with a traceback."""
    assert run_cli(["--window", "nope"]).returncode == 2


def test_cli_accepts_train_window():
    assert run_cli(["--window", "train"]).returncode == 0


# after
@pytest.mark.parametrize(("argv", "code"), [
    pytest.param(["--window", "nope"], 2, id="rejects_unknown_window-v178"),
    pytest.param(["--window", "train"], 0, id="accepts_train_window"),
])
def test_cli(argv, code):
    """Merged (v268) from test_cli_rejects_unknown_window (v178: a typo in --window
    crashed with a traceback) and test_cli_accepts_train_window."""
    assert run_cli(argv).returncode == code
```

```bash
python -m pytest -o addopts= -p no:cacheprovider --collect-only -q <each edited file> | grep "::<merged name>\["
python scripts/dev/testrun.py file <each edited file>
```

Expected: one collected case per former member; every edited file `0 failed`, `0 xfailed`. Write one line per member into `.test-audit/msg-<suite>-param-<k>.txt`: `<old node id> -> <file>::<merged name>[<id>]`.

- [ ] **Step 3: CONTRACT — move one batch of one suite into shared contract classes**

Refresh first: `python scripts/dev/test_audit.py analyse <suite>` then `python .test-audit/phase2_list.py CONTRACT <suite>`. Take the first (up to) 10 candidates; read every member and the script it drives. A `CONTRACT` candidate is one shape (`shape <hash> across <n> classes/modules`) or one test name sharing a repo import (`name <test> across <n> ...`) in three or more owners (file + class). For each:

1. **Imported-name check** per member, as in Step 2 (`"contract: imported by <importing file>"`), and the invariant-like keep.
2. **One contract?** Yes when every member checks the same promise of a different implementation of one interface (every `measure_*` script's `--help`/unknown-command behaviour, every export writer's round trip, every report's empty-input output). No when they share only a name or helper: `[keep]` `"contract: name coincidence, unrelated behaviour"`. Keep when building an implementation needs more than one expression plus `tmp_path`/`monkeypatch`/`capsys` (`"contract: per-implementation setup beyond one builder"`), or each member checks its own golden file (`"contract: golden-case replay, kept per case"`).
3. **Feature name**: the interface in snake case (`script_cli`, `export_writer`); module `tests/_contracts/<feature>_contract.py`, base `<Feature>Contract` (never `Test*`).
4. **Registry or not**: `git grep -n -E "^[A-Z_]*(REGISTRY|ENGINES|ARMS|WRITERS|STRATEGIES|MODULES|STAGES|BUILDERS|COMMANDS|STORES|CHECKS|SECTIONS)[A-Z_]* *(:[^=]*)?=" -- scripts`. Today that finds, among others, `scripts/db/export_json.py:BUILDERS`/`WRITERS`, `scripts/db/parity_report.py:STORES`, `scripts/reports/reconcile/layer1.py:_ENGINES` and one `COMMANDS` dict per `scripts/backtest/measure_*.py`. A table naming the implementations is the registry: **one host file** (its natural test file) runs every implementation, parameters derived from the table, plus a completeness test. A per-script `COMMANDS` table is a registry only for members testing that one script. No registry: **each member's file** subclasses the base with its own implementation, `registry_params(["<name>"])` naming it in the id.
5. **Provenance**: the base class docstring lists every merged member (`<file>::<name>`) with the first line of its docstring.

```python
# tests/_contracts/export_writer_contract.py  (illustration; names are not repo symbols)
"""Shared contract: every JSON export writer (v268 CONTRACT bucket)."""
from __future__ import annotations


class ExportWriterContract:
    """Run by a Test* subclass that provides the ``impl`` fixture.

    Merged (v268) from tests/scripts/test_export_a.py::test_writes_empty_list_for_empty_store
    (v91: empty store wrote null), tests/scripts/test_export_b.py::test_writes_empty_list_for_empty_store,
    tests/scripts/test_export_c.py::test_writes_empty_list_for_empty_store.
    """

    def test_writes_empty_list_for_empty_store(self, impl, tmp_path):
        out = tmp_path / "x.json"
        impl(str(out), [])
        assert out.read_text(encoding="utf-8").strip() == "[]"
```

Registry host (in the registry's test file):

```python
import pytest

from scripts.db.example_export import WRITERS
from tests._contracts import assert_registry_complete, registry_params
from tests._contracts.export_writer_contract import ExportWriterContract

IMPLS = {name: WRITERS[name] for name in ("plans", "trades", "watchlist")}


class TestExportWriterContract(ExportWriterContract):
    @pytest.fixture(params=registry_params(WRITERS))
    def impl(self, request):
        return IMPLS[request.param]


def test_export_writer_contract_covers_the_registry():
    assert_registry_complete(WRITERS, IMPLS, what="export writers")
```

(Import the registry the way the existing test file already imports that script: `sys.path` insert or package import, unchanged.) No registry: in each member's file `class TestExportWriterContract(ExportWriterContract):` with `@pytest.fixture(params=registry_params(["plans"]))` and `def impl(self, request): return write_plans`.

Then delete the members and any import or helper only they used (each after the imported-name check). Code specific to one implementation stays in its file.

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

Expected: `manifest sound`; both gate runs exit 0 (a new contract method at complexity ≥ 15 is split into helpers). A file left with no test is deleted (`git rm`) only after `git grep -n -e "<path>" -e "<stem>" -- scripts tests .claude .github docs ':!docs/superpowers' README.md AGENTS.md CLAUDE.md` is clean or every hit is fixed in this batch (`DATA_READERS` row in `scripts/dev/select_tests.py`, `tests/dev/test_select_tests.py` cases); a file another file imports from is never deleted.

- [ ] **Step 5: Gate the batch (gate steps 1, 4, 5)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate <suite> --before .test-audit/<suite>.coverage --promote
```

and ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line. Then, yourself: `python scripts/dev/testrun.py suite <suite>`, `python scripts/dev/testrun.py suites`, `python scripts/dev/testrun.py file tests/dev/test_suites.py` (plus `tests/dev/test_select_tests.py` when `select_tests.py` changed). Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed`; its function count lower than before the batch (contract methods count zero; a completeness test adds one).

**On any failure**: `git checkout HEAD -- <every path this batch edited>` and `git clean -f <each new tests/_contracts/ module>`, add the candidate's member ids to `[keep]` with `"gate: <first failing message>"`, redo the batch's step for its other candidates, and if none remain commit only the `[keep]` lines (`test(v268): keep <suite> <PARAM|CONTRACT> candidates the gate refused (V268-35)`).

- [ ] **Step 6: Commit the batch (gate step 2)**

First line `test(v268): parametrise <n> test groups in <suite> (V268-35)` or `test(v268): <n> shared contracts in <suite> (V268-35)`, a blank line, the commit lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/select_tests.py scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-<suite>-<param|contract>-<k>.txt
echo "V268-35 <suite> <PARAM|CONTRACT> batch <k>: merged <m> groups (-<r> functions), kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/`, the group's helper module or data directories.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python scripts/dev/test_audit.py analyse tooling backtest-scripts
python .test-audit/phase2_list.py PARAM tooling backtest-scripts
python .test-audit/phase2_list.py CONTRACT tooling backtest-scripts
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 candidate(s)` everywhere; `--check` exits 0 (a `MISSING` id: restore the test from the last commit that had it and report). Under `## Results` → `### Phase 2 — batches` (add the heading, `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` and `|---|---|---|---|---|---|---|---|` if absent), append one row per suite and bucket that had candidates, e.g. `| V268-35 | tooling | PARAM | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |`; below the table one line per new contract module (`` `tests/_contracts/<feature>_contract.py` — <n> implementations, registry `<dotted name>` or "none" ``) and `V268-35 invariant-like keeps: <ids or "none">`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 scripts group PARAM + CONTRACT results (V268-35)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-35b: Scripts group: DUP/SUBSUMED + fixtures (split from V268-35)

**Model:** sonnet — each deletion is decided by reading two tests against fixed rules and proven by the mutation spot-check and the gate; each fixture move follows fixed shadowing and imported-name checks.

The group: suite `tooling` = `tests/scripts/` (no `conftest.py`; helper `v229_fixtures.py` and data `fixtures/` never edited) and suite `backtest-scripts` = `tests/backtest_scripts/` (`conftest.py` with `screen_null_v1`, kept as is; data `golden/` never edited). A test that runs a script through `subprocess` has almost no measured footprint (coverage measures the pytest process only) and `mutate` mutates only `swingbot/`, `bot.py`, `admin_ui.py` lines, so pairs of script-driving tests mostly come back `UNPROVABLE` and stay: that is the expected outcome, not a defect. Imported test modules: `tests/scripts/test_export_json.py` (by `tests/db/`), `test_heartbeat_watch.py`; `tests/backtest_scripts/test_emit_cohort_registry.py` (by `tests/scripts/`), `test_replicate_idea.py`, `test_screen_level_context.py`, `test_measure_confluence_limit_clauses.py`.

**Files:**
- Modify: the test files under `tests/scripts/` and `tests/backtest_scripts/` holding `DUP`/`SUBSUMED` candidates and the files whose fixture copies move
- Create or modify: `tests/scripts/conftest.py` (new, only if Step 4 moves a group there), `tests/backtest_scripts/conftest.py` (appended to; `screen_null_v1` untouched)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every DUP/SUBSUMED candidate not deleted, reason each)
- Modify: `tests/suites.toml` (only if a deleted file leaves a path matching nothing; not expected)
- Modify: `scripts/dev/select_tests.py` (only when a deleted file is named in a `DATA_READERS` row)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/fixture_scan.py`, `.test-audit/msg-<suite>-<dup|fixtures>-<k>.txt`

**Interfaces:**
- Consumes: CLI `mutate <deleted> <survivor> --suite <suite>` (V268-12b: `PASS|FAIL|UNPROVABLE: counting=n killed=m`, exit 0/1/2); `report.load_analysis` (V268-9); `shapes.records_for_file(path, repo)` (V268-2); `protect.load_keep()`, `protect.protection_reason(nodeid, markers, keep)` (V268-1); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; the working `.test-audit/` state V268-35 promoted.
- Produces: both suites with no `DUP`/`SUBSUMED` candidate outside `[keep]`; shared fixtures in the group's `conftest.py` files; promoted `.test-audit/` state; rows in `### Phase 2 — batches`.

Order: Step 1; suite by suite (`tooling` first), Step 2 → 3 → 5 → 6 per DUP batch, then per SUBSUMED batch; then Step 4 → 5 → 6 per fixture batch; then Step 7.

- [ ] **Step 1: Check the preconditions and write the list helper**

```bash
grep -n "V268-35 " .superpowers/sdd/progress.md | tail -n 3
python scripts/dev/test_audit.py inventory --check
```

Expected: V268-35 finished (its Results commit, or its `no candidates` lines); `--check` exits 0. Otherwise stop and report (bucket order).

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
python scripts/dev/test_audit.py analyse tooling backtest-scripts
python .test-audit/phase2_list.py DUP tooling backtest-scripts
python .test-audit/phase2_list.py SUBSUMED tooling backtest-scripts
```

Expected: one `==` line per suite and bucket. `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect <suite> --force && python scripts/dev/test_audit.py skips <suite>`, then re-run (a stale coverage file makes `mutate` read the wrong footprint). `skips` with `local` ≠ `ci`: run `/replicate-prod-db` once before that suite's first `mutate`. A suite and bucket at `0 candidate(s)`: append `V268-35b <suite> <DUP|SUBSUMED>: no candidates` to `.superpowers/sdd/progress.md` and skip it. Note each suite's `functions` number.

- [ ] **Step 2: DUP/SUBSUMED — decide each pair of one batch, prove it, delete**

Refresh first: `python scripts/dev/test_audit.py analyse <suite>` then `python .test-audit/phase2_list.py <DUP|SUBSUMED> <suite>`. Take the first (up to) 10 candidates, skipping one whose survivor this batch already deletes. Read both tests of every pair. A `DUP` candidate shares its survivor's footprint, inputs and asserted outcomes; a `SUBSUMED` candidate covers a strict subset of its survivor's footprint with the same inputs, and the survivor asserts every one of its outcomes. For each deleted id `D` and survivor `S`:

1. **Imported-name check**: `git grep -n -w "<D's function name>" -- tests ':!<D's file>'`. A hit importing it: keep `D`, `[keep]` `"dup: imported by <importing file>"`. Keep also an invariant-like `D` (this part's header).
2. **Different scripts, keep.** When `D` and `S` drive different scripts (different `SCRIPT` paths or `scripts.<module>` imports), equal footprints only mean coverage cannot see the script: keep `D`, `[keep]` `"dup: drives <script>; survivor drives <other script>"`.
3. **DUP: keep the stronger copy.** Count each test's distinct `assert` statements; when `D` has more than `S`, swap them (re-run steps 1–2 on the new `D`); a tie keeps the tool's choice. Copy every assertion only `D` has into `S`, adapted to `S`'s names; `python -m pytest -o addopts= -p no:cacheprovider -q "<S>"` must pass.
4. **SUBSUMED: same outcome, or keep.** `S` must assert the same thing on the same value (same call, same expected literal, exit code or output line). A weaker form (`returncode != 0` against `== 2`, `"error" in out` against the exact message, a row count against exact rows) keeps `D`: `[keep]` `"subsumed: survivor asserts a weaker form; narrow test gives the precise failure"`.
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

Run `python .test-audit/fixture_scan.py tests/scripts tests/backtest_scripts`. No group: append `V268-35b fixtures: no candidates` to `.superpowers/sdd/progress.md` and go to Step 7. A group with `narrowest tests` spans both directories: per this part's header, only the copies of one directory holding 3 or more move (into that directory's `conftest.py`); the rest are `not moved: narrowest is tests/ root`. A batch is one target `conftest.py` with up to 5 groups, most files first. Read every copy; for each group:

1. **Imported-name check** per copy (`git grep -n -w "<copy name>" -- tests ':!<copy file>'`): an imported copy stays; with fewer than 3 movable copies left the group is `not moved: imported by <importing file>`.
2. **Shadowing check.** Target name: the most common name in the group (a helper's factory fixture drops the leading `_`: `_run_script` → `run_script`). `git grep -n -E "def <target>\b" -- tests/conftest.py <target dir>` and `git grep -l -w "<target>" -- <target dir>`: the name must not be in `tests/conftest.py` nor be `screen_null_v1`, and no file outside the group may already use it; otherwise pick a descriptive name and re-check.
3. **Fixture group**: put one copy into `<target dir>/conftest.py` under the target name (a new `tests/scripts/conftest.py` gets the docstring `"""Shared fixtures for tests/scripts/ (v268: moved from test files)."""` and `import pytest`; `tests/backtest_scripts/conftest.py` is appended to), with a docstring line `(v268: moved from <n> test files)` and the imports it needs. Delete every copy; rename the parameter in tests that requested another name.
4. **Helper group** (plain function): move it into the conftest as a private function plus a factory fixture `@pytest.fixture def <target>(): return _<helper>` (docstring `Factory (v268: moved from <files>).`); in each file delete the copy, add `<target>` to the parameters of every test or fixture calling it, and call `<target>(...)`. A helper used at import time (a `parametrize` list, a module constant such as `SCRIPT = ...`) or from `setup_method` cannot take a fixture: `not moved: import-time use`.
5. Remove imports a file no longer uses; `python -m py_compile <target dir>/conftest.py`; `python scripts/dev/testrun.py file <each edited file>`: `0 failed`, `0 xfailed`. Then `python scripts/dev/complexity_gate.py --update` and `python scripts/dev/complexity_gate.py` (both exit 0).

One line per group into `.test-audit/msg-<suite>-fixtures-<k>.txt`: `fixture <target> -> <target dir>/conftest.py (from <file>, <file>, <file>)`.

- [ ] **Step 5: Gate the batch (gate steps 1, 4, 5)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate <suite> --before .test-audit/<suite>.coverage --promote
```

(`<suite>` = `tooling` for `tests/scripts/`, `backtest-scripts` for `tests/backtest_scripts/`) and ask for the messages and the final `GATE PASS`/`GATE FAIL` line. Then, yourself: `python scripts/dev/testrun.py suite <suite>`, `python scripts/dev/testrun.py suites`, `python scripts/dev/testrun.py file tests/dev/test_suites.py` (plus `tests/dev/test_select_tests.py` when `select_tests.py` changed). Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed`; its function count lower by the deleted tests (DUP/SUBSUMED) or unchanged (fixtures; a rising skip count would show a fixture failing to set up).

**On any failure**: `git checkout HEAD -- <every path this batch edited or deleted>` (and `git clean -f tests/scripts/conftest.py` if this batch created it); DUP/SUBSUMED: the pair's `D` into `[keep]` with `"gate: <first failing message>"`, the other pairs redone (their `mutate` verdicts stand), and if none remain commit only the `[keep]` lines (`test(v268): keep <suite> DUP/SUBSUMED candidates the gate refused (V268-35b)`); fixtures: the group noted `not moved: gate <first failing message>`, the rest redone.

- [ ] **Step 6: Commit the batch (gate step 2)**

First line `test(v268): drop <n> duplicate/subsumed tests in <suite> (V268-35b)` or `test(v268): share <n> fixtures in <target dir>/conftest.py (V268-35b)`, a blank line, the batch's lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/select_tests.py scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-<suite>-<dup|fixtures>-<k>.txt
echo "V268-35b <suite> <DUP|SUBSUMED|fixtures> batch <k>: deleted/moved <m>, kept/not moved <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/`, `tests/scripts/v229_fixtures.py`, `tests/scripts/fixtures/` or `tests/backtest_scripts/golden/`.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python scripts/dev/test_audit.py analyse tooling backtest-scripts
python .test-audit/phase2_list.py DUP tooling backtest-scripts
python .test-audit/phase2_list.py SUBSUMED tooling backtest-scripts
python .test-audit/fixture_scan.py tests/scripts tests/backtest_scripts
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 candidate(s)` everywhere; only `not moved` fixture groups remain; `--check` exits 0. Under `## Results` → `### Phase 2 — batches` (add the heading, `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` and `|---|---|---|---|---|---|---|---|` if absent), append one row per suite and bucket that had work, e.g. `| V268-35b | tooling | DUP | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |` and `| V268-35b | backtest-scripts | fixtures | <b> | unchanged | <m> groups moved | <q> not moved | <hash>..<hash> |`; below the table `V268-35b mutate verdicts: <p> PASS, <f> FAIL, <u> UNPROVABLE` and one line per group not moved: `V268-35b not moved: <name> (<files>) — <reason>`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 scripts group DUP/SUBSUMED + fixtures results (V268-35b)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-36: Discord group: PARAM + CONTRACT (`discord`)

**Model:** sonnet — mechanical merges (literal-only differences into `parametrize`, one promise of several commands or embed renderers into a contract class), each proven by the scripted gate; the keep rules below cover the judgement calls.

The group (split from the ledger's all-bucket row; V268-36b does DUP/SUBSUMED + fixtures): suite `discord` = `tests/commands/` + `tests/presentation/` (993 functions; neither directory has a `conftest.py`). Never edited: `tests/commands/reply_harness.py` (`ParityCase`, `FakeContext`; 22 importers) and every file under `tests/commands/parity_cases/` (per-command parity case tables). A test built on `ParityCase` is a reply-parity guard: invariant-like (`parity`), kept. Imported test modules: `tests/commands/test_trades_display.py` (by `tests/scanning/`), `tests/presentation/test_risk_notice_lines.py` (by `tests/admin/`, `tests/scanning/`), `test_feed_guards.py`, `test_gap_risk_line.py`, `test_market_on_open_alert.py` (by other presentation files).

**Files:**
- Modify: the test files under `tests/commands/` and `tests/presentation/` named by the suite's `PARAM` and `CONTRACT` candidates (decided in Steps 2–3)
- Create: `tests/_contracts/<feature>_contract.py`, one per accepted CONTRACT candidate
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not merged, reason each)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/msg-discord-<param|contract>-<k>.txt`

**Interfaces:**
- Consumes: `report.load_analysis` (V268-9); `collect.suite_file`, `collect.load_test_ids` (V268-6); `shapes.records_for_suite` (V268-2); `tests._contracts.registry_params(names) -> list`, `tests._contracts.assert_registry_complete(registry, covered, *, what)` (V268-16); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; `suites.problems`, `suites.count_tests`, `suites.paths_for`; the promoted `.test-audit/discord.*` state from Phase 1.
- Produces: suite `discord` with no `PARAM` or `CONTRACT` candidate outside `[keep]`; `tests/_contracts/<feature>_contract.py` modules (base `<Feature>Contract`, never `Test*`); promoted `.test-audit/` state per batch (V268-36b gates against it); rows in `### Phase 2 — batches`.

Order: Step 1; then Step 2 → 4 → 5 → 6 per PARAM batch until none is left; then Step 3 → 4 → 5 → 6 per CONTRACT batch until none is left; then Step 7.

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
python scripts/dev/test_audit.py analyse discord
python .test-audit/phase2_list.py PARAM discord
python .test-audit/phase2_list.py CONTRACT discord
```

Expected: one `== discord` line per bucket. `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect discord --force && python scripts/dev/test_audit.py skips discord`, then re-run the three commands. `skips` with `local` ≠ `ci`: run `/replicate-prod-db` once before the first gate. A bucket at `0 candidate(s)`: append `V268-36 <PARAM|CONTRACT>: no candidates` to `.superpowers/sdd/progress.md` and skip it. Note the `functions` number.

- [ ] **Step 2: PARAM — merge one batch into parametrised tests**

Refresh first: `python scripts/dev/test_audit.py analyse discord` then `python .test-audit/phase2_list.py PARAM discord`. Take the first (up to) 10 candidates; read every member in full. A `PARAM` candidate's members share one shape hash: the same calls, attributes, fixtures and helpers, differing only in literals. For each:

1. **Imported-name check**: for every member, `git grep -n -w "<member name>" -- tests ':!<member file>'`. A hit importing it: `[keep]` every member id with `"param: imported by <importing file>"`.
2. **Keep instead of merging** (every member id into `[keep]`, quoted reason) when: a member is invariant-like (this part's header; a `ParityCase` test counts: `"invariant-like: parity; protect or clear in a V268-4 follow-up"`); members sit in classes whose `setup_method`/class fixtures differ (`"param: class setup differs"`); a member is already parametrised under other argnames (`"param: already parametrised with other argnames"`); the merge needs more than 6 argnames (`"param: <n> argnames; merged test unreadable"`); sync and `async def` members mix (`"param: sync/async mix"`; slash-command tests are often `async`); members live in both `tests/commands/` and `tests/presentation/` (`"param: commands and presentation members; one home would hide a layer"`).
3. **Home**: the file holding most members (tie: the file whose stem names the command or renderer under test), at the first member's position.
4. **Write the merged function.** Argnames are the differing literals (a command option, an embed field value, an expected line), named after their role; each case `pytest.param(..., id="<id>")`, the id being the member's name minus the common prefix, plus `-<plan id or bug>` when the member names one. A member's own marks move to `pytest.param(..., marks=...)`; `async` members stay `async` with the same marker (`pytest.mark.asyncio` or the file's existing style). The name is the members' common prefix with a trailing `_` removed (the most general member's name when the prefix is just `test_`), never clashing with a name in the file. The docstring lists every merged member with the first line of its docstring (provenance, spec §2). Members already parametrised under the same argnames: their cases join, ids unchanged.
5. **Delete the members**, then any import or module constant only they used (each after the imported-name check).

Illustration (names are not repo symbols; the shape is what to write):

```python
# before: tests/presentation/test_example_line.py
def test_risk_line_shows_percent_for_small_risk():
    """v183: risk under 1% printed as 0%."""
    assert risk_line(0.004) == "Risk 0.4%"


def test_risk_line_shows_percent_for_full_risk():
    assert risk_line(0.02) == "Risk 2.0%"


# after
@pytest.mark.parametrize(("fraction", "expected"), [
    pytest.param(0.004, "Risk 0.4%", id="small_risk-v183"),
    pytest.param(0.02, "Risk 2.0%", id="full_risk"),
])
def test_risk_line_shows_percent(fraction, expected):
    """Merged (v268) from test_risk_line_shows_percent_for_small_risk (v183: risk
    under 1% printed as 0%) and test_risk_line_shows_percent_for_full_risk."""
    assert risk_line(fraction) == expected
```

```bash
python -m pytest -o addopts= -p no:cacheprovider --collect-only -q <each edited file> | grep "::<merged name>\["
python scripts/dev/testrun.py file <each edited file>
```

Expected: one collected case per former member; every edited file `0 failed`, `0 xfailed`. One line per member into `.test-audit/msg-discord-param-<k>.txt`: `<old node id> -> <file>::<merged name>[<id>]`.

- [ ] **Step 3: CONTRACT — move one batch into shared contract classes**

Refresh first: `python scripts/dev/test_audit.py analyse discord` then `python .test-audit/phase2_list.py CONTRACT discord`. Take the first (up to) 10 candidates; read every member and the command or renderer it drives. A `CONTRACT` candidate is one shape (`shape <hash> across <n> classes/modules`) or one test name sharing a repo import (`name <test> across <n> ...`) in three or more owners (file + class). For each:

1. **Imported-name check** per member, as in Step 2 (`"contract: imported by <importing file>"`), and the invariant-like keep (every `ParityCase` member).
2. **One contract?** Yes when every member checks the same promise of a different implementation of one interface (every slash command's ephemeral error reply, every embed builder's footer or colour rule, every feed line renderer's empty input). No when they share only a name or helper: `[keep]` `"contract: name coincidence, unrelated behaviour"`. Keep when building an implementation needs more than one expression plus `tmp_path`/`monkeypatch`/a `FakeContext` (`"contract: per-implementation setup beyond one builder"`).
3. **Feature name**: the interface in snake case (`slash_command_reply`, `feed_line`); module `tests/_contracts/<feature>_contract.py`, base `<Feature>Contract` (never `Test*`).
4. **Registry or not**: `git grep -n -E "^[A-Z_]*(REGISTRY|COMMANDS|BUILDERS|RENDERERS|SECTIONS|VIEWS)[A-Z_]* *(:[^=]*)?=" -- swingbot/bot_core.py swingbot/commands swingbot/core/presentation`. `swingbot/bot_core.py:COMMANDS_BY_CATEGORY` names the slash commands: a contract over commands derives its parameter list from it (flattened), with **one host file** (`tests/commands/` file testing the command registry, or the members' most common file) and a completeness test. No registry: **each member's file** subclasses the base with its own implementation, `registry_params(["<name>"])` naming it in the id.
5. **Provenance**: the base class docstring lists every merged member (`<file>::<name>`) with the first line of its docstring.

```python
# tests/_contracts/feed_line_contract.py  (illustration; names are not repo symbols)
"""Shared contract: every feed line renderer (v268 CONTRACT bucket)."""
from __future__ import annotations


class FeedLineContract:
    """Run by a Test* subclass that provides the ``impl`` fixture.

    Merged (v268) from tests/presentation/test_line_a.py::test_no_markdown_injection_from_ticker
    (v150: ticker with ``*`` broke the embed), tests/presentation/test_line_b.py::test_no_markdown_injection_from_ticker,
    tests/presentation/test_line_c.py::test_no_markdown_injection_from_ticker.
    """

    def test_no_markdown_injection_from_ticker(self, impl):
        assert "*A*" not in impl(ticker="*A*")
```

Registry host (in the registry's test file):

```python
import pytest

from swingbot.example_feed import LINE_RENDERERS
from tests._contracts import assert_registry_complete, registry_params
from tests._contracts.feed_line_contract import FeedLineContract

IMPLS = {"entry": LINE_RENDERERS["entry"], "exit": LINE_RENDERERS["exit"], "gap": LINE_RENDERERS["gap"]}


class TestFeedLineContract(FeedLineContract):
    @pytest.fixture(params=registry_params(LINE_RENDERERS))
    def impl(self, request):
        return IMPLS[request.param]


def test_feed_line_contract_covers_the_registry():
    assert_registry_complete(LINE_RENDERERS, IMPLS, what="feed line renderers")
```

No registry: in each member's file `class TestFeedLineContract(FeedLineContract):` with `@pytest.fixture(params=registry_params(["entry"]))` and `def impl(self, request): return render_entry_line`. An `async` contract method needs the same async marker the members used.

Then delete the members and any import or helper only they used (each after the imported-name check). Code specific to one implementation stays in its file.

```bash
python -m pytest -o addopts= -p no:cacheprovider --collect-only -q <each edited file> | grep "Contract::"
python scripts/dev/testrun.py file <each edited file>
python scripts/dev/testrun.py file tests/dev/test_contracts_pkg.py
```

Expected: one collected case per former member, each id naming its implementation; every file `0 failed`, `0 xfailed`. One line per member into `.test-audit/msg-discord-contract-<k>.txt`: `<old node id> -> <host file>::Test<Feature>Contract::<test>[<impl>]`.

- [ ] **Step 4: Manifest and complexity (every batch)**

```bash
python -c "import sys; sys.path.insert(0, 'scripts/dev'); import suites; print(suites.problems() or 'manifest sound')"
python scripts/dev/complexity_gate.py --update
python scripts/dev/complexity_gate.py
```

Expected: `manifest sound`; both gate runs exit 0 (a new contract method at complexity ≥ 15 is split into helpers). A file left with no test is deleted (`git rm`) only after `git grep -n -e "<path>" -e "<stem>" -- scripts tests .claude .github docs ':!docs/superpowers' README.md AGENTS.md CLAUDE.md` is clean or every hit is fixed in this batch (`DATA_READERS` row in `scripts/dev/select_tests.py`, `tests/dev/test_select_tests.py` cases); a file another file imports from is never deleted.

- [ ] **Step 5: Gate the batch (gate steps 1, 4, 5)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate discord --before .test-audit/discord.coverage --promote
```

and ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line. Then, yourself: `python scripts/dev/testrun.py suite discord`, `python scripts/dev/testrun.py suites`, `python scripts/dev/testrun.py file tests/dev/test_suites.py` (plus `tests/dev/test_select_tests.py` when `select_tests.py` changed). Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed`; its function count lower than before the batch (contract methods count zero; a completeness test adds one).

**On any failure**: `git checkout HEAD -- <every path this batch edited>` and `git clean -f <each new tests/_contracts/ module>`, add the candidate's member ids to `[keep]` with `"gate: <first failing message>"`, redo the batch's step for its other candidates, and if none remain commit only the `[keep]` lines (`test(v268): keep discord <PARAM|CONTRACT> candidates the gate refused (V268-36)`).

- [ ] **Step 6: Commit the batch (gate step 2)**

First line `test(v268): parametrise <n> test groups in discord (V268-36)` or `test(v268): <n> shared contracts in discord (V268-36)`, a blank line, the commit lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/select_tests.py scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-discord-<param|contract>-<k>.txt
echo "V268-36 discord <PARAM|CONTRACT> batch <k>: merged <m> groups (-<r> functions), kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/`, `tests/commands/reply_harness.py` or `tests/commands/parity_cases/`.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python scripts/dev/test_audit.py analyse discord
python .test-audit/phase2_list.py PARAM discord
python .test-audit/phase2_list.py CONTRACT discord
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 candidate(s)` for both buckets; `--check` exits 0 (a `MISSING` id: restore the test from the last commit that had it and report). Under `## Results` → `### Phase 2 — batches` (add the heading, `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` and `|---|---|---|---|---|---|---|---|` if absent), append one row per bucket that had candidates, e.g. `| V268-36 | discord | PARAM | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |`; below the table one line per new contract module (`` `tests/_contracts/<feature>_contract.py` — <n> implementations, registry `<dotted name>` or "none" ``) and `V268-36 invariant-like keeps: <ids or "none">`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 discord PARAM + CONTRACT results (V268-36)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-36b: Discord group: DUP/SUBSUMED + fixtures (split from V268-36)

**Model:** sonnet — each deletion is decided by reading two tests against fixed rules and proven by the mutation spot-check and the gate; each fixture move follows fixed shadowing and imported-name checks.

The group: suite `discord` = `tests/commands/` + `tests/presentation/` (no `conftest.py` in either). Never edited: `tests/commands/reply_harness.py` and `tests/commands/parity_cases/` (a `ParityCase` test is a parity guard: kept). Imported test modules: `tests/commands/test_trades_display.py` (by `tests/scanning/`), `tests/presentation/test_risk_notice_lines.py` (by `tests/admin/`, `tests/scanning/`), `test_feed_guards.py`, `test_gap_risk_line.py`, `test_market_on_open_alert.py`.

**Files:**
- Modify: the test files under `tests/commands/` and `tests/presentation/` holding `DUP`/`SUBSUMED` candidates and the files whose fixture copies move
- Create: `tests/commands/conftest.py`, `tests/presentation/conftest.py` (each only if Step 4 moves a group there)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every DUP/SUBSUMED candidate not deleted, reason each)
- Modify: `scripts/dev/select_tests.py` (only when a deleted file is named in a `DATA_READERS` row)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/fixture_scan.py`, `.test-audit/msg-discord-<dup|fixtures>-<k>.txt`

**Interfaces:**
- Consumes: CLI `mutate <deleted> <survivor> --suite <suite>` (V268-12b: `PASS|FAIL|UNPROVABLE: counting=n killed=m`, exit 0/1/2); `report.load_analysis` (V268-9); `shapes.records_for_file(path, repo)` (V268-2); `protect.load_keep()`, `protect.protection_reason(nodeid, markers, keep)` (V268-1); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; the working `.test-audit/` state V268-36 promoted.
- Produces: suite `discord` with no `DUP`/`SUBSUMED` candidate outside `[keep]`; shared fixtures in the new `conftest.py` files; promoted `.test-audit/` state; rows in `### Phase 2 — batches`.

Order: Step 1; Step 2 → 3 → 5 → 6 per DUP batch, then per SUBSUMED batch; then Step 4 → 5 → 6 per fixture batch; then Step 7.

- [ ] **Step 1: Check the preconditions and write the list helper**

```bash
grep -n "V268-36 " .superpowers/sdd/progress.md | tail -n 3
python scripts/dev/test_audit.py inventory --check
```

Expected: V268-36 finished (its Results commit, or its `no candidates` lines); `--check` exits 0. Otherwise stop and report (bucket order).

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
python scripts/dev/test_audit.py analyse discord
python .test-audit/phase2_list.py DUP discord
python .test-audit/phase2_list.py SUBSUMED discord
```

Expected: one `== discord` line per bucket. `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect discord --force && python scripts/dev/test_audit.py skips discord`, then re-run (a stale coverage file makes `mutate` read the wrong footprint). `skips` with `local` ≠ `ci`: run `/replicate-prod-db` once before the first `mutate`. A bucket at `0 candidate(s)`: append `V268-36b <DUP|SUBSUMED>: no candidates` to `.superpowers/sdd/progress.md` and skip it. Note the `functions` number.

- [ ] **Step 2: DUP/SUBSUMED — decide each pair of one batch, prove it, delete**

Refresh first: `python scripts/dev/test_audit.py analyse discord` then `python .test-audit/phase2_list.py <DUP|SUBSUMED> discord`. Take the first (up to) 10 candidates, skipping one whose survivor this batch already deletes. Read both tests of every pair. A `DUP` candidate shares its survivor's footprint, inputs and asserted outcomes; a `SUBSUMED` candidate covers a strict subset of its survivor's footprint with the same inputs, and the survivor asserts every one of its outcomes. For each deleted id `D` and survivor `S`:

1. **Imported-name check**: `git grep -n -w "<D's function name>" -- tests ':!<D's file>'`. A hit importing it: keep `D`, `[keep]` `"dup: imported by <importing file>"`. Keep also an invariant-like `D` (this part's header; any `ParityCase` test).
2. **Layer check.** `D` in `tests/commands/` and `S` in `tests/presentation/` (or the reverse) test two layers (command wiring against rendering) that happen to share lines: keep `D`, `[keep]` `"dup: <commands|presentation> layer; survivor in the other layer"`, unless both assert on the same rendered string from the same call.
3. **DUP: keep the stronger copy.** Count each test's distinct `assert` statements; when `D` has more than `S`, swap them (re-run steps 1–2 on the new `D`); a tie keeps the tool's choice. Copy every assertion only `D` has into `S`, adapted to `S`'s names; `python -m pytest -o addopts= -p no:cacheprovider -q "<S>"` must pass.
4. **SUBSUMED: same outcome, or keep.** `S` must assert the same thing on the same value (same call, same expected text, field or colour). A weaker form (`"Risk" in line` against the exact line, `len(embed.fields) > 0` against named fields, `reply is not None` against the reply text) keeps `D`: `[keep]` `"subsumed: survivor asserts a weaker form; narrow test gives the precise failure"`.
5. **Mutation spot-check (gate step 3)**, before any deletion:

   ```bash
   python scripts/dev/test_audit.py mutate "<D>" "<S>" --suite discord
   ```

   Exit 0 (`PASS`): delete `D`. Exit 1: keep `D`, `[keep]` `"mutate: FAIL counting=<n> killed=<m> against <S>"`. Exit 2: keep `D`, `[keep]` `"mutate: unprovable against <S>"`. Undo any assertion copied into `S` when `D` is kept.
6. **Provenance**: when `D`'s name or docstring names a bug or plan id, add to `S`'s docstring: `Also covers (v268, merged from <D's name>): <D's first docstring line>.` Then **delete `D`** and any import, fixture or constant only it used (each after the imported-name check).

Record per pair in `.test-audit/msg-discord-dup-<k>.txt`: `<D> -> <S>  (mutate PASS counting=<n> killed=<m>)` (a parametrised survivor as `<S>[*]`). Then `python scripts/dev/testrun.py file <each edited file>`: `0 failed`, `0 xfailed`.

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

Run `python .test-audit/fixture_scan.py tests/commands tests/presentation` (the scan reads `test_*.py` only, so `parity_cases/` is not scanned). No group: append `V268-36b fixtures: no candidates` to `.superpowers/sdd/progress.md` and go to Step 7. A group with `narrowest tests` spans both directories: per this part's header, only the copies of one directory holding 3 or more move (into that directory's `conftest.py`); the rest are `not moved: narrowest is tests/ root`. A batch is one target `conftest.py` with up to 5 groups, most files first. Read every copy; for each group:

1. **Imported-name check** per copy (`git grep -n -w "<copy name>" -- tests ':!<copy file>'`): an imported copy stays; with fewer than 3 movable copies left the group is `not moved: imported by <importing file>`. A copy that wraps `reply_harness` (`FakeContext(...)`) may move; `reply_harness.py` itself is not edited.
2. **Shadowing check.** Target name: the most common name in the group (a helper's factory fixture drops the leading `_`: `_make_ctx` → `make_ctx`). `git grep -n -E "def <target>\b" -- tests/conftest.py <target dir>` and `git grep -l -w "<target>" -- <target dir>`: the name must not be in `tests/conftest.py`, and no file outside the group may already use it; otherwise pick a descriptive name and re-check.
3. **Fixture group**: put one copy into `<target dir>/conftest.py` under the target name (create the file with the docstring `"""Shared fixtures for <target dir>/ (v268: moved from test files)."""` and `import pytest`), with a docstring line `(v268: moved from <n> test files)` and the imports it needs. Delete every copy; rename the parameter in tests that requested another name.
4. **Helper group** (plain function): move it into the conftest as a private function plus a factory fixture `@pytest.fixture def <target>(): return _<helper>` (docstring `Factory (v268: moved from <files>).`); in each file delete the copy, add `<target>` to the parameters of every test or fixture calling it, and call `<target>(...)`. A helper used at import time (a `parametrize` list, a module constant) or from `setup_method` cannot take a fixture: `not moved: import-time use`.
5. Remove imports a file no longer uses; `python -m py_compile <target dir>/conftest.py`; `python scripts/dev/testrun.py file <each edited file>`: `0 failed`, `0 xfailed`. Then `python scripts/dev/complexity_gate.py --update` and `python scripts/dev/complexity_gate.py` (both exit 0).

One line per group into `.test-audit/msg-discord-fixtures-<k>.txt`: `fixture <target> -> <target dir>/conftest.py (from <file>, <file>, <file>)`.

- [ ] **Step 5: Gate the batch (gate steps 1, 4, 5)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate discord --before .test-audit/discord.coverage --promote
```

and ask for the messages and the final `GATE PASS`/`GATE FAIL` line. Then, yourself: `python scripts/dev/testrun.py suite discord`, `python scripts/dev/testrun.py suites`, `python scripts/dev/testrun.py file tests/dev/test_suites.py` (plus `tests/dev/test_select_tests.py` when `select_tests.py` changed). Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed`; its function count lower by the deleted tests (DUP/SUBSUMED) or unchanged (fixtures; a rising skip count would show a fixture failing to set up).

**On any failure**: `git checkout HEAD -- <every path this batch edited or deleted>` (and `git clean -f <each conftest.py this batch created>`); DUP/SUBSUMED: the pair's `D` into `[keep]` with `"gate: <first failing message>"`, the other pairs redone (their `mutate` verdicts stand), and if none remain commit only the `[keep]` lines (`test(v268): keep discord DUP/SUBSUMED candidates the gate refused (V268-36b)`); fixtures: the group noted `not moved: gate <first failing message>`, the rest redone.

- [ ] **Step 6: Commit the batch (gate step 2)**

First line `test(v268): drop <n> duplicate/subsumed tests in discord (V268-36b)` or `test(v268): share <n> fixtures in <target dir>/conftest.py (V268-36b)`, a blank line, the batch's lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/select_tests.py scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-discord-<dup|fixtures>-<k>.txt
echo "V268-36b discord <DUP|SUBSUMED|fixtures> batch <k>: deleted/moved <m>, kept/not moved <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/`, `tests/commands/reply_harness.py` or `tests/commands/parity_cases/`.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python scripts/dev/test_audit.py analyse discord
python .test-audit/phase2_list.py DUP discord
python .test-audit/phase2_list.py SUBSUMED discord
python .test-audit/fixture_scan.py tests/commands tests/presentation
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 candidate(s)` for both buckets; only `not moved` fixture groups remain; `--check` exits 0. Under `## Results` → `### Phase 2 — batches` (add the heading, `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` and `|---|---|---|---|---|---|---|---|` if absent), append one row per bucket that had work, e.g. `| V268-36b | discord | DUP | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |` and `| V268-36b | discord | fixtures | <b> | unchanged | <m> groups moved | <q> not moved | <hash>..<hash> |`; below the table `V268-36b mutate verdicts: <p> PASS, <f> FAIL, <u> UNPROVABLE` and one line per group not moved: `V268-36b not moved: <name> (<files>) — <reason>`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 discord DUP/SUBSUMED + fixtures results (V268-36b)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

