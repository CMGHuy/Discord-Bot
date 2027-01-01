import { ChangeDetectionStrategy, Component, input } from '@angular/core';

import type { AsyncEmptyReason } from './async';

/**
 * What a table shows when it has no rows.
 *
 * Always a sentence about this table's situation, never a generic "No data":
 * "no trades yet" and "no trades match this filter" look identical to a
 * component and mean opposite things to a person, and only the caller knows
 * which one it is. The `hint` carries the way out — clear the filters, add a
 * ticker — because an empty state that does not say what to do next is a dead
 * end.
 *
 * v277 §2.5 (correction 9): `reason` is a required sentence saying when the
 * data will appear ("A position appears here once a plan's entry fills.").
 * `kind` (named `reason` before v277) still tells a measured zero
 * ("Result: 0") from data not yet arrived ("Awaiting data").
 */
@Component({
  selector: 'sb-empty-state',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="empty">
      @if (kind(); as k) {
        <span class="empty-kind sb-label" [class.awaiting]="k === 'no-data-yet'">{{ k === 'measured-zero' ? 'Result: 0' : 'Awaiting data' }}</span>
      }
      <p class="empty-title">{{ title() }}</p>
      @if (reason(); as when) {
        <p class="empty-reason">{{ when }}</p>
      }
      @if (hint(); as hintText) {
        <p class="empty-hint">{{ hintText }}</p>
      }
    </div>
  `,
  styleUrl: './empty-state.component.scss',
})
export class EmptyStateComponent {
  readonly title = input.required<string>();
  /** v277 §2.5: when the data will appear, as one sentence. */
  readonly reason = input.required<string>();
  readonly hint = input<string | undefined>(undefined);
  /** A measured zero or data not yet arrived; null shows no label. */
  readonly kind = input<AsyncEmptyReason | null>(null);
}
