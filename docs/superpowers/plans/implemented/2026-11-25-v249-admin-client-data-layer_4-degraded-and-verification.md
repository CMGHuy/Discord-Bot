# v249 — Admin client data layer, part 4: degraded wiring and verification (V249-14..V249-18)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Pull one task at a time (`grep -n "^### Task V249-15" -A 400 <this file>`); never read the part whole.

**Spec:** [2026-11-25-v249-admin-client-data-layer-design.md](../specs/2026-11-25-v249-admin-client-data-layer-design.md)
**Index:** [2026-11-25-v249-admin-client-data-layer_0-index.md](2026-11-25-v249-admin-client-data-layer_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation and the task ledger live there and bind every task here.

Scope (spec § 1 "renders identically", § 5, § 7 "Cache wiring and lifecycle", "Poller state", "The 'as of' mark", "Loading and checks"; Testing): the degraded stream wired into page memory and the poller (V249-14), the "a page from memory renders identically to a fresh one" goldens for every resolver workspace plus the Dashboard (V249-15, V249-16), the background-swap state tests (V249-17), and the three-width browser check of the mark and the degraded indicator (V249-18). It consumes parts 2, 2b and 3.

Shared facts for every task in this part (verified at HEAD b94c06f9 plus the code parts 2–3 create):

- `F` = `frontend/src/app`. Angular 21.2 zoneless, RxJS 7.8, Vitest 4, `@ngrx/signals` (`patchState`; `unprotected` from `@ngrx/signals/testing`). `TestBed.tick()` flushes root effects.
- Frontend runs: `node frontend/scripts/ng-test.mjs frontend --include <spec path relative to frontend/>`; lint `npm --prefix frontend run lint`; node script libs `node --test frontend/scripts/<lib>.test.mjs`. Never `cd` in Bash. No task runs the full suite.
- From part 2 (V249-5/5b): `PageMemoryService` keeps `private readonly on = signal(true)`, `readonly enabled: Signal<boolean> = this.on.asReadonly()`, `private isOn(): boolean { return untracked(this.on); }`, `clear()` (bumps the generation, empties page and shared entries, `served` → null), `setEnabled(on)`, `hit(key, now?)`, `entryBody(entry, url)`, `beginRecording(key, staleOn)`, `recordBody(recording, url, body, now?)`, `generation()`, `served`. Its file imports `EventName` from `'../api/event-stream'`.
- From part 2 (V249-6): `pageMemoryInterceptor` records by `req.urlWithParams`, answers a replay-scope GET synchronously with `of(new HttpResponse(...))`, and never reaches an interceptor registered after it for a remembered body.
- From part 2b: `PageLoader.open(page, load, options?)` (`F/routing/page-loader.service.ts`); `RouteRefreshService` (V249-8) has `private readonly memory = inject(PageMemoryService)` and its constructor's first statement is `inject(EventStream).raised.subscribe((event) => { this.memory.markStale(event); this.accept(event); })` (with a three-line comment above `markStale`); `DashboardStore` exports `DASHBOARD_PAGE_KEY`, `DASHBOARD_STALE_ON` and opens its first load itself through `PageLoader` (V249-9); `dashboard.store.spec.ts` has the describe `'DashboardStore page memory (v249)'` with `let visit: EnvironmentInjector | null`, `open()`, `scoped()` and the `RESPONSE` constant.
- From part 3: `AsOfMark` (`sb-as-of-mark`, inside `sb-page` `header.bar .heading` directly under the `<h1>`; `<p class="as-of" aria-live="polite">`, words in `.as-of-text`, failed state `.as-of--failed` with `.glyph` and `button.retry.sb-hit`). `EventStream.pollInterest(accepts)` returns the unregister function; with nothing registered a degraded tick bumps nothing; `EventStream.reconnects` emits once per `resync` frame, after `markLive` and before that frame's bumps (V249-13).
- `F/shell/live/live-bot-section.ts:19-21` `const STREAM_WORDS` (not exported) maps `ConnectionState` to the Event stream row's words; `degraded: 'Polling (stream down)'` is the only place that copy appears (plus its spec row at `live-bot-section.spec.ts:62`).
- `F/routing/route-metadata.ts:11` `resolvedRoute(root): ActivatedRouteSnapshot | null`.

# Phase 4 — Degraded wiring and verification

### Task V249-14: Degraded wiring: route and Dashboard poll interests, memory clear on reconnect and off while degraded, "Live updates paused" indicator

**Model:** sonnet — wiring between services the earlier tasks built, each rule pinned by a unit test; no new algorithm.

**Files:**
- Modify: `frontend/src/app/routing/page-memory.service.ts`, `page-memory.service.spec.ts`
- Modify: `frontend/src/app/routing/route-refresh.service.ts`, `route-refresh.service.spec.ts`
- Modify: `frontend/src/app/stores/dashboard.store.ts`, `dashboard.store.spec.ts`
- Modify: `frontend/src/app/shell/live/live-bot-section.ts`, `live-bot-section.spec.ts`
- Modify: `frontend/src/app/shell/shell.spec.ts` (its stream fake: the shell builds the real `RouteRefreshService`)

**Interfaces:**
- Consumes (V249-13): `EventStream.pollInterest(accepts: (event: EventName) => boolean): () => void`, `EventStream.reconnects: Observable<void>`, `EventStream.state: WritableSignal<StreamState>`. (V249-5/5b/8/9): `PageMemoryService.clear()`, `enabled`, `hit()`, `generation()`; `RouteRefreshService` constructor; `DASHBOARD_STALE_ON`.
- Produces: `export interface StreamFollow { readonly state: () => StreamState; readonly reconnects: Observable<void> }` and `PageMemoryService.followStream(stream: StreamFollow): void` (called once, by `RouteRefreshService`); `export const STREAM_WORDS` with `degraded: 'Live updates paused (polling)'` (index ledger).

Rules (spec § 5, § 7; index Global Constraints "Clears", "Degraded polling", "Copy, exact"):

- Every `resync` empties page memory. Entering `degraded` makes `enabled` false at once (nothing served or written before the effect runs), the effect then clears, and memory stays off (also through a recovery attempt's `connecting`) until the next `resync`.
- `RouteRefreshService` registers one app-lifetime interest that answers with the `refreshOn` of the route on screen at each tick; `DashboardStore` (no resolver) registers `DASHBOARD_STALE_ON` while it lives. The wiring sits in `RouteRefreshService` (already the stream → memory path), so `PageMemoryService` never injects `EventStream` and the specs that build it with partial stream fakes stay untouched.

- [ ] **Step 1: Write the failing page-memory tests**

In `frontend/src/app/routing/page-memory.service.spec.ts` add the imports

```ts
import { WritableSignal, provideZonelessChangeDetection, signal } from '@angular/core';
import { StreamState } from '../api/event-stream';
```

and append at the end of the file:

```ts
describe('PageMemoryService follows the event stream (v249 § 5, § 7)', () => {
  let memory: PageMemoryService;
  let state: WritableSignal<StreamState>;
  let reconnects: Subject<void>;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [
      provideZonelessChangeDetection(),
      { provide: Router, useValue: { events: new Subject() } },
    ] });
    memory = TestBed.inject(PageMemoryService);
    state = signal<StreamState>('live');
    reconnects = new Subject<void>();
    memory.followStream({ state, reconnects });
  });
  afterEach(() => TestBed.resetTestingModule());

  const remember = (key = '/trades'): void => {
    const recording = memory.beginRecording(key, () => false);
    memory.recordBody(recording, `/api/v1${key}`, { key });
    recording.seal();
  };

  it('empties on every reconnect, bumping the generation', () => {
    remember();
    const before = memory.generation();
    reconnects.next();
    expect(memory.hit('/trades')).toBeNull();
    expect(memory.generation()).toBe(before + 1);
  });

  it('serves nothing from the moment the stream degrades, empties, and stays off until the next resync', () => {
    remember();
    state.set('degraded');
    expect(memory.enabled()).toBe(false);
    expect(memory.hit('/trades')).toBeNull();
    TestBed.tick();
    state.set('connecting'); // the 30 s recovery attempt
    remember('/risk');
    expect(memory.hit('/risk')).toBeNull();
    state.set('live');
    expect(memory.enabled()).toBe(false); // live frames before the resync
    reconnects.next();
    expect(memory.enabled()).toBe(true);
    expect(memory.hit('/trades')).toBeNull(); // emptied on entering degraded
    remember('/risk');
    expect(memory.hit('/risk')).not.toBeNull();
  });

  it('a recording begun before an outage never writes after it', () => {
    const recording = memory.beginRecording('/trades', () => false);
    state.set('degraded');
    TestBed.tick();
    state.set('live');
    reconnects.next();
    memory.recordBody(recording, '/api/v1/trades', {});
    expect(memory.hit('/trades')).toBeNull();
  });

  it('follows one stream only: a second call is ignored', () => {
    memory.followStream({ state: signal<StreamState>('degraded'), reconnects: new Subject<void>() });
    expect(memory.enabled()).toBe(true);
  });
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/routing/page-memory.service.spec.ts`
Expected: FAIL — `memory.followStream is not a function`.

- [ ] **Step 3: Implement `followStream`**

In `frontend/src/app/routing/page-memory.service.ts`:

Extend the `@angular/core` import with `Injector`, `computed` and `effect` (keep the names already there), the `rxjs` import with `Subscription`, and change the event-stream import to `import { EventName, StreamState } from '../api/event-stream';`.

Below the `ServedMark` interface add:

```ts
/** What page memory needs from the event stream (v249 § 5, § 7):
 *  `EventStream` satisfies it. */
export interface StreamFollow {
  readonly state: () => StreamState;
  readonly reconnects: Observable<void>;
}
```

Replace

```ts
  private readonly on = signal(true);
  readonly enabled: Signal<boolean> = this.on.asReadonly();
```

with

```ts
  private readonly on = signal(true);
  /** v249 § 5: set when the stream degrades, cleared by the next `resync`. */
  private readonly outage = signal(false);
  private readonly streamState = signal<(() => StreamState) | null>(null);
  private following: Subscription | null = null;
  private readonly injector = inject(Injector);
  /** Off when switched off, while the stream is degraded, and after an
   *  outage until the stream is live again (its first `resync`). */
  readonly enabled: Signal<boolean> = computed(() =>
    this.on() && !this.outage() && this.streamState()?.() !== 'degraded');
```

Replace the body of `isOn()` with `return untracked(this.enabled);`.

Below `setEnabled(…)` add:

```ts
  /**
   * v249 § 5/§ 7: page memory follows the event stream. Every `resync` (a
   * reconnect) empties it -- events raised while the stream was down, or lost
   * to an admin restart resetting the broker, could otherwise leave an
   * invalidated page looking fresh. Entering `degraded` empties it too, and
   * nothing is served or written until the stream is live again: the
   * degraded poller raises only the page on screen's events, so other
   * entries could no longer be marked stale. Called once, by
   * RouteRefreshService; a second call is ignored.
   */
  followStream(stream: StreamFollow): void {
    if (this.following) return;
    this.streamState.set(stream.state);
    this.following = stream.reconnects.subscribe(() => {
      this.clear();
      this.outage.set(false);
    });
    effect(() => {
      if (stream.state() !== 'degraded') return;
      untracked(() => {
        this.outage.set(true);
        this.clear();
      });
    }, { injector: this.injector });
  }
```

- [ ] **Step 4: Run it to verify it passes**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/routing/page-memory.service.spec.ts`
Expected: PASS (V249-5/5b's tests unchanged: with no stream followed, `enabled` equals `on`).

- [ ] **Step 5: Write the failing route-refresh tests**

In `frontend/src/app/routing/route-refresh.service.spec.ts` change the event-stream import to

```ts
import { EVENT_NAMES, EventName, EventStream, StreamState } from '../api/event-stream';
```

add `import { WritableSignal, signal } from '@angular/core';`, add below `let navigateByUrl: …;`

```ts
  let streamState: WritableSignal<StreamState>;
  let reconnects: Subject<void>;
  let interests: ((event: EventName) => boolean)[];
  /** The route on screen: tests swap its `data` to simulate a route change. */
  let leaf: { data: Record<string, unknown>; firstChild: null };
```

and replace the whole `start` helper (V249-8's three-parameter version) with:

```ts
  const start = (refreshOn: RefreshPredicate, url = '/dashboard', pending = false) => {
    raised = new Subject<EventName>();
    navigateByUrl = vi.fn();
    streamState = signal<StreamState>('live');
    reconnects = new Subject<void>();
    interests = [];
    leaf = { data: routeData('Page', refreshOn), firstChild: null };
    const router = { url, events: new Subject(), navigateByUrl,
      routerState: { snapshot: { root: { data: {}, firstChild: leaf } } } };
    const pollInterest = (accepts: (event: EventName) => boolean) => {
      interests.push(accepts);
      return () => undefined;
    };
    TestBed.configureTestingModule({ providers: [
      { provide: Router, useValue: router },
      { provide: EventStream, useValue: { raised, state: streamState, reconnects, pollInterest } },
      { provide: RouteLoadingService, useValue: { pending: () => pending } },
    ] });
    TestBed.inject(RouteRefreshService);
  };
```

Append inside the outer describe, before its closing `});`:

```ts
  describe('degraded stream (v249 § 5)', () => {
    const remember = (key = '/trades'): PageMemoryService => {
      const memory = TestBed.inject(PageMemoryService);
      const recording = memory.beginRecording(key, () => false);
      memory.recordBody(recording, `/api/v1${key}`, {});
      recording.seal();
      return memory;
    };

    it('registers one poll interest: the refreshOn of the route on screen', () => {
      start((event) => event === 'trades');
      expect(interests).toHaveLength(1);
      expect(EVENT_NAMES.filter(interests[0])).toEqual(['trades']);
    });

    it('follows a route change without registering again', () => {
      start((event) => event === 'trades');
      leaf.data = routeData('Risk', (event) => event === 'risk' || event === 'trades');
      expect(EVENT_NAMES.filter(interests[0]).sort()).toEqual(['risk', 'trades']);
      expect(interests).toHaveLength(1);
    });

    it('polls nothing for a route without resolver data', () => {
      start(() => true);
      leaf.data = {};
      expect(EVENT_NAMES.some(interests[0])).toBe(false);
    });

    it('a reconnect empties page memory', () => {
      start(() => false);
      const memory = remember();
      reconnects.next();
      expect(memory.hit('/trades')).toBeNull();
    });

    it('page memory serves nothing while the stream is degraded', () => {
      start(() => false);
      const memory = remember();
      streamState.set('degraded');
      expect(memory.enabled()).toBe(false);
      expect(memory.hit('/trades')).toBeNull();
    });
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/routing/route-refresh.service.spec.ts`
Expected: FAIL — the five new tests (`interests` stays empty; memory never follows the stream).

- [ ] **Step 6: Wire `RouteRefreshService`**

In `frontend/src/app/routing/route-refresh.service.ts` replace the constructor's first statement — `inject(EventStream).raised.subscribe((event) => {` through its closing `});` — with:

```ts
    const stream = inject(EventStream);
    stream.raised.subscribe((event) => {
      // v249: page memory first -- before the scan throttle, the 300 ms
      // debounce and refresh()'s pending-navigation return, none of which
      // may lose an invalidation. Marks every remembered page, on screen or not.
      this.memory.markStale(event);
      this.accept(event);
    });
    // v249 § 5: page memory empties on every reconnect and is off while the
    // stream is degraded; the degraded poller bumps what the route on screen
    // listens to (the Dashboard, which has no refreshOn, registers its own).
    this.memory.followStream(stream);
    const stopPolling = stream.pollInterest((event) => this.currentRouteAccepts(event));
```

and in the existing `inject(DestroyRef).onDestroy(() => { … })` callback add `stopPolling();` as its first line.

In `refresh()` replace the three lines

```ts
    const route = resolvedRoute(this.router.routerState.snapshot.root);
    const meta = route?.data[RESOLVER_ROUTE_DATA] as ResolverRouteData | undefined;
    const shouldRefresh = this.mutationPending || [...this.events].some((event) => meta?.refreshOn(event, route!) ?? false);
```

with

```ts
    const shouldRefresh = this.mutationPending || [...this.events].some((event) => this.currentRouteAccepts(event));
```

and add below `refresh()`:

```ts
  /** Whether the route on screen reloads on `event` (its `refreshOn`); also
   *  the degraded poller's interest, asked afresh on every tick. */
  private currentRouteAccepts(event: EventName): boolean {
    const route = resolvedRoute(this.router.routerState.snapshot.root);
    const meta = route?.data[RESOLVER_ROUTE_DATA] as ResolverRouteData | undefined;
    return route !== null && meta !== undefined && meta.refreshOn(event, route);
  }
```

In `frontend/src/app/shell/shell.spec.ts`, inside `class FakeEventStream`, add below `readonly lastSeq = …;`:

```ts
  /** v249: RouteRefreshService hands these to page memory and the degraded poller. */
  readonly reconnects = new Subject<void>();

  pollInterest(): () => void {
    return () => undefined;
  }
```

and in its class doc change `` `state`/`connect`/`lastSeq`/`raised` are here `` to `` `state`/`connect`/`lastSeq`/`raised`/`reconnects`/`pollInterest` are here ``.

- [ ] **Step 7: Run the routing and shell specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/routing/route-refresh.service.spec.ts`
Expected: PASS (the coalescing, throttle and V249-8 tests unchanged).

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/shell.spec.ts`
Expected: PASS.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/api/interceptors.spec.ts`
Expected: PASS (it builds the real `RouteRefreshService` over the real `EventStream`).

- [ ] **Step 8: Commit the memory and route wiring**

```bash
git add frontend/src/app/routing/page-memory.service.ts frontend/src/app/routing/page-memory.service.spec.ts frontend/src/app/routing/route-refresh.service.ts frontend/src/app/routing/route-refresh.service.spec.ts frontend/src/app/shell/shell.spec.ts
git commit -m "feat(ui): v249 page memory follows the stream (clear on resync, off while degraded); the route on screen is the poll interest"
```

- [ ] **Step 9: Write the failing Dashboard and indicator tests**

In `frontend/src/app/stores/dashboard.store.spec.ts`, inside `class FakeEventStream` (top of the file), add below `changes(…)`:

```ts
  /** v249: what the degraded poller would bump (DashboardStore registers one). */
  readonly interests: ((event: string) => boolean)[] = [];

  pollInterest(accepts: (event: string) => boolean): () => void {
    this.interests.push(accepts);
    return () => {
      const at = this.interests.indexOf(accepts);
      if (at >= 0) this.interests.splice(at, 1);
    };
  }
```

and inside `describe('DashboardStore page memory (v249)', …)` add after its last test:

```ts
  it('registers its three events as a degraded-poll interest for as long as it lives (v249 § 5)', () => {
    const stream = TestBed.inject(EventStream) as unknown as FakeEventStream;
    open();
    scoped().flush(RESPONSE);
    expect(stream.interests).toHaveLength(1);
    expect(EVENT_NAMES.filter(stream.interests[0])).toEqual(['trades', 'account', 'market']);
    visit!.destroy();
    visit = null;
    expect(stream.interests).toHaveLength(0);
  });
```

In `frontend/src/app/shell/live/live-bot-section.spec.ts` change the import to `import { BotSectionInput, LiveBotSection, STREAM_WORDS, botRows, killswitchText } from './live-bot-section';`, change the `it.each` row `['degraded', 'Polling (stream down)', true]` to `['degraded', 'Live updates paused (polling)', true]`, and add after that `it.each`:

```ts
  it('says live updates are paused while the stream is down and the page polls (v249 § 7)', () => {
    expect(STREAM_WORDS.degraded).toBe('Live updates paused (polling)');
    expect(value({ ...healthy, streamState: 'degraded' }, 'stream').warn).toBe(true);
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/dashboard.store.spec.ts`
Expected: FAIL — `stream.interests` has length 0.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/live/live-bot-section.spec.ts`
Expected: FAIL — `STREAM_WORDS` is not exported; the degraded row still reads `Polling (stream down)`.

- [ ] **Step 10: Register the Dashboard interest and change the words**

In `frontend/src/app/stores/dashboard.store.ts`, in `withHooks` → `onInit(store, events = inject(EventStream)) {`, insert as the first statements:

```ts
      // v249 § 5: while the stream is degraded the poller bumps only what a
      // page registered. The Dashboard has no refreshOn (its route accepts no
      // event), so it registers its own three for as long as this store lives.
      const stopPolling = events.pollInterest(DASHBOARD_STALE_ON);
      inject(DestroyRef).onDestroy(stopPolling);
```

(`DestroyRef` is already imported by V249-9; `onInit` runs in an injection context, as its `takeUntilDestroyed()` shows.)

In `frontend/src/app/shell/live/live-bot-section.ts` replace

```ts
const STREAM_WORDS: Readonly<Record<ConnectionState, string>> = {
  connecting: 'Connecting', live: 'Live', degraded: 'Polling (stream down)', dead: 'Offline',
};
```

with

```ts
/** The Event stream row's words. Degraded says what the partner loses (v249
 *  § 7, ux-designer 6): no pushed updates, the page on screen polls. */
export const STREAM_WORDS: Readonly<Record<ConnectionState, string>> = {
  connecting: 'Connecting', live: 'Live', degraded: 'Live updates paused (polling)', dead: 'Offline',
};
```

- [ ] **Step 11: Run the specs, check the old copy is gone, lint**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/dashboard.store.spec.ts`
Expected: PASS.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/live/live-bot-section.spec.ts`
Expected: PASS.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/analytics.page-memory.spec.ts`
Expected: PASS (its stub already carries `state`, `reconnects` and `pollInterest`).

Run: `git grep -n "Polling (stream down)" -- frontend/src`
Expected: no output.

Run: `npm --prefix frontend run lint`
Expected: no errors.

- [ ] **Step 12: Commit the Dashboard interest and the indicator**

```bash
git add frontend/src/app/stores/dashboard.store.ts frontend/src/app/stores/dashboard.store.spec.ts frontend/src/app/shell/live/live-bot-section.ts frontend/src/app/shell/live/live-bot-section.spec.ts
git commit -m "feat(ui): v249 dashboard registers its degraded-poll interest; stream row says live updates are paused"
```

### Task V249-15: Golden harness + "from memory renders identically" for Dashboard, Trades and Risk (with live overlay)

**Model:** sonnet — a test harness over existing services and three specs driving it.

**Files:**
- Create: `frontend/src/app/testing/page-memory-golden.ts`
- Create: `frontend/src/app/workspaces/dashboard/dashboard.memory.spec.ts`, `frontend/src/app/workspaces/trades/trades.memory.spec.ts`, `frontend/src/app/workspaces/risk/risk.memory.spec.ts` (the Analytics golden moved to V249-17, which already builds an Analytics fixture, to keep this task under 20 KB)

**Interfaces:**
- Consumes: `PageLoader.open`, `PageMemoryService.hit`/`entryBody`, `pageMemoryInterceptor`, `StalePredicate`, `DASHBOARD_PAGE_KEY`/`DASHBOARD_STALE_ON` (V249-5..9), `sb-as-of-mark` (V249-10); existing `FakeLiveValues` (`set`, `setSnapshot`), `equityCandlesStoreStub`, `installDialogPolyfill` (`F/testing/`).
- Produces (index ledger, plus optional `setup`/`onMemory`/`afterSwap`, a `swapped` result and three helpers for V249-16/17): `PageGoldenCase`, `PageGoldenResult`, `renderFreshThenFromMemory(c)`, `stripAsOfMark(html)`, `goldenProviders(extra?)`, `respondWith(bodies)`, `expectSameFromMemory(c)` — exact shapes in Step 3.

How it proves spec § 1: the route's providers go on the component, so each visit has a fresh store and the load runs through the real `PageLoader`. The fresh visit is answered by `respond` and logged by an interceptor registered after page memory (network responses only). On the memory visit everything outside the remembered bodies is answered from that log while the background pass stays open, so the capture shows only what memory served; then `onMemory`, the background answer, `afterSwap`. One capture procedure, frozen `Date`, the mark emptied; an unlisted GET gets a 503 in both visits.

- [ ] **Step 1: Write the four workspace goldens**

Create `frontend/src/app/workspaces/dashboard/dashboard.memory.spec.ts`:

```ts
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, it, vi } from 'vitest';

import { DASHBOARD_PAGE_KEY, DASHBOARD_STALE_ON, DashboardStore } from '../../stores/dashboard.store';
import { EquityCandlesStore } from '../../stores/equity-candles.store';
import { equityCandlesStoreStub } from '../../testing/equity-candles-store.stub';
import { expectSameFromMemory, goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { Dashboard } from './dashboard';

const DASHBOARD = {
  account_balance: 10000, open_pnl_pct: 1.2, open_pnl_amount: 120,
  heat_enforced_pct: 3, risk_of_loss_pct: 1, risk_of_loss_amount: 100, risk_cap_pct: 20,
  open_trades: 2, avg_confidence: 3.5, win_rate: 55, expectancy_r: 0.2,
  equity_30d: { points: [] }, position_premium: {}, lifecycle: {}, scope: 'all',
};

describe('Dashboard from page memory renders identically (v249 § 1)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    TestBed.configureTestingModule({
      providers: goldenProviders([{ provide: EquityCandlesStore, useValue: equityCandlesStoreStub(null) }]),
    });
  });
  afterEach(() => vi.useRealTimers());

  it('the store opens the page itself; a revisit inside 60 s replays the same render', async () => {
    await expectSameFromMemory({
      key: DASHBOARD_PAGE_KEY, staleOn: DASHBOARD_STALE_ON, providers: [DashboardStore], component: Dashboard,
      respond: respondWith({
        '/api/v1/dashboard': DASHBOARD,
        '/api/v1/trades': { items: [], total: 0, page: 1, per_page: 10 },
      }),
    });
  });
});
```

Create `frontend/src/app/workspaces/trades/trades.memory.spec.ts`:

```ts
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { PageMemoryService } from '../../routing/page-memory.service';
import { LiveValuesStore } from '../../stores/live-values.store';
import { TradesStore } from '../../stores/trades.store';
import { FakeLiveValues } from '../../testing/fake-live-values';
import { expectSameFromMemory, goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { Trades } from './trades';

const KEY = '/trades?page=1';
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

describe('Trades from page memory renders identically (v249 § 1)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    TestBed.configureTestingModule({ providers: goldenProviders() });
  });
  afterEach(() => vi.useRealTimers());

  it('replays the same rows, live price overlaid, and never remembers the overlaid price', async () => {
    const result = await expectSameFromMemory({
      key: KEY, staleOn: (event) => event === 'trades', providers: [TradesStore], component: Trades,
      load: (injector) => {
        const store = injector.get(TradesStore);
        store.setQuery({ page: 1, per_page: 10 }, false);
        return store.resolve();
      },
      setup: () => (TestBed.inject(LiveValuesStore) as unknown as FakeLiveValues)
        .set('AAPL', { price: 104, as_of: '2026-11-26T14:59:00Z' }),
      respond: respondWith({ '/api/v1/trades': { items: [ROW], total: 1, page: 1, per_page: 10 } }),
    });
    expect(result.memory).toContain('104');
    const entry = TestBed.inject(PageMemoryService).hit(KEY)!;
    const [body] = [...entry.bodies.values()] as { items: { current_price: number }[] }[];
    expect(body.items[0].current_price).toBe(102);
  });
});
```

Create `frontend/src/app/workspaces/risk/risk.memory.spec.ts`:

```ts
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';

import { PageMemoryService } from '../../routing/page-memory.service';
import { LiveValuesStore } from '../../stores/live-values.store';
import { RiskStore } from '../../stores/risk.store';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { FakeLiveValues } from '../../testing/fake-live-values';
import { expectSameFromMemory, goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { Risk } from './risk';

const OK = { state: 'ok', checked_at: '2026-11-26T12:00:00Z', reason: null };
const RISK = {
  heat: { open_pct: 3, cap_pct: 20, utilisation_pct: 15 },
  positions: [{ trade_id: 't1', ticker: 'AAPL', strategy: 'VWAP', shares: 10, entry: 100, stop_loss: 95, risk_pct: 3 }],
  sector_heat: [], clusters: [], throttle: { multiplier: 1, paused: false },
  killswitch: { on: false, reason: null, at: null, availability: OK },
  availability: { positions: OK, heat: OK, sector_heat: OK, clusters: OK, throttle: OK, killswitch: OK },
  scan_health: { latest_s: 1.2, slowdown: false },
  metrics: { var_95: { value: 0.031, n: 118 }, expected_shortfall_95: { value: 0.047, n: 118 },
    annualised_vol: { value: 0.148, n: 118 }, beta_spy: { value: 1.12, n: 118 }, sharpe_r: { value: 0.96, n: 782 },
    max_drawdown_r: { value: 8.4, n: 782 }, as_of: '2026-11-25', benchmark_symbol: 'SPY' },
  correlation: { labels: [], values: [] },
  market_meta: { as_of: '2026-11-26', refreshing: false, stale_count: 0, missing_count: 0, incomplete: false,
    computed_at: '2026-11-26T14:00:00Z', stale_inputs: false, source: 'snapshot', error: null },
  computed_at: '2026-11-26T14:00:00Z', lower_bound: [],
  account: { balance: 10_000, currency: 'USD' },
};

describe('Risk from page memory renders identically (v249 § 1, with the live overlay)', () => {
  beforeAll(() => installDialogPolyfill());
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    TestBed.configureTestingModule({ providers: goldenProviders() });
  });
  afterEach(() => vi.useRealTimers());

  it('the overlay patches the page from memory like a fresh one; the remembered body stays unpatched', async () => {
    await expectSameFromMemory({
      key: '/risk', staleOn: (event) => event === 'risk' || event === 'trades', providers: [RiskStore], component: Risk,
      load: (injector) => injector.get(RiskStore).resolve(),
      setup: () => (TestBed.inject(LiveValuesStore) as unknown as FakeLiveValues)
        .setSnapshot('risk', { refreshing: true, computed_at: '2026-11-26T14:58:00Z' }),
      respond: respondWith({ '/api/v1/risk': RISK }),
    });
    const memory = TestBed.inject(PageMemoryService);
    const body = memory.entryBody(memory.hit('/risk')!, '/api/v1/risk') as typeof RISK;
    expect(body.market_meta.refreshing).toBe(false);
  });
});
```

- [ ] **Step 2: Run one to verify it fails**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/risk/risk.memory.spec.ts`
Expected: FAIL — `Cannot find module '../../testing/page-memory-golden'`.

- [ ] **Step 3: Write the harness**

Create `frontend/src/app/testing/page-memory-golden.ts`:

```ts
import {
  HttpErrorResponse, HttpInterceptorFn, HttpResponse, provideHttpClient, withInterceptors,
} from '@angular/common/http';
import { HttpTestingController, TestRequest, provideHttpClientTesting } from '@angular/common/http/testing';
import { Injector, Provider, Type, provideZonelessChangeDetection, runInInjectionContext, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { Observable, Subscription, of, tap } from 'rxjs';
import { expect } from 'vitest';

import { authInterceptor, errorInterceptor, loadingInterceptor } from '../api/interceptors';
import { PageLoader } from '../routing/page-loader.service';
import { pageMemoryInterceptor } from '../routing/page-memory.interceptor';
import { PageMemoryService, StalePredicate } from '../routing/page-memory.service';
import { ConnectionStore } from '../stores/connection.store';
import { LiveValuesStore } from '../stores/live-values.store';
import { PreferencesStore } from '../stores/preferences.store';
import { SessionStore } from '../stores/session.store';
import { FakeLiveValues } from './fake-live-values';

type Fixture = ComponentFixture<unknown>;
type Bodies = Readonly<Record<string, unknown>>;

/** One workspace's golden (v249 § 1): fresh visit, then a revisit served from page memory. */
export interface PageGoldenCase {
  /** The page key as startRoute builds it (`state.url`). */
  key: string;
  staleOn?: StalePredicate;
  /** The route's providers, given to the component: a fresh store per visit. */
  providers: Provider[];
  component: Type<unknown>;
  /** The route's load, run through PageLoader in the component's injector.
   *  Absent: the page opens itself (the Dashboard store does). */
  load?: (injector: Injector) => Observable<void>;
  /** Answers the fresh visit's requests (usually `respondWith`). */
  respond: (backend: HttpTestingController) => void;
  /** Right after createComponent, on every visit: inputs, overlay values. */
  setup?: (fixture: Fixture) => void;
  /** Before every capture. */
  afterRender?: (fixture: Fixture) => void;
  /** Memory visit, after its capture, before the background is answered. */
  onMemory?: (fixture: Fixture, backend: HttpTestingController) => void | Promise<void>;
  /** After the background answer has landed and rendered. */
  afterSwap?: (fixture: Fixture, backend: HttpTestingController) => void | Promise<void>;
}

export interface PageGoldenResult { fresh: string; memory: string; replayedRequests: number; swapped: string; }

interface Logged { readonly body: unknown; readonly status: number; readonly statusText: string; }
interface Visit { readonly fixture: Fixture; readonly load: Subscription | null; }

const UNLISTED = { error: { code: 'unavailable', message: 'not fed by this golden' } };
const UNAVAILABLE = { status: 503, statusText: 'Service Unavailable' };
const responses = new Map<string, Logged>();
let logging = false;

/** Registered after page memory: sees only what came off the network. */
const responseLog: HttpInterceptorFn = (req, next) => next(req).pipe(tap({
  next: (event) => {
    if (!logging || !(event instanceof HttpResponse)) return;
    responses.set(req.urlWithParams, { body: event.body, status: event.status, statusText: event.statusText });
  },
  error: (error: unknown) => {
    if (!logging || !(error instanceof HttpErrorResponse)) return;
    responses.set(req.urlWithParams, { body: error.error, status: error.status, statusText: error.statusText });
  },
}));

/** Root providers for a golden spec; `extra` comes last and wins. */
export function goldenProviders(extra: Provider[] = []): Provider[] {
  return [
    provideZonelessChangeDetection(),
    provideRouter([]),
    provideHttpClient(withInterceptors([
      loadingInterceptor, errorInterceptor, authInterceptor, pageMemoryInterceptor, responseLog,
    ])),
    provideHttpClientTesting(),
    { provide: LiveValuesStore, useClass: FakeLiveValues },
    { provide: ConnectionStore, useValue: { currency: signal('$'), marketActive: signal<boolean | null>(true) } },
    { provide: PreferencesStore, useValue: {
      values: signal({}), isLoaded: signal(true), update: () => undefined, resolve: () => of(undefined),
    } },
    ...extra,
  ];
}

function pick(bodies: Bodies, req: TestRequest): unknown {
  return bodies[req.request.urlWithParams] ?? bodies[req.request.url];
}

/** Answers every open request (by urlWithParams, then path); an unlisted one gets a 503. */
export function respondWith(bodies: Bodies): (backend: HttpTestingController) => void {
  return (backend) => drain(backend, () => true, (req) => {
    const body = pick(bodies, req);
    if (body === undefined) req.flush(UNLISTED, UNAVAILABLE);
    else req.flush(body as never);
  });
}

/** Answer the open requests `take` accepts, round after round: a chained read opens the next. */
function drain(backend: HttpTestingController, take: (url: string) => boolean, answer: (req: TestRequest) => void): void {
  for (let round = 0; round < 10; round++) {
    const open = backend.match((req) => take(req.urlWithParams)).filter((req) => !req.cancelled);
    if (open.length === 0) return;
    for (const req of open) answer(req);
  }
}

function answerLogged(req: TestRequest): void {
  const logged = responses.get(req.request.urlWithParams);
  if (logged) req.flush(logged.body as never, { status: logged.status, statusText: logged.statusText });
  else req.flush(UNLISTED, UNAVAILABLE);
}

function open(c: PageGoldenCase): Visit {
  const fixture = TestBed.createComponent(c.component);
  c.setup?.(fixture);
  const injector = fixture.componentRef.injector;
  const run = c.load;
  const load = run
    ? TestBed.inject(PageLoader)
      .open({ key: c.key, staleOn: c.staleOn ?? (() => false) }, () => runInInjectionContext(injector, () => run(injector)))
      .subscribe({ error: () => undefined })
    : null;
  fixture.detectChanges();
  return { fixture, load };
}

/** The same procedure for every capture; never whenStable, which would wait
 *  on the memory visit's still-open background requests. */
async function capture(c: PageGoldenCase, fixture: Fixture): Promise<string> {
  for (let turn = 0; turn < 3; turn++) {
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
  c.afterRender?.(fixture);
  fixture.detectChanges();
  return normalise((fixture.nativeElement as HTMLElement).innerHTML);
}

function close(visit: Visit): void {
  visit.load?.unsubscribe();
  visit.fixture.destroy();
}

/** The mark shows only on a page served from memory, by design: empty it. */
export function stripAsOfMark(html: string): string {
  return html.replace(/<sb-as-of-mark\b([^>]*)>[\s\S]*?<\/sb-as-of-mark>/g, '<sb-as-of-mark$1></sb-as-of-mark>');
}

/** Generated id counters count up per render; the number is not the page. */
function normalise(html: string): string {
  return stripAsOfMark(html)
    .replace(/(\s(?:id|for|aria-controls|aria-describedby|aria-labelledby|aria-owns)="[^"]*?)\d+"/g, '$1#"');
}

/** Fresh visit, then a revisit inside 60 s. Call before anything else is
 *  injected: TestBed refuses component overrides once it is built. */
export async function renderFreshThenFromMemory(c: PageGoldenCase): Promise<PageGoldenResult> {
  TestBed.overrideComponent(c.component, { add: { providers: c.providers } });
  patchState(unprotected(TestBed.inject(SessionStore)), { status: 'authenticated', username: 'admin', role: 'admin' });
  const backend = TestBed.inject(HttpTestingController);
  const memory = TestBed.inject(PageMemoryService);
  responses.clear();

  logging = true;
  const first = open(c);
  c.respond(backend);
  const fresh = await capture(c, first.fixture);
  logging = false;
  close(first);

  const remembered = new Set(memory.hit(c.key)?.bodies.keys() ?? []);
  const second = open(c);
  drain(backend, (url) => !remembered.has(url), (req) => answerLogged(req));
  const fromMemory = await capture(c, second.fixture);
  await c.onMemory?.(second.fixture, backend);
  drain(backend, () => true, (req) => answerLogged(req));
  const swapped = await capture(c, second.fixture);
  await c.afterSwap?.(second.fixture, backend);
  close(second);
  return { fresh, memory: fromMemory, replayedRequests: remembered.size, swapped };
}

/** The golden assertion: something came from memory, and it rendered the same. */
export async function expectSameFromMemory(c: PageGoldenCase): Promise<PageGoldenResult> {
  const result = await renderFreshThenFromMemory(c);
  expect(result.replayedRequests, 'no body was answered from page memory').toBeGreaterThan(0);
  expect(result.memory).toBe(result.fresh);
  return result;
}
```

- [ ] **Step 4: Run the three goldens**

Run each:
`node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/dashboard/dashboard.memory.spec.ts`
`node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/trades/trades.memory.spec.ts`
`node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/risk/risk.memory.spec.ts`
Expected: PASS, each.

A `memory` ≠ `fresh` failure is a page-memory finding (Review Focus 3/4): read the first differing element in the diff. Fixture-side fixes only: a field the template dereferences unguarded (copy it from the page spec's fixture), or `replayedRequests` 0 (key `respondWith` by the path the page spec flushes).

- [ ] **Step 5: Lint and commit**

Run: `npm --prefix frontend run lint`
Expected: no errors.

```bash
git add frontend/src/app/testing/page-memory-golden.ts frontend/src/app/workspaces/dashboard/dashboard.memory.spec.ts frontend/src/app/workspaces/trades/trades.memory.spec.ts frontend/src/app/workspaces/risk/risk.memory.spec.ts
git commit -m "test(ui): v249 golden harness -- a page from memory renders identically (dashboard, trades with prices, risk with overlay)"
```

### Task V249-16: Goldens for the remaining resolver workspaces (calendar, guide, plan detail, reports, research, system, trade detail, versions, ticker detail, watchlist)

**Model:** sonnet — ten specs of one shape on the V249-15 harness; each needs only its route's load and a body.

**Files:**
- Create: `frontend/src/app/workspaces/calendar/calendar.memory.spec.ts`, `frontend/src/app/workspaces/guide/guide.memory.spec.ts`, `frontend/src/app/workspaces/plans/plan-detail.memory.spec.ts`, `frontend/src/app/workspaces/reports/reports.memory.spec.ts`, `frontend/src/app/workspaces/research/research.memory.spec.ts`, `frontend/src/app/workspaces/system/system.memory.spec.ts`, `frontend/src/app/workspaces/trades/trade-detail.memory.spec.ts`, `frontend/src/app/workspaces/versions/versions.memory.spec.ts`, `frontend/src/app/workspaces/watchlist/ticker-detail.memory.spec.ts`, `frontend/src/app/workspaces/watchlist/watchlist.memory.spec.ts`

**Interfaces:**
- Consumes (V249-15): `expectSameFromMemory(c)`, `goldenProviders(extra?)`, `respondWith(bodies)`, `PageGoldenCase` (`key`, `staleOn`, `providers`, `component`, `load`, `respond`, `setup`). Each `load` is the body of the workspace's `startRoute(...)` in its `*.routes.ts`; `staleOn` is its `onEvents(...)`; `providers` its route `providers`. Existing: `ATTRIBUTION`, `ok` (`F/testing/report-fixtures.ts`), `installDialogPolyfill`, `filtersFromParams` (`research.store.ts`), `TICKER_TRADES_CAP` (`watchlist/ticker-detail.ts`), `ViewportService` (`F/ui/breakpoints.ts`).
- Produces: none.

Every spec below shares one frame; only the marked parts differ. The frame (shown once here, written out in full in each file):

```ts
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, it, vi } from 'vitest';

import { expectSameFromMemory, goldenProviders, respondWith } from '../../testing/page-memory-golden';
// + the workspace's store and component imports

describe('<Workspace> from page memory renders identically (v249 § 1)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    TestBed.configureTestingModule({ providers: goldenProviders(/* extra root providers, if any */) });
  });
  afterEach(() => vi.useRealTimers());

  it('replays its route load into the same render', async () => {
    await expectSameFromMemory({ /* the case */ });
  });
});
```

- [ ] **Step 1: Write the ten specs**

Write each file as the frame above with these exact imports, extra providers and case. `<Workspace>` is the component name.

`frontend/src/app/workspaces/calendar/calendar.memory.spec.ts` — add `beforeAll` to the vitest import and `beforeAll(() => installDialogPolyfill());` above `beforeEach` (the day drawer is a `<dialog>`):

```ts
import { CalendarStore } from '../../stores/calendar.store';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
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
// case:
{
  key: '/calendar?month=2026-08', staleOn: (event) => event === 'trades', providers: [CalendarStore], component: Calendar,
  load: (injector) => {
    const store = injector.get(CalendarStore);
    store.applyUrl({ month: '2026-08', strategy: null, horizon: null });
    return store.resolve();
  },
  respond: respondWith({ '/api/v1/calendar/pnl': CALENDAR }),
}
```

`frontend/src/app/workspaces/guide/guide.memory.spec.ts` — `signal` from `@angular/core`, `of`/`from` from `rxjs`, `ActivatedRoute` from `@angular/router`; extra providers as shown (`guide.spec.ts` pins the same two):

```ts
import { GuideStore } from '../../stores/guide.store';
import { ViewportService } from '../../ui/breakpoints';
import { Guide } from './guide';

const INDEX = { chapters: [
  { slug: 'what-it-is', title: 'What the bot is (and isn’t)', order: 1, reviewed_for: '2.19.2',
    headings: [{ level: 2, text: 'Swing horizons', anchor: 'swing-horizons' }] },
  { slug: 'glossary', title: 'Glossary', order: 12, reviewed_for: '2.19.1',
    headings: [{ level: 3, text: 'R multiple', anchor: 'r-multiple' }] },
] };
// extra root providers:
[
  { provide: ActivatedRoute, useValue: { fragment: of(null) } },
  { provide: ViewportService, useValue: { viewport: signal('lg'), isPhone: signal(false), isNarrow: signal(false) } },
]
// case:
{
  key: '/insights/guide', providers: [GuideStore], component: Guide,
  load: (injector) => from(injector.get(GuideStore).ensureLoaded()),
  respond: respondWith({ '/api/v1/guide': INDEX }),
}
```

`frontend/src/app/workspaces/plans/plan-detail.memory.spec.ts`:

```ts
import { ChartStore } from '../../stores/chart.store';
import { TradeDetailStore } from '../../stores/trade-detail.store';
import { PlanDetail } from './plan-detail';

const PLAN_ID = '44444444-4444-4444-8444-444444444444';
const PLAN = {
  id: PLAN_ID, origin: 'plan', status: 'PENDING', ticker: 'AAPL', direction: 'bullish', strategy: 'VWAP',
  horizon: '2w', tier: 'A', badge: 'VALIDATED', confidence_level: 4, confidence_score: 78, quality_score: 80,
  entry: 100, stop_loss: 95, target: 110, target2: null, risk_reward: 2, shares: 10, open_shares: null,
  position_value: null, current_price: null, current_price_stale: false, exit_price: null,
  realized_pnl_amount: null, pnl_pct: null, r_multiple: null, held_hours: null, opened_at: null, closed_at: null,
  has_note: false, progress_pct: null, entry_pct: null, progress_band: null, blink_seconds: null, status_label: 'Pending',
  detail: {
    trade_id: PLAN_ID, note: null, created_at: '2026-11-26T14:00:00+00:00', plan_source: 'scan',
    entry_type: 'stop_entry', trigger_price: 101.5, expiry_bars: 5, tp1_fraction: 0.5,
    explanation: 'Price reclaimed the 50-day.', confirmed_by: [{ strategy: 'VWAP', horizon_key: '2w' }],
    target_sources: [], stop_sources: [], target2_sources: [], confidence_breakdown: {}, quality_breakdown: [],
    status_history: [], legs: [], legs_realized: [],
  },
};
// case:
{
  key: `/plans/${PLAN_ID}`, staleOn: (event) => event === 'trades' || event === 'journal',
  providers: [TradeDetailStore, ChartStore], component: PlanDetail,
  setup: (fixture) => fixture.componentRef.setInput('id', PLAN_ID),
  load: (injector) => {
    const store = injector.get(TradeDetailStore);
    store.setId(PLAN_ID, false);
    return store.resolve();
  },
  respond: respondWith({ [`/api/v1/trades/${PLAN_ID}`]: PLAN }),
}
```

`frontend/src/app/workspaces/reports/reports.memory.spec.ts`:

```ts
import { ReportsStore } from '../../stores/reports.store';
import { ATTRIBUTION, ok } from '../../testing/report-fixtures';
import { Reports } from './reports';
// case:
{
  key: '/insights/reports', providers: [ReportsStore], component: Reports,
  load: (injector) => injector.get(ReportsStore).resolveTab('attribution'),
  respond: respondWith({ '/api/v1/reports/expectancy-attribution': ok(ATTRIBUTION) }),
}
```

`frontend/src/app/workspaces/research/research.memory.spec.ts` — `convertToParamMap` from `@angular/router`; `beforeAll(() => installDialogPolyfill());` as for Calendar (the row drawer is a `<dialog>`):

```ts
import { ResearchStore, filtersFromParams } from '../../stores/research.store';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { Research } from './research';

const REGISTRY = [{
  strategy: 'RSI', status: 'VALIDATED', n: 80, win_rate: 55, expectancy_r: 0.21, window: '2024-01..2025-06',
  run_date: '2026-08-01', live_n: 12, live_wr: 50, delta_vs_oos: -5, decayed: false, evidence_decay: 'fresh',
  gate_description: null, win_rate_series: [],
}];
// case:
{
  key: '/insights/research', providers: [ResearchStore], component: Research,
  load: (injector) => {
    const store = injector.get(ResearchStore);
    store.hydrate(filtersFromParams(convertToParamMap({})));
    return store.ensureLoaded();
  },
  respond: respondWith({
    '/api/v1/research/ledger': { rows: [], q_family_m: 0, verdicts: [], instruments: [] },
    '/api/v1/analytics/registry': { registry: REGISTRY },
  }),
}
```

`frontend/src/app/workspaces/system/system.memory.spec.ts`:

```ts
import { SystemStore } from '../../stores/system.store';
import { System } from './system';
// case:
{
  key: '/system?tab=logs', providers: [SystemStore], component: System,
  setup: (fixture) => fixture.componentRef.setInput('tab', 'logs'),
  load: (injector) => injector.get(SystemStore).resolveTab('logs'),
  respond: respondWith({ '/api/v1/system/logs': { source: 'bot', lines: 500, path: 'logs/bot.log', content: 'started' } }),
}
```

`frontend/src/app/workspaces/trades/trade-detail.memory.spec.ts`:

```ts
import { ChartStore } from '../../stores/chart.store';
import { TradeDetailStore } from '../../stores/trade-detail.store';
import { TradeDetail } from './trade-detail';

const ID = 'ffffffffffffffff';
const TRADE = {
  id: ID, origin: 'plan', status: 'ACTIVE', ticker: 'AAPL', direction: 'bullish', strategy: 'RSI Divergence',
  horizon: '4w', tier: 'A', badge: 'VALIDATED', confidence_level: 4, confidence_score: 78, quality_score: 80,
  entry: 100, stop_loss: 95, target: 110, target2: 118, risk_reward: 2, shares: 10, open_shares: 10,
  position_value: 1000, current_price: 105, current_price_stale: false, exit_price: null, realized_pnl_amount: null,
  pnl_pct: 5, r_multiple: null, held_hours: 30, opened_at: '2026-11-25T14:05:00Z', closed_at: null, has_note: false,
  progress_pct: 66, entry_pct: 33, progress_band: 'toward_target', blink_seconds: null, status_label: 'Moving toward target',
  detail: {
    trade_id: ID, note: null, created_at: '2026-11-25T09:30:00Z', plan_source: 'scan', entry_type: 'stop',
    trigger_price: 101.5, tp1_fraction: 0.5, breakeven_trigger_fraction: 0.6,
    explanation: 'Price reclaimed the 50-day after a three-week base.',
    confirmed_by: [{ strategy: 'VWAP', horizon_key: '2w' }], target_sources: ['Fib 1.618'], stop_sources: ['Swing low'],
    target2_sources: [], confidence_breakdown: {}, quality_breakdown: [['Badge', 15]],
    status_history: [{ status: 'ACTIVE', reason: 'trigger filled', at: '2026-11-25T14:05:00Z' }],
    legs: [], legs_realized: [], sizing_mode: 'risk_pct', working_stop: 99,
  },
};
// case:
{
  key: `/trades/${ID}`, staleOn: (event) => event === 'trades' || event === 'journal',
  providers: [TradeDetailStore, ChartStore], component: TradeDetail,
  setup: (fixture) => {
    fixture.componentRef.setInput('id', ID);
    fixture.componentRef.setInput('tab', 'why');
  },
  load: (injector) => {
    const store = injector.get(TradeDetailStore);
    store.setId(ID, false);
    return store.resolve();
  },
  respond: respondWith({ [`/api/v1/trades/${ID}`]: TRADE }),
}
```

`frontend/src/app/workspaces/versions/versions.memory.spec.ts`:

```ts
import { VersionsStore } from '../../stores/versions.store';
import { Versions } from './versions';

const HISTORY = {
  generated_at: '2026-11-26 07:00:00 UTC', basis: 'Versions observed together in VERSION.json.',
  live: { ui: '1.2.0', bot: '1.1.2' }, stale: false, components: ['ui', 'bot'], current: { ui: '1.2.0', bot: '1.1.2' },
  releases: [
    { date: '2026-07-01', last_seen: '2026-07-04', commit: 'a1', subject: 'first', versions: { ui: '1.0.0', bot: '1.0.0' }, changed: ['ui', 'bot'] },
    { date: '2026-07-05', last_seen: '2026-07-31', commit: 'a2', subject: 'ui bumps', versions: { ui: '1.2.0', bot: '1.1.2' }, changed: ['ui', 'bot'] },
  ],
};
// case:
{
  key: '/versions', staleOn: (event) => event === 'bot', providers: [VersionsStore], component: Versions,
  load: (injector) => injector.get(VersionsStore).resolve(),
  respond: respondWith({ '/api/v1/versions': HISTORY }),
}
```

`frontend/src/app/workspaces/watchlist/ticker-detail.memory.spec.ts` — `Component, input` from `@angular/core`; in `beforeEach`, after `configureTestingModule`, swap the canvas chart for a stub exactly as `ticker-detail.spec.ts` does: `TestBed.overrideComponent(TickerDetail, { remove: { imports: [TradeChart] }, add: { imports: [ChartStub] } });`

```ts
import { ChartStore } from '../../stores/chart.store';
import { TradesStore } from '../../stores/trades.store';
import { TradeChart } from '../../ui/chart/trade-chart';
import { TICKER_TRADES_CAP, TickerDetail } from './ticker-detail';

@Component({ selector: 'sb-trade-chart', template: '' })
class ChartStub { readonly data = input<unknown>(null); }
// case:
{
  key: '/watchlist/AAPL', staleOn: (event) => event === 'scan' || event === 'trades' || event === 'watchlist',
  providers: [TradesStore, ChartStore], component: TickerDetail,
  setup: (fixture) => fixture.componentRef.setInput('symbol', 'AAPL'),
  load: (injector) => {
    const store = injector.get(TradesStore);
    store.setQuery({ ticker: 'AAPL', sort: '-opened_at', page: 1, per_page: TICKER_TRADES_CAP }, false);
    return store.resolve();
  },
  respond: respondWith({ '/api/v1/trades': { items: [], total: 0, page: 1, per_page: TICKER_TRADES_CAP } }),
}
```

`frontend/src/app/workspaces/watchlist/watchlist.memory.spec.ts`:

```ts
import { WatchlistStore } from '../../stores/watchlist.store';
import { Watchlist } from './watchlist';

const TICKER = {
  symbol: 'AAPL', company_name: 'Apple Inc.', open_trades: 1, closed_trades: 3,
  next_earnings_date: '2026-12-01', next_earnings_datetime: null, price: 190, as_of: '2026-11-26T14:59:00Z',
  change_1d_pct: 0.5, change_1w_pct: 1.2, change_1m_pct: 2.4, spark: [],
  signal: { state: 'none', score: null, horizon: null, strategy: null },
};
// case:
{
  key: '/watchlist', staleOn: (event) => event === 'watchlist', providers: [WatchlistStore], component: Watchlist,
  load: (injector) => injector.get(WatchlistStore).resolve(),
  respond: respondWith({ '/api/v1/watchlist/tickers': { tickers: [TICKER] } }),
}
```

(`next_earnings_date` is set so the store's earnings follow-up never fires a second, unremembered read.)

- [ ] **Step 2: Run each spec**

Run, one at a time (each must PASS):

```
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/calendar/calendar.memory.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/guide/guide.memory.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/plans/plan-detail.memory.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/reports/reports.memory.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/research/research.memory.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/system/system.memory.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/trades/trade-detail.memory.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/versions/versions.memory.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/watchlist/ticker-detail.memory.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/watchlist/watchlist.memory.spec.ts
```

These goldens are written before they run, so expect fixture-side fixes; the rules from V249-15 Step 4 apply. A body field the template dereferences unguarded (`TypeError` in the fresh visit too) is copied from the same-named fixture in the page's own `*.spec.ts`; a stub the page spec installs (a chart, a viewport) is installed the same way here. A `memory` ≠ `fresh` difference is never fixed in the spec: it is a page-memory finding — stop and report it with the first differing element.

- [ ] **Step 3: Lint and commit**

Run: `npm --prefix frontend run lint`
Expected: no errors.

```bash
git add frontend/src/app/workspaces/calendar/calendar.memory.spec.ts frontend/src/app/workspaces/guide/guide.memory.spec.ts frontend/src/app/workspaces/plans/plan-detail.memory.spec.ts frontend/src/app/workspaces/reports/reports.memory.spec.ts frontend/src/app/workspaces/research/research.memory.spec.ts frontend/src/app/workspaces/system/system.memory.spec.ts frontend/src/app/workspaces/trades/trade-detail.memory.spec.ts frontend/src/app/workspaces/versions/versions.memory.spec.ts frontend/src/app/workspaces/watchlist/ticker-detail.memory.spec.ts frontend/src/app/workspaces/watchlist/watchlist.memory.spec.ts
git commit -m "test(ui): v249 goldens -- every remaining resolver workspace renders identically from page memory"
```

### Task V249-17: Background swap preserves pager page, filters, expanded rows and scroll (Trades, Dashboard positions, Analytics Tuning) + the Analytics golden

**Model:** sonnet — three harness specs acting on pages that exist; a store or page fix only if one of them finds a reset.

**Files:**
- Create: `frontend/src/app/workspaces/trades/trades.swap.spec.ts`, `frontend/src/app/workspaces/dashboard/dashboard.swap.spec.ts`, `frontend/src/app/workspaces/analytics/analytics.swap.spec.ts`
- Create: `frontend/src/app/workspaces/analytics/analytics.memory.spec.ts` (the Analytics golden, moved here from V249-15 to keep that task under 20 KB)
- Modify (only if a swap test finds a reset, Step 3): the matching store (`trades.store.ts`, `dashboard.store.ts`, `analytics.store.ts`) or page file

**Interfaces:**
- Consumes (V249-15): `renderFreshThenFromMemory(c)`, `expectSameFromMemory(c)`, `goldenProviders(extra?)`, `respondWith(bodies)`, `PageGoldenCase.onMemory(fixture, backend)` (memory visit, after its capture, background requests still open) and `afterSwap(fixture, backend)` (after the background answer rendered). (V249-5b/7): `PageMemoryService.served()` is null once the background load of a served page settled cleanly — the proof each test uses that the swap really landed. Existing: `PositionsTable` (`active` signal, private `page` signal, `choose(id)`, `goToPage(n)`), `TuningTab.proposalsPage` (`page()`, `setPage(n)`, cards `.proposal` tracked by `filename`), `sb-data-table` row toggle `button.detail-toggle[aria-expanded]` with rows tracked by `rowKey`.
- Produces: none.

Spec § 7: "A background swap preserves pager page, filters, expanded rows and scroll position; one test per paged workspace." Pager and filters on Trades live in the URL (every control navigates), so they are part of the page key and the swap must leave the store's query alone; Dashboard positions and Analytics Tuning keep their pager in component state, which a swap must not rebuild. Scroll is kept by keeping the DOM: each test asserts the row or card element is the **same node** after the swap, and Trades also asserts nothing called `window.scrollTo`.

- [ ] **Step 1: Write the swap tests and the Analytics golden**

Create `frontend/src/app/workspaces/trades/trades.swap.spec.ts`:

```ts
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { PageMemoryService } from '../../routing/page-memory.service';
import { TradesStore } from '../../stores/trades.store';
import { goldenProviders, renderFreshThenFromMemory, respondWith } from '../../testing/page-memory-golden';
import { Trades } from './trades';

const QUERY = { page: 2, per_page: 10, ticker: 'AAPL' };
const ROW = {
  id: 't11', origin: 'plan', status: 'CLOSED', ticker: 'AAPL', direction: 'bullish', strategy: 'VWAP',
  horizon: '2w', tier: 'A', badge: 'VALIDATED', confidence_level: 4, confidence_score: 78, quality_score: 80,
  entry: 100, stop_loss: 95, target: 110, target2: null, banked_fraction: null, banked_exit_price: null,
  banked_r: null, risk_reward: 2, shares: 5, open_shares: null, position_value: null, current_price: null,
  current_price_stale: false, exit_price: 110, realized_pnl_amount: 50, pnl_pct: 10, r_multiple: 2,
  held_hours: 30, opened_at: '2026-11-20T14:00:00Z', closed_at: '2026-11-21T20:00:00Z', has_note: false, today: false,
  created_at: '2026-11-20T13:00:00Z', trigger_price: null, follow_score: null, progress_pct: null, entry_pct: null,
  progress_band: null, blink_seconds: null, status_label: 'CLOSED', target_is_banked_tp1: false,
  stop_kind: 'risk', bar_kind: 'none', floor_r: null, price_r: null, headroom_r: null,
  distance_to_trigger_r: null, bars_to_expiry: null, leg_index: 0, leg_total: 1,
};

describe('Trades background swap keeps what the partner was doing (v249 § 7)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    TestBed.configureTestingModule({ providers: goldenProviders() });
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('keeps the page, the filter, the expanded row and the row nodes through the swap', async () => {
    let row: Element | null = null;
    let scrollTo: ReturnType<typeof vi.spyOn> | null = null;
    await renderFreshThenFromMemory({
      key: '/trades?page=2&ticker=AAPL', staleOn: (event) => event === 'trades', providers: [TradesStore], component: Trades,
      load: (injector) => {
        const store = injector.get(TradesStore);
        store.setQuery(QUERY, false);
        return store.resolve();
      },
      respond: respondWith({ '/api/v1/trades': { items: [ROW, { ...ROW, id: 't12' }], total: 12, page: 2, per_page: 10 } }),
      onMemory: (fixture) => {
        const el = fixture.nativeElement as HTMLElement;
        row = el.querySelector('tbody tr.row');
        el.querySelector<HTMLButtonElement>('button.detail-toggle')!.click();
        fixture.detectChanges();
        expect(el.querySelector('button.detail-toggle')!.getAttribute('aria-expanded')).toBe('true');
        scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => undefined);
      },
      afterSwap: (fixture) => {
        const el = fixture.nativeElement as HTMLElement;
        const store = fixture.componentRef.injector.get(TradesStore);
        expect(TestBed.inject(PageMemoryService).served()).toBeNull();
        expect(store.loading()).toBe(false);
        expect(store.query()).toEqual(QUERY);
        expect(store.data()?.page).toBe(2);
        expect(row).not.toBeNull();
        expect(el.querySelector('tbody tr.row')).toBe(row);
        expect(el.querySelector('button.detail-toggle')!.getAttribute('aria-expanded')).toBe('true');
        expect(scrollTo).not.toHaveBeenCalled();
      },
    });
  });
});
```

Create `frontend/src/app/workspaces/dashboard/dashboard.swap.spec.ts`:

```ts
import { HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { PageMemoryService } from '../../routing/page-memory.service';
import { DASHBOARD_PAGE_KEY, DASHBOARD_STALE_ON, DashboardStore } from '../../stores/dashboard.store';
import { EquityCandlesStore } from '../../stores/equity-candles.store';
import { equityCandlesStoreStub } from '../../testing/equity-candles-store.stub';
import { goldenProviders, renderFreshThenFromMemory, respondWith } from '../../testing/page-memory-golden';
import { Dashboard } from './dashboard';
import { PositionsTable } from './positions-table';

/** The table's own state, reached past `protected`/`private` the way a user reaches it. */
interface TableState { active(): string; page(): number; choose(id: string): void; goToPage(page: number): void; }

const DASHBOARD = {
  account_balance: 10000, open_pnl_pct: 1.2, open_pnl_amount: 120,
  heat_enforced_pct: 3, risk_of_loss_pct: 1, risk_of_loss_amount: 100, risk_cap_pct: 20,
  open_trades: 2, avg_confidence: 3.5, win_rate: 55, expectancy_r: 0.2,
  equity_30d: { points: [] }, position_premium: {}, lifecycle: {}, scope: 'all',
};
const PAGE = (page: number) => ({ items: [], total: 30, page, per_page: 10 });

describe('Dashboard background swap keeps the positions table as it was (v249 § 7)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    TestBed.configureTestingModule({
      providers: goldenProviders([{ provide: EquityCandlesStore, useValue: equityCandlesStoreStub(null) }]),
    });
  });
  afterEach(() => vi.useRealTimers());

  it('keeps the chosen tab, its page and the table instance', async () => {
    let table: TableState | null = null;
    const answerTrades = (backend: HttpTestingController, page: number) =>
      backend.match((req) => req.url === '/api/v1/trades').forEach((req) => req.flush(PAGE(page)));
    await renderFreshThenFromMemory({
      key: DASHBOARD_PAGE_KEY, staleOn: DASHBOARD_STALE_ON, providers: [DashboardStore], component: Dashboard,
      respond: respondWith({ '/api/v1/dashboard': DASHBOARD, '/api/v1/trades': PAGE(1) }),
      onMemory: (fixture, backend) => {
        table = fixture.debugElement.query(By.directive(PositionsTable)).componentInstance as TableState;
        table.choose('CLOSED');
        fixture.detectChanges();
        answerTrades(backend, 1);
        table.goToPage(2);
        fixture.detectChanges();
        answerTrades(backend, 2);
        fixture.detectChanges();
      },
      afterSwap: (fixture) => {
        expect(TestBed.inject(PageMemoryService).served()).toBeNull();
        expect(fixture.debugElement.query(By.directive(PositionsTable)).componentInstance).toBe(table);
        expect(table!.active()).toBe('CLOSED');
        expect(table!.page()).toBe(2);
      },
    });
  });
});
```

Create `frontend/src/app/workspaces/analytics/analytics.swap.spec.ts`:

```ts
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { PageMemoryService } from '../../routing/page-memory.service';
import { AnalyticsStore } from '../../stores/analytics.store';
import { goldenProviders, renderFreshThenFromMemory, respondWith } from '../../testing/page-memory-golden';
import { Analytics } from './analytics';
import { TuningTab } from './tabs/tuning';

interface PagerState { proposalsPage: { page(): number; setPage(page: number): void }; }

const proposal = (n: number) => ({
  filename: `rsi-${n}.json`, strategy: 'RSI', created_at: '2026-11-01T12:00:00Z', job_id: `job-${n}`,
  proposed_params: { rsi_period: 21 }, current_params: { rsi_period: 14 },
  train_stats: { n_eval: 40, win_rate: 82, expectancy_r: 0.3 },
});
// 12 proposals: two pages at either default (10 on desktop, 5 compact).
const PROPOSALS = { proposals: Array.from({ length: 12 }, (_, i) => proposal(i + 1)) };
const STRATEGIES = { strategies: [], registry_scope: 'all-time', contribution: [], cumulative: {}, scope: {}, n: 0 };

describe('Analytics Tuning background swap keeps the proposals page (v249 § 7)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    TestBed.configureTestingModule({ providers: goldenProviders() });
  });
  afterEach(() => vi.useRealTimers());

  it('keeps page 2 and its card nodes through the swap', async () => {
    let card: Element | null = null;
    const pager = (fixture: ComponentFixture<unknown>) =>
      fixture.debugElement.query(By.directive(TuningTab)).componentInstance as PagerState;
    await renderFreshThenFromMemory({
      key: '/insights/analytics?tab=tuning', staleOn: (event) => event === 'jobs',
      providers: [AnalyticsStore], component: Analytics,
      load: (injector) => injector.get(AnalyticsStore).resolveTab('tuning'),
      respond: respondWith({
        '/api/v1/jobs': { jobs: [] },
        '/api/v1/analytics/tuning/proposals': PROPOSALS,
        '/api/v1/analytics/strategies': STRATEGIES,
      }),
      onMemory: (fixture) => {
        pager(fixture).proposalsPage.setPage(2);
        fixture.detectChanges();
        card = (fixture.nativeElement as HTMLElement).querySelector('sb-tuning-tab .proposal');
      },
      afterSwap: (fixture) => {
        expect(TestBed.inject(PageMemoryService).served()).toBeNull();
        expect(pager(fixture).proposalsPage.page()).toBe(2);
        expect(card).not.toBeNull();
        expect((fixture.nativeElement as HTMLElement).querySelector('sb-tuning-tab .proposal')).toBe(card);
      },
    });
  });
});
```

Create `frontend/src/app/workspaces/analytics/analytics.memory.spec.ts`:

```ts
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, it, vi } from 'vitest';

import { AnalyticsStore } from '../../stores/analytics.store';
import { expectSameFromMemory, goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { Analytics } from './analytics';

const PERFORMANCE = {
  totals: { total: 40, open: 6, closed: 34 },
  relocated: { wins: 21, losses: 13, avg_realized_pct: 1.84, best_trade_pct: 12.5, worst_trade_pct: -6.1, avg_holding_days: 9.2 },
  win_rate: 61.8, win_rate_n: 34, expectancy_r: 0.42, expectancy_n: 34, by_confidence: {},
  range: { from: null, to: null, span_years: 2.5, n: 34 },
  derived: { avg_win_pct: 4.2, avg_loss_pct: -2.1, total_return_pct: 18.4, annualised_return_pct: 7.1, calmar: 1.3,
    volatility_ann_pct: 22.6, trades_per_month: 1.1, pct_in_market: 44.5, sharpe_ann: 0.94, sortino_ann: null,
    win_rate: 61.8, expectancy_r: 0.42 },
  distributions: { returns: [{ lo: -6.1, hi: 4.1, count: 13 }], r_multiples: [{ lo: -1.0, hi: 2.4, count: 34 }] },
};

describe('Analytics from page memory renders identically (v249 § 1)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    TestBed.configureTestingModule({ providers: goldenProviders() });
  });
  afterEach(() => vi.useRealTimers());

  it('Overview replays its performance read (page entry and shared read) into the same render', async () => {
    await expectSameFromMemory({
      key: '/insights/analytics?tab=overview', staleOn: (event) => event === 'analytics',
      providers: [AnalyticsStore], component: Analytics,
      load: (injector) => injector.get(AnalyticsStore).resolveTab('overview'),
      respond: respondWith({ '/api/v1/analytics/performance': PERFORMANCE }),
    });
  });
});
```

- [ ] **Step 2: Run them**

Run, one at a time:

```
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/trades/trades.swap.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/dashboard/dashboard.swap.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/analytics.swap.spec.ts
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/analytics/analytics.memory.spec.ts
```

Expected: PASS. `asyncInputs` (`F/ui/async.ts:295`) already keeps content on screen while a refresh with data on screen is loading, and the three pagers keep their state in signals nothing in the swap writes, so no production change is expected.

- [ ] **Step 3: Only if a swap test fails — fix the reset, not the test**

A failing `toBe(row)` / `toBe(card)` / `toBe(table)` means the swap rebuilt the subtree; a failing `page()`/`active()`/`query()` means something wrote that state. Find the writer with `git grep -n "page.set(1)\|setPage(1)\|patchState(store, { query" -- frontend/src/app/workspaces/<page> frontend/src/app/stores/<store>.store.ts` and keep it from firing when the swap's inputs are equal to what is on screen (compare before writing, or key the effect on a `computed` with value equality); never loosen the assertion. Re-run the failing spec and its page's existing spec (`trades.spec.ts`, `dashboard.spec.ts` / `positions-table.spec.ts`, `tabs/tuning.spec.ts`).

- [ ] **Step 4: Lint and commit**

Run: `npm --prefix frontend run lint`
Expected: no errors.

```bash
git add frontend/src/app/workspaces/trades/trades.swap.spec.ts frontend/src/app/workspaces/dashboard/dashboard.swap.spec.ts frontend/src/app/workspaces/analytics/analytics.swap.spec.ts frontend/src/app/workspaces/analytics/analytics.memory.spec.ts
git commit -m "test(ui): v249 background swap keeps pager, filters, expanded rows and nodes; analytics golden"
```

(If Step 3 changed a store or page file, commit it separately first: `fix(ui): v249 <page> background swap no longer resets <state>`.)

