import { describe, expect, it } from 'vitest';

import { LADDER_NOTES, LadderGeometry, LadderInput, ladderGeometry } from './price-ladder.geometry';

/** Long: stop 96, entry 100, target 110. Short: the mirror image about 100 (stop 104, target 90), so a long
 *  price p and a short price 200 − p sit at the same place on the bar. */
const LONG: LadderInput = { status: 'ACTIVE', direction: 'bullish', entry: 100, stop_loss: 96, risk_stop: 96, target: 110 };
const SHORT: LadderInput = { status: 'ACTIVE', direction: 'bearish', entry: 100, stop_loss: 104, risk_stop: 104, target: 90 };
const mirror = (p: number) => 200 - p;
const SIDES = [
  { side: 'long', row: LONG, at: (p: number) => p },
  { side: 'short', row: SHORT, at: mirror },
] as const;

describe.each(SIDES)('ladderGeometry, $side (v277 §2.4, correction 5)', ({ row, at }) => {
  const g = (o: Partial<LadderInput>, price: number | null, kind: 'live' | 'prev_close' = 'live'): LadderGeometry =>
    ladderGeometry({ ...row, ...o }, price, kind);

  it('between the levels: stop on the left, target on the right, price and entry on one axis', () => {
    expect(g({}, at(103))).toEqual({
      kind: 'standard',
      left: { label: 'Stop', price: at(96) },
      right: { label: 'Target', price: at(110) },
      entryPct: 28.6,
      pricePct: 50,
      marker: 'live',
      past: null,
      notes: [],
    });
  });

  it('past the stop: clamped to the left end, decided on the raw price, worded', () => {
    expect(g({}, at(94))).toMatchObject({ pricePct: 0, past: 'stop', notes: [LADDER_NOTES.pastStop], marker: 'live' });
  });

  it('exactly at the stop or the target is not past', () => {
    expect(g({}, at(96))).toMatchObject({ pricePct: 0, past: null, notes: [] });
    expect(g({}, at(110))).toMatchObject({ pricePct: 100, past: null, notes: [] });
  });

  it('past the target: clamped to the right end, worded', () => {
    expect(g({}, at(112))).toMatchObject({ pricePct: 100, past: 'target', notes: [LADDER_NOTES.pastTarget] });
  });

  it('after TP1 the left end is the working stop and the bar says "Stop moved"', () => {
    const moved = g({ status: 'PARTIAL', stop_loss: at(100) }, at(105));
    expect(moved.left).toEqual({ label: 'Stop', price: at(100) });
    expect(moved).toMatchObject({ entryPct: 0, pricePct: 50, past: null, notes: [LADDER_NOTES.stopMoved] });
  });

  it('a moved stop that is also breached says both, past first', () => {
    expect(g({ status: 'PARTIAL', stop_loss: at(100) }, at(99)).notes).toEqual([LADDER_NOTES.pastStop, LADDER_NOTES.stopMoved]);
  });

  it('says nothing about a moved stop without the original one', () => {
    expect(g({ risk_stop: null }, at(103)).notes).toEqual([]);
    expect(g({ risk_stop: undefined }, at(103)).notes).toEqual([]);
  });

  it('a trailing runner draws trailing stop, price and best price, labelled "Trailing, no target"', () => {
    expect(g({ status: 'PARTIAL', bar_kind: 'trailing', stop_loss: at(104), runner_best: at(112) }, at(108))).toEqual({
      kind: 'trailing',
      left: { label: 'Trailing stop', price: at(104) },
      right: { label: 'Best price', price: at(112) },
      entryPct: null,
      pricePct: 50,
      marker: 'live',
      past: null,
      notes: [LADDER_NOTES.trailing],
    });
  });

  it('a trailing runner without a best price still draws, never the missing-data state', () => {
    const t = g({ status: 'PARTIAL', bar_kind: 'trailing', stop_loss: at(104), runner_best: null }, at(108));
    expect(t).toMatchObject({ kind: 'trailing', right: null, pricePct: 100, marker: 'live', notes: [LADDER_NOTES.trailing] });
    expect(t.left).toEqual({ label: 'Trailing stop', price: at(104) });
  });

  it('a trailing runner past its stop says so', () => {
    expect(g({ status: 'PARTIAL', bar_kind: 'trailing', stop_loss: at(104), runner_best: at(112) }, at(103)))
      .toMatchObject({ pricePct: 0, past: 'stop', notes: [LADDER_NOTES.trailing, LADDER_NOTES.pastStop] });
  });

  it('a trailing runner past its stop without a best price sits at the left end', () => {
    expect(g({ status: 'PARTIAL', bar_kind: 'trailing', stop_loss: at(104), runner_best: null }, at(103)))
      .toMatchObject({ right: null, pricePct: 0, past: 'stop', notes: [LADDER_NOTES.trailing, LADDER_NOTES.pastStop] });
  });

  it.each([['equal to the stop', 104], ['beyond it on the loss side', 102]])(
    'a trailing runner ignores a best price %s', (_, best) => {
      expect(g({ status: 'PARTIAL', bar_kind: 'trailing', stop_loss: at(104), runner_best: at(best) }, at(108)))
        .toMatchObject({ right: null, pricePct: 100, past: null });
    });

  it('a trailing runner with neither level stays "trailing" with no marker', () => {
    expect(g({ status: 'PARTIAL', bar_kind: 'trailing', stop_loss: null, runner_best: null }, at(108))).toMatchObject({
      kind: 'trailing', left: null, right: null, pricePct: null, marker: 'none', notes: [LADDER_NOTES.trailing],
    });
  });

  it('a prev_close price draws a hollow marker in the same place', () => {
    expect(g({}, at(103), 'prev_close')).toMatchObject({ pricePct: 50, marker: 'hollow', past: null });
  });

  it('with no price there is no marker, but the levels and the entry still draw', () => {
    expect(g({}, null)).toMatchObject({ kind: 'standard', pricePct: null, marker: 'none', past: null, notes: [], entryPct: 28.6 });
    expect(g({}, Number.NaN)).toMatchObject({ pricePct: null, marker: 'none' });
  });

  it('keeps every percentage inside 0..100', () => {
    for (let p = 80; p <= 120; p += 0.5) {
      const { pricePct, entryPct } = g({}, at(p));
      for (const v of [pricePct, entryPct]) expect(v === null || (v >= 0 && v <= 100)).toBe(true);
    }
  });
});

describe('ladderGeometry: rows that draw no bar', () => {
  const EMPTY: LadderGeometry = {
    kind: 'empty', left: null, right: null, entryPct: null, pricePct: null, marker: 'none', past: null, notes: [],
  };

  it.each<[string, Partial<LadderInput>]>([
    ['a pending plan', { status: 'PENDING' }],
    ['a closed trade', { status: 'CLOSED' }],
    ['a cancelled plan', { status: 'CANCELLED' }],
    ['no stop', { stop_loss: null }],
    ['no target', { target: null }],
    ['a target on the wrong side of the stop', { target: 95 }],
    ['a closed trailing runner', { status: 'CLOSED', bar_kind: 'trailing', runner_best: 112 }],
  ])('%s', (_, o) => expect(ladderGeometry({ ...LONG, ...o }, 103, 'live')).toEqual(EMPTY));

  it('reads a missing direction as a long', () => {
    expect(ladderGeometry({ ...LONG, direction: null }, 103, 'live').pricePct).toBe(50);
  });

  it('names its four notes in the spec\'s words', () => {
    expect(LADDER_NOTES).toEqual({
      pastStop: 'Past stop', pastTarget: 'Past target', stopMoved: 'Stop moved', trailing: 'Trailing, no target',
    });
  });
});
