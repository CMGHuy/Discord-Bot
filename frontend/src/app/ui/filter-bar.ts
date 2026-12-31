import { ChangeDetectionStrategy, Component, input, output } from '@angular/core';

/** One choice in a filter chip row. */
export interface FilterChip {
  value: string;
  label: string;
  /** Shown beside the label when the store knows the count. */
  count?: number;
}

/**
 * Deprecated (v80 D4): use `sb-segmented` for a single-select toggle.
 *
 * A single-select chip row — Trades' status filter.
 *
 * **Chips, not tabs**, and the distinction is deliberate: tabs over statuses
 * would reintroduce the "separate page per state" model that collapsing Plans,
 * Journal and the dashboard tables into one Trades workspace exists to
 * abolish. A chip row reads as "narrow this list", which is what it does.
 *
 * `null` is the unfiltered state and is always reachable through the leading
 * "All" chip, so there is no way to get stuck inside a filter.
 */
@Component({
  selector: 'sb-filter-chips',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="chips" role="group" [attr.aria-label]="label()">
      <button
        type="button"
        class="chip"
        [class.active]="selected() === null"
        [attr.aria-pressed]="selected() === null"
        (click)="selectedChange.emit(null)"
      >
        {{ allLabel() }}
      </button>

      @for (chip of chips(); track chip.value) {
        <button
          type="button"
          class="chip"
          [class.active]="chip.value === selected()"
          [attr.aria-pressed]="chip.value === selected()"
          (click)="selectedChange.emit(chip.value)"
        >
          {{ chip.label }}
          @if (chip.count !== undefined) {
            <span class="count num">{{ chip.count }}</span>
          }
        </button>
      }
    </div>
  `,
  styleUrl: './filter-bar.filter-chips.component.scss',
})
export class FilterChips {
  readonly chips = input.required<FilterChip[]>();
  readonly selected = input<string | null>(null);
  readonly label = input('Filter');
  readonly allLabel = input('All');

  readonly selectedChange = output<string | null>();
}
