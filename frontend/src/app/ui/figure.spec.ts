import { Component, provideZonelessChangeDetection, signal } from '@angular/core'; import { TestBed } from '@angular/core/testing'; import { beforeEach, describe, expect, it } from 'vitest';
import { Figure, FigureStrip, FigureTone } from './figure';
import { componentCss } from './testing/component-css';
function figure(value: number | null, tone: FigureTone = 'plain', extra: { unit?: string; decimals?: number; sub?: string } = {}) { const f = TestBed.createComponent(Figure); f.componentRef.setInput('label', 'Expectancy'); f.componentRef.setInput('value', value); f.componentRef.setInput('tone', tone); for (const [key, input] of Object.entries(extra)) f.componentRef.setInput(key, input); f.detectChanges(); return f.nativeElement as HTMLElement; }
@Component({ imports: [Figure, FigureStrip], template: `<sb-figure-strip>@for (n of figures(); track n) { <sb-figure [label]="'F' + n" [value]="n" /> }</sb-figure-strip>` }) class StripHost { readonly figures = signal([1, 2, 3]); }
describe('Figure (v80 D4)', () => { beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] })); const value = (e: HTMLElement) => e.querySelector('.value')!;
  it('labels and formats with unit', () => { const e = figure(54.23, 'plain', { unit: '%', decimals: 1 }); expect(e.querySelector('.sb-label')!.textContent!.trim()).toBe('Expectancy'); expect(value(e).textContent!.trim()).toBe('54.2%'); });
  it('shows a grouped drawdown with a true minus and leaves a rounded zero unsigned', () => {
    expect(value(figure(-1234.56)).textContent?.trim()).toBe('−1,234.56');
    expect(value(figure(-0.004)).textContent?.trim()).toBe('0.00');
  });
  it('colours P&L by sign but not zero/plain', () => { expect(value(figure(.21, 'pnl')).classList).toContain('pos'); expect(value(figure(-.4, 'pnl')).classList).toContain('neg'); expect(value(figure(0, 'pnl')).className).not.toMatch(/pos|neg/); expect(value(figure(-3)).className).not.toMatch(/pos|neg/); });
  it('uses caution and absent states', () => { expect(value(figure(82, 'caution')).classList).toContain('warn'); expect(figure(82, 'caution').querySelector('.sb-label sb-icon.glyph')).not.toBeNull(); expect(figure(82, 'pnl').querySelector('sb-icon')).toBeNull(); expect(value(figure(null, 'pnl', { unit: '%' })).textContent!.trim()).toBe('—'); });
  it('shows optional subline', () => { expect(figure(1, 'plain', { sub: 'n = 184' }).querySelector('.sub')!.textContent!.trim()).toBe('n = 184'); }); });
describe('FigureStrip (v80 D4)', () => { beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] })); it('sets up to four columns', () => { const f = TestBed.createComponent(StripHost); f.detectChanges(); const strip = (f.nativeElement as HTMLElement).querySelector('sb-figure-strip') as HTMLElement; expect(strip.style.getPropertyValue('--figure-columns')).toBe('3'); f.componentInstance.figures.set([1,2,3,4,5]); f.detectChanges(); expect(strip.style.getPropertyValue('--figure-columns')).toBe('4'); }); });

describe('Figure value (v277 §2.6: no count-up)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  it('shows its value on first render and after a change, and tints the change', () => {
    const f = TestBed.createComponent(Figure);
    f.componentRef.setInput('label', 'Expectancy');
    f.componentRef.setInput('value', 0.2);
    f.componentRef.setInput('unit', 'R');
    f.detectChanges();
    const shown = (f.nativeElement as HTMLElement).querySelector('.value')!;
    expect(shown.textContent!.trim()).toBe('0.20R');
    expect(shown.className).not.toMatch(/flash-/);
    f.componentRef.setInput('value', 0.35);
    f.detectChanges();
    expect(shown.textContent!.trim()).toBe('0.35R');
    expect(shown.classList).toContain('flash-up');
  });
});

describe('Figure face (v186 D4)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));
  const SOURCE_CSS = componentCss('app/ui/figure.ts', 'sb-figure');

  it('sets the value in the figure face, not the code face', () => {
    // The first ` .value {` is the base rule; the @container one only resizes.
    const rule = SOURCE_CSS.match(/\s\.value \{[^}]*\}/)![0];
    expect(rule).toContain('font-family: var(--font-figure);');
    expect(rule).toContain('font-weight: var(--figure-weight);');
    expect(rule).toContain('letter-spacing: var(--figure-tracking);');
    expect(rule).toContain('font-variant-numeric: tabular-nums;');
    expect(rule).not.toContain('--font-mono');
    expect(rule).not.toContain('font-weight: 500');
  });

  it('drops the global num class from the value and keeps it on the sub line', () => {
    const e = figure(1.2, 'pnl', { sub: 'n = 184' });
    const value = e.querySelector('.value')!;
    expect(value.classList).not.toContain('num');
    expect(value.classList).toContain('pos');
    expect(e.querySelector('.sub')!.classList).toContain('num');
  });
});
