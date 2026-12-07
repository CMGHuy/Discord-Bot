import { TestBed } from '@angular/core/testing';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { AnalyticsStore } from '../../stores/analytics.store';
import { expectSameFromMemory, goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { Analytics } from './analytics';

const PERFORMANCE = {
  totals: { total: 40, open: 6, closed: 34 },
  relocated: { wins: 21, losses: 13, avg_realized_pct: 1.84, best_trade_pct: 12.5, worst_trade_pct: -6.1, avg_holding_days: 9.2 },
  win_rate: 61.8, win_rate_n: 34, expectancy_r: 0.42, expectancy_n: 34, by_confidence: {},
  range: { from: null, to: null, span_years: 2.5, n: 34 },
  derived: { avg_win_pct: 4.2, avg_loss_pct: -2.1, total_return_pct: 18.4, annualised_return_pct: 7.1, calmar: 1.3,
    volatility_ann_pct: 22.6, trades_per_month: 1.1, pct_in_market: 44.5, sharpe_ann: 0.94, sortino_ann: null,
    win_rate: 61.8, expectancy_r: 0.42 },
  distributions: { returns: [{ lo: -6.1, hi: 4.1, count: 13 }], r_multiples: [{ lo: -1.0, hi: 2.4, count: 34 }] },
};

describe('Analytics from page memory renders identically (v249 § 1)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    TestBed.configureTestingModule({ providers: goldenProviders() });
  });
  afterEach(() => vi.useRealTimers());

  it('Overview replays its performance read (page entry and shared read) into the same render', async () => {
    const result = await expectSameFromMemory({
      key: '/insights/analytics?tab=overview', staleOn: (event) => event === 'analytics',
      providers: [AnalyticsStore], component: Analytics,
      load: (injector) => injector.get(AnalyticsStore).resolveTab('overview'),
      // The open background pass raises `loading` over the replayed figures: that belongs
      // to the refresh, like the as-of mark.
      afterRender: (fixture) =>
        patchState(unprotected(fixture.componentRef.injector.get(AnalyticsStore)), { loading: false }),
      respond: respondWith({ '/api/v1/analytics/performance': PERFORMANCE }),
    });
    expect(result.memory).toContain('61.8');
  });
});
