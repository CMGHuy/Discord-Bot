# v255 Part 2 — Chart geometry: frontend data and captions, R basis, plan-tag R, fill markers, MFE/MAE boxes, R ruler

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v255-chart-visualizations-design.md](../specs/2026-11-26-v255-chart-visualizations-design.md)
**Index:** [2026-11-29-v255-chart-visualizations_0-index.md](2026-11-29-v255-chart-visualizations_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Review Focus`, `## Parallelisation`, the task ledger and the `## Handoff` decisions all live there and bind every task below.

Tasks V255-4, V255-5, V255-6 here; V255-7 is in [`_2b-boxes-and-ruler.md`](2026-11-29-v255-chart-visualizations_2b-boxes-and-ruler.md) (this file would pass 1500 lines with it). Run strictly in id order, one
implementer at a time, after Part 1 (V255-1..V255-3b) is merged on the
plan's branch. Frontend paths below are relative to the repo root;
`FE/` in prose means `frontend/src/app/`. Every frontend run is the
narrow one:

```bash
node frontend/scripts/ng-test.mjs frontend --include src/app/<path>.spec.ts
```

No task runs the whole frontend suite or the full Python suite; CI does.

Names fixed by the ledger and used across tasks (later parts consume them):

- V255-4: `RHistogramBin`, `AnalyticsRHistogram`, `DailyRTrade`, `DailyRDay`, `AnalyticsDailyR`, `JournalEntry.mfe_price?`/`mae_price?`; `ApiClient.analyticsRHistogram(scope?)`, `analyticsDailyR(scope?)`; store `rHistogram`, `rHistogramError`, `dailyR`, `dailyRError`, panel keys `'rHistogram' | 'dailyR'`; `ui/chart/aggregate-caption.ts` exports `SMALL_N`, `R_BASIS_LABEL`, `EMPTY_SCOPE_TEXT`, `WEAK_LEDGER_NOTE`, `ledgerLabel`, `isSmallN`, `nCaption`, `signedR`.
- V255-5: `ui/chart/r-basis.ts` exports `RBasis`, `rBasis`, `rAt`, `rLabel`, `levelsWithBasis`, `workingStopTag`, `planStripText`; `planLineSpecs(levels, palette, basis = null, rOnPlot = true)`; `PlanLines.render(levels, palette, from, to, basis = null, rOnPlot = true)` (two optional trailing parameters, so V255-9 passes the basis through the existing class).
- V255-6: `ui/chart/fill-markers.ts` exports `FillKind`, `FillMarker`, `fillMarkers`, `barTimeFor`, `stackLabels`; `MarkerSpec.text?`, `textVisible?`, `labelOffsetPx?`; `ui/attention/attention.ts` exports `STOPPED_REASONS`.
- V255-7: `ui/chart/excursion-boxes.ts` exports `ExcursionBox`, `excursionBoxes`, `excursionPrices`; `ui/chart/r-ruler.ts` exports `RulerTick`, `RulerGeometry`, `rulerGeometry`, `RRuler` (`sb-r-ruler`); `BoxSpec.dash?: readonly number[]` (dashed outline, added here for the dashed boxes).

Shared test fixture idiom (v253's `attention.spec.ts` pattern): a partial
row cast to the full type, so a spec names only the fields it reads:

```ts
const row = (o: Partial<TradeRow> = {}) => ({ id: 'p1', origin: 'plan', status: 'ACTIVE', ticker: 'AAPL',
  direction: 'bullish', entry: 100, stop_loss: 96, risk_stop: 96, leg_index: 0, leg_total: 1, ...o }) as TradeRow;
```

# Phase 3 — Frontend data and R geometry

### Task V255-4: Frontend models, API, store panels, aggregate captions

**Model:** sonnet — typed mirrors of two fixed payloads, one store pattern copied from `equityCurve`, and a pure caption module; the only judgement is fixing the existing store specs that now see two more Overview requests.

**Files:**
- Modify: `frontend/src/app/api/models.ts` (`JournalEntry`, new types after `AnalyticsEquityCurve`)
- Modify: `frontend/src/app/api/api-client.ts` (two methods after `analyticsEquityCurve`, import list)
- Modify: `frontend/src/app/api/api-client.spec.ts`
- Modify: `frontend/src/app/stores/analytics.store.ts` (state, initial state, `PanelKey`, `loadOverview`, `resolveOverview`, `reload`)
- Modify: `frontend/src/app/stores/analytics.store.spec.ts` (`respondOverview`, every test that settles the Overview requests one by one)
- Modify: `frontend/src/app/stores/analytics.snapshot.spec.ts` (only where its `backend.verify()` now sees the two new requests)
- Create: `frontend/src/app/ui/chart/aggregate-caption.ts`
- Create: `frontend/src/app/ui/chart/aggregate-caption.spec.ts`

**Interfaces:**
- Consumes: V255-3/V255-3b payloads `GET /api/v1/analytics/r-histogram` and `GET /api/v1/analytics/daily-r` (shapes mirrored verbatim by the Step 3 types; both take the equity-curve scope query); V255-1's journal keys `mfe_price`, `mae_price`.
- Produces (consumed by V255-7, V255-15..V255-18): the five types and two `JournalEntry` fields in Step 3; `ApiClient.analyticsRHistogram(scope?)`, `analyticsDailyR(scope?)` (Step 3); store state `rHistogram`, `rHistogramError`, `dailyR`, `dailyRError` and `PanelKey` members `'rHistogram' | 'dailyR'` (Step 5); `aggregate-caption.ts` exports `SMALL_N`, `R_BASIS_LABEL`, `EMPTY_SCOPE_TEXT`, `WEAK_LEDGER_NOTE`, `ledgerLabel(l)`, `isSmallN(n)`, `nCaption(n)`, `signedR(r, digits = 2)` (Step 7).

- [ ] **Step 1: Dependency markers (stop with `BLOCKED` on a miss)**

```bash
check() { git grep -q -F "$2" -- "$1" && echo "OK      $1 :: $2" || echo "MISSING $1 :: $2"; }
check swingbot/core/analytics/mfe_mae.py "def excursion_prices"               # V255-1
check swingbot/admin/api_v1/analytics.py "/analytics/r-histogram"             # V255-3b
check swingbot/admin/api_v1/analytics.py "/analytics/daily-r"                 # V255-3b
check frontend/src/app/ui/testing/component-css.ts "componentCss"             # v252 V252-5
check frontend/src/app/ui/attention/attention.ts "export function isGapStop"  # v253 V253-11 (V255-6)
check frontend/src/app/api/models.ts "close_reason?: string | null"           # v253 V253-2 (V255-6)
git grep -n "analyticsRHistogram" -- frontend/src/app || echo "analyticsRHistogram: not in frontend yet"
```

Expected: every check line `OK`, then `analyticsRHistogram: not in frontend yet`. A `MISSING` line: stop and report `BLOCKED: marker missing: <line>`. `analyticsRHistogram` already present: a previous run got further; read `git log --oneline -5` and resume at the first step whose test still fails.

- [ ] **Step 2: Write the failing API test**

Append inside `describe('ApiClient — scope and analytics', …)` in `frontend/src/app/api/api-client.spec.ts`:

```ts
  it('r-histogram and daily-r are GETs carrying the book scope (v255)', () => {
    api.analyticsRHistogram({ ledger: 'both', strategy: 'RSI', to: null }).subscribe();
    const hist = http.expectOne((r) => r.url.endsWith('/analytics/r-histogram'));
    expect(hist.request.method).toBe('GET');
    expect(hist.request.params.get('ledger')).toBe('both');
    expect(hist.request.params.get('strategy')).toBe('RSI');
    expect(hist.request.params.has('to')).toBe(false);
    hist.flush({ bins: [], mean_r: null, median_r: null, mean_r_ex_top: null, skipped_n: 0, as_of: null,
                 scope: { from: null, to: null, ledger: 'both', strategy: 'RSI', horizon: null, direction: null }, n: 0 });

    api.analyticsDailyR({ from: '2026-08-01', direction: 'bearish' }).subscribe();
    const daily = http.expectOne((r) => r.url.endsWith('/analytics/daily-r'));
    expect(daily.request.method).toBe('GET');
    expect(daily.request.params.get('from')).toBe('2026-08-01');
    expect(daily.request.params.get('direction')).toBe('bearish');
    daily.flush({ days: [], closing_days: 0, skipped_n: 0, as_of: null,
                  scope: { from: '2026-08-01', to: null, ledger: 'main', strategy: null, horizon: null, direction: 'bearish' }, n: 0 });
  });

  it('r-histogram without a scope sends no parameters (the server defaults to the main ledger)', () => {
    api.analyticsRHistogram().subscribe();
    expect(http.expectOne((r) => r.url.endsWith('/analytics/r-histogram')).request.params.keys()).toEqual([]);
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/api/api-client.spec.ts`
Expected: FAIL — compile error, `analyticsRHistogram` does not exist on `ApiClient`.

- [ ] **Step 3: Models and API methods**

In `frontend/src/app/api/models.ts`, inside `JournalEntry` directly after `excursion_source?: string | null;`:

```ts
  /** v255 -- the prices behind `mfe_r`/`mae_r`, computed by the server from
   *  the same entry and stop (mfe_mae.excursion_prices) so a chart box can
   *  never be mis-scaled in the browser. Null whenever the R is null; absent
   *  on a server older than v255 (every stored row is backfilled by v255_001). */
  mfe_price?: number | null;
  mae_price?: number | null;
```

Directly after `interface AnalyticsEquityCurve { … }`:

```ts
/** v255 -- one bin of `GET /analytics/r-histogram`: half-open [lo, hi) in R.
 *  `lo` null is the open bin below −2R, `hi` null the open bin at +4R and
 *  above. Fourteen bins whenever `n > 0`, none when the scope is empty. */
export interface RHistogramBin { lo: number | null; hi: number | null; n: number; }

/** v255 -- realised R of the scope's closed trades. `n` counts trades with a
 *  computable R (the bins sum to it); `skipped_n` the closed trades without
 *  one, never folded in as 0R. `mean_r_ex_top` drops the single best trade;
 *  null below two trades. */
export interface AnalyticsRHistogram extends Scoped {
  bins: RHistogramBin[];
  mean_r: number | null;
  median_r: number | null;
  mean_r_ex_top: number | null;
  skipped_n: number;
  as_of: string | null;
}

export interface DailyRTrade { trade_id: string; ticker: string; strategy: string; r: number; }

/** One close day (UTC, `pnl_calendar.day_of`): summed trade R and its trades. */
export interface DailyRDay { date: string; r: number; n: number; trades: DailyRTrade[]; }

/** v255 -- `GET /analytics/daily-r`, days ascending. `closing_days` drives
 *  the heatmap's colour-cap rule (P95 only at 20 days or more). */
export interface AnalyticsDailyR extends Scoped {
  days: DailyRDay[];
  closing_days: number;
  skipped_n: number;
  as_of: string | null;
}
```

In `frontend/src/app/api/api-client.ts`, add `AnalyticsDailyR` and `AnalyticsRHistogram` to the `./models` import list (alphabetical), then directly after `analyticsEquityCurve(…)`:

```ts
  /** v255 -- realised R in 0.5R bins with mean, median and the mean without
   *  the best trade, over the same scope as the equity curve. R only: the
   *  server does no currency conversion here. */
  analyticsRHistogram(scope?: Partial<BookScope> | null): Observable<AnalyticsRHistogram> {
    return this.http.get<AnalyticsRHistogram>(
      `${this.base}/analytics/r-histogram`, { params: scopeParams(scope) });
  }

  /** v255 -- realised R summed by close day, each day with its trades. */
  analyticsDailyR(scope?: Partial<BookScope> | null): Observable<AnalyticsDailyR> {
    return this.http.get<AnalyticsDailyR>(
      `${this.base}/analytics/daily-r`, { params: scopeParams(scope) });
  }
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/api/api-client.spec.ts`
Expected: PASS.

- [ ] **Step 4: Write the failing store tests**

In `frontend/src/app/stores/analytics.store.spec.ts`, add `AnalyticsDailyR, AnalyticsRHistogram` to the `../api/models` import, then next to `EQUITY_CURVE`:

```ts
  const R_HISTOGRAM: AnalyticsRHistogram = {
    bins: [{ lo: null, hi: -2, n: 0 }, { lo: 0.5, hi: 1, n: 1 }, { lo: -1, hi: -0.5, n: 1 }],
    mean_r: 0, median_r: 0, mean_r_ex_top: -0.75, skipped_n: 0, as_of: '2026-04-02', scope: SCOPE, n: 2,
  };
  const DAILY_R: AnalyticsDailyR = {
    days: [{ date: '2026-04-02', r: 1.5, n: 1, trades: [{ trade_id: 't1', ticker: 'AAPL', strategy: 'RSI', r: 1.5 }] }],
    closing_days: 1, skipped_n: 0, as_of: '2026-04-02', scope: SCOPE, n: 1,
  };
```

Replace `respondOverview` so it settles all five Overview payloads (keep its doc comment, change "three" to "five"):

```ts
  const respondOverview = (body: Partial<AnalyticsPerformance> = {}) => {
    backend.expectOne((req) => req.url === '/api/v1/analytics/performance').flush({ ...PERFORMANCE, ...body });
    backend.expectOne((req) => req.url === '/api/v1/analytics/equity-curve').flush(EQUITY_CURVE);
    backend.expectOne((req) => req.url === '/api/v1/analytics/variance-band').flush(VARIANCE_BAND);
    backend.expectOne((req) => req.url === '/api/v1/analytics/r-histogram').flush(R_HISTOGRAM);
    backend.expectOne((req) => req.url === '/api/v1/analytics/daily-r').flush(DAILY_R);
  };
```

Add, after the test `'retries exactly one panel'`:

```ts
  it('loads the R histogram and daily R with the Overview (v255)', () => {
    tick();
    respondOverview();
    expect(store.rHistogram()?.n).toBe(2);
    expect(store.dailyR()?.closing_days).toBe(1);
    expect(store.rHistogramError()).toBeNull();
    expect(store.dailyRError()).toBeNull();
  });

  it('sends the one book scope to both new panels (v255)', () => {
    tick();
    respondOverview();
    store.setScope({ ledger: 'both', strategy: 'MACD' });
    tick();
    for (const url of ['/api/v1/analytics/r-histogram', '/api/v1/analytics/daily-r']) {
      const req = backend.expectOne((r) => r.url === url);
      expect(req.request.params.get('ledger')).toBe('both');
      expect(req.request.params.get('strategy')).toBe('MACD');
    }
    backend.match(() => true).forEach((r) => r.flush({}));
  });

  it('a failed R histogram keeps daily R and the curve (v255, v94 H4)', () => {
    tick();
    backend.expectOne((req) => req.url === '/api/v1/analytics/performance').flush(PERFORMANCE);
    backend.expectOne((req) => req.url === '/api/v1/analytics/equity-curve').flush(EQUITY_CURVE);
    backend.expectOne((req) => req.url === '/api/v1/analytics/variance-band').flush(VARIANCE_BAND);
    backend.expectOne((req) => req.url === '/api/v1/analytics/r-histogram')
      .flush({ message: 'boom' }, { status: 500, statusText: 'Server Error' });
    backend.expectOne((req) => req.url === '/api/v1/analytics/daily-r').flush(DAILY_R);
    expect(store.rHistogramError()).not.toBeNull();
    expect(store.rHistogram()).toBeNull();
    expect(store.dailyR()?.days).toHaveLength(1);
    expect(store.equityCurveError()).toBeNull();
  });

  it('retries exactly the R histogram, then exactly daily R (v255)', () => {
    tick();
    respondOverview();
    store.reload('rHistogram');
    backend.expectOne((req) => req.url === '/api/v1/analytics/r-histogram').flush(R_HISTOGRAM);
    backend.verify();
    store.reload('dailyR');
    backend.expectOne((req) => req.url === '/api/v1/analytics/daily-r').flush(DAILY_R);
    backend.verify();
  });

  it('an empty scope is an answer, not an error (v255)', () => {
    tick();
    respondOverview();
    store.reload('rHistogram');
    backend.expectOne((req) => req.url === '/api/v1/analytics/r-histogram')
      .flush({ ...R_HISTOGRAM, bins: [], n: 0, mean_r: null, median_r: null, mean_r_ex_top: null, as_of: null });
    expect(store.rHistogram()?.bins).toEqual([]);
    expect(store.rHistogramError()).toBeNull();
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/analytics.store.spec.ts`
Expected: FAIL — compile errors: `rHistogram` does not exist on the store, `'rHistogram'` not assignable to `PanelKey`.

- [ ] **Step 5: Store panels**

In `frontend/src/app/stores/analytics.store.ts`:

1. Add `AnalyticsDailyR, AnalyticsRHistogram` to the `../api/models` import.
2. `PanelKey`: append `| 'rHistogram' | 'dailyR'` to the last line of the union.
3. In the state interface, directly after the `equityCurve` line:
   ```ts
     /** v255 -- the Overview's R distribution and daily-R heatmap, each its own
      *  payload and error (spec v94 H4). */
     rHistogram: AnalyticsRHistogram | null;   rHistogramError: string | null;
     dailyR: AnalyticsDailyR | null;           dailyRError: string | null;
   ```
4. In the initial state, after `equityCurve: null, equityCurveError: null,`:
   ```ts
         rHistogram: null, rHistogramError: null,
         dailyR: null, dailyRError: null,
   ```
5. Add one helper beside `loadOverrideFidelity` and call it from both Overview loaders:
   ```ts
       /** v255 -- the two Overview panels added by the R views, same scope. */
       const loadRViews = (): void => {
         fetchPanel(api.analyticsRHistogram(s()), 'rHistogram', 'rHistogramError');
         fetchPanel(api.analyticsDailyR(s()), 'dailyR', 'dailyRError');
       };
   ```
   - `loadOverview`: append `loadRViews();` after the variance-band line.
   - `resolveOverview`: append `loadRViews();` inside its `rest` callback, after the variance-band line.
6. In `reload`'s `one` record, after the `equityCurve` entry:
   ```ts
             rHistogram: () => fetchPanel(api.analyticsRHistogram(s()), 'rHistogram', 'rHistogramError'),
             dailyR: () => fetchPanel(api.analyticsDailyR(s()), 'dailyR', 'dailyRError'),
   ```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/analytics.store.spec.ts --include src/app/stores/analytics.snapshot.spec.ts`

Expected: the five new tests PASS. Older tests that settle the Overview requests one at a time and then call `backend.verify()` now fail on two open requests (r-histogram, daily-r). Fix each such test by settling the two new requests the way that test settles its neighbours, for example `backend.match((r) => r.url === '/api/v1/analytics/r-histogram').forEach((q) => q.flush(R_HISTOGRAM));` and the same for `daily-r` with `DAILY_R`. In `analytics.snapshot.spec.ts`, declare the two constants locally with the same values. Never weaken a `verify()` and never delete an assertion. Re-run until both files are green.

- [ ] **Step 6: Write the failing caption test**

Create `frontend/src/app/ui/chart/aggregate-caption.spec.ts`:

```ts
import { describe, expect, it } from 'vitest';

import {
  EMPTY_SCOPE_TEXT, R_BASIS_LABEL, SMALL_N, WEAK_LEDGER_NOTE,
  isSmallN, ledgerLabel, nCaption, signedR,
} from './aggregate-caption';

/* v255 spec §2.4 / D4: every aggregate names its N, its ledger and its basis,
 * and below 30 trades says it is too few to judge. One module so the three
 * overview charts cannot word it three ways. */

describe('aggregate captions (v255 §2.4)', () => {
  it('pins the copy the spec and the partner ruled on', () => {
    expect(R_BASIS_LABEL).toBe('realised, before tax; gross of fees');
    expect(EMPTY_SCOPE_TEXT).toBe('No closed trades in this scope. Widen the dates or ledger.');
    expect(WEAK_LEDGER_NOTE).toBe('includes weak-ledger trades (unvalidated)');
    expect(SMALL_N).toBe(30);
  });

  it('names each ledger scope', () => {
    expect(ledgerLabel('main')).toBe('main ledger');
    expect(ledgerLabel('weak')).toBe('weak ledger');
    expect(ledgerLabel('both')).toBe('main + weak ledgers');
  });

  it('calls N below 30 small, 30 and above not', () => {
    expect(isSmallN(0)).toBe(true);
    expect(isSmallN(29)).toBe(true);
    expect(isSmallN(30)).toBe(false);
    expect(isSmallN(782)).toBe(false);
  });

  it('says too few to judge only for a non-empty small N', () => {
    expect(nCaption(12)).toBe('N=12, too few trades to judge');
    expect(nCaption(30)).toBe('N=30');
    expect(nCaption(1234)).toBe('N=1,234');
    expect(nCaption(0)).toBe('N=0');
  });

  it('signs R with a true minus, and a dash for no value', () => {
    expect(signedR(0.214)).toBe('+0.21R');
    expect(signedR(-0.1)).toBe('−0.10R');
    expect(signedR(-0.1)).not.toContain('-');
    expect(signedR(0)).toBe('0.00R');
    expect(signedR(-0.001)).toBe('0.00R');
    expect(signedR(4.1, 1)).toBe('+4.1R');
    expect(signedR(null)).toBe('—');
    expect(signedR(Number.NaN)).toBe('—');
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/aggregate-caption.spec.ts`
Expected: FAIL — cannot resolve `./aggregate-caption`.

- [ ] **Step 7: Caption module**

Create `frontend/src/app/ui/chart/aggregate-caption.ts`:

```ts
import { LedgerScope } from '../../api/models';

/**
 * v255 §2.4 / D4 -- the words every Overview aggregate carries: its N, the
 * ledger it reads and the basis of its R. The equity header (V255-15), the
 * R distribution (V255-16) and the daily-R heatmap (V255-17) all read them
 * from here, so no chart can word N or fees its own way.
 *
 * The basis is gross of fees because `r_realized` is `metrics.r_multiple`,
 * which applies none (partner ruling 2026-11-29; V255-1 recorded the check).
 * Small N follows the variance-band panel: below 30 the bars still draw, the
 * markers grey out and the header says so.
 */

export const SMALL_N = 30;
export const R_BASIS_LABEL = 'realised, before tax; gross of fees';
export const EMPTY_SCOPE_TEXT = 'No closed trades in this scope. Widen the dates or ledger.';
export const WEAK_LEDGER_NOTE = 'includes weak-ledger trades (unvalidated)';

const LEDGER_LABELS: Readonly<Record<LedgerScope, string>> = {
  main: 'main ledger',
  weak: 'weak ledger',
  both: 'main + weak ledgers',
};

export function ledgerLabel(l: LedgerScope): string {
  return LEDGER_LABELS[l];
}

/** Zero counts as small; callers show the empty state before asking. */
export function isSmallN(n: number): boolean {
  return n < SMALL_N;
}

export function nCaption(n: number): string {
  const count = `N=${n.toLocaleString('en-US')}`;
  return n > 0 && isSmallN(n) ? `${count}, too few trades to judge` : count;
}

/** `+0.21R` / `−0.10R` (U+2212) / `0.00R`; `—` when there is no value. A
 *  value that rounds to zero takes no sign. */
export function signedR(r: number | null, digits = 2): string {
  if (r === null || !Number.isFinite(r)) return '—';
  const text = Math.abs(r).toFixed(digits);
  if (Number(text) === 0) return `${text}R`;
  return `${r < 0 ? '−' : '+'}${text}R`;
}
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/aggregate-caption.spec.ts --include src/app/api/api-client.spec.ts --include src/app/stores/analytics.store.spec.ts --include src/app/stores/analytics.snapshot.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 8: Commit (two scoped commits)**

```bash
git add frontend/src/app/api/models.ts frontend/src/app/api/api-client.ts frontend/src/app/api/api-client.spec.ts \
  frontend/src/app/stores/analytics.store.ts frontend/src/app/stores/analytics.store.spec.ts \
  frontend/src/app/stores/analytics.snapshot.spec.ts
git commit -m "feat(ui): R-histogram and daily-R models, API and store panels (V255-4)"
git add frontend/src/app/ui/chart/aggregate-caption.ts frontend/src/app/ui/chart/aggregate-caption.spec.ts
git commit -m "feat(ui): shared N, ledger and basis captions for overview aggregates (V255-4)"
```

### Task V255-5: R basis, plan-tag R labels, working-stop line

**Model:** sonnet — pure arithmetic and string formatting with every rule fixed by D1 and the Global Constraints; one existing function gains two defaulted parameters.

**Files:**
- Create: `frontend/src/app/ui/chart/r-basis.ts`
- Create: `frontend/src/app/ui/chart/r-basis.spec.ts`
- Modify: `frontend/src/app/ui/chart/plan-lines.ts` (`planLineSpecs`, `PlanLines.render`)
- Modify: `frontend/src/app/ui/chart/plan-lines.spec.ts`

**Interfaces:**
- Consumes: `TradeRow.entry`, `risk_stop?` (original stop), `stop_loss` (working stop), `direction` (`'bullish' | 'bearish'`); `ChartLevels {entry, stop, target1, target2, working_stop}` from `/market/chart` (`levels.stop` is the trade record's `stop_loss`, Handoff 8).
- Produces (exact; V255-6..V255-9 and V255-13 consume):
  - `interface RBasis {entry: number; risk: number; dir: 1 | -1}`
  - `rBasis(row: Pick<TradeRow, 'entry' | 'risk_stop' | 'stop_loss' | 'direction'> | null): RBasis | null` — risk `|entry − (risk_stop ?? stop_loss)|`; null for no row, no entry, no stop, zero or non-finite risk.
  - `rAt(price: number, b: RBasis): number` — `(price − entry) × dir / risk`.
  - `rLabel(r: number, opts?: {fixed?: boolean}): string` — one decimal, U+2212 minus, sign always except zero; whole R drops `.0` unless `fixed` (`+2R` vs `+2.0R`); zero is `0R` (`0.0R` when fixed).
  - `levelsWithBasis(levels: ChartLevels, row: TradeRow | null): ChartLevels` — `stop` = `row.risk_stop ?? levels.stop ?? row.stop_loss`; `working_stop` = `levels.working_stop ?? row.stop_loss` when it differs from that stop, else null. No row → `levels` unchanged.
  - `workingStopTag(working: number | null, b: RBasis): {kind: 'BE' | 'TS'; r: number; text: string} | null` — `|r| < 0.05` is `BE` (`BE 0R`), else `TS` (`TS +0.5R`).
  - `planStripText(levels: ChartLevels, b: RBasis | null): string | null` — `E 142.10 0R · SL 137.80 −1R · TP1 150.40 +2R` (+ `TP2 …`, + `BE …`/`TS …`); without a basis the prices only; null when no level is drawable.
  - `planLineSpecs(levels, palette, basis: RBasis | null = null, rOnPlot = true): PlanLineSpec[]` — with a basis and `rOnPlot`, titles carry R (`Entry 0R`, `Stop −1R`, `Target 1 +2R`, working stop `BE 0R`/`TS +0.5R`); with `rOnPlot` false (phone, D5) the plain titles and `BE`/`TS`; with no basis today's titles exactly.
  - `PlanLines.render(levels, palette, from, to, basis: RBasis | null = null, rOnPlot = true): void` — passes both through to `planLineSpecs`.

Callers pass `levelsWithBasis(levels, row)` into `planLineSpecs`/`PlanLines.render`, so the stop line and the risk band sit at the original stop and a trailed stop is its own line (Review Focus 1). V255-9 does that wiring; this task only provides the functions.

- [ ] **Step 1: Write the failing `r-basis` test**

Create `frontend/src/app/ui/chart/r-basis.spec.ts`:

```ts
import { describe, expect, it } from 'vitest';

import { ChartLevels, TradeRow } from '../../api/models';
import { levelsWithBasis, planStripText, rAt, rBasis, rLabel, workingStopTag } from './r-basis';

/* v255 D1: the chart speaks R measured from the ORIGINAL stop the position
 * was sized against (`risk_stop`), falling back to `stop_loss` only when the
 * row has none. R from the working stop would read a break-even stop as 0R
 * risk and disagree with r_realized. */

const row = (o: Partial<TradeRow> = {}) => ({ id: 'p1', origin: 'plan', status: 'ACTIVE', ticker: 'AAPL',
  direction: 'bullish', entry: 100, stop_loss: 96, risk_stop: 96, leg_index: 0, leg_total: 1, ...o }) as TradeRow;
const LONG = { entry: 100, risk: 4, dir: 1 as const };
const SHORT = { entry: 100, risk: 5, dir: -1 as const };
const LEVELS: ChartLevels = { entry: 100, stop: 96, target1: 108, target2: 114, working_stop: null };

describe('rBasis', () => {
  it('measures risk from risk_stop, not the working stop', () => {
    expect(rBasis(row({ status: 'PARTIAL', risk_stop: 96, stop_loss: 100 }))).toEqual(LONG);
  });

  it('falls back to stop_loss when risk_stop is absent or null', () => {
    expect(rBasis(row({ risk_stop: undefined, stop_loss: 96 }))).toEqual(LONG);
    expect(rBasis(row({ risk_stop: null, stop_loss: 96 }))).toEqual(LONG);
  });

  it('is short when the row is bearish', () => {
    expect(rBasis(row({ direction: 'bearish', risk_stop: 105, stop_loss: 105 }))).toEqual(SHORT);
  });

  it('has no basis without a row, an entry, a stop, or with zero risk', () => {
    expect(rBasis(null)).toBeNull();
    expect(rBasis(row({ entry: null }))).toBeNull();
    expect(rBasis(row({ risk_stop: null, stop_loss: null }))).toBeNull();
    expect(rBasis(row({ risk_stop: 100, stop_loss: 100 }))).toBeNull();
    expect(rBasis(row({ risk_stop: Number.NaN, stop_loss: null }))).toBeNull();
  });
});

describe('rAt and rLabel', () => {
  it('reads R on both sides', () => {
    expect(rAt(96, LONG)).toBe(-1);
    expect(rAt(108, LONG)).toBe(2);
    expect(rAt(105, SHORT)).toBe(-1);
    expect(rAt(90, SHORT)).toBe(2);
  });

  it('drops a trailing .0 in plan tags and keeps it when fixed', () => {
    expect(rLabel(2)).toBe('+2R');
    expect(rLabel(2, { fixed: true })).toBe('+2.0R');
    expect(rLabel(-1)).toBe('−1R');
    expect(rLabel(0.5)).toBe('+0.5R');
    expect(rLabel(1.44)).toBe('+1.4R');
    expect(rLabel(-1.4, { fixed: true })).toBe('−1.4R');
  });

  it('gives zero no sign, including a value that rounds to zero', () => {
    expect(rLabel(0)).toBe('0R');
    expect(rLabel(-0.04)).toBe('0R');
    expect(rLabel(0.04, { fixed: true })).toBe('0.0R');
    expect(rLabel(-1)).not.toContain('-');
  });
});

describe('levelsWithBasis', () => {
  it('puts the stop at risk_stop and a break-even working stop on its own line', () => {
    const partial = row({ status: 'PARTIAL', risk_stop: 96, stop_loss: 100 });
    const fromChart: ChartLevels = { ...LEVELS, stop: 100, working_stop: 100 };
    expect(levelsWithBasis(fromChart, partial)).toEqual({ ...LEVELS, stop: 96, working_stop: 100 });
  });

  it('uses the row working stop when the chart payload has none', () => {
    const trailed = row({ status: 'PARTIAL', risk_stop: 96, stop_loss: 102 });
    expect(levelsWithBasis({ ...LEVELS, stop: 102 }, trailed).working_stop).toBe(102);
  });

  it('draws no working stop while it still equals the original stop', () => {
    expect(levelsWithBasis({ ...LEVELS, working_stop: 96 }, row()).working_stop).toBeNull();
  });

  it('falls back to levels.stop without risk_stop, and leaves levels alone without a row', () => {
    expect(levelsWithBasis(LEVELS, row({ risk_stop: undefined })).stop).toBe(96);
    expect(levelsWithBasis(LEVELS, null)).toBe(LEVELS);
  });
});

describe('workingStopTag', () => {
  it('names a stop at entry BE 0R and a trailed one TS with its R', () => {
    expect(workingStopTag(100, LONG)).toEqual({ kind: 'BE', r: 0, text: 'BE 0R' });
    expect(workingStopTag(102, LONG)).toEqual({ kind: 'TS', r: 0.5, text: 'TS +0.5R' });
    expect(workingStopTag(97.5, SHORT)).toEqual({ kind: 'TS', r: 0.5, text: 'TS +0.5R' });
    expect(workingStopTag(null, LONG)).toBeNull();
  });
});

describe('planStripText (phone, D5)', () => {
  it('lists each level with its price and R', () => {
    const levels: ChartLevels = { entry: 142.1, stop: 137.8, target1: 150.7, target2: null, working_stop: null };
    const b = { entry: 142.1, risk: 4.3, dir: 1 as const };
    expect(planStripText(levels, b)).toBe('E 142.10 0R · SL 137.80 −1R · TP1 150.70 +2R');
  });

  it('adds the working stop and drops R without a basis', () => {
    expect(planStripText({ ...LEVELS, working_stop: 100 }, LONG))
      .toBe('E 100.00 0R · SL 96.00 −1R · TP1 108.00 +2R · TP2 114.00 +3.5R · BE 100.00 0R');
    expect(planStripText(LEVELS, null)).toBe('E 100.00 · SL 96.00 · TP1 108.00 · TP2 114.00');
  });

  it('is null when no level can be drawn', () => {
    expect(planStripText({ entry: null, stop: null, target1: null, target2: null, working_stop: null }, null)).toBeNull();
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/r-basis.spec.ts`
Expected: FAIL — cannot resolve `./r-basis`.

- [ ] **Step 2: Implement `r-basis.ts`**

Create `frontend/src/app/ui/chart/r-basis.ts`:

```ts
import { ChartLevels, TradeRow } from '../../api/models';

/**
 * v255 D1 -- the R scale the trade chart speaks: measured from the ORIGINAL
 * stop the position was sized against (`risk_stop`), falling back to
 * `stop_loss` only when the row has none. `stop_loss` is the working stop
 * once a plan is PARTIAL; measuring from it would call a break-even stop
 * zero risk and disagree with `r_realized`. No stop, or zero risk, means no
 * R anywhere on the chart -- never a guessed one.
 */
export interface RBasis {
  entry: number;
  risk: number;
  /** +1 long, −1 short: one formula serves both sides. */
  dir: 1 | -1;
}

/** Below this a working stop is break-even: it would print as 0.0R anyway. */
const BE_TOLERANCE_R = 0.05;
const SAME_PRICE = 1e-9;

const finite = (x: number | null | undefined): x is number => typeof x === 'number' && Number.isFinite(x);

export function rBasis(
  row: Pick<TradeRow, 'entry' | 'risk_stop' | 'stop_loss' | 'direction'> | null,
): RBasis | null {
  if (!row || !finite(row.entry)) return null;
  const stop = finite(row.risk_stop) ? row.risk_stop : row.stop_loss;
  if (!finite(stop)) return null;
  const risk = Math.abs(row.entry - stop);
  if (!(risk > 0)) return null;
  return { entry: row.entry, risk, dir: row.direction === 'bearish' ? -1 : 1 };
}

export function rAt(price: number, b: RBasis): number {
  return ((price - b.entry) * b.dir) / b.risk;
}

/** `+2R` in a plan tag, `+2.0R` in a fill label (`fixed`); U+2212 minus;
 *  zero (after rounding to one decimal) takes no sign. */
export function rLabel(r: number, opts: { fixed?: boolean } = {}): string {
  const rounded = Math.round(r * 10) / 10;
  if (rounded === 0) return opts.fixed ? '0.0R' : '0R';
  const magnitude = Math.abs(rounded);
  const text = opts.fixed || !Number.isInteger(magnitude) ? magnitude.toFixed(1) : String(magnitude);
  return `${rounded < 0 ? '−' : '+'}${text}R`;
}

/** The chart's levels re-based for D1: the stop line at the original stop,
 *  and the trailed stop (from the chart payload, else the row's working
 *  `stop_loss`) as its own line whenever it has moved. */
export function levelsWithBasis(levels: ChartLevels, row: TradeRow | null): ChartLevels {
  if (!row) return levels;
  const original = [row.risk_stop, levels.stop, row.stop_loss].find(finite) ?? null;
  const trailed = finite(levels.working_stop) ? levels.working_stop : finite(row.stop_loss) ? row.stop_loss : null;
  const moved = trailed !== null && original !== null && Math.abs(trailed - original) > SAME_PRICE;
  return { ...levels, stop: original, working_stop: moved ? trailed : null };
}

export function workingStopTag(
  working: number | null,
  b: RBasis,
): { kind: 'BE' | 'TS'; r: number; text: string } | null {
  if (!finite(working)) return null;
  const r = rAt(working, b);
  if (Math.abs(r) < BE_TOLERANCE_R) return { kind: 'BE', r: 0, text: 'BE 0R' };
  return { kind: 'TS', r, text: `TS ${rLabel(r)}` };
}

/** D5: on a phone the R labels leave the plot and live in the info strip. */
export function planStripText(levels: ChartLevels, b: RBasis | null): string | null {
  const ws = b ? workingStopTag(levels.working_stop, b) : null;
  const entries: [string, number | null][] = [
    ['E', levels.entry], ['SL', levels.stop], ['TP1', levels.target1], ['TP2', levels.target2],
    [ws?.kind ?? 'WS', levels.working_stop],
  ];
  const parts = entries
    .filter((e): e is [string, number] => finite(e[1]))
    .map(([key, price]) => (b ? `${key} ${price.toFixed(2)} ${rLabel(rAt(price, b))}` : `${key} ${price.toFixed(2)}`));
  return parts.length ? parts.join(' · ') : null;
}
```

Note the `BE` part prints `rLabel(0)` = `0R` because `workingStopTag` already snapped `|r| < 0.05` to break-even and `rLabel` rounds the same way.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/r-basis.spec.ts`
Expected: PASS.

- [ ] **Step 3: Write the failing plan-line tests**

In `frontend/src/app/ui/chart/plan-lines.spec.ts`, add `TradeRow` to the `../../api/models` import and `import { RBasis, levelsWithBasis, rBasis } from './r-basis';`, then append:

```ts
describe('plan tags in R (v255 §1.1, D1)', () => {
  const BASIS: RBasis = { entry: 100, risk: 10, dir: 1 };
  const titlesWith = (levels: ChartLevels, basis: RBasis | null, rOnPlot = true) =>
    planLineSpecs(levels, PALETTE, basis, rOnPlot).map((s) => s.title);

  it('labels every tag with its R from the original stop', () => {
    expect(titlesWith(FULL, BASIS)).toEqual(['Entry 0R', 'Stop −1R', 'Target 1 +2R', 'Target 2 +4R', 'TS +0.4R']);
  });

  it('draws a break-even working stop as its own BE 0R line', () => {
    const partial = { id: 'p1', status: 'PARTIAL', direction: 'bullish', entry: 100, risk_stop: 90,
                      stop_loss: 100 } as TradeRow;
    const fromChart: ChartLevels = { entry: 100, stop: 100, target1: 120, target2: null, working_stop: 100 };
    const specs = planLineSpecs(levelsWithBasis(fromChart, partial), PALETTE, rBasis(partial));
    expect(specs.find((s) => s.title === 'Stop −1R')?.price).toBe(90);
    expect(specs.find((s) => s.title === 'BE 0R')?.price).toBe(100);
    expect(specs.filter((s) => s.price === 100).map((s) => s.title)).toEqual(['Entry 0R', 'BE 0R']);
  });

  it('reads a short trade on the same scale', () => {
    const short: ChartLevels = { entry: 100, stop: 110, target1: 80, target2: null, working_stop: null };
    expect(titlesWith(short, { entry: 100, risk: 10, dir: -1 })).toEqual(['Entry 0R', 'Stop −1R', 'Target 1 +2R']);
  });

  it('keeps today’s titles exactly without a basis (no stop, no R anywhere)', () => {
    expect(titlesWith(FULL, null)).toEqual(['Entry', 'Stop', 'Target 1', 'Target 2', 'Working stop']);
  });

  it('keeps the price tags but no R on a phone (D5)', () => {
    expect(titlesWith(FULL, BASIS, false)).toEqual(['Entry', 'Stop', 'Target 1', 'Target 2', 'TS']);
    expect(planLineSpecs(FULL, PALETTE, BASIS, false).every((s) => s.axisLabelVisible)).toBe(true);
  });

  it('PlanLines.render passes the basis through to the axis tags', () => {
    const series = fakeSeries();
    new PlanLines(series as never).render(FULL, PALETTE, SPAN.from, SPAN.to, BASIS);
    expect((series.lines[0] as { options: { title: string } }).options.title).toBe('Entry 0R');
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/plan-lines.spec.ts`
Expected: FAIL — `planLineSpecs` expects 2 arguments (compile error).

- [ ] **Step 4: Thread the basis through `plan-lines.ts`**

In `frontend/src/app/ui/chart/plan-lines.ts`, add `import { RBasis, rAt, rLabel, workingStopTag } from './r-basis';` and replace `planLineSpecs` with (doc comment kept, one paragraph added):

```ts
/**
 * …existing paragraphs…
 *
 * v255 §1.1: with a basis, each tag carries its R from the ORIGINAL stop
 * (`Entry 0R`, `Stop −1R`, `Target 1 +2R`) and a moved working stop is named
 * for what it is (`BE 0R`, `TS +0.5R`), never relabelled −1R. `rOnPlot`
 * false is the phone (D5): the price tags stay, the R moves to the strip.
 */
export function planLineSpecs(
  levels: ChartLevels,
  palette: ChartPalette,
  basis: RBasis | null = null,
  rOnPlot = true,
): PlanLineSpec[] {
  const withR = (title: string, price: number | null): string =>
    basis && rOnPlot && price !== null && Number.isFinite(price) ? `${title} ${rLabel(rAt(price, basis))}` : title;
  const ws = basis ? workingStopTag(levels.working_stop, basis) : null;
  const wsTitle = ws === null ? 'Working stop' : rOnPlot ? ws.text : ws.kind;
  const definitions: [number | null, string, string, LineStyle][] = [
    [levels.entry, withR('Entry', levels.entry), palette.accent, LineStyle.Solid],
    [levels.stop, withR('Stop', levels.stop), palette.down, LineStyle.Dashed],
    [levels.target1, withR('Target 1', levels.target1), palette.up, LineStyle.Dashed],
    [levels.target2, withR('Target 2', levels.target2), palette.up, LineStyle.Dashed],
    // Dotted, because it is the one level that is provisional: it moves on
    // every breakeven and trail step while the position is open.
    [levels.working_stop, wsTitle, palette.warn, LineStyle.Dotted],
  ];

  return definitions
    .filter(([price]) => price !== null && Number.isFinite(price))
    .map(([price, title, color, lineStyle]) => ({
      price: price as number,
      title,
      color,
      lineStyle,
      lineWidth: 1,
      axisLabelVisible: true,
    }));
}
```

And `PlanLines.render`:

```ts
  render(
    levels: ChartLevels | null,
    palette: ChartPalette,
    from: Time,
    to: Time,
    basis: RBasis | null = null,
    rOnPlot = true,
  ): void {
    this.detach();
    // `null` is a chart with no plan at all -- a watchlist ticker rather than
    // a position. Distinct from a plan whose individual levels are null,
    // which `planLineSpecs` already drops one by one.
    if (!levels) return;
    for (const spec of planLineSpecs(levels, palette, basis, rOnPlot)) {
      this.lines.push(this.series.createPriceLine(spec));
    }
    for (const spec of planBands(levels, palette, from, to)) {
      const band = new BoxPrimitive(spec);
      this.series.attachPrimitive(band);
      this.bands.push(band);
    }
  }
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/plan-lines.spec.ts --include src/app/ui/chart/r-basis.spec.ts --include src/app/ui/chart/trade-chart.spec.ts`
Expected: PASS, 0 failed (`trade-chart.spec.ts` unchanged: its two-argument calls keep today's titles).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/ui/chart/r-basis.ts frontend/src/app/ui/chart/r-basis.spec.ts
git commit -m "feat(ui): R basis from the original stop, R labels and the plan strip (V255-5)"
git add frontend/src/app/ui/chart/plan-lines.ts frontend/src/app/ui/chart/plan-lines.spec.ts
git commit -m "feat(ui): plan tags carry R; a moved working stop is its own BE/TS line (V255-5)"
```

### Task V255-6: Fill markers with text and label stacking

**Model:** sonnet — pure functions with every label fixed by spec §1.2, plus an additive text pass in a canvas primitive.

**Files:**
- Create: `frontend/src/app/ui/chart/fill-markers.ts`
- Create: `frontend/src/app/ui/chart/fill-markers.spec.ts`
- Modify: `frontend/src/app/ui/chart/primitives/marker-primitive.ts` (`MarkerSpec`, `MarkerRenderer.draw`)
- Create: `frontend/src/app/ui/chart/primitives/marker-primitive.spec.ts` (none on main; the ledger's "M" is a create)
- Modify (created by V253-11): `frontend/src/app/ui/attention/attention.ts` (add `export` to `STOPPED_REASONS` only, if V253-11 left it private)

**Interfaces:**
- Consumes: V255-5 `RBasis`, `rAt`, `rLabel`; V253-11 `isGapStop(row)` and `STOPPED_REASONS` (`attention.ts`); V253-2 `TradeRow.close_reason?`; `ChartBar` (`t` in epoch seconds).
- Produces (exact shapes in Step 3 and Step 5; V255-7 and V255-9 consume): `FillKind`, `FillMarker` (`above` true = label above the bar), `fillMarkers(row, basis, bars, partialAt): FillMarker[]` (entry, TP1, exit, each only when its price, time and in-frame bar are known), `barTimeFor(iso, bars): UTCTimestamp | null` (last bar with `t ≤ instant`; null before the first bar, more than three bar-spacings past the last, unparseable, or no bars), `stackLabels(ys, gapPx): number[]` (pushes labels down until each pair is `gapPx` apart, input order kept), `MarkerSpec.text?`, `textVisible?` (default true; false on a phone, D5), `labelOffsetPx?` (CSS px to the label centre, default `-14`, above).

Label rules (spec §1.2, Global Constraints): entry `BUY 142.10` / `SELL 142.10`; TP1 `TP1 ½ +2.0R` from `banked_r` (the leg's own R, never `rAt(banked_exit_price)`), fraction `½` at 0.5 and `NN%` otherwise; exit is `GAP` when `close_reason` is `gap_through_stop`/`open_through_stop` or `isGapStop(row)`, `STOP` when `close_reason` is in `STOPPED_REASONS`, else `EXIT`; its R is the runner leg's `rAt(runner_exit_price ?? exit_price)`, fixed decimals for `EXIT` (`EXIT +1.1R`), plan-tag form for `STOP`/`GAP` (`STOP −1R`, `GAP −1.4R`, as spec §1.2 writes them); a trade that banked TP1 appends ` · trade <r_multiple, fixed>`. No basis → no R anywhere (`BUY …`, `TP1 ½`, `EXIT`). TP1 time: `partialAt`'s bar, else the first bar after the entry bar whose range contains `banked_exit_price` (Handoff 8).

- [ ] **Step 1: Export `STOPPED_REASONS`**

```bash
git grep -n "STOPPED_REASONS" -- frontend/src/app/ui/attention/attention.ts
```

A private `const STOPPED_REASONS` gets `export` (nothing else in the file changes); already exported, skip this step.

- [ ] **Step 2: Write the failing fill-marker test**

Create `frontend/src/app/ui/chart/fill-markers.spec.ts`:

```ts
import { describe, expect, it } from 'vitest';

import { ChartBar, TradeRow } from '../../api/models';
import { STOPPED_REASONS } from '../attention/attention';
import { barTimeFor, fillMarkers, stackLabels } from './fill-markers';
import { RBasis } from './r-basis';

/* v255 §1.2: fills carry text; TP1 is the leg's own R, a stop filled beyond its level reads GAP. */

const DAY = 86_400;
const T0 = 1_767_225_600; // 2026-01-01T00:00:00Z
const bar = (i: number, l = 99, h = 101): ChartBar => ({ t: T0 + i * DAY, o: 100, h, l, c: 100, v: 1 });
const BARS: ChartBar[] = Array.from({ length: 10 }, (_, i) => bar(i));
const at = (i: number) => T0 + i * DAY;
const LONG: RBasis = { entry: 100, risk: 4, dir: 1 };

const row = (o: Partial<TradeRow> = {}) => ({ id: 'p1', origin: 'plan', status: 'ACTIVE', ticker: 'AAPL',
  direction: 'bullish', entry: 100, stop_loss: 96, risk_stop: 96, leg_index: 0, leg_total: 1,
  opened_at: '2026-01-02T15:00:00Z', closed_at: null, exit_price: null, r_multiple: null,
  banked_exit_price: null, banked_r: null, banked_fraction: null, close_reason: null, ...o }) as TradeRow;
const scaled = (o: Partial<TradeRow> = {}) => row({ status: 'CLOSED', banked_exit_price: 108, banked_r: 1.9,
  banked_fraction: 0.5, runner_exit_price: 104.4, exit_price: 104.4, r_multiple: 1.6, close_reason: 'manual',
  closed_at: '2026-01-08T16:00:00Z', ...o });
const texts = (markers: { text: string }[]) => markers.map((m) => m.text);

describe('fillMarkers (v255 §1.2)', () => {
  it('marks the entry with side and price, label below a long and above a short', () => {
    const [entry] = fillMarkers(row(), LONG, BARS, null);
    expect(entry).toEqual({ kind: 'entry', time: at(1), price: 100, text: 'BUY 100.00', tone: 'neutral', above: false });
    const short = fillMarkers(row({ direction: 'bearish', risk_stop: 104, stop_loss: 104 }),
                              { entry: 100, risk: 4, dir: -1 }, BARS, null)[0];
    expect(short.text).toBe('SELL 100.00');
    expect(short.above).toBe(true);
  });

  it('labels TP1 with banked_r, the leg’s own R, at the PARTIAL event’s bar', () => {
    const tp1 = fillMarkers(scaled(), LONG, BARS, '2026-01-05T14:00:00Z')[1];
    expect(tp1).toEqual({ kind: 'tp1', time: at(4), price: 108, text: 'TP1 ½ +1.9R', tone: 'up', above: true });
  });

  it('snaps TP1 to the first bar after entry that reached the banked price when no event time is known', () => {
    const bars = BARS.map((b, i) => (i === 3 || i === 6 ? bar(i, 99, 108.5) : b));
    expect(fillMarkers(scaled(), LONG, bars, null)[1].time).toBe(at(3));
  });

  it('writes a non-half fraction as a percentage', () => {
    expect(fillMarkers(scaled({ banked_fraction: 1 / 3 }), LONG, BARS, '2026-01-05T14:00:00Z')[1].text)
      .toBe('TP1 33% +1.9R');
  });

  it('labels the exit with the runner leg R plus the blended trade R', () => {
    const markers = fillMarkers(scaled(), LONG, BARS, '2026-01-05T14:00:00Z');
    expect(texts(markers)).toEqual(['BUY 100.00', 'TP1 ½ +1.9R', 'EXIT +1.1R · trade +1.6R']);
    expect(markers[2]).toMatchObject({ kind: 'exit', time: at(7), price: 104.4, tone: 'up', above: true });
  });

  it('reads a stop at its level STOP −1R, with no blended part on an unscaled trade', () => {
    const stopped = row({ status: 'CLOSED', exit_price: 96, r_multiple: -1, close_reason: 'loss', closed_at: '2026-01-06T15:00:00Z' });
    const exit = fillMarkers(stopped, LONG, BARS, null).at(-1)!;
    expect(exit.text).toBe('STOP −1R');
    expect(exit.tone).toBe('down');
    expect(STOPPED_REASONS.has('loss')).toBe(true);
  });

  it('reads a fill beyond the stop as GAP with its true R', () => {
    const gapped = row({ status: 'CLOSED', exit_price: 94.4, r_multiple: -1.4, close_reason: 'loss', closed_at: '2026-01-06T15:00:00Z' });
    expect(fillMarkers(gapped, LONG, BARS, null).at(-1)!.text).toBe('GAP −1.4R');
    const opened = row({ status: 'CLOSED', exit_price: 95.6, r_multiple: -1.1, close_reason: 'gap_through_stop', closed_at: '2026-01-06T15:00:00Z' });
    expect(fillMarkers(opened, LONG, BARS, null).at(-1)!.text).toBe('GAP −1.1R');
  });

  it('draws only the entry for an open trade, and nothing before a fill', () => {
    expect(texts(fillMarkers(row({ status: 'PARTIAL', stop_loss: 100 }), LONG, BARS, null))).toEqual(['BUY 100.00']);
    expect(fillMarkers(row({ status: 'PENDING', opened_at: null }), LONG, BARS, null)).toEqual([]);
  });

  it('prints no R anywhere without a basis', () => {
    expect(texts(fillMarkers(scaled(), null, BARS, '2026-01-05T14:00:00Z'))).toEqual(['BUY 100.00', 'TP1 ½', 'EXIT']);
  });

  it('skips a fill whose bar is outside the frame', () => {
    expect(fillMarkers(row({ opened_at: '2025-12-20T15:00:00Z' }), LONG, BARS, null)).toEqual([]);
  });
});

describe('barTimeFor', () => {
  it('finds the bar that contains the instant', () => {
    expect(barTimeFor('2026-01-03T20:00:00Z', BARS)).toBe(at(2));
    expect(barTimeFor('2026-01-10T15:00:00Z', BARS)).toBe(at(9));
  });

  it('is null before the frame, well after it, unparseable, or with no bars', () => {
    expect(barTimeFor('2025-12-31T23:00:00Z', BARS)).toBeNull();
    expect(barTimeFor('2026-01-20T15:00:00Z', BARS)).toBeNull();
    expect(barTimeFor('not a date', BARS)).toBeNull();
    expect(barTimeFor('2026-01-03T20:00:00Z', [])).toBeNull();
  });
});

describe('stackLabels', () => {
  it('pushes a crowded label down until the gap holds, keeping input order', () => {
    expect(stackLabels([100, 104, 200], 12)).toEqual([100, 112, 200]);
    expect(stackLabels([104, 100], 12)).toEqual([112, 100]);
    expect(stackLabels([50, 50, 50], 10)).toEqual([50, 60, 70]);
    expect(stackLabels([], 12)).toEqual([]);
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/fill-markers.spec.ts`
Expected: FAIL — cannot resolve `./fill-markers`.

- [ ] **Step 3: Implement `fill-markers.ts`**

Create `frontend/src/app/ui/chart/fill-markers.ts`:

```ts
import { UTCTimestamp } from 'lightweight-charts';

import { ChartBar, TradeRow } from '../../api/models';
import { STOPPED_REASONS, isGapStop } from '../attention/attention';
import { RBasis, rAt, rLabel } from './r-basis';

/**
 * v255 §1.2 -- the fills on the price pane, with text; pure. The exit shows
 * the runner leg's R plus the blended trade R, because "+1.1R" alone would
 * misreport a trade that banked +2R on half. No basis, no R (D1).
 */

export type FillKind = 'entry' | 'tp1' | 'exit';

export interface FillMarker {
  kind: FillKind;
  time: UTCTimestamp;
  price: number;
  text: string;
  tone: 'up' | 'down' | 'neutral';
  /** Label above the bar: a long's exits, a short's entry. */
  above: boolean;
}

const GAP_REASONS: ReadonlySet<string> = new Set(['gap_through_stop', 'open_through_stop']);
/** An instant this many bar-spacings past the last bar is outside the frame. */
const SLACK_BARS = 3;
const ZERO_R = 0.05;

const finite = (x: number | null | undefined): x is number => typeof x === 'number' && Number.isFinite(x);

function spacing(bars: readonly ChartBar[]): number {
  return bars.length > 1 ? (bars[bars.length - 1].t - bars[0].t) / (bars.length - 1) : 86_400;
}

export function barTimeFor(iso: string, bars: readonly ChartBar[]): UTCTimestamp | null {
  const ts = Date.parse(iso) / 1000;
  if (!Number.isFinite(ts) || bars.length === 0 || ts < bars[0].t) return null;
  if (ts > bars[bars.length - 1].t + SLACK_BARS * spacing(bars)) return null;
  let found = bars[0].t;
  for (const b of bars) {
    if (b.t > ts) break;
    found = b.t;
  }
  return found as UTCTimestamp;
}

export function stackLabels(ys: readonly number[], gapPx: number): number[] {
  const order = ys.map((y, i) => ({ y, i })).sort((a, b) => a.y - b.y || a.i - b.i);
  const out = new Array<number>(ys.length);
  let previous = Number.NEGATIVE_INFINITY;
  for (const { y, i } of order) {
    previous = Math.max(y, previous + gapPx);
    out[i] = previous;
  }
  return out;
}

const toneOf = (r: number | null): FillMarker['tone'] =>
  r === null || Math.abs(r) < ZERO_R ? 'neutral' : r > 0 ? 'up' : 'down';

const fractionText = (f: number | null): string =>
  f === null || Math.abs(f - 0.5) < 1e-6 ? '½' : `${Math.round(f * 100)}%`;

function entryMarker(row: TradeRow, bars: readonly ChartBar[], long: boolean): FillMarker | null {
  if (!finite(row.entry) || !row.opened_at) return null;
  const time = barTimeFor(row.opened_at, bars);
  if (time === null) return null;
  const text = `${long ? 'BUY' : 'SELL'} ${row.entry.toFixed(2)}`;
  return { kind: 'entry', time, price: row.entry, text, tone: 'neutral', above: !long };
}

function firstReach(bars: readonly ChartBar[], price: number, after: UTCTimestamp | null): UTCTimestamp | null {
  if (after === null) return null;
  const hit = bars.find((b) => b.t > after && b.l <= price && price <= b.h);
  return hit ? (hit.t as UTCTimestamp) : null;
}

function tp1Marker(
  row: TradeRow, basis: RBasis | null, bars: readonly ChartBar[], partialAt: string | null,
  long: boolean, entryTime: UTCTimestamp | null,
): FillMarker | null {
  const price = row.banked_exit_price;
  if (!finite(price) || !finite(row.banked_r)) return null;
  const time = partialAt ? barTimeFor(partialAt, bars) : firstReach(bars, price, entryTime);
  if (time === null) return null;
  const head = `TP1 ${fractionText(row.banked_fraction)}`;
  const text = basis ? `${head} ${rLabel(row.banked_r, { fixed: true })}` : head;
  return { kind: 'tp1', time, price, text, tone: toneOf(row.banked_r), above: long };
}

function exitWord(row: TradeRow): 'GAP' | 'STOP' | 'EXIT' {
  const reason = row.close_reason ?? '';
  if (GAP_REASONS.has(reason) || isGapStop(row)) return 'GAP';
  return STOPPED_REASONS.has(reason) ? 'STOP' : 'EXIT';
}

function exitText(row: TradeRow, legR: number | null): string {
  const word = exitWord(row);
  if (legR === null) return word;
  const leg = word === 'EXIT' ? rLabel(legR, { fixed: true }) : rLabel(legR);
  const blended = finite(row.banked_r) && finite(row.r_multiple);
  return blended ? `${word} ${leg} · trade ${rLabel(row.r_multiple as number, { fixed: true })}` : `${word} ${leg}`;
}

function exitMarker(row: TradeRow, basis: RBasis | null, bars: readonly ChartBar[], long: boolean): FillMarker | null {
  const price = finite(row.runner_exit_price) ? row.runner_exit_price : row.exit_price;
  if (row.status !== 'CLOSED' || !finite(price) || !row.closed_at) return null;
  const time = barTimeFor(row.closed_at, bars);
  if (time === null) return null;
  const legR = basis ? rAt(price, basis) : null;
  return { kind: 'exit', time, price, text: exitText(row, legR), tone: toneOf(legR ?? row.r_multiple), above: long };
}

export function fillMarkers(
  row: TradeRow, basis: RBasis | null, bars: readonly ChartBar[], partialAt: string | null,
): FillMarker[] {
  const long = row.direction !== 'bearish';
  const entry = entryMarker(row, bars, long);
  const tp1 = tp1Marker(row, basis, bars, partialAt, long, entry?.time ?? null);
  const exit = exitMarker(row, basis, bars, long);
  return [entry, tp1, exit].filter((m): m is FillMarker => m !== null);
}
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/fill-markers.spec.ts --include src/app/ui/attention/attention.spec.ts`
Expected: PASS.

- [ ] **Step 4: Write the failing marker-primitive test**

Create `frontend/src/app/ui/chart/primitives/marker-primitive.spec.ts`:

```ts
import { describe, expect, it, vi } from 'vitest';

import { MarkerPrimitive, MarkerSpec } from './marker-primitive';

/* v255 §1.2: fill text, drawn in media space (CSS px) like LegendPrimitive. */

const SPEC: MarkerSpec = { time: 1_767_312_000, price: 100, color: 'up-colour', outline: 'surface-colour' };

function setup(spec: MarkerSpec, x: number | null = 40, y: number | null = 80) {
  const primitive = new MarkerPrimitive(spec);
  primitive.attached({
    chart: { timeScale: () => ({ timeToCoordinate: () => x }) },
    series: { priceToCoordinate: () => y },
  } as never);
  const context = {
    fillStyle: '', strokeStyle: '', lineWidth: 0, font: '', textAlign: '', textBaseline: '',
    save: vi.fn(), restore: vi.fn(), beginPath: vi.fn(), moveTo: vi.fn(), lineTo: vi.fn(), closePath: vi.fn(),
    fill: vi.fn(), stroke: vi.fn(), fillText: vi.fn(), strokeText: vi.fn(),
  };
  const target = {
    useBitmapCoordinateSpace: (cb: (s: unknown) => void) => cb({ context, horizontalPixelRatio: 2, verticalPixelRatio: 2 }),
    useMediaCoordinateSpace: vi.fn((cb: (s: unknown) => void) => cb({ context, mediaSize: { width: 400, height: 300 } })),
  };
  (primitive.paneViews()[0].renderer() as { draw(t: unknown): void }).draw(target);
  return { context, target };
}

describe('MarkerPrimitive text (v255)', () => {
  it('draws no text without a label, exactly as before', () => {
    const { context, target } = setup(SPEC);
    expect(context.fill).toHaveBeenCalledTimes(1);
    expect(context.fillText).not.toHaveBeenCalled();
    expect(target.useMediaCoordinateSpace).not.toHaveBeenCalled();
  });

  it('draws the label 14px above the marker by default, haloed by the outline colour', () => {
    const { context } = setup({ ...SPEC, text: 'BUY 100.00' });
    expect(context.strokeText).toHaveBeenCalledWith('BUY 100.00', 40, 66);
    expect(context.fillText).toHaveBeenCalledWith('BUY 100.00', 40, 66);
  });

  it('honours a label offset (stacked or below the bar)', () => {
    const { context } = setup({ ...SPEC, text: 'EXIT +1.1R', labelOffsetPx: 20 });
    expect(context.fillText).toHaveBeenCalledWith('EXIT +1.1R', 40, 100);
  });

  it('keeps the diamond but hides the text when textVisible is false (phone, D5)', () => {
    const { context } = setup({ ...SPEC, text: 'BUY 100.00', textVisible: false });
    expect(context.fill).toHaveBeenCalledTimes(1);
    expect(context.fillText).not.toHaveBeenCalled();
  });

  it('draws nothing off screen', () => {
    const { context } = setup({ ...SPEC, text: 'BUY 100.00' }, null, 80);
    expect(context.fill).not.toHaveBeenCalled();
    expect(context.fillText).not.toHaveBeenCalled();
  });
});
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/primitives/marker-primitive.spec.ts`
Expected: FAIL — `text` is not a known property of `MarkerSpec` (compile error).

- [ ] **Step 5: Text pass in `marker-primitive.ts`**

In `frontend/src/app/ui/chart/primitives/marker-primitive.ts`, add `import { token, tokenPx } from '../chart-theme';`, extend `MarkerSpec` after `size?`:

```ts
  /** v255 §1.2: the fill's text (`BUY 142.10`, `TP1 ½ +2.0R`). */
  text?: string;
  /** False hides the text, keeps the diamond (phone, D5). Default true. */
  textVisible?: boolean;
  /** CSS px to the label centre, negative above; set from `stackLabels`. */
  labelOffsetPx?: number;
```

add the constant next to `DEFAULT_SIZE`:

```ts
/** Default label position: one line above the diamond. */
const DEFAULT_LABEL_OFFSET_PX = -14;
```

change the renderer's `draw` target type to also accept `useMediaCoordinateSpace` (the library's target offers both):

```ts
  draw(target: {
    useBitmapCoordinateSpace: (
      cb: (scope: { context: CanvasRenderingContext2D; horizontalPixelRatio: number; verticalPixelRatio: number }) => void,
    ) => void;
    useMediaCoordinateSpace: (cb: (scope: { context: CanvasRenderingContext2D }) => void) => void;
  }): void {
```

and append, after the existing `target.useBitmapCoordinateSpace(…)` call inside `draw` (still after the off-screen early return):

```ts
    const text = this.spec.text;
    if (!text || this.spec.textVisible === false) return;
    const labelY = y + (this.spec.labelOffsetPx ?? DEFAULT_LABEL_OFFSET_PX);
    target.useMediaCoordinateSpace(({ context }) => {
      context.save();
      context.font = `${tokenPx('--text-micro', 11)}px ${token('--font-sans') || 'sans-serif'}`;
      context.textAlign = 'center';
      context.textBaseline = 'middle';
      if (this.spec.outline) {
        context.strokeStyle = this.spec.outline;
        context.lineWidth = 3;
        context.strokeText(text, x, labelY);
      }
      context.fillStyle = this.spec.color;
      context.fillText(text, x, labelY);
      context.restore();
    });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/chart/primitives/marker-primitive.spec.ts --include src/app/ui/chart/fill-markers.spec.ts --include src/app/ui/chart/strategy-overlay.spec.ts --include src/app/ui/chart/trade-chart.spec.ts`
Expected: PASS, 0 failed.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/chart/fill-markers.ts frontend/src/app/ui/chart/fill-markers.spec.ts frontend/src/app/ui/attention/attention.ts
git commit -m "feat(ui): fill markers with text, TP1 from banked_r, GAP/STOP exits (V255-6)"
git add frontend/src/app/ui/chart/primitives/marker-primitive.ts frontend/src/app/ui/chart/primitives/marker-primitive.spec.ts
git commit -m "feat(ui): marker primitive draws an optional label in media space (V255-6)"
```

