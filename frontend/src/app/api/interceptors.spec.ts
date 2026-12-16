import { HttpClient, HttpContext, provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiClient } from './api-client';
import { ApiError } from './api-error';
import { SKIP_ROUTE_REFRESH, authInterceptor, errorInterceptor, freshInterceptor, loadingInterceptor, routeRefreshInterceptor } from './interceptors';
import { PageMemoryService } from '../routing/page-memory.service';
import { provideRouter } from '@angular/router';
import { CloseOpenResult } from './models';
import { RouteRefreshService } from '../routing/route-refresh.service';
import { LoadingService } from './loading.service';
import { UnauthorizedService } from './unauthorized.service';

/* NG27 — the HTTP layer.
 *
 * The interceptors are registered here in the SAME order as app.config.ts,
 * because that order is load-bearing: auth has to see a raw
 * HttpErrorResponse to recognise a 401, and it only does when it sits
 * innermost. A test that registered them differently would pass while the
 * application was broken.
 */

describe('http interceptors', () => {
  let http: HttpClient;
  let backend: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(
          withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor, routeRefreshInterceptor, freshInterceptor]),
        ),
        provideRouter([]),
        provideHttpClientTesting(),
        { provide: RouteRefreshService, useValue: { requestMutationRefresh: () => undefined } },
      ],
    });
    http = TestBed.inject(HttpClient);
    backend = TestBed.inject(HttpTestingController);
  });

  const fail = (
    body: string | Object,
    status: number,
    statusText = 'Error',
    url = '/api/v1/dashboard',
  ) =>
    new Promise<ApiError>((resolve) => {
      http.get(url).subscribe({ error: (e: ApiError) => resolve(e) });
      backend.expectOne(url).flush(body, { status, statusText });
    });

  /* -- auth ------------------------------------------------------------ */

  it('sends the session cookie', () => {
    http.get('/api/v1/dashboard').subscribe();
    expect(backend.expectOne((req) => req.url === '/api/v1/dashboard').request.withCredentials).toBe(true);
  });

  it('reports a 401 to the unauthorized seam', async () => {
    const unauthorized = TestBed.inject(UnauthorizedService);
    const before = unauthorized.seen();

    await fail({ error: { code: 'auth', message: 'Authentication required.' } }, 401);

    expect(unauthorized.seen()).toBe(before + 1);
  });

  it('does not report a 401 for other failures', async () => {
    const unauthorized = TestBed.inject(UnauthorizedService);
    const before = unauthorized.seen();

    await fail({ error: { code: 'not_found', message: 'nope' } }, 404);

    expect(unauthorized.seen()).toBe(before);
  });

  it('does NOT retry a 401', async () => {
    // The instinct is to refresh and retry. There is nothing to refresh --
    // auth is a signed session cookie -- so a retry would just fail twice,
    // and on a password change it would do that for every request forever.
    await fail({ error: { code: 'auth', message: 'gone' } }, 401);
    backend.verify(); // a retry would leave a second outstanding request
  });

  /* -- errors ---------------------------------------------------------- */

  it('turns a v1 error body into a typed ApiError', async () => {
    const error = await fail(
      { error: { code: 'invalid', message: 'unknown parameter' } },
      400,
    );

    expect(error).toBeInstanceOf(ApiError);
    expect(error.code).toBe('invalid');
    expect(error.status).toBe(400);
    expect(error.message).toBe('unknown parameter');
  });

  it('calls a non-JSON failure unavailable', async () => {
    // A proxy error page, or Flask's own HTML 500. From the client's point
    // of view an API that answers in HTML is an API that is not answering.
    const error = await fail('<html>502 Bad Gateway</html>', 502);

    expect(error.code).toBe('unavailable');
    expect(error.status).toBe(502);
  });

  it('calls a JSON body without the v1 error shape unavailable', async () => {
    const error = await fail({ detail: 'something else entirely' }, 500);

    expect(error.code).toBe('unavailable');
  });

  it('calls an unreachable server unavailable, with status 0', async () => {
    const error = await new Promise<ApiError>((resolve) => {
      http.get('/api/v1/dashboard').subscribe({ error: (e: ApiError) => resolve(e) });
      backend
        .expectOne((req) => req.url === '/api/v1/dashboard')
        .error(new ProgressEvent('error'), { status: 0, statusText: '' });
    });

    expect(error.code).toBe('unavailable');
    expect(error.status).toBe(0);
    expect(error.message).toContain('could not be reached');
  });

  it('carries the field a v1 error names, so a form can mark that input (v275)', async () => {
    const error = await fail(
      { error: { code: 'invalid', message: 'URL must start with https://', field: 'links.2.url' } },
      400, 'Bad Request', '/api/v1/credit',
    );

    expect(error.code).toBe('invalid');
    expect(error.field).toBe('links.2.url');
    expect(error.message).toBe('URL must start with https://');
  });

  it('leaves field null when the body names none, or names it with a non-string (v275)', async () => {
    const plain = await fail({ error: { code: 'invalid', message: 'no' } }, 400);
    expect(plain.field).toBeNull();
    const odd = await fail({ error: { code: 'invalid', message: 'no', field: 7 } }, 400);
    expect(odd.field).toBeNull();
    expect(new ApiError('invalid', 400, 'x').field).toBeNull();
  });

  it('keeps an HTML 413 from the body limit unavailable, with no field (v275)', async () => {
    const error = await fail('<html>413 Request Entity Too Large</html>', 413, 'Too Large', '/api/v1/credit/cv');

    expect(error.code).toBe('unavailable');
    expect(error.status).toBe(413);
    expect(error.field).toBeNull();
  });

  it('marks auth failures as such however they arrive', () => {
    expect(new ApiError('auth', 401, 'x').isAuth).toBe(true);
    expect(new ApiError('unavailable', 401, 'x').isAuth).toBe(true);
    expect(new ApiError('invalid', 400, 'x').isAuth).toBe(false);
  });

  /* -- loading --------------------------------------------------------- */

  it('counts a request while it is in flight', () => {
    const loading = TestBed.inject(LoadingService);
    expect(loading.isLoading()).toBe(false);

    http.get('/api/v1/dashboard').subscribe();
    expect(loading.inFlight()).toBe(1);

    backend.expectOne((req) => req.url === '/api/v1/dashboard').flush({});
    expect(loading.inFlight()).toBe(0);
    expect(loading.isLoading()).toBe(false);
  });

  it('counts overlapping requests', () => {
    const loading = TestBed.inject(LoadingService);

    http.get('/api/v1/dashboard').subscribe();
    http.get('/api/v1/risk').subscribe();
    expect(loading.inFlight()).toBe(2);

    // A boolean flag would clear here, while one request is still open.
    backend.expectOne((req) => req.url === '/api/v1/dashboard').flush({});
    expect(loading.isLoading()).toBe(true);

    backend.expectOne('/api/v1/risk').flush({});
    expect(loading.isLoading()).toBe(false);
  });

  it('stops counting a failed request', async () => {
    const loading = TestBed.inject(LoadingService);

    await fail({ error: { code: 'not_found', message: 'nope' } }, 404);

    expect(loading.inFlight()).toBe(0);
  });

  it('stops counting a cancelled request', () => {
    // The common case: switchMap cancels the previous request every time a
    // filter changes. tap() would miss this; finalize() does not.
    const loading = TestBed.inject(LoadingService);

    const subscription = http.get('/api/v1/trades').subscribe();
    expect(loading.inFlight()).toBe(1);

    subscription.unsubscribe();
    expect(loading.inFlight()).toBe(0);
  });

  // Merged (v268) from "requests a route refresh after a successful mutation" and
  // "a POST that closes a trade still asks for a route refresh".
  it.each([
    { case: 'after a successful mutation', url: '/api/v1/trades' },
    { case: 'for a POST that closes a trade', url: '/api/v1/trades/x/close' },
  ])('requests a route refresh $case', ({ url }) => {
    const refresh = TestBed.inject(RouteRefreshService);
    const requestMutationRefresh = vi.spyOn(refresh, 'requestMutationRefresh');
    http.post(url, {}).subscribe();
    backend.expectOne(url).flush({});
    expect(requestMutationRefresh).toHaveBeenCalledOnce();
  });

  it('a POST to /api/v1/market/refresh never asks for a route refresh', () => {
    const refresh = TestBed.inject(RouteRefreshService);
    const requestMutationRefresh = vi.spyOn(refresh, 'requestMutationRefresh');
    http.post('/api/v1/market/refresh', {}).subscribe();
    backend.expectOne('/api/v1/market/refresh').flush({}, { status: 202, statusText: 'Accepted' });
    expect(requestMutationRefresh).not.toHaveBeenCalled();
  });

  it('every successful write empties page memory, also one that skips the route refresh (v249)', () => {
    const clear = vi.spyOn(TestBed.inject(PageMemoryService), 'clear');
    http.post('/api/v1/market/refresh', {}).subscribe();
    backend.expectOne('/api/v1/market/refresh').flush({}, { status: 202, statusText: 'Accepted' });
    http.post('/api/v1/settings', {}, { context: new HttpContext().set(SKIP_ROUTE_REFRESH, true) }).subscribe();
    backend.expectOne('/api/v1/settings').flush({});
    http.delete('/api/v1/trades/x').subscribe();
    backend.expectOne('/api/v1/trades/x').flush({});
    expect(clear).toHaveBeenCalledTimes(3);
  });

  it('a failed write or any read leaves page memory alone (v249)', () => {
    const clear = vi.spyOn(TestBed.inject(PageMemoryService), 'clear');
    http.post('/api/v1/trades', {}).subscribe({ error: () => undefined });
    backend.expectOne('/api/v1/trades').flush({ error: { code: 'invalid', message: 'no' } }, { status: 400, statusText: 'Bad Request' });
    http.get('/api/v1/trades').subscribe();
    backend.expectOne('/api/v1/trades').flush({});
    expect(clear).not.toHaveBeenCalled();
  });

  it('never counts below zero', () => {
    const loading = TestBed.inject(LoadingService);
    loading.finished();
    loading.finished();

    http.get('/api/v1/dashboard').subscribe();

    // Without the clamp the counter would be -1 here, and isLoading() would
    // stay false through this request and the next one.
    expect(loading.isLoading()).toBe(true);
    backend.expectOne((req) => req.url === '/api/v1/dashboard').flush({});
  });

  /* -- fresh (v171 D2) ------------------------------------------------- */

  it('sends the fresh header on a GET of the page load, after the other interceptors', () => {
    http.get('/api/v1/dashboard').subscribe();
    const req = backend.expectOne('/api/v1/dashboard');
    expect(req.request.headers.get('X-Swingbot-Fresh')).toBe('1');
    expect(req.request.withCredentials).toBe(true);
    req.flush({});
  });
});

describe('ApiClient', () => {
  let api: ApiClient;
  let backend: HttpTestingController;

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
    backend = TestBed.inject(HttpTestingController);
  });

  it('addresses the v1 namespace with relative URLs', () => {
    // Relative so the same bundle works behind ng serve's proxy, behind
    // Flask, and behind any reverse proxy in front of either.
    api.dashboard().subscribe();
    expect(backend.expectOne((req) => req.url === '/api/v1/dashboard').request.method).toBe('GET');
  });

  it('drops empty query parameters instead of sending them', () => {
    api.trades({ page: 2, ticker: '', status: undefined }).subscribe();

    const request = backend.expectOne((r) => r.url === '/api/v1/trades');
    expect(request.request.params.get('page')).toBe('2');
    expect(request.request.params.has('ticker')).toBe(false);
    expect(request.request.params.has('status')).toBe(false);
  });

  it('sends a boolean filter as a value the API parses', () => {
    api.trades({ has_note: true }).subscribe();

    const request = backend.expectOne((r) => r.url === '/api/v1/trades');
    expect(request.request.params.get('has_note')).toBe('true');
  });

  it('escapes ids that would otherwise change the path', () => {
    api.trade('a/b').subscribe();
    backend.expectOne('/api/v1/trades/a%2Fb');
  });

  it('returns download URLs rather than fetching them', () => {
    // An XHR would discard the Save dialog and the server's filename.
    //
    // NG54: the trades export takes NO query. It used to accept one and pass
    // it along, and the endpoint ignored every parameter — so a filtered view
    // exported the whole book while the link implied otherwise. The endpoint
    // exports the trade log, which is not the set the collection shows, so
    // there is no query it could honour.
    expect(api.tradesExportUrl()).toBe('/api/v1/trades/export.csv');
    expect(api.settingsExportUrl()).toBe('/api/v1/system/settings/export');
    backend.verify();
  });

  it('requests the tape with a comma-joined symbol list', () => {
    api.tape(['NVDA', 'AMD']).subscribe();
    const request = backend.expectOne('/api/v1/market/tape?symbols=NVDA%2CAMD');
    expect(request.request.method).toBe('GET');
  });

  it('does not call the API for an empty symbol list', () => {
    api.tape([]).subscribe();
    backend.expectNone((r) => r.url.includes('/market/tape'));
  });

  it('posts to close-open and returns the summary', () => {
    let result: CloseOpenResult | undefined;
    api.closeOpenTrades().subscribe((r) => (result = r));

    const request = backend.expectOne('/api/v1/trades/close-open');
    expect(request.request.method).toBe('POST');
    request.flush({ closed: 2, failed: 0, tickers: ['ASTS', 'HOOD'] });

    expect(result).toEqual({ closed: 2, failed: 0, tickers: ['ASTS', 'HOOD'] });
  });

  it('carries the close-all scope as a query param when one is given', () => {
    api.closeOpenTrades('partial').subscribe();
    const request = backend.expectOne('/api/v1/trades/close-open?scope=partial');
    expect(request.request.method).toBe('POST');
    request.flush({ closed: 0, failed: 0, tickers: [] });
  });
});
