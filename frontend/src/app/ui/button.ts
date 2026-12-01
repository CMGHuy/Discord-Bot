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
  styles: `
    :host {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: var(--space-6);
      min-height: var(--control-h);
      padding: 0 var(--space-14);
      border: 1px solid transparent;
      border-radius: var(--control-radius);
      font-family: var(--font-sans);
      font-size: var(--text-table);
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      cursor: pointer;
      transition: background var(--transition), border-color var(--transition),
        color var(--transition), filter var(--dur-base) var(--ease-out),
        transform var(--dur-instant) var(--ease-out), box-shadow var(--dur-base) var(--ease-out);
    }
    :host(:focus-visible) { outline: 1px solid var(--accent); outline-offset: 2px; }
    :host([disabled]) { opacity: 0.45; cursor: default; }
    /* Press (v168 §3 #5), every device. On touch, where nothing hovers, the
       press also tints; an inset shadow is a fill, not elevation, so G3
       does not count it. */
    :host(:not([disabled]):active) { transform: scale(.97); }
    @media (hover: none) {
      :host(:not([disabled]):active) { box-shadow: inset 0 0 0 100vmax var(--accent-soft); }
    }

    /* Blue is interactive-only, which is exactly what a primary button is --
       the one place the accent is allowed to carry weight. v80 D1 split the
       accent: --accent (#5593ff) is the text-safe blue and too light to carry
       white ink, so a filled button paints --accent-fill (#2962ff) with
       --on-accent on top, 4.90:1.
       Superseded by v167 (docs/superpowers/specs/2026-10-16-v167-arctic-navy-token-foundation-design.md §3):
       the fill is the tier-3 gradient --btn-fill, from --accent-fill-hi
       (#2474d2, white 4.66:1) down to --accent-fill (#1c6dd0, white
       5.06:1); --accent is now #7cc4ff. A gradient is an image, so it goes
       in background, never background-color, and does not transition:
       hover swaps to --btn-fill-hover, and v168 animates it with filter and
       glow. */
    :host(.primary) { background: var(--btn-fill); color: var(--on-accent); }
    /* v168 §3 #5: a gradient cannot transition, so the hover's change is
       carried by brightness (which can) and by the accent glow that
       styles/_motion.scss casts -- a component never casts its own elevation
       shadow (primitives.spec.ts G3). */
    :host(.primary:not([disabled]):hover) { background: var(--btn-fill-hover); filter: brightness(1.1); }

    /* A hairline on whatever ground it sits on. Panels separate by hairlines
       now (v80 D3), and a raised fill made every secondary look pressed. */
    :host(.secondary) {
      background: transparent;
      border-color: var(--border-strong);
      color: var(--text);
    }
    :host(.secondary:not([disabled]):hover) { border-color: var(--text-muted); background: var(--surface-raised); }

    /* Red here is not P&L -- it is the one sanctioned exception, because an
       irreversible control that does not look dangerous is worse than a
       colour rule kept perfectly.

       v195: the solid fill is the killswitch's alone. --bg ink on --neg
       clears 6:1 (button.spec.ts pins >= 4.5). Hover brightens the fill,
       which only raises the contrast. */
    :host(.danger) {
      background: var(--neg);
      border-color: var(--neg);
      color: var(--bg);
    }
    :host(.danger:not([disabled]):hover) { filter: brightness(1.1); }

    /* Every other irreversible action: the outline danger had until v195.
       Fills on hover (v80 D4): the moment before an irreversible click is
       the one place this control should shout. */
    :host(.danger-quiet) {
      background: transparent;
      border-color: var(--neg);
      color: var(--neg);
    }
    :host(.danger-quiet:not([disabled]):hover) { background: var(--neg); color: var(--bg); }

    :host(.ghost) { min-width: var(--hit-min); background: transparent; color: var(--text-secondary); }
    :host(.ghost:not([disabled]):hover) { color: var(--text); background: var(--surface-raised); }

    :host(.icon) {
      min-height: var(--control-h);
      padding: var(--space-4);
      background: transparent;
      color: var(--text-muted);
      line-height: 1;
    }
    :host(.icon:not([disabled]):hover) { color: var(--text); background: var(--surface-raised); }

    /* A destructive icon control. Not expressible as \`icon\` plus
       \`danger-quiet\`: \`classes\` emits exactly one variant class,
       deliberately. Geometry is \`icon\`'s; the colour is \`danger-quiet\`'s. Every call site must supply an
       aria-label -- the icon inside is aria-hidden, so without one the
       control announces nothing at all. */
    :host(.danger-icon) {
      padding: var(--space-4);
      min-width: 0;
      border-color: transparent;
      background: transparent;
      /* Quiet until reached for. A saturated red bin on all 77 watchlist rows
         was the loudest thing on the page and one tap from a delete; it now
         stays out of the way and turns red only on hover or focus. */
      color: var(--text-muted);
      line-height: 1;
    }
    :host(.danger-icon:not([disabled]):hover),
    :host(.danger-icon:not([disabled]):focus-visible) {
      color: var(--neg);
      background: color-mix(in srgb, var(--neg) 14%, transparent);
    }

    /* Deprecated (v80 D4): a toggle is sb-segmented now. Kept working until
       Migration moves the call sites.

       A filter toggle. Reads as a chip, behaves as a button: versions/ had
       four of these hand-rolled because no variant covered a control that is
       a chip in appearance and a toggle in function. \`.on\` is the pressed
       state and pairs with aria-pressed at the call site. */
    :host(.chip) {
      min-height: var(--control-h);
      min-width: var(--hit-min);
      padding: var(--space-4) var(--space-8);
      border-color: var(--border);
      border-radius: var(--chip-radius);
      background: var(--surface-raised);
      color: var(--text-secondary);
      font-size: var(--text-chip);
      font-weight: 500;
    }
    :host(.chip:not([disabled]):hover) { border-color: var(--border-strong); color: var(--text); }
    :host(.chip.on) {
      border-color: var(--accent);
      background: var(--accent-soft);
      color: var(--text);
    }

    /* Deprecated (v80 D4) with chip above, for the same sb-segmented.

       One cell of a segmented control. The group owns the outer border and
       the radius; a segment owns only its divider, so segments sit flush. */
    :host(.segment) {
      border-color: transparent;
      border-radius: 0;
      background: transparent;
      color: var(--text-secondary);
      font-weight: 500;
    }
    :host(.segment:not([disabled]):hover) { color: var(--text); }
    :host(.segment.current) { background: var(--accent-soft); color: var(--text); }

    /* A button that must look like a link because it sits in running text.
       Still a button: it performs an action rather than navigating, and an
       <a> without an href is not focusable. */
    :host(.link) {
      min-height: var(--control-h);
      min-width: var(--hit-min);
      padding: 0;
      background: transparent;
      color: var(--accent);
      font-size: var(--text-table);
      font-weight: 500;
    }
    :host(.link:not([disabled]):hover) { text-decoration: underline; }

    /* v240 §3 (index Decision 6): doctena uppercases its text buttons only.
       Icon controls, filter chips, segmented tabs and inline links keep the
       label as written. :host(.x) outranks :host, so order is free. */
    :host(.icon), :host(.danger-icon), :host(.chip), :host(.segment), :host(.link) { text-transform: none; letter-spacing: normal; }

    /* v80 D4 -- a finger needs a square target. The same condition as the
       _tokens.scss touch block (phone and tablet since v179), where
       --control-h is already 44px. */
    @media (pointer: coarse), (max-width: 1023px) {
      :host(.icon), :host(.danger-icon) { min-width: var(--control-h); min-height: var(--control-h); }
    }
  `,
})
export class Button {
  readonly variant = input<ButtonVariant>('secondary');
  readonly disabled = input(false);
  /** Disables the button and marks it busy, so a slow command cannot be sent
   *  twice by an impatient second click. */
  readonly loading = input(false);

  protected readonly classes = computed(() => this.variant());
}
