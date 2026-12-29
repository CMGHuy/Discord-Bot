import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { HttpInterceptorFn, HttpRequest, provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  TestRequest,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { provideLocationMocks } from '@angular/common/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { Router, provideRouter, withComponentInputBinding } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { of } from 'rxjs';
import { describe, expect, it } from 'vitest';

import { LiveValuesStore } from '../../stores/live-values.store';
import { FakeLiveValues } from '../../testing/fake-live-values';

import {
  authInterceptor,
  errorInterceptor,
  loadingInterceptor,
} from '../../api/interceptors';
import { CalendarTrade, MarketMeta, PnlCalendar } from '../../api/models';
import { PageLoader } from '../../routing/page-loader.service';
import { pageMemoryInterceptor } from '../../routing/page-memory.interceptor';
import { BACKGROUND_REFRESH_INFO } from '../../routing/route-loading.service';
import { PreferencesStore } from '../../stores/preferences.store';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { ViewportService } from '../../ui/breakpoints';
import { componentCss } from '../../ui/testing/component-css';
import { viewportStub } from '../../ui/testing/viewport-stub';
import { Calendar } from './calendar';
import { calendarRoutes } from './calendar.routes';
import { CalendarStore } from '../../stores/calendar.store';
import { PageMemoryService } from '../../routing/page-memory.service';
import { fxMissingText } from '../analytics/scope-bar';
import { PAPER_CAPTION } from './day/day-copy';
import { By } from '@angular/platform-browser';
import { Async } from '../../ui/async';
import { RouteTitleService } from '../../routing/route-title.service';
import { PERFORMANCE_CAVEAT, StatTile } from '../../ui/stat-tile';
import { describeFirstLoadStatesContract } from '../../../testing/first-load-states.contract';

const SNAP_META: MarketMeta = {
  as_of: '2026-10-29', refreshing: false, stale_count: 0, missing_count: 0, incomplete: false,
  computed_at: '2026-10-29T14:00:00Z', stale_inputs: false, source: 'snapshot', error: null,
};
const REQ_META: MarketMeta = {
  ...SNAP_META, computed_at: null, source: 'request', as_of: '2026-10-28', missing_count: 1, incomplete: true,
};

const RESPONSE: PnlCalendar = {
  as_of: '2026-08-10T12:00:00Z',
  month: '2026-08',
  days: [
    { date: '2026-08-03', net_pnl_amount: 30, net_r: 1.2, trade_count: 2, win_rate: 50 },
    { date: '2026-08-05', net_pnl_amount: -90, net_r: -1.8, trade_count: 1, win_rate: 0 },
  ],
  totals: { net_pnl_amount: -60, net_r: -0.6, trade_count: 3, win_rate: 33.33 },
  longest_hold: { ticker: 'AAPL', trade_id: 't1', plan_id: null, opened_at: '2026-07-01T14:00:00Z', closed_at: '2026-07-13T18:00:00Z', held_hours: 292 },
  day_of_week: [
    { weekday: 'Mon', avg_pnl_amount: 15, avg_r: 0.6, win_rate: 50, trade_count: 2 },
    { weekday: 'Tue', avg_pnl_amount: null, avg_r: null, win_rate: null, trade_count: 0 },
    { weekday: 'Wed', avg_pnl_amount: -90, avg_r: -1.8, win_rate: 0, trade_count: 1 },
    { weekday: 'Thu', avg_pnl_amount: null, avg_r: null, win_rate: null, trade_count: 0 },
    { weekday: 'Fri', avg_pnl_amount: null, avg_r: null, win_rate: null, trade_count: 0 },
  ],
  month_day_of_week: [
    { weekday: 'Mon', avg_pnl_amount: 30, avg_r: 1.2, win_rate: 100, trade_count: 1 },
    { weekday: 'Tue', avg_pnl_amount: null, avg_r: null, win_rate: null, trade_count: 0 },
    { weekday: 'Wed', avg_pnl_amount: null, avg_r: null, win_rate: null, trade_count: 0 },
    { weekday: 'Thu', avg_pnl_amount: null, avg_r: null, win_rate: null, trade_count: 0 },
    { weekday: 'Fri', avg_pnl_amount: null, avg_r: null, win_rate: null, trade_count: 0 },
  ],
  best_day: { date: '2026-08-03', net_pnl_amount: 30, net_r: 1.2, trade_count: 2, win_rate: 50 },
  worst_day: { date: '2026-08-05', net_pnl_amount: -90, net_r: -1.8, trade_count: 1, win_rate: 0 },
  streak: { direction: 'losing', days: 1 },
  filters: { strategies: ['EMA20', 'VWAP'], horizons: ['3m', '4w'] },
};

/**
 * Stand the component up and pin it to August 2026.
 *
 * The store's first load asks for whatever month the machine clock is in,
 * so it is answered and then followed by an explicit `setMonth('2026-08')`.
 * Without that second step the grid geometry would be laid out for the
 * current month while `dayIndex` held August dates, and every
 * `[data-date]` lookup below would miss for reasons that have nothing to
 * do with the code under test.
 */
export function seed(payload: PnlCalendar = RESPONSE): ComponentFixture<Calendar> {
  // The day drawer is a real `<dialog>`, and jsdom implements neither
  // showModal() nor close(); see the polyfill for why `<dialog>` stays.
  installDialogPolyfill();
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideRouter([]),
      provideHttpClient(
        withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor]),
      ),
      provideHttpClientTesting(),
      { provide: LiveValuesStore, useClass: FakeLiveValues },
      CalendarStore,
      // v277 §2.2: the month row's selects are driven as native selects.
      { provide: ViewportService, useValue: viewportStub('md') },
    ],
  });
  const fixture = TestBed.createComponent(Calendar);
  TestBed.inject(CalendarStore).load();
  fixture.detectChanges();

  const backend = TestBed.inject(HttpTestingController);
  backend.expectOne((r) => r.url === '/api/v1/calendar/pnl').flush(payload);

  fixture.componentInstance.store.setMonth('2026-08');
  backend.expectOne((r) => r.params.get('month') === '2026-08').flush(payload);
  fixture.detectChanges();
  return fixture;
}

const el = (fixture: ComponentFixture<Calendar>) =>
  fixture.nativeElement as HTMLElement;

describe('Calendar grid', () => {
  it('renders the month grid', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el(fixture).querySelector('.grid')).not.toBeNull();
  });

  it('drops the day-detail side pane -- the drawer already covers it', async () => {
    // It used to sit beside the grid and, unselected, only ever said
    // "Select a day to inspect its trades" -- a permanently half-empty box
    // duplicating what clicking a day already opens in the drawer.
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el(fixture).querySelector('.day-pane')).toBeNull();
    expect(el(fixture).textContent).not.toContain('Select a day to inspect its trades');
  });

  it('renders full weeks of seven cells', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();

    // August 2026 starts on a Saturday and runs 31 days, so the grid is six
    // rows: 5 leading cells + 31 + 6 trailing = 42.
    const rows = el(fixture).querySelectorAll('.week');
    expect(rows).toHaveLength(6);
    rows.forEach((row) => expect(row.querySelectorAll('.cell')).toHaveLength(7));
    // The first cell is the Monday before the 1st.
    expect(rows[0].querySelector('.cell')?.getAttribute('data-date')).toBe('2026-07-27');
  });

  it('shows money by default, not R', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();

    const cell = el(fixture).querySelector('.cell[data-date="2026-08-03"] .value');
    expect(cell?.textContent).toContain('30');
    expect(cell?.textContent).not.toContain('R');
  });

  it('switches every cell to R when the metric toggles', async () => {
    const fixture = seed();
    await fixture.whenStable();

    fixture.componentInstance.store.setMetric('r');
    fixture.detectChanges();

    const cell = el(fixture).querySelector('.cell[data-date="2026-08-03"] .value');
    expect(cell?.textContent).toContain('R');
  });

  it('marks a selected calendar day with an accessible pressed state', async () => {
    const fixture = seed();
    await fixture.whenStable();
    const cell = el(fixture).querySelector('.cell[data-date="2026-08-03"]')!;
    (cell.querySelector('button') as HTMLButtonElement).click();
    fixture.detectChanges();

    expect(fixture.componentInstance.store.selectedDay()).toBe('2026-08-03');
    expect(cell.classList.contains('selected')).toBe(true);
    expect(cell.querySelector('button')?.getAttribute('aria-pressed')).toBe('true');
  });

  it('signs the cell class so colour follows the displayed number', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();

    const win = el(fixture).querySelector('.cell[data-date="2026-08-03"]');
    const loss = el(fixture).querySelector('.cell[data-date="2026-08-05"]');
    expect(win?.classList.contains('pos')).toBe(true);
    expect(loss?.classList.contains('neg')).toBe(true);
  });

  it('renders the weekend as inert but a quiet trading day as a clickable "0"', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();

    // 2026-08-01 is a Saturday; 2026-08-04 is a Tuesday with no closes.
    const weekend = el(fixture).querySelector('.cell[data-date="2026-08-01"]');
    const quiet = el(fixture).querySelector('.cell[data-date="2026-08-04"]');
    expect(weekend?.classList.contains('weekend')).toBe(true);
    expect(weekend?.querySelector('button')).toBeNull();
    expect(quiet?.classList.contains('weekend')).toBe(false);
    expect(quiet?.classList.contains('pos')).toBe(false);
    expect(quiet?.classList.contains('neg')).toBe(false);
    // A quiet trading day IS clickable (2026-09-14): "0" beats a blank cell,
    // and the drawer already reads correctly for a day with nothing in it.
    const button = quiet?.querySelector('button');
    expect(button).not.toBeNull();
    expect(button?.textContent).toContain('0');
  });

  it('offers the strategy and horizon vocabularies from the payload', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();

    expect(fixture.componentInstance.store.strategyOptions()).toEqual([
      { value: 'EMA20', label: 'EMA20' },
      { value: 'VWAP', label: 'VWAP' },
    ]);
  });
});

describe('Calendar summary strip', () => {
  it("shows the visible month's pooled totals", async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();

    const strip = el(fixture).querySelector('.totals');
    expect(strip?.textContent).toContain('60');   // net -60
    expect(strip?.textContent).toContain('3');    // 3 trades
    expect(strip?.textContent).toContain('33');   // 33.33% WR
  });

  it('lists all five weekdays even where there is no data', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();

    const rows = el(fixture).querySelectorAll('.weekday-panel:not(.month-weekday-panel) .dow-row');
    expect(rows).toHaveLength(5);
    expect(rows[0].textContent).toContain('Mon');
    // Tuesday has n=0 and must read as absent, never as 0.00.
    expect(rows[1].textContent).toContain('—');
  });

  /** The Longest holding time tile, inside the summary group. */
  const holdTile = (fixture: ReturnType<typeof seed>) =>
    el(fixture).querySelector<HTMLElement>('.totals sb-stat-tile.longest-hold')!;

  it('shows the longest holding time as a tile in the summary group: 292h reads as 12d 4h, ticker beneath', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();

    const tile = holdTile(fixture);
    expect(tile.querySelector('.label')!.textContent!.trim()).toBe('Longest holding time');
    expect(tile.querySelector('.value')!.textContent).toContain('12d 4h');
    expect(tile.querySelector('.hint')!.textContent!.trim()).toBe('AAPL');
    expect(el(fixture).querySelectorAll('.totals sb-stat-tile')).toHaveLength(8);
    // No separate panel any more.
    expect(el(fixture).textContent).not.toContain('Longest hold this month');
  });

  it('formats a hold in hours under a day and in days plus hours from a day up', async () => {
    const label = async (held_hours: number): Promise<string> => {
      const hold = { ...RESPONSE.longest_hold!, held_hours };
      const fixture = seed({ ...RESPONSE, longest_hold: hold });
      await fixture.whenStable();
      fixture.detectChanges();
      return holdTile(fixture).querySelector('.value')!.textContent!.trim();
    };
    expect(await label(7.4)).toBe('7h');
    expect(await label(23.6)).toBe('1d 0h');
    expect(await label(24)).toBe('1d 0h');
    expect(await label(50)).toBe('2d 2h');
  });

  it('shows a dash and no ticker when no trade in the month has a measurable hold', async () => {
    const fixture = seed({ ...RESPONSE, longest_hold: null });
    await fixture.whenStable();
    fixture.detectChanges();
    const tile = holdTile(fixture);
    expect(tile.querySelector('.value')!.textContent!.trim()).toBe('—');
    expect(tile.querySelector('.hint')).toBeNull();
  });

  it('reports the month-summary figures from the visible trading days', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();

    // Month-over-month stats share one row (.totals) with the live-month
    // totals now, rather than a separate .month-summary row of their own.
    const summary = el(fixture).querySelector('.totals');
    // "Month total" was the same number as "Net this month" -- one tile.
    expect(summary?.textContent).not.toContain('Month total');
    expect(summary?.textContent).toContain('Net this month');
    expect(summary?.textContent).toContain('Winning days');
    expect(summary?.textContent).toContain('1 (50%)');
    expect(summary?.textContent).toContain('Average day');
    expect(summary?.textContent).toContain('Best day');
    expect(summary?.textContent).toContain('Worst day');
  });

  it('does not turn a no-trade month into invented summary values', async () => {
    const fixture = seed({
      ...RESPONSE,
      days: [],
      totals: { net_pnl_amount: 0, net_r: 0, trade_count: 0, win_rate: null },
      streak: { direction: null, days: 0 },
      best_day: null,
      worst_day: null,
    });
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el(fixture).querySelector('.totals')).toBeNull();
  });

  it('switches the weekday table to R with the metric toggle', async () => {
    const fixture = seed();
    await fixture.whenStable();

    fixture.componentInstance.store.setMetric('r');
    fixture.detectChanges();

    const monday = el(fixture).querySelectorAll('.dow-row')[0];
    expect(monday.textContent).toContain('R');
  });
});

const TRADE: CalendarTrade = {
  trade_id: 'a'.repeat(16),
  ticker: 'AAPL',
  strategy: 'EMA20',
  horizon: '4w',
  direction: 'bullish',
  day: '2026-08-03',
  closed_at: '2026-08-03T20:00:00+00:00',
  outcome: 'win',
  pnl_amount: 50,
  r_multiple: 2,
  mfe_r: 2.4,
  mae_r: -0.3,
  exit_efficiency: 83,
  tags: ['clean-exit'],
  auto_lesson: 'Held to target.',
  plan_id: null,
  opened_at: '2026-08-01T14:30:00+00:00',
  leg_index: 0,
  leg_total: 1,
  entry_price: 100,
  exit_price: 110,
  stop_price: 95,
  tp1: 120,
  tp2: null,
  shares: 10,
  held_hours: 53.5,
  return_pct: 10,
  exit_reason: 'tp1',
};

describe('Calendar day drawer', () => {
  const openDay = async (fixture: ComponentFixture<Calendar>, trades: CalendarTrade[]) => {
    // `seed()` already pinned the month and flushed both grid requests.
    fixture.componentInstance.store.selectDay('2026-08-03');
    TestBed.inject(HttpTestingController)
      .expectOne((r) => r.url === '/api/v1/calendar/pnl/day')
      .flush({ as_of: '2026-08-10T12:00:00Z', date: '2026-08-03', trades, trade_count: trades.length,
        winners: 0, losers: 0, total_r: null, total_ccy: null,
        win_rate: null, avg_trade_r: null, worst_drawdown_r: null,
        contributors: [], detractors: [],
        context: { percentile: null, history_days: 0,
          vs_avg_day: { pnl_amount: null, r: null },
          vs_weekday_avg: { pnl_amount: null, r: null } },
        breakdown: { strategy: [], horizon: [], direction: [], exit_reason: [] } });
    await fixture.whenStable();
    fixture.detectChanges();
  };

  it('stays closed until a day is chosen', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();

    expect(el(fixture).querySelector('.day-row')).toBeNull();
  });

  it('lists every trade closed that day', async () => {
    const fixture = seed();
    await openDay(fixture, [TRADE, { ...TRADE, trade_id: 'b'.repeat(16), ticker: 'MSFT' }]);

    const rows = el(fixture).querySelectorAll('.day-row');
    expect(rows).toHaveLength(2);
    expect(rows[0].textContent).toContain('AAPL');
    expect(rows[1].textContent).toContain('MSFT');
  });

  it('lists both legs of a scaled-out trade closed that day, each labelled', async () => {
    const fixture = seed();
    await openDay(fixture, [
      { ...TRADE, leg_index: 0, leg_total: 2 },
      { ...TRADE, leg_index: 1, leg_total: 2 },
    ]);

    const rows = el(fixture).querySelectorAll('.day-row');
    expect(rows).toHaveLength(2);
    expect(rows[0].querySelector('.leg .name')?.textContent).toContain('Leg 1 of 2');
    expect(rows[1].querySelector('.leg .name')?.textContent).toContain('Leg 2 of 2');
    expect(rows[0].querySelector('.leg button')).toBeNull();   // no info icon beside the label
    // A4 audit: the Calendar counts each realised leg as a trade, and says so.
    expect(rows[0].querySelector('sb-hint [role="tooltip"]')?.textContent).toContain('count each realised leg as its own trade');
  });

  it('does not label an unsplit trade as a leg', async () => {
    const fixture = seed();
    await openDay(fixture, [TRADE]);

    expect(el(fixture).querySelector('.day-row .leg')).toBeNull();
  });

  it('shows the journal half when the join found one', async () => {
    const fixture = seed();
    await openDay(fixture, [TRADE]);

    const row = el(fixture).querySelector('.day-row');
    expect(row?.textContent).toContain('Held to target.');
    expect(row?.textContent).toContain('clean-exit');
  });

  it('omits the journal half for an unjournaled trade rather than showing blanks', async () => {
    const fixture = seed();
    await openDay(fixture, [
      { ...TRADE, tags: [], auto_lesson: null, mfe_r: null, mae_r: null, exit_efficiency: null },
    ]);

    const row = el(fixture).querySelector('.day-row');
    expect(row?.textContent).toContain('AAPL');
    expect(row?.querySelector('.lesson')).toBeNull();
    expect(row?.querySelector('.tags')).toBeNull();
  });

  it('marks the drawer MFE · MAE line for a short hold on daily bars (v228)', async () => {
    const fixture = seed();
    await openDay(fixture, [{ ...TRADE, excursion_source: 'daily', held_hours: 5.5 }]);

    const row = el(fixture).querySelector('.day-row');
    const marker = row?.querySelector('p.meta sb-excursion-est');
    expect(marker).not.toBeNull();
    expect(marker!.querySelector('.est')?.textContent?.trim()).toBe('est. (daily bars)');
  });

  it('leaves the drawer unmarked for intraday bars, long holds and unjournaled rows (v228)', async () => {
    const fixture = seed();
    await openDay(fixture, [
      { ...TRADE, excursion_source: '5min', held_hours: 5.5 },
      { ...TRADE, trade_id: 'b'.repeat(16), excursion_source: 'daily', held_hours: 53.5 },
      { ...TRADE, trade_id: 'c'.repeat(16), excursion_source: null, held_hours: 5.5,
        mfe_r: null, mae_r: null, exit_efficiency: null },
    ]);

    expect(el(fixture).querySelectorAll('.day-row')).toHaveLength(3);
    expect(el(fixture).querySelector('sb-excursion-est')).toBeNull();
  });

  it('says so when a day comes back with nothing under the current filter', async () => {
    const fixture = seed();
    await openDay(fixture, []);

    expect(el(fixture).querySelector('.day-empty')).not.toBeNull();
    expect(el(fixture).querySelectorAll('.day-row')).toHaveLength(0);
  });

  it('clears the selection when the drawer is dismissed', async () => {
    const fixture = seed();
    await openDay(fixture, [TRADE]);

    fixture.componentInstance.store.closeDay();
    fixture.detectChanges();

    expect(fixture.componentInstance.store.selectedDay()).toBeNull();
    expect(el(fixture).querySelector('.day-row')).toBeNull();
  });

  it('steps to the next trading day with ‹ › and fetches it (v254 §1.1)', async () => {
    const fixture = seed();
    await openDay(fixture, [TRADE]);
    el(fixture).querySelector<HTMLButtonElement>('sb-split-host.calendar-split sb-drawer .step-next')!.click();
    TestBed.tick();
    expect(fixture.componentInstance.store.selectedDay()).toBe('2026-08-04');
    const req = TestBed.inject(HttpTestingController).expectOne((r) => r.url === '/api/v1/calendar/pnl/day');
    expect(req.request.params.get('date')).toBe('2026-08-04');
  });

  it('shows the shaped skeleton while the day loads, not a Loading line (v254 §1.4)', () => {
    const fixture = seed();
    fixture.componentInstance.store.selectDay('2026-08-03');
    TestBed.tick();
    const async = fixture.debugElement.query(By.css('sb-split-host.calendar-split sb-drawer sb-async'));
    expect((async.componentInstance as Async).loading()).toBe(true);
    expect(el(fixture).textContent).not.toContain('Loading...');
    TestBed.inject(HttpTestingController).expectOne((r) => r.url === '/api/v1/calendar/pnl/day');
  });

  it('clears the store day when the host closes (v254 §1.1)', async () => {
    const fixture = seed();
    await openDay(fixture, [TRADE]);
    el(fixture).querySelector<HTMLButtonElement>('sb-split-host.calendar-split sb-drawer .close')!.click();
    TestBed.tick();
    expect(fixture.componentInstance.store.selectedDay()).toBeNull();
  });

  it('drops a late answer for a day already stepped away from (v254 §1.1)', () => {
    const fixture = seed();
    const store = fixture.componentInstance.store;
    const backend = TestBed.inject(HttpTestingController);
    const day = (date: string) => backend.expectOne((r) => r.url === '/api/v1/calendar/pnl/day' && r.params.get('date') === date);
    store.selectDay('2026-08-03');
    const first = day('2026-08-03');
    store.selectDay('2026-08-04');
    const second = day('2026-08-04');
    first.flush({ date: '2026-08-03', trades: [TRADE] });
    expect(store.dayDetail()).toBeNull();
    expect(store.dayLoading()).toBe(true);
    second.flush({ date: '2026-08-04', trades: [] });
    expect(store.dayDetail()!.date).toBe('2026-08-04');
    expect(store.dayLoading()).toBe(false);
  });

  it('ignores a late failure for a day already stepped away from', () => {
    const fixture = seed();
    const store = fixture.componentInstance.store;
    const backend = TestBed.inject(HttpTestingController);
    const day = (date: string) => backend.expectOne((r) => r.url === '/api/v1/calendar/pnl/day' && r.params.get('date') === date);
    store.selectDay('2026-08-03');
    const first = day('2026-08-03');
    store.selectDay('2026-08-04');
    day('2026-08-04');
    first.flush('gone', { status: 404, statusText: 'Not Found' });
    expect(store.dayTrades()).toBeNull();
    expect(store.dayLoading()).toBe(true);
  });

  it('ignores a day that fails after the detail was closed', () => {
    const fixture = seed();
    const store = fixture.componentInstance.store;
    const backend = TestBed.inject(HttpTestingController);
    store.selectDay('2026-08-03');
    const request = backend.expectOne((r) => r.url === '/api/v1/calendar/pnl/day');
    store.closeDay();
    request.flush('gone', { status: 404, statusText: 'Not Found' });
    expect(store.dayTrades()).toBeNull();
  });

  it('ignores a day that answers after the detail was closed', () => {
    const fixture = seed();
    const store = fixture.componentInstance.store;
    const backend = TestBed.inject(HttpTestingController);
    store.selectDay('2026-08-03');
    const request = backend.expectOne((r) => r.url === '/api/v1/calendar/pnl/day');
    store.closeDay();
    request.flush({ date: '2026-08-03', trades: [TRADE] });
    expect(store.dayDetail()).toBeNull();
    expect(store.dayTrades()).toBeNull();
  });

  it('offers the full day page, carrying the active filters', async () => {
    const fixture = seed();
    fixture.componentInstance.store.setStrategy('EMA20');
    TestBed.inject(HttpTestingController)
      .expectOne((r) => r.params.get('strategy') === 'EMA20')
      .flush(RESPONSE);
    await openDay(fixture, [TRADE]);

    const link = el(fixture).querySelector('a.open-day');
    expect(link?.textContent?.trim()).toBe('Open full day →');
    expect(link?.getAttribute('href')).toBe('/calendar/2026-08-03?strategy=EMA20');
  });

  it('links the bare day when no filter is set, even on an empty day', async () => {
    const fixture = seed();
    await openDay(fixture, []);
    expect(el(fixture).querySelector('a.open-day')?.getAttribute('href')).toBe('/calendar/2026-08-03');
  });

  it('captions the drawer summary as paper, before costs', async () => {
    const fixture = seed();
    await openDay(fixture, [TRADE]);
    expect(el(fixture).querySelector('.day-caption')?.textContent?.trim()).toBe(PAPER_CAPTION);
  });

  it('says once that scale-out legs count separately', async () => {
    const fixture = seed();
    await openDay(fixture, [
      { ...TRADE, leg_index: 0, leg_total: 2 },
      { ...TRADE, leg_index: 1, leg_total: 2 },
    ]);
    expect(el(fixture).querySelector('.day-sample-note')?.textContent?.trim())
      .toBe('2 rows · scale-out legs count separately');

    const whole = seed();
    await openDay(whole, [TRADE]);
    expect(el(whole).querySelector('.day-sample-note')).toBeNull();
  });
});

function seedUnflushed(): { fixture: ComponentFixture<Calendar>; backend: HttpTestingController } {
  installDialogPolyfill();
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideRouter([]),
      provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
      provideHttpClientTesting(),
      { provide: LiveValuesStore, useClass: FakeLiveValues },
      CalendarStore,
    ],
  });
  const fixture = TestBed.createComponent(Calendar);
  TestBed.inject(CalendarStore).load();
  const backend = TestBed.inject(HttpTestingController);
  return { fixture, backend };
}

describeFirstLoadStatesContract('Calendar', () => {
  const { fixture, backend } = seedUnflushed();
  return {
    fixture,
    failFirstLoad: async () => {
      backend
        .expectOne((r) => r.url === '/api/v1/calendar/pnl')
        .flush({ error: { code: 'unavailable', message: 'nope' } }, { status: 503, statusText: 'x' });
      await fixture.whenStable();
    },
  };
});

describe('Calendar states', () => {
  it('shows the measured-zero empty state, not a spinner, for a month with no closed trades — and does not hide the all-history weekday table', async () => {
    const { fixture, backend } = seedUnflushed();
    fixture.detectChanges();
    backend
      .expectOne((r) => r.url === '/api/v1/calendar/pnl')
      .flush({
        ...RESPONSE,
        days: [],
        totals: { net_pnl_amount: 0, net_r: 0, trade_count: 0, win_rate: null },
        best_day: null,
        worst_day: null,
        streak: { direction: 'none', days: 0 },
      } satisfies PnlCalendar);
    await fixture.whenStable();
    fixture.detectChanges();

    const host = el(fixture);
    expect(host.textContent).toContain('No closed trades this month');
    expect(host.querySelector('.skeleton')).toBeNull();
    // All-time, deliberately outside the this-month empty gate.
    expect(host.textContent).toContain('By weekday (all history)');
    expect(host.querySelectorAll('.weekday-panel:not(.month-weekday-panel) .dow-row').length)
      .toBe(RESPONSE.day_of_week.length);
  });
});

/* -- v95 C5 -- the stat digest --------------------------------------------- */

describe('Calendar stat digest', () => {
  it('summarises the month in one line', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();

    // RESPONSE.totals: net_pnl_amount -60, trade_count 3, win_rate 33.33.
    // ConnectionStore's default currency (no stub here) is '€'.
    const component = fixture.componentInstance as unknown as {
      calendarDigest: () => string;
    };
    expect(component.calendarDigest()).toBe('−60.00 € · 3 trades · 33.3% win');
  });

  it('carries the thin-sample warning into the digest rather than losing it', async () => {
    // Guard 2: RESPONSE has only 2 trading days, far below MIN_SAMPLE_N (30).
    // A digest that dropped that would present a thin number as a settled one.
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();

    const component = fixture.componentInstance as unknown as {
      calendarProblem: () => string | null;
    };
    expect(component.calendarProblem()).toContain('thin sample');
    expect(component.calendarProblem()).toContain('N=2');
  });

  it('reports no problem once the sample is adequate', async () => {
    const days = Array.from({ length: 30 }, (_, i) => ({
      date: `2026-08-${String(i + 1).padStart(2, '0')}`,
      net_pnl_amount: 10, net_r: 0.5, trade_count: 1, win_rate: 100,
    }));
    const fixture = seed({ ...RESPONSE, days });
    await fixture.whenStable();
    fixture.detectChanges();

    const component = fixture.componentInstance as unknown as {
      calendarProblem: () => string | null;
    };
    expect(component.calendarProblem()).toBeNull();
  });
});

/* -- v95 C6 -- the phone agenda --------------------------------------------- */

describe('Calendar phone agenda', () => {
  it('renders an agenda, not a 7-column grid, below sm', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.componentRef.setInput('viewportAt', 'xs');
    fixture.detectChanges();

    expect(el(fixture).querySelector('.week')).toBeNull();
    expect(el(fixture).querySelector('.agenda')).not.toBeNull();
  });

  it('lists only days that traded', async () => {
    // RESPONSE.days has exactly two entries, both trade_count > 0.
    const fixture = seed();
    await fixture.whenStable();
    fixture.componentRef.setInput('viewportAt', 'xs');
    fixture.detectChanges();

    expect(el(fixture).querySelectorAll('.agenda-day')).toHaveLength(RESPONSE.days.length);
  });

  it('separates the value from the count', async () => {
    // At 390px the grid ran "+71 10" together with no separator; two
    // numbers touching read as one.
    const fixture = seed();
    await fixture.whenStable();
    fixture.componentRef.setInput('viewportAt', 'xs');
    fixture.detectChanges();

    const day = el(fixture).querySelector('.agenda-day')!;
    expect(day.querySelector('.agenda-value')).not.toBeNull();
    expect(day.querySelector('.agenda-count')).not.toBeNull();
  });

  it('opens the day drawer when an agenda row is tapped', async () => {
    // The agenda replaced the grid on phones without carrying its click
    // target, so a phone could not open a day's trades at all.
    const fixture = seed();
    await fixture.whenStable();
    fixture.componentRef.setInput('viewportAt', 'xs');
    fixture.detectChanges();

    const row = el(fixture).querySelector('.agenda-day button') as HTMLButtonElement;
    expect(row).not.toBeNull();
    row.click();
    fixture.detectChanges();

    expect(fixture.componentInstance.store.selectedDay()).toBe(RESPONSE.days[0].date);
  });

  it('keeps the grid at sm and above', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.componentRef.setInput('viewportAt', 'sm');
    fixture.detectChanges();

    expect(el(fixture).querySelector('.week')).not.toBeNull();
    expect(el(fixture).querySelector('.agenda')).toBeNull();
  });
});

describe('Calendar URL (v165 D6)', () => {
  const MONTH_URL = '/api/v1/calendar/pnl';

  function mount(extra: HttpInterceptorFn[] = []): void {
    installDialogPolyfill();
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter(
          [{ path: 'calendar', children: calendarRoutes }, { path: 'elsewhere', children: [] }],
          withComponentInputBinding(),
        ),
        provideLocationMocks(),
        provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor, ...extra])),
        provideHttpClientTesting(),
        { provide: LiveValuesStore, useClass: FakeLiveValues },
        // The real one would first ask /api/v1/preferences inside startRoute.
        { provide: PreferencesStore, useValue: {
          resolve: () => of(undefined), values: () => ({}), update: () => undefined,
        } },
      ],
    });
  }

  const settle = async () => {
    for (let i = 0; i < 10; i++) await new Promise((resolve) => setTimeout(resolve, 0));
  };

  async function take(predicate: (r: HttpRequest<unknown>) => boolean): Promise<TestRequest> {
    const backend = TestBed.inject(HttpTestingController);
    for (let i = 0; i < 50; i++) {
      const [found] = backend.match(predicate);
      if (found) return found;
      await new Promise((resolve) => setTimeout(resolve, 0));
    }
    throw new Error('the expected request was never made');
  }

  async function openAt(
    url: string, extra: HttpInterceptorFn[] = [],
  ): Promise<{ harness: RouterTestingHarness; store: InstanceType<typeof CalendarStore> }> {
    mount(extra);
    const harness = await RouterTestingHarness.create();
    const navigation = harness.navigateByUrl(url);
    (await take((r) => r.url === MONTH_URL)).flush(RESPONSE);
    await navigation;
    const store = (harness.routeDebugElement!.componentInstance as Calendar).store;
    return { harness, store };
  }

  it('restores the month and the filters from the URL in its first request', async () => {
    mount();
    const harness = await RouterTestingHarness.create();
    const navigation = harness.navigateByUrl('/calendar?month=2026-08&strategy=EMA20');
    const first = await take((r) => r.url === MONTH_URL);
    expect(first.request.params.get('month')).toBe('2026-08');
    expect(first.request.params.get('strategy')).toBe('EMA20');
    expect(first.request.params.has('horizon')).toBe(false);
    first.flush(RESPONSE);
    await navigation;

    const store = (harness.routeDebugElement!.componentInstance as Calendar).store;
    expect([store.month(), store.strategy(), store.horizon()]).toEqual(['2026-08', 'EMA20', '']);
  });

  it('makes exactly one request per filter change and writes it to the URL', async () => {
    const { store } = await openAt('/calendar?month=2026-08&strategy=EMA20');
    const backend = TestBed.inject(HttpTestingController);

    store.setHorizon('4w');
    await settle();
    const calls = backend.match((r) => r.url === MONTH_URL);
    expect(calls).toHaveLength(1);
    expect(calls[0].request.params.get('horizon')).toBe('4w');
    calls[0].flush(RESPONSE);

    await settle();
    backend.expectNone((r) => r.url === MONTH_URL);       // the URL write did not reload
    const url = TestBed.inject(Router).url;
    expect(url.startsWith('/calendar?')).toBe(true);
    expect(url).toContain('month=2026-08');
    expect(url).toContain('strategy=EMA20');
    expect(url).toContain('horizon=4w');

    store.stepMonth(-1);
    await settle();
    const stepped = backend.match((r) => r.url === MONTH_URL);
    expect(stepped).toHaveLength(1);
    expect(stepped[0].request.params.get('month')).toBe('2026-07');
    stepped[0].flush(RESPONSE);
    await settle();
    expect(TestBed.inject(Router).url).toContain('month=2026-07');
  });

  it('still reloads on a background refresh of the same URL', async () => {
    await openAt('/calendar?month=2026-08');
    const router = TestBed.inject(Router);
    void router.navigateByUrl(router.url, {
      onSameUrlNavigation: 'reload', replaceUrl: true, info: BACKGROUND_REFRESH_INFO,
    });
    const refresh = await take((r) => r.url === MONTH_URL);
    expect(refresh.request.params.get('month')).toBe('2026-08');
    refresh.flush(RESPONSE);
  });

  it('loads a URL edited by hand, filters it does not name included', async () => {
    const { harness, store } = await openAt('/calendar?month=2026-08&strategy=EMA20');
    const navigation = harness.navigateByUrl('/calendar?month=2026-07');
    const edited = await take((r) => r.url === MONTH_URL);
    expect(edited.request.params.get('month')).toBe('2026-07');
    expect(edited.request.params.has('strategy')).toBe(false);
    edited.flush(RESPONSE);
    await navigation;
    expect([store.month(), store.strategy()]).toEqual(['2026-07', '']);
  });

  it('a remembered month whose store holds another month replays and refreshes once (v249)', async () => {
    const { harness, store } = await openAt('/calendar?month=2026-08', [pageMemoryInterceptor]);
    const july = harness.navigateByUrl('/calendar?month=2026-07');
    (await take((r) => r.url === MONTH_URL)).flush({ ...RESPONSE, month: '2026-07' });
    await july;

    await harness.navigateByUrl('/calendar?month=2026-08');
    await settle();
    expect(store.data()?.month).toBe('2026-08');           // replayed, the refresh still pending
    const calls = TestBed.inject(HttpTestingController).match((r) => r.url === MONTH_URL);
    expect(calls).toHaveLength(1);
    expect(calls[0].request.params.get('month')).toBe('2026-08');
    expect(TestBed.inject(PageMemoryService).served()).toMatchObject({ status: 'updating' });
    calls[0].flush({ ...RESPONSE, as_of: '2026-08-11T12:00:00Z' });
    await settle();
    expect(store.data()?.as_of).toBe('2026-08-11T12:00:00Z');
    expect(TestBed.inject(PageMemoryService).served()).toBeNull();
  });

  it('returning from another page to the same remembered month refreshes it once (v249)', async () => {
    const { harness } = await openAt('/calendar?month=2026-08', [pageMemoryInterceptor]);
    const backend = TestBed.inject(HttpTestingController);
    await harness.navigateByUrl('/elsewhere');

    await harness.navigateByUrl('/calendar?month=2026-08');
    await settle();
    const calls = backend.match((r) => r.url === MONTH_URL);
    expect(calls).toHaveLength(1);
    expect(calls[0].request.params.get('month')).toBe('2026-08');
    expect(TestBed.inject(PageMemoryService).served()).toMatchObject({ status: 'updating' });
    calls[0].flush(RESPONSE);
    await settle();
    expect(TestBed.inject(PageMemoryService).served()).toBeNull();
  });

  it('Retry after a failed refresh of a remembered month asks the server again (v249)', async () => {
    const { harness } = await openAt('/calendar?month=2026-08', [pageMemoryInterceptor]);
    const backend = TestBed.inject(HttpTestingController);
    const july = harness.navigateByUrl('/calendar?month=2026-07');
    (await take((r) => r.url === MONTH_URL)).flush({ ...RESPONSE, month: '2026-07' });
    await july;
    await harness.navigateByUrl('/calendar?month=2026-08');
    (await take((r) => r.url === MONTH_URL)).error(new ProgressEvent('error'), { status: 0 });
    await settle();
    expect(TestBed.inject(PageMemoryService).served()).toMatchObject({ status: 'failed' });

    TestBed.inject(PageLoader).retry();
    await settle();
    const retried = backend.match((r) => r.url === MONTH_URL);
    expect(retried).toHaveLength(1);
    retried[0].flush(RESPONSE);
    await settle();
    expect(TestBed.inject(PageMemoryService).served()).toBeNull();
  });

  it('writing a remembered month back to the URL makes no second request (v249)', async () => {
    const { store } = await openAt('/calendar?month=2026-08', [pageMemoryInterceptor]);
    const backend = TestBed.inject(HttpTestingController);

    for (const [delta, month] of [[-1, '2026-07'], [1, '2026-08']] as const) {
      store.stepMonth(delta);
      await settle();
      const calls = backend.match((r) => r.url === MONTH_URL);
      expect(calls).toHaveLength(1);
      expect(calls[0].request.params.get('month')).toBe(month);
      calls[0].flush({ ...RESPONSE, month });
      await settle();
      backend.expectNone((r) => r.url === MONTH_URL);
    }
  });
});

describe('Calendar totals: one stat tile (v179 §3.3)', () => {
  const SOURCE = readFileSync(join(process.cwd(), 'src/app/workspaces/calendar/calendar.ts'), 'utf8');
  const SOURCE_CSS = componentCss('app/workspaces/calendar/calendar.ts');

  it('renders every summary figure as the same stacked sb-stat-tile, in reading order', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();
    const totals = el(fixture).querySelector('.totals')!;
    expect(totals.querySelectorAll('sb-metric-card')).toHaveLength(0);
    expect([...totals.querySelectorAll('sb-stat-tile .label')].map((n) => n.textContent!.trim()))
      .toEqual(['Net this month', 'Trades', 'Win rate', 'Winning days', 'Average day', 'Best day', 'Worst day',
        'Longest holding time']);
  });

  it('keeps the figures the metric cards showed, units included', async () => {
    const fixture = seed();
    await fixture.whenStable();
    const calendar = fixture.componentInstance as unknown as {
      totalLabel(): string; tradesLabel(): string; monthWinRate(): string;
    };
    // RESPONSE.totals: net_pnl_amount -60, net_r -0.6, trade_count 3, win_rate 33.33.
    expect(calendar.totalLabel()).toContain('60');
    expect(calendar.tradesLabel()).toBe('3');
    expect(calendar.monthWinRate()).toBe('33.3%');
  });

  it('draws the metric switch with the shared segmented, whose cells keep the hit minimum (v179 layout audit, v246 §A2)', () => {
    // The one-character currency cell was 29px wide. sb-segmented's .segment
    // carries min-width: var(--hit-min) (pinned in ui/hit-area.spec.ts).
    // A CSS rule starting a line; `store.metric()` in the class is not one.
    expect(SOURCE_CSS).not.toBe('');
    expect(`${SOURCE}\n${SOURCE_CSS}`).not.toMatch(/^\s*\.metric\b/m);
    const segmented = componentCss('app/ui/segmented.ts');
    expect(segmented).toMatch(/\.segment \{[^}]*min-width: var\(--hit-min\)/);
  });

  it('restyles no tile from outside and fixes no row height', () => {
    expect(`${SOURCE}\n${SOURCE_CSS}`).not.toMatch(/::ng-deep/);
    expect(`${SOURCE}\n${SOURCE_CSS}`).not.toMatch(/grid-auto-rows/);
    // The doc comment on currency() still names `MetricCard` in prose; the
    // element and its import are what must be gone.
    expect(SOURCE).not.toMatch(/sb-metric-card|from '\.\.\/\.\.\/ui\/metric-card'/);
  });
});


describe('Calendar totals in a stat strip (v186 D3)', () => {
  const SOURCE = readFileSync(join(process.cwd(), 'src/app/workspaces/calendar/calendar.ts'), 'utf8');
  const SOURCE_CSS = componentCss('app/workspaces/calendar/calendar.ts');

  it('rules the eight summary tiles with one stat strip: four columns from sm, two on a phone', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();
    const strip = el(fixture).querySelector<HTMLElement>('sb-stat-strip.totals');
    expect(strip).not.toBeNull();
    expect(strip!.querySelectorAll('sb-stat-tile')).toHaveLength(8);
    expect(strip!.style.getPropertyValue('--strip-cols')).toBe('4');
    expect(strip!.style.getPropertyValue('--strip-cols-md')).toBe('4');
    expect(strip!.querySelector('.sb-strip-grid')!.classList).toContain('sb-strip-fixed');
  });

  it('leaves the day drawer tiles out of any strip (page-level row)', () => {
    expect(SOURCE).not.toMatch(/<sb-stat-strip[^>]*class="day-summary"/);
    expect(SOURCE.match(/<sb-stat-strip/g)).toHaveLength(1);
  });

  it('declares no totals grid of its own', () => {
    expect(SOURCE_CSS).not.toBe('');
    expect(SOURCE_CSS).not.toMatch(/\.totals\s*\{[^}]*grid-template-columns/);
    expect(SOURCE_CSS).not.toMatch(/\.totals\s*\{[^}]*gap:/);
  });
});

describe('Calendar totals metric formatting and tone (v179)', () => {
  it.each([
    ['currency', '−60.00 €', 'neg'],
    ['r', '−0.60R', 'neg'],
    ['trades', '3', 'neutral'],
    ['win_rate', '33.3%', 'neutral'],
  ] as const)('keeps the %s unit and uses only meaningful sign colours', async (metric, value, tone) => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.componentInstance.store.setMetric(metric);
    fixture.detectChanges();
    const tile = el(fixture).querySelector('.totals sb-stat-tile .tile');
    expect(tile?.querySelector('.value')?.textContent?.trim()).toBe(value);
    expect(tile?.classList).toContain(tone);
  });

  it.each([0, 60])('uses a neutral zero and positive gains for %s money', async (amount) => {
    const fixture = seed({ ...RESPONSE, totals: { ...RESPONSE.totals, net_pnl_amount: amount } });
    await fixture.whenStable();
    fixture.detectChanges();
    const tile = el(fixture).querySelector('.totals sb-stat-tile .tile');
    expect(tile?.classList).toContain(amount === 0 ? 'neutral' : 'pos');
  });

  it('keeps a missing month win rate absent', async () => {
    const fixture = seed({ ...RESPONSE, totals: { ...RESPONSE.totals, win_rate: null } });
    await fixture.whenStable();
    fixture.detectChanges();
    const tiles = el(fixture).querySelectorAll('.totals sb-stat-tile');
    expect(tiles[2]?.querySelector('.value')?.textContent?.trim()).toBe('—');
    fixture.componentInstance.store.setMetric('win_rate');
    fixture.detectChanges();
    expect(tiles[0]?.querySelector('.value')?.textContent?.trim()).toBe('—');
    expect(tiles[0]?.querySelector('.tile')?.classList).toContain('neutral');
  });
});

/* -- v194 B7 -- money left out for want of an exchange rate ----------------- */

describe('Calendar missing-rate caveat', () => {
  it("names the month's left-out closes beside the totals, and only then", async () => {
    const plain = seed();
    await plain.whenStable();
    plain.detectChanges();
    expect(el(plain).querySelector('.fx-caveat')).toBeNull();

    const fixture = seed({ ...RESPONSE, fx_missing_count: 2 });
    await fixture.whenStable();
    fixture.detectChanges();
    const caveat = el(fixture).querySelector('.fx-caveat')!;
    expect(caveat.getAttribute('role')).toBe('note');
    expect(caveat.textContent!.trim()).toBe(fxMissingText(2));
    // Outside the collapsible panel, so the phone digest cannot hide it.
    expect(caveat.closest('sb-panel')).toBeNull();
  });

  it("names the day's left-out closes in the drawer", async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();
    fixture.componentInstance.store.selectDay('2026-08-03');
    TestBed.inject(HttpTestingController)
      .expectOne((r) => r.url === '/api/v1/calendar/pnl/day')
      .flush({ as_of: '2026-08-10T12:00:00Z', date: '2026-08-03', trades: [TRADE], trade_count: 1,
        winners: 0, losers: 0, total_r: null, total_ccy: null,
        win_rate: null, avg_trade_r: null, worst_drawdown_r: null,
        contributors: [], detractors: [],
        context: { percentile: null, history_days: 0,
          vs_avg_day: { pnl_amount: null, r: null },
          vs_weekday_avg: { pnl_amount: null, r: null } },
        breakdown: { strategy: [], horizon: [], direction: [], exit_reason: [] },
        fx_missing_count: 1 });
    await fixture.whenStable();
    fixture.detectChanges();
    const caveats = [...el(fixture).querySelectorAll('.fx-caveat')].map((c) => c.textContent!.trim());
    expect(caveats).toEqual([fxMissingText(1)]);
  });
});

/* -- v195 Phase 4 and §5.2 -- Calendar on sb-page --------------------------- */

describe('Calendar on sb-page (v195 Phase 4, §5.2)', () => {
  const SOURCE = readFileSync(join(process.cwd(), 'src/app/workspaces/calendar/calendar.ts'), 'utf8');

  /** The KPI tiles by label, read through their inputs, not their text. */
  function kpis(fixture: ComponentFixture<Calendar>): Map<string, StatTile> {
    return new Map(fixture.debugElement.queryAll(By.css('[page-kpis] sb-stat-tile'))
      .map((d) => d.componentInstance as StatTile)
      .map((tile) => [tile.label(), tile] as const));
  }

  it('renders the route title as the one h1, from sb-page', async () => {
    const fixture = seed();
    TestBed.inject(RouteTitleService).set('Calendar', 'P&L by day');
    await fixture.whenStable();
    fixture.detectChanges();
    expect(el(fixture).querySelectorAll('h1')).toHaveLength(1);
    expect(el(fixture).querySelector('sb-page h1.title')!.textContent!.trim()).toBe('Calendar');
    expect(el(fixture).querySelector('sb-section-head')).toBeNull();
  });

  it('puts the month filters in the scope bar, and nothing destructive', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();
    const scope = el(fixture).querySelector('sb-page [page-scope]')!;
    expect(scope.tagName.toLowerCase()).toBe('sb-control-row');
    expect(scope.querySelector('.months')).not.toBeNull();
    expect(scope.querySelector('sb-segmented')).not.toBeNull();
    expect(scope.querySelectorAll('sb-select')).toHaveLength(2);
    expect(scope.querySelector('.danger, .danger-quiet')).toBeNull();
  });

  it('puts the month totals in the KPI strip and the grid in the primary slot', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();
    const strip = el(fixture).querySelector('sb-page [page-kpis] sb-stat-strip.totals')!;
    expect(strip.querySelectorAll('sb-stat-tile')).toHaveLength(8);
    const primary = el(fixture).querySelector('sb-page [page-primary]')!;
    expect(primary.tagName.toLowerCase()).toBe('sb-split-host');
    expect(primary.querySelector('sb-panel.calendar-panel')).not.toBeNull();
    expect(primary.querySelector('.totals')).toBeNull();
  });

  it('shows N and the paper basis on the two performance tiles, and on no count', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();
    const tiles = kpis(fixture);
    // RESPONSE.totals.trade_count is 3: below MIN_SAMPLE_N, so the thin cue shows.
    for (const label of ['Net this month', 'Win rate']) {
      expect(tiles.get(label)!.sample(), label).toBe(3);
      expect(tiles.get(label)!.about(), label).toContain(PERFORMANCE_CAVEAT);
    }
    expect(tiles.get('Trades')!.about()).toBeUndefined();
    expect(el(fixture).querySelector('[page-kpis] .totals sb-stat-tile .thin')).not.toBeNull();
  });

  it('keeps the KPI slot but no totals while the month loads, then fills it', async () => {
    const { fixture, backend } = seedUnflushed();
    fixture.detectChanges();
    expect(el(fixture).querySelector('sb-page [page-kpis]')).not.toBeNull();
    expect(el(fixture).querySelector('.totals')).toBeNull();
    backend.expectOne((r) => r.url === '/api/v1/calendar/pnl').flush(RESPONSE);
    await fixture.whenStable();
    fixture.detectChanges();
    expect(el(fixture).querySelector('[page-kpis] .totals')).not.toBeNull();
  });

  it('keeps both weekday tables in the one secondary slot, the day detail in the split host', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();
    const secondary = el(fixture).querySelectorAll('sb-page [page-secondary]');
    expect(secondary).toHaveLength(1);
    expect(secondary[0].textContent).toContain('By weekday (all history)');
    expect(secondary[0].querySelectorAll('.weekday-panel')).toHaveLength(2);
    expect(secondary[0].querySelectorAll('.weekday-panel:not(.month-weekday-panel) .dow-row'))
      .toHaveLength(RESPONSE.day_of_week.length);
    expect(el(fixture).querySelector('sb-page sb-split-host.calendar-split sb-drawer')).not.toBeNull();
  });

  it('adds a second weekday table for the month on show, beside the all-history one', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();
    const panel = el(fixture).querySelector('.month-weekday-panel') as HTMLElement;
    expect(panel.textContent).toContain('By weekday (');
    expect(panel.textContent).not.toContain('all history');
    const rows = panel.querySelectorAll('.month-dow-row');
    expect(rows).toHaveLength(RESPONSE.month_day_of_week.length);
    expect(rows[0].textContent).toContain('Mon');
    expect(rows[0].textContent).toContain('100%');
  });

  it('heads both weekday tables as typed, with the sample size as a capital N (v277 §1.3)', async () => {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();
    const heads = [...el(fixture).querySelectorAll('.weekday-panel thead tr')]
      .map((row) => [...row.querySelectorAll('th')].map((th) => th.textContent!.trim()));
    expect(heads).toEqual([['Day', 'Avg', 'Win rate', 'N'], ['Day', 'Avg', 'Win rate', 'N']]);
  });

  it('imports Page and no SectionHead', () => {
    expect(SOURCE).toContain('<sb-page');
    expect(SOURCE).toMatch(/import \{ Page \} from '\.\.\/\.\.\/ui\/page';/);
    expect(SOURCE).not.toContain('<sb-section-head');
    expect(SOURCE).not.toMatch(/import \{ SectionHead \}/);
  });
});

/* -- v246 §A2 -- the month row: every control in one sb-field ------------ */

describe('Calendar month row in sb-field (v246 §A2)', () => {
  const SOURCE = readFileSync(join(process.cwd(), 'src/app/workspaces/calendar/calendar.ts'), 'utf8');

  async function scope(): Promise<{ fixture: ComponentFixture<Calendar>; row: HTMLElement }> {
    const fixture = seed();
    await fixture.whenStable();
    fixture.detectChanges();
    return { fixture, row: el(fixture).querySelector('sb-page [page-scope]') as HTMLElement };
  }
  const fields = (row: HTMLElement) => [...row.querySelectorAll<HTMLElement>('.row > sb-field')];
  const showButtons = (row: HTMLElement) => [...fields(row)[1].querySelectorAll<HTMLButtonElement>('sb-segmented button')];

  it('puts the arrows, the Show switch and both selects each in one sb-field, in reading order', async () => {
    const { row } = await scope();
    const all = fields(row);
    expect(all.map((f) => f.querySelector('.field-label')!.textContent!.trim())).toEqual(['', 'Show', 'Strategy', 'Horizon']);
    expect(all.map((f) => f.getAttribute('data-size'))).toEqual(['auto', 'auto', 'm', 's']);
    expect(all[0].querySelector('.months button[aria-label="Previous month"]')).not.toBeNull();
    expect(all[0].querySelector('.months button[aria-label="Next month"]')).not.toBeNull();
    expect(all[1].querySelector('sb-segmented')).not.toBeNull();
    expect(all[2].querySelector('sb-select')).not.toBeNull();
    expect(all[3].querySelector('sb-select')).not.toBeNull();
  });

  it('gives the arrows and the switch a whole phone row, the arrows without a filler line there', async () => {
    const [month, show, strategy] = fields((await scope()).row);
    expect(month.classList).toContain('full-row');
    expect(month.classList).toContain('no-label');
    expect(show.classList).toContain('full-row');
    expect(show.classList).not.toContain('no-label');
    expect(strategy.classList).not.toContain('full-row');
  });

  it('draws one caption per field and names the selects from them', async () => {
    const { row } = await scope();
    for (const field of fields(row)) expect(field.querySelectorAll('.sb-label')).toHaveLength(1);
    const selects = [...row.querySelectorAll('sb-select select')];
    expect(selects.map((s) => s.getAttribute('aria-label'))).toEqual(['Strategy', 'Horizon']);
  });

  it('names the switch "Show" and lists the four metrics in order', async () => {
    const { row } = await scope();
    expect(fields(row)[1].querySelector('[role="group"]')!.getAttribute('aria-label')).toBe('Show');
    const labels = showButtons(row).map((b) => b.textContent!.trim());
    expect(labels).toHaveLength(4);
    expect(labels.slice(1)).toEqual(['R', 'Trades', 'Win rate']);
  });

  it('switches the metric from the segmented and presses the chosen one', async () => {
    const { fixture, row } = await scope();
    showButtons(row)[1].click();
    fixture.detectChanges();
    expect(fixture.componentInstance.store.metric()).toBe('r');
    expect(showButtons(row).map((b) => b.getAttribute('aria-pressed'))).toEqual(['false', 'true', 'false', 'false']);
    expect(el(fixture).querySelector('.cell[data-date="2026-08-03"] .value')?.textContent).toContain('R');
  });

  it('ignores a value that is not a calendar metric', async () => {
    const { fixture } = await scope();
    const before = fixture.componentInstance.store.metric();
    (fixture.componentInstance as unknown as { onMetric(v: string): void }).onMetric('sharpe');
    expect(fixture.componentInstance.store.metric()).toBe(before);
  });

  it('opts the month row into bottom-edge alignment', async () => {
    expect((await scope()).row.getAttribute('data-align')).toBe('end');
  });

  it('keeps every select and segmented of the row inside a field in the template', () => {
    const row = SOURCE.slice(SOURCE.indexOf('<sb-control-row page-scope align="end">'), SOURCE.indexOf('</sb-control-row>'));
    expect(row).not.toBe('');
    expect(row.match(/<sb-(select|segmented)\b/g)).toHaveLength(3);
    expect(row.match(/<sb-field\b/g)).toHaveLength(4);
    expect(row).not.toContain('role="group" aria-label="Metric"');
  });
});

describe('Calendar as-of and basis (v204)', () => {
  it('head shows the snapshot age', () => {
    const f = seed({ ...RESPONSE, market_meta: SNAP_META });
    expect(el(f).querySelectorAll('.head-status sb-market-value')).toHaveLength(1);
    expect(el(f).querySelector('.head-status .req-as-of')).toBeNull();
  });

  it('a filtered month shows the request as-of and the incomplete note', () => {
    const f = seed({ ...RESPONSE, market_meta: REQ_META });
    const head = el(f).querySelector('.head-status')!;
    expect(head.querySelector('.req-as-of')?.textContent?.trim()).toBe('as of this request · FX rates as of Oct 28');
    expect(head.textContent).toContain('incomplete: 1 position unpriced');
    expect(head.querySelector('sb-market-value')).toBeNull();
  });

  it('shows no as-of without a meta', () => {
    const f = seed();
    expect(el(f).querySelector('.head-status .as-of')).toBeNull();
  });

  it('the totals carry the P&L basis', () => {
    const f = seed();
    expect(el(f).querySelector('.pnl-basis-line sb-pnl-basis')?.textContent?.trim())
      .toBe('pre-tax, before modelled frictions');
  });
});
