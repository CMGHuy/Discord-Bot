import { describe, expect, it } from 'vitest';

import { ChartLevels, TradeRow } from '../../api/models';
import { levelsWithBasis, planStripText, rAt, rBasis, rLabel, workingStopTag } from './r-basis';

/* v255 D1: the chart speaks R measured from the ORIGINAL stop the position
 * was sized against (`risk_stop`), falling back to `stop_loss` only when the
 * row has none. R from the working stop would read a break-even stop as 0R
 * risk and disagree with r_realized. */

const row = (o: Partial<TradeRow> = {}) => ({ id: 'p1', origin: 'plan', status: 'ACTIVE', ticker: 'AAPL',
  direction: 'bullish', entry: 100, stop_loss: 96, risk_stop: 96, leg_index: 0, leg_total: 1, ...o }) as TradeRow;
const LONG = { entry: 100, risk: 4, dir: 1 as const };
const SHORT = { entry: 100, risk: 5, dir: -1 as const };
const LEVELS: ChartLevels = { entry: 100, stop: 96, target1: 108, target2: 114, working_stop: null };

describe('rBasis', () => {
  it('measures risk from risk_stop, not the working stop', () => {
    expect(rBasis(row({ status: 'PARTIAL', risk_stop: 96, stop_loss: 100 }))).toEqual(LONG);
  });

  it('falls back to stop_loss when risk_stop is absent or null', () => {
    expect(rBasis(row({ risk_stop: undefined, stop_loss: 96 }))).toEqual(LONG);
    expect(rBasis(row({ risk_stop: null, stop_loss: 96 }))).toEqual(LONG);
  });

  it('is short when the row is bearish', () => {
    expect(rBasis(row({ direction: 'bearish', risk_stop: 105, stop_loss: 105 }))).toEqual(SHORT);
  });

  it('has no basis without a row, an entry, a stop, or with zero risk', () => {
    expect(rBasis(null)).toBeNull();
    expect(rBasis(row({ entry: null }))).toBeNull();
    expect(rBasis(row({ risk_stop: null, stop_loss: null }))).toBeNull();
    expect(rBasis(row({ risk_stop: 100, stop_loss: 100 }))).toBeNull();
    expect(rBasis(row({ risk_stop: Number.NaN, stop_loss: null }))).toBeNull();
  });
});

describe('rAt and rLabel', () => {
  it('reads R on both sides', () => {
    expect(rAt(96, LONG)).toBe(-1);
    expect(rAt(108, LONG)).toBe(2);
    expect(rAt(105, SHORT)).toBe(-1);
    expect(rAt(90, SHORT)).toBe(2);
  });

  it('drops a trailing .0 in plan tags and keeps it when fixed', () => {
    expect(rLabel(2)).toBe('+2R');
    expect(rLabel(2, { fixed: true })).toBe('+2.0R');
    expect(rLabel(-1)).toBe('−1R');
    expect(rLabel(0.5)).toBe('+0.5R');
    expect(rLabel(1.44)).toBe('+1.4R');
    expect(rLabel(-1.4, { fixed: true })).toBe('−1.4R');
  });

  it('gives zero no sign, including a value that rounds to zero', () => {
    expect(rLabel(0)).toBe('0R');
    expect(rLabel(-0.04)).toBe('0R');
    expect(rLabel(0.04, { fixed: true })).toBe('0.0R');
    expect(rLabel(-1)).not.toContain('-');
  });
});

describe('levelsWithBasis', () => {
  it('puts the stop at risk_stop and a break-even working stop on its own line', () => {
    const partial = row({ status: 'PARTIAL', risk_stop: 96, stop_loss: 100 });
    const fromChart: ChartLevels = { ...LEVELS, stop: 100, working_stop: 100 };
    expect(levelsWithBasis(fromChart, partial)).toEqual({ ...LEVELS, stop: 96, working_stop: 100 });
  });

  it('uses the row working stop when the chart payload has none', () => {
    const trailed = row({ status: 'PARTIAL', risk_stop: 96, stop_loss: 102 });
    expect(levelsWithBasis({ ...LEVELS, stop: 102 }, trailed).working_stop).toBe(102);
  });

  it('draws no working stop while it still equals the original stop', () => {
    expect(levelsWithBasis({ ...LEVELS, working_stop: 96 }, row()).working_stop).toBeNull();
  });

  it('falls back to levels.stop without risk_stop, and leaves levels alone without a row', () => {
    expect(levelsWithBasis(LEVELS, row({ risk_stop: undefined })).stop).toBe(96);
    expect(levelsWithBasis(LEVELS, null)).toBe(LEVELS);
  });
});

describe('workingStopTag', () => {
  it('names a stop at entry BE 0R and a trailed one TS with its R', () => {
    expect(workingStopTag(100, LONG)).toEqual({ kind: 'BE', r: 0, text: 'BE 0R' });
    expect(workingStopTag(102, LONG)).toEqual({ kind: 'TS', r: 0.5, text: 'TS +0.5R' });
    expect(workingStopTag(97.5, SHORT)).toEqual({ kind: 'TS', r: 0.5, text: 'TS +0.5R' });
    expect(workingStopTag(null, LONG)).toBeNull();
  });
});

describe('planStripText (phone, D5)', () => {
  it('lists each level with its price and R', () => {
    const levels: ChartLevels = { entry: 142.1, stop: 137.8, target1: 150.7, target2: null, working_stop: null };
    const b = { entry: 142.1, risk: 4.3, dir: 1 as const };
    expect(planStripText(levels, b)).toBe('E 142.10 0R · SL 137.80 −1R · TP1 150.70 +2R');
  });

  it('adds the working stop and drops R without a basis', () => {
    expect(planStripText({ ...LEVELS, working_stop: 100 }, LONG))
      .toBe('E 100.00 0R · SL 96.00 −1R · TP1 108.00 +2R · TP2 114.00 +3.5R · BE 100.00 0R');
    expect(planStripText(LEVELS, null)).toBe('E 100.00 · SL 96.00 · TP1 108.00 · TP2 114.00');
  });

  it('is null when no level can be drawn', () => {
    expect(planStripText({ entry: null, stop: null, target1: null, target2: null, working_stop: null }, null)).toBeNull();
  });
});
