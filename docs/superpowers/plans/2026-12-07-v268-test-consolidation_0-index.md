# v268 — Test consolidation: audit, merge, retire (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** none
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-07-v268-test-consolidation-design.md](../specs/2026-12-07-v268-test-consolidation-design.md)
**Brief:** `.superpowers/briefs/2026-12-07-v268-test-consolidation.md`

## Goal

**Why.** The backend suite has grown plan by plan to 16,757 test functions in
1,464 test files across 29 suites, and the frontend to 355 Vitest spec files.
The same behaviour is often pinned twice, tests differ only in literals, one
contract (stores, edge modules, embeds) is re-tested per class, and some tests
witness code or closed experiments that no longer exist. Every change pays that
in maintenance and every push pays it in CI minutes (baseline run 47646073123:
~7 min wall clock, 31 backend jobs, `frontend-test` 333 s on the critical
path). Two suites already sit near the 1,200-function cap (analytics 1,189,
scanning 1,160). The partner chose to **consolidate first** and speed up the
pipeline in a second spec, measured on the smaller suite.

**What changes.** Production code does not change: no file under `swingbot/`,
`bot.py`, `admin_ui.py` or `frontend/src/app/` outside `*.spec.ts` is edited.
What ships is a read-only audit tool (`scripts/dev/test_audit.py` over a small
`scripts/dev/testaudit/` package, mirrored for the frontend in
`frontend/scripts/test-audit.mjs`), a committed protected-test inventory and
keep list, shared contract helpers under `tests/_contracts/` and
`frontend/src/testing/`, and a test tree with fewer functions that covers the
same lines and branches.

**How.** The tool collects per-test coverage suite by suite
(`pytest-cov`, `--cov-context=test`), reads each test's AST (shape hash with
literals abstracted, asserted outcomes, requested inputs, repo imports) and
sorts candidates into six buckets: `DUP`, `SUBSUMED`, `PARAM`, `CONTRACT`,
`RETIRED-DEAD`, `RETIRED-WITNESS`. It never edits a test. Humans (implementers)
act on the report one batch per commit, and every batch passes a five-step
gate: no line or branch the removed tests covered goes uncovered, no skip count
rises (local and CI-equivalent environments), every `DUP`/`SUBSUMED` deletion
survives a mutation spot-check against its survivor, the suite is green with a
falling or equal function count, and every reference to a moved or deleted
file is fixed. Invariant guards that coverage cannot see (lookahead and
truncation witnesses, live/replay parity, cache choice, training-data
point-in-time, seeds, measured-empty tables, `tests/hooks/`, `tests/dev/`) are
protected in code and by `@pytest.mark.invariant` and are never candidates.
No-lift and closed pre-registration witnesses are retired only through the
witness protocol: the measured answer is recorded in the ledger first and the
partner approves each batch.

**What it leaves alone.** CI workflow changes and runner sharding (Spec 2),
raising `max_tests`, and any dead production code the audit finds (listed in
`## Results` for a separate cleanup). The frontend gets no `DUP`/`SUBSUMED`
analysis: Vitest coverage is per run, not per test.

**How we know it worked.** A fresh report shows `DUP`, `PARAM`,
`RETIRED-DEAD` and `RETIRED-WITNESS` empty, every remaining entry on the keep
list with a reason; every test in the Phase 0 protected inventory still exists
(by node id or recorded rename); no source module's line+branch coverage
dropped against the Phase 0 baseline; CI is green; and the spec's `## Results`
records before/after test and file counts, per-suite CI job seconds and
frontend `ng test` seconds.

## Architecture

- **`scripts/dev/testaudit/`** (package, imported by tests with
  `sys.path.insert(0, str(REPO / "scripts" / "dev"))`):
  `__init__.py` (paths), `protect.py` (allowlist + keep list), `shapes.py`
  (AST records), `inventory.py`, `footprint.py` (coverage SQLite reader),
  `collect.py` (suite runs), `buckets.py` (DUP/SUBSUMED/PARAM/CONTRACT),
  `retired.py` (RETIRED-DEAD/WITNESS), `report.py`, `gate.py` (pure
  comparison), `gate_run.py` (re-run + promote), `mutate.py`.
- **`scripts/dev/test_audit.py`** — the CLI: `inventory`, `collect`, `skips`,
  `analyse`, `report`, `gate`, `coverage-diff`, `mutate`. Each task adds its
  subcommand to `build_parser()`; the file is edited in ledger order.
- **State** lives in `.test-audit/` (gitignored): `<suite>.coverage`,
  `<suite>.tests.json`, `<suite>.done.json`, `<suite>.skips.json`,
  `baseline/<suite>.coverage` + `baseline/<suite>.tests.json` (Phase 0, written
  once, never overwritten), `analysis.json`, `report.md`, `versions.json`.
  Committed state: `tests/.audit-keep.toml` (`[protected]`, `[keep]`,
  `[renamed]`) and
  `docs/superpowers/results/2026-12-07-v268-protected-inventory.json`.
- **Batches** (Phases 1–3): one commit per batch, gated, message lists
  `old_test -> surviving_test[id]` or `-> retired: <no-lift plan | dead symbol>`.
- **Frontend**: `frontend/scripts/test-audit-lib.mjs` (+ `.test.mjs`,
  `node --test`), CLI `frontend/scripts/test-audit.mjs`, gate
  `frontend/scripts/test-audit-gate.mjs` (+ lib, + `.test.mjs`) diffing
  `ng test --coverage` runs on the touched source files.

**Tech stack:** Python 3.11, pytest 9, pytest-xdist 3.8, pytest-cov (new) /
coverage 7 (SQLite data files, dynamic contexts), `ast`, `tomllib`; Node
`node:test`, the `typescript` compiler API (~5.9), Vitest 4 through
`@angular/build:unit-test`, `@vitest/coverage-v8` (new dev dependency).

## Global Constraints

- **No production code changes.** Nothing under `swingbot/`, `bot.py`,
  `admin_ui.py`, or `frontend/src/app/` other than `*.spec.ts` files changes.
  Dead production code found by the audit is listed in the spec's
  `## Results`, never deleted here.
- **The tool never edits a test.** Only implementers edit tests, in gated batches.
- **Dependencies:** `pytest-cov` joins the dev block of `requirements.txt`
  (there is no `requirements-dev.txt`; CI installs `requirements.txt`).
  `@vitest/coverage-v8` joins `frontend/package.json` `devDependencies` at the
  major matching `vitest`. Nothing else is added.
- **Protected tests are never candidates in any bucket**: path allowlist in
  code (`testaudit.protect.PROTECTED_PREFIXES`: `tests/hooks/`, `tests/dev/`,
  `tests/backtesting/test_preregistration_ledger_file.py`), the
  `@pytest.mark.invariant` marker (function, class or module `pytestmark`), and
  `[protected]` entries in `tests/.audit-keep.toml`. `[keep]` entries (one-line
  reason each) are excluded from every later report.
- **Collection** runs one suite at a time through the `test-runner` agent, never
  as one local full-suite run, with
  `pytest -o addopts= -p no:cacheprovider -n 4 --dist worksteal --cov=swingbot --cov=scripts --cov-branch --cov-context=test --cov-report=`
  plus `--deselect tests/analytics/test_analytics_perf.py`, `PYTHONHASHSEED=0`,
  `COVERAGE_FILE=.test-audit/<suite>.coverage`. Each finished suite is
  persisted; a restart skips suites with a `.done.json` (long-run checkpoint rule).
- **DB suites** (`storage`, `history-store`, and any suite whose tests reach the
  local Postgres) run after `/replicate-prod-db` in the shared `swing-db`
  container (port 56789, `.env` credentials, never printed).
- **Gate per batch (= one commit):** (1) `test_audit.py gate <suite> --before .test-audit/<suite>.coverage`
  passes: every line/arc the batch's vanished tests covered is still covered by
  the suite or the union of the other suites' stored coverage, and the skipped
  count did not rise locally nor in the CI-equivalent env (no
  `TEST_DATABASE_URL`); (2) the commit message names every deleted or merged
  test as `old_test -> surviving_test[id]` or `-> retired: <no-lift plan | dead symbol>`;
  (3) every `DUP`/`SUBSUMED` deletion passes `test_audit.py mutate` before the
  deletion; (4) `python scripts/dev/testrun.py suite <name>` is `0 failed`,
  `0 xfailed`, and the suite's function count (`suites.count_tests`) falls or
  stays equal; (5) `git grep` of each deleted or moved file's path and module
  name across `scripts/dev/`, docs, skills and `DATA_READERS` is clean, and
  `python scripts/dev/complexity_gate.py --update` drops stale entries. A
  failing step reverts the batch to its last green state and adds the
  candidate to `[keep]` with the reason.
- **Merge rules:** PARAM → one `@pytest.mark.parametrize(..., ids=[...])` with
  readable ids (frontend `it.each`/`describe.each`); CONTRACT →
  `tests/_contracts/<feature>_contract.py` (not `test_*.py`, in no suite),
  ids include the implementation name, implementation list derived from the
  registry where one exists plus a completeness test (frontend
  `frontend/src/testing/<feature>.contract.ts`, `describe<X>Contract(...)`);
  DUP → delete the weaker copy after moving any assertion only it had;
  SUBSUMED → delete only if the broad test asserts the same outcome; every
  merge keeps provenance (docstring or id text naming the bug, plan id or reason).
- **Witness protocol** for every RETIRED-WITNESS deletion: classify
  (dead-code / measured-answer); a measured answer is recorded first in
  `docs/superpowers/results/preregistration-ledger.jsonl` (through
  `scripts/reports/preregistration_ledger.py`) or the plan's results doc,
  quoting the witness's asserted values; a witness guarding live code no other
  test reaches moves to the feature file; each batch is listed to the partner
  in one `AskUserQuestion` and deleted only on approval.
- **`tests/suites.toml`** is edited in the same commit when files vanish or
  move; `max_tests` is never raised.
- **No task runs the full suite** (CI does). Per-task verification is
  `python scripts/dev/testrun.py file <test>` for tool tasks and
  `python scripts/dev/testrun.py suite <name>` for batches (gate step 4).
- **Complexity:** every new function < 15 (`scripts/dev/complexity_gate.py`).
- **Implementation in one worktree** (`.claude/worktrees/v268-test-consolidation`);
  writers do not commit, implementers commit per task (per batch in Phases 1–3)
  as `caominhgiahuy@gmail.com`.
- **Codex mirror:** the docs task changes `docs/claude/testing-cost.md` and
  `AGENTS.md` in the same commit.

## Parallelisation

At most 2 implementers at once (session rule). Disjoint files and no contract
dependency may run together; every sequential edge names its reason.

- **Phase 0 tool (V268-1..V268-12).** V268-1 first (package `testaudit`,
  `protect.py`, marker, dependency). Then V268-2 (`shapes.py`) and V268-5
  (`footprint.py`) are a parallel pair (disjoint files, both need only V268-1).
  V268-3 needs V268-1 (`KeepList`) and V268-2 (`TestRecord`) and creates the
  CLI file. V268-4 needs V268-3 (`inventory` command) and V268-1 (marker
  registered). V268-6 needs V268-2 (`records_for_suite` for `tests.json`) and
  V268-3 (CLI file). V268-7 needs V268-2 and V268-5. V268-8 needs V268-7
  (`Candidate`, same contract). V268-9 needs V268-6, V268-7, V268-8. V268-10
  needs V268-5 only: it may run beside V268-6..V268-9. V268-11 needs V268-10
  and V268-6 (`run_suite`) and edits the CLI after V268-9 (same file
  `scripts/dev/test_audit.py`). V268-12 needs V268-5 (it may run beside
  V268-6..V268-11); V268-12b needs V268-12 and V268-6 and edits the CLI after
  V268-11 (same file).
- **CLI file chain** (`scripts/dev/test_audit.py`, file): V268-3 → V268-6 →
  V268-9 → V268-11 → V268-12b, in that order.
- **V268-13** (Phase 0 run and baseline) needs V268-4, V268-9, V268-11 and
  V268-12b: the baseline is taken once the protected seed is in place and every
  tool Phase 1 uses exists.
- **Phase 1.** V268-14 (RETIRED-DEAD) needs V268-13. V268-15 (RETIRED-WITNESS)
  needs V268-14 (Phase 1 order: dead sweep first shrinks every later report;
  both edit `tests/.audit-keep.toml` and `tests/suites.toml`).
- **V268-16** (`tests/_contracts/` package and `select_tests` routing) has no
  dependency beyond V268-1 and may run any time before the first CONTRACT task.
- **Phase 2 (V268-17..V268-40)** needs V268-15 (Phase 1 done) and V268-16 for
  CONTRACT tasks. **The controller orders Phase 2 groups by the report's
  removable-candidate counts** (`report.suite_order`, recorded by V268-13 in
  the spec's `## Results` and refreshed after Phase 1), not by ledger order.
  Inside a group the bucket order is fixed: PARAM → CONTRACT → DUP/SUBSUMED →
  fixtures (same test files, sequential). Two groups may run as a pair when
  they share no suite; both append to `tests/.audit-keep.toml` and may edit
  `tests/suites.toml` and `scripts/dev/complexity_baseline.json` (file): the
  second to commit rebases on the first.
- **Phase 3 (frontend) starts after Phase 2 is merged** (partner order:
  backend first). V268-41 → V268-42 → V268-42b (same lib and test files). V268-43 (gate, package.json)
  is independent of V268-41/V268-42/V268-42b: parallel pair {V268-41, V268-43}.
  V268-44 (RETIRED-DEAD batch) needs V268-42b and V268-43. V268-45, V268-46,
  V268-47 (PARAM per area) need V268-44 and touch disjoint directories:
  parallel pairs {V268-45, V268-46}, then V268-47. V268-48 (CONTRACT) needs
  V268-45..V268-47 (bucket order).
- **Phase 4.** V268-49 (docs and Codex mirror) needs V268-16 and V268-48 (it
  documents the contract helpers on both sides). V268-50 (done-when
  verification in the worktree) needs V268-49 and every batch task. V268-50b
  is last and runs on `main` after the controller merges and pushes the branch
  (CI runs only on a push to `main`, so CI green and job seconds exist only
  then).
- **Parallel pairs:** {V268-2, V268-5}, {V268-10, V268-7}, {V268-16, any of
  V268-3..V268-15}, {V268-41, V268-43}, {V268-45, V268-46}, and two Phase 2
  groups sharing no suite.
- **Cross-plan:** any plan landing meanwhile that adds tests changes the
  report; rerun `collect` for the touched suites before their batch (the
  baseline under `.test-audit/baseline/` is never re-taken).

## Task ledger

Paths: `td/` = `scripts/dev/testaudit/`, `CLI` = `scripts/dev/test_audit.py`,
`keep` = `tests/.audit-keep.toml`. Phase 2 groups list their suites; the
controller dispatches the groups in report order (see Parallelisation).

| Task | Title | Part | Model | Files (C create / M modify) | Symbols produced for later tasks |
|---|---|---|---|---|---|
| V268-1 | Foundations: pytest-cov, `.test-audit/` ignore, `invariant` marker, `testaudit` package, protect + keep list | 1 | sonnet | M `requirements.txt`, M `.gitignore`, M `pytest.ini`, C `td/__init__.py`, C `td/protect.py`, C `keep`, C `tests/dev/test_audit_protect.py` | `testaudit.REPO: Path`; `AUDIT_DIR = REPO / ".test-audit"`; `BASELINE_DIR = AUDIT_DIR / "baseline"`; `KEEP_FILE = REPO / "tests" / ".audit-keep.toml"`; `protect.PROTECTED_PREFIXES: tuple[str, ...]`; `protect.INVARIANT_MARKER = "invariant"`; `@dataclass(frozen=True) protect.KeepList(protected: dict[str, str], keep: dict[str, str], renamed: dict[str, str])` (keys node id or path prefix, values one-line reason; `renamed` old id → new id); `protect.load_keep(path: Path = KEEP_FILE) -> KeepList`; `protect.protection_reason(nodeid: str, markers: frozenset[str], keep: KeepList) -> str \| None`; `protect.exclusion_reason(nodeid: str, markers: frozenset[str], keep: KeepList) -> str \| None` (protection or keep reason); keep file tables `[protected]`, `[keep]`, `[renamed]` |
| V268-2 | AST records: shape hash, asserted outcomes, inputs, imports, markers | 1 | sonnet | C `td/shapes.py`, C `tests/dev/test_audit_shapes.py` | `@dataclass(frozen=True) shapes.TestRecord(nodeid: str, path: str, name: str, cls: str \| None, lineno: int, shape: str, outcomes: frozenset[str], inputs: frozenset[str], imports: frozenset[str], markers: frozenset[str])` (`nodeid` = `path::[Class::]name`, no parametrize suffix; `path` repo-relative posix; `imports` dotted `module.symbol` for repo modules only); `shapes.shape_hash(fn: ast.FunctionDef \| ast.AsyncFunctionDef) -> str`; `shapes.asserted_outcomes(fn) -> frozenset[str]`; `shapes.requested_inputs(fn) -> frozenset[str]`; `shapes.records_for_file(path: Path, repo: Path = REPO) -> list[TestRecord]`; `shapes.records_for_suite(suite: str, repo: Path = REPO) -> list[TestRecord]` |
| V268-3 | Protected inventory and the CLI's `inventory` command | 1 | sonnet | C `td/inventory.py`, C `CLI`, C `tests/dev/test_audit_inventory.py` | `inventory.INVENTORY_FILE = REPO / "docs/superpowers/results/2026-12-07-v268-protected-inventory.json"`; `inventory.protected_inventory(records: list[TestRecord], keep: KeepList) -> dict[str, str]` (node id → reason); `inventory.marker_count(records: list[TestRecord]) -> int`; `inventory.missing(saved: dict[str, str], records: list[TestRecord], keep: KeepList) -> list[str]` (saved ids absent now, after `keep.renamed`); `test_audit.build_parser() -> argparse.ArgumentParser`; `test_audit.main(argv: list[str] \| None = None) -> int`; subcommand `inventory [--write] [--check]` (exit 1 when `--check` finds a missing id) |
| V268-4 | Seed the protected list and tag invariant tests in place | 1 | opus | M `keep` (`[protected]` seed with reasons), M test files carrying lookahead/truncation, parity (scan-replay gate, entry-signal single source, `test_override_fidelity_*`), cache-choice, training-data PIT, seed (`WEEK_BOOTSTRAP_SEED`) and measured-empty-table guards (add `@pytest.mark.invariant` / `pytestmark`), C `docs/superpowers/results/2026-12-07-v268-protected-inventory.json` | the committed inventory file (shape: `{"generated": "<date>", "marker_count": int, "tests": {nodeid: reason}}`) |
| V268-5 | Coverage footprints from the coverage SQLite file | 2 | sonnet | C `td/footprint.py`, C `tests/dev/test_audit_footprint.py` | `@dataclass(frozen=True) footprint.Footprint(lines: frozenset[tuple[str, int]], arcs: frozenset[tuple[str, int, int]])` with `union(other) -> Footprint`, `issubset(other) -> bool`, `is_empty() -> bool`; `footprint.EMPTY`; `footprint.context_nodeid(context: str) -> str \| None` (drops `\|setup`/`\|run`/`\|teardown` and the `[param]` suffix; `""` → None); `footprint.load_footprints(cov_file: Path, repo: Path = REPO) -> dict[str, Footprint]`; `footprint.suite_union(cov_file: Path, repo: Path = REPO) -> Footprint`; `footprint.union_of(cov_files: Iterable[Path], repo: Path = REPO) -> Footprint`; `footprint.by_module(fp: Footprint) -> dict[str, Footprint]` |
| V268-6 | Collect: per-suite coverage run, checkpoint, skips, tool versions | 2 | sonnet | C `td/collect.py`, M `CLI` (`collect`, `skips`), C `tests/dev/test_audit_collect.py` | `collect.PERF_DESELECT = ("tests/analytics/test_analytics_perf.py",)`; `@dataclass collect.RunResult(rc: int, passed: int, skipped: int, failed: int, seconds: float)`; `collect.collect_command(suite: str, junit: Path, *, coverage: bool = True) -> list[str]`; `collect.collect_env(cov_file: Path \| None, *, ci: bool = False, base: dict[str, str] \| None = None) -> dict[str, str]` (`PYTHONHASHSEED=0`, `COVERAGE_FILE`; `ci=True` drops `TEST_DATABASE_URL`); `collect.skipped_count(junit: Path) -> int`; `collect.run_suite(suite: str, cov_file: Path \| None, junit: Path, *, ci: bool = False) -> RunResult`; `collect.collect_suite(suite: str, *, force: bool = False) -> RunResult` (writes `<suite>.coverage`, `<suite>.tests.json`, `<suite>.done.json`; copies both to `baseline/` once; skips when `.done.json` exists and not `force`); `collect.record_skips(suite: str) -> dict[str, int]` (`<suite>.skips.json` `{"local": n, "ci": m}`); `collect.tool_versions() -> dict[str, str]` (`versions.json`, includes the command) |
| V268-7 | Buckets DUP, SUBSUMED, PARAM, CONTRACT | 2 | sonnet | C `td/buckets.py`, C `tests/dev/test_audit_buckets.py` | `buckets.BUCKET_ORDER = ("RETIRED-DEAD", "RETIRED-WITNESS", "PARAM", "CONTRACT", "DUP", "SUBSUMED")`; `@dataclass(frozen=True) buckets.Candidate(bucket: str, suite: str, nodeids: tuple[str, ...], survivor: str \| None, removable: int, detail: str)` with `to_dict() -> dict` and `Candidate.from_dict(d: dict) -> Candidate`; `buckets.find_dup(records, footprints, suite) -> list[Candidate]`; `buckets.find_subsumed(records, footprints, suite) -> list[Candidate]`; `buckets.find_param(records, suite) -> list[Candidate]`; `buckets.find_contract(records, suite) -> list[Candidate]` |
| V268-8 | Buckets RETIRED-DEAD and RETIRED-WITNESS | 2 | sonnet | C `td/retired.py`, C `tests/dev/test_audit_retired.py` | `retired.symbol_exists(dotted: str, repo: Path = REPO) -> bool` (AST of the target module, no import); `retired.find_dead(records, suite, repo: Path = REPO) -> list[Candidate]`; `retired.witness_stamps(repo: Path = REPO) -> dict[str, str]` (token → source: `vN` and slug tokens from `docs/superpowers/plans/no-lift/` and the closed pre-registration table in `docs/claude/backtest-methodology.md`); `retired.find_witness(records, suite, stamps: dict[str, str]) -> list[Candidate]` |
| V268-9 | Analyse and report: `analysis.json`, ranked `report.md`, suite order | 2 | sonnet | C `td/report.py`, M `CLI` (`analyse`, `report`), C `tests/dev/test_audit_report.py` | `report.analyse_suite(suite: str, keep: KeepList, repo: Path = REPO) -> list[Candidate]` (exclusions applied); `report.analyse(suites: list[str]) -> dict[str, list[Candidate]]` (writes `analysis.json`); `report.load_analysis(path: Path = AUDIT_DIR / "analysis.json") -> dict[str, list[Candidate]]`; `report.suite_order(analysis) -> list[tuple[str, int]]` (descending removable); `report.render_report(analysis) -> str`; `report.write_report(analysis) -> Path` (`.test-audit/report.md`, one table per suite, sections per bucket) |
| V268-10 | Gate logic: vanished tests, lost lines/arcs, exemptions, skip rise, coverage drop | 3 | opus | C `td/gate.py`, C `tests/dev/test_audit_gate.py` | `gate.vanished(before_tests: Iterable[str], after_tests: Iterable[str]) -> set[str]`; `gate.lost(before: dict[str, Footprint], gone: set[str], still: Footprint) -> Footprint`; `gate.apply_exemptions(lost: Footprint, exempt: Iterable[str]) -> Footprint` (entries `path` or `path:line`); `gate.skip_rise(before: dict[str, int], after: dict[str, int]) -> list[str]`; `@dataclass gate.GateResult(ok: bool, lost: Footprint, messages: list[str])`; `gate.evaluate(before: dict[str, Footprint], before_tests, after_tests, still: Footprint, skips_before: dict[str, int], skips_after: dict[str, int], exempt: Iterable[str] = ()) -> GateResult`; `gate.coverage_drop(before: Footprint, after: Footprint) -> dict[str, tuple[int, int]]` (module → lines lost, arcs lost) |
| V268-11 | Gate runner and CLI: `gate`, `coverage-diff`, promote | 3 | sonnet | C `td/gate_run.py`, M `CLI` (`gate`, `coverage-diff`), C `tests/dev/test_audit_gate_cli.py` | `gate_run.run_gate(suite: str, before: Path, *, exempt: list[str] = (), promote: bool = False) -> GateResult` (re-runs into `<suite>.after.coverage`, CI-env skips, unions the other suites' `.test-audit/<other>.coverage`; `promote` replaces `<suite>.coverage`/`.tests.json`/`.skips.json` on pass); `gate_run.coverage_diff(before_dir: Path, after_dir: Path) -> dict[str, tuple[int, int]]`; CLI `gate <suite> --before <cov> [--exempt FILE] [--promote]`, `coverage-diff --before-dir DIR --after-dir DIR` (exit 1 on any drop) |
| V268-12 | Mutation spot-check module: operators, mutant choice, overlay | 3 | opus | C `td/mutate.py`, C `tests/dev/test_audit_mutate.py` | `mutate.OPERATORS = ("compare", "negate", "return_none", "const_pm1")`; `@dataclass(frozen=True) mutate.Mutant(path: str, line: int, operator: str)`; `mutate.mutate_source(source: str, line: int, operator: str) -> str \| None`; `mutate.pick_mutants(fp: Footprint, repo: Path = REPO, minimum: int = 3) -> list[Mutant]` (deterministic; `swingbot/`, `bot.py`, `admin_ui.py` lines only); `mutate.build_overlay(mutant: Mutant, tmp: Path, repo: Path = REPO) -> Path`; `mutate.node_passes(nodeid: str, overlay: Path \| None, repo: Path = REPO) -> bool` (`python -P -m pytest -o addopts= -p no:cacheprovider -q <nodeid>`, `PYTHONPATH=<overlay>{pathsep}<repo>`, cwd repo root); `@dataclass mutate.MutateResult(verdict: str, counting: int, killed: int, mutants: list[Mutant])` (`"pass"`/`"fail"`/`"unprovable"`); `mutate.mutate_pair(deleted: str, survivor: str, fp: Footprint, repo: Path = REPO) -> MutateResult`; CLI `mutate <deleted> <survivor> --suite <suite>` (exit 0 pass, 1 fail, 2 unprovable) |
| V268-12b | Mutation runner, pair verdict and the CLI `mutate` (split from V268-12) | 3 | opus | M `td/mutate.py` (`MutateResult`, `node_passes`, `mutate_pair`), M `CLI` (`mutate`), M `tests/dev/test_audit_mutate.py` | the V268-12 row's `node_passes`, `MutateResult`, `mutate_pair` and CLI `mutate` land here (`node_passes` also passes `--import-mode=append`) |
| V268-13 | Phase 0 run: collect every suite, analyse, report, baseline into `## Results` | 3b | sonnet | M spec `## Results`, M `docs/superpowers/results/2026-12-07-v268-protected-inventory.json` (refresh) | `.test-audit/baseline/*` (local, gitignored); the Phase 2 order table (`suite_order`) in the spec's `## Results` |
| V268-14 | Phase 1a: RETIRED-DEAD sweep, one gated commit per suite | 4 | sonnet | M/D test files listed under RETIRED-DEAD, M `tests/suites.toml` when a file vanishes, M `keep`, M `scripts/dev/select_tests.py` / `tests/dev/test_select_tests.py` on a reference hit, M `scripts/dev/complexity_baseline.json`, M spec `## Results` (dead production code list) | - |
| V268-15 | Phase 1b: RETIRED-WITNESS through the witness protocol | 4 | opus | M `docs/superpowers/results/preregistration-ledger.jsonl` (or the plan's results doc), M/D witness test files, M feature test files receiving moved live-code guards, M `tests/suites.toml`, M `keep`, M `scripts/dev/complexity_baseline.json` | - |
| V268-16 | Contract helper package `tests/_contracts/` and its `changed` routing | 4 | sonnet | C `tests/_contracts/__init__.py`, M `scripts/dev/select_tests.py`, M `tests/dev/test_select_tests.py`, C `tests/dev/test_contracts_pkg.py` | `_contracts.registry_params(names: Iterable[str]) -> list` (`pytest.param(name, id=name)`, sorted); `_contracts.assert_registry_complete(registry: Iterable[str], covered: Iterable[str], *, what: str) -> None` (AssertionError naming the missing entries); a change under `tests/_contracts/` makes `testrun.py changed` widen |
| V268-17 | Backtesting group: PARAM (`backtesting-arms`, `backtesting-a-k`, `backtesting-l-z`, `backtesting-scenarios`) | 5 | sonnet | M test files under `tests/backtesting/`, M `keep`, M `tests/suites.toml` if a file vanishes | - |
| V268-18 | Backtesting group: CONTRACT | 5 | sonnet | C `tests/_contracts/<feature>_contract.py` per contract, M test files under `tests/backtesting/`, M `keep` | - |
| V268-19 | Backtesting group: DUP/SUBSUMED | 5 | sonnet | M test files under `tests/backtesting/`, M `keep` | - |
| V268-20 | Backtesting group: fixtures to the narrowest shared `conftest.py` | 5 | sonnet | M/C `tests/backtesting/**/conftest.py`, M test files under `tests/backtesting/` | - |
| V268-21 | Planning group: PARAM (`planning`, `planning-plans`) | 5b | sonnet | M test files under `tests/planning/`, M `keep` | - |
| V268-22 | Planning group: CONTRACT | 5b | sonnet | C `tests/_contracts/<feature>_contract.py`, M test files under `tests/planning/`, M `keep` | - |
| V268-23 | Planning group: DUP/SUBSUMED | 5b | sonnet | M test files under `tests/planning/`, M `keep` | - |
| V268-24 | Planning group: fixtures | 5b | sonnet | M/C `tests/planning/conftest.py`, M test files under `tests/planning/` | - |
| V268-25 | Scanning group: PARAM (`scanning`) | 6 | sonnet | M test files under `tests/scanning/`, M `keep` | - |
| V268-26 | Scanning group: CONTRACT | 6 | sonnet | C `tests/_contracts/<feature>_contract.py`, M test files under `tests/scanning/`, M `keep` | - |
| V268-27 | Scanning group: DUP/SUBSUMED | 6 | sonnet | M test files under `tests/scanning/`, M `keep` | - |
| V268-28 | Scanning group: fixtures | 6 | sonnet | M/C `tests/scanning/conftest.py`, M test files under `tests/scanning/` | - |
| V268-29 | Admin group: PARAM (`admin`, `admin-core`, `admin-perf`, `admin-snapshots`) | 6b | sonnet | M test files under `tests/admin/`, `tests/admin_perf/`, `tests/admin_snapshots/`, M `keep`, M `tests/suites.toml` if a file vanishes | - |
| V268-30 | Admin group: CONTRACT | 6b | sonnet | C `tests/_contracts/<feature>_contract.py`, M admin test files, M `keep` | - |
| V268-31 | Admin group: DUP/SUBSUMED | 6b | sonnet | M admin test files, M `keep` | - |
| V268-32 | Admin group: fixtures | 6b | sonnet | M/C `tests/admin*/conftest.py`, M admin test files | - |
| V268-33 | Analytics: PARAM + CONTRACT (`analytics`) | 7 | sonnet | M test files under `tests/analytics/`, C `tests/_contracts/<feature>_contract.py`, M `keep` | - |
| V268-34 | Analytics: DUP/SUBSUMED + fixtures | 7 | sonnet | M test files and `conftest.py` under `tests/analytics/`, M `keep` | - |
| V268-35 | Scripts group: PARAM + CONTRACT (`tooling`, `backtest-scripts`); `V268-35b` holds DUP/SUBSUMED + fixtures | 7 | sonnet | M test files under `tests/scripts/`, `tests/backtest_scripts/`, M `keep`, M `tests/suites.toml` if a file vanishes | - |
| V268-35b | Scripts group: DUP/SUBSUMED + fixtures (split from V268-35) | 7 | sonnet | M test files under `tests/scripts/`, `tests/backtest_scripts/`, M/C `tests/scripts/conftest.py`, M `tests/backtest_scripts/conftest.py` (append), M `keep` | - |
| V268-36 | Discord group: PARAM + CONTRACT (`discord`); `V268-36b` holds DUP/SUBSUMED + fixtures | 7 | sonnet | M test files under `tests/commands/`, `tests/presentation/`, M `keep` | - |
| V268-36b | Discord group: DUP/SUBSUMED + fixtures (split from V268-36) | 7 | sonnet | M test files under `tests/commands/`, `tests/presentation/`, C their `conftest.py`, M `keep` | - |
| V268-37 | Market group: PARAM + CONTRACT (`market-signals`, `market-data`, `charts`); `V268-37b` holds DUP/SUBSUMED + fixtures | 7b | sonnet | M test files under `tests/market/`, `tests/regime/`, `tests/marketdata/`, `tests/charts/`, M `keep` | - |
| V268-37b | Market group: DUP/SUBSUMED + fixtures (split from V268-37) | 7b | sonnet | M test files under `tests/market/`, `tests/regime/`, `tests/marketdata/`, `tests/charts/`, C their `conftest.py`, M `keep` | - |
| V268-38 | Storage group: PARAM + CONTRACT (`storage`, `history-store`; DB suites); `V268-38b` holds DUP/SUBSUMED + fixtures | 7b | sonnet | M test files under `tests/db/`, `tests/tracking/`, `tests/history_store/`, M `keep` | - |
| V268-38b | Storage group: DUP/SUBSUMED + fixtures (split from V268-38) | 7b | sonnet | M test files under `tests/db/`, `tests/tracking/`, `tests/history_store/`, M `tests/db/conftest.py`/`tests/history_store/conftest.py` (append), C `tests/tracking/conftest.py`, M `keep` | - |
| V268-39 | Strategy group: PARAM + CONTRACT (`scout`, `edge`, `excursion`); `V268-39b` holds DUP/SUBSUMED + fixtures | 7b | sonnet | M test files under `tests/scout/`, `tests/edge/`, `tests/excursion/`, M `keep` | - |
| V268-39b | Strategy group: DUP/SUBSUMED + fixtures (split from V268-39) | 7b | sonnet | M test files under `tests/scout/`, `tests/edge/`, `tests/excursion/`, C their `conftest.py`, M `keep` | - |
| V268-40 | Small suites: PARAM + CONTRACT (`config`, `infra`, `rollback`, `refresher`, `analysis-cache`, `live-api`, `dev-setup`); `V268-40b` holds DUP/SUBSUMED + fixtures | 7c | sonnet | M test files under `tests/test_*.py`, `tests/infra/`, `tests/rollback/`, `tests/refresher/`, `tests/admin_market/`, `tests/analysis_cache/`, `tests/live_api/` (`dev-setup` is wholly protected: expect no candidate), M `keep` | - |
| V268-40b | Small suites: DUP/SUBSUMED + fixtures (split from V268-40) | 7c | sonnet | M test files of the small suites, M `tests/admin_market/`/`tests/analysis_cache/`/`tests/live_api/` `conftest.py` (append), C `tests/{infra,rollback,refresher}/conftest.py`, M `keep` | - |
| V268-41 | Frontend audit lib: spec records, shape hash, PARAM, CONTRACT | 8 | sonnet | C `frontend/scripts/test-audit-lib.mjs`, C `frontend/scripts/test-audit-lib.test.mjs` | `specRecords(file: string, source: string) -> Array<{file, title, describePath: string[], line, shape}>`; `shapeHash(node: ts.Node) -> string`; `findParam(records) -> Candidate[]`; `findContract(records) -> Candidate[]`; `Candidate = {bucket, file, ids: string[], removable, detail}`; `parseKeepToml(text: string) -> {protected, keep, renamed}` (string-to-string maps) |
| V268-42 | Frontend RETIRED-DEAD, keep matching and the report renderer; `V268-42b` holds the CLI | 8 | sonnet | M `frontend/scripts/test-audit-lib.mjs`, M `frontend/scripts/test-audit-lib.test.mjs` | `exportedNames(file: string, io?) -> Set<string> \| null`; `findDead(records, imports, resolveExports) -> Candidate[]`; `applyKeep(candidates, keep)`; `renderReport({specFiles, tests, candidates}) -> string` |
| V268-42b | The frontend `test-audit.mjs` CLI (split from V268-42) | 8 | sonnet | C `frontend/scripts/test-audit.mjs`, M `frontend/scripts/test-audit-lib.test.mjs` | CLI `node frontend/scripts/test-audit.mjs [--repo <dir>]` writes `.test-audit/frontend-analysis.json` and `.test-audit/frontend-report.md` (repo root), keep list from `tests/.audit-keep.toml` |
| V268-43 | Frontend gate: `@vitest/coverage-v8`, coverage snapshot and compare | 8 | sonnet | M `frontend/package.json`, M `frontend/package-lock.json`, C `frontend/scripts/test-audit-gate-lib.mjs`, C `frontend/scripts/test-audit-gate.mjs`, C `frontend/scripts/test-audit-gate-lib.test.mjs` | `lostLines(before: object, after: object, files: string[]) -> Record<string, number[]>` (istanbul `coverage-final.json` shape, covered statements' lines); CLI `node frontend/scripts/test-audit-gate.mjs snapshot --out <file>` and `compare --before <file> --files <src...>` (exit 1 on a lost line) |
| V268-44 | Frontend batch: RETIRED-DEAD | 9 | sonnet | M/D `frontend/**/*.spec.ts` listed under RETIRED-DEAD, M `keep` | - |
| V268-45 | Frontend batch: PARAM in `frontend/src/app/ui/` | 9 | sonnet | M `frontend/src/app/ui/**/*.spec.ts`, M `keep` | - |
| V268-46 | Frontend batch: PARAM in `frontend/src/app/workspaces/` | 9 | sonnet | M `frontend/src/app/workspaces/**/*.spec.ts`, M `keep` | - |
| V268-47 | Frontend batch: PARAM in `shell/`, `stores/`, `api/`, `auth/`, `pwa/`, `routing/`, `voice/`, `testing/`, root | 9 | sonnet | M those `*.spec.ts`, M `keep` | - |
| V268-48 | Frontend batch: CONTRACT into `frontend/src/testing/` | 9 | sonnet | C `frontend/src/testing/<feature>.contract.ts`, M the spec files that adopt it, M `keep` | `describe<X>Contract(...)` per feature (names chosen from the report) |
| V268-49 | Docs: "Writing tests that don't duplicate" and the Codex mirror | 10 | haiku | M `docs/claude/testing-cost.md`, M `AGENTS.md`, M `tests/dev/test_agents_md_size.py` (`KEPT` phrase) | section `## Writing tests that don't duplicate` in `testing-cost.md` |
| V268-50 | Done-when verification in the worktree: fresh report, protected inventory, coverage vs Phase 0; `V268-50b` holds CI and before/after | 10 | sonnet | M spec `## Results` (`### Done when`, row `\| CI green \| pending: V268-50b \|`); the inventory JSON is not rewritten (renames go through `[renamed]`) | `### Done when (<date>, worktree HEAD <hash>)` in the spec |
| V268-50b | On `main` after the merge: CI green, before/after counts, CI seconds, guide check (split from V268-50) | 10 | sonnet | M spec `## Results` (fills the CI row; `#### Before / after`, `#### Per suite after`, `#### CI seconds`, `#### Guide`) | - |

## Context refs

```text
V268-1 | part: 1 | code: requirements.txt, .gitignore, pytest.ini, +scripts/dev/testaudit/__init__.py, +scripts/dev/testaudit/protect.py, +tests/.audit-keep.toml, +tests/dev/test_audit_protect.py, tests/dev/test_suites.py | spec: 1. Audit tool (read-only); Scope | needs: -
V268-2 | part: 1 | code: scripts/dev/suites.py::expand, scripts/dev/suites.py::test_files, +scripts/dev/testaudit/shapes.py, +tests/dev/test_audit_shapes.py | spec: 1. Audit tool (read-only) | needs: V268-1
V268-3 | part: 1 | code: scripts/dev/suites.py::names, scripts/dev/suites.py::paths_for, +scripts/dev/testaudit/inventory.py, +scripts/dev/test_audit.py, +tests/dev/test_audit_inventory.py, tests/dev/test_doc_section.py | spec: 1. Audit tool (read-only); Done when | needs: V268-1, V268-2
V268-4 | part: 1 | code: tests/backtesting/test_preregistration_ledger_file.py::_closed_table_tags, tests/analytics/test_override_fidelity_replay.py, tests/history_store/test_training_data_pit.py, tests/backtesting/test_week_bootstrap_pin.py, docs/claude/known-traps.md, tests/.audit-keep.toml, +docs/superpowers/results/2026-12-07-v268-protected-inventory.json | spec: 1. Audit tool (read-only) | needs: V268-1, V268-3
V268-5 | part: 2 | code: +scripts/dev/testaudit/footprint.py, +tests/dev/test_audit_footprint.py | spec: 1. Audit tool (read-only) | needs: V268-1
V268-6 | part: 2 | code: scripts/dev/testrun.py::build_args, scripts/dev/testrun.py::run, scripts/dev/testrun.py::suite_paths, scripts/dev/suites.py::paths_for, scripts/dev/test_audit.py, +scripts/dev/testaudit/collect.py, +tests/dev/test_audit_collect.py | spec: 1. Audit tool (read-only); 4. Rollout | needs: V268-3, V268-2
V268-7 | part: 2 | code: scripts/dev/testaudit/shapes.py, scripts/dev/testaudit/footprint.py, +scripts/dev/testaudit/buckets.py, +tests/dev/test_audit_buckets.py | spec: 1. Audit tool (read-only); 2. Merge rules per bucket | needs: V268-2, V268-5
V268-8 | part: 2 | code: scripts/dev/testaudit/buckets.py, tests/backtesting/test_preregistration_ledger_file.py::_closed_table_tags, docs/claude/backtest-methodology.md, +scripts/dev/testaudit/retired.py, +tests/dev/test_audit_retired.py | spec: 1. Audit tool (read-only); 2. Merge rules per bucket | needs: V268-7
V268-9 | part: 2b | code: scripts/dev/testaudit/protect.py, scripts/dev/testaudit/buckets.py, scripts/dev/testaudit/retired.py, scripts/dev/test_audit.py, +scripts/dev/testaudit/report.py, +tests/dev/test_audit_report.py | spec: 1. Audit tool (read-only); 4. Rollout | needs: V268-6, V268-7, V268-8
V268-10 | part: 3 | code: scripts/dev/testaudit/footprint.py, +scripts/dev/testaudit/gate.py, +tests/dev/test_audit_gate.py | spec: 1. Audit tool (read-only); 3. Safety gate (every batch = one commit) | needs: V268-5
V268-11 | part: 3 | code: scripts/dev/testaudit/collect.py, scripts/dev/testaudit/gate.py, scripts/dev/test_audit.py, +scripts/dev/testaudit/gate_run.py, +tests/dev/test_audit_gate_cli.py | spec: 1. Audit tool (read-only); 3. Safety gate (every batch = one commit) | needs: V268-6, V268-9, V268-10
V268-12 | part: 3 | code: scripts/dev/testaudit/footprint.py, +scripts/dev/testaudit/mutate.py, +tests/dev/test_audit_mutate.py | spec: 1. Audit tool (read-only); 3. Safety gate (every batch = one commit) | needs: V268-5
V268-12b | part: 3 | code: scripts/dev/testaudit/mutate.py, scripts/dev/testaudit/collect.py, scripts/dev/test_audit.py, tests/dev/test_audit_mutate.py::+test_mutate_pair_end_to_end_with_real_pytest_runs | spec: 1. Audit tool (read-only); 3. Safety gate (every batch = one commit) | needs: V268-12, V268-6, V268-11
V268-13 | part: 3b | code: scripts/dev/test_audit.py, scripts/dev/testaudit/report.py, docs/superpowers/results/2026-12-07-v268-protected-inventory.json | spec: 4. Rollout; Results; Why | needs: V268-4, V268-9, V268-11, V268-12b
V268-14 | part: 4 | code: scripts/dev/test_audit.py, scripts/dev/testaudit/retired.py, tests/suites.toml, scripts/dev/select_tests.py, tests/dev/test_select_tests.py, scripts/dev/complexity_gate.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit); 4. Rollout | needs: V268-13
V268-15 | part: 4 | code: scripts/reports/preregistration_ledger.py::build_parser, docs/superpowers/results/preregistration-ledger.jsonl, tests/backtesting/test_preregistration_ledger_file.py, docs/claude/backtest-methodology.md, scripts/dev/test_audit.py, tests/suites.toml, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit); 4. Rollout | needs: V268-14
V268-16 | part: 4 | code: scripts/dev/select_tests.py, tests/dev/test_select_tests.py, scripts/dev/suites.py::test_files, +tests/_contracts/__init__.py, +tests/dev/test_contracts_pkg.py | spec: 2. Merge rules per bucket | needs: V268-1
V268-17 | part: 5 | code: scripts/dev/test_audit.py, scripts/dev/suites.py::count_tests, tests/suites.toml, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit); 4. Rollout | needs: V268-15
V268-18 | part: 5 | code: tests/_contracts/__init__.py, scripts/dev/test_audit.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-16, V268-17
V268-19 | part: 5 | code: scripts/dev/testaudit/mutate.py, scripts/dev/test_audit.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-18
V268-20 | part: 5 | code: tests/conftest.py, scripts/dev/test_audit.py | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-19
V268-21 | part: 5b | code: scripts/dev/test_audit.py, scripts/dev/suites.py::count_tests, tests/suites.toml, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit); 4. Rollout | needs: V268-15
V268-22 | part: 5b | code: tests/_contracts/__init__.py, scripts/dev/test_audit.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-16, V268-21
V268-23 | part: 5b | code: scripts/dev/testaudit/mutate.py, scripts/dev/test_audit.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-22
V268-24 | part: 5b | code: tests/conftest.py, scripts/dev/test_audit.py | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-23
V268-25 | part: 6 | code: scripts/dev/test_audit.py, scripts/dev/suites.py::count_tests, tests/suites.toml, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit); 4. Rollout | needs: V268-15
V268-26 | part: 6 | code: tests/_contracts/__init__.py, scripts/dev/test_audit.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-16, V268-25
V268-27 | part: 6 | code: scripts/dev/testaudit/mutate.py, scripts/dev/test_audit.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-26
V268-28 | part: 6 | code: tests/conftest.py, scripts/dev/test_audit.py | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-27
V268-29 | part: 6b | code: scripts/dev/test_audit.py, scripts/dev/suites.py::count_tests, tests/suites.toml, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit); 4. Rollout | needs: V268-15
V268-30 | part: 6b | code: tests/_contracts/__init__.py, scripts/dev/test_audit.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-16, V268-29
V268-31 | part: 6b | code: scripts/dev/testaudit/mutate.py, scripts/dev/test_audit.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-30
V268-32 | part: 6b | code: tests/conftest.py, scripts/dev/test_audit.py | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-31
V268-33 | part: 7 | code: tests/_contracts/__init__.py, scripts/dev/test_audit.py, scripts/dev/suites.py::count_tests, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit); 4. Rollout | needs: V268-15, V268-16
V268-34 | part: 7 | code: scripts/dev/testaudit/mutate.py, scripts/dev/test_audit.py, tests/conftest.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-33
V268-35 | part: 7 | code: tests/_contracts/__init__.py, scripts/dev/testaudit/mutate.py, scripts/dev/test_audit.py, tests/suites.toml, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit); 4. Rollout | needs: V268-15, V268-16
V268-35b | part: 7 | code: scripts/dev/testaudit/mutate.py, scripts/dev/test_audit.py, tests/conftest.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-35
V268-36 | part: 7 | code: tests/_contracts/__init__.py, scripts/dev/testaudit/mutate.py, scripts/dev/test_audit.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit); 4. Rollout | needs: V268-15, V268-16
V268-36b | part: 7 | code: scripts/dev/testaudit/mutate.py, scripts/dev/test_audit.py, tests/conftest.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-36
V268-37 | part: 7b | code: tests/_contracts/__init__.py, scripts/dev/testaudit/mutate.py, scripts/dev/test_audit.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit); 4. Rollout | needs: V268-15, V268-16
V268-37b | part: 7b | code: scripts/dev/testaudit/mutate.py, scripts/dev/test_audit.py, tests/conftest.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-37
V268-38 | part: 7b | code: tests/_contracts/__init__.py, scripts/dev/testaudit/mutate.py, scripts/dev/test_audit.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit); 4. Rollout | needs: V268-15, V268-16
V268-38b | part: 7b | code: scripts/dev/testaudit/mutate.py, scripts/dev/test_audit.py, tests/conftest.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-38
V268-39 | part: 7b | code: tests/_contracts/__init__.py, scripts/dev/testaudit/mutate.py, scripts/dev/test_audit.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit); 4. Rollout | needs: V268-15, V268-16
V268-39b | part: 7b | code: scripts/dev/testaudit/mutate.py, scripts/dev/test_audit.py, tests/conftest.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-39
V268-40 | part: 7c | code: tests/_contracts/__init__.py, scripts/dev/testaudit/mutate.py, scripts/dev/test_audit.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit); 4. Rollout | needs: V268-15, V268-16
V268-40b | part: 7c | code: scripts/dev/testaudit/mutate.py, scripts/dev/test_audit.py, tests/conftest.py, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-40
V268-41 | part: 8 | code: frontend/scripts/layout-audit-lib.test.mjs, frontend/scripts/layout-audit-lib.mjs, frontend/package.json, +frontend/scripts/test-audit-lib.mjs, +frontend/scripts/test-audit-lib.test.mjs | spec: 1. Audit tool (read-only); 2. Merge rules per bucket | needs: -
V268-42 | part: 8 | code: frontend/scripts/test-audit-lib.mjs, frontend/scripts/test-audit-lib.test.mjs, tests/.audit-keep.toml | spec: 1. Audit tool (read-only) | needs: V268-41
V268-42b | part: 8 | code: frontend/scripts/test-audit-lib.mjs, frontend/scripts/test-audit-lib.test.mjs, tests/.audit-keep.toml, +frontend/scripts/test-audit.mjs | spec: 1. Audit tool (read-only) | needs: V268-42
V268-43 | part: 8 | code: frontend/package.json, frontend/vitest.config.ts, frontend/angular.json, frontend/scripts/ng-test.mjs, +frontend/scripts/test-audit-gate-lib.mjs, +frontend/scripts/test-audit-gate.mjs, +frontend/scripts/test-audit-gate-lib.test.mjs | spec: 1. Audit tool (read-only); 3. Safety gate (every batch = one commit) | needs: -
V268-44 | part: 9 | code: frontend/scripts/test-audit.mjs, frontend/scripts/test-audit-gate.mjs, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit); 4. Rollout | needs: V268-42b, V268-43
V268-45 | part: 9 | code: frontend/scripts/test-audit.mjs, frontend/scripts/test-audit-gate.mjs, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-44
V268-46 | part: 9 | code: frontend/scripts/test-audit.mjs, frontend/scripts/test-audit-gate.mjs, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-44
V268-47 | part: 9 | code: frontend/scripts/test-audit.mjs, frontend/scripts/test-audit-gate.mjs, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-44
V268-48 | part: 9 | code: frontend/scripts/test-audit.mjs, frontend/scripts/test-audit-gate.mjs, frontend/tsconfig.spec.json, frontend/tsconfig.app.json, tests/.audit-keep.toml | spec: 2. Merge rules per bucket; 3. Safety gate (every batch = one commit) | needs: V268-45, V268-46, V268-47
V268-49 | part: 10 | code: docs/claude/testing-cost.md, AGENTS.md, tests/dev/test_agents_md_size.py, tests/hooks/test_codex_mirror.py | spec: 2. Merge rules per bucket; 4. Rollout | needs: V268-16, V268-48
V268-50 | part: 10 | code: scripts/dev/test_audit.py, scripts/dev/testaudit/gate_run.py, scripts/dev/testaudit/inventory.py, frontend/scripts/test-audit.mjs, docs/superpowers/results/2026-12-07-v268-protected-inventory.json | spec: Done when; Results | needs: V268-13, V268-49
V268-50b | part: 10 | code: scripts/dev/suites.py, scripts/dev/guide_sources.py, frontend/scripts/test-audit.mjs, .github/workflows/deploy.yml | spec: Done when; Results | needs: V268-50
```

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-12-07-v268-test-consolidation_1-audit-foundations.md` | V268-1..V268-4 | dependency, marker, `testaudit` package, protect + keep list, AST records, inventory + CLI, protected seed and tagging |
| 2 | `2026-12-07-v268-test-consolidation_2-audit-analysis.md` | V268-5..V268-8 | coverage footprints, suite collection with checkpoint and skips, the six buckets, analysis |
| 2b | `2026-12-07-v268-test-consolidation_2b-audit-report.md` | V268-9 | the report (split off: part 2 reached the line cap) |
| 3 | `2026-12-07-v268-test-consolidation_3-gate-mutate-baseline.md` | V268-10..V268-12b | gate logic and runner, mutation spot-check (module, runner, CLI) |
| 3b | `2026-12-07-v268-test-consolidation_3b-phase0-baseline.md` | V268-13 | Phase 0 run and baseline (split off: part 3 would pass the line cap) |
| 4 | `2026-12-07-v268-test-consolidation_4-retire-and-contracts.md` | V268-14..V268-16 | RETIRED-DEAD sweep, witness protocol, `tests/_contracts/` package |
| 5 | `2026-12-07-v268-test-consolidation_5-backtesting-planning.md` | V268-17..V268-20 | Phase 2 batches for the backtesting group, one task per bucket; its header's batch decisions bind part 5b too |
| 5b | `2026-12-07-v268-test-consolidation_5b-planning.md` | V268-21..V268-24 | Phase 2 batches for the planning group, one task per bucket (split off: part 5 would pass the line cap) |
| 6 | `2026-12-07-v268-test-consolidation_6-scanning-admin.md` | V268-25..V268-28 | Phase 2 batches for the scanning group, one task per bucket; its header's imported-name and helper-module rules bind part 6b too |
| 6b | `2026-12-07-v268-test-consolidation_6b-admin.md` | V268-29..V268-32 | Phase 2 batches for the admin group, one task per bucket (split off: part 6 would pass the line cap) |
| 7 | `2026-12-07-v268-test-consolidation_7-analytics-and-rest.md` | V268-33..V268-36b | Phase 2 batches for analytics (two tasks), scripts and discord; each all-bucket row split into `<id>` (PARAM + CONTRACT) and `<id>b` (DUP/SUBSUMED + fixtures); its header's rules bind parts 7b and 7c |
| 7b | `2026-12-07-v268-test-consolidation_7b-market-storage-strategy.md` | V268-37..V268-39b | Phase 2 batches for the market, storage and strategy groups (split off: part 7 would pass the line cap) |
| 7c | `2026-12-07-v268-test-consolidation_7c-small-suites.md` | V268-40, V268-40b | Phase 2 batches for the small suites (split off: part 7b would pass the line cap) |
| 8 | `2026-12-07-v268-test-consolidation_8-frontend-tool.md` | V268-41..V268-43 (with V268-42b) | Node audit mirror (PARAM, CONTRACT, RETIRED-DEAD), CLI (V268-42b, split from V268-42 at the 20 KB cap), coverage gate |
| 9 | `2026-12-07-v268-test-consolidation_9-frontend-batches.md` | V268-44..V268-48 | frontend RETIRED-DEAD, PARAM per area, CONTRACT helpers |
| 10 | `2026-12-07-v268-test-consolidation_10-docs-done.md` | V268-49, V268-50, V268-50b | testing-cost.md section + AGENTS.md mirror, done-when checks in the worktree (V268-50), CI green and before/after results on `main` after the merge (V268-50b, split at the 20 KB cap) |

## Spec coverage

| Spec item | Tasks |
|---|---|
| §1 `collect` (pytest-cov dep, per-worker data, checkpoint, test-runner per suite, perf deselect, versions) | V268-1, V268-6, V268-13 |
| §1 `analyse` (footprint, shape hash, outcomes, inputs, imports) | V268-2, V268-5 |
| §1 `report`, five-plus-one buckets, ranked | V268-7, V268-8, V268-9 |
| §1 protected tests (allowlist in code, seed, `invariant` marker, inventory) | V268-1, V268-3, V268-4 |
| §1 `gate` (prior lines/arcs, union of suites, pinned seed, CI env, skip rise) | V268-10, V268-11 |
| §1 `mutate` (footprint mutants, fixed operators, ≥3, counting rule, overlay) | V268-12, V268-12b |
| §1 keep list | V268-1, every batch task |
| §1 frontend mirror (PARAM, CONTRACT, RETIRED-DEAD; whole-run coverage gate) | V268-41, V268-42, V268-42b, V268-43 |
| §2 PARAM / CONTRACT / DUP / SUBSUMED / fixtures, provenance | V268-16..V268-40, V268-45..V268-48 |
| §2 RETIRED-DEAD | V268-14, V268-44 |
| §2 RETIRED-WITNESS witness protocol | V268-15 |
| §3 safety gate, five steps, revert + keep on failure | every batch task (V268-14..V268-40, V268-44..V268-48) |
| §4 Phase 0 baseline into `## Results` | V268-13 |
| §4 Phase 2 order from the report | Parallelisation, V268-13 |
| §4 Phase 4 docs + `AGENTS.md` | V268-49 |
| Done when | V268-50, V268-50b |

## Handoff

Decisions fixed before the parts are written (partner, 2026-12-07, and
controller). Part writers build on them; none is reopened in a task.

1. **Consolidation before CI speed; backend first, then frontend** (partner).
   Phase 3 starts once Phase 2 is merged.
2. **Phase 2 is a per-suite-group template, reordered by the report**
   (partner). Ledger order is a naming order only. Each Phase 2 task carries
   the full batch procedure (no "same as" references): read the group's
   candidates from `.test-audit/report.md`, apply the merge rule, run the
   five-step gate per batch, commit per batch, revert + `[keep]` on failure.
   Large groups (backtesting, planning, scanning, admin) get one task per
   bucket; analytics two; the rest one task per group covering all buckets in
   order PARAM → CONTRACT → DUP/SUBSUMED → fixtures. A group whose report
   section is empty for a bucket notes "no candidates" in
   `.superpowers/sdd/progress.md` and moves on; no empty commit.
3. **Witness protocol** (partner): measured answer recorded first, the partner
   approves each RETIRED-WITNESS batch through one `AskUserQuestion` with the
   list in the question. Never batch-approve ahead.
4. **Protected tests are never candidates** (partner). The allowlist lives in
   code (`protect.PROTECTED_PREFIXES`) and in the marker; `[protected]` seeds
   the rest. V268-4 decides membership by reading each candidate test
   (brief § 6 lists the grep starting points); when unsure, protect.
5. **No full suite** anywhere. Collection and gate runs go suite by suite
   through the `test-runner` agent; DB suites after `/replicate-prod-db`.
6. **`requirements.txt`, not `requirements-dev`** (brief correction): the dev
   block (lines 101–113) gets `pytest-cov`.
7. **Timing test path** is `tests/analytics/test_analytics_perf.py`
   (`testing-cost.md` names an older path; V268-49 corrects it).

Interpretations the part writers apply (controller, not partner; flagged for `/panel`):

- **Vanished tests are found statically.** `collect` writes
  `<suite>.tests.json` from `shapes.records_for_suite` (AST node ids), because
  a test that touches no measured file has no coverage context. The gate's
  "deleted or merged tests" are the ids in the before list missing from the
  after list.
- **Footprints are per test function**: parametrize cases are merged into one
  footprint (`context_nodeid` strips `[...]`), matching the unit
  `suites.count_tests` counts.
- **Baseline is kept apart.** `collect` copies the first coverage and test
  list of each suite into `.test-audit/baseline/` and never overwrites them;
  `gate --promote` replaces only the working `<suite>.coverage`. V268-50
  compares `baseline/` against a fresh collection with `coverage-diff`.
- **Mutation overlay**: `python -P` (Python 3.11: no cwd on `sys.path`) with
  `PYTHONPATH=<overlay><pathsep><repo>`; `tests/__init__.py` exists, so
  pytest's prepend import mode finds the repo root already on `sys.path` and
  does not put it ahead of the overlay. Only `swingbot/`, `bot.py` and
  `admin_ui.py` lines are mutated (tests import `scripts/` through absolute
  `sys.path` inserts the overlay cannot intercept); a pair whose footprint has
  no such line is "unprovable" and goes to `[keep]`.
- **RETIRED-DEAD tests are skip-guarded today** (a test importing a missing
  symbol would fail collection, and the suites are green): their removal
  lowers the skip count, which the gate allows.
- **RETIRED-WITNESS matching**: a `vN` token in the test file stem or test
  name matching a no-lift plan number or a closed pre-registration table row,
  or the no-lift plan's slug (after `vN-`, `-` → `_`) contained in the file stem.
- **Protected inventory is committed** as
  `docs/superpowers/results/2026-12-07-v268-protected-inventory.json` (`.test-audit/`
  is gitignored), so the done-when check survives the worktree.
- **Frontend contract helpers go to `frontend/src/testing/`** as the spec
  says, although existing shared test helpers live in
  `frontend/src/app/testing/`; V268-48 confirms `tsconfig.spec.json` compiles
  the new folder and, if it does not, uses `frontend/src/app/testing/`
  instead and records why in the commit message.
- **One keep file for both stacks**: the Node lib parses the TOML subset
  (`[table]` headers, `"key" = "value"` lines, `#` comments) itself; no npm
  TOML dependency.
- **`tests/_contracts/` routing**: a change under it must make
  `testrun.py changed` widen (its importers are not mapped); V268-16 adds the
  prefix to `ESCALATE_PREFIXES` unless `select_tests` already resolves it, and
  pins the behaviour in `tests/dev/test_select_tests.py`.
