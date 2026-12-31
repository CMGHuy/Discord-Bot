import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { IChartApi, ISeriesApi } from 'lightweight-charts';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { JournalEntry, TradeRow } from '../../api/models';
import { LiveValuesStore } from '../../stores/live-values.store';
import { FakeLiveValues } from '../../testing/fake-live-values';
import { installMatchMediaPolyfill } from '../../testing/match-media-polyfill';
import { Viewport, ViewportService } from '../breakpoints';
import { ChartContainer } from '../chart-container';
import { CLOCK } from '../clock';
import { provideMotion } from '../motion/motion.service';
import { viewportStub } from '../testing/viewport-stub';
import { THEME_STORAGE, ThemeService } from '../theme.service';
import { CARD_WIDTH_PX } from './chart-info';
import { CHART_PREFS_STORE, ChartPrefs } from './chart-prefs';
import { CANDLE_MAX_BAR_SPACING, chartPalette } from './chart-theme';
import { CARD_GAP_PX } from './crosshair-info';
import { applyPricePanePalette, pricePaneReferences } from './price-pane';
import { BoxPrimitive } from './primitives/box-primitive';
import { MarkerPrimitive } from './primitives/marker-primitive';
import { TradeChart, markSpecs } from './trade-chart';

// TradeChart creates a real lightweight-charts chart, and fancy-canvas asks
// for matchMedia the moment one exists. jsdom has no matchMedia at all — see
// the polyfill for why this is a stand-in rather than a jsdom bug workaround.
installMatchMediaPolyfill();

const PAYLOAD = {
  ticker: 'AAPL',
  ohlcv: [{ t: 1767225600, o: 1, h: 2, l: 0.5, c: 1.5, v: 100 }],
  indicators: { rsi: [50] },
  volume_profile: [],
  levels: null,
  overlays: [{ side: 'target', source: 'EMA20', shape: { kind: 'curve', points: [] } }],
  notes: ['Trendline 2026-06-02 → 2026-08-01'],
} as never;

afterEach(() => {
  delete document.documentElement.dataset['theme'];
});

describe('TradeChart', () => {
  let prefs: ChartPrefs;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        // Start in Trading desk, the default since v277; these specs flip to Navy.
        { provide: THEME_STORAGE, useValue: { get: () => 'desk', set: () => {} } },
      ],
    });
    prefs = TestBed.inject(ChartPrefs);
  });

  it('drops a pane when its layer is toggled off', () => {
    const fixture = TestBed.createComponent(TradeChart);
    fixture.componentRef.setInput('data', PAYLOAD);
    fixture.detectChanges();
    const before = fixture.componentInstance['activeLayers']();
    expect(before).toContain('rsi');

    prefs.toggle('rsi');
    fixture.detectChanges();
    expect(fixture.componentInstance['activeLayers']()).not.toContain('rsi');
  });

  it('feeds the legend the payload notes and every drawn method', () => {
    const fixture = TestBed.createComponent(TradeChart);
    fixture.componentRef.setInput('data', PAYLOAD);
    fixture.detectChanges();
    const lines = fixture.componentInstance['legendLines']();
    expect(lines).toContain('EMA20');
    expect(lines.some((l: string) => l.includes('Trendline'))).toBe(true);
  });

  it('draws no plan layer when the payload has no levels', () => {
    const fixture = TestBed.createComponent(TradeChart);
    fixture.componentRef.setInput('data', PAYLOAD);
    fixture.detectChanges();
    expect(fixture.componentInstance['activeLayers']()).not.toContain('plan');
  });
});

describe('TradeChart follows the theme (v225)', () => {
  // jsdom resolves token() against the flat Trading desk fixture (test-setup.ts),
  // so the Navy ground is layered here the way _tokens.scss layers it.
  const NAVY_CSS = ':root[data-theme="navy"]{--surface:#0c1424;--text:#e6ecf5;--text-muted:#9fb0c8;--text-faint:#5f6f8a}';
  let style: HTMLStyleElement;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        // Start in Trading desk, the default since v277; these specs flip to Navy.
        { provide: THEME_STORAGE, useValue: { get: () => 'desk', set: () => {} } },
      ],
    });
    style = document.createElement('style');
    style.textContent = NAVY_CSS;
    document.head.appendChild(style);
  });

  afterEach(() => {
    style.remove();
    delete document.documentElement.dataset['theme'];
  });

  async function mounted() {
    const fixture = TestBed.createComponent(TradeChart);
    fixture.componentRef.setInput('data', PAYLOAD);
    fixture.detectChanges();
    await fixture.whenStable();
    return fixture;
  }

  async function flip(fixture: Awaited<ReturnType<typeof mounted>>, theme: 'desk' | 'navy') {
    TestBed.inject(ThemeService).set(theme);
    fixture.detectChanges();
    await fixture.whenStable();
  }

  it('re-applies the chart ground, the series colours and the legend palette on a flip', async () => {
    const fixture = await mounted();
    const component = fixture.componentInstance;
    const applied = vi.spyOn(component['chart']!, 'applyOptions');
    const candles = vi.spyOn(component['candles']!, 'applyOptions');
    const volume = vi.spyOn(component['volume']!, 'applyOptions');

    await flip(fixture, 'navy');

    expect(applied.mock.calls.at(-1)![0]).toMatchObject({ layout: { background: { color: '#0c1424' }, textColor: '#9fb0c8' } });
    expect(candles).toHaveBeenCalledWith(expect.objectContaining({ upColor: chartPalette().up, wickDownColor: chartPalette().down }));
    expect(volume).toHaveBeenCalledWith({ color: '#5f6f8a' });
    expect(component['legend']!['currentPalette'].surface).toBe('#0c1424');
  });

  it('caps the candles at 12px, before and after a flip (v277 §3.3)', async () => {
    const fixture = await mounted();
    const cap = () => fixture.componentInstance['chart']!.options().timeScale.maxBarSpacing;
    expect(cap()).toBe(CANDLE_MAX_BAR_SPACING);
    await flip(fixture, 'navy');
    expect(cap()).toBe(CANDLE_MAX_BAR_SPACING);
  });

  it('repaints the palette-fed layers without moving the viewport', async () => {
    const fixture = await mounted();
    const component = fixture.componentInstance;
    const strategy = vi.spyOn(component['strategy']!, 'render');
    const fit = vi.spyOn(component['chart']!.timeScale(), 'fitContent');

    await flip(fixture, 'navy');

    expect(strategy).toHaveBeenCalledTimes(1);
    expect(strategy.mock.calls[0][1].surface).toBe('#0c1424');
    expect(fit).not.toHaveBeenCalled();
  });

  it('returns to the Trading desk ground when flipped back', async () => {
    const fixture = await mounted();
    const deskSurface = chartPalette().surface;
    await flip(fixture, 'navy');
    const applied = vi.spyOn(fixture.componentInstance['chart']!, 'applyOptions');
    await flip(fixture, 'desk');
    expect(deskSurface).not.toBe('#0c1424');
    expect(applied.mock.calls.at(-1)![0]).toMatchObject({ layout: { background: { color: deskSurface } } });
  });

  it('restyles nothing after the chart is destroyed', async () => {
    const fixture = await mounted();
    fixture.destroy();
    expect(() => TestBed.inject(ThemeService).set('navy')).not.toThrow();
  });
});

describe('applyPricePanePalette (v225)', () => {
  it('gives the candles and the volume the same colours createPricePane does', () => {
    const candles = { applyOptions: vi.fn() };
    const volume = { applyOptions: vi.fn() };
    const palette = { up: '#1', down: '#2', volume: '#3' } as never;
    applyPricePanePalette({ candles, volume } as never, palette);
    expect(candles.applyOptions).toHaveBeenCalledWith({
      upColor: '#1', downColor: '#2', borderUpColor: '#1', borderDownColor: '#2', wickUpColor: '#1', wickDownColor: '#2',
    });
    expect(volume.applyOptions).toHaveBeenCalledWith({ color: '#3' });
  });
});

describe('TradeChart speaks R (v255 §1)', () => {
  const day = (i: number) => Date.UTC(2026, 10, 2 + i) / 1000;
  const BARS = Array.from({ length: 16 }, (_, i) => ({ t: day(i), o: 100, h: 101 + i * 0.5, l: 99, c: 100 + i * 0.4, v: 10 }));
  const DATA = { ...(PAYLOAD as object), ohlcv: BARS, indicators: { rsi: BARS.map(() => 50) },
    levels: { entry: 100, stop: 100, target1: 108, target2: 112, working_stop: 100 } } as never;
  const ROW = { id: 'p1', origin: 'plan', status: 'CLOSED', ticker: 'AAPL', direction: 'bullish', entry: 100,
    stop_loss: 100, risk_stop: 96, target: 108, target2: 112, exit_price: 106, runner_exit_price: null,
    current_price: null, opened_at: '2026-11-03T15:00:00Z', closed_at: '2026-11-12T15:00:00Z',
    banked_exit_price: null, banked_r: null, banked_fraction: null, r_multiple: 1.5, leg_index: 0, leg_total: 1,
  } as unknown as TradeRow;
  const JOURNAL = { mfe_r: 2.5, mae_r: 0.5, mfe_price: 110, mae_price: 98, excursion_source: '5min' } as unknown as JournalEntry;

  function mount(viewport: Viewport, finePointer: boolean, inputs: Record<string, unknown> = {}) {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        { provide: THEME_STORAGE, useValue: { get: () => 'desk', set: () => {} } },
        { provide: ViewportService, useValue: viewportStub(viewport, { finePointer }) },
        { provide: CHART_PREFS_STORE, useValue: new Map<string, string>() },
      ],
    });
    const fixture = TestBed.createComponent(TradeChart);
    for (const [k, v] of Object.entries({ data: DATA, trade: ROW, journal: JOURNAL, ...inputs })) {
      fixture.componentRef.setInput(k, v);
    }
    fixture.detectChanges();
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    return { fixture, cmp: fixture.componentInstance as unknown as Record<string, () => any> };
  }

  it('measures R from the original stop and keeps the break-even stop as its own level', () => {
    const { cmp } = mount('lg', true);
    expect(cmp['basis']()).toEqual({ entry: 100, risk: 4, dir: 1 });
    expect(cmp['planLevels']()).toMatchObject({ stop: 96, working_stop: 100 });
  });

  it('places the fills and the MFE/MAE boxes of a closed trade', () => {
    const { cmp } = mount('lg', true);
    expect(cmp['markers']().map((m: { kind: string }) => m.kind)).toEqual(['entry', 'exit']);
    expect(cmp['boxes']().map((b: { label: string }) => b.label)).toEqual(['MFE +2.5R', 'MAE −0.5R']);
  });

  it('puts the exit R on the ruler and ticks −1R, 0R and each target', () => {
    const g = mount('lg', true).cmp['ruler']();
    expect(g.dot.r).toBeCloseTo(1.5, 6);
    expect(g.ticks.map((t: { label: string }) => t.label)).toEqual(['−1R', '0R', '+2R', '+3R']);
  });

  it('draws no basis, marks or ruler for a watchlist chart with no trade', () => {
    const { cmp } = mount('lg', true, { trade: null, journal: null });
    expect([cmp['basis'](), cmp['ruler']()]).toEqual([null, null]);
    expect([cmp['markers'](), cmp['boxes']()]).toEqual([[], []]);
  });

  it('compact draws the price pane with the plan and the boxes, no panes and no toolbar layers', () => {
    const { cmp } = mount('lg', true, { compact: true });
    expect(cmp['activeLayers']()).toEqual(['plan']);
    expect(cmp['availableLayers']()).toEqual([]);
    expect(cmp['boxes']()).toHaveLength(2);
  });

  it('repaints a live row tick without re-rendering bars, moving the viewport or recreating the chart', () => {
    const { fixture, cmp } = mount('lg', true);
    const chart = cmp['chart'];
    const render = vi.spyOn(fixture.componentInstance as never, 'render' as never);
    const paintTrade = vi.spyOn(fixture.componentInstance as never, 'paintTrade' as never);
    fixture.componentRef.setInput('trade', { ...ROW, status: 'ACTIVE', closed_at: null, current_price: 107 });
    fixture.detectChanges();
    expect(render).not.toHaveBeenCalled();
    expect(paintTrade).toHaveBeenCalled();
    expect(cmp['chart']).toBe(chart);
    expect(cmp['ruler']().dot.r).toBeCloseTo(1.75, 6);
  });

  /** Mounts empty, spies on the candle series, then hands it the payload, so
   *  the first paint of the trade overlay is observed. */
  function mountSpied(inputs: Record<string, unknown> = {}) {
    const { fixture, cmp } = mount('lg', true, { ...inputs, data: null });
    const candles = cmp['candles'] as unknown as ISeriesApi<'Candlestick'>;
    const attach = vi.spyOn(candles, 'attachPrimitive');
    const detach = vi.spyOn(candles, 'detachPrimitive');
    const createLine = vi.spyOn(candles, 'createPriceLine');
    const removeLine = vi.spyOn(candles, 'removePriceLine');
    const set = (data: unknown) => {
      fixture.componentRef.setInput('data', data);
      fixture.detectChanges();
    };
    set(DATA);
    const attached = () => attach.mock.calls.map(([p]) => p);
    const priceRange = () =>
      candles.options().autoscaleInfoProvider!(() => ({ priceRange: { minValue: 100, maxValue: 101 } }))!.priceRange;
    return { cmp, set, attached, detach, createLine, removeLine, priceRange };
  }

  it('attaches the box and marker primitives of a closed trade to the candle series', () => {
    const { cmp, attached } = mountSpied();
    const boxSpecs = attached().filter((p) => p instanceof BoxPrimitive).map((p) => (p as BoxPrimitive).spec);
    for (const box of cmp['boxes']()) expect(boxSpecs).toContain(box.spec);
    const texts = new Set(attached().filter((p) => p instanceof MarkerPrimitive).map((p) => (p as MarkerPrimitive).spec.text));
    const wanted: string[] = [...cmp['markers']().map((m: { text: string }) => m.text), 'MFE +2.5R', 'MAE −0.5R'];
    expect(wanted).toHaveLength(4);
    expect([...texts].sort()).toEqual(wanted.sort());
  });

  it('titles the price lines in R, measured from the original stop', () => {
    const { createLine } = mountSpied();
    expect(createLine.mock.calls.map(([line]) => line.title)).toEqual(
      expect.arrayContaining(['Stop −1R', 'Target 1 +2R', 'Target 2 +3R']));
  });

  it('keeps a gap box price beyond every plan level inside the price autoscale', () => {
    const { priceRange } = mountSpied({ journal: { ...JOURNAL, mfe_price: 120, mae_price: 90 } });
    expect(priceRange()).toEqual({ minValue: 90, maxValue: 120 });
  });

  it('detaches every primitive and price line when the data goes null', () => {
    const { set, attached, detach, createLine, removeLine, priceRange } = mountSpied();
    expect(attached().length).toBeGreaterThan(0);
    expect(createLine).toHaveBeenCalled();

    set(null);

    const detached = new Set(detach.mock.calls.map(([p]) => p));
    expect(attached().filter((p) => !detached.has(p))).toEqual([]);
    const removed = new Set(removeLine.mock.calls.map(([line]) => line));
    expect(createLine.mock.results.map((r) => r.value).filter((line) => !removed.has(line))).toEqual([]);
    expect(priceRange()).toEqual({ minValue: 100, maxValue: 101 });
  });

  it('lists every layer the payload can draw, hidden ones included', () => {
    const { cmp } = mount('lg', true);
    TestBed.inject(ChartPrefs).toggle('rsi');
    expect(cmp['availableLayers']()).toEqual(['plan', 'mfeMae', 'rsi']);
    expect(cmp['activeLayers']()).not.toContain('rsi');
  });

  it('writes the plan with R into the strip, the break-even stop as its own entry', () => {
    const { cmp } = mount('lg', true);
    expect(cmp['rOnPlot']()).toBe(true);
    expect(cmp['planStrip']()).toContain('SL 96.00 −1R');
    expect(cmp['planStrip']()).toContain('BE 100.00 0R');
    expect(cmp['planStrip']()).not.toContain('Exit');
  });

  it('moves plan R, marker text and box labels off the plot into the strip on a phone (D5)', () => {
    const { fixture, cmp } = mount('xs', false);
    expect(cmp['rOnPlot']()).toBe(false);
    const strip = cmp['planStrip']() as string;
    expect(strip).toContain('SL 96.00 −1R');
    expect(strip).toContain('Exit');
    expect(strip).toContain('MFE +2.5R');
    expect([cmp['showStrip'](), cmp['showCard']()]).toEqual([true, false]);
    expect((fixture.nativeElement as HTMLElement).querySelector('sb-chart-info-strip .plan')?.textContent).toContain('MFE +2.5R');
  });

  it('keeps the strip for a mouse on a phone-width window, and drops the card there', () => {
    const { cmp } = mount('xs', true);
    expect([cmp['showStrip'](), cmp['showCard']()]).toEqual([true, false]);
  });

  /** Mounts a desktop chart whose plot is `width` px wide (jsdom lays nothing
   *  out) and returns a way to move the library's crosshair over it. */
  function desktopCrosshair(width: number) {
    const { fixture, cmp } = mount('lg', true);
    const el = fixture.nativeElement as HTMLElement;
    Object.defineProperty(el.querySelector('.host'), 'clientWidth', { value: width, configurable: true });
    const move = (p: unknown) => (cmp['onCrosshair'] as unknown as (p: unknown) => void).call(fixture.componentInstance, p);
    return { fixture, cmp, el, move };
  }

  it('reads the bar under the desktop crosshair into the card and clears it off the bars', () => {
    const { fixture, cmp, el, move } = desktopCrosshair(800);
    move({ time: day(9), point: { x: 50, y: 20 }, seriesData: new Map() });
    fixture.detectChanges();
    const f = cmp['crosshair']();
    expect(f.rFromEntry).toBeCloseTo(0.9, 6);
    expect([f.holdDay, f.holdTotal]).toEqual([7, 8]);
    expect([cmp['card']().x, cmp['card']().y]).toEqual([50, 20]);
    expect(el.querySelector('.plot sb-chart-card')).not.toBeNull();
    expect(el.querySelector('sb-chart-info-strip')).toBeNull();
    move({ time: undefined, point: undefined, seriesData: new Map() });
    expect(cmp['crosshair']()).toBeNull();
  });

  it('keeps a flipped card inside a plot too narrow for either side', () => {
    const { cmp, move } = desktopCrosshair(500);
    move({ time: day(9), point: { x: 250, y: 20 }, seriesData: new Map() });
    expect(cmp['card']()).toEqual({ x: CARD_GAP_PX + CARD_WIDTH_PX, y: 20, side: 'left' });
    move({ time: day(9), point: { x: 400, y: 20 }, seriesData: new Map() });
    expect(cmp['card']()).toEqual({ x: 400, y: 20, side: 'left' });
  });

  it('renders the ruler under the plot and the strip above it on touch', () => {
    const { fixture } = mount('md', false);
    const el = fixture.nativeElement as HTMLElement;
    const order = [...el.children].map((c) => c.tagName.toLowerCase() === 'div' ? c.className : c.tagName.toLowerCase());
    expect(order).toEqual(['sb-chart-info-strip', 'plot', 'sb-r-ruler']);
  });

  it('hands the crosshair to the long-press gesture on a coarse pointer only', () => {
    expect(mount('md', false).cmp['touch']).not.toBeNull();
    TestBed.resetTestingModule();
    expect(mount('lg', true).cmp['touch']).toBeNull();
  });

  it('reads the bar under the finger, and leaves the reading alone off the bars', () => {
    const { fixture, cmp } = mount('md', false);
    const chart = cmp['chart'] as unknown as IChartApi;
    const toTime = vi.spyOn(chart.timeScale(), 'coordinateToTime').mockReturnValue(day(9) as never);
    const place = vi.spyOn(chart, 'setCrosshairPosition').mockImplementation(() => {});
    const touchAt = (x: number) =>
      (cmp['crosshairAtX'] as unknown as (x: number) => void).call(fixture.componentInstance, x);

    touchAt(50);
    expect(toTime).toHaveBeenCalledWith(50);
    expect(place).toHaveBeenCalledWith(BARS[9].c, day(9), cmp['candles']);
    const reading = cmp['crosshair']();
    expect(reading.close).toBe(BARS[9].c);
    expect(reading.rFromEntry).toBeCloseTo(0.9, 6);

    toTime.mockReturnValue(null);
    touchAt(900);
    expect(cmp['crosshair']()).toBe(reading);
    expect(place).toHaveBeenCalledTimes(1);
  });

  it('clears a pinned touch crosshair', () => {
    const { fixture, cmp } = mount('md', false);
    (cmp['crosshair'] as unknown as { set(v: unknown): void }).set({ date: 'x' });
    (cmp['clearCrosshair'] as unknown as () => void).call(fixture.componentInstance);
    expect(cmp['crosshair']()).toBeNull();
  });

  it('obeys its own chart key: hiding MFE/MAE on the trade chart drops the boxes there only', () => {
    const { fixture, cmp } = mount('lg', true);
    const marks = () => (fixture.componentInstance as unknown as { marks: unknown[] }).marks.length;
    expect(marks()).toBe(6);
    TestBed.inject(ChartPrefs).toggleFor('trade', 'mfeMae');
    fixture.detectChanges();
    expect(cmp['shownBoxes']()).toEqual([]);
    expect(marks()).toBe(2);
    expect(cmp['availableLayers']()).toContain('mfeMae');
    expect(TestBed.inject(ChartPrefs).visibleFor('ticker')()['mfeMae']).toBe(true);
  });

  it('drops the MFE box label from the phone strip only while the trade chart hides MFE/MAE', () => {
    const { fixture, cmp } = mount('xs', false);
    expect(cmp['planStrip']() as string).toContain('MFE');
    TestBed.inject(ChartPrefs).toggleFor('trade', 'mfeMae');
    fixture.detectChanges();
    expect(cmp['planStrip']() as string).not.toContain('MFE');
    expect(cmp['availableLayers']()).toContain('mfeMae');
  });

  it('keeps the boxes in compact whatever the compact key stores', () => {
    const { fixture, cmp } = mount('lg', true, { compact: true });
    TestBed.inject(ChartPrefs).toggleFor('compact', 'mfeMae');
    fixture.detectChanges();
    expect(cmp['shownBoxes']()).toHaveLength(2);
  });
});

describe('markSpecs and pricePaneReferences (v255 §1.2, §1.3)', () => {
  it('puts labels of one bar in one stack and rides a box label on a size-0 marker', () => {
    const specs = markSpecs(
      [{ kind: 'entry', time: 10 as never, price: 100, text: 'Buy 100.00', tone: 'neutral', above: false }],
      [{ kind: 'mae', label: 'MAE −0.5R', estimate: false,
        spec: { time1: 10 as never, time2: 20 as never, price1: 100, price2: 98, fill: 'x', border: '#f00' } }],
      false, chartPalette());
    expect(specs.map((s) => s.stack!.index)).toEqual([0, 1]);
    expect(specs[1].stack!.peers).toBe(specs[0].stack!.peers);
    expect(specs[0].stack!.peers).toEqual([{ price: 100, above: false }, { price: 98, above: false }]);
    expect(specs[1]).toMatchObject({ size: 0, color: '#f00', text: 'MAE −0.5R' });
    expect(specs[0].size).toBeUndefined();
    expect(specs.every((s) => s.textVisible === false)).toBe(true);
  });

  it('keeps labels on different bars in separate stacks', () => {
    const m = (time: number, price: number) =>
      ({ kind: 'entry', time: time as never, price, text: 't', tone: 'up', above: true }) as const;
    const specs = markSpecs([m(10, 100), m(20, 100)], [], true, chartPalette());
    expect(specs.map((s) => [s.stack!.index, s.stack!.peers.length])).toEqual([[0, 1], [0, 1]]);
  });

  it('widens the autoscale by the far box prices and ignores non-finite ones', () => {
    const levels = { entry: 100, stop: 96, target1: 108, target2: null, working_stop: null };
    expect(pricePaneReferences(levels, [90, Number.NaN])).toEqual([100, 96, 108, 90]);
    expect(pricePaneReferences(null, [])).toEqual([]);
  });
});

describe('TradeChart live price pill (v255 §4)', () => {
  const NOW = Date.parse('2026-11-30T15:00:00Z');
  const STATUS = { session: 'regular', last_close_at: null, stale_price_s: 120,
    heartbeat: { beat_at: null, cadence_s: 15, stalled: false } } as const;

  function mount(live: boolean, viewport: Viewport = 'lg') {
    const fake = new FakeLiveValues();
    const made = vi.fn(() => fake);
    const clock = signal(NOW);
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        { provide: THEME_STORAGE, useValue: { get: () => 'desk', set: () => {} } },
        { provide: ViewportService, useValue: viewportStub(viewport, { finePointer: viewport !== 'xs' }) },
        { provide: CHART_PREFS_STORE, useValue: new Map<string, string>() },
        { provide: LiveValuesStore, useFactory: made },
        { provide: CLOCK, useValue: clock },
      ],
    });
    const fixture = TestBed.createComponent(TradeChart);
    fixture.componentRef.setInput('data', PAYLOAD);
    fixture.componentRef.setInput('live', live);
    fixture.detectChanges();
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const cmp = fixture.componentInstance as unknown as Record<string, any>;
    const y = vi.spyOn(cmp['candles'], 'priceToCoordinate').mockReturnValue(60);
    vi.spyOn(cmp, 'paneHeight').mockReturnValue(200);
    vi.spyOn(cmp, 'axisWidth').mockReturnValue(58);
    const settle = () => { fixture.detectChanges(); fixture.detectChanges(); };
    const quote = (price: number | null, asOf = '2026-11-30T14:59:50Z') => {
      fake.set('AAPL', { price, as_of: asOf });
      settle();
    };
    const el = () => (fixture.nativeElement as HTMLElement).querySelector<HTMLElement>('.plot > sb-live-pill');
    const text = () => el()?.querySelector('.value')?.textContent?.trim();
    const ownLabel = () => cmp['candles'].options().lastValueVisible as boolean;
    return { fixture, cmp, fake, made, clock, y, settle, quote, el, text, ownLabel };
  }
  afterEach(() => vi.restoreAllMocks());

  it('never asks for the live store unless live', () => {
    const { made, el, ownLabel } = mount(false);
    expect(made).not.toHaveBeenCalled();
    expect([el(), ownLabel()]).toEqual([null, true]);
  });

  it('draws the pill inside the plot and takes over the series label', () => {
    const { quote, el, text, ownLabel } = mount(true);
    expect([el(), ownLabel()]).toEqual([null, true]);
    quote(151.02);
    expect([text(), el()?.style.top, el()?.style.right]).toEqual(['151.02', '60px', '0px']);
    expect(ownLabel()).toBe(false);
  });

  it('shows no pill for a quote without a price', () => {
    const { quote, el, ownLabel } = mount(true);
    quote(null);
    expect([el(), ownLabel()]).toEqual([null, true]);
  });

  it('points and flashes the same way on the next tick; an error mark changes nothing', () => {
    const { quote, el, text, fake, settle } = mount(true);
    quote(151.02);
    quote(150.5);
    expect(text()).toBe('150.50');
    expect(el()?.querySelector('.value sb-icon')).not.toBeNull();
    expect(el()?.querySelector('.value')?.classList).toContain('flash-down');
    fake.set('AAPL', { price: 150.5, as_of: '2026-11-30T14:59:50Z', error: 'timeout' });
    settle();
    expect(text()).toBe('150.50');
    expect(el()?.querySelector('.value sb-icon')).not.toBeNull();
  });

  it('turns stale as the clock moves, and Market closed with the session', () => {
    const { quote, el, fake, clock, settle } = mount(true);
    fake.status.set(STATUS);
    quote(151.02, '2026-11-30T15:00:00Z');
    expect(el()?.dataset['state']).toBe('live');
    clock.set(NOW + 180_000);
    settle();
    expect(el()?.querySelector('.chip')?.textContent).toBe('Old price, 3m');
    fake.status.set({ ...STATUS, session: 'closed' });
    settle();
    expect(el()?.querySelector('.chip')?.textContent).toBe('Market closed');
  });

  it('follows a pan or rescale, clamped into the price pane, and hides with no coordinate', () => {
    const { quote, el, cmp, y, settle } = mount(true);
    quote(151.02);
    for (const [coordinate, top] of [[90, '90px'], [-50, '10px'], [900, '190px']] as const) {
      y.mockReturnValue(coordinate);
      cmp['placePill']();
      settle();
      expect(el()?.style.top).toBe(top);
    }
    y.mockReturnValue(null);
    cmp['placePill']();
    settle();
    expect(el()).toBeNull();
  });

  it('sits left of the axis on a phone, so plan price tags stay readable (D5)', () => {
    const { quote, el } = mount(true, 'xs');
    quote(151.02);
    expect(el()?.style.right).toBe('58px');
  });

  it('has no pill for a frame with no bars, and starts over for another ticker', () => {
    const { fixture, quote, el, text, settle, fake } = mount(true);
    quote(151.02);
    quote(152);
    fixture.componentRef.setInput('data', { ...(PAYLOAD as object), ohlcv: [] });
    settle();
    expect(el()).toBeNull();
    fake.set('MSFT', { price: 90, as_of: '2026-11-30T14:59:50Z' });
    fixture.componentRef.setInput('data', { ...(PAYLOAD as object), ticker: 'MSFT' });
    settle();
    expect(text()).toBe('90.00');
  });

  it('gives the series label back when live ends', () => {
    const { fixture, quote, el, settle, ownLabel } = mount(true);
    quote(151.02);
    fixture.componentRef.setInput('live', false);
    settle();
    expect([el(), ownLabel()]).toEqual([null, true]);
  });
});

@Component({
  imports: [ChartContainer, TradeChart],
  template: `<sb-chart-container caption="AAPL"><sb-trade-chart [data]="data" /></sb-chart-container>`,
})
class FramedHost { readonly data = PAYLOAD; }

describe('TradeChart canvas draw-in (v255 §4)', () => {
  function configure(animate: boolean) {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(), provideMotion(animate),
        { provide: THEME_STORAGE, useValue: { get: () => 'desk', set: () => {} } },
      ],
    });
  }
  function unframed(data: unknown = PAYLOAD) {
    const fixture = TestBed.createComponent(TradeChart);
    fixture.componentRef.setInput('chartKey', 'fullscreen');
    fixture.componentRef.setInput('data', data);
    fixture.detectChanges();
    const plot = () => (fixture.nativeElement as HTMLElement).querySelector('.plot')!;
    return { fixture, plot };
  }

  it('reveals an unframed chart (the fullscreen copy) once', () => {
    configure(true);
    expect(unframed().plot().classList).toContain('sb-draw-in-canvas');
    expect(unframed().plot().classList).not.toContain('sb-draw-in-canvas');
  });

  it('waits for bars, and a refetch never replays it', () => {
    configure(true);
    const { fixture, plot } = unframed(null);
    expect(plot().classList).not.toContain('sb-draw-in-canvas');
    fixture.componentRef.setInput('data', { ...(PAYLOAD as object), ohlcv: [] });
    fixture.detectChanges();
    expect(plot().classList).not.toContain('sb-draw-in-canvas');
    fixture.componentRef.setInput('data', PAYLOAD);
    fixture.detectChanges();
    expect(plot().classList).toContain('sb-draw-in-canvas');
    plot().dispatchEvent(new Event('animationend'));
    fixture.componentRef.setInput('data', { ...(PAYLOAD as object) });
    fixture.detectChanges();
    expect(plot().classList).not.toContain('sb-draw-in-canvas');
  });

  it('leaves a framed chart to its container: one reveal, not two', () => {
    configure(true);
    const fixture = TestBed.createComponent(FramedHost);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.surface')!.classList).toContain('sb-draw-in');
    expect(el.querySelector('.plot')!.classList).not.toContain('sb-draw-in-canvas');
  });

  it('shows at once under reduced motion', () => {
    configure(false);
    expect(unframed().plot().classList).not.toContain('sb-draw-in-canvas');
  });
});
