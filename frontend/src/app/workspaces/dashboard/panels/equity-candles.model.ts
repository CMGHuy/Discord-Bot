import type { CandlestickData, LineData, Time, UTCTimestamp } from 'lightweight-charts';

import { EquityBasis, EquityCandle, EquityTimeframe } from '../../../api/models';
import { money, num, pct, signed } from '../../../ui/format';
import { PERFORMANCE_CAVEAT } from '../../../ui/stat-tile';
import { LogicalWindow, PnlTone, RangeStats, drawdownTone, signTone } from './equity-range.model';

/**
 * Pure helpers for `sb-equity-candles` — spec v172 § 5. Everything here is
 * testable without a canvas; the component only wires these to the chart.
 */

export const BASIS_LABEL: Record<EquityBasis, string> = {
  mtm: 'Open + closed',
  realized: 'Closed trades only',
};

export const SEAM_LABEL = 'Recording started';
const CHANGE_PART_SUFFIX = 'vs prev close';

/** True for the readout part that carries the % change (it gets the tooltip). */
export const isChangePart = (part: string): boolean => part.endsWith(CHANGE_PART_SUFFIX);

export const CHANGE_PCT_TOOLTIP = `Change from the previous candle's close, not a return on capital. ${PERFORMANCE_CAVEAT}`;

const NY = 'Europe/Berlin';
const DAY = new Intl.DateTimeFormat('en-US', { timeZone: 'UTC', month: 'short', day: 'numeric', year: 'numeric' });
const NY_DAY = new Intl.DateTimeFormat('en-US', { timeZone: NY, month: 'short', day: 'numeric', year: 'numeric' });

export interface CandleColors {
  up: string;
  down: string;
  faint: string;
}

export function isIntraday(tf: EquityTimeframe): boolean {
  return tf === '1H' || tf === '4H';
}

/** Business-day string for 1D/1W; for 1H/4H the Berlin wall time read as
 *  if it were UTC, so the axis shows Berlin hours in every viewer zone. */
export function toChartTime(t: string, tf: EquityTimeframe): Time {
  if (!isIntraday(tf)) return t.slice(0, 10) as Time;
  return Math.floor(Date.parse(`${t.slice(0, 19)}Z`) / 1000) as UTCTimestamp;
}

/** A candle with no movement at all (O = H = L = C) draws nothing useful. */
export const isFlatCandle = (c: EquityCandle): boolean => c.o === c.h && c.h === c.l && c.l === c.c;

/** The candles worth drawing, in every view: flat ones are dropped. */
export function changedCandles(candles: readonly EquityCandle[]): EquityCandle[] {
  return candles.filter((c) => !isFlatCandle(c));
}

export function toSeriesData(
  candles: readonly EquityCandle[],
  tf: EquityTimeframe,
  colors: CandleColors,
): CandlestickData<Time>[] {
  const out: CandlestickData<Time>[] = [];
  let last = Number.NEGATIVE_INFINITY;
  for (const candle of candles) {
    let time = toChartTime(candle.t, tf);
    if (typeof time === 'number') {
      // The fall-back hour repeats on the wall clock (01:00 EDT, then 01:00
      // EST); the series must be strictly ascending, so a repeat sits 1s later.
      if (time <= last) time = (last + 1) as UTCTimestamp;
      last = time;
    }
    const point: CandlestickData<Time> = { time, open: candle.o, high: candle.h, low: candle.l, close: candle.c };
    if (candle.approx) {
      // Hollow: rebuilt from daily bars, its range is an outer bound.
      point.color = 'transparent';
      point.borderColor = candle.c >= candle.o ? colors.up : colors.down;
      point.wickColor = colors.faint;
    }
    out.push(point);
  }
  return out;
}

/** v277 §3.3: with fewer loaded candles than this the equity chart draws a line. */
export const EQUITY_LINE_BELOW = 12;

/** Counted on the candles loaded for the interval, never on the visible window. */
export function drawsAsLine(candleCount: number): boolean {
  return candleCount > 0 && candleCount < EQUITY_LINE_BELOW;
}

/** The same bars as a line of closes, at the same times. */
export function toLineData(candles: readonly CandlestickData<Time>[]): LineData<Time>[] {
  return candles.map(({ time, close }) => ({ time, value: close }));
}

function dayLabel(ymd: string): string {
  return DAY.format(new Date(`${ymd}T00:00:00Z`));
}

/** The Berlin calendar date of an instant. */
function recordingDate(iso: string): string {
  return NY_DAY.format(new Date(iso));
}

export function candleLabel(t: string, tf: EquityTimeframe): string {
  if (tf === '1W') return `Week of ${dayLabel(t.slice(0, 10))}`;
  if (tf === '1D') return dayLabel(t.slice(0, 10));
  return `${dayLabel(t.slice(0, 10))} ${t.slice(11, 16)} Berlin`;
}

function skippedNote(skipped: number): string {
  return `${skipped} position${skipped === 1 ? '' : 's'} not counted`;
}

export function readoutParts(
  candle: EquityCandle,
  basis: EquityBasis,
  currency: string,
  tf: EquityTimeframe,
): string[] {
  const parts = [
    candleLabel(candle.t, tf),
    `O ${num(candle.o)}`,
    `H ${num(candle.h)}`,
    `L ${num(candle.l)}`,
    `C ${num(candle.c)}`,
    money(candle.change, currency),
    `${pct(candle.change_pct)} ${CHANGE_PART_SUFFIX}`,
    BASIS_LABEL[basis],
  ];
  if (candle.approx) parts.push('approx');
  if (candle.skipped > 0) parts.push(skippedNote(candle.skipped));
  return parts;
}

export function emptyMessage(tf: EquityTimeframe, recordingSince: string | null): string {
  if (isIntraday(tf) && recordingSince) {
    return `No hourly samples yet — recording started ${recordingDate(recordingSince)}`;
  }
  return 'No equity samples yet';
}

export function approxCaption(recordingSince: string | null): string {
  const when = recordingSince ? recordingDate(recordingSince) : 'recording started';
  return `Before ${when}: rebuilt from daily bars — ranges are outer bounds`;
}

/** Index of the first recorded candle that follows a rebuilt one, or -1. */
export function seamIndex(candles: readonly EquityCandle[]): number {
  let sawApprox = false;
  for (let i = 0; i < candles.length; i++) {
    if (candles[i].approx) sawApprox = true;
    else if (sawApprox) return i;
  }
  return -1;
}

/** One readout segment and the colour it carries — spec v181 §5. The tone is
 *  decided here, never in the template, so the colour rule lives once. */
export interface ReadoutPart {
  text: string;
  tone: PnlTone;
}

/** v181 §4: the range summary's labels. "within range" on the drawdown on
 *  purpose: it is measured on closes, so it can be smaller than High→Low. */
export const RANGE_LABELS = {
  change: 'Equity change',
  high: 'High',
  low: 'Low',
  drawdown: 'Max drawdown within range',
} as const;

/** The hovered candle (v172 parts), its two change parts toned by sign. */
export function candleReadout(
  candle: EquityCandle,
  basis: EquityBasis,
  currency: string,
  tf: EquityTimeframe,
): ReadoutPart[] {
  const changeText = money(candle.change, currency);
  const tone = signTone(candle.change);
  return readoutParts(candle, basis, currency, tf).map((text) => ({
    text,
    tone: text === changeText || (isChangePart(text) && candle.change_pct !== null) ? tone : 'neutral',
  }));
}

function drawdownPart(pctValue: number | null): ReadoutPart {
  // Shown as a loss whichever sign the stats carry; an em dash is never coloured.
  if (pctValue === null) return { text: `${RANGE_LABELS.drawdown} —`, tone: 'neutral' };
  // Intl's decimal rounding matches the money/high/low readout at halfway values.
  const loss = pctValue === 0 ? 0 : -Math.abs(pctValue);
  // v195 §1.1 / v240 Decision 10: `signed` keeps num's Intl rounding, signs
  // the loss with a true minus, and prints a drawdown that rounds away as 0.00.
  return { text: `${RANGE_LABELS.drawdown} ${signed(loss)}%`, tone: drawdownTone(pctValue) };
}

/** The visible range in one line — spec v181 §4. */
export function rangeReadoutParts(stats: RangeStats | null, currency: string): ReadoutPart[] {
  if (!stats) return [];
  const share = stats.changePct === null ? '' : ` (${pct(stats.changePct)})`;
  return [
    { text: `${RANGE_LABELS.change} ${money(stats.change, currency)}${share}`, tone: signTone(stats.change) },
    { text: `${RANGE_LABELS.high} ${num(stats.high)}`, tone: 'neutral' },
    { text: `${RANGE_LABELS.low} ${num(stats.low)}`, tone: 'neutral' },
    drawdownPart(stats.maxDrawdownPct),
  ];
}

/** True while the newest candle is at least half on screen (a bar spans
 *  ±0.5 logical units around its index), or before the first range event. */
export function isAtLiveEdge(range: LogicalWindow | null, count: number): boolean {
  return range === null || count === 0 || range.to >= count - 1.5;
}

const TF_SECONDS: Record<EquityTimeframe, number> = {
  '1H': 3_600,
  '4H': 14_400,
  '1D': 86_400,
  '1W': 604_800,
};

const NY_ISO_DAY = new Intl.DateTimeFormat('en-CA', {
  timeZone: NY, year: 'numeric', month: '2-digit', day: '2-digit',
});

/** A run of whole buckets on the Berlin wall clock, `[from, to)`, in
 *  seconds read as if UTC — the same convention as `toChartTime`. */
export interface WallSpan {
  from: number;
  to: number;
}

function wallSeconds(t: string, tf: EquityTimeframe): number {
  const iso = isIntraday(tf) ? `${t.slice(0, 19)}Z` : `${t.slice(0, 10)}T00:00:00Z`;
  return Date.parse(iso) / 1000;
}

/** The span the in-window candles cover: first bucket start to last bucket end. */
export function wallSpan(candles: readonly EquityCandle[], tf: EquityTimeframe): WallSpan | null {
  const last = candles.at(-1);
  if (!last) return null;
  return { from: wallSeconds(candles[0].t, tf), to: wallSeconds(last.t, tf) + TF_SECONDS[tf] };
}

/** The span a preset asked for. A window `stillOpen` that reaches the newest candle stays open at
 *  its end, so the next bucket to be recorded still belongs to it. */
export function askedSpan(
  shown: readonly EquityCandle[],
  candles: readonly EquityCandle[],
  tf: EquityTimeframe,
  stillOpen: boolean,
): WallSpan | null {
  const span = wallSpan(shown, tf);
  return span && stillOpen && shown.at(-1) === candles.at(-1) ? { ...span, to: Number.POSITIVE_INFINITY } : span;
}

/** The candles whose bucket meets `span`, on whatever timeframe they are. */
export function candlesInSpan(
  span: WallSpan,
  candles: readonly EquityCandle[],
  tf: EquityTimeframe,
): EquityCandle[] {
  return candles.filter((candle) => {
    const start = wallSeconds(candle.t, tf);
    return start < span.to && start + TF_SECONDS[tf] > span.from;
  });
}

/** `setVisibleRange` arguments that show `span` on timeframe `tf`. */
export function chartRangeFor(span: WallSpan, tf: EquityTimeframe): { from: Time; to: Time } {
  const last = span.to - 1;
  if (isIntraday(tf)) return { from: span.from as UTCTimestamp, to: last as UTCTimestamp };
  const day = (seconds: number) => new Date(seconds * 1000).toISOString().slice(0, 10) as Time;
  return { from: day(span.from), to: day(last) };
}

/** v181 §3 edge of history: 1H/4H candles exist only since recording began,
 *  so zooming into an older 1D window stays on 1D rather than going blank. */
export function stepDownBlocked(
  tf: EquityTimeframe,
  first: EquityCandle | undefined,
  recordingSince: string | null,
): boolean {
  if (tf !== '1D') return false;
  if (!first || recordingSince === null) return true;
  return first.t.slice(0, 10) < NY_ISO_DAY.format(new Date(recordingSince));
}
