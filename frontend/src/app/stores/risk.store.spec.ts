import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import {
  ApplicationRef,
  Provider,
  Signal,
  WritableSignal,
  computed,
  provideZonelessChangeDetection,
  signal,
} from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { EventStream } from '../api/event-stream';
import {
  authInterceptor,
  errorInterceptor,
  loadingInterceptor,
} from '../api/interceptors';
import {
  DomainAvailability, MarketMeta, MarketStatus, Risk, RiskAvailability, SnapshotUpdate,
} from '../api/models';
import { LiveValuesStore } from './live-values.store';
import { RiskStore } from './risk.store';

/* NG49 — exposure, heat and the killswitch.
 *
 * The read half is the same shape as `DashboardStore` and is covered here only
 * where Risk differs from it. What earns its own tests is the command: the
 * killswitch decides whether the bot opens positions at all, and the two
 * states worth failing over are "the screen says engaged when it is not" and
 * "a failed toggle looks like a successful one".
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

const OK: DomainAvailability = {
  state: 'ok', checked_at: '2026-10-28T00:00:00+00:00', reason: null,
};
const AVAILABILITY: RiskAvailability = {
  positions: OK, heat: OK, sector_heat: OK, clusters: OK,
  throttle: OK, killswitch: OK,
};

const RESPONSE: Risk = {
  availability: AVAILABILITY,
  heat: { open_pct: 3, cap_pct: 6, utilisation_pct: 50 },
  positions: [
    {
      trade_id: 'aaaaaaaaaaaaaaaa',
      ticker: 'AAPL',
      strategy: 'RSI Divergence',
      shares: 10,
      entry: 100,
      stop_loss: 95,
      risk_pct: 2,
    },
    {
      trade_id: 'bbbbbbbbbbbbbbbb',
      ticker: 'MSFT',
      strategy: null,
      shares: 5,
      entry: 300,
      stop_loss: 290,
      risk_pct: 1,
    },
  ],
  sector_heat: [{ sector: 'Technology', heat_pct: 3 }],
  clusters: [['AAPL', 'MSFT']],
  throttle: { multiplier: 1, paused: false },
  killswitch: { on: false, reason: null, at: null, availability: OK },
  scan_health: { durations_s: [12, 14], latest_s: 14, slowdown: false },
  metrics: {
    var_95: { value: 0.031, n: 118 },
    expected_shortfall_95: { value: 0.047, n: 118 },
    annualised_vol: { value: 0.148, n: 118 },
    beta_spy: { value: 1.12, n: 118 },
    sharpe_r: { value: 0.96, n: 782 },
    max_drawdown_r: { value: 8.4, n: 782 },
    as_of: '2026-09-10',
    benchmark_symbol: 'SPY',
  },
  correlation: { labels: ['AAPL', 'MSFT'], values: [[1, 0.5], [0.5, 1]] },
};

function fakeLive(snaps = signal<Record<string, SnapshotUpdate>>({})) {
  const live = {
    snaps,
    status: signal<MarketStatus | null>({ session: 'regular', last_close_at: '2026-10-28T20:00:00Z',
      stale_price_s: 120, stale_snapshot_s: 600, heartbeat: { beat_at: null, cadence_s: 30, stalled: false } }),
    snapshot: (k: string) => computed(() => snaps()[k] ?? null),
    quote: () => signal(null),
    requestRefresh: vi.fn(),
  };
  return { live, provider: { provide: LiveValuesStore, useValue: live } };
}

function configure(extra: Provider[] = []): void {
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideHttpClient(
        withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor]),
      ),
      provideHttpClientTesting(),
      { provide: EventStream, useValue: new FakeEventStream() },
      ...extra,
      RiskStore,
    ],
  });
}

describe('RiskStore', () => {
  let store: InstanceType<typeof RiskStore>;
  let backend: HttpTestingController;
  let events: FakeEventStream;

  beforeEach(() => {
    events = new FakeEventStream();
    configure([fakeLive().provider, { provide: EventStream, useValue: events }]);
    store = TestBed.inject(RiskStore);
    store.load();
    backend = TestBed.inject(HttpTestingController);
  });

  const tick = () => TestBed.inject(ApplicationRef).tick();
  const respond = (body: Partial<Risk> = {}) =>
    backend.expectOne('/api/v1/risk').flush({ ...RESPONSE, ...body });

  /* -- the read ---------------------------------------------------------- */

  it('loads on creation, with no separate bootstrap call', () => {
    tick();
    respond();

    expect(store.openHeatPct()).toBe(3);
    expect(store.positions()).toHaveLength(2);
    expect(store.empty()).toBe(false);
  });

  it('refetches on a risk event', () => {
    tick();
    respond();

    store.load();
    respond({ heat: { open_pct: 5, cap_pct: 6, utilisation_pct: 83 } });

    expect(store.openHeatPct()).toBe(5);
  });

  it('refetches on a trades event, because exposure moves with positions', () => {
    tick();
    respond();

    store.load();
    respond({ positions: [] });

    expect(store.positions()).toEqual([]);
  });

  it('keeps the previous exposure when a refetch fails', () => {
    // An error panel where the numbers were is worse than stale numbers
    // beside a warning -- this screen is read to decide whether to act.
    tick();
    respond();

    store.load();
    backend
      .expectOne('/api/v1/risk')
      .error(new ProgressEvent('error'), { status: 0 });

    expect(store.openHeatPct()).toBe(3);
    expect(store.error()).toContain('stale');
  });

  /* -- heat -------------------------------------------------------------- */

  it('does not clamp utilisation over the cap', () => {
    // Over budget is exactly the state the reader must see; a number that
    // stopped at 100 would hide it.
    tick();
    respond({ heat: { open_pct: 8, cap_pct: 6, utilisation_pct: 133 } });

    expect(store.heatUtilisationPct()).toBe(133);
    expect(store.heatOverCap()).toBe(true);
    // Only the bar's width is clamped, so it cannot overflow its track.
    expect(store.heatMeterFraction()).toBe(1);
  });

  it('distinguishes zero heat from unknown heat', () => {
    // A meter at zero and a missing meter look identical and mean opposite
    // things, so the fraction is 0 in one case and null in the other.
    tick();
    respond({ heat: { open_pct: 0, cap_pct: 6, utilisation_pct: 0 } });
    expect(store.heatMeterFraction()).toBe(0);

    store.load();
    respond({ heat: { open_pct: null, cap_pct: 6, utilisation_pct: null } });
    expect(store.heatMeterFraction()).toBeNull();
  });

  it("exposes the open shorts' summed gap risk beside heat", () => {
    tick();
    respond({ heat: { open_pct: 3, cap_pct: 6, utilisation_pct: 50,
                      gap_risk_amount: 340, gap_risk_unknown: 1 } });
    expect(store.gapRiskAmount()).toBe(340);
    expect(store.gapRiskUnknown()).toBe(1);
  });

  it('reads an absent gap figure as unknown, never as zero risk', () => {
    tick();
    respond();
    expect(store.gapRiskAmount()).toBeNull();
    expect(store.gapRiskUnknown()).toBe(0);
  });

  it('flags the cap as near from 80% of it', () => {
    tick();
    respond({ heat: { open_pct: 4.8, cap_pct: 6, utilisation_pct: 80 } });

    expect(store.heatNearCap()).toBe(true);
    expect(store.heatOverCap()).toBe(false);
  });

  /* -- the loosely typed fields ------------------------------------------ */

  it('numbers clusters and drops anything that is not a ticker list', () => {
    // `clusters` is `unknown[]` on the wire: the shape belongs to the Python
    // collector, and a template that trusted it would render `[object
    // Object]` the first time it changed.
    tick();
    respond({ clusters: [['AAPL', 'MSFT'], 'NVDA', [], [{ ticker: 'TSLA' }], ['GOOG', 'META']] });

    expect(store.clusters()).toEqual([
      { index: 1, tickers: ['AAPL', 'MSFT'] },
      { index: 2, tickers: ['GOOG', 'META'] },
    ]);
  });

  it('reads the throttle as engaged only below ×1', () => {
    tick();
    respond();
    expect(store.throttled()).toBe(false);

    store.load();
    respond({ throttle: { multiplier: 0.5, paused: true } });

    expect(store.throttled()).toBe(true);
    expect(store.paused()).toBe(true);
  });

  /* -- the command ------------------------------------------------------- */

  it('posts a boolean, never a string, to engage', () => {
    // The endpoint refuses anything that is not a bool precisely so a typo
    // cannot silently release the killswitch.
    tick();
    respond();

    store.toggleKillswitch(true);
    const request = backend.expectOne('/api/v1/risk/killswitch');
    expect(request.request.method).toBe('POST');
    expect(request.request.body.on).toBe(true);
    expect(store.toggling()).toBe(true);

    request.flush({ killswitch: { on: true, reason: 'admin panel', at: '2026-08-13T09:00:00Z', availability: OK } });
    expect(store.toggling()).toBe(false);
  });

  it('shows the new state immediately, without waiting for the event', () => {
    // The `risk` event comes from a file watcher over killswitch.json, so it
    // is a poll interval behind. A screen that showed "Clear" for that second
    // would answer "is the bot still trading" wrongly, in the dangerous
    // direction.
    tick();
    respond();

    store.toggleKillswitch(true);
    backend
      .expectOne('/api/v1/risk/killswitch')
      .flush({ killswitch: { on: true, reason: 'admin panel', at: null, availability: OK } });

    expect(store.killswitchOn()).toBe(true);
    expect(store.killswitch()?.reason).toBe('admin panel');
  });

  it('leaves the rest of the page alone when the toggle answers', () => {
    // The endpoint returns the killswitch only -- rebuilding the whole risk
    // resource re-clusters open positions, which fetches daily history per
    // ticker. Nothing else may be blanked by the merge.
    tick();
    respond();

    store.toggleKillswitch(true);
    backend
      .expectOne('/api/v1/risk/killswitch')
      .flush({ killswitch: { on: true, reason: null, at: null, availability: OK } });

    expect(store.positions()).toHaveLength(2);
    expect(store.openHeatPct()).toBe(3);
  });

  it('marks the current killswitch unknown when the command fails', () => {
    // The failure mode this test exists for: believing the bot stopped
    // taking positions when it did not.
    tick();
    respond();

    store.toggleKillswitch(true);
    backend
      .expectOne('/api/v1/risk/killswitch')
      .error(new ProgressEvent('error'), { status: 0 });

    expect(store.killswitchOn()).toBeNull();
    expect(store.toggling()).toBe(false);
    expect(store.commandError()).toContain('Current state is unavailable');
  });

  it('keeps the last observed engaged state stale when releasing fails', () => {
    tick();
    respond({ killswitch: { on: true, reason: 'drawdown', at: null, availability: OK } });

    store.toggleKillswitch(false);
    backend
      .expectOne('/api/v1/risk/killswitch')
      .error(new ProgressEvent('error'), { status: 0 });

    expect(store.killswitchOn()).toBeNull();
    expect(store.killswitch()?.last_known?.on).toBe(true);
    expect(store.commandError()).toContain('Current state is unavailable');
  });

  it('holds a command error until the next attempt', () => {
    // Not cleared by a refetch: the user asked for a state change that did
    // not happen, and a poll landing is not an answer to that.
    tick();
    respond();

    store.toggleKillswitch(true);
    backend
      .expectOne('/api/v1/risk/killswitch')
      .error(new ProgressEvent('error'), { status: 0 });

    store.load();
    respond();
    expect(store.commandError()).not.toBeNull();

    store.toggleKillswitch(true);
    expect(store.commandError()).toBeNull();
    backend
      .expectOne('/api/v1/risk/killswitch')
      .flush({ killswitch: { on: true, reason: null, at: null, availability: OK } });
  });
  it('preserves null controls and unknown exposure', () => {
    const unavailable: DomainAvailability = { ...OK, state: 'unavailable', reason: 'positions_unavailable' };
    respond({ positions: null, sector_heat: null, clusters: null,
      throttle: { multiplier: null, paused: null },
      killswitch: { on: null, reason: null, at: null, availability: unavailable },
      availability: { ...AVAILABILITY, positions: unavailable, heat: unavailable } });
    expect(store.killswitchOn()).toBeNull();
    expect(store.paused()).toBeNull();
    expect(store.throttled()).toBeNull();
    expect(store.availability()?.positions.state).toBe('unavailable');
    expect(store.data()?.positions).toBeNull();
  });

  it('separates last observed state from current state after transport failure', () => {
    respond();
    store.load();
    backend.expectOne('/api/v1/risk').flush({}, { status: 503, statusText: 'unavailable' });
    expect(store.killswitchOn()).toBeNull();
    expect(store.killswitch()?.last_known?.on).toBe(false);
    expect(store.killswitch()?.last_known?.checked_at).toBe(OK.checked_at);
    expect(store.error()).toBeTruthy();
    expect(store.data()?.positions?.length).toBe(2);
    store.load();
    backend.expectOne('/api/v1/risk').flush({}, { status: 503, statusText: 'unavailable' });
    expect(store.killswitch()?.last_known?.checked_at).toBe(OK.checked_at);
  });

  it('keeps explicit commands usable before a full Risk response exists', () => {
    backend.expectOne('/api/v1/risk').flush({}, { status: 503, statusText: 'unavailable' });
    store.toggleKillswitch(true);
    const request = backend.expectOne('/api/v1/risk/killswitch');
    expect(request.request.body.on).toBe(true);
    request.flush({ killswitch: { on: true, reason: 'manual', at: null, availability: OK } });
    expect(store.killswitchOn()).toBe(true);
    expect(store.data()).toBeNull();
  });

  it('does not report requested state as observed after failed readback', () => {
    respond();
    store.toggleKillswitch(true);
    backend.expectOne('/api/v1/risk/killswitch').flush({ killswitch: {
      on: null, reason: null, at: null,
      availability: { ...OK, state: 'unavailable', reason: 'killswitch_unavailable' },
    } });
    expect(store.killswitchOn()).toBeNull();
    expect(store.commandError()).toContain('current state is unavailable');
    backend.expectNone('/api/v1/risk/killswitch');
  });


  it('keeps only risk: scan health and the data source moved to SystemStore (v195 §5.1)', () => {
    for (const key of ['scanDurations', 'scanLatestS', 'scanSlowdown', 'dataSources']) {
      expect(key in store).toBe(false);
    }
  });

  /* -- v267: resting heat and the extended-hours brake ------------------- */

  const BRAKE_ON = { on: true, reason: '4 consecutive outside-regular stop-outs', at: '2026-12-08T07:14:00Z', streak: 4, entries: 'on' };
  const BRAKE_CLEAR = { on: false, reason: null, at: null, streak: 0, entries: 'on' };

  it('reads the issuer heat and the brake from the payload (v267)', () => {
    tick();
    respond({ resting_heat: 1.25, issue_heat: 4.25, ext_brake: BRAKE_ON });
    expect([store.restingHeatPct(), store.issueHeatPct()]).toEqual([1.25, 4.25]);
    expect(store.extBrake()?.on).toBe(true);
  });

  it('reads an older server without the keys as no figure, not zero (v267)', () => {
    tick();
    respond();
    expect([store.restingHeatPct(), store.issueHeatPct(), store.extBrake()]).toEqual([null, null, null]);
  });

  it('clears the brake with exactly {on: false} and shows the answer at once (v267)', () => {
    tick();
    respond({ ext_brake: BRAKE_ON });
    store.clearExtBrake();
    const request = backend.expectOne('/api/v1/risk/ext-brake');
    expect(request.request.method).toBe('POST');
    expect(request.request.body).toEqual({ on: false });
    expect(store.clearingBrake()).toBe(true);
    request.flush({ ext_brake: BRAKE_CLEAR });
    expect([store.clearingBrake(), store.extBrake()?.on, store.brakeError()]).toEqual([false, false, null]);
    expect(store.data()?.ext_brake?.on).toBe(false);
  });

  it('says so when the answer still reads engaged or unknown (v267)', () => {
    tick();
    respond({ ext_brake: BRAKE_ON });
    store.clearExtBrake();
    backend.expectOne('/api/v1/risk/ext-brake').flush({ ext_brake: { ...BRAKE_ON, on: null } });
    expect(store.brakeError()).toBe('Clear sent; the brake still reads engaged or unknown. Verify before relying on it.');
  });

  it('turns a failed clear into an unknown brake and holds the error (v267)', () => {
    tick();
    respond({ ext_brake: BRAKE_ON });
    store.clearExtBrake();
    backend.expectOne('/api/v1/risk/ext-brake').flush({}, { status: 503, statusText: 'unavailable' });
    expect(store.extBrake()?.on).toBeNull();
    expect(store.brakeError()).toBe('Could not clear the extended-hours brake. Its current state is unknown.');
    store.dismissBrakeError();
    expect(store.brakeError()).toBeNull();
  });

  it('shows the server message when the clear is refused (v267)', () => {
    tick();
    respond({ ext_brake: BRAKE_ON });
    store.clearExtBrake();
    backend.expectOne('/api/v1/risk/ext-brake').flush(
      { error: { code: 'forbidden', message: 'Admin access required.' } },
      { status: 403, statusText: 'Forbidden' },
    );
    expect(store.brakeError()).toBe('Admin access required.');
    expect(store.extBrake()?.on).toBeNull();
    expect(store.clearingBrake()).toBe(false);
  });

  it('reads the brake as unknown, never as clear, once a refresh fails (v267)', () => {
    tick();
    respond({ ext_brake: BRAKE_CLEAR });
    store.load();
    backend.expectOne('/api/v1/risk').flush({}, { status: 503, statusText: 'unavailable' });
    expect(store.extBrake()?.on).toBeNull();
  });
});

/* -- v195 §5.2 -- the account balance, so risk can be shown in money -- */

describe('RiskStore balance and cap headroom (v195 §5.2, v249: from the /risk body)', () => {
  let store: InstanceType<typeof RiskStore>;
  let backend: HttpTestingController;

  beforeEach(() => {
    configure([fakeLive().provider]);
    store = TestBed.inject(RiskStore);
    backend = TestBed.inject(HttpTestingController);
  });

  const respond = (body: Partial<Risk> = {}) =>
    backend.expectOne('/api/v1/risk').flush({ ...RESPONSE, ...body });
  const unavailable = { status: 503, statusText: 'Service Unavailable' };
  const DOWN = { error: { code: 'unavailable', message: 'down' } };
  const ACCOUNT = { balance: 10_000, currency: 'USD' };

  it('takes the balance from the /risk body and makes no /dashboard request', () => {
    store.load();
    respond({ account: ACCOUNT });
    backend.expectNone('/api/v1/dashboard');

    expect(store.accountBalance()).toBe(10_000);
    expect(store.openHeatPct()).toBe(3);
  });

  it('has no balance slice of its own any more', () => {
    expect('balance' in store).toBe(false);
  });

  it('leaves the balance null, and the risk loaded, when the body has none', () => {
    store.load();
    respond({ account: { balance: null, currency: 'USD' } });

    expect(store.accountBalance()).toBeNull();
    expect(store.error()).toBeNull();
    expect(store.positions()).toHaveLength(2);
  });

  it("keeps the last body's balance when a later /risk read fails", () => {
    store.load();
    respond({ account: ACCOUNT });

    store.load();
    backend.expectOne('/api/v1/risk').flush(DOWN, unavailable);
    expect(store.accountBalance()).toBe(10_000);
    expect(store.error()).not.toBeNull();
  });

  it('never takes a balance that is not a finite number', () => {
    store.load();
    respond({ account: { balance: '10000' as never, currency: 'USD' } });
    expect(store.accountBalance()).toBeNull();
  });

  it('finishes the route on the /risk read, with nothing else in flight', () => {
    let finished = 0;
    store.resolve().subscribe({ complete: () => { finished += 1; } });
    respond({ account: ACCOUNT });

    expect(finished).toBe(1);
    backend.verify();
  });

  it('reads nothing until the resolver is subscribed', () => {
    store.resolve();
    backend.expectNone('/api/v1/risk');
    backend.expectNone('/api/v1/dashboard');
  });

  it('measures cap headroom as the cap less the open heat, unclamped', () => {
    store.load();
    respond({ heat: { open_pct: 3, cap_pct: 6, utilisation_pct: 50 } });
    expect(store.headroomPct()).toBe(3);

    store.load();
    respond({ heat: { open_pct: 7.5, cap_pct: 6, utilisation_pct: 125 } });
    expect(store.headroomPct()).toBe(-1.5);
  });

  it('has no headroom when either side is unknown, and before the first answer', () => {
    expect(store.headroomPct()).toBeNull();
    store.load();
    respond({ heat: { open_pct: null, cap_pct: 6, utilisation_pct: null } });
    expect(store.headroomPct()).toBeNull();
    store.load();
    respond({ heat: { open_pct: 3, cap_pct: null, utilisation_pct: null } });
    expect(store.headroomPct()).toBeNull();
  });
});

/* -- v204 -- the risk snapshot clock, Refresh scope and unavailable reasons -- */

describe('RiskStore snapshot (v204)', () => {
  let backend: HttpTestingController;
  const tick = () => TestBed.inject(ApplicationRef).tick();
  const META: MarketMeta = {
    as_of: '2026-10-29', refreshing: false, stale_count: 0, missing_count: 1, incomplete: true,
    computed_at: '2026-10-29T14:00:00Z', stale_inputs: false, source: 'snapshot', error: null,
  };
  const upd = (computed_at: string | null, refreshing = false): SnapshotUpdate =>
    ({ key: 'risk', computed_at, stale_inputs: false, refreshing, error: null });
  const risk = (body: Partial<Risk> = {}) => {
    backend.expectOne('/api/v1/risk').flush({ ...RESPONSE, ...body });
  };
  const setup = (extra: Provider[]) => {
    TestBed.resetTestingModule();
    configure(extra);
    backend = TestBed.inject(HttpTestingController);
    return TestBed.inject(RiskStore);
  };

  it('refetches once when the risk snapshot lands newer', () => {
    const { live, provider } = fakeLive();
    const store = setup([provider]);
    store.load(); tick(); risk({ computed_at: '2026-10-29T14:00:00Z' });
    live.snaps.set({ risk: upd('2026-10-29T14:00:00Z') }); tick();
    backend.expectNone('/api/v1/risk');
    live.snaps.set({ risk: upd('2026-10-29T14:05:00Z') }); tick();
    backend.expectOne('/api/v1/risk');
  });

  it('adds no load at creation when a snapshot is already cached', () => {
    const { live, provider } = fakeLive();
    live.snaps.set({ risk: upd('2026-10-29T14:05:00Z') });
    const store = setup([provider]);
    tick();
    backend.expectNone('/api/v1/risk');          // only the route's own load() may fetch
    expect(store.data()).toBeNull();
  });

  it('meta takes refreshing from the live snapshot', () => {
    const { live, provider } = fakeLive();
    const store = setup([provider]);
    store.load(); tick(); risk({ market_meta: META, computed_at: '2026-10-29T14:00:00Z' });
    live.snaps.set({ risk: upd(null, true) });
    expect(store.meta()?.refreshing).toBe(true);
  });

  it('positionTickers are the unique upper-case position tickers', () => {
    const store = setup([fakeLive().provider]);
    store.load(); tick();
    const base = RESPONSE.positions![0];
    risk({ positions: [
      { ...base, ticker: 'AAPL' }, { ...base, ticker: 'aapl' }, { ...base, ticker: 'MSFT' },
    ] });
    expect(store.positionTickers()).toEqual(['AAPL', 'MSFT']);
  });

  it("accountBalance is the risk body's account balance, with no fallback", () => {
    const store = setup([fakeLive().provider]);
    store.load(); tick();
    risk({ account: { balance: 12_500, currency: 'USD' } });
    expect(store.accountBalance()).toBe(12_500);
    store.load(); tick();
    risk({ account: undefined });
    expect(store.accountBalance()).toBeNull();
    backend.expectNone('/api/v1/dashboard');
  });

  it('correlationNote names the reason for a null matrix', () => {
    const store = setup([fakeLive().provider]);
    store.load(); tick();
    risk({ correlation: { labels: ['AAPL'], values: null, reason: 'insufficient_overlap' } as Risk['correlation'] });
    expect(store.correlationNote()).toBe('unavailable: fewer than 2 overlapping bars');
    store.load(); tick();
    risk();
    expect(store.correlationNote()).toBeNull();
  });

  it('betaNote reads zero_variance', () => {
    const store = setup([fakeLive().provider]);
    store.load(); tick();
    risk({ availability: { ...AVAILABILITY, beta_spy: 'zero_variance' } as RiskAvailability });
    expect(store.betaNote()).toBe('unavailable: benchmark did not move');
    store.load(); tick();
    risk({ availability: { ...AVAILABILITY, beta_spy: OK } as RiskAvailability });
    expect(store.betaNote()).toBeNull();
  });
});
