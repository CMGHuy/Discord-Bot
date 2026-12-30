import { describe, expect, it } from 'vitest';

import { resolveToken } from './testing/resolve-token';
import { deltaE, oklab } from './testing/colour-distance';

/** OKLCH lightness and chroma, for the validator's band and floor. */
function oklch(hex: string): { l: number; c: number } {
  const [L, A, B] = oklab(hex);
  return { l: L, c: Math.hypot(A, B) };
}

const SERIES = Array.from({ length: 6 }, (_, i) => `--chart-${i + 1}`);

describe('the chart series namespace', () => {
  // The same pair test_chart_theme.py pins: the old pink resistance line was
  // 5.9 from loss in OKLab (15.4 under CIE76) and read as a loss.
  it('measures OKLab distance on the validator scale', () => {
    expect(Math.abs(deltaE('#ec407a', '#ff5470') - 5.9)).toBeLessThan(0.1);
    expect(Math.abs(deltaE('#c97a22', '#ff5470') - 15.6)).toBeLessThan(0.1);
  });

  for (const name of SERIES) {
    it(`defines ${name}`, () => expect(resolveToken(name)).toMatch(/^#[0-9a-f]{6}$/i));
  }

  // G9. Green means gain and red means loss everywhere else in this app; a
  // series that happened to be either would be lying.
  for (const name of SERIES) {
    for (const valence of ['--pos', '--neg']) {
      it(`${name} is not confusable with ${valence}`, () => {
        expect(deltaE(resolveToken(name), resolveToken(valence))).toBeGreaterThan(10);
      });
    }
  }

  it('keeps adjacent series distinguishable at 1px stroke', () => {
    for (let i = 0; i < SERIES.length - 1; i++) {
      expect(deltaE(resolveToken(SERIES[i]), resolveToken(SERIES[i + 1]))).toBeGreaterThan(15);
    }
  });

  // v80 D2. The band and floor the dataviz validator applies for a dark
  // surface. A series outside the band is either too dim to find at 1px or
  // bright enough to read as a highlight; below the chroma floor it reads
  // as grey. Series are no longer pinned to --accent/--info/--warn: C's
  // lavender info fails this floor and its amber fails the band.
  for (const name of SERIES) {
    it(`${name} sits inside the dark-surface lightness band`, () => {
      const { l } = oklch(resolveToken(name));
      expect(l).toBeGreaterThanOrEqual(0.48);
      expect(l).toBeLessThanOrEqual(0.67);
    });

    it(`${name} clears the chroma floor`, () => {
      expect(oklch(resolveToken(name)).c).toBeGreaterThanOrEqual(0.1);
    });
  }

  // v277 §3.3: --accent is the entry line and --warn the working stop on a price chart; the MACD and
  // RSI lines under it use --chart-1 and --chart-2 and must not be taken for either.
  for (const name of ['--chart-1', '--chart-2']) {
    for (const line of ['--accent', '--warn']) {
      it(`${name} is not confusable with the ${line} plan line`, () => {
        expect(deltaE(resolveToken(name), resolveToken(line))).toBeGreaterThan(10);
      });
    }
  }
});

/** WCAG 2.1 contrast ratio of two `#rrggbb` colours. */
function ratio(fg: string, bg: string): number {
  const luminance = (hex: string) => {
    const channel = (i: number) => {
      const c = parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16) / 255;
      return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    };
    return 0.2126 * channel(0) + 0.7152 * channel(1) + 0.0722 * channel(2);
  };
  const [a, b] = [luminance(fg), luminance(bg)].sort((x, y) => y - x);
  return (a + 0.05) / (b + 0.05);
}

/**
 * Spec v167 § 2 and Amendment 6 (new in v167). A series is a 1px line on the
 * chart ground, `--surface` (chart-container.ts; the PNG's CHART_BG), and
 * WCAG 1.4.11 asks 3:1 of a graphical object. The floor is checked on
 * `--surface` only, deliberately: on `--surface-overlay` chart-2 measures 4.00:1 and chart-6
 * 4.10:1 in Trading desk (3.21:1 and 3.28:1 in Dark blue), and a series colour there (a
 * tooltip swatch) carries no text.
 * A failure reopens the spec's palette table; it never lowers this number.
 */
describe('the chart series on the chart ground', () => {
  for (const name of SERIES) {
    it(`${name} clears 3:1 on --surface`, () => {
      expect(ratio(resolveToken(name), resolveToken('--surface'))).toBeGreaterThanOrEqual(3);
    });
  }
});
