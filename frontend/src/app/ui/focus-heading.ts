/** v277 §3.1: the page's one h1, in the top bar. Route focus and the as-of
 *  mark's Retry both land on it. Defined here because nothing in ui/
 *  imports from shell/; shell/route-focus.ts re-exports it. */
export const BAR_HEADING_SELECTOR = 'header.topbar h1';

/**
 * Move focus to a page heading as a programmatic target.
 *
 * `tabindex="-1"` makes the heading focusable programmatically WITHOUT
 * putting it in the tab order: a heading that became a tab stop would be a
 * new obstacle on every page. `preventScroll` keeps the page where the user
 * is. The as-of mark's Retry and route focus (v269) share this step.
 *
 * A missing heading is a no-op, so callers need not guard the lookup.
 */
export function focusHeading(heading: HTMLElement | null | undefined): void {
  if (!heading) return;
  heading.setAttribute('tabindex', '-1');
  heading.focus({ preventScroll: true });
}
