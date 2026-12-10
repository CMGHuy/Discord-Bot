import { computed, inject } from '@angular/core';
import {
  patchState,
  signalStore,
  withComputed,
  withMethods,
  withState,
} from '@ngrx/signals';

import { ApiClient } from '../api/api-client';
import { ApiError } from '../api/api-error';
import { Observable } from 'rxjs';
import { routeRequest } from '../routing/route-request';
import { ClearHistoryResult, MarketMeta, RowQuoteFields, TradeCollection, TradeQuery, TradeRow } from '../api/models';
import { LiveValuesStore } from './live-values.store';
import { PageSpec, SortSpec } from '../ui/data-table/data-table.types';

export const DEFAULT_PER_PAGE = 10;

interface TradesSlice {
  data: TradeCollection | null;
  query: TradeQuery;
  /** False until `setQuery` has been called at least once.
   *
   *  Guards the very first load: `onInit`'s effect below depends on `query`,
   *  and `query` starts at the placeholder default above (page 1, no
   *  status) before any consumer has had a chance to set its real one -- a
   *  required signal `input()` is never readable synchronously in a
   *  constructor (Angular sets it after construction), so a consumer that
   *  wants a specific query, like Dashboard's per-status `TradeGroup`, can
   *  only supply it from its OWN constructor `effect()`, which is created
   *  and therefore flushed AFTER this store's `onInit` effect -- injection
   *  runs before the injecting component's constructor body. Without this
   *  gate, that ordering fires one request for the untouched placeholder
   *  query before the real one, and whichever response lands last wins:
   *  three `TradeGroup`s racing their own unfiltered bursts is why the
   *  Dashboard could end up showing the same (unfiltered, CLOSED-included)
   *  trades in all three status panels. */
  queryReady: boolean;
  /** The query `data` answered. A refetch keeps the old rows on screen (a
   *  skeleton belongs on the first load only), so a consumer that switches to
   *  a different result set -- a lifecycle tab -- compares this to tell rows
   *  that belong to the new query from the previous one's. */
  dataQuery: TradeQuery | null;
  loading: boolean;
  error: string | null;

  /** Which bulk clear is in flight, so one button locks rather than both. */
  clearing: 'open' | 'history' | null;
  /** The outcome of the last bulk clear, held until the next one. These two
   *  commands delete paper-trade history with no undo and no backup, so
   *  "did it work, and how much went" must be answered on screen rather
   *  than inferred from the table redrawing. */
  clearResult: string | null;
  clearError: string | null;
  /** v189: the server's own words after a clear -- the plans a delete ended,
   *  or the reset's archive, throttle and kill-switch lines. Multi-line. */
  clearNotice: string | null;
  /** v189 A6: the reset was refused because the kill switch is tripped.
   *  Not an error: nothing failed, and the page offers a confirmed force. */
  clearRefusal: string | null;
}

/**
 * v201: the server's meta, with the live rows' say on freshness. `as_of` is
 * the oldest row price (the figure only as fresh as its stalest input) and
 * `refreshing` follows any row; `missing_count` stays the server's because
 * it includes FX misses the rows cannot show.
 */
export function liveMeta(meta: MarketMeta | null | undefined, rows: RowQuoteFields[]): MarketMeta | null {
  if (!meta) return null;
  const stamps = rows.map((r) => r.price_as_of).filter((s): s is string => !!s);
  const oldest = stamps.length ? stamps.reduce((a, b) => (Date.parse(b) < Date.parse(a) ? b : a)) : meta.as_of;
  return { ...meta, as_of: oldest, refreshing: meta.refreshing || rows.some((r) => r.price_refreshing === true) };
}

const LIVE_STATUSES = new Set(['PENDING', 'ACTIVE', 'PARTIAL']);

/** v201: the unique tickers of rows whose price still moves (Refresh asks for these). */
export function liveTickers(rows: readonly { ticker: string; status: string }[]): string[] {
  return [...new Set(rows.filter((r) => LIVE_STATUSES.has(r.status)).map((r) => r.ticker))];
}

/** Lay live quotes over the still-live rows only; closed rows come back as-is. */
export function patchLiveRows<T extends RowQuoteFields & { ticker: string; status: string }>(
  live: Pick<LiveValuesStore, 'patchRows'>, rows: T[],
): T[] {
  const patched = live.patchRows(rows.filter((r) => LIVE_STATUSES.has(r.status)), (r) => r.ticker);
  let next = 0;
  return rows.map((r) => (LIVE_STATUSES.has(r.status) ? patched[next++] : r));
}

const plural = (n: number, word: string): string => `${n} ${word}${n === 1 ? '' : 's'}`;

function resetResult(body: ClearHistoryResult): string {
  return `Cleared ${plural(body.removed, 'closed trade')} and ${plural(body.removed_plans, 'finished plan')}. `
    + `Archived as ${body.archive}.`;
}

/** 409 kill_switch_tripped is a refusal, not a failure; archive_failed says
 *  why nothing was deleted; anything else reads as today. */
function historyFailure(error: ApiError): Partial<TradesSlice> {
  if (error.code === 'kill_switch_tripped') return { clearRefusal: error.message };
  if (error.code === 'archive_failed') {
    return { clearError: `Nothing was cleared: the archive could not be written (${error.message}).` };
  }
  return { clearError: `Nothing was cleared — ${error.message}` };
}

/** The API spells a sort `field` or `-field`. The table speaks `SortSpec`.
 *  Translating in the store is what lets the table stay ignorant of the wire
 *  format — and lets the wire format change without touching the table. */
export function toSortParam(sort: SortSpec | null): string | undefined {
  if (!sort) return undefined;
  return sort.direction === 'desc' ? `-${sort.key}` : sort.key;
}

export function fromSortParam(param: string | null | undefined): SortSpec | null {
  if (!param) return null;
  return param.startsWith('-')
    ? { key: param.slice(1), direction: 'desc' }
    : { key: param, direction: 'asc' };
}

/**
 * The Trades list — `GET /api/v1/trades`, driven entirely by its query.
 *
 * Follows `DashboardStore`'s shape (one server response in, everything else
 * derived) with one addition: it holds the **query** as well, and the query is
 * a projection of the URL rather than a fourth copy of the truth. The
 * workspace reads the route's query parameters, hands them here, and every
 * control navigates instead of mutating — so a filtered, sorted, paged view
 * survives a reload and can be pasted to someone else, which spec v13
 * Decision 5 requires and a store-only filter silently cannot do.
 *
 * That is also why there is no `setFilter`/`setSort`/`setPage` trio. A single
 * `setQuery` means there is exactly one way state arrives, and it comes from
 * the URL.
 *
 * The refetch on a `trades` event **reissues the current query** rather than
 * reconciling individual rows. Events are thin — they say "trades changed",
 * not what changed — and a store that tried to patch a row would be inventing
 * a second, drifting copy of the server's data.
 */
export const TradesStore = signalStore(
  withState<TradesSlice>({
    data: null,
    query: { page: 1, per_page: DEFAULT_PER_PAGE },
    queryReady: false,
    dataQuery: null,
    loading: false,
    error: null,
    clearing: null,
    clearResult: null,
    clearError: null,
    clearNotice: null,
    clearRefusal: null,
  }),
  withComputed(({ data, query }, live = inject(LiveValuesStore)) => {
    // v201: live prices patch the rows in place, for every consumer. A closed
    // row's P&L is final: it never takes a quote's age or refresh mark.
    const rows = computed(() => patchLiveRows(live, data()?.items ?? []));
    return {
    rows,
    meta: computed(() => liveMeta(data()?.market_meta, rows())),
    pricesAsOf: computed(() => data()?.prices_as_of ?? null),

    /** True until the first response and never again: a skeleton belongs on
     *  the first load and nothing at all on a refetch. */
    empty: computed(() => data() === null),

    /** Null while nothing has loaded, so the table shows no pager rather than
     *  a pager claiming one page of nothing. */
    pagination: computed<PageSpec | null>(() => {
      const collection = data();
      if (!collection) return null;
      return {
        total: collection.total,
        page: collection.page,
        perPage: collection.per_page,
      };
    }),

    sort: computed(() => fromSortParam(query().sort)),

    /** How many filters are on, for the filter bar's count. Paging and
     *  sorting are not filters — they do not hide anything, so counting them
     *  would report a filtered list that is not filtered.
     *
     *  `openedFrom`/`openedTo` and `closedFrom`/`closedTo` are pulled out and each pair counted as at most ONE
     *  filter, not up to two: they are one control on screen (a single
     *  date-range picker, v85 D32), and reporting "2" for it would make
     *  Clear's count disagree with what is actually on screen. */
    activeFilterCount: computed(() => {
      const { page, per_page, sort, openedFrom, openedTo, closedFrom, closedTo, ...filters } = query();
      const ranges = [[openedFrom, openedTo], [closedFrom, closedTo]]
        .filter((bounds) => bounds.some((bound) => bound != null)).length;
      return (
        Object.values(filters).filter(
          (value) => value !== undefined && value !== null && value !== '',
        ).length + ranges
      );
    }),
    };
  }),
  withMethods((store, api = inject(ApiClient)) => {
    let latestRequest = 0;
    return {
    setQuery(query: TradeQuery, loadNow = true): void {
      patchState(store, { query, queryReady: true });
      if (loadNow) this.load();
    },

    resolve(): Observable<void> {
      return routeRequest(api.trades(store.query()), {
        start: () => patchState(store, { loading: true }),
        next: (data) => patchState(store, { data, dataQuery: store.query(), loading: false, error: null }),
        error: (error) => patchState(store, { loading: false, error: error.code === 'unavailable' ? 'The admin is not responding.' : error.message }),
      });
    },
    load(): void {
      const request = ++latestRequest;
      const query = store.query();
      patchState(store, { loading: true });
      api.trades(query).subscribe({
        next: (data) => {
          if (request !== latestRequest) return;
          patchState(store, { data, dataQuery: query, loading: false, error: null });
        },
        error: (error: ApiError) => {
          if (request !== latestRequest) return;
          patchState(store, {
            loading: false,
            // `data` is deliberately untouched: a list that vanishes because
            // one poll failed is worse than a slightly stale one beside a
            // warning, especially when the stream reconnects seconds later.
            error:
              error.code === 'unavailable'
                ? 'The admin is not responding.'
                : error.message,
          });
        },
      });
    },

    /**
     * The two bulk clears the Jinja dashboard has — NG52's A2 gap.
     *
     * No refetch on success: both change trades, the server emits `trades`,
     * and the effect below reissues the current query. What is kept is the
     * COUNT, because these delete paper-trade history with no undo and no
     * backup: "cleared" without a number cannot be told from "there was
     * nothing to clear", and those two need different reactions.
     *
     * A failure is kept too, and not swallowed the way a row action's is.
     * Believing history is gone when it is not is recoverable; believing it
     * survived when it did not is not the error, but believing the command
     * ran when it was refused sends someone looking for data that is still
     * there.
     */
    clearOpen(): void {
      patchState(store, { clearing: 'open', clearResult: null, clearError: null, clearNotice: null, clearRefusal: null });
      api.clearOpenTrades().subscribe({
        next: ({ removed, notice }) =>
          patchState(store, {
            clearing: null,
            clearResult: `Cleared ${removed} open position${removed === 1 ? '' : 's'}.`,
            clearNotice: notice || null,
          }),
        error: (error: ApiError) =>
          patchState(store, {
            clearing: null,
            clearError: `Nothing was cleared — ${error.message}`,
          }),
      });
    },

    /** An archived reset since v189 A6. A kill-switch refusal is held in
     *  `clearRefusal` and never retried here, only by the caller passing
     *  `force`. */
    clearHistory(force = false): void {
      patchState(store, { clearing: 'history', clearResult: null, clearError: null, clearNotice: null, clearRefusal: null });
      api.clearTradeHistory(force).subscribe({
        next: (body) =>
          patchState(store, {
            clearing: null,
            clearResult: resetResult(body),
            clearNotice: body.notice || null,
          }),
        error: (error: ApiError) => patchState(store, { clearing: null, ...historyFailure(error) }),
      });
    },

    /** The CSV export URL. A URL rather than a request: the browser
     *  downloading it through a normal navigation is what produces a Save
     *  dialog and the server's filename.
     *
     *  Not query-dependent — see `tradesExportUrl`. The export is the whole
     *  trade log, and the button says so. */
    exportUrl: (): string => api.tradesExportUrl(),
    };
  }),
);
