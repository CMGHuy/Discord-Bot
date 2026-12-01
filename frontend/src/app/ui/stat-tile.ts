import { ChangeDetectionStrategy, Component, computed, inject, input } from '@angular/core';

import { PreferencesStore } from '../stores/preferences.store';
import { Hint } from './hint';
import { Sparkline } from './sparkline';
import { CountUp } from './motion/count-up';
import { formatFigureText, parseFigureText } from './motion/figure-text';

/**
 * The smallest sample a derived metric may be read from without a warning.
 *
 * 30 is not a law of statistics; it is the point below which this book's
 * per-strategy and per-horizon slices have historically flipped sign on one
 * more trade. R11-04 makes it a setting — until then it is a constant, so the
 * primitive can ship in wave 1 ahead of the control that tunes it.
 */
export const MIN_SAMPLE_N = 30;

export type StatTone = 'neutral' | 'pos' | 'neg';

/**
 * v194 B8 -- how every performance figure states its basis (spec hint copy
 * rule): paper fills, no costs modelled, before tax. One string, so the Risk
 * and Analytics tiles cannot drift apart.
 */
export const PERFORMANCE_CAVEAT =
  'Paper trades (simulated fills), gross of commissions and slippage, pre-tax.';

/**
 * One metric, its label, and its sample size — spec v85 D23.
 *
 * The sample size is not decoration and not a tooltip. A win rate of 68% over
 * seven trades and one over four hundred are different claims, and a tile that
 * renders them identically is the correctness bug this component exists to
 * prevent. Below `MIN_SAMPLE_N` the tile de-emphasises itself and says how many
 * more closed trades it needs — the figure is still shown, because hiding it
 * would stop you watching a young strategy develop.
 *
 * `value` is pre-formatted by the caller. This component never formats a
 * number: the pages that use it disagree about units (R, %, currency) and a
 * formatter here would have to learn all of them.
 */
@Component({
  selector: 'sb-stat-tile',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Hint, Sparkline, CountUp],
  template: `
    <div class="tile" [class.thin]="thin()" [class]="tone()">
      <div class="label-row">
        <div class="label sb-label">{{ label() }}</div>
        @if (about(); as text) { <sb-hint [text]="text" [label]="'About ' + label()" /> }
      </div>
      <div class="value" [sbCountUp]="countValue()" [countFormat]="countFormat()"
           [countKey]="'stat:' + label()" [countAbsent]="value() ?? '—'"></div>
      @if (secondary()) { <div class="secondary num">{{ secondary() }}</div> }
      @if (sample() !== null) {
        <div class="sample">
          N={{ sample() }}@if (thin()) {<span class="flag"> · thin sample, {{ shortfall() }} more needed</span>}
        </div>
      }
      @if (hint()) {
        <div class="hint">{{ hint() }}</div>
      }
      @if (trend(); as points) { <sb-sparkline [points]="points" [label]="label() + ' trend'" /> }
    </div>
  `,
  styleUrl: './stat-tile.component.scss',
})
export class StatTile {
  private readonly preferences = inject(PreferencesStore);
  readonly label = input.required<string>();
  readonly value = input.required<string | null>();
  readonly sample = input<number | null>(null);
  readonly tone = input<StatTone>('neutral');
  readonly hint = input<string | undefined>(undefined);
  /** v194 B8 -- the tile's definition, population and caveat, behind an
   *  `sb-hint` beside the label. `hint` stays the always-visible line. */
  readonly about = input<string | undefined>(undefined);
  readonly secondary = input<string | null>(null);
  readonly trend = input<readonly number[] | null>(null);

  /**
   * v168 count-up. `value` arrives pre-formatted (this component never formats
   * a number, see the class comment), so the number is read back out of the
   * text and the text rebuilt around each counted value. Text with no number
   * in it has nothing to count and shows as it is, through `countAbsent`.
   */
  private readonly parsed = computed(() => parseFigureText(this.value()));
  protected readonly countValue = computed(() => this.parsed()?.value ?? null);
  protected readonly countFormat = computed(() => {
    const parts = this.parsed();
    return (value: number) => (parts ? formatFigureText(parts, value) : String(value));
  });

  protected readonly thin = computed(() => {
    const n = this.sample();
    return n !== null && n < this.minimumSample();
  });

  private readonly minimumSample = computed(() => {
    const value = this.preferences.values()['minSampleN'];
    return typeof value === 'number' && Number.isInteger(value) && value > 0
      ? value
      : MIN_SAMPLE_N;
  });

  /** v194 A3: how many more closed trades before the figure is worth
   *  reading -- printed inline beside "thin sample" (it used to hide in a
   *  native title a phone never shows). */
  protected readonly shortfall = computed(() => {
    const n = this.sample();
    return n === null ? 0 : Math.max(0, this.minimumSample() - n);
  });
}
