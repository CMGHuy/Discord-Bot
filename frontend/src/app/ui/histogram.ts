import { ChangeDetectionStrategy, Component, computed, input, signal } from '@angular/core';

import { SVG_CHART_TOKENS } from './chart/chart-theme';
import { ChartTooltip, HoverState, hoverPosition } from './chart-tooltip';

/** One bar: a bin's label and how many observations fell in it. */
export interface HistogramBin {
  label: string;
  count: number;
}

/**
 * A distribution, as horizontal bars.
 *
 * **Horizontal, and bars.** The bin labels are the axis — "-1.0R", "0-2 days" —
 * and a vertical histogram sets them on their side or drops every other one.
 * Bars rather than a line because the bins are discrete buckets, and rather
 * than a pie because a pie cannot show an ordered scale at all: the whole
 * finding in a P&L or R-multiple distribution is its SHAPE, a cluster of small
 * losses with a tail of larger wins, and shape needs an ordered axis.
 *
 * Bars are scaled against the tallest bin, not against the total. Against the
 * total, a bin holding two trades out of ninety is two percent of the track and
 * invisible — which is exactly the tail worth seeing.
 *
 * `negative` marks which bins are losses. It is a predicate rather than a
 * colour so no component has to know the token names, and the labels carry
 * their own sign, so colour is never the only cue.
 */
@Component({
  selector: 'sb-histogram',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[style.--chart-stroke-thin]': 'chartStrokeThin', '[style.--chart-bar-gap]': 'chartBarGap' },
  imports: [ChartTooltip],
  template: `
    <div class="wrap" #host>
      @if (referenceLine(); as ref) {
        <div class="track-col">
          <div class="reference-line" [style.left.%]="referenceLeft()"></div>
        </div>
      }
      <ul>
        @for (bin of bins(); track bin.label) {
          <li class="sb-hit" tabindex="0" (pointermove)="show($event, bin, host)" (focus)="show($event, bin, host)" (pointerleave)="hover.set(null)" (blur)="hover.set(null)">
            <span class="label num">{{ bin.label }}</span>
            <span class="track">
              <span
                class="fill"
                [class.negative]="isNegative()(bin)"
                [style.width.%]="width(bin.count)"
              ></span>
            </span>
            <span class="count num">{{ bin.count }}</span>
          </li>
        }
      </ul>
      <sb-chart-tooltip [state]="hover()" [hostWidth]="host.clientWidth" />
    </div>
  `,
  styleUrl: './histogram.component.scss',
})
export class Histogram {
  protected readonly chartStrokeThin = SVG_CHART_TOKENS.strokeWidthThin;
  protected readonly chartBarGap = SVG_CHART_TOKENS.barGap;
  readonly bins = input.required<readonly HistogramBin[]>();

  /** Defaults to "a label starting with a minus sign", which covers every
   *  signed-scale histogram here. A caller whose bins are not signed passes
   *  its own predicate, or accepts that nothing is marked as a loss. */
  readonly isNegative = input<(bin: HistogramBin) => boolean>((bin) =>
    /^[-−]/.test(bin.label),
  );

  /** A fixed scale ceiling. Wins over the default scale-to-tallest-bin --
   *  needed by the Calibration decile chart, where two deciles at 60% and
   *  85% win rate must scale against an absolute 100, not against each
   *  other (which would understate a genuinely bad decile next to a worse
   *  one). */
  readonly max = input<number | null>(null);

  /** A dashed line drawn across every bar's track, at this value against
   *  the active scale (`max` when given, else the tallest bin). */
  readonly referenceLine = input<number | null>(null);
  protected readonly hover = signal<HoverState | null>(null);

  private readonly tallest = computed(
    () => this.max() ?? Math.max(...this.bins().map((bin) => bin.count), 1),
  );

  protected width(count: number): number {
    return (count / this.tallest()) * 100;
  }

  protected referenceLeft(): number {
    const ref = this.referenceLine();
    return ref === null ? 0 : (ref / this.tallest()) * 100;
  }
  protected show(event: PointerEvent | FocusEvent, bin: HistogramBin, host: HTMLElement): void {
    this.hover.set({ ...hoverPosition(event, host), title: bin.label, rows: [{ label: 'observations', value: String(bin.count) }] });
  }
}
