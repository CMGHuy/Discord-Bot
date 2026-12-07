import { TestBed } from '@angular/core/testing';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { afterEach, beforeEach, describe, it, vi } from 'vitest';

import { DASHBOARD_PAGE_KEY, DASHBOARD_STALE_ON, DashboardStore } from '../../stores/dashboard.store';
import { EquityCandlesStore } from '../../stores/equity-candles.store';
import { equityCandlesStoreStub } from '../../testing/equity-candles-store.stub';
import { installMatchMediaPolyfill } from '../../testing/match-media-polyfill';
import { expectSameFromMemory, goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { Dashboard } from './dashboard';

const DASHBOARD = {
  account_balance: 10000, open_pnl_pct: 1.2, open_pnl_amount: 120,
  heat_enforced_pct: 3, risk_of_loss_pct: 1, risk_of_loss_amount: 100, risk_cap_pct: 20,
  open_trades: 2, avg_confidence: 3.5, win_rate: 55, expectancy_r: 0.2,
  equity_30d: { points: [] }, position_premium: {}, lifecycle: {}, scope: 'all',
};

installMatchMediaPolyfill();

describe('Dashboard from page memory renders identically (v249 § 1)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    // jsdom has no canvas: drop lightweight-charts' animation-frame draw (as dashboard.spec.ts does).
    vi.spyOn(window, 'requestAnimationFrame').mockReturnValue(0);
    TestBed.configureTestingModule({
      providers: goldenProviders([{ provide: EquityCandlesStore, useValue: equityCandlesStoreStub(null) }]),
    });
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('the store opens the page itself; a revisit inside 60 s replays the same render', async () => {
    await expectSameFromMemory({
      key: DASHBOARD_PAGE_KEY, staleOn: DASHBOARD_STALE_ON, providers: [DashboardStore], component: Dashboard,
      // The open background pass raises `loading` over the replayed data (refresh chip,
      // spinners): that belongs to the refresh, like the as-of mark.
      afterRender: (fixture) =>
        patchState(unprotected(fixture.componentRef.injector.get(DashboardStore)), { loading: false }),
      respond: respondWith({
        '/api/v1/dashboard': DASHBOARD,
        '/api/v1/trades': { items: [], total: 0, page: 1, per_page: 10 },
      }),
    });
  });
});
