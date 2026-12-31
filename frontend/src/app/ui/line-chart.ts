import { date, fixed } from './format';
import { ChangeDetectionStrategy, Component, ElementRef, computed, input, signal, viewChild } from '@angular/core';

import { token } from './chart/chart-frame';
import { SVG_CHART_TOKENS, themedToken } from './chart/chart-theme';
import { chartWidth } from './chart/chart-width';
import { axisGutter, lineChartTicks } from './chart/svg-axis';

export interface LineChartPoint {
  date: string;
  /** null = no observation, drawn as a gap. */
  value: number | null;
  day?: number | null;
  flag?: string;
}

export interface LineChartSeries {
  name: string;
  points: LineChartPoint[];
  color?: string;
  dashed?: boolean;
}

/** Maps an ISO date string to 0-1, linear in TIME, not in array index --
 *  unevenly-spaced dates (a weekly rolling-return point beside a monthly
 *  calendar-return one) must not be drawn as if they were evenly spaced. */
export function lineChartXScale(dates: readonly string[]): (date: string) => number {
  const times = dates.map((d) => new Date(d).getTime());
  const min = Math.min(...times);
  const max = Math.max(...times);
  const span = max - min;
  return (date: string) => (span === 0 ? 0 : (new Date(date).getTime() - min) / span);
}

/** Maps a value to 0-1. An explicit `domain` (e.g. a fixed 0-100 win-rate
 *  axis) wins over the auto min/max of `values` -- see the Calibration
 *  decile chart, which needs an ABSOLUTE scale so an 80% reference line
 *  means the same thing regardless of which decile happens to be tallest. */
export function lineChartYScale(
  values: readonly number[],
  domain?: { min: number; max: number },
): (value: number) => number {
  const min = domain?.min ?? Math.min(...values);
  const max = domain?.max ?? Math.max(...values);
  const span = max - min;
  // A flat series has no range to scale into. Drawn at the middle rather
  // than the top or bottom, where it would read as an extreme -- same rule
  // sparkline.ts's y() already applies.
  return (value: number) => (span === 0 ? 0.5 : (value - min) / span);
}

/** One series' SVG path, in a 0-1 x 0-1 coordinate space the component
 *  scales into its actual viewBox. */
export function seriesPath(
  series: LineChartSeries,
  xScale: (date: string) => number,
  yScale: (value: number) => number,
): string {
  const commands: string[] = [];
  let pen = false;
  for (const point of series.points) {
    if (point.value === null) {
      pen = false;
      continue;
    }
    const x = xScale(point.date).toFixed(4);
    const y = (1 - yScale(point.value)).toFixed(4); // SVG y grows downward
    commands.push(`${pen ? 'L' : 'M'} ${x} ${y}`);
    pen = true;
  }
  return commands.join(' ');
}

/**
 * Series colours, read from the token namespace rather than declared here.
 *
 * These were eight raw hexes — the only colours in the app outside
 * _tokens.scss, and unharmonised with the valence law: nothing stopped one of
 * them drifting into green, on a screen where green means gain.
 *
 * Read through `token()` (`chart-frame.ts`) because an SVG stroke needs a
 * resolved value, not a `var()`. `test-setup.ts` injects _tokens.scss into the
 * test document, so this resolves under vitest too.
 */
// Six, not eight (v80 D2). A seventh series wraps back to --chart-1 here;
// a chart that genuinely needs more should fold the tail into "Other"
// before it reaches this component.
const SERIES = Array.from({ length: 6 }, (_, i) => `--chart-${i + 1}`);

function seriesColour(index: number): string {
  return token(SERIES[index % SERIES.length]);
}

/** First-paint width (and jsdom's); the drawing then takes its box's own width. */
const FALLBACK_W = 600;
const H = 172, TOP = 20, BOTTOM = 22, RIGHT = 8;
/** From this plot width a third date fits between the two ends. */
const MID_DATE_MIN_W = 360;

/** The dates the x axis names: both ends, and the one nearest the middle where it fits clear of them. */
function axisDates(dates: readonly string[], xScale: (date: string) => number, plotWidth: number): string[] {
  if (dates.length < 2) return [...dates];
  const ends = [dates[0], dates[dates.length - 1]];
  if (plotWidth < MID_DATE_MIN_W) return ends;
  const off = (d: string) => Math.abs(xScale(d) - 0.5);
  const mid = dates.reduce((best, d) => (off(d) < off(best) ? d : best));
  return off(mid) <= 0.15 ? [ends[0], mid, ends[1]] : ends;
}

/**
 * A multi-series time chart with a shared axis, a legend past one series,
 * and an optional fixed reference line -- built once for the three "over
 * time" Performance panels (Task 4, 9, 11) and the restored Calibration
 * decile chart (Task 8), rather than three bespoke SVGs. Neither existing
 * primitive fit: `Sparkline` is a deliberately unlabelled 100x24 single
 * series (its own doc comment), `Histogram` is bars only.
 *
 * No animation on data change (spec 3's "no card-flash on refresh" rule) --
 * a value updates in place, same as every other live figure in this app.
 */
@Component({
  selector: 'sb-line-chart',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[style.--chart-stroke-w]': 'chartStrokeW', '[style.--chart-stroke-thin]': 'chartStrokeThin' },
  template: `
    @if (hasData()) {
      <div class="plot" #plot>
      <svg [attr.viewBox]="'0 0 ' + w() + ' ' + h" width="100%" [attr.height]="h" role="img"
           [attr.aria-label]="unit() + ' over time'"
           (pointermove)="onPointerMove($event)" (pointerdown)="onPointerMove($event)" (pointerleave)="onPointerLeave($event)">
        <text class="unit" x="0" y="12">{{ unit() }}</text>
        @for (t of yTicks(); track t.value) {
          <line class="grid" [attr.x1]="left()" [attr.x2]="w() - right" [attr.y1]="t.y" [attr.y2]="t.y" />
          <text class="tick y" [attr.x]="left() - 6" [attr.y]="t.y + 4" text-anchor="end">{{ t.label }}</text>
        }
        <line class="axis" [attr.x1]="left()" [attr.x2]="left()" [attr.y1]="top" [attr.y2]="h - bottom" />
        <line class="axis" [attr.x1]="left()" [attr.x2]="w() - right" [attr.y1]="h - bottom" [attr.y2]="h - bottom" />
        @for (t of xTicks(); track t.date) {
          <text class="tick x" [attr.x]="t.x" [attr.y]="h - 6" [attr.text-anchor]="t.anchor">{{ t.label }}</text>
        }
        @if (referenceY(); as y) {
          <line class="reference" [attr.x1]="left()" [attr.x2]="w() - right" [attr.y1]="y" [attr.y2]="y" />
        }
        @if (zeroY(); as y) {
          <line class="zero" [attr.x1]="left()" [attr.x2]="w() - right" [attr.y1]="y" [attr.y2]="y" />
        }
        @for (series of series(); track series.name; let i = $index) {
          <path class="series" [attr.d]="pathFor(series)"
                [attr.stroke]="colorOf(series, i)" [attr.stroke-dasharray]="series.dashed ? '6 4' : null" fill="none" />
        }
      </svg>
      </div>
      @if (tooltipRows().length) {
        <div class="tooltip">
          <strong>{{ tooltipDate() }}</strong>
          @for (row of tooltipRows(); track row.name) {
            <div>{{ row.text }}</div>
          }
        </div>
      }
      @if (series().length > 1) {
        <div class="legend">
          @for (series of series(); track series.name; let i = $index) {
            <span class="entry">
              <i [class.dashed]="!!series.dashed"
                  [style.background]="series.dashed ? null : colorOf(series, i)"
                  [style.border-top-color]="colorOf(series, i)"></i>{{ series.name }}
            </span>
          }
        </div>
      }
    } @else {
      <p class="empty">No data to chart.</p>
    }
  `,
  styleUrl: './line-chart.component.scss',
})
export class LineChart {
  protected readonly chartStrokeW = SVG_CHART_TOKENS.strokeWidth;
  protected readonly chartStrokeThin = SVG_CHART_TOKENS.strokeWidthThin;
  readonly series = input.required<readonly LineChartSeries[]>();
  readonly yDomain = input<{ min: number; max: number } | null>(null);
  readonly referenceLine = input<number | null>(null);
  /** v208: opt-in 0 baseline, independent of the existing reference line. */
  readonly zeroLine = input(false);
  readonly valueFormat = input<(value: number) => string>((v) => fixed(v, 2));

  readonly hoverDetail = input(false);

  protected readonly hasData = computed(() =>
    this.series().some((s) => s.points.some((p) => p.value !== null)),
  );

  private readonly allDates = computed(() =>
    this.series().flatMap((s) => s.points.map((p) => p.date)),
  );
  private readonly allValues = computed(() =>
    this.series().flatMap((s) => s.points.flatMap((p) => p.value === null ? [] : [p.value])),
  );

  private readonly xScale = computed(() => lineChartXScale(this.allDates()));
  private readonly yScale = computed(() =>
    lineChartYScale(this.allValues(), this.yDomain() ?? undefined),
  );

  /** What the y axis counts, in words: "ExpR (R)", "Trades won (%)". */
  readonly unit = input.required<string>();

  private readonly plot = viewChild<ElementRef<HTMLElement>>('plot');
  protected readonly w = chartWidth(() => this.plot()?.nativeElement, FALLBACK_W);
  protected readonly h = H;
  protected readonly top = TOP;
  protected readonly bottom = BOTTOM;
  protected readonly right = RIGHT;

  private readonly domain = computed(() =>
    this.yDomain() ?? { min: Math.min(...this.allValues()), max: Math.max(...this.allValues()) });
  /** A range finer than the caller's format repeats a figure: one tick per figure. */
  protected readonly yTicks = computed(() => {
    const ticks = lineChartTicks(this.domain().min, this.domain().max)
      .map((value) => ({ value, y: this.y(value), label: this.valueFormat()(value) }));
    return ticks.filter((t, i) => t.label !== ticks[i - 1]?.label);
  });
  protected readonly left = computed(() => axisGutter(this.yTicks().map((t) => t.label)));
  /** The px each side of the plot, for a strip that shares its dates (`sb-exposure-strip`). */
  readonly plotInset = computed(() => ({ left: this.left(), right: RIGHT }));

  private readonly sortedDates = computed(() =>
    [...new Set(this.allDates())].sort((a, b) => new Date(a).getTime() - new Date(b).getTime()));
  protected readonly xTicks = computed(() => {
    const dates = axisDates(this.sortedDates(), this.xScale(), this.w() - this.left() - RIGHT);
    return dates.map((d, i) => ({
      date: d, label: date(d), x: this.x(this.xScale()(d)),
      anchor: i === 0 ? 'start' : i === dates.length - 1 ? 'end' : 'middle',
    }));
  });

  protected readonly referenceY = computed(() => this.lineY(this.referenceLine()));
  protected readonly zeroY = computed(() => this.lineY(this.zeroLine() ? 0 : null));

  private x(fraction: number): number {
    return this.left() + fraction * (this.w() - this.left() - RIGHT);
  }
  private y(value: number): number {
    return TOP + (1 - this.yScale()(value)) * (H - TOP - BOTTOM);
  }
  /** A fixed line's height, or null when the axis does not reach its value. */
  private lineY(value: number | null): number | null {
    const { min, max } = this.domain();
    return value === null || value < min || value > max ? null : this.y(value);
  }

  protected pathFor(series: LineChartSeries): string {
    const plotHeight = H - TOP - BOTTOM;
    return seriesPath(series, this.xScale(), this.yScale()).replace(/([ML]) ([\d.]+) ([\d.]+)/g, (_, cmd, x, y) =>
      `${cmd} ${this.x(Number(x)).toFixed(2)} ${(TOP + Number(y) * plotHeight).toFixed(2)}`);
  }

  /** An explicit token wins; a lone series is the neutral line (v246 §A3,
   *  the accent); several series take the categorical palette by index. */
  protected colorOf(series: LineChartSeries, index: number): string {
    if (series.color) return token(series.color);
    return this.series().length === 1 ? themedToken(SVG_CHART_TOKENS.line) : seriesColour(index);
  }

  protected readonly hoverIndex = signal<number | null>(null);

  // getBoundingClientRect() is unavailable in jsdom's layout-less
  // environment (same trap this repo already documents for width-dependent
  // tests elsewhere), so this reads clientX relative to the element's own
  // bounding box at pointer time -- the spec only asserts the tooltip's
  // PRESENCE and CONTENT, never a pixel position, for exactly that reason.
  protected onPointerMove(event: PointerEvent): void {
    const dates = this.sortedDates();
    if (dates.length === 0) return;
    const rect = (event.currentTarget as SVGSVGElement).getBoundingClientRect();
    const plotWidth = rect.width - this.left() - RIGHT;
    const fraction = rect.width > 0 ? (event.clientX - rect.left - this.left()) / plotWidth : 0;
    const off = (d: string) => Math.abs(this.xScale()(d) - fraction);
    this.hoverIndex.set(dates.reduce((best, d, i) => (off(d) < off(dates[best]) ? i : best), 0));
  }

  protected onPointerLeave(event: PointerEvent): void {
    if (event.pointerType !== 'touch') this.hoverIndex.set(null);
  }

  protected readonly tooltipDate = computed(() => {
    const index = this.hoverIndex();
    return index === null ? null : this.sortedDates()[index];
  });

  protected readonly tooltipRows = computed(() => {
    const hovered = this.tooltipDate();
    if (hovered === null) return [];
    const detail = this.hoverDetail();
    return this.series().flatMap((series) => {
      const point = series.points.find((p) => p.date === hovered);
      if (!detail && (point === undefined || point.value === null)) return [];
      let text = `${series.name}: ${point?.value == null ? '—' : this.valueFormat()(point.value)}`;
      if (detail && typeof point?.day === 'number') text += ` (day ${this.valueFormat()(point.day)})`;
      if (detail && point?.flag) text += ` · ${point.flag}`;
      return [{ name: series.name, text }];
    });
  });
}
