import { ChartLevels, TradeRow } from '../../api/models';

/**
 * v255 D1 -- the R scale the trade chart speaks: measured from the ORIGINAL
 * stop the position was sized against (`risk_stop`), falling back to
 * `stop_loss` only when the row has none. `stop_loss` is the working stop
 * once a plan is PARTIAL; measuring from it would call a break-even stop
 * zero risk and disagree with `r_realized`. No stop, or zero risk, means no
 * R anywhere on the chart -- never a guessed one.
 */
export interface RBasis {
  entry: number;
  risk: number;
  /** +1 long, −1 short: one formula serves both sides. */
  dir: 1 | -1;
}

/** Below this a working stop is break-even: it would print as 0.0R anyway. */
const BE_TOLERANCE_R = 0.05;
const SAME_PRICE = 1e-9;

const finite = (x: number | null | undefined): x is number => typeof x === 'number' && Number.isFinite(x);

export function rBasis(
  row: Pick<TradeRow, 'entry' | 'risk_stop' | 'stop_loss' | 'direction'> | null,
): RBasis | null {
  if (!row || !finite(row.entry)) return null;
  const stop = finite(row.risk_stop) ? row.risk_stop : row.stop_loss;
  if (!finite(stop)) return null;
  const risk = Math.abs(row.entry - stop);
  if (!(risk > 0)) return null;
  return { entry: row.entry, risk, dir: row.direction === 'bearish' ? -1 : 1 };
}

export function rAt(price: number, b: RBasis): number {
  return ((price - b.entry) * b.dir) / b.risk;
}

/** `+2R` in a plan tag, `+2.0R` in a fill label (`fixed`); U+2212 minus;
 *  zero (after rounding to one decimal) takes no sign. */
export function rLabel(r: number, opts: { fixed?: boolean } = {}): string {
  const rounded = Math.round(r * 10) / 10;
  if (rounded === 0) return opts.fixed ? '0.0R' : '0R';
  const magnitude = Math.abs(rounded);
  const text = opts.fixed || !Number.isInteger(magnitude) ? magnitude.toFixed(1) : String(magnitude);
  return `${rounded < 0 ? '−' : '+'}${text}R`;
}

/** The chart's levels re-based for D1: the stop line at the original stop,
 *  and the trailed stop (from the chart payload, else the row's working
 *  `stop_loss`) as its own line whenever it has moved. */
export function levelsWithBasis(levels: ChartLevels, row: TradeRow | null): ChartLevels {
  if (!row) return levels;
  const original = [row.risk_stop, levels.stop, row.stop_loss].find(finite) ?? null;
  const trailed = [levels.working_stop, row.stop_loss].find(finite) ?? null;
  const moved = trailed !== null && original !== null && Math.abs(trailed - original) > SAME_PRICE;
  return { ...levels, stop: original, working_stop: moved ? trailed : null };
}

export function workingStopTag(
  working: number | null,
  b: RBasis,
): { kind: 'BE' | 'TS'; r: number; text: string } | null {
  if (!finite(working)) return null;
  const r = rAt(working, b);
  if (Math.abs(r) < BE_TOLERANCE_R) return { kind: 'BE', r: 0, text: 'BE 0R' };
  return { kind: 'TS', r, text: `TS ${rLabel(r)}` };
}

/** D5: on a phone the R labels leave the plot and live in the info strip. */
export function planStripText(levels: ChartLevels, b: RBasis | null): string | null {
  const ws = b ? workingStopTag(levels.working_stop, b) : null;
  const entries: [string, number | null][] = [
    ['E', levels.entry], ['SL', levels.stop], ['TP1', levels.target1], ['TP2', levels.target2],
    [ws?.kind ?? 'WS', levels.working_stop],
  ];
  const parts = entries
    .filter((e): e is [string, number] => finite(e[1]))
    .map(([key, price]) => (b ? `${key} ${price.toFixed(2)} ${rLabel(rAt(price, b))}` : `${key} ${price.toFixed(2)}`));
  return parts.length ? parts.join(' · ') : null;
}
