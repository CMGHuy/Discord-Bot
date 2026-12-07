import { HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { PageMemoryService } from '../../routing/page-memory.service';
import { DASHBOARD_PAGE_KEY, DASHBOARD_STALE_ON, DashboardStore } from '../../stores/dashboard.store';
import { EquityCandlesStore } from '../../stores/equity-candles.store';
import { equityCandlesStoreStub } from '../../testing/equity-candles-store.stub';
import { installMatchMediaPolyfill } from '../../testing/match-media-polyfill';
import { goldenProviders, renderFreshThenFromMemory, respondWith } from '../../testing/page-memory-golden';
import { Dashboard } from './dashboard';
import { PositionsTable } from './positions-table';

installMatchMediaPolyfill();

/** The table's own state, reached past `protected`/`private` the way a user reaches it. */
interface TableState { active(): string; page(): number; choose(id: string): void; goToPage(page: number): void; }

const DASHBOARD = {
  account_balance: 10000, open_pnl_pct: 1.2, open_pnl_amount: 120,
  heat_enforced_pct: 3, risk_of_loss_pct: 1, risk_of_loss_amount: 100, risk_cap_pct: 20,
  open_trades: 2, avg_confidence: 3.5, win_rate: 55, expectancy_r: 0.2,
  equity_30d: { points: [] }, position_premium: {}, lifecycle: {}, scope: 'all',
};
const PAGE = (page: number) => ({ items: [], total: 30, page, per_page: 10 });

describe('Dashboard background swap keeps the positions table as it was (v249 § 7)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    // jsdom has no canvas: the charts never get their first frame.
    vi.spyOn(window, 'requestAnimationFrame').mockReturnValue(0);
    TestBed.configureTestingModule({
      providers: goldenProviders([{ provide: EquityCandlesStore, useValue: equityCandlesStoreStub(null) }]),
    });
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('keeps the chosen tab, its page and the table instance', async () => {
    let table: TableState | null = null;
    const answerTrades = (backend: HttpTestingController, page: number) =>
      backend.match((req) => req.url === '/api/v1/trades').forEach((req) => req.flush(PAGE(page)));
    await renderFreshThenFromMemory({
      key: DASHBOARD_PAGE_KEY, staleOn: DASHBOARD_STALE_ON, providers: [DashboardStore], component: Dashboard,
      respond: respondWith({ '/api/v1/dashboard': DASHBOARD, '/api/v1/trades': PAGE(1) }),
      onMemory: (fixture, backend) => {
        expect(TestBed.inject(PageMemoryService).served()).not.toBeNull();
        table = fixture.debugElement.query(By.directive(PositionsTable)).componentInstance as TableState;
        table.choose('CLOSED');
        fixture.detectChanges();
        answerTrades(backend, 1);
        table.goToPage(2);
        fixture.detectChanges();
        answerTrades(backend, 2);
        fixture.detectChanges();
      },
      afterSwap: (fixture) => {
        expect(TestBed.inject(PageMemoryService).served()).toBeNull();
        expect(fixture.debugElement.query(By.directive(PositionsTable)).componentInstance).toBe(table);
        expect(table!.active()).toBe('CLOSED');
        expect(table!.page()).toBe(2);
      },
    });
  });
});
