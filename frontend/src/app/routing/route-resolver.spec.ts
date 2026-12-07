import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { EnvironmentInjector, createEnvironmentInjector, inject, provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ActivatedRouteSnapshot, Router, RouterStateSnapshot, Route } from '@angular/router';
import { NEVER, Observable, Subject, finalize, map, of, tap, throwError } from 'rxjs';
import { describe, expect, it, vi } from 'vitest';

import { ApiError } from '../api/api-error';
import { PreferencesStore } from '../stores/preferences.store';
import { SessionStore } from '../stores/session.store';
import { PageLoader, PageOpen, PageOpenOptions } from './page-loader.service';
import { pageMemoryInterceptor } from './page-memory.interceptor';
import { PageMemoryService } from './page-memory.service';
import { BACKGROUND_REFRESH_INFO } from './route-loading.service';
import { onEvents, routeData } from './route-metadata';
import { startRoute } from './route-resolver';

const route = {} as ActivatedRouteSnapshot;
const state = { url: '/trades?page=2' } as RouterStateSnapshot;
const routed = (config: Route = {}) => ({ routeConfig: config }) as unknown as ActivatedRouteSnapshot;

function setup(expire = vi.fn()) {
  TestBed.configureTestingModule({ providers: [
    { provide: PreferencesStore, useValue: { resolve: () => of(undefined) } },
    { provide: SessionStore, useValue: { expire } },
  ] });
  return expire;
}

const pending = (onCancel: () => void) => new Subject<void>().pipe(finalize(onCancel));

describe('startRoute (v201: routes never block)', () => {
  it('starts preferences before the feature data', () => {
    const order: string[] = [];
    const preferences = { resolve: vi.fn(() => of(undefined).pipe(tap(() => order.push('preferences')))) };
    TestBed.configureTestingModule({
      providers: [
        { provide: PreferencesStore, useValue: preferences },
        { provide: SessionStore, useValue: { expire: vi.fn() } },
      ],
    });
    const resolver = startRoute(() => of(undefined).pipe(tap(() => order.push('feature'))));
    (TestBed.runInInjectionContext(() => resolver(route, state)) as Observable<boolean>).subscribe();
    expect(order).toEqual(['preferences', 'feature']);
  });

  it('keeps the feature load in an injection context when preferences resolve asynchronously', async () => {
    // Cold-start path: preferences.resolve() is a real async round trip, so the
    // switchMap callback runs outside the router's injection context.
    const preferences = {
      resolve: () => new Observable<void>((subscriber) => {
        setTimeout(() => { subscriber.next(); subscriber.complete(); }, 0);
      }),
    };
    TestBed.configureTestingModule({
      providers: [
        { provide: PreferencesStore, useValue: preferences },
        { provide: SessionStore, useValue: { expire: vi.fn() } },
      ],
    });
    let loaded = false;
    const resolver = startRoute(() => {
      inject(SessionStore);
      loaded = true;
      return of(undefined);
    });
    TestBed.runInInjectionContext(() => resolver(route, state));
    await new Promise<void>((resolve) => setTimeout(resolve, 10));
    expect(loaded).toBe(true);
  });

  it('resolves true at once while the feature load is still pending', () => {
    setup();
    let value: boolean | undefined;
    const resolver = startRoute(() => NEVER);
    (TestBed.runInInjectionContext(() => resolver(routed(), state)) as Observable<boolean>)
      .subscribe((v) => { value = v; });
    expect(value).toBe(true);
  });

  it('remembers the requested URL when the background load fails on auth', () => {
    const expire = setup();
    const resolver = startRoute(() => throwError(() => new ApiError('auth', 401, 'expired')));
    let value: boolean | undefined;
    (TestBed.runInInjectionContext(() => resolver(routed(), state)) as Observable<boolean>)
      .subscribe((v) => { value = v; });
    expect(expire).toHaveBeenCalledWith('/trades?page=2');
    expect(value).toBe(true);
  });

  it('drops a non-auth failure without throwing', () => {
    const expire = setup();
    const resolver = startRoute(() => throwError(() => new Error('boom')));
    expect(() => TestBed.runInInjectionContext(() => resolver(routed(), state))).not.toThrow();
    expect(expire).not.toHaveBeenCalled();
  });

  it('a re-run of the same route cancels the previous load', () => {
    setup();
    const config: Route = {};
    let cancelled = 0;
    const resolver = startRoute(() => pending(() => { cancelled += 1; }));
    TestBed.runInInjectionContext(() => resolver(routed(config), state));
    TestBed.runInInjectionContext(() => resolver(routed(config), state));
    expect(cancelled).toBe(1);
  });

  it('loads of two different routes do not cancel each other', () => {
    setup();
    let cancelled = 0;
    const resolver = startRoute(() => pending(() => { cancelled += 1; }));
    TestBed.runInInjectionContext(() => resolver(routed({}), state));
    TestBed.runInInjectionContext(() => resolver(routed({}), state));
    expect(cancelled).toBe(0);
  });

  it('stops the load when the route injector is destroyed', () => {
    setup();
    let cancelled = 0;
    const child = createEnvironmentInjector([], TestBed.inject(EnvironmentInjector));
    const resolver = startRoute(() => pending(() => { cancelled += 1; }));
    child.runInContext(() => resolver(routed(), state));
    child.destroy();
    expect(cancelled).toBe(1);
  });
});

describe('startRoute through page memory (v249)', () => {
  type Open = (page: PageOpen, load: () => Observable<void>, options?: PageOpenOptions) => Observable<void>;
  const withLoader = (open: Open, extra: unknown[] = []) => TestBed.configureTestingModule({ providers: [
    { provide: PreferencesStore, useValue: { resolve: () => of(undefined) } },
    { provide: SessionStore, useValue: { expire: vi.fn() } },
    { provide: PageLoader, useValue: { open } },
    ...(extra as never[]),
  ] });
  const tradesRoute = { routeConfig: {}, data: routeData('Trades', onEvents('trades')), firstChild: null } as unknown as ActivatedRouteSnapshot;

  it("opens the page under the router URL with the route's refreshOn", () => {
    const open = vi.fn<Open>((_page, load) => load());
    withLoader(open);
    TestBed.runInInjectionContext(() => startRoute(() => of(undefined))(tradesRoute, state));
    const [page, , options] = open.mock.calls[0];
    expect(page.key).toBe('/trades?page=2');
    expect(page.staleOn('trades')).toBe(true);
    expect(page.staleOn('analytics')).toBe(false);
    expect(options).toEqual({ background: false });
  });

  it('an event refresh (background navigation) opens with background: true', () => {
    const open = vi.fn<Open>((_page, load) => load());
    withLoader(open, [{ provide: Router, useValue: { currentNavigation: () => ({ extras: { info: BACKGROUND_REFRESH_INFO } }) } }]);
    TestBed.runInInjectionContext(() => startRoute(() => of(undefined))(tradesRoute, state));
    expect(open.mock.calls[0][2]).toEqual({ background: true });
  });

  it('a revisit inside 60 s replays the remembered body at once, then refreshes in the background', () => {
    TestBed.configureTestingModule({ providers: [
      provideZonelessChangeDetection(),
      provideHttpClient(withInterceptors([pageMemoryInterceptor])),
      provideHttpClientTesting(),
      { provide: PreferencesStore, useValue: { resolve: () => of(undefined) } },
      { provide: SessionStore, useValue: { expire: vi.fn() } },
    ] });
    const backend = TestBed.inject(HttpTestingController);
    const seen: unknown[] = [];
    const resolver = startRoute(() => inject(HttpClient).get('/api/v1/trades').pipe(tap((body) => seen.push(body)), map(() => undefined)));
    TestBed.runInInjectionContext(() => resolver(routed({}), state));
    backend.expectOne('/api/v1/trades').flush({ v: 1 });
    TestBed.runInInjectionContext(() => resolver(routed({}), state));
    expect(seen).toEqual([{ v: 1 }, { v: 1 }]);
    expect(TestBed.inject(PageMemoryService).served()).toMatchObject({ key: '/trades?page=2', status: 'updating' });
    backend.expectOne('/api/v1/trades').flush({ v: 2 });
    expect(seen).toEqual([{ v: 1 }, { v: 1 }, { v: 2 }]);
    expect(TestBed.inject(PageMemoryService).served()).toBeNull();
  });
});
