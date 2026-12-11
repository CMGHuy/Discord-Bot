import { TestBed } from '@angular/core/testing';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';

import { ReportsStore } from '../../stores/reports.store';
import { goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { ATTRIBUTION, ok } from '../../testing/report-fixtures';
import { Reports } from './reports';
import { describePageMemoryContract } from '../../../testing/page-memory.contract';

describePageMemoryContract('Reports', () => ({
  configure: () => {
    TestBed.configureTestingModule({ providers: goldenProviders() });
  },
  golden: {
    key: '/insights/reports', providers: [ReportsStore], component: Reports,
    load: (injector) => injector.get(ReportsStore).resolveTab('attribution'),
    // The open background pass raises `loading` over the replayed data: that belongs to
    // the refresh, like the as-of mark.
    afterRender: (fixture) =>
      patchState(unprotected(fixture.componentRef.injector.get(ReportsStore)), { loading: false }),
    respond: respondWith({ '/api/v1/reports/expectancy-attribution': ok(ATTRIBUTION) }),
  },
  memoryContains: ['looks: 37'],
}));
