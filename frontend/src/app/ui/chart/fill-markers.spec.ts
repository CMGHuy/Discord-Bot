import { describe, expect, it } from 'vitest';

import { ChartBar, TradeRow } from '../../api/models';
import { STOPPED_REASONS } from '../attention/attention';
import { barTimeFor, fillMarkers, stackLabels } from './fill-markers';
import { RBasis } from './r-basis';

/* v255 §1.2: fills carry text; TP1 is the leg's own R, a stop filled beyond its level reads GAP. */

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
const scaled = (o: Partial<TradeRow> = {}) => row({ status: 'CLOSED', banked_exit_price: 108, banked_r: 1.9,
  banked_fraction: 0.5, runner_exit_price: 104.4, exit_price: 104.4, r_multiple: 1.6, close_reason: 'manual',
  closed_at: '2026-01-08T16:00:00Z', ...o });
const texts = (markers: { text: string }[]) => markers.map((m) => m.text);

describe('fillMarkers (v255 §1.2)', () => {
  it('marks the entry with side and price, label below a long and above a short', () => {
    const [entry] = fillMarkers(row(), LONG, BARS, null);
    expect(entry).toEqual({ kind: 'entry', time: at(1), price: 100, text: 'BUY 100.00', tone: 'neutral', above: false });
    const short = fillMarkers(row({ direction: 'bearish', risk_stop: 104, stop_loss: 104 }),
                              { entry: 100, risk: 4, dir: -1 }, BARS, null)[0];
    expect(short.text).toBe('SELL 100.00');
    expect(short.above).toBe(true);
  });

  it('labels TP1 with banked_r, the leg’s own R, at the PARTIAL event’s bar', () => {
    const tp1 = fillMarkers(scaled(), LONG, BARS, '2026-01-05T14:00:00Z')[1];
    expect(tp1).toEqual({ kind: 'tp1', time: at(4), price: 108, text: 'TP1 ½ +1.9R', tone: 'up', above: true });
  });

  it('snaps TP1 to the first bar after entry that reached the banked price when no event time is known', () => {
    const bars = BARS.map((b, i) => (i === 3 || i === 6 ? bar(i, 99, 108.5) : b));
    expect(fillMarkers(scaled(), LONG, bars, null)[1].time).toBe(at(3));
  });

  it('writes a non-half fraction as a percentage', () => {
    expect(fillMarkers(scaled({ banked_fraction: 1 / 3 }), LONG, BARS, '2026-01-05T14:00:00Z')[1].text)
      .toBe('TP1 33% +1.9R');
  });

  it('labels the exit with the runner leg R plus the blended trade R', () => {
    const markers = fillMarkers(scaled(), LONG, BARS, '2026-01-05T14:00:00Z');
    expect(texts(markers)).toEqual(['BUY 100.00', 'TP1 ½ +1.9R', 'EXIT +1.1R · trade +1.6R']);
    expect(markers[2]).toMatchObject({ kind: 'exit', time: at(7), price: 104.4, tone: 'up', above: true });
  });

  it('reads a stop at its level STOP −1R, with no blended part on an unscaled trade', () => {
    const stopped = row({ status: 'CLOSED', exit_price: 96, r_multiple: -1, close_reason: 'loss', closed_at: '2026-01-06T15:00:00Z' });
    const exit = fillMarkers(stopped, LONG, BARS, null).at(-1)!;
    expect(exit.text).toBe('STOP −1R');
    expect(exit.tone).toBe('down');
    expect(STOPPED_REASONS.has('loss')).toBe(true);
  });

  it('reads a fill beyond the stop as GAP with its true R', () => {
    const gapped = row({ status: 'CLOSED', exit_price: 94.4, r_multiple: -1.4, close_reason: 'loss', closed_at: '2026-01-06T15:00:00Z' });
    expect(fillMarkers(gapped, LONG, BARS, null).at(-1)!.text).toBe('GAP −1.4R');
    const opened = row({ status: 'CLOSED', exit_price: 95.6, r_multiple: -1.1, close_reason: 'gap_through_stop', closed_at: '2026-01-06T15:00:00Z' });
    expect(fillMarkers(opened, LONG, BARS, null).at(-1)!.text).toBe('GAP −1.1R');
  });

  it('draws only the entry for an open trade, and nothing before a fill', () => {
    expect(texts(fillMarkers(row({ status: 'PARTIAL', stop_loss: 100 }), LONG, BARS, null))).toEqual(['BUY 100.00']);
    expect(fillMarkers(row({ status: 'PENDING', opened_at: null }), LONG, BARS, null)).toEqual([]);
  });

  it('prints no R anywhere without a basis', () => {
    expect(texts(fillMarkers(scaled(), null, BARS, '2026-01-05T14:00:00Z'))).toEqual(['BUY 100.00', 'TP1 ½', 'EXIT']);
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
