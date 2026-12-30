import {
  ChangeDetectionStrategy,
  Component,
  TemplateRef,
  computed,
  effect,
  inject,
  signal,
  input,
  untracked,
  viewChild,
} from '@angular/core';
import { RouterLink } from '@angular/router';

import { TradeRow } from '../../api/models';
import { RouteTitleService } from '../../routing/route-title.service';
import { detailCrumb } from '../../shell/nav';
import { ChartStore } from '../../stores/chart.store';
import { PreferencesStore } from '../../stores/preferences.store';
import { TradesStore } from '../../stores/trades.store';
import { ChartContainer } from '../../ui/chart-container';
import { ChartFullscreen } from '../../ui/chart/chart-fullscreen';
import { CHART_RANGES, ChartRange, ChartToolbar, rangeKeyFor, windowFor } from '../../ui/chart/chart-toolbar';
import { TradeChart } from '../../ui/chart/trade-chart';
import { DataTable } from '../../ui/data-table/data-table';
import { createClientPage } from '../../ui/data-table/client-page';
import { ColumnDef, DetailLink, EmptyState, RowContext, SortSpec } from '../../ui/data-table/data-table.types';
import { elapsedHours, held, num, pct } from '../../ui/format';
import { CLOCK } from '../../ui/clock';
import { tablePerPage } from '../../ui/table-per-page';
import { Icon } from '../../ui/icon';
import { Panel } from '../../ui/layout';
import { Page } from '../../ui/page';
import { RowLink } from '../../ui/row-link';

/** How many of this ticker's trades the table shows.
 *
 *  A cap, not a page. This view answers "what has this symbol done for us",
 *  and the full, filterable, sortable list is one click away in Trades —
 *  where paging belongs. */
export const TICKER_TRADES_CAP = 25;

/**
 * One ticker: its price history and the trades taken on it.
 *
 * **Builds nothing new** (spec v14 Decision 9). The table is
 * `DataTableComponent` over `TradesStore` with the ticker filter set; the
 * chart is `ChartContainer` + `TradeChart` over `ChartStore` with no
 * `trade_id`, so it draws price without any one plan's levels. Both stores
 * are the same ones Trades and the trade detail use — a second loader here
 * would give this screen its own subtly different empty and error states.
 *
 * The chart used to be a different COMPONENT here (`PriceChart`) reading a
 * different endpoint, because the full one could not be asked for a ticker
 * without a trade. It can now, so this screen and the trade detail draw with
 * the same code and cannot drift apart on screen.
 *
 * There is no ticker-level summary endpoint and this view does not invent
 * one: the counts come from the rows it already has.
 *
 * On sb-page since v195: the symbol is the h1 and the breadcrumb's detail
 * segment, the chart the primary panel, the trades panel the secondary one,
 * and every figure on the page reads the 14px body step (spec §1.4).
 */
@Component({
  selector: 'sb-ticker-detail',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, Page, Panel, DataTable, ChartContainer, ChartFullscreen, ChartToolbar, RowLink, TradeChart, Icon],
  template: `
    <!-- v195 Phase 4: the symbol is the page's one h1 (the route title,
         "Ticker detail", names nothing). The breadcrumb's detail segment is
         the symbol too, and its Watchlist crumb is the way back, so there is
         no in-page back link and no scope bar (spec §5.2). -->
    <sb-page [heading]="symbol()">
      <span page-actions class="counts">
        {{ openCount() }} open · {{ closedCount() }} closed
      </span>

      <!-- One primary element (the sb-page slot rule): toolbar, then chart. -->
      <div page-primary>
        <sb-chart-toolbar [chartKey]="'ticker'" [layers]="layers()" [ranges]="ranges"
                          [range]="range()" (rangeChange)="setRange($event)"
                          (fullscreen)="fullscreen.set(true)" />

        <sb-chart-container
          [loading]="chart.loading()"
          [error]="chart.error()"
          [notFound]="chart.notFound()"
          [hasData]="!chart.isEmpty()"
          [height]="380"
          [caption]="symbol() + ' — daily'"
        >
          <sb-trade-chart [data]="chart.data()" [chartKey]="'ticker'" [live]="true" />
        </sb-chart-container>
      </div>

      <sb-chart-fullscreen [(open)]="fullscreen" [label]="symbol() + ' — daily'">
        <ng-template>
          <sb-chart-toolbar [chartKey]="'fullscreen'" [layers]="layers()" [ranges]="noRanges" [range]="null"
                            (fullscreen)="fullscreen.set(false)" />
          <sb-trade-chart [data]="chart.data()" [chartKey]="'fullscreen'" [live]="true" />
        </ng-template>
      </sb-chart-fullscreen>

      <sb-panel page-secondary class="trades-panel" [heading]="'Trades on ' + symbol()" [flush]="true">
        <a panel-actions class="all-link sb-hit" routerLink="/trades" [queryParams]="{ ticker: symbol() }">
          Open in Trades →
        </a>

        @if (trades.error(); as message) {
          <!-- Without this a failed load renders as the table's empty state,
               and "No trades" would be a claim about this ticker rather than
               about the network. -->
          <p class="table-error" role="status"><sb-icon class="glyph" name="risk" title="" />{{ message }}</p>
        }

        <sb-data-table
          [rows]="tradesPage.visible()"
          [columns]="columns()"
          [visible]="visible"
          [rowKey]="rowKey"
          [rowMotion]="true"
          [loading]="trades.loading() && trades.empty()"
          [emptyState]="emptyState"
          [sort]="sort()"
          [pagination]="tradesPage.pageSpec()"
          [showPerPage]="true"
          phoneTap="drawer"
          [detailLink]="tradeLink"
          (sortChange)="setSort($event)"
          (pageChange)="tradesPage.setPage($event)"
          (perPageChange)="onPerPage($event)"
        />
      </sb-panel>

      <!-- cells ----------------------------------------------------------- -->

      <ng-template #tickerCell let-row>
        <sb-row-link [link]="['/trades', row.id]">{{ row.ticker }}</sb-row-link>
      </ng-template>

      <!-- pct(), not signed(): every P&L% cell in the app units its own
           figure, for the reason trades.ts's fmtPct note gives (in card mode
           the header is a label beside the value, not a column head above a
           run of them). This one is a single number, but reading the same as
           the other three matters more than the two characters saved. -->
      <ng-template #pnlCell let-row>
        <span [class]="pnlClass(row.pnl_pct)">{{ fmtPct(row.pnl_pct) }}</span>
      </ng-template>
    </sb-page>
  `,
  styleUrl: './ticker-detail.component.scss',
})
export class TickerDetail {
  /** Arrives through `withComponentInputBinding`, so this component is
   *  testable without standing up a router. */
  readonly symbol = input.required<string>();

  protected readonly trades = inject(TradesStore);
  private readonly preferences = inject(PreferencesStore);
  private readonly now = inject(CLOCK);
  private readonly titles = inject(RouteTitleService);
  static readonly TABLE_ID = 'ticker-trades';
  protected readonly sort = signal<SortSpec | null>(null);
  protected setSort(next: SortSpec): void { this.sort.set(next); }
  private readonly perPageState = tablePerPage(TickerDetail.TABLE_ID);
  protected readonly perPage = this.perPageState.value;
  protected onPerPage(value: number): void { this.perPageState.set(value); }
  protected readonly sortedTrades = computed(() => { const sort = this.sort(); const rows = [...this.trades.rows()]; if (!sort) return rows; const dir = sort.direction === 'asc' ? 1 : -1; return rows.sort((a, b) => { const left=(a as unknown as Record<string, unknown>)[sort.key]; const right=(b as unknown as Record<string, unknown>)[sort.key]; if(left == null) return 1; if(right == null) return -1; return left < right ? -dir : left > right ? dir : 0; }); });
  protected readonly tradesPage = createClientPage(() => this.sortedTrades(), () => this.perPage());
  protected readonly chart = inject(ChartStore);

  private readonly tradeChart = viewChild(TradeChart);
  /** v255 §4: the toggles are the layers this payload can draw. */
  protected readonly layers = computed(() => this.tradeChart()?.availableLayers() ?? []);
  protected readonly ranges = CHART_RANGES;
  protected readonly range = computed(() => rangeKeyFor(this.chart.window()));

  protected setRange(key: string): void {
    this.chart.setWindow(windowFor(key));
  }

  /** v255 §4: the fullscreen copy of this chart; a second TradeChart, so the
   *  page chart keeps its pan and zoom (Handoff 12). */
  protected readonly fullscreen = signal(false);
  /** No range pills in fullscreen: a range reloads ChartStore and would refit
   *  the page chart behind the dialog. */
  protected readonly noRanges: readonly ChartRange[] = [];

  /** v79: a scaled-out position arrives from /api/v1/trades as one row per
   *  realized leg, and every leg carries the same plan id -- so the id alone
   *  is not unique and the table's trackBy would collapse the two rows into
   *  one. Same key Trades and the Dashboard use. */
  protected readonly rowKey = (row: TradeRow) => `${row.id}:${row.leg_index}`;

  protected readonly emptyState: EmptyState = {
    title: 'No trades on this ticker',
    reason: 'A trade appears here once a scan posts a plan for this ticker.',
  };

  private readonly tickerCell =
    viewChild.required<TemplateRef<RowContext<TradeRow>>>('tickerCell');
  private readonly pnlCell =
    viewChild.required<TemplateRef<RowContext<TradeRow>>>('pnlCell');

  /** Six columns and no picker: the picker persists per table id, and giving
   *  this one the Trades id would let a change here silently rearrange the
   *  Trades list. */
  protected readonly visible = ['ticker', 'status', 'entry', 'now', 'pnl_pct', 'held'];

  /** v179 §3.1: ticker and P&L, then status and held on a phone. Entry and
   *  now move to the row drawer. Ticker's plain value names that drawer. */
  protected readonly columns = computed<ColumnDef<TradeRow>[]>(() => [
    { key: 'ticker', header: 'Ticker', value: (row) => row.ticker, cell: this.tickerCell(), compact: { line: 1, order: 1 } },
    { key: 'status', header: 'Status', value: (row) => row.status, compact: { line: 2, order: 1 } },
    { key: 'entry', header: 'Entry', value: (row) => num(row.entry), numeric: true },
    { key: 'now', header: 'Now', value: (row) => num(row.current_price), numeric: true },
    { key: 'pnl_pct', header: 'P&L %', numeric: true, cell: this.pnlCell(), compact: { line: 1, order: 2 } },
    { key: 'held', header: 'Held', value: (row) => held(row.closed_at ? row.held_hours : elapsedHours(row.opened_at, this.now())), numeric: true, sortable: true, compact: { line: 2, order: 2 } },
  ]);

  protected readonly tradeLink = (row: TradeRow): DetailLink => ({
    commands: ['/trades', row.id],
    label: 'Open full trade →',
  });

  /** From the rows on screen, because there is no ticker summary endpoint
   *  and inventing one for two numbers would be the wrong trade. Both are
   *  therefore counts within the cap, which is why the panel links out. */
  protected readonly openCount = computed(
    () => this.trades.rows().filter((row) => row.status === 'open').length,
  );
  protected readonly closedCount = computed(
    () => this.trades.rows().filter((row) => row.status !== 'open').length,
  );

  constructor() {
    // Both stores follow the route parameter. An effect rather than a
    // constructor call because the symbol can change without the component
    // being recreated -- navigating from one ticker to another reuses it.
    effect(() => {
      this.trades.setQuery({
        ticker: this.symbol(),
        sort: '-opened_at',
        page: 1,
        per_page: TICKER_TRADES_CAP,
      });
    });

    // No trade id: this is the symbol's own chart, and picking one trade's
    // levels to draw would be a claim that plan is the interesting one.
    effect(() => this.chart.setTarget(this.symbol()));

    // v195: the breadcrumb's detail segment (Monitor / Watchlist / NVDA).
    // From an effect, never the constructor body: the router writes the
    // title after it activates the route. Reading detail() as well puts the
    // symbol back if a title update cleared it while this page is open.
    effect(() => {
      const crumb = detailCrumb(this.symbol(), null);
      this.titles.detail();
      untracked(() => this.titles.setDetail(crumb));
    });
  }

  // The P&L cell units its own percentage -- see trades.ts's fmtPct note.
  protected fmtPct = pct;

  protected pnlClass(value: number | null): string {
    if (value === null) return '';
    if (value > 0) return 'pos';
    if (value < 0) return 'neg';
    return '';
  }
}
