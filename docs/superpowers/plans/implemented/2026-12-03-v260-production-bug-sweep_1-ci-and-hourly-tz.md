# v260 — Production bug sweep, part 1: CI database tests and hourly time zones

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v260-production-bug-sweep-design.md](../specs/2026-12-02-v260-production-bug-sweep-design.md)
**Index:** [2026-12-03-v260-production-bug-sweep_0-index.md](2026-12-03-v260-production-bug-sweep_0-index.md) — Global Constraints, Contracts, Parallelisation and Handoff live there and bind every task below.

Tasks V260-1..V260-6: B6 (CI runs the database suites, a JUnit skip guard,
the first branch run's exposed failures) and B1 (the `tz_index` helper, the
UTC readers, the UTC intraday writers with one `_align_tz`, and the repair
script for files already on disk).

Facts the pack did not carry, checked at plan time (pandas 2.3.3):
`read_csv(index_col=0, parse_dates=True)` on a file mixing `-04:00` and
`-05:00` returns a plain object `Index` with no warning; a file with one
offset `-05:00` parses as `datetime64[ns, UTC-05:00]`; `+00:00` parses as
`datetime64[ns, UTC]`; a naive file parses as `datetime64[ns]`. The three
`_normalize_cached` consumers in the spec's table (`analyze._decision_session_date`,
`telemetry._last_bar_date`, `daily_delta._naive`) all read **daily** frames,
which B1 never converts, so none of them changes.

# Phase B6 — CI runs the database tests

### Task V260-1: CI runs the DB suites; JUnit DB-skip guard

**Model:** sonnet — a small new script plus workflow/CLI wiring against a fixed contract; no design left open.

**Files:**
- Create: `scripts/dev/ci_skip_guard.py`
- Create: `tests/dev/test_ci_skip_guard.py` (suite `dev-setup`)
- Modify: `scripts/dev/testrun.py` (`build_parser`, `run_pytest_profile`)
- Modify: `.github/workflows/deploy.yml` (`backend-test` job, lines 50-103)
- Modify: `tests/dev/test_ci_db_image.py` (append two tests after `test_every_backend_suite_runs_the_test_database`, line 52)

**Interfaces:**
- Consumes: nothing from earlier tasks. `tests/db/conftest.py:_connect_or_skip` (lines 80-101) skips with `f"test database unreachable at {url}: {exc}..."`; `scripts/dev/swing_db.py:local_url` returns `TEST_DATABASE_URL` when it is set and the database is the test database.
- Produces (index § Contracts, final):
  - `ci_skip_guard.DB_SKIP_MARKER = "test database unreachable"`, `ci_skip_guard.THRESHOLD = 0.05`
  - `ci_skip_guard.db_skip_counts(junit_path: str) -> tuple[int, int]` — `(database skips, total tests)`
  - `ci_skip_guard.main(argv: list[str] | None = None) -> int`
  - `testrun.py --junitxml PATH` (every pytest mode; appended to pytest as `--junitxml=PATH`)

**Why.** `deploy.yml` starts `db-test` on `55432:5432` but nothing sets
`TEST_DATABASE_URL`, so `swing_db.local_url()` falls back to port 56789,
every DB test skips, and CI reports green. The guard makes that state red:
more than 5 % of a suite's tests skipped for "test database unreachable"
fails the job.

**Never print a database URL.** The skip message carries the URL; the
guard reads it only to match the marker and prints counts. The CI URL uses
the workflow's own throwaway service credentials (`swingbot`/`swingbot`),
not `.env`.

- [ ] **Step 1: Write the failing guard tests**

Create `tests/dev/test_ci_skip_guard.py`:

```python
"""v260 B6: the CI guard that fails a suite whose DB tests silently skipped."""
import importlib.util
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "ci_skip_guard", REPO / "scripts" / "dev" / "ci_skip_guard.py")
guard = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(guard)

SECRET_URL = "postgresql+psycopg://user:hunter2@127.0.0.1:56789/swingbot_test"
DB_SKIP = f"test database unreachable at {SECRET_URL}: connection refused"


def _case(i: int, skip: str | None = None, in_text: bool = False) -> str:
    if skip is None:
        return f'<testcase classname="tests.t" name="test_{i}" time="0.01"/>'
    if in_text:
        return (f'<testcase classname="tests.t" name="test_{i}">'
                f'<skipped type="pytest.skip">{skip}</skipped></testcase>')
    return (f'<testcase classname="tests.t" name="test_{i}">'
            f'<skipped type="pytest.skip" message="{skip}"/></testcase>')


def _report(tmp_path, cases: list[str]) -> str:
    xml = ('<?xml version="1.0" encoding="utf-8"?><testsuites>'
           f'<testsuite name="pytest" tests="{len(cases)}">{"".join(cases)}</testsuite></testsuites>')
    path = tmp_path / "junit.xml"
    path.write_text(xml, encoding="utf-8")
    return str(path)


def test_constants_are_the_contract():
    assert guard.DB_SKIP_MARKER == "test database unreachable"
    assert guard.THRESHOLD == 0.05


def test_counts_database_skips_and_every_testcase(tmp_path):
    cases = ([_case(i) for i in range(17)]
             + [_case(17, DB_SKIP), _case(18, DB_SKIP, in_text=True), _case(19, "needs yaml")])
    assert guard.db_skip_counts(_report(tmp_path, cases)) == (2, 20)


def test_over_five_percent_database_skips_fails(tmp_path):
    cases = [_case(i) for i in range(18)] + [_case(18, DB_SKIP), _case(19, DB_SKIP)]  # 10 %
    assert guard.main([_report(tmp_path, cases), "--suite", "storage"]) == 1


def test_exactly_five_percent_passes(tmp_path):
    cases = [_case(i) for i in range(19)] + [_case(19, DB_SKIP)]  # 1 / 20 == 5 %
    assert guard.main([_report(tmp_path, cases)]) == 0


def test_non_database_skips_never_count(tmp_path):
    cases = [_case(i) for i in range(5)] + [_case(i, "optional dependency missing") for i in range(5, 20)]
    assert guard.db_skip_counts(_report(tmp_path, cases)) == (0, 20)
    assert guard.main([_report(tmp_path, cases)]) == 0


def test_an_empty_report_passes(tmp_path):
    assert guard.db_skip_counts(_report(tmp_path, [])) == (0, 0)
    assert guard.main([_report(tmp_path, [])]) == 0


def test_a_missing_report_is_an_error_not_a_pass(tmp_path):
    assert guard.main([str(tmp_path / "absent.xml")]) == 2


def test_output_is_counts_only_and_never_the_url(tmp_path, capsys):
    guard.main([_report(tmp_path, [_case(0, DB_SKIP), _case(1)]), "--suite", "storage"])
    out = capsys.readouterr()
    text = out.out + out.err
    assert "suite=storage" in text and "db_skips=1" in text and "total=2" in text
    assert "hunter2" not in text and "56789" not in text and "postgresql" not in text


def _testrun(monkeypatch):
    sys.path.insert(0, str(REPO / "scripts" / "dev"))
    import testrun

    seen: dict = {}

    def fake_run(pytest_args):
        seen["args"] = pytest_args
        return {}, [], 0.0, 0

    monkeypatch.setattr(testrun, "db_preflight", lambda: None)
    monkeypatch.setattr(testrun, "run", fake_run)
    monkeypatch.setattr(testrun, "report", lambda *a, **k: 0)
    return testrun, seen


def test_testrun_passes_junitxml_through_to_pytest(monkeypatch):
    testrun, seen = _testrun(monkeypatch)
    args = testrun.build_parser().parse_args(["file", "tests/dev/x.py", "--junitxml", "out.xml"])
    assert testrun.run_pytest_profile(args) == 0
    assert seen["args"][-1] == "--junitxml=out.xml"


def test_testrun_without_junitxml_adds_nothing(monkeypatch):
    testrun, seen = _testrun(monkeypatch)
    testrun.run_pytest_profile(testrun.build_parser().parse_args(["file", "tests/dev/x.py"]))
    assert not any(a.startswith("--junitxml") for a in seen["args"])
```

- [ ] **Step 2: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_ci_skip_guard.py`
Expected: collection error — `scripts/dev/ci_skip_guard.py` does not exist.

- [ ] **Step 3: Implement `scripts/dev/ci_skip_guard.py`**

Stdlib only (`argparse`, `sys`, `xml.etree.ElementTree`). Module docstring:
why it exists (B6: a CI run where every DB test skipped reported green).

- `db_skip_counts(junit_path: str) -> tuple[int, int]` — `ElementTree.parse`;
  `total = len(list(root.iter("testcase")))`; a testcase counts as a
  database skip when any `<skipped>` child has `DB_SKIP_MARKER` in
  `(el.get("message") or "") + (el.text or "")`.
- `main(argv=None) -> int` — positional `junit`, optional `--suite`
  (default `"?"`). A missing file (`OSError`) or `ElementTree.ParseError`
  prints `ci_skip_guard: suite=<suite> no readable JUnit report` to stderr
  and returns 2. Otherwise print exactly one stdout line,
  `ci_skip_guard: suite=<suite> db_skips=<n> total=<m> (<pct:.1f>%) threshold 5%`,
  and return `1` when `total and n / total > THRESHOLD`, else `0`. On a
  failure add one stderr line: `TEST_DATABASE_URL is not reaching the
  db-test service` (the name, never a value).
- `if __name__ == "__main__": sys.exit(main())`.

- [ ] **Step 4: Wire `testrun.py`**

In `build_parser()` add
`ap.add_argument("--junitxml", metavar="PATH", help="write pytest's JUnit XML report here (CI's DB skip guard reads it)")`.
In `run_pytest_profile`, build the pytest args once
(`pytest_args = build_args(profile, args.target, targets)`), append
`f"--junitxml={args.junitxml}"` when `args.junitxml` is set, and pass
`pytest_args` to `run(...)`. If that takes `run_pytest_profile` to 15, move
the assembly into `_pytest_args(profile, args, targets) -> list[str]`.

- [ ] **Step 5: Run the guard tests**

Run: `python scripts/dev/testrun.py file tests/dev/test_ci_skip_guard.py`
Expected: `10 passed`, 0 failed.

- [ ] **Step 6: Write the failing workflow tests**

Append to `tests/dev/test_ci_db_image.py`:

```python
def test_backend_tests_reach_the_db_test_service():
    """v260 B6: without this every DB test skipped in CI and the job stayed green."""
    job = _load("deploy.yml")["jobs"]["backend-test"]
    assert job["env"]["TEST_DATABASE_URL"] == (
        "postgresql+psycopg://swingbot:swingbot@127.0.0.1:55432/swingbot_test")
    assert job["services"]["db-test"]["ports"] == ["55432:5432"]


def test_backend_tests_write_junit_and_run_the_skip_guard():
    steps = _load("deploy.yml")["jobs"]["backend-test"]["steps"]
    by_name = {step.get("name", ""): step for step in steps}
    test_step = by_name["Test suite (${{ matrix.suite }})"]
    assert '--junitxml "junit-${{ matrix.suite }}.xml"' in test_step["run"]
    guard = by_name["DB skip guard (${{ matrix.suite }})"]
    assert guard["if"] == "success() || failure()"
    assert guard["run"] == ("python scripts/dev/ci_skip_guard.py "
                            "junit-${{ matrix.suite }}.xml --suite ${{ matrix.suite }}")
    assert steps.index(guard) == steps.index(test_step) + 1
```

Run: `python scripts/dev/testrun.py file tests/dev/test_ci_db_image.py`
Expected: the two new tests FAIL (`KeyError: 'env'`).

- [ ] **Step 7: Wire `deploy.yml` `backend-test`**

Add a job-level block directly under `timeout-minutes: 20`:

```yaml
    # v260 B6: point the tests at the db-test service below. Without it
    # swing_db.local_url() fell back to port 56789 and every DB test skipped.
    # Throwaway service credentials, not .env.
    env:
      TEST_DATABASE_URL: postgresql+psycopg://swingbot:swingbot@127.0.0.1:55432/swingbot_test
```

Replace the test step's `run:` and add the guard step right after it:

```yaml
      - name: Test suite (${{ matrix.suite }})
        run: python scripts/dev/testrun.py suite ${{ matrix.suite }} --junitxml "junit-${{ matrix.suite }}.xml"

      # v260 B6: more than 5 % of the suite skipped for "test database
      # unreachable" means the DB tests did not run -- fail instead of green.
      - name: DB skip guard (${{ matrix.suite }})
        if: success() || failure()
        run: python scripts/dev/ci_skip_guard.py junit-${{ matrix.suite }}.xml --suite ${{ matrix.suite }}
```

The JUnit path is **quoted** on the `testrun.py` line (a deliberate
deviation from the index contract's unquoted text, same command):
`tests/dev/test_testrun_ci_invocations.py` shlex-splits every `testrun.py`
command in this file and parses it with `build_parser()`; unquoted,
`junit-${{ matrix.suite }}.xml` splits into three tokens and argparse
rejects the two spares. GitHub substitutes the expression before the shell
runs, so the quotes cost nothing.

- [ ] **Step 8: Run every dev-setup test that reads the workflow or the CLI**

Run: `python scripts/dev/testrun.py file tests/dev/test_ci_db_image.py tests/dev/test_ci_skip_guard.py tests/dev/test_testrun_ci_invocations.py tests/dev/test_testrun_db_preflight.py`
Expected: all pass, 0 failed (`test_every_ci_testrun_invocation_parses` covers the new quoted line).

- [ ] **Step 9: Complexity check**

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 10: Commit**

```bash
git add scripts/dev/ci_skip_guard.py tests/dev/test_ci_skip_guard.py scripts/dev/testrun.py .github/workflows/deploy.yml tests/dev/test_ci_db_image.py
git commit -m "ci(v260): run DB suites against db-test and fail on a DB-skip rate over 5%"
```

### Task V260-2: First branch CI run: fix exposed DB-test failures (stop above 15)

**Model:** opus — triaging an unknown set of newly-running DB tests means telling a wrong test from wrong code, and the 15-failure / design-decision bound is a judgement call.

**Files:**
- Modify: whichever tests or code the run shows failing — one commit per cause, named in the commit message
- Modify: `docs/superpowers/plans/2026-12-03-v260-production-bug-sweep_0-index.md` (`## Handoff`: append the failure list; this is the one index edit a task makes)

**Interfaces:**
- Consumes: V260-1's `backend-test` env, `--junitxml` step and `DB skip guard` step; `ci_skip_guard.main` output line `ci_skip_guard: suite=<s> db_skips=<n> total=<m> (...)`.
- Produces: nothing a later task imports. Its outcome gates B1-B5: the plan continues to V260-3 only when the branch's CI run is green **and** the guard prints `db_skips=0` for the DB-heavy suites.

**Why.** The spec's proof for B6 is the branch's own first CI run: DB
suites must report passes, not skips. Enabling the database exposes tests
that have been skipping in CI since v116; the spec bounds the clean-up:
**more than 15 exposed failures, or any one needing a design decision,
stops the plan** and the partner decides whether to split them into a
follow-up plan. `main` never goes red for this — the branch merges only
once its own run is green.

`deploy.yml` triggers on `push` to `main` and on `workflow_dispatch`; every
publish/hold/cleanup/deploy job is gated on `refs/heads/main`, so a
dispatch on the plan branch runs the tests and builds but never deploys
(index § Handoff, "CI on a branch").

- [ ] **Step 1: Push the branch and dispatch the workflow on it**

From the plan's worktree (V260-1 committed):

```bash
BRANCH=$(git rev-parse --abbrev-ref HEAD)
git push -u origin "$BRANCH"
gh workflow run deploy.yml --ref "$BRANCH"
sleep 5   # the dispatch needs a moment to register; use Monitor if the hook blocks sleep
RUN=$(gh run list --workflow deploy.yml --branch "$BRANCH" --event workflow_dispatch --limit 1 --json databaseId --jq '.[0].databaseId')
echo "run $RUN"
```

Expected: a run id prints. (`--jq` is gh's built-in filter; jq itself is not installed and not needed.)

- [ ] **Step 2: Wait for the run, in the background**

Run with `run_in_background: true`:

```bash
gh run watch "$RUN" --exit-status --interval 60 > /dev/null; echo "exit=$?"
```

Do not poll; the background command re-invokes you when it exits.

- [ ] **Step 3: Read the verdict per suite (counts only)**

```bash
gh run view "$RUN" --json jobs --jq '.jobs[] | select(.name | startswith("backend-test")) | "\(.name) \(.conclusion)"'
gh run view "$RUN" --log | grep -E "ci_skip_guard: suite=| (passed|failed)[ ,]" | sed -E 's/^[^\t]*\t[^\t]*\t//'
```

Expected on success: every `backend-test (<suite>)` is `success`, and
every `ci_skip_guard:` line shows `db_skips=0`; `storage` and the other
suites holding `tests/db/` now show their DB tests in `passed`.
**Never paste a raw log section containing a skip message into the plan or
a commit** — the guard line is counts only, the skip text is not.

- [ ] **Step 4: List the failures**

For each red leg:

```bash
gh run view "$RUN" --log-failed | grep -E "^.*(FAILED|ERROR) tests/" | sed -E 's/.*((FAILED|ERROR) tests\/[^ ]+).*/\1/' | sort -u
```

(or download `pytest-log-<suite>` with `gh run download "$RUN" -n pytest-log-<suite>`
and read its `FAILED`/`ERROR` lines). Count distinct failing test node ids
across all suites.

- [ ] **Step 5: Apply the bound — stop or continue**

- **0 failures and every guard at `db_skips=0`:** go to Step 8.
- **More than 15 failing tests, or any failure whose fix needs a design
  decision** (a store's schema or semantics, a behaviour the spec does not
  settle, a fix that would change production data): **stop the plan here**.
  Write the list (Step 8 format) into `## Handoff`, commit it, and ask the
  partner with `AskUserQuestion`: options "Split the exposed failures into a
  follow-up plan and continue v260 at V260-3 (Recommended)", "Fix them all
  in v260 before V260-3", "Stop v260 until the partner reviews". Do not
  start V260-3 before the answer.
- **1-15 failures, none needing a design decision:** Steps 6-7 per cause.

- [ ] **Step 6: Reproduce each failure locally, then fix it (one cause per commit)**

Run `/replicate-prod-db` first (this task's tests reach Postgres), then
against the shared `swing-db` container on port 56789 — never a per-task
container:

```bash
python scripts/dev/testrun.py file tests/db/<failing_file>.py
```

Expected: the same failure as CI. If it passes locally, the difference is
the CI service (fresh `swingbot_test`, `postgres:18-alpine`, superuser
`swingbot`, no replica data): reproduce by pointing `TEST_DATABASE_URL` at
an empty database in the same `swing-db` container — never printing the URL.

Decide per failure: **the test is wrong** (stale expectation, order
dependence, a fixture relying on replica rows) → correct the test; **the
code is wrong** → write or tighten the test that pins the right behaviour
first, watch it fail, then fix the code. **Never delete a test, never add
`skip`/`xfail`.** Each fix keeps touched functions under complexity 15 and
adds no unswallowed `except Exception`.

- [ ] **Step 7: Verify and commit each fix on its own**

```bash
python scripts/dev/testrun.py file <the test file(s) of this cause>
git add <exact files of this cause>
git commit -m "fix(v260): <test node or area> -- <cause in one clause>"
```

Expected: the file passes, 0 failed, 0 xfailed. Then push and re-dispatch
(Steps 1-3 with the new run id) until every leg is green and every guard
prints `db_skips=0`. A fix that touches a test outside `tests/db/` runs that
file too.

- [ ] **Step 8: Record the outcome in the index `## Handoff`**

Append under the index's `## Handoff` (after its last bullet):

```markdown
- **V260-2 first branch CI run (<run id>, <date>).** <N> DB tests newly ran;
  <F> failed. Guard: `db_skips=0` on every suite. Fixed:
  | Test | Cause | Commit |
  |---|---|---|
  | `tests/db/test_x.py::test_y` | <one clause> | <short sha> |
  (or "none: every DB suite green on its first run")
```

```bash
git add docs/superpowers/plans/2026-12-03-v260-production-bug-sweep_0-index.md
git commit -m "docs(v260): record the first branch CI run's DB-test outcome"
git push
```

Expected: the branch's latest run is green; V260-3 may start.

# Phase B1 — hourly frames that span a DST change

### Task V260-3: `tz_index` helper

**Model:** sonnet — one small pure-pandas module with a fully pinned contract and table-like tests.

**Files:**
- Create: `swingbot/core/marketdata/tz_index.py`
- Create: `tests/marketdata/test_tz_index.py` (suite `market-data`)

**Interfaces:**
- Consumes: nothing.
- Produces (index § Contracts, final; pandas only, **no `swingbot` imports**):
  - `to_utc_index(index) -> pd.DatetimeIndex` — tz-aware UTC; any offsets (single, mixed, object dtype of tz-aware datetimes, strings) via `pd.to_datetime(index, utc=True)`; a naive input is localised as UTC. Keeps `index.name`.
  - `to_naive_utc(index) -> pd.DatetimeIndex` — `to_utc_index(index).tz_localize(None)`.
  - `COARSE_INTERVALS = frozenset({"daily", "weekly", "monthly", "1d", "1wk", "1mo"})`
  - `is_intraday(interval: str) -> bool` — `str(interval).strip().lower() not in COARSE_INTERVALS`.
  - `utc_for_write(df: pd.DataFrame, interval: str) -> pd.DataFrame` — `df` itself when `df` is None/empty or `not is_intraday(interval)`; else a copy whose `index = to_utc_index(df.index)`, `index.name` kept.

**Why.** The root `market_data/` intraday cache is a UTC store (spec § B1,
panel 2026-12-02); yfinance frames arrive in New York offsets and merges
kept them, so one hourly file mixes `-04:00` and `-05:00` since
2026-11-01. One helper gives readers, writers and the repair script the
same parse. `adjustments._as_datetime_index` keeps its own behaviour
(returns `like`'s timezone when `like` is tz-aware) and is not rewritten.

- [ ] **Step 1: Write the failing tests**

Create `tests/marketdata/test_tz_index.py`:

```python
"""v260 B1: one UTC parse for the intraday market_data cache."""
import io
from pathlib import Path

import pandas as pd
import pytest

from swingbot.core.marketdata import tz_index
from swingbot.core.marketdata.adjustments import _as_datetime_index
from swingbot.core.marketdata.tz_index import (
    COARSE_INTERVALS, is_intraday, to_naive_utc, to_utc_index, utc_for_write,
)

MIXED_CSV = ("Datetime,Open,High,Low,Close,Volume\n"
             "2026-10-30 09:30:00-04:00,1,1,1,1,10\n"
             "2026-11-02 09:30:00-05:00,2,2,2,2,20\n")
UTC_EXPECTED = pd.DatetimeIndex(["2026-10-30 13:30", "2026-11-02 14:30"], tz="UTC", name="Datetime")


def _read(text: str) -> pd.DataFrame:
    return pd.read_csv(io.StringIO(text), index_col=0, parse_dates=True)


def test_mixed_offsets_from_read_csv_become_utc():
    raw = _read(MIXED_CSV)
    assert not isinstance(raw.index, pd.DatetimeIndex)        # the shape that used to raise
    assert to_utc_index(raw.index).equals(UTC_EXPECTED)
    assert to_utc_index(raw.index).name == "Datetime"


def test_offset_strings_and_a_single_offset_become_utc():
    strings = pd.Index(["2026-11-02 09:30:00-05:00", "2026-11-02 10:30:00-05:00"])
    assert list(to_utc_index(strings).strftime("%H:%M")) == ["14:30", "15:30"]
    single = pd.DatetimeIndex(["2026-11-02 09:30"]).tz_localize("America/New_York")
    assert str(to_utc_index(single).tz) == "UTC"
    assert to_utc_index(single)[0] == pd.Timestamp("2026-11-02 14:30", tz="UTC")


def test_naive_input_is_read_as_utc_and_utc_passes_through():
    naive = pd.DatetimeIndex(["2026-11-02 14:30"])
    assert to_utc_index(naive)[0] == pd.Timestamp("2026-11-02 14:30", tz="UTC")
    assert to_utc_index(UTC_EXPECTED).equals(UTC_EXPECTED)


def test_an_empty_index_stays_empty():
    out = to_utc_index(pd.DatetimeIndex([]))
    assert len(out) == 0 and str(out.tz) == "UTC"


def test_to_naive_utc_drops_the_zone_after_converting():
    out = to_naive_utc(_read(MIXED_CSV).index)
    assert out.tz is None
    assert list(out.strftime("%Y-%m-%d %H:%M")) == ["2026-10-30 13:30", "2026-11-02 14:30"]


@pytest.mark.parametrize("interval", ["hourly", "1h", "60m", "5min", "15m", "90min", "1min"])
def test_intraday_intervals(interval):
    assert is_intraday(interval)


@pytest.mark.parametrize("interval", ["daily", "1d", "weekly", "1wk", "monthly", "1mo", " Daily "])
def test_coarse_intervals(interval):
    assert not is_intraday(interval)


def test_coarse_set_is_the_contract():
    assert COARSE_INTERVALS == frozenset({"daily", "weekly", "monthly", "1d", "1wk", "1mo"})


def test_utc_for_write_converts_intraday_and_leaves_the_input_alone():
    ny = pd.DatetimeIndex(["2026-10-30 09:30", "2026-11-02 09:30"], name="Datetime").tz_localize("America/New_York")
    frame = pd.DataFrame({"Close": [1.0, 2.0]}, index=ny)
    out = utc_for_write(frame, "hourly")
    assert out is not frame
    assert out.index.equals(UTC_EXPECTED) and out.index.name == "Datetime"
    assert str(frame.index.tz) == "America/New_York"


def test_utc_for_write_never_touches_coarse_or_empty_frames():
    aware_daily = pd.DataFrame({"Close": [1.0]},
                               index=pd.DatetimeIndex(["2026-11-02"]).tz_localize("America/New_York"))
    assert utc_for_write(aware_daily, "daily") is aware_daily
    empty = pd.DataFrame()
    assert utc_for_write(empty, "hourly") is empty
    assert utc_for_write(None, "hourly") is None


def test_as_datetime_index_still_follows_an_aware_like():
    """Unchanged by v260: the merge input takes `like`'s zone when `like` is aware."""
    like = pd.DataFrame({"Close": [1.0]},
                        index=pd.DatetimeIndex(["2026-11-03 09:30"]).tz_localize("America/New_York"))
    out = _as_datetime_index(_read(MIXED_CSV), like)
    assert str(out.index.tz) == "America/New_York"
    assert out.index[0].strftime("%H:%M") == "09:30"


def test_the_helper_imports_no_swingbot_module():
    source = Path(tz_index.__file__).read_text(encoding="utf-8")
    assert "import swingbot" not in source and "from swingbot" not in source
```

- [ ] **Step 2: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_tz_index.py`
Expected: collection error — `ModuleNotFoundError: swingbot.core.marketdata.tz_index`.

- [ ] **Step 3: Implement `swingbot/core/marketdata/tz_index.py`**

Module docstring states the convention in two sentences: the root
`market_data/` intraday cache stores UTC (`+00:00`) rows and reads naive
stamps as UTC; daily, weekly and monthly frames stay naive and are never
converted (the separate v162 history store under `data/market_data/` keeps
naive New York and does not use this module). Then the five names above,
`from __future__ import annotations`, `import pandas as pd` only.
`to_utc_index` is `pd.DatetimeIndex(pd.to_datetime(index, utc=True), name=getattr(index, "name", None))`.

- [ ] **Step 4: Run the tests**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_tz_index.py`
Expected: `24 passed`, 0 failed.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/marketdata/tz_index.py tests/marketdata/test_tz_index.py
git commit -m "feat(v260): tz_index helper -- one UTC parse for the intraday cache"
```

### Task V260-4: Readers parse mixed offsets as UTC; consumer pins

**Model:** opus — changes the read path every intraday consumer depends on and rewrites two tests that pin the old (wrong) behaviour; a mistake shifts bars across sessions silently.

**Files:**
- Modify: `swingbot/core/marketdata/data_store.py` (imports at lines 38-44; `load_from_disk` lines 241-245; `_normalize_cached` lines 352-375)
- Modify: `tests/marketdata/test_archive_time_basis.py` (module docstring lines 1-9; tests at lines 95-107)
- Create: `tests/marketdata/test_hourly_dst_readers.py` (suite `market-data`)

**Interfaces:**
- Consumes (V260-3): `is_intraday(interval) -> bool`, `to_utc_index(index) -> DatetimeIndex`, `to_naive_utc(index) -> DatetimeIndex` from `swingbot.core.marketdata.tz_index`.
- Produces (index § Contracts):
  - `load_from_disk(ticker, interval, base_dir=DATA_DIR)` — signature unchanged. For `is_intraday(interval)`, an index that is not a `DatetimeIndex` or is tz-aware is returned as `to_utc_index(...)`; a naive intraday index and every daily/weekly/monthly frame come back exactly as `read_csv` gives them today.
  - `_normalize_cached(df, label)` — a non-`DatetimeIndex` or tz-aware index becomes `to_naive_utc(...)` (the UTC instant, never the wall clock); a truly unparseable index still goes through the existing `swallowed(log, "marketdata.load_normalized.index", ...)` branch and returns None.
  - New private helper `_utc_intraday(df: pd.DataFrame, interval: str) -> pd.DataFrame` in `data_store.py` (used only by `load_from_disk`).

**Why.** `_normalize_cached` called `pd.to_datetime(df.index)` without
`utc=True`, so a file mixing `-04:00` and `-05:00` (every yfinance-written
hourly file since 2026-11-01) was unusable, and `tz_localize(None)` read a
lone `-05:00` file as New York wall time instead of UTC. Raw
`load_from_disk` is read directly by `session_expiry` (through
`plan_manager._cached_hourly`, `plan_manager.py:450-453`) and by `mfe_mae`,
so it must hand them a real UTC `DatetimeIndex` too. Readers are fixed
before writers so a not-yet-repaired file reads correctly.

Consumers (spec table): `session_expiry._et_index`
(`swingbot/core/planning/session_expiry.py:63`) localises naive as UTC and
converts to New York — a UTC-aware index gives the same answer;
`mfe_mae._naive_index` (`swingbot/core/analytics/mfe_mae.py:91`) converts
aware to naive UTC — unchanged; `adjustments._as_datetime_index` returns a
real `DatetimeIndex` untouched. `analyze._decision_session_date`,
`telemetry._last_bar_date` and `daily_delta._naive` read **daily** frames
only, which this task leaves byte-for-byte as today, so none changes.

- [ ] **Step 1: Rewrite the two tests that pin the old behaviour**

In `tests/marketdata/test_archive_time_basis.py`, replace the last two
sentences of the module docstring ("They also pin the two traps ... stay
+00:00).") with:

```text
v260 B1 retired the two traps they also pinned: a file mixing offsets
now loads, and a single non-UTC offset reads as its UTC instant
(data_store._normalize_cached parses through tz_index). The archive is
still written +00:00; these tests pin that a stray offset no longer
corrupts it.
```

Replace `test_mixed_offsets_make_load_normalized_return_none` and
`test_a_single_non_utc_offset_is_read_as_local_wall_clock` (lines 95-107)
with — never delete without replacing:

```python
def test_mixed_offsets_load_as_their_utc_instants(tmp_path):
    dst_end = pd.Timestamp("2026-11-01", tz="UTC")
    base = _rewrite_offsets(tmp_path, lambda ts: "-04:00" if ts < dst_end else "-05:00")
    df = load_normalized("AAPL", "5min", base_dir=str(base))
    original = load_normalized("AAPL", "5min", base_dir=str(FIXTURES))
    assert df is not None
    assert df.index.tz is None
    assert df.index.equals(original.index)


def test_a_single_non_utc_offset_is_read_as_its_utc_instant(tmp_path):
    """v260: tz_localize(None) used to keep the wall clock (09:30); the UTC
    instant of the 09:30 ET open on 2026-11-03 is 14:30."""
    base = _rewrite_offsets(tmp_path, lambda ts: "-05:00")
    df = load_normalized("AAPL", "5min", base_dir=str(base))
    assert df is not None
    assert _session(df, "2026-11-03")[0].strftime("%H:%M") == "14:30"
```

- [ ] **Step 2: Write the failing reader and consumer tests**

Create `tests/marketdata/test_hourly_dst_readers.py`:

```python
"""v260 B1: hourly files spanning the 2026-11-01 DST change read as UTC."""
import warnings

import pandas as pd
import pytest

from swingbot.core.analytics.mfe_mae import _naive_index
from swingbot.core.marketdata import data_store
from swingbot.core.marketdata.data_store import _normalize_cached, load_from_disk, load_normalized
from swingbot.core.planning.session_expiry import _et_index

HEADER = "Datetime,Open,High,Low,Close,Volume\n"
DAYS = ("2026-10-30", "2026-11-02")          # Friday on -04:00, Monday on -05:00


def _ny_hours(day: str) -> pd.DatetimeIndex:
    return pd.date_range(f"{day} 09:30", periods=7, freq="h", tz="America/New_York")


def _write(base, interval: str, stamps: list[str], ticker: str = "AAPL") -> str:
    rows = "".join(f"{s},1,1,1,1,{i}\n" for i, s in enumerate(stamps))
    path = data_store.cache_path(ticker, interval, base_dir=str(base))
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(HEADER + rows)
    return path


def _mixed_hourly(base) -> str:
    stamps = [ts.isoformat(sep=" ") for day in DAYS for ts in _ny_hours(day)]
    return _write(base, "hourly", stamps)


@pytest.fixture(autouse=True)
def _fresh_memo():
    data_store.clear_normalized_frame_cache()
    yield
    data_store.clear_normalized_frame_cache()


def test_the_fixture_really_mixes_offsets(tmp_path):
    """Proof the fixture exercises the bug: a plain parse yields no DatetimeIndex."""
    raw = pd.read_csv(_mixed_hourly(tmp_path), index_col=0, parse_dates=True)
    assert not isinstance(raw.index, pd.DatetimeIndex)


def test_load_from_disk_reads_mixed_offsets_as_utc_without_warning(tmp_path):
    _mixed_hourly(tmp_path)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = load_from_disk("AAPL", "hourly", base_dir=str(tmp_path))
    assert isinstance(df.index, pd.DatetimeIndex) and str(df.index.tz) == "UTC"
    firsts = [df.index[df.index.normalize() == pd.Timestamp(d, tz="UTC")][0] for d in DAYS]
    assert [t.strftime("%H:%M") for t in firsts] == ["13:30", "14:30"]


def test_load_normalized_returns_naive_utc_for_a_mixed_file(tmp_path):
    _mixed_hourly(tmp_path)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = load_normalized("AAPL", "hourly", base_dir=str(tmp_path))
    assert df is not None and df.index.tz is None and len(df) == 14
    assert df.index[0] == pd.Timestamp("2026-10-30 13:30")
    assert df.index[7] == pd.Timestamp("2026-11-02 14:30")


def test_normalize_cached_parses_a_raw_mixed_frame(tmp_path):
    raw = pd.read_csv(_mixed_hourly(tmp_path), index_col=0, parse_dates=True)
    df = _normalize_cached(raw, "AAPL/hourly")
    assert df is not None and df.index.tz is None
    assert df.index[7] == pd.Timestamp("2026-11-02 14:30")


def test_normalize_cached_turns_a_single_offset_into_its_utc_instant():
    idx = _ny_hours("2026-11-02")
    raw = pd.DataFrame({c: 1.0 for c in ("Open", "High", "Low", "Close", "Volume")}, index=idx)
    assert _normalize_cached(raw, "AAPL/hourly").index[0] == pd.Timestamp("2026-11-02 14:30")


def test_normalize_cached_still_drops_an_unparseable_index():
    raw = pd.DataFrame({c: [1.0] for c in ("Open", "High", "Low", "Close", "Volume")},
                       index=pd.Index(["not a date"]))
    assert _normalize_cached(raw, "BAD/hourly") is None


def test_an_already_utc_file_reads_unchanged(tmp_path):
    stamps = [ts.tz_convert("UTC").isoformat(sep=" ") for ts in _ny_hours("2026-11-02")]
    path = _write(tmp_path, "hourly", stamps)
    plain = pd.read_csv(path, index_col=0, parse_dates=True)
    assert load_from_disk("AAPL", "hourly", base_dir=str(tmp_path)).equals(plain)


def test_a_naive_hourly_file_stays_naive(tmp_path):
    _write(tmp_path, "hourly", ["2026-11-02 14:30:00", "2026-11-02 15:30:00"])
    assert load_from_disk("AAPL", "hourly", base_dir=str(tmp_path)).index.tz is None


@pytest.mark.parametrize("stamps", [["2026-10-30", "2026-11-02"],
                                    ["2026-10-30 00:00:00-04:00", "2026-11-02 00:00:00-05:00"]])
def test_daily_files_are_returned_exactly_as_read_csv_gives_them(tmp_path, stamps):
    path = _write(tmp_path, "daily", stamps)
    plain = pd.read_csv(path, index_col=0, parse_dates=True)
    out = load_from_disk("AAPL", "daily", base_dir=str(tmp_path))
    assert out.equals(plain) and out.index.equals(plain.index)


def test_session_expiry_maps_the_0930_bar_to_0930_et_on_both_sides(tmp_path):
    _mixed_hourly(tmp_path)
    et = _et_index(load_from_disk("AAPL", "hourly", base_dir=str(tmp_path)))
    for day in DAYS:
        on_day = et[et.strftime("%Y-%m-%d") == day]
        assert on_day[0].strftime("%H:%M") == "09:30"
        assert on_day[-1].strftime("%H:%M") == "15:30"


def test_mfe_mae_reads_the_raw_frame_as_naive_utc(tmp_path):
    _mixed_hourly(tmp_path)
    idx = _naive_index(load_from_disk("AAPL", "hourly", base_dir=str(tmp_path)))
    assert idx.tz is None
    assert idx[0] == pd.Timestamp("2026-10-30 13:30") and idx[7] == pd.Timestamp("2026-11-02 14:30")
```

- [ ] **Step 3: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_hourly_dst_readers.py tests/marketdata/test_archive_time_basis.py`
Expected: FAIL — `load_from_disk` returns an object index (`AttributeError`/`assert` on `.tz`), `load_normalized` returns None for the mixed file, the single-offset test reads `09:30`. `test_the_fixture_really_mixes_offsets`, the unparseable-index, naive-hourly and daily tests already pass.

- [ ] **Step 4: Implement the readers in `data_store.py`**

Import beside the other marketdata imports:
`from swingbot.core.marketdata.tz_index import is_intraday, to_naive_utc, to_utc_index`.

- `_utc_intraday(df, interval)` — return `df` unchanged when
  `not is_intraday(interval)`, when `df.empty`, or when the index is a naive
  `DatetimeIndex`; otherwise set `df.index = to_utc_index(df.index)` and
  return it. A `ValueError`/`TypeError` from the parse returns `df`
  unchanged (narrow except — `_normalize_cached`'s swallowed branch then
  reports it), so no new `except Exception`.
- `load_from_disk` — `return _utc_intraday(pd.read_csv(path, index_col=0, parse_dates=True), interval)`.
- `_normalize_cached` — replace the two index blocks (lines 385-394) with
  one: when the index is not a `DatetimeIndex` **or** is tz-aware,
  `df.index = to_naive_utc(df.index)` inside the existing `try`, keeping the
  `swallowed(log, "marketdata.load_normalized.index", ...)` call and its
  `return None` unchanged. Docstring: "tz-naive **UTC**". Then the
  duplicate drop and sort as today.

- [ ] **Step 5: Run the tests**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_hourly_dst_readers.py tests/marketdata/test_archive_time_basis.py`
Expected: all pass, 0 failed.

- [ ] **Step 6: Run the consumers' own tests**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_daily_delta.py`
then `git grep -ln "session_expiry\|mfe_mae\|load_normalized" -- tests | head -20` and
run `python scripts/dev/testrun.py file <those files>` (one call, all paths).
Expected: 0 failed. A failure here is a consumer that relied on the old
wall-clock read — stop and report it rather than editing the consumer.

- [ ] **Step 7: Complexity and swallowed ratchet**

Run: `python scripts/dev/complexity_gate.py` and `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: exit 0; ratchet passes (no `BASELINE` rise).

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/marketdata/data_store.py tests/marketdata/test_archive_time_basis.py tests/marketdata/test_hourly_dst_readers.py
git commit -m "fix(v260): intraday readers parse mixed DST offsets as UTC"
```

### Task V260-5: One UTC `_align_tz`; intraday writes in UTC; daily untouched

**Model:** opus — collapses two merge helpers shared by daily and intraday paths and changes what every intraday write stores; the daily byte-identity is the trap.

**Files:**
- Modify: `swingbot/core/marketdata/data_store.py` (tz_index import; `_align_tz` lines 483-496; new `_coarse_wall_naive`; `save_to_disk` lines 234-238; `update_cache` lines 442-477; the `load_normalized` docstring sentence at line ~317 that cites `data_refresh._align_tz`)
- Modify: `swingbot/core/marketdata/data_refresh.py` (imports lines 29-47; delete `_align_tz` lines 152-163; `_merge_save` lines 212-245)
- Create: `tests/marketdata/test_hourly_dst_writers.py` (suite `market-data`)

**Interfaces:**
- Consumes (V260-3): `is_intraday`, `to_utc_index`, `utc_for_write(df, interval)`. (V260-4): `load_from_disk` returns intraday offsets as a UTC `DatetimeIndex`.
- Produces (index § Contracts, final):
  - `data_store._align_tz(a, b) -> tuple` — the **single** definition: both indexes naive → `(a, b)` returned unchanged (daily; `daily_delta.py:289` calls it as `data_store._align_tz`); otherwise copies of both with `index = to_utc_index(index)` (a naive side localised as UTC). An index without `.tz` (`AttributeError`) returns `(a, b)` unchanged.
  - `data_refresh._align_tz` — now `from swingbot.core.marketdata.data_store import _align_tz` (name kept, no third copy).
  - `save_to_disk`, `update_cache` (new-file and merge branches) and `data_refresh._merge_save` (no-existing and merge branches) write `utc_for_write(frame, interval)`; the frame they return is the merged frame (tz-aware UTC when either side was tz-aware).
  - New private `data_store._coarse_wall_naive(frame, interval: str) -> pd.DataFrame` — for `not is_intraday(interval)` and a tz-aware `DatetimeIndex`, a copy with `index.tz_localize(None)` (wall time, what the old `_align_tz` did); otherwise `frame` itself. Applied to **both** `existing` and `fresh` before `merge_adjusted` in the two merge branches, so a daily merge with a tz-aware fresh frame stays naive and byte-identical to today.

**Why.** Both `_align_tz` copies made the aware side naive with
`tz_localize(None)`, which keeps each frame's own wall time: a naive-UTC
cache merged with a New York fresh frame interleaved `09:30` and `13:30`
rows for the same bar, and the writes kept the fresh frame's New York
offsets. One `_align_tz` converts both sides to UTC; every intraday write
converts at the write (not only inside merges — `merge_adjusted` returns
`fresh.copy()` when `existing` is empty and `_fetch_merge_intraday` writes
`merged = df` when no file exists). The interval decides, never
`atomic_write_csv`, which writes every timeframe and stays unchanged:
converting there would add `+00:00` to daily files (a stored-shape change).
Bars keep their instants; only the stored offset changes (no-lookahead).

- [ ] **Step 1: Write the failing tests**

Create `tests/marketdata/test_hourly_dst_writers.py`:

```python
"""v260 B1: intraday writes store UTC; one _align_tz; daily files unchanged."""
import csv

import pandas as pd
import pytest

from swingbot.core.marketdata import data_refresh, data_store
from swingbot.core.marketdata.data_store import (
    _align_tz, _fetch_merge_intraday, atomic_write_csv, cache_path, load_from_disk,
    save_to_disk, update_cache,
)

COLS = ("Open", "High", "Low", "Close", "Volume")


def _frame(index: pd.DatetimeIndex) -> pd.DataFrame:
    index = index.rename("Datetime")
    return pd.DataFrame({c: [1.0] * len(index) for c in COLS}, index=index)


def _ny(day: str) -> pd.DatetimeIndex:
    return pd.date_range(f"{day} 09:30", periods=7, freq="h", tz="America/New_York")


def _stamps(path: str) -> list[str]:
    with open(path, newline="", encoding="utf-8") as fh:
        return [row[0] for row in list(csv.reader(fh))[1:]]


def _naive_utc_existing(base) -> pd.DataFrame:
    """An Alpaca-era file: naive stamps that are UTC (13:30 == 09:30 EDT)."""
    existing = _frame(_ny("2026-10-30").tz_convert("UTC").tz_localize(None))
    atomic_write_csv(existing, cache_path("AAPL", "hourly", base_dir=str(base)))
    return load_from_disk("AAPL", "hourly", base_dir=str(base))


def _fresh_ny() -> pd.DataFrame:
    """yfinance-style: New York offsets, overlapping the Friday, plus Monday."""
    return _frame(_ny("2026-10-30").append(_ny("2026-11-02")))


@pytest.fixture(autouse=True)
def _fresh_memo():
    data_store.clear_normalized_frame_cache()
    yield
    data_store.clear_normalized_frame_cache()


def test_align_tz_leaves_two_naive_frames_alone():
    a, b = _frame(pd.DatetimeIndex(["2026-11-02"])), _frame(pd.DatetimeIndex(["2026-11-03"]))
    out_a, out_b = _align_tz(a, b)
    assert out_a is a and out_b is b


def test_align_tz_converts_both_sides_to_utc():
    naive = _frame(pd.DatetimeIndex(["2026-11-02 14:30"]))
    ny = _frame(_ny("2026-11-02")[:1])
    a, b = _align_tz(naive, ny)
    assert str(a.index.tz) == "UTC" and str(b.index.tz) == "UTC"
    assert a.index[0] == b.index[0] == pd.Timestamp("2026-11-02 14:30", tz="UTC")
    assert naive.index.tz is None                       # inputs untouched


def test_there_is_one_align_tz():
    assert data_refresh._align_tz is data_store._align_tz


def test_update_cache_merges_naive_utc_and_new_york_one_row_per_instant(tmp_path):
    _naive_utc_existing(tmp_path)
    update_cache(["AAPL"], "hourly", base_dir=str(tmp_path), fetch_fn=lambda s, start: _fresh_ny())
    stamps = _stamps(cache_path("AAPL", "hourly", base_dir=str(tmp_path)))
    assert len(stamps) == 14 and len(set(stamps)) == 14
    assert all(s.endswith("+00:00") for s in stamps)
    assert stamps[0] == "2026-10-30 13:30:00+00:00" and stamps[7] == "2026-11-02 14:30:00+00:00"


def test_update_cache_first_write_is_utc(tmp_path):
    update_cache(["AAPL"], "hourly", base_dir=str(tmp_path), fetch_fn=lambda s, start: _fresh_ny())
    assert all(s.endswith("+00:00") for s in _stamps(cache_path("AAPL", "hourly", base_dir=str(tmp_path))))


@pytest.mark.parametrize("with_existing", [False, True])
def test_merge_save_writes_utc_and_returns_the_merged_frame(tmp_path, with_existing):
    existing = _naive_utc_existing(tmp_path) if with_existing else None
    merged, _added = data_refresh._merge_save(existing, _fresh_ny(), "AAPL", "hourly", str(tmp_path))
    stamps = _stamps(cache_path("AAPL", "hourly", base_dir=str(tmp_path)))
    assert len(stamps) == 14 and all(s.endswith("+00:00") for s in stamps)
    assert merged.index.tz is not None and len(merged) == 14


def test_fetch_merge_intraday_without_a_file_writes_utc(tmp_path):
    out = _fetch_merge_intraday("AAPL", "hourly", str(tmp_path), lambda s, iv: _fresh_ny())
    assert len(out) == 14
    assert all(s.endswith("+00:00") for s in _stamps(cache_path("AAPL", "hourly", base_dir=str(tmp_path))))


def test_save_to_disk_converts_intraday_and_leaves_the_frame_alone(tmp_path):
    fresh = _fresh_ny()
    path = save_to_disk(fresh, "AAPL", "hourly", base_dir=str(tmp_path))
    assert all(s.endswith("+00:00") for s in _stamps(path))
    assert str(fresh.index.tz) == "America/New_York"


def test_write_read_round_trip_is_byte_stable(tmp_path):
    path = save_to_disk(_fresh_ny(), "AAPL", "hourly", base_dir=str(tmp_path))
    first = open(path, "rb").read()
    save_to_disk(load_from_disk("AAPL", "hourly", base_dir=str(tmp_path)), "AAPL", "hourly",
                 base_dir=str(tmp_path))
    assert open(path, "rb").read() == first


def _daily_case(tmp_path):
    existing = _frame(pd.bdate_range("2026-10-26", "2026-10-30"))
    atomic_write_csv(existing, cache_path("AAPL", "1d", base_dir=str(tmp_path)))
    fresh = _frame(pd.bdate_range("2026-10-29", "2026-11-03").tz_localize("America/New_York"))
    # What the pre-v260 code wrote: the aware side made wall-naive, then unioned.
    loaded = load_from_disk("AAPL", "1d", base_dir=str(tmp_path))
    old = pd.concat([loaded, fresh.tz_localize(None)])
    old = old[~old.index.duplicated(keep="last")].sort_index()
    ref = tmp_path / "reference.csv"
    atomic_write_csv(old, str(ref))
    return fresh, ref.read_bytes()


def test_daily_update_cache_with_an_aware_fresh_frame_is_byte_identical(tmp_path):
    fresh, expected = _daily_case(tmp_path)
    update_cache(["AAPL"], "1d", base_dir=str(tmp_path), fetch_fn=lambda s, start: fresh)
    assert open(cache_path("AAPL", "1d", base_dir=str(tmp_path)), "rb").read() == expected


def test_daily_merge_save_with_an_aware_fresh_frame_is_byte_identical(tmp_path):
    fresh, expected = _daily_case(tmp_path)
    existing = load_from_disk("AAPL", "daily", base_dir=str(tmp_path))
    data_refresh._merge_save(existing, fresh, "AAPL", "daily", str(tmp_path))
    assert open(cache_path("AAPL", "daily", base_dir=str(tmp_path)), "rb").read() == expected
```

- [ ] **Step 2: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_hourly_dst_writers.py`
Expected: FAIL — the merge tests see 21 stamps (09:30 and 13:30 rows interleaved) with `-04:00`/`-05:00` offsets; `test_there_is_one_align_tz` fails; the first-write and `save_to_disk` tests see New York offsets. The two daily tests and `test_align_tz_leaves_two_naive_frames_alone` pass already (they pin today's daily behaviour).

- [ ] **Step 3: Implement in `data_store.py`**

- Import: extend V260-4's line to
  `from swingbot.core.marketdata.tz_index import is_intraday, to_naive_utc, to_utc_index, utc_for_write`.
- `_align_tz(a, b)` per the Produces block; docstring: "the one
  `_align_tz` (v260): two naive frames pass through (daily, and
  `daily_delta`); otherwise both become UTC, the cache's convention, so a
  union never keeps two wall clocks."
- `_coarse_wall_naive(frame, interval)` per the Produces block.
- `save_to_disk` — `atomic_write_csv(utc_for_write(df, interval), path)`.
- `update_cache` merge branch — before `merge_adjusted`:
  `existing, fresh = _coarse_wall_naive(existing, interval), _coarse_wall_naive(fresh, interval)`;
  write `atomic_write_csv(utc_for_write(merged, interval), path)`. The
  new-file branch already goes through `save_to_disk`. Compute `added`
  after that line as today. `update_cache` stays under complexity 15; if
  not, move the merge branch into `_merge_and_write(existing, fresh, symbol, interval, base_dir) -> int`.
- `_fetch_merge_intraday` — unchanged (its write is `save_to_disk`).
- The `load_normalized` docstring sentence "see data_refresh._align_tz,
  which exists for this reason" becomes "see `_align_tz` below".

- [ ] **Step 4: Implement in `data_refresh.py`**

- Delete the local `_align_tz` (lines 152-163); add `_align_tz` and
  `_coarse_wall_naive` to the `from swingbot.core.marketdata.data_store import (...)`
  block, and `from swingbot.core.marketdata.tz_index import utc_for_write`.
- `_merge_save` — in the merge branch call `_coarse_wall_naive` on both
  frames (with `timeframe`) before `merge_adjusted`; write
  `atomic_write_csv(utc_for_write(merged, timeframe), path)` for both
  branches; return `merged, added` as today. Keep the docstring; add one
  line: "v260: intraday rows are written in UTC (tz_index.utc_for_write);
  daily and coarser exactly as before."

- [ ] **Step 5: Run the writer tests**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_hourly_dst_writers.py`
Expected: `12 passed`, 0 failed.

- [ ] **Step 6: Run the existing writer, refresh and daily-delta tests**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_data_refresh.py tests/marketdata/test_daily_delta.py tests/marketdata/test_atomic_csv_writer.py tests/marketdata/test_frame_equivalence.py tests/marketdata/test_refresh_all_batched.py tests/marketdata/test_spot_cache_rule.py tests/marketdata/test_metadata_layer.py tests/marketdata/test_hourly_dst_readers.py tests/marketdata/test_archive_time_basis.py tests/marketdata/test_tz_index.py`
Expected: 0 failed, 0 xfailed. A test that asserted a **naive** merged
intraday frame or New York offsets in a written intraday file pinned the
bug: correct its expectation to UTC and say so in the commit message;
never delete it. A daily-file failure is a regression of this task — fix
the code, not the test.

- [ ] **Step 7: Complexity**

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (`data_refresh.refresh_all` is not touched).

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/marketdata/data_store.py swingbot/core/marketdata/data_refresh.py tests/marketdata/test_hourly_dst_writers.py
git commit -m "fix(v260): one UTC _align_tz; intraday cache writes store UTC, daily unchanged"
```

### Task V260-6: `repair_hourly_tz.py` dry-run / apply / purge-bak

**Model:** sonnet — a self-contained ops script over a temp tree with a fixed CLI contract; the parse rules come from V260-3.

**Files:**
- Create: `scripts/ops/repair_hourly_tz.py`
- Create: `tests/scripts/test_repair_hourly_tz.py` (suite `tooling`)

**Interfaces:**
- Consumes (V260-3): `is_intraday(interval)`, `to_utc_index(index)`. Existing: `data_store.DATA_DIR`, `data_store.TIMEFRAMES` (dict keyed by folder name: `monthly`, `weekly`, `daily`, `hourly`, `90min`, `30min`, `15min`, `5min`, `2min`, `1min`), `data_store.atomic_write_csv(df, path)`.
- Produces (index § Contracts; V260-17 runs it on production):
  - `find_non_utc(base_dir: str, skipped: list[str] | None = None) -> list[str]` — sorted paths of intraday CSVs (every `<base_dir>/<tf>/*.csv` with `tf` a `data_store.TIMEFRAMES` key and `is_intraday(tf)`) whose `read_csv(index_col=0, parse_dates=True)` index is not a `DatetimeIndex` (the mixed-offset shape the plain parse cannot turn into one) or is tz-aware with a zone other than UTC. A naive or `+00:00` file is not listed. A file that cannot be read (`ValueError`, `OSError`) is appended to `skipped` when given and never listed. (`skipped` is an optional addition to the contract's one-argument signature.)
  - `repair(path: str) -> None` — `shutil.copy2(path, path + ".bak")`, then read, `index = to_utc_index(index)`, drop duplicate instants (`keep="last"`), sort, `atomic_write_csv`.
  - `purge_bak(base_dir: str) -> int` — deletes every `*.csv.bak` in the same intraday folders; returns the count.
  - `main(argv: list[str] | None = None) -> int` — mutually exclusive `--dry-run` (default) | `--apply` | `--purge-bak`; `--base-dir` (default `data_store.DATA_DIR`). Prints counts only, never a ticker or path. Returns 0.

**Why.** Readers (V260-4) already parse a mixed file correctly and writers
(V260-5) store UTC from now on, but files written before the deploy keep
their New York offsets until each is next merged. The script rewrites them
once on production (V260-17, through `mirror-prod`), keeping `<file>.bak`
beside each until the production check passes; then `--purge-bak` removes
them. Only `*.csv` is ever scanned — the cache's own readers
(`cache_path`, `intraday_archive_coverage._symbols`, `market_cache_repair`)
match `.csv` names only, so a `.bak` never reads as a ticker; a test pins
that for the coverage scan. Folders outside `TIMEFRAMES` (e.g.
`market_cache_repair`'s `_quarantine/`) are never touched.

- [ ] **Step 1: Check the tooling suite has room**

Run: `python -m pytest --collect-only -q -p no:cacheprovider tests/scripts | tail -1`
Expected: a count at most 1191 (the new file adds 9 test ids under
`max_tests = 1200`). If it is higher, stop and report it — a suite past its
cap is split by feature (`docs/claude/testing-cost.md` § Test suites),
which is not this task's call.

- [ ] **Step 2: Write the failing tests**

Create `tests/scripts/test_repair_hourly_tz.py`:

```python
"""v260 B1: scripts/ops/repair_hourly_tz.py rewrites non-UTC intraday CSVs."""
import importlib.util
import pathlib
import sys

import pandas as pd

REPO = pathlib.Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "repair_hourly_tz", REPO / "scripts" / "ops" / "repair_hourly_tz.py")
repair_tz = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(repair_tz)

HEADER = "Datetime,Open,High,Low,Close,Volume\n"


def _ny(day: str) -> pd.DatetimeIndex:
    return pd.date_range(f"{day} 09:30", periods=7, freq="h", tz="America/New_York")


def _write(base: pathlib.Path, rel: str, stamps) -> pathlib.Path:
    path = base / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = "".join(f"{s},1,1,1,1,{i}\n" for i, s in enumerate(stamps))
    path.write_text(HEADER + rows, encoding="utf-8")
    return path


def _iso(index) -> list[str]:
    return [ts.isoformat(sep=" ") for ts in index]


MIXED = _iso(_ny("2026-10-30").append(_ny("2026-11-02")))


def _tree(base: pathlib.Path) -> None:
    _write(base, "hourly/MIX.csv", MIXED)
    _write(base, "hourly/NY.csv", _iso(_ny("2026-11-02")))                      # one -05:00 offset
    _write(base, "5min/M5.csv", MIXED)
    _write(base, "hourly/UTC.csv", _iso(_ny("2026-11-02").tz_convert("UTC")))
    _write(base, "hourly/NAIVE.csv", ["2026-11-02 14:30:00", "2026-11-02 15:30:00"])
    _write(base, "daily/D.csv", ["2026-10-30 00:00:00-04:00", "2026-11-02 00:00:00-05:00"])
    _write(base, "_quarantine/hourly/Q.csv", MIXED)
    _write(base, "hourly/OLD.csv.bak", MIXED)


def _bytes(base: pathlib.Path) -> dict:
    return {p.relative_to(base).as_posix(): p.read_bytes() for p in base.rglob("*") if p.is_file()}


def _rel(base, paths) -> set:
    return {pathlib.Path(p).relative_to(base).as_posix() for p in paths}


def test_find_lists_exactly_the_mixed_and_offset_files(tmp_path):
    _tree(tmp_path)
    assert _rel(tmp_path, repair_tz.find_non_utc(str(tmp_path))) == {
        "hourly/MIX.csv", "hourly/NY.csv", "5min/M5.csv"}


def test_an_unreadable_file_is_skipped_not_fatal(tmp_path):
    _tree(tmp_path)
    (tmp_path / "hourly" / "EMPTY.csv").write_text("", encoding="utf-8")
    skipped: list[str] = []
    found = repair_tz.find_non_utc(str(tmp_path), skipped)
    assert _rel(tmp_path, skipped) == {"hourly/EMPTY.csv"}
    assert "hourly/EMPTY.csv" not in _rel(tmp_path, found)


def test_dry_run_is_the_default_changes_nothing_and_prints_counts_only(tmp_path, capsys):
    _tree(tmp_path)
    before = _bytes(tmp_path)
    assert repair_tz.main(["--base-dir", str(tmp_path)]) == 0
    assert repair_tz.main(["--dry-run", "--base-dir", str(tmp_path)]) == 0
    assert _bytes(tmp_path) == before
    out = capsys.readouterr().out
    assert "3" in out and "hourly=2" in out and "5min=1" in out
    assert "MIX" not in out and "NY.csv" not in out and str(tmp_path) not in out


def test_apply_rewrites_to_utc_and_keeps_a_bak(tmp_path):
    _tree(tmp_path)
    before = _bytes(tmp_path)
    assert repair_tz.main(["--apply", "--base-dir", str(tmp_path)]) == 0
    after = _bytes(tmp_path)
    assert repair_tz.find_non_utc(str(tmp_path)) == []
    for rel in ("hourly/MIX.csv", "hourly/NY.csv", "5min/M5.csv"):
        assert after[rel + ".bak"] == before[rel]
    for rel in ("hourly/UTC.csv", "hourly/NAIVE.csv", "daily/D.csv", "_quarantine/hourly/Q.csv"):
        assert after[rel] == before[rel]
    fixed = pd.read_csv(tmp_path / "hourly" / "MIX.csv", index_col=0, parse_dates=True)
    assert str(fixed.index.tz) == "UTC" and len(fixed) == 14
    assert fixed.index[0] == pd.Timestamp("2026-10-30 13:30", tz="UTC")
    assert fixed.index[7] == pd.Timestamp("2026-11-02 14:30", tz="UTC")


def test_repair_keeps_one_row_per_instant(tmp_path):
    same_instant = ["2026-11-02 09:30:00-05:00", "2026-11-02 14:30:00+00:00", "2026-11-02 10:30:00-05:00"]
    path = _write(tmp_path, "hourly/DUP.csv", same_instant)
    repair_tz.repair(str(path))
    fixed = pd.read_csv(path, index_col=0, parse_dates=True)
    assert list(fixed.index.strftime("%H:%M")) == ["14:30", "15:30"]


def test_a_second_apply_is_a_no_op(tmp_path, capsys):
    _tree(tmp_path)
    repair_tz.main(["--apply", "--base-dir", str(tmp_path)])
    first = _bytes(tmp_path)
    capsys.readouterr()
    repair_tz.main(["--apply", "--base-dir", str(tmp_path)])
    assert _bytes(tmp_path) == first
    assert "repaired 0" in capsys.readouterr().out


def test_purge_bak_deletes_only_bak_files_in_intraday_folders(tmp_path, capsys):
    _tree(tmp_path)
    repair_tz.main(["--apply", "--base-dir", str(tmp_path)])
    _write(tmp_path, "daily/D.csv.bak", ["2026-11-02"])
    assert repair_tz.purge_bak(str(tmp_path)) == 4              # three new + OLD.csv.bak
    left = _bytes(tmp_path)
    assert not [r for r in left if r.endswith(".bak") and not r.startswith("daily/")]
    assert "daily/D.csv.bak" in left
    assert {"hourly/MIX.csv", "hourly/NY.csv", "5min/M5.csv"} <= set(left)


def test_purge_bak_cli_prints_the_count(tmp_path, capsys):
    _tree(tmp_path)
    assert repair_tz.main(["--purge-bak", "--base-dir", str(tmp_path)]) == 0
    assert "deleted 1" in capsys.readouterr().out


def test_bak_files_are_not_tickers_to_the_coverage_scan(tmp_path):
    sys.path.insert(0, str(REPO / "scripts" / "ops"))
    import intraday_archive_coverage as cov

    _write(tmp_path, "5min/AAPL.csv", _iso(_ny("2026-11-02").tz_convert("UTC")))
    _write(tmp_path, "5min/AAPL.csv.bak", MIXED)
    assert cov._symbols(str(tmp_path), "5min") == ["AAPL"]
```

- [ ] **Step 3: Run them to see them fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_repair_hourly_tz.py`
Expected: collection error — `scripts/ops/repair_hourly_tz.py` does not exist.

- [ ] **Step 4: Implement `scripts/ops/repair_hourly_tz.py`**

Module docstring: why (v260 B1 — yfinance-written intraday files hold New
York offsets, mixing `-04:00`/`-05:00` across a DST change; the cache's
convention is UTC), what each flag does, and how to run it on the VM
(V260-17, through `mirror-prod`):

```text
docker compose cp scripts/ops/repair_hourly_tz.py bot:/tmp/repair_hourly_tz.py
docker compose exec -T -w /app -e PYTHONPATH=/app bot python /tmp/repair_hourly_tz.py --dry-run
docker compose exec -T -w /app -e PYTHONPATH=/app bot python /tmp/repair_hourly_tz.py --apply
# once the production check passes:
docker compose exec -T -w /app -e PYTHONPATH=/app bot python /tmp/repair_hourly_tz.py --purge-bak
```

Then: `ROOT = Path(__file__).resolve().parents[2]`, `sys.path.insert(0, str(ROOT))`
before the `swingbot` imports (as `intraday_archive_coverage.py` does), and
the four functions of the Produces block plus a private
`_intraday_dirs(base_dir) -> list[tuple[str, str]]` (`(tf, folder)` for
each `TIMEFRAMES` key with `is_intraday(tf)` whose folder exists, sorted).
Output lines, exactly:

- dry run: `non-UTC intraday files: <n> (<tf>=<k>, ...)` (only folders with
  `k > 0`, in `_intraday_dirs` order; `(none)` when `n == 0`), then
  `unreadable, skipped: <m>` only when `m > 0`;
- `--apply`: the dry-run line, then `repaired <n> intraday files; .bak kept beside each`;
- `--purge-bak`: `deleted <n> .bak files`.

`if __name__ == "__main__": sys.exit(main())`. Every function stays under
complexity 15; no `except Exception`.

- [ ] **Step 5: Run the tests**

Run: `python scripts/dev/testrun.py file tests/scripts/test_repair_hourly_tz.py`
Expected: `9 passed`, 0 failed.

- [ ] **Step 6: Suite membership and complexity**

Run: `python scripts/dev/testrun.py file tests/dev/test_suites.py` and `python scripts/dev/complexity_gate.py`
Expected: both pass (the file sits in `tests/scripts/`, already the `tooling` suite).

- [ ] **Step 7: Commit**

```bash
git add scripts/ops/repair_hourly_tz.py tests/scripts/test_repair_hourly_tz.py
git commit -m "feat(v260): repair_hourly_tz.py rewrites non-UTC intraday CSVs, keeps .bak"
```

