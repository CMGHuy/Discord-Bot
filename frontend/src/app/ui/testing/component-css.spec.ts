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
    // Sass's expanded output writes the CSS escape \2014 as the character itself.
    expect(ruleBody(css, '.b')).toBe("content: '—';");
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
