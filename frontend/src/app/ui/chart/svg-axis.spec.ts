import { describe, expect, it } from 'vitest';

import { TICK_GAP_X, axisGutter, lineChartTicks, tickLabels } from './svg-axis';

describe('lineChartTicks (v277 §3.3)', () => {
  it.each([
    { min: 0, max: 100, count: 4, ticks: [0, 50, 100] },
    { min: 0, max: 0.3, count: 3, ticks: [0, 0.1, 0.2, 0.3] },
    { min: -0.4, max: 1.1, count: 4, ticks: [0, 0.5, 1] },
    { min: 0, max: 37, count: 5, ticks: [0, 10, 20, 30] },
  ])('gives round values inside $min..$max', ({ min, max, count, ticks }) => {
    expect(lineChartTicks(min, max, count)).toEqual(ticks);
  });

  it('never packs more than count steps in, so a caller can size count from its width', () => {
    for (const [min, max] of [[0, 7], [-3.3, 9.1], [12, 13], [0, 0.0042]]) {
      const ticks = lineChartTicks(min, max, 3);
      for (let i = 1; i < ticks.length; i += 1) expect(ticks[i] - ticks[i - 1]).toBeGreaterThanOrEqual((max - min) / 3 - 1e-9);
    }
  });

  it('falls back to the two ends when fewer than two round values fit', () => {
    expect(lineChartTicks(6, 9, 1)).toEqual([6, 9]);
  });

  it('gives a flat range its one value, and an empty one none', () => {
    expect(lineChartTicks(5, 5)).toEqual([5]);
    expect(lineChartTicks(Infinity, -Infinity)).toEqual([]);
  });
});

describe('tickLabels and axisGutter', () => {
  it('prints every tick with the decimals the finest one needs, and a true minus', () => {
    expect(tickLabels([0, 0.5, 1])).toEqual(['0.0', '0.5', '1.0']);
    expect(tickLabels([-10, 0, 1000])).toEqual(['−10', '0', '1,000']);
    expect(tickLabels([])).toEqual([]);
  });

  it('is wide enough for the longest label in the mono face at the text floor', () => {
    expect(axisGutter(['0', '−12.50%'])).toBeGreaterThanOrEqual(7 * 12.5 * 0.6);
    expect(axisGutter([])).toBe(8);
    expect(TICK_GAP_X).toBe(84);
  });
});
