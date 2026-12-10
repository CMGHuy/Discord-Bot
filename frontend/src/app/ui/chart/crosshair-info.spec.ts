import { describe, expect, it } from 'vitest';

import { ChartBar, ChartLevels, TradeRow } from '../../api/models';
import { CARD_GAP_PX, cardSide, crosshairFields, crosshairLines } from './crosshair-info';
import { rBasis } from './r-basis';

const T = (y: number, m: number, d: number) => Date.UTC(y, m - 1, d) / 1000;
const bar = (t: number, c = 104.8) => ({ t, o: 103, h: 105.5, l: 102.25, c, v: 1 }) as ChartBar;
const row = (o: Partial<TradeRow> = {}) => ({ id: 'p1', status: 'CLOSED', ticker: 'AAPL', direction: 'bullish',
  entry: 100, stop_loss: 100, risk_stop: 96, opened_at: '2026-11-02T15:00:00Z',
  closed_at: '2026-11-17T20:00:00Z', ...o }) as TradeRow;
const LEVELS = { entry: 100, stop: 96, target1: 110, target2: 120, working_stop: null } as ChartLevels;

describe('crosshairFields (v255 §1.4)', () => {
  it('reads date, hold day of total, OHLC, R from the original stop and distance to the next target', () => {
    const f = crosshairFields(bar(T(2026, 11, 11)), row(), rBasis(row()), LEVELS);
    expect(f.date).toBe('Wed 11 Nov 2026');
    expect([f.holdDay, f.holdTotal]).toEqual([8, 12]);
    expect(f.rFromEntry).toBeCloseTo(1.2, 6);
    expect(f.toTargetPct).toBeCloseTo(4.962, 3);
    expect(crosshairLines(f)).toEqual([
      'Wed 11 Nov 2026 · day 8 of 12',
      'O 103.00 H 105.50 L 102.25 C 104.80',
      '+1.2R from entry · 5.0% to target',
    ]);
  });

  it('says "of hold" while the trade is open', () => {
    const open = row({ status: 'ACTIVE', closed_at: null });
    expect(crosshairLines(crosshairFields(bar(T(2026, 11, 11)), open, rBasis(open), LEVELS))[0])
      .toBe('Wed 11 Nov 2026 · day 8 of hold');
  });

  it('has no hold day before the fill or after the exit', () => {
    const before = crosshairFields(bar(T(2026, 10, 30)), row(), rBasis(row()), LEVELS);
    const after = crosshairFields(bar(T(2026, 11, 18)), row(), rBasis(row()), LEVELS);
    expect([before.holdDay, before.holdTotal, after.holdDay]).toEqual([null, null, null]);
    expect(crosshairLines(before)[0]).toBe('Fri 30 Oct 2026');
  });

  it('measures to the nearest target still ahead, for a long and a short', () => {
    expect(crosshairFields(bar(T(2026, 11, 11), 112), row(), rBasis(row()), LEVELS).toTargetPct).toBeCloseTo(7.1429, 3);
    const short = row({ direction: 'bearish', risk_stop: 104, stop_loss: 104 });
    const levels = { ...LEVELS, stop: 104, target1: 90, target2: 80 };
    const f = crosshairFields(bar(T(2026, 11, 11), 95), short, rBasis(short), levels);
    expect(f.toTargetPct).toBeCloseTo(5.2632, 3);
    expect(f.rFromEntry).toBeCloseTo(1.25, 6);
  });

  it('prints no R without a basis and no distance with no target ahead', () => {
    const f = crosshairFields(bar(T(2026, 11, 11), 125), null, null, LEVELS);
    expect([f.rFromEntry, f.toTargetPct, f.holdDay]).toEqual([null, null, null]);
    expect(crosshairLines(f)).toHaveLength(2);
  });
});

describe('cardSide', () => {
  it('flips the card left when it would cross the right edge', () => {
    expect(cardSide(700, 800, 160)).toBe('left');
    expect(cardSide(800 - CARD_GAP_PX - 160, 800, 160)).toBe('right');
    expect(cardSide(100, 800, 160)).toBe('right');
  });
});
