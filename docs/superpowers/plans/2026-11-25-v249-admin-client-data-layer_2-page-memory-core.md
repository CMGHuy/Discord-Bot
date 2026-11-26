# v249 — Admin client data layer, part 2: page memory core (V249-5, V249-5b, V249-6)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Pull one task at a time (`grep -n "^### Task V249-7" -A 400 <this file>`); never read the part whole.

**Spec:** [2026-11-25-v249-admin-client-data-layer-design.md](../specs/2026-11-25-v249-admin-client-data-layer-design.md)
**Index:** [2026-11-25-v249-admin-client-data-layer_0-index.md](2026-11-25-v249-admin-client-data-layer_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation and the task ledger live there and bind every task here.

Scope (spec § 1, § 7 "Cache wiring and lifecycle"): the root cache of API bodies and the HTTP interceptor that records and replays them. `PageLoader`, `startRoute`, stale-marking, clears and the Dashboard are part 2b (`2026-11-25-v249-admin-client-data-layer_2b-page-loader-and-wiring.md`); the "as of" mark, Analytics and the degraded poller are part 3; the degraded wiring and the goldens are part 4. (V249-5 passed 20 KB and was split into V249-5/V249-5b; the part passed 1500 lines and was split into 2 and 2b.)

Shared facts for every task in this part (verified at HEAD a4fdcac1):

- `F` = `frontend/src/app`. Angular 21.2 zoneless, RxJS 7.8, Vitest 4. `Router` is `providedIn: 'root'`, so a service may `inject(Router)` in a spec without `provideRouter`.
- HttpClient runs the interceptor chain **at subscribe time, synchronously**; that is what lets a synchronous "scope" mark the requests a load issues (`FreshRequestService.markFresh`, `F/api/fresh-request.service.ts`, already relies on it).
- `F/routing/route-resolver.ts` `startRoute(load)` captures `EnvironmentInjector`, cancels the route config's previous load (`inFlight` WeakMap), runs `preferences.resolve()` then `load(route)` and returns `of(true)`.
- `F/routing/route-loading.service.ts:15-17` `BACKGROUND_REFRESH_INFO` and a module-private `isBackgroundRefresh`; `RouteRefreshService` (`F/routing/route-refresh.service.ts`) re-navigates with that info for event refreshes.
- `F/api/interceptors.ts` holds `authInterceptor`, `errorInterceptor`, `loadingInterceptor`, `routeRefreshInterceptor` (`:89`), `freshInterceptor` (`:102`, adds `FRESH_HEADER` = `X-Swingbot-Fresh: 1`). The chain in `F/app.config.ts` is `[loadingInterceptor, forbiddenInterceptor, errorInterceptor, authInterceptor, routeRefreshInterceptor, freshInterceptor]`; the last entry is innermost (nearest the backend, first to see a raw `HttpErrorResponse`).
- Inside `effect()` every signal read is tracked: the new service reads its own signals through `untracked` so a store effect that opens a page never re-runs on the mark.

# Phase 2 — Page memory core

### Task V249-5: `PageMemoryService`: entries, 60 s rule, LRU cap, stale marking, generation + per-key sequence, scopes

**Model:** sonnet — one new self-contained service with a pure unit spec; no existing code touched.

**Files:**
- Create: `frontend/src/app/routing/page-memory.service.ts`
- Create: `frontend/src/app/routing/page-memory.service.spec.ts`

**Interfaces:**
- Consumes: `EventName` (`F/api/event-stream.ts:10`).
- Produces (index ledger, final): `PAGE_MEMORY_TTL_MS = 60_000`; `PAGE_MEMORY_CAP = 12`; `type StalePredicate = (event: EventName) => boolean`; `interface PageEntry { readonly key; readonly staleOn; readonly fetchedAt: number; readonly bodies: Map<string, unknown>; readonly statuses: Map<string, number>; stale: boolean }`; `class PageRecording { key; staleOn; generation; seq; settled: Observable<boolean>; track(); untrack(ok); seal() }`; `type MemoryScope`; `PageMemoryService` (root) with `enabled`, `generation()`, `currentScope()`, `within()`, `hit()`, `entryBody()`, `entryStatus(entry, url): number`, `beginRecording()`, `recordBody(recording, url, body, now?, status = 200)`, `markStale()`, `clear()`, `setEnabled()`, plus the module helpers `pathOf(url)` and `touch(map, key, value)` that V249-5b reuses. V249-5b adds shared reads and the served mark to this same file.

Design rules this task pins (Global Constraints "Bodies only", "Numbers", "Clears", "Stale-marking"):

- **Bodies, cloned.** `recordBody` stores `structuredClone(body)`; `entryBody` returns a fresh clone. A store that patches what it received (the live-values overlay) never reaches the remembered copy.
- **Answer status (partner, 2026-11-26).** A 404 is a measured answer (Calendar day without trades, `notFoundAsNull`), so it is remembered like a body: `recordBody(…, status)` keeps a non-200 status in `statuses` (V249-6 passes only 404); `entryStatus` answers 200 for any URL not there, and a later 200 for the URL drops it. V249-6 replays a 404 as a 404.
- **Generation.** `clear()` bumps it; a `PageRecording` carries the generation it began under and writes nothing once it differs.
- **Per-key sequence.** Every recording gets a rising `seq`; a key's floor is the newest `seq` that wrote (an older overlapping recording loses) or, after `markStale`, a fresh `seq` (every recording of that key already in flight loses).
- **Stale marking** covers entries *and* recordings still in flight (a first visit whose body has not landed yet).
- **Cap.** At most `PAGE_MEMORY_CAP` entries, least recently used out (a `Map` re-inserted on every read is the LRU order).
- **Settled.** A recording emits `settled` once: after `seal()` with nothing in flight; `false` if any `untrack(false)`. A pass that issued no request settles at `seal()` — that keeps the mark (V249-7) from sticking at "updating".

- [ ] **Step 1: Write the failing spec**

Create `frontend/src/app/routing/page-memory.service.spec.ts`:

```ts
import { TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';
import { Observable, Subject, defer, of } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import {
  MemoryScope, PAGE_MEMORY_CAP, PAGE_MEMORY_TTL_MS, PageMemoryService, PageRecording, StalePredicate,
} from './page-memory.service';

const T0 = 1_000_000;
const TRADES = '/api/v1/trades';
const onTrades: StalePredicate = (event) => event === 'trades';

describe('PageMemoryService (v249)', () => {
  let memory: PageMemoryService;
  let routerEvents: Subject<unknown>;

  beforeEach(() => {
    // V249-5b subscribes to Router.events; the fake keeps this spec router-free.
    routerEvents = new Subject();
    TestBed.configureTestingModule({ providers: [{ provide: Router, useValue: { events: routerEvents } }] });
    memory = TestBed.inject(PageMemoryService);
  });
  afterEach(() => TestBed.resetTestingModule());

  /** One finished recording of `key`, every body landed at `at`. */
  const remember = (key: string, bodies: Record<string, unknown>, at = T0): PageRecording => {
    const recording = memory.beginRecording(key, onTrades);
    for (const [url, body] of Object.entries(bodies)) memory.recordBody(recording, url, body, at);
    recording.seal();
    return recording;
  };
  const bodyOf = (key: string, url: string): unknown => {
    const entry = memory.hit(key, T0);
    return entry ? memory.entryBody(entry, url) : undefined;
  };

  describe('the 60 s rule', () => {
    it('hits a fresh entry and answers a clone of each body', () => {
      remember('/trades', { [TRADES]: { rows: [1] } });
      const entry = memory.hit('/trades', T0 + PAGE_MEMORY_TTL_MS - 1)!;
      (memory.entryBody(entry, TRADES) as { rows: number[] }).rows.push(2);
      expect(memory.entryBody(entry, TRADES)).toEqual({ rows: [1] });
      expect(memory.entryBody(entry, '/api/v1/other')).toBeUndefined();
    });

    it('keeps the body as received, never the caller patching it afterwards', () => {
      const body = { price: 10 };
      memory.recordBody(memory.beginRecording('/risk', onTrades), '/api/v1/risk', body, T0);
      body.price = 11;
      expect(bodyOf('/risk', '/api/v1/risk')).toEqual({ price: 10 });
    });

    it('remembers a 404 answer with its status; a later 200 for the URL drops the status', () => {
      const DAY = '/api/v1/calendar/pnl/day?date=2026-09-27';
      const recording = memory.beginRecording('/calendar/2026-09-27', onTrades);
      memory.recordBody(recording, DAY, { error: { code: 'not_found' } }, T0, 404);
      memory.recordBody(recording, TRADES, { rows: [] }, T0);
      const entry = memory.hit('/calendar/2026-09-27', T0)!;
      expect(memory.entryStatus(entry, DAY)).toBe(404);
      expect(memory.entryBody(entry, DAY)).toEqual({ error: { code: 'not_found' } });
      expect(memory.entryStatus(entry, TRADES)).toBe(200);
      expect(memory.entryStatus(entry, '/api/v1/other')).toBe(200);
      memory.recordBody(recording, DAY, { day: 1 }, T0);
      expect(memory.entryStatus(entry, DAY)).toBe(200);
    });

    it('misses at exactly 60 s and drops the entry', () => {
      remember('/trades', { [TRADES]: {} });
      expect(memory.hit('/trades', T0 + PAGE_MEMORY_TTL_MS)).toBeNull();
      expect(memory.hit('/trades', T0)).toBeNull();
    });

    it('a stale entry is a miss whatever its age', () => {
      remember('/trades', { [TRADES]: {} });
      memory.markStale('analytics');
      expect(memory.hit('/trades', T0)).not.toBeNull();
      memory.markStale('trades');
      expect(memory.hit('/trades', T0)).toBeNull();
    });

    it('keeps at most PAGE_MEMORY_CAP entries, least recently used out', () => {
      for (let i = 0; i < PAGE_MEMORY_CAP; i++) remember(`/p${i}`, { [`/api/v1/p${i}`]: i });
      memory.hit('/p0', T0);
      remember('/extra', { '/api/v1/extra': 1 });
      expect(memory.hit('/p1', T0)).toBeNull();
      expect(memory.hit('/p0', T0)).not.toBeNull();
      expect(memory.hit('/extra', T0)).not.toBeNull();
    });
  });

  describe('late writes', () => {
    it('a clear during an in-flight recording keeps the cache empty', () => {
      const recording = memory.beginRecording('/trades', onTrades);
      const before = memory.generation();
      memory.clear();
      expect(memory.generation()).toBe(before + 1);
      memory.recordBody(recording, TRADES, {}, T0);
      expect(memory.hit('/trades', T0)).toBeNull();
    });

    it('a stale mark stops a recording already in flight; a newer one may write', () => {
      const old = memory.beginRecording('/trades', onTrades);
      memory.markStale('trades');
      memory.recordBody(old, TRADES, { v: 1 }, T0);
      expect(memory.hit('/trades', T0)).toBeNull();
      memory.recordBody(memory.beginRecording('/trades', onTrades), TRADES, { v: 2 }, T0);
      expect(bodyOf('/trades', TRADES)).toEqual({ v: 2 });
    });

    it('overlapping recordings of one key keep the newest', () => {
      const older = memory.beginRecording('/trades', onTrades);
      const newer = memory.beginRecording('/trades', onTrades);
      memory.recordBody(newer, TRADES, { v: 2 }, T0);
      memory.recordBody(older, TRADES, { v: 1 }, T0);
      expect(bodyOf('/trades', TRADES)).toEqual({ v: 2 });
    });
  });

  describe('PageRecording.settled', () => {
    const watch = (recording: PageRecording): boolean[] => {
      const seen: boolean[] = [];
      recording.settled.subscribe((ok) => seen.push(ok));
      return seen;
    };

    it('settles true once sealed with nothing in flight', () => {
      const recording = memory.beginRecording('/x', onTrades);
      const seen = watch(recording);
      recording.track();
      recording.seal();
      expect(seen).toEqual([]);
      recording.untrack(true);
      expect(seen).toEqual([true]);
    });

    it('settles false when any request failed, and only once', () => {
      const recording = memory.beginRecording('/x', onTrades);
      const seen = watch(recording);
      recording.track(); recording.track(); recording.seal();
      recording.untrack(false); recording.untrack(true);
      recording.track(); recording.untrack(true);
      expect(seen).toEqual([false]);
    });

    it('a pass that needed no network settles at seal', () => {
      const recording = memory.beginRecording('/x', onTrades);
      const seen = watch(recording);
      recording.seal();
      expect(seen).toEqual([true]);
    });
  });

  describe('scopes', () => {
    it('within sets the scope for the subscribe and every notification, then restores it', () => {
      const scope: MemoryScope = { kind: 'record', recording: memory.beginRecording('/x', onTrades) };
      const source = new Subject<number>();
      const seen: unknown[] = [];
      memory.within(scope, new Observable<number>((subscriber) => {
        seen.push(memory.currentScope());
        return source.subscribe(subscriber);
      })).subscribe(() => seen.push(memory.currentScope()));
      expect(memory.currentScope()).toBeNull();
      source.next(1);
      expect(seen).toEqual([scope, scope]);
      expect(memory.currentScope()).toBeNull();
    });

    it('a nested scope restores the outer one', () => {
      remember('/x', { '/api/v1/x': 1 });
      const outer: MemoryScope = { kind: 'record', recording: memory.beginRecording('/y', onTrades) };
      const inner: MemoryScope = { kind: 'replay', entry: memory.hit('/x', T0)! };
      const seen: unknown[] = [];
      memory.within(outer, defer(() => {
        memory.within(inner, of(1)).subscribe(() => seen.push(memory.currentScope()));
        seen.push(memory.currentScope());
        return of(undefined);
      })).subscribe();
      expect(seen).toEqual([inner, outer]);
    });
  });

  it('turning memory off empties it; nothing is served or written until it is back on', () => {
    remember('/trades', { [TRADES]: {} });
    memory.setEnabled(false);
    expect(memory.enabled()).toBe(false);
    expect(memory.hit('/trades', T0)).toBeNull();
    remember('/trades', { [TRADES]: {} });
    expect(memory.hit('/trades', T0)).toBeNull();
    memory.setEnabled(true);
    remember('/trades', { [TRADES]: {} });
    expect(memory.hit('/trades', T0)).not.toBeNull();
  });
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/routing/page-memory.service.spec.ts`
Expected: FAIL — `Cannot find module './page-memory.service'`.

- [ ] **Step 3: Write the service**

Create `frontend/src/app/routing/page-memory.service.ts`:

```ts
import { Injectable, Signal, signal, untracked } from '@angular/core';
import { Observable, ReplaySubject } from 'rxjs';

import { EventName } from '../api/event-stream';

/** v249: a remembered page this old (or older) is a miss, dropped on read. */
export const PAGE_MEMORY_TTL_MS = 60_000;
/** v249: page entries kept (and, separately, shared reads); least recently used out. */
export const PAGE_MEMORY_CAP = 12;

/** Does this raised event invalidate what a page (or shared read) remembers? */
export type StalePredicate = (event: EventName) => boolean;

/** One page's remembered API bodies, by request URL (`urlWithParams`). */
export interface PageEntry {
  readonly key: string;
  readonly staleOn: StalePredicate;
  readonly fetchedAt: number;
  readonly bodies: Map<string, unknown>;
  /** Non-200 answers kept as answers (a 404, V249-6), by URL; absent = 200. */
  readonly statuses: Map<string, number>;
  stale: boolean;
}

/** One load of one page, in flight. The interceptor tracks each GET it
 *  issues; `settled` emits once, after `seal()` and the last untrack:
 *  `true` when every request succeeded (or none was needed). */
export class PageRecording {
  /** The bodies this pass landed; becomes its entry's map. */
  readonly bodies = new Map<string, unknown>();
  /** Their non-200 statuses; becomes its entry's map. */
  readonly statuses = new Map<string, number>();
  private inFlight = 0;
  private sealed = false;
  private failed = false;
  private done = false;
  private readonly result = new ReplaySubject<boolean>(1);
  readonly settled: Observable<boolean> = this.result.asObservable();

  constructor(
    readonly key: string,
    readonly staleOn: StalePredicate,
    readonly generation: number,
    readonly seq: number,
    private readonly onSettled: (recording: PageRecording) => void,
  ) {}

  track(): void { this.inFlight += 1; }

  untrack(ok: boolean): void {
    this.inFlight = Math.max(0, this.inFlight - 1);
    if (!ok) this.failed = true;
    this.check();
  }

  seal(): void {
    this.sealed = true;
    this.check();
  }

  private check(): void {
    if (this.done || !this.sealed || this.inFlight > 0) return;
    this.done = true;
    this.onSettled(this);
    this.result.next(!this.failed);
    this.result.complete();
  }
}

export type MemoryScope =
  | { readonly kind: 'record'; readonly recording: PageRecording }
  | { readonly kind: 'replay'; readonly entry: PageEntry };

export const pathOf = (url: string): string => url.split('?')[0];

/** Re-insert as most recent, then drop the least recent past the cap. */
export function touch<V>(map: Map<string, V>, key: string, value: V): void {
  map.delete(key);
  map.set(key, value);
  while (map.size > PAGE_MEMORY_CAP) {
    const oldest = map.keys().next().value;
    if (oldest === undefined) return;
    map.delete(oldest);
  }
}

/**
 * v249: page memory -- API bodies of recent page loads, never store state.
 * A page revisited inside PAGE_MEMORY_TTL_MS replays its bodies through the
 * same stores (`PageLoader`), so the live-values overlay patches it exactly
 * like a fresh load. Nothing is persisted: a browser reload starts empty.
 * Internal signal reads go through `untracked`: a store effect that opens a
 * page must never start depending on this service.
 */
@Injectable({ providedIn: 'root' })
export class PageMemoryService {
  private readonly entries = new Map<string, PageEntry>();
  /** Lowest recording seq still allowed to write, per page key. */
  private readonly keyFloors = new Map<string, number>();
  private readonly open = new Set<PageRecording>();
  private gen = 0;
  private seqs = 0;
  private scope: MemoryScope | null = null;
  private readonly on = signal(true);
  readonly enabled: Signal<boolean> = this.on.asReadonly();

  generation(): number { return this.gen; }

  currentScope(): MemoryScope | null { return this.scope; }

  /** Run `source`'s subscribe and every notification it delivers inside
   *  `scope`: requests issued then (also from a response handler) see it. */
  within<T>(scope: MemoryScope, source: Observable<T>): Observable<T> {
    return new Observable<T>((subscriber) => {
      const inScope = <R>(fn: () => R): R => {
        const previous = this.scope;
        this.scope = scope;
        try {
          return fn();
        } finally {
          this.scope = previous;
        }
      };
      const inner = inScope(() => source.subscribe({
        next: (value) => inScope(() => subscriber.next(value)),
        error: (error: unknown) => inScope(() => subscriber.error(error)),
        complete: () => inScope(() => subscriber.complete()),
      }));
      return () => inner.unsubscribe();
    });
  }

  hit(key: string, now = Date.now()): PageEntry | null {
    const entry = this.isOn() ? this.entries.get(key) : undefined;
    if (!entry) return null;
    if (entry.stale || now - entry.fetchedAt >= PAGE_MEMORY_TTL_MS) {
      this.entries.delete(key);
      return null;
    }
    touch(this.entries, key, entry);
    return entry;
  }

  entryBody(entry: PageEntry, url: string): unknown | undefined {
    return entry.bodies.has(url) ? structuredClone(entry.bodies.get(url)) : undefined;
  }

  /** The status a remembered answer came with: 404 for a measured not-found, else 200. */
  entryStatus(entry: PageEntry, url: string): number {
    return entry.statuses.get(url) ?? 200;
  }

  beginRecording(key: string, staleOn: StalePredicate): PageRecording {
    this.seqs += 1;
    const recording = new PageRecording(key, staleOn, this.gen, this.seqs, (done) => this.open.delete(done));
    this.open.add(recording);
    return recording;
  }

  /** `status`: 200 for a 2xx body; V249-6 passes 404 for a measured not-found. */
  recordBody(recording: PageRecording, url: string, body: unknown, now = Date.now(), status = 200): void {
    if (!this.mayWrite(recording)) return;
    this.keyFloors.set(recording.key, recording.seq);
    recording.bodies.set(url, structuredClone(body));
    if (status === 200) recording.statuses.delete(url);
    else recording.statuses.set(url, status);
    if (this.entries.get(recording.key)?.bodies === recording.bodies) return;
    touch(this.entries, recording.key, {
      key: recording.key, staleOn: recording.staleOn, fetchedAt: now,
      bodies: recording.bodies, statuses: recording.statuses, stale: false,
    });
  }

  /** Every raised event, before any throttle (V249-8 calls this). */
  markStale(event: EventName): void {
    for (const entry of this.entries.values()) {
      if (!entry.staleOn(event)) continue;
      entry.stale = true;
      this.bumpKey(entry.key);
    }
    for (const recording of this.open) {
      if (recording.staleOn(event)) this.bumpKey(recording.key);
    }
  }

  clear(): void {
    this.gen += 1;
    this.entries.clear();
    this.keyFloors.clear();
  }

  /** Off (degraded stream, V249-14) empties memory and serves nothing. */
  setEnabled(on: boolean): void {
    if (!on) this.clear();
    this.on.set(on);
  }

  private isOn(): boolean {
    return untracked(this.on);
  }

  private mayWrite(recording: PageRecording): boolean {
    return this.isOn() && recording.generation === this.gen
      && recording.seq >= (this.keyFloors.get(recording.key) ?? 0);
  }

  private bumpKey(key: string): void {
    this.seqs += 1;
    this.keyFloors.set(key, this.seqs);
  }
}
```

- [ ] **Step 4: Run the spec to verify it passes**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/routing/page-memory.service.spec.ts`
Expected: PASS (all tests).

Run: `npm --prefix frontend run lint`
Expected: no errors.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/routing/page-memory.service.ts frontend/src/app/routing/page-memory.service.spec.ts
git commit -m "feat(ui): v249 page memory service -- API bodies, 60 s rule, LRU cap, generation and per-key sequence, scopes"
```

### Task V249-5b: `PageMemoryService`: shared reads (performance by URL) and the served-mark state

**Model:** sonnet — additive methods on the service V249-5 created, with their unit tests.

**Files:**
- Modify: `frontend/src/app/routing/page-memory.service.ts` (created by V249-5)
- Modify: `frontend/src/app/routing/page-memory.service.spec.ts` (created by V249-5)

**Interfaces:**
- Consumes (V249-5): `PageMemoryService`, `StalePredicate`, `PAGE_MEMORY_TTL_MS`, `pathOf`, `touch`, the private `isOn()`.
- Produces (index ledger, final): `interface SharedRead { readonly path: string; readonly staleOn: StalePredicate }`; `SHARED_READS: readonly SharedRead[]` = `[{ path: '/api/v1/analytics/performance', staleOn: (e) => e === 'analytics' }]`; `type ServedStatus = 'updating' | 'failed'`; `interface ServedMark { readonly key: string; readonly fetchedAt: number; readonly status: ServedStatus }`; on `PageMemoryService`: `served: Signal<ServedMark | null>`, `sharedReadFor(url): SharedRead | null`, `sharedTicket(url): number`, `sharedHit(url, now?): unknown | undefined` (clone), `recordShared(url, body, ticket, now?): void`, `showServed(key, fetchedAt)`, `settleServed(key, ok)`, `markServedUpdating(key)`, `clearServed()`; `markStale` also drops shared reads; `clear()` also empties shared reads, kills tickets in flight and sets `served` to null; a `NavigationStart` to a URL other than `served().key` clears the mark. Consumed by V249-6 (shared reads), V249-7 (served mark) and V249-10 (`AsOfMark` reads `served`).

Rules (spec § 7: "`/analytics/performance` shares this same cache and stale path; its key is the request URL including the scope query parameters. There is no second cache."):

- A shared read is keyed by `urlWithParams`, capped at `PAGE_MEMORY_CAP` separately from page entries, 60 s like a page.
- **Tickets.** `sharedTicket(url)` is taken when the GET is issued (`0` for a URL that is no shared read, never writable). `recordShared` writes only above three floors: `ticketFloor` (every ticket issued before the last `clear()`), the URL's floor (the newest ticket that wrote: an older response landing after a newer one loses) and the path's floor (every ticket issued before a stale mark of that path).
- **Served mark.** `showServed` sets `updating`; `settleServed(key, ok)` clears on `ok`, turns `failed` otherwise, and ignores a key that is not the one shown; `markServedUpdating` (Retry) turns a shown mark back to `updating`.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/routing/page-memory.service.spec.ts` replace the two import lines

```ts
import { Router } from '@angular/router';
```
```ts
import {
  MemoryScope, PAGE_MEMORY_CAP, PAGE_MEMORY_TTL_MS, PageMemoryService, PageRecording, StalePredicate,
} from './page-memory.service';
```

with

```ts
import { NavigationStart, Router } from '@angular/router';
```
```ts
import {
  MemoryScope, PAGE_MEMORY_CAP, PAGE_MEMORY_TTL_MS, PageMemoryService, PageRecording,
  SHARED_READS, StalePredicate,
} from './page-memory.service';
```

add `const PERF = '/api/v1/analytics/performance?days=30';` under `const TRADES = …`, and insert these two describe blocks just before the outer describe's closing `});`:

```ts
  describe('shared reads', () => {
    it('lists performance alone, stale on analytics', () => {
      expect(SHARED_READS.map((read) => read.path)).toEqual(['/api/v1/analytics/performance']);
      expect(memory.sharedReadFor(PERF)?.staleOn('analytics')).toBe(true);
      expect(memory.sharedReadFor(PERF)?.staleOn('trades')).toBe(false);
      expect(memory.sharedReadFor(TRADES)).toBeNull();
      expect(memory.sharedTicket(TRADES)).toBe(0);
    });

    it('answers a clone under 60 s, keyed by the full URL, and misses at 60 s', () => {
      memory.recordShared(PERF, { n: 1 }, memory.sharedTicket(PERF), T0);
      (memory.sharedHit(PERF, T0 + 1) as { n: number }).n = 9;
      expect(memory.sharedHit(PERF, T0 + 1)).toEqual({ n: 1 });
      expect(memory.sharedHit('/api/v1/analytics/performance?days=90', T0)).toBeUndefined();
      expect(memory.sharedHit(PERF, T0 + PAGE_MEMORY_TTL_MS)).toBeUndefined();
    });

    it('an older response landing after a newer one never overwrites it', () => {
      const older = memory.sharedTicket(PERF);
      const newer = memory.sharedTicket(PERF);
      memory.recordShared(PERF, { n: 2 }, newer, T0);
      memory.recordShared(PERF, { n: 1 }, older, T0);
      expect(memory.sharedHit(PERF, T0)).toEqual({ n: 2 });
    });

    it('a clear or an analytics event drops shared reads and kills tickets in flight', () => {
      const beforeClear = memory.sharedTicket(PERF);
      memory.clear();
      memory.recordShared(PERF, { n: 1 }, beforeClear, T0);
      expect(memory.sharedHit(PERF, T0)).toBeUndefined();
      memory.recordShared(PERF, { n: 2 }, memory.sharedTicket(PERF), T0);
      memory.markStale('trades');
      expect(memory.sharedHit(PERF, T0)).toEqual({ n: 2 });
      const beforeStale = memory.sharedTicket(PERF);
      memory.markStale('analytics');
      expect(memory.sharedHit(PERF, T0)).toBeUndefined();
      memory.recordShared(PERF, { n: 3 }, beforeStale, T0);
      expect(memory.sharedHit(PERF, T0)).toBeUndefined();
    });

    it('memory off serves and writes no shared read', () => {
      memory.recordShared(PERF, { n: 1 }, memory.sharedTicket(PERF), T0);
      memory.setEnabled(false);
      expect(memory.sharedHit(PERF, T0)).toBeUndefined();
      memory.recordShared(PERF, { n: 2 }, memory.sharedTicket(PERF), T0);
      memory.setEnabled(true);
      expect(memory.sharedHit(PERF, T0)).toBeUndefined();
    });

    it('keeps at most PAGE_MEMORY_CAP shared reads, apart from page entries', () => {
      for (let i = 0; i <= PAGE_MEMORY_CAP; i++) {
        const url = `/api/v1/analytics/performance?days=${i}`;
        memory.recordShared(url, i, memory.sharedTicket(url), T0);
      }
      remember('/trades', { [TRADES]: {} });
      expect(memory.sharedHit('/api/v1/analytics/performance?days=0', T0)).toBeUndefined();
      expect(memory.sharedHit(`/api/v1/analytics/performance?days=${PAGE_MEMORY_CAP}`, T0)).toBe(PAGE_MEMORY_CAP);
      expect(memory.hit('/trades', T0)).not.toBeNull();
    });
  });

  describe('the served mark', () => {
    it('shows updating, reads failed on a failed settle, clears on a clean one', () => {
      memory.showServed('/trades', T0);
      expect(memory.served()).toEqual({ key: '/trades', fetchedAt: T0, status: 'updating' });
      memory.settleServed('/risk', false);
      expect(memory.served()?.status).toBe('updating');
      memory.settleServed('/trades', false);
      expect(memory.served()).toEqual({ key: '/trades', fetchedAt: T0, status: 'failed' });
      memory.markServedUpdating('/trades');
      expect(memory.served()?.status).toBe('updating');
      memory.settleServed('/trades', true);
      expect(memory.served()).toBeNull();
    });

    it('a clear removes the mark', () => {
      memory.showServed('/trades', T0);
      memory.clear();
      expect(memory.served()).toBeNull();
    });

    it('a navigation elsewhere removes the mark; a reload of the same URL keeps it', () => {
      memory.showServed('/trades?page=2', T0);
      routerEvents.next(new NavigationStart(1, '/trades?page=2'));
      expect(memory.served()).not.toBeNull();
      routerEvents.next(new NavigationStart(2, '/risk'));
      expect(memory.served()).toBeNull();
    });
  });
```

- [ ] **Step 2: Run them to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/routing/page-memory.service.spec.ts`
Expected: FAIL — `SHARED_READS` is not exported; `memory.sharedReadFor` / `memory.showServed` are not functions.

- [ ] **Step 3: Add shared reads and the served mark to the service**

In `frontend/src/app/routing/page-memory.service.ts`:

Replace the three import lines with:

```ts
import { Injectable, Signal, inject, signal, untracked } from '@angular/core';
import { NavigationStart, Router } from '@angular/router';
import { Observable, ReplaySubject, filter } from 'rxjs';
```

Below `export type StalePredicate = …;` add:

```ts
/** A read several pages make with the same URL, remembered once by URL. */
export interface SharedRead { readonly path: string; readonly staleOn: StalePredicate; }

/** v249 spec § 2/§ 7: Overview, Attribution, Execution and Edge all read
 *  performance for the same scope; one cache, keyed by the request URL. */
export const SHARED_READS: readonly SharedRead[] = [
  { path: '/api/v1/analytics/performance', staleOn: (event) => event === 'analytics' },
];
```

Below the `MemoryScope` type add:

```ts
export type ServedStatus = 'updating' | 'failed';
export interface ServedMark { readonly key: string; readonly fetchedAt: number; readonly status: ServedStatus; }

interface SharedEntry { readonly body: unknown; readonly fetchedAt: number; }
```

In the class, below `private readonly entries = …;` add:

```ts
  private readonly shared = new Map<string, SharedEntry>();
  /** Shared tickets at or below a floor are dead: per URL (newest wins), per path (stale). */
  private readonly urlFloors = new Map<string, number>();
  private readonly pathFloors = new Map<string, number>();
  private tickets = 0;
  private ticketFloor = 0;
  private readonly servedMark = signal<ServedMark | null>(null);
  readonly served: Signal<ServedMark | null> = this.servedMark.asReadonly();

  constructor() {
    inject(Router).events
      .pipe(filter((event): event is NavigationStart => event instanceof NavigationStart))
      .subscribe((event) => {
        const mark = untracked(this.servedMark);
        if (mark && mark.key !== event.url) this.clearServed();
      });
  }
```

Below `recordBody(…)` add:

```ts
  sharedReadFor(url: string): SharedRead | null {
    const path = pathOf(url);
    return SHARED_READS.find((read) => read.path === path) ?? null;
  }

  /** Taken when a shared read is issued; 0 (never writable) for any other URL. */
  sharedTicket(url: string): number {
    if (!this.sharedReadFor(url)) return 0;
    this.tickets += 1;
    return this.tickets;
  }

  sharedHit(url: string, now = Date.now()): unknown | undefined {
    const entry = this.isOn() ? this.shared.get(url) : undefined;
    if (!entry) return undefined;
    if (now - entry.fetchedAt >= PAGE_MEMORY_TTL_MS) {
      this.shared.delete(url);
      return undefined;
    }
    touch(this.shared, url, entry);
    return structuredClone(entry.body);
  }

  recordShared(url: string, body: unknown, ticket: number, now = Date.now()): void {
    if (!this.isOn() || ticket <= this.sharedFloor(url)) return;
    this.urlFloors.set(url, ticket);
    touch(this.shared, url, { body: structuredClone(body), fetchedAt: now });
  }
```

Append to the end of `markStale` (after the recordings loop):

```ts
    for (const read of SHARED_READS) {
      if (read.staleOn(event)) this.dropShared(read.path);
    }
```

Replace `clear()` with:

```ts
  clear(): void {
    this.gen += 1;
    this.entries.clear();
    this.keyFloors.clear();
    this.shared.clear();
    this.urlFloors.clear();
    this.pathFloors.clear();
    this.ticketFloor = this.tickets;
    this.servedMark.set(null);
  }
```

Below `setEnabled(…)` add:

```ts
  showServed(key: string, fetchedAt: number): void {
    this.servedMark.set({ key, fetchedAt, status: 'updating' });
  }

  settleServed(key: string, ok: boolean): void {
    const mark = untracked(this.servedMark);
    if (mark?.key !== key) return;
    this.servedMark.set(ok ? null : { ...mark, status: 'failed' });
  }

  markServedUpdating(key: string): void {
    const mark = untracked(this.servedMark);
    if (mark?.key === key) this.servedMark.set({ ...mark, status: 'updating' });
  }

  clearServed(): void {
    this.servedMark.set(null);
  }
```

and at the end of the class (after `bumpKey`):

```ts
  private sharedFloor(url: string): number {
    return Math.max(this.ticketFloor, this.urlFloors.get(url) ?? 0, this.pathFloors.get(pathOf(url)) ?? 0);
  }

  private dropShared(path: string): void {
    this.pathFloors.set(path, this.tickets);
    for (const url of [...this.shared.keys()]) {
      if (pathOf(url) === path) this.shared.delete(url);
    }
  }
```

- [ ] **Step 4: Run the spec to verify it passes**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/routing/page-memory.service.spec.ts`
Expected: PASS (V249-5's tests and the new ones).

Run: `npm --prefix frontend run lint`
Expected: no errors.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/routing/page-memory.service.ts frontend/src/app/routing/page-memory.service.spec.ts
git commit -m "feat(ui): v249 page memory shared reads by URL and served-mark state"
```

### Task V249-6: `pageMemoryInterceptor`: replay, record, shared reads, fresh bypass, 401 clear; registered last

**Model:** sonnet — one new functional interceptor with HttpTestingController tests and a one-line chain change.

**Files:**
- Create: `frontend/src/app/routing/page-memory.interceptor.ts`
- Create: `frontend/src/app/routing/page-memory.interceptor.spec.ts`
- Modify: `frontend/src/app/app.config.ts` (interceptor import block `:18-24`, the order comment above `provideHttpClient`, the `withInterceptors([...])` list)

**Interfaces:**
- Consumes (V249-5/5b): `PageMemoryService.currentScope()`, `within()`, `entryBody()`, `entryStatus()`, `recordBody()` (with its `status` argument), `sharedHit()`, `sharedTicket()`, `recordShared()`, `clear()`, `generation()`, `hit()`, `beginRecording()`; `MemoryScope`, `PageEntry`, `PageRecording`. `FRESH_HEADER` (`F/api/fresh-request.service.ts:8`).
- Produces (index ledger, final): `export const pageMemoryInterceptor: HttpInterceptorFn`; the chain becomes `[loadingInterceptor, forbiddenInterceptor, errorInterceptor, authInterceptor, routeRefreshInterceptor, freshInterceptor, pageMemoryInterceptor]`. V249-7's tests drive replay through it.

Behaviour (index Architecture, Global Constraints "Never served from memory", "Clears"):

| Request | Answer |
|---|---|
| GET, replay scope, entry holds `urlWithParams`, no `X-Swingbot-Fresh` | `HttpResponse(clone)` synchronously, no network; a remembered 404 (`entryStatus` 404) is thrown as `HttpErrorResponse` 404 with the remembered error body instead |
| GET to a `SHARED_READS` path, inside any page scope, fresh shared read, no fresh header | `HttpResponse(clone)`; in a record scope the body is also recorded into the page |
| GET in a record scope otherwise | network; tracked; a 2xx body recorded; a **404** recorded with status 404 (its error body) and **not** a failure; any other error (500, 503, 0, 401 …) is a failure and records nothing; untracked `ok = !failed` on finalize (a cancel is not a failure); the response is delivered back **inside the scope**, so a request a response handler issues is recorded too |
| GET to a `SHARED_READS` path, any context | ticket at issue; a 2xx body → `recordShared` |
| any response 401 (GET or not) | `memory.clear()` |
| non-GET | never served, never recorded (the clear on success is V249-8's, in `routeRefreshInterceptor`) |

It sits innermost: it reads the header `freshInterceptor` has just set, and sees a raw `HttpErrorResponse` before `errorInterceptor` rewrites it.

**404 is an answer (partner decision, 2026-11-26).** Some stores read a 404 as a measured answer (Calendar day without trades: `calendar-day.store.ts:70` `notFoundAsNull`, which tests `ApiError.status === 404`). So a 404 GET in a record scope is remembered like a body (body + status) and replayed as a raw `HttpErrorResponse` 404: `errorInterceptor` rewrites it into the same `ApiError` a fresh load gets, and the store's `notFoundAsNull` runs exactly as on a fresh load. The recording settles `true`, so `PageLoader` (V249-7, unchanged) settles the mark fresh, never "refresh failed". Every other non-2xx stays a failed refresh and is never recorded. Shared reads keep 2xx only.

- [ ] **Step 1: Write the failing spec**

Create `frontend/src/app/routing/page-memory.interceptor.spec.ts`:

```ts
import { HttpClient, HttpErrorResponse, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';
import { Subject, switchMap } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { FRESH_HEADER } from '../api/fresh-request.service';
import { pageMemoryInterceptor } from './page-memory.interceptor';
import { MemoryScope, PageEntry, PageMemoryService, PageRecording } from './page-memory.service';

const TRADES = '/api/v1/trades?page=2';
const OTHER = '/api/v1/trades/summary';
const PERF = '/api/v1/analytics/performance?days=30';

describe('pageMemoryInterceptor (v249)', () => {
  let http: HttpClient;
  let backend: HttpTestingController;
  let memory: PageMemoryService;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [
      provideZonelessChangeDetection(),
      provideHttpClient(withInterceptors([pageMemoryInterceptor])),
      provideHttpClientTesting(),
      { provide: Router, useValue: { events: new Subject() } },
    ] });
    http = TestBed.inject(HttpClient);
    backend = TestBed.inject(HttpTestingController);
    memory = TestBed.inject(PageMemoryService);
  });
  afterEach(() => backend.verify());

  const record = (key = '/trades'): { recording: PageRecording; scope: MemoryScope } => {
    const recording = memory.beginRecording(key, () => false);
    return { recording, scope: { kind: 'record', recording } };
  };
  const settledOf = (recording: PageRecording): boolean[] => {
    const seen: boolean[] = [];
    recording.settled.subscribe((ok) => seen.push(ok));
    return seen;
  };
  const getIn = (scope: MemoryScope, url: string, headers: Record<string, string> = {}): unknown[] => {
    const seen: unknown[] = [];
    memory.within(scope, http.get(url, { headers })).subscribe({ next: (body) => seen.push(body), error: () => undefined });
    return seen;
  };
  /** A page whose load issued one GET of `url`, answered with `body`. */
  const rememberPage = (key: string, url: string, body: unknown): PageEntry => {
    const { recording, scope } = record(key);
    getIn(scope, url);
    recording.seal();
    backend.expectOne(url).flush(body);
    return memory.hit(key)!;
  };

  it('records every GET body a record scope issues, and settles clean', () => {
    const { recording, scope } = record();
    const settled = settledOf(recording);
    const seen = getIn(scope, TRADES);
    recording.seal();
    expect(settled).toEqual([]);
    backend.expectOne(TRADES).flush({ rows: [1] });
    expect(seen).toEqual([{ rows: [1] }]);
    expect(memory.entryBody(memory.hit('/trades')!, TRADES)).toEqual({ rows: [1] });
    expect(settled).toEqual([true]);
  });

  it('outside any scope a GET always goes to the network', () => {
    rememberPage('/trades', TRADES, { rows: [1] });
    const seen: unknown[] = [];
    http.get(TRADES).subscribe((body) => seen.push(body));
    expect(seen).toEqual([]);
    backend.expectOne(TRADES).flush({ rows: [2] });
    expect(seen).toEqual([{ rows: [2] }]);
  });

  it('a replay scope answers a remembered GET synchronously, without the network, with a clone', () => {
    const entry = rememberPage('/trades', TRADES, { rows: [1] });
    const first = getIn({ kind: 'replay', entry }, TRADES) as { rows: number[] }[];
    expect(first).toEqual([{ rows: [1] }]);
    first[0].rows.push(2);
    expect(getIn({ kind: 'replay', entry }, TRADES)).toEqual([{ rows: [1] }]);
    backend.expectNone(TRADES);
  });

  it('a replay scope sends a GET it has no body for to the network, unrecorded', () => {
    const entry = rememberPage('/trades', TRADES, {});
    getIn({ kind: 'replay', entry }, OTHER);
    backend.expectOne(OTHER).flush({ x: 1 });
    expect(memory.entryBody(memory.hit('/trades')!, OTHER)).toBeUndefined();
  });

  it('a fresh-marked GET is never served from memory, page or shared', () => {
    const entry = rememberPage('/trades', TRADES, { rows: [1] });
    const seen = getIn({ kind: 'replay', entry }, TRADES, { [FRESH_HEADER]: '1' });
    expect(seen).toEqual([]);
    backend.expectOne(TRADES).flush({ rows: [9] });
    expect(seen).toEqual([{ rows: [9] }]);
    http.get(PERF).subscribe();
    backend.expectOne(PERF).flush({ n: 1 });
    getIn(record('/analytics').scope, PERF, { [FRESH_HEADER]: '1' });
    backend.expectOne(PERF).flush({ n: 2 });
  });

  it('a 500 still fails: the recording settles false and nothing is recorded', () => {
    const { recording, scope } = record();
    const settled = settledOf(recording);
    getIn(scope, TRADES);
    recording.seal();
    backend.expectOne(TRADES).flush({ error: { code: 'x' } }, { status: 500, statusText: 'Boom' });
    expect(settled).toEqual([false]);
    expect(memory.hit('/trades')).toBeNull();
  });

  it('a 404 is an answer: recorded with its status, replayed as a 404, and the recording settles clean', () => {
    const DAY = '/api/v1/calendar/pnl/day?date=2026-09-27';
    const { recording, scope } = record('/calendar/2026-09-27');
    const settled = settledOf(recording);
    getIn(scope, DAY);
    recording.seal();
    backend.expectOne(DAY).flush({ error: { code: 'not_found' } }, { status: 404, statusText: 'Not Found' });
    expect(settled).toEqual([true]);
    const entry = memory.hit('/calendar/2026-09-27')!;
    expect(memory.entryStatus(entry, DAY)).toBe(404);
    const seen: unknown[] = [];
    memory.within({ kind: 'replay', entry }, http.get(DAY))
      .subscribe({ next: (body) => seen.push(body), error: (error: unknown) => seen.push(error) });
    backend.expectNone(DAY);
    expect(seen).toHaveLength(1);
    expect(seen[0]).toBeInstanceOf(HttpErrorResponse);
    expect((seen[0] as HttpErrorResponse).status).toBe(404);
    expect((seen[0] as HttpErrorResponse).error).toEqual({ error: { code: 'not_found' } });
  });

  it('a 503 next to a 404 still fails the pass, and only the 404 is remembered', () => {
    const DAY = '/api/v1/calendar/pnl/day?date=2026-09-27';
    const MONTH = '/api/v1/calendar/pnl?month=2026-09';
    const { recording, scope } = record('/calendar/2026-09-27');
    const settled = settledOf(recording);
    getIn(scope, DAY);
    getIn(scope, MONTH);
    recording.seal();
    backend.expectOne(DAY).flush({}, { status: 404, statusText: 'Not Found' });
    backend.expectOne(MONTH).flush({}, { status: 503, statusText: 'Unavailable' });
    expect(settled).toEqual([false]);
    const entry = memory.hit('/calendar/2026-09-27')!;
    expect(memory.entryBody(entry, MONTH)).toBeUndefined();
    expect(memory.entryStatus(entry, DAY)).toBe(404);
  });

  it('a cancelled GET is no failure', () => {
    const { recording, scope } = record();
    const settled = settledOf(recording);
    const subscription = memory.within(scope, http.get(TRADES)).subscribe();
    recording.seal();
    subscription.unsubscribe();
    expect(backend.expectOne(TRADES).cancelled).toBe(true);
    expect(settled).toEqual([true]);
  });

  it('a request a response handler issues is still recorded: the scope is re-entered', () => {
    const { recording, scope } = record();
    const settled = settledOf(recording);
    memory.within(scope, http.get(TRADES).pipe(switchMap(() => http.get(OTHER)))).subscribe();
    recording.seal();
    backend.expectOne(TRADES).flush({ a: 1 });
    expect(settled).toEqual([]);
    backend.expectOne(OTHER).flush({ b: 2 });
    expect(settled).toEqual([true]);
    expect(memory.entryBody(memory.hit('/trades')!, OTHER)).toEqual({ b: 2 });
  });

  it('a shared read is answered from memory inside a page scope and recorded into the page', () => {
    http.get(PERF).subscribe();
    backend.expectOne(PERF).flush({ n: 1 });
    const { recording, scope } = record('/analytics?tab=edge');
    const settled = settledOf(recording);
    expect(getIn(scope, PERF)).toEqual([{ n: 1 }]);
    recording.seal();
    expect(settled).toEqual([true]);
    expect(memory.entryBody(memory.hit('/analytics?tab=edge')!, PERF)).toEqual({ n: 1 });
  });

  it('outside a page scope a shared read goes to the network and refreshes the remembered one', () => {
    http.get(PERF).subscribe();
    backend.expectOne(PERF).flush({ n: 1 });
    http.get(PERF).subscribe();
    backend.expectOne(PERF).flush({ n: 2 });
    expect(getIn(record('/analytics').scope, PERF)).toEqual([{ n: 2 }]);
  });

  it('a 401 on any request empties page memory', () => {
    rememberPage('/trades', TRADES, {});
    const before = memory.generation();
    http.post(OTHER, {}).subscribe({ error: () => undefined });
    backend.expectOne(OTHER).flush({}, { status: 401, statusText: 'Unauthorized' });
    expect(memory.generation()).toBe(before + 1);
    expect(memory.hit('/trades')).toBeNull();
  });

  it('a non-GET is never served from memory nor recorded', () => {
    const entry = rememberPage('/trades', TRADES, { rows: [] });
    memory.within({ kind: 'replay', entry }, http.post(TRADES, {})).subscribe();
    backend.expectOne((req) => req.method === 'POST' && req.urlWithParams === TRADES).flush({ ok: true });
    expect(memory.entryBody(entry, TRADES)).toEqual({ rows: [] });
  });
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/routing/page-memory.interceptor.spec.ts`
Expected: FAIL — `Cannot find module './page-memory.interceptor'`.

- [ ] **Step 3: Write the interceptor**

Create `frontend/src/app/routing/page-memory.interceptor.ts`:

```ts
import { HttpErrorResponse, HttpEvent, HttpHandlerFn, HttpInterceptorFn, HttpRequest, HttpResponse } from '@angular/common/http';
import { inject } from '@angular/core';
import { Observable, finalize, of, tap, throwError } from 'rxjs';

import { FRESH_HEADER } from '../api/fresh-request.service';
import { MemoryScope, PageMemoryService } from './page-memory.service';

const NOT_FOUND = 404;

const isUnauthorized = (error: unknown): boolean =>
  error instanceof HttpErrorResponse && error.status === 401;

/** A 404 is a measured answer (a day without trades), not a failed read. */
const isNotFound = (error: unknown): error is HttpErrorResponse =>
  error instanceof HttpErrorResponse && error.status === NOT_FOUND;

/** A remembered body for this GET, or undefined to go to the network.
 *  Only inside a page scope: a store's own reload outside one (snapshot
 *  follower, filter change) always fetches. */
function remembered(memory: PageMemoryService, scope: MemoryScope | null, url: string): unknown | undefined {
  if (scope === null) return undefined;
  if (scope.kind === 'replay') {
    const body = memory.entryBody(scope.entry, url);
    if (body !== undefined) return body;
  }
  return memory.sharedHit(url);
}

function fetchAndRecord(
  memory: PageMemoryService, scope: MemoryScope | null, req: HttpRequest<unknown>, next: HttpHandlerFn,
): Observable<HttpEvent<unknown>> {
  const url = req.urlWithParams;
  const recording = scope?.kind === 'record' ? scope.recording : null;
  const ticket = memory.sharedTicket(url);
  let failed = false;
  recording?.track();
  const fetched = next(req).pipe(
    tap({
      next: (event) => {
        if (!(event instanceof HttpResponse) || !event.ok) return;
        if (recording) memory.recordBody(recording, url, event.body);
        memory.recordShared(url, event.body, ticket);
      },
      error: (error: unknown) => {
        // Partner, 2026-11-26: remembered (body + status) and replayed as a
        // 404, so the store's notFoundAsNull runs as on a fresh load; the pass
        // stays clean. Every other error fails it and records nothing.
        if (isNotFound(error)) {
          if (recording) memory.recordBody(recording, url, error.error, Date.now(), NOT_FOUND);
          return;
        }
        failed = true;
        if (isUnauthorized(error)) memory.clear();
      },
    }),
    // A cancel is no failure: only a non-404 error marks the load failed.
    finalize(() => recording?.untrack(!failed)),
  );
  // Deliver back inside the scope: a request a response handler issues
  // (a chained read) is recorded with the page too.
  return scope?.kind === 'record' ? memory.within(scope, fetched) : fetched;
}

/**
 * v249 page memory, innermost in app.config's chain: answers a remembered
 * GET without the network inside a replay scope (and a fresh shared read
 * inside any page scope), records bodies inside a record scope (a 404 with
 * its status, replayed as a 404), never touches a fresh-marked GET or a
 * non-GET, and empties the cache on a 401.
 */
export const pageMemoryInterceptor: HttpInterceptorFn = (req, next) => {
  const memory = inject(PageMemoryService);
  if (req.method !== 'GET') {
    return next(req).pipe(tap({ error: (error: unknown) => { if (isUnauthorized(error)) memory.clear(); } }));
  }
  const url = req.urlWithParams;
  const scope = memory.currentScope();
  const body = req.headers.has(FRESH_HEADER) ? undefined : remembered(memory, scope, url);
  if (body === undefined) return fetchAndRecord(memory, scope, req, next);
  if (scope?.kind === 'record') memory.recordBody(scope.recording, url, body);
  if (scope?.kind === 'replay' && memory.entryStatus(scope.entry, url) === NOT_FOUND) {
    return throwError(() => new HttpErrorResponse({ status: NOT_FOUND, statusText: 'Not Found', url, error: body }));
  }
  return of(new HttpResponse({ status: 200, statusText: 'OK', url, body }));
};
```

- [ ] **Step 4: Register it last in `app.config.ts`**

In `frontend/src/app/app.config.ts` add the import below the `./api/interceptors` import block:

```ts
import { pageMemoryInterceptor } from './routing/page-memory.interceptor';
```

In the order comment above `provideHttpClient`, after the `fresh     is innermost: …` lines, replace `fresh     is innermost:` with `fresh     is next to innermost:` and add:

```ts
    //   pageMemory is innermost of all (v249): it reads the header fresh has
    //             just set, answers a remembered GET without the network,
    //             and sees a raw 401 to empty the cache.
```

and change the list to:

```ts
      withInterceptors([loadingInterceptor, forbiddenInterceptor, errorInterceptor, authInterceptor, routeRefreshInterceptor, freshInterceptor, pageMemoryInterceptor]),
```

- [ ] **Step 5: Run the tests and lint**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/routing/page-memory.interceptor.spec.ts`
Expected: PASS.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/api/interceptors.spec.ts`
Expected: PASS (unchanged; the chain there has no page memory yet).

Run: `git grep -n "freshInterceptor, pageMemoryInterceptor\]" -- frontend/src/app/app.config.ts`
Expected: one line.

Run: `npm --prefix frontend run lint`
Expected: no errors.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/routing/page-memory.interceptor.ts frontend/src/app/routing/page-memory.interceptor.spec.ts frontend/src/app/app.config.ts
git commit -m "feat(ui): v249 page memory interceptor -- replay, record (404 as an answer), shared reads, fresh bypass, 401 clear; innermost"
```
