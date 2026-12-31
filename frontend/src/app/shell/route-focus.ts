import { DOCUMENT } from '@angular/common';
import {
  EnvironmentProviders,
  Injector,
  afterNextRender,
  inject,
  makeEnvironmentProviders,
  provideEnvironmentInitializer,
} from '@angular/core';
import { NavigationEnd, Router } from '@angular/router';
import { distinctUntilChanged, filter, map } from 'rxjs';

import { BAR_HEADING_SELECTOR, focusHeading } from '../ui/focus-heading';
import { pathOf } from '../ui/popover-panel';

export { BAR_HEADING_SELECTOR } from '../ui/focus-heading';

/**
 * Move focus to the page's heading after a route change: the top bar's h1
 * (v277 §3.1), which names the new page.
 *
 * In an SPA nothing moves focus on navigation: it stays on the nav link that
 * was just activated, so a screen-reader user is told nothing about the page
 * that replaced the one they were on, and a keyboard user's next Tab
 * continues through the rail rather than into the content.
 *
 * The focus step (`tabindex="-1"`, not a tab stop) lives in `focusHeading`.
 */
export function focusWorkspaceHeading(doc: Document): void {
  focusHeading(doc.querySelector<HTMLElement>(BAR_HEADING_SELECTOR));
}

/**
 * Returns a callback that focuses the heading on every call but the first.
 *
 * The first navigation is the page opening, not a route change: the user did
 * not move anywhere, and focusing the heading then only paints a focus ring
 * around the page title on every visit.
 */
export function createHeadingFocuser(doc: Document): () => void {
  let opened = false;
  return () => {
    if (!opened) {
      opened = true;
      return;
    }
    focusWorkspaceHeading(doc);
  };
}

/**
 * Wires `focusWorkspaceHeading` to every route change after the first.
 *
 * A route change is a change of path (V277-53). A filter, tab or page written
 * to the ?query or #fragment keeps the user on the same page, so focus stays
 * on the control they are using.
 *
 * The heading does not exist yet at `NavigationEnd` itself -- the new
 * workspace has not rendered. `afterNextRender` waits for that render before
 * looking for it, one call at a time via an explicit `injector` since the
 * router event arrives outside any component's injection context.
 */
export function provideRouteFocus(): EnvironmentProviders {
  return makeEnvironmentProviders([
    provideEnvironmentInitializer(() => {
      const router = inject(Router);
      const doc = inject(DOCUMENT);
      const injector = inject(Injector);
      const focusAfterRender = createHeadingFocuser(doc);
      router.events
        .pipe(
          filter((event): event is NavigationEnd => event instanceof NavigationEnd),
          map((event) => pathOf(event.urlAfterRedirects)),
          distinctUntilChanged(),
        )
        .subscribe(() => {
          afterNextRender(focusAfterRender, { injector });
        });
    }),
  ]);
}
