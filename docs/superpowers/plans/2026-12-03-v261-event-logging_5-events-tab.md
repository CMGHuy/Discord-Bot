# v261 — Event logging, part 5: System › Events tab and the production check

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v261-event-logging-design.md](../specs/2026-12-02-v261-event-logging-design.md) (§ Reader "UI: System › Events tab", § Error handling, § Testing, § Rollout, § Results)

Global constraints, contracts, parallelisation and the task ledger live in the
index: [2026-12-03-v261-event-logging_0-index.md](2026-12-03-v261-event-logging_0-index.md).
This part turns the `GET /api/v1/system/events/summary` payload (V261-18) into
a System tab: types and the store slice first (V261-20), the radiogroup mode of
the shared segmented control (V261-21), the four cards with their loading /
empty / error / partial states (V261-22), the Top errors table and the
responsive grid with its layout audit (V261-23), and finally the after-release
production check that fills the spec's `## Results` (V261-24).

**Frontend verification** is the narrow run from `frontend/`:
`npx vitest run <spec path>`; the layout-audit library tests run with
`node --test scripts/layout-audit-lib.test.mjs`. No task runs the full suite.

## Review Focus

1. **A fast range flip** (1d → 10d → 1d before the 10-day read answers): the
   late 10-day response must not overwrite the 1-day one — V261-20 pins it
   with a sequence guard test.
2. **A summary whose every file failed** (`files: []`, `files_failed`
   non-empty): that is not "No events" — cards show n/a and the partial
   footer names the unreadable files (V261-22 test).
3. **A hand-edited `?range=7` or `?range=abc`**: falls back to 1d, never a
   400 from the route (V261-20 `eventRangeFrom` tests).
4. **Zero calls for a provider row / zero quotes served**: error share and
   source share read "n/a", never `NaN%` or `0%` (V261-22 helper tests).
5. **A 120-character logger name at 390 px**: wraps inside the compact row,
   no sideways scroll (V261-23 CSS test plus the layout audit).

---

# Phase 1 — Data path and control

### Task V261-20: Events data path and tab wiring (types, client, store, shell, `?range=`)

**Model:** sonnet — five frontend files across the model, client, store and shell layers, each following an existing pattern, plus one stale-response guard.

**Files:**
- Modify: `frontend/src/app/api/models.ts` — new block after `SystemHealth` (~l.2010)
- Modify: `frontend/src/app/api/api-client.ts` — `eventsSummary` after `systemHealth` (~l.596)
- Modify: `frontend/src/app/stores/system.store.ts` — `SYSTEM_TABS` (l.35), range helpers beside `systemTabFrom` (l.48), slice + initial state, `resolveTab` map (l.565), `loadEvents`
- Modify: `frontend/src/app/stores/system.store.spec.ts`
- Modify: `frontend/src/app/workspaces/system/system.ts` — `TABS` (l.24), `TAB_ACTION` (l.37), `@switch` (l.139), `range`, `goToRange`
- Modify: `frontend/src/app/workspaces/system/system.spec.ts`
- Create: `frontend/src/app/workspaces/system/events-tab.ts` (stub; V261-22 fills it)

**Interfaces:**
- Consumes: `GET /api/v1/system/events/summary?days=1|5|10` (V261-18) → the index-contract dict; bad `days` → 400; summariser failure → 500 `{"error": {"code": "unavailable", "message": "Could not read the event files"}}`. `LogSource` already includes `'refresher'` (V261-19 edited the same store file — rebase on it).
- Produces (index `## Contracts`, final):
  - `models.ts`: `EventProviderRow`, `EventRateLimitRow`, `EventBudgetRow`, `EventLatencyStat`, `EventErrorRow`, `EventsSummary` (shapes below).
  - `api-client.ts`: `eventsSummary(days: EventRange): Observable<EventsSummary>`.
  - `system.store.ts`: `EVENT_RANGES = [1, 5, 10] as const`; `type EventRange = (typeof EVENT_RANGES)[number]`; `eventRangeFrom(raw: string | null | undefined): EventRange`; `interface EventsState { status: 'idle' | 'loading' | 'ok' | 'error'; data: EventsSummary | null; error: string | null }`; store state key `eventsState: EventsState` (so `store.eventsState()` is the signal); method `loadEvents(range: EventRange): void`; `SYSTEM_TABS = ['scan', 'providers', 'events', 'settings', 'logs', 'users']`.
  - `system.ts`: `range = computed<EventRange>(...)` from the `?range=` query param, `goToRange(range: EventRange): void`.
  - `events-tab.ts`: `EventsTab`, `selector: 'sb-events-tab'`, `range = input.required<EventRange>()`, `rangeChange = output<EventRange>()`.

**Models** (`models.ts`, one `/* -- system: event-file summary (v261) -- */` block; every percentile is `number | null` because no data is not zero):

```ts
export interface EventProviderRow {
  provider: string; kind: string; calls: number;
  latency_ms_p50: number | null; latency_ms_p95: number | null;
  /** Outcome → count; only outcomes that occurred are present. */
  outcomes: Partial<Record<'ok' | 'empty' | 'error' | 'timeout' | 'ratelimited', number>>;
}
export interface EventRateLimitRow { service: string; endpoint: string; hits: number; }
export interface EventBudgetRow { operation: string; count: number; }
export interface EventLatencyStat { n: number; p50: number | null; p90: number | null; }
export interface EventErrorRow {
  exc_type: string; logger: string; message: string; count: number;
  first_seen: string | null; last_seen: string | null;
}
export interface EventsSummary {
  /** NY trading dates read, newest first. */
  files: string[];
  files_failed: string[];
  lines_skipped: number;
  providers: EventProviderRow[];
  ratelimits: EventRateLimitRow[];
  budget_failed_open: EventBudgetRow[];
  freshness: { scans: number; age_s_p50: number | null; age_s_p95: number | null;
               by_source: Record<string, number>; missing: number };
  scan: { scans: number; duration_s_p50: number | null; duration_s_p90: number | null;
          phases: { phase: string; p50: number | null; p90: number | null }[] };
  latency: { signal_to_post_s: EventLatencyStat; touch_to_detect_s: EventLatencyStat };
  errors: EventErrorRow[];
}
```

- [ ] **Step 1: Write the failing store tests** — in `frontend/src/app/stores/system.store.spec.ts` change the order assertion of `describe('System tabs (v195 §5.1, correction 4)')` to the new bar, import `EVENT_RANGES, eventRangeFrom` beside `SYSTEM_TABS` and `EventsSummary` from `../api/models`, and append (`routeFor`, `refreshOnSystem` and `FakeEventStream` already exist in this file):

```ts
const EVENTS_EMPTY: EventsSummary = {
  files: [], files_failed: [], lines_skipped: 0, providers: [], ratelimits: [],
  budget_failed_open: [],
  freshness: { scans: 0, age_s_p50: null, age_s_p95: null, by_source: {}, missing: 0 },
  scan: { scans: 0, duration_s_p50: null, duration_s_p90: null, phases: [] },
  latency: { signal_to_post_s: { n: 0, p50: null, p90: null },
             touch_to_detect_s: { n: 0, p50: null, p90: null } },
  errors: [],
};

describe('System › Events range (v261)', () => {
  it('offers 1, 5 and 10 days', () => {
    expect([...EVENT_RANGES]).toEqual([1, 5, 10]);
  });

  it('reads 5 and 10 from ?range= and falls back to 1 for anything else', () => {
    expect(eventRangeFrom('5')).toBe(5);
    expect(eventRangeFrom('10')).toBe(10);
    expect(eventRangeFrom('1')).toBe(1);
    for (const raw of [null, undefined, '', '7', 'abc', '05', '5.0', '-5']) {
      expect(eventRangeFrom(raw), String(raw)).toBe(1);
    }
  });

  it('places Events after Providers and never refreshes it on an event', () => {
    expect([...SYSTEM_TABS]).toEqual(['scan', 'providers', 'events', 'settings', 'logs', 'users']);
    for (const event of ['scan', 'bot', 'settings']) {
      expect(refreshOnSystem(event, routeFor('events'))).toBe(false);
    }
  });
});

describe('SystemStore events summary (v261)', () => {
  let store: InstanceType<typeof SystemStore>;
  let backend: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor])),
        provideHttpClientTesting(),
        { provide: EventStream, useValue: new FakeEventStream() },
        SystemStore,
      ],
    });
    store = TestBed.inject(SystemStore);
    backend = TestBed.inject(HttpTestingController);
  });

  const summaryReq = (days: string) => backend.expectOne(
    (r) => r.url === '/api/v1/system/events/summary' && r.params.get('days') === days);

  it('starts idle and resolves the Events tab without a request', () => {
    expect(store.eventsState()).toEqual({ status: 'idle', data: null, error: null });
    store.resolveTab('events').subscribe();
    backend.expectNone((r) => r.url === '/api/v1/system/events/summary');
  });

  it('loads the chosen range and holds the summary', () => {
    store.loadEvents(5);
    expect(store.eventsState().status).toBe('loading');
    summaryReq('5').flush({ ...EVENTS_EMPTY, files: ['2026-12-03'] });
    expect(store.eventsState()).toEqual({
      status: 'ok', data: { ...EVENTS_EMPTY, files: ['2026-12-03'] }, error: null,
    });
  });

  it('keeps the short server message on a failed read', () => {
    store.loadEvents(1);
    summaryReq('1').flush(
      { error: { code: 'unavailable', message: 'Could not read the event files' } },
      { status: 500, statusText: 'Internal Server Error' },
    );
    expect(store.eventsState()).toEqual({
      status: 'error', data: null, error: 'Could not read the event files',
    });
  });

  it('ignores an older range that answers after a newer one', () => {
    store.loadEvents(10);
    store.loadEvents(1);
    const slow = summaryReq('10');
    summaryReq('1').flush({ ...EVENTS_EMPTY, files: ['2026-12-03'] });
    slow.flush({ ...EVENTS_EMPTY, files: ['2026-12-03', '2026-12-02'] });
    expect(store.eventsState().data!.files).toEqual(['2026-12-03']);
    expect(store.eventsState().status).toBe('ok');
  });

  it('ignores an older range that fails after a newer one answered', () => {
    store.loadEvents(10);
    store.loadEvents(5);
    const slow = summaryReq('10');
    summaryReq('5').flush(EVENTS_EMPTY);
    slow.flush({ error: { code: 'unavailable', message: 'x' } }, { status: 500, statusText: 'x' });
    expect(store.eventsState().status).toBe('ok');
  });
});
```

- [ ] **Step 2: Write the failing shell tests** — in `frontend/src/app/workspaces/system/system.spec.ts`:
  - the first test becomes `'orders the bar Scan, Providers, Events, Settings, Logs, Users'` expecting `['Scan', 'Providers', 'Events', 'Settings', 'Logs', 'Users']`;
  - `'events-tab.ts'` joins the file list of `'keeps every destructive control and its dialog out of the tab bodies'`;
  - `mount(tab?: string, range?: string)` calls `fixture.componentRef.setInput('range', range)` when `range` is defined (before the first `detectChanges`);
  - import `By` from `@angular/platform-browser` and `EventsTab` from `./events-tab`; append to the first `describe`:

```ts
  const eventsTab = (fixture: ComponentFixture<System>) =>
    fixture.debugElement.query(By.directive(EventsTab)).componentInstance as EventsTab;

  it('opens the Events tab from ?tab=events at 1d, with no header command', async () => {
    const { fixture, el } = await mount('events');
    expect(selected(el)).toBe('Events');
    expect(eventsTab(fixture).range()).toBe(1);
    expect(el.querySelectorAll('sb-page header.bar .actions button')).toHaveLength(0);
  });

  it('hands ?range=10 to the Events tab and ignores an unknown range', async () => {
    expect(eventsTab((await mount('events', '10')).fixture).range()).toBe(10);
    expect(eventsTab((await mount('events', '7')).fixture).range()).toBe(1);
  });

  it('writes the range to the URL beside the tab, and drops it for 1d', async () => {
    const { fixture } = await mount('events');
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    eventsTab(fixture).rangeChange.emit(5);
    expect(navigate).toHaveBeenLastCalledWith([], expect.objectContaining({
      queryParams: { range: 5 }, queryParamsHandling: 'merge', replaceUrl: true,
    }));
    eventsTab(fixture).rangeChange.emit(1);
    expect(navigate).toHaveBeenLastCalledWith([], expect.objectContaining({
      queryParams: { range: null },
    }));
  });
```

- [ ] **Step 3: Run both to verify they fail**

Run (from `frontend/`): `npx vitest run src/app/stores/system.store.spec.ts src/app/workspaces/system/system.spec.ts`
Expected: FAIL — `EVENT_RANGES`/`eventRangeFrom` not exported, `./events-tab` not found.

- [ ] **Step 4: Implement**

1. `models.ts`: the block above.
2. `api-client.ts`: `import type { EventRange } from '../stores/system.store';` (type-only, so the store-to-client import cycle is erased at compile time, like the existing `TimeWindow` type import) and `eventsSummary(days: EventRange): Observable<EventsSummary>` — a `GET` of `${this.base}/system/events/summary` with `params: toParams({ days })`; doc line "v261 — the event-file summary behind System → Events. Read-only and never polled: a cold 10-day read is seconds of CPU on the one admin worker."
3. `system.store.ts`:
   - `SYSTEM_TABS` as in Interfaces; its doc comment gains "v261 puts Events after Providers so the two readouts sit together".
   - `EVENT_RANGES`, `EventRange` and `eventRangeFrom` beside `systemTabFrom`. A raw value counts only when `EVENT_RANGES.map(String)` includes it exactly (so `'05'` and `'5.0'` fall back to 1). Doc: "The choice rides in `?range=` and nowhere else (spec § Reader); 1d is the default on every device class."
   - `EventsState` interface; slice key `eventsState: EventsState`, initial `{ status: 'idle', data: null, error: null }`.
   - `resolveTab` map: `events: () => of(undefined), // the tab loads its own range on open (V261-22), never on an event`.
   - `loadEvents(range)` among the returned methods, with a closure counter at the top of `withMethods` (`let eventsSeq = 0;`): increment, patch `{ status: 'loading', data: null, error: null }`, subscribe to `api.eventsSummary(range)`; `next` and `error` patch only while their sequence number is still the latest (`ok` with the data; `error` with `error.message`). Doc: "A late answer for a range the user has already left is dropped: without the guard a slow 10-day read lands over the 1-day one just chosen."
4. `events-tab.ts` stub: `@Component({ selector: 'sb-events-tab', changeDetection: ChangeDetectionStrategy.OnPush, template: '' })` with the two contract members and a one-line doc "System › Events (v261) — filled in V261-22." No `styleUrl` yet (V261-22 adds the stylesheet).
5. `system.ts`:
   - import `EventRange, eventRangeFrom` from the store and `EventsTab`; add `EventsTab` to `imports`.
   - `TABS`: `{ id: 'events', label: 'Events' }` between Providers and Settings; the doc line reads "Scan · Providers · Events · Settings · Logs · Users".
   - `TAB_ACTION`: `events: null, // a readout (v261), like Providers`.
   - `@case ('events') { <sb-events-tab [range]="range()" (rangeChange)="goToRange($event)" /> }` after the providers case.
   - `readonly rangeParam = input<string | undefined>(undefined, { alias: 'range' });` (bound by `withComponentInputBinding`, like `tab`) and `protected readonly range = computed<EventRange>(() => eventRangeFrom(this.rangeParam()));`.
   - `protected goToRange(range: EventRange): void` — `router.navigate([], { queryParams: { range: range === 1 ? null : range }, queryParamsHandling: 'merge', replaceUrl: true })`, the three options `goToTab` uses, for the same reasons. `goToTab` is unchanged.

- [ ] **Step 5: Run to verify they pass, then type-check**

Run (from `frontend/`): `npx vitest run src/app/stores/system.store.spec.ts src/app/workspaces/system/system.spec.ts src/app/workspaces/system/logs-tab.spec.ts`
Expected: PASS, `0 failed`.
Run: `npx tsc -p tsconfig.app.json --noEmit`
Expected: no output (`resolveTab`'s map and `TAB_ACTION` are exhaustive over `SystemTab`).

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/api/models.ts frontend/src/app/api/api-client.ts frontend/src/app/stores/system.store.ts frontend/src/app/stores/system.store.spec.ts frontend/src/app/workspaces/system/system.ts frontend/src/app/workspaces/system/system.spec.ts frontend/src/app/workspaces/system/events-tab.ts
git commit -m "feat(v261): Events tab data path -- summary types, client, store slice, ?range="
```

### Task V261-21: `sb-segmented` radiogroup semantics

**Model:** haiku — one optional input on a shared control and the ARIA attributes it switches, pinned by tests that name every attribute.

**Files:**
- Modify: `frontend/src/app/ui/segmented.ts` (template l.19-27, class l.30-46)
- Modify: `frontend/src/app/ui/segmented.spec.ts` (append a `describe`)

**Interfaces:**
- Consumes: nothing new.
- Produces (index `## Contracts`): `Segmented.semantics = input<'group' | 'radiogroup'>('group')`. With `'radiogroup'` the track is `role="radiogroup"` and each segment `role="radio"` with `aria-checked`; with the default every existing call site renders exactly as today (`role="group"`, `aria-pressed`). V261-22 uses `<sb-segmented semantics="radiogroup" label="Event range" ...>`.

**Why:** the spec asks for "a segmented control with radiogroup semantics and `aria-label="Event range"`, keyboard-operable (arrow keys)". A range is one-of-three, which is a radio group; the existing toggle-button semantics (`aria-pressed`) stay the default because a dozen call sites and their tests rely on them. Keyboard handling (roving tabindex, arrows, Home/End) is already the radio-group pattern and does not change.

- [ ] **Step 1: Write the failing tests** — append to `frontend/src/app/ui/segmented.spec.ts`:

```ts
/* v261: the Events tab's range is one-of-three, so it opts into radio-group
 * semantics. The default stays the toggle-button group every other call site
 * and test relies on. */
const RANGES: SegmentOption[] = [{ value: '1', label: '1d' }, { value: '5', label: '5d' }, { value: '10', label: '10d' }];
@Component({ imports: [Segmented], template: `<sb-segmented semantics="radiogroup" label="Event range" [options]="options" [(value)]="value" />` })
class RadioHost { readonly options = RANGES; readonly value = signal('1'); }

describe('Segmented radiogroup semantics (v261)', () => {
  let fixture: ComponentFixture<RadioHost>;
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(RadioHost);
    fixture.detectChanges();
  });
  const el = () => fixture.nativeElement as HTMLElement;
  const radios = () => [...el().querySelectorAll('button')] as HTMLButtonElement[];
  const track = () => el().querySelector('.track') as HTMLElement;
  const key = (value: string) => { track().dispatchEvent(new KeyboardEvent('keydown', { key: value, bubbles: true })); fixture.detectChanges(); };

  it('names a radiogroup of radios', () => {
    expect(track().getAttribute('role')).toBe('radiogroup');
    expect(track().getAttribute('aria-label')).toBe('Event range');
    expect(radios().map((b) => b.getAttribute('role'))).toEqual(['radio', 'radio', 'radio']);
  });

  it('marks the chosen radio checked and drops aria-pressed', () => {
    expect(radios().map((b) => b.getAttribute('aria-checked'))).toEqual(['true', 'false', 'false']);
    expect(radios().every((b) => !b.hasAttribute('aria-pressed'))).toBe(true);
  });

  it('moves the check, the value and the focus with the arrow keys', () => {
    radios()[0].focus();
    key('ArrowRight');
    expect(fixture.componentInstance.value()).toBe('5');
    expect(radios().map((b) => b.getAttribute('aria-checked'))).toEqual(['false', 'true', 'false']);
    expect(document.activeElement).toBe(radios()[1]);
    key('ArrowLeft');
    key('ArrowLeft');
    expect(fixture.componentInstance.value()).toBe('10');
  });

  it('keeps a single tab stop on the checked radio', () => {
    expect(radios().map((b) => b.tabIndex)).toEqual([0, -1, -1]);
  });
});

describe('Segmented default semantics stay a toggle group (v261)', () => {
  it('keeps role=group and aria-pressed, with no radio roles, when semantics is not set', () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const f = TestBed.createComponent(Host);
    f.detectChanges();
    const root = f.nativeElement as HTMLElement;
    expect(root.querySelector('.track')!.getAttribute('role')).toBe('group');
    const buttons = [...root.querySelectorAll('button')];
    expect(buttons.every((b) => b.hasAttribute('aria-pressed'))).toBe(true);
    expect(buttons.some((b) => b.hasAttribute('role') || b.hasAttribute('aria-checked'))).toBe(false);
  });
});
```

- [ ] **Step 2: Run to verify it fails**

Run (from `frontend/`): `npx vitest run src/app/ui/segmented.spec.ts`
Expected: FAIL — `Can't bind to 'semantics'` / role is `group`.

- [ ] **Step 3: Implement in `frontend/src/app/ui/segmented.ts`**

- `readonly semantics = input<'group' | 'radiogroup'>('group');` and `protected readonly radio = computed(() => this.semantics() === 'radiogroup');`, with a doc line: "v261: `radiogroup` for a one-of-N choice such as a date range -- the track becomes a radiogroup and each segment a radio with `aria-checked`. The default keeps the toggle-button group (`aria-pressed`) every other call site uses."
- Template: the track's `role="group"` becomes `[attr.role]="semantics()"`; each button gains `[attr.role]="radio() ? 'radio' : null"` and `[attr.aria-checked]="radio() ? option.value === value() : null"`, and its `[attr.aria-pressed]` becomes `radio() ? null : option.value === value()`. Nothing else in the template, the keyboard handler or the stylesheet changes.
- Extend the class doc comment's first paragraph with one sentence naming the `semantics` input.

- [ ] **Step 4: Run to verify it passes**

Run (from `frontend/`): `npx vitest run src/app/ui/segmented.spec.ts`
Expected: PASS, every existing `Segmented` test unchanged and green.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/segmented.ts frontend/src/app/ui/segmented.spec.ts
git commit -m "feat(v261): sb-segmented gains an opt-in radiogroup semantics"
```

# Phase 2 — The Events tab

### Task V261-22: Events tab: range control, four cards, loading / empty / error / partial

**Model:** sonnet — one new component over a fixed payload: four cards, four states and pure display helpers.

**Files:**
- Modify: `frontend/src/app/workspaces/system/events-tab.ts` (the V261-20 stub)
- Create: `frontend/src/app/workspaces/system/events-tab.component.scss`
- Create: `frontend/src/app/workspaces/system/events-tab.spec.ts`

**Interfaces:**
- Consumes: `eventsState`, `loadEvents`, `EventRange`, `eventRangeFrom`, `EVENT_RANGES`, the `Event*` types (V261-20); `Segmented` `semantics="radiogroup"` (V261-21); `Panel` (`ui/layout.ts`), `PanelError` (`ui/panel-error.ts`, `[message]`, `(retry)`), `Button` (`ui/button.ts`), `num`/`share` (`ui/format.ts`).
- Produces: `EventsTab` (selector, `range`, `rangeChange` unchanged from V261-20) and these exported pure helpers, each pinned by a test:
  - `RATELIMIT_SERVICES = ['alpaca', 'yfinance', 'discord'] as const`
  - `errorShare(row: EventProviderRow): number | null` — `(error + timeout + ratelimited) / calls * 100`; `null` when `calls` is 0. `empty` is an answer, not an error.
  - `sourceShares(bySource: Record<string, number>): { source: string; pct: number }[]` — each source's share of the summed counts, in the payload's order; `[]` when the sum is 0.
  - `serviceHits(rows: EventRateLimitRow[]): { service: string; hits: number }[]` — hits summed per service; the three known services always listed in `RATELIMIT_SERVICES` order (0 when absent), any other service after them in first-seen order.
  - `partialText(summary: EventsSummary): string | null` — `"<N> file(s) read · <M> line(s) skipped · <K> file(s) unreadable"` when `lines_skipped > 0` or `files_failed` is non-empty, else `null`; singular for 1.
  - `isEmptySummary(summary: EventsSummary): boolean` — no file read and none failed.
  - `EVENTS_SINCE: string | null = null` and `emptyText(since: string | null): string` — `"No events in this range. Weekends write none. Events start on <since>."`, and with `null` `"... Events start on the day v261 ships."` V261-24 sets `EVENTS_SINCE` to the first event file's date.
  - `figure(value: number | null, unit: string, decimals: number): string | null` — `null` for `null`, else `num(value, decimals)` + `' '` + `unit` (`'ms'`, `'s'`); percentages use `share(value, 1)`.

**Design (spec § Reader, UI):**

- Header row `.controls`: `<sb-segmented semantics="radiogroup" label="Event range" [options]="rangeOptions" [value]="'' + range()" (valueChange)="pick($event)" />` with options `1d`/`5d`/`10d` (values `'1'`, `'5'`, `'10'`), then `<button sb-button type="button" data-action="refresh" [disabled]="loading()" (click)="reload()">Refresh</button>`. `pick` emits `rangeChange` with `eventRangeFrom(value)`; it never loads itself — the URL change comes back as a new `range` input. `.controls` is `display: flex; flex-wrap: wrap; gap`, so on a phone the three-option group takes its full row (its own v246 rule) and Refresh wraps below it.
- Loading on open and on range change: a constructor `effect` reads `range()` and calls `untracked(() => store.loadEvents(range))`; `reload()` calls `store.loadEvents(this.range())`. No timer, no event subscription: the tab never auto-polls.
- States, by `store.eventsState().status`:
  - `idle` / `loading`: `.cards[aria-busy="true"]` holding four `.card.skeleton` blocks, each three `.skeleton-bar` spans (copy the `.skeleton-bar` rule of `ui/async.component.scss`, the opacity pulse `sb-skeleton-pulse`).
  - `error`: `<sb-panel heading="Events"><sb-panel-error [message]="state.error" (retry)="reload()" /></sb-panel>`; nothing else of System changes.
  - `ok` and `isEmptySummary`: `<p class="empty">` with `emptyText(EVENTS_SINCE)`; no cards.
  - `ok` otherwise: `.cards` with the four `sb-panel class="card"` in the order Providers, Rate limits, Freshness, Latency, each with `[attr.data-card]` `providers` / `ratelimits` / `freshness` / `latency`; then, when `partialText` is non-null, `<p class="partial muted">` with it.
- A figure renders as `<span class="num">210 ms</span>` when present and `<span class="na muted">n/a</span>` when `null` (an `ng-template #fig let-v` used through `ngTemplateOutlet`). `.muted` is the global valence class; do not redefine it (`primitives.spec.ts`). Labelled figures are `<dl class="figs">` of `<div class="fig" [attr.data-fig]="key"><dt>Label</dt><dd>…</dd></div>`.
- **Providers**: `<p class="card-sub muted">from event files, {{ range }}d</p>`, then per row `<div class="prov" [attr.data-provider]="provider + ':' + kind"><h3 class="prov-name">alpaca · bars</h3><dl class="figs">` with `calls` (Calls, `num(calls, 0)`), `p50` (p50, ms, 0 dp), `p95` (p95, ms, 0 dp), `errors` (Errors, `share(errorShare, 1)` or n/a). No rows: `<p class="muted">No provider calls in this range.</p>`.
- **Rate limits**: one `.fig` per `serviceHits` row, `data-fig` = service; hits > 0 → `<span class="num">3</span>`; 0 → `<span class="calm muted">none</span>`.
- **Freshness**: `age-p50` and `age-p95` (Quote age p50/p95, s, 1 dp); one `.fig` per `sourceShares` row (`data-fig="share-<source>"`, label the source, value `share(pct, 1)`), or a single `share` fig with n/a when there are none; `missing` (Missing, `num(missing, 0)`). When `freshness.scans` is 0, every Freshness figure is n/a (no scan, no count).
- **Latency**: `scan-p50`, `scan-p90` (Scan p50/p90, from `scan.duration_s_*`), `post-p50`, `post-p90` (Signal → post), `detect-p50`, `detect-p90` (Touch → detect), all s, 1 dp.
- Stylesheet (this task): `:host { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--section-gap); }`, `.cards { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--section-gap); }` (one column; V261-23 adds the container query), `.figs .fig { display: flex; justify-content: space-between; gap: var(--space-8); }`, `.prov-name` at `var(--text-table)` weight 600, `.empty` and `.partial` at `var(--text-table)`. Tokens only, no colour literal, no px `@media`.

- [ ] **Step 1: Write the failing tests** — `frontend/src/app/workspaces/system/events-tab.spec.ts`

```ts
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { authInterceptor, errorInterceptor, loadingInterceptor } from '../../api/interceptors';
import { EventProviderRow, EventsSummary } from '../../api/models';
import { EventRange, SystemStore } from '../../stores/system.store';
import {
  EVENTS_SINCE, EventsTab, emptyText, errorShare, isEmptySummary, partialText, serviceHits, sourceShares,
} from './events-tab';

const EMPTY: EventsSummary = {
  files: [], files_failed: [], lines_skipped: 0, providers: [], ratelimits: [], budget_failed_open: [],
  freshness: { scans: 0, age_s_p50: null, age_s_p95: null, by_source: {}, missing: 0 },
  scan: { scans: 0, duration_s_p50: null, duration_s_p90: null, phases: [] },
  latency: { signal_to_post_s: { n: 0, p50: null, p90: null }, touch_to_detect_s: { n: 0, p50: null, p90: null } },
  errors: [],
};
const SUMMARY: EventsSummary = {
  ...EMPTY,
  files: ['2026-12-03', '2026-12-02'],
  providers: [
    { provider: 'alpaca', kind: 'bars', calls: 12, latency_ms_p50: 210, latency_ms_p95: 480, outcomes: { ok: 11, error: 1 } },
    { provider: 'yfinance', kind: 'quotes', calls: 0, latency_ms_p50: null, latency_ms_p95: null, outcomes: {} },
  ],
  ratelimits: [
    { service: 'discord', endpoint: 'POST /channels/{id}/messages', hits: 2 },
    { service: 'discord', endpoint: 'PATCH /channels/{id}', hits: 1 },
  ],
  freshness: { scans: 4, age_s_p50: null, age_s_p95: null, by_source: { alpaca: 300, yfinance: 100 }, missing: 6 },
  scan: { scans: 4, duration_s_p50: 61.2, duration_s_p90: 75, phases: [] },
  latency: { signal_to_post_s: { n: 3, p50: 70.1, p90: 88 }, touch_to_detect_s: { n: 0, p50: null, p90: null } },
};

interface Mounted { fixture: ComponentFixture<EventsTab>; el: HTMLElement; backend: HttpTestingController }

async function settle(fixture: ComponentFixture<EventsTab>): Promise<void> {
  fixture.detectChanges(); await fixture.whenStable(); fixture.detectChanges();
}

async function mount(range: EventRange = 1): Promise<Mounted> {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({ providers: [
    provideZonelessChangeDetection(),
    provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
    provideHttpClientTesting(), SystemStore,
  ] });
  const fixture = TestBed.createComponent(EventsTab);
  fixture.componentRef.setInput('range', range);
  await settle(fixture);
  return { fixture, el: fixture.nativeElement as HTMLElement, backend: TestBed.inject(HttpTestingController) };
}

const pending = (backend: HttpTestingController, days: string) => backend.expectOne(
  (r) => r.url === '/api/v1/system/events/summary' && r.params.get('days') === days);

async function loaded(summary: EventsSummary, range: EventRange = 1): Promise<Mounted> {
  const m = await mount(range);
  pending(m.backend, String(range)).flush(summary);
  await settle(m.fixture);
  return m;
}

const fig = (el: HTMLElement, card: string, key: string) =>
  el.querySelector(`[data-card="${card}"] [data-fig="${key}"] dd`)!;
const figText = (el: HTMLElement, card: string, key: string) => fig(el, card, key).textContent!.trim();
const isNa = (el: HTMLElement, card: string, key: string) =>
  fig(el, card, key).querySelector('.na.muted')?.textContent!.trim() === 'n/a';

describe('EventsTab display helpers (v261)', () => {
  const row = (outcomes: EventProviderRow['outcomes'], calls: number): EventProviderRow =>
    ({ provider: 'p', kind: 'bars', calls, latency_ms_p50: null, latency_ms_p95: null, outcomes });

  it('counts error, timeout and ratelimited as errors, never empty, and has no share without calls', () => {
    expect(errorShare(row({ ok: 3, empty: 5, timeout: 1, ratelimited: 1 }, 10))).toBe(20);
    expect(errorShare(row({}, 0))).toBeNull();
  });

  it('shares sources of the summed count and gives none for an empty map', () => {
    expect(sourceShares({ alpaca: 300, yfinance: 100 })).toEqual([
      { source: 'alpaca', pct: 75 }, { source: 'yfinance', pct: 25 }]);
    expect(sourceShares({})).toEqual([]);
    expect(sourceShares({ alpaca: 0 })).toEqual([]);
  });

  it('lists the three services first, zero included, then any other', () => {
    expect(serviceHits([{ service: 'telegram', endpoint: 'x', hits: 1 },
      { service: 'discord', endpoint: 'a', hits: 2 }, { service: 'discord', endpoint: 'b', hits: 1 }]))
      .toEqual([{ service: 'alpaca', hits: 0 }, { service: 'yfinance', hits: 0 },
        { service: 'discord', hits: 3 }, { service: 'telegram', hits: 1 }]);
  });

  it('writes the partial footer only when something was skipped or unreadable', () => {
    expect(partialText(SUMMARY)).toBeNull();
    expect(partialText({ ...SUMMARY, lines_skipped: 2, files_failed: ['2026-12-01'] }))
      .toBe('2 files read · 2 lines skipped · 1 file unreadable');
    expect(partialText({ ...EMPTY, files: ['2026-12-03'], lines_skipped: 1 }))
      .toBe('1 file read · 1 line skipped · 0 files unreadable');
  });

  it('is empty only when no file was read and none failed', () => {
    expect(isEmptySummary(EMPTY)).toBe(true);
    expect(isEmptySummary({ ...EMPTY, files_failed: ['2026-12-01'] })).toBe(false);
    expect(emptyText('2026-12-08')).toBe('No events in this range. Weekends write none. Events start on 2026-12-08.');
    expect(emptyText(null)).toBe('No events in this range. Weekends write none. Events start on the day v261 ships.');
  });
});

describe('EventsTab (v261)', () => {
  it('shows four skeleton cards while the summary is pending', async () => {
    const { el } = await mount();
    expect(el.querySelector('.cards')!.getAttribute('aria-busy')).toBe('true');
    expect(el.querySelectorAll('.card.skeleton')).toHaveLength(4);
  });

  it('renders the four cards in order with the range in the Providers subtitle', async () => {
    const { el } = await loaded(SUMMARY, 5);
    expect([...el.querySelectorAll('sb-panel.card h2')].map((h) => h.textContent!.trim()))
      .toEqual(['Providers', 'Rate limits', 'Freshness', 'Latency']);
    expect(el.querySelector('[data-card="providers"] .card-sub')!.textContent!.trim()).toBe('from event files, 5d');
  });

  it('shows calls, latency in ms and the error share per provider, and n/a for no data', async () => {
    const { el } = await loaded(SUMMARY);
    const prov = (key: string, f: string) =>
      el.querySelector(`[data-provider="${key}"] [data-fig="${f}"] dd`)!;
    expect(prov('alpaca:bars', 'calls').textContent!.trim()).toBe('12');
    expect(prov('alpaca:bars', 'p50').textContent!.trim()).toBe('210 ms');
    expect(prov('alpaca:bars', 'p95').textContent!.trim()).toBe('480 ms');
    expect(prov('alpaca:bars', 'errors').textContent!.trim()).toBe('8.3%');
    expect(prov('yfinance:quotes', 'p50').querySelector('.na.muted')!.textContent!.trim()).toBe('n/a');
    expect(prov('yfinance:quotes', 'errors').textContent!.trim()).toBe('n/a');
  });

  it('sums rate-limit hits per service and shows zero as a calm none', async () => {
    const { el } = await loaded(SUMMARY);
    expect(figText(el, 'ratelimits', 'discord')).toBe('3');
    expect(fig(el, 'ratelimits', 'alpaca').querySelector('.calm.muted')!.textContent!.trim()).toBe('none');
    expect(figText(el, 'ratelimits', 'yfinance')).toBe('none');
  });

  it('shows quote age as n/a, the share by source and missing as a count', async () => {
    const { el } = await loaded(SUMMARY);
    expect(isNa(el, 'freshness', 'age-p50')).toBe(true);
    expect(isNa(el, 'freshness', 'age-p95')).toBe(true);
    expect(figText(el, 'freshness', 'share-alpaca')).toBe('75.0%');
    expect(figText(el, 'freshness', 'share-yfinance')).toBe('25.0%');
    expect(figText(el, 'freshness', 'missing')).toBe('6');
  });

  it('shows every Freshness figure as n/a, never 0, when no scan reported quotes', async () => {
    const { el } = await loaded({ ...SUMMARY, freshness: EMPTY.freshness });
    for (const key of ['age-p50', 'age-p95', 'share', 'missing']) expect(isNa(el, 'freshness', key), key).toBe(true);
  });

  it('shows scan, signal-to-post and touch-to-detect in seconds, touch-to-detect n/a', async () => {
    const { el } = await loaded(SUMMARY);
    expect(figText(el, 'latency', 'scan-p50')).toBe('61.2 s');
    expect(figText(el, 'latency', 'scan-p90')).toBe('75.0 s');
    expect(figText(el, 'latency', 'post-p50')).toBe('70.1 s');
    expect(figText(el, 'latency', 'post-p90')).toBe('88.0 s');
    expect(isNa(el, 'latency', 'detect-p50')).toBe(true);
    expect(isNa(el, 'latency', 'detect-p90')).toBe(true);
  });

  it('says no events, and why, for an empty range', async () => {
    const { el } = await loaded(EMPTY);
    expect(el.querySelector('.empty')!.textContent!.trim()).toBe(emptyText(EVENTS_SINCE));
    expect(el.querySelector('sb-panel.card')).toBeNull();
  });

  it('keeps the cards and names the unreadable files when every file failed', async () => {
    const { el } = await loaded({ ...EMPTY, files_failed: ['2026-12-01'] });
    expect(el.querySelector('.empty')).toBeNull();
    expect(el.querySelectorAll('sb-panel.card')).toHaveLength(4);
    expect(el.querySelector('.partial.muted')!.textContent!.trim())
      .toBe('0 files read · 0 lines skipped · 1 file unreadable');
  });

  it('shows no partial footer on a clean read', async () => {
    expect((await loaded(SUMMARY)).el.querySelector('.partial')).toBeNull();
  });

  it('shows the short message with a Retry that reloads the same range', async () => {
    const { fixture, el, backend } = await mount(5);
    pending(backend, '5').flush({ error: { code: 'unavailable', message: 'Could not read the event files' } },
      { status: 500, statusText: 'Internal Server Error' });
    await settle(fixture);
    const error = el.querySelector('sb-panel-error')!;
    expect(error.textContent).toContain('Could not read the event files');
    error.querySelector<HTMLButtonElement>('button')!.click();
    await settle(fixture);
    pending(backend, '5').flush(SUMMARY);
    await settle(fixture);
    expect(el.querySelector('sb-panel-error')).toBeNull();
  });

  it('offers the range as a labelled radiogroup and emits the pick without loading itself', async () => {
    const { fixture, el, backend } = await loaded(SUMMARY, 5);
    const group = el.querySelector('[role="radiogroup"]')!;
    expect(group.getAttribute('aria-label')).toBe('Event range');
    const radios = [...group.querySelectorAll<HTMLButtonElement>('[role="radio"]')];
    expect(radios.map((r) => r.textContent!.trim())).toEqual(['1d', '5d', '10d']);
    expect(radios.map((r) => r.getAttribute('aria-checked'))).toEqual(['false', 'true', 'false']);
    const picked: EventRange[] = [];
    fixture.componentInstance.rangeChange.subscribe((r) => picked.push(r));
    radios[2].click();
    group.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
    expect(picked).toEqual([10, 5]);
    backend.expectNone((r) => r.url === '/api/v1/system/events/summary');
  });

  it('loads again when the range input changes and on Refresh, and never on its own', async () => {
    const { fixture, el, backend } = await loaded(SUMMARY, 1);
    fixture.componentRef.setInput('range', 10);
    await settle(fixture);
    pending(backend, '10').flush(SUMMARY);
    await settle(fixture);
    el.querySelector<HTMLButtonElement>('button[data-action="refresh"]')!.click();
    await settle(fixture);
    pending(backend, '10').flush(SUMMARY);
    await settle(fixture);
    backend.expectNone((r) => r.url === '/api/v1/system/events/summary');
  });
});
```

- [ ] **Step 2: Run to verify it fails**

Run (from `frontend/`): `npx vitest run src/app/workspaces/system/events-tab.spec.ts`
Expected: FAIL — the helpers are not exported; the stub renders nothing.

- [ ] **Step 3: Implement** `events-tab.ts` and `events-tab.component.scss` per **Design** above. Component: `imports: [NgTemplateOutlet, Panel, PanelError, Segmented, Button]`, `styleUrl: './events-tab.component.scss'`, `store = inject(SystemStore)`, `state = computed(() => this.store.eventsState())`, `loading = computed(() => ['idle', 'loading'].includes(this.state().status))`, `rangeOptions: SegmentOption[]` built from `EVENT_RANGES`. Keep each helper a few lines (complexity < 15); `serviceHits` is one `Map` pass seeded with the three services. Class doc: why it never polls (a cold 10-day read is seconds of CPU on the one admin worker) and why the Providers subtitle names its source (it is not the live `provider-health-panel`).

- [ ] **Step 4: Run to verify it passes, plus the gates that scan every component**

Run (from `frontend/`): `npx vitest run src/app/workspaces/system/events-tab.spec.ts src/app/workspaces/system/system.spec.ts src/app/ui/primitives.spec.ts src/app/ui/scss-rules.spec.ts src/app/ui/hit-area.spec.ts`
Expected: PASS, `0 failed`.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/workspaces/system/events-tab.ts frontend/src/app/workspaces/system/events-tab.component.scss frontend/src/app/workspaces/system/events-tab.spec.ts
git commit -m "feat(v261): System Events tab -- range control, four cards, loading/empty/error/partial"
```

### Task V261-23: Top errors table, responsive grid, layout audit

**Model:** sonnet — wires an existing table primitive with per-device paging and a container-query grid, then proves all three widths with the layout audit.

**Files:**
- Modify: `frontend/src/app/workspaces/system/events-tab.ts`
- Modify: `frontend/src/app/workspaces/system/events-tab.component.scss`
- Modify: `frontend/src/app/workspaces/system/events-tab.spec.ts`
- Modify: `frontend/scripts/layout-audit-lib.mjs` — `ROUTES` (l.24)
- Modify: `frontend/scripts/layout-audit-lib.test.mjs` — l.100-117 and after l.407

**Interfaces:**
- Consumes: `EventsTab` and its spec helpers `mount`/`loaded`/`settle`/`SUMMARY`/`EMPTY` (V261-22); `DataTable` (`sb-data-table`, `ui/data-table/data-table.ts`: inputs `rows`, `columns`, `visible`, `rowKey`, `clientPaging: string | null`, `fillPage`, `phoneTap: 'drawer' | 'emit'`, `emptyState`); `ColumnDef`, `RowContext`, `EmptyState` (`ui/data-table/data-table.types.ts`; `compact: { line: 1 | 2; order: number }`, `cell: TemplateRef<RowContext<T>>`, `numeric`); `ViewportService.isPhone` (`ui/breakpoints.ts`); `dateTime` (`ui/format.ts`); `componentCss` (`ui/testing/component-css.ts`).
- Produces: `export const TOP_ERRORS_TABLE = 'system-events-top-errors'`; `ROUTES` gains `'/system?tab=events'` directly after `'/system?tab=providers'` (36 routes).

**Design (spec § Reader, Top errors and device rules):**

- In the `ok`, non-empty branch, after the four cards and before the partial footer: `<sb-panel heading="Top errors" data-card="errors">` holding
  `<sb-data-table [rows]="data.errors" [columns]="errorColumns()" [visible]="errorVisible" [rowKey]="errorKey" [clientPaging]="phone() ? tableId : null" [fillPage]="false" phoneTap="emit" [emptyState]="noErrors" />`.
  - `tableId = TOP_ERRORS_TABLE`. **Desktop and tablet**: `clientPaging` is `null`, so all rows (at most 10, server-cut) render with no pager. **Phone**: client paging under that id, which defaults to 5 per page on a narrow viewport and brings the standard pager with its rows-per-page dropdown (`table-prefs.ts` `DEFAULT_PER_PAGE_COMPACT`); the choice is saved per table and device class by the table itself.
  - `phoneTap="emit"` with no `(rowActivate)` listener: no drawer, rows do nothing on tap (spec: rows are not clickable). Every column has a `compact` slot, so nothing is left only in a drawer.
  - Columns, `errorVisible = ['exc_type', 'logger', 'count', 'last_seen']`, rows in the server's order (count desc, then latest), never sorted here:
    | key | header | compact | cell |
    |---|---|---|---|
    | `exc_type` | Type | line 1, order 1 | `#typeCell` |
    | `count` | Count | line 1, order 2 | `#countCell`, `numeric: true` |
    | `logger` | Logger | line 2, order 1 | `#loggerCell` |
    | `last_seen` | Last seen | line 2, order 2 | `#seenCell` (`dateTime(last_seen)`) |
    Each column also gets a plain `value` (the same text) for the table's own uses.
  - Each cell template renders `<span class="cell-label">Type</span><span class="wrap">{{ value }}</span>` (the header text as its label). `.cell-label` is hidden except on a phone (`:host(.phone)`), which turns the two-line compact row into label/value pairs. `host: { '[class.phone]': 'phone()' }`, `phone = inject(ViewportService).isPhone`. Templates come in through `viewChild.required(...)`; `errorColumns` is a `computed` over them.
  - `errorKey = (r: EventErrorRow) => \`${r.exc_type}|${r.logger}\``; `noErrors: EmptyState = { title: 'No errors in this range.' }`.
- Stylesheet additions:
  - `:host { container-type: inline-size; container-name: events; }` — the grid reads the tab body's width, not the viewport, so it reflows when the dock narrows the workspace at 1024.
  - `@container events (min-width: 640px) { .cards { grid-template-columns: repeat(2, minmax(0, 1fr)); } }` and `@container events (min-width: 880px) { .cards { grid-template-columns: repeat(4, minmax(0, 1fr)); } }` (880, not 1024: a 1440 desktop with the dock open leaves the workspace under 1024 and must still show the row of four; four cards of ~210 px hold every figure row). No `@media` with px (`scss-rules.spec.ts` rule 1).
  - `.wrap { white-space: normal; overflow-wrap: anywhere; min-width: 0; }`; `.cell-label { display: none; }`; `:host(.phone) .cell-label { display: inline; margin-right: var(--space-6); color: var(--text-muted); font-size: var(--text-micro); }`.

- [ ] **Step 1: Write the failing component tests** — append to `frontend/src/app/workspaces/system/events-tab.spec.ts` (add `afterEach`, `vi` to the vitest import and `componentCss` from `../../ui/testing/component-css`, `TOP_ERRORS_TABLE` from `./events-tab`):

```ts
const errorRow = (i: number) => ({
  exc_type: i === 0 ? 'ConnectionResetError' : `Error${i}`,
  logger: i === 0 ? `swingbot.core.marketdata.providers.${'very_long_module_name_'.repeat(5)}router` : `swingbot.m${i}`,
  message: 'boom', count: 20 - i,
  first_seen: '2026-12-03T14:30:00+00:00', last_seen: '2026-12-03T15:02:11+00:00',
});
const TEN = { ...SUMMARY, errors: Array.from({ length: 10 }, (_, i) => errorRow(i)) };

describe('EventsTab top errors (v261)', () => {
  afterEach(() => vi.restoreAllMocks());
  const at = (width: number) => vi.spyOn(window, 'innerWidth', 'get').mockReturnValue(width);

  it('keeps its table id', () => {
    expect(TOP_ERRORS_TABLE).toBe('system-events-top-errors');
  });

  for (const width of [1440, 768]) {
    it(`shows all ten rows with no pager at ${width}px`, async () => {
      at(width);
      const { el } = await loaded(TEN);
      const table = el.querySelector('[data-card="errors"] sb-data-table')!;
      expect([...table.querySelectorAll('th')].map((th) => th.textContent!.trim()))
        .toEqual(['Type', 'Logger', 'Count', 'Last seen']);
      expect(table.querySelectorAll('tbody tr')).toHaveLength(10);
      expect(table.querySelector('sb-pagination')).toBeNull();
      expect(table.querySelector('tbody tr')!.textContent).toContain('ConnectionResetError');
    });
  }

  it('pages five per page on a phone with the pager, as label/value rows that open nothing', async () => {
    at(390);
    const { fixture, el } = await loaded(TEN);
    const table = el.querySelector('[data-card="errors"] sb-data-table')!;
    const rows = table.querySelectorAll('.compact-row');
    expect(rows).toHaveLength(5);
    expect(table.querySelector('sb-pagination')).toBeTruthy();
    expect([...rows[0].querySelectorAll('.cell-label')].map((l) => l.textContent!.trim()))
      .toEqual(['Type', 'Count', 'Logger', 'Last seen']);
    expect(rows[0].textContent).toContain('ConnectionResetError');
    expect(el.classList).toContain('phone');
    rows[0].querySelector<HTMLButtonElement>('button')!.click();
    await settle(fixture);
    expect(el.querySelector('.row-drawer')).toBeNull();
  });

  it('wraps a long logger name rather than widening the row', async () => {
    at(390);
    const { el } = await loaded(TEN);
    const wrap = [...el.querySelectorAll('[data-card="errors"] .wrap')]
      .find((w) => w.textContent!.includes('very_long_module_name_'))!;
    expect(wrap).toBeTruthy();
    expect(componentCss('app/workspaces/system/events-tab.ts'))
      .toMatch(/\.wrap \{[^}]*overflow-wrap: anywhere/);
  });

  it('says so when the range has events but no errors', async () => {
    at(1440);
    const { el } = await loaded(SUMMARY);
    expect(el.querySelector('[data-card="errors"]')!.textContent).toContain('No errors in this range.');
  });
});

describe('EventsTab grid follows the tab body (v261)', () => {
  const CSS = componentCss('app/workspaces/system/events-tab.ts');

  it('is a size container and steps 1 → 2 → 4 columns on its own width', () => {
    expect(CSS).toMatch(/:host \{[^}]*container-type: inline-size/);
    expect(CSS).toMatch(/@container events \(min-width: 640px\) \{\s*\.cards \{[^}]*repeat\(2, minmax\(0, 1fr\)\)/);
    expect(CSS).toMatch(/@container events \(min-width: 880px\) \{\s*\.cards \{[^}]*repeat\(4, minmax\(0, 1fr\)\)/);
    expect(CSS).toMatch(/\.cards \{[^}]*grid-template-columns: minmax\(0, 1fr\)/);
  });

  it('never keys the grid on the viewport', () => {
    expect(CSS).not.toMatch(/@media[^{]*px/);
  });
});
```

- [ ] **Step 2: Write the failing audit-library tests** — in `frontend/scripts/layout-audit-lib.test.mjs`: the title `(35)` becomes `(36)` and `assert.equal(ROUTES.length, 35)` becomes `36`; `'/system?tab=events'` joins the must-include list; append

```js
test('ROUTES: the events tab follows the providers tab (v261)', () => {
  assert.equal(ROUTES[ROUTES.indexOf('/system?tab=events') - 1], '/system?tab=providers');
});
```

- [ ] **Step 3: Run both to verify they fail**

Run (from `frontend/`): `npx vitest run src/app/workspaces/system/events-tab.spec.ts` and `node --test scripts/layout-audit-lib.test.mjs`
Expected: FAIL — no `[data-card="errors"]`, `TOP_ERRORS_TABLE` undefined; `ROUTES.length` is 35.

- [ ] **Step 4: Implement** the Design above in `events-tab.ts` and `events-tab.component.scss`; add `'/system?tab=events'` after `'/system?tab=providers'` in `ROUTES` (`layout-audit-lib.mjs` l.24). If `PreferencesStore` (read by the table's client paging) issues a request under `HttpTestingController`, the component tests ignore it — they only assert on `/api/v1/system/events/summary`.

- [ ] **Step 5: Run to verify they pass**

Run (from `frontend/`): `npx vitest run src/app/workspaces/system/events-tab.spec.ts src/app/ui/primitives.spec.ts src/app/ui/scss-rules.spec.ts` and `node --test scripts/layout-audit-lib.test.mjs`
Expected: PASS, `0 failed`.

- [ ] **Step 6: Layout audit at 390 / 768 / 1440 and 1024 with the dock**

Local replica and build (`docs/claude/ui-design.md`): run `/replicate-prod-db`, then `cd frontend && npm run build`, start `python admin_ui.py`, sign in once with `node frontend/scripts/browse.mjs login --base http://localhost:1234` (credentials from `.env`, never printed). Seed one day of events so the cards and a full Top errors table render, into the folder `python -c "from swingbot import config; print(config.EVENTS_DIR)"` prints:

```bash
python - <<'PY'
import json, os
from swingbot import config
os.makedirs(config.EVENTS_DIR, exist_ok=True)
base = {"container": "bot", "pid": 1, "scan_id": "s1"}
def line(ts, event, **f):
    return json.dumps({"ts": f"2026-12-03T{ts}+00:00", "event": event, **base, **f})
rows = [line("14:30:00.000", "provider.call", provider="alpaca", kind="bars", symbols=40,
             latency_ms=210.0, outcome="ok", http_status=200),
        line("14:31:00.000", "ratelimit.hit", service="discord",
             endpoint="POST /channels/{id}/messages", retry_after_s=1.2),
        line("14:32:00.000", "quotes.summary", by_source={"alpaca": 80, "yfinance": 10},
             age_s_p50=None, age_s_p95=None, age_s_max=None, missing=2),
        line("14:33:00.000", "scan.finished", duration_s=61.2, tickers=92,
             phases_s={"crawl": 20.1}, alerts=1, errors=0)]
rows += [line(f"15:{i:02d}:00.000", "error", logger="swingbot.core." + "very_long_module_name_" * 5 + str(i),
              exc_type=f"VeryLongExceptionTypeName{i}Error", message="boom") for i in range(12)]
with open(os.path.join(config.EVENTS_DIR, "events-2026-12-03.jsonl"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(rows) + "\n")
PY
```

Run: `node frontend/scripts/layout-audit.mjs --base http://localhost:1234` then `node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --widths 1024`
Expected: both exit 0 (`/system?tab=events` included; at 1024 the `dock` check passes with the live column open). Fix any finding in `events-tab.*`, never through `layout-audit.allow.json`. At most one clipped screenshot per width if a finding needs it: `node frontend/scripts/browse.mjs shots --path "/system?tab=events" --widths 390 --clip "sb-events-tab"`. Then delete the seeded `events-2026-12-03.jsonl`.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/workspaces/system/events-tab.ts frontend/src/app/workspaces/system/events-tab.component.scss frontend/src/app/workspaces/system/events-tab.spec.ts frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit-lib.test.mjs
git commit -m "feat(v261): Events tab top errors table, container-query grid, layout audit route"
```

# Phase 3 — After the release

### Task V261-24: Production check and `## Results`

**Model:** sonnet — read-only production commands through the SSH wrapper and a written record; no code path changes beyond one dated constant.

**Runs after** the v261 release is deployed (`/deploy`, bot minor + ui minor) **and** one full NY weekday session has passed on it. Read-only production access through `scripts/ops/ssh-hetzner.sh` is standing-permitted; nothing on the VM is changed here (any change would need `mirror-prod`).

**Files:**
- Modify: `docs/superpowers/specs/2026-12-02-v261-event-logging-design.md` — `## Results` (l.290)
- Modify: `frontend/src/app/workspaces/system/events-tab.ts` — `EVENTS_SINCE` (ledger addition: the empty-state date V261-22 leaves `null`)

**Interfaces:**
- Consumes: `scripts/ops/events_report.py` (`--days N`, `--json`, V261-17); `events_summary.summarize` and `clear_memo` (V261-15/16); `config.EVENTS_DIR`; the Events tab (V261-22/23); `EVENTS_SINCE` and `emptyText` (V261-22).
- Produces: the filled `## Results` section; `EVENTS_SINCE = '<first event file date>'`.

- [ ] **Step 1: Confirm the release and the writer are live**

Run: `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose ps && ls -l logs/events/ && grep -c '' logs/events/events-*.jsonl"`
Expected: the three containers `Up` on the v261 image; at least one `events-YYYY-MM-DD.jsonl` for a weekday since the deploy, non-zero line count. No file, or only an empty one: stop and report `BLOCKED: no event file on production` with the `ls` output (check `EVENTS_ENABLED` in the VM's `.env` read-only, without printing other values).

- [ ] **Step 2: Count events per container and per name in the newest file**

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python -" <<'PY'
import collections, glob, json, os
from swingbot import config
newest = sorted(glob.glob(os.path.join(config.EVENTS_DIR, "events-*.jsonl")))[-1]
by_container, by_event, bad = collections.Counter(), collections.Counter(), 0
with open(newest, encoding="utf-8") as fh:
    for raw in fh:
        try:
            row = json.loads(raw)
        except ValueError:
            bad += 1
            continue
        by_container[row.get("container")] += 1
        by_event[row.get("event")] += 1
print(os.path.basename(newest), os.path.getsize(newest), "bytes", bad, "unparseable")
print(dict(by_container))
print(dict(by_event))
PY
```

Expected: lines from `bot`, `admin` and `refresher` (a container with 0 lines over a full session is a finding to record, and to raise with the controller); no `uncatalogued` events (grep `uncatalogued` in the same file if `by_event` shows an unexpected name).

- [ ] **Step 3: Run the operator report for the session**

Run: `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/ops/events_report.py --days 1"`
Expected: exit 0; copy the `provider.call` p50/p95 per provider and kind, the `ratelimit.hit` rows, `Lines skipped` and the Top errors block.

- [ ] **Step 4: Time a cold summary of every file on disk (spec: ≤ 3 s for ~30 MB / 10 days)**

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python -" <<'PY'
import glob, os, time
from swingbot import config
from swingbot.core.infra import events_summary
files = glob.glob(os.path.join(config.EVENTS_DIR, "events-*.jsonl"))
mb = sum(os.path.getsize(f) for f in files) / 1e6
events_summary.clear_memo()
started = time.perf_counter()
events_summary.summarize(config.EVENTS_DIR, days=10)
print(f"{len(files)} files, {mb:.1f} MB, cold {time.perf_counter() - started:.2f} s")
PY
```

Expected: one line. It runs in the admin container, the one that serves the route. With fewer than 10 weekday files on disk, record the measured size and time as they are and state that the 10-day figure is still owed; scale it linearly (seconds per MB × 30) as an estimate, labelled as an estimate. Above 3 s for the real or estimated 10-day read is a finding for the controller, not something this task fixes.

- [ ] **Step 5: Look at the tab on production (three widths)**

Sign in with Playwright through `node frontend/scripts/browse.mjs login --base https://bomeo-capital.com` (`.env` `ADMIN_USERNAME`/`ADMIN_PASSWORD`, loaded by the script, never printed), then
`node frontend/scripts/browse.mjs shots --path "/system?tab=events" --widths 390,768,1440 --clip "sb-events-tab"`.
Expected: three clipped images (at most 3 image reads): the radiogroup, four cards (one column / two / four), Top errors without a pager at 768 and 1440 and with one at 390 only when more than five rows exist; quote age and touch → detect read n/a. A layout defect here is a finding for a follow-up UI task, not fixed in this one.

- [ ] **Step 6: Set the empty-state date** — in `frontend/src/app/workspaces/system/events-tab.ts` set `EVENTS_SINCE` to the oldest `events-YYYY-MM-DD.jsonl` date from Step 1 (the first trading day the writer ran), e.g. `export const EVENTS_SINCE: string | null = '2026-12-08';`. The V261-22 tests assert `emptyText(EVENTS_SINCE)` and the explicit-date case, so they hold unchanged.

Run (from `frontend/`): `npx vitest run src/app/workspaces/system/events-tab.spec.ts`
Expected: PASS. This ships with the next release; no separate deploy.

- [ ] **Step 7: Write `## Results`** — replace `_Filled after the production check._` in the spec with:

```markdown
Production check <YYYY-MM-DD> (bot <version>, ui <version>), session <NY date>:

| Measure | Value |
|---|---|
| Events written per container | bot <n> · admin <n> · refresher <n> |
| Events by name | scan.finished <n> · provider.call <n> · quotes.summary <n> · ratelimit.hit <n> · budget.failed_open <n> · alert.posted <n> · exit.detected <n> · refresher.job <n> · backup.job <n> · error <n> |
| File size (newest weekday) | <bytes> (<MB> MB) |
| `provider.call` p50 / p95 (ms) | alpaca bars <p50>/<p95> · alpaca quotes … · yfinance bars … (one entry per provider/kind row) |
| `ratelimit.hit` | <service endpoint hits rows, or "none"> |
| `lines_skipped` | <n> |
| Cold summary read | <files> files, <MB> MB, <s> s (10-day target ≤ 3 s: met / estimate / owed) |
| Events tab | checked at 390 / 768 / 1440 on bomeo-capital.com: <ok or findings> |

Findings: <one line each, or "none">.
```

Fill every cell from Steps 1-5; a figure that could not be measured says why, never a guess. Keep the section under the spec's existing `## Results` heading.

- [ ] **Step 8: Commit**

```bash
git add docs/superpowers/specs/2026-12-02-v261-event-logging-design.md frontend/src/app/workspaces/system/events-tab.ts
git commit -m "docs(v261): production check results; Events tab empty state names the first event day"
```

