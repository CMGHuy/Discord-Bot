import { existsSync } from 'node:fs';
import { join, posix } from 'node:path';

import { describe, expect, it } from 'vitest';

import { allSources, allStyleSources } from './testing/all-sources';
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

  it('lets whichever comment opens first win, so a /* inside a // comment hides no code', () => {
    const query = '@media (max-width: 639px) { .a { x: 1; } }';
    expect(rawMediaPx(X, `// see ui/*.ts\n${query}\n/* end */`)).toEqual([`${X}:2`]);
    expect(rawMediaPx(X, `.b { y: 1; }// see ui/*.ts\n${query}\n/* end */`)).toEqual([`${X}:2`]);
    expect(rawMediaPx(X, `/* // open\n ${query} */\n${query}`)).toEqual([`${X}:3`]);
  });
});

describe('rule 2: transition: is written by the mixins', () => {
  it('flags a hand-written transition, passes the mixin, a .transition selector and a home', () => {
    expect(rawTransitions(X, '.a {\n  transition: opacity var(--transition);\n}')).toEqual([`${X}:2`]);
    expect(rawTransitions(X, "@use 'sb' as *;\n.a { @include transition(opacity); }\n.transition:hover { x: 1; }")).toEqual([]);
    expect(rawTransitions('styles/_motion.scss', '@media (prefers-reduced-motion: reduce) {\n  :root sb-shell .shell { transition: none !important; }\n}')).toEqual([]);
    expect(rawShadows('styles/_motion.scss', 'tr.att > td:first-child { box-shadow: inset 3px 0 0 var(--att-color); }')).toEqual([]);
    expect(rawShadows('styles/_motion.scss', '@keyframes x { from { box-shadow: 0 0 0 4px var(--accent); } }')).toEqual(['styles/_motion.scss:1']);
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

  it('flags a cast layer beside an inset one', () => {
    expect(rawShadows(X, '.a { box-shadow: inset 0 0 0 1px red, 0 1px 2px black; }')).toEqual([`${X}:1`]);
  });
});

describe('rule 4: no component declares inline styles:', () => {
  it('flags a styles: literal or array, passes a styleUrl and any non-.ts file', () => {
    expect(inlineStyles('app/ui/a.ts', "@Component({\n  selector: 'sb-a',\n  styles: `.a { x: 1; }`,\n})")).toEqual(['app/ui/a.ts:3']);
    expect(inlineStyles('app/ui/a.ts', '@Component({ styles: [`.a {}`] })')).toEqual(['app/ui/a.ts:1']);
    expect(inlineStyles('app/ui/a.ts', "@Component({ styles: ['.a { x: 1 }'] })")).toEqual(['app/ui/a.ts:1']);
    expect(inlineStyles('app/ui/a.ts', '@Component({\n  styles: ".a { x: 1 }",\n})')).toEqual(['app/ui/a.ts:2']);
    expect(inlineStyles('app/ui/a.ts', "@Component({ selector: 'sb-a', styleUrl: './a.component.scss' })")).toEqual([]);
    expect(inlineStyles(X, 'styles: `x`')).toEqual([]);
  });

  it('is not blinded by a /* inside a string literal, so a later styles: is still flagged', () => {
    const decl = "@Component({ styles: `.a {}` })";
    expect(inlineStyles('app/ui/a.ts', `const accept = 'image/*';\n${decl}`)).toEqual(['app/ui/a.ts:2']);
    expect(inlineStyles('app/ui/a.ts', `const a = "x/*";\n@Component({ styles: ['.a {}'] })\n// */`)).toEqual(['app/ui/a.ts:2']);
    expect(inlineStyles('app/ui/a.ts', `const t = '/*';\n@Component({ styles: ".a {}" })`)).toEqual(['app/ui/a.ts:2']);
  });

  it('still ignores a styles: written inside a comment', () => {
    expect(inlineStyles('app/ui/a.ts', "// don't use styles: `x`\n/* it's styles: `y` */\nconst a = 1;")).toEqual([]);
  });
});

describe('rule 5: the two partials Python reads stay CSS-only', () => {
  it('flags //, $, @include, & and a rule nested in a rule', () => {
    const scss = ':root {\n  --a: 1; // note\n  --b: $x;\n  @include y;\n  .c { --d: 2; }\n  &:hover { --e: 3; }\n}';
    expect(cssOnlyViolations('styles/_tokens.scss', scss)).toEqual([2, 3, 4, 5, 6].map((n) => `styles/_tokens.scss:${n}`));
  });

  it('flags a // glued to a semicolon or a brace', () => {
    const scss = ':root {// note\n  --a: 1;// note\n}';
    expect(cssOnlyViolations('styles/_tokens.scss', scss)).toEqual([1, 2].map((n) => `styles/_tokens.scss:${n}`));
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

/** 80% of the 177 styleUrl components counted when rule 4 landed (V252-14). */
const MIN_STYLE_URLS = 141;

describe('v252 §1.5 rule 4 over the tree: every component styles itself through a .component.scss', () => {
  const SOURCES = allSources().filter(({ name }) => name.endsWith('.ts'));
  const URLS = SOURCES.flatMap(({ name, source }) =>
    [...source.matchAll(/styleUrl:\s*'([^']+)'/g)].map(([, url]) => ({ name, url })));

  it('no .ts under src/ declares inline styles:', () => {
    expect(SOURCES.flatMap(({ name, source }) => inlineStyles(name, source))).toEqual([]);
  });

  it(`every styleUrl names an existing <base>[.<selector>].component.scss beside its .ts (at least ${MIN_STYLE_URLS})`, () => {
    expect(URLS.length).toBeGreaterThanOrEqual(MIN_STYLE_URLS);
    const wrong = URLS.filter(({ name, url }) => {
      const base = posix.basename(name, '.ts');
      const named = url.startsWith(`./${base}.`) && /^\.\/[\w.-]+\.component\.scss$/.test(url);
      return !named || !existsSync(join(process.cwd(), 'src', posix.dirname(name), url));
    });
    expect(wrong).toEqual([]);
  });
});
