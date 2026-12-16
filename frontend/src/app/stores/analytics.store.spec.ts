import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import {
  ApplicationRef,
  Signal,
  WritableSignal,
  computed,
  provideZonelessChangeDetection,
  signal,
} from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { firstValueFrom } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { convertToParamMap } from '@angular/router';

import { EventStream } from '../api/event-stream';
import {
  authInterceptor,
  errorInterceptor,
  loadingInterceptor,
} from '../api/interceptors';
import {
  AnalyticsDailyR, AnalyticsPerformance, AnalyticsRHistogram, MarketMeta, Preferences, SnapshotUpdate,
} from '../api/models';
import { scopeFromParams, scopePatchFromParams } from '../workspaces/analytics/scope-url';
import {
  AnalyticsStore,
  ANALYTICS_TABS, BENCHMARK_RANGES, benchmarkRangeDates, nyToday,
  BREAKDOWN_DIMENSIONS,
  presetRange,
  RELOCATED_METRICS,
  requestAsOfText,
} from './analytics.store';
import { RTH_CF_FIXTURE } from '../workspaces/analytics/tabs/rth-cf.fixture';
import { LiveValuesStore } from './live-values.store';
import { PreferencesStore } from './preferences.store';

function fakeLive(snaps = signal<Record<string, SnapshotUpdate>>({})) {
  const live = {
    snaps,
    status: signal(null),
    snapshot: (k: string) => computed(() => snaps()[k] ?? null),
    quote: () => signal(null),
    requestRefresh: vi.fn(),
  };
  return { live, provider: { provide: LiveValuesStore, useValue: live } };
}

/* NG48, rewritten for v94 — Analytics.
 *
 * Three properties carry most of the weight here and none is incidental:
 *
 *   1. **One scope reaches every scoped request, and its N is reported.**
 *      v94 D2: two panels on one screen may not be answering about
 *      different populations, and a screen that hides how scoped it is has
 *      a correctness bug.
 *   2. **Every panel fails on its own terms.** v94 H4: a failed fetch sets
 *      THAT panel's error and leaves its neighbours' data alone.
 *   3. **Tuning progress comes from the `jobs` event, not a timer.** The
 *      tests below drive progress purely by raising events; if polling ever
 *      comes back, the assertions about *which* request follows *which*
 *      event are what break.
 *
 * The six relocated Dashboard metrics (spec v14 Decision 6 accepted the cost
 * of moving them, not of losing them) are asserted here only as far as the
 * store carries them; they are rendered by the Overview tab's tiles, so the
 * "all six appear" assertion belongs in `workspaces/analytics/tabs/
 * overview.spec.ts` and Task T1 adds it there.
 *
 * `EventStream` is faked down to the one method a store uses, matching
 * `dashboard.store.spec.ts`.
 */

class FakeEventStream {
  private readonly counters = new Map<string, WritableSignal<number>>();

  private counterFor(name: string): WritableSignal<number> {
    let counter = this.counters.get(name);
    if (!counter) {
      counter = signal(0);
      this.counters.set(name, counter);
    }
    return counter;
  }

  changes(name: string): Signal<number> {
    return this.counterFor(name).asReadonly();
  }

  raise(name: string): void {
    this.counterFor(name).update((n) => n + 1);
  }
}

const SCOPE = { from: null, to: null, ledger: 'main' as const, strategy: null, horizon: null, direction: null };

const PERFORMANCE: AnalyticsPerformance = {
  totals: { total: 40, open: 6, closed: 34 },
  relocated: {
    wins: 21,
    losses: 13,
    avg_realized_pct: 1.84,
    best_trade_pct: 12.5,
    worst_trade_pct: -6.1,
    avg_holding_days: 9.2,
  },
  win_rate: 61.8,
  win_rate_n: 34,
  expectancy_r: 0.42,
  expectancy_n: 34,
  by_confidence: {
    '2': { total: 5, open: 1, closed: 4, wins: 2, losses: 2, win_rate: 50 },
    '1': { total: 3, open: 0, closed: 3, wins: 1, losses: 2, win_rate: 33.3 },
  },
  // Deliberately a mix of populated and null figures: the store's job is to
  // pass nulls through as nulls, and a fixture where everything has a value
  // cannot catch a `?? 0` creeping into a computed.
  range: { from: null, to: null, span_years: 2.5, n: 34 },
  derived: {
    avg_win_pct: 4.2,
    avg_loss_pct: -2.1,
    total_return_pct: 18.4,
    annualised_return_pct: 7.1,
    calmar: 1.3,
    volatility_ann_pct: 22.6,
    trades_per_month: 1.1,
    pct_in_market: 44.5,
    sharpe_ann: 0.94,
    sortino_ann: null,
    win_rate: 61.8,
    expectancy_r: 0.42,
  },
  distributions: {
    returns: [
      { lo: -6.1, hi: -1.0, count: 13 },
      { lo: -1.0, hi: 4.1, count: 0 },
      { lo: 4.1, hi: 12.5, count: 21 },
    ],
    r_multiples: [{ lo: -1.0, hi: 2.4, count: 34 }],
  },
  rolling_returns: [{ date: '2026-08-01', return_pct: 3.2 }],
  holding_period_split: [
    { bucket: '0h-2h', n: 0, win_rate: null, avg_return_pct: null },
    { bucket: '2d+', n: 34, win_rate: 61.8, avg_return_pct: 1.8 },
  ],
  risk_reward_split: [],
  calendar: [{ month: '2026-08', return_pct: 3.2, n: 4 }],
  cumulative_by_strategy: {
    MACD: [{ date: '2026-08-02', cum_pct: 4.0 }],
    RSI: [{ date: '2026-08-01', cum_pct: 2.0 }],
  },
  benchmark: { spy_cum: { '2026-08-01': 1.4, '2026-07-01': 0.3 } },
  rolling_wr: [],
  rolling_exp_r: [],
  // v94 T1 -- the Overview tab's Streaks row. Not exercised by anything in
  // this file (that assertion lives in `tabs/overview.spec.ts`); present
  // here only so this fixture still satisfies `AnalyticsPerformance`.
  streaks: { current: 0, current_kind: null, best_win_streak: 2, worst_loss_streak: 1 },
  scope: SCOPE,
  n: 34,
};

const STRATEGIES = {
  strategies: [
    { strategy: 'RSI', status: 'VALIDATED', n: 120, win_rate: 82, expectancy_r: 0.5, decayed: false },
    { strategy: 'MACD', status: 'WEAK', n: 40, win_rate: 61, expectancy_r: 0.1, decayed: true },
  ],
  registry_scope: 'all-time',
  contribution: [],
  cumulative: {},
  scope: SCOPE,
  n: 160,
};

const CALIBRATION = {
  deciles: [{ decile: '80-89', n: 12, win_rate: 83.3, expectancy_r: 0.6 }],
  tiers: [{ tier: 'A', n: 4, win_rate: null, expectancy_r: null, expected_band: '>=80', ok: null }],
  drift: [],
};

const RUNNING_JOB = {
  id: 'abc123',
  kind: 'tune',
  state: 'running',
  started_at: '2026-08-10T09:00:00+00:00',
  finished_at: null,
  returncode: null,
};

const FINISHED_JOB = {
  ...RUNNING_JOB,
  id: 'old999',
  state: 'done',
  started_at: '2026-08-09T09:00:00+00:00',
  finished_at: '2026-08-09T09:40:00+00:00',
  returncode: 0,
};

const TUNE_DEFAULTS = { data_source: 'alpaca', choices: ['alpaca', 'yfinance'] };

describe('benchmark range dates (v208)', () => {
  it('resolves every preset against a New York calendar day', () => {
    expect(BENCHMARK_RANGES).toEqual(['1W', '1M', '3M', 'YTD', '1Y', 'All']);
    expect(benchmarkRangeDates('1W', '2026-11-05')).toEqual({ from: '2026-10-29' });
    expect(benchmarkRangeDates('1M', '2026-11-05')).toEqual({ from: '2026-10-05' });
    expect(benchmarkRangeDates('3M', '2026-11-05')).toEqual({ from: '2026-08-05' });
    expect(benchmarkRangeDates('YTD', '2026-11-05')).toEqual({ from: '2026-01-01' });
    expect(benchmarkRangeDates('1Y', '2026-11-05')).toEqual({ from: '2025-11-05' });
    expect(benchmarkRangeDates('All', '2026-11-05')).toEqual({});
  });
  it('clamps to the last day of a shorter month and crosses the year', () => {
    expect(benchmarkRangeDates('3M', '2026-05-31')).toEqual({ from: '2026-02-28' });
    expect(benchmarkRangeDates('1M', '2026-03-31')).toEqual({ from: '2026-02-28' });
    expect(benchmarkRangeDates('1Y', '2028-02-29')).toEqual({ from: '2027-02-28' });
    expect(benchmarkRangeDates('3M', '2026-01-15')).toEqual({ from: '2025-10-15' });
    expect(benchmarkRangeDates('1W', '2026-01-03')).toEqual({ from: '2025-12-27' });
  });
  it('takes today in New York, not UTC', () => {
    expect(nyToday(new Date('2026-11-06T03:00:00Z'))).toBe('2026-11-05');
    expect(nyToday(new Date('2026-11-06T06:00:00Z'))).toBe('2026-11-06');
  });
});

describe('AnalyticsStore', () => {
  let store: InstanceType<typeof AnalyticsStore>;
  let backend: HttpTestingController;
  let events: FakeEventStream;

  beforeEach(() => {
    events = new FakeEventStream();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(
          withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor]),
        ),
        provideHttpClientTesting(),
        { provide: EventStream, useValue: events },
        fakeLive().provider,
        AnalyticsStore,
      ],
    });
    store = TestBed.inject(AnalyticsStore);
    backend = TestBed.inject(HttpTestingController);
    store.load();
  });

  const tick = () => TestBed.inject(ApplicationRef).tick();

  const JOURNAL = { digest: ['Two losses, both chased.'], lessons: ['Wait for the retest.'], entries_n: 2, scope: SCOPE, n: 2 };
  const EXIT_QUALITY = {
    exit_reasons: [], unmapped_reasons: [], hold_by_outcome: {}, hold_points: [],
    efficiency: { bins: [], n: 0, median: null }, mae: { bins: [], n: 0, median: null },
    scatter: [], coverage: {}, min_cell_n: 20, scope: SCOPE, n: 34,
  };
  const EQUITY_CURVE = {
    points: [{ date: '2026-04-01', cum_r: 1, drawdown_r: 0, cum_pnl: 70, cum_pct: 0.7 }],
    points_n: 1, as_of: '2026-04-01', scope: SCOPE, n: 1,
  };
  const VARIANCE_BAND = { status: 'insufficient', scope: 'whole_book', days: 0, weeks: 0 };
  const R_HISTOGRAM: AnalyticsRHistogram = {
    bins: [{ lo: null, hi: -2, n: 0 }, { lo: 0.5, hi: 1, n: 1 }, { lo: -1, hi: -0.5, n: 1 }],
    mean_r: 0, median_r: 0, mean_r_ex_top: -0.75, skipped_n: 0, as_of: '2026-04-02', scope: SCOPE, n: 2,
  };
  const DAILY_R: AnalyticsDailyR = {
    days: [{ date: '2026-04-02', r: 1.5, n: 1, trades: [{ trade_id: 't1', ticker: 'AAPL', strategy: 'RSI', r: 1.5 }] }],
    closing_days: 1, skipped_n: 0, as_of: '2026-04-02', scope: SCOPE, n: 1,
  };
  const BY_DIMENSION = { rows: [], as_of: null, min_cell_n: 20, scope: SCOPE, n: 34 };
  const HEAT_GRID = {
    rows: [], cols: ['2w', '4w'], cells: [], folded: { n_strategies: 0, cells: [] },
    min_cell_n: 20, scope: SCOPE, n: 34,
  };

  /** v249: Attribution's one breakdown request. */
  const breakdownsRequest = () =>
    backend.expectOne((req) => req.url === '/api/v1/analytics/by-dimension' && req.params.has('dims'));
  const BLOCKS = {
    strategy: BY_DIMENSION, horizon: { ...BY_DIMENSION, n: 40 },
    direction: { ...BY_DIMENSION, n: 41 }, dow: { ...BY_DIMENSION, n: 42 },
  };

  /** Overview asks for exactly five payloads: the scoped record, its
   *  curve and the unscoped variance band. All are settled here so
   *  `backend.verify()` still means
   *  "nothing ELSE went out". */
  const respondOverview = (body: Partial<AnalyticsPerformance> = {}) => {
    backend
      .expectOne((req) => req.url === '/api/v1/analytics/performance')
      .flush({ ...PERFORMANCE, ...body });
    backend
      .expectOne((req) => req.url === '/api/v1/analytics/equity-curve')
      .flush(EQUITY_CURVE);
    backend
      .expectOne((req) => req.url === '/api/v1/analytics/variance-band')
      .flush(VARIANCE_BAND);
    backend.expectOne((req) => req.url === '/api/v1/analytics/r-histogram').flush(R_HISTOGRAM);
    backend.expectOne((req) => req.url === '/api/v1/analytics/daily-r').flush(DAILY_R);
  };

  describe('the Benchmark tab (v208)', () => {
    const STAT = { value: null, n: 0, reason: 'needs ≥ 10 index-up and ≥ 10 index-down sessions' };
    const row = (date: string) => ({ date, lines: { bot_account: 0.1, SPY: 0.2 }, exposure_pct: 40,
      open_n: 2, beat: false, span: 1, missing: false });
    const BENCHMARK = {
      range: { from: '2026-08-05', to: '2026-11-04', live_since: '2026-08-07', sessions_n: 2, clamped: true, is_all: false },
      as_of: '2026-11-05T15:00:00+00:00', session_state: 'open', account_currency: 'USD', mixed_tickers: [],
      benchmarks_status: 'ok', benchmarks_last_session: '2026-11-04', today: null,
      series: [], markers: [], exposure: [], stats: {}, vs: {},
      capture: { index: 'SPY', up_pct: STAT, down_pct: STAT, ratio: STAT, up_n: 0, down_n: 0,
                 beat: { up_days: 0, up_beat: 0, down_days: 0, down_beat: 0 } },
      daily: [row('2026-11-04'), row('2026-11-03')], daily_has_more: true,
    };
    const isBench = (req: { url: string }) => req.url === '/api/v1/analytics/benchmark';

    beforeEach(() => {
      vi.useFakeTimers({ toFake: ['Date'] });
      vi.setSystemTime(new Date('2026-11-05T15:00:00Z'));
      tick();
      respondOverview();
    });
    afterEach(() => vi.useRealTimers());

    const open = () => {
      store.setTab('benchmark');
      tick();
      const req = backend.expectOne(isBench);
      req.flush(BENCHMARK);
      return req;
    };

    it('is the last tab, routes from ?tab=benchmark, and is fetched only while open', () => {
      expect(ANALYTICS_TABS.at(-1)).toBe('benchmark');
      expect(scopeFromParams(convertToParamMap({ tab: 'benchmark' })).tab).toBe('benchmark');
      backend.expectNone(isBench);
      const req = open();
      expect(req.request.params.get('from')).toBe('2026-08-05');
      expect(req.request.params.get('capture')).toBe('SPY');
      for (const key of ['to', 'ledger', 'strategy', 'horizon', 'direction']) expect(req.request.params.has(key)).toBe(false);
      expect(store.benchmark()?.daily.length).toBe(2);
      expect(store.benchmarkRange()).toBe('3M');
      backend.verify();
    });

    it('refetches on a range or capture change, and All sends no dates', () => {
      open();
      store.setBenchmarkRange('All');
      const all = backend.expectOne(isBench);
      expect(all.request.params.has('from')).toBe(false);
      all.flush(BENCHMARK);
      store.setBenchmarkCapture('QQQ');
      expect(backend.expectOne(isBench).request.params.get('capture')).toBe('QQQ');
    });

    it('lets a custom scope-bar date win over the preset', () => {
      open();
      store.setScope({ from: '2026-09-01' });
      const req = backend.expectOne(isBench);
      expect(req.request.params.get('from')).toBe('2026-09-01');
      expect(req.request.params.has('ledger')).toBe(false);
    });

    it('appends older daily rows and stops when the server has no more', () => {
      open();
      store.loadMoreBenchmarkDaily();
      expect(store.benchmarkLoadingMore()).toBe(true);
      const more = backend.expectOne(isBench);
      expect(more.request.params.get('before')).toBe('2026-11-03');
      more.flush({ ...BENCHMARK, daily: [row('2026-10-31')], daily_has_more: false });
      expect(store.benchmark()?.daily.map((r) => r.date)).toEqual(['2026-11-04', '2026-11-03', '2026-10-31']);
      expect(store.benchmark()?.daily_has_more).toBe(false);
      expect(store.benchmarkLoadingMore()).toBe(false);
      store.loadMoreBenchmarkDaily();
      backend.expectNone(isBench);
    });

    it('drops an older page that lands after the range changed', () => {
      open();
      store.loadMoreBenchmarkDaily();
      store.setBenchmarkRange('1M');
      const [more, fresh] = [
        backend.expectOne((r) => isBench(r) && r.params.has('before')),
        backend.expectOne((r) => isBench(r) && !r.params.has('before')),
      ];
      fresh.flush({ ...BENCHMARK, daily: [row('2026-11-04')], daily_has_more: false });
      more.flush({ ...BENCHMARK, daily: [row('2026-08-01')], daily_has_more: true });
      expect(store.benchmark()?.daily.map((r) => r.date)).toEqual(['2026-11-04']);
      expect(store.benchmarkLoadingMore()).toBe(false);
    });

    it('keeps the newer range when full responses arrive in reverse order', () => {
      open();
      store.setBenchmarkRange('1M');
      const old = backend.expectOne(isBench);
      store.setBenchmarkRange('1W');
      const fresh = backend.expectOne(isBench);
      fresh.flush({ ...BENCHMARK, daily: [row('2026-11-02')] });
      old.flush({ ...BENCHMARK, daily: [row('2026-09-01')] });
      expect(store.benchmark()?.daily.map((r) => r.date)).toEqual(['2026-11-02']);
      expect(store.benchmarkError()).toBeNull();
    });

    it('ignores an error for the previous capture selection', () => {
      open();
      store.setBenchmarkCapture('QQQ');
      const old = backend.expectOne(isBench);
      store.setBenchmarkCapture('^DJI');
      const fresh = backend.expectOne(isBench);
      fresh.flush({ ...BENCHMARK, capture: { ...BENCHMARK.capture, index: '^DJI' } });
      old.flush('old failure', { status: 500, statusText: 'Server Error' });
      expect(store.benchmark()?.capture.index).toBe('^DJI');
      expect(store.benchmarkError()).toBeNull();
    });

    it('ignores a poll response after the range changes', () => {
      open();
      store.refreshBenchmark();
      const poll = backend.expectOne(isBench);
      store.setBenchmarkRange('1M');
      backend.expectOne(isBench).flush({ ...BENCHMARK, daily: [row('2026-11-02')] });
      poll.flush({ ...BENCHMARK, daily: [row('2026-08-01')] });
      expect(store.benchmark()?.daily.map((r) => r.date)).toEqual(['2026-11-02']);
    });

    it('keeps the latest poll when same-selection responses arrive in reverse order', () => {
      open();
      store.refreshBenchmark();
      const old = backend.expectOne(isBench);
      store.refreshBenchmark();
      const fresh = backend.expectOne(isBench);
      fresh.flush({ ...BENCHMARK, daily: [row('2026-11-02')] });
      old.flush({ ...BENCHMARK, daily: [row('2026-11-01')] });
      expect(store.benchmark()?.daily.map((r) => r.date)).toEqual(['2026-11-02']);
    });

    it('ignores a poll error after a newer full load succeeds', () => {
      open();
      store.refreshBenchmark();
      const poll = backend.expectOne(isBench);
      store.setBenchmarkCapture('QQQ');
      backend.expectOne(isBench).flush({ ...BENCHMARK, capture: { ...BENCHMARK.capture, index: 'QQQ' } });
      poll.flush('old failure', { status: 500, statusText: 'Server Error' });
      expect(store.benchmark()?.capture.index).toBe('QQQ');
      expect(store.benchmarkError()).toBeNull();
    });

    it('a poll refresh keeps the loaded rows and a failed one keeps the data', () => {
      open();
      store.refreshBenchmark();
      const poll = backend.expectOne(isBench);
      expect(poll.request.params.get('limit')).toBe('120');
      poll.flush('boom', { status: 500, statusText: 'Server Error' });
      expect(store.benchmark()?.daily.length).toBe(2);
      expect(store.benchmarkError()).not.toBeNull();
      store.reload('benchmark');
      backend.expectOne(isBench).flush(BENCHMARK);
      expect(store.benchmarkError()).toBeNull();
    });
  });

  describe('the 23h vs RTH tab (v267)', () => {
    const isRthCf = (req: { url: string }) => req.url === '/api/v1/analytics/rth-cf';

    it('sits right before Benchmark, which stays last, and routes from ?tab=rth-cf', () => {
      expect(ANALYTICS_TABS.indexOf('rth-cf')).toBe(ANALYTICS_TABS.length - 2);
      expect(ANALYTICS_TABS.at(-1)).toBe('benchmark');
      expect(scopeFromParams(convertToParamMap({ tab: 'rth-cf' })).tab).toBe('rth-cf');
    });

    it('asks once, with no scope parameter even when a scope is set', () => {
      tick();
      respondOverview();
      store.setScope({ strategy: 'RSI Divergence' });
      backend.match(() => true);                           // Overview's scoped re-read and the preference write
      store.setTab('rth-cf');
      const req = backend.expectOne(isRthCf);
      expect(req.request.params.keys()).toEqual([]);
      req.flush(RTH_CF_FIXTURE);
      expect(store.rthCf()?.summary.n).toBe(3);
      expect(store.rthCfError()).toBeNull();
    });

    it('resolves ?tab=rth-cf on the one unscoped request', async () => {
      tick();
      respondOverview();
      const done = firstValueFrom(store.resolveTab('rth-cf'), { defaultValue: undefined });
      const req = backend.expectOne(isRthCf);
      expect(req.request.params.keys()).toEqual([]);
      req.flush(RTH_CF_FIXTURE);
      await done;
      expect(store.loading()).toBe(false);
      expect(store.rthCf()?.summary.n).toBe(3);
      backend.verify();
    });

    it('keeps its own error and retries only itself', () => {
      tick();
      respondOverview();
      store.setTab('rth-cf');
      backend.expectOne(isRthCf).flush({}, { status: 503, statusText: 'unavailable' });
      expect(store.rthCfError()).toBe('The admin is not responding.');
      store.reload('rthCf');
      backend.expectOne(isRthCf).flush(RTH_CF_FIXTURE);
      expect(store.rthCfError()).toBeNull();
      expect(store.rthCf()?.pending).toBe(1);
      backend.verify();
    });
  });

  const respondStrategies = (body: Record<string, unknown> = {}) =>
    backend.expectOne((req) => req.url === '/api/v1/analytics/strategies').flush({ ...STRATEGIES, ...body });

  const respondCalibration = (body: Record<string, unknown> = {}) =>
    backend.expectOne('/api/v1/analytics/calibration').flush({ ...CALIBRATION, ...body });

  /** Edge: the scoped rolling series, the registry, and all-time calibration. */
  const respondEdge = (calibration: Record<string, unknown> = {}) => {
    backend.expectOne((req) => req.url === '/api/v1/analytics/performance').flush(PERFORMANCE);
    respondStrategies();
    respondCalibration(calibration);
  };

  const respondJobs = (jobs: unknown[]) =>
    backend.expectOne('/api/v1/jobs').flush({ jobs });

  const respondProposals = (proposals: unknown[] = []) =>
    backend.expectOne('/api/v1/analytics/tuning/proposals').flush({ proposals });

  /** Everything the Tuning tab asks for on its first visit, in one call. */
  const openTuning = (jobs: unknown[] = [RUNNING_JOB]) => {
    store.setTab('tuning');
    tick();
    respondJobs(jobs);
    respondProposals();
    respondStrategies();
    // v162: the launcher's source picker, fetched once on the first Tuning load.
    backend.expectOne('/api/v1/jobs/tune/defaults').flush(TUNE_DEFAULTS);
    if (jobs.length) {
      const id = (jobs[0] as { id: string }).id;
      backend
        .expectOne(`/api/v1/jobs/${id}`)
        .flush({ ...(jobs[0] as object), log_tail: 'grid 3/12\n' });
      // SR51 fetches the tracked job's grid alongside its status, so that the
      // results table is populated for a job that finished between the two
      // responses. Settled here so `backend.verify()` below still means
      // "nothing ELSE went out"; the grid's own behaviour is exercised in
      // `analytics.snapshot.spec.ts`.
      backend
        .expectOne(`/api/v1/jobs/${id}/result`)
        .flush({ job_id: id, strategy: null, grid: [] });
    }
  };

  /* -- the open tab decides what is fetched --------------------------- */

  it('loads Overview on creation, with no separate bootstrap call', () => {
    // The load path and the refetch path are the same path, so they cannot
    // drift apart.
    tick();
    respondOverview();

    expect(store.tab()).toBe('overview');
    expect(store.winRate()).toBe(61.8);
  });

  it('fetches only the open tab', () => {
    tick();
    respondOverview();

    // No strategies, calibration, plans or jobs request went out.
    backend.verify();
  });

  it('fetches the next tab when it is opened', () => {
    tick();
    respondOverview();

    store.setTab('edge');
    tick();
    respondEdge();

    expect(store.strategyRows()).toHaveLength(2);
    // The Overview payload is still there -- switching tabs does not
    // discard what was already loaded.
    expect(store.winRate()).toBe(61.8);
  });

  it('fetches the four bar lists in one request, then the heat grid, registry and record for Attribution', () => {
    tick();
    respondOverview();

    store.setTab('attribution');
    tick();
    const breakdowns = breakdownsRequest();
    // v249: one request -- the dimension the store is grouped by, then the
    // fixed horizon/direction/day-of-week lists.
    expect(breakdowns.request.params.get('dims')).toBe('strategy,horizon,direction,dow');
    expect(breakdowns.request.params.has('dim')).toBe(false);
    breakdowns.flush({ blocks: BLOCKS });
    backend.expectOne((req) => req.url === '/api/v1/analytics/heat-grid').flush(HEAT_GRID);
    respondStrategies();
    backend.expectOne((req) => req.url === '/api/v1/analytics/performance').flush(PERFORMANCE);

    expect(store.heatGrid()?.cols).toEqual(['2w', '4w']);
    expect(store.byDimension()?.n).toBe(34);
    expect(store.byHorizon()?.n).toBe(40);
    expect(store.byDirection()?.n).toBe(41);
    expect(store.byDow()?.n).toBe(42);
    backend.verify();
  });

  it('refetches only the breakdown when its dimension changes', () => {
    // Unlike v85's snapshot-backed table, `/by-dimension` serves one
    // dimension per request, so another dimension is not already on hand --
    // but it is still only ONE panel that has to move.
    tick();
    respondOverview();
    store.setTab('attribution');
    tick();
    breakdownsRequest().flush({ blocks: BLOCKS });
    backend.expectOne((req) => req.url === '/api/v1/analytics/heat-grid').flush(HEAT_GRID);
    respondStrategies();
    backend.expectOne((req) => req.url === '/api/v1/analytics/performance').flush(PERFORMANCE);
    const byDim = (dim: string) =>
      backend.expectOne((req) => req.url === '/api/v1/analytics/by-dimension' && req.params.get('dim') === dim);

    store.setBreakdown('ledger');
    const again = byDim('ledger');
    expect(again.request.params.get('dim')).toBe('ledger');
    again.flush(BY_DIMENSION);
    backend.verify();
  });

  it("shows a failed dimension as that bar list's own error, never as an empty list (v249)", () => {
    tick();
    respondOverview();
    store.setTab('attribution');
    tick();
    breakdownsRequest().flush({ blocks: {
      ...BLOCKS, direction: { error: { code: 'dimension_failed', message: 'KeyError: direction' } },
    } });
    backend.expectOne((req) => req.url === '/api/v1/analytics/heat-grid').flush(HEAT_GRID);
    respondStrategies();
    backend.expectOne((req) => req.url === '/api/v1/analytics/performance').flush(PERFORMANCE);
    expect(store.byDirectionError()).toBe('KeyError: direction');
    expect(store.byDirection()).toBeNull();
    expect(store.byHorizon()?.n).toBe(40);
    expect(store.byHorizonError()).toBeNull();
    backend.verify();
  });

  it('fails all four bar lists when the breakdown request fails, and the neighbours still land (v249)', () => {
    tick();
    respondOverview();
    store.setTab('attribution');
    tick();
    breakdownsRequest().flush({ error: { code: 'dimension_failed', message: 'every dimension failed' } },
      { status: 500, statusText: 'Server Error' });
    backend.expectOne((req) => req.url === '/api/v1/analytics/heat-grid').flush(HEAT_GRID);
    respondStrategies();
    backend.expectOne((req) => req.url === '/api/v1/analytics/performance').flush(PERFORMANCE);
    for (const error of [store.byDimensionError(), store.byHorizonError(), store.byDirectionError(), store.byDowError()]) {
      expect(error).not.toBeNull();
    }
    expect(store.heatGrid()?.cols).toEqual(['2w', '4w']);
    backend.verify();
  });

  it('resolves Attribution on the one breakdown request, collapsing a grouped fixed dimension (v249)', async () => {
    tick();
    respondOverview();
    patchState(unprotected(store), { breakdown: 'dow' });
    const done = firstValueFrom(store.resolveTab('attribution'), { defaultValue: undefined });
    const breakdowns = breakdownsRequest();
    expect(breakdowns.request.params.get('dims')).toBe('dow,horizon,direction');
    breakdowns.flush({ blocks: { dow: { ...BY_DIMENSION, n: 42 }, horizon: BY_DIMENSION, direction: BY_DIMENSION } });
    backend.expectOne((req) => req.url === '/api/v1/analytics/heat-grid').flush(HEAT_GRID);
    respondStrategies();
    backend.expectOne((req) => req.url === '/api/v1/analytics/performance').flush(PERFORMANCE);
    await done;
    expect(store.loading()).toBe(false);
    expect(store.byDimension()?.n).toBe(42);
    expect(store.byDow()?.n).toBe(42);
    backend.verify();
  });

  it('resolves Attribution to an error state when the breakdown request fails (v249)', async () => {
    tick();
    respondOverview();
    const done = firstValueFrom(store.resolveTab('attribution'), { defaultValue: undefined });
    expect(store.loading()).toBe(true);
    const breakdowns = breakdownsRequest();
    backend.expectOne((req) => req.url === '/api/v1/analytics/heat-grid').flush(HEAT_GRID);
    respondStrategies();
    backend.expectOne((req) => req.url === '/api/v1/analytics/performance').flush(PERFORMANCE);
    // Last, so no neighbour's response can be what settles the state below.
    breakdowns.flush({ error: { code: 'dimension_failed', message: 'every dimension failed' } },
      { status: 500, statusText: 'Server Error' });
    await done;
    expect(store.loading()).toBe(false);
    expect(store.error()).not.toBeNull();
    for (const error of [store.byDimensionError(), store.byHorizonError(), store.byDirectionError(), store.byDowError()]) {
      expect(error).not.toBeNull();
    }
    backend.verify();
  });

  it('fetches exit quality, the journal and the record for Execution', () => {
    tick();
    respondOverview();

    store.setTab('execution');
    tick();
    backend.expectOne((req) => req.url === '/api/v1/analytics/exit-quality').flush(EXIT_QUALITY);
    backend.expectOne((req) => req.url === '/api/v1/analytics/journal').flush(JOURNAL);
    backend.expectOne((req) => req.url === '/api/v1/analytics/performance').flush(PERFORMANCE);
    backend.expectOne((req) => req.url === '/api/v1/analytics/override-fidelity').flush({});

    expect(store.digest()).toEqual(['Two losses, both chased.']);
    expect(store.minCellN()).toBe(20);
    backend.verify();
  });

  it('folds calibration into Edge rather than giving it a tab of its own', () => {
    tick();
    respondOverview();

    store.setTab('edge');
    tick();
    backend.expectOne((req) => req.url === '/api/v1/analytics/performance').flush(PERFORMANCE);
    respondStrategies();
    backend.expectOne('/api/v1/analytics/calibration').flush({
      deciles: [{ decile: '80-89', n: 12, win_rate: 83.3, expectancy_r: 0.6 }],
      levels: [{ level: 3, n: 4, win_rate: null, expectancy_r: null }],
      drift: [],
    });

    expect(store.deciles()).toHaveLength(1);
    expect(store.tiers()[0].level).toBe(3);
  });

  it('exposes the live loss watch rows and counts, in the order the server sent them (v164)', () => {
    const rows = [
      { source: 'confluence', strategy: 'ALL', horizon: '4w', live_n: 24, live_wr: 41.7, live_expr: -0.25,
        bound_upper: -0.04, alert: true, registry_status: 'WEAK', registry_window_kind: 'VALIDATION',
        registry_run_date: '2026-05-01', registry_expr: -0.05 },
      { source: 'confluence', strategy: 'ALL', horizon: '2w', live_n: 3, live_wr: null, live_expr: 0.1,
        bound_upper: 0.6, alert: false, registry_status: 'WEAK', registry_window_kind: 'VALIDATION',
        registry_run_date: '2026-05-01', registry_expr: -0.02 },
    ];
    tick();
    respondOverview();
    store.setTab('edge');
    tick();
    respondEdge({ live_loss_watch: { rows, counts: { no_source: 2, manual_close: 1 } } });

    expect(store.liveLossWatch().map((row) => row.horizon)).toEqual(['4w', '2w']);
    expect(store.liveLossWatch()[0].alert).toBe(true);
    expect(store.liveLossCounts()).toEqual({ no_source: 2, manual_close: 1 });
  });

  it('reads a calibration body cached before v164 as an empty live loss watch', () => {
    tick();
    respondOverview();
    store.setTab('edge');
    tick();
    respondEdge();   // CALIBRATION carries no live_loss_watch key

    expect(store.liveLossWatch()).toEqual([]);
    expect(store.liveLossCounts()).toEqual({});
  });

  it('exposes deciles as a fixed-0-100 histogram', () => {
    tick();
    respondOverview();
    store.setTab('edge');
    tick();
    respondEdge({ deciles: [
      { decile: 'D1', n: 12, win_rate: 42, expectancy_r: 0.1 },
      { decile: 'D10', n: 15, win_rate: 88, expectancy_r: 0.4 },
    ] });

    expect(store.decileHistogram()).toEqual([
      { label: 'D1', count: 42 }, { label: 'D10', count: 88 },
    ]);
  });

  it('omits a decile with too few trades to have a win rate yet, rather than charting it as 0', () => {
    tick();
    respondOverview();
    store.setTab('edge');
    tick();
    respondEdge({ deciles: [
      { decile: 'D1', n: 12, win_rate: 42, expectancy_r: 0.1 },
      { decile: 'D5', n: 0, win_rate: null, expectancy_r: null },
    ] });

    expect(store.decileHistogram()).toEqual([{ label: 'D1', count: 42 }]);
  });

  it('fetches /analytics/plans when the Pipeline tab opens', () => {
    tick();
    respondOverview();

    store.setTab('pipeline');
    tick();
    backend.expectOne('/api/v1/analytics/plans').flush({
      funnel: { posted: 10, filled: 8, hit_tp1: 5, closed: 4 },
      in_flight: 3,
      fill_rate: { resolved_n: 7, fill_rate_pct: 71.4, median_days_to_fill: 2.5 },
      badges: { VALIDATED: 7, WEAK: 3 },
      tiers: { A: 4, B: 3, C: 3 },
    });
    expect(store.funnelChart()).toEqual([
      { label: 'Posted', count: 10 }, { label: 'Filled', count: 8 },
      { label: 'Hit TP1', count: 5 }, { label: 'Closed', count: 4 },
    ]);
    expect(store.fillRatePct()).toBe(71.4);
    expect(store.medianDaysToFill()).toBe(2.5);
    expect(store.badgeChart()).toEqual([
      { label: 'VALIDATED', count: 7 }, { label: 'WEAK', count: 3 },
    ]);
    expect(store.tierChart()).toEqual([
      { label: 'A', count: 4 }, { label: 'B', count: 3 }, { label: 'C', count: 3 },
    ]);
  });

  it('says how many panels on the open tab ignore the scope bar', () => {
    // v94 D2/H2: Edge's evidence and every Pipeline panel are all-time by
    // construction, and the bar has to say so rather than imply they moved.
    tick();
    respondOverview();
    expect(store.allTimePanelCount()).toBe(0);

    store.setTab('edge', false);
    expect(store.allTimePanelCount()).toBe(3);
    store.setTab('pipeline', false);
    expect(store.allTimePanelCount()).toBe(4);
  });

  /* -- the six relocated metrics -------------------------------------- */

  it('carries all six metrics relocated from the Dashboard', () => {
    // Spec v14 Decision 6 accepted the cost of moving them one click away,
    // not of losing them. The tiles that render them live on the Overview
    // tab now, so `tabs/overview.spec.ts` asserts the render (Task T1);
    // this asserts the store still carries every key they are driven from.
    tick();
    respondOverview();

    const block = store.performance()!.relocated;
    expect(RELOCATED_METRICS.every((metric) => metric.key in block)).toBe(true);
    expect(block['avg_holding_days']).toBe(9.2);
  });

  it('flattens the confidence breakdown into rows in level order', () => {
    // JSON turns the level keys into strings, where "10" would sort before
    // "2" if a sixth level ever appeared.
    tick();
    respondOverview();

    expect(store.byConfidence().map((row) => row.level)).toEqual([1, 2]);
    expect(store.byConfidence()[1].win_rate).toBe(50);
  });

  /* -- events, per tab ------------------------------------------------- */

  it('refetches Overview on an analytics event', () => {
    tick();
    respondOverview();

    events.raise('analytics');
    store.load();
    respondOverview({ win_rate: 70 });

    expect(store.winRate()).toBe(70);
  });

  it('ignores a jobs event while Overview is open', () => {
    tick();
    respondOverview();

    events.raise('jobs');
    tick();

    backend.verify();
  });

  /* -- tuning ---------------------------------------------------------- */

  it('loads jobs, proposals and the tracked job for the Tuning tab', () => {
    tick();
    respondOverview();
    openTuning();

    expect(store.job()?.id).toBe('abc123');
    expect(store.job()?.log_tail).toContain('grid 3/12');
    expect(store.jobActive()).toBe(true);
  });

  it('tracks the running job even when a newer finished one exists', () => {
    tick();
    respondOverview();

    store.setTab('tuning');
    tick();
    // Newest first, as job_manager.all() sorts them -- but the finished one
    // is not the one whose progress matters.
    respondJobs([FINISHED_JOB, RUNNING_JOB]);
    respondProposals();
    respondStrategies();
    backend.expectOne('/api/v1/jobs/abc123').flush({ ...RUNNING_JOB, log_tail: '' });

    expect(store.job()?.id).toBe('abc123');
    expect(store.pastJobs().map((job) => job.id)).toEqual(['old999']);
  });

  it('falls back to the most recent job when nothing is running', () => {
    // The Jinja page reloaded the window the moment a job stopped running,
    // throwing away the log at the moment it became worth reading.
    tick();
    respondOverview();
    openTuning([FINISHED_JOB]);

    expect(store.job()?.id).toBe('old999');
    expect(store.jobActive()).toBe(false);
  });

  it('clears the tracked job when there are none', () => {
    tick();
    respondOverview();
    openTuning([]);

    expect(store.job()).toBeNull();
  });

  it('refetches job progress on a jobs event, with no timer', () => {
    tick();
    respondOverview();
    openTuning();

    events.raise('jobs');
    store.load();
    respondJobs([RUNNING_JOB]);
    respondProposals();
    // NOT strategies: already loaded, and a running grid raises this event
    // per log flush.
    backend
      .expectOne('/api/v1/jobs/abc123')
      .flush({ ...RUNNING_JOB, log_tail: 'grid 9/12\n' });

    expect(store.job()?.log_tail).toContain('9/12');
  });

  it('ignores an analytics event while Tuning is open', () => {
    tick();
    respondOverview();
    openTuning();

    events.raise('analytics');
    tick();

    backend.verify();
  });

  it('launches a TRAIN grid and reloads the tuning view', () => {
    tick();
    respondOverview();
    openTuning([]);

    store.startTune('RSI', 'yfinance');
    const posted = backend.expectOne('/api/v1/jobs/tune');
    expect(posted.request.method).toBe('POST');
    // Strategy and training data. No date argument exists, because the window
    // is TRAIN and the server refuses anything else.
    expect(posted.request.body).toEqual({ strategy: 'RSI', params: { data_source: 'yfinance' } });
    posted.flush({ job_id: 'abc123' });

    respondJobs([RUNNING_JOB]);
    respondProposals();
    backend.expectOne('/api/v1/jobs/abc123').flush({ ...RUNNING_JOB, log_tail: '' });

    expect(store.launching()).toBe(false);
    expect(store.job()?.id).toBe('abc123');
  });

  it('sends no params when no source was chosen, so the server default applies', () => {
    tick();
    respondOverview();
    openTuning([]);

    store.startTune('RSI', '');
    const posted = backend.expectOne('/api/v1/jobs/tune');
    expect(posted.request.body).toEqual({ strategy: 'RSI' });
  });

  it('fetches the tuning defaults once, not on every jobs event', () => {
    tick();
    respondOverview();
    openTuning();
    expect(store.tuneDefaults()).toEqual(TUNE_DEFAULTS);

    events.raise('jobs');
    store.load();
    respondJobs([RUNNING_JOB]);
    respondProposals();
    backend.expectOne('/api/v1/jobs/abc123').flush({ ...RUNNING_JOB, log_tail: '' });
    backend.expectNone('/api/v1/jobs/tune/defaults');
  });

  it('requests both R views when the route resolver opens the Overview (v255)', () => {
    tick();
    respondOverview();
    store.resolveTab('overview').subscribe();
    backend.expectOne((req) => req.url === '/api/v1/analytics/r-histogram').flush(R_HISTOGRAM);
    backend.expectOne((req) => req.url === '/api/v1/analytics/daily-r').flush(DAILY_R);
  });

  it("loads the tune defaults when the route resolver opens the Tuning tab", () => {
    tick();
    respondOverview();
    store.resolveTab('tuning').subscribe();
    backend.expectOne('/api/v1/jobs/tune/defaults').flush(TUNE_DEFAULTS);
    expect(store.tuneDefaults()).toEqual(TUNE_DEFAULTS);
  });

  it('reports a launch conflict separately from a stale-data error', () => {
    tick();
    respondOverview();
    openTuning([]);

    store.startTune('RSI', 'alpaca');
    backend
      .expectOne('/api/v1/jobs/tune')
      .flush(
        { error: { code: 'conflict', message: 'Another job is already running.' } },
        { status: 409, statusText: 'Conflict' },
      );

    expect(store.launchError()).toContain('already running');
    // The workspace-level error is untouched: this is about the button that
    // was just pressed, not about the data on screen.
    expect(store.error()).toBeNull();
  });

  it('refetches proposals after deleting one', () => {
    tick();
    respondOverview();
    openTuning([]);

    store.removeProposal('20260810-rsi.json');
    const deleted = backend.expectOne(
      '/api/v1/analytics/tuning/proposals/20260810-rsi.json',
    );
    expect(deleted.request.method).toBe('DELETE');
    deleted.flush(null);

    respondProposals([{ filename: 'other.json', strategy: 'MACD' }]);
    expect(store.proposals()).toHaveLength(1);
  });

  it('offers the registry strategies to the launcher', () => {
    // Sourced from the registry rather than hardcoded: the server whitelists
    // the name and 400s on anything it does not know.
    tick();
    respondOverview();
    openTuning([]);

    expect(store.strategyRows().map((row) => row.strategy)).toEqual(['RSI', 'MACD']);
  });

  /* -- per-panel failure (v94 H4) -------------------------------------- */

  it('keeps a failed panel error out of its neighbours', () => {
    store.setTab('execution', false);
    store.load();
    // The Overview load from `beforeEach` is still outstanding; it is not
    // what this test is about.
    backend.match((req) => req.url === '/api/v1/analytics/equity-curve')
      .forEach((request) => request.flush(EQUITY_CURVE));
    backend.match((req) => req.url === '/api/v1/analytics/performance')
      .forEach((request) => request.flush(PERFORMANCE));

    backend.expectOne((req) => req.url === '/api/v1/analytics/exit-quality')
      .flush({ message: 'boom' }, { status: 500, statusText: 'Server Error' });
    backend.expectOne((req) => req.url === '/api/v1/analytics/journal')
      .flush({ ...JOURNAL, digest: ['ok'], lessons: [], entries_n: 1, n: 1 });

    expect(store.exitQualityError()).not.toBeNull();
    expect(store.journalError()).toBeNull();
    expect(store.digest()).toEqual(['ok']);
  });

  it('keeps the data on screen when a refetch fails', () => {
    tick();
    respondOverview();

    events.raise('analytics');
    store.load();
    backend
      .expectOne((req) => req.url === '/api/v1/analytics/performance')
      .error(new ProgressEvent('error'), { status: 0 });
    backend
      .expectOne((req) => req.url === '/api/v1/analytics/equity-curve')
      .error(new ProgressEvent('error'), { status: 0 });

    expect(store.winRate()).toBe(61.8);
    expect(store.performanceError()).toContain('not responding');
  });

  it('clears each panel error once its own refetch succeeds', () => {
    // Two independent failure modes, two independent recoveries.
    tick();
    backend
      .expectOne((req) => req.url === '/api/v1/analytics/performance')
      .error(new ProgressEvent('error'), { status: 0 });
    backend
      .expectOne((req) => req.url === '/api/v1/analytics/equity-curve')
      .error(new ProgressEvent('error'), { status: 0 });
    backend.expectOne((req) => req.url === '/api/v1/analytics/variance-band').flush(VARIANCE_BAND);
    backend.expectOne((req) => req.url === '/api/v1/analytics/r-histogram').flush(R_HISTOGRAM);
    backend.expectOne((req) => req.url === '/api/v1/analytics/daily-r').flush(DAILY_R);
    expect(store.performanceError()).not.toBeNull();
    expect(store.equityCurveError()).not.toBeNull();

    events.raise('analytics');
    store.load();
    respondOverview();

    expect(store.performanceError()).toBeNull();
    expect(store.equityCurveError()).toBeNull();
  });

  it('retries exactly one panel', () => {
    tick();
    respondOverview();

    store.reload('equityCurve');
    backend.expectOne((req) => req.url === '/api/v1/analytics/equity-curve').flush(EQUITY_CURVE);
    // Nothing else moved: a retry is about the panel that failed.
    backend.verify();
  });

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

  /* -- the one scope ---------------------------------------------------- */

  describe('the analytics scope', () => {
    it('resolves the range presets inclusively and without local-time drift', () => {
      const today = new Date('2026-09-17T12:00:00Z');
      expect(presetRange('30d', today)).toEqual({ from: '2026-08-19', to: '2026-09-17' });
      expect(presetRange('ytd', today)).toEqual({ from: '2026-01-01', to: '2026-09-17' });
      expect(presetRange('all', today)).toEqual({ from: null, to: null });
    });

    it('carries the unit and offers every server-supported scoped breakdown', () => {
      expect(BREAKDOWN_DIMENSIONS.map((dimension) => dimension.value)).toEqual([
        'strategy', 'horizon', 'direction', 'dow', 'month', 'badge',
        'confidence', 'confluence', 'rs_quintile', 'source', 'ledger', 'taken', 'ticker',
      ]);
      expect(BREAKDOWN_DIMENSIONS.find((d) => d.value === 'confluence')?.label).toBe('Confluence');
      expect(BREAKDOWN_DIMENSIONS.find((d) => d.value === 'rs_quintile')?.label).toBe('RS quintile');
      expect(BREAKDOWN_DIMENSIONS.find((d) => d.value === 'taken')?.label).toBe('Followed vs paper');
      expect(BREAKDOWN_DIMENSIONS.map((d) => d.value)).toContain('ledger');
      expect(BREAKDOWN_DIMENSIONS.map((d) => d.value)).toContain('strategy');
      expect(store.unit()).toBe('r');
      store.setUnit('money');
      expect(store.unit()).toBe('money');
      // No refetch: every unit is already in the payload (v94 D3).
      backend.match((req) => req.url === '/api/v1/analytics/performance')
        .forEach((request) => request.flush(PERFORMANCE));
      backend.match((req) => req.url === '/api/v1/analytics/equity-curve')
        .forEach((request) => request.flush(EQUITY_CURVE));
      backend.match((req) => req.url === '/api/v1/analytics/variance-band')
        .forEach((request) => request.flush(VARIANCE_BAND));
      backend.match((req) => req.url === '/api/v1/analytics/r-histogram')
        .forEach((request) => request.flush(R_HISTOGRAM));
      backend.match((req) => req.url === '/api/v1/analytics/daily-r')
        .forEach((request) => request.flush(DAILY_R));
      backend.verify();
    });

    /** Settle the first load so the assertions below are about the refetch. */
    const openOverview = () => {
      tick();
      respondOverview();
    };

    it('sends one scope to every Overview request and reports its N', () => {
      openOverview();

      store.setScope({ from: '2026-08-01', ledger: 'both', strategy: 'MACD' });
      tick();

      const perf = backend.expectOne((r) => r.url === '/api/v1/analytics/performance');
      expect(perf.request.params.get('from')).toBe('2026-08-01');
      expect(perf.request.params.get('ledger')).toBe('both');
      expect(perf.request.params.get('strategy')).toBe('MACD');
      perf.flush({
        ...PERFORMANCE, n: 312,
        scope: { from: '2026-08-01', to: null, ledger: 'both', strategy: 'MACD', horizon: null, direction: null },
      });

      const curve = backend.expectOne((r) => r.url === '/api/v1/analytics/equity-curve');
      expect(curve.request.params.get('strategy')).toBe('MACD');
      expect(curve.request.params.get('ledger')).toBe('both');
      curve.flush(EQUITY_CURVE);

      expect(store.scopeN()).toBe(312);
      expect(store.activeFilterCount()).toBe(3);
    });

    it('sends both bounds as query parameters, not as a client-side filter', () => {
      openOverview();

      store.setScope({ from: '2026-01-01', to: '2026-06-30' });
      tick();

      const request = backend.expectOne((req) => req.url === '/api/v1/analytics/performance');
      expect(request.request.params.get('from')).toBe('2026-01-01');
      expect(request.request.params.get('to')).toBe('2026-06-30');
      request.flush(PERFORMANCE);
      backend.expectOne((req) => req.url === '/api/v1/analytics/equity-curve').flush(EQUITY_CURVE);
      backend.expectOne((req) => req.url === '/api/v1/analytics/variance-band').flush(VARIANCE_BAND);
    });

    it('omits an unset bound instead of sending it empty', () => {
      openOverview();

      store.setScope({ from: '2026-01-01' });
      tick();

      const request = backend.expectOne((req) => req.url === '/api/v1/analytics/performance');
      expect(request.request.params.get('from')).toBe('2026-01-01');
      expect(request.request.params.has('to')).toBe(false);
      request.flush(PERFORMANCE);
      backend.expectOne((req) => req.url === '/api/v1/analytics/equity-curve').flush(EQUITY_CURVE);
      backend.expectOne((req) => req.url === '/api/v1/analytics/variance-band').flush(VARIANCE_BAND);
    });

    it('normalises an inverted range rather than rejecting it', () => {
      // A date picker mid-edit legitimately produces from > to; erroring
      // there surfaces a problem the user is one keystroke from fixing.
      openOverview();

      store.setScope({ from: '2026-06-30', to: '2026-01-01' });
      tick();

      expect(store.scope().from).toBe('2026-01-01');
      expect(store.scope().to).toBe('2026-06-30');
      respondOverview();
    });

    it('makes exactly one request per panel per scope change', () => {
      // Every field moves together, so a scope pick cannot fire two requests
      // for one panel whose responses could land out of order.
      openOverview();

      store.setScope({ from: '2026-01-01', to: '2026-06-30' });
      tick();

      backend.expectOne((req) => req.url === '/api/v1/analytics/performance').flush(PERFORMANCE);
      backend.expectOne((req) => req.url === '/api/v1/analytics/equity-curve').flush(EQUITY_CURVE);
      backend.expectOne((req) => req.url === '/api/v1/analytics/variance-band').flush(VARIANCE_BAND);
      backend.expectOne((req) => req.url === '/api/v1/analytics/r-histogram').flush(R_HISTOGRAM);
      backend.expectOne((req) => req.url === '/api/v1/analytics/daily-r').flush(DAILY_R);
      backend.verify();
    });

    it('clearScope goes back to the default book, unbounded', () => {
      openOverview();
      store.setScope({ from: '2026-01-01', to: '2026-06-30', ledger: 'both' });
      tick();
      respondOverview();

      store.clearScope();
      tick();

      const request = backend.expectOne((req) => req.url === '/api/v1/analytics/performance');
      expect(request.request.params.has('from')).toBe(false);
      expect(request.request.params.has('to')).toBe(false);
      expect(store.scope().ledger).toBe('main');
      expect(store.activeFilterCount()).toBe(0);
      request.flush(PERFORMANCE);
      backend.expectOne((req) => req.url === '/api/v1/analytics/equity-curve').flush(EQUITY_CURVE);
      backend.expectOne((req) => req.url === '/api/v1/analytics/variance-band').flush(VARIANCE_BAND);
    });

    it('hydrates from the URL without firing a request', () => {
      openOverview();

      store.hydrate({ ...SCOPE, ledger: 'weak' }, 'pct');

      expect(store.scope().ledger).toBe('weak');
      expect(store.unit()).toBe('pct');
      // The route resolver fetches; hydrate only sets state.
      backend.verify();
    });

    it('exposes month bar rows computed from calendarReturns, sign intact', () => {
      tick();
      respondOverview({ calendar: [
        { month: '2026-06', return_pct: 4.2, n: 3 },
        { month: '2026-07', return_pct: -1.8, n: 2 },
      ] });

      expect(store.monthBars()).toEqual([
        { label: '2026-06', value: 4.2, n: 3 },
        { label: '2026-07', value: -1.8, n: 2 },
      ]);
    });

    it('reports the population the scope produced, and when it was built', () => {
      openOverview();

      expect(store.scopeN()).toBe(34);
      expect(store.asOf()).toBe('2026-04-01');
    });
  });
});

/* -- the remembered scope --------------------------------------------------
 *
 * v94's promise is "the URL wins where it speaks; the preference answers
 * where it is silent", and the half that is easy to get wrong is the second
 * one. `setScope`/`setUnit` write the preference on every call, so the write
 * path looks healthy whether or not anything ever reads it back -- exactly
 * the failure `PreferencesStore.isLoaded`'s own docstring warns about. These
 * tests drive the real composition the route resolver uses
 * (`scopePatchFromParams` into `hydrate`) rather than `hydrate` alone,
 * because the bug this guards lived in the seam between the two: a
 * `scopeFromParams` that defaults every absent field, handed to a `hydrate`
 * that replaced the whole scope.
 */
describe('AnalyticsStore — the remembered scope', () => {
  const REMEMBERED: Preferences = {
    analyticsScope: { ledger: 'both', strategy: 'MACD' },
    analyticsUnit: 'money',
  };

  /** Only the two methods the store calls, so nothing else can drift. */
  const preferencesStub = (values: Preferences) => ({
    values: () => values,
    update: (mutate: (prefs: Preferences) => Preferences) => { values = mutate(values); },
  });

  const storeWith = (values: Preferences): InstanceType<typeof AnalyticsStore> => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(
          withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor]),
        ),
        provideHttpClientTesting(),
        { provide: EventStream, useValue: new FakeEventStream() },
        { provide: PreferencesStore, useValue: preferencesStub(values) },
        fakeLive().provider,
        AnalyticsStore,
      ],
    });
    return TestBed.inject(AnalyticsStore);
  };

  /** What `analytics.routes.ts`'s resolver does, on one URL. */
  const navigate = (store: InstanceType<typeof AnalyticsStore>, query: Record<string, string>) => {
    const { scope, unit } = scopePatchFromParams(convertToParamMap(query));
    store.hydrate(scope, unit);
  };

  it('seeds the scope and unit from the remembered preference', () => {
    const store = storeWith(REMEMBERED);

    expect(store.scope().ledger).toBe('both');
    expect(store.scope().strategy).toBe('MACD');
    expect(store.unit()).toBe('money');
  });

  it('keeps the remembered scope when the URL says nothing about it', () => {
    // The regression: the resolver runs on EVERY navigation
    // (runGuardsAndResolvers: 'always'), so a hydrate that replaced the
    // whole scope reset the remembered one to the defaults every time --
    // silently, because the write path still worked.
    const store = storeWith(REMEMBERED);

    navigate(store, {});

    expect(store.scope().ledger).toBe('both');
    expect(store.scope().strategy).toBe('MACD');
    expect(store.unit()).toBe('money');
  });

  it('lets the URL override exactly the field it names, and no other', () => {
    const store = storeWith(REMEMBERED);

    navigate(store, { ledger: 'weak', unit: 'pct' });

    expect(store.scope().ledger).toBe('weak');
    // Untouched by this URL, so still the remembered value.
    expect(store.scope().strategy).toBe('MACD');
    expect(store.unit()).toBe('pct');

    navigate(store, { from: '2026-08-01' });

    expect(store.scope().from).toBe('2026-08-01');
    expect(store.scope().ledger).toBe('weak');
    // No `unit=` on this URL, so the one already resolved stands.
    expect(store.unit()).toBe('pct');
  });

  it('falls back to the plain defaults when nothing is remembered', () => {
    const store = storeWith({});

    expect(store.scope()).toEqual(SCOPE);
    expect(store.unit()).toBe('r');
  });
});

describe('AnalyticsStore snapshots (v204)', () => {
  const SNAP_META: MarketMeta = {
    as_of: '2026-10-29', refreshing: false, stale_count: 0, missing_count: 0, incomplete: false,
    computed_at: '2026-10-29T14:00:00Z', stale_inputs: false, source: 'snapshot', error: null,
  };
  const REQ_META: MarketMeta = {
    ...SNAP_META, computed_at: null, source: 'request', as_of: '2026-10-28', missing_count: 1, incomplete: true,
  };
  const upd = (key: string, computed_at: string | null, refreshing = false): SnapshotUpdate =>
    ({ key, computed_at, stale_inputs: false, refreshing, error: null });
  const CURVE = {
    points: [], points_n: 0, as_of: null, scope: SCOPE, n: 0,
  };
  const PERF_URL = (r: { url: string }) => r.url === '/api/v1/analytics/performance';
  const CURVE_URL = (r: { url: string }) => r.url === '/api/v1/analytics/equity-curve';

  let live: ReturnType<typeof fakeLive>['live'];
  let backend: HttpTestingController;
  let store: InstanceType<typeof AnalyticsStore>;
  const tick = () => TestBed.inject(ApplicationRef).tick();

  const setup = (cached: Record<string, SnapshotUpdate> = {}) => {
    const fake = fakeLive(signal(cached));
    live = fake.live;
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor])),
        provideHttpClientTesting(),
        { provide: EventStream, useValue: new FakeEventStream() },
        fake.provider,
        AnalyticsStore,
      ],
    });
    store = TestBed.inject(AnalyticsStore);
    backend = TestBed.inject(HttpTestingController);
  };

  /** Answer the Overview's three requests; both payloads carry `meta`. */
  const loadOverview = (meta: MarketMeta | undefined = SNAP_META) => {
    store.load();
    tick();
    backend.expectOne(PERF_URL).flush({ ...PERFORMANCE, market_meta: meta });
    backend.expectOne(CURVE_URL).flush({ ...CURVE, market_meta: meta });
    backend.expectOne((r) => r.url === '/api/v1/analytics/variance-band').flush({ status: 'insufficient', scope: 'whole_book', days: 0, weeks: 0 });
  };

  it('requestAsOfText names the request and its FX date', () => {
    expect(requestAsOfText(REQ_META)).toBe('as of this request · FX rates as of Oct 28');
    expect(requestAsOfText({ ...REQ_META, as_of: null })).toBe('as of this request');
    expect(requestAsOfText({ ...REQ_META, as_of: '2026-10-28T23:30:00Z' })).toBe('as of this request · FX rates as of Oct 28');
    expect(requestAsOfText(SNAP_META)).toBeNull();
    expect(requestAsOfText(undefined)).toBeNull();
    expect(requestAsOfText(null)).toBeNull();
  });

  it('follows the performance and equity snapshots on the default view only', () => {
    setup();
    loadOverview();
    live.snaps.set({ 'analytics.performance:main': upd('analytics.performance:main', '2026-10-29T14:05:00Z') });
    tick();
    expect(backend.match(PERF_URL)).toHaveLength(1);
    live.snaps.set({ ...live.snaps(), 'analytics.equity_curve:main': upd('analytics.equity_curve:main', '2026-10-29T14:05:00Z') });
    tick();
    expect(backend.match(CURVE_URL)).toHaveLength(1);
    store.setScope({ strategy: 'VWAP' });
    tick();
    backend.match(PERF_URL); backend.match(CURVE_URL);
    backend.match((r) => r.url === '/api/v1/analytics/variance-band');
    live.snaps.set({ 'analytics.performance:main': upd('analytics.performance:main', '2026-10-29T14:10:00Z') });
    tick();
    expect(backend.match(PERF_URL)).toHaveLength(0);
  });

  it('the key follows the ledger', () => {
    setup();
    expect(store.performanceKey()).toBe('analytics.performance:main');
    expect(store.equityCurveKey()).toBe('analytics.equity_curve:main');
    store.setScope({ ledger: 'weak' });
    expect(store.performanceKey()).toBe('analytics.performance:weak');
    store.setScope({ strategy: 'VWAP' });
    expect(store.performanceKey()).toBeNull();
    expect(store.equityCurveKey()).toBeNull();
  });

  it('performanceMeta ORs refreshing from the live snapshot', () => {
    setup();
    loadOverview();
    expect(store.performanceMeta()?.refreshing).toBe(false);
    live.snaps.set({ 'analytics.performance:main': upd('analytics.performance:main', null, true) });
    expect(store.performanceMeta()?.refreshing).toBe(true);
    expect(store.equityCurveMeta()?.refreshing).toBe(false);
  });

  it('a filtered view takes no live snapshot into its meta', () => {
    setup({ 'analytics.performance:main': upd('analytics.performance:main', null, true) });
    store.setScope({ strategy: 'VWAP' });
    tick();
    backend.match(PERF_URL).forEach((r) => r.flush({ ...PERFORMANCE, market_meta: REQ_META }));
    expect(store.performanceMeta()?.refreshing).toBe(false);
    expect(store.performanceMeta()?.source).toBe('request');
  });

  it('no reload before the first payload', () => {
    setup({ 'analytics.performance:main': upd('analytics.performance:main', '2026-10-29T14:05:00Z') });
    tick();
    expect(backend.match(PERF_URL)).toHaveLength(0);
    expect(backend.match(CURVE_URL)).toHaveLength(0);
    expect(store.performance()).toBeNull();
  });
});
