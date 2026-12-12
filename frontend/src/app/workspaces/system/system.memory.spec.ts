import { TestBed } from '@angular/core/testing';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';

import { SystemStore } from '../../stores/system.store';
import { goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { System } from './system';
import { describePageMemoryContract } from '../../../testing/page-memory.contract';

describePageMemoryContract('System', () => ({
  configure: () => {
    TestBed.configureTestingModule({ providers: goldenProviders() });
  },
  golden: {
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
  },
  memoryContains: ['started'],
}));
