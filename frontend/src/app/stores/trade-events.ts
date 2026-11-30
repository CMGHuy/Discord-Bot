import { effect, inject, untracked } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Subject, debounceTime } from 'rxjs';

import { EventStream } from '../api/event-stream';

/** Same settle window as DashboardStore: one scan tick can raise several
 *  `trades` events, and one reload covers them all. */
export const TRADE_EVENT_DEBOUNCE_MS = 300;

/**
 * Reissue a component-provided `TradesStore`'s current query on every
 * `trades` event.
 *
 * Route-provided stores refresh through `onEvents('trades')` on their route,
 * but a store a COMPONENT provides (the Dashboard's positions table, its
 * activity feed, the exposure donut) is out of that refresh's reach. Without
 * this, the Dashboard's tab counts (DashboardStore, event-driven) moved while
 * the table under them kept the rows from page load, so a trade that went
 * ACTIVE -> PARTIAL stayed under Open until a reload.
 *
 * Call in an injection context (a constructor). The first effect run is the
 * subscription, not an event, so it does not reload: the component's own
 * `setQuery` is the initial load.
 */
export function reloadOnTradeEvents(store: { load(): void }): void {
  const trades = inject(EventStream).changes('trades');
  const refresh = new Subject<void>();
  refresh.pipe(debounceTime(TRADE_EVENT_DEBOUNCE_MS), takeUntilDestroyed()).subscribe(() => store.load());
  let first = true;
  effect(() => {
    trades();
    if (first) {
      first = false;
      return;
    }
    untracked(() => refresh.next());
  });
}
