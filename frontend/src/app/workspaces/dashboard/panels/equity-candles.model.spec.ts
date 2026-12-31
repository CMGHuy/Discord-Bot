import { describe, expect, it } from 'vitest';

import { EquityCandle } from '../../../api/models';
import { PERFORMANCE_CAVEAT } from '../../../ui/stat-tile';
import {
  CHANGE_PCT_TOOLTIP,
  chartRangeFor,
  stepDownBlocked,
  wallSpan,
  RANGE_LABELS,
  candleReadout,
  isAtLiveEdge,
  rangeReadoutParts,
  approxCaption,
  candleLabel,
  emptyMessage,
  readoutParts,
  seamIndex,
  toChartTime,
  toSeriesData,
  changedCandles,
  isFlatCandle,
  askedSpan,
  candlesInSpan,
  EQUITY_LINE_BELOW,
  drawsAsLine,
  toLineData,
} from './equity-candles.model';

function candle(overrides: Partial<EquityCandle> = {}): EquityCandle {
  return { t: '2026-10-16', o: 10120.5, h: 10210, l: 10090.2, c: 10180.4,
           change: 59.9, change_pct: 0.59, samples: 78, skipped: 0, approx: false, ...overrides };
}

const COLORS = { up: 'UP', down: 'DOWN', faint: 'FAINT' };

describe('flat candles are dropped', () => {
  const flat = (t: string) => candle({ t, o: 100, h: 100, l: 100, c: 100, change: 0, change_pct: 0 });

  it('detects only O=H=L=C as flat', () => {
    expect(isFlatCandle(flat('2026-10-16'))).toBe(true);
    expect(isFlatCandle(candle({ o: 100, h: 101, l: 100, c: 100 }))).toBe(false);
    expect(isFlatCandle(candle())).toBe(false);
  });

  it('keeps changed candles in order and drops flat ones', () => {
    const a = candle({ t: '2026-10-14' });
    const b = candle({ t: '2026-10-16' });
    expect(changedCandles([a, flat('2026-10-15'), b]).map((c) => c.t)).toEqual(['2026-10-14', '2026-10-16']);
  });

  it('handles empty and all-flat input', () => {
    expect(changedCandles([])).toEqual([]);
    expect(changedCandles([flat('2026-10-15'), flat('2026-10-16')])).toEqual([]);
  });
});

describe('few candles draw as a line (v277 §3.3)', () => {
  it('is a line from 1 to 11 candles, candles from 12, and neither for none', () => {
    expect(EQUITY_LINE_BELOW).toBe(12);
    expect([0, 1, 11, 12, 200].map(drawsAsLine)).toEqual([false, true, true, false, false]);
  });

  it('keeps every bar\'s time and close, the repeated fall-back hour included', () => {
    const bars = toSeriesData(
      [candle({ t: '2026-10-25T02:00:00+02:00', c: 1 }), candle({ t: '2026-10-25T02:00:00+01:00', c: 2, approx: true })], '1H', COLORS);
    expect(toLineData(bars)).toEqual([{ time: bars[0].time, value: 1 }, { time: bars[1].time, value: 2 }]);
    expect(bars[1].time).toBe((bars[0].time as number) + 1);
    expect(toLineData([])).toEqual([]);
  });
});

describe('the span a preset asked for (v277 §3.3)', () => {
  const days = ['2026-10-14', '2026-10-15', '2026-10-16'].map((t) => candle({ t }));

  it('covers the asked buckets, and nothing for no buckets', () => {
    const span = askedSpan(days.slice(0, 2), days, '1D', true)!;
    expect(candlesInSpan(span, days, '1D').map((c) => c.t)).toEqual(['2026-10-14', '2026-10-15']);
    expect(askedSpan([], days, '1D', true)).toBeNull();
  });

  it('stays open at the newest candle, so the next bucket recorded belongs to it', () => {
    const span = askedSpan(days.slice(1), days, '1D', true)!;
    const grown = [...days, candle({ t: '2026-10-17' })];
    expect(candlesInSpan(span, grown, '1D').map((c) => c.t)).toEqual(['2026-10-15', '2026-10-16', '2026-10-17']);
  });

  it('ends a closed window at its last bucket, even when that is the newest candle', () => {
    const span = askedSpan(days.slice(1), days, '1D', false)!;
    const grown = [...days, candle({ t: '2026-10-17' })];
    expect(candlesInSpan(span, grown, '1D').map((c) => c.t)).toEqual(['2026-10-15', '2026-10-16']);
  });

  it('finds the same days on another timeframe', () => {
    const span = askedSpan([days[1]], days, '1D', true)!;
    const hours = ['2026-10-14T20:00:00+02:00', '2026-10-15T00:00:00+02:00', '2026-10-15T20:00:00+02:00', '2026-10-16T00:00:00+02:00']
      .map((t) => candle({ t }));
    expect(candlesInSpan(span, hours, '4H').map((c) => c.t)).toEqual([hours[1].t, hours[2].t]);
    // A week holds the day, whichever weekday it starts on.
    expect(candlesInSpan(span, [candle({ t: '2026-10-05' }), candle({ t: '2026-10-12' })], '1W').map((c) => c.t)).toEqual(['2026-10-12']);
  });
});

describe('equity candles model', () => {
  it('keeps daily and weekly times as business-day strings', () => {
    expect(toChartTime('2026-10-16', '1D')).toBe('2026-10-16');
    expect(toChartTime('2026-10-12', '1W')).toBe('2026-10-12');
  });

  it('reads intraday times as Berlin wall clock', () => {
    // 09:00 Berlin, whatever the offset, is 09:00 on the axis.
    expect(toChartTime('2026-10-16T09:00:00+02:00', '1H')).toBe(Date.UTC(2026, 9, 16, 9) / 1000);
    expect(toChartTime('2026-12-01T12:00:00+01:00', '4H')).toBe(Date.UTC(2026, 11, 1, 12) / 1000);
  });

  it('keeps the series strictly ascending across the fall-back hour (Berlin 02:00 twice)', () => {
    const data = toSeriesData([
      candle({ t: '2026-10-25T02:00:00+02:00' }),
      candle({ t: '2026-10-25T02:00:00+01:00' }),
      candle({ t: '2026-10-25T03:00:00+01:00' }),
    ], '1H', COLORS);
    const times = data.map((p) => p.time as number);
    expect(times[1]).toBe(times[0] + 1);
    expect(times[2]).toBeGreaterThan(times[1]);
  });

  it('maps a flat candle (o = h = l = c, change 0) to a flat candlestick point', () => {
    const [point] = toSeriesData([
      candle({ o: 10000, h: 10000, l: 10000, c: 10000, change: 0, change_pct: 0 }),
    ], '1D', COLORS);
    expect(point).toMatchObject({ time: '2026-10-16', open: 10000, high: 10000, low: 10000, close: 10000 });
    expect(point.color).toBeUndefined();
  });

  it('draws an approx candle hollow and a measured one with the series colours', () => {
    const [up, down, measured] = toSeriesData([
      candle({ o: 100, c: 110, approx: true }),
      candle({ t: '2026-10-19', o: 110, c: 90, approx: true }),
      candle({ t: '2026-10-20', approx: false }),
    ], '1D', COLORS);
    expect(up).toMatchObject({ color: 'transparent', borderColor: 'UP', wickColor: 'FAINT' });
    expect(down).toMatchObject({ color: 'transparent', borderColor: 'DOWN', wickColor: 'FAINT' });
    expect(measured.color).toBeUndefined();
    expect(measured).toMatchObject({ time: '2026-10-20', open: 10120.5, high: 10210, low: 10090.2, close: 10180.4 });
  });

  it('labels candles by timeframe', () => {
    expect(candleLabel('2026-10-16', '1D')).toBe('Oct 16, 2026');
    expect(candleLabel('2026-10-12', '1W')).toBe('Week of Oct 12, 2026');
    expect(candleLabel('2026-10-16T13:00:00+02:00', '4H')).toBe('Oct 16, 2026 13:00 Berlin');
  });

  it('builds the readout: when, O H L C, change, % vs prev close, basis', () => {
    expect(readoutParts(candle(), 'mtm', '€', '1D')).toEqual([
      'Oct 16, 2026', 'O 10,120.50', 'H 10,210.00', 'L 10,090.20', 'C 10,180.40',
      '+59.90 €', '+0.59% vs prev close', 'Open + closed',
    ]);
  });

  it('names the closed-trades basis and flags approx and skipped positions', () => {
    const parts = readoutParts(candle({ approx: true, skipped: 2, change: -5, change_pct: -0.05 }),
                               'realized', '$', '1D');
    expect(parts).toContain('Closed trades only');
    expect(parts).toContain('approx');
    expect(parts).toContain('2 positions not counted');
    expect(parts).toContain('−5.00 $');
    expect(readoutParts(candle({ skipped: 1 }), 'mtm', '€', '1D')).toContain('1 position not counted');
  });

  it('shows a dash when the percentage has no base', () => {
    expect(readoutParts(candle({ change_pct: null }), 'mtm', '€', '1D')).toContain('— vs prev close');
  });

  it('words the empty state by timeframe', () => {
    expect(emptyMessage('1H', '2026-10-20T13:35:00Z'))
      .toBe('No hourly samples yet — recording started Oct 20, 2026');
    expect(emptyMessage('4H', '2026-10-20T13:35:00Z'))
      .toBe('No hourly samples yet — recording started Oct 20, 2026');
    expect(emptyMessage('1H', null)).toBe('No equity samples yet');
    expect(emptyMessage('1D', null)).toBe('No equity samples yet');
  });

  it('dates the approx caption in Berlin', () => {
    // 22:30 UTC on the 20th is already the 21st in Berlin (00:30 CEST).
    expect(approxCaption('2026-10-20T22:30:00Z'))
      .toBe('Before Oct 21, 2026: rebuilt from daily bars — ranges are outer bounds');
    expect(approxCaption(null))
      .toBe('Before recording started: rebuilt from daily bars — ranges are outer bounds');
  });

  it('puts the seam on the first measured candle after a rebuilt one', () => {
    expect(seamIndex([candle({ approx: true }), candle({ approx: true }), candle(), candle()])).toBe(2);
    expect(seamIndex([candle(), candle()])).toBe(-1);
    expect(seamIndex([candle({ approx: true })])).toBe(-1);
    expect(seamIndex([])).toBe(-1);
  });
});

describe('v181 readout parts', () => {
  it('colours only the change parts of a hovered candle, by its sign', () => {
    const parts = candleReadout(candle({ change: -12.5, change_pct: -0.12 }), 'mtm', '€', '1D');
    const toned = parts.filter((p) => p.tone !== 'neutral').map((p) => p.text);
    expect(toned).toEqual(['−12.50 €', '−0.12% vs prev close']);
    expect(parts.find((p) => p.text.startsWith('O '))?.tone).toBe('neutral');
  });

  it('leaves an unavailable hovered percentage uncoloured', () => {
    const parts = candleReadout(candle({ change: -12.5, change_pct: null }), 'mtm', '€', '1D');
    expect(parts.find((p) => p.text === '— vs prev close')?.tone).toBe('neutral');
    expect(parts.find((p) => p.text === '−12.50 €')?.tone).toBe('neg');
  });

  it('leaves a flat candle uncoloured', () => {
    const parts = candleReadout(candle({ change: 0, change_pct: 0 }), 'mtm', '€', '1D');
    expect(parts.every((p) => p.tone === 'neutral')).toBe(true);
  });

  it('summarises a range: change, high, low, drawdown within range', () => {
    const parts = rangeReadoutParts(
      { change: 12, changePct: 12, high: 120, low: 90, maxDrawdownPct: 4.545 }, '€');
    expect(parts.map((p) => p.text)).toEqual([
      'Equity change +12.00 € (+12.00%)', 'High 120.00', 'Low 90.00',
      'Max drawdown within range −4.55%',
    ]);
    expect(parts.map((p) => p.tone)).toEqual(['pos', 'neutral', 'neutral', 'neg']);
  });

  it('shows drawdown as a loss whichever sign the stats carry', () => {
    const parts = rangeReadoutParts(
      { change: -3, changePct: -1, high: 1, low: 1, maxDrawdownPct: -2 }, '€');
    expect(parts[3].text).toBe(`${RANGE_LABELS.drawdown} −2.00%`);
    expect(parts[0].tone).toBe('neg');
  });

  it('prints a drawdown that rounds to zero unsigned (v240 Decision 10)', () => {
    const parts = rangeReadoutParts(
      { change: 0, changePct: 0, high: 1, low: 1, maxDrawdownPct: 0.004 }, '€');
    expect(parts[3].text).toBe(`${RANGE_LABELS.drawdown} 0.00%`);
  });

  it('never colours the dash of an undefined drawdown or percentage', () => {
    const parts = rangeReadoutParts(
      { change: 5, changePct: null, high: 1, low: 1, maxDrawdownPct: null }, '€');
    expect(parts[0].text).toBe('Equity change +5.00 €');
    expect(parts[3]).toEqual({ text: 'Max drawdown within range —', tone: 'neutral' });
  });

  it('has nothing to say without stats', () => {
    expect(rangeReadoutParts(null, '€')).toEqual([]);
  });

  it('is at the live edge while the last candle is at least partly on screen', () => {
    expect(isAtLiveEdge(null, 10)).toBe(true);
    expect(isAtLiveEdge({ from: 0, to: 9 }, 10)).toBe(true);
    expect(isAtLiveEdge({ from: 0, to: 8.6 }, 10)).toBe(true);
    expect(isAtLiveEdge({ from: 0, to: 8.4 }, 10)).toBe(false);
    expect(isAtLiveEdge({ from: 0, to: 3 }, 0)).toBe(true);
  });
});

describe('v181 timeframe step helpers', () => {
  const hourly = (iso: string) => candle({ t: `${iso}+02:00` });

  it('spans whole buckets on the Berlin wall clock', () => {
    const span = wallSpan([hourly('2026-10-20T09:00:00'), hourly('2026-10-20T15:00:00')], '1H');
    expect(span).toEqual({ from: Date.UTC(2026, 9, 20, 9) / 1000, to: Date.UTC(2026, 9, 20, 16) / 1000 });
    expect(wallSpan([candle({ t: '2026-10-19' }), candle({ t: '2026-10-20' })], '1D'))
      .toEqual({ from: Date.UTC(2026, 9, 19) / 1000, to: Date.UTC(2026, 9, 21) / 1000 });
    expect(wallSpan([], '1D')).toBeNull();
  });

  it('turns a span into chart times for the target timeframe', () => {
    const span = { from: Date.UTC(2026, 9, 19) / 1000, to: Date.UTC(2026, 9, 21) / 1000 };
    expect(chartRangeFor(span, '4H')).toEqual({ from: span.from, to: span.to - 1 });
    expect(chartRangeFor(span, '1D')).toEqual({ from: '2026-10-19', to: '2026-10-20' });
    expect(chartRangeFor(span, '1W')).toEqual({ from: '2026-10-19', to: '2026-10-20' });
  });

  it('blocks 1D -> 4H only where no intraday candles can exist', () => {
    const since = '2026-10-20T13:35:00Z';
    expect(stepDownBlocked('1D', candle({ t: '2026-10-19' }), since)).toBe(true);
    expect(stepDownBlocked('1D', candle({ t: '2026-10-20' }), since)).toBe(false);
    expect(stepDownBlocked('1D', candle({ t: '2026-10-20' }), null)).toBe(true);
    expect(stepDownBlocked('1D', undefined, since)).toBe(true);
    expect(stepDownBlocked('4H', candle({ t: '2026-01-02T09:00:00+01:00' }), since)).toBe(false);
    expect(stepDownBlocked('1W', candle({ t: '2025-01-06' }), since)).toBe(false);
  });
});

describe('CHANGE_PCT_TOOLTIP copy (A4 audit)', () => {
  it('keeps its definition and states the paper, gross, pre-tax basis', () => {
    expect(CHANGE_PCT_TOOLTIP).toContain("Change from the previous candle's close, not a return on capital.");
    expect(CHANGE_PCT_TOOLTIP).toContain(PERFORMANCE_CAVEAT);
  });
});
