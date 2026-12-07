import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { PageMemoryService } from '../../routing/page-memory.service';
import { TradesStore } from '../../stores/trades.store';
import { goldenProviders, renderFreshThenFromMemory, respondWith } from '../../testing/page-memory-golden';
import { Trades } from './trades';

const QUERY = { page: 2, per_page: 10, ticker: 'AAPL' };
const ROW = {
  id: 't11', origin: 'plan', status: 'CLOSED', ticker: 'AAPL', direction: 'bullish', strategy: 'VWAP',
  horizon: '2w', tier: 'A', badge: 'VALIDATED', confidence_level: 4, confidence_score: 78, quality_score: 80,
  entry: 100, stop_loss: 95, target: 110, target2: null, banked_fraction: null, banked_exit_price: null,
  banked_r: null, risk_reward: 2, shares: 5, open_shares: null, position_value: null, current_price: null,
  current_price_stale: false, exit_price: 110, realized_pnl_amount: 50, pnl_pct: 10, r_multiple: 2,
  held_hours: 30, opened_at: '2026-11-20T14:00:00Z', closed_at: '2026-11-21T20:00:00Z', has_note: false, today: false,
  created_at: '2026-11-20T13:00:00Z', trigger_price: null, follow_score: null, progress_pct: null, entry_pct: null,
  progress_band: null, blink_seconds: null, status_label: 'CLOSED', target_is_banked_tp1: false,
  stop_kind: 'risk', bar_kind: 'none', floor_r: null, price_r: null, headroom_r: null,
  distance_to_trigger_r: null, bars_to_expiry: null, leg_index: 0, leg_total: 1,
};

describe('Trades background swap keeps what the partner was doing (v249 § 7)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    TestBed.configureTestingModule({ providers: goldenProviders() });
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('keeps the page, the filter, the expanded row and the row nodes through the swap', async () => {
    let row: Element | null = null;
    let before: unknown = null;
    let scrollTo: ReturnType<typeof vi.spyOn> | null = null;
    await renderFreshThenFromMemory({
      key: '/trades?page=2&ticker=AAPL', staleOn: (event) => event === 'trades', providers: [TradesStore], component: Trades,
      // The component builds its query from the URL inputs, as the router would bind them.
      setup: (fixture) => {
        fixture.componentRef.setInput('page', '2');
        fixture.componentRef.setInput('per_page', '10');
        fixture.componentRef.setInput('ticker', 'AAPL');
      },
      load: (injector) => {
        const store = injector.get(TradesStore);
        store.setQuery(QUERY, false);
        return store.resolve();
      },
      respond: respondWith({ '/api/v1/trades': { items: [ROW, { ...ROW, id: 't12' }], total: 12, page: 2, per_page: 10 } }),
      onMemory: (fixture) => {
        expect(TestBed.inject(PageMemoryService).served()).not.toBeNull();
        const el = fixture.nativeElement as HTMLElement;
        row = el.querySelector('tbody tr.row');
        before = fixture.componentRef.injector.get(TradesStore).query();
        el.querySelector<HTMLButtonElement>('button.detail-toggle')!.click();
        fixture.detectChanges();
        expect(el.querySelector('button.detail-toggle')!.getAttribute('aria-expanded')).toBe('true');
        scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => undefined);
      },
      afterSwap: (fixture) => {
        const el = fixture.nativeElement as HTMLElement;
        const store = fixture.componentRef.injector.get(TradesStore);
        expect(TestBed.inject(PageMemoryService).served()).toBeNull();
        expect(store.loading()).toBe(false);
        expect(store.query()).toMatchObject(QUERY);
        expect(store.query()).toEqual(before);
        expect(store.data()?.page).toBe(2);
        expect(row).not.toBeNull();
        expect(el.querySelector('tbody tr.row')).toBe(row);
        expect(el.querySelector('button.detail-toggle')!.getAttribute('aria-expanded')).toBe('true');
        expect(scrollTo).not.toHaveBeenCalled();
      },
    });
  });
});
