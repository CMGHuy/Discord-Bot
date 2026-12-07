import { TestBed } from '@angular/core/testing';
import { convertToParamMap } from '@angular/router';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { afterEach, beforeAll, beforeEach, describe, it, vi } from 'vitest';

import { ResearchStore, filtersFromParams } from '../../stores/research.store';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { expectSameFromMemory, goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { Research } from './research';

const REGISTRY = [{
  strategy: 'RSI', status: 'VALIDATED', n: 80, win_rate: 55, expectancy_r: 0.21, window: '2024-01..2025-06',
  run_date: '2026-08-01', live_n: 12, live_wr: 50, delta_vs_oos: -5, decayed: false, evidence_decay: 'fresh',
  gate_description: null, win_rate_series: [],
}];

describe('Research from page memory renders identically (v249 § 1)', () => {
  beforeAll(() => installDialogPolyfill());
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    TestBed.configureTestingModule({ providers: goldenProviders() });
  });
  afterEach(() => vi.useRealTimers());

  it('replays its route load into the same render', async () => {
    await expectSameFromMemory({
      key: '/insights/research', providers: [ResearchStore], component: Research,
      load: (injector) => {
        const store = injector.get(ResearchStore);
        store.hydrate(filtersFromParams(convertToParamMap({})));
        return store.ensureLoaded();
      },
      // The open background pass raises `loading` over the replayed data: that belongs to
      // the refresh, like the as-of mark.
      afterRender: (fixture) =>
        patchState(unprotected(fixture.componentRef.injector.get(ResearchStore)), { loading: false }),
      respond: respondWith({
        '/api/v1/research/ledger': { rows: [], q_family_m: 0, verdicts: [], instruments: [] },
        '/api/v1/analytics/registry': { registry: REGISTRY },
      }),
    });
  });
});
