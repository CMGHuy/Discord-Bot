# v253 Part 5 — Attention wiring: the positions table, the trades list, trade and plan detail, and the awaiting section

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v253-motion-attention-glow-and-loading-design.md](../../specs/implemented/2026-11-26-v253-motion-attention-glow-and-loading-design.md)
**Index:** [2026-11-26-v253-motion-attention-glow-and-loading_0-index.md](2026-11-26-v253-motion-attention-glow-and-loading_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and the `## Handoff` decisions bind every task below (here above all Handoff 10, 11, 16, 17, 18, 19, 31, 32, 34 and 35).

Tasks V253-14 and V253-15. Run strictly in id order, after Part 4b
(V253-13b merged). Every path is the **post-v252** form: component styles in
sibling `<base>.component.scss` (`styleUrl`), global partials in
`frontend/src/styles/`. Frontend specs run with
`node frontend/scripts/ng-test.mjs frontend --include <spec>` (`--include`
relative to `frontend/`); no task runs the full suite or the whole frontend
run, CI does.

What Parts 4 and 4b give this part (read by grep in
`_4-attention-core.md` / `_4b-attention-shell.md`, never whole):

- `attention.ts`: `AttentionCue { kind; id; chip; announce; assertive }`,
  `PERSISTENT_KINDS`, `eventCue(row)`, `rowCue(row, status, nowMs, windowS, seen?)`
  (near stop, then an unseen event, then stale), `marketClosed(status)`.
- `attention.service.ts`: `AttentionService.isSeen(cue)`, `markSeen(cue)`
  (persistent kinds only), `seedIfFirstRun(cues)` (only while the key was
  absent when the service started), `ATTENTION_STORAGE` (`SeenStorage | null`).
- `attention.directive.ts`: `SbAttention` (`[sbAttention]` takes a cue or
  `null`, `kind` a kind-only cue); it adds `att att-<kind>` plus the resting
  class, appends `span.att-chip` (into the first cell on a `<tr>`), halos
  persistent cues that have an id, announces, and registers off-screen rows.
- `market-chip.ts`: `MarketChip` (`sb-market-chip`, `MARKET CLOSED` while
  closed); `attention-count.ts`: `AttentionCount` (`sb-attention-count`,
  `scope = input.required<Element>()`).

Specs never touch jsdom's `localStorage`: each provides `ATTENTION_STORAGE`
with a memory store (the V253-11 note). A store holding `[]` means "not a
first run" (every event unseen); `null` (`getItem` returns null) means a
first run, which seeds.

Browser checks use the persistent Playwright profile that
`node frontend/scripts/browse.mjs login --base <local>` signs into;
`<local>` is a local instance built from `.env`. No script holds, prints or
passes a credential.

# Phase 8 — Attention wiring

### Task V253-14: Wire the dashboard positions table: row cues, seen on open, header chips

**Model:** sonnet — new helpers plus an input on the shared table and a placement fix in the directive, every line given; the cue rules are settled in Parts 4 and 4b.

This task builds what the positions table needs: the row-cue helpers, the
`rowAttention` input on `sb-data-table`, and the directive placing a row's
chip in the identity cell. V253-14b wires the positions table, the drawer and
the panel header onto it (`SPLIT: V253-14 -> V253-14b`, past 20 KB).

**Files:**
- Create: `frontend/src/app/ui/attention/row-cue.ts` + `row-cue.spec.ts`
- Modify: `frontend/src/app/ui/attention/attention.directive.ts` + `attention.directive.spec.ts` (the chip cell, deferred placement)
- Modify: `frontend/src/app/ui/data-table/data-table.ts` + `data-table.spec.ts` (`rowAttention`)
- Modify (v252 renames `motion.css` to it): `frontend/src/styles/_motion.scss` (the chip line on a list card)

The ledger's `data-table.component.scss` is not edited. The directive
creates the chip, so it carries no `_ngcontent` attribute and emulated
component CSS cannot reach it. Its list-card rule goes in `_motion.scss`
beside the other `.att*` rules.

**Interfaces:**
- Consumes: V253-11/13 `AttentionCue`, `eventCue`, `rowCue`, `AttentionService` (`isSeen`, `markSeen`, `seedIfFirstRun`, `seen`), `ATTENTION_STORAGE`; V253-12 `SbAttention`; `CLOCK` (`ui/clock.ts`); `LiveValuesStore.status`; `FakeLiveValues` (`testing/fake-live-values.ts`).
- Produces: `DataTable.rowAttention = input<((row: T) => AttentionCue | null) | null>(null)` (a click, card tap or row-drawer open marks the cue seen); in `row-cue.ts` (V253-14b and V253-15 use all three): `injectRowCue(windowS: number, events = true): (row: TradeRow) => AttentionCue | null`, `markOpened(attention: AttentionService, row: TradeRow | null): void`, `class FirstLoadSeed { constructor(attention: AttentionService); seed(query: unknown, rows: readonly TradeRow[]): void }`. A `td` marked `data-att-chip` receives its row's chip; `sb-data-table` marks its pinned identity cell.

- [ ] **Step 1: Write the failing tests — `row-cue.ts`**

`frontend/src/app/ui/attention/row-cue.spec.ts`:

```ts
import { provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { MarketStatus, TradeRow } from '../../api/models';
import { LiveValuesStore } from '../../stores/live-values.store';
import { FakeLiveValues } from '../../testing/fake-live-values';
import { CLOCK } from '../clock';
import { ATTENTION_STORAGE, AttentionService } from './attention.service';
import { FirstLoadSeed, injectRowCue, markOpened } from './row-cue';

const NOW = Date.parse('2026-11-27T15:00:00Z');
const ago = (s: number) => new Date(NOW - s * 1000).toISOString();
const OPEN = { session: 'regular', last_close_at: null, stale_price_s: 120,
  heartbeat: { beat_at: ago(5), cadence_s: 15, stalled: false } } as MarketStatus;
/** Long AAPL: entry 100, stop 96 (R = 4), fresh price. */
const row = (o: Partial<TradeRow> = {}) => ({
  id: 'p1', origin: 'plan', status: 'ACTIVE', ticker: 'AAPL', direction: 'bullish', entry: 100, stop_loss: 96,
  risk_stop: 96, current_price: 105, current_price_stale: false, price_as_of: ago(5), exit_price: null,
  leg_index: 0, leg_total: 1, close_reason: null, ...o,
}) as TradeRow;

/** One key, so getItem ignores its argument; null = a first run. */
function memory(keys: string[] | null) {
  let raw = keys === null ? null : JSON.stringify(keys);
  return { getItem: () => raw, setItem: (_k: string, v: string) => { raw = v; }, keys: () => JSON.parse(raw ?? '[]') as string[] };
}
function setup(keys: string[] | null = []) {
  const store = memory(keys);
  TestBed.configureTestingModule({ providers: [
    provideZonelessChangeDetection(),
    { provide: ATTENTION_STORAGE, useValue: store },
    { provide: LiveValuesStore, useClass: FakeLiveValues },
    { provide: CLOCK, useValue: signal(NOW) },
  ] });
  (TestBed.inject(LiveValuesStore) as unknown as FakeLiveValues).status.set(OPEN);
  return { store, attention: TestBed.inject(AttentionService) };
}
const cueOf = (windowS: number, events = true) => TestBed.runInInjectionContext(() => injectRowCue(windowS, events));

describe('injectRowCue and markOpened (spec v253 §2.2)', () => {
  it('shows an unseen stop until the row is opened, then nothing', () => {
    const { store, attention } = setup();
    const stopped = row({ status: 'CLOSED', close_reason: 'loss', exit_price: 96 });
    expect(cueOf(60)(stopped)?.kind).toBe('stop');
    markOpened(attention, stopped);
    expect(cueOf(60)(stopped)).toBeNull();
    expect(store.keys()).toEqual(['stop:p1']);
  });

  it('near stop outranks an unseen fill; opening marks the fill, and near stays', () => {
    const { store, attention } = setup();
    const near = row({ current_price: 97 });
    expect(cueOf(15)(near)?.kind).toBe('near');
    markOpened(attention, near);
    expect(store.keys()).toEqual(['filled:p1']);
    expect(cueOf(15)(near)?.kind).toBe('near');
  });

  it('events=false shows only the condition cues', () => {
    setup();
    const conditions = cueOf(60, false);
    expect(conditions(row())).toBeNull();
    expect(conditions(row({ price_as_of: ago(120) }))).toMatchObject({ kind: 'stale', chip: 'STALE 2m' });
  });

  it('writes nothing for no row, a cue-less close, or an event already seen', () => {
    const { store, attention } = setup(['filled:p1']);
    markOpened(attention, null);
    markOpened(attention, row({ status: 'CLOSED', close_reason: 'manual', exit_price: 101 }));
    markOpened(attention, row());
    expect(store.keys()).toEqual(['filled:p1']);
  });
});

describe('FirstLoadSeed (Handoff 16, the V253-11 note)', () => {
  it('on a first run seeds each query once; a refresh of that query is news', () => {
    const { attention } = setup(null);
    const seed = new FirstLoadSeed(attention);
    seed.seed({ status: 'ACTIVE' }, [row()]);
    seed.seed({ status: 'ACTIVE' }, [row(), row({ id: 'p2' })]);
    seed.seed({ status: 'CANCELLED' }, [row({ id: 'p3', status: 'CANCELLED', close_reason: 'expired' })]);
    expect([...attention.seen()]).toEqual(['filled:p1', 'expired:p3']);
  });

  it('seeds nothing when this is not a first run', () => {
    const { attention } = setup([]);
    new FirstLoadSeed(attention).seed({ status: 'ACTIVE' }, [row()]);
    expect(attention.seen().size).toBe(0);
  });
});
```

- [ ] **Step 2: Run it to verify it fails**

`node frontend/scripts/ng-test.mjs frontend --include src/app/ui/attention/row-cue.spec.ts`
Expected: FAIL — `./row-cue` does not exist.

- [ ] **Step 3: Implement `row-cue.ts`**

`frontend/src/app/ui/attention/row-cue.ts`:

```ts
import { inject } from '@angular/core';

import { TradeRow } from '../../api/models';
import { LiveValuesStore } from '../../stores/live-values.store';
import { CLOCK } from '../clock';
import { AttentionCue, eventCue, rowCue } from './attention';
import { AttentionService } from './attention.service';

/**
 * Spec v253 §2: the cue a trade row shows now. It reads the session, the
 * clock and the seen-store as signals, so a template that calls it redraws
 * when any of them moves. `events = false` drops the event cues (a detail
 * page marks its event seen on open) and keeps near stop and stale. Call in
 * an injection context.
 */
export function injectRowCue(windowS: number, events = true): (row: TradeRow) => AttentionCue | null {
  const live = inject(LiveValuesStore);
  const clock = inject(CLOCK);
  const attention = inject(AttentionService);
  const seen = events ? (cue: AttentionCue) => attention.isSeen(cue) : () => true;
  return (row) => rowCue(row, live.status(), clock(), windowS, seen);
}

/** Opening a row (activate, drawer, detail) marks its event seen (§2.2); a seen event is not rewritten. */
export function markOpened(attention: AttentionService, row: TradeRow | null): void {
  const cue = row ? eventCue(row) : null;
  if (cue && !attention.isSeen(cue)) attention.markSeen(cue);
}

/** Handoff 16: on a first run the first answer to each distinct query is history; a later refresh of it is news. */
export class FirstLoadSeed {
  private readonly done = new Set<string>();

  constructor(private readonly attention: AttentionService) {}

  seed(query: unknown, rows: readonly TradeRow[]): void {
    const key = JSON.stringify(query ?? null);
    if (this.done.has(key)) return;
    this.done.add(key);
    this.attention.seedIfFirstRun(rows.map(eventCue).filter((cue): cue is AttentionCue => cue !== null));
  }
}
```

- [ ] **Step 4: Write the failing tests — the directive's chip cell and the table**

Append to `frontend/src/app/ui/attention/attention.directive.spec.ts` (add
`Component` and `signal` to its `@angular/core` import if missing):

```ts
@Component({
  imports: [SbAttention],
  template: `<table><tbody><tr [sbAttention]="cue()">@if (cells()) {<td class="lead">›</td><td data-att-chip>AAPL</td>}</tr></tbody></table>`,
})
class ChipCellHost {
  readonly cue = signal<AttentionCue | null>(null);
  readonly cells = signal(false);
}

describe('SbAttention chip cell (V253-14)', () => {
  it('puts a row chip in its [data-att-chip] cell, also when the cells render after the cue', async () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(),
      { provide: ATTENTION_STORAGE, useValue: { getItem: () => '[]', setItem: () => undefined } }] });
    const fixture = TestBed.createComponent(ChipCellHost);
    fixture.componentInstance.cue.set({ kind: 'stop', id: 'p1', chip: 'STOP', announce: null, assertive: true });
    fixture.detectChanges();
    fixture.componentInstance.cells.set(true);
    fixture.detectChanges();
    await fixture.whenStable();
    const chip = (fixture.nativeElement as HTMLElement).querySelector('.att-chip')!;
    expect(chip.parentElement!.hasAttribute('data-att-chip')).toBe(true);
  });
});
```

Append to `frontend/src/app/ui/data-table/data-table.spec.ts` (imports:
`AttentionCue` from `../attention/attention`, `ATTENTION_STORAGE` from
`../attention/attention.service`):

```ts
interface CueRow { id: string; ticker: string }
const STOP_A: AttentionCue = { kind: 'stop', id: 'a', chip: 'STOP', announce: null, assertive: true };

@Component({
  imports: [DataTable],
  template: `<sb-data-table [rows]="rows" [columns]="columns" [visible]="['id', 'ticker']" [rowKey]="key"
    [rowAttention]="cueFn()" [cardsAt]="cards()" (rowActivate)="activated.push($event)" />`,
})
class AttentionHost {
  readonly rows: CueRow[] = [{ id: 'a', ticker: 'AAPL' }, { id: 'b', ticker: 'MSFT' }];
  readonly columns: ColumnDef<CueRow>[] = [{ key: 'id', header: 'Id' }, { key: 'ticker', header: 'Ticker' }];
  readonly key = (row: CueRow) => row.id;
  readonly cards = signal<boolean | null>(false);
  readonly activated: CueRow[] = [];
  readonly cueFn = signal<((row: CueRow) => AttentionCue | null) | null>((row) => (row.id === 'a' ? STOP_A : null));
}

describe('DataTable rowAttention (spec v253 §2, Handoff 18)', () => {
  let written: string[];
  function mount(cards = false) {
    written = [];
    installDialogPolyfill();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideRouter([]),
      { provide: ATTENTION_STORAGE, useValue: { getItem: () => '[]', setItem: (_k: string, v: string) => { written = JSON.parse(v); } } }] });
    const fixture = TestBed.createComponent(AttentionHost);
    fixture.componentInstance.cards.set(cards);
    fixture.detectChanges();
    return fixture;
  }

  it('rings a cued row and puts its chip in the identity (pinned) cell, not the first', async () => {
    const fixture = mount();
    await fixture.whenStable();
    const [a, b] = Array.from((fixture.nativeElement as HTMLElement).querySelectorAll('tbody tr.row'));
    expect([...a.classList]).toEqual(expect.arrayContaining(['att', 'att-stop', 'att-ring']));
    expect(a.querySelector('td.pin[data-att-chip] .att-chip')!.textContent).toBe('STOP');
    expect(b.classList).not.toContain('att');
    expect(b.querySelector('.att-chip')).toBeNull();
  });

  it('a row click marks its cue seen and still emits; a row with no cue writes nothing', () => {
    const fixture = mount();
    const rows = (fixture.nativeElement as HTMLElement).querySelectorAll<HTMLElement>('tbody tr.row');
    rows[1].querySelector('td')!.click();
    expect(written).toEqual([]);
    rows[0].querySelector('td')!.click();
    expect(written).toEqual(['stop:a']);
    expect(fixture.componentInstance.activated.map((row) => row.id)).toEqual(['b', 'a']);
  });

  it('a compact card carries the cue, and a tap that opens the row drawer marks it seen', () => {
    const fixture = mount(true);
    const card = (fixture.nativeElement as HTMLElement).querySelector<HTMLElement>('li.compact-row')!;
    expect(card.classList).toContain('att-stop');
    expect(card.querySelector(':scope > .att-chip')!.textContent).toBe('STOP');
    card.querySelector<HTMLButtonElement>('.compact-hit')!.click();
    expect(written).toEqual(['stop:a']);
  });

  it('no rowAttention: no ring, no chip, nothing written on a click', () => {
    const fixture = mount();
    fixture.componentInstance.cueFn.set(null);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    el.querySelector<HTMLElement>('tbody tr.row td')!.click();
    expect([el.querySelectorAll('.att').length, el.querySelectorAll('.att-chip').length, written]).toEqual([0, 0, []]);
  });
});
```

- [ ] **Step 5: Run them to verify they fail**

`node frontend/scripts/ng-test.mjs frontend --include src/app/ui/attention/attention.directive.spec.ts --include src/app/ui/data-table/data-table.spec.ts`
Expected: FAIL — `rowAttention` is not an input; the directive's chip lands in the first cell or on the `<tr>`.

- [ ] **Step 6: Implement — directive, table, list-card chip**

`attention.directive.ts`: add `Injector` and `afterNextRender` to the
`@angular/core` import and `private readonly injector = inject(Injector);`.
In `show()`, the two lines that find `cell` and append the chip become
`this.placeChip();`. Add:

```ts
  /** A row's chip goes in its `[data-att-chip]` cell (a table's identity column), else its first cell.
   *  A table row's cells can render after this effect; placement then waits one render. */
  private placeChip(deferred = false): void {
    const chip = this.chip;
    if (!chip) return;
    const cell = this.host.tagName === 'TR'
      ? this.host.querySelector(':scope > [data-att-chip]') ?? this.host.querySelector(':scope > td, :scope > th')
      : this.host;
    if (cell || deferred) (cell ?? this.host).appendChild(chip);
    else afterNextRender(() => { if (this.chip === chip) this.placeChip(true); }, { injector: this.injector });
  }
```

`data-table.ts`: import `SbAttention` (`../attention/attention.directive`),
`AttentionCue` (`../attention/attention`) and `AttentionService`
(`../attention/attention.service`); add `SbAttention` to the component's
`imports`. Below `rowClass`:

```ts
  /** v253 §2: a row's attention cue (ring, chip, halo), or null. Opening a row
   *  here -- a click, a card tap, the row drawer -- marks its cue seen. */
  readonly rowAttention = input<((row: T) => AttentionCue | null) | null>(null);
  private readonly attention = inject(AttentionService);

  protected cueOf(row: T): AttentionCue | null {
    return this.rowAttention()?.(row) ?? null;
  }

  private opened(row: T): void {
    const cue = this.cueOf(row);
    if (cue) this.attention.markSeen(cue);
  }
```

Template: `<li class="compact-row" [class]="rowClass()(row)">` gains
`[sbAttention]="cueOf(row)"`; `<tr class="row" [class]="rowClass()(row)" …>`
gains `[sbAttention]="cueOf(row)"`; the inline-column
`<td [class.num]="col.numeric" [class.pin]="col.key === pinKey()">` gains
`[attr.data-att-chip]="col.key === pinKey() ? '' : null"`. `onCompactTap`
starts with `this.opened(row);`. In `activate`, `this.opened(row);` goes
right before `this.rowActivate.emit(row);`, after the control guard, so a
click on a cell's own button or link marks nothing.

`frontend/src/styles/_motion.scss`, directly below the `.att-chip` rule:

```scss
/* V253-14: on a list card the chip is its own line under the card's button (data-table compact rows). */
li.att > .att-chip { margin: 0 var(--space-10) var(--space-8); }
```

- [ ] **Step 7: Run them to verify they pass**

`node frontend/scripts/ng-test.mjs frontend --include src/app/ui/attention/row-cue.spec.ts --include src/app/ui/attention/attention.directive.spec.ts --include src/app/ui/data-table/data-table.spec.ts --include src/app/ui/motion-css.spec.ts`
Expected: PASS (the motion-css gate accepts the rule: it animates nothing).

- [ ] **Step 8: Commit**

```bash
git add frontend/src/app/ui/attention/row-cue.ts frontend/src/app/ui/attention/row-cue.spec.ts
git commit -m "feat(ui): row-cue helpers -- injectRowCue, markOpened, first-load seeding (V253-14)"
git add frontend/src/app/ui/attention/attention.directive.ts frontend/src/app/ui/attention/attention.directive.spec.ts frontend/src/app/ui/data-table/data-table.ts frontend/src/app/ui/data-table/data-table.spec.ts frontend/src/styles/_motion.scss
git commit -m "feat(ui): sb-data-table rowAttention -- ring, identity-cell chip, seen on open (V253-14)"
```

Nothing renders a cue on a real page until V253-14b, which runs the browser
check.

### Task V253-14b: Positions table and trade drawer on `rowAttention`, the panel's header chips, the browser check

**Model:** sonnet — three existing components gain a few lines each on V253-14's helpers; the browser script is given whole.

**Files:**
- Modify: `frontend/src/app/workspaces/dashboard/positions-table.ts` + `positions-table.spec.ts`
- Modify: `frontend/src/app/workspaces/dashboard/trade-drawer.ts` + `trade-drawer.spec.ts`
- Modify: `frontend/src/app/workspaces/dashboard/dashboard.ts` + `dashboard.spec.ts` (Handoff 35: the header chips go in the panel's `[panel-actions]`, and only the dashboard template owns that panel)
- Scratch (not committed): `logs/v253/attention-check.mjs`

The ledger's `positions-table.component.scss` is not edited: the table
adds no markup of its own; the chips' look is in `_motion.scss` and the
two chip components.

**Interfaces:**
- Consumes: V253-14 `DataTable.rowAttention`, `injectRowCue`, `markOpened`, `FirstLoadSeed`; V253-13 `MarketChip`; V253-13b `AttentionCount`, `AttentionService.setOffscreen`, `politeMessage`; `AttentionService.markSeen`, `ATTENTION_STORAGE`; `DASHBOARD_PRICE_WINDOW_S` (`ui/age-hint.ts`); `TradesStore.rows`/`dataQuery`/`empty`; `CLOCK`; `FakeLiveValues`.
- Produces: positions-table `readonly cueFor: (row: TradeRow) => AttentionCue | null` (ledger); `TradeDrawer` marks its row's event seen on open (V253-15's trades list reuses the drawer, so its desktop opens are covered here).

- [ ] **Step 1: Write the failing tests — positions table, drawer, dashboard header**

`positions-table.spec.ts`: add `signal` to the `@angular/core` import, and
import `TradeRow` (`../../api/models`), `LiveValuesStore`
(`../../stores/live-values.store`), `FakeLiveValues`
(`../../testing/fake-live-values`), `CLOCK` (`../../ui/clock`),
`ATTENTION_STORAGE` and `AttentionService`
(`../../ui/attention/attention.service`). Above `describe('positions table'`:

```ts
const NOW = Date.parse('2026-11-27T15:00:00Z');
/** The seen-store; `raw = null` makes the next mount a first run. */
const seenStore = { raw: '[]' as string | null,
  getItem(): string | null { return this.raw; }, setItem(_k: string, v: string) { this.raw = v; } };
const trade = (o: Partial<TradeRow> = {}) => ({
  id: 'p1', origin: 'plan', status: 'ACTIVE', ticker: 'AAPL', direction: 'bullish', entry: 100, stop_loss: 96,
  risk_stop: 96, current_price: 105, current_price_stale: false, price_as_of: new Date(NOW - 5000).toISOString(),
  exit_price: null, leg_index: 0, leg_total: 1, close_reason: null, ...o,
}) as TradeRow;
```

In its `beforeEach`, set `seenStore.raw = '[]';` first and add to the
providers `{ provide: ATTENTION_STORAGE, useValue: seenStore }`,
`{ provide: LiveValuesStore, useClass: FakeLiveValues }` and
`{ provide: CLOCK, useValue: signal(NOW) }`. Inside the describe:

```ts
  /** The Open tab answers with `items`. */
  function answer(f: ReturnType<typeof mount>, items: TradeRow[]): HTMLElement {
    const store = f.debugElement.injector.get(TradesStore) as unknown as Parameters<typeof patchState>[0];
    patchState(store, { data: { items, total: items.length, page: 1, per_page: 10 } as never,
      dataQuery: { status: 'ACTIVE', page: 1, per_page: 10 }, loading: false });
    f.detectChanges();
    return f.nativeElement as HTMLElement;
  }
  const cued = { columns: [{ key: 'ticker', header: 'Ticker' }], visibleFor: () => ['ticker'] };

  it('rings an unseen fill and drops it once the fill is seen (V253-14)', () => {
    const f = mount(cued);
    const el = answer(f, [trade()]);
    expect(el.querySelector('tbody tr.row')!.classList).toContain('att-filled');
    expect(el.querySelector('tbody .att-chip')!.textContent).toBe('FILLED');
    TestBed.inject(AttentionService).markSeen({ kind: 'filled', id: 'p1', chip: 'FILLED', announce: null, assertive: false });
    f.detectChanges();
    expect(el.querySelector('tbody tr.row')!.classList).not.toContain('att');
  });

  it('on a first run the first answer is history, unspoken; a fill on refresh is news (V253-14)', () => {
    seenStore.raw = null;
    const f = mount(cued);
    let el = answer(f, [trade()]);
    expect(el.querySelectorAll('tbody .att').length).toBe(0);
    expect(TestBed.inject(AttentionService).politeMessage()).toBe('');
    el = answer(f, [trade(), trade({ id: 'p2', ticker: 'MSFT' })]);
    const rows = el.querySelectorAll('tbody tr.row');
    expect([rows[0].classList.contains('att'), rows[1].classList.contains('att-filled')]).toEqual([false, true]);
  });

  it('cueFor reads the dashboard price window: near stop at 0.25R (V253-14)', () => {
    const f = mount(cued);
    expect(f.componentInstance.cueFor(trade({ current_price: 97 }))?.kind).toBe('near');
  });
```

`trade-drawer.spec.ts`: import `ATTENTION_STORAGE` from
`../../ui/attention/attention.service`. Above the describe holding `mount`:

```ts
const seenStore = { raw: '[]' as string | null, writes: 0,
  getItem(): string | null { return this.raw; }, setItem(_k: string, v: string) { this.raw = v; this.writes++; } };
```

In that describe's `beforeEach`, set `seenStore.raw = '[]'; seenStore.writes = 0;`
first and add `{ provide: ATTENTION_STORAGE, useValue: seenStore }` to its
providers. Inside it:

```ts
  it('opening the drawer marks the row\'s event seen, once (V253-14)', () => {
    mount(tradeRow({ status: 'ACTIVE' }));
    fixture.detectChanges();
    expect([JSON.parse(seenStore.raw!), seenStore.writes]).toEqual([['filled:t1'], 1]);
  });

  it('a close with no cue writes nothing (V253-14)', () => {
    mount(tradeRow({ status: 'CLOSED', close_reason: 'manual', exit_price: 101 }));
    expect(seenStore.writes).toBe(0);
  });
```

`dashboard.spec.ts`: import `ATTENTION_STORAGE` and `AttentionService` from
`../../ui/attention/attention.service`; in `seed()`'s providers add
`{ provide: ATTENTION_STORAGE, useValue: { getItem: () => '[]', setItem: () => undefined } }`.
Append:

```ts
describe('Dashboard attention header chips (V253-14, Handoff 35)', () => {
  it('puts MARKET CLOSED and the off-screen count in the positions panel header', async () => {
    const fixture = await loaded();
    const el = fixture.nativeElement as HTMLElement;
    const actions = () => el.querySelector('sb-panel.positions-panel header .actions')!;
    expect([actions().querySelector('.market-chip'), actions().querySelector('.att-count')]).toEqual([null, null]);
    (TestBed.inject(LiveValuesStore) as unknown as FakeLiveValues).status.set({ session: 'closed', last_close_at: null,
      stale_price_s: null, heartbeat: { beat_at: null, cadence_s: 15, stalled: false } } as never);
    TestBed.inject(AttentionService).setOffscreen('stop:x', el.querySelector('sb-panel.positions-panel sb-positions-table')!);
    fixture.detectChanges();
    expect(actions().querySelector('sb-market-chip')!.textContent!.trim()).toBe('MARKET CLOSED');
    expect(actions().querySelector('.att-count')!.textContent).toContain('1 new');
  });
});
```

- [ ] **Step 2: Run them to verify they fail**

`node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/dashboard/positions-table.spec.ts --include src/app/workspaces/dashboard/trade-drawer.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts`
Expected: FAIL — no `.att` row, no `cueFor`, nothing written, no header chips.

- [ ] **Step 3: Implement — positions table, drawer, dashboard**

`positions-table.ts`: import `DASHBOARD_PRICE_WINDOW_S` (`../../ui/age-hint`),
`AttentionService` (`../../ui/attention/attention.service`) and
`FirstLoadSeed`, `injectRowCue` (`../../ui/attention/row-cue`). On
`<sb-data-table` add `[rowAttention]="cueFor"`. In the class, below `trades`:

```ts
  /** v253 §2: near stop, an unseen event, then stale, on the dashboard's price window. */
  readonly cueFor = injectRowCue(DASHBOARD_PRICE_WINDOW_S);
  private readonly firstLoad = new FirstLoadSeed(inject(AttentionService));
```

and at the end of the constructor:

```ts
    // Handoff 16: on a first run each query's first answer is history. A
    // component effect runs before this view's template, so seeded rows never
    // draw, halo or speak.
    effect(() => {
      if (this.otherTab() || this.trades.empty()) return;
      const rows = this.trades.rows();
      const query = this.trades.dataQuery();
      untracked(() => this.firstLoad.seed(query, rows));
    });
```

`trade-drawer.ts`: add `effect` to the `@angular/core` import; import
`AttentionService` (`../../ui/attention/attention.service`) and `markOpened`
(`../../ui/attention/row-cue`). In the class:

```ts
  private readonly attention = inject(AttentionService);

  constructor() {
    // v253 §2.2: the drawer is an open (positions table, activity feed, a ?trade= link).
    effect(() => markOpened(this.attention, this.row()));
  }
```

`dashboard.ts`: import `MarketChip` (`../../ui/attention/market-chip`) and
`AttentionCount` (`../../ui/attention/attention-count`) and add both to
`imports`. The positions panel's opening tag gains `#positionsPanel`; directly
above `<sb-market-refresh *sbIfAdmin panel-actions …>` add:

```html
      <!-- v253 §2: MARKET CLOSED once instead of dimming rows; N new ↓ while cued rows wait off screen. -->
      <sb-market-chip panel-actions />
      @if (positionsScope(); as scope) {
        <sb-attention-count panel-actions [scope]="scope" />
      }
```

In the class, beside `closeAllMenuRef`:

```ts
  /** Handoff 35: the count's scope is the panel element itself. */
  private readonly positionsPanel = viewChild('positionsPanel', { read: ElementRef });
  protected readonly positionsScope = computed<Element | null>(() => this.positionsPanel()?.nativeElement ?? null);
```

- [ ] **Step 4: Run them to verify they pass**

`node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/dashboard/positions-table.spec.ts --include src/app/workspaces/dashboard/trade-drawer.spec.ts --include src/app/workspaces/dashboard/dashboard.spec.ts --include src/app/ui/data-table/data-table.spec.ts`
`grep -cP "\x08" frontend/src/app/ui/attention/row-cue*.ts frontend/src/app/workspaces/dashboard/*.spec.ts frontend/src/app/ui/data-table/data-table.spec.ts`
Expected: PASS; every grep count `0`. If the first-run test sees a ring or a
spoken message, the seed effect ran after the table drew: move the seed call
into `TradesStore`'s answer path for this component (never paper over it
with a second `detectChanges`).

- [ ] **Step 5: Three widths and reduced motion (Handoff 32, 35)**

The browser check that V253-12, V253-13 and V253-13b deferred. Write the
scratch script `logs/v253/attention-check.mjs` (not committed):

```js
// v253 V253-14: rings, chips, halo and header chips at 390/820/1440, normal and reduced motion.
// Persistent profile signed in by browse.mjs login; this script holds no credential.
import { mkdirSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { homedir } from 'node:os';
import { join } from 'node:path';

const { chromium } = createRequire(join(process.cwd(), 'frontend', 'package.json'))('playwright');
const arg = (name) => { const i = process.argv.indexOf(name); return i < 0 ? null : process.argv[i + 1]; };
const [base, tab, closed] = [arg('--base'), Number(arg('--tab') ?? 2), process.argv.includes('--closed')];
const out = join('logs', 'v253', 'shots-14');
mkdirSync(out, { recursive: true });
const PROFILE = join(process.env.LOCALAPPDATA ?? join(homedir(), '.cache'), 'swingbot-playwright', 'profile');
const ctx = await chromium.launchPersistentContext(PROFILE, { headless: false });
// '[]' = not a first run, so every current event shows (Handoff 16).
await ctx.addInitScript(() => localStorage.setItem('sb.attention.seen', '[]'));
if (closed) {
  await ctx.route('**/api/v1/market/updates**', async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    if (json.status) json.status.session = 'closed';
    await route.fulfill({ response, json });
  });
}
const page = ctx.pages()[0] ?? (await ctx.newPage());
const report = [];
for (const reduce of [false, true]) {
  await page.emulateMedia({ reducedMotion: reduce ? 'reduce' : 'no-preference' });
  for (const width of [390, 820, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto(`${base}/app/dashboard`);
    await page.locator('sb-positions-table [role="tab"]').nth(tab - 1).click();
    await page.waitForTimeout(2500);
    report.push({ width, reduce, ...(await page.evaluate(() => {
      const halo = document.querySelector('.att-halo');
      return {
        cued: [...document.querySelectorAll('sb-positions-table .att')].map((n) => [...n.classList].filter((c) => c.startsWith('att')).join(' ')),
        chips: [...document.querySelectorAll('sb-positions-table .att-chip')].map((n) => n.textContent),
        haloing: document.querySelectorAll('.att-halo').length,
        haloAnimation: halo ? getComputedStyle(halo).animationName : null,
        header: [...document.querySelectorAll('.positions-panel header .actions :is(.market-chip, .att-count)')].map((n) => n.textContent.trim()),
        overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      };
    })) });
    await page.screenshot({ path: join(out, `dashboard-${width}${reduce ? '-reduced' : ''}${closed ? '-closed' : ''}.png`), fullPage: true });
  }
}
writeFileSync(join(out, `report${closed ? '-closed' : ''}.json`), JSON.stringify(report, null, 2));
await ctx.close();
```

Run `node frontend/scripts/browse.mjs login --base <local>`, then
`node logs/v253/attention-check.mjs --base <local> --tab 2` (Open) and again
with `--tab 1` (Pending) and with `--tab 2 --closed`. Expected in
`report*.json` and the PNGs:

- every entry: `overflow` 0; `cued` lists each row's classes (an Open row:
  `att att-filled att-ring`, or `att att-near att-edge` within 0.25R; a
  Pending row: `att att-new att-dot`) and `chips` matches (`FILLED`, `NEAR`,
  `NEW`, `STALE 3m` while the market is open and the price old). An empty
  tab gives empty lists: pick a tab the local replica has rows on.
- `reduce: false`: `haloing` between 1 and 3 and `haloAnimation` starts with
  `sb-att-halo`; `reduce: true`: `haloAnimation` is `none` and the ring
  still shows in the PNG.
- 390: each card's chip is its own line under the card; 820 and 1440: the
  chip sits in the Ticker cell and the 2px ring runs round the whole row.
- `--closed`: `header` holds `MARKET CLOSED` at every width, wrapping under
  the panel title at 390; no `att-stale` in `cued`; rows are not dimmed.
- At 390 on a tab with more cued rows than fit, `header` shows `N new`;
  tapping it in the headed window scrolls to the first cued row.

Paste the report summary into the task's review notes.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/dashboard/positions-table.ts frontend/src/app/workspaces/dashboard/positions-table.spec.ts frontend/src/app/workspaces/dashboard/trade-drawer.ts frontend/src/app/workspaces/dashboard/trade-drawer.spec.ts
git commit -m "feat(ui): dashboard positions table shows attention cues; the trade drawer marks them seen (V253-14b)"
git add frontend/src/app/workspaces/dashboard/dashboard.ts frontend/src/app/workspaces/dashboard/dashboard.spec.ts
git commit -m "feat(ui): MARKET CLOSED and N new chips in the positions panel header (V253-14b)"
```

### Task V253-15: Wire the trades list, plan detail and the shell's awaiting section

**Model:** sonnet — four components gain a few lines each on V253-14's helpers; the awaiting-dot reading is settled (Handoff 38).

**Files:**
- Modify: `frontend/src/app/workspaces/trades/trades.ts` + `trades.spec.ts`
- Modify: `frontend/src/app/workspaces/trades/trade-detail.ts` + `trade-detail.spec.ts`
- Modify: `frontend/src/app/workspaces/plans/plan-detail.ts` + `plan-detail.spec.ts`
- Modify: `frontend/src/app/shell/live/live-awaiting-section.ts` + `live-awaiting-section.spec.ts`

**Interfaces:**
- Consumes: V253-14 `rowAttention`, `injectRowCue`, `markOpened`, `FirstLoadSeed`; V253-13 `MarketChip`; V253-13b `AttentionCount`, `setOffscreen`; V253-11 `CHIP_TEXT`, `isSeen`/`markSeen`/`seedIfFirstRun`, `ATTENTION_STORAGE`; V253-12 `SbAttention` (`kind` = kind-only cue); `PAGE_PRICE_WINDOW_S`; `LiveStore.events`. Sources and what each means here: Handoff 38.
- Produces: nothing later tasks use; spec-only exports in `live-awaiting-section.ts`: `alertCue(planId: string): AttentionCue`, `alertedPlanIds(events: readonly LiveEvent[]): string[]`.

- [ ] **Step 1: Write the failing tests**

`trades.spec.ts`: import `ATTENTION_STORAGE`, `AttentionService` (`../../ui/attention/attention.service`). Below `let role`:

```ts
/** V253-15: the seen-store. null = a first run (the default, so older tests see their first answer seeded, no cues). */
let seenRaw: string | null = null;
const seenStore = { getItem: () => seenRaw, setItem: (_k: string, v: string) => { seenRaw = v; } };
```

The top-level `beforeEach(() => { role = 'admin'; });` becomes `beforeEach(() => { role = 'admin'; seenRaw = null; });`. Add `{ provide: ATTENTION_STORAGE, useValue: seenStore }` to every `providers:` array in the file that lists `TradesStore,` (`grep -n "TradesStore,$" frontend/src/app/workspaces/trades/trades.spec.ts`: `render()` and two others). Append:

```ts
describe('Trades attention cues (V253-15)', () => {
  const active = (id: string, ticker = 'AAPL') =>
    row({ id, ticker, status: 'ACTIVE', exit_price: null, current_price: 105, price_as_of: AT });
  function mounted(): ComponentFixture<Trades> {
    const fixture = render();
    (fixture.componentInstance as unknown as { setDensity(d: 'full' | 'compact'): void }).setDensity('full');
    return fixture;
  }
  function answer(fixture: ComponentFixture<Trades>, items: TradeRow[]): HTMLElement {
    patchState(unprotected(TestBed.inject(TradesStore)), {
      data: { items, total: items.length, page: 1, per_page: 50 }, query: { page: 1, per_page: 50 },
    });
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('rings an unseen fill with its chip; a row click marks it seen and the ring drops', () => {
    seenRaw = '[]';
    const f = mounted();
    const el = answer(f, [active('a')]);
    const tr = el.querySelector<HTMLElement>('tbody tr.row')!;
    expect([...tr.classList]).toEqual(expect.arrayContaining(['att', 'att-filled', 'att-ring']));
    expect(tr.querySelector('.att-chip')!.textContent).toBe('FILLED');
    tr.querySelector('td')!.click();
    f.detectChanges();
    expect(JSON.parse(seenRaw!)).toEqual(['filled:a']);
    expect(el.querySelector('tbody tr.row')!.classList).not.toContain('att');
  });

  it('on a first run the first answer is history; a fill on a later answer is news', () => {
    const f = mounted();
    let el = answer(f, [active('a')]);
    expect(el.querySelectorAll('tbody .att').length).toBe(0);
    el = answer(f, [active('a'), active('b', 'MSFT')]);
    const rows = el.querySelectorAll('tbody tr.row');
    expect([rows[0].classList.contains('att'), rows[1].classList.contains('att-filled')]).toEqual([false, true]);
  });

  it('a close with no cue draws nothing (CLOSED, manual)', () => {
    seenRaw = '[]';
    const el = answer(mounted(), [row({ id: 'a', close_reason: 'manual' })]);
    expect(el.querySelectorAll('tbody .att, tbody .att-chip').length).toBe(0);
  });

  it('puts MARKET CLOSED and the off-screen count in the page header', () => {
    const f = mounted();
    const el = answer(f, [active('a')]);
    const header = () => el.querySelector('sb-page [page-actions]')!;
    expect([header().querySelector('.market-chip'), header().querySelector('.att-count')]).toEqual([null, null]);
    (TestBed.inject(LiveValuesStore) as unknown as FakeLiveValues).status.set({ session: 'closed', last_close_at: null,
      stale_price_s: null, heartbeat: { beat_at: null, cadence_s: 15, stalled: false } } as never);
    TestBed.inject(AttentionService).setOffscreen('filled:x', el.querySelector('.table-body sb-data-table')!);
    f.detectChanges();
    expect(header().querySelector('sb-market-chip')!.textContent!.trim()).toBe('MARKET CLOSED');
    expect(header().querySelector('.att-count')!.textContent).toContain('1 new');
  });
});
```

`trade-detail.spec.ts`: import `ATTENTION_STORAGE` from `../../ui/attention/attention.service`. Below `const ID = …`:

```ts
/** V253-15: a memory seen-store; '[]' = not a first run. */
const memorySeen = (raw: string | null = '[]') => ({ raw, writes: 0,
  getItem(): string | null { return this.raw; }, setItem(_k: string, v: string) { this.raw = v; this.writes++; } });
```

Add `{ provide: ATTENTION_STORAGE, useValue: memorySeen() }` to every `providers:` array that lists `TradeDetailStore,` (`grep -n "TradeDetailStore,$" frontend/src/app/workspaces/trades/trade-detail.spec.ts`). Inside `describe('TradeDetail — identity line (v166 TD6)'`, below its `mount`:

```ts
  const seenOf = () => TestBed.inject(ATTENTION_STORAGE) as unknown as ReturnType<typeof memorySeen>;
  const titleOf = (el: HTMLElement) => el.querySelector('header.head > .identity > .trade-title')!;

  it('opening the trade marks its event seen, once, and draws no event chip (V253-15)', () => {
    const { el } = mount('CLOSED', { leg_index: 0, close_reason: 'loss', exit_price: 95 });
    expect([JSON.parse(seenOf().raw!), seenOf().writes]).toEqual([[`stop:${ID}`], 1]);
    expect(titleOf(el).querySelector('.att-chip')).toBeNull();
  });

  it('keeps the near-stop edge on the title while the condition holds (V253-15)', () => {
    const { el } = mount('ACTIVE', { leg_index: 0, current_price: 96 });   // entry 100, stop 95: 0.2R away
    expect([...titleOf(el).classList]).toEqual(expect.arrayContaining(['att', 'att-near']));
    expect(titleOf(el).querySelector('.att-chip')!.textContent).toBe('NEAR');
    expect(JSON.parse(seenOf().raw!)).toEqual([`filled:${ID}`]);
  });

  it('a close with no cue writes nothing and draws nothing (V253-15)', () => {
    const { el } = mount('CLOSED', { leg_index: 0, close_reason: 'manual', exit_price: 101 });
    expect([seenOf().writes, titleOf(el).classList.contains('att')]).toEqual([0, false]);
  });
```

`plan-detail.spec.ts`: import `ATTENTION_STORAGE` from `../../ui/attention/attention.service`. Inside `describe('PlanDetail'`, declare `let seen: { raw: string | null; writes: number };` beside `backend`; at the top of its `beforeEach`:

```ts
    seen = { raw: '[]', writes: 0 };
    const store = { getItem: () => seen.raw, setItem: (_k: string, v: string) => { seen.raw = v; seen.writes++; } };
```

and add `{ provide: ATTENTION_STORAGE, useValue: store }` to its providers. Below `function render`:

```ts
  it('opening a pending plan marks its new alert seen (V253-15)', () => {
    render('PENDING', { leg_index: 0 });
    expect([JSON.parse(seen.raw!), seen.writes]).toEqual([[`new:${PLAN_ID}`], 1]);
  });

  it('a legacy id writes nothing (V253-15)', () => {
    mount(LEGACY_ID);
    expect(seen.writes).toBe(0);
  });
```

`live-awaiting-section.spec.ts`: add `signal` to the `@angular/core` import; import `LiveEvent` with `LiveAwaiting`, `LiveStore` (`../../stores/live.store`), `ATTENTION_STORAGE`, `AttentionService` (`../../ui/attention/attention.service`), and `alertCue`, `alertedPlanIds` from `./live-awaiting-section`. `describe('LiveAwaitingSection'`'s `beforeEach` providers gain `{ provide: LiveStore, useValue: { events: signal<readonly LiveEvent[]>([]) } }` and `{ provide: ATTENTION_STORAGE, useValue: { getItem: () => '[]', setItem: () => undefined } }`. Append:

```ts
const alerted = (ref: string | null, kind: LiveEvent['kind'] = 'plan_alerted'): LiveEvent =>
  ({ at: ago(2), kind, text: 'Alert · AAPL', tone: 'info', ref, pnl: null });

describe('alertedPlanIds (V253-15, Handoff 38)', () => {
  it('lists each alerted plan once and drops the ones that filled or carry no ref', () =>
    expect(alertedPlanIds([alerted('a'), alerted('b'), alerted('a'), alerted('b', 'paper_filled'), alerted(null)]))
      .toEqual(['a']));
});

describe('LiveAwaitingSection attention (V253-15, Handoff 38)', () => {
  let raw: string | null;
  const events = signal<readonly LiveEvent[]>([]);
  function mount(feed: LiveEvent[], value: LiveAwaiting = awaiting(), first = false) {
    raw = first ? null : '[]';
    events.set(feed);
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideRouter([]),
      { provide: LiveStore, useValue: { events } },
      { provide: ATTENTION_STORAGE, useValue: { getItem: () => raw, setItem: (_k: string, v: string) => { raw = v; } } }] });
    const fixture = TestBed.createComponent(LiveAwaitingSection);
    fixture.componentRef.setInput('awaiting', value);
    fixture.componentRef.setInput('now', NOW);
    fixture.detectChanges();
    return fixture;
  }
  const figure = (f: ReturnType<typeof mount>) => (f.nativeElement as HTMLElement).querySelector('.figure')!;

  it('puts the NEW dot on the count while an alerted plan is unopened; opening the plan clears it', () => {
    const f = mount([alerted('p1')]);
    expect([...figure(f).classList]).toEqual(expect.arrayContaining(['att', 'att-new', 'att-dot']));
    expect(figure(f).querySelector('.att-chip')!.textContent).toBe('NEW');
    expect((f.nativeElement as HTMLElement).querySelector('.att-halo')).toBeNull();
    TestBed.inject(AttentionService).markSeen(alertCue('p1'));
    f.detectChanges();
    expect(figure(f).classList).not.toContain('att');
  });

  it.each<[string, LiveEvent[], Partial<LiveAwaiting>]>([
    ['the alert filled', [alerted('p1'), alerted('p1', 'paper_filled')], {}],
    ['the feed is empty', [], {}],
    ['nothing awaits', [alerted('p1')], { count: 0, next_expiry: null }],
  ])('shows no dot when %s', (_label, feed, change) => {
    expect(figure(mount(feed, awaiting(change))).classList).not.toContain('att');
  });

  it('on a first run the alerts already in the feed are history; a later alert is news', () => {
    const f = mount([alerted('p1')], awaiting(), true);
    expect(figure(f).classList).not.toContain('att');
    events.set([alerted('p2'), alerted('p1')]);
    f.detectChanges();
    expect(figure(f).classList).toContain('att-new');
    expect(JSON.parse(raw!)).toEqual(['new:p1']);
  });
});
```

- [ ] **Step 2: Run them to verify they fail**

`node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts --include src/app/workspaces/plans/plan-detail.spec.ts --include src/app/shell/live/live-awaiting-section.spec.ts`
Expected: FAIL (no cues, nothing written on open, no header chips, missing exports).

- [ ] **Step 3: Implement**

`trades.ts`: add `ElementRef` to the `@angular/core` import. Import `PAGE_PRICE_WINDOW_S` (`../../ui/age-hint`), `MarketChip` (`../../ui/attention/market-chip`), `AttentionCount` (`../../ui/attention/attention-count`), `AttentionService` (`../../ui/attention/attention.service`) and `FirstLoadSeed`, `injectRowCue` (`../../ui/attention/row-cue`). Add `MarketChip, AttentionCount` to `imports`. Template: `<div page-primary class="table-body">` becomes `<div page-primary class="table-body" #tableBody>`; `<sb-data-table` gains `[rowAttention]="cueFor"`; directly inside `<div page-actions class="page-actions">`, first:

```html
        <!-- v253 §2: MARKET CLOSED once instead of dimming rows; N new ↓ while cued rows wait off screen. -->
        <sb-market-chip />
        @if (tableScope(); as scope) { <sb-attention-count [scope]="scope" /> }
```

In the class, below `private readonly session = inject(SessionStore);`:

```ts
  /** v253 §2: near stop, an unseen event, then stale, on the page price window. A row click,
   *  card tap or the overview drawer marks the event seen (sb-data-table, TradeDrawer). */
  protected readonly cueFor = injectRowCue(PAGE_PRICE_WINDOW_S);
  private readonly firstLoad = new FirstLoadSeed(inject(AttentionService));
  private readonly tableBody = viewChild('tableBody', { read: ElementRef });
  /** Handoff 35: the count's scope is the element holding the table. */
  protected readonly tableScope = computed<Element | null>(() => this.tableBody()?.nativeElement ?? null);
  /** Handoff 16: on a first run each query's first answer is history. A component effect runs
   *  before this view's template, so seeded rows never draw, halo or speak. */
  private readonly seedFirstLoad = effect(() => {
    if (this.store.empty()) return;
    const rows = this.store.rows();
    const query = this.store.dataQuery();
    untracked(() => this.firstLoad.seed(query, rows));
  });
```

`trade-detail.ts`: import `PAGE_PRICE_WINDOW_S` (`../../ui/age-hint`), `SbAttention` (`../../ui/attention/attention.directive`), `AttentionService` (`../../ui/attention/attention.service`) and `injectRowCue`, `markOpened` (`../../ui/attention/row-cue`); add `SbAttention` to `imports`. Template: the identity heading `<div class="trade-title" role="heading" aria-level="2">` (inside `<div class="identity">`, not the loading or error `<p class="trade-title">`) gains `[sbAttention]="conditionCue(trade)"`. In the class, below `private readonly titles = inject(RouteTitleService);`:

```ts
  private readonly attention = inject(AttentionService);
  /** v253 §2: this page is the open, so its event is already seen; only near stop and stale show. */
  protected readonly conditionCue = injectRowCue(PAGE_PRICE_WINDOW_S, false);
```

At the end of the constructor:

```ts
    // v253 §2.2: opening the trade page is an open; it marks the trade's event seen
    // (also an event that lands while the page is open).
    effect(() => {
      const trade = this.store.trade();
      untracked(() => markOpened(this.attention, trade));
    });
```

`plan-detail.ts`: import `AttentionService` (`../../ui/attention/attention.service`) and `markOpened` (`../../ui/attention/row-cue`). Below `private readonly titles = inject(RouteTitleService);` add `private readonly attention = inject(AttentionService);`, and at the end of the constructor:

```ts
    // v253 §2.1: opening the plan page opens the alert; a legacy id never loads, so writes nothing.
    effect(() => {
      const trade = this.store.trade();
      untracked(() => markOpened(this.attention, trade));
    });
```

`live-awaiting-section.ts`: the `@angular/core` import becomes `ChangeDetectionStrategy, Component, computed, effect, inject, input, untracked`; import `LiveEvent` with `LiveAwaiting`, plus `LiveStore` (`../../stores/live.store`), `AttentionCue`, `AttentionKind`, `CHIP_TEXT` (`../../ui/attention/attention`), `SbAttention` (`../../ui/attention/attention.directive`), `AttentionService` (`../../ui/attention/attention.service`). Above `let nextId = 0;`:

```ts
/** The seen-store cue of one alert: the `new:<plan id>` key a PENDING row's cue writes (Handoff 38). */
export function alertCue(planId: string): AttentionCue {
  return { kind: 'new', id: planId, chip: CHIP_TEXT.new, announce: null, assertive: false };
}

/** Plan ids alerted in the live feed that have not filled there, each once (Handoff 38). */
export function alertedPlanIds(events: readonly LiveEvent[]): string[] {
  const filled = new Set(events.filter((e) => e.kind === 'paper_filled').map((e) => e.ref));
  const ids = events.filter((e) => e.kind === 'plan_alerted' && e.ref !== null && !filled.has(e.ref)).map((e) => e.ref as string);
  return [...new Set(ids)];
}
```

`imports: [RouterLink]` becomes `imports: [RouterLink, SbAttention]`; `<p class="figure">` becomes `<p class="figure" sbAttention [kind]="cueKind()">`. In the class, below `view`:

```ts
  private readonly live = inject(LiveStore);
  private readonly attention = inject(AttentionService);
  private seeded = false;

  /** v253 §2.1: the new dot while an alerted plan is unopened. Kind-only: the dock has no rows,
   *  so no halo and no announcement (the Book's rows carry those). */
  protected readonly cueKind = computed<AttentionKind | null>(() => {
    if (this.view().state !== 'ok') return null;
    return alertedPlanIds(this.live.events()).some((id) => !this.attention.isSeen(alertCue(id))) ? 'new' : null;
  });

  constructor() {
    // Handoff 16: on a first run the first non-empty feed is history.
    effect(() => {
      const ids = alertedPlanIds(this.live.events());
      if (this.seeded || ids.length === 0) return;
      this.seeded = true;
      untracked(() => this.attention.seedIfFirstRun(ids.map(alertCue)));
    });
  }
```

- [ ] **Step 4: Run them to verify they pass**

`node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/trades/trades.spec.ts --include src/app/workspaces/trades/trade-detail.spec.ts --include src/app/workspaces/plans/plan-detail.spec.ts --include src/app/shell/live/live-awaiting-section.spec.ts --include src/app/shell/live/live-dock.spec.ts --include src/app/ui/motion-css.spec.ts`
`grep -cP "\x08" frontend/src/app/workspaces/trades/trades*.ts frontend/src/app/workspaces/trades/trade-detail*.ts frontend/src/app/workspaces/plans/plan-detail*.ts frontend/src/app/shell/live/live-awaiting-section*.ts`
Expected: PASS; every grep count `0` (Handoff 38 covers `live-dock.spec.ts` and an older trades test that trips on a chip).

- [ ] **Step 5: Three widths**

Placement on these pages; V253-14b covered reduced motion and the halo (Handoff 38):

`node frontend/scripts/browse.mjs shots --base <local> --out logs/v253/shots-15 --widths 1440,1024,820,390 --path "/trades?status=ACTIVE" --path "/trades?status=PENDING" --clip "sb-page"`
`node frontend/scripts/browse.mjs shots --base <local> --out logs/v253/shots-15 --widths 1440 --path "/trades?status=PENDING" --clip "sb-live-awaiting"` (the dock, desktop)

Expected in the PNGs and `.txt` files:

- `page-scroll-x: 0` in every `.txt`.
- Unopened ACTIVE rows read `FILLED` or `NEAR`, PENDING rows `NEW`: under the card at 390, in the ringed row from 820.
- `MARKET CLOSED` (outside regular hours) wraps under the title at 390; the dock shot reads `NEW` beside its count while an alerted plan is unopened.

Open one cued ACTIVE row at 1440: after Back its ring is gone. Paste the summary into the review notes.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/trades/trades.ts frontend/src/app/workspaces/trades/trades.spec.ts
git commit -m "feat(ui): the Book's trades list shows attention cues and the header chips (V253-15)"
git add frontend/src/app/workspaces/trades/trade-detail.ts frontend/src/app/workspaces/trades/trade-detail.spec.ts frontend/src/app/workspaces/plans/plan-detail.ts frontend/src/app/workspaces/plans/plan-detail.spec.ts
git commit -m "feat(ui): trade and plan detail mark the event seen on open; near stop on the trade title (V253-15)"
git add frontend/src/app/shell/live/live-awaiting-section.ts frontend/src/app/shell/live/live-awaiting-section.spec.ts
git commit -m "feat(ui): NEW dot on the dock's awaiting count while an alerted plan is unopened (V253-15)"
```

