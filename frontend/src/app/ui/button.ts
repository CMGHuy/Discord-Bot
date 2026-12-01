import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

export type ButtonVariant =
  | 'primary'
  | 'secondary'
  | 'danger'
  | 'danger-quiet'
  | 'ghost'
  | 'icon'
  | 'chip'
  | 'segment'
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
 * - `danger-quiet` (the look `danger` had until v195: a loss-colour outline
 *   that fills on hover) is every other irreversible action -- close all,
 *   clear, restart, discard, delete.
 * Both pair with `ConfirmDialog` (its `dangerVariant` input), which is what
 * makes those actions hard to trigger by accident. `danger-icon` is a v77
 * addition for destructive icon-only controls, and pairs with
 * `ConfirmDialog` exactly as `danger-quiet` does.
 *
 * v80 D4 restyles every variant through tokens. `segment` and `chip` are
 * deprecated in favour of `sb-segmented`; Migration moves their call sites.
 */
@Component({
  selector: 'button[sb-button]',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `<ng-content />`,
  host: {
    '[class]': 'classes()',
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

  protected readonly classes = computed(() => this.variant());
}
