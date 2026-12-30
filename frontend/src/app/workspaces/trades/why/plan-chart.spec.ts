import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import {
  DebugElement,
  Signal,
  WritableSignal,
  provideZonelessChangeDetection,
  signal,
} from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { provideRouter } from '@angular/router';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { EventStream } from '../../../api/event-stream';
import {
  authInterceptor,
  errorInterceptor,
  loadingInterceptor,
} from '../../../api/interceptors';
import { ChartResponse, JournalEntry, TradeRow } from '../../../api/models';
import { ChartStore } from '../../../stores/chart.store';
import { LiveValuesStore } from '../../../stores/live-values.store';
import { FakeLiveValues } from '../../../testing/fake-live-values';
import { installDialogPolyfill } from '../../../testing/dialog-polyfill';
import { installMatchMediaPolyfill } from '../../../testing/match-media-polyfill';
import { CLOCK } from '../../../ui/clock';
import { ChartToolbar } from '../../../ui/chart/chart-toolbar';
import { TradeChart } from '../../../ui/chart/trade-chart';
import { PlanChart, partialTime } from './plan-chart';

// PlanChart renders a real TradeChart once bars arrive, and lightweight-charts
// asks for matchMedia the moment a chart exists. See the polyfill for why.
installMatchMediaPolyfill();

class FakeEventStream {
  private readonly counters = new Map<string, WritableSignal<number>>();

  changes(name: string): Signal<number> {
    let counter = this.counters.get(name);
    if (!counter) {
      counter = signal(0);
      this.counters.set(name, counter);
    }
    return counter.asReadonly();
  }
}

const ID = '44444444-4444-4444-8444-444444444444';

const RESPONSE: ChartResponse = {
  ticker: 'AAPL',
  ohlcv: [
    { t: 1_767_312_000, o: 1, h: 2, l: 0.5, c: 1.5, v: 100 },
    { t: 1_767_398_400, o: 1.5, h: 2.5, l: 1, c: 2, v: 120 },
  ],
  indicators: {
    rsi: [null, 55],
    macd: { line: [null, 0.4], signal: [null, 0.2], hist: [null, 0.2] },
    kc: { upper: [null, 2.4], lower: [null, 0.6] },
  },
  volume_profile: [{ price: 1.5, volume: 220 }],
  levels: { entry: 1.4, stop: 1.1, target1: 2.2, target2: null, working_stop: 1.2 },
  overlays: [
    {
      side: 'target',
      source: 'EMA20',
      shape: { kind: 'curve', label: 'EMA20', points: [[1_767_312_000, 1.2]] },
    },
  ],
  notes: [],
  currency: '$',
};

describe('PlanChart', () => {
  let backend: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([]),
        provideHttpClient(
          withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor]),
        ),
        provideHttpClientTesting(),
        ChartStore,
        { provide: EventStream, useValue: new FakeEventStream() },
        { provide: LiveValuesStore, useClass: FakeLiveValues },
        { provide: CLOCK, useValue: signal(0) },
      ],
    });
    backend = TestBed.inject(HttpTestingController);
  });

  function mount(ticker: string | null, tradeId: string | null) {
    const fixture = TestBed.createComponent(PlanChart);
    fixture.componentRef.setInput('ticker', ticker);
    fixture.componentRef.setInput('tradeId', tradeId);
    fixture.detectChanges();
    return fixture;
  }

  const chartRequest = () =>
    backend.expectOne((req) => req.url === '/api/v1/market/chart/AAPL');

  it('hands a not_found to the container, so no retry is promised (v277 §2.5)', () => {
    const fixture = mount('AAPL', ID);
    chartRequest().flush({ error: { code: 'not_found', message: 'none' } }, { status: 404, statusText: 'Not Found' });
    fixture.detectChanges();

    expect((fixture.nativeElement as HTMLElement).querySelector('.empty-reason')?.textContent?.trim())
      .toBe('The server found nothing to chart for this request.');
  });

  it('loads the chart for its ticker and plan id', () => {
    mount('AAPL', ID);
    const request = chartRequest();
    expect(request.request.params.get('trade_id')).toBe(ID);
  });

  it('asks for nothing before the ticker is known', () => {
    mount(null, null);
    backend.expectNone((req) => req.url.startsWith('/api/v1/market/chart/'));
  });

  it('captions the chart with the ticker and the drawn methods', () => {
    const fixture = mount('AAPL', ID);
    chartRequest().flush(RESPONSE);
    fixture.detectChanges();
    const caption = (fixture.nativeElement as HTMLElement).querySelector('figcaption');
    expect(caption?.textContent).toContain("AAPL — daily, with this plan's levels · EMA20");
  });

  it('says so when the window has no bars', () => {
    const fixture = mount('AAPL', ID);
    chartRequest().flush({ ...RESPONSE, ohlcv: [] });
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).textContent)
      .toContain('No price history for this window');
  });

  it('offers a retry that re-issues the request after a failure', () => {
    const fixture = mount('AAPL', ID);
    chartRequest().flush(
      { error: { code: 'unavailable', message: 'nope' } },
      { status: 503, statusText: 'x' },
    );
    fixture.detectChanges();
    const retry = (fixture.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('.retry');
    expect(retry).toBeTruthy();

    retry!.click();
    fixture.detectChanges();
    chartRequest().flush(RESPONSE);
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).querySelector('.retry')).toBeNull();
  });

  const ROW = { id: ID, ticker: 'AAPL', status: 'CLOSED', entry: 1.4, risk_stop: 1.1 } as unknown as TradeRow;
  const JOURNAL = { trade_id: ID, mfe_r: 1, mae_r: 0.2 } as unknown as JournalEntry;
  const tradeChart = (fixture: ComponentFixture<PlanChart>) =>
    fixture.debugElement.query(By.directive(TradeChart)).componentInstance as TradeChart;

  it('passes the row, the journal and the TP1 time to the trade chart (v255 Handoff 8)', () => {
    const fixture = mount('AAPL', ID);
    fixture.componentRef.setInput('trade', ROW);
    fixture.componentRef.setInput('journal', JOURNAL);
    fixture.componentRef.setInput('partialAt', '2026-01-02T15:00:00Z');
    fixture.detectChanges();
    chartRequest().flush(RESPONSE);
    fixture.detectChanges();
    const chart = tradeChart(fixture);
    expect([chart.trade(), chart.journal(), chart.partialAt()]).toEqual([ROW, JOURNAL, '2026-01-02T15:00:00Z']);
    expect([chart.compact(), chart.chartKey()]).toEqual([false, 'trade']);
    expect((fixture.nativeElement as HTMLElement).querySelector<HTMLElement>('figure')!.style.height).toBe('520px');
  });

  it('draws the compact variant in a shorter frame under its own chart key (§1.6)', () => {
    const fixture = mount('AAPL', ID);
    fixture.componentRef.setInput('compact', true);
    fixture.detectChanges();
    const chart = tradeChart(fixture);
    expect([chart.compact(), chart.chartKey()]).toEqual([true, 'compact']);
    expect((fixture.nativeElement as HTMLElement).querySelector<HTMLElement>('figure')!.style.height).toBe('300px');
  });

  it('puts the toolbar over the full chart: the payload\'s layers, and a range pill reloads the window', () => {
    const fixture = mount('AAPL', ID);
    chartRequest().flush(RESPONSE);
    fixture.detectChanges();
    const bar = fixture.debugElement.query(By.directive(ChartToolbar)).componentInstance as ChartToolbar;
    expect([bar.chartKey(), bar.layers(), bar.range()])
      .toEqual(['trade', ['plan', 'rsi', 'macd', 'keltner', 'volumeProfile'], '6M']);
    bar.rangeChange.emit('1Y');
    fixture.detectChanges();
    const reload = backend.expectOne((req) => req.url === '/api/v1/market/chart/AAPL');
    expect(reload.request.params.get('window')).toBe('252');
  });

  it('has no toolbar in compact', () => {
    const fixture = mount('AAPL', ID);
    fixture.componentRef.setInput('compact', true);
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).querySelector('sb-chart-toolbar')).toBeNull();
  });

  describe('fullscreen (v255 §4, Handoff 12)', () => {
    const charts = (fixture: { debugElement: DebugElement }) =>
      fixture.debugElement.queryAll(By.directive(TradeChart)).map((d) => d.componentInstance as TradeChart);
    const toolbars = (fixture: { debugElement: DebugElement }) =>
      fixture.debugElement.queryAll(By.directive(ChartToolbar)).map((d) => d.componentInstance as ChartToolbar);

    it('opens a second chart, keeps the page chart instance, and Back closes only the fullscreen (Review Focus 3)', () => {
      installDialogPolyfill();
      const back = vi.spyOn(window.history, 'back').mockImplementation(() => undefined);
      const fixture = mount('AAPL', ID);
      chartRequest().flush(RESPONSE);
      fixture.detectChanges();
      const page = charts(fixture)[0];
      const canvas = (page as unknown as { chart: unknown }).chart;

      toolbars(fixture)[0].fullscreen.emit();
      fixture.detectChanges();
      const dialog = (fixture.nativeElement as HTMLElement).querySelector('sb-chart-fullscreen dialog') as HTMLDialogElement;
      expect(dialog.open).toBe(true);
      expect(charts(fixture)).toHaveLength(2);
      expect(charts(fixture)[0]).toBe(page);
      expect((page as unknown as { chart: unknown }).chart).toBe(canvas);
      expect(charts(fixture)[1].chartKey()).toBe('fullscreen');
      backend.expectNone((req) => req.url.startsWith('/api/v1/market/chart/'));

      window.dispatchEvent(new PopStateEvent('popstate', { state: null }));
      fixture.detectChanges();
      expect(dialog.open).toBe(false);
      expect(charts(fixture)).toEqual([page]);
      expect(back).not.toHaveBeenCalled();
      back.mockRestore();
    });

    it('gives the fullscreen its own toggles and no range pills; its ⤢ closes it', () => {
      installDialogPolyfill();
      const back = vi.spyOn(window.history, 'back').mockImplementation(() => undefined);
      const fixture = mount('AAPL', ID);
      chartRequest().flush(RESPONSE);
      fixture.detectChanges();
      toolbars(fixture)[0].fullscreen.emit();
      fixture.detectChanges();
      const inner = toolbars(fixture)[1];
      expect([inner.chartKey(), inner.layers(), inner.ranges()])
        .toEqual(['fullscreen', toolbars(fixture)[0].layers(), []]);
      inner.fullscreen.emit();
      fixture.detectChanges();
      expect(charts(fixture)).toHaveLength(1);
      back.mockRestore();
    });

    it('has no fullscreen in compact', () => {
      const fixture = mount('AAPL', ID);
      fixture.componentRef.setInput('compact', true);
      fixture.detectChanges();
      expect((fixture.nativeElement as HTMLElement).querySelector('sb-chart-fullscreen')).toBeNull();
    });
  });
  describe('live price pill (v255 §4)', () => {
    const lives = (fixture: { debugElement: DebugElement }) =>
      fixture.debugElement.queryAll(By.directive(TradeChart)).map((d) => (d.componentInstance as TradeChart).live());
    const withRow = (status: string | null, compact = false) => {
      const fixture = mount('AAPL', ID);
      fixture.componentRef.setInput('trade', status === null ? null : ({ ...ROW, status } as TradeRow));
      fixture.componentRef.setInput('compact', compact);
      fixture.detectChanges();
      return fixture;
    };

    it.each([['PENDING', true], ['ACTIVE', true], ['PARTIAL', true], ['CLOSED', false], ['CANCELLED', false],
      ['EXPIRED', false], ['SOMETHING_NEW', false], [null, false]] as const)('a %s row is live: %s', (status, live) => {
      expect(lives(withRow(status))).toEqual([live]);
    });

    it.each(['ACTIVE', 'CLOSED'])('is never live in compact (%s)', (status) => {
      expect(lives(withRow(status, true))).toEqual([false]);
    });

    it.each([['ACTIVE', true], ['CLOSED', false]] as const)('the fullscreen copy of a %s chart is live: %s', (status, live) => {
      installDialogPolyfill();
      const fixture = withRow(status);
      chartRequest().flush(RESPONSE);
      fixture.detectChanges();
      (fixture.debugElement.query(By.directive(ChartToolbar)).componentInstance as ChartToolbar).fullscreen.emit();
      fixture.detectChanges();
      expect(lives(fixture)).toEqual([live, live]);
    });
  });
});

describe('partialTime (v255 Handoff 8)', () => {
  it('is the first PARTIAL event with a time', () => {
    expect(partialTime([
      { status: 'ACTIVE', reason: 'filled', at: '2026-08-01T14:00:00Z' },
      { status: 'PARTIAL', reason: 'tp1', at: null },
      { status: 'PARTIAL', reason: 'tp1', at: '2026-08-05T15:00:00Z' },
      { status: 'PARTIAL', reason: 'again', at: '2026-08-06T15:00:00Z' },
    ])).toBe('2026-08-05T15:00:00Z');
  });

  it('is null when TP1 never filled', () => {
    expect(partialTime([{ status: 'ACTIVE', reason: null, at: '2026-08-01T14:00:00Z' }])).toBeNull();
    expect(partialTime([])).toBeNull();
  });
});
