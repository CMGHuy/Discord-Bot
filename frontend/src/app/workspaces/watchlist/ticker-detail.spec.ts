import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { Component, input, provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { provideRouter } from '@angular/router';
import { describe, expect, it, vi } from 'vitest';

import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { compactKeys, drawerKeys, openRowDrawer, phoneViewport } from '../../ui/data-table/testing/reachability';

import { TradeRow } from '../../api/models';
import { ChartStore } from '../../stores/chart.store';
import { TradesStore } from '../../stores/trades.store';
import { TickerDetail } from './ticker-detail';
import { ChartToolbar } from '../../ui/chart/chart-toolbar';
import { TradeChart } from '../../ui/chart/trade-chart';
import { componentCss } from '../../ui/testing/component-css';
import { RouteTitleService } from '../../routing/route-title.service';

// The canvas chart needs browser APIs absent in jsdom; these cases exercise
// the real table and drawer, so replace only that unrelated rendering leaf.
@Component({ selector: 'sb-trade-chart', template: '' })
class ChartStub { readonly data = input<unknown>(null); readonly chartKey = input<string>('trade'); readonly live = input(false); }

function row(overrides: Partial<TradeRow>): TradeRow {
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

describe('TickerDetail rowKey', () => {
  it('is unique for two leg-rows sharing one id', () => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(), provideRouter([]),
        provideHttpClient(), provideHttpClientTesting(),
        TradesStore, ChartStore,
      ],
    });
    const f = TestBed.createComponent(TickerDetail);
    const rowKey = (f.componentInstance as unknown as {
      rowKey: (r: TradeRow) => string;
    }).rowKey;

    // This view renders rows from the same leg-expanding /api/v1/trades the
    // Trades table reads, so a scaled-out position arrives as two rows that
    // share one plan id -- `row.id` alone is not a key.
    const tp1 = row({ leg_index: 0, leg_total: 2 });
    const runner = row({ leg_index: 1, leg_total: 2 });
    expect(rowKey(tp1)).not.toBe(rowKey(runner));
  });
});

describe('TickerDetail trades on a phone (v179 §3.1)', () => {
  function renderPhone(): ComponentFixture<TickerDetail> {
    installDialogPolyfill();
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(), provideRouter([]),
        provideHttpClient(), provideHttpClientTesting(),
        TradesStore, ChartStore, phoneViewport(),
      ],
    });
    TestBed.overrideComponent(TickerDetail, {
      remove: { imports: [TradeChart] }, add: { imports: [ChartStub] },
    });
    const fixture = TestBed.createComponent(TickerDetail);
    fixture.componentRef.setInput('symbol', 'AAPL');
    fixture.detectChanges();
    patchState(unprotected(TestBed.inject(TradesStore)), {
      data: { items: [row({ id: 't7' })], total: 1, page: 1, per_page: 25 },
    });
    fixture.detectChanges();
    return fixture;
  }
  const table = (fixture: ComponentFixture<TickerDetail>) =>
    (fixture.nativeElement as HTMLElement).querySelector('sb-data-table') as HTMLElement;

  it('shows ticker and P&L on line 1, status and held on line 2', () => {
    expect(compactKeys(table(renderPhone()))).toEqual(['ticker', 'pnl_pct', 'status', 'held']);
  });

  it('reaches all six columns and links the drawer to the trade', () => {
    const fixture = renderPhone();
    openRowDrawer(table(fixture));
    fixture.detectChanges();
    expect([...compactKeys(table(fixture)), ...drawerKeys(table(fixture))].sort())
      .toEqual(['entry', 'held', 'now', 'pnl_pct', 'status', 'ticker']);
    expect(table(fixture).querySelector('a.drawer-detail-link')!.getAttribute('href')).toBe('/trades/t7');
  });
});

/* -- v195 Phase 4, §5.2 and §1.4 -- ticker detail on sb-page ---------------- */

describe('TickerDetail on sb-page (v195 Phase 4, §5.2, §1.4)', () => {
  function mountDetail(symbol = 'NVDA'): ComponentFixture<TickerDetail> {
    installDialogPolyfill();
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(), provideRouter([]),
        provideHttpClient(), provideHttpClientTesting(),
        TradesStore, ChartStore,
      ],
    });
    TestBed.overrideComponent(TickerDetail, {
      remove: { imports: [TradeChart] }, add: { imports: [ChartStub] },
    });
    const fixture = TestBed.createComponent(TickerDetail);
    TestBed.inject(RouteTitleService).set('Ticker detail', 'One symbol, in depth');
    fixture.componentRef.setInput('symbol', symbol);
    fixture.detectChanges();
    patchState(unprotected(TestBed.inject(TradesStore)), {
      data: {
        items: [row({ id: 't7', ticker: symbol, status: 'open' }), row({ id: 't8', ticker: symbol })],
        total: 2, page: 1, per_page: 25,
      },
    });
    fixture.detectChanges();
    return fixture;
  }
  const el = (fixture: ComponentFixture<TickerDetail>) => fixture.nativeElement as HTMLElement;

  it('titles the page with the symbol, as its one h1', () => {
    const page = el(mountDetail());
    expect(page.querySelectorAll('h1')).toHaveLength(1);
    expect(page.querySelector('sb-page h1.title')!.textContent!.trim()).toBe('NVDA');
    expect(page.querySelector('sb-page .description')!.textContent!.trim()).toBe('One symbol, in depth');
  });

  it('names the symbol as the breadcrumb detail segment', () => {
    mountDetail();
    expect(TestBed.inject(RouteTitleService).detail()).toBe('NVDA');
  });

  it('puts the symbol back after a title update clears it while the page is open', () => {
    const fixture = mountDetail();
    const titles = TestBed.inject(RouteTitleService);
    titles.set('Ticker detail', 'One symbol, in depth', '/somewhere-else');
    expect(titles.detail()).toBeNull();
    fixture.detectChanges();
    expect(titles.detail()).toBe('NVDA');
  });

  it('follows the symbol when the route reuses the page for another ticker', () => {
    const fixture = mountDetail();
    fixture.componentRef.setInput('symbol', 'MSFT');
    fixture.detectChanges();
    expect(TestBed.inject(RouteTitleService).detail()).toBe('MSFT');
    expect(el(fixture).querySelector('sb-page h1.title')!.textContent!.trim()).toBe('MSFT');
  });

  it('has no scope bar and no in-page back link: the breadcrumb is the way back', () => {
    const page = el(mountDetail());
    expect(page.querySelector('[page-scope]')).toBeNull();
    expect(page.querySelector('a.back')).toBeNull();
    expect(page.querySelector('sb-section-head')).toBeNull();
  });

  it('puts the counts at the header right, the chart primary and the trades panel secondary', () => {
    const page = el(mountDetail());
    expect(page.querySelector('sb-page [page-actions]')!.textContent!.replace(/\s+/g, ' ').trim()).toBe('1 open · 1 closed');
    const primary = page.querySelectorAll('sb-page [page-primary]');
    expect(primary).toHaveLength(1);
    expect([...primary[0].children].map((n) => n.tagName.toLowerCase()))
      .toEqual(['sb-chart-toolbar', 'sb-chart-container']);
    const secondary = page.querySelectorAll('sb-page [page-secondary]');
    expect(secondary).toHaveLength(1);
    expect(secondary[0].querySelector('sb-data-table')).toBeTruthy();
    expect(secondary[0].querySelector('a.all-link')!.getAttribute('href')).toBe('/trades?ticker=NVDA');
  });

  it('puts the chart toolbar above the chart; a range pill sets the window (v255 §4)', () => {
    const fixture = mountDetail();
    const primary = [...el(fixture).querySelector('[page-primary]')!.children].map((n) => n.tagName.toLowerCase());
    expect(primary.slice(0, 2)).toEqual(['sb-chart-toolbar', 'sb-chart-container']);
    el(fixture).querySelectorAll<HTMLButtonElement>('sb-chart-toolbar .pill')[0].click();
    expect(TestBed.inject(ChartStore).window()).toBe(63);
  });

  it('keys the chart and its toolbar as the ticker chart, so they share toggles (v255 §4)', () => {
    const debug = mountDetail().debugElement;
    const chart = debug.query(By.directive(ChartStub)).componentInstance as ChartStub;
    const bar = debug.query(By.directive(ChartToolbar)).componentInstance as ChartToolbar;
    expect([chart.chartKey(), bar.chartKey()]).toEqual(['ticker', 'ticker']);
  });

  it('opens the chart fullscreen with a second chart keyed fullscreen; Back closes only it (v255 §4)', () => {
    installDialogPolyfill();
    const back = vi.spyOn(window.history, 'back').mockImplementation(() => undefined);
    const fixture = mountDetail();
    el(fixture).querySelector<HTMLButtonElement>('[page-primary] > sb-chart-toolbar .fullscreen')!.click();
    fixture.detectChanges();
    const dialog = el(fixture).querySelector('sb-chart-fullscreen dialog') as HTMLDialogElement;
    expect(dialog.open).toBe(true);
    const keys = () => fixture.debugElement.queryAll(By.directive(ChartStub))
      .map((d) => (d.componentInstance as ChartStub).chartKey());
    expect(keys()).toEqual(['ticker', 'fullscreen']);
    window.dispatchEvent(new PopStateEvent('popstate', { state: null }));
    fixture.detectChanges();
    expect(dialog.open).toBe(false);
    expect(keys()).toEqual(['ticker']);
    expect(back).not.toHaveBeenCalled();
    back.mockRestore();
  });

  it('is a live chart on the page and in fullscreen (v255 §4)', () => {
    installDialogPolyfill();
    const fixture = mountDetail();
    el(fixture).querySelector<HTMLButtonElement>('[page-primary] > sb-chart-toolbar .fullscreen')!.click();
    fixture.detectChanges();
    expect(fixture.debugElement.queryAll(By.directive(ChartStub)).map((d) => (d.componentInstance as ChartStub).live()))
      .toEqual([true, true]);
  });

  it('sets its order figures on the 14px body step, in both densities', () => {
    const srcCss = componentCss('app/workspaces/watchlist/ticker-detail.ts');
    expect(srcCss).toMatch(/:host\s*\{[^}]*--text-table:\s*var\(--text-body\);/);
  });
});

/* Spec v256 §1 "List insert" / "List remove": a live table opts in. */
describe('TickerDetail row motion (v256 §1)', () => {
  it("opts the ticker's trades table into row motion", () => {
    const src = readFileSync(join(process.cwd(), 'src/app/workspaces/watchlist/ticker-detail.ts'), 'utf8');
    const tables = src.match(/<sb-data-table\b[\s\S]*?\/>/g) ?? [];
    expect(tables).toHaveLength(1);
    expect(tables[0]).toContain('[rowMotion]="true"');
  });
});
