import { inject } from '@angular/core';
import { ActivatedRouteSnapshot, Router, Routes } from '@angular/router';
import { map, of } from 'rxjs';

import { onEvents, routeData } from '../../routing/route-metadata';
import { startRoute } from '../../routing/route-resolver';
import { CalendarDayStore } from '../../stores/calendar-day.store';
import { CALENDAR_URL_WRITE_INFO, CalendarStore, CalendarUrlParams } from '../../stores/calendar.store';

const listParams = (route: ActivatedRouteSnapshot): CalendarUrlParams => ({
  month: route.queryParamMap.get('month'),
  strategy: route.queryParamMap.get('strategy'),
  horizon: route.queryParamMap.get('horizon'),
});

/** True during the navigation CalendarStore makes to write its state to the
 *  URL: it has already requested that state. Every other arrival loads, a
 *  return to a month the surviving store still holds included, and so does
 *  v249's Retry, which runs outside any navigation. */
const isOwnUrlWrite = (): boolean =>
  inject(Router).currentNavigation()?.extras.info === CALENDAR_URL_WRITE_INFO;

export const calendarRoutes: Routes = [
  {
    path: '',
    pathMatch: 'full',
    providers: [CalendarStore],
    runGuardsAndResolvers: 'always',
    data: routeData('Calendar', onEvents('trades')),
    // v165 D6, store-driven: the store reads the URL once here and writes
    // every change back itself (replaceUrl) after making the one request for
    // it. That write is a navigation and this route runs its resolver
    // 'always', so the tagged write with URL == state and data loaded is a
    // no-op -- one request per filter change. Every other navigation loads.
    resolve: {
      ready: startRoute((route) => {
        const store = inject(CalendarStore);
        const params = listParams(route);
        if (isOwnUrlWrite() && store.data() !== null && store.matchesUrl(params)) return of(undefined);
        store.applyUrl(params);
        return store.resolve();
      }),
    },
    loadComponent: () => import('./calendar').then((m) => m.Calendar),
  },
  {
    // v165 D5: one day as a page. `:date` and the strategy/horizon query
    // params are the whole state; a malformed date resolves to the empty
    // state without a request (CalendarDayStore.setRoute).
    path: ':date',
    providers: [CalendarDayStore],
    runGuardsAndResolvers: 'always',
    data: routeData('Calendar day', onEvents('trades')),
    resolve: {
      ready: startRoute((route) => {
        const store = inject(CalendarDayStore);
        store.setRoute(
          route.paramMap.get('date'),
          route.queryParamMap.get('strategy'),
          route.queryParamMap.get('horizon'),
        );
        return store.resolve().pipe(map(() => undefined));
      }),
    },
    loadComponent: () => import('./day/calendar-day').then((m) => m.CalendarDayPage),
  },
];
