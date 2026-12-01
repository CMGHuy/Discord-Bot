import { ChangeDetectionStrategy, Component, input, output } from '@angular/core';

import { Button } from './button';

/** One choice in a filter chip row. */
export interface FilterChip {
  value: string;
  label: string;
  /** Shown beside the label when the store knows the count. */
  count?: number;
}

/**
 * The row of filter controls above a table.
 *
 * `activeCount` and "Clear all" are the reason this is a component rather than
 * a `<div>`: a filtered table that looks like an empty one is the single most
 * common way a list tool wastes someone's afternoon, so the bar always states
 * how many filters are on and always offers one click to remove them.
 *
 * Controls are projected, so a workspace composes its own `Select`s and
 * `TextInput`s here rather than this component growing a filter schema.
 */
@Component({
  selector: 'sb-filter-bar',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Button],
  template: `
    <div class="bar">
      <ng-content />

      @if (activeCount() > 0) {
        <span class="summary"><span class="active num">{{ activeCount() }} active@if (shown() !== null && total() !== null) {<span class="of">{{ ' · ' }}{{ shown() }} of {{ total() }}</span>}</span><button sb-button variant="ghost" type="button" (click)="cleared.emit()">Clear all</button></span>
      }
    </div>
  `,
  styleUrl: './filter-bar.filter-bar.component.scss',
})
export class FilterBar {
  readonly activeCount = input(0);
  readonly shown = input<number | null>(null);
  readonly total = input<number | null>(null);
  readonly cleared = output<void>();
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
