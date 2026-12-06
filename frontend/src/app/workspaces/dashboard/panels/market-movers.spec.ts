import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { describe, expect, it, beforeEach } from 'vitest';

import { TapeRow } from '../../../api/models';
import { MarketMovers } from './market-movers';

function tape(over: Partial<TapeRow> = {}): TapeRow {
  return { symbol: 'GS', price: 1022.63, change_pct: -0.06,
           context_kind: null, context_label: null, sort_rank: 2, ...over };
}

function mount(inputs: Record<string, unknown>): ComponentFixture<MarketMovers> {
  const f = TestBed.createComponent(MarketMovers);
  for (const [key, value] of Object.entries(inputs)) f.componentRef.setInput(key, value);
  f.detectChanges();
  return f;
}

function symbols(f: ComponentFixture<MarketMovers>): (string | null | undefined)[] {
  return [...(f.nativeElement as HTMLElement).querySelectorAll('.symbol')]
    .map((n) => n.textContent?.trim());
}

/** Tabs carry no data-id of their own -- TabBar just renders them in the
 *  order this component's own `tabs` array declares (gainers, then losers). */
function click(f: ComponentFixture<MarketMovers>, tabId: 'gainers' | 'losers'): void {
  const index = tabId === 'losers' ? 1 : 0;
  (f.nativeElement as HTMLElement)
    .querySelectorAll<HTMLButtonElement>('[role="tab"]')[index].click();
  f.detectChanges();
}

describe('market movers panel', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  it('ranks gainers highest-first and losers lowest-first', () => {
    const rows = [
      tape({ symbol: 'A', change_pct: 2.69 }),
      tape({ symbol: 'B', change_pct: -1.10 }),
      tape({ symbol: 'C', change_pct: 1.24 }),
      tape({ symbol: 'D', change_pct: -3.40 }),
    ];
    const f = mount({ rows });
    expect(symbols(f)).toEqual(['A', 'C']);          // gainers tab is default

    click(f, 'losers');
    expect(symbols(f)).toEqual(['D', 'B']);
  });

  it('offers exactly two tabs, because there is no volume to rank activity by', () => {
    const f = mount({ rows: [] });
    const labels = [...(f.nativeElement as HTMLElement).querySelectorAll('[role="tab"]')]
      .map((t) => t.textContent?.trim());
    expect(labels).toEqual(['Top gainers', 'Top losers']);
  });

  it('excludes unpriced symbols from both tabs rather than ranking them as zero', () => {
    const f = mount({ rows: [tape({ symbol: 'A', change_pct: null }), tape({ symbol: 'B', change_pct: 1 })] });
    expect(symbols(f)).toEqual(['B']);
  });
});

/* -- v256 §1 -- the list slides from the side of travel; the strip stays put -- */

describe('market movers list slides (v256 §1)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });
  const pane = (f: ComponentFixture<MarketMovers>) =>
    (f.nativeElement as HTMLElement).querySelector('.movers-pane') as HTMLElement;
  const rows = [tape({ symbol: 'A', change_pct: 2.69 }), tape({ symbol: 'D', change_pct: -3.4 })];

  it('wraps only the list in the clipping slide host, the strip outside it', () => {
    const f = mount({ rows });
    TestBed.tick();
    expect(pane(f).classList).toContain('sb-tab-slide');
    expect(pane(f).querySelector('sb-tab-bar')).toBeNull();
    expect([...pane(f).children].map((c) => `${c.tagName.toLowerCase()}.${c.classList[0]}`)).toEqual(['ul.movers']);
    expect(pane(f).previousElementSibling!.tagName.toLowerCase()).toBe('sb-tab-bar');
    expect(pane(f).hasAttribute('data-travel')).toBe(false);
  });

  it('slides losers in from the right and gainers back from the left, on the same list', () => {
    const f = mount({ rows });
    TestBed.tick();
    const list = pane(f).querySelector(':scope > ul.movers')!;
    click(f, 'losers');
    TestBed.tick();
    expect(pane(f).getAttribute('data-travel')).toBe('right');
    expect(list.classList).toContain('slide-right');
    expect(symbols(f)).toEqual(['D']);
    click(f, 'gainers');
    TestBed.tick();
    expect(pane(f).getAttribute('data-travel')).toBe('left');
    expect(pane(f).querySelector(':scope > ul.movers')).toBe(list);
    expect([...list.classList].filter((c) => c.startsWith('slide-'))).toEqual(['slide-left']);
  });
});
