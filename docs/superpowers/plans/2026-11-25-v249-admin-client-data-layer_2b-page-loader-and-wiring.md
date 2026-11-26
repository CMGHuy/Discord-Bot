# v249 — Admin client data layer, part 2b: page loader and wiring (V249-7, V249-8, V249-9)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Pull one task at a time (`grep -n "^### Task V249-8" -A 400 <this file>`); never read the part whole.

**Spec:** [2026-11-25-v249-admin-client-data-layer-design.md](../specs/2026-11-25-v249-admin-client-data-layer-design.md)
**Index:** [2026-11-25-v249-admin-client-data-layer_0-index.md](2026-11-25-v249-admin-client-data-layer_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation and the task ledger live there and bind every task here.

Scope (spec § 1, § 7 "Cache wiring and lifecycle"): `PageLoader` and `startRoute` routed through it, stale-marking of every raised event, the clears (writes, mutation refresh, logout, expire), and the Dashboard's participation. It builds on part 2 (`2026-11-25-v249-admin-client-data-layer_2-page-memory-core.md`: `PageMemoryService`, `pageMemoryInterceptor`). Split from part 2 when it passed 1500 lines; task ids and contracts are unchanged.

Shared facts for every task in this part (verified at HEAD a4fdcac1):

- `F` = `frontend/src/app`. Angular 21.2 zoneless, RxJS 7.8, Vitest 4. `Router` is `providedIn: 'root'`, so a service may `inject(Router)` in a spec without `provideRouter`.
- HttpClient runs the interceptor chain **at subscribe time, synchronously**; that is what lets a synchronous "scope" mark the requests a load issues (`FreshRequestService.markFresh`, `F/api/fresh-request.service.ts`, already relies on it).
- `F/routing/route-resolver.ts` `startRoute(load)` captures `EnvironmentInjector`, cancels the route config's previous load (`inFlight` WeakMap), runs `preferences.resolve()` then `load(route)` and returns `of(true)`.
- `F/routing/route-loading.service.ts:15-17` `BACKGROUND_REFRESH_INFO` and a module-private `isBackgroundRefresh`; `RouteRefreshService` (`F/routing/route-refresh.service.ts`) re-navigates with that info for event refreshes.
- `F/api/interceptors.ts` holds `authInterceptor`, `errorInterceptor`, `loadingInterceptor`, `routeRefreshInterceptor` (`:89`), `freshInterceptor` (`:102`, adds `FRESH_HEADER` = `X-Swingbot-Fresh: 1`). The chain in `F/app.config.ts` is `[loadingInterceptor, forbiddenInterceptor, errorInterceptor, authInterceptor, routeRefreshInterceptor, freshInterceptor]`; the last entry is innermost (nearest the backend, first to see a raw `HttpErrorResponse`).
- Inside `effect()` every signal read is tracked: the new service reads its own signals through `untracked` so a store effect that opens a page never re-runs on the mark.

# Phase 2 (continued) — Page loader and wiring

### Task V249-7: `PageLoader.open` / `retry` (hit → replay + background, miss → record, background refresh bypass)

**Model:** sonnet — a new root service with HttpTestingController tests and a one-word export.

**Files:**
- Create: `frontend/src/app/routing/page-loader.service.ts`
- Create: `frontend/src/app/routing/page-loader.service.spec.ts`
- Modify: `frontend/src/app/routing/route-loading.service.ts:16-17` (export `isBackgroundRefresh`)

**Interfaces:**
- Consumes (V249-5/5b): `PageMemoryService.hit()`, `within()`, `beginRecording()`, `showServed()`, `settleServed()`, `markServedUpdating()`, `served`, `entryBody()`, `markStale()`, `setEnabled()`; `PageRecording`, `StalePredicate`, `PAGE_MEMORY_TTL_MS`. (V249-6): `pageMemoryInterceptor`. Existing: `FreshRequestService.markFresh()` / `FRESH_HEADER`, `freshInterceptor`, `RESOLVER_ROUTE_DATA`, `ResolverRouteData`, `routeData`, `onEvents`, `BACKGROUND_REFRESH_INFO`.
- Produces (index ledger, final): `interface PageOpen { readonly key: string; readonly staleOn: StalePredicate }`; `interface PageOpenOptions { readonly background?: boolean }`; `export function staleOnRoute(route: ActivatedRouteSnapshot): StalePredicate`; `PageLoader` (root): `open(page: PageOpen, load: () => Observable<void>, options?: PageOpenOptions): Observable<void>`, `retry(): void`; `export const isBackgroundRefresh: (info: unknown) => boolean` from `route-loading.service.ts`. V249-8 (`startRoute`), V249-9 (Dashboard), V249-10 (Retry button), V249-12, V249-15, V249-17 call these.

How it works (index Architecture):

- **Hit** (fresh, not stale, memory on, not a background refresh): `showServed(key, fetchedAt)`, then `merge(replay, record)` — the replay pass runs `load()` inside a replay scope, so its GETs are answered synchronously from the entry and land in the store first; the record pass runs `load()` again in a record scope and refreshes the entry. The page's stores keep the replayed data on screen while the second pass is in flight, exactly as an event refresh does today.
- **Miss**: one record pass.
- **The mark** is settled by the newest record pass of the page on screen (`owner`): `settled(true)` clears it, `settled(false)` turns it to "refresh failed". A 404 is no failure (V249-6 records it as an answer and replays it as a 404, partner 2026-11-26), so a page whose load reads one — a Calendar day without trades — settles `true`; nothing here changes for it. A pass cancelled before it finished (the route re-ran: `startRoute` unsubscribes the old load first) never settles the mark — the next pass of the same page (an event refresh, `background: true`) takes it over. A pass that *completed* still settles once its side requests (e.g. `fetchPanel` calls a resolver starts) have all landed, because `settled` counts every tracked GET.
- **Retry** re-runs the served page's last load in a record scope inside `FreshRequestService.markFresh` (every GET carries `X-Swingbot-Fresh`, so nothing is answered from memory), mark back to `updating`.
- `staleOnRoute(route)` binds the deepest resolver route's `refreshOn` to its own snapshot (spec § 7: "Each entry stores the `ResolverRouteData` of the route that produced it, so stale-marking calls that route's `refreshOn` without re-matching the URL"); no resolver data → every event marks it stale (safe for Goal 2).

- [ ] **Step 1: Write the failing `PageLoader` spec**

Create `frontend/src/app/routing/page-loader.service.spec.ts`:

```ts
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
```

- [ ] **Step 2: Run it to verify it fails**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/routing/page-loader.service.spec.ts`
Expected: FAIL — `Cannot find module './page-loader.service'`.

- [ ] **Step 3: Export `isBackgroundRefresh`**

In `frontend/src/app/routing/route-loading.service.ts` change `const isBackgroundRefresh = (info: unknown): boolean =>` to `export const isBackgroundRefresh = (info: unknown): boolean =>` (body unchanged).

- [ ] **Step 4: Write `PageLoader`**

Create `frontend/src/app/routing/page-loader.service.ts`:

```ts
import { Injectable, inject, untracked } from '@angular/core';
import { ActivatedRouteSnapshot } from '@angular/router';
import { Observable, Subscription, defer, merge, take } from 'rxjs';

import { FreshRequestService } from '../api/fresh-request.service';
import { PageMemoryService, PageRecording, StalePredicate } from './page-memory.service';
import { RESOLVER_ROUTE_DATA, ResolverRouteData } from './route-metadata';

export interface PageOpen { readonly key: string; readonly staleOn: StalePredicate; }
export interface PageOpenOptions { readonly background?: boolean; }

/** The `refreshOn` of the deepest route carrying resolver data, bound to that
 *  snapshot (spec § 7). No such route: every event marks the page stale. */
export function staleOnRoute(route: ActivatedRouteSnapshot): StalePredicate {
  let match: ActivatedRouteSnapshot | null = null;
  for (let at: ActivatedRouteSnapshot | null = route; at; at = at.firstChild ?? null) {
    if (at.data?.[RESOLVER_ROUTE_DATA]) match = at;
  }
  const meta = match?.data[RESOLVER_ROUTE_DATA] as ResolverRouteData | undefined;
  if (!match || !meta) return () => true;
  const owner = match;
  return (event) => meta.refreshOn(event, owner);
}

interface LastOpen { readonly page: PageOpen; readonly load: () => Observable<void>; }

/**
 * v249: every page load goes through here. A hit replays the remembered
 * bodies through the same load (the stores land them synchronously), shows
 * the "as of" mark and refreshes in the background; a miss loads as before.
 */
@Injectable({ providedIn: 'root' })
export class PageLoader {
  private readonly memory = inject(PageMemoryService);
  private readonly fresh = inject(FreshRequestService);
  /** The record pass whose outcome settles the mark on screen. */
  private owner: PageRecording | null = null;
  private last: LastOpen | null = null;
  private retrying: Subscription | null = null;

  open(page: PageOpen, load: () => Observable<void>, options: PageOpenOptions = {}): Observable<void> {
    return defer(() => {
      this.stopRetry();
      this.last = { page, load };
      const entry = options.background ? null : this.memory.hit(page.key);
      const owns = entry !== null || untracked(this.memory.served)?.key === page.key;
      if (entry === null) return this.recordPass(page, load, owns);
      this.memory.showServed(page.key, entry.fetchedAt);
      return merge(this.memory.within({ kind: 'replay', entry }, defer(load)), this.recordPass(page, load, owns));
    });
  }

  /** The mark's Retry: the served page's last load again, fresh. */
  retry(): void {
    const mark = untracked(this.memory.served);
    const last = this.last;
    if (!mark || last?.page.key !== mark.key) return;
    this.stopRetry();
    this.memory.markServedUpdating(mark.key);
    this.retrying = this.fresh.markFresh(() =>
      this.recordPass(last.page, last.load, true).subscribe({ error: () => undefined }));
  }

  private recordPass(page: PageOpen, load: () => Observable<void>, owns: boolean): Observable<void> {
    return new Observable<void>((subscriber) => {
      const recording = this.memory.beginRecording(page.key, page.staleOn);
      let ended = false;
      let cancelled = false;
      if (owns) this.own(recording, () => !cancelled);
      const inner = this.memory.within({ kind: 'record', recording }, defer(load)).subscribe({
        next: (value) => subscriber.next(value),
        error: (error: unknown) => { ended = true; subscriber.error(error); },
        complete: () => { ended = true; subscriber.complete(); },
      });
      recording.seal();
      return () => {
        if (!ended) cancelled = true;
        inner.unsubscribe();
      };
    });
  }

  private own(recording: PageRecording, live: () => boolean): void {
    this.owner = recording;
    recording.settled.pipe(take(1)).subscribe((ok) => {
      if (this.owner !== recording || !live()) return;
      this.owner = null;
      this.memory.settleServed(recording.key, ok);
    });
  }

  private stopRetry(): void {
    this.retrying?.unsubscribe();
    this.retrying = null;
  }
}
```

- [ ] **Step 5: Run the `PageLoader` spec**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/routing/page-loader.service.spec.ts`
Expected: PASS.

- [ ] **Step 6: Lint and commit**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/routing/route-loading.service.spec.ts`
Expected: PASS.

Run: `npm --prefix frontend run lint`
Expected: no errors.

```bash
git add frontend/src/app/routing/page-loader.service.ts frontend/src/app/routing/page-loader.service.spec.ts frontend/src/app/routing/route-loading.service.ts
git commit -m "feat(ui): v249 PageLoader -- replay a remembered page then refresh it, mark owner, retry"
```

### Task V249-8: `startRoute` through `PageLoader`; stale-mark every raised event before throttle/debounce/pending; clear on every write, mutation refresh, logout, expire

**Model:** sonnet — four small hook-ins to existing routing and session code, each with focused spec additions.

**Files:**
- Modify: `frontend/src/app/routing/route-resolver.ts` (imports, doc comment, body `:29-38`)
- Modify: `frontend/src/app/routing/route-resolver.spec.ts` (imports; new describe appended)
- Modify: `frontend/src/app/routing/route-refresh.service.ts` (imports, fields, constructor `:31-41`, `requestMutationRefresh` `:42-45`)
- Modify: `frontend/src/app/routing/route-refresh.service.spec.ts` (`start` helper `:15-26`; new describe appended)
- Modify: `frontend/src/app/api/interceptors.ts` (`routeRefreshInterceptor` `:88-98`, one import)
- Modify: `frontend/src/app/api/interceptors.spec.ts` (imports; two tests after `'a POST that closes a trade still asks for a route refresh'`)
- Modify: `frontend/src/app/stores/session.store.ts` (`withMethods` parameters `:105`, `logout` `:188-198`, `expire` `:209-220`)
- Modify: `frontend/src/app/stores/session.store.spec.ts` (two tests after `'logs out locally even when the server call fails'`)

**Interfaces:**
- Consumes (V249-7): `PageLoader.open(page, load, options)`, `PageOpen`, `PageOpenOptions`, `staleOnRoute(route)`, `isBackgroundRefresh(info)`; (V249-6) `pageMemoryInterceptor`; (V249-5/5b): `PageMemoryService.served`, `markStale(event)`, `clear()`, `generation()`, `hit()`, `beginRecording()`, `recordBody()`; `StalePredicate`.
- Produces: none new; `startRoute(load)`'s signature and `of(true)` return are unchanged; `RouteRefreshService.requestMutationRefresh()` now also empties page memory. V249-14 edits `route-refresh.service.ts` again (poll interest) on top of this.

**`startRoute`.** Per the index Architecture, `Router ── startRoute(load) ──► PageLoader.open({key: state.url, staleOn}, load, {background})`. The page key is `RouterStateSnapshot.url` (path + query string, Global Constraints "Numbers"); `background` is read synchronously from the current navigation, because `RouteRefreshService` marks event refreshes with `BACKGROUND_REFRESH_INFO` and those must never replay (Global Constraints "Never served from memory"). The `load` stays wrapped in `runInInjectionContext(injector, …)` and now runs twice on a hit (replay, then record), both inside that context. The route config's previous load is still cancelled first, which is what lets `PageLoader` hand the mark to the newer pass (V249-7).

Rules (Global Constraints "Clears" and "Stale-marking"; spec § 7):

- `markStale(event)` runs for **every** event `EventStream.raised` emits, first thing in the subscription — before `accept()` (the `scan` 5 s throttle), before the 300 ms debounce and before `refresh()`'s `loading.pending()` early return. A held or dropped refresh must never also drop an invalidation (index Review Focus 1).
- Every successful non-GET clears, including `SKIP_ROUTE_REFRESH` requests and `POST /market/refresh` (they still do not re-navigate).
- `requestMutationRefresh()`, `SessionStore.logout()` and `SessionStore.expire()` clear. (A 401 clears in `pageMemoryInterceptor`, V249-6; `expire()` also runs on it through `UnauthorizedService`.)

- [ ] **Step 1: Write the failing resolver tests (startRoute)**

In `frontend/src/app/routing/route-resolver.spec.ts` extend the imports:

```ts
import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { EnvironmentInjector, createEnvironmentInjector, inject, provideZonelessChangeDetection } from '@angular/core';
import { ActivatedRouteSnapshot, Router, RouterStateSnapshot, Route } from '@angular/router';
import { NEVER, Observable, Subject, finalize, map, of, tap, throwError } from 'rxjs';
```
```ts
import { PageLoader, PageOpen, PageOpenOptions } from './page-loader.service';
import { pageMemoryInterceptor } from './page-memory.interceptor';
import { PageMemoryService } from './page-memory.service';
import { BACKGROUND_REFRESH_INFO } from './route-loading.service';
import { onEvents, routeData } from './route-metadata';
```

and append:

```ts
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
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/routing/route-resolver.spec.ts`
Expected: FAIL — the three new tests (`open` never called; no replay).

- [ ] **Step 2: Route `startRoute` through `PageLoader`**

In `frontend/src/app/routing/route-resolver.ts` change the router import to `import { ActivatedRouteSnapshot, ResolveFn, Route, Router } from '@angular/router';`, add

```ts
import { PageLoader, PageOpen, staleOnRoute } from './page-loader.service';
import { isBackgroundRefresh } from './route-loading.service';
```

append to the doc comment above `startRoute`: ` * v249: the load runs through PageLoader under the router URL, so a revisit inside 60 s replays its remembered bodies first; an event refresh (BACKGROUND_REFRESH_INFO) never replays.`, and replace the body from `const key = route.routeConfig;` through `.subscribe({` with:

```ts
    const pages = inject(PageLoader);
    const background = isBackgroundRefresh(inject(Router).currentNavigation?.()?.extras.info);
    const page: PageOpen = { key: state.url, staleOn: staleOnRoute(route) };
    const run = (): Observable<void> => runInInjectionContext(injector, () => load(route));
    const key = route.routeConfig;
    if (key) inFlight.get(key)?.unsubscribe();
    const subscription = preferences.resolve()
      .pipe(switchMap(() => pages.open(page, run, { background })))
      .subscribe({
```

(the `error` handler, `inFlight.set`, the `DestroyRef` hook and `return of(true)` stay as they are).

- [ ] **Step 3: Run the routing specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/routing/route-resolver.spec.ts`
Expected: PASS (old and new tests).

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/app.routes.spec.ts`
Expected: PASS (route config unchanged).

- [ ] **Step 4: Write the failing route-refresh tests**

In `frontend/src/app/routing/route-refresh.service.spec.ts` add the import

```ts
import { PageMemoryService, StalePredicate } from './page-memory.service';
```

give `start` a third parameter and use it in the loading stub:

```ts
  const start = (refreshOn: RefreshPredicate, url = '/dashboard', pending = false) => {
```
```ts
      { provide: RouteLoadingService, useValue: { pending: () => pending } },
```

and append inside the outer describe, before its closing `});`:

```ts
  describe('page memory (v249)', () => {
    /** A remembered page `key`, recorded now (fake timers keep `now` fixed). */
    const remember = (key: string, staleOn: StalePredicate): PageMemoryService => {
      const memory = TestBed.inject(PageMemoryService);
      const recording = memory.beginRecording(key, staleOn);
      memory.recordBody(recording, `/api/v1${key}`, {});
      recording.seal();
      return memory;
    };

    it('an event marks a page that is not on screen stale: its next visit misses', () => {
      start(() => false, '/dashboard');
      const memory = remember('/trades', (event) => event === 'trades');
      remember('/risk', (event) => event === 'risk');
      raised.next('trades');
      expect(memory.hit('/trades')).toBeNull();
      expect(memory.hit('/risk')).not.toBeNull();
      vi.advanceTimersByTime(300);
      expect(navigateByUrl).not.toHaveBeenCalled();
    });

    it('marks every raised event, even a scan the 5 s throttle holds back', () => {
      start((event) => event === 'scan', '/system/scan');
      const markStale = vi.spyOn(TestBed.inject(PageMemoryService), 'markStale');
      raised.next('scan');
      raised.next('scan');
      expect(markStale.mock.calls).toEqual([['scan'], ['scan']]);
    });

    it('marks while a navigation is pending, though the reload is skipped', () => {
      start((event) => event === 'trades', '/trades', true);
      const memory = remember('/trades', (event) => event === 'trades');
      raised.next('trades');
      vi.advanceTimersByTime(300);
      expect(navigateByUrl).not.toHaveBeenCalled();
      expect(memory.hit('/trades')).toBeNull();
    });

    it('a mutation refresh empties page memory', () => {
      start(() => false);
      const memory = remember('/trades', () => false);
      const before = memory.generation();
      TestBed.inject(RouteRefreshService).requestMutationRefresh();
      expect(memory.generation()).toBe(before + 1);
      expect(memory.hit('/trades')).toBeNull();
    });
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/routing/route-refresh.service.spec.ts`
Expected: FAIL — the four new tests (nothing marks or clears yet).

- [ ] **Step 5: Mark and clear in `RouteRefreshService`**

In `frontend/src/app/routing/route-refresh.service.ts` add `import { PageMemoryService } from './page-memory.service';`, add the field below `private readonly loading = …;`:

```ts
  private readonly memory = inject(PageMemoryService);
```

replace the first constructor line `inject(EventStream).raised.subscribe((event) => this.accept(event));` with:

```ts
    inject(EventStream).raised.subscribe((event) => {
      // v249: page memory first -- before the scan throttle, the 300 ms
      // debounce and refresh()'s pending-navigation return, none of which
      // may lose an invalidation. Marks every remembered page, on screen or not.
      this.memory.markStale(event);
      this.accept(event);
    });
```

and replace `requestMutationRefresh()` with:

```ts
  /** A write landed: no remembered page may outlive it (v249), and the
   *  page on screen reloads. */
  requestMutationRefresh(): void {
    this.memory.clear();
    this.mutationPending = true;
    this.settle.next();
  }
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/routing/route-refresh.service.spec.ts`
Expected: PASS (old and new tests).

- [ ] **Step 6: Write the failing interceptor tests**

In `frontend/src/app/api/interceptors.spec.ts` change the first import to `import { HttpClient, HttpContext, provideHttpClient, withInterceptors } from '@angular/common/http';`, change the interceptors import to

```ts
import { SKIP_ROUTE_REFRESH, authInterceptor, errorInterceptor, freshInterceptor, loadingInterceptor, routeRefreshInterceptor } from './interceptors';
```

add `import { PageMemoryService } from '../routing/page-memory.service';`, and insert after the test `'a POST that closes a trade still asks for a route refresh'`:

```ts
  it('every successful write empties page memory, also one that skips the route refresh (v249)', () => {
    const clear = vi.spyOn(TestBed.inject(PageMemoryService), 'clear');
    http.post('/api/v1/market/refresh', {}).subscribe();
    backend.expectOne('/api/v1/market/refresh').flush({}, { status: 202, statusText: 'Accepted' });
    http.post('/api/v1/settings', {}, { context: new HttpContext().set(SKIP_ROUTE_REFRESH, true) }).subscribe();
    backend.expectOne('/api/v1/settings').flush({});
    http.delete('/api/v1/trades/x').subscribe();
    backend.expectOne('/api/v1/trades/x').flush({});
    expect(clear).toHaveBeenCalledTimes(3);
  });

  it('a failed write or any read leaves page memory alone (v249)', () => {
    const clear = vi.spyOn(TestBed.inject(PageMemoryService), 'clear');
    http.post('/api/v1/trades', {}).subscribe({ error: () => undefined });
    backend.expectOne('/api/v1/trades').flush({ error: { code: 'invalid', message: 'no' } }, { status: 400, statusText: 'Bad Request' });
    http.get('/api/v1/trades').subscribe();
    backend.expectOne('/api/v1/trades').flush({});
    expect(clear).not.toHaveBeenCalled();
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/api/interceptors.spec.ts`
Expected: FAIL — `'every successful write empties page memory…'` (0 calls).

- [ ] **Step 7: Clear on every successful write**

In `frontend/src/app/api/interceptors.ts` add `import { PageMemoryService } from '../routing/page-memory.service';` and replace `routeRefreshInterceptor` (with its doc comment) by:

```ts
/** Reload resolver-backed routes after successful mutations, never after
 *  reads. v249: every successful write also empties page memory, including
 *  the ones that skip the route refresh -- a remembered page must never
 *  outlive a write. */
export const routeRefreshInterceptor: HttpInterceptorFn = (req, next) => {
  const refresh = inject(RouteRefreshService);
  const memory = inject(PageMemoryService);
  return next(req).pipe(tap((event) => {
    if (!(event instanceof HttpResponse) || req.method === 'GET') return;
    memory.clear();
    // A Refresh click queues a fetch; it must never re-navigate and refetch the page.
    if (req.context.get(SKIP_ROUTE_REFRESH) || req.url.endsWith('/market/refresh')) return;
    refresh.requestMutationRefresh();
  }));
};
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/api/interceptors.spec.ts`
Expected: PASS (the three existing route-refresh tests unchanged and green).

- [ ] **Step 8: Write the failing session tests**

In `frontend/src/app/stores/session.store.spec.ts` add `import { PageMemoryService } from '../routing/page-memory.service';` and insert after `'logs out locally even when the server call fails'`:

```ts
  it('empties page memory on logout (v249)', async () => {
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: { ...window.location, reload: vi.fn() },
    });
    await boot(true, 'admin');
    const clear = vi.spyOn(TestBed.inject(PageMemoryService), 'clear');
    const done = store.logout();
    backend.expectOne('/api/v1/session').flush({ authenticated: false, username: null, role: null });
    await done;
    expect(clear).toHaveBeenCalledOnce();
  });

  it('empties page memory when the session expires (v249)', async () => {
    await boot(true, 'admin');
    const clear = vi.spyOn(TestBed.inject(PageMemoryService), 'clear');
    store.expire();
    expect(clear).toHaveBeenCalledOnce();
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/session.store.spec.ts`
Expected: FAIL — both new tests (0 calls).

- [ ] **Step 9: Clear on logout and expire**

In `frontend/src/app/stores/session.store.ts` add `import { PageMemoryService } from '../routing/page-memory.service';`, change the methods' parameters to

```ts
  withMethods((store, api = inject(ApiClient), memory = inject(PageMemoryService)) => ({
```

in `logout()` insert `memory.clear();` on the line after `patchState(store, { status: 'anonymous', username: null, role: null });` (before `window.location.reload();`), and make `memory.clear();` the first statement of `expire()`, with a one-line comment above it: `// v249: nothing remembered from this session may be shown to the next.`

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/session.store.spec.ts`
Expected: PASS.

- [ ] **Step 10: Lint**

Run: `npm --prefix frontend run lint`
Expected: no errors.

- [ ] **Step 11: Commit**

```bash
git add frontend/src/app/routing/route-resolver.ts frontend/src/app/routing/route-resolver.spec.ts
git commit -m "feat(ui): v249 startRoute opens every resolver page through PageLoader"
git add frontend/src/app/routing/route-refresh.service.ts frontend/src/app/routing/route-refresh.service.spec.ts
git commit -m "feat(ui): v249 mark page memory stale on every raised event, before throttle and debounce; clear on mutation refresh"
git add frontend/src/app/api/interceptors.ts frontend/src/app/api/interceptors.spec.ts frontend/src/app/stores/session.store.ts frontend/src/app/stores/session.store.spec.ts
git commit -m "feat(ui): v249 empty page memory on every successful write, logout and session expiry"
```

### Task V249-9: Dashboard joins page memory: first load through `PageLoader.open('/dashboard', DASHBOARD_STALE_ON)`

**Model:** sonnet — a small store change (one method, two constants, one call site) with a new describe in the existing spec.

**Files:**
- Modify: `frontend/src/app/stores/dashboard.store.ts` (imports; two exported constants above `interface DashboardSlice`; `withMethods` parameters `:335`; a `firstLoad` method beside `load`; its entry in the returned object; the onInit effect's first-run branch `:~512`)
- Modify: `frontend/src/app/stores/dashboard.store.spec.ts` (imports; new top-level describe appended at the end of the file)

**Interfaces:**
- Consumes (V249-7): `PageLoader.open(page, load)`; (V249-5/5b/6): `StalePredicate`, `PageMemoryService` (`served`, `markStale`, `hit`, `entryBody`), `PAGE_MEMORY_TTL_MS`, `pageMemoryInterceptor`. (V249-3, same file): `resolveScoped(): Observable<void>` with no argument (= `requestScoped(true)`), `load(): void` = `refetch(resolveScoped())`. Existing: `EVENT_NAMES`.
- Produces (index ledger, final): `export const DASHBOARD_PAGE_KEY = '/dashboard'`; `export const DASHBOARD_STALE_ON: StalePredicate` (accepts `account`, `trades`, `market`). V249-14 registers `DASHBOARD_STALE_ON` as a poll interest in this same file.

Why (brief § 6 trap; index Architecture "DashboardStore first load ─ (key '/dashboard', DASHBOARD_STALE_ON; the route keeps onEvents())"): the Dashboard has no resolver (v201, `dashboard.routes.ts`, pinned by `app.routes.spec.ts`) and its route's `refreshOn` is `onEvents()`, which accepts nothing — so `startRoute`/`staleOnRoute` cannot cover it. Its store's onInit effect is the initial load; that first run now opens the page through `PageLoader` under the key `/dashboard` with the store's own invalidating events (`account`, `trades`, `market` — the three counters the effect already refetches on). Every visit opens on 1D (selection is never persisted), so the remembered body is always the `mode=today` one. Event refreshes (`load()`) stay outside page memory: any of those events has already marked the entry stale, so recording them would buy nothing. Accepted trade-off (index Handoff): during market hours `market` events keep the entry stale, so a Dashboard revisit is usually a miss.

The effect's call is wrapped in `untracked`: on a hit the replay lands the body synchronously inside the effect run, and nothing it reads may become a dependency of the effect.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/stores/dashboard.store.spec.ts` extend the `@angular/core` import with `EnvironmentInjector` and `createEnvironmentInjector`, change the event-stream import to `import { EVENT_NAMES, EventStream } from '../api/event-stream';`, change the store import to

```ts
import { DASHBOARD_PAGE_KEY, DASHBOARD_STALE_ON, DashboardStore, RANGE_DEBOUNCE_MS } from './dashboard.store';
```

add

```ts
import { pageMemoryInterceptor } from '../routing/page-memory.interceptor';
import { PAGE_MEMORY_TTL_MS, PageMemoryService } from '../routing/page-memory.service';
```

and append at the end of the file:

```ts
describe('DashboardStore page memory (v249)', () => {
  let backend: HttpTestingController;
  let memory: PageMemoryService;
  let visit: EnvironmentInjector | null = null;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor, pageMemoryInterceptor])),
        provideHttpClientTesting(),
        { provide: EventStream, useValue: new FakeEventStream() },
        fakeLive().provider,
      ],
    });
    backend = TestBed.inject(HttpTestingController);
    memory = TestBed.inject(PageMemoryService);
  });
  afterEach(() => {
    visit?.destroy();
    visit = null;
    vi.useRealTimers();
  });

  const tick = () => TestBed.inject(ApplicationRef).tick();
  /** Open the Dashboard as its route does: a fresh route-scoped store whose
   *  first effect run is the load. The previous visit's store is destroyed. */
  const open = (): InstanceType<typeof DashboardStore> => {
    visit?.destroy();
    visit = createEnvironmentInjector([DashboardStore], TestBed.inject(EnvironmentInjector));
    const store = visit.get(DashboardStore);
    tick();
    return store;
  };
  const scoped = () => backend.expectOne((req) => req.url === '/api/v1/dashboard');

  it('accepts exactly account, trades and market as invalidating', () => {
    expect(DASHBOARD_PAGE_KEY).toBe('/dashboard');
    expect(EVENT_NAMES.filter(DASHBOARD_STALE_ON)).toEqual(['trades', 'account', 'market']);
  });

  it('a revisit inside 60 s shows the remembered dashboard at once, then refreshes it', () => {
    open();
    scoped().flush(RESPONSE);
    const again = open();
    expect(again.balance()).toBe(10_000);
    expect(memory.served()).toMatchObject({ key: DASHBOARD_PAGE_KEY, status: 'updating' });
    scoped().flush({ ...RESPONSE, account_balance: 12_000 });
    expect(again.balance()).toBe(12_000);
    expect(memory.served()).toBeNull();
  });

  it.each(['account', 'trades', 'market'] as const)('a %s event while away makes the revisit a fresh load', (event) => {
    open();
    scoped().flush(RESPONSE);
    memory.markStale(event);
    const again = open();
    expect(again.data()).toBeNull();
    expect(memory.served()).toBeNull();
    scoped().flush(RESPONSE);
    expect(again.balance()).toBe(10_000);
  });

  it('an unrelated event leaves the remembered dashboard usable', () => {
    open();
    scoped().flush(RESPONSE);
    memory.markStale('analytics');
    expect(open().data()).not.toBeNull();
    scoped().flush(RESPONSE);
  });

  it('after 60 s the revisit loads fresh', () => {
    vi.useFakeTimers();
    open();
    scoped().flush(RESPONSE);
    vi.advanceTimersByTime(PAGE_MEMORY_TTL_MS);
    expect(open().data()).toBeNull();
    scoped().flush(RESPONSE);
  });

  it('event refreshes stay outside page memory: the remembered body is the first load', () => {
    const store = open();
    scoped().flush(RESPONSE);
    store.load();
    scoped().flush({ ...RESPONSE, account_balance: 12_000 });
    const entry = memory.hit(DASHBOARD_PAGE_KEY)!;
    expect(memory.entryBody(entry, '/api/v1/dashboard?mode=today')).toMatchObject({ account_balance: 10_000 });
  });
});
```

- [ ] **Step 2: Run them to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/dashboard.store.spec.ts`
Expected: FAIL — `DASHBOARD_PAGE_KEY` / `DASHBOARD_STALE_ON` are not exported; the revisit test sees `balance()` null before the flush.

- [ ] **Step 3: Open the first load through `PageLoader`**

In `frontend/src/app/stores/dashboard.store.ts`:

Change the `@angular/core` import to `import { DestroyRef, computed, effect, inject, untracked } from '@angular/core';` and add:

```ts
import { PageLoader } from '../routing/page-loader.service';
import { StalePredicate } from '../routing/page-memory.service';
```

Above `interface DashboardSlice` add:

```ts
/** v249: the Dashboard's page-memory key. The route has no resolver (v201),
 *  so the store opens the page itself, under the URL it lives at. */
export const DASHBOARD_PAGE_KEY = '/dashboard';

/** The events that invalidate a remembered Dashboard: the three counters the
 *  onInit effect refetches on. */
export const DASHBOARD_STALE_ON: StalePredicate = (event) =>
  event === 'account' || event === 'trades' || event === 'market';
```

Change the methods' parameters (`:335`) to:

```ts
  withMethods((store, api = inject(ApiClient), pages = inject(PageLoader), destroyRef = inject(DestroyRef)) => {
```

Directly below `const load = (): void => refetch(resolveScoped());` (V249-3's line) add:

```ts
    /** v249: the first load opens the page through page memory -- a revisit
     *  inside 60 s shows the remembered body at once (with the "as of" mark)
     *  and refreshes it in the background. Event refreshes stay on `load`. */
    const firstLoad = (): void => {
      pages.open({ key: DASHBOARD_PAGE_KEY, staleOn: DASHBOARD_STALE_ON }, resolveScoped)
        .pipe(takeUntilDestroyed(destroyRef))
        .subscribe({ error: () => undefined });
    };
```

In the returned object add `firstLoad,` on the line after `load,`.

In `withHooks` → `onInit`, in the effect's first-run branch replace `store['load']();` with:

```ts
          // v249: through page memory; untracked, because on a hit the replay
          // lands the body synchronously inside this effect run.
          untracked(() => store['firstLoad']());
```

and extend the comment block above the effect with one line: `// v249: that first run is \`firstLoad()\`, which may answer from page memory.`

- [ ] **Step 4: Run the tests and lint**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/dashboard.store.spec.ts`
Expected: PASS (existing tests unchanged: their chain has no page memory interceptor, so every first load is a recorded miss, one GET as before).

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/dashboard/dashboard.spec.ts`
Expected: PASS.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/app.routes.spec.ts`
Expected: PASS (the Dashboard route still has no resolver and `onEvents()`).

Run: `npm --prefix frontend run lint`
Expected: no errors.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/stores/dashboard.store.ts frontend/src/app/stores/dashboard.store.spec.ts
git commit -m "feat(ui): v249 dashboard first load through page memory (key /dashboard, stale on account/trades/market)"
```
