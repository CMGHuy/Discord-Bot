# v268 — Test consolidation: audit, merge, retire

**Version:** ui 1.55.0 · bot 2.20.6
**Bump:** none
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** senior-engineer, quant-engineer

## Why

The suite has grown to ~16.6k backend pytest tests in 1,555 files (665 of them
already use `parametrize`) and 352 frontend Vitest spec files. Many were added
plan by plan, so the same behaviour is often pinned twice, tests differ only in
literals, the same contract is re-tested per class (stores, edge modules,
embeds), and some tests witness code or experiments that no longer exist.
That costs maintenance on every change and CI minutes on every push.

This spec is the first of two (partner, 2026-12-07): **consolidate first,
then speed up the pipeline** (Spec 2, see "What follows"), measured on the
smaller suite. Consolidation is behaviour-neutral for production code: no file
under `swingbot/`, `bot.py`, `admin_ui.py` or `frontend/src/app/` changes.

Baseline measured 2026-12-07 (green run 47646073123): CI wall-clock ~7 min;
critical path `frontend-test` 333 s (`npm ci` 73 s, `ng test` 203 s, lint 19 s,
build 27 s); 31 backend suite jobs, slowest 103 s, each with ~25–30 s fixed
overhead before tests start.

## Scope

- Backend `tests/**` (all suites in `tests/suites.toml`) first, then frontend
  `frontend/**/*.spec.ts`.
- In: deleting duplicates, merging same-shape tests, shared contract helpers,
  conftest factories, retiring outdated tests (dead code **and** no-lift /
  closed-experiment witnesses, partner choice).
- Out: changing production code (dead production code found by the audit is
  listed in the report for a separate cleanup), CI workflow changes (Spec 2),
  raising `max_tests`.

## Design

### 1. Audit tool (read-only)

`scripts/dev/test_audit.py`, tests in `tests/dev/`. It never edits a test.

- **`collect <suite>|--all`** — runs the suite under
  `pytest -n 4 --cov=swingbot --cov=scripts --cov-branch --cov-context=test`,
  stores `.test-audit/<suite>.coverage` (gitignored). Each finished suite is
  persisted; a restart skips suites already collected (long-run checkpoint rule).
- **`analyse`** — per test builds:
  - *footprint*: set of covered `(file, line)` and branch arcs;
  - *shape hash*: normalised AST of the test body with literals, names of
    local variables and string contents replaced by placeholders;
  - *imports*: symbols the test module imports from the repo.
- **`report`** — writes `.test-audit/report.md`, ranked by removable tests,
  one table per suite, five buckets:

| Bucket | Rule | Action class |
|---|---|---|
| `DUP` | identical footprint and overlapping asserted outcomes | merge/delete |
| `SUBSUMED` | footprint strictly inside another test's, which asserts the same outcome | review, never auto |
| `PARAM` | same shape hash across ≥2 tests | one `parametrize` |
| `CONTRACT` | same test names/shapes repeated across ≥3 classes or modules | one shared contract helper |
| `RETIRED` | imports a symbol that no longer exists, or its file/test name carries a version stamp or feature matching a plan under `docs/superpowers/plans/no-lift/` or a closed pre-registration | delete |

- **`gate <suite> --before <coverage file>`** — re-runs the suite and compares
  line+branch coverage per source module reached; any drop fails.
- **`mutate <test> --target <module>`** — copies the module to a temp tree,
  flips one assertion-relevant line (comparison inverted, return value
  changed), runs the surviving test there, passes only if it fails. Never
  touches the working tree.
- Candidates listed in `tests/.audit-keep.toml` (with a one-line reason each)
  are excluded from every later report.
- Frontend mirror: `frontend/scripts/test-audit.mjs` reads Vitest per-spec v8
  coverage and the TypeScript AST and emits the same buckets into the same
  report; `gate`/`mutate` equivalents use `vitest --coverage`.

### 2. Merge rules per bucket

- **PARAM** → one function with `@pytest.mark.parametrize(..., ids=[...])`
  (readable ids, so a failure still names its case); frontend `it.each` /
  `describe.each`.
- **CONTRACT** → `tests/_contracts/<feature>_contract.py` (a parametrised test
  class over the implementations); frontend
  `frontend/src/testing/<feature>.contract.ts` (`describeXContract(...)`).
  Per-class files keep only what is specific to that class.
- **DUP** → delete the weaker copy (fewer distinct assertions; on a tie, the
  one in the less natural home), after moving any assertion it alone had into
  the survivor.
- **SUBSUMED** → delete the narrow test only if the broad one asserts the same
  outcome; otherwise keep it (it gives the more precise failure).
- **RETIRED** → delete, including no-lift and closed-experiment witnesses. If
  the target production code is also dead, note it in the report; do not
  delete it here. Never touched: the closed-table ledger guard, the suite /
  Codex-mirror / header guards under `tests/hooks/` and `tests/dev/`.
- **Fixtures** → setup repeated in ≥3 files moves to a factory or builder in
  the narrowest shared `conftest.py`.

### 3. Safety gate (every batch = one commit)

1. **Coverage**: `test_audit.py gate` — line+branch coverage of every source
   module the batch's tests reach is ≥ the pre-batch value.
2. **Named behaviour**: the commit message lists every deleted or merged test
   as `old_test -> surviving_test[id]`, or `-> retired: <no-lift plan | dead
   symbol>`.
3. **Mutation spot-check**: each `DUP`/`SUBSUMED` deletion passes
   `test_audit.py mutate` against its survivor.
4. **Green**: the suite is `0 failed`, `0 xfailed`, run alone
   (`testrun.py suite <name>`); the test count falls (a rise is explained in
   the commit — a `parametrize` split counts one per case).

A failing step reverts the batch to its last green state and adds the
candidate to `tests/.audit-keep.toml`.

### 4. Rollout

- **Phase 0** — audit tool + its tests; first full `collect` + `analyse`;
  baseline totals (tests, files, per-bucket counts) into `## Results`.
- **Phase 1** — `RETIRED` sweep across all suites (cheapest; shrinks every
  later report).
- **Phase 2** — backend suites in descending candidate count from the report
  (not guessed). Per suite: PARAM → CONTRACT → DUP/SUBSUMED → fixtures. A
  large suite (backtesting, planning, scanning, admin) gets one task per
  bucket. `tests/suites.toml` is edited in the same commit when files vanish
  or move (`tests/dev/test_suites.py` guards it); a suite under its globs
  needs no edit.
- **Phase 3** — frontend: the Node audit mirror, then the same bucket order
  over the spec files.
- **Phase 4** — docs: `docs/claude/testing-cost.md` § "Writing tests that don't
  duplicate" (contract helpers, factories, parametrize-first, the keep list),
  condensed into `AGENTS.md` in the same commit (Codex mirror rule).

Standing rules: new helpers under complexity 15; small scoped commits; no
local full-suite run (CI runs it); a failing test is fixed and re-run alone;
implementation in a worktree; DB suites run after `/replicate-prod-db` in the
shared `swing-db` container.

## Done when

- A fresh `report` shows `DUP`, `PARAM` and `RETIRED` empty, every remaining
  entry being on the keep list with a reason.
- No source module's line+branch coverage dropped versus the Phase 0 baseline.
- CI green.
- `## Results` records before/after: backend tests and files, frontend specs,
  per-suite CI job seconds, frontend `ng test` seconds.

## What follows — Spec 2 (CI speed), to brainstorm after re-measuring

Ideas parked from the 2026-12-07 brainstorm, ordered by expected wall-clock
cut on the measured critical path:

1. Shard `ng test` across 3–4 runners (critical path 333 s → ~120 s).
2. Cache `node_modules` keyed on `package-lock.json` (`npm ci` 73 s → ~10 s).
3. Run frontend lint and production build as parallel jobs, not serial steps.
4. Replace the 31 small backend jobs with fewer time-balanced shards
   (pytest-split on stored durations) to stop paying ~25–30 s fixed setup 31
   times.
5. Path-filtered jobs: a push touching no path a job covers skips it
   (docs-only push runs nothing but the guards).
6. uv venv cache, not only the download cache.
7. Close the DB-test gap (CI has no `TEST_DATABASE_URL`, so DB tests skip).

## Panel review

_Pending — `/panel senior-engineer,quant-engineer` runs after this commit._

## Results

_Filled by Phase 0 and the close-out._
