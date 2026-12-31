import { fixed } from '../../../ui/format';
import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { LiveLossRow } from '../../../api/models';
import { AnalyticsStore, DriftRow } from '../../../stores/analytics.store';
import { Async } from '../../../ui/async';
import { DataTable } from '../../../ui/data-table/data-table';
import { EmptyState } from '../../../ui/data-table/data-table.types';
import { Histogram } from '../../../ui/histogram';
import { Panel } from '../../../ui/layout';
import { LineChart, LineChartSeries } from '../../../ui/line-chart';
import { PanelHeader } from '../../../ui/panel-header';
import { MultiplePane, SmallMultiples } from '../../../ui/small-multiples';
import { PERFORMANCE_CAVEAT } from '../../../ui/stat-tile';
import {
  allKeys,
  DRIFT_COLUMNS,
  LIVE_LOSS_COLUMNS,
  LIVE_LOSS_LOOKS_CAVEAT,
  LIVE_LOSS_MEANING,
  liveLossCountsLine,
  liveLossLabel,
  REGISTRY_CONTEXT_LABEL,
} from '../analytics.columns';

/** Scoped edge monitoring above all-time validation evidence; under it, the
 *  v164 live loss watch and the win-rate drift table it sits beside. */
@Component({
  selector: 'sb-edge-tab',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Panel, PanelHeader, LineChart, SmallMultiples, Histogram, DataTable, Async],
  template: `<div class="panels">
    <sb-panel><sb-panel-header title="Rolling win rate" [n]="store.scopeN()"/>@if(store.performance()===null && !store.performanceError()){<sb-async class="pending" [loading]="true" shape="panel" emptyReason="no-data-yet" emptyTitle="Loading" emptyWhen="This panel fills in as soon as its data loads." />}@else{<sb-line-chart unit="Trades won (%)" [series]="rollingWr()" [referenceLine]="performance()?.win_rate ?? null" [valueFormat]="pct"/>}</sb-panel>
    <sb-panel><sb-panel-header title="Rolling ExpR" [n]="store.scopeN()"/>@if(store.performance()===null && !store.performanceError()){<sb-async class="pending" [loading]="true" shape="panel" emptyReason="no-data-yet" emptyTitle="Loading" emptyWhen="This panel fills in as soon as its data loads." />}@else{<sb-line-chart unit="ExpR (R)" [series]="rollingExpR()" [referenceLine]="0" [valueFormat]="r"/>}</sb-panel>
    <sb-panel><sb-panel-header title="Strategy cumulative R" [n]="store.scopeN()"/>@if(store.strategies()===null && !store.strategiesError()){<sb-async class="pending" [loading]="true" shape="panel" emptyReason="no-data-yet" emptyTitle="Loading" emptyWhen="This panel fills in as soon as its data loads." />}@else{<sb-small-multiples unit="Cumulative R" [panes]="strategyPanes()" [valueFormat]="r"/>}</sb-panel>
    <sb-panel><sb-panel-header title="Calibration deciles" [allTime]="true"/>@if(store.calibration()===null && !store.calibrationError()){<sb-async class="pending" [loading]="true" shape="panel" emptyReason="no-data-yet" emptyTitle="Loading" emptyWhen="This panel fills in as soon as its data loads." />}@else{<sb-histogram [bins]="decileBins()" unit="trades won (%)"/>}</sb-panel>
    <sb-panel class="wide">
      <sb-panel-header title="Live loss watch" [hint]="liveLossHint"/>
      <p class="note">An alert means: {{ meaning }}.</p>
      <sb-data-table [rows]="store.liveLossWatch()" [columns]="liveLossColumns" [visible]="liveLossVisible" [rowKey]="liveLossKey" [emptyState]="liveLossEmpty"/>
      <p class="note">Registry columns: {{ contextLabel }}.</p>
      @if (store.liveLossWatch().length) { <p class="note">{{ countsLine() }}</p> }
      <p class="note">{{ caveat }}.</p>
    </sb-panel>
    <sb-panel class="wide">
      <sb-panel-header title="Win-rate drift" [allTime]="true" [hint]="driftHint"/>
      <sb-data-table [rows]="store.drift()" [columns]="driftColumns" [visible]="driftVisible" [rowKey]="driftKey" [emptyState]="driftEmpty"/>
    </sb-panel>
  </div>`,
  styleUrl: './edge.component.scss',
})
export class EdgeTab {
  readonly store = inject(AnalyticsStore);
  readonly performance = computed(() => this.store.performance());
  readonly pct = (value: number) => `${fixed(value, 1)}%`;
  readonly r = (value: number) => `${fixed(value, 2)}R`;
  readonly rollingWr = computed<LineChartSeries[]>(() => [{ name: 'Win rate', points: (this.performance()?.rolling_wr ?? []).map((point) => ({ date: point.date, value: point.win_rate })) }]);
  readonly rollingExpR = computed<LineChartSeries[]>(() => [{ name: 'ExpR', points: (this.performance()?.rolling_exp_r ?? []).map((point) => ({ date: point.date, value: point.exp_r })) }]);
  readonly strategyPanes = computed<MultiplePane[]>(() =>
    Object.entries(this.store.strategies()?.cumulative ?? {}).map(([title, rows]) => ({
      title, series: [{ name: title, points: rows.map((point) => ({ date: point.date, value: point.cum_r })) }],
    })));
  // HistogramBin.count is otherwise always an integer observation count; a
  // calibration decile's win rate is a percentage borrowing that same bar,
  // so it must be rounded before display -- a screenshot pass once caught
  // an unrounded division (2/3 -> 66.66666...) overflowing the panel.
  readonly decileBins = computed(() => ((this.store.calibration()?.deciles ?? []) as { decile: string; win_rate: number | null }[])
    .filter((row) => row.win_rate !== null).map((row) => ({ label: row.decile, count: Math.round(row.win_rate! * 10) / 10 })));

  /* -- v164 D4: live loss watch ------------------------------------------ */
  readonly meaning = LIVE_LOSS_MEANING;
  readonly caveat = LIVE_LOSS_LOOKS_CAVEAT;
  readonly contextLabel = REGISTRY_CONTEXT_LABEL;
  readonly liveLossHint = 'Live trades opened on or after 2026-10-16 (Berlin date), both ledgers, manual closes included. Ignores the scope filter. Rows keep the server order: alerts first. '
    + PERFORMANCE_CAVEAT;
  readonly liveLossColumns = LIVE_LOSS_COLUMNS;
  readonly liveLossVisible = allKeys(LIVE_LOSS_COLUMNS);
  readonly liveLossKey = (row: LiveLossRow) => liveLossLabel(row);
  readonly liveLossEmpty: EmptyState = {
    title: 'No live loss watch rows yet',
    reason: 'A row appears for each strategy registry entry once the analytics snapshot is rebuilt with this table.',
  };
  readonly countsLine = computed(() => liveLossCountsLine(this.store.liveLossCounts()));

  /* -- win-rate drift (badge_drift, unchanged; first rendered in v164) ---- */
  readonly driftHint = 'Live win rate against the out-of-sample win rate of validated registry rows (badge_drift). '
    + 'N is the trade count behind each rate. A win rate alone does not say a strategy pays: read it with '
    + `the Live ExpR in the Live loss watch above. Live rows: ${PERFORMANCE_CAVEAT}`;
  readonly driftColumns = DRIFT_COLUMNS;
  readonly driftVisible = allKeys(DRIFT_COLUMNS);
  readonly driftKey = (row: DriftRow) => row.strategy;
  readonly driftEmpty: EmptyState = {
    title: 'No drift rows',
    reason: 'A row appears once the strategy registry holds a validated strategy.',
    hint: 'badge_drift reports only validated registry rows.',
  };
}
