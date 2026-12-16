import { HttpEventType, provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiClient } from './api-client';
import { SKIP_ROUTE_REFRESH, authInterceptor, errorInterceptor, loadingInterceptor, routeRefreshInterceptor } from './interceptors';
import {
  CREDIT_CV_DOWNLOAD_URL, CREDIT_CV_URL, CV_MAX_BYTES, Credit, CreditCvMeta, CreditProfileInput, CvUploadEvent,
} from './models';
import { RouteRefreshService } from '../routing/route-refresh.service';

describe('ApiClient — scope and analytics', () => {
  let api: ApiClient;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(
          withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor, routeRefreshInterceptor]),
        ),
        provideHttpClientTesting(),
        { provide: RouteRefreshService, useValue: { requestMutationRefresh: () => undefined } },
      ],
    });
    api = TestBed.inject(ApiClient);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    http.verify();
  });

  it('sends only the set scope fields, and never an empty value', () => {
    api.analyticsPerformance({ from: '2026-08-01', to: null, ledger: 'both', strategy: 'MACD',
                               horizon: null, direction: null }).subscribe();
    const req = http
      .expectOne((r) => r.url.endsWith('/analytics/performance'));
    expect(req.request.params.get('from')).toBe('2026-08-01');
    expect(req.request.params.get('ledger')).toBe('both');
    expect(req.request.params.get('strategy')).toBe('MACD');
    expect(req.request.params.has('to')).toBe(false);
    expect(req.request.params.has('direction')).toBe(false);
    expect(req.request.params.has('horizon')).toBe(false);
  });

  it('by-dimension and heat-grid carry the same scope', () => {
    api.analyticsByDimension('horizon', { direction: 'bearish' }).subscribe();
    const a = http.expectOne((r) => r.url.endsWith('/analytics/by-dimension'));
    expect(a.request.params.get('dim')).toBe('horizon');
    expect(a.request.params.get('direction')).toBe('bearish');
    api.analyticsHeatGrid({ direction: 'bearish' }).subscribe();
    expect(http.expectOne((r) => r.url.endsWith('/analytics/heat-grid'))
      .request.params.get('direction')).toBe('bearish');
  });

  it('asks for several dimensions in one by-dimension request (v249)', () => {
    let body: unknown;
    api.analyticsByDimensions(['strategy', 'horizon', 'direction', 'dow'], { direction: 'bearish' })
      .subscribe((value) => { body = value; });
    const req = http.expectOne((r) => r.url.endsWith('/analytics/by-dimension'));
    expect(req.request.method).toBe('GET');
    expect(req.request.params.get('dims')).toBe('strategy,horizon,direction,dow');
    expect(req.request.params.has('dim')).toBe(false);
    expect(req.request.params.get('direction')).toBe('bearish');
    req.flush({ blocks: {} });
    expect(body).toEqual({ blocks: {} });
  });

  it('analyticsJournal sends lessons only when provided, and scope fields alongside', () => {
    // First call: with lessons
    api.analyticsJournal({ from: '2026-08-01', strategy: 'RSI' }, 10).subscribe();
    const withLessons = http.expectOne((r) => r.url.endsWith('/analytics/journal'));
    expect(withLessons.request.params.get('from')).toBe('2026-08-01');
    expect(withLessons.request.params.get('strategy')).toBe('RSI');
    expect(withLessons.request.params.get('lessons')).toBe('10');

    // Second call: without lessons
    api.analyticsJournal({ ledger: 'main' }).subscribe();
    const withoutLessons = http.expectOne((r) => r.url.endsWith('/analytics/journal'));
    expect(withoutLessons.request.params.get('ledger')).toBe('main');
    expect(withoutLessons.request.params.has('lessons')).toBe(false);

    // Third call: with scope and no lessons param
    api.analyticsJournal({ direction: 'bullish' }).subscribe();
    const noLessonsSpecified = http.expectOne((r) => r.url.endsWith('/analytics/journal'));
    expect(noLessonsSpecified.request.params.get('direction')).toBe('bullish');
    expect(noLessonsSpecified.request.params.has('lessons')).toBe(false);
  });

  it('researchLedger GETs /research/ledger and returns the body untouched', () => {
    let got: unknown;
    api.researchLedger().subscribe((r) => (got = r));
    const req = http.expectOne((r) => r.url.endsWith('/research/ledger'));
    expect(req.request.method).toBe('GET');
    const body = { rows: [], q_family_m: 0, verdicts: [], instruments: [] };
    req.flush(body);
    expect(got).toEqual(body);
  });

  it('marketRegime GETs /market/regime with no params and returns the body untouched', () => {
    let got: unknown;
    api.marketRegime().subscribe((r) => (got = r));
    const req = http.expectOne((r) => r.url.endsWith('/market/regime'));
    expect(req.request.method).toBe('GET');
    expect(req.request.params.keys()).toEqual([]);
    const body = { mode: 'shadow', today: null, history: [], episode: null };
    req.flush(body);
    expect(got).toEqual(body);
  });

  it('marketIntraday GETs /market/intraday with no params and returns the body untouched', () => {
    let got: unknown;
    api.marketIntraday().subscribe((r) => (got = r));
    const req = http.expectOne((r) => r.url.endsWith('/market/intraday'));
    expect(req.request.method).toBe('GET');
    expect(req.request.params.keys()).toEqual([]);
    const body = { mode: 'off', session: null, state: null, flips: [], holds: [] };
    req.flush(body);
    expect(got).toEqual(body);
  });

  it('reportExpectancyAttribution GETs /reports/expectancy-attribution and returns the envelope untouched', () => {
    let got: unknown;
    api.reportExpectancyAttribution().subscribe((r) => (got = r));
    const req = http.expectOne((r) => r.url.endsWith('/reports/expectancy-attribution'));
    expect(req.request.method).toBe('GET');
    const body = { status: 'not_run', generated_at: null, result: null };
    req.flush(body);
    expect(got).toEqual(body);
  });

  it('reportGateCounterfactual GETs /reports/gate-counterfactual and returns the envelope untouched', () => {
    let got: unknown;
    api.reportGateCounterfactual().subscribe((r) => (got = r));
    const req = http.expectOne((r) => r.url.endsWith('/reports/gate-counterfactual'));
    expect(req.request.method).toBe('GET');
    const body = { status: 'ok', generated_at: '2026-10-20T21:45:00+00:00', result: { cells: [], rows: [] } };
    req.flush(body);
    expect(got).toEqual(body);
  });

  it('calendarPnlDaySparklines GETs /calendar/pnl/day/sparklines with the date and only the set filters', () => {
    let got: unknown;
    api.calendarPnlDaySparklines({ date: '2026-08-03', strategy: 'VWAP' }).subscribe((r) => (got = r));
    const req = http.expectOne((r) => r.url.endsWith('/calendar/pnl/day/sparklines'));
    expect(req.request.method).toBe('GET');
    expect(req.request.params.get('date')).toBe('2026-08-03');
    expect(req.request.params.get('strategy')).toBe('VWAP');
    expect(req.request.params.has('horizon')).toBe(false);
    const body = {
      as_of: '2026-08-10T12:00:00Z',
      date: '2026-08-03',
      truncated: false,
      series: { ['a'.repeat(16) + ':0']: null },
    };
    req.flush(body);
    expect(got).toEqual(body);
  });

  it('r-histogram and daily-r are GETs carrying the book scope (v255)', () => {
    api.analyticsRHistogram({ ledger: 'both', strategy: 'RSI', to: null }).subscribe();
    const hist = http.expectOne((r) => r.url.endsWith('/analytics/r-histogram'));
    expect(hist.request.method).toBe('GET');
    expect(hist.request.params.get('ledger')).toBe('both');
    expect(hist.request.params.get('strategy')).toBe('RSI');
    expect(hist.request.params.has('to')).toBe(false);
    hist.flush({ bins: [], mean_r: null, median_r: null, mean_r_ex_top: null, skipped_n: 0, as_of: null,
                 scope: { from: null, to: null, ledger: 'both', strategy: 'RSI', horizon: null, direction: null }, n: 0 });

    api.analyticsDailyR({ from: '2026-08-01', direction: 'bearish' }).subscribe();
    const daily = http.expectOne((r) => r.url.endsWith('/analytics/daily-r'));
    expect(daily.request.method).toBe('GET');
    expect(daily.request.params.get('from')).toBe('2026-08-01');
    expect(daily.request.params.get('direction')).toBe('bearish');
    daily.flush({ days: [], closing_days: 0, skipped_n: 0, as_of: null,
                  scope: { from: '2026-08-01', to: null, ledger: 'main', strategy: null, horizon: null, direction: 'bearish' }, n: 0 });
  });

  it('r-histogram without a scope sends no parameters (the server defaults to the main ledger)', () => {
    api.analyticsRHistogram().subscribe();
    expect(http.expectOne((r) => r.url.endsWith('/analytics/r-histogram')).request.params.keys()).toEqual([]);
  });
});

describe('ApiClient — equity candles', () => {
  let api: ApiClient;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(
          withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor, routeRefreshInterceptor]),
        ),
        provideHttpClientTesting(),
        { provide: RouteRefreshService, useValue: { requestMutationRefresh: () => undefined } },
      ],
    });
    api = TestBed.inject(ApiClient);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    http.verify();
  });

  it('sends the timeframe and basis, and a limit only when one is given', () => {
    const empty = { currency_symbol: '€', candles: [], recording_since: null,
                    as_of: '2026-10-17T14:00:00+00:00' };
    api.equityCandles('4H', 'realized').subscribe();
    const first = http.expectOne((r) => r.url.endsWith('/api/v1/equity/candles'));
    expect(first.request.method).toBe('GET');
    expect(first.request.params.get('tf')).toBe('4H');
    expect(first.request.params.get('basis')).toBe('realized');
    expect(first.request.params.has('limit')).toBe(false);
    expect(first.request.params.has('before')).toBe(false);
    first.flush({ tf: '4H', basis: 'realized', ...empty });

    api.equityCandles('1D', 'mtm', 30).subscribe();
    const second = http.expectOne((r) => r.url.endsWith('/api/v1/equity/candles'));
    expect(second.request.params.get('limit')).toBe('30');
    second.flush({ tf: '1D', basis: 'mtm', ...empty });

    api.equityCandles('1H', 'mtm', 200, '2026-11-01T01:00:00-05:00').subscribe();
    const third = http.expectOne((r) => r.url.endsWith('/api/v1/equity/candles'));
    expect(third.request.params.get('limit')).toBe('200');
    expect(third.request.params.get('before')).toBe('2026-11-01T01:00:00-05:00');
    third.flush({ tf: '1H', basis: 'mtm', has_more: false, ...empty });
  });
});

describe('ApiClient — dashboard range scope (v181)', () => {
  let api: ApiClient;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(
          withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor, routeRefreshInterceptor]),
        ),
        provideHttpClientTesting(),
        { provide: RouteRefreshService, useValue: { requestMutationRefresh: () => undefined } },
      ],
    });
    api = TestBed.inject(ApiClient);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    http.verify();
  });

  const WINDOW = { from: '2026-09-03T04:00:00.000Z', to: '2026-10-19T04:00:00.000Z' };

  it('sends from/to on the dashboard only with a window', () => {
    api.dashboard('today').subscribe();
    const plain = http.expectOne((r) => r.url.endsWith('/api/v1/dashboard'));
    expect(plain.request.params.get('mode')).toBe('today');
    expect(plain.request.params.has('from')).toBe(false);
    expect(plain.request.params.has('to')).toBe(false);
    plain.flush({});

    api.dashboard('range', WINDOW).subscribe();
    const ranged = http.expectOne((r) => r.url.endsWith('/api/v1/dashboard'));
    expect(ranged.request.params.get('mode')).toBe('range');
    expect(ranged.request.params.get('from')).toBe(WINDOW.from);
    expect(ranged.request.params.get('to')).toBe(WINDOW.to);
    ranged.flush({});
  });

  it('maps closedFrom/closedTo to closed_from/closed_to, and drops a null bound', () => {
    api.trades({ status: 'CLOSED', closedFrom: WINDOW.from, closedTo: WINDOW.to }).subscribe();
    const windowed = http.expectOne((r) => r.url.endsWith('/api/v1/trades'));
    expect(windowed.request.params.get('closed_from')).toBe(WINDOW.from);
    expect(windowed.request.params.get('closed_to')).toBe(WINDOW.to);
    expect(windowed.request.params.has('closedFrom')).toBe(false);
    windowed.flush({ items: [], total: 0, page: 1, per_page: 25 });

    api.trades({ status: 'CLOSED', closedFrom: null, closedTo: null }).subscribe();
    const plain = http.expectOne((r) => r.url.endsWith('/api/v1/trades'));
    expect(plain.request.params.has('closed_from')).toBe(false);
    expect(plain.request.params.has('closed_to')).toBe(false);
    plain.flush({ items: [], total: 0, page: 1, per_page: 25 });
  });
});

describe('ApiClient — live (v203)', () => {
  let api: ApiClient;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor, routeRefreshInterceptor])),
        provideHttpClientTesting(),
        { provide: RouteRefreshService, useValue: { requestMutationRefresh: () => undefined } },
      ],
    });
    api = TestBed.inject(ApiClient);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('GETs /live with no limit by default, and returns the body untouched', () => {
    const body = { heat: {}, awaiting: {}, killswitch: {}, events: [], events_meta: {} };
    let seen: unknown;
    api.live().subscribe((snapshot) => (seen = snapshot));
    const req = http.expectOne((r) => r.url === '/api/v1/live');
    expect(req.request.method).toBe('GET');
    expect(req.request.params.keys()).toEqual([]);
    req.flush(body);
    expect(seen).toEqual(body);
  });

  it('sends a limit only when one is given', () => {
    api.live(20).subscribe();
    expect(http.expectOne((r) => r.url === '/api/v1/live').request.params.get('limit')).toBe('20');
  });
});

describe('ApiClient — v227 feed posts', () => {
  let api: ApiClient;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    api = TestBed.inject(ApiClient);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('asks for the latest id only when there is no cursor', () => {
    let latest = -1;
    api.feedPosts(null).subscribe((page) => (latest = page.latest_id));
    const req = http.expectOne((r) => r.url === '/api/v1/feed-posts');
    expect(req.request.params.has('after')).toBe(false);
    expect(req.request.params.get('limit')).toBe('20');
    req.flush({ items: [], latest_id: 41 });
    expect(latest).toBe(41);
  });

  it('pages after a cursor with the asked limit, oldest first as served', () => {
    let ids: number[] = [];
    api.feedPosts(41, 50).subscribe((page) => (ids = page.items.map((item) => item.id)));
    const req = http.expectOne((r) => r.url === '/api/v1/feed-posts');
    expect(req.request.params.get('after')).toBe('41');
    expect(req.request.params.get('limit')).toBe('50');
    req.flush({
      items: [
        { id: 42, posted_at: '2026-11-12T14:30:00Z', kind: 'FILLED', family: 'ENTRY', ticker: 'MSFT', headline: 'Order filled, MSFT' },
        { id: 43, posted_at: '2026-11-12T14:31:00Z', kind: 'CANCEL', family: 'MANAGE', ticker: null, headline: 'Order cancelled' },
      ],
      latest_id: 43,
    });
    expect(ids).toEqual([42, 43]);
  });

  it('unwraps the kinds listing into its families', () => {
    let families: string[] = [];
    api.feedPostKinds().subscribe((list) => (families = list.map((f) => f.family)));
    http.expectOne('/api/v1/feed-posts/kinds').flush({
      families: [
        { family: 'NEW_SETUP', label: 'New setup', default_on: true, kinds: [] },
        { family: 'WATCH', label: 'Watch', default_on: false, kinds: [] },
      ],
    });
    expect(families).toEqual(['NEW_SETUP', 'WATCH']);
  });
});

describe('ApiClient — benchmark (v208)', () => {
  let api: ApiClient;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(
          withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor, routeRefreshInterceptor]),
        ),
        provideHttpClientTesting(),
        { provide: RouteRefreshService, useValue: { requestMutationRefresh: () => undefined } },
      ],
    });
    api = TestBed.inject(ApiClient);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    http.verify();
  });

  it('sends only the params it is given and never a BookScope field', () => {
    api.analyticsBenchmark().subscribe();
    const bare = http.expectOne((r) => r.url.endsWith('/api/v1/analytics/benchmark'));
    expect(bare.request.params.keys()).toEqual([]);
    bare.flush({});

    api.analyticsBenchmark({ from: '2026-08-05', capture: 'QQQ', limit: 2, before: '2026-11-03' }).subscribe();
    const full = http.expectOne((r) => r.url.endsWith('/api/v1/analytics/benchmark'));
    expect(full.request.params.get('from')).toBe('2026-08-05');
    expect(full.request.params.get('capture')).toBe('QQQ');
    expect(full.request.params.get('limit')).toBe('2');
    expect(full.request.params.get('before')).toBe('2026-11-03');
    for (const key of ['to', 'ledger', 'strategy', 'horizon', 'direction']) expect(full.request.params.has(key)).toBe(false);
    full.flush({});
  });
});

describe('ApiClient — v275 credit', () => {
  let api: ApiClient;
  let http: HttpTestingController;
  let refreshes: ReturnType<typeof vi.fn>;

  const PROFILE: CreditProfileInput = {
    name: 'Ada Example', headline: 'Quant developer', location: 'Berlin', bio: 'Line one\nLine two',
    email: 'ada@example.com', phone: '+49 151 1234', links: [{ label: 'GitHub', url: 'https://github.com/ada' }],
  };
  const META: CreditCvMeta = { has_cv: true, uploaded_at: '2026-12-15T10:00:00+00:00', size_bytes: 120000 };
  const CREDIT: Credit = { ...PROFILE, updated_at: '2026-12-15T09:00:00+00:00', cv: META };

  beforeEach(() => {
    refreshes = vi.fn();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(
          withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor, routeRefreshInterceptor]),
        ),
        provideHttpClientTesting(),
        { provide: RouteRefreshService, useValue: { requestMutationRefresh: refreshes } },
      ],
    });
    api = TestBed.inject(ApiClient);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('pins the CV URLs and the client-side file cap to the server contract', () => {
    expect(CREDIT_CV_URL).toBe('/api/v1/credit/cv');
    expect(CREDIT_CV_DOWNLOAD_URL).toBe('/api/v1/credit/cv?download=1');
    expect(CV_MAX_BYTES).toBe(1992294);
    expect(CV_MAX_BYTES).toBe(Math.floor(1.9 * 1024 * 1024));
  });

  it('credit GETs /api/v1/credit with no params and returns the body untouched', () => {
    let got: Credit | undefined;
    api.credit().subscribe((body) => (got = body));
    const req = http.expectOne('/api/v1/credit');
    expect(req.request.method).toBe('GET');
    expect(req.request.params.keys()).toEqual([]);
    req.flush(CREDIT);
    expect(got).toEqual(CREDIT);
  });

  it('saveCredit PUTs the whole profile and never asks for a route refresh (T8)', () => {
    let got: Credit | undefined;
    api.saveCredit(PROFILE).subscribe((body) => (got = body));
    const req = http.expectOne('/api/v1/credit');
    expect(req.request.method).toBe('PUT');
    expect(req.request.body).toEqual(PROFILE);
    expect(req.request.context.get(SKIP_ROUTE_REFRESH)).toBe(true);
    req.flush(CREDIT);
    expect(got).toEqual(CREDIT);
    expect(refreshes).not.toHaveBeenCalled();
  });

  it('uploadCv posts the file as multipart field "file" and reports progress, then the new metadata', () => {
    const events: CvUploadEvent[] = [];
    const file = new File(['%PDF-1.4 body'], 'my cv.pdf', { type: 'application/pdf' });
    api.uploadCv(file).subscribe((event) => events.push(event));

    const req = http.expectOne('/api/v1/credit/cv');
    expect(req.request.method).toBe('POST');
    expect(req.request.reportProgress).toBe(true);
    expect(req.request.context.get(SKIP_ROUTE_REFRESH)).toBe(true);
    expect(req.request.body).toBeInstanceOf(FormData);
    const sent = (req.request.body as FormData).get('file') as File;
    expect(sent).toBeInstanceOf(File);
    expect(sent.name).toBe('my cv.pdf');

    req.event({ type: HttpEventType.UploadProgress, loaded: 50, total: 200 });
    req.event({ type: HttpEventType.UploadProgress, loaded: 200, total: 200 });
    req.flush(META);

    expect(events).toEqual([
      { kind: 'progress', percent: 25 },
      { kind: 'progress', percent: 100 },
      { kind: 'done', cv: META },
    ]);
    expect(refreshes).not.toHaveBeenCalled();
  });

  it('reports 0% while the browser does not know the total yet', () => {
    const events: CvUploadEvent[] = [];
    api.uploadCv(new File(['%PDF-'], 'cv.pdf')).subscribe((event) => events.push(event));
    const req = http.expectOne('/api/v1/credit/cv');
    req.event({ type: HttpEventType.UploadProgress, loaded: 10 });
    req.flush(META);
    expect(events[0]).toEqual({ kind: 'progress', percent: 0 });
    expect(events.at(-1)).toEqual({ kind: 'done', cv: META });
  });

  it('fails an upload with the field the server names', () => {
    let error: unknown;
    api.uploadCv(new File(['nope'], 'cv.pdf')).subscribe({ error: (e) => (error = e) });
    http.expectOne('/api/v1/credit/cv').flush(
      { error: { code: 'invalid', message: 'CV must be a PDF of at most 1.9 MB', field: 'file' } },
      { status: 400, statusText: 'Bad Request' },
    );
    expect(error).toMatchObject({ code: 'invalid', status: 400, field: 'file' });
  });
});
