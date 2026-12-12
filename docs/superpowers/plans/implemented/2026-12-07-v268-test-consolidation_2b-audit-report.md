# v268 — Test consolidation, part 2b: audit analysis and report (`analysis.json`, ranked `report.md`, suite order)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-07-v268-test-consolidation-design.md](../specs/2026-12-07-v268-test-consolidation-design.md)
**Index:** [2026-12-07-v268-test-consolidation_0-index.md](2026-12-07-v268-test-consolidation_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Task V268-9, the last task of part 2, kept in its own file because part 2 (`_2-audit-analysis.md`) would otherwise pass 1500 lines. Read that file's header: the decisions it fixes (candidate shape per bucket, exclusions after bucketing, the extra helpers) bind this task. V268-9 needs V268-6, V268-7 and V268-8 and edits the CLI after V268-6. All work runs in the worktree `.claude/worktrees/v268-test-consolidation`; every path and command below is relative to that worktree's root. Commits carry author and committer `caominhgiahuy@gmail.com`.

Python listings below separate top-level definitions with one blank line to keep this file compact; write them to disk with PEP 8's two.

# Phase 0 — Audit tool analysis (continued)

### Task V268-9: Analyse and report: `analysis.json`, ranked `report.md`, suite order

**Model:** sonnet — glue over finished bucket functions plus a Markdown renderer; the exclusion rule is fixed in part 2's header.

**Files:**
- Create: `scripts/dev/testaudit/report.py`
- Modify: `scripts/dev/test_audit.py` (import `report`; `analyse` and `report` subcommands)
- Test: `tests/dev/test_audit_report.py`

**Interfaces:**
- Consumes: `protect.KeepList`, `load_keep`, `exclusion_reason` (V268-1); `shapes.records_for_suite` (V268-2); `test_audit._unknown_suites`, `build_parser` (V268-3, V268-6); `footprint.load_footprints` (V268-5); `collect.AUDIT_DIR`, `collect.suite_file` (V268-6); `buckets.*` (V268-7); `retired.find_dead`, `find_witness`, `witness_stamps` (V268-8).
- Produces: `analyse_suite(suite, keep, repo=REPO) -> list[Candidate]` (exclusions applied; `DUP`/`SUBSUMED` only when `.test-audit/<suite>.coverage` exists); `analyse(suites: list[str]) -> dict[str, list[Candidate]]` (returns the suites it analysed; merges them into `.test-audit/analysis.json`, `{"generated": iso, "suites": {name: [Candidate.to_dict()]}}`); `load_analysis(path: Path | None = None) -> dict[str, list[Candidate]]` (default `.test-audit/analysis.json`); `suite_order(analysis) -> list[tuple[str, int]]` (descending removable, then name); `render_report(analysis, missing_coverage=()) -> str`; `write_report(analysis) -> Path` (`.test-audit/report.md`). CLI `analyse [suite ...]` (default every suite), `report [--top N]`. V268-13 records `suite_order` in the spec's `## Results`; every Phase 2 task reads its group from `report.md` (`## <suite> — N removable`, then one `### <BUCKET> (n removable)` section per bucket in `BUCKET_ORDER`, `_no candidates_` when empty).

- [ ] **Step 1: Write the failing tests**

Create `tests/dev/test_audit_report.py`:

```python
"""v268 audit: analysis (exclusions applied), analysis.json, ranked report.md, suite order."""
from __future__ import annotations

import json
import sqlite3
import sys
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import test_audit  # noqa: E402
from testaudit import collect, report  # noqa: E402
from testaudit.buckets import Candidate  # noqa: E402
from testaudit.protect import KeepList  # noqa: E402

ONE = '''
    import pytest

    def test_add_one():
        assert add(1) == 2

    def test_add_two():
        assert add(2) == 3

    @pytest.mark.invariant
    def test_add_three():
        assert add(3) == 4

    def test_dup_a():
        x = f()
        assert x == 1

    def test_dup_b():
        x = f()
        y = 0
        assert x == 1
'''


@pytest.fixture
def audit_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "AUDIT_DIR", tmp_path / "audit")
    return tmp_path / "audit"


@pytest.fixture
def repo(tmp_path, audit_dir):
    root = tmp_path / "repo"
    (root / "tests" / "alpha").mkdir(parents=True)
    (root / "tests" / "suites.toml").write_text(
        'max_tests = 50\n[suites.alpha]\ndescription = "a"\npaths = ["tests/alpha/"]\n')
    (root / "tests" / "alpha" / "test_one.py").write_text(textwrap.dedent(ONE))
    (root / "tests" / "alpha" / "test_old.py").write_text(
        "from swingbot.gone import thing\n\n\ndef test_thing():\n    assert thing\n")
    (root / "tests" / "alpha" / "test_v36_touch.py").write_text("def test_touch():\n    assert touch()\n")
    nolift = root / "docs" / "superpowers" / "plans" / "no-lift"
    nolift.mkdir(parents=True)
    (nolift / "2026-08-16-v36-level-touch-strength.md").write_text("x")
    audit_dir.mkdir()
    con = sqlite3.connect(audit_dir / "alpha.coverage")
    con.executescript("create table file (id integer primary key, path text);"
                      "create table context (id integer primary key, context text);"
                      "create table arc (file_id integer, context_id integer, fromno integer, tono integer);")
    con.execute("insert into file values (1, ?)", (str(root / "swingbot" / "core" / "f.py"),))
    con.executemany("insert into context values (?, ?)", [
        (1, "tests/alpha/test_one.py::test_dup_a|run"), (2, "tests/alpha/test_one.py::test_dup_b|run")])
    con.executemany("insert into arc values (?, ?, ?, ?)", [(1, 1, 1, 2), (1, 2, 1, 2)])
    con.commit()
    con.close()
    return root


def _by_bucket(cands):
    return {c.bucket: c for c in cands}


def test_analyse_suite_finds_every_bucket_and_drops_protected_tests(repo):
    found = _by_bucket(report.analyse_suite("alpha", KeepList(), repo))
    assert set(found) == {"RETIRED-DEAD", "RETIRED-WITNESS", "PARAM", "DUP"}
    assert found["PARAM"].nodeids == ("tests/alpha/test_one.py::test_add_one",
                                      "tests/alpha/test_one.py::test_add_two")  # invariant test dropped
    assert found["PARAM"].removable == 1
    assert found["DUP"].nodeids == ("tests/alpha/test_one.py::test_dup_b",)
    assert found["DUP"].survivor == "tests/alpha/test_one.py::test_dup_a"
    assert found["RETIRED-DEAD"].detail == "missing: swingbot.gone.thing"
    assert found["RETIRED-WITNESS"].nodeids == ("tests/alpha/test_v36_touch.py::test_touch",)


def test_keep_entries_and_missing_coverage_shrink_the_analysis(repo, audit_dir):
    keep = KeepList({}, {"tests/alpha/test_old.py": "reviewed: guards an optional import"}, {})
    (audit_dir / "alpha.coverage").unlink()
    found = _by_bucket(report.analyse_suite("alpha", keep, repo))
    assert set(found) == {"RETIRED-WITNESS", "PARAM"}


def test_analyse_merges_into_analysis_json_and_round_trips(audit_dir, monkeypatch):
    cand = Candidate("PARAM", "alpha", ("t::a", "t::b"), None, 1, "shape s")
    monkeypatch.setattr(report, "load_keep", lambda: KeepList())
    monkeypatch.setattr(report, "analyse_suite", lambda suite, keep: [cand] if suite == "alpha" else [])
    audit_dir.mkdir()
    (audit_dir / "analysis.json").write_text(json.dumps({"generated": "x", "suites": {
        "beta": [Candidate("DUP", "beta", ("u::a",), "u::b", 1, "d").to_dict()]}}))
    assert report.analyse(["alpha"]) == {"alpha": [cand]}
    loaded = report.load_analysis()
    assert loaded["alpha"] == [cand] and loaded["beta"][0].survivor == "u::b"


def test_suite_order_ranks_by_removable_then_name():
    analysis = {"b": [Candidate("DUP", "b", ("x",), "y", 1, "")], "a": [], "c": [
        Candidate("PARAM", "c", ("p", "q", "r"), None, 2, "")], "d": [Candidate("DUP", "d", ("z",), "y", 1, "")]}
    assert report.suite_order(analysis) == [("c", 2), ("b", 1), ("d", 1), ("a", 0)]


def test_render_report_ranks_suites_lists_buckets_and_escapes_pipes():
    analysis = {"alpha": [Candidate("PARAM", "alpha", ("t.py::a", "t.py::b", "t.py::c"), None, 2, "shape s|1"),
                          Candidate("DUP", "alpha", ("t.py::d",), "t.py::e", 1, "identical")],
                "beta": []}
    text = report.render_report(analysis, missing_coverage=["beta"])
    assert "DUP/SUBSUMED not computed (no coverage data): beta" in text
    assert "| 1 | alpha | 3 | 0 | 0 | 2 | 0 | 1 | 0 |" in text
    assert "## alpha — 3 removable" in text and "## beta — 0 removable" in text
    assert "### PARAM (2 removable)" in text and "t.py::a<br>t.py::b<br>t.py::c" in text
    assert "shape s\\|1" in text and "### SUBSUMED (0 removable)\n\n_no candidates_" in text
    assert text.index("## alpha") < text.index("## beta")


def test_cli_report_needs_an_analysis_then_writes_report_md(audit_dir, capsys):
    assert test_audit.main(["report"]) == 1
    assert "run `analyse` first" in capsys.readouterr().out
    audit_dir.mkdir()
    (audit_dir / "analysis.json").write_text(json.dumps({"generated": "x", "suites": {"alpha": []}}))
    assert test_audit.main(["report", "--top", "1"]) == 0
    assert (audit_dir / "report.md").read_text(encoding="utf-8").startswith("# v268 test audit report")
    assert test_audit.main(["analyse", "no-such-suite"]) == 2
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_report.py`
Expected: FAIL at collection, `ImportError: cannot import name 'report' from 'testaudit'`.

- [ ] **Step 3: Write the report module**

Create `scripts/dev/testaudit/report.py`:

```python
"""Analysis and report (v268 spec section 1 ``report``, section 4 Phase 2 order).

analyse_suite buckets one suite's tests, then applies exclusions: protected
and [keep] tests leave each candidate's nodeids (a protected test may still be
a survivor) and a candidate below its floor is dropped. DUP/SUBSUMED need the
suite's .test-audit/<suite>.coverage. The report ranks suites by removable
tests; Phase 2 dispatches groups in that order. Read-only: nothing is edited.
"""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import replace
from pathlib import Path

from testaudit import REPO, collect, footprint
from testaudit.buckets import (BUCKET_ORDER, MERGE_BUCKETS, Candidate, find_contract, find_dup,
                               find_param, find_subsumed, removable_count)
from testaudit.protect import KeepList, exclusion_reason, load_keep
from testaudit.retired import find_dead, find_witness, witness_stamps
from testaudit.shapes import records_for_suite


def _analysis_path() -> Path:
    return collect.AUDIT_DIR / "analysis.json"


def _without(cand: Candidate, excluded: set[str]) -> Candidate | None:
    kept = tuple(n for n in cand.nodeids if n not in excluded)
    if len(kept) < (2 if cand.bucket in MERGE_BUCKETS else 1):
        return None
    if kept == cand.nodeids:
        return cand
    return replace(cand, nodeids=kept, removable=removable_count(cand.bucket, len(kept)))


def analyse_suite(suite: str, keep: KeepList, repo: Path = REPO) -> list[Candidate]:
    records = records_for_suite(suite, repo)
    excluded = {r.nodeid for r in records if exclusion_reason(r.nodeid, r.markers, keep)}
    cands = find_dead(records, suite, repo) + find_witness(records, suite, witness_stamps(repo))
    cands += find_param(records, suite) + find_contract(records, suite)
    cov = collect.suite_file(suite, ".coverage")
    if cov.is_file():
        fps = footprint.load_footprints(cov, repo)
        cands += find_dup(records, fps, suite) + find_subsumed(records, fps, suite)
    return [c for c in (_without(c, excluded) for c in cands) if c is not None]


def load_analysis(path: Path | None = None) -> dict[str, list[Candidate]]:
    data = json.loads((path or _analysis_path()).read_text(encoding="utf-8"))
    return {name: [Candidate.from_dict(d) for d in items] for name, items in data["suites"].items()}


def analyse(suites: list[str]) -> dict[str, list[Candidate]]:
    """Analyse these suites and merge them into analysis.json (other suites kept)."""
    keep = load_keep()
    fresh = {name: analyse_suite(name, keep) for name in suites}
    path = _analysis_path()
    merged = {**(load_analysis(path) if path.is_file() else {}), **fresh}
    payload = {"generated": dt.datetime.now().isoformat(timespec="seconds"),
               "suites": {name: [c.to_dict() for c in cands] for name, cands in merged.items()}}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
    return fresh


def suite_order(analysis: dict[str, list[Candidate]]) -> list[tuple[str, int]]:
    totals = [(name, sum(c.removable for c in cands)) for name, cands in analysis.items()]
    return sorted(totals, key=lambda item: (-item[1], item[0]))


def _cell(text: str) -> str:
    return str(text).replace("|", "\\|")


def _order_table(analysis) -> list[str]:
    rows = ["| # | suite | removable | " + " | ".join(BUCKET_ORDER) + " |",
            "|" + "---|" * (len(BUCKET_ORDER) + 3)]
    for i, (name, total) in enumerate(suite_order(analysis), 1):
        counts = dict.fromkeys(BUCKET_ORDER, 0)
        for cand in analysis[name]:
            counts[cand.bucket] += cand.removable
        rows.append(f"| {i} | {name} | {total} | " + " | ".join(str(counts[b]) for b in BUCKET_ORDER) + " |")
    return rows


def _bucket_section(bucket: str, cands: list[Candidate]) -> list[str]:
    rows = [f"### {bucket} ({sum(c.removable for c in cands)} removable)", ""]
    if not cands:
        return rows + ["_no candidates_", ""]
    rows += ["| # | tests | survivor | removable | detail |", "|---|---|---|---|---|"]
    for i, c in enumerate(cands, 1):
        tests = "<br>".join(_cell(n) for n in c.nodeids)
        rows.append(f"| {i} | {tests} | {_cell(c.survivor or '-')} | {c.removable} | {_cell(c.detail)} |")
    return rows + [""]


def render_report(analysis: dict[str, list[Candidate]], missing_coverage=()) -> str:
    rows = ["# v268 test audit report", "",
            "Read-only. Removable = tests a batch removes if every candidate is acted on (a PARAM or "
            "CONTRACT merge of n tests removes n-1). Protected and [keep] tests are excluded. Act in "
            "gated batches (index Global Constraints); never auto-apply.", ""]
    missing = sorted(missing_coverage)
    if missing:
        rows += [f"DUP/SUBSUMED not computed (no coverage data): {', '.join(missing)}", ""]
    rows += ["## Suite order (Phase 2 dispatch order)", "", *_order_table(analysis), ""]
    for name, total in suite_order(analysis):
        rows += [f"## {name} — {total} removable", ""]
        for bucket in BUCKET_ORDER:
            rows += _bucket_section(bucket, [c for c in analysis[name] if c.bucket == bucket])
    return "\n".join(rows)


def write_report(analysis: dict[str, list[Candidate]]) -> Path:
    missing = [name for name in analysis if not collect.suite_file(name, ".coverage").is_file()]
    path = collect.AUDIT_DIR / "report.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_report(analysis, missing), encoding="utf-8")
    return path
```

- [ ] **Step 4: Add the `analyse` and `report` subcommands**

In `scripts/dev/test_audit.py`, change the import line to `from testaudit import collect, inventory, protect, report  # noqa: E402`, and add above `build_parser()`:

```python
def _cmd_analyse(args: argparse.Namespace) -> int:
    names = args.suites or suites.names()
    if _unknown_suites(names):
        return 2
    for name, removable in report.suite_order(report.analyse(names)):
        print(f"{name}: {removable} removable")
    print(f"wrote {collect.AUDIT_DIR / 'analysis.json'}")
    return 0


def _add_analyse(sub) -> None:
    p = sub.add_parser("analyse", help="bucket candidates per suite into .test-audit/analysis.json")
    p.add_argument("suites", nargs="*", help="suite names (default: every suite)")
    p.set_defaults(func=_cmd_analyse)


def _cmd_report(args: argparse.Namespace) -> int:
    try:
        analysis = report.load_analysis()
    except FileNotFoundError:
        print("no .test-audit/analysis.json; run `analyse` first")
        return 1
    print(f"wrote {report.write_report(analysis)}")
    for i, (name, removable) in enumerate(report.suite_order(analysis)[:args.top], 1):
        print(f"{i}. {name}: {removable} removable")
    return 0


def _add_report(sub) -> None:
    p = sub.add_parser("report", help="write the ranked .test-audit/report.md from analysis.json")
    p.add_argument("--top", type=int, default=10, help="suites to print (default 10)")
    p.set_defaults(func=_cmd_report)
```

In `build_parser()`, after `_add_skips(sub)`, add:

```python
    _add_analyse(sub)
    _add_report(sub)
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_audit_report.py`
Expected: PASS, `0 failed`. Then the other CLI tests: `python scripts/dev/testrun.py file tests/dev/test_audit_collect.py` and `python scripts/dev/testrun.py file tests/dev/test_audit_inventory.py`, both `0 failed`; `python scripts/dev/complexity_gate.py` exits 0.

Static smoke on the real tree (no coverage yet, so no `DUP`/`SUBSUMED`; about a minute): `python scripts/dev/test_audit.py analyse dev-setup config` prints `dev-setup: 0 removable` (wholly protected) and a count for `config`, then `python scripts/dev/test_audit.py report --top 2` writes `.test-audit/report.md`. Delete `.test-audit/analysis.json` and `.test-audit/report.md` afterwards: V268-13 builds the real ones after collection.

- [ ] **Step 6: Commit**

```bash
git add scripts/dev/testaudit/report.py scripts/dev/test_audit.py tests/dev/test_audit_report.py
git commit -m "test(audit): v268 analysis.json, ranked report.md and suite order (V268-9)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
