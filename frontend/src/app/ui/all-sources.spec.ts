import { describe, expect, it } from 'vitest';

import { allSources, allStyleSources, MIN_SOURCES, MIN_STYLE_SOURCES, sorted, stripComments } from './testing/all-sources';

/**
 * The colour and radius gates' scope -- spec v167 §5 and amendment 3.
 * callSites() skips ui/ and testing/ and reads no .css, so a gate over it
 * proves nothing about the primitives or the stylesheets. allSources() is
 * the wider walker; these cases pin what it reaches and what it leaves out.
 */
describe("allSources(): the colour and radius gates' scope", () => {
  const names = allSources().map(({ name }) => name);

  for (const included of ['app/ui/button.ts', 'app/shell/shell.component.scss', 'styles.scss', 'index.html']) {
    it(`reaches ${included}`, () => {
      expect(names).toContain(included);
    });
  }

  it('leaves out styles/, whose two token files have their own rules', () => {
    expect(names.filter((name) => name.startsWith('styles/'))).toEqual([]);
  });

  it('leaves out every spec', () => {
    expect(names.filter((name) => name.endsWith('.spec.ts'))).toEqual([]);
  });

  it('keeps only .ts, .scss and .html: no .css stylesheet is left under src/ (v252 §1.2, §1.4)', () => {
    expect(names.filter((name) => !/\.(ts|scss|html)$/.test(name))).toEqual([]);
  });

  it(`walks at least ${MIN_SOURCES} files, so no gate passes on an empty walk`, () => {
    expect(names.length).toBeGreaterThanOrEqual(MIN_SOURCES);
  });

  it('names files relative to src/ with forward slashes, in a stable order', () => {
    expect(names.filter((name) => name.includes('\\'))).toEqual([]);
    expect(names).toEqual([...names].sort((a, b) => a.localeCompare(b)));
  });

  it('returns the raw source, comments included', () => {
    const button = allSources().find(({ name }) => name === 'app/ui/button.component.scss')!;
    expect(button.source).toContain('/*');
  });
});

describe("allStyleSources(): the SCSS rules' scope (v252 §1.5)", () => {
  const names = allStyleSources().map(({ name }) => name);

  it('reaches the partials and the entry file, and only .scss', () => {
    expect(names).toEqual(expect.arrayContaining(['styles.scss', 'styles/_tokens.scss', 'styles/_mixins.scss']));
    expect(names.filter((name) => !name.endsWith('.scss'))).toEqual([]);
    expect(names.length).toBeGreaterThanOrEqual(MIN_STYLE_SOURCES);
  });
});

describe("sorted(): the walkers' minimum file count (v252 §1.5)", () => {
  const walked = (...names: string[]) => names.map((name) => ({ name, source: '' }));

  it('throws on a walk shorter than the minimum, an empty one included', () => {
    expect(() => sorted(walked('a.ts'), 2, 'allSources()')).toThrow(/the walk is broken/);
    expect(() => sorted(walked(), 1, 'allStyleSources()')).toThrow(/the walk is broken/);
  });

  it('accepts a walk of exactly the minimum and returns it in name order', () => {
    expect(sorted(walked('b.ts', 'a.ts'), 2, 'allSources()')).toEqual(walked('a.ts', 'b.ts'));
  });
});

describe('stripComments()', () => {
  // Merged (v268) from "drops a block comment and keeps the code around it",
  // "drops a block comment that spans lines", "drops an HTML comment",
  // and "drops a // line comment and keeps the line break". The
  // resolve-token.spec.ts case imports another stripComments, so it stays there.
  it.each([
    { case: 'a block comment and keeps the code around it', source: 'a { color: red; /* #fff */ }', expected: 'a { color: red;  }' },
    { case: 'a block comment that spans lines', source: 'a {\n/* one\n   #fff two */\n}', expected: 'a {\n\n}' },
    { case: 'an HTML comment', source: '<p><!-- #fff --></p>', expected: '<p></p>' },
    { case: 'a // line comment and keeps the line break', source: 'const a = 1; // #fff\nconst b = 2;', expected: 'const a = 1; \nconst b = 2;' },
  ])('drops $case', ({ source, expected }) => {
    expect(stripComments(source)).toBe(expected);
  });

  it('keeps a URL, whose // follows a colon', () => {
    const url = "const u = 'https://bomeo-capital.com/#top';";
    expect(stripComments(url)).toBe(url);
  });
});
