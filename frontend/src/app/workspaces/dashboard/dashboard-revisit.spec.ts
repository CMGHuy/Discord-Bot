import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideLocationMocks } from '@angular/common/testing';
import { ApplicationRef, Component, provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { Router, RouterOutlet, Routes, provideRouter, withComponentInputBinding } from '@angular/router';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';

import { routes } from '../../app.routes';
import { authInterceptor, errorInterceptor, loadingInterceptor } from '../../api/interceptors';
import { Dashboard as DashboardData } from '../../api/models';
import { pageMemoryInterceptor } from '../../routing/page-memory.interceptor';
import { PAGE_MEMORY_TTL_MS, PageMemoryService } from '../../routing/page-memory.service';
import { DASHBOARD_PAGE_KEY, DashboardStore } from '../../stores/dashboard.store';
import { SessionStore } from '../../stores/session.store';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { installMatchMediaPolyfill } from '../../testing/match-media-polyfill';
import { Dashboard } from './dashboard';

/* v249: the Dashboard's page memory through the real route table. The route's
 * providers injector is cached by the router, so one DashboardStore survives
 * every visit and only the component is new each time. */

installMatchMediaPolyfill();
installDialogPolyfill();

@Component({ imports: [RouterOutlet], template: '<router-outlet />' })
class Host {}

const payload = (balance: number): DashboardData => ({
  account_balance: balance, open_pnl_pct: 1.2, open_pnl_amount: 120,
  heat_enforced_pct: 3, risk_of_loss_pct: 1, risk_of_loss_amount: 100, risk_cap_pct: 20,
  open_trades: 2, avg_confidence: 3.5, win_rate: 55, expectancy_r: 0.2,
  equity_30d: { points: [] } as never, position_premium: {}, lifecycle: {}, scope: 'all',
} as unknown as DashboardData);

/** Fresh route objects per test: the router caches each route's injector on
 *  the object, and the shared table must not carry one between TestBeds. */
const copied = (table: Routes): Routes => table.map((route) => {
  const load = route.loadChildren;
  return load ? { ...route, loadChildren: async () => copied(await (load() as Promise<Routes>)) } : { ...route };
});

describe('Dashboard revisits through the real routes (v249)', () => {
  let fixture: ComponentFixture<Host>;
  let backend: HttpTestingController;

  /** The lazy chunks load once here, outside any test's 5 s limit. */
  beforeAll(async () => {
    await import('./dashboard.routes');
    await import('../trades/trades.routes');
    await import('../trades/trades');
  }, 30_000);

  beforeEach(() => {
    vi.spyOn(window, 'requestAnimationFrame').mockReturnValue(0);
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter(copied(routes), withComponentInputBinding()),
        provideLocationMocks(),
        provideHttpClient(withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor, pageMemoryInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    patchState(unprotected(TestBed.inject(SessionStore)), { status: 'authenticated', username: 'admin', role: 'admin' });
    backend = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(Host);
  });
  afterEach(() => vi.restoreAllMocks());

  const go = async (url: string): Promise<void> => {
    await TestBed.inject(Router).navigateByUrl(url);
    fixture.detectChanges();
    TestBed.inject(ApplicationRef).tick();
  };
  /** The /dashboard requests issued since the last call. */
  const asked = () => backend.match((req) => req.url === '/api/v1/dashboard');
  const store = () => fixture.debugElement.query(By.directive(Dashboard)).injector.get(DashboardStore);
  /** First visit, answered, then away to Trades. */
  const visitAndLeave = async (): Promise<InstanceType<typeof DashboardStore>> => {
    await go('/dashboard');
    const requests = asked();
    expect(requests).toHaveLength(1);
    requests[0].flush(payload(10_000));
    const first = store();
    await go('/trades');
    expect(asked()).toHaveLength(0);
    return first;
  };

  it('a revisit inside 60 s opens the page again: remembered body, the mark, one refresh', async () => {
    const first = await visitAndLeave();
    await go('/dashboard');
    expect(store()).toBe(first);
    expect(TestBed.inject(PageMemoryService).served()).toMatchObject({ key: DASHBOARD_PAGE_KEY, status: 'updating' });
    const requests = asked();
    expect(requests).toHaveLength(1);
    requests[0].flush(payload(12_000));
    expect(store().balance()).toBe(12_000);
    expect(TestBed.inject(PageMemoryService).served()).toBeNull();
  });

  it('a revisit after 60 s loads fresh, one request and no mark', async () => {
    await visitAndLeave();
    const later = Date.now() + PAGE_MEMORY_TTL_MS + 1;
    vi.spyOn(Date, 'now').mockReturnValue(later);
    await go('/dashboard');
    expect(TestBed.inject(PageMemoryService).served()).toBeNull();
    expect(asked()).toHaveLength(1);
  });
});
