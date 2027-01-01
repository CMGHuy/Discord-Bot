import { describe, expect, it } from 'vitest';

import { ChartBar, TradeRow } from '../../api/models';
import { STOPPED_REASONS } from '../attention/attention';
import { barTimeFor, fillMarkers, stackLabels } from './fill-markers';
import { RBasis } from './r-basis';

/* v255 §1.2: fills carry text; TP1 is the leg's own R, a stop filled beyond its level reads Gap. */

const DAY = 86_400;
const T0 = 1_767_225_600; // 2026-01-01T00:00:00Z
const bar = (i: number, l = 99, h = 101): ChartBar => ({ t: T0 + i * DAY, o: 100, h, l, c: 100, v: 1 });
const BARS: ChartBar[] = Array.from({ length: 10 }, (_, i) => bar(i));
const at = (i: number) => T0 + i * DAY;
const LONG: RBasis = { entry: 100, risk: 4, dir: 1 };

const row = (o: Partial<TradeRow> = {}) => ({ id: 'p1', origin: 'plan', status: 'ACTIVE', ticker: 'AAPL',
  direction: 'bullish', entry: 100, stop_loss: 96, risk_stop: 96, leg_index: 0, leg_total: 1,
  opened_at: '2026-01-02T15:00:00Z', closed_at: null, exit_price: null, r_multiple: null,
  banked_exit_price: null, banked_r: null, banked_fraction: null, close_reason: null, ...o }) as TradeRow;
/** The real CLOSED plan row (`api_v1/trades.py`): `banked_*` null, the fills under `closed_fills`. */
const TP1 = { exit_price: 108, r: 1.9, fraction: 0.5 };
const scaled = (o: Partial<TradeRow> = {}) => row({ status: 'CLOSED',
  closed_fills: { tp1: TP1, trade_r: 1.6, stop: 100 }, runner_exit_price: 104.4, exit_price: 104.4,
  r_multiple: 1.6, close_reason: 'manual', closed_at: '2026-01-08T16:00:00Z', ...o });
const stoppedOut = (exit: number, r: number, reason: string) => row({ status: 'CLOSED', exit_price: exit, r_multiple: r,
  closed_fills: { tp1: null, trade_r: r, stop: 96 }, close_reason: reason, closed_at: '2026-01-06T15:00:00Z' });
const texts = (markers: { text: string }[]) => markers.map((m) => m.text);

describe('fillMarkers (v255 §1.2)', () => {
  it('marks the entry with side and price, label below a long and above a short', () => {
    const [entry] = fillMarkers(row(), LONG, BARS, null);
    expect(entry).toEqual({ kind: 'entry', time: at(1), price: 100, text: 'Buy 100.00', tone: 'neutral', above: false });
    const short = fillMarkers(row({ direction: 'bearish', risk_stop: 104, stop_loss: 104 }),
                              { entry: 100, risk: 4, dir: -1 }, BARS, null)[0];
    expect(short.text).toBe('Sell 100.00');
    expect(short.above).toBe(true);
  });

  it('writes every fill in sentence case, no abbreviation (v277 correction 12)', () => {
    const rows = [scaled(), stoppedOut(96, -1, 'loss'), stoppedOut(94.4, -1.4, 'loss'),
                  row({ direction: 'bearish', risk_stop: 104, stop_loss: 104 })];
    const words = rows.flatMap((r) => texts(fillMarkers(r, LONG, BARS, '2026-01-05T14:00:00Z')));
    expect(new Set(words.map((text) => text.replace(/ [\d½−+].*$/, '')))).toEqual(new Set(['Buy', 'Sell', 'Target', 'Exit', 'Stop', 'Gap']));
    expect(words.filter((text) => /[A-Z]{2,}|TP\d/.test(text))).toEqual([]);
  });

  it('labels TP1 with banked_r, the leg’s own R, at the PARTIAL event’s bar', () => {
    const tp1 = fillMarkers(scaled(), LONG, BARS, '2026-01-05T14:00:00Z')[1];
    expect(tp1).toEqual({ kind: 'tp1', time: at(4), price: 108, text: 'Target 1 ½ +1.9R', tone: 'up', above: true });
  });

  it('snaps TP1 to the first bar after entry that reached the banked price when no event time is known', () => {
    const bars = BARS.map((b, i) => (i === 3 || i === 6 ? bar(i, 99, 108.5) : b));
    expect(fillMarkers(scaled(), LONG, bars, null)[1].time).toBe(at(3));
  });

  it('writes a non-half fraction as a percentage', () => {
    const third = scaled({ closed_fills: { tp1: { ...TP1, fraction: 1 / 3 }, trade_r: 1.6, stop: 100 } });
    expect(fillMarkers(third, LONG, BARS, '2026-01-05T14:00:00Z')[1].text).toBe('Target 1 33% +1.9R');
  });

  it('draws TP1 from banked_* on a PARTIAL row, which has no closed_fills', () => {
    const partial = row({ status: 'PARTIAL', stop_loss: 100, banked_exit_price: 108, banked_r: 1.9,
                          banked_fraction: 0.5, closed_fills: null });
    expect(texts(fillMarkers(partial, LONG, BARS, '2026-01-05T14:00:00Z'))).toEqual(['Buy 100.00', 'Target 1 ½ +1.9R']);
  });

  it('labels the exit with the runner leg R plus the blended trade R', () => {
    const markers = fillMarkers(scaled(), LONG, BARS, '2026-01-05T14:00:00Z');
    expect(texts(markers)).toEqual(['Buy 100.00', 'Target 1 ½ +1.9R', 'Exit +1.1R · trade +1.6R']);
    expect(markers[2]).toMatchObject({ kind: 'exit', time: at(7), price: 104.4, tone: 'up', above: true });
  });

  it('prices the exit from runner_exit_price, and reads the trade R from closed_fills on a leg row', () => {
    // The TP1 leg row of a split trade: exit_price and r_multiple are that leg's own.
    const leg = scaled({ exit_price: 108, r_multiple: 1.9 });
    const exit = fillMarkers(leg, LONG, BARS, '2026-01-05T14:00:00Z').at(-1)!;
    expect(exit).toMatchObject({ kind: 'exit', price: 104.4, text: 'Exit +1.1R · trade +1.6R' });
  });

  it('reads a stop at its level "Stop −1R", with no blended part on an unscaled trade', () => {
    const exit = fillMarkers(stoppedOut(96, -1, 'loss'), LONG, BARS, null).at(-1)!;
    expect(exit.text).toBe('Stop −1R');
    expect(exit.tone).toBe('down');
    expect(STOPPED_REASONS.has('loss')).toBe(true);
  });

  it('reads a fill beyond the stop as a gap with its true R', () => {
    expect(fillMarkers(stoppedOut(94.4, -1.4, 'loss'), LONG, BARS, null).at(-1)!.text).toBe('Gap −1.4R');
    expect(fillMarkers(stoppedOut(95.6, -1.1, 'gap_through_stop'), LONG, BARS, null).at(-1)!.text).toBe('Gap −1.1R');
  });

  it('reads a runner filled beyond its working stop as a gap, above the original stop', () => {
    const gapped = scaled({ runner_exit_price: 98, exit_price: 98, close_reason: 'tp1_runner_be' });
    expect(fillMarkers(gapped, LONG, BARS, null).at(-1)!.text).toBe('Gap −0.5R · trade +1.6R');
    const atStop = scaled({ runner_exit_price: 100, exit_price: 100, close_reason: 'tp1_runner_be' });
    expect(fillMarkers(atStop, LONG, BARS, null).at(-1)!.text).toBe('Stop 0R · trade +1.6R');
    // On the TP1 leg row the gap is still judged on the runner's fill.
    const leg = scaled({ runner_exit_price: 98, exit_price: 108, close_reason: 'tp1_runner_be' });
    expect(fillMarkers(leg, LONG, BARS, null).at(-1)!.text).toBe('Gap −0.5R · trade +1.6R');
  });

  it('judges the gap on stop_loss when closed_fills carries no stop', () => {
    const noStop = { ...stoppedOut(94.4, -1.4, 'loss'), closed_fills: { tp1: null, trade_r: -1.4, stop: null } };
    expect(fillMarkers(noStop, LONG, BARS, null).at(-1)!.text).toBe('Gap −1.4R');
    const older = { ...stoppedOut(94.4, -1.4, 'loss'), closed_fills: undefined };
    expect(fillMarkers(older, LONG, BARS, null).at(-1)!.text).toBe('Gap −1.4R');
  });

  it('draws only the entry for an open trade, and nothing before a fill', () => {
    expect(texts(fillMarkers(row({ status: 'PARTIAL', stop_loss: 100 }), LONG, BARS, null))).toEqual(['Buy 100.00']);
    expect(fillMarkers(row({ status: 'PENDING', opened_at: null }), LONG, BARS, null)).toEqual([]);
  });

  it('prints no R anywhere without a basis', () => {
    expect(texts(fillMarkers(scaled(), null, BARS, '2026-01-05T14:00:00Z'))).toEqual(['Buy 100.00', 'Target 1 ½', 'Exit']);
  });

  it('skips a fill whose bar is outside the frame', () => {
    expect(fillMarkers(row({ opened_at: '2025-12-20T15:00:00Z' }), LONG, BARS, null)).toEqual([]);
  });
});

describe('barTimeFor', () => {
  it('finds the bar that contains the instant', () => {
    expect(barTimeFor('2026-01-03T20:00:00Z', BARS)).toBe(at(2));
    expect(barTimeFor('2026-01-10T15:00:00Z', BARS)).toBe(at(9));
  });

  it('is null before the frame, well after it, unparseable, or with no bars', () => {
    expect(barTimeFor('2025-12-31T23:00:00Z', BARS)).toBeNull();
    expect(barTimeFor('2026-01-20T15:00:00Z', BARS)).toBeNull();
    expect(barTimeFor('not a date', BARS)).toBeNull();
    expect(barTimeFor('2026-01-03T20:00:00Z', [])).toBeNull();
  });
});

describe('stackLabels', () => {
  it('pushes a crowded label down until the gap holds, keeping input order', () => {
    expect(stackLabels([100, 104, 200], 12)).toEqual([100, 112, 200]);
    expect(stackLabels([104, 100], 12)).toEqual([112, 100]);
    expect(stackLabels([50, 50, 50], 10)).toEqual([50, 60, 70]);
    expect(stackLabels([], 12)).toEqual([]);
  });
});
