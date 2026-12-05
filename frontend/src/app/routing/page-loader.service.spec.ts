import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ActivatedRouteSnapshot, NavigationStart, Router, convertToParamMap } from '@angular/router';
import { Observable, Subject, catchError, map, of, tap } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { EventName } from '../api/event-stream';
import { FRESH_HEADER, FreshRequestService } from '../api/fresh-request.service';
import { freshInterceptor } from '../api/interceptors';
import { PageLoader, PageOpen, PageOpenOptions, staleOnRoute } from './page-loader.service';
import { pageMemoryInterceptor } from './page-memory.interceptor';
import { PAGE_MEMORY_TTL_MS, PageMemoryService } from './page-memory.service';
import { BACKGROUND_REFRESH_INFO, isBackgroundRefresh } from './route-loading.service';
import { routeData } from './route-metadata';

const TRADES = '/api/v1/trades';
const PERF = '/api/v1/analytics/performance?days=30';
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
      provideHttpClient(withInterceptors([freshInterceptor, pageMemoryInterceptor])),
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
