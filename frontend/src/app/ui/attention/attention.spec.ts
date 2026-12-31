import { describe, expect, it } from 'vitest';

import { MarketPhase, MarketStatus, TradeRow } from '../../api/models';
import {
  ATTENTION_KINDS, CUE_LABEL,PERSISTENT_KINDS,eventCue, formatR, isGapStop, isOldPrice, marketClosed,
  nearStopCue, oldPriceLabel, realisedR, rowCue, seenKey, staleCue, stalePrice, staleThresholdS,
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
const market = (session: MarketStatus['session'], stale_price_s: number | null = 180, phase?: MarketPhase): MarketStatus =>
  ({ session, ...(phase ? { phase } : {}), last_close_at: null, stale_price_s,
     heartbeat: { beat_at: null, cadence_s: 15, stalled: false } });
const OPEN = market('regular');
const near = (o: Partial<TradeRow>, s: MarketStatus | null = OPEN) => nearStopCue(row(o), s, NOW, 15);
const stale = (o: Partial<TradeRow>, s: MarketStatus | null = OPEN) => staleCue(row(o), s, NOW, 15);

describe('the vocabulary (spec v253 §2.1, §2.2)', () => {
  it('names nine kinds, seven persistent', () => {
    expect(ATTENTION_KINDS).toEqual(['new', 'filled', 'tp1', 'tp2', 'stop', 'gap', 'expired', 'near', 'stale']);
    expect([...PERSISTENT_KINDS]).toEqual(ATTENTION_KINDS.slice(0, 7));
    expect(seenKey({ kind: 'stop', id: 'p1' })).toBe('stop:p1');
  });

  it('words every label, none in capitals (v277 §2.6)', () => {
    expect(CUE_LABEL).toEqual({
      new: 'New', filled: 'Filled', tp1: 'Target 1 hit', tp2: 'Target 2 hit', stop: 'Stop hit',
      gap: 'Gapped past stop', expired: 'Expired', near: 'Near stop', stale: 'Old price',
    });
    expect(Object.values(CUE_LABEL).filter((label) => label === label.toUpperCase())).toEqual([]);
  });
});

describe('eventCue (Handoff 10)', () => {
  it('maps each lifecycle state to its kind and chip', () => {
    const cases: [TradeRow, string, string][] = [
      [row({ status: 'PENDING' }), 'new', 'New'], [row(), 'filled', 'Filled'], [row({ status: 'PARTIAL' }), 'tp1', 'Target 1 hit'],
      [closed('win', 110), 'tp1', 'Target 1 hit'], [closed('tp1_runner_tp2', 120), 'tp2', 'Target 2 hit'],
      [row({ status: 'CANCELLED', close_reason: 'gap_through_stop' }), 'expired', 'Expired'],
    ];
    for (const [r, kind, chip] of cases) expect(eventCue(r), kind).toMatchObject({ kind, chip, id: 'p1', assertive: false });
    expect(eventCue(row({ status: 'CANCELLED', close_reason: 'invalidated' }))?.announce).toBe('AAPL plan invalidated');
  });

  it('speaks a cancelled plan from its own reason, never always "expired"; the label stays Expired', () => {
    const say = (close_reason: string | null) => eventCue(row({ status: 'CANCELLED', close_reason }));
    expect(say('expired')?.announce).toBe('AAPL plan expired');
    expect(say('gap_through_stop')?.announce).toBe('AAPL plan cancelled, price gapped through its stop');
    expect(say('limit_cancelled')?.announce).toBe('AAPL plan limit order cancelled');
    expect(say('risk_cap')?.announce).toBe('AAPL plan cancelled by the risk cap');
    expect(say('missed_open')?.announce).toBe('AAPL plan missed the open');
    expect([say('something_new')?.announce, say(null)?.announce]).toEqual(['AAPL plan cancelled', 'AAPL plan cancelled']);
    expect(say('limit_cancelled')?.chip).toBe('Expired');
  });

  it('reads every stopped reason as a stop, spoken assertively with the realised R', () => {
    for (const reason of ['loss', 'scratch', 'tp1_runner_be', 'tp1_runner_trail']) {
      expect(eventCue(closed(reason, 96)), reason)
        .toEqual({ kind: 'stop', id: 'p1', chip: 'Stop hit', announce: 'AAPL stop hit, −1.0R', assertive: true });
    }
  });

  it('names a gap with the realised R from the fill, long and short; 0.01 beyond is still a stop', () => {
    expect(eventCue(closed('loss', 94.4))).toMatchObject({ kind: 'gap', chip: 'Gapped past stop, −1.4R', announce: 'AAPL gapped through stop, −1.4R', assertive: true });
    expect(eventCue(closed('loss', 105.6, SHORT))).toMatchObject({ kind: 'gap', chip: 'Gapped past stop, −1.4R' });
    expect([isGapStop(closed('loss', 95.99)), isGapStop(closed('loss', 95.98)), isGapStop(closed('win', 80))]).toEqual([false, true, false]);
  });

  it('words a gap without its R when the R cannot be measured', () => {
    expect(eventCue(closed('loss', 94.4, { entry: null }))).toMatchObject({
      kind: 'gap', chip: 'Gapped past stop', announce: 'AAPL gapped through stop', assertive: true,
    });
  });

  it('gives no cue to a manual or unexplained close, a legacy row, a leg that is not the last or an unknown status', () => {
    for (const r of [closed('manual', 101), row({ status: 'CLOSED', exit_price: 101 }), row({ origin: 'legacy' }),
      row({ leg_index: 0, leg_total: 2, status: 'CLOSED', close_reason: null, exit_price: 104 }), row({ status: 'WHATEVER' })]) expect(eventCue(r)).toBeNull();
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
    expect(near({ current_price: 97 })).toMatchObject({ kind: 'near', chip: 'Near stop', announce: 'AAPL near stop' });
    expect(near({ current_price: 97.01 })).toBeNull();
    expect(near({ stop_loss: 101, current_price: 102 })).not.toBeNull();
    expect([near({ ...SHORT, current_price: 103 }) !== null, near({ ...SHORT, current_price: 102.9 })]).toEqual([true, null]);
  });

  it('reads "Past stop" once the price is beyond the stop, for both sides, and "Near stop" exactly at it', () => {
    const past = { kind: 'near', chip: 'Past stop', announce: 'AAPL past stop' };
    expect(near({ current_price: 95.99 })).toMatchObject(past);
    expect(near({ ...SHORT, current_price: 104.01 })).toMatchObject(past);
    expect(near({ stop_loss: 101, current_price: 100 })).toMatchObject(past);
    for (const o of [{ current_price: 96 }, { ...SHORT, current_price: 104 }]) {
      expect(near(o), JSON.stringify(o)).toMatchObject({ kind: 'near', chip: 'Near stop', announce: 'AAPL near stop' });
    }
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
  it('shows "Old price" at exactly the server limit while the market is open', () => {
    expect(stale({ price_as_of: ago(180) })).toMatchObject({ kind: 'stale', chip: 'Old price, 3m', announce: null });
    expect(stale({ price_as_of: ago(179) })).toBeNull();
  });

  it('falls back to twice the page window when the server sends no limit', () => {
    const noLimit = market('regular', null);
    expect(staleThresholdS(noLimit, 15)).toBe(30);
    expect([stale({ price_as_of: ago(30) }, noLimit)?.chip, stale({ price_as_of: ago(29) }, noLimit)]).toEqual(['Old price, 30s', null]);
  });

  it('takes the server flag at any age, and writes hours', () => {
    expect(stale({ current_price_stale: true })?.chip).toBe('Old price, 5s');
    expect(stale({ current_price_stale: true, price_as_of: null })?.chip).toBe('Old price');
    expect(stale({ price_as_of: ago(7300) })?.chip).toBe('Old price, 2h');
  });

  it('never shows while closed, in extended hours or with no session; extended counts as closed', () => {
    for (const s of [market('closed'), market('extended'), null]) expect(stale({ price_as_of: ago(9999) }, s)).toBeNull();
    expect([market('closed'), market('extended'), OPEN, null].map(marketClosed)).toEqual([true, true, false, false]);
  });

  it('reads closed from the phase when the server sends one: only closed and the pause (v267)', () => {
    const at = (phase: MarketPhase, session: MarketStatus['session'] = 'closed') => marketClosed(market(session, 180, phase));
    expect([at('closed'), at('pause'), at('overnight'), at('premarket', 'extended'), at('afterhours', 'extended'),
      at('regular', 'regular')]).toEqual([true, true, false, false, false, false]);
    expect(marketClosed(market('closed', 180, 'lunch' as unknown as MarketPhase))).toBe(true);
  });

  it('keeps the stale cue on the session, whatever the phase says (v267)', () => {
    expect(stale({ price_as_of: ago(9999) }, market('closed', 180, 'overnight'))).toBeNull();
  });
});

describe('isOldPrice: one rule for the price cell and the row cue (v277 correction 4)', () => {
  it('is old at exactly the limit and beyond, never below it', () => {
    expect([isOldPrice(179, 180), isOldPrice(180, 180), isOldPrice(181, 180)]).toEqual([false, true, true]);
  });

  it('is never old without an age or a limit', () => {
    expect([isOldPrice(null, 180), isOldPrice(9999, null), isOldPrice(null, null), isOldPrice(Number.NaN, 180)])
      .toEqual([false, false, false, false]);
  });
});

describe('oldPriceLabel (v277 correction 4)', () => {
  it('words the age in whole seconds, minutes or hours', () => {
    expect([12, 59.9, 60, 3599, 3600, 7300].map(oldPriceLabel)).toEqual([
      'Old price, 12s', 'Old price, 59s', 'Old price, 1m', 'Old price, 59m', 'Old price, 1h', 'Old price, 2h',
    ]);
  });

  it('says only "Old price" without a usable age', () => {
    expect([oldPriceLabel(null), oldPriceLabel(-5), oldPriceLabel(Number.NaN)]).toEqual(['Old price', 'Old price', 'Old price']);
  });
});

describe('stalePrice (exported, v277 correction 4)', () => {
  const old = (o: Partial<TradeRow>, s: MarketStatus | null = OPEN) => stalePrice(row(o), s, NOW, 15);

  it('is isOldPrice against the server limit: true at the limit, false a second before', () => {
    expect([old({ price_as_of: ago(180) }), old({ price_as_of: ago(179) })]).toEqual([true, false]);
  });

  it('takes the server flag at any age', () => expect(old({ current_price_stale: true })).toBe(true));

  it('reads price_age_s when there is no as-of time', () => {
    expect([old({ price_as_of: null, price_age_s: 200 }), old({ price_as_of: null, price_age_s: 20 })]).toEqual([true, false]);
  });

  it('falls back to twice the page window without a server limit', () => {
    expect([old({ price_as_of: ago(30) }, market('regular', null)), old({ price_as_of: ago(29) }, market('regular', null))])
      .toEqual([true, false]);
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

/** Real shapes of `_expand_plan_row`: a scaled-out plan is one row per leg, all with the plan's id. */
describe('a scaled-out plan: the cue rides the live position (v253 final review)', () => {
  const leg = (leg_index: number, o: Partial<TradeRow>) => row({ leg_index, leg_total: 2, ...o });
  const tp1Leg = (o: Partial<TradeRow> = {}) => leg(0, { status: 'CLOSED', exit_price: 104, close_reason: null, current_price: null, ...o });

  it('PARTIAL: the open remainder (leg 1 of 2) carries TP1, NEAR and STALE; the banked TP1 leg carries nothing', () => {
    const remainder = leg(1, { status: 'PARTIAL', current_price: 105 });
    expect(eventCue(remainder)).toMatchObject({ kind: 'tp1', id: 'p1', announce: 'AAPL TP1 hit' });
    expect(nearStopCue({ ...remainder, current_price: 96.5 }, OPEN, NOW, 15)).toMatchObject({ kind: 'near' });
    expect(staleCue({ ...remainder, price_as_of: ago(200) }, OPEN, NOW, 15)).toMatchObject({ kind: 'stale' });
    expect([eventCue(tp1Leg()), nearStopCue(tp1Leg({ current_price: 96.5 }), OPEN, NOW, 15)]).toEqual([null, null]);
  });

  it('closed after TP1 on a stop: the stop label rides the runner leg, with the runner R, not the TP1 exit', () => {
    const runner = leg(1, { status: 'CLOSED', close_reason: 'tp1_runner_be', exit_price: 100 });
    expect(eventCue(runner)).toMatchObject({ kind: 'stop', chip: 'Stop hit', announce: 'AAPL stop hit, 0.0R' });
    expect(eventCue(tp1Leg({ close_reason: 'tp1_runner_be' }))).toBeNull();
  });

  it('closed after TP1 on a gap through the stop: the gap label with the runner R (−1.5R), not STOP +1.0R from the TP1 leg', () => {
    const runner = leg(1, { status: 'CLOSED', close_reason: 'tp1_runner_be', exit_price: 94 });
    expect(eventCue(runner)).toMatchObject({ kind: 'gap', chip: 'Gapped past stop, −1.5R', assertive: true });
    expect(eventCue(tp1Leg({ close_reason: 'tp1_runner_be' }))).toBeNull();
  });

  it('closed after TP1 on TP2: TP2 rides the runner leg', () => {
    expect(eventCue(leg(1, { status: 'CLOSED', close_reason: 'tp1_runner_tp2', exit_price: 120 }))).toMatchObject({ kind: 'tp2' });
  });

  it('a plain single-leg plan is unchanged: 0 of 1 carries every cue', () => {
    expect(eventCue(row())?.kind).toBe('filled');
    expect(eventCue(closed('loss', 94.4))?.kind).toBe('gap');
    expect(nearStopCue(row({ current_price: 97 }), OPEN, NOW, 15)?.kind).toBe('near');
  });

  it('one seen key from a list row and from a detail page: a runner gap and the unexpanded plan row (a blended exit above the stop) both open stop:p1', () => {
    const listRow = leg(1, { status: 'CLOSED', close_reason: 'tp1_runner_be', exit_price: 94 });
    const detailRow = closed('tp1_runner_be', 99);
    expect(eventCue(listRow)?.kind).toBe('gap');
    expect(eventCue(detailRow)?.kind).toBe('stop');
    expect(seenKey(eventCue(listRow)!)).toBe(seenKey(eventCue(detailRow)!));
    expect(seenKey({ kind: 'gap', id: 'p1' })).toBe('stop:p1');
    expect(seenKey({ kind: 'tp1', id: 'p1' })).toBe('tp1:p1');
  });
});
