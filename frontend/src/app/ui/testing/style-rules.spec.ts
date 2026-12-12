import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { reducedMotionBlock, styleRules } from './style-rules';

describe('styleRules (v240)', () => {
  it('reads a .css file whole, including the rules inside @media', () => {
    const css = '.a { color: red; }\n@media (max-width: 639px) {\n  .b { gap: 0; }\n}\n';
    expect(styleRules('app/shell/x.css', css)).toEqual([
      { selector: '.a', body: 'color: red;' },
      { selector: '.b', body: 'gap: 0;' },
    ]);
  });

  it('reads nothing from a .ts file, even one still declaring styles: (rule 4 fails that file)', () => {
    expect(styleRules('app/ui/x.ts', '@Component({ selector: "sb-x", styles: `.a { x: 1; }` })')).toEqual([]);
    expect(styleRules('app/ui/x.ts', 'export const f = () => { return { a: 1 }; };')).toEqual([]);
  });

  it('returns nothing for .html, even when it holds an inline <style>', () => {
    expect(styleRules('index.html', '<style>html, body { background: red; }</style>')).toEqual([]);
  });

  it('strips comments before reading rules', () => {
    const css = '/* .ghost { a: b; } */\n.real { c: d; } // .line { e: f; }\n';
    expect(styleRules('styles.css', css)).toEqual([{ selector: '.real', body: 'c: d;' }]);
  });

  it('joins a selector list broken over lines, and drops a stray line above the selector', () => {
    expect(styleRules('a.css', '.a,\n  .b {\n  c: d;\n}')).toEqual([{ selector: '.a, .b', body: 'c: d;' }]);
    expect(styleRules('a.css', 'stray words\n.a { b: c; }')).toEqual([{ selector: '.a', body: 'b: c;' }]);
  });

  it("reads a real component: button.component.scss's :host rule", () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/button.component.scss'), 'utf8');
    const host = styleRules('app/ui/button.component.scss', source).find((rule) => rule.selector === ':host');
    expect(host?.body).toContain('border-radius: var(--panel-inner-radius);');
  });

  it("reads button.component.scss's rules", () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/button.component.scss'), 'utf8');
    const selectors = styleRules('app/ui/button.component.scss', source).map((rule) => rule.selector);
    expect(selectors).toContain(':host(.danger-icon)');
    expect(selectors).toContain(':host(.chip)');
    expect(selectors).toContain(':host(.segment)');
    expect(selectors).toContain(':host(.link)');
  });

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
});

describe('reducedMotionBlock (v253 §1)', () => {
  it('returns the body of the one block, comments stripped', () => {
    const css = `.a { b: c; }
@media (prefers-reduced-motion: reduce) {
  /* why */
  :root .x { animation: none; }
}
.d { e: f; }`;
    expect(reducedMotionBlock(css).replace(/\s+/g, ' ').trim()).toBe(':root .x { animation: none; }');
  });

  it('reads nested braces to the matching close', () => {
    const css = '@media (prefers-reduced-motion: reduce) { :root .x { a: b; } :root .y { c: d; } }';
    expect(reducedMotionBlock(css)).toContain(':root .y { c: d; }');
  });

  it('accepts tight spacing', () => {
    expect(reducedMotionBlock('@media (prefers-reduced-motion:reduce){:root .x{a:b}}')).toBe(':root .x{a:b}');
  });

  // Merged (v268) from "throws on none", "ignores a block that only a comment names" and
  // "throws on an unclosed block".
  it.each([
    { case: 'throws on none', css: '.a { b: c; }', error: /exactly one.*found 0/ },
    { case: 'ignores a block that only a comment names', css: '/* @media (prefers-reduced-motion: reduce) { } */', error: /found 0/ },
    { case: 'throws on an unclosed block', css: '@media (prefers-reduced-motion: reduce) { :root .x { a: b; }', error: /unclosed/ },
  ])('rejects a stylesheet without one closed block: $case', ({ css, error }) => {
    expect(() => reducedMotionBlock(css)).toThrow(error);
  });

  it('throws on two', () => {
    const one = '@media (prefers-reduced-motion: reduce) { :root .x { a: b; } }';
    expect(() => reducedMotionBlock(`${one}
${one}`)).toThrow(/found 2/);
  });

});
