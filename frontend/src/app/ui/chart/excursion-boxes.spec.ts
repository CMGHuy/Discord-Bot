import { describe, expect, it } from 'vitest';

import { ChartBar, JournalEntry, TradeRow } from '../../api/models';
import { ChartPalette } from './chart-theme';
import { excursionBoxes, excursionPrices } from './excursion-boxes';

/* v255 §1.3 / D2: boxes are drawn from prices the server stores, closed
 * trades only; a zero or null value draws nothing, never a zero-height box. */

const PALETTE = { up: 'up', down: 'down' } as ChartPalette;
const T0 = 1_767_225_600; // 2026-01-01T00:00:00Z
const BARS: ChartBar[] = Array.from({ length: 10 }, (_, i) => ({ t: T0 + i * 86_400, o: 1, h: 1, l: 1, c: 1, v: 1 }));
const row = (o: Partial<TradeRow> = {}) => ({ id: 'p1', status: 'CLOSED', direction: 'bullish', entry: 100,
  risk_stop: 96, stop_loss: 96, opened_at: '2026-01-02T15:00:00Z', closed_at: '2026-01-07T16:00:00Z', ...o }) as TradeRow;
const journal = (o: Partial<JournalEntry> = {}) => ({ mfe_r: 1.4, mae_r: 0.3, mfe_price: 105.6, mae_price: 98.8,
  excursion_source: 'hourly', ...o }) as JournalEntry;

describe('excursionBoxes (v255 §1.3)', () => {
  it('draws a dashed mint MFE box and a coral MAE box from the stored prices, entry bar to exit bar', () => {
    const [mfe, mae] = excursionBoxes(row(), journal(), PALETTE, BARS);
    expect(mfe).toEqual({ kind: 'mfe', label: 'MFE +1.4R', estimate: false, spec: {
      time1: T0 + 86_400, time2: T0 + 6 * 86_400, price1: 100, price2: 105.6,
      fill: 'rgba(0, 0, 0, 0)', border: 'up', dash: [4, 3] } });
    expect(mae.label).toBe('MAE −0.3R');
    expect(mae.spec).toMatchObject({ price1: 100, price2: 98.8, border: 'down' });
  });

  it('mirrors a short: MFE below entry, MAE above', () => {
    const [mfe, mae] = excursionBoxes(row({ direction: 'bearish', risk_stop: 104 }),
      journal({ mfe_price: 94.4, mae_price: 101.2 }), PALETTE, BARS);
    expect([mfe.spec.price2, mae.spec.price2]).toEqual([94.4, 101.2]);
  });

  it('draws nothing for a zero or null value', () => {
    expect(excursionBoxes(row(), journal({ mae_r: 0, mae_price: 100 }), PALETTE, BARS).map((b) => b.kind)).toEqual(['mfe']);
    expect(excursionBoxes(row(), journal({ mae_r: 0.04, mae_price: 99.84 }), PALETTE, BARS).map((b) => b.kind)).toEqual(['mfe']);
    // 0.05 rounds up as an MFE but the MAE label negates it first and prints 0.0R.
    expect(excursionBoxes(row(), journal({ mae_r: 0.05, mae_price: 99.8 }), PALETTE, BARS).map((b) => b.kind)).toEqual(['mfe']);
    expect(excursionBoxes(row(), journal({ mfe_price: null }), PALETTE, BARS).map((b) => b.kind)).toEqual(['mae']);
    expect(excursionBoxes(row(), journal({ mfe_price: undefined, mae_price: undefined }), PALETTE, BARS)).toEqual([]);
    expect(excursionBoxes(row(), null, PALETTE, BARS)).toEqual([]);
  });

  it('extends a gap MAE box past the stop and hands its price to the autoscale', () => {
    const boxes = excursionBoxes(row(), journal({ mae_r: 1.4, mae_price: 94.4 }), PALETTE, BARS);
    expect(boxes[1].spec.price2).toBeLessThan(96);
    expect(excursionPrices(boxes)).toEqual([105.6, 94.4]);
  });

  it('marks a daily-sourced row as an estimate with the existing wording', () => {
    const [mfe] = excursionBoxes(row(), journal({ excursion_source: 'daily' }), PALETTE, BARS);
    expect(mfe.label).toBe('MFE ≈ +1.4R est. (daily bars)');
    expect(mfe.estimate).toBe(true);
  });

  it('draws no box for an open trade, even with a journal', () => {
    for (const status of ['ACTIVE', 'PARTIAL', 'PENDING']) {
      expect(excursionBoxes(row({ status, closed_at: null }), journal(), PALETTE, BARS)).toEqual([]);
    }
  });

  it('uses raw epochs without bars, and drops a trade whose entry is outside the frame', () => {
    expect(excursionBoxes(row(), journal(), PALETTE)[0].spec.time1).toBe(Date.parse('2026-01-02T15:00:00Z') / 1000);
    expect(excursionBoxes(row({ opened_at: '2025-12-01T15:00:00Z' }), journal(), PALETTE, BARS)).toEqual([]);
  });
});
