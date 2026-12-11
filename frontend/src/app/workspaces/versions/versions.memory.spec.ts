import { TestBed } from '@angular/core/testing';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';

import { VersionsStore } from '../../stores/versions.store';
import { goldenProviders, respondWith } from '../../testing/page-memory-golden';
import { Versions } from './versions';
import { describePageMemoryContract } from '../../../testing/page-memory.contract';

const HISTORY = {
  generated_at: '2026-11-26 07:00:00 UTC', basis: 'Versions observed together in VERSION.json.',
  live: { ui: '1.2.0', bot: '1.1.2' }, stale: false, components: ['ui', 'bot'], current: { ui: '1.2.0', bot: '1.1.2' },
  releases: [
    { date: '2026-07-01', last_seen: '2026-07-04', commit: 'a1', subject: 'first', versions: { ui: '1.0.0', bot: '1.0.0' }, changed: ['ui', 'bot'] },
    { date: '2026-07-05', last_seen: '2026-07-31', commit: 'a2', subject: 'ui bumps', versions: { ui: '1.2.0', bot: '1.1.2' }, changed: ['ui', 'bot'] },
  ],
};

describePageMemoryContract('Versions', () => ({
  configure: () => {
    TestBed.configureTestingModule({ providers: goldenProviders() });
  },
  golden: {
    key: '/versions', staleOn: (event) => event === 'bot', providers: [VersionsStore], component: Versions,
    load: (injector) => injector.get(VersionsStore).resolve(),
    // The open background pass raises `loading` over the replayed data: that belongs to
    // the refresh, like the as-of mark.
    afterRender: (fixture) =>
      patchState(unprotected(fixture.componentRef.injector.get(VersionsStore)), { loading: false }),
    respond: respondWith({ '/api/v1/versions': HISTORY }),
  },
  memoryContains: ['1.2.0'],
}));
