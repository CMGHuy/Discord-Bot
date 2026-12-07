import { TestBed } from '@angular/core/testing';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';

import { PageMemoryService } from '../../routing/page-memory.service';
import { LiveValuesStore } from '../../stores/live-values.store';
import { RiskStore } from '../../stores/risk.store';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { FakeLiveValues } from '../../testing/fake-live-values';
import { expectSameFromMemory, goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { Risk } from './risk';

const OK = { state: 'ok', checked_at: '2026-11-26T12:00:00Z', reason: null };
const RISK = {
  heat: { open_pct: 3, cap_pct: 20, utilisation_pct: 15 },
  positions: [{ trade_id: 't1', ticker: 'AAPL', strategy: 'VWAP', shares: 10, entry: 100, stop_loss: 95, risk_pct: 3 }],
  sector_heat: [], clusters: [], throttle: { multiplier: 1, paused: false },
  killswitch: { on: false, reason: null, at: null, availability: OK },
  availability: { positions: OK, heat: OK, sector_heat: OK, clusters: OK, throttle: OK, killswitch: OK },
  scan_health: { latest_s: 1.2, slowdown: false },
  metrics: { var_95: { value: 0.031, n: 118 }, expected_shortfall_95: { value: 0.047, n: 118 },
    annualised_vol: { value: 0.148, n: 118 }, beta_spy: { value: 1.12, n: 118 }, sharpe_r: { value: 0.96, n: 782 },
    max_drawdown_r: { value: 8.4, n: 782 }, as_of: '2026-11-25', benchmark_symbol: 'SPY' },
  correlation: { labels: [], values: [] },
  market_meta: { as_of: '2026-11-26', refreshing: false, stale_count: 0, missing_count: 0, incomplete: false,
    computed_at: '2026-11-26T14:00:00Z', stale_inputs: false, source: 'snapshot', error: null },
  computed_at: '2026-11-26T14:00:00Z', lower_bound: [],
  account: { balance: 10_000, currency: 'USD' },
};

describe('Risk from page memory renders identically (v249 § 1, with the live overlay)', () => {
  beforeAll(() => installDialogPolyfill());
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    TestBed.configureTestingModule({ providers: goldenProviders() });
  });
  afterEach(() => vi.useRealTimers());

  it('the overlay patches the page from memory like a fresh one; the remembered body stays unpatched', async () => {
    const result = await expectSameFromMemory({
      key: '/risk', staleOn: (event) => event === 'risk' || event === 'trades', providers: [RiskStore], component: Risk,
      load: (injector) => injector.get(RiskStore).resolve(),
      setup: () => (TestBed.inject(LiveValuesStore) as unknown as FakeLiveValues)
        .setSnapshot('risk', { refreshing: true, computed_at: '2026-11-26T14:58:00Z' }),
      // The open background passes raise `loading` over the replayed data: that belongs
      // to the refresh, like the as-of mark.
      afterRender: (fixture) =>
        patchState(unprotected(fixture.componentRef.injector.get(RiskStore)), { loading: false }),
      respond: respondWith({ '/api/v1/risk': RISK }),
    });
    // The body says refreshing: false, so only the overlay can put this spinner there.
    const page = new DOMParser().parseFromString(result.memory, 'text/html');
    const snapshot = [...page.querySelectorAll('sb-market-value')]
      .find((el) => el.querySelector('.mv-value')?.textContent?.trim() === 'Risk snapshot');
    expect(snapshot?.querySelector('sb-spinner[label="Refreshing"]')).toBeTruthy();
    const memory = TestBed.inject(PageMemoryService);
    const body = memory.entryBody(memory.hit('/risk')!, '/api/v1/risk') as typeof RISK;
    expect(body.market_meta.refreshing).toBe(false);
  });
});
