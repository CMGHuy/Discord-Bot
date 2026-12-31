import { ChangeDetectionStrategy, Component, ElementRef, Renderer2, computed, effect, inject, input } from '@angular/core';

export type ButtonVariant =
  | 'primary'
  | 'secondary'
  | 'danger'
  | 'danger-quiet'
  | 'ghost'
  | 'icon'
  | 'link'
  | 'danger-icon';

/**
 * The button variants spec 3's inventory names, and no others (see
 * `ButtonVariant` above for the current list).
 *
 * Applied to a NATIVE `<button>` through an attribute selector rather than
 * wrapping one in a custom element. A wrapper has to re-implement `disabled`,
 * `type="submit"`, focus, the Enter/Space keys and the accessibility tree, and
 * usually re-implements most of them. This way the element in the DOM is
 * the button the browser already knows how to operate, and this component only
 * supplies the paint.
 *
 * Two danger variants (v195 Phase 2, correction 6), so a halt never looks
 * like housekeeping:
 * - `danger` is the solid loss-colour fill, for the killswitch ALONE -- the
 *   one safety control. button.spec.ts fails if any other workspace uses it.
 * - `danger-quiet` is every other irreversible action -- close all, clear,
 *   restart, discard, delete. Since v277 §2.1 it is quiet at rest (no
 *   outline, secondary text) and turns red, outlined and tinted only on
 *   hover or keyboard focus, as `danger-icon` already did.
 * Both pair with `ConfirmDialog` (its `dangerVariant` input) and its
 * hold-to-confirm, which is what makes those actions hard to trigger by
 * accident. `danger-icon` is a v77 addition for destructive icon-only
 * controls, and pairs with `ConfirmDialog` exactly as `danger-quiet` does.
 *
 * `primary` is the one filled button on a page (v277 §2.1): the neutral
 * light fill under Trading desk, the blue fill under Dark blue, both read
 * from `--btn-fill`.
 *
 * v80 D4 restyles every variant through tokens. v277 §2.1 deleted `chip` and
 * `segment`: a one-of-N choice is `sb-segmented`, an independent toggle is
 * `secondary` with `[pressed]`.
 */
@Component({
  selector: 'button[sb-button]',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<ng-content />`,
  host: {
    '[class]': 'classes()',
    '[class.pressed]': 'pressed() === true',
    '[attr.aria-busy]': 'loading() || null',
    '[disabled]': 'disabled() || loading() || null',
  },
  styleUrl: './button.component.scss',
})
export class Button {
  readonly variant = input<ButtonVariant>('secondary');
  readonly disabled = input(false);
  /** Disables the button and marks it busy, so a slow command cannot be sent
   *  twice by an impatient second click. */
  readonly loading = input(false);
  /**
   * v277 §2.1 (correction 2): an independent on/off toggle. `null` (the
   * default) is a plain button with no `aria-pressed`; `true`/`false` render
   * `aria-pressed` and, while true, the `pressed` class, which the secondary
   * variant draws in accent text and border. A one-of-N choice is
   * `sb-segmented`, not a row of pressed buttons.
   */
  readonly pressed = input<boolean | null>(null);

  protected readonly classes = computed(() => this.variant());

  constructor() {
    this.syncAriaPressed(inject<ElementRef<HTMLButtonElement>>(ElementRef).nativeElement, inject(Renderer2));
  }

  /** Not a host binding: a `null` binding would strip the `aria-pressed` a
   *  call site sets itself. The attribute is written only while `pressed` is
   *  set, and removed only if this component wrote it. */
  private syncAriaPressed(element: HTMLButtonElement, renderer: Renderer2): void {
    let written = false;
    effect(() => {
      const pressed = this.pressed();
      if (pressed !== null) {
        renderer.setAttribute(element, 'aria-pressed', String(pressed));
      } else if (written) {
        renderer.removeAttribute(element, 'aria-pressed');
      }
      written = pressed !== null;
    });
  }
}
