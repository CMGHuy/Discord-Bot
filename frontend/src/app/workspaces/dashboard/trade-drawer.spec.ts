import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Signal, WritableSignal, provideZonelessChangeDetection, signal } from '@angular/core';
import { By } from '@angular/platform-browser';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { beforeEach, describe, expect, it } from 'vitest';

import { TradeRow } from '../../api/models';
import { ConnectionStore } from '../../stores/connection.store';
import { ATTENTION_STORAGE } from '../../ui/attention/attention.service';
import { CLOCK } from '../../ui/clock';
import { componentCss } from '../../ui/testing/component-css';
import { RowActions } from './row-actions';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { provideMotion } from '../../ui/motion/motion.service';
import { PAPER_HINT, PAPER_MARKER, TradeDrawer, TradeDrawerHeader, drawerPnl, tradeDrawerFields } from './trade-drawer';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { Role } from '../../api/models';
import { SessionStore } from '../../stores/session.store';
import { EventStream } from '../../api/event-stream';
import { installMatchMediaPolyfill } from '../../testing/match-media-polyfill';
import { PlanChart } from '../trades/why/plan-chart';

// The drawer now embeds the compact trade chart (v255 §1.6), and
// lightweight-charts asks for matchMedia the moment a chart exists.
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

let role: Role = 'admin';
beforeEach(() => { role = 'admin'; });
function signInAs(as: Role): void {
  patchState(unprotected(TestBed.inject(SessionStore)), {
    status: 'authenticated', username: as === 'admin' ? 'admin' : 'viewer1', role: as,
  });
}

const NOW = Date.parse('2026-10-20T12:00:00Z');

function tradeRow(overrides: Partial<TradeRow> = {}): TradeRow {
  return {
    id: 't1', origin: 'plan', status: 'ACTIVE', ticker: 'AAPL',
    direction: 'bullish', strategy: 'RSI', horizon: '2w', tier: null, badge: null,
    confidence_level: null, confidence_score: null, quality_score: null,
    entry: 100, stop_loss: 95, target: 110, target2: 120,
    banked_fraction: null, banked_exit_price: null, banked_r: null,
    risk_reward: 2, shares: 10, open_shares: 10, position_value: 1000,
    current_price: 105, current_price_stale: false, exit_price: null, realized_pnl_amount: null,
    pnl_pct: null, r_multiple: null, held_hours: null, opened_at: '2026-10-19T12:00:00Z', closed_at: null,
    has_note: false, today: false, created_at: null, trigger_price: null,
    follow_score: null, progress_pct: null, entry_pct: null, progress_band: null,
    blink_seconds: null, status_label: 'Open', target_is_banked_tp1: false,
    stop_kind: 'risk', bar_kind: 'none', floor_r: null, price_r: null,
    headroom_r: null, distance_to_trigger_r: null, bars_to_expiry: null,
    leg_index: 0, leg_total: 1,
    ...overrides,
  } as TradeRow;
}

describe('tradeDrawerFields (v179 §3.2)', () => {
  it('lists the summary in reading order', () => {
    expect(tradeDrawerFields(tradeRow(), '€', NOW).map((f) => f.key)).toEqual([
      'direction', 'status', 'pnl', 'entry', 'stop', 'tp1', 'tp2', 'moves', 'rr', 'opened', 'held', 'strategy', 'horizon',
    ]);
  });

  it('shows where a closed trade or leg closed, and nothing for an open one', () => {
    const closed = tradeRow({ status: 'CLOSED', exit_price: 25.66, leg_index: 1, leg_total: 2 });
    const byKey = Object.fromEntries(tradeDrawerFields(closed, '€', NOW).map((f) => [f.key, f.value]));
    expect(byKey['closed_at_price']).toBe('25.66');
    const open = tradeRow({ status: 'ACTIVE', exit_price: null });
    expect(tradeDrawerFields(open, '€', NOW).map((f) => f.key)).not.toContain('closed_at_price');
  });

  it('shows the planned TP1 and stop once PARTIAL, with the working stop beside them', () => {
    // `target` is the live target (TP2) after TP1 banks; `target1` / `risk_stop` are the plan's own.
    const row = tradeRow({ status: 'PARTIAL', target: 120, target1: 110, target2: 120, risk_stop: 95, stop_loss: 104 });
    const byKey = Object.fromEntries(tradeDrawerFields(row, '€', NOW).map((f) => [f.key, f.value]));
    expect(byKey['tp1']).toBe('110.00');
    expect(byKey['tp2']).toBe('120.00');
    expect(byKey['stop']).toBe('95.00');
    expect(byKey['working_stop']).toBe('104.00');
  });

  it('omits the working stop on a closed leg', () => {
    const row = tradeRow({ status: 'CLOSED', risk_stop: 95, stop_loss: 104 });
    expect(tradeDrawerFields(row, '€', NOW).map((f) => f.key)).not.toContain('working_stop');
  });

  it('shows the live P&L of an open position as a percentage and an amount', () => {
    expect(drawerPnl(tradeRow())).toEqual({ pct: 5, amount: 50 });
    const pnl = tradeDrawerFields(tradeRow(), '€', NOW).find((f) => f.key === 'pnl')!;
    expect(pnl.value).toBe('+5.00% (+50.00 €)');
    expect(pnl.tone).toBe('pos');
    expect(pnl.numeric).toBe(true);
  });

  it('shows the realised P&L of a closed leg, signed and toned by its sign', () => {
    const row = tradeRow({ status: 'CLOSED', pnl_pct: -4, realized_pnl_amount: -40, current_price: null });
    const pnl = tradeDrawerFields(row, '€', NOW).find((f) => f.key === 'pnl')!;
    expect(pnl.value).toBe('−4.00% (−40.00 €)');
    expect(pnl.tone).toBe('neg');
  });

  it('labels the level a pending plan waits on as its trigger', () => {
    const row = tradeRow({ status: 'PENDING', entry: null, trigger_price: 101, open_shares: null, opened_at: null });
    const fields = tradeDrawerFields(row, '€', NOW);
    expect(fields.find((f) => f.key === 'trigger')).toMatchObject({ label: 'Trigger', value: '101.00', numeric: true });
    expect(fields.find((f) => f.key === 'entry')).toBeUndefined();
  });

  it('measures held time from the open while the server has not computed it', () => {
    const held = tradeDrawerFields(tradeRow(), '€', NOW).find((f) => f.key === 'held')!;
    expect(held.value).toBe('1d 0h 0m');
    const closed = tradeRow({ status: 'CLOSED', held_hours: 2.5, pnl_pct: 1, realized_pnl_amount: 10 });
    expect(tradeDrawerFields(closed, '€', NOW).find((f) => f.key === 'held')!.value).toBe('2h 30m');
  });

  it('renders every absent value as an em dash, never NaN or undefined', () => {
    const bare = tradeRow({
      direction: '', status_label: '', strategy: null, horizon: null, entry: null, trigger_price: null,
      stop_loss: null, target: null, target2: null, risk_reward: null, current_price: null,
      open_shares: null, opened_at: null, held_hours: null,
    });
    for (const field of tradeDrawerFields(bare, '€', NOW)) {
      expect(field.value, field.key).not.toMatch(/NaN|undefined|null/);
      expect(field.value.trim(), field.key).not.toBe('');
    }
    expect(tradeDrawerFields(bare, '€', NOW).find((f) => f.key === 'pnl')!.value).toBe('—');
  });
});

const seenStore = { raw: '[]' as string | null, writes: 0,
  getItem(): string | null { return this.raw; }, setItem(_k: string, v: string) { this.raw = v; this.writes++; } };

describe('sb-trade-drawer (v179 §3.2)', () => {
  let fixture: ComponentFixture<TradeDrawer>;

  beforeEach(() => {
    seenStore.raw = '[]'; seenStore.writes = 0;
    installDialogPolyfill();
    TestBed.configureTestingModule({
      providers: [
        { provide: ATTENTION_STORAGE, useValue: seenStore },
        provideZonelessChangeDetection(),
        provideRouter([]),
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: EventStream, useValue: new FakeEventStream() },
        provideMotion(false),
        { provide: CLOCK, useValue: signal(NOW) },
        { provide: ConnectionStore, useValue: { currency: signal('€') } },
      ],
    });
    signInAs(role);
  });

  function mount(row: TradeRow = tradeRow()): HTMLElement {
    fixture = TestBed.createComponent(TradeDrawer);
    fixture.componentRef.setInput('row', row);
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('opening the drawer marks the row\'s event seen, once (V253-14)', () => {
    mount(tradeRow({ status: 'ACTIVE' }));
    fixture.detectChanges();
    expect([JSON.parse(seenStore.raw!), seenStore.writes]).toEqual([['filled:t1'], 1]);
  });

  it('a close with no cue writes nothing (V253-14)', () => {
    mount(tradeRow({ status: 'CLOSED', close_reason: 'manual', exit_price: 101 }));
    expect(seenStore.writes).toBe(0);
  });

  it('is detail content: no drawer, no dialog, no closed output of its own (v254 §1.3)', () => {
    const el = mount();
    expect(el.querySelector('sb-drawer, dialog')).toBeNull();
    expect(el.querySelector('dl.fields')).not.toBeNull();
    expect('closed' in fixture.componentInstance).toBe(false);
  });

  it('explains the leg field with how the Dashboard counts legs (A4 audit)', () => {
    const el = mount(tradeRow({ leg_index: 0, leg_total: 2 }));
    const tip = el.querySelector('.field[data-field="leg"] sb-hint [role="tooltip"]')!.textContent!;
    expect(tip).toContain('count each realised leg as its own trade');
  });

  it('marks the trade as paper in its own header piece, explained in a hint (v194 A3)', () => {
    const header = TestBed.createComponent(TradeDrawerHeader);
    header.componentRef.setInput('row', tradeRow());
    header.detectChanges();
    const el = header.nativeElement as HTMLElement;
    expect(el.classList).toContain('paper-marker-row');
    expect(el.querySelector('.paper-marker')!.textContent!.trim()).toBe(PAPER_MARKER);
    expect(PAPER_MARKER).toBe('Paper trade');
    expect(el.querySelector('.paper-marker')!.hasAttribute('title')).toBe(false);
    expect(el.querySelector('sb-hint [role="tooltip"]')!.textContent!.trim()).toBe(PAPER_HINT);
  });

  it('renders each field as a label/value pair, numbers in the numeric face', () => {
    const el = mount();
    const rows = [...el.querySelectorAll('dl.fields > div.field')];
    expect(rows.map((r) => r.getAttribute('data-field'))).toContain('pnl');
    const stop = el.querySelector('[data-field="stop"]')!;
    expect(stop.querySelector('dt')!.textContent!.trim()).toBe('Stop');
    expect(stop.querySelector('dd')!.textContent!.trim()).toBe('95.00');
    expect(stop.querySelector('dd')!.classList).toContain('num');
    expect(el.querySelector('[data-field="strategy"] dd')!.classList).not.toContain('num');
    expect(el.querySelector('[data-field="pnl"] dd')!.classList).toContain('pos');
  });

  it('offers the row actions and the full trade page', () => {
    const el = mount();
    expect(el.querySelector('.drawer-actions sb-row-actions')).not.toBeNull();
    const link = el.querySelector<HTMLAnchorElement>('.drawer-actions a.full-trade')!;
    expect(link.textContent!.trim()).toBe('Open full trade →');
    expect(link.getAttribute('href')).toBe('/trades/t1');
    expect(link.classList).toContain('sb-hit');
  });

  const http = () => TestBed.inject(HttpTestingController);
  const planChart = () => fixture.debugElement.query(By.directive(PlanChart)).componentInstance as PlanChart;

  it('asks only for the compact chart of an open row, never its journal (v255 Handoff 14)', () => {
    mount();
    http().expectOne((req) => req.url === '/api/v1/market/chart/AAPL');
    http().expectNone((req) => req.url.endsWith('/journal'));
  });

  it('passes a single-leg row through unchanged, with no detail request', () => {
    const row = tradeRow();
    mount(row);
    http().expectNone('/api/v1/trades/t1');
    expect(planChart().trade()).toBe(row);
    expect(planChart().partialAt()).toBeNull();
  });

  it('fetches a closed row\'s journal and hands it to the compact chart above the fields', () => {
    const el = mount(tradeRow({ status: 'CLOSED', exit_price: 108, closed_at: '2026-10-20T10:00:00Z' }));
    const entry = { trade_id: 't1', mfe_r: 1.6, mae_r: 0.4, mfe_price: 108, mae_price: 98 };
    http().expectOne('/api/v1/trades/t1/journal').flush({ journaled: true, entry });
    fixture.detectChanges();
    const chart = planChart();
    expect([chart.compact(), chart.trade()?.id, chart.journal()]).toEqual([true, 't1', entry]);
    expect(el.querySelector('sb-plan-chart.detail-chart + dl.fields')).not.toBeNull();
  });

  it('drops the reply for an earlier selection and fetches the new one', () => {
    mount(tradeRow({ id: 't1', status: 'CLOSED' }));
    fixture.componentRef.setInput('row', tradeRow({ id: 't2', status: 'CLOSED' }));
    fixture.detectChanges();
    const [stale] = http().match('/api/v1/trades/t1/journal');
    expect(stale.cancelled).toBe(true);
    const entry = { trade_id: 't2', mfe_r: 2, mae_r: 0.1 };
    http().expectOne('/api/v1/trades/t2/journal').flush({ journaled: true, entry });
    fixture.detectChanges();
    expect(planChart().journal()).toEqual(entry);
  });

  it.each([
    ['an unjournaled trade', { body: { journaled: false, entry: null }, opts: {} }],
    ['a failed request', { body: { error: { code: 'unavailable', message: 'x' } }, opts: { status: 503, statusText: 'x' } }],
  ])('gives the chart no journal for %s, never an error state', (_label, reply) => {
    mount(tradeRow({ status: 'CLOSED' }));
    http().expectOne('/api/v1/trades/t1/journal').flush(reply.body, reply.opts);
    fixture.detectChanges();
    expect(planChart().journal()).toBeNull();
  });

  // A scaled-out position's list row is one leg of it (`_expand_plan_row`): its
  // exit and status are that leg's own, so the chart needs the unsplit row.
  const legRow = (overrides: Partial<TradeRow> = {}) =>
    tradeRow({ status: 'CLOSED', exit_price: 110, closed_at: '2026-10-19T15:00:00Z',
      leg_index: 0, leg_total: 2, ...overrides });
  const wholeTrade = (overrides: Partial<TradeRow> = {}) => ({
    ...tradeRow({ status: 'PARTIAL', banked_exit_price: 110, ...overrides }),
    detail: { status_history: [{ status: 'PARTIAL', reason: 'tp1', at: '2026-10-19T15:00:00Z' }] },
  });

  it('gives the chart no trade, never the leg row, while the whole trade loads', () => {
    mount(legRow());
    expect(planChart().trade()).toBeNull();
    expect(planChart().partialAt()).toBeNull();
    http().expectOne('/api/v1/trades/t1');
    http().expectNone('/api/v1/trades/t1/journal');
  });

  it('draws a leg row from the unsplit trade, whose status decides the journal', () => {
    mount(legRow());
    const whole = wholeTrade();
    http().expectOne('/api/v1/trades/t1').flush(whole);
    fixture.detectChanges();
    expect(planChart().trade()).toEqual(whole);
    expect(planChart().partialAt()).toBe('2026-10-19T15:00:00Z');
    http().expectNone('/api/v1/trades/t1/journal');
  });

  it('fetches the journal once the whole split trade is CLOSED', () => {
    mount(legRow({ leg_index: 1 }));
    http().expectOne('/api/v1/trades/t1').flush(wholeTrade({ status: 'CLOSED' }));
    fixture.detectChanges();
    const entry = { trade_id: 't1', mfe_r: 1.6, mae_r: 0.4 };
    http().expectOne('/api/v1/trades/t1/journal').flush({ journaled: true, entry });
    fixture.detectChanges();
    expect(planChart().journal()).toEqual(entry);
  });

  it('keeps the plain chart when the whole trade cannot be read', () => {
    mount(legRow());
    http().expectOne('/api/v1/trades/t1')
      .flush({ error: { code: 'unavailable', message: 'x' } }, { status: 503, statusText: 'x' });
    fixture.detectChanges();
    expect([planChart().trade(), planChart().partialAt(), planChart().journal()]).toEqual([null, null, null]);
    http().expectNone('/api/v1/trades/t1/journal');
  });

  it('drops the whole trade of an earlier selection', () => {
    mount(legRow());
    http().expectOne('/api/v1/trades/t1').flush(wholeTrade());
    fixture.detectChanges();
    fixture.componentRef.setInput('row', legRow({ id: 't2' }));
    fixture.detectChanges();
    expect(planChart().trade()).toBeNull();
    const pending = http().expectOne('/api/v1/trades/t2');
    fixture.componentRef.setInput('row', legRow({ id: 't3' }));
    fixture.detectChanges();
    expect(pending.cancelled).toBe(true);
    http().expectOne('/api/v1/trades/t3').flush(wholeTrade({ id: 't3' }));
    fixture.detectChanges();
    expect(planChart().trade()?.id).toBe('t3');
  });

  it('re-reads the whole trade when its runner closes, not on a price tick', () => {
    mount(legRow());
    http().expectOne('/api/v1/trades/t1').flush(wholeTrade());
    fixture.componentRef.setInput('row', legRow({ current_price: 111 }));
    fixture.detectChanges();
    http().expectNone('/api/v1/trades/t1');
    fixture.componentRef.setInput('row', legRow({ runner_exit_price: 115 }));
    fixture.detectChanges();
    http().expectOne('/api/v1/trades/t1');
  });

  it("keeps the open remainder's quote moving on the unsplit trade, with no new request", () => {
    const remainder = (overrides: Partial<TradeRow> = {}) =>
      tradeRow({ status: 'PARTIAL', leg_index: 1, leg_total: 2, ...overrides });
    mount(remainder({ current_price: 111 }));
    http().expectOne('/api/v1/trades/t1').flush(wholeTrade({ current_price: 111 }));
    fixture.detectChanges();
    const quote = { current_price: 113.5, current_price_stale: true, price_age_s: 4,
      price_as_of: '2026-10-20T11:59:56Z' };
    fixture.componentRef.setInput('row', remainder(quote));
    fixture.detectChanges();
    expect(planChart().trade()).toMatchObject({ ...quote, banked_exit_price: 110 });
    expect(planChart().partialAt()).toBe('2026-10-19T15:00:00Z');
    http().expectNone('/api/v1/trades/t1');
  });

  it.each([
    ['a closed leg row', 'CLOSED', 'PARTIAL'],
    ['a closed whole trade', 'PARTIAL', 'CLOSED'],
  ])("keeps the unsplit trade's own quote for %s", (_label, rowStatus, wholeStatus) => {
    mount(legRow({ status: rowStatus as TradeRow['status'], current_price: 99 }));
    http().expectOne('/api/v1/trades/t1')
      .flush(wholeTrade({ status: wholeStatus as TradeRow['status'], current_price: 111 }));
    fixture.detectChanges();
    expect(planChart().trade()?.current_price).toBe(111);
  });

  it('reads the whole trade when a single-leg row splits', () => {
    mount(tradeRow({ status: 'PARTIAL', leg_total: 1 }));
    http().expectNone('/api/v1/trades/t1');
    fixture.componentRef.setInput('row', tradeRow({ status: 'PARTIAL', leg_total: 2 }));
    fixture.detectChanges();
    http().expectOne('/api/v1/trades/t1');
  });

  it("re-reads the whole trade when only the row's status changes", () => {
    mount(legRow({ status: 'PARTIAL' }));
    http().expectOne('/api/v1/trades/t1').flush(wholeTrade());
    fixture.componentRef.setInput('row', legRow({ status: 'CLOSED' }));
    fixture.detectChanges();
    http().expectOne('/api/v1/trades/t1');
  });

  it('forwards completion from the existing row actions', () => {
    mount();
    let completed = 0;
    fixture.componentInstance.actionDone.subscribe(() => (completed += 1));
    fixture.debugElement.query(By.directive(RowActions)).componentInstance.done.emit();
    expect(completed).toBe(1);
  });

  // Native clipping and pointer targeting require layout, which jsdom lacks.
  // Opt in with SB_DRAWER_BROWSER_TESTS=1; no app server or database needed.
  it.runIf(process.env['SB_DRAWER_BROWSER_TESTS'] === '1')('keeps every row action visible and clickable inside the drawer', async () => {
    const { chromium } = await import('playwright');
    const browser = await chromium.launch({ channel: 'chrome', headless: true });
    try {
      for (const width of [390, 768, 1440]) {
        for (const status of ['ACTIVE', 'PENDING']) {
          const el = mount(tradeRow({ status }));
          el.querySelector<HTMLButtonElement>('sb-row-actions .trigger')!.click();
          fixture.detectChanges();
          const scopedCss = [...document.head.querySelectorAll('style')].map((style) => style.textContent).join('\n');
          const globalCss = ['styles/_palette.scss', 'styles/_tokens.scss', 'styles.scss']
            .map((path) => readFileSync(join(process.cwd(), 'src', path), 'utf8').replace(/@(?:import|use)[^;]+;/g, '')).join('\n');
          const page = await browser.newPage({ viewport: { width, height: 844 } });
          try {
            await page.setContent(`<style>${scopedCss}\n${globalCss}</style><dialog>${el.outerHTML}</dialog>`);
            await page.evaluate(() => {
              const dialog = document.querySelector('dialog')!;
              dialog.removeAttribute('open');
              dialog.showModal();
              document.querySelectorAll<HTMLElement>('[role="menuitem"]').forEach((item) => {
                item.addEventListener('click', () => { item.dataset['clicked'] = 'true'; });
              });
            });
            const items = page.getByRole('menuitem');
            expect(await items.allTextContents()).toEqual(status === 'ACTIVE'
              ? ['Close position', 'Add note'] : ['Cancel plan', 'Add note']);
            for (const item of await items.all()) {
              await item.scrollIntoViewIfNeeded();
              const bounds = await item.evaluate((element) => {
                const rect = element.getBoundingClientRect();
                const drawer = element.closest('dialog')!.getBoundingClientRect();
                return { left: rect.left, right: rect.right, drawerLeft: drawer.left, drawerRight: drawer.right };
              });
              expect(bounds.left, `${width}px ${status} menu left`).toBeGreaterThanOrEqual(bounds.drawerLeft);
              expect(bounds.right, `${width}px ${status} menu right`).toBeLessThanOrEqual(bounds.drawerRight);
              await item.click({ timeout: 2000 });
              expect(await item.getAttribute('data-clicked')).toBe('true');
            }
          } finally { await page.close(); }
          fixture.destroy();
        }
      }
    } finally { await browser.close(); }
  }, 30000);

  it('aligns each field on the text baseline and centres the action line', () => {
    const css = componentCss('app/workspaces/dashboard/trade-drawer.ts', 'sb-trade-drawer');
    expect(css).toMatch(/\.field\s*\{[^}]*align-items:\s*baseline/);
    expect(css).toMatch(/\.drawer-actions\s*\{[^}]*align-items:\s*center/);
    // No workspace media query (spec §4 anti-goal): the drawer's phone,
    // tablet and desktop geometry is sb-drawer's own.
    expect(css).not.toBe('');
    expect(css).not.toMatch(/@media/);
  });

  it('keeps the row-actions trigger beside the link for the admin (v207, unchanged)', () => {
    const el = mount();
    expect(el.querySelector('.drawer-actions sb-row-actions .trigger')).not.toBeNull();
    expect(el.querySelector('.drawer-actions a.full-trade')).not.toBeNull();
  });

  it('gives a viewer the link to the full trade and no command (v207)', () => {
    signInAs('viewer');
    const el = mount();
    const actions = el.querySelector('.drawer-actions')!;
    expect(actions.querySelector('sb-row-actions')).toBeNull();
    expect(actions.querySelectorAll('button')).toHaveLength(0);
    const link = actions.querySelector<HTMLAnchorElement>('a.full-trade')!;
    expect(link.getAttribute('href')).toBe('/trades/' + tradeRow().id);
  });
});

/* -- v195 §1.4 -- the drawer's order figures never shrink ------------------ */

describe('sb-trade-drawer order figures (v195 §1.4)', () => {
  it('sets entry, stop, targets and size on the 14px body step, in both densities', () => {
    const srcCss = componentCss('app/workspaces/dashboard/trade-drawer.ts', 'sb-trade-drawer');
    expect(srcCss).toMatch(/:host\s*\{[^}]*display:\s*contents;[^}]*--text-table:\s*var\(--text-body\);/);
    // The fields read --text-table, so re-pointing it on the host is what
    // lifts them; a field on its own fixed size would escape the floor.
    expect(srcCss).toMatch(/dd\s*\{[^}]*font-size:\s*var\(--text-table\)/);
  });
});

describe('tradeDrawerFields — the open share (v277 §2.4)', () => {
  const value = (row: TradeRow) => tradeDrawerFields(row, '$', NOW).find((f) => f.key === 'open_share')?.value;

  it('says how much of a partial position is still open', () => {
    expect(value(tradeRow({ status: 'PARTIAL', banked_fraction: 0.5 }))).toBe('Partially closed -- 50% still open');
  });

  it('has no such field for any other status', () => {
    expect(value(tradeRow({ status: 'ACTIVE' }))).toBeUndefined();
  });
});

describe('trade drawer keeps what the table cells dropped (v277 width decision)', () => {
  it('shows the distances and the position words', () => {
    const byKey = Object.fromEntries(tradeDrawerFields(tradeRow({ current_price: 94 }), '€', NOW).map((f) => [f.key, f.value]));
    expect(byKey['moves']).toBe('10.0% - 5.0%');
    expect(byKey['position']).toBe('Past stop');
  });
});
