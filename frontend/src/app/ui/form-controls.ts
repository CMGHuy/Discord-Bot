import {
  ChangeDetectionStrategy, Component, DestroyRef, ElementRef, afterRenderEffect, computed, effect, inject, input, model, signal, viewChild,
} from '@angular/core';

import { ViewportService } from './breakpoints';
import { FieldContext, SB_FIELD } from './field';
import { PopoverDismiss, PopoverPanel } from './popover-panel';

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

/** v277 §2.2: letters typed within this many ms build one type-ahead search. */
export const TYPEAHEAD_MS = 500;

type OpenAt = 'selected' | 'first' | 'last';

/** The keys that open a closed listbox, and where its active option starts. */
const OPEN_KEYS: Readonly<Record<string, OpenAt>> = {
  ArrowDown: 'selected', ArrowUp: 'selected', Enter: 'selected', ' ': 'selected', Home: 'first', End: 'last',
};

/** Ctrl, Meta or Alt is held: a shortcut, not the listbox's key. */
function isChord(event: KeyboardEvent): boolean {
  return event.ctrlKey || event.metaKey || event.altKey;
}

/** A key that types a character (chords are filtered out before this). */
function isPrintable(event: KeyboardEvent): boolean {
  return event.key.length === 1;
}

/**
 * WAI-ARIA type-ahead: the first option whose label starts with `query`,
 * searching forward from `from` and wrapping. The same letter repeated
 * ("mmm") searches for that one letter from the option after `from`, so
 * repeating it cycles; -1 when nothing matches.
 */
function matchOption(options: readonly SelectOption[], query: string, from: number): number {
  const repeated = [...query].every((char) => char === query[0]);
  const needle = repeated ? query[0] : query;
  const start = repeated ? from + 1 : Math.max(from, 0);
  for (let step = 0; step < options.length; step++) {
    const index = (start + step) % options.length;
    if (options[index].label.toLowerCase().startsWith(needle)) return index;
  }
  return -1;
}

@Component({
  selector: 'sb-select',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [PopoverPanel],
  host: { '[class.in-field]': 'inField' },
  template: `
    @if (listbox()) {
      <!-- Pointer convenience only: a press on the caption focuses the trigger, which a keyboard reaches by Tab. -->
      <!-- eslint-disable-next-line @angular-eslint/template/click-events-have-key-events, @angular-eslint/template/interactive-supports-focus -->
      <label class="field" [for]="triggerId" (click)="onLabelClick($event)">
        @if (visibleLabel(); as text) {
          <span class="sb-label">{{ text }}</span>
        }
        <button
          #trigger
          [id]="triggerId"
          type="button"
          class="select-trigger"
          role="combobox"
          aria-haspopup="listbox"
          [attr.aria-expanded]="open()"
          [attr.aria-controls]="listId"
          [attr.aria-activedescendant]="open() && active() >= 0 ? optionId(active()) : null"
          [attr.aria-label]="accessibleName()"
          [disabled]="disabled()"
          (click)="toggle()"
          (keydown)="onTriggerKey($event)"
          (keyup)="onTriggerKeyUp($event)"
        >
          <span class="select-value">{{ triggerText() }}</span>
        </button>
      </label>
      <!-- Outside the <label>: a click on an option must not also activate the trigger. -->
      <ul
        class="select-list"
        role="listbox"
        [id]="listId"
        [attr.aria-label]="listName()"
        [sbPopoverPanel]="trigger"
        [open]="open()"
        (dismissed)="onDismissed($event)"
      >
        @for (option of choices(); track option.value; let i = $index) {
          <!-- Options never take focus (WAI-ARIA combobox): the trigger keeps it, names the active
               option by aria-activedescendant, and Enter or Space chooses it (onListKey). -->
          <!-- eslint-disable-next-line @angular-eslint/template/click-events-have-key-events, @angular-eslint/template/interactive-supports-focus -->
          <li
            class="select-option"
            role="option"
            [id]="optionId(i)"
            [attr.aria-selected]="option.value === value()"
            [class.active]="i === active()"
            (pointerdown)="$event.preventDefault()"
            (pointermove)="active.set(i)"
            (click)="choose(i)"
          >{{ option.label }}</li>
        }
      </ul>
    } @else {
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
    }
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

  /** v277 §2.2, correction 3: the listbox on a fine pointer at 1024px and
   *  wider, the native select on touch and below 1024px. One injectable
   *  decides it; specs set it through viewportStub(..., { listboxSelect }). */
  private readonly viewport = inject(ViewportService);
  protected readonly listbox = computed(() => this.viewport.listboxSelect());

  protected readonly open = signal(false);
  /** The option aria-activedescendant names; -1 while closed. */
  protected readonly active = signal(-1);
  /** The option to scroll into view: set by opening and the keys, never by the
   *  pointer. Every set notifies, so returning to the same option scrolls again. */
  private readonly scrollTarget = signal(-1, { equal: () => false });
  protected readonly listId = `sb-select-list-${nextControlId++}`;
  protected readonly triggerId = `${this.listId}-trigger`;
  private readonly trigger = viewChild<ElementRef<HTMLButtonElement>>('trigger');

  /** What the list offers: the placeholder first (value ''), as the native select does. */
  protected readonly choices = computed<SelectOption[]>(() => {
    const placeholder = this.placeholder();
    return placeholder ? [{ value: '', label: placeholder }, ...this.options()] : this.options();
  });
  protected readonly selectedIndex = computed(() => this.choices().findIndex((o) => o.value === this.value()));
  protected readonly triggerText = computed(() => this.choices()[this.selectedIndex()]?.label ?? '');
  /** The list is named as the trigger is: its accessible name, else the visible label. */
  protected readonly listName = computed(() => this.accessibleName() ?? this.visibleLabel());

  constructor() {
    // Crossing 1024px, a pointer change or disabling closes the list, so it
    // never reappears open when the listbox branch comes back.
    effect(() => {
      if (!this.listbox() || this.disabled()) this.close(false);
    });
    // The active option stays in view in a list taller than its max-height.
    // After render: PopoverPanel's effect shows the list during change
    // detection, later than this component's own effects run, and a hidden
    // list cannot scroll.
    afterRenderEffect(() => {
      const index = this.scrollTarget();
      if (!this.open() || index < 0) return;
      document.getElementById(this.optionId(index))?.scrollIntoView?.({ block: 'nearest' });
    });
    inject(DestroyRef).onDestroy(() => this.clearTyped());
  }

  protected optionId(index: number): string {
    return `${this.listId}-${index}`;
  }

  protected toggle(): void {
    if (this.open()) this.close(false);
    else this.openList();
  }

  protected openList(at: OpenAt = 'selected'): void {
    const last = this.choices().length - 1;
    const index = at === 'first' ? 0 : at === 'last' ? last : Math.max(this.selectedIndex(), 0);
    this.moveTo(index);
    this.open.set(true);
  }

  /** Makes an option active and keeps it in view. */
  private moveTo(index: number): void {
    this.active.set(index);
    this.scrollTarget.set(index);
  }

  protected choose(index: number): void {
    this.commit(index);
    this.close(true);
  }

  private commit(index: number): void {
    const option = this.choices()[index];
    if (option) this.value.set(option.value);
  }

  /** The popover asks; the select closes, refocusing the trigger after Escape (V277-22). */
  protected onDismissed(reason: PopoverDismiss): void {
    this.close(reason === 'escape');
  }

  protected close(refocus: boolean): void {
    this.open.set(false);
    this.active.set(-1);
    this.clearTyped();
    if (refocus) this.trigger()?.nativeElement.focus();
  }

  /** A press on the caption is an outside press to the popover, and the label
   *  would then click the trigger and reopen the list. Focus it instead, as a
   *  native select's label does. */
  protected onLabelClick(event: Event): void {
    const button = this.trigger()?.nativeElement;
    if (!button || button.contains(event.target as Node)) return;
    event.preventDefault();
    button.focus();
  }

  /** Space activates a button on keyup; the keydown already acted. */
  protected onTriggerKeyUp(event: KeyboardEvent): void {
    if (event.key === ' ') event.preventDefault();
  }

  /** The trigger's keydown: open keys while closed, the list's keys while open. */
  onTriggerKey(event: KeyboardEvent): void {
    if (isChord(event)) {
      this.onChord(event);
      return;
    }
    if (this.open()) {
      this.onListKey(event);
      return;
    }
    const at = OPEN_KEYS[event.key];
    if (at) {
      event.preventDefault();
      this.openList(at);
    } else if (isPrintable(event)) {
      event.preventDefault();
      this.openList();
      this.typeAhead(event.key);
    }
  }

  /** The two chords of the pattern, Alt+ArrowDown (open) and Alt+ArrowUp
   *  (choose and close); every other one stays the browser's. */
  private onChord(event: KeyboardEvent): void {
    if (!event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.key === 'ArrowDown' && !this.open()) {
      event.preventDefault();
      this.openList();
    } else if (event.key === 'ArrowUp' && this.open()) {
      event.preventDefault();
      this.choose(this.active());
    }
  }

  /** The open list's keys; focus is on the trigger the whole time. */
  onListKey(event: KeyboardEvent): void {
    const move = this.moveFor(event.key);
    if (move !== null) {
      event.preventDefault();
      this.moveTo(move);
      return;
    }
    const typingSpace = event.key === ' ' && this.typed !== '';
    const action = typingSpace ? undefined : this.listActions[event.key];
    if (action) {
      action(event);
    } else if (isPrintable(event)) {
      event.preventDefault();
      this.typeAhead(event.key);
    }
  }

  private moveFor(key: string): number | null {
    const last = this.choices().length - 1;
    const moves: Record<string, () => number> = {
      ArrowDown: () => Math.min(this.active() + 1, last),
      ArrowUp: () => Math.max(this.active() - 1, 0),
      Home: () => 0,
      End: () => last,
    };
    return moves[key]?.() ?? null;
  }

  private readonly listActions: Readonly<Record<string, (event: KeyboardEvent) => void>> = {
    Enter: (event) => {
      event.preventDefault();
      this.choose(this.active());
    },
    ' ': (event) => {
      event.preventDefault();
      this.choose(this.active());
    },
    Escape: (event) => {
      // A drawer or dialog around the select must not close on the same key.
      event.preventDefault();
      event.stopPropagation();
      this.close(true);
    },
    // Tab keeps its default: the choice is made and focus moves on.
    Tab: () => {
      this.commit(this.active());
      this.close(false);
    },
  };

  /** Letters typed within TYPEAHEAD_MS of each other, lower-cased. */
  private typed = '';
  private typedTimer: ReturnType<typeof setTimeout> | null = null;

  private typeAhead(key: string): void {
    this.clearTyped(false);
    this.typedTimer = setTimeout(() => this.clearTyped(), TYPEAHEAD_MS);
    this.typed += key.toLowerCase();
    const found = matchOption(this.choices(), this.typed, this.active());
    if (found >= 0) this.moveTo(found);
  }

  /** Stops the pending reset; `reset` also empties the search. */
  private clearTyped(reset = true): void {
    if (this.typedTimer !== null) clearTimeout(this.typedTimer);
    this.typedTimer = null;
    if (reset) this.typed = '';
  }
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
