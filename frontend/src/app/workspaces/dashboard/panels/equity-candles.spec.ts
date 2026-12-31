import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { Provider, provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { TickMarkType } from 'lightweight-charts';
import type { IChartApi, ISeriesApi, SeriesType, Time } from 'lightweight-charts';

import { ViewportService } from '../../../ui/breakpoints';
import { componentCss, ruleBody } from '../../../ui/testing/component-css';
import { resolveTokenIn } from '../../../ui/testing/theme-tokens';

import { EquityCandle, EquityCandlesResponse } from '../../../api/models';
import { EquityCandlesStore } from '../../../stores/equity-candles.store';
import { equityCandlesStoreStub } from '../../../testing/equity-candles-store.stub';
import { installMatchMediaPolyfill } from '../../../testing/match-media-polyfill';
import { CANDLE_MAX_BAR_SPACING, chartPalette, token } from '../../../ui/chart/chart-theme';
import { CLOCK } from '../../../ui/clock';
import { THEME_STORAGE, ThemeService } from '../../../ui/theme.service';
import { CANDLE_SCALE_MARGINS, EquityCandles, GESTURE_GRACE_MS, targetLogicalRange, targetNeedsOlder, wholeTickLabel } from './equity-candles';
import { TimeWindow, inWindowCandles } from './equity-range.model';

// A real lightweight-charts chart is created; fancy-canvas needs matchMedia.
installMatchMediaPolyfill();

function candle(t: string, overrides: Partial<EquityCandle> = {}): EquityCandle {
  return { t, o: 100, h: 120, l: 90, c: 110, change: 10, change_pct: 10,
           samples: 4, skipped: 0, approx: false, ...overrides };
}

function response(candles: EquityCandle[], overrides: Partial<EquityCandlesResponse> = {}): EquityCandlesResponse {
  return { tf: '1D', basis: 'mtm', currency_symbol: '€', has_more: false, candles,
           recording_since: '2026-10-20T13:35:00Z', as_of: '2026-10-21T14:35:00Z', ...overrides };
}

const MIXED = [
  candle('2026-10-16', { approx: true }),
  candle('2026-10-19', { approx: true, o: 110, c: 105, change: -5, change_pct: -4.55 }),
  candle('2026-10-20', { o: 105, c: 112, change: 7, change_pct: 6.67, skipped: 2 }),
];

function render(data: EquityCandlesResponse | null, error: string | null = null, extra: Provider[] = []) {
  const stub = equityCandlesStoreStub(data);
  stub.error.set(error);
  TestBed.configureTestingModule({
    providers: [provideZonelessChangeDetection(), { provide: EquityCandlesStore, useValue: stub },
      // Start in Trading desk, the default since v277; these specs flip to Navy.
      { provide: THEME_STORAGE, useValue: { get: () => 'desk', set: () => {} } }, ...extra],
  });
  const fixture = TestBed.createComponent(EquityCandles);
  fixture.componentRef.setInput('currency', '€');
  fixture.detectChanges();
  return { fixture, el: fixture.nativeElement as HTMLElement, stub };
}

function readout(el: HTMLElement): string[] {
  return [...el.querySelectorAll('.readout .part')].map((p) => p.textContent!.trim());
}

function tones(el: HTMLElement): (string | null)[] {
  return [...el.querySelectorAll('.readout .part')].map((p) => p.getAttribute('data-tone'));
}

function at(fixture: { componentInstance: EquityCandles; detectChanges(): void }, from: number, to: number) {
  fixture.componentInstance['onVisibleRange']({ from, to });
  fixture.detectChanges();
}

/** `count` hourly candles from 2026-10-01 00:00 Berlin (CEST until 25 Oct). */
function hourlyCandles(count: number): EquityCandle[] {
  return Array.from({ length: count }, (_, i) => {
    const wall = new Date(Date.UTC(2026, 9, 1) + i * 3_600_000).toISOString().slice(0, 19);
    return candle(`${wall}+02:00`);
  });
}

function dailyCandles(count: number): EquityCandle[] {
  return Array.from({ length: count }, (_, i) =>
    candle(new Date(Date.UTC(2026, 8, 1) + i * 86_400_000).toISOString().slice(0, 10)));
}

type Scale = { fitContent(): void; setVisibleRange(range: unknown): void };
const scaleOf = (fixture: { componentInstance: EquityCandles }) =>
  (fixture.componentInstance as unknown as { chart: { timeScale(): Scale } }).chart.timeScale();

type LinkScale = Scale & { setVisibleLogicalRange(range: unknown): void; scrollToRealTime(): void };
const linkScale = (fixture: { componentInstance: EquityCandles }) => scaleOf(fixture) as unknown as LinkScale;

/** 2026-08-01 .. 2026-08-31: the page older than `dailyCandles`' 2026-09-01 start. */
function augustCandles(): EquityCandle[] {
  return Array.from({ length: 31 }, (_, i) =>
    candle(new Date(Date.UTC(2026, 7, 1) + i * 86_400_000).toISOString().slice(0, 10)));
}

const W = (from: string, to: string): TimeWindow => ({ from, to });
/** Berlin midnights (CEST, UTC+2) of 3 Sep and 6 Sep: buckets 3, 4 and 5 Sep. */
const SEP_3_TO_6 = W('2026-09-02T22:00:00.000Z', '2026-09-05T22:00:00.000Z');

type Linked = { programmatic: boolean; gesture: boolean; series: { setData(points: unknown): void } };
const linked = (fixture: { componentInstance: EquityCandles }) => fixture.componentInstance as unknown as Linked;
/** The partner is mid-drag: the chart's own settling is no longer the explanation for a range change. */
const userGesture = (fixture: { componentInstance: EquityCandles }) => {
  linked(fixture).programmatic = false;
  linked(fixture).gesture = true;
};

describe('sb-equity-candles', () => {
  afterEach(() => { delete document.documentElement.dataset['theme']; });

  describe('preset target helpers (v181 §1)', () => {
    it('selects the whole buckets that meet the window, read back by inWindowCandles', () => {
      const candles = dailyCandles(10);
      const range = targetLogicalRange(SEP_3_TO_6, candles, '1D')!;
      expect(range.from).toBeCloseTo(1.6);
      expect(range.to).toBeCloseTo(4.4);
      expect(inWindowCandles(range, candles).map((c) => c.t))
        .toEqual(['2026-09-03', '2026-09-04', '2026-09-05']);
    });

    it('has no range for a window no loaded candle meets', () => {
      expect(targetLogicalRange(W('2026-11-30T23:00:00.000Z', '2026-12-01T23:00:00.000Z'),
        dailyCandles(10), '1D')).toBeNull();
    });

    it('needs older history while the window opens before the oldest bucket, and always for all history', () => {
      const candles = dailyCandles(10);
      expect(targetNeedsOlder(W('2026-08-19T22:00:00.000Z', '2026-09-04T22:00:00.000Z'), candles, '1D')).toBe(true);
      expect(targetNeedsOlder(W('2026-08-31T22:00:00.000Z', '2026-09-04T22:00:00.000Z'), candles, '1D')).toBe(false);
      expect(targetNeedsOlder(null, candles, '1D')).toBe(true);
      expect(targetNeedsOlder(null, [], '1D')).toBe(false);
    });
  });

  describe('two-way scope link (v181 §1)', () => {
    let widthSpy: ReturnType<typeof vi.spyOn>;
    beforeEach(() => {
      widthSpy = vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(() => 600);
    });
    afterEach(() => widthSpy.mockRestore());

    function emitted(fixture: { componentInstance: EquityCandles }): TimeWindow[] {
      const seen: TimeWindow[] = [];
      fixture.componentInstance.rangeChange.subscribe((window: TimeWindow) => seen.push(window));
      return seen;
    }

    it('reports a pan or zoom the partner made as whole Berlin buckets', () => {
      const { fixture } = render(response(dailyCandles(40)));
      const seen = emitted(fixture);
      userGesture(fixture);
      at(fixture, 4.6, 24.4);
      // Buckets 5..24 = 6 Sep .. 25 Sep; the window ends at 26 Sep's Berlin midnight.
      expect(seen).toEqual([{ from: '2026-09-05T22:00:00.000Z', to: '2026-09-25T22:00:00.000Z' }]);
    });

    it('never reports a move the component made itself', () => {
      const { fixture } = render(response(dailyCandles(40)));
      const seen = emitted(fixture);
      linked(fixture).programmatic = true;
      at(fixture, 4.6, 24.4);
      expect(seen).toEqual([]);
    });

    describe('a range change is a user move only during a gesture', () => {
      const stageOf = (el: HTMLElement) => el.querySelector('.stage')!;

      it('ignores the chart settling on its own, even after the programmatic flag has dropped', () => {
        const { fixture, el } = render(response(dailyCandles(40)));
        const seen = emitted(fixture);
        linked(fixture).programmatic = false; // a late first-paint frame on a slow load
        at(fixture, 20, 39); // at the newest candle, so the live-edge rule does not show the button either
        expect(seen).toEqual([]);
        expect(el.querySelector('button.reset')).toBeNull();
      });

      it('reports a drag: pointer down, range change, and the Latest button follows', () => {
        const { fixture, el } = render(response(dailyCandles(40)));
        const seen = emitted(fixture);
        linked(fixture).programmatic = false;
        stageOf(el).dispatchEvent(new Event('pointerdown', { bubbles: true }));
        at(fixture, 4.6, 24.4);
        expect(seen).toHaveLength(1);
        expect(el.querySelector('button.reset')).not.toBeNull();
      });

      it('counts a touch and a wheel turn as gestures too', () => {
        for (const type of ['touchstart', 'wheel']) {
          const { fixture, el } = render(response(dailyCandles(40)));
          const seen = emitted(fixture);
          linked(fixture).programmatic = false;
          stageOf(el).dispatchEvent(new Event(type, { bubbles: true }));
          at(fixture, 4.6, 24.4);
          expect(seen, type).toHaveLength(1);
          TestBed.resetTestingModule();
          TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
        }
      });

      it('keeps counting for the grace after the hand lifts (a fling), then stops', () => {
        // Timeouts only: faking requestAnimationFrame would run the chart's canvas draw, which jsdom lacks.
        vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
        try {
          const { fixture, el } = render(response(dailyCandles(40)));
          const seen = emitted(fixture);
          linked(fixture).programmatic = false;
          stageOf(el).dispatchEvent(new Event('pointerdown', { bubbles: true }));
          stageOf(el).dispatchEvent(new Event('pointerup', { bubbles: true }));
          vi.advanceTimersByTime(GESTURE_GRACE_MS - 1);
          at(fixture, 4.6, 24.4);
          expect(seen).toHaveLength(1);
          vi.advanceTimersByTime(1);
          at(fixture, 5.6, 25.4);
          expect(seen).toHaveLength(1);
        } finally {
          vi.useRealTimers();
        }
      });

      it('holds a gesture open while the pointer stays down, however long', () => {
        // Timeouts only: faking requestAnimationFrame would run the chart's canvas draw, which jsdom lacks.
        vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
        try {
          const { fixture, el } = render(response(dailyCandles(40)));
          const seen = emitted(fixture);
          linked(fixture).programmatic = false;
          stageOf(el).dispatchEvent(new Event('pointerdown', { bubbles: true }));
          vi.advanceTimersByTime(60_000);
          at(fixture, 4.6, 24.4);
          expect(seen).toHaveLength(1);
        } finally {
          vi.useRealTimers();
        }
      });
    });

    it('redraws candles under the flag, so a refresh or a prepended page is never a gesture', () => {
      const { fixture, stub } = render(response(dailyCandles(40)));
      const component = linked(fixture);
      component.programmatic = false;
      let flagged: boolean | null = null;
      const original = component.series.setData.bind(component.series);
      vi.spyOn(component.series, 'setData').mockImplementation((points: unknown) => {
        flagged = component.programmatic;
        original(points);
      });
      stub.data.set(response([...augustCandles(), ...dailyCandles(40)]));
      fixture.detectChanges();
      expect(flagged).toBe(true);
    });

    it('moves to a preset window under the flag, once per seq', () => {
      const { fixture, stub } = render(response(dailyCandles(40)));
      const component = linked(fixture);
      let flagged: boolean | null = null;
      const move = vi.spyOn(linkScale(fixture), 'setVisibleLogicalRange')
        .mockImplementation(() => { flagged = component.programmatic; });
      fixture.componentRef.setInput('target', { window: SEP_3_TO_6, seq: 1 });
      fixture.detectChanges();
      expect(move).toHaveBeenCalledTimes(1);
      expect(move.mock.calls[0][0]).toEqual({ from: expect.closeTo(1.6), to: expect.closeTo(4.4) });
      expect(flagged).toBe(true);

      stub.data.set(response(dailyCandles(40)));
      fixture.detectChanges();
      expect(move).toHaveBeenCalledTimes(1);
      fixture.componentRef.setInput('target', { window: SEP_3_TO_6, seq: 2 });
      fixture.detectChanges();
      expect(move).toHaveBeenCalledTimes(2);
    });

    describe('a preset narrower than the capped chart (v277 §3.3)', () => {
      const shown = (fixture: { componentInstance: EquityCandles }) => fixture.componentInstance['inWindow']().map((c) => c.t);
      const asked = (fixture: ReturnType<typeof render>['fixture'], window: TimeWindow | null, seq = 1) => {
        fixture.componentRef.setInput('target', { window, seq });
        fixture.detectChanges();
      };
      const RECORDED = { recording_since: '2026-08-01T00:00:00Z' };

      it('reads out the span asked for, not the neighbours the 12px cap leaves on screen', () => {
        const { fixture } = render(response(dailyCandles(40)));
        asked(fixture, SEP_3_TO_6);
        linked(fixture).programmatic = true;
        at(fixture, 0, 39);
        expect(shown(fixture)).toEqual(['2026-09-03', '2026-09-04', '2026-09-05']);
      });

      it('reads out what is on screen once a hand moves the chart, and reports that window', () => {
        const { fixture } = render(response(dailyCandles(40)));
        asked(fixture, SEP_3_TO_6);
        const seen = emitted(fixture);
        userGesture(fixture);
        at(fixture, 9.6, 29.4);
        expect(shown(fixture)).toHaveLength(20);
        expect(seen).toEqual([{ from: '2026-09-10T22:00:00.000Z', to: '2026-09-30T22:00:00.000Z' }]);
      });

      it('steps a one-day preset down to the hours without a range event, and keeps judging that day', () => {
        const { fixture, stub } = render(response(dailyCandles(31), RECORDED));
        asked(fixture, W('2026-09-30T22:00:00.000Z', '2026-10-01T22:00:00.000Z'));
        expect(stub.calls.tf).toEqual(['4H']);
        const fourHours = hourlyCandles(24).filter((_, i) => i % 4 === 0);
        stub.data.set(response(fourHours, { tf: '4H', ...RECORDED }));
        fixture.detectChanges();
        expect(stub.calls.tf).toEqual(['4H', '1H']);
        stub.data.set(response(hourlyCandles(24), { tf: '1H', ...RECORDED }));
        fixture.detectChanges();
        expect(stub.calls.tf).toEqual(['4H', '1H']);
        expect(shown(fixture)).toHaveLength(24);
      });

      const clockAt = (iso: string): Provider[] => [{ provide: CLOCK, useValue: signal(Date.parse(iso)) }];

      it('counts a candle recorded after the preset was applied', () => {
        const { fixture, stub } = render(response(dailyCandles(40)), null, clockAt('2026-10-10T12:00:00Z'));
        asked(fixture, W('2026-10-07T22:00:00.000Z', '2026-10-10T22:00:00.000Z'));
        expect(shown(fixture)).toEqual(['2026-10-08', '2026-10-09', '2026-10-10']);
        stub.data.set(response(dailyCandles(41)));
        fixture.detectChanges();
        expect(shown(fixture)).toEqual(['2026-10-08', '2026-10-09', '2026-10-10', '2026-10-11']);
      });

      it('leaves a later candle out of a window that had already closed on the newest one', () => {
        const { fixture, stub } = render(response(dailyCandles(40)), null, clockAt('2026-10-20T12:00:00Z'));
        asked(fixture, W('2026-10-07T22:00:00.000Z', '2026-10-10T22:00:00.000Z'));
        stub.data.set(response(dailyCandles(41)));
        fixture.detectChanges();
        expect(shown(fixture)).toEqual(['2026-10-08', '2026-10-09', '2026-10-10']);
      });

      it('forgets the span for all history and for an interval picked by hand', () => {
        const { fixture, stub } = render(response(dailyCandles(40)));
        asked(fixture, SEP_3_TO_6);
        asked(fixture, null, 2);
        at(fixture, 0, 39);
        expect(shown(fixture)).toHaveLength(40);
        asked(fixture, SEP_3_TO_6, 3);
        fixture.componentInstance['onTimeframe']('1W');
        stub.data.set(response(['2026-08-31', '2026-09-07', '2026-09-14'].map((t) => candle(t)), { tf: '1W' }));
        fixture.detectChanges();
        at(fixture, 0, 2);
        expect(shown(fixture)).toEqual(['2026-08-31', '2026-09-07', '2026-09-14']);
      });
    });

    it('pages in older history before moving to a window that opens before it', () => {
      const { fixture, stub } = render(response(dailyCandles(40)));
      stub.hasMore.set(true);
      const move = vi.spyOn(linkScale(fixture), 'setVisibleLogicalRange').mockImplementation(() => {});
      fixture.componentRef.setInput('target',
        { window: W('2026-07-31T22:00:00.000Z', '2026-09-02T22:00:00.000Z'), seq: 1 });
      fixture.detectChanges();
      expect(stub.calls.loadOlder).toBe(1);
      expect(move).not.toHaveBeenCalled();

      // The older page lands and was the last one.
      stub.hasMore.set(false);
      stub.data.set(response([...augustCandles(), ...dailyCandles(40)]));
      fixture.detectChanges();
      expect(move).toHaveBeenCalledTimes(1);
      expect(move.mock.calls[0][0]).toEqual({ from: expect.closeTo(-0.4), to: expect.closeTo(32.4) });
    });

    it('pages to the start for all history, then fits', () => {
      const { fixture, stub } = render(response(dailyCandles(40)));
      stub.hasMore.set(true);
      const fit = vi.spyOn(linkScale(fixture), 'fitContent');
      fixture.componentRef.setInput('target', { window: null, seq: 1 });
      fixture.detectChanges();
      expect(stub.calls.loadOlder).toBe(1);
      expect(fit).not.toHaveBeenCalled();
      stub.hasMore.set(false);
      fixture.detectChanges();
      expect(fit).toHaveBeenCalledTimes(1);
    });

    it('shows what is loaded when the older page failed, and waits while one is in flight', () => {
      const { fixture, stub } = render(response(dailyCandles(40)));
      const move = vi.spyOn(linkScale(fixture), 'setVisibleLogicalRange').mockImplementation(() => {});
      stub.hasMore.set(true);
      stub.pageLoading.set(true);
      fixture.componentRef.setInput('target',
        { window: W('2026-07-31T22:00:00.000Z', '2026-09-02T22:00:00.000Z'), seq: 1 });
      fixture.detectChanges();
      expect([stub.calls.loadOlder, move.mock.calls.length]).toEqual([0, 0]);

      stub.pageLoading.set(false);
      stub.pageError.set(true);
      fixture.detectChanges();
      expect(stub.calls.loadOlder).toBe(0);
      expect(move).toHaveBeenCalledTimes(1);
    });

    it('keeps a failed page paused through preset and user callbacks until Retry', () => {
      const { fixture, stub, el } = render(response(dailyCandles(40)));
      vi.spyOn(stub, 'loadOlder').mockImplementation(() => {
        stub.calls.loadOlder += 1;
        stub.pageError.set(false);
        stub.pageLoading.set(true);
      });
      vi.spyOn(linkScale(fixture), 'setVisibleLogicalRange').mockImplementation(() => {
        fixture.componentInstance['onVisibleRange']({ from: -0.4, to: 1.4 });
      });
      stub.hasMore.set(true);
      stub.pageError.set(true);
      fixture.componentRef.setInput('target', {
        window: W('2026-07-31T22:00:00.000Z', '2026-09-02T22:00:00.000Z'), seq: 1,
      });
      fixture.detectChanges();
      expect(stub.calls.loadOlder).toBe(0);
      expect(stub.pageError()).toBe(true);

      userGesture(fixture);
      at(fixture, 0, 19);
      expect(stub.calls.loadOlder).toBe(0);
      const retry = el.querySelector<HTMLButtonElement>('.page-error button')!;
      retry.click();
      fixture.detectChanges();
      expect(stub.calls.loadOlder).toBe(1);
      expect(stub.pageLoading()).toBe(true);
      expect(el.querySelector('.page-error')).toBeNull();
    });

    it('retries a hidden target on resize, under the flag and only once', () => {
      // Others observe too (sb-segmented, the chart library): fire only the chart host's.
      const observed = new Map<Element, () => void>();
      class FakeObserver {
        constructor(private readonly cb: () => void) {}
        observe(target: Element): void { observed.set(target, this.cb); }
        disconnect(): void {}
      }
      vi.stubGlobal('ResizeObserver', FakeObserver);
      widthSpy.mockReturnValue(0);
      try {
        const { fixture } = render(response(dailyCandles(40)));
        const component = linked(fixture);
        const seen = emitted(fixture);
        const move = vi.spyOn(linkScale(fixture), 'setVisibleLogicalRange')
          .mockImplementation(() => {
            expect(component.programmatic).toBe(true);
            fixture.componentInstance['onVisibleRange']({ from: 1.6, to: 4.4 });
          });
        fixture.componentRef.setInput('target', { window: SEP_3_TO_6, seq: 1 });
        fixture.detectChanges();
        expect(move).not.toHaveBeenCalled();
        widthSpy.mockReturnValue(600);
        observed.get(fixture.componentInstance['host']().nativeElement)!();
        observed.get(fixture.componentInstance['host']().nativeElement)!();
        expect(move).toHaveBeenCalledTimes(1);
        expect(seen).toEqual([]);
      } finally {
        vi.unstubAllGlobals();
      }
    });

    it('asks the scope owner to go back to today when Latest is pressed, with a target bound', () => {
      const { fixture, el } = render(response(dailyCandles(40)));
      fixture.componentRef.setInput('target', { window: SEP_3_TO_6, seq: 1 });
      const resets: number[] = [];
      fixture.componentInstance.viewReset.subscribe(() => resets.push(1));
      const scroll = vi.spyOn(linkScale(fixture), 'scrollToRealTime').mockImplementation(() => {});
      userGesture(fixture);
      at(fixture, 0, 19);
      el.querySelector<HTMLButtonElement>('button.reset')!.click();
      expect(resets).toHaveLength(1);
      // The target's new seq moves the chart; the component does not also scroll.
      expect(scroll).not.toHaveBeenCalled();
    });

    it('falls back to the newest candles when no loaded candle meets the window', () => {
      const { fixture } = render(response(dailyCandles(40)));
      const latest = vi.spyOn(linkScale(fixture), 'scrollToRealTime').mockImplementation(() => {});
      fixture.componentRef.setInput('target',
        { window: W('2026-11-30T23:00:00.000Z', '2026-12-01T23:00:00.000Z'), seq: 1 });
      fixture.detectChanges();
      expect(latest).toHaveBeenCalledTimes(1);
    });
  });

  it('never shows a flat candle, and hover indexes only the drawn ones', () => {
    const flatBar = candle('2026-10-19', { o: 110, h: 110, l: 110, c: 110, change: 0, change_pct: 0 });
    const { fixture, el } = render(response([MIXED[0], flatBar, MIXED[2]]));
    const shown = fixture.componentInstance['candles']();
    expect(shown.map((c) => c.t)).toEqual(['2026-10-16', '2026-10-20']);
    fixture.componentInstance['onCrosshair']({ logical: 1 });
    fixture.detectChanges();
    expect(readout(el)[0]).toBe('Oct 20, 2026');
  });

  it('shows the empty state when every candle is flat', () => {
    const flatBar = candle('2026-10-19', { o: 110, h: 110, l: 110, c: 110, change: 0, change_pct: 0 });
    const { fixture } = render(response([flatBar]));
    expect(fixture.componentInstance['state']()).toBe('empty');
  });

  it('reads out the hovered candle, its change toned by sign', () => {
    const { fixture, el } = render(response(MIXED));
    fixture.componentInstance['onCrosshair']({ logical: 2 });
    fixture.detectChanges();
    const parts = readout(el);
    expect(parts[0]).toBe('Oct 20, 2026');
    expect(parts).toContain('C 112.00');
    expect(parts).toContain('+7.00 €');
    expect(parts).toContain('+6.67% vs prev close');
    expect(parts).toContain('Open + closed');
    expect(parts).toContain('2 positions not counted');
    expect(tones(el)[parts.indexOf('+7.00 €')]).toBe('pos');
    expect(tones(el)[parts.indexOf('C 112.00')]).toBe('neutral');
  });

  it('summarises the visible range when nothing is hovered', () => {
    const { fixture, el } = render(response(MIXED));
    at(fixture, 0, 2);
    expect(readout(el)).toEqual([
      'Equity change +12.00 € (+12.00%)', 'High 120.00', 'Low 90.00',
      'Max drawdown within range −4.55%',
    ]);
    expect(tones(el)).toEqual(['pos', 'neutral', 'neutral', 'neg']);
  });

  it('falls back to the latest candle with no buckets in view and clears the baseline', () => {
    const { fixture, el } = render(response(MIXED));
    at(fixture, 1, 2);
    expect(fixture.componentInstance['baseline']?.current()?.value).toBe(110);
    at(fixture, 10, 12);
    expect(readout(el)[0]).toBe('Oct 20, 2026');
    expect(readout(el)).toContain('C 112.00');
    expect(fixture.componentInstance['baseline']?.current()).toBeNull();
  });

  it('explains the percentage in a tooltip', () => {
    const { fixture, el } = render(response(MIXED));
    fixture.componentInstance['onCrosshair']({ logical: 2 });
    fixture.detectChanges();
    const pctPart = [...el.querySelectorAll('.readout .part')]
      .find((p) => p.textContent!.includes('vs prev close'))!;
    expect(pctPart.hasAttribute('title')).toBe(false);
    const tip = el.querySelector('.readout sb-hint [role="tooltip"]')!.textContent!.trim();
    expect(tip).toContain("Change from the previous candle's close, not a return on capital.");
    expect(tip).toContain('gross of commissions and slippage, pre-tax');   // A4 audit
  });

  it('follows the crosshair, and returns to the range summary when it leaves', () => {
    const { fixture, el } = render(response(MIXED));
    at(fixture, 0, 2);
    fixture.componentInstance['onCrosshair']({ logical: 1 });
    fixture.detectChanges();
    expect(readout(el)[0]).toBe('Oct 19, 2026');
    expect(readout(el)).toContain('approx');
    expect(tones(el)[readout(el).indexOf('−5.00 €')]).toBe('neg');

    fixture.componentInstance['onCrosshair']({ logical: undefined });
    fixture.detectChanges();
    expect(readout(el)[0]).toBe('Equity change +12.00 € (+12.00%)');
  });

  it('draws rebuilt candles hollow, with the outer-bounds caption and the seam', () => {
    const { fixture, el } = render(response(MIXED));
    // jsdom lays the chart out at 0px, so whatever range it reports is not a
    // real viewport: clear it, as before the first range event.
    fixture.componentInstance['visible'].set(null);
    fixture.detectChanges();
    const data = fixture.componentInstance['seriesData']();
    expect(data[0].color).toBe('transparent');
    expect(data[1].color).toBe('transparent');
    expect(data[2].color).toBeUndefined();
    expect(el.querySelector('.caption')?.textContent?.trim())
      .toBe('Before Oct 20, 2026: rebuilt from daily bars — ranges are outer bounds');
    const seam = fixture.componentInstance['seam']?.current();
    expect(seam?.label).toBe('Recording started');
    expect(seam?.time).toBe('2026-10-20');
  });

  it('hides the caption once the rebuilt candles scroll out of view', () => {
    const { fixture, el } = render(response(MIXED));
    fixture.componentInstance['visible'].set({ from: 2, to: 2 });
    fixture.detectChanges();
    expect(el.querySelector('.caption')).toBeNull();
  });

  it('shows no caption and no seam when every candle was recorded', () => {
    const { fixture, el } = render(response([candle('2026-10-20'), candle('2026-10-21')]));
    expect(el.querySelector('.caption')).toBeNull();
    expect(fixture.componentInstance['seam']?.current()).toBeNull();
  });

  it('shows the hourly empty state with the recording date, never an empty axis', () => {
    const { fixture, el } = render(response([], { tf: '1H' }));
    expect(fixture.componentInstance['state']()).toBe('empty');
    expect(el.querySelector('sb-async')?.textContent)
      .toContain('No hourly samples yet — recording started Oct 20, 2026');
    expect(el.querySelector('.chart')?.classList.contains('hidden')).toBe(true);
  });

  it('shows the loading skeleton before the first answer', () => {
    const { fixture, el } = render(null);
    expect(fixture.componentInstance['state']()).toBe('loading');
    expect(el.querySelector('sb-async')?.getAttribute('aria-busy')).toBe('true');
  });

  it('offers a retry on error that reloads the store', () => {
    const { el, stub } = render(null, 'Equity candles could not be loaded.');
    const retry = [...el.querySelectorAll('button')].find((b) => b.textContent!.trim() === 'Retry')!;
    retry.click();
    expect(stub.calls.load).toBe(1);
  });

  it('puts the readout on the toggle buttons\' text line on desktop (v246 §A2: last baseline, the fields\' first line is a caption)', () => {
    const sourceCss = componentCss('app/workspaces/dashboard/panels/equity-candles.ts');
    expect(ruleBody(sourceCss, '.toolbar, .readout')).toBe('align-self: last baseline;');
  });

  it('carries no "Paper account" caption under the readout (dropped 2026-10-23)', () => {
    const { fixture, el } = render(response(MIXED));
    at(fixture, 0, 2);
    expect(el.querySelector('.account')).toBeNull();
    expect(el.textContent).not.toContain('Paper account');
  });

  it('uses the currency it is given, not the API symbol', () => {
    const { fixture, el } = render(response(MIXED, { currency_symbol: '$' }));
    fixture.componentRef.setInput('currency', '£');
    fixture.detectChanges();
    at(fixture, 0, 2);
    expect(readout(el)[0]).toContain('+12.00 £');
  });

  function buttons(el: HTMLElement, group: string): HTMLButtonElement[] {
    return [...el.querySelectorAll<HTMLButtonElement>(`[aria-label="${group}"] button`)];
  }

  it('offers the four timeframes with the stored one pressed', () => {
    const { el } = render(response(MIXED));
    const chips = buttons(el, 'Candle interval');
    expect(chips.map((b) => b.textContent!.trim())).toEqual(['1H', '4H', '1D', '1W']);
    expect(chips.find((b) => b.getAttribute('aria-pressed') === 'true')?.textContent?.trim()).toBe('1D');
  });

  it('switches timeframe through the store', () => {
    const { fixture, el, stub } = render(response(MIXED));
    buttons(el, 'Candle interval').find((b) => b.textContent!.trim() === '1W')!.click();
    fixture.detectChanges();
    expect(stub.calls.tf).toEqual(['1W']);
    expect(buttons(el, 'Candle interval').find((b) => b.getAttribute('aria-pressed') === 'true')
      ?.textContent?.trim()).toBe('1W');
  });

  it('offers the two bases by name and switches through the store', () => {
    const { fixture, el, stub } = render(response(MIXED));
    const toggle = buttons(el, 'Trades counted');
    expect(toggle.map((b) => b.textContent!.trim())).toEqual(['Open + closed', 'Closed trades only']);
    toggle[1].click();
    fixture.detectChanges();
    expect(stub.calls.basis).toEqual(['realized']);
  });

  it('keeps the controls when there is nothing to draw', () => {
    const { el } = render(response([], { tf: '1H' }));
    expect(buttons(el, 'Candle interval').length).toBe(4);
    expect(buttons(el, 'Trades counted').length).toBe(2);
  });

  it('fits the view once, only after the host has a width (first load)', () => {
    // Others observe too (sb-segmented, the chart library): fire only the chart host's.
    const observed = new Map<Element, () => void>();
    class FakeObserver {
      constructor(private readonly cb: () => void) {}
      observe(target: Element): void { observed.set(target, this.cb); }
      disconnect(): void {}
    }
    vi.stubGlobal('ResizeObserver', FakeObserver);
    let width = 0;
    const widthSpy = vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(() => width);
    try {
      const { fixture, stub } = render(response(MIXED));
      const fit = vi.spyOn(
        (fixture.componentInstance as unknown as { chart: { timeScale(): { fitContent(): void } } })
          .chart.timeScale(), 'fitContent');
      stub.data.set(response(MIXED));
      fixture.detectChanges();
      expect(fit).not.toHaveBeenCalled();
      width = 600;
      observed.get(fixture.componentInstance['host']().nativeElement)!();
      observed.get(fixture.componentInstance['host']().nativeElement)!();
      expect(fit).toHaveBeenCalledTimes(1);
    } finally {
      widthSpy.mockRestore();
      vi.unstubAllGlobals();
    }
  });
  it('draws the baseline at the first in-window open, washed pos above and neg below', () => {
    const { fixture } = render(response(MIXED));
    at(fixture, 1, 2);
    const base = fixture.componentInstance['baseline']?.current();
    expect(base?.value).toBe(110);
    expect(base?.above).toBe(token('--pos-soft'));
    expect(base?.below).toBe(token('--neg-soft'));
    expect(base?.line).toBe(token('--text-muted'));
  });

  it('asks for older history near the left edge, once, only while there is more', () => {
    const { fixture, stub } = render(response(MIXED));
    const loadOlder = vi.spyOn(stub, 'loadOlder');
    stub.hasMore.set(false);
    at(fixture, 1, 2);
    expect(loadOlder).not.toHaveBeenCalled();

    stub.hasMore.set(true);
    at(fixture, 1, 2);
    expect(loadOlder).toHaveBeenCalledTimes(1);

    stub.pageLoading.set(true);
    at(fixture, 0, 2);
    expect(loadOlder).toHaveBeenCalledTimes(1);
  });

  it('keeps the candles and offers a retry when a history page fails', () => {
    const { fixture, el, stub } = render(response(MIXED));
    const loadOlder = vi.spyOn(stub, 'loadOlder');
    stub.pageError.set(true);
    fixture.detectChanges();
    const note = el.querySelector('.page-error')!;
    expect(note.textContent).toContain("Couldn't load earlier history");
    expect(fixture.componentInstance['state']()).toBe('chart');
    note.querySelector('button')!.click();
    expect(loadOlder).toHaveBeenCalledTimes(1);
    // The stub has no HTTP lifecycle: model the retry succeeding before paging resumes.
    stub.pageError.set(false);
    stub.hasMore.set(true);
    at(fixture, 0, 2);
    expect(loadOlder).toHaveBeenCalledTimes(2);
  });

  it('reports leaving the live edge and offers Latest, which scrolls back when no scope owner is bound', () => {
    const { fixture, el, stub } = render(response(MIXED));
    // vi.spyOn calls through, so the stub's atLiveEdge follows what the component reports.
    const setEdge = vi.spyOn(stub, 'setAtLiveEdge');
    at(fixture, 0, 0);
    expect(setEdge).toHaveBeenLastCalledWith(false);
    expect(stub.atLiveEdge()).toBe(false);
    const scroll = vi.spyOn(
      (fixture.componentInstance as unknown as { chart: { timeScale(): { scrollToRealTime(): void } } })
        .chart.timeScale(), 'scrollToRealTime');
    const latest = [...el.querySelectorAll('button')].find((b) => b.textContent!.includes('Latest'))!;
    latest.click();
    expect(scroll).toHaveBeenCalledTimes(1);

    stub.setAtLiveEdge(true);
    fixture.detectChanges();
    expect([...el.querySelectorAll('button')].some((b) => b.textContent!.includes('Latest'))).toBe(false);
  });

  describe('Latest button, like the TradingView reset', () => {
    type PriceScale = { applyOptions(o: { autoScale: boolean }): void; options(): { autoScale: boolean } };
    const priceScale = (fixture: { componentInstance: EquityCandles }) =>
      (fixture.componentInstance as unknown as { chart: { priceScale(id: string): PriceScale } })
        .chart.priceScale('right');
    const latestButton = (el: HTMLElement) => el.querySelector<HTMLButtonElement>('button.reset');

    it('is hidden while the chart sits at its default view', () => {
      const { fixture, el } = render(response(MIXED));
      fixture.detectChanges();
      expect(latestButton(el)).toBeNull();
    });

    it('appears after the partner pans or zooms the time axis, even at the newest candle', () => {
      const { fixture, el } = render(response(dailyCandles(40)));
      userGesture(fixture);
      at(fixture, 20, 39);
      expect(latestButton(el)).not.toBeNull();
      expect(latestButton(el)!.textContent).toContain('Latest');
    });

    it('does not appear for a move the component made itself', () => {
      const { fixture, el } = render(response(dailyCandles(40)));
      linked(fixture).programmatic = true;
      at(fixture, 20, 39);
      expect(latestButton(el)).toBeNull();
    });

    it('appears after a vertical scroll turned the price axis auto-fit off', () => {
      const { fixture, el } = render(response(dailyCandles(40)));
      priceScale(fixture).applyOptions({ autoScale: false });
      el.querySelector('.stage')!.dispatchEvent(new Event('pointerup', { bubbles: true }));
      fixture.detectChanges();
      expect(latestButton(el)).not.toBeNull();
    });

    it('puts the price axis back on auto-fit, hides itself and asks for Today when pressed', () => {
      const { fixture, el } = render(response(dailyCandles(40)));
      const resets: number[] = [];
      fixture.componentInstance.viewReset.subscribe(() => resets.push(1));
      userGesture(fixture);
      at(fixture, 20, 39);
      priceScale(fixture).applyOptions({ autoScale: false });
      el.querySelector('.stage')!.dispatchEvent(new Event('pointerup', { bubbles: true }));
      fixture.detectChanges();

      latestButton(el)!.click();
      fixture.detectChanges();
      expect(priceScale(fixture).options().autoScale).toBe(true);
      expect(resets).toHaveLength(1);
      expect(latestButton(el)).toBeNull();
    });

    it('is not offered while the chart has no candles to move', () => {
      const { el } = render(response([]));
      expect(latestButton(el)).toBeNull();
    });
  });

  it('never moves the viewport on a scan refresh while the past is in view', () => {
    const widthSpy = vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(() => 600);
    try {
      const { fixture, stub } = render(response(MIXED));
      const scale = (fixture.componentInstance as unknown as {
        chart: { timeScale(): { fitContent(): void; scrollToRealTime(): void } } }).chart.timeScale();
      const fit = vi.spyOn(scale, 'fitContent');
      const scroll = vi.spyOn(scale, 'scrollToRealTime');
      stub.setAtLiveEdge(false);
      stub.data.set(response([...MIXED, candle('2026-10-21', { o: 112, c: 115 })]));
      fixture.detectChanges();
      expect(fit).not.toHaveBeenCalled();
      expect(scroll).not.toHaveBeenCalled();
    } finally {
      widthSpy.mockRestore();
    }
  });
  describe('auto timeframe (v181 §3)', () => {
    afterEach(() => vi.useRealTimers());

    it('steps up past 250 visible bars and restores the same span on the new candles', () => {
      const widthSpy = vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(() => 600);
      try {
        const { fixture, stub } = render(response(hourlyCandles(300), { tf: '1H' }));
        at(fixture, 0, 299);
        expect(stub.calls.tf).toEqual(['4H']);

        const scale = scaleOf(fixture);
        const restore = vi.spyOn(scale, 'setVisibleRange').mockImplementation(() => {});
        const fit = vi.spyOn(scale, 'fitContent');
        stub.data.set(response(hourlyCandles(80), { tf: '4H' }));
        fixture.detectChanges();
        const from = Date.UTC(2026, 9, 1) / 1000;
        expect(restore).toHaveBeenCalledWith({ from, to: from + 300 * 3600 - 1 });
        expect(fit).not.toHaveBeenCalled();
      } finally {
        widthSpy.mockRestore();
      }
    });

    it('steps down below 15 visible bars', () => {
      const { fixture, stub } = render(
        response(dailyCandles(40), { tf: '1D', recording_since: '2026-08-01T13:30:00Z' }));
      at(fixture, 0, 9);
      expect(stub.calls.tf).toEqual(['4H']);
    });

    it('holds at the edge of history, where no intraday candles exist', () => {
      const { fixture, stub } = render(
        response(dailyCandles(40), { tf: '1D', recording_since: '2026-10-01T13:30:00Z' }));
      at(fixture, 0, 9);
      expect(stub.calls.tf).toEqual([]);
    });

    it('holds between 15 and 250 bars', () => {
      const { fixture, stub } = render(response(dailyCandles(40), { tf: '1D' }));
      at(fixture, 0, 39);
      expect(stub.calls.tf).toEqual([]);
    });

    it('takes one step at a time while the new candles load', () => {
      const { fixture, stub } = render(response(hourlyCandles(300), { tf: '1H' }));
      at(fixture, 0, 299);
      at(fixture, 0, 298);
      expect(stub.calls.tf).toEqual(['4H']);
    });

    it('drops a pending restore when the partner picks a timeframe by hand', () => {
      const { fixture, stub } = render(response(hourlyCandles(300), { tf: '1H' }));
      at(fixture, 0, 299);
      fixture.componentInstance['onTimeframe']('1D');
      expect(fixture.componentInstance['pendingSpan']).toBeNull();
      expect(stub.calls.tf).toEqual(['4H', '1D']);
    });
  });

  describe('programmatic moves (v181 §1, §7)', () => {
    afterEach(() => vi.useRealTimers());

    it('holds the flag through the chart\'s next paint, then releases it', () => {
      // Only the settle timer is under test; jsdom has no canvas paint context.
      vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
      const { fixture } = render(response(MIXED));
      const component = fixture.componentInstance as unknown as {
        programmatic: boolean; moveProgrammatically(fn: () => void): void };
      let inside = false;
      component.moveProgrammatically(() => (inside = component.programmatic));
      expect(inside).toBe(true);
      expect(component.programmatic).toBe(true);
      vi.advanceTimersByTime(99);
      expect(component.programmatic).toBe(true);
      vi.advanceTimersByTime(1);
      expect(component.programmatic).toBe(false);
    });

    it('keeps the flag while the chart animates a programmatic move, one frame at a time', () => {
      // lightweight-charts glides a moved range over many frames; every frame is a
      // range event, and the quiet gap between two of them is under the settle.
      vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
      const { fixture } = render(response(MIXED));
      const component = fixture.componentInstance as unknown as {
        programmatic: boolean; moveProgrammatically(fn: () => void): void };
      const emitted: unknown[] = [];
      fixture.componentInstance.rangeChange.subscribe((range) => emitted.push(range));
      component.moveProgrammatically(() => undefined);
      for (let frame = 0; frame < 20; frame++) {
        vi.advanceTimersByTime(60);
        at(fixture, 0, 3 + frame);
      }
      expect(component.programmatic).toBe(true);
      expect(emitted).toEqual([]);
      vi.advanceTimersByTime(100);
      expect(component.programmatic).toBe(false);
    });

    it('fits a new timeframe under the flag', () => {
      const widthSpy = vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(() => 600);
      try {
        const { fixture, stub } = render(response(MIXED));
        const component = fixture.componentInstance as unknown as { programmatic: boolean };
        let flagged: boolean | null = null;
        vi.spyOn(scaleOf(fixture), 'fitContent').mockImplementation(() => (flagged = component.programmatic));
        stub.data.set(response(MIXED, { tf: '1W' }));
        fixture.detectChanges();
        expect(flagged).toBe(true);
      } finally {
        widthSpy.mockRestore();
      }
    });
  });

  describe('follows the theme (v225)', () => {
    // jsdom resolves token() against the flat Trading desk fixture (test-setup.ts);
    // the Navy ground is layered here the way _tokens.scss layers it.
    // v246: the shared theme writes axis text in --text-secondary, so Navy layers that ink too.
    const NAVY_TEXT_SECONDARY = resolveTokenIn('navy', '--text-secondary');
    const NAVY_CSS = ':root[data-theme="navy"]{--surface:#0c1424;--text-muted:#9fb0c8;--text-faint:#5f6f8a;'
      + `--text-secondary:${NAVY_TEXT_SECONDARY}}`;
    let style: HTMLStyleElement;
    type Internals = {
      chart: { applyOptions(o: unknown): void; options(): { timeScale: { timeVisible: boolean } } };
      series: { applyOptions(o: unknown): void };
      seam: { current(): { label: string; color: string; textColor: string } | null } | null;
      baseline: { current(): { line: string } | null } | null;
    };
    const internals = (fixture: { componentInstance: EquityCandles }) => fixture.componentInstance as unknown as Internals;

    beforeEach(() => {
      style = document.createElement('style');
      style.textContent = NAVY_CSS;
      document.head.appendChild(style);
    });

    afterEach(() => style.remove());

    async function flip(fixture: { detectChanges(): void; whenStable(): Promise<unknown> }, theme: 'desk' | 'navy') {
      TestBed.inject(ThemeService).set(theme);
      fixture.detectChanges();
      await fixture.whenStable();
      fixture.detectChanges();
    }

    it('re-applies the chart ground and the candle colours, and keeps the intraday time axis', async () => {
      const { fixture } = render(response(hourlyCandles(30), { tf: '1H' }));
      const component = internals(fixture);
      const applied = vi.spyOn(component.chart, 'applyOptions');
      const series = vi.spyOn(component.series, 'applyOptions');

      await flip(fixture, 'navy');

      expect(applied).toHaveBeenCalledWith(expect.objectContaining({
        layout: expect.objectContaining({ background: { color: '#0c1424' }, textColor: NAVY_TEXT_SECONDARY }),
      }));
      expect(series).toHaveBeenCalledWith(expect.objectContaining({
        upColor: chartPalette().up, downColor: chartPalette().down, wickUpColor: chartPalette().up,
      }));
      expect(component.chart.options().timeScale.timeVisible).toBe(true);
    });

    it('redraws the seam and the baseline in the new inks', async () => {
      const { fixture } = render(response(MIXED));
      at(fixture, 0, 2);
      await flip(fixture, 'navy');
      at(fixture, 0, 2);
      const component = internals(fixture);
      expect(component.seam!.current()).toMatchObject({ label: 'Recording started', color: '#5f6f8a', textColor: '#9fb0c8' });
      expect(component.baseline!.current()).toMatchObject({ line: '#9fb0c8' });
    });

    it('returns to the Trading desk inks when flipped back', async () => {
      const { fixture } = render(response(MIXED));
      const deskFaint = token('--text-faint');
      await flip(fixture, 'navy');
      await flip(fixture, 'desk');
      expect(deskFaint).not.toBe('#5f6f8a');
      expect(internals(fixture).seam!.current()!.color).toBe(deskFaint);
    });
  });
});

/* -- v246 §A2 -- the Interval and Trades toggles in sb-field --------------- */

describe('sb-equity-candles toggles in sb-field (v246 §A2)', () => {
  const SOURCE = readFileSync(join(process.cwd(), 'src/app/workspaces/dashboard/panels/equity-candles.ts'), 'utf8');
  const SOURCE_CSS = componentCss('app/workspaces/dashboard/panels/equity-candles.ts');
  const fields = (el: HTMLElement) => [...el.querySelectorAll<HTMLElement>('.controls > sb-field')];
  const caption = (field: HTMLElement) => field.querySelector('.field-label')!.textContent!.trim();

  it('puts Interval and Trades each in one captioned sb-field, a whole row each on a phone', () => {
    const all = fields(render(response(MIXED)).el);
    expect(all.map(caption)).toEqual(['Interval', 'Trades']);
    for (const field of all) {
      expect(field.getAttribute('data-size')).toBe('auto');
      expect(field.classList).toContain('full-row');
      expect(field.querySelectorAll('.sb-label')).toHaveLength(1);
      expect(field.querySelectorAll('sb-segmented')).toHaveLength(1);
    }
  });

  it('names each group with a phrase that holds its caption (WCAG 2.5.3)', () => {
    const all = fields(render(response(MIXED)).el);
    const names = all.map((f) => f.querySelector('[role="group"]')!.getAttribute('aria-label')!);
    expect(names).toEqual(['Candle interval', 'Trades counted']);
    all.forEach((f, i) => expect(names[i].toLowerCase()).toContain(caption(f).toLowerCase()));
  });

  it('splits the four intervals evenly on a phone; the two-option Trades keeps its width', () => {
    const { el } = render(response(MIXED));
    expect(el.querySelector('sb-segmented.timeframe')!.classList).toContain('many');
    expect(el.querySelector('sb-segmented.basis')!.classList).not.toContain('many');
  });

  it('keeps both captioned toggles when there is nothing to draw', () => {
    expect(fields(render(response([], { tf: '1H' })).el).map(caption)).toEqual(['Interval', 'Trades']);
  });

  it('lines the fields up on their bottom edge; the field, not a page rule, takes the phone row', () => {
    expect(SOURCE_CSS).toMatch(/\.controls\s*\{[^}]*align-items:\s*flex-end;/);
    expect(SOURCE_CSS).not.toMatch(/\.controls\s*\{[^}]*align-items:\s*center;/);
    expect(SOURCE_CSS).not.toMatch(/\.controls sb-segmented/);
  });

  it('wraps both segmented groups of the toggle row in a field', () => {
    const row = SOURCE.slice(SOURCE.indexOf('<div chart-controls class="controls">'), SOURCE.indexOf('@if (readout().length)'));
    expect(row.match(/<sb-segmented\b/g)).toHaveLength(2);
    expect(row.match(/<sb-field\b/g)).toHaveLength(2);
  });

  it('sits on the shared chart toolbar, with no Fullscreen button (v277 correction 3)', () => {
    const { el } = render(response(MIXED));
    const bar = el.querySelector('sb-chart-toolbar.toolbar [role="toolbar"]')!;
    expect(bar.getAttribute('aria-label')).toBe('Chart controls');
    expect([...bar.children].map((c) => c.className)).toEqual(['controls']);
    expect([...bar.querySelectorAll('sb-segmented')].map((s) => s.classList[0])).toEqual(['timeframe', 'basis']);
    expect(bar.querySelector('button[aria-label="Fullscreen"]')).toBeNull();
  });

  it('gives the controls the whole bar, so they wrap on a phone instead of scrolling', () => {
    expect(SOURCE_CSS).toMatch(/\.controls\s*\{[^}]*flex:\s*1 1 auto;[^}]*flex-wrap:\s*wrap;/);
    expect(ruleBody(SOURCE_CSS, '.toolbar')).toContain('grid-area: controls;');
  });
});

describe('sb-equity-candles draws few candles as a line (v277 §3.3)', () => {
  type Inner = { chart: IChartApi; series: ISeriesApi<SeriesType> };
  const inner = (fixture: { componentInstance: EquityCandles }) => fixture.componentInstance as unknown as Inner;
  const kind = (fixture: { componentInstance: EquityCandles }) => inner(fixture).series.seriesType();
  const cap = (fixture: { componentInstance: EquityCandles }) => inner(fixture).chart.options().timeScale.maxBarSpacing;
  const load = (r: ReturnType<typeof render>, candles: EquityCandle[], over: Partial<EquityCandlesResponse> = {}) => {
    r.stub.data.set(response(candles, over));
    r.fixture.detectChanges();
  };
  let widthSpy: ReturnType<typeof vi.spyOn>;
  beforeEach(() => {
    widthSpy = vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(() => 600);
  });
  afterEach(() => {
    widthSpy.mockRestore();
    delete document.documentElement.dataset['theme'];
  });

  it('draws 11 loaded candles as a line of closes over the whole plot, and 12 as capped candles', () => {
    const { fixture } = render(response(dailyCandles(11)));
    expect(kind(fixture)).toBe('Line');
    expect(inner(fixture).series.data().map((row) => (row as { value: number }).value)).toEqual(Array(11).fill(110));
    expect(inner(fixture).series.options()).toMatchObject({ color: token('--accent'), priceLineVisible: false });
    expect(cap(fixture)).toBe(0);
    TestBed.resetTestingModule();
    const full = render(response(dailyCandles(12))).fixture;
    expect(kind(full)).toBe('Candlestick');
    expect(cap(full)).toBe(CANDLE_MAX_BAR_SPACING);
  });

  it('holds on every interval, and counts drawn candles: a flat one is none', () => {
    const r = render(response(hourlyCandles(5), { tf: '1H' }));
    expect(kind(r.fixture)).toBe('Line');
    load(r, dailyCandles(40));
    expect(kind(r.fixture)).toBe('Candlestick');
    const flat = candle('2026-10-30', { o: 100, h: 100, l: 100, c: 100, change: 0, change_pct: 0 });
    load(r, [...dailyCandles(11), flat], { tf: '1W' });
    expect(kind(r.fixture)).toBe('Line');
  });

  it('marks a single candle as a point', () => {
    const r = render(response(dailyCandles(1)));
    expect(inner(r.fixture).series.options()).toMatchObject({ pointMarkersVisible: true });
    load(r, dailyCandles(2));
    expect(inner(r.fixture).series.options()).toMatchObject({ pointMarkersVisible: false });
  });

  it('never swaps while the window moves, however few candles it shows', () => {
    const { fixture } = render(response(dailyCandles(40)));
    const before = inner(fixture).series;
    userGesture(fixture);
    at(fixture, 30, 33);
    expect(inner(fixture).series).toBe(before);
    expect(kind(fixture)).toBe('Candlestick');
  });

  it('keeps the shape when a load lands mid-pan, and swaps on the next one', () => {
    const r = render(response(dailyCandles(11)));
    linked(r.fixture).gesture = true;
    load(r, dailyCandles(40));
    expect(kind(r.fixture)).toBe('Line');
    expect(inner(r.fixture).series.data()).toHaveLength(40);
    linked(r.fixture).gesture = false;
    load(r, dailyCandles(41));
    expect(kind(r.fixture)).toBe('Candlestick');
  });

  it('keeps the seam, the baseline and the readout across a swap, and leaves one series', () => {
    const r = render(response(MIXED));
    expect(kind(r.fixture)).toBe('Line');
    expect(r.fixture.componentInstance['seam']?.current()?.time).toBe('2026-10-20');
    const removed = vi.spyOn(inner(r.fixture).chart, 'removeSeries');
    const attached = [r.fixture.componentInstance['seam']!, r.fixture.componentInstance['baseline']!]
      .map((primitive) => vi.spyOn(primitive, 'attached'));
    load(r, [...dailyCandles(20).map((c) => ({ ...c, approx: true })), candle('2026-10-20')]);
    expect(removed).toHaveBeenCalledTimes(1);
    expect(kind(r.fixture)).toBe('Candlestick');
    // current() answers from the stored spec, so only the attachment shows either one is drawn.
    for (const spy of attached) {
      expect(spy).toHaveBeenCalledTimes(1);
      expect(spy.mock.calls[0][0].series).toBe(inner(r.fixture).series);
    }
    expect(r.fixture.componentInstance['seam']?.current()?.time).toBe('2026-10-20');
    r.fixture.componentInstance['onCrosshair']({ logical: 20 });
    r.fixture.detectChanges();
    expect(readout(r.el)[0]).toBe('Oct 20, 2026');
    r.fixture.componentInstance['onCrosshair']({});
    at(r.fixture, 0, 20);
    expect(r.fixture.componentInstance['baseline']?.current()?.value).toBe(100);
  });

  it('lands the preset again after a swap on the same interval', () => {
    const r = render(response(dailyCandles(11)));
    r.fixture.componentRef.setInput('target', { window: SEP_3_TO_6, seq: 1 });
    r.fixture.detectChanges();
    const move = vi.spyOn(linkScale(r.fixture), 'setVisibleLogicalRange');
    load(r, dailyCandles(12));
    expect(kind(r.fixture)).toBe('Candlestick');
    expect(move).toHaveBeenCalledTimes(1);
    expect(r.fixture.componentInstance['inWindow']().map((c) => c.t)).toEqual(['2026-09-03', '2026-09-04', '2026-09-05']);
  });

  it('follows the theme and the phone rule as a line', async () => {
    const isPhone = signal(true);
    const { fixture } = render(response(dailyCandles(5)), null, [{ provide: ViewportService, useValue: {
      isPhone, isNarrow: signal(true), viewport: signal('xs'), listboxSelect: signal(false) } }]);
    expect(inner(fixture).series.options()).toMatchObject({ lastValueVisible: false });
    const style = document.createElement('style');
    style.textContent = ':root[data-theme="navy"]{--accent:#123456}';
    document.head.appendChild(style);
    try {
      TestBed.inject(ThemeService).set('navy');
      fixture.detectChanges();
      await fixture.whenStable();
      expect(inner(fixture).series.options()).toMatchObject({ color: '#123456' });
      expect(cap(fixture)).toBe(0);
    } finally {
      style.remove();
    }
  });
});

describe('sb-equity-candles on the shared chart theme (v246 §A3)', () => {
  type Internals = { chart: IChartApi; series: ISeriesApi<'Candlestick'> };
  const inner = (fixture: { componentInstance: EquityCandles }) => fixture.componentInstance as unknown as Internals;
  const at = (iso: string) => (Date.parse(iso) / 1000) as Time;

  /** A ViewportService stand-in whose phone flag the test moves. */
  function viewport(phone: boolean) {
    const isPhone = signal(phone);
    return { isPhone, provider: { provide: ViewportService, useValue: {
      isPhone, isNarrow: signal(phone), viewport: signal(phone ? 'xs' : 'lg'),
    } } };
  }

  beforeEach(() => TestBed.resetTestingModule());

  it('groups thousands on the price axis and signs a loss with the true minus', () => {
    const { fixture } = render(response(MIXED));
    const formatter = inner(fixture).series.priceFormatter();
    expect(formatter.format(997800)).toBe('997,800.00');
    expect(formatter.format(-1234.5)).toBe('−1,234.50');
  });

  it('takes the shared theme and still sizes itself', () => {
    const { fixture } = render(response(MIXED));
    const options = inner(fixture).chart.options();
    expect(options.layout.textColor).toBe(token('--text-secondary'));
    expect(options.autoSize).toBe(true);
    expect(options.layout.attributionLogo).toBe(false);
  });

  it('keeps the last-value tag from 640px up, with room above and below the candles', () => {
    const { fixture } = render(response(MIXED), null, [viewport(false).provider]);
    expect(inner(fixture).series.options().lastValueVisible).toBe(true);
    expect(inner(fixture).series.priceScale().options().scaleMargins).toEqual(CANDLE_SCALE_MARGINS);
  });

  it('drops the tag on a phone, where the balance above the chart states it, and follows a crossing', () => {
    const phone = viewport(true);
    const { fixture } = render(response(MIXED), null, [phone.provider]);
    expect(inner(fixture).series.options().lastValueVisible).toBe(false);
    phone.isPhone.set(false);
    fixture.detectChanges();
    expect(inner(fixture).series.options().lastValueVisible).toBe(true);
  });

  it('labels intraday ticks on whole hours only and leaves day ticks to the library', () => {
    expect(wholeTickLabel(at('2026-10-01T15:00:00Z'), TickMarkType.Time)).toBe('15:00');
    expect(wholeTickLabel(at('2026-10-01T09:00:00Z'), TickMarkType.Time)).toBe('09:00');
    expect(wholeTickLabel(at('2026-10-01T15:30:00Z'), TickMarkType.Time)).toBe('');
    // The repeated fall-back hour sits one second later and is still its whole hour.
    expect(wholeTickLabel(at('2026-10-25T01:00:01Z'), TickMarkType.TimeWithSeconds)).toBe('01:00');
    expect(wholeTickLabel(at('2026-10-01T00:00:00Z'), TickMarkType.DayOfMonth)).toBeNull();
    expect(wholeTickLabel('2026-10-01' as Time, TickMarkType.Time)).toBeNull();
  });

  it('keeps the whole-hour formatter and the intraday axis through a theme flip', async () => {
    const { fixture } = render(response(hourlyCandles(30), { tf: '1H' }));
    const chart = inner(fixture).chart;
    expect(chart.options().timeScale).toMatchObject({ tickMarkFormatter: wholeTickLabel });
    TestBed.inject(ThemeService).set('navy');
    fixture.detectChanges();
    await fixture.whenStable();
    expect(chart.options().timeScale).toMatchObject({ tickMarkFormatter: wholeTickLabel });
    expect(chart.options().timeScale.timeVisible).toBe(true);
  });
  it('keeps the leftmost tick label whole: the left edge is fixed, through render and a theme flip', async () => {
    const { fixture, stub } = render(response(dailyCandles(40)));
    const chart = inner(fixture).chart;
    expect(chart.options().timeScale.fixLeftEdge).toBe(true);
    stub.data.set(response(hourlyCandles(30), { tf: '1H' }));
    fixture.detectChanges();
    expect(chart.options().timeScale.fixLeftEdge).toBe(true);
    TestBed.inject(ThemeService).set('navy');
    fixture.detectChanges();
    await fixture.whenStable();
    expect(chart.options().timeScale.fixLeftEdge).toBe(true);
  });

  it('caps the candles at 12px through a refetch and a theme flip (v277 §3.3)', async () => {
    const { fixture, stub } = render(response(dailyCandles(40)));
    const cap = () => inner(fixture).chart.options().timeScale.maxBarSpacing;
    expect(cap()).toBe(CANDLE_MAX_BAR_SPACING);
    stub.data.set(response(hourlyCandles(30), { tf: '1H' }));
    fixture.detectChanges();
    expect(cap()).toBe(CANDLE_MAX_BAR_SPACING);
    TestBed.inject(ThemeService).set('navy');
    fixture.detectChanges();
    await fixture.whenStable();
    expect(cap()).toBe(CANDLE_MAX_BAR_SPACING);
  });
});
