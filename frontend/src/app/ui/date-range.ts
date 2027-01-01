import { NgTemplateOutlet } from '@angular/common';
import {
  ChangeDetectionStrategy, Component, ElementRef, Injector, afterNextRender, computed, effect, inject, input,
  output, signal, viewChild,
} from '@angular/core';

import { ViewportService } from './breakpoints';
import { Button } from './button';
import { CLOCK } from './clock';
import { DATE_PRESETS, DatePreset, datePresetRange, matchingPreset, rangeSummary } from './date-presets';
import { SB_FIELD } from './field';
import { PopoverDismiss, PopoverPanel } from './popover-panel';
import { isInline } from './priority';

let nextRangeId = 0;

/**
 * A reusable opened-at range picker (v85 D32, and R9-04's second consumer).
 *
 * Two native `<input type="date">` elements, not a calendar widget: no
 * third-party dependency, and the browser's date input is already right on
 * every platform, phones included. `from`/`to` are `YYYY-MM-DD` or `null`;
 * every change re-emits both as `changed`, an emptied input as `null`, never
 * `''` (the `navigate()`/URL convention). v277 changes neither.
 *
 * v277 §2.2: one control. A trigger words the range ("Any date", "From …",
 * "This month") and opens a two-field panel on the shared popover
 * (`sbPopoverPanel`: top layer, closes on route change, outside press and
 * Escape). `presets` adds Today, This week, This month and All above the
 * fields; off by default, since the Analytics scope bar has its own preset
 * select. Tab runs presets, From, To; Escape and a preset refocus the trigger.
 * Below 1024px the same body (presets, From, To) renders inline in
 * `.date-inline`; one template, two places.
 *
 * v246 §A2: in a bar it sits in `<sb-field label="Opened" size="auto">`; the
 * inputs take their names from the field's label ("Opened from").
 */
@Component({
  selector: 'sb-date-range',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Button, NgTemplateOutlet, PopoverPanel],
  template: `
    @if (wide()) {
      <button
        #trigger
        type="button"
        class="date-trigger"
        aria-haspopup="dialog"
        [attr.aria-expanded]="open()"
        [attr.aria-controls]="panelId"
        [attr.aria-label]="triggerName()"
        (click)="toggle()"
        (keydown.escape)="onTriggerEscape($event)"
        (focusout)="onFocusOut($event)"
      >
        <span class="date-value">{{ summary() }}</span>
      </button>
      <div
        #panel
        class="date-panel"
        role="dialog"
        [id]="panelId"
        [attr.aria-label]="rangeName()"
        [sbPopoverPanel]="trigger"
        [open]="open()"
        (dismissed)="onDismissed($event)"
        (focusout)="onFocusOut($event)"
      >
        <div class="date-panel-body"><ng-container [ngTemplateOutlet]="fields" /></div>
      </div>
    } @else {
      <!-- Below 1024px: the native inputs in place -- in the toolbar sheet when slotted
           there -- never a sheet of their own (v277 §2.2). -->
      <div class="date-inline"><ng-container [ngTemplateOutlet]="fields" /></div>
    }

    <ng-template #fields>
      @if (presets()) {
        <div class="date-presets" role="group" aria-label="Presets">
          @for (preset of presetList; track preset.value) {
            <button
              sb-button
              type="button"
              variant="secondary"
              class="date-preset"
              [pressed]="preset.value === activePreset()"
              (click)="applyPreset(preset.value)"
            >{{ preset.label }}</button>
          }
        </div>
      }
      <span class="field">
        <input
          type="date"
          class="from"
          [attr.aria-label]="fromName()"
          [value]="from() ?? ''"
          (change)="emit($any($event.target).value || null, to())"
        />
        <span class="sep" aria-hidden="true">–</span>
        <input
          type="date"
          class="to"
          [attr.aria-label]="toName()"
          [attr.min]="from()"
          [value]="to() ?? ''"
          (change)="emit(from(), $any($event.target).value || null)"
        />
      </span>
    </ng-template>
  `,
  styleUrl: './date-range.component.scss',
})
export class DateRange {
  readonly from = input<string | null>(null);
  readonly to = input<string | null>(null);
  /** Today, This week, This month, All above the fields (v277 §2.2). Trades turns it on. */
  readonly presets = input(false);
  readonly changed = output<{ from: string | null; to: string | null }>();

  private readonly field = inject(SB_FIELD, { optional: true });
  private readonly viewport = inject(ViewportService);
  /** v277 §2.2: the trigger and panel from 1024px wide; the inputs inline below it. */
  protected readonly wide = computed(() => isInline('md', this.viewport.viewport()));
  private readonly injector = inject(Injector);
  private readonly trigger = viewChild<ElementRef<HTMLButtonElement>>('trigger');
  private readonly panel = viewChild<ElementRef<HTMLElement>>('panel');

  protected readonly presetList = DATE_PRESETS;
  protected readonly open = signal(false);
  protected readonly panelId = `sb-date-panel-${nextRangeId++}`;

  constructor() {
    // Crossing below 1024px drops the panel, so it never comes back open on the way up.
    effect(() => {
      if (!this.wide()) this.open.set(false);
    });
  }

  /** "Opened from" inside a labelled field; "From date" anywhere else. */
  protected readonly fromName = computed(() => this.boundName('from', 'From date'));
  protected readonly toName = computed(() => this.boundName('to', 'To date'));
  /** The field's caption, else a generic name: names the panel and leads the trigger's name. */
  protected readonly rangeName = computed(() => this.field?.label() || 'Date range');

  private readonly clock = inject(CLOCK);
  /** The preset the bounds equal on today's local date; read only while the list is on.
   *  CLOCK keeps "today" moving, so a page left open past midnight does not keep saying it. */
  protected readonly activePreset = computed<DatePreset | null>(() =>
    this.presets() ? matchingPreset(this.from(), this.to(), new Date(this.clock())) : null,
  );
  protected readonly summary = computed(() => {
    const preset = this.activePreset();
    const named = preset && preset !== 'all' ? DATE_PRESETS.find((p) => p.value === preset)?.label : undefined;
    return named ?? rangeSummary(this.from(), this.to());
  });
  /** The visible words stay inside the name (WCAG 2.5.3): "Opened: This month". */
  protected readonly triggerName = computed(() => `${this.rangeName()}: ${this.summary()}`);

  protected toggle(): void {
    if (this.open()) this.close(false);
    else this.openPanel();
  }

  protected applyPreset(preset: DatePreset): void {
    const range = datePresetRange(preset, new Date());
    this.emit(range.from, range.to);
    this.close(true);
  }

  /** The popover asks; the range closes, refocusing the trigger after Escape (V277-22). */
  protected onDismissed(reason: PopoverDismiss): void {
    this.close(reason === 'escape');
  }

  /** Shift+Tab can rest on the trigger, outside the panel's own Escape binding. */
  protected onTriggerEscape(event: Event): void {
    if (!this.open()) return;
    event.preventDefault();
    event.stopPropagation();
    this.close(true);
  }

  /** Tab out of the trigger or the panel leaves nothing floating over the page. */
  protected onFocusOut(event: FocusEvent): void {
    const next = event.relatedTarget as Node | null;
    if (!next || this.panel()?.nativeElement.contains(next) || this.trigger()?.nativeElement.contains(next)) return;
    this.close(false);
  }

  protected close(refocus: boolean): void {
    this.open.set(false);
    if (refocus) this.trigger()?.nativeElement.focus();
  }

  protected emit(from: string | null, to: string | null): void {
    this.changed.emit({ from, to });
  }

  private openPanel(): void {
    this.open.set(true);
    // sbPopoverPanel shows the panel during this render; a hidden element cannot take focus before it.
    afterNextRender(
      () => this.panel()?.nativeElement.querySelector<HTMLElement>('button, input')?.focus(),
      { injector: this.injector },
    );
  }

  private boundName(bound: 'from' | 'to', fallback: string): string {
    const label = this.field?.label();
    return label ? `${label} ${bound}` : fallback;
  }
}
