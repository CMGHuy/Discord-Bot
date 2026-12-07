import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { Signal, provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { provideRouter } from '@angular/router';
import { patchState } from '@ngrx/signals';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { EventName, EventStream } from '../../api/event-stream';
import { TradeRow } from '../../api/models';
import { LiveValuesStore } from '../../stores/live-values.store';
import { FakeLiveValues } from '../../testing/fake-live-values';
import { TradesStore } from '../../stores/trades.store';
import { CLOCK } from '../../ui/clock';
import { ATTENTION_STORAGE, AttentionService } from '../../ui/attention/attention.service';
import { DataTable } from '../../ui/data-table/data-table';
import { SelectionModel } from '../../ui/selection';
import { componentCss } from '../../ui/testing/component-css';
import { TRADE_EVENT_DEBOUNCE_MS } from '../../stores/trade-events';
import { PositionsTable, POSITION_TABS } from './positions-table';
import { tradeColumns } from '../trades/trades.columns';

const NOW = Date.parse('2026-11-27T15:00:00Z');
/** The seen-store; `raw = null` makes the next mount a first run. */
const seenStore = { raw: '[]' as string | null,
  getItem(): string | null { return this.raw; }, setItem(_k: string, v: string) { this.raw = v; } };
const trade = (o: Partial<TradeRow> = {}) => ({
  id: 'p1', origin: 'plan', status: 'ACTIVE', ticker: 'AAPL', direction: 'bullish', entry: 100, stop_loss: 96,
  risk_stop: 96, current_price: 105, current_price_stale: false, price_as_of: new Date(NOW - 5000).toISOString(),
  exit_price: null, leg_index: 0, leg_total: 1, close_reason: null, ...o,
}) as TradeRow;

describe('positions table', () => {
  let setQuery: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    setQuery = vi.fn();
    seenStore.raw = '[]';
    TestBed.configureTestingModule({
      providers: [
        { provide: ATTENTION_STORAGE, useValue: seenStore },
        { provide: LiveValuesStore, useClass: FakeLiveValues },
        { provide: CLOCK, useValue: signal(NOW) },
        provideZonelessChangeDetection(),
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
  });

  function mount(inputs: Record<string, unknown> = {}) {
    const f = TestBed.createComponent(PositionsTable);
    // The component provides TradesStore itself; override the instance it got.
    const store = f.debugElement.injector.get(TradesStore) as unknown as {
      setQuery: unknown;
    };
    store.setQuery = setQuery;
    f.componentRef.setInput('counts', { ACTIVE: 1, PENDING: 0, PARTIAL: 0, CLOSED: 0, CANCELLED: 0 });
    // The three other required inputs aren't this file's concern -- minimal
    // valid values so NG0950 doesn't fire before the per-test overrides run.
    f.componentRef.setInput('columns', []);
    f.componentRef.setInput('visibleFor', () => []);
    f.componentRef.setInput('rowKey', (row: { id: string }) => row.id);
    for (const [k, v] of Object.entries(inputs)) f.componentRef.setInput(k, v);
    f.detectChanges();
    return f;
  }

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

  /** Clicks the tab strip button for `id`, by its fixed POSITION_TABS index --
   *  the rendered label carries a live count too, so an id lookup is more
   *  robust than matching on label text. */
  function clickTab(f: ReturnType<typeof mount>, id: string): void {
    const index = POSITION_TABS.findIndex((t) => t.id === id);
    (f.nativeElement as HTMLElement)
      .querySelectorAll<HTMLButtonElement>('[role="tab"]')[index].click();
    f.detectChanges();
  }

  it('keeps the rows on a refresh and names the price time, not the fetch time (v253 §3)', () => {
    const f = mount();
    const store = f.debugElement.injector.get(TradesStore) as unknown as Parameters<typeof patchState>[0];
    const pricedAt = new Date(2026, 7, 23, 14, 32, 5).toISOString();
    patchState(store, {
      data: { items: [], total: 0, page: 1, per_page: 10, prices_as_of: pricedAt } as never,
      dataQuery: { status: 'ACTIVE', page: 1, per_page: 10 },
      loading: true,
    });
    f.detectChanges();
    const el = f.nativeElement as HTMLElement;
    expect(el.querySelector('sb-data-table')).not.toBeNull();
    expect(el.querySelector('.refresh-chip .refresh-text')?.textContent?.trim()).toBe('as of 14:32:05');
  });

  it('offers the five lifecycle tabs, in lifecycle order', () => {
    const f = mount();
    const labels = [...(f.nativeElement as HTMLElement).querySelectorAll('[role="tab"] .label')]
      .map((el) => el.textContent?.replace(/\s+/g, ' ').trim());
    expect(labels).toEqual([
      'Pending 0', 'Open 1', 'Partial 0', 'Closed 0', 'Cancelled 0',
    ]);
  });

  it('mirrors each tab\'s count into the compact "· N" shown below md', () => {
    const f = mount();
    const counts = [...(f.nativeElement as HTMLElement).querySelectorAll('[role="tab"] .count')]
      .map((el) => el.textContent?.trim());
    expect(counts).toEqual(['· 0', '· 1', '· 0', '· 0', '· 0']);
  });

  it('queries only the active tab, not all five', () => {
    mount();
    expect(setQuery).toHaveBeenCalledTimes(1);
    expect(setQuery.mock.calls[0][0]).toMatchObject({ status: 'ACTIVE', page: 1, per_page: 10 });
  });

  it('re-queries with the new status when a tab is chosen', () => {
    const f = mount();
    setQuery.mockClear();
    (f.nativeElement as HTMLElement)
      .querySelectorAll<HTMLButtonElement>('[role="tab"]')[0].click();
    f.detectChanges();
    expect(setQuery).toHaveBeenCalledTimes(1);
    expect(setQuery.mock.calls[0][0]).toMatchObject({ status: 'PENDING' });
  });

  it('shows the loading state, not the previous tab\'s rows, while a switched tab fetches', () => {
    const f = mount();
    const store = f.debugElement.injector.get(TradesStore) as unknown as Parameters<typeof patchState>[0];
    const el = f.nativeElement as HTMLElement;
    // The Open tab has answered its own query.
    patchState(store, {
      data: { items: [], total: 0, page: 1, per_page: 10 } as never,
      dataQuery: { status: 'ACTIVE', page: 1, per_page: 10 },
      loading: false,
    });
    f.detectChanges();
    expect(el.querySelector('sb-data-table')).not.toBeNull();

    // Switch to Partial: the fetch is in flight (setQuery is mocked, so mark it by hand).
    (el.querySelectorAll<HTMLButtonElement>('[role="tab"]')[2]).click();
    patchState(store, { loading: true });
    f.detectChanges();
    expect(el.querySelector('sb-data-table')).toBeNull();

    // The Partial answer lands: its rows show.
    patchState(store, { dataQuery: { status: 'PARTIAL', page: 1, per_page: 10 }, loading: false });
    f.detectChanges();
    expect(el.querySelector('sb-data-table')).not.toBeNull();
  });

  it('uses the device default rows per page (10 on desktop) for every lifecycle tab', () => {
    const f = mount();
    for (const tab of POSITION_TABS) clickTab(f, tab.id);

    const statuses = new Set(setQuery.mock.calls.map(([query]) => query.status));
    expect([...statuses].sort()).toEqual(POSITION_TABS.map((t) => t.status).sort());
    expect(setQuery.mock.calls.every(([query]) => query.per_page === 10)).toBe(true);
  });

  it('re-queries the selected tab when its pager changes page', () => {
    const f = mount();
    setQuery.mockClear();
    (f.componentInstance as unknown as { goToPage(page: number): void }).goToPage(2);
    f.detectChanges();

    expect(setQuery).toHaveBeenCalledWith(expect.objectContaining({ page: 2, per_page: 10 }));
  });

  it('passes the Today scope only to the closed and cancelled tabs', () => {
    const f = mount({ today: true });
    // ACTIVE is all-time regardless of the page scope.
    expect(setQuery.mock.calls.at(-1)![0].today).toBeUndefined();

    setQuery.mockClear();
    (f.nativeElement as HTMLElement)
      .querySelectorAll<HTMLButtonElement>('[role="tab"]')[3].click();
    f.detectChanges();
    expect(setQuery.mock.calls.at(-1)![0]).toMatchObject({ status: 'CLOSED', today: true });
  });

  it('orders the closed tab by close time, newest first, and the others by open time', () => {
    const f = mount();
    expect(setQuery.mock.calls.at(-1)![0].sort).toBe('-opened_at');

    setQuery.mockClear();
    clickTab(f, 'CLOSED');
    expect(setQuery.mock.calls.at(-1)![0]).toMatchObject({ status: 'CLOSED', sort: '-closed_at' });
  });

  it('resets to the first page when the tab changes', () => {
    const f = mount();
    setQuery.mockClear();
    (f.nativeElement as HTMLElement)
      .querySelectorAll<HTMLButtonElement>('[role="tab"]')[2].click();
    f.detectChanges();
    expect(setQuery.mock.calls.at(-1)![0]).toMatchObject({ page: 1 });
  });

  it('keeps a column reorder when the tab changes and changes back', () => {
    const f = mount();
    const reordered: string[][] = [];
    f.componentInstance.reorder.subscribe((order: string[]) => reordered.push(order));

    // A drag inside the ACTIVE tab emits the reconciled picker list upward.
    f.componentInstance.reorder.emit(['status', 'ticker', 'plan']);
    f.detectChanges();

    // Switch away and back; the table must ask for the same order it was given.
    clickTab(f, 'PENDING');
    clickTab(f, 'ACTIVE');
    expect(reordered.at(-1)).toEqual(['status', 'ticker', 'plan']);
  });

  it('asks for the right column set per tab from one shared picker list', () => {
    const seen: string[] = [];
    const f = mount({ visibleFor: (tab: string) => { seen.push(tab); return ['ticker']; } });
    clickTab(f, 'CLOSED');
    clickTab(f, 'CANCELLED');
    expect(seen).toContain('ACTIVE');
    expect(seen).toContain('CLOSED');
    expect(seen).toContain('CANCELLED');
  });

  it('keeps the Plan column floor the two-line runner cell was measured against (v177)', () => {
    // Line 2 adds height, not width: the column keeps its 12rem floor and
    // stays inline from xs on every tab, PARTIAL and CLOSED included.
    const plan = tradeColumns().find((c) => c.key === 'plan')!;
    expect(plan.width).toBe('12rem');
    expect(plan.inlineFrom).toBe('xs');
  });

  it('passes its phone-tap choice to the table, the generic drawer by default (v179 §6a.4)', () => {
    const f = mount();
    expect((f.componentInstance as unknown as { phoneTap: () => string }).phoneTap()).toBe('drawer');
    f.componentRef.setInput('phoneTap', 'emit');
    f.detectChanges();
    expect((f.componentInstance as unknown as { phoneTap: () => string }).phoneTap()).toBe('emit');
    const source = readFileSync(join(process.cwd(), 'src/app/workspaces/dashboard/positions-table.ts'), 'utf8');
    expect(source).toMatch(/<sb-data-table[^>]*\[phoneTap\]="phoneTap\(\)"/);
  });
  it('sends the range window, not the Today flag, to the closed and cancelled tabs (v181 §6)', () => {
    const window = { from: '2026-09-03T04:00:00.000Z', to: '2026-10-19T04:00:00.000Z' };
    const f = mount({ today: null, closedWindow: window });
    // ACTIVE is all-time regardless of the page scope.
    expect(setQuery.mock.calls.at(-1)![0]).not.toHaveProperty('closedFrom');

    clickTab(f, 'CLOSED');
    const closed = setQuery.mock.calls.at(-1)![0];
    expect(closed).toMatchObject({ status: 'CLOSED', closedFrom: window.from, closedTo: window.to });
    expect(closed.today).toBeUndefined();

    clickTab(f, 'CANCELLED');
    expect(setQuery.mock.calls.at(-1)![0]).toMatchObject({ closedFrom: window.from, closedTo: window.to });
  });

  it('lets the window win over a stale Today flag', () => {
    const window = { from: '2026-09-03T04:00:00.000Z', to: '2026-10-19T04:00:00.000Z' };
    const f = mount({ today: true, closedWindow: window });
    clickTab(f, 'CLOSED');
    expect(setQuery.mock.calls.at(-1)![0].today).toBeUndefined();
  });

  it.each(['CLOSED', 'CANCELLED'])('resets paged %s results when the effective close filter changes', (tab) => {
    const f = mount({ today: null });
    clickTab(f, tab);
    const pager = f.componentInstance as unknown as { goToPage(page: number): void };
    const firstWindow = { from: '2026-10-15T04:00:00.000Z', to: '2026-10-20T04:00:00.000Z' };
    const nextWindow = { from: '2026-10-17T04:00:00.000Z', to: '2026-10-20T04:00:00.000Z' };
    for (const window of [firstWindow, nextWindow, null]) {
      pager.goToPage(3);
      f.detectChanges();
      expect(setQuery.mock.calls.at(-1)![0].page).toBe(3);
      setQuery.mockClear();
      f.componentRef.setInput('closedWindow', window);
      f.detectChanges();
      expect(setQuery.mock.calls.at(-1)![0]).toMatchObject({ status: tab, page: 1 });
      expect(setQuery.mock.calls.every(([query]) => query.page === 1)).toBe(true);
    }
    pager.goToPage(3);
    f.detectChanges();
    f.componentRef.setInput('today', true);
    f.detectChanges();
    expect(setQuery.mock.calls.at(-1)![0]).toMatchObject({ today: true, page: 1 });
  });

  it('preserves the page when a new window has the same effective bounds', () => {
    const window = { from: '2026-10-15T04:00:00.000Z', to: '2026-10-20T04:00:00.000Z' };
    const f = mount({ closedWindow: window });
    clickTab(f, 'CLOSED');
    (f.componentInstance as unknown as { goToPage(page: number): void }).goToPage(3);
    f.detectChanges();
    f.componentRef.setInput('closedWindow', { ...window });
    f.detectChanges();
    expect(setQuery.mock.calls.at(-1)![0].page).toBe(3);
  });

  it('keeps an open tab on its page when the closed filter changes', () => {
    const f = mount();
    (f.componentInstance as unknown as { goToPage(page: number): void }).goToPage(3);
    f.detectChanges();
    setQuery.mockClear();
    f.componentRef.setInput('closedWindow', { from: '2026-10-15T04:00:00.000Z', to: '2026-10-20T04:00:00.000Z' });
    f.componentRef.setInput('today', true);
    f.detectChanges();
    expect(setQuery).not.toHaveBeenCalled();
  });

  /* v256 §1: the table body slides from the side of travel; the strip stays put. */
  const pane = (f: ReturnType<typeof mount>) =>
    (f.nativeElement as HTMLElement).querySelector(':scope > .positions-pane') as HTMLElement;

  it('wraps only the table body in the clipping slide host', () => {
    const f = mount();
    TestBed.tick();
    const host = f.nativeElement as HTMLElement;
    expect([...host.children].map((c) => c.tagName.toLowerCase())).toEqual(['sb-tab-bar', 'div']);
    expect(pane(f).classList).toContain('sb-tab-slide');
    expect([...pane(f).children].map((c) => c.tagName.toLowerCase())).toEqual(['sb-async']);
    expect(pane(f).hasAttribute('data-travel')).toBe(false);
  });

  it('slides the same body in from the right for Closed and from the left for Pending', () => {
    const f = mount();
    TestBed.tick();
    const body = pane(f).querySelector(':scope > sb-async')!;
    clickTab(f, 'CLOSED');
    TestBed.tick();
    expect(pane(f).getAttribute('data-travel')).toBe('right');
    expect(pane(f).querySelector(':scope > sb-async')).toBe(body); // survives the switch
    expect(body.classList).toContain('slide-right');
    clickTab(f, 'PENDING');
    TestBed.tick();
    expect(pane(f).getAttribute('data-travel')).toBe('left');
    expect([...body.classList].filter((c) => c.startsWith('slide-'))).toEqual(['slide-left']);
  });

  it('slides nothing when the open tab is clicked again', () => {
    const f = mount();
    TestBed.tick();
    clickTab(f, 'ACTIVE');
    TestBed.tick();
    expect(pane(f).hasAttribute('data-travel')).toBe(false);
  });

  it('slides a block box: sb-async is display block', () => {
    expect(componentCss('app/ui/async.ts')).toMatch(/:host\s*\{[^}]*display:\s*block/);
  });
});

/* -- live refresh: the rows follow the tab counts --------------------------- */

const trades = signal(0);

/** The real stream, with the `trades` counter under the test's control. */
class TradesOnlyStream extends EventStream {
  override changes(name: EventName, options?: { minIntervalMs: number }): Signal<number> {
    return name === 'trades' && !options ? trades : super.changes(name, options);
  }
}

describe('positions table on a trades event', () => {

  beforeEach(() => {
    vi.useFakeTimers();
    trades.set(0);
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: EventStream, useClass: TradesOnlyStream },
      ],
    });
  });

  afterEach(() => vi.useRealTimers());

  function mount() {
    const f = TestBed.createComponent(PositionsTable);
    const store = f.debugElement.injector.get(TradesStore) as unknown as {
      setQuery: unknown; load: unknown; query: () => { status?: string };
    };
    const load = vi.fn();
    store.setQuery = vi.fn();
    store.load = load;
    f.componentRef.setInput('counts', { ACTIVE: 7, PENDING: 0, PARTIAL: 3, CLOSED: 18, CANCELLED: 0 });
    f.componentRef.setInput('columns', []);
    f.componentRef.setInput('visibleFor', () => []);
    f.componentRef.setInput('rowKey', (row: { id: string }) => row.id);
    f.detectChanges();
    return { f, load };
  }

  it('does not refetch on mount beyond its own query', () => {
    const { f, load } = mount();
    f.detectChanges();
    vi.advanceTimersByTime(TRADE_EVENT_DEBOUNCE_MS);
    expect(load).not.toHaveBeenCalled();
  });

  it('reissues the selected tab query when trades change, so a trade moving ACTIVE -> PARTIAL leaves the Open rows without a reload', () => {
    const { f, load } = mount();
    trades.update((n) => n + 1);
    f.detectChanges();
    vi.advanceTimersByTime(TRADE_EVENT_DEBOUNCE_MS);
    expect(load).toHaveBeenCalledTimes(1);
  });
});

/* -- v195 Phase 4 and §1.4 -------------------------------------------------- */

describe('positions table after the Dashboard moved onto sb-page', () => {
  const src = readFileSync(join(process.cwd(), 'src/app/workspaces/dashboard/positions-table.ts'), 'utf8');
  const srcCss = componentCss('app/workspaces/dashboard/positions-table.ts');

  it('no longer projects table actions: Close all is the page header\'s', () => {
    expect(srcCss).not.toBe('');
    expect(src).not.toContain('table-actions');
    expect(srcCss).not.toContain('table-actions');
  });

  it('sets its order figures on the 14px body step, in both densities', () => {
    expect(srcCss).toMatch(/:host\s*\{[^}]*--text-table:\s*var\(--text-body\);/);
  });
});

/* Spec v256 §1 "List insert" / "List remove": a live table opts in. */
describe('positions table row motion (v256 §1)', () => {
  it('opts its table into row motion', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/workspaces/dashboard/positions-table.ts'), 'utf8');
    const tables = src.match(/<sb-data-table\b[\s\S]*?\/>/g) ?? [];
    expect(tables).toHaveLength(1);
    expect(tables[0]).toContain('[rowMotion]="true"');
  });
});
