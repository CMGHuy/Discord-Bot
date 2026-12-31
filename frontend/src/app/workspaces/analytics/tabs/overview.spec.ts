import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { provideRouter } from '@angular/router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { MarketMeta } from '../../../api/models';
import { installDialogPolyfill } from '../../../testing/dialog-polyfill';
import { installMatchMediaPolyfill } from '../../../testing/match-media-polyfill';
import { provideMotion } from '../../../ui/motion/motion.service';
import { ChartToolbar } from '../../../ui/chart/chart-toolbar';
import { TimeScaleSync } from '../../../ui/chart/time-scale-sync';
import { TimeSeries } from '../../../ui/chart/time-series';
import { amount, money } from '../../../ui/format';

import { AnalyticsStore, RELOCATED_METRICS } from '../../../stores/analytics.store';
import { ConnectionStore } from '../../../stores/connection.store';
import { LiveValuesStore } from '../../../stores/live-values.store';
import { FakeLiveValues } from '../../../testing/fake-live-values';
import { PreferencesStore } from '../../../stores/preferences.store';
import { ANALYTICS_DRAWDOWN_LABEL, ANALYTICS_EXPR_ABOUT, ANALYTICS_SHARPE_LABEL, DRAWDOWN_CHART_LABEL, OverviewTab } from './overview';
import { BAND_OK } from './variance-band.fixture';
import { Hint } from '../../../ui/hint';
import { componentCss, ruleBody } from '../../../ui/testing/component-css';
import { PERFORMANCE_CAVEAT, StatTile } from '../../../ui/stat-tile';

// sb-time-series creates a real lightweight-charts chart; fancy-canvas needs matchMedia.
installMatchMediaPolyfill();
installDialogPolyfill();

const SNAP_META: MarketMeta = {
  as_of: '2026-10-29', refreshing: false, stale_count: 0, missing_count: 0, incomplete: false,
  computed_at: '2026-10-29T14:00:00Z', stale_inputs: false, source: 'snapshot', error: null,
};
const REQ_META: MarketMeta = {
  ...SNAP_META, computed_at: null, source: 'request', as_of: '2026-10-28', missing_count: 1, incomplete: true,
};

/** The text of the sb-hint whose aria label is `label` (A4 audit). */
function hintText(fixture: ComponentFixture<unknown>, label: string): string {
  const hint = fixture.debugElement
    .queryAll(By.directive(Hint))
    .map((debug) => debug.componentInstance as Hint)
    .find((h) => h.label() === label);
  if (!hint) throw new Error(`no sb-hint labelled "${label}"`);
  return hint.text();
}

/** Focus the first hit matching `hitSelector` and return the chart tooltip's text (A4 audit). */
async function tooltipText(fixture: ComponentFixture<unknown>, hitSelector: string): Promise<string> {
  const hit = (fixture.nativeElement as HTMLElement).querySelector<HTMLElement>(hitSelector);
  if (!hit) throw new Error(`no chart hit "${hitSelector}"`);
  hit.dispatchEvent(new FocusEvent('focus'));
  fixture.detectChanges();
  await fixture.whenStable();
  const tip = (fixture.nativeElement as HTMLElement).querySelector('sb-chart-tooltip .tooltip');
  return tip?.textContent?.replace(/\s+/g, ' ').trim() ?? '';
}

/* The store is stubbed down to the signals this tab reads: a tab component
 * owns no HTTP (spec v94 D12), so its spec asserts rendering, not fetching. */
function storeStub(over: Record<string, unknown> = {}) {
  const base = {
    unit: signal('r'), scopeN: signal(312), tableOpen: signal({}),
    performance: signal({
      totals: { total: 40, open: 6, closed: 34 }, win_rate: 53.5, win_rate_n: 34,
      expectancy_r: -0.136, expectancy_n: 34, derived: { total_return_pct: 4.2 },
      distributions: { returns: [], r_multiples: [{ lo: -1, hi: 0, count: 12 }] },
      calendar: [{ month: '2026-08', return_pct: 1.2, pnl: 240, n: 20 }],
      rolling_wr: [], rolling_exp_r: [], relocated: {}, by_confidence: {},
      scope: {}, n: 312,
    }),
    performanceError: signal(null),
    equityCurve: signal({
      points: [{ date: '2026-08-01', cum_r: 1, drawdown_r: 0, cum_pnl: 70, cum_pct: 0.7 },
               { date: '2026-08-02', cum_r: 0.5, drawdown_r: 0.5, cum_pnl: 40, cum_pct: 0.4 }],
      points_n: 2, as_of: '2026-08-02', scope: {}, n: 2,
    }),
    equityCurveError: signal(null),
    rHistogram: signal<unknown>(null), rHistogramError: signal<string | null>(null),
    dailyR: signal<unknown>(null), dailyRError: signal<string | null>(null),
    varianceBand: signal(null), varianceBandError: signal(null),
    performanceMeta: signal<MarketMeta | null>(null), equityCurveMeta: signal<MarketMeta | null>(null),
    setTableOpen: () => {}, reload: () => {},
  };
  return { ...base, ...over };
}

function render(over: Record<string, unknown> = {}) {
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideRouter([]),
      { provide: AnalyticsStore, useValue: storeStub(over) },
      { provide: ConnectionStore, useValue: { currency: signal('$') } },
      { provide: LiveValuesStore, useClass: FakeLiveValues },
      { provide: PreferencesStore, useValue: { values: () => ({}), update: () => {} } },
    ],
  });
  const fixture = TestBed.createComponent(OverviewTab);
  fixture.detectChanges();
  return { fixture, el: fixture.nativeElement as HTMLElement };
}

describe('OverviewTab', () => {
  beforeEach(() => TestBed.resetTestingModule());

  it('links to the Benchmark tab in place of the dead SPY notes (v208)', () => {
    for (const unit of ['r', 'pct', 'money']) {
      TestBed.resetTestingModule();
      const { el } = render({ unit: signal(unit) });
      const link = el.querySelector<HTMLAnchorElement>('a.benchmark-link');
      expect(link, unit).not.toBeNull();
      expect(link!.textContent!.trim()).toBe('Compare with indexes → Benchmark tab');
      expect(link!.getAttribute('href')).toBe('/insights/analytics?tab=benchmark');
      expect(el.textContent).not.toContain('SPY indexed');
      expect(el.textContent).not.toContain('SPY appears in % mode only');
    }
  });

  it('keeps the link when the scope has no closed trades', () => {
    const { el } = render({ equityCurve: signal({ points: [], points_n: 0, as_of: null, scope: {}, n: 0 }) });
    expect(el.querySelector('a.benchmark-link')).not.toBeNull();
  });

  it('shows six KPI tiles, all six labelled', () => {
    const { el } = render();
    expect(el.querySelectorAll('sb-stat-tile').length).toBeGreaterThanOrEqual(6);
    const text = el.textContent as string;
    for (const label of ['Total R', 'ExpR', 'Win rate', 'Profit factor', 'Max drawdown', 'Sharpe']) {
      expect(text).toContain(label);
    }
  });

  it('gives the R-multiple tiles a money line, but never one for a unitless metric', () => {
    // Win rate, Profit factor and Sharpe carry no money or R reading at all
    // (`AnalyticsDerivedMetrics.profit_factor`'s own doc comment: "unitless
    // like sharpe_ann/sortino_ann") -- a screenshot pass once caught them
    // rendered as "+3.50R" / "+3.50 €" because they were run through the
    // same R/%/$ tile formatter as Total R and ExpR.
    const { el } = render();
    const tileFor = (label: string) =>
      Array.from(el.querySelectorAll('sb-stat-tile')).find((tile) => tile.textContent?.includes(label));

    for (const label of ['Total R', 'ExpR', 'Max drawdown']) {
      expect(tileFor(label)?.querySelector('.secondary')).not.toBeNull();
    }
    for (const label of ['Win rate', 'Profit factor', 'Sharpe']) {
      const tile = tileFor(label);
      expect(tile?.querySelector('.secondary')).toBeNull();
      expect(tile?.textContent).not.toMatch(/[$€]/);
    }
    // Win rate is a rate, not an R-multiple -- it always reads as a percentage.
    expect(tileFor('Win rate')?.textContent).toContain('53.50%');
    // The figure itself, not the A4 hint beside it (which names ExpR).
    expect(tileFor('Win rate')?.querySelector('.value')?.textContent).not.toContain('R');
  });

  it('draws equity and drawdown as two panes, not a toggle', () => {
    const { el } = render();
    expect(el.querySelectorAll('sb-time-series')).toHaveLength(2);
    expect(el.textContent).toContain('Drawdown');
    expect(el.querySelector('sb-segmented[aria-label="Equity view"]')).toBeNull();
  });

  it('renders outcome as one share bar, never a donut', () => {
    const { el } = render();
    expect(el.querySelector('sb-share-bar')).not.toBeNull();
    expect(el.querySelector('sb-donut')).toBeNull();
  });

  it('replaces a failed panel with a retry surface, not an empty chart', () => {
    const { el } = render({ equityCurve: signal(null), equityCurveError: signal('The admin is not responding.') });
    expect(el.querySelector('sb-panel-error')).not.toBeNull();
    expect(el.textContent).toContain('Could not load');
  });

  it('carries the whole-book Normal bad luck panel across both columns', () => {
    const { el } = render({ varianceBand: signal(BAND_OK) });
    const panel = el.querySelector('sb-variance-band-panel');
    expect(panel).not.toBeNull();
    expect(panel?.classList.contains('wide')).toBe(true);
    expect(panel?.textContent).toContain('Normal bad luck');
    expect(panel?.textContent).toContain("Whole book, closed trades only. Filters don't apply.");
  });

  /* -- the six relocated metrics (Task T1 gap 6) ------------------------ */
  /* Moved here from `analytics.store.spec.ts`'s comment pointer (S4 Step 8):
   * the tiles/rows that render the six relocated metrics now live on this
   * tab, so the "all six appear" assertion belongs here, not at the store
   * level -- and so does the store's own retired distinction between an
   * absent key (a lost metric) and a present `null` (a real "not yet"
   * answer), which a plain "all six appear" check would not catch. */

  it('surfaces all six metrics relocated from the Dashboard in the Outcome panel', () => {
    const { el } = render({
      performance: signal({
        totals: { total: 40, open: 6, closed: 34 }, win_rate: 53.5, win_rate_n: 34,
        expectancy_r: -0.136, expectancy_n: 34,
        derived: { total_return_pct: 4.2, avg_win_r: 1.5, avg_loss_r: -0.8, payoff_r: 1.875 },
        distributions: { returns: [], r_multiples: [{ lo: -1, hi: 0, count: 12 }] },
        calendar: [{ month: '2026-08', return_pct: 1.2, pnl: 240, n: 20 }],
        rolling_wr: [], rolling_exp_r: [], by_confidence: {}, scope: {}, n: 312,
        relocated: {
          wins: 21, losses: 13, avg_realized_pct: 1.84, best_trade_pct: 12.5,
          worst_trade_pct: -6.1, avg_holding_days: 9.2,
        },
      }),
    });
    const text = el.textContent as string;
    for (const metric of RELOCATED_METRICS) {
      expect(text).toContain(metric.label);
    }
    // None of them should read as missing when the payload actually carries them.
    expect(el.querySelector('.pairs .missing')).toBeNull();
  });

  it('flags a relocated metric the payload stopped sending as missing, distinct from a real null', () => {
    const { el } = render({
      performance: signal({
        totals: { total: 40, open: 6, closed: 34 }, win_rate: 53.5, win_rate_n: 34,
        expectancy_r: -0.136, expectancy_n: 34, derived: { total_return_pct: 4.2 },
        distributions: { returns: [], r_multiples: [] },
        calendar: [], rolling_wr: [], rolling_exp_r: [], by_confidence: {}, scope: {}, n: 312,
        relocated: {
          wins: 0, losses: 0,
          avg_realized_pct: null, best_trade_pct: null, worst_trade_pct: null,
          // avg_holding_days deliberately absent -- the API stopped sending it.
        },
      }),
    });

    const missingRow = el.querySelector('.pairs .missing');
    expect(missingRow).not.toBeNull();
    expect(missingRow?.textContent).toContain('Avg holding');
    expect(missingRow?.textContent?.toLowerCase()).toContain('missing');

    // A present-but-null metric is a real answer, not a flagged omission.
    const rows = Array.from(el.querySelectorAll('.pairs > div'));
    const avgRealised = rows.find((row) => row.textContent?.includes('Avg realised'));
    expect(avgRealised).toBeDefined();
    expect(avgRealised?.classList.contains('missing')).toBe(false);
    expect(avgRealised?.textContent?.toLowerCase()).not.toContain('missing');
  });
});

describe('OverviewTab hint and tooltip copy (A4 audit)', () => {
  beforeEach(() => TestBed.resetTestingModule());


  it('Equity and R distribution hints state the paper, gross, pre-tax basis', () => {
    const { fixture } = render();
    expect(hintText(fixture, 'Equity definition')).toContain('per closed trade, ordered by close date');
    expect(hintText(fixture, 'Equity definition')).toContain("one point per closing day, at the day's last close");
    expect(hintText(fixture, 'Equity definition')).not.toContain('the x-axis is the sequence of trades');
    expect(hintText(fixture, 'Equity definition')).toContain(PERFORMANCE_CAVEAT);
    expect(hintText(fixture, 'R distribution definition')).toContain(PERFORMANCE_CAVEAT);
  });

  it('Outcome hint says its bar covers the whole book, counts legs and ignores the scope', () => {
    const { fixture } = render();
    const text = hintText(fixture, 'Outcome definition');
    expect(text).toContain('whole book');
    expect(text).toContain('each realised leg');
    expect(text).toContain('ignores the scope');
  });

  it('Win rate tile says Analytics counts plans, beside ExpR and N', () => {
    const { fixture } = render();
    const text = hintText(fixture, 'About Win rate');
    expect(text).toContain('counts plans');
    expect(text).toContain('ExpR');
    expect(text).toContain('N is');
    expect(text).toContain(PERFORMANCE_CAVEAT);
  });

  it('By month hint names a percent return, not a unit-toggled result', () => {
    const { fixture } = render();
    const text = hintText(fixture, 'By month definition');
    expect(text).toContain("percent of the balance at the month's start");
    expect(text).not.toContain('Realised result');
    expect(text).toContain(PERFORMANCE_CAVEAT);
  });

  it('By month tooltip reads the return in percent whatever the unit toggle says', async () => {
    const { fixture } = render();   // unit 'r'
    const text = await tooltipText(fixture, 'sb-bar-list li.sb-hit');
    expect(text).toContain('+1.20%');
    expect(text).not.toContain('1.20R');
  });
});

describe('overview.ts breakpoints', () => {
  it('uses only declared breakpoint values in width queries', () => {
    // A media query at 800px puts this file and ViewportService on
    // different scales -- see breakpoints.ts. v95 A7.
    const srcCss = componentCss('app/workspaces/analytics/tabs/overview.ts');
    const allowed = new Set(['639', '1023', '1439', '1919', '640', '1024', '1440', '1920']);
    const widths = [...srcCss.matchAll(/\(\s*(?:max|min)-width:\s*(\d+)px\s*\)/g)].map((m) => m[1]);
    expect(widths.length).toBeGreaterThan(0);
    expect(widths.filter((w) => !allowed.has(w))).toEqual([]);
  });

  it('names the basis of Sharpe and max drawdown in their labels (v194 B8)', () => {
    const { el } = render();
    const labels = [...el.querySelectorAll('sb-stat-tile .label')].map((n) => n.textContent!.trim());
    expect(labels).toContain('Sharpe · annualised, selected range');
    expect(labels).toContain('Max drawdown · cumulative R, selected range');
    expect(labels).not.toContain('Sharpe');
    expect(labels).not.toContain('Max drawdown');
  });

  it('gives both tiles a hint with definition, population, N and the paper caveat', () => {
    const { el } = render();
    for (const label of [ANALYTICS_SHARPE_LABEL, ANALYTICS_DRAWDOWN_LABEL]) {
      const tile = [...el.querySelectorAll('sb-stat-tile')]
        .find((t) => t.querySelector('.label')?.textContent?.trim() === label)!;
      const hint = tile.querySelector('sb-hint')!;
      expect(hint.querySelector('button')!.getAttribute('aria-label')).toBe(`About ${label}`);
      const text = hint.querySelector('[role="tooltip"]')!.textContent!;
      expect(text).toContain('selected range and filters');
      expect(text).toContain('N is the');
      expect(text).toContain('Paper trades (simulated fills)');
      expect(text).toContain('gross of commissions and slippage');
      expect(text).toContain('pre-tax');
      // The definition moved into the hint: no plain hint line repeats it.
      expect(tile.querySelector('div.hint')).toBeNull();
    }
  });

  it('keeps the money equivalent under the max drawdown tile', () => {
    const { el } = render();
    const tile = [...el.querySelectorAll('sb-stat-tile')]
      .find((t) => t.querySelector('.label')?.textContent?.trim() === ANALYTICS_DRAWDOWN_LABEL)!;
    // cum_pnl 70 -> 40: a 30 fall, in the stubbed '$'.
    const secondary = tile.querySelector('.secondary')!.textContent!;
    expect(secondary).toContain('30');
    expect(secondary).toContain('$');
  });
});

/* -- v195 §5.2 -- the performance strip leads with expectancy --------------- */

describe('OverviewTab performance strip (v195 §5.2)', () => {
  beforeEach(() => TestBed.resetTestingModule());


  const tiles = (fixture: ReturnType<typeof render>['fixture']): StatTile[] =>
    fixture.debugElement.queryAll(By.css('sb-stat-tile')).map((d) => d.componentInstance as StatTile);

  it('leads with ExpR, win rate after it, never in the lead slot', () => {
    const { fixture } = render();
    expect(tiles(fixture).map((tile) => tile.label())).toEqual([
      'ExpR', 'Win rate', 'Total R', 'Profit factor', ANALYTICS_DRAWDOWN_LABEL, ANALYTICS_SHARPE_LABEL,
    ]);
  });

  it('shows N on every tile and states the paper, pre-cost, pre-tax basis in each About hint', () => {
    const { fixture } = render();
    for (const tile of tiles(fixture)) {
      expect(tile.sample(), tile.label()).not.toBeNull();
      expect(tile.about(), tile.label()).toContain(PERFORMANCE_CAVEAT);
      expect(tile.about()!.split(PERFORMANCE_CAVEAT), tile.label()).toHaveLength(2);
    }
    expect(tiles(fixture)[0].about()).toBe(ANALYTICS_EXPR_ABOUT);
  });

  it('marks a thin ExpR sample with the small-N cue', () => {
    const { el } = render();
    // The stub's expectancy_n is 34 (adequate); the equity points_n is 2 (thin).
    const total = Array.from(el.querySelectorAll('sb-stat-tile'))
      .find((tile) => tile.querySelector('.label')?.textContent?.trim() === 'Total R')!;
    expect(total.querySelector('.thin')).not.toBeNull();
    const expr = el.querySelector('sb-stat-tile')!;
    expect(expr.querySelector('.thin')).toBeNull();
  });

  it('rules the tiles as one auto-fit stat strip and declares no grid of its own', () => {
    const { el } = render();
    const strip = el.querySelector('sb-stat-strip.kpis')!;
    expect(strip.querySelectorAll('sb-stat-tile')).toHaveLength(6);
    expect(strip.querySelector('.sb-strip-grid')!.classList).not.toContain('sb-strip-fixed');
    const srcCss = componentCss('app/workspaces/analytics/tabs/overview.ts');
    expect(srcCss).not.toBe('');
    expect(srcCss).not.toMatch(/\.kpis\s*\{/);
  });
});

describe('OverviewTab as-of labels (v204)', () => {
  beforeEach(() => TestBed.resetTestingModule());
  const panel = (el: HTMLElement, title: string) =>
    Array.from(el.querySelectorAll('sb-panel')).find((p) => p.querySelector('sb-panel-header')?.getAttribute('title') === title
      || p.textContent?.includes(title))!;

  it('equity and outcome panels show the snapshot age', () => {
    const { el } = render({ performanceMeta: signal(SNAP_META), equityCurveMeta: signal(SNAP_META) });
    expect(el.querySelectorAll('.as-of sb-market-value')).toHaveLength(2);
    expect(el.querySelector('.req-as-of')).toBeNull();
  });

  it('a filtered view shows the request as-of', () => {
    const { el } = render({ performanceMeta: signal(REQ_META), equityCurveMeta: signal(REQ_META) });
    const labels = Array.from(el.querySelectorAll('.req-as-of')).map((e) => e.textContent?.trim());
    expect(labels).toEqual(['as of this request · FX rates as of Oct 28', 'as of this request · FX rates as of Oct 28']);
    expect(el.textContent).toContain('incomplete: 1 position unpriced');
    expect(el.querySelector('.as-of sb-market-value')).toBeNull();
  });

  it('the equity panel carries the P&L basis', () => {
    const { el } = render({ equityCurveMeta: signal(SNAP_META) });
    const basis = el.querySelectorAll('sb-pnl-basis');
    expect(basis).toHaveLength(1);
    expect(basis[0].textContent?.trim()).toBe('pre-tax, before modelled frictions');
    expect(panel(el, 'Equity').contains(basis[0])).toBe(true);
  });

  it('no meta renders no as-of', () => {
    const { el } = render({ performanceMeta: signal(null), equityCurveMeta: signal(null) });
    expect(el.querySelector('.as-of sb-market-value')).toBeNull();
    expect(el.querySelector('.req-as-of')).toBeNull();
    expect(el.querySelector('sb-incomplete-note')).toBeNull();
  });
});

describe('R distribution from /analytics/r-histogram (v255 §2.2)', () => {
  beforeEach(() => TestBed.resetTestingModule());

  const BINS = [
    { lo: null, hi: -2, n: 3 },
    ...Array.from({ length: 12 }, (_, i) => ({ lo: -2 + i * 0.5, hi: -1.5 + i * 0.5, n: i })),
    { lo: 4, hi: null, n: 5 },
  ];
  const payload = (over: Record<string, unknown> = {}) => ({
    bins: BINS, mean_r: 0.21, median_r: -0.1, mean_r_ex_top: 0.17, skipped_n: 0, as_of: '2026-08-02',
    scope: { ledger: 'main' }, n: 782, ...over,
  });
  const EMPTY = payload({ bins: [], n: 0, mean_r: null, median_r: null, mean_r_ex_top: null, as_of: null });
  function panel(over: Record<string, unknown> = {}) {
    const { fixture, el } = render({ rHistogram: signal(payload()), ...over });
    return { fixture, el: el.querySelector<HTMLElement>('.r-panel')! };
  }
  const labels = (el: HTMLElement) => [...el.querySelectorAll('sb-histogram .label')].map((l) => l.textContent);

  it('draws the fourteen bins with signed labels, counts and losses in coral', () => {
    const { el } = panel();
    expect(labels(el)).toHaveLength(14);
    expect([labels(el)[0], labels(el)[5], labels(el)[13]]).toEqual(['< −2R', '0 to +0.5R', '≥ +4R']);
    const counts = [...el.querySelectorAll('sb-histogram .count')].map((c) => c.textContent!.trim());
    expect([counts[0], counts[13]]).toEqual(['n=3', 'n=5']);
    const losses = [...el.querySelectorAll('.fill')].map((f) => f.classList.contains('negative'));
    expect(losses).toEqual([...Array(5).fill(true), ...Array(9).fill(false)]);
  });

  it('marks mean and median, and states N, ledger, basis and the mean without the top trade', () => {
    const { el } = panel();
    expect([...el.querySelectorAll('.marker-label')].map((m) => m.textContent)).toEqual(['mean +0.21R', 'median −0.10R']);
    const caption = el.querySelector('.chart-caption')!.textContent!;
    expect(caption).toContain('mean +0.21R · median −0.10R · N=782 · main ledger · realised, before tax; gross of fees');
    expect(caption).toContain('+0.17R without the top trade');
  });

  it('greys markers and caption below 30 and still draws the bars', () => {
    const { el } = panel({ rHistogram: signal(payload({ n: 12 })) });
    expect(el.querySelector('.chart-caption')!.classList).toContain('thin');
    expect(el.querySelector('.chart-caption')!.textContent).toContain('N=12, too few trades to judge');
    expect(el.querySelectorAll('.marker.muted')).toHaveLength(2);
    expect(labels(el)).toHaveLength(14);
  });

  it('no longer reads the whole-R buckets of the performance payload', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/workspaces/analytics/tabs/overview.ts'), 'utf8');
    expect(src).not.toContain('r_multiples');
    expect(labels(panel({ performance: signal(null) }).el)).toHaveLength(14);
    TestBed.resetTestingModule();
    expect(panel({ rHistogram: signal(EMPTY) }).el.querySelector('sb-histogram')).toBeNull();
  });

  it('renders an empty scope as an answer: no bars, no table button, no error', () => {
    const { el } = panel({ rHistogram: signal(EMPTY) });
    expect(el.querySelector('sb-empty-state')!.textContent).toContain('No closed trades in this scope. Widen the dates or ledger.');
    expect(el.querySelector('sb-histogram, sb-panel-error, button.table')).toBeNull();
  });

  it('shows the figure skeleton while loading', () => {
    const { el } = panel({ rHistogram: signal(null) });
    expect(el.querySelector('sb-async[aria-busy="true"] .shape-figure')).not.toBeNull();
    expect(el.querySelector('sb-empty-state, sb-histogram')).toBeNull();
  });

  it('retries only its own panel, with or without an older answer', () => {
    for (const rHistogram of [signal<unknown>(null), signal<unknown>(payload())]) {
      TestBed.resetTestingModule();
      const reload = vi.fn();
      const { el } = panel({ rHistogram, rHistogramError: signal('boom'), reload });
      expect(el.querySelector('sb-histogram')).toBeNull();
      el.querySelector<HTMLButtonElement>('sb-panel-error .retry')!.click();
      expect(reload.mock.calls).toEqual([['rHistogram']]);
    }
  });

  it('names the chart and carries its numbers in a hidden table', () => {
    const { el } = panel();
    expect(el.querySelector('.r-chart')!.getAttribute('aria-label')).toBe('R distribution, N=782, mean +0.21R, median −0.10R');
    const rows = [...el.querySelectorAll('table.sr-only tbody tr')]
      .map((r) => [...r.children].map((c) => c.textContent!.trim()));
    expect(rows).toHaveLength(14);
    expect([rows[0], rows[13]]).toEqual([['< −2R', '3'], ['≥ +4R', '5']]);
  });

  it('opens the same rows in the visible table', () => {
    const { fixture, el } = panel();
    el.querySelector<HTMLButtonElement>('button.table')!.click();
    fixture.detectChanges();
    expect(el.querySelector('sb-data-table')!.textContent).toContain('−0.5 to 0R');
  });

  it('names the payload ledger', () => {
    const { el } = panel({ rHistogram: signal(payload({ scope: { ledger: 'both' } })) });
    expect(el.querySelector('.chart-caption')!.textContent).toContain('includes weak-ledger trades (unvalidated)');
  });
});

/** The tab's sb-time-series instances in template order: equity, then drawdown. */
function timeSeries(fixture: ComponentFixture<unknown>): TimeSeries[] {
  return fixture.debugElement.queryAll(By.directive(TimeSeries)).map((debug) => debug.componentInstance as TimeSeries);
}

/** The equity header line, whitespace collapsed. */
function equityHead(el: HTMLElement): string {
  return el.querySelector('.equity-head .figures')?.textContent?.replace(/\s+/g, ' ').trim() ?? '';
}

describe('OverviewTab equity and drawdown on sb-time-series (v246 §A3)', () => {
  beforeEach(() => TestBed.resetTestingModule());

  it('draws equity as an area and drawdown as a baseline, never the SVG line chart', () => {
    const { fixture, el } = render();
    const charts = timeSeries(fixture);
    expect(charts.map((chart) => chart.kind())).toEqual(['area', 'baseline']);
    expect(charts.map((chart) => chart.height())).toEqual([200, 120]);
    expect(el.querySelector('sb-line-chart')).toBeNull();
  });

  it('feeds equity in the selected unit and formats its axis to match', () => {
    const cases = [
      { unit: 'r', values: [1, 0.5], format: 'r' },
      { unit: 'pct', values: [0.7, 0.4], format: 'pct' },
      { unit: 'money', values: [70, 40], format: 'price' },
    ] as const;
    for (const { unit, values, format } of cases) {
      TestBed.resetTestingModule();
      const [equity] = timeSeries(render({ unit: signal(unit) }).fixture);
      expect(equity.points(), unit).toEqual([
        { time: '2026-08-01', value: values[0] }, { time: '2026-08-02', value: values[1] },
      ]);
      expect(equity.valueFormat(), unit).toBe(format);
    }
  });

  it('draws drawdown below zero in R whatever the unit, with a plain zero', () => {
    for (const unit of ['r', 'pct', 'money']) {
      TestBed.resetTestingModule();
      const [, drawdown] = timeSeries(render({ unit: signal(unit) }).fixture);
      const values = drawdown.points().map((point) => 'value' in point ? point.value : undefined);
      expect(values, unit).toEqual([0, -0.5]);
      expect(Object.is(values[0], -0), unit).toBe(false);
      expect(drawdown.valueFormat(), unit).toBe('r');
    }
  });

  it('links the two charts through one TimeScaleSync', () => {
    const [equity, drawdown] = timeSeries(render().fixture);
    expect(equity.sync()).toBeInstanceOf(TimeScaleSync);
    expect(drawdown.sync()).toBe(equity.sync());
  });

  it('names each canvas for assistive technology, in the selected unit', () => {
    const [equity, drawdown] = timeSeries(render({ unit: signal('money') }).fixture);
    expect(equity.label()).toBe('Equity curve, N=2, max drawdown −0.5R, cumulative $ per closed trade');
    expect(drawdown.label()).toBe(DRAWDOWN_CHART_LABEL);
  });

  it('heads the panes with drawdown in R, money and percent, the streak, N and ledger (v255 §2.1)', () => {
    const performance = storeStub().performance();
    const { el } = render({ performance: signal({
      ...performance,
      streaks: { current: 1, current_kind: 'loss', best_win_streak: 3, worst_loss_streak: 4 },
    }) });
    // cum_pnl 70 -> 40 and cum_pct 0.7 -> 0.4: one fall, three bases.
    expect(equityHead(el)).toBe(
      `max DD −0.5R (${amount(30, '$', 0)} · 0.3%) · longest losing streak 4 · N=2, too few trades to judge · main ledger`);
    expect(el.querySelector('.pane-facts')).toBeNull();
    expect(el.querySelector('.pane-label')!.textContent).toBe('Drawdown');
  });

  it.each([
    { label: 'one close', cumulative: [-30] },
    { label: 'two closes', cumulative: [-10, -30] },
  ])('measures drawdown from the start of the range with $label', ({ cumulative }) => {
    const points = cumulative.map((cum_pnl, i) => ({
      date: `2026-08-0${i + 1}`, cum_r: cum_pnl / 30, drawdown_r: -cum_pnl / 30, cum_pnl, cum_pct: cum_pnl / 100,
    }));
    const { el, fixture } = render({ equityCurve: signal({
      points, points_n: points.length, as_of: points.at(-1)!.date, scope: {}, n: points.length,
    }) });
    expect(equityHead(el)).toContain(`max DD −1.0R (${amount(30, '$', 0)} · 0.3%)`);
    const tile = fixture.componentInstance.kpiTiles().find((item) => item.label === ANALYTICS_DRAWDOWN_LABEL);
    expect(tile?.money).toBe(money(-30, '$'));
  });

  it('shows a dash for a streak the payload does not carry, and a plain zero drawdown', () => {
    const { el } = render({ equityCurve: signal({
      points: [{ date: '2026-08-01', cum_r: 1, drawdown_r: 0, cum_pnl: 70, cum_pct: 0.7 },
               { date: '2026-08-02', cum_r: 2, drawdown_r: 0, cum_pnl: 90, cum_pct: 0.9 }],
      points_n: 2, as_of: '2026-08-02', scope: {}, n: 2,
    }) });
    expect(equityHead(el)).toBe(
      'max DD 0.0R (0 $ · 0.0%) · longest losing streak — · N=2, too few trades to judge · main ledger');
    expect(equityHead(el)).not.toContain('−');
  });

  it('keeps the empty state and draws no chart when the scope has no closed trades', () => {
    const { fixture, el } = render({ equityCurve: signal({ points: [], points_n: 0, as_of: null, scope: {}, n: 0 }) });
    expect(timeSeries(fixture)).toHaveLength(0);
    expect(el.textContent).toContain('No closed trades in this scope. Widen the dates or ledger.');
    expect(el.querySelector('.equity-head')).toBeNull();
  });

  const curve = (points_n: number, ledger: string) => signal({
    ...storeStub().equityCurve(), points_n, scope: { ledger },
  });

  it('greys the judgement below 30 trades and still draws both panes', () => {
    const thin = render({ equityCurve: curve(29, 'main') });
    expect(thin.el.querySelector('.equity-head')!.classList).toContain('thin');
    expect(timeSeries(thin.fixture)).toHaveLength(2);
    TestBed.resetTestingModule();
    expect(render({ equityCurve: curve(30, 'main') }).el.querySelector('.equity-head')!.classList).not.toContain('thin');
  });

  it('names the payload ledger and flags weak trades only when they are in it', () => {
    const both = render({ equityCurve: curve(40, 'both') }).el;
    expect(both.querySelector('.equity-head .weak-note')!.textContent).toContain('includes weak-ledger trades (unvalidated)');
    expect(equityHead(both)).toContain('main + weak ledgers');
    TestBed.resetTestingModule();
    expect(render({ equityCurve: curve(40, 'main') }).el.querySelector('.equity-head .weak-note')).toBeNull();
  });

  it('binds no halo on either chart (v277 §2.6)', () => {
    expect(readFileSync(join(process.cwd(), 'src/app/workspaces/analytics/tabs/overview.ts'), 'utf8')).not.toContain('haloLast');
    expect(timeSeries(render().fixture)).toHaveLength(2);
  });

  it('shows the figure skeleton, not the empty text, before the first answer', () => {
    const { fixture, el } = render({ equityCurve: signal(null) });
    expect(el.querySelector('.equity-panel sb-async[aria-busy="true"] .shape-figure')).not.toBeNull();
    expect(timeSeries(fixture)).toHaveLength(0);
    expect(el.querySelector('.equity-panel sb-empty-state')).toBeNull();
  });

  it('retries the equity curve from its error, with or without an older answer', () => {
    for (const equityCurve of [signal(null), curve(40, 'main')]) {
      TestBed.resetTestingModule();
      const reload = vi.fn();
      const { fixture, el } = render({ equityCurve, equityCurveError: signal('boom'), reload });
      expect(timeSeries(fixture)).toHaveLength(0);
      el.querySelector<HTMLButtonElement>('.equity-panel sb-panel-error .retry')!.click();
      expect(reload).toHaveBeenCalledWith('equityCurve');
    }
  });

  it('explains in the hint why R, money and percent differ (Handoff 8)', () => {
    const text = hintText(render().fixture, 'Equity definition');
    expect(text).toContain('about 2% of the balance');
    expect(text).toContain('balance at the start of the range');
    expect(text.split(PERFORMANCE_CAVEAT)).toHaveLength(2);
  });
});

describe('OverviewTab equity fullscreen (v255 §4, Handoff 5)', () => {
  let back: ReturnType<typeof vi.spyOn>;
  beforeEach(() => {
    TestBed.resetTestingModule();
    back = vi.spyOn(window.history, 'back').mockImplementation(() => undefined);
  });
  afterEach(() => back.mockRestore());

  const toolbars = (fixture: ComponentFixture<unknown>) =>
    fixture.debugElement.queryAll(By.directive(ChartToolbar)).map((d) => d.componentInstance as ChartToolbar);
  const dialog = (el: HTMLElement) => el.querySelector('.equity-panel sb-chart-fullscreen dialog') as HTMLDialogElement;
  function opened(over: Record<string, unknown> = {}) {
    const { fixture, el } = render(over);
    toolbars(fixture)[0].fullscreen.emit();
    fixture.detectChanges();
    return { fixture, el };
  }

  it('has a toolbar with fullscreen only: no ranges, no layers', () => {
    const { el, fixture } = render();
    const buttons = el.querySelectorAll('.equity-bar sb-chart-toolbar button');
    expect([...buttons].map((b) => b.getAttribute('aria-label'))).toEqual(['Fullscreen']);
    expect(toolbars(fixture)[0].chartKey()).toBeNull();
    expect(timeSeries(fixture)).toHaveLength(2);
  });

  it('opens a second pair with its own sync; the page pair is not rebuilt and nothing refetches', () => {
    const reload = vi.fn();
    const { fixture, el } = render({ reload });
    const page = timeSeries(fixture);
    const canvases = page.map((c) => (c as unknown as { chart: unknown }).chart);
    toolbars(fixture)[0].fullscreen.emit();
    fixture.detectChanges();
    expect(dialog(el).open).toBe(true);
    const all = timeSeries(fixture);
    expect(all).toHaveLength(4);
    expect(all.slice(0, 2)).toEqual(page);
    expect(page.map((c) => (c as unknown as { chart: unknown }).chart)).toEqual(canvases);
    const [, , equity, drawdown] = all;
    expect([equity.kind(), drawdown.kind()]).toEqual(['area', 'baseline']);
    expect(equity.sync()).toBe(drawdown.sync());
    expect(equity.sync()).not.toBe(page[0].sync());
    expect([equity.points(), drawdown.points()]).toEqual([page[0].points(), page[1].points()]);
    expect(reload).not.toHaveBeenCalled();
  });

  it('keeps the page labels, so the copies reuse the spent draw key (Handoff 10)', () => {
    const labels = timeSeries(opened().fixture).map((c) => c.label());
    expect(labels.slice(2)).toEqual(labels.slice(0, 2));
    expect(labels.map((l) => l.split(',')[0])[0]).toBe('Equity curve');
  });

  it('repeats the header in the sheet and follows the window height', () => {
    const { fixture, el } = opened();
    expect(dialog(el).querySelector('.fs-pair .figures')!.textContent).toBe(el.querySelector('.equity-head .figures')!.textContent);
    const height = window.innerHeight;
    try {
      Object.defineProperty(window, 'innerHeight', { value: 1020, configurable: true, writable: true });
      window.dispatchEvent(new Event('resize'));
      fixture.detectChanges();
      expect(timeSeries(fixture).slice(2).map((c) => c.height())).toEqual([520, 280]);
      expect(timeSeries(fixture).slice(0, 2).map((c) => c.height())).toEqual([200, 120]);
    } finally {
      Object.defineProperty(window, 'innerHeight', { value: height, configurable: true, writable: true });
    }
  });

  it('closes from its own ⤢ and from Back, leaving the page pair', () => {
    const { fixture, el } = opened();
    const page = timeSeries(fixture).slice(0, 2);
    toolbars(fixture)[1].fullscreen.emit();
    fixture.detectChanges();
    expect([dialog(el).open, timeSeries(fixture).length]).toEqual([false, 2]);
    back.mockClear();
    toolbars(fixture)[0].fullscreen.emit();
    fixture.detectChanges();
    window.dispatchEvent(new PopStateEvent('popstate', { state: null }));
    fixture.detectChanges();
    expect(dialog(el).open).toBe(false);
    expect(back).not.toHaveBeenCalled();
    expect(timeSeries(fixture)).toEqual(page);
  });

  it('survives a refetch error while open, and says so when the points vanish', () => {
    const equityCurve = signal<unknown>(storeStub().equityCurve());
    const equityCurveError = signal<string | null>(null);
    const { fixture, el } = opened({ equityCurve, equityCurveError });
    equityCurveError.set('boom');
    fixture.detectChanges();
    expect(dialog(el).open).toBe(true);
    expect(timeSeries(fixture)).toHaveLength(2);
    equityCurve.set({ points: [], points_n: 0, as_of: null, scope: {}, n: 0 });
    fixture.detectChanges();
    expect(dialog(el).textContent).toContain('No closed trades in this scope');
  });

  it('offers no toolbar while loading, failed or empty', () => {
    const states: Record<string, unknown>[] = [
      { equityCurve: signal(null) },
      { equityCurve: signal(null), equityCurveError: signal('boom') },
      { equityCurve: signal({ points: [], points_n: 0, as_of: null, scope: {}, n: 0 }) },
    ];
    for (const state of states) {
      TestBed.resetTestingModule();
      expect(toolbars(render(state).fixture)).toHaveLength(0);
    }
  });

  it('scrolls the pair inside the sheet, never the page', () => {
    const css = componentCss('app/workspaces/analytics/tabs/overview.ts');
    expect(ruleBody(css, '.fs-pair')).toMatch(/min-height: 0;[\s\S]*overflow: hidden auto;/);
  });
});

describe('OverviewTab daily R (v255 §2.3)', () => {
  beforeEach(() => TestBed.resetTestingModule());

  const DAYS = [
    { date: '2026-11-18', r: -1, n: 1, trades: [{ trade_id: 'a', ticker: 'AAPL', strategy: 'RSI', r: -1 }] },
    { date: '2026-11-20', r: 2.4, n: 3, trades: [] },
  ];
  const payload = (over: Record<string, unknown> = {}) =>
    ({ days: DAYS, closing_days: 2, skipped_n: 0, as_of: '2026-11-20', scope: { ledger: 'main' }, n: 40, ...over });
  const EMPTY = payload({ days: [], closing_days: 0, as_of: null, n: 0 });
  function panel(over: Record<string, unknown> = {}) {
    const { fixture, el } = render({ dailyR: signal(payload()), ...over });
    return { fixture, el: el.querySelector<HTMLElement>('.daily-panel')! };
  }

  it('draws the heatmap across both columns with its review caption', () => {
    const { el } = panel();
    expect(el.classList).toContain('wide');
    expect([...el.querySelectorAll('button.day')].map((b) => b.getAttribute('aria-label')))
      .toEqual(['Wed 18 Nov, −1.0R, 1 trade', 'Fri 20 Nov, +2.4R, 3 trades']);
    expect(el.textContent).toContain(
      'Realised R by close day. Open trades are not included; a close day is not the day the trade was taken.');
    expect(el.textContent!.toLowerCase()).not.toContain('streak');
  });

  it('states N, ledger, basis and the last close above the grid', () => {
    expect(panel().el.querySelector('.chart-caption')!.textContent).toContain(
      'N=40 · main ledger · realised, before tax; gross of fees · as of 20 Nov');
  });

  it('passes closing_days through, so the fixed scale holds below 20 of them', () => {
    expect(panel().el.querySelector('.legend')!.textContent).toContain('colour capped at ±3R (fixed scale)');
  });

  it('greys the caption below 30 trades, keeps the cells, and flags the weak ledger', () => {
    const { el } = panel({ dailyR: signal(payload({ n: 12, scope: { ledger: 'weak' } })) });
    expect(el.querySelector('.chart-caption')!.classList).toContain('thin');
    expect(el.querySelector('.chart-caption')!.textContent).toContain('N=12, too few trades to judge · weak ledger');
    expect(el.querySelector('.chart-caption')!.textContent).toContain('includes weak-ledger trades (unvalidated)');
    expect(el.querySelectorAll('button.day')).toHaveLength(2);
  });

  it('names the grid with its one-line summary', () => {
    expect(panel().el.querySelector('.weeks')!.getAttribute('aria-label')).toBe('Daily R, N=40, 2 close days, main ledger');
  });

  it('renders an empty scope as an answer', () => {
    const { el } = panel({ dailyR: signal(EMPTY) });
    expect(el.querySelector('sb-empty-state')!.textContent).toContain('No closed trades in this scope. Widen the dates or ledger.');
    expect(el.querySelector('sb-daily-r-heatmap, sb-panel-error, .chart-caption')).toBeNull();
  });

  it('keeps weekend-only closes out of the empty state', () => {
    const { el } = panel({ dailyR: signal(payload({ days: [{ ...DAYS[0], date: '2026-11-21' }], closing_days: 1, n: 1 })) });
    expect(el.querySelector('sb-empty-state')).toBeNull();
    expect(el.querySelector('.legend')!.textContent).toContain('1 weekend close day not drawn');
  });

  it('shows the figure skeleton while loading', () => {
    const { el } = panel({ dailyR: signal(null) });
    expect(el.querySelector('sb-async[aria-busy="true"] .shape-figure')).not.toBeNull();
    expect(el.querySelector('sb-empty-state, sb-daily-r-heatmap')).toBeNull();
  });

  it('retries only its own panel, with or without an older answer', () => {
    for (const dailyR of [signal<unknown>(null), signal<unknown>(payload())]) {
      TestBed.resetTestingModule();
      const reload = vi.fn();
      const { el } = panel({ dailyR, dailyRError: signal('boom'), reload });
      expect(el.querySelector('sb-daily-r-heatmap')).toBeNull();
      el.querySelector<HTMLButtonElement>('sb-panel-error .retry')!.click();
      expect(reload.mock.calls).toEqual([['dailyR']]);
    }
  });

  const dayDialog = (el: HTMLElement) => el.querySelector('sb-daily-r-day-panel dialog') as HTMLDialogElement;
  function openDay(over: Record<string, unknown> = {}) {
    TestBed.configureTestingModule({ providers: [provideMotion(false)] }); // the drawer closes at once
    const { fixture, el } = panel(over);
    const button = el.querySelector<HTMLButtonElement>('button.day')!;
    button.focus();
    button.click();
    fixture.detectChanges();
    return { fixture, el, button };
  }

  it('opens the panel of the activated day, and only then', () => {
    expect(dayDialog(panel().el).open).toBe(false);
    TestBed.resetTestingModule();
    const { el } = openDay();
    expect(dayDialog(el).open).toBe(true);
    expect(dayDialog(el).querySelector('h2')!.textContent!.trim()).toBe('Wed 18 Nov');
    expect(dayDialog(el).querySelectorAll('ul.trades > li')).toHaveLength(1);
  });

  it('closes from the button and from Escape, and gives the focus back to that day', () => {
    const ways = [
      (d: HTMLDialogElement) => d.querySelector<HTMLButtonElement>('button.close')!.click(),
      (d: HTMLDialogElement) => d.dispatchEvent(new Event('cancel', { cancelable: true })),
    ];
    for (const close of ways) {
      TestBed.resetTestingModule();
      const { fixture, el, button } = openDay();
      close(dayDialog(el));
      fixture.detectChanges();
      expect(dayDialog(el).open).toBe(false);
      expect(document.activeElement).toBe(button);
    }
  });

  it('updates an open panel when the scope keeps its day', () => {
    const dailyR = signal<unknown>(payload());
    const { fixture, el } = openDay({ dailyR });
    const first = DAYS[0].trades[0];
    dailyR.set(payload({ days: [{ ...DAYS[0], r: -3, n: 2, trades: [first, first] }, DAYS[1]] }));
    fixture.detectChanges();
    expect(dayDialog(el).open).toBe(true);
    expect(dayDialog(el).textContent).toContain('−3.0R');
    expect(dayDialog(el).querySelectorAll('ul.trades > li')).toHaveLength(2);
  });

  it('closes when the scope drops its day, focuses the tab stop, and stays closed when the day returns', () => {
    const dailyR = signal<unknown>(payload());
    const { fixture, el } = openDay({ dailyR });
    dailyR.set(payload({ days: [DAYS[1]] }));
    fixture.detectChanges();
    expect(dayDialog(el).open).toBe(false);
    expect(document.activeElement).toBe(el.querySelector('button.day[tabindex="0"]'));
    dailyR.set(payload());
    fixture.detectChanges();
    expect(dayDialog(el).open).toBe(false);
  });

  it('closes for good on an error, an empty scope and a lost payload', () => {
    for (const lose of ['error', 'empty', 'null'] as const) {
      TestBed.resetTestingModule();
      const dailyR = signal<unknown>(payload());
      const dailyRError = signal<string | null>(null);
      const { fixture, el } = openDay({ dailyR, dailyRError });
      if (lose === 'error') dailyRError.set('boom');
      else dailyR.set(lose === 'empty' ? EMPTY : null);
      fixture.detectChanges();
      expect(dayDialog(el).open, lose).toBe(false);
      dailyRError.set(null);
      dailyR.set(payload());
      fixture.detectChanges();
      expect(dayDialog(el).open, lose).toBe(false);
    }
  });

  it('opens again on the same day after a close', () => {
    const { fixture, el, button } = openDay();
    dayDialog(el).close();
    fixture.detectChanges();
    button.click();
    fixture.detectChanges();
    expect(dayDialog(el).open).toBe(true);
  });
});

describe('OverviewTab equity bar (v277)', () => {
  it('never shrinks the fullscreen toolbar out of its panel', () => {
    const css = componentCss('app/workspaces/analytics/tabs/overview.ts');
    expect(ruleBody(css, '.equity-bar sb-chart-toolbar')).toBe('flex: none;');
  });
});
