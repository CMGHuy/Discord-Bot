// node --test frontend/scripts/test-audit-lib.test.mjs
// v268 frontend test audit, the pure half (spec docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
// §1 "Frontend mirror", §2 merge rules). Also covers RETIRED-DEAD and the CLI.
import { strict as assert } from 'node:assert';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { describe, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import {
  CONTRACT_MIN_OWNERS, applyKeep, areaOf, exportedNames, fileImports, findContract, findDead, findParam, keyMatches,
  parseKeepToml, recordId, renderReport, resolveImport, shapeHash, specRecords,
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
  test('destructuring and shorthand keep the property name', () => {
    for (const code of [
      (p) => `const {${p}} = o;\nexpect(${p}).toBe(1);`,
      (p) => `const ${p} = 1;\nf({${p}});`,
      (p) => `const width = 1;\nconst height = 1;\nconst {${p}: a} = o;\nexpect(a).toBe(1);`,
    ]) {
      assert.notEqual(shapeOf(code('width')), shapeOf(code('height')), code('width'));
    }
  });
  test('a different unary operator changes the shape', () => {
    assert.notEqual(shapeOf('expect(!x).toBe(1);'), shapeOf('expect(-x).toBe(1);'));
    assert.notEqual(shapeOf('i++;'), shapeOf('i--;'));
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
  test('fileImports also lists relative import(), vi.mock and vi.doMock specifiers, existence only', () => {
    const src = [
      "vi.mock('./a', () => ({}));",
      "describe('D', () => {",
      "  it('x', async () => {",
      "    vi.doMock(`./b`);",
      "    await import('../c');",
      '  });',
      '});',
      "vi.mock('@angular/core');",
      "await import('@angular/router');",
      'await import(name);',
      "other.mock('./no');",
      "vi.fn('./no');",
      "type T = typeof import('./type-only');",
    ].join('\n');
    assert.deepEqual(fileImports(`${UI}/t.spec.ts`, src).map((e) => [e.specifier, e.names, e.checkNames, e.line]), [
      ['./a', [], false, 1], ['./b', [], false, 4], ['../c', [], false, 5],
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
  test('a dead import in a spec with no literal test is one candidate under the file path', () => {
    const file = `${UI}/helper.spec.ts`;
    const dead = { [file]: [{ specifier: './gone', resolved: null, names: [], checkNames: false, line: 1 }] };
    const [cand] = findDead([], dead, resolveExports);
    assert.deepEqual([cand.file, cand.ids, cand.removable], [file, [file], 1]);
    const keep = { protected: {}, keep: { [file]: 'reviewed' }, renamed: {} };
    assert.deepEqual(applyKeep([cand], keep), []);
  });
  test('a spec with no test and no dead import is not a candidate', () => {
    assert.deepEqual(findDead([], { [`${UI}/helper.spec.ts`]: [] }, resolveExports), []);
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
  test('a keep file that does not parse is exit 2 and writes nothing', () => {
    const repo = tree(['not a pair']);
    try {
      const res = run(repo);
      assert.equal(res.status, 2);
      assert.match(res.stderr, /line 3/);
      assert.ok(!existsSync(join(repo, '.test-audit')));
    } finally {
      rmSync(repo, { recursive: true, force: true });
    }
  });
  test('a helper-only spec whose mocked module is gone is reported under its path', () => {
    const repo = tree([]);
    try {
      writeFileSync(join(repo, 'frontend', 'src', 'app', 'ui', 'h.spec.ts'), "vi.mock('./gone');\ndescribeThingContract();\n");
      assert.equal(run(repo).status, 0);
      const analysis = JSON.parse(readFileSync(join(repo, '.test-audit', 'frontend-analysis.json'), 'utf8'));
      const dead = analysis.candidates.filter((c) => c.bucket === 'RETIRED-DEAD').map((c) => c.ids);
      assert.ok(dead.some((ids) => ids.join() === 'frontend/src/app/ui/h.spec.ts'));
    } finally {
      rmSync(repo, { recursive: true, force: true });
    }
  });
  test('an unknown flag is a usage error', () => {
    assert.equal(spawnSync(process.execPath, [CLI, '--nope'], { encoding: 'utf8' }).status, 2);
  });
});
