import { Component, input } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { afterEach, beforeEach, describe, it, vi } from 'vitest';

import { ChartStore } from '../../stores/chart.store';
import { TradesStore } from '../../stores/trades.store';
import { expectSameFromMemory, goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { TradeChart } from '../../ui/chart/trade-chart';
import { TICKER_TRADES_CAP, TickerDetail } from './ticker-detail';

@Component({ selector: 'sb-trade-chart', template: '' })
class ChartStub { readonly data = input<unknown>(null); }

describe('TickerDetail from page memory renders identically (v249 § 1)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    TestBed.configureTestingModule({ providers: goldenProviders() });
    TestBed.overrideComponent(TickerDetail, { remove: { imports: [TradeChart] }, add: { imports: [ChartStub] } });
  });
  afterEach(() => vi.useRealTimers());

  it('replays its route load into the same render', async () => {
    await expectSameFromMemory({
      key: '/watchlist/AAPL', staleOn: (event) => event === 'scan' || event === 'trades' || event === 'watchlist',
      providers: [TradesStore, ChartStore], component: TickerDetail,
      setup: (fixture) => fixture.componentRef.setInput('symbol', 'AAPL'),
      load: (injector) => {
        const store = injector.get(TradesStore);
        store.setQuery({ ticker: 'AAPL', sort: '-opened_at', page: 1, per_page: TICKER_TRADES_CAP }, false);
        return store.resolve();
      },
      // The open background pass raises `loading` over the replayed data: that belongs to
      // the refresh, like the as-of mark.
      afterRender: (fixture) =>
        patchState(unprotected(fixture.componentRef.injector.get(TradesStore)), { loading: false }),
      respond: respondWith({ '/api/v1/trades': { items: [], total: 0, page: 1, per_page: TICKER_TRADES_CAP } }),
    });
  });
});
