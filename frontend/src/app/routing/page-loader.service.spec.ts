import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ActivatedRouteSnapshot, NavigationStart, Router, convertToParamMap } from '@angular/router';
import { Observable, Subject, catchError, defer, map, of, switchMap, take, tap } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { EventName } from '../api/event-stream';
import { FRESH_HEADER, FreshRequestService } from '../api/fresh-request.service';
import { errorInterceptor, freshInterceptor } from '../api/interceptors';
import { PageLoader, PageOpen, PageOpenOptions, staleOnRoute } from './page-loader.service';
import { pageMemoryInterceptor } from './page-memory.interceptor';
import { PAGE_MEMORY_TTL_MS, PageMemoryService } from './page-memory.service';
import { BACKGROUND_REFRESH_INFO, isBackgroundRefresh } from './route-loading.service';
import { routeData } from './route-metadata';

const TRADES = '/api/v1/trades';
const PERF = '/api/v1/analytics/performance?days=30';
const SIDE = '/api/v1/trades/summary';
const PAGE: PageOpen = { key: '/trades', staleOn: (event) => event === 'trades' };

describe('PageLoader (v249)', () => {
  let http: HttpClient;
  let backend: HttpTestingController;
  let memory: PageMemoryService;
  let pages: PageLoader;
  let seen: unknown[];

  beforeEach(() => {
    const routerEvents = new Subject<unknown>();
    TestBed.configureTestingModule({ providers: [
      provideZonelessChangeDetection(),
      // errorInterceptor sits outside page memory as in app.config: a load sees ApiError.
      provideHttpClient(withInterceptors([errorInterceptor, freshInterceptor, pageMemoryInterceptor])),
      provideHttpClientTesting(),
      { provide: Router, useValue: { events: routerEvents } },
    ] });
    TestBed.inject(FreshRequestService);
    // End the boot phase as any in-app visit has: boot-phase GETs are fresh and never replayed.
    routerEvents.next(new NavigationStart(1, '/a'));
    routerEvents.next(new NavigationStart(2, '/b'));
    http = TestBed.inject(HttpClient);
    backend = TestBed.inject(HttpTestingController);
    memory = TestBed.inject(PageMemoryService);
    pages = TestBed.inject(PageLoader);
    seen = [];
  });
  afterEach(() => {
    vi.useRealTimers();
    backend.verify();
  });

  /** A store-like load: one GET, its body handed on, failures kept as state (routeRequest's shape). */
  const load = (url = TRADES) => (): Observable<void> =>
    http.get(url).pipe(tap((body) => seen.push(body)), map(() => undefined), catchError(() => of(undefined)));
  const openPage = (options?: PageOpenOptions, factory = load()) => pages.open(PAGE, factory, options).subscribe();
  const firstVisit = (): void => {
    openPage();
    backend.expectOne(TRADES).flush({ v: 1 });
    seen = [];
  };

  it('a first visit records the load and shows no mark', () => {
    openPage();
    expect(memory.served()).toBeNull();
    backend.expectOne(TRADES).flush({ v: 1 });
    expect(memory.hit('/trades')).not.toBeNull();
  });

  it('a revisit inside 60 s replays at once with an updating mark; the background load clears it', () => {
    firstVisit();
    openPage();
    expect(seen).toEqual([{ v: 1 }]);
    expect(memory.served()).toMatchObject({ key: '/trades', status: 'updating' });
    backend.expectOne(TRADES).flush({ v: 2 });
    expect(seen).toEqual([{ v: 1 }, { v: 2 }]);
    expect(memory.served()).toBeNull();
  });

  it('a failed background load turns the mark to refresh failed', () => {
    firstVisit();
    openPage();
    backend.expectOne(TRADES).flush({}, { status: 503, statusText: 'Down' });
    expect(memory.served()?.status).toBe('failed');
  });

  it('a background pass that needs no network still clears the mark', () => {
    openPage(undefined, load(PERF));
    backend.expectOne(PERF).flush({ n: 1 });
    openPage(undefined, load(PERF));
    backend.expectNone(PERF);
    expect(seen).toEqual([{ n: 1 }, { n: 1 }, { n: 1 }]);
    expect(memory.served()).toBeNull();
  });

  it('at 60 s the revisit loads fresh, with no mark', () => {
    vi.useFakeTimers();
    firstVisit();
    vi.advanceTimersByTime(PAGE_MEMORY_TTL_MS);
    openPage();
    expect(seen).toEqual([]);
    expect(memory.served()).toBeNull();
    backend.expectOne(TRADES).flush({ v: 2 });
  });

  it('after a stale mark the revisit loads fresh', () => {
    firstVisit();
    memory.markStale('trades');
    openPage();
    expect(seen).toEqual([]);
    backend.expectOne(TRADES).flush({ v: 2 });
  });

  it('with memory off the revisit loads fresh', () => {
    firstVisit();
    memory.setEnabled(false);
    openPage();
    expect(seen).toEqual([]);
    backend.expectOne(TRADES).flush({ v: 2 });
  });

  it('a background refresh navigation never replays', () => {
    firstVisit();
    openPage({ background: true });
    expect(seen).toEqual([]);
    expect(memory.served()).toBeNull();
    backend.expectOne(TRADES).flush({ v: 2 });
  });

  it('a newer pass of the served page takes the mark over from a cancelled one', () => {
    firstVisit();
    pages.open(PAGE, load()).subscribe().unsubscribe();
    expect(memory.served()?.status).toBe('updating');
    openPage({ background: true });
    const live = backend.match(TRADES).filter((req) => !req.cancelled);
    expect(live).toHaveLength(1);
    live[0].flush({ v: 3 });
    expect(memory.served()).toBeNull();
  });

  it('a replay pass that throws still lets the record pass run and settle the mark', () => {
    firstVisit();
    let runs = 0;
    const failsOnce = (): Observable<void> => {
      const first = ++runs === 1;
      return load()().pipe(map(() => { if (first) throw new Error('replay'); }));
    };
    const failed = vi.fn();
    pages.open(PAGE, failsOnce).subscribe({ error: failed });
    backend.expectOne(TRADES).flush({ v: 2 });
    expect(failed).not.toHaveBeenCalled();
    expect(seen).toEqual([{ v: 1 }, { v: 2 }]);
    expect(memory.served()).toBeNull();
    expect(memory.entryBody(memory.hit('/trades')!, TRADES)).toEqual({ v: 2 });
  });

  it('retry re-runs the served page fresh and sets the mark back to updating', () => {
    firstVisit();
    openPage();
    backend.expectOne(TRADES).flush({}, { status: 503, statusText: 'Down' });
    pages.retry();
    expect(memory.served()?.status).toBe('updating');
    const req = backend.expectOne(TRADES);
    expect(req.request.headers.get(FRESH_HEADER)).toBe('1');
    req.flush({ v: 4 });
    expect(memory.served()).toBeNull();
    expect(memory.entryBody(memory.hit('/trades')!, TRADES)).toEqual({ v: 4 });
  });

  it('retry does nothing when no page is served from memory', () => {
    firstVisit();
    pages.retry();
    backend.expectNone(TRADES);
  });

  it('retry does nothing when the mark belongs to another page', () => {
    firstVisit();
    memory.showServed('/other', Date.now());
    pages.retry();
    backend.expectNone(TRADES);
    expect(memory.served()).toMatchObject({ key: '/other', status: 'updating' });
  });

  it('opening a page while a retry is in flight cancels the retry', () => {
    firstVisit();
    openPage();
    backend.expectOne(TRADES).flush({}, { status: 503, statusText: 'Down' });
    pages.retry();
    const retried = backend.expectOne(TRADES);
    openPage();
    expect(retried.cancelled).toBe(true);
    backend.expectOne(TRADES).flush({ v: 2 });
    expect(memory.served()).toBeNull();
  });

  /** The page's load with a side GET it starts but does not wait for (a resolver's fetchPanel). */
  const withSide = (factory = load()) => (): Observable<void> => defer(() => {
    http.get(SIDE).subscribe();
    return factory();
  });

  it('a superseded pass settling late leaves the mark to the newer pass', () => {
    openPage(undefined, withSide());
    backend.expectOne(SIDE).flush({});
    backend.expectOne(TRADES).flush({ v: 1 });
    openPage(undefined, withSide());
    backend.expectOne(TRADES).flush({ v: 2 });
    const lateSide = backend.expectOne(SIDE);
    openPage({ background: true });
    lateSide.flush({});
    expect(memory.served()?.status).toBe('updating');
    backend.expectOne(TRADES).flush({ v: 3 });
    expect(memory.served()).toBeNull();
  });

  /** Accepts the remembered body and throws on any newer one: a mapper bug behind a 200. */
  const mapped = (body: unknown): void => {
    if ((body as { v: number }).v !== 1) throw new Error('mapper');
  };
  const throwing = (): Observable<void> => http.get(TRADES).pipe(map(mapped));
  const openFailing = (factory: () => Observable<void>, options?: PageOpenOptions) =>
    pages.open(PAGE, factory, options).subscribe({ error: () => undefined });

  it('a load that throws after a 200 fails the mark and is not remembered', () => {
    firstVisit();
    openFailing(throwing);
    backend.expectOne(TRADES).flush({ v: 2 });
    expect(memory.served()?.status).toBe('failed');
    expect(memory.hit('/trades')).toBeNull();
  });

  it('a load that throws after its last response landed never clears the mark first', () => {
    firstVisit();
    const gate = new Subject<void>();
    openFailing(() => http.get(TRADES).pipe(switchMap((body) => gate.pipe(take(1), map(() => mapped(body))))));
    backend.expectOne(TRADES).flush({ v: 2 });
    expect(memory.served()?.status).toBe('updating');
    gate.next();
    expect(memory.served()?.status).toBe('failed');
    expect(memory.hit('/trades')).toBeNull();
  });

  it('a side GET landing after the load threw does not bring the entry back', () => {
    openPage(undefined, withSide());
    backend.expectOne(SIDE).flush({});
    backend.expectOne(TRADES).flush({ v: 1 });
    openFailing(withSide(throwing));
    backend.expectOne(TRADES).flush({ v: 2 });
    backend.expectOne(SIDE).flush({});
    expect(memory.served()?.status).toBe('failed');
    expect(memory.hit('/trades')).toBeNull();
  });

  it('a 404 the load lets through is still an answer, not a failed pass', () => {
    firstVisit();
    openPage();
    backend.expectOne(TRADES);
    openFailing(() => http.get(TRADES).pipe(map(() => undefined)), { background: true });
    backend.match(TRADES).filter((req) => !req.cancelled)[0].flush({}, { status: 404, statusText: 'Gone' });
    expect(memory.served()).toBeNull();
    expect(memory.hit('/trades')).not.toBeNull();
  });
});

describe('staleOnRoute (v249)', () => {
  it("binds the deepest resolver route's refreshOn to its own snapshot", () => {
    const refreshOn = vi.fn((event: EventName, route: ActivatedRouteSnapshot) =>
      event === 'jobs' && route.queryParamMap.get('tab') === 'tuning');
    const child = { data: routeData('Analytics', refreshOn), firstChild: null, queryParamMap: convertToParamMap({ tab: 'tuning' }) };
    const staleOn = staleOnRoute({ data: {}, firstChild: child } as unknown as ActivatedRouteSnapshot);
    expect(staleOn('jobs')).toBe(true);
    expect(staleOn('analytics')).toBe(false);
    expect(refreshOn).toHaveBeenCalledWith('jobs', child);
  });

  it('a route without resolver data goes stale on every event', () => {
    expect(staleOnRoute({} as ActivatedRouteSnapshot)('feed')).toBe(true);
  });

  it('isBackgroundRefresh is exported for startRoute', () => {
    expect(isBackgroundRefresh(BACKGROUND_REFRESH_INFO)).toBe(true);
    expect(isBackgroundRefresh(undefined)).toBe(false);
  });
});
