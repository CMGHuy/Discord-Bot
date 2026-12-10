import { describe, expect, it } from 'vitest';

import { AnalyticsDailyR, DailyRDay } from '../api/models';
import {
  HEATMAP_CAPTION, capLegend, cellStep, colourCap, dailyRHeader, dayAriaLabel, dayLabel, moveIndex, weekLabel, weekRows,
  weekendCount, weekendNote,
} from './daily-r-grid';

const day = (date: string, r = 1, n = 1): DailyRDay => ({ date, r, n, trades: [] });

describe('weekRows (v255 §2.3)', () => {
  it('puts each close day under its weekday, Monday to Friday', () => {
    const [mon, fri] = [day('2026-11-16'), day('2026-11-20')];
    expect(weekRows([mon, fri])).toEqual([{ monday: '2026-11-16', days: [mon, null, null, null, fri] }]);
  });

  it('is ascending, keeps the weeks without closes, and crosses a year', () => {
    const rows = weekRows([day('2026-12-21'), day('2027-01-08')]);
    expect(rows.map((w) => w.monday)).toEqual(['2026-12-21', '2026-12-28', '2027-01-04']);
    expect(rows[1].days).toEqual([null, null, null, null, null]);
  });

  it('does not depend on the order it is given, nor on a daylight-saving change', () => {
    const rows = weekRows([day('2026-03-30'), day('2026-03-27')]);
    expect(rows.map((w) => w.monday)).toEqual(['2026-03-23', '2026-03-30']);
  });

  it('leaves weekend closes out, and has no week for weekend-only closes', () => {
    expect(weekRows([day('2026-11-20'), day('2026-11-21')])).toHaveLength(1);
    expect(weekRows([day('2026-11-21'), day('2026-11-22')])).toEqual([]);
    expect(weekRows([])).toEqual([]);
  });
});

describe('weekend closes (Handoff 9)', () => {
  it('counts and words them', () => {
    expect(weekendCount([day('2026-11-20'), day('2026-11-21'), day('2026-11-22')])).toBe(2);
    expect([weekendNote(0), weekendNote(1), weekendNote(2)])
      .toEqual([null, '1 weekend close day not drawn', '2 weekend close days not drawn']);
  });
});

describe('colourCap (v255 §2.3, Review Focus 2)', () => {
  const days = (count: number) => Array.from({ length: count }, (_, i) => day('2026-11-16', i % 2 ? -(i + 1) / 10 : (i + 1) / 10));

  it('uses the 95th percentile of |R| from 20 closing days, a fixed 3R below', () => {
    expect(colourCap(days(20), 20)).toEqual({ cap: 1.9, p95: true });
    expect(colourCap(days(19), 19)).toEqual({ cap: 3, p95: false });
    expect(colourCap([], 0)).toEqual({ cap: 3, p95: false });
  });

  it('keeps one outlier from washing the grid out', () => {
    const list = [...Array.from({ length: 39 }, () => day('2026-11-16', -1)), day('2026-11-17', 40)];
    expect(colourCap(list, 40)).toEqual({ cap: 1, p95: true });
  });

  it('falls back to 3R when every day is flat', () => {
    expect(colourCap(Array.from({ length: 20 }, () => day('2026-11-16', 0)), 20)).toEqual({ cap: 3, p95: false });
  });

  it('states the scale in use', () => {
    expect(capLegend({ cap: 2.38, p95: true })).toBe('colour capped at ±2.4R (95th percentile of days)');
    expect(capLegend({ cap: 3, p95: false })).toBe('colour capped at ±3R (fixed scale)');
  });
});

describe('cellStep', () => {
  it('steps by quarter of the cap, signed, and clamps beyond it', () => {
    expect([0.1, 0.75, 0.76, 2, 3, 9].map((r) => cellStep(r, 3))).toEqual([1, 1, 2, 3, 4, 4]);
    expect([-0.1, -9].map((r) => cellStep(r, 3))).toEqual([-1, -4]);
    expect(Object.is(cellStep(0, 3), 0)).toBe(true);
    expect(Object.is(cellStep(-0, 3), 0)).toBe(true);
  });
});

describe('labels', () => {
  it('names a day for a screen reader (Review Focus 4)', () => {
    expect(dayAriaLabel(day('2026-11-20', 2.4, 3))).toBe('Fri 20 Nov, +2.4R, 3 trades');
    expect(dayAriaLabel(day('2026-11-16', -1, 1))).toBe('Mon 16 Nov, −1.0R, 1 trade');
    expect(dayAriaLabel(day('2026-11-16', 0, 2))).toBe('Mon 16 Nov, 0.0R, 2 trades');
    expect([dayLabel('2027-01-01'), weekLabel('2026-11-16')]).toEqual(['Fri 1 Jan', '16 Nov']);
  });
});

describe('dailyRHeader (v255 §2.3, §2.4)', () => {
  const body = (over: Partial<AnalyticsDailyR> = {}): AnalyticsDailyR => ({
    days: [day('2026-11-18', -1), day('2026-11-20', 2.4, 3)], closing_days: 2, skipped_n: 0, as_of: '2026-11-20',
    scope: { from: null, to: null, ledger: 'main', strategy: null, horizon: null, direction: null }, n: 40, ...over,
  });
  const scope = (ledger: 'weak' | 'both') => ({ ...body().scope, ledger });

  it('states N, ledger, basis and the last close, with a one-line summary', () => {
    expect(dailyRHeader(body())).toEqual({
      caption: 'N=40 · main ledger · realised, before tax; gross of fees · as of 20 Nov',
      summary: 'Daily R, N=40, 2 close days, main ledger', smallN: false,
    });
  });

  it('says too few to judge, flags the weak ledger and names the trades left out', () => {
    const head = dailyRHeader(body({ n: 12, closing_days: 1, skipped_n: 2, scope: scope('both') }))!;
    expect(head.smallN).toBe(true);
    expect(head.caption).toBe('N=12, too few trades to judge · main + weak ledgers · realised, before tax; gross of fees'
      + ' · as of 20 Nov · includes weak-ledger trades (unvalidated) · 2 without a computable R left out');
    expect(head.summary).toBe('Daily R, N=12, 1 close day, main + weak ledgers');
  });

  it('is null for no payload and for an empty scope, and leaves out an unknown as-of', () => {
    expect([dailyRHeader(null), dailyRHeader(body({ days: [], n: 0, as_of: null }))]).toEqual([null, null]);
    expect(dailyRHeader(body({ as_of: null }))!.caption).not.toContain('as of');
  });

  it('frames the grid as review, with no streak language', () => {
    expect(HEATMAP_CAPTION).toBe(
      'Realised R by close day. Open trades are not included; a close day is not the day the trade was taken.');
  });
});

describe('moveIndex', () => {
  it('moves one day per arrow, stops at the ends, and jumps with Home and End', () => {
    expect([moveIndex('ArrowRight', 1, 4), moveIndex('ArrowDown', 1, 4)]).toEqual([2, 2]);
    expect([moveIndex('ArrowLeft', 1, 4), moveIndex('ArrowUp', 1, 4)]).toEqual([0, 0]);
    expect([moveIndex('ArrowRight', 3, 4), moveIndex('ArrowLeft', 0, 4)]).toEqual([3, 0]);
    expect([moveIndex('Home', 2, 4), moveIndex('End', 2, 4)]).toEqual([0, 3]);
    expect([moveIndex('Enter', 1, 4), moveIndex('Tab', 1, 4), moveIndex('End', 0, 0)]).toEqual([null, null, null]);
  });
});
