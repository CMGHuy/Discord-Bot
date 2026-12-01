import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';
import { ShareBar, ShareSegment } from './share-bar';
import { SVG_CHART_TOKENS } from './chart/chart-theme';
import { componentCss, ruleBody } from './testing/component-css';
const render = (segments: ShareSegment[]) => { const fixture = TestBed.createComponent(ShareBar); fixture.componentRef.setInput('segments', segments); fixture.componentRef.setInput('label', 'Outcome'); fixture.detectChanges(); return fixture.nativeElement as HTMLElement; };
describe('ShareBar', () => { beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] })); it('sizes and labels segments by share', () => { const el = render([{ label: 'Wins', count: 53, tone: 'pos' }, { label: 'Losses', count: 47, tone: 'neg' }]); expect([...el.querySelectorAll('.seg')].map((s) => (s as HTMLElement).style.flexGrow)).toEqual(['53', '47']); expect(el.querySelector('.legend')!.textContent).toContain('53%'); expect([...el.querySelectorAll('.seg')].every((s) => s.getAttribute('tabindex') === '0')).toBe(true); }); it('labels an empty composition', () => { const el = render([{ label: 'Wins', count: 0 }, { label: 'Losses', count: 0 }]); expect(el.querySelectorAll('.seg').length).toBe(0); expect(el.textContent).toContain('no observations'); }); });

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
    expect(src).toMatch(/chartBarGap\s*=\s*SVG_CHART_TOKENS\.barGap\b/);
    expect(css).not.toContain('gap: 2px');
  });

  it('takes the tones, the segment gap and the radius from the tokens', () => {
    expect(ruleBody(css, "[data-tone='pos']")).toBe(`background: var(${SVG_CHART_TOKENS.pos});`);
    expect(ruleBody(css, "[data-tone='neg']")).toBe(`background: var(${SVG_CHART_TOKENS.neg});`);
    expect(ruleBody(css, "[data-tone='accent']")).toBe(`background: var(${SVG_CHART_TOKENS.line});`);
    expect(ruleBody(css, '.track')).toContain(`gap: calc(var(--chart-bar-gap) * 1px); height: 14px; background: var(--bg); border-radius: var(${SVG_CHART_TOKENS.barRadius});`);
  });
});
