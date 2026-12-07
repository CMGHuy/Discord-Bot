import { TestBed } from '@angular/core/testing';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { SystemStore } from '../../stores/system.store';
import { expectSameFromMemory, goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { System } from './system';

describe('System from page memory renders identically (v249 § 1)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    TestBed.configureTestingModule({ providers: goldenProviders() });
  });
  afterEach(() => vi.useRealTimers());

  it('replays its route load into the same render', async () => {
    const result = await expectSameFromMemory({
      key: '/system?tab=logs', providers: [SystemStore], component: System,
      setup: (fixture) => fixture.componentRef.setInput('tab', 'logs'),
      load: (injector) => injector.get(SystemStore).resolveTab('logs'),
      // The open background pass raises `logsLoading` over the replayed data: that belongs
      // to the refresh, like the as-of mark.
      afterRender: (fixture) =>
        patchState(unprotected(fixture.componentRef.injector.get(SystemStore)), { logsLoading: false }),
      respond: respondWith({
        '/api/v1/system/logs': { source: 'bot', lines: 500, path: 'logs/bot.log', content: 'started' },
      }),
    });
    // Taken from the body: an unapplied replay would not carry it.
    expect(result.memory).toContain('started');
  });
});
