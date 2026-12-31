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
  const text = `${long ? 'Buy' : 'Sell'} ${row.entry.toFixed(2)}`;
  return { kind: 'entry', time, price: row.entry, text, tone: 'neutral', above: !long };
}

function firstReach(bars: readonly ChartBar[], price: number, after: UTCTimestamp | null): UTCTimestamp | null {
  if (after === null) return null;
  const hit = bars.find((b) => b.t > after && b.l <= price && price <= b.h);
  return hit ? (hit.t as UTCTimestamp) : null;
}

/** A CLOSED row carries TP1 under `closed_fills`; a PARTIAL one under `banked_*`. */
function tp1Fill(row: TradeRow) {
  return row.closed_fills?.tp1
    ?? { exit_price: row.banked_exit_price, r: row.banked_r, fraction: row.banked_fraction };
}

function tp1Marker(
  row: TradeRow, basis: RBasis | null, bars: readonly ChartBar[], partialAt: string | null,
  long: boolean, entryTime: UTCTimestamp | null,
): FillMarker | null {
  const { exit_price: price, r, fraction } = tp1Fill(row);
  if (!finite(price) || !finite(r)) return null;
  const time = partialAt ? barTimeFor(partialAt, bars) : firstReach(bars, price, entryTime);
  if (time === null) return null;
  const head = `Target 1 ${fractionText(fraction)}`;
  const text = basis ? `${head} ${rLabel(r, { fixed: true })}` : head;
  return { kind: 'tp1', time, price, text, tone: toneOf(r), above: long };
}

/** The gap is judged on the exit's own fill against the stop in force at the
 *  close; a CLOSED row's `stop_loss` is the original stop, not a trailed one. */
function exitWord(row: TradeRow, price: number): 'Gap' | 'Stop' | 'Exit' {
  const reason = row.close_reason ?? '';
  const working = row.closed_fills?.stop;
  const stop = finite(working) ? working : row.stop_loss;
  if (GAP_REASONS.has(reason) || isGapStop({ ...row, exit_price: price, stop_loss: stop })) return 'Gap';
  return STOPPED_REASONS.has(reason) ? 'Stop' : 'Exit';
}

/** ` · trade <r>` for a trade that banked TP1: the whole trade's R, never `r_multiple` (a leg's on a leg row). */
function blendedText(row: TradeRow): string {
  const fills = row.closed_fills;
  return fills?.tp1 && finite(fills.trade_r) ? ` · trade ${rLabel(fills.trade_r, { fixed: true })}` : '';
}

function exitText(row: TradeRow, price: number, legR: number | null): string {
  const word = exitWord(row, price);
  if (legR === null) return word;
  const leg = word === 'Exit' ? rLabel(legR, { fixed: true }) : rLabel(legR);
  return `${word} ${leg}${blendedText(row)}`;
}

function exitMarker(row: TradeRow, basis: RBasis | null, bars: readonly ChartBar[], long: boolean): FillMarker | null {
  const price = finite(row.runner_exit_price) ? row.runner_exit_price : row.exit_price;
  if (row.status !== 'CLOSED' || !finite(price) || !row.closed_at) return null;
  const time = barTimeFor(row.closed_at, bars);
  if (time === null) return null;
  const legR = basis ? rAt(price, basis) : null;
  return { kind: 'exit', time, price, text: exitText(row, price, legR), tone: toneOf(legR ?? row.r_multiple), above: long };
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
