import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import {
  ApplicationRef,
  Signal,
  WritableSignal,
  provideZonelessChangeDetection,
  signal,
} from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { EventStream } from '../api/event-stream';
import {
  authInterceptor,
  errorInterceptor,
  loadingInterceptor,
} from '../api/interceptors';
import { Collection, MarketMeta, TradeRow } from '../api/models';
import { FakeLiveValues } from '../testing/fake-live-values';
import { LiveValuesStore } from './live-values.store';
import { TradesStore, fromSortParam, liveMeta, liveTickers, toSortParam } from './trades.store';

/* NG42 — the Trades list store. */

class FakeEventStream {
  private readonly counters = new Map<string, WritableSignal<number>>();

  private counterFor(name: string): WritableSignal<number> {
    let counter = this.counters.get(name);
    if (!counter) {
      counter = signal(0);
      this.counters.set(name, counter);
    }
    return counter;
  }

  changes(name: string): Signal<number> {
    return this.counterFor(name).asReadonly();
  }

  raise(name: string): void {
    this.counterFor(name).update((n) => n + 1);
  }
}

const ROW: TradeRow = {
  // SR53 — the plan's own numbers, null here because this fixture is a filled
  // position rather than a waiting plan.
  created_at: '2026-08-01T10:00:00Z',
  trigger_price: null,
  follow_score: null,
  id: 'plan-1',
  origin: 'plan',
  status: 'open',
  ticker: 'AAPL',
  direction: 'bullish',
  strategy: 'RSI',
  horizon: '2w',
  tier: 'A',
  badge: null,
  confidence_level: 4,
  confidence_score: 78,
  quality_score: null,
  entry: 100,
  stop_loss: 94,
  target: 112,
  target2: null,
  target_is_banked_tp1: false,
  stop_kind: 'risk',
  bar_kind: 'progress',
  floor_r: null,
  price_r: null,
  headroom_r: null,
  distance_to_trigger_r: null,
  bars_to_expiry: null,
  banked_fraction: null,
  banked_exit_price: null,
  banked_r: null,
  risk_reward: 2,
  shares: 10,
  open_shares: 10,
  position_value: 1000,
  current_price: 104,
  current_price_stale: false,
  exit_price: null,
  realized_pnl_amount: null,
  pnl_pct: 4,
  r_multiple: null,
  held_hours: 30,
  opened_at: '2026-01-03T14:30:00Z',
  closed_at: null,
  has_note: false,
  today: false,
  // SR7. Present on every row, so the fixture carries them too -- a fixture
  // that drifts from the interface stops representing what the store sees.
  progress_pct: 42.5,
  entry_pct: 20.0,
  progress_band: 'toward_target',
  blink_seconds: 1.4,
  status_label: 'Toward target',
  leg_index: 0,
  leg_total: 1,
};

const COLLECTION: Collection<TradeRow> = {
  items: [ROW],
  total: 90,
  page: 1,
  per_page: 25,
};

describe('sort parameter translation', () => {
  it('spells descending with a leading minus, the way the API does', () => {
    expect(toSortParam({ key: 'pnl_pct', direction: 'desc' })).toBe('-pnl_pct');
    expect(toSortParam({ key: 'pnl_pct', direction: 'asc' })).toBe('pnl_pct');
  });

  it('leaves the parameter off entirely when nothing is sorted', () => {
    // Not an empty string: `sort=` is a parameter the endpoint would have to
    // interpret, and an unsortable field there is a 400.
    expect(toSortParam(null)).toBeUndefined();
  });

  it('round-trips', () => {
    for (const param of ['ticker', '-pnl_pct', 'opened_at']) {
      expect(toSortParam(fromSortParam(param))).toBe(param);
    }
  });

  it('reads nothing as no sort', () => {
    expect(fromSortParam(undefined)).toBeNull();
    expect(fromSortParam('')).toBeNull();
  });
});

describe('liveMeta', () => {
  const meta = { as_of: '2026-10-29T14:00:00Z', refreshing: false, stale_count: 0, missing_count: 1,
    incomplete: true, computed_at: null, stale_inputs: false, source: 'request', error: null } as MarketMeta;
  it('is null without a server meta', () => expect(liveMeta(undefined, [])).toBeNull());
  it('takes the oldest row as-of', () =>
    expect(liveMeta(meta, [{ price_as_of: '2026-10-29T14:05:00Z' }, { price_as_of: '2026-10-29T14:02:00Z' }])?.as_of)
      .toBe('2026-10-29T14:02:00Z'));
  it('falls back to the server as-of when no row has one', () =>
    expect(liveMeta(meta, [{ price_as_of: null }, {}])?.as_of).toBe('2026-10-29T14:00:00Z'));
  it('is refreshing when any row is', () =>
    expect(liveMeta(meta, [{ price_refreshing: true }])?.refreshing).toBe(true));
  it('is refreshing when the server says so', () =>
    expect(liveMeta({ ...meta, refreshing: true }, [])?.refreshing).toBe(true));
  it('keeps the server missing count (FX misses included)', () =>
    expect(liveMeta(meta, [{ price_as_of: '2026-10-29T14:05:00Z' }])?.missing_count).toBe(1));
});

describe('liveTickers', () => {
  it('lists the unique tickers of the PENDING, ACTIVE and PARTIAL rows only', () => {
    expect(liveTickers([
      { ticker: 'MSFT', status: 'ACTIVE' }, { ticker: 'MSFT', status: 'PARTIAL' },
      { ticker: 'AAPL', status: 'CLOSED' }, { ticker: 'NVDA', status: 'PENDING' },
      { ticker: 'AMD', status: 'CANCELLED' },
    ])).toEqual(['MSFT', 'NVDA']);
  });
  it('is empty for no rows', () => expect(liveTickers([])).toEqual([]));
});

describe('TradesStore', () => {
  let store: InstanceType<typeof TradesStore>;
  let backend: HttpTestingController;
  let events: FakeEventStream;
  let live: FakeLiveValues;

  beforeEach(() => {
    events = new FakeEventStream();
    live = new FakeLiveValues();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(
          withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor]),
        ),
        provideHttpClientTesting(),
        { provide: EventStream, useValue: events },
        { provide: LiveValuesStore, useValue: live },
        TradesStore,
      ],
    });
    store = TestBed.inject(TradesStore);
    backend = TestBed.inject(HttpTestingController);
  });

  const tick = () => TestBed.inject(ApplicationRef).tick();
  const expectRequest = () => backend.expectOne((r) => r.url === '/api/v1/trades');
  const respond = (body: Partial<Collection<TradeRow>> = {}) =>
    expectRequest().flush({ ...COLLECTION, ...body });

  it('does not load until a query has been set', () => {
    // Regression for the Dashboard bug where each of the three per-status
    // group panels (retired in v85 -- see positions-table.ts) raced an
    // unfiltered request against its own real one: the store must never
    // fetch on the untouched placeholder query, only once a real
    // setQuery() has actually landed.
    tick();
    backend.expectNone((r) => r.url === '/api/v1/trades');
  });

  it('loads as soon as setQuery is called, with no separate bootstrap call', () => {
    store.setQuery({ page: 1, per_page: 25 });
    tick();
    respond();

    expect(store.rows()).toHaveLength(1);
    expect(store.empty()).toBe(false);
  });

  it('rows take a newer live quote in place', () => {
    store.setQuery({ page: 1, per_page: 25 });
    tick();
    respond({ items: [{ ...ROW, status: 'ACTIVE', ticker: 'MSFT', current_price: 410, price_as_of: '2026-10-29T14:00:00Z' }] });
    expect(store.rows()[0].current_price).toBe(410);

    live.set('MSFT', { price: 412, as_of: '2026-10-29T14:01:00Z' });

    expect(store.rows()[0].current_price).toBe(412);
    expect(store.rows()[0].price_as_of).toBe('2026-10-29T14:01:00Z');
  });

  it('an older live quote never replaces a newer row price', () => {
    store.setQuery({ page: 1, per_page: 25 });
    tick();
    respond({ items: [{ ...ROW, status: 'ACTIVE', ticker: 'MSFT', current_price: 410, price_as_of: '2026-10-29T14:00:00Z' }] });
    live.set('MSFT', { price: 399, as_of: '2026-10-29T13:00:00Z' });
    expect(store.rows()[0].current_price).toBe(410);
  });

  it('a closed row never takes a live quote, its age or its refresh mark', () => {
    store.setQuery({ page: 1, per_page: 25 });
    tick();
    respond({ items: [
      { ...ROW, ticker: 'MSFT', status: 'CLOSED', current_price: null, price_as_of: null },
      { ...ROW, ticker: 'MSFT', status: 'ACTIVE', current_price: 410, price_as_of: '2026-10-29T14:00:00Z' },
    ] });
    live.set('MSFT', { price: 412, as_of: '2026-10-29T14:01:00Z', refreshing: true });

    const [closed, open] = store.rows();
    expect(closed.price_as_of ?? null).toBeNull();
    expect(closed.price_refreshing ?? false).toBe(false);
    expect(closed.current_price).toBeNull();
    expect(open.price_as_of).toBe('2026-10-29T14:01:00Z');
  });

  it('a page of only closed rows is returned untouched', () => {
    store.setQuery({ page: 1, per_page: 25 });
    tick();
    respond({ items: [{ ...ROW, ticker: 'AAPL', status: 'CLOSED', price_as_of: null }] });
    live.set('AAPL', { price: 190, as_of: '2026-10-29T14:01:00Z', refreshing: true });
    expect(store.rows()[0].price_as_of ?? null).toBeNull();
  });

  it('meta follows the server meta and the patched rows', () => {
    store.setQuery({ page: 1, per_page: 25 });
    tick();
    const market_meta = { as_of: '2026-10-29T14:00:00Z', refreshing: false, stale_count: 0, missing_count: 0,
      incomplete: false, source: 'request', error: null } as MarketMeta;
    respond({ items: [{ ...ROW, status: 'ACTIVE', ticker: 'MSFT', current_price: 410, price_as_of: '2026-10-29T14:00:00Z' }], market_meta } as Partial<Collection<TradeRow>>);
    expect(store.meta()?.refreshing).toBe(false);
    live.set('MSFT', { price: 410, as_of: '2026-10-29T14:00:00Z', refreshing: true });
    expect(store.meta()?.refreshing).toBe(true);
  });

  it('meta is null from an older server', () => {
    store.setQuery({ page: 1, per_page: 25 });
    tick();
    respond();
    expect(store.meta()).toBeNull();
  });

  it('sends the query it was given', () => {
    store.setQuery({ page: 2, per_page: 25, status: 'open', sort: '-pnl_pct' });
    tick();

    const request = expectRequest();
    expect(request.request.params.get('page')).toBe('2');
    expect(request.request.params.get('status')).toBe('open');
    expect(request.request.params.get('sort')).toBe('-pnl_pct');
    request.flush(COLLECTION);
  });

  /* -- SR52: the filters that had no control -------------------------- */

  it('sends the five filters that had no control', () => {
    store.setQuery({
      page: 1,
      per_page: 25,
      strategy: 'RSI Divergence',
      horizon: '6m',
      tier: 'C',
      badge: 'WEAK',
      confidence: '5',
    });
    tick();

    const params = expectRequest().request.params;
    expect(params.get('strategy')).toBe('RSI Divergence');
    expect(params.get('horizon')).toBe('6m');
    expect(params.get('tier')).toBe('C');
    expect(params.get('badge')).toBe('WEAK');
    // `confidence` in the URL, `confidence_level` on the row. The server
    // bridges the two through _FILTER_KEYS.
    expect(params.get('confidence')).toBe('5');
  });

  it('sends has_note=false rather than dropping it', () => {
    // The subtle one. `toParams` skips undefined, null and '' — and `false` is
    // none of the three, which is what makes "trades with NO note" a filter
    // rather than the same request as not filtering at all. If this ever
    // regresses, the No-note option silently returns everything.
    store.setQuery({ page: 1, per_page: 25, has_note: false });
    tick();

    expect(expectRequest().request.params.get('has_note')).toBe('false');
  });

  it('counts each new filter as active', () => {
    // The count beside Clear has to agree with what is on screen, so a filter
    // the bar can set must be a filter the count can see.
    store.setQuery({
      page: 1,
      per_page: 25,
      badge: 'WEAK',
      confidence: '5',
      has_note: false,
    });
    expect(store.activeFilterCount()).toBe(3);
  });

  it('refetches when the query changes', () => {
    store.setQuery({ page: 1, per_page: 25 });
    tick();
    respond();

    store.setQuery({ page: 1, per_page: 25, status: 'win' });
    tick();
    expect(expectRequest().request.params.get('status')).toBe('win');
  });

  it('reissues the current query on a trades event', () => {
    // Events are thin -- they say "trades changed", not what changed. A store
    // that patched a row would be a second, drifting copy of the server data.
    store.setQuery({ page: 3, per_page: 25, status: 'open' });
    tick();
    respond();

    store.load();

    const request = expectRequest();
    expect(request.request.params.get('page')).toBe('3');
    expect(request.request.params.get('status')).toBe('open');
    request.flush(COLLECTION);
  });

  it('does not refetch on an unrelated event', () => {
    store.setQuery({ page: 1, per_page: 25 });
    tick();
    respond();

    events.raise('watchlist');
    tick();

    backend.verify();
  });

  it('maps the envelope to the table pagination contract', () => {
    store.setQuery({ page: 1, per_page: 25 });
    tick();
    respond({ total: 90, page: 2, per_page: 25 });

    expect(store.pagination()).toEqual({ total: 90, page: 2, perPage: 25 });
  });

  it('has no pagination before anything has loaded', () => {
    // Otherwise the table shows a pager claiming one page of nothing.
    expect(store.pagination()).toBeNull();
    expect(store.empty()).toBe(true);
  });

  it('counts filters, but not paging or sorting', () => {
    // Paging and sorting hide nothing, so counting them would report a
    // filtered list that is not filtered.
    store.setQuery({ page: 4, per_page: 25, sort: '-pnl_pct' });
    expect(store.activeFilterCount()).toBe(0);

    store.setQuery({ page: 1, per_page: 25, status: 'open', ticker: 'AAPL' });
    expect(store.activeFilterCount()).toBe(2);
  });

  it('ignores empty filter values in the count', () => {
    store.setQuery({ page: 1, per_page: 25, status: '', ticker: undefined });
    expect(store.activeFilterCount()).toBe(0);
  });

  /* -- v85 D32: the opened-at range ------------------------------------ */

  it('sends the range to the API when both bounds are set', () => {
    store.setQuery({
      page: 1,
      per_page: 25,
      openedFrom: '2026-04-01',
      openedTo: '2026-04-28',
    });
    tick();

    const params = expectRequest().request.params;
    expect(params.get('opened_from')).toBe('2026-04-01');
    expect(params.get('opened_to')).toBe('2026-04-28');
  });

  it('omits a bound that is null rather than sending an empty parameter', () => {
    store.setQuery({
      page: 1,
      per_page: 25,
      openedFrom: '2026-04-01',
      openedTo: null,
    });
    tick();

    const params = expectRequest().request.params;
    expect(params.get('opened_from')).toBe('2026-04-01');
    expect(params.has('opened_to')).toBe(false);
  });

  it('counts the range as one active filter, not two', () => {
    store.setQuery({
      page: 1,
      per_page: 25,
      openedFrom: '2026-04-01',
      openedTo: '2026-04-28',
    });
    expect(store.activeFilterCount()).toBe(1);
  });

  it('counts the close window as one active filter, not two (v257)', () => {
    store.setQuery({ page: 1, per_page: 25, status: 'closed', closedFrom: 'a', closedTo: 'b' });
    expect(store.activeFilterCount()).toBe(2);
    store.setQuery({ page: 1, per_page: 25, closedFrom: null, closedTo: null });
    expect(store.activeFilterCount()).toBe(0);
  });

  it('keeps the rows on screen when a refetch fails', () => {
    store.setQuery({ page: 1, per_page: 25 });
    tick();
    respond();

    store.load();
    expectRequest().error(new ProgressEvent('error'), { status: 0 });

    expect(store.rows()).toHaveLength(1);
    expect(store.error()).toContain('not responding');
  });

  it('clears the error once a refetch succeeds', () => {
    store.setQuery({ page: 1, per_page: 25 });
    tick();
    expectRequest().error(new ProgressEvent('error'), { status: 0 });
    expect(store.error()).not.toBeNull();

    store.load();
    respond();

    expect(store.error()).toBeNull();
  });

  it('exposes the sort as the table understands it', () => {
    store.setQuery({ page: 1, per_page: 25, sort: '-held' });
    expect(store.sort()).toEqual({ key: 'held', direction: 'desc' });
  });
});
