import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';

let nextId = 0;

/**
 * An on/off switch (spec v227 §4): a native button with `role="switch"`, so
 * Space and Enter toggle it and the visible label is its accessible name.
 *
 * `mixed` is for a group switch over a partly-on set (a Settings family): it
 * reads `aria-checked="mixed"`, and a tap turns the whole set on. Controlled:
 * it emits the wanted value and shows whatever `checked` the parent passes back.
 *
 * At least --hit-min tall, which _tokens.scss raises to 44px on touch and below
 * 1024px; the label wraps rather than truncating.
 */
@Component({
  selector: 'sb-switch',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <button type="button" role="switch" class="switch" [attr.aria-checked]="ariaChecked()"
            [disabled]="disabled()" [attr.aria-describedby]="hint() ? hintId : null" (click)="toggle()">
      <span class="track" [class.on]="checked() && !mixed()" [class.mixed]="mixed()" aria-hidden="true">
        <span class="thumb"></span>
      </span>
      <span class="label">{{ label() }}</span>
    </button>
    @if (hint(); as text) {
      <span class="hint" [id]="hintId">{{ text }}</span>
    }
  `,
  styleUrl: './switch.component.scss',
})
export class Switch {
  readonly label = input.required<string>();
  readonly checked = input(false);
  readonly mixed = input(false);
  readonly disabled = input(false);
  readonly hint = input<string | null>(null);
  /** The wanted value: `true` from mixed, otherwise the flip of `checked`. */
  readonly checkedChange = output<boolean>();

  protected readonly hintId = `sb-switch-hint-${nextId++}`;
  protected readonly ariaChecked = computed(() => (this.mixed() ? 'mixed' : String(this.checked())));

  protected toggle(): void {
    if (this.disabled()) return;
    this.checkedChange.emit(this.mixed() ? true : !this.checked());
  }
}
