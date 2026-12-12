# v268 — Test consolidation, part 8: the frontend audit tool (Node mirror: PARAM, CONTRACT, RETIRED-DEAD; whole-run coverage gate)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-07-v268-test-consolidation-design.md](../specs/2026-12-07-v268-test-consolidation-design.md)
**Index:** [2026-12-07-v268-test-consolidation_0-index.md](2026-12-07-v268-test-consolidation_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Tasks V268-41..V268-43, with V268-42b (the CLI, split from V268-42 at the 20 KB task cap). Phase 3 starts after Phase 2 is merged (Handoff 1). V268-41 → V268-42 → V268-42b (same lib and test files); V268-43 is independent of all three and may run beside V268-41. All work runs in the worktree `.claude/worktrees/v268-test-consolidation`; every path and command below is relative to that worktree's root. Commits carry author and committer `caominhgiahuy@gmail.com`.

**Never `cd frontend`** (the repo hooks block it for agents): run Node scripts by path from the worktree root and npm with `npm --prefix frontend ...`. The `node --test` files are run by hand, like every other `frontend/scripts/*.test.mjs`; CI does not run them (brief § 3), and no task changes `.github/`.

What the backend tool (parts 1–3) fixes and this mirror follows:

- **One keep file for both stacks**: `tests/.audit-keep.toml` (V268-1), tables `[protected]`, `[keep]`, `[renamed]`. Key matching is `protect.key_matches`: a key equals the id, or a key holding `::` matches ids starting with `key + " > "` or `key + "::"`, or a key without `::` is a path prefix. The Node lib parses only the subset the file's header promises (`[table]` headers, `"key" = "value"` lines, `#` comments).
- **Candidates are a bucket, ids, removable count and a detail string**; `removable` is `ids.length - 1` for `PARAM`/`CONTRACT` (n tests become one) and `ids.length` for `RETIRED-DEAD`. Protected and `[keep]` ids are dropped from each candidate after bucketing; a candidate left below its floor (2 for merge buckets, 1 otherwise) is dropped (part 2 header).
- **`PARAM` vs `CONTRACT`**: a shape group spanning ≥ 3 owners is `CONTRACT`, otherwise `PARAM`, so no group is counted twice; a name group (same title in ≥ 3 owners) is `CONTRACT` only when its members share a repo import, and is dropped when a shape group already holds all its ids (part 2 `find_contract`).
- **Shape hash**: literals become one placeholder, locally bound names become `_v0`, `_v1`, … in first-binding order, the test's own title is dropped; called function names, property names, parameter names and imported names are kept, so tests of different functions never hash alike (part 1 V268-2).
- **The gate fails on a lost line, a skip rise or a red run**; a pass with promotion makes the after-run the next batch's before-state (part 3 header).

Decisions this part fixes (beyond the index contracts):

- **Test ids** are `<repo-relative spec path>::<describe titles and the test title joined by " > ">`, e.g. `frontend/src/app/ui/pager.spec.ts::Pager > clamps the page`. The `frontend/` prefix keeps frontend keys apart from backend node ids in the shared keep file. A title that is not a string literal is its source text.
- **Owner** (for `CONTRACT`) = spec file + outermost `describe` title (the frontend's file + class).
- **A test** is a call whose callee root is `it`, `test`, `fit` or `xit` (`it.skip`, `it.only`, `it.each([...])` included) with a function as its second argument; a **suite** is the same with `describe`, `fdescribe` or `xdescribe`. `it.todo` (no function) makes no record. `it.each` tests are one record, like a parametrize function in the backend.
- **Records carry an extra field `imports: string[]`** (additive to the ledger shape): the repo-relative paths of the spec file's relative imports, resolved (`frontend/src/app/ui/pager`, no extension). Package imports (`@angular/...`, `vitest`) are not repo imports.
- **RETIRED-DEAD** reads module-level imports only (Vitest specs import at the top); a missing module or a missing named export makes every test of that file one candidate (one candidate per file, like the backend's per file and reason). A namespace import (`* as x`) or a side-effect import checks only that the module exists; an import of a non-TypeScript file (`.json`, `.css`) checks only that the file exists.
- **The gate's snapshot file** is `{"coverage": {<repo-relative path>: <istanbul file coverage>}, "tests": {"passed", "failed", "skipped"}}`; `lostLines` takes the `coverage` halves. Coverage comes from `ng test --coverage --coverage-reporters=json` (`frontend/coverage/frontend/coverage-final.json`, the builder's default `coverage/<project>` folder, already gitignored by `frontend/.gitignore`); counts come from Vitest's JSON reporter (`skipped` = pending + todo).
- **`compare --files`** takes repo-relative source paths; a `*.spec.ts` path is mapped to its source sibling (`x.spec.ts` → `x.ts`), so a batch can pass the spec files it touched.
- **The 60 s start timeout is retried**: a run whose output contains `Timeout waiting for worker` is re-run, at most twice more (`vitest.config.ts` header, `testing-cost.md` § Frontend: ng test times out); any other red run fails the gate.
- **Extra helpers (no ledger contract, available to part 9)**: lib `keyMatches(id, key)`, `exclusionReason(id, keep)`, `applyKeep(candidates, keep)`, `recordId(record)`, `fileImports(file, source)`, `resolveImport(fromFile, specifier, exists)`, `areaOf(file)`, `renderReport(analysis)`; gate lib `normalizeCoverage(cov, repo)`, `coveredLines(fileCov)`, `coverageFile(frontend)`, `sourceFor(path)`, `testCounts(report)`, `isStartTimeout(text)`, `parseGateArgs(argv)`, `ngCoverageInvocation(frontend, execPath, jsonOut)`, `evaluate(before, after, files)`.

# Phase 3 — Frontend audit tool

### Task V268-41: Frontend audit lib: spec records, shape hash, PARAM, CONTRACT

**Model:** sonnet — a new pure module mirroring finished backend rules over the TypeScript AST; every rule and name is fixed above.

**Files:**
- Create: `frontend/scripts/test-audit-lib.mjs`
- Create: `frontend/scripts/test-audit-lib.test.mjs` (test; `node --test`, run by hand)

**Interfaces:**
- Consumes: `tests/.audit-keep.toml` (V268-1; the test parses the real file); `typescript` (already a frontend devDependency, `~5.9.2`).
- Produces: `specRecords(file: string, source: string) -> Array<{file, title, describePath: string[], line, shape, imports: string[]}>`; `shapeHash(node: ts.Node) -> string` (12 hex chars); `findParam(records) -> Candidate[]`; `findContract(records) -> Candidate[]`; `Candidate = {bucket, file, ids: string[], removable, detail}`; `parseKeepToml(text: string) -> {protected, keep, renamed}` (string-to-string maps). Extra exports used by V268-42: `MERGE_BUCKETS`, `CONTRACT_MIN_OWNERS = 3`, `recordId(record)`, `removableCount(bucket, n)`, `sortCandidates(cands)`, `parseSource(file, source)`, `lineOf(sf, node)`.

- [ ] **Step 1: Write the failing tests**

Create `frontend/scripts/test-audit-lib.test.mjs`:

```js
// node --test frontend/scripts/test-audit-lib.test.mjs
// v268 frontend test audit, the pure half (spec docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
// §1 "Frontend mirror", §2 merge rules). V268-42 appends RETIRED-DEAD and the CLI's tests to this file.
import { strict as assert } from 'node:assert';
import { readFileSync } from 'node:fs';
import { describe, test } from 'node:test';
import {
  CONTRACT_MIN_OWNERS, findContract, findParam, parseKeepToml, recordId, shapeHash, specRecords,
} from './test-audit-lib.mjs';

const UI = 'frontend/src/app/ui';

function wrap(code, imports = '') {
  return `${imports}\ndescribe('Top', () => {\n  it('case', () => {\n${code}\n  });\n});\n`;
}
function shapeOf(code) {
  const [rec] = specRecords(`${UI}/x.spec.ts`, wrap(code));
  return rec.shape;
}
function rec(file, title, shape, { path = ['D'], imports = [] } = {}) {
  return { file: `${UI}/${file}`, title, describePath: path, line: 1, shape, imports };
}

describe('parseKeepToml', () => {
  test('reads the three tables, comments and escapes', () => {
    const keep = parseKeepToml([
      '# header', '[protected]', '"tests/a.py::test_x" = "parity: live vs replay"  # trailing', '',
      '[keep]', '"frontend/src/app/ui/p.spec.ts::P > a # b" = "reviewed: \\"kept\\""',
      '[renamed]', '"old" = "new"',
    ].join('\n'));
    assert.deepEqual(keep.protected, { 'tests/a.py::test_x': 'parity: live vs replay' });
    assert.deepEqual(keep.keep, { 'frontend/src/app/ui/p.spec.ts::P > a # b': 'reviewed: "kept"' });
    assert.deepEqual(keep.renamed, { old: 'new' });
  });
  test('an empty text gives three empty tables', () => {
    assert.deepEqual(parseKeepToml(''), { protected: {}, keep: {}, renamed: {} });
  });
  test('rejects an unknown table and a line outside the subset', () => {
    assert.throws(() => parseKeepToml('[other]\n'), /unknown table \[other\]/);
    assert.throws(() => parseKeepToml('[keep]\nkey = "v"\n'), /line 2/);
    assert.throws(() => parseKeepToml('"k" = "v"\n'), /line 1/);
  });
  test('the committed keep file parses', () => {
    const text = readFileSync(new URL('../../tests/.audit-keep.toml', import.meta.url), 'utf8');
    assert.deepEqual(Object.keys(parseKeepToml(text)), ['protected', 'keep', 'renamed']);
  });
});

describe('specRecords', () => {
  const src = [
    "import { Pager } from './pager';",
    "import { TestBed } from '@angular/core/testing';",
    "describe('Pager', () => {",
    "  it('clamps the page', () => { expect(new Pager(3).page(9)).toBe(3); });",
    "  describe('when empty', () => {",
    "    it.skip('shows nothing', () => { expect(new Pager(0).page(1)).toBe(0); });",
    "    it.each([[1, 1], [2, 2]])('keeps %s', (a, b) => { expect(new Pager(5).page(a)).toBe(b); });",
    "    it.todo('later');",
    '  });',
    '});',
  ].join('\n');
  const recs = specRecords(`${UI}/pager.spec.ts`, src);

  test('one record per test, with its describe path and line; it.todo makes none', () => {
    assert.deepEqual(recs.map((r) => [r.describePath.join(' > '), r.title, r.line]), [
      ['Pager', 'clamps the page', 4],
      ['Pager > when empty', 'shows nothing', 6],
      ['Pager > when empty', 'keeps %s', 7],
    ]);
  });
  test('an id joins the describe path and the title after the spec path', () => {
    assert.equal(recordId(recs[1]), `${UI}/pager.spec.ts::Pager > when empty > shows nothing`);
  });
  test('imports keep relative modules only, as repo paths without extension', () => {
    assert.deepEqual(recs[0].imports, [`${UI}/pager`]);
  });
  test('a title that is not a literal is its source text', () => {
    const [only] = specRecords('frontend/src/app/x.spec.ts', "const T = 'a';\nit(T, () => { expect(1).toBe(1); });");
    assert.equal(only.title, 'T');
    assert.deepEqual(only.describePath, []);
  });
  test('the same body under different literals shares one shape', () => {
    assert.equal(recs[0].shape, recs[1].shape);
    assert.notEqual(recs[0].shape, recs[2].shape);
  });
});

describe('shapeHash', () => {
  test('literals and local names do not change the shape', () => {
    assert.equal(
      shapeOf("const a = f(1, 'x');\nexpect(a).toBe(true);"),
      shapeOf('const b = f(-2, `y`);\nexpect(b).toBe(null);'),
    );
  });
  for (const [what, a, b] of [
    ['called function', 'expect(f(1)).toBe(1);', 'expect(g(1)).toBe(1);'],
    ['property', 'expect(o.width).toBe(1);', 'expect(o.height).toBe(1);'],
    ['matcher', 'expect(f(1)).toBe(1);', 'expect(f(1)).toEqual(1);'],
    ['operator', 'expect(f(1) === 2).toBe(true);', 'expect(f(1) !== 2).toBe(true);'],
  ]) {
    test(`a different ${what} changes the shape`, () => assert.notEqual(shapeOf(a), shapeOf(b)));
  }
  test('a local named like a property keeps the property name', () => {
    assert.notEqual(
      shapeOf('const width = 1;\nexpect(o.width).toBe(width);'),
      shapeOf('const width = 1;\nexpect(o.height).toBe(width);'),
    );
  });
  test('the hash is 12 hex characters', () => {
    assert.match(shapeOf('expect(1).toBe(1);'), /^[0-9a-f]{12}$/);
    assert.equal(typeof shapeHash, 'function');
  });
});

describe('findParam', () => {
  test('one shape in fewer than three owners is one PARAM candidate: n tests become one', () => {
    const found = findParam([rec('a.spec.ts', 'x', 'h1'), rec('a.spec.ts', 'y', 'h1'),
      rec('b.spec.ts', 'z', 'h1'), rec('a.spec.ts', 'w', 'h2')]);
    assert.equal(found.length, 1);
    const [cand] = found;
    assert.equal(cand.bucket, 'PARAM');
    assert.equal(cand.removable, 2);
    assert.equal(cand.file, `${UI}/a.spec.ts`);
    assert.deepEqual(cand.ids, [`${UI}/a.spec.ts::D > x`, `${UI}/a.spec.ts::D > y`, `${UI}/b.spec.ts::D > z`]);
    assert.match(cand.detail, /^shape h1 in .*a\.spec\.ts, .*b\.spec\.ts$/);
  });
  test('a shape in three owners is left to CONTRACT', () => {
    const recs = ['a', 'b', 'c'].map((k) => rec(`${k}.spec.ts`, 'x', 'h1'));
    assert.deepEqual(findParam(recs), []);
    assert.equal(findContract(recs)[0].bucket, 'CONTRACT');
  });
  test('three outer describes in one file are three owners', () => {
    const recs = ['A', 'B', 'C'].map((d) => rec('a.spec.ts', 'x', 'h1', { path: [d, 'inner'] }));
    assert.deepEqual(findParam(recs), []);
    assert.equal(findContract(recs).length, 1);
  });
  test('candidates rank by removable, then first id', () => {
    const recs = [rec('b.spec.ts', 'p', 'h1'), rec('b.spec.ts', 'q', 'h1'),
      rec('a.spec.ts', 'r', 'h2'), rec('a.spec.ts', 's', 'h2'), rec('c.spec.ts', 't', 'h2')];
    assert.deepEqual(findParam(recs).map((c) => c.removable), [2, 1]);
  });
});

describe('findContract', () => {
  test('a shape across three owners is one candidate', () => {
    const [cand] = findContract(['a', 'b', 'c'].map((k) => rec(`${k}.spec.ts`, `t${k}`, 'h1')));
    assert.equal(CONTRACT_MIN_OWNERS, 3);
    assert.equal(cand.removable, 2);
    assert.match(cand.detail, /^shape h1 across 3 files\/describes$/);
  });
  test('a title across three owners counts only with a shared repo import', () => {
    const shared = ['a', 'b', 'c'].map((k) => rec(`${k}.spec.ts`, 'renders', `s${k}`,
      { imports: [`${UI}/testing/harness`, `${UI}/${k}`] }));
    const loose = ['d', 'e', 'f'].map((k) => rec(`${k}.spec.ts`, 'loads', `t${k}`, { imports: [`${UI}/${k}`] }));
    const found = findContract([...shared, ...loose]);
    assert.equal(found.length, 1);
    assert.match(found[0].detail, /^title "renders" across 3/);
  });
  test('a title group a shape group already holds is not repeated', () => {
    const recs = ['a', 'b', 'c'].map((k) => rec(`${k}.spec.ts`, 'same', 'h1', { imports: [`${UI}/m`] }));
    assert.equal(findContract(recs).length, 1);
  });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node --test frontend/scripts/test-audit-lib.test.mjs`
Expected: FAIL — `Cannot find module '.../frontend/scripts/test-audit-lib.mjs'`.

- [ ] **Step 3: Write the implementation**

Create `frontend/scripts/test-audit-lib.mjs`:

```js
/**
 * v268 frontend test audit, the pure half: spec records, shape hash, PARAM and CONTRACT
 * (spec docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md §1 "Frontend mirror").
 * Mirrors scripts/dev/testaudit/{shapes,buckets}.py over the TypeScript AST. No I/O here:
 * test-audit.mjs reads the files. DUP and SUBSUMED are out of scope for the frontend
 * (Vitest coverage is per run, not per test).
 */
import { createHash } from 'node:crypto';
import { posix } from 'node:path';
import ts from 'typescript';

export const MERGE_BUCKETS = Object.freeze(['PARAM', 'CONTRACT']);
export const CONTRACT_MIN_OWNERS = 3;
const TEST_ROOTS = new Set(['it', 'test', 'fit', 'xit']);
const SUITE_ROOTS = new Set(['describe', 'fdescribe', 'xdescribe']);
const KEEP_TABLES = ['protected', 'keep', 'renamed'];
const LITERAL = '<lit>';
const LITERAL_KINDS = new Set([
  ts.SyntaxKind.StringLiteral, ts.SyntaxKind.NumericLiteral, ts.SyntaxKind.BigIntLiteral,
  ts.SyntaxKind.NoSubstitutionTemplateLiteral, ts.SyntaxKind.TemplateExpression,
  ts.SyntaxKind.RegularExpressionLiteral, ts.SyntaxKind.TrueKeyword, ts.SyntaxKind.FalseKeyword,
  ts.SyntaxKind.NullKeyword,
]);

// ---- keep list (the TOML subset tests/.audit-keep.toml promises) ----

function stripComment(line) {
  let quoted = false;
  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i];
    if (ch === '\\' && quoted) i += 1;
    else if (ch === '"') quoted = !quoted;
    else if (ch === '#' && !quoted) return line.slice(0, i);
  }
  return line;
}

const unescape = (s) => s.replace(/\\(["\\])/g, '$1');

export function parseKeepToml(text) {
  const out = { protected: {}, keep: {}, renamed: {} };
  let table = null;
  text.split(/\r?\n/).forEach((raw, i) => {
    const line = stripComment(raw).trim();
    if (!line) return;
    const header = /^\[([A-Za-z_-]+)\]$/.exec(line);
    if (header) {
      if (!KEEP_TABLES.includes(header[1])) throw new Error(`line ${i + 1}: unknown table [${header[1]}]`);
      table = header[1];
      return;
    }
    const pair = /^"((?:[^"\\]|\\.)*)"\s*=\s*"((?:[^"\\]|\\.)*)"$/.exec(line);
    if (!pair || table === null) throw new Error(`line ${i + 1}: expected "key" = "value" inside a table`);
    out[table][unescape(pair[1])] = unescape(pair[2]);
  });
  return out;
}

// ---- spec records ----

export function parseSource(file, source) {
  return ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TS);
}

export function lineOf(sf, node) {
  return sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1;
}

function calleeRoot(expr) {
  let node = expr;
  while (ts.isPropertyAccessExpression(node) || ts.isCallExpression(node)) node = node.expression;
  return ts.isIdentifier(node) ? node.text : null;
}

function classifyCall(node) {
  const fn = node.arguments[1];
  if (!fn || !(ts.isArrowFunction(fn) || ts.isFunctionExpression(fn))) return null;
  const root = calleeRoot(node.expression);
  if (TEST_ROOTS.has(root)) return { kind: 'test', fn };
  if (SUITE_ROOTS.has(root)) return { kind: 'suite', fn };
  return null;
}

function titleOf(call, sf) {
  const arg = call.arguments[0];
  if (ts.isStringLiteral(arg) || ts.isNoSubstitutionTemplateLiteral(arg)) return arg.text;
  return arg.getText(sf);
}

function repoImports(file, sf) {
  const dir = posix.dirname(file);
  const found = new Set();
  for (const stmt of sf.statements) {
    if (!ts.isImportDeclaration(stmt)) continue;
    const spec = stmt.moduleSpecifier.text;
    if (spec.startsWith('.')) found.add(posix.normalize(posix.join(dir, spec)));
  }
  return [...found].sort();
}

export function specRecords(file, source) {
  const sf = parseSource(file, source);
  const imports = repoImports(file, sf);
  const records = [];
  const visit = (node, path) => {
    const call = ts.isCallExpression(node) ? classifyCall(node) : null;
    if (call?.kind === 'test') {
      records.push({ file, title: titleOf(node, sf), describePath: path, line: lineOf(sf, node),
        shape: shapeHash(call.fn), imports });
      return;
    }
    const next = call?.kind === 'suite' ? [...path, titleOf(node, sf)] : path;
    ts.forEachChild(node, (child) => visit(child, next));
  };
  visit(sf, []);
  return records;
}

export function recordId(record) {
  return `${record.file}::${[...record.describePath, record.title].join(' > ')}`;
}

// ---- shape hash ----

function bindingNames(name, out) {
  if (ts.isIdentifier(name)) {
    out.push(name.text);
    return;
  }
  for (const el of name.elements) if (!ts.isOmittedExpression(el)) bindingNames(el.name, out);
}

function collectLocals(root) {
  const names = [];
  const walk = (node) => {
    if (ts.isVariableDeclaration(node)) bindingNames(node.name, names);
    else if (ts.isParameter(node) && node.parent !== root) bindingNames(node.name, names);
    else if ((ts.isFunctionDeclaration(node) || ts.isClassDeclaration(node)) && node.name) names.push(node.name.text);
    ts.forEachChild(node, walk);
  };
  ts.forEachChild(root, walk);
  const locals = new Map();
  for (const name of names) if (!locals.has(name)) locals.set(name, `_v${locals.size}`);
  return locals;
}

function isLiteral(node) {
  if (LITERAL_KINDS.has(node.kind)) return true;
  return ts.isPrefixUnaryExpression(node) && ts.isNumericLiteral(node.operand)
    && (node.operator === ts.SyntaxKind.MinusToken || node.operator === ts.SyntaxKind.PlusToken);
}

function isMemberName(node) {
  const parent = node.parent;
  if (!parent || parent.name !== node) return false;
  return ts.isPropertyAccessExpression(parent) || ts.isPropertyAssignment(parent)
    || ts.isMethodDeclaration(parent) || ts.isPropertyDeclaration(parent);
}

function emit(node, locals, out) {
  if (isLiteral(node)) {
    out.push(LITERAL);
    return;
  }
  if (ts.isIdentifier(node) || ts.isPrivateIdentifier(node)) {
    out.push(isMemberName(node) ? node.text : (locals.get(node.text) ?? node.text));
    return;
  }
  out.push(`k${node.kind}(`);
  ts.forEachChild(node, (child) => emit(child, locals, out));
  out.push(')');
}

/** Normalised AST of a test function: literals and locally bound names abstracted; called
 *  names, property names, parameter names and imported names kept (backend shapes.py rule). */
export function shapeHash(node) {
  const out = [];
  emit(node, collectLocals(node), out);
  return createHash('sha1').update(out.join(' ')).digest('hex').slice(0, 12);
}

// ---- buckets ----

export function removableCount(bucket, n) {
  return MERGE_BUCKETS.includes(bucket) ? n - 1 : n;
}

export function sortCandidates(cands) {
  return [...cands].sort((a, b) => b.removable - a.removable || (a.ids[0] < b.ids[0] ? -1 : 1));
}

const owner = (r) => `${r.file}::${r.describePath[0] ?? ''}`;

function groupBy(records, keyOf) {
  const groups = new Map();
  for (const r of records) {
    const key = keyOf(r);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(r);
  }
  return groups;
}

function candidate(bucket, members, detail) {
  const ids = members.map(recordId).sort();
  const files = [...new Set(members.map((r) => r.file))].sort();
  return { bucket, file: files[0], ids, removable: removableCount(bucket, ids.length), detail };
}

/** Same shape in >= 2 tests and < CONTRACT_MIN_OWNERS owners (file + outer describe). */
export function findParam(records) {
  const out = [];
  for (const [shape, members] of groupBy(records, (r) => r.shape)) {
    if (members.length < 2 || new Set(members.map(owner)).size >= CONTRACT_MIN_OWNERS) continue;
    const files = [...new Set(members.map((r) => r.file))].sort().join(', ');
    out.push(candidate('PARAM', members, `shape ${shape} in ${files}`));
  }
  return sortCandidates(out);
}

function sharedImport(members) {
  const [first, ...rest] = members.map((r) => new Set(r.imports));
  return [...first].some((imp) => rest.every((set) => set.has(imp)));
}

function contractGroups(records) {
  return [
    ...[...groupBy(records, (r) => r.shape)].map(([k, m]) => [`shape ${k}`, m, false]),
    ...[...groupBy(records, (r) => r.title)].map(([k, m]) => [`title "${k}"`, m, true]),
  ];
}

/** One shape, or one title sharing a repo import, across >= CONTRACT_MIN_OWNERS owners. */
export function findContract(records) {
  const out = [];
  const claimed = new Set();
  for (const [label, members, needsImport] of contractGroups(records)) {
    const owners = new Set(members.map(owner)).size;
    if (owners < CONTRACT_MIN_OWNERS || (needsImport && !sharedImport(members))) continue;
    const ids = members.map(recordId);
    if (ids.every((id) => claimed.has(id))) continue;
    ids.forEach((id) => claimed.add(id));
    out.push(candidate('CONTRACT', members, `${label} across ${owners} files/describes`));
  }
  return sortCandidates(out);
}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node --test frontend/scripts/test-audit-lib.test.mjs`
Expected: PASS, `# fail 0`.

Then a smoke run over the real tree, to see the lib parses every spec file without throwing (no output file; the CLI comes in V268-42):

```bash
node --input-type=module -e "import { globSync, readFileSync } from 'node:fs'; import { specRecords } from './frontend/scripts/test-audit-lib.mjs'; const files = globSync('frontend/src/**/*.spec.ts'); let n = 0; for (const f of files) n += specRecords(f, readFileSync(f, 'utf8')).length; console.log(files.length, 'spec files,', n, 'tests');"
```

Expected: about 355 spec files and a test count in the thousands, no exception. (`fs.globSync` needs Node 22+; on an older Node, skip this smoke run — V268-42's CLI walks the tree itself.)

- [ ] **Step 5: Commit**

```bash
git add frontend/scripts/test-audit-lib.mjs frontend/scripts/test-audit-lib.test.mjs
git commit -m "test(audit): v268 frontend audit lib: spec records, shape hash, PARAM, CONTRACT, keep-file parser (V268-41)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-42: Frontend RETIRED-DEAD, keep matching and the report renderer

**Model:** sonnet — extends the V268-41 lib with export resolution, keep matching and a pure report renderer; every contract is fixed in the ledger.

**Files:**
- Modify: `frontend/scripts/test-audit-lib.mjs` (append)
- Modify: `frontend/scripts/test-audit-lib.test.mjs` (append)

**Interfaces:**
- Consumes: from V268-41 `specRecords`, `findParam`, `findContract`, `parseKeepToml`, `recordId`, `removableCount`, `sortCandidates`, `parseSource`, `lineOf`, `MERGE_BUCKETS`; `tests/.audit-keep.toml` (V268-1).
- Produces: `exportedNames(file: string, io?) -> Set<string> | null` (`io = {read(path), exists(path)}`, repo-relative paths, default the disk relative to the cwd; `null` when an `export *` cannot be followed); `findDead(records, imports, resolveExports) -> Candidate[]` where `imports = {[specFile]: Array<{specifier, resolved, names, checkNames, line}>}` (`resolved` = repo path, or `null` for a missing relative module; package imports absent) and `resolveExports(path) -> Set<string> | null` (`null` = names not checkable); `keyMatches(id, key)`, `exclusionReason(id, keep)`, `applyKeep(candidates, keep)`, `fileImports(file, source)`, `resolveImport(fromFile, specifier, exists)`, `areaOf(file)`, `renderReport(analysis)`. `renderReport` takes `{specFiles, tests, candidates}`, the shape V268-42b writes to `.test-audit/frontend-analysis.json`. The CLI itself is V268-42b (split from this task at the 20 KB cap).

- [ ] **Step 1: Write the failing tests**

Append to `frontend/scripts/test-audit-lib.test.mjs` (merge the new names into the existing lib import at the top):

```js
import {
  applyKeep, areaOf, exportedNames, fileImports, findDead, keyMatches, renderReport, resolveImport,
} from './test-audit-lib.mjs';

const memIo = (files) => ({ read: (p) => files[p], exists: (p) => p in files });

describe('keep list matching', () => {
  const id = `${UI}/p.spec.ts::Top > case`;
  test('an id, a describe prefix and a path prefix match; a longer describe name does not', () => {
    assert.ok(keyMatches(id, id));
    assert.ok(keyMatches(id, `${UI}/p.spec.ts::Top`));
    assert.ok(keyMatches(id, `${UI}/`));
    assert.ok(!keyMatches(`${UI}/p.spec.ts::Topper > x`, `${UI}/p.spec.ts::Top`));
  });
  test('applyKeep drops kept ids, re-counts, and drops a candidate below its floor', () => {
    const keep = { protected: {}, keep: { [`${UI}/a.spec.ts::D > x`]: 'reviewed' }, renamed: {} };
    const cands = [
      { bucket: 'PARAM', file: `${UI}/a.spec.ts`, ids: [`${UI}/a.spec.ts::D > x`, `${UI}/a.spec.ts::D > y`], removable: 1, detail: '' },
      { bucket: 'CONTRACT', file: `${UI}/a.spec.ts`, ids: ['a::x', 'b::x', 'c::x', `${UI}/a.spec.ts::D > x`], removable: 3, detail: '' },
    ];
    const out = applyKeep(cands, keep);
    assert.deepEqual(out.map((c) => [c.bucket, c.ids.length, c.removable]), [['CONTRACT', 3, 2]]);
  });
});

describe('imports and exports', () => {
  test('fileImports lists named, default, namespace and side-effect imports', () => {
    const src = "import D, { a, b as c } from './m';\nimport * as ns from './n';\nimport './side';\nimport { x } from '@angular/core';";
    assert.deepEqual(fileImports(`${UI}/t.spec.ts`, src).map((e) => [e.specifier, e.names, e.checkNames, e.line]), [
      ['./m', ['default', 'a', 'b'], true, 1], ['./n', [], false, 2], ['./side', [], false, 3], ['@angular/core', ['x'], true, 4],
    ]);
  });
  test('resolveImport tries .ts, then index.ts, then the exact file; packages are not repo imports', () => {
    const io = memIo({ [`${UI}/m.ts`]: '', [`${UI}/dir/index.ts`]: '', [`${UI}/data.json`]: '' });
    assert.equal(resolveImport(`${UI}/t.spec.ts`, './m', io.exists), `${UI}/m.ts`);
    assert.equal(resolveImport(`${UI}/t.spec.ts`, './dir', io.exists), `${UI}/dir/index.ts`);
    assert.equal(resolveImport(`${UI}/t.spec.ts`, './data.json', io.exists), `${UI}/data.json`);
    assert.equal(resolveImport(`${UI}/t.spec.ts`, '../gone', io.exists), null);
    assert.equal(resolveImport(`${UI}/t.spec.ts`, '@angular/core', io.exists), undefined);
  });
  test('exportedNames follows declarations, export lists, default and re-exports', () => {
    const io = memIo({
      'src/a.ts': [
        'export const { x, y: [z] } = obj;', 'export function f() {}', 'export class C {}',
        'export interface I {}', 'export type T = number;', 'export enum E { A }',
        'export default 1;', 'const hidden = 2;',
      ].join('\n'),
      'src/b.ts': "export { f as g } from './a';\nexport * from './a';\nexport * as ns from './a';",
    });
    assert.deepEqual([...exportedNames('src/a.ts', io)].sort(), ['C', 'E', 'I', 'T', 'default', 'f', 'x', 'z']);
    assert.deepEqual([...exportedNames('src/b.ts', io)].sort(), ['C', 'E', 'I', 'T', 'f', 'g', 'ns', 'x', 'z']);
  });
  test('a re-export cycle ends, and a re-export that cannot be followed gives null', () => {
    const io = memIo({
      'src/c.ts': "export * from './d';", 'src/d.ts': "export * from './c';\nexport const q = 1;",
      'src/e.ts': "export * from './gone';",
    });
    assert.deepEqual([...exportedNames('src/c.ts', io)], ['q']);
    assert.equal(exportedNames('src/e.ts', io), null);
  });
});

describe('findDead', () => {
  const recs = [rec('one.spec.ts', 'a', 'h1'), rec('one.spec.ts', 'b', 'h2'), rec('two.spec.ts', 'c', 'h3'),
    rec('ok.spec.ts', 'd', 'h4')];
  const imports = {
    [`${UI}/one.spec.ts`]: [{ specifier: './gone', resolved: null, names: ['G'], checkNames: true, line: 1 }],
    [`${UI}/two.spec.ts`]: [
      { specifier: './a', resolved: `${UI}/a.ts`, names: ['x', 'missing'], checkNames: true, line: 1 },
      { specifier: './a', resolved: `${UI}/a.ts`, names: [], checkNames: false, line: 2 },
      { specifier: './data.json', resolved: `${UI}/data.json`, names: ['default'], checkNames: true, line: 3 },
    ],
    [`${UI}/ok.spec.ts`]: [{ specifier: './a', resolved: `${UI}/a.ts`, names: ['x'], checkNames: true, line: 1 }],
  };
  const resolveExports = (p) => (p.endsWith('.ts') ? new Set(['x']) : null);

  test('a missing module or a missing export makes every test of the file one candidate', () => {
    const found = findDead(recs, imports, resolveExports);
    assert.deepEqual(found.map((c) => [c.file, c.ids.length, c.removable, c.detail]), [
      [`${UI}/one.spec.ts`, 2, 2, 'missing ./gone (module gone)'],
      [`${UI}/two.spec.ts`, 1, 1, 'missing ./a#missing'],
    ]);
    assert.ok(found.every((c) => c.bucket === 'RETIRED-DEAD'));
  });
});

describe('report', () => {
  test('areaOf is the folder under src/app, else root', () => {
    assert.equal(areaOf(`${UI}/x/y.spec.ts`), 'ui');
    assert.equal(areaOf('frontend/src/app/workspaces/t.spec.ts'), 'workspaces');
    assert.equal(areaOf('frontend/src/app/app.routes.spec.ts'), 'root');
  });
  test('renderReport ranks areas by removable and lists every id', () => {
    const md = renderReport({ specFiles: 2, tests: 5, candidates: [
      { bucket: 'PARAM', file: `${UI}/a.spec.ts`, ids: ['i1', 'i2'], removable: 1, detail: 'shape h | x' },
      { bucket: 'RETIRED-DEAD', file: 'frontend/src/app/shell/s.spec.ts', ids: ['j1', 'j2', 'j3'], removable: 3, detail: 'missing ./m' },
    ] });
    assert.ok(md.indexOf('## shell (3 removable)') < md.indexOf('## ui (1 removable)'));
    assert.match(md, /\| 1 \| PARAM \| 1 \| 2 \| shape h \\\| x \|/);
    assert.match(md, /- `i2`/);
    assert.match(renderReport({ specFiles: 0, tests: 0, candidates: [] }), /No candidates\./);
  });
});

```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node --test frontend/scripts/test-audit-lib.test.mjs`
Expected: FAIL — `does not provide an export named 'applyKeep'` (the whole file fails to load).

- [ ] **Step 3: Append the lib functions**

Append to `frontend/scripts/test-audit-lib.mjs` (add `import { readFileSync, statSync } from 'node:fs';` to its imports):

```js
// ---- keep list matching (mirror of scripts/dev/testaudit/protect.py::key_matches) ----

export function keyMatches(id, key) {
  if (id === key) return true;
  if (key.includes('::')) return id.startsWith(`${key} > `) || id.startsWith(`${key}::`);
  return id.startsWith(key);
}

export function exclusionReason(id, keep) {
  for (const table of ['protected', 'keep']) {
    for (const [key, reason] of Object.entries(keep[table])) if (keyMatches(id, key)) return `${table}: ${reason}`;
  }
  return null;
}

/** Drop protected and [keep] ids; a candidate below its floor (2 merge, 1 otherwise) is dropped. */
export function applyKeep(candidates, keep) {
  const out = [];
  for (const cand of candidates) {
    const ids = cand.ids.filter((id) => exclusionReason(id, keep) === null);
    const floor = MERGE_BUCKETS.includes(cand.bucket) ? 2 : 1;
    if (ids.length >= floor) out.push({ ...cand, ids, removable: removableCount(cand.bucket, ids.length) });
  }
  return sortCandidates(out);
}

// ---- imports and exports (RETIRED-DEAD) ----

const isFile = (p) => statSync(p, { throwIfNoEntry: false })?.isFile() ?? false;
const DISK = Object.freeze({ read: (p) => readFileSync(p, 'utf8'), exists: isFile });

function importEntry(sf, decl) {
  const clause = decl.importClause;
  const bindings = clause?.namedBindings;
  const names = clause?.name ? ['default'] : [];
  let checkNames = Boolean(clause);
  if (bindings && ts.isNamespaceImport(bindings)) checkNames = false;
  else if (bindings) for (const el of bindings.elements) names.push((el.propertyName ?? el.name).text);
  return { specifier: decl.moduleSpecifier.text, names, checkNames, line: lineOf(sf, decl) };
}

export function fileImports(file, source) {
  const sf = parseSource(file, source);
  return sf.statements.filter(ts.isImportDeclaration).map((decl) => importEntry(sf, decl));
}

/** Repo path of a relative import (`.ts`, `/index.ts`, exact file); null if gone; undefined for a package. */
export function resolveImport(fromFile, specifier, exists) {
  if (!specifier.startsWith('.')) return undefined;
  const base = posix.normalize(posix.join(posix.dirname(fromFile), specifier));
  return [`${base}.ts`, `${base}/index.ts`, base].find((p) => exists(p)) ?? null;
}

function declarationNames(stmt) {
  const mods = ts.canHaveModifiers(stmt) ? (ts.getModifiers(stmt) ?? []) : [];
  if (!mods.some((m) => m.kind === ts.SyntaxKind.ExportKeyword)) return [];
  if (mods.some((m) => m.kind === ts.SyntaxKind.DefaultKeyword)) return ['default'];
  if (ts.isVariableStatement(stmt)) {
    const out = [];
    for (const decl of stmt.declarationList.declarations) bindingNames(decl.name, out);
    return out;
  }
  return stmt.name && ts.isIdentifier(stmt.name) ? [stmt.name.text] : [];
}

function reExportNames(stmt, file, io, seen) {
  const clause = stmt.exportClause;
  if (clause && ts.isNamedExports(clause)) return clause.elements.map((el) => el.name.text);
  if (clause) return [clause.name.text];
  const target = resolveImport(file, stmt.moduleSpecifier.text, io.exists);
  if (!target?.endsWith('.ts')) return null;
  const inner = exportedNames(target, io, seen);
  return inner === null ? null : [...inner].filter((n) => n !== 'default');
}

function statementExports(stmt, file, io, seen) {
  if (ts.isExportAssignment(stmt)) return ['default'];
  if (ts.isExportDeclaration(stmt)) return reExportNames(stmt, file, io, seen);
  return declarationNames(stmt);
}

export function exportedNames(file, io = DISK, seen = new Set()) {
  if (seen.has(file)) return new Set();
  seen.add(file);
  const names = new Set();
  for (const stmt of parseSource(file, io.read(file)).statements) {
    const got = statementExports(stmt, file, io, seen);
    if (got === null) return null;
    got.forEach((n) => names.add(n));
  }
  return names;
}

function missingFor(entry, resolveExports) {
  if (entry.resolved === null) return [`${entry.specifier} (module gone)`];
  if (!entry.checkNames) return [];
  const exports = resolveExports(entry.resolved);
  if (exports === null) return [];
  return entry.names.filter((n) => !exports.has(n)).map((n) => `${entry.specifier}#${n}`);
}

/** RETIRED-DEAD: a spec whose relative import names a module or export that no longer exists. */
export function findDead(records, imports, resolveExports) {
  const byFile = new Map();
  for (const r of records) byFile.set(r.file, [...(byFile.get(r.file) ?? []), recordId(r)]);
  const out = [];
  for (const [file, entries] of Object.entries(imports)) {
    const missing = entries.flatMap((e) => missingFor(e, resolveExports));
    const ids = (byFile.get(file) ?? []).sort();
    if (missing.length && ids.length) {
      out.push({ bucket: 'RETIRED-DEAD', file, ids, removable: ids.length, detail: `missing ${missing.join(', ')}` });
    }
  }
  return sortCandidates(out);
}

// ---- report ----

export function areaOf(file) {
  const m = /^frontend\/src\/app\/([^/]+)\/.+/.exec(file);
  return m ? m[1] : 'root';
}

function areaTotals(candidates) {
  const totals = new Map();
  for (const c of candidates) totals.set(areaOf(c.file), (totals.get(areaOf(c.file)) ?? 0) + c.removable);
  return [...totals].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1));
}

function areaSection(area, removable, cands) {
  const lines = [`## ${area} (${removable} removable)`, '', '| # | Bucket | Removable | Tests | Detail |', '|---|---|---|---|---|'];
  cands.forEach((c, i) => lines.push(`| ${i + 1} | ${c.bucket} | ${c.removable} | ${c.ids.length} | ${c.detail.replaceAll('|', '\\|')} |`));
  cands.forEach((c, i) => lines.push('', `**#${i + 1}** \`${c.file}\``, ...c.ids.map((id) => `- \`${id}\``)));
  return [...lines, ''];
}

export function renderReport(analysis) {
  const head = ['# v268 frontend test audit', '',
    `${analysis.specFiles} spec files, ${analysis.tests} tests. Buckets: PARAM, CONTRACT, RETIRED-DEAD`
    + ' (DUP/SUBSUMED are backend-only). Protected and [keep] ids in tests/.audit-keep.toml are excluded.', ''];
  if (!analysis.candidates.length) return [...head, 'No candidates.', ''].join('\n');
  const body = areaTotals(analysis.candidates).flatMap(([area, removable]) =>
    areaSection(area, removable, analysis.candidates.filter((c) => areaOf(c.file) === area)));
  return [...head, ...body].join('\n');
}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node --test frontend/scripts/test-audit-lib.test.mjs`
Expected: PASS, `# fail 0` (V268-41's tests included).

- [ ] **Step 5: Commit**

```bash
git add frontend/scripts/test-audit-lib.mjs frontend/scripts/test-audit-lib.test.mjs
git commit -m "test(audit): v268 frontend RETIRED-DEAD, keep matching, report renderer (V268-42)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-42b: The frontend `test-audit.mjs` CLI

**Model:** sonnet — a thin CLI over the finished lib; inputs, outputs and exit codes are fixed in the ledger.

**Files:**
- Create: `frontend/scripts/test-audit.mjs`
- Modify: `frontend/scripts/test-audit-lib.test.mjs` (append)

**Interfaces:**
- Consumes: from V268-41 `specRecords`, `findParam`, `findContract`, `parseKeepToml`; from V268-42 `applyKeep`, `exportedNames(file, io)`, `fileImports`, `findDead`, `renderReport`, `resolveImport`; `tests/.audit-keep.toml` (V268-1).
- Produces: CLI `node frontend/scripts/test-audit.mjs [--repo <dir>]` writes `<repo>/.test-audit/frontend-analysis.json` (`{specFiles, tests, candidates}`, candidates after `applyKeep`) and `<repo>/.test-audit/frontend-report.md`; exit 0, or 2 on a usage error or a keep file that does not parse. Part 9 batches read the report.

- [ ] **Step 1: Write the failing tests**

Append to `frontend/scripts/test-audit-lib.test.mjs`, and add these imports at the top of the file (`readFileSync` is already imported by V268-41; two `node:fs` import lines are fine, or merge them):

```js
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
```

```js
describe('test-audit.mjs CLI', () => {
  const CLI = join(dirname(fileURLToPath(import.meta.url)), 'test-audit.mjs');
  function tree(keepLines) {
    const repo = mkdtempSync(join(tmpdir(), 'v268-audit-'));
    const ui = join(repo, 'frontend', 'src', 'app', 'ui');
    mkdirSync(ui, { recursive: true });
    mkdirSync(join(repo, 'tests'));
    writeFileSync(join(repo, 'tests', '.audit-keep.toml'), ['[protected]', '[keep]', ...keepLines, '[renamed]'].join('\n'));
    writeFileSync(join(ui, 'a.ts'), 'export const x = 1;\n');
    writeFileSync(join(ui, 'a.spec.ts'), [
      "import { x, y } from './a';",
      "describe('A', () => {",
      "  it('one', () => { expect(x + 1).toBe(2); });",
      "  it('two', () => { expect(x + 2).toBe(3); });",
      '});',
    ].join('\n'));
    return repo;
  }
  const run = (repo) => spawnSync(process.execPath, [CLI, '--repo', repo], { encoding: 'utf8' });

  test('writes the analysis and the report under <repo>/.test-audit', () => {
    const repo = tree([]);
    try {
      const res = run(repo);
      assert.equal(res.status, 0, res.stderr);
      assert.match(res.stdout, /1 spec files, 2 tests, 2 candidates/);
      const analysis = JSON.parse(readFileSync(join(repo, '.test-audit', 'frontend-analysis.json'), 'utf8'));
      assert.deepEqual(analysis.candidates.map((c) => c.bucket).sort(), ['PARAM', 'RETIRED-DEAD']);
      assert.ok(existsSync(join(repo, '.test-audit', 'frontend-report.md')));
    } finally {
      rmSync(repo, { recursive: true, force: true });
    }
  });
  test('a [keep] entry removes the PARAM candidate it leaves below the floor', () => {
    const repo = tree(['"frontend/src/app/ui/a.spec.ts::A > two" = "reviewed: distinct case"']);
    try {
      assert.equal(run(repo).status, 0);
      const analysis = JSON.parse(readFileSync(join(repo, '.test-audit', 'frontend-analysis.json'), 'utf8'));
      assert.deepEqual(analysis.candidates.map((c) => c.bucket), ['RETIRED-DEAD']);
    } finally {
      rmSync(repo, { recursive: true, force: true });
    }
  });
  test('an unknown flag is a usage error', () => {
    assert.equal(spawnSync(process.execPath, [CLI, '--nope'], { encoding: 'utf8' }).status, 2);
  });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node --test frontend/scripts/test-audit-lib.test.mjs`
Expected: FAIL — the three CLI tests fail (`Cannot find module '.../test-audit.mjs'`, status 1, not 0 or 2); every lib test still passes.

- [ ] **Step 3: Write the CLI**

Create `frontend/scripts/test-audit.mjs`:

```js
#!/usr/bin/env node
/**
 * v268 frontend test audit (spec docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md §1):
 *
 *   node frontend/scripts/test-audit.mjs [--repo <dir>]
 *
 * Reads every frontend/src/**\/*.spec.ts under <repo> (default: this script's repo), buckets
 * PARAM, CONTRACT and RETIRED-DEAD, drops protected and [keep] ids (tests/.audit-keep.toml)
 * and writes <repo>/.test-audit/frontend-analysis.json and frontend-report.md. Read-only on
 * every test; exit 2 on a usage error or a keep file that does not parse.
 */
import { mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  applyKeep, exportedNames, fileImports, findContract, findDead, findParam, parseKeepToml, renderReport,
  resolveImport, specRecords,
} from './test-audit-lib.mjs';

function parseArgs(argv) {
  if (argv.length === 0) return resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
  if (argv.length === 2 && argv[0] === '--repo') return resolve(argv[1]);
  throw new Error('usage: node frontend/scripts/test-audit.mjs [--repo <dir>]');
}

function specFiles(repo) {
  const root = join(repo, 'frontend', 'src');
  return readdirSync(root, { recursive: true })
    .map((p) => `frontend/src/${p.split(sep).join('/')}`)
    .filter((p) => p.endsWith('.spec.ts') && !p.includes('/node_modules/'))
    .sort();
}

function audit(repo, keep) {
  const io = {
    read: (p) => readFileSync(join(repo, p), 'utf8'),
    exists: (p) => statSync(join(repo, p), { throwIfNoEntry: false })?.isFile() ?? false,
  };
  const files = specFiles(repo);
  const records = [];
  const imports = {};
  for (const file of files) {
    const source = io.read(file);
    records.push(...specRecords(file, source));
    imports[file] = fileImports(file, source)
      .map((e) => ({ ...e, resolved: resolveImport(file, e.specifier, io.exists) }))
      .filter((e) => e.resolved !== undefined);
  }
  const cache = new Map();
  const resolveExports = (p) => {
    if (!cache.has(p)) cache.set(p, p.endsWith('.ts') ? exportedNames(p, io) : null);
    return cache.get(p);
  };
  const found = [...findDead(records, imports, resolveExports), ...findParam(records), ...findContract(records)];
  return { specFiles: files.length, tests: records.length, candidates: applyKeep(found, keep) };
}

let repo;
let keep;
try {
  repo = parseArgs(process.argv.slice(2));
  keep = parseKeepToml(readFileSync(join(repo, 'tests', '.audit-keep.toml'), 'utf8'));
} catch (err) {
  console.error(err.message);
  process.exit(2);
}
const analysis = audit(repo, keep);
const out = join(repo, '.test-audit');
mkdirSync(out, { recursive: true });
writeFileSync(join(out, 'frontend-analysis.json'), `${JSON.stringify(analysis, null, 2)}\n`);
writeFileSync(join(out, 'frontend-report.md'), renderReport(analysis));
const removable = analysis.candidates.reduce((n, c) => n + c.removable, 0);
console.log(`frontend audit: ${analysis.specFiles} spec files, ${analysis.tests} tests, `
  + `${analysis.candidates.length} candidates (${removable} removable) -> .test-audit/frontend-report.md`);
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node --test frontend/scripts/test-audit-lib.test.mjs`
Expected: PASS, `# fail 0`.

Then the real run from the worktree root: `node frontend/scripts/test-audit.mjs`
Expected: exit 0, one summary line naming about 355 spec files; `.test-audit/frontend-report.md` exists (`.test-audit/` is gitignored since V268-1, so `git status --short` shows no new file there). Read the first 40 lines of the report and confirm every id starts with `frontend/src/`. Part 9 consumes this report.

- [ ] **Step 5: Commit**

```bash
git add frontend/scripts/test-audit.mjs frontend/scripts/test-audit-lib.test.mjs
git commit -m "test(audit): v268 frontend test-audit.mjs CLI: analysis JSON + ranked report per area (V268-42b)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V268-43: Frontend gate: `@vitest/coverage-v8`, coverage snapshot and compare

**Model:** sonnet — one dev dependency plus a small lib/CLI pair around `ng test --coverage`; the snapshot shape, flags and exit codes are fixed above.

**Files:**
- Modify: `frontend/package.json` (`devDependencies`), `frontend/package-lock.json` (through npm)
- Create: `frontend/scripts/test-audit-gate-lib.mjs`
- Create: `frontend/scripts/test-audit-gate.mjs`
- Create: `frontend/scripts/test-audit-gate-lib.test.mjs` (test; `node --test`, run by hand)

**Interfaces:**
- Consumes: the `ng test` target (`@angular/build:unit-test`, project `frontend`, coverage folder `frontend/coverage/frontend/`); `.test-audit/` is gitignored (V268-1).
- Produces: `lostLines(before: object, after: object, files: string[]) -> Record<string, number[]>` (istanbul `coverage-final.json` file entries keyed by repo-relative path; covered statements' start lines); `evaluate(before, after, files) -> {ok, lost, messages}` over snapshots `{coverage, tests: {passed, failed, skipped}}`; CLI `node frontend/scripts/test-audit-gate.mjs snapshot --out <file>` and `compare --before <file> --files <src...> [--promote]` (prints `GATE PASS` / `GATE FAIL`; exit 0 pass, 1 fail or red run, 2 usage error or no Angular CLI). Part 9 runs every batch through it.

- [ ] **Step 1: Add the coverage provider**

The provider must match the installed Vitest exactly (Vitest warns and may refuse a mismatched provider):

```bash
node -p "require('./frontend/node_modules/vitest/package.json').version"
npm --prefix frontend install --save-dev @vitest/coverage-v8@<the version printed above>
```

Expected: `frontend/package.json` gains `"@vitest/coverage-v8": "^<version>"` in `devDependencies` (major 4, the same as `vitest`), and `frontend/package-lock.json` changes. Nothing else in `package.json` changes (`git diff frontend/package.json` shows one added line).

- [ ] **Step 2: Write the failing tests**

Create `frontend/scripts/test-audit-gate-lib.test.mjs`:

```js
// node --test frontend/scripts/test-audit-gate-lib.test.mjs
// v268 frontend gate, the pure half (spec docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
// §1 "Frontend mirror", §3 safety gate). The ng test half (test-audit-gate.mjs) is proven by a real run (Step 5).
import { strict as assert } from 'node:assert';
import { spawnSync } from 'node:child_process';
import { dirname, join } from 'node:path';
import { describe, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import {
  START_RETRIES, coveredLines, evaluate, isStartTimeout, lostLines, ngCoverageInvocation, normalizeCoverage,
  parseGateArgs, sourceFor, testCounts,
} from './test-audit-gate-lib.mjs';

const SRC = 'frontend/src/app/ui/pager.ts';

/** One istanbul file entry: statement k starts on lines[k] and ran hits[k] times. */
function fileCov(lines, hits) {
  const statementMap = {};
  const s = {};
  lines.forEach((line, k) => {
    statementMap[k] = { start: { line, column: 0 }, end: { line, column: 9 } };
    s[k] = hits[k];
  });
  return { path: SRC, statementMap, s, fnMap: {}, f: {}, branchMap: {}, b: {} };
}
function snap(cov, tests = { passed: 5, failed: 0, skipped: 1 }) {
  return { coverage: cov, tests };
}

describe('coverage', () => {
  test('normalizeCoverage keys entries by repo-relative POSIX path', () => {
    const repo = join('/', 'wt');
    const norm = normalizeCoverage({ [join(repo, 'frontend', 'src', 'app', 'ui', 'pager.ts')]: fileCov([1], [1]) }, repo);
    assert.deepEqual(Object.keys(norm), [SRC]);
  });
  test('coveredLines keeps the start lines of statements that ran', () => {
    assert.deepEqual([...coveredLines(fileCov([3, 4, 4, 9], [1, 0, 2, 0]))].sort((a, b) => a - b), [3, 4]);
  });
  test('lostLines reports lines covered before and not after, only for the listed files', () => {
    const before = { [SRC]: fileCov([3, 4, 9], [1, 1, 1]), 'frontend/src/app/other.ts': fileCov([1], [1]) };
    const after = { [SRC]: fileCov([3, 4, 9], [1, 0, 1]), 'frontend/src/app/other.ts': fileCov([1], [0]) };
    assert.deepEqual(lostLines(before, after, [SRC]), { [SRC]: [4] });
    assert.deepEqual(lostLines(before, before, [SRC]), {});
  });
  test('a file missing from the after-run loses every line it had', () => {
    assert.deepEqual(lostLines({ [SRC]: fileCov([2, 7], [1, 1]) }, {}, [SRC]), { [SRC]: [2, 7] });
  });
});

describe('evaluate', () => {
  const cov = { [SRC]: fileCov([3, 4], [1, 1]) };
  test('the same coverage and counts pass', () => {
    assert.deepEqual(evaluate(snap(cov), snap(cov), [SRC]), { ok: true, lost: {}, messages: [] });
  });
  test('a lost line, a skip rise, a red after-run and an unknown file each fail', () => {
    const lost = evaluate(snap(cov), snap({ [SRC]: fileCov([3, 4], [1, 0]) }), [SRC]);
    assert.equal(lost.ok, false);
    assert.deepEqual(lost.messages, [`lost ${SRC}: lines 4`]);
    const skips = evaluate(snap(cov), snap(cov, { passed: 4, failed: 0, skipped: 2 }), [SRC]);
    assert.deepEqual(skips.messages, ['skipped rose 1 -> 2']);
    const red = evaluate(snap(cov), snap(cov, { passed: 4, failed: 1, skipped: 1 }), [SRC]);
    assert.deepEqual(red.messages, ['after-run has 1 failed test(s)']);
    const typo = evaluate(snap(cov), snap(cov), ['frontend/src/app/ui/nope.ts']);
    assert.deepEqual(typo.messages, ['frontend/src/app/ui/nope.ts has no coverage in the before-run (typo, or no test loads it)']);
  });
  test('fewer skips pass (a retired skip-guarded test lowers the count)', () => {
    assert.equal(evaluate(snap(cov), snap(cov, { passed: 5, failed: 0, skipped: 0 }), [SRC]).ok, true);
  });
});

describe('run helpers', () => {
  test('sourceFor maps a spec to its source sibling and keeps a source path', () => {
    assert.equal(sourceFor('frontend/src/app/ui/pager.spec.ts'), SRC);
    assert.equal(sourceFor('frontend\\src\\app\\ui\\pager.ts'), SRC);
  });
  test('testCounts reads the Vitest JSON reporter; todo counts as skipped', () => {
    assert.deepEqual(testCounts({ numPassedTests: 7, numFailedTests: 1, numPendingTests: 2, numTodoTests: 1 }),
      { passed: 7, failed: 1, skipped: 3 });
  });
  test('the 60 s start timeout is recognised and retried at most twice', () => {
    assert.ok(isStartTimeout('[vitest-pool-runner]: Timeout waiting for worker to respond'));
    assert.ok(!isStartTimeout('1 failed'));
    assert.equal(START_RETRIES, 2);
  });
  test('ngCoverageInvocation runs ng test once with json coverage and the JSON reporter first', () => {
    const inv = ngCoverageInvocation(join('/', 'wt', 'frontend'), 'node', '/out/r.json');
    assert.equal(inv.cwd, join('/', 'wt', 'frontend'));
    assert.deepEqual(inv.args.slice(1), ['test', '--watch=false', '--coverage', '--coverage-reporters=json',
      '--reporters=json', '--reporters=default', '--output-file=/out/r.json']);
    assert.match(inv.args[0], /@angular[\\/]cli[\\/]bin[\\/]ng\.js$/);
  });
});

describe('parseGateArgs', () => {
  test('snapshot needs --out', () => {
    assert.deepEqual(parseGateArgs(['snapshot', '--out', 'b.json']), { command: 'snapshot', out: 'b.json' });
    assert.throws(() => parseGateArgs(['snapshot']), /--out/);
  });
  test('compare takes --before, a --files list (specs mapped to sources) and --promote', () => {
    assert.deepEqual(parseGateArgs(['compare', '--before', 'b.json', '--files', 'frontend/src/app/ui/pager.spec.ts',
      'frontend/src/app/x.ts', '--promote']),
    { command: 'compare', before: 'b.json', files: [SRC, 'frontend/src/app/x.ts'], promote: true });
    assert.throws(() => parseGateArgs(['compare', '--before', 'b.json']), /--files/);
  });
  test('an unknown command or flag is a usage error', () => {
    assert.throws(() => parseGateArgs([]), /usage/);
    assert.throws(() => parseGateArgs(['snapshot', '--out', 'b', '--nope']), /unknown flag --nope/);
  });
  test('the CLI exits 2 on a usage error without starting ng test', () => {
    const cli = join(dirname(fileURLToPath(import.meta.url)), 'test-audit-gate.mjs');
    assert.equal(spawnSync(process.execPath, [cli, 'compare'], { encoding: 'utf8' }).status, 2);
  });
});
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `node --test frontend/scripts/test-audit-gate-lib.test.mjs`
Expected: FAIL — `Cannot find module '.../frontend/scripts/test-audit-gate-lib.mjs'`.

- [ ] **Step 4: Write the lib and the CLI**

Create `frontend/scripts/test-audit-gate-lib.mjs`:

```js
/**
 * v268 frontend safety gate, the pure half (spec docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
 * §1 "Frontend mirror", §3). Vitest v8 coverage is per run, so the gate is a whole-run diff: every
 * statement line of the touched source files covered before the batch must still be covered after
 * it, the skipped count must not rise, and the after-run must be green.
 */
import { join, relative, sep } from 'node:path';

export const START_TIMEOUT_TEXT = 'Timeout waiting for worker';
export const START_RETRIES = 2;
export const USAGE = 'usage: node frontend/scripts/test-audit-gate.mjs snapshot --out <file>'
  + ' | compare --before <file> --files <src...> [--promote]';

export function normalizeCoverage(cov, repo) {
  const out = {};
  for (const [key, entry] of Object.entries(cov)) out[relative(repo, key).split(sep).join('/')] = entry;
  return out;
}

export function coveredLines(fileCov) {
  const lines = new Set();
  for (const [id, hits] of Object.entries(fileCov.s)) if (hits > 0) lines.add(fileCov.statementMap[id].start.line);
  return lines;
}

export function lostLines(before, after, files) {
  const out = {};
  for (const file of files) {
    if (!before[file]) continue;
    const still = after[file] ? coveredLines(after[file]) : new Set();
    const lost = [...coveredLines(before[file])].filter((line) => !still.has(line)).sort((a, b) => a - b);
    if (lost.length) out[file] = lost;
  }
  return out;
}

export function evaluate(before, after, files) {
  const lost = lostLines(before.coverage, after.coverage, files);
  const messages = files.filter((f) => !before.coverage[f])
    .map((f) => `${f} has no coverage in the before-run (typo, or no test loads it)`);
  for (const [file, lines] of Object.entries(lost)) messages.push(`lost ${file}: lines ${lines.join(', ')}`);
  if (after.tests.skipped > before.tests.skipped) messages.push(`skipped rose ${before.tests.skipped} -> ${after.tests.skipped}`);
  if (after.tests.failed > 0) messages.push(`after-run has ${after.tests.failed} failed test(s)`);
  return { ok: messages.length === 0, lost, messages };
}

export function sourceFor(path) {
  const posixPath = path.replaceAll('\\', '/');
  return posixPath.endsWith('.spec.ts') ? `${posixPath.slice(0, -'.spec.ts'.length)}.ts` : posixPath;
}

export function testCounts(report) {
  return {
    passed: report.numPassedTests ?? 0,
    failed: report.numFailedTests ?? 0,
    skipped: (report.numPendingTests ?? 0) + (report.numTodoTests ?? 0),
  };
}

export const isStartTimeout = (text) => text.includes(START_TIMEOUT_TEXT);

export function coverageFile(frontend) {
  return join(frontend, 'coverage', 'frontend', 'coverage-final.json');
}

export function ngCoverageInvocation(frontend, execPath, jsonOut) {
  return {
    command: execPath,
    args: [join(frontend, 'node_modules', '@angular', 'cli', 'bin', 'ng.js'), 'test', '--watch=false', '--coverage',
      '--coverage-reporters=json', '--reporters=json', '--reporters=default', `--output-file=${jsonOut}`],
    cwd: frontend,
  };
}

const VALUE_FLAGS = { '--out': 'out', '--before': 'before' };

function readFlags(argv, opts) {
  for (let i = 0; i < argv.length; i += 1) {
    const token = argv[i];
    if (token in VALUE_FLAGS && argv[i + 1] && !argv[i + 1].startsWith('--')) {
      opts[VALUE_FLAGS[token]] = argv[i + 1];
      i += 1;
    } else if (token === '--files') {
      while (argv[i + 1] && !argv[i + 1].startsWith('--')) opts.files.push(sourceFor(argv[(i += 1)]));
    } else if (token === '--promote') {
      opts.promote = true;
    } else {
      throw new Error(`unknown flag ${token}\n${USAGE}`);
    }
  }
}

export function parseGateArgs(argv) {
  const [command, ...rest] = argv;
  if (command !== 'snapshot' && command !== 'compare') throw new Error(USAGE);
  const opts = { files: [], promote: false };
  readFlags(rest, opts);
  if (command === 'snapshot') {
    if (!opts.out) throw new Error(`snapshot needs --out <file>\n${USAGE}`);
    return { command, out: opts.out };
  }
  if (!opts.before || !opts.files.length) throw new Error(`compare needs --before <file> and --files <src...>\n${USAGE}`);
  return { command, before: opts.before, files: opts.files, promote: opts.promote };
}
```

Create `frontend/scripts/test-audit-gate.mjs`:

```js
#!/usr/bin/env node
/**
 * v268 frontend safety gate (one batch = one commit), run from the worktree root:
 *
 *   node frontend/scripts/test-audit-gate.mjs snapshot --out .test-audit/frontend-before.json
 *   node frontend/scripts/test-audit-gate.mjs compare --before .test-audit/frontend-before.json \
 *        --files <touched source or spec files...> [--promote]
 *
 * Each command runs the whole `ng test --coverage` once (a 60 s start timeout is retried twice).
 * compare prints GATE PASS / GATE FAIL; --promote writes the after-run over --before on a pass,
 * so the next batch gates against it. Exit 0 pass, 1 fail or red run, 2 usage error or no Angular CLI.
 */
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  START_RETRIES, coverageFile, evaluate, isStartTimeout, ngCoverageInvocation, normalizeCoverage, parseGateArgs,
  testCounts,
} from './test-audit-gate-lib.mjs';

const FRONTEND = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const REPO = resolve(FRONTEND, '..');
const RESULTS = join(REPO, '.test-audit', 'frontend-vitest.json');

function runOnce() {
  rmSync(coverageFile(FRONTEND), { force: true });
  rmSync(RESULTS, { force: true });
  mkdirSync(dirname(RESULTS), { recursive: true });
  const { command, args, cwd } = ngCoverageInvocation(FRONTEND, process.execPath, RESULTS);
  const res = spawnSync(command, args, { cwd, encoding: 'utf8', maxBuffer: 512 * 1024 * 1024 });
  if (res.error) throw res.error;
  process.stdout.write(res.stdout ?? '');
  process.stderr.write(res.stderr ?? '');
  return res;
}

function takeSnapshot() {
  for (let attempt = 0; ; attempt += 1) {
    const res = runOnce();
    if (res.status !== 0 && isStartTimeout(`${res.stdout}${res.stderr}`) && attempt < START_RETRIES) {
      console.error('ng test start timeout: re-running');
      continue;
    }
    if (!existsSync(coverageFile(FRONTEND)) || !existsSync(RESULTS)) {
      throw new Error(`ng test wrote no coverage or results (exit ${res.status})`);
    }
    return {
      coverage: normalizeCoverage(JSON.parse(readFileSync(coverageFile(FRONTEND), 'utf8')), REPO),
      tests: testCounts(JSON.parse(readFileSync(RESULTS, 'utf8'))),
    };
  }
}

const writeSnap = (path, snap) => writeFileSync(resolve(path), `${JSON.stringify(snap)}\n`);

function snapshot({ out }) {
  const snap = takeSnapshot();
  if (snap.tests.failed > 0) {
    console.error(`GATE FAIL: the before-run has ${snap.tests.failed} failed test(s); fix them first`);
    return 1;
  }
  writeSnap(out, snap);
  console.log(`snapshot: ${Object.keys(snap.coverage).length} files, ${snap.tests.passed} passed, `
    + `${snap.tests.skipped} skipped -> ${out}`);
  return 0;
}

function compare({ before, files, promote }) {
  const prior = JSON.parse(readFileSync(resolve(before), 'utf8'));
  const after = takeSnapshot();
  const verdict = evaluate(prior, after, files);
  verdict.messages.forEach((m) => console.log(m));
  if (!verdict.ok) {
    console.log('GATE FAIL');
    return 1;
  }
  if (promote) writeSnap(before, after);
  console.log(`GATE PASS (${files.length} file(s)${promote ? ', promoted' : ''})`);
  return 0;
}

let opts;
try {
  opts = parseGateArgs(process.argv.slice(2));
} catch (err) {
  console.error(err.message);
  process.exit(2);
}
const ngJs = ngCoverageInvocation(FRONTEND, process.execPath, RESULTS).args[0];
if (!existsSync(ngJs)) {
  console.error(`no Angular CLI at ${ngJs} -- run npm --prefix frontend ci`);
  process.exit(2);
}
try {
  process.exit(opts.command === 'snapshot' ? snapshot(opts) : compare(opts));
} catch (err) {
  console.error(`GATE FAIL: ${err.message}`);
  process.exit(1);
}
```

- [ ] **Step 5: Run the tests, then prove the wiring on the real suite**

Run: `node --test frontend/scripts/test-audit-gate-lib.test.mjs`
Expected: PASS, `# fail 0`.

Then one real snapshot and one real compare from the worktree root (each is a whole `ng test` run, several minutes: run it in the background or with a 10-minute timeout; a `Timeout waiting for worker` start failure is retried by the script and is not a broken suite):

```bash
node frontend/scripts/test-audit-gate.mjs snapshot --out .test-audit/frontend-before.json
node frontend/scripts/test-audit-gate.mjs compare --before .test-audit/frontend-before.json --files frontend/src/app/ui/as-of-mark.spec.ts
```

Expected: the snapshot prints `snapshot: <n> files, <passed> passed, <skipped> skipped`, and `node -e "const s=require('./.test-audit/frontend-before.json'); console.log(Object.keys(s.coverage).every(k => k.startsWith('frontend/src/')))"` prints `true`. The compare (unchanged tree) prints `GATE PASS (1 file(s))` and exits 0: since a file absent from the before-run fails the gate, this pass also proves the coverage keys and `--files` paths agree. If `.test-audit/frontend-vitest.json` was not written (the builder's `outputFile` did not reach the JSON reporter), stop and report it as BLOCKED with the `ng test` output; do not change `angular.json` or `vitest.config.ts` to work around it. `git status --short` shows only the files this task names (`frontend/coverage/` is gitignored by `frontend/.gitignore`).

- [ ] **Step 6: Commit**

```bash
git add frontend/package.json frontend/package-lock.json frontend/scripts/test-audit-gate-lib.mjs frontend/scripts/test-audit-gate.mjs frontend/scripts/test-audit-gate-lib.test.mjs
git commit -m "test(audit): v268 frontend gate: @vitest/coverage-v8, whole-run coverage snapshot and compare (V268-43)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

