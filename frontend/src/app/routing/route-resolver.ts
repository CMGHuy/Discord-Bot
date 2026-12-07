import { DestroyRef, EnvironmentInjector, inject, runInInjectionContext } from '@angular/core';
import { ActivatedRouteSnapshot, ResolveFn, Route, Router } from '@angular/router';
import { Observable, Subscription, of, switchMap } from 'rxjs';

import { ApiError } from '../api/api-error';
import { PreferencesStore } from '../stores/preferences.store';
import { SessionStore } from '../stores/session.store';
import { PageLoader, PageOpen, staleOnRoute } from './page-loader.service';
import { isBackgroundRefresh } from './route-loading.service';

/** The load each route definition has in flight (v201): a re-run of the same
 *  route unsubscribes the previous one so only the newest can land. */
const inFlight = new WeakMap<Route, Subscription>();

/**
 * v201: START the route's data load and resolve at once. The page renders
 * immediately and each store shows its own skeleton while its request runs,
 * so no navigation waits on the network. Errors in the background load:
 * an auth failure expires the session; anything else is dropped because the
 * stores already own their error state through `routeRequest`.
 * v249: the load runs through PageLoader under the router URL, so a revisit
 * inside 60 s replays its remembered bodies first; an event refresh
 * (BACKGROUND_REFRESH_INFO) never replays.
 */
export function startRoute(
  load: (route: ActivatedRouteSnapshot) => Observable<void>,
): ResolveFn<boolean> {
  return (route, state) => {
    const preferences = inject(PreferencesStore);
    const session = inject(SessionStore);
    // Captured here, synchronously, while the router still guarantees an
    // injection context. `preferences.resolve()` is a real HTTP round trip on
    // the true first navigation, so switchMap's callback then runs OUTSIDE
    // that context, and every `load` in every *.routes.ts file calls
    // `inject(...)` itself. Without this that inject() throws NG0203 and the
    // workspace silently shows nothing on a cold start or hard refresh.
    const injector = inject(EnvironmentInjector);
    const pages = inject(PageLoader);
    const background = isBackgroundRefresh(inject(Router).currentNavigation?.()?.extras.info);
    const page: PageOpen = { key: state.url, staleOn: staleOnRoute(route) };
    const run = (): Observable<void> => runInInjectionContext(injector, () => load(route));
    const key = route.routeConfig;
    if (key) inFlight.get(key)?.unsubscribe();
    const subscription = preferences.resolve()
      .pipe(switchMap(() => pages.open(page, run, { background })))
      .subscribe({
        error: (error: unknown) => {
          if (error instanceof ApiError && error.isAuth) session.expire(state.url);
        },
      });
    if (key) inFlight.set(key, subscription);
    injector.get(DestroyRef).onDestroy(() => subscription.unsubscribe());
    return of(true);
  };
}
