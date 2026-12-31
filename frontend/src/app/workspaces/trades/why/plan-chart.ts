import { ChangeDetectionStrategy, Component, computed, effect, inject, input, signal, viewChild } from '@angular/core';

import { JournalEntry, TradeRow } from '../../../api/models';
import { ChartStore } from '../../../stores/chart.store';
import type { StatusEvent } from '../../../stores/trade-detail.store';
import { ChartContainer } from '../../../ui/chart-container';
import { ChartFullscreen } from '../../../ui/chart/chart-fullscreen';
import { CHART_RANGES, ChartRange, ChartToolbar, rangeKeyFor, windowFor } from '../../../ui/chart/chart-toolbar';
import { TradeChart } from '../../../ui/chart/trade-chart';

/** §1.6: the compact chart's frame in the detail; the full chart keeps 520. */
export const COMPACT_CHART_HEIGHT = 300;

/** Handoff 8: the TP1 fill instant -- the first PARTIAL transition that
 *  carries a time. Null when TP1 never filled; the marker then snaps to the
 *  first bar that reached `banked_exit_price` (V255-6). */
export function partialTime(timeline: readonly StatusEvent[]): string | null {
  return timeline.find((e) => e.status === 'PARTIAL' && e.at !== null)?.at ?? null;
}

/** A plan that can still trade. Any other status is a finished trade, whose
 *  chart must not show a live quote as if it were the outcome. */
const LIVE_STATUSES: ReadonlySet<string> = new Set(['PENDING', 'ACTIVE', 'PARTIAL']);

/**
 * The plan's chart (spec v151): daily bars with this plan's levels and the
 * methods that put them there. Extracted from the trade page's Chart tab so
 * the plan page draws the same chart.
 *
 * The one shared component that is not plain inputs: it reads `ChartStore`
 * from its injector (route-scoped on both pages) and points it at its own
 * ticker and plan id. `setTarget` is a no-op for the same pair, so a page that
 * already set the target (the trade page preloads it) costs no second request.
 */
@Component({
  selector: 'sb-plan-chart',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ChartContainer, ChartFullscreen, ChartToolbar, TradeChart],
  template: `
    @if (!compact()) {
      <sb-chart-toolbar [chartKey]="'trade'" [layers]="layers()" [ranges]="ranges" [range]="range()"
                        (rangeChange)="setRange($event)" (fullscreen)="fullscreen.set(true)" />
    }
    <sb-chart-container
      [loading]="chart.loading()"
      [error]="chart.error()"
      [hasData]="!chart.isEmpty()"
      [height]="compact() ? compactHeight : 520"
      [caption]="caption()"
      [canRetry]="true"
      [notFound]="chart.notFound()"
      (retry)="chart.retry()"
    >
      <sb-trade-chart [data]="chart.data()" [trade]="trade()" [journal]="journal()"
                      [partialAt]="partialAt()" [compact]="compact()" [live]="liveChart()"
                      [chartKey]="compact() ? 'compact' : 'trade'" />
    </sb-chart-container>
    @if (!compact()) {
      <sb-chart-fullscreen [(open)]="fullscreen" [label]="caption() ?? 'Chart'">
        <ng-template>
          <sb-chart-toolbar [chartKey]="'fullscreen'" [layers]="layers()" [ranges]="noRanges" [range]="null"
                            (fullscreen)="fullscreen.set(false)" />
          <sb-trade-chart [data]="chart.data()" [trade]="trade()" [journal]="journal()"
                          [partialAt]="partialAt()" [chartKey]="'fullscreen'" [live]="liveChart()" />
        </ng-template>
      </sb-chart-fullscreen>
    }
  `,
  styleUrl: './plan-chart.component.scss',
})
export class PlanChart {
  protected readonly chart = inject(ChartStore);

  readonly ticker = input<string | null>(null);
  readonly tradeId = input<string | null>(null);
  /** v255: the row behind the chart -- R basis, fills, ruler (Handoff 8). */
  readonly trade = input<TradeRow | null>(null);
  /** Closed trades: stored excursion prices for the MFE/MAE boxes (D2). */
  readonly journal = input<JournalEntry | null>(null);
  /** `partialTime(store.timeline())`, computed by the page. */
  readonly partialAt = input<string | null>(null);
  /** §1.6: price pane, strip and ruler only (the detail drawer). */
  readonly compact = input(false);
  /** v255 §4: the pill. Never in compact (§1.6: price pane, strip, ruler only). */
  protected readonly liveChart = computed(() => !this.compact() && LIVE_STATUSES.has(this.trade()?.status ?? ''));

  protected readonly compactHeight = COMPACT_CHART_HEIGHT;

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

  /** The confirming methods, when the chart draws any. An empty list is an
   *  ordinary state (an older trade with no recorded sources), so the caption
   *  simply says less rather than announcing an absence. */
  protected readonly caption = computed(() => {
    const ticker = this.ticker();
    if (!ticker) return null;
    const source = (this.chart.data()?.overlays ?? [])
      .map((overlay) => overlay.source)
      .join(' · ');
    const base = `${ticker} — daily, with this plan's levels`;
    return source ? `${base} · ${source}` : base;
  });

  constructor() {
    // Both, and both from the plan: the ticker is what is charted, and the id
    // is what adds the plan lines, the working stop and the overlays. A null
    // ticker asks for nothing (ChartStore.load returns early).
    effect(() => this.chart.setTarget(this.ticker(), this.tradeId()));
  }
}
