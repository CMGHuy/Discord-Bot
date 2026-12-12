# v268 — Test consolidation, part 9: Phase 3 frontend batches (RETIRED-DEAD, PARAM per area, CONTRACT)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-07-v268-test-consolidation-design.md](../specs/2026-12-07-v268-test-consolidation-design.md)
**Index:** [2026-12-07-v268-test-consolidation_0-index.md](2026-12-07-v268-test-consolidation_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Tasks V268-44..V268-48: the frontend batches, in the spec's bucket order (RETIRED-DEAD → PARAM → CONTRACT; `DUP`/`SUBSUMED` and fixtures are backend-only, spec §1). V268-44 (RETIRED-DEAD, every area) runs first; V268-45 (`ui`), V268-46 (`workspaces`) and V268-47 (`shell`, `stores`, `api`, `auth`, `pwa`, `routing`, `voice`, `testing`, root) each need V268-44 and edit disjoint folders: {V268-45, V268-46} may run as a pair, then V268-47; V268-48 (CONTRACT) needs all three. Every task needs V268-42b (the audit CLI) and V268-43 (the gate). All work runs in the worktree `.claude/worktrees/v268-test-consolidation`; every path and command below is relative to that worktree's root. Commits carry author and committer `caominhgiahuy@gmail.com`.

**Never `cd frontend`** (the repo hooks block it): run Node scripts by path from the worktree root and npm with `npm --prefix frontend ...`. `ng test` runs through `node frontend/scripts/ng-test.mjs frontend [--include <path relative to frontend/>]` for a narrow run, and through the gate for the whole run.

Parts 8 and 1 give these pieces (do not redefine them):

- **Audit CLI** `node frontend/scripts/test-audit.mjs` (V268-42b): static, a few seconds; writes `.test-audit/frontend-analysis.json` (`{specFiles, tests, candidates}`, candidates `{bucket, file, ids, removable, detail}` after `[protected]`/`[keep]` are applied) and `.test-audit/frontend-report.md` (one `## <area>` section per area, largest removable first); prints `frontend audit: <n> spec files, <t> tests, <c> candidates (<r> removable) -> ...`. `tests` counts test records (`it`/`test`, an `it.each` is one) and is the frontend's function count for gate step 4.
- **Lib** `frontend/scripts/test-audit-lib.mjs`: `areaOf(file)` (the folder right under `frontend/src/app/`, else `root`), `fileImports(file, source)` (entries with `specifier`), `resolveImport(fromFile, specifier, exists)` (repo path, `null` if gone, `undefined` for a package).
- **Test ids** are `<repo-relative spec path>::<describe titles and the test title joined by " > ">`. A `[keep]` key equal to an id keeps that test; a key holding `::` also keeps every test under that describe path; a key without `::` is a path prefix (a whole file or folder).
- **Details**: `PARAM` `shape <hash> in <files>`; `CONTRACT` `shape <hash> across <n> files/describes` or `title "<title>" across <n> ...`; `RETIRED-DEAD` `missing <module or names>`. `removable` is `ids.length - 1` for `PARAM`/`CONTRACT`, `ids.length` for `RETIRED-DEAD`.
- **Gate** `node frontend/scripts/test-audit-gate.mjs` (V268-43): `snapshot --out <file>` (one whole `ng test --coverage` run) and `compare --before <file> --files <src...> [--promote]` (another whole run; prints `GATE PASS (<n> file(s)[, promoted])` or messages then `GATE FAIL`; exit 0 pass, 1 fail or red run, 2 usage error). A `*.spec.ts` path in `--files` is mapped to its `.ts` sibling; **a `--files` path absent from the before-snapshot's coverage fails the gate**, so batches pass the list the helper below computes. The script retries the 60 s `Timeout waiting for worker` start failure itself. `--promote` writes the after-run over `--before` on a pass only.
- **Keep file** `tests/.audit-keep.toml`: one `"key" = "reason"` line per entry, written under the `[keep]` header (after it and before the next `[...]` header); never under `[protected]`.

Decisions this part fixes (beyond the index contracts):

- **The frontend five-step gate.** (1) `compare --before .test-audit/frontend-before.json --files <helper list> --promote` prints `GATE PASS` (no covered line of the touched sources lost, skipped count not up, the whole run green); (2) the commit message names every merged or deleted test as `<old id> -> <new id>[<case>]` or `-> retired: <dead symbol>`; (3) mutation spot-check: not applicable (no `DUP`/`SUBSUMED` on the frontend); (4) the audit CLI's `tests` count falls or stays equal, the narrow `ng-test.mjs --include` runs of the edited specs pass, and `npm --prefix frontend run lint` is clean; (5) a deleted spec file's path and stem are `git grep`-clean. A failing step restores the batch (`git checkout HEAD -- <paths>`, `git clean -f` for a new file) and adds the members to `[keep]` with the reason.
- **One before-snapshot per task**: every task takes a fresh `.test-audit/frontend-before.json` at its start (other plans may have changed `frontend/src` since the last one); each passing batch's `--promote` rolls it forward.
- **A batch is at most 10 candidates of one task's areas, in report order** (one candidate per file for `RETIRED-DEAD`); the analysis is refreshed (`node frontend/scripts/test-audit.mjs`) before every batch, because a merge renumbers the list. Each gate run is a whole `ng test --coverage` run (several minutes): run it in the foreground with a 10-minute timeout and its output redirected to `.test-audit/fe-gate.log`, never piped to this context.
- **A candidate belongs to the area of its `file`** (its first member's spec file); a `PARAM` candidate whose two files sit in different areas is merged by the task owning `areaOf(file)` and may edit the other file for that candidate only.
- **Scratch helper** `.test-audit/fe_batch.mjs` (gitignored; every task writes the same file, overwrite it) lists a bucket's candidates per area and computes a batch's `--files`: the touched spec files' `.ts` siblings plus the sources they import, kept only where the before-snapshot has coverage; when nothing is left (a spec whose imports are all gone), every covered file.
- **Results**: every task appends its rows to the spec's `## Results` → `### Phase 3 — frontend batches` table (created by whichever task commits a row first). A task with no candidate in its areas writes `V268-<n>: no candidates` to `.superpowers/sdd/progress.md` and makes no commit.

# Phase 3 — Frontend batches

### Task V268-44: Frontend batch: RETIRED-DEAD

**Model:** sonnet — each candidate is checked against git history and either deleted or kept with a reason; a scripted gate decides.

**Files:**
- Modify or delete: the `frontend/src/**/*.spec.ts` files named by `RETIRED-DEAD` candidates (decided by Step 2, not in advance)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not deleted, reason each)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 3 — frontend batches`; dead-code notes)
- Local only (gitignored): `.test-audit/fe_batch.mjs`, `.test-audit/frontend-before.json`, `.test-audit/fe-gate.log`, `.test-audit/fe-files-dead-<k>.txt`, `.test-audit/msg-fe-dead-<k>.txt`

**Interfaces:**
- Consumes: CLI `node frontend/scripts/test-audit.mjs` and `.test-audit/frontend-analysis.json` (V268-42b); lib `areaOf`, `fileImports`, `resolveImport` (V268-42); gate `node frontend/scripts/test-audit-gate.mjs snapshot|compare` (V268-43); `tests/.audit-keep.toml` (V268-1).
- Produces: a frontend report with no `RETIRED-DEAD` candidate outside `[keep]`; a promoted `.test-audit/frontend-before.json` (V268-45..V268-47 take their own fresh one); the `### Phase 3 — frontend batches` table if this task commits a row.

- [ ] **Step 1: Check the preconditions, write the helper, take the before-snapshot**

```bash
git log --oneline -n 80 | grep -E "\(V268-42b\)|\(V268-43\)" | head -3
node --test frontend/scripts/test-audit-lib.test.mjs frontend/scripts/test-audit-gate-lib.test.mjs > .test-audit/fe-tooltests.log 2>&1; echo "exit=$?"; grep -E "^# (pass|fail)" .test-audit/fe-tooltests.log
```

Expected: both commits listed; `exit=0`, `# fail 0`. Otherwise stop and report.

Create `.test-audit/fe_batch.mjs` (gitignored scratch; V268-45..V268-48 write the same file):

```js
// v268 Phase 3 scratch helper (gitignored). Run from the worktree root.
//   node .test-audit/fe_batch.mjs list  <BUCKET> <area|all> [<area> ...]
//   node .test-audit/fe_batch.mjs files <BUCKET> <area|all> [<area> ...] -- <n> [<n> ...]
import { existsSync, readFileSync } from 'node:fs';
import { areaOf, fileImports, resolveImport } from '../frontend/scripts/test-audit-lib.mjs';

const analysis = JSON.parse(readFileSync('.test-audit/frontend-analysis.json', 'utf8'));

function selected(bucket, areas) {
  return analysis.candidates.filter(
    (c) => c.bucket === bucket && (areas.includes('all') || areas.includes(areaOf(c.file))));
}

function list(bucket, areas) {
  const cands = selected(bucket, areas);
  const removable = cands.reduce((n, c) => n + c.removable, 0);
  console.log(`== ${areas.join(',')}: ${cands.length} ${bucket} candidate(s), ${removable} removable;`
    + ` ${analysis.tests} tests in ${analysis.specFiles} spec files`);
  cands.forEach((c, i) => {
    console.log(`${String(i + 1).padStart(3)} removable=${c.removable} ${c.file} | ${c.detail}`);
    c.ids.forEach((id) => console.log(`      ${id}`));
  });
}

function sourcesOf(spec) {
  const out = [spec.replace(/\.spec\.ts$/, '.ts')];
  if (!existsSync(spec)) return out;
  for (const entry of fileImports(spec, readFileSync(spec, 'utf8'))) {
    const path = resolveImport(spec, entry.specifier, existsSync);
    if (path && path.endsWith('.ts') && !path.endsWith('.spec.ts')) out.push(path);
  }
  return out;
}

function files(bucket, areas, numbers) {
  const cands = selected(bucket, areas);
  const snap = JSON.parse(readFileSync('.test-audit/frontend-before.json', 'utf8'));
  const covered = new Set(Object.keys(snap.coverage));
  const specs = new Set(numbers.flatMap((n) => cands[n - 1].ids.map((id) => id.split('::')[0])));
  const wanted = new Set([...specs].flatMap(sourcesOf).filter((p) => covered.has(p)));
  console.log([...(wanted.size ? wanted : covered)].sort().join(' '));
}

const [cmd, bucket, ...rest] = process.argv.slice(2);
const dash = rest.indexOf('--');
const areas = dash < 0 ? rest : rest.slice(0, dash);
if (cmd === 'list' && bucket && areas.length) list(bucket, areas);
else if (cmd === 'files' && bucket && areas.length && dash >= 0) files(bucket, areas, rest.slice(dash + 1).map(Number));
else {
  console.error('usage: list|files <BUCKET> <area|all>... [-- <n>...]');
  process.exit(2);
}
```

Then the analysis and the before-snapshot (one whole `ng test --coverage` run; 10-minute timeout):

```bash
node frontend/scripts/test-audit.mjs
node .test-audit/fe_batch.mjs list RETIRED-DEAD all
node frontend/scripts/test-audit-gate.mjs snapshot --out .test-audit/frontend-before.json > .test-audit/fe-gate.log 2>&1; echo "exit=$?"; tail -n 3 .test-audit/fe-gate.log
```

Expected: the audit summary line; one `==` line; `exit=0` and `snapshot: <n> files, <passed> passed, <skipped> skipped`. A `GATE FAIL: the before-run has <n> failed test(s)` means `frontend/src` is red before this task touched it: stop and report. `0 RETIRED-DEAD candidate(s)`: append `V268-44: no candidates` to `.superpowers/sdd/progress.md` and stop (no commit). Note the `tests` and `spec files` numbers.

- [ ] **Step 2: Classify each candidate**

Take the first (up to) 10 candidates (`node .test-audit/fe_batch.mjs list RETIRED-DEAD all` after every refresh). A candidate is one spec file; its detail names what the file imports that the lib could not find. For each, check what is really gone:

```bash
git log --oneline --diff-filter=D -n 3 -- <missing module path>.ts
git grep -n -E "export .*\b<missing name>\b" -- frontend/src
```

- **Dead**: the module was deleted (a `--diff-filter=D` commit) or the named export appears nowhere under `frontend/src`. The tests that use it guard code that no longer exists.
- **False positive**: the export exists but in a form the lib cannot follow (re-exported through `export { x as y }` chains, a namespace re-export, a `declare` block, a `.d.ts`). Add every id of the candidate to `[keep]` with `"dead: false positive (<form>, <file>:<line>)"`.

A spec that imports a really missing module usually fails to compile, so the `ng test` run in Step 1 being green makes false positives the likely case; delete only what Step 2's evidence shows is gone.

Write the batch's gate list before editing (it reads the spec files as they are now):

```bash
node .test-audit/fe_batch.mjs files RETIRED-DEAD all -- <the dead candidates' numbers> > .test-audit/fe-files-dead-<k>.txt
```

- [ ] **Step 3: Delete the dead tests**

For each dead candidate:

1. **Every test of the file is listed** (the candidate's ids cover all `it`/`test` calls of the file): delete the file (`git rm <spec>`). Then the reference sweep (gate step 5): `git grep -n -e "<spec path>" -e "<spec stem>" -- frontend/src frontend/scripts scripts tests .claude .github docs ':!docs/superpowers' README.md AGENTS.md CLAUDE.md` and fix every hit (a doc naming the file loses that mention; a spec importing a helper from it is a reason to keep instead: undo and `[keep]` with `"dead: <importer> imports from it"`).
2. **Only some tests use the gone symbol**: delete those `it`/`test` calls, then the dead import and any local helper, `const` or `describe` block only they used. A `describe` left empty goes too.

The commit line for each deleted test: `<id> -> retired: <missing module or name> (gone in <short hash>)`, written into `.test-audit/msg-fe-dead-<k>.txt` (`k` = batch number). When the production code a dead test targeted still exists but is itself unreachable (no importer outside spec files: `git grep -n "<module stem>" -- frontend/src ':!*.spec.ts'`), note `<path>: <symbol> — only its spec used it` for the spec's `## Results` → `### Dead production code (not deleted)` list; never delete it here.

- [ ] **Step 4: Narrow checks (gate step 4)**

```bash
node frontend/scripts/test-audit.mjs
node .test-audit/fe_batch.mjs list RETIRED-DEAD all
npm --prefix frontend run lint > .test-audit/fe-lint.log 2>&1; echo "lint exit=$?"; tail -n 5 .test-audit/fe-lint.log
```

For every edited (not deleted) spec file:

```bash
node frontend/scripts/ng-test.mjs frontend --include <spec path relative to frontend/, e.g. src/app/ui/x.spec.ts> > .test-audit/fe-narrow.log 2>&1; echo "exit=$?"; tail -n 8 .test-audit/fe-narrow.log
```

Expected: the summary's `tests` number lower than before the batch by the deleted count; the batch's candidates gone from the list; `lint exit=0`; each narrow run `exit=0` with no failed test (a `Timeout waiting for worker` start failure is the known flake: re-run once).

- [ ] **Step 5: Gate the batch (gate step 1)**

```bash
node frontend/scripts/test-audit-gate.mjs compare --before .test-audit/frontend-before.json --files $(cat .test-audit/fe-files-dead-<k>.txt) --promote > .test-audit/fe-gate.log 2>&1; echo "exit=$?"; grep -E "^(lost |skipped rose|after-run has|.* has no coverage|GATE )" .test-audit/fe-gate.log
```

Expected: `exit=0` and `GATE PASS (<n> file(s), promoted)`. Dead tests cover only code that is gone, so a `lost` line means a deleted test also reached live code: **on any failure**, restore the batch (`git checkout HEAD -- <every path the batch edited or deleted>`), add that candidate's ids to `[keep]` with `"gate: <first failing message>"`, and redo Steps 3–5 for the batch's other candidates; if none remain, commit only the `[keep]` lines (`test(v268): keep frontend RETIRED-DEAD candidates the gate refused (V268-44)`). The gate promotes only on a pass, so the before-snapshot is still the pre-batch state.

- [ ] **Step 6: Commit the batch (gate step 2)**

Finish `.test-audit/msg-fe-dead-<k>.txt`: first line `test(v268): retire <n> dead frontend tests (V268-44)`, a blank line, the commit lines from Step 3, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A frontend/src tests/.audit-keep.toml docs
git commit -F .test-audit/msg-fe-dead-<k>.txt
echo "V268-44 batch <k>: retired <m> tests (<f> files deleted), kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing under `frontend/src/app/` except `*.spec.ts` paths, nothing under `swingbot/` and nothing under `.test-audit/`. Repeat Steps 2–6 until the list shows `0 RETIRED-DEAD candidate(s)` outside `[keep]`. A batch that only added `[keep]` lines (every candidate a false positive) commits them as `test(v268): keep <n> frontend RETIRED-DEAD false positives (V268-44)`, with one `<id> -> kept: <reason>` line per id in the body.

- [ ] **Step 7: Record the task in `## Results`**

```bash
node frontend/scripts/test-audit.mjs
node .test-audit/fe_batch.mjs list RETIRED-DEAD all
```

Expected: `0 RETIRED-DEAD candidate(s)`. In the spec's `## Results`, add (if no Phase 3 task has yet) and fill:

```markdown
### Phase 3 — frontend batches

| task | areas | bucket | batches | tests before → after | spec files before → after | merged / deleted | kept | first..last commit |
|---|---|---|---|---|---|---|---|---|
| V268-44 | all | RETIRED-DEAD | <b> | <before> → <after> | <before> → <after> | <m> | <q> | <hash>..<hash> |
```

and, when Step 3 noted any, a `### Dead production code (not deleted)` list (`- <path>: <symbol> — only its spec used it (V268-44)`), appended to it if a backend task already created it.

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 3 frontend RETIRED-DEAD results (V268-44)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-45: Frontend batch: PARAM in `frontend/src/app/ui/`

**Model:** sonnet — mechanical merges of Vitest tests that differ only in literals into `it.each`, each checked by a scripted gate; the keep rules below cover the judgement calls.

**Files:**
- Modify: the `frontend/src/app/ui/**/*.spec.ts` files named by `PARAM` candidates of area `ui` (decided by Step 2, not in advance)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not merged, reason each)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 3 — frontend batches`)
- Local only (gitignored): `.test-audit/fe_batch.mjs`, `.test-audit/frontend-before.json`, `.test-audit/fe-gate.log`, `.test-audit/fe-files-ui-<k>.txt`, `.test-audit/msg-fe-ui-param-<k>.txt`

**Interfaces:**
- Consumes: CLI `node frontend/scripts/test-audit.mjs` and `.test-audit/frontend-analysis.json` (V268-42b); lib `areaOf`, `fileImports`, `resolveImport` (V268-42); gate `snapshot|compare` (V268-43); V268-44 done (its commits, or `V268-44: no candidates` in progress).
- Produces: no `PARAM` candidate of area `ui` outside `[keep]`; rows in `### Phase 3 — frontend batches`. May run beside V268-46 (disjoint folder; both append to `tests/.audit-keep.toml`: the second to commit rebases on the first).

- [ ] **Step 1: Check the preconditions, write the helper, take the before-snapshot**

```bash
git log --oneline -n 80 | grep -E "\(V268-44\)" | head -2; tail -n 40 .superpowers/sdd/progress.md | grep -E "V268-44" | tail -2
```

Expected: a V268-44 commit or progress line. Otherwise stop and report.

Create `.test-audit/fe_batch.mjs` (gitignored scratch shared by Phase 3 tasks; overwrite it):

```js
// v268 Phase 3 scratch helper (gitignored). Run from the worktree root.
//   node .test-audit/fe_batch.mjs list  <BUCKET> <area|all> [<area> ...]
//   node .test-audit/fe_batch.mjs files <BUCKET> <area|all> [<area> ...] -- <n> [<n> ...]
import { existsSync, readFileSync } from 'node:fs';
import { areaOf, fileImports, resolveImport } from '../frontend/scripts/test-audit-lib.mjs';

const analysis = JSON.parse(readFileSync('.test-audit/frontend-analysis.json', 'utf8'));

function selected(bucket, areas) {
  return analysis.candidates.filter(
    (c) => c.bucket === bucket && (areas.includes('all') || areas.includes(areaOf(c.file))));
}

function list(bucket, areas) {
  const cands = selected(bucket, areas);
  const removable = cands.reduce((n, c) => n + c.removable, 0);
  console.log(`== ${areas.join(',')}: ${cands.length} ${bucket} candidate(s), ${removable} removable;`
    + ` ${analysis.tests} tests in ${analysis.specFiles} spec files`);
  cands.forEach((c, i) => {
    console.log(`${String(i + 1).padStart(3)} removable=${c.removable} ${c.file} | ${c.detail}`);
    c.ids.forEach((id) => console.log(`      ${id}`));
  });
}

function sourcesOf(spec) {
  const out = [spec.replace(/\.spec\.ts$/, '.ts')];
  if (!existsSync(spec)) return out;
  for (const entry of fileImports(spec, readFileSync(spec, 'utf8'))) {
    const path = resolveImport(spec, entry.specifier, existsSync);
    if (path && path.endsWith('.ts') && !path.endsWith('.spec.ts')) out.push(path);
  }
  return out;
}

function files(bucket, areas, numbers) {
  const cands = selected(bucket, areas);
  const snap = JSON.parse(readFileSync('.test-audit/frontend-before.json', 'utf8'));
  const covered = new Set(Object.keys(snap.coverage));
  const specs = new Set(numbers.flatMap((n) => cands[n - 1].ids.map((id) => id.split('::')[0])));
  const wanted = new Set([...specs].flatMap(sourcesOf).filter((p) => covered.has(p)));
  console.log([...(wanted.size ? wanted : covered)].sort().join(' '));
}

const [cmd, bucket, ...rest] = process.argv.slice(2);
const dash = rest.indexOf('--');
const areas = dash < 0 ? rest : rest.slice(0, dash);
if (cmd === 'list' && bucket && areas.length) list(bucket, areas);
else if (cmd === 'files' && bucket && areas.length && dash >= 0) files(bucket, areas, rest.slice(dash + 1).map(Number));
else {
  console.error('usage: list|files <BUCKET> <area|all>... [-- <n>...]');
  process.exit(2);
}
```

```bash
node frontend/scripts/test-audit.mjs
node .test-audit/fe_batch.mjs list PARAM ui
node frontend/scripts/test-audit-gate.mjs snapshot --out .test-audit/frontend-before.json > .test-audit/fe-gate.log 2>&1; echo "exit=$?"; tail -n 3 .test-audit/fe-gate.log
```

Expected: the audit summary; one `==` line; `exit=0` and `snapshot: <n> files, ...` (10-minute timeout; a before-run with failed tests prints `GATE FAIL`: stop and report). `0 PARAM candidate(s)`: append `V268-45: no candidates` to `.superpowers/sdd/progress.md` and stop. Note the `tests` number.

- [ ] **Step 2: Refresh the batch's list**

Before every batch (a merge renumbers the list):

```bash
node frontend/scripts/test-audit.mjs
node .test-audit/fe_batch.mjs list PARAM ui
```

Take the first (up to) 10 candidates and read every member test in full (with its `describe` and `beforeEach`) before editing. Write the gate list before editing:

```bash
node .test-audit/fe_batch.mjs files PARAM ui -- <the batch's numbers> > .test-audit/fe-files-ui-<k>.txt
```

- [ ] **Step 3: Merge each candidate into one `it.each`**

A `PARAM` candidate's members have the same shape hash: same calls, properties and imported names, differing only in literals. For each candidate:

1. **Pick the home.** All members in one `describe`: there, at the first member's position. Members in two describes or two files: the one holding most members (tie: the spec file whose stem names the source under test).
2. **Keep instead of merging** (every member id to `[keep]` with the quoted reason) when: members sit under `describe` blocks whose `beforeEach`/`TestBed.configureTestingModule` setup differs (`"param: describe setup differs"`); a member is wrapped in `fakeAsync`/`waitForAsync` and another is not (`"param: async wrapper mix"`); the merge needs more than 6 varying values per case (`"param: <n> values; merged test unreadable"`); a member is already an `it.each` over differently shaped rows (`"param: already it.each with other rows"`); the members' titles share nothing a reader could name the merged test after **and** the cases test different features (`"param: same shape, different behaviour"`).
3. **Write the merged test.** One row object per member, its varying literals as named properties after their role, plus `case`: the member's title minus the members' common prefix (e.g. `clamps the page to the last page` → `to the last page`), with ` (<plan id or bug>)` appended when the member's title or a comment above it names one. Title: the common prefix plus ` $case`; Vitest interpolates `$case` from the row. A comment above the `it.each` lists every merged member title and any provenance comment it had (frontend tests have no docstring). Members that were `async` make the merged callback `async`. A member under `it.skip` stays a separate test (`"param: skipped member"` in `[keep]`). Members already in an `it.each` with the same row shape: their rows join the table, `case` values unchanged.
4. **Delete the members**, then any import or module `const` only they used.

Illustration (the names are not repo symbols; the shape is what to write):

```ts
// before: frontend/src/app/ui/example-pager.spec.ts
describe('clampPage', () => {
  it('clamps the page to the last page', () => {
    expect(clampPage(9, 4)).toBe(4);
  });

  it('clamps the page to the first page (v212)', () => {
    expect(clampPage(-1, 4)).toBe(1);
  });
});

// after
describe('clampPage', () => {
  // Merged (v268) from "clamps the page to the last page" and
  // "clamps the page to the first page (v212)".
  it.each([
    { case: 'to the last page', page: 9, pages: 4, expected: 4 },
    { case: 'to the first page (v212)', page: -1, pages: 4, expected: 1 },
  ])('clamps the page $case', ({ page, pages, expected }) => {
    expect(clampPage(page, pages)).toBe(expected);
  });
});
```

The new case id is `<spec>::<describe path> > <title with $case filled>`. Write one commit line per member into `.test-audit/msg-fe-ui-param-<k>.txt` (`k` = batch number): `<old id> -> <spec>::<describe path> > <merged title>[<case>]`.

- [ ] **Step 4: Narrow checks (gate step 4)**

```bash
node frontend/scripts/test-audit.mjs
node .test-audit/fe_batch.mjs list PARAM ui
npm --prefix frontend run lint > .test-audit/fe-lint.log 2>&1; echo "lint exit=$?"; tail -n 5 .test-audit/fe-lint.log
```

For every edited spec file:

```bash
node frontend/scripts/ng-test.mjs frontend --include <spec path relative to frontend/, e.g. src/app/ui/button.spec.ts> > .test-audit/fe-narrow.log 2>&1; echo "exit=$?"; tail -n 8 .test-audit/fe-narrow.log
```

Expected: `tests` lower than before the batch by the merged candidates' `removable` sum; the batch's candidates gone from the list; `lint exit=0`; each narrow run `exit=0` with the merged test's case count equal to its former member count (a `Timeout waiting for worker` start failure is the known flake: re-run once).

- [ ] **Step 5: Gate the batch (gate step 1)**

```bash
node frontend/scripts/test-audit-gate.mjs compare --before .test-audit/frontend-before.json --files $(cat .test-audit/fe-files-ui-<k>.txt) --promote > .test-audit/fe-gate.log 2>&1; echo "exit=$?"; grep -E "^(lost |skipped rose|after-run has|.* has no coverage|GATE )" .test-audit/fe-gate.log
```

Expected: `exit=0`, `GATE PASS (<n> file(s), promoted)`. **On any failure**, restore the batch (`git checkout HEAD -- <every path this batch edited>`), add the candidate behind the first message (the merge whose source file lost lines, or whose spec failed) to `[keep]` with `"gate: <first failing message>"` (e.g. `"gate: lost frontend/src/app/ui/button.ts: lines 41"`), and redo Steps 3–5 for the batch's other candidates; if none remain, commit only the `[keep]` lines (`test(v268): keep ui PARAM candidates the gate refused (V268-45)`). The gate promotes only on a pass.

- [ ] **Step 6: Commit the batch (gate step 2)**

Finish `.test-audit/msg-fe-ui-param-<k>.txt`: first line `test(v268): merge <n> ui test groups into it.each (V268-45)`, a blank line, the commit lines from Step 3, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A frontend/src/app/ui tests/.audit-keep.toml
git commit -F .test-audit/msg-fe-ui-param-<k>.txt
echo "V268-45 ui batch <k>: merged <m> groups (-<r> tests), kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show only `*.spec.ts` paths under `frontend/src/app/` (a cross-area member file is the one allowed path outside `ui/`; add it explicitly), `tests/.audit-keep.toml`, and nothing under `.test-audit/`. Repeat Steps 2–6 until the list shows `0 PARAM candidate(s)` outside `[keep]`.

- [ ] **Step 7: Record the task in `## Results`**

```bash
node frontend/scripts/test-audit.mjs
node .test-audit/fe_batch.mjs list PARAM ui
```

Expected: `0 PARAM candidate(s)`. In the spec's `## Results`, under `### Phase 3 — frontend batches` (add the heading and table header if no Phase 3 task has yet), append:

```markdown
### Phase 3 — frontend batches

| task | areas | bucket | batches | tests before → after | spec files before → after | merged / deleted | kept | first..last commit |
|---|---|---|---|---|---|---|---|---|
| V268-45 | ui | PARAM | <b> | <before> → <after> | <before> → <after> | <m> | <q> | <hash>..<hash> |
```

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 3 frontend ui PARAM results (V268-45)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-46: Frontend batch: PARAM in `frontend/src/app/workspaces/`

**Model:** sonnet — mechanical merges of Vitest tests that differ only in literals into `it.each`, each checked by a scripted gate; the keep rules below cover the judgement calls.

**Files:**
- Modify: the `frontend/src/app/workspaces/**/*.spec.ts` files named by `PARAM` candidates of area `workspaces` (decided by Step 2, not in advance)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not merged, reason each)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 3 — frontend batches`)
- Local only (gitignored): `.test-audit/fe_batch.mjs`, `.test-audit/frontend-before.json`, `.test-audit/fe-gate.log`, `.test-audit/fe-files-workspaces-<k>.txt`, `.test-audit/msg-fe-workspaces-param-<k>.txt`

**Interfaces:**
- Consumes: CLI `node frontend/scripts/test-audit.mjs` and `.test-audit/frontend-analysis.json` (V268-42b); lib `areaOf`, `fileImports`, `resolveImport` (V268-42); gate `snapshot|compare` (V268-43); V268-44 done (its commits, or `V268-44: no candidates` in progress).
- Produces: no `PARAM` candidate of area `workspaces` outside `[keep]`; rows in `### Phase 3 — frontend batches`. May run beside V268-45 (disjoint folder; both append to `tests/.audit-keep.toml`: the second to commit rebases on the first).

- [ ] **Step 1: Check the preconditions, write the helper, take the before-snapshot**

```bash
git log --oneline -n 80 | grep -E "\(V268-44\)" | head -2; tail -n 40 .superpowers/sdd/progress.md | grep -E "V268-44" | tail -2
```

Expected: a V268-44 commit or progress line. Otherwise stop and report.

Create `.test-audit/fe_batch.mjs` (gitignored scratch shared by Phase 3 tasks; overwrite it):

```js
// v268 Phase 3 scratch helper (gitignored). Run from the worktree root.
//   node .test-audit/fe_batch.mjs list  <BUCKET> <area|all> [<area> ...]
//   node .test-audit/fe_batch.mjs files <BUCKET> <area|all> [<area> ...] -- <n> [<n> ...]
import { existsSync, readFileSync } from 'node:fs';
import { areaOf, fileImports, resolveImport } from '../frontend/scripts/test-audit-lib.mjs';

const analysis = JSON.parse(readFileSync('.test-audit/frontend-analysis.json', 'utf8'));

function selected(bucket, areas) {
  return analysis.candidates.filter(
    (c) => c.bucket === bucket && (areas.includes('all') || areas.includes(areaOf(c.file))));
}

function list(bucket, areas) {
  const cands = selected(bucket, areas);
  const removable = cands.reduce((n, c) => n + c.removable, 0);
  console.log(`== ${areas.join(',')}: ${cands.length} ${bucket} candidate(s), ${removable} removable;`
    + ` ${analysis.tests} tests in ${analysis.specFiles} spec files`);
  cands.forEach((c, i) => {
    console.log(`${String(i + 1).padStart(3)} removable=${c.removable} ${c.file} | ${c.detail}`);
    c.ids.forEach((id) => console.log(`      ${id}`));
  });
}

function sourcesOf(spec) {
  const out = [spec.replace(/\.spec\.ts$/, '.ts')];
  if (!existsSync(spec)) return out;
  for (const entry of fileImports(spec, readFileSync(spec, 'utf8'))) {
    const path = resolveImport(spec, entry.specifier, existsSync);
    if (path && path.endsWith('.ts') && !path.endsWith('.spec.ts')) out.push(path);
  }
  return out;
}

function files(bucket, areas, numbers) {
  const cands = selected(bucket, areas);
  const snap = JSON.parse(readFileSync('.test-audit/frontend-before.json', 'utf8'));
  const covered = new Set(Object.keys(snap.coverage));
  const specs = new Set(numbers.flatMap((n) => cands[n - 1].ids.map((id) => id.split('::')[0])));
  const wanted = new Set([...specs].flatMap(sourcesOf).filter((p) => covered.has(p)));
  console.log([...(wanted.size ? wanted : covered)].sort().join(' '));
}

const [cmd, bucket, ...rest] = process.argv.slice(2);
const dash = rest.indexOf('--');
const areas = dash < 0 ? rest : rest.slice(0, dash);
if (cmd === 'list' && bucket && areas.length) list(bucket, areas);
else if (cmd === 'files' && bucket && areas.length && dash >= 0) files(bucket, areas, rest.slice(dash + 1).map(Number));
else {
  console.error('usage: list|files <BUCKET> <area|all>... [-- <n>...]');
  process.exit(2);
}
```

```bash
node frontend/scripts/test-audit.mjs
node .test-audit/fe_batch.mjs list PARAM workspaces
node frontend/scripts/test-audit-gate.mjs snapshot --out .test-audit/frontend-before.json > .test-audit/fe-gate.log 2>&1; echo "exit=$?"; tail -n 3 .test-audit/fe-gate.log
```

Expected: the audit summary; one `==` line; `exit=0` and `snapshot: <n> files, ...` (10-minute timeout; a before-run with failed tests prints `GATE FAIL`: stop and report). `0 PARAM candidate(s)`: append `V268-46: no candidates` to `.superpowers/sdd/progress.md` and stop. Note the `tests` number.

- [ ] **Step 2: Refresh the batch's list**

Before every batch (a merge renumbers the list):

```bash
node frontend/scripts/test-audit.mjs
node .test-audit/fe_batch.mjs list PARAM workspaces
```

Take the first (up to) 10 candidates and read every member test in full (with its `describe` and `beforeEach`) before editing. Write the gate list before editing:

```bash
node .test-audit/fe_batch.mjs files PARAM workspaces -- <the batch's numbers> > .test-audit/fe-files-workspaces-<k>.txt
```

- [ ] **Step 3: Merge each candidate into one `it.each`**

A `PARAM` candidate's members have the same shape hash: same calls, properties and imported names, differing only in literals. For each candidate:

1. **Pick the home.** All members in one `describe`: there, at the first member's position. Members in two describes or two files: the one holding most members (tie: the spec file whose stem names the source under test).
2. **Keep instead of merging** (every member id to `[keep]` with the quoted reason) when: members sit under `describe` blocks whose `beforeEach`/`TestBed.configureTestingModule` setup differs (`"param: describe setup differs"`); a member is wrapped in `fakeAsync`/`waitForAsync` and another is not (`"param: async wrapper mix"`); the merge needs more than 6 varying values per case (`"param: <n> values; merged test unreadable"`); a member is already an `it.each` over differently shaped rows (`"param: already it.each with other rows"`); the members' titles share nothing a reader could name the merged test after **and** the cases test different features (`"param: same shape, different behaviour"`).
3. **Write the merged test.** One row object per member, its varying literals as named properties after their role, plus `case`: the member's title minus the members' common prefix (e.g. `clamps the page to the last page` → `to the last page`), with ` (<plan id or bug>)` appended when the member's title or a comment above it names one. Title: the common prefix plus ` $case`; Vitest interpolates `$case` from the row. A comment above the `it.each` lists every merged member title and any provenance comment it had (frontend tests have no docstring). Members that were `async` make the merged callback `async`. A member under `it.skip` stays a separate test (`"param: skipped member"` in `[keep]`). Members already in an `it.each` with the same row shape: their rows join the table, `case` values unchanged.
4. **Delete the members**, then any import or module `const` only they used.

Illustration (the names are not repo symbols; the shape is what to write):

```ts
// before: frontend/src/app/workspaces/example/example-pager.spec.ts
describe('clampPage', () => {
  it('clamps the page to the last page', () => {
    expect(clampPage(9, 4)).toBe(4);
  });

  it('clamps the page to the first page (v212)', () => {
    expect(clampPage(-1, 4)).toBe(1);
  });
});

// after
describe('clampPage', () => {
  // Merged (v268) from "clamps the page to the last page" and
  // "clamps the page to the first page (v212)".
  it.each([
    { case: 'to the last page', page: 9, pages: 4, expected: 4 },
    { case: 'to the first page (v212)', page: -1, pages: 4, expected: 1 },
  ])('clamps the page $case', ({ page, pages, expected }) => {
    expect(clampPage(page, pages)).toBe(expected);
  });
});
```

The new case id is `<spec>::<describe path> > <title with $case filled>`. Write one commit line per member into `.test-audit/msg-fe-workspaces-param-<k>.txt` (`k` = batch number): `<old id> -> <spec>::<describe path> > <merged title>[<case>]`.

- [ ] **Step 4: Narrow checks (gate step 4)**

```bash
node frontend/scripts/test-audit.mjs
node .test-audit/fe_batch.mjs list PARAM workspaces
npm --prefix frontend run lint > .test-audit/fe-lint.log 2>&1; echo "lint exit=$?"; tail -n 5 .test-audit/fe-lint.log
```

For every edited spec file:

```bash
node frontend/scripts/ng-test.mjs frontend --include <spec path relative to frontend/, e.g. src/app/workspaces/analytics/analytics.columns.spec.ts> > .test-audit/fe-narrow.log 2>&1; echo "exit=$?"; tail -n 8 .test-audit/fe-narrow.log
```

Expected: `tests` lower than before the batch by the merged candidates' `removable` sum; the batch's candidates gone from the list; `lint exit=0`; each narrow run `exit=0` with the merged test's case count equal to its former member count (a `Timeout waiting for worker` start failure is the known flake: re-run once).

- [ ] **Step 5: Gate the batch (gate step 1)**

```bash
node frontend/scripts/test-audit-gate.mjs compare --before .test-audit/frontend-before.json --files $(cat .test-audit/fe-files-workspaces-<k>.txt) --promote > .test-audit/fe-gate.log 2>&1; echo "exit=$?"; grep -E "^(lost |skipped rose|after-run has|.* has no coverage|GATE )" .test-audit/fe-gate.log
```

Expected: `exit=0`, `GATE PASS (<n> file(s), promoted)`. **On any failure**, restore the batch (`git checkout HEAD -- <every path this batch edited>`), add the candidate behind the first message (the merge whose source file lost lines, or whose spec failed) to `[keep]` with `"gate: <first failing message>"` (e.g. `"gate: lost frontend/src/app/workspaces/analytics/analytics.columns.ts: lines 41"`), and redo Steps 3–5 for the batch's other candidates; if none remain, commit only the `[keep]` lines (`test(v268): keep workspaces PARAM candidates the gate refused (V268-46)`). The gate promotes only on a pass.

- [ ] **Step 6: Commit the batch (gate step 2)**

Finish `.test-audit/msg-fe-workspaces-param-<k>.txt`: first line `test(v268): merge <n> workspaces test groups into it.each (V268-46)`, a blank line, the commit lines from Step 3, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A frontend/src/app/workspaces tests/.audit-keep.toml
git commit -F .test-audit/msg-fe-workspaces-param-<k>.txt
echo "V268-46 workspaces batch <k>: merged <m> groups (-<r> tests), kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show only `*.spec.ts` paths under `frontend/src/app/` (a cross-area member file is the one allowed path outside `workspaces/`; add it explicitly), `tests/.audit-keep.toml`, and nothing under `.test-audit/`. Repeat Steps 2–6 until the list shows `0 PARAM candidate(s)` outside `[keep]`.

- [ ] **Step 7: Record the task in `## Results`**

```bash
node frontend/scripts/test-audit.mjs
node .test-audit/fe_batch.mjs list PARAM workspaces
```

Expected: `0 PARAM candidate(s)`. In the spec's `## Results`, under `### Phase 3 — frontend batches` (add the heading and table header if no Phase 3 task has yet), append:

```markdown
### Phase 3 — frontend batches

| task | areas | bucket | batches | tests before → after | spec files before → after | merged / deleted | kept | first..last commit |
|---|---|---|---|---|---|---|---|---|
| V268-46 | workspaces | PARAM | <b> | <before> → <after> | <before> → <after> | <m> | <q> | <hash>..<hash> |
```

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 3 frontend workspaces PARAM results (V268-46)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-47: Frontend batch: PARAM in `shell/`, `stores/`, `api/`, `auth/`, `pwa/`, `routing/`, `voice/`, `testing/`, root

**Model:** sonnet — mechanical merges of Vitest tests that differ only in literals into `it.each`, each checked by a scripted gate; the keep rules below cover the judgement calls.

**Files:**
- Modify: the `*.spec.ts` files under `frontend/src/app/{shell,stores,api,auth,pwa,routing,voice,testing}/` and directly in `frontend/src/app/` (area `root`, today `app.routes.spec.ts`) named by `PARAM` candidates of those areas (decided by Step 2, not in advance)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not merged, reason each)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 3 — frontend batches`)
- Local only (gitignored): `.test-audit/fe_batch.mjs`, `.test-audit/frontend-before.json`, `.test-audit/fe-gate.log`, `.test-audit/fe-files-rest-<k>.txt`, `.test-audit/msg-fe-rest-param-<k>.txt`

**Interfaces:**
- Consumes: CLI `node frontend/scripts/test-audit.mjs` and `.test-audit/frontend-analysis.json` (V268-42b); lib `areaOf`, `fileImports`, `resolveImport` (V268-42); gate `snapshot|compare` (V268-43); V268-44 done (its commits, or `V268-44: no candidates` in progress).
- Produces: no `PARAM` candidate of areas `shell`, `stores`, `api`, `auth`, `pwa`, `routing`, `voice`, `testing`, `root` outside `[keep]`; rows in `### Phase 3 — frontend batches`. Runs after the {V268-45, V268-46} pair (Parallelisation); V268-48 needs it.

- [ ] **Step 1: Check the preconditions, write the helper, take the before-snapshot**

```bash
git log --oneline -n 80 | grep -E "\(V268-44\)" | head -2; tail -n 40 .superpowers/sdd/progress.md | grep -E "V268-44" | tail -2
```

Expected: a V268-44 commit or progress line. Otherwise stop and report.

Create `.test-audit/fe_batch.mjs` (gitignored scratch shared by Phase 3 tasks; overwrite it):

```js
// v268 Phase 3 scratch helper (gitignored). Run from the worktree root.
//   node .test-audit/fe_batch.mjs list  <BUCKET> <area|all> [<area> ...]
//   node .test-audit/fe_batch.mjs files <BUCKET> <area|all> [<area> ...] -- <n> [<n> ...]
import { existsSync, readFileSync } from 'node:fs';
import { areaOf, fileImports, resolveImport } from '../frontend/scripts/test-audit-lib.mjs';

const analysis = JSON.parse(readFileSync('.test-audit/frontend-analysis.json', 'utf8'));

function selected(bucket, areas) {
  return analysis.candidates.filter(
    (c) => c.bucket === bucket && (areas.includes('all') || areas.includes(areaOf(c.file))));
}

function list(bucket, areas) {
  const cands = selected(bucket, areas);
  const removable = cands.reduce((n, c) => n + c.removable, 0);
  console.log(`== ${areas.join(',')}: ${cands.length} ${bucket} candidate(s), ${removable} removable;`
    + ` ${analysis.tests} tests in ${analysis.specFiles} spec files`);
  cands.forEach((c, i) => {
    console.log(`${String(i + 1).padStart(3)} removable=${c.removable} ${c.file} | ${c.detail}`);
    c.ids.forEach((id) => console.log(`      ${id}`));
  });
}

function sourcesOf(spec) {
  const out = [spec.replace(/\.spec\.ts$/, '.ts')];
  if (!existsSync(spec)) return out;
  for (const entry of fileImports(spec, readFileSync(spec, 'utf8'))) {
    const path = resolveImport(spec, entry.specifier, existsSync);
    if (path && path.endsWith('.ts') && !path.endsWith('.spec.ts')) out.push(path);
  }
  return out;
}

function files(bucket, areas, numbers) {
  const cands = selected(bucket, areas);
  const snap = JSON.parse(readFileSync('.test-audit/frontend-before.json', 'utf8'));
  const covered = new Set(Object.keys(snap.coverage));
  const specs = new Set(numbers.flatMap((n) => cands[n - 1].ids.map((id) => id.split('::')[0])));
  const wanted = new Set([...specs].flatMap(sourcesOf).filter((p) => covered.has(p)));
  console.log([...(wanted.size ? wanted : covered)].sort().join(' '));
}

const [cmd, bucket, ...rest] = process.argv.slice(2);
const dash = rest.indexOf('--');
const areas = dash < 0 ? rest : rest.slice(0, dash);
if (cmd === 'list' && bucket && areas.length) list(bucket, areas);
else if (cmd === 'files' && bucket && areas.length && dash >= 0) files(bucket, areas, rest.slice(dash + 1).map(Number));
else {
  console.error('usage: list|files <BUCKET> <area|all>... [-- <n>...]');
  process.exit(2);
}
```

```bash
node frontend/scripts/test-audit.mjs
node .test-audit/fe_batch.mjs list PARAM shell stores api auth pwa routing voice testing root
node frontend/scripts/test-audit-gate.mjs snapshot --out .test-audit/frontend-before.json > .test-audit/fe-gate.log 2>&1; echo "exit=$?"; tail -n 3 .test-audit/fe-gate.log
```

Expected: the audit summary; one `==` line; `exit=0` and `snapshot: <n> files, ...` (10-minute timeout; a before-run with failed tests prints `GATE FAIL`: stop and report). `0 PARAM candidate(s)`: append `V268-47: no candidates` to `.superpowers/sdd/progress.md` and stop. Note the `tests` number.

- [ ] **Step 2: Refresh the batch's list**

Before every batch (a merge renumbers the list):

```bash
node frontend/scripts/test-audit.mjs
node .test-audit/fe_batch.mjs list PARAM shell stores api auth pwa routing voice testing root
```

Take the first (up to) 10 candidates and read every member test in full (with its `describe` and `beforeEach`) before editing. Write the gate list before editing:

```bash
node .test-audit/fe_batch.mjs files PARAM shell stores api auth pwa routing voice testing root -- <the batch's numbers> > .test-audit/fe-files-rest-<k>.txt
```

- [ ] **Step 3: Merge each candidate into one `it.each`**

A `PARAM` candidate's members have the same shape hash: same calls, properties and imported names, differing only in literals. For each candidate:

1. **Pick the home.** All members in one `describe`: there, at the first member's position. Members in two describes or two files: the one holding most members (tie: the spec file whose stem names the source under test).
2. **Keep instead of merging** (every member id to `[keep]` with the quoted reason) when: members sit under `describe` blocks whose `beforeEach`/`TestBed.configureTestingModule` setup differs (`"param: describe setup differs"`); a member is wrapped in `fakeAsync`/`waitForAsync` and another is not (`"param: async wrapper mix"`); the merge needs more than 6 varying values per case (`"param: <n> values; merged test unreadable"`); a member is already an `it.each` over differently shaped rows (`"param: already it.each with other rows"`); the members' titles share nothing a reader could name the merged test after **and** the cases test different features (`"param: same shape, different behaviour"`).
3. **Write the merged test.** One row object per member, its varying literals as named properties after their role, plus `case`: the member's title minus the members' common prefix (e.g. `clamps the page to the last page` → `to the last page`), with ` (<plan id or bug>)` appended when the member's title or a comment above it names one. Title: the common prefix plus ` $case`; Vitest interpolates `$case` from the row. A comment above the `it.each` lists every merged member title and any provenance comment it had (frontend tests have no docstring). Members that were `async` make the merged callback `async`. A member under `it.skip` stays a separate test (`"param: skipped member"` in `[keep]`). Members already in an `it.each` with the same row shape: their rows join the table, `case` values unchanged.
4. **Delete the members**, then any import or module `const` only they used.

Illustration (the names are not repo symbols; the shape is what to write):

```ts
// before: frontend/src/app/stores/example-pager.spec.ts
describe('clampPage', () => {
  it('clamps the page to the last page', () => {
    expect(clampPage(9, 4)).toBe(4);
  });

  it('clamps the page to the first page (v212)', () => {
    expect(clampPage(-1, 4)).toBe(1);
  });
});

// after
describe('clampPage', () => {
  // Merged (v268) from "clamps the page to the last page" and
  // "clamps the page to the first page (v212)".
  it.each([
    { case: 'to the last page', page: 9, pages: 4, expected: 4 },
    { case: 'to the first page (v212)', page: -1, pages: 4, expected: 1 },
  ])('clamps the page $case', ({ page, pages, expected }) => {
    expect(clampPage(page, pages)).toBe(expected);
  });
});
```

The new case id is `<spec>::<describe path> > <title with $case filled>`. Write one commit line per member into `.test-audit/msg-fe-rest-param-<k>.txt` (`k` = batch number): `<old id> -> <spec>::<describe path> > <merged title>[<case>]`.

- [ ] **Step 4: Narrow checks (gate step 4)**

```bash
node frontend/scripts/test-audit.mjs
node .test-audit/fe_batch.mjs list PARAM shell stores api auth pwa routing voice testing root
npm --prefix frontend run lint > .test-audit/fe-lint.log 2>&1; echo "lint exit=$?"; tail -n 5 .test-audit/fe-lint.log
```

For every edited spec file:

```bash
node frontend/scripts/ng-test.mjs frontend --include <spec path relative to frontend/, e.g. src/app/stores/analytics.store.spec.ts> > .test-audit/fe-narrow.log 2>&1; echo "exit=$?"; tail -n 8 .test-audit/fe-narrow.log
```

Expected: `tests` lower than before the batch by the merged candidates' `removable` sum; the batch's candidates gone from the list; `lint exit=0`; each narrow run `exit=0` with the merged test's case count equal to its former member count (a `Timeout waiting for worker` start failure is the known flake: re-run once).

- [ ] **Step 5: Gate the batch (gate step 1)**

```bash
node frontend/scripts/test-audit-gate.mjs compare --before .test-audit/frontend-before.json --files $(cat .test-audit/fe-files-rest-<k>.txt) --promote > .test-audit/fe-gate.log 2>&1; echo "exit=$?"; grep -E "^(lost |skipped rose|after-run has|.* has no coverage|GATE )" .test-audit/fe-gate.log
```

Expected: `exit=0`, `GATE PASS (<n> file(s), promoted)`. **On any failure**, restore the batch (`git checkout HEAD -- <every path this batch edited>`), add the candidate behind the first message (the merge whose source file lost lines, or whose spec failed) to `[keep]` with `"gate: <first failing message>"` (e.g. `"gate: lost frontend/src/app/stores/analytics.store.ts: lines 41"`), and redo Steps 3–5 for the batch's other candidates; if none remain, commit only the `[keep]` lines (`test(v268): keep shell/stores/rest PARAM candidates the gate refused (V268-47)`). The gate promotes only on a pass.

- [ ] **Step 6: Commit the batch (gate step 2)**

Finish `.test-audit/msg-fe-rest-param-<k>.txt`: first line `test(v268): merge <n> shell/stores/rest test groups into it.each (V268-47)`, a blank line, the commit lines from Step 3, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add -A frontend/src/app/shell frontend/src/app/stores frontend/src/app/api frontend/src/app/auth frontend/src/app/pwa frontend/src/app/routing frontend/src/app/voice frontend/src/app/testing tests/.audit-keep.toml
git add frontend/src/app/*.spec.ts
git commit -F .test-audit/msg-fe-rest-param-<k>.txt
echo "V268-47 rest batch <k>: merged <m> groups (-<r> tests), kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show only `*.spec.ts` paths under `frontend/src/app/` (a cross-area member file is the one allowed path outside these folders; add it explicitly), `tests/.audit-keep.toml`, and nothing under `.test-audit/`. Repeat Steps 2–6 until the list shows `0 PARAM candidate(s)` outside `[keep]`.

- [ ] **Step 7: Record the task in `## Results`**

```bash
node frontend/scripts/test-audit.mjs
node .test-audit/fe_batch.mjs list PARAM shell stores api auth pwa routing voice testing root
```

Expected: `0 PARAM candidate(s)`. In the spec's `## Results`, under `### Phase 3 — frontend batches` (add the heading and table header if no Phase 3 task has yet), append:

```markdown
### Phase 3 — frontend batches

| task | areas | bucket | batches | tests before → after | spec files before → after | merged / deleted | kept | first..last commit |
|---|---|---|---|---|---|---|---|---|
| V268-47 | shell, stores, api, auth, pwa, routing, voice, testing, root | PARAM | <b> | <before> → <after> | <before> → <after> | <m> | <q> | <hash>..<hash> |
```

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 3 frontend shell/stores/rest PARAM results (V268-47)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-48: Frontend batch: CONTRACT into `frontend/src/testing/`

**Model:** sonnet — per-feature contract helpers over specs the report names; the helper shape, naming, compile checks and gate are fixed below, the judgement is which setups a factory can carry.

**Files:**
- Create: `frontend/src/testing/<feature>.contract.ts`, one per contract feature (names chosen in Step 2 from the report, kebab-case, e.g. `resettable-store.contract.ts`)
- Modify: the `frontend/src/**/*.spec.ts` files that adopt a contract (their merged tests deleted, one `describe<X>Contract(...)` call added)
- Modify: `tests/.audit-keep.toml` (`[keep]` for every candidate not merged, reason each)
- Modify: `docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md` (`## Results` → `### Phase 3 — frontend batches`)
- Local only (gitignored): `.test-audit/fe_batch.mjs`, `.test-audit/frontend-before.json`, `.test-audit/fe-gate.log`, `.test-audit/fe-files-contract-<k>.txt`, `.test-audit/msg-fe-contract-<k>.txt`

**Interfaces:**
- Consumes: CLI `node frontend/scripts/test-audit.mjs` and `.test-audit/frontend-analysis.json` (V268-42b); lib `areaOf`, `fileImports`, `resolveImport` (V268-42); gate `snapshot|compare` (V268-43); V268-45, V268-46, V268-47 done (bucket order: PARAM before CONTRACT).
- Produces: `describe<X>Contract(name: string, make: () => <Subject>): void` per feature in `frontend/src/testing/<feature>.contract.ts` (V268-49 documents the folder and the pattern); no `CONTRACT` candidate outside `[keep]`; rows in `### Phase 3 — frontend batches`.

- [ ] **Step 1: Check the preconditions, write the helper, take the before-snapshot**

```bash
git log --oneline -n 120 | grep -E "\(V268-4[567]\)" | head -3; tail -n 60 .superpowers/sdd/progress.md | grep -E "V268-4[567]" | tail -3
```

Expected: each of V268-45, V268-46 and V268-47 shows a commit or a progress line. Otherwise stop and report.

Create `.test-audit/fe_batch.mjs` (gitignored scratch shared by Phase 3 tasks; overwrite it):

```js
// v268 Phase 3 scratch helper (gitignored). Run from the worktree root.
//   node .test-audit/fe_batch.mjs list  <BUCKET> <area|all> [<area> ...]
//   node .test-audit/fe_batch.mjs files <BUCKET> <area|all> [<area> ...] -- <n> [<n> ...]
import { existsSync, readFileSync } from 'node:fs';
import { areaOf, fileImports, resolveImport } from '../frontend/scripts/test-audit-lib.mjs';

const analysis = JSON.parse(readFileSync('.test-audit/frontend-analysis.json', 'utf8'));

function selected(bucket, areas) {
  return analysis.candidates.filter(
    (c) => c.bucket === bucket && (areas.includes('all') || areas.includes(areaOf(c.file))));
}

function list(bucket, areas) {
  const cands = selected(bucket, areas);
  const removable = cands.reduce((n, c) => n + c.removable, 0);
  console.log(`== ${areas.join(',')}: ${cands.length} ${bucket} candidate(s), ${removable} removable;`
    + ` ${analysis.tests} tests in ${analysis.specFiles} spec files`);
  cands.forEach((c, i) => {
    console.log(`${String(i + 1).padStart(3)} removable=${c.removable} ${c.file} | ${c.detail}`);
    c.ids.forEach((id) => console.log(`      ${id}`));
  });
}

function sourcesOf(spec) {
  const out = [spec.replace(/\.spec\.ts$/, '.ts')];
  if (!existsSync(spec)) return out;
  for (const entry of fileImports(spec, readFileSync(spec, 'utf8'))) {
    const path = resolveImport(spec, entry.specifier, existsSync);
    if (path && path.endsWith('.ts') && !path.endsWith('.spec.ts')) out.push(path);
  }
  return out;
}

function files(bucket, areas, numbers) {
  const cands = selected(bucket, areas);
  const snap = JSON.parse(readFileSync('.test-audit/frontend-before.json', 'utf8'));
  const covered = new Set(Object.keys(snap.coverage));
  const specs = new Set(numbers.flatMap((n) => cands[n - 1].ids.map((id) => id.split('::')[0])));
  const wanted = new Set([...specs].flatMap(sourcesOf).filter((p) => covered.has(p)));
  console.log([...(wanted.size ? wanted : covered)].sort().join(' '));
}

const [cmd, bucket, ...rest] = process.argv.slice(2);
const dash = rest.indexOf('--');
const areas = dash < 0 ? rest : rest.slice(0, dash);
if (cmd === 'list' && bucket && areas.length) list(bucket, areas);
else if (cmd === 'files' && bucket && areas.length && dash >= 0) files(bucket, areas, rest.slice(dash + 1).map(Number));
else {
  console.error('usage: list|files <BUCKET> <area|all>... [-- <n>...]');
  process.exit(2);
}
```

```bash
node frontend/scripts/test-audit.mjs
node .test-audit/fe_batch.mjs list CONTRACT all
node frontend/scripts/test-audit-gate.mjs snapshot --out .test-audit/frontend-before.json > .test-audit/fe-gate.log 2>&1; echo "exit=$?"; tail -n 3 .test-audit/fe-gate.log
```

Expected: the audit summary; one `==` line; `exit=0` and `snapshot: <n> files, ...` (10-minute timeout; a before-run with failed tests prints `GATE FAIL`: stop and report). `0 CONTRACT candidate(s)`: append `V268-48: no candidates` to `.superpowers/sdd/progress.md` and stop. Note the `tests` number.

- [ ] **Step 2: Group the candidates into features and decide**

A `CONTRACT` candidate is one behaviour pinned in ≥ 3 spec files or outermost describes (`shape <hash> across <n> files/describes`), or one test title repeated in ≥ 3 that share a source import (`title "<t>" across <n> ...`). Read every member in full, with its file's `beforeEach` and `TestBed` setup. Then:

1. **Group into features.** Candidates whose members sit in the same set of spec files and test the same kind of subject (every store's reset, every page's empty state, every pager's clamping) form one feature and one contract file. A feature name is what the implementations share, in kebab-case (`resettable-store`); the helper is `describe<PascalName>Contract` (`describeResettableStoreContract`).
2. **Keep instead of merging** (every member id to `[keep]` with the quoted reason) when: the members assert different outcomes under one title (`"contract: same title, different behaviour"`); the per-file setups differ in ways a `make` factory returning the subject cannot carry, e.g. one needs `fakeAsync` timing and another a real `HttpTestingController` flush (`"contract: setups differ beyond a factory"`); fewer than 3 members are left after the other rules (`"contract: fewer than 3 implementations"`).
3. **Registry.** When the implementations are listed by an exported production array or map (a route table, a nav-item list, a registry `const`), the contract runs from one spec over that list, plus a completeness test that fails when a list entry has no factory (below). Otherwise each adopting spec calls the helper once.

A batch is one feature (at most 10 candidates). Write its gate list before editing:

```bash
node .test-audit/fe_batch.mjs files CONTRACT all -- <the feature's candidate numbers> > .test-audit/fe-files-contract-<k>.txt
```

- [ ] **Step 3: Write the contract helper**

`frontend/src/testing/<feature>.contract.ts` is compiled by the app build too (`frontend/tsconfig.app.json` includes `src/**/*.ts` with `"types": []`), so it **imports `describe`, `expect`, `it` (and `vi` if needed) from `'vitest'` explicitly** and uses no Node API. Test titles carry the implementation name (spec §2), and a header comment carries provenance: every merged test id and any plan id or bug the members named.

Illustration (the names are not repo symbols; the shape is what to write):

```ts
// frontend/src/testing/resettable-store.contract.ts
import { describe, expect, it } from 'vitest';

/**
 * Contract (v268): every resettable store returns to its initial state on reset() and
 * forgets a pending error. Merged from:
 *   frontend/src/app/stores/a.store.spec.ts::AStore > reset restores the initial state
 *   frontend/src/app/stores/b.store.spec.ts::BStore > reset restores the initial state (v221)
 *   frontend/src/app/stores/c.store.spec.ts::CStore > reset restores the initial state
 */
export interface ResettableStoreSubject {
  mutate(): void;
  reset(): void;
  state(): unknown;
  initial: unknown;
  error(): unknown;
}

export function describeResettableStoreContract(name: string, make: () => ResettableStoreSubject): void {
  describe(`${name} — resettable store contract`, () => {
    it('reset restores the initial state', () => {
      const subject = make();
      subject.mutate();
      subject.reset();
      expect(subject.state()).toEqual(subject.initial);
    });

    it('reset clears a pending error', () => {
      const subject = make();
      subject.mutate();
      subject.reset();
      expect(subject.error()).toBeNull();
    });
  });
}
```

Each adopting spec (here `frontend/src/app/stores/a.store.spec.ts`) imports the helper by relative path, calls it once with a factory that does that file's own setup, and loses the merged tests:

```ts
import { describeResettableStoreContract } from '../../testing/resettable-store.contract';

describeResettableStoreContract('AStore', () => {
  TestBed.configureTestingModule({ providers: [AStore] });
  const store = TestBed.inject(AStore);
  return {
    mutate: () => store.select('x'),
    reset: () => store.reset(),
    state: () => store.snapshot(),
    initial: AStore.INITIAL,
    error: () => store.error(),
  };
});
```

With a registry (Step 2.3), one spec runs `describe.each` over the factories and pins completeness:

```ts
const FACTORIES: Record<string, () => ResettableStoreSubject> = { AStore: makeA, BStore: makeB };

describe.each(Object.entries(FACTORIES))('%s', (name, make) => {
  describeResettableStoreContract(name, make);
});

it('covers every registered store', () => {
  expect(Object.keys(FACTORIES).sort()).toEqual(STORE_REGISTRY.map((s) => s.name).sort());
});
```

Per-file specs keep only what is specific to that implementation. New ids are `<spec>::<Name> — <feature> contract > <test title>`; write one commit line per merged member into `.test-audit/msg-fe-contract-<k>.txt`: `<old id> -> <spec>::<Name> — <feature> contract > <test title>`.

- [ ] **Step 4: Compile and narrow checks (gate step 4)**

```bash
node frontend/scripts/test-audit.mjs
node .test-audit/fe_batch.mjs list CONTRACT all
npm --prefix frontend run lint > .test-audit/fe-lint.log 2>&1; echo "lint exit=$?"; tail -n 5 .test-audit/fe-lint.log
npm --prefix frontend run build > .test-audit/fe-build.log 2>&1; echo "build exit=$?"; tail -n 5 .test-audit/fe-build.log
```

For every adopting spec:

```bash
node frontend/scripts/ng-test.mjs frontend --include <spec path relative to frontend/, e.g. src/app/stores/analytics.store.spec.ts> > .test-audit/fe-narrow.log 2>&1; echo "exit=$?"; tail -n 8 .test-audit/fe-narrow.log
```

Expected: `tests` lower than before the batch (by every merged member: the contract's own `it`s live in the `.contract.ts` file, which the audit does not read); the feature's candidates gone from the list; `lint exit=0`; `build exit=0`; each narrow run `exit=0` with the contract's tests listed under `<Name> — <feature> contract` (a `Timeout waiting for worker` start failure is the known flake: re-run once).

Two compile outcomes the Handoff names:

- **The test build cannot resolve or compile the new folder** (`tsconfig.spec.json` includes only `src/**/*.spec.ts` and `.d.ts`; imported files are compiled through their importers, so this is not expected): move the helper to `frontend/src/app/testing/<feature>.contract.ts`, fix the imports, re-run Step 4, and name the reason in the commit message's body (`helper in src/app/testing: <error line>`). Later features follow the same folder.
- **The app build fails on the helper** (`build exit≠0` naming the `.contract.ts` file): add `"src/testing/**"` to `frontend/tsconfig.app.json` `exclude` with a comment in the style of the existing test-only entries (controller decision 2026-12-07: the repo already excludes test-only helpers there), re-run `npm --prefix frontend run build`, and commit that edit with the batch. Only if the build still fails: restore the batch and report BLOCKED with the build error.

- [ ] **Step 5: Gate the batch (gate step 1)**

```bash
node frontend/scripts/test-audit-gate.mjs compare --before .test-audit/frontend-before.json --files $(cat .test-audit/fe-files-contract-<k>.txt) --promote > .test-audit/fe-gate.log 2>&1; echo "exit=$?"; grep -E "^(lost |skipped rose|after-run has|.* has no coverage|GATE )" .test-audit/fe-gate.log
```

Expected: `exit=0`, `GATE PASS (<n> file(s), promoted)`. **On any failure**, restore the batch (`git checkout HEAD -- <edited specs>`, delete the new helper), add the feature's member ids to `[keep]` with `"gate: <first failing message>"`, and go on with the next feature; a batch left with only `[keep]` lines commits them as `test(v268): keep frontend CONTRACT candidates the gate refused (V268-48)`. The gate promotes only on a pass.

- [ ] **Step 6: Commit the batch (gate step 2)**

Finish `.test-audit/msg-fe-contract-<k>.txt`: first line `test(v268): <feature> contract for <n> frontend specs (V268-48)`, a blank line, the commit lines from Step 3, a blank line, `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Then:

```bash
git status --short
git add frontend/src/testing tests/.audit-keep.toml <each adopting spec>
git commit -F .test-audit/msg-fe-contract-<k>.txt
echo "V268-48 contract <feature>: <n> specs adopt it (-<r> tests), kept <q>, gate PASS" >> .superpowers/sdd/progress.md
```

`git status --short` must show nothing left under `frontend/src/` and nothing under `.test-audit/` or `swingbot/`. Repeat Steps 2–6 until the list shows `0 CONTRACT candidate(s)` outside `[keep]`.

- [ ] **Step 7: Record the task in `## Results`**

```bash
node frontend/scripts/test-audit.mjs
node .test-audit/fe_batch.mjs list CONTRACT all
git ls-files frontend/src/testing frontend/src/app/testing | grep "\.contract\.ts$"
```

Expected: `0 CONTRACT candidate(s)`; the list of contract helpers this task created. In the spec's `## Results`, under `### Phase 3 — frontend batches` (add the heading and table header if no Phase 3 task has yet), append the row, and below the table one line per helper (`- frontend/src/testing/<feature>.contract.ts: describe<X>Contract, <n> adopting specs`):

```markdown
### Phase 3 — frontend batches

| task | areas | bucket | batches | tests before → after | spec files before → after | merged / deleted | kept | first..last commit |
|---|---|---|---|---|---|---|---|---|
| V268-48 | all | CONTRACT | <b> | <before> → <after> | <before> → <after> | <m> | <q> | <hash>..<hash> |
```

```bash
git add docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
git commit -m "docs(v268): Phase 3 frontend CONTRACT results (V268-48)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

