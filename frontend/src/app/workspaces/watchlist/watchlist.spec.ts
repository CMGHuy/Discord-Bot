import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { provideZonelessChangeDetection } from '@angular/core';
import { provideRouter, Router } from '@angular/router';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import {
  authInterceptor,
  errorInterceptor,
  loadingInterceptor,
} from '../../api/interceptors';
import { Ticker } from '../../api/models';
import { date } from '../../ui/format';
import { ConfirmDialog } from '../../ui/confirm-dialog';
import { componentCss, ruleBody } from '../../ui/testing/component-css';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { compactKeys, drawerKeys, openRowDrawer, phoneViewport } from '../../ui/data-table/testing/reachability';
import { SortSpec } from '../../ui/data-table/data-table.types';
import { isInline } from '../../ui/priority';
import { Viewport, ViewportService } from '../../ui/breakpoints';
import { viewportStub } from '../../ui/testing/viewport-stub';
import { compareTickers, EARNINGS_THIS_WEEK, earningsCell, isWithinCurrentWeek, Watchlist,WATCHLIST_COLUMNS, WATCHLIST_FALLBACK_HINT, WATCHLIST_OLD_PRINT_HINT } from './watchlist';
import { WatchlistStore } from '../../stores/watchlist.store';
import { LiveValuesStore } from '../../stores/live-values.store';
import { FakeLiveValues } from '../../testing/fake-live-values';
import { PreferencesStore } from '../../stores/preferences.store';
import { TapeStore } from '../../stores/tape.store';
import { writeWatchlistTags } from '../../ui/watchlist-prefs';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { RouteTitleService } from '../../routing/route-title.service';
import { routeHeading } from '../../testing/route-heading';

import { Role } from '../../api/models';
import { SessionStore } from '../../stores/session.store';
import { describeFirstLoadStatesContract } from '../../../testing/first-load-states.contract';

let role: Role = 'admin';
beforeEach(() => { role = 'admin'; });
function signInAs(as: Role): void {
  patchState(unprotected(TestBed.inject(SessionStore)), {
    status: 'authenticated', username: as === 'admin' ? 'admin' : 'viewer1', role: as,
  });
}

function ticker(overrides: Partial<Ticker>): Ticker {
  return {
    symbol: 'AAPL', company_name: 'Apple Inc.', open_trades: 0, closed_trades: 0,
    next_earnings_date: null, next_earnings_datetime: null,
    price: null, as_of: null, change_1d_pct: null, change_1w_pct: null, change_1m_pct: null,
    spark: [],
    signal: { state: 'none', score: null, horizon: null, strategy: null },
    ...overrides,
  };
}

/** Mounts Watchlist with `list` seeded straight onto the store (`patchState`
 *  + `unprotected`, the same pattern `trades.spec.ts` uses for its footer
 *  fixture) rather than round-tripping through `HttpTestingController` --
 *  these tests assert row rendering, not the load sequence, and every `it`
 *  here is synchronous. Returns the rendered `tr.row` elements, in order. */
function rows(list: Partial<Ticker>[]): Element[] {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideRouter([]),
      provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
      provideHttpClientTesting(),
      { provide: LiveValuesStore, useClass: FakeLiveValues },
      WatchlistStore,
    ],
  });
  signInAs(role);
  const fixture = TestBed.createComponent(Watchlist);
  patchState(unprotected(TestBed.inject(WatchlistStore)), {
    tickers: list.map((overrides) => ticker(overrides)),
    loaded: true,
  });
  fixture.detectChanges();
  return [...(fixture.nativeElement as HTMLElement).querySelectorAll('tbody tr.row')];
}

function firstRow(overrides: Partial<Ticker>): Element {
  return rows([overrides])[0];
}

describe('fallback price badge (v194 A3)', () => {
  it('explains a yfinance fallback price in a hint beside the badge', () => {
    const r = firstRow({ price_source: 'yfinance-fallback' });
    const badge = r.querySelector('.source-badge')!;
    expect(badge.textContent!.trim()).toBe('Fallback');
    expect(badge.hasAttribute('title')).toBe(false);
    expect(badge.nextElementSibling!.querySelector('[role="tooltip"]')!.textContent!.trim()).toBe(WATCHLIST_FALLBACK_HINT);
  });

  it('shows the same badge for an old IEX print, with its own hint (v223)', () => {
    const r = firstRow({ price_source: 'yfinance-old-print' });
    const badge = r.querySelector('.source-badge')!;
    expect(badge.textContent!.trim()).toBe('Fallback');
    expect(badge.nextElementSibling!.querySelector('[role="tooltip"]')!.textContent!.trim())
      .toBe(WATCHLIST_OLD_PRINT_HINT);
  });

  it('keeps the two hints apart (v223)', () => {
    expect(WATCHLIST_OLD_PRINT_HINT).toBe(
      "Alpaca's last IEX trade is older than 5 minutes outside regular hours, so this price comes from yfinance's extended-hours data.");
    expect(WATCHLIST_FALLBACK_HINT).toBe('Alpaca missed this quote; yfinance answered instead.');
  });

  it('shows neither badge nor hint for a plain yfinance price', () => {
    expect(firstRow({ price_source: 'yfinance' }).querySelector('.source-badge')).toBeNull();
  });

  it('shows neither badge nor hint for a plain Alpaca price', () => {
    const r = firstRow({ price_source: 'alpaca' });
    expect(r.querySelector('.source-badge')).toBeNull();
  });
});

describe('compareTickers', () => {
  const asc: SortSpec = { key: 'next_earnings_date', direction: 'asc' };
  const desc: SortSpec = { key: 'next_earnings_date', direction: 'desc' };

  it('sorts soonest earnings first, ascending', () => {
    const a = ticker({ symbol: 'A', next_earnings_date: '2026-09-10' });
    const b = ticker({ symbol: 'B', next_earnings_date: '2026-09-03' });
    expect(compareTickers(a, b, asc)).toBeGreaterThan(0); // A after B
    expect(compareTickers(b, a, asc)).toBeLessThan(0); // B before A
  });

  it('reverses on descending', () => {
    const a = ticker({ symbol: 'A', next_earnings_date: '2026-09-10' });
    const b = ticker({ symbol: 'B', next_earnings_date: '2026-09-03' });
    expect(compareTickers(a, b, desc)).toBeLessThan(0); // A before B
  });

  it('sorts a ticker with no known date LAST regardless of direction', () => {
    const known = ticker({ symbol: 'A', next_earnings_date: '2026-09-03' });
    const unknown = ticker({ symbol: 'B', next_earnings_date: null });

    expect(compareTickers(known, unknown, asc)).toBeLessThan(0);
    expect(compareTickers(unknown, known, asc)).toBeGreaterThan(0);
    expect(compareTickers(known, unknown, desc)).toBeLessThan(0);
    expect(compareTickers(unknown, known, desc)).toBeGreaterThan(0);
  });

  it('two unknown dates compare equal', () => {
    const a = ticker({ symbol: 'A', next_earnings_date: null });
    const b = ticker({ symbol: 'B', next_earnings_date: null });
    expect(compareTickers(a, b, asc)).toBe(0);
  });

  it('sorts other columns too — symbol, numeric counts', () => {
    const a = ticker({ symbol: 'AAPL', open_trades: 1 });
    const b = ticker({ symbol: 'MSFT', open_trades: 3 });

    expect(compareTickers(a, b, { key: 'symbol', direction: 'asc' })).toBeLessThan(0);
    expect(compareTickers(a, b, { key: 'open_trades', direction: 'asc' })).toBeLessThan(0);
    expect(compareTickers(a, b, { key: 'open_trades', direction: 'desc' })).toBeGreaterThan(0);
  });

  it('null company_name sorts last on that column too', () => {
    const named = ticker({ symbol: 'A', company_name: 'Apple Inc.' });
    const unnamed = ticker({ symbol: 'B', company_name: null });
    const sort: SortSpec = { key: 'company_name', direction: 'asc' };
    expect(compareTickers(named, unnamed, sort)).toBeLessThan(0);
  });
});

describe('isWithinCurrentWeek', () => {
  function daysFromNow(n: number): string {
    const d = new Date();
    d.setDate(d.getDate() + n);
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, '0');
    const day = String(d.getDate()).padStart(2, '0');
    return `${y}-${m}-${day}`;
  }

  it('is false for null', () => {
    expect(isWithinCurrentWeek(null)).toBe(false);
  });

  // Merged (v268) from "is true for today", "is false for a date eight days out
  // (never in the current Mon-Sun week)" and "is false for a date eight days in
  // the past". The current week is at most 6 days from today in either
  // direction; 8 days out cannot land inside it no matter what day it is today.
  it.each([
    { case: 'for today', offset: 0, expected: true },
    { case: 'for a date eight days out (never in the current Mon-Sun week)', offset: 8, expected: false },
    { case: 'for a date eight days in the past', offset: -8, expected: false },
  ])('is $expected $case', ({ offset, expected }) => {
    expect(isWithinCurrentWeek(daysFromNow(offset))).toBe(expected);
  });
});

/** A local YYYY-MM-DD, the shape `next_earnings_date` carries. */
const isoDay = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

describe('earningsCell (v277 §2.6, correction 7)', () => {
  it('labels a date in the current week in words, and leaves other dates and none alone', () => {
    const today = isoDay(new Date());
    const far = isoDay(new Date(new Date().getFullYear() + 1, 0, 15));
    expect(EARNINGS_THIS_WEEK).toBe('Earnings this week');
    expect(earningsCell(today)).toBe(`${date(today)} · Earnings this week`);
    expect(earningsCell(far)).toBe(date(far));
    expect(earningsCell(null)).toBeNull();
  });
});

function seed(): { fixture: ComponentFixture<Watchlist>; backend: HttpTestingController } {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideRouter([]),
      provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
      provideHttpClientTesting(),
      { provide: LiveValuesStore, useClass: FakeLiveValues },
      WatchlistStore,
    ],
  });
  signInAs(role);
  const fixture = TestBed.createComponent(Watchlist);
  TestBed.inject(WatchlistStore).load();
  const backend = TestBed.inject(HttpTestingController);
  return { fixture, backend };
}

describeFirstLoadStatesContract('Watchlist', () => {
  const { fixture, backend } = seed();
  return {
    fixture,
    failFirstLoad: async () => {
      backend
        .expectOne('/api/v1/watchlist/tickers')
        .flush({ error: { code: 'unavailable', message: 'nope' } }, { status: 503, statusText: 'x' });
      await fixture.whenStable();
    },
  };
});

describe('Watchlist states', () => {
  it('shows the no-data-yet empty state, not a spinner, for an empty watchlist', async () => {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    backend.expectOne('/api/v1/watchlist/tickers').flush({ tickers: [] });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('No tickers on the watchlist');
    expect(el.querySelector('.skeleton')).toBeNull();
  });

  it('keeps the add-ticker control usable while the watchlist is empty', async () => {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    backend.expectOne('/api/v1/watchlist/tickers').flush({ tickers: [] });
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('input')).toBeTruthy();
    const addButton = [...el.querySelectorAll('button')].find((b) => b.textContent?.trim() === 'Add');
    expect(addButton).toBeTruthy();
  });
});

/** v254 §2: title -> requireHold for every rendered sb-confirm-dialog. */
const holds = (fixture: ComponentFixture<unknown>) => Object.fromEntries(
  fixture.debugElement.queryAll(By.directive(ConfirmDialog))
    .map((d) => d.componentInstance as ConfirmDialog)
    .map((d) => [d.title(), d.requireHold()]),
);

describe('Watchlist tape column', () => {
  let fixture: ComponentFixture<Watchlist>;
  let tapeStub: { toggle: ReturnType<typeof vi.fn>; symbols: () => string[] };
  let routerStub: { navigate: ReturnType<typeof vi.spyOn> };

  beforeEach(async () => {
    TestBed.resetTestingModule();
    tapeStub = { toggle: vi.fn(), symbols: () => ['NVDA'] };
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        // A real router (not a bare useValue stub) -- sb-row-link's
        // RouterLink directive resolves ActivatedRoute from it, which a
        // plain { navigate } object cannot provide.
        provideRouter([]),
        provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
        provideHttpClientTesting(),
        { provide: LiveValuesStore, useClass: FakeLiveValues },
        WatchlistStore,
        { provide: TapeStore, useValue: tapeStub },
      ],
    });
    signInAs(role);
    routerStub = { navigate: vi.spyOn(TestBed.inject(Router), 'navigate') };
    fixture = TestBed.createComponent(Watchlist);
    TestBed.inject(WatchlistStore).load();
    fixture.detectChanges();
    const backend = TestBed.inject(HttpTestingController);
    backend
      .expectOne('/api/v1/watchlist/tickers')
      .flush({ tickers: [ticker({ symbol: 'NVDA', next_earnings_date: '2026-09-03' })] });
    await fixture.whenStable();
    fixture.detectChanges();
  });

  it('puts the Tape column first and marks flagged rows', () => {
    const headers = fixture.nativeElement.querySelectorAll('th');
    expect(headers[0].textContent.trim()).toBe('Tape');
  });

  it('toggles the flag without navigating to the ticker', () => {
    const toggle = fixture.nativeElement.querySelector('button.tape-toggle') as HTMLButtonElement;
    toggle.click();
    expect(tapeStub.toggle).toHaveBeenCalledWith('NVDA');
    expect(routerStub.navigate).not.toHaveBeenCalled();
  });

  it('labels the remove control for screen readers', () => {
    const remove = fixture.nativeElement.querySelector('button[variant="danger-icon"]');
    expect(remove.getAttribute('aria-label')).toBe('Remove NVDA');
  });

  it('removes without a hold: membership only (v254 §2, Handoff 6 Q2)', () => {
    expect(holds(fixture)).toEqual({ 'Remove from the watchlist': false });
  });
});

describe('Watchlist tape column sorting', () => {
  // A second, separately-shaped fixture (two tickers, not one): the point is
  // to prove the Tape header's click actually REORDERS rows, which needs a
  // flagged row and an unflagged row to tell apart -- and to start them in
  // an order the default sort (next_earnings_date, soonest first) would NOT
  // produce on its own, so a pass here cannot be coincidental.
  let fixture: ComponentFixture<Watchlist>;

  beforeEach(async () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([]),
        provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
        provideHttpClientTesting(),
        { provide: LiveValuesStore, useClass: FakeLiveValues },
        WatchlistStore,
        { provide: TapeStore, useValue: { toggle: vi.fn(), symbols: () => ['NVDA'] } },
      ],
    });
    signInAs(role);
    fixture = TestBed.createComponent(Watchlist);
    TestBed.inject(WatchlistStore).load();
    fixture.detectChanges();
    const backend = TestBed.inject(HttpTestingController);
    backend.expectOne('/api/v1/watchlist/tickers').flush({
      tickers: [
        // AAPL's earlier date puts it first under the default sort --
        // flagged NVDA only leads once the Tape column is actually driving
        // the order.
        ticker({ symbol: 'AAPL', next_earnings_date: '2026-09-01' }),
        ticker({ symbol: 'NVDA', next_earnings_date: '2026-09-10' }),
      ],
    });
    await fixture.whenStable();
    fixture.detectChanges();
  });

  function rowSymbols(): string[] {
    return [...fixture.nativeElement.querySelectorAll('tbody tr.row sb-row-link')]
      .map((el) => (el.textContent ?? '').trim());
  }

  it('draws plus on a row outside the tape and minus on a row in it (v240 §4)', () => {
    // icon.ts drawings (V241-2).
    const PLUS_D = 'M12 7v10 M7 12h10';
    const MINUS_D = 'M7 12h10';
    const toggles = [...fixture.nativeElement.querySelectorAll('button.tape-toggle')] as HTMLButtonElement[];
    expect(toggles).toHaveLength(2);
    // Default sort: AAPL (not in the tape) first, NVDA (in the tape) second.
    const [aapl, nvda] = toggles;
    const drawn = (b: Element) => b.querySelector('sb-icon svg path')!.getAttribute('d');

    expect(drawn(aapl)).toBe(PLUS_D);
    expect(aapl.getAttribute('aria-pressed')).toBe('false');
    expect(aapl.getAttribute('aria-label')).toBe('Show AAPL in the live tape');

    expect(drawn(nvda)).toBe(MINUS_D);
    expect(nvda.getAttribute('aria-pressed')).toBe('true');
    expect(nvda.getAttribute('aria-label')).toBe('Show NVDA in the live tape');

    for (const toggle of toggles) {
      // No text glyph, no second name from the icon.
      expect(toggle.textContent!.trim()).toBe('');
      expect(toggle.querySelector('sb-icon')!.getAttribute('title')).toBe('');
      expect(toggle.querySelector('sb-icon svg')!.getAttribute('aria-hidden')).toBe('true');
    }
  });

  it('sorts flagged rows first on click, and reverses on a second click', () => {
    // Sanity check: the default sort really does start AAPL first, so the
    // reorder below is attributable to the Tape click alone.
    expect(rowSymbols()).toEqual(['AAPL', 'NVDA']);

    // Same toggle rule DataTable applies to every other sortable column
    // (data-table.spec.ts: "starts a newly clicked column ascending and
    // toggles on repeat") -- a fresh column starts ascending.
    const tapeHeader = fixture.nativeElement.querySelectorAll('thead th .sort')[0] as HTMLButtonElement;
    tapeHeader.click();
    fixture.detectChanges();
    expect(rowSymbols()).toEqual(['NVDA', 'AAPL']);

    tapeHeader.click();
    fixture.detectChanges();
    expect(rowSymbols()).toEqual(['AAPL', 'NVDA']);
  });
});

/* -- v85 R7-04 -- the recomposed row: price, changes, sparkline, signal -- */

describe('Watchlist recomposed row', () => {
  it('renders price and the three change columns', () => {
    const row = firstRow({ price: 171.5, change_1d_pct: 1.94, change_1w_pct: 3.12, change_1m_pct: 6.2 });
    expect(row.textContent).toContain('171.50');
    expect(row.textContent).toContain('+1.94%');
    expect(row.textContent).toContain('+6.20%');
  });

  it('price cell renders through sb-market-value and keeps the bar date', () => {
    const asOf = new Date(Date.now() - 3 * 60_000).toISOString();
    const row = firstRow({ price: 171.5, as_of: '2026-09-10', price_as_of: asOf });
    const cell = row.querySelector('sb-market-value')!;
    expect(cell.querySelector('.price')!.textContent!.trim()).toBe('171.50');
    expect(cell.querySelector('.mv-age')!.textContent!.trim()).toBe('3 min ago');
    expect(row.querySelector('.as-of')!.textContent).toContain('2026-09-10');
    expect(row.querySelector('sb-age-hint')).toBeNull();
  });

  it('a refreshing price shows the spinner', () => {
    const row = firstRow({ price: 171.5, price_as_of: new Date().toISOString(), price_refreshing: true });
    expect(row.querySelector('sb-market-value sb-spinner')).not.toBeNull();
  });

  it('renders a missing price as no-value, never as zero', () => {
    const row = firstRow({ price: null });
    expect(row.querySelector('.price')!.textContent!.trim()).toBe('—');
  });

  it('renders the sparkline from the payload series', () => {
    const row = firstRow({ spark: [1, 2, 3, 4] });
    expect(row.querySelector('sb-sparkline')).not.toBeNull();
  });

  it('omits the sparkline rather than drawing a flat line for no series', () => {
    const row = firstRow({ spark: [] });
    expect(row.querySelector('sb-sparkline')).toBeNull();
  });

  it('shows the bar date the row was computed from', () => {
    const row = firstRow({ as_of: '2026-09-10' });
    expect(row.querySelector('.as-of')!.textContent).toContain('2026-09-10');
  });

  it('marks a row whose bar date is not the latest in the table', () => {
    const el = rows([{ symbol: 'A', as_of: '2026-09-10' }, { symbol: 'B', as_of: '2026-09-04' }]);
    expect(el[1].classList).toContain('lagging');
  });

  it('flags a row stale against the WHOLE watchlist, not just its own rendered page', () => {
    // 10 rows sharing one stale as_of -- a full default page -- plus one fresher row that lands
    // on page 2. Every page-1 row must still be flagged: comparing only
    // against the rendered page would find them all equal (none "the
    // latest ON THIS PAGE" since they share a date) and miss that page 2
    // holds the real most-recent bar -- exactly the "eighty rows the cache
    // didn't refresh sitting quietly beside the ones that did" case the
    // brief names.
    const stale = Array.from({ length: 10 }, (_, i) => ({ symbol: `S${i}`, as_of: '2026-09-01' }));
    const el = rows([...stale, { symbol: 'FRESH', as_of: '2026-09-10' }]);

    expect(el.length).toBe(10); // page 1 renders only the 10 stale rows
    expect(el.every((row) => row.classList.contains('lagging'))).toBe(true);
  });

  it('renders the signal score with its horizon when a setup is live', () => {
    const row = firstRow({ signal: { state: 'pending', score: 78, horizon: '6w', strategy: 'RSI' } });
    expect(row.querySelector('.signal')!.textContent).toContain('78');
    expect(row.querySelector('.signal')!.textContent).toContain('6w');
  });

  it('says No setup rather than rendering a zero score', () => {
    const row = firstRow({ signal: { state: 'none', score: null, horizon: null, strategy: null } });
    expect(row.querySelector('.signal')!.textContent!.trim()).toBe('No setup');
  });

  it('distinguishes in-position from waiting by more than colour', () => {
    const row = firstRow({ signal: { state: 'active', score: 78, horizon: '6w', strategy: 'RSI' } });
    expect(row.querySelector('.signal')!.textContent).toContain('In position');
  });

  it('highlights a row with an open position', () => {
    const held = firstRow({ open_trades: 1 });
    expect(held.classList).toContain('has-position');
    const flat = firstRow({ open_trades: 0 });
    expect(flat.classList).not.toContain('has-position');
  });

  it('never blinks an earnings-week row: the label is in its Next earnings cell', () => {
    const row = firstRow({ next_earnings_date: isoDay(new Date()) });
    expect(row.classList).not.toContain('blink');
    expect(row.textContent).toContain('Earnings this week');
  });

  it('keeps the columns this app already had', () => {
    // The next-earnings column formats through the same `date()` the
    // template calls (locale-dependent, e.g. "2 Oct 2026") rather than the
    // raw ISO string, so the assertion goes through the same helper instead
    // of hard-coding a format that would only hold under one locale.
    const row = firstRow({ open_trades: 2, next_earnings_date: '2026-10-02' });
    expect(row.textContent).toContain(date('2026-10-02'));
  });
});

/* v277 §2.6: below `md` the Next earnings column is demoted, so the earnings-week words sit in the symbol cell. */
describe('earnings-week cue at every width (v277 V277-49)', () => {
  function mountAt(viewport: Viewport): HTMLElement {
    installDialogPolyfill();
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([]),
        provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
        provideHttpClientTesting(),
        { provide: LiveValuesStore, useClass: FakeLiveValues },
        { provide: ViewportService, useValue: viewportStub(viewport) },
        WatchlistStore,
      ],
    });
    signInAs(role);
    const fixture = TestBed.createComponent(Watchlist);
    patchState(unprotected(TestBed.inject(WatchlistStore)), {
      tickers: [
        ticker({ symbol: 'AAPL', next_earnings_date: isoDay(new Date()) }),
        ticker({ symbol: 'NVDA', next_earnings_date: isoDay(new Date(new Date().getFullYear() + 1, 0, 15)) }),
      ],
      loaded: true,
    });
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  const cued = (el: HTMLElement, rowSelector: string) =>
    [...el.querySelectorAll(rowSelector)].map((row) => row.textContent!.split(EARNINGS_THIS_WEEK).length - 1);

  it.each([
    { device: 'a phone', viewport: 'xs' as const, rowSelector: 'li.compact-row' },
    { device: 'a tablet', viewport: 'sm' as const, rowSelector: 'tbody tr.row' },
  ])('says it in words on $device, on the earnings-week row only', ({ viewport, rowSelector }) => {
    const el = mountAt(viewport);
    expect(cued(el, rowSelector)).toEqual([1, 0]);
    expect(el.querySelector(`${rowSelector} .earnings-cue`)!.textContent!.trim()).toBe(EARNINGS_THIS_WEEK);
  });

  it('says it once from md up, in the Next earnings cell only', () => {
    const el = mountAt('md');
    expect(cued(el, 'tbody tr.row')).toEqual([1, 0]);
    expect(el.querySelector('.earnings-cue')).toBeNull();
  });

  it.each(['xs', 'sm', 'md'] as const)('explains it with a note that holds at %s', (viewport) => {
    expect(mountAt(viewport).querySelector('.panel-note')!.textContent!.trim())
      .toBe('A ticker that reports earnings this week is marked “Earnings this week” on its row.');
  });
});

/* -- v85 R7-05 -- tag chips, search and freshness in the control bar -- */

interface RenderOpts {
  tags?: Record<string, string[]>;
  symbols?: string[];
  rows?: Partial<Ticker>[];
}

/** Mounts Watchlist with tickers seeded onto `WatchlistStore` and, when
 *  given, tags seeded onto `PreferencesStore` -- the same `patchState` +
 *  `unprotected` pattern `rows()` above uses, extended to the second store
 *  R7-05's chips read from. */
function render(opts: RenderOpts = {}): ComponentFixture<Watchlist> {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideRouter([]),
      provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
      provideHttpClientTesting(),
      { provide: LiveValuesStore, useClass: FakeLiveValues },
      WatchlistStore,
      PreferencesStore,
    ],
  });
  signInAs(role);
  const fixture = TestBed.createComponent(Watchlist);
  const list = opts.rows
    ? opts.rows.map((overrides) => ticker(overrides))
    : (opts.symbols ?? ['AAPL']).map((symbol) => ticker({ symbol }));
  patchState(unprotected(TestBed.inject(WatchlistStore)), { tickers: list, loaded: true });
  if (opts.tags) {
    patchState(unprotected(TestBed.inject(PreferencesStore)), {
      data: writeWatchlistTags({}, opts.tags),
      loaded: true,
    });
  }
  fixture.detectChanges();
  return fixture;
}

function chip(fixture: ComponentFixture<Watchlist>, label: string): HTMLButtonElement {
  const buttons = [...(fixture.nativeElement as HTMLElement).querySelectorAll('sb-filter-chips .chip')] as HTMLButtonElement[];
  const found = buttons.find((b) => b.textContent?.trim() === label);
  if (!found) throw new Error(`no chip labelled "${label}"`);
  return found;
}

function chipLabels(opts: RenderOpts): string[] {
  const fixture = render(opts);
  return [...(fixture.nativeElement as HTMLElement).querySelectorAll('sb-filter-chips .chip')]
    .map((el) => el.textContent!.trim());
}

function visibleSymbols(fixture: ComponentFixture<Watchlist>): string[] {
  return [...(fixture.nativeElement as HTMLElement).querySelectorAll('tbody tr.row sb-row-link')]
    .map((el) => (el.textContent ?? '').trim());
}

describe('Watchlist tag chips, search and freshness', () => {
  it('renders All plus one chip per tag in use', () => {
    const labels = chipLabels({ tags: { AAPL: ['Tech'], XOM: ['Energy'] } });
    expect(labels).toEqual(['All', 'Energy', 'Tech']);
  });

  it('filters the table to the chosen tag', () => {
    const f = render({ tags: { AAPL: ['Tech'] }, symbols: ['AAPL', 'XOM'] });
    chip(f, 'Tech').click();
    f.detectChanges();
    expect(visibleSymbols(f)).toEqual(['AAPL']);
  });

  it('does not narrow what the scanner scans', () => {
    const f = render({ tags: { AAPL: ['Tech'] }, symbols: ['AAPL', 'XOM'] });
    // Same TestBed module `render()` just configured -- fetching the store
    // here reaches the identical singleton the component reads, without
    // reaching past the component's own `protected` boundary.
    const store = TestBed.inject(WatchlistStore);
    chip(f, 'Tech').click();
    f.detectChanges();
    expect(store.tickers().length).toBe(2);
  });

  it('offers a way to add a tag to a symbol', () => {
    expect((render().nativeElement as HTMLElement).querySelector('.add-tag')).not.toBeNull();
  });

  it('shows one freshness marker for the table, from the newest bar date', () => {
    const el = render({ rows: [{ as_of: '2026-09-10' }, { as_of: '2026-09-04' }] }).nativeElement as HTMLElement;
    expect(el.querySelector('sb-freshness')).not.toBeNull();
  });

  it('keeps the symbol search', () => {
    expect((render().nativeElement as HTMLElement).querySelector('input[type="search"]')).not.toBeNull();
  });
});

/* -- v95 C7 -- column priorities -------------------------------------------- */

describe('Watchlist priorities', () => {
  it('declares a floor on every column but the pinned symbol', () => {
    const undeclared = WATCHLIST_COLUMNS
      .filter((c) => c.key !== 'symbol' && c.inlineFrom === undefined);
    expect(undeclared).toEqual([]);
  });

  it('leaves symbol undeclared — v80 pins it regardless', () => {
    expect(WATCHLIST_COLUMNS.find((c) => c.key === 'symbol')!.inlineFrom).toBeUndefined();
  });

  it('keeps last price and 1-day change inline on a phone', () => {
    for (const key of ['price', 'change_1d_pct']) {
      expect(isInline(WATCHLIST_COLUMNS.find((c) => c.key === key)!.inlineFrom, 'xs'))
        .toBe(true);
    }
  });
});

/* -- v106 -- the price-source badge flags only the exception -- */

describe('Watchlist price source', () => {
  it('flags a yfinance-fallback price', () => {
    const row = firstRow({ price: 171.5, price_source: 'yfinance-fallback' });
    expect(row.querySelector('.source-badge')?.textContent).toContain('Fallback');
  });

  it('keeps an Alpaca price quiet', () => {
    const row = firstRow({ price: 171.5, price_source: 'alpaca' });
    expect(row.querySelector('.source-badge')).toBeNull();
  });
});

describe('Watchlist on a phone (v179 §3.1)', () => {
  let fixture: ComponentFixture<Watchlist>;

  beforeEach(async () => {
    installDialogPolyfill();
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([]),
        provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
        provideHttpClientTesting(),
        { provide: LiveValuesStore, useClass: FakeLiveValues },
        WatchlistStore,
        { provide: TapeStore, useValue: { toggle: vi.fn(), symbols: () => [] } },
        phoneViewport(),
      ],
    });
    signInAs(role);
    fixture = TestBed.createComponent(Watchlist);
    TestBed.inject(WatchlistStore).load();
    fixture.detectChanges();
    TestBed.inject(HttpTestingController)
      .expectOne('/api/v1/watchlist/tickers')
      .flush({ tickers: [ticker({ symbol: 'NVDA', company_name: 'Nvidia' })] });
    await fixture.whenStable();
    fixture.detectChanges();
  });

  const table = () => (fixture.nativeElement as HTMLElement).querySelector('sb-data-table') as HTMLElement;

  it('leads the compact row with symbol, price and the 1-day change', () => {
    expect(compactKeys(table())).toEqual(['symbol', 'price', 'change_1d_pct', 'company_name', 'signal']);
  });

  it('reaches every column between the compact row and the drawer (§7.5)', () => {
    openRowDrawer(table());
    fixture.detectChanges();
    const shown = (fixture.componentInstance as unknown as { visible: string[] }).visible;
    // Price is on both: the drawer repeats it so its source hint can be opened.
    expect([...new Set([...compactKeys(table()), ...drawerKeys(table())])].sort()).toEqual([...shown].sort());
    expect(table().querySelector('sb-drawer.row-drawer h2')!.textContent!.trim()).toBe('NVDA');
  });

  it('repeats the price in the drawer, where a fallback hint can be tapped (the row is inert)', () => {
    openRowDrawer(table());
    fixture.detectChanges();
    expect(drawerKeys(table())).toContain('price');
  });

  it('opens the drawer instead of navigating, and links to the ticker page from it', () => {
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate');
    openRowDrawer(table());
    fixture.detectChanges();
    expect(navigate).not.toHaveBeenCalled();
    const link = table().querySelector('a.drawer-detail-link')!;
    expect(link.textContent!.trim()).toBe('Open ticker →');
    expect(link.getAttribute('href')).toBe('/watchlist/NVDA');
  });
});

/* -- v195 Phase 4 and §5.2 -- Watchlist on sb-page ------------------------- */

describe('Watchlist on sb-page (v195 Phase 4, §5.2)', () => {
  function mountPage(tab?: string): HTMLElement {
    installDialogPolyfill();
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([]),
        provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
        provideHttpClientTesting(),
        { provide: LiveValuesStore, useClass: FakeLiveValues },
        WatchlistStore,
      ],
    });
    signInAs(role);
    const fixture = TestBed.createComponent(Watchlist);
    if (tab) fixture.componentRef.setInput('tab', tab);
    TestBed.inject(RouteTitleService).set('Watchlist');
    patchState(unprotected(TestBed.inject(WatchlistStore)), {
      tickers: [ticker({ symbol: 'NVDA' }), ticker({ symbol: 'AAPL', next_earnings_date: '2026-11-02' })],
      loaded: true,
    });
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('heads the page with the route title, and draws no section head', () => {
    const el = mountPage();
    expect(routeHeading()).toBe('Watchlist');
    expect(el.querySelector('sb-section-head')).toBeNull();
  });

  it('puts the count at the header right and no destructive control there', () => {
    const actions = mountPage().querySelector('sb-page [page-actions]')!;
    expect(actions.querySelector('.count')!.textContent!.trim()).toBe('2 watched');
    expect(actions.querySelector('button')).toBeNull();
  });

  it('keeps tabs and filters in the scope bar, never an add or remove control', () => {
    const scope = mountPage().querySelector('sb-page [page-scope]')!;
    expect(scope.querySelector('sb-tab-bar')).toBeTruthy();
    expect(scope.querySelector('sb-toolbar [slot="tag"]')).toBeTruthy();
    expect(scope.querySelector('sb-toolbar [slot="search"]')).toBeTruthy();
    expect(scope.querySelector('[aria-label="Ticker symbols to add"]')).toBeNull();
    expect(scope.querySelector('.danger-icon')).toBeNull();
  });

  it('makes the watchlist table the primary panel', () => {
    const primary = mountPage().querySelector('sb-page [page-primary]')!;
    const panel = primary.querySelector('sb-panel[heading="Watchlist"]')!;
    expect(panel.querySelector('sb-data-table')).toBeTruthy();
    expect(panel.textContent).toContain('A ticker that reports earnings this week is marked “Earnings this week” on its row.');
  });

  it('puts Add tickers in the secondary grid, as one element, after the table', () => {
    const secondary = mountPage().querySelectorAll<HTMLElement>('sb-page [page-secondary]');
    expect(secondary).toHaveLength(1);
    expect(secondary[0].getAttribute('heading')).toBe('Add tickers');
    expect(secondary[0].textContent).toContain('Ticker symbols must match Yahoo Finance format');
    expect(secondary[0].style.display).toBe('');
  });

  it('keeps the remove dialog and the cell templates working from the default slot', () => {
    const el = mountPage();
    expect(el.querySelector('sb-page sb-confirm-dialog')).toBeTruthy();
    expect(el.querySelector('tbody tr.row sb-row-link')).toBeTruthy();
  });

  it('shows the earnings calendar as the primary panel on the Earnings tab, Add tickers hidden in place', () => {
    const el = mountPage('earnings');
    const primary = el.querySelector('sb-page [page-primary]')!;
    expect(primary.querySelector('sb-panel[heading="Earnings"] sb-earnings-calendar')).toBeTruthy();
    expect(primary.querySelector('sb-data-table')).toBeNull();
    expect(el.querySelector('sb-page [page-scope] sb-toolbar')).toBeNull();
    expect(el.querySelector<HTMLElement>('sb-page [page-secondary]')!.style.display).toBe('none');
  });

  it('carries no hand-laid page grid of its own any more', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/workspaces/watchlist/watchlist.ts'), 'utf8');
    expect(src).toContain('<sb-page');
    expect(src).not.toContain('<sb-section-head');
    const srcCss = componentCss('app/workspaces/watchlist/watchlist.ts');
    expect(srcCss).not.toBe('');
    expect(srcCss).not.toMatch(/:host\s*\{[^}]*grid-template-columns/);
  });

  it('puts the signal cell state and its chip on one text baseline, not their centres (v253 audit)', () => {
    const signal = ruleBody(componentCss('app/workspaces/watchlist/watchlist.ts'), '.signal');
    expect(signal).toContain('align-items: baseline');
    expect(signal).not.toContain('align-items: center');
  });
});

/* -- v207 -- a viewer reads the watchlist and changes nothing ----------- */

describe('Watchlist for a viewer (v207)', () => {
  function mountList(list: Partial<Ticker>[]): ComponentFixture<Watchlist> {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([]),
        provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
        provideHttpClientTesting(),
        { provide: LiveValuesStore, useClass: FakeLiveValues },
        WatchlistStore,
      ],
    });
    signInAs(role);
    const fixture = TestBed.createComponent(Watchlist);
    patchState(unprotected(TestBed.inject(WatchlistStore)), {
      tickers: list.map((overrides) => ticker(overrides)),
      loaded: true,
    });
    fixture.detectChanges();
    return fixture;
  }
  const columnKeys = (f: ComponentFixture<Watchlist>): string[] =>
    (f.componentInstance as unknown as { columns: () => { key: string }[] }).columns().map((c) => c.key);

  it('gives the admin the Add tickers panel and the remove column (unchanged)', () => {
    const f = mountList([{ symbol: 'AAPL' }]);
    const el = f.nativeElement as HTMLElement;
    expect(el.querySelector('sb-page div.secondary.slot sb-panel.add-panel')).not.toBeNull();
    expect(columnKeys(f)).toContain('actions');
  });

  it('leaves a viewer no Add tickers panel and an empty secondary slot', () => {
    role = 'viewer';
    const el = mountList([{ symbol: 'AAPL' }]).nativeElement as HTMLElement;
    expect(el.querySelector('sb-panel.add-panel')).toBeNull();
    expect(el.querySelector('sb-page div.secondary.slot')!.children).toHaveLength(0);
    expect(el.querySelector('input[aria-label="Ticker symbols to add"]')).toBeNull();
  });

  it('drops only the remove column for a viewer: every read column stays', () => {
    const adminKeys = columnKeys(mountList([{ symbol: 'AAPL' }]));
    role = 'viewer';
    const viewer = mountList([{ symbol: 'AAPL' }]);
    expect(columnKeys(viewer)).toEqual(adminKeys.filter((key) => key !== 'actions'));
    expect((viewer.nativeElement as HTMLElement).querySelector('button[aria-label="Remove AAPL"]')).toBeNull();
    expect((viewer.nativeElement as HTMLElement).textContent).toContain('AAPL');
  });
});

/* -- v246 §A2 -- the symbol search in an sb-field -------------------------- */

describe('Watchlist toolbar field (v246 §A2)', () => {
  const SOURCE = readFileSync(join(process.cwd(), 'src/app/workspaces/watchlist/watchlist.ts'), 'utf8');
  const search = (el: HTMLElement) => el.querySelector('sb-toolbar [slot="search"]') as HTMLElement;

  it('puts the symbol search in an L sb-field captioned Symbol, the field carrying the toolbar slot', () => {
    const field = search(render().nativeElement as HTMLElement);
    expect(field.tagName.toLowerCase()).toBe('sb-field');
    expect(field.getAttribute('data-size')).toBe('l');
    expect(field.querySelector('.field-label')!.textContent!.trim()).toBe('Symbol');
    expect(field.querySelectorAll('.sb-label')).toHaveLength(1);
    expect(field.querySelector('input[type="search"]')).not.toBeNull();
  });

  it('keeps the input\'s own longer name, which holds the caption (WCAG 2.5.3)', () => {
    const name = search(render().nativeElement as HTMLElement).querySelector('input')!.getAttribute('aria-label')!;
    expect(name).toBe('Filter the watchlist by symbol');
    expect(name.toLowerCase()).toContain('symbol');
  });

  it('still narrows the table by symbol through the field', () => {
    const f = render({ symbols: ['AAPL', 'XOM'] });
    const input = search(f.nativeElement as HTMLElement).querySelector('input')!;
    input.value = 'xo';
    input.dispatchEvent(new Event('input'));
    f.detectChanges();
    expect(visibleSymbols(f)).toEqual(['XOM']);
  });

  it('wraps the toolbar\'s one text input in a field; the field, not the input, carries the slot', () => {
    const toolbar = SOURCE.slice(SOURCE.indexOf('<sb-toolbar'), SOURCE.indexOf('</sb-toolbar>'));
    expect(toolbar.match(/<sb-(select|text-input|date-range|segmented)\b/g)).toHaveLength(1);
    expect(toolbar.match(/<sb-field\b/g)).toHaveLength(1);
    expect(toolbar).not.toMatch(/<sb-text-input\b[^>]*\bslot=/);
  });

  it('leaves the + Tag form alone: a form row, not a bar, its controls captioned by themselves', () => {
    const f = render();
    const el = f.nativeElement as HTMLElement;
    (el.querySelector('.add-tag') as HTMLButtonElement).click();
    f.detectChanges();
    const form = el.querySelector('.tag-form')!;
    expect(form.querySelector('sb-field')).toBeNull();
    expect(form.getAttribute('data-align')).toBe('baseline');
    expect([...form.querySelectorAll('.sb-label')].map((n) => n.textContent!.trim())).toEqual(['Symbol', 'Tag']);
  });
});

describe('Watchlist filters summary (v277 §2.3)', () => {
  const host = (f: ComponentFixture<Watchlist>) => f.nativeElement as HTMLElement;
  const summary = (f: ComponentFixture<Watchlist>) => host(f).querySelector('sb-toolbar > .toolbar-summary');
  const searchBox = (f: ComponentFixture<Watchlist>) =>
    host(f).querySelector<HTMLInputElement>('sb-toolbar input[type="search"]')!;
  const search = (f: ComponentFixture<Watchlist>, text: string) => {
    searchBox(f).value = text;
    searchBox(f).dispatchEvent(new Event('input'));
    f.detectChanges();
  };

  it('says nothing while no tag or search narrows the table', () => {
    expect(summary(render())).toBeNull();
  });

  it('counts a tag and a search, and Clear all brings every symbol back', () => {
    const f = render({ tags: { AAPL: ['Tech'] }, symbols: ['AAPL', 'XOM', 'MSFT'] });
    chip(f, 'Tech').click();
    f.detectChanges();
    search(f, 'AA');
    expect(summary(f)!.querySelector('.toolbar-active')!.textContent!.trim()).toBe('2 active');
    summary(f)!.querySelector<HTMLButtonElement>('.toolbar-clear')!.click();
    f.detectChanges();
    expect([...visibleSymbols(f)].sort()).toEqual(['AAPL', 'MSFT', 'XOM']);
    expect(summary(f)).toBeNull();
    expect(chip(f, 'All').getAttribute('aria-pressed')).toBe('true');
    expect(searchBox(f).value).toBe('');
  });

  /** 120 symbols, all tagged and all matching "S", on page 3: neither filter
   *  drops a row, so only an explicit reset can move the page. */
  function onPageThree() {
    const symbols = Array.from({ length: 120 }, (_, i) => `S${100 + i}`);
    const f = render({ symbols, tags: Object.fromEntries(symbols.map((s) => [s, ['Tech']])) });
    const pageBox = () => host(f).querySelector<HTMLInputElement>('input[aria-label="Page number"]')!;
    const turnTo = (n: number) => {
      pageBox().value = String(n);
      pageBox().dispatchEvent(new Event('change'));
      f.detectChanges();
    };
    return { f, turnTo, page: () => pageBox().value };
  }

  it('returns to page 1 on Clear all, not to the page left behind', () => {
    const { f, turnTo, page } = onPageThree();
    turnTo(3);
    search(f, 'S');
    expect(page()).toBe('3');
    summary(f)!.querySelector<HTMLButtonElement>('.toolbar-clear')!.click();
    f.detectChanges();
    expect(page()).toBe('1');
  });

  it.each(['tag', 'search'])('returns to page 1 when the %s filter is removed', (id) => {
    const { f, turnTo, page } = onPageThree();
    chip(f, 'Tech').click();
    search(f, 'S');
    turnTo(3);
    expect(page()).toBe('3');
    f.componentInstance.onFilterRemoved(id);
    f.detectChanges();
    expect(page()).toBe('1');
  });

  it('resets one filter by its control id', () => {
    const f = render({ tags: { AAPL: ['Tech'] }, symbols: ['AAPL', 'XOM'] });
    chip(f, 'Tech').click();
    f.detectChanges();
    search(f, 'A');
    f.componentInstance.onFilterRemoved('tag');
    f.detectChanges();
    expect(chip(f, 'All').getAttribute('aria-pressed')).toBe('true');
    expect(summary(f)!.querySelector('.toolbar-active')!.textContent!.trim()).toBe('1 active');
    f.componentInstance.onFilterRemoved('search');
    f.detectChanges();
    expect(summary(f)).toBeNull();
  });
});
