# v268 — Test consolidation, part 3b: Phase 0 run and baseline

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-07-v268-test-consolidation-design.md](../specs/2026-12-07-v268-test-consolidation-design.md)
**Index:** [2026-12-07-v268-test-consolidation_0-index.md](2026-12-07-v268-test-consolidation_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Task V268-13, the last task of part 3, kept in its own file because part 3 (`_3-gate-mutate-baseline.md`) would otherwise pass 1500 lines. Read that file's header: its decisions (what the gate compares, `.skips.json` as the gate's before counts, `--promote`) bind this task. V268-13 needs V268-4, V268-9, V268-11 and V268-12b. All work runs in the worktree `.claude/worktrees/v268-test-consolidation`; every path and command below is relative to that worktree's root. Commits carry author and committer `caominhgiahuy@gmail.com`.

# Phase 0 — Baseline

### Task V268-13: Phase 0 run: collect every suite, analyse, report, baseline into `## Results`

**Model:** sonnet — runs finished tools suite by suite and writes their numbers down; every command and the totals script are given.

**Files:**
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results`)
- Modify: `docs/superpowers/results/2026-12-07-v268-protected-inventory.json` (refresh; only when it changed)
- Local only (gitignored, never committed): `.test-audit/<suite>.*`, `.test-audit/baseline/*`, `.test-audit/analysis.json`, `.test-audit/report.md`, `.test-audit/versions.json`, `.test-audit/phase0_totals.py`

**Interfaces:**
- Consumes: CLI `inventory --check/--write` (V268-3), `collect` and `skips` (V268-6), `analyse` and `report` (V268-9), the subcommands `gate`, `coverage-diff` (V268-11) and `mutate` (V268-12b) only as a presence check; `report.load_analysis`, `report.suite_order` (V268-9); `buckets.BUCKET_ORDER` (V268-7); `suites.names`, `paths_for`, `test_files`, `count_tests`; `testaudit.AUDIT_DIR`.
- Produces: for every suite in `tests/suites.toml`, `.test-audit/<suite>.coverage`, `.tests.json`, `.done.json`, `.skips.json` and `baseline/<suite>.coverage` + `baseline/<suite>.tests.json` (written once, never re-taken); `.test-audit/analysis.json`, `report.md`, `versions.json`; the spec's `## Results` → `### Phase 0 baseline`, whose **Phase 2 order** table (from `report.suite_order`) is the dispatch order the controller uses for V268-17..V268-40 (refreshed after Phase 1 by V268-15). Every later gate run reads `<suite>.skips.json` as its before counts.

- [ ] **Step 1: Check the preconditions**

```bash
git log --oneline -n 40 | grep -E "V268-(4|9|11|12b)\)"
python -c "import pytest_cov, coverage; print(coverage.__version__)"
python scripts/dev/test_audit.py --help
ls .test-audit 2>/dev/null
```

Expected: the four commits are listed; the import prints a 7.x version; `--help` lists `inventory`, `collect`, `skips`, `analyse`, `report`, `gate`, `coverage-diff`, `mutate`. On a first attempt `.test-audit/` is absent or holds only the V268-9 smoke leftovers (`analysis.json`, `report.md`: delete them). On a resumed attempt keep every file: `collect` skips each suite with a `.done.json`, and `baseline/` must never be re-taken.

- [ ] **Step 2: Top up the local database**

Run `/replicate-prod-db` (the DB suites — `storage`, `history-store` and any suite whose tests reach Postgres — collect against the shared `swing-db` container on port 56789 with `.env` credentials, never printed). Without it those tests skip locally and their coverage is missing from the baseline.

- [ ] **Step 3: Refresh the protected inventory**

```bash
python scripts/dev/test_audit.py inventory --check
python scripts/dev/test_audit.py inventory --write
git diff --stat docs/superpowers/results/2026-12-07-v268-protected-inventory.json
```

Expected: `--check` exits 0 (no protected test went missing since V268-4). A diff means tests were added or tagged since V268-4 (another plan landed): keep it, it is committed with this task. A `--check` failure is a stop: report the `MISSING` ids to the controller; do not rewrite the file over them.

- [ ] **Step 4: Collect every suite, one at a time, through `test-runner`**

List the suites with `python scripts/dev/testrun.py suites`. Dispatch the `test-runner` agent once per suite, in manifest order, one dispatch at a time (session rule: never two at once), each with exactly:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect <suite>
```

and ask for the one result line back (`<suite>: rc=0 passed=N skipped=S failed=0 Ts`). The first call writes `.test-audit/versions.json`. After each suite, append that line to `.superpowers/sdd/progress.md` (the resume point; `.done.json` is the checkpoint the tool reads).

A suite with `rc != 0` writes no `.done.json`. Read the last 40 lines of `.test-audit/<suite>.junit.log`, then run `python scripts/dev/testrun.py suite <suite>`: red there too means the suite is red without coverage (not this plan's to fix: report it to the controller and continue with the next suite); green there means coverage tracing broke a test (report the test id; the controller decides whether `collect.PERF_DESELECT` gains it). Do not edit any test here.

- [ ] **Step 5: Record skip counts in both environments**

For each suite (same one-at-a-time dispatch; several small suites may share one call):

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py skips <suite> [<suite> ...]
```

Expected: one `<suite>: skipped local=L ci=C` line per suite, with `C >= L` (the CI env makes the test database unreachable, so DB tests skip there). A `RuntimeError ... CI-env run failed` means a test fails rather than skips without a database: report the suite and the failing ids from `.test-audit/<suite>.ci.junit.log` to the controller; the gate cannot run for that suite until it is resolved.

Then check completeness — every suite has its four working files and its two baseline files:

```bash
python - <<'EOF'
import sys
from pathlib import Path
sys.path.insert(0, "scripts/dev")
import suites
audit = Path(".test-audit")
need = [audit / f"{n}{s}" for n in suites.names() for s in (".coverage", ".tests.json", ".done.json", ".skips.json")]
need += [audit / "baseline" / f"{n}{s}" for n in suites.names() for s in (".coverage", ".tests.json")]
missing = [str(p) for p in need if not p.is_file()]
print("complete" if not missing else "MISSING:\n" + "\n".join(missing))
EOF
```

Expected: `complete`. Anything missing goes back to Step 4 or 5 for that suite (or is a suite already reported to the controller).

- [ ] **Step 6: Analyse and write the report**

```bash
python scripts/dev/test_audit.py analyse
python scripts/dev/test_audit.py report --top 40
```

Expected: one `<suite>: N removable` line per suite, then `wrote .test-audit/report.md` and the ranked list. Open `.test-audit/report.md` and spot-check three candidates by reading their tests: one `PARAM`, one `DUP` or `SUBSUMED`, one `RETIRED-*` if any. A candidate that is plainly wrong (e.g. a protected guard, a `DUP` pair asserting different things) is a tool bug: report it to the controller before Phase 1 starts.

- [ ] **Step 7: Print the baseline totals**

Create `.test-audit/phase0_totals.py` (gitignored scratch; prints Markdown, writes nothing):

```python
"""v268 V268-13: Phase 0 totals for the spec's ## Results. Run from the worktree root."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, "scripts/dev")
import suites  # noqa: E402
from testaudit import AUDIT_DIR, report  # noqa: E402
from testaudit.buckets import BUCKET_ORDER  # noqa: E402
from testaudit.inventory import INVENTORY_FILE  # noqa: E402


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def suite_rows(analysis: dict) -> list[list]:
    rows = []
    for name in suites.names():
        paths = suites.paths_for(name)
        files = {f for p in paths for f in suites.test_files(p)}
        done = _json(AUDIT_DIR / f"{name}.done.json")["result"]
        skips = _json(AUDIT_DIR / f"{name}.skips.json")
        removable = sum(c.removable for c in analysis.get(name, []))
        rows.append([name, suites.count_tests(paths), len(files), done["passed"], skips["local"], skips["ci"],
                     done["seconds"], removable])
    return rows


def table(head: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return "\n".join(lines + ["| " + " | ".join(str(c) for c in row) + " |" for row in rows])


def main() -> None:
    analysis = report.load_analysis()
    rows = suite_rows(analysis)
    specs = subprocess.run(["git", "ls-files", "--", "frontend/*.spec.ts"], capture_output=True, text=True,
                           check=True).stdout.split()
    inv = _json(INVENTORY_FILE)
    print("#### Totals\n")
    print(table(["measure", "value"], [
        ["suites", len(rows)], ["backend test functions", sum(r[1] for r in rows)],
        ["backend test files", sum(r[2] for r in rows)], ["frontend spec files", len(specs)],
        ["protected tests (inventory)", len(inv["tests"])], ["`invariant` marker uses", inv["marker_count"]]]))
    print("\n#### Tools and command\n")
    print(table(["tool", "version"], [[k, f"`{v}`"] for k, v in _json(AUDIT_DIR / "versions.json").items()]))
    print("\n#### Per suite\n")
    print(table(["suite", "functions", "files", "passed", "skipped local", "skipped ci", "collect s", "removable"],
                rows))
    counts = {b: [0, 0] for b in BUCKET_ORDER}
    for cands in analysis.values():
        for c in cands:
            counts[c.bucket][0] += 1
            counts[c.bucket][1] += c.removable
    print("\n#### Buckets\n")
    print(table(["bucket", "candidates", "removable"], [[b, *counts[b]] for b in BUCKET_ORDER]))
    print("\n#### Phase 2 order\n")
    print(table(["#", "suite", "removable"], [[i, n, r] for i, (n, r) in enumerate(report.suite_order(analysis), 1)]))


if __name__ == "__main__":
    main()
```

Run: `python .test-audit/phase0_totals.py > .test-audit/phase0_totals.md`
Expected: five Markdown tables; the per-suite `functions` column matches `python scripts/dev/testrun.py suites` counts.

- [ ] **Step 8: Write `## Results` in the spec**

In `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md`, replace the line `_Filled by Phase 0 and the close-out._` with:

```markdown
### Phase 0 baseline (<YYYY-MM-DD>, worktree HEAD <short hash>)

Collected suite by suite with `scripts/dev/test_audit.py collect` (command and versions below), skip counts
locally and in the CI-equivalent env (`TEST_DATABASE_URL` unreachable), analysed with
`test_audit.py analyse`. The per-suite coverage baseline lives in the worktree's `.test-audit/baseline/`
(gitignored, written once, never re-taken); V268-50 compares against it with `coverage-diff`.

<the contents of .test-audit/phase0_totals.md>

Suites not baselined (reported to the controller): <none | suite: reason>.

The Phase 2 order above is the dispatch order for V268-17..V268-40; V268-15 refreshes it after Phase 1.
```

Fill the date (`date -u +%F`), the hash (`git rev-parse --short HEAD`) and the suites line from Steps 4–5; paste the totals file verbatim.

- [ ] **Step 9: Verify and commit**

```bash
python scripts/dev/test_audit.py inventory --check
python scripts/dev/doc_section.py docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md Results
git status --short
```

Expected: `--check` exits 0; the Results section shows the five tables; `git status` lists only the spec and (when it changed in Step 3) the inventory file — nothing under `.test-audit/`.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md docs/superpowers/results/2026-12-07-v268-protected-inventory.json
git commit -m "docs(v268): Phase 0 baseline -- per-suite coverage collected, report ranked, Phase 2 order (V268-13)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

