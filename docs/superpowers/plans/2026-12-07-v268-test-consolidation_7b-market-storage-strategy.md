# v268 — Test consolidation, part 7b: Phase 2 batches for the market, storage and strategy groups

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-07-v268-test-consolidation-design.md](../specs/2026-12-07-v268-test-consolidation-design.md)
**Index:** [2026-12-07-v268-test-consolidation_0-index.md](2026-12-07-v268-test-consolidation_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Tasks V268-37/37b (market: `market-signals`, `market-data`, `charts`), V268-38/38b (storage: `storage`, `history-store`; DB suites) and V268-39/39b (strategy: `scout`, `edge`, `excursion`). Split off from part 7 (`_7-analytics-and-rest.md`) at the line cap; the small suites (V268-40/40b) are in `_7c-small-suites.md`. Each ledger row is split as in part 7: `<id>` = PARAM then CONTRACT, `<id>b` = DUP/SUBSUMED then fixtures, `<id>` before `<id>b`.

**Three headers bind these tasks: part 5's** (batch = at most 10 candidates of one suite and one bucket; analysis refreshed before every batch; stale collections re-taken; a merge into another suite gates the receiving suite first; `/replicate-prod-db` before the first gate of a suite with `local` ≠ `ci` skips; `mutate` before any DUP/SUBSUMED edit; rows in `## Results` → `### Phase 2 — batches`; no candidates → progress line, no commit), **part 6's** (imported names stay: `git grep -n -w "<name>" -- tests ':!<file>'` before deleting, renaming or moving any module-level name; helper modules that are not `test_*.py` are never edited; existing conftest fixtures keep their names and bodies) **and part 7's** (`_7-analytics-and-rest.md`: never into the root `tests/conftest.py`, a group whose narrowest directory is `tests` moves per directory or not at all; the listed helper modules and data directories are never edited; invariant-like members — `lookahead`, `look-ahead`, `future bar`, `later bars`, `truncat`, `parity`, `point-in-time` in the name or docstring — are kept with `"invariant-like: <word>; protect or clear in a V268-4 follow-up"`; the known-importers table). The controller dispatches the groups by the Phase 2 order table in the spec's `## Results`; two groups sharing no suite may run as a pair (the second to commit rebases on the first). Every task needs V268-15; every `<id>` task also needs V268-16. All work runs in the worktree `.claude/worktrees/v268-test-consolidation`; every path and command below is relative to that worktree's root. Commits carry author and committer `caominhgiahuy@gmail.com`.

Python listings below separate top-level definitions with one blank line to keep this file compact; write them to disk with PEP 8's two.

# Phase 2 — Market, storage and strategy groups

### Task V268-37: Market group: PARAM + CONTRACT (`market-signals`, `market-data`, `charts`)

**Model:** sonnet — mechanical merges (literal-only differences into `parametrize`, one promise of several signals, indicators or providers into a contract class), each proven by the scripted gate; the keep rules below cover the judgement calls.

The group (split from the ledger's all-bucket row; V268-37b does DUP/SUBSUMED + fixtures):

| suite | paths | note |
|---|---|---|
| `market-signals` | `tests/market/`, `tests/regime/` | 967 functions; no `conftest.py`; helpers `tests/market/fib_leg_fixtures.py`, `fvg_frames.py`, `structure_fixtures.py` never edited |
| `market-data` | `tests/marketdata/` | 707 functions; no `conftest.py`; helper `tests/marketdata/daily_fakes.py` never edited |
| `charts` | `tests/charts/` | 112 functions; rendering-bound; root autouse `_low_dpi_renders` applies |

This is the NO-LOOKAHEAD layer (`docs/claude/architecture.md`): entry-signal, indicator and regime tests are where lookahead and truncation witnesses live, so the invariant-like keep (this part's header) fires often here and is meant to. Root `tests/conftest.py` already provides `uptrend_df`, `downtrend_df`, `flat_df`, `market_df`, `make_ohlcv`, `make_trend_df`. Imported test modules: `tests/market/test_atr_band.py`, `test_fib_sr_confluence.py`, `test_squeeze_release_series.py`, `test_fade_entries.py`, `test_short_entries.py`, `test_fib_continuation.py` (by `tests/backtesting/`, `tests/planning/`, `tests/scanning/`), `test_rescue_ema.py`; `tests/marketdata/test_fx_snap.py` (by `tests/refresher/`, `tests/scripts/`), `test_fx.py`, `test_alpaca_provider.py`, `test_provider_router.py`.

**Files:**
- Modify: the test files under `tests/market/`, `tests/regime/`, `tests/marketdata/` and `tests/charts/` named by the suites' `PARAM` and `CONTRACT` candidates (decided in Steps 2–3)
- Create: `tests/_contracts/<feature>_contract.py`, one per accepted CONTRACT candidate
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not merged, reason each)
- Modify: `tests/suites.toml` (only if `suites.problems()` reports a path matching nothing; not expected)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/msg-<suite>-<param|contract>-<k>.txt`

**Interfaces:**
- Consumes: `report.load_analysis` (V268-9); `collect.suite_file`, `collect.load_test_ids` (V268-6); `shapes.records_for_suite` (V268-2); `tests._contracts.registry_params(names) -> list`, `tests._contracts.assert_registry_complete(registry, covered, *, what)` (V268-16); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; `suites.problems`, `suites.count_tests`, `suites.paths_for`; the promoted `.test-audit/<suite>.*` state from Phase 1.
- Produces: `market-signals`, `market-data`, `charts` with no `PARAM` or `CONTRACT` candidate outside `[keep]`; `tests/_contracts/<feature>_contract.py` modules (base `<Feature>Contract`, never `Test*`); promoted `.test-audit/` state per batch (V268-37b gates against it); rows in `### Phase 2 — batches`.

Order: Step 1; then, suite by suite (`market-signals`, then `market-data`, then `charts`) Step 2 → 4 → 5 → 6 per PARAM batch until none is left; then Step 3 → 4 → 5 → 6 per CONTRACT batch, again suite by suite; then Step 7.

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
python scripts/dev/test_audit.py analyse market-signals market-data charts
python .test-audit/phase2_list.py PARAM market-signals market-data charts
python .test-audit/phase2_list.py CONTRACT market-signals market-data charts
```

Expected: one `==` line per suite and bucket. A suite marked `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect <suite> --force && python scripts/dev/test_audit.py skips <suite>`, then re-run the commands. A suite whose `skips` has `local` ≠ `ci` reaches the local Postgres: run `/replicate-prod-db` once before that suite's the first gate. A suite and bucket at `0 candidate(s)`: append `V268-37 <suite> <PARAM|CONTRACT>: no candidates` to `.superpowers/sdd/progress.md` and skip it. Note each suite's `functions` number.


- [ ] **Step 2: PARAM — merge one batch of one suite into parametrised tests**

Refresh first (the previous batch's `--promote` changed node ids and footprints): `python scripts/dev/test_audit.py analyse <suite>` then `python .test-audit/phase2_list.py PARAM <suite>`. Take the first (up to) 10 candidates; read every member in full. A `PARAM` candidate's members share one shape hash: the same calls, attributes, fixtures and helpers, differing only in literals. For each:

1. **Imported-name check**: for every member, `git grep -n -w "<member name>" -- tests ':!<member file>'`. A hit importing it: `[keep]` every member id with `"param: imported by <importing file>"`.
2. **Keep instead of merging** (every member id into `[keep]`, quoted reason) when: a member is invariant-like (this part's header: `"invariant-like: <word>; protect or clear in a V268-4 follow-up"`); members sit in classes whose `setup_method`/class fixtures differ (`"param: class setup differs"`); a member is already parametrised under other argnames (`"param: already parametrised with other argnames"`); the merge needs more than 6 argnames (`"param: <n> argnames; merged test unreadable"`); sync and `async def` members mix (`"param: sync/async mix"`); members build their frames from different helpers (`structure_fixtures.wavy_frame` against `pullback_frame`, or one inline frame against a helper frame) (`"param: different frame builders"`); a member compares a rendered image or golden file and the others do not (`"param: golden-case member"`).
3. **Home**: the file holding most members (tie: the file whose stem names the indicator, signal or provider under test), at the first member's position. Members are all of one suite (candidates are per suite).
4. **Write the merged function.** Argnames are the differing literals (a horizon, a threshold, a price, a provider name, an expected flag), named after their role; each case `pytest.param(..., id="<id>")`, the id being the member's name minus the common prefix, plus `-<plan id or bug>` when the member names one. A member's own marks move to `pytest.param(..., marks=...)`. The name is the members' common prefix with a trailing `_` removed (the most general member's name when the prefix is just `test_`), never clashing with a name in the file. The docstring lists every merged member with the first line of its docstring (provenance, spec §2). Members already parametrised under the same argnames: their cases join, ids unchanged.
5. **Delete the members**, then any import or module constant only they used (each after the imported-name check: an imported constant stays).

Illustration (names are not repo symbols; the shape is what to write):

```python
# before: tests/market/test_example_band.py
def test_band_width_daily_horizon():
    """v191: the 1d band used the weekly ATR multiple."""
    assert band_mult("1d") == 1.5


def test_band_width_weekly_horizon():
    assert band_mult("1w") == 2.0


# after
@pytest.mark.parametrize(("horizon", "expected"), [
    pytest.param("1d", 1.5, id="daily_horizon-v191"),
    pytest.param("1w", 2.0, id="weekly_horizon"),
])
def test_band_width(horizon, expected):
    """Merged (v268) from test_band_width_daily_horizon (v191: the 1d band used
    the weekly ATR multiple) and test_band_width_weekly_horizon."""
    assert band_mult(horizon) == expected
```

```bash
python -m pytest -o addopts= -p no:cacheprovider --collect-only -q <each edited file> | grep "::<merged name>\["
python scripts/dev/testrun.py file <each edited file>
```

Expected: one collected case per former member; every edited file `0 failed`, `0 xfailed`. One line per member into `.test-audit/msg-<suite>-param-<k>.txt` (`k` = batch number): `<old node id> -> <file>::<merged name>[<id>]`.

- [ ] **Step 3: CONTRACT — move one batch of one suite into shared contract classes**

Refresh first: `python scripts/dev/test_audit.py analyse <suite>` then `python .test-audit/phase2_list.py CONTRACT <suite>`. Take the first (up to) 10 candidates; read every member and the production code it drives. A `CONTRACT` candidate is one shape (`shape <hash> across <n> classes/modules`) or one test name sharing a repo import (`name <test> across <n> ...`) in three or more owners (file + class). For each:

1. **Imported-name check** per member, as in Step 2 (`"contract: imported by <importing file>"`), and the Step 2 invariant-like keep.
2. **One contract?** Yes when every member checks the same promise of a different implementation of one interface (every entry-signal function's empty or too-short frame, every horizon's `MIN_BARS` floor, every market-data provider's empty-symbol answer, every chart renderer's PNG output). No when they share only a name or helper: `[keep]` `"contract: name coincidence, unrelated behaviour"`. Keep when building an implementation needs more than one expression plus `tmp_path`/`monkeypatch`/a root conftest frame (`uptrend_df`, `flat_df`) (`"contract: per-implementation setup beyond one builder"`), or each member checks its own golden or fixture file (`"contract: golden-case replay, kept per case"`).
3. **Feature name**: the interface in snake case (`entry_signal`, `market_provider`, `chart_renderer`); module `tests/_contracts/<feature>_contract.py`, base `<Feature>Contract` (never `Test*`: pytest collects it only where subclassed). One module may hold several candidates' tests of one interface.
4. **Registry or not**: `git grep -n -E "^[A-Z_]*(REGISTRY|STRATEGIES|HORIZONS|GATES|MIN_BARS|PROVIDERS|RENDERERS|BUILDERS)[A-Z_]* *(:[^=]*)?=" -- swingbot/core/market swingbot/core/marketdata swingbot/core/charts`. Today that finds `swingbot/core/market/strategy_types.py:HORIZONS`, `STRATEGY_GATES` and `MIN_BARS` (dicts keyed by horizon or strategy): a registry only when the members are one test per key. A table naming the implementations is the registry: **one host file** (its natural test file) runs every implementation, parameters derived from the table, plus a completeness test. No registry: **each member's file** subclasses the base with its own implementation, `registry_params(["<name>"])` naming it in the id.
5. **Provenance**: the base class docstring lists every merged member (`<file>::<name>`) with the first line of its docstring.

```python
# tests/_contracts/entry_signal_contract.py  (illustration; names are not repo symbols)
"""Shared contract: every entry-signal function (v268 CONTRACT bucket)."""
from __future__ import annotations


class EntrySignalContract:
    """Run by a Test* subclass that provides the ``impl`` fixture.

    Merged (v268) from tests/market/test_sig_a.py::test_short_frame_gives_no_signal
    (v120: IndexError on a 3-bar frame), tests/market/test_sig_b.py::test_short_frame_gives_no_signal,
    tests/market/test_sig_c.py::test_short_frame_gives_no_signal.
    """

    def test_short_frame_gives_no_signal(self, impl, flat_df):
        assert not impl(flat_df.iloc[:3])
```

Registry host (in the registry's test file):

```python
import pytest

from swingbot.core.market.example_signals import SIGNALS
from tests._contracts import assert_registry_complete, registry_params
from tests._contracts.entry_signal_contract import EntrySignalContract

IMPLS = {"rsi": SIGNALS["rsi"], "macd": SIGNALS["macd"], "fib": SIGNALS["fib"]}


class TestEntrySignalContract(EntrySignalContract):
    @pytest.fixture(params=registry_params(SIGNALS))
    def impl(self, request):
        return IMPLS[request.param]


def test_entry_signal_contract_covers_the_registry():
    assert_registry_complete(SIGNALS, IMPLS, what="entry signals")
```

No registry: in each member's file `class TestEntrySignalContract(EntrySignalContract):` with `@pytest.fixture(params=registry_params(["rsi"]))` and `def impl(self, request): return rsi_signal`. A contract method never truncates or extends a frame differently from the members it replaces (the bar positions are the promise).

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

`<suite>` being the batch's suite (`tests/market/` and `tests/regime/` → `market-signals`, `tests/marketdata/` → `market-data`, `tests/charts/` → `charts`); ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line. Then, yourself: `python scripts/dev/testrun.py suite <suite>`, `python scripts/dev/testrun.py suites`, `python scripts/dev/testrun.py file tests/dev/test_suites.py` (plus `tests/dev/test_select_tests.py` when `select_tests.py` changed). Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed`; its function count lower than before the batch (contract methods count zero; a completeness test adds one).

**On any failure**: `git checkout HEAD -- <every path this batch edited>` and `git clean -f <each new tests/_contracts/ module>`, add the candidate's member ids to `[keep]` with `"gate: <first failing message>"`, redo the batch's step for its other candidates, and if none remain commit only the `[keep]` lines (`test(v268): keep <suite> <PARAM|CONTRACT> candidates the gate refused (V268-37)`). The gate promotes only on a pass.

- [ ] **Step 6: Commit the batch (gate step 2)**

First line `test(v268): parametrise <n> test groups in <suite> (V268-37)` (PARAM) or `test(v268): <n> shared contracts in <suite> (V268-37)` (CONTRACT), a blank line, the commit lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/select_tests.py scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-<suite>-<param|contract>-<k>.txt
echo "V268-37 <suite> <PARAM|CONTRACT> batch <k>: merged <m> groups (-<r> functions), kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/` or the group's helper modules (`tests/market/*_fixtures.py`, `tests/market/fvg_frames.py`, `tests/marketdata/daily_fakes.py`).

- [ ] **Step 7: Record the task in `## Results`**

```bash
python scripts/dev/test_audit.py analyse market-signals market-data charts
python .test-audit/phase2_list.py PARAM market-signals market-data charts
python .test-audit/phase2_list.py CONTRACT market-signals market-data charts
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 candidate(s)` everywhere; `--check` exits 0 (a `MISSING` id: restore the test from the last commit that had it and report). Under `## Results` → `### Phase 2 — batches` (add the heading, `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` and `|---|---|---|---|---|---|---|---|` if absent), append one row per suite and bucket that had candidates, e.g. `| V268-37 | market-signals | PARAM | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |`; below the table one line per new contract module (`` `tests/_contracts/<feature>_contract.py` — <n> implementations, registry `<dotted name>` or "none" ``) and `V268-37 invariant-like keeps: <ids or "none">`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 market group PARAM + CONTRACT results (V268-37)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-37b: Market group: DUP/SUBSUMED + fixtures (split from V268-37)

**Model:** sonnet — each deletion is decided by reading two tests against fixed rules and proven by the mutation spot-check and the gate; each fixture move follows fixed shadowing and imported-name checks.

The group: suites `market-signals` = `tests/market/` + `tests/regime/`, `market-data` = `tests/marketdata/`, `charts` = `tests/charts/`; none has a `conftest.py`. Never edited: `tests/market/fib_leg_fixtures.py`, `fvg_frames.py`, `structure_fixtures.py`, `tests/marketdata/daily_fakes.py`. This is the NO-LOOKAHEAD layer: two tests with equal footprints may still pin different bar positions (the last bar, a truncated frame, a later bar that must not change the answer), which is why the frame check below exists. Imported test modules: `tests/market/test_atr_band.py`, `test_fib_sr_confluence.py`, `test_squeeze_release_series.py`, `test_fade_entries.py`, `test_short_entries.py`, `test_fib_continuation.py`, `test_rescue_ema.py`; `tests/marketdata/test_fx_snap.py`, `test_fx.py`, `test_alpaca_provider.py`, `test_provider_router.py`.

**Files:**
- Modify: the test files under `tests/market/`, `tests/regime/`, `tests/marketdata/` and `tests/charts/` holding `DUP`/`SUBSUMED` candidates and the files whose fixture copies move
- Create or modify: `tests/market/conftest.py`, `tests/regime/conftest.py`, `tests/marketdata/conftest.py`, `tests/charts/conftest.py` (each new, only if Step 4 moves a group there)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every DUP/SUBSUMED candidate not deleted, reason each)
- Modify: `tests/suites.toml` (only if a deleted file leaves a path matching nothing; not expected)
- Modify: `scripts/dev/select_tests.py` (only when a deleted file is named in a `DATA_READERS` row)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/fixture_scan.py`, `.test-audit/msg-<suite>-<dup|fixtures>-<k>.txt`

**Interfaces:**
- Consumes: CLI `mutate <deleted> <survivor> --suite <suite>` (V268-12b: `PASS|FAIL|UNPROVABLE: counting=n killed=m`, exit 0/1/2); `report.load_analysis` (V268-9); `shapes.records_for_file(path, repo)` (V268-2); `protect.load_keep()`, `protect.protection_reason(nodeid, markers, keep)` (V268-1); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; the working `.test-audit/` state V268-37 promoted.
- Produces: `market-signals`, `market-data`, `charts` with no `DUP`/`SUBSUMED` candidate outside `[keep]`; shared fixtures in the group's `conftest.py` files; promoted `.test-audit/` state; rows in `### Phase 2 — batches`.

Order: Step 1; suite by suite (`market-signals`, then `market-data`, then `charts`), Step 2 → 3 → 5 → 6 per DUP batch, then per SUBSUMED batch; then Step 4 → 5 → 6 per fixture batch; then Step 7.

- [ ] **Step 1: Check the preconditions and write the list helper**

```bash
grep -n "V268-37 " .superpowers/sdd/progress.md | tail -n 3
python scripts/dev/test_audit.py inventory --check
```

Expected: V268-37 finished (its Results commit, or its `no candidates` lines); `--check` exits 0. Otherwise stop and report (bucket order).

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
python scripts/dev/test_audit.py analyse market-signals market-data charts
python .test-audit/phase2_list.py DUP market-signals market-data charts
python .test-audit/phase2_list.py SUBSUMED market-signals market-data charts
```

Expected: one `==` line per suite and bucket. A suite marked `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect <suite> --force && python scripts/dev/test_audit.py skips <suite>`, then re-run the commands (a stale coverage file makes `mutate` read the wrong footprint). A suite whose `skips` has `local` ≠ `ci` reaches the local Postgres: run `/replicate-prod-db` once before that suite's the first `mutate`. A suite and bucket at `0 candidate(s)`: append `V268-37b <suite> <DUP|SUBSUMED>: no candidates` to `.superpowers/sdd/progress.md` and skip it. Note each suite's `functions` number.


- [ ] **Step 2: DUP/SUBSUMED — decide each pair of one batch, prove it, delete**

Refresh first: `python scripts/dev/test_audit.py analyse <suite>` then `python .test-audit/phase2_list.py <DUP|SUBSUMED> <suite>`. `DUP` batches come first, then `SUBSUMED`; take the first (up to) 10 candidates, skipping one whose survivor this batch already deletes. Read both tests of every pair. A `DUP` candidate shares its survivor's footprint, inputs and asserted outcomes; a `SUBSUMED` candidate covers a strict subset of its survivor's footprint with the same inputs, and the survivor asserts every one of its outcomes. For each deleted id `D` and survivor `S`:

1. **Imported-name check**: `git grep -n -w "<D's function name>" -- tests ':!<D's file>'`. A hit importing it: keep `D`, `[keep]` `"dup: imported by <importing file>"`. Keep also an invariant-like `D` (this part's header).
2. **Frame check.** When `D` and `S` feed different frames (a different helper, a different slice such as `df.iloc[:-1]` against `df`, a different bar count or a frame with a later bar appended), they pin different bar positions even with equal footprints: keep `D`, `[keep]` `"dup: different frame (<D's frame>) than survivor"`.
3. **DUP: keep the stronger copy.** Count each test's distinct `assert` statements; when `D` has more than `S`, swap them (re-run the checks above on the new `D`); a tie keeps the tool's choice. Copy every assertion only `D` has into `S`, adapted to `S`'s names; `python -m pytest -o addopts= -p no:cacheprovider -q "<S>"` must pass.
4. **SUBSUMED: same outcome, or keep.** `S` must assert the same thing on the same value (same call, same expected literal or tolerance). A weaker form (`signal is not None` against the exact level or direction, `len(levels) > 0` against named levels, a wider `pytest.approx` tolerance, `png.exists()` against the image size or hash) keeps `D`: `[keep]` `"subsumed: survivor asserts a weaker form; narrow test gives the precise failure"`.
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

Run `python .test-audit/fixture_scan.py tests/market tests/regime tests/marketdata tests/charts`. No group: append `V268-37b fixtures: no candidates` to `.superpowers/sdd/progress.md` and go to Step 7. A group with `narrowest tests` spans several directories: per this part's header, only the copies of one directory holding 3 or more move (into that directory's `conftest.py`); the rest are `not moved: narrowest is tests/ root`. A batch is one target `conftest.py` with up to 5 groups, most files first. Read every copy; for each group:

1. **Imported-name check** per copy (`git grep -n -w "<copy name>" -- tests ':!<copy file>'`): an imported copy stays; with fewer than 3 movable copies left the group is `not moved: imported by <importing file>`. A frame helper that the module's own `parametrize` lists call at import time stays (see item 4).
2. **Shadowing check.** Target name: the most common name in the group (a helper's factory fixture drops the leading `_`: `_trend_frame` → `trend_frame`). `git grep -n -E "def <target>\b" -- tests/conftest.py <target dir>` and `git grep -l -w "<target>" -- <target dir>`: the name must not be in `tests/conftest.py` (root fixtures `uptrend_df`, `downtrend_df`, `flat_df`, `market_df`, `restore_root_logging`, `no_short_interest_queue`; helpers `make_ohlcv`, `make_trend_df`), and no file outside the group may already use it (it would now resolve to the new fixture); otherwise pick a descriptive name and re-check.
3. **Fixture group**: put one copy into `<target dir>/conftest.py` under the target name (create the file with the docstring `"""Shared fixtures for <target dir>/ (v268: moved from test files)."""` and `import pytest`), with a docstring line `(v268: moved from <n> test files)` and the imports it needs. Delete every copy; rename the parameter in tests that requested another name.
4. **Helper group** (plain function): move it into the conftest as a private function plus a factory fixture `@pytest.fixture def <target>(): return _<helper>` (docstring `Factory (v268: moved from <files>).`); in each file delete the copy, add `<target>` to the parameters of every test or fixture calling it, and call `<target>(...)`. A helper used at import time (a `parametrize` list, a module constant) or from `setup_method` cannot take a fixture: `not moved: import-time use`.
5. Remove imports a file no longer uses; `python -m py_compile <target dir>/conftest.py`; `python scripts/dev/testrun.py file <each edited file>`: `0 failed`, `0 xfailed`. Then `python scripts/dev/complexity_gate.py --update` and `python scripts/dev/complexity_gate.py` (both exit 0).

One line per group into `.test-audit/msg-<suite>-fixtures-<k>.txt`: `fixture <target> -> <target dir>/conftest.py (from <file>, <file>, <file>)`.

- [ ] **Step 5: Gate the batch (gate steps 1, 4, 5)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate <suite> --before .test-audit/<suite>.coverage --promote
```

`<suite>` being the batch's suite (`tests/market/` and `tests/regime/` → `market-signals`, `tests/marketdata/` → `market-data`, `tests/charts/` → `charts`); ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line. Then, yourself: `python scripts/dev/testrun.py suite <suite>`, `python scripts/dev/testrun.py suites`, `python scripts/dev/testrun.py file tests/dev/test_suites.py` (plus `tests/dev/test_select_tests.py` when `select_tests.py` changed). Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed`; its function count lower by the deleted tests (DUP/SUBSUMED) or unchanged (fixtures; a rising skip count would show a fixture failing to set up).

**On any failure**: `git checkout HEAD -- <every path this batch edited or deleted>` (and `git clean -f <each conftest.py this batch created>`); DUP/SUBSUMED: the pair's `D` into `[keep]` with `"gate: <first failing message>"`, the other pairs redone (their `mutate` verdicts stand), and if none remain commit only the `[keep]` lines (`test(v268): keep <suite> DUP/SUBSUMED candidates the gate refused (V268-37b)`); fixtures: the group noted `not moved: gate <first failing message>`, the rest redone.

- [ ] **Step 6: Commit the batch (gate step 2)**

First line `test(v268): drop <n> duplicate/subsumed tests in <suite> (V268-37b)` or `test(v268): share <n> fixtures in <target dir>/conftest.py (V268-37b)`, a blank line, the batch's lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/select_tests.py scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-<suite>-<dup|fixtures>-<k>.txt
echo "V268-37b <suite> <DUP|SUBSUMED|fixtures> batch <k>: deleted/moved <m>, kept/not moved <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/` or the group's helper modules (`tests/market/*_fixtures.py`, `tests/market/fvg_frames.py`, `tests/marketdata/daily_fakes.py`).

- [ ] **Step 7: Record the task in `## Results`**

```bash
python scripts/dev/test_audit.py analyse market-signals market-data charts
python .test-audit/phase2_list.py DUP market-signals market-data charts
python .test-audit/phase2_list.py SUBSUMED market-signals market-data charts
python .test-audit/fixture_scan.py tests/market tests/regime tests/marketdata tests/charts
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 candidate(s)` everywhere; only `not moved` fixture groups remain; `--check` exits 0. Under `## Results` → `### Phase 2 — batches` (add the heading, `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` and `|---|---|---|---|---|---|---|---|` if absent), append one row per suite and bucket that had work, e.g. `| V268-37b | market-signals | DUP | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |` and `| V268-37b | market-signals | fixtures | <b> | unchanged | <m> groups moved | <q> not moved | <hash>..<hash> |`; below the table `V268-37b mutate verdicts: <p> PASS, <f> FAIL, <u> UNPROVABLE` and one line per group not moved: `V268-37b not moved: <name> (<files>) — <reason>`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 market group DUP/SUBSUMED + fixtures results (V268-37b)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-38: Storage group: PARAM + CONTRACT (`storage`, `history-store`)

**Model:** sonnet — mechanical merges (literal-only differences into `parametrize`, one promise of several stores, repositories or migrations into a contract class), each proven by the scripted gate; the keep rules below cover the judgement calls.

The group (split from the ledger's all-bucket row; V268-38b does DUP/SUBSUMED + fixtures):

| suite | paths | note |
|---|---|---|
| `storage` | `tests/db/`, `tests/tracking/` | 883 functions; DB suite; `tests/db/conftest.py` holds the database fixtures (`db_engine`, `db_conn`, `db_committed`, `store_db`, …), imported by root `tests/conftest.py` and `tests/dev/test_testrun_db_preflight.py`: never renamed or edited, only appended to |
| `history-store` | `tests/history_store/` | 421 functions; `conftest.py` holds `store_root` (kept as is); `test_training_data_pit.py` is a point-in-time guard V268-4 protected |

**Both are DB suites**: run `/replicate-prod-db` (the shared `swing-db` container, port 56789, `.env` credentials never printed) before the first gate, and the gate's CI-environment run skips the DB tests, so a merged DB test must still skip cleanly without `TEST_DATABASE_URL`. Root helpers `tests/store_seed.py` and `tests/db_diff.py` are never edited. Imported test modules: `tests/tracking/test_account_reset.py` (by `tests/scripts/`), `tests/history_store/test_fetch_alpaca_history.py`; `tests/db/` files import helpers from scanning, refresher and scripts tests (imports into this group, not out of it).

**Files:**
- Modify: the test files under `tests/db/`, `tests/tracking/` and `tests/history_store/` named by the suites' `PARAM` and `CONTRACT` candidates (decided in Steps 2–3)
- Create: `tests/_contracts/<feature>_contract.py`, one per accepted CONTRACT candidate
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not merged, reason each)
- Modify: `tests/suites.toml` (only if `suites.problems()` reports a path matching nothing; not expected)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/msg-<suite>-<param|contract>-<k>.txt`

**Interfaces:**
- Consumes: `report.load_analysis` (V268-9); `collect.suite_file`, `collect.load_test_ids` (V268-6); `shapes.records_for_suite` (V268-2); `tests._contracts.registry_params(names) -> list`, `tests._contracts.assert_registry_complete(registry, covered, *, what)` (V268-16); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; `suites.problems`, `suites.count_tests`, `suites.paths_for`; the promoted `.test-audit/<suite>.*` state from Phase 1.
- Produces: `storage`, `history-store` with no `PARAM` or `CONTRACT` candidate outside `[keep]`; `tests/_contracts/<feature>_contract.py` modules (base `<Feature>Contract`, never `Test*`); promoted `.test-audit/` state per batch (V268-38b gates against it); rows in `### Phase 2 — batches`.

Order: Step 1; then, suite by suite (`storage`, then `history-store`) Step 2 → 4 → 5 → 6 per PARAM batch until none is left; then Step 3 → 4 → 5 → 6 per CONTRACT batch, again suite by suite; then Step 7.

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
python scripts/dev/test_audit.py analyse storage history-store
python .test-audit/phase2_list.py PARAM storage history-store
python .test-audit/phase2_list.py CONTRACT storage history-store
```

Expected: one `==` line per suite and bucket. A suite marked `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect <suite> --force && python scripts/dev/test_audit.py skips <suite>`, then re-run the commands. Both suites reach the local Postgres (`local` ≠ `ci` is expected): run `/replicate-prod-db` once before that suite's the first gate. A suite and bucket at `0 candidate(s)`: append `V268-38 <suite> <PARAM|CONTRACT>: no candidates` to `.superpowers/sdd/progress.md` and skip it. Note each suite's `functions` number.


- [ ] **Step 2: PARAM — merge one batch of one suite into parametrised tests**

Refresh first (the previous batch's `--promote` changed node ids and footprints): `python scripts/dev/test_audit.py analyse <suite>` then `python .test-audit/phase2_list.py PARAM <suite>`. Take the first (up to) 10 candidates; read every member in full. A `PARAM` candidate's members share one shape hash: the same calls, attributes, fixtures and helpers, differing only in literals. For each:

1. **Imported-name check**: for every member, `git grep -n -w "<member name>" -- tests ':!<member file>'`. A hit importing it: `[keep]` every member id with `"param: imported by <importing file>"`.
2. **Keep instead of merging** (every member id into `[keep]`, quoted reason) when: a member is invariant-like (this part's header: `"invariant-like: <word>; protect or clear in a V268-4 follow-up"`) (`tests/history_store/` training-data tests count as `point-in-time`); members sit in classes whose `setup_method`/class fixtures differ (`"param: class setup differs"`); a member is already parametrised under other argnames (`"param: already parametrised with other argnames"`); the merge needs more than 6 argnames (`"param: <n> argnames; merged test unreadable"`); sync and `async def` members mix (`"param: sync/async mix"`); members write through different repositories or tables (`"param: different stores"`); a member needs the database and another does not (one would start skipping in CI: `"param: DB and non-DB members"`); a member is an Alembic revision test (upgrade/downgrade of one revision; `"param: per-revision migration test"`).
3. **Home**: the file holding most members (tie: the file whose stem names the store or repository under test), at the first member's position. Members are all of one suite (candidates are per suite).
4. **Write the merged function.** Argnames are the differing literals (a row's field values, a status, a session date, an expected count), named after their role; each case `pytest.param(..., id="<id>")`, the id being the member's name minus the common prefix, plus `-<plan id or bug>` when the member names one. A member's own marks move to `pytest.param(..., marks=...)`. The name is the members' common prefix with a trailing `_` removed (the most general member's name when the prefix is just `test_`), never clashing with a name in the file. The docstring lists every merged member with the first line of its docstring (provenance, spec §2). Members already parametrised under the same argnames: their cases join, ids unchanged.
5. **Delete the members**, then any import or module constant only they used (each after the imported-name check: an imported constant stays).

Illustration (names are not repo symbols; the shape is what to write):

```python
# before: tests/db/test_example_flags.py
def test_flag_round_trip_scan_running(store_db):
    """v116: a flag set before restart read back False."""
    set_flag(store_db, "scan_running", True)
    assert get_flag(store_db, "scan_running") is True


def test_flag_round_trip_scan_paused(store_db):
    set_flag(store_db, "scan_paused", True)
    assert get_flag(store_db, "scan_paused") is True


# after
@pytest.mark.parametrize("flag", [
    pytest.param("scan_running", id="scan_running-v116"),
    pytest.param("scan_paused", id="scan_paused"),
])
def test_flag_round_trip(store_db, flag):
    """Merged (v268) from test_flag_round_trip_scan_running (v116: a flag set before
    restart read back False) and test_flag_round_trip_scan_paused."""
    set_flag(store_db, flag, True)
    assert get_flag(store_db, flag) is True
```

```bash
python -m pytest -o addopts= -p no:cacheprovider --collect-only -q <each edited file> | grep "::<merged name>\["
python scripts/dev/testrun.py file <each edited file>
```

Expected: one collected case per former member; every edited file `0 failed`, `0 xfailed`. One line per member into `.test-audit/msg-<suite>-param-<k>.txt` (`k` = batch number): `<old node id> -> <file>::<merged name>[<id>]`.

- [ ] **Step 3: CONTRACT — move one batch of one suite into shared contract classes**

Refresh first: `python scripts/dev/test_audit.py analyse <suite>` then `python .test-audit/phase2_list.py CONTRACT <suite>`. Take the first (up to) 10 candidates; read every member and the production code it drives. A `CONTRACT` candidate is one shape (`shape <hash> across <n> classes/modules`) or one test name sharing a repo import (`name <test> across <n> ...`) in three or more owners (file + class). For each:

1. **Imported-name check** per member, as in Step 2 (`"contract: imported by <importing file>"`), and the Step 2 invariant-like keep.
2. **One contract?** Yes when every member checks the same promise of a different implementation of one interface (every repository's empty read, every store's write-then-read round trip, every append-only table refusing an update). No when they share only a name or helper: `[keep]` `"contract: name coincidence, unrelated behaviour"`. Keep when building an implementation needs more than one expression plus `tmp_path`/`monkeypatch`/`store_db`/`db_conn`/`store_root` (`"contract: per-implementation setup beyond one builder"`), or each member checks its own golden or fixture file (`"contract: golden-case replay, kept per case"`).
3. **Feature name**: the interface in snake case (`store_round_trip`, `append_only_table`); module `tests/_contracts/<feature>_contract.py`, base `<Feature>Contract` (never `Test*`: pytest collects it only where subclassed). One module may hold several candidates' tests of one interface.
4. **Registry or not**: `git grep -n -E "^[A-Z_]*(REGISTRY|STORES|WRITERS|BUILDERS|TABLES|REPOSITORIES)[A-Z_]* *(:[^=]*)?=" -- swingbot/core/db swingbot/core/tracking scripts/db`. Today that finds `scripts/db/parity_report.py:STORES` (the store list the parity report walks) and `scripts/db/export_json.py:BUILDERS`/`WRITERS`; a per-repository `_TABLES` or `_COLUMNS` tuple is not a registry of implementations. A table naming the implementations is the registry: **one host file** (its natural test file) runs every implementation, parameters derived from the table, plus a completeness test. No registry: **each member's file** subclasses the base with its own implementation, `registry_params(["<name>"])` naming it in the id.
5. **Provenance**: the base class docstring lists every merged member (`<file>::<name>`) with the first line of its docstring.

```python
# tests/_contracts/store_round_trip_contract.py  (illustration; names are not repo symbols)
"""Shared contract: every Postgres store's empty read (v268 CONTRACT bucket)."""
from __future__ import annotations


class StoreRoundTripContract:
    """Run by a Test* subclass that provides the ``impl`` fixture (a store bound to ``store_db``).

    Merged (v268) from tests/db/test_store_a.py::test_empty_store_reads_empty
    (v116: empty table returned None), tests/db/test_store_b.py::test_empty_store_reads_empty,
    tests/db/test_store_c.py::test_empty_store_reads_empty.
    """

    def test_empty_store_reads_empty(self, impl):
        assert list(impl.read_all()) == []
```

Registry host (in the registry's test file):

```python
import pytest

from swingbot.core.db.example_registry import STORES
from tests._contracts import assert_registry_complete, registry_params
from tests._contracts.store_round_trip_contract import StoreRoundTripContract

IMPLS = {"flags": FlagsStore, "jobs": JobsStore, "followers": FollowersStore}


class TestStoreRoundTripContract(StoreRoundTripContract):
    @pytest.fixture(params=registry_params(STORES))
    def impl(self, request, store_db):
        return IMPLS[request.param](store_db)


def test_store_round_trip_contract_covers_the_registry():
    assert_registry_complete(STORES, IMPLS, what="stores")
```

No registry: in each member's file `class TestStoreRoundTripContract(StoreRoundTripContract):` with `@pytest.fixture(params=registry_params(["flags"]))` and `def impl(self, request, store_db): return FlagsStore(store_db)`. The host class requests the same DB fixture the members did, so it skips in CI exactly as they did.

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

`<suite>` being the batch's suite (`tests/db/` and `tests/tracking/` → `storage`, `tests/history_store/` → `history-store`); ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line. Then, yourself: `python scripts/dev/testrun.py suite <suite>`, `python scripts/dev/testrun.py suites`, `python scripts/dev/testrun.py file tests/dev/test_suites.py` (plus `tests/dev/test_select_tests.py` when `select_tests.py` changed); after a batch that appended to `tests/db/conftest.py`, also `python scripts/dev/testrun.py file tests/dev/test_testrun_db_preflight.py` (it imports that conftest). Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed`; its function count lower than before the batch (contract methods count zero; a completeness test adds one).

**On any failure**: `git checkout HEAD -- <every path this batch edited>` and `git clean -f <each new tests/_contracts/ module>`, add the candidate's member ids to `[keep]` with `"gate: <first failing message>"`, redo the batch's step for its other candidates, and if none remain commit only the `[keep]` lines (`test(v268): keep <suite> <PARAM|CONTRACT> candidates the gate refused (V268-38)`). The gate promotes only on a pass.

- [ ] **Step 6: Commit the batch (gate step 2)**

First line `test(v268): parametrise <n> test groups in <suite> (V268-38)` (PARAM) or `test(v268): <n> shared contracts in <suite> (V268-38)` (CONTRACT), a blank line, the commit lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/select_tests.py scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-<suite>-<param|contract>-<k>.txt
echo "V268-38 <suite> <PARAM|CONTRACT> batch <k>: merged <m> groups (-<r> functions), kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/`, `tests/store_seed.py` or `tests/db_diff.py`, and no existing fixture of `tests/db/conftest.py` or `tests/history_store/conftest.py` changed.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python scripts/dev/test_audit.py analyse storage history-store
python .test-audit/phase2_list.py PARAM storage history-store
python .test-audit/phase2_list.py CONTRACT storage history-store
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 candidate(s)` everywhere; `--check` exits 0 (a `MISSING` id: restore the test from the last commit that had it and report). Under `## Results` → `### Phase 2 — batches` (add the heading, `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` and `|---|---|---|---|---|---|---|---|` if absent), append one row per suite and bucket that had candidates, e.g. `| V268-38 | storage | PARAM | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |`; below the table one line per new contract module (`` `tests/_contracts/<feature>_contract.py` — <n> implementations, registry `<dotted name>` or "none" ``) and `V268-38 invariant-like keeps: <ids or "none">`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 storage group PARAM + CONTRACT results (V268-38)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-38b: Storage group: DUP/SUBSUMED + fixtures (split from V268-38)

**Model:** sonnet — each deletion is decided by reading two tests against fixed rules and proven by the mutation spot-check and the gate; each fixture move follows fixed shadowing and imported-name checks.

The group: suites `storage` = `tests/db/` + `tests/tracking/` and `history-store` = `tests/history_store/`, both DB suites: run `/replicate-prod-db` once before the first `mutate` (mutants run the DB tests) and the first gate. `tests/db/conftest.py` (database fixtures; root `tests/conftest.py` imports it) and `tests/history_store/conftest.py` (`store_root`) are only appended to; `tests/tracking/` has none. Root helpers `tests/store_seed.py`, `tests/db_diff.py` are never edited. Imported test modules: `tests/tracking/test_account_reset.py` (by `tests/scripts/`), `tests/history_store/test_fetch_alpaca_history.py`.

**Files:**
- Modify: the test files under `tests/db/`, `tests/tracking/` and `tests/history_store/` holding `DUP`/`SUBSUMED` candidates and the files whose fixture copies move
- Create or modify: `tests/db/conftest.py` and `tests/history_store/conftest.py` (appended to; existing fixtures untouched), `tests/tracking/conftest.py` (new, only if Step 4 moves a group there)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every DUP/SUBSUMED candidate not deleted, reason each)
- Modify: `tests/suites.toml` (only if a deleted file leaves a path matching nothing; not expected)
- Modify: `scripts/dev/select_tests.py` (only when a deleted file is named in a `DATA_READERS` row)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/fixture_scan.py`, `.test-audit/msg-<suite>-<dup|fixtures>-<k>.txt`

**Interfaces:**
- Consumes: CLI `mutate <deleted> <survivor> --suite <suite>` (V268-12b: `PASS|FAIL|UNPROVABLE: counting=n killed=m`, exit 0/1/2); `report.load_analysis` (V268-9); `shapes.records_for_file(path, repo)` (V268-2); `protect.load_keep()`, `protect.protection_reason(nodeid, markers, keep)` (V268-1); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; the working `.test-audit/` state V268-38 promoted.
- Produces: `storage`, `history-store` with no `DUP`/`SUBSUMED` candidate outside `[keep]`; shared fixtures in the group's `conftest.py` files; promoted `.test-audit/` state; rows in `### Phase 2 — batches`.

Order: Step 1; suite by suite (`storage`, then `history-store`), Step 2 → 3 → 5 → 6 per DUP batch, then per SUBSUMED batch; then Step 4 → 5 → 6 per fixture batch; then Step 7.

- [ ] **Step 1: Check the preconditions and write the list helper**

```bash
grep -n "V268-38 " .superpowers/sdd/progress.md | tail -n 3
python scripts/dev/test_audit.py inventory --check
```

Expected: V268-38 finished (its Results commit, or its `no candidates` lines); `--check` exits 0. Otherwise stop and report (bucket order).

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
python scripts/dev/test_audit.py analyse storage history-store
python .test-audit/phase2_list.py DUP storage history-store
python .test-audit/phase2_list.py SUBSUMED storage history-store
```

Expected: one `==` line per suite and bucket. A suite marked `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect <suite> --force && python scripts/dev/test_audit.py skips <suite>`, then re-run the commands (a stale coverage file makes `mutate` read the wrong footprint). Both suites reach the local Postgres (`local` ≠ `ci` is expected): run `/replicate-prod-db` once before that suite's the first `mutate`. A suite and bucket at `0 candidate(s)`: append `V268-38b <suite> <DUP|SUBSUMED>: no candidates` to `.superpowers/sdd/progress.md` and skip it. Note each suite's `functions` number.


- [ ] **Step 2: DUP/SUBSUMED — decide each pair of one batch, prove it, delete**

Refresh first: `python scripts/dev/test_audit.py analyse <suite>` then `python .test-audit/phase2_list.py <DUP|SUBSUMED> <suite>`. `DUP` batches come first, then `SUBSUMED`; take the first (up to) 10 candidates, skipping one whose survivor this batch already deletes. Read both tests of every pair. A `DUP` candidate shares its survivor's footprint, inputs and asserted outcomes; a `SUBSUMED` candidate covers a strict subset of its survivor's footprint with the same inputs, and the survivor asserts every one of its outcomes. For each deleted id `D` and survivor `S`:

1. **Imported-name check**: `git grep -n -w "<D's function name>" -- tests ':!<D's file>'`. A hit importing it: keep `D`, `[keep]` `"dup: imported by <importing file>"`. Keep also an invariant-like `D` (this part's header).
2. **Store check.** When `D` and `S` go through different repositories, tables or a different connection fixture (`db_conn` against `db_committed`: one rolls back, one commits), they test different stores or transaction scopes: keep `D`, `[keep]` `"dup: different store or transaction scope than survivor"`.
3. **DUP: keep the stronger copy.** Count each test's distinct `assert` statements; when `D` has more than `S`, swap them (re-run the checks above on the new `D`); a tie keeps the tool's choice. Copy every assertion only `D` has into `S`, adapted to `S`'s names; `python -m pytest -o addopts= -p no:cacheprovider -q "<S>"` must pass.
4. **SUBSUMED: same outcome, or keep.** `S` must assert the same thing on the same value (same call, same expected literal or tolerance). A weaker form (`row is not None` against the stored values, `len(rows) > 0` against exact rows, a count against the ordered result, `no exception` against the stored state) keeps `D`: `[keep]` `"subsumed: survivor asserts a weaker form; narrow test gives the precise failure"`.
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

Run `python .test-audit/fixture_scan.py tests/db tests/tracking tests/history_store`. No group: append `V268-38b fixtures: no candidates` to `.superpowers/sdd/progress.md` and go to Step 7. A group with `narrowest tests` spans several directories: per this part's header, only the copies of one directory holding 3 or more move (into that directory's `conftest.py`); the rest are `not moved: narrowest is tests/ root`. A batch is one target `conftest.py` with up to 5 groups, most files first. Read every copy; for each group:

1. **Imported-name check** per copy (`git grep -n -w "<copy name>" -- tests ':!<copy file>'`): an imported copy stays; with fewer than 3 movable copies left the group is `not moved: imported by <importing file>`.
2. **Shadowing check.** Target name: the most common name in the group (a helper's factory fixture drops the leading `_`: `_seed_plan` → `seed_plan`). `git grep -n -E "def <target>\b" -- tests/conftest.py <target dir>` and `git grep -l -w "<target>" -- <target dir>`: the name must not be in `tests/conftest.py` nor `tests/db/conftest.py` (`test_database_url`, `db_engine_empty`, `db_engine`, `db_conn`, `db_committed`, `store_db` and its private helpers) nor `store_root`, and no file outside the group may already use it (it would now resolve to the new fixture); otherwise pick a descriptive name and re-check.
3. **Fixture group**: put one copy into `<target dir>/conftest.py` under the target name (`tests/db/conftest.py` and `tests/history_store/conftest.py` are appended to; a new `tests/tracking/conftest.py` gets the docstring `"""Shared fixtures for tests/tracking/ (v268: moved from test files)."""` and `import pytest`), with a docstring line `(v268: moved from <n> test files)` and the imports it needs. Delete every copy; rename the parameter in tests that requested another name.
4. **Helper group** (plain function): move it into the conftest as a private function plus a factory fixture `@pytest.fixture def <target>(): return _<helper>` (docstring `Factory (v268: moved from <files>).`); in each file delete the copy, add `<target>` to the parameters of every test or fixture calling it, and call `<target>(...)`. A helper used at import time (a `parametrize` list, a module constant) or from `setup_method` cannot take a fixture: `not moved: import-time use`.
5. Remove imports a file no longer uses; `python -m py_compile <target dir>/conftest.py`; `python scripts/dev/testrun.py file <each edited file>`: `0 failed`, `0 xfailed`. Then `python scripts/dev/complexity_gate.py --update` and `python scripts/dev/complexity_gate.py` (both exit 0).

One line per group into `.test-audit/msg-<suite>-fixtures-<k>.txt`: `fixture <target> -> <target dir>/conftest.py (from <file>, <file>, <file>)`.

- [ ] **Step 5: Gate the batch (gate steps 1, 4, 5)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate <suite> --before .test-audit/<suite>.coverage --promote
```

`<suite>` being the batch's suite (`tests/db/` and `tests/tracking/` → `storage`, `tests/history_store/` → `history-store`); ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line. Then, yourself: `python scripts/dev/testrun.py suite <suite>`, `python scripts/dev/testrun.py suites`, `python scripts/dev/testrun.py file tests/dev/test_suites.py` (plus `tests/dev/test_select_tests.py` when `select_tests.py` changed); after a batch that appended to `tests/db/conftest.py`, also `python scripts/dev/testrun.py file tests/dev/test_testrun_db_preflight.py` (it imports that conftest). Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed`; its function count lower by the deleted tests (DUP/SUBSUMED) or unchanged (fixtures; a rising skip count would show a fixture failing to set up).

**On any failure**: `git checkout HEAD -- <every path this batch edited or deleted>` (and `git clean -f <each conftest.py this batch created>`); DUP/SUBSUMED: the pair's `D` into `[keep]` with `"gate: <first failing message>"`, the other pairs redone (their `mutate` verdicts stand), and if none remain commit only the `[keep]` lines (`test(v268): keep <suite> DUP/SUBSUMED candidates the gate refused (V268-38b)`); fixtures: the group noted `not moved: gate <first failing message>`, the rest redone.

- [ ] **Step 6: Commit the batch (gate step 2)**

First line `test(v268): drop <n> duplicate/subsumed tests in <suite> (V268-38b)` or `test(v268): share <n> fixtures in <target dir>/conftest.py (V268-38b)`, a blank line, the batch's lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/select_tests.py scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-<suite>-<dup|fixtures>-<k>.txt
echo "V268-38b <suite> <DUP|SUBSUMED|fixtures> batch <k>: deleted/moved <m>, kept/not moved <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/`, `tests/store_seed.py` or `tests/db_diff.py`, and no existing fixture of `tests/db/conftest.py` or `tests/history_store/conftest.py` changed.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python scripts/dev/test_audit.py analyse storage history-store
python .test-audit/phase2_list.py DUP storage history-store
python .test-audit/phase2_list.py SUBSUMED storage history-store
python .test-audit/fixture_scan.py tests/db tests/tracking tests/history_store
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 candidate(s)` everywhere; only `not moved` fixture groups remain; `--check` exits 0. Under `## Results` → `### Phase 2 — batches` (add the heading, `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` and `|---|---|---|---|---|---|---|---|` if absent), append one row per suite and bucket that had work, e.g. `| V268-38b | storage | DUP | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |` and `| V268-38b | storage | fixtures | <b> | unchanged | <m> groups moved | <q> not moved | <hash>..<hash> |`; below the table `V268-38b mutate verdicts: <p> PASS, <f> FAIL, <u> UNPROVABLE` and one line per group not moved: `V268-38b not moved: <name> (<files>) — <reason>`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 storage group DUP/SUBSUMED + fixtures results (V268-38b)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-39: Strategy group: PARAM + CONTRACT (`scout`, `edge`, `excursion`)

**Model:** sonnet — mechanical merges (literal-only differences into `parametrize`, one promise of several edge modules, generator roles or reconcile layers into a contract class), each proven by the scripted gate; the keep rules below cover the judgement calls.

The group (split from the ledger's all-bucket row; V268-39b does DUP/SUBSUMED + fixtures):

| suite | paths | note |
|---|---|---|
| `scout` | `tests/scout/` | 514 functions; no `conftest.py`; data `tests/scout/fixtures/` never edited |
| `edge` | `tests/edge/` | 325 functions; no `conftest.py`; helper `tests/edge/pullback_frames.py` never edited; edge modules decide what a bar knew (NO-LOOKAHEAD) |
| `excursion` | `tests/excursion/` | 39 functions; v228 intraday MFE/MAE over minute frames: truncation-sensitive |

Imported test modules: `tests/scout/test_book_autopsy.py` (by `tests/scripts/`), `test_export_script.py`, `test_reconcile_layer1_run.py`, `test_reconcile_records.py`, `test_reconcile_table.py` (by other scout files). `tests/edge/` imports `tests/analytics/test_golden_partial_trade_metrics.py` (an import into this group).

**Files:**
- Modify: the test files under `tests/scout/`, `tests/edge/` and `tests/excursion/` named by the suites' `PARAM` and `CONTRACT` candidates (decided in Steps 2–3)
- Create: `tests/_contracts/<feature>_contract.py`, one per accepted CONTRACT candidate
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not merged, reason each)
- Modify: `tests/suites.toml` (only if `suites.problems()` reports a path matching nothing; not expected)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/msg-<suite>-<param|contract>-<k>.txt`

**Interfaces:**
- Consumes: `report.load_analysis` (V268-9); `collect.suite_file`, `collect.load_test_ids` (V268-6); `shapes.records_for_suite` (V268-2); `tests._contracts.registry_params(names) -> list`, `tests._contracts.assert_registry_complete(registry, covered, *, what)` (V268-16); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; `suites.problems`, `suites.count_tests`, `suites.paths_for`; the promoted `.test-audit/<suite>.*` state from Phase 1.
- Produces: `scout`, `edge`, `excursion` with no `PARAM` or `CONTRACT` candidate outside `[keep]`; `tests/_contracts/<feature>_contract.py` modules (base `<Feature>Contract`, never `Test*`); promoted `.test-audit/` state per batch (V268-39b gates against it); rows in `### Phase 2 — batches`.

Order: Step 1; then, suite by suite (`scout`, then `edge`, then `excursion`) Step 2 → 4 → 5 → 6 per PARAM batch until none is left; then Step 3 → 4 → 5 → 6 per CONTRACT batch, again suite by suite; then Step 7.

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
python scripts/dev/test_audit.py analyse scout edge excursion
python .test-audit/phase2_list.py PARAM scout edge excursion
python .test-audit/phase2_list.py CONTRACT scout edge excursion
```

Expected: one `==` line per suite and bucket. A suite marked `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect <suite> --force && python scripts/dev/test_audit.py skips <suite>`, then re-run the commands. A suite whose `skips` has `local` ≠ `ci` reaches the local Postgres: run `/replicate-prod-db` once before that suite's the first gate. A suite and bucket at `0 candidate(s)`: append `V268-39 <suite> <PARAM|CONTRACT>: no candidates` to `.superpowers/sdd/progress.md` and skip it. Note each suite's `functions` number.


- [ ] **Step 2: PARAM — merge one batch of one suite into parametrised tests**

Refresh first (the previous batch's `--promote` changed node ids and footprints): `python scripts/dev/test_audit.py analyse <suite>` then `python .test-audit/phase2_list.py PARAM <suite>`. Take the first (up to) 10 candidates; read every member in full. A `PARAM` candidate's members share one shape hash: the same calls, attributes, fixtures and helpers, differing only in literals. For each:

1. **Imported-name check**: for every member, `git grep -n -w "<member name>" -- tests ':!<member file>'`. A hit importing it: `[keep]` every member id with `"param: imported by <importing file>"`.
2. **Keep instead of merging** (every member id into `[keep]`, quoted reason) when: a member is invariant-like (this part's header: `"invariant-like: <word>; protect or clear in a V268-4 follow-up"`) (an `excursion` test that cuts a minute frame at the exit time counts as `truncat`); members sit in classes whose `setup_method`/class fixtures differ (`"param: class setup differs"`); a member is already parametrised under other argnames (`"param: already parametrised with other argnames"`); the merge needs more than 6 argnames (`"param: <n> argnames; merged test unreadable"`); sync and `async def` members mix (`"param: sync/async mix"`); a member reads `tests/scout/fixtures/` or a frozen book and the others do not (`"param: golden-case member"`); members span the long and short side of an edge module and the module branches on side (`"param: long/short branch; keep sides visible"`; the long book must stay provably untouched).
3. **Home**: the file holding most members (tie: the file whose stem names the edge module, scout role or excursion step under test), at the first member's position. Members are all of one suite (candidates are per suite).
4. **Write the merged function.** Argnames are the differing literals (a heat level, a correlation, a regime label, a fill price, an expected verdict), named after their role; each case `pytest.param(..., id="<id>")`, the id being the member's name minus the common prefix, plus `-<plan id or bug>` when the member names one. A member's own marks move to `pytest.param(..., marks=...)`. The name is the members' common prefix with a trailing `_` removed (the most general member's name when the prefix is just `test_`), never clashing with a name in the file. The docstring lists every merged member with the first line of its docstring (provenance, spec §2). Members already parametrised under the same argnames: their cases join, ids unchanged.
5. **Delete the members**, then any import or module constant only they used (each after the imported-name check: an imported constant stays).

Illustration (names are not repo symbols; the shape is what to write):

```python
# before: tests/edge/test_example_heat.py
def test_heat_blocks_at_cap():
    """v183: heat equal to the cap still admitted a plan."""
    assert admits(heat=0.06, cap=0.06) is False


def test_heat_admits_below_cap():
    assert admits(heat=0.03, cap=0.06) is True


# after
@pytest.mark.parametrize(("heat", "expected"), [
    pytest.param(0.06, False, id="blocks_at_cap-v183"),
    pytest.param(0.03, True, id="admits_below_cap"),
])
def test_heat(heat, expected):
    """Merged (v268) from test_heat_blocks_at_cap (v183: heat equal to the cap still
    admitted a plan) and test_heat_admits_below_cap."""
    assert admits(heat=heat, cap=0.06) is expected
```

```bash
python -m pytest -o addopts= -p no:cacheprovider --collect-only -q <each edited file> | grep "::<merged name>\["
python scripts/dev/testrun.py file <each edited file>
```

Expected: one collected case per former member; every edited file `0 failed`, `0 xfailed`. One line per member into `.test-audit/msg-<suite>-param-<k>.txt` (`k` = batch number): `<old node id> -> <file>::<merged name>[<id>]`.

- [ ] **Step 3: CONTRACT — move one batch of one suite into shared contract classes**

Refresh first: `python scripts/dev/test_audit.py analyse <suite>` then `python .test-audit/phase2_list.py CONTRACT <suite>`. Take the first (up to) 10 candidates; read every member and the production code it drives. A `CONTRACT` candidate is one shape (`shape <hash> across <n> classes/modules`) or one test name sharing a repo import (`name <test> across <n> ...`) in three or more owners (file + class). For each:

1. **Imported-name check** per member, as in Step 2 (`"contract: imported by <importing file>"`), and the Step 2 invariant-like keep.
2. **One contract?** Yes when every member checks the same promise of a different implementation of one interface (every edge gate's neutral answer on an empty portfolio, every scout generator role's output columns, every reconcile layer's empty-book result). No when they share only a name or helper: `[keep]` `"contract: name coincidence, unrelated behaviour"`. Keep when building an implementation needs more than one expression plus `tmp_path`/`monkeypatch` (`"contract: per-implementation setup beyond one builder"`), or each member checks its own golden or fixture file (`"contract: golden-case replay, kept per case"`).
3. **Feature name**: the interface in snake case (`edge_gate`, `scout_role`, `reconcile_layer`); module `tests/_contracts/<feature>_contract.py`, base `<Feature>Contract` (never `Test*`: pytest collects it only where subclassed). One module may hold several candidates' tests of one interface.
4. **Registry or not**: `git grep -n -E "^[A-Z_]*(REGISTRY|ENGINES|ROLES|GATES|MODULES|LAYERS)[A-Z_]* *(:[^=]*)?=" -- swingbot/core/edge scripts/reports scripts/scout`. Today that finds `scripts/reports/reconcile/layer1.py:_ENGINES` (`v1`, `v2`); `swingbot/core/edge/` has no registry constant (one module per edge), so edge contracts take the no-registry route. A table naming the implementations is the registry: **one host file** (its natural test file) runs every implementation, parameters derived from the table, plus a completeness test. No registry: **each member's file** subclasses the base with its own implementation, `registry_params(["<name>"])` naming it in the id.
5. **Provenance**: the base class docstring lists every merged member (`<file>::<name>`) with the first line of its docstring.

```python
# tests/_contracts/edge_gate_contract.py  (illustration; names are not repo symbols)
"""Shared contract: every edge gate (v268 CONTRACT bucket)."""
from __future__ import annotations


class EdgeGateContract:
    """Run by a Test* subclass that provides the ``impl`` fixture.

    Merged (v268) from tests/edge/test_gate_a.py::test_empty_portfolio_admits
    (v146: empty book blocked the first plan), tests/edge/test_gate_b.py::test_empty_portfolio_admits,
    tests/edge/test_gate_c.py::test_empty_portfolio_admits.
    """

    def test_empty_portfolio_admits(self, impl):
        assert impl(open_plans=[]).admitted is True
```

Registry host (in the registry's test file):

```python
import pytest

from scripts.reports.example_layers import LAYERS
from tests._contracts import assert_registry_complete, registry_params
from tests._contracts.reconcile_layer_contract import ReconcileLayerContract

IMPLS = {"v1": LAYERS["v1"], "v2": LAYERS["v2"]}


class TestReconcileLayerContract(ReconcileLayerContract):
    @pytest.fixture(params=registry_params(LAYERS))
    def impl(self, request):
        return IMPLS[request.param]


def test_reconcile_layer_contract_covers_the_registry():
    assert_registry_complete(LAYERS, IMPLS, what="reconcile layers")
```

No registry (every edge module): in each member's file `class TestEdgeGateContract(EdgeGateContract):` with `@pytest.fixture(params=registry_params(["heat"]))` and `def impl(self, request): return heat_gate`. (Import a script module the way the existing test file already does: `sys.path` insert or package import, unchanged.)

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

`<suite>` being the batch's suite (`tests/scout/` → `scout`, `tests/edge/` → `edge`, `tests/excursion/` → `excursion`); ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line. Then, yourself: `python scripts/dev/testrun.py suite <suite>`, `python scripts/dev/testrun.py suites`, `python scripts/dev/testrun.py file tests/dev/test_suites.py` (plus `tests/dev/test_select_tests.py` when `select_tests.py` changed). Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed`; its function count lower than before the batch (contract methods count zero; a completeness test adds one).

**On any failure**: `git checkout HEAD -- <every path this batch edited>` and `git clean -f <each new tests/_contracts/ module>`, add the candidate's member ids to `[keep]` with `"gate: <first failing message>"`, redo the batch's step for its other candidates, and if none remain commit only the `[keep]` lines (`test(v268): keep <suite> <PARAM|CONTRACT> candidates the gate refused (V268-39)`). The gate promotes only on a pass.

- [ ] **Step 6: Commit the batch (gate step 2)**

First line `test(v268): parametrise <n> test groups in <suite> (V268-39)` (PARAM) or `test(v268): <n> shared contracts in <suite> (V268-39)` (CONTRACT), a blank line, the commit lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/select_tests.py scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-<suite>-<param|contract>-<k>.txt
echo "V268-39 <suite> <PARAM|CONTRACT> batch <k>: merged <m> groups (-<r> functions), kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/`, `tests/scout/fixtures/` or `tests/edge/pullback_frames.py`.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python scripts/dev/test_audit.py analyse scout edge excursion
python .test-audit/phase2_list.py PARAM scout edge excursion
python .test-audit/phase2_list.py CONTRACT scout edge excursion
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 candidate(s)` everywhere; `--check` exits 0 (a `MISSING` id: restore the test from the last commit that had it and report). Under `## Results` → `### Phase 2 — batches` (add the heading, `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` and `|---|---|---|---|---|---|---|---|` if absent), append one row per suite and bucket that had candidates, e.g. `| V268-39 | scout | PARAM | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |`; below the table one line per new contract module (`` `tests/_contracts/<feature>_contract.py` — <n> implementations, registry `<dotted name>` or "none" ``) and `V268-39 invariant-like keeps: <ids or "none">`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 strategy group PARAM + CONTRACT results (V268-39)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-39b: Strategy group: DUP/SUBSUMED + fixtures (split from V268-39)

**Model:** sonnet — each deletion is decided by reading two tests against fixed rules and proven by the mutation spot-check and the gate; each fixture move follows fixed shadowing and imported-name checks.

The group: suites `scout` = `tests/scout/` (data `fixtures/` never edited), `edge` = `tests/edge/` (helper `pullback_frames.py` never edited), `excursion` = `tests/excursion/`; none has a `conftest.py`. Edge and excursion tests decide what a bar or a minute knew: equal footprints can still pin different cut-off points. Imported test modules: `tests/scout/test_book_autopsy.py` (by `tests/scripts/`), `test_export_script.py`, `test_reconcile_layer1_run.py`, `test_reconcile_records.py`, `test_reconcile_table.py`.

**Files:**
- Modify: the test files under `tests/scout/`, `tests/edge/` and `tests/excursion/` holding `DUP`/`SUBSUMED` candidates and the files whose fixture copies move
- Create or modify: `tests/scout/conftest.py`, `tests/edge/conftest.py`, `tests/excursion/conftest.py` (each new, only if Step 4 moves a group there)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every DUP/SUBSUMED candidate not deleted, reason each)
- Modify: `tests/suites.toml` (only if a deleted file leaves a path matching nothing; not expected)
- Modify: `scripts/dev/select_tests.py` (only when a deleted file is named in a `DATA_READERS` row)
- Modify: `scripts/dev/complexity_baseline.json` (only when `complexity_gate.py --update` rewrites it)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 2 — batches`)
- Local only (gitignored): `.test-audit/phase2_list.py`, `.test-audit/fixture_scan.py`, `.test-audit/msg-<suite>-<dup|fixtures>-<k>.txt`

**Interfaces:**
- Consumes: CLI `mutate <deleted> <survivor> --suite <suite>` (V268-12b: `PASS|FAIL|UNPROVABLE: counting=n killed=m`, exit 0/1/2); `report.load_analysis` (V268-9); `shapes.records_for_file(path, repo)` (V268-2); `protect.load_keep()`, `protect.protection_reason(nodeid, markers, keep)` (V268-1); CLI `analyse`, `collect --force`, `skips`, `gate ... --promote`, `inventory --check`; the working `.test-audit/` state V268-39 promoted.
- Produces: `scout`, `edge`, `excursion` with no `DUP`/`SUBSUMED` candidate outside `[keep]`; shared fixtures in the group's `conftest.py` files; promoted `.test-audit/` state; rows in `### Phase 2 — batches`.

Order: Step 1; suite by suite (`scout`, then `edge`, then `excursion`), Step 2 → 3 → 5 → 6 per DUP batch, then per SUBSUMED batch; then Step 4 → 5 → 6 per fixture batch; then Step 7.

- [ ] **Step 1: Check the preconditions and write the list helper**

```bash
grep -n "V268-39 " .superpowers/sdd/progress.md | tail -n 3
python scripts/dev/test_audit.py inventory --check
```

Expected: V268-39 finished (its Results commit, or its `no candidates` lines); `--check` exits 0. Otherwise stop and report (bucket order).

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
python scripts/dev/test_audit.py analyse scout edge excursion
python .test-audit/phase2_list.py DUP scout edge excursion
python .test-audit/phase2_list.py SUBSUMED scout edge excursion
```

Expected: one `==` line per suite and bucket. A suite marked `STALE`: dispatch the `test-runner` agent with `cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect <suite> --force && python scripts/dev/test_audit.py skips <suite>`, then re-run the commands (a stale coverage file makes `mutate` read the wrong footprint). A suite whose `skips` has `local` ≠ `ci` reaches the local Postgres: run `/replicate-prod-db` once before that suite's the first `mutate`. A suite and bucket at `0 candidate(s)`: append `V268-39b <suite> <DUP|SUBSUMED>: no candidates` to `.superpowers/sdd/progress.md` and skip it. Note each suite's `functions` number.


- [ ] **Step 2: DUP/SUBSUMED — decide each pair of one batch, prove it, delete**

Refresh first: `python scripts/dev/test_audit.py analyse <suite>` then `python .test-audit/phase2_list.py <DUP|SUBSUMED> <suite>`. `DUP` batches come first, then `SUBSUMED`; take the first (up to) 10 candidates, skipping one whose survivor this batch already deletes. Read both tests of every pair. A `DUP` candidate shares its survivor's footprint, inputs and asserted outcomes; a `SUBSUMED` candidate covers a strict subset of its survivor's footprint with the same inputs, and the survivor asserts every one of its outcomes. For each deleted id `D` and survivor `S`:

1. **Imported-name check**: `git grep -n -w "<D's function name>" -- tests ':!<D's file>'`. A hit importing it: keep `D`, `[keep]` `"dup: imported by <importing file>"`. Keep also an invariant-like `D` (this part's header).
2. **Cut-off check.** In `edge` and `excursion`, when `D` and `S` evaluate at different bars or minutes (a different `as_of`, exit time, frame slice or session), they pin different cut-off points even with equal footprints: keep `D`, `[keep]` `"dup: different cut-off (<D's>) than survivor"`. A long-side test is never deleted in favour of a short-side survivor (or the reverse): `"dup: other side"`.
3. **DUP: keep the stronger copy.** Count each test's distinct `assert` statements; when `D` has more than `S`, swap them (re-run the checks above on the new `D`); a tie keeps the tool's choice. Copy every assertion only `D` has into `S`, adapted to `S`'s names; `python -m pytest -o addopts= -p no:cacheprovider -q "<S>"` must pass.
4. **SUBSUMED: same outcome, or keep.** `S` must assert the same thing on the same value (same call, same expected literal or tolerance). A weaker form (`verdict is not None` against the exact verdict, `len(rows) > 0` against exact rows, `mfe > 0` against the exact excursion, a column-set check against the column order) keeps `D`: `[keep]` `"subsumed: survivor asserts a weaker form; narrow test gives the precise failure"`.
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

Run `python .test-audit/fixture_scan.py tests/scout tests/edge tests/excursion`. No group: append `V268-39b fixtures: no candidates` to `.superpowers/sdd/progress.md` and go to Step 7. A group with `narrowest tests` spans several directories: per this part's header, only the copies of one directory holding 3 or more move (into that directory's `conftest.py`); the rest are `not moved: narrowest is tests/ root`. A batch is one target `conftest.py` with up to 5 groups, most files first. Read every copy; for each group:

1. **Imported-name check** per copy (`git grep -n -w "<copy name>" -- tests ':!<copy file>'`): an imported copy stays; with fewer than 3 movable copies left the group is `not moved: imported by <importing file>`.
2. **Shadowing check.** Target name: the most common name in the group (a helper's factory fixture drops the leading `_`: `_closed_book` → `closed_book`). `git grep -n -E "def <target>\b" -- tests/conftest.py <target dir>` and `git grep -l -w "<target>" -- <target dir>`: the name must not be in `tests/conftest.py` (root fixtures `uptrend_df`, `downtrend_df`, `flat_df`, `market_df`, `restore_root_logging`, `no_short_interest_queue`), and no file outside the group may already use it (it would now resolve to the new fixture); otherwise pick a descriptive name and re-check.
3. **Fixture group**: put one copy into `<target dir>/conftest.py` under the target name (create the file with the docstring `"""Shared fixtures for <target dir>/ (v268: moved from test files)."""` and `import pytest`), with a docstring line `(v268: moved from <n> test files)` and the imports it needs. Delete every copy; rename the parameter in tests that requested another name.
4. **Helper group** (plain function): move it into the conftest as a private function plus a factory fixture `@pytest.fixture def <target>(): return _<helper>` (docstring `Factory (v268: moved from <files>).`); in each file delete the copy, add `<target>` to the parameters of every test or fixture calling it, and call `<target>(...)`. A helper used at import time (a `parametrize` list, a module constant) or from `setup_method` cannot take a fixture: `not moved: import-time use`.
5. Remove imports a file no longer uses; `python -m py_compile <target dir>/conftest.py`; `python scripts/dev/testrun.py file <each edited file>`: `0 failed`, `0 xfailed`. Then `python scripts/dev/complexity_gate.py --update` and `python scripts/dev/complexity_gate.py` (both exit 0).

One line per group into `.test-audit/msg-<suite>-fixtures-<k>.txt`: `fixture <target> -> <target dir>/conftest.py (from <file>, <file>, <file>)`.

- [ ] **Step 5: Gate the batch (gate steps 1, 4, 5)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate <suite> --before .test-audit/<suite>.coverage --promote
```

`<suite>` being the batch's suite (`tests/scout/` → `scout`, `tests/edge/` → `edge`, `tests/excursion/` → `excursion`); ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line. Then, yourself: `python scripts/dev/testrun.py suite <suite>`, `python scripts/dev/testrun.py suites`, `python scripts/dev/testrun.py file tests/dev/test_suites.py` (plus `tests/dev/test_select_tests.py` when `select_tests.py` changed). Expected: `GATE PASS`; the suite `0 failed`, `0 xfailed`; its function count lower by the deleted tests (DUP/SUBSUMED) or unchanged (fixtures; a rising skip count would show a fixture failing to set up).

**On any failure**: `git checkout HEAD -- <every path this batch edited or deleted>` (and `git clean -f <each conftest.py this batch created>`); DUP/SUBSUMED: the pair's `D` into `[keep]` with `"gate: <first failing message>"`, the other pairs redone (their `mutate` verdicts stand), and if none remain commit only the `[keep]` lines (`test(v268): keep <suite> DUP/SUBSUMED candidates the gate refused (V268-39b)`); fixtures: the group noted `not moved: gate <first failing message>`, the rest redone.

- [ ] **Step 6: Commit the batch (gate step 2)**

First line `test(v268): drop <n> duplicate/subsumed tests in <suite> (V268-39b)` or `test(v268): share <n> fixtures in <target dir>/conftest.py (V268-39b)`, a blank line, the batch's lines, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/select_tests.py scripts/dev/complexity_baseline.json
git commit -F .test-audit/msg-<suite>-<dup|fixtures>-<k>.txt
echo "V268-39b <suite> <DUP|SUBSUMED|fixtures> batch <k>: deleted/moved <m>, kept/not moved <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `swingbot/`, `bot.py`, `admin_ui.py`, `.test-audit/`, `tests/scout/fixtures/` or `tests/edge/pullback_frames.py`.

- [ ] **Step 7: Record the task in `## Results`**

```bash
python scripts/dev/test_audit.py analyse scout edge excursion
python .test-audit/phase2_list.py DUP scout edge excursion
python .test-audit/phase2_list.py SUBSUMED scout edge excursion
python .test-audit/fixture_scan.py tests/scout tests/edge tests/excursion
python scripts/dev/test_audit.py inventory --check
```

Expected: `0 candidate(s)` everywhere; only `not moved` fixture groups remain; `--check` exits 0. Under `## Results` → `### Phase 2 — batches` (add the heading, `| task | suite | bucket | batches | functions before → after | merged / deleted | kept | first..last commit |` and `|---|---|---|---|---|---|---|---|` if absent), append one row per suite and bucket that had work, e.g. `| V268-39b | scout | DUP | <b> | <before> → <after> | <m> | <q> | <hash>..<hash> |` and `| V268-39b | scout | fixtures | <b> | unchanged | <m> groups moved | <q> not moved | <hash>..<hash> |`; below the table `V268-39b mutate verdicts: <p> PASS, <f> FAIL, <u> UNPROVABLE` and one line per group not moved: `V268-39b not moved: <name> (<files>) — <reason>`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 2 strategy group DUP/SUBSUMED + fixtures results (V268-39b)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

