import { WritableSignal, provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiClient } from '../api/api-client';
import { EventStream } from '../api/event-stream';
import { IntradayResponse } from '../api/models';
import { intradayResponse, utc } from './intraday-trend.fixture';
import { IntradayTrendStore, etClock, intradaySegment } from './intraday-trend.store';

describe('etClock', () => {
  it.each([
    [utc(16, 15), '11:15'],                     // December: UTC-5
    ['2026-07-01T15:15:00+00:00', '11:15'],     // July: UTC-4
    [utc(14, 30), '09:30'],
  ])('reads %s as %s New York time', (iso, clock) => {
    expect(etClock(iso)).toBe(clock);
  });

  it.each([null, undefined, '', 'not a time'])('is null for %o', (iso) => {
    expect(etClock(iso)).toBeNull();
  });
});

describe('intradaySegment', () => {
  it('reads Down with its New York time', () => {
    expect(intradaySegment(intradayResponse())).toEqual({
      label: 'Down', since: '11:15 ET', tone: 'neg', arrow: '↓', text: 'Intraday: Down since 11:15 ET',
    });
  });

  it('reads Up in the positive tone', () => {
    const s = intradaySegment(intradayResponse({ state: { state: 'UP', since: utc(19, 30) } }))!;
    expect([s.label, s.since, s.tone, s.arrow, s.text]).toEqual(['Up', '14:30 ET', 'pos', '↑', 'Intraday: Up since 14:30 ET']);
  });

  it.each([
    ['NEUTRAL', 'Neutral', '→', 'Intraday: Neutral'],
    ['OFF_HOURS', 'Off hours', '·', 'Intraday: Off hours'],
  ] as const)('greys %s with no time', (state, label, arrow, text) => {
    const s = intradaySegment(intradayResponse({ state: { state, since: null } }))!;
    expect(s).toEqual({ label, since: null, tone: 'muted', arrow, text });
  });

  it('says No data when the mode is not off but the store was unreadable (state null)', () => {
    expect(intradaySegment(intradayResponse({ session: null, state: null, flips: [], holds: [] }))).toEqual({
      label: 'No data', since: null, tone: 'muted', arrow: '·', text: 'Intraday: No data',
    });
  });

  it('says No data for a state name this build does not know', () => {
    const odd = intradayResponse({ state: { state: 'UNKNOWN' as never, since: utc(16, 15) } });
    expect(intradaySegment(odd)?.label).toBe('No data');
    expect(intradaySegment(odd)?.since).toBeNull();
  });

  it.each([
    ['no answer', null],
    ['mode off', { mode: 'off', session: null, state: null, flips: [], holds: [] } as IntradayResponse],
  ])('is null on %s', (_name, res) => {
    expect(intradaySegment(res)).toBeNull();
  });
});

describe('IntradayTrendStore', () => {
  let calls: Subject<IntradayResponse>[];
  let scan: WritableSignal<number>;

  beforeEach(() => {
    calls = [];
    scan = signal(0);
    const marketIntraday = vi.fn(() => {
      const s = new Subject<IntradayResponse>();
      calls.push(s);
      return s;
    });
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        { provide: ApiClient, useValue: { marketIntraday } },
        { provide: EventStream, useValue: { changes: () => scan } },
      ],
    });
  });
  afterEach(() => vi.restoreAllMocks());

  function start(): IntradayTrendStore {
    const store = TestBed.inject(IntradayTrendStore);
    TestBed.tick();
    return store;
  }

  it('is loading with no segment until the first answer, then exposes it', () => {
    const store = start();
    expect([store.status(), store.segment(), store.enabled()]).toEqual(['loading', null, false]);
    calls[0].next(intradayResponse());
    expect(store.status()).toBe('ready');
    expect(store.segment()?.text).toBe('Intraday: Down since 11:15 ET');
    expect(store.flips().map((f) => f.to_state)).toEqual(['UP', 'DOWN']);
    expect(store.holds().map((h) => h.ticker)).toEqual(['NVDA']);
    expect([store.shadow(), store.enabled()]).toEqual([true, true]);
  });

  it('is enabled but not shadow in mode on, and neither when off', () => {
    const store = start();
    calls[0].next(intradayResponse({ mode: 'on' }));
    expect([store.shadow(), store.enabled()]).toEqual([false, true]);
    store.refresh();
    calls[1].next({ mode: 'off', session: null, state: null, flips: [], holds: [] });
    expect([store.shadow(), store.enabled(), store.segment()]).toEqual([false, false, null]);
    expect([store.flips(), store.holds()]).toEqual([[], []]);
  });

  it('clears everything and logs once on a fetch error, never keeping a stale reading', () => {
    const log = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    const store = start();
    calls[0].next(intradayResponse());
    store.refresh();
    calls[1].error(new Error('502'));
    expect([store.status(), store.segment(), store.response(), store.enabled()]).toEqual(['error', null, null, false]);
    expect(store.flips()).toEqual([]);
    expect(log).toHaveBeenCalledTimes(1);
  });

  it('keeps the shown reading while a refetch is in flight and ignores a superseded answer', () => {
    const store = start();
    calls[0].next(intradayResponse());
    store.refresh();
    store.refresh();
    calls[1].next(intradayResponse({ state: { state: 'UP', since: utc(19, 30) } }));
    expect(store.segment()?.label).toBe('Down');
    calls[2].next(intradayResponse({ state: { state: 'NEUTRAL', since: null } }));
    expect(store.segment()?.label).toBe('Neutral');
  });

  it('refetches when a scan event lands (the pass writes flips and holds)', () => {
    start();
    scan.set(1);
    TestBed.tick();
    expect(calls.length).toBe(2);
  });
});
