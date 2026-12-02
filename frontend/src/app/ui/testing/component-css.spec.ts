import { describe, expect, it } from 'vitest';

import { componentCss, componentCssOf, globalCss, ruleBody } from './component-css';

describe("componentCss (v252 §1.4): one component's compiled CSS, before and after its move", () => {
  it('reads a styleUrl relative to the .ts file', () => {
    const ts = "@Component({ selector: 'sb-x', styleUrl: './button.component.scss' })";
    expect(ruleBody(componentCssOf('app/ui/x.ts', ts), ':host')).toContain('border-radius: var(--panel-inner-radius);');
  });

  it('needs the selector when a file styles two components', () => {
    const ts = "@Component({ selector: 'sb-a', styleUrl: '../../styles/_mixins.scss' }) class A {}\n"
      + "@Component({ selector: 'sb-b', styleUrl: './button.component.scss' }) class B {}";
    expect(() => componentCssOf('app/ui/x.ts', ts)).toThrow(/pass the selector/);
    expect(componentCssOf('app/ui/x.ts', ts, 'sb-a').trim()).toBe('');
    expect(ruleBody(componentCssOf('app/ui/x.ts', ts, 'sb-b'), ':host')).not.toBe('');
  });

  it('refuses a component that still declares inline styles: (rule 4)', () => {
    const ts = "@Component({ selector: 'sb-x', styles: `.a { color: red; }` })";
    expect(() => componentCssOf('app/ui/x.ts', ts)).toThrow(/rule 4/);
  });

  it('reads real components wherever their styles live', () => {
    expect(ruleBody(componentCss('app/ui/button.ts'), ':host')).toContain('border-radius: var(--panel-inner-radius);');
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
