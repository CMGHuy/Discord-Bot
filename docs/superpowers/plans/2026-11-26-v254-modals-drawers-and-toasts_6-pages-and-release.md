# v254 Part 6 — Pages and release: Dashboard/Trades, Calendar/Research, the six-width audit, the release

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v254-modals-drawers-and-toasts-design.md](../specs/2026-11-26-v254-modals-drawers-and-toasts-design.md) (§1.3, §1.4, Tests "Layout audit")
**Index:** [2026-11-26-v254-modals-drawers-and-toasts_0-index.md](2026-11-26-v254-modals-drawers-and-toasts_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and the `## Handoff` decisions (here 2, 8, 12, 13, 14, 19, 20, 22) bind every task below.

Tasks V254-16, V254-17, V254-18, strictly in id order, after Part 5
(V254-14 folds the live column; V254-15 gives `DataTable.selection`).
V254-18 also waits for V253-19 (same audit files). The ledger is at its
20-row cap: none of these tasks may split.

Every frontend path is the **post-v252/v253** form (Part 4's preamble):
component styles in `<base>.component.scss` via `styleUrl`, specs read them
with `componentCss('app/…', selector?)`, `MotionService.animate()` only,
`sb-async` takes `shape` (required) and `size` (V253-8) and has no
`staleAsOf`/`skeletonRows`/`skeletonCols` (V253-8/9). Line numbers quoted from
`main` shift after v252/v253: find code by its text. Where a v253 task added
lines to a file edited here (V253-14's `markSeen` on open in
`trade-drawer.ts`, `rowAttention` bindings), **keep every one of them**.

Contracts consumed from Part 4 (`_4-detail-core.md`, `_4b-split-divider.md`):
`SelectionModel` (`ui/selection.ts`; `selected`, `select`, `clear`, `next`,
`prev`, `vanished`, `stepper`); `SplitHost` (`sb-split-host`: inputs
`selection`, `heading`, `pageKey`, `drawerClass`; output `closed`, fired only
for a close the user made; projection `[split-list]`; directives
`SplitDetail` = `ng-template[sbSplitDetail] let-id`, `SplitHeader` =
`ng-template[sbSplitHeader] let-id`; host classes `split`, `open`; pane
`section.pane` with `.step-prev`/`.step-next`/`button.close`; vanished copy
`.vanished` + `button.vanished-close`); the drawer's `.step-prev`,
`.step-next`, `button.close`, `div.grab`; `sb-split-divider`. From Part 5
(ledger only): `DataTable.selection = input<SelectionModel | null>(null)`
(the grid keyboard; ids are the table's `rowKey` values), row ids
`row-<rowKey>`; `aside.live-column.folded` at 56px.

**Selection ids are row keys.** Dashboard and Trades key rows as
`` `${row.id}:${row.leg_index}` `` (two legs share a trade id), and
`DataTable` matches `selection` against `rowKey`, so each page's
`SelectionModel` holds `rowKey(row)`, not `row.id` (Handoff 19 says "ids";
the `?trade=` URL parameter still carries the trade id).

In jsdom `ViewportService` reads `window.innerWidth` (1024, `md`) and there
is no `ResizeObserver`, so every page spec below runs `sb-split-host` in
drawer mode; split mode is pinned by `split-host.spec.ts` (Part 4) and seen
in each task's browser step.

Frontend specs run with
`node frontend/scripts/ng-test.mjs frontend --include <spec>` (path relative
to `frontend/`); Python with `python scripts/dev/testrun.py file <test>`;
the audit lib with `node --test frontend/scripts/layout-audit-lib.test.mjs`.
No task runs the full suite or the whole frontend run; CI does. Browser
steps use Playwright only (`frontend/scripts/browse.mjs`,
`layout-audit.mjs`) on a local instance built from `.env`; the persistent
profile signs in with `node frontend/scripts/browse.mjs login --base <local>`
or the audit's own `.env` fallback; no credential is ever printed or put on
a command line.

# Phase 6 — Pages and release

### Task V254-16: Dashboard and Trades: the trade drawer becomes split detail content

**Model:** sonnet — wiring two pages onto Part 4's host; every contract is in the ledger and Handoff 19 fixes the shape.

**Files:**
- Modify (under `frontend/src/app/workspaces/`): `dashboard/trade-drawer.ts` + `.component.scss` + `.spec.ts`, `dashboard/positions-table.ts` + `.spec.ts`, `dashboard/dashboard.ts` + `.spec.ts`, `trades/trades.ts` + `.spec.ts`
- Create: `dashboard/trade-drawer.trade-drawer-header.component.scss` (second styled component; V252-14's gate accepts `./<base>.<anything>.component.scss`)

**Interfaces:**
- Consumes: V254-11 `SelectionModel`; V254-12/13 `SplitHost`, `SplitDetail`, `SplitHeader`; V254-15 `DataTable.selection`.
- Produces: `TradeDrawer` (`sb-trade-drawer`: input `row`, output `actionDone`; no `sb-drawer`, no `closed`); `TradeDrawerHeader` (`sb-trade-drawer-header`, input `row`, host class `paper-marker-row`); `PositionsTable.selection = input<SelectionModel | null>(null)` and `PositionsTable.rows` made public (read-only `Signal<TradeRow[]>`).

Shape (Handoff 19): `trade-drawer.ts` keeps its five exports. Each page
builds one `SelectionModel` over its rows' keys; `drawerTrade()` becomes a
computed over it. The Dashboard's rows come from two stores (the positions
table's own `TradesStore`, and `recent`), so it remembers the row it opened:
one opened from Activity or a `?trade=` link is appended to the ids and keeps
showing; one that was in the positions table and leaves it shows the vanished
copy (§1.4). Stepping leaves the URL alone; Back still closes.

- [ ] **Step 1: Write the failing specs**

`trade-drawer.spec.ts`: import `TradeDrawerHeader`. Replace the cases
`'opens a drawer headed by the ticker, marked as a paper trade'`,
`'explains the paper marker in a hint, not a native title (v194 A3)'` and
`'reports the close the drawer makes'` with:

```ts
  it('is detail content: no drawer, no dialog, no closed output of its own (v254 §1.3)', () => {
    const el = mount();
    expect(el.querySelector('sb-drawer, dialog')).toBeNull();
    expect(el.querySelector('dl.fields')).not.toBeNull();
    expect('closed' in fixture.componentInstance).toBe(false);
  });

  it('marks the trade as paper in its own header piece, explained in a hint (v194 A3)', () => {
    const header = TestBed.createComponent(TradeDrawerHeader);
    header.componentRef.setInput('row', tradeRow());
    header.detectChanges();
    const el = header.nativeElement as HTMLElement;
    expect(el.classList).toContain('paper-marker-row');
    expect(el.querySelector('.paper-marker')!.textContent!.trim()).toBe(PAPER_MARKER);
    expect(PAPER_MARKER).toBe('Paper trade');
    expect(el.querySelector('.paper-marker')!.hasAttribute('title')).toBe(false);
    expect(el.querySelector('sb-hint [role="tooltip"]')!.textContent!.trim()).toBe(PAPER_HINT);
  });
```

Every `componentCss('app/workspaces/dashboard/trade-drawer.ts')` there gains
`'sb-trade-drawer'` (two components: it throws `/pass the selector/`
otherwise). The opt-in browser case's `page.setContent` wraps the content:
`${el.outerHTML}` becomes `<dialog>${el.outerHTML}</dialog>`.

`positions-table.spec.ts` (add `signal` to the `@angular/core` import;
`import { By } from '@angular/platform-browser'`,
`import { DataTable } from '../../ui/data-table/data-table'`,
`import { SelectionModel } from '../../ui/selection'`):

```ts
  it('hands the page selection to its table and shows its rows to the page (v254 V254-16)', () => {
    const selection = new SelectionModel(signal<readonly string[]>([]));
    const f = mount({ selection });
    const table = f.debugElement.query(By.directive(DataTable)).componentInstance as DataTable<unknown>;
    expect(table.selection()).toBe(selection);
    expect(f.componentInstance.rows()).toEqual([]);
  });

  it('passes no selection when the page gives none', () => {
    const table = mount().debugElement.query(By.directive(DataTable)).componentInstance as DataTable<unknown>;
    expect(table.selection()).toBeNull();
  });
```

`dashboard.spec.ts`: replace the `drawer` helper above
`describe('Dashboard trade drawer (v179 §3.2)'` (import `TradesStore` from
`'../../stores/trades.store'`):

```ts
/** The open trade's drawer: sb-split-host's sb-drawer, once it holds a trade (drawer mode in jsdom). */
const drawer = (harness: RouterTestingHarness): HTMLElement | null => {
  const host = harness.routeNativeElement!.querySelector('sb-split-host.positions-split');
  return host?.querySelector('sb-trade-drawer') ? host.querySelector<HTMLElement>('sb-drawer') : null;
};

async function answerPositions(harness: RouterTestingHarness, backend: HttpTestingController, rows: TradeRow[]) {
  for (const req of backend.match((r) => r.url === '/api/v1/trades' && r.params.has('status'))) {
    req.flush({ items: rows, total: rows.length, page: 1, per_page: 20 });
  }
  await settled(harness);
}
```

and add to that describe:

```ts
  it('steps through the open positions and says when the open one leaves the table (v254 §1.4)', async () => {
    const { harness, backend, location } = await routed('/dashboard');
    await answer(harness, backend, []);
    const table = harness.routeDebugElement!.query(By.directive(PositionsTable));
    const p1 = tradeRow({ id: 'p1', ticker: 'HOOD', status: 'ACTIVE' });
    const p2 = tradeRow({ id: 'p2', ticker: 'PLTR', status: 'ACTIVE' });
    table.injector.get(TradesStore).load();
    await answerPositions(harness, backend, [p1, p2]);
    (table.componentInstance as PositionsTable).rowActivate.emit(p1);
    await settled(harness);
    expect(drawer(harness)!.querySelector('header sb-trade-drawer-header .paper-marker')!.textContent!.trim()).toBe('Paper trade');
    drawer(harness)!.querySelector<HTMLButtonElement>('.step-next')!.click();
    await settled(harness);
    expect(drawer(harness)!.querySelector('header h2')!.textContent!.trim()).toBe('PLTR');
    expect(location.path()).toBe('/dashboard?trade=p1');
    table.injector.get(TradesStore).load();
    await answerPositions(harness, backend, [p1]);
    const host = harness.routeNativeElement!.querySelector('sb-split-host.positions-split')!;
    expect(host.querySelector('.vanished')!.textContent).toContain('This item is no longer in the list');
    expect(host.querySelector('sb-trade-drawer')).toBeNull();
  });
```

In `describe('Dashboard on sb-page (v195 Phase 4)')` the primary-slot line becomes
`expect(el.querySelector('sb-page div.primary.slot > sb-split-host.positions-split sb-panel.positions-panel')).not.toBeNull();`.

`trades.spec.ts`, in `describe('Trades row click vs the # link')`:

```ts
  it('steps the overview to the next row with ‹ › (v254 §1.1)', () => {
    const el = renderLegRows([row({ id: 'a1', ticker: 'AAA' }), row({ id: 'b2', ticker: 'BBB' })]);
    (el.querySelector('tbody tr') as HTMLElement).click();
    TestBed.tick();
    const drawer = el.querySelector('sb-split-host.trades-split sb-drawer')!;
    expect(drawer.querySelector('header h2')!.textContent!.trim()).toBe('AAA');
    drawer.querySelector<HTMLButtonElement>('.step-next')!.click();
    TestBed.tick();
    expect(drawer.querySelector('header h2')!.textContent!.trim()).toBe('BBB');
    expect(drawer.querySelector('sb-trade-drawer')).not.toBeNull();
  });
```

and in `describe('Trades on a phone (v179 §3.1)')`:

```ts
  it('opens one drawer on a phone tap, the table’s own, never the page detail too', () => {
    const fixture = renderPhone([row({})]);
    openRowDrawer(tradesTable(fixture));
    fixture.detectChanges();
    const open = (fixture.nativeElement as HTMLElement).querySelectorAll('sb-drawer dialog[open]');
    expect(open).toHaveLength(1);
    expect(open[0].closest('sb-drawer')!.classList).toContain('row-drawer');
  });
```

- [ ] **Step 2: Run them to see them fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/dashboard/trade-drawer.spec.ts \
  --include src/app/workspaces/dashboard/positions-table.spec.ts \
  --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/trades/trades.spec.ts
```
Expected: FAIL — no `TradeDrawerHeader`, no `selection` input, no split host.

- [ ] **Step 3: Make the trade drawer content, with a header piece**

`trade-drawer.ts`: drop the `Drawer` import; the component's `imports: [...]`
loses `Drawer` and `Hint` (the header piece takes `Hint`). In the
template delete the opening `<sb-drawer [open]="true" [heading]="row().ticker" (closed)="closed.emit()">`,
the whole `<span drawer-header class="paper-marker-row">…</span>` and the
closing `</sb-drawer>`; `dl.fields` and `div.drawer-actions` stay as they are,
now at the template's top level. Replace the class docstring with:

```ts
/**
 * One trade, summarised — v179 §3.2, as `sb-split-host` detail content
 * (v254 §1.3): the page owns the drawer or the split pane, this component the
 * fields and the actions; `actionDone` says a row action changed the trade.
 * The "Paper trade" marker is `sb-trade-drawer-header`, in the host's header.
 */
```

and the class (and add the header piece below it) with:

```ts
export class TradeDrawer {
  readonly row = input.required<TradeRow>();
  readonly actionDone = output<void>();

  private readonly connection = inject(ConnectionStore);
  private readonly now = inject(CLOCK);

  /** v194 A4: the Dashboard chips count each realised leg. */
  protected readonly legHelp = computed(() => legExplanation(this.row(),
    'On this page win rate and N count each realised leg as its own trade; Analytics counts plans.'));
  protected readonly fields = computed(() =>
    tradeDrawerFields(this.row(), this.connection.currency(), this.now()));
}

/** The header marker for one trade (v194 A3): the bot only paper-trades, so
 *  a detail that looks like a position ticket says so, with a hint (a native
 *  title never shows on a phone). */
@Component({
  selector: 'sb-trade-drawer-header',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Hint],
  styleUrl: './trade-drawer.trade-drawer-header.component.scss',
  host: { class: 'paper-marker-row', '[attr.data-trade]': 'row().id' },
  template: `
    <span class="paper-marker">{{ paperMarker }}</span>
    <sb-hint [text]="paperHint" label="About paper trades" align="left" />
  `,
})
export class TradeDrawerHeader {
  readonly row = input.required<TradeRow>();
  protected readonly paperMarker = PAPER_MARKER;
  protected readonly paperHint = PAPER_HINT;
}
```

Carry any V253-14 seen-on-open hook in `TradeDrawer` over as is.

`trade-drawer.component.scss`: cut the `.paper-marker-row` and
`.paper-marker` rules. The new `trade-drawer.trade-drawer-header.component.scss`
is `@use 'sb' as *;`, then `:host { display: inline-flex; align-items: center;
gap: var(--space-4); }` (the old `.paper-marker-row` body), then the
`.paper-marker` rule moved verbatim.

- [ ] **Step 4: Let the positions table carry the selection**

`positions-table.ts`: import `SelectionModel` from `'../../ui/selection'`;
add beside `phoneTap`:

```ts
  /** The page's selection (v254 §1.2): the table's grid keyboard moves it,
   *  and the page's split host shows the selected trade. */
  readonly selection = input<SelectionModel | null>(null);
```

bind `[selection]="selection()"` on `<sb-data-table>`; `protected readonly rows`
becomes `readonly rows` (same body: the Dashboard steps through them).

- [ ] **Step 5: Wire the Dashboard**

`dashboard.ts` imports: `linkedSignal` from `@angular/core`;
`SelectionModel` from `'../../ui/selection'`; `SplitDetail, SplitHeader,
SplitHost` from `'../../ui/split-host'`; `TradeDrawerHeader` beside
`TradeDrawer`. Add `SplitHost, SplitDetail, SplitHeader, TradeDrawerHeader`
to `imports`.

Template: the positions `sb-panel` moves into a split host (the panel drops
`page-primary`, the host takes it), the positions table gets the selection,
and the old `@if (drawerTrade(); as trade) { <sb-trade-drawer … /> }` block
and its comment are deleted:

```html
    <sb-split-host page-primary class="positions-split" pageKey="dashboard" [selection]="selection"
                   [heading]="drawerTrade()?.ticker ?? 'Trade'" (closed)="closeTrade()">
      <sb-panel split-list class="positions-panel" heading="Open positions" [flush]="true" [description]="positionsAbout" [descriptionHint]="false">
        <!-- … the panel's content exactly as before; on sb-positions-table add
             [selection]="selection" beside phoneTap="emit" and (rowActivate)="openTrade($event)" -->
      </sb-panel>
      <!-- v254 §1.3: sheet, drawer to 1439px, split pane from 1440; the open trade lives in ?trade=. -->
      <ng-template sbSplitHeader>
        @if (drawerTrade(); as trade) { <sb-trade-drawer-header [row]="trade" /> }
      </ng-template>
      <ng-template sbSplitDetail>
        @if (drawerTrade(); as trade) { <sb-trade-drawer [row]="trade" (actionDone)="onTradeAction()" /> }
      </ng-template>
    </sb-split-host>
```

Class: delete `protected readonly drawerTrade = signal<TradeRow | null>(null);`
and its docstring, and add this block **after `rowKey`** (field initialisers
run in order):

```ts
  private readonly positionsTable = viewChild(PositionsTable);
  private readonly positionRows = computed(() => this.positionsTable()?.rows() ?? []);
  private readonly positionKeys = computed(() => this.positionRows().map(this.rowKey));
  /** The row this page opened (a position row, an activity row or a link's). */
  private readonly opened = signal<TradeRow | null>(null);
  private readonly openedKey = computed(() => { const row = this.opened(); return row ? this.rowKey(row) : null; });
  /** The opened row has been in the positions table: leaving it is "no longer in the list" (v254 §1.4). */
  private readonly listed = linkedSignal<{ key: string | null; keys: readonly string[] }, boolean>({
    source: () => ({ key: this.openedKey(), keys: this.positionKeys() }),
    computation: ({ key, keys }, previous) =>
      key !== null && (keys.includes(key) || (previous?.source.key === key && previous.value)),
  });
  /** Row keys: the positions tab, plus the opened row when it came from elsewhere. */
  protected readonly selection = new SelectionModel(computed(() => {
    const keys = this.positionKeys();
    const key = this.openedKey();
    const listed = this.listed();   // read on every pass, so it sees the row while it is in the table
    return key === null || listed || keys.includes(key) ? keys : [...keys, key];
  }));
  protected readonly drawerTrade = computed<TradeRow | null>(() => {
    const key = this.selection.selected();
    if (key === null) return null;
    const opened = this.opened();
    return this.positionRows().find((row) => this.rowKey(row) === key)
      ?? (opened !== null && this.rowKey(opened) === key ? opened : null);
  });
```

Methods: `openTrade` calls `this.show(row)` where it called
`this.drawerTrade.set(row)`; `closeTrade` calls `this.clearTrade()` where it
called `this.drawerTrade.set(null)`; in `syncTrade` the two
`this.drawerTrade.set(…)` become `this.clearTrade()` and `this.show(row)`.
Add:

```ts
  private show(row: TradeRow): void {
    this.opened.set(row);
    this.selection.select(this.rowKey(row));
  }

  /** A page-made clear: the split host reports no close for it. */
  private clearTrade(): void {
    this.selection.clear();
    this.opened.set(null);
  }
```

`closeTrade` stays the `(closed)` handler (the host cleared already; `clearTrade` is idempotent).

- [ ] **Step 6: Wire Trades**

`trades.ts`: the same imports as the Dashboard (minus `linkedSignal`).
`<div page-primary class="table-body">` becomes a split host's list; the
closing `@if (drawerTrade(); as trade) { <sb-trade-drawer … /> }` block and
its comment go:

```html
      <!-- v195 §5.2 primary panel; v254 §1.3: its overview opens beside it from 1440px. -->
      <sb-split-host page-primary class="trades-split" pageKey="trades" [selection]="selection"
                     [heading]="drawerTrade()?.ticker ?? 'Trade'" (closed)="closeDrawer()">
      <div split-list class="table-body">
        <!-- … everything that was inside div.table-body, unchanged, plus
             [selection]="selection" on <sb-data-table> -->
      </div>
      <!-- A phone tap opens the table's own row drawer (phoneTap="drawer"). -->
      <ng-template sbSplitHeader>
        @if (drawerTrade(); as trade) { <sb-trade-drawer-header [row]="trade" /> }
      </ng-template>
      <ng-template sbSplitDetail>
        @if (drawerTrade(); as trade) { <sb-trade-drawer [row]="trade" (actionDone)="onDrawerAction()" /> }
      </ng-template>
      </sb-split-host>
```

Class: replace `drawerTrade`, `open` and `closeDrawer` with (below `rowKey`;
move them if `rowKey` is declared later):

```ts
  protected readonly selection = new SelectionModel(computed(() => this.store.rows().map(this.rowKey)));
  protected readonly drawerTrade = computed<TradeRow | null>(() => {
    const key = this.selection.selected();
    return key === null ? null : this.store.rows().find((row) => this.rowKey(row) === key) ?? null;
  });

  protected open(row: TradeRow): void {
    this.selection.select(this.rowKey(row));
  }

  protected closeDrawer(): void {
    this.selection.clear();
  }
```

`onDrawerAction` is unchanged.

- [ ] **Step 7: Run the specs and the style gates to see them pass**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/dashboard/trade-drawer.spec.ts \
  --include src/app/workspaces/dashboard/positions-table.spec.ts \
  --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/workspaces/trades/trades.spec.ts \
  --include src/app/ui/scss-rules.spec.ts --include src/app/ui/style-rules.spec.ts
```
Expected: PASS, 0 failed; the earlier Dashboard drawer cases pass through
the new `drawer` helper. Two open drawers in the phone case mean
`DataTable.selection` selects on a compact tap: a V254-15 defect (Handoff
14), reported, not patched here.

- [ ] **Step 8: Look at it at the six widths**

```bash
node frontend/scripts/browse.mjs shots --base <local> --out logs/v254/shots-16-trades --path /trades \
  --widths 390,768,1023,1024,1440,1920 --click 'sb-data-table tbody tr, sb-data-table li.compact-row button.compact-hit'
node frontend/scripts/browse.mjs shots --base <local> --out logs/v254/shots-16-dashboard --path /dashboard \
  --widths 390,768,1023,1024,1440,1920 --click 'sb-positions-table tbody tr, sb-positions-table li.compact-row button.compact-hit'
```
Expected: 390 a sheet, 768–1024 the drawer with ‹ ›, 1440 list and pane
with the live column folded to 56px, 1920 all three side by side; every
`.txt` starts with `page-scroll-x: 0`. No open position means nothing opens
on the Dashboard: report it.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/workspaces/dashboard/trade-drawer.ts frontend/src/app/workspaces/dashboard/trade-drawer.component.scss \
  frontend/src/app/workspaces/dashboard/trade-drawer.trade-drawer-header.component.scss frontend/src/app/workspaces/dashboard/trade-drawer.spec.ts
git commit -m "refactor(ui): trade drawer is detail content; paper marker is its own header piece (V254-16)"
git add frontend/src/app/workspaces/dashboard/positions-table.ts frontend/src/app/workspaces/dashboard/positions-table.spec.ts \
  frontend/src/app/workspaces/dashboard/dashboard.ts frontend/src/app/workspaces/dashboard/dashboard.spec.ts \
  frontend/src/app/workspaces/trades/trades.ts frontend/src/app/workspaces/trades/trades.spec.ts
git commit -m "feat(ui): Dashboard and Trades open a trade in sb-split-host -- split view from 1440, stepping, vanished state (V254-16)"
```

### Task V254-17: Calendar day and Research ticker in `sb-split-host`

**Model:** sonnet — the V254-16 page pattern applied to two parent-owned drawers; the only new piece is syncing a store-owned selection.

**Files:**
- Modify: `frontend/src/app/workspaces/calendar/calendar.ts`, `calendar.spec.ts`
- Modify: `frontend/src/app/workspaces/research/research.ts`, `research.spec.ts`
- `calendar.component.scss` and `research.component.scss` (ledger) change only if Step 5 finds a defect: the detail markup stays declared in each page's own template, so its existing rules still reach it in the pane, which is never narrower than the 480px drawer (40% of the ≥1200px a split needs).

**Interfaces:**
- Consumes: V254-11 `SelectionModel`; V254-12 `SplitHost`, `SplitDetail`; V254-15 `DataTable.selection` (Research's ledger table); v253's `sb-async` (`shape`, `size`, `loading`, `error`, `empty`, `retry`).
- Produces: none new.

Both pages keep their store as the owner of the open item: Calendar's
`CalendarStore.selectedDay` (a month or filter change clears it, and
`selectDay` fetches), Research's `ResearchStore.selectedId`. The page's
`SelectionModel` follows the store, and the host's ‹ ›, ✕ and Esc write back
through two effects. `dayToStore` reads the store **untracked**, so only a
selection change runs it; a store change runs only `dayFromStore`, and a
round trip ends on the equality check. Spec §1.4 (Handoff 20): each detail
body sits in `sb-async`, so a first open shows the shaped skeleton. The day
request maps every failure to an empty day by design (`calendar.store.ts`:
"A 404 means the day holds nothing under this filter"), so the Calendar's
`error` is `null` and its `(retry)` re-selects the day; Research binds the
page's own `error` and `store.load()`.

- [ ] **Step 1: Write the failing specs**

`calendar.spec.ts`, inside `describe('Calendar day drawer')` (import `Async`
from `'../../ui/async'`, `HttpTestingController` if not imported):

```ts
  it('steps to the next trading day with ‹ › and fetches it (v254 §1.1)', async () => {
    const fixture = seed();
    await openDay(fixture, [TRADE]);
    el(fixture).querySelector<HTMLButtonElement>('sb-split-host.calendar-split sb-drawer .step-next')!.click();
    TestBed.tick();
    expect(fixture.componentInstance.store.selectedDay()).toBe('2026-08-04');
    const req = TestBed.inject(HttpTestingController).expectOne((r) => r.url === '/api/v1/calendar/pnl/day');
    expect(req.request.params.get('date')).toBe('2026-08-04');
  });

  it('shows the shaped skeleton while the day loads, not a Loading line (v254 §1.4)', () => {
    const fixture = seed();
    fixture.componentInstance.store.selectDay('2026-08-03');
    TestBed.tick();
    const async = fixture.debugElement.query(By.css('sb-split-host.calendar-split sb-drawer sb-async'));
    expect((async.componentInstance as Async).loading()).toBe(true);
    expect(el(fixture).textContent).not.toContain('Loading...');
    TestBed.inject(HttpTestingController).expectOne((r) => r.url === '/api/v1/calendar/pnl/day');
  });

  it('clears the store day when the host closes (v254 §1.1)', async () => {
    const fixture = seed();
    await openDay(fixture, [TRADE]);
    el(fixture).querySelector<HTMLButtonElement>('sb-split-host.calendar-split sb-drawer .close')!.click();
    TestBed.tick();
    expect(fixture.componentInstance.store.selectedDay()).toBeNull();
  });
```

In the same file, the page-slot cases change their selectors:
`expect(primary.tagName.toLowerCase()).toBe('sb-async');` becomes
`expect(primary.tagName.toLowerCase()).toBe('sb-split-host');` (the
`sb-panel.calendar-panel` and `.totals` lines below it stay), and
`expect(el(fixture).querySelector('sb-page > sb-drawer')).not.toBeNull();`
becomes `expect(el(fixture).querySelector('sb-page sb-split-host.calendar-split sb-drawer')).not.toBeNull();`.

`research.spec.ts`:

```ts
describe('Research ledger detail in sb-split-host (v254 §1.3)', () => {
  it('steps the ledger detail with ‹ › and writes it back to the store', () => {
    const { fixture, store } = create();
    const ids = store.visible().map((row) => row.id);
    store.select(ids[0]);
    fixture.detectChanges();
    TestBed.tick();
    const drawer = (fixture.nativeElement as HTMLElement).querySelector('sb-split-host.research-split sb-drawer')!;
    expect(drawer.querySelector('header h2')!.textContent!.trim()).toBe(ids[0]);
    drawer.querySelector<HTMLButtonElement>('.step-next')!.click();
    TestBed.tick();
    expect(store.selected()!.id).toBe(ids[1]);
    expect(drawer.querySelector('dl.detail')).not.toBeNull();
  });

  it('clears the store selection when the host closes', () => {
    const { fixture, store } = create();
    store.select('v136-rs');
    fixture.detectChanges();
    TestBed.tick();
    (fixture.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('sb-split-host.research-split sb-drawer .close')!.click();
    TestBed.tick();
    expect(store.selected()).toBeNull();
  });
});
```

and the slot cases: in `'keeps the registry above the ledger and the footer
last, in one primary element'` the query becomes
`querySelector('sb-page [page-primary] .research-body')!`; in `'keeps the row
drawer in the default slot, with no header action or scope bar'`
`el.querySelector('sb-page > sb-drawer')` becomes
`el.querySelector('sb-page sb-split-host.research-split sb-drawer')`.

- [ ] **Step 2: Run them to see them fail**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/calendar/calendar.spec.ts \
  --include src/app/workspaces/research/research.spec.ts
```
Expected: FAIL — no `sb-split-host.calendar-split` or `.research-split`.

- [ ] **Step 3: Calendar**

`calendar.ts` imports: `effect`, `untracked` from `@angular/core`;
`SelectionModel` from `'../../ui/selection'`; `SplitDetail, SplitHost` from
`'../../ui/split-host'`. In `imports: [...]` replace `Drawer` with
`SplitHost, SplitDetail`, and drop `Drawer` from the `'../../ui/layout'`
import.

Template: the month `<sb-async page-primary …>` moves into a split host (it
loses `page-primary` and gains `split-list`; every other attribute and its
whole content stay), and the drawer's content moves into the host's detail
template; the old `<sb-drawer [open]="store.selectedDay() !== null" …>` …
`</sb-drawer>` block at the end of the template is deleted:

```html
      <sb-split-host page-primary class="calendar-split" pageKey="calendar" [selection]="selection"
                     [heading]="store.selectedDay() ?? ''">
      <sb-async split-list
        …the month sb-async's attributes and content, unchanged…
      </sb-async>
      <!-- v165 D6: the quick preview; the page is the full day. v254 §1.3:
           sheet, drawer to 1439px, split pane from 1440. -->
      <ng-template sbSplitDetail let-day>
        <a class="open-day" [routerLink]="['/calendar', day]" [queryParams]="dayLinkParams()">Open full day →</a>
        <!-- A failed day request is an empty day by design (calendar.store.ts),
             so there is no error to show; Retry re-selects the day. -->
        <sb-async shape="panel" [size]="{ rows: 6 }" [loading]="store.dayLoading()" [error]="null" [empty]="false"
                  emptyReason="measured-zero" emptyTitle="No closed trades on this day" (retry)="store.selectDay(day)">
          @if (store.dayDetail() === null || store.dayDetail()!.trades.length === 0) {
            <p class="day-empty">No closed trades on this day under the current filter.</p>
          } @else if (store.dayDetail(); as detail) {
            <!-- …the old drawer's `@else if (store.dayDetail(); as detail) { … }` body,
                 from <p class="day-caption"> to the last </article>, unchanged… -->
          }
        </sb-async>
      </ng-template>
      </sb-split-host>
```

(The drawer's `<p class="day-loading">Loading...</p>` branch is gone: the
skeleton replaces it.)

Class, directly after `weeks`:

```ts
  /** The days a cell opens (in the month, a weekday, not after today): what ‹ › steps through. */
  private readonly dayIds = computed(() => this.weeks().flat()
    .filter((cell) => cell.inMonth && !cell.weekend && cell.date <= this.today)
    .map((cell) => cell.date));
  /** The open day for sb-split-host. The store owns it: a month or filter change clears it. */
  protected readonly selection = new SelectionModel(this.dayIds);
  private readonly dayFromStore = effect(() => {
    const day = this.store.selectedDay();
    untracked(() => (day === null ? this.selection.clear() : this.selection.select(day)));
  });
  /** ‹ ›, ✕ and Esc in the host write back. The store is read untracked, so
   *  only a selection change runs this. */
  private readonly dayToStore = effect(() => {
    const day = this.selection.selected();
    untracked(() => {
      if (day === this.store.selectedDay()) return;
      if (day === null) this.store.closeDay();
      else this.store.selectDay(day);
    });
  });
```

- [ ] **Step 4: Research**

`research.ts` imports: `untracked` beside `effect`; `SelectionModel`;
`SplitDetail, SplitHost`. In `imports: [...]` replace `Drawer` with
`SplitHost, SplitDetail`; drop `Drawer` from the `'../../ui/layout'` import.

Template: `<div page-primary class="research-body">` becomes the split
host's list, the ledger table carries the selection, and the old
`<sb-drawer [open]="store.selected() !== null" …>` … `</sb-drawer>` block is
deleted, its `dl.detail` moving into the detail template:

```html
    <sb-split-host page-primary class="research-split" pageKey="research" [selection]="selection"
                   [heading]="store.selected()?.id ?? ''">
      <div split-list class="research-body">
        <!-- …unchanged, except [selection]="selection" on the ledger's <sb-data-table>
             (the one with [rowKey]="ledgerKey")… -->
      </div>
      <ng-template sbSplitDetail>
        <sb-async shape="panel" [size]="{ rows: 9 }" [loading]="async().loading" [error]="async().error"
                  [empty]="false" emptyReason="no-data-yet" emptyTitle="No ledger" (retry)="store.load()">
          @if (store.selected(); as row) {
            <!-- …the old drawer's <dl class="detail"> … </dl>, unchanged… -->
          }
        </sb-async>
      </ng-template>
    </sb-split-host>
```

Class, directly after `ledgerKey`:

```ts
  /** The ledger row open in sb-split-host, over the visible page's ids. The store owns it. */
  protected readonly selection = new SelectionModel(computed(() => this.store.visible().map(this.ledgerKey)));
  private readonly rowFromStore = effect(() => {
    const id = this.store.selectedId();
    untracked(() => (id === null ? this.selection.clear() : this.selection.select(id)));
  });
  /** ‹ ›, ✕ and Esc in the host write back; the store is read untracked. */
  private readonly rowToStore = effect(() => {
    const id = this.selection.selected();
    untracked(() => {
      if (id !== this.store.selectedId()) this.store.select(id);
    });
  });
```

(`selectedId` is `ResearchStore` state, so the store exposes it as a
signal; `(rowActivate)="store.select($event.id)"` stays as it is.)

- [ ] **Step 5: Run the specs and the gates to see them pass, then look**

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/calendar/calendar.spec.ts \
  --include src/app/workspaces/research/research.spec.ts --include src/app/ui/async-coverage.spec.ts \
  --include src/app/ui/scss-rules.spec.ts
```
Expected: PASS, 0 failed; every earlier day-drawer case (`.day-row`,
`.day-empty`, `a.open-day` with the filters, the paper caption) and the
phone reachability case pass unchanged. `async-coverage.spec.ts` (V253-8)
counts `sb-async` tags: if it pins a total, raise it by the two new tags in
this step and name them in the commit body.

```bash
node frontend/scripts/browse.mjs shots --base <local> --out logs/v254/shots-17-calendar --path /calendar \
  --widths 390,768,1023,1024,1440,1920 --click '.grid .cell button.value, ul.agenda button.agenda-hit'
node frontend/scripts/browse.mjs shots --base <local> --out logs/v254/shots-17-research --path /insights/research \
  --widths 390,768,1023,1024,1440,1920 --click 'sb-panel:has(sb-toolbar) sb-data-table tbody tr, sb-panel:has(sb-toolbar) sb-data-table li.compact-row button.compact-hit'
```
Expected: a sheet at 390, the drawer with ‹ › from 768 to 1024, a split at
1440 (live column folded) and at 1920 (beside it); every `.txt` starts with
`page-scroll-x: 0`. A defect here is fixed in that page's
`.component.scss` (mixins only) with the spec case that pins it.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/calendar/calendar.ts frontend/src/app/workspaces/calendar/calendar.spec.ts
git commit -m "feat(ui): Calendar day preview in sb-split-host -- stepping through trading days, shaped skeleton (V254-17)"
git add frontend/src/app/workspaces/research/research.ts frontend/src/app/workspaces/research/research.spec.ts
git commit -m "feat(ui): Research ledger detail in sb-split-host -- split view from 1440, stepping (V254-17)"
```
Add any `.component.scss` or `async-coverage.spec.ts` change to the commit of
the page it belongs to.

### Task V254-18: Layout audit at six widths with open states, screenshot widths, release

**Model:** sonnet — pure-function additions to an existing audit with node tests, one CLI flag, and the documented release ritual.

**Files:**
- Modify: `frontend/scripts/layout-audit-lib.mjs` + `layout-audit-lib.test.mjs` + `layout-audit.mjs`; `layout-audit.allow.json` only if Step 6 justifies it
- Modify (V252-2 creates the first two): `scripts/dev/ui_screenshot_diff.py`, `tests/dev/test_ui_screenshot_diff.py`, the spec (`## Results`), `VERSION.json`, `swingbot/admin/version_history.json`

**Interfaces:**
- Consumes: the V254-4..V254-17 selectors named in `OPEN_SELECTORS`/`TARGET_SELECTORS` below, `aside.live-column.folded` (V254-14); V253-19's audit flags (kept).
- Produces: the ledger's CLI, `OPEN_PROBES`, `TARGET_SELECTORS`, dock facts `detailOpen`/`folded`, `capture --widths` (signatures in the steps).

Handoff 8: today's dock rules pass on the folded column; two rules join
them. `FULL_WIDTHS`/`SHOT_WIDTHS` do not change, so a run without the new
flags is today's run. Start only after V253-19 merged.

- [ ] **Step 1: Write the failing lib tests**

`frontend/scripts/layout-audit-lib.test.mjs`: import the new exports used
below. The CHECKS case becomes:

```js
test('CHECKS are the spec six plus vcenter, hint, rail-label, dock, profile-menu and open (v254), in order', () => {
  assert.deepEqual([...CHECKS], ['overflow', 'offscreen', 'clipped', 'tap', 'text', 'baseline', 'vcenter', 'hint', 'rail-label', 'dock', 'profile-menu', 'open']);
});
```

and append (if V253-19 already added a `CHECKS` entry, keep it before
`'open'`):

```js
// v254: open states, named 44px targets, the folded live column.
test('parseArgs takes the six v254 widths and the open states, default none', () => {
  const opts = parseArgs(['--widths', '390,768,1023,1024,1440,1920', '--open', 'detail,dialog']);
  assert.deepEqual(opts.widths, [390, 768, 1023, 1024, 1440, 1920]);
  assert.deepEqual(opts.open, ['detail', 'dialog']);
  assert.deepEqual(parseArgs([]).open, []);
  assert.deepEqual(parseArgs([]).widths, [...FULL_WIDTHS]);
  assert.deepEqual(parseArgs(['--open', 'dialog,dialog']).open, ['dialog']);
  assert.throws(() => parseArgs(['--open', 'drawer']), /bad --open/);
});

test('OPEN_PROBES open on audited routes, the dialog only on the gallery demo', () => {
  assert.deepEqual(Object.keys(OPEN_PROBES), [...OPEN_KINDS]);
  for (const probe of Object.values(OPEN_PROBES).flat()) assert.ok(ROUTES.includes(probe.route) && probe.open.length, probe.route);
  assert.deepEqual(OPEN_PROBES.dialog.map((p) => p.route), ['/ui']);
});

test('TARGET_SELECTORS name the hold button, prev/next, close, divider and the sheet grab handle', () => {
  assert.deepEqual(TARGET_SELECTORS.map((t) => t.name), ['hold', 'cancel', 'step', 'close', 'grab', 'divider']);
  assert.equal(TARGET_SELECTORS.find((t) => t.name === 'grab').selector, 'sb-drawer .grab');
  assert.deepEqual(TARGET_SELECTORS.filter((t) => t.always).map((t) => t.name), ['divider']);
});

const openFacts = (over = {}) => ({ kind: 'detail', width: 390, opened: true, overflowPx: 0, sizes: [], ...over });
const tgt = (name, width, height, selector = name) => ({ name, selector, width, height });

test('openVerdict: 44px targets pass (half-pixel slack); not opened, sideways scroll, a small touch target fail', () => {
  assert.deepEqual(openVerdict(openFacts({ sizes: [tgt('close', 43.6, 44), tgt('grab', 390, 44)] })), []);
  assert.deepEqual(openVerdict(openFacts({ opened: false, kind: 'dialog' })), [{ reason: 'not-opened', selector: OPEN_SELECTORS.dialog }]);
  assert.deepEqual(openVerdict(openFacts({ overflowPx: 12 })), [{ reason: 'sideways-scroll', selector: 'document' }]);
  assert.deepEqual(openVerdict(openFacts({ width: 1023, sizes: [tgt('hold', 120, 28, 'sb-confirm-dialog button.confirm')] })),
    [{ reason: 'hold-under-44', selector: 'sb-confirm-dialog button.confirm' }]);
});

test('openVerdict: above 1023 only the divider is judged', () => {
  assert.deepEqual(openVerdict(openFacts({ width: 1440, sizes: [tgt('step', 28, 28), tgt('close', 28, 28)] })), []);
  assert.deepEqual(openVerdict(openFacts({ width: 1920, sizes: [tgt('divider', 20, 800)] })),
    [{ reason: 'divider-under-44', selector: 'divider' }]);
});

test('dockVerdict: a split detail folds the column from 1440 to 1919, never from 1920', () => {
  const column = (left, right) => ({ left, right, top: 0, bottom: 900 });
  const base = { width: 1440, workspace: dockBox(94, 1384), strip: false, sheet: null, detailOpen: true, folded: true };
  assert.deepEqual(dockVerdict({ ...base, column: column(1384, 1440) }), { ok: true, reason: null });
  assert.deepEqual(dockVerdict({ ...base, workspace: dockBox(94, 1120), column: column(1120, 1440), folded: false }),
    { ok: false, reason: 'not-folded' });
  const xl = { ...base, width: 1920, workspace: dockBox(94, 1600), column: column(1600, 1920) };
  assert.deepEqual(dockVerdict({ ...xl, folded: false }), { ok: true, reason: null });
  assert.deepEqual(dockVerdict(xl), { ok: false, reason: 'folded-at-xl' });
  assert.equal(DOCK_SELECTORS['folded-at-xl'], 'aside.live-column.folded');
  assert.deepEqual([WIDE_MIN_WIDTH, XL_MIN_WIDTH, FOLDED_LIVE_PX], [1440, 1920, 56]);
});

test('the audit page code probes open states and measures the fold', () => {
  const src = readFileSync(join(HERE, 'layout-audit.mjs'), 'utf8');
  for (const name of ['OPEN_PROBES', 'openVerdict', 'TARGET_SELECTORS', 'detailOpen', 'folded']) assert.match(src, new RegExp(name));
});
```

- [ ] **Step 2: Run them to see them fail**

```bash
node --test frontend/scripts/layout-audit-lib.test.mjs
```
Expected: FAIL — `OPEN_KINDS` and friends are not exported.

- [ ] **Step 3: Implement the lib half**

`frontend/scripts/layout-audit-lib.mjs`: append `'open'` to `CHECKS`; in
`parseArgs` the initial object becomes
`{ ...DEFAULTS, widths: [...FULL_WIDTHS], open: [] }`; add to `FLAGS`
`'--open': (opts, value) => { opts.open = parseOpen(value); },`; and add:

```js
/** The open states `--open` probes (spec v254 Tests): a row detail and a confirm dialog. */
export const OPEN_KINDS = Object.freeze(['detail', 'dialog']);

function parseOpen(value) {
  const kinds = value.split(',');
  if (kinds.some((kind) => !OPEN_KINDS.includes(kind))) throw new Error(`bad --open ${value}`);
  return [...new Set(kinds)];
}

/** The first selector with a visible match is clicked (tapped <= TOUCH_MAX_WIDTH). `required`: the
 *  route always has something to open. The dialog is the gallery's killswitch demo (confirms nothing). */
export const OPEN_PROBES = Object.freeze({
  detail: Object.freeze([
    Object.freeze({ route: '/trades', required: true, open: ['sb-data-table li.compact-row button.compact-hit', 'sb-data-table tbody tr'] }),
    Object.freeze({ route: '/dashboard', required: false, open: ['sb-positions-table li.compact-row button.compact-hit', 'sb-positions-table tbody tr'] }),
    Object.freeze({ route: '/calendar', required: false, open: ['.grid .cell button.value', 'ul.agenda button.agenda-hit'] }),
    Object.freeze({ route: '/insights/research', required: true,
      open: ['sb-panel:has(sb-toolbar) sb-data-table li.compact-row button.compact-hit', 'sb-panel:has(sb-toolbar) sb-data-table tbody tr'] }),
  ]),
  dialog: Object.freeze([
    Object.freeze({ route: '/ui', required: true, open: ['button[data-demo="killswitch"]'] }),
  ]),
});

/** What shows once each open state opened. */
export const OPEN_SELECTORS = Object.freeze({
  detail: 'sb-drawer dialog[open], sb-split-host.open section.pane',
  dialog: 'sb-confirm-dialog dialog[open]',
});

/** Named 44px targets (spec v254 Tests): judged <= TOUCH_MAX_WIDTH; `always` at every width (the
 *  divider exists on a fine pointer only). */
export const TARGET_SELECTORS = Object.freeze([
  Object.freeze({ name: 'hold', selector: 'sb-confirm-dialog button.confirm', always: false }),
  Object.freeze({ name: 'cancel', selector: 'sb-confirm-dialog button.cancel', always: false }),
  Object.freeze({ name: 'step', selector: 'sb-drawer .step-prev, sb-drawer .step-next, sb-split-host .pane .step', always: false }),
  Object.freeze({ name: 'close', selector: 'sb-drawer button.close, sb-split-host .pane button.close', always: false }),
  Object.freeze({ name: 'grab', selector: 'sb-drawer .grab', always: false }),
  Object.freeze({ name: 'divider', selector: 'sb-split-divider', always: true }),
]);

const TARGET_SLACK_PX = 0.5;
const judged = (width, name) => width <= TOUCH_MAX_WIDTH || TARGET_SELECTORS.some((t) => t.name === name && t.always);

/** Verdict on `{ kind, width, opened, overflowPx, sizes }` (sizes: visible TARGET_SELECTORS matches
 *  as `{ name, selector, width, height }`): `[{ reason, selector }]`, empty when it passes. */
export function openVerdict(facts) {
  if (!facts.opened) return [{ reason: 'not-opened', selector: OPEN_SELECTORS[facts.kind] }];
  const found = facts.overflowPx > 0 ? [{ reason: 'sideways-scroll', selector: 'document' }] : [];
  for (const target of facts.sizes) {
    if (judged(facts.width, target.name) && Math.min(target.width, target.height) < MIN_TAP_PX - TARGET_SLACK_PX) {
      found.push({ reason: `${target.name}-under-44`, selector: target.selector });
    }
  }
  return found;
}
```

Beside `DOCK_MIN_WIDTH`:

```js
/** Split view (spec v254 §1.2): from 1440 to 1919 an open split detail folds the column to a 56px
 *  strip; from 1920 nothing folds. */
export const WIDE_MIN_WIDTH = 1440;
export const XL_MIN_WIDTH = 1920;
export const FOLDED_LIVE_PX = 56;
const inFoldRange = (f) => f.width >= WIDE_MIN_WIDTH && f.width < XL_MIN_WIDTH;
const columnWidth = (f) => (f.column ? f.column.right - f.column.left : 0);
```

`DOCK_RULES` gains, after `'strip-when-docked'`:

```js
  ['not-folded', (f) => inFoldRange(f) && Boolean(f.detailOpen) && columnWidth(f) > FOLDED_LIVE_PX + DOCK_EDGE_SLACK_PX],
  ['folded-at-xl', (f) => f.width >= XL_MIN_WIDTH && Boolean(f.folded)],
```

`DOCK_SELECTORS` gains `'not-folded': 'aside.live-column'` and
`'folded-at-xl': 'aside.live-column.folded'`; `dockVerdict`'s docstring names
the facts `detailOpen` and `folded` (false when absent).

- [ ] **Step 4: Run the lib tests to see them pass**

```bash
node --test frontend/scripts/layout-audit-lib.test.mjs
```
Expected: PASS except `'the audit page code probes open states…'` (Step 5).

- [ ] **Step 5: Wire the browser half**

`frontend/scripts/layout-audit.mjs`: import `OPEN_PROBES`, `OPEN_SELECTORS`,
`TARGET_SELECTORS`, `openVerdict`. The header comment gains an `open` line
(with `--open detail,dialog`, each OPEN_PROBES route opens a detail or the
gallery confirm and is judged for sideways scroll, 44px targets and the
fold; never allowed) and `[--open detail,dialog]` in the usage line.
`measureDock`'s return gains

```js
    detailOpen: Boolean(document.querySelector('sb-split-host.split.open')),
    folded: Boolean(document.querySelector('aside.live-column.folded')),
```

Add after `auditDock`:

```js
const OPEN_SETTLE_MS = 600;

/** Runs inside the page (self-contained): opened, sideways scroll, visible named targets. */
function measureOpen({ shown, targets }) {
  const root = document.documentElement;
  const sizes = [];
  for (const { name, selector } of targets) {
    for (const el of document.querySelectorAll(selector)) {
      const r = el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) sizes.push({ name, selector, width: r.width, height: r.height });
    }
  }
  return { opened: Boolean(document.querySelector(shown)), overflowPx: Math.max(0, root.scrollWidth - root.clientWidth), sizes };
}

async function clickFirst(page, selectors, touch) {
  for (const selector of selectors) {
    const target = page.locator(selector).first();
    if (!(await target.isVisible().catch(() => false))) continue;
    await (touch ? target.tap({ timeout: 2000 }) : target.click({ timeout: 2000 }));
    return true;
  }
  return false;
}

const openFinding = (kind, width) => ({ reason, selector }) =>
  ({ check: 'open', selector, text: kind, detail: `${kind} ${reason} at ${width}px` });

/** Open, settle, judge (openVerdict, the dock's fold), shoot, Escape. */
async function probeOpen(page, kind, probe, width, opts) {
  const finding = openFinding(kind, width);
  if (!(await clickFirst(page, probe.open, width <= TOUCH_MAX_WIDTH))) {
    console.error(`  open ${kind} ${probe.route} @${width}: nothing to open`);
    return probe.required ? [finding({ reason: 'not-opened', selector: probe.open.join(', ') })] : [];
  }
  await page.waitForTimeout(OPEN_SETTLE_MS);
  const facts = await page.evaluate(measureOpen, { shown: OPEN_SELECTORS[kind], targets: TARGET_SELECTORS });
  const dock = dockVerdict({ ...(await page.evaluate(measureDock)), width, sheet: null });
  await page.screenshot({ path: join(opts.out, `${slug(probe.route)}@${width}-open-${kind}${themeSuffix(opts.theme)}.png`) });
  await page.keyboard.press('Escape');
  await page.waitForTimeout(OPEN_SETTLE_MS);
  const docks = dock.ok ? [] : [{ check: 'dock', selector: DOCK_SELECTORS[dock.reason], text: '', detail: `live dock ${dock.reason} at ${width}px` }];
  return [...openVerdict({ ...facts, kind, width }).map(finding), ...docks];
}

async function auditOpen(page, route, width, opts) {
  const findings = [];
  for (const kind of opts.open) {
    for (const probe of OPEN_PROBES[kind].filter((p) => p.route === route)) {
      findings.push(...(await probeOpen(page, kind, probe, width, opts)));
    }
  }
  return findings;
}
```

In `auditWidth`, after `const menus = …`:
`const opens = opts.open.length ? await auditOpen(page, route, width, opts) : [];`,
add `...opens` to the pushed findings and `+ opens.length` to the logged
count (the probe runs last on a route; the next route is a fresh `goto`).

```bash
node --test frontend/scripts/layout-audit-lib.test.mjs
```
Expected: PASS, every case.

- [ ] **Step 6: Run the audit at the six widths, one width per run**

One run per width, so a cut-off run resumes at the first width without a
`.ok` marker (long-run checkpointing). Local instance up, profile signed in:

```bash
mkdir -p logs/v254
for w in 390 768 1023 1024 1440 1920; do
  [ -f "logs/v254/audit-$w.ok" ] && continue
  node frontend/scripts/layout-audit.mjs --base <local> --widths "$w" --open detail,dialog \
    --out "logs/v254/audit-$w" > "logs/v254/audit-$w.log" 2>&1 && touch "logs/v254/audit-$w.ok"
  echo "$w: $(grep -m1 '^layout audit' "logs/v254/audit-$w.log")"
done
```
Expected: six lines reading `0 unallowed`. A finding in v254's code (any
`open`/`dock` finding, a v254 control under 44px) is a defect: fix it in its
component with a spec case, commit, delete that width's `.ok`, re-run. A
finding at 1023, 1024 or 1920 in code v254 did not touch may go to
`layout-audit.allow.json` with reason and date, listed in the Results. Look
at every `*-open-*.png`: sheet at 390, drawer at 768–1024, split with the
56px strip at 1440, split beside the column at 1920, dialog centred.

- [ ] **Step 7: Screenshot widths**

`tests/dev/test_ui_screenshot_diff.py` (add `import argparse`):

```python
SIX = (390, 768, 1023, 1024, 1440, 1920)


def test_shot_matrix_takes_other_widths_and_keeps_the_default():
    plan = sh.load_plan()
    base = [s for s in sh.shot_matrix(plan, SIX) if s.state is None and s.variant == "base"]
    assert {s.width for s in base} == set(SIX)
    assert len(base) == len(plan["routes"]) * len(SIX) * len(sh.THEMES)
    assert sh.shot_matrix(plan) == sh.shot_matrix(plan, sh.SHOT_WIDTHS)


def test_parse_widths():
    assert sh.parse_widths("390,1920") == (390, 1920)
    for bad in ("390,abc", "100,390", "390,390", ""):
        with pytest.raises(argparse.ArgumentTypeError):
            sh.parse_widths(bad)


def test_capture_passes_widths(monkeypatch):
    seen = []

    def fake(label, base, record, only, widths=sh.SHOT_WIDTHS):
        seen.append(widths)
        return 0

    monkeypatch.setattr(sh, "capture", fake)
    assert sh.main(["capture", "--label", "x", "--replay-har", "--widths", ",".join(map(str, SIX))]) == 0
    sh.main(["capture", "--label", "x", "--replay-har"])
    assert seen == [SIX, sh.SHOT_WIDTHS]
```

Run `python scripts/dev/testrun.py file tests/dev/test_ui_screenshot_diff.py`:
FAIL (`parse_widths` missing). Then in `scripts/dev/ui_screenshot_diff.py`:

```python
def parse_widths(text: str) -> tuple[int, ...]:
    """`--widths 390,768,...`: distinct integer widths of at least 320px."""
    try:
        widths = tuple(int(part) for part in text.split(","))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"bad --widths {text!r}") from exc
    if min(widths) < 320 or len(set(widths)) != len(widths):
        raise argparse.ArgumentTypeError(f"bad --widths {text!r}")
    return widths
```

`shot_matrix(plan: dict) -> list[Shot]` becomes
`shot_matrix(plan: dict, widths: tuple[int, ...] = SHOT_WIDTHS) -> list[Shot]`
with `for w in widths` in its first line (the variant and state lines are
unchanged); `capture(label, base, record, only)` gains
`widths: tuple[int, ...] = SHOT_WIDTHS` and calls `shot_matrix(plan, widths)`;
in `main`, `cap.add_argument("--widths", type=parse_widths, default=SHOT_WIDTHS)`
and `capture(args.label, args.base.rstrip("/"), args.record_har, args.only, args.widths)`.
Re-run the file (PASS) and `python scripts/dev/complexity_gate.py` (exit 0),
then capture (the script signs in from `.env` itself):

```bash
python scripts/dev/ui_screenshot_diff.py capture --label v254-rec --record-har --widths 390,768,1023,1024,1440,1920
python scripts/dev/ui_screenshot_diff.py capture --label v254 --replay-har --widths 390,768,1023,1024,1440,1920
```
Expected: both exit 0; shots in `logs/v252-shots/v254/` (resumable via `done.json`).

- [ ] **Step 8: Results, commits, release**

Append to the spec's `## Results` a `### V254-18 (<date>)` block: the six
audit lines, each allow-list entry added, the defects fixed (commits), the
screenshot label and count.

```bash
git add frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit-lib.test.mjs frontend/scripts/layout-audit.mjs
git commit -m "feat(audit): open-state probes, named 44px targets and the folded live column (V254-18)"
git add scripts/dev/ui_screenshot_diff.py tests/dev/test_ui_screenshot_diff.py
git commit -m "feat(dev): ui_screenshot_diff capture --widths (V254-18)"
git add docs/superpowers/specs/2026-11-26-v254-modals-drawers-and-toasts-design.md   # plus layout-audit.allow.json if Step 6 changed it
git commit -m "docs(v254): six-width audit with open states and screenshots (V254-18)"
```

Release (Handoff 22; `working-conventions.md` § Versioning: bump commit,
then regenerate, then commit the artefact). Read `VERSION.json` now (v252
and v253 bump first):

```bash
python - <<'EOF'
import datetime, json, pathlib
p = pathlib.Path("VERSION.json")
v = json.loads(p.read_text(encoding="utf-8"))
major, minor, _ = (int(x) for x in v["ui"].split("."))
v["ui"] = f"{major}.{minor + 1}.0"
v["ui_updated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H-%M-%S")
p.write_text(json.dumps(v, indent=2) + "\n", encoding="utf-8")
print(v["ui"])
EOF
git add VERSION.json
git commit -m "release(ui): <printed version> -- split-view detail, hold-to-confirm, typed toasts"
python scripts/dev/build_version_matrix.py
python scripts/dev/testrun.py file tests/scripts/test_build_version_matrix.py
git add swingbot/admin/version_history.json
git commit -m "chore(ui): <printed version> -- split-view detail, hold-to-confirm, typed toasts"
```
Expected: only `ui`/`ui_updated` change (no bot bump); the matrix test passes.

