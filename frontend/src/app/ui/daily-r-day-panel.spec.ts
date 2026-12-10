import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { DailyRDay } from '../api/models';
import { installDialogPolyfill } from '../testing/dialog-polyfill';
import { DailyRDayPanel, dayTradesQuery } from './daily-r-day-panel';
import { provideMotion } from './motion/motion.service';
import { componentCss, ruleBody } from './testing/component-css';

const trade = (trade_id: string, ticker: string, strategy: string, r: number) => ({ trade_id, ticker, strategy, r });
const DAY: DailyRDay = {
  date: '2026-11-20', r: 2.4, n: 3,
  trades: [trade('a', 'AAPL', 'RSI', 3.1), trade('b', 'MSFT', 'Support/Resistance', -1), trade('c', 'SPY', 'Fibonacci', 0.3)],
};
const flat = (node: Element) => node.textContent!.replace(/\s+/g, ' ').trim();

function mount(day: DailyRDay | null = DAY) {
  const fixture = TestBed.createComponent(DailyRDayPanel);
  fixture.componentRef.setInput('day', day);
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  const closed = vi.fn();
  fixture.componentInstance.closed.subscribe(closed);
  return { fixture, el, closed, dialog: el.querySelector('dialog') as HTMLDialogElement };
}

beforeEach(() => {
  installDialogPolyfill();
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideRouter([]), provideMotion(false)] });
});

describe('dayTradesQuery (Handoff 7)', () => {
  it('is the UTC day, half open', () => {
    expect(dayTradesQuery('2026-11-20')).toEqual({
      status: 'closed', closed_from: '2026-11-20T00:00:00+00:00', closed_to: '2026-11-21T00:00:00+00:00',
    });
  });

  it('crosses a month, a year, a leap day and both clock changes', () => {
    const next = (date: string) => dayTradesQuery(date).closed_to.slice(0, 10);
    expect(['2026-11-30', '2026-12-31', '2028-02-28', '2028-02-29', '2026-03-29', '2026-10-25'].map(next))
      .toEqual(['2026-12-01', '2027-01-01', '2028-02-29', '2028-03-01', '2026-03-30', '2026-10-26']);
  });
});

describe('sb-daily-r-day-panel (v255 §2.3)', () => {
  it('is closed without a day', () => {
    const { el, dialog } = mount(null);
    expect(dialog.open).toBe(false);
    expect(el.querySelector('ul.trades, a.show')).toBeNull();
  });

  it('opens on a day with its date, its R, its count and the basis', () => {
    const { el, dialog } = mount();
    expect(dialog.open).toBe(true);
    expect(flat(el.querySelector('h2')!)).toBe('Fri 20 Nov');
    expect(flat(el.querySelector('.figures')!)).toBe('+2.4R 3 trades');
    expect(el.querySelector('.basis')!.textContent).toContain('realised, before tax; gross of fees');
  });

  it('lists the trades of the payload in order with a signed R each', () => {
    expect([...mount().el.querySelectorAll('ul.trades > li')].map(flat))
      .toEqual(['AAPL RSI +3.10R', 'MSFT Support/Resistance −1.00R', 'SPY Fibonacci +0.30R']);
  });

  it('says one trade, a flat day, and a day without a trade list', () => {
    const one = mount({ ...DAY, r: 0, n: 1, trades: [trade('a', 'AAPL', 'RSI', 0)] }).el;
    expect(flat(one.querySelector('.figures')!)).toBe('0.0R 1 trade');
    const none = mount({ ...DAY, trades: [] }).el;
    expect(none.querySelector('ul.trades')).toBeNull();
    expect(none.querySelector('.none')!.textContent).toContain('No trade list for this day');
    expect(none.querySelector('a.show')).not.toBeNull();
  });

  it('keeps two rows of one trade id apart', () => {
    const twice = { ...DAY, n: 2, trades: [DAY.trades[0], DAY.trades[0]] };
    expect(mount(twice).el.querySelectorAll('ul.trades > li')).toHaveLength(2);
  });

  it('links to the day in the trades list and says the list is wider than the panel', () => {
    const { el } = mount();
    expect(el.querySelector('.note')!.textContent).toContain('Trades list shows every close that day');
    const link = el.querySelector<HTMLAnchorElement>('a.show')!;
    expect(flat(link)).toBe('Show these trades');
    expect(link.getAttribute('aria-describedby')).toBe(el.querySelector('.note')!.id);
    const url = new URL(link.getAttribute('href')!, 'http://x');
    expect(url.pathname).toBe('/trades');
    expect(Object.fromEntries(url.searchParams)).toEqual(dayTradesQuery('2026-11-20'));
    expect(link.getAttribute('href')).toContain('%2B00:00');
  });

  it('pushes the list on the history, so Back returns to the overview', () => {
    const { el } = mount();
    const go = vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
    el.querySelector<HTMLAnchorElement>('a.show')!.click();
    expect(go).toHaveBeenCalledOnce();
    expect(go.mock.calls[0][1]?.replaceUrl ?? false).toBe(false);
    expect(go.mock.calls[0][1]?.skipLocationChange ?? false).toBe(false);
  });

  it('reports a close from its button and from Escape', () => {
    const first = mount();
    first.el.querySelector<HTMLButtonElement>('button.close')!.click();
    expect([first.dialog.open, first.closed.mock.calls.length]).toEqual([false, 1]);
    const second = mount();
    second.dialog.dispatchEvent(new Event('cancel', { cancelable: true }));
    expect([second.dialog.open, second.closed.mock.calls.length]).toEqual([false, 1]);
  });

  it('follows its day, and closes when the day goes', () => {
    const { fixture, el, dialog } = mount();
    fixture.componentRef.setInput('day', { ...DAY, r: -1, n: 1, trades: [DAY.trades[1]] });
    fixture.detectChanges();
    expect(dialog.open).toBe(true);
    expect(el.querySelectorAll('ul.trades > li')).toHaveLength(1);
    fixture.componentRef.setInput('day', null);
    fixture.detectChanges();
    expect(dialog.open).toBe(false);
  });

  it('takes no room in the panel while closed, wraps long names, and gives the link a touch target', () => {
    const css = componentCss('app/ui/daily-r-day-panel.ts');
    expect(ruleBody(css, ':host')).toContain('display: contents;');
    expect(css).toMatch(/sb-drawer[^{]*\{\s*display: contents;/);
    expect(ruleBody(css, 'li')).toContain('grid-template-columns: auto minmax(0, 1fr) auto;');
    expect(ruleBody(css, '.strategy')).toContain('overflow-wrap: anywhere;');
    expect(ruleBody(css, '.show')).toContain('min-height: var(--hit-min);');
  });
});
