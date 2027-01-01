import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  computed,
  effect,
  inject,
  input,
  output,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import {
  CandlestickData,
  CandlestickSeries,
  IChartApi,
  ISeriesApi,
  LineSeries,
  SeriesType,
  Time,
  TickMarkType,
  createChart,
} from 'lightweight-charts';

import { EquityBasis, EquityCandle, EquityCandlesResponse, EquityTimeframe } from '../../../api/models';
import { EquityCandlesStore } from '../../../stores/equity-candles.store';
import { Async } from '../../../ui/async';
import { Button } from '../../../ui/button';
import { BaselinePrimitive } from '../../../ui/chart/primitives/baseline-primitive';
import { ChartTarget, TimeWindow, bucketEndInstant, bucketStartInstant, windowBounds, LogicalWindow, inWindowCandles, nextTimeframe, rangeStats, shouldLoadOlder } from './equity-range.model';
import { ChartPalette, applyChartTheme, candleTimeScale, chartPalette, priceFormat, token } from '../../../ui/chart/chart-theme';
import { ViewportService } from '../../../ui/breakpoints';
import { CLOCK } from '../../../ui/clock';
import { ThemeService } from '../../../ui/theme.service';
import { VLinePrimitive } from '../../../ui/chart/primitives/vline-primitive';
import { EQUITY_BASES, EQUITY_TIMEFRAMES } from '../../../ui/equity-chart-prefs';
import { Hint } from '../../../ui/hint';
import { SegmentOption, Segmented } from '../../../ui/segmented';
import { Field } from '../../../ui/field';
import { ChartToolbar } from '../../../ui/chart/chart-toolbar';
import {
  WallSpan,
  askedSpan,
  candlesInSpan,
  chartRangeFor,
  stepDownBlocked,
  wallSpan,
  BASIS_LABEL,
  CHANGE_PCT_TOOLTIP,
  isChangePart,
  SEAM_LABEL,
  approxCaption,
  emptyMessage,
  isIntraday,
  ReadoutPart,
  candleReadout,
  isAtLiveEdge,
  rangeReadoutParts,
  seamIndex,
  changedCandles,
  toSeriesData,
  drawsAsLine,
  toLineData,
} from './equity-candles.model';

/** The candle series' six colours: bodies, borders and wicks by side. */
function candleSeriesColors(palette: ChartPalette) {
  return {
    upColor: palette.up, downColor: palette.down,
    borderUpColor: palette.up, borderDownColor: palette.down,
    wickUpColor: palette.up, wickDownColor: palette.down,
  };
}

/** The line that stands in for fewer than twelve candles, in the ink every equity curve uses. */
function lineSeriesColors(palette: ChartPalette) {
  return { color: palette.accent, lineWidth: 2 } as const;
}

/** v246 §A3: room above and below the candles, so the newest candle's
 *  last-value tag is never pushed onto the top or bottom price label. */
export const CANDLE_SCALE_MARGINS = { top: 0.12, bottom: 0.12 } as const;

/** v246 §A3: an intraday tick is labelled only on a whole hour; any other
 *  time tick is blank. Times are Berlin wall time read as UTC (`toChartTime`),
 *  so UTC minutes are wall minutes; the fall-back repeat (one second later)
 *  is still its whole hour. Day, month and year ticks keep the library's
 *  labels (`null`). */
export function wholeTickLabel(time: Time, type: TickMarkType): string | null {
  const timeTick = type === TickMarkType.Time || type === TickMarkType.TimeWithSeconds;
  if (!timeTick || typeof time !== 'number') return null;
  const at = new Date(time * 1000);
  return at.getUTCMinutes() === 0 ? `${String(at.getUTCHours()).padStart(2, '0')}:00` : '';
}

/** Time on the axis for 1H/4H only, whole hours only; one place for create(),
 *  render() and a theme flip, because applyChartTheme() alone resets timeVisible.
 *  v246 §A3: the left edge is fixed, so lightweight-charts keeps the leftmost
 *  tick label inside the axis instead of cutting it in half (the stray ")"). */
function timeScaleOptions(data: EquityCandlesResponse | null, line: boolean) {
  return {
    timeVisible: data ? isIntraday(data.tf) : false,
    secondsVisible: false,
    tickMarkFormatter: wholeTickLabel,
    fixLeftEdge: true,
    // A line has no body to cap: its few points span the plot (0 = no cap).
    ...(line ? { maxBarSpacing: 0 } : candleTimeScale()),
  };
}

type ChartState = 'loading' | 'error' | 'empty' | 'chart';

/**
 * The account as candles — spec v172 § 5. Replaces the 30-point sparkline
 * inside `sb-portfolio-value`.
 *
 * The chart is created once (untracked, like `TradeChart`) and fed by
 * `setData` on every refetch: candles never animate or flash, and the
 * viewport is reset (`fitContent`) only when the timeframe or basis changes.
 * Backfilled candles are hollow, a caption states their range is an outer
 * bound while one is in view, and a vertical line marks where recording
 * started. Currency comes from the `currency` input (`connection.currency()`
 * upstream), never the API's `currency_symbol`.
 */
/** How long a viewport change the component made itself stays flagged.
 *  lightweight-charts reports the new range on its next paint, so the flag
 *  must outlive the call; 100 ms covers several frames and is far shorter
 *  than any deliberate gesture that follows it. */
export const PROGRAMMATIC_SETTLE_MS = 100;

/** How long a range change still counts as the partner's after their hand
 *  left the chart: a touch fling keeps gliding for a moment. */
export const GESTURE_GRACE_MS = 1000;

/** v181 §1: the logical range that shows exactly the loaded candles whose
 *  bucket meets `window`. ±0.4 so `inWindowCandles` reads back the same
 *  whole buckets (it counts a candle from half a bar in). Null when no
 *  loaded candle meets the window. */
export function targetLogicalRange(
  window: TimeWindow,
  candles: readonly EquityCandle[],
  tf: EquityTimeframe,
): LogicalWindow | null {
  const from = Date.parse(window.from);
  const to = Date.parse(window.to);
  const meets = (candle: EquityCandle) =>
    bucketStartInstant(candle.t, tf).getTime() < to && bucketEndInstant(candle.t, tf).getTime() > from;
  const first = candles.findIndex(meets);
  if (first < 0) return null;
  const last = candles.length - 1 - [...candles].reverse().findIndex(meets);
  return { from: first - 0.4, to: last + 0.4 };
}

/** True while the window opens before the oldest loaded bucket, or is all
 *  history (null); false with nothing loaded. The caller also needs `hasMore`. */
export function targetNeedsOlder(
  window: TimeWindow | null,
  candles: readonly EquityCandle[],
  tf: EquityTimeframe,
): boolean {
  const oldest = candles[0];
  if (!oldest) return false;
  if (window === null) return true;
  return bucketStartInstant(oldest.t, tf).getTime() > Date.parse(window.from);
}

@Component({
  selector: 'sb-equity-candles',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Async, Segmented, Button, Hint, Field, ChartToolbar],
  template: `
    <!-- v246 §A2: each toggle sits in a captioned sb-field ("Interval",
         "Trades"), the label line and bottom edge every control row shares;
         each group's name holds its caption's word. -->
    <sb-chart-toolbar class="toolbar" [showFullscreen]="false">
      <div chart-controls class="controls">
        <sb-field label="Interval" size="auto" [fullRow]="true">
          <sb-segmented
            class="timeframe"
            label="Candle interval"
            [options]="timeframeOptions"
            [value]="store.tf()"
            (valueChange)="onTimeframe($event)"
          />
        </sb-field>
        <sb-field label="Trades" size="auto" [fullRow]="true">
          <sb-segmented
            class="basis"
            label="Trades counted"
            [options]="basisOptions"
            [value]="store.basis()"
            (valueChange)="onBasis($event)"
          />
        </sb-field>
      </div>
    </sb-chart-toolbar>
    @if (readout().length) {
      <p class="readout">
        @for (part of readout(); track $index) {
          <span class="part" [attr.data-tone]="part.tone">{{ part.text }}</span>
        }
        @if (hasChange()) {
          <sb-hint [text]="changeTooltip" label="About the change figure" align="left" />
        }
      </p>
    }
    @if (state() !== 'chart') {
      <sb-async
        class="states"
        [loading]="state() === 'loading'"
        [error]="store.error()"
        [empty]="state() === 'empty'"
        emptyReason="no-data-yet"
        [emptyTitle]="emptyTitle()"
        emptyWhen="Candles appear here once equity has changed within a period of this timeframe."
        shape="figure"
        (retry)="store.load()"
      />
    }
    <div class="stage"
         (pointerdown)="beginGesture()" (touchstart)="beginGesture()" (wheel)="beginGesture(); endGesture()"
         (pointerup)="endGesture(); syncPriceMoved()" (touchend)="endGesture(); syncPriceMoved()"
         (pointercancel)="endGesture()" (dblclick)="syncPriceMoved()">
      <div #host class="chart" [class.hidden]="state() !== 'chart'"></div>
      @if (showReset()) {
        <!-- Like TradingView's reset: shown once the chart was dragged or zoomed
             on either axis (or scrolled off the newest candle). One press goes
             back to Today -- the scope owner re-targets 1D, which also returns
             the figures -- with the price axis auto-fitted again. -->
        <button sb-button type="button" variant="ghost" class="reset"
                aria-label="Back to today" title="Back to today: chart and figures" (click)="onReset()">↺ Latest</button>
      }
      @if (state() === 'chart' && store.pageError()) {
        <p class="page-error" role="status">
          Couldn't load earlier history ·
          <button sb-button type="button" variant="link" (click)="store.loadOlder()">Retry</button>
        </p>
      }
    </div>
    @if (showCaption()) {
      <p class="caption">{{ caption() }}</p>
    }
  `,
  styleUrl: './equity-candles.component.scss',
})
export class EquityCandles {
  readonly currency = input('€');
  /** v181 §1 preset → chart: where `DashboardStore` wants the view. A new
   *  `seq` is a new request, even for the same window. */
  readonly target = input<ChartTarget | null>(null);
  /** v181 §1 chart → scope: a pan or zoom the partner made, never a move
   *  this component made itself. */
  readonly rangeChange = output<TimeWindow>();
  /** The reset button: the scope owner moves the chart back to its window ending now. */
  readonly viewReset = output<void>();


  protected readonly store = inject(EquityCandlesStore);
  protected readonly changeTooltip = CHANGE_PCT_TOOLTIP;
  protected readonly isChangePart = isChangePart;
  /** v194 A3: the change figure's definition, once, when the readout has one. */
  protected readonly hasChange = computed(() => this.readout().some((p) => isChangePart(p.text)));
  protected readonly timeframeOptions: SegmentOption[] =
    EQUITY_TIMEFRAMES.map((tf) => ({ value: tf, label: tf }));
  protected readonly basisOptions: SegmentOption[] =
    EQUITY_BASES.map((basis) => ({ value: basis, label: BASIS_LABEL[basis] }));

  /** `sb-segmented` speaks strings; only a known value reaches the store,
   *  which writes it to the server-backed preferences. */
  protected onTimeframe(value: string): void {
    const tf = EQUITY_TIMEFRAMES.find((option) => option === value);
    if (!tf) return;
    this.pendingSpan = null;
    this.store.setTimeframe(tf as EquityTimeframe);
  }

  protected onBasis(value: string): void {
    const basis = EQUITY_BASES.find((option) => option === value);
    if (basis) this.store.setBasis(basis as EquityBasis);
  }

  private readonly host = viewChild.required<ElementRef<HTMLDivElement>>('host');
  private chart: IChartApi | null = null;
  private series: ISeriesApi<SeriesType> | null = null;
  /** v277 §3.3: the series on the chart is the line, not the candles. */
  private line = false;
  protected seam: VLinePrimitive | null = null;
  protected baseline: BaselinePrimitive | null = null;
  private renderedView = '';
  private pendingView = '';
  /** True while a viewport change made by this component (fit, restore, and
   *  in part 2 a preset move) is still being reported back by the chart. */
  private programmatic = false;
  private releaseTimer: ReturnType<typeof setTimeout> | null = null;
  /** The partner has a hand on the chart (pointer, touch or wheel), or just
   *  lifted it. A range change outside one is the chart settling on its own
   *  (first paint, a resize, a late frame after a redraw), never a pan or a
   *  zoom: timing alone cannot tell the two apart on a slow first load. */
  private gesture = false;
  private gestureTimer: ReturnType<typeof setTimeout> | null = null;
  /** An auto step waiting for its candles: the span to show on them. */
  private pendingSpan: { tf: EquityTimeframe; span: WallSpan } | null = null;

  /** The `seq` of the last target shown, so a refresh never re-applies it. */
  private appliedSeq: number | null = null;

  private resizeObserver: ResizeObserver | null = null;

  private readonly theme = inject(ThemeService);
  private readonly clock = inject(CLOCK);
  /** v246 §A3: below 640px the balance above the chart is the last value. */
  private readonly viewport = inject(ViewportService);

  /** Chart colours from the tokens, re-read when the theme flips (spec v225).
   *  `--text-faint` is the hollow candle's wick. */
  private readonly colors = computed(() => {
    this.theme.theme();
    const palette = chartPalette();
    return { up: palette.up, down: palette.down, faint: token('--text-faint'), muted: palette.textMuted,
             posSoft: palette.posSoft, negSoft: palette.negSoft };
  });

  private readonly hoverIndex = signal<number | null>(null);
  protected readonly visible = signal<LogicalWindow | null>(null);
  /** The span the last preset asked for, until a hand moves the chart (v277 §3.3). The 12px body cap
   *  makes a wide chart show candles on either side of a short span, so the figures and the auto
   *  timeframe judge the span, not everything on screen. */
  private readonly asked = signal<WallSpan | null>(null);
  /** The partner dragged or zoomed the time axis since the last reset or
   *  programmatic move. */
  private readonly moved = signal(false);
  /** The partner scrolled the price axis, which turns its auto-fit off. */
  private readonly priceMoved = signal(false);
  /** The Latest button: any axis moved, or the newest candle off screen. */
  protected readonly showReset = computed(() =>
    this.state() === 'chart' && (this.moved() || this.priceMoved() || !this.store.atLiveEdge()));

  /** Flat candles (no change at all) are never shown or indexed. */
  protected readonly candles = computed(() => changedCandles(this.store.data()?.candles ?? []));

  protected readonly state = computed<ChartState>(() => {
    if (this.store.error()) return 'error';
    const data = this.store.data();
    if (!data) return 'loading';
    return this.candles().length ? 'chart' : 'empty';
  });

  protected readonly seriesData = computed<CandlestickData<Time>[]>(() => {
    const data = this.store.data();
    return data ? toSeriesData(this.candles(), data.tf, this.colors()) : [];
  });

  /** The whole buckets in view (spec v181 §4): readout, baseline and, in
   *  part 2, the KPI window all read this one list. */
  protected readonly inWindow = computed(() => {
    const asked = this.asked();
    const tf = this.store.data()?.tf;
    return asked && tf ? candlesInSpan(asked, this.candles(), tf) : inWindowCandles(this.visible(), this.candles());
  });

  private readonly hovered = computed(() => {
    const index = this.hoverIndex();
    return index === null ? null : (this.candles()[index] ?? null);
  });

  /** Hovered candle, else the visible range, else the latest candle. */
  protected readonly readout = computed<ReadoutPart[]>(() => {
    const data = this.store.data();
    if (!data) return [];
    const hovered = this.hovered();
    if (hovered) return candleReadout(hovered, data.basis, this.currency(), data.tf);
    const range = rangeReadoutParts(rangeStats(this.inWindow()), this.currency());
    if (range.length) return range;
    const latest = this.candles().at(-1);
    return latest ? candleReadout(latest, data.basis, this.currency(), data.tf) : [];
  });

  protected readonly emptyTitle = computed(() =>
    emptyMessage(this.store.data()?.tf ?? this.store.tf(), this.store.data()?.recording_since ?? null));

  protected readonly caption = computed(() => approxCaption(this.store.data()?.recording_since ?? null));

  /** True while an approx candle is inside the visible range (the whole
   *  series before the chart reports its first range). */
  protected readonly showCaption = computed(() => {
    const candles = this.candles();
    const range = this.visible();
    const from = range ? Math.max(0, Math.floor(range.from)) : 0;
    const to = range ? Math.min(candles.length - 1, Math.ceil(range.to)) : candles.length - 1;
    return candles.slice(from, to + 1).some((candle) => candle.approx);
  });

  constructor() {
    const destroyRef = inject(DestroyRef);

    effect(() => {
      const element = this.host().nativeElement;
      // untracked: creating the chart must not subscribe to the data.
      untracked(() => this.create(element));
    });

    // v225: the chart options and the series colours were read once in
    // create(); re-apply them whenever the theme-tracked colours change.
    effect(() => {
      this.colors();
      untracked(() => this.restyle());
    });

    // v246 §A3: the last-value tag sits on a price label at phone height; the
    // balance printed above the chart carries that figure there instead.
    effect(() => {
      const phone = this.viewport.isPhone();
      untracked(() => this.series?.applyOptions({ lastValueVisible: !phone }));
    });

    effect(() => {
      const data = this.store.data();
      const points = this.seriesData();
      untracked(() => this.render(data, points));
    });

    effect(() => {
      const first = this.inWindow()[0];
      const colors = this.colors();
      untracked(() => this.baseline?.setBaseline(first
        ? { value: first.o, line: colors.muted, above: colors.posSoft, below: colors.negSoft }
        : null));
    });

    // v181 §1: re-checked whenever the target, the candles or the paging
    // state change, so a preset that needs older history lands once it has.
    effect(() => {
      const target = this.target();
      this.store.data();
      this.store.hasMore();
      this.store.pageLoading();
      this.store.pageError();
      untracked(() => this.applyTarget(target));
    });

    destroyRef.onDestroy(() => {
      if (this.releaseTimer !== null) clearTimeout(this.releaseTimer);
      if (this.gestureTimer !== null) clearTimeout(this.gestureTimer);
      this.resizeObserver?.disconnect();
      this.chart?.remove();
      this.chart = null;
      this.series = null;
      this.seam = null;
      this.baseline = null;
    });
  }

  /** Crosshair → candle by bar index; `undefined`/`null` (pointer left the
   *  pane) returns to the visible-range summary. */
  protected onCrosshair(param: { logical?: number | null }): void {
    const logical = param.logical;
    this.hoverIndex.set(logical === undefined || logical === null ? null : Math.round(logical));
  }

  /** Every visible-range change, user or programmatic: remember it, report
   *  the live edge, and page in older history near the left edge. */
  protected onVisibleRange(range: LogicalWindow | null): void {
    if (range !== null && this.movedByHand()) this.asked.set(null);
    this.visible.set(range);
    const atEdge = isAtLiveEdge(range, this.candles().length);
    if (atEdge !== this.store.atLiveEdge()) this.store.setAtLiveEdge(atEdge);
    // A failed page waits for the explicit Retry button, including after a preset fallback.
    if (!this.store.pageError()
        && shouldLoadOlder(range, this.store.hasMore(), this.store.pageLoading())) this.store.loadOlder();
    this.autoTimeframe();
    this.reportUserRange(range);
    this.syncPriceMoved();
  }

  /** v181 §3: more than 250 bars → one step coarser, fewer than 15 → one
   *  step finer, written like a manual pick. The span is kept for the restore.
   *  The 12px body cap keeps a wide chart above 15 candles, so by hand the finer
   *  step is reached on a narrow plot only; a preset reaches it through `asked`. */
  private autoTimeframe(): void {
    const data = this.store.data();
    if (!data || this.pendingSpan) return;
    const window = this.inWindow();
    const next = nextTimeframe(window.length, data.tf,
      stepDownBlocked(data.tf, window[0], data.recording_since));
    const span = wallSpan(window, data.tf);
    if (next === data.tf || !span) return;
    this.pendingSpan = { tf: next, span };
    this.store.setTimeframe(next);
  }

  /** A range change the partner made, not one this component made. */
  private movedByHand(): boolean {
    return !this.programmatic && this.gesture;
  }

  private moveProgrammatically(fn: () => void): void {
    this.programmatic = true;
    try {
      fn();
    } finally {
      this.armRelease();
    }
  }

  /** The flag drops once the chart has been quiet for the settle: the chart
   *  glides a moved range over many frames, each a range event, so a frame
   *  that lands while the flag is still up pushes the release back. */
  private armRelease(): void {
    if (this.releaseTimer !== null) clearTimeout(this.releaseTimer);
    this.releaseTimer = setTimeout(() => {
      this.programmatic = false;
      this.releaseTimer = null;
    }, PROGRAMMATIC_SETTLE_MS);
  }

  /** v181 §1 chart → scope, in whole New York buckets. Every move this
   *  component makes (fit, restore, redraw, preset) runs under
   *  `programmatic` and stops here, which is what keeps the link from looping. */
  private reportUserRange(range: LogicalWindow | null): void {
    const tf = this.store.data()?.tf;
    if (this.programmatic) this.armRelease();
    if (!this.movedByHand() || range === null || !tf) return;
    this.moved.set(true);
    const bounds = windowBounds(this.inWindow(), tf);
    if (bounds) this.rangeChange.emit(bounds);
  }

  /** v181 §1 preset → chart, once per `seq`: page in the history the window
   *  needs, then move there under the programmatic flag. */
  private applyTarget(target: ChartTarget | null): void {
    const data = this.store.data();
    if (!target || !data || !this.readyFor(target)) return;
    if (this.needsOlderFor(target, data)) {
      this.store.loadOlder();
      return;
    }
    this.appliedSeq = target.seq;
    this.pendingSpan = null;
    this.moved.set(false);
    const range = target.window ? targetLogicalRange(target.window, this.candles(), data.tf) : null;
    const stillOpen = target.window !== null && Date.parse(target.window.to) > untracked(this.clock);
    this.asked.set(range && askedSpan(inWindowCandles(range, this.candles()), this.candles(), data.tf, stillOpen));
    this.moveProgrammatically(() => this.moveTo(range, target.window !== null));
    // A capped chart may not move at all, so no range event would come to step the timeframe.
    if (this.asked()) this.autoTimeframe();
  }

  /** Not yet: already shown, nothing loaded, no chart, hidden, or a page in flight. */
  private readyFor(target: ChartTarget): boolean {
    return target.seq !== this.appliedSeq && this.candles().length > 0 && this.chart !== null
      && this.host().nativeElement.clientWidth > 0 && !this.store.pageLoading();
  }

  /** More history is needed and can come; after a failed page the move shows what is loaded. */
  private needsOlderFor(target: ChartTarget, data: EquityCandlesResponse): boolean {
    return this.store.hasMore() && !this.store.pageError()
      && targetNeedsOlder(target.window, this.candles(), data.tf);
  }

  /** A window with candles in it is shown whole; one with none falls back to
   *  the newest candles; all history is fitted. */
  private moveTo(range: LogicalWindow | null, windowed: boolean): void {
    const scale = this.chart?.timeScale();
    if (!scale) return;
    if (range) scale.setVisibleLogicalRange(range);
    else if (windowed) scale.scrollToRealTime();
    else scale.fitContent();
  }

  protected beginGesture(): void {
    if (this.gestureTimer !== null) clearTimeout(this.gestureTimer);
    this.gestureTimer = null;
    this.gesture = true;
  }

  /** The hand lifted: the gesture's own range changes may still arrive. */
  protected endGesture(): void {
    if (this.gestureTimer !== null) clearTimeout(this.gestureTimer);
    this.gestureTimer = setTimeout(() => {
      this.gesture = false;
      this.gestureTimer = null;
    }, GESTURE_GRACE_MS);
  }

  /** Reads the price scale back: a vertical drag switches auto-fit off, and
   *  the library reports no event for it, so this runs after a gesture ends. */
  protected syncPriceMoved(): void {
    const scale = this.chart?.priceScale('right');
    this.priceMoved.set(scale ? !scale.options().autoScale : false);
  }

  /** "↺ Latest": price axis auto-fit back on, then the time axis back to now.
   *  The scope owner re-targets Today (a new `seq` runs `applyTarget`);
   *  with no target bound the chart just scrolls to the newest candle. */
  protected onReset(): void {
    this.chart?.priceScale('right').applyOptions({ autoScale: true });
    this.priceMoved.set(false);
    this.moved.set(false);
    this.viewReset.emit();
    if (this.target() === null) this.moveProgrammatically(() => this.chart?.timeScale().scrollToRealTime());
  }

  private create(element: HTMLElement): void {
    if (this.chart) return;
    const palette = chartPalette();
    // Sized by the library (autoSize); themed by the shared module, which
    // never sets sizing and resets timeVisible, hence the time scale after it.
    const chart = createChart(element, { autoSize: true });
    applyChartTheme(chart, palette);
    chart.applyOptions({ timeScale: timeScaleOptions(this.store.data(), this.line) });
    const series = this.addSeries(chart);
    this.baseline = new BaselinePrimitive();
    series.attachPrimitive(this.baseline);
    this.seam = new VLinePrimitive();
    series.attachPrimitive(this.seam);
    chart.subscribeCrosshairMove((param) => this.onCrosshair(param));
    chart.timeScale().subscribeVisibleLogicalRangeChange((range) =>
      this.onVisibleRange(range ? { from: range.from, to: range.to } : null));
    this.chart = chart;
    this.series = series;
    if (typeof ResizeObserver !== 'undefined') {
      // A resize moves the visible range too, and is not a gesture; it is
      // also when a target that waited for the host's width can land.
      this.resizeObserver = new ResizeObserver(() => this.moveProgrammatically(() => {
        this.fitWhenVisible();
        this.applyTarget(this.target());
      }));
      this.resizeObserver.observe(element);
    }
  }

  /** The series for the current shape: candles, or the line. */
  private addSeries(chart: IChartApi): ISeriesApi<SeriesType> {
    const palette = chartPalette();
    const shared = { priceLineVisible: false, lastValueVisible: !this.viewport.isPhone(), priceFormat };
    const series: ISeriesApi<SeriesType> = this.line
      ? chart.addSeries(LineSeries, { ...lineSeriesColors(palette), ...shared })
      : chart.addSeries(CandlestickSeries, { ...candleSeriesColors(palette), ...shared });
    series.priceScale().applyOptions({ scaleMargins: CANDLE_SCALE_MARGINS });
    return series;
  }

  /** Swaps candles and line when `count` crosses the rule; true when it did. Called on a data load
   *  only, and never under the partner's hand: a load that lands mid-pan keeps the drawn shape
   *  until the next one. The seam and the baseline move to the new series. */
  private reshape(chart: IChartApi, count: number): boolean {
    const line = drawsAsLine(count);
    if (count === 0 || line === this.line || this.gesture) return false;
    this.line = line;
    const previous = this.series;
    const next = this.addSeries(chart);
    for (const primitive of [this.baseline, this.seam]) {
      if (!primitive) continue;
      previous?.detachPrimitive(primitive);
      next.attachPrimitive(primitive);
    }
    if (previous) chart.removeSeries(previous);
    this.series = next;
    return true;
  }

  /** v225: what create() copied out of the palette, re-applied on a flip. */
  private restyle(): void {
    const chart = this.chart;
    const series = this.series;
    if (!chart || !series) return;
    const palette = chartPalette();
    applyChartTheme(chart, palette);
    chart.applyOptions({ timeScale: timeScaleOptions(this.store.data(), this.line) });
    series.applyOptions(this.line ? lineSeriesColors(palette) : candleSeriesColors(palette));
  }

  private render(data: EquityCandlesResponse | null, points: CandlestickData<Time>[]): void {
    const chart = this.chart;
    if (!chart || !this.series) return;
    this.hoverIndex.set(null);
    let swapped = false;
    this.moveProgrammatically(() => {
      swapped = this.reshape(chart, points.length);
      this.draw(points);
    });
    chart.applyOptions({ timeScale: timeScaleOptions(data, this.line) });
    const seam = data ? seamIndex(this.candles()) : -1;
    this.seam?.setLine(seam >= 0
      ? { time: points[seam].time, label: SEAM_LABEL, color: this.colors().faint, textColor: this.colors().muted }
      : null);
    const view = data ? `${data.tf}/${data.basis}` : '';
    if (view && (swapped || view !== this.renderedView)) this.pendingView = view;
    // A swap refits the chart, so the preset it was showing has to land again.
    if (swapped && view === this.renderedView) this.appliedSeq = null;
    this.fitWhenVisible();
  }

  /** One point on a line is a marker: a line needs two. */
  private draw(points: CandlestickData<Time>[]): void {
    if (this.line) this.series?.applyOptions({ pointMarkersVisible: points.length === 1 });
    this.series?.setData(this.line ? toLineData(points) : points);
  }

  /** The host is display:none while the first answer loads, so a fit run
   *  then would measure a 0-width chart and never repeat. The fit waits
   *  until the host has a width; the ResizeObserver retries it on unhide. */
  private fitWhenVisible(): void {
    const view = this.pendingView;
    const chart = this.chart;
    if (!view || !chart || this.host().nativeElement.clientWidth === 0) return;
    const restore = this.restorableRange();
    this.moveProgrammatically(() => {
      if (restore) chart.timeScale().setVisibleRange(restore);
      else chart.timeScale().fitContent();
    });
    this.moved.set(false);
    this.renderedView = view;
    this.pendingView = '';
    this.pendingSpan = null;
    if (!restore) this.asked.set(null);
    else if (this.asked()) this.autoTimeframe();
  }

  /** The recorded span, once the step's own timeframe has candles to show it on. */
  private restorableRange(): { from: Time; to: Time } | null {
    const pending = this.pendingSpan;
    const data = this.store.data();
    if (!pending || !data || data.tf !== pending.tf || !this.candles().length) return null;
    return chartRangeFor(pending.span, pending.tf);
  }
}
