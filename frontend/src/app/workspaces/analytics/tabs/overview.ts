import { NgTemplateOutlet } from '@angular/common';
import {
  ChangeDetectionStrategy, Component, ElementRef, Injector, afterNextRender, computed, inject, linkedSignal, signal, untracked,
} from '@angular/core';
import { RouterLink } from '@angular/router';

import { AnalyticsPerformance, AnalyticsUnit, DailyRDay, RHistogramBin } from '../../../api/models';
import { ConnectionStore } from '../../../stores/connection.store';
import { AnalyticsStore, RELOCATED_METRICS, requestAsOfText } from '../../../stores/analytics.store';
import { Async } from '../../../ui/async';
import { BarList } from '../../../ui/bar-list';
import { EMPTY_SCOPE_TEXT } from '../../../ui/chart/aggregate-caption';
import { ChartFullscreen } from '../../../ui/chart/chart-fullscreen';
import { ChartToolbar } from '../../../ui/chart/chart-toolbar';
import { TimeScaleSync } from '../../../ui/chart/time-scale-sync';
import { TimeSeries, TimeSeriesFormat, TimeSeriesPoint } from '../../../ui/chart/time-series';
import { ColumnDef } from '../../../ui/data-table/data-table.types';
import { DataTable } from '../../../ui/data-table/data-table';
import { HEATMAP_CAPTION, dailyRHeader } from '../../../ui/daily-r-grid';
import { DailyRDayPanel } from '../../../ui/daily-r-day-panel';
import { DailyRHeatmap } from '../../../ui/daily-r-heatmap';
import { EmptyStateComponent } from '../../../ui/empty-state';
import { ABSENT, fixed, money, num, pct as pctText, rMultiple, share, signed } from '../../../ui/format';
import { Histogram } from '../../../ui/histogram';
import { IncompleteNote } from '../../../ui/incomplete-note';
import { MarketValue } from '../../../ui/market-value';
import { PnlBasis } from '../../../ui/pnl-basis';
import { Spinner } from '../../../ui/spinner';
import { Panel } from '../../../ui/layout';
import { PanelHeader } from '../../../ui/panel-header';
import { PanelError } from '../../../ui/panel-error';
import { ShareBar, ShareSegment } from '../../../ui/share-bar';
import { StatStrip } from '../../../ui/stat-strip';
import { PERFORMANCE_CAVEAT, StatTile } from '../../../ui/stat-tile';
import { alwaysMoney, inUnit, unitLabel } from '../../../ui/unit-format';
import { binLabel, isLossBin, rDistribution } from './r-distribution';
import { equityHeader, fullscreenPairHeights, maxDrawdownFigures } from './equity-header';
import { VarianceBandPanel } from './variance-band-panel';

/* v194 B8 -- the Risk page shows a Sharpe and a max drawdown over every
 * closed trade; these follow the selected range. The label names the basis,
 * the hint the definition. */
export const ANALYTICS_SHARPE_LABEL = 'Sharpe · annualised, selected range';
export const ANALYTICS_DRAWDOWN_LABEL = 'Max drawdown · cumulative R, selected range';
export const ANALYTICS_SHARPE_ABOUT =
  'Annualised, from the realised returns of closed trades in the selected range and filters. '
  + "Not the Risk page's Sharpe, which is per-trade R over every closed trade and not annualised. "
  + 'N is the sample it was computed from. ' + PERFORMANCE_CAVEAT;
export const ANALYTICS_DRAWDOWN_ABOUT =
  'Largest peak-to-trough fall of the cumulative R curve in the selected range and filters; '
  + 'the amount under it is the largest fall of cumulative realised P&L in the account currency. '
  + 'Risk shows the same measure over every closed trade. N is the number of equity-curve points '
  + 'it was computed from. ' + PERFORMANCE_CAVEAT;

/** v194 A4: Analytics counts plans (`closed_only`), unlike the Dashboard. */
export const ANALYTICS_WIN_RATE_ABOUT =
  'Wins ÷ (wins + losses) over closed plans in the selected range and filters: Analytics counts plans, '
  + 'so a plan that scaled out counts once. N is the number of decided plans. Read it with ExpR beside '
  + `it. ${PERFORMANCE_CAVEAT}`;

/** v195 §5.2: every performance KPI states its basis in its About hint
 *  (v194's caveat sentence), beside a one-line definition. The drawdown and
 *  Sharpe tiles already carry theirs (V194-11b). */
export const ANALYTICS_EXPR_ABOUT =
  'Mean R per closed trade in the selected range; N is the closed trades it averages. ' + PERFORMANCE_CAVEAT;
export const ANALYTICS_TOTAL_R_ABOUT =
  'Cumulative R over every closed trade in the selected range, in close order; N is the trades on the curve. '
  + PERFORMANCE_CAVEAT;
export const ANALYTICS_PROFIT_FACTOR_ABOUT =
  'Gross realised win ÷ gross realised loss over the selected range; N is the scoped closed trades. '
  + PERFORMANCE_CAVEAT;

/** One KPI tile's resolved, pre-formatted content -- `StatTile` never formats. */
interface KpiTile {
  label: string;
  value: string | null;
  money: string | null;
  sample: number | null;
  trend: readonly number[] | null;
  hint?: string;
  about?: string;
}

/** One relocated metric, resolved against the payload for the Outcome
 *  panel's `<dl>` and its Table view -- see `relocatedRows`' own comment for
 *  why `missing` and a real `null` are two different renders. */
interface RelocatedRow {
  key: string;
  label: string;
  text: string;
  missing: boolean;
}

interface MonthRow {
  month: string;
  return_pct: number | null;
  pnl?: number;
  n: number;
}
interface OutcomeTableRow {
  metric: string;
  value: string;
}

/** v189 D6: the win-rate tile's hint -- the label basis date and the closes
 *  the rate leaves out. Undefined when the server sends neither (an older
 *  payload), so the tile renders exactly as before. */
export function winRateHint(
  performance: Pick<AnalyticsPerformance, 'scratch_n' | 'unscored_n' | 'label_basis_since'> | null,
): string | undefined {
  if (!performance) return undefined;
  const { scratch_n: scratch, unscored_n: unscored, label_basis_since: since } = performance;
  const counts = scratch === undefined && unscored === undefined
    ? null : `Not in the rate: ${scratch ?? 0} scratch, ${unscored ?? 0} unscored.`;
  const basis = since ? `Scaled-out trades are labelled by net R from ${since}; earlier ones by TP1 touch.` : null;
  const parts = [basis, counts].filter((part): part is string => part !== null);
  return parts.length ? parts.join(' ') : undefined;
}

/** Handoff 8: why the header's three figures are not one figure converted. */
export const EQUITY_DRAWDOWN_ABOUT =
  'Max DD is the largest fall below the running high: in R, in account money, and as a percent of the balance '
  + 'at the start of the range. A trade risks about 2% of the balance when it is sized, so the three differ by '
  + 'fills, smaller capped sizes and balance drift. N is the closed trades on the curve.';

/** v246 §A3: the equity axis reads in the unit the scope bar selects. */
const EQUITY_FORMAT: Record<AnalyticsUnit, TimeSeriesFormat> = { r: 'r', pct: 'pct', money: 'price' };

/** The drawdown canvas's name: its values are R whatever the unit toggle says. */
export const DRAWDOWN_CHART_LABEL = 'Drawdown below the running high, in R';

const NO_DAYS: readonly DailyRDay[] = [];

/** v94 Overview: one scoped read of the book, not another source of truth. */
@Component({
  selector: 'sb-overview-tab',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    Panel, PanelHeader, PanelError, EmptyStateComponent, StatTile, StatStrip, TimeSeries,
    ShareBar, Histogram, BarList, DataTable, RouterLink, VarianceBandPanel,
    IncompleteNote, MarketValue, NgTemplateOutlet, PnlBasis, Spinner, Async,
    ChartFullscreen, ChartToolbar, DailyRHeatmap, DailyRDayPanel,
  ],
  host: { '(window:resize)': 'measure()' },
  template: `
    <ng-template #asOf let-meta>
      @if (meta) {
        <div class="as-of">
          @if (meta.source === 'snapshot') {
            <sb-market-value kind="snapshot" [asOf]="null" [computedAt]="meta.computed_at"
              [staleInputs]="meta.stale_inputs" [refreshing]="meta.refreshing" [error]="meta.error" />
          } @else {
            <span class="req-as-of">{{ requestAsOf(meta) }}</span>
            @if (meta.refreshing) { <sb-spinner label="Refreshing" /> }
          }
          <sb-incomplete-note [missing]="meta.missing_count" />
        </div>
      }
    </ng-template>

    @if (store.performance() === null && !store.performanceError()) {
      <sb-async class="pending" [loading]="true" shape="tiles" emptyReason="no-data-yet" emptyTitle="Loading" emptyWhen="This panel fills in as soon as its data loads." />
    } @else {
      <sb-stat-strip class="kpis">@for (tile of kpiTiles(); track tile.label) {
        <sb-stat-tile [label]="tile.label" [value]="tile.value" [secondary]="tile.money"
          [sample]="tile.sample" [trend]="tile.trend" [hint]="tile.hint" [about]="tile.about" />
      }</sb-stat-strip>
    }

    <div class="panels">
      <sb-panel class="equity-panel">
        <sb-panel-header title="Equity" [n]="store.scopeN()" [total]="equityMoney()" [hint]="equityHint()" />
        <ng-container *ngTemplateOutlet="asOf; context: { $implicit: store.equityCurveMeta() }" />
        <p class="basis-line"><sb-pnl-basis /></p>
        @if (store.equityCurveError(); as error) {
          <sb-panel-error [message]="error" (retry)="store.reload('equityCurve')" />
        } @else if (store.equityCurve() === null) {
          <sb-async class="pending" shape="figure" [loading]="true" [emptyTitle]="emptyScopeText" [emptyWhen]="emptyScopeReason" emptyReason="measured-zero" />
        } @else if (!points().length) {
          <sb-empty-state [title]="emptyScopeText" kind="measured-zero" [reason]="emptyScopeReason" />
        } @else {
          <div class="equity-bar">
            <div class="equity-head" [class.thin]="header().smallN">
              <p class="figures num">{{ header().text }}</p>
              @if (header().weakNote; as note) { <p class="weak-note">{{ note }}</p> }
            </div>
            <sb-chart-toolbar (fullscreen)="fullscreen.set(true)" />
          </div>
          <sb-time-series kind="area" [points]="equityPoints()" [valueFormat]="equityFormat()" [height]="200"
            [label]="equityLabel()" [sync]="timeSync" [haloLast]="true" />
          <div class="pane-head"><h4 class="pane-label">Drawdown</h4></div>
          <sb-time-series kind="baseline" [points]="drawdownPoints()" valueFormat="r" [height]="120"
            [label]="drawdownLabel" [sync]="timeSync" />
        }
        <sb-chart-fullscreen [(open)]="fullscreen" label="Equity and drawdown">
          <ng-template>
            <sb-chart-toolbar (fullscreen)="fullscreen.set(false)" />
            <div class="fs-pair">
              @if (points().length) {
                <div class="equity-head" [class.thin]="header().smallN">
                  <p class="figures num">{{ header().text }}</p>
                  @if (header().weakNote; as note) { <p class="weak-note">{{ note }}</p> }
                </div>
                <sb-time-series kind="area" [points]="equityPoints()" [valueFormat]="equityFormat()"
                  [height]="fsHeights().equity" [label]="equityLabel()" [sync]="fsSync" />
                <div class="pane-head"><h4 class="pane-label">Drawdown</h4></div>
                <sb-time-series kind="baseline" [points]="drawdownPoints()" valueFormat="r"
                  [height]="fsHeights().drawdown" [label]="drawdownLabel" [sync]="fsSync" />
              } @else {
                <sb-empty-state [title]="emptyScopeText" kind="measured-zero" [reason]="emptyScopeReason" />
              }
            </div>
          </ng-template>
        </sb-chart-fullscreen>
        <p class="benchmark-link-row">
          <a class="sb-hit benchmark-link" routerLink="/insights/analytics" [queryParams]="{ tab: 'benchmark' }">Compare with indexes → Benchmark tab</a>
        </p>
      </sb-panel>

      <sb-panel>
        <sb-panel-header title="Outcome" [n]="store.scopeN()" [tableable]="true" [(tableOpen)]="outcomeTableOpen"
          [hint]="outcomeHint" />
        <ng-container *ngTemplateOutlet="asOf; context: { $implicit: store.performanceMeta() }" />
        @if (store.performanceError(); as error) {
          <sb-panel-error [message]="error" (retry)="store.reload('performance')" />
        } @else if (store.performance() === null) {
          <sb-async class="pending" [loading]="true" shape="panel" emptyReason="no-data-yet" emptyTitle="Loading" emptyWhen="This panel fills in as soon as its data loads." />
        } @else {
          <sb-share-bar label="Outcome" [segments]="outcomeSegments()" />
          <dl class="pairs">
            <div><dt>Avg win</dt><dd>{{ avgWin() }}</dd></div>
            <div><dt>Avg loss</dt><dd>{{ avgLoss() }}</dd></div>
            <div><dt>Payoff</dt><dd>{{ payoff() }}</dd></div>
            <div><dt>Streaks</dt><dd>{{ streaksText() }}</dd></div>
            @for (row of relocatedRows(); track row.key) {
              <div [class.missing]="row.missing"><dt>{{ row.label }}</dt><dd>{{ row.text }}</dd></div>
            }
          </dl>
          @if (outcomeTableOpen()) {
            <sb-data-table [rows]="outcomeTableRows()" [columns]="outcomeColumns" [visible]="outcomeVisible" [rowKey]="outcomeRowKey" clientPaging="analytics-outcomes" />
          }
        }
      </sb-panel>

      <sb-panel class="r-panel">
        <sb-panel-header title="R distribution" [n]="store.scopeN()" [tableable]="rDist() !== null" [(tableOpen)]="rTableOpen"
          [hint]="rDistributionHint" />
        @if (store.rHistogramError(); as error) {
          <sb-panel-error [message]="error" (retry)="store.reload('rHistogram')" />
        } @else if (store.rHistogram() === null) {
          <sb-async class="pending" shape="figure" [loading]="true" [emptyTitle]="emptyScopeText" [emptyWhen]="emptyScopeReason" emptyReason="measured-zero" />
        } @else if (rDist(); as dist) {
          <p class="chart-caption" [class.thin]="dist.smallN">
            <span class="num">{{ dist.caption }}</span>
            @if (dist.exTop; as exTop) { <span class="ex-top num">{{ exTop }}</span> }
          </p>
          <div class="r-chart" role="group" [attr.aria-label]="dist.summary">
            <sb-histogram [bins]="dist.bins" [isNegative]="isLossBin" [markers]="dist.markers" [showCounts]="true" />
            <table class="sr-only">
              <caption>{{ dist.summary }}</caption>
              <thead><tr><th scope="col">R range</th><th scope="col">Trades</th></tr></thead>
              <tbody>
                @for (bin of dist.bins; track bin.label) {
                  <tr><th scope="row">{{ bin.label }}</th><td>{{ bin.count }}</td></tr>
                }
              </tbody>
            </table>
          </div>
          @if (rTableOpen()) {
            <sb-data-table [rows]="rRows()" [columns]="rColumns" [visible]="rVisible" [rowKey]="rRowKey" clientPaging="analytics-r-buckets" />
          }
        } @else {
          <sb-empty-state [title]="emptyScopeText" kind="measured-zero" [reason]="emptyScopeReason" />
        }
      </sb-panel>

      <sb-panel>
        <sb-panel-header title="By month" [n]="store.scopeN()" [tableable]="true" [(tableOpen)]="monthTableOpen"
          [hint]="monthHint" />
        @if (store.performance() === null && !store.performanceError()) {
          <sb-async class="pending" [loading]="true" shape="panel" emptyReason="no-data-yet" emptyTitle="Loading" emptyWhen="This panel fills in as soon as its data loads." />
        } @else {
          <sb-bar-list [rows]="monthBars()" mode="signed" [format]="monthFormat" />
        }
        @if (monthTableOpen()) {
          <sb-data-table [rows]="monthRows()" [columns]="monthColumns" [visible]="monthVisible" [rowKey]="monthRowKey" clientPaging="analytics-months" />
        }
        <a class="sb-hit" routerLink="/calendar">Open the calendar</a>
      </sb-panel>
      <sb-panel class="wide daily-panel">
        <sb-panel-header title="Daily R" [hint]="dailyHint" />
        @if (store.dailyRError(); as error) {
          <sb-panel-error [message]="error" (retry)="store.reload('dailyR')" />
        } @else if (store.dailyR(); as daily) {
          @if (dailyHeader(); as head) {
            <p class="chart-caption" [class.thin]="head.smallN">
              <span class="num">{{ head.caption }}</span>
              <span class="ex-top">{{ heatmapCaption }}</span>
            </p>
            <sb-daily-r-heatmap [days]="daily.days" [closingDays]="daily.closing_days" [label]="head.summary"
              (daySelected)="openDayPanel($event)" />
          } @else {
            <sb-empty-state [title]="emptyScopeText" kind="measured-zero" [reason]="emptyScopeReason" />
          }
        } @else {
          <sb-async class="pending" shape="figure" [loading]="true" [emptyTitle]="emptyScopeText" [emptyWhen]="emptyScopeReason" emptyReason="measured-zero" />
        }
        <sb-daily-r-day-panel [day]="openDay()" (closed)="closeDayPanel()" />
      </sb-panel>
      <sb-variance-band-panel class="wide" />
    </div>
  `,
  styleUrl: './overview.component.scss',
})
export class OverviewTab {
  readonly store = inject(AnalyticsStore);
  private readonly connection = inject(ConnectionStore);

  protected readonly requestAsOf = requestAsOfText;

  protected readonly unitLabelText = computed(() => unitLabel(this.store.unit(), this.connection.currency()));

  /* v194 A4: each hint states the basis of the figure it explains. */
  protected readonly equityHint = computed(() =>
    `Cumulative ${this.unitLabelText()} per closed trade, ordered by close date: one point per closing day, `
    + `at the day's last close. A day with no closes is not a flat day: the axis steps from one closing day `
    + `to the next. ${EQUITY_DRAWDOWN_ABOUT} ${PERFORMANCE_CAVEAT}`);
  /** The bar reads `relocated.wins/losses` = `get_stats(all_raw)`: the whole
   *  main-ledger book, legs expanded, scope ignored (A4 audit, partner call:
   *  say so rather than change the figure). */
  protected readonly outcomeHint =
    'Win = TP1 touched. Average win and loss are means of the R-multiples on each side. '
    + 'The wins/losses bar covers the whole book (main ledger), counts each realised leg as a trade '
    + 'and ignores the scope and filters; the N beside the title and the Win rate tile count scoped '
    + `plans. ${PERFORMANCE_CAVEAT}`;
  protected readonly rDistributionHint =
    "Every closed trade's realised R in half-R bins; the two outer bins are open. The shape is the finding: a "
    + 'cluster of small losses with a tail of larger wins is a different book from a symmetric one. The mean '
    + `without the top trade shows how much one winner carries. ${PERFORMANCE_CAVEAT}`;
  /** The month rows are a compounded % return (`calendar_returns`), so they
   *  read in percent whatever the R/%/money toggle says. */
  protected readonly monthHint =
    "Realised return per calendar month of close, as a percent of the balance at the month's start, "
    + `over the scoped book. The day grid lives on the Calendar workspace. ${PERFORMANCE_CAVEAT}`;
  protected readonly monthFormat = (value: number) => pctText(value);

  readonly points = computed(() => this.store.equityCurve()?.points ?? []);

  readonly equityMoney = computed(() => {
    const last = this.points().at(-1);
    return last ? money(last.cum_pnl, this.connection.currency()) : null;
  });

  /** One linked pair per tab: scrolling either chart moves the other (V246-14). */
  protected readonly timeSync = new TimeScaleSync();
  protected readonly drawdownLabel = DRAWDOWN_CHART_LABEL;
  /** v255 §4: a second pair, so the page pair keeps its pan and zoom. Its
   *  labels are the page's: the draw key is spent and the copies appear at
   *  once (Handoff 10). */
  protected readonly fullscreen = signal(false);
  protected readonly fsSync = new TimeScaleSync();
  private readonly windowHeight = signal(window.innerHeight);
  protected readonly fsHeights = computed(() => fullscreenPairHeights(this.windowHeight()));
  protected measure(): void {
    this.windowHeight.set(window.innerHeight);
  }

  readonly equityPoints = computed<TimeSeriesPoint[]>(() => {
    const unit = this.store.unit();
    return this.points().map((p) => ({
      time: p.date,
      value: unit === 'money' ? p.cum_pnl : unit === 'pct' ? (p.cum_pct ?? 0) : p.cum_r,
    }));
  });
  readonly equityFormat = computed<TimeSeriesFormat>(() => EQUITY_FORMAT[this.store.unit()]);
  protected readonly emptyScopeText = EMPTY_SCOPE_TEXT;
  protected readonly emptyScopeReason = 'Figures appear here once a trade in this scope closes.';
  /** v255 §2.1: the line over the pair. The ledger is the payload's own, so
   *  it never names a scope whose figures have not arrived. */
  protected readonly header = computed(() => {
    const curve = this.store.equityCurve();
    const streak = this.store.performance()?.streaks?.worst_loss_streak;
    return equityHeader(this.points(), typeof streak === 'number' ? streak : null,
      curve?.scope.ledger ?? 'main', curve?.points_n ?? 0, this.connection.currency());
  });
  /** The head before the first comma keys the draw-in (V257-0): keep it fixed. */
  protected readonly equityLabel = computed(() =>
    `${this.header().summary}, cumulative ${this.unitLabelText()} per closed trade`);

  /** Below the running high, so never positive; a zero stays `0`, not `-0`. */
  readonly drawdownPoints = computed<TimeSeriesPoint[]>(() =>
    this.points().map((p) => ({ time: p.date, value: p.drawdown_r === 0 ? 0 : -p.drawdown_r })));

  /** Largest fall of cumulative realised P&L in the scope: the Max drawdown
   *  tile's money line. */
  private readonly maxDrawdownMoney = computed(() => maxDrawdownFigures(this.points())?.money ?? null);

  /** Last 30 `cum_r` deltas, not cumulative values -- a sparkline of the
   *  running total would just look like the equity chart it sits beside. */
  private readonly totalRTrend = computed<readonly number[] | null>(() => {
    const points = this.points();
    if (points.length < 2) return null;
    const deltas = points.slice(1).map((p, i) => p.cum_r - points[i].cum_r);
    const last30 = deltas.slice(-30);
    return last30.length ? last30 : null;
  });

  private readonly winRateTrend = computed<readonly number[] | null>(() => {
    const last30 = (this.store.performance()?.rolling_wr ?? []).slice(-30).map((row) => row.win_rate);
    return last30.length ? last30 : null;
  });

  readonly kpiTiles = computed<KpiTile[]>(() => {
    const performance = this.store.performance();
    const derived = performance?.derived ?? null;
    const points = this.points();
    const last = points.at(-1) ?? null;
    const equityCurve = this.store.equityCurve();
    const currency = this.connection.currency();
    const unit = this.store.unit();

    const tile = (
      label: string,
      r: number | null,
      pct: number | null,
      moneyValue: number | null,
      sample: number | null,
      trend: readonly number[] | null = null,
      hint?: string,
    ): KpiTile => ({
      label,
      value: inUnit({ r, pct, money: moneyValue }, unit, currency),
      money: alwaysMoney({ r, pct, money: moneyValue }, currency),
      sample,
      trend,
      hint,
    });

    // Win rate, profit factor and Sharpe are unitless (or already a fixed
    // percentage) — they have no R-multiple or money reading at all, so
    // routing them through the R/%/$ control-bar toggle produced nonsense
    // like "+3.50R" and "+3.50 €" for a profit factor. This helper renders
    // them the same way regardless of the selected unit, with no secondary
    // money line, per `AnalyticsDerivedMetrics.profit_factor`'s own doc
    // comment ("unitless like sharpe_ann/sortino_ann").
    const fixedTile = (
      label: string,
      formattedValue: string | null,
      sample: number | null,
      trend: readonly number[] | null = null,
      hint?: string,
    ): KpiTile => ({ label, value: formattedValue, money: null, sample, trend, hint });

    const expectancyN = performance?.expectancy_n ?? null;
    const expectancyMoney = last && expectancyN ? last.cum_pnl / expectancyN : null;

    const drawdownR = points.length ? Math.max(...points.map((p) => p.drawdown_r)) : null;
    const drawdownMoney = this.maxDrawdownMoney();

    const profitFactor = derived?.profit_factor ?? null;
    const sharpe = derived?.sharpe_ann ?? null;
    const winRate = performance?.win_rate ?? null;

    return [
      // v195 §5.2: a performance strip leads with expectancy, win rate after
      // it, never in the lead slot. Each carries its N and its basis.
      { ...tile('ExpR', performance?.expectancy_r ?? null, null, expectancyMoney, expectancyN),
        about: ANALYTICS_EXPR_ABOUT },
      { ...fixedTile('Win rate', share(winRate, 2), performance?.win_rate_n ?? null, this.winRateTrend(),
        winRateHint(performance ?? null)),
        about: ANALYTICS_WIN_RATE_ABOUT },
      { ...tile('Total R', last?.cum_r ?? null, derived?.total_return_pct ?? null, last?.cum_pnl ?? null,
        equityCurve?.points_n ?? null, this.totalRTrend()), about: ANALYTICS_TOTAL_R_ABOUT },
      { ...fixedTile('Profit factor', num(profitFactor, 2), this.store.scopeN(), null,
        'Gross realised win ÷ gross realised loss.'), about: ANALYTICS_PROFIT_FACTOR_ABOUT },
      // Negated: a drawdown is a loss, and an unsigned magnitude rendered
      // "+120.66R" -- the same sign as a gain, in the same row as Total R.
      {
        ...tile(ANALYTICS_DRAWDOWN_LABEL, drawdownR === null ? null : -drawdownR, null,
          drawdownMoney === null ? null : -drawdownMoney, equityCurve?.points_n ?? null),
        about: ANALYTICS_DRAWDOWN_ABOUT,
      },
      { ...fixedTile(ANALYTICS_SHARPE_LABEL, signed(sharpe, 2), this.store.scopeN()), about: ANALYTICS_SHARPE_ABOUT },
    ];
  });

  readonly outcomeSegments = computed<ShareSegment[]>(() => {
    const relocated = (this.store.performance()?.relocated ?? {}) as Record<string, unknown>;
    if (!('wins' in relocated) && !('losses' in relocated)) return [];
    const wins = typeof relocated['wins'] === 'number' ? relocated['wins'] : 0;
    const losses = typeof relocated['losses'] === 'number' ? relocated['losses'] : 0;
    return [{ label: 'Wins', count: wins, tone: 'pos' }, { label: 'Losses', count: losses, tone: 'neg' }];
  });

  readonly avgWin = computed(() => rMultiple(this.store.performance()?.derived?.avg_win_r ?? null));
  readonly avgLoss = computed(() => rMultiple(this.store.performance()?.derived?.avg_loss_r ?? null));
  readonly payoff = computed(() => num(this.store.performance()?.derived?.payoff_r ?? null, 2));
  readonly streaksText = computed(() => {
    const streaks = this.store.performance()?.streaks;
    if (!streaks) return ABSENT;
    return `Best win ${streaks.best_win_streak} · Worst loss ${streaks.worst_loss_streak}`;
  });

  /**
   * `RELOCATED_METRICS` resolved against the payload -- driving the render
   * off that one array (rather than six hand-written template lines) is
   * what makes a lost metric a visible defect instead of a card that
   * quietly stops appearing (the store's own rationale for the constant).
   *
   * A key **absent** from `relocated` is flagged `missing` -- the API
   * stopped sending it, spec 3's relocation promise broken. A key present
   * with value `null` is a real answer ("no data yet") and renders as an
   * ordinary em dash, not a flag. Returns `[]` before the first response
   * lands, so a still-loading tab does not flash six false "missing" rows.
   */
  readonly relocatedRows = computed<RelocatedRow[]>(() => {
    const performance = this.store.performance();
    if (!performance) return [];
    const relocated = performance.relocated as Record<string, unknown>;
    return RELOCATED_METRICS.map((metric) => {
      const present = metric.key in relocated;
      const raw = present ? relocated[metric.key] : undefined;
      const value = typeof raw === 'number' ? raw : null;
      const text = !present ? 'missing' : value === null ? ABSENT : `${fixed(value, metric.decimals)}${metric.unit}`;
      return { key: metric.key, label: metric.label, text, missing: !present };
    });
  });

  /** v255 §2.2: null while loading and for an empty scope. */
  protected readonly rDist = computed(() => {
    const histogram = this.store.rHistogram();
    return rDistribution(histogram, histogram?.scope.ledger ?? 'main');
  });
  protected readonly isLossBin = isLossBin;
  /** v255 §2.3: null while loading and for an empty scope. */
  protected readonly dailyHeader = computed(() => dailyRHeader(this.store.dailyR()));
  protected readonly heatmapCaption = HEATMAP_CAPTION;
  protected readonly dailyHint =
    'The summed R of the trades closed on each day (UTC date), over the scoped book. For review: one day says '
    + `little about the next. ${PERFORMANCE_CAVEAT}`;
  private readonly hostElement = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly injector = inject(Injector);
  /** v255 §2.3: the day whose panel is open. Forgotten as soon as the days on
   *  screen no longer hold it, so a later answer cannot reopen it. */
  private readonly openDate = linkedSignal<readonly DailyRDay[], string | null>({
    source: () => (this.store.dailyRError() ? NO_DAYS : this.store.dailyR()?.days ?? NO_DAYS),
    computation: (days, previous) => (days.some((d) => d.date === previous?.value) ? previous!.value : null),
  });
  protected readonly openDay = computed(() => {
    const date = this.openDate();
    return this.store.dailyR()?.days.find((d) => d.date === date) ?? null;
  });
  /** Where the focus goes back to; outlives `openDate`. */
  private openedFrom = '';

  protected openDayPanel(day: DailyRDay): void {
    this.openedFrom = day.date;
    this.openDate.set(day.date);
  }

  /** After the render that closes the drawer: its focus trap restores whatever
   *  had the focus when it was built, which may be the dialog itself. */
  protected closeDayPanel(): void {
    untracked(() => {
      this.openDate.set(null);
      afterNextRender(() => this.focusDay(this.openedFrom), { injector: this.injector });
    });
  }

  private focusDay(date: string): void {
    const days = [...this.hostElement.nativeElement.querySelectorAll<HTMLButtonElement>('.daily-panel button.day')];
    (days.find((b) => b.dataset['date'] === date) ?? days.find((b) => b.tabIndex === 0))?.focus();
  }

  readonly monthBars = computed(() => (this.store.performance()?.calendar ?? [])
    .map((m) => ({ label: m.month, value: m.return_pct, n: m.n })));

  /* -- Table views -- one signal per panel, local like the Gallery's
   * segmented-control pattern (`gallery.ts`'s `segmentValue`/`rangeValue`);
   * `store.tableOpen`/`setTableOpen` exist for cross-navigation persistence
   * but no tab reads them back yet, and this task's spec doesn't exercise
   * that round-trip, so this stays local rather than guessing at a
   * persistence contract nothing else has adopted. */
  protected readonly rTableOpen = signal(false);
  protected readonly monthTableOpen = signal(false);
  protected readonly outcomeTableOpen = signal(false);

  protected readonly rRows = computed<RHistogramBin[]>(() => this.store.rHistogram()?.bins ?? []);
  protected readonly rColumns: ColumnDef<RHistogramBin>[] = [
    { key: 'range', header: 'R range', value: (row) => binLabel(row) },
    { key: 'count', header: 'Count', numeric: true, value: (row) => row.n },
  ];
  protected readonly rVisible = ['range', 'count'];
  protected readonly rRowKey = (row: RHistogramBin) => binLabel(row);

  protected readonly monthRows = computed<MonthRow[]>(() => this.store.performance()?.calendar ?? []);
  protected readonly monthColumns: ColumnDef<MonthRow>[] = [
    { key: 'month', header: 'Month', value: (row) => row.month },
    { key: 'return_pct', header: 'Return', numeric: true, value: (row) => pctText(row.return_pct) },
    { key: 'pnl', header: 'P&L', numeric: true, value: (row) => money(row.pnl ?? null, this.connection.currency()) },
    { key: 'n', header: 'N', numeric: true, value: (row) => row.n },
  ];
  protected readonly monthVisible = ['month', 'return_pct', 'pnl', 'n'];
  protected readonly monthRowKey = (row: MonthRow) => row.month;

  protected readonly outcomeTableRows = computed<OutcomeTableRow[]>(() => [
    { metric: 'Avg win', value: this.avgWin() },
    { metric: 'Avg loss', value: this.avgLoss() },
    { metric: 'Payoff', value: this.payoff() },
    { metric: 'Streaks', value: this.streaksText() },
    ...this.relocatedRows().map((row) => ({ metric: row.label, value: row.text })),
  ]);
  protected readonly outcomeColumns: ColumnDef<OutcomeTableRow>[] = [
    { key: 'metric', header: 'Metric', value: (row) => row.metric },
    { key: 'value', header: 'Value', value: (row) => row.value },
  ];
  protected readonly outcomeVisible = ['metric', 'value'];
  protected readonly outcomeRowKey = (row: OutcomeTableRow) => row.metric;
}
