import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { DailyRDay } from '../api/models';
import { Viewport, ViewportService } from './breakpoints';
import { DailyRHeatmap } from './daily-r-heatmap';
import { componentCss, ruleBody } from './testing/component-css';
import { viewportStub } from './testing/viewport-stub';

const day = (date: string, r: number, n = 1): DailyRDay => ({ date, r, n, trades: [] });
/** Two weeks and a weekend close; the latest weekday close is Fri 20 Nov. */
const DAYS = [
  day('2026-11-09', -1.2, 2), day('2026-11-12', 0.5), day('2026-11-18', 0), day('2026-11-20', 2.4, 3), day('2026-11-21', 1),
];

function mount(viewport: Viewport, days: readonly DailyRDay[] = DAYS, closingDays = days.length) {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [provideZonelessChangeDetection(),
      { provide: ViewportService, useValue: viewportStub(viewport, { finePointer: viewport !== 'xs' }) }],
  });
  const fixture = TestBed.createComponent(DailyRHeatmap);
  fixture.componentRef.setInput('days', days);
  fixture.componentRef.setInput('closingDays', closingDays);
  fixture.componentRef.setInput('label', 'Daily R, N=8, main ledger');
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  const buttons = () => [...el.querySelectorAll<HTMLButtonElement>('button.day')];
  const labels = () => buttons().map((b) => b.getAttribute('aria-label'));
  const press = (button: HTMLElement, key: string) => {
    const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true });
    button.dispatchEvent(event);
    fixture.detectChanges();
    return event;
  };
  return { fixture, el, buttons, labels, press };
}

const ASCENDING = [
  'Mon 9 Nov, −1.2R, 2 trades', 'Thu 12 Nov, +0.5R, 1 trade', 'Wed 18 Nov, 0.0R, 1 trade', 'Fri 20 Nov, +2.4R, 3 trades',
];

describe('sb-daily-r-heatmap (v255 §2.3)', () => {
  afterEach(() => vi.restoreAllMocks());

  it('draws weeks as columns from 640px, oldest first, one button per close day', () => {
    for (const viewport of ['sm', 'md', 'lg'] as const) {
      const { el, labels } = mount(viewport);
      expect(el.querySelector('.weeks')!.classList).not.toContain('phone');
      expect(labels()).toEqual(ASCENDING);
      expect(el.querySelectorAll('.empty-day')).toHaveLength(6);
      expect([...el.querySelectorAll('.week-label')].map((w) => w.textContent!.trim())).toEqual(['9 Nov', '16 Nov']);
    }
  });

  it('draws weeks as rows on a phone, the latest on top', () => {
    const { el, labels } = mount('xs');
    expect(el.querySelector('.weeks')!.classList).toContain('phone');
    expect(labels()).toEqual([ASCENDING[2], ASCENDING[3], ASCENDING[0], ASCENDING[1]]);
    expect([...el.querySelectorAll('.week-label')].map((w) => w.textContent!.trim())).toEqual(['16 Nov', '9 Nov']);
  });

  it('starts scrolled to the latest week, only from 640px', () => {
    vi.spyOn(HTMLElement.prototype, 'scrollWidth', 'get').mockReturnValue(900);
    const left = vi.spyOn(HTMLElement.prototype, 'scrollLeft', 'set');
    mount('lg');
    expect(left).toHaveBeenCalledWith(900);
    left.mockClear();
    mount('xs');
    expect(left).not.toHaveBeenCalled();
  });

  it('colours by step and repeats the sign as a glyph, with no totals in the cells', () => {
    const { buttons } = mount('lg');
    expect(buttons().map((b) => b.dataset['step'])).toEqual(['-2', '1', '0', '4']);
    expect(buttons().map((b) => b.textContent!.trim())).toEqual(['−', '+', '·', '+']);
  });

  it('states the cap in use and the weekend closes it does not draw', () => {
    const { el } = mount('lg');
    expect(el.querySelector('.legend')!.textContent).toContain('colour capped at ±3R (fixed scale)');
    expect(el.querySelector('.legend')!.textContent).toContain('1 weekend close day not drawn');
    const many = Array.from({ length: 20 }, (_, i) =>
      day(new Date(Date.UTC(2026, 9, 5 + Math.floor(i / 5) * 7 + (i % 5))).toISOString().slice(0, 10), 2.4));
    const capped = mount('lg', many, 20).el.querySelector('.legend')!.textContent!;
    expect(capped).toContain('colour capped at ±2.4R');
    expect(capped).not.toContain('weekend');
  });

  it('emits the day it was clicked on', () => {
    const { fixture, buttons } = mount('lg');
    const picked: DailyRDay[] = [];
    fixture.componentInstance.daySelected.subscribe((d) => picked.push(d));
    buttons()[3].click();
    expect(picked).toEqual([DAYS[3]]);
    expect(buttons().every((b) => b.type === 'button')).toBe(true);
  });

  it('is named, and carries every day in a hidden table, weekends included', () => {
    const { el } = mount('lg');
    const group = el.querySelector('[role="group"]')!;
    expect(group.getAttribute('aria-label')).toBe('Daily R, N=8, main ledger');
    const rows = [...el.querySelectorAll('table tbody tr')].map((r) => r.textContent!.replace(/\s+/g, ' ').trim());
    expect(rows).toHaveLength(5);
    expect(rows[4]).toBe('Sat 21 Nov +1.0R 1');
  });

  it('draws no grid for weekend-only or no closes, and still has the table', () => {
    const weekend = mount('lg', [day('2026-11-21', 1)]);
    expect([weekend.buttons().length, weekend.el.querySelector('.weeks')]).toEqual([0, null]);
    expect(weekend.el.querySelector('.legend')!.textContent).toContain('1 weekend close day not drawn');
    expect(weekend.el.querySelectorAll('table tbody tr')).toHaveLength(1);
    expect(mount('lg', []).el.querySelector('.weeks')).toBeNull();
  });

  it('is one tab stop on the latest day; the arrows move it and the focus', () => {
    const { buttons, press } = mount('lg');
    const stops = () => buttons().map((b) => b.tabIndex);
    expect(stops()).toEqual([-1, -1, -1, 0]);
    const focus = vi.spyOn(buttons()[2], 'focus');
    expect(press(buttons()[3], 'ArrowLeft').defaultPrevented).toBe(true);
    expect(stops()).toEqual([-1, -1, 0, -1]);
    expect(focus).toHaveBeenCalled();
    press(buttons()[2], 'Home');
    expect(stops()).toEqual([0, -1, -1, -1]);
    expect(press(buttons()[0], 'Enter').defaultPrevented).toBe(false);
  });

  it('keeps the latest day as the phone tab stop, though it is not last on the page', () => {
    expect(mount('xs').buttons().map((b) => b.tabIndex)).toEqual([-1, 0, -1, -1]);
  });

  it('shows the value and count on focus and hides them on blur', () => {
    const { fixture, el, buttons } = mount('lg');
    buttons()[3].dispatchEvent(new FocusEvent('focus'));
    fixture.detectChanges();
    const tip = el.querySelector('.tooltip')!.textContent!.replace(/\s+/g, ' ');
    expect(tip).toContain('Fri 20 Nov');
    expect(tip).toContain('+2.4R');
    expect(tip).toContain('3');
    buttons()[3].dispatchEvent(new FocusEvent('blur'));
    fixture.detectChanges();
    expect(el.querySelector('.tooltip')).toBeNull();
  });

  it('explains its keys to a screen reader', () => {
    const { el } = mount('lg');
    const help = el.querySelector('[role="group"]')!.getAttribute('aria-describedby');
    expect(el.querySelector(`#${help}`)!.textContent).toContain('Arrow keys move between days');
  });

  it('moves the tab stop to a clicked day', () => {
    const { fixture, buttons } = mount('lg');
    buttons()[0].click();
    fixture.detectChanges();
    expect(buttons().map((b) => b.tabIndex)).toEqual([0, -1, -1, -1]);
  });

  it('moves the tab stop back to the latest day when the days change', () => {
    const { fixture, buttons, press } = mount('lg');
    press(buttons()[3], 'Home');
    fixture.componentRef.setInput('days', DAYS.slice(0, 2));
    fixture.detectChanges();
    expect(buttons().map((b) => b.tabIndex)).toEqual([-1, 0]);
  });
});

describe('sb-daily-r-heatmap sizes (Review Focus 3)', () => {
  const css = componentCss('app/ui/daily-r-heatmap.ts');

  it('gives cells 28px with a mouse and the 44px hit size elsewhere', () => {
    expect(ruleBody(css, ':host')).toContain('--cell: max(28px, var(--hit-min));');
    expect(css).toContain('grid-template-rows: auto repeat(5, var(--cell));');
    expect(ruleBody(css, '.weeks')).toContain('grid-auto-columns: minmax(var(--cell), max-content);');
  });

  it('puts five cells of at least 44px on a phone row and scrolls only its own box elsewhere', () => {
    expect(ruleBody(css, '.weeks.phone')).toContain('grid-template-columns: auto repeat(5, minmax(44px, 1fr));');
    expect(ruleBody(css, '.weeks.phone .day')).toContain('min-height: 44px;');
    expect(ruleBody(css, '.scroll')).toContain('overflow-x: auto;');
    expect(ruleBody(css, '.phone-grid')).not.toContain('overflow-x');
  });
});
