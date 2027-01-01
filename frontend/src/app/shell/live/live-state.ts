import { LiveHeat, MarketPhase, TapeShock } from '../../api/models';
import { IntradaySegment } from '../../stores/intraday-trend.store';
import { RegimeBanner } from '../../stores/regime.store';
import { ConnectionState } from '../../stores/connection.store';
import { ABSENT, amount, timeInZone } from '../../ui/format';
import { STALE_AFTER_SEC } from '../../ui/freshness';
import { scanAge } from '../freshness-chip';
import { PHASE_WORDS, phaseOf } from '../../ui/attention/phase-words';

/** v277 §3.2: the phase words live in ui/ (no ui/ file imports shell/); they are reached through here. */
export { PHASE_WORDS, phaseOf };

/**
 * Live state, worded once -- v203 (spec v202 §3, §4, §6). The status button,
 * its menu and banners, and the Live panel's sections all read these, so a
 * state never reads two ways on two surfaces. Pure, and table-driven.
 * v277 §3.2: the status button's ranked states are worded here too (statusEntries).
 */
export type HeatTone = 'unknown' | 'ok' | 'near' | 'over';

const NEAR_CAP_PCT = 80;
const BERLIN = 'Europe/Berlin';

/** True when `lastSuccess` is absent, unreadable or older than the window. */
export function isStale(lastSuccess: string | null, now: Date, staleAfterSec = STALE_AFTER_SEC): boolean {
  const at = lastSuccess ? Date.parse(lastSuccess) : Number.NaN;
  return Number.isNaN(at) || (now.getTime() - at) / 1000 > staleAfterSec;
}

/** Amber from 80 % of the cap, "over" above 100 %. Never clamped, never red (Phase 1). */
export function heatTone(utilisationPct: number | null): HeatTone {
  if (utilisationPct === null || !Number.isFinite(utilisationPct)) return 'unknown';
  if (utilisationPct > 100) return 'over';
  return utilisationPct >= NEAR_CAP_PCT ? 'near' : 'ok';
}

export interface ScanStaleInput {
  botAlive: boolean | null; lastSuccess: string | null; now: Date; sessionActive: boolean | null;
}

/** The bot's scans are stale: past the 900 s rule once /health has answered
 *  (a cold load is not an alarm),
 *  and only while the bot is in its scan session -- out of session it does
 *  not scan, so evenings and weekends would otherwise always read stale. */
export function scanStale(i: ScanStaleInput): boolean {
  return i.botAlive !== null && i.sessionActive !== false && isStale(i.lastSuccess, i.now);
}

const percent = (value: number) => `${Number(value.toFixed(1))}%`;

/** 'Heat 2,010 € · 4.2% / 6%', plus ' · Over cap' above 100 %; 'Heat —' when unknown.
 *  Money goes through the app's `amount()` (ui/format.ts), unit after the figure. */
export function heatStripText(heat: LiveHeat | null, currency: string): string {
  if (heat?.availability !== 'ok' || heat.open_amount === null || heat.open_pct === null || heat.cap_pct === null) {
    return `Heat ${ABSENT}`;
  }
  const text = `Heat ${amount(heat.open_amount, currency, 0)} · ${percent(heat.open_pct)} / ${percent(heat.cap_pct)}`;
  return heatTone(heat.utilisation_pct) === 'over' ? `${text} · Over cap` : text;
}

/** '14:32 · 6m ago': Berlin local time and the freshness chip's age wording. */
export function liveTime(iso: string | null, now: Date): string {
  const age = scanAge(iso, now.getTime());
  return age === null ? ABSENT : `${timeInZone(iso, BERLIN)} · ${age}`;
}

/* -- the status button's states (spec v277 §3.2, corrections 4-8) --------- */

/** 'pending': no answer yet, so nothing is claimed either way; 'unknown': a read failed. */
export type KillswitchState = 'engaged' | 'unknown' | 'off' | 'pending';
export type StatusKind =
  | 'killswitch-engaged' | 'killswitch-unknown' | 'bot-down' | 'disconnected' | 'shock' | 'paused'
  | 'stale' | 'over-cap' | 'near-cap' | 'trend' | 'intraday' | 'phase';
/** 1 is the most serious; 9 (the market phase) is what the button reads when nothing needs attention. */
export type StatusRank = 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9;

export interface StatusEntry {
  kind: StatusKind;
  rank: StatusRank;
  /** The full words: the label from 640px and always in the accessible name. */
  label: string;
  /** The phone's words, below 640px. */
  short: string;
  /** Longer words than the button has room for: the accessible name and the menu read these. */
  full?: string;
  /** Ranks 1-5 are also banners (the kept killswitch strip and refresher banner, new ones for 2-4). */
  banner: boolean;
}

/** The store values the shell hands over; this file reads no store. */
export interface StatusInput {
  killswitch: KillswitchState;
  botAlive: boolean | null;
  streamState: ConnectionState;
  lastSuccess: string | null;
  /** Epoch milliseconds (the shell's CLOCK). */
  now: number;
  /** The heartbeat's `session_active`. The shell passes `true` while it is unknown (an older bot),
   *  which is how scanStale already reads null. */
  sessionActive: boolean;
  utilisationPct: number | null;
  shock: TapeShock | null;
  /** LiveValuesStore.stalled: the refresher's heartbeat stopped. */
  pricesPaused: boolean;
  regime: RegimeBanner | null;
  intraday: IntradaySegment | null;
  phase: MarketPhase | null;
}

interface StatusWords { label: string; short: string; full?: string }
type FixedKind = Exclude<StatusKind, 'trend' | 'phase'>;

/** Every state whose words never change; trend and phase take theirs from the reading (V277-59b). */
const STATUS_WORDS: Readonly<Record<FixedKind, StatusWords>> = {
  'killswitch-engaged': { label: 'Killswitch engaged', short: 'Killswitch' },
  'killswitch-unknown': { label: 'Killswitch unknown', short: 'Killswitch' },
  'bot-down': { label: 'Bot down', short: 'Bot down' },
  disconnected: { label: 'Disconnected', short: 'Offline' },
  shock: { label: 'Market shock', short: 'Shock' },
  paused: { label: 'Prices paused', short: 'Paused' },
  stale: { label: 'Data stale', short: 'Stale' },
  'over-cap': { label: 'Over cap', short: 'Over cap' },
  'near-cap': { label: 'Near cap', short: 'Near cap' },
  intraday: { label: 'Intraday down', short: 'Down' },
};

interface StatusRule {
  kind: StatusKind;
  rank: StatusRank;
  banner: boolean;
  applies: (i: StatusInput) => boolean;
  words: (i: StatusInput) => StatusWords;
}

const fixed = (kind: FixedKind) => (): StatusWords => STATUS_WORDS[kind];

const sentenceCase = (word: string) => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase();

/** 'Correction · Stress' -> 'Correction'; 'BEAR' -> 'Bear': the regime's own word, sentence case (correction 6). */
export function trendWord(label: string): string {
  return sentenceCase(label.split('·')[0].trim());
}

/** Every part of the regime's label, sentence case: the stress variant is not dropped. */
export function trendName(label: string): string {
  return label.split('·').map((part) => sentenceCase(part.trim())).join(' · ');
}

/** The menu's and the button name's words for a day with no regime reading. */
export const NO_TREND_WORDS = 'Trend: no reading';

const UNKNOWN_PHASE_WORDS: StatusWords = { label: 'Market unknown', short: 'Unknown' };

/** The phase, or null while no market status has arrived: phaseOf(null) would claim an open market. */
export const knownPhase = (status: Parameters<typeof phaseOf>[0]): MarketPhase | null =>
  status ? phaseOf(status) : null;

export const phaseWords = (phase: MarketPhase | null): StatusWords => (phase ? PHASE_WORDS[phase] : UNKNOWN_PHASE_WORDS);

/** The phase the in-session rules read; an unknown one does not hide an intraday Down. */
const phaseNow = (i: StatusInput): MarketPhase => i.phase ?? phaseOf(null);

/** A trend with a reading: the button keeps the first word, the full words carry the variant. */
function trendEntryWords(i: StatusInput): StatusWords {
  const word = trendWord(i.regime!.label);
  return { label: word, short: word, full: trendName(i.regime!.label) };
}

/** Intraday Down is a state only during a trading session (correction 6); closed and pause are not one. */
const IN_SESSION: ReadonlySet<MarketPhase> = new Set<MarketPhase>(['premarket', 'regular', 'afterhours', 'overnight']);

function phaseEntry(phase: MarketPhase | null): StatusEntry {
  return { kind: 'phase', rank: 9, banner: false, ...phaseWords(phase) };
}

/** The scans are stale (the 900 s rule) or the stream is degraded: one rank-6 state (correction 4). */
const dataStale = (i: StatusInput): boolean => i.streamState === 'degraded'
  || scanStale({ botAlive: i.botAlive, lastSuccess: i.lastSuccess, now: new Date(i.now), sessionActive: i.sessionActive });

/** Worst first. Ranks 1, 7 and 8 each hold two kinds; the phase applies always and comes last. */
const STATUS_RULES: readonly StatusRule[] = [
  { kind: 'killswitch-engaged', rank: 1, banner: true, applies: (i) => i.killswitch === 'engaged', words: fixed('killswitch-engaged') },
  { kind: 'killswitch-unknown', rank: 1, banner: true, applies: (i) => i.killswitch === 'unknown', words: fixed('killswitch-unknown') },
  { kind: 'bot-down', rank: 2, banner: true, applies: (i) => i.botAlive === false, words: fixed('bot-down') },
  { kind: 'disconnected', rank: 3, banner: true, applies: (i) => i.streamState === 'dead', words: fixed('disconnected') },
  { kind: 'shock', rank: 4, banner: true, applies: (i) => i.shock?.label === 'SHOCK', words: fixed('shock') },
  { kind: 'paused', rank: 5, banner: true, applies: (i) => i.pricesPaused, words: fixed('paused') },
  { kind: 'stale', rank: 6, banner: false, applies: dataStale, words: fixed('stale') },
  { kind: 'over-cap', rank: 7, banner: false, applies: (i) => heatTone(i.utilisationPct) === 'over', words: fixed('over-cap') },
  { kind: 'near-cap', rank: 7, banner: false, applies: (i) => heatTone(i.utilisationPct) === 'near', words: fixed('near-cap') },
  { kind: 'trend', rank: 8, banner: false, applies: (i) => i.regime?.kind === 'reading', words: trendEntryWords },
  {
    kind: 'intraday', rank: 8, banner: false,
    applies: (i) => i.intraday?.label === 'Down' && IN_SESSION.has(phaseNow(i)), words: fixed('intraday'),
  },
  { kind: 'phase', rank: 9, banner: false, applies: () => true, words: (i) => phaseWords(i.phase) },
  // After the phase, so it never replaces it: an unread trend is a note, not a state.
  {
    kind: 'trend', rank: 9, banner: false, applies: (i) => i.regime?.kind === 'none',
    words: () => ({ label: NO_TREND_WORDS, short: NO_TREND_WORDS }),
  },
];

/** Every state that applies, worst first (spec v277 §3.2). */
export function statusEntries(i: StatusInput): StatusEntry[] {
  return STATUS_RULES.filter((rule) => rule.applies(i))
    .map(({ kind, rank, banner, words }) => ({ kind, rank, banner, ...words(i) }));
}

export interface StatusSummary {
  top: StatusEntry;
  /** The other states ranked 1-8; the phase is never counted. */
  more: number;
  /** The top state's words, plus ' +n' when n > 0. */
  label: string;
  short: string;
  /** 'Status: ' and every state's full words, the phase included. */
  accessibleName: string;
  /** The top state is the killswitch (rank 1): announced assertively. */
  killswitch: boolean;
}

/** One label for the button, worst first, so one state never hides another (spec v277 §3.2).
 *  statusEntries always holds the phase; an empty list reads as an unknown one. */
export function statusSummary(entries: readonly StatusEntry[]): StatusSummary {
  const all = entries.length ? entries : [phaseEntry(null)];
  const top = all[0];
  const more = all.slice(1).filter((e) => e.rank <= 8).length;
  const plus = more > 0 ? ` +${more}` : '';
  return {
    top, more, label: `${top.label}${plus}`, short: `${top.short}${plus}`,
    accessibleName: `Status: ${all.map((e) => e.full ?? e.label).join(', ')}`, killswitch: top.rank === 1,
  };
}

/** The status menu's killswitch row (spec v277 §3.2). */
export const KILLSWITCH_WORDS: Readonly<Record<KillswitchState, string>> = {
  engaged: STATUS_WORDS['killswitch-engaged'].label,
  unknown: STATUS_WORDS['killswitch-unknown'].label,
  off: 'Killswitch off',
  pending: 'Killswitch not read yet',
};

/** The status menu's orders-waiting row: '3 orders waiting', 'No orders waiting', 'Orders waiting —'. */
export function awaitingText(count: number | null): string {
  if (count === null) return `Orders waiting ${ABSENT}`;
  if (count === 0) return 'No orders waiting';
  return `${count} ${count === 1 ? 'order' : 'orders'} waiting`;
}
