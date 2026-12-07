import { DestroyRef, computed, effect, inject, untracked } from '@angular/core';
import {
  patchState,
  signalStore,
  withComputed,
  withHooks,
  withMethods,
  withState,
} from '@ngrx/signals';

import { ApiClient } from '../api/api-client';
import { ApiError } from '../api/api-error';
import { EventStream, MARKET_DATA_MIN_INTERVAL_MS } from '../api/event-stream';
import { Observable, Subject, debounceTime, defer, finalize } from 'rxjs';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';

import { PageLoader } from '../routing/page-loader.service';
import { StalePredicate } from '../routing/page-memory.service';
import { routeRequest } from '../routing/route-request';
import { LiveValuesStore } from './live-values.store';
import { followSnapshot, snapshotMeta } from './snapshot-follow';
import { Dashboard, DashboardScope, DashboardToday } from '../api/models';
import {
  ChartTarget,
  ScopePreset,
  ScopeSelection,
  TimeWindow,
  chartWindowFor,
  scopeToRequest,
} from '../workspaces/dashboard/panels/equity-range.model';

/** v249: the Dashboard's page-memory key. The route has no resolver (v201),
 *  so the page is opened by the store, under the URL it lives at. */
export const DASHBOARD_PAGE_KEY = '/dashboard';

/** The events that invalidate a remembered Dashboard: the three counters the
 *  onInit effect refetches on. */
export const DASHBOARD_STALE_ON: StalePredicate = (event) =>
  event === 'account' || event === 'trades' || event === 'market';

interface DashboardSlice {
  data: Dashboard | null;
  loading: boolean;
  error: string | null;
  /** SR58, reshaped by v181 -- what the panel is scoped to: a preset (1D,
   *  5D … All) or a Range the partner dragged or zoomed to. A fetch input,
   *  so it lives here: the server does the date filtering. `scope` is
   *  derived from it. */
  selection: ScopeSelection;
  /** A refetch failed while figures were on screen: they are kept, dimmed,
   *  with a stale hint (spec v181 § 9). Never set by a failed first load. */
  stale: boolean;
  /** Bumped on every programmatic chart move (a preset click, a reset); the
   *  chart moves when it changes. 0 = nothing asked yet. */
  targetSeq: number;
  /** Today's realised block and lifecycle counts, kept beside the scoped
   *  response: the Realised today card and the Open positions tabs read
   *  today in every mode. Under 1D it is the scoped response itself; under
   *  a wider scope it is that response's `today` block (v217; v249 removed
   *  the today-only fallback, the SPA never runs against a server without
   *  the block). Null until one lands. */
  todayData: DashboardToday | null;
  /** A scoped request that owes today's figures is in flight. */
  todayLoading: boolean;
  /** The last today fetch failed and no newer one has answered. Kept beside
   *  `todayData` (which keeps the previous figures) so the panel can say
   *  "couldn't load" instead of showing an em dash or a zero as if measured. */
  todayError: string | null;
}

/** The server's realised block (`Dashboard.realized`). */
export type Realized = Dashboard['realized'];

/** How long a pan or zoom must settle before the KPIs refetch (spec § 8). */
export const RANGE_DEBOUNCE_MS = 300;

const NOT_RESPONDING = 'The admin is not responding.';
const NOT_FINISHED = 'The dashboard request did not finish.';

function sameWindow(selection: ScopeSelection, window: TimeWindow): boolean {
  return selection.kind === 'range'
    && selection.window.from === window.from && selection.window.to === window.to;
}

function isPreset(selection: ScopeSelection, preset: ScopePreset): boolean {
  return selection.kind === 'preset' && selection.preset === preset;
}

/** How one scoped request serves today's figures. */
interface TodayRoad {
  next(data: Dashboard): void;
  error(error: ApiError): void;
  cancel(): void;
}

/**
 * The five plan-lifecycle counts — SR53.
 *
 * The Jinja dashboard had these as a strip of clickable cards; the SPA had
 * the status chips they navigated to, with no numbers on them. A chip that
 * says "Pending" and a chip that says "Pending 4" answer different
 * questions, and the second is the one worth landing on.
 *
 * Rendered in lifecycle order rather than by size: PENDING → ACTIVE →
 * PARTIAL → CLOSED → CANCELLED is the order a plan moves through, and
 * sorting by count would reshuffle the row every time a trade closed.
 *
 * A count of zero is kept, not dropped. "No pending plans" is information;
 * a strip that shed its empty entries would change width as the session
 * went on.
 */
function lifecycleOf(data: Pick<Dashboard, 'lifecycle'> | null): { status: string; count: number }[] {
  const raw = data?.lifecycle;
  // An EMPTY object, not just a missing one. `_lifecycle_counts` returns
  // {} rather than raising, because the Dashboard is the landing page and
  // one degraded panel beats a 500 for the other nine figures — so {} has
  // to mean "no strip". Rendering five zeros for it would be a claim about
  // the account rather than an admission the counts are unavailable.
  if (!raw || Object.keys(raw).length === 0) return [];
  return ['PENDING', 'ACTIVE', 'PARTIAL', 'CLOSED', 'CANCELLED'].map((status) => ({
    status,
    count: finiteNumber(raw[status]) ?? 0,
  }));
}

function messageOf(error: ApiError): string {
  return error.code === 'unavailable' ? NOT_RESPONDING : error.message;
}

function failure(hadData: boolean, error: ApiError): Partial<DashboardSlice> {
  return { loading: false, stale: hadData, error: messageOf(error) };
}

/** A current request unsubscribed before it answered -- the router cancels
 *  a resolver's request when a newer navigation supersedes it. Neither
 *  handler of `routeRequest` runs then, so without this the store keeps
 *  `loading: true` over no data and `sb-async` shows its skeleton for good.
 *  It ends like a failure instead: an error with Retry, or a stale mark. */
function unfinished(hadData: boolean): Partial<DashboardSlice> {
  return { loading: false, stale: hadData, error: NOT_FINISHED };
}

/**
 * Pulls one finite number out of a loosely typed server bag.
 *
 * Two of the Dashboard's fields are `unknown[]` / `Record<string, unknown>` in
 * `models.ts` on purpose: their shape is decided by the Python side
 * (`build_sizing_note`, the equity snapshot) and pinning a TypeScript
 * interface to it would make every backend tweak a compile error in the
 * client. The cost is that the narrowing has to happen somewhere, and the
 * store is the right somewhere -- a template that did it would be asserting a
 * wire format, and a component that trusted the `unknown` blindly would print
 * `[object Object]` the first time the backend renamed a key.
 *
 * Anything that is not a finite number becomes `null` rather than `0`: a
 * metric that failed to arrive is not a metric that is zero, which is the rule
 * running through `ui/format.ts` and every card on this screen.
 */
function finiteNumber(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

/**
 * The Dashboard's nine metrics.
 *
 * **This is the reference shape.** Every workspace store in Phase 4 copies
 * it: `withState` for what the server said, `withComputed` for anything
 * derived, `withMethods` for the one `load()`, and a `withHooks` effect that
 * turns the relevant events into refetches. Read this one before writing
 * another.
 *
 * Three properties are the point, and each is easy to lose:
 *
 * **It holds one server response and derives everything else.** No merging,
 * no accumulating, no local edits. An event means refetch, so a store that
 * merged would be a second copy of the server's data, slowly diverging --
 * the failure mode spec v13 Decision 3 exists to prevent.
 *
 * **The first effect run IS the initial load.** There is no separate
 * bootstrap call, so the load path and the refetch path cannot drift apart
 * -- a class of bug where the screen is right on arrival and wrong after an
 * update, or vice versa.
 *
 * **A refetch failure keeps the previous data on screen.** Replacing nine
 * live numbers with an error panel because one poll failed is worse than
 * showing slightly stale numbers next to a warning, especially when the
 * event stream reconnects seconds later.
 */
export const DashboardStore = signalStore(
  withState<DashboardSlice>({
    // 'active' ("Today + open") and 'today' were merged into one Today
    // toggle -- the server already treated them identically for the
    // realised figures, and Today's own definition now folds in "or still
    // open, however old" (see Trades' `today` filter), so a separate
    // "+ open" mode has nothing left to add. 'active' stays a valid value
    // the server accepts, for any link that still names it.
    // v181: 'today' is now the 1D preset, 'all' the All preset. A reload opens
    // on 1D (Today); the selection lasts with the route's surviving store.
    data: null, loading: false, error: null,
    selection: { kind: 'preset', preset: '1D' },
    stale: false, targetSeq: 0,
    todayData: null, todayLoading: false, todayError: null,
  }),
  withComputed(({ data, selection, targetSeq, todayData }) => ({
    /** True until the first response, and never again. Distinguishes "no
     *  data yet" from "a refetch is in flight", which want different UI:
     *  a skeleton once, and nothing at all thereafter. */
    empty: computed(() => data() === null),

    /** v201: how fresh the open-P&L totals are (null from an older server). */
    openMeta: computed(() => data()?.market_meta ?? null),

    /* -- v181: the scope selection ---------------------------------------- */

    /** The `/dashboard` mode the selection maps to: 1D -> `today`, All ->
     *  `all`, every other preset and a Range -> `range`. */
    scope: computed<DashboardScope>(() => scopeToRequest(selection(), new Date()).mode),

    /** The chosen preset, or null under a hand-picked Range. */
    preset: computed<ScopePreset | null>(() => {
      const current = selection();
      return current.kind === 'preset' ? current.preset : null;
    }),

    /** Where the chart should move, and a sequence number that changes only
     *  for a programmatic move. Under a Range the window is the Range itself
     *  and `seq` does not move, so a hand pan never moves the chart back. */
    chartTarget: computed<ChartTarget>(() => {
      const current = selection();
      const window = current.kind === 'preset'
        ? chartWindowFor(current.preset, new Date())
        : current.window;
      return { window, seq: targetSeq() };
    }),

    balance: computed(() => data()?.account_balance ?? null),
    openPnlPct: computed(() => data()?.open_pnl_pct ?? null),
    openPnlAmount: computed(() => data()?.open_pnl_amount ?? null),
    heatEnforcedPct: computed(() => data()?.heat_enforced_pct ?? null),
    riskOfLossPct: computed(() => data()?.risk_of_loss_pct ?? null),
    riskOfLossAmount: computed(() => data()?.risk_of_loss_amount ?? null),
    riskCapPct: computed(() => data()?.risk_cap_pct ?? null),

    openTrades: computed(() => data()?.open_trades ?? 0),

    /* -- SR58: realised P&L over the scoped closes -------------------- */

    /** The scope the SERVER applied, not the one we asked for. If the two
     *  ever disagree the parameter silently did not take, which is exactly
     *  what this echo exists to make visible. */
    appliedScope: computed(() => data()?.scope?.mode ?? null),

    /** The scoped realised block whole. */
    realized: computed(() => data()?.realized ?? null),
    /** Today's realised block, whatever the scope -- the Realised today card. */
    todayRealized: computed<Realized | null>(() => todayData()?.realized ?? null),
    realizedAmount: computed(() => data()?.realized?.amount ?? null),
    realizedPct: computed(() => data()?.realized?.pct ?? null),
    realizedCount: computed(() => data()?.realized?.n ?? 0),
    realizedWins: computed(() => data()?.realized?.wins ?? 0),
    realizedLosses: computed(() => data()?.realized?.losses ?? 0),
    avgConfidence: computed(() => data()?.avg_confidence ?? null),
    winRate: computed(() => data()?.win_rate ?? null),
    expectancyR: computed(() => data()?.expectancy_r ?? null),
    payoffRatio: computed(() => data()?.payoff_ratio ?? null),
    winRateN: computed(() => data()?.win_rate_n ?? null),
    expectancyN: computed(() => data()?.expectancy_n ?? null),
    equity30d: computed(() => data()?.equity_30d ?? null),

    /** The 30 balance points, as numbers the `Sparkline` can draw.
     *
     *  Non-numbers are dropped rather than coerced: a `null` balance in the
     *  middle of the series would become 0 under `Number()` and draw a spike
     *  to the floor that never happened. The server already ships at most 30
     *  points, so there is no cap to apply here. */
    equityPoints: computed<readonly number[]>(() => {
      const points = data()?.equity_30d?.points ?? [];
      return points
        .map(finiteNumber)
        .filter((point): point is number => point !== null);
    }),

    /** The window's percentage change, which is the number the sparkline is
     *  labelled with. P&L direction, so it is one of the few figures allowed
     *  to be green or red. */
    equityChangePct: computed(() => data()?.equity_30d?.change_pct ?? null),

    /**
     * "What does one trade cost right now", in dollars.
     *
     * The server answers this in two shapes because sizing has two modes. In
     * `account_pct` there is a single fixed premium per trade. In `risk_pct`
     * (the default) there is no fixed premium at all -- position value varies
     * with how far the stop sits, up to the max-position cap -- so the cap is
     * the only single number that is true, and `positionPremiumIsCap` exists
     * so the chip can say "max" rather than quietly presenting a ceiling as
     * a typical cost.
     */
    positionPremium: computed(() => {
      const premium = data()?.position_premium;
      if (!premium) return null;
      return premium['mode'] === 'account_pct'
        ? finiteNumber(premium['premium'])
        : finiteNumber(premium['max_position']);
    }),

    positionPremiumIsCap: computed(() => data()?.position_premium?.['mode'] === 'risk_pct'),

    /** SR59 -- the raw sizing note, for the workspace to write its
     *  explanation from. Exposed rather than formatted here: the sentence is
     *  copy and belongs with the other copy, and this store already refuses
     *  to hold presentation. */
    sizingNote: computed(() => data()?.position_premium ?? null),

    /** The scoped response's lifecycle counts (see `lifecycleOf`). */
    lifecycle: computed(() => lifecycleOf(data())),
    /** Today's lifecycle counts, whatever the scope: the Open positions tabs
     *  list today's closes in every mode, so their counts are today's too. */
    todayLifecycle: computed(() => lifecycleOf(todayData())),

    /** The plan-lifecycle diagram's "Expires" definition names this number.
     *  Null while loading rather than falling back to a guess -- a wrong
     *  number in the legend is worse than a blank line for a beat. */
    defaultExpiryBars: computed(() => data()?.default_expiry_bars ?? null),

    /** Enforced heat as a fraction of the cap, for a meter. Null rather than 0
     *  when either side is missing: an empty meter and a meter at zero look
     *  identical and mean opposite things. */
    riskUtilisation: computed(() => {
      const used = data()?.heat_enforced_pct;
      const cap = data()?.risk_cap_pct;
      if (used == null || cap == null || cap === 0) return null;
      return used / cap;
    }),
  })),
  withComputed((store, live = inject(LiveValuesStore)) => ({
    /** v204: the 30-day sparkline's snapshot clock, with the live
     *  `refreshing`/`error` marks laid over it. */
    equityMeta: computed(() =>
      snapshotMeta(store.data()?.equity_30d?.market_meta, live.snapshot('analytics.snapshot')())),
  })),
  withMethods((store, api = inject(ApiClient), pages = inject(PageLoader), destroyRef = inject(DestroyRef),
    events = inject(EventStream)) => {
    let latestRequest = 0;
    // Today's figures arrive by two roads -- a 1D scoped response and a
    // wider response's `today` block -- stamped on one counter. Any today
    // answer is today's, whatever the scope became meanwhile, so it lands
    // unless a newer today answer already has; `todayLoading` clears only
    // once the newest stamp has settled.
    let todayIssued = 0;
    let todayLanded = 0;
    const landToday = (stamp: number, data: DashboardToday): void => {
      if (stamp < todayLanded) return;
      todayLanded = stamp;
      patchState(store, {
        todayData: data,
        todayError: null,
        ...(stamp === todayIssued ? { todayLoading: false } : {}),
      });
    };
    const failToday = (stamp: number, error: ApiError): void => {
      if (stamp === todayIssued) patchState(store, { todayLoading: false, todayError: messageOf(error) });
    };
    // Bumped by a preset click, so a Range still inside its debounce never
    // lands on top of the preset the partner chose after it.
    let rangeGeneration = 0;
    const ranges = new Subject<{ window: TimeWindow; generation: number }>();

    /** Under 1D the scoped response is today's: stamped like a today fetch. */
    const dayRoad = (): TodayRoad => {
      const stamp = ++todayIssued;
      return {
        next: (data) => landToday(stamp, data),
        error: (error) => failToday(stamp, error),
        cancel: () => {
          if (stamp === todayIssued) patchState(store, { todayLoading: false });
        },
      };
    };

    /** v217 (v205 P3-a): a wider answer carries today's figures as its
     *  `today` block, so no second request goes out. The stamp is taken at
     *  issue: an older 1D answer never lands on top of the block. `always`:
     *  a full load owes today (loading shown, a failure reported); a pick
     *  owes it only while nothing has landed. */
    const widerRoad = (always: boolean): TodayRoad => {
      const owed = always || untracked(() => store.todayData()) === null;
      const stamp = ++todayIssued;
      if (owed) patchState(store, { todayLoading: true });
      const settle = (): void => {
        if (stamp === todayIssued) patchState(store, { todayLoading: false });
      };
      return {
        next: (data) => {
          if (data.today !== undefined) landToday(stamp, data.today);
          else settle();
        },
        error: (error) => {
          if (owed) failToday(stamp, error);
          else settle();
        },
        cancel: settle,
      };
    };

    // `defer`: the request number and the window are taken when a method
    // subscribes. `untracked`: a load may subscribe inside the onInit effect,
    // and a tracked read would refetch on every selection change on
    // top of the method's own refetch.
    const requestScoped = (always: boolean): Observable<void> => defer(() => {
      const request = ++latestRequest;
      const current = (): boolean => request === latestRequest;
      const { mode, window } = scopeToRequest(untracked(() => store.selection()), new Date());
      const today = mode === 'today' ? dayRoad() : widerRoad(always);
      let settled = false;
      return routeRequest(api.dashboard(mode, window), {
        start: () => patchState(store, { loading: true }),
        next: (data) => {
          settled = true;
          today.next(data);
          if (current()) patchState(store, { data, loading: false, error: null, stale: false });
        },
        error: (error) => {
          settled = true;
          today.error(error);
          if (current()) patchState(store, failure(untracked(() => store.data()) !== null, error));
        },
      }).pipe(finalize(() => {
        if (settled || !current()) return;
        patchState(store, unfinished(untracked(() => store.data()) !== null));
        today.cancel();
      }));
    });

    /** The scoped request under a full load's rules (today owed). */
    const resolveScoped = (): Observable<void> => requestScoped(true);

    /** Public: a full load's rules (today owed). */
    const resolve = (): Observable<void> => resolveScoped();

    const refetch = (source: Observable<void>): void => {
      source.subscribe({ error: () => undefined });
    };

    /** A full load outside page memory: every event refresh. One request in
     *  every scope. */
    const load = (): void => refetch(resolveScoped());

    /** v249: a load through page memory -- inside 60 s the remembered body
     *  shows at once (with the "as of" mark) and is refreshed in the
     *  background. Event refreshes stay on `load`. The route injector, and so
     *  this store, outlives the visit: leaving the page cancels nothing. */
    let opened = false;
    const openPage = (): void => {
      opened = true;
      pages.open({ key: DASHBOARD_PAGE_KEY, staleOn: DASHBOARD_STALE_ON }, resolveScoped)
        .pipe(takeUntilDestroyed(destroyRef))
        .subscribe({ error: () => undefined });
    };

    /** v249: called by the Dashboard component on each creation. On the first
     *  one the onInit effect has not run yet and opens the page itself; every
     *  later one is a revisit of this surviving store. Page memory holds the
     *  Today body only, so a revisit on a wider selection loads fresh. Each
     *  creation also holds a degraded-poll interest until `owner` dies. */
    const activate = (owner: DestroyRef): void => {
      // v249 § 5: one degraded-poll interest per Dashboard on screen. The
      // store outlives the component, so the component's DestroyRef releases it.
      owner.onDestroy(events.pollInterest(DASHBOARD_STALE_ON));
      if (!opened) return;
      if (untracked(() => isPreset(store.selection(), '1D'))) openPage();
      else load();
    };

    const select = (selection: ScopeSelection): void => {
      patchState(store, { selection });
      refetch(requestScoped(false));
    };

    /** Never persisted: a reload opens on 1D (Today). The selection does last
     *  across navigation, with the route's surviving store. */
    const setPreset = (preset: ScopePreset): void => {
      rangeGeneration += 1;
      patchState(store, { targetSeq: store.targetSeq() + 1 });
      if (isPreset(store.selection(), preset)) return;
      select({ kind: 'preset', preset });
    };

    ranges.pipe(debounceTime(RANGE_DEBOUNCE_MS), takeUntilDestroyed()).subscribe(
      ({ window, generation }) => {
        if (generation !== rangeGeneration || sameWindow(store.selection(), window)) return;
        select({ kind: 'range', window });
      },
    );

    return {
      resolve,
      load,
      openPage,
      activate,
      setPreset,
      /** Chart "Latest": back to Today -- the 1D window ending now. Moves the
       *  chart and returns every KPI figure to today's. */
      resetView(): void {
        setPreset('1D');
      },
      /** A user pan or zoom settled on `window` (V181-15 calls this). Never
       *  persisted: a reload returns to 1D. */
      setRange(window: TimeWindow): void {
        ranges.next({ window, generation: rangeGeneration });
      },
      /** The pre-v181 Today / All days toggle, kept until V181-14 replaces it. */
      setScope(scope: DashboardScope): void {
        setPreset(scope === 'all' ? 'All' : '1D');
      },
    };
  }),
  withHooks({
    onInit(store, events = inject(EventStream)) {
      const account = events.changes('account');
      const trades = events.changes('trades');
      // v201: the open-P&L KPIs are server totals that per-row patching
      // cannot move, so a landed price refetches (throttled to 30 s).
      const market = events.changes('market', { minIntervalMs: MARKET_DATA_MIN_INTERVAL_MS });
      // Coalesces the two signal reads (2026-09-14): closing a trade raises
      // BOTH a `trades` event and an `account` event (the balance moved
      // too) from the same scan tick. `effect()` re-runs on any dependency
      // change and reads both every time, so without this the dashboard
      // reloaded twice for one logical update -- the same
      // "settle within a short window, then act once" pattern
      // RouteRefreshService already uses for the identical problem at the
      // route level.
      //
      // The FIRST effect run is exempted from the debounce -- it IS the
      // initial load (see `openPage()`'s call site below), and
      // there is nothing racing it yet to coalesce against; debouncing it
      // too would just add 300ms to the dashboard's first paint for no
      // benefit.
      // v249: that first run is `openPage()`, which may answer from page memory;
      // later visits come through `activate()`.
      const refresh = new Subject<void>();
      refresh.pipe(debounceTime(300), takeUntilDestroyed()).subscribe(() => store['load']());
      let first = true;
      effect(() => {
        account();
        trades();
        market();
        if (first) {
          first = false;
          // v249: through page memory; untracked, because on a hit the replay
          // lands the body synchronously inside this effect run.
          untracked(() => store['openPage']());
        } else {
          refresh.next();
        }
      });
      // v204: a newer analytics snapshot refetches through the same debounce,
      // so one landing beside a `market` event costs one request. Nothing
      // reloads before the first payload (the first effect run is that load).
      followSnapshot(
        () => 'analytics.snapshot',
        () => store.data()?.equity_30d?.market_meta?.computed_at ?? null,
        () => { if (store.data() !== null) refresh.next(); },
      );
    },
  }),
);
