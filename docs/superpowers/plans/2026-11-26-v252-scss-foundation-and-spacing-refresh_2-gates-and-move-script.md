# v252 Part 2 — transitional gates, the new rules, the move script (V252-5..V252-8)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md](../specs/2026-11-26-v252-scss-foundation-and-spacing-refresh-design.md)
**Index:** [2026-11-26-v252-scss-foundation-and-spacing-refresh_0-index.md](2026-11-26-v252-scss-foundation-and-spacing-refresh_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

This part makes the gates ready for a tree that is half `.ts` inline styles
and half `.scss` files, then builds the tool that moves the rest. V252-5
teaches every walking gate to read `.scss` (compiled with Sass first, D7),
gives specs `componentCss()` so a spec switched to it reads the same CSS
before and after its component moves, and puts a minimum file count on
every walk. V252-6 adds the source rules 1, 2, 3 and 5 over every `.scss`
file and moves `styles.scss` onto the mixins. V252-7 writes the one-shot
move script with fixture tests. V252-8 moves the 12 components whose
`styles:` interpolate TS constants, the only ones the script refuses.

Contracts from Part 1 used throughout: `compileScss(source)` and
`compileScssFile(srcRelPath)` in `frontend/src/app/ui/testing/compile-scss.ts`
(the only way a spec or helper loads Sass — never `import 'sass'`); the
mixin names in the index's Global Constraints; `inline_style_blocks` and
`unescape_template` in `scripts/dev/v252_style_inventory.py`; the renamed
partials `src/styles/_{palette,tokens,motion,fonts}.scss` and
`src/styles.scss`.

# Phase C — gates that read SCSS

### Task V252-5: Transitional gate readers: `.scss` walk, compile-then-parse, `componentCss`, widened breakpoint guard, min-file counts

**Model:** sonnet — test-helper code with fixture specs; the shapes are fixed here and in the ledger.

**Files:**
- Modify: `frontend/src/app/ui/testing/all-sources.ts`, `frontend/src/app/ui/all-sources.spec.ts`
- Modify: `frontend/src/app/ui/testing/style-rules.ts`, `frontend/src/app/ui/testing/style-rules.spec.ts`
- Create: `frontend/src/app/ui/testing/component-css.ts`, `frontend/src/app/ui/testing/component-css.spec.ts`

**Interfaces:**
- Consumes: V252-3 `compileScss(source: string): string`, `compileScssFile(srcRelPath: string): string`; V252-4's renamed partials and `styles.scss`.
- Produces: `allSources(): Source[]` now also yields `.scss` files (still skipping `src/styles/`) and throws when it walks fewer than `MIN_SOURCES`; `allStyleSources(): Source[]` (every `.scss` under `src/`, `styles/` included, at least `MIN_STYLE_SOURCES`); `styleRules(name, source)` compiles a `.scss` name with Sass, then parses; `compileOwnScss(source: string): string` (a file's own compiled CSS: its `@use 'styles/…'` lines dropped so `styles.scss` does not inline the partials; memoised); `stylesLiterals(source: string): string[]` (now exported); `componentCss(tsSrcRelPath: string, selector?: string): string`; `componentCssOf(tsSrcRelPath: string, source: string, selector?: string): string`; `globalCss(): string` (`styles.scss`'s own compiled rules); `ruleBody(css: string, selector: string): string` (every rule with that selector, bodies joined, whitespace flattened, `"` read as `'`; `''` when none).

Every gate that loops over `allSources()` gets its minimum file count from the walker itself: `allSources()` throws below `MIN_SOURCES`, so no consumer can pass on an empty walk, and `all-sources.spec.ts` pins the number. The four specs with their own walkers get theirs in V252-5b, from the numbers Step 1 measures.

`componentCss` follows the component's `styleUrl` when it has one and compiles its inline literal otherwise; after the move script has run, `styleUrl` names the sibling `.component.scss`, so this is the ledger's "sibling `.component.scss` if present, else inline" read through the component's own metadata (it also covers the four `.css` `styleUrl` files until V252-11 renames them).

- [ ] **Step 1: Measure the walk sizes**

```bash
cd frontend && node -e "
const {readdirSync,statSync}=require('fs'),{join}=require('path');
const walk=(d,f)=>readdirSync(d).flatMap(e=>{const p=join(d,e);return statSync(p).isDirectory()?walk(p,f):f(p)?[p]:[]});
const src=join(process.cwd(),'src'),styles=join(src,'styles');
const all=walk(src,p=>/\.(ts|css|scss|html)$/.test(p)&&!p.endsWith('.spec.ts')&&!p.startsWith(styles));
const tsCss=walk(src,p=>/\.(ts|css|scss)$/.test(p)&&!p.endsWith('.spec.ts'));
const scss=walk(src,p=>p.endsWith('.scss'));
const ui=readdirSync(join(src,'app/ui')).filter(f=>/\.(ts|scss)$/.test(f)&&!f.endsWith('.spec.ts'));
console.log({all:all.length,tsCss:tsCss.length,scss:scss.length,ui:ui.length});"
```

Expected about `{ all: 351, tsCss: 355, scss: 8, ui: 90 }`. Each minimum below is `Math.floor(0.8 × measured)`: with these numbers `MIN_SOURCES = 280`, `MIN_FILES = 284` (breakpoint guard, motion-home, spacing), `MIN_STYLE_SOURCES = 6`, gradient gate `72`. Use your measured values if they differ, and say so in the commit message.

- [ ] **Step 2: Write the failing specs**

In `frontend/src/app/ui/all-sources.spec.ts`: import `allStyleSources, MIN_SOURCES, MIN_STYLE_SOURCES` next to `allSources, stripComments`; the included list becomes `['app/ui/button.ts', 'app/shell/shell.css', 'styles.scss', 'index.html']` (drop V252-4's "rejoins" comment); replace the `keeps only .ts, .css and .html` case with the two cases below, and add the second `describe` after the first one closes:

```ts
  it('keeps only .ts, .css, .scss and .html', () => {
    expect(names.filter((name) => !/\.(ts|css|scss|html)$/.test(name))).toEqual([]);
  });

  it(`walks at least ${MIN_SOURCES} files, so no gate passes on an empty walk`, () => {
    expect(names.length).toBeGreaterThanOrEqual(MIN_SOURCES);
  });
```

```ts
describe("allStyleSources(): the SCSS rules' scope (v252 §1.5)", () => {
  const names = allStyleSources().map(({ name }) => name);

  it('reaches the partials and the entry file, and only .scss', () => {
    expect(names).toEqual(expect.arrayContaining(['styles.scss', 'styles/_tokens.scss', 'styles/_mixins.scss']));
    expect(names.filter((name) => !name.endsWith('.scss'))).toEqual([]);
    expect(names.length).toBeGreaterThanOrEqual(MIN_STYLE_SOURCES);
  });
});
```

Append to `frontend/src/app/ui/testing/style-rules.spec.ts`, inside `describe('styleRules (v240)', …)`:

```ts
  it('compiles a .scss file with Sass first, so nesting and mixins read as flat rules (v252 D7)', () => {
    const scss = "@use 'sb' as *;\n.a { color: red; &:hover { color: blue; } @include phone { gap: 0; } }";
    expect(styleRules('app/ui/x.component.scss', scss)).toEqual([
      { selector: '.a', body: 'color: red;' },
      { selector: '.a:hover', body: 'color: blue;' },
      { selector: '.a', body: 'gap: 0;' },
    ]);
    const ring = styleRules('app/ui/x.component.scss', "@use 'sb' as *;\n.f { @include focus-ring; }");
    expect(ring[0].body).toMatch(/^outline: 2px solid var\(--accent\);\s+outline-offset: 1px;$/);
  });

  it("reads styles.scss's own rules, never the partials it @uses", () => {
    const source = readFileSync(join(process.cwd(), 'src/styles.scss'), 'utf8');
    const selectors = styleRules('styles.scss', source).map((rule) => rule.selector);
    expect(selectors).toContain('.sb-panel');
    expect(selectors).not.toContain('@font-face');
    expect(selectors.filter((selector) => selector.startsWith(':root'))).toEqual([]);
  });

  it('names the file when Sass rejects it', () => {
    expect(() => styleRules('app/ui/bad.component.scss', '.a { @include nope; }')).toThrow(/bad\.component\.scss/);
  });
```

Create `frontend/src/app/ui/testing/component-css.spec.ts`:

```ts
import { describe, expect, it } from 'vitest';

import { componentCss, componentCssOf, globalCss, ruleBody } from './component-css';

describe("componentCss (v252 §1.4): one component's compiled CSS, before and after its move", () => {
  it('compiles an inline styles: literal', () => {
    const css = componentCssOf('app/ui/x.ts', "@Component({ selector: 'sb-x', styles: `.a { color: red; }` })");
    expect(ruleBody(css, '.a')).toBe('color: red;');
  });

  it('joins a styles: array and undoes template escapes', () => {
    const ts = "@Component({ selector: 'sb-x', styles: [`.a { x: 1; }`, `/* the \\`icon\\` variant */ .b { content: '\\\\2014'; }`] })";
    const css = componentCssOf('app/ui/x.ts', ts);
    expect(ruleBody(css, '.a')).toBe('x: 1;');
    expect(ruleBody(css, '.b')).toBe("content: '\\2014';");
  });

  it('reads a styleUrl relative to the .ts file', () => {
    const ts = "@Component({ selector: 'sb-x', styleUrl: '../../styles/_mixins.scss' })";
    expect(componentCssOf('app/ui/x.ts', ts).trim()).toBe('');
  });

  it('needs the selector when a file styles two components', () => {
    const ts = "@Component({ selector: 'sb-a', styles: `.a { x: 1; }` }) class A {}\n@Component({ selector: 'sb-b', styles: `.b { y: 2; }` }) class B {}";
    expect(() => componentCssOf('app/ui/x.ts', ts)).toThrow(/pass the selector/);
    expect(ruleBody(componentCssOf('app/ui/x.ts', ts, 'sb-b'), '.b')).toBe('y: 2;');
  });

  it('refuses a literal that interpolates TS', () => {
    const ts = "@Component({ selector: 'sb-x', styles: `.a { color: var(${T.x}); }` })";
    expect(() => componentCssOf('app/ui/x.ts', ts)).toThrow(/interpolate/);
  });

  it('reads real components wherever their styles live', () => {
    expect(ruleBody(componentCss('app/ui/button.ts'), ':host')).toContain('border-radius: var(--control-radius);');
    expect(ruleBody(componentCss('app/ui/layout.ts', 'sb-panel'), '.panel')).toContain('border-radius: var(--panel-radius);');
    expect(componentCss('app/shell/shell.ts')).toContain('.topbar');
  });
});

describe('ruleBody and globalCss', () => {
  it("joins every rule of a selector, flattens whitespace and reads \" as '", () => {
    const css = '.a {\n  x: 1;\n}\n@media (max-width: 639px) {\n  .a {\n    y: "2";\n  }\n}\n';
    expect(ruleBody(css, '.a')).toBe("x: 1; y: '2';");
    expect(ruleBody(css, "[data-tone='pos']")).toBe('');
  });

  it("is styles.scss's own compiled rules", () => {
    expect(ruleBody(globalCss(), '.sb-panel')).toBe('box-shadow: var(--panel-shadow);');
    expect(globalCss()).not.toContain('@font-face');
  });
});
```

(The `${T.x}` and `\\`` sequences sit inside ordinary `"…"` strings, so they reach the helper as the raw text a `.ts` file holds.)

- [ ] **Step 3: Run them to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/all-sources.spec.ts --include src/app/ui/testing/style-rules.spec.ts --include src/app/ui/testing/component-css.spec.ts`
Expected: FAIL — `allStyleSources` and `./component-css` do not exist, and `styleRules('….scss')` returns `[]`.

- [ ] **Step 4: Widen the walker**

`frontend/src/app/ui/testing/all-sources.ts` — replace everything above the `stripComments` doc comment (that comment and the function stay):

```ts
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';

/**
 * Every .ts, .css, .scss and .html under frontend/src: the scope of the
 * colour and radius gates (spec v167 §5, amendment 3; v252 §1.5 adds .scss).
 * Unlike callSites() it reaches ui/, testing/, every component stylesheet,
 * styles.scss and index.html. Left out: *.spec.ts, and the styles/ directory
 * (the partials: primitives.spec.ts checks the two token files under their
 * own rules, and allStyleSources() below walks them for the SCSS rules).
 *
 * Names are relative to src/ with forward slashes ('app/ui/button.ts',
 * 'index.html') and sorted, so an allow-list Map keys on them on Windows
 * too. cwd is frontend/ under `ng test`, as for every spec in this repo.
 */
const SRC = join(process.cwd(), 'src');
const STYLES = join(SRC, 'styles');

/** 80% of the 351 files walked on 2026-11-26: fewer means the walk broke. */
export const MIN_SOURCES = 280;
/** 80% of the 8 .scss files under src/ on 2026-11-26; the move only adds more. */
export const MIN_STYLE_SOURCES = 6;

export type Source = { name: string; source: string };

function walk(dir: string, keep: (entry: string) => boolean, skip: string | null, out: Source[]): void {
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) {
      if (full !== skip) walk(full, keep, skip, out);
      continue;
    }
    if (!keep(entry)) continue;
    out.push({ name: full.slice(SRC.length + 1).replace(/\\/g, '/'), source: readFileSync(full, 'utf8') });
  }
}

function sorted(out: Source[], min: number, what: string): Source[] {
  if (out.length < min) throw new Error(`${what} walked ${out.length} files, fewer than ${min}: the walk is broken`);
  return out.sort((a, b) => a.name.localeCompare(b.name));
}

export function allSources(): Source[] {
  const out: Source[] = [];
  walk(SRC, (entry) => /\.(ts|css|scss|html)$/.test(entry) && !entry.endsWith('.spec.ts'), STYLES, out);
  return sorted(out, MIN_SOURCES, 'allSources()');
}

/** Every .scss under src/, styles/ included: the scope of the v252 source rules. */
export function allStyleSources(): Source[] {
  const out: Source[] = [];
  walk(SRC, (entry) => entry.endsWith('.scss'), null, out);
  return sorted(out, MIN_STYLE_SOURCES, 'allStyleSources()');
}
```

- [ ] **Step 5: Compile `.scss` before parsing**

`frontend/src/app/ui/testing/style-rules.ts`: add `import { compileScss } from './compile-scss';` to the imports; export `stylesLiterals` (`export function stylesLiterals(…)`, body unchanged); add `* - a \`.scss\` file: compiled with Sass first (v252 D7), then read whole;` to the doc list of `styleRules`; replace the function and add the helpers below it:

```ts
export function styleRules(name: string, source: string): StyleRule[] {
  const texts = name.endsWith('.scss')
    ? [compiledOrNamed(name, source)]
    : name.endsWith('.css') ? [source] : name.endsWith('.ts') ? stylesLiterals(source) : [];
  return texts.flatMap((text) => rulesIn(stripComments(text).replace(INTERPOLATION_RE, '__expr__')));
}

/** `@use 'styles/…'` loads a global partial; a file's own rules never include it. */
const GLOBAL_USE_RE = /^@use\s+'styles\/[^']+'\s*;[ \t]*$/gm;
const COMPILED = new Map<string, string>();

/**
 * One file's own CSS, compiled with the builder's Sass. styles.scss @uses the
 * four global partials; their CSS is theirs, so those lines are dropped
 * first. Memoised on the source text: a gate compiles each file once.
 */
export function compileOwnScss(source: string): string {
  let css = COMPILED.get(source);
  if (css === undefined) {
    css = compileScss(source.replace(GLOBAL_USE_RE, ''));
    COMPILED.set(source, css);
  }
  return css;
}

function compiledOrNamed(name: string, source: string): string {
  try {
    return compileOwnScss(source);
  } catch (error) {
    throw new Error(`${name}: ${(error as Error).message}`);
  }
}
```

- [ ] **Step 6: Write `componentCss`**

`frontend/src/app/ui/testing/component-css.ts`:

```ts
import { readFileSync } from 'node:fs';
import { join, posix } from 'node:path';

import { compileScss, compileScssFile } from './compile-scss';
import { compileOwnScss, styleRules, stylesLiterals } from './style-rules';

/**
 * v252 §1.4: a spec reads one component's compiled CSS through this, never
 * its .ts text, so it passes the same before and after the component moves
 * to a .component.scss. Inline literals are un-escaped and compiled; a
 * styleUrl (.css or .scss) is compiled from its file. Either way a spec
 * sees Sass's expanded output.
 */
const SRC = join(process.cwd(), 'src');
const SELECTOR_RE = /selector:\s*'([^']+)'/;
const STYLE_URL_RE = /styleUrl:\s*'([^']+)'/;
const TEMPLATE_ESCAPE_RE = /\\([\\`$])/g;

function components(source: string): string[] {
  const starts = [...source.matchAll(/@Component\(\s*\{/g)].map((match) => match.index!);
  return starts.map((start, i) => source.slice(start, starts[i + 1] ?? source.length));
}

const styled = (region: string) => STYLE_URL_RE.test(region) || stylesLiterals(region).length > 0;

/** `tsSrcRelPath` is relative to src/ ('app/ui/button.ts'). */
export function componentCss(tsSrcRelPath: string, selector?: string): string {
  return componentCssOf(tsSrcRelPath, readFileSync(join(SRC, tsSrcRelPath), 'utf8'), selector);
}

export function componentCssOf(tsSrcRelPath: string, source: string, selector?: string): string {
  const found = components(source)
    .filter(styled)
    .filter((region) => selector === undefined || SELECTOR_RE.exec(region)?.[1] === selector);
  if (found.length !== 1) {
    throw new Error(`${tsSrcRelPath}: ${found.length} styled components${selector ? ` named ${selector}` : ''}; pass the selector`);
  }
  const url = STYLE_URL_RE.exec(found[0])?.[1];
  if (url) return compileScssFile(posix.join(posix.dirname(tsSrcRelPath), url));
  const text = stylesLiterals(found[0]).join('\n');
  if (text.includes('${')) throw new Error(`${tsSrcRelPath}: its styles interpolate TS constants; V252-8 moves them by hand`);
  return compileScss(text.replace(TEMPLATE_ESCAPE_RE, '$1'));
}

/** styles.scss's own rules, compiled (the partials it @uses left out). */
export function globalCss(): string {
  return compileOwnScss(readFileSync(join(SRC, 'styles.scss'), 'utf8'));
}

const plain = (text: string) => text.replace(/"/g, "'").replace(/\s+/g, ' ').trim();
const bare = (selector: string) => plain(selector).replace(/'/g, '');

/** Every rule of `selector` in compiled CSS, bodies joined; '' when none. */
export function ruleBody(css: string, selector: string): string {
  const want = bare(selector);
  return styleRules('compiled.css', css)
    .filter((rule) => bare(rule.selector) === want)
    .map((rule) => plain(rule.body))
    .join(' ');
}
```

- [ ] **Step 7: Run the changed specs and every `allSources()` consumer**

```bash
node frontend/scripts/ng-test.mjs frontend \
  --include src/app/ui/all-sources.spec.ts --include src/app/ui/testing/style-rules.spec.ts \
  --include src/app/ui/testing/component-css.spec.ts --include src/app/ui/tokens.spec.ts \
  --include src/app/ui/primitives.spec.ts --include src/app/ui/radius.spec.ts --include src/app/ui/elevation.spec.ts \
  --include src/app/ui/headings.spec.ts --include src/app/ui/hint.spec.ts --include src/app/ui/hit-area.spec.ts \
  --include src/app/ui/icon-glyphs.spec.ts --include src/app/ui/money-colour.spec.ts --include src/app/ui/text-styles.spec.ts \
  --include src/app/ui/type-gates.spec.ts --include src/app/ui/button.spec.ts --include src/app/shell/section-tabs.spec.ts \
  --include src/app/routing/old-paths.spec.ts --include src/app/workspaces/workspace-consistency.spec.ts
```

Expected: PASS, 0 failed (`spacing.spec.ts`'s filter was already widened in V252-4 Step 8b; V252-5b adds its minimum count). `styles.scss` is back in every `allSources()` gate (compiled for the `styleRules` ones, raw for the text ones). A gate that now flags `styles.scss` found a real break the rename hid since V252-4: report it, never exempt the file. A Sass error names its file (Step 5).

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/ui/testing/all-sources.ts frontend/src/app/ui/all-sources.spec.ts \
  frontend/src/app/ui/testing/style-rules.ts frontend/src/app/ui/testing/style-rules.spec.ts
git commit -m "test(v252): gates walk .scss and compile it with Sass before parsing (V252-5)"
git add frontend/src/app/ui/testing/component-css.ts frontend/src/app/ui/testing/component-css.spec.ts
git commit -m "test(v252): componentCss reads one component's compiled CSS before and after its move (V252-5)"
```


### Task V252-5b: Walking specs with their own walkers read `.scss` and assert a minimum file count

**Model:** sonnet — four spec edits with exact text; no production code.

**Files:**
- Modify: `frontend/src/app/ui/breakpoint-guard.spec.ts`, `frontend/src/app/ui/motion-home.spec.ts`, `frontend/src/app/ui/spacing.spec.ts`, `frontend/src/app/ui/tokens.spec.ts` (the gradient gate only)

**Interfaces:**
- Consumes: V252-5 Step 1's measured walk sizes (`tsCss` about 355, `ui` about 90); V252-4's `styles/_tokens.scss` and `styles.scss`.
- Produces: none new. The breakpoint guard walks all of `src/` (styles/ included) and `.scss`, with `EXEMPT = ['styles/_breakpoints.scss', 'shell/tape/tape.css', 'workspaces/watchlist/earnings-calendar.ts']` (V252-11 renames the tape entry, V252-12 the earnings one).

`spacing.spec.ts` already walks `.scss` (V252-4 Step 8b); this task adds its minimum count. The breakpoint guard's widened walk now also reads the CSS-only token partials and `_motion.scss`, whose raw `@media` stay (index Handoff 14; V252-6 keeps `_motion.scss` raw too) and must use declared values. Each minimum is `Math.floor(0.8 × measured)` from V252-5 Step 1; replace 284 and 72 below if your numbers differ.

- [ ] **Step 1: Widen the breakpoint guard**

`frontend/src/app/ui/breakpoint-guard.spec.ts` becomes:

```ts
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { BREAKPOINTS } from './breakpoints';

/* Declared floors, and the max-width form of each (floor - 1). An @media
 * cannot read var(), so these literals are duplicated from breakpoints.ts by
 * necessity -- this test is what keeps the two in step. v252 §1.5: the walk
 * covers all of src/ and .scss, so the CSS-only token partials (which keep
 * raw @media, index Handoff 14) are held to the same values. */
const ALLOWED = new Set(
  Object.values(BREAKPOINTS).flatMap((v) => [String(v), String(v - 1)]),
);

/** Genuinely bespoke, documented in spec v95 §6; _breakpoints.scss is pinned
 * by scss-foundation.spec.ts's compile test instead. */
const EXEMPT = ['styles/_breakpoints.scss', 'shell/tape/tape.css', 'workspaces/watchlist/earnings-calendar.ts'];

/** 80% of the 355 files walked on 2026-11-26. */
const MIN_FILES = 284;

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((entry) => {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) return walk(path);
    return /\.(ts|css|scss)$/.test(entry) && !/\.spec\.ts$/.test(entry) ? [path] : [];
  });
}

describe('breakpoint discipline', () => {
  const root = join(process.cwd(), 'src');
  const files = walk(root).map((path) => ({ path, relative: path.slice(root.length + 1).replace(/\\/g, '/') }));

  it('walks every .ts, .css and .scss under src/, styles/ included', () => {
    const names = files.map(({ relative }) => relative);
    expect(names.length).toBeGreaterThan(MIN_FILES);
    expect(names).toEqual(expect.arrayContaining(['styles/_tokens.scss', 'styles.scss', 'app/ui/button.ts']));
  });

  it('uses only declared breakpoint values in width queries', () => {
    const offenders: string[] = [];
    for (const { path, relative } of files) {
      if (EXEMPT.some((e) => relative.endsWith(e))) continue;
      const widths = [...readFileSync(path, 'utf8')
        .matchAll(/\(\s*(?:max|min)-width:\s*(\d+)px\s*\)/g)].map((m) => m[1]);
      for (const width of widths) {
        if (!ALLOWED.has(width)) offenders.push(`${relative}: ${width}px`);
      }
    }
    // A value outside the declared set puts the stylesheet and
    // ViewportService on different scales -- the defect breakpoints.ts's own
    // docstring warns about, and the one v95 A2 found in shell.css.
    expect(offenders).toEqual([]);
  });
});
```

- [ ] **Step 2: Widen motion-home, spacing and the gradient gate**

`frontend/src/app/ui/motion-home.spec.ts`: above `function sourceFiles()` add `/** 80% of the 355 files walked on 2026-11-26. */` and `const MIN_FILES = 284;`; in `it('walks the sources it is meant to', …)` add `expect(names.length).toBeGreaterThan(MIN_FILES);` as the first assertion.

`frontend/src/app/ui/spacing.spec.ts`: its walker filter is already `/\.(ts|css|scss)$/` (V252-4 Step 8b); right after `const FILES = …` add:

```ts
describe('the spacing walk', () => {
  it('reads every .ts, .css and .scss under src/ (284 = 80% of 2026-11-26)', () => {
    expect(FILES.length).toBeGreaterThan(284);
    expect(FILES.map(({ path }) => path)).toContain('styles/_tokens.scss');
  });
});
```

`frontend/src/app/ui/tokens.spec.ts`, case `never paints a gradient token as background-color`: the filter becomes `.filter((file) => /\.(ts|scss)$/.test(file) && !file.endsWith('.spec.ts'))`, and before `const offenders` add `expect(files.length).toBeGreaterThan(72); // 80% of 90 on 2026-11-26`.

- [ ] **Step 3: Run the four specs**

```bash
node frontend/scripts/ng-test.mjs frontend   --include src/app/ui/breakpoint-guard.spec.ts --include src/app/ui/motion-home.spec.ts   --include src/app/ui/spacing.spec.ts --include src/app/ui/tokens.spec.ts
```

Expected: PASS, 0 failed. `spacing.spec.ts` was already green after V252-4 Step 8b; it now also enforces its minimum count. An offender in the breakpoint guard's new reach (`styles.scss`, a partial) is a real off-grid width: report it, never widen `EXEMPT` for it.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/app/ui/breakpoint-guard.spec.ts frontend/src/app/ui/motion-home.spec.ts   frontend/src/app/ui/spacing.spec.ts frontend/src/app/ui/tokens.spec.ts
git commit -m "test(v252): walking gates cover .scss and assert a minimum file count (V252-5b)"
```

### Task V252-6: New source rules 1, 2, 3, 5 and the globals onto mixins

**Model:** sonnet — five small text scanners with fixture specs and five exact edits to one stylesheet, proven byte-identical by a compile compare.

**Files:**
- Create: `frontend/src/app/ui/testing/scss-rules.ts`, `frontend/src/app/ui/scss-rules.spec.ts`
- Modify (V252-4 renamed it from `styles.css`, which the linter cannot follow): `frontend/src/styles.scss` (five rules onto mixins, `@use 'sb' as *;`)
- Modify: `frontend/src/app/ui/elevation.spec.ts`, `frontend/src/app/ui/primitives.spec.ts` (G3's global case), `frontend/src/app/ui/stat-strip.spec.ts` (the strip-grid media case only)

**Interfaces:**
- Consumes: V252-5 `allStyleSources()`, `globalCss()`; V252-3 mixins `focus-ring`, `elevation($level)`, `tablet-up`, `desktop-up` through `@use 'sb' as *;`.
- Produces: `rawMediaPx(name: string, scss: string): string[]`, `rawTransitions(name: string, scss: string): string[]`, `rawShadows(name: string, scss: string): string[]`, `cssOnlyViolations(name: string, scss: string): string[]`, `inlineStyles(name: string, ts: string): string[]` (rule 4, asserted over `allSources()` in V252-14), each returning `"<name>:<line>"` offenders in line order; `RULE_HOMES: Readonly<Record<'rawMediaPx' | 'rawTransitions' | 'rawShadows' | 'cssOnly', readonly string[]>>`.

The rules read the `.scss` **text** (D7: what is written, not what compiles), comments blanked first. They run over `allStyleSources()`, i.e. every `.scss` file. Inline `.ts` styles and the four `.css` `styleUrl` files are not under them yet: the move script (V252-7) converts each file as it becomes `.scss`, so each batch lands already obeying them, and rule 4 (V252-14) closes the gap.

Homes: rule 1 allows `_breakpoints.scss`, the two CSS-only partials (raw `@media` Python must read, index Handoff 14) and `_motion.scss`, whose one `@media (max-width: 639px)` stays raw because v252 only renames that file (spec, Out of scope; v253 rewrites it); the widened breakpoint guard (V252-5b) still pins all their values. Rule 2 allows `_mixins.scss` and `_motion.scss` (spec §1.5). Rule 3 allows `_mixins.scss` and `_tokens.scss`.

`stat-strip.spec.ts` is in this task although the ledger row does not name it: its strip-grid case matches the two raw `@media` lines of `styles.scss` that Step 6 moves onto mixins, so it switches to the compiled CSS in the same commit.

- [ ] **Step 1: Keep the compiled global stylesheet for comparison**

```bash
mkdir -p logs/v252
node frontend/node_modules/sass/sass.js --no-source-map --load-path=frontend/src/styles frontend/src/styles.scss logs/v252/v6-styles-before.css
```

- [ ] **Step 2: Write the failing spec**

`frontend/src/app/ui/scss-rules.spec.ts`:

```ts
import { describe, expect, it } from 'vitest';

import { allStyleSources } from './testing/all-sources';
import { RULE_HOMES, cssOnlyViolations, inlineStyles, rawMediaPx, rawShadows, rawTransitions } from './testing/scss-rules';

/** v252 §1.5 rules 1-5: a failing and a passing fixture each, then the tree. */
const X = 'app/ui/x.component.scss';

describe('rule 1: a breakpoint px lives only in _breakpoints.scss', () => {
  it('flags a px @media with its line, passes a mixin, a px-free query, a comment and a home', () => {
    expect(rawMediaPx(X, '.a { x: 1; }\n@media (max-width:639px) { .a { x: 2; } }')).toEqual([`${X}:2`]);
    expect(rawMediaPx(X, "@use 'sb' as *;\n.a { @include phone { x: 2; } }\n@media (hover: none) { .b { y: 1; } }")).toEqual([]);
    expect(rawMediaPx(X, '/* @media (max-width: 639px) { */\n// @media (min-width: 1px)\n.a { x: 1; }')).toEqual([]);
    expect(rawMediaPx('styles/_tokens.scss', '@media (max-width: 639px) { :root { --a: 1; } }')).toEqual([]);
  });
});

describe('rule 2: transition: is written by the mixins', () => {
  it('flags a hand-written transition, passes the mixin, a .transition selector and a home', () => {
    expect(rawTransitions(X, '.a {\n  transition: opacity var(--transition);\n}')).toEqual([`${X}:2`]);
    expect(rawTransitions(X, "@use 'sb' as *;\n.a { @include transition(opacity); }\n.transition:hover { x: 1; }")).toEqual([]);
    expect(rawTransitions('styles/_motion.scss', '[data-motion=off] * { transition: none !important; }')).toEqual([]);
  });
});

describe('rule 3: elevation is cast only through the mixin', () => {
  it('flags a token or literal cast, passes inset, none, the mixin and a home', () => {
    expect(rawShadows(X, '.a { box-shadow: var(--shadow-overlay); }\n.b { box-shadow: 0 1px 2px rgba(0, 0, 0, 0.2); }'))
      .toEqual([`${X}:1`, `${X}:2`]);
    expect(rawShadows(X, ".a { box-shadow: inset 0 0 0 1px var(--accent); }\n.b { box-shadow: none; }\n@use 'sb' as *;\n.c { @include elevation(overlay); }"))
      .toEqual([]);
    expect(rawShadows('styles/_tokens.scss', '.x { box-shadow: var(--shadow-overlay); }')).toEqual([]);
  });
});

describe('rule 4: no component declares inline styles:', () => {
  it('flags a styles: literal or array, passes a styleUrl and any non-.ts file', () => {
    expect(inlineStyles('app/ui/a.ts', "@Component({\n  selector: 'sb-a',\n  styles: `.a { x: 1; }`,\n})")).toEqual(['app/ui/a.ts:3']);
    expect(inlineStyles('app/ui/a.ts', '@Component({ styles: [`.a {}`] })')).toEqual(['app/ui/a.ts:1']);
    expect(inlineStyles('app/ui/a.ts', "@Component({ selector: 'sb-a', styleUrl: './a.component.scss' })")).toEqual([]);
    expect(inlineStyles(X, 'styles: `x`')).toEqual([]);
  });
});

describe('rule 5: the two partials Python reads stay CSS-only', () => {
  it('flags //, $, @include, & and a rule nested in a rule', () => {
    const scss = ':root {\n  --a: 1; // note\n  --b: $x;\n  @include y;\n  .c { --d: 2; }\n  &:hover { --e: 3; }\n}';
    expect(cssOnlyViolations('styles/_tokens.scss', scss)).toEqual([2, 3, 4, 5, 6].map((n) => `styles/_tokens.scss:${n}`));
  });

  it('passes block comments holding //, @media around :root, and a URL', () => {
    const css = '/* // not a line comment */\n@media (max-width: 639px) {\n  :root { --a: url(https://x.test/a.woff2); }\n}';
    expect(cssOnlyViolations('styles/_tokens.scss', css)).toEqual([]);
  });
});

describe('v252 §1.5: every .scss obeys rules 1-3, the CSS-only partials rule 5', () => {
  const SOURCES = allStyleSources();

  for (const { name, source } of SOURCES) {
    it(`${name} keeps breakpoints, transitions and shadows in the mixins`, () => {
      expect([...rawMediaPx(name, source), ...rawTransitions(name, source), ...rawShadows(name, source)]).toEqual([]);
    });
  }

  for (const name of RULE_HOMES.cssOnly) {
    it(`${name} stays CSS-only: dump_tokens.py and resolve-token.ts read it`, () => {
      const found = SOURCES.find((source) => source.name === name);
      expect(found, name).toBeDefined();
      expect(cssOnlyViolations(name, found!.source)).toEqual([]);
    });
  }
});
```

- [ ] **Step 3: Run it to verify it fails**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/scss-rules.spec.ts`
Expected: FAIL — `./testing/scss-rules` does not exist.

- [ ] **Step 4: Write the rules**

`frontend/src/app/ui/testing/scss-rules.ts`:

```ts
/**
 * v252 §1.5 source rules 1-5. They read the SCSS text (D7: a rule about what
 * is written, not what compiles), comments blanked first, and return their
 * offenders as "<name>:<line>" in line order. A rule's home files are the
 * ones it allows. Rule 4 reads .ts files; the others read .scss.
 */
export type RuleName = 'rawMediaPx' | 'rawTransitions' | 'rawShadows' | 'cssOnly';

export const RULE_HOMES: Readonly<Record<RuleName, readonly string[]>> = {
  // The CSS-only partials keep raw @media because Python reads them (index
  // Handoff 14); _motion.scss is only renamed in v252 (v253 rewrites it).
  rawMediaPx: ['styles/_breakpoints.scss', 'styles/_palette.scss', 'styles/_tokens.scss', 'styles/_motion.scss'],
  rawTransitions: ['styles/_mixins.scss', 'styles/_motion.scss'],
  rawShadows: ['styles/_mixins.scss', 'styles/_tokens.scss'],
  cssOnly: ['styles/_palette.scss', 'styles/_tokens.scss'],
};

const BLOCK_COMMENT_RE = /\/\*[\s\S]*?\*\//g;
/** `//` after whitespace or at a line start: the `//` of `https://` follows a colon. */
const LINE_COMMENT_RE = /(^|\s)\/\/[^\n]*/gm;
const blank = (text: string) => text.replace(/[^\n]/g, ' ');

/** Comments blanked to spaces, newlines kept, so an index still maps to its line. */
function code(text: string, lineComments = true): string {
  const blocks = text.replace(BLOCK_COMMENT_RE, blank);
  return lineComments ? blocks.replace(LINE_COMMENT_RE, (whole, lead: string) => lead + blank(whole.slice(lead.length))) : blocks;
}

function at(name: string, text: string, indexes: number[]): string[] {
  const lines = [...indexes].sort((a, b) => a - b).map((i) => text.slice(0, i).split('\n').length);
  return [...new Set(lines)].map((line) => `${name}:${line}`);
}

const homed = (rule: RuleName, name: string) => RULE_HOMES[rule].includes(name);
const starts = (text: string, re: RegExp) => [...text.matchAll(re)].map((match) => match.index!);

/** Rule 1: a px value in an @media query. */
export function rawMediaPx(name: string, scss: string): string[] {
  if (homed('rawMediaPx', name)) return [];
  const text = code(scss);
  const hits = [...text.matchAll(/@media\b([^{;]*)/g)].filter(([, query]) => /\d(?:\.\d+)?px\b/.test(query));
  return at(name, text, hits.map((match) => match.index!));
}

/** Rule 2: a hand-written transition: declaration. */
export function rawTransitions(name: string, scss: string): string[] {
  if (homed('rawTransitions', name)) return [];
  const text = code(scss);
  return at(name, text, starts(text, /(?<![\w.#-])transition\s*:/g));
}

/** A value split on top-level commas, so rgba(0, 0, 0, .2) stays one layer. */
function layers(value: string): string[] {
  const out = [''];
  let depth = 0;
  for (const ch of value) {
    depth += ch === '(' ? 1 : ch === ')' ? -1 : 0;
    if (ch === ',' && depth === 0) out.push('');
    else out[out.length - 1] += ch;
  }
  return out;
}

/** Rule 3: a box-shadow that casts elevation: neither `none` nor all-inset. */
export function rawShadows(name: string, scss: string): string[] {
  if (homed('rawShadows', name)) return [];
  const text = code(scss);
  const casts = [...text.matchAll(/(?<![\w.#-])box-shadow\s*:\s*([^;}]+)/g)].filter(
    ([, value]) => value.trim() !== 'none' && !layers(value).every((layer) => /\binset\b/.test(layer)),
  );
  return at(name, text, casts.map((match) => match.index!));
}

/** Rule 4: a component still declaring inline styles:. */
export function inlineStyles(name: string, ts: string): string[] {
  if (!name.endsWith('.ts')) return [];
  const text = code(ts);
  return at(name, text, starts(text, /\bstyles\s*:\s*\[?\s*`/g));
}

/** Indexes of every `{` that opens a block inside a style rule (an at-rule parent is plain CSS). */
function nestedRules(text: string): number[] {
  const out: number[] = [];
  const styleRule: boolean[] = [];
  let from = 0;
  for (let i = 0; i < text.length; i++) {
    if (text[i] === '{') {
      if (styleRule.at(-1)) out.push(i);
      styleRule.push(!text.slice(from, i).trim().startsWith('@'));
    } else if (text[i] === '}') {
      styleRule.pop();
    } else if (text[i] !== ';') {
      continue;
    }
    from = i + 1;
  }
  return out;
}

/** Rule 5: SCSS syntax in a CSS-only partial: //, $, @include/@use/…, & or nesting. */
export function cssOnlyViolations(name: string, scss: string): string[] {
  const text = code(scss, false);
  return at(name, text, [
    ...starts(text, /(?:^|(?<=\s))\/\//gm),
    ...starts(text, /[$&]|@(?:include|use|forward|mixin|extend|import|if|each|function)\b/g),
    ...nestedRules(text),
  ]);
}
```

- [ ] **Step 5: Run it and watch the tree loop bite**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/scss-rules.spec.ts`
Expected: every fixture case PASSES; the tree loop FAILS on `styles.scss` only, with rule 1 at its two `@media (min-width: …px)` lines and rule 3 at its two `box-shadow:` lines. Any other offender is a finding to report before going on.

- [ ] **Step 6: Move `styles.scss` onto the mixins**

In `frontend/src/styles.scss`:

1. Below `@use 'styles/motion';` add `@use 'sb' as *;` (Sass needs every `@use` before the first rule; `motion-css.spec.ts`'s `@use` order case matches `@use '<path>';` only, so this line is not one of its four).
2. `:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }` becomes `:focus-visible {` / `  @include focus-ring;` / `}`.
3. `.sb-panel { box-shadow: var(--panel-shadow); }` becomes `.sb-panel {` / `  @include elevation(panel);` / `}` (index Handoff 15: the global class stays elevation only).
4. In `.elev-overlay`, `box-shadow: var(--shadow-overlay);` becomes `@include elevation(overlay);` (background, border and radius lines unchanged).
5. `@media (min-width: 640px) {` becomes `@include tablet-up {`; `@media (min-width: 1024px) {` becomes `@include desktop-up {` (the strip-grid rules inside are unchanged).

Every comment stays as it is.

- [ ] **Step 7: Point the global-text specs at the compiled stylesheet**

`frontend/src/app/ui/elevation.spec.ts`: add `import { globalCss } from './testing/component-css';` and replace `const GLOBAL = readFileSync(join(process.cwd(), 'src/styles.scss'), 'utf8');` with:

```ts
/** styles.scss's own rules, compiled: its shadows are written through elevation() (v252 §1.3). */
const GLOBAL = globalCss();
```

`frontend/src/app/ui/primitives.spec.ts`, G3: add `import { globalCss } from './testing/component-css';` and the case becomes:

```ts
  it('styles.scss casts exactly two, both tokens, the panel first', () => {
    expect(shadows(globalCss())).toEqual(['var(--panel-shadow)', 'var(--shadow-overlay)']);
  });
```

`frontend/src/app/ui/stat-strip.spec.ts`: add `import { globalCss } from './testing/component-css';` and the case `pins 2 columns below 640px, colsMd from 640px and cols from 1024px` becomes:

```ts
  it('pins 2 columns below 640px, colsMd from 640px and cols from 1024px', () => {
    expect(rule(/(?:^|\n)\.sb-strip-grid\.sb-strip-fixed\s*\{[^}]*\}/))
      .toContain('grid-template-columns: repeat(2, minmax(0, 1fr));');
    expect(GLOBAL).toContain('@include tablet-up {');
    expect(GLOBAL).toContain('@include desktop-up {');
    const compiled = globalCss();
    expect(compiled).toMatch(
      /@media \(min-width: 640px\) \{\s*\.sb-strip-grid\.sb-strip-fixed \{\s*grid-template-columns: repeat\(var\(--strip-cols-md, 2\), minmax\(0, 1fr\)\);\s*\}\s*\}/,
    );
    expect(compiled).toMatch(
      /@media \(min-width: 1024px\) \{\s*\.sb-strip-grid\.sb-strip-fixed \{\s*grid-template-columns: repeat\(var\(--strip-cols, 4\), minmax\(0, 1fr\)\);\s*\}\s*\}/,
    );
  });
```

The other strip-grid cases keep reading the raw `GLOBAL` text: their rules did not change.

- [ ] **Step 8: Run the specs and prove the stylesheet compiles to the same bytes**

```bash
node frontend/scripts/ng-test.mjs frontend \
  --include src/app/ui/scss-rules.spec.ts --include src/app/ui/elevation.spec.ts \
  --include src/app/ui/primitives.spec.ts --include src/app/ui/stat-strip.spec.ts \
  --include src/app/ui/motion-css.spec.ts --include src/app/ui/hit-area.spec.ts \
  --include src/app/ui/text-styles.spec.ts --include src/app/ui/register.spec.ts \
  --include src/app/ui/long-press.spec.ts --include src/app/ui/testing/component-css.spec.ts
node frontend/node_modules/sass/sass.js --no-source-map --load-path=frontend/src/styles frontend/src/styles.scss logs/v252/v6-styles-after.css
cmp logs/v252/v6-styles-before.css logs/v252/v6-styles-after.css && echo "styles.scss compiles byte-identical"
```

Expected: PASS, 0 failed; `cmp` prints the identical line (D4: a mixin compiles to exactly the declarations it replaced). A difference is a defect in Step 6 or in a mixin: fix it, never accept it.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/ui/testing/scss-rules.ts frontend/src/app/ui/scss-rules.spec.ts
git commit -m "test(v252): source rules for raw media px, transitions, shadows, inline styles and the CSS-only partials (V252-6)"
git add frontend/src/styles.scss frontend/src/app/ui/elevation.spec.ts frontend/src/app/ui/primitives.spec.ts frontend/src/app/ui/stat-strip.spec.ts
git commit -m "refactor(v252): global focus ring, elevation and strip-grid breakpoints through the mixins (V252-6)"
```

# Phase D — the move

### Task V252-7: One-shot move script with fixture tests

**Model:** sonnet — a stdlib text transformer with fixture tests; every mapping is listed here.

**Files:**
- Create: `scripts/dev/v252_move_styles.py`, `tests/dev/test_v252_move_styles.py` (suite `dev-setup`, already covering `tests/dev/`; both deleted again in V252-14)

**Interfaces:**
- Consumes: V252-1 `inline_style_blocks(ts_text: str) -> list[StyleBlock]` and `unescape_template(text: str) -> str` from `scripts/dev/v252_style_inventory.py`; V252-3's mixin names (`frontend/src/styles/_breakpoints.scss` is read by a test to pin `MEDIA_TO_MIXIN`).
- Produces: `MEDIA_TO_MIXIN: dict[str, str]`; `Refused(ValueError)`; `normalise_media(query: str) -> str`; `convert_css(css: str) -> tuple[str, bool]` (converted text, whether it emitted an `@include`); `scss_name(ts_path: Path, selector: str, styled_count: int) -> Path`; `move_file(ts_path: Path, dry_run: bool = False) -> list[Path]`; CLI `python scripts/dev/v252_move_styles.py <path-or-glob>... [--dry-run]` (exit 0, or 2 when any file is refused; a refused file is left untouched).

Behaviour is the docstring and the tests below. It never touches a declaration it does not convert (inset shadows, `box-shadow: none`, `@container`, anything inside a comment), so each new file compiles to exactly what its inline literal compiled to (D4); on 2026-11-26 a dry copy of the tree moved 163 stylesheets and all 163 compiled byte-identical.

- [ ] **Step 1: Write the failing tests**

`tests/dev/test_v252_move_styles.py`:

```python
"""scripts/dev/v252_move_styles.py: the one-shot inline-styles -> .component.scss move (v252 §1.4)."""
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import v252_move_styles as mv  # noqa: E402

INTERPOLATING = {f"frontend/src/app/ui/{n}.ts" for n in (
    "bar-list", "chart-tooltip", "dot-plot", "gauge", "histogram", "line-chart", "market-value",
    "position-price", "share-bar", "sparkline", "strip-plot", "waterfall")}


def test_every_breakpoint_mixin_has_exactly_one_query():
    names = re.findall(r"^@mixin ([\w-]+)", (REPO / "frontend/src/styles/_breakpoints.scss").read_text(encoding="utf-8"), re.M)
    assert sorted(mv.MEDIA_TO_MIXIN.values()) == sorted(names)


@pytest.mark.parametrize("query,mixin", [
    ("(max-width: 639px)", "phone"), ("(max-width:639px)", "phone"), ("(max-width:1023px)", "tablet-down"),
    ("(pointer: coarse),(max-width: 1023px)", "touch"), ("(min-width: 1024px) and (pointer: fine)", "fine-desktop"),
    ("(hover: none)", "no-hover"), ("(max-width: 720px)", "earnings-narrow"), ("(max-width: 640px)", "tape-narrow"),
])
def test_media_queries_become_their_mixin(query, mixin):
    css, used = mv.convert_css(f".a {{ x: 1; }}\n@media {query} {{\n  .a {{ x: 2; }}\n}}")
    assert css == f".a {{ x: 1; }}\n@include {mixin} {{\n  .a {{ x: 2; }}\n}}"
    assert used


def test_an_unmapped_query_is_refused():
    with pytest.raises(mv.Refused, match="min-width: 900px"):
        mv.convert_css("@media (min-width: 900px) { .a { x: 1; } }")


@pytest.mark.parametrize("decl,include", [
    ("transition: opacity var(--transition);", "@include transition(opacity);"),
    ("transition: color var(--transition), background var(--transition);", "@include transition(color, background);"),
    ("transition: width var(--dur-base) var(--ease-out);", "@include transition-list(width var(--dur-base) var(--ease-out));"),
    ("transition: width var(--transition) linear;", "@include transition-list(width var(--transition) linear);"),
    ("transition: none;", "@include no-transition;"),
    ("transition:opacity var(--transition)}", "@include transition(opacity);}"),
])
def test_transitions_become_mixins(decl, include):
    assert mv.convert_css(f".a {{ {decl}")[0] == f".a {{ {include}"


def test_an_important_transition_is_refused():
    with pytest.raises(mv.Refused, match="important"):
        mv.convert_css(".a { transition: none !important; }")


def test_token_shadows_become_elevation_and_the_rest_stay():
    css, used = mv.convert_css(".a { box-shadow: var(--shadow-overlay); }\n.b { box-shadow:var(--panel-shadow) }\n"
                               ".c { box-shadow: inset 0 0 0 1px var(--accent); }\n.d { box-shadow: none; }")
    assert css == (".a { @include elevation(overlay); }\n.b { @include elevation(panel);}\n"
                   ".c { box-shadow: inset 0 0 0 1px var(--accent); }\n.d { box-shadow: none; }")
    assert used
    with pytest.raises(mv.Refused, match="box-shadow"):
        mv.convert_css(".a { box-shadow: 0 1px 2px rgba(0, 0, 0, 0.2); }")


def test_comments_and_plain_css_pass_through():
    css = "/* @media (max-width: 639px) squeeze { transition: x; */\n.a { color: red; }\n@container c (min-width: 640px) { .b { x: 1; } }"
    assert mv.convert_css(css) == (css, False)


def test_scss_name_follows_the_naming_rule():
    ts = Path("frontend/src/app/ui/layout.ts")
    assert mv.scss_name(ts, "sb-button", 1) == Path("frontend/src/app/ui/layout.component.scss")
    assert mv.scss_name(ts, "sb-panel", 4) == Path("frontend/src/app/ui/layout.panel.component.scss")
    assert mv.scss_name(ts, "button[sb-button]", 2) == Path("frontend/src/app/ui/layout.button-sb-button.component.scss")


def _ts(tmp_path, text, name="widget.ts"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_move_file_writes_the_scss_and_points_styleurl_at_it(tmp_path, monkeypatch):
    path = _ts(tmp_path, "@Component({\n  selector: 'sb-widget',\n  template: `<p>{{ v }}</p>`,\n  styles: `\n"
                         "    :host { display: block; }\n    /* the \\`icon\\` note */\n"
                         "    @media (max-width: 639px) { :host { display: none; } }\n  `,\n})\nexport class Widget {}\n")
    assert mv.move_file(path) == [tmp_path / "widget.component.scss"]
    assert (tmp_path / "widget.component.scss").read_text(encoding="utf-8") == (
        "@use 'sb' as *;\n\n:host { display: block; }\n/* the `icon` note */\n"
        "@include phone { :host { display: none; } }\n")
    assert path.read_text(encoding="utf-8") == ("@Component({\n  selector: 'sb-widget',\n  template: `<p>{{ v }}</p>`,\n"
                                                "  styleUrl: './widget.component.scss',\n})\nexport class Widget {}\n")


def test_move_file_joins_an_array_and_names_each_component(tmp_path):
    path = _ts(tmp_path, "@Component({ selector: 'sb-a', styles: [`.a { x: 1; }`, `.b { y: 2; }`,] }) class A {}\n"
                         "@Component({ selector: 'sb-b', styles: `.c { z: 3; }` }) class B {}\n")
    assert mv.move_file(path) == [tmp_path / "widget.a.component.scss", tmp_path / "widget.b.component.scss"]
    assert (tmp_path / "widget.a.component.scss").read_text(encoding="utf-8") == ".a { x: 1; }\n.b { y: 2; }\n"
    assert path.read_text(encoding="utf-8") == (
        "@Component({ selector: 'sb-a', styleUrl: './widget.a.component.scss' }) class A {}\n"
        "@Component({ selector: 'sb-b', styleUrl: './widget.b.component.scss' }) class B {}\n")


def test_move_file_renames_a_css_styleurl(tmp_path):
    (tmp_path / "shell.css").write_text(".x { transition: opacity var(--transition); }\n", encoding="utf-8")
    path = _ts(tmp_path, "@Component({ selector: 'sb-shell', styleUrl: './shell.css' }) export class Shell {}\n", "shell.ts")
    assert mv.move_file(path) == [tmp_path / "shell.component.scss"]
    assert not (tmp_path / "shell.css").exists()
    assert (tmp_path / "shell.component.scss").read_text(encoding="utf-8") == (
        "@use 'sb' as *;\n\n.x { @include transition(opacity); }\n")
    assert "styleUrl: './shell.component.scss'" in path.read_text(encoding="utf-8")


def test_refused_and_dry_run_files_stay_untouched(tmp_path):
    text = "@Component({ selector: 'sb-a', styles: `.a { color: var(${T.x}); }` }) class A {}\n"
    path = _ts(tmp_path, text)
    with pytest.raises(mv.Refused, match="interpolate TS"):
        mv.move_file(path)
    assert path.read_text(encoding="utf-8") == text
    plain = _ts(tmp_path, "@Component({ selector: 'sb-b', styles: `.b { x: 1; }` }) class B {}\n", "plain.ts")
    assert mv.move_file(plain, dry_run=True) == [tmp_path / "plain.component.scss"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["plain.ts", "widget.ts"]


def test_cli_exits_2_on_a_refusal_and_formats_what_it_wrote(tmp_path, monkeypatch, capsys):
    formatted = []
    monkeypatch.setattr(mv, "_format", formatted.extend)
    good = _ts(tmp_path, "@Component({ selector: 'sb-g', styles: `.g { x: 1; }` }) class G {}\n", "good.ts")
    _ts(tmp_path, "@Component({ selector: 'sb-b', styles: `@media (min-width: 900px) { .b { x: 1; } }` }) class B {}\n", "bad.ts")
    assert mv.main([str(tmp_path / "*.ts")]) == 2
    assert "REFUSED" in capsys.readouterr().out
    assert formatted == [good.with_name("good.component.scss")]


def test_the_real_tree_refuses_only_the_interpolating_components():
    refused = set()
    for path in sorted((REPO / "frontend/src/app").rglob("*.ts")):
        if path.name.endswith(".spec.ts"):
            continue
        try:
            mv.move_file(path, dry_run=True)
        except mv.Refused:
            refused.add(path.relative_to(REPO).as_posix())
    assert refused <= INTERPOLATING
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_v252_move_styles.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'v252_move_styles'`.

- [ ] **Step 3: Write the script**

`scripts/dev/v252_move_styles.py`:

```python
"""v252 V252-7: move each component's styles into <base>.component.scss.

    python scripts/dev/v252_move_styles.py <path-or-glob>... [--dry-run]

Per styled @Component: the inline styles: text (or a styleUrl .css file) goes
to its own .component.scss, raw @media / transition: / token box-shadow
become the _breakpoints/_mixins mixins, and the component points styleUrl at
the new file. Refuses (exit 2, file untouched) what it cannot move without
changing a pixel. One-shot: deleted by V252-14.
"""
from __future__ import annotations

import argparse
import glob
import re
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import NamedTuple

from v252_style_inventory import inline_style_blocks, unescape_template

ROOT = Path(__file__).resolve().parents[2]
PRETTIER = ROOT / "frontend" / "node_modules" / "prettier" / "bin" / "prettier.cjs"

MEDIA_TO_MIXIN: dict[str, str] = {
    "(max-width: 639px)": "phone",
    "(min-width: 640px)": "tablet-up",
    "(max-width: 1023px)": "tablet-down",
    "(min-width: 1024px)": "desktop-up",
    "(pointer: coarse), (max-width: 1023px)": "touch",
    "(min-width: 1024px) and (pointer: fine)": "fine-desktop",
    "(max-width: 1439px)": "below-wide",
    "(min-width: 1440px)": "wide",
    "(max-width: 1919px)": "below-xl",
    "(min-width: 1920px)": "xl",
    "(hover: none)": "no-hover",
    "(min-width: 640px) and (max-width: 1023px)": "tablet-only",
    "(min-width: 640px) and (orientation: landscape)": "tablet-landscape",
    "(max-width: 720px)": "earnings-narrow",
    "(max-width: 640px)": "tape-narrow",
}
SHADOW_LEVELS = {"var(--shadow-overlay)": "overlay", "var(--panel-shadow)": "panel"}

_COMMENT = re.compile(r"(/\*.*?\*/)", re.S)
_MEDIA = re.compile(r"@media\s+([^{]+?)\s*\{")
_FEATURE = re.compile(r"\(\s*([\w-]+)\s*:\s*([^)]*?)\s*\)")
_END = r"\s*(?:;|(?=\}))"
_TRANSITION = re.compile(r"(?<![\w.#-])transition\s*:\s*([^;}]+?)" + _END)
_SHADOW = re.compile(r"(?<![\w.#-])box-shadow\s*:\s*([^;}]+?)" + _END)
_PLAIN = re.compile(r"^([\w-]+) var\(--transition\)$")
_COMPONENT = re.compile(r"@Component\(\s*\{")
_SELECTOR = re.compile(r"selector:\s*'([^']+)'")
_STYLE_URL = re.compile(r"styleUrl:\s*'(\./[^']+)'")


class Refused(ValueError):
    """A file the script will not move; the reason says what to do instead."""


class Move(NamedTuple):
    selector: str
    start: int
    end: int
    css: str
    old_css: Path | None


def normalise_media(query: str) -> str:
    query = _FEATURE.sub(lambda m: f"({m.group(1)}: {m.group(2)})", query)
    return re.sub(r"\s*,\s*", ", ", re.sub(r"\s+", " ", query)).strip()


def _media(match: re.Match) -> str:
    form = normalise_media(match.group(1))
    if form not in MEDIA_TO_MIXIN:
        raise Refused(f"no mixin for @media {form}: add one to _breakpoints.scss first")
    return f"@include {MEDIA_TO_MIXIN[form]} {{"


def _layers(value: str) -> list[str]:
    parts, depth, current = [], 0, ""
    for ch in value:
        depth += {"(": 1, ")": -1}.get(ch, 0)
        if ch == "," and depth == 0:
            parts, current = parts + [current.strip()], ""
        else:
            current += ch
    return parts + [current.strip()]


def _transition(match: re.Match) -> str:
    value = match.group(1).strip()
    if "!important" in value:
        raise Refused(f"transition: {value} is !important; only _motion.scss may write that")
    if value == "none":
        return "@include no-transition;"
    parts = _layers(value)
    plain = [_PLAIN.match(part) for part in parts]
    if all(plain):
        return f"@include transition({', '.join(m.group(1) for m in plain)});"
    return f"@include transition-list({', '.join(parts)});"


def _shadow(match: re.Match) -> str:
    value = match.group(1).strip()
    if value == "none" or all(re.search(r"\binset\b", layer) for layer in _layers(value)):
        return match.group(0)
    if value in SHADOW_LEVELS:
        return f"@include elevation({SHADOW_LEVELS[value]});"
    raise Refused(f"box-shadow: {value} casts elevation without a level; use a shadow token")


def convert_css(css: str) -> tuple[str, bool]:
    pieces = _COMMENT.split(css)
    for i in range(0, len(pieces), 2):
        pieces[i] = _SHADOW.sub(_shadow, _TRANSITION.sub(_transition, _MEDIA.sub(_media, pieces[i])))
    return "".join(pieces), any("@include" in piece for piece in pieces[::2])


def scss_name(ts_path: Path, selector: str, styled_count: int) -> Path:
    if styled_count == 1:
        return ts_path.with_name(f"{ts_path.stem}.component.scss")
    first = selector.split(",")[0].strip()
    short = re.sub(r"[^\w-]+", "-", first.removeprefix("sb-")).strip("-")
    if not short:
        raise Refused(f"cannot name a stylesheet for selector {selector!r}")
    return ts_path.with_name(f"{ts_path.stem}.{short}.component.scss")


def _regions(text: str) -> list[tuple[int, int]]:
    starts = [m.start() for m in _COMPONENT.finditer(text)] + [len(text)]
    return list(zip(starts, starts[1:]))


def _inline_move(region: str, offset: int, selector: str) -> Move | None:
    blocks = inline_style_blocks(region)
    if not blocks:
        return None
    block = blocks[0]
    if "${" in block.text:
        raise Refused("its styles interpolate TS (`${`); move it by hand (V252-8)")
    key = region.rfind("styles", 0, block.start)
    end = block.end + 1
    closing = re.match(r"[\s,]*\]", region[end:])
    if "[" in region[key:block.start] and closing:
        end += closing.end()
    return Move(selector, offset + key, offset + end, unescape_template(block.text), None)


def _url_move(ts_path: Path, region: str, offset: int, selector: str) -> Move | None:
    url = _STYLE_URL.search(region)
    if not url or not url.group(1).endswith(".css"):
        return None
    old = ts_path.parent / url.group(1)
    return Move(selector, offset + url.start(), offset + url.end(), old.read_text(encoding="utf-8"), old)


def _moves(ts_path: Path, text: str) -> tuple[list[Move], int]:
    if "styleUrls" in text:
        raise Refused("styleUrls (plural) is not used in this codebase; move it by hand")
    moves, styled = [], 0
    for a, b in _regions(text):
        region = text[a:b]
        found = _SELECTOR.search(region)
        selector = found.group(1) if found else ""
        move = _inline_move(region, a, selector) or _url_move(ts_path, region, a, selector)
        styled += bool(move or _STYLE_URL.search(region))
        if move:
            moves.append(move)
    return moves, styled


def _rename(old: Path, new: Path) -> None:
    done = subprocess.run(["git", "mv", str(old), str(new)], cwd=ROOT, capture_output=True)
    if done.returncode:
        old.rename(new)


def move_file(ts_path: Path, dry_run: bool = False) -> list[Path]:
    text = ts_path.read_text(encoding="utf-8")
    moves, styled = _moves(ts_path, text)
    planned = []
    for move in sorted(moves, key=lambda m: -m.start):
        target = scss_name(ts_path, move.selector, styled)
        body, used = convert_css(textwrap.dedent(move.css).strip("\n"))
        content = ("@use 'sb' as *;\n\n" if used else "") + body.strip() + "\n"
        text = text[:move.start] + f"styleUrl: './{target.name}'" + text[move.end:]
        planned.append((target, content, move.old_css))
    if not dry_run:
        for target, content, old in planned:
            if old:
                _rename(old, target)
            target.write_text(content, encoding="utf-8", newline="\n")
        if planned:
            ts_path.write_text(text, encoding="utf-8", newline="\n")
    return sorted(target for target, _, _ in planned)


def _format(paths: list[Path]) -> None:
    subprocess.run(["node", str(PRETTIER), "--write", *map(str, paths)], cwd=ROOT / "frontend", check=True)


def _expand(args: list[str]) -> list[Path]:
    paths = []
    for arg in args:
        paths += [Path(p) for p in sorted(glob.glob(arg, recursive=True))] if glob.has_magic(arg) else [Path(arg)]
    return [p.resolve() for p in paths if p.suffix == ".ts" and not p.name.endswith(".spec.ts")]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    written, refused = [], 0
    for ts_path in _expand(args.paths):
        try:
            out = move_file(ts_path, args.dry_run)
        except Refused as error:
            print(f"REFUSED {ts_path}: {error}")
            refused += 1
            continue
        for path in out:
            print(f"{'would write' if args.dry_run else 'wrote'} {path}")
        written += out
    if written and not args.dry_run:
        _format(written)
    return 2 if refused else 0


if __name__ == "__main__":
    sys.exit(main())
```

`styled` counts components with inline styles or any `styleUrl`, so a file moved in two passes still gets per-selector names.

- [ ] **Step 4: Run the tests and the complexity gate**

```bash
python scripts/dev/testrun.py file tests/dev/test_v252_move_styles.py
python scripts/dev/complexity_gate.py
```

Expected: PASS (all cases), and the gate reports no function at or above 15. `test_the_real_tree_refuses_only_the_interpolating_components` dry-runs every component in the tree: a refusal outside the 12 names a real form this script cannot move yet (a query with no mixin, a raw shadow, an `!important` transition). Stop with `BLOCKED: <file>: <reason>` rather than adding a mapping the index's Global Constraints do not list.

- [ ] **Step 5: Try it on one real file without writing**

Run: `python scripts/dev/v252_move_styles.py frontend/src/app/ui/form-controls.ts --dry-run`
Expected: exit 0 and three `would write …/frontend/src/app/ui/form-controls.<checkbox|select|text-input>.component.scss` lines, one per styled component (the batches in V252-9..V252-13 run it for real).

- [ ] **Step 6: Commit**

```bash
git add scripts/dev/v252_move_styles.py tests/dev/test_v252_move_styles.py
git commit -m "chore(v252): one-shot script moving component styles into .component.scss with the mixins (V252-7)"
```

### Task V252-8: Hand-move the 12 interpolating components

**Model:** sonnet — a scripted substitution plus host bindings and spec rewrites, every string given; the move itself is V252-7's script.

**Files:**
- Modify: `frontend/src/app/ui/bar-list.ts`, `frontend/src/app/ui/chart-tooltip.ts`, `frontend/src/app/ui/dot-plot.ts`, `frontend/src/app/ui/gauge.ts`, `frontend/src/app/ui/histogram.ts`, `frontend/src/app/ui/line-chart.ts`, `frontend/src/app/ui/market-value.ts`, `frontend/src/app/ui/position-price.ts`, `frontend/src/app/ui/share-bar.ts`, `frontend/src/app/ui/sparkline.ts`, `frontend/src/app/ui/strip-plot.ts`, `frontend/src/app/ui/waterfall.ts`
- Create: `frontend/src/app/ui/bar-list.component.scss`, `frontend/src/app/ui/chart-tooltip.component.scss`, `frontend/src/app/ui/dot-plot.component.scss`, `frontend/src/app/ui/gauge.component.scss`, `frontend/src/app/ui/histogram.component.scss`, `frontend/src/app/ui/line-chart.component.scss`, `frontend/src/app/ui/market-value.component.scss`, `frontend/src/app/ui/share-bar.component.scss`, `frontend/src/app/ui/sparkline.component.scss`, `frontend/src/app/ui/strip-plot.component.scss`, `frontend/src/app/ui/waterfall.component.scss`, `frontend/src/app/ui/position-price.position-price.component.scss`, `frontend/src/app/ui/position-price.position-figure.component.scss` (written by the script)
- Modify: `frontend/src/app/ui/bar-list.spec.ts`, `frontend/src/app/ui/gauge.spec.ts`, `frontend/src/app/ui/histogram.spec.ts`, `frontend/src/app/ui/line-chart.spec.ts`, `frontend/src/app/ui/share-bar.spec.ts`, `frontend/src/app/ui/sparkline.spec.ts`, `frontend/src/app/ui/strip-plot.spec.ts`, `frontend/src/app/ui/waterfall.spec.ts`, `frontend/src/app/ui/vertical-centre.spec.ts`, `frontend/src/app/ui/radius.spec.ts`, `frontend/src/app/ui/type-gates.spec.ts`

**Interfaces:**
- Consumes: V252-7 CLI and `inline_style_blocks`; V252-5 `componentCss`, `ruleBody`; `SVG_CHART_TOKENS` (`ui/chart/chart-theme.ts:230`), `CHART_CHROME` (`ui/chart/chart-frame.ts:32`).
- Produces: host bindings `--chart-stroke-w` (`SVG_CHART_TOKENS.strokeWidth`), `--chart-stroke-thin` (`.strokeWidthThin`), `--chart-bar-gap` (`.barGap`), unitless numbers on the component host. No other task consumes them.

Index Handoff 1 is applied as follows. A string constant (`var(${SVG_CHART_TOKENS.pos})`) becomes the custom property it names (`var(--pos)`), read from the two TS files so nothing is copied by hand. `${BREAKPOINTS.sm - 1}px` becomes `639px`, which the script then turns into `@include phone`. The three numeric constants have no TS consumer besides these styles, which is the case where the Handoff allows a `_tokens.scss` token. They still become host bindings: `chart-theme.spec.ts:337-339` pins them as numbers, a host binding keeps `SVG_CHART_TOKENS` the one source with no new token and no `resolved_tokens.json` change, and D4 holds (`calc(var(--chart-stroke-thin) * 1px)` is `1px`). The specs that asserted the interpolated source now assert the compiled CSS against the constants' values (`` `var(${SVG_CHART_TOKENS.pos})` `` evaluates to `var(--pos)` in the spec), so a token edit still fails until the stylesheet follows. "Declares no `var(--pos)` of its own" cannot hold once the stylesheet writes the name, so those negative cases go.

- [ ] **Step 1: Rewrite the specs against the compiled CSS (failing)**

Add `import { componentCss, ruleBody } from './testing/component-css';` to each spec below, plus `SVG_CHART_TOKENS` / `CHART_CHROME` imports where it uses them and lacks them. Keep every case that reads the template or renders.

`bar-list.spec.ts` — below `BAR_SOURCE` add `const BAR_CSS = componentCss('app/ui/bar-list.ts');` and `const bar = (selector: string) => ruleBody(BAR_CSS, selector);`; the three narrow-container cases and the token describe become:

```ts
  it('is its own size container and can shrink inside a grid', () => {
    expect(bar(':host')).toBe('display: block; min-width: 0; container: bar-list/inline-size;');
  });

  it('drops to two lines -- label, value and n, then the bar -- in a narrow box', () => {
    expect(BAR_CSS).toMatch(/@container bar-list \(max-width: 26rem\)/);
    expect(bar('li')).toContain("grid-template-columns: minmax(0, 1fr) auto auto; grid-template-areas: 'label value n' 'track track track';");
    for (const area of ['label', 'track', 'value', 'n']) expect(bar(`.${area}`)).toContain(`grid-area: ${area};`);
  });

  it('no longer squeezes fixed tracks by viewport width', () => {
    expect(BAR_CSS).not.toMatch(/@media/);
  });
```

```ts
describe('BarList reads SVG_CHART_TOKENS (v246 §A3; v252: as the names they hold)', () => {
  it('binds the thin stroke from the tokens onto its host', () => {
    expect(BAR_SOURCE).toMatch(/import \{[^}]*SVG_CHART_TOKENS[^}]*\} from '\.\/chart\/chart-theme'/);
    expect(BAR_SOURCE).toMatch(/'\[style\.--chart-stroke-thin\]':\s*'chartStrokeThin'/);
    expect(BAR_SOURCE).toMatch(/chartStrokeThin\s*=\s*SVG_CHART_TOKENS\.strokeWidthThin/);
  });

  it('takes tones, the zero axis, the reference line and labels from the tokens', () => {
    expect(bar(".fill[data-tone='pos']")).toBe(`background: var(${SVG_CHART_TOKENS.pos});`);
    expect(bar(".fill[data-tone='neg']")).toBe(`background: var(${SVG_CHART_TOKENS.neg});`);
    expect(bar(".fill[data-tone='above']")).toBe(`background: var(${SVG_CHART_TOKENS.line});`);
    expect(bar('.axis')).toContain(`border-left: calc(var(--chart-stroke-thin) * 1px) solid var(${CHART_CHROME.axis});`);
    expect(bar('.ref')).toContain(`border-left: calc(var(--chart-stroke-thin) * 1px) dashed var(${SVG_CHART_TOKENS.crosshair});`);
    expect(bar('.label')).toContain(`color: var(${SVG_CHART_TOKENS.axisText}); font-size: var(${SVG_CHART_TOKENS.labelSize});`);
    expect(BAR_CSS).not.toMatch(/border-left:\s*1px/);
  });
});
```

`gauge.spec.ts` — the token describe becomes:

```ts
describe('Gauge reads SVG_CHART_TOKENS (v246 §A3; v252: as the names they hold)', () => {
  const css = componentCss('app/ui/gauge.ts');

  it('draws the track, the needle and the over-limit state in the shared inks', () => {
    expect(ruleBody(css, '.track')).toBe(`stroke: var(${SVG_CHART_TOKENS.grid});`);
    expect(ruleBody(css, '.needle')).toBe(`stroke: var(${SVG_CHART_TOKENS.line});`);
    expect(ruleBody(css, '.over .needle')).toBe(`stroke: var(${SVG_CHART_TOKENS.neg});`);
    expect(ruleBody(css, '.over .readout')).toBe(`color: var(${SVG_CHART_TOKENS.neg});`);
  });
});
```

`histogram.spec.ts` — in `histogram label overflow`, `const css = readFileSync(…histogram.ts…)` becomes `const label = ruleBody(componentCss('app/ui/histogram.ts'), '.label');`, the case keeps its first four comment lines (drop the three about `${CHART_CHROME.*}` braces) and asserts `expect(label).toMatch(/min-width:\s*0/)`, `/text-overflow:\s*ellipsis/`, `/overflow:\s*hidden/`. The containment case asserts `expect(ruleBody(componentCss('app/ui/histogram.ts'), ':host')).toBe('display: block; min-width: 0;')`. The token describe becomes:

```ts
describe('Histogram reads SVG_CHART_TOKENS (v246 §A3; v252: as the names they hold)', () => {
  const src = readFileSync(join(process.cwd(), 'src/app/ui/histogram.ts'), 'utf8');
  const css = componentCss('app/ui/histogram.ts');

  it('binds the bar gap and the thin stroke from the tokens onto its host', () => {
    expect(src).toMatch(/import \{[^}]*SVG_CHART_TOKENS[^}]*\} from '\.\/chart\/chart-theme'/);
    expect(src).toMatch(/'\[style\.--chart-bar-gap\]':\s*'chartBarGap'/);
    expect(src).toMatch(/'\[style\.--chart-stroke-thin\]':\s*'chartStrokeThin'/);
    expect(css).not.toMatch(/gap: 2px|border-left: 1px/);
  });

  it('colours gains and losses, rounds bars and spaces them from the tokens', () => {
    expect(ruleBody(css, '.fill')).toContain(`background: var(${SVG_CHART_TOKENS.pos}); border-radius: var(${SVG_CHART_TOKENS.barRadius});`);
    expect(ruleBody(css, '.fill.negative')).toBe(`background: var(${SVG_CHART_TOKENS.neg});`);
    expect(ruleBody(css, 'ul')).toBe('display: grid; gap: calc(var(--chart-bar-gap) * 1px); list-style: none;');
  });

  it('writes bin labels in the axis-text ink at the label size', () => {
    expect(ruleBody(css, '.label')).toContain(`color: var(${SVG_CHART_TOKENS.axisText}); font-size: var(${SVG_CHART_TOKENS.labelSize});`);
  });
});
```

`line-chart.spec.ts` — the case `takes stroke widths and line inks from the shared tokens` becomes:

```ts
  it('takes stroke widths and line inks from the shared tokens', () => {
    const css = componentCss('app/ui/line-chart.ts');
    expect(src).toMatch(/import \{[^}]*SVG_CHART_TOKENS[^}]*\} from '\.\/chart\/chart-theme'/);
    expect(src).toMatch(/'\[style\.--chart-stroke-w\]':\s*'chartStrokeW'/);
    expect(src).toMatch(/'\[style\.--chart-stroke-thin\]':\s*'chartStrokeThin'/);
    expect(ruleBody(css, 'path.series')).toContain('stroke-width: var(--chart-stroke-w);');
    expect(ruleBody(css, 'line.zero')).toContain(`stroke: var(${CHART_CHROME.axis}); stroke-width: var(--chart-stroke-thin);`);
    expect(css).toContain(`stroke: var(${SVG_CHART_TOKENS.crosshair});`);
    expect(css).not.toMatch(/stroke-width:\s*[\d.]/);
  });
```

`sparkline.spec.ts` — its token case becomes:

```ts
  it('takes its stroke width and gain/loss inks from the shared tokens', () => {
    const css = componentCss('app/ui/sparkline.ts');
    expect(src).toMatch(/import \{[^}]*SVG_CHART_TOKENS[^}]*\} from '\.\/chart\/chart-theme'/);
    expect(src).toMatch(/'\[style\.--chart-stroke-thin\]':\s*'chartStrokeThin'/);
    expect(css).toContain('stroke-width: var(--chart-stroke-thin);');
    expect(ruleBody(css, '.pos')).toBe(`stroke: var(${SVG_CHART_TOKENS.pos});`);
    expect(ruleBody(css, '.neg')).toBe(`stroke: var(${SVG_CHART_TOKENS.neg});`);
    expect(css).not.toMatch(/stroke-width:\s*[\d.]/);
  });
```

`share-bar.spec.ts` — the containment and token describes become:

```ts
describe('ShareBar containment (v179 §3.3)', () => {
  const css = componentCss('app/ui/share-bar.ts');

  it('has a host that can shrink inside a grid track', () => {
    expect(ruleBody(css, ':host')).toBe('display: block; min-width: 0;');
  });

  it('lets a long legend item break instead of pushing the page wide', () => {
    expect(ruleBody(css, '.legend li')).toMatch(/min-width: 0;.*flex-wrap: wrap;/);
    expect(ruleBody(css, '.legend li span:not(.key)')).toBe('overflow-wrap: anywhere;');
  });
});

describe('ShareBar reads SVG_CHART_TOKENS (v246 §A3; v252: as the names they hold)', () => {
  const src = readFileSync(join(process.cwd(), 'src/app/ui/share-bar.ts'), 'utf8');
  const css = componentCss('app/ui/share-bar.ts');

  it('binds the segment gap from the tokens onto its host', () => {
    expect(src).toMatch(/import \{[^}]*SVG_CHART_TOKENS[^}]*\} from '\.\/chart\/chart-theme'/);
    expect(src).toMatch(/'\[style\.--chart-bar-gap\]':\s*'chartBarGap'/);
    expect(css).not.toContain('gap: 2px');
  });

  it('takes the tones, the segment gap and the radius from the tokens', () => {
    expect(ruleBody(css, "[data-tone='pos']")).toBe(`background: var(${SVG_CHART_TOKENS.pos});`);
    expect(ruleBody(css, "[data-tone='neg']")).toBe(`background: var(${SVG_CHART_TOKENS.neg});`);
    expect(ruleBody(css, "[data-tone='accent']")).toBe(`background: var(${SVG_CHART_TOKENS.line});`);
    expect(ruleBody(css, '.track')).toContain(`gap: calc(var(--chart-bar-gap) * 1px); height: 14px; background: var(--bg); border-radius: var(${SVG_CHART_TOKENS.barRadius});`);
  });
});
```

`strip-plot.spec.ts` and `waterfall.spec.ts` — each case reading `src` for style text reads `const css = componentCss('app/ui/<name>.ts');` instead: strip-plot asserts `not.toMatch(/font-size:\s*11px/)`, `ruleBody(css, '.label')` and `ruleBody(css, '.sub')` each `toContain('font-size: var(--text-micro);')`; waterfall asserts `ruleBody(css, 'svg')` is `'display: block; overflow: hidden;'`, `ruleBody(css, ':host')` is `'display: block; min-width: 0;'`, `not.toMatch(/font-size:\s*11px/)`, and `ruleBody(css, '.label')` / `ruleBody(css, '.value')` each `toContain('font-size: var(--text-micro);')`.

`vertical-centre.spec.ts`: `rule(read('src/app/ui/sparkline.ts'), ':host')` becomes `rule(componentCss('app/ui/sparkline.ts'), ':host')`.
`radius.spec.ts` `PILLS`: `['app/ui/chart-tooltip.ts', '.swatch']` becomes `['app/ui/chart-tooltip.component.scss', '.swatch']` (`styleRules` compiles a `.scss` name).
`type-gates.spec.ts`: `INTERPOLATED` becomes `[]` with the comment `/* v252 V252-8 moved the last interpolating component; none is left. */`, and the case title becomes `'pins that no style rule interpolates, read raw'`.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/bar-list.spec.ts --include src/app/ui/sparkline.spec.ts --include src/app/ui/type-gates.spec.ts`
Expected: FAIL — `componentCss` refuses the interpolating literals, and the host bindings are missing.

- [ ] **Step 2: Bind the numeric tokens onto the hosts**

Add each binding to the `@Component` metadata (after `changeDetection: …,`; `bar-list.ts` is one line, so insert `host:{'[style.--chart-stroke-thin]':'chartStrokeThin'},` after `changeDetection:ChangeDetectionStrategy.OnPush,`) and the field as the first member of the class:

| File | `host:` entries | Class fields |
|---|---|---|
| `bar-list.ts` | `'[style.--chart-stroke-thin]': 'chartStrokeThin'` | `protected readonly chartStrokeThin = SVG_CHART_TOKENS.strokeWidthThin;` |
| `histogram.ts` | `'[style.--chart-stroke-thin]': 'chartStrokeThin', '[style.--chart-bar-gap]': 'chartBarGap'` | `chartStrokeThin` as above; `protected readonly chartBarGap = SVG_CHART_TOKENS.barGap;` |
| `line-chart.ts` | `'[style.--chart-stroke-w]': 'chartStrokeW', '[style.--chart-stroke-thin]': 'chartStrokeThin'` | `protected readonly chartStrokeW = SVG_CHART_TOKENS.strokeWidth;`; `chartStrokeThin` as above |
| `sparkline.ts` | `'[style.--chart-stroke-thin]': 'chartStrokeThin'` | `chartStrokeThin` as above |
| `share-bar.ts` | `'[style.--chart-bar-gap]': 'chartBarGap'` | `chartBarGap` as above |

None of the five declares `host:` today.

- [ ] **Step 3: Resolve the interpolations**

Save as `logs/v252/deinterpolate.py` (a one-off, never committed) and run `python logs/v252/deinterpolate.py`:

```python
"""v252 V252-8: resolve the TS interpolations inside 12 components' styles. One-off, never committed."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "dev"))
from v252_style_inventory import inline_style_blocks  # noqa: E402

UI = ROOT / "frontend" / "src" / "app" / "ui"
FILES = ["bar-list", "chart-tooltip", "dot-plot", "gauge", "histogram", "line-chart", "market-value",
         "position-price", "share-bar", "sparkline", "strip-plot", "waterfall"]
NUMERIC = {"strokeWidth": "--chart-stroke-w", "strokeWidthThin": "--chart-stroke-thin", "barGap": "--chart-bar-gap"}
EXPR = re.compile(r"\$\{(CHART_CHROME|SVG_CHART_TOKENS)\.(\w+)\}(px)?|\$\{BREAKPOINTS\.sm - 1\}")


def constants(path: Path, name: str) -> dict[str, str]:
    body = re.search(rf"{name}\s*=\s*\{{(.*?)\}}\s*as const", path.read_text(encoding="utf-8"), re.S).group(1)
    return dict(re.findall(r"(\w+):\s*'(--[\w-]+)'", body))


CHROME = constants(UI / "chart" / "chart-frame.ts", "CHART_CHROME")
SVG = constants(UI / "chart" / "chart-theme.ts", "SVG_CHART_TOKENS")
for key, ref in re.findall(r"(\w+):\s*CHART_CHROME\.(\w+)", (UI / "chart" / "chart-theme.ts").read_text(encoding="utf-8")):
    SVG[key] = CHROME[ref]


def resolve(match: re.Match) -> str:
    family, key, px = match.group(1), match.group(2), match.group(3) or ""
    if family is None:
        return "639"  # BREAKPOINTS.sm - 1; the move script turns the query into @include phone
    if key in NUMERIC:
        return f"calc(var({NUMERIC[key]}) * 1px)" if px else f"var({NUMERIC[key]})"
    return (CHROME if family == "CHART_CHROME" else SVG)[key] + px


for name in FILES:
    path = UI / f"{name}.ts"
    text = path.read_text(encoding="utf-8")
    for block in reversed(inline_style_blocks(text)):
        styles = EXPR.sub(resolve, text[block.start:block.end])
        if "${" in styles:
            sys.exit(f"{path}: an interpolation is left in its styles")
        text = text[:block.start] + styles + text[block.end:]
    path.write_text(text, encoding="utf-8", newline="\n")
    print("resolved", path.relative_to(ROOT))
```

Expected: 12 `resolved` lines; `git diff --stat` shows only the 12 `.ts` files.

- [ ] **Step 4: Move them with the script and drop the imports left unused**

```bash
python scripts/dev/v252_move_styles.py frontend/src/app/ui/{bar-list,chart-tooltip,dot-plot,gauge,histogram,line-chart,market-value,position-price,share-bar,sparkline,strip-plot,waterfall}.ts
```

Expected: exit 0, 13 `wrote` lines (`position-price.ts` styles two components). Then remove the imports nothing reads any more: `CHART_CHROME` from `bar-list`, `chart-tooltip`, `dot-plot`, `line-chart` (keep its `token`), `strip-plot`, `waterfall`; `SVG_CHART_TOKENS` from `gauge`; `BREAKPOINTS` from `market-value` and `position-price`. Check: `git grep -c -E "CHART_CHROME|SVG_CHART_TOKENS|BREAKPOINTS" -- 'frontend/src/app/ui/*.ts' ':!*.spec.ts'` shows none of the 12 holding a name only in its import (a mention inside a comment, as in `bar-list.ts`'s, is fine).

- [ ] **Step 5: Run the specs, the gates and the build**

```bash
node frontend/scripts/ng-test.mjs frontend \
  --include src/app/ui/bar-list.spec.ts --include src/app/ui/gauge.spec.ts --include src/app/ui/histogram.spec.ts \
  --include src/app/ui/line-chart.spec.ts --include src/app/ui/sparkline.spec.ts --include src/app/ui/share-bar.spec.ts \
  --include src/app/ui/strip-plot.spec.ts --include src/app/ui/waterfall.spec.ts --include src/app/ui/vertical-centre.spec.ts \
  --include src/app/ui/radius.spec.ts --include src/app/ui/type-gates.spec.ts --include src/app/ui/money-colour.spec.ts \
  --include src/app/ui/hit-area.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/primitives.spec.ts \
  --include src/app/ui/chart/chart-theme.spec.ts --include src/app/ui/spacing.spec.ts --include src/app/ui/breakpoint-guard.spec.ts
python scripts/dev/testrun.py file tests/dev/test_v252_move_styles.py
npm --prefix frontend run build > logs/v252/build-v8.txt 2>&1; echo "build exit $?"
```

Expected: PASS, 0 failed; the move-script test now finds no refusal at all; build exit 0. `spacing.spec.ts` sees `--chart-*` defined through the `[style.--…]` host bindings (its `definedTokens` reads those). If Sass writes a value differently from a string above (it normalises `minmax(0,1fr)` to `minmax(0, 1fr)` and quotes to `'` through `ruleBody`), print `componentCss('app/ui/<name>.ts')` once and correct the expected text to Sass's form; never weaken a case to `toContain` a fragment.

- [ ] **Step 6: Commit**

One commit, so the moved components and the specs that read them are never apart:

```bash
git add frontend/src/app/ui/{bar-list,chart-tooltip,dot-plot,gauge,histogram,line-chart,market-value,position-price,share-bar,sparkline,strip-plot,waterfall}.ts frontend/src/app/ui/*.component.scss   frontend/src/app/ui/{bar-list,gauge,histogram,line-chart,share-bar,sparkline,strip-plot,waterfall,vertical-centre,radius,type-gates}.spec.ts
git commit -m "refactor(v252): the 12 interpolating components move to .component.scss, numeric chart tokens bound on the host, specs read compiled CSS (V252-8)"
```

`logs/v252/deinterpolate.py` stays uncommitted.

