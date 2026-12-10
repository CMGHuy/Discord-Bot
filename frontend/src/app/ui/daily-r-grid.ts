import { AnalyticsDailyR, DailyRDay } from '../api/models';
import { R_BASIS_LABEL, WEAK_LEDGER_NOTE, isSmallN, ledgerLabel, nCaption, signedR } from './chart/aggregate-caption';

/**
 * v255 §2.3 -- the daily-R heatmap's arithmetic. Days are the server's UTC
 * close dates (`pnl_calendar.day_of`), so every date here is read as UTC: a
 * reader's time zone or a daylight-saving change never moves a close.
 */
export interface WeekRow {
  monday: string;
  days: (DailyRDay | null)[];
}

export interface ColourCap {
  cap: number;
  p95: boolean;
}

const DAY_MS = 86_400_000;
const MIN_DAYS_FOR_P95 = 20;
const FIXED_CAP = 3;
const STEPS = 4;
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

const utc = (date: string): Date => new Date(`${date}T00:00:00Z`);
const iso = (ms: number): string => new Date(ms).toISOString().slice(0, 10);
/** Monday 0 … Sunday 6. */
const weekday = (date: string): number => (utc(date).getUTCDay() + 6) % 7;
const isWeekend = (d: DailyRDay): boolean => weekday(d.date) > 4;
const mondayOf = (date: string): number => utc(date).getTime() - weekday(date) * DAY_MS;

/** Mon-Fri weeks from the first close to the last, the empty ones included. */
export function weekRows(days: readonly DailyRDay[]): WeekRow[] {
  const byDate = new Map(days.filter((d) => !isWeekend(d)).map((d) => [d.date, d]));
  const dates = [...byDate.keys()].sort();
  if (!dates.length) return [];
  const last = mondayOf(dates[dates.length - 1]);
  const rows: WeekRow[] = [];
  for (let monday = mondayOf(dates[0]); monday <= last; monday += 7 * DAY_MS) {
    rows.push({
      monday: iso(monday),
      days: [0, 1, 2, 3, 4].map((i) => byDate.get(iso(monday + i * DAY_MS)) ?? null),
    });
  }
  return rows;
}

export function weekendCount(days: readonly DailyRDay[]): number {
  return days.filter(isWeekend).length;
}

export function weekendNote(count: number): string | null {
  return count > 0 ? `${count} weekend close day${count === 1 ? '' : 's'} not drawn` : null;
}

/** Nearest-rank P95 of |R| once there are enough days to have one. */
export function colourCap(days: readonly DailyRDay[], closingDays: number): ColourCap {
  const sizes = days.map((d) => Math.abs(d.r)).sort((a, b) => a - b);
  const cap = sizes[Math.ceil(sizes.length * 0.95) - 1] ?? 0;
  return closingDays >= MIN_DAYS_FOR_P95 && cap > 0 ? { cap, p95: true } : { cap: FIXED_CAP, p95: false };
}

export function capLegend(c: ColourCap): string {
  return c.p95
    ? `colour capped at ±${c.cap.toFixed(1)}R (95th percentile of days)`
    : `colour capped at ±${FIXED_CAP}R (fixed scale)`;
}

/** −4..4: quarters of the cap, the last one open; 0 only for a flat day. */
export function cellStep(r: number, cap: number): number {
  if (r === 0 || !(cap > 0)) return 0;
  const step = Math.min(STEPS, Math.max(1, Math.ceil((Math.abs(r) / cap) * STEPS)));
  return r < 0 ? -step : step;
}

/** `16 Nov`. */
export function weekLabel(monday: string): string {
  const at = utc(monday);
  return `${at.getUTCDate()} ${MONTHS[at.getUTCMonth()]}`;
}

/** `Fri 20 Nov`. */
export function dayLabel(date: string): string {
  return `${WEEKDAYS[utc(date).getUTCDay()]} ${weekLabel(date)}`;
}

export const tradesText = (n: number): string => `${n} ${n === 1 ? 'trade' : 'trades'}`;

export function dayAriaLabel(d: DailyRDay): string {
  return `${dayLabel(d.date)}, ${signedR(d.r, 1)}, ${tradesText(d.n)}`;
}

export const HEATMAP_CAPTION =
  'Realised R by close day. Open trades are not included; a close day is not the day the trade was taken.';

export interface DailyRHeader {
  caption: string;
  summary: string;
  smallN: boolean;
}

/** Null when there is nothing to draw: no payload, or no closes in scope. */
export function dailyRHeader(d: AnalyticsDailyR | null): DailyRHeader | null {
  if (!d || !d.days.length) return null;
  const ledger = d.scope.ledger;
  const daysText = `${d.closing_days} close day${d.closing_days === 1 ? '' : 's'}`;
  return {
    caption: [
      nCaption(d.n), ledgerLabel(ledger), R_BASIS_LABEL,
      ...(d.as_of ? [`as of ${weekLabel(d.as_of)}`] : []),
      ...(ledger === 'main' ? [] : [WEAK_LEDGER_NOTE]),
      ...(d.skipped_n > 0 ? [`${d.skipped_n} without a computable R left out`] : []),
    ].join(' · '),
    summary: `Daily R, N=${d.n.toLocaleString('en-US')}, ${daysText}, ${ledgerLabel(ledger)}`,
    smallN: isSmallN(d.n),
  };
}

/** The day an arrow, Home or End moves to; null for any other key. */
export function moveIndex(key: string, index: number, count: number): number | null {
  if (count === 0) return null;
  const targets: Record<string, number> = {
    ArrowRight: index + 1, ArrowDown: index + 1, ArrowLeft: index - 1, ArrowUp: index - 1, Home: 0, End: count - 1,
  };
  const target = targets[key];
  return target === undefined ? null : Math.min(count - 1, Math.max(0, target));
}
