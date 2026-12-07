import { TestBed } from '@angular/core/testing';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ReportsStore } from '../../stores/reports.store';
import { expectSameFromMemory, goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { ATTRIBUTION, ok } from '../../testing/report-fixtures';
import { Reports } from './reports';

describe('Reports from page memory renders identically (v249 § 1)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    TestBed.configureTestingModule({ providers: goldenProviders() });
  });
  afterEach(() => vi.useRealTimers());

  it('replays its route load into the same render', async () => {
    const result = await expectSameFromMemory({
      key: '/insights/reports', providers: [ReportsStore], component: Reports,
      load: (injector) => injector.get(ReportsStore).resolveTab('attribution'),
      // The open background pass raises `loading` over the replayed data: that belongs to
      // the refresh, like the as-of mark.
      afterRender: (fixture) =>
        patchState(unprotected(fixture.componentRef.injector.get(ReportsStore)), { loading: false }),
      respond: respondWith({ '/api/v1/reports/expectancy-attribution': ok(ATTRIBUTION) }),
    });
    // Taken from the body: an unapplied replay would not carry it.
    expect(result.memory).toContain('looks: 37');
  });
});
