import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { Router, provideRouter, withRouterConfig } from '@angular/router';
import { Location } from '@angular/common';
import { SpyLocation, provideLocationMocks } from '@angular/common/testing';
import { By } from '@angular/platform-browser';
import { RouterTestingHarness } from '@angular/router/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  authInterceptor,
  errorInterceptor,
  loadingInterceptor,
} from '../../api/interceptors';
import { Dashboard as DashboardData, EquityCandlesResponse, TradeRow } from '../../api/models';
import { ConnectionStore } from '../../stores/connection.store';
import { PreferencesStore } from '../../stores/preferences.store';
import { TradesStore } from '../../stores/trades.store';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { ATTENTION_STORAGE, AttentionService } from '../../ui/attention/attention.service';
import { ConfirmDialog } from '../../ui/confirm-dialog';
import { confirmTwoStep } from '../../ui/testing/confirm';
import { componentCss } from '../../ui/testing/component-css';
import { Dashboard, DASHBOARD_COLUMNS, DASHBOARD_PANEL_ORDER } from './dashboard';
import { RouteTitleService } from '../../routing/route-title.service';
import { routeHeading } from '../../testing/route-heading';
import { MetricCard } from '../../ui/metric-card';
import { StatTile } from '../../ui/stat-tile';
import { LEG_HINT_TEXT } from '../trades/leg-label';
import { fxMissingText } from '../analytics/scope-bar';
import { tradeDrawerFields } from './trade-drawer';
import { partialOpenTitle } from '../../ui/status-cell';
import { DashboardStore } from '../../stores/dashboard.store';
import { LiveValuesStore } from '../../stores/live-values.store';
import { FakeLiveValues } from '../../testing/fake-live-values';
import { NO_PRICE_REASON } from '../../ui/position-format';
import { ToastService } from '../../shell/toast.service';
import { EquityCandlesStore } from '../../stores/equity-candles.store';
import { IntradayTrendStore } from '../../stores/intraday-trend.store';
import { intradayResponse, intradayStoreStub } from '../../stores/intraday-trend.fixture';
import { equityCandlesStoreStub } from '../../testing/equity-candles-store.stub';
import { installMatchMediaPolyfill } from '../../testing/match-media-polyfill';
import { provideMotion } from '../../ui/motion/motion.service';
import { dashboardRoutes } from './dashboard.routes';
import { PANEL_HELP } from './panels/panel-help';
import { PERF_BASIS, TradingPerformance, withBasis } from './panels/trading-performance';
import { EquityCandles } from './panels/equity-candles';
import { PositionsTable } from './positions-table';
import { isInline } from '../../ui/priority';
import { NEVER_COLLAPSED_COLUMNS } from '../trades/trades.columns';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { Role } from '../../api/models';
import { SessionStore } from '../../stores/session.store';
import { BACKGROUND_REFRESH_INFO } from '../../routing/route-loading.service';
import { describeFirstLoadStatesContract } from '../../../testing/first-load-states.contract';

let role: Role = 'admin';
beforeEach(() => { role = 'admin'; });
function signInAs(as: Role): void {
  patchState(unprotected(TestBed.inject(SessionStore)), {
    status: 'authenticated', username: as === 'admin' ? 'admin' : 'viewer1', role: as,
  });
}

installMatchMediaPolyfill();

/** Answered, so sb-equity-candles shows its chart and not a loading skeleton
 *  (several tests here assert the page has no skeleton once loaded). */
const CANDLES: EquityCandlesResponse = {
  tf: '1D', basis: 'mtm', currency_symbol: '€', has_more: false, recording_since: '2026-10-20T13:35:00Z',
  as_of: '2026-10-21T14:35:00Z',
  candles: [{ t: '2026-10-20', o: 100, h: 120, l: 90, c: 110, change: 10, change_pct: 10,
              samples: 4, skipped: 0, approx: false }],
};

// The whole Dashboard now mounts a real sb-equity-candles chart. jsdom has no
// canvas, so lightweight-charts' animation-frame draw would throw "Value is
// null" after an awaited test; nothing here asserts on pixels, so frames are
// dropped.
beforeEach(() => {
  vi.spyOn(window, 'requestAnimationFrame').mockReturnValue(0);
});
afterEach(() => vi.restoreAllMocks());

// v85: the explanatory drawers are real <dialog> elements (sb-drawer); jsdom
// has no showModal()/close(). See the polyfill for why <dialog> stays.
installDialogPolyfill();

/** Dashboard reads only currency() from ConnectionStore and
 *  values()/isLoaded()/update() from PreferencesStore -- stubbed rather than
 *  let their own onInit hooks issue real HTTP requests this spec does not
 *  care about. */
const connectionStub = { currency: signal('$'), marketActive: signal<boolean | null>(true) };
const preferencesStub = {
  values: signal({}),
  isLoaded: signal(true),
  update: () => undefined,
};

function payload(overrides: Partial<DashboardData> = {}): DashboardData {
  return {
    account_balance: 10000,
    open_pnl_pct: 1.2,
    open_pnl_amount: 120,
    heat_enforced_pct: 3, risk_of_loss_pct: 1, risk_of_loss_amount: 100,
    risk_cap_pct: 20,
    open_trades: 2,
    avg_confidence: 3.5,
    win_rate: 55,
    expectancy_r: 0.2,
    equity_30d: { points: [] } as never,
    position_premium: {},
    lifecycle: {},
    scope: 'all',
    ...overrides,
  } as DashboardData;
}

/** The four sb-trade-group panels each provide their own TradesStore and
 *  issue their own request the moment Dashboard's template is created --
 *  content projected via <ng-content> constructs its child components
 *  immediately, regardless of which branch sb-async happens to be showing
 *  at that instant. Not this spec's concern (trade-group.spec.ts covers
 *  it); flushed empty just to unblock the states this spec does care about. */
function flushTradeGroups(backend: HttpTestingController): void {
  for (const req of backend.match((r) => r.url === '/api/v1/trades')) {
    req.flush({ items: [], total: 0, page: 1, per_page: 6 });
  }
}

let intradayStub = intradayStoreStub();

function seed(): { fixture: ComponentFixture<Dashboard>; backend: HttpTestingController } {
  TestBed.resetTestingModule();
  intradayStub = intradayStoreStub();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideRouter([]),
      provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
      provideHttpClientTesting(),
      DashboardStore,
      { provide: LiveValuesStore, useClass: FakeLiveValues },
      { provide: ATTENTION_STORAGE, useValue: { getItem: () => '[]', setItem: () => undefined } },
      { provide: ConnectionStore, useValue: connectionStub },
      { provide: PreferencesStore, useValue: preferencesStub },
      { provide: EquityCandlesStore, useValue: equityCandlesStoreStub(CANDLES) },
      { provide: IntradayTrendStore, useValue: intradayStub },
    ],
  });
  signInAs(role);
  const fixture = TestBed.createComponent(Dashboard);
  const backend = TestBed.inject(HttpTestingController);
  return { fixture, backend };
}

function tradeRow(overrides: Partial<TradeRow>): TradeRow {
  return {
    id: 't1', origin: 'plan', status: 'CLOSED', ticker: 'AAPL',
    direction: 'bullish', strategy: null, horizon: null, tier: null, badge: null,
    confidence_level: null, confidence_score: null, quality_score: null,
    entry: 100, stop_loss: 95, target: 110, target2: null,
    banked_fraction: null, banked_exit_price: null, banked_r: null,
    risk_reward: null, shares: 5, open_shares: null, position_value: null,
    current_price: null, current_price_stale: false, exit_price: 110, realized_pnl_amount: 50,
    pnl_pct: 10, r_multiple: 2, held_hours: 1, opened_at: null, closed_at: null,
    has_note: false, today: true, created_at: null, trigger_price: null,
    follow_score: null, progress_pct: null, entry_pct: null, progress_band: null,
    blink_seconds: null, status_label: 'CLOSED', target_is_banked_tp1: false,
    stop_kind: 'risk', bar_kind: 'none', floor_r: null, price_r: null,
    headroom_r: null, distance_to_trigger_r: null, bars_to_expiry: null,
    leg_index: 0, leg_total: 1,
    ...overrides,
  } as TradeRow;
}

describe('Dashboard rowKey', () => {
  it('is unique for two leg-rows sharing one id', () => {
    const { fixture } = seed();
    const rowKey = (fixture.componentInstance as unknown as {
      rowKey: (r: TradeRow) => string;
    }).rowKey;

    // v79 splits a scaled-out position into one row per leg, and both legs
    // keep the plan's id -- so a key of `row.id` alone collides and the
    // table's trackBy drops one of the two rows.
    const tp1 = tradeRow({ leg_index: 0, leg_total: 2 });
    const runner = tradeRow({ leg_index: 1, leg_total: 2 });
    expect(rowKey(tp1)).not.toBe(rowKey(runner));
  });
});

describeFirstLoadStatesContract('Dashboard', () => {
  const { fixture, backend } = seed();
  return {
    fixture,
    failFirstLoad: async () => {
      flushTradeGroups(backend);
      backend
        .expectOne('/api/v1/dashboard?mode=today')
        .flush({ error: { code: 'unavailable', message: 'nope' } }, { status: 503, statusText: 'x' });
      await fixture.whenStable();
    },
  };
});

describe('Dashboard states', () => {
  it('shows the measured-zero empty state, not a spinner, when open_trades is 0', async () => {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    flushTradeGroups(backend);
    backend.expectOne('/api/v1/dashboard?mode=today').flush(payload({ open_trades: 0 }));
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('No active positions');
    expect(el.querySelector('.skeleton')).toBeNull();
  });

  it('keeps portfolio, performance, activity and movers when open_trades is 0', async () => {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    flushTradeGroups(backend);
    backend.expectOne('/api/v1/dashboard?mode=today').flush(payload({ open_trades: 0 }));
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('sb-portfolio-value')).not.toBeNull();
    expect(el.querySelector('sb-trading-performance')).not.toBeNull();
    expect(el.querySelector('sb-recent-activity')).not.toBeNull();
    expect(el.querySelector('sb-market-movers')).not.toBeNull();
  });

  it('heads the page with the route title, through RouteTitleService', () => {
    const { fixture } = seed();
    TestBed.inject(RouteTitleService).set('Dashboard');
    fixture.detectChanges();
    expect(routeHeading()).toBe('Dashboard');
  });
});

/** sb-async only projects its content (the panels, the positions table) in
 *  its success branch -- loading shows a skeleton instead -- so every test
 *  here has to seed and flush a real payload before it can find any of them. */
async function loaded(overrides: Partial<DashboardData> = {}) {
  const { fixture, backend } = seed();
  fixture.detectChanges();
  flushTradeGroups(backend);
  backend.expectOne('/api/v1/dashboard?mode=today').flush(payload(overrides));
  await fixture.whenStable();
  fixture.detectChanges();
  return fixture;
}

describe('Dashboard v85 layout', () => {
  it('keeps the dashboard focused on portfolio, performance, activity and movers', async () => {
    const fixture = await loaded();
    const el = fixture.nativeElement as HTMLElement;

    expect(el.querySelector('sb-portfolio-value')).not.toBeNull();
    expect(el.querySelector('sb-trading-performance')).not.toBeNull();
    expect(el.querySelector('sb-recent-activity')).not.toBeNull();
    expect(el.querySelector('sb-market-movers')).not.toBeNull();
    expect(el.querySelector('sb-watchlist-panel')).toBeNull();
    expect(el.querySelector('sb-exposure-by-horizon')).toBeNull();
  });

  it('renders one tabbed positions table, not four stacked groups', async () => {
    const fixture = await loaded();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelectorAll('sb-positions-table')).toHaveLength(1);
    expect(el.querySelector('sb-trade-group')).toBeNull();
  });

  it('feeds the tab counts from the lifecycle payload', async () => {
    const fixture = await loaded();
    const labels = [...(fixture.nativeElement as HTMLElement).querySelectorAll('[role="tab"] .label')]
      .map((el) => el.textContent?.replace(/\s+/g, ' ').trim());
    expect(labels[0]).toMatch(/^Pending \d+$/);
    expect(labels[1]).toMatch(/^Open \d+$/);
  });

  it('drops the old metric rows the panels replaced', async () => {
    const fixture = await loaded();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.primary:not(.slot)')).toBeNull();
    expect(el.querySelector('sb-chip-row.chips')).toBeNull();
    expect(el.querySelector('.lifecycle')).toBeNull();
  });

  it('has no Risk & Exposure or Account Info panel', async () => {
    const fixture = await loaded();
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).not.toContain('Risk & Exposure');
    expect(text).not.toContain('Account Info');
  });

  it('has no Risk used card and no Paper account caption', async () => {
    const fixture = await loaded();
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).not.toContain('Risk used');
    expect(text).not.toContain('Paper account');
  });

  describe('Today and Period modes', () => {
    const today = { amount: 42.5, pct: 0.6, n: 3, wins: 2, losses: 1 };
    const scoped = { amount: 900, pct: 9, n: 30, wins: 18, losses: 12 };
    const labels = (el: HTMLElement) => [...el.querySelectorAll('sb-metric-card .label')]
      .map((l) => l.textContent!.trim());
    const card = (el: HTMLElement, label: string) => [...el.querySelectorAll<HTMLElement>('sb-metric-card')]
      .find((c) => c.querySelector('.label')!.textContent!.trim() === label)!;

    it('has no separate Realised P&L panel', async () => {
      const fixture = await loaded({ scope: { mode: 'today' }, realized: today });
      const el = fixture.nativeElement as HTMLElement;
      expect(el.querySelector('sb-realized-pnl')).toBeNull();
      const stack = el.querySelector('.performance-stack')!;
      expect([...stack.children].map((c) => c.tagName.toLowerCase())).toEqual(['sb-trading-performance']);
    });

    it("opens in Today: a Realised today card with today's counts, no period card", async () => {
      const fixture = await loaded({ scope: { mode: 'today' }, realized: today });
      const el = fixture.nativeElement as HTMLElement;
      expect(labels(el)).toContain('Realised today');
      expect(labels(el)).not.toContain('Realised in period');
      expect(card(el, 'Realised today').textContent).toContain('+0.60% · 3 closed · 2W 1L');
      expect(el.querySelector('[data-preset="1D"]')!.textContent!.trim()).toBe('Today');
    });

    it('switches to Period on a wider preset: Realised today stays today, the period card joins it', async () => {
      const fixture = await loaded({ scope: { mode: 'today' }, realized: today });
      const backend = TestBed.inject(HttpTestingController);
      const store = TestBed.inject(DashboardStore);
      store.setPreset('1M');
      fixture.detectChanges();
      // The window-scoped cards ring while the new period loads; the point-in-time ones and today's do not.
      const busy = [...fixture.nativeElement.querySelectorAll('sb-metric-card.loading .label')]
        .map((l) => (l as HTMLElement).textContent!.trim());
      expect(busy).toEqual(expect.arrayContaining(['Win rate', 'Expectancy', 'Payoff ratio', 'Realised in period']));
      expect(busy).not.toContain('Open trades');
      expect(busy).not.toContain('Open P&L');
      expect(busy).not.toContain('Realised today');

      backend.match((r) => r.url === '/api/v1/dashboard').forEach((r) => r.flush(payload({ scope: { mode: 'range' }, realized: scoped })));
      fixture.detectChanges();
      const el = fixture.nativeElement as HTMLElement;
      expect(labels(el)).toHaveLength(8);
      expect(card(el, 'Realised today').textContent).toContain('3 closed');
      expect(card(el, 'Realised in period').textContent).toContain('1M');
    });

    it("keeps the Open positions table and its counts on today's closes in Period mode", async () => {
      const fixture = await loaded({ lifecycle: { CLOSED: 3, CANCELLED: 1 } as never });
      const backend = TestBed.inject(HttpTestingController);
      const store = TestBed.inject(DashboardStore);
      const table = fixture.debugElement.query(By.directive(PositionsTable))
        .componentInstance as PositionsTable;
      expect([table.today(), table.closedWindow(), table.counts()['CLOSED']]).toEqual([true, null, 3]);

      store.setPreset('3M');
      backend.match((r) => r.url === '/api/v1/dashboard')
        .forEach((r) => r.flush(payload({ scope: { mode: 'range' }, lifecycle: { CLOSED: 50, CANCELLED: 7 } as never })));
      fixture.detectChanges();
      expect([table.today(), table.closedWindow(), table.counts()['CLOSED'], table.counts()['CANCELLED']])
        .toEqual([true, null, 3, 1]);
    });
  });

  it('sends the chart Latest button back to Today, moving the chart and every figure', async () => {
    const fixture = await loaded({ scope: { mode: 'today' } });
    const store = TestBed.inject(DashboardStore);
    store.setPreset('3M');
    fixture.detectChanges();
    const seq = store.chartTarget().seq;
    const panel = fixture.debugElement.query(By.directive(TradingPerformance))
      .componentInstance as TradingPerformance;
    panel.viewReset.emit();
    fixture.detectChanges();
    expect(store.preset()).toBe('1D');
    expect(store.scope()).toBe('today');
    expect(store.chartTarget().seq).toBeGreaterThan(seq);
  });

  it('gives every panel on the page a tooltip saying what it is about', async () => {
    const fixture = await loaded();
    const panels = [...(fixture.nativeElement as HTMLElement).querySelectorAll<HTMLElement>('sb-panel')];
    expect(panels.length).toBeGreaterThanOrEqual(4);
    for (const section of panels) {
      const heading = section.querySelector('h2')?.textContent?.trim();
      expect(section.hasAttribute('title'), heading).toBe(false);
      // Its own hint or the shared one: always something a tap or a keyboard focus can open.
      expect(section.querySelector('header sb-hint'), heading).not.toBeNull();
    }
    const titles = panels.map((p) => p.querySelector('header [role="tooltip"]')?.textContent?.trim());
    expect(titles).toEqual(expect.arrayContaining([withBasis(PANEL_HELP.tradingPerformance)]));
  });

  it('explains each KPI card through a hint beside its label, payoff ratio included', async () => {
    const fixture = await loaded();
    const cards = [...(fixture.nativeElement as HTMLElement).querySelectorAll<HTMLElement>('sb-metric-card')];
    expect(cards.length).toBe(7);
    for (const card of cards) {
      const label = card.querySelector('.label')!.textContent!.trim();
      expect(card.hasAttribute('title'), label).toBe(false);
      expect(card.querySelector('.label-row sb-hint [role="tooltip"]')?.textContent?.trim(), label).toBeTruthy();
    }
    const payoff = cards.find((c) => c.querySelector('.label')!.textContent!.trim() === 'Payoff ratio')!;
    expect(payoff.querySelector('.label-row sb-hint [role="tooltip"]')!.textContent).toContain('average winning trade divided by the average losing trade');
  });

  it('routes the panel presets back into the store (v181 §1)', async () => {
    const fixture = await loaded();
    const el = fixture.nativeElement as HTMLElement;
    const store = TestBed.inject(DashboardStore);
    el.querySelector<HTMLButtonElement>('[data-preset="All"]')!.click();
    fixture.detectChanges();
    expect(store.scope()).toBe('all');
    el.querySelector<HTMLButtonElement>('[data-preset="1M"]')!.click();
    fixture.detectChanges();
    expect(store.preset()).toBe('1M');
    expect(store.scope()).toBe('range');
  });

});

/* -- v177: the Plan cell's runner forms on the positions table ---------- */

/** `loaded()`, but the positions table's trades request is answered with
 *  `items` instead of empty (the table constructs, and requests, before the
 *  dashboard payload lands). One `#planCell` template serves every tab, so
 *  the tab only changes which rows arrive. */
async function loadedWithRows(items: TradeRow[]): Promise<HTMLElement> {
  const { fixture, backend } = seed();
  fixture.detectChanges();
  for (const req of backend.match((r) => r.url === '/api/v1/trades')) {
    req.flush({ items, total: items.length, page: 1, per_page: 10 });
  }
  backend.expectOne('/api/v1/dashboard?mode=today').flush(payload());
  await fixture.whenStable();
  fixture.detectChanges();
  return fixture.nativeElement as HTMLElement;
}

describe('Dashboard Plan cell for runners (v177)', () => {
  const runner = tradeRow({
    id: 'p1', status: 'PARTIAL', status_label: 'PARTIAL', direction: 'bearish',
    entry: 60.67, stop_loss: 52.437, target: null, target_is_banked_tp1: true,
    stop_kind: 'trailing', bar_kind: 'trailing', banked_fraction: 0.5,
    banked_exit_price: 58.33, banked_r: 1.98, exit_price: null,
    risk_stop: 61.85, runner_best: 49.94, tp1: 58.33,
    best_pnl_pct: 17.69, stop_pnl_pct: 13.57, leg_index: 1, leg_total: 2,
  });
  const tp1Leg = tradeRow({
    id: 'p1', status: 'CLOSED', direction: 'bearish', entry: 60.67,
    stop_loss: 52.437, target: null, target_is_banked_tp1: true,
    stop_kind: 'trailing', bar_kind: 'trailing', exit_price: 58.33,
    risk_stop: 61.85, runner_best: 49.94, tp1: null, best_pnl_pct: null,
    stop_pnl_pct: null, runner_exit_price: null, leg_index: 0, leg_total: 2,
  });
  const closedRunner = tradeRow({
    id: 'c1', status: 'CLOSED', direction: 'bearish', entry: 60.67,
    stop_loss: 61.85, target: 58.33, exit_price: 52.44, tp1: null,
    runner_exit_price: 52.44, runner_exit_reason: 'giveback', leg_index: 1, leg_total: 2,
  });

  it('reads a PARTIAL trailing runner on two lines', async () => {
    const [cell] = (await loadedWithRows([runner])).querySelectorAll('sb-plan-cell');
    expect(cell.querySelector('.l1')!.textContent!.replace(/\s+/g, ' ').trim())
      .toBe('60.67 → 58.33 / 61.85');
    expect(cell.querySelector('.l2')!.textContent!.replace(/\s+/g, ' ').trim())
      .toBe('Trail 49.94 → 52.44 (+17.7% / +13.6%)');
  });

  it('keeps today\'s cell on the TP1-leg row of a PARTIAL plan', async () => {
    const [cell] = (await loadedWithRows([tp1Leg])).querySelectorAll('sb-plan-cell');
    expect(cell.querySelector('.runner')).toBeNull();
  });

  it('keeps a closed runner leg\'s own target and shows where it closed', async () => {
    const [cell] = (await loadedWithRows([closedRunner])).querySelectorAll('sb-plan-cell');
    expect(cell.textContent!.replace(/\s+/g, ' ').trim()).toBe('60.67 → 58.33 / 61.85 · 52.44');
    expect(cell.querySelector('.closed-icon')).not.toBeNull();
    expect(cell.querySelector('[title]')!.getAttribute('title')).toContain('Target 58.33');
  });
});

describe('Dashboard explanatory help', () => {
  it('merges the Open positions help into one tooltip', async () => {
    const fixture = await loaded();
    const el = fixture.nativeElement as HTMLElement;
    const hint = el.querySelector<HTMLElement>('sb-hint.lifecycle-hint')!;
    expect(hint).not.toBeNull();
    // v240 §4 correction: the "?" opt-in is gone; this help draws info too.
    const trigger = hint.querySelector('button.trigger')!;
    expect(trigger.getAttribute('aria-label')).toBe('About open positions');
    expect(trigger.querySelector('sb-icon svg path')!.getAttribute('d'))
      .toBe('M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z M12 11v5.5 M12 7.6v.1');
    expect(trigger.textContent!.trim()).toBe('');
    hint.dispatchEvent(new MouseEvent('mouseenter'));
    fixture.detectChanges();
    expect(el.querySelector<HTMLElement>('sb-hint.lifecycle-hint [role="tooltip"]')!.hasAttribute('data-popover-open')).toBe(true);
    expect(el.textContent).toContain('Only trades that meet');
    expect(el.querySelector('sb-hint.lifecycle-hint sb-plan-lifecycle-diagram')).not.toBeNull();
    expect(el.textContent).toContain('Share counts are snapshotted');
    expect(el.querySelectorAll('sb-panel.positions-panel sb-hint')).toHaveLength(1);
  });

  it('does not render a second sizing help trigger', async () => {
    const fixture = await loaded();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('[data-info="sizing"]')).toBeNull();
  });

  it('drops the prices footnote button and its drawer', async () => {
    const fixture = await loaded();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('[data-info="prices"]')).toBeNull();
    expect(el.textContent).not.toContain('About prices');
  });
});

const THIRTY_POINTS = { points: Array.from({ length: 30 }, (_, i) => i) } as never;

describe('Dashboard portfolio value', () => {
  it('draws equity candles with timeframe chips instead of the 30-day sparkline (v172)', async () => {
    const fixture = await loaded({ equity_30d: THIRTY_POINTS });
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('sb-portfolio-value sb-equity-candles')).not.toBeNull();
    expect(el.querySelector('sb-portfolio-value sb-sparkline')).toBeNull();
    const chips = [...el.querySelectorAll('sb-equity-candles [aria-label="Candle interval"] button')]
      .map((b) => b.textContent!.trim());
    expect(chips).toEqual(['1H', '4H', '1D', '1W']);
  });
});

describe('Dashboard v85 close-all', () => {
  // ConfirmDialog exposes no [role="dialog"]/[data-confirm] of its own --
  // every existing consumer (controls.spec.ts) reads the native `dialog`
  // element and its `.open` property. The confirm button is found by its
  // `confirm` class through ui/testing/confirm.ts, not by position.
  const dialogText = (el: HTMLElement) => el.querySelector('sb-confirm-dialog dialog')!.textContent!;
  const isDialogOpen = (el: HTMLElement) =>
    el.querySelector<HTMLDialogElement>('sb-confirm-dialog dialog')!.open;
  // v254 §2: closing trades needs a hold; specs confirm the keyboard way.
  const clickConfirm = (fixture: ComponentFixture<Dashboard>) =>
    confirmTwoStep(fixture.nativeElement as HTMLElement, fixture);

  it('holds the close-all confirm (v254 §2)', async () => {
    const fixture = await loaded({ lifecycle: { ACTIVE: 2, PARTIAL: 1 } as never });
    const dialog = fixture.debugElement.query(By.directive(ConfirmDialog)).componentInstance as ConfirmDialog;
    expect(dialog.requireHold()).toBe(true);
  });

  /** Opens the dropdown and picks one of its three menu items by label
   *  ("Close all open", "Close all partial", "Close all open/partial"). */
  function pickCloseAllScope(fixture: ComponentFixture<Dashboard>, label: string): void {
    const el = fixture.nativeElement as HTMLElement;
    el.querySelector<HTMLButtonElement>('[data-action="close-all"]')!.click();
    fixture.detectChanges();
    const item = [...el.querySelectorAll<HTMLButtonElement>('[role="menuitem"]')]
      .find((b) => b.textContent!.trim() === label)!;
    item.click();
    fixture.detectChanges();
  }

  it('opens a menu of three scopes rather than closing everything on one click', async () => {
    const fixture = await loaded({ lifecycle: { ACTIVE: 2, PARTIAL: 1 } as never });
    const el = fixture.nativeElement as HTMLElement;

    el.querySelector<HTMLButtonElement>('[data-action="close-all"]')!.click();
    fixture.detectChanges();

    const items = [...el.querySelectorAll<HTMLButtonElement>('[role="menuitem"]')]
      .map((b) => b.textContent!.trim());
    expect(items).toEqual(['Close all open', 'Close all partial', 'Close all open/partial']);
    // Picking a scope is what opens the confirm dialog, not the trigger click.
    expect(isDialogOpen(el)).toBe(false);
  });

  it('asks before closing, and says what closing means', async () => {
    const fixture = await loaded({ lifecycle: { ACTIVE: 2, PARTIAL: 1 } as never });
    const backend = TestBed.inject(HttpTestingController);
    const el = fixture.nativeElement as HTMLElement;

    pickCloseAllScope(fixture, 'Close all open/partial');

    expect(isDialogOpen(el)).toBe(true);
    expect(dialogText(el)).toContain('realis');   // realise/realised
    expect(dialogText(el)).not.toContain('delete');
    // Nothing has been sent yet.
    backend.expectNone((r) => r.url.startsWith('/api/v1/trades/close-open'));
  });

  it('posts once confirmed and refetches the page', async () => {
    const fixture = await loaded({ lifecycle: { ACTIVE: 2, PARTIAL: 1 } as never });
    const backend = TestBed.inject(HttpTestingController);
    pickCloseAllScope(fixture, 'Close all open/partial');
    clickConfirm(fixture);

    const req = backend.expectOne('/api/v1/trades/close-open?scope=open_partial');
    expect(req.request.method).toBe('POST');
    req.flush({ closed: 2, failed: 0, tickers: ['ASTS', 'HOOD'] });
    backend.expectOne('/api/v1/dashboard?mode=today').flush(payload());
  });

  it('closes only the picked scope', async () => {
    const fixture = await loaded({ lifecycle: { ACTIVE: 2, PARTIAL: 1 } as never });
    const backend = TestBed.inject(HttpTestingController);
    const el = fixture.nativeElement as HTMLElement;

    pickCloseAllScope(fixture, 'Close all open');
    expect(dialogText(el)).toContain('Close all open positions?');
    clickConfirm(fixture);

    backend.expectOne('/api/v1/trades/close-open?scope=open')
      .flush({ closed: 2, failed: 0, tickers: ['ASTS', 'HOOD'] });
    backend.expectOne('/api/v1/dashboard?mode=today').flush(payload());
  });

  it('reports a partial failure rather than claiming success', async () => {
    const fixture = await loaded({ lifecycle: { ACTIVE: 2, PARTIAL: 1 } as never });
    const backend = TestBed.inject(HttpTestingController);
    pickCloseAllScope(fixture, 'Close all open/partial');
    clickConfirm(fixture);

    backend.expectOne('/api/v1/trades/close-open?scope=open_partial')
      .flush({ closed: 1, failed: 1, tickers: ['ASTS'] });
    backend.expectOne('/api/v1/dashboard?mode=today').flush(payload());

    const toast = TestBed.inject(ToastService);
    expect(toast.toasts().at(-1)?.message).toContain('1 failed');
  });

  it('offers nothing to close when the book is empty', async () => {
    // Default payload's lifecycle is {} -- zero ACTIVE/PARTIAL. A confirm
    // dialog for a no-op is a question with one answer.
    const fixture = await loaded();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector<HTMLButtonElement>('[data-action="close-all"]')!.disabled).toBe(true);
  });

  it('puts no destructive bulk operations on this panel -- D14', async () => {
    // clear-open and clear-history DELETE records. They stay where they live
    // today; one click from a close-the-book action is how the wrong one
    // gets pressed.
    const fixture = await loaded();
    const text = (fixture.nativeElement as HTMLElement).textContent ?? '';
    expect(text).not.toContain('Clear open');
    expect(text).not.toContain('Clear history');
  });
});

describe('dead card-mode contract', () => {
  const read = (p: string) => readFileSync(join(process.cwd(), p), 'utf8');

  it('no longer reads variables nothing sets', () => {
    // v80 D4 removed card mode and with it .card-value; --cell-wrap and
    // --sep-wrap have been set by nothing since. Reading them made the
    // widest cell on the page permanently nowrap behind a comment claiming
    // it was handled.
    const src = `${read('src/app/workspaces/dashboard/dashboard.ts')}\n${componentCss('app/workspaces/dashboard/dashboard.ts')}`;
    expect(src).not.toMatch(/--cell-wrap/);
    expect(src).not.toMatch(/--sep-wrap/);
  });

  it('data-table no longer cites the superseded v18 decision', () => {
    // The TS text and the compiled styles: a style comment survives Sass.
    expect(`${read('src/app/ui/data-table/data-table.ts')}\n${componentCss('app/ui/data-table/data-table.ts')}`)
      .not.toMatch(/Cards instead of a table/);
  });
});

/* -- v95 C3 -- panel order ------------------------------------------------- */

describe('Dashboard panel order', () => {
  it('leads with Trading performance, then open positions, at every band', () => {
    // v95 C3 put performance first because a phone buried the portfolio
    // figure, win rate and expectancy under a ~900px table; v195 split them
    // into a KPI strip that repeated the panel's own cards. The strip is
    // merged into the panel, which leads again.
    for (const band of ['xs', 'sm', 'md', 'lg', 'xl'] as const) {
      expect(DASHBOARD_PANEL_ORDER[band]).toEqual(['performance', 'positions', 'activity', 'flips', 'held', 'movers']);
    }
  });

  it('no longer carries an undeclared breakpoint', () => {
    const srcCss = componentCss('app/workspaces/dashboard/dashboard.ts');
    const allowed = new Set(['639', '1023', '1439', '1919', '640', '1024', '1440', '1920']);
    const widths = [...srcCss.matchAll(/\(\s*(?:max|min)-width:\s*(\d+)px\s*\)/g)].map((m) => m[1]);
    expect(widths.length).toBeGreaterThan(0);
    expect(widths.filter((w) => !allowed.has(w))).toEqual([]);
  });
});

/* -- v95 C4 -- Open Positions column floors -------------------------------- */

describe('DASHBOARD_COLUMNS', () => {
  it('reuses tradeColumns() rather than a second, driftable floor list', () => {
    // Every entry v95 C2 declared a floor on carries it here too, because
    // this is literally that same function's return value.
    expect(DASHBOARD_COLUMNS.length).toBeGreaterThan(0);
    expect(DASHBOARD_COLUMNS.filter((c) => c.inlineFrom === undefined)).toEqual([]);
  });

  it('offers no Badge column, so no row, card or expansion can show it', () => {
    expect(DASHBOARD_COLUMNS.map((c) => c.key)).not.toContain('badge');
  });

  it('keeps the never-collapsed columns, bar the removed badge, inline on a tablet (v195 correction 8)', () => {
    // Open positions is where a stop is checked before acting: it must not sit
    // one tap away in the row expansion at 640-1023px.
    for (const key of NEVER_COLLAPSED_COLUMNS.filter((k) => k !== 'badge')) {
      const column = DASHBOARD_COLUMNS.find((c) => c.key === key);
      expect(column, `missing column: ${key}`).toBeDefined();
      expect(isInline(column!.inlineFrom, 'sm'), `${key} collapses at sm`).toBe(true);
    }
  });
});

describe('Dashboard price age (v201)', () => {
  /** Open rows carry a live pnl_pct from the server, so the age has to sit
   *  on that branch of the P&L cell, not only on the projected one a
   *  PENDING row falls through to (found by the V171-33 Playwright pass). */
  async function withActiveRow(row: Partial<TradeRow>) {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    for (const req of backend.match((r) => r.url === '/api/v1/trades')) {
      const active = req.request.params.get('status') === 'ACTIVE';
      req.flush({ items: active ? [tradeRow({ status: 'ACTIVE', pnl_pct: 0.9, ...row })] : [], total: active ? 1 : 0, page: 1, per_page: 20 });
    }
    backend.expectOne('/api/v1/dashboard?mode=today').flush(payload({ lifecycle: { ACTIVE: 1 } as never }));
    await fixture.whenStable();
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('the open P&L cell renders through sb-market-value with its age', async () => {
    const asOf = new Date(Date.now() - 75_000).toISOString();
    const el = await withActiveRow({ price_as_of: asOf });
    // v248: NOW is now sb-position-price (its own sb-market-value), so find the P&L cell's.
    const cell = el.querySelector('sb-positions-table tbody sb-position-figure')!.closest('sb-market-value');
    expect(cell).not.toBeNull();
    expect(cell!.querySelector('.mv-age')?.textContent?.trim()).toBe('1 min ago');
    expect(el.querySelector('sb-age-hint')).toBeNull();
  });

  it('a closed row\'s final P&L carries no age or refresh mark', async () => {
    const el = await withActiveRow({ status: 'CLOSED', pnl_pct: 2.5, price_as_of: null, price_refreshing: false });
    expect(el.querySelector('sb-positions-table tbody sb-position-figure')!.closest('sb-market-value')).toBeNull();
    expect(el.querySelector('sb-positions-table tbody .mv-age')).toBeNull();
  });

  it('a projected (pending) P&L cell also renders through sb-market-value', async () => {
    const asOf = new Date(Date.now() - 75_000).toISOString();
    const el = await withActiveRow({ pnl_pct: null, price_as_of: asOf, current_price: 101 });
    expect(el.querySelector('sb-positions-table tbody .pnl-plan sb-market-value')).not.toBeNull();
  });

  it('the open-positions panel has a Refresh control for the open tickers', async () => {
    const el = await withActiveRow({});
    expect(el.querySelector('.positions-panel sb-market-refresh')).not.toBeNull();
  });

  it('the rendered positions table shows no Badge header or value', async () => {
    const el = await withActiveRow({ badge: 'WEAK' });
    const table = el.querySelector('sb-positions-table')!;
    expect(table.querySelector('tbody')).not.toBeNull();
    expect(table.querySelector('[data-col="badge"]')).toBeNull();
    expect(table.textContent).not.toContain('Badge');
    expect(table.textContent).not.toContain('WEAK');
  });
});

/* v179 §3.2: the trade drawer, driven through a real router so the URL,
 * history and the route's rerun rule are what is tested. The route copies
 * the production rerun rule and counts its resolver runs. */
@Component({ template: '' })
class TradePage {}

let resolverRuns = 0;

const ACTIVITY_ROW = tradeRow({
  id: 't1', ticker: 'AAPL', status: 'ACTIVE', status_label: 'Open', opened_at: '2026-10-20T10:00:00Z',
  pnl_pct: null, realized_pnl_amount: null, exit_price: null, current_price: 105, open_shares: 5,
});

/** Answers the page's own requests: the activity feed's trades query (no
 *  status) gets `recentRows`, the positions table's (status set) nothing. */
async function answer(harness: RouterTestingHarness, backend: HttpTestingController, recentRows: TradeRow[]) {
  for (const req of backend.match((r) => r.url === '/api/v1/trades')) {
    const rows = req.request.params.has('status') ? [] : recentRows;
    req.flush({ items: rows, total: rows.length, page: 1, per_page: 20 });
  }
  for (const req of backend.match('/api/v1/dashboard?mode=today')) req.flush(payload());
  await harness.fixture.whenStable();
  harness.detectChanges();
}

async function routed(url: string) {
  resolverRuns = 0;
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideRouter([
        {
          path: 'dashboard', component: Dashboard,
          runGuardsAndResolvers: dashboardRoutes[0].runGuardsAndResolvers,
          resolve: { ready: () => { resolverRuns += 1; return true; } },
        },
        { path: 'trades/:id', component: TradePage },
      ], withRouterConfig({ onSameUrlNavigation: 'reload' })), // as app.config.ts
      provideLocationMocks(),
      provideMotion(false),
      provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
      provideHttpClientTesting(),
      DashboardStore,
      { provide: LiveValuesStore, useClass: FakeLiveValues },
      { provide: ConnectionStore, useValue: connectionStub },
      { provide: PreferencesStore, useValue: preferencesStub },
      { provide: EquityCandlesStore, useValue: equityCandlesStoreStub(CANDLES) },
      { provide: IntradayTrendStore, useValue: intradayStoreStub() },
    ],
  });
  signInAs(role);
  const harness = await RouterTestingHarness.create(url);
  // The app's bootstrap listener (initialNavigation) is what subscribes the
  // Router to popstate; the harness never runs it, so Back would be ignored.
  TestBed.inject(Router).setUpLocationChangeListener();
  const backend = TestBed.inject(HttpTestingController);
  const location = TestBed.inject(Location) as SpyLocation;
  return { harness, backend, location };
}

async function settled(harness: RouterTestingHarness) {
  await harness.fixture.whenStable();
  harness.detectChanges();
}

/** The open trade's drawer: sb-split-host's sb-drawer, once it holds a trade (drawer mode in jsdom). */
const drawer = (harness: RouterTestingHarness): HTMLElement | null => {
  const host = harness.routeNativeElement!.querySelector('sb-split-host.positions-split');
  return host?.querySelector('sb-trade-drawer') ? host.querySelector<HTMLElement>('sb-drawer') : null;
};

async function answerPositions(harness: RouterTestingHarness, backend: HttpTestingController, rows: TradeRow[]) {
  for (const req of backend.match((r) => r.url === '/api/v1/trades' && r.params.has('status'))) {
    req.flush({ items: rows, total: rows.length, page: 1, per_page: 20 });
  }
  await settled(harness);
}

/** The Dashboard with two open positions in its table. */
async function withPositions() {
  const page = await routed('/dashboard');
  await answer(page.harness, page.backend, []);
  const table = page.harness.routeDebugElement!.query(By.directive(PositionsTable));
  const p1 = tradeRow({ id: 'p1', ticker: 'HOOD', status: 'ACTIVE' });
  const p2 = tradeRow({ id: 'p2', ticker: 'PLTR', status: 'ACTIVE' });
  const reload = async (rows: TradeRow[]) => {
    table.injector.get(TradesStore).load();
    await answerPositions(page.harness, page.backend, rows);
  };
  await reload([p1, p2]);
  const open = async (row: TradeRow) => {
    (table.componentInstance as PositionsTable).rowActivate.emit(row);
    await settled(page.harness);
  };
  const heading = () => drawer(page.harness)?.querySelector('header h2')?.textContent?.trim();
  const next = async () => {
    drawer(page.harness)!.querySelector<HTMLButtonElement>('.step-next')!.click();
    await settled(page.harness);
  };
  /** The activity feed refetches: `recentSettled` flips under an unchanged URL. */
  const reloadRecent = async () => {
    (page.harness.routeDebugElement!.componentInstance as unknown as { recent: { load(): void } }).recent.load();
    page.harness.detectChanges();
    await answer(page.harness, page.backend, []);
    await settled(page.harness);
  };
  return { ...page, p1, p2, reload, open, heading, next, reloadRecent };
}

describe('Dashboard trade drawer (v179 §3.2)', () => {
  it('opens an activity row in the drawer and pushes ?trade=', async () => {
    const { harness, backend, location } = await routed('/dashboard');
    await answer(harness, backend, [ACTIVITY_ROW]);
    const before = location.urlChanges.length;
    harness.routeNativeElement!.querySelector<HTMLButtonElement>('sb-recent-activity button.event-hit')!.click();
    await settled(harness);
    expect(drawer(harness)?.querySelector('header h2')?.textContent?.trim()).toBe('AAPL');
    expect(location.path()).toBe('/dashboard?trade=t1');
    expect(location.urlChanges.slice(before)).toEqual(['/dashboard?trade=t1']);
  });

  it('fetches only the detail chart and re-runs no resolver when only the trade changes', async () => {
    const { harness, backend } = await routed('/dashboard');
    await answer(harness, backend, [ACTIVITY_ROW]);
    backend.match(() => true);              // drain anything unrelated to the drawer
    const runs = resolverRuns;
    harness.routeNativeElement!.querySelector<HTMLButtonElement>('sb-recent-activity button.event-hit')!.click();
    await settled(harness);
    expect(drawer(harness)).not.toBeNull();
    expect(backend.match((r) => r.url !== '/api/v1/market/chart/AAPL')).toEqual([]);
    expect(resolverRuns).toBe(runs);
  });

  it('closes on Back', async () => {
    const { harness, backend, location } = await routed('/dashboard');
    await answer(harness, backend, [ACTIVITY_ROW]);
    harness.routeNativeElement!.querySelector<HTMLButtonElement>('sb-recent-activity button.event-hit')!.click();
    await settled(harness);
    location.back();
    // The Router starts a popstate navigation from a setTimeout (Angular's
    // HistoryStateManager), which whenStable() does not wait for.
    await new Promise((resolve) => setTimeout(resolve));
    await settled(harness);
    expect(location.path()).toBe('/dashboard');
    expect(drawer(harness)).toBeNull();
  });

  it('goes back on × after an in-page open, adding no history entry', async () => {
    const { harness, backend, location } = await routed('/dashboard');
    await answer(harness, backend, [ACTIVITY_ROW]);
    harness.routeNativeElement!.querySelector<HTMLButtonElement>('sb-recent-activity button.event-hit')!.click();
    await settled(harness);
    const back = vi.spyOn(location, 'back');
    const before = location.urlChanges.length;
    drawer(harness)!.querySelector<HTMLButtonElement>('.close')!.click();
    // SpyLocation.back() moves path() synchronously; the Router's popstate
    // navigation starts from a setTimeout, so let it run and settle first.
    await new Promise((resolve) => setTimeout(resolve));
    await settled(harness);
    expect(back).toHaveBeenCalledTimes(1);
    expect(location.path()).toBe('/dashboard');
    // Router bookkeeping may re-write the current entry; a push would be a
    // plain URL in urlChanges, a replace is prefixed 'replace: '.
    expect(location.urlChanges.slice(before).filter((url) => !url.startsWith('replace: '))).toEqual([]);
    expect(drawer(harness)).toBeNull();
  });

  it('opens a position row on every device: the table emits, the Dashboard holds the row', async () => {
    const { harness, backend, location } = await routed('/dashboard');
    await answer(harness, backend, []);
    const table = harness.routeDebugElement!.query(By.directive(PositionsTable));
    expect((table.componentInstance as { phoneTap: () => string }).phoneTap()).toBe('emit');
    const position = tradeRow({ id: 'p9', ticker: 'HOOD', status: 'ACTIVE', opened_at: '2026-10-20T09:00:00Z' });
    (table.componentInstance as PositionsTable).rowActivate.emit(position);
    await settled(harness);
    expect(drawer(harness)?.querySelector('header h2')?.textContent?.trim()).toBe('HOOD');
    expect(location.path()).toBe('/dashboard?trade=p9');
  });

  it('waits for the activity rows on a cold link, then opens the trade', async () => {
    const { harness, backend, location } = await routed('/dashboard?trade=t1');
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate');
    harness.detectChanges();
    expect(drawer(harness)).toBeNull();
    expect(navigate).not.toHaveBeenCalled();
    await answer(harness, backend, [ACTIVITY_ROW]);
    expect(drawer(harness)?.querySelector('header h2')?.textContent?.trim()).toBe('AAPL');
    expect(location.path()).toBe('/dashboard?trade=t1');
  });

  it('removes the parameter with replaceUrl on × after a cold open', async () => {
    const { harness, backend, location } = await routed('/dashboard?trade=t1');
    await answer(harness, backend, [ACTIVITY_ROW]);
    const back = vi.spyOn(location, 'back');
    drawer(harness)!.querySelector<HTMLButtonElement>('.close')!.click();
    await settled(harness);
    expect(back).not.toHaveBeenCalled();
    expect(location.path()).toBe('/dashboard');
    expect(location.urlChanges.at(-1)).toBe('replace: /dashboard');
    expect(drawer(harness)).toBeNull();
  });

  it('sends a link whose trade is not loaded to the full trade page, replacing the entry', async () => {
    const { harness, backend, location } = await routed('/dashboard?trade=gone');
    await answer(harness, backend, [ACTIVITY_ROW]);
    await settled(harness);
    expect(location.path()).toBe('/trades/gone');
    expect(location.urlChanges.at(-1)).toBe('replace: /trades/gone');
  });

  it('opens the full trade page from the drawer link', async () => {
    const { harness, backend, location } = await routed('/dashboard');
    await answer(harness, backend, [ACTIVITY_ROW]);
    harness.routeNativeElement!.querySelector<HTMLButtonElement>('sb-recent-activity button.event-hit')!.click();
    await settled(harness);
    drawer(harness)!.querySelector<HTMLAnchorElement>('a.full-trade')!.click();
    await settled(harness);
    expect(location.path()).toBe('/trades/t1');
  });

  it('steps through the open positions and says when the open one leaves the table (v254 §1.4)', async () => {
    const page = await withPositions();
    await page.open(page.p1);
    expect(drawer(page.harness)!.querySelector('header sb-trade-drawer-header .paper-marker')!.textContent!.trim()).toBe('Paper trade');
    await page.next();
    expect(page.heading()).toBe('PLTR');
    expect(page.location.path()).toBe('/dashboard?trade=p1');
    await page.reload([page.p1]);
    const host = page.harness.routeNativeElement!.querySelector('sb-split-host.positions-split')!;
    expect(host.querySelector('.vanished')!.textContent).toContain('This item is no longer in the list');
    expect(host.querySelector('sb-trade-drawer')).toBeNull();
  });

  it('keeps the stepped trade when the activity rows reload under an unchanged link (v254 §1.4)', async () => {
    const page = await withPositions();
    await page.open(page.p1);
    await page.next();
    await page.reloadRecent();
    expect(page.heading()).toBe('PLTR');
    expect(page.location.path()).toBe('/dashboard?trade=p1');
  });

  it('shows the linked trade again when a link to it is followed after stepping away (v254 final review)', async () => {
    const page = await withPositions();
    await page.open(page.p1);
    await page.next();
    expect(page.heading()).toBe('PLTR');
    // A toast's link: the URL already on screen.
    await TestBed.inject(Router).navigate(['/dashboard'], { queryParams: { trade: 'p1' } });
    await settled(page.harness);
    expect(page.heading()).toBe('HOOD');
    expect(page.location.path()).toBe('/dashboard?trade=p1');
  });

  it('keeps the stepped trade through a background refresh of the same URL (v254 §1.4)', async () => {
    const page = await withPositions();
    await page.open(page.p1);
    await page.next();
    const router = TestBed.inject(Router);
    // As RouteRefreshService asks after a successful mutation.
    await router.navigateByUrl(router.url, { onSameUrlNavigation: 'reload', replaceUrl: true, info: BACKGROUND_REFRESH_INFO });
    await settled(page.harness);
    expect(page.heading()).toBe('PLTR');
    expect(page.location.path()).toBe('/dashboard?trade=p1');
  });

  it('keeps a keyboard selection, which has no ?trade=, when the activity rows reload', async () => {
    const page = await withPositions();
    (page.harness.routeDebugElement!.componentInstance as unknown as { selection: { select(id: string): void } })
      .selection.select('p2:0');
    await settled(page.harness);
    await page.reloadRecent();
    expect(page.heading()).toBe('PLTR');
    expect(page.location.path()).toBe('/dashboard');
  });

  /** The first position's drawer, with its actions menu out. */
  async function openedWithMenu() {
    const page = await withPositions();
    await page.open(page.p1);
    const detail = () => drawer(page.harness)!.querySelector('sb-trade-drawer')!;
    detail().querySelector<HTMLButtonElement>('sb-row-actions .trigger')!.click();
    await settled(page.harness);
    expect(detail().querySelector('[role="menu"]')).not.toBeNull();
    return { ...page, detail };
  }

  it('never carries an open actions menu to another trade when the selection moves (v254 V254-16)', async () => {
    const page = await openedWithMenu();
    // A row arriving after the first answer is news: not seeded as seen, so its open must mark it.
    const fresh = tradeRow({ id: `fresh-${Date.now()}`, ticker: 'PLTR', status: 'ACTIVE' });
    await page.reload([page.p1, fresh]);
    const markSeen = vi.spyOn(TestBed.inject(AttentionService), 'markSeen');
    const before = page.detail();
    (page.harness.routeDebugElement!.componentInstance as unknown as { selection: { next(): void } }).selection.next();
    await settled(page.harness);
    expect(page.heading()).toBe('PLTR');
    expect(page.detail()).not.toBe(before);
    expect(page.detail().querySelector('[role="menu"]')).toBeNull();
    expect(markSeen).toHaveBeenCalledWith(expect.objectContaining({ kind: 'filled', id: fresh.id }));
  });

  it('keeps the open actions menu when the same row is refreshed', async () => {
    const page = await openedWithMenu();
    const before = page.detail();
    await page.reload([{ ...page.p1, current_price: 111 }, page.p2]);
    expect(page.detail()).toBe(before);
    expect(page.detail().querySelector('[role="menu"]')).not.toBeNull();
  });

  it('replaces the entry for a second row opened beside the first, so × returns to the list', async () => {
    const page = await withPositions();
    const before = page.location.urlChanges.length;
    await page.open(page.p1);
    await page.open(page.p2);
    expect(page.heading()).toBe('PLTR');
    expect(page.location.path()).toBe('/dashboard?trade=p2');
    expect(page.location.urlChanges.slice(before).filter((url) => !url.startsWith('replace: '))).toHaveLength(1);
    drawer(page.harness)!.querySelector<HTMLButtonElement>('.close')!.click();
    await new Promise((resolve) => setTimeout(resolve));
    await settled(page.harness);
    expect(page.location.path()).toBe('/dashboard');
    expect(drawer(page.harness)).toBeNull();
  });

});

describe('Dashboard v181 scope link', () => {
  function flushDashboard(): void {
    for (const req of TestBed.inject(HttpTestingController).match((r) => r.url === '/api/v1/dashboard')) {
      req.flush(payload());
    }
  }

  it('passes the preset target to the chart and a hand-picked range back to the store', async () => {
    const fixture = await loaded();
    const store = TestBed.inject(DashboardStore);
    const chart = fixture.debugElement.query(By.directive(EquityCandles)).componentInstance as EquityCandles;

    store.setPreset('1M');
    fixture.detectChanges();
    flushDashboard();
    expect(chart.target()).toEqual(store.chartTarget());
    expect(chart.target()!.window).not.toBeNull();
    const seq = store.chartTarget().seq;

    const window = { from: '2026-09-06T04:00:00.000Z', to: '2026-09-26T04:00:00.000Z' };
    chart.rangeChange.emit(window);
    await new Promise((resolve) => setTimeout(resolve, 350));
    flushDashboard();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(store.selection()).toEqual({ kind: 'range', window });
    // The loop guard: a hand-picked range never comes back to the chart as a target.
    expect(store.chartTarget().seq).toBe(seq);
    expect((fixture.nativeElement as HTMLElement).querySelector('.range-chip')).not.toBeNull();
  });
});

describe('Dashboard lifecycle tab counts (v194 B1)', () => {
  const LIFECYCLE = { PENDING: 2, ACTIVE: 8, PARTIAL: 1, CLOSED: 4, CANCELLED: 0 };
  const OPEN_COUNTS = { PENDING: 2, ACTIVE: 8, PARTIAL: 1 };
  const counts = (fixture: ComponentFixture<Dashboard>) =>
    (fixture.debugElement.query(By.directive(PositionsTable)).componentInstance as PositionsTable).counts();
  const tabLabels = (el: HTMLElement) => [...el.querySelectorAll('[role="tab"] .label')]
    .map((node) => node.textContent?.replace(/\s+/g, ' ').trim());
  const fail = (req: { flush(body: unknown, opts: { status: number; statusText: string }): void }) =>
    req.flush('boom', { status: 500, statusText: 'Server Error' });

  for (const width of [1440, 768, 390]) {
    it(`feeds the API's counts to the tabs at ${width}px`, async () => {
      // ViewportService reads innerWidth when created; seed() resets the module first.
      vi.spyOn(window, 'innerWidth', 'get').mockReturnValue(width);
      const fixture = await loaded({ lifecycle: LIFECYCLE as never });
      expect(counts(fixture)).toEqual(LIFECYCLE);
    });
  }

  it('labels the tabs with those counts on desktop', async () => {
    const fixture = await loaded({ lifecycle: LIFECYCLE as never });
    expect(tabLabels(fixture.nativeElement as HTMLElement).slice(0, 3)).toEqual(['Pending 2', 'Open 8', 'Partial 1']);
  });

  /** The 1D load fails, then 1M is picked and answers with the counts. That
   *  answer has no `today` block (the store sends no fallback since v249),
   *  so today's figures stay failed while the scoped counts land. */
  async function todayFailedInPeriod(): Promise<ComponentFixture<Dashboard>> {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    flushTradeGroups(backend);
    const store = TestBed.inject(DashboardStore);
    fail(backend.expectOne('/api/v1/dashboard?mode=today'));
    store.setPreset('1M');
    for (const req of backend.match((r) => r.url === '/api/v1/dashboard')) {
      req.flush(payload({ scope: { mode: 'range' }, lifecycle: { ...LIFECYCLE, CLOSED: 40 } as never }));
    }
    backend.expectNone((r) => r.url === '/api/v1/dashboard');
    await fixture.whenStable();
    fixture.detectChanges();
    return fixture;
  }

  it("falls back to the scoped answer's open counts when today's fetch failed", async () => {
    const fixture = await todayFailedInPeriod();
    // PENDING/ACTIVE/PARTIAL are all-time in every scope (dashboard.py
    // _lifecycle_counts); CLOSED/CANCELLED are today's only, so they stay unknown.
    expect(counts(fixture)).toEqual(OPEN_COUNTS);
  });

  it("says today's figures could not load instead of ringing forever", async () => {
    const fixture = await todayFailedInPeriod();
    const card = [...(fixture.nativeElement as HTMLElement).querySelectorAll<HTMLElement>('sb-metric-card')]
      .find((c) => c.querySelector('.label')!.textContent!.trim() === 'Realised today')!;
    expect(card.classList.contains('loading')).toBe(false);
    expect(card.textContent).toContain("couldn't load today's figures");
  });

  it("says today's figures could not load in the 390px phone summary too", async () => {
    vi.spyOn(window, 'innerWidth', 'get').mockReturnValue(390);
    const fixture = await todayFailedInPeriod();
    const row = [...(fixture.nativeElement as HTMLElement).querySelectorAll<HTMLElement>('.mobile-summary > div')]
      .find((d) => d.querySelector('span')!.textContent!.includes('Realised today'))!;
    expect(row.querySelector('strong')!.textContent).toContain("couldn't load today's figures");
  });
});

describe('Dashboard — leg rows and missing FX rates (v194 B3, B7)', () => {
  it('labels each leg of a split plan in the positions table, with the plans-not-legs hint', async () => {
    const el = await loadedWithRows([
      tradeRow({ id: 'p1', leg_index: 0, leg_total: 2, leg_exit_reason: 'tp1' }),
      tradeRow({ id: 'p1', leg_index: 1, leg_total: 2, leg_exit_reason: null }),
    ]);
    const legs = [...el.querySelectorAll('sb-positions-table .leg')];
    expect(legs.map((n) => n.querySelector('.name')!.textContent!.trim())).toEqual([
      expect.stringMatching(/^Leg 1 of 2 · /),
      'Leg 2 of 2',
    ]);
    // The explanation rides on the label itself: no info-icon button beside it.
    expect(legs[0].querySelector('button')).toBeNull();
    expect(legs[0].querySelector('sb-hint')!.textContent).toContain('Leg 1 of 2 is the first part of the plan to close');
    expect(legs[0].querySelector('sb-hint')!.textContent).toContain(LEG_HINT_TEXT);
    expect(legs[0].querySelector('sb-hint')!.textContent).toContain('count each realised leg as its own trade');   // A4 audit
    expect(el.querySelector('[title="Closed after an earlier partial exit of the same position"]')).toBeNull();
  });

  it('shows no leg label for a single-leg row', async () => {
    const el = await loadedWithRows([tradeRow({ leg_index: 0, leg_total: 1 })]);
    expect(el.querySelector('sb-positions-table .leg')).toBeNull();
  });

  it('names the trades left out of the money figures', async () => {
    const fixture = await loaded({ fx_missing_count: 2 } as Partial<DashboardData>);
    const caveat = (fixture.nativeElement as HTMLElement).querySelector('.performance-stack .fx-caveat');
    expect(caveat!.textContent!.trim()).toBe(fxMissingText(2));
  });

  it('shows no caveat when every rate was found or the field is absent', async () => {
    for (const overrides of [{ fx_missing_count: 0 }, {}] as Partial<DashboardData>[]) {
      const fixture = await loaded(overrides);
      expect((fixture.nativeElement as HTMLElement).querySelector('.fx-caveat')).toBeNull();
    }
  });

  it('lists the leg in the trade drawer for a leg row only', () => {
    const leg = tradeDrawerFields(tradeRow({ leg_index: 1, leg_total: 3, leg_exit_reason: null }), '$', 0);
    expect(leg.find((f) => f.key === 'leg')?.value).toBe('Leg 2 of 3');
    const single = tradeDrawerFields(tradeRow({ leg_index: 0, leg_total: 1 }), '$', 0);
    expect(single.some((f) => f.key === 'leg')).toBe(false);
  });
});

describe('Dashboard — the # column and the compact line (v277 §2.4)', () => {
  it('keeps # from a saved arrangement', () => {
    preferencesStub.values.set({ 'tables.dashboard.compact.columns': ['num', 'ticker'] });
    try {
      const { fixture } = seed();
      fixture.detectChanges();
      const shown = (fixture.componentInstance as unknown as { visible: () => string[] }).visible();
      expect(shown.slice(0, 2)).toEqual(['num', 'ticker']);
    } finally {
      preferencesStub.values.set({});
    }
  });
});

describe('Dashboard — explanations are hints, not titles (v194 A3)', () => {
  it('carries the row link, the partial icon and the hint in the ticker cell, the first column (v277 §2.4)', async () => {
    const row = tradeRow({ id: 'p9', status: 'PARTIAL', status_label: 'PARTIAL', banked_fraction: 0.5 });
    const el = await loadedWithRows([row]);
    const pin = el.querySelector('sb-positions-table tbody tr.row td.pin')!;
    expect(pin.querySelector('sb-row-link a')!.getAttribute('href')).toBe('/trades/p9');
    expect(pin.querySelector('sb-row-link')!.textContent).toContain('AAPL');
    expect(pin.querySelector('sb-row-link .leg-icon')).not.toBeNull();
    expect(pin.querySelector('.ticker-cell > sb-hint')).not.toBeNull();
    expect(componentCss('app/workspaces/dashboard/dashboard.ts')).toMatch(/\.ticker-cell \{[^}]*display:\s*inline-flex/);
    // Beside the ticker the label's 44px touch box centres its text; its default is the bottom edge (v253).
    expect(componentCss('app/workspaces/dashboard/dashboard.ts')).toMatch(/\.ticker-cell \{[^}]*--leg-name-align:\s*center/);
  });

  it('explains a partly closed position in a hint outside the row link', async () => {
    const row = tradeRow({ id: 'p9', status: 'PARTIAL', status_label: 'PARTIAL', banked_fraction: 0.5 });
    const el = await loadedWithRows([row]);
    expect(el.querySelector('sb-row-link sb-hint')).toBeNull();
    const texts = [...el.querySelectorAll('sb-positions-table sb-hint [role="tooltip"]')].map((n) => n.textContent!.trim());
    expect(texts).toContain(partialOpenTitle(row)!);
    // The icon keeps its own generic label; only the share-still-open sentence moved.
    expect(el.querySelector('.leg-icon')!.getAttribute('title')).not.toBe(partialOpenTitle(row));
  });

  it('defines the P&L and expected-R cells in the positions help, not on each cell', async () => {
    const el = await loadedWithRows([tradeRow({ status: 'ACTIVE', status_label: 'ACTIVE', exit_price: null, pnl_pct: null })]);
    expect(el.querySelector('.pnl-plan[title], .expected[title]')).toBeNull();
    const help = el.querySelector('.lifecycle-hint')!.textContent!;
    expect(help).toContain('live P&L, then projected P&L at target and at stop');
    expect(help).toContain('projected R if price reaches target');
  });
});

/* -- v195 Phase 4, §5.2 -- the Dashboard on sb-page ------------------------- */

/** The Open risk tile's own inputs, read from the component: the rendered
 *  value counts up, the input is the figure. */
function openRiskTile(fixture: ComponentFixture<Dashboard>): StatTile {
  return fixture.debugElement.query(By.css('sb-trading-performance sb-stat-tile')).componentInstance as StatTile;
}

describe('Dashboard on sb-page (v195 Phase 4)', () => {
  it('puts Trading performance above open positions, then activity and movers', async () => {
    const fixture = await loaded();
    const el = fixture.nativeElement as HTMLElement;
    const lead = el.querySelector('sb-page div.kpis.slot > [page-kpis]')!;
    expect(lead.classList).toContain('performance-async');
    expect(lead.querySelector('sb-trading-performance')).not.toBeNull();
    expect(el.querySelector('sb-page div.primary.slot > sb-split-host.positions-split sb-panel.positions-panel')).not.toBeNull();
    // Document order is the visual order: the slots render kpis, then primary.
    expect(lead.compareDocumentPosition(el.querySelector('sb-panel.positions-panel')!)
      & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const secondary = [...el.querySelectorAll('sb-page div.secondary.slot > [page-secondary]')];
    const names = ['activity-async', 'flips-async', 'held-async', 'movers-async'];
    expect(secondary.map((s) => names.find((name) => s.classList.contains(name))))
      .toEqual(names);
  });

  it('puts Close all in the header actions as danger-quiet, and nowhere in the table', async () => {
    const fixture = await loaded({ lifecycle: { ACTIVE: 2, PARTIAL: 1 } as never });
    const el = fixture.nativeElement as HTMLElement;
    const button = el.querySelector<HTMLButtonElement>('sb-page header.bar .actions [data-action="close-all"]');
    expect(button).not.toBeNull();
    expect(button!.classList).toContain('danger-quiet');
    expect(button!.classList).not.toContain('danger');
    expect(el.querySelector('sb-positions-table [data-action="close-all"]')).toBeNull();
  });

  it('opens the close-all menu from the header and closes it on an outside click', async () => {
    const fixture = await loaded({ lifecycle: { ACTIVE: 2, PARTIAL: 1 } as never });
    const el = fixture.nativeElement as HTMLElement;
    el.querySelector<HTMLButtonElement>('[data-action="close-all"]')!.click();
    fixture.detectChanges();
    expect(el.querySelectorAll('sb-page header.bar .actions [role="menuitem"]')).toHaveLength(3);

    // An outside click: the heading block stays in sb-page when the h1 moves to the bar (V277-58).
    el.querySelector<HTMLElement>('sb-page header.bar .heading')!.click();
    fixture.detectChanges();
    expect(el.querySelectorAll('[role="menuitem"]')).toHaveLength(0);
  });

  it('projects the close-all dialog and nothing destructive into a scope bar', async () => {
    const el = (await loaded()).nativeElement as HTMLElement;
    expect(el.querySelector('sb-page sb-confirm-dialog')).not.toBeNull();
    expect(el.querySelector('sb-page div.scope.slot')!.children).toHaveLength(0);
  });
});

describe('Dashboard headline figures, merged into Trading performance', () => {
  const cardsOf = (fixture: ComponentFixture<Dashboard>) =>
    fixture.debugElement.queryAll(By.css('sb-trading-performance sb-metric-card'))
      .map((d) => d.componentInstance as MetricCard);

  it('has no stat strip of its own: every strip on the page lives inside Trading performance', async () => {
    const el = (await loaded()).nativeElement as HTMLElement;
    const strips = [...el.querySelectorAll('sb-stat-strip')];
    expect(strips.length).toBeGreaterThan(0);
    expect(strips.every((strip) => strip.closest('sb-trading-performance') !== null)).toBe(true);
  });

  it('shows each figure once: no label repeats across the panel cards and the risk tile', async () => {
    const fixture = await loaded();
    const labels = [...cardsOf(fixture).map((c) => c.label()), openRiskTile(fixture).label()];
    expect(new Set(labels).size).toBe(labels.length);
    expect(labels).toEqual(expect.arrayContaining(
      ['Expectancy', 'Win rate', 'Realised today', 'Open trades', 'Open risk']));
    // The strip's tiles that duplicated these cards are gone.
    expect(labels).not.toContain('Open positions');
  });

  it('gives expectancy and win rate their N and the paper / pre-cost / pre-tax basis', async () => {
    const cards = cardsOf(await loaded({ expectancy_r: -0.16, expectancy_n: 12, win_rate: 55, win_rate_n: 40 }));
    const byLabel = new Map(cards.map((c) => [c.label(), c] as const));
    expect(byLabel.get('Expectancy')!.value()).toBeCloseTo(-0.16);
    expect(byLabel.get('Expectancy')!.sub()).toBe('N=12 · thin sample');
    expect(byLabel.get('Expectancy')!.description()).toBe(PERF_BASIS.expectancy);
    expect(byLabel.get('Win rate')!.value()).toBeCloseTo(55);
    expect(byLabel.get('Win rate')!.sub()).toBe('N=40');
    expect(byLabel.get('Win rate')!.description()).toBe(PERF_BASIS.winRate);
  });

  it('shows open risk as money and % of account, the cap beneath, linking to Risk', async () => {
    const fixture = await loaded({ account_balance: 10000, heat_enforced_pct: 3, risk_cap_pct: 20 });
    const tile = openRiskTile(fixture);
    expect(tile.value()).toBe('300 $ · 3.00%');
    expect(tile.secondary()).toBe('cap 2,000 $ · 20.00%');
    expect(tile.hint()).toBe('Breakdown on Risk →');

    const link = (fixture.nativeElement as HTMLElement).querySelector<HTMLAnchorElement>('a.risk-link')!;
    expect(link.getAttribute('href')).toBe('/risk');
    expect(link.querySelector('sb-stat-tile .label')!.textContent!.trim()).toBe('Open risk');
  });

  it('never invents money without a balance', async () => {
    expect(openRiskTile(await loaded({ account_balance: null, heat_enforced_pct: 3 })).value())
      .toBe('— · 3.00%');
  });

  it('shows realised money signed, with the closes behind it, and the open count', async () => {
    const cards = cardsOf(await loaded({
      realized: { amount: -40, pct: -0.4, n: 3, wins: 1, losses: 2 } as never, open_trades: 2,
    }));
    const byLabel = new Map(cards.map((c) => [c.label(), c] as const));
    expect(byLabel.get('Realised today')!.value()).toBe(-40);
    expect(byLabel.get('Realised today')!.sub()).toContain('3 closed · 1W 2L');
    expect(byLabel.get('Open trades')!.value()).toBe(2);
  });
});

/* -- v207 -- a viewer reads the Dashboard and changes nothing ------------ */

describe('Dashboard for a viewer (v207)', () => {
  const columnKeys = (f: ComponentFixture<Dashboard>): string[] =>
    (f.componentInstance as unknown as { columns: () => { key: string }[] })
      .columns().map((c) => c.key);
  const header = (el: HTMLElement) => el.querySelector('sb-page header.bar .actions')!;

  it('gives the admin Close all, Refresh and the row-actions column (unchanged)', async () => {
    const fixture = await loaded({ lifecycle: { ACTIVE: 2, PARTIAL: 1 } as never });
    const el = fixture.nativeElement as HTMLElement;
    expect(header(el).querySelector('[data-action="close-all"]')).not.toBeNull();
    expect(el.querySelector('.positions-panel sb-market-refresh')).not.toBeNull();
    expect(columnKeys(fixture)).toContain('actions');
  });

  it('leaves a viewer an empty header slot: no Close all, no menu', async () => {
    role = 'viewer';
    const fixture = await loaded({ lifecycle: { ACTIVE: 2, PARTIAL: 1 } as never });
    const el = fixture.nativeElement as HTMLElement;
    expect(header(el).children).toHaveLength(0);
    expect(el.querySelector('[data-action="close-all"]')).toBeNull();
  });

  it('keeps the positions help for a viewer and drops only Refresh', async () => {
    role = 'viewer';
    const el = (await loaded()).nativeElement as HTMLElement;
    expect(el.querySelector('.positions-panel sb-market-refresh')).toBeNull();
    expect(el.querySelector('.positions-panel sb-hint.lifecycle-hint')).not.toBeNull();
  });

  it('drops only the actions column for a viewer: every read column stays', async () => {
    const adminKeys = columnKeys(await loaded());
    role = 'viewer';
    expect(columnKeys(await loaded())).toEqual(adminKeys.filter((key) => key !== 'actions'));
  });

  it('keeps the header and the dialogs out of the scope bar for a viewer too', async () => {
    role = 'viewer';
    const el = (await loaded()).nativeElement as HTMLElement;
    expect(el.querySelector('sb-page div.scope.slot')!.children).toHaveLength(0);
  });
});

/* v217 V217-1 (v206 § Plan 2 boot merge): the Dashboard boot sends two
 * /api/v1/trades requests, the activity feed's (newest 20 of every status)
 * and the positions table's Open tab (status=ACTIVE, its own page size).
 * The merge would need the feed to hold every row the Open tab shows, in the
 * same order. It does not: a position opened before the 20 newest rows is in
 * the table and missing from the feed. These specs are the recorded reason
 * the two calls stay separate. */
describe('Dashboard boot /trades calls (v217 V217-1)', () => {
  /** The feed's answer: the 20 newest rows of every status, none of them the
   *  long-held position below. */
  const FEED: TradeRow[] = Array.from({ length: 20 }, (_, i) => tradeRow({
    id: `feed-${i}`, ticker: `FEED${i}`, status: 'CLOSED', status_label: 'CLOSED',
    opened_at: '2026-10-20T10:00:00Z', closed_at: '2026-10-21T10:00:00Z',
  }));
  /** Opened in August, still ACTIVE: older than every feed row. */
  const OLD_ACTIVE = tradeRow({
    id: 'old-active', ticker: 'OLDPOS', status: 'ACTIVE', status_label: 'Open',
    opened_at: '2026-08-01T10:00:00Z', closed_at: null, exit_price: null,
    realized_pnl_amount: null, pnl_pct: 0.4, open_shares: 5,
  });

  async function boot() {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    const trades = backend.match((r) => r.url === '/api/v1/trades');
    for (const req of trades) {
      const open = req.request.params.get('status') === 'ACTIVE';
      req.flush({
        items: open ? [OLD_ACTIVE] : FEED,
        total: open ? 1 : 21,
        page: 1,
        per_page: Number(req.request.params.get('per_page')),
      });
    }
    backend.expectOne('/api/v1/dashboard?mode=today')
      .flush(payload({ lifecycle: { ACTIVE: 1 } as never }));
    await fixture.whenStable();
    fixture.detectChanges();
    return { fixture, trades };
  }

  it('sends exactly two /trades requests: the activity feed and the Open tab', async () => {
    const { trades } = await boot();
    const params = trades.map((req) => req.request.params);
    expect(params).toHaveLength(2);

    const feed = params.find((p) => !p.has('status'));
    const open = params.find((p) => p.get('status') === 'ACTIVE');
    expect(feed).toBeDefined();
    expect(open).toBeDefined();
    expect(feed!.get('sort')).toBe('-opened_at');
    expect(feed!.get('page')).toBe('1');
    expect(feed!.get('per_page')).toBe('20');
    expect(open!.get('sort')).toBe('-opened_at');
    expect(open!.get('page')).toBe('1');
    // The table's own page size (10 desktop, 5 tablet/phone, or a saved
    // choice): never the feed's 20, so one response cannot serve both.
    expect(open!.get('per_page')).not.toBe('20');
  });

  it('mounts no exposure-by-horizon panel, so there is no third boot call', async () => {
    const { fixture } = await boot();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('sb-exposure-by-horizon')).toBeNull();
    const src = readFileSync(join(process.cwd(), 'src/app/workspaces/dashboard/dashboard.ts'), 'utf8');
    expect(`${src}\n${componentCss('app/workspaces/dashboard/dashboard.ts')}`).not.toContain('sb-exposure-by-horizon');
  });

  it('shows an ACTIVE position older than the feed window in the table, not in the feed', async () => {
    const { fixture } = await boot();
    const el = fixture.nativeElement as HTMLElement;

    // The positions table renders the position from its own request ...
    expect(el.querySelector('sb-positions-table tbody')?.textContent).toContain('OLDPOS');
    // ... while the feed's population (all 20 rows it fetched) does not hold
    // it, so the table cannot take its rows from the feed's call.
    const recent = (fixture.componentInstance as unknown as {
      recent: { rows: () => TradeRow[] };
    }).recent.rows();
    expect(recent).toHaveLength(20);
    expect(recent.some((r) => r.id === 'old-active')).toBe(false);
    expect(el.querySelector('sb-recent-activity')?.textContent ?? '').not.toContain('OLDPOS');
  });
});

describe('Dashboard - shared position cells (v248)', () => {
  const FIX = JSON.parse(readFileSync(join(process.cwd(), 'src/app/testing/fixtures/v248-worst-case-row.json'), 'utf8'));
  const wc = (name: string, o: Partial<TradeRow> = {}) => ({ ...FIX.base, ...FIX.rows[name], status: 'ACTIVE', ...o }) as TradeRow;
  const regular = { session: 'regular', last_close_at: '2026-11-24T21:00:00Z', stale_price_s: 120, stale_snapshot_s: 600,
    heartbeat: { beat_at: null, cadence_s: 30, stalled: false } } as const;

  async function withActive(rows: TradeRow[]) {
    const { fixture, backend } = seed();
    (TestBed.inject(LiveValuesStore) as unknown as FakeLiveValues).status.set({ ...regular });
    fixture.detectChanges();
    for (const req of backend.match((r) => r.url === '/api/v1/trades')) {
      const active = req.request.params.get('status') === 'ACTIVE';
      req.flush({ items: active ? rows : [], total: active ? rows.length : 0, page: 1, per_page: 20 });
    }
    backend.expectOne('/api/v1/dashboard?mode=today').flush(payload({ lifecycle: { ACTIVE: rows.length } as never }));
    await fixture.whenStable();
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }
  const cellOf = (el: Element) => el.closest('td, [role="cell"]')!;
  const figs = (el: HTMLElement) => [...el.querySelectorAll('sb-positions-table tbody sb-position-figure')];

  it('the NOW column is sb-position-price with the dated prev close tag', async () => {
    const el = await withActive([wc('worst_case')]);
    const now = el.querySelector('sb-positions-table tbody sb-position-price')!;
    expect(now.querySelector('.pp-tag')!.textContent!.trim()).toBe('prev close 11-24');
  });

  it('P&L % and R read "at prev close" in grey on a prev-close row', async () => {
    const el = await withActive([wc('worst_case')]);
    expect(figs(el).map((f) => f.querySelector('.fig')!.textContent!.trim())).toEqual(expect.arrayContaining(['−11.82%', '−1.65']));
    for (const f of figs(el)) {
      expect(f.querySelector('.fig-suffix')!.textContent!.trim()).toBe('at prev close');
      expect(f.parentElement!.classList).toContain('muted');
    }
  });

  it("a prev-close row's current error shows in its P&L cell, so the phone row carries it", async () => {
    const el = await withActive([wc('worst_case')]);
    const pnl = figs(el).find((f) => f.querySelector('.fig')!.textContent!.includes('%'))!;
    expect(cellOf(pnl).querySelector('.mv-err')?.textContent).toContain('refresh failed');
  });

  it("a stale live row's P&L sits in sb-market-value and shows the newer error", async () => {
    const el = await withActive([wc('stale_live')]);
    const pnl = figs(el).find((f) => f.querySelector('.fig')!.textContent!.includes('%'))!;
    expect(pnl.closest('sb-market-value')).not.toBeNull();
    expect(cellOf(pnl).querySelector('.mv-err')).not.toBeNull();
    expect(pnl.parentElement!.classList).toContain('pos');
  });

  it.each([['live', {}], ['projected', { status: 'PENDING', pnl_pct: null, r_multiple: null, price_kind: undefined }]] as const)(
    'a %s P&L cell marks a price the server calls stale as old, even when it is seconds old', async (_name, o) => {
      const el = await withActive([wc('stale_live', { ...o, price_as_of: new Date(Date.now() - 5_000).toISOString(),
        price_age_s: 5, price_error: null, price_error_at: null })]);
      const cell = el.querySelector('sb-positions-table tbody sb-position-figure')!.closest('sb-market-value')!;
      expect(cell.querySelector('.mv-age.price-old')?.textContent).toContain('Old price');
    });

  it('an error older than the price is not shown', async () => {
    const asOf = new Date(Date.now() - 30_000).toISOString();
    const el = await withActive([wc('stale_live', { price_as_of: asOf, price_age_s: 30, current_price_stale: false,
      price_error_at: new Date(Date.now() - 600_000).toISOString() })]);
    expect(el.querySelector('sb-positions-table tbody .mv-err')).toBeNull();
  });

  it('a held row with no price at all says "no price yet" in NOW and in STATUS, with the reason', async () => {
    const el = await withActive([wc('no_price')]);
    expect(el.querySelector('sb-positions-table tbody sb-position-price .pp-none')!.textContent!.trim()).toBe('no price yet');
    const status = el.querySelector('sb-positions-table tbody sb-status-cell')!;
    expect(status.querySelector('.hint')!.textContent!.trim()).toBe('no price yet');
    expect(status.querySelector('.reason')!.textContent!.trim()).toBe(NO_PRICE_REASON);
  });

  it('a PENDING row keeps its projected P&L and R, with no suffix', async () => {
    const el = await withActive([wc('stale_live', { status: 'PENDING', pnl_pct: null, r_multiple: null, price_kind: undefined })]);
    expect(el.querySelector('sb-positions-table tbody .pnl-plan sb-market-value')).not.toBeNull();
    expect(el.querySelector('sb-positions-table tbody .fig-suffix')).toBeNull();
    expect(el.querySelector('sb-positions-table tbody .expected')).not.toBeNull();
  });
});

describe('Dashboard attention header chips (V253-14, Handoff 35)', () => {
  it('puts Market closed and the off-screen count in the positions panel header', async () => {
    const fixture = await loaded();
    const el = fixture.nativeElement as HTMLElement;
    const actions = () => el.querySelector('sb-panel.positions-panel header .actions')!;
    expect([actions().querySelector('.market-chip'), actions().querySelector('.att-count')]).toEqual([null, null]);
    (TestBed.inject(LiveValuesStore) as unknown as FakeLiveValues).status.set({ session: 'closed', last_close_at: null,
      stale_price_s: null, heartbeat: { beat_at: null, cadence_s: 15, stalled: false } } as never);
    TestBed.inject(AttentionService).setOffscreen('stop:x', el.querySelector('sb-panel.positions-panel sb-positions-table')!);
    fixture.detectChanges();
    expect(actions().querySelector('sb-market-chip')!.textContent!.trim()).toBe('Market closed');
    expect(actions().querySelector('.att-count')!.textContent).toContain('1 new');
  });
});

describe('Dashboard intraday flips card (v259)', () => {
  async function render(setup: () => void = () => undefined): Promise<HTMLElement> {
    const { fixture, backend } = seed();
    setup();
    fixture.detectChanges();
    flushTradeGroups(backend);
    backend.expectOne('/api/v1/dashboard?mode=today').flush(payload());
    await fixture.whenStable();
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it("shows Today's flips in shadow, fed from the intraday store", async () => {
    const el = await render();
    expect(el.querySelectorAll('.flips-async sb-intraday-flips li.flip').length).toBe(2);
  });

  it('shows it in mode on too', async () => {
    const el = await render(() => intradayStub.response.set(intradayResponse({ mode: 'on' })));
    expect(el.querySelector('.flips-async sb-intraday-flips')).not.toBeNull();
  });

  it('leaves the dashboard unchanged when the gate is off', async () => {
    const el = await render(() => intradayStub.response.set(
      { mode: 'off', session: null, state: null, flips: [], holds: [] }));
    expect(el.querySelector('.flips-async')).toBeNull();
    expect(el.querySelector('sb-intraday-flips')).toBeNull();
  });

  it('shows the failed state with Retry when the intraday fetch failed', async () => {
    const el = await render(() => { intradayStub.response.set(null); intradayStub.status.set('error'); });
    expect(el.querySelector('.flips-async [role="alert"]')?.textContent).toContain('The intraday market trend did not load.');
    expect(el.querySelector('.flips-async button.retry')).not.toBeNull();
  });
});

describe('Dashboard held-back list (v259)', () => {
  async function render(setup: () => void = () => undefined): Promise<HTMLElement> {
    const { fixture, backend } = seed();
    setup();
    fixture.detectChanges();
    flushTradeGroups(backend);
    backend.expectOne('/api/v1/dashboard?mode=today').flush(payload());
    await fixture.whenStable();
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('shows the would-have list in shadow, after Today\'s flips', async () => {
    const el = await render();
    const held = el.querySelector('.held-async sb-held-back')!;
    expect(held.textContent).toContain('Would have held back today');
    expect(held.querySelectorAll('table.held tbody tr').length).toBe(1);
  });

  it('says "Held back today" when the gate is on', async () => {
    const el = await render(() => intradayStub.response.set(intradayResponse({ mode: 'on' })));
    expect(el.querySelector('.held-async')?.textContent).toContain('Held back today');
    expect(el.querySelector('.held-async')?.textContent).not.toContain('Would have');
  });

  it('leaves the list out when the gate is off', async () => {
    const el = await render(() => intradayStub.response.set(
      { mode: 'off', session: null, state: null, flips: [], holds: [] }));
    expect(el.querySelector('.held-async')).toBeNull();
  });
});
