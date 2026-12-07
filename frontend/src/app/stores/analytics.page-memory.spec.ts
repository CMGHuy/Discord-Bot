import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { computed, provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';
import { Subject } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { EventName, EventStream } from '../api/event-stream';
import { FreshRequestService } from '../api/fresh-request.service';
import { errorInterceptor, freshInterceptor } from '../api/interceptors';
import { PageLoader } from '../routing/page-loader.service';
import { pageMemoryInterceptor } from '../routing/page-memory.interceptor';
import { PAGE_MEMORY_TTL_MS, PageMemoryService } from '../routing/page-memory.service';
import { AnalyticsStore, AnalyticsTab } from './analytics.store';
import { LiveValuesStore } from './live-values.store';

const PERF = '/api/v1/analytics/performance';
const T0 = Date.parse('2026-11-26T15:00:00Z');
const STALE_ON = (event: EventName): boolean => event === 'analytics';

describe('Analytics reads /analytics/performance once per scope across its tabs (v249)', () => {
  let store: InstanceType<typeof AnalyticsStore>;
  let backend: HttpTestingController;
  let loader: PageLoader;

  beforeEach(async () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(T0);
    TestBed.configureTestingModule({ providers: [
      provideZonelessChangeDetection(),
      provideHttpClient(withInterceptors([errorInterceptor, freshInterceptor, pageMemoryInterceptor])),
      provideHttpClientTesting(),
      // Live stream; V249-14 makes PageMemoryService read `state` and `reconnects`.
      { provide: EventStream, useValue: {
        changes: () => signal(0).asReadonly(), state: signal('live'), raised: new Subject<EventName>(),
        reconnects: new Subject<void>(), pollInterest: () => () => undefined,
      } },
      { provide: LiveValuesStore, useValue: {
        snaps: signal({}), status: signal(null), snapshot: () => computed(() => null),
        quote: () => signal(null), requestRefresh: vi.fn(),
      } },
      AnalyticsStore,
    ] });
    // Two navigations end the boot phase, whose GETs are all fresh (v171 D2) and skip memory.
    const fresh = TestBed.inject(FreshRequestService);
    const router = TestBed.inject(Router);
    await router.navigateByUrl('/?boot=1');
    await router.navigateByUrl('/?boot=2');
    expect(fresh.isBootPhase()).toBe(false);
    store = TestBed.inject(AnalyticsStore);
    backend = TestBed.inject(HttpTestingController);
    loader = TestBed.inject(PageLoader);
  });

  afterEach(() => vi.useRealTimers());

  /** Open a tab the way `startRoute` does: its own page key, through PageLoader. */
  const openTab = (tab: AnalyticsTab, query = ''): void => {
    loader.open({ key: `/insights/analytics?tab=${tab}${query}`, staleOn: STALE_ON }, () => store.resolveTab(tab)).subscribe();
  };
  /** Answer every open request; return how many were performance reads. */
  const settle = (): number => {
    const open = backend.match(() => true);
    for (const req of open) {
      const url = req.request.url;
      req.flush(url === PERF ? { n: 34 } : url.endsWith('/by-dimension') ? { blocks: {} } : {});
    }
    return open.filter((req) => req.request.url === PERF).length;
  };

  it('Overview, Attribution, Execution and Edge inside 60 s cost one performance request', () => {
    openTab('overview');
    expect(settle()).toBe(1);
    for (const tab of ['attribution', 'execution', 'edge'] as const) {
      openTab(tab);
      expect(settle()).toBe(0);
      expect(store.performance()?.n).toBe(34);
    }
  });

  it('reads it again once the shared entry is 60 s old', () => {
    openTab('overview');
    settle();
    vi.setSystemTime(T0 + PAGE_MEMORY_TTL_MS);
    openTab('edge');
    expect(settle()).toBe(1);
  });

  it('reads it again after an analytics event', () => {
    openTab('overview');
    settle();
    TestBed.inject(PageMemoryService).markStale('analytics');
    openTab('execution');
    expect(settle()).toBe(1);
  });

  it('reads it again for another scope: the shared key is the request URL', () => {
    openTab('overview');
    settle();
    store.hydrate({ ledger: 'both' });
    openTab('edge', '&ledger=both');
    expect(settle()).toBe(1);
  });

  it("never answers the snapshot follower's reload from memory", () => {
    openTab('overview');
    settle();
    store.reload('performance');
    expect(backend.match((req) => req.url === PERF)).toHaveLength(1);
  });
});
