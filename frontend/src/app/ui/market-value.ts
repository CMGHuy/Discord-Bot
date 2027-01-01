import { ChangeDetectionStrategy, Component, computed, inject, input } from '@angular/core';

import { MarketStatus } from '../api/models';
import { LiveValuesStore } from '../stores/live-values.store';
import { marketAgeLabel } from './age-hint';
import { isOldPrice } from './attention/attention';
import { CLOCK } from './clock';
import { Icon } from './icon';
import { Spinner } from './spinner';

export const ERROR_TEXT_MAX = 60;

/** True when the failure is not older than the price it would explain. */
export function errorIsCurrent(errorAt: string | null, asOf: string | null): boolean {
  return errorAt === null || asOf === null || Date.parse(errorAt) >= Date.parse(asOf);
}

function shortError(error: string): string {
  return error.length <= ERROR_TEXT_MAX ? error : error.slice(0, ERROR_TEXT_MAX - 1) + '…';
}

function priceErrorVisible(
  asOf: string | null, errorAt: string | null, nowMs: number, status: MarketStatus | null,
): boolean {
  if (status?.session !== 'regular') return false;
  const stale = asOf === null || isOldPrice((nowMs - Date.parse(asOf)) / 1000, status.stale_price_s);
  return stale && errorIsCurrent(errorAt, asOf);
}

/**
 * v201: a price (or any figure derived from one) with its age, a spinner
 * while a refresh is pending and, in the regular session only, `refresh failed: <error>` when the shown
 * price is stale or missing and the failure is newer than it (v248 § 1b).
 * The value slot stays hidden until a quote has an as-of time or a snapshot
 * has a build time. The meta wraps under
 * the value on a phone and never widens its column.
 * v277 (correction 4): an old price's age leads with the warning glyph and reads 'Old price, <age>' in
 * `--warn`; `ageWhenFresh` lets the position cell show a fresh regular price as the figure alone.
 */
@Component({
  selector: 'sb-market-value',
  imports: [Icon, Spinner],
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[class.mv-empty]': 'empty()', '[class.mv-err-only]': 'errorOnly()', '[class.mv-has-err]': 'showError()' },
  template: `<span class="mv" [attr.data-tone]="tone()"><span class="mv-value" [hidden]="valueHidden()"><ng-content /></span><span class="mv-meta">@if (spinning()) {<sb-spinner label="Refreshing" />} @if (shownAge(); as t) {@if (oldPrice()) {<span class="mv-age price-old"><sb-icon class="glyph" name="risk" title="" />{{ t }}</span>} @else {<span class="mv-age">{{ t }}</span>}} @if (showError()) {<span class="mv-err" [attr.title]="error()">{{ errorText() }}</span>}</span></span>`,
  styleUrl: './market-value.component.scss',
})
export class MarketValue {
  readonly asOf = input<string | null>(null);
  readonly kind = input<'price' | 'snapshot'>('price');
  readonly staleInputs = input(false);
  readonly computedAt = input<string | null>(null);
  readonly refreshing = input(false);
  readonly error = input<string | null>(null);
  readonly errorAt = input<string | null>(null);
  /** v248: show only a current refresh error, never the age line (a phone P&L cell). */
  readonly errorOnly = input(false);
  /** v277 correction 4: the row's `current_price_stale`; the server's word that the price is old, at any age. */
  readonly stale = input(false);
  /** v277 §2.4: `false` shows a fresh regular-session price as the figure alone (the position NOW cell). */
  readonly ageWhenFresh = input(true);

  private readonly clock = inject(CLOCK);
  private readonly live = inject(LiveValuesStore);

  protected readonly label = computed(() => this.errorOnly() ? { text: null, tone: 'fresh' as const } : marketAgeLabel(this.asOf(), this.clock(), this.live.status(), {
    kind: this.kind(), staleInputs: this.staleInputs(), computedAt: this.computedAt(), priceStale: this.stale(),
  }));
  /** An old price is the one age that changes what the reader does: glyph and words (v277 correction 4). */
  protected readonly oldPrice = computed(() => this.kind() === 'price' && this.label().tone === 'stale');
  protected readonly shownAge = computed(() => {
    const { text, tone } = this.label();
    return !this.ageWhenFresh() && this.kind() === 'price' && tone === 'fresh' ? null : text;
  });
  protected readonly valueHidden = computed(() => this.errorOnly() || (this.kind() === 'snapshot' ? this.computedAt() : this.asOf()) === null);
  protected readonly showError = computed(() => this.error() !== null
    && (this.kind() === 'snapshot' || priceErrorVisible(this.asOf(), this.errorAt(), this.clock(), this.live.status())));
  protected readonly errorText = computed(() => {
    const error = this.error();
    if (this.kind() === 'snapshot' || error === null) return 'refresh failed';
    return (this.shownAge() ? '· ' : '') + 'refresh failed: ' + shortError(error);
  });
  protected readonly tone = computed(() => (this.showError() && this.kind() === 'price' ? 'failed' : this.label().tone));
  protected readonly spinning = computed(() => this.refreshing() && !this.showError());
  protected readonly empty = computed(() =>
    this.valueHidden() && !this.spinning() && !this.showError() && !this.shownAge());
}
