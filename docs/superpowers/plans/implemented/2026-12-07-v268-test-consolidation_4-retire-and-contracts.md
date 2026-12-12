# v268 — Test consolidation, part 4: Phase 1 retirement (RETIRED-DEAD, RETIRED-WITNESS) and the `tests/_contracts/` package

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-07-v268-test-consolidation-design.md](../specs/2026-12-07-v268-test-consolidation-design.md)
**Index:** [2026-12-07-v268-test-consolidation_0-index.md](2026-12-07-v268-test-consolidation_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Tasks V268-14..V268-16. V268-14 needs V268-13 (the Phase 0 baseline and `.skips.json` of every suite). V268-15 needs V268-14 (the dead sweep first shrinks every later report; both edit `tests/.audit-keep.toml` and `tests/suites.toml`). V268-16 needs only V268-1 and may run beside any task from V268-3 on. All work runs in the worktree `.claude/worktrees/v268-test-consolidation`; every path and command below is relative to that worktree's root. Commits carry author and committer `caominhgiahuy@gmail.com`.

Python listings below separate top-level definitions with one blank line to keep this file compact; write them to disk with PEP 8's two.

Parts 1–3b give these pieces (do not redefine them): `testaudit` (`REPO`, `AUDIT_DIR`, `KEEP_FILE`; importing it puts `scripts/dev` on `sys.path`); `protect.load_keep`, `KeepList`; `shapes.records_for_suite`, `TestRecord` (`nodeid`, `path`, `name`, `imports`); `footprint.load_footprints(cov) -> {nodeid: Footprint}`, `Footprint(lines, arcs)` with `union`, `is_empty`, `suite_union`, `union_of`, `by_module`, `EMPTY`; `collect.suite_file(suite, suffix)`; `buckets.Candidate(bucket, suite, nodeids, survivor, removable, detail)`; `retired.symbol_exists`; `report.analyse`, `load_analysis`, `suite_order`, `write_report`; the CLI `scripts/dev/test_audit.py` with `analyse [suite ...]`, `report [--top N]`, `gate <suite> --before <cov> [--exempt FILE] [--promote]` (prints `GATE PASS`/`GATE FAIL`; exit 0/1/2), `inventory --check`. `.test-audit/<suite>.junit.xml` is the last collected or promoted run of the suite.

Decisions this part fixes (beyond the index contracts):

- **Phase 1 batches are per suite.** One suite's RETIRED-DEAD candidates are one batch and one commit (V268-14); one suite's RETIRED-WITNESS candidates are one batch, one partner question and one commit (V268-15). A suite with no candidates in the bucket gets no commit, only a `no candidates` line in `.superpowers/sdd/progress.md`.
- **Gate runs go through the `test-runner` agent**, one suite per dispatch, never two at once: `python scripts/dev/test_audit.py gate <suite> --before .test-audit/<suite>.coverage --promote` (plus `--exempt <file>` for a witness batch). `--promote` makes the after-run the working state, so the next batch of the same suite gates against it. `.test-audit/baseline/` is never touched.
- **A RETIRED-DEAD candidate is deleted only when it is dead in fact**: its junit status is `skipped` (Handoff: dead tests are skip-guarded today), and `git log -S` shows the missing symbol deleted, not moved. A candidate whose symbol moved (the import is stale but the behaviour lives on), or that passes today, is not deleted: it goes to `[keep]` with the reason and, for a moved symbol, to `## Results` → `Skip-guarded tests on moved symbols` for a separate fix (reviving a test is out of scope here).
- **Reference sweep scope (gate step 5)**: `scripts/`, `tests/`, `.claude/`, `.github/`, `docs/` outside `docs/superpowers/`, `README.md`, `AGENTS.md`, `CLAUDE.md`. Specs and plans under `docs/superpowers/` are historical records and are never rewritten for a deleted test.
- **Witness answers are recorded in this order**: (1) the results doc named by the version's ledger row (`record` field) or, when no row exists, a `docs/superpowers/results/*-<vN>-*.md` file — append a `## Retired test witnesses (v268)` section; (2) only when the version has no ledger row, is not in `tests/backtesting/test_preregistration_ledger_file.py::EXEMPT`, and its results doc states a verdict from `stats.VERDICTS`, also one ledger row through `scripts/reports/preregistration_ledger.py` (ledger rows are never edited and refuse duplicate ids); (3) when neither a results doc nor a row exists, the v268 spec's `## Results` → `### Retired witnesses (Phase 1)` table. Every record quotes the witness's asserted values verbatim.
- **The partner's approval is asked by the controller**, not the implementer (a subagent cannot ask): the implementer stops each witness batch at `NEEDS APPROVAL` with the batch list; the controller asks one `AskUserQuestion` with that list in the question; the implementer is re-dispatched with the answer. Never batch-approve ahead.
- **`tests/_contracts/` widens `testrun.py changed`** through a new `select_tests.CONTRACT_PREFIXES` row in `_widen_for_path`, not through `ESCALATE_PREFIXES`: `testrun.py::should_escalate` reads that tuple for the fast tier, and a contract helper is not render-tier code.

# Phase 1 — Retirement

### Task V268-14: Phase 1a: RETIRED-DEAD sweep, one gated commit per suite

**Model:** sonnet — a scripted batch procedure over a finished report; each deletion is checked by junit status, `git log -S` and the gate, no design calls.

**Files:**
- Delete / modify: the test functions and files listed under `RETIRED-DEAD` in `.test-audit/analysis.json` (one suite per batch; which files is decided by Step 3's checks, not in advance)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not deleted, reason each)
- Modify: `tests/suites.toml` (only when a suite path stops matching any file)
- Modify: `scripts/dev/select_tests.py`, `tests/dev/test_select_tests.py` (only on a reference hit for a deleted file)
- Modify: `scripts/dev/complexity_baseline.json` (`complexity_gate.py --update` drops entries of deleted tests)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 1a — RETIRED-DEAD`)
- Local only (gitignored): `.test-audit/dead_batch.py`, `.test-audit/msg-<suite>.txt`

**Interfaces:**
- Consumes: `report.load_analysis`, `report.analyse`, `report.write_report` (V268-9); `retired.symbol_exists` (V268-8); `collect.suite_file` (V268-6); CLI `gate ... --promote` (V268-11), `inventory --check` (V268-3); `.test-audit/<suite>.junit.xml`, `<suite>.coverage`, `<suite>.skips.json` (V268-13); `suites.names`, `suites.problems`, `suites.count_tests`, `suites.paths_for`.
- Produces: a suite tree with no RETIRED-DEAD candidate outside `[keep]`; working `.test-audit/<suite>.coverage`/`.tests.json`/`.skips.json` promoted per batch (V268-15 and Phase 2 gate against them); the spec's `### Phase 1a — RETIRED-DEAD` section (retired counts, dead production code, skip-guarded tests on moved symbols) that V268-50 reads.

- [ ] **Step 1: Check the preconditions**

```bash
git log --oneline -n 30 | grep -E "\(V268-13\)"
python scripts/dev/test_audit.py inventory --check
python - <<'EOF'
import sys
sys.path.insert(0, "scripts/dev")
import suites
from testaudit import report
from testaudit.collect import suite_file
missing = [n for n in suites.names() if not suite_file(n, ".skips.json").is_file()]
dead = {s: sum(c.removable for c in cs if c.bucket == "RETIRED-DEAD") for s, cs in report.load_analysis().items()}
print("skips missing:", missing or "none")
print("RETIRED-DEAD per suite:", {s: n for s, n in dead.items() if n} or "none")
EOF
```

Expected: the V268-13 commit is listed; `--check` exits 0; `skips missing: none`. The last line is the work list. `RETIRED-DEAD per suite: none` means Phase 1a has nothing to retire: write `V268-14: no candidates` to `.superpowers/sdd/progress.md`, do Step 7 with zero rows, and stop.

- [ ] **Step 2: Write the batch helper (gitignored scratch)**

Create `.test-audit/dead_batch.py`:

```python
"""v268 V268-14: facts for one suite's RETIRED-DEAD batch. Writes nothing to the repo.

Usage: python .test-audit/dead_batch.py <suite>
Per candidate: node ids with their junit status, the missing symbols with where
(if anywhere) a definition of that name lives now and the commit that last
touched it, whether the whole file goes, and repo symbols only the deleted tests
import (possible dead production code). Ends with the commit-message lines.
"""
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict

sys.path.insert(0, "scripts/dev")
from testaudit import report  # noqa: E402
from testaudit.collect import suite_file  # noqa: E402
from testaudit.retired import symbol_exists  # noqa: E402
from testaudit.shapes import records_for_suite  # noqa: E402

PROD = ["swingbot", "scripts", "bot.py", "admin_ui.py"]


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True).stdout.strip()


def junit_status(suite: str) -> dict:
    status = {}
    for case in ET.parse(suite_file(suite, ".junit.xml")).iter("testcase"):
        key = (case.get("classname", ""), case.get("name", "").split("[")[0])
        kind = "skipped" if case.find("skipped") is not None else "passed"
        if case.find("failure") is not None or case.find("error") is not None:
            kind = "failed"
        status.setdefault(key, set()).add(kind)
    return status


def junit_key(nodeid: str) -> tuple:
    path, *rest = nodeid.split("::")
    return (".".join([path[:-3].replace("/", "."), *rest[:-1]]), rest[-1])


def where_now(dotted: str) -> str:
    name = dotted.rsplit(".", 1)[-1]
    hits = git("grep", "-n", "-E", rf"^[[:space:]]*(def|class) {name}[^A-Za-z0-9_]|^{name}[[:space:]]*=", "--", *PROD)
    last = git("log", "-S", name, "--format=%h %as %s", "-n", "1", "--", *PROD)
    return f"defined now: {hits.splitlines()[0] if hits else 'nowhere'} | last touched: {last or '-'}"


def only_here(dotted: str, deleted_files: set) -> bool:
    name = dotted.rsplit(".", 1)[-1]
    users = set(git("grep", "-l", "-w", name, "--", *PROD, "tests").splitlines())
    module = dotted.rsplit(".", 1)[0].replace(".", "/")
    return not {u for u in users if not u.startswith(module) and u not in deleted_files}


def main(suite: str) -> None:
    cands = [c for c in report.load_analysis().get(suite, []) if c.bucket == "RETIRED-DEAD"]
    records = records_for_suite(suite)
    per_file = defaultdict(set)
    for rec in records:
        per_file[rec.path].add(rec.nodeid)
    imports = {rec.nodeid: rec.imports for rec in records}
    status = junit_status(suite)
    lines = []
    for cand in cands:
        path = cand.nodeids[0].split("::")[0]
        whole = set(cand.nodeids) == per_file[path]
        print(f"\n== {path}  ({'WHOLE FILE' if whole else f'{len(cand.nodeids)} of {len(per_file[path])} tests'})")
        print(f"   {cand.detail}")
        for dotted in cand.detail.removeprefix("missing: ").split(", "):
            print(f"   {dotted}: {where_now(dotted)}")
        for nodeid in cand.nodeids:
            print(f"   {sorted(status.get(junit_key(nodeid), {'absent'}))}  {nodeid}")
            lines.append(f"{nodeid} -> retired: dead symbol {cand.detail.removeprefix('missing: ')}")
        live = {d for n in cand.nodeids for d in imports.get(n, ()) if symbol_exists(d)}
        gone = {path} if whole else set()
        for dotted in sorted(d for d in live if only_here(d, gone)):
            print(f"   POSSIBLY DEAD PRODUCTION CODE: {dotted}")
    print("\n-- commit lines --")
    print("\n".join(lines))


if __name__ == "__main__":
    main(sys.argv[1])
```

Run it once on the first suite of Step 1's list: `python .test-audit/dead_batch.py <suite>`. Expected: one `==` block per candidate and a `-- commit lines --` block. A `FileNotFoundError` on `.junit.xml` means the suite was never collected: stop and report it.

- [ ] **Step 3: Decide each candidate of the suite**

For every `==` block, in order:

1. **Every node id must show `['skipped']`.** `['passed']` means the symbol is reached some way the AST check cannot see (e.g. a re-export through `__getattr__` in a parent package): do not delete; add each id to `[keep]` with `"dead-check: passes today; symbol_exists false negative"`. `['failed']` means the suite is red: stop and report.
2. **The symbol must be deleted, not moved.** `defined now: nowhere` plus a `last touched` commit that removed it (`git show <hash> --stat` confirms) means dead. A definition elsewhere (`defined now: swingbot/...`) means the import is stale but the behaviour lives on: do not delete; add each id to `[keep]` with `"moved: <dotted> now at <path>; revive separately"` and note it for Step 7's moved-symbol list.
3. **The rest is deleted.** `WHOLE FILE`: delete the file (`git rm <path>`) — but first `git grep -n "<module stem>" -- tests` for helpers other tests import from it; a hit means delete only the test functions and keep the helpers. Otherwise delete each listed function (with its `@pytest.mark.parametrize` decorators and its skip guard), then any import, fixture or module-level skip guard that no remaining test in the file uses.

`[keep]` entries go into `tests/.audit-keep.toml` under the `[keep]` table, one line each, e.g.:

```toml
[keep]
"tests/scanning/test_alert_row.py::test_legacy_badge" = "moved: swingbot.core.scanning.badges.legacy_badge now at swingbot/core/scanning/badge_text.py; revive separately"
```

Copy every `POSSIBLY DEAD PRODUCTION CODE` line into a scratch list for Step 7; confirm each by `git grep -n -w <name> -- swingbot scripts bot.py admin_ui.py tests` (only its definition and the deleted tests may hit). Never delete production code here (Global Constraints).

- [ ] **Step 4: Fix references, manifest and baseline**

For each deleted file `<path>` (module stem `<stem>`, e.g. `test_alert_row`):

```bash
git grep -n -e "<path>" -e "<stem>" -- scripts tests .claude .github docs ':!docs/superpowers' README.md AGENTS.md CLAUDE.md
```

Fix every hit in this batch: a `DATA_READERS` row in `scripts/dev/select_tests.py` loses the deleted target (a row whose tuple becomes empty is removed whole, with its comment); a test in `tests/dev/test_select_tests.py` that names the file is pointed at a surviving test of the same row or removed with that row; a doc line naming the file is reworded to the surviving test or dropped. Specs and plans under `docs/superpowers/` are history and stay as they are.

Then:

```bash
python -c "import sys; sys.path.insert(0, 'scripts/dev'); import suites; print(suites.problems() or 'manifest sound')"
python scripts/dev/complexity_gate.py --update
```

Expected: `manifest sound`. A `matches nothing` problem means a suite path named only the deleted file: remove that path from the suite's `paths` in `tests/suites.toml` (a suite left with no paths is removed whole, with its comment). Never raise `max_tests`. `--update` may rewrite `scripts/dev/complexity_baseline.json` (deleted tests' entries drop out); it never adds.

- [ ] **Step 5: Gate the batch (gate steps 1, 4, 5)**

The suite's function count before the batch is the one `python scripts/dev/testrun.py suites` printed before Step 3's first edit (run it then and note the number; it also appears in V268-13's `## Results` `functions` column for a suite's first batch).

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate <suite> --before .test-audit/<suite>.coverage --promote
```

and ask for the printed messages and the final `GATE PASS`/`GATE FAIL` line. Then, yourself:

```bash
python scripts/dev/testrun.py suite <suite>
python scripts/dev/testrun.py suites
python scripts/dev/testrun.py file tests/dev/test_suites.py
python scripts/dev/testrun.py file tests/dev/test_complexity_gate.py
```

plus `python scripts/dev/testrun.py file tests/dev/test_select_tests.py` when Step 4 touched `select_tests.py`. Expected: `GATE PASS` (the skip count falls, which the gate allows: the deleted tests were skipped); the suite is `0 failed`, `0 xfailed`; its function count is lower than the noted one; the three `tests/dev` files are `0 failed`.

**On any failure**, restore the batch's last green state and keep the offending candidate:

```bash
git checkout HEAD -- <every path this batch deleted or edited>
```

add the candidate's ids to `[keep]` with `"gate: <first failing message>"`, redo Steps 3–5 for the candidates that remain, and if none remain commit only the `[keep]` lines (`test(v268): keep <suite> dead-test candidates the gate refused (V268-14)`). The gate promotes only on a pass, so `.test-audit/<suite>.coverage` is still the pre-batch state.

- [ ] **Step 6: Commit the batch (gate step 2)**

Write `.test-audit/msg-<suite>.txt`: the subject `test(v268): retire dead tests in <suite> (V268-14)`, a blank line, the `-- commit lines --` block from Step 2 minus every kept id, a blank line, and the trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/select_tests.py scripts/dev/complexity_baseline.json docs/claude README.md AGENTS.md .claude
git commit -F .test-audit/msg-<suite>.txt
echo "V268-14 <suite>: retired <n>, kept <k>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `.test-audit/` (gitignored) and nothing under `swingbot/`, `bot.py`, `admin_ui.py`. Repeat Steps 2–6 for the next suite of Step 1's list (run `dead_batch.py` again per suite: the analysis entries of other suites are unchanged).

- [ ] **Step 7: Refresh the analysis and record Phase 1a in `## Results`**

```bash
python scripts/dev/test_audit.py analyse
python scripts/dev/test_audit.py report --top 10
python scripts/dev/test_audit.py inventory --check
python - <<'EOF'
import sys
sys.path.insert(0, "scripts/dev")
from testaudit import report
left = [c for cs in report.load_analysis().values() for c in cs if c.bucket == "RETIRED-DEAD"]
print("RETIRED-DEAD left:", len(left))
EOF
```

Expected: `RETIRED-DEAD left: 0` (kept candidates are excluded by `[keep]`); `--check` exits 0 (no protected test was deleted; a `MISSING` id is a stop: restore it from `git show HEAD~<n>:<path>` and report).

In `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md`, below the Phase 0 baseline in `## Results`, add:

```markdown
### Phase 1a — RETIRED-DEAD (<YYYY-MM-DD>, worktree HEAD <short hash>)

| suite | tests retired | files deleted | kept (`[keep]`) | functions before → after |
|---|---|---|---|---|
| <suite> | <n> | <f> | <k> | <before> → <after> |

**Dead production code found (separate cleanup, not deleted here):** <dotted symbol — only caller was the retired test> per line, or "none".

**Skip-guarded tests on moved symbols (revive in a separate fix):** <node id — moved to path> per line, or "none".
```

One table row per suite that had candidates; the counts come from the batch commits (`git log --format=%s%n%b --grep "(V268-14)"`). Then:

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 1a RETIRED-DEAD results (V268-14)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-15: Phase 1b: RETIRED-WITNESS through the witness protocol

**Model:** opus — each witness is classified by reading it against live code and closed results; a wrong call loses a measured answer or reopens a closed pre-registration.

**Files:**
- Modify: the results docs of the stamped versions (`docs/superpowers/results/*-<vN>-*.md`, the ledger row's `record` file): a `## Retired test witnesses (v268)` section, written before any deletion
- Modify: `docs/superpowers/results/preregistration-ledger.jsonl` (only through `scripts/reports/preregistration_ledger.py`, only in the case fixed in this part's header)
- Delete / modify: the witness tests listed under `RETIRED-WITNESS` in `.test-audit/analysis.json`, after the partner's approval; modify the feature test files that receive moved live-code guards
- Modify: `tests/.audit-keep.toml` (`[keep]` for every witness kept), `tests/suites.toml` (only when a path stops matching), `scripts/dev/select_tests.py` / `tests/dev/test_select_tests.py` (only on a reference hit), `scripts/dev/complexity_baseline.json`
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 1b — RETIRED-WITNESS`, the refreshed Phase 2 order, and `### Retired witnesses (Phase 1)` when a witness has no results doc)
- Local only (gitignored): `.test-audit/witness_batch.py`, `.test-audit/witness-<suite>.exempt`, `.test-audit/msg-<suite>.txt`

**Interfaces:**
- Consumes: `report.load_analysis`, `analyse`, `suite_order` (V268-9); `footprint.load_footprints`, `union_of`, `EMPTY` (V268-5); `collect.suite_file` (V268-6); CLI `gate <suite> --before <cov> --exempt <file> --promote` (V268-11; exempt entries `path` or `path:line`); `scripts/reports/preregistration_ledger.py` (`--id --date --hypothesis --instrument --n --exp-r --p --verdict --record --data-source`); `tests/backtesting/test_preregistration_ledger_file.py::EXEMPT` (protected; read, never edited); the promoted working state per suite from V268-14.
- Produces: no RETIRED-WITNESS candidate outside `[keep]`; every retired witness's asserted values quoted in a results doc (or the ledger); the spec's `### Phase 1b — RETIRED-WITNESS` section with the **Phase 2 order (after Phase 1)** table, which replaces V268-13's order as the controller's dispatch order for V268-17..V268-40.

- [ ] **Step 1: Check the preconditions and list the work**

```bash
git log --oneline -n 40 | grep -E "\(V268-14\)"
python scripts/dev/test_audit.py analyse
python - <<'EOF'
import sys
sys.path.insert(0, "scripts/dev")
from testaudit import report
for suite, cands in report.load_analysis().items():
    for c in cands:
        if c.bucket == "RETIRED-WITNESS":
            print(f"{suite}: {len(c.nodeids)} test(s) {c.nodeids[0].split('::')[0]}  [{c.detail}]")
EOF
```

Expected: the V268-14 commits are listed; one line per witness candidate. No lines means nothing to retire: write `V268-15: no candidates` to `.superpowers/sdd/progress.md` and go to Step 8.

- [ ] **Step 2: Write the batch helper (gitignored scratch)**

Create `.test-audit/witness_batch.py`:

```python
"""v268 V268-15: facts for one suite's RETIRED-WITNESS batch. Writes nothing to the repo.

Usage: python .test-audit/witness_batch.py <suite>
Per candidate: the stamped version and its source, ledger rows and results docs
for that version, EXEMPT membership, every assert / pytest.raises of each test
verbatim, and the lines only these tests cover (no other test in any suite).
Ends with a Markdown record draft per candidate.
"""
import ast
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, "scripts/dev")
import suites  # noqa: E402
from testaudit import footprint, report  # noqa: E402
from testaudit.collect import suite_file  # noqa: E402

LEDGER = Path("docs/superpowers/results/preregistration-ledger.jsonl")
LEDGER_TEST = Path("tests/backtesting/test_preregistration_ledger_file.py")
RESULTS = Path("docs/superpowers/results")


def version_of(detail: str) -> str:
    token, source = detail.split(" -> ", 1)
    if re.fullmatch(r"v\d+", token):
        return token
    return re.search(r"-(v\d+)-", source).group(1)


def ledger_rows(tag: str) -> list:
    rows = [json.loads(x) for x in LEDGER.read_text(encoding="utf-8").splitlines() if x.strip()]
    return [(r["id"], r["verdict"], r["record"]) for r in rows if r["id"].startswith(f"{tag}-")]


def exempt_tags() -> set:
    return set(re.findall(r'^\s+"(v\d+)":', LEDGER_TEST.read_text(encoding="utf-8"), re.M))


def checks(nodeid: str) -> list:
    path, *rest = nodeid.split("::")
    source = Path(path).read_text(encoding="utf-8")
    node = ast.parse(source)
    for name in rest:
        node = next(n for n in ast.iter_child_nodes(node) if getattr(n, "name", None) == name)
    out = []
    for n in ast.walk(node):
        if isinstance(n, ast.Assert):
            out.append(ast.get_source_segment(source, n))
        elif isinstance(n, (ast.With, ast.AsyncWith)):
            out += [f"with {ast.unparse(i.context_expr)}:" for i in n.items
                    if "raises" in ast.unparse(i.context_expr)]
    return out


def other_suites(suite: str) -> frozenset:
    files = [suite_file(n, ".coverage") for n in suites.names() if n != suite]
    return footprint.union_of([f for f in files if f.is_file()]).lines


def unique_lines(ids, fps: dict, cover: Counter, others: frozenset) -> dict:
    mine = Counter()
    for nodeid in ids:
        mine.update(fps.get(nodeid, footprint.EMPTY).lines)
    by_module = defaultdict(list)
    for (path, line), k in sorted(mine.items()):
        if k == cover[(path, line)] and (path, line) not in others:
            by_module[path].append(line)
    return by_module


def main(suite: str) -> None:
    cands = [c for c in report.load_analysis().get(suite, []) if c.bucket == "RETIRED-WITNESS"]
    fps = footprint.load_footprints(suite_file(suite, ".coverage"))
    cover = Counter()
    for fp in fps.values():
        cover.update(fp.lines)
    others, exempt, drafts = other_suites(suite), exempt_tags(), []
    for cand in cands:
        tag = version_of(cand.detail)
        print(f"\n== {cand.nodeids[0].split('::')[0]}  [{cand.detail}]")
        print(f"   ledger rows {tag}: {ledger_rows(tag) or 'none'}; EXEMPT: {tag in exempt}")
        print(f"   results docs: {[str(p) for p in sorted(RESULTS.glob(f'*-{tag}-*.md'))] or 'none'}")
        for module, lines in unique_lines(cand.nodeids, fps, cover, others).items():
            print(f"   ONLY THESE TESTS COVER {module}: {lines[:20]}{' ...' if len(lines) > 20 else ''}")
        for nodeid in cand.nodeids:
            quoted = checks(nodeid)
            print(f"   {nodeid}: {len(quoted)} check(s)")
            drafts.append(f"### `{nodeid}`\n\n- Stamp: {cand.detail}\n- Classified: <dead-code | measured-answer>\n"
                          "- Asserted:\n" + "\n".join(f"  - `{q}`" for q in quoted))
    print("\n-- record draft --\n")
    print("\n\n".join(drafts))


if __name__ == "__main__":
    main(sys.argv[1])
```

Run: `python .test-audit/witness_batch.py <first suite of Step 1>`. Expected: one `==` block per candidate, then the draft. A multi-line assert prints over several lines in the draft: join it onto one line inside the backticks when you paste it.

- [ ] **Step 3: Classify every witness test (spec §2 step 1)**

Read each test and the code it calls. Exactly one outcome per test:

- **delete, dead-code** — the code it exercises is gone, or off and unreachable: the function or arm is called from no production path (`git grep -n -w <name> -- swingbot scripts bot.py admin_ui.py` shows only its definition), or it sits behind a setting the no-lift verdict turned off for good. Its `ONLY THESE TESTS COVER` lines are dead code: note them for Step 6's exempt file and for `## Results`' dead production code list.
- **delete, measured-answer** — it pins a result, an empty table, or a refusal to re-enter a screen, and every line it reaches is also covered by other tests (no `ONLY THESE TESTS COVER` line in live code). Its asserted values are recorded in Step 4 first.
- **move, live guard** — it reaches live code no other test reaches (an `ONLY THESE TESTS COVER` line in a function production calls). It moves to the feature test file for that module (the test file in the same suite whose stem names the module, e.g. `swingbot/core/planning/stops.py` → `tests/planning/test_stops.py`), renamed so neither its file stem nor its name carries the `vN` stamp, with a docstring naming its provenance (`"""From the v36 no-lift witness: <what it guards>."""`). Its values are recorded in Step 4 as well.

A test pinned as protected or measured-empty cannot appear here (protected tests are excluded from candidates); if one does, it is a tool bug: stop and report it.

- [ ] **Step 4: Record the measured answers first, and commit them (spec §2 step 2)**

For every test classified measured-answer or live guard (dead-code tests are recorded too when they assert a number or a verdict), paste its draft section, with `Classified:` filled in, under a `## Retired test witnesses (v268)` heading appended to the record target, chosen in this order:

1. the results doc named by the version's ledger row (`record` field in the helper's `ledger rows` output), else the first file of `results docs`;
2. additionally, only when `ledger rows` is `none`, `EXEMPT` is `False`, and that results doc states a verdict from `stats.VERDICTS` with its N, ExpR and p: one ledger row, values copied from the results doc (never from the test), e.g.

```bash
python scripts/reports/preregistration_ledger.py --id <vN>-<plan slug> --date <verdict date> \
  --hypothesis "<the results doc's hypothesis line>" --instrument <v1|v2|screen-v1|...> --n <int|null> \
  --exp-r <float|null> --p <float|null> --verdict <VERDICT> --record <results doc path> --data-source <alpaca|yfinance>
python scripts/dev/testrun.py file tests/backtesting/test_preregistration_ledger_file.py
```

   (`refused: duplicate id` means a row exists after all: use target 1 only);
3. when the version has neither a ledger row nor a results doc: the spec's `## Results` → `### Retired witnesses (Phase 1)`, created on first use with one line `Asserted values of retired witnesses whose version has no results doc (v268 witness protocol).`, then the draft sections.

The section opens with `Recorded <YYYY-MM-DD> by v268 (V268-15) before the tests below were retired or moved; asserted values quoted verbatim.` Then:

```bash
git add docs/superpowers/results docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(results): record <suite> witness answers before retirement (V268-15)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

- [ ] **Step 5: Ask for approval (spec §2 step 3) — stop here**

Return to the controller exactly this block and stop; change nothing else until the answer comes back:

```text
NEEDS APPROVAL: RETIRED-WITNESS batch <suite> (<n> tests; answers recorded in <commit hash>)
delete (dead-code): <node id> -- <stamp>; <target> gone/off
delete (measured-answer, recorded in <doc>): <node id> -- <stamp>
move (live guard): <node id> -> <feature file>::<new name> -- guards <function>
```

The controller asks the partner one `AskUserQuestion` with that list in the question text and the options **"Retire the batch as listed (Recommended)"**, **"Retire all but some — I will name the ones to keep"**, **"Keep the whole batch"**. It re-dispatches this task with the answer. One question per batch; a later batch is never approved ahead.

- [ ] **Step 6: Apply the approved batch**

Note the suite's function count first (`python scripts/dev/testrun.py suites`). Then:

1. Kept tests (partner's choice): add each id to `[keep]` in `tests/.audit-keep.toml` with `"witness: partner kept <YYYY-MM-DD>"`.
2. Moves: add the renamed test (and any fixture it needs) to the feature file, then delete the original.
3. Deletes: delete each test function (decorators and skip guard with it); delete the file when nothing is left in it, after `git grep -n "<module stem>" -- tests` shows no other test imports a helper from it; then drop imports and fixtures nothing uses any more.
4. References: for each deleted or moved file `<path>` / `<stem>`:

```bash
git grep -n -e "<path>" -e "<stem>" -- scripts tests .claude .github docs ':!docs/superpowers' README.md AGENTS.md CLAUDE.md
python -c "import sys; sys.path.insert(0, 'scripts/dev'); import suites; print(suites.problems() or 'manifest sound')"
python scripts/dev/complexity_gate.py --update
```

Fix every hit (a `DATA_READERS` target points at the feature file for a move, or drops out for a delete — an emptied row goes whole; `tests/dev/test_select_tests.py` follows). `manifest sound` is required: a `matches nothing` path is removed from `tests/suites.toml` (`max_tests` is never raised). `docs/superpowers/` stays as written.

5. Exempt file: write `.test-audit/witness-<suite>.exempt` with the dead-code lines noted in Step 3, one `path:line` per line (or `path` when the whole module is dead), each block headed by `# <node id>: <why the code is dead>`. Only dead code goes here (spec §2: the gate exemption covers dead code only). With no dead-code test in the batch, the file holds only a `# none` line.

- [ ] **Step 7: Gate, green check, commit (gate steps 1, 2, 4, 5)**

Dispatch the `test-runner` agent (one dispatch, nothing else running) with:

```bash
cd .claude/worktrees/v268-test-consolidation && python scripts/dev/test_audit.py gate <suite> --before .test-audit/<suite>.coverage --exempt .test-audit/witness-<suite>.exempt --promote
```

`GATE FAIL` with lost lines: a lost line in dead code missed by Step 6.5 is added to the exempt file (with its reason) and the gate re-run; a lost line in live code means the test was a live guard: move it instead of deleting it (Step 6.2 — moving keeps the guard, so the partner's approval still holds; say so in the commit body) and re-run. A skip-count rise is a stop: report it.

Then, yourself:

```bash
python scripts/dev/testrun.py suite <suite>
python scripts/dev/testrun.py suites
python scripts/dev/testrun.py file tests/dev/test_suites.py
python scripts/dev/testrun.py file tests/dev/test_complexity_gate.py
python scripts/dev/test_audit.py inventory --check
```

plus `python scripts/dev/testrun.py file tests/dev/test_select_tests.py` when `select_tests.py` changed, and `... file <feature file>` for every file that received a moved test. Expected: `GATE PASS`; `0 failed`, `0 xfailed`; the function count is at or below the noted one; `--check` exits 0.

**On any failure you cannot fix as above**, `git checkout HEAD -- <every path this batch touched>`, add the failing ids to `[keep]` with `"gate: <first failing message>"`, and redo Steps 6–7 for the rest (the recorded answers stay: a record is never deleted).

Write `.test-audit/msg-<suite>.txt`: subject `test(v268): retire <suite> witnesses (V268-15)`, blank line, one line per test — `<node id> -> retired: <no-lift plan file | closed pre-registration vN>` for deletes, `<node id> -> <new node id>` for moves — the line `Approved by the partner <YYYY-MM-DD>; answers recorded in <commit hash>.`, the exempt entries if any, blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A tests scripts/dev/select_tests.py scripts/dev/complexity_baseline.json docs/claude README.md AGENTS.md .claude
git commit -F .test-audit/msg-<suite>.txt
echo "V268-15 <suite>: retired <d>, moved <m>, kept <k>, gate PASS" >> .superpowers/sdd/progress.md
```

Nothing under `.test-audit/`, `swingbot/`, `bot.py` or `admin_ui.py` may be staged. Repeat Steps 2–7 for the next suite of Step 1.

- [ ] **Step 8: Refresh the analysis, record Phase 1b and the Phase 2 order**

```bash
python scripts/dev/test_audit.py analyse
python scripts/dev/test_audit.py report --top 40
python - <<'EOF'
import sys
sys.path.insert(0, "scripts/dev")
from testaudit import report
analysis = report.load_analysis()
left = [c for cs in analysis.values() for c in cs if c.bucket in ("RETIRED-DEAD", "RETIRED-WITNESS")]
print("RETIRED-* left:", len(left))
print("| # | suite | removable |\n|---|---|---|")
for i, (name, n) in enumerate(report.suite_order(analysis), 1):
    print(f"| {i} | {name} | {n} |")
EOF
```

Expected: `RETIRED-* left: 0`, then the order table. In the spec's `## Results`, below Phase 1a, add:

```markdown
### Phase 1b — RETIRED-WITNESS (<YYYY-MM-DD>, worktree HEAD <short hash>)

| suite | retired (dead-code) | retired (measured-answer) | moved (live guard) | kept | answers recorded in |
|---|---|---|---|---|---|
| <suite> | <n> | <n> | <n> | <n> | <doc paths, or "ledger row <id>"> |

**Dead production code found (separate cleanup, not deleted here):** <dotted symbol or path:lines — the exempt entries> per line, or "none".

#### Phase 2 order (after Phase 1)

<the order table printed above>

This table replaces the Phase 0 order as the dispatch order for V268-17..V268-40.
```

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 1b RETIRED-WITNESS results and the Phase 2 order (V268-15)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

# Contract helpers

### Task V268-16: Contract helper package `tests/_contracts/` and its `changed` routing

**Model:** sonnet — a two-function helper package and one routing row, both with exact tests; no judgement calls.

**Files:**
- Create: `tests/_contracts/__init__.py`
- Modify: `scripts/dev/select_tests.py` (new `CONTRACT_PREFIXES` after `REGISTRY_PREFIXES`; one row in `_widen_for_path`)
- Modify: `tests/dev/test_select_tests.py` (two tests after `test_escalate_prefix_widens`)
- Test: `tests/dev/test_contracts_pkg.py` (suite `dev-setup`, already owned through `tests/dev/`)

**Interfaces:**
- Consumes: nothing from earlier tasks (V268-1 only for the worktree's `pytest.ini` state); `scripts/dev/suites.py::test_files`, `problems`; `select_tests.select`, `_widen_for_path`, `ESCALATE_PREFIXES`.
- Produces: `tests._contracts.registry_params(names: Iterable[str]) -> list` (one `pytest.param(name, id=name)` per distinct name, sorted; `ValueError` on an empty registry); `tests._contracts.assert_registry_complete(registry: Iterable[str], covered: Iterable[str], *, what: str) -> None` (`AssertionError` `"<what>: registry entries with no contract case: a, c"`, sorted); `select_tests.CONTRACT_PREFIXES = ("tests/_contracts/",)` — any change under it makes `select()` return `full=True` (so `testrun.py changed` widens), while `ESCALATE_PREFIXES` (the fast tier) is unchanged. The pattern Phase 2 CONTRACT tasks follow: a non-`Test` base class in `tests/_contracts/<feature>_contract.py`, run in each feature file as `class Test<Feature>Contract(<Feature>Contract): pass`.

- [ ] **Step 1: Write the failing package tests**

Create `tests/dev/test_contracts_pkg.py`:

```python
"""v268: the shared contract helper package tests/_contracts/ (spec section 2, CONTRACT bucket)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from tests._contracts import assert_registry_complete, registry_params

REPO = Path(__file__).resolve().parents[2]
CONTRACTS = REPO / "tests" / "_contracts"


def test_registry_params_one_param_per_distinct_name_sorted_with_the_name_as_id():
    params = registry_params(["sr", "fib", "rsi", "fib"])
    assert [p.values for p in params] == [("fib",), ("rsi",), ("sr",)]
    assert [p.id for p in params] == ["fib", "rsi", "sr"]


def test_registry_params_accepts_any_iterable_such_as_registry_keys():
    registry = {"vwap": object(), "macd": object()}
    assert [p.id for p in registry_params(registry)] == ["macd", "vwap"]
    assert [p.id for p in registry_params(n for n in ("b", "a"))] == ["a", "b"]


def test_registry_params_refuses_an_empty_registry():
    """An empty parameter set would make pytest skip the contract: a guard over nothing."""
    with pytest.raises(ValueError, match="empty registry"):
        registry_params([])


def test_assert_registry_complete_passes_when_every_entry_is_covered():
    assert_registry_complete(["a", "b"], ["b", "a", "extra"], what="edge modules")


def test_assert_registry_complete_names_the_missing_entries_sorted():
    with pytest.raises(AssertionError) as exc:
        assert_registry_complete(["c", "a", "b"], ["b"], what="stores")
    assert str(exc.value) == "stores: registry entries with no contract case: a, c"


class _DemoContract:
    """The documented pattern: a base class not named Test*, run only where subclassed."""

    @pytest.fixture(params=registry_params(["alpha", "beta"]))
    def impl(self, request):
        return request.param

    def test_contract_case_id_names_the_implementation(self, impl, request):
        assert request.node.name == f"test_contract_case_id_names_the_implementation[{impl}]"


class TestDemoContract(_DemoContract):
    pass


def test_contract_modules_are_helpers_never_test_files():
    names = sorted(p.name for p in CONTRACTS.glob("*.py"))
    assert "__init__.py" in names
    assert [n for n in names if n != "__init__.py" and not n.endswith("_contract.py")] == []
    assert list(CONTRACTS.rglob("test_*.py")) == []


def test_contracts_dir_belongs_to_no_suite_and_the_manifest_stays_sound():
    sys.path.insert(0, str(REPO / "scripts" / "dev"))
    import suites

    assert suites.test_files("tests/_contracts") == []
    assert [p for p in suites.problems() if "_contracts" in p] == []
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/dev/test_contracts_pkg.py`
Expected: FAIL at collection, `ModuleNotFoundError: No module named 'tests._contracts'`.

- [ ] **Step 3: Create the package**

Create `tests/_contracts/__init__.py`:

```python
"""Shared contract tests (v268 spec section 2, the CONTRACT bucket).

One module per feature, ``tests/_contracts/<feature>_contract.py``: never
``test_*.py``, so it belongs to no suite and ``suites.count_tests`` does not
count it. It holds a base class whose name does NOT start with ``Test``,
parametrised over the implementations; each feature test file runs it by
subclassing it under a ``Test`` name::

    from tests._contracts.store_contract import StoreContract

    class TestStoreContract(StoreContract):
        pass

Test ids always carry the implementation name (``registry_params``). Where a
registry exists (edge modules, strategies, stores), the implementation list is
derived from it, and the feature file adds one completeness test through
``assert_registry_complete``, so a registry entry can never silently lose its
guard. Every merged test keeps its provenance (bug, plan id or reason) in the
contract's docstring or ids. A change here widens ``testrun.py changed``
(``scripts/dev/select_tests.py::CONTRACT_PREFIXES``).
"""
from __future__ import annotations

from collections.abc import Iterable

import pytest


def registry_params(names: Iterable[str]) -> list:
    """One ``pytest.param(name, id=name)`` per distinct name, sorted.

    Raises ValueError on an empty registry: pytest would skip a contract with an
    empty parameter set, and a guard over nothing guards nothing.
    """
    distinct = sorted(set(names))
    if not distinct:
        raise ValueError("empty registry: a contract needs at least one implementation")
    return [pytest.param(name, id=name) for name in distinct]


def assert_registry_complete(registry: Iterable[str], covered: Iterable[str], *, what: str) -> None:
    """Fail naming every registry entry the contract's parameter list leaves out."""
    missing = sorted(set(registry) - set(covered))
    if missing:
        raise AssertionError(f"{what}: registry entries with no contract case: {', '.join(missing)}")
```

- [ ] **Step 4: Run the package tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_contracts_pkg.py`
Expected: PASS, `0 failed` (9 cases: the demo contract runs as `[alpha]` and `[beta]`).

- [ ] **Step 5: Write the failing routing tests**

In `tests/dev/test_select_tests.py`, directly after `test_escalate_prefix_widens`, add:

```python
def test_contract_helper_change_widens(sel, tmp_path):
    """v268: tests/_contracts/ is subclassed by every implementation's feature file."""
    for path in ("tests/_contracts/store_contract.py", "tests/_contracts/__init__.py"):
        result = sel.select([path], _repo(tmp_path / path.replace("/", "_")))
        assert result.full is True
        assert path in result.reason
        assert "shared contract tests" in result.reason


def test_contract_prefix_stays_out_of_the_fast_tier(sel):
    """testrun.py's fast tier escalates on ESCALATE_PREFIXES; contract helpers are not render tier."""
    assert sel.CONTRACT_PREFIXES == ("tests/_contracts/",)
    assert not any(prefix.startswith("tests/") for prefix in sel.ESCALATE_PREFIXES)
```

Run: `python -m pytest tests/dev/test_select_tests.py -k contract -v`
Expected: FAIL — `test_contract_helper_change_widens` at `assert "shared contract tests" in result.reason` (today the path is Python with no importer in the fixture tree, so `select` already widens, but with the reason `no test reaches tests/_contracts/...`), and `test_contract_prefix_stays_out_of_the_fast_tier` with `AttributeError: ... has no attribute 'CONTRACT_PREFIXES'`.

- [ ] **Step 6: Add the routing row**

In `scripts/dev/select_tests.py`, directly after the closing `)` of `REGISTRY_PREFIXES`, add:

```python
# v268: shared contract tests (tests/_contracts/<feature>_contract.py) are
# subclassed by every implementation's feature test file, so a change reaches
# all of them: widen, like a registry. Deliberately not in ESCALATE_PREFIXES:
# testrun.py's fast tier escalates on that tuple, and these are not render tier.
CONTRACT_PREFIXES = ("tests/_contracts/",)
```

and in `_widen_for_path`, extend the loop's tuple of rows to:

```python
    for prefixes, label in (
        (REGISTRY_PREFIXES, "registry dispatch, invisible to an import graph"),
        (ESCALATE_PREFIXES, "render tier"),
        (CONTRACT_PREFIXES, "shared contract tests, run by every implementation's feature file"),
    ):
```

- [ ] **Step 7: Run the routing tests and the neighbours**

```bash
python scripts/dev/testrun.py file tests/dev/test_select_tests.py
python scripts/dev/testrun.py file tests/dev/test_testrun_changed_profile.py
python scripts/dev/testrun.py file tests/scripts/test_testrun_escalation.py
python scripts/dev/testrun.py file tests/dev/test_suites.py
python scripts/dev/testrun.py file tests/dev/test_contracts_pkg.py
python scripts/dev/complexity_gate.py
```

Expected: every file `0 failed`, `0 xfailed`; `complexity_gate.py` exits 0 (`_widen_for_path` gains a tuple row, not a branch).

- [ ] **Step 8: Commit**

```bash
git add tests/_contracts/__init__.py tests/dev/test_contracts_pkg.py scripts/dev/select_tests.py tests/dev/test_select_tests.py
git commit -m "test(v268): tests/_contracts/ helper package; contract changes widen testrun changed (V268-16)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
