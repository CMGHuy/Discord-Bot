import { provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { MarketStatus, TradeRow } from '../../api/models';
import { LiveValuesStore } from '../../stores/live-values.store';
import { FakeLiveValues } from '../../testing/fake-live-values';
import { CLOCK } from '../clock';
import { ATTENTION_STORAGE, AttentionService } from './attention.service';
import { FirstLoadSeed, injectRowCue, markOpened } from './row-cue';

const NOW = Date.parse('2026-11-27T15:00:00Z');
const ago = (s: number) => new Date(NOW - s * 1000).toISOString();
const OPEN = { session: 'regular', last_close_at: null, stale_price_s: 120,
  heartbeat: { beat_at: ago(5), cadence_s: 15, stalled: false } } as MarketStatus;
/** Long AAPL: entry 100, stop 96 (R = 4), fresh price. */
const row = (o: Partial<TradeRow> = {}) => ({
  id: 'p1', origin: 'plan', status: 'ACTIVE', ticker: 'AAPL', direction: 'bullish', entry: 100, stop_loss: 96,
  risk_stop: 96, current_price: 105, current_price_stale: false, price_as_of: ago(5), exit_price: null,
  leg_index: 0, leg_total: 1, close_reason: null, ...o,
}) as TradeRow;

/** One key, so getItem ignores its argument; null = a first run. */
function memory(keys: string[] | null) {
  let raw = keys === null ? null : JSON.stringify(keys);
  return { getItem: () => raw, setItem: (_k: string, v: string) => { raw = v; }, keys: () => JSON.parse(raw ?? '[]') as string[] };
}
function setup(keys: string[] | null = []) {
  const store = memory(keys);
  TestBed.configureTestingModule({ providers: [
    provideZonelessChangeDetection(),
    { provide: ATTENTION_STORAGE, useValue: store },
    { provide: LiveValuesStore, useClass: FakeLiveValues },
    { provide: CLOCK, useValue: signal(NOW) },
  ] });
  (TestBed.inject(LiveValuesStore) as unknown as FakeLiveValues).status.set(OPEN);
  return { store, attention: TestBed.inject(AttentionService) };
}
const cueOf = (windowS: number, events = true) => TestBed.runInInjectionContext(() => injectRowCue(windowS, events));

describe('injectRowCue and markOpened (spec v253 §2.2)', () => {
  it('shows an unseen stop until the row is opened, then nothing', () => {
    const { store, attention } = setup();
    const stopped = row({ status: 'CLOSED', close_reason: 'loss', exit_price: 96 });
    expect(cueOf(60)(stopped)?.kind).toBe('stop');
    markOpened(attention, stopped);
    expect(cueOf(60)(stopped)).toBeNull();
    expect(store.keys()).toEqual(['stop:p1']);
  });

  it('near stop outranks an unseen fill; opening marks the fill, and near stays', () => {
    const { store, attention } = setup();
    const near = row({ current_price: 97 });
    expect(cueOf(15)(near)?.kind).toBe('near');
    markOpened(attention, near);
    expect(store.keys()).toEqual(['filled:p1']);
    expect(cueOf(15)(near)?.kind).toBe('near');
  });

  it('events=false shows only the condition cues', () => {
    setup();
    const conditions = cueOf(60, false);
    expect(conditions(row())).toBeNull();
    expect(conditions(row({ price_as_of: ago(120) }))).toMatchObject({ kind: 'stale', chip: 'Old price, 2m' });
  });

  it('writes nothing for no row, a cue-less close, or an event already seen', () => {
    const { store, attention } = setup(['filled:p1']);
    markOpened(attention, null);
    markOpened(attention, row({ status: 'CLOSED', close_reason: 'manual', exit_price: 101 }));
    markOpened(attention, row());
    expect(store.keys()).toEqual(['filled:p1']);
  });
});

describe('FirstLoadSeed (Handoff 16, the V253-11 note)', () => {
  it('on a first run seeds each query once; a refresh of that query is news', () => {
    const { attention } = setup(null);
    const seed = new FirstLoadSeed(attention);
    seed.seed({ status: 'ACTIVE' }, [row()]);
    seed.seed({ status: 'ACTIVE' }, [row(), row({ id: 'p2' })]);
    seed.seed({ status: 'CANCELLED' }, [row({ id: 'p3', status: 'CANCELLED', close_reason: 'expired' })]);
    expect([...attention.seen()]).toEqual(['filled:p1', 'expired:p3']);
  });

  it('seeds nothing when this is not a first run', () => {
    const { attention } = setup([]);
    new FirstLoadSeed(attention).seed({ status: 'ACTIVE' }, [row()]);
    expect(attention.seen().size).toBe(0);
  });
});
