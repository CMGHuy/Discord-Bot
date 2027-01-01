import { num } from '../format';
import { CHART_CHROME, tokenPx } from './chart-frame';
import { TICK_FALLBACK_PX } from './chart-theme';

/** Least px between two labelled x ticks: a six-character figure at the 125% text step, with air. */
export const TICK_GAP_X = 84;

/** One digit of the mono face, in em (SB Desk Mono, 600 of 1000 units). */
const MONO_ADVANCE = 0.6;
const GUTTER_AIR = 8;

/**
 * Round values (1, 2 or 5 times a power of ten apart) inside [min, max], at
 * most `count` steps over the span, so two ticks are never nearer than
 * span/count. Fewer than two such values: the two ends, so an axis always
 * shows a scale. One value for a flat range, none for an empty one.
 */
export function lineChartTicks(min: number, max: number, count = 4): number[] {
  const span = max - min;
  if (!Number.isFinite(span)) return [];
  if (span <= 0) return [min];
  const raw = span / Math.max(1, count);
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = power * ([1, 2, 5, 10].find((m) => m * power >= raw * (1 - 1e-9)) ?? 10);
  const first = Math.ceil(min / step - 1e-9);
  const last = Math.floor(max / step + 1e-9);
  const ticks = Array.from({ length: Math.max(0, last - first + 1) }, (_, i) =>
    Number(((first + i) * step).toPrecision(12)));
  return ticks.length >= 2 ? ticks : [min, max];
}

/** The ticks as plain figures, all with the decimals the finest one needs (two at most). */
export function tickLabels(ticks: readonly number[]): string[] {
  const exact = (d: number) => ticks.every((t) => Math.abs(Number(t.toFixed(d)) - t) < 1e-9);
  const decimals = [0, 1, 2].find(exact) ?? 2;
  return ticks.map((t) => num(t, decimals));
}

/** Width of a y axis's label column: its longest label at the live tick size, plus air. */
export function axisGutter(labels: readonly string[]): number {
  const longest = Math.max(0, ...labels.map((label) => label.length));
  return Math.ceil(longest * tokenPx(CHART_CHROME.tickSize, TICK_FALLBACK_PX) * MONO_ADVANCE) + GUTTER_AIR;
}
