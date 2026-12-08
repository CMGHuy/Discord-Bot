import { ChartBar, ChartLevels, TradeRow } from '../../api/models';
import { RBasis, rAt, rLabel } from './r-basis';

/**
 * v255 §1.4 -- what the crosshair reads at one bar. One source for the
 * desktop card and the touch info strip, so both say the same thing. R is
 * from the original stop (D1); the hold day counts Mon–Fri calendar days
 * (no exchange calendar here, so a holiday counts).
 */
export interface CrosshairFields {
  date: string;
  holdDay: number | null;
  holdTotal: number | null;
  open: number;
  high: number;
  low: number;
  close: number;
  rFromEntry: number | null;
  toTargetPct: number | null;
}

/** Space between the crosshair and the card, in CSS px. */
export const CARD_GAP_PX = 16;

const DAY_MS = 86_400_000;
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

const finite = (x: number | null | undefined): x is number => typeof x === 'number' && Number.isFinite(x);
const utcDay = (ms: number) => Math.floor(ms / DAY_MS) * DAY_MS;

/** Mon–Fri days from `fromMs` to `toMs`, both ends counted; null when `to` is earlier. */
function weekdays(fromMs: number, toMs: number): number | null {
  const a = utcDay(fromMs);
  const b = utcDay(toMs);
  if (b < a) return null;
  let n = 0;
  for (let d = a; d <= b; d += DAY_MS) {
    const w = new Date(d).getUTCDay();
    if (w !== 0 && w !== 6) n += 1;
  }
  return n;
}

export function barDate(t: number): string {
  const d = new Date(t * 1000);
  return `${WEEKDAYS[d.getUTCDay()]} ${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
}

function hold(barMs: number, row: TradeRow | null): { day: number | null; total: number | null } {
  const opened = row?.opened_at ? Date.parse(row.opened_at) : NaN;
  if (!Number.isFinite(opened)) return { day: null, total: null };
  const closed = row?.closed_at ? Date.parse(row.closed_at) : NaN;
  const hasClose = Number.isFinite(closed);
  if (hasClose && utcDay(barMs) > utcDay(closed)) return { day: null, total: null };
  const day = weekdays(opened, barMs);
  return { day, total: day !== null && hasClose ? weekdays(opened, closed) : null };
}

function nextTarget(close: number, dir: 1 | -1, levels: ChartLevels | null): number | null {
  const ahead = [levels?.target1, levels?.target2].filter(finite).filter((p) => (p - close) * dir > 0);
  if (!ahead.length) return null;
  return dir === 1 ? Math.min(...ahead) : Math.max(...ahead);
}

export function crosshairFields(
  bar: ChartBar, row: TradeRow | null, b: RBasis | null, levels: ChartLevels | null,
): CrosshairFields {
  const { day, total } = hold(bar.t * 1000, row);
  const dir = b?.dir ?? (row?.direction === 'bearish' ? -1 : 1);
  const target = nextTarget(bar.c, dir, levels);
  return {
    date: barDate(bar.t),
    holdDay: day,
    holdTotal: total,
    open: bar.o,
    high: bar.h,
    low: bar.l,
    close: bar.c,
    rFromEntry: b ? rAt(bar.c, b) : null,
    toTargetPct: target === null || bar.c === 0 ? null : (Math.abs(target - bar.c) / bar.c) * 100,
  };
}

function holdText(f: CrosshairFields): string | null {
  if (f.holdDay === null) return null;
  return f.holdTotal === null ? `day ${f.holdDay} of hold` : `day ${f.holdDay} of ${f.holdTotal}`;
}

export function crosshairLines(f: CrosshairFields): string[] {
  const p = (x: number) => x.toFixed(2);
  const hd = holdText(f);
  const reading = [
    f.rFromEntry === null ? null : `${rLabel(f.rFromEntry, { fixed: true })} from entry`,
    f.toTargetPct === null ? null : `${f.toTargetPct.toFixed(1)}% to target`,
  ].filter((s): s is string => s !== null);
  return [
    hd ? `${f.date} · ${hd}` : f.date,
    `O ${p(f.open)} H ${p(f.high)} L ${p(f.low)} C ${p(f.close)}`,
    ...(reading.length ? [reading.join(' · ')] : []),
  ];
}

/** The card sits right of the crosshair unless it would cross the edge. */
export function cardSide(x: number, width: number, cardW: number): 'left' | 'right' {
  return x + CARD_GAP_PX + cardW > width ? 'left' : 'right';
}
