import { TestBed } from '@angular/core/testing';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ChartStore } from '../../stores/chart.store';
import { TradeDetailStore } from '../../stores/trade-detail.store';
import { expectSameFromMemory, goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { AttentionService } from '../../ui/attention/attention.service';
import { TradeDetail } from './trade-detail';

const ID = 'ffffffffffffffff';
const TRADE = {
  id: ID, origin: 'plan', status: 'ACTIVE', ticker: 'AAPL', direction: 'bullish', strategy: 'RSI Divergence',
  horizon: '4w', tier: 'A', badge: 'VALIDATED', confidence_level: 4, confidence_score: 78, quality_score: 80,
  entry: 100, stop_loss: 95, target: 110, target2: 118, risk_reward: 2, shares: 10, open_shares: 10,
  position_value: 1000, current_price: 105, current_price_stale: false, exit_price: null, realized_pnl_amount: null,
  pnl_pct: 5, r_multiple: null, held_hours: 30, opened_at: '2026-11-25T14:05:00Z', closed_at: null, has_note: false,
  progress_pct: 66, entry_pct: 33, progress_band: 'toward_target', blink_seconds: null, status_label: 'Moving toward target',
  detail: {
    trade_id: ID, note: null, created_at: '2026-11-25T09:30:00Z', plan_source: 'scan', entry_type: 'stop',
    trigger_price: 101.5, tp1_fraction: 0.5, breakeven_trigger_fraction: 0.6,
    explanation: 'Price reclaimed the 50-day after a three-week base.',
    confirmed_by: [{ strategy: 'VWAP', horizon_key: '2w' }], target_sources: ['Fib 1.618'], stop_sources: ['Swing low'],
    target2_sources: [], confidence_breakdown: {}, quality_breakdown: [['Badge', 15]],
    status_history: [{ status: 'ACTIVE', reason: 'trigger filled', at: '2026-11-25T14:05:00Z' }],
    legs: [], legs_realized: [], sizing_mode: 'risk_pct', working_stop: 99,
  },
};

describe('TradeDetail from page memory renders identically (v249 § 1)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    // The halo plays once per page load, so only the fresh visit could carry it: an
    // animation, not the page.
    vi.spyOn(AttentionService.prototype, 'requestHalo').mockImplementation(() => undefined);
    TestBed.configureTestingModule({ providers: goldenProviders() });
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('replays its route load into the same render', async () => {
    const result = await expectSameFromMemory({
      key: `/trades/${ID}`, staleOn: (event) => event === 'trades' || event === 'journal',
      providers: [TradeDetailStore, ChartStore], component: TradeDetail,
      setup: (fixture) => {
        fixture.componentRef.setInput('id', ID);
        fixture.componentRef.setInput('tab', 'why');
      },
      load: (injector) => {
        const store = injector.get(TradeDetailStore);
        store.setId(ID, false);
        return store.resolve();
      },
      // The open background pass raises `loading` over the replayed data: that belongs to
      // the refresh, like the as-of mark.
      afterRender: (fixture) =>
        patchState(unprotected(fixture.componentRef.injector.get(TradeDetailStore)), { loading: false }),
      respond: respondWith({ [`/api/v1/trades/${ID}`]: TRADE }),
    });
    // Taken from the body: an unapplied replay would not carry it.
    expect(result.memory).toContain('three-week base');
  });
});
