import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { Flash } from './flash';
import { ABSENT, fixed } from './format';
import { Icon } from './icon';
import { MetricTone } from './metric-card';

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
  imports: [Flash, Icon],
  template: `
    <div class="chip">
      <span class="label">@if (cautioned()) {<sb-icon class="glyph" name="risk" title="" />}{{ label() }}</span>
      <span class="value num" [class]="valueClass()" [sbFlash]="value()">{{ shown() }}</span>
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

  /** v277 §2.6: the value as printed; `null` is the em dash, matching `MetricCard`. */
  protected readonly shown = computed(() => {
    const value = this.value();
    return value === null ? ABSENT : `${fixed(value, this.decimals())}${this.unit()}`;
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
