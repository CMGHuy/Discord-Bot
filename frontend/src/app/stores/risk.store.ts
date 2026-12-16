import { computed, inject } from '@angular/core';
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
import { unavailableKillswitch } from '../api/risk-state';
import { Observable } from 'rxjs';

import { routeRequest } from '../routing/route-request';
import {
  Correlation, ExtBrake, Killswitch, Risk, RiskAvailability, RiskBarsMeta, RiskFxMeta, RiskMetrics, RiskPosition,
  SectorHeat,
} from '../api/models';
import { availabilityReason, unavailableLabel } from '../ui/lower-bound';
import { LiveValuesStore } from './live-values.store';
import { followSnapshot, snapshotMeta } from './snapshot-follow';

function sumKnown(values: readonly (number | null | undefined)[]): number | null {
  const known = values.filter((v): v is number => typeof v === 'number' && Number.isFinite(v));
  return known.length ? known.reduce((sum, v) => sum + v, 0) : null;
}

interface RiskSlice {
  data: Risk | null;
  control: Killswitch | null;
  loading: boolean;
  error: string | null;

  /** The killswitch command is in flight. Separate from `loading`, which is
   *  the read: a toggle must lock its own button without blanking the page,
   *  and the page reloading must not unlock a command still in the air. */
  toggling: boolean;
  /** A failed toggle, kept until the next attempt. This is the one error on
   *  the screen the reader must act on -- believing the bot stopped taking
   *  positions when it did not is the worst outcome this workspace has. */
  commandError: string | null;

  /** v267: the extended-hours brake. Its clear is a command like the
   *  killswitch toggle: its own lock and its own held error. */
  brake: ExtBrake | null;
  clearingBrake: boolean;
  brakeError: string | null;
}

/** A brake that could not be confirmed reads unknown, never clear. */
const unknownBrake = (b: ExtBrake | null): ExtBrake | null =>
  b === null ? null : { ...b, on: null, reason: null, at: null, streak: null };

/** A balance is money only when it is a finite number; anything else from
 *  the wire (null, a string, NaN) leaves the money figures blank. */
function finiteOrNull(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

/** A cluster is a list of correlated tickers. The server ships
 *  `list[list[str]]` but `models.ts` types it `unknown[]`, because the shape
 *  is `_collect_portfolio_state`'s to decide -- see `DashboardStore`'s
 *  `finiteNumber` for the same trade-off. Narrowing happens here so the
 *  template is not asserting a wire format, and anything that is not a list
 *  of strings is dropped rather than rendered as `[object Object]`. */
function tickerList(value: unknown): string[] | null {
  if (!Array.isArray(value)) return null;
  const tickers = value.filter((item): item is string => typeof item === 'string');
  return tickers.length ? tickers : null;
}

/**
 * Exposure, portfolio heat against the cap, and the killswitch.
 *
 * Same shape as `DashboardStore` -- read that one first. Two things differ,
 * and both come from this being the only workspace that holds an
 * operational control rather than a readout:
 *
 * **It has a command as well as a load.** `toggleKillswitch` applies the
 * server's response immediately instead of waiting for the refetch. The
 * `risk` event is raised by a file watcher over `killswitch.json`, so it
 * arrives a poll interval later; a screen that showed the old state for that
 * second would be answering "is the bot still trading" wrongly, in the
 * dangerous direction.
 *
 * **A failed command is kept, not swallowed.** A load failure leaves the
 * previous numbers up with a stale marker, exactly as elsewhere. A failed
 * toggle sets `commandError` and holds it, because the user asked for a
 * state change that did not happen and nothing else on the screen will say
 * so.
 *
 * Everything the Jinja Risk page renders is projected by `GET /risk`, and
 * everything projected is surfaced here: sector heat, correlated clusters,
 * and the drawdown throttle included. Scan health and the data source, which
 * the same payload carries, are shown on System → Providers and read there by
 * SystemStore (v195 §5.1). Dropping a panel is a
 * decision someone makes on purpose in the SPA, not something that happens
 * because a store forgot to expose a field.
 *
 * **Money beside %.** `GET /risk` carries risk as % of account and, since
 * v249, the store also takes the account balance from that same body
 * (`account.balance`: finite and positive, or null; from a snapshot the
 * server falls back to `base_balance`, `risk.py` `_account_balance`). Every
 * Risk figure comes from one read; a null balance leaves the money half of
 * each KPI blank ("— · 3.00%"), it never fails the route.
 */
export const RiskStore = signalStore(
  withState<RiskSlice>({
    data: null,
    control: null,
    loading: false,
    error: null,
    toggling: false,
    commandError: null,
    brake: null,
    clearingBrake: false,
    brakeError: null,
  }),
  withComputed(({ data, control, brake }) => ({
    /** True until the first response and never again -- a skeleton once,
     *  and nothing at all on refetches. */
    empty: computed(() => data() === null),

    /* -- heat ------------------------------------------------------------ */

    openHeatPct: computed(() => data()?.heat?.open_pct ?? null),
    heatCapPct: computed(() => data()?.heat?.cap_pct ?? null),

    /** v195 §5.2: room left under the cap, in % of account. **Not
     *  clamped**: over the cap it is negative, which is the state the KPI
     *  must show. The budget panel keeps its own floor-at-zero rule. */
    headroomPct: computed(() => {
      const cap = data()?.heat?.cap_pct;
      const open = data()?.heat?.open_pct;
      if (cap === null || cap === undefined || open === null || open === undefined) return null;
      return cap - open;
    }),

    /** **Not clamped.** 130% of the cap is precisely the situation the
     *  reader must see, and a number that stops at 100 would hide it. Only
     *  the bar's width is clamped, below, so it cannot overflow its track. */
    heatUtilisationPct: computed(() => data()?.heat?.utilisation_pct ?? null),

    /** v183: the open shorts' summed p99 gap risk; display only, heat stays on stop risk. */
    gapRiskAmount: computed(() => data()?.heat?.gap_risk_amount ?? null),
    /** Shorts the figure cannot cover, shown, never hidden. */
    gapRiskUnknown: computed(() => data()?.heat?.gap_risk_unknown ?? 0),

    /** The meter's fill, 0..1. Null rather than 0 when utilisation is
     *  unknown: an empty meter and a meter at zero look identical and mean
     *  opposite things. */
    heatMeterFraction: computed(() => {
      const utilisation = data()?.heat?.utilisation_pct;
      if (utilisation === null || utilisation === undefined) return null;
      return Math.min(1, Math.max(0, utilisation / 100));
    }),

    /** Amber from 80% of the cap. Amber, never red: being near the risk
     *  budget is a caution, not a loss, and red means money on this screen. */
    heatNearCap: computed(() => (data()?.heat?.utilisation_pct ?? 0) >= 80),
    heatOverCap: computed(() => (data()?.heat?.utilisation_pct ?? 0) > 100),

    /* -- exposure -------------------------------------------------------- */

    /** Already sorted by risk descending server-side, and left that way: the
     *  position carrying the most risk is the one this table exists to
     *  surface. These rows sum to `openHeatPct` -- both come from
     *  `heat.trade_risk_pct`, which is what makes the table and the meter
     *  above it agree. */
    positions: computed<RiskPosition[]>(() => data()?.positions ?? []),
    /** v189 B4: summed risk of loss to the stop over the rows that carry one
     *  (a PENDING placeholder carries none). Null when no row has a figure,
     *  so "nothing known" never reads as "nothing at risk". */
    riskOfLossTotal: computed(() => sumKnown((data()?.positions ?? []).map((row) => row.risk_of_loss_amount))),
    riskOfLossPctTotal: computed(() => sumKnown((data()?.positions ?? []).map((row) => row.risk_of_loss_pct))),

    sectorHeat: computed<SectorHeat[]>(() => data()?.sector_heat ?? []),

    /** v194 B6: how many open positions `sectorHeat` leaves out for want of
     *  sector data. 0 when the server sends none. */
    unmappedCount: computed<number>(() => data()?.unmapped_count ?? 0),

    /** Numbered for display here rather than server-side: 1..n is
     *  presentation, and the API ships the lists unlabelled. */
    clusters: computed<{ index: number; tickers: string[] }[]>(() =>
      (data()?.clusters ?? [])
        .map(tickerList)
        .filter((tickers): tickers is string[] => tickers !== null)
        .map((tickers, position) => ({ index: position + 1, tickers })),
    ),

    /* -- throttle and killswitch ----------------------------------------- */

    /** Null means the current throttle could not be observed. */
    throttleMultiplier: computed(() => data()?.throttle?.multiplier ?? null),
    /** The drawdown throttle has cut size, or scanning is paused outright.
     *  Either one changes what the bot will do next, which is why they sit
     *  beside the killswitch rather than in a footnote. */
    availability: computed<RiskAvailability | null>(() => data()?.availability ?? null),
    throttled: computed<boolean | null>(() => {
      const value = data()?.throttle.multiplier;
      return value === null || value === undefined ? null : value < 1;
    }),
    paused: computed<boolean | null>(() => data()?.throttle.paused ?? null),

    killswitch: computed<Killswitch | null>(() => control()),
    killswitchOn: computed<boolean | null>(() => control()?.on ?? null),

    /* -- v267: the issuer's heat and the extended-hours brake ------------- */

    restingHeatPct: computed(() => data()?.resting_heat ?? null),
    issueHeatPct: computed(() => data()?.issue_heat ?? null),
    extBrake: computed<ExtBrake | null>(() => brake()),

    /* -- institutional risk metrics and correlation (v85 D37/D38) -------- */

    metrics: computed<RiskMetrics | null>(() => data()?.metrics ?? null),
    correlation: computed<Correlation | null>(() => data()?.correlation ?? null),
  })),
  withComputed((store, live = inject(LiveValuesStore)) => {
    /** v204: the Risk body's market meta, `refreshing`/`error` overlaid from
     *  the live risk snapshot. Null for an older server. */
    const meta = computed(() => snapshotMeta(store.data()?.market_meta, live.snapshot('risk')()));
    return {
    meta,
    computedAt: computed(() => store.data()?.computed_at ?? null),
    bars: computed<RiskBarsMeta | null>(() => store.data()?.bars_meta ?? null),
    fx: computed<RiskFxMeta | null>(() => store.data()?.fx_meta ?? null),
    missingCount: computed(() => meta()?.missing_count ?? 0),
    lowerBound: computed(() => new Set(store.data()?.lower_bound ?? [])),
    positionTickers: computed(() =>
      [...new Set((store.data()?.positions ?? []).map((p) => p.ticker.toUpperCase()))]),
    /** The `/risk` body's own balance (v249: the only source; no `/dashboard` read). */
    accountBalance: computed(() => finiteOrNull(store.data()?.account?.balance)),
    correlationNote: computed(() => {
      const c = store.data()?.correlation;
      return c && c.values === null ? unavailableLabel(c.reason) : null;
    }),
    betaNote: computed(() => {
      const r = availabilityReason(store.data()?.availability?.beta_spy);
      return r === null ? null : unavailableLabel(r);
    }),
    };
  }),
  withMethods((store, api = inject(ApiClient)) => {
    /** The one read; `routeRequest` starts it when the resolver subscribes. */
    const resolve = (): Observable<void> => routeRequest(api.risk(), {
      start: () => patchState(store, { loading: true }),
      next: (data) => patchState(store, {
        data, control: data.killswitch, brake: data.ext_brake ?? null, loading: false, error: null,
      }),
      error: (error) => patchState(store, {
        control: unavailableKillswitch(store.control()),
        brake: unknownBrake(store.brake()),
        loading: false,
        error: error.code === 'unavailable' ? 'The admin is not responding — these figures may be stale.' : error.message,
      }),
    });
    return {
      resolve,
      load(): void { resolve().subscribe({ error: () => undefined }); },
      toggleKillswitch(on: boolean): void {
        patchState(store, { toggling: true, commandError: null });
        api.setKillswitch(on).subscribe({
          next: ({ killswitch }) => {
            const data = store.data();
            patchState(store, {
              toggling: false, control: killswitch,
              commandError: killswitch.on === null
                ? 'Command sent; current state is unavailable. Verify before relying on it.' : null,
              data: data ? { ...data, killswitch,
                availability: { ...data.availability, killswitch: killswitch.availability } } : data,
            });
          },
          error: (error: ApiError) => patchState(store, {
            toggling: false, control: unavailableKillswitch(store.control()),
            commandError: error.code === 'unavailable'
              ? 'Could not confirm the requested killswitch state. Current state is unavailable.'
              : error.message,
          }),
        });
      },
      dismissCommandError(): void { patchState(store, { commandError: null }); },
      clearExtBrake(): void {
        patchState(store, { clearingBrake: true, brakeError: null });
        api.clearExtBrake().subscribe({
          next: ({ ext_brake }) => {
            const data = store.data();
            patchState(store, {
              clearingBrake: false, brake: ext_brake,
              brakeError: ext_brake.on === false
                ? null : 'Clear sent; the brake still reads engaged or unknown. Verify before relying on it.',
              data: data ? { ...data, ext_brake } : data,
            });
          },
          error: (error: ApiError) => patchState(store, {
            clearingBrake: false, brake: unknownBrake(store.brake()),
            brakeError: error.code === 'unavailable'
              ? 'Could not clear the extended-hours brake. Its current state is unknown.' : error.message,
          }),
        });
      },
      dismissBrakeError(): void { patchState(store, { brakeError: null }); },
    };
  }),
  withHooks({
    onInit(store) {
      followSnapshot(() => 'risk', () => store.computedAt(), () => {
        if (store.data() !== null) store.load();
      });
    },
  }),
);
