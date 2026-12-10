import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { CrosshairFields, crosshairLines } from './crosshair-info';

/** The card's width in CSS px; `TradeChart` passes it to `cardSide`. */
export const CARD_WIDTH_PX = 260;

/**
 * v255 §1.4 / D5 -- the touch and compact surface: a fixed strip above the
 * price pane, never over the plot. Line one is the plan with R (on a phone
 * also the marker and box text the plot leaves out); line two the crosshair
 * reading. The live region is always present so a reading is announced.
 */
@Component({
  selector: 'sb-chart-info-strip',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './chart-info.info-strip.component.scss',
  template: `
    @if (planStrip(); as plan) { <p class="plan">{{ plan }}</p> }
    <p class="reading" aria-live="polite">{{ reading() }}</p>
  `,
})
export class ChartInfoStrip {
  readonly fields = input<CrosshairFields | null>(null);
  readonly planStrip = input<string | null>(null);

  protected readonly reading = computed(() => {
    const f = this.fields();
    return f ? crosshairLines(f).join(' · ') : '';
  });
}

/** v255 §1.4 -- the desktop card: follows the crosshair, flips at the edge. */
@Component({
  selector: 'sb-chart-card',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './chart-info.card.component.scss',
  host: {
    'aria-hidden': 'true',
    '[class.left]': "side() === 'left'",
    '[style.left.px]': 'x()',
    '[style.top.px]': 'y()',
  },
  template: `@for (line of lines(); track $index) { <span class="line">{{ line }}</span> }`,
})
export class ChartCard {
  readonly fields = input.required<CrosshairFields>();
  readonly x = input(0);
  readonly y = input(0);
  readonly side = input<'left' | 'right'>('right');

  protected readonly lines = computed(() => crosshairLines(this.fields()));
}
