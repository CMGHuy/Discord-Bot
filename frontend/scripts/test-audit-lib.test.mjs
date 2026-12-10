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
