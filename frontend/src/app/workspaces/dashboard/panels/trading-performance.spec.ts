import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { provideRouter } from '@angular/router';
import { describe, expect, it, beforeEach } from 'vitest';

import { MarketMeta } from '../../../api/models';
import { EquityCandlesStore } from '../../../stores/equity-candles.store';
import { LiveValuesStore } from '../../../stores/live-values.store';
import { FakeLiveValues } from '../../../testing/fake-live-values';
import { equityCandlesStoreStub } from '../../../testing/equity-candles-store.stub';
import { installMatchMediaPolyfill } from '../../../testing/match-media-polyfill';
import { ViewportService } from '../../../ui/breakpoints';
import { componentCss, ruleBody } from '../../../ui/testing/component-css';
import { SCOPE_PRESETS, ScopePreset, ScopeSelection, TimeWindow, rangeChipLabel } from './equity-range.model';
import { KPI_HELP, PANEL_HELP } from './panel-help';
import { PortfolioValue } from './portfolio-value';
import {
  PERF_BASIS, TradingPerformance, joinSub, performanceSample, presetLabel, withBasis,
} from './trading-performance';
import { MetricCard } from '../../../ui/metric-card';
import { MIN_SAMPLE_N, PERFORMANCE_CAVEAT, StatTile } from '../../../ui/stat-tile';

installMatchMediaPolyfill();

const preset = (value: ScopePreset): ScopeSelection => ({ kind: 'preset', preset: value });
/** 3 Sep – 18 Oct on the New York clock: `to` is the exclusive 19 Oct midnight. */
const RANGE_WINDOW: TimeWindow = { from: '2026-09-03T04:00:00.000Z', to: '2026-10-19T04:00:00.000Z' };
const RANGE: ScopeSelection = { kind: 'range', window: RANGE_WINDOW };
const TODAY_BLOCK = { amount: 15, pct: 0.4, n: 3, wins: 2, losses: 1 };

describe('trading performance panel', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([]),
        { provide: EquityCandlesStore, useValue: equityCandlesStoreStub() },
        { provide: ViewportService, useValue: { isPhone: signal(false), listboxSelect: signal(false) } },
        { provide: LiveValuesStore, useClass: FakeLiveValues },
      ],
    });
  });

  it('passes equityMeta to the portfolio value', () => {
    const meta: MarketMeta = {
      as_of: '2026-10-29', refreshing: false, stale_count: 0, missing_count: 0, incomplete: false,
      computed_at: '2026-10-29T14:00:00Z', stale_inputs: false, source: 'snapshot', error: null,
    };
    expect(render({ balance: 100, changePct: 1 }).querySelector('sb-portfolio-value .as-of')).toBeNull();
    expect(render({ balance: 100, changePct: 1, equityMeta: meta }).querySelector('sb-portfolio-value .as-of')).not.toBeNull();
  });

  describe('open P&L freshness (v201)', () => {
    const meta = (missing_count: number) => ({
      as_of: new Date(Date.now() - 90_000).toISOString(), refreshing: false, stale_count: 0,
      missing_count, incomplete: missing_count > 0, source: 'request' as const, error: null,
    });

    it('shows the open P&L as-of and an incomplete note', () => {
      const el = render({ openPnlPct: 1.2, openMeta: meta(2) });
      const block = el.querySelector('.open-pnl')!;
      expect(block.querySelector('sb-market-value .mv-age')?.textContent?.trim()).toBe('1 min ago');
      expect(block.textContent).toContain('incomplete: 2 positions unpriced');
    });

    it('says one position, not positions, for a single miss', () => {
      expect(render({ openMeta: meta(1) }).querySelector('.open-pnl')!.textContent).toContain('incomplete: 1 position unpriced');
    });

    it('renders no label without a meta', () => {
      const el = render({ openPnlPct: 1.2 });
      expect(el.querySelector('.open-pnl sb-market-value')).toBeNull();
      expect(el.querySelector('.open-pnl sb-incomplete-note')).toBeNull();
    });

    it('shows no incomplete note when nothing is missing', () => {
      expect(render({ openMeta: meta(0) }).querySelector('.open-pnl')!.textContent).not.toContain('incomplete');
    });
  });

  function render(inputs: Record<string, unknown>) {
    const f = TestBed.createComponent(TradingPerformance);
    for (const [key, value] of Object.entries(inputs)) f.componentRef.setInput(key, value);
    f.detectChanges();
    return f.nativeElement as HTMLElement;
  }

  function card(el: HTMLElement, label: string): HTMLElement {
    return [...el.querySelectorAll<HTMLElement>('sb-metric-card')]
      .find((c) => c.querySelector('.label')?.textContent?.trim() === label)!;
  }

  function tint(c: HTMLElement): 'pos' | 'neg' | null {
    if (c.classList.contains('tint-pos')) return 'pos';
    return c.classList.contains('tint-neg') ? 'neg' : null;
  }

  function row(el: HTMLElement, label: string): HTMLElement {
    return [...el.querySelectorAll<HTMLElement>('.mobile-summary > div')]
      .find((d) => d.querySelector('span')?.textContent?.trim() === label)!;
  }

  it('judges win rate and payoff together against break-even', () => {
    // payoff 1.0 -> break-even 50%; the band is +/-0.5 pp.
    const pair = (winRate: number, winRateN = 12) => {
      const el = render({ winRate, winRateN, payoffRatio: 1, currency: '€' });
      return [tint(card(el, 'Win rate')), tint(card(el, 'Payoff ratio'))];
    };
    expect(pair(60)).toEqual(['pos', 'pos']);
    expect(pair(40)).toEqual(['neg', 'neg']);
    expect(pair(50.3)).toEqual([null, null]);
    expect(pair(60, 4)).toEqual([null, null]);
  });

  it('tints open P&L, expectancy and realised by sign, and never a dash', () => {
    const el = render({ openPnlPct: 1.2, expectancyR: -0.16, realizedAmount: null,
                        currency: '€' });
    expect(tint(card(el, 'Open P&L'))).toBe('pos');
    expect(tint(card(el, 'Expectancy'))).toBe('neg');
    const realised = card(el, 'Realised today');
    expect(tint(realised)).toBeNull();
    expect(realised.querySelector('.value')!.classList.contains('absent')).toBe(true);
  });

  it('has no Risk used card or row (dropped 2026-10-23)', () => {
    const el = render({ currency: '€' });
    expect(card(el, 'Risk used')).toBeUndefined();
    expect(row(el, 'Risk')).toBeUndefined();
    expect(el.textContent).not.toContain('Risk used');
  });

  it('never judges open trades or average confidence', () => {
    const el = render({ openTrades: 3, avgConfidence: 4.5, currency: '€' });
    for (const label of ['Open trades', 'Avg confidence']) {
      expect(tint(card(el, label))).toBeNull();
      expect(card(el, label).querySelector('.value')!.className).not.toMatch(/\b(pos|neg|warn)\b/);
    }
  });

  it('gives the phone summary rows the same tones', () => {
    const el = render({ changePct: -0.4, winRate: 60, winRateN: 12, payoffRatio: 1, expectancyR: 0.2,
                        todayRealized: TODAY_BLOCK, openTrades: 2, currency: '€' });
    expect(row(el, 'Today').getAttribute('data-tone')).toBe('neg');
    expect(row(el, 'Win rate').getAttribute('data-tone')).toBe('pos');
    expect(row(el, 'Payoff').getAttribute('data-tone')).toBe('pos');
    expect(row(el, 'Expectancy').getAttribute('data-tone')).toBe('pos');
    expect(row(el, 'Realised today').getAttribute('data-tone')).toBe('pos');
    expect(row(el, 'Open').getAttribute('data-tone')).toBeNull();
  });

  it('carries no "Paper account" caption under the KPI grid (dropped 2026-10-23)', () => {
    const el = render({ currency: '€' });
    expect(el.querySelector('.account')).toBeNull();
    expect(el.textContent).not.toContain('Paper account');
  });

  it('shows all seven metrics in Today mode', () => {
    const el = render({
      openPnlPct: 0.36, winRate: 49.1, expectancyR: -0.16, avgConfidence: 4.0,
      todayRealized: TODAY_BLOCK, openTrades: 1,
      payoffRatio: 2.34, currency: '€',
    });
    const labels = [...el.querySelectorAll('sb-metric-card')]
      .map((c) => c.textContent ?? '');
    expect(labels.length).toBe(7);  // the Open risk tile is not a metric card
    expect(el.textContent).toContain('Payoff ratio');
    expect(el.textContent).toContain('2.34');
  });

  it('phone summary carries win rate, expectancy, payoff and realised', () => {
    // At <=640px the seven-card grid is display:none, so the phone summary is
    // the only place these four figures can appear.
    const el = render({
      winRate: 49.1, winRateN: 12, expectancyR: -0.16, payoffRatio: 2.34,
      todayRealized: TODAY_BLOCK, currency: '€',
    });
    const text = el.querySelector('.mobile-summary')!.textContent ?? '';
    expect(text).toContain('Win rate');
    expect(text).toContain('49.1%');
    expect(text).toContain('Expectancy');
    expect(text).toContain('−0.16R');
    expect(text).toContain('Payoff');
    expect(text).toContain('2.34');
    expect(text).toContain('Realised today');
  });

  it('prints an expectancy that rounds to zero unsigned (v240 Decision 10)', () => {
    const el = render({
      winRate: 49.1, winRateN: 12, expectancyR: -0.004, payoffRatio: 2.34,
      todayRealized: TODAY_BLOCK, currency: '€',
    });
    const text = el.querySelector('.mobile-summary')!.textContent ?? '';
    expect(text).toContain('0.00R');
    expect(text).not.toContain('−0.00R');
  });

  it('shows the open P&L amount under the percentage', () => {
    const el = render({ openPnlPct: 2.5, openPnlAmount: 1234.5, currency: '€' });
    const card = [...el.querySelectorAll('sb-metric-card')]
      .find((c) => c.textContent?.includes('Open P&L'))!;
    expect(card.textContent).toContain('2.50%');
    expect(card.textContent).toContain('1,234.50');
  });

  it('colours the open P&L amount by its sign, like the percentage', () => {
    const subOf = (amountValue: number) => {
      const el = render({ openPnlPct: 1, openPnlAmount: amountValue, currency: '€' });
      const card = [...el.querySelectorAll('sb-metric-card')]
        .find((c) => c.textContent?.includes('Open P&L'))!;
      return card.querySelector('.sub')!;
    };
    expect(subOf(50).classList.contains('pos')).toBe(true);
    expect(subOf(-50).classList.contains('neg')).toBe(true);
    expect(subOf(0).classList.contains('pos') || subOf(0).classList.contains('neg')).toBe(false);
  });

  it('explains an absent figure in today scope instead of a bare dash', () => {
    const el = render({ payoffRatio: null, realizedAmount: null, currency: '€' });
    const card = [...el.querySelectorAll('sb-metric-card')]
      .find((c) => c.textContent?.includes('Payoff ratio'))!;
    expect(card.textContent).toContain('none closed today');
  });

  it('offers the eight presets as chips above phone width, the active one pressed', () => {
    const el = render({ selection: preset('3M'), currency: '€' });
    const chips = [...el.querySelectorAll<HTMLButtonElement>('[data-preset]')];
    expect(chips.map((c) => c.textContent!.trim())).toEqual(SCOPE_PRESETS.map(presetLabel));
    expect(chips[0].textContent!.trim()).toBe('Today');
    expect(chips.filter((c) => c.getAttribute('aria-pressed') === 'true')
      .map((c) => c.getAttribute('data-preset'))).toEqual(['3M']);
    expect(el.querySelector('sb-select')).toBeNull();
    expect(el.querySelector('.range-chip')).toBeNull();
  });

  it('emits the preset the partner picked', () => {
    const f = TestBed.createComponent(TradingPerformance);
    f.detectChanges();
    let picked: ScopePreset | undefined;
    f.componentInstance.presetChange.subscribe((value: ScopePreset) => (picked = value));
    (f.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('[data-preset="YTD"]')!.click();
    expect(picked).toBe('YTD');
  });

  it('shows a Range chip with the visible dates while the scope is a hand-picked range', () => {
    const el = render({ selection: RANGE, currency: '€' });
    const chip = el.querySelector('.range-chip')!;
    expect(chip.textContent!.replace(/\s+/g, ' ').trim()).toBe(`Range ${rangeChipLabel(RANGE_WINDOW)}`);
    expect(chip.getAttribute('aria-current')).toBe('true');
    expect(el.querySelectorAll('[data-preset][aria-pressed="true"]')).toHaveLength(0);
  });

  it('marks the point-in-time cards "now" outside 1D', () => {
    const subs = (selection: ScopeSelection) => {
      const el = render({ selection, openTrades: 2, openPnlPct: 1, openPnlAmount: 10, currency: '€' });
      return ['Open P&L', 'Open trades']
        .map((label) => card(el, label).querySelector('.sub')?.textContent?.trim() ?? null);
    };
    const day = subs(preset('1D'));
    expect(day[1]).toBeNull();
    expect(subs(preset('1M'))).toEqual([`now · ${day[0]}`, 'now']);
    expect(subs(RANGE)[1]).toBe('now');
    expect(subs(preset('All'))[1]).toBe('now');
  });

  it('marks the phone summary\'s Open row "now" outside 1D', () => {
    const labels = (selection: ScopeSelection) =>
      [...render({ selection, currency: '€' }).querySelectorAll('.mobile-summary > div > span')]
        .map((s) => s.textContent!.replace(/\s+/g, ' ').trim());
    expect(labels(preset('5D'))).toEqual(expect.arrayContaining(['Open · now']));
    expect(labels(preset('1D'))).toEqual(expect.arrayContaining(['Open']));
  });

  it('says why a figure is absent, in the scope\'s own words', () => {
    const hint = (selection: ScopeSelection) =>
      card(render({ selection, payoffRatio: null, currency: '€' }), 'Payoff ratio')
        .querySelector('.sub')?.textContent?.trim() ?? null;
    expect(hint(preset('1D'))).toBe('none closed today');
    expect(hint(preset('3M'))).toBe('none closed in range');
    expect(hint(RANGE)).toBe('none closed in range');
    expect(hint(preset('All'))).toBeNull();
  });

  it('dims the last figures with a hint while a range refetch has failed, keeping the Range chip', () => {
    const el = render({ selection: RANGE, stale: true, currency: '€' });
    expect(el.querySelector('.grid')!.classList.contains('stale')).toBe(true);
    expect(el.querySelector('.mobile-summary')!.classList.contains('stale')).toBe(true);
    expect(el.querySelector('.refetch-failed')!.textContent).toContain('showing the last figures');
    expect(el.querySelector('.refetch-failed sb-icon.glyph')).not.toBeNull();
    expect(el.querySelector('.range-chip')).not.toBeNull();
    expect(render({ currency: '€' }).querySelector('.refetch-failed')).toBeNull();
  });

  it('renders a missing payoff ratio as no value, never as zero', () => {
    // null means "not enough outcomes yet". 0 would claim wins are worthless
    // against losses -- a real and very different statement.
    const el = render({ payoffRatio: null, currency: '€' });
    const card = [...el.querySelectorAll('sb-metric-card')]
      .find((c) => c.textContent?.includes('Payoff ratio'))!;
    expect(card.textContent).not.toContain('0.00');
  });

  it('carries no risk gauge -- that is the cut Risk & Exposure content', () => {
    const el = render({ currency: '€' });
    expect(el.querySelector('sb-donut')).toBeNull();
    expect(el.textContent).not.toContain('Remaining risk');
  });

  describe('loading rings', () => {
    const busyLabels = (el: HTMLElement) =>
      [...el.querySelectorAll('sb-metric-card.loading .label')].map((l) => l.textContent!.trim());

    it('ring the five window-scoped cards while a refetch is in flight, and not the "now" cards', () => {
      const el = render({ loading: true, currency: '€' });
      expect(busyLabels(el)).toEqual(
        ['Expectancy', 'Win rate', 'Payoff ratio', 'Realised today', 'Avg confidence']);
      expect(card(el, 'Win rate').querySelector('sb-spinner')).not.toBeNull();
      expect(card(el, 'Open P&L').querySelector('sb-spinner')).toBeNull();
      expect(card(el, 'Open trades').querySelector('sb-spinner')).toBeNull();
    });

    it('show nothing when idle', () => {
      const el = render({ currency: '€' });
      expect(busyLabels(el)).toEqual([]);
      expect(el.querySelector('sb-spinner')).toBeNull();
    });

    it('also ring the phone summary rows, dimming their figures, but not Portfolio, Today or Open', () => {
      const el = render({ loading: true, currency: '€' });
      const busyRows = [...el.querySelectorAll('.mobile-summary > div.busy > span')]
        .map((s) => s.textContent!.replace(/\s+/g, ' ').trim());
      expect(busyRows).toEqual(['Expectancy', 'Win rate', 'Payoff', 'Realised today']);
      expect(el.querySelectorAll('.mobile-summary sb-spinner')).toHaveLength(4);
      expect(row(el, 'Open').classList.contains('busy')).toBe(false);
      expect(row(el, 'Portfolio').classList.contains('busy')).toBe(false);
    });
  });

  describe('Today and Period modes', () => {
    const labels = (el: HTMLElement) =>
      [...el.querySelectorAll('sb-metric-card .label')].map((l) => l.textContent!.trim());
    const sub = (c: HTMLElement) => c.querySelector('.sub')?.textContent?.trim() ?? null;

    it("Today: one realised card, today's amount with % and counts beneath", () => {
      const el = render({ todayRealized: TODAY_BLOCK, realizedAmount: 999, currency: '€' });
      expect(labels(el).filter((l) => l.startsWith('Realised'))).toEqual(['Realised today']);
      const today = card(el, 'Realised today');
      expect(today.textContent).toContain('15.00');
      expect(sub(today)).toBe('+0.40% · 3 closed · 2W 1L');
      expect(tint(today)).toBe('pos');
    });

    it('Period: eight cards, Realised today still today and Realised in period naming its window', () => {
      const el = render({ selection: preset('1M'), todayRealized: TODAY_BLOCK, realizedAmount: -40, currency: '€' });
      expect(labels(el)).toHaveLength(8);
      expect(card(el, 'Realised today').textContent).toContain('15.00');
      const period = card(el, 'Realised in period');
      expect(period.textContent).toContain('40.00');
      expect(sub(period)).toBe('1M');
      expect(tint(period)).toBe('neg');
    });

    it('names a range, All days, and an empty period in the period card', () => {
      const periodSub = (selection: ScopeSelection, realizedAmount: number | null) =>
        sub(card(render({ selection, realizedAmount, currency: '€' }), 'Realised in period'));
      expect(periodSub(RANGE, 5)).toBe(rangeChipLabel(RANGE_WINDOW));
      expect(periodSub(preset('All'), 5)).toBe('All days');
      expect(periodSub(preset('All'), null)).toBe('All days');
      expect(periodSub(preset('3M'), null)).toBe('3M · none closed in range');
    });

    it("says none closed today, leaves out a missing %, and shows no sub before today's figures land", () => {
      expect(sub(card(render({ todayRealized: { ...TODAY_BLOCK, amount: null, n: 0, wins: 0, losses: 0 }, currency: '€' }), 'Realised today')))
        .toBe('none closed today');
      expect(sub(card(render({ todayRealized: { ...TODAY_BLOCK, pct: null }, currency: '€' }), 'Realised today')))
        .toBe('3 closed · 2W 1L');
      expect(sub(card(render({ currency: '€' }), 'Realised today'))).toBeNull();
    });

    it("rings Realised today on today's own fetch in Period, and on the scoped fetch in Today", () => {
      const busy = (inputs: Record<string, unknown>) =>
        card(render({ ...inputs, currency: '€' }), 'Realised today').classList.contains('loading');
      expect(busy({ selection: preset('1M'), loading: true })).toBe(false);
      expect(busy({ selection: preset('1M'), todayLoading: true })).toBe(true);
      expect(busy({ loading: true })).toBe(true);
      expect(busy({ todayLoading: true })).toBe(false);
    });

    it('phone summary: Realised today always, Realised in period only in Period', () => {
      const rows = (selection: ScopeSelection) =>
        [...render({ selection, todayRealized: TODAY_BLOCK, realizedAmount: 3, currency: '€' })
          .querySelectorAll('.mobile-summary > div > span')].map((s) => s.textContent!.trim());
      expect(rows(preset('1D'))).toContain('Realised today');
      expect(rows(preset('1D'))).not.toContain('Realised in period');
      expect(rows(RANGE)).toEqual(expect.arrayContaining(['Realised today', 'Realised in period']));
    });
  });

  describe('tooltips', () => {
    it('describe the panel and every KPI card', () => {
      const el = render({ currency: '€' });
      const panel = el.querySelector('sb-panel')!;
      expect(panel.hasAttribute('title')).toBe(false);
      expect(panel.querySelector('header [role="tooltip"]')!.textContent!.trim()).toBe(withBasis(PANEL_HELP.tradingPerformance));
      const titles = new Map([...el.querySelectorAll('sb-metric-card')].map((c) => [
        c.querySelector('.label')!.textContent!.trim(),
        c.querySelector('.label-row [role="tooltip"]')?.textContent?.trim()]));
      expect(titles.get('Open P&L')).toBe(PERF_BASIS.openPnl);
      expect(titles.get('Win rate')).toBe(PERF_BASIS.winRate);
      expect(titles.get('Expectancy')).toBe(PERF_BASIS.expectancy);
      expect(titles.get('Payoff ratio')).toBe(PERF_BASIS.payoffRatio);
      expect(titles.get('Realised today')).toBe(PERF_BASIS.realizedToday);
      expect(titles.get('Open trades')).toBe(KPI_HELP.openTrades);
      expect(titles.get('Avg confidence')).toBe(KPI_HELP.avgConfidence);
    });
  });

  it('passes the chart Latest press up to the scope owner', () => {
    const f = TestBed.createComponent(TradingPerformance);
    f.detectChanges();
    let presses = 0;
    f.componentInstance.viewReset.subscribe(() => (presses += 1));
    f.debugElement.query(By.directive(PortfolioValue)).componentInstance.viewReset.emit();
    expect(presses).toBe(1);
  });
});

describe('trading-performance tablet band', () => {
  const src = readFileSync(
    join(process.cwd(), 'src/app/workspaces/dashboard/panels/trading-performance.ts'),
    'utf8',
  );
  const srcCss = componentCss('app/workspaces/dashboard/panels/trading-performance.ts');

  it('has a treatment between sm and md, not only below sm', () => {
    // v186: colsMd carries the tablet band through the strip's shared grid.
    expect(src).toMatch(/<sb-stat-strip class="grid"[^>]*\[colsMd\]="2"/);
  });

  it('never leaves a four-track KPI grid below md', () => {
    expect(src).toMatch(/<sb-stat-strip class="grid"[^>]*\[cols\]="4"/);
    // The strip owns the columns; the panel declares no grid of its own.
    expect(srcCss).not.toBe('');
    expect(srcCss).not.toMatch(/\.grid\s*\{[^}]*grid-template-columns/);
  });

  it('gives the portfolio block the full panel width at every width (v172 candles)', () => {
    // A `minmax(0, 1fr) auto` split left the chart a ~240px column beside the KPI grid.
    const combined = srcCss.match(/\.combined\s*\{[^}]*\}/)?.[0] ?? '';
    expect(combined).toMatch(/grid-template-columns:\s*minmax\(0,\s*1fr\);/);
    expect(srcCss).not.toMatch(/\.combined\s*\{\s*display:\s*none/);
  });

  it('widens the seventh card to fill its row, so seven cards leave no hole', () => {
    // The cards are projected into the strip, so the span rule is the strip's (styles.scss).
    expect(src).toMatch(/<sb-stat-strip[^>]*\[fillLast\]="true"/);
    const globalCss = readFileSync(join(process.cwd(), 'src/styles.scss'), 'utf8');
    expect(globalCss).toMatch(
      /\.sb-strip-grid\.sb-strip-fill > :last-child:nth-child\(4n \+ 3\)\s*\{\s*grid-column:\s*span 2;\s*\}/,
    );
  });

  it('lets the odd last phone summary row span both columns', () => {
    expect(srcCss).toMatch(/\.mobile-summary > div:last-child:nth-child\(odd\)\s*\{\s*grid-column:\s*1\s*\/\s*-1;\s*\}/);
  });

  it('uses only declared breakpoint values', () => {
    const allowed = new Set(['639', '1023', '1439', '1919', '640', '1024', '1440', '1920']);
    const widths = [...srcCss.matchAll(/\(\s*(?:max|min)-width:\s*(\d+)px\s*\)/g)].map((m) => m[1]);
    expect(widths.length).toBeGreaterThan(0);
    expect(widths.filter((w) => !allowed.has(w))).toEqual([]);
  });
});

describe('trading performance scope on a phone (v181 §1)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([]),
        { provide: EquityCandlesStore, useValue: equityCandlesStoreStub() },
        // v277 §2.2: the phone preset picker is the native select.
        { provide: ViewportService, useValue: { isPhone: signal(true), listboxSelect: signal(false) } },
      ],
    });
  });

  function mount(selection: ScopeSelection) {
    const f = TestBed.createComponent(TradingPerformance);
    f.componentRef.setInput('selection', selection);
    f.detectChanges();
    return f;
  }

  it('is one native dropdown below 640px, never the chip row', () => {
    const el = mount(preset('1D')).nativeElement as HTMLElement;
    const select = el.querySelector<HTMLSelectElement>('sb-select.preset-select select')!;
    expect([...select.options].map((o) => o.value)).toEqual([...SCOPE_PRESETS]);
    expect(select.options[0].textContent!.trim()).toBe('Today');
    expect(el.querySelector('[data-preset]')).toBeNull();
  });

  it('selects a newly added Range entry when a chart drag replaces the phone preset', () => {
    const f = mount(preset('1D'));
    const select = (f.nativeElement as HTMLElement)
      .querySelector<HTMLSelectElement>('sb-select.preset-select select')!;
    expect(select.value).toBe('1D');

    f.componentRef.setInput('selection', RANGE);
    f.detectChanges();

    expect(select.value).toBe('Range');
    expect(select.selectedOptions[0].textContent!.trim())
      .toBe(`Range · ${rangeChipLabel(RANGE_WINDOW)}`);

    f.componentRef.setInput('selection', preset('1Y'));
    f.detectChanges();
    expect(select.value).toBe('1Y');
    expect([...select.options].some((option) => option.value === 'Range')).toBe(false);
  });

  it('lists the hand-picked range as its own entry and emits a preset picked from the list', () => {
    const f = mount(RANGE);
    const select = (f.nativeElement as HTMLElement)
      .querySelector<HTMLSelectElement>('sb-select.preset-select select')!;
    const last = select.options[select.options.length - 1];
    expect([last.value, last.textContent!.trim()])
      .toEqual(['Range', `Range · ${rangeChipLabel(RANGE_WINDOW)}`]);
    let picked: ScopePreset | undefined;
    f.componentInstance.presetChange.subscribe((value: ScopePreset) => (picked = value));
    select.value = '6M';
    select.dispatchEvent(new Event('change'));
    expect(picked).toBe('6M');
  });
});

describe('trading performance KPI strip (v186 D3)', () => {
  const srcCss = componentCss('app/workspaces/dashboard/panels/trading-performance.ts');

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([]),
        { provide: EquityCandlesStore, useValue: equityCandlesStoreStub() },
        { provide: ViewportService, useValue: { isPhone: signal(false), listboxSelect: signal(false) } },
        { provide: LiveValuesStore, useClass: FakeLiveValues },
      ],
    });
  });

  function render(inputs: Record<string, unknown>): HTMLElement {
    const f = TestBed.createComponent(TradingPerformance);
    for (const [key, value] of Object.entries(inputs)) f.componentRef.setInput(key, value);
    f.detectChanges();
    return f.nativeElement as HTMLElement;
  }

  it('puts every KPI card in one stat strip: four columns from md, two on a tablet', () => {
    const el = render({ currency: '€' });
    const strip = el.querySelector<HTMLElement>('sb-stat-strip.grid');
    expect(strip).not.toBeNull();
    expect(strip!.style.getPropertyValue('--strip-cols')).toBe('4');
    expect(strip!.style.getPropertyValue('--strip-cols-md')).toBe('2');
    expect(strip!.querySelector('.sb-strip-grid')!.classList).toContain('sb-strip-fixed');
    const cards = el.querySelectorAll('sb-metric-card');
    expect(cards.length).toBeGreaterThanOrEqual(7);
    expect(strip!.querySelectorAll('sb-metric-card')).toHaveLength(cards.length);
  });

  it('dims the strip host when the figures are stale, and only then', () => {
    expect(render({ stale: true, currency: '€' }).querySelector('sb-stat-strip')!.classList)
      .toContain('stale');
    expect(render({ currency: '€' }).querySelector('sb-stat-strip')!.classList)
      .not.toContain('stale');
  });

  it('keeps the stale dim and the phone hand-off to the summary on the strip host', () => {
    expect(ruleBody(srcCss, '.grid.stale, .mobile-summary.stale')).toBe('opacity: 0.55;');
    const phone = srcCss.match(/@media \(max-width: 639px\) \{[\s\S]*?\.mobile-summary \{/)?.[0] ?? '';
    expect(phone).not.toBe('');
    expect(phone).toMatch(/\.grid\s*\{\s*display:\s*none;\s*\}/);
  });

  it('draws no frame or gap of its own around the cards', () => {
    expect(srcCss).not.toBe('');
    expect(srcCss).not.toMatch(/\.grid\s*\{[^}]*gap:/);
    // The projected cards are grandchildren of the strip host.
    expect(srcCss).not.toMatch(/\.grid\s*>/);
    if (/nth-child\(4n \+ 3\)/.test(srcCss)) {
      expect(srcCss).toMatch(/\.grid sb-metric-card:last-child:nth-child\(4n \+ 3\)\s*\{\s*grid-column:\s*span 2;\s*\}/);
    }
  });
});

/* -- v195 §5.2 -- the performance strip leads with expectancy ------------ */

describe('trading performance leads with expectancy (v195 §5.2)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([]),
        { provide: EquityCandlesStore, useValue: equityCandlesStoreStub() },
        { provide: ViewportService, useValue: { isPhone: signal(false), listboxSelect: signal(false) } },
        { provide: LiveValuesStore, useClass: FakeLiveValues },
      ],
    });
  });

  function mount(inputs: Record<string, unknown>) {
    const f = TestBed.createComponent(TradingPerformance);
    for (const [key, value] of Object.entries(inputs)) f.componentRef.setInput(key, value);
    f.detectChanges();
    return f;
  }
  /** The cards' own inputs, in DOM order. */
  const cards = (f: ReturnType<typeof mount>) =>
    f.debugElement.queryAll(By.directive(MetricCard)).map((d) => d.componentInstance as MetricCard);
  const labels = (f: ReturnType<typeof mount>) => cards(f).map((c) => c.label());
  const cardSub = (f: ReturnType<typeof mount>, label: string) =>
    cards(f).find((c) => c.label() === label)!.sub();
  const cardHint = (f: ReturnType<typeof mount>, label: string) =>
    cards(f).find((c) => c.label() === label)!.description();
  const summaryLabels = (el: HTMLElement) =>
    [...el.querySelectorAll('.mobile-summary > div > span')].map((s) => s.textContent!.replace(/\s+/g, ' ').trim());
  const summaryRow = (el: HTMLElement, label: string) =>
    [...el.querySelectorAll<HTMLElement>('.mobile-summary > div')]
      .find((d) => d.querySelector('span')?.textContent?.trim() === label)!;

  it('opens the strip with Expectancy, then Win rate, then Payoff ratio', () => {
    expect(labels(mount({ currency: '€' }))).toEqual([
      'Expectancy', 'Win rate', 'Payoff ratio', 'Realised today', 'Open P&L', 'Open trades', 'Avg confidence',
    ]);
  });

  it('keeps that lead in Period mode, the period card after Realised today', () => {
    expect(labels(mount({ selection: { kind: 'preset', preset: '1M' }, currency: '€' }))).toEqual([
      'Expectancy', 'Win rate', 'Payoff ratio', 'Realised today', 'Realised in period',
      'Open P&L', 'Open trades', 'Avg confidence',
    ]);
  });

  it('shows N= on every rate card, payoff from the expectancy sample', () => {
    const f = mount({ expectancyR: 0.2, expectancyN: 42, winRate: 55, winRateN: 40, payoffRatio: 1.5, currency: '€' });
    expect(cardSub(f, 'Expectancy')).toBe('N=42');
    expect(cardSub(f, 'Win rate')).toBe('N=40');
    expect(cardSub(f, 'Payoff ratio')).toBe('N=42');
  });

  it('flags a thin sample in the stat tile\'s own words, and not from the threshold up', () => {
    const f = mount({ expectancyR: 0.2, expectancyN: 12, winRate: 55, winRateN: MIN_SAMPLE_N, payoffRatio: 1.5, currency: '€' });
    expect(cardSub(f, 'Expectancy')).toBe('N=12 · thin sample');
    expect(cardSub(f, 'Payoff ratio')).toBe('N=12 · thin sample');
    expect(cardSub(f, 'Win rate')).toBe(`N=${MIN_SAMPLE_N}`);
  });

  it('keeps the payoff no-close hint after its N', () => {
    const f = mount({ payoffRatio: null, expectancyN: 0, currency: '€' });
    expect(cardSub(f, 'Payoff ratio')).toBe('N=0 · thin sample · none closed today');
  });

  it('states the basis once in every performance hint, and not on the counts', () => {
    const f = mount({ selection: { kind: 'preset', preset: '1M' }, currency: '€' });
    for (const label of ['Expectancy', 'Win rate', 'Payoff ratio', 'Open P&L', 'Realised today', 'Realised in period']) {
      const hint = cardHint(f, label)!;
      expect(hint.split(PERFORMANCE_CAVEAT)).toHaveLength(2);
    }
    expect(cardHint(f, 'Expectancy')).toContain(KPI_HELP.expectancy);
    expect(cardHint(f, 'Realised in period')).toBe(PERF_BASIS.realized);
    expect(cardHint(f, 'Open trades')).toBe(KPI_HELP.openTrades);
    expect(cardHint(f, 'Avg confidence')).toBe(KPI_HELP.avgConfidence);
  });

  it('puts Expectancy before Win rate in the phone summary, each with its N', () => {
    const el = mount({ expectancyR: -0.16, expectancyN: 12, winRate: 49.1, winRateN: 40, payoffRatio: 2.34, currency: '€' })
      .nativeElement as HTMLElement;
    expect(summaryLabels(el)).toEqual(['Portfolio', 'Today', 'Open', 'Open risk', 'Expectancy', 'Win rate', 'Payoff', 'Realised today']);
    expect(summaryRow(el, 'Expectancy').querySelector('strong')!.textContent).toContain('−0.16R');
    expect(summaryRow(el, 'Expectancy').querySelector('.n')!.textContent!.trim()).toBe('N=12 · thin sample');
    expect(summaryRow(el, 'Win rate').querySelector('.n')!.textContent!.trim()).toBe('N=40');
    expect(summaryRow(el, 'Payoff').querySelector('.n')!.textContent!.trim()).toBe('N=12 · thin sample');
  });

  it('shows no N line in the summary before a sample is known', () => {
    const el = mount({ currency: '€' }).nativeElement as HTMLElement;
    expect(el.querySelectorAll('.mobile-summary .n')).toHaveLength(0);
  });
});

/* -- the KPI strip merged in: Open risk is a card of this panel ------------ */

describe('trading performance Open risk card', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([]),
        { provide: EquityCandlesStore, useValue: equityCandlesStoreStub() },
        { provide: ViewportService, useValue: { isPhone: signal(false), listboxSelect: signal(false) } },
        { provide: LiveValuesStore, useClass: FakeLiveValues },
      ],
    });
  });

  function mount(inputs: Record<string, unknown>) {
    const f = TestBed.createComponent(TradingPerformance);
    for (const [key, value] of Object.entries(inputs)) f.componentRef.setInput(key, value);
    f.detectChanges();
    return f;
  }
  const tile = (f: ReturnType<typeof mount>) =>
    f.debugElement.query(By.directive(StatTile)).componentInstance as StatTile;

  it('shows money and % of account, the cap beneath, linking to Risk', () => {
    const f = mount({ openRisk: '300 $ · 3.00%', riskCap: 'cap 2,000 $ · 20.00%', currency: '$' });
    expect(tile(f).label()).toBe('Open risk');
    expect(tile(f).value()).toBe('300 $ · 3.00%');
    expect(tile(f).secondary()).toBe('cap 2,000 $ · 20.00%');
    expect(tile(f).hint()).toBe('Breakdown on Risk →');
    const link = (f.nativeElement as HTMLElement).querySelector<HTMLAnchorElement>('a.risk-link')!;
    expect(link.getAttribute('href')).toBe('/risk');
    // A hint is a button, and a button cannot sit inside a link.
    expect(link.querySelector('button, sb-hint')).toBeNull();
  });

  it('shows no cap line without a cap, and a dash without a figure', () => {
    const f = mount({ currency: '$' });
    expect(tile(f).value()).toBe('—');
    expect(tile(f).secondary()).toBeNull();
  });

  it('sits in the same strip as the metric cards, after Open P&L and before Open trades', () => {
    const el = mount({ currency: '$' }).nativeElement as HTMLElement;
    const order = [...el.querySelectorAll('sb-stat-strip.grid > .sb-strip-grid > *')]
      .map((c) => c.querySelector('.label')!.textContent!.trim());
    expect(order.slice(order.indexOf('Open P&L'), order.indexOf('Open trades') + 1))
      .toEqual(['Open P&L', 'Open risk', 'Open trades']);
  });

  it('carries the figure and a link to Risk in the phone summary', () => {
    const f = mount({ openRisk: '94 € · <0.01%', currency: '€' });
    const row = (f.nativeElement as HTMLElement).querySelector('.mobile-summary > .risk-row')!;
    expect(row.querySelector('strong')!.textContent).toBe('94 € · <0.01%');
    expect(row.querySelector('a.sb-hit')!.getAttribute('href')).toBe('/risk');
  });

  it('lets a lone ninth card (Period mode) take its whole row', () => {
    const globalCss = readFileSync(join(process.cwd(), 'src/styles.scss'), 'utf8');
    expect(globalCss).toMatch(
      /\.sb-strip-grid\.sb-strip-fill > :last-child:nth-child\(4n \+ 1\)\s*\{\s*grid-column:\s*1 \/ -1;\s*\}/,
    );
  });
});

describe('trading performance helpers (v195 §5.2)', () => {
  it('adds the caveat once', () => {
    expect(withBasis('Average R per trade.')).toBe(`Average R per trade. ${PERFORMANCE_CAVEAT}`);
    expect(withBasis(`Average R per trade. ${PERFORMANCE_CAVEAT}`)).toBe(`Average R per trade. ${PERFORMANCE_CAVEAT}`);
  });

  it('writes N, with the thin cue below the minimum', () => {
    expect(performanceSample(null)).toBeNull();
    expect(performanceSample(0)).toBe('N=0 · thin sample');
    expect(performanceSample(MIN_SAMPLE_N - 1)).toBe(`N=${MIN_SAMPLE_N - 1} · thin sample`);
    expect(performanceSample(MIN_SAMPLE_N)).toBe(`N=${MIN_SAMPLE_N}`);
    expect(performanceSample(10, 5)).toBe('N=10');
  });

  it('joins only the parts that exist', () => {
    expect(joinSub('N=4', null, 'none closed today')).toBe('N=4 · none closed today');
    expect(joinSub(null, null)).toBeNull();
  });
});
