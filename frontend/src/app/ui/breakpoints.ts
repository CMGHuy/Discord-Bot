import { Injectable, computed, signal } from '@angular/core';

/**
 * The four breakpoints — spec v18 Decision 9.
 *
 * Each value is a FLOOR: 1024 is the first width that is `md`. That is
 * `min-width` semantics, and reading them as ceilings instead shifts every
 * range by one pixel — a defect nobody sees until they resize to exactly a
 * boundary and a layout picks the wrong branch.
 *
 * Not CSS custom properties, for the reason SR2 records: `@media` cannot
 * evaluate `var()`, so a token would have to be duplicated as a literal in
 * every query and the two would drift. The literals live here and in the
 * stylesheet, and the test below is what keeps them honest.
 */
export const BREAKPOINTS = { sm: 640, md: 1024, lg: 1440, xl: 1920 } as const;

export type Viewport = 'xs' | keyof typeof BREAKPOINTS;

/** The primary pointer is a mouse or trackpad (spec v254 §1.2, §3). */
export const FINE_POINTER_QUERY = '(pointer: fine)';

/**
 * sb-select's mode (spec v277 §2.2, correction 3): the custom listbox on a
 * fine pointer at the md floor and wider, the native `<select>` everywhere
 * else -- touch, and any window narrower than 1024px. Built from the two
 * constants above so neither literal can drift.
 */
export const LISTBOX_SELECT_QUERY = `${FINE_POINTER_QUERY} and (min-width: ${BREAKPOINTS.md}px)`;

/** Pure, so the boundary arithmetic can be tested without a browser. */
export function viewportFor(width: number): Viewport {
  if (width >= BREAKPOINTS.xl) return 'xl';
  if (width >= BREAKPOINTS.lg) return 'lg';
  if (width >= BREAKPOINTS.md) return 'md';
  if (width >= BREAKPOINTS.sm) return 'sm';
  return 'xs';
}

/**
 * The current viewport, as a signal.
 *
 * Driven by one `matchMedia` listener per breakpoint rather than a `resize`
 * handler. A resize handler fires continuously through a drag — dozens of
 * times a second, each one a change-detection pass — where these fire once,
 * when a boundary is actually crossed, which is the only moment anything
 * downstream cares about.
 */
@Injectable({ providedIn: 'root' })
export class ViewportService {
  private readonly width = signal(
    typeof window === 'undefined' ? BREAKPOINTS.lg : window.innerWidth,
  );

  private readonly fine = signal(false);

  /** True on a fine primary pointer; false where `matchMedia` is missing (jsdom, SSR). */
  readonly finePointer = this.fine.asReadonly();

  private readonly listbox = signal(false);

  /** True where sb-select draws its listbox (`LISTBOX_SELECT_QUERY`); false where `matchMedia` is missing. */
  readonly listboxSelect = this.listbox.asReadonly();

  readonly viewport = computed<Viewport>(() => viewportFor(this.width()));

  /** True below `sm` — where the sidebar becomes an overlay. */
  readonly isPhone = computed(() => this.viewport() === 'xs');
  /** True below `md` — where the sidebar is forced to its rail. */
  readonly isNarrow = computed(() => ['xs', 'sm'].includes(this.viewport()));

  constructor() {
    if (typeof window === 'undefined' || !window.matchMedia) return;
    for (const value of Object.values(BREAKPOINTS)) {
      const query = window.matchMedia(`(min-width: ${value}px)`);
      // `change` only — reading innerWidth at the moment of the crossing is
      // what keeps this a single source of truth rather than two.
      query.addEventListener('change', () => this.width.set(window.innerWidth));
    }
    const pointer = window.matchMedia(FINE_POINTER_QUERY);
    this.fine.set(pointer.matches);
    pointer.addEventListener('change', (event) => this.fine.set(event.matches));
    const select = window.matchMedia(LISTBOX_SELECT_QUERY);
    this.listbox.set(select.matches);
    select.addEventListener('change', (event) => this.listbox.set(event.matches));
  }
}
