import { TestBed } from '@angular/core/testing';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { PageMemoryService } from '../../routing/page-memory.service';
import { LiveValuesStore } from '../../stores/live-values.store';
import { TradesStore } from '../../stores/trades.store';
import { FakeLiveValues } from '../../testing/fake-live-values';
import { expectSameFromMemory, goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { AttentionService } from '../../ui/attention/attention.service';
import { Trades } from './trades';

const KEY = '/trades?page=1';
const ROW = {
  id: 't1', origin: 'plan', status: 'ACTIVE', ticker: 'AAPL', direction: 'bullish', strategy: 'VWAP',
  horizon: '2w', tier: 'A', badge: 'VALIDATED', confidence_level: 4, confidence_score: 78, quality_score: 80,
  entry: 100, stop_loss: 95, target: 110, target2: null, banked_fraction: null, banked_exit_price: null,
  banked_r: null, risk_reward: 2, shares: 5, open_shares: 5, position_value: 500, current_price: 102,
  current_price_stale: false, exit_price: null, realized_pnl_amount: null, pnl_pct: 2, r_multiple: null,
  held_hours: 30, opened_at: '2026-11-25T14:00:00Z', closed_at: null, has_note: false, today: false,
  created_at: '2026-11-25T13:00:00Z', trigger_price: null, follow_score: null, progress_pct: 20, entry_pct: 0,
  progress_band: 'toward_target', blink_seconds: null, status_label: 'Open', target_is_banked_tp1: false,
  stop_kind: 'risk', bar_kind: 'none', floor_r: null, price_r: null, headroom_r: null,
  distance_to_trigger_r: null, bars_to_expiry: null, leg_index: 0, leg_total: 1,
};

describe('Trades from page memory renders identically (v249 § 1)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    // The halo plays once per page load, so only the fresh visit could carry it: an
    // animation, not the page. The resting attention classes are still compared.
    vi.spyOn(AttentionService.prototype, 'requestHalo').mockImplementation(() => undefined);
    TestBed.configureTestingModule({ providers: goldenProviders() });
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('replays the same rows, live price overlaid, and never remembers the overlaid price', async () => {
    const result = await expectSameFromMemory({
      key: KEY, staleOn: (event) => event === 'trades', providers: [TradesStore], component: Trades,
      load: (injector) => {
        const store = injector.get(TradesStore);
        store.setQuery({ page: 1, per_page: 10 }, false);
        return store.resolve();
      },
      setup: () => (TestBed.inject(LiveValuesStore) as unknown as FakeLiveValues)
        .set('AAPL', { price: 104, as_of: '2026-11-26T14:59:00Z' }),
      // The open background pass raises `loading` over the replayed rows (refresh chip,
      // aria-busy): that belongs to the refresh, like the as-of mark.
      afterRender: (fixture) =>
        patchState(unprotected(fixture.componentRef.injector.get(TradesStore)), { loading: false }),
      respond: respondWith({ '/api/v1/trades': { items: [ROW], total: 1, page: 1, per_page: 10 } }),
    });
    expect(result.memory).toContain('104');
    const entry = TestBed.inject(PageMemoryService).hit(KEY)!;
    const [body] = [...entry.bodies.values()] as { items: { current_price: number }[] }[];
    expect(body.items[0].current_price).toBe(102);
  });
});
