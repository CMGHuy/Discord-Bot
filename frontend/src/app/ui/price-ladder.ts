import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { num, rMultiple } from './format';
import { LadderGeometry } from './price-ladder.geometry';

/**
 * v277 §2.4: what a screen reader hears for the ladder. It is the only place the two levels are named: their figures
 * are printed by the Plan column's `sb-plan-cell` (correction 5: not a second copy beside the bar).
 */
export function ladderSummary(g: LadderGeometry): string {
  const parts: string[] = [];
  if (g.left) parts.push(`${g.left.label} ${num(g.left.price)}`);
  if (g.right) parts.push(`${g.right.label} ${num(g.right.price)}`);
  if (g.pricePct === null) parts.push('no price');
  else parts.push(`${g.marker === 'hollow' ? 'previous close' : 'price'} at ${g.pricePct}% of the way`);
  const head = parts.join(', ');
  return g.notes.length ? `${head}. ${g.notes.join('. ')}` : head;
}

/**
 * The stop-to-target ladder (v277 §2.4, correction 5). It draws `ladderGeometry`'s answer and computes nothing: the
 * stop is the left end and the target the right for longs and shorts alike, a price past either end sits on that end
 * with a cap and the words, a previous close is a hollow neutral marker, and no price draws no marker. Live R, when the
 * host passes it, sits beside the bar. Nothing here moves (§2.6).
 */
@Component({
  selector: 'sb-price-ladder',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[attr.data-kind]': 'geometry().kind' },
  template: `
    @let g = geometry();
    <span class="track" role="img" [attr.aria-label]="summary()">
      @if (g.past === 'stop') {
        <span class="cap cap-stop" aria-hidden="true"></span>
      }
      @if (g.entryPct !== null) {
        <span class="tick" [style.left.%]="g.entryPct" aria-hidden="true"></span>
      }
      @if (g.marker !== 'none') {
        <span class="marker" [class.live]="g.marker === 'live'" [class.hollow]="g.marker === 'hollow'"
              [style.left.%]="g.pricePct" aria-hidden="true"></span>
      }
      @if (g.past === 'target') {
        <span class="cap cap-target" aria-hidden="true"></span>
      }
    </span>
    @if (g.notes.length) {
      <span class="notes">{{ g.notes.join(' · ') }}</span>
    }
    @if (r(); as text) {
      <span class="r">{{ text }}</span>
    }
  `,
  styleUrl: './price-ladder.component.scss',
})
export class PriceLadder {
  readonly geometry = input.required<LadderGeometry>();
  readonly liveR = input<number | null>(null);

  protected readonly summary = computed(() => ladderSummary(this.geometry()));
  protected readonly r = computed(() => {
    const value = this.liveR();
    return value === null ? null : rMultiple(value);
  });
}
