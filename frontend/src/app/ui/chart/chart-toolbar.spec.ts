import { Component, provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { Viewport, ViewportService } from '../breakpoints';
import { closePopovers } from '../popover-panel';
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
    expect(texts('.layers > .layer-toggle')).toEqual(['Plan', 'MFE/MAE', 'RSI']);
    const rsi = el.querySelectorAll<HTMLButtonElement>('.layer-toggle')[2];
    expect(rsi.getAttribute('aria-pressed')).toBe('true');
    rsi.click();
    fixture.detectChanges();
    expect(rsi.getAttribute('aria-pressed')).toBe('false');
    const prefs = TestBed.inject(ChartPrefs);
    expect([prefs.visibleFor('trade')()['rsi'], prefs.visibleFor('ticker')()['rsi']]).toEqual([false, true]);
  });

  it('marks the active range and emits the picked one', () => {
    const { fixture, el, texts } = mount('lg', FULL);
    expect(texts('.range .segment')).toEqual(['3M', '6M', '1Y', '2Y']);
    expect(el.querySelector('.range [role="group"]')!.getAttribute('aria-label')).toBe('Range');
    expect(texts('.range [aria-pressed="true"]')).toEqual(['6M']);
    const picked: string[] = [];
    fixture.componentInstance.rangeChange.subscribe((k) => picked.push(k));
    el.querySelectorAll<HTMLButtonElement>('.range .segment')[2].click();
    expect(picked).toEqual(['1Y']);
  });

  it('marks no range when the window matches none', () => {
    expect(mount('lg', { ...FULL, range: null }).texts('.range [aria-pressed="true"]')).toEqual([]);
  });

  it.each(['xs', 'lg'] as const)('is built from sb-button and sb-segmented only at %s (v277 §3.3)', (viewport) => {
    const { fixture, el } = mount(viewport, FULL);
    el.querySelector<HTMLButtonElement>('.layers-trigger')?.click();
    fixture.detectChanges();
    for (const button of el.querySelectorAll('button')) {
      expect(button.matches('[sb-button], .segment'), button.outerHTML).toBe(true);
    }
    expect(el.querySelector('.layer-toggle')!.classList).toContain('secondary');
    expect(el.querySelector('.fullscreen')!.classList).toContain('icon');
    if (viewport === 'xs') expect(el.querySelector('.layers-trigger')!.classList).toContain('ghost');
  });

  it('draws a shown layer pressed; a menu item says aria-checked and never aria-pressed', () => {
    const bar = mount('lg', FULL);
    const wide = bar.el.querySelector('.layer-toggle')!;
    expect([wide.classList.contains('pressed'), wide.getAttribute('aria-pressed')]).toEqual([true, 'true']);
    TestBed.resetTestingModule();
    const { fixture, el } = mount('xs', FULL);
    el.querySelector<HTMLButtonElement>('.layers-trigger')!.click();
    fixture.detectChanges();
    const item = el.querySelector<HTMLButtonElement>('[role="menuitemcheckbox"]')!;
    const state = () => [item.classList.contains('pressed'), item.getAttribute('aria-checked'), item.getAttribute('aria-pressed')];
    expect(state()).toEqual([true, 'true', null]);
    item.click();
    fixture.detectChanges();
    expect(state()).toEqual([false, 'false', null]);
  });

  it('collapses the toggles into a Layers menu below 640px; Escape closes it', () => {
    const { fixture, el, texts } = mount('xs', FULL);
    expect(el.querySelector('.layers')).toBeNull();
    expect(texts('.range .segment')).toHaveLength(4);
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
    // The heights are sb-button's and sb-segmented's --control-h (44px on touch); a rule here would be a second style.
    expect(css).not.toMatch(/min-height|font-size|border-color|cursor/);
    expect(css).toMatch(/\.fullscreen\s*\{[^}]*min-width:\s*var\(--control-h\)/);
    expect(css).not.toMatch(/\.(pill|btn|item|toggles?)\b/);
    // From 640px the toggles wrap and the range stays whole; on a phone the range shares the row.
    expect(css).toMatch(/^\.range\s*\{\s*flex:\s*none/m);
    expect(css).toMatch(/@media \(max-width: 639px\)\s*\{\s*\.range\s*\{\s*flex:\s*1 1 0/);
  });

  it('opens Layers as a popover the shared directive keeps inside the screen, closed by a tap outside', () => {
    const { fixture, el } = mount('xs', FULL);
    el.querySelector<HTMLButtonElement>('.layers-trigger')!.click();
    fixture.detectChanges();
    const menu = el.querySelector<HTMLElement>('[role="menu"]')!;
    expect(menu.classList).toContain('elev-overlay');
    expect(menu.style.position).toBe('fixed');
    document.body.dispatchEvent(new Event('pointerdown', { bubbles: true }));
    fixture.detectChanges();
    expect(el.querySelector('[role="menu"]')).toBeNull();
    // Its place is the directive's: an own top/right rule would run it off the screen again.
    const css = componentCss('app/ui/chart/chart-toolbar.ts');
    expect(css).not.toMatch(/\.menu\s*\{[^}]*\b(top|right|left|position):/);
  });

  it('puts focus back on Layers when Escape closes the menu from an item', () => {
    const { fixture, el } = mount('xs', FULL);
    document.body.appendChild(el);
    const trigger = el.querySelector<HTMLButtonElement>('.layers-trigger')!;
    trigger.click();
    fixture.detectChanges();
    const item = el.querySelector<HTMLButtonElement>('[role="menuitemcheckbox"]')!;
    item.focus();
    item.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    fixture.detectChanges();
    expect(el.querySelector('[role="menu"]')).toBeNull();
    expect(document.activeElement).toBe(trigger);
    el.remove();
  });

  it('puts focus back on Layers when an overlay closes the menu from under an item', () => {
    const { fixture, el } = mount('xs', FULL);
    document.body.appendChild(el);
    const trigger = el.querySelector<HTMLButtonElement>('.layers-trigger')!;
    trigger.click();
    fixture.detectChanges();
    el.querySelector<HTMLButtonElement>('[role="menuitemcheckbox"]')!.focus();
    closePopovers();
    fixture.detectChanges();
    expect(el.querySelector('[role="menu"]')).toBeNull();
    expect(document.activeElement).toBe(trigger);
    el.remove();
  });
});

describe('rangeKeyFor / windowFor', () => {
  it('maps windows to pills, a null window to the server default 6M', () => {
    expect([rangeKeyFor(null), rangeKeyFor(252), rangeKeyFor(77)]).toEqual(['6M', '1Y', null]);
    expect([windowFor('3M'), windowFor('2Y'), windowFor('5Y')]).toEqual([63, 500, null]);
  });
});

@Component({
  imports: [ChartToolbar],
  template: `<sb-chart-toolbar [showFullscreen]="false"><div chart-controls class="own">Interval</div></sb-chart-toolbar>`,
})
class OwnControls {}

describe('sb-chart-toolbar with the chart\'s own controls (v277 correction 3)', () => {
  it('puts them first on the bar and leaves Fullscreen out when the chart has none', () => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        { provide: ViewportService, useValue: viewportStub('lg', { finePointer: true }) },
        { provide: CHART_PREFS_STORE, useValue: new Map<string, string>() },
      ],
    });
    const fixture = TestBed.createComponent(OwnControls);
    fixture.detectChanges();
    const bar = (fixture.nativeElement as HTMLElement).querySelector('[role="toolbar"]')!;
    expect(bar.firstElementChild!.className).toBe('own');
    expect(bar.querySelector('button')).toBeNull();
  });

  it('keeps Fullscreen by default', () => {
    expect(mount('lg', {}).el.querySelector('button[aria-label="Fullscreen"]')).not.toBeNull();
  });
});
