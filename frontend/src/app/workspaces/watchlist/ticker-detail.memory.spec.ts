import { Component, input } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ChartStore } from '../../stores/chart.store';
import { TradesStore } from '../../stores/trades.store';
import { expectSameFromMemory, goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { TradeChart } from '../../ui/chart/trade-chart';
import { TICKER_TRADES_CAP, TickerDetail } from './ticker-detail';

@Component({ selector: 'sb-trade-chart', template: '' })
class ChartStub { readonly data = input<unknown>(null); readonly chartKey = input<string>('trade'); readonly live = input<unknown>(null); }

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

describe('TickerDetail from page memory renders identically (v249 § 1)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    TestBed.configureTestingModule({ providers: goldenProviders() });
    TestBed.overrideComponent(TickerDetail, { remove: { imports: [TradeChart] }, add: { imports: [ChartStub] } });
  });
  afterEach(() => vi.useRealTimers());

  it('replays its route load into the same render', async () => {
    const result = await expectSameFromMemory({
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
      respond: respondWith({ '/api/v1/trades': { items: [ROW], total: 1, page: 1, per_page: TICKER_TRADES_CAP } }),
    });
    // Taken from the body: an unapplied replay would not carry it.
    expect(result.memory).toContain('ACTIVE');
  });
});
