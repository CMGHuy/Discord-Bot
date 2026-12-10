import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { Viewport, ViewportService } from '../breakpoints';
import { componentCss } from '../testing/component-css';
import { viewportStub } from '../testing/viewport-stub';
import { CHART_PREFS_STORE, ChartPrefs } from './chart-prefs';
import { CHART_RANGES, ChartToolbar, rangeKeyFor, windowFor } from './chart-toolbar';

function mount(viewport: Viewport, inputs: Record<string, unknown>) {
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      { provide: ViewportService, useValue: viewportStub(viewport, { finePointer: viewport !== 'xs' }) },
      { provide: CHART_PREFS_STORE, useValue: new Map<string, string>() },
    ],
  });
  const fixture = TestBed.createComponent(ChartToolbar);
  for (const [k, v] of Object.entries(inputs)) fixture.componentRef.setInput(k, v);
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  const texts = (sel: string) => [...el.querySelectorAll(sel)].map((b) => b.textContent!.trim());
  return { fixture, el, texts };
}

const FULL = { chartKey: 'trade', layers: ['plan', 'mfeMae', 'rsi'], ranges: CHART_RANGES, range: '6M' };

describe('sb-chart-toolbar (v255 §4)', () => {
  it('toggles this chart\'s layers only, as pressed buttons in spec order', () => {
    const { fixture, el, texts } = mount('lg', FULL);
    expect(texts('.toggle')).toEqual(['Plan', 'MFE/MAE', 'RSI']);
    const rsi = el.querySelectorAll<HTMLButtonElement>('.toggle')[2];
    expect(rsi.getAttribute('aria-pressed')).toBe('true');
    rsi.click();
    fixture.detectChanges();
    expect(rsi.getAttribute('aria-pressed')).toBe('false');
    const prefs = TestBed.inject(ChartPrefs);
    expect([prefs.visibleFor('trade')()['rsi'], prefs.visibleFor('ticker')()['rsi']]).toEqual([false, true]);
  });

  it('marks the active range and emits the picked one', () => {
    const { fixture, el, texts } = mount('lg', FULL);
    expect(texts('.pill')).toEqual(['3M', '6M', '1Y', '2Y']);
    expect(el.querySelector('.pill.active')!.textContent!.trim()).toBe('6M');
    const picked: string[] = [];
    fixture.componentInstance.rangeChange.subscribe((k) => picked.push(k));
    el.querySelectorAll<HTMLButtonElement>('.pill')[2].click();
    expect(picked).toEqual(['1Y']);
  });

  it('collapses the toggles into a Layers menu below 640px; Escape closes it', () => {
    const { fixture, el, texts } = mount('xs', FULL);
    expect(el.querySelector('.toggles')).toBeNull();
    expect(texts('.pill')).toHaveLength(4);
    el.querySelector<HTMLButtonElement>('.layers-menu > button')!.click();
    fixture.detectChanges();
    expect(texts('[role="menu"] [role="menuitemcheckbox"]')).toEqual(['Plan', 'MFE/MAE', 'RSI']);
    el.querySelectorAll<HTMLButtonElement>('[role="menuitemcheckbox"]')[1].click();
    fixture.detectChanges();
    expect(TestBed.inject(ChartPrefs).visibleFor('trade')()['mfeMae']).toBe(false);
    el.querySelector('[role="menu"]')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    fixture.detectChanges();
    expect(el.querySelector('[role="menu"]')).toBeNull();
  });

  it('closes the Layers menu on Escape pressed on the Layers button itself', () => {
    const { fixture, el } = mount('xs', FULL);
    const layersButton = el.querySelector<HTMLButtonElement>('.layers-menu > button')!;
    layersButton.click();
    fixture.detectChanges();
    expect(el.querySelector('[role="menu"]')).not.toBeNull();
    layersButton.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    fixture.detectChanges();
    expect(el.querySelector('[role="menu"]')).toBeNull();
  });

  it('is a fullscreen-only bar with no layers and no ranges, and emits fullscreen', () => {
    const { fixture, el } = mount('lg', {});
    expect(el.querySelectorAll('button')).toHaveLength(1);
    let opened = 0;
    fixture.componentInstance.fullscreen.subscribe(() => (opened += 1));
    el.querySelector<HTMLButtonElement>('button.fullscreen')!.click();
    expect(opened).toBe(1);
  });

  it('keeps one row with 44px targets on a phone', () => {
    const css = componentCss('app/ui/chart/chart-toolbar.ts');
    expect(css).toMatch(/\.bar\s*\{[^}]*flex-wrap:\s*nowrap/);
    expect(css).toMatch(/min-height:\s*44px/);
  });

  it('opens Layers rightwards when the button is the first control (fullscreen has no pills)', () => {
    const css = componentCss('app/ui/chart/chart-toolbar.ts');
    expect(css).toMatch(/\.layers-menu[^{]*:first-child[^{]*\.menu[^{]*\{[^}]*right:\s*auto;[^}]*left:\s*0;/);
  });
});

describe('rangeKeyFor / windowFor', () => {
  it('maps windows to pills, a null window to the server default 6M', () => {
    expect([rangeKeyFor(null), rangeKeyFor(252), rangeKeyFor(77)]).toEqual(['6M', '1Y', null]);
    expect([windowFor('3M'), windowFor('2Y'), windowFor('5Y')]).toEqual([63, 500, null]);
  });
});
