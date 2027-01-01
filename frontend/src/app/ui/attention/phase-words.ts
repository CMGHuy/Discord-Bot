import { MarketPhase, MarketStatus } from '../../api/models';
import { marketClosed } from './attention';

/**
 * The market phase in sentence case (spec v277 §3.2, correction 6): the status
 * button's rank 9 and, from V277-67, the market chip and the live pill. Lives in
 * ui/ so ui/ readers never import from shell/; shell/live/live-state.ts
 * re-exports it and stays the one place a state is worded.
 */
export const PHASE_WORDS: Readonly<Record<MarketPhase, { label: string; short: string }>> = {
  regular: { label: 'Market open', short: 'Open' },
  premarket: { label: 'Pre-market', short: 'Pre' },
  afterhours: { label: 'After hours', short: 'After' },
  overnight: { label: 'Overnight', short: 'Overnight' },
  pause: { label: 'Market pause', short: 'Pause' },
  closed: { label: 'Market closed', short: 'Closed' },
};

/** The server's v266 phase when it sends a known one; otherwise the v253 rule
 *  (`marketClosed` on the session): closed outside the regular session, else regular.
 *  No status yet reads regular. */
export function phaseOf(status: MarketStatus | null): MarketPhase {
  const phase = status?.phase;
  if (phase && Object.hasOwn(PHASE_WORDS, phase)) return phase;
  return marketClosed(status) ? 'closed' : 'regular';
}
