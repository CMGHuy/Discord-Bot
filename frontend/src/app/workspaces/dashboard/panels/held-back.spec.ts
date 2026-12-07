import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { IntradayHold } from '../../../api/models';
import { PreferencesStore } from '../../../stores/preferences.store';
import { intradayHold, utc } from '../../../stores/intraday-trend.fixture';
import { componentCss } from '../../../ui/testing/component-css';
import { HeldBack, heldRow, heldThen } from './held-back';

const flat = (el: Element | null) => (el?.textContent ?? '').replace(/\s+/g, ' ').trim();
const many = (n: number) => Array.from({ length: n }, (_, i) => intradayHold({ ticker: `T${i}` }));

describe('heldThen', () => {
  it('says "not issued" for a mode-on hold that never came free', () => {
    expect(heldThen(intradayHold())).toBe('not issued');
  });

  it('says "not held (shadow)" for a would-hold', () => {
    expect(heldThen(intradayHold({ mode: 'shadow' }))).toBe('not held (shadow)');
  });

  it('says re-qualified, with both entries, once the setup came free', () => {
    expect(heldThen(intradayHold({ released_at: utc(19, 50), released_entry: 143.2 })))
      .toBe('re-qualified 14:50 at 143.20 (first qualified 142.10)');
    expect(heldThen(intradayHold({ released_at: utc(19, 50), released_entry: null })))
      .toBe('re-qualified 14:50 (first qualified 142.10)');
  });
});

describe('heldRow', () => {
  it('reads the side, the setup, the sector and the held range in New York time', () => {
    expect(heldRow(intradayHold())).toEqual({
      key: 'NVDA|bullish|confluence|swing', ticker: 'NVDA', setup: 'confluence · swing', side: 'Long',
      sector: 'Technology', heldAt: '11:20–14:35', then: 'not issued',
    });
  });

  it('shows one time when held on one pass, Short for bearish and a dash for a missing sector', () => {
    const row = heldRow(intradayHold({ direction: 'bearish', sector: null, last_held_at: utc(16, 20) }));
    expect([row.side, row.sector, row.heldAt]).toEqual(['Short', '—', '11:20']);
  });
});

describe('sb-held-back', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(),
                  { provide: PreferencesStore, useValue: { values: () => ({}), update: () => undefined } }],
    });
  });

  function render(holds: IntradayHold[], shadow = false): HTMLElement {
    const fixture = TestBed.createComponent(HeldBack);
    fixture.componentRef.setInput('holds', holds);
    fixture.componentRef.setInput('shadow', shadow);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('lists each held setup in first-hold order as a table row and a phone card', () => {
    const el = render([intradayHold({ ticker: 'NVDA' }), intradayHold({ ticker: 'AAPL', direction: 'bearish' })]);
    expect(el.textContent).toContain('Held back today');
    expect([...el.querySelectorAll('table.held thead th')].map(flat)).toEqual(['Ticker', 'Side', 'Sector', 'Held (ET)', 'Then']);
    const rows = [...el.querySelectorAll('table.held tbody tr')];
    expect(rows.map((tr) => flat(tr.querySelector('.ticker')))).toEqual(['NVDA', 'AAPL']);
    expect([...rows[1].querySelectorAll('td')].slice(1).map(flat)).toEqual(['Short', 'Technology', '11:20–14:35', 'not issued']);
    expect(el.querySelectorAll('ul.cards > li.card').length).toBe(2);
    expect(flat(el.querySelector('li.card .lead'))).toBe('NVDA Long 11:20–14:35 ET');
  });

  it('says "would have held back" in shadow', () => {
    const el = render([intradayHold({ mode: 'shadow' })], true);
    expect(el.textContent).toContain('Would have held back today');
    expect(flat(el.querySelector('table.held tbody td:last-child'))).toBe('not held (shadow)');
  });

  it.each([
    [false, 'Nothing held back today.'],
    [true, 'Nothing would have been held back today.'],
  ])('states the empty list (shadow %s)', (shadow, text) => {
    const el = render([], shadow);
    expect(flat(el.querySelector('.empty'))).toBe(text);
    expect(el.querySelector('table.held')).toBeNull();
  });

  it('shows no pager at 5 rows and the pager with its size menu from 6', () => {
    expect(render(many(5)).querySelector('sb-pagination')).toBeNull();
    expect(render(many(6)).querySelector('sb-pagination')).not.toBeNull();
  });

  it('swaps the table for cards below 640px and lets the table scroll inside its wrapper', () => {
    const css = componentCss('app/workspaces/dashboard/panels/held-back.ts');
    expect(css).toMatch(/\.cards \{[^}]*display: none;/);
    expect(css).toMatch(/\.table-wrap \{[^}]*overflow-x: auto;/);
    expect(css).toMatch(/@media \(max-width: 639px\) \{[^@]*\.table-wrap \{\s*display: none;\s*\}/);
    expect(css).toMatch(/@media \(max-width: 639px\) \{[^@]*\.cards \{\s*display: grid;\s*\}/);
  });
});
