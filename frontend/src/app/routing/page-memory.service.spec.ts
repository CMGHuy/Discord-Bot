import { WritableSignal, provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { NavigationStart, Router } from '@angular/router';
import { Observable, Subject, defer, of } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { StreamState } from '../api/event-stream';
import {
  MemoryScope, PAGE_MEMORY_CAP, PAGE_MEMORY_TTL_MS, PageMemoryService, PageRecording,
  SHARED_READS, StalePredicate,
} from './page-memory.service';

const T0 = 1_000_000;
const TRADES = '/api/v1/trades';
const PERF = '/api/v1/analytics/performance?days=30';
const onTrades: StalePredicate = (event) => event === 'trades';

describe('PageMemoryService (v249)', () => {
  let memory: PageMemoryService;
  let routerEvents: Subject<unknown>;

  beforeEach(() => {
    // V249-5b subscribes to Router.events; the fake keeps this spec router-free.
    routerEvents = new Subject();
    TestBed.configureTestingModule({ providers: [{ provide: Router, useValue: { events: routerEvents } }] });
    memory = TestBed.inject(PageMemoryService);
  });
  afterEach(() => TestBed.resetTestingModule());

  /** One finished recording of `key`, every body landed at `at`. */
  const remember = (key: string, bodies: Record<string, unknown>, at = T0): PageRecording => {
    const recording = memory.beginRecording(key, onTrades);
    for (const [url, body] of Object.entries(bodies)) memory.recordBody(recording, url, body, at);
    recording.seal();
    return recording;
  };
  const bodyOf = (key: string, url: string): unknown => {
    const entry = memory.hit(key, T0);
    return entry ? memory.entryBody(entry, url) : undefined;
  };

  describe('the 60 s rule', () => {
    it('hits a fresh entry and answers a clone of each body', () => {
      remember('/trades', { [TRADES]: { rows: [1] } });
      const entry = memory.hit('/trades', T0 + PAGE_MEMORY_TTL_MS - 1)!;
      (memory.entryBody(entry, TRADES) as { rows: number[] }).rows.push(2);
      expect(memory.entryBody(entry, TRADES)).toEqual({ rows: [1] });
      expect(memory.entryBody(entry, '/api/v1/other')).toBeUndefined();
    });

    it('keeps the body as received, never the caller patching it afterwards', () => {
      const body = { price: 10 };
      memory.recordBody(memory.beginRecording('/risk', onTrades), '/api/v1/risk', body, T0);
      body.price = 11;
      expect(bodyOf('/risk', '/api/v1/risk')).toEqual({ price: 10 });
    });

    it('remembers a 404 answer with its status; a later 200 for the URL drops the status', () => {
      const DAY = '/api/v1/calendar/pnl/day?date=2026-09-27';
      const recording = memory.beginRecording('/calendar/2026-09-27', onTrades);
      memory.recordBody(recording, DAY, { error: { code: 'not_found' } }, T0, 404);
      memory.recordBody(recording, TRADES, { rows: [] }, T0);
      const entry = memory.hit('/calendar/2026-09-27', T0)!;
      expect(memory.entryStatus(entry, DAY)).toBe(404);
      expect(memory.entryBody(entry, DAY)).toEqual({ error: { code: 'not_found' } });
      expect(memory.entryStatus(entry, TRADES)).toBe(200);
      expect(memory.entryStatus(entry, '/api/v1/other')).toBe(200);
      memory.recordBody(recording, DAY, { day: 1 }, T0);
      expect(memory.entryStatus(entry, DAY)).toBe(200);
    });

    it('misses at exactly 60 s and drops the entry', () => {
      remember('/trades', { [TRADES]: {} });
      expect(memory.hit('/trades', T0 + PAGE_MEMORY_TTL_MS)).toBeNull();
      expect(memory.hit('/trades', T0)).toBeNull();
    });

    it('a stale entry is a miss whatever its age', () => {
      remember('/trades', { [TRADES]: {} });
      memory.markStale('analytics');
      expect(memory.hit('/trades', T0)).not.toBeNull();
      memory.markStale('trades');
      expect(memory.hit('/trades', T0)).toBeNull();
    });

    it('keeps at most PAGE_MEMORY_CAP entries, least recently used out', () => {
      for (let i = 0; i < PAGE_MEMORY_CAP; i++) remember(`/p${i}`, { [`/api/v1/p${i}`]: i });
      memory.hit('/p0', T0);
      remember('/extra', { '/api/v1/extra': 1 });
      expect(memory.hit('/p1', T0)).toBeNull();
      expect(memory.hit('/p0', T0)).not.toBeNull();
      expect(memory.hit('/extra', T0)).not.toBeNull();
    });
  });

  describe('late writes', () => {
    it('an open recording whose entry expired cannot bring its old bodies back as fresh', () => {
      const recording = memory.beginRecording('/trades', onTrades);
      memory.recordBody(recording, TRADES, { v: 1 }, T0);
      const later = T0 + PAGE_MEMORY_TTL_MS;
      expect(memory.hit('/trades', later)).toBeNull();
      memory.recordBody(recording, '/api/v1/other', { v: 2 }, later);
      expect(memory.hit('/trades', later)).toBeNull();
    });

    it('an entry recreated after LRU eviction keeps the age of its first body', () => {
      const recording = memory.beginRecording('/trades', onTrades);
      memory.recordBody(recording, TRADES, { v: 1 }, T0);
      for (let i = 0; i < PAGE_MEMORY_CAP; i++) remember(`/p${i}`, { [`/api/v1/p${i}`]: i });
      expect(memory.hit('/trades', T0)).toBeNull();
      memory.recordBody(recording, '/api/v1/other', { v: 2 }, T0 + 10);
      expect(memory.hit('/trades', T0 + 10)!.fetchedAt).toBe(T0);
      expect(memory.hit('/trades', T0 + PAGE_MEMORY_TTL_MS)).toBeNull();
    });

    it('a settled recording never recreates an evicted entry, which a stale mark could no longer reach', () => {
      const recording = remember('/trades', { [TRADES]: { v: 1 } });
      for (let i = 0; i < PAGE_MEMORY_CAP; i++) remember(`/p${i}`, { [`/api/v1/p${i}`]: i });
      memory.markStale('trades');
      memory.recordBody(recording, '/api/v1/other', { v: 2 }, T0);
      expect(memory.hit('/trades', T0)).toBeNull();
    });

    it('a clear during an in-flight recording keeps the cache empty', () => {
      const recording = memory.beginRecording('/trades', onTrades);
      const before = memory.generation();
      memory.clear();
      expect(memory.generation()).toBe(before + 1);
      memory.recordBody(recording, TRADES, {}, T0);
      expect(memory.hit('/trades', T0)).toBeNull();
    });

    it('a stale mark stops a recording already in flight; a newer one may write', () => {
      const old = memory.beginRecording('/trades', onTrades);
      memory.markStale('trades');
      memory.recordBody(old, TRADES, { v: 1 }, T0);
      expect(memory.hit('/trades', T0)).toBeNull();
      memory.recordBody(memory.beginRecording('/trades', onTrades), TRADES, { v: 2 }, T0);
      expect(bodyOf('/trades', TRADES)).toEqual({ v: 2 });
    });

    it('overlapping recordings of one key keep the newest', () => {
      const older = memory.beginRecording('/trades', onTrades);
      const newer = memory.beginRecording('/trades', onTrades);
      memory.recordBody(newer, TRADES, { v: 2 }, T0);
      memory.recordBody(older, TRADES, { v: 1 }, T0);
      expect(bodyOf('/trades', TRADES)).toEqual({ v: 2 });
    });
  });

  describe('discard', () => {
    it('forgets what the pass landed and refuses anything it lands later', () => {
      const recording = memory.beginRecording('/trades', onTrades);
      memory.recordBody(recording, TRADES, { v: 1 }, T0);
      memory.discard(recording);
      expect(memory.hit('/trades', T0)).toBeNull();
      memory.recordBody(recording, PERF, { n: 1 }, T0);
      expect(memory.hit('/trades', T0)).toBeNull();
    });

    it('leaves the entry and the writes of a newer pass of the page alone', () => {
      const older = memory.beginRecording('/trades', onTrades);
      const newer = memory.beginRecording('/trades', onTrades);
      memory.recordBody(newer, TRADES, { v: 2 }, T0);
      memory.discard(older);
      memory.recordBody(newer, PERF, { n: 2 }, T0);
      expect(bodyOf('/trades', TRADES)).toEqual({ v: 2 });
      expect(bodyOf('/trades', PERF)).toEqual({ n: 2 });
    });

    it('lets the next pass of the page write again', () => {
      memory.discard(memory.beginRecording('/trades', onTrades));
      remember('/trades', { [TRADES]: { v: 3 } });
      expect(bodyOf('/trades', TRADES)).toEqual({ v: 3 });
    });
  });

  describe('PageRecording.settled', () => {
    const watch = (recording: PageRecording): boolean[] => {
      const seen: boolean[] = [];
      recording.settled.subscribe((ok) => seen.push(ok));
      return seen;
    };

    it('settles true once sealed with nothing in flight', () => {
      const recording = memory.beginRecording('/x', onTrades);
      const seen = watch(recording);
      recording.track();
      recording.seal();
      expect(seen).toEqual([]);
      recording.untrack(true);
      expect(seen).toEqual([true]);
    });

    it('settles false when any request failed, and only once', () => {
      const recording = memory.beginRecording('/x', onTrades);
      const seen = watch(recording);
      recording.track(); recording.track(); recording.seal();
      recording.untrack(false); recording.untrack(true);
      recording.track(); recording.untrack(true);
      expect(seen).toEqual([false]);
    });

    it('a pass that needed no network settles at seal', () => {
      const recording = memory.beginRecording('/x', onTrades);
      const seen = watch(recording);
      recording.seal();
      expect(seen).toEqual([true]);
    });
  });

  describe('scopes', () => {
    it('within sets the scope for the subscribe and every notification, then restores it', () => {
      const scope: MemoryScope = { kind: 'record', recording: memory.beginRecording('/x', onTrades) };
      const source = new Subject<number>();
      const seen: unknown[] = [];
      memory.within(scope, new Observable<number>((subscriber) => {
        seen.push(memory.currentScope());
        return source.subscribe(subscriber);
      })).subscribe(() => seen.push(memory.currentScope()));
      expect(memory.currentScope()).toBeNull();
      source.next(1);
      expect(seen).toEqual([scope, scope]);
      expect(memory.currentScope()).toBeNull();
    });

    it('within sets the scope inside the error handler, then restores it', () => {
      const scope: MemoryScope = { kind: 'record', recording: memory.beginRecording('/x', onTrades) };
      const source = new Subject<number>();
      const seen: unknown[] = [];
      memory.within(scope, source).subscribe({ error: () => seen.push(memory.currentScope()) });
      source.error(new Error('boom'));
      expect(seen).toEqual([scope]);
      expect(memory.currentScope()).toBeNull();
    });

    it('within sets the scope inside the complete handler, then restores it', () => {
      const scope: MemoryScope = { kind: 'record', recording: memory.beginRecording('/x', onTrades) };
      const source = new Subject<number>();
      const seen: unknown[] = [];
      memory.within(scope, source).subscribe({ complete: () => seen.push(memory.currentScope()) });
      source.complete();
      expect(seen).toEqual([scope]);
      expect(memory.currentScope()).toBeNull();
    });

    it('unsubscribing the result unsubscribes the source', () => {
      const scope: MemoryScope = { kind: 'record', recording: memory.beginRecording('/x', onTrades) };
      let torndown = false;
      const subscription = memory.within(scope, new Observable<number>(() => () => { torndown = true; })).subscribe();
      expect(torndown).toBe(false);
      subscription.unsubscribe();
      expect(torndown).toBe(true);
    });

    it('a nested scope restores the outer one', () => {
      remember('/x', { '/api/v1/x': 1 });
      const outer: MemoryScope = { kind: 'record', recording: memory.beginRecording('/y', onTrades) };
      const inner: MemoryScope = { kind: 'replay', entry: memory.hit('/x', T0)! };
      const seen: unknown[] = [];
      memory.within(outer, defer(() => {
        memory.within(inner, of(1)).subscribe(() => seen.push(memory.currentScope()));
        seen.push(memory.currentScope());
        return of(undefined);
      })).subscribe();
      expect(seen).toEqual([inner, outer]);
    });
  });

  it('turning memory off empties it; nothing is served or written until it is back on', () => {
    remember('/trades', { [TRADES]: {} });
    memory.setEnabled(false);
    expect(memory.enabled()).toBe(false);
    expect(memory.hit('/trades', T0)).toBeNull();
    remember('/trades', { [TRADES]: {} });
    expect(memory.hit('/trades', T0)).toBeNull();
    memory.setEnabled(true);
    remember('/trades', { [TRADES]: {} });
    expect(memory.hit('/trades', T0)).not.toBeNull();
  });

  describe('shared reads', () => {
    it('lists performance alone, stale on analytics', () => {
      expect(SHARED_READS.map((read) => read.path)).toEqual(['/api/v1/analytics/performance']);
      expect(memory.sharedReadFor(PERF)?.staleOn('analytics')).toBe(true);
      expect(memory.sharedReadFor(PERF)?.staleOn('trades')).toBe(false);
      expect(memory.sharedReadFor(TRADES)).toBeNull();
      expect(memory.sharedTicket(TRADES)).toBe(0);
    });

    it('answers a clone under 60 s, keyed by the full URL, and misses at 60 s', () => {
      memory.recordShared(PERF, { n: 1 }, memory.sharedTicket(PERF), T0);
      (memory.sharedHit(PERF, T0 + 1) as { n: number }).n = 9;
      expect(memory.sharedHit(PERF, T0 + 1)).toEqual({ n: 1 });
      expect(memory.sharedHit('/api/v1/analytics/performance?days=90', T0)).toBeUndefined();
      expect(memory.sharedHit(PERF, T0 + PAGE_MEMORY_TTL_MS)).toBeUndefined();
    });

    it('an older response landing after a newer one never overwrites it', () => {
      const older = memory.sharedTicket(PERF);
      const newer = memory.sharedTicket(PERF);
      memory.recordShared(PERF, { n: 2 }, newer, T0);
      memory.recordShared(PERF, { n: 1 }, older, T0);
      expect(memory.sharedHit(PERF, T0)).toEqual({ n: 2 });
    });

    it('a clear or an analytics event drops shared reads and kills tickets in flight', () => {
      const beforeClear = memory.sharedTicket(PERF);
      memory.clear();
      memory.recordShared(PERF, { n: 1 }, beforeClear, T0);
      expect(memory.sharedHit(PERF, T0)).toBeUndefined();
      memory.recordShared(PERF, { n: 2 }, memory.sharedTicket(PERF), T0);
      memory.markStale('trades');
      expect(memory.sharedHit(PERF, T0)).toEqual({ n: 2 });
      const beforeStale = memory.sharedTicket(PERF);
      memory.markStale('analytics');
      expect(memory.sharedHit(PERF, T0)).toBeUndefined();
      memory.recordShared(PERF, { n: 3 }, beforeStale, T0);
      expect(memory.sharedHit(PERF, T0)).toBeUndefined();
    });

    it('memory off serves and writes no shared read', () => {
      memory.recordShared(PERF, { n: 1 }, memory.sharedTicket(PERF), T0);
      memory.setEnabled(false);
      expect(memory.sharedHit(PERF, T0)).toBeUndefined();
      memory.recordShared(PERF, { n: 2 }, memory.sharedTicket(PERF), T0);
      memory.setEnabled(true);
      expect(memory.sharedHit(PERF, T0)).toBeUndefined();
    });

    it('keeps at most PAGE_MEMORY_CAP shared reads, apart from page entries', () => {
      for (let i = 0; i <= PAGE_MEMORY_CAP; i++) {
        const url = `/api/v1/analytics/performance?days=${i}`;
        memory.recordShared(url, i, memory.sharedTicket(url), T0);
      }
      remember('/trades', { [TRADES]: {} });
      expect(memory.sharedHit('/api/v1/analytics/performance?days=0', T0)).toBeUndefined();
      expect(memory.sharedHit(`/api/v1/analytics/performance?days=${PAGE_MEMORY_CAP}`, T0)).toBe(PAGE_MEMORY_CAP);
      expect(memory.hit('/trades', T0)).not.toBeNull();
    });
  });

  describe('the served mark', () => {
    it('shows updating, reads failed on a failed settle, clears on a clean one', () => {
      memory.showServed('/trades', T0);
      expect(memory.served()).toEqual({ key: '/trades', fetchedAt: T0, status: 'updating' });
      memory.settleServed('/risk', false);
      expect(memory.served()?.status).toBe('updating');
      memory.settleServed('/trades', false);
      expect(memory.served()).toEqual({ key: '/trades', fetchedAt: T0, status: 'failed' });
      memory.markServedUpdating('/trades');
      expect(memory.served()?.status).toBe('updating');
      memory.settleServed('/trades', true);
      expect(memory.served()).toBeNull();
    });

    it('a retry for another key, or with no mark shown, changes nothing', () => {
      memory.showServed('/trades', T0);
      memory.settleServed('/trades', false);
      memory.markServedUpdating('/risk');
      expect(memory.served()).toEqual({ key: '/trades', fetchedAt: T0, status: 'failed' });
      memory.clearServed();
      memory.markServedUpdating('/trades');
      expect(memory.served()).toBeNull();
    });

    it('a clear removes the mark', () => {
      memory.showServed('/trades', T0);
      memory.clear();
      expect(memory.served()).toBeNull();
    });

    it('a navigation elsewhere removes the mark; a reload of the same URL keeps it', () => {
      memory.showServed('/trades?page=2', T0);
      routerEvents.next(new NavigationStart(1, '/trades?page=2'));
      expect(memory.served()).not.toBeNull();
      routerEvents.next(new NavigationStart(2, '/risk'));
      expect(memory.served()).toBeNull();
    });
  });
});

describe('PageMemoryService follows the event stream (v249 § 5, § 7)', () => {
  let memory: PageMemoryService;
  let state: WritableSignal<StreamState>;
  let reconnects: Subject<void>;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [
      provideZonelessChangeDetection(),
      { provide: Router, useValue: { events: new Subject() } },
    ] });
    memory = TestBed.inject(PageMemoryService);
    state = signal<StreamState>('live');
    reconnects = new Subject<void>();
    memory.followStream({ state, reconnects });
  });
  afterEach(() => TestBed.resetTestingModule());

  const remember = (key = '/trades'): void => {
    const recording = memory.beginRecording(key, () => false);
    memory.recordBody(recording, `/api/v1${key}`, { key });
    recording.seal();
  };

  it('empties on every reconnect, bumping the generation', () => {
    remember();
    const before = memory.generation();
    reconnects.next();
    expect(memory.hit('/trades')).toBeNull();
    expect(memory.generation()).toBe(before + 1);
  });

  it('serves nothing from the moment the stream degrades, empties, and stays off until the next resync', () => {
    remember();
    const before = memory.generation();
    state.set('degraded');
    expect(memory.enabled()).toBe(false);
    expect(memory.hit('/trades')).toBeNull();
    TestBed.tick();
    expect(memory.generation()).toBe(before + 1); // emptied by the outage itself, not the resync
    state.set('connecting'); // the 30 s recovery attempt
    remember('/risk');
    expect(memory.hit('/risk')).toBeNull();
    state.set('live');
    expect(memory.enabled()).toBe(false); // live frames before the resync
    reconnects.next();
    expect(memory.enabled()).toBe(true);
    expect(memory.hit('/trades')).toBeNull(); // emptied on entering degraded
    remember('/risk');
    expect(memory.hit('/risk')).not.toBeNull();
  });

  it('a recording begun before an outage never writes after it', () => {
    const recording = memory.beginRecording('/trades', () => false);
    state.set('degraded');
    TestBed.tick();
    state.set('live');
    reconnects.next();
    memory.recordBody(recording, '/api/v1/trades', {});
    expect(memory.hit('/trades')).toBeNull();
  });

  it('follows one stream only: a second call is ignored', () => {
    memory.followStream({ state: signal<StreamState>('degraded'), reconnects: new Subject<void>() });
    expect(memory.enabled()).toBe(true);
  });
});
