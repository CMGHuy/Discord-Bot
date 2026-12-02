import { describe, expect, it } from 'vitest';

import { MarketStatus, TradeRow } from '../../api/models';
import {
  ATTENTION_KINDS, ATTENTION_PRIORITY, PERSISTENT_KINDS, eventCue, formatR, isGapStop, marketClosed,
  nearStopCue, realisedR, rowCue, seenKey, staleCue, staleThresholdS,
} from './attention';

const NOW = Date.parse('2026-11-27T15:00:00Z');
const ago = (s: number) => new Date(NOW - s * 1000).toISOString();
/** Long AAPL: entry 100, original and working stop 96 (R = 4), fresh price. */
const row = (o: Partial<TradeRow> = {}) => ({
  id: 'p1', origin: 'plan', status: 'ACTIVE', ticker: 'AAPL', direction: 'bullish', entry: 100, stop_loss: 96,
  risk_stop: 96, current_price: 105, current_price_stale: false, price_as_of: ago(5), exit_price: null,
  leg_index: 0, leg_total: 1, close_reason: null, ...o,
}) as TradeRow;
const closed = (close_reason: string, exit_price: number, o: Partial<TradeRow> = {}) => row({ status: 'CLOSED', close_reason, exit_price, ...o });
const SHORT: Partial<TradeRow> = { direction: 'bearish', stop_loss: 104, risk_stop: 104 };
const market = (session: MarketStatus['session'], stale_price_s: number | null = 180): MarketStatus =>
  ({ session, last_close_at: null, stale_price_s, heartbeat: { beat_at: null, cadence_s: 15, stalled: false } });
const OPEN = market('regular');
const near = (o: Partial<TradeRow>, s: MarketStatus | null = OPEN) => nearStopCue(row(o), s, NOW, 15);
const stale = (o: Partial<TradeRow>, s: MarketStatus | null = OPEN) => staleCue(row(o), s, NOW, 15);

describe('the vocabulary (spec v253 §2.1, §2.2)', () => {
  it('names nine kinds, seven persistent, ranked stop = gap > tp1 = tp2 > filled > expired > new', () => {
    expect(ATTENTION_KINDS).toEqual(['new', 'filled', 'tp1', 'tp2', 'stop', 'gap', 'expired', 'near', 'stale']);
    expect([...PERSISTENT_KINDS]).toEqual(ATTENTION_KINDS.slice(0, 7));
    const p = ATTENTION_PRIORITY;
    expect([p.stop, p.gap, p.tp1, p.tp2, p.filled, p.expired, p.new, p.near, p.stale]).toEqual([5, 5, 4, 4, 3, 2, 1, 0, 0]);
    expect(seenKey({ kind: 'stop', id: 'p1' })).toBe('stop:p1');
  });
});

describe('eventCue (Handoff 10)', () => {
  it('maps each lifecycle state to its kind and chip', () => {
    const cases: [TradeRow, string, string][] = [
      [row({ status: 'PENDING' }), 'new', 'NEW'], [row(), 'filled', 'FILLED'], [row({ status: 'PARTIAL' }), 'tp1', 'TP1'],
      [closed('win', 110), 'tp1', 'TP1'], [closed('tp1_runner_tp2', 120), 'tp2', 'TP2'],
      [row({ status: 'CANCELLED', close_reason: 'gap_through_stop' }), 'expired', 'EXPIRED'],
    ];
    for (const [r, kind, chip] of cases) expect(eventCue(r), kind).toMatchObject({ kind, chip, id: 'p1', assertive: false });
    expect(eventCue(row({ status: 'CANCELLED', close_reason: 'invalidated' }))?.announce).toBe('AAPL plan invalidated');
  });

  it('reads every stopped reason as a stop, spoken assertively with the realised R', () => {
    for (const reason of ['loss', 'scratch', 'tp1_runner_be', 'tp1_runner_trail']) {
      expect(eventCue(closed(reason, 96)), reason)
        .toEqual({ kind: 'stop', id: 'p1', chip: 'STOP', announce: 'AAPL stop hit, −1.0R', assertive: true });
    }
  });

  it('names a gap with the realised R from the fill, long and short; 0.01 beyond is still a stop', () => {
    expect(eventCue(closed('loss', 94.4))).toMatchObject({ kind: 'gap', chip: 'GAP −1.4R', announce: 'AAPL gapped through stop, −1.4R', assertive: true });
    expect(eventCue(closed('loss', 105.6, SHORT))).toMatchObject({ kind: 'gap', chip: 'GAP −1.4R' });
    expect([isGapStop(closed('loss', 95.99)), isGapStop(closed('loss', 95.98)), isGapStop(closed('win', 80))]).toEqual([false, true, false]);
  });

  it('gives no cue to a manual or unexplained close, a legacy row, a later leg or an unknown status', () => {
    for (const r of [closed('manual', 101), row({ status: 'CLOSED', exit_price: 101 }), row({ origin: 'legacy' }),
      row({ leg_index: 1, leg_total: 2 }), row({ status: 'WHATEVER' })]) expect(eventCue(r)).toBeNull();
  });
});

describe('realisedR and formatR', () => {
  it('measures R against the original stop for both sides, null without exit, entry or risk', () => {
    expect([realisedR(row({ exit_price: 108, stop_loss: 103 })), realisedR(row({ ...SHORT, exit_price: 97 })),
      realisedR(row({ risk_stop: undefined, exit_price: 92 }))]).toEqual([2, 0.75, -2]);
    for (const o of [{}, { exit_price: 99, entry: null }, { exit_price: 99, risk_stop: null, stop_loss: null }, { exit_price: 99, risk_stop: 100 }]) {
      expect(realisedR(row(o)), JSON.stringify(o)).toBeNull();
    }
    expect([formatR(-1.44), formatR(2), formatR(-0.04)]).toEqual(['−1.4R', '+2.0R', '0.0R']);
  });
});

describe('nearStopCue (spec §2.1: within 0.25R of the working stop, inclusive)', () => {
  it('shows at exactly 0.25R and hides just above, for both sides and a trailed stop', () => {
    expect(near({ current_price: 97 })).toMatchObject({ kind: 'near', chip: 'NEAR', announce: 'AAPL near stop' });
    expect(near({ current_price: 97.01 })).toBeNull();
    expect(near({ stop_loss: 101, current_price: 102 })).not.toBeNull();
    expect([near({ ...SHORT, current_price: 103 }) !== null, near({ ...SHORT, current_price: 102.9 })]).toEqual([true, null]);
  });

  it('never shows without a stop or a price, on a stale price, or on a pending row', () => {
    for (const o of [{ stop_loss: null }, { current_price_stale: true }, { price_as_of: ago(180) }, { status: 'PENDING' }]) {
      expect(near({ current_price: 97, ...o }), JSON.stringify(o)).toBeNull();
    }
    expect(near({ current_price: null })).toBeNull();
  });

  it('covers a partial row, falls back to stop_loss without a risk_stop, and guards zero risk', () => {
    expect(near({ status: 'PARTIAL', current_price: 97 })).not.toBeNull();
    expect(near({ risk_stop: null, current_price: 97 })).not.toBeNull();
    expect(near({ entry: 96, risk_stop: 96, current_price: 96 })).toBeNull();
  });
});

describe('staleCue and the session (spec D6, Handoff 8, 9)', () => {
  it('shows STALE at exactly the server limit while the market is open', () => {
    expect(stale({ price_as_of: ago(180) })).toMatchObject({ kind: 'stale', chip: 'STALE 3m', announce: null });
    expect(stale({ price_as_of: ago(179) })).toBeNull();
  });

  it('falls back to twice the page window when the server sends no limit', () => {
    const noLimit = market('regular', null);
    expect(staleThresholdS(noLimit, 15)).toBe(30);
    expect([stale({ price_as_of: ago(30) }, noLimit)?.chip, stale({ price_as_of: ago(29) }, noLimit)]).toEqual(['STALE 30s', null]);
  });

  it('takes the server flag at any age, and writes hours', () => {
    expect(stale({ current_price_stale: true })?.chip).toBe('STALE 5s');
    expect(stale({ current_price_stale: true, price_as_of: null })?.chip).toBe('STALE');
    expect(stale({ price_as_of: ago(7300) })?.chip).toBe('STALE 2h');
  });

  it('never shows while closed, in extended hours or with no session; extended counts as closed', () => {
    for (const s of [market('closed'), market('extended'), null]) expect(stale({ price_as_of: ago(9999) }, s)).toBeNull();
    expect([market('closed'), market('extended'), OPEN, null].map(marketClosed)).toEqual([true, true, false, false]);
  });
});

describe('rowCue: one cue per row', () => {
  it('puts near stop first, then an unseen event, then stale', () => {
    const old = row({ price_as_of: ago(200) });
    expect(rowCue(row({ current_price: 97 }), OPEN, NOW, 15)?.kind).toBe('near');
    expect(rowCue(old, OPEN, NOW, 15)?.kind).toBe('filled');
    expect(rowCue(old, OPEN, NOW, 15, (cue) => cue.kind === 'filled')?.kind).toBe('stale');
    expect(rowCue(row(), OPEN, NOW, 15, () => true)).toBeNull();
  });
});
