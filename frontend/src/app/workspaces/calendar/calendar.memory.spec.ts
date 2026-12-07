import { TestBed } from '@angular/core/testing';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';

import { CalendarStore } from '../../stores/calendar.store';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { expectSameFromMemory, goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { Calendar } from './calendar';

const DAY = { date: '2026-08-03', net_pnl_amount: 30, net_r: 1.2, trade_count: 2, win_rate: 50 };
const CALENDAR = {
  as_of: '2026-08-10T12:00:00Z', month: '2026-08', days: [DAY],
  totals: { net_pnl_amount: 30, net_r: 1.2, trade_count: 2, win_rate: 50 },
  longest_hold: { ticker: 'AAPL', trade_id: 't1', plan_id: null, opened_at: '2026-07-01T14:00:00Z', closed_at: '2026-07-13T18:00:00Z', held_hours: 292 },
  day_of_week: [{ weekday: 'Mon', avg_pnl_amount: 15, avg_r: 0.6, win_rate: 50, trade_count: 2 }],
  month_day_of_week: [{ weekday: 'Mon', avg_pnl_amount: 30, avg_r: 1.2, win_rate: 100, trade_count: 1 }],
  best_day: DAY, worst_day: DAY, streak: { direction: 'winning', days: 1 },
  filters: { strategies: ['VWAP'], horizons: ['2w'] },
};

describe('Calendar from page memory renders identically (v249 § 1)', () => {
  beforeAll(() => installDialogPolyfill());
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    TestBed.configureTestingModule({ providers: goldenProviders() });
  });
  afterEach(() => vi.useRealTimers());

  it('replays its route load into the same render', async () => {
    const result = await expectSameFromMemory({
      key: '/calendar?month=2026-08', staleOn: (event) => event === 'trades', providers: [CalendarStore], component: Calendar,
      load: (injector) => {
        const store = injector.get(CalendarStore);
        store.applyUrl({ month: '2026-08', strategy: null, horizon: null });
        return store.resolve();
      },
      // The open background pass raises `loading` over the replayed data: that belongs to
      // the refresh, like the as-of mark.
      afterRender: (fixture) =>
        patchState(unprotected(fixture.componentRef.injector.get(CalendarStore)), { loading: false }),
      respond: respondWith({ '/api/v1/calendar/pnl': CALENDAR }),
    });
    // Taken from the body: an unapplied replay would not carry it.
    expect(result.memory).toContain('AAPL');
  });
});
