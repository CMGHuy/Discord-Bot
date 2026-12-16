import {
  ChangeDetectionStrategy, Component, ElementRef, computed, inject, input, model, viewChild,
} from '@angular/core';

import { FieldContext, SB_FIELD } from './field';

/* Spec 3's input inventory: select, text input, checkbox; v275 adds a textarea.
 *
 * All three use `model()` for two-way binding rather than implementing
 * `ControlValueAccessor`. Nothing in this application uses Angular forms --
 * every filter is a query parameter and every setting is a field on a store --
 * so a CVA would be ceremony in service of an integration that has no call
 * site. If a real form ever appears, adding CVA is additive.
 *
 * Each control renders a real `<label>` wrapping or bound to a real form
 * element, so clicking the text focuses the control and screen readers get the
 * association for free.
 */

/** One option in a `<select>`. */
export interface SelectOption {
  value: string;
  label: string;
}

/** The accessible name of a select or text input (v246 Handoff 2).
 *  Outside an sb-field nothing changes: the visible <label> names the
 *  control, and aria-label is used only when there is no label. Inside a
 *  field the field draws the (aria-hidden) caption, so the control names
 *  itself: its own label, else its ariaLabel, else the field's label;
 *  null removes the attribute rather than printing an empty one. */
function controlName(field: FieldContext | null, label: string | null, ariaLabel: string): string | null {
  if (!field) return label ? null : ariaLabel;
  return label || ariaLabel || field.label() || null;
}

/** v275: one counter for every control that needs a stable native id, so an
 *  inline error can be tied to its element by aria-describedby. */
let nextControlId = 0;

@Component({
  selector: 'sb-select',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[class.in-field]': 'inField' },
  template: `
    <label class="field">
      @if (visibleLabel(); as text) {
        <span class="sb-label">{{ text }}</span>
      }
      <select
        [value]="value()"
        [disabled]="disabled()"
        [attr.aria-label]="accessibleName()"
        (change)="value.set($any($event.target).value)"
      >
        @if (placeholder(); as text) {
          <option value="">{{ text }}</option>
        }
        @for (option of options(); track option.value) {
          <option [value]="option.value" [selected]="option.value === value()">{{ option.label }}</option>
        }
      </select>
    </label>
  `,
  styleUrl: './form-controls.select.component.scss',
})
export class Select {
  readonly value = model<string>('');
  readonly options = input.required<SelectOption[]>();
  readonly label = input<string | null>(null);
  /** Used only when there is no visible label. */
  readonly ariaLabel = input('');
  /** The empty choice — "Any strategy", "All horizons". */
  readonly placeholder = input<string | null>(null);
  readonly disabled = input(false);

  private readonly field = inject(SB_FIELD, { optional: true });
  /** Inside an sb-field the field draws the one label (v246 Handoff 2). */
  protected readonly inField = this.field !== null;
  protected readonly visibleLabel = computed(() => (this.inField ? null : this.label()));
  protected readonly accessibleName = computed(() => controlName(this.field, this.label(), this.ariaLabel()));
}

@Component({
  selector: 'sb-text-input',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[class.in-field]': 'inField' },
  template: `
    <label class="field">
      @if (visibleLabel(); as text) {
        <span class="sb-label">{{ text }}</span>
      }
      <input
        #control
        [id]="controlId"
        [type]="type()"
        [value]="value()"
        [placeholder]="placeholder()"
        [disabled]="disabled()"
        [attr.min]="min()"
        [attr.max]="max()"
        [attr.step]="step()"
        [attr.name]="name()"
        [attr.autocomplete]="autocomplete()"
        [attr.aria-label]="accessibleName()"
        [attr.aria-invalid]="error() ? 'true' : null"
        [attr.aria-describedby]="error() ? errorId : null"
        (input)="value.set($any($event.target).value)"
      />
    </label>
    @if (error(); as message) {
      <p class="field-error" [id]="errorId">{{ message }}</p>
    }
  `,
  styleUrl: './form-controls.text-input.component.scss',
})
export class TextInput {
  readonly value = model<string>('');
  readonly label = input<string | null>(null);
  readonly ariaLabel = input('');
  readonly placeholder = input('');
  /**
   * `search` gets the browser's clear affordance.
   *
   * `number` was deliberately excluded here, on the grounds that every
   * numeric field in the app is a price or a percentage that wants its own
   * formatting rather than a spinner. NG50 is the exception that reopened
   * it: the System settings form renders from `config.py`'s schema, where a
   * `number` field arrives with its own `min`, `max` and `step` and the
   * browser's range check is exactly the right one. Adding a second input
   * component for that one case would be worse than widening this one.
   *
   * The value stays a string either way — `<input type="number">` reports
   * one, and the settings API takes one.
   *
   * `date` was added for the Analytics range filter, which had two raw
   * `<input type="date">` because nothing here covered it. The native picker
   * is the right control -- it is keyboard-accessible, localised by the
   * browser, and this app never needs a range calendar.
   */
  readonly type = input<'text' | 'search' | 'number' | 'password' | 'date'>('text');
  readonly disabled = input(false);

  /** Passed through to the element for `number` fields, straight from the
   *  schema. Null on everything else, which removes the attribute. */
  readonly min = input<number | null>(null);
  readonly max = input<number | null>(null);
  readonly step = input<number | null>(null);

  private readonly field = inject(SB_FIELD, { optional: true });
  /** Inside an sb-field the field draws the one label (v246 Handoff 2). */
  protected readonly inField = this.field !== null;
  protected readonly visibleLabel = computed(() => (this.inField ? null : this.label()));
  protected readonly accessibleName = computed(() => controlName(this.field, this.label(), this.ariaLabel()));

  /** `name` and `autocomplete` pass straight through to the native input.
   *  Login is the one call site that needs them -- a password manager
   *  keys off both, and dropping them would be a real regression. */
  readonly name = input<string | null>(null);
  readonly autocomplete = input<string | null>(null);

  /** v275: the server's message for this field, shown under it and tied to
   *  it by aria-describedby. Null hides it and removes both attributes. */
  readonly error = input<string | null>(null);

  protected readonly controlId = `sb-text-input-${nextControlId++}`;
  protected readonly errorId = `${this.controlId}-error`;
  private readonly control = viewChild.required<ElementRef<HTMLInputElement>>('control');

  /** A form moves focus here: to the first field on Edit, to the first
   *  invalid one after a failed Save (spec v274 B3). */
  focus(): void {
    this.control().nativeElement.focus();
  }
}

/** v275: a multi-line text field (the Credit page's bio). Same flat field as
 *  sb-text-input; always carries its own visible label, so it is meant for
 *  forms, not for sb-field toolbars. */
@Component({
  selector: 'sb-textarea',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <label class="field">
      <span class="sb-label">{{ label() }}</span>
      <textarea
        #control
        [id]="controlId"
        [value]="value()"
        [rows]="rows()"
        [attr.maxlength]="maxlength()"
        [attr.name]="name()"
        [attr.aria-invalid]="error() ? 'true' : null"
        [attr.aria-describedby]="error() ? errorId : null"
        (input)="value.set($any($event.target).value)"
      ></textarea>
    </label>
    @if (error(); as message) {
      <p class="field-error" [id]="errorId">{{ message }}</p>
    }
  `,
  styleUrl: './form-controls.textarea.component.scss',
})
export class TextArea {
  readonly value = model<string>('');
  readonly label = input.required<string>();
  readonly name = input<string | null>(null);
  readonly rows = input(4);
  /** Mirrors the server's limit so the browser stops typing at it; null
   *  removes the attribute. */
  readonly maxlength = input<number | null>(null);
  readonly error = input<string | null>(null);

  protected readonly controlId = `sb-textarea-${nextControlId++}`;
  protected readonly errorId = `${this.controlId}-error`;
  private readonly control = viewChild.required<ElementRef<HTMLTextAreaElement>>('control');

  focus(): void {
    this.control().nativeElement.focus();
  }
}

@Component({
  selector: 'sb-checkbox',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <label class="field" [class.stacked]="topLabel()">
      @if (topLabel(); as text) {
        <span class="top-label sb-label">{{ text }}</span>
      }
      <span class="box">
        <input
          type="checkbox"
          [checked]="checked()"
          [disabled]="disabled()"
          (change)="checked.set($any($event.target).checked)"
        />
        <span>{{ label() }}</span>
      </span>
    </label>
  `,
  styleUrl: './form-controls.checkbox.component.scss',
})
export class Checkbox {
  readonly checked = model(false);
  readonly label = input.required<string>();
  readonly disabled = input(false);
  /** Rendered above the box, matching sb-select and sb-text-input, so a
   *  checkbox can sit in a control row without breaking its alignment. The
   *  inline `label` stays either way -- it is the checkbox's own name. */
  readonly topLabel = input<string | null>(null);
}
