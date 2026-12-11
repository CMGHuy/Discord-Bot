import { TestBed } from '@angular/core/testing';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';

import { WatchlistStore } from '../../stores/watchlist.store';
import { goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { Watchlist } from './watchlist';
import { describePageMemoryContract } from '../../../testing/page-memory.contract';

// `next_earnings_date` is set so the store's earnings follow-up never fires an unremembered read.
const TICKER = {
  symbol: 'AAPL', company_name: 'Apple Inc.', open_trades: 1, closed_trades: 3,
  next_earnings_date: '2026-12-01', next_earnings_datetime: null, price: 190, as_of: '2026-11-26T14:59:00Z',
  change_1d_pct: 0.5, change_1w_pct: 1.2, change_1m_pct: 2.4, spark: [],
  signal: { state: 'none', score: null, horizon: null, strategy: null },
};

describePageMemoryContract('Watchlist', () => ({
  configure: () => {
    TestBed.configureTestingModule({ providers: goldenProviders() });
  },
  golden: {
    key: '/watchlist', staleOn: (event) => event === 'watchlist', providers: [WatchlistStore], component: Watchlist,
    load: (injector) => injector.get(WatchlistStore).resolve(),
    // The open background pass raises `loading` over the replayed data: that belongs to
    // the refresh, like the as-of mark.
    afterRender: (fixture) =>
      patchState(unprotected(fixture.componentRef.injector.get(WatchlistStore)), { loading: false }),
    respond: respondWith({ '/api/v1/watchlist/tickers': { tickers: [TICKER] } }),
  },
  memoryContains: ['Apple Inc.'],
}));
