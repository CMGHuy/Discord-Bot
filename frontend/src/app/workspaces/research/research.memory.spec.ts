import { TestBed } from '@angular/core/testing';
import { convertToParamMap } from '@angular/router';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';

import { ResearchStore, filtersFromParams } from '../../stores/research.store';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { Research } from './research';
import { describePageMemoryContract } from '../../../testing/page-memory.contract';

const REGISTRY = [{
  strategy: 'RSI', status: 'VALIDATED', n: 80, win_rate: 55, expectancy_r: 0.21, window: '2024-01..2025-06',
  run_date: '2026-08-01', live_n: 12, live_wr: 50, delta_vs_oos: -5, decayed: false, evidence_decay: 'fresh',
  gate_description: null, win_rate_series: [],
}];
// One row: an empty ledger is the whole page's empty state, which hides the registry too.
const LEDGER = {
  rows: [{
    id: 'v136-rs', date: '2026-10-06', hypothesis: 'RS gate lift', instrument: 'v2', n: 120, exp_r: 0.12,
    p: 0.03, verdict: 'PASS', record: 'docs/superpowers/results/x.md', q: 0.06, record_exists: true, record_kind: 'results',
  }],
  q_family_m: 1, verdicts: ['PASS'], instruments: ['v2'],
};

describePageMemoryContract('Research', () => ({
  configure: () => {
    installDialogPolyfill();
    TestBed.configureTestingModule({ providers: goldenProviders() });
  },
  golden: {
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
      '/api/v1/research/ledger': LEDGER,
      '/api/v1/analytics/registry': { registry: REGISTRY },
    }),
  },
  memoryContains: ['RSI', 'RS gate lift'],
}));
