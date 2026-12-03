import { inject } from '@angular/core';
import { Router, type ActivatedRouteSnapshot, type ViewTransitionInfo } from '@angular/router';

import { isBackgroundRefresh } from './route-loading.service';

/** The path a root snapshot renders along its primary chain, without query or fragment. */
export function routePath(root: ActivatedRouteSnapshot | null): string {
  const parts: string[] = [];
  for (let snap = root; snap; snap = snap.firstChild) parts.push(...snap.url.map((segment) => segment.path));
  return `/${parts.join('/')}`;
}

/** Spec v253 §4, D5: no cross-fade for a background refresh, nor when the path
 *  stays (a same-URL reload, a filter or pager that only rewrites the query). */
export function skipsTransition(fromPath: string, toPath: string, info: unknown): boolean {
  return isBackgroundRefresh(info) || fromPath === toPath;
}

/** withViewTransitions' hook; Angular runs it in an injection context. */
export function onViewTransitionCreated(info: ViewTransitionInfo): void {
  const extras = inject(Router).currentNavigation?.()?.extras.info;
  if (skipsTransition(routePath(info.from), routePath(info.to), extras)) info.transition.skipTransition();
}
