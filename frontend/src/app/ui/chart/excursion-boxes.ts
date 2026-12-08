import { UTCTimestamp } from 'lightweight-charts';

import { ChartBar, JournalEntry, TradeRow } from '../../api/models';
import { EXCURSION_EST_LABEL } from '../excursion-estimate';
import { ChartPalette } from './chart-theme';
import { barTimeFor } from './fill-markers';
import { BoxSpec } from './primitives/box-primitive';
import { rLabel } from './r-basis';

/**
 * v255 §1.3 / D2 -- MFE/MAE boxes from the server's stored prices (same stop
 * as `mfe_r`/`mae_r`); open trades get none. Any daily-sourced figure is an
 * estimate here (Handoff 6), wider than `isDailyEstimate`'s rule.
 */
export interface ExcursionBox {
  kind: 'mfe' | 'mae';
  spec: BoxSpec;
  label: string;
  estimate: boolean;
}

const DASH: readonly number[] = [4, 3];
const CLEAR = 'rgba(0, 0, 0, 0)';

const finite = (x: number | null | undefined): x is number => typeof x === 'number' && Number.isFinite(x);

function edgeTime(iso: string, bars: readonly ChartBar[]): UTCTimestamp | null {
  if (bars.length) return barTimeFor(iso, bars);
  const ts = Date.parse(iso) / 1000;
  return Number.isFinite(ts) ? (ts as UTCTimestamp) : null;
}

export function excursionBoxes(
  row: TradeRow, journal: JournalEntry | null, palette: ChartPalette, bars: readonly ChartBar[] = [],
): ExcursionBox[] {
  if (row.status !== 'CLOSED' || !journal || !finite(row.entry) || !row.opened_at || !row.closed_at) return [];
  const time1 = edgeTime(row.opened_at, bars);
  const time2 = edgeTime(row.closed_at, bars);
  if (time1 === null || time2 === null) return [];
  const entry = row.entry;
  const estimate = journal.excursion_source === 'daily';
  const box = (kind: 'mfe' | 'mae', r: number | null, price: number | null | undefined, border: string) => {
    if (!finite(r) || !finite(price) || price === entry) return null;
    const signed = kind === 'mfe' ? r : -r;
    // §1.3, zero draws nothing: test the rounding the label prints (an MAE of 0.05 prints 0.0R).
    if (Math.round(signed * 10) === 0) return null;
    const head = `${kind.toUpperCase()}${estimate ? ' ≈' : ''} ${rLabel(signed, { fixed: true })}`;
    const spec: BoxSpec = { time1, time2, price1: entry, price2: price, fill: CLEAR, border, dash: DASH };
    return { kind, spec, label: estimate ? `${head} ${EXCURSION_EST_LABEL}` : head, estimate };
  };
  return [
    box('mfe', journal.mfe_r, journal.mfe_price, palette.up),
    box('mae', journal.mae_r, journal.mae_price, palette.down),
  ].filter((b): b is ExcursionBox => b !== null);
}

export function excursionPrices(boxes: readonly ExcursionBox[]): number[] {
  return boxes.map((b) => b.spec.price2);
}
