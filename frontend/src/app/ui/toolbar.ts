import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  computed,
  effect,
  inject,
  input,
  signal,
  viewChild,
} from '@angular/core';

import { Viewport, ViewportService } from './breakpoints';
import { isInline } from './priority';

/**
 * A control bar that collapses rather than stacks — v95 §4.2.
 *
 * The problem this exists for: Trades at 390px put eight filter selects, a
 * date range, a column picker and two destructive buttons in a vertical
 * column ~1700px tall, so the first trade row was four screens down. Stacking
 * is what a flex-wrap bar does when it runs out of width, and it is the wrong
 * answer for a bar with more than about four controls.
 *
 * Controls are projected by `[slot]` and REPARENTED — the same element is
 * moved between the inline row and the sheet, never destroyed and rebuilt. A
 * control that was recreated would lose its focus, its open dropdown and any
 * uncommitted text the moment the viewport crossed a breakpoint mid-edit.
 *
 * That is also why the projection is manual rather than a pair of
 * `<ng-content select>` outlets: `select` is a static attribute and each
 * outlet projects once, so a set of control ids only known at runtime cannot
 * be expressed with it. Content lands in one hidden holder and an effect
 * appends each element to the container its floor puts it in.
 *
 * The consequence for call sites: every projected control must be a single
 * element carrying `slot="<id>"`, and must not sit inside a host-side `@if`
 * or `@for` — Angular would reinsert it at its declared position, undoing the
 * move.
 *
 * v277 §2.3 (correction 1): what does not fit goes behind **More filters**,
 * which says how many hidden filters are active ("More filters (2)").
 */
export interface ToolbarControl {
  /** Matches the projected element's `slot` attribute. */
  id: string;
  /** Used in the sheet's heading and for the accessible name. */
  label: string;
  inlineFrom?: Viewport;
  /** Non-default — counted on More filters. See v95 §5 guard 1. */
  active?: boolean;
}

/**
 * Which controls sit in the row and which go behind More filters (v277 §2.3).
 * The row is the longest declaration-order prefix whose floors are met: the
 * first control below its floor and every one after it are hidden, so the
 * last-declared leave first, by declared floor, never by measurement. A
 * caller whose floors fall (an `xs` control after an `md` one) sees the `xs`
 * one hidden too (index Handoff item 4).
 */
export function splitControls(
  controls: readonly ToolbarControl[],
  viewport: Viewport,
): { inline: ToolbarControl[]; hidden: ToolbarControl[] } {
  const cut = controls.findIndex((control) => !isInline(control.inlineFrom, viewport));
  const at = cut === -1 ? controls.length : cut;
  return { inline: controls.slice(0, at), hidden: controls.slice(at) };
}

@Component({
  selector: 'sb-toolbar',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="toolbar-inline" #inlineHost></div>

    <!-- Always rendered (V277-28b anchors its popover here); hidden while nothing is hidden. -->
    <button
      type="button"
      class="toolbar-sheet-button"
      [hidden]="!hidden().length"
      [attr.aria-expanded]="open()"
      [attr.aria-label]="buttonLabel()"
      (click)="open.set(!open())"
    >{{ buttonText() }}</button>

    <div class="toolbar-sheet" [class.open]="open()" #sheetHost></div>

    <div class="toolbar-source" hidden #sourceHost><ng-content /></div>
  `,
  styleUrl: './toolbar.component.scss',
})
export class Toolbar {
  private readonly viewportService = inject(ViewportService);

  readonly controls = input<ToolbarControl[]>([]);
  /** Test override — jsdom resolves no media query. */
  readonly viewportAt = input<Viewport | null>(null);

  protected readonly open = signal(false);

  private readonly inlineHost = viewChild.required<ElementRef<HTMLElement>>('inlineHost');
  private readonly sheetHost = viewChild.required<ElementRef<HTMLElement>>('sheetHost');
  private readonly sourceHost = viewChild.required<ElementRef<HTMLElement>>('sourceHost');

  protected readonly viewport = computed<Viewport>(
    () => this.viewportAt() ?? this.viewportService.viewport(),
  );
  protected readonly split = computed(() => splitControls(this.controls(), this.viewport()));
  protected readonly hidden = computed(() => this.split().hidden);

  /** Guard 1 (v95 §5): a filter you cannot see that narrows your data is a
   *  correctness bug, so the ACTIVE hidden ones are counted on the button. */
  readonly hiddenActive = computed(() => this.hidden().filter((control) => control.active).length);
  protected readonly buttonText = computed(() => {
    const active = this.hiddenActive();
    return active ? `More filters (${active})` : 'More filters';
  });
  protected readonly buttonLabel = computed(() => `${this.buttonText()}, ${this.hidden().length} hidden`);

  constructor() {
    // Nothing hidden, nothing to show: never reopen on the next narrowing.
    effect(() => {
      if (!this.hidden().length) this.open.set(false);
    });
    effect(() => this.arrange());
  }

  /**
   * Puts every projected control in its container, in `controls` order; one
   * that names no declared control goes to the end of the sheet. A node already
   * at its position is left alone, so it keeps focus and uncommitted text.
   */
  private arrange(): void {
    const inlineIds = new Set(this.split().inline.map((control) => control.id));
    const order = new Map(this.controls().map((control, index) => [control.id, index]));
    const rank = (element: HTMLElement) => order.get(element.getAttribute('slot') ?? '') ?? order.size;
    const elements = this.slotted().sort((a, b) => rank(a) - rank(b));
    const inline = elements.filter((element) => inlineIds.has(element.getAttribute('slot') ?? ''));

    this.place(this.inlineHost().nativeElement, inline);
    this.place(this.sheetHost().nativeElement, elements.filter((element) => !inline.includes(element)));
  }

  private place(host: HTMLElement, elements: HTMLElement[]): void {
    elements.forEach((element, index) => {
      const current = host.children[index] ?? null;
      if (current !== element) host.insertBefore(element, current);
    });
  }

  /** Every projected control, wherever it currently sits. */
  private slotted(): HTMLElement[] {
    return [this.sourceHost(), this.inlineHost(), this.sheetHost()]
      .flatMap((host) => [...host.nativeElement.children])
      .filter((node): node is HTMLElement => node instanceof HTMLElement && node.hasAttribute('slot'));
  }
}
