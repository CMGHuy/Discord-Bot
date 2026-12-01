import { ChangeDetectionStrategy, Component, input, output } from '@angular/core';

/**
 * The one control bar — spec v85 D22.
 *
 * Filters and chips go in the `filters` slot, scope controls (range pickers,
 * unit selectors) in the `scope` slot. The bar owns the wrap behaviour and the
 * Clear affordance so that no page has to solve either, and so that the two
 * never disagree between pages.
 *
 * It does not own any state. `activeCount` is computed by the page from its own
 * query parameters — this component must not become a second copy of the truth
 * about what is filtered.
 */
@Component({
  selector: 'sb-control-bar',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="bar" role="group" aria-label="Page controls">
      <div class="filters"><ng-content select="[filters]" /></div>
      <div class="scope">
        <ng-content select="[scope]" />
        @if (activeCount() > 0) {
          <button type="button" class="clear" (click)="cleared.emit()">
            Clear {{ activeCount() }}
          </button>
        }
      </div>
    </div>
  `,
  styleUrl: './control-bar.component.scss',
})
export class ControlBar {
  readonly activeCount = input<number>(0);
  readonly cleared = output<void>();
}
