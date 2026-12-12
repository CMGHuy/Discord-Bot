# v268 — Test consolidation: audit, merge, retire

**Version:** ui 1.55.0 · bot 2.20.6
**Bump:** none
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** senior-engineer, quant-engineer

## Why

The suite has grown to ~16.6k backend pytest tests in 1,555 files (665 of them
already use `parametrize`) and 355 frontend Vitest spec files. Many were added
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

- **`collect <suite>`** — runs one suite under
  `pytest -n 4 --cov=swingbot --cov=scripts --cov-branch --cov-context=test`
  with `pytest-cov` added to the dev block of `requirements.txt` (new dependency; `testrun.py suite` has no `--cov` passthrough, so the tool invokes pytest itself). Each xdist
  worker writes its own data file (`COVERAGE_FILE` per worker), combined into
  `.test-audit/<suite>.coverage` (gitignored). Each finished suite is persisted;
  a restart skips suites already collected (long-run checkpoint rule). It is
  dispatched to `test-runner` one suite at a time — never as one local
  full-suite run — after `/replicate-prod-db` for the DB suites. Load-sensitive
  timing tests (`tests/analytics/test_analytics_perf.py`; `testing-cost.md` names an older path) are deselected under
  collection. The pytest, coverage, pytest-cov and xdist versions and the exact
  command go into `## Results` with the baseline.
- **`analyse`** — per test builds:
  - *footprint*: set of covered `(file, line)` and branch arcs, with the
    `|setup`/`|run`/`|teardown` context suffixes merged into one test;
  - *shape hash*: normalised AST of the test body. Literals, local variable
    names and string contents become placeholders; **called function names,
    attribute names, fixture names and imported helpers are kept**, so tests
    of different functions never hash alike;
  - *asserted outcomes*: per `assert`/`pytest.raises`/`approx`, the asserted
    expression and the compared value (extracted from the AST);
  - *inputs*: the fixtures and arguments the test requests;
  - *imports*: symbols the test module imports from the repo.
- **`report`** — writes `.test-audit/report.md`, ranked by removable tests,
  one table per suite, five buckets:

| Bucket | Rule | Action class |
|---|---|---|
| `DUP` | identical footprint, **identical inputs** and equal asserted-outcome sets (AST) | review per pair, never auto |
| `SUBSUMED` | footprint strictly inside another test's, same inputs, and the other asserts every outcome this one does | review per pair, never auto |
| `PARAM` | same shape hash across ≥2 tests | one `parametrize`, the differing literals carried as case data |
| `CONTRACT` | same test names/shapes repeated across ≥3 classes or modules | one shared contract helper |
| `RETIRED-DEAD` | imports a repo symbol that no longer exists | delete |
| `RETIRED-WITNESS` | its file/test name carries a version stamp or feature matching a plan under `docs/superpowers/plans/no-lift/` or a closed pre-registration | delete only through the witness protocol (§2) |

**Protected tests (never a candidate in any bucket).** Before the first
`analyse`, `tests/.audit-keep.toml` is seeded, and the tool also applies a
path and marker allowlist in code (not prose):

- all of `tests/hooks/` and `tests/dev/` (suite, Codex-mirror, header, plan
  stamp, WIP guards) and the closed-table ledger guard;
- lookahead / truncation witnesses (tests asserting a value at bar k is
  unchanged when later bars are removed) — coverage cannot see what they
  guard;
- live/replay/backtest parity tests (scan-replay gate, entry-signal single
  source, `test_override_fidelity_*`);
- tests pinning which OHLCV cache a path reads (`backtest_cache` vs
  `data_store`) and training-data-store point-in-time / reproducibility tests;
- seed tests (`WEEK_BOOTSTRAP_SEED` and kin);
- tests pinning a measured answer (an empty table that is a result,
  `known-traps.md` § measured-empty tables).

A new marker `@pytest.mark.invariant` lets Phase 0 tag them in place; the tool
skips any test carrying it. The inventory (seed list + marker count) goes into
`## Results`.

- **`gate <suite> --before <coverage file>`** — re-runs the suite with a
  pinned seed (`PYTHONHASHSEED=0`; pytest-randomly is not installed) and compares line+branch
  coverage, **per source module, restricted to the lines/arcs the batch's
  deleted or merged tests covered before**. Any of those lines/arcs no longer
  covered by the suite fails. Modules reached only by other suites are
  compared on the union of the stored per-suite baselines. The gate runs in
  the CI-equivalent environment as well (no `TEST_DATABASE_URL`), so a DB test
  merged into a path that skips in CI is caught; it also fails when the
  batch's skipped count rises.
- **`mutate <deleted> <survivor>`** — chooses mutants only from lines in the
  deleted test's footprint, from a fixed operator set (comparison inverted,
  boolean negated, return value replaced by `None`/0, constant ±1), at least
  3 mutants per deletion. A mutant counts only if the **deleted** test fails
  on it (otherwise it proves nothing); the check passes when the survivor
  fails every counting mutant. A pair with no counting mutant is reported
  "unprovable" and goes to the keep list. Mutants live in a temp copy of the
  package, placed first on `PYTHONPATH` with the working directory kept at
  the repo root so repo-relative paths still resolve; the working tree is
  never touched.
- Candidates listed in `tests/.audit-keep.toml` (with a one-line reason each)
  are excluded from every later report.
- Frontend mirror: `frontend/scripts/test-audit.mjs` reads the TypeScript AST
  only and emits `PARAM`, `CONTRACT` and `RETIRED-DEAD` for
  `frontend/**/*.spec.ts`. Vitest v8 coverage is per run, so per-test
  footprints would need 355 separate `ng test` starts under the 60 s start
  timeout (`testing-cost.md` § Frontend: ng test times out); `DUP`/`SUBSUMED`
  are therefore **out of scope for the frontend**. Its gate is a whole-run
  `vitest --coverage` diff per batch on the touched source files.

### 2. Merge rules per bucket

- **PARAM** → one function with `@pytest.mark.parametrize(..., ids=[...])`
  (readable ids, so a failure still names its case); frontend `it.each` /
  `describe.each`.
- **CONTRACT** → `tests/_contracts/<feature>_contract.py` (a parametrised test
  class over the implementations; the file is a helper, not `test_*.py`, so
  it belongs to no suite and is imported by the per-feature test files that
  run it); frontend `frontend/src/testing/<feature>.contract.ts`
  (`describeXContract(...)`). Test ids always include the implementation
  name. Where a registry exists (edge modules, strategies, stores), the
  implementation list is **derived from the registry**, plus a test that fails
  when a registry entry is missing from it, so a dropped implementation cannot
  silently lose its guard. Per-class files keep only what is specific to that
  class.
- **Every merge keeps provenance**: a docstring or `ids=` text on the
  survivor carries the bug, plan id or reason the merged tests named.
- **DUP** → delete the weaker copy (fewer distinct assertions; on a tie, the
  one in the less natural home), after moving any assertion it alone had into
  the survivor.
- **SUBSUMED** → delete the narrow test only if the broad one asserts the same
  outcome; otherwise keep it (it gives the more precise failure).
- **RETIRED-DEAD** → delete. If the target production code is also dead,
  note it in the report; do not delete it here.
- **RETIRED-WITNESS** → the witness protocol (partner chose to retire no-lift
  witnesses; the quant-engineer panel requires that no measured answer is
  lost and no closed pre-registration can be silently re-opened):
  1. classify the witness: *dead-code* (its target code is gone or off and
     unreachable) or *measured-answer* (it pins a result, an empty table, a
     refusal to re-enter a screen, or live code no other test reaches);
  2. a measured-answer witness is deleted only after its result is recorded
     in `docs/superpowers/results/preregistration-ledger.jsonl` or the plan's
     results doc, quoting the witness's asserted values; if it guards live
     code no other test reaches, it moves to the feature file instead of
     being deleted;
  3. each RETIRED-WITNESS batch is listed to the partner (one
     `AskUserQuestion`, the list in the question) and deleted only on
     approval. These batches are exempt from gate step 1 only for lines of
     code that is itself dead.
- **Fixtures** → setup repeated in ≥3 files moves to a factory or builder in
  the narrowest shared `conftest.py`.

### 3. Safety gate (every batch = one commit)

1. **Coverage**: `test_audit.py gate` — every line/arc the batch's deleted or
   merged tests covered is still covered (§1), and the skipped count did not
   rise. Coverage cannot see what protected (invariant) tests guard, which is
   why they are never candidates.
2. **Named behaviour**: the commit message lists every deleted or merged test
   as `old_test -> surviving_test[id]`, or `-> retired: <no-lift plan | dead
   symbol>`.
3. **Mutation spot-check**: each `DUP`/`SUBSUMED` deletion passes
   `test_audit.py mutate` against its survivor.
4. **Green**: the suite is `0 failed`, `0 xfailed`, run alone
   (`testrun.py suite <name>`); the **test-function count** (the unit
   `tests/dev/test_suites.py` counts for `max_tests`) falls or stays equal; the
   collected-case count may stay equal for a PARAM merge.
5. **References**: before a test file is deleted or moved, `git grep` its path
   and module name across `scripts/dev/` (the `testrun.py changed` selection
   maps, checked by `tests/dev/test_select_tests.py`), `DATA_READERS`, docs and
   skills; fix every hit in the same commit. After deletions,
   `complexity_gate.py --update` drops stale baseline entries (it only shrinks).

A failing step reverts the batch to its last green state and adds the
candidate to `tests/.audit-keep.toml`.

### 4. Rollout

- **Phase 0** — audit tool + its tests; the protected-test seed list and
  `@pytest.mark.invariant` tagging; `collect` suite by suite + `analyse`;
  baseline totals (tests, files, per-bucket counts, protected inventory,
  tool versions and command) into `## Results`.
- **Phase 1** — `RETIRED-DEAD` sweep across all suites (cheapest; shrinks
  every later report), then `RETIRED-WITNESS` batches through the witness
  protocol.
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

- A fresh `report` shows `DUP`, `PARAM`, `RETIRED-DEAD` and
  `RETIRED-WITNESS` empty, every remaining entry being on the keep list with a
  reason.
- Every protected test from the Phase 0 inventory still exists (by node id or
  its recorded rename), so an "empty" report cannot mean "deleted".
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

Run 2026-12-07 on 403262e13 (serial, Sonnet reviewers).

- quant-engineer: BLOCKING — RETIRED deletes witnesses that pin measured answers / closed pre-registrations -- applied: split into RETIRED-DEAD and RETIRED-WITNESS with the witness protocol (record result first, partner approval per batch).
- quant-engineer: BLOCKING — coverage gate cannot see lookahead witnesses; mutation check covers DUP/SUBSUMED only -- applied: protected-test class, never a candidate in any bucket.
- quant-engineer: BLOCKING — no protected class for invariant guards (lookahead, parity, cache choice, training-data PIT, seeds) -- applied: seeded keep list + path/marker allowlist in code + `@pytest.mark.invariant`.
- quant-engineer: DUP ignores input provenance -- applied: DUP/SUBSUMED require identical inputs.
- quant-engineer: CONTRACT lists can silently drop a module -- applied: lists derived from the registry with a completeness test.
- quant-engineer: DB test merged into a CI-skipped path -- applied: gate also runs CI-equivalent env and fails on a rising skip count.
- quant-engineer: record tool versions and command -- applied (§1 collect).
- quant-engineer: "empty report" could mean deleted guards -- applied: done-when checks the protected inventory.
- senior-engineer: coverage gate contradicts RETIRED sweep -- applied: witness protocol; gate exemption only for dead code's lines.
- senior-engineer: "test count falls" impossible for PARAM -- applied: function count, not case count.
- senior-engineer: collection underspecified (pytest-cov dep, xdist data files, contexts, timing tests, no local full run, DB replica) -- applied (§1 collect).
- senior-engineer: gate comparison vague / cross-suite / flaky branches -- applied: compare the deleted tests' prior lines/arcs, union of per-suite baselines, pinned seed.
- senior-engineer: DUP not computable from coverage -- applied: asserted-outcome extraction from the AST; DUP never auto.
- senior-engineer: shape hash too lossy -- applied: keep call/attribute/fixture/helper names; literals carried as case data.
- senior-engineer: mutation check undefined -- applied: footprint-chosen fixed operators, ≥3 mutants, deleted test must fail too, unprovable → keep, PYTHONPATH overlay at repo root.
- senior-engineer: frontend can't get per-test coverage -- applied: frontend limited to PARAM/CONTRACT/RETIRED-DEAD.
- senior-engineer: contract helper collection/ids/provenance -- applied: helper files outside suites, ids name the implementation, provenance kept.
- senior-engineer: other references to deleted test files -- applied: gate step 5.
- senior-engineer: guard never-touch list in prose only -- applied: path allowlist in code.

## Results

### Phase 0 baseline (2026-12-08, worktree HEAD 74a00abaa)

Collected suite by suite with `scripts/dev/test_audit.py collect` (command and versions below), skip counts
locally and in the CI-equivalent env (`TEST_DATABASE_URL` unreachable), analysed with
`test_audit.py analyse`. The per-suite coverage baseline lives in the worktree's `.test-audit/baseline/`
(gitignored, written once, never re-taken); V268-50 compares against it with `coverage-diff`.
Run against the local `swing-db` as it stood, without a replica top-up (partner, 2026-12-08).

#### Totals

| measure | value |
|---|---|
| suites | 30 |
| backend test functions | 17042 |
| backend test files | 1485 |
| frontend spec files | 384 |
| protected tests (inventory) | 1954 |
| `invariant` marker uses | 893 |

#### Tools and command

| tool | version |
|---|---|
| python | `3.11.9` |
| pytest | `9.1.1` |
| pytest-cov | `7.1.0` |
| coverage | `7.18.0` |
| pytest-xdist | `3.8.0` |
| command | `PYTHONHASHSEED=0 COVERAGE_FILE=.test-audit/<suite>.coverage python -m pytest -o addopts= -p no:cacheprovider -q --tb=short -n 4 --dist worksteal --junitxml=.test-audit\<suite>.junit.xml --cov=swingbot --cov=scripts --cov-branch --cov-context=test --cov-report= --deselect tests/analytics/test_analytics_perf.py <suite paths>` |

#### Per suite

| suite | functions | files | passed | skipped local | skipped ci | collect s | removable |
|---|---|---|---|---|---|---|---|
| charts | 112 | 14 | 172 | 0 | 3 | 38.8 | 5 |
| market-data | 722 | 56 | 940 | 0 | 30 | 50.2 | 30 |
| market-signals | 1039 | 95 | 1966 | 0 | 20 | 96.9 | 62 |
| scanning | 1161 | 117 | 1616 | 1 | 322 | 125.2 | 50 |
| scanning-intraday | 125 | 10 | 290 | 0 | 19 | 64.8 | 1 |
| analysis-cache | 72 | 6 | 113 | 1 | 7 | 58.4 | 0 |
| planning | 995 | 96 | 1766 | 0 | 87 | 67.8 | 86 |
| planning-plans | 363 | 44 | 496 | 0 | 291 | 65.3 | 19 |
| backtesting-arms | 1077 | 89 | 1371 | 0 | 0 | 300.8 | 27 |
| backtesting-scenarios | 102 | 14 | 149 | 0 | 0 | 274.2 | 2 |
| backtesting-a-k | 651 | 57 | 783 | 0 | 8 | 204.4 | 38 |
| backtesting-l-z | 322 | 45 | 397 | 0 | 4 | 167.9 | 46 |
| edge | 325 | 25 | 404 | 0 | 15 | 81.0 | 13 |
| analytics | 1191 | 76 | 1643 | 0 | 28 | 134.4 | 19 |
| excursion | 39 | 3 | 48 | 0 | 8 | 26.1 | 0 |
| storage | 912 | 117 | 1194 | 0 | 600 | 103.8 | 58 |
| admin | 922 | 42 | 1112 | 0 | 957 | 262.7 | 138 |
| admin-core | 802 | 71 | 1446 | 0 | 384 | 170.2 | 55 |
| admin-perf | 271 | 26 | 580 | 8 | 451 | 151.2 | 11 |
| live-api | 54 | 5 | 83 | 0 | 39 | 33.8 | 3 |
| discord | 993 | 96 | 2163 | 0 | 203 | 110.4 | 29 |
| infra | 284 | 38 | 335 | 1 | 17 | 63.3 | 16 |
| tooling | 1058 | 96 | 1367 | 2 | 71 | 248.4 | 49 |
| dev-setup | 1070 | 76 | 2000 | 8 | 8 | 180.2 | 0 |
| backtest-scripts | 946 | 57 | 1039 | 1 | 1 | 313.2 | 81 |
| config | 129 | 20 | 318 | 0 | 0 | 25.2 | 53 |
| history-store | 421 | 24 | 524 | 0 | 0 | 46.1 | 2 |
| scout | 514 | 31 | 877 | 0 | 0 | 43.9 | 15 |
| refresher | 104 | 13 | 148 | 0 | 43 | 67.4 | 0 |
| admin-snapshots | 266 | 26 | 446 | 1 | 193 | 70.3 | 11 |

#### Buckets

| bucket | candidates | removable |
|---|---|---|
| RETIRED-DEAD | 0 | 0 |
| RETIRED-WITNESS | 62 | 238 |
| PARAM | 236 | 297 |
| CONTRACT | 18 | 72 |
| DUP | 100 | 139 |
| SUBSUMED | 173 | 173 |

#### Phase 2 order

| # | suite | removable |
|---|---|---|
| 1 | admin | 138 |
| 2 | planning | 86 |
| 3 | backtest-scripts | 81 |
| 4 | market-signals | 62 |
| 5 | storage | 58 |
| 6 | admin-core | 55 |
| 7 | config | 53 |
| 8 | scanning | 50 |
| 9 | tooling | 49 |
| 10 | backtesting-l-z | 46 |
| 11 | backtesting-a-k | 38 |
| 12 | market-data | 30 |
| 13 | discord | 29 |
| 14 | backtesting-arms | 27 |
| 15 | analytics | 19 |
| 16 | planning-plans | 19 |
| 17 | infra | 16 |
| 18 | scout | 15 |
| 19 | edge | 13 |
| 20 | admin-perf | 11 |
| 21 | admin-snapshots | 11 |
| 22 | charts | 5 |
| 23 | live-api | 3 |
| 24 | backtesting-scenarios | 2 |
| 25 | history-store | 2 |
| 26 | scanning-intraday | 1 |
| 27 | analysis-cache | 0 |
| 28 | dev-setup | 0 |
| 29 | excursion | 0 |
| 30 | refresher | 0 |

Suites not baselined: `rollback` (2 failures already on `main`: `scripts/ops/rollback_plan.py` lists its
`INCOMPATIBLE_BOUNDARIES` by commit hashes from before the 2026-12-05 history rewrite, so they are not
ancestors of HEAD). No batch touches `tests/rollback/` while it is unbaselined.

The Phase 2 order above is the dispatch order for V268-17..V268-40; V268-15 refreshes it after Phase 1.

### Retired witnesses (Phase 1)

Asserted values of retired witnesses whose version has no results doc (v268 witness protocol).

#### v72

### `tests/backtest_scripts/test_gap_reclaim_cli.py::test_permutation_without_the_flag_is_the_unchanged_v72_null`

- Stamp: v72 -> closed pre-registration table
- Classified: delete, dead-code (one-shot measurement script of a closed pre-registration; no production caller)
- Asserted:
  - `assert _permutation(["--arms", str(path), "--n", "20"]) == 0`
  - `assert "repriced" not in out and out["changed"] == 0`

#### v127

### `tests/backtest_scripts/test_measure_structure_arm.py::test_defaults_point_at_the_v127_root_and_all_ten_horizons`

- Stamp: v127 -> closed pre-registration table
- Classified: delete, dead-code (one-shot measurement script of a closed pre-registration; no production caller)
- Asserted:
  - `assert msa.OUT_ROOT.parts[-2:] == ("data", "v127")`
  - `assert len(msa.LEGACY_HORIZONS) == 10`

### Phase 1b — RETIRED-WITNESS (2026-12-09, worktree HEAD 3114e267d)

| suite | retired (dead-code) | retired (measured-answer) | moved (live guard) | kept | answers recorded in |
|---|---|---|---|---|---|
| market-signals, scanning, planning, planning-plans | see `.superpowers/sdd/progress.md` V268-15 lines | | | | results docs named by each version's ledger row |
| backtesting-arms, -scenarios, -a-k, -l-z, analytics, storage | see progress.md | | | | results docs per ledger row |
| edge | 0 | 0 | 0 | 1 | v35 default-on witness kept |
| infra | 0 | 1 | 0 | 0 | v93 results doc |
| tooling | 0 | 1 | 0 | 0 | v113 results doc |
| config | 0 | 31 | 1 | 0 | v139, v191, v212 results docs |
| backtest-scripts | 55 | 0 | 0 | 12 | v113 partA, v103 validation, v88, v93 results docs; spec Phase 1 section for v72, v127 |

**Dead production code found (separate cleanup, not deleted here):** the one-shot measurement drivers of closed pre-registrations `scripts/backtest/measure_fib_v103.py`, `measure_v113.py`, and the branches `measure_fib_anchor_diagnostic.py:95,304-306,548`, `measure_fib_limit.py:266-273`, `measure_armed_entries.py:206`, `measure_v104.py:66` (exempted in the gate; no production caller). `measure_v104.py` itself stays live: its v104 holdout shot is still OPEN.

#### Phase 2 order (after Phase 1)

| # | suite | removable |
|---|---|---|
| 1 | admin | 138 |
| 2 | planning | 59 |
| 3 | admin-core | 55 |
| 4 | tooling | 48 |
| 5 | market-signals | 42 |
| 6 | scanning | 37 |
| 7 | storage | 34 |
| 8 | market-data | 30 |
| 9 | discord | 29 |
| 10 | backtesting-a-k | 28 |
| 11 | backtesting-arms | 22 |
| 12 | config | 19 |
| 13 | analytics | 15 |
| 14 | infra | 15 |
| 15 | scout | 15 |
| 16 | backtest-scripts | 14 |
| 17 | backtesting-l-z | 13 |
| 18 | edge | 12 |
| 19 | admin-perf | 11 |
| 20 | admin-snapshots | 11 |
| 21 | planning-plans | 11 |
| 22 | rollback | 6 |
| 23 | charts | 5 |
| 24 | live-api | 3 |
| 25 | history-store | 2 |
| 26 | scanning-intraday | 1 |

Suites with 0 removable (analysis-cache, backtesting-scenarios, dev-setup, excursion, refresher) are skipped.
This table replaces the Phase 0 order as the dispatch order for V268-17..V268-40.

### Phase 2 — batches

| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |
|---|---|---|---|---|---|---|---|
| V268-29 | admin | PARAM | 3 | 922 → 893 | 24 groups / 29 functions | 0 | 6e03853a9..4cf08d3b3 |
| V268-29 | admin-core | PARAM | 4 | 802 → 775 | 23 groups / 27 functions | 5 (param: already parametrised with other argnames) | f3ff5e6f5..08206a03e |
| V268-29 | admin-perf | PARAM | 1 | 271 → 269 | 2 groups / 2 functions | 0 | b6588bba8 |
| V268-29 | admin-snapshots | PARAM | 1 | 266 → 260 | 3 groups / 6 functions | 0 | c65ccd0bd |
| V268-30 | admin | CONTRACT | 2 | 920 → 890 | 1 contract / 30 functions | 15 (contract: name coincidence or per-implementation setup) | c9b354587..571c2972c |
| V268-31 | admin | DUP | 1 | 890 → 882 | 8 | 0 | 81260b176 |
| V268-31 | admin | SUBSUMED | 0 | 882 → 882 | 0 | 11 (subsumed: different request or weaker survivor) | 530dc4670 |
| V268-31 | admin-core | DUP | 1 | 788 → 787 | 1 | 4 (different property or input; mutate unprovable) | 530dc4670 |
| V268-31 | admin-core | SUBSUMED | 1 | 787 → 785 | 2 | 8 (different request or scenario) | 530dc4670 |
| V268-31 | admin-perf | DUP | 1 | 280 → 279 | 1 | 1 (different input) | 78af8f6b9 |
| V268-31 | admin-perf | SUBSUMED | 0 | 279 → 279 | 0 | 5 (different request or scenario) | 78af8f6b9 |
| V268-31 | admin-snapshots | DUP | 0 | 260 → 260 | 0 | 1 (mutate: unprovable) | 78af8f6b9 |
| V268-31 | admin-snapshots | SUBSUMED | 0 | 260 → 260 | 0 | 3 (different request or scenario) | 78af8f6b9 |
| V268-32 | admin (4 suites) | fixtures | 1 | unchanged | 3 groups moved | 3 not moved | f2a8f1e8c |
| V268-21 | planning | PARAM | 4 | 972 → 926 | 30 groups / 46 functions | 3 (param: 8 argnames; merged test unreadable x2, class setup differs x1) | 93ab1a62e..13bffdcda |
| V268-21 | planning-plans | PARAM | 1 | 355 → 353 | 2 groups / 2 functions | 0 | 8f16b702e |
| V268-23 | planning | DUP | 1 | 926 → 925 | 1 | 3 (different clause, route or case) | 061c2babc |
| V268-23 | planning | SUBSUMED | 0 | 925 → 925 | 0 | 3 (different direction, failure mode or case) | 061c2babc |
| V268-23 | planning-plans | DUP | 1 | 353 → 352 | 1 | 1 (different case) | 9bc39013f |
| V268-23 | planning-plans | SUBSUMED | 0 | 352 → 352 | 0 | 7 (different route, input or flag state) | 061c2babc |
| V268-24 | planning (2 suites) | fixtures | 1 | unchanged | 1 groups moved | 4 not moved | cce2f9a12 |
| V268-35 | tooling | PARAM | 2 | 1091 → 1075 | 14 groups / 16 functions | 12 ids (param: members in different files with different src fixtures or SCRIPT, 10; already parametrised with other argnames, 2) | c9b0c0c1c..39ad591e5 |
| V268-35 | backtest-scripts | PARAM | 1 | 891 → 884 | 5 groups / 7 functions | 2 ids (param: members in two files with different _run helpers) | d5bec9fd1 |
| V268-35 | tooling | CONTRACT | 1 | 1075 → 1068 | 2 contracts / 7 functions | 3 (contract: members assert different strictness) | 52fa8a15e |
| V268-35b | tooling | DUP | 0 | 1068 → 1068 | 0 | 4 (dup: distinct input or case) | 6824f013f |
| V268-35b | tooling | SUBSUMED | 0 | 1068 → 1068 | 0 | 4 (subsumed: different input or route) | 6824f013f |
| V268-35b | backtest-scripts | DUP | 0 | 884 → 884 | 0 | 3 (dup: distinct input) | 6824f013f |
| V268-35b | backtest-scripts | SUBSUMED | 0 | 884 → 884 | 0 | 4 (subsumed: different input) | 6824f013f |
| V268-35b | tooling | fixtures | 1 | unchanged | 1 groups moved | 5 not moved | 51f86820c |
| V268-35b | backtest-scripts | fixtures | 0 | unchanged | 0 groups moved | 2 not moved | - |
| V268-37 | market-signals | PARAM | 1 | 1041 → 1033 | 8 groups / 8 functions | 9 ids (invariant-like: completed-bar cut and entry-bar self-exclusion and memo parity, 6; already parametrised with other argnames, 2; shape partner of an invariant-like member, 1) | ad85397e5 |
| V268-37 | market-data | PARAM | 1 | 817 → 803 | 8 groups / 14 functions | 0 | d77a6912e |
| V268-37 | charts | PARAM | 1 | 112 → 109 | 3 groups / 3 functions | 0 | 5825d1b46 |
| V268-37 | market-signals, market-data, charts | CONTRACT | 0 | unchanged | 0 | 0 (no candidates) | - |
| V268-37b | market-signals | DUP | 0 | unchanged | 0 | 8 ids (own frame or bar position each) | 8b82755a9 |
| V268-37b | market-signals | SUBSUMED | 0 | unchanged | 0 | 18 ids (own input each) | 8b82755a9 |
| V268-37b | market-data | DUP | 0 | unchanged | 0 | 2 ids (empty env value; label mutation) | 8b82755a9 |
| V268-37b | market-data | SUBSUMED | 1 | 803 → 802 | 1 | 12 ids (own input each) | 8b82755a9 |
| V268-37b | charts | DUP/SUBSUMED | 0 | unchanged | 0 | 0 (no candidates) | - |
| V268-37b | market-data | fixtures | 1 | unchanged | 2 groups moved | 1 not moved | 19ddac5a2 |
| V268-37b | charts | fixtures | 1 | unchanged | 1 group moved | 0 | 19ddac5a2 |
| V268-25 | scanning | PARAM | 3 | 1189 → 1165 | 22 groups / 24 functions | 2 ids (param: members in different files with different monkeypatched config key and local _Log helper, 1 group each) | 6917c682f..60d39e269 |
| V268-27 | scanning | DUP | 1 | 1165 → 1164 | 1 | 5 ids (different case or route each) | 797eae844 |
| V268-27 | scanning | SUBSUMED | 1 | unchanged | 0 | 5 ids (survivor covers a different case or a weaker form) | 797eae844 |
| V268-28 | scanning | fixtures | 0 | unchanged | 0 groups moved | 1 not moved | - |
| V268-38 | storage | PARAM | 1 | 945 → 939 | 6 groups / 6 functions | 23 ids (param: per-revision migration test) | a9fce787f |
| V268-38 | storage | CONTRACT | 0 | 939 → 939 | 0 contracts | 10 ids over 3 candidates (contract: per-table schema pins differ beyond the shared promise; per-revision migration test) | a9fce787f |
| V268-38 | history-store | PARAM | 1 | 421 → 420 | 1 group / 1 function | 0 | eaf2fc663 |
| V268-38 | history-store | CONTRACT | 0 | 420 → 420 | - | no candidates | - |
| V268-38b | storage | DUP | 0 | 939 → 939 | 0 | 4 ids over 3 candidates (different constraint, store set or case) | 3f8411947 |
| V268-38b | storage | SUBSUMED | 1 | 939 → 935 | 4 | 7 ids (different store, input or function; no-outcome survivor) | 3f8411947 |
| V268-38b | history-store | DUP/SUBSUMED | 0 | 420 → 420 | 0 | 1 id (no-exception pass path against a different outcome) | 3f8411947 |
| V268-38b | storage | fixtures | 1 | unchanged | 2 groups moved | 0 | cf4fc84ce |
| V268-38b | history-store | fixtures | 0 | unchanged | 0 | 0 (no candidates) | - |
| V268-36 | discord | PARAM | 1 | 1033 → 1021 | 10 groups / 21 functions | 8 ids (param: class setup differs, 4; identical bodies a V268-36b DUP, 2; 7 argnames, 2) | 7b2a19df0 |
| V268-36 | discord | CONTRACT | 0 | 1021 → 1021 | 0 | 0 (no candidates) | - |
| V268-36b | discord | DUP | 1 | 1021 → 1020 | 1 | 2 ids (source tripwires scanning different targets) | f7e70a6aa |
| V268-36b | discord | SUBSUMED | 1 | 1020 → 1020 | 0 | 4 ids (different input or different outcome than survivor) | f7e70a6aa |
| V268-36b | discord | fixtures | 1 | unchanged | 2 groups moved | 1 not moved | a6718d926 |
| V268-17 | backtesting-arms | PARAM | 1 | 1072 → 1063 | 5 groups / 9 functions | 6 ids (3 candidates: entry-fill kind argname, two idea modules, 5 argnames) | 385075a52..385075a52 |
| V268-17 | backtesting-a-k | PARAM | 1 | 643 → 634 | 7 groups / 9 functions | 0 | 0d21a6463..0d21a6463 |
| V268-17 | backtesting-l-z | PARAM | 1 | 300 → 291 | 6 groups / 9 functions | 2 ids (shadow-report tie bar pre-registration) | 375ace694..375ace694 |
| V268-19 | backtesting-arms | DUP | 0 | 1063 → 1063 | 0 | 4 (judged: different case or input than the survivor) | 138351178 |
| V268-19 | backtesting-arms | SUBSUMED | 0 | 1063 → 1063 | 0 | 6 (judged: different case or input than the survivor) | 138351178 |
| V268-19 | backtesting-a-k | DUP | 0 | 634 → 634 | 0 | 8 (judged: different case or input than the survivor) | 138351178 |
| V268-19 | backtesting-a-k | SUBSUMED | 0 | 634 → 634 | 0 | 10 (judged: different case or input than the survivor) | 138351178 |
| V268-19 | backtesting-l-z | SUBSUMED | 0 | 291 → 291 | 0 | 1 (judged: different case or input than the survivor) | 138351178 |
| V268-20 | backtesting (4 suites) | fixtures | 2 | unchanged | 2 groups moved | 4 not moved | 8834d5e24..aefc832fc |
| V268-33 | analytics | PARAM | 1 | 478 → 476 | 1 group / 3 functions | 0 | e28c40a3e |
| V268-33 | analytics | CONTRACT | 0 | unchanged | 0 | 0 (no candidates) | - |
| V268-34 | analytics | DUP | 0 | 476 → 476 | 0 | 1 (dup: different scenario, holiday-spanning window vs unknown expiry) | 4f5069877 |
| V268-34 | analytics | SUBSUMED | 0 | 476 → 476 | 0 | 1 (subsumed: different input, open status vs cohort origin) | 4f5069877 |
| V268-34 | analytics | fixtures | 0 | unchanged | 0 groups moved | 0 (no candidates) | - |
| V268-39 | scout | PARAM | 1 | 514 → 508 | 4 groups / 6 functions | 4 (param: already parametrised with other argnames) | 9c47b15ff |
| V268-39 | scout | CONTRACT | 0 | 508 → 508 | 0 | 0 (no candidates) | - |
| V268-39 | edge | PARAM | 1 | 325 → 320 | 5 groups / 5 functions | 6 (param: long/short branch; keep sides visible) | bd691c20b |
| V268-39 | edge | CONTRACT | 0 | 320 → 320 | 0 | 0 (no candidates) | - |
| V268-39 | excursion | PARAM | 0 | 44 → 44 | 0 | 0 (no candidates) | - |
| V268-39 | excursion | CONTRACT | 0 | 44 → 44 | 0 | 0 (no candidates) | - |
| V268-40 | config | PARAM | 1 | 104 → 101 | 3 groups / 4 functions | 0 | e4aef730c |
| V268-40 | config | CONTRACT | 1 | 101 → 83 | 3 contracts / 18 functions | 0 | d20504604 |
| V268-40 | infra | PARAM | 1 | 412 → 407 | 5 groups / 5 functions | 4 (param: already parametrised with other argnames; per-file helpers differ; distinct promises sharing one shape) | 7a079570e |
| V268-40 | infra | CONTRACT | 0 | 407 → 407 | 0 | 0 (no candidates) | - |
| V268-40 | refresher | PARAM | 0 | 118 → 118 | 0 | 0 (no candidates) | - |
| V268-40 | refresher | CONTRACT | 0 | 118 → 118 | 0 | 0 (no candidates) | - |
| V268-40 | analysis-cache | PARAM | 0 | 51 → 51 | 0 | 0 (no candidates) | - |
| V268-40 | analysis-cache | CONTRACT | 0 | 51 → 51 | 0 | 0 (no candidates) | - |
| V268-40 | live-api | PARAM | 0 | 54 → 54 | 0 | 0 (no candidates) | - |
| V268-40 | live-api | CONTRACT | 0 | 54 → 54 | 0 | 0 (no candidates) | - |
| V268-40 | rollback | PARAM | 1 | 159 → 156 | 2 groups / 3 functions | 2 (param: distinct promises sharing one shape) | 8058d2c94 |
| V268-40 | rollback | CONTRACT | 0 | 156 → 156 | 0 | 0 (no candidates) | - |
| V268-40b | config | DUP | 0 | 83 → 83 | 0 | 0 (no candidates) | - |
| V268-40b | config | SUBSUMED | 0 | 83 → 83 | 0 | 0 (no candidates) | - |
| V268-40b | infra | DUP | 1 | 407 → 407 | 0 | 4 (dup: different guard or input than the survivor) | 5b70ff323 |
| V268-40b | infra | SUBSUMED | 1 | 407 → 407 | 0 | 4 (subsumed: different entry point or input; survivor asserts less) | 5b70ff323 |
| V268-40b | infra | fixtures | 1 | unchanged | 1 group moved | 0 not moved | e6f924502 |
| V268-40b | rollback | DUP | 1 | 156 → 156 | 0 | 1 (dup: different guard than the survivor) | 18909f880 |
| V268-40b | rollback | SUBSUMED | 0 | 156 → 156 | 0 | 0 (no candidates) | - |
| V268-40b | refresher | DUP | 0 | 118 → 118 | 0 | 0 (no candidates) | - |
| V268-40b | refresher | SUBSUMED | 0 | 118 → 118 | 0 | 0 (no candidates) | - |
| V268-40b | analysis-cache | DUP | 0 | 51 → 51 | 0 | 0 (no candidates) | - |
| V268-40b | analysis-cache | SUBSUMED | 0 | 51 → 51 | 0 | 0 (no candidates) | - |
| V268-40b | live-api | DUP | 0 | 54 → 54 | 0 | 0 (no candidates) | - |
| V268-40b | live-api | SUBSUMED | 1 | 54 → 54 | 0 | 3 (subsumed: survivor asserts a weaker form or different input) | b83de8fef |
| V268-40b | rollback, refresher, analysis-cache, live-api | fixtures | 0 | unchanged | 0 groups moved | 0 (no candidates) | - |
| V268-39b | scout | DUP | 0 | 508 → 508 | 0 | 5 (dup: different scenario or input than the survivor) | 802e65678 |
| V268-39b | scout | SUBSUMED | 0 | 508 → 508 | 0 | 1 (subsumed: different input or scenario) | 802e65678 |
| V268-39b | edge | DUP | 0 | 320 → 320 | 0 | 1 (dup: different guard than the survivor) | 802e65678 |
| V268-39b | edge | SUBSUMED | 0 | 320 → 320 | 0 | 2 (subsumed: different input or scenario) | 802e65678 |
| V268-39b | excursion | DUP | 0 | 44 → 44 | 0 | 0 (no candidates) | - |
| V268-39b | excursion | SUBSUMED | 0 | 44 → 44 | 0 | 0 (no candidates) | - |
| V268-39b | scout, edge, excursion | fixtures | 0 | unchanged | 0 groups moved | 0 (no candidates) | - |

V268-33 invariant-like keeps: none

V268-34 mutate verdicts: 2 PASS, 0 FAIL, 0 UNPROVABLE (both pairs kept regardless: the tool matched footprint, but the inputs and cases differ, so the survivor does not cover the same route). V268-34 notes: replicate_prod_db ended MISMATCH (replica holds extra test-leftover rows); analytics tests proceeded as the gate and mutate runs passed.

V268-19 mutate verdicts: 4 PASS, 0 FAIL, 0 UNPROVABLE (arms DUP pairs only; all 4 PASS counted only config.py mutants, so every pair was kept on reading: different case or input).

V268-17 notes: backtesting-scenarios had no PARAM candidate. The a-k gate first failed on stale LOST lines (`session.py` 101-107, `scan_run.py` 220-252); a-k and l-z coverage was re-collected on unedited tests, the same edits reapplied, and the gate then passed.

V268-20 not moved: _legacy_source (test_permutation_shift_replay.py, test_validate_component_clauses.py, test_validate_component_pooled.py, test_validate_component_stamps.py) — autouse fixture, never moved to a shared conftest
V268-20 not moved: universe (test_validate_component_dryup.py, test_validate_component_headroom.py, test_validate_component_selection.py, test_validate_component_stamps.py) — autouse fixture, never moved to a shared conftest
V268-20 not moved: _frame (test_race_level.py, test_race_short.py, test_trail_short.py) — called from non-test helpers (_level, _short) that cannot request a fixture
V268-20 not moved: _atr (test_race_level.py, test_race_short.py, test_trail_short.py) — called from non-test helpers (_level, _book, _short) that cannot request a fixture
V268-20 moved: frame -> tests/backtesting/arms/conftest.py (3 files); _structured_df -> make_trend_box_df in tests/backtesting/conftest.py (3 files; renamed, `structured_df` is used by structure_arm_fixtures.py).

V268-36 invariant-like keeps: none

V268-36b mutate verdicts: 1 PASS, 0 FAIL, 0 UNPROVABLE (the feed_guards/gap_reclaim identical-body pair: same module, same dict, same assertion; the gap_reclaim copy was deleted; 6 other candidates refused on the pair-reading rules, no mutate run)

V268-36b moved: _run (5 files in tests/commands) -> run_coro factory fixture; _interaction/_fake_interaction (test_views, test_views_following, test_views_persistent) -> make_interaction factory fixture, both in tests/commands/conftest.py

V268-36b not moved: _ev/_event (test_feed_guards, test_instructions, test_instructions_limit_cancels) — test_feed_guards calls _ev at import time (FEED = rendered_feed()), leaving 2 movable copies

V268-38b mutate verdicts: 4 PASS, 0 FAIL, 0 UNPROVABLE (the 10 kept pairs were refused on the pair-reading rules, no mutate run)

V268-38b moved: tlog (5 files in tests/tracking) -> tests/tracking/conftest.py; _tables helper (4 files in tests/db) -> table_names factory fixture in tests/db/conftest.py

V268-27 mutate verdicts: 1 PASS, 0 FAIL, 0 UNPROVABLE

V268-28 not moved: isolate_data_dir (test_engine_quality_inputs, test_mtf_gate, test_rs_gate_wiring) — autouse fixture, a directory conftest would make it apply to every scanning test, and test_engine_v2_plans/test_gate_rejection_hooks keep their own differing copies of the name

V268-32 not moved: _render (test_guide_live_market, test_guide_placeholders, test_guide_rules, test_guide_switches) — called from module helpers such as _row, which cannot take a fixture
V268-32 not moved: _stored_account (test_guide_chapter_text, test_guide_content, test_guide_placeholders) — autouse in 3 files, a directory conftest would make it autouse everywhere
V268-32 not moved: logged_in variants (test_api_v1_dashboard, test_api_v1_trades, test_risk_of_loss_api; test_api_v1_analytics_cohort, test_trade_commands_runner_path, test_v144_pooled_readers) — name taken by the 34-file group, bodies differ, local copies override
V268-32 note: admin skips baseline refreshed 994 -> 998 before the gate (local .test-audit/admin.skips.json); bd4940340 added 4 route cases to the auth-door contract after the baseline, all skip in the dead-DB ci env like the whole suite

V268-21 notes: the first planning gate failed on LOST (survivors) lines in swingbot/config.py and swingbot/commands/scanning/loops.py only because `.test-audit/planning.coverage` predated source changes merged from main on 2026-12-09 (line numbers shifted); the planning and planning-plans baselines were re-collected on the unedited tests (skips unchanged: local 0, ci 87 and ci 291) and the batch re-applied before gating. skips.json was not edited.

V268-24 not moved: _rth_gate_off (test_manager_singleton_staleness_repro, test_plan_manager_active, test_plan_manager_partial, test_plan_manager_pending, test_trade_monitor_wiring) — autouse fixture, a directory conftest would make it autouse everywhere
V268-24 not moved: _pinned (test_exit_sim_v2_arm_limit, test_exit_sim_v2_entry, test_exit_sim_v2_indicator_frame, test_exit_sim_v2_replay_hooks) — autouse fixture, a directory conftest would make it autouse everywhere
V268-24 not moved: _rth_on (test_plan_manager_be_session, test_plan_manager_fills, test_plan_manager_runner_session) — autouse fixture, a directory conftest would make it autouse everywhere
V268-24 not moved: _full_step_every_tick / _every_hour_is_a_poll_hour (test_plan_manager_concurrent_close, test_plan_manager_quote_guard, test_poll_demand) — autouse fixture, a directory conftest would make it autouse everywhere

V268-23 mutate verdicts: 2 PASS, 0 FAIL, 0 UNPROVABLE (the other 14 candidates were kept on reading, no mutate needed)

V268-31 mutate verdicts: 12 PASS, 0 FAIL, 2 UNPROVABLE

`tests/_contracts/shell_script_lf_contract.py` — 4 implementations, registry none (each host file names its script)

`tests/_contracts/shell_script_fail_fast_contract.py` — 3 implementations, registry none (each host file names its script)

V268-35b mutate verdicts: 0 PASS, 0 FAIL, 0 UNPROVABLE (all 14 candidates kept on reading: every pair differs in input, case or route, so no mutate was needed)
V268-35b not moved: _working_bash (test_heartbeat_watch) — imported by test_heartbeat_watch_monitor; the other 3 copies moved to tests/scripts/conftest.py as `working_bash`

V268-37 invariant-like keeps: tests/regime/test_regime_calendar.py::{test_a_half_day_bar_is_cut_before_the_early_close, test_a_premarket_bar_dated_today_is_cut, test_a_weekend_bar_is_cut}, tests/market/test_frame_memo.py::{test_bollinger_is_shared_across_horizons_and_unchanged, test_donchian_is_shared_across_horizons_and_unchanged}, tests/market/test_location_features.py::{test_a_touch_on_the_entry_bar_itself_is_not_the_last_touch (+ partner test_departure_is_signed_when_price_fell_through)}

V268-37 notes: no new contract module (the CONTRACT bucket had no candidate in any of the three suites). The market-signals tail (candidates 11 and 12) rode in the same batch as the first 10 (12 candidates, 8 merged, 4 kept). The market-data baseline needed two re-collects because test_shared_budget::test_admin_storm_never_takes_budget_from_tiers_1_to_3 (token-bucket refill) failed twice under the coverage run and passed on the third; the unedited tests were re-collected before any edit.

V268-37b mutate verdicts: 2 PASS, 0 FAIL, 0 UNPROVABLE (the market-signals and the other market-data pairs were kept on reading, no mutate needed: each pins its own frame, bar position, env value or reading).
V268-37b not moved: _boom (tests/market/test_swallowed_tags_oh14.py, tests/marketdata/test_swallowed_tags_oh12.py, tests/marketdata/test_swallowed_tags_oh13.py) — narrowest is tests/ root.
V268-37b notes: the market-data `_use` copy in test_provider_router.py stays (imported by test_fetch_debug_logs.py); the other three moved to the `use` factory. `emitted` (3 files) moved to tests/marketdata/conftest.py; `_frame` and its four constants (3 chart files) became the `oscillating_frame` factory in tests/charts/conftest.py. The market-data `collect --force` shows `test_shared_budget::test_admin_storm...` failing under coverage (known timing flake); the gate itself passed.
V268-35b not moved: src (test_deploy_records, test_pull_backups_shape, test_restore_stable_shape, test_stable_snapshot_shape) — reads each file's own module-level SCRIPT
V268-35b not moved: _text (test_heartbeat_watch, test_pitr_crons, test_v229_cron_scripts) — reads each file's own module-level OPS; called from module-level helpers
V268-35b not moved: bare_git_lines (test_pull_backups_shape, test_restore_stable_shape, test_stable_snapshot_shape) — uses each file's module-level GIT_CMD
V268-35b not moved: fast_bootstrap (test_screen_avoid_mode, test_screen_checkpoint, test_screen_shock_blocks, test_screen_v2_wiring) — autouse fixture, a directory conftest would make it autouse everywhere
V268-35b not moved: _legacy_source (test_measure_acceptance_exits, test_measure_fvg_bullish_diagnostic, test_measure_structure_arm) — autouse fixture, a directory conftest would make it autouse everywhere

V268-35 invariant-like keeps: none

V268-35 notes: backtest-scripts had no CONTRACT candidate. The tooling collection was STALE at the start and was re-collected on unedited tests before any edit; no gate failed. A cross-file group joins the home file's parametrisation only where the members need no per-file fixture (test_backups_ignored.py absorbed the .gitignore case; test_volume_context_report.py absorbed the v125 2020-01-01..2026-10-02 case, its other case repeated an existing one).

`tests/_contracts/v1_auth_door_contract.py` — 30 implementations, registry none, `ROUTES` in `tests/admin/test_api_v1_session.py`

V268-30 follow-up (not done): drive v1_auth_door from access_expectations.EXPECTATIONS for every non-public rule

V268-30 notes: admin-core, admin-perf and admin-snapshots had no CONTRACT candidate. The first admin gate failed on risk_payload.py:78 only because the baseline had been collected while the shared swing-db was still in crash recovery (the DB tests skipped, so the baseline covered the swallowed-store-error arc); admin, admin-core and admin-perf baselines were re-collected with the database up and the gate then passed.

V268-29 notes: the `admin` gate refused a batch four times on `swingbot/core/marketdata/shared/counters.py:67` (the 60 s `_FLUSH_INTERVAL_S` flush arc, covered only by a `tape_shock` setup context) and `admin-core` once on `backtest_cache.py:104`; an unchanged HEAD failed identically (`vanished tests: 0`), so the promoted baseline had captured a run-order arc, not a candidate's coverage. The baseline was re-collected at the last committed state (`collect <suite> --force`) and the same edit re-gated: both then passed with `lost lines: 0, arcs: 0`. The last `admin` batch is 4 groups and one `admin-core` batch is 1 group because merging earlier batches created one new PARAM candidate each time.

V268-38 contract modules: none. V268-38 invariant-like keeps: none. History-store coverage baseline was re-collected on unedited tests before its gate (stale LOST lines in `session.py`/`providers/base.py`); the storage group's coverage re-collected once at the start after the replica was rebuilt with `--full`.

V268-39 contract modules: none (no CONTRACT candidate in scout, edge or excursion). V268-39 invariant-like keeps: none.

V268-39 notes: the scout and edge gates each failed first on LOST lines in survivors (`swingbot/core/market/session.py:190`, `swingbot/core/scanning/scan_run.py` arcs) from a stale coverage baseline; the baseline was re-collected on unedited tests and the gate then passed. The excursion collection was STALE (44 functions now, 39 in the plan) and was re-collected; it had no candidate. rs_gate (4) and risk_of_loss (2) long/short pairs kept: the modules branch on side.

V268-39b mutate verdicts: 0 PASS, 0 FAIL, 0 UNPROVABLE (none run: all 9 candidates read as different input, scenario or guard than their survivor, so each is kept). V268-39b invariant-like keeps: none. No gate run (no test file edited, only [keep] lines); fixture_scan found no group in scout, edge or excursion.

`tests/_contracts/config_key_env_example_contract.py` — 11 implementations, registry none

`tests/_contracts/config_key_default_cast_contract.py` — 4 implementations, registry none

`tests/_contracts/config_key_position_contract.py` — 3 implementations, registry none

V268-40 invariant-like keeps: none. dev-setup (`tests/hooks/`, `tests/dev/`): 0 PARAM candidates.

V268-40 notes: the rollback batch ran after the others: the suite could not be baselined while `INCOMPATIBLE_BOUNDARIES` listed pre-history-rewrite hashes; 3d3ed2963 re-pointed them, and the batch was collected, merged and gated (GATE PASS) on that commit. The infra gate first failed on one arc in `swingbot/core/db/repositories/feed_posts.py` from a flaky baseline; re-collected on unedited tests, then GATE PASS. refresher, analysis-cache and live-api had no PARAM or CONTRACT candidate (live-api's 3 SUBSUMED belong to V268-40b).


V268-40b mutate verdicts: 0 PASS, 0 FAIL, 0 UNPROVABLE (none run: all 12 candidates were refused on the pair-reading rules). V268-40b invariant-like keeps: none. fixture_scan found one group (`_lines`, 3 files in tests/infra), moved to tests/infra/conftest.py as the `event_lines` factory; none not moved. Only the infra fixture batch edited tests and was gated (GATE PASS); the keep-only batches edited no test. The replica top-up before the infra gate ended MISMATCH (incremental, 195 rows added); the gate and suite run on their own test databases and passed.

V268-50 residual (Done-when #1 sweep: 17 backend candidates the batches had not merged or kept):

| suite | bucket | functions delta | merged / deleted | kept |
|---|---|---|---|---|
| admin | PARAM | -1 | 1 group / 2 functions (`test_raw_stays_text_plain`) | 0 |
| analytics-metrics | PARAM | -8 | 6 groups / 14 functions (exit reasons, MFE/MAE x2 groups plus excursion prices, payoff ratio x2, pnl-calendar legs) | 0 |
| analytics-metrics | DUP | -2 | 2 deleted (mutate PASS counting=3 killed=3, both) | 0 |
| analytics-metrics | CONTRACT | -2 | 1 group / 3 functions (`test_a_flat_series_is_none_rather_than_zero`, parametrised in place: three same-signature metrics of one file, no per-file implementation to subclass) | 0 |
| planning | PARAM | -1 | 1 group / 2 functions | 0 |
| scanning | PARAM | 0 | 0 | 2 (param: unrelated promises, only a getsource pin in common) |
| scanning-intraday | DUP | -1 | merged into one parametrised test (same shape, literals differ) rather than deleted | 0 |
| admin-core, market-data, market-signals | SUBSUMED | 0 | 0 | 3 (subsumed: different flag key / unknown value never set by survivor / no-block path against a ctx block) |

V268-50 residual mutate verdicts: 3 PASS (analytics-metrics x2, scanning-intraday x1, run before the scanning-intraday pair was merged instead), 0 FAIL, 0 UNPROVABLE; the 3 SUBSUMED were refused on the pair-reading rule (different input), so none run.

### Phase 3 — frontend batches

| task | areas | bucket | batches | tests before → after | spec files before → after | merged / deleted | kept | first..last commit |
|---|---|---|---|---|---|---|---|---|
| V268-45 | ui | PARAM | 3 gate runs (7 commits) | 6614 → 6511 | 405 → 405 | 76 groups / 103 tests | 49 candidates (66 ids; param: same shape, different behaviour, 41; already generated by loops, 3; describe setup differs, 2) | 881f69378..d326e03f2 |
| V268-46 | workspaces | PARAM | 5 | 6614 → 6576 | 405 → 405 | 27 | 25 | 6800c3b63..39eb33963 |
| V268-47 | shell, stores, api, auth, pwa, routing, voice, testing, root | PARAM | 2 | 6473 → 6460 | 405 → 405 | 12 groups / 13 tests | 10 candidates (kept: same shape, different behaviour, 6; already it.each with other rows, 4) | 49ca35a26..5de9cfa26 |
| V268-48 | all | CONTRACT | 1 (3 gate runs; 2 refused on ticker-detail.ts line 112) | 6460 → 6428 | 405 → 405 | 4 contracts / 32 tests | 26 candidates (113 ids: same shape, different behaviour, 24; same title, different behaviour, 1; setups differ beyond a factory, 1) + 5 ids (fewer than 3 implementations, 2; gate: ticker-detail.ts line 112, 3) | f0f97bfc8..60570e9fb |

- frontend/src/testing/page-memory.contract.ts: describePageMemoryContract, 9 adopting specs
- frontend/src/testing/first-load-states.contract.ts: describeFirstLoadStatesContract, 8 adopting specs
- frontend/src/testing/row-motion.contract.ts: describeRowMotionContract, 4 adopting specs
- frontend/src/testing/route-crumb.contract.ts: describeRouteCrumbContract, 3 adopting specs

### Done when (2026-12-12, worktree HEAD 51469daec)

Fresh collection of every suite (`test_audit.py collect`, all 33 green, re-run after the baseline fix below), compared with the
Phase 0 baseline in `.test-audit/baseline/` (never re-taken).

| check | result |
|---|---|
| Fresh report: `DUP`, `PARAM`, `RETIRED-DEAD`, `RETIRED-WITNESS` empty; every other candidate on `[keep]` with a reason (backend and frontend) | PASS (`done_when.py`) |
| Every Phase 0 protected test exists (node id or `[renamed]`) | PASS: 1954 of 1954 present (1973 protected now), 0 followed through `[renamed]` |
| No module's line+branch coverage below the Phase 0 baseline | 16 `REAL` of 55 modules with a drop, none a lost v268 assertion (below); 39 `SHIFTED` (edited by other plans since 74a00abaa) |
| Frontend coverage | held per batch by the V268-43 gate (`compare --promote`, part 9); the frontend has no Phase 0 per-test baseline (spec §1) |
| CI green | PASS: run 48979609268 on c59b89f74 (https://github.com/CMGHuy/Discord-Bot/actions/runs/48979609268); the merge run 48967279151 was red on one test, fixed in c59b89f74 (test-audit-lib.test.mjs imports typescript, now run by frontend-test) |

Counts and CI seconds taken on `main` at c59b89f74, 2026-12-12, after the merge (V268-50b).

#### Before / after

| measure | before (Phase 0) | after | change |
|---|---|---|---|
| backend test functions | 17042 | 17542 | +500 |
| backend test files | 1485 | 1563 | +78 |
| frontend spec files | 384 | 405 | +21 |
| frontend tests (it/test records) | 6192 | 6428 | +236 |
| protected tests (all present, V268-50) | 1954 | 1954 | +0 |
| `[keep]` entries | - | 565 | - |
| `[renamed]` entries | - | 0 | - |

#### Per suite after

| suite | functions before | functions after | files before | files after |
|---|---|---|---|---|
| admin | 922 | 882 | 42 | 45 |
| admin-core | 802 | 795 | 71 | 73 |
| admin-perf | 271 | 279 | 26 | 26 |
| admin-snapshots | 266 | 260 | 26 | 26 |
| analysis-cache | 72 | 51 | 6 | 4 |
| analytics | 1191 | 476 | 76 | 32 |
| analytics-metrics | - | 726 | - | 45 |
| backtest-scripts | 946 | 884 | 57 | 56 |
| backtesting-a-k | 651 | 634 | 57 | 56 |
| backtesting-arms | 1077 | 1063 | 89 | 89 |
| backtesting-l-z | 322 | 291 | 45 | 44 |
| backtesting-scenarios | 102 | 100 | 14 | 14 |
| charts | 112 | 109 | 14 | 14 |
| config | 129 | 95 | 20 | 19 |
| dev-setup | 1070 | 1089 | 76 | 78 |
| discord | 993 | 1021 | 96 | 100 |
| edge | 325 | 320 | 25 | 25 |
| excursion | 39 | 44 | 3 | 3 |
| history-store | 421 | 420 | 24 | 24 |
| infra | 284 | 407 | 38 | 50 |
| live-api | 54 | 54 | 5 | 5 |
| market-data | 722 | 936 | 56 | 77 |
| market-signals | 1039 | 1043 | 95 | 96 |
| planning | 995 | 946 | 96 | 96 |
| planning-plans | 363 | 352 | 44 | 44 |
| refresher | 104 | 118 | 13 | 14 |
| rollback | - | 156 | - | 11 |
| scanning | 1161 | 1105 | 117 | 117 |
| scanning-intraday | 125 | 124 | 10 | 10 |
| scanning-short-shock | - | 223 | - | 19 |
| scout | 514 | 508 | 31 | 31 |
| storage | 912 | 935 | 117 | 120 |
| tooling | 1058 | 1096 | 96 | 100 |

The count change is not v268's own effect: the before..last range holds 444 non-merge commits, only 186 of them v268; the rest include test-touching work from v227, v245, v255, v260, v261, v262 and v269 (the 99 non-v268 commits touching `tests/` are mostly v262, v261 and v260). A v268-only delta was not broken out.

#### CI seconds

Runs: before 47908187659, after 48979609268.

| job | before s | after s | change |
|---|---|---|---|
| backend-test (admin) | 45 | 93 | +48 |
| backend-test (admin-core) | 57 | 167 | +110 |
| backend-test (admin-perf) | 50 | 73 | +23 |
| backend-test (admin-snapshots) | 43 | 63 | +20 |
| backend-test (analysis-cache) | 58 | 37 | -21 |
| backend-test (analytics) | 58 | 56 | -2 |
| backend-test (analytics-metrics) | - | 55 | - |
| backend-test (backtest-scripts) | 87 | 84 | -3 |
| backend-test (backtesting-a-k) | 71 | 68 | -3 |
| backend-test (backtesting-arms) | 82 | 77 | -5 |
| backend-test (backtesting-l-z) | 80 | 70 | -10 |
| backend-test (backtesting-scenarios) | 110 | 110 | +0 |
| backend-test (charts) | 52 | 49 | -3 |
| backend-test (config) | 41 | 48 | +7 |
| backend-test (dev-setup) | 62 | 62 | +0 |
| backend-test (discord) | 58 | 73 | +15 |
| backend-test (edge) | 55 | 49 | -6 |
| backend-test (excursion) | 33 | 45 | +12 |
| backend-test (history-store) | 43 | 44 | +1 |
| backend-test (infra) | 52 | 54 | +2 |
| backend-test (live-api) | 44 | 47 | +3 |
| backend-test (market-data) | 47 | 54 | +7 |
| backend-test (market-signals) | 72 | 52 | -20 |
| backend-test (planning) | 47 | 63 | +16 |
| backend-test (planning-plans) | 50 | 63 | +13 |
| backend-test (refresher) | 55 | 79 | +24 |
| backend-test (rollback) | 46 | 39 | -7 |
| backend-test (scanning) | 58 | 80 | +22 |
| backend-test (scanning-intraday) | 44 | 53 | +9 |
| backend-test (scanning-short-shock) | - | 50 | - |
| backend-test (scout) | 53 | 52 | -1 |
| backend-test (storage) | 41 | 62 | +21 |
| backend-test (tooling) | 77 | 65 | -12 |
| frontend-test | 268 | 256 | -12 |
| frontend-test: Unit tests (ng test) | 170 | 189 | +19 |
| backend job-seconds (sum) | 1771 | 2136 | +365 |
| backend critical path (max) | 110 | 167 | +57 |

The after side is the green run 48979609268 (one run each side, runner load noisy); the rise is not attributed to v268, since the other plans added tests too. The first after run 48967279151 was red and is not used.

#### Guide

`python scripts/dev/guide_sources.py c1f8317d9..2b3fadc68`: chapters 01, 03-08 and 12 list sources touched in the range, but no V268 commit touches `swingbot/`; those changes are other plans' (v262 scanning/config). guide: no reader-visible change from v268.

Baseline note: the pre-fix `collect` seeded `baseline/` for `analytics-metrics` and `scanning-short-shock` (suites split on 12-09 and 12-10, after Phase 0). Those two seeded pairs were moved to the local `.test-audit/retired-suites/seeded-baseline/`; the Phase 0 parent suites `analytics` and `scanning` remain the truth. Fixed by 4c19b59f2.

The 16 `REAL` modules, traced to commits:
- Retired on purpose in V268-15 (3114e267d, partner-approved 2026-12-09), scripts exempted as dead code: `measure_armed_entries.py`, `measure_fib_anchor_diagnostic.py`, `measure_fib_limit.py`, `measure_fib_v103.py`, `measure_v104.py`, `measure_v113.py`. A `slug()` pin for `measure_v104.py` was tried and reverted: the audit flags tests in a closed pre-registration as RETIRED-WITNESS.
- Edited by other plans (v245, v255, v259-v262, v269), so baseline line numbers no longer land on the same code and the text match is generic (`try:`, `return`); every named baseline test still exists and no v268 batch removed one: `swingbot/admin/api_v1/analytics.py`, `swingbot/admin/helpers.py`, `swingbot/commands/scanning/loops.py`, `swingbot/config.py`, `swingbot/core/marketdata/data.py`, `data_refresh.py`, `swingbot/core/scanning/scan_run.py`. `cache_shadow.py` was deleted by v245 (9939d8fcf).
- Incidental, pinned directly: `swingbot/core/market/events.py` `_walk_dates` empty and raising contracts (82a40309b); `swingbot/admin/watchlist_rows.py` `_stamp_door` provider arc (05e4a2b9b).

### Panel review at close-out (2026-12-12)

senior-engineer: 0 BLOCKING, 7 ADVISORY. quant-engineer: CLEAN (`inventory --check` 1954/1954; the one protected-path file deletion, `test_portfolio_replay_v212.py`, was a rename with its invariant kept).
- CI timings from the red run -- applied: re-taken from green run 48979609268.
- `done_when.py` not committed -- noted: local-only by design (gitignored), see V268-50.
- Results do not give a v268-only delta; frontend before-count differs from batch-table starts (other plans merged in between) -- accepted: stated under the table.
- Shifted-module coverage attribution is by text match; six retired `measure_*` scripts left without tests; swallowed-error handlers in `collect.py`/`mutate.py` not traced -- accepted as follow-ups, none blocks.
