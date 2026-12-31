import type {
  IChartApi,
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesApi,
  ISeriesPrimitive,
  SeriesAttachedParameter,
  SeriesType,
  Time,
  UTCTimestamp,
} from 'lightweight-charts';

import { TICK_FALLBACK_PX, token, tokenPx } from '../chart-theme';
import { stackLabels } from '../fill-markers';

/**
 * A diamond at one point in price/time space.
 *
 * Two shapes need it: a `marker` (a zigzag pivot, which the PNG draws as a lone
 * diamond) and each pivot of a `trendline`, which shows which touches produced
 * the fit. Both are single points rather than levels — a pivot does not extend
 * anywhere, which is exactly why SR32 gave it its own `kind` instead of folding
 * it into a zero-length `horizontal`.
 *
 * A diamond rather than a dot, because the chart already uses round crosshair
 * markers and a pivot must not be mistaken for one.
 *
 * The marker is NOT `createSeriesMarkers`: the library's markers attach to a
 * bar of the series, and a pivot's price is its own — a marker snapped to a
 * bar's high or low would move it, quietly, to a price the server never sent.
 */

/** One label of a same-bar stack: where it hangs and on which side. */
export interface LabelPeer {
  price: number;
  above: boolean;
}

export interface MarkerSpec {
  /** Epoch seconds — the one time type in this payload. */
  time: number;
  price: number;
  color: string;
  /** Drawn around the diamond. SR40's walk found a `--pos` marker sitting on
   *  an up candle: same hue, four pixels, invisible. The overlay colour is
   *  fixed per SIDE, so it will land on a candle of its own colour regularly —
   *  the outline is what keeps the pivot readable when it does. */
  outline?: string;
  /** Half-diagonal, in CSS pixels. */
  size?: number;
  /** v255 §1.2: the fill's text (`Buy 142.10`, `Target 1 ½ +2.0R`). */
  text?: string;
  /** False hides the text, keeps the diamond (phone, D5). Default true. */
  textVisible?: boolean;
  /** CSS px to the label centre, negative above. Ignored when `stack` is set. */
  labelOffsetPx?: number;
  /** Every label on this bar, this one at `index`. Pushed apart inside
   *  `draw()`, because only there is the price scale the live one. */
  stack?: { peers: readonly LabelPeer[]; index: number };
}

const DEFAULT_SIZE = 5;
/** One label line, in CSS px: the default offset and the stacking gap. */
const LABEL_PX = 14;
/** The label's outline stroke, in CSS px. */
const HALO_PX = 3;

/** A label centred on its bar, pulled inside the pane so the price axis cannot
 *  cut it. A marker outside the pane keeps its label with it. */
function labelX(x: number, textWidth: number, paneWidth: number): number {
  if (x < 0 || x > paneWidth) return x;
  const half = textWidth / 2 + HALO_PX;
  return Math.min(Math.max(x, half), paneWidth - half);
}

class MarkerRenderer implements IPrimitivePaneRenderer {
  constructor(
    private readonly spec: MarkerSpec,
    private readonly chart: () => IChartApi | null,
    private readonly series: () => ISeriesApi<SeriesType> | null,
  ) {}

  draw(target: {
    useBitmapCoordinateSpace: (
      cb: (scope: {
        context: CanvasRenderingContext2D;
        horizontalPixelRatio: number;
        verticalPixelRatio: number;
      }) => void,
    ) => void;
    useMediaCoordinateSpace: (
      cb: (scope: { context: CanvasRenderingContext2D; mediaSize: { width: number } }) => void,
    ) => void;
  }): void {
    const chart = this.chart();
    const series = this.series();
    if (!chart || !series) return;

    const x = chart.timeScale().timeToCoordinate(this.spec.time as UTCTimestamp);
    const y = series.priceToCoordinate(this.spec.price);
    // Scrolled off screen. The ordinary state of a pivot outside the window.
    if (x === null || y === null) return;

    target.useBitmapCoordinateSpace(({ context, horizontalPixelRatio, verticalPixelRatio }) => {
      const size = this.spec.size ?? DEFAULT_SIZE;
      const cx = x * horizontalPixelRatio;
      const cy = y * verticalPixelRatio;
      // Scaled per axis, not by one ratio: SR34 measured the two differing on
      // this machine, and using either alone skews the diamond.
      const dx = size * horizontalPixelRatio;
      const dy = size * verticalPixelRatio;

      context.save();
      context.fillStyle = this.spec.color;
      context.beginPath();
      context.moveTo(cx, cy - dy);
      context.lineTo(cx + dx, cy);
      context.lineTo(cx, cy + dy);
      context.lineTo(cx - dx, cy);
      context.closePath();
      context.fill();
      if (this.spec.outline) {
        context.strokeStyle = this.spec.outline;
        context.lineWidth = 1.5 * horizontalPixelRatio;
        context.stroke();
      }
      context.restore();
    });

    const text = this.spec.text;
    if (!text || this.spec.textVisible === false) return;
    const labelY = this.labelY(series, y);
    target.useMediaCoordinateSpace(({ context, mediaSize }) => {
      context.save();
      context.font = `${tokenPx('--text-micro', TICK_FALLBACK_PX)}px ${token('--font-sans') || 'sans-serif'}`;
      context.textAlign = 'center';
      context.textBaseline = 'middle';
      const textX = labelX(x, context.measureText(text).width, mediaSize.width);
      if (this.spec.outline) {
        context.strokeStyle = this.spec.outline;
        context.lineWidth = HALO_PX;
        context.strokeText(text, textX, labelY);
      }
      context.fillStyle = this.spec.color;
      context.fillText(text, textX, labelY);
      context.restore();
    });
  }

  private labelY(series: ISeriesApi<SeriesType>, y: number): number {
    const stack = this.spec.stack;
    if (!stack) return y + (this.spec.labelOffsetPx ?? -LABEL_PX);
    const wanted = stack.peers.map(
      (p) => (series.priceToCoordinate(p.price) ?? y) + (p.above ? -LABEL_PX : LABEL_PX),
    );
    return stackLabels(wanted, LABEL_PX)[stack.index];
  }
}

class MarkerPaneView implements IPrimitivePaneView {
  private readonly renderer_: MarkerRenderer;

  constructor(
    spec: MarkerSpec,
    chart: () => IChartApi | null,
    series: () => ISeriesApi<SeriesType> | null,
  ) {
    this.renderer_ = new MarkerRenderer(spec, chart, series);
  }

  /** In front: a pivot marks a specific bar, and behind the candle it marks it
   *  would be invisible. */
  zOrder(): 'top' {
    return 'top';
  }

  renderer(): IPrimitivePaneRenderer {
    return this.renderer_;
  }
}

export class MarkerPrimitive implements ISeriesPrimitive<Time> {
  private chart: IChartApi | null = null;
  private series: ISeriesApi<SeriesType> | null = null;
  private readonly views: MarkerPaneView[];

  constructor(readonly spec: MarkerSpec) {
    this.views = [
      new MarkerPaneView(
        spec,
        () => this.chart,
        () => this.series,
      ),
    ];
  }

  attached(param: SeriesAttachedParameter<Time>): void {
    this.chart = param.chart;
    this.series = param.series as ISeriesApi<SeriesType>;
  }

  detached(): void {
    this.chart = null;
    this.series = null;
  }

  updateAllViews(): void {}

  paneViews(): readonly IPrimitivePaneView[] {
    return this.views;
  }
}
