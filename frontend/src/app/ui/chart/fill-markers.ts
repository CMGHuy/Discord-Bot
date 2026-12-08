import { UTCTimestamp } from 'lightweight-charts';

import { ChartBar, TradeRow } from '../../api/models';
import { STOPPED_REASONS, isGapStop } from '../attention/attention';
import { RBasis, rAt, rLabel } from './r-basis';

/**
 * v255 §1.2 -- the fills on the price pane, with text; pure. The exit shows
 * the runner leg's R plus the blended trade R, because "+1.1R" alone would
 * misreport a trade that banked +2R on half. No basis, no R (D1).
 */

export type FillKind = 'entry' | 'tp1' | 'exit';

export interface FillMarker {
  kind: FillKind;
  time: UTCTimestamp;
  price: number;
  text: string;
  tone: 'up' | 'down' | 'neutral';
  /** Label above the bar: a long's exits, a short's entry. */
  above: boolean;
}

const GAP_REASONS: ReadonlySet<string> = new Set(['gap_through_stop', 'open_through_stop']);
/** An instant this many bar-spacings past the last bar is outside the frame. */
const SLACK_BARS = 3;
const ZERO_R = 0.05;

const finite = (x: number | null | undefined): x is number => typeof x === 'number' && Number.isFinite(x);

function spacing(bars: readonly ChartBar[]): number {
  return bars.length > 1 ? (bars[bars.length - 1].t - bars[0].t) / (bars.length - 1) : 86_400;
}

export function barTimeFor(iso: string, bars: readonly ChartBar[]): UTCTimestamp | null {
  const ts = Date.parse(iso) / 1000;
  if (!Number.isFinite(ts) || bars.length === 0 || ts < bars[0].t) return null;
  if (ts > bars[bars.length - 1].t + SLACK_BARS * spacing(bars)) return null;
  let found = bars[0].t;
  for (const b of bars) {
    if (b.t > ts) break;
    found = b.t;
  }
  return found as UTCTimestamp;
}

export function stackLabels(ys: readonly number[], gapPx: number): number[] {
  const order = ys.map((y, i) => ({ y, i })).sort((a, b) => a.y - b.y || a.i - b.i);
  const out = new Array<number>(ys.length);
  let previous = Number.NEGATIVE_INFINITY;
  for (const { y, i } of order) {
    previous = Math.max(y, previous + gapPx);
    out[i] = previous;
  }
  return out;
}

const toneOf = (r: number | null): FillMarker['tone'] =>
  r === null || Math.abs(r) < ZERO_R ? 'neutral' : r > 0 ? 'up' : 'down';

const fractionText = (f: number | null): string =>
  f === null || Math.abs(f - 0.5) < 1e-6 ? '½' : `${Math.round(f * 100)}%`;

function entryMarker(row: TradeRow, bars: readonly ChartBar[], long: boolean): FillMarker | null {
  if (!finite(row.entry) || !row.opened_at) return null;
  const time = barTimeFor(row.opened_at, bars);
  if (time === null) return null;
  const text = `${long ? 'BUY' : 'SELL'} ${row.entry.toFixed(2)}`;
  return { kind: 'entry', time, price: row.entry, text, tone: 'neutral', above: !long };
}

function firstReach(bars: readonly ChartBar[], price: number, after: UTCTimestamp | null): UTCTimestamp | null {
  if (after === null) return null;
  const hit = bars.find((b) => b.t > after && b.l <= price && price <= b.h);
  return hit ? (hit.t as UTCTimestamp) : null;
}

function tp1Marker(
  row: TradeRow, basis: RBasis | null, bars: readonly ChartBar[], partialAt: string | null,
  long: boolean, entryTime: UTCTimestamp | null,
): FillMarker | null {
  const price = row.banked_exit_price;
  if (!finite(price) || !finite(row.banked_r)) return null;
  const time = partialAt ? barTimeFor(partialAt, bars) : firstReach(bars, price, entryTime);
  if (time === null) return null;
  const head = `TP1 ${fractionText(row.banked_fraction)}`;
  const text = basis ? `${head} ${rLabel(row.banked_r, { fixed: true })}` : head;
  return { kind: 'tp1', time, price, text, tone: toneOf(row.banked_r), above: long };
}

function exitWord(row: TradeRow): 'GAP' | 'STOP' | 'EXIT' {
  const reason = row.close_reason ?? '';
  if (GAP_REASONS.has(reason) || isGapStop(row)) return 'GAP';
  return STOPPED_REASONS.has(reason) ? 'STOP' : 'EXIT';
}

function exitText(row: TradeRow, legR: number | null): string {
  const word = exitWord(row);
  if (legR === null) return word;
  const leg = word === 'EXIT' ? rLabel(legR, { fixed: true }) : rLabel(legR);
  const blended = finite(row.banked_r) && finite(row.r_multiple);
  return blended ? `${word} ${leg} · trade ${rLabel(row.r_multiple as number, { fixed: true })}` : `${word} ${leg}`;
}

function exitMarker(row: TradeRow, basis: RBasis | null, bars: readonly ChartBar[], long: boolean): FillMarker | null {
  const price = finite(row.runner_exit_price) ? row.runner_exit_price : row.exit_price;
  if (row.status !== 'CLOSED' || !finite(price) || !row.closed_at) return null;
  const time = barTimeFor(row.closed_at, bars);
  if (time === null) return null;
  const legR = basis ? rAt(price, basis) : null;
  return { kind: 'exit', time, price, text: exitText(row, legR), tone: toneOf(legR ?? row.r_multiple), above: long };
}

export function fillMarkers(
  row: TradeRow, basis: RBasis | null, bars: readonly ChartBar[], partialAt: string | null,
): FillMarker[] {
  const long = row.direction !== 'bearish';
  const entry = entryMarker(row, bars, long);
  const tp1 = tp1Marker(row, basis, bars, partialAt, long, entry?.time ?? null);
  const exit = exitMarker(row, basis, bars, long);
  return [entry, tp1, exit].filter((m): m is FillMarker => m !== null);
}
