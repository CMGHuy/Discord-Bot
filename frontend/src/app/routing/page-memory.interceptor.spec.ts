import { HttpClient, HttpErrorResponse, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';
import { Subject, switchMap } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { FRESH_HEADER } from '../api/fresh-request.service';
import { pageMemoryInterceptor } from './page-memory.interceptor';
import { MemoryScope, PAGE_MEMORY_TTL_MS, PageEntry, PageMemoryService, PageRecording } from './page-memory.service';

const TRADES = '/api/v1/trades?page=2';
const OTHER = '/api/v1/trades/summary';
const PERF = '/api/v1/analytics/performance?days=30';

describe('pageMemoryInterceptor (v249)', () => {
  let http: HttpClient;
  let backend: HttpTestingController;
  let memory: PageMemoryService;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [
      provideZonelessChangeDetection(),
      provideHttpClient(withInterceptors([pageMemoryInterceptor])),
      provideHttpClientTesting(),
      { provide: Router, useValue: { events: new Subject() } },
    ] });
    http = TestBed.inject(HttpClient);
    backend = TestBed.inject(HttpTestingController);
    memory = TestBed.inject(PageMemoryService);
  });
  afterEach(() => {
    vi.useRealTimers();
    backend.verify();
  });

  const record = (key = '/trades'): { recording: PageRecording; scope: MemoryScope } => {
    const recording = memory.beginRecording(key, () => false);
    return { recording, scope: { kind: 'record', recording } };
  };
  const settledOf = (recording: PageRecording): boolean[] => {
    const seen: boolean[] = [];
    recording.settled.subscribe((ok) => seen.push(ok));
    return seen;
  };
  const getIn = (scope: MemoryScope, url: string, headers: Record<string, string> = {}): unknown[] => {
    const seen: unknown[] = [];
    memory.within(scope, http.get(url, { headers })).subscribe({ next: (body) => seen.push(body), error: () => undefined });
    return seen;
  };
  /** A page whose load issued one GET of `url`, answered with `body`. */
  const rememberPage = (key: string, url: string, body: object): PageEntry => {
    const { recording, scope } = record(key);
    getIn(scope, url);
    recording.seal();
    backend.expectOne(url).flush(body);
    return memory.hit(key)!;
  };

  it('records every GET body a record scope issues, and settles clean', () => {
    const { recording, scope } = record();
    const settled = settledOf(recording);
    const seen = getIn(scope, TRADES);
    recording.seal();
    expect(settled).toEqual([]);
    backend.expectOne(TRADES).flush({ rows: [1] });
    expect(seen).toEqual([{ rows: [1] }]);
    expect(memory.entryBody(memory.hit('/trades')!, TRADES)).toEqual({ rows: [1] });
    expect(settled).toEqual([true]);
  });

  it('outside any scope a GET always goes to the network', () => {
    rememberPage('/trades', TRADES, { rows: [1] });
    const seen: unknown[] = [];
    http.get(TRADES).subscribe((body) => seen.push(body));
    expect(seen).toEqual([]);
    backend.expectOne(TRADES).flush({ rows: [2] });
    expect(seen).toEqual([{ rows: [2] }]);
  });

  it('a replay scope answers a remembered GET synchronously, without the network, with a clone', () => {
    const entry = rememberPage('/trades', TRADES, { rows: [1] });
    const first = getIn({ kind: 'replay', entry }, TRADES) as { rows: number[] }[];
    expect(first).toEqual([{ rows: [1] }]);
    first[0].rows.push(2);
    expect(getIn({ kind: 'replay', entry }, TRADES)).toEqual([{ rows: [1] }]);
    backend.expectNone(TRADES);
  });

  it('a replay scope sends a GET it has no body for to the network, unrecorded', () => {
    const entry = rememberPage('/trades', TRADES, {});
    getIn({ kind: 'replay', entry }, OTHER);
    backend.expectOne(OTHER).flush({ x: 1 });
    expect(memory.entryBody(memory.hit('/trades')!, OTHER)).toBeUndefined();
  });

  it('a fresh-marked GET is never served from memory, page or shared', () => {
    const entry = rememberPage('/trades', TRADES, { rows: [1] });
    const seen = getIn({ kind: 'replay', entry }, TRADES, { [FRESH_HEADER]: '1' });
    expect(seen).toEqual([]);
    backend.expectOne(TRADES).flush({ rows: [9] });
    expect(seen).toEqual([{ rows: [9] }]);
    http.get(PERF).subscribe();
    backend.expectOne(PERF).flush({ n: 1 });
    getIn(record('/analytics').scope, PERF, { [FRESH_HEADER]: '1' });
    backend.expectOne(PERF).flush({ n: 2 });
  });

  it('a 500 still fails: the recording settles false and nothing is recorded', () => {
    const { recording, scope } = record();
    const settled = settledOf(recording);
    getIn(scope, TRADES);
    recording.seal();
    backend.expectOne(TRADES).flush({ error: { code: 'x' } }, { status: 500, statusText: 'Boom' });
    expect(settled).toEqual([false]);
    expect(memory.hit('/trades')).toBeNull();
  });

  it('a 404 is an answer: recorded with its status, replayed as a 404, and the recording settles clean', () => {
    const DAY = '/api/v1/calendar/pnl/day?date=2026-09-27';
    const { recording, scope } = record('/calendar/2026-09-27');
    const settled = settledOf(recording);
    getIn(scope, DAY);
    recording.seal();
    backend.expectOne(DAY).flush({ error: { code: 'not_found' } }, { status: 404, statusText: 'Not Found' });
    expect(settled).toEqual([true]);
    const entry = memory.hit('/calendar/2026-09-27')!;
    expect(memory.entryStatus(entry, DAY)).toBe(404);
    const seen: unknown[] = [];
    memory.within({ kind: 'replay', entry }, http.get(DAY))
      .subscribe({ next: (body) => seen.push(body), error: (error: unknown) => seen.push(error) });
    backend.expectNone(DAY);
    expect(seen).toHaveLength(1);
    expect(seen[0]).toBeInstanceOf(HttpErrorResponse);
    expect((seen[0] as HttpErrorResponse).status).toBe(404);
    expect((seen[0] as HttpErrorResponse).error).toEqual({ error: { code: 'not_found' } });
  });

  it('a 503 next to a 404 still fails the pass, and only the 404 is remembered', () => {
    const DAY = '/api/v1/calendar/pnl/day?date=2026-09-27';
    const MONTH = '/api/v1/calendar/pnl?month=2026-09';
    const { recording, scope } = record('/calendar/2026-09-27');
    const settled = settledOf(recording);
    getIn(scope, DAY);
    getIn(scope, MONTH);
    recording.seal();
    backend.expectOne(DAY).flush({}, { status: 404, statusText: 'Not Found' });
    backend.expectOne(MONTH).flush({}, { status: 503, statusText: 'Unavailable' });
    expect(settled).toEqual([false]);
    const entry = memory.hit('/calendar/2026-09-27')!;
    expect(memory.entryBody(entry, MONTH)).toBeUndefined();
    expect(memory.entryStatus(entry, DAY)).toBe(404);
  });

  it('a cancelled GET is no failure', () => {
    const { recording, scope } = record();
    const settled = settledOf(recording);
    const subscription = memory.within(scope, http.get(TRADES)).subscribe();
    recording.seal();
    subscription.unsubscribe();
    expect(backend.expectOne(TRADES).cancelled).toBe(true);
    expect(settled).toEqual([true]);
  });

  it('a request a response handler issues is still recorded: the scope is re-entered', () => {
    const { recording, scope } = record();
    const settled = settledOf(recording);
    memory.within(scope, http.get(TRADES).pipe(switchMap(() => http.get(OTHER)))).subscribe();
    recording.seal();
    backend.expectOne(TRADES).flush({ a: 1 });
    expect(settled).toEqual([]);
    backend.expectOne(OTHER).flush({ b: 2 });
    expect(settled).toEqual([true]);
    expect(memory.entryBody(memory.hit('/trades')!, OTHER)).toEqual({ b: 2 });
  });

  it('a shared read is answered from memory inside a page scope and recorded into the page', () => {
    http.get(PERF).subscribe();
    backend.expectOne(PERF).flush({ n: 1 });
    const { recording, scope } = record('/analytics?tab=edge');
    const settled = settledOf(recording);
    expect(getIn(scope, PERF)).toEqual([{ n: 1 }]);
    recording.seal();
    expect(settled).toEqual([true]);
    expect(memory.entryBody(memory.hit('/analytics?tab=edge')!, PERF)).toEqual({ n: 1 });
  });

  it('outside a page scope a shared read goes to the network and refreshes the remembered one', () => {
    http.get(PERF).subscribe();
    backend.expectOne(PERF).flush({ n: 1 });
    http.get(PERF).subscribe();
    backend.expectOne(PERF).flush({ n: 2 });
    expect(getIn(record('/analytics').scope, PERF)).toEqual([{ n: 2 }]);
  });

  it('a 401 on any request empties page memory', () => {
    rememberPage('/trades', TRADES, {});
    const before = memory.generation();
    http.post(OTHER, {}).subscribe({ error: () => undefined });
    backend.expectOne(OTHER).flush({}, { status: 401, statusText: 'Unauthorized' });
    expect(memory.generation()).toBe(before + 1);
    expect(memory.hit('/trades')).toBeNull();
  });

  it('a 401 on a GET inside a record scope empties page memory', () => {
    rememberPage('/trades', TRADES, {});
    const before = memory.generation();
    getIn(record('/risk').scope, OTHER);
    backend.expectOne(OTHER).flush({}, { status: 401, statusText: 'Unauthorized' });
    expect(memory.generation()).toBe(before + 1);
    expect(memory.hit('/trades')).toBeNull();
  });

  describe('a page holding a shared copy is as old as its oldest body', () => {
    const T0 = 1_000_000;
    const KEY = '/analytics';

    /** A shared read lands at T0; 50 s later a page load runs `urls` in order. */
    const loadAfterSharedRead = (urls: readonly string[]): void => {
      vi.useFakeTimers();
      vi.setSystemTime(T0);
      http.get(PERF).subscribe();
      backend.expectOne(PERF).flush({ n: 1 });
      vi.setSystemTime(T0 + 50_000);
      const { recording, scope } = record(KEY);
      for (const url of urls) {
        getIn(scope, url);
        if (url !== PERF) backend.expectOne(url).flush({ rows: [] });
      }
      recording.seal();
    };
    const expectExpiryWithTheSharedRead = (): void => {
      expect(memory.hit(KEY, T0 + PAGE_MEMORY_TTL_MS - 1)?.fetchedAt).toBe(T0);
      expect(memory.hit(KEY, T0 + PAGE_MEMORY_TTL_MS)).toBeNull();
    };

    it('when the shared copy is the first body recorded', () => {
      loadAfterSharedRead([PERF, TRADES]);
      expectExpiryWithTheSharedRead();
    });

    it('when a newer body was recorded before the shared copy', () => {
      loadAfterSharedRead([TRADES, PERF]);
      expectExpiryWithTheSharedRead();
    });
  });

  it('a non-GET is never served from memory nor recorded', () => {
    const entry = rememberPage('/trades', TRADES, { rows: [] });
    memory.within({ kind: 'replay', entry }, http.post(TRADES, {})).subscribe();
    backend.expectOne((req) => req.method === 'POST' && req.urlWithParams === TRADES).flush({ ok: true });
    expect(memory.entryBody(entry, TRADES)).toEqual({ rows: [] });
  });
});
