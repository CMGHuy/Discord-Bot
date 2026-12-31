import { MarketStatus, TradeRow } from '../../api/models';
import { LADDER_NOTES } from '../price-ladder.geometry';

/** Spec v253 §2.1: the whole vocabulary. Nothing outside it glows. */
export type AttentionKind = 'new' | 'filled' | 'tp1' | 'tp2' | 'stop' | 'gap' | 'expired' | 'near' | 'stale';
export const ATTENTION_KINDS: readonly AttentionKind[] = ['new', 'filled', 'tp1', 'tp2', 'stop', 'gap', 'expired', 'near', 'stale'];
/** Last until the row is opened (D2); near and stale last while their condition holds. */
export const PERSISTENT_KINDS: ReadonlySet<AttentionKind> = new Set<AttentionKind>(ATTENTION_KINDS.slice(0, 7));
/** D3: no cue is colour only. v277 §2.6: the label is worded, never in capitals, and keeps its figure. */
export const CUE_LABEL: Readonly<Record<AttentionKind, string>> = {
  new: 'New', filled: 'Filled', tp1: 'Target 1 hit', tp2: 'Target 2 hit', stop: 'Stop hit',
  gap: 'Gapped past stop', expired: 'Expired', near: 'Near stop', stale: 'Old price',
};
const GAP_TOLERANCE = 0.01;
export const NEAR_STOP_R = 0.25;
const OPEN_STATUSES: ReadonlySet<string> = new Set(['ACTIVE', 'PARTIAL']);
/** plan_manager `_STOPPED_REASONS`. */
export const STOPPED_REASONS: ReadonlySet<string> = new Set(['loss', 'scratch', 'tp1_runner_be', 'tp1_runner_trail']);
const EPS = 1e-9;
const KNOWN_PHASES: ReadonlySet<string> = new Set(['overnight', 'premarket', 'regular', 'afterhours', 'pause', 'closed']);

export interface AttentionCue {
  kind: AttentionKind;
  /** The plan id (Handoff 11); '' for a kind-only cue. */
  id: string;
  /** The worded label (v277 §2.6): "Stop hit", "Gapped past stop, −1.2R", "Old price, 5m". */
  chip: string;
  announce: string | null;
  assertive: boolean;
}

/** A gap is a stop that filled beyond its price: one event, so one seen key (a list row and a detail page
 *  can disagree on which of the two a plan's exit was, never on whether the stop event was opened). */
const SEEN_AS: Readonly<Partial<Record<AttentionKind, AttentionKind>>> = { gap: 'stop' };

export function seenKey(cue: Pick<AttentionCue, 'kind' | 'id'>): string {
  return `${SEEN_AS[cue.kind] ?? cue.kind}:${cue.id}`;
}

function make(kind: AttentionKind, row: TradeRow, announce: string | null, chip: string = CUE_LABEL[kind]): AttentionCue {
  return { kind, id: row.id, chip, announce, assertive: kind === 'stop' || kind === 'gap' };
}

const isShort = (row: TradeRow) => row.direction === 'bearish';
/**
 * The event cue rides the row that IS the live position (v253 final review). A scaled-out plan is split into
 * one row per leg (`_expand_plan_row`): while it is open the remainder row is the last (PARTIAL, the TP1 leg
 * before it is CLOSED with no reason); once closed the runner's own leg is the last, and its exit is what
 * the stop and gap cues read. A plain plan is one row, 0 of 1.
 */
const carriesCue = (row: TradeRow) => row.origin === 'plan' && row.leg_index >= Math.max(1, row.leg_total) - 1;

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
  return make('gap', row, withR(`${row.ticker} gapped through stop`, r), withR(CUE_LABEL.gap, r));
}

/** What a cancelled plan's reason says to a screen reader; the label stays Expired (spec §2.1). */
const CANCELLED_TEXT: Readonly<Record<string, string>> = {
  expired: 'expired', invalidated: 'invalidated', gap_through_stop: 'cancelled, price gapped through its stop',
  limit_cancelled: 'limit order cancelled', risk_cap: 'cancelled by the risk cap', missed_open: 'missed the open',
};
const cancelledText = (reason: string | null | undefined): string => CANCELLED_TEXT[reason ?? ''] ?? 'cancelled';

export function eventCue(row: TradeRow): AttentionCue | null {
  if (!carriesCue(row)) return null;
  switch (row.status) {
    case 'PENDING': return make('new', row, `${row.ticker} new alert`);
    case 'ACTIVE': return make('filled', row, `${row.ticker} entry filled`);
    case 'PARTIAL': return make('tp1', row, `${row.ticker} TP1 hit`);
    case 'CLOSED': return closedCue(row);
    case 'CANCELLED': return make('expired', row, `${row.ticker} plan ${cancelledText(row.close_reason)}`);
    default: return null;
  }
}

/** Nothing trades (v267 spec § 8). With the v266 phase present: the
 *  weekend/holiday close and the 20:00-21:00 pause only; the overnight,
 *  pre-market and after-hours sessions trade. Without it (an older server)
 *  the v253 rule: anything but the regular session reads closed. An unknown
 *  phase string falls back to that rule too. */
export function marketClosed(status: MarketStatus | null): boolean {
  if (status === null) return false;
  const phase = status.phase;
  if (phase && KNOWN_PHASES.has(phase)) return phase === 'closed' || phase === 'pause';
  return status.session !== 'regular';
}

export function staleThresholdS(status: MarketStatus | null, windowS: number): number {
  return status?.stale_price_s ?? 2 * windowS;
}

function priceAgeS(row: TradeRow, nowMs: number): number | null {
  if (row.price_as_of) return Math.max(0, (nowMs - Date.parse(row.price_as_of)) / 1000);
  return row.price_age_s ?? null;
}

/** v277 correction 4: the one "old price" rule. The row cue (`stalePrice`) and the price cell
 *  (`marketAgeLabel`) both call it, so they never disagree on a price at the limit. */
export function isOldPrice(ageS: number | null, staleS: number | null): boolean {
  return ageS !== null && staleS !== null && !Number.isNaN(ageS) && ageS >= staleS;
}

/** v277 correction 4: an old price in words, for the cell and (V277-47) the cue label. */
export function oldPriceLabel(ageS: number | null): string {
  if (ageS === null || !Number.isFinite(ageS) || ageS < 0) return 'Old price';
  if (ageS < 60) return `Old price, ${Math.floor(ageS)}s`;
  return ageS < 3600 ? `Old price, ${Math.floor(ageS / 60)}m` : `Old price, ${Math.floor(ageS / 3600)}h`;
}

/** The server's flag, or the age against the server's limit (twice the page window without one). */
export function stalePrice(row: TradeRow, status: MarketStatus | null, nowMs: number, windowS: number): boolean {
  return row.current_price_stale || isOldPrice(priceAgeS(row, nowMs), staleThresholdS(status, windowS));
}

const openPriced = (row: TradeRow) => carriesCue(row) && OPEN_STATUSES.has(row.status) && row.current_price !== null;

export function nearStopCue(row: TradeRow, status: MarketStatus | null, nowMs: number, windowS: number): AttentionCue | null {
  if (!openPriced(row) || row.entry === null || row.stop_loss === null) return null;
  if (stalePrice(row, status, nowMs, windowS)) return null;
  const risk = Math.abs(row.entry - (row.risk_stop ?? row.stop_loss));
  if (risk === 0) return null;
  const price = row.current_price as number;
  const distance = (isShort(row) ? row.stop_loss - price : price - row.stop_loss) / risk;
  if (distance > NEAR_STOP_R + EPS) return null;
  // Beyond the stop is the same kind (tone and rank) with its own words; exactly at it is still near.
  return distance < -EPS
    ? make('near', row, `${row.ticker} past stop`, LADDER_NOTES.pastStop)
    : make('near', row, `${row.ticker} near stop`);
}

export function staleCue(row: TradeRow, status: MarketStatus | null, nowMs: number, windowS: number): AttentionCue | null {
  if (status?.session !== 'regular' || !openPriced(row) || !stalePrice(row, status, nowMs, windowS)) return null;
  return make('stale', row, null, oldPriceLabel(priceAgeS(row, nowMs)));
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
