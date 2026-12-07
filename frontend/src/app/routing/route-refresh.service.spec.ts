import { WritableSignal, signal } from '@angular/core';
import { Router } from '@angular/router';
import { TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { EVENT_NAMES, EventName, EventStream, StreamState } from '../api/event-stream';
import { PageMemoryService, StalePredicate } from './page-memory.service';
import { RouteLoadingService, BACKGROUND_REFRESH_INFO } from './route-loading.service';
import { RefreshPredicate, routeData } from './route-metadata';
import { EVENT_MIN_INTERVAL_MS, RouteRefreshService } from './route-refresh.service';

describe('RouteRefreshService', () => {
  let raised: Subject<EventName>;
  let navigateByUrl: ReturnType<typeof vi.fn>;
  let streamState: WritableSignal<StreamState>;
  let reconnects: Subject<void>;
  let interests: ((event: EventName) => boolean)[];
  /** The route on screen: tests swap its `data` to simulate a route change. */
  let leaf: { data: Record<string | symbol, unknown>; firstChild: null };

  const start = (refreshOn: RefreshPredicate, url = '/dashboard', pending = false) => {
    raised = new Subject<EventName>();
    navigateByUrl = vi.fn();
    streamState = signal<StreamState>('live');
    reconnects = new Subject<void>();
    interests = [];
    leaf = { data: routeData('Page', refreshOn), firstChild: null };
    const router = { url, events: new Subject(), navigateByUrl,
      routerState: { snapshot: { root: { data: {}, firstChild: leaf } } } };
    const pollInterest = (accepts: (event: EventName) => boolean) => {
      interests.push(accepts);
      return () => undefined;
    };
    TestBed.configureTestingModule({ providers: [
      { provide: Router, useValue: router },
      { provide: EventStream, useValue: { raised, state: streamState, reconnects, pollInterest } },
      { provide: RouteLoadingService, useValue: { pending: () => pending } },
    ] });
    TestBed.inject(RouteRefreshService);
  };

  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    TestBed.resetTestingModule();
    vi.useRealTimers();
  });

  it('coalesces relevant events and reloads the current URL once', () => {
    start((event) => event === 'trades' || event === 'account');
    raised.next('trades'); raised.next('account');
    vi.advanceTimersByTime(299);
    expect(navigateByUrl).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(navigateByUrl).toHaveBeenCalledWith('/dashboard', { onSameUrlNavigation: 'reload', replaceUrl: true, info: BACKGROUND_REFRESH_INFO });
  });

  it('limits only scan, to 5 s (v206)', () => {
    expect(EVENT_MIN_INTERVAL_MS).toEqual({ scan: 5000 });
  });

  it('reloads a scan-driven route at most once per 5 s while a scan raises scan every second', () => {
    start((event) => event === 'scan', '/system/scan');
    const at: number[] = [];
    navigateByUrl.mockImplementation(() => at.push(Date.now()));
    const t0 = Date.now();
    for (let second = 0; second < 10; second++) {
      raised.next('scan');
      vi.advanceTimersByTime(1000);
    }
    vi.advanceTimersByTime(10_000);
    // Leading at 0 s, then one trailing reload per 5 s window: 0.3, 5.3, 10.3 s.
    expect(at.map((t) => t - t0)).toEqual([300, 5300, 10_300]);
  });

  it('never drops the last scan of a burst: it lands at the end of the window', () => {
    start((event) => event === 'scan', '/system/scan');
    raised.next('scan');
    vi.advanceTimersByTime(1000);
    raised.next('scan');
    vi.advanceTimersByTime(4299);
    expect(navigateByUrl).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(1);
    expect(navigateByUrl).toHaveBeenCalledTimes(2);
  });

  it('keeps the plain 300 ms debounce for every other event', () => {
    start((event) => event === 'trades', '/trades');
    raised.next('trades');
    vi.advanceTimersByTime(1000);
    raised.next('trades');
    vi.advanceTimersByTime(300);
    expect(navigateByUrl).toHaveBeenCalledTimes(2);
  });

  it('a held-back scan does not hold back another event', () => {
    start((event) => event === 'scan' || event === 'bot', '/system/providers');
    raised.next('scan');
    vi.advanceTimersByTime(1000);
    raised.next('scan'); // held until 5 s
    raised.next('bot');
    vi.advanceTimersByTime(300);
    expect(navigateByUrl).toHaveBeenCalledTimes(2); // 0.3 s (scan) and 1.3 s (bot)
  });

  it('cancels a pending scan when the service is destroyed', () => {
    start((event) => event === 'scan', '/system/scan');
    raised.next('scan');
    vi.advanceTimersByTime(1000);
    raised.next('scan');
    TestBed.resetTestingModule();
    vi.advanceTimersByTime(10_000);
    expect(navigateByUrl).toHaveBeenCalledTimes(1);
  });

  describe('page memory (v249)', () => {
    /** A remembered page `key`, recorded now (fake timers keep `now` fixed). */
    const remember = (key: string, staleOn: StalePredicate): PageMemoryService => {
      const memory = TestBed.inject(PageMemoryService);
      const recording = memory.beginRecording(key, staleOn);
      memory.recordBody(recording, `/api/v1${key}`, {});
      recording.seal();
      return memory;
    };

    it('an event marks a page that is not on screen stale: its next visit misses', () => {
      start(() => false, '/dashboard');
      const memory = remember('/trades', (event) => event === 'trades');
      remember('/risk', (event) => event === 'risk');
      raised.next('trades');
      expect(memory.hit('/trades')).toBeNull();
      expect(memory.hit('/risk')).not.toBeNull();
      vi.advanceTimersByTime(300);
      expect(navigateByUrl).not.toHaveBeenCalled();
    });

    it('marks every raised event, even a scan the 5 s throttle holds back', () => {
      start((event) => event === 'scan', '/system/scan');
      const markStale = vi.spyOn(TestBed.inject(PageMemoryService), 'markStale');
      raised.next('scan');
      raised.next('scan');
      expect(markStale.mock.calls).toEqual([['scan'], ['scan']]);
    });

    it('marks while a navigation is pending, though the reload is skipped', () => {
      start((event) => event === 'trades', '/trades', true);
      const memory = remember('/trades', (event) => event === 'trades');
      raised.next('trades');
      vi.advanceTimersByTime(300);
      expect(navigateByUrl).not.toHaveBeenCalled();
      expect(memory.hit('/trades')).toBeNull();
    });

    it('a mutation refresh empties page memory', () => {
      start(() => false);
      const memory = remember('/trades', () => false);
      const before = memory.generation();
      TestBed.inject(RouteRefreshService).requestMutationRefresh();
      expect(memory.generation()).toBe(before + 1);
      expect(memory.hit('/trades')).toBeNull();
    });
  });

  describe('degraded stream (v249 § 5)', () => {
    const remember = (key = '/trades'): PageMemoryService => {
      const memory = TestBed.inject(PageMemoryService);
      const recording = memory.beginRecording(key, () => false);
      memory.recordBody(recording, `/api/v1${key}`, {});
      recording.seal();
      return memory;
    };

    it('registers one poll interest: the refreshOn of the route on screen', () => {
      start((event) => event === 'trades');
      expect(interests).toHaveLength(1);
      expect(EVENT_NAMES.filter(interests[0])).toEqual(['trades']);
    });

    it('follows a route change without registering again', () => {
      start((event) => event === 'trades');
      leaf.data = routeData('Risk', (event) => event === 'risk' || event === 'trades');
      expect(EVENT_NAMES.filter(interests[0]).sort()).toEqual(['risk', 'trades']);
      expect(interests).toHaveLength(1);
    });

    it('polls nothing for a route without resolver data', () => {
      start(() => true);
      leaf.data = {};
      expect(EVENT_NAMES.some(interests[0])).toBe(false);
    });

    it('a reconnect empties page memory', () => {
      start(() => false);
      const memory = remember();
      reconnects.next();
      expect(memory.hit('/trades')).toBeNull();
    });

    it('page memory serves nothing while the stream is degraded', () => {
      start(() => false);
      const memory = remember();
      streamState.set('degraded');
      expect(memory.enabled()).toBe(false);
      expect(memory.hit('/trades')).toBeNull();
    });
  });
});
