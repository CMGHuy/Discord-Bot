import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  Injector,
  computed,
  effect,
  inject,
  input,
  linkedSignal,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import {
  BarData,
  IChartApi,
  ISeriesApi,
  ISeriesPrimitive,
  MouseEventParams,
  Time,
  UTCTimestamp,
  createChart,
} from 'lightweight-charts';

import { ChartContainer } from '../chart-container';
import { DrawIn } from '../motion/draw-in';
import { LiveValuesStore } from '../../stores/live-values.store';
import { PAGE_PRICE_WINDOW_S } from '../age-hint';
import { CLOCK } from '../clock';
import { LivePill, PriceTick, livePill, nextTick, quoteAgeS } from './live-pill';

import {
  ChartBar,
  ChartIndicators,
  ChartLevels,
  ChartResponse,
  JournalEntry,
  TradeRow,
} from '../../api/models';
import { ViewportService } from '../breakpoints';
import { CARD_WIDTH_PX, ChartCard, ChartInfoStrip } from './chart-info';
import { ChartKey, ChartLayer, ChartPrefs } from './chart-prefs';
import { ChartPalette, chartOptions, chartPalette } from './chart-theme';
import { CARD_GAP_PX, CrosshairFields, cardSide, crosshairFields } from './crosshair-info';
import { ExcursionBox, excursionBoxes, excursionPrices } from './excursion-boxes';
import { FillMarker, fillMarkers } from './fill-markers';
import { IndicatorPanes } from './indicator-panes';
import { BasicOverlays } from './overlays-basic';
import { BoxPrimitive } from './primitives/box-primitive';
import { LegendPrimitive } from './primitives/legend-primitive';
import { LabelPeer, MarkerPrimitive, MarkerSpec } from './primitives/marker-primitive';
import { PlanLines } from './plan-lines';
import { applyPricePanePalette, createPricePane } from './price-pane';
import { RBasis, levelsWithBasis, planStripText, rAt, rBasis } from './r-basis';
import { RRuler, rulerGeometry } from './r-ruler';
import { StrategyOverlay } from './strategy-overlay';
import { TouchCrosshair } from './touch-crosshair';
import { ThemeService } from '../theme.service';

/**
 * The interactive chart — the scaffold (SR35).
 *
 * Three panes, candles and the volume histogram. The plan lines (SR36), the
 * MACD and RSI series (SR37), the Keltner channels and volume profile (SR38)
 * and the strategy overlay (SR39) are added on top of this frame; every one of
 * them draws into a pane this file has already created.
 *
 * **This component owns pane 0 and nothing else.** SR35 created all three panes
 * here so that later tasks would not have to restructure; SR37 replaced that
 * with something better and this file was trimmed to match. The oscillator
 * panes cannot be pre-created, because a pane is omitted entirely when its
 * indicator is missing and `removePane` renumbers everything below it — so the
 * stack has to be derived from the payload, by one owner, which is
 * `IndicatorPanes`. Two owners of one pane stack is how a pane index becomes
 * unknowable.
 *
 * `PANE_PRICE` survives as an export because the overlays that draw on the
 * price pane pass it to `addSeries`; there are deliberately no constants for
 * the panes below it, since their indices are a property of the payload rather
 * than of the design.
 *
 * **This is the only chart component.** It used to have a twin, `PriceChart`,
 * which drew the ticker detail's candles from `/market/ohlcv` — a different
 * endpoint with a different time type (`YYYY-MM-DD` strings, not epochs) and a
 * separate implementation of the same canvas discipline. The two were kept
 * looking alike by hand. The chart endpoint no longer needs a trade, so the
 * twin was deleted rather than maintained: the plan layer is conditional on
 * the payload, and a ticker with no position simply has no lines to draw.
 *
 *  - **The chart is created once**, in an effect that never re-runs. Rebuilding
 *    it on a data change would throw away pan and zoom on every `trades` event,
 *    and this store refetches on all of them.
 *  - **Data updates go through `setData`** in a separate effect. Angular never
 *    touches the canvas.
 *  - **Disposal is explicit.** The library holds a `ResizeObserver` and canvas
 *    handles that dropping the reference does not release.
 *
 * The loading, error and empty chrome is `ChartContainer`'s, which this is
 * projected into — see `ui/chart-container.ts`. Nothing here renders a state.
 */

/** The price pane, exported because every overlay that draws on it passes this
 *  to `addSeries`. The oscillator panes have no constant on purpose — see the
 *  component's docstring, and `indicator-panes.ts`. */
export const PANE_PRICE = 0;

/** Half the live pill, px: its centre stays this far inside the price pane. */
const PILL_HALF_PX = 10;

/** Compact (§1.6): price pane, plan and boxes; no panes, no price overlays. */
const COMPACT_LAYERS: Record<ChartLayer, boolean> = {
  macd: false, rsi: false, keltner: false, volumeProfile: false, plan: true, mfeMae: true,
};

/** Handoff 15: the exit's R once closed, the live price's R while open. */
function dotR(row: TradeRow, b: RBasis): number | null {
  const price = row.status === 'CLOSED' ? (row.runner_exit_price ?? row.exit_price) : row.current_price;
  return typeof price === 'number' && Number.isFinite(price) ? rAt(price, b) : null;
}

/**
 * v255 §1.2/§1.3 -- fill markers and box labels as marker specs. Labels on
 * the same bar share one stack, which the marker primitive lays out at draw
 * time so it follows zoom, pan and resize; a box label rides a size-0 marker
 * at the box's far corner. `textVisible` false on a phone (D5).
 */
export function markSpecs(
  markers: readonly FillMarker[], boxes: readonly ExcursionBox[],
  textVisible: boolean, palette: ChartPalette,
): MarkerSpec[] {
  const tone = { up: palette.up, down: palette.down, neutral: palette.textMuted };
  const items = [
    ...markers.map((m) => ({ time: m.time as number, price: m.price, color: tone[m.tone], text: m.text, above: m.above, size: null })),
    ...boxes.map((b) => ({ time: b.spec.time1 as number, price: b.spec.price2, color: b.spec.border, text: b.label,
      above: b.spec.price2 > b.spec.price1, size: 0 })),
  ];
  const bars = new Map<number, LabelPeer[]>();
  return items.map(({ above, size, ...item }) => {
    const peers = bars.get(item.time) ?? [];
    bars.set(item.time, peers);
    const stack = { peers, index: peers.push({ price: item.price, above }) - 1 };
    return { ...item, outline: palette.surface, textVisible, stack, ...(size === null ? {} : { size }) };
  });
}

@Component({
  selector: 'sb-trade-chart',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [ChartInfoStrip, ChartCard, DrawIn, LivePill, RRuler],
  template: `
    @if (showStrip()) { <sb-chart-info-strip [fields]="crosshair()" [planStrip]="planStrip()" /> }
    <div class="plot" [sbDrawIn]="drawKey()" drawShape="canvas" [drawReady]="drawReady()">
      <div #host class="host"></div>
      @if (showCard()) {
        @if (crosshair(); as f) {
          <sb-chart-card [fields]="f" [x]="card().x" [y]="card().y" [side]="card().side" />
        }
      }
      @if (pill(); as p) {
        @if (pillAt(); as at) {
          <sb-live-pill [state]="p" [price]="tick().price" [y]="at.y" [style.right.px]="at.right" />
        }
      }
    </div>
    @if (ruler(); as g) { <sb-r-ruler [geometry]="g" /> }
  `,
  styleUrl: './trade-chart.component.scss',
})
export class TradeChart {
  /** The whole payload, not the bars alone: the panes below are slices of one
   *  frame computed at one window, and passing them separately would let a
   *  caller hand this component an RSI from a different request. */
  readonly data = input<ChartResponse | null>(null);

  /** v255: the row behind the chart -- R basis, fills, ruler (Handoff 8). */
  readonly trade = input<TradeRow | null>(null);
  /** Closed trades: the stored excursion prices for the MFE/MAE boxes (D2). */
  readonly journal = input<JournalEntry | null>(null);
  /** The TP1 fill instant, first PARTIAL event's `at` (Handoff 8). */
  readonly partialAt = input<string | null>(null);
  /** §1.6: price pane, strip and ruler only. Set once by the host. */
  readonly compact = input(false);
  /** Which chart this is; the layer prefs are keyed on it. */
  readonly chartKey = input<ChartKey>('trade');
  /** v255 §4: a framed chart is revealed by its container; only an unframed
   *  one (the fullscreen copy) draws in here. */
  private readonly framed = inject(ChartContainer, { optional: true }) !== null;
  protected readonly drawKey = computed(() => `trade-chart:${this.chartKey()}:${this.data()?.ticker ?? ''}`);
  protected readonly drawReady = computed(() => !this.framed && (this.data()?.ohlcv.length ?? 0) > 0);

  /** Task 11 (v25) — which panes and overlays are hidden, remembered across a
   *  reload. One injected instance holds a record per `chartKey` (v255), so
   *  hiding RSI on one kind of chart updates every chart of that kind at once.
   *  The record is read through `visible`, which compact overrides. */
  private readonly prefs = inject(ChartPrefs);

  private readonly theme = inject(ThemeService);

  private readonly host = viewChild.required<ElementRef<HTMLDivElement>>('host');

  private chart: IChartApi | null = null;
  private candles: ISeriesApi<'Candlestick'> | null = null;
  private volume: ISeriesApi<'Histogram'> | null = null;
  private planLines: PlanLines | null = null;
  private overlays: BasicOverlays | null = null;
  private panes: IndicatorPanes | null = null;
  private strategy: StrategyOverlay | null = null;
  private legend: LegendPrimitive | null = null;
  /** The levels the price pane's autoscale has to make room for. Held on the
   *  instance because the provider above is installed once, at creation, and
   *  asked again on every frame. `null` both when the payload has no plan and
   *  when the plan layer is toggled off — a hidden band still widening the
   *  autoscale would be a level the reader cannot see reserving room anyway. */
  private levels: ChartLevels | null = null;

  private marks: ISeriesPrimitive<Time>[] = [];
  /** Far box prices the autoscale provider reads every frame. */
  private extraPrices: number[] = [];

  /** The layer record this chart obeys. */
  protected readonly visible = computed(() => (this.compact() ? COMPACT_LAYERS : this.prefs.visibleFor(this.chartKey())()));
  protected readonly basis = computed(() => rBasis(this.trade()));
  /** D1 / Handoff 8: stop at the original stop, a trailed stop its own line. */
  protected readonly planLevels = computed(() => {
    const levels = this.data()?.levels;
    return levels ? levelsWithBasis(levels, this.trade()) : null;
  });
  protected readonly markers = computed<FillMarker[]>(() => {
    const data = this.data();
    const row = this.trade();
    return data && row ? fillMarkers(row, this.basis(), data.ohlcv, this.partialAt()) : [];
  });
  protected readonly boxes = computed<ExcursionBox[]>(() => {
    this.theme.theme(); // box colours come from the palette
    const data = this.data();
    const row = this.trade();
    return data && row ? excursionBoxes(row, this.journal(), chartPalette(), data.ohlcv) : [];
  });
  /** The boxes the MFE/MAE layer lets through; `boxes` is what could be drawn. */
  protected readonly shownBoxes = computed(() => (this.visible().mfeMae ? this.boxes() : []));
  protected readonly ruler = computed(() => {
    const b = this.basis();
    const levels = this.planLevels();
    const row = this.trade();
    return b && levels && row ? rulerGeometry(b, levels, dotR(row, b)) : null;
  });

  private readonly viewport = inject(ViewportService);
  private touch: TouchCrosshair | null = null;

  /** D5: on a phone the R labels, marker and box text leave the plot. */
  protected readonly rOnPlot = computed(() => !this.viewport.isPhone());
  /** The plan with R; on a phone also the text the plot leaves out. */
  protected readonly planStrip = computed(() => {
    const levels = this.planLevels();
    const plan = levels ? planStripText(levels, this.basis()) : null;
    const extras = this.rOnPlot() ? [] : [...this.markers().map((m) => m.text), ...this.shownBoxes().map((b) => b.label)];
    return [plan, ...extras].filter((s): s is string => !!s).join(' · ') || null;
  });
  protected readonly crosshair = signal<CrosshairFields | null>(null);
  protected readonly card = signal<{ x: number; y: number; side: 'left' | 'right' }>({ x: 0, y: 0, side: 'right' });
  protected readonly showStrip = computed(
    () => this.compact() || !this.viewport.finePointer() || this.viewport.isPhone());
  protected readonly showCard = computed(
    () => !this.compact() && this.viewport.finePointer() && !this.viewport.isPhone());

  /** v255 §4: the last price is a live pill. Each host decides. */
  readonly live = input(false);
  private readonly injector = inject(Injector);
  /** Read only once live: a chart that never is needs neither provider. */
  private readonly feed = computed(() => {
    if (!this.live()) return null;
    return untracked(() => ({ store: this.injector.get(LiveValuesStore), clock: this.injector.get(CLOCK) }));
  });
  private readonly liveTicker = computed(() => {
    const data = this.data();
    return data && data.ohlcv.length > 0 ? data.ticker : null;
  });
  private readonly liveQuote = computed(() => {
    const feed = this.feed();
    const ticker = this.liveTicker();
    return feed && ticker ? feed.store.quote(ticker)() : null;
  });
  /** The current tick and the one before it: the arrow and the flash agree. */
  protected readonly tick = linkedSignal<{ ticker: string | null; price: number | null }, PriceTick>({
    source: () => ({ ticker: this.live() ? this.liveTicker() : null, price: this.liveQuote()?.price ?? null }),
    computation: (source, previous) => nextTick(source, previous?.value),
  });
  protected readonly pill = computed(() => {
    const feed = this.feed();
    if (!feed) return null;
    const { price, prior } = this.tick();
    const ageS = quoteAgeS(this.liveQuote()?.as_of ?? null, feed.clock());
    return livePill({ price, prior, ageS, status: feed.store.status(), windowS: PAGE_PRICE_WINDOW_S });
  });
  /** Where the pill sits; null while the price has no coordinate. */
  protected readonly pillAt = signal<{ y: number; right: number } | null>(null, {
    equal: (a, b) => a?.y === b?.y && a?.right === b?.right,
  });

  /** What this payload can draw, hidden or not: the toolbar's toggles (V255-11). */
  readonly availableLayers = computed<ChartLayer[]>(() => {
    const data = this.data();
    if (!data || this.compact()) return [];
    const layers: ChartLayer[] = [];
    if (data.levels) layers.push('plan');
    if (this.boxes().length > 0) layers.push('mfeMae');
    if (data.indicators.rsi) layers.push('rsi');
    if (data.indicators.macd) layers.push('macd');
    if (data.indicators.kc) layers.push('keltner');
    if (data.volume_profile.length > 0) layers.push('volumeProfile');
    return layers;
  });

  /** Which panes this payload and the current prefs actually produce — the
   *  template's toggle control reads this, and it is what the tests assert
   *  against instead of the canvas, which jsdom never paints. Ordered to match
   *  the stack `IndicatorPanes` builds, then the two price-pane overlays, then
   *  the plan. */
  protected readonly activeLayers = computed<ChartLayer[]>(() => {
    const data = this.data();
    if (!data) return [];
    const visible = this.visible();
    const layers: ChartLayer[] = [];
    if (data.indicators.macd && visible.macd) layers.push('macd');
    if (data.indicators.rsi && visible.rsi) layers.push('rsi');
    if (data.indicators.kc && visible.keltner) layers.push('keltner');
    if (data.volume_profile.length > 0 && visible.volumeProfile) layers.push('volumeProfile');
    if (data.levels && visible.plan) layers.push('plan');
    return layers;
  });

  /** Exactly the strings handed to `LegendPrimitive`'s base state: the fit
   *  notes verbatim from the payload, then the confirming method behind every
   *  drawn overlay. The crosshair readout is layered on top of this in
   *  `updateCrosshairLegend` — a mouse position is not part of the payload and
   *  has no business in a computed the store can read. */
  protected readonly legendLines = computed<string[]>(() => {
    const data = this.data();
    if (!data) return [];
    return [...data.notes, ...data.overlays.map((overlay) => overlay.source)];
  });

  constructor() {
    const destroyRef = inject(DestroyRef);

    effect(() => {
      const element = this.host().nativeElement;
      // untracked: creating the chart must not subscribe to `data`, or the next
      // refetch would rebuild the chart and reset the viewport.
      untracked(() => this.create(element));
    });

    effect(() => {
      const data = this.data();
      // Tracked, not read inside `render()`: toggling a layer must re-run this
      // effect the same way a refetched `data` does, or a hidden pane would
      // only disappear on the next trade change rather than immediately.
      const visible = this.visible();
      untracked(() => this.render(data, visible));
    });

    // v255: the R overlay follows the trade row, which every live quote
    // rewrites. It repaints alone -- no setData, no fitContent, no rebuild --
    // so the viewport stays where the reader left it (Review Focus 3).
    effect(() => {
      this.planLevels();
      this.basis();
      this.markers();
      this.shownBoxes();
      this.rOnPlot();
      const visible = this.visible();
      untracked(() => this.paintTrade(visible));
    });

    // v255 §4: the pill replaces the series' own last-value label while it
    // shows. Options only: no setData, no viewport change.
    effect(() => {
      const shown = this.pill() !== null;
      this.tick();
      this.viewport.isPhone();
      untracked(() => {
        this.candles?.applyOptions({ lastValueVisible: !shown });
        this.placePill();
      });
    });

    // v225: create() read the palette once. A theme flip re-reads it and
    // re-applies everything that copied a colour, so no pixel keeps the
    // other ground. untracked: data and layer changes stay render()'s job.
    effect(() => {
      this.theme.theme();
      untracked(() => this.restyle());
    });

    destroyRef.onDestroy(() => {
      this.marks = [];
      this.touch?.destroy();
      this.touch = null;
      this.chart?.remove();
      this.chart = null;
      this.candles = null;
      this.volume = null;
      this.planLines = null;
      this.overlays = null;
      this.panes = null;
      this.strategy = null;
      this.legend = null;
    });
  }

  private create(element: HTMLElement): void {
    if (this.chart) return;

    const palette = chartPalette();
    const chart = createChart(element, chartOptions(palette));
    this.chart = chart;

    // The pane's two series come from a shared factory rather than from here,
    // so that anything else drawing this chart — SR40's comparison harness —
    // gets the same options rather than a copy that drifts.
    const pane = createPricePane(
      chart,
      palette,
      () => this.levels,
      PANE_PRICE,
      () => this.extraPrices,
    );
    this.candles = pane.candles;
    this.volume = pane.volume;

    this.planLines = new PlanLines(this.candles);
    this.overlays = new BasicOverlays(chart, this.candles);
    this.panes = new IndicatorPanes(chart);
    this.strategy = new StrategyOverlay(this.candles);

    // Task 9's legend, attached to the price series like every other primitive
    // here. It starts empty; `render()` fills it the moment data arrives.
    this.legend = new LegendPrimitive(palette, []);
    this.candles.attachPrimitive(this.legend);
    // The library calls this on every pan, zoom and rescale; the price scale
    // has no change event of its own.
    this.candles.attachPrimitive({ updateAllViews: () => this.placePill() });

    chart.subscribeCrosshairMove((param) => this.onCrosshair(param));

    // §1.4: on touch, a horizontal drag moves the crosshair and a vertical
    // one scrolls the page (host `touch-action: pan-y`); pinch still zooms.
    if (!this.viewport.finePointer()) {
      chart.applyOptions({ handleScroll: { horzTouchDrag: false, vertTouchDrag: false } });
      this.touch = new TouchCrosshair(element, {
        show: (x) => this.crosshairAtX(x),
        move: (x) => this.crosshairAtX(x),
        clear: () => this.clearCrosshair(),
      });
    }
  }

  private render(data: ChartResponse | null, visible: Record<ChartLayer, boolean>): void {
    const candles = this.candles;
    const volume = this.volume;
    if (!candles || !volume) return;

    // A null payload is the state between two trades — the store drops `data`
    // the moment the trade id changes, deliberately, so that the previous
    // position's chart never sits under the new position's header. Clearing
    // both series is what makes that visible instead of stale.
    if (!data) {
      candles.setData([]);
      volume.setData([]);
      this.planLines?.detach();
      this.overlays?.detach();
      this.panes?.detach();
      this.strategy?.detach();
      this.legend?.setLines([]);
      this.levels = null;
      this.clearMarks();
      this.crosshair.set(null);
      return;
    }

    // `t` is an epoch in SECONDS, the one time type across this payload — the
    // overlay anchors SR39 draws are epochs too, and mixing them with
    // `YYYY-MM-DD` strings is how a shape lands a year from its candle while
    // rendering perfectly happily.
    candles.setData(
      data.ohlcv.map((bar) => ({
        time: bar.t as UTCTimestamp,
        open: bar.o,
        high: bar.h,
        low: bar.l,
        close: bar.c,
      })),
    );
    volume.setData(data.ohlcv.map((bar) => ({ time: bar.t as UTCTimestamp, value: bar.v })));

    this.paintLayers(data, visible);
    this.chart?.timeScale().fitContent();
  }

  /** Everything `render()` draws on top of the two price series, re-reading the
   *  palette each time — which is why a theme flip can re-run it alone, with no
   *  `setData` and no viewport change (v225). */
  private paintLayers(data: ChartResponse, visible: Record<ChartLayer, boolean>): void {
    // Each gate below hides a whole layer rather than dimming it: `indicators`
    // feeds `IndicatorPanes`, which omits a pane entirely when its key is
    // absent (the same path an indicator with too little history already
    // takes), so toggling a layer off reuses that "not drawn" behaviour
    // instead of inventing a second one.
    const indicators: ChartIndicators = {
      ...data.indicators,
      macd: visible.macd ? data.indicators.macd : undefined,
      rsi: visible.rsi ? data.indicators.rsi : undefined,
    };
    this.panes?.render(indicators, data.ohlcv, chartPalette());

    // `BasicOverlays` draws both the Keltner envelope and the volume profile
    // straight off `data`, so the same gate has to travel through a payload
    // rather than a parameter this module never took.
    const overlayData: ChartResponse = {
      ...data,
      indicators: { ...data.indicators, kc: visible.keltner ? data.indicators.kc : undefined },
      volume_profile: visible.volumeProfile ? data.volume_profile : [],
    };
    this.overlays?.render(overlayData, chartPalette());

    // The confirming-method overlays are not a `ChartLayer` — Decision 10's
    // toggle list is panes and context overlays, not the trade's own case for
    // existing — so they always draw, stop side dimmed by `overlayColor`.
    this.strategy?.render(data.overlays, chartPalette());
    this.renderPlan(data, visible.plan);
    this.legend?.setLines(this.legendLines());
    this.renderMarks();
  }

  private restyle(): void {
    if (!this.chart || !this.candles || !this.volume) return;
    const palette = chartPalette();
    this.chart.applyOptions(chartOptions(palette));
    applyPricePanePalette({ candles: this.candles, volume: this.volume }, palette);
    this.legend?.setPalette(palette);
    // No `fitContent`: a flip must not move the viewport.
    const data = this.data();
    if (data) this.paintLayers(data, this.visible());
  }

  /** The bands span the whole loaded frame, first bar to last, because risk and
   *  reward apply for as long as the position does — a band bounded by
   *  something narrower would claim the plan only held over those bars.
   *
   *  `levels: null` is a chart with no plan — a watchlist ticker rather than a
   *  position. The whole layer is then absent, which is not the same thing as
   *  a plan whose individual levels happen to be unset. Toggling the plan
   *  layer off takes the same path: `planVisible` folds into the same
   *  null-levels branch every other reason for "no plan" already uses. */
  private renderPlan(data: ChartResponse, planVisible: boolean): void {
    // Before the early return: an empty frame still has levels, and the field
    // is what the autoscale provider reads.
    this.levels = planVisible ? this.planLevels() : null;

    const first = data.ohlcv[0];
    const last = data.ohlcv[data.ohlcv.length - 1];
    if (!first || !last) {
      this.planLines?.detach();
      this.overlays?.detach();
      this.panes?.detach();
      this.strategy?.detach();
      this.levels = null;
      return;
    }
    this.planLines?.render(
      this.levels,
      chartPalette(),
      first.t as UTCTimestamp,
      last.t as UTCTimestamp,
      this.basis(),
      this.rOnPlot(),
    );
  }

  /** The R overlay alone: plan lines with R, fills and boxes. */
  private paintTrade(visible: Record<ChartLayer, boolean>): void {
    const data = this.data();
    if (!data || !this.candles) return;
    this.renderPlan(data, visible.plan);
    this.renderMarks();
  }

  /** Removed and redrawn every time, like `PlanLines` -- at most a dozen objects. */
  private renderMarks(): void {
    const candles = this.candles;
    this.clearMarks();
    if (!candles) return;
    const boxes = this.shownBoxes();
    this.extraPrices = excursionPrices(boxes);
    const specs = markSpecs(this.markers(), boxes, this.rOnPlot(), chartPalette());
    this.marks = [...boxes.map((b) => new BoxPrimitive(b.spec)), ...specs.map((s) => new MarkerPrimitive(s))];
    for (const mark of this.marks) candles.attachPrimitive(mark);
  }

  private clearMarks(): void {
    for (const mark of this.marks) this.candles?.detachPrimitive(mark);
    this.marks = [];
    this.extraPrices = [];
  }

  private barAt(time: Time | null | undefined): ChartBar | null {
    if (time === null || time === undefined) return null;
    return this.data()?.ohlcv.find((bar) => bar.t === time) ?? null;
  }

  private fieldsAt(bar: ChartBar): CrosshairFields {
    return crosshairFields(bar, this.trade(), this.basis(), this.planLevels());
  }

  /** The legend readout plus the card/strip fields for the bar under the crosshair. */
  private onCrosshair(param: MouseEventParams<Time>): void {
    this.updateCrosshairLegend(param);
    const bar = this.barAt(param.time);
    this.crosshair.set(bar ? this.fieldsAt(bar) : null);
    if (!bar || !param.point) return;
    this.placeCard(param.point.x, param.point.y);
  }

  /** A flipped card hangs left of its anchor, so on a narrow plot the anchor
   *  is held far enough right that the card does not leave the left edge. */
  private placeCard(x: number, y: number): void {
    const side = cardSide(x, this.host().nativeElement.clientWidth, CARD_WIDTH_PX);
    const anchor = side === 'left' ? Math.max(x, CARD_GAP_PX + CARD_WIDTH_PX) : x;
    this.card.set({ x: anchor, y, side });
  }

  /** Touch: the gesture says where; the fields are read here, not from the event. */
  private crosshairAtX(x: number): void {
    const chart = this.chart;
    const candles = this.candles;
    const bar = this.barAt(chart?.timeScale().coordinateToTime(x));
    if (!chart || !candles || !bar) return;
    chart.setCrosshairPosition(bar.c, bar.t as UTCTimestamp, candles);
    this.crosshair.set(this.fieldsAt(bar));
  }

  private clearCrosshair(): void {
    this.chart?.clearCrosshairPosition();
    this.crosshair.set(null);
  }

  private placePill(): void {
    untracked(() => {
      const price = this.pill() ? this.tick().price : null;
      this.pillAt.set(price === null ? null : this.pillSpot(price));
    });
  }

  /** Clamped into the price pane: a live price outside the loaded bars' scale
   *  still shows at the edge. On a phone left of the axis, so plan tags win (D5). */
  private pillSpot(price: number): { y: number; right: number } | null {
    const y = this.candles?.priceToCoordinate(price) ?? null;
    const height = this.paneHeight();
    if (y === null || height <= 0) return null;
    const right = this.viewport.isPhone() ? this.axisWidth() : 0;
    return { y: Math.max(PILL_HALF_PX, Math.min(y, height - PILL_HALF_PX)), right };
  }

  private paneHeight(): number {
    return this.chart?.panes()[PANE_PRICE]?.getHeight() ?? 0;
  }

  private axisWidth(): number {
    return this.chart?.priceScale('right').width() ?? 0;
  }

  /** TradingView's own behaviour: the legend's base lines (notes and drawn
   *  methods) plus a live OHLC readout for the bar under the crosshair, or
   *  none at all once the mouse leaves the pane. Cheap enough to call on every
   *  move — `LegendPrimitive.setLines` says so — so there is no debouncing. */
  private updateCrosshairLegend(param: MouseEventParams<Time>): void {
    const legend = this.legend;
    const candles = this.candles;
    if (!legend || !candles) return;

    const base = this.legendLines();
    const point = param.seriesData.get(candles) as BarData<Time> | undefined;
    if (!point || point.open === undefined) {
      legend.setLines(base);
      return;
    }
    const readout = `O ${point.open} H ${point.high} L ${point.low} C ${point.close}`;
    legend.setLines([readout, ...base]);
  }
}
