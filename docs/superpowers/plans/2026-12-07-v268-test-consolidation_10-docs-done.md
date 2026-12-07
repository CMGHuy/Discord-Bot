# v268 — Test consolidation, part 10: docs, Codex mirror, done-when checks and before/after results

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-07-v268-test-consolidation-design.md](../specs/2026-12-07-v268-test-consolidation-design.md)
**Index:** [2026-12-07-v268-test-consolidation_0-index.md](2026-12-07-v268-test-consolidation_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Tasks V268-49, V268-50 and V268-50b: Phase 4 and the spec's "Done when". V268-49 needs V268-16 and V268-48 (it documents both contract-helper folders). V268-50 needs V268-49 and every batch task. **V268-50b was split off V268-50** (20 KB cap) and runs at a different place: CI only runs on a push to `main` (`.github/workflows/deploy.yml` `on: push: branches: [main]`), so "CI green" and the per-suite CI job seconds can only be read once the controller has merged the v268 branch into `main` and pushed it.

- V268-49 and V268-50 run in the worktree `.claude/worktrees/v268-test-consolidation`; every path and command there is relative to that worktree's root.
- V268-50b runs in the **main checkout on `main`**, after the controller's merge and push. Its only commit is the spec's `## Results` (and a test fix, should CI go red); it never pushes — the controller pushes and then runs `/close-out`.

Commits carry author and committer `caominhgiahuy@gmail.com` and end with the trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. No task here runs the full suite: the fresh collection in V268-50 goes suite by suite through the `test-runner` agent (as V268-13 did), and CI is the full run.

Pieces from earlier parts (do not redefine them):

- **Backend audit CLI** `python scripts/dev/test_audit.py` (parts 1–3): `inventory --check` (exit 1 and `MISSING <id>` when a Phase 0 protected test is gone after following `[renamed]`), `collect <suite>... [--force]` (writes `.test-audit/<suite>.coverage`, `.tests.json`, `.done.json`, `.junit.xml`; a suite with a `.done.json` is skipped; `.test-audit/baseline/` is written once and never overwritten), `skips <suite>...`, `analyse [suite ...]` (writes `.test-audit/analysis.json`, `{"generated", "suites": {name: [Candidate]}}`, `[protected]`/`[keep]`/`invariant` already excluded), `report [--top N]` (`.test-audit/report.md`), `coverage-diff --before-dir DIR --after-dir DIR` (prints `DROP <path>: n line(s), m arc(s)` per module and `modules with a drop: N`; exit 1 on any drop). `Candidate` fields: `bucket, suite, nodeids, survivor, removable, detail`; `buckets.BUCKET_ORDER = ("RETIRED-DEAD", "RETIRED-WITNESS", "PARAM", "CONTRACT", "DUP", "SUBSUMED")`.
- **Frontend audit CLI** `node frontend/scripts/test-audit.mjs` (V268-42b): writes `.test-audit/frontend-analysis.json` (`{specFiles, tests, candidates}`, candidates `{bucket, file, ids, removable, detail}` after `[protected]`/`[keep]`), buckets `PARAM`, `CONTRACT`, `RETIRED-DEAD` only.
- **Keep file** `tests/.audit-keep.toml`: tables `[protected]`, `[keep]`, `[renamed]`, one `"key" = "reason"` line per entry.
- **Contract helpers**: `tests/_contracts/__init__.py` with `registry_params(names)` and `assert_registry_complete(registry, covered, *, what)` (V268-16); feature contracts `tests/_contracts/<feature>_contract.py` (a non-`Test` base class run in each feature file as `class Test<Feature>Contract(<Feature>Contract): pass`); `select_tests.CONTRACT_PREFIXES` makes `testrun.py changed` widen on any change under `tests/_contracts/`. Frontend `frontend/src/testing/<feature>.contract.ts` exporting `describe<X>Contract(name, make)` (V268-48; it imports `describe`/`it`/`expect` from `'vitest'` because `tsconfig.app.json` compiles the folder). **V268-48 may have fallen back to `frontend/src/app/testing/`**: its commit message says so; V268-49 uses whichever folder holds the `*.contract.ts` files.
- **Phase 0 numbers** live in the spec's `## Results` → `### Phase 0 baseline (<date>, worktree HEAD <hash>)` → `#### Totals` and `#### Per suite` (V268-13).

# Phase 4 — Docs and the Codex mirror

### Task V268-49: `testing-cost.md` § "Writing tests that don't duplicate", the `AGENTS.md` mirror, the timing-test path

**Model:** haiku — a docs section and its condensed mirror whose full text is given, plus one guard phrase; no code judgement.

**Files:**
- Modify: `docs/claude/testing-cost.md` (new section above `## Change-aware selection (\`changed\`)`; the stale path in `## A second load-sensitive test: \`test_analytics_perf\``)
- Modify: `AGENTS.md` (one paragraph in `## Testing and long-running work`)
- Modify: `tests/dev/test_agents_md_size.py` (one phrase appended to `KEPT`)
- Modify, only if Step 6 finds a hit: the `.claude/skills/**`, `.claude/agents/**`, `docs/claude/*.md` file citing a deleted or moved test path, and the Codex copies `python scripts/dev/sync_codex.py` regenerates

**Interfaces:**
- Consumes: `tests/_contracts/__init__.py::registry_params`, `assert_registry_complete` (V268-16); `select_tests.CONTRACT_PREFIXES` (V268-16); the `frontend/src/testing/*.contract.ts` files and their `describe<X>Contract` exports (V268-48); `protect.INVARIANT_MARKER = "invariant"`, the keep file's three tables (V268-1); the CLI subcommands `report`, `gate`, `mutate` (V268-9, V268-11, V268-12b) and `node frontend/scripts/test-audit.mjs` (V268-42b).
- Produces: the section `## Writing tests that don't duplicate` in `docs/claude/testing-cost.md` (V268-50b's close-out and later skills cite it by that heading); the `AGENTS.md` paragraph opening `**Write tests that don't duplicate**`; `KEPT` phrase `"a behaviour shared by several implementations goes in a contract helper"`.

- [ ] **Step 1: Confirm the folders the docs will name**

```bash
git ls-files tests/_contracts frontend/src/testing frontend/src/app/testing | grep -E "contract|__init__"
git log --oneline --grep "V268-48" -n 5
```

Expected: `tests/_contracts/__init__.py` plus one `tests/_contracts/<feature>_contract.py` per backend CONTRACT merge, and the frontend `*.contract.ts` files under `frontend/src/testing/`. If they sit under `frontend/src/app/testing/` instead (V268-48's commit message records the fallback), use that folder in every text of Steps 3 and 4 in place of `frontend/src/testing/`. If Phase 2 produced no backend contract file, the texts stay as written: they describe the pattern, not a list.

- [ ] **Step 2: Write the failing guard**

In `tests/dev/test_agents_md_size.py`, append one entry as the last item of the `KEPT` tuple (after `"Dispatch \`task-implementer\` at the plan task's \`**Model:**\` tier",`):

```python
    "a behaviour shared by several implementations goes in a contract helper",
```

Run: `python scripts/dev/testrun.py file tests/dev/test_agents_md_size.py`
Expected: FAIL — `test_condensing_kept_the_rule[a behaviour shared by several implementations goes in a contract helper]` fails (the phrase is not in `AGENTS.md` yet); every other case passes.

- [ ] **Step 3: Add the section to `docs/claude/testing-cost.md`**

Insert this block directly above the line `## Change-aware selection (\`changed\`)` (one blank line before and after it):

````markdown
## Writing tests that don't duplicate

v268 merged and retired the copies the suite had grown (spec
`docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md`, before/after
numbers in its `## Results`). These rules keep it from growing them back. They
apply to every new test, backend and frontend.

- **Parametrize first.** Two tests that differ only in literals are one test:
  `@pytest.mark.parametrize("arg, expected", [...], ids=[...])` with readable
  ids, so a failure still names its case; frontend `it.each` / `describe.each`.
  The id or the docstring keeps the provenance (bug, plan id or reason) each
  case came from.
- **A behaviour shared by several implementations goes in a contract helper,**
  not one copy per implementation. Backend: a non-`Test` base class in
  `tests/_contracts/<feature>_contract.py` (a helper, not `test_*.py`, so it
  belongs to no suite), run by each feature file as
  `class Test<Feature>Contract(<Feature>Contract): pass`; the per-class file
  keeps only what is specific to that class. Test ids name the implementation.
  Where a registry exists (edge modules, strategies, stores), build the case
  list with `tests._contracts.registry_params(<registry names>)` and pin it
  with `tests._contracts.assert_registry_complete(registry, covered, what=...)`,
  so a new registry entry without a contract case fails instead of going
  unguarded. A change under `tests/_contracts/` makes `testrun.py changed`
  widen to the full selection (`select_tests.CONTRACT_PREFIXES`): a contract
  reaches every implementation. Frontend:
  `frontend/src/testing/<feature>.contract.ts` exports
  `describe<X>Contract(name, make)` and imports `describe`/`it`/`expect` from
  `'vitest'` explicitly (`tsconfig.app.json` compiles the folder, so no Node
  API there either). `ls tests/_contracts frontend/src/testing` lists the
  existing contracts: extend one before writing a new one.
- **Setup repeated in three or more files becomes a factory or builder** in
  the narrowest `conftest.py` the files share (never the root
  `tests/conftest.py`, which every suite loads). A fixture another directory
  imports by name keeps its name.
- **Guards are marked, never merged.** A test that pins lookahead, parity,
  cache choice, training-data point-in-time or a seed carries
  `@pytest.mark.invariant` (function, class or module `pytestmark`).
  `tests/hooks/`, `tests/dev/` and
  `tests/backtesting/test_preregistration_ledger_file.py` are protected by
  path in code (`scripts/dev/testaudit/protect.py::PROTECTED_PREFIXES`); other
  guards are `[protected]` entries in `tests/.audit-keep.toml`. Coverage cannot
  see what these guard, so the audit never lists them in any bucket. Renaming a
  protected test adds an `"old node id" = "new node id"` line under
  `[renamed]`, or `test_audit.py inventory --check` reports it missing.
- **The keep list is the memory of decisions.** A candidate the audit lists
  but that must stay (it gives the more precise failure, it guards an optional
  import, ...) gets one `"node id or path" = "reason"` line under `[keep]` in
  `tests/.audit-keep.toml`; later reports exclude it. Never a bare key without
  a reason.
- **Check before adding a near-copy.**
  `python scripts/dev/test_audit.py analyse <suite> && python scripts/dev/test_audit.py report`
  (backend; `DUP`/`SUBSUMED` need the suite's `.test-audit/<suite>.coverage`
  from `test_audit.py collect <suite>`) and `node frontend/scripts/test-audit.mjs`
  (frontend) list `PARAM`, `CONTRACT`, `DUP`, `SUBSUMED` and `RETIRED-*`
  candidates. A deletion or merge of an existing test goes through the five-step
  gate of the v268 spec § 3 (`test_audit.py gate`, the named `old -> new`
  commit message, `test_audit.py mutate` for `DUP`/`SUBSUMED`, the suite green
  with a function count that does not rise, `git grep` of the file's path and
  module clean).
````

- [ ] **Step 4: Fix the stale timing-test path**

In `docs/claude/testing-cost.md`, section `## A second load-sensitive test: \`test_analytics_perf\``, replace

```markdown
`tests/test_analytics_perf.py::test_build_snapshot_5000_trades_under_2_seconds`
```

with

```markdown
`tests/analytics/test_analytics_perf.py::test_build_snapshot_5000_trades_under_2_seconds`
```

Check the test still has that name, and that no other doc cites the old path:

```bash
git grep -n "def test_build_snapshot_5000_trades_under_2_seconds" -- tests/analytics/test_analytics_perf.py
git grep -n "tests/test_analytics_perf" -- docs/claude AGENTS.md CLAUDE.md .claude .agents
```

Expected: one hit for the first command; none for the second. If a Phase 2 batch renamed the test, cite the name the first command's file now defines (`git grep -n "def test_build_snapshot" tests/analytics/`).

- [ ] **Step 5: Add the condensed mirror to `AGENTS.md`**

In `AGENTS.md`, section `## Testing and long-running work`, insert this paragraph directly after the paragraph that ends `Detail: \`docs/claude/testing-cost.md\` § Test suites.` (one blank line before and after):

```markdown
**Write tests that don't duplicate** (v268): parametrize first (readable
`ids=`, frontend `it.each`); a behaviour shared by several implementations goes
in a contract helper (`tests/_contracts/<feature>_contract.py`, cases from the
registry; `frontend/src/testing/<feature>.contract.ts`); setup in 3+ files
becomes a factory in the narrowest shared `conftest.py`; `invariant`-marked and
`[protected]` tests (`tests/.audit-keep.toml`) are never merged or deleted.
Detail: `docs/claude/testing-cost.md` § Writing tests that don't duplicate.
```

Run: `python scripts/dev/testrun.py file tests/dev/test_agents_md_size.py`
Expected: PASS, every case. If `test_agents_md_fits_the_codex_limit` fails (another plan grew `AGENTS.md` since this plan was written; it had about 750 bytes of headroom), replace the paragraph with this shorter one, which keeps the guarded phrase, and run again:

```markdown
**Write tests that don't duplicate** (v268): parametrize first; a behaviour
shared by several implementations goes in a contract helper
(`tests/_contracts/`, `frontend/src/testing/`); never merge `invariant` or
`[protected]` tests. Detail: `testing-cost.md` § Writing tests that don't duplicate.
```

Never drop or shorten another `KEPT` passage to make room.

- [ ] **Step 6: Align skills, agents and docs with deleted or moved test files**

Every batch's gate step 5 already `git grep`-ed its own deletions; this sweep confirms nothing slipped through between batches.

```bash
base=$(git merge-base main HEAD)
git diff --name-status --diff-filter=DR "$base"..HEAD -- tests frontend/src > .test-audit/moved_tests.txt
wc -l < .test-audit/moved_tests.txt
python - <<'EOF'
import subprocess
from pathlib import Path

rows = [line.split("\t") for line in Path(".test-audit/moved_tests.txt").read_text(encoding="utf-8").splitlines() if line]
old_paths = sorted({row[1] for row in rows})
where = ["docs/claude", "AGENTS.md", "CLAUDE.md", ".claude/skills", ".claude/agents", "scripts/dev"]
hits = 0
for path in old_paths:
    for needle in (path, Path(path).stem):
        if needle.startswith("test_") or "/" in needle:
            out = subprocess.run(["git", "grep", "-n", "-F", needle, "--", *where], capture_output=True, text=True).stdout
            for line in out.splitlines():
                hits += 1
                print(f"{path}: {line}")
print(f"stale citations: {hits}")
EOF
```

Expected: `stale citations: 0`. For each hit, edit the citing file to the surviving test (`git log --oneline -S "<old path>" "$base"..HEAD` finds the batch commit; its message names `old_test -> surviving_test[id]`). If any file under `.claude/skills/` or `.claude/agents/` changed, run `python scripts/dev/sync_codex.py` and add the regenerated `.agents/`/`.codex/` files to the commit.

- [ ] **Step 7: Verify**

```bash
python scripts/dev/testrun.py file tests/dev/test_agents_md_size.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python scripts/dev/doc_section.py docs/claude/testing-cost.md "Writing tests that don't duplicate"
git status --short
```

Expected: both runs `0 failed`, `0 xfailed`; the section prints; `git status` lists `docs/claude/testing-cost.md`, `AGENTS.md`, `tests/dev/test_agents_md_size.py` and only the Step 6 files, nothing else.

- [ ] **Step 8: Commit**

```bash
git add docs/claude/testing-cost.md AGENTS.md tests/dev/test_agents_md_size.py
git commit -m "docs(testing): writing tests that don't duplicate -- contract helpers, factories, parametrize-first, keep list; AGENTS.md mirror; timing-test path (V268-49)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

Add the Step 6 files to the same `git add` when there were hits (the Codex mirror rule: a `.claude/` change ships its regenerated copy in the same commit).

# Done when

### Task V268-50: Done-when checks in the worktree: fresh report, protected inventory, coverage vs the Phase 0 baseline

**Model:** sonnet — runs finished tools suite by suite and judges their output against fixed rules; every script is given, but a coverage drop needs reading which test lost it.

**Files:**
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → new `### Done when` subsection, appended after the last existing subsection)
- Not modified: `docs/superpowers/results/2026-12-07-v268-protected-inventory.json` stays the Phase 0 truth; renames are followed through `tests/.audit-keep.toml` `[renamed]`, so the file is never rewritten here
- Local only (gitignored, never committed): `.test-audit/final.started`, `.test-audit/done_when.py`, `.test-audit/coverage_drops.py`, their `.txt` outputs

**Interfaces:**
- Consumes: CLI `collect`, `analyse`, `report`, `inventory --check`, `coverage-diff` (V268-3, V268-6, V268-9, V268-11); `report.load_analysis` (V268-9); `protect.load_keep` → `KeepList(protected, keep, renamed)` (V268-1); `inventory.load_inventory` (V268-3); `testaudit.AUDIT_DIR`, `BASELINE_DIR`, `REPO`; `suites.names`; `node frontend/scripts/test-audit.mjs` (V268-42b); the `### Phase 0 baseline (<date>, worktree HEAD <hash>)` heading (V268-13).
- Produces: the spec's `### Done when (<date>, worktree HEAD <hash>)` with the checks table (the `CI green` row reads `pending: V268-50b`); V268-50b fills that row and appends `#### Before / after`, `#### Per suite after` and `#### CI seconds`.

- [ ] **Step 1: Check the preconditions**

```bash
git log --oneline main..HEAD | grep -cE "\(V268-[0-9]+b?\)"
git log --oneline -n 5 | grep "V268-49"
tail -n 40 .superpowers/sdd/progress.md
git status --short
```

Expected: V268-49 is committed; every Phase 1–3 task (V268-14..V268-48 with their `b` rows) has either a commit or a `no candidates` line in `progress.md`; `git status` is clean. A task with neither is a stop: report it to the controller.

- [ ] **Step 2: Top up the local database**

Run `/replicate-prod-db` (shared `swing-db` container, port 56789, `.env` credentials, never printed). Without it the DB suites skip and their coverage is missing from the fresh collection, which would show as false drops in Step 6.

- [ ] **Step 3: Start a fresh collection without touching the baseline**

On the first attempt only (`.test-audit/final.started` absent), clear the working checkpoints so `collect` re-runs every suite; `baseline/` is never written by `collect` once it exists:

```bash
test -f .test-audit/final.started && echo "resume: keep every .done.json" || python - <<'EOF'
from pathlib import Path
audit = Path(".test-audit")
gone = [p.unlink() or p.name for p in audit.glob("*.done.json")]
(audit / "final.started").write_text("v268 V268-50 fresh collection\n", encoding="utf-8")
print(f"cleared {len(gone)} checkpoint(s)")
EOF
```

Then dispatch the `test-runner` agent once per suite from `python scripts/dev/testrun.py suites`, in manifest order, one dispatch at a time (never two at once), each with exactly:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py collect <suite>
```

and ask for the one result line back. Append each line to `.superpowers/sdd/progress.md` (`V268-50 collect <suite>: ...`): with `.done.json` that is the resume point. A suite with `rc != 0` is red: run `python scripts/dev/testrun.py suite <suite>`; red there too means a batch broke it — report the failing ids to the controller and stop (no done-when check can pass on a red suite).

- [ ] **Step 4: Check the collection is complete and the baseline untouched**

```bash
python - <<'EOF'
import sys
from pathlib import Path
sys.path.insert(0, "scripts/dev")
import suites
audit = Path(".test-audit")
started = (audit / "final.started").stat().st_mtime
names = set(suites.names())
missing = [f"{n}{s}" for n in sorted(names) for s in (".coverage", ".done.json") if not (audit / f"{n}{s}").is_file()]
extra = sorted(p.name for p in audit.glob("*.coverage") if not p.name.endswith(".after.coverage") and p.stem not in names)
touched = sorted(p.name for p in (audit / "baseline").glob("*") if p.stat().st_mtime > started)
print("missing:", missing or "none")
print("stale working coverage of suites no longer in tests/suites.toml:", extra or "none")
print("baseline files written after the fresh start:", touched or "none")
EOF
```

Expected: `none` three times. A stale working coverage file (a suite renamed or split by a batch) is moved aside, not deleted — `mkdir -p .test-audit/retired-suites && mv .test-audit/<old>.coverage .test-audit/retired-suites/` — because `coverage-diff` unions every `*.coverage` in the after dir and an old file would hide a real drop. A baseline file written after the start means `baseline/` was regenerated: stop and report to the controller (the Phase 0 comparison is lost for that suite).

- [ ] **Step 5: Fresh analysis and the report check**

```bash
python scripts/dev/test_audit.py analyse
python scripts/dev/test_audit.py report --top 40
node frontend/scripts/test-audit.mjs
```

Create `.test-audit/done_when.py`:

```python
"""v268 V268-50: Done when #1 -- the fresh reports hold no candidate outside [keep]. Run from the worktree root.

The analysis already drops [protected], [keep] and invariant tests, so every candidate still listed
is a failure: DUP, PARAM, RETIRED-DEAD and RETIRED-WITNESS must be empty, and a CONTRACT or SUBSUMED
candidate the batches chose not to merge must sit on [keep] with a reason (and so be gone here).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "scripts/dev")
from testaudit import AUDIT_DIR, report  # noqa: E402
from testaudit.protect import load_keep  # noqa: E402

MUST_BE_EMPTY = frozenset({"RETIRED-DEAD", "RETIRED-WITNESS", "PARAM", "DUP"})


def _why(bucket: str) -> str:
    return "bucket must be empty" if bucket in MUST_BE_EMPTY else "not merged and not on [keep]"


def backend_problems() -> list[str]:
    out = []
    for suite, cands in sorted(report.load_analysis().items()):
        out += [f"backend {suite} {c.bucket} ({_why(c.bucket)}): {', '.join(c.nodeids)} -- {c.detail}" for c in cands]
    return out


def frontend_problems() -> list[str]:
    data = json.loads((AUDIT_DIR / "frontend-analysis.json").read_text(encoding="utf-8"))
    return [f"frontend {c['bucket']} ({_why(c['bucket'])}): {', '.join(c['ids'])} -- {c['detail']}"
            for c in data["candidates"]]


def keep_problems() -> list[str]:
    keep = load_keep()
    tables = {"protected": keep.protected, "keep": keep.keep, "renamed": keep.renamed}
    return [f"tests/.audit-keep.toml [{name}] {key!r} has no reason/target"
            for name, entries in tables.items() for key, value in entries.items() if not str(value).strip()]


def main() -> int:
    problems = backend_problems() + frontend_problems() + keep_problems()
    for line in problems:
        print(line)
    print("DONE-WHEN REPORT: " + ("PASS" if not problems else f"FAIL ({len(problems)})"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
```

Run: `python .test-audit/done_when.py > .test-audit/done_when.txt; echo rc=$?; tail -n 1 .test-audit/done_when.txt`
Expected: `rc=0`, `DONE-WHEN REPORT: PASS`. On `FAIL`, read the listed lines: a candidate here is new since its group's batch ran (another plan landed tests meanwhile) or a batch left it unrecorded. **Do not merge or delete tests in this task** — a merge needs its own gated batch. Report the lines to the controller, who re-dispatches the owning group's Phase 2 or Phase 3 task (its procedure merges the candidate or keep-lists it with a reason); then rerun Step 5.

- [ ] **Step 6: Protected inventory**

```bash
python scripts/dev/test_audit.py inventory --check
```

Expected: exit 0 and `protected tests: N, invariant marker: M` with `N` not below the Phase 0 `protected tests (inventory)` total. A `MISSING <id>` line is a stop: `git log --oneline -S "<test name>" main..HEAD` finds the batch that removed or renamed it; a rename gets its `"old" = "new"` line under `[renamed]` in its own commit (`test(audit): v268 record protected rename <old> -> <new> (V268-50)`), a deletion is reported to the controller (a protected test was never a candidate, so a batch broke the rule).

- [ ] **Step 7: Coverage against the Phase 0 baseline**

```bash
python scripts/dev/test_audit.py coverage-diff --before-dir .test-audit/baseline --after-dir .test-audit > .test-audit/coverage_diff.txt; echo rc=$?; tail -n 1 .test-audit/coverage_diff.txt
```

`rc=0` (`modules with a drop: 0`) passes; skip to Step 8. `coverage-diff` compares line numbers, so a module another plan edited since the Phase 0 baseline shows drops that are only shifted lines. Create `.test-audit/coverage_drops.py` to sort the `DROP` lines into real drops and shifted ones:

```python
"""v268 V268-50: classify coverage-diff drops. Modules unchanged since the Phase 0 commit compare by
line number (every DROP is real); edited modules compare covered lines by source text, and a lost
line whose text no longer exists in the file was removed by another commit, not by a v268 batch."""
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

from coverage import CoverageData

sys.path.insert(0, "scripts/dev")
from testaudit import AUDIT_DIR, BASELINE_DIR, REPO  # noqa: E402

SPEC = REPO / "docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md"


def phase0_rev() -> str:
    found = re.search(r"### Phase 0 baseline \([^,]+, worktree HEAD (\w+)\)", SPEC.read_text(encoding="utf-8"))
    if not found:
        sys.exit("no '### Phase 0 baseline (<date>, worktree HEAD <hash>)' heading in the spec")
    return found.group(1)


def _rel(path: str) -> str:
    p = Path(path)
    return p.resolve().relative_to(REPO.resolve()).as_posix() if p.is_absolute() else p.as_posix()


def union(directory: Path) -> tuple[dict[str, set[int]], dict[str, dict[int, set[str]]]]:
    lines: dict[str, set[int]] = {}
    contexts: dict[str, dict[int, set[str]]] = {}
    for cov in sorted(directory.glob("*.coverage")):
        if cov.name.endswith(".after.coverage"):
            continue
        data = CoverageData(basename=str(cov))
        data.read()
        for measured in data.measured_files():
            rel = _rel(measured)
            lines.setdefault(rel, set()).update(data.lines(measured) or [])
            for no, ctxs in data.contexts_by_lineno(measured).items():
                contexts.setdefault(rel, {}).setdefault(no, set()).update(c for c in ctxs if c)
    return lines, contexts


def _text(rev: str | None, rel: str) -> list[str]:
    if rev is None:
        return (REPO / rel).read_text(encoding="utf-8").splitlines()
    shown = subprocess.run(["git", "show", f"{rev}:{rel}"], capture_output=True, text=True, encoding="utf-8")
    return shown.stdout.splitlines() if shown.returncode == 0 else []


def _texts(source: list[str], numbers: set[int]) -> Counter:
    return Counter(source[n - 1].strip() for n in numbers if 0 < n <= len(source))


def real_lost(rel: str, rev: str, before: dict, after: dict) -> list[int]:
    old_src, new_src = _text(rev, rel), _text(None, rel)
    lost_text = _texts(old_src, before.get(rel, set())) - _texts(new_src, after.get(rel, set()))
    still_there = {line.strip() for line in new_src}
    keep_text = {t for t in lost_text if t in still_there}
    return sorted(n for n in before.get(rel, set()) if 0 < n <= len(old_src) and old_src[n - 1].strip() in keep_text)


def main() -> int:
    rev = phase0_rev()
    dropped = re.findall(r"^DROP (.+?): ", (AUDIT_DIR / "coverage_diff.txt").read_text(encoding="utf-8"), re.M)
    before, before_ctx = union(BASELINE_DIR)
    after, _ = union(AUDIT_DIR)
    real = 0
    for path in dropped:
        rel = _rel(path)
        changed = subprocess.run(["git", "diff", "--quiet", rev, "HEAD", "--", rel]).returncode != 0
        if changed:
            lost = real_lost(rel, rev, before, after)
            if not lost:
                print(f"SHIFTED {rel}: edited since {rev}, every lost line's text is gone from the file")
                continue
        else:
            lost = sorted(before.get(rel, set()) - after.get(rel, set()))
        real += 1
        tests = sorted({t for n in lost for t in before_ctx.get(rel, {}).get(n, set())})[:8]
        what = f"lines {lost[:20]}" if lost else "arcs only (see coverage_diff.txt)"
        print(f"REAL {rel}: {what} -- covered at baseline by {tests}")
    print(f"real drops: {real} of {len(dropped)} module(s)")
    return 1 if real else 0


if __name__ == "__main__":
    sys.exit(main())
```

Run: `python .test-audit/coverage_drops.py > .test-audit/coverage_drops.txt; echo rc=$?; tail -n 1 .test-audit/coverage_drops.txt`
Expected: `real drops: 0 of N module(s)`. An unchanged module that lost arcs but no line prints `REAL ...: arcs only`. For every `REAL` line, the baseline test ids it prints name the tests that covered the lost lines: `git log --oneline -S "<test name>" main..HEAD` finds the batch that removed them. **Stop and report each REAL module, its lines and the batch commit to the controller**; the fix (restore the lost assertion into the survivor, gated as its own batch) belongs to the owning group's task, not to this one. When Step 7 passes on `SHIFTED` lines only, record their count for Step 8.

- [ ] **Step 8: Write `### Done when` into `## Results`**

In `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md`, append at the end of `## Results` (after the last subsection, before end of file):

```markdown
### Done when (<YYYY-MM-DD>, worktree HEAD <short hash>)

Fresh collection of every suite (`test_audit.py collect`, after `/replicate-prod-db`), compared with the
Phase 0 baseline in `.test-audit/baseline/` (never re-taken).

| check | result |
|---|---|
| Fresh report: `DUP`, `PARAM`, `RETIRED-DEAD`, `RETIRED-WITNESS` empty; every other candidate on `[keep]` with a reason (backend and frontend) | PASS (`done_when.py`) |
| Every Phase 0 protected test exists (node id or `[renamed]`) | PASS: <N> protected, <R> followed through `[renamed]` |
| No module's line+branch coverage below the Phase 0 baseline | PASS: 0 real drops; <S> module(s) edited by other plans since <phase0 hash> compared by source text |
| Frontend coverage | held per batch by the V268-43 gate (`compare --promote`, part 9); the frontend has no Phase 0 per-test baseline (spec §1) |
| CI green | pending: V268-50b |

Before/after counts and CI seconds: V268-50b (on `main`, after the merge).
```

Fill the date (`date -u +%F`), the hash (`git rev-parse --short HEAD`), `N` from Step 6, `R` from `python -c "import sys; sys.path.insert(0, 'scripts/dev'); from testaudit.protect import load_keep; print(len(load_keep().renamed))"`, and `S` from Step 7 (`0` when `coverage-diff` already passed).

- [ ] **Step 9: Verify and commit**

```bash
python scripts/dev/test_audit.py inventory --check
python scripts/dev/doc_section.py docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md Results
git status --short
```

Expected: `--check` exits 0; the Results section shows `### Done when` with the checks table; `git status` lists only the spec (plus `tests/.audit-keep.toml` only if Step 6 recorded a rename in its own commit already — then it is clean here).

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): done-when checks -- fresh report empty outside [keep], protected inventory intact, no coverage drop vs Phase 0 (V268-50)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

Tell the controller the branch is ready to merge: V268-50b runs on `main` after the merge and push.

### Task V268-50b: On `main` after the merge: CI green, before/after counts and CI seconds into `## Results`, guide check

**Model:** sonnet — watches a CI run and turns gh and audit output into tables with given scripts; a red job needs judgement on whether v268 caused it.

Split from V268-50 at the 20 KB cap; it runs in the **main checkout on `main`**, once the controller has merged the v268 branch and pushed (CI runs only on a push to `main`). The worktree still exists (close-out removes it after this task).

**Files:**
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Done when`: the `CI green` row, then `#### Before / after`, `#### Per suite after`, `#### CI seconds`, `#### Guide`)
- Modify, only when CI is red because of a v268 batch: the failing test file (fixed and re-run alone)
- Local only (gitignored by V268-1's `.gitignore` entry, never committed): `.test-audit/phase0-tree/`, `.test-audit/frontend-analysis.json`, `.test-audit/after_counts.py`, `.test-audit/ci_seconds.py`, `.test-audit/ci-watch.log`, their `.md` outputs

**Interfaces:**
- Consumes: V268-50's `### Done when (<date>, worktree HEAD <hash>)` with the row `| CI green | pending: V268-50b |`; the `### Phase 0 baseline (<date>, worktree HEAD <hash>)` heading and its `#### Per suite` table (`| suite | functions | files | ...`, V268-13); `testaudit.AUDIT_DIR`, `REPO`, `inventory.load_inventory`, `protect.load_keep` (V268-1, V268-3); `suites.names`, `paths_for`, `test_files`, `count_tests`; `node frontend/scripts/test-audit.mjs [--repo <dir>]` (V268-42b); `scripts/dev/guide_sources.py <base>..<head>`; CI job names `backend-test (<suite>)`, `frontend-test` with step `Unit tests` (`.github/workflows/deploy.yml`).
- Produces: the finished `## Results` the close-out reads; the line `guide: <verdict>` the close-out commit message reuses.

- [ ] **Step 1: Find the before and after commits**

```bash
git branch --show-current
git status --short
first=$(git log --reverse --format=%H --grep "(V268-1)" main | head -n 1)
last=$(git log --format=%H --grep "(V268-50)" main | head -n 1)
before=$(git rev-parse "$first^")
echo "first=$first last=$last before=$before head=$(git rev-parse HEAD)"
printf 'before=%s
last=%s
' "$before" "$last" > .test-audit/v268-shas.env
git log origin/main --oneline -n 1
```

Expected: branch `main`, a clean tree (besides other sessions' unrelated files — never touch those), both commits found, and `origin/main` contains `$last` (`git merge-base --is-ancestor "$last" origin/main && echo pushed`). Not pushed yet is a stop: the controller pushes first. Shell variables do not survive between commands: every later command that uses `$before` or `$last` starts with `. .test-audit/v268-shas.env`. Also save the hashes in `.superpowers/sdd/progress.md` (`V268-50b before=<...> last=<...>`).

- [ ] **Step 2: Pick the two CI runs**

```bash
. .test-audit/v268-shas.env
gh run list --workflow deploy.yml --branch main --limit 60 --json databaseId,headSha,conclusion,status,createdAt > .test-audit/ci-runs.json
python - "$before" "$last" <<'EOF'
import json
import subprocess
import sys

before, last = sys.argv[1], sys.argv[2]
runs = json.load(open(".test-audit/ci-runs.json", encoding="utf-8"))


def ancestor(a: str, b: str) -> bool:
    return subprocess.run(["git", "merge-base", "--is-ancestor", a, b], capture_output=True).returncode == 0


old = next((r for r in runs if r["conclusion"] == "success" and ancestor(r["headSha"], before)), None)
new = [r for r in runs if ancestor(last, r["headSha"])]
print("BEFORE", old and (old["databaseId"], old["headSha"][:9], old["createdAt"]))
for r in sorted(new, key=lambda r: r["createdAt"]):
    print("AFTER-CANDIDATE", r["databaseId"], r["headSha"][:9], r["status"], r["conclusion"])
EOF
```

Expected: one `BEFORE` run (the last green run on `main` before v268's first commit; `None` means it is older than 60 runs: rerun with `--limit 200`) and at least one `AFTER-CANDIDATE` (runs on commits containing V268-50). The **after run** is the oldest after-candidate; it may still be `in_progress`.

- [ ] **Step 3: Watch the after run to green**

When the after run is not `completed`, watch it in the background (Bash with `run_in_background: true`, never a foreground sleep) and wait for its notification:

```bash
gh run watch <after id> --exit-status --interval 60 > .test-audit/ci-watch.log 2>&1
```

Then `gh run view <after id> --json conclusion,url`: `success` → Step 4. A failure:

```bash
gh run view <after id> --log-failed > .test-audit/ci-failed.log 2>&1; grep -nE "FAILED|ERROR|failed" .test-audit/ci-failed.log | head -n 30
```

Use `superpowers:systematic-debugging`. A failure in a test file a v268 batch touched (`. .test-audit/v268-shas.env; git log --oneline "$before".."$last" -- <file>`) is v268's to fix: fix it in the test only (no production change, index Global Constraints), re-run it alone (`python scripts/dev/testrun.py file <test file>`, DB tests after `/replicate-prod-db`), commit on `main` (`test(<area>): fix <test> after v268 batch <hash> (V268-50b)` with the trailer), ask the controller to push, and watch the new run from Step 2. A known load-sensitive timeout (`testing-cost.md`: `test_analytics_perf`, the `ng test` worker-start timeout) is re-run with `gh run rerun <after id> --failed` once. Anything else (a file v268 never touched) is reported to the controller with the log lines; the after run is then the first fully green one.

- [ ] **Step 4: CI seconds before and after**

Create `.test-audit/ci_seconds.py`:

```python
"""v268 V268-50b: per-suite CI job seconds and frontend `ng test` seconds, before vs after."""
import json
import subprocess
import sys
from datetime import datetime


def _secs(item: dict) -> int:
    start, end = (datetime.fromisoformat(item[k].replace("Z", "+00:00")) for k in ("startedAt", "completedAt"))
    return int((end - start).total_seconds())


def timings(run_id: str) -> dict[str, int]:
    out = subprocess.run(["gh", "run", "view", run_id, "--json", "jobs"], capture_output=True, text=True, check=True)
    found = {}
    for job in json.loads(out.stdout)["jobs"]:
        if job["name"].startswith("backend-test (") or job["name"] == "frontend-test":
            found[job["name"]] = _secs(job)
        if job["name"] == "frontend-test":
            step = next((s for s in job["steps"] if s["name"] == "Unit tests"), None)
            if step:
                found["frontend-test: Unit tests (ng test)"] = _secs(step)
    return found


def main(before: str, after: str) -> None:
    old, new = timings(before), timings(after)
    backend = [n for n in sorted(set(old) | set(new)) if n.startswith("backend-test (")]
    print(f"Runs: before {before}, after {after}.\n")
    print("| job | before s | after s | change |\n|---|---|---|---|")
    for name in [*backend, "frontend-test", "frontend-test: Unit tests (ng test)"]:
        a, b = old.get(name), new.get(name)
        change = f"{b - a:+d}" if a is not None and b is not None else "-"
        print(f"| {name} | {a if a is not None else '-'} | {b if b is not None else '-'} | {change} |")
    for label, pick in (("backend job-seconds (sum)", sum), ("backend critical path (max)", max)):
        a = pick(old[n] for n in backend if n in old)
        b = pick(new[n] for n in backend if n in new)
        print(f"| {label} | {a} | {b} | {b - a:+d} |")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
```

Run: `python .test-audit/ci_seconds.py <before id> <after id> > .test-audit/ci_seconds.md`
Expected: one row per `backend-test (<suite>)` job (a suite that exists on one side only shows `-` on the other), the `frontend-test` job, its `Unit tests` step, and the two backend totals. Job seconds swing with runner load (`testing-cost.md` § Measuring is fragile): record them as measured, one run each side, no re-runs to chase a better number.

- [ ] **Step 5: Before/after test counts**

Export the Phase 0 tree's frontend and run the current audit CLI over it (static, seconds), so both frontend sides use the same tool; then the current tree:

```bash
rev=$(python -c "import re;print(re.search(r'### Phase 0 baseline \([^,]+, worktree HEAD (\w+)\)', open('docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md', encoding='utf-8').read()).group(1))")
rm -rf .test-audit/phase0-tree && mkdir -p .test-audit/phase0-tree
git archive "$rev" frontend/src tests/.audit-keep.toml | tar -x -C .test-audit/phase0-tree
node frontend/scripts/test-audit.mjs --repo .test-audit/phase0-tree
node frontend/scripts/test-audit.mjs
```

Expected: two `frontend audit: <n> spec files, <t> tests, ...` lines; the first wrote `.test-audit/phase0-tree/.test-audit/frontend-analysis.json`, the second `.test-audit/frontend-analysis.json`. `git archive` failing on `$rev` means the branch was squash-merged and the hash is gone from `main`: run the same command with `git -C .claude/worktrees/v268-test-consolidation archive "$rev" ...`.

Create `.test-audit/after_counts.py` (prints Markdown, writes nothing):

```python
"""v268 V268-50b: before/after test counts for ## Results. Run from the main checkout root."""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, "scripts/dev")
import suites  # noqa: E402
from testaudit import AUDIT_DIR, REPO  # noqa: E402
from testaudit.inventory import load_inventory  # noqa: E402
from testaudit.protect import load_keep  # noqa: E402

SPEC = REPO / "docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md"


def phase0_suites() -> dict[str, tuple[int, int]]:
    block = SPEC.read_text(encoding="utf-8").split("#### Per suite\n", 1)[1].split("\n#", 1)[0]
    rows = re.findall(r"^\| ([\w-]+) \| (\d+) \| (\d+) \|", block, re.M)
    return {name: (int(funcs), int(files)) for name, funcs, files in rows}


def now_suites() -> dict[str, tuple[int, int]]:
    out = {}
    for name in suites.names():
        paths = suites.paths_for(name)
        out[name] = (suites.count_tests(paths), len({f for p in paths for f in suites.test_files(p)}))
    return out


def _fe(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def table(head: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return "\n".join(lines + ["| " + " | ".join(str(c) for c in row) + " |" for row in rows])


def _row(label: str, before: int, after: int) -> list:
    return [label, before, after, f"{after - before:+d}"]


def main() -> None:
    old, new = phase0_suites(), now_suites()
    fe_old = _fe(AUDIT_DIR / "phase0-tree" / ".test-audit" / "frontend-analysis.json")
    fe_new = _fe(AUDIT_DIR / "frontend-analysis.json")
    keep, protected = load_keep(), len(load_inventory())
    print("#### Before / after\n")
    print(table(["measure", "before (Phase 0)", "after", "change"], [
        _row("backend test functions", sum(v[0] for v in old.values()), sum(v[0] for v in new.values())),
        _row("backend test files", sum(v[1] for v in old.values()), sum(v[1] for v in new.values())),
        _row("frontend spec files", fe_old["specFiles"], fe_new["specFiles"]),
        _row("frontend tests (it/test records)", fe_old["tests"], fe_new["tests"]),
        _row("protected tests (all present, V268-50)", protected, protected),
        ["`[keep]` entries", "-", len(keep.keep), "-"], ["`[renamed]` entries", "-", len(keep.renamed), "-"]]))
    print("\n#### Per suite after\n")
    gone = ("-", "-")
    print(table(["suite", "functions before", "functions after", "files before", "files after"],
                [[n, old.get(n, gone)[0], new.get(n, gone)[0], old.get(n, gone)[1], new.get(n, gone)[1]]
                 for n in sorted(set(old) | set(new))]))


if __name__ == "__main__":
    main()
```

Run: `python .test-audit/after_counts.py > .test-audit/after_counts.md`
Expected: two Markdown tables; the Phase 0 side is non-empty (an empty `phase0_suites()` means the `#### Per suite` table moved: fix the split marker, not the spec); `backend test functions` change is negative or zero unless plans merged since Phase 0 added more tests than v268 removed (then say so under the table, naming them from `. .test-audit/v268-shas.env; git log --oneline "$before"..HEAD -- tests | grep -v V268`). Check one suite row by hand against `python scripts/dev/testrun.py suites`.

- [ ] **Step 6: Guide check**

```bash
. .test-audit/v268-shas.env
python scripts/dev/guide_sources.py "$before".."$last"
```

Expected: `guide: no chapter sources touched` (v268 changes no production code). If a chapter is listed, read `git diff "$before".."$last" -- <its listed sources>`: test-only or docs-only changes are `guide: no reader-visible change`; anything a reader of that chapter would see is reported to the controller (close-out Step 5b then updates the chapter). Keep the printed verdict for Step 7.

- [ ] **Step 7: Fill `## Results`**

In `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md`, in `### Done when`:

1. Replace the row `| CI green | pending: V268-50b |` with `| CI green | PASS: run <after id> on <short sha> (<run url>) |` (the url from `gh run view <after id> --json url`).
2. Replace the line `Before/after counts and CI seconds: V268-50b (on \`main\`, after the merge).` with:

```markdown
Counts and CI seconds taken on `main` at <short HEAD hash>, <YYYY-MM-DD>, after the merge (V268-50b).

<the contents of .test-audit/after_counts.md>

#### CI seconds

<the contents of .test-audit/ci_seconds.md>

#### Guide

`python scripts/dev/guide_sources.py <before>..<last>`: <the verdict from Step 6>.
```

Fill the hashes (`git rev-parse --short`), the date (`date -u +%F`) and paste both files verbatim.

- [ ] **Step 8: Verify and commit on `main`**

```bash
python scripts/dev/doc_section.py docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md Results
git status --short -- docs/superpowers/specs tests frontend
```

Expected: `### Done when` shows every row PASS, then `#### Before / after`, `#### Per suite after`, `#### CI seconds` and `#### Guide`; `git status` lists only the spec (any Step 3 test fix is already committed). Stage only that file: other sessions may have unrelated changes in this tree.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): results -- CI green on the merge, before/after tests and files, per-suite CI and ng test seconds, guide check (V268-50b)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

Do not push. Report to the controller: the commit hash, the after run id, the four before/after totals and the guide verdict; the controller pushes and runs `/close-out` (spec and plan to `implemented/`, worktree removal, the `guide:` line in its commit).
