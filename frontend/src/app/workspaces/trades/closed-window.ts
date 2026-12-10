import { TradeQuery } from '../../api/models';

/** A query parameter as the router hands it over: repeated ones are a list. */
export type RawParam = string | readonly string[] | null | undefined;

export type ClosedWindow = { kind: 'none' } | { kind: 'invalid' } | { kind: 'window'; from: string; to: string };

export const CLOSED_WINDOW_INVALID =
  'The close window in this link is not readable, so no trades are listed. Remove it to see the list.';

/** An instant with its offset, as the server's `parse_closed_window` wants it. */
const INSTANT = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})$/;
/** Neither bound is an instant, so the server answers 400 and lists nothing. */
const REFUSED = { closedFrom: 'invalid', closedTo: 'invalid' } as const;
const DAY_MS = 86_400_000;

/** One parameter's values; empty ones are the app's "no filter". */
const given = (raw: RawParam): readonly string[] =>
  (typeof raw === 'string' ? [raw] : raw ?? []).filter((value) => value !== '');

const isInstant = (value: string): boolean => INSTANT.test(value) && !Number.isNaN(Date.parse(value));

/** v257: both bounds or neither. Anything else is refused, never ignored: a
 *  link that promised one day must not open the whole list. */
export function readClosedWindow(fromRaw: RawParam, toRaw: RawParam): ClosedWindow {
  const [from, to] = [given(fromRaw), given(toRaw)];
  if (from.length === 0 && to.length === 0) return { kind: 'none' };
  if (from.length !== 1 || to.length !== 1) return { kind: 'invalid' };
  if (!isInstant(from[0]) || !isInstant(to[0])) return { kind: 'invalid' };
  if (Date.parse(from[0]) > Date.parse(to[0])) return { kind: 'invalid' };
  return { kind: 'window', from: from[0], to: to[0] };
}

export function closedWindowQuery(window: ClosedWindow): Pick<TradeQuery, 'closedFrom' | 'closedTo'> {
  if (window.kind === 'none') return {};
  return window.kind === 'invalid' ? { ...REFUSED } : { closedFrom: window.from, closedTo: window.to };
}

const DATE = new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric' });
const TIME = new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const stamp = (ms: number): string => `${DATE.format(ms)}, ${TIME.format(ms)}`;

/** What the notice above the table says; null when there is no window. */
export function closedWindowLabel(window: ClosedWindow): string | null {
  if (window.kind !== 'window') return null;
  const [from, to] = [Date.parse(window.from), Date.parse(window.to)];
  if (from % DAY_MS === 0 && to - from === DAY_MS) return `Closed on ${DATE.format(from)} (UTC)`;
  return `Closed from ${stamp(from)} to ${stamp(to)} (UTC)`;
}
