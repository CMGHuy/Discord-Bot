/**
 * v277 §2.4 (correction 5): the stop-to-target bar's geometry. It sits beside the parity code, never inside it:
 * `positionProgress` (position-progress.ts), its Python twin swingbot/admin/api_v1/trade_progress.py and their
 * shared fixture tests/fixtures/v248/progress_cases.json are unchanged. This reads the row and the price directly.
 *
 * Stop is always the left end and target the right, for longs and shorts alike; percentages are clamped, and
 * "past" is decided on the raw price. A trailing runner draws trailing stop, price and best price, labelled
 * "Trailing, no target", and never the missing-data state. Pure, no Angular imports.
 */
import { hasPosition } from './position-progress';
import type { PriceKind } from './position-progress';

export interface LadderInput {
  status: string;
  direction?: string | null;
  entry: number | null;
  stop_loss: number | null;
  risk_stop?: number | null;
  target: number | null;
  runner_best?: number | null;
  bar_kind?: string | null;
}

export interface LadderGeometry {
  kind: 'standard' | 'trailing' | 'empty';
  left: { label: 'Stop' | 'Trailing stop'; price: number } | null;
  right: { label: 'Target' | 'Best price'; price: number } | null;
  entryPct: number | null;
  pricePct: number | null;
  marker: 'live' | 'hollow' | 'none';
  past: 'stop' | 'target' | null;
  notes: readonly string[];
}

export const LADDER_NOTES = {
  pastStop: 'Past stop',
  pastTarget: 'Past target',
  stopMoved: 'Stop moved',
  trailing: 'Trailing, no target',
} as const;

const TERMINAL: ReadonlySet<string> = new Set(['CLOSED', 'CANCELLED']);
const EMPTY: LadderGeometry = {
  kind: 'empty', left: null, right: null, entryPct: null, pricePct: null, marker: 'none', past: null, notes: [],
};

const isNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);
const clampPct = (v: number): number => Math.max(0, Math.min(100, v));
const round1 = (v: number): number => Math.round(v * 10) / 10;

/** Percent of the way from the left level to the right one; one formula serves both sides. */
function along(left: number, right: number, value: number): number {
  return round1(clampPct(((value - left) / (right - left)) * 100));
}

/** Beyond the stop, or beyond the target when there is one, on the raw price. Exactly at a level is not past. */
function pastOf(short: boolean, price: number | null, stop: number, target: number | null): 'stop' | 'target' | null {
  if (price === null) return null;
  if (short ? price > stop : price < stop) return 'stop';
  if (target !== null && (short ? price < target : price > target)) return 'target';
  return null;
}

function markerOf(pricePct: number | null, kind: PriceKind): LadderGeometry['marker'] {
  if (pricePct === null) return 'none';
  return kind === 'prev_close' ? 'hollow' : 'live';
}

function standardLadder(row: LadderInput, price: number | null, kind: PriceKind): LadderGeometry {
  const { entry, stop_loss: stop, target } = row;
  if (!hasPosition(row.status) || !isNum(stop) || !isNum(target)) return EMPTY;
  const short = row.direction === 'bearish';
  if (short ? target >= stop : target <= stop) return EMPTY;
  const past = pastOf(short, price, stop, target);
  const notes: string[] = [];
  if (past !== null) notes.push(past === 'stop' ? LADDER_NOTES.pastStop : LADDER_NOTES.pastTarget);
  if (isNum(row.risk_stop) && row.risk_stop !== stop) notes.push(LADDER_NOTES.stopMoved);
  const pricePct = price === null ? null : along(stop, target, price);
  return {
    kind: 'standard',
    left: { label: 'Stop', price: stop },
    right: { label: 'Target', price: target },
    entryPct: isNum(entry) ? along(stop, target, entry) : null,
    pricePct,
    marker: markerOf(pricePct, kind),
    past,
    notes,
  };
}

/** Without a usable best price the price is the right end, unless it is past the stop. */
function trailingPct(short: boolean, price: number | null, stop: number | null, best: number | null): number | null {
  if (price === null || stop === null) return null;
  if (best !== null) return along(stop, best, price);
  return pastOf(short, price, stop, null) === 'stop' ? 0 : 100;
}

function trailingLadder(row: LadderInput, price: number | null, kind: PriceKind): LadderGeometry {
  const short = row.direction === 'bearish';
  const stop = isNum(row.stop_loss) ? row.stop_loss : null;
  const rawBest = isNum(row.runner_best) ? row.runner_best : null;
  const best = stop !== null && rawBest !== null && (short ? rawBest < stop : rawBest > stop) ? rawBest : null;
  const past = stop === null ? null : pastOf(short, price, stop, null);
  const pricePct = trailingPct(short, price, stop, best);
  return {
    kind: 'trailing',
    left: stop === null ? null : { label: 'Trailing stop', price: stop },
    right: best === null ? null : { label: 'Best price', price: best },
    entryPct: null,
    pricePct,
    marker: markerOf(pricePct, kind),
    past,
    notes: past === 'stop' ? [LADDER_NOTES.trailing, LADDER_NOTES.pastStop] : [LADDER_NOTES.trailing],
  };
}

export function ladderGeometry(row: LadderInput, price: number | null, kind: PriceKind): LadderGeometry {
  const p = isNum(price) ? price : null;
  if (row.bar_kind === 'trailing' && !TERMINAL.has(row.status)) return trailingLadder(row, p, kind);
  return standardLadder(row, p, kind);
}
