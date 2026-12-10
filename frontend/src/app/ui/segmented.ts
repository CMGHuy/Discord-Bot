import { ChangeDetectionStrategy, Component, ElementRef, afterRenderEffect, computed, input, model, signal, untracked, viewChild, viewChildren } from '@angular/core';
import { IndicatorBox, indicatorTransform, measureIndicator, observeResize } from './motion/indicator';

/** One choice in a segmented control. */
export interface SegmentOption { value: string; label: string; count?: number; }

/** A group this long takes the full row on a phone (v246 §A2). */
const MANY_OPTIONS = 3;

/**
 * A single-select toggle with roving tabindex and arrow-key navigation.
 *
 * v246 §A2 "Phone": below 640px a group of three or more options (`many`)
 * fills its row and splits it into equal segments, each at least the touch
 * target wide; the track never wraps, so a row too narrow for every option
 * scrolls. Two options keep their natural width. In a filter bar the group
 * sits in `<sb-field size="auto" [fullRow]="true">`, which gives it the row.
 * v261: the `semantics` input switches the ARIA roles to a radiogroup for a one-of-N choice.
 */
@Component({
  selector: 'sb-segmented', changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[class.many]': 'many()' },
  template: `
    <!-- eslint-disable-next-line @angular-eslint/template/interactive-supports-focus -->
    <div #track class="track" [attr.role]="semantics()" [attr.aria-label]="label()" (keydown)="onKeydown($event)">
      @for (option of options(); track option.value; let i = $index) {
        <button #segment type="button" class="segment" [class.current]="option.value === value()"
          [attr.role]="radio() ? 'radio' : null" [attr.aria-checked]="radio() ? option.value === value() : null"
          [attr.aria-pressed]="radio() ? null : option.value === value()" [tabindex]="i === focusIndex() ? 0 : -1" (click)="value.set(option.value)">
          {{ option.label }} @if (option.count !== undefined) { <span class="count num">{{ option.count }}</span> }
        </button>
      }
      <span class="sb-indicator segment-indicator" aria-hidden="true" [class.ready]="indicatorReady()"
        [style.transform]="indicatorCss()" [style.visibility]="indicator() ? null : 'hidden'"></span>
    </div>`,
  styleUrl: './segmented.component.scss',
})
export class Segmented {
  readonly options = input.required<SegmentOption[]>(); readonly label = input.required<string>(); readonly value = model<string>('');
  /**
   * v261: `radiogroup` for a one-of-N choice such as a date range -- the track becomes a radiogroup and each
   * segment a radio with `aria-checked`. The default keeps the toggle-button group (`aria-pressed`) every other call site uses.
   */
  readonly semantics = input<'group' | 'radiogroup'>('group');
  protected readonly radio = computed(() => this.semantics() === 'radiogroup');
  /** Three or more options: the group takes the full row on a phone. */
  readonly many = computed(() => this.options().length >= MANY_OPTIONS);
  private readonly segments = viewChildren<ElementRef<HTMLButtonElement>>('segment');
  protected readonly focusIndex = computed(() => Math.max(0, this.options().findIndex((option) => option.value === this.value())));
  private readonly track = viewChild.required<ElementRef<HTMLElement>>('track');
  /** v256 §1: the selected segment's box; null when no option holds the value. */
  protected readonly indicator = signal<IndicatorBox | null>(null, {
    equal: (a, b) => a?.left === b?.left && a?.width === b?.width,
  });
  /** False for the first box: the pill jumps into place on mount, later moves slide. */
  protected readonly indicatorReady = signal(false);
  protected readonly indicatorCss = computed(() => {
    const box = this.indicator();
    return box ? indicatorTransform(box) : null;
  });

  constructor() {
    afterRenderEffect((onCleanup) => {
      this.value();
      this.options();
      untracked(() => {
        const track = this.track().nativeElement;
        this.placeIndicator(track);
        onCleanup(observeResize([track, ...track.querySelectorAll('.segment')], () => this.placeIndicator(track)));
      });
    });
  }

  private placeIndicator(track: HTMLElement): void {
    const box = measureIndicator(track.querySelector<HTMLElement>('.segment.current'));
    this.indicatorReady.set(box !== null && this.indicator() !== null);
    this.indicator.set(box);
  }

  protected onKeydown(event: KeyboardEvent): void {
    const options = this.options(); if (!options.length) return;
    const last = options.length - 1; const current = this.focusIndex();
    const next = event.key === 'ArrowRight' || event.key === 'ArrowDown' ? (current === last ? 0 : current + 1)
      : event.key === 'ArrowLeft' || event.key === 'ArrowUp' ? (current === 0 ? last : current - 1)
      : event.key === 'Home' ? 0 : event.key === 'End' ? last : -1;
    if (next < 0) return; event.preventDefault(); this.value.set(options[next].value); this.segments()[next]?.nativeElement.focus();
  }
}
