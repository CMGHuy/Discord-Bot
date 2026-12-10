import { describe, expect, it } from 'vitest';

import { AnalyticsRHistogram, RHistogramBin } from '../../../api/models';
import { binLabel, isLossBin, rDistribution, rPosition } from './r-distribution';

/** The server's 14 bins (V255-3): open, twelve of 0.5R from −2, open. */
const BINS: RHistogramBin[] = [
  { lo: null, hi: -2, n: 3 },
  ...Array.from({ length: 12 }, (_, i) => ({ lo: -2 + i * 0.5, hi: -1.5 + i * 0.5, n: i })),
  { lo: 4, hi: null, n: 5 },
];
const body = (over: Partial<AnalyticsRHistogram> = {}): AnalyticsRHistogram => ({
  bins: BINS, mean_r: 0.21, median_r: -0.1, mean_r_ex_top: 0.17, skipped_n: 0, as_of: '2026-11-20',
  scope: { from: null, to: null, ledger: 'main', strategy: null, horizon: null, direction: null }, n: 782, ...over,
});

describe('binLabel (v255 §2.2)', () => {
  it('signs every edge with a true minus and leaves zero bare', () => {
    expect(BINS.map(binLabel)).toEqual([
      '< −2R', '−2 to −1.5R', '−1.5 to −1R', '−1 to −0.5R', '−0.5 to 0R', '0 to +0.5R', '+0.5 to +1R',
      '+1 to +1.5R', '+1.5 to +2R', '+2 to +2.5R', '+2.5 to +3R', '+3 to +3.5R', '+3.5 to +4R', '≥ +4R',
    ]);
    expect(BINS.map(binLabel).join('')).not.toContain('-');
  });

  it('marks exactly the bins below zero as losses, the open one included', () => {
    const losses = BINS.map((b) => isLossBin({ label: binLabel(b), count: b.n }));
    expect(losses).toEqual([...Array(5).fill(true), ...Array(9).fill(false)]);
  });
});

describe('rPosition', () => {
  it('maps R to bin units', () => {
    expect([-2, -1.75, 0, 0.25, 3.75].map((r) => rPosition(r, BINS))).toEqual([1, 1.5, 5, 5.5, 12.5]);
  });

  it('sits mid-bin in an open bin, and stays in range at every edge', () => {
    expect([-9, -2.0001, 4, 30].map((r) => rPosition(r, BINS))).toEqual([0.5, 0.5, 13.5, 13.5]);
  });
});

describe('rDistribution (v255 §2.2, §2.4)', () => {
  it('reads bins, both markers, the caption with N, ledger and basis, and the mean without the top trade', () => {
    const d = rDistribution(body(), 'main')!;
    expect(d.bins).toHaveLength(14);
    expect(d.bins[0]).toEqual({ label: '< −2R', count: 3 });
    expect(d.bins[13]).toEqual({ label: '≥ +4R', count: 5 });
    expect(d.markers.map((m) => [m.label, m.muted])).toEqual([['mean +0.21R', false], ['median −0.10R', false]]);
    expect(d.markers[0].position).toBeCloseTo(5.42, 6);
    expect(d.caption).toBe(
      'mean +0.21R · median −0.10R · N=782 · main ledger · realised, before tax; gross of fees');
    expect(d.exTop).toBe('+0.17R without the top trade');
    expect([d.smallN, d.summary]).toEqual([false, 'R distribution, N=782, mean +0.21R, median −0.10R']);
  });

  it('mutes the markers below 30 and keeps the bins; 30 is enough', () => {
    const thin = rDistribution(body({ n: 29 }), 'main')!;
    expect([thin.smallN, thin.markers.every((m) => m.muted), thin.bins.length]).toEqual([true, true, 14]);
    expect(thin.caption).toContain('N=29, too few trades to judge');
    expect(rDistribution(body({ n: 30 }), 'main')!.smallN).toBe(false);
  });

  it('flags the weak ledger', () => {
    expect(rDistribution(body(), 'both')!.caption)
      .toContain('main + weak ledgers · realised, before tax; gross of fees · includes weak-ledger trades (unvalidated)');
    expect(rDistribution(body(), 'main')!.caption).not.toContain('unvalidated');
  });

  it('names the trades left out for want of an R', () => {
    expect(rDistribution(body({ skipped_n: 3 }), 'main')!.caption).toContain(' · 3 without a computable R left out');
    expect(rDistribution(body(), 'main')!.caption).not.toContain('left out');
  });

  it('drops what the server could not compute', () => {
    const one = rDistribution(body({ n: 1, mean_r_ex_top: null }), 'main')!;
    expect(one.exTop).toBeNull();
    expect(rDistribution(body({ mean_r: null, median_r: null }), 'main')!.markers).toEqual([]);
  });

  it('is null for no payload, for an empty scope and for no bins', () => {
    expect(rDistribution(null, 'main')).toBeNull();
    expect(rDistribution(body({ n: 0, bins: [], mean_r: null, median_r: null }), 'main')).toBeNull();
    expect(rDistribution(body({ bins: [] }), 'main')).toBeNull();
  });
});
