import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { CHART_CHROME } from '../chart/chart-frame';
import { styleRules, withChartTokens } from './style-rules';

describe('styleRules (v240)', () => {
  it('reads a .css file whole, including the rules inside @media', () => {
    const css = '.a { color: red; }\n@media (max-width: 639px) {\n  .b { gap: 0; }\n}\n';
    expect(styleRules('app/shell/x.css', css)).toEqual([
      { selector: '.a', body: 'color: red;' },
      { selector: '.b', body: 'gap: 0;' },
    ]);
  });

  it("reads a .ts file's styles: literal and never its code or template", () => {
    const ts = [
      'export class X {',
      '  run() { if (this.ok) { this.go(); } }',
      '}',
      '@Component({ selector: "sb-x", template: `<p class="a">{{ v }}</p>`, styles: `',
      '    :host { display: block; }',
      '    .a { color: var(--text); }',
      '  `})',
    ].join('\n');
    expect(styleRules('app/ui/x.ts', ts)).toEqual([
      { selector: ':host', body: 'display: block;' },
      { selector: '.a', body: 'color: var(--text);' },
    ]);
  });

  it('reads every literal of a styles: array', () => {
    const ts = '@Component({ styles: [`.a { x: 1; }`, `\n  .b { y: 2; }\n`] })';
    expect(styleRules('app/ui/x.ts', ts)).toEqual([
      { selector: '.a', body: 'x: 1;' },
      { selector: '.b', body: 'y: 2;' },
    ]);
  });

  it('returns nothing for a .ts file without styles:', () => {
    expect(styleRules('app/ui/x.ts', 'export const f = () => { return { a: 1 }; };')).toEqual([]);
  });

  it('returns nothing for .html, even when it holds an inline <style>', () => {
    expect(styleRules('index.html', '<style>html, body { background: red; }</style>')).toEqual([]);
  });

  it('strips comments before reading rules', () => {
    const css = '/* .ghost { a: b; } */\n.real { c: d; } // .line { e: f; }\n';
    expect(styleRules('styles.css', css)).toEqual([{ selector: '.real', body: 'c: d;' }]);
  });

  it('neutralises an interpolation so its braces do not split a rule', () => {
    const ts = 'styles:`.label{color:var(${CHART.tick});font-size:12px}.n{gap:0}`';
    expect(styleRules('app/ui/x.ts', ts)).toEqual([
      { selector: '.label', body: 'color:var(__expr__);font-size:12px' },
      { selector: '.n', body: 'gap:0' },
    ]);
  });

  it('joins a selector list broken over lines, and drops a stray line above the selector', () => {
    expect(styleRules('a.css', '.a,\n  .b {\n  c: d;\n}')).toEqual([{ selector: '.a, .b', body: 'c: d;' }]);
    expect(styleRules('a.css', 'stray words\n.a { b: c; }')).toEqual([{ selector: '.a', body: 'b: c;' }]);
  });

  it("reads a real component: button.component.scss's :host rule", () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/button.component.scss'), 'utf8');
    const host = styleRules('app/ui/button.component.scss', source).find((rule) => rule.selector === ':host');
    expect(host?.body).toContain('border-radius: var(--control-radius);');
  });

  it('reads past an escaped backtick that a comment quotes inside the literal', () => {
    const ts = 'styles: `\n  /* the \\`icon\\` variant */\n  .a { x: 1; }\n  .b { y: 2; }\n`, x = `.ghost { z: 3; }`';
    expect(styleRules('app/ui/x.ts', ts)).toEqual([
      { selector: '.a', body: 'x: 1;' },
      { selector: '.b', body: 'y: 2;' },
    ]);
  });

  it("reads button.component.scss's rules after its escaped-backtick comments", () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/button.component.scss'), 'utf8');
    const selectors = styleRules('app/ui/button.component.scss', source).map((rule) => rule.selector);
    expect(selectors).toContain(':host(.danger-icon)');
    expect(selectors).toContain(':host(.chip)');
    expect(selectors).toContain(':host(.segment)');
    expect(selectors).toContain(':host(.link)');
  });

  it('resolves chart token names and numeric values before parsing', () => {
    const ts = 'styles:`.label{color:var(${CHART_CHROME.tickColour});font-size:var(${CHART_CHROME.tickSize})}`';
    expect(styleRules('app/ui/x.ts', withChartTokens(ts))).toEqual([
      { selector: '.label', body: `color:var(${CHART_CHROME.tickColour});font-size:var(${CHART_CHROME.tickSize})` },
    ]);
    const svg = 'styles:`.gain{stroke:var(${SVG_CHART_TOKENS.pos});stroke-width:${SVG_CHART_TOKENS.strokeWidthThin}}`';
    expect(styleRules('app/ui/x.ts', withChartTokens(svg))).toEqual([
      { selector: '.gain', body: 'stroke:var(--pos);stroke-width:1' },
    ]);
    expect(withChartTokens('a ${SVG_CHART_TOKENS.toString} b')).toBe('a ${SVG_CHART_TOKENS.toString} b');
    expect(withChartTokens('a ${CHART_CHROME.nope} b')).toBe('a ${CHART_CHROME.nope} b');
    expect(withChartTokens('a ${BREAKPOINTS.sm - 1} b')).toBe('a ${BREAKPOINTS.sm - 1} b');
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
