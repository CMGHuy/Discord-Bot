import type {
  IChartApi, ISeriesApi, LogicalRange, LogicalRangeChangeEventHandler, MouseEventParams, SeriesType,
} from 'lightweight-charts';
import { describe, expect, it, vi } from 'vitest';

import { TimeScaleSync } from './time-scale-sync';

const range = (from: number, to: number) => ({ from, to }) as LogicalRange;

/** A chart reduced to its time scale. Setting the range reports it at once: the worst case for ping-pong. */
function fakeChart() {
  let handlers: LogicalRangeChangeEventHandler[] = [];
  let visible: LogicalRange | null = null;
  const report = () => handlers.forEach((handler) => handler(visible));
  const scale = {
    subscribeVisibleLogicalRangeChange: (handler: LogicalRangeChangeEventHandler) => { handlers.push(handler); },
    unsubscribeVisibleLogicalRangeChange: (handler: LogicalRangeChangeEventHandler) => {
      handlers = handlers.filter((h) => h !== handler);
    },
    getVisibleLogicalRange: () => visible,
    setVisibleLogicalRange: vi.fn((next: LogicalRange) => { visible = next; report(); }),
  };
  return {
    chart: { timeScale: () => scale } as unknown as IChartApi,
    set: scale.setVisibleLogicalRange,
    /** A user gesture: the range moves and the chart reports it. */
    scroll(next: LogicalRange | null) { visible = next; report(); },
    /** The library reporting later, after the call stack has unwound. */
    quietly(next: LogicalRange) { visible = next; },
    listeners: () => handlers.length,
  };
}

describe('TimeScaleSync (v246 §A3 linked scrolling)', () => {
  it('moves every other chart to the scrolled range, once, and never back to the source', () => {
    const sync = new TimeScaleSync();
    const [a, b, c] = [fakeChart(), fakeChart(), fakeChart()];
    for (const fake of [a, b, c]) sync.register(fake.chart);
    a.scroll(range(2, 10));
    expect(b.set).toHaveBeenCalledTimes(1);
    expect(b.set).toHaveBeenCalledWith(range(2, 10));
    expect(c.set).toHaveBeenCalledTimes(1);
    expect(a.set).not.toHaveBeenCalled();
  });

  it('ignores a late echo of a range the source already shows', () => {
    const sync = new TimeScaleSync();
    const [a, b] = [fakeChart(), fakeChart()];
    sync.register(a.chart);
    sync.register(b.chart);
    b.set.mockImplementation((next: LogicalRange) => b.quietly(next));
    a.scroll(range(4, 12));
    b.scroll(range(4, 12));
    expect(b.set).toHaveBeenCalledTimes(1);
    expect(a.set).not.toHaveBeenCalled();
  });

  it('follows the other way too', () => {
    const sync = new TimeScaleSync();
    const [a, b] = [fakeChart(), fakeChart()];
    sync.register(a.chart);
    sync.register(b.chart);
    b.scroll(range(0, 5));
    expect(a.set).toHaveBeenCalledWith(range(0, 5));
  });

  it('moves nothing for a null range', () => {
    const sync = new TimeScaleSync();
    const [a, b] = [fakeChart(), fakeChart()];
    sync.register(a.chart);
    sync.register(b.chart);
    a.scroll(null);
    expect(b.set).not.toHaveBeenCalled();
  });

  it('stops following once released, and a second release is harmless', () => {
    const sync = new TimeScaleSync();
    const [a, b] = [fakeChart(), fakeChart()];
    const release = sync.register(a.chart);
    sync.register(b.chart);
    release();
    expect(a.listeners()).toBe(0);
    a.scroll(range(1, 3));
    b.scroll(range(6, 9));
    expect(b.set).not.toHaveBeenCalled();
    expect(a.set).not.toHaveBeenCalled();
    expect(() => release()).not.toThrow();
  });

  it('subscribes a chart once however often it is registered', () => {
    const sync = new TimeScaleSync();
    const a = fakeChart();
    const first = sync.register(a.chart);
    const second = sync.register(a.chart);
    expect(a.listeners()).toBe(1);
    second();
    expect(a.listeners()).toBe(0);
    expect(() => first()).not.toThrow();
  });

  it('drops its guard again when a follower throws', () => {
    const sync = new TimeScaleSync();
    const [a, b] = [fakeChart(), fakeChart()];
    sync.register(a.chart);
    sync.register(b.chart);
    b.set.mockImplementationOnce(() => { throw new Error('disposed'); });
    expect(() => a.scroll(range(1, 2))).toThrow('disposed');
    a.scroll(range(3, 4));
    expect(b.set).toHaveBeenLastCalledWith(range(3, 4));
  });
  it('leaves a new subscription active if an old release callback runs again', () => {
    const first = fakeChart();
    const second = fakeChart();
    const sync = new TimeScaleSync();
    const oldRelease = sync.register(first.chart);
    sync.register(second.chart);
    oldRelease();
    sync.register(first.chart);
    oldRelease();
    const visible = range(2, 7);
    second.scroll(visible);
    expect(first.set).toHaveBeenCalledWith(visible);
  });
});

/** A chart reduced to its crosshair; setting it reports a move at once, the worst case for echoes. */
function fakeCrosshair(values: Record<number, number>) {
  let handlers: ((p: MouseEventParams) => void)[] = [];
  const move = (time?: string, logical?: number) =>
    handlers.forEach((h) => h({ time, logical, seriesData: new Map() } as unknown as MouseEventParams));
  const chart = {
    subscribeCrosshairMove: (h: (p: MouseEventParams) => void) => { handlers.push(h); },
    unsubscribeCrosshairMove: (h: (p: MouseEventParams) => void) => { handlers = handlers.filter((x) => x !== h); },
    setCrosshairPosition: vi.fn((_price: number, time: string) => move(time, 0)),
    clearCrosshairPosition: vi.fn(() => move()),
  };
  const series = {
    dataByIndex: (i: number) => (i in values ? { time: 'x', value: values[i] } : null),
  } as unknown as ISeriesApi<SeriesType>;
  return { chart, api: chart as unknown as IChartApi, series, move, listeners: () => handlers.length };
}

describe('TimeScaleSync crosshair (v255 §2.1)', () => {
  function pair() {
    const sync = new TimeScaleSync();
    const [a, b] = [fakeCrosshair({ 0: 1, 1: 2 }), fakeCrosshair({ 0: -0.5, 1: -1 })];
    const release = sync.registerCrosshair(a.api, () => a.series);
    sync.registerCrosshair(b.api, () => b.series);
    return { a, b, release };
  }

  it('points the other chart at the same day, on its own value, with no echo back', () => {
    const { a, b } = pair();
    a.move('2026-08-02', 1);
    expect(b.chart.setCrosshairPosition).toHaveBeenCalledTimes(1);
    expect(b.chart.setCrosshairPosition).toHaveBeenCalledWith(-1, '2026-08-02', b.series);
    expect(a.chart.setCrosshairPosition).not.toHaveBeenCalled();
  });

  it('follows the other way, and clears the other when the pointer leaves', () => {
    const { a, b } = pair();
    b.move('2026-08-01', 0);
    expect(a.chart.setCrosshairPosition).toHaveBeenCalledWith(1, '2026-08-01', a.series);
    b.move();
    expect(a.chart.clearCrosshairPosition).toHaveBeenCalledTimes(1);
    expect(b.chart.clearCrosshairPosition).not.toHaveBeenCalled();
  });

  it('clears a chart that has no bar there or no series yet', () => {
    const sync = new TimeScaleSync();
    const [a, b, c] = [fakeCrosshair({ 1: 2 }), fakeCrosshair({}), fakeCrosshair({ 1: 1 })];
    sync.registerCrosshair(a.api, () => a.series);
    sync.registerCrosshair(b.api, () => b.series);
    sync.registerCrosshair(c.api, () => null);
    a.move('2026-08-02', 1);
    for (const other of [b, c]) {
      expect(other.chart.setCrosshairPosition).not.toHaveBeenCalled();
      expect(other.chart.clearCrosshairPosition).toHaveBeenCalledTimes(1);
    }
  });

  it('stops once released, and a second release is harmless', () => {
    const { a, b, release } = pair();
    release();
    release();
    expect(a.listeners()).toBe(0);
    b.move('2026-08-02', 1);
    expect(a.chart.setCrosshairPosition).not.toHaveBeenCalled();
  });
});
