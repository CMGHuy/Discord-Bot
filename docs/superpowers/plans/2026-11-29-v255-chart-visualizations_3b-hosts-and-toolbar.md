# v255 Part 3b — Hosts and the compact detail chart; per-chart prefs and the chart toolbar

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v255-chart-visualizations-design.md](../specs/2026-11-26-v255-chart-visualizations-design.md)
**Index:** [2026-11-29-v255-chart-visualizations_0-index.md](2026-11-29-v255-chart-visualizations_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Review Focus`, `## Parallelisation`, the task ledger and the `## Handoff` decisions (17–19 in particular) all live there and bind every task below.

Tasks V255-10, V255-11, V255-11b (Part 3 continued; [`_3-chart-wiring.md`](2026-11-29-v255-chart-visualizations_3-chart-wiring.md) holds V255-8..V255-9b and the shared symbol list, and would pass 1500 lines with these). Run strictly in id order after V255-9b, one implementer at a time. Every frontend run is the narrow one:

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/<path>.spec.ts
```

No task runs the whole frontend suite or the full Python suite; CI does.

# Phase 4 (cont.) — Hosts and toolbar

### Task V255-10: Hosts: plan chart sources trade, journal and TP1 time; compact chart in the detail fetches its journal

**Model:** sonnet — input plumbing across four hosts plus one switchMap fetch; every contract is fixed by the ledger and Handoff 8 and 14.

**Files:**
- Modify: `frontend/src/app/workspaces/trades/why/plan-chart.ts`
- Modify: `frontend/src/app/workspaces/trades/why/plan-chart.spec.ts`
- Modify: `frontend/src/app/workspaces/trades/trade-detail.ts`
- Modify: `frontend/src/app/workspaces/trades/trade-detail.spec.ts`
- Modify: `frontend/src/app/workspaces/plans/plan-detail.ts`
- Modify: `frontend/src/app/workspaces/plans/plan-detail.spec.ts`
- Modify: `frontend/src/app/workspaces/dashboard/trade-drawer.ts` (as V254-16 left it: split-detail content, no `sb-drawer`)
- Modify: `frontend/src/app/workspaces/dashboard/trade-drawer.spec.ts`

**Interfaces:**
- Consumes: V255-9 `TradeChart` inputs `trade`, `journal`, `partialAt`, `compact`, `chartKey`; `TradeDetailStore.trade()`, `.journal()` (already loaded from `GET /trades/<id>/journal` beside the trade), `.timeline(): StatusEvent[]` (`{status, reason, at}`); `ApiClient.tradeJournal(id): Observable<TradeJournal>` (`{journaled, entry}`); `ChartStore` (needs `EventStream`).
- Produces (V255-11, V255-12, V255-13, V255-15 rely on): `PlanChart` inputs `trade = input<TradeRow | null>(null)`, `journal = input<JournalEntry | null>(null)`, `partialAt = input<string | null>(null)`, `compact = input(false)`; compact frame height `COMPACT_CHART_HEIGHT = 300` (full stays 520); `chartKey` passed as `'compact'` or `'trade'`; `export function partialTime(timeline: readonly StatusEvent[]): string | null`; `TradeDrawer` provides its own `ChartStore` and a protected `journal: Signal<JournalEntry | null>`, and renders `<sb-plan-chart class="detail-chart" [compact]="true" …>` above its fields.

Rules (Handoff 8, 14): the TP1 time is the first `PARTIAL` event's `at` (an event with no `at` is skipped). The drawer fetches the journal only for a CLOSED row, re-fetches when the selected id changes, drops a reply for an earlier selection (`switchMap` cancels it), clears the previous journal at once (`startWith(null)`), and turns an error or `journaled: false` into `null`: no boxes, never an error state on the chart. Compact has no toolbar; V255-9's compact layer record keeps the plan and the boxes on.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/workspaces/trades/why/plan-chart.spec.ts`, add `import { By } from '@angular/platform-browser';`, `import { JournalEntry, TradeRow } from '../../../api/models';` (merge with the `ChartResponse` import), `import { TradeChart } from '../../../ui/chart/trade-chart';`, change the `./plan-chart` import to `import { PlanChart, partialTime } from './plan-chart';`, and append inside `describe('PlanChart', …)`:

```ts
  const ROW = { id: ID, ticker: 'AAPL', status: 'CLOSED', entry: 1.4, risk_stop: 1.1 } as unknown as TradeRow;
  const JOURNAL = { trade_id: ID, mfe_r: 1, mae_r: 0.2 } as unknown as JournalEntry;
  const tradeChart = (fixture: { debugElement: { query: (p: unknown) => { componentInstance: TradeChart } } }) =>
    fixture.debugElement.query(By.directive(TradeChart)).componentInstance;

  it('passes the row, the journal and the TP1 time to the trade chart (v255 Handoff 8)', () => {
    const fixture = mount('AAPL', ID);
    fixture.componentRef.setInput('trade', ROW);
    fixture.componentRef.setInput('journal', JOURNAL);
    fixture.componentRef.setInput('partialAt', '2026-01-02T15:00:00Z');
    fixture.detectChanges();
    chartRequest().flush(RESPONSE);
    fixture.detectChanges();
    const chart = tradeChart(fixture);
    expect([chart.trade(), chart.journal(), chart.partialAt()]).toEqual([ROW, JOURNAL, '2026-01-02T15:00:00Z']);
    expect([chart.compact(), chart.chartKey()]).toEqual([false, 'trade']);
    expect((fixture.nativeElement as HTMLElement).querySelector<HTMLElement>('figure')!.style.height).toBe('520px');
  });

  it('draws the compact variant in a shorter frame under its own chart key (§1.6)', () => {
    const fixture = mount('AAPL', ID);
    fixture.componentRef.setInput('compact', true);
    fixture.detectChanges();
    const chart = tradeChart(fixture);
    expect([chart.compact(), chart.chartKey()]).toEqual([true, 'compact']);
    expect((fixture.nativeElement as HTMLElement).querySelector<HTMLElement>('figure')!.style.height).toBe('300px');
  });
```

and after that `describe` block:

```ts
describe('partialTime (v255 Handoff 8)', () => {
  it('is the first PARTIAL event with a time', () => {
    expect(partialTime([
      { status: 'ACTIVE', reason: 'filled', at: '2026-08-01T14:00:00Z' },
      { status: 'PARTIAL', reason: 'tp1', at: null },
      { status: 'PARTIAL', reason: 'tp1', at: '2026-08-05T15:00:00Z' },
      { status: 'PARTIAL', reason: 'again', at: '2026-08-06T15:00:00Z' },
    ])).toBe('2026-08-05T15:00:00Z');
  });

  it('is null when TP1 never filled', () => {
    expect(partialTime([{ status: 'ACTIVE', reason: null, at: '2026-08-01T14:00:00Z' }])).toBeNull();
    expect(partialTime([])).toBeNull();
  });
});
```

In `frontend/src/app/workspaces/trades/trade-detail.spec.ts`, add `import { By } from '@angular/platform-browser';` and `import { PlanChart } from './why/plan-chart';`, and append inside the `describe` whose `mount(tab, detail, status, overrides)` helper flushes `tradeResponse(…)` (the block that opens with `it.each([['CLOSED', ['result', 'pnl', …`):

```ts
  it('hands the chart tab the row, the journal and the TP1 time (v255 Handoff 8)', () => {
    const fixture = TestBed.createComponent(TradeDetail);
    fixture.componentRef.setInput('id', ID);
    fixture.componentRef.setInput('tab', 'chart');
    fixture.detectChanges();
    backend.expectOne(`/api/v1/trades/${ID}`).flush(tradeResponse(
      { ...DETAIL, status_history: [{ status: 'PARTIAL', reason: 'tp1', at: '2026-08-05T15:00:00Z' }] }, 'PARTIAL'));
    backend.expectOne(`/api/v1/trades/${ID}/journal`).flush({ journaled: false, entry: null });
    fixture.detectChanges();
    const chart = fixture.debugElement.query(By.directive(PlanChart)).componentInstance as PlanChart;
    expect(chart.trade()?.id).toBe(ID);
    expect(chart.partialAt()).toBe('2026-08-05T15:00:00Z');
    expect(chart.journal()).toBeNull();
    expect(chart.compact()).toBe(false);
  });
```

In `frontend/src/app/workspaces/plans/plan-detail.spec.ts`, add `import { By } from '@angular/platform-browser';` and `import { PlanChart } from '../trades/why/plan-chart';`, and append after the `'renders an ACTIVE plan: …'` case:

```ts
  it('hands the plan chart the row, the journal and the TP1 time (v255 Handoff 8)', () => {
    const fixture = mount(PLAN_ID);
    backend.expectOne(`/api/v1/trades/${PLAN_ID}`).flush(planResponse('PARTIAL', {},
      { status_history: [{ status: 'PARTIAL', reason: 'tp1', at: '2026-08-05T15:00:00Z' }] }));
    const entry = { trade_id: PLAN_ID, mfe_r: 1.2, mae_r: 0.3 };
    backend.expectOne(`/api/v1/trades/${PLAN_ID}/journal`).flush({ journaled: true, entry });
    fixture.detectChanges();
    const chart = fixture.debugElement.query(By.directive(PlanChart)).componentInstance as PlanChart;
    expect(chart.trade()?.id).toBe(PLAN_ID);
    expect(chart.journal()).toEqual(entry);
    expect(chart.partialAt()).toBe('2026-08-05T15:00:00Z');
  });
```

In `frontend/src/app/workspaces/dashboard/trade-drawer.spec.ts`:

1. Add imports `import { Signal, WritableSignal } from '@angular/core';` (merge with the existing `@angular/core` import), `import { EventStream } from '../../api/event-stream';`, `import { installMatchMediaPolyfill } from '../../testing/match-media-polyfill';`, `import { PlanChart } from '../trades/why/plan-chart';`, and below the imports:

```ts
// The drawer now embeds the compact trade chart (v255 §1.6), and
// lightweight-charts asks for matchMedia the moment a chart exists.
installMatchMediaPolyfill();

class FakeEventStream {
  private readonly counters = new Map<string, WritableSignal<number>>();
  changes(name: string): Signal<number> {
    let counter = this.counters.get(name);
    if (!counter) {
      counter = signal(0);
      this.counters.set(name, counter);
    }
    return counter.asReadonly();
  }
}
```

2. In the `sb-trade-drawer (v179 §3.2)` block's `providers`, add `{ provide: EventStream, useValue: new FakeEventStream() },` (`ChartStore` injects it).

3. Replace the case `'summarises the loaded row without requesting data'` with:

```ts
  it('asks only for the compact chart of an open row, never its journal (v255 Handoff 14)', () => {
    mount();
    const backend = TestBed.inject(HttpTestingController);
    backend.expectOne((req) => req.url === '/api/v1/market/chart/AAPL');
    backend.expectNone((req) => req.url.endsWith('/journal'));
  });

  it('fetches a closed row\'s journal and hands it to the compact chart above the fields', () => {
    const el = mount(tradeRow({ status: 'CLOSED', exit_price: 108, closed_at: '2026-10-20T10:00:00Z' }));
    const backend = TestBed.inject(HttpTestingController);
    const entry = { trade_id: 't1', mfe_r: 1.6, mae_r: 0.4, mfe_price: 108, mae_price: 98 };
    backend.expectOne('/api/v1/trades/t1/journal').flush({ journaled: true, entry });
    fixture.detectChanges();
    const chart = fixture.debugElement.query(By.directive(PlanChart)).componentInstance as PlanChart;
    expect([chart.compact(), chart.trade()?.id, chart.journal()]).toEqual([true, 't1', entry]);
    expect(el.querySelector('sb-plan-chart.detail-chart + dl.fields')).not.toBeNull();
  });

  it('drops the reply for an earlier selection and fetches the new one', () => {
    mount(tradeRow({ id: 't1', status: 'CLOSED' }));
    fixture.componentRef.setInput('row', tradeRow({ id: 't2', status: 'CLOSED' }));
    fixture.detectChanges();
    const backend = TestBed.inject(HttpTestingController);
    const [stale] = backend.match('/api/v1/trades/t1/journal');
    expect(stale.cancelled).toBe(true);
    const entry = { trade_id: 't2', mfe_r: 2, mae_r: 0.1 };
    backend.expectOne('/api/v1/trades/t2/journal').flush({ journaled: true, entry });
    fixture.detectChanges();
    expect((fixture.debugElement.query(By.directive(PlanChart)).componentInstance as PlanChart).journal()).toEqual(entry);
  });

  it.each([
    ['an unjournaled trade', { body: { journaled: false, entry: null }, opts: {} }],
    ['a failed request', { body: { error: { code: 'unavailable', message: 'x' } }, opts: { status: 503, statusText: 'x' } }],
  ])('gives the chart no journal for %s, never an error state', (_label, reply) => {
    mount(tradeRow({ status: 'CLOSED' }));
    TestBed.inject(HttpTestingController).expectOne('/api/v1/trades/t1/journal').flush(reply.body, reply.opts);
    fixture.detectChanges();
    expect((fixture.debugElement.query(By.directive(PlanChart)).componentInstance as PlanChart).journal()).toBeNull();
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/trades/why/plan-chart.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts --include src/app/workspaces/plans/plan-detail.spec.ts --include src/app/workspaces/dashboard/trade-drawer.spec.ts`
Expected: FAIL — `trade` is not an input of `PlanChart`; `partialTime` is not exported; the drawer renders no `sb-plan-chart`.

- [ ] **Step 2: `PlanChart` inputs and `partialTime`**

In `frontend/src/app/workspaces/trades/why/plan-chart.ts`:

1. Imports: add `JournalEntry`, `TradeRow` from `../../../api/models`; `import type { StatusEvent } from '../../../stores/trade-detail.store';`.

2. Above `@Component` add:

```ts
/** §1.6: the compact chart's frame in the detail; the full chart keeps 520. */
export const COMPACT_CHART_HEIGHT = 300;

/** Handoff 8: the TP1 fill instant -- the first PARTIAL transition that
 *  carries a time. Null when TP1 never filled; the marker then snaps to the
 *  first bar that reached `banked_exit_price` (V255-6). */
export function partialTime(timeline: readonly StatusEvent[]): string | null {
  return timeline.find((e) => e.status === 'PARTIAL' && e.at !== null)?.at ?? null;
}
```

3. In the template, change `[height]="520"` to `[height]="compact() ? compactHeight : 520"` and the chart line to:

```html
      <sb-trade-chart [data]="chart.data()" [trade]="trade()" [journal]="journal()"
                      [partialAt]="partialAt()" [compact]="compact()"
                      [chartKey]="compact() ? 'compact' : 'trade'" />
```

4. In the class, below `tradeId`, add:

```ts
  /** v255: the row behind the chart -- R basis, fills, ruler (Handoff 8). */
  readonly trade = input<TradeRow | null>(null);
  /** Closed trades: stored excursion prices for the MFE/MAE boxes (D2). */
  readonly journal = input<JournalEntry | null>(null);
  /** `partialTime(store.timeline())`, computed by the page. */
  readonly partialAt = input<string | null>(null);
  /** §1.6: price pane, strip and ruler only (the detail drawer). */
  readonly compact = input(false);

  protected readonly compactHeight = COMPACT_CHART_HEIGHT;
```

- [ ] **Step 3: The two pages**

In `frontend/src/app/workspaces/trades/trade-detail.ts`: change the `./why/plan-chart` import to `import { PlanChart, partialTime } from './why/plan-chart';`, replace the chart tab's `<sb-plan-chart …/>` with

```html
              <sb-plan-chart [ticker]="store.trade()?.ticker ?? null" [tradeId]="store.trade()?.id ?? null"
                             [trade]="store.trade()" [journal]="store.journal()" [partialAt]="partialAt()" />
```

and add to the class, beside `chart`:

```ts
  /** Handoff 8: when TP1 filled, for the chart's TP1 marker. */
  protected readonly partialAt = computed(() => partialTime(this.store.timeline()));
```

In `frontend/src/app/workspaces/plans/plan-detail.ts`: change the import to `import { PlanChart, partialTime } from '../trades/why/plan-chart';`, replace `<sb-plan-chart [ticker]="trade.ticker" [tradeId]="trade.id" />` with

```html
            <sb-plan-chart [ticker]="trade.ticker" [tradeId]="trade.id" [trade]="trade"
                           [journal]="store.journal()" [partialAt]="partialAt()" />
```

and add the same `partialAt` computed to the class, beside `store`.

- [ ] **Step 4: The compact chart in the detail**

In `frontend/src/app/workspaces/dashboard/trade-drawer.ts`:

1. Imports: add `toObservable, toSignal` from `@angular/core/rxjs-interop`; `import { catchError, map, of, startWith, switchMap } from 'rxjs';`; `import { ApiClient } from '../../api/api-client';`; `JournalEntry` to the `../../api/models` import; `import { ChartStore } from '../../stores/chart.store';`; `import { PlanChart } from '../trades/why/plan-chart';`.

2. In `TradeDrawer`'s `@Component`, add `PlanChart` to `imports`, add `providers: [ChartStore],` (its own store: the compact chart never retargets a page's chart), and insert as the template's first element, directly above `<dl class="fields">`:

```html
    <sb-plan-chart class="detail-chart" [ticker]="row().ticker" [tradeId]="row().id"
                   [trade]="row()" [journal]="journal()" [compact]="true" />
```

3. In the class, below `now`, add:

```ts
  private readonly api = inject(ApiClient);
  /** Handoff 14: only a CLOSED row has a stored excursion to box. */
  private readonly journalId = computed(() => (this.row().status === 'CLOSED' ? this.row().id : null));
  /** The closed row's journal for the MFE/MAE boxes. A new selection cancels
   *  the old request and clears the old entry at once; an error or an
   *  unjournaled trade is simply no boxes, never an error on the chart. */
  protected readonly journal = toSignal(
    toObservable(this.journalId).pipe(
      switchMap((id) =>
        id === null
          ? of(null)
          : this.api.tradeJournal(id).pipe(
              map((reply) => (reply.journaled ? reply.entry : null)),
              catchError(() => of(null)),
              startWith(null),
            ),
      ),
    ),
    { initialValue: null as JournalEntry | null },
  );
```

- [ ] **Step 5: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/trades/why/plan-chart.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts --include src/app/workspaces/plans/plan-detail.spec.ts --include src/app/workspaces/dashboard/trade-drawer.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/trades/trades.spec.ts`
Expected: PASS, 0 failed. `dashboard.spec.ts` and `trades.spec.ts` host the drawer (V254-16); if either fails on a missing `EventStream` provider, add the same `{ provide: EventStream, useValue: new FakeEventStream() }` provider there (copy the class from step 1) and record it in the commit message.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/trades/why/plan-chart.ts frontend/src/app/workspaces/trades/why/plan-chart.spec.ts \
  frontend/src/app/workspaces/trades/trade-detail.ts frontend/src/app/workspaces/trades/trade-detail.spec.ts \
  frontend/src/app/workspaces/plans/plan-detail.ts frontend/src/app/workspaces/plans/plan-detail.spec.ts
git commit -m "feat(ui): plan chart gets the trade row, journal and TP1 time on trade and plan pages (V255-10)"
git add frontend/src/app/workspaces/dashboard/trade-drawer.ts frontend/src/app/workspaces/dashboard/trade-drawer.spec.ts
git commit -m "feat(ui): compact trade chart in the detail, closed rows fetch their journal for MFE/MAE boxes (V255-10)"
```

### Task V255-11: Per-chart layer prefs and `sb-chart-toolbar`

**Model:** sonnet — a keyed extension of an existing prefs service and one presentational toolbar with a phone menu; contracts fixed by the ledger and Handoff 5, 7 and 19. The hosts are V255-11b.

**Files:**
- Modify: `frontend/src/app/ui/chart/chart-prefs.ts`
- Modify: `frontend/src/app/ui/chart/chart-prefs.spec.ts`
- Create: `frontend/src/app/ui/chart/chart-toolbar.ts`
- Create: `frontend/src/app/ui/chart/chart-toolbar.component.scss`
- Create: `frontend/src/app/ui/chart/chart-toolbar.spec.ts`
- Modify: `frontend/src/app/ui/chart/trade-chart.ts`
- Modify: `frontend/src/app/ui/chart/trade-chart.spec.ts`

**Interfaces:**
- Consumes: V255-9 `ChartKey`, `TradeChart.visible`, `availableLayers`, `boxes`, `COMPACT_LAYERS`, `renderMarks`; V255-9b `planStrip`.
- Produces (V255-11b, V255-12, V255-15, plan v257 consume): `ChartLayer` gains `'mfeMae'` (default true); `ChartPrefs.visibleFor(key: ChartKey): Signal<Record<ChartLayer, boolean>>` (one cached signal per key; a key with nothing stored follows the global record); `ChartPrefs.toggleFor(key: ChartKey, layer: ChartLayer): void` (stores `sb.chart.layers.<key>`, seeded from the current record); `interface ChartRange {key: string; label: string; window: number}`; `CHART_RANGES` (`3M` 63, `6M` 120, `1Y` 252, `2Y` 500); `DEFAULT_RANGE_KEY = '6M'`; `rangeKeyFor(window: number | null): string | null` (null window → `'6M'`, the server's 120-bar default); `windowFor(key: string): number | null`; `LAYER_LABELS: Record<ChartLayer, string>`; `ChartToolbar` (`sb-chart-toolbar`): inputs `chartKey = input<ChartKey | null>(null)`, `layers = input<readonly ChartLayer[]>([])`, `ranges = input<readonly ChartRange[]>([])`, `range = input<string | null>(null)`; outputs `rangeChange: string`, `fullscreen: void`; protected `menuOpen`. `TradeChart.shownBoxes` (boxes when `visible().mfeMae`, else `[]`).

Rules (spec §4, Handoff 5, 7, 19): toggles are in spec order Plan, MFE/MAE, RSI, MACD, Keltner, VP, each an `aria-pressed` button. Below 640 the toggles collapse into one `Layers` button opening a `role="menu"` of `menuitemcheckbox` items (Escape closes), so the bar stays one row; targets are 44px on a phone or coarse pointer. Empty `layers` hides toggles and `Layers`; empty `ranges` hides the pills (the fullscreen-only bar V255-15 uses). ⤢ emits `fullscreen`; nothing listens until V255-12. Compact never shows a toolbar and keeps `COMPACT_LAYERS` (MFE/MAE forced on).

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/chart/chart-prefs.spec.ts`, append inside `describe('ChartPrefs', …)`:

```ts
  it('shows the MFE/MAE layer by default', () => {
    expect(new ChartPrefs(new Map()).visible()['mfeMae']).toBe(true);
  });

  it('gives each chart its own record, seeded from the global one and remembered', () => {
    const store = new Map<string, string>();
    const prefs = new ChartPrefs(store);
    prefs.toggle('rsi');
    expect(prefs.visibleFor('ticker')()['rsi']).toBe(false);
    prefs.toggleFor('trade', 'macd');
    expect(prefs.visibleFor('trade')()).toMatchObject({ macd: false, rsi: false });
    expect(prefs.visibleFor('ticker')()['macd']).toBe(true);
    expect(JSON.parse(store.get('sb.chart.layers.trade')!)['macd']).toBe(false);
    expect(new ChartPrefs(store).visibleFor('trade')()['macd']).toBe(false);
  });

  it('hands out one signal per key and ignores a corrupt per-chart value', () => {
    const prefs = new ChartPrefs(new Map([['sb.chart.layers.gallery', '{oops']]));
    expect(prefs.visibleFor('gallery')).toBe(prefs.visibleFor('gallery'));
    expect(prefs.visibleFor('gallery')()['macd']).toBe(true);
  });
```

Create `frontend/src/app/ui/chart/chart-toolbar.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { Viewport, ViewportService } from '../breakpoints';
import { componentCss } from '../testing/component-css';
import { viewportStub } from '../testing/viewport-stub';
import { CHART_PREFS_STORE, ChartPrefs } from './chart-prefs';
import { CHART_RANGES, ChartToolbar, rangeKeyFor, windowFor } from './chart-toolbar';

function mount(viewport: Viewport, inputs: Record<string, unknown>) {
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      { provide: ViewportService, useValue: viewportStub(viewport, { finePointer: viewport !== 'xs' }) },
      { provide: CHART_PREFS_STORE, useValue: new Map<string, string>() },
    ],
  });
  const fixture = TestBed.createComponent(ChartToolbar);
  for (const [k, v] of Object.entries(inputs)) fixture.componentRef.setInput(k, v);
  fixture.detectChanges();
  const el = fixture.nativeElement as HTMLElement;
  const texts = (sel: string) => [...el.querySelectorAll(sel)].map((b) => b.textContent!.trim());
  return { fixture, el, texts };
}

const FULL = { chartKey: 'trade', layers: ['plan', 'mfeMae', 'rsi'], ranges: CHART_RANGES, range: '6M' };

describe('sb-chart-toolbar (v255 §4)', () => {
  it('toggles this chart\'s layers only, as pressed buttons in spec order', () => {
    const { fixture, el, texts } = mount('lg', FULL);
    expect(texts('.toggle')).toEqual(['Plan', 'MFE/MAE', 'RSI']);
    const rsi = el.querySelectorAll<HTMLButtonElement>('.toggle')[2];
    expect(rsi.getAttribute('aria-pressed')).toBe('true');
    rsi.click();
    fixture.detectChanges();
    expect(rsi.getAttribute('aria-pressed')).toBe('false');
    const prefs = TestBed.inject(ChartPrefs);
    expect([prefs.visibleFor('trade')()['rsi'], prefs.visibleFor('ticker')()['rsi']]).toEqual([false, true]);
  });

  it('marks the active range and emits the picked one', () => {
    const { fixture, el, texts } = mount('lg', FULL);
    expect(texts('.pill')).toEqual(['3M', '6M', '1Y', '2Y']);
    expect(el.querySelector('.pill.active')!.textContent!.trim()).toBe('6M');
    const picked: string[] = [];
    fixture.componentInstance.rangeChange.subscribe((k) => picked.push(k));
    el.querySelectorAll<HTMLButtonElement>('.pill')[2].click();
    expect(picked).toEqual(['1Y']);
  });

  it('collapses the toggles into a Layers menu below 640px; Escape closes it', () => {
    const { fixture, el, texts } = mount('xs', FULL);
    expect(el.querySelector('.toggles')).toBeNull();
    expect(texts('.pill')).toHaveLength(4);
    el.querySelector<HTMLButtonElement>('.layers-menu > button')!.click();
    fixture.detectChanges();
    expect(texts('[role="menu"] [role="menuitemcheckbox"]')).toEqual(['Plan', 'MFE/MAE', 'RSI']);
    el.querySelectorAll<HTMLButtonElement>('[role="menuitemcheckbox"]')[1].click();
    fixture.detectChanges();
    expect(TestBed.inject(ChartPrefs).visibleFor('trade')()['mfeMae']).toBe(false);
    el.querySelector('[role="menu"]')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    fixture.detectChanges();
    expect(el.querySelector('[role="menu"]')).toBeNull();
  });

  it('is a fullscreen-only bar with no layers and no ranges, and emits fullscreen', () => {
    const { fixture, el } = mount('lg', {});
    expect(el.querySelectorAll('button')).toHaveLength(1);
    let opened = 0;
    fixture.componentInstance.fullscreen.subscribe(() => (opened += 1));
    el.querySelector<HTMLButtonElement>('button.fullscreen')!.click();
    expect(opened).toBe(1);
  });

  it('keeps one row with 44px targets on a phone', () => {
    const css = componentCss('app/ui/chart/chart-toolbar.ts');
    expect(css).toMatch(/\.bar\s*\{[^}]*flex-wrap:\s*nowrap/);
    expect(css).toMatch(/min-height:\s*44px/);
  });
});

describe('rangeKeyFor / windowFor', () => {
  it('maps windows to pills, a null window to the server default 6M', () => {
    expect([rangeKeyFor(null), rangeKeyFor(252), rangeKeyFor(77)]).toEqual(['6M', '1Y', null]);
    expect([windowFor('3M'), windowFor('2Y'), windowFor('5Y')]).toEqual([63, 500, null]);
  });
});
```

In `frontend/src/app/ui/chart/trade-chart.spec.ts`, inside `describe('TradeChart speaks R (v255 §1)', …)`, change the expectation in `'lists every layer the payload can draw, hidden ones included'` to `toEqual(['plan', 'mfeMae', 'rsi'])`, and append:

```ts
  it('obeys its own chart key: hiding MFE/MAE on the trade chart drops the boxes there only', () => {
    const { fixture, cmp } = mount('lg', true);
    const marks = () => (fixture.componentInstance as unknown as { marks: unknown[] }).marks.length;
    expect(marks()).toBe(6);
    TestBed.inject(ChartPrefs).toggleFor('trade', 'mfeMae');
    fixture.detectChanges();
    expect(cmp['shownBoxes']()).toEqual([]);
    expect(marks()).toBe(2);
    expect(TestBed.inject(ChartPrefs).visibleFor('ticker')()['mfeMae']).toBe(true);
  });

  it('keeps the boxes in compact whatever the compact key stores', () => {
    const { fixture, cmp } = mount('lg', true, { compact: true });
    TestBed.inject(ChartPrefs).toggleFor('compact', 'mfeMae');
    fixture.detectChanges();
    expect(cmp['shownBoxes']()).toHaveLength(2);
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/chart-prefs.spec.ts --include src/app/ui/chart/chart-toolbar.spec.ts --include src/app/ui/chart/trade-chart.spec.ts`
Expected: FAIL — no `visibleFor`, no `./chart-toolbar`, no `shownBoxes`.

- [ ] **Step 2: Per-chart prefs**

In `frontend/src/app/ui/chart/chart-prefs.ts`:

1. `export type ChartLayer = 'macd' | 'rsi' | 'keltner' | 'volumeProfile' | 'plan' | 'mfeMae';` and add `mfeMae: true,` to `DEFAULT_LAYERS`. Add `computed` to the `@angular/core` import. Below `STORAGE_KEY`:

```ts
/** v255 Handoff 7: one record per chart, `sb.chart.layers.<key>`. */
const CHART_KEYS: readonly ChartKey[] = ['trade', 'ticker', 'gallery', 'compact', 'fullscreen'];
const keyStorage = (key: ChartKey) => `${STORAGE_KEY}.${key}`;
```

2. Turn `loadInitial()` into a parser of one stored value (same validation, unknown keys dropped) and use it for both records:

```ts
  /** A stored record, validated layer by layer; null when absent or corrupt. */
  private parse(stored: string | undefined): Record<ChartLayer, boolean> | null {
    if (!stored) return null;
    try {
      const parsed = JSON.parse(stored);
      if (typeof parsed !== 'object' || parsed === null) return null;
      const result: Record<ChartLayer, boolean> = { ...DEFAULT_LAYERS };
      for (const layer of Object.keys(DEFAULT_LAYERS) as ChartLayer[]) {
        if (typeof parsed[layer] === 'boolean') result[layer] = parsed[layer];
      }
      return result;
    } catch {
      return null; // corrupt JSON: ignore it
    }
  }
```

In the constructor, replace `const loaded = this.loadInitial();` with `const loaded = this.parse(this.store.get(STORAGE_KEY)) ?? { ...DEFAULT_LAYERS };`, delete `loadInitial`, and add the keyed state:

```ts
  private readonly perKey = signal<Partial<Record<ChartKey, Record<ChartLayer, boolean>>>>({});
  private readonly keyed = new Map<ChartKey, Signal<Record<ChartLayer, boolean>>>();
```

with, at the end of the constructor:

```ts
    const seeded: Partial<Record<ChartKey, Record<ChartLayer, boolean>>> = {};
    for (const key of CHART_KEYS) {
      const record = this.parse(this.store.get(keyStorage(key)));
      if (record) seeded[key] = record;
    }
    this.perKey.set(seeded);
```

(Declare `perKey` and `keyed` before the constructor body runs: as fields they initialise first.)

3. Add below `toggle`:

```ts
  /** This chart's record; a chart with nothing stored follows the global one. */
  visibleFor(key: ChartKey): Signal<Record<ChartLayer, boolean>> {
    let record = this.keyed.get(key);
    if (!record) {
      record = computed(() => this.perKey()[key] ?? this.visibilitySignal());
      this.keyed.set(key, record);
    }
    return record;
  }

  toggleFor(key: ChartKey, layer: ChartLayer): void {
    const current = this.visibleFor(key)();
    const next = { ...current, [layer]: !current[layer] };
    this.store.set(keyStorage(key), JSON.stringify(next));
    this.perKey.update((all) => ({ ...all, [key]: next }));
  }
```

- [ ] **Step 3: The toolbar**

Create `frontend/src/app/ui/chart/chart-toolbar.ts`:

```ts
import { ChangeDetectionStrategy, Component, computed, inject, input, output, signal } from '@angular/core';

import { ViewportService } from '../breakpoints';
import { ChartKey, ChartLayer, ChartPrefs } from './chart-prefs';

/** v255 §4 -- one toolbar for every full-size chart: range pills, overlay
 *  toggles remembered per chart (Handoff 7), fullscreen. Below 640 the
 *  toggles fold into a Layers menu so the bar stays one row. */
export interface ChartRange { key: string; label: string; window: number; }

export const CHART_RANGES: readonly ChartRange[] = [
  { key: '3M', label: '3M', window: 63 },
  { key: '6M', label: '6M', window: 120 },
  { key: '1Y', label: '1Y', window: 252 },
  { key: '2Y', label: '2Y', window: 500 },
];
/** The server's DEFAULT_WINDOW (120 bars) is the 6M pill. */
export const DEFAULT_RANGE_KEY = '6M';

export const LAYER_LABELS: Record<ChartLayer, string> = {
  plan: 'Plan', mfeMae: 'MFE/MAE', rsi: 'RSI', macd: 'MACD', keltner: 'Keltner', volumeProfile: 'VP',
};

export function rangeKeyFor(window: number | null): string | null {
  if (window === null) return DEFAULT_RANGE_KEY;
  return CHART_RANGES.find((r) => r.window === window)?.key ?? null;
}

export function windowFor(key: string): number | null {
  return CHART_RANGES.find((r) => r.key === key)?.window ?? null;
}

@Component({
  selector: 'sb-chart-toolbar',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './chart-toolbar.component.scss',
  template: `
    <div class="bar" role="toolbar" aria-label="Chart controls">
      @if (ranges().length) {
        <div class="ranges" role="group" aria-label="Range">
          @for (r of ranges(); track r.key) {
            <button type="button" class="pill" [class.active]="r.key === range()"
                    [attr.aria-pressed]="r.key === range()" (click)="rangeChange.emit(r.key)">{{ r.label }}</button>
          }
        </div>
      }
      @if (layers().length) {
        @if (phone()) {
          <div class="layers-menu">
            <button type="button" class="btn" aria-haspopup="menu" [attr.aria-expanded]="menuOpen()"
                    (click)="menuOpen.set(!menuOpen())">Layers</button>
            @if (menuOpen()) {
              <div class="menu" role="menu" aria-label="Layers" (keydown.escape)="menuOpen.set(false)">
                @for (l of layers(); track l) {
                  <button type="button" role="menuitemcheckbox" class="item" [attr.aria-checked]="on()[l]"
                          (click)="toggle(l)">{{ labels[l] }}</button>
                }
              </div>
            }
          </div>
        } @else {
          <div class="toggles" role="group" aria-label="Overlays">
            @for (l of layers(); track l) {
              <button type="button" class="btn toggle" [attr.aria-pressed]="on()[l]" (click)="toggle(l)">{{ labels[l] }}</button>
            }
          </div>
        }
      }
      <button type="button" class="btn fullscreen" aria-label="Fullscreen" (click)="fullscreen.emit()">⤢</button>
    </div>
  `,
})
export class ChartToolbar {
  /** Null only for a bar with no layers (the overview's fullscreen-only bar). */
  readonly chartKey = input<ChartKey | null>(null);
  readonly layers = input<readonly ChartLayer[]>([]);
  readonly ranges = input<readonly ChartRange[]>([]);
  readonly range = input<string | null>(null);
  readonly rangeChange = output<string>();
  readonly fullscreen = output<void>();

  private readonly prefs = inject(ChartPrefs);
  protected readonly phone = inject(ViewportService).isPhone;
  protected readonly menuOpen = signal(false);
  protected readonly labels = LAYER_LABELS;
  protected readonly on = computed<Partial<Record<ChartLayer, boolean>>>(() => {
    const key = this.chartKey();
    return key ? this.prefs.visibleFor(key)() : {};
  });

  protected toggle(layer: ChartLayer): void {
    const key = this.chartKey();
    if (key) this.prefs.toggleFor(key, layer);
  }
}
```

Create `frontend/src/app/ui/chart/chart-toolbar.component.scss`:

```scss
@use 'sb' as *;

:host { display: block; min-width: 0; }

.bar {
  display: flex;
  flex-wrap: nowrap;
  align-items: center;
  gap: var(--space-6);
  min-width: 0;
  padding: var(--space-4) 0;
}

.ranges, .toggles { display: flex; gap: var(--space-2); min-width: 0; }
.toggles { flex-wrap: wrap; }

.pill, .btn, .item {
  min-height: 32px;
  min-width: 32px;
  padding: 0 var(--space-8);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-muted);
  font-size: var(--text-micro);
  cursor: pointer;
}

.pill.active, .toggle[aria-pressed='true'], .item[aria-checked='true'] {
  border-color: var(--accent);
  color: var(--text);
}

.fullscreen { margin-left: auto; }

.layers-menu { position: relative; }

.menu {
  position: absolute;
  z-index: 3;
  top: calc(100% + var(--space-2));
  right: 0;
  display: grid;
  min-width: 160px;
  padding: var(--space-4);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--surface-raised);
}

.item { text-align: left; border-color: transparent; }

@include phone {
  .pill, .btn, .item { min-height: 44px; min-width: 44px; }
}

@include coarse-pointer {
  .pill, .btn, .item { min-height: 44px; min-width: 44px; }
}
```

- [ ] **Step 4: `TradeChart` reads its own key**

In `frontend/src/app/ui/chart/trade-chart.ts`:

1. Add `mfeMae: true` to `COMPACT_LAYERS` (compact has no toolbar, so the boxes are forced on, Handoff 14).
2. Change `visible` to `computed(() => (this.compact() ? COMPACT_LAYERS : this.prefs.visibleFor(this.chartKey())()))`.
3. Below `boxes`, add `protected readonly shownBoxes = computed(() => (this.visible().mfeMae ? this.boxes() : []));` and use `this.shownBoxes()` instead of `this.boxes()` in `renderMarks` and in `planStrip`'s phone extras; in the repaint effect, track `this.shownBoxes();` in place of `this.boxes();`.
4. In `availableLayers`, after the `plan` push add `if (this.boxes().length > 0) layers.push('mfeMae');`.

- [ ] **Step 5: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/chart-prefs.spec.ts --include src/app/ui/chart/chart-toolbar.spec.ts --include src/app/ui/chart/trade-chart.spec.ts --include src/app/workspaces/trades/why/plan-chart.spec.ts`
Expected: PASS, 0 failed (`plan-chart.spec.ts` is unchanged here and must stay green: no host binds `chartKey` yet, so every chart reads `'trade'`).

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/chart/chart-prefs.ts frontend/src/app/ui/chart/chart-prefs.spec.ts
git commit -m "feat(ui): chart layer prefs per chart, MFE/MAE layer (V255-11)"
git add frontend/src/app/ui/chart/chart-toolbar.ts frontend/src/app/ui/chart/chart-toolbar.component.scss \
  frontend/src/app/ui/chart/chart-toolbar.spec.ts frontend/src/app/ui/chart/trade-chart.ts frontend/src/app/ui/chart/trade-chart.spec.ts
git commit -m "feat(ui): sb-chart-toolbar -- range pills, per-chart toggles, Layers menu below 640, fullscreen (V255-11)"
```

### Task V255-11b: Chart toolbar on the trade, plan, ticker and gallery charts

**Model:** sonnet — binding a finished toolbar into three hosts with one range helper pair; no new logic.

**Files:**
- Modify: `frontend/src/app/workspaces/trades/why/plan-chart.ts`
- Modify: `frontend/src/app/workspaces/trades/why/plan-chart.spec.ts`
- Modify: `frontend/src/app/workspaces/watchlist/ticker-detail.ts`
- Modify: `frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts`
- Modify: `frontend/src/app/workspaces/gallery/gallery.ts`

**Interfaces:**
- Consumes: V255-11 `ChartToolbar`, `CHART_RANGES`, `rangeKeyFor`, `windowFor`; V255-9 `TradeChart.availableLayers`, `chartKey`; V255-10 `PlanChart.compact`; `ChartStore.window()`, `setWindow(window)`.
- Produces (V255-12 edits the same two host templates): `PlanChart` and `TickerDetail` each gain private `tradeChart = viewChild(TradeChart)`, protected `layers` (the chart's `availableLayers`), `ranges = CHART_RANGES`, `range = computed(() => rangeKeyFor(chart.window()))`, `setRange(key)`; the toolbar sits directly above the chart container (in `TickerDetail` as a second `page-primary` child); `PlanChart` shows none in compact. ⤢ is not bound yet (V255-12).

Rules (spec §4, Handoff 5, 19): chart keys `'trade'` (trade and plan pages), `'ticker'`, `'gallery'`; a range pill calls `ChartStore.setWindow`, which reloads the frame (the chart keeps its instance; `render()` fits the new frame); a null window shows `6M` active.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/workspaces/trades/why/plan-chart.spec.ts`, add `import { ChartToolbar } from '../../../ui/chart/chart-toolbar';` and append inside `describe('PlanChart', …)`:

```ts
  it('puts the toolbar over the full chart: the payload\'s layers, and a range pill reloads the window', () => {
    const fixture = mount('AAPL', ID);
    chartRequest().flush(RESPONSE);
    fixture.detectChanges();
    const bar = fixture.debugElement.query(By.directive(ChartToolbar)).componentInstance as ChartToolbar;
    expect([bar.chartKey(), bar.layers(), bar.range()])
      .toEqual(['trade', ['plan', 'rsi', 'macd', 'keltner', 'volumeProfile'], '6M']);
    bar.rangeChange.emit('1Y');
    fixture.detectChanges();
    const reload = backend.expectOne((req) => req.url === '/api/v1/market/chart/AAPL');
    expect(reload.request.params.get('window')).toBe('252');
  });

  it('has no toolbar in compact', () => {
    const fixture = mount('AAPL', ID);
    fixture.componentRef.setInput('compact', true);
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).querySelector('sb-chart-toolbar')).toBeNull();
  });
```

In `frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts`, give the stub the new input — `class ChartStub { readonly data = input<unknown>(null); readonly chartKey = input<string>('trade'); }` — and append inside `describe('TickerDetail on sb-page …', …)`:

```ts
  it('puts the chart toolbar above the chart; a range pill sets the window (v255 §4)', () => {
    const fixture = mountDetail();
    const primary = [...el(fixture).querySelectorAll('[page-primary]')].map((n) => n.tagName.toLowerCase());
    expect(primary.slice(0, 2)).toEqual(['sb-chart-toolbar', 'sb-chart-container']);
    el(fixture).querySelectorAll<HTMLButtonElement>('sb-chart-toolbar .pill')[0].click();
    expect(TestBed.inject(ChartStore).window()).toBe(63);
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/trades/why/plan-chart.spec.ts --include src/app/workspaces/watchlist/ticker-detail.spec.ts`
Expected: FAIL — no `sb-chart-toolbar` on either host.

- [ ] **Step 2: The hosts**

In `frontend/src/app/workspaces/trades/why/plan-chart.ts`: import `viewChild` from `@angular/core` and `import { CHART_RANGES, ChartToolbar, rangeKeyFor, windowFor } from '../../../ui/chart/chart-toolbar';`; add `ChartToolbar` to `imports`; insert above `<sb-chart-container`:

```html
    @if (!compact()) {
      <sb-chart-toolbar [chartKey]="'trade'" [layers]="layers()" [ranges]="ranges" [range]="range()"
                        (rangeChange)="setRange($event)" />
    }
```

and add to the class:

```ts
  private readonly tradeChart = viewChild(TradeChart);
  /** v255 §4: the toggles are the layers this payload can draw. */
  protected readonly layers = computed(() => this.tradeChart()?.availableLayers() ?? []);
  protected readonly ranges = CHART_RANGES;
  protected readonly range = computed(() => rangeKeyFor(this.chart.window()));

  protected setRange(key: string): void {
    this.chart.setWindow(windowFor(key));
  }
```

In `frontend/src/app/workspaces/watchlist/ticker-detail.ts`: the same imports (`../../ui/chart/chart-toolbar`), `ChartToolbar` in `imports`, the same four class members plus `setRange`, `[chartKey]="'ticker'"` on `<sb-trade-chart>`, and directly above `<sb-chart-container page-primary …>`:

```html
      <sb-chart-toolbar page-primary [chartKey]="'ticker'" [layers]="layers()" [ranges]="ranges"
                        [range]="range()" (rangeChange)="setRange($event)" />
```

In `frontend/src/app/workspaces/gallery/gallery.ts`: import `ChartLayer` from `../../ui/chart/chart-prefs` and `CHART_RANGES, ChartToolbar` from `../../ui/chart/chart-toolbar`; add `ChartToolbar` to `imports`; add `protected readonly galleryLayers: readonly ChartLayer[] = ['plan', 'rsi'];` and `protected readonly galleryRanges = CHART_RANGES;`; in the "Trade chart (axis, grid, tick text and tooltip)" panel put `<sb-chart-toolbar [chartKey]="'gallery'" [layers]="galleryLayers" [ranges]="galleryRanges" range="6M" />` above its `sb-chart-container` and add `[chartKey]="'gallery'"` to that `<sb-trade-chart>`.

- [ ] **Step 3: Run the task's specs**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/trades/why/plan-chart.spec.ts --include src/app/workspaces/watchlist/ticker-detail.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts --include src/app/workspaces/plans/plan-detail.spec.ts --include src/app/workspaces/gallery/gallery.spec.ts`
Expected: PASS, 0 failed (`gallery.spec.ts` only if it exists).

- [ ] **Step 4: Commit**

```bash
git add frontend/src/app/workspaces/trades/why/plan-chart.ts frontend/src/app/workspaces/trades/why/plan-chart.spec.ts \
  frontend/src/app/workspaces/watchlist/ticker-detail.ts frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts \
  frontend/src/app/workspaces/gallery/gallery.ts
git commit -m "feat(ui): chart toolbar on the trade, plan, ticker and gallery charts (V255-11b)"
```

