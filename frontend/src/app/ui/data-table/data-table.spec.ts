import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import {
  type AnimationCallbackEvent,
  Component,
  TemplateRef,
  computed,
  provideZonelessChangeDetection,
  signal,
  viewChild,
} from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { Router, provideRouter } from '@angular/router';

import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { ROW_ENTER_MS } from './row-motion';
import { compactKeys, drawerKeys, openRowDrawer } from './testing/reachability';
import { componentCss, ruleBody } from '../testing/component-css';
import { allSources, stripComments } from '../testing/all-sources';
import { styleRules } from '../testing/style-rules';
import type { Browser, Page } from 'playwright';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';

import { AttentionCue } from '../attention/attention';
import { ATTENTION_STORAGE } from '../attention/attention.service';
import { Viewport, ViewportService } from '../breakpoints';
import { EXIT_FALLBACK_MS } from '../motion/exit';
import { provideMotion } from '../motion/motion.service';
import { isInline } from '../priority';
import { RowLink } from '../row-link';
import { SelectionModel } from '../selection';
import { viewportStub } from '../testing/viewport-stub';
import { DataTable, SPINNER_DELAY_MS, overflowsX } from './data-table';
import {
  ColumnDef,
  DetailLink,
  PhoneTap,
  EmptyState,
  PageSpec,
  RowContext,
  SortSpec,
} from './data-table.types';

/* NG37 — the load-bearing table.
 *
 * These tests are organised around the five properties spec v14 Decision 1
 * says the contract exists to enforce, because those are the things that cost
 * four workspace rewrites if they regress. Cosmetics are deliberately not
 * asserted.
 */

interface Row {
  id: string;
  ticker: string;
  pnl: number | null;
  held: string;
}

/** icon.ts drawings (V241-1, V241-2). */
const EXPAND_D = 'M9 6l6 6-6 6';
const DOWN_D = 'M6 9l6 6 6-6';

const ROWS: Row[] = [
  { id: 'a', ticker: 'AAPL', pnl: 4.2, held: '3d' },
  { id: 'b', ticker: 'MSFT', pnl: -1.5, held: '11d' },
  { id: 'c', ticker: 'NVDA', pnl: null, held: '1d' },
];

@Component({
  imports: [DataTable],
  template: `
    <ng-template #expansion let-row>
      <div class="expansion-body">{{ row.ticker }} detail</div>
    </ng-template>
    <ng-template #actionCell>
      <button type="button" class="action">Close</button>
    </ng-template>

    <sb-data-table
      [rows]="rows()"
      [columns]="columns()"
      [visible]="visible()"
      [rowKey]="rowKey"
      [rowClass]="rowClass()"
      [sort]="sort()"
      [pagination]="pagination()"
      [fillPage]="fillPage()"
      [loading]="loading()"
      [expansion]="withExpansion() ? expansionTemplate() : null"
      [emptyState]="emptyState()"
      [pinned]="pinned()"
      [cardsAt]="cardsAt()"
      [viewportAt]="viewportAt()"
      (sortChange)="lastSort = $event"
      (pageChange)="pages.push($event)"
      (rowActivate)="activated.push($event)"
      (reorder)="reordered.push($event)"
    />
  `,
})
class Host {
  readonly rows = signal<Row[]>(ROWS);
  readonly visible = signal<string[]>(['ticker', 'pnl']);
  readonly sort = signal<SortSpec | null>(null);
  readonly pagination = signal<PageSpec | null>(null);
  readonly fillPage = signal(true);
  readonly loading = signal(false);
  readonly emptyState = signal<EmptyState | null>(null);
  readonly withExpansion = signal(false);
  readonly pinned = signal<string[]>([]);
  readonly cardsAt = signal<boolean | null>(null);
  readonly viewportAt = signal<Viewport | null>(null);

  readonly expansionTemplate =
    viewChild.required<TemplateRef<RowContext<Row>>>('expansion');
  private readonly actionCell =
    viewChild.required<TemplateRef<RowContext<Row>>>('actionCell');

  readonly rowKey = (row: Row) => row.id;
  readonly rowClass = signal<(row: Row) => string | null>(() => null);

  /* An override rather than a writable `columns`: the default set reads
   * `actionCell()`, a viewChild that does not exist until the view does. */
  readonly columnsOverride = signal<ColumnDef<Row>[] | null>(null);

  readonly columns = computed<ColumnDef<Row>[]>(() => this.columnsOverride() ?? [
    { key: 'ticker', header: 'Ticker', value: (row) => row.ticker, sortable: true },
    { key: 'pnl', header: 'P&L %', value: (row) => row.pnl, numeric: true, sortable: true },
    { key: 'held', header: 'Held', value: () => '3d' },
    { key: 'actions', header: '', cell: this.actionCell() },
  ]);

  lastSort: SortSpec | null = null;
  readonly pages: number[] = [];
  readonly activated: Row[] = [];
  readonly reordered: string[][] = [];
}

describe('DataTable', () => {
  let fixture: ComponentFixture<Host>;
  let host: Host;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection()],
    });
    fixture = TestBed.createComponent(Host);
    host = fixture.componentInstance;
    fixture.detectChanges();
  });

  const el = (): HTMLElement => fixture.nativeElement;
  const headers = () => [...el().querySelectorAll('thead th')].map((h) => h.textContent!.trim());
  const bodyRows = () => [...el().querySelectorAll('tbody tr.row')];
  const cells = (row: Element) => [...row.querySelectorAll('td')].map((c) => c.textContent!.trim());

  /* -- property 2: `visible` decides membership AND order ----------------- */

  it('renders only the visible columns', () => {
    expect(headers()).toEqual(['Ticker', 'P&L %']);
  });

  it('honours the order of `visible`', () => {
    // SR14 reverses the original contract, which said order could not be
    // expressed at all so that drag-to-reorder could never return through a
    // call site. Spec v18 Decision 4 brings it back deliberately -- see
    // "Reversal recorded" there, and ui/table-prefs.ts for the tolerance that
    // keeps a stale saved order from breaking a table.
    host.visible.set(['pnl', 'ticker']);
    fixture.detectChanges();

    expect(headers()).toEqual(['P&L %', 'Ticker']);
  });

  it('skips a visible key that is not a column', () => {
    // `visible` can arrive from a saved preference naming a column that has
    // since been removed.
    host.visible.set(['pnl', 'gone', 'ticker']);
    fixture.detectChanges();

    expect(headers()).toEqual(['P&L %', 'Ticker']);
  });

  it('ignores a visible key that no column declares', () => {
    host.visible.set(['ticker', 'nonsense']);
    fixture.detectChanges();

    expect(headers()).toEqual(['Ticker']);
  });

  /* -- property 1: server-side everything -------------------------------- */

  it('renders every row it is given, even when a page is smaller', () => {
    // The table must not slice. If it did, a workspace could paginate twice
    // and silently drop rows the server already sliced for it.
    host.pagination.set({ total: 90, page: 1, perPage: 2 });
    fixture.detectChanges();

    expect(bodyRows()).toHaveLength(3);
  });

  it('emits a sort instead of reordering the rows', () => {
    const before = bodyRows().map((row) => cells(row)[0]);
    (el().querySelector('thead th .sort') as HTMLButtonElement).click();
    fixture.detectChanges();

    expect(host.lastSort).toEqual({ key: 'ticker', direction: 'asc' });
    expect(bodyRows().map((row) => cells(row)[0])).toEqual(before);
  });

  it('starts a newly clicked column ascending and toggles on repeat', () => {
    const tickerHeader = () => el().querySelector('thead th .sort') as HTMLButtonElement;

    tickerHeader().click();
    expect(host.lastSort).toEqual({ key: 'ticker', direction: 'asc' });

    host.sort.set({ key: 'ticker', direction: 'asc' });
    fixture.detectChanges();
    tickerHeader().click();
    expect(host.lastSort).toEqual({ key: 'ticker', direction: 'desc' });

    host.sort.set({ key: 'ticker', direction: 'desc' });
    fixture.detectChanges();
    tickerHeader().click();
    expect(host.lastSort).toEqual({ key: 'ticker', direction: 'asc' });
  });

  it('switching columns starts ascending rather than inheriting a direction', () => {
    host.sort.set({ key: 'ticker', direction: 'desc' });
    fixture.detectChanges();

    const pnlHeader = el().querySelectorAll('thead th .sort')[1] as HTMLButtonElement;
    pnlHeader.click();

    expect(host.lastSort).toEqual({ key: 'pnl', direction: 'asc' });
  });

  it('marks the sorted column for assistive technology', () => {
    host.sort.set({ key: 'pnl', direction: 'desc' });
    fixture.detectChanges();

    const sorted = [...el().querySelectorAll('thead th')].map((h) => h.getAttribute('aria-sort'));
    expect(sorted).toEqual([null, 'descending']);
  });

  it('offers no sort control on a column that is not sortable', () => {
    host.visible.set(['held']);
    fixture.detectChanges();

    expect(el().querySelector('thead th .sort')).toBeNull();
  });

  /* -- property 4: pagination is supplied as a unit, or not at all -------- */

  it('shows no pager when the data is not paginated', () => {
    // Risk, Watchlist and Analytics/Strategies all return plain lists. Under
    // the original contract each would have passed total = rows.length, which
    // is the bug the `total` rule exists to prevent.
    expect(host.pagination()).toBeNull();
    expect(el().querySelector('.bar')).toBeNull();
  });

  it('keeps the row count visible when everything fits on one page', () => {
    host.pagination.set({ total: 3, page: 1, perPage: 25 });
    fixture.detectChanges();

    expect(el().querySelector('.bar .range')!.textContent).toContain('3 rows');
    expect(el().querySelectorAll('.bar button')).toHaveLength(0);
  });

  it('can omit filler rows for compact, short tables', () => {
    host.pagination.set({ total: 3, page: 1, perPage: 10 });
    host.fillPage.set(false);
    fixture.detectChanges();

    expect(el().querySelectorAll('tbody tr.filler')).toHaveLength(0);
  });

  it('derives the pager from `total`, not from the rows it was handed', () => {
    host.pagination.set({ total: 90, page: 2, perPage: 25 });
    fixture.detectChanges();

    expect(el().querySelector('.bar .range')!.textContent).toContain('26–50 of 90');
    expect(el().querySelector('.bar .of')!.textContent).toContain('/ 4');
  });

  it('emits the requested page and disables the ends', () => {
    host.pagination.set({ total: 90, page: 1, perPage: 25 });
    fixture.detectChanges();

    const [, previous, next] = [...el().querySelectorAll('.bar button')] as HTMLButtonElement[];
    expect(previous.disabled).toBe(true);

    next.click();
    expect(host.pages).toEqual([2]);

    host.pagination.set({ total: 90, page: 4, perPage: 25 });
    fixture.detectChanges();
    const last = [...el().querySelectorAll('.bar button')][3] as HTMLButtonElement;
    expect(last.disabled).toBe(true);
  });

  it('survives a perPage of zero without dividing by it', () => {
    host.pagination.set({ total: 90, page: 1, perPage: 0 });
    fixture.detectChanges();

    expect(el().querySelector('.bar .range')!.textContent).toContain('90 rows');
  });

  /* -- property 3: expansion is the caller's template --------------------- */

  it('shows no expander column when no expansion template is given', () => {
    expect(el().querySelector('.expander')).toBeNull();
    expect(headers()).toHaveLength(2);
  });

  it('renders the caller template on expand and removes it on collapse', () => {
    host.withExpansion.set(true);
    fixture.detectChanges();

    const expander = () => el().querySelector('.expander') as HTMLButtonElement;
    expander().click();
    fixture.detectChanges();
    expect(el().querySelector('.expansion-body')!.textContent).toContain('AAPL detail');

    expander().click();
    fixture.detectChanges();
    expect(el().querySelector('.expansion-body')).toBeNull();
  });

  it('spans the expansion across every rendered column', () => {
    host.withExpansion.set(true);
    fixture.detectChanges();
    (el().querySelector('.expander') as HTMLButtonElement).click();
    fixture.detectChanges();

    // Two visible columns plus the expander cell.
    expect(el().querySelector('tr.expansion td')!.getAttribute('colspan')).toBe('3');
  });

  it('keeps expansion attached to the row, not to its position', () => {
    // A refetch reorders rows constantly under real-time push. Keying by
    // index would leave a different trade expanded after every event.
    host.withExpansion.set(true);
    fixture.detectChanges();
    (el().querySelectorAll('.expander')[2] as HTMLButtonElement).click();
    fixture.detectChanges();

    host.rows.set([ROWS[2], ROWS[0], ROWS[1]]);
    fixture.detectChanges();

    const expandedRow = el().querySelector('tr.expansion')!.previousElementSibling!;
    expect(cells(expandedRow)).toContain('NVDA');
  });

  /* -- row activation ----------------------------------------------------- */

  it('activates a row that is clicked', () => {
    bodyRows()[1].dispatchEvent(new MouseEvent('click', { bubbles: true }));
    expect(host.activated).toEqual([ROWS[1]]);
  });

  it('does not activate the row when an action button is clicked', () => {
    // Otherwise no workspace could put "close trade" in a cell without it
    // also navigating to the trade.
    host.visible.set(['ticker', 'actions']);
    fixture.detectChanges();

    (bodyRows()[0].querySelector('button.action') as HTMLButtonElement).dispatchEvent(
      new MouseEvent('click', { bubbles: true }),
    );

    expect(host.activated).toEqual([]);
  });

  it('does not activate the row when the expander is clicked', () => {
    host.withExpansion.set(true);
    fixture.detectChanges();

    (el().querySelector('.expander') as HTMLButtonElement).dispatchEvent(
      new MouseEvent('click', { bubbles: true }),
    );

    expect(host.activated).toEqual([]);
  });

  /* -- cells and the empty state ------------------------------------------ */

  it('renders a null value as an em dash rather than a blank or a zero', () => {
    // On P&L those differ by everything: blank reads as a rendering fault and
    // zero reads as a flat trade.
    expect(cells(bodyRows()[2])[1]).toBe('—');
  });

  it('prefers a cell template over the value function', () => {
    host.visible.set(['actions']);
    fixture.detectChanges();

    expect(bodyRows()[0].querySelector('button.action')).not.toBeNull();
  });

  it('shows the empty state only once there is nothing and nothing is loading', () => {
    host.emptyState.set({ title: 'No trades match this filter', reason: 'Trades appear here once one matches.', hint: 'Clear the filters' });
    host.rows.set([]);
    host.loading.set(true);
    fixture.detectChanges();
    // "No trades match" under a spinner is a claim the table cannot yet make.
    expect(el().querySelector('.empty')).toBeNull();

    host.loading.set(false);
    fixture.detectChanges();
    expect(el().querySelector('.empty-title')!.textContent).toContain('No trades match');
    expect(el().querySelector('.empty-hint')!.textContent).toContain('Clear the filters');
    expect(el().querySelector('.empty-reason')!.textContent).toContain('Trades appear here once one matches.');
  });

  it('v277 §2.5: every workspace that gives a table an empty state says when rows will appear', () => {
    const callers = allSources().filter(({ name, source }) =>
      name.startsWith('app/workspaces/') && name.endsWith('.ts') && /\[emptyState\]=/.test(stripComments(source)));
    expect(callers.map(({ name }) => name).sort()).toEqual([
      'app/workspaces/analytics/tabs/benchmark.ts',
      'app/workspaces/analytics/tabs/edge.ts',
      'app/workspaces/cancels/cancels-table.ts',
      'app/workspaces/dashboard/positions-table.ts',
      'app/workspaces/research/research.ts',
      'app/workspaces/risk/risk.ts',
      'app/workspaces/system/events-tab.ts',
      'app/workspaces/system/users-tab.ts',
      'app/workspaces/watchlist/ticker-detail.ts',
      'app/workspaces/watchlist/watchlist.ts',
    ]);
    for (const { name, source } of callers) {
      expect(stripComments(source), name).toMatch(/\breason:\s*'[^']{12,}'/);
    }
  });

  it('v277 §2.5: renders the reason the caller gives, with no fallback', () => {
    expect(readFileSync(join(process.cwd(), 'src/app/ui/data-table/data-table.ts'), 'utf8'))
      .toContain('<sb-empty-state [title]="state.title" [hint]="state.hint" [reason]="state.reason" />');
  });

  it('shows no empty state when the caller did not supply one', () => {
    host.rows.set([]);
    fixture.detectChanges();

    expect(el().querySelector('.empty')).toBeNull();
  });

  it('marks itself busy while loading', () => {
    host.loading.set(true);
    fixture.detectChanges();

    expect(el().querySelector('.wrap')!.getAttribute('aria-busy')).toBe('true');
  });

  /* Report: a refetch reads as "frozen" rather than "updating" -- the dim
   * alone (`.wrap[aria-busy]`) is the only feedback, and most local/event-
   * driven fetches clear before a human would even register it. The spinner
   * is the fix, gated on a short delay so IT doesn't become a second flicker
   * on the fetches that were already fast enough. */
  describe('the delayed loading spinner', () => {
    beforeEach(() => vi.useFakeTimers());
    afterEach(() => vi.useRealTimers());

    it('does not show immediately when loading starts', () => {
      host.loading.set(true);
      fixture.detectChanges();

      expect(el().querySelector('.loading-spinner')).toBeNull();
    });

    it('shows once loading has stayed true past the delay', () => {
      host.loading.set(true);
      fixture.detectChanges();

      vi.advanceTimersByTime(SPINNER_DELAY_MS);
      fixture.detectChanges();

      expect(el().querySelector('.loading-spinner')).not.toBeNull();
    });

    it('never shows when loading clears before the delay elapses', () => {
      host.loading.set(true);
      fixture.detectChanges();

      vi.advanceTimersByTime(SPINNER_DELAY_MS - 1);
      host.loading.set(false);
      fixture.detectChanges();

      vi.advanceTimersByTime(SPINNER_DELAY_MS);
      fixture.detectChanges();

      expect(el().querySelector('.loading-spinner')).toBeNull();
    });

    it('hides again once loading clears after having shown', () => {
      host.loading.set(true);
      fixture.detectChanges();
      vi.advanceTimersByTime(SPINNER_DELAY_MS);
      fixture.detectChanges();
      expect(el().querySelector('.loading-spinner')).not.toBeNull();

      host.loading.set(false);
      fixture.detectChanges();

      expect(el().querySelector('.loading-spinner')).toBeNull();
    });
  });
});

// --- SR14: drag-to-reorder, and its keyboard equivalent -------------------
// Spec v18 Decision 4, "Reversal recorded". Order is meaningful again, so the
// component must honour `visible`'s order and let it be changed by both mouse
// and keyboard.

describe('DataTable reordering', () => {
  let fixture: ComponentFixture<Host>;
  let host: Host;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(Host);
    host = fixture.componentInstance;
    host.visible.set(['ticker', 'pnl', 'held']);
    fixture.detectChanges();
  });

  const ths = () => [...fixture.nativeElement.querySelectorAll('thead th')] as HTMLElement[];
  const headerText = () => ths().map((th) => th.textContent!.trim());

  function drag(fromIndex: number, toIndex: number): void {
    const data = new Map<string, string>();
    const dataTransfer = {
      setData: (k: string, v: string) => void data.set(k, v),
      getData: (k: string) => data.get(k) ?? '',
      effectAllowed: '',
      dropEffect: '',
    };
    const list = ths();
    for (const [type, index] of [['dragstart', fromIndex], ['dragover', toIndex], ['drop', toIndex]] as const) {
      list[index].dispatchEvent(
        Object.assign(new Event(type, { bubbles: true, cancelable: true }), { dataTransfer }));
    }
    fixture.detectChanges();
  }

  function arrow(index: number, key: 'ArrowLeft' | 'ArrowRight'): void {
    ths()[index].dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true }));
    fixture.detectChanges();
  }

  it('renders in `visible` order, not in `columns` order', () => {
    host.visible.set(['held', 'ticker']);
    fixture.detectChanges();
    expect(headerText()).toEqual(['Held', 'Ticker']);
  });

  // Merged (v268) from "reorders on drop and emits the new order" and "moves rather than swaps
  // across a gap" (a swap is only equivalent for adjacent columns; dropped across two, a column
  // should land where it was dropped).
  it.each([
    { case: 'reorders on drop and emits the new order (Held onto Ticker)', from: 2, to: 0, expected: ['held', 'ticker', 'pnl'] },
    { case: 'moves rather than swaps across a gap (Ticker onto Held)', from: 0, to: 2, expected: ['pnl', 'held', 'ticker'] },
  ])('drag: $case', ({ from, to, expected }) => {
    drag(from, to);
    expect(host.reordered.at(-1)).toEqual(expected);
  });

  // Merged (v268) from "will not drag a pinned column" and "will not drop onto a pinned column".
  it.each([
    { case: 'will not drag a pinned column', from: 0, to: 2 },
    { case: 'will not drop onto a pinned column', from: 2, to: 0 },
  ])('pinned: $case', ({ from, to }) => {
    host.pinned.set(['ticker']);
    fixture.detectChanges();
    drag(from, to);
    expect(host.reordered).toEqual([]);
  });

  it('marks only the unpinned headers draggable', () => {
    host.pinned.set(['ticker']);
    fixture.detectChanges();
    expect(ths()[0].getAttribute('draggable')).toBeNull();
    expect(ths()[1].getAttribute('draggable')).toBe('true');
  });

  it('moves a column with the arrow keys', () => {
    arrow(0, 'ArrowRight');
    expect(host.reordered.at(-1)).toEqual(['pnl', 'ticker', 'held']);
  });

  it('does not walk a column off either end', () => {
    arrow(0, 'ArrowLeft');
    expect(host.reordered).toEqual([]);
  });

  it('skips over a pinned neighbour rather than swapping with it', () => {
    host.pinned.set(['pnl']);
    fixture.detectChanges();
    arrow(0, 'ArrowRight');
    expect(host.reordered.at(-1)).toEqual(['pnl', 'held', 'ticker']);
  });

  it('gives a keyboard user something to focus and a hint about it', () => {
    expect(ths()[0].getAttribute('tabindex')).toBe('0');
    expect(ths()[0].getAttribute('aria-label')).toContain('arrow keys to reorder');
  });
});

// --- v80 D4: phone mode below 640px ------------------------------------------
describe('DataTable phone mode', () => {
  let fixture: ComponentFixture<Host>;
  let host: Host;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(Host);
    host = fixture.componentInstance;
    host.visible.set(['ticker', 'pnl', 'held']);
    host.pinned.set(['actions']);
    fixture.detectChanges();
  });

  const el = () => fixture.nativeElement as HTMLElement;
  const wrap = () => el().querySelector('.wrap')!;

  function asPhone() {
    host.cardsAt.set(true);
    fixture.detectChanges();
  }

  it('is off by default', () => expect(wrap().classList).not.toContain('phone'));
  /* v80 D4 said "no cards"; v179 §6b.9 reverses that for a table that
   * declares a compact row, on purpose. A table that declares none -- this
   * Host's columns -- keeps v80's pinned-column table exactly, and this test
   * is that path's record. */
  it('keeps the table below the breakpoint for a table that declares no compact row', () => {
    asPhone(); expect(wrap().classList).toContain('phone'); expect(el().querySelector('table')).not.toBeNull();
    expect(el().querySelector('.compact-list, .cards, .card')).toBeNull(); expect(el().querySelectorAll('tbody tr.row')).toHaveLength(ROWS.length);
  });
  it('pins the ticker column, header and cells alike', () => {
    asPhone(); expect([...el().querySelectorAll('thead th.pin')].map((th) => th.textContent!.trim())).toEqual(['Ticker']);
    expect([...el().querySelectorAll('tbody tr.row')].map((tr) => tr.querySelectorAll('td.pin').length)).toEqual([1, 1, 1]);
  });
  it('pins the identity column even when another column sits before it', () => {
    host.visible.set(['held', 'ticker', 'pnl']); asPhone(); expect(el().querySelector('tbody tr.row td.pin')!.textContent).toContain('AAPL');
  });
  it('falls back to the first rendered column without identity', () => {
    host.visible.set(['held', 'pnl']); asPhone(); expect(el().querySelector('thead th.pin')!.textContent!.trim()).toBe('Held');
  });
  it('offers every sortable visible column, both ways', () => {
    asPhone(); expect([...el().querySelectorAll('.phone-sort option')].map((o) => o.textContent!.trim())).toEqual(['Unsorted', 'Ticker ↑', 'Ticker ↓', 'P&L % ↑', 'P&L % ↓']);
  });
  it('emits the chosen sort through sortChange', () => {
    asPhone(); const select = el().querySelector('.phone-sort select') as HTMLSelectElement; select.value = 'ticker:desc'; select.dispatchEvent(new Event('change'));
    expect(host.lastSort).toEqual({ key: 'ticker', direction: 'desc' });
  });
  it('still activates a row and keeps pagination', () => {
    host.pagination.set({ page: 1, perPage: 2, total: 9 }); asPhone(); (el().querySelectorAll('tbody tr.row')[1] as HTMLElement).click();
    expect(host.activated.map((r) => r.ticker)).toEqual(['MSFT']); expect(el().querySelector('sb-pagination')).not.toBeNull();
  });
  it('sets headers in the shared label style', () => expect(el().querySelector('thead th')!.classList).toContain('sb-label'));
});

describe('DataTable rowClass', () => {
  let fixture: ComponentFixture<Host>;
  let host: Host;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(Host);
    host = fixture.componentInstance;
    fixture.detectChanges();
  });

  const el = () => fixture.nativeElement as HTMLElement;
  const bodyRows = () => [...el().querySelectorAll('tbody tr.row')];

  it('adds nothing extra when unset — the three other call sites are unaffected', () => {
    expect(bodyRows().every((r) => r.className.trim() === 'row')).toBe(true);
  });

  it('applies the class only to rows the callback names', () => {
    host.rowClass.set((row) => (row.ticker === 'MSFT' ? 'blink' : null));
    fixture.detectChanges();

    const classes = bodyRows().map((r) => r.className);
    expect(classes).toEqual(['row', 'row blink', 'row']);
  });

  it('applies in phone mode too -- they are the same rows', () => {
    host.cardsAt.set(true);
    host.rowClass.set((row) => (row.ticker === 'MSFT' ? 'blink' : null));
    fixture.detectChanges();

    expect(bodyRows().map((r) => r.className)).toEqual(['row', 'row blink', 'row']);
  });
});

describe('ColumnDef inlineFrom', () => {
  it('is optional and defaults to always inline', () => {
    // Adding the field must change nothing for a column that omits it, or
    // this becomes a breaking change to four call sites at once.
    const column: ColumnDef<{ ticker: string }> = { key: 'ticker', header: 'Ticker' };
    expect(isInline(column.inlineFrom, 'xs')).toBe(true);
  });

  it('carries a declared floor through to the resolver', () => {
    const column: ColumnDef<{ held: string }> = {
      key: 'held', header: 'Held', inlineFrom: 'md',
    };
    expect(isInline(column.inlineFrom, 'sm')).toBe(false);
    expect(isInline(column.inlineFrom, 'md')).toBe(true);
  });
});

describe('DataTable column demotion', () => {
  let fixture: ComponentFixture<Host>;
  let host: Host;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(Host);
    host = fixture.componentInstance;
    host.visible.set(['ticker', 'pnl', 'held']);
    fixture.detectChanges();
  });

  const el = () => fixture.nativeElement as HTMLElement;
  /* Excludes the disclosure column (B3): it is a control, not a column, and
   * it appears exactly when something has been demoted. */
  const headers = () =>
    [...el().querySelectorAll('thead th:not(.expander-cell)')].map((th) => th.textContent!.trim());

  it('draws every column when none declares a floor', () => {
    host.viewportAt.set('xs');
    fixture.detectChanges();
    expect(headers()).toEqual(['Ticker', 'P&L %', 'Held']);
  });

  it('drops a below-floor column out of the grid', () => {
    host.columnsOverride.set([
      { key: 'ticker', header: 'Ticker' },
      { key: 'pnl', header: 'P&L %' },
      { key: 'held', header: 'Held', inlineFrom: 'md' },
    ]);
    host.viewportAt.set('sm');
    fixture.detectChanges();
    expect(headers()).toEqual(['Ticker', 'P&L %']);
  });

  it('restores it at and above its floor', () => {
    host.columnsOverride.set([
      { key: 'ticker', header: 'Ticker' },
      { key: 'pnl', header: 'P&L %' },
      { key: 'held', header: 'Held', inlineFrom: 'md' },
    ]);
    host.viewportAt.set('md');
    fixture.detectChanges();
    expect(headers()).toEqual(['Ticker', 'P&L %', 'Held']);
  });

  it('never demotes the pinned identity column, whatever it declares', () => {
    // v80 D4: the pinned column is what says which row you are on. A floor
    // that scrolled it away would undo that decision by accident.
    host.columnsOverride.set([
      { key: 'ticker', header: 'Ticker', inlineFrom: 'xl' },
      { key: 'pnl', header: 'P&L %' },
    ]);
    host.viewportAt.set('xs');
    fixture.detectChanges();
    expect(headers()).toContain('Ticker');
  });
});

describe('DataTable row detail', () => {
  let fixture: ComponentFixture<Host>;
  let host: Host;

  const DEMOTING: ColumnDef<Row>[] = [
    { key: 'ticker', header: 'Ticker', value: (r: Row) => r.ticker },
    { key: 'pnl', header: 'P&L %', value: (r: Row) => r.pnl, inlineFrom: 'md' as const },
    { key: 'held', header: 'Held', value: (r: Row) => r.held, inlineFrom: 'md' as const },
  ];

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(Host);
    host = fixture.componentInstance;
    host.columnsOverride.set(DEMOTING);
    host.visible.set(['ticker', 'pnl', 'held']);
    host.viewportAt.set('sm');
    fixture.detectChanges();
  });

  const el = () => fixture.nativeElement as HTMLElement;

  it('offers a detail toggle on every row when columns are demoted', () => {
    expect(el().querySelectorAll('button.detail-toggle')).toHaveLength(ROWS.length);
  });

  it('starts collapsed', () => {
    const toggle = el().querySelector('button.detail-toggle')!;
    expect(toggle.getAttribute('aria-expanded')).toBe('false');
    expect(el().querySelector('.row-detail')).toBeNull();
  });

  it('reveals every demoted column, labelled, on expand', () => {
    (el().querySelector('button.detail-toggle') as HTMLElement).click();
    fixture.detectChanges();

    const labels = [...el().querySelectorAll('.row-detail .detail-label')]
      .map((n) => n.textContent!.trim());
    expect(labels).toEqual(['P&L %', 'Held']);

    const values = [...el().querySelectorAll('.row-detail .detail-value')]
      .map((n) => n.textContent!.trim());
    expect(values).toEqual([String(ROWS[0].pnl), String(ROWS[0].held)]);
  });

  it('names the row it opens, so the toggle is not an anonymous chevron', () => {
    const toggle = el().querySelector('button.detail-toggle')!;
    expect(toggle.getAttribute('aria-label')).toContain(ROWS[0].ticker);
  });

  it('draws the expand chevron collapsed and the down chevron expanded (v240 §4)', () => {
    const toggle = () => el().querySelector('button.detail-toggle') as HTMLElement;
    const drawn = () => toggle().querySelector(':scope > sb-icon svg path')!.getAttribute('d');

    expect(drawn()).toBe(EXPAND_D);
    expect(toggle().getAttribute('aria-label')).toMatch(/^Show more for /);
    expect(toggle().getAttribute('aria-label')).toContain(ROWS[0].ticker);
    expect(toggle().textContent!.trim()).toBe('');

    toggle().click();
    fixture.detectChanges();
    expect(drawn()).toBe(DOWN_D);
    expect(toggle().getAttribute('aria-label')).toMatch(/^Show less for /);
    expect(toggle().querySelector('sb-icon')!.getAttribute('title')).toBe('');
    expect(toggle().querySelector('sb-icon svg')!.getAttribute('aria-hidden')).toBe('true');
  });

  it('draws one chevron per row, every one of them an icon', () => {
    const toggles = [...el().querySelectorAll('button.detail-toggle')];
    expect(toggles).toHaveLength(ROWS.length);
    for (const toggle of toggles) {
      expect(toggle.querySelectorAll('sb-icon')).toHaveLength(1);
      expect(toggle.textContent!.trim()).toBe('');
    }
  });

  it('offers no toggle when nothing is demoted', () => {
    host.viewportAt.set('xl');
    fixture.detectChanges();
    expect(el().querySelector('button.detail-toggle')).toBeNull();
  });

  it('is the same disclosure as the call site expansion, not a second one', () => {
    // The table already had a rowKey-keyed expansion with its own chevron.
    // Two toggles per row would be two things to discover and two states to
    // reason about; the detail renders above the call site's template inside
    // the one expansion row.
    host.withExpansion.set(true);
    fixture.detectChanges();
    expect(el().querySelectorAll('tbody tr.row:first-of-type button.expander')).toHaveLength(1);

    (el().querySelector('button.detail-toggle') as HTMLElement).click();
    fixture.detectChanges();
    expect(el().querySelectorAll('tr.row-detail')).toHaveLength(1);
    expect(el().querySelector('.row-detail .expansion-body')).not.toBeNull();
  });
});

/* -- v195 correction 7 -- one pager, at the bottom only --------------------- */

describe('DataTable one pager, at the bottom (v195 correction 7)', () => {
  let fixture: ComponentFixture<Host>;
  let host: Host;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(Host);
    host = fixture.componentInstance;
    host.pagination.set({ page: 1, perPage: 12, total: 40 });
    fixture.detectChanges();
  });

  const el = () => fixture.nativeElement as HTMLElement;

  // v95 C4 dropped the top pager below md; Phase 2 drops it everywhere. One
  // pager, where the eye already is after scanning the rows.
  it.each(['xs', 'sm', 'md', 'lg', 'xl'] as const)('renders exactly one pager at %s', (viewport) => {
    host.viewportAt.set(viewport);
    fixture.detectChanges();
    expect(el().querySelectorAll('sb-pagination')).toHaveLength(1);
  });

  it('puts the one pager after the table, not above it', () => {
    host.viewportAt.set('lg');
    fixture.detectChanges();
    const pager = el().querySelector('sb-pagination')!;
    // From the pager's own position, the table PRECEDES it.
    expect(pager.compareDocumentPosition(el().querySelector('table')!) &
      Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy();
  });

  it('pages from the one pager', () => {
    host.viewportAt.set('lg');
    fixture.detectChanges();
    const next = el().querySelector<HTMLButtonElement>('sb-pagination button[aria-label="Next page"]');
    expect(next).not.toBeNull();
    next!.click();
    fixture.detectChanges();
    expect(host.pages).toEqual([2]);
  });

  it('keeps no header-pager switch or nav-only copy in the source', () => {
    expect(DATA_TABLE_SOURCE).not.toContain('showHeaderPager');
    expect(DATA_TABLE_SOURCE).not.toContain('pagerTemplate');
    expect(DATA_TABLE_SOURCE).not.toMatch(/\[navOnly\]/);
  });
});

/* -- v179 §3.1 -- compact rows on a phone ------------------------------------ */

interface Trade {
  id: string;
  ticker: string;
  pnl: number | null;
  plan: string;
  held: string;
  strategy: string;
}

const TRADES: Trade[] = [
  { id: 'a', ticker: 'AAPL', pnl: 4.2, plan: '100 → 110 / 95', held: '3d', strategy: 'RSI' },
  { id: 'b', ticker: 'MSFT', pnl: null, plan: '', held: '1d', strategy: 'EMA' },
];

@Component({
  imports: [DataTable, RowLink],
  template: `
    <ng-template #tickerCell let-row>
      <sb-row-link [link]="['/trades', row.id]"><span class="ticker-rich">{{ row.ticker }}</span></sb-row-link>
    </ng-template>
    <ng-template #pnlCell let-row>
      <span class="pnl-rich">{{ row.pnl === null ? '—' : row.pnl + '%' }}</span>
    </ng-template>
    <ng-template #expansion let-row>
      <div class="expansion-body">{{ row.ticker }} detail</div>
    </ng-template>

    <sb-data-table
      [rows]="rows()"
      [columns]="columns()"
      [visible]="visible()"
      [rowKey]="rowKey"
      [sort]="sort()"
      [pagination]="pagination()"
      [expansion]="withExpansion() ? expansionTemplate() : null"
      [cardsAt]="cardsAt()"
      [viewportAt]="viewportAt()"
      [phoneTap]="phoneTap()"
      [detailLink]="detailLink()"
      (sortChange)="lastSort = $event"
      (rowActivate)="activated.push($event)"
    />
  `,
})
class CompactHost {
  readonly rows = signal<Trade[]>(TRADES);
  readonly visible = signal<string[]>(['ticker', 'pnl', 'plan', 'held', 'strategy']);
  readonly sort = signal<SortSpec | null>(null);
  readonly pagination = signal<PageSpec | null>(null);
  readonly withExpansion = signal(true);
  readonly cardsAt = signal<boolean | null>(true);
  readonly viewportAt = signal<Viewport | null>('xs');
  readonly phoneTap = signal<PhoneTap>('drawer');
  readonly detailLink = signal<((row: Trade) => DetailLink | null) | null>(null);

  private readonly tickerCell = viewChild.required<TemplateRef<RowContext<Trade>>>('tickerCell');
  private readonly pnlCell = viewChild.required<TemplateRef<RowContext<Trade>>>('pnlCell');
  readonly expansionTemplate = viewChild.required<TemplateRef<RowContext<Trade>>>('expansion');

  readonly columns = computed<ColumnDef<Trade>[]>(() => [
    { key: 'ticker', header: 'Ticker', value: (row) => row.ticker, cell: this.tickerCell(), sortable: true, compact: { line: 1, order: 1 } },
    { key: 'pnl', header: 'P&L %', cell: this.pnlCell(), numeric: true, sortable: true, compact: { line: 1, order: 2 } },
    { key: 'plan', header: 'Plan', value: (row) => row.plan, compact: { line: 2, order: 1 } },
    // Sortable but below its floor at xs: the table's inline set leaves it
    // out, the compact sort select must not.
    { key: 'held', header: 'Held', value: (row) => row.held, sortable: true, inlineFrom: 'lg', footer: (rows) => `${rows.length} rows` },
    { key: 'strategy', header: 'Strategy', value: (row) => row.strategy, inlineFrom: 'lg' },
  ]);

  readonly rowKey = (row: Trade) => row.id;
  lastSort: SortSpec | null = null;
  readonly activated: Trade[] = [];
}

const DATA_TABLE_SOURCE = readFileSync(join(process.cwd(), 'src/app/ui/data-table/data-table.ts'), 'utf8');

/** v252: the table's compiled CSS, wherever it lives. */
const DATA_TABLE_CSS = componentCss('app/ui/data-table/data-table.ts');

/** Every `<selector>` rule in the table's styles, bodies joined; '' when none. */
const tableRule = (selector: string) => ruleBody(DATA_TABLE_CSS, selector);

describe('DataTable row tints leave the insert tint visible (v256 §1)', () => {
  it.each(['.row:hover', '.lagging', '.has-position'])('%s sets the colour only, never the background shorthand', (selector) => {
    expect(tableRule(selector)).toContain('background-color:');
    expect(tableRule(selector)).not.toMatch(/background:/);
  });
});

interface AlignRow { id: string; ticker: string; pnl: number }

@Component({
  imports: [DataTable],
  template: `<sb-data-table [rows]="rows" [columns]="columns" [visible]="visible" [rowKey]="key" viewportAt="md" [cardsAt]="false" />`,
})
class AlignHost {
  readonly rows: AlignRow[] = [{ id: 'a', ticker: 'AAPL', pnl: 4.2 }];
  readonly columns: ColumnDef<AlignRow>[] = [
    { key: 'ticker', header: 'Ticker', value: (row) => row.ticker },
    { key: 'pnl', header: 'P&L %', value: (row) => row.pnl, numeric: true, sortable: true },
    { key: 'note', header: 'Note', value: () => 'text' },
  ];
  readonly visible = ['ticker', 'pnl', 'note'];
  readonly key = (row: AlignRow) => row.id;
}

describe('DataTable rows and alignment (v277 §2.4)', () => {
  it('keeps every row on one line from a 640px container, and leaves the phone form below it alone', () => {
    expect(DATA_TABLE_CSS).toMatch(/@container table \(min-width: 640px\)\s*\{\s*tbody tr\.row > td\s*\{\s*white-space:\s*nowrap;\s*\}/);
    expect(DATA_TABLE_CSS.match(/tbody tr\.row > td\s*\{[^}]*white-space/g)).toHaveLength(1);
  });

  it('right-aligns figures and left-aligns text, headers included', () => {
    expect(tableRule('th, td')).toContain('text-align: left');
    expect(tableRule('.num')).toContain('text-align: right');
    expect(tableRule('.num.sort, th.num .sort')).toContain('justify-content: flex-end');
    expect(tableRule('.compact-cell.num')).toContain('text-align: right');
  });

  it('marks a numeric column\'s header and its cells alike, and no text column', () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const fixture = TestBed.createComponent(AlignHost);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const numeric = (selector: string) => [...el.querySelectorAll(selector)].map((cell) => cell.classList.contains('num'));
    expect(numeric('thead th')).toEqual([false, true, false]);
    expect(numeric('tbody tr.row td')).toEqual([false, true, false]);
  });
});

describe('DataTable wide tables (v277 §2.4)', () => {
  const observers: ResizeObserverCallback[] = [];

  beforeEach(() => {
    observers.length = 0;
    vi.stubGlobal('ResizeObserver', class {
      constructor(callback: ResizeObserverCallback) { observers.push(callback); }
      observe(): void {}
      disconnect(): void {}
    });
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });
  afterEach(() => vi.unstubAllGlobals());

  /** jsdom lays nothing out: give the scroller its widths, then let the observer report a resize. */
  function mount(scrollWidth: number, clientWidth: number): HTMLElement {
    const fixture = TestBed.createComponent(AlignHost);
    fixture.detectChanges();
    const table = (fixture.nativeElement as HTMLElement).querySelector<HTMLElement>('sb-data-table')!;
    const scroller = table.querySelector<HTMLElement>('.scroller')!;
    Object.defineProperty(scroller, 'scrollWidth', { configurable: true, value: scrollWidth });
    Object.defineProperty(scroller, 'clientWidth', { configurable: true, value: clientWidth });
    for (const callback of observers) callback([], {} as ResizeObserver);
    fixture.detectChanges();
    return table;
  }

  it('overflowsX: wider than the box by more than a rounding pixel', () => {
    expect(overflowsX({ scrollWidth: 1302, clientWidth: 1300 })).toBe(true);
    expect(overflowsX({ scrollWidth: 1301, clientWidth: 1300 })).toBe(false);
    expect(overflowsX({ scrollWidth: 0, clientWidth: 0 })).toBe(false);
  });

  it('flags the host while the table is wider than its box, at a desktop width, and clears it when it fits', () => {
    expect(mount(2000, 1300).classList).toContain('scrolls');
    expect(mount(1300, 1300).classList).not.toContain('scrolls');
  });

  it('pins the symbol, header and cells, while the table scrolls at any width', () => {
    const table = mount(2000, 1300);
    expect(table.querySelector('thead th.pin')!.textContent!.trim()).toBe('Ticker');
    expect(table.querySelector('tbody tr.row td.pin')!.textContent).toContain('AAPL');
    const pin = tableRule(':host(.scrolls) .pin');
    for (const declaration of ['position: sticky', 'left: 0', 'z-index: 1', 'background: var(--surface)']) {
      expect(pin).toContain(declaration);
    }
    expect(tableRule(':host(.scrolls) thead th.pin')).toContain('z-index: 3');
    expect(tableRule(':host(.scrolls) .row:hover .pin')).toContain('background: var(--surface-raised)');
  });

  it('keeps the phone pin rules: below 640 the symbol pins whether or not the host scrolls', () => {
    expect(DATA_TABLE_CSS).toMatch(/@container table \(max-width: 639px\)\s*\{[\s\S]*?\.pin\s*\{[^}]*position:\s*sticky/);
    expect(tableRule('.phone .pin')).toContain('position: sticky');
  });

  it('keeps the expansion content to the box the reader sees while the table scrolls', () => {
    const fixture = TestBed.createComponent(Host);
    fixture.componentInstance.withExpansion.set(true);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    el.querySelector<HTMLButtonElement>('.expander')!.click();
    fixture.detectChanges();
    const view = el.querySelector('tr.expansion > td > .expansion-view')!;
    expect(view.querySelector('.expansion-body')!.textContent).toContain('AAPL detail');
    const rule = tableRule(':host(.scrolls) .expansion-view');
    expect(rule).toContain('position: sticky');
    expect(rule).toContain('left: var(--space-14)');
    expect(rule).toContain('width: calc(100cqw - 2 * var(--space-14))');
  });

  it('draws a selected row as the accent tint only: no edge, outline, border or shadow of its own', () => {
    const selected = styleRules('data-table.css', DATA_TABLE_CSS).filter(({ selector }) => selector.includes('.selected'));
    expect(selected.length).toBeGreaterThan(0);
    for (const { selector, body } of selected) expect(body, selector).not.toMatch(/box-shadow|outline|border/);
    expect(tableRule('tbody tr.row.selected > td')).toContain('background: var(--accent-soft)');
  });
});

describe('DataTable compact rows (v179 §3.1)', () => {
  let fixture: ComponentFixture<CompactHost>;
  let host: CompactHost;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideRouter([])] });
    fixture = TestBed.createComponent(CompactHost);
    host = fixture.componentInstance;
    fixture.detectChanges();
  });

  const el = () => fixture.nativeElement as HTMLElement;
  const rowsShown = () => [...el().querySelectorAll('li.compact-row')];
  const lineKeys = (row: Element, line: string) =>
    [...row.querySelectorAll(`.${line} > [data-col]`)].map((cell) => cell.getAttribute('data-col'));

  it('renders compact rows instead of a table when a rendered column declares a slot', () => {
    expect(el().querySelector('ul.compact-list')).not.toBeNull();
    expect(el().querySelector('table, thead')).toBeNull();
    expect(rowsShown()).toHaveLength(TRADES.length);
    expect(rowsShown()[0].querySelector(':scope > button.compact-hit')).not.toBeNull();
  });

  it('puts each declared column on its line, in slot order', () => {
    expect(lineKeys(rowsShown()[0], 'line1')).toEqual(['ticker', 'pnl']);
    expect(lineKeys(rowsShown()[0], 'line2')).toEqual(['plan']);
  });

  it("renders the column's own cell template, not a second renderer", () => {
    expect(rowsShown()[0].querySelector('[data-col="pnl"] .pnl-rich')!.textContent!.trim()).toBe('4.2%');
  });

  it('shows an em dash for a missing value, never an empty line', () => {
    expect(rowsShown()[1].querySelector('[data-col="plan"]')!.textContent!.trim()).toBe('—');
    for (const line of rowsShown()[1].querySelectorAll('.line1, .line2')) {
      expect(line.textContent!.trim()).not.toBe('');
    }
  });

  it('draws no header row, no sort buttons and no disclosure chevron', () => {
    expect(el().querySelector('button.sort, .expander, .detail-toggle')).toBeNull();
  });

  it('offers every sortable rendered column in the phone sort select', () => {
    const options = [...el().querySelectorAll('.phone-sort option')].map((option) => option.textContent!.trim());
    expect(options).toEqual(['Unsorted', 'Ticker ↑', 'Ticker ↓', 'P&L % ↑', 'P&L % ↓', 'Held ↑', 'Held ↓']);
  });

  it('keeps the pager, below the list', () => {
    host.pagination.set({ page: 1, perPage: 2, total: 9 });
    fixture.detectChanges();
    const pager = el().querySelector('sb-pagination')!;
    expect(pager).not.toBeNull();
    expect(pager.compareDocumentPosition(el().querySelector('ul.compact-list')!) &
      Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy();
  });

  it('turns column footers into one totals line', () => {
    const total = el().querySelector('.compact-footer [data-col="held"]')!;
    expect(total.textContent).toContain('Held');
    expect(total.textContent).toContain('2 rows');
  });


  it('keeps caller link content inert and names each row from its rendered rich cells', () => {
    const buttons = [...el().querySelectorAll<HTMLButtonElement>('.compact-hit')];
    const labelIds = buttons.flatMap((button) => {
      const lines = [...button.querySelectorAll('.line1, .line2')];
      const ids = button.getAttribute('aria-labelledby')!.split(' ');
      expect(lines.every((line) => line.hasAttribute('inert'))).toBe(true);
      expect(ids).toEqual(lines.map((line) => line.id));
      return ids;
    });
    expect(new Set(labelIds).size).toBe(labelIds.length);
    const link = buttons[0].querySelector('sb-row-link a')!;
    expect(link.textContent!.trim()).toBe('AAPL');
    expect(link.closest('[inert]')).not.toBeNull();
    expect(buttons[0].querySelector('.pnl-rich')!.textContent!.trim()).toBe('4.2%');
    const tableScope = buttons[0].getAttributeNames().find((name) => name.startsWith('_ngcontent-'));
    expect(tableScope).toBeDefined();
    expect(link.matches(`.compact-hit[${tableScope}] a[${tableScope}]`)).toBe(false);

    host.cardsAt.set(false);
    host.viewportAt.set('sm');
    fixture.detectChanges();
    expect(el().querySelector('table sb-row-link a')!.closest('[inert]')).toBeNull();
  });

  it('keeps the table at tablet width even when columns declare a slot', () => {
    host.cardsAt.set(false);
    host.viewportAt.set('sm');
    fixture.detectChanges();
    expect(el().querySelector('table')).not.toBeNull();
    expect(el().querySelector('.compact-list')).toBeNull();
  });

  it('falls back to the scroller when the user hid every compact column', () => {
    host.visible.set(['held', 'strategy']);
    fixture.detectChanges();
    expect(el().querySelector('table')).not.toBeNull();
    expect(el().querySelector('.compact-list')).toBeNull();
  });

  it('gives every compact row at least the touch hit area', () => {
    expect(tableRule('.compact-hit')).toContain('min-height: max(var(--row-h), var(--hit-min))');
  });

  it('sets mixed sizes on one line on the text baseline, never centred', () => {
    expect(tableRule('.line1, .line2')).toContain('align-items: baseline');
  });

  it('gives header sort buttons the shared hit area (§6a.7)', () => {
    expect(DATA_TABLE_SOURCE).toContain('<button type="button" class="sort sb-hit"');
  });

  it("records v179's reversal of v80's no-cards decision in the docstring", () => {
    expect(DATA_TABLE_SOURCE).toMatch(/Phone mode below `sm`[\s\S]{0,900}v179/);
  });
});

/* Native inert, focus and click targeting need a browser: jsdom does not
 * implement them. Run `node scripts/check-compact-interactions.mjs` to opt in.
 * It uses the compiled Angular fixture (including scoped styles and caller
 * RowLink), without the app server or a database. Normal unit runs need no
 * browser. SB_COMPACT_BROWSER_CHANNEL can select another installed channel. */
describe.runIf(process.env['SB_COMPACT_BROWSER_TESTS'] === '1')('DataTable compact rows own their caller-cell interactions', () => {
  let browser: Browser;
  let page: Page;

  beforeAll(async () => {
    const { chromium } = await import('playwright');
    browser = await chromium.launch({ channel: process.env['SB_COMPACT_BROWSER_CHANNEL'] ?? 'chrome', headless: true });
  }, 30000);

  afterAll(async () => { await browser?.close(); }, 30000);
  afterEach(async () => { await page?.close(); }, 30000);

  beforeEach(async () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideRouter([])] });
    const fixture = TestBed.createComponent(CompactHost);
    fixture.detectChanges();
    const root = fixture.nativeElement as HTMLElement;
    const button = root.querySelector('.compact-hit')!;
    const link = button.querySelector('sb-row-link a')!;
    const tableScope = button.getAttributeNames().find((name) => name.startsWith('_ngcontent-'))!;
    // The caller's anchor has a different scope: the former descendant rule
    // cannot disable it, even though it sits inside the table's row button.
    expect(link.matches(`.compact-hit[${tableScope}] a[${tableScope}]`)).toBe(false);
    const css = [...document.head.querySelectorAll('style')].map((style) => style.textContent).join('\n');
    page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    await page.route('http://compact.test/**', (route) => route.fulfill({ body: 'Unexpected link navigation' }));
    await page.setContent(`<base href="http://compact.test/"><style>${css}</style>${root.outerHTML}`);
    await page.evaluate(() => {
      document.querySelectorAll<HTMLButtonElement>('.compact-hit').forEach((button) => {
        button.addEventListener('click', () => {
          document.body.dataset['activations'] = String(Number(document.body.dataset['activations'] ?? 0) + 1);
        });
      });
    });
  });

  it('routes a pointer tap over the caller link to the row exactly once', async () => {
    await page.locator('[data-col="ticker"]').first().click();
    expect(page.url()).toBe('about:blank');
    expect(await page.locator('body').getAttribute('data-activations')).toBe('1');
  });

  it('tabs between row buttons and activates the focused row once with Enter', async () => {
    await page.locator('.compact-hit').first().focus();
    await page.keyboard.press('Tab');
    expect(await page.locator('.compact-hit').nth(1).evaluate((button) => button === document.activeElement)).toBe(true);
    await page.keyboard.press('Enter');
    expect(page.url()).toBe('about:blank');
    expect(await page.locator('body').getAttribute('data-activations')).toBe('1');
  });

  it('keeps the rich cell content in the accessible name of the row button', async () => {
    expect(await page.getByRole('button', { name: /AAPL.*4\.2%.*100/ }).count()).toBe(1);
    expect(await page.getByRole('button', { name: /MSFT.*—/ }).count()).toBe(1);
  });
});

describe('DataTable row drawer (v179 §3.1, §6a.4)', () => {
  let fixture: ComponentFixture<CompactHost>;
  let host: CompactHost;

  beforeEach(() => {
    installDialogPolyfill();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection(), provideRouter([])] });
    fixture = TestBed.createComponent(CompactHost);
    host = fixture.componentInstance;
    fixture.detectChanges();
  });

  const el = () => fixture.nativeElement as HTMLElement;
  const dialog = () => el().querySelector('sb-drawer.row-drawer dialog') as HTMLDialogElement | null;
  function open(index = 0) {
    openRowDrawer(el(), index);
    fixture.detectChanges();
  }

  it('closes the drawer when its row leaves the table (v207)', async () => {
    open(1);
    host.rows.set(host.rows().filter((_, index) => index !== 1));
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(dialog()?.open ?? false).toBe(false);
  });

  it('follows its row when the row object is replaced (v207)', async () => {
    open(1);
    host.rows.set(host.rows().map((row, index) => (index === 1 ? { ...row, strategy: 'Fibonacci' } : row)));
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(dialog()!.open).toBe(true);
    expect(el().querySelector('sb-drawer.row-drawer [data-col="strategy"] dd')!.textContent!.trim()).toBe('Fibonacci');
  });

  it('opens its own drawer on a tap, without emitting rowActivate', () => {
    open(1);
    expect(dialog()!.open).toBe(true);
    expect(el().querySelector('sb-drawer.row-drawer h2')!.textContent!.trim()).toBe('MSFT');
    expect(host.activated).toEqual([]);
  });

  it('lists every rendered column not on the compact row, labelled, through its own cell', () => {
    open();
    expect(drawerKeys(el())).toEqual(['held', 'strategy']);
    const labels = [...el().querySelectorAll('dl.drawer-fields dt')].map((dt) => dt.textContent!.trim());
    expect(labels).toEqual(['Held', 'Strategy']);
    expect(el().querySelector('[data-col="strategy"] dd')!.textContent!.trim()).toBe('RSI');
  });

  it('reaches every rendered column between the compact row and the drawer (§7.5)', () => {
    open();
    expect([...compactKeys(el()), ...drawerKeys(el())].sort()).toEqual([...host.visible()].sort());
  });

  it('keeps a column the user hid out of the drawer too', () => {
    host.visible.set(['ticker', 'pnl', 'plan', 'held']);
    fixture.detectChanges();
    open();
    expect(drawerKeys(el())).toEqual(['held']);
  });

  it("renders the call site's expansion after the fields -- the drawer replaces the disclosure", () => {
    open();
    expect(el().querySelector('.drawer-expansion .expansion-body')!.textContent!.trim()).toBe('AAPL detail');
  });

  it('links to the detail page when the table has one', () => {
    host.detailLink.set((row) => ({ commands: ['/trades', row.id], label: 'Open full trade →' }));
    fixture.detectChanges();
    open();
    const link = el().querySelector('a.drawer-detail-link') as HTMLAnchorElement;
    expect(link.textContent!.trim()).toBe('Open full trade →');
    expect(link.getAttribute('href')).toBe('/trades/a');
  });

  it('shows no link for a table without a detail page', () => {
    open();
    expect(el().querySelector('a.drawer-detail-link')).toBeNull();
  });

  it("only emits under phoneTap 'emit', and renders no drawer of its own", () => {
    host.phoneTap.set('emit');
    fixture.detectChanges();
    open(1);
    expect(host.activated.map((row) => row.ticker)).toEqual(['MSFT']);
    expect(el().querySelector('sb-drawer.row-drawer')).toBeNull();
  });

  it('closes on a page change', () => {
    host.pagination.set({ page: 1, perPage: 2, total: 9 });
    fixture.detectChanges();
    open();
    const table = fixture.debugElement.query(By.directive(DataTable)).componentInstance as unknown as { onPage(page: number): void };
    table.onPage(2);
    fixture.detectChanges();
    expect(dialog()?.open ?? false).toBe(false);
  });

  it('closes on navigation', async () => {
    open();
    await TestBed.inject(Router).navigateByUrl('/elsewhere').catch(() => false);
    fixture.detectChanges();
    expect(dialog()?.open ?? false).toBe(false);
  });

  it('closes when the viewport leaves compact mode', () => {
    open();
    host.cardsAt.set(false);
    host.viewportAt.set('md');
    fixture.detectChanges();
    expect(dialog()?.open ?? false).toBe(false);
  });

  it('still emits rowActivate from a table row at tablet width', () => {
    host.cardsAt.set(false);
    host.viewportAt.set('md');
    fixture.detectChanges();
    (el().querySelectorAll('tbody tr.row')[0] as HTMLElement).click();
    expect(host.activated.map((row) => row.ticker)).toEqual(['AAPL']);
  });
});

describe('DataTable header cells are the column-reorder handle (v179 layout audit)', () => {
  // A header is focusable and draggable (arrow keys / mouse drag reorder the columns; there is no touch
  // drag), so on a touch width it is a control: as tall as one and never narrower than the hit minimum.
  it('gives a header cell the control height and the hit minimum, so the handle is 44px on touch', () => {
    expect(tableRule('thead th')).toContain('height: var(--control-h)');
    expect(DATA_TABLE_CSS).toMatch(/thead th:not\(\.expander-cell\)\s*\{[^}]*min-width:\s*var\(--hit-min\)/);
  });
});

/* -- v195 Phase 2 -- the table look: density rows, hairlines, muted header -- */

describe('DataTable look (v195 Phase 2)', () => {
  it('sizes the row toggle by its touch target, not by a glyph font size (v240 §4)', () => {
    const expander = DATA_TABLE_CSS.match(/\n\s*\.expander\s*\{[^}]*\}/)?.[0] ?? '';
    expect(expander).not.toBe('');
    expect(expander).not.toContain('font-size');
    expect(DATA_TABLE_CSS).toMatch(/\.detail-toggle\s*\{[^}]*min-height: var\(--control-h\);[^}]*min-width: var\(--control-h\)/);
  });

  it('pads every cell with the row-density tokens', () => {
    // Dense 4px/8px, comfortable 10px/14px, touch 10px/10px (_tokens.scss, V195-6).
    expect(tableRule('th, td')).toContain('padding: var(--cell-pad-y) var(--cell-pad-x)');
    expect(tableRule('th, td')).not.toMatch(/padding: var\(--space-/);
  });

  it('sizes a body row by --row-h, so density sets its height', () => {
    expect(tableRule('tbody tr.row > td')).toContain('height: var(--row-h)');
  });

  it('divides rows with a hairline', () => {
    expect(tableRule('th, td')).toContain('border-bottom: 1px solid var(--border)');
  });

  it('sets the header in the muted micro label, never the faint rule colour', () => {
    // Correction 13: --text-faint is a rule/divider colour, not text.
    expect(DATA_TABLE_SOURCE).toMatch(/<th\s+class="sb-label"/);
    expect(DATA_TABLE_CSS).not.toContain('color: var(--text-faint)');
  });
});

interface CueRow { id: string; ticker: string }
const STOP_A: AttentionCue = { kind: 'stop', id: 'a', chip: 'STOP', announce: null, assertive: true };

@Component({
  imports: [DataTable],
  template: `<sb-data-table [rows]="rows" [columns]="columns" [visible]="['id', 'ticker']" [rowKey]="key"
    [rowAttention]="cueFn()" [cardsAt]="cards()" (rowActivate)="activated.push($event)" />`,
})
class AttentionHost {
  readonly rows: CueRow[] = [{ id: 'a', ticker: 'AAPL' }, { id: 'b', ticker: 'MSFT' }];
  readonly columns: ColumnDef<CueRow>[] = [{ key: 'id', header: 'Id', compact: { line: 2, order: 1 } }, { key: 'ticker', header: 'Ticker', compact: { line: 1, order: 1 } }];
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

@Component({
  imports: [DataTable],
  template: `
    <ng-template #actionCell><button type="button" class="action">Close</button></ng-template>
    <ng-template #detail let-row><p class="detail-text">{{ row.ticker }} detail</p></ng-template>
    <sb-data-table [rows]="rows()" [columns]="columns()" [visible]="visible" [rowKey]="rowKey"
      [rowDetail]="withDetail() ? detail : null" [selection]="selection()" [phoneTap]="phoneTap()"
      [pagination]="pagination()" (rowActivate)="activated.push($event.id)" />
  `,
})
class DetailHost {
  readonly rows = signal<Row[]>(ROWS);
  readonly withDetail = signal(true);
  readonly selection = signal<SelectionModel | null>(null);
  readonly phoneTap = signal<PhoneTap>('drawer');
  readonly activated: string[] = [];
  readonly pagination = signal<PageSpec | null>(null);
  readonly visible = ['ticker', 'pnl', 'held', 'action'];
  readonly rowKey = (row: Row) => row.id;
  private readonly actionCell = viewChild.required<TemplateRef<RowContext<Row>>>('actionCell');
  readonly columns = computed<ColumnDef<Row>[]>(() => [
    { key: 'ticker', header: 'Ticker', value: (row) => row.ticker, compact: { line: 1, order: 1 } },
    { key: 'pnl', header: 'P&L %', value: (row) => row.pnl, numeric: true, compact: { line: 1, order: 2 } },
    { key: 'held', header: 'Held', value: (row) => row.held },
    { key: 'action', header: '', cell: this.actionCell() },
  ]);
}

describe('DataTable row detail at every width (spec v254 §1.2-§1.4)', () => {
  let fixture: ComponentFixture<DetailHost>;
  const observers: ResizeObserverCallback[] = [];
  const el = () => fixture.nativeElement as HTMLElement;
  const q = <E extends Element>(selector: string) => el().querySelector<E>(selector);
  const rowEl = (index: number) => el().querySelectorAll<HTMLTableRowElement>('tbody tr.row')[index];
  const grid = () => q<HTMLTableElement>('table')!;
  const drawerOpen = () => q<HTMLDialogElement>('sb-drawer.row-drawer dialog')?.open ?? false;
  const detect = () => fixture.detectChanges();
  function key(name: string, target: Element = grid()): void {
    target.dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true }));
    detect();
  }
  function mount(viewport: Viewport, width = 1000): DetailHost {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(), provideMotion(false), provideRouter([{ path: 'away', children: [] }]),
        { provide: ViewportService, useValue: viewportStub(viewport, { finePointer: true }) },
      ],
    });
    fixture = TestBed.createComponent(DetailHost);
    detect();
    for (const callback of observers) callback([{ contentRect: { width } } as ResizeObserverEntry], {} as ResizeObserver);
    detect();
    return fixture.componentInstance;
  }
  function pageSelection(host: DetailHost): SelectionModel {
    const selection = new SelectionModel(signal(['a', 'b', 'c']));
    host.withDetail.set(false);
    host.selection.set(selection);
    detect();
    return selection;
  }

  beforeEach(() => {
    installDialogPolyfill();
    observers.length = 0;
    vi.stubGlobal('ResizeObserver', class {
      constructor(callback: ResizeObserverCallback) { observers.push(callback); }
      observe(): void {}
      disconnect(): void {}
    });
  });
  afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); });

  it('opens the detail in the row drawer at desktop width, template only, and still emits', () => {
    const host = mount('md');
    rowEl(1).click();
    detect();
    expect(drawerOpen()).toBe(true);
    expect(q('sb-drawer.row-drawer h2')!.textContent!.trim()).toBe('MSFT');
    expect(q('sb-drawer.row-drawer .detail-text')!.textContent).toBe('MSFT detail');
    expect(q('sb-drawer.row-drawer dl.drawer-fields')).toBeNull();
    expect(host.activated).toEqual(['b']);
  });

  it('shows the detail beside the list from 1440, follows ↑/↓, and Esc returns to the grid', () => {
    mount('xl', 1500);
    rowEl(0).click();
    detect();
    expect(q('sb-split-host .list table')).not.toBeNull();
    expect(q('section.pane[role=region] .detail-text')!.textContent).toBe('AAPL detail');
    expect(q('sb-drawer')).toBeNull();
    expect(document.activeElement).toBe(grid());
    key('ArrowDown');
    expect(q('section.pane .detail-text')!.textContent).toBe('MSFT detail');
    expect(grid().getAttribute('aria-activedescendant')).toBe('row-b');
    key('Escape');
    expect(q('section.pane')).toBeNull();
    expect(document.activeElement).toBe(grid());
  });

  it('keeps the column dump after the detail on a phone, so reachability finds every column', () => {
    const host = mount('xs');
    openRowDrawer(el(), 0);
    detect();
    expect(drawerOpen()).toBe(true);
    expect(q('sb-drawer.row-drawer .detail-text')!.textContent).toBe('AAPL detail');
    expect([...compactKeys(el()), ...drawerKeys(el())]).toEqual(expect.arrayContaining(['ticker', 'pnl', 'held']));
    expect(host.activated).toEqual([]);
  });

  it("only emits under phoneTap 'emit'", () => {
    const host = mount('xs');
    host.phoneTap.set('emit');
    detect();
    openRowDrawer(el(), 1);
    detect();
    expect(host.activated).toEqual(['b']);
    expect(drawerOpen()).toBe(false);
  });

  it('shows the vanished message when the open row leaves, and the detail when it returns', () => {
    const host = mount('md');
    rowEl(1).click();
    detect();
    host.rows.set(ROWS.filter((row) => row.id !== 'b'));
    detect();
    expect(drawerOpen()).toBe(true);
    expect(q('sb-drawer.row-drawer .vanished')!.textContent).toContain('This item is no longer in the list');
    expect(q('sb-drawer.row-drawer h2')!.textContent!.trim()).toBe('MSFT');
    host.rows.set(ROWS);
    detect();
    expect(q('sb-drawer.row-drawer .detail-text')!.textContent).toBe('MSFT detail');
  });

  it('closes its own detail on navigation', async () => {
    mount('md');
    rowEl(0).click();
    detect();
    await TestBed.inject(Router).navigateByUrl('/away');
    detect();
    expect(drawerOpen()).toBe(false);
  });

  it('is a keyboard grid over a page-owned selection; the page owns the detail', () => {
    const selection = pageSelection(mount('md'));
    expect([grid().getAttribute('role'), grid().getAttribute('tabindex')]).toEqual(['grid', '0']);
    expect(q('.scroller')!.hasAttribute('tabindex')).toBe(false);
    key('ArrowDown');
    expect(selection.selected()).toBe('a');
    key('ArrowDown');
    expect([selection.selected(), grid().getAttribute('aria-activedescendant'), rowEl(1).id]).toEqual(['b', 'row-b', 'row-b']);
    expect([rowEl(0), rowEl(1)].map((row) => row.getAttribute('aria-selected'))).toEqual(['false', 'true']);
    expect(rowEl(1).classList).toContain('selected');
    key('ArrowUp');
    expect(selection.selected()).toBe('a');
    expect(q('sb-drawer')).toBeNull();
    expect(q('sb-split-host')).toBeNull();
  });

  it('scrolls the row a key selects into view, and leaves a clicked one where it is', () => {
    pageSelection(mount('md'));
    const scrolled: [string, unknown][] = [];
    for (const index of [0, 1, 2]) {
      const row = rowEl(index);
      row.scrollIntoView = (options) => { scrolled.push([row.id, options]); };
    }
    rowEl(2).click();
    detect();
    expect(scrolled).toEqual([]);
    key('ArrowUp');
    key('ArrowUp');
    key('ArrowDown');
    expect(scrolled).toEqual(['row-b', 'row-a', 'row-b'].map((id) => [id, { block: 'nearest' }]));
  });

  it('starts from the last row on ↑ and ignores arrows from a control inside a row', () => {
    const selection = pageSelection(mount('md'));
    key('ArrowDown', rowEl(0).querySelector('button.action')!);
    expect(selection.selected()).toBeNull();
    key('ArrowUp');
    expect(selection.selected()).toBe('c');
  });

  it('keeps today\'s behaviour with neither input: no grid, no ids, no detail at desktop width', () => {
    const host = mount('md');
    host.withDetail.set(false);
    detect();
    rowEl(0).click();
    detect();
    expect([grid().hasAttribute('role'), grid().hasAttribute('tabindex'), rowEl(0).hasAttribute('id')]).toEqual([false, false, false]);
    expect(q('.scroller')!.getAttribute('tabindex')).toBe('0');
    expect(q('sb-drawer')).toBeNull();
    expect(host.activated).toEqual(['a']);
  });

  it('closes its own detail on a page change', () => {
    const host = mount('md');
    host.pagination.set({ page: 1, perPage: 3, total: 9 });
    detect();
    rowEl(0).click();
    detect();
    fixture.debugElement.query(By.css('sb-pagination')).triggerEventHandler('pageChange', 2);
    detect();
    expect(drawerOpen()).toBe(false);
  });

  it('highlights a clicked row for a page-owned selection, and drops the descendant when it vanishes', () => {
    const host = mount('md');
    const selection = pageSelection(host);
    rowEl(2).click();
    detect();
    expect([selection.selected(), document.activeElement === grid(), host.activated]).toEqual(['c', true, ['c']]);
    selection.select('gone');
    detect();
    expect(grid().hasAttribute('aria-activedescendant')).toBe(false);
  });

  it("keeps a selected row's pinned cell opaque: the translucent tint is layered over the surface", () => {
    expect(tableRule('tbody tr.row.selected > td.pin'))
      .toContain('background: linear-gradient(var(--accent-soft), var(--accent-soft)), var(--surface)');
  });
});

/* Spec v256 §1 "List insert" / "List remove", §2, D3; index Handoff 5-8;
 * Review Focus 1 and 2. Only rows that arrive or leave in a live change of
 * the same set move; everything else re-renders still.
 *
 * Angular never calls (animate.enter)/(animate.leave) here: core decides at
 * import time that animations are unsupported because jsdom has no
 * getAnimations(), and the builder imports core before any setup file can
 * add one. Stubbing it would make every leave removal async and break the
 * synchronous row assertions across the suite. So these tests do what the
 * browser's Angular does: call onRowEnter on each rendered row after a change
 * and onRowLeave on the element of a row that just went, reading the same
 * live diff. The source pin at the end keeps the bindings on the template. */
const AMD: Row = { id: 'd', ticker: 'AMD', pnl: 1.1, held: '2d' };
const TSLA: Row = { id: 'e', ticker: 'TSLA', pnl: 0, held: '1d' };

@Component({
  imports: [DataTable],
  template: `
    <ng-template #expansion let-row><div class="expansion-body">{{ row.ticker }} detail</div></ng-template>
    <sb-data-table
      [rows]="rows()"
      [columns]="columns"
      [visible]="['ticker', 'pnl']"
      [rowKey]="rowKey"
      [pagination]="pagination()"
      [cardsAt]="cardsAt()"
      [rowMotion]="rowMotion()"
      [expansion]="withExpansion() ? expansionTemplate() : null"
    />
  `,
})
class MotionHost {
  readonly rows = signal<Row[]>(ROWS);
  readonly pagination = signal<PageSpec | null>(null);
  readonly cardsAt = signal<boolean | null>(false);
  readonly rowMotion = signal(true);
  readonly withExpansion = signal(false);
  readonly expansionTemplate = viewChild.required<TemplateRef<RowContext<Row>>>('expansion');
  readonly columns: ColumnDef<Row>[] = [
    { key: 'ticker', header: 'Ticker', value: (row) => row.ticker, compact: { line: 1, order: 1 } },
    { key: 'pnl', header: 'P&L %', value: (row) => row.pnl, numeric: true, compact: { line: 1, order: 2 } },
  ];
  readonly rowKey = (row: Row) => row.id;
}

/** The two callbacks Angular invokes from the template (protected on DataTable). */
interface RowMotionHooks {
  onRowEnter(event: AnimationCallbackEvent, row: Row): void;
  onRowLeave(event: AnimationCallbackEvent, row: Row, counts?: boolean): void;
}

describe('DataTable rowMotion (v256 §1)', () => {
  let fixture: ComponentFixture<MotionHost>;
  let host: MotionHost;
  let hooks: RowMotionHooks;
  const settle = () => { fixture.detectChanges(); TestBed.tick(); };
  const el = (): HTMLElement => fixture.nativeElement;
  const rowEls = () => [...el().querySelectorAll<HTMLElement>('tbody tr.row, li.compact-row')];
  const row = (ticker: string) => rowEls().find((r) => r.textContent!.includes(ticker));
  const label = (r: Element) => r.querySelector('td:not(.expander-cell), .compact-cell')!.textContent!.trim();
  const entering = () => [...el().querySelectorAll('.row-enter')].map(label);
  const fillers = () => el().querySelectorAll('tbody tr.filler').length;
  const byTicker = (ticker: string) => [AMD, TSLA, ...ROWS].find((r) => r.ticker === ticker)!;

  function event(target: Element): AnimationCallbackEvent & { animationComplete: ReturnType<typeof vi.fn> } {
    return { target, animationComplete: vi.fn() } as unknown as AnimationCallbackEvent & {
      animationComplete: ReturnType<typeof vi.fn>;
    };
  }

  /** What Angular does after a render: the enter hook on every row element (only new ones in a browser; calling it on all is stricter). */
  function enterAll(): void {
    for (const r of rowEls()) hooks.onRowEnter(event(r), byTicker(label(r)));
  }

  /** What Angular does at removal: the leave hook on the element that went. */
  function leave(target: HTMLElement, ticker: string, counts = true) {
    const ev = event(target);
    hooks.onRowLeave(ev, byTicker(ticker), counts);
    return ev;
  }

  function mount(animate: boolean | 'live'): void {
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideMotion(animate)],
    });
    fixture = TestBed.createComponent(MotionHost);
    host = fixture.componentInstance;
    settle();
    hooks = fixture.debugElement.query(By.directive(DataTable)).componentInstance as unknown as RowMotionHooks;
    enterAll(); // the browser's first render calls the enter hook on every row
  }

  beforeEach(() => vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] }));
  afterEach(() => vi.useRealTimers());

  it('moves nothing on the first render', () => {
    mount(true);
    expect(entering()).toEqual([]);
  });

  it('slides and tints only the row that arrives in a live change; enter never blocks', () => {
    mount(true);
    host.rows.set([AMD, ...ROWS]);
    settle();
    const amd = event(row('AMD')!);
    hooks.onRowEnter(amd, AMD);
    enterAll();
    expect(entering()).toEqual(['AMD']);
    expect(amd.animationComplete).toHaveBeenCalledTimes(1);
  });

  it('moves nothing when no key survives: a page, sort-replaced page or scope change', () => {
    mount(true);
    const msft = row('MSFT')!;
    host.rows.set([AMD, TSLA]);
    settle();
    enterAll();
    const gone = leave(msft, 'MSFT');
    expect(entering()).toEqual([]);
    expect(gone.animationComplete).toHaveBeenCalledTimes(1);
    expect(msft.classList.contains('row-leave')).toBe(false);
  });

  it('keeps the tint under reduced motion (the CSS block drops the slide)', () => {
    mount(false);
    host.rows.set([AMD, ...ROWS]);
    settle();
    enterAll();
    expect(entering()).toEqual(['AMD']);
  });

  it('folds a leaving row, inert, until it is gone, leaving no motion trace', () => {
    mount(true);
    const msft = row('MSFT')!;
    host.rows.set([ROWS[0], ROWS[2]]);
    settle();
    const gone = leave(msft, 'MSFT');
    expect(msft.classList.contains('row-leave')).toBe(true);
    expect(msft.hasAttribute('inert')).toBe(true);
    expect(msft.querySelectorAll('td > .row-fold')).toHaveLength(msft.querySelectorAll('td').length);
    expect(gone.animationComplete).not.toHaveBeenCalled();
    vi.advanceTimersByTime(EXIT_FALLBACK_MS);
    settle();
    expect(gone.animationComplete).toHaveBeenCalledTimes(1);
    expect(row('MSFT')).toBeUndefined();
    expect(el().querySelector('.row-leave, .row-fold, [inert]')).toBeNull();
    expect(el().querySelector('[style*="will-change"]')).toBeNull();
  });

  it('removes a row at once under reduced motion, without a fold', () => {
    mount(false);
    const msft = row('MSFT')!;
    host.rows.set([ROWS[0], ROWS[2]]);
    settle();
    const gone = leave(msft, 'MSFT');
    expect(gone.animationComplete).toHaveBeenCalledTimes(1);
    expect(msft.querySelector('.row-fold')).toBeNull();
    expect(row('MSFT')).toBeUndefined();
  });

  it('tints a row re-added after a reduced-motion removal: every leave reads the diff', () => {
    mount(false);
    const msft = row('MSFT')!;
    host.rows.set([ROWS[0], ROWS[2]]);
    settle();
    leave(msft, 'MSFT');
    host.rows.set(ROWS);
    settle();
    enterAll();
    expect(entering()).toEqual(['MSFT']);
  });

  it('removes at once and moves nothing when rowMotion is off', () => {
    mount(true);
    host.rowMotion.set(false);
    settle();
    const msft = row('MSFT')!;
    host.rows.set([AMD, ROWS[0], ROWS[2]]);
    settle();
    enterAll();
    const gone = leave(msft, 'MSFT');
    expect(entering()).toEqual([]);
    expect(gone.animationComplete).toHaveBeenCalledTimes(1);
    expect(msft.querySelector('.row-fold')).toBeNull();
  });

  it('holds a filler slot back while a row folds, then fills it', () => {
    mount(true);
    host.pagination.set({ total: 3, page: 1, perPage: 4 });
    settle();
    expect(fillers()).toBe(1);
    const msft = row('MSFT')!;
    host.rows.set([ROWS[0], ROWS[2]]);
    settle();
    leave(msft, 'MSFT');
    settle();
    expect(fillers()).toBe(1);
    vi.advanceTimersByTime(EXIT_FALLBACK_MS);
    settle();
    expect(fillers()).toBe(2);
  });

  it('leaves no stuck filler hold when the OS setting flips after a reduced-motion removal', () => {
    const listeners: Array<(e: { matches: boolean }) => void> = [];
    const list = {
      matches: true,
      addEventListener: (_: string, fn: (e: { matches: boolean }) => void) => listeners.push(fn),
      removeEventListener: () => undefined,
    };
    const win = window as unknown as { matchMedia?: unknown };
    const saved = win.matchMedia;
    win.matchMedia = () => list;
    try {
      mount('live');
      host.pagination.set({ total: 3, page: 1, perPage: 4 });
      settle();
      const msft = row('MSFT')!;
      host.rows.set([ROWS[0], ROWS[2]]);
      settle();
      leave(msft, 'MSFT'); // reduced motion: removed at once, nothing folds
      for (const fn of listeners) fn({ matches: false }); // the OS now allows motion
      settle();
      expect(fillers()).toBe(2);
    } finally {
      win.matchMedia = saved;
    }
  });

  it('holds no filler under reduced motion', () => {
    mount(false);
    host.pagination.set({ total: 3, page: 1, perPage: 4 });
    settle();
    host.rows.set([ROWS[0], ROWS[2]]);
    settle();
    expect(fillers()).toBe(2);
  });

  it('folds an open expansion row with its row and counts them as one', () => {
    mount(true);
    host.withExpansion.set(true);
    host.pagination.set({ total: 3, page: 1, perPage: 4 });
    settle();
    row('MSFT')!.querySelector<HTMLButtonElement>('.detail-toggle')!.click();
    settle();
    const msft = row('MSFT')!;
    const detail = el().querySelector<HTMLElement>('tr.expansion')!;
    host.rows.set([ROWS[0], ROWS[2]]);
    settle();
    leave(msft, 'MSFT');
    const detailGone = leave(detail, 'MSFT', false);
    expect(detail.classList.contains('row-leave')).toBe(true);
    settle();
    expect(fillers()).toBe(1);
    vi.advanceTimersByTime(EXIT_FALLBACK_MS);
    settle();
    expect(detailGone.animationComplete).toHaveBeenCalledTimes(1);
    expect(el().querySelector('tr.expansion')).toBeNull();
    expect(fillers()).toBe(2);
  });

  it('does not count an expansion row as a leaving row of its own', () => {
    mount(true);
    host.withExpansion.set(true);
    host.pagination.set({ total: 3, page: 1, perPage: 4 });
    settle();
    row('MSFT')!.querySelector<HTMLButtonElement>('.detail-toggle')!.click();
    settle();
    const detail = el().querySelector<HTMLElement>('tr.expansion')!;
    host.rows.set([ROWS[0], ROWS[2]]);
    settle();
    leave(detail, 'MSFT', false);
    vi.advanceTimersByTime(EXIT_FALLBACK_MS);
    settle();
    expect(fillers()).toBe(1);
  });

  it('moves compact cards the same way', () => {
    mount(true);
    host.cardsAt.set(true);
    settle();
    const msft = row('MSFT')!;
    host.rows.set([AMD, ROWS[0], ROWS[2]]);
    settle();
    enterAll();
    const gone = leave(msft, 'MSFT');
    expect(row('AMD')!.classList.contains('row-enter')).toBe(true);
    expect(msft.querySelector(':scope > .row-fold > .row-fold-inner > .row-fold-pad > .compact-hit')).not.toBeNull();
    vi.advanceTimersByTime(EXIT_FALLBACK_MS);
    expect(gone.animationComplete).toHaveBeenCalledTimes(1);
    expect(row('MSFT')).toBeUndefined();
  });

  it('moves nothing on a phone/desktop swap of the same rows', () => {
    mount(true);
    const msft = row('MSFT')!;
    host.cardsAt.set(true);
    settle();
    enterAll();
    const gone = leave(msft, 'MSFT');
    expect(entering()).toEqual([]);
    expect(gone.animationComplete).toHaveBeenCalledTimes(1);
    expect(msft.querySelector('.row-fold')).toBeNull();
    expect(el().querySelector('tbody tr.row')).toBeNull();
    expect(el().querySelectorAll('li.compact-row')).toHaveLength(3);
  });

  it('replays nothing for an arrived row on a later phone/desktop swap', () => {
    mount(true);
    host.rows.set([AMD, ...ROWS]);
    settle();
    enterAll();
    expect(entering()).toEqual(['AMD']);
    vi.advanceTimersByTime(ROW_ENTER_MS + 100);
    host.cardsAt.set(true);
    settle();
    enterAll();
    expect(entering()).toEqual([]);
  });

  it('replays nothing when the detail of an arrived row opens later', () => {
    mount(true);
    host.withExpansion.set(true);
    settle();
    host.rows.set([AMD, ...ROWS]);
    settle();
    enterAll();
    vi.advanceTimersByTime(ROW_ENTER_MS + 100);
    row('AMD')!.querySelector<HTMLButtonElement>('.detail-toggle')!.click();
    settle();
    const detail = el().querySelector<HTMLElement>('tr.expansion')!;
    hooks.onRowEnter(event(detail), AMD);
    expect(el().querySelector('.row-enter')).toBeNull();
  });

  it('keeps the first fold in the filler hold when a second row leaves mid-fold', () => {
    mount(true);
    host.pagination.set({ total: 3, page: 1, perPage: 4 });
    settle();
    const msft = row('MSFT')!;
    host.rows.set([ROWS[0], ROWS[2]]);
    settle();
    leave(msft, 'MSFT');
    vi.advanceTimersByTime(EXIT_FALLBACK_MS / 2);
    const aapl = row('AAPL')!;
    host.rows.set([ROWS[2]]);
    settle();
    leave(aapl, 'AAPL');
    settle();
    expect(fillers()).toBe(1);
    vi.advanceTimersByTime(EXIT_FALLBACK_MS / 2);
    settle();
    expect(fillers()).toBe(2);
    vi.advanceTimersByTime(EXIT_FALLBACK_MS);
    settle();
    expect(fillers()).toBe(3);
  });

  it('ends a leave cleanly when the table re-sorts mid-fold, keeping the filler hold', () => {
    mount(true);
    host.pagination.set({ total: 3, page: 1, perPage: 4 });
    settle();
    const msft = row('MSFT')!;
    host.rows.set([ROWS[0], ROWS[2]]);
    settle();
    const gone = leave(msft, 'MSFT');
    host.rows.set([{ ...ROWS[2], pnl: 9.9 }, { ...ROWS[0], pnl: 5 }]);
    settle();
    expect(fillers()).toBe(1);
    vi.advanceTimersByTime(EXIT_FALLBACK_MS);
    settle();
    expect(gone.animationComplete).toHaveBeenCalledTimes(1);
    expect(fillers()).toBe(2);
    expect([...el().querySelectorAll('tbody tr.row')].map(label)).toEqual(['NVDA', 'AAPL']);
    expect(el().querySelector('.row-leave, .row-enter, .row-fold')).toBeNull();
  });

  it('binds the hooks on the row, its expansion and the compact card', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/data-table/data-table.ts'), 'utf8');
    expect(source).toMatch(/<li class="compact-row"[^>]*\(animate\.enter\)="onRowEnter\(\$event, row\)"[^>]*\(animate\.leave\)="onRowLeave\(\$event, row\)"/);
    expect(source).toMatch(/<tr class="row"[^>]*\(animate\.enter\)="onRowEnter\(\$event, row\)"[^>]*\(animate\.leave\)="onRowLeave\(\$event, row\)"/);
    expect(source).toMatch(/<tr class="expansion[^>]*\(animate\.enter\)="onRowEnter\(\$event, row\)"[^>]*\(animate\.leave\)="onRowLeave\(\$event, row, false\)"/);
  });
});

describe('the inert compact line (v277 §2.4)', () => {
  it('draws no ticker-cell hint button, which could not be tapped there', () => {
    expect(DATA_TABLE_CSS).toMatch(/\.compact-row[^{]*\.ticker-cell > sb-hint[^{]*\{[^}]*display:\s*none/);
  });
});
