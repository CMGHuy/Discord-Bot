import { HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ChartStore } from '../../stores/chart.store';
import { TradeDetailStore } from '../../stores/trade-detail.store';
import { installMatchMediaPolyfill } from '../../testing/match-media-polyfill';
import { expectSameFromMemory, goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { PlanDetail } from './plan-detail';

const PLAN_ID = '44444444-4444-4444-8444-444444444444';
const PLAN = {
  id: PLAN_ID, origin: 'plan', status: 'PENDING', ticker: 'AAPL', direction: 'bullish', strategy: 'VWAP',
  horizon: '2w', tier: 'A', badge: 'VALIDATED', confidence_level: 4, confidence_score: 78, quality_score: 80,
  entry: 100, stop_loss: 95, target: 110, target2: null, risk_reward: 2, shares: 10, open_shares: null,
  position_value: null, current_price: null, current_price_stale: false, exit_price: null,
  realized_pnl_amount: null, pnl_pct: null, r_multiple: null, held_hours: null, opened_at: null, closed_at: null,
  has_note: false, progress_pct: null, entry_pct: null, progress_band: null, blink_seconds: null, status_label: 'Pending',
  detail: {
    trade_id: PLAN_ID, note: null, created_at: '2026-11-26T14:00:00+00:00', plan_source: 'scan',
    entry_type: 'stop_entry', trigger_price: 101.5, expiry_bars: 5, tp1_fraction: 0.5,
    explanation: 'Price reclaimed the 50-day.', confirmed_by: [{ strategy: 'VWAP', horizon_key: '2w' }],
    target_sources: [], stop_sources: [], target2_sources: [], confidence_breakdown: {}, quality_breakdown: [],
    status_history: [], legs: [], legs_realized: [],
  },
};

installMatchMediaPolyfill();

describe('PlanDetail from page memory renders identically (v249 § 1)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    // jsdom has no canvas: drop lightweight-charts' animation-frame draw (as dashboard.spec.ts does).
    vi.spyOn(window, 'requestAnimationFrame').mockReturnValue(0);
    TestBed.configureTestingModule({ providers: goldenProviders() });
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('replays its route load into the same render', async () => {
    const result = await expectSameFromMemory({
      key: `/plans/${PLAN_ID}`, staleOn: (event) => event === 'trades' || event === 'journal',
      providers: [TradeDetailStore, ChartStore], component: PlanDetail,
      setup: (fixture) => fixture.componentRef.setInput('id', PLAN_ID),
      load: (injector) => {
        const store = injector.get(TradeDetailStore);
        store.setId(PLAN_ID, false);
        return store.resolve();
      },
      // The open background pass raises `loading` over the replayed data: that belongs to
      // the refresh, like the as-of mark.
      // The chart is the component's own follow-up read, opened after `respond`: fail it the same
      // way before every capture, or only the memory visit would have it answered.
      afterRender: (fixture) => {
        patchState(unprotected(fixture.componentRef.injector.get(TradeDetailStore)), { loading: false });
        TestBed.inject(HttpTestingController)
          .match((request) => request.url.startsWith('/api/v1/market/chart/'))
          .forEach((request) => request.flush(
            { error: { code: 'unavailable', message: 'not fed by this golden' } },
            { status: 503, statusText: 'Service Unavailable' },
          ));
      },
      respond: respondWith({ [`/api/v1/trades/${PLAN_ID}`]: PLAN }),
    });
    // Taken from the body: an unapplied replay would not carry it.
    expect(result.memory).toContain('Price reclaimed the 50-day.');
  });
});
