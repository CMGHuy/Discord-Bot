import { Directive, ElementRef, effect, inject, input, output, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NavigationStart, Router } from '@angular/router';
import { filter } from 'rxjs';

import { isBackgroundRefresh } from '../routing/route-loading.service';
import { supportsPopover } from './hint';

/** Why an open panel asks to close (spec v277 §2.2). The owner closes it. */
export type PopoverDismiss = 'route' | 'outside' | 'escape';

/** Space kept between a panel and every viewport edge. */
const MARGIN = 8;

const clamp = (value: number, min: number, max: number): number => Math.max(min, Math.min(value, max));

const CLOSE_POPOVERS_EVENT = 'sb:close-popovers';

/** Ask every open panel to close: an overlay (the command palette) is about to open over them. */
export function closePopovers(): void {
  document.dispatchEvent(new Event(CLOSE_POPOVERS_EVENT));
}

/** A URL without its ?query and #fragment. */
export const pathOf = (url: string): string => url.split(/[?#]/, 1)[0];

/**
 * Where an open panel goes (spec v277 §2.2, "popovers stay inside the
 * viewport"): `gap` px under its anchor with the left edges aligned, flipped
 * above when it would cross the bottom margin and it fits above (or there is
 * more room above than below), and clamped MARGIN px inside every edge -- the
 * top and left margins winning for a panel larger than the viewport. Pure:
 * jsdom has no layout, so this is the geometry a unit test can prove.
 */
export function placeBelow(
  anchor: { left: number; top: number; bottom: number; width: number },
  panel: { width: number; height: number },
  viewport: { width: number; height: number },
  gap = 4,
): { top: number; left: number } {
  const below = anchor.bottom + gap;
  const above = anchor.top - gap - panel.height;
  const fitsBelow = below + panel.height <= viewport.height - MARGIN;
  const fitsAbove = above >= MARGIN;
  const flip = !fitsBelow && (fitsAbove || anchor.top > viewport.height - anchor.bottom);
  return {
    top: clamp(flip ? above : below, MARGIN, viewport.height - MARGIN - panel.height),
    left: clamp(anchor.left, MARGIN, viewport.width - MARGIN - panel.width),
  };
}

/**
 * One popover for the listbox, the date panel and More filters (spec v277
 * §2.2, §2.3). The host element becomes a `popover="manual"` box in the top
 * layer -- above drawers and split views, outside every ancestor's clip --
 * on the overlay surface (`.elev-overlay`, which also gives danger-quiet its
 * overlay rule, release-2 part 1). Without the Popover API it is a
 * `position: fixed` box hidden while closed, as sb-hint's fallback is.
 * It opens like the dialog (`sb-pop-in`, v277 §2.6): each show leaves `display: none`, which restarts the
 * animation; under OS reduced motion _motion.scss turns it into a plain fade.
 *
 * It only places and reports: `dismissed` says why it should close (route
 * change, a pointer-down outside it and its anchor, Escape inside it) and
 * the owner sets `open` false, returning focus to its trigger on 'escape'.
 * A route change means another path: a background reload and a query or
 * fragment write (every Trades filter) leave the panel open.
 */
@Directive({
  selector: '[sbPopoverPanel]',
  host: {
    class: 'elev-overlay sb-pop-in',
    '[style.position]': '"fixed"',
    '[style.inset]': '"auto"',
    '[style.margin]': '"0"',
    '[style.z-index]': '20',
    '[style.top.px]': 'top()',
    '[style.left.px]': 'left()',
    '[style.min-width.px]': 'minWidth()',
    '[style.display]': 'native || open() ? null : "none"',
    '(keydown)': 'onKeydown($event)',
  },
})
export class PopoverPanel {
  readonly anchor = input.required<HTMLElement>({ alias: 'sbPopoverPanel' });
  readonly open = input(false);
  /** Cap the panel to the viewport and scroll it. Off by default: a panel with its own
   *  max-height (the listbox) keeps it. */
  readonly fit = input(false);
  readonly dismissed = output<PopoverDismiss>();

  /** Read once: an engine does not gain or lose the Popover API mid-session. */
  protected readonly native = supportsPopover();
  protected readonly top = signal(0);
  protected readonly left = signal(0);
  protected readonly minWidth = signal<number | null>(null);

  private readonly host = inject(ElementRef<HTMLElement>).nativeElement as HTMLElement;
  /** Shown by this instance and not hidden yet (the polyfill cannot match :popover-open). */
  private shown = false;

  private readonly reposition = (): void => {
    const rect = this.anchor().getBoundingClientRect();
    const root = document.documentElement;
    // Written before measuring, so the panel is placed at the height it will have.
    if (this.fit()) {
      const maxHeight = `${Math.max(0, root.clientHeight - 2 * MARGIN)}px`;
      Object.assign(this.host.style, { maxHeight, overflowY: 'auto' });
    }
    const place = placeBelow(
      rect,
      { width: this.host.offsetWidth, height: this.host.offsetHeight },
      { width: root.clientWidth, height: root.clientHeight },
    );
    this.top.set(place.top);
    this.left.set(place.left);
    this.minWidth.set(rect.width || null);
  };

  private readonly onPointerDown = (event: Event): void => {
    const target = event.target as Node | null;
    if (target && (this.host.contains(target) || this.anchor().contains(target))) return;
    this.dismissed.emit('outside');
  };

  /** Focus inside the panel moves to the anchor first, so it is not destroyed with the panel. */
  private readonly onCloseRequest = (): void => {
    if (this.host.contains(document.activeElement)) this.anchor().focus();
    this.dismissed.emit('outside');
  };

  constructor() {
    // Set before the first show: the attribute must exist when showPopover() runs.
    if (this.native) this.host.setAttribute('popover', 'manual');

    const router = inject(Router, { optional: true });
    router?.events
      .pipe(filter((event) => event instanceof NavigationStart), takeUntilDestroyed())
      .subscribe((event) => {
        if (this.open() && this.changesRoute(router, event)) this.dismissed.emit('route');
      });

    /** Open -> show, place, follow resize and every scroll (a panel body
     *  scrolls without moving the window), listen for outside presses.
     *  Closed or destroyed -> the cleanup undoes all of it. */
    effect((onCleanup) => {
      if (!this.open()) return;
      this.show();
      this.reposition();
      const frame = requestAnimationFrame(this.reposition);
      document.addEventListener('pointerdown', this.onPointerDown, true);
      document.addEventListener(CLOSE_POPOVERS_EVENT, this.onCloseRequest);
      window.addEventListener('scroll', this.reposition, { capture: true, passive: true });
      window.addEventListener('resize', this.reposition, { passive: true });
      onCleanup(() => {
        cancelAnimationFrame(frame);
        document.removeEventListener('pointerdown', this.onPointerDown, true);
        document.removeEventListener(CLOSE_POPOVERS_EVENT, this.onCloseRequest);
        window.removeEventListener('scroll', this.reposition, true);
        window.removeEventListener('resize', this.reposition);
        this.hide();
      });
    });
  }

  protected onKeydown(event: KeyboardEvent): void {
    if (event.key !== 'Escape' || !this.open()) return;
    // A drawer around the owner must not close on the same key.
    event.preventDefault();
    event.stopPropagation();
    this.dismissed.emit('escape');
  }

  /** `router.url` is still the page being left when NavigationStart fires. */
  private changesRoute(router: Router, event: NavigationStart): boolean {
    if (isBackgroundRefresh(router.currentNavigation?.()?.extras.info)) return false;
    return pathOf(event.url) !== pathOf(router.url);
  }

  /** Guarded as sb-hint's are: showPopover() throws on a disconnected or already-open popover. */
  private show(): void {
    if (!this.native || this.shown || !this.host.isConnected) return;
    this.host.showPopover();
    this.shown = true;
  }

  private hide(): void {
    if (!this.shown) return;
    this.shown = false;
    if (this.host.isConnected) this.host.hidePopover();
  }
}
