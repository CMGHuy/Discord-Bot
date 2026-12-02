import { MarketStatus, TradeRow } from '../../api/models';

/** Spec v253 §2.1: the whole vocabulary. Nothing outside it glows. */
export type AttentionKind = 'new' | 'filled' | 'tp1' | 'tp2' | 'stop' | 'gap' | 'expired' | 'near' | 'stale';
export const ATTENTION_KINDS: readonly AttentionKind[] = ['new', 'filled', 'tp1', 'tp2', 'stop', 'gap', 'expired', 'near', 'stale'];
/** Last until the row is opened (D2); near and stale last while their condition holds. */
export const PERSISTENT_KINDS: ReadonlySet<AttentionKind> = new Set<AttentionKind>(ATTENTION_KINDS.slice(0, 7));
/** Spec §2.2: the halo slot order. */
export const ATTENTION_PRIORITY: Readonly<Record<AttentionKind, number>> = {
  stop: 5, gap: 5, tp1: 4, tp2: 4, filled: 3, expired: 2, new: 1, near: 0, stale: 0,
};
/** D3: no cue is colour only. */
export const CHIP_TEXT: Readonly<Record<AttentionKind, string>> = {
  new: 'NEW', filled: 'FILLED', tp1: 'TP1', tp2: 'TP2', stop: 'STOP', gap: 'GAP', expired: 'EXPIRED', near: 'NEAR', stale: 'STALE',
};
const GAP_TOLERANCE = 0.01;
export const NEAR_STOP_R = 0.25;
const OPEN_STATUSES: ReadonlySet<string> = new Set(['ACTIVE', 'PARTIAL']);
/** plan_manager `_STOPPED_REASONS`. */
const STOPPED_REASONS: ReadonlySet<string> = new Set(['loss', 'scratch', 'tp1_runner_be', 'tp1_runner_trail']);
const EPS = 1e-9;

export interface AttentionCue {
  kind: AttentionKind;
  /** The plan id (Handoff 11); '' for a kind-only cue. */
  id: string;
  chip: string;
  announce: string | null;
  assertive: boolean;
}

export function seenKey(cue: Pick<AttentionCue, 'kind' | 'id'>): string {
  return `${cue.kind}:${cue.id}`;
}

function make(kind: AttentionKind, row: TradeRow, announce: string | null, chip: string = CHIP_TEXT[kind]): AttentionCue {
  return { kind, id: row.id, chip, announce, assertive: kind === 'stop' || kind === 'gap' };
}

const isShort = (row: TradeRow) => row.direction === 'bearish';
const carriesCue = (row: TradeRow) => row.origin === 'plan' && row.leg_index === 0;

export function formatR(r: number): string {
  const text = Math.abs(r).toFixed(1);
  return text === '0.0' ? '0.0R' : `${r < 0 ? '−' : '+'}${text}R`;
}

/** Signed risk in the denominator, so one formula serves both sides. */
export function realisedR(row: TradeRow): number | null {
  const stop = row.risk_stop ?? row.stop_loss;
  if (row.entry === null || row.exit_price === null || stop === null || row.entry === stop) return null;
  return (row.exit_price - row.entry) / (row.entry - stop);
}

export function isGapStop(row: TradeRow): boolean {
  const stopped = row.status === 'CLOSED' && STOPPED_REASONS.has(row.close_reason ?? '');
  if (!stopped || row.exit_price === null || row.stop_loss === null) return false;
  const beyond = isShort(row) ? row.exit_price - row.stop_loss : row.stop_loss - row.exit_price;
  return beyond > GAP_TOLERANCE + EPS;
}

const withR = (text: string, r: number | null) => (r === null ? text : `${text}, ${formatR(r)}`);

function closedCue(row: TradeRow): AttentionCue | null {
  const reason = row.close_reason ?? '';
  if (reason === 'win') return make('tp1', row, `${row.ticker} TP1 hit, closed`);
  if (reason === 'tp1_runner_tp2') return make('tp2', row, `${row.ticker} TP2 hit`);
  if (!STOPPED_REASONS.has(reason)) return null;
  const r = realisedR(row);
  if (!isGapStop(row)) return make('stop', row, withR(`${row.ticker} stop hit`, r));
  return make('gap', row, withR(`${row.ticker} gapped through stop`, r), r === null ? 'GAP' : `GAP ${formatR(r)}`);
}

export function eventCue(row: TradeRow): AttentionCue | null {
  if (!carriesCue(row)) return null;
  switch (row.status) {
    case 'PENDING': return make('new', row, `${row.ticker} new alert`);
    case 'ACTIVE': return make('filled', row, `${row.ticker} entry filled`);
    case 'PARTIAL': return make('tp1', row, `${row.ticker} TP1 hit`);
    case 'CLOSED': return closedCue(row);
    case 'CANCELLED': return make('expired', row, `${row.ticker} plan ${row.close_reason === 'invalidated' ? 'invalidated' : 'expired'}`);
    default: return null;
  }
}

export function marketClosed(status: MarketStatus | null): boolean {
  return status !== null && status.session !== 'regular';
}

export function staleThresholdS(status: MarketStatus | null, windowS: number): number {
  return status?.stale_price_s ?? 2 * windowS;
}

function priceAgeS(row: TradeRow, nowMs: number): number | null {
  if (row.price_as_of) return Math.max(0, (nowMs - Date.parse(row.price_as_of)) / 1000);
  return row.price_age_s ?? null;
}

function stalePrice(row: TradeRow, status: MarketStatus | null, nowMs: number, windowS: number): boolean {
  const age = priceAgeS(row, nowMs);
  return row.current_price_stale || (age !== null && age >= staleThresholdS(status, windowS));
}

const openPriced = (row: TradeRow) => carriesCue(row) && OPEN_STATUSES.has(row.status) && row.current_price !== null;

export function nearStopCue(row: TradeRow, status: MarketStatus | null, nowMs: number, windowS: number): AttentionCue | null {
  if (!openPriced(row) || row.entry === null || row.stop_loss === null) return null;
  if (stalePrice(row, status, nowMs, windowS)) return null;
  const risk = Math.abs(row.entry - (row.risk_stop ?? row.stop_loss));
  if (risk === 0) return null;
  const price = row.current_price as number;
  const distance = (isShort(row) ? row.stop_loss - price : price - row.stop_loss) / risk;
  return distance <= NEAR_STOP_R + EPS ? make('near', row, `${row.ticker} near stop`) : null;
}

function staleChip(age: number | null): string {
  if (age === null) return 'STALE';
  if (age < 60) return `STALE ${Math.floor(age)}s`;
  return age < 3600 ? `STALE ${Math.floor(age / 60)}m` : `STALE ${Math.floor(age / 3600)}h`;
}

export function staleCue(row: TradeRow, status: MarketStatus | null, nowMs: number, windowS: number): AttentionCue | null {
  if (status?.session !== 'regular' || !openPriced(row) || !stalePrice(row, status, nowMs, windowS)) return null;
  return make('stale', row, null, staleChip(priceAgeS(row, nowMs)));
}

export function rowCue(
  row: TradeRow, status: MarketStatus | null, nowMs: number, windowS: number,
  seen: (cue: AttentionCue) => boolean = () => false,
): AttentionCue | null {
  const near = nearStopCue(row, status, nowMs, windowS);
  if (near) return near;
  const event = eventCue(row);
  return event && !seen(event) ? event : staleCue(row, status, nowMs, windowS);
}
