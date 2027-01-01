import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  Injector,
  afterNextRender,
  computed,
  effect,
  inject,
  input,
  output,
  signal,
  viewChild,
} from '@angular/core';

import { Viewport, ViewportService } from './breakpoints';
import { PopoverDismiss, PopoverPanel } from './popover-panel';
import { isInline } from './priority';
import { Button } from './button';
import { Icon } from './icon';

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
 * From 1024px it opens a popover (sbPopoverPanel), below it the inline sheet.
 * An active filter behind it shows as a removable chip on a line under the
 * row; "N active" and Clear all end the row whenever any filter is on,
 * inline or hidden, so Clear all never disappears (v277 §2.3, correction 1).
 */
export interface ToolbarControl {
  /** Matches the projected element's `slot` attribute. */
  id: string;
  /** Used in the sheet's heading and for the accessible name. */
  label: string;
  inlineFrom?: Viewport;
  /** Non-default: counted by More filters (n) and, while hidden, shown as a
   *  removable chip. See v95 §5 guard 1 and v277 §2.3. */
  active?: boolean;
  /** The chip's words while this control is hidden and active ("Ticker:
   *  AAPL"); the label when absent or empty. */
  chip?: string | null;
}

let nextToolbarId = 0;

/** What Tab would reach: a roving-tabindex group's other members (sb-segmented) are left out. */
const FOCUSABLE = ['button:not(:disabled)', 'input:not(:disabled)', 'select:not(:disabled)', 'textarea:not(:disabled)', 'a[href]', '[tabindex="0"]']
  .map((selector) => `${selector}:not([tabindex="-1"])`)
  .join(', ');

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
  imports: [PopoverPanel, Button, Icon],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="toolbar-inline" #inlineHost></div>

    <!-- Always rendered: it anchors the popover. Hidden while nothing is hidden. -->
    <button
      #moreButton
      type="button"
      class="toolbar-sheet-button"
      [hidden]="!hidden().length"
      [attr.aria-expanded]="open()"
      [attr.aria-controls]="wide() ? popoverId : sheetId"
      [attr.aria-label]="buttonLabel()"
      (click)="toggle()"
      (keydown.escape)="onButtonEscape($event)"
      (focusout)="onFocusOut($event)"
    >{{ buttonText() }}</button>

    <!-- v277 §2.3: the summary ends the row whenever any filter is on, inline or hidden. -->
    @if (activeTotal() > 0) {
      <span class="toolbar-summary">
        <span class="toolbar-active num">{{ activeTotal() }} active</span>
        <button sb-button variant="ghost" type="button" class="toolbar-clear" (click)="clearedAll.emit()">Clear all</button>
      </span>
    }

    <!-- Never inside an @if: a control reparented into a destroyed block is destroyed with it. -->
    <div
      #popover
      class="toolbar-popover"
      role="group"
      aria-label="More filters"
      [id]="popoverId"
      [sbPopoverPanel]="moreButton"
      [open]="open() && wide()"
      [fit]="true"
      (dismissed)="onDismissed($event)"
      (focusout)="onFocusOut($event)"
    >
      <div class="toolbar-popover-body" #popoverHost></div>
    </div>

    <!-- v277 §2.3: one removable chip per hidden active filter; the line exists only while there is one. -->
    @if (chips().length) {
      <div class="toolbar-chips" role="group" aria-label="Hidden filters in use">
        @for (chip of chips(); track chip.id) {
          <button type="button" class="filter-chip" [attr.aria-label]="'Remove ' + chip.text" (click)="remove(chip.id)">
            <span class="filter-chip-text">{{ chip.text }}</span>
            <sb-icon name="close" title="" />
          </button>
        }
      </div>
    }

    <div class="toolbar-sheet" [id]="sheetId" [class.open]="open() && !wide()" #sheetHost></div>

    <div class="toolbar-source" hidden #sourceHost><ng-content /></div>
  `,
  styleUrl: './toolbar.component.scss',
})
export class Toolbar {
  private readonly viewportService = inject(ViewportService);

  readonly controls = input<ToolbarControl[]>([]);
  /** Test override — jsdom resolves no media query. */
  readonly viewportAt = input<Viewport | null>(null);
  /** v277 §2.3: every active filter, inline or hidden, as the caller counts
   *  them; above 0 the row ends with "N active" and Clear all. */
  readonly activeTotal = input(0);
  /** A chip's remove: the id of the control whose filter to reset. */
  readonly removed = output<string>();
  /** Clear all: reset every filter, inline or hidden. */
  readonly clearedAll = output<void>();

  protected readonly open = signal(false);
  private readonly id = nextToolbarId++;
  protected readonly popoverId = `sb-toolbar-more-${this.id}`;
  protected readonly sheetId = `sb-toolbar-sheet-${this.id}`;
  private readonly moreButton = viewChild.required<ElementRef<HTMLButtonElement>>('moreButton');
  private readonly popoverHost = viewChild.required<ElementRef<HTMLElement>>('popoverHost');
  private readonly popover = viewChild.required<ElementRef<HTMLElement>>('popover');
  private readonly injector = inject(Injector);

  private readonly inlineHost = viewChild.required<ElementRef<HTMLElement>>('inlineHost');
  private readonly sheetHost = viewChild.required<ElementRef<HTMLElement>>('sheetHost');
  private readonly sourceHost = viewChild.required<ElementRef<HTMLElement>>('sourceHost');

  protected readonly viewport = computed<Viewport>(
    () => this.viewportAt() ?? this.viewportService.viewport(),
  );
  /** v277 §2.3: from 1024px hidden controls open in a popover; below it, in the inline sheet. */
  protected readonly wide = computed(() => isInline('md', this.viewport()));
  protected readonly split = computed(() => splitControls(this.controls(), this.viewport()));
  protected readonly hidden = computed(() => this.split().hidden);

  /** Guard 1 (v95 §5): a filter you cannot see that narrows your data is a
   *  correctness bug, so the ACTIVE hidden ones are counted on the button. */
  readonly hiddenActive = computed(() => this.hidden().filter((control) => control.active).length);
  /** The chip line: each hidden control that is narrowing the data, in its own words. */
  protected readonly chips = computed(() =>
    this.hidden()
      .filter((control) => control.active)
      .map((control) => ({ id: control.id, text: control.chip || control.label })),
  );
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
   * that names no declared control goes to the end of the hidden ones (the
   * popover from 1024px, the sheet below). A node already at its position is left alone, so it keeps focus and uncommitted text.
   */
  private arrange(): void {
    const inlineIds = new Set(this.split().inline.map((control) => control.id));
    const order = new Map(this.controls().map((control, index) => [control.id, index]));
    const rank = (element: HTMLElement) => order.get(element.getAttribute('slot') ?? '') ?? order.size;
    const elements = this.slotted().sort((a, b) => rank(a) - rank(b));
    const inline = elements.filter((element) => inlineIds.has(element.getAttribute('slot') ?? ''));

    this.place(this.inlineHost().nativeElement, inline);
    const hiddenHost = (this.wide() ? this.popoverHost() : this.sheetHost()).nativeElement;
    this.place(hiddenHost, elements.filter((element) => !inline.includes(element)));
  }

  private place(host: HTMLElement, elements: HTMLElement[]): void {
    elements.forEach((element, index) => {
      const current = host.children[index] ?? null;
      if (current !== element) host.insertBefore(element, current);
    });
  }

  /** The chip leaves with its filter; More filters stays, since its control is still hidden. */
  protected remove(id: string): void {
    this.removed.emit(id);
    this.moreButton().nativeElement.focus();
  }

  /** Opening the popover takes focus into it, as sb-date-range's does: Tab from More filters
   *  would otherwise reach Clear all first. The sheet below 1024px is in the page and in order. */
  protected toggle(): void {
    this.open.set(!this.open());
    if (!this.open() || !this.wide()) return;
    // The panel is shown during this render; a hidden element cannot take focus before it.
    afterNextRender(
      () => this.popoverHost().nativeElement.querySelector<HTMLElement>(FOCUSABLE)?.focus(),
      { injector: this.injector },
    );
  }

  /** Tab out of More filters or its popover leaves nothing floating over the page. */
  protected onFocusOut(event: FocusEvent): void {
    const next = event.relatedTarget as Node | null;
    if (!next || !this.wide()) return;
    if (this.popover().nativeElement.contains(next) || this.moreButton().nativeElement.contains(next)) return;
    this.open.set(false);
  }

  /** The popover asks; the toolbar closes it, refocusing More filters after Escape (V277-22). */
  protected onDismissed(reason: PopoverDismiss): void {
    this.open.set(false);
    if (reason === 'escape') this.moreButton().nativeElement.focus();
  }

  /** Focus stays on More filters after a click, outside the popover's own Escape handler. */
  protected onButtonEscape(event: Event): void {
    if (!this.open() || !this.wide()) return;
    // A drawer around the toolbar must not close on the same key.
    event.preventDefault();
    event.stopPropagation();
    this.open.set(false);
  }

  /** Every projected control, wherever it currently sits. */
  private slotted(): HTMLElement[] {
    return [this.sourceHost(), this.inlineHost(), this.popoverHost(), this.sheetHost()]
      .flatMap((host) => [...host.nativeElement.children])
      .filter((node): node is HTMLElement => node instanceof HTMLElement && node.hasAttribute('slot'));
  }
}
