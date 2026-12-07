import { computed, effect, inject } from '@angular/core';
import {
  patchState,
  signalStore,
  withComputed,
  withHooks,
  withMethods,
  withState,
} from '@ngrx/signals';
import { Router } from '@angular/router';

import { ApiClient } from '../api/api-client';
import { ApiError } from '../api/api-error';
import { Observable } from 'rxjs';
import { routeRequest } from '../routing/route-request';
import {
  CalendarDay,
  CalendarDayTrades,
  CalendarTrade,
  CalendarTotals,
  PnlCalendar,
} from '../api/models';
import { SelectOption } from '../ui/form-controls';
import { CalendarCellMetric, cellValue } from '../workspaces/calendar/calendar.helpers';
import { LiveValuesStore } from './live-values.store';
import { PreferencesStore } from './preferences.store';
import { followSnapshot, snapshotMeta } from './snapshot-follow';

/** Which figure the grid shows and colours by. Money is the default: the
 *  dollar swing is what the page is for, and R lives one toggle away for
 *  when position size should be factored out. */
export type CalendarMetric = CalendarCellMetric;

function preferenceMetric(value: unknown): CalendarMetric {
  return value === 'r' || value === 'currency' || value === 'trades' || value === 'win_rate'
    ? value
    : 'currency';
}

/** `YYYY-MM` for today, in the browser's own calendar. The server defaults
 *  to its month when `?month=` is absent, but sending it explicitly keeps
 *  the store's `month` signal and the response in agreement from the first
 *  request rather than after it. */
function currentMonth(now = new Date()): string {
  const month = `${now.getMonth() + 1}`.padStart(2, '0');
  return `${now.getFullYear()}-${month}`;
}

/** Shift a `YYYY-MM` by whole months, carrying the year. Built on Date's
 *  own month arithmetic (which normalises month 12 and -1 for us) rather
 *  than hand-rolled modulo, where the December/January edge is the bug. */
export function shiftMonth(month: string, delta: number): string {
  const [year, index] = month.split('-').map(Number);
  return currentMonth(new Date(year, index - 1 + delta, 1));
}

/** The calendar's URL state (v165 D6). `null` = absent from the query string. */
export interface CalendarUrlParams {
  month: string | null;
  strategy: string | null;
  horizon: string | null;
}

/** Navigation `info` of the store writing its own state back to the URL: the
 *  one navigation whose load the list route skips (calendar.routes.ts). */
export const CALENDAR_URL_WRITE_INFO = { calendarUrlWrite: true } as const;

const MONTH_PARAM = /^\d{4}-(0[1-9]|1[0-2])$/;

/** The store state a URL stands for: an absent or malformed month is the
 *  current month (what a bare `/calendar` has always shown), absent filters
 *  are "any". */
function urlState(params: CalendarUrlParams): { month: string; strategy: string; horizon: string } {
  return {
    month: params.month !== null && MONTH_PARAM.test(params.month) ? params.month : currentMonth(),
    strategy: params.strategy ?? '',
    horizon: params.horizon ?? '',
  };
}

interface CalendarSlice {
  data: PnlCalendar | null;
  loading: boolean;
  error: string | null;
  month: string;
  metric: CalendarMetric;
  strategy: string;
  horizon: string;
  selectedDay: string | null;
  dayDetail: CalendarDayTrades | null;
  /** Kept as the narrow compatibility view for existing consumers. */
  dayTrades: CalendarTrade[] | null;
  dayLoading: boolean;
}

export const CalendarStore = signalStore(
  withState<CalendarSlice>({
    data: null,
    loading: false,
    error: null,
    month: currentMonth(),
    metric: 'currency',
    strategy: '',
    horizon: '',
    selectedDay: null,
    dayDetail: null,
    dayTrades: null,
    dayLoading: false,
  }),
  withComputed(({ data, metric }) => ({
    /** True until the first response and never again -- a skeleton once. */
    empty: computed(() => data() === null),

    days: computed<CalendarDay[]>(() => data()?.days ?? []),
    totals: computed<CalendarTotals | null>(() => data()?.totals ?? null),
    weekdays: computed(() => data()?.day_of_week ?? []),
    monthWeekdays: computed(() => data()?.month_day_of_week ?? []),
    bestDay: computed(() => data()?.best_day ?? null),
    worstDay: computed(() => data()?.worst_day ?? null),
    streak: computed(() => data()?.streak ?? null),
    longestHold: computed(() => data()?.longest_hold ?? null),

    /** `date -> day`, so the grid does not linear-scan per cell. */
    dayIndex: computed(() => {
      const index = new Map<string, CalendarDay>();
      for (const day of data()?.days ?? []) index.set(day.date, day);
      return index;
    }),

    /** The largest absolute value in the visible month, under the CURRENT
     *  metric -- the denominator that makes the colour ramp relative to the
     *  month you are looking at rather than to some global constant. 0 when
     *  nothing is computable, and callers must guard against dividing by it. */
    scale: computed(() => {
      const magnitudes = (data()?.days ?? [])
        .map((day) => cellValue(day, metric()).value)
        .filter((value): value is number => value !== null)
        .map(Math.abs);
      return magnitudes.length ? Math.max(...magnitudes) : 0;
    }),

    strategyOptions: computed<SelectOption[]>(() =>
      (data()?.filters.strategies ?? []).map((value) => ({ value, label: value })),
    ),
    horizonOptions: computed<SelectOption[]>(() =>
      (data()?.filters.horizons ?? []).map((value) => ({ value, label: value })),
    ),
  })),
  withComputed((_store, preferences = inject(PreferencesStore)) => ({
    /** This selector is account state, not a browser-local display whim. */
    preferredMetric: computed(() => preferenceMetric(preferences.values()['calendarMetric'])),
  })),
  withComputed((store, live = inject(LiveValuesStore)) => {
    // Local const: computeds in one object cannot read each other through
    // `store`. Only an unfiltered month is served from a snapshot row, and
    // the server keeps rows for the current and previous month alone, so a
    // key for an older month simply never gets one.
    const snapshotKey = computed(() =>
      !store.strategy() && !store.horizon() ? `calendar.pnl:${store.month()}` : null);
    return {
      snapshotKey,
      meta: computed(() => {
        const k = snapshotKey();
        return snapshotMeta(store.data()?.market_meta, k ? live.snapshot(k)() : null);
      }),
    };
  }),
  withMethods((store, api = inject(ApiClient), preferences = inject(PreferencesStore), router = inject(Router)) => {
    let dayIssued = 0;
    const fetchDay = (date: string): void => {
      // ‹ › can leave a day before it answers: only the newest request, for
      // the day still open, may write.
      const stamp = ++dayIssued;
      const current = (): boolean => stamp === dayIssued && store.selectedDay() === date;
      patchState(store, { dayLoading: true });
      api
        .calendarPnlDay({
          date,
          strategy: store.strategy() || undefined,
          horizon: store.horizon() || undefined,
        })
        .subscribe({
          next: (body) => {
            if (current()) patchState(store, { dayDetail: body, dayTrades: body.trades, dayLoading: false });
          },
          // A 404 means the day holds nothing under this filter. That is an
          // empty drawer, not an error banner over the whole workspace.
          error: () => {
            if (current()) patchState(store, { dayDetail: null, dayTrades: [], dayLoading: false });
          },
        });
    };

    const resolve = (): Observable<void> => routeRequest(api.calendarPnl({
      month: store.month(),
      strategy: store.strategy() || undefined,
      horizon: store.horizon() || undefined,
    }), {
      start: () => patchState(store, { loading: true }),
      next: (data) => patchState(store, { data, loading: false, error: null }),
      error: (error) => patchState(store, { loading: false, error: error.code === 'unavailable' ? 'The admin is not responding -- these figures may be stale.' : error.message }),
    });
    const load = (): void => {
      patchState(store, { loading: true });
      api
        .calendarPnl({
          month: store.month(),
          strategy: store.strategy() || undefined,
          horizon: store.horizon() || undefined,
        })
        .subscribe({
          next: (data) => patchState(store, { data, loading: false, error: null }),
          error: (error: ApiError) =>
            patchState(store, {
              loading: false,
              // `data` is deliberately untouched: a stale grid beside a
              // warning beats an error panel where the numbers were.
              error:
                error.code === 'unavailable'
                  ? 'The admin is not responding -- these figures may be stale.'
                  : error.message,
            }),
        });
    };

    /** v165 D6: the month and filters live in the URL, so a filtered month is
     *  a link and the day page's back link lands on it. The store has already
     *  loaded for this state; the route's resolver sees the tag and URL == state
     *  and does nothing (see calendar.routes.ts), so this costs no second request. */
    const writeUrl = (): void => {
      void router.navigate([], {
        queryParams: {
          month: store.month(),
          strategy: store.strategy() || null,
          horizon: store.horizon() || null,
        },
        queryParamsHandling: 'merge',
        replaceUrl: true,
        info: CALENDAR_URL_WRITE_INFO,
      });
    };

    const matchesUrl = (params: CalendarUrlParams): boolean => {
      const next = urlState(params);
      return next.month === store.month()
        && next.strategy === store.strategy()
        && next.horizon === store.horizon();
    };

    return {
      resolve,
      load,
      matchesUrl,

      setMonth(month: string): void {
        patchState(store, { month, selectedDay: null, dayDetail: null, dayTrades: null });
        load();
        writeUrl();
      },

      stepMonth(delta: number): void {
        patchState(store, {
          month: shiftMonth(store.month(), delta),
          selectedDay: null,
          dayDetail: null, dayTrades: null,
        });
        load();
        writeUrl();
      },

      /** Metric is a pure view concern -- no refetch. The payload already
       *  carries both units for every day. */
      setMetric(metric: CalendarMetric): void {
        patchState(store, { metric });
        preferences.update((current) => ({ ...current, calendarMetric: metric }));
      },

      setStrategy(strategy: string): void {
        patchState(store, { strategy, selectedDay: null, dayDetail: null, dayTrades: null });
        load();
        writeUrl();
      },

      setHorizon(horizon: string): void {
        patchState(store, { horizon, selectedDay: null, dayDetail: null, dayTrades: null });
        load();
        writeUrl();
      },

      /** From the route, never a request: the resolver loads afterwards. An
       *  equal state changes nothing, so an open drawer survives a no-op. */
      applyUrl(params: CalendarUrlParams): void {
        if (matchesUrl(params)) return;
        patchState(store, {
          ...urlState(params),
          selectedDay: null,
          dayDetail: null,
          dayTrades: null,
        });
      },

      /** Lazy by design: a month of drawer payloads nobody opens is 20-odd
       *  requests for one the user might make. */
      selectDay(date: string): void {
        patchState(store, { selectedDay: date, dayDetail: null, dayTrades: null });
        fetchDay(date);
      },

      closeDay(): void {
        patchState(store, { selectedDay: null, dayDetail: null, dayTrades: null });
      },

      /** The number a cell shows, under the current metric. */
      valueFor(day: CalendarDay): number | null {
        return cellValue(day, store.metric()).value;
      },

      /** -1..+1. Sign picks the colour, magnitude picks the intensity, and
       *  a day with no computable figure gets exactly 0 so "no data" and
       *  "a genuinely flat day" do not paint the same. */
      signedIntensity(day: CalendarDay): number {
        const value = cellValue(day, store.metric()).value;
        const scale = store.scale();
        if (value === null || scale === 0) return 0;
        return Math.max(-1, Math.min(1, value / scale));
      },
    };
  }),
  withHooks({
    onInit(store) {
      // The preferences resolver may finish after this workspace is created.
      // Keep the selector reactive so a saved metric is restored rather than
      // merely written for the next browser session.
      effect(() => {
        const metric = store.preferredMetric();
        if (store.metric() !== metric) patchState(store, { metric });
      });
      followSnapshot(
        store.snapshotKey,
        () => store.data()?.market_meta?.computed_at ?? null,
        () => { if (store.data() !== null) store.load(); },
      );
    },
  }),
);
