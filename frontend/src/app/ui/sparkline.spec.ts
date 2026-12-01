import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { Sparkline } from './sparkline';
import { SVG_CHART_TOKENS } from './chart/chart-theme';
import { componentCss, ruleBody } from './testing/component-css';

function render(points: readonly number[]): SVGPathElement | null {
  const fixture = TestBed.createComponent(Sparkline);
  fixture.componentRef.setInput('points', points);
  fixture.detectChanges();
  return (fixture.nativeElement as HTMLElement).querySelector('path');
}

describe('Sparkline tone (v246 §A3)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  it('tones the line by net direction, first point to last', () => {
    expect(render([1, 3, 2])!.classList.contains('pos')).toBe(true);
    expect(render([3, 1, 2])!.classList.contains('neg')).toBe(true);
    expect(render([2, 5, 2])!.classList.length).toBe(0);
  });

  it('draws nothing for no points and an untoned line for one', () => {
    expect(render([])).toBeNull();
    expect(render([4])!.classList.length).toBe(0);
  });
});

describe('Sparkline reads SVG_CHART_TOKENS (v246 §A3; v252: as the names they hold)', () => {
  const src = readFileSync(join(process.cwd(), 'src/app/ui/sparkline.ts'), 'utf8');

  it('takes its stroke width and gain/loss inks from the shared tokens', () => {
    const css = componentCss('app/ui/sparkline.ts');
    expect(src).toMatch(/import \{[^}]*SVG_CHART_TOKENS[^}]*\} from '\.\/chart\/chart-theme'/);
    expect(src).toMatch(/'\[style\.--chart-stroke-thin\]':\s*'chartStrokeThin'/);
    expect(src).toMatch(/chartStrokeThin\s*=\s*SVG_CHART_TOKENS\.strokeWidthThin\b/);
    expect(css).toContain('stroke-width: var(--chart-stroke-thin);');
    expect(ruleBody(css, '.pos')).toBe(`stroke: var(${SVG_CHART_TOKENS.pos});`);
    expect(ruleBody(css, '.neg')).toBe(`stroke: var(${SVG_CHART_TOKENS.neg});`);
    expect(css).not.toMatch(/stroke-width:\s*[\d.]/);
  });
});
