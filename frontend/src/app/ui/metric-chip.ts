import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { fixed } from './format';
import { Icon } from './icon';
import { MetricTone } from './metric-card';
import { CountUp } from './motion/count-up';

/**
 * Deprecated (v80 D4): use `sb-figure` inside an `sb-figure-strip`.
 *
 * One number with a label, compact. The Dashboard's secondary tier.
 *
 * The same data as `MetricCard` in a fraction of the space — hierarchy comes
 * from size rather than from culling (design system Decision 2). Three cards
 * carry the daily numbers and six of these carry the rest; nine equal cards is
 * what made the old dashboard unreadable.
 */
@Component({
  selector: 'sb-metric-chip',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [CountUp, Icon],
  template: `
    <div class="chip">
      <span class="label">@if (cautioned()) {<sb-icon class="glyph" name="risk" title="" />}{{ label() }}</span>
      <span class="value num" [class]="valueClass()" [sbCountUp]="value()"
            [countFormat]="format()" [countKey]="'chip:' + label()"></span>
    </div>
  `,
  styleUrl: './metric-chip.component.scss',
})
export class MetricChip {
  readonly label = input.required<string>();
  readonly value = input.required<number | null>();
  readonly tone = input<MetricTone>('plain');
  readonly unit = input('');
  readonly decimals = input(2);

  /** The value's text for any number; `null` is CountUp's em dash, matching
   *  `MetricCard`: a metric with no value yet is not a metric that is zero. */
  protected readonly format = computed(() => {
    const decimals = this.decimals();
    const unit = this.unit();
    return (value: number) => `${fixed(value, decimals)}${unit}`;
  });

  protected readonly valueClass = computed(() => {
    const value = this.value();
    if (value === null) return 'absent';
    if (this.tone() === 'caution') return 'warn';
    if (this.tone() !== 'pnl') return '';
    // Exactly zero is neither a profit nor a loss.
    if (value > 0) return 'pos';
    if (value < 0) return 'neg';
    return '';
  });

  /** v277 §1.2: a caution figure names itself with the warning glyph, never colour alone. */
  protected readonly cautioned = computed(() => this.valueClass().split(' ').includes('warn'));
}
