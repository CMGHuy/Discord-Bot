import { describe, expect, it } from 'vitest';

import { EquityCurvePoint } from '../../../api/models';
import { equityHeader, fullscreenPairHeights, maxDrawdownFigures, peakToTrough } from './equity-header';

const point = (over: Partial<EquityCurvePoint>): EquityCurvePoint =>
  ({ date: '2026-08-01', cum_r: 0, drawdown_r: 0, cum_pnl: 0, cum_pct: 0, ...over });
const CURVE = [
  point({ drawdown_r: 0, cum_pnl: 2000, cum_pct: 8 }),
  point({ date: '2026-08-02', drawdown_r: 4.1, cum_pnl: 770, cum_pct: 3.1 }),
  point({ date: '2026-08-03', drawdown_r: 1, cum_pnl: 1900, cum_pct: 7.6 }),
];

describe('peakToTrough (Handoff 8)', () => {
  it('measures the largest fall, from a peak of zero before the first close', () => {
    expect(peakToTrough([2000, 770, 1900])).toBe(1230);
    expect(peakToTrough([-30])).toBe(30);
    expect(peakToTrough([10, 20])).toBe(0);
    expect(peakToTrough([])).toBe(0);
  });
});

describe('maxDrawdownFigures', () => {
  it('reads R from drawdown_r, money and percent from their own curves', () => {
    const figures = maxDrawdownFigures(CURVE)!;
    expect([figures.r, figures.money]).toEqual([4.1, 1230]);
    expect(figures.pct).toBeCloseTo(4.9, 6);
  });

  it('drops the percent when any point has none, and answers null for no points', () => {
    expect(maxDrawdownFigures([...CURVE, point({ cum_pct: null })])!.pct).toBeNull();
    expect(maxDrawdownFigures([])).toBeNull();
  });
});

describe('equityHeader (v255 §2.1, §2.4)', () => {
  it('reads R, money, percent, streak, N and ledger on one line', () => {
    const header = equityHeader(CURVE, 6, 'main', 782, '$');
    expect(header).toEqual({
      text: 'max DD −4.1R (1,230 $ · 4.9%) · longest losing streak 6 · N=782 · main ledger',
      weakNote: null, smallN: false,
      summary: 'Equity curve, N=782, max drawdown −4.1R',
    });
    expect(header.text).not.toContain('-');
  });

  it('flags the weak ledger, alone or included', () => {
    for (const ledger of ['weak', 'both'] as const) {
      expect(equityHeader(CURVE, 6, ledger, 782, '$').weakNote).toBe('includes weak-ledger trades (unvalidated)');
    }
    expect(equityHeader(CURVE, 6, 'both', 782, '$').text).toContain('main + weak ledgers');
  });

  it('says too few to judge below 30, not at 30', () => {
    const thin = equityHeader(CURVE, 6, 'main', 12, '$');
    expect([thin.smallN, thin.text.includes('N=12, too few trades to judge')]).toEqual([true, true]);
    expect(equityHeader(CURVE, 6, 'main', 29, '$').smallN).toBe(true);
    expect(equityHeader(CURVE, 6, 'main', 30, '$').smallN).toBe(false);
  });

  it('prints a plain zero drawdown, a dash for an unknown streak and no percent it does not have', () => {
    const header = equityHeader([point({ cum_pnl: 70, cum_pct: null })], null, 'main', 1, '$');
    expect(header.text).toBe('max DD 0.0R (0 $) · longest losing streak — · N=1, too few trades to judge · main ledger');
  });

  it('has no drawdown to state for no points', () => {
    expect(equityHeader([], null, 'main', 0, '$').summary).toBe('Equity curve, N=0');
  });
});

describe('fullscreenPairHeights (v255 §4)', () => {
  it('splits what the sheet leaves, equity above drawdown', () => {
    expect(fullscreenPairHeights(1020)).toEqual({ equity: 520, drawdown: 280 });
  });

  it('keeps both readable on a short landscape phone, where the pair scrolls', () => {
    expect(fullscreenPairHeights(360)).toEqual({ equity: 160, drawdown: 100 });
    expect(fullscreenPairHeights(0)).toEqual({ equity: 160, drawdown: 100 });
  });
});
