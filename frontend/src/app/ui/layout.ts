import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  afterRenderEffect,
  computed,
  effect,
  inject,
  input,
  output,
  signal,
  untracked,
  viewChild,
} from '@angular/core';

import { Viewport, ViewportService } from './breakpoints';
import { FocusTrap } from './focus-trap';
import { DIALOG_CLOSING_EVENT, Hint } from './hint';
import { Icon, IconName } from './icon';
import { playExit } from './motion/exit';
import { IndicatorBox, indicatorTransform, measureIndicator } from './motion/indicator';
import { MotionService } from './motion/motion.service';
import { isInline } from './priority';
import { edgeFades, revealActive } from './scroll-rail';
import { OverlayStateService } from './overlay-state';

/* Spec 3's layout inventory: panel, tab bar, split view, drawer. */

/**
 * A titled box. The default container for anything that is not a full
 * workspace — an Analytics section, the Risk exposure table, a detail tab.
 *
 * The `actions` slot exists so a panel's controls sit on its own header rather
 * than floating above it; a filter that belongs to one table should be
 * unambiguously attached to that table.
 *
 * v195 Phase 2: a surface step and a 1px hairline (--panel-bg, --panel-border),
 * no lift and no shadow; a 13px sentence-case title with its hint right
 * beside it; padding from --panel-pad, so the panel follows row density.
 */
@Component({
  selector: 'sb-panel',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Hint, Icon],
  template: `
    <section class="panel sb-panel">
      @if (heading(); as text) {
        <header [class.ruled]="flush() || divided()">
          <h2>{{ text }}</h2>
          @if (description(); as about) {
            <!-- v194 A3: the hint answers hover, tap and keyboard focus alike;
                 the host carries no native title. A panel with a richer hint
                 of its own turns this one off. -->
            @if (descriptionHint()) {
              <sb-hint [text]="about" [label]="'About ' + text" align="left" />
            }
          }
          <div class="actions">
            <ng-content select="[panel-actions]" />
            @if (collapsible()) {
              <button
                type="button"
                class="panel-toggle"
                [attr.aria-expanded]="expanded()"
                [attr.aria-label]="(expanded() ? 'Collapse ' : 'Expand ') + text"
                (click)="expanded.set(!expanded())"
              ><sb-icon [name]="expanded() ? 'down' : 'expand'" title="" /></button>
            }
          </div>
        </header>
      }
      @if (collapsed()) {
        <p class="panel-digest">{{ digest() }}</p>
      } @else {
        @if (problem(); as reason) {
          <p class="panel-problem" role="status"><sb-icon class="glyph" name="risk" title="" />{{ reason }}</p>
        }
        <div class="body" [class.flush]="flush()" [class.tight]="!!heading() && !flush() && !divided()">
          <ng-content />
        </div>
      }
    </section>
  `,
  styleUrl: './layout.panel.component.scss',
})
export class Panel {
  readonly heading = input<string | null>(null);
  /** What this panel is about, in a sentence or two: shown as a tooltip when
   *  the panel is hovered, and as an info hint in its header for touch and
   *  keyboard. Optional, but every Dashboard panel sets one. */
  readonly description = input<string | null>(null);
  /** False when the panel already carries a richer hint of its own (Open
   *  positions): the tooltip still shows, the second glyph does not. */
  readonly descriptionHint = input(true);
  readonly flush = input(false);
  /** v186 D2: draw the header rule on a non-flush body that opens with a tab
   *  strip or a table, where the rule separates the title from a second row
   *  of chrome. A flush panel is always ruled. */
  readonly divided = input(false);


  /** The narrowest viewport at which this panel renders in full — v95 §4.3. */
  readonly inlineFrom = input<Viewport | undefined>(undefined);
  /** One line answering the panel's own question. `null` means this panel has
   *  nothing worth saying in one line, and it therefore never collapses —
   *  v95 §4.3. A digest of '—' above a panel with real content is the defect
   *  this rule exists to prevent. */
  readonly digest = input<string | null>(null);
  /**
   * Why this panel must not be collapsed right now — v95 §5 guard 2.
   *
   * Stale data, a failed load, or a scope that makes the number
   * unrepresentative. Set, the panel force-expands, renders the reason, and
   * drops its toggle: a warning the user can fold back behind a digest that
   * does not mention it is a warning that does not exist.
   */
  readonly problem = input<string | null>(null);
  /** Test override — jsdom resolves no media query. */
  readonly viewportAt = input<Viewport | null>(null);

  protected readonly expanded = signal(false);

  private readonly viewportService = inject(ViewportService);
  private readonly viewport = computed<Viewport>(
    () => this.viewportAt() ?? this.viewportService.viewport(),
  );

  protected readonly collapsible = computed(
    () => this.problem() === null
      && this.digest() !== null
      && !isInline(this.inlineFrom(), this.viewport()),
  );

  protected readonly collapsed = computed(
    () => this.collapsible() && !this.expanded(),
  );
}

export interface Tab {
  id: string;
  label: string;
  /** Optional -- every existing caller (Trade detail's five tabs,
   *  Analytics' four) omits this and renders exactly as before. Set only
   *  by callers that want an icon rendered before the label AND, below
   *  `sm`, in PLACE of it (the label stays as the tab's accessible name
   *  via title/aria-label even when hidden visually) -- see
   *  positions-table.ts's lifecycle tabs. */
  icon?: IconName;
  /** Optional -- shown only alongside `icon`, and only below `md`, as
   *  "· N" next to the icon once the label text itself is hidden there
   *  (see positions-table.ts's per-status counts). A tab with no `icon`
   *  never renders this, regardless of whether it's set. */
  count?: number;
}

/**
 * The tab strip over Trade detail's five tabs and Analytics' four.
 *
 * Tabs here are sections of one entity, which is the only thing they are
 * allowed to be: Trades deliberately uses a filter chip row for status instead,
 * because tabs over statuses would reintroduce the "separate page per state"
 * model the whole IA change exists to abolish.
 *
 * Arrow keys move between tabs, which is what the tab pattern requires and
 * what a row of plain buttons does not give you.
 */
@Component({
  selector: 'sb-tab-bar',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icon],
  host: { '(window:resize)': 'measure()' },
  template: `
    <div class="strip" [class.fade-start]="fadeStart()" [class.fade-end]="fadeEnd()">
      <div #tabList class="tabs" role="tablist" (keydown)="onKeydown($event)" (scroll)="measure()">
        @for (tab of tabs(); track tab.id) {
        <button
          type="button"
          role="tab"
          class="tab"
          [class.active]="tab.id === active()"
          [class.iconed]="!!tab.icon"
          [attr.aria-selected]="tab.id === active()"
          [attr.title]="tab.icon ? tab.label : null"
          [attr.aria-label]="tab.icon ? tab.label : null"
          [tabindex]="tab.id === active() ? 0 : -1"
          (click)="activeChange.emit(tab.id)"
        >
          @if (tab.icon) {
            <sb-icon [name]="tab.icon" />
          }
          <span class="label">{{ tab.label }}</span>
          @if (tab.icon && tab.count !== undefined) {
            <span class="count" aria-hidden="true">· {{ tab.count }}</span>
          }
        </button>
        }
        <span class="sb-indicator tab-indicator" aria-hidden="true" [class.ready]="indicatorReady()"
          [style.transform]="indicatorCss()" [style.visibility]="indicator() ? null : 'hidden'"></span>
      </div>
    </div>
  `,
  styleUrl: './layout.tab-bar.component.scss',
})
export class TabBar {
  readonly tabs = input.required<readonly Tab[]>();
  readonly active = input.required<string>();
  readonly activeChange = output<string>();
  private readonly tabList = viewChild.required<ElementRef<HTMLElement>>('tabList');
  protected readonly fadeStart = signal(false);
  protected readonly fadeEnd = signal(false);
  /** v256 §1: the active tab's box inside .tabs; null until it has been laid out. */
  protected readonly indicator = signal<IndicatorBox | null>(null, {
    equal: (a, b) => a?.left === b?.left && a?.width === b?.width,
  });
  /** False for the first box, so the underline jumps into place on mount and only later moves slide. */
  protected readonly indicatorReady = signal(false);
  protected readonly indicatorCss = computed(() => {
    const box = this.indicator();
    return box ? indicatorTransform(box) : null;
  });

  constructor() {
    // v179 §6b.5: after every render in which the active tab or the tab list
    // changed -- including the first, so a tab chosen by the URL is not left
    // off-screen -- bring the active tab into view, then re-measure the fades.
    afterRenderEffect((onCleanup) => {
      this.active();
      this.tabs();
      untracked(() => {
        this.reveal();
        onCleanup(this.observeGeometry());
      });
    });
  }

  private observeGeometry(): () => void {
    if (typeof ResizeObserver === 'undefined') return () => {};
    const list = this.tabList().nativeElement;
    // Font loading can widen preceding tabs after the first reveal without
    // changing the rail's own width. Observe the items as well as the rail.
    const observer = new ResizeObserver(() => this.reveal());
    observer.observe(list);
    list.querySelectorAll('[role="tab"]').forEach((tab) => observer.observe(tab));
    return () => observer.disconnect();
  }

  protected measure(): void {
    const fades = edgeFades(this.tabList().nativeElement);
    this.fadeStart.set(fades.start);
    this.fadeEnd.set(fades.end);
  }

  private reveal(): void {
    const list = this.tabList().nativeElement;
    const active = list.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]');
    revealActive(list, active);
    this.placeIndicator(active);
    this.measure();
  }

  /** The first box jumps into place; any later measure slides (.ready, styles/_motion.scss). */
  private placeIndicator(active: HTMLElement | null): void {
    const box = measureIndicator(active);
    this.indicatorReady.set(box !== null && this.indicator() !== null);
    this.indicator.set(box);
  }

  protected onKeydown(event: KeyboardEvent): void {
    const delta = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0;
    if (delta === 0) return;
    event.preventDefault();

    const tabs = this.tabs();
    const current = tabs.findIndex((tab) => tab.id === this.active());
    // Wraps, per the tab pattern: the end of the strip is not a dead end.
    const next = tabs[(current + delta + tabs.length) % tabs.length];
    if (next) this.activeChange.emit(next.id);
  }
}


/** How an `sb-control-row` lines up its items (v246 §A2): `baseline` (the
 * default, v179 §3.4) or `end`, the bottom edge, for a bar whose controls
 * all sit in sb-fields. */
export type ControlRowAlign = 'baseline' | 'end';

/**
 * The one sanctioned control row.
 *
 * Before this, 47 rows across the workspaces each picked their own
 * `align-items` — `center`, `baseline`, `flex-start`, `stretch` — and a row
 * mixing a labelled input with a bare button could not align under any of
 * them, because the two controls disagreed about where their label went and
 * differed by 4px in height. `--control-h` and the checkbox's top label fixed
 * the controls; this fixes the container.
 *
 * **`last baseline`, and the reason matters** (v179 §3.4; it was
 * `flex-end`). A labelled control is label-band + control-band; a bare
 * button is control-band only. Both END in a --control-h control with its
 * text centred, so their last baselines coincide exactly where their bottom
 * edges did -- the two still land on one line whatever the label does above.
 * Unlike `flex-end`, a plain text item in the row (the Versions "Running
 * now" label, a count, an N=) now sits on the controls' text line instead
 * of on their bottom border.
 *
 * **`align="end"`, opt-in** (v246 §A2, index Handoff 8 as amended). A bar
 * whose every control sits in an `sb-field` (ui/field.ts) opts into
 * `flex-end`: each field's label line is always present (an aria-hidden
 * filler when unlabelled), so its bottom edge is its control's bottom edge.
 * Only v246's bars set it (Calendar's month row); other rows keep the last
 * baseline above, so plain text stays on the controls' text line. From
 * 640px up only: below that every row is the full-width column.
 *
 * Flexbox already aligns per-line when wrapping — `align-items` applies within
 * each flex line, not across the container — so a wrapped second line aligns
 * with itself for free. That was never the bug; mismatched control heights
 * inside one line was.
 *
 * Every row collapses to a full-width column below `sm` (640px); v80 D4 made
 * that automatic. `stacked` still sets its class and does nothing else.
 */
@Component({
  selector: 'sb-control-row',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '[attr.data-align]': 'align()' },
  template: `<div class="row" [class.stacked]="stacked()"><ng-content /></div>`,
  styleUrl: './layout.control-row.component.scss',
})
export class ControlRow {
  readonly stacked = input(false);
  /** Bottom alignment for bars whose controls all sit in sb-fields.
   * Default: last baseline (v246 §A2). */
  readonly align = input<ControlRowAlign>('baseline');
}


/** What the drawer's ‹ › may do (spec v254 §1.1); `null` draws no stepper. */
export interface DrawerStepper { hasPrev: boolean; hasNext: boolean }

/** Elements that own ←/→ themselves: typing, choosing, tabs, sliders, grids. */
const OWNS_ARROWS = 'input, textarea, select, [contenteditable]:not([contenteditable="false"]), '
  + '[role="slider"], [role="tab"], [role="radio"], [role="option"], [role="gridcell"], [role="separator"], '
  + '[role="menuitem"]';

function scrollsSideways(element: Element): boolean {
  const overflow = getComputedStyle(element).overflowX;
  return (overflow === 'auto' || overflow === 'scroll') && element.scrollWidth > element.clientWidth;
}

/** True when an arrow key from `target` belongs to the target itself (a field,
 *  an ARIA widget, or a sideways scroller up to the dialog), so a stepper
 *  must not act on it (index Handoff 12, Review Focus 5). */
export function isStepKeyTarget(target: EventTarget | null): boolean {
  if (!(target instanceof Element)) return false;
  if (target.closest(OWNS_ARROWS)) return true;
  for (let node: Element | null = target; node && node.tagName !== 'DIALOG'; node = node.parentElement) {
    if (scrollsSideways(node)) return true;
  }
  return false;
}

const STEP_KEYS: Readonly<Record<string, 'prev' | 'next'>> = { ArrowLeft: 'prev', ArrowRight: 'next' };

/** A focused ‹ or › in `container` that just reached its end would drop focus
 *  to the body: hand it to the other step, else Close. Call after render. */
export function leaveDisabledStep(container: HTMLElement): void {
  const focused = document.activeElement;
  if (!focused?.matches('.stepper > .step:disabled') || !container.contains(focused)) return;
  container.querySelector<HTMLButtonElement>('.step:not(:disabled), .close')?.focus();
}

/**
 * A panel that slides in from the right — row detail that is too big to
 * expand inline, without navigating away from the list behind it.
 *
 * `<dialog>` again, for the same reasons as `ConfirmDialog`: the browser owns
 * the top layer, Escape, focus trapping and making the background inert.
 *
 * Its own close paths (the × button, Escape, a backdrop click) play an exit
 * first (spec v168 §3a): `requestClose()` sets `closing`, plays
 * `.sb-drawer-out` (a sinking sheet below 640px, styles/_motion.scss), and only
 * then closes the dialog, so the body stays mounted for the exit. Under Motion
 * Off or pending it closes at once, as before.
 * `[drawer-header]` content goes beside the heading (v179); everything else
 * goes to the body.
 * `stepper` adds ‹ › to the header and binds ←/→ (v254 §1.1); there is no
 * swipe-to-step (§1.4).
 */
/** How far (px) a phone sheet must be pulled down before letting go closes it. */
const SWIPE_CLOSE_PX = 80;

@Component({
  selector: 'sb-drawer',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [FocusTrap, Icon],
  template: `
    <!-- (cancel) is Escape: it is prevented and routed through requestClose()
         so the exit plays; the native close then fires (close) once. -->
    <dialog #dialog class="drawer elev-overlay" [class.sb-drawer-in]="!closing()"
            (close)="onClosed()" (cancel)="onCancel($event)" (click)="onDialogClick($event)"
            (keydown)="onKeydown($event)"
            (touchstart)="onTouchStart($event)" (touchmove)="onTouchMove($event)"
            (touchend)="onTouchEnd()" (touchcancel)="onTouchEnd()">
      <!-- Only present while open, so sbFocusTrap's constructor/ngOnDestroy
           pair runs on exactly open and close -- see focus-trap.ts. -->
      @if (open()) {
        <div sbFocusTrap class="drawer-content">
          <div class="grab" aria-hidden="true"><div class="drag-handle"></div></div>
          <header>
            <h2>{{ heading() }}</h2>
            <ng-content select="[drawer-header]" />
            @if (stepper(); as step) {
              <span class="stepper">
                <button type="button" class="step step-prev" aria-label="Previous" [disabled]="!step.hasPrev" (click)="prev.emit()"><sb-icon name="collapse" title="" /></button>
                <button type="button" class="step step-next" aria-label="Next" [disabled]="!step.hasNext" (click)="next.emit()"><sb-icon name="expand" title="" /></button>
              </span>
            }
            <button type="button" class="close" aria-label="Close" (click)="requestClose()"><sb-icon name="close" title="" /></button>
          </header>
          <div class="body"><ng-content /></div>
        </div>
      }
    </dialog>
  `,
  styleUrl: './layout.drawer.component.scss',
})
export class Drawer {
  readonly open = input(false);
  readonly heading = input('');
  readonly closed = output<void>();
  readonly stepper = input<DrawerStepper | null>(null);
  readonly prev = output<void>();
  readonly next = output<void>();

  protected readonly closing = signal(false);

  private readonly motion = inject(MotionService);
  private readonly viewport = inject(ViewportService);
  private readonly overlay = inject(OverlayStateService);
  private readonly dialog = viewChild.required<ElementRef<HTMLDialogElement>>('dialog');
  private cancelExit: () => void = () => undefined;
  /** A downward drag on the phone sheet: where the finger began and how far it has pulled. */
  private swipe: { y: number; dy: number } | null = null;

  constructor() {
    effect(() => {
      const element = this.dialog().nativeElement;
      if (this.open() && !element.open) {
        untracked(() => this.stopExit());
        element.showModal();
      } else if (!this.open() && element.open) element.close();
    });
    afterRenderEffect(() => {
      if (this.stepper()) untracked(() => leaveDisabledStep(this.dialog().nativeElement));
    });
    // A sheet destroyed mid-drag must not leave the toasts hidden for good.
    inject(DestroyRef).onDestroy(() => this.overlay.sheetDragging.set(false));
  }

  /** ←/→ step while focus is anywhere in the drawer, unless the key is the target's own. */
  protected onKeydown(event: KeyboardEvent): void {
    const step = this.stepper();
    const direction = STEP_KEYS[event.key];
    if (!step || !direction || this.closing()) return;
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (isStepKeyTarget(event.target)) return;
    if (direction === 'prev' ? !step.hasPrev : !step.hasNext) return;
    event.preventDefault();
    (direction === 'prev' ? this.prev : this.next).emit();
  }

  /** A click on the scrim lands on the dialog element itself; one inside the
   *  panel lands on a descendant. Checking the rect too keeps a click on the
   *  dialog's own (padding-free) surface from closing it. */
  protected onDialogClick(event: MouseEvent): void {
    const element = this.dialog().nativeElement;
    if (event.target !== element) return;
    const box = element.getBoundingClientRect();
    const inside = event.clientX >= box.left && event.clientX <= box.right
      && event.clientY >= box.top && event.clientY <= box.bottom;
    if (!inside) this.requestClose();
  }

  /** Phone sheet only: a drag down from the sheet's top, or from its body while
   *  that is scrolled to the top, pulls the sheet with the finger and closes it
   *  past SWIPE_CLOSE_PX. Reading a long body by scrolling never closes it. */
  protected onTouchStart(event: TouchEvent): void {
    this.swipe = null;
    if (!this.viewport.isPhone() || event.touches.length !== 1 || this.closing()) return;
    if (this.bodyScrolled(event.target)) return;
    this.swipe = { y: event.touches[0].clientY, dy: 0 };
  }

  protected onTouchMove(event: TouchEvent): void {
    if (!this.swipe) return;
    if (this.bodyScrolled(event.target)) {
      this.swipe = null;
      this.slide(0);
      this.overlay.sheetDragging.set(false);
      return;
    }
    this.swipe.dy = Math.max(0, event.touches[0].clientY - this.swipe.y);
    this.overlay.sheetDragging.set(this.swipe.dy > 0);
    // Own the gesture once the sheet is moving, so the page and body don't scroll or rubber-band under it.
    if (this.swipe.dy > 0 && event.cancelable) event.preventDefault();
    this.slide(this.swipe.dy);
  }

  protected onTouchEnd(): void {
    this.overlay.sheetDragging.set(false);
    const pulled = this.swipe?.dy ?? 0;
    this.swipe = null;
    if (pulled > SWIPE_CLOSE_PX) this.closeFrom(pulled);
    else this.slide(0);
  }

  /** The exit keyframes start from the pulled offset, so the sheet carries on
   *  down from where the finger let go instead of snapping back first. */
  private closeFrom(px: number): void {
    const style = this.dialog().nativeElement.style;
    style.setProperty('--sb-pull', `${px}px`);
    style.transition = 'none';
    style.transform = '';
    this.requestClose();
  }

  private bodyScrolled(target: EventTarget | null): boolean {
    const body = this.dialog().nativeElement.querySelector<HTMLElement>('.body');
    return body !== null && target instanceof Node && body.contains(target) && body.scrollTop > 0;
  }

  /** Follows the finger without a transition; releasing short of the threshold eases back. */
  private slide(px: number): void {
    const style = this.dialog().nativeElement.style;
    style.transition = px > 0 ? 'none' : 'transform var(--transition)';
    style.transform = px > 0 ? `translateY(${px}px)` : '';
  }

  /** The × button, Escape and the backdrop: one path, exit first. */
  protected requestClose(): void {
    const element = this.dialog().nativeElement;
    if (this.closing() || !element.open) return;
    this.closing.set(true);
    // Hints inside close now, not after the exit (v194 A1; hint.ts).
    element.dispatchEvent(new Event(DIALOG_CLOSING_EVENT));
    this.cancelExit = playExit(element, 'sb-drawer-out', this.motion.animate(), () => element.close());
  }

  protected onCancel(event: Event): void {
    event.preventDefault();
    this.requestClose();
  }

  /** The native close, whoever caused it: report it once. */
  protected onClosed(): void {
    this.stopExit();
    this.closed.emit();
  }

  private stopExit(): void {
    this.slide(0);
    this.cancelExit();
    this.cancelExit = () => undefined;
    this.closing.set(false);
  }
}
