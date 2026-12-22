import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Provider, computed, provideZonelessChangeDetection, signal } from '@angular/core';
import { provideRouter } from '@angular/router';
import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  authInterceptor,
  errorInterceptor,
  loadingInterceptor,
} from '../../api/interceptors';
import {
  DomainAvailability, MarketStatus, RiskAvailability, Risk as RiskData, RiskMetrics, SnapshotUpdate,
} from '../../api/models';
import { LiveValuesStore } from '../../stores/live-values.store';
import {
  EXPOSURE_HINT, Risk, UNROUNDED_TOTALS_NOTE, drawdownFxNote, exactRiskText, knownRiskTotal, reconciles, unmappedNote,
  RISK_DRAWDOWN_LABEL, RISK_SHARPE_LABEL, RISK_KPI_ABOUT, largestCluster, topSectorOf,
  brakeDetailText, brakeStateText, extEntriesNote, issueHeatNote,
} from './risk';
import { By } from '@angular/platform-browser';

import { RouteTitleService } from '../../routing/route-title.service';
import { ConfirmDialog } from '../../ui/confirm-dialog';
import { confirmTwoStep } from '../../ui/testing/confirm';
import { KillswitchChip } from '../../shell/killswitch-chip';
import { StatTile } from '../../ui/stat-tile';

import { ConnectionStore } from '../../stores/connection.store';
import { RiskStore } from '../../stores/risk.store';
import { ViewportService } from '../../ui/breakpoints';
import { componentCss } from '../../ui/testing/component-css';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { compactKeys, drawerKeys, openRowDrawer, phoneViewport } from '../../ui/data-table/testing/reachability';

import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { Role } from '../../api/models';
import { SessionStore } from '../../stores/session.store';
import { describeFirstLoadStatesContract } from '../../../testing/first-load-states.contract';
import { describeRowMotionContract } from '../../../testing/row-motion.contract';

let role: Role = 'admin';
beforeEach(() => { role = 'admin'; });
function signInAs(as: Role): void {
  patchState(unprotected(TestBed.inject(SessionStore)), {
    status: 'authenticated', username: as === 'admin' ? 'admin' : 'viewer1', role: as,
  });
}

/* v85 D37: every metric a {value, n} pair -- a fixture with real, distinct
 * sample sizes across the distributional (n=118) and trade (n=782) families,
 * matching the shape GET /risk (R8-03) actually serves. */
const DEFAULT_METRICS: RiskMetrics = {
  var_95: { value: 0.031, n: 118 },
  expected_shortfall_95: { value: 0.047, n: 118 },
  annualised_vol: { value: 0.148, n: 118 },
  beta_spy: { value: 1.12, n: 118 },
  sharpe_r: { value: 0.96, n: 782 },
  max_drawdown_r: { value: 8.4, n: 782 },
  as_of: '2026-09-10',
  benchmark_symbol: 'SPY',
};

const OK: DomainAvailability = { state: 'ok', checked_at: '2026-10-28T12:00:00Z', reason: null };
const AVAILABILITY: RiskAvailability = {
  positions: OK, heat: OK, sector_heat: OK, clusters: OK, throttle: OK, killswitch: OK,
};

function payload(overrides: Partial<RiskData> = {}): RiskData {
  return {
    heat: { open_pct: 3, cap_pct: 20 },
    positions: [],
    sector_heat: [],
    clusters: [],
    throttle: { multiplier: 1, paused: false },
    killswitch: { on: false, reason: null, at: null, availability: OK },
    availability: AVAILABILITY,
    scan_health: { latest_s: 1.2, slowdown: false },
    metrics: DEFAULT_METRICS,
    correlation: { labels: [], values: [] },
    ...overrides,
  } as RiskData;
}

function fakeLive(snaps = signal<Record<string, SnapshotUpdate>>({})) {
  const live = {
    snaps,
    status: signal<MarketStatus | null>({ session: 'regular', last_close_at: '2026-10-28T20:00:00Z',
      stale_price_s: 120, stale_snapshot_s: 600, heartbeat: { beat_at: null, cadence_s: 30, stalled: false } }),
    snapshot: (k: string) => computed(() => snaps()[k] ?? null),
    quote: () => signal(null),
    requestRefresh: vi.fn(),
  };
  return { live, provider: { provide: LiveValuesStore, useValue: live } };
}

const SNAP: Partial<RiskData> = {
  market_meta: { as_of: '2026-10-29', refreshing: false, stale_count: 0, missing_count: 0, incomplete: false,
    computed_at: '2026-10-29T14:00:00Z', stale_inputs: false, source: 'snapshot', error: null },
  computed_at: '2026-10-29T14:00:00Z',
  bars_meta: { per_symbol: { AAPL: '2026-10-28' }, oldest: '2026-10-28', newest: '2026-10-28', stale_inputs: false, missing: [] },
  fx_meta: { as_of: '2026-10-29', missing: [] },
  lower_bound: [],
  account: { balance: 10_000, currency: 'USD' },
};

function seed(extra: Provider[] = []): { fixture: ComponentFixture<Risk>; backend: HttpTestingController } {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideRouter([]),
      provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
      provideHttpClientTesting(),
      fakeLive().provider, RiskStore, ...extra,
    ],
  });
  signInAs(role);
  const fixture = TestBed.createComponent(Risk);
  TestBed.inject(RiskStore).load();
  const backend = TestBed.inject(HttpTestingController);
  return { fixture, backend };
}

describeFirstLoadStatesContract('Risk', () => {
  const { fixture, backend } = seed();
  return {
    fixture,
    failFirstLoad: async () => {
      backend
        .expectOne('/api/v1/risk')
        .flush({ error: { code: 'unavailable', message: 'nope' } }, { status: 503, statusText: 'x' });
      await fixture.whenStable();
    },
  };
});

describe('Risk states', () => {
  it('shows the measured-zero empty state, not a spinner, when there are no open positions', async () => {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    backend.expectOne('/api/v1/risk').flush(payload({ positions: [] }));
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('No open risk');
    expect(el.querySelector('.skeleton')).toBeNull();
  });

  it('keeps the killswitch usable at zero open risk', async () => {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    backend.expectOne('/api/v1/risk').flush(payload({ positions: [] }));
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    const button = [...el.querySelectorAll('button')].find((b) =>
      b.textContent?.includes('Engage killswitch'),
    );
    expect(button).toBeTruthy();
    expect(button?.disabled).toBe(false);
  });
});

/* -- v85 R8-04 -- the six risk metric tiles -- */

async function renderWithMetrics(
  metricsOverrides: Partial<RiskMetrics> = {},
): Promise<ComponentFixture<Risk>> {
  const { fixture, backend } = seed();
  fixture.detectChanges();
  backend.expectOne('/api/v1/risk').flush(payload({
    // Risk metrics has its own always-on sb-async now (empty hardcoded
    // false) -- it no longer needs an open position to render, but keeping
    // one here is harmless and these tests aren't about that boundary.
    positions: [{
      trade_id: 't1', ticker: 'AAPL', strategy: 'VWAP',
      shares: 10, entry: 100, stop_loss: 95, risk_pct: 3,
    }],
    metrics: { ...DEFAULT_METRICS, ...metricsOverrides },
  }));
  await fixture.whenStable();
  fixture.detectChanges();
  return fixture;
}

function tileHost(fixture: ComponentFixture<Risk>, label: string): HTMLElement {
  const hosts = [...(fixture.nativeElement as HTMLElement).querySelectorAll('.metrics sb-stat-tile')] as HTMLElement[];
  const found = hosts.find((h) => h.querySelector('.label')?.textContent?.trim() === label);
  if (!found) throw new Error(`no tile labelled "${label}"`);
  // sb-stat-tile puts .thin/.value/.sample on its own inner .tile div, not
  // the host element -- callers want that div, not the custom element.
  return found.querySelector('.tile') as HTMLElement;
}

function tileLabels(fixture: ComponentFixture<Risk>): string[] {
  return [...(fixture.nativeElement as HTMLElement).querySelectorAll('.metrics sb-stat-tile .label')]
    .map((el) => el.textContent!.trim());
}

describe('Risk metric tiles', () => {
  it('renders the six metrics as stat tiles', async () => {
    const fixture = await renderWithMetrics();
    expect(tileLabels(fixture)).toEqual([
      'VaR 95%', 'Expected shortfall', 'Annualised vol', 'Beta vs SPY',
      RISK_SHARPE_LABEL, RISK_DRAWDOWN_LABEL,
    ]);
  });

  it('renders each metric with the sample it was computed from', async () => {
    const fixture = await renderWithMetrics({ beta_spy: { value: 1.12, n: 118 } });
    expect(tileHost(fixture, 'Beta vs SPY').querySelector('.sample')!.textContent).toContain('N=118');
  });

  it('de-emphasises a metric computed from a thin sample', async () => {
    const fixture = await renderWithMetrics({ sharpe_r: { value: 0.96, n: 7 } });
    expect(tileHost(fixture, RISK_SHARPE_LABEL).classList).toContain('thin');
  });

  it('renders an uncomputable metric as no-value, never as zero', async () => {
    const fixture = await renderWithMetrics({ var_95: { value: null, n: 3 } });
    expect(tileHost(fixture, 'VaR 95%').querySelector('.value')!.textContent!.trim()).toBe('—');
  });

  it('names the basis of Sharpe and max drawdown so neither reads as the Analytics figure', async () => {
    const fixture = await renderWithMetrics();
    const labels = tileLabels(fixture);
    expect(labels).toContain('Sharpe · per-trade R, all closed');
    expect(labels).toContain('Max drawdown · cumulative R, all closed');
    expect(labels).not.toContain('Sharpe (R)');
    expect(labels).not.toContain('Max drawdown (R)');
  });

  it('labels the beta tile with the actual configured benchmark, not a hardcoded SPY', async () => {
    const fixture = await renderWithMetrics({ benchmark_symbol: 'QQQ' });
    expect(tileLabels(fixture)).toContain('Beta vs QQQ');
    expect(tileLabels(fixture)).not.toContain('Beta vs SPY');
  });

  it('does not reuse one sample size across both metric families', async () => {
    const fixture = await renderWithMetrics({
      var_95: { value: 0.03, n: 118 }, sharpe_r: { value: 0.9, n: 782 },
    });
    expect(tileHost(fixture, 'VaR 95%').querySelector('.sample')!.textContent).toContain('118');
    expect(tileHost(fixture, RISK_SHARPE_LABEL).querySelector('.sample')!.textContent).toContain('782');
  });

  it('still shows the six metrics when the book is flat', async () => {
    // Regression: these six are computed from the daily-return/closed-trade
    // series, not from currently open positions, so they used to share the
    // position-count-gated sb-async below and vanish along with Portfolio
    // heat/Exposure/Correlation the moment positions.length was 0 --
    // reported back as "Risk metrics shows nothing".
    const { fixture, backend } = seed();
    fixture.detectChanges();
    backend.expectOne('/api/v1/risk').flush(payload({
      positions: [],
      metrics: DEFAULT_METRICS,
    }));
    await fixture.whenStable();
    fixture.detectChanges();
    expect(tileLabels(fixture)).toEqual([
      'VaR 95%', 'Expected shortfall', 'Annualised vol', 'Beta vs SPY',
      RISK_SHARPE_LABEL, RISK_DRAWDOWN_LABEL,
    ]);
  });
});

describe('Risk metric tiles in a stat strip (v186 D3)', () => {
  const src = readFileSync(join(process.cwd(), 'src/app/workspaces/risk/risk.ts'), 'utf8');
  const srcCss = componentCss('app/workspaces/risk/risk.ts');

  it('rules the six tiles with one stat strip, auto-fit at 140px', async () => {
    const fixture = await renderWithMetrics();
    const el = fixture.nativeElement as HTMLElement;
    const strip = el.querySelector<HTMLElement>('sb-stat-strip.metric-grid');
    expect(strip).not.toBeNull();
    expect(strip!.querySelectorAll('sb-stat-tile')).toHaveLength(6);
    expect(el.querySelectorAll('.metrics sb-stat-tile')).toHaveLength(6);
    // No cols: the default auto-fit column rule, not the fixed-count one.
    expect(strip!.style.getPropertyValue('--strip-cols')).toBe('');
    expect(strip!.querySelector('.sb-strip-grid')!.classList).not.toContain('sb-strip-fixed');
  });

  it('keeps the thin-sample cues inside the strip', async () => {
    const fixture = await renderWithMetrics({ sharpe_r: { value: 0.96, n: 7 } });
    const tile = tileHost(fixture, RISK_SHARPE_LABEL);
    expect(tile.closest('sb-stat-strip')).not.toBeNull();
    expect(tile.classList).toContain('thin');
    expect(tile.querySelector('.flag')!.textContent).toContain('thin sample');
  });

  it('declares no metric grid of its own', () => {
    expect(srcCss).not.toBe('');
    expect(srcCss).not.toMatch(/\.metric-grid\s*\{/);
    expect(src).toMatch(/<sb-stat-strip class="metric-grid">/);
  });
});

/* -- v85 R8-05 -- the heat gauge, the risk budget, and the correlation matrix -- */

async function render(overrides: Partial<RiskData> = {}, extra: Provider[] = []): Promise<ComponentFixture<Risk>> {
  const { fixture, backend } = seed(extra);
  fixture.detectChanges();
  backend.expectOne('/api/v1/risk').flush(payload({
    // Non-empty by default, or asyncInputs' isEmpty (positions.length === 0)
    // hides this whole panel set behind the "No open risk" empty state --
    // correct behaviour, but not what these tests are about.
    positions: [{
      trade_id: 't1', ticker: 'AAPL', strategy: 'VWAP',
      shares: 10, entry: 100, stop_loss: 95, risk_pct: 3,
    }],
    ...overrides,
  }));
  await fixture.whenStable();
  fixture.detectChanges();
  return fixture;
}

/* -- v189 B4: risk of loss beside enforced heat, never instead of it -------- */

describe('Risk of loss beside enforced heat (v189 B4)', () => {
  const rows = [
    { trade_id: 't1', ticker: 'AAPL', strategy: 'VWAP', shares: 10, entry: 100, stop_loss: 95,
      risk_pct: 3, risk_of_loss_amount: 50, risk_of_loss_pct: 0.5 },
    { trade_id: 't2', ticker: 'MSFT', strategy: 'RSI', shares: 50, entry: 100, stop_loss: 106.67,
      risk_pct: 2.5, risk_of_loss_amount: 0, risk_of_loss_pct: 0 },          // the golden runner at its floor
    { trade_id: 't3', ticker: 'NVDA', strategy: 'RSI', shares: 20, entry: 50, stop_loss: 48,
      risk_pct: 0.4, risk_of_loss_amount: null, risk_of_loss_pct: null },    // a PENDING placeholder
  ];
  const heat = { open_pct: 5.9, cap_pct: 6, utilisation_pct: 98 };
  const el = async () => (await render({ positions: rows, heat })).nativeElement as HTMLElement;

  it('labels the gauge figure as the enforced heat and keeps it on open_pct', async () => {
    const page = await el();
    const figure = page.querySelector('.heat')!;
    expect(figure.textContent).toContain('Heat (enforced)');
    expect(figure.textContent).toContain('5.90%');
  });

  it('shows the risk of loss to the stop as its own figure, summed over the rows that have one', async () => {
    const line = (await el()).querySelector('[data-testid="risk-of-loss"]')!;
    expect(line.closest('sb-panel')!.getAttribute('heading')).toBe('Portfolio heat');
    expect(line.textContent).toContain('Risk of loss (to stop)');
    expect(line.textContent).toContain('50');
    expect(line.textContent).toContain('0.50%');
    expect(line.querySelector('[role="meter"]')).toBeNull();               // never a gauge against the cap
  });

  it('says both figures assume a fill at the stop', async () => {
    expect((await el()).querySelector('[data-testid="stop-fill-hint"]')!.textContent)
      .toContain('assume a fill at the stop; a gap through it loses more');
  });

  it('adds a Risk of loss column whose footer sums the rows, beside the Risk % that sums to heat', async () => {
    // sb-data-table puts no data-col on desktop th/td: read header and footer cells by index.
    const table = (await el()).querySelector('sb-data-table')!;
    const headers = [...table.querySelectorAll('thead th')].map((th) => th.textContent!.trim());
    const footer = [...table.querySelectorAll('tfoot td')].map((td) => td.textContent!.trim());
    const at = (label: string) => footer[headers.findIndex((h) => h.startsWith(label))];
    expect(headers.some((h) => h.startsWith('Risk of loss'))).toBe(true);
    expect(at('Risk of loss')).toBe('50.00');
    expect(at('Risk %')).toBe('5.90%');
  });

  it('reads no figure as no figure, not zero', async () => {
    const fixture = await render({ positions: [rows[2]], heat });
    const line = (fixture.nativeElement as HTMLElement).querySelector('[data-testid="risk-of-loss"]')!;
    expect(line.textContent).toContain('—');
  });
});

describe('Risk gauge, budget and correlation matrix', () => {
  it('reports heat once without a gauge', async () => {
    const el = (await render({ heat: { open_pct: 3.1, cap_pct: 6, utilisation_pct: 52 } }))
      .nativeElement as HTMLElement;
    expect(el.querySelector('sb-gauge')).toBeNull();
    expect(el.querySelector('.heat-note')!.textContent).toContain('52% of the risk budget is used');
  });

  it.each([[52, false], [98, true]])('heat at %i percent of the cap: heat-note warning glyph %s', async (utilisation, shown) => {
    const el = (await render({ heat: { open_pct: 3.1, cap_pct: 6, utilisation_pct: utilisation } }))
      .nativeElement as HTMLElement;
    expect(el.querySelector('.heat-note sb-icon.glyph') !== null).toBe(shown);
  });

  it('shows a utilisation past the cap truthfully', async () => {
    const el = (await render({ heat: { open_pct: 7.8, cap_pct: 6, utilisation_pct: 130 } }))
      .nativeElement as HTMLElement;
    expect(el.querySelector('.heat-note')!.textContent).toContain('130% of the cap');
  });

  const gapText = (fixture: ComponentFixture<Risk>) =>
    (fixture.nativeElement as HTMLElement).querySelector('[data-testid="gap-risk"]')!.textContent ?? '';

  it('shows the summed short gap risk inside the heat panel', async () => {
    const fixture = await render({ heat: { open_pct: 3.1, cap_pct: 6, utilisation_pct: 52,
                                           gap_risk_amount: 1234.4, gap_risk_unknown: 0 } });
    const el = (fixture.nativeElement as HTMLElement).querySelector('[data-testid="gap-risk"]')!;
    expect(el.closest('sb-panel')!.getAttribute('heading')).toBe('Portfolio heat');
    expect(gapText(fixture)).toContain('1,234');
    expect(gapText(fixture)).toContain('p99');
    expect(gapText(fixture)).not.toContain('without a gap figure');
  });

  it('counts shorts without a gap figure instead of hiding them', async () => {
    const fixture = await render({ heat: { open_pct: 3.1, cap_pct: 6, utilisation_pct: 52,
                                           gap_risk_amount: null, gap_risk_unknown: 2 } });
    expect(gapText(fixture)).toContain('n/a');
    expect(gapText(fixture)).toContain('2 shorts without a gap figure');
  });

  it('says so when no short is open', async () => {
    const fixture = await render({ heat: { open_pct: 3.1, cap_pct: 6, utilisation_pct: 52,
                                           gap_risk_amount: null, gap_risk_unknown: 0 } });
    expect(gapText(fixture)).toContain('no open shorts');
  });

  it('keeps the heat figure on stop risk', async () => {
    const fixture = await render({ heat: { open_pct: 3.1, cap_pct: 6, utilisation_pct: 52,
                                           gap_risk_amount: 900, gap_risk_unknown: 0 } });
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.heat-figure')!.textContent).toContain('3.10');
    expect(el.querySelector('.heat-note')!.textContent).toContain('52% of the risk budget is used');
  });

  it('breaks the risk budget into cap, used and remaining', async () => {
    const el = (await render({ heat: { open_pct: 3.1, cap_pct: 6, utilisation_pct: 52 } }))
      .nativeElement as HTMLElement;
    const budget = el.querySelector('.risk-budget')!;
    expect(budget.textContent).toContain('6');
    expect(budget.textContent).toContain('3.1');
    expect(budget.textContent).toContain('2.9');
  });

  it('reports no remaining budget rather than a negative one when over the cap', async () => {
    const el = (await render({ heat: { open_pct: 7.8, cap_pct: 6, utilisation_pct: 130 } }))
      .nativeElement as HTMLElement;
    expect(el.querySelector('.risk-budget .remaining')!.textContent).toContain('0');
    expect(el.querySelector('.risk-budget')!.textContent).toContain('over');
    expect(el.querySelector('.budget-note.warn sb-icon.glyph')).not.toBeNull();
  });

  it('renders the correlation matrix with the clusters outlined on it', async () => {
    const el = (await render({
      correlation: { labels: ['AAPL', 'MSFT'], values: [[1, 0.68], [0.68, 1]] },
      clusters: [['AAPL', 'MSFT']],
    })).nativeElement as HTMLElement;
    expect(el.querySelector('sb-matrix .clustered')).not.toBeNull();
  });

  it('keeps the cluster list beside the matrix', async () => {
    const el = (await render({ clusters: [['AAPL', 'MSFT']] })).nativeElement as HTMLElement;
    expect(el.querySelector('sb-panel[heading="Correlated clusters"]')).not.toBeNull();
  });

  it('keeps the killswitch panel', async () => {
    const el = (await render()).nativeElement as HTMLElement;
    expect(el.querySelector('sb-panel[heading="Killswitch"]')).not.toBeNull();
  });
});

/* -- v85 R8-06 -- control bar, freshness, and the narrow-width pass -- */

describe('Risk freshness and chrome', () => {
  it('the bar date moved to the header clock', async () => {
    const el = (await render({ ...SNAP })).nativeElement as HTMLElement;
    expect(el.querySelectorAll('sb-freshness').length).toBe(0);
    const clocks = el.querySelector('.clocks')!.textContent!;
    expect(clocks).toContain('daily bars through Oct 28 close');
    expect(clocks).not.toContain('00:00');
  });

  it('renders the route title as the one h1, from sb-page, and no section head', async () => {
    const fixture = await render();
    TestBed.inject(RouteTitleService).set('Risk', 'Exposure, heat and the killswitch');
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelectorAll('h1')).toHaveLength(1);
    expect(el.querySelector('sb-page h1.title')!.textContent!.trim()).toBe('Risk');
    expect(el.querySelector('sb-section-head')).toBeNull();
  });
});

/* -- v95 D1 -- grid tracks that survive a 320px phone ----------------------- */

describe('Risk grid floors', () => {
  const src = `${readFileSync(join(process.cwd(), 'src/app/workspaces/risk/risk.ts'), 'utf8')}\n${componentCss('app/workspaces/risk/risk.ts')}`;

  it('never declares a fixed px floor a 320px phone cannot meet', () => {
    // minmax(300px, 1fr) overflows its container below ~330px of content
    // box. min(100%, 300px) collapses instead, which is the whole point.
    const bare = [...src.matchAll(/minmax\(\s*(\d+)px/g)].map((m) => Number(m[1]));
    expect(bare.filter((px) => px > 260)).toEqual([]);
  });
});

/* -- v195 §5.1 -- scan health and the data source moved to System → Providers.
 * Their v106 cases moved with them, to system/providers-tab.spec.ts. -- */

describe('Risk keeps only risk (v195 §5.1)', () => {
  it('shows no Scan health or Data source panel, whatever the payload carries', async () => {
    const el = (await render({
      scan_health: {
        durations_s: [12, 14], latest_s: 14, slowdown: true,
        data_sources: {
          enabled: true, feed: 'iex', breaker_open: true, fallback_rate: 0.4, scans: 20,
        },
      },
    } as Partial<RiskData>)).nativeElement as HTMLElement;
    const headings = [...el.querySelectorAll('sb-panel h2')].map((h) => h.textContent!.trim());

    expect(headings).not.toContain('Scan health');
    expect(headings).not.toContain('Data source');
    expect(el.querySelector('sb-sparkline')).toBeNull();
    expect(el.textContent).not.toContain('Alpaca');
    expect(el.textContent).not.toContain('Scans are running slower');
  });
});

describe('Risk exposure on a phone (v179 §3.1)', () => {
  async function phoneTable(): Promise<{ fixture: ComponentFixture<Risk>; table: HTMLElement }> {
    installDialogPolyfill();
    const fixture = await render({}, [phoneViewport()]);
    return { fixture, table: (fixture.nativeElement as HTMLElement).querySelector('sb-data-table') as HTMLElement };
  }

  it('keeps the risk and the stop on the compact row (money floor)', async () => {
    const { table } = await phoneTable();
    expect(compactKeys(table)).toEqual(['ticker', 'risk_pct', 'stop_loss', 'entry']);
  });

  it('keeps the shares and Risk % totals as a compact totals line', async () => {
    const { table } = await phoneTable();
    expect(table.querySelector('.compact-footer [data-col="shares"]')!.textContent).toContain('10');
    expect(table.querySelector('.compact-footer [data-col="risk_pct"]')!.textContent).toContain('3.00');
  });

  it('reaches every column and keeps the link to the trade the ticker cell had', async () => {
    const { fixture, table } = await phoneTable();
    openRowDrawer(table);
    fixture.detectChanges();
    expect([...new Set([...compactKeys(table), ...drawerKeys(table)])].sort())
      .toEqual(['entry', 'risk_of_loss', 'risk_pct', 'shares', 'stop_loss', 'strategy', 'ticker']);
    expect(table.querySelector('a.drawer-detail-link')!.getAttribute('href')).toBe('/trades/t1');
  });
});

/* -- v194 B4/B5 -- shares and risk percentages that are true -- */

const FRACTIONAL_BOOK = [
  { trade_id: 'a', ticker: 'AAA', strategy: 'VWAP', shares: 2.72, entry: 100, stop_loss: 95, risk_pct: 0.004 },
  { trade_id: 'b', ticker: 'BBB', strategy: 'VWAP', shares: 3, entry: 50, stop_loss: 49, risk_pct: 0.004 },
  { trade_id: 'c', ticker: 'CCC', strategy: 'VWAP', shares: 0.5, entry: 10, stop_loss: 9, risk_pct: 0.004 },
];

describe('Risk exposure figures (v194 B4/B5)', () => {
  async function phone(): Promise<{ fixture: ComponentFixture<Risk>; table: HTMLElement }> {
    installDialogPolyfill();
    const fixture = await render({ positions: FRACTIONAL_BOOK }, [phoneViewport()]);
    return { fixture, table: (fixture.nativeElement as HTMLElement).querySelector('sb-data-table') as HTMLElement };
  }
  const drawerField = (table: HTMLElement, key: string) =>
    table.querySelector(`sb-drawer.row-drawer dl.drawer-fields > [data-col="${key}"]`)!;
  const exposureTip = (fixture: ComponentFixture<Risk>) =>
    (fixture.nativeElement as HTMLElement)
      .querySelector('sb-panel[heading="Exposure by position"] header sb-hint [role="tooltip"]')!.textContent ?? '';

  it('renders fractional shares in the drawer and totals the unrounded values', async () => {
    const { fixture, table } = await phone();
    // 2.72 + 3 + 0.5 = 6.22 -- not 3 + 3 + 1 = 7.
    expect(table.querySelector('.compact-footer [data-col="shares"]')!.textContent).toContain('6.22');
    openRowDrawer(table);
    fixture.detectChanges();
    expect(drawerField(table, 'shares').textContent).toContain('2.72');
  });

  it('renders a tiny non-zero risk as <0.01%, never 0.00%, and the total with its unit', async () => {
    const { table } = await phone();
    const cell = table.querySelector('.compact-cell[data-col="risk_pct"]')!;
    expect(cell.textContent).toContain('<0.01%');
    expect(cell.textContent).not.toContain('0.00%');
    // 3 x 0.004 = 0.012 -> "0.01%", with the "%" the old footer dropped.
    expect(table.querySelector('.compact-footer [data-col="risk_pct"]')!.textContent).toContain('0.01%');
  });

  it('puts the exact tiny value in an sb-hint, reachable in the row drawer', async () => {
    const { fixture, table } = await phone();
    openRowDrawer(table);
    fixture.detectChanges();
    const hint = drawerField(table, 'risk_pct').querySelector('sb-hint')!;
    expect(hint.querySelector('[role="tooltip"]')!.textContent).toContain('0.004%');
    expect(hint.querySelector('button')!.getAttribute('aria-label')).toBe('Exact risk for AAA');
    hint.querySelector('button')!.click();
    fixture.detectChanges();
    expect(hint.querySelector('[role="tooltip"]')!.hasAttribute('data-popover-open')).toBe(true);
  });

  it('says totals use unrounded values only when the rounded rows do not add up', async () => {
    const mismatch = exposureTip(await render({ positions: FRACTIONAL_BOOK }));
    expect(mismatch).toContain('paper book');
    expect(mismatch).toContain('2% dollar-risk cap');
    expect(mismatch).toContain(UNROUNDED_TOTALS_NOTE);
    const reconciled = exposureTip(await render());
    expect(reconciled.trim()).toBe(EXPOSURE_HINT);
  });

  it('formats the heat figure, the budget and sector heat through the same formatter', async () => {
    const el = (await render({
      heat: { open_pct: 0.003, cap_pct: 6, utilisation_pct: 0.1 },
      sector_heat: [{ sector: 'Technology', heat_pct: 0.003 }],
    })).nativeElement as HTMLElement;
    expect(el.querySelector('.heat-figure')!.textContent).toContain('<0.01%');
    expect(el.querySelector('.risk-budget')!.textContent).toContain('<0.01%');
    expect(el.querySelector('.sectors dd > span')!.textContent!.trim()).toBe('<0.01%');
  });
});

describe('Risk exposure helpers (v194 B4/B5)', () => {
  it('keeps an unknown risk total unknown', () => {
    expect(knownRiskTotal([{ ...FRACTIONAL_BOOK[0], risk_pct: null }])).toBeNull();
    expect(knownRiskTotal(FRACTIONAL_BOOK)).toBeCloseTo(0.012);
    expect(knownRiskTotal([])).toBe(0);
  });
  it('reconciles when the rounded rows add up to the rounded total', () => {
    expect(reconciles([2.72, 3.5], 2)).toBe(true);
    expect(reconciles([], 2)).toBe(true);
    expect(reconciles([null, 1], 2)).toBe(true);
    expect(reconciles([0.004, 0.004, 0.004], 2)).toBe(false);
    // The Intl display is 1.01 + 0.01, while the unrounded total displays 1.01.
    expect(reconciles([1.005, 0.005], 2)).toBe(false);
    expect(reconciles([1.005, 0.004], 2)).toBe(true);
  });

  it('gives an exact value only for a tiny non-zero risk', () => {
    expect(exactRiskText(0.002)).toContain('0.002%');
    expect(exactRiskText(-0.002)).toContain('−0.002%');
    for (const shown of [0, 0.01, 3, null]) expect(exactRiskText(shown)).toBeNull();
  });
});
describe('Risk exact tiny figures across device classes (v194 B5)', () => {
  const devices = ['lg', 'sm', 'xs'] as const;

  for (const device of devices) {
    it(`opens exact heat, budget, sector and total hints at ${device}`, async () => {
      const fixture = await render({
        heat: { open_pct: 0.002, cap_pct: 0.006, utilisation_pct: 33.3333333333 },
        sector_heat: [{ sector: 'Technology', heat_pct: 0.003 }],
        positions: [{ ...FRACTIONAL_BOOK[0], risk_pct: 0.002 }],
      }, [{
        provide: ViewportService,
        useValue: { viewport: signal(device), isPhone: signal(device === 'xs'), isNarrow: signal(device !== 'lg') },
      }]);
      const root = fixture.nativeElement as HTMLElement;
      const cases = [
        ['Exact portfolio heat', '0.002%'],
        ['Exact budget cap', '0.006%'],
        ['Exact budget used', '0.002%'],
        ['Exact budget remaining', '0.004%'],
        ['Exact sector heat for Technology', '0.003%'],
        ['Exact Risk % total', '0.002%'],
      ];
      for (const [label, value] of cases) {
        const trigger = root.querySelector<HTMLButtonElement>(`sb-hint > button[aria-label="${label}"]`);
        expect(trigger, label).not.toBeNull();
        expect(trigger!.closest('[inert]'), label).toBeNull();
        const tip = root.querySelector<HTMLElement>(`[id="${trigger!.getAttribute('aria-describedby')}"]`)!;
        expect(tip.textContent, label).toContain(value);
        trigger!.click();
        fixture.detectChanges();
        expect(tip.hasAttribute('data-popover-open'), label).toBe(true);
        trigger!.click();
        fixture.detectChanges();
      }
      const footer = root.querySelector(device === 'xs' ? '.compact-footer [data-col="risk_pct"]' : 'tfoot td:nth-last-child(2)')!;
      expect(footer.textContent).toContain('<0.01%');
      expect(footer.querySelector('sb-hint button')!.getAttribute('aria-label')).toBe('Exact Risk % total');
    });
  }

  it('does not add exact-value controls to zero or fully displayed figures', async () => {
    const root = (await render({
      heat: { open_pct: 0, cap_pct: 6, utilisation_pct: 0 },
      sector_heat: [{ sector: 'Technology', heat_pct: 0.01 }],
      positions: [{ ...FRACTIONAL_BOOK[0], risk_pct: 0 }],
    })).nativeElement as HTMLElement;
    expect(root.querySelector('sb-hint button[aria-label^="Exact"]')).toBeNull();
  });
});

/* -- v194 B6 -- no sector data is not no exposure -- */

const openPositions = (count: number) => Array.from({ length: count }, (_, i) => ({
  trade_id: `t${i}`, ticker: `T${i}`, strategy: 'VWAP', shares: 1, entry: 10, stop_loss: 9, risk_pct: 0.1,
}));

describe('Risk sector heat: no data vs no exposure (v194 B6)', () => {
  const sectorPanel = (fixture: ComponentFixture<Risk>) =>
    (fixture.nativeElement as HTMLElement).querySelector('sb-panel[heading="Sector heat"]') as HTMLElement;
  const squash = (text: string | null | undefined) => (text ?? '').replace(/\s+/g, ' ').trim();

  it('shows the cannot-be-assessed banner, never "No sector exposure", when no position has sector data', async () => {
    const panel = sectorPanel(await render({ positions: openPositions(8), sector_heat: [], unmapped_count: 8 }));
    const banner = panel.querySelector('.panel-problem[role="status"]');
    expect(squash(banner?.textContent))
      .toBe('Sector concentration cannot be assessed: no sector data for 8 of 8 open positions.');
    expect(panel.textContent).not.toContain('No sector exposure');
    expect(panel.querySelector('.sectors')).toBeNull();
  });

  it('keeps the mapped sectors beside the banner when only some positions lack data', async () => {
    const panel = sectorPanel(await render({
      positions: openPositions(2),
      sector_heat: [{ sector: 'Technology', heat_pct: 0.1 }],
      unmapped_count: 1,
    }));
    expect(squash(panel.querySelector('.panel-problem')?.textContent))
      .toBe('Sector concentration cannot be assessed: no sector data for 1 of 2 open positions.');
    expect(panel.querySelector('.sectors dt')!.textContent).toContain('Technology');
  });

  it('shows the true-zero state, and no banner, when every position is mapped', async () => {
    const panel = sectorPanel(await render({ sector_heat: [], unmapped_count: 0 }));
    expect(panel.querySelector('.panel-problem')).toBeNull();
    expect(squash(panel.querySelector('.none')?.textContent)).toBe('No sector exposure.');
  });

  it('reads a response without the field as fully mapped', async () => {
    const panel = sectorPanel(await render({ sector_heat: [] }));
    expect(panel.querySelector('.panel-problem')).toBeNull();
    expect(squash(panel.querySelector('.none')?.textContent)).toBe('No sector exposure.');
  });

  it('exposes the count through the store', async () => {
    await render({ positions: openPositions(3), unmapped_count: 3 });
    expect(TestBed.inject(RiskStore).unmappedCount()).toBe(3);
  });
});

describe('unmappedNote (v194 B6)', () => {
  it('says nothing when every position is mapped', () => {
    expect(unmappedNote(0, 5)).toBeNull();
    expect(unmappedNote(0, 0)).toBeNull();
  });

  it('names N of M, singular for one position', () => {
    expect(unmappedNote(8, 8)).toBe('Sector concentration cannot be assessed: no sector data for 8 of 8 open positions.');
    expect(unmappedNote(1, 1)).toBe('Sector concentration cannot be assessed: no sector data for 1 of 1 open position.');
  });

  it('never claims fewer open positions than unmapped ones', () => {
    // positions and the collector read the book separately; a failed read on
    // one side must not print "3 of 0".
    expect(unmappedNote(3, 0)).toBe('Sector concentration cannot be assessed: no sector data for 3 of 3 open positions.');
  });
});

describe('Risk metric basis and money drawdown (v194 B8)', () => {
  it('gives the Sharpe and drawdown tiles a hint with definition, population, N and caveat', async () => {
    const fixture = await renderWithMetrics();
    for (const label of [RISK_SHARPE_LABEL, RISK_DRAWDOWN_LABEL]) {
      const hint = tileHost(fixture, label).querySelector('sb-hint')!;
      expect(hint.querySelector('button')!.getAttribute('aria-label')).toBe(`About ${label}`);
      const text = hint.querySelector('[role="tooltip"]')!.textContent!;
      expect(text).toContain('every closed main-ledger trade, all time');
      expect(text).toContain('N is the closed-trade count');
      expect(text).toContain('Paper trades (simulated fills)');
      expect(text).toContain('gross of commissions and slippage');
      expect(text).toContain('pre-tax');
    }
  });

  it('says the Risk Sharpe is not annualised', async () => {
    const fixture = await renderWithMetrics();
    const text = tileHost(fixture, RISK_SHARPE_LABEL).querySelector('[role="tooltip"]')!.textContent!;
    expect(text).toContain('Not annualised');
  });

  it('shows the money drawdown under the R figure, negative, in the account currency', async () => {
    const fixture = await renderWithMetrics({
      max_drawdown_amount: { value: 412.5, n: 782, fx_missing_count: 0 },
    });
    const tile = tileHost(fixture, RISK_DRAWDOWN_LABEL);
    const secondary = tile.querySelector('.secondary')!.textContent!.trim();
    expect(secondary).toContain('412.50');
    expect(secondary).toMatch(/^[-−]/);
    expect(secondary).toContain(TestBed.inject(ConnectionStore).currency());
    expect(tile.querySelector('div.hint')).toBeNull();
  });

  it('prints an R drawdown that rounds to zero unsigned, a real one with a true minus (v240 Decision 10)', async () => {
    const tiny = await renderWithMetrics({ max_drawdown_r: { value: 0.004, n: 782 } });
    const tinyText = tileHost(tiny, RISK_DRAWDOWN_LABEL).querySelector('.value')!.textContent!;
    expect(tinyText).toContain('0.00R');
    expect(tinyText).not.toMatch(/[−-]0\.00R/);
    const real = await renderWithMetrics();
    expect(tileHost(real, RISK_DRAWDOWN_LABEL).querySelector('.value')!.textContent!).toContain('−8.40R');
  });

  it('shows no money line when the payload carries none', async () => {
    const fixture = await renderWithMetrics();
    expect(tileHost(fixture, RISK_DRAWDOWN_LABEL).querySelector('.secondary')).toBeNull();
  });

  it('shows no money line for an uncomputable money drawdown', async () => {
    const fixture = await renderWithMetrics({
      max_drawdown_amount: { value: null, n: 0, fx_missing_count: 0 },
    });
    expect(tileHost(fixture, RISK_DRAWDOWN_LABEL).querySelector('.secondary')).toBeNull();
  });

  it('says how many trades the money figure left out for want of an FX rate', async () => {
    const fixture = await renderWithMetrics({
      max_drawdown_amount: { value: 100, n: 779, fx_missing_count: 3 },
    });
    expect(tileHost(fixture, RISK_DRAWDOWN_LABEL).querySelector('div.hint')!.textContent)
      .toContain('3 closed trades without an FX rate for the exit day left out of the amount.');
  });

  it('drops the scope footnote now the labels carry the basis', async () => {
    const fixture = await renderWithMetrics();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.metrics-scope')).toBeNull();
    expect(el.textContent).not.toContain('Sharpe and max drawdown are per-trade R over all closed trades');
  });

  it('words the FX gap note in the singular and is silent at zero', () => {
    expect(drawdownFxNote(0)).toBeUndefined();
    expect(drawdownFxNote(1)).toBe('1 closed trade without an FX rate for the exit day left out of the amount.');
  });
});

for (const device of ['lg', 'sm', 'xs'] as const) {
  it(`renders unavailable domains without a false empty-book claim at ${device}`, async () => {
    const { fixture, backend } = seed([{ provide: ViewportService,
      useValue: { viewport: signal(device), isPhone: signal(device === 'xs'),
        isNarrow: signal(device !== 'lg') } }]);
    fixture.detectChanges();
    const unavailable: DomainAvailability = { ...OK, state: 'unavailable', reason: 'positions_unavailable' };
    backend.expectOne('/api/v1/risk').flush(payload({
      positions: null, sector_heat: null, clusters: null,
      heat: { open_pct: null, cap_pct: 6, utilisation_pct: null },
      throttle: { multiplier: null, paused: null },
      killswitch: { on: null, reason: null, at: null, availability: unavailable },
      availability: { positions: unavailable, heat: unavailable, sector_heat: unavailable,
        clusters: unavailable, throttle: unavailable, killswitch: unavailable },
    }));
    await fixture.whenStable(); fixture.detectChanges();
    const root = fixture.nativeElement as HTMLElement;
    expect(root.textContent).toContain('Positions: unavailable');
    expect(root.textContent).toContain('Heat: unavailable');
    expect(root.textContent).toContain('Throttle: unavailable');
    expect(root.textContent).not.toContain('No open risk');
    expect(root.textContent).not.toContain('Sizing unthrottled');
    expect(root.textContent).not.toContain('free to open new positions');
    expect(root.querySelector('[role="status"]')).not.toBeNull();
  });
}

for (const on of [true, false]) {
  it(`requests explicit ${on ? 'engage' : 'release'} from unknown state`, async () => {
    installDialogPolyfill();
    const { fixture, backend } = seed();
    fixture.detectChanges();
    backend.expectOne('/api/v1/risk').flush(payload({ killswitch: {
      on: null, reason: null, at: null,
      availability: { ...OK, state: 'unavailable', reason: 'killswitch_unavailable' },
      last_known: { on: !on, reason: null, at: null, checked_at: OK.checked_at },
    } }));
    await fixture.whenStable(); fixture.detectChanges();
    const root = fixture.nativeElement as HTMLElement;
    const label = on ? 'Engage killswitch' : 'Release killswitch';
    const button = Array.from(root.querySelectorAll<HTMLButtonElement>('button'))
      .find((candidate) => candidate.textContent?.trim() === label)!;
    expect(button.disabled).toBe(false);
    expect(root.querySelector('.kill-detail')?.textContent).toContain(`Last observed ${!on ? 'engaged' : 'clear'}`);
    expect(root.querySelector('.kill-detail')?.textContent).toContain('stale');
    button.click(); fixture.detectChanges();
    backend.expectNone('/api/v1/risk/killswitch');
    expect(root.querySelector('sb-confirm-dialog')).not.toBeNull();
    (fixture.componentInstance as unknown as { confirm(): void }).confirm();
    const request = backend.expectOne('/api/v1/risk/killswitch');
    expect(request.request.body.on).toBe(on);
    request.flush({ killswitch: { on, reason: null, at: null, availability: OK } });
    await fixture.whenStable(); fixture.detectChanges();
    backend.expectNone('/api/v1/risk/killswitch');
  });
}

it('keeps position identities while explaining incomplete R and sector coverage', async () => {
  const fixture = await render({
    positions: [{ ...FRACTIONAL_BOOK[0], risk_pct: null }],
    heat: { open_pct: null, cap_pct: 6, utilisation_pct: null },
    sector_heat: [], unmapped_count: 1,
    availability: { ...AVAILABILITY,
      heat: { ...OK, state: 'unavailable', reason: 'invalid_balance' },
      sector_heat: { ...OK, state: 'partial', reason: 'sector_mapping_incomplete' },
      drawdown_r: { ...OK, state: 'partial', reason: 'invalid_closed_records' } },
    metrics: { ...DEFAULT_METRICS, max_drawdown_r: {
      value: 2, n: 3, excluded_count: 2, invalid_date_count: 1, invalid_outcome_count: 1,
    } },
  });
  const root = fixture.nativeElement as HTMLElement;
  expect(root.textContent).toContain(FRACTIONAL_BOOK[0].ticker);
  expect(root.textContent).toContain('1 invalid close dates');
  expect(root.textContent).toContain('1 invalid outcomes');
  expect(root.textContent).toContain('Quote returns');
  expect(root.textContent).toContain('historical FX returns excluded');
  expect(root.querySelector('tfoot td:nth-last-child(2)')?.textContent?.trim()).toBe('—');
});

it('keeps the confirmed action when a fresh observation arrives while the dialog is open', async () => {
  installDialogPolyfill();
  const { fixture, backend } = seed();
  fixture.detectChanges();
  backend.expectOne('/api/v1/risk').flush(payload());
  await fixture.whenStable(); fixture.detectChanges();
  const root = fixture.nativeElement as HTMLElement;
  Array.from(root.querySelectorAll<HTMLButtonElement>('button'))
    .find((button) => button.textContent?.trim() === 'Engage killswitch')!.click();
  fixture.detectChanges();
  TestBed.inject(RiskStore).load();
  backend.expectOne('/api/v1/risk').flush(payload({ killswitch: {
    on: true, reason: null, at: null, availability: OK,
  } }));
  await fixture.whenStable(); fixture.detectChanges();
  expect(root.querySelector('sb-confirm-dialog')?.textContent).toContain('Engage the killswitch');
  (fixture.componentInstance as unknown as { confirm(): void }).confirm();
  const request = backend.expectOne('/api/v1/risk/killswitch');
  expect(request.request.body.on).toBe(true);
  request.flush({ killswitch: { on: true, reason: null, at: null, availability: OK } });
  await fixture.whenStable(); fixture.detectChanges();
});

it('labels retained domain observations stale after a failed refresh', async () => {
  const { fixture, backend } = seed();
  fixture.detectChanges();
  backend.expectOne('/api/v1/risk').flush(payload({ positions: FRACTIONAL_BOOK }));
  await fixture.whenStable(); fixture.detectChanges();
  TestBed.inject(RiskStore).load();
  backend.expectOne('/api/v1/risk').flush({}, { status: 503, statusText: 'unavailable' });
  await fixture.whenStable(); fixture.detectChanges();
  const root = fixture.nativeElement as HTMLElement;
  expect(root.textContent).toContain(FRACTIONAL_BOOK[0].ticker);
  expect(root.textContent).toContain('Heat: last observation is stale.');
  expect(root.textContent).toContain('Throttle: last observation is stale.');
  expect(root.textContent).toContain('Current killswitch state is unavailable.');
});
/* -- v195 Phase 4 and §5.2 -- Risk on sb-page ---------------------------- */

const OPEN_POSITION = {
  trade_id: 't1', ticker: 'AAPL', strategy: 'VWAP',
  shares: 10, entry: 100, stop_loss: 95, risk_pct: 3,
};
const DOWN = { error: { code: 'unavailable', message: 'down' } };
const UNAVAILABLE = { status: 503, statusText: 'Service Unavailable' };

/** Flushes /risk, whose `account.balance` is the page's only balance (v249).
 *  `balance: null` is a body with no usable balance. */
async function renderPage(
  overrides: Partial<RiskData> = {},
  balance: number | null = 10000,
): Promise<ComponentFixture<Risk>> {
  const { fixture, backend } = seed();
  TestBed.inject(RouteTitleService).set('Risk', 'Exposure, heat and the killswitch');
  fixture.detectChanges();
  backend.expectOne('/api/v1/risk').flush(payload({
    heat: { open_pct: 3, cap_pct: 20, utilisation_pct: 15 },
    positions: [OPEN_POSITION],
    account: { balance, currency: 'USD' },
    ...overrides,
  }));
  backend.expectNone('/api/v1/dashboard');
  await fixture.whenStable();
  fixture.detectChanges();
  return fixture;
}

/** The KPI tiles' own inputs, read from the components: the rendered value
 *  counts up, the input is the figure. */
function kpis(fixture: ComponentFixture<Risk>): Map<string, StatTile> {
  return new Map(fixture.debugElement.queryAll(By.css('[page-kpis] sb-stat-tile'))
    .map((d) => d.componentInstance as StatTile)
    .map((tile) => [tile.label(), tile] as const));
}

const headerActions = (el: HTMLElement) => el.querySelector('sb-page header.bar .actions')!;
const killButton = (el: HTMLElement) =>
  headerActions(el).querySelector<HTMLButtonElement>('button[data-action="killswitch"]')!;
const panelHeadings = (scope: Element | null) =>
  [...(scope?.querySelectorAll('sb-panel') ?? [])].map((p) => p.getAttribute('heading'));
const BREAKDOWN = ['Exposure by position', 'Sector heat', 'Underlying-asset correlation', 'Correlated clusters'];

describe('Risk on sb-page (v195 Phase 4)', () => {
  beforeAll(() => installDialogPolyfill());

  it('puts Portfolio heat in the primary slot and the rest in the secondary grid, in order', async () => {
    const el = (await renderPage()).nativeElement as HTMLElement;
    expect(panelHeadings(el.querySelector('sb-page div.primary.slot'))).toEqual(['Portfolio heat']);
    expect(panelHeadings(el.querySelector('sb-page div.secondary.slot'))).toEqual(
      ['Killswitch', 'Resting orders', 'Risk metrics', ...BREAKDOWN]);
  });

  const BRAKE_ON = { on: true, reason: '4 consecutive outside-regular stop-outs', at: '2026-12-08T07:14:00Z', streak: 4, entries: 'on' };
  const resting = (el: HTMLElement) => el.querySelector<HTMLElement>('sb-panel[heading="Resting orders"]')!;
  const clearButton = (el: HTMLElement) => resting(el).querySelector<HTMLButtonElement>('button[data-action="ext-brake"]');

  it('shows the heat the issuer counts, resting plans included (v267)', async () => {
    const el = (await renderPage({ resting_heat: 1.25, issue_heat: 4.25 } as Partial<RiskData>)).nativeElement as HTMLElement;
    const line = resting(el).querySelector('[data-testid="issue-heat"]')!;
    expect(line.textContent).toContain('Heat at issue (open + resting plans)');
    expect(line.textContent).toContain('4.25% · 1.25% of it from resting plans');
    expect(resting(el).querySelector('.issue-over')).toBeNull();
  });

  it('warns at the cap that new plans are rejected (v267)', async () => {
    const el = (await renderPage({ resting_heat: 18, issue_heat: 21 } as Partial<RiskData>)).nativeElement as HTMLElement;
    expect(resting(el).querySelector('.issue-over')?.textContent).toContain('new plans are rejected until heat falls');
  });

  it('warns when issue heat is exactly the cap (v267)', async () => {
    const el = (await renderPage({ resting_heat: 17, issue_heat: 20 } as Partial<RiskData>)).nativeElement as HTMLElement;
    expect(resting(el).querySelector('.issue-over')).not.toBeNull();
  });

  it('shows the panel with no open position too, outside the No open risk state (v267)', async () => {
    const el = (await renderPage({ positions: [], resting_heat: 2, issue_heat: 2 } as Partial<RiskData>)).nativeElement as HTMLElement;
    expect(el.textContent).toContain('No open risk');
    expect(resting(el).querySelector('[data-testid="issue-heat"]')?.textContent).toContain('2.00%');
  });

  it('shows a skeleton, not an unavailable brake, before the data arrives (v267)', () => {
    const { fixture } = seed();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('sb-async.resting-async .skeleton')).toBeTruthy();
    expect(el.textContent).not.toContain('Heat at issue');
    expect(el.textContent).not.toContain('unavailable from this server');
  });

  it('shows the load error in place of the panel when the first load fails (v267)', async () => {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    backend.expectOne('/api/v1/risk').flush(DOWN, UNAVAILABLE);
    await fixture.whenStable(); fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('sb-async.resting-async .failed')).toBeTruthy();
    expect(el.textContent).not.toContain('unavailable from this server');
  });

  it.each([[true], [false]])('brake engaged %s: the brake state has a warning glyph to match', async (on) => {
    const el = (await renderPage({ ext_brake: { ...BRAKE_ON, on } } as Partial<RiskData>)).nativeElement as HTMLElement;
    expect(resting(el).querySelector('[data-testid="ext-brake-state"] sb-icon.glyph') !== null).toBe(on);
  });

  it('reads an older server as unavailable, never as clear (v267)', async () => {
    const el = (await renderPage()).nativeElement as HTMLElement;
    expect(resting(el).querySelector('[data-testid="issue-heat"]')?.textContent).toContain('—');
    expect(resting(el).querySelector('[data-testid="ext-brake-state"]')?.textContent?.trim()).toBe('Unavailable');
    expect(clearButton(el)).toBeNull();
  });

  it('offers Clear brake to the admin only while engaged, through a hold-to-confirm dialog (v267)', async () => {
    const fixture = await renderPage({ ext_brake: BRAKE_ON } as Partial<RiskData>);
    const el = fixture.nativeElement as HTMLElement;
    const backend = TestBed.inject(HttpTestingController);
    expect(resting(el).querySelector('[data-testid="ext-brake-state"]')?.textContent?.trim()).toBe('BRAKE ENGAGED');
    expect(resting(el).textContent).toContain('4 outside-regular stop-outs in a row');
    clearButton(el)!.click();
    fixture.detectChanges();
    backend.expectNone('/api/v1/risk/ext-brake');
    confirmTwoStep(el, fixture);
    const request = backend.expectOne('/api/v1/risk/ext-brake');
    expect(request.request.body).toEqual({ on: false });
    request.flush({ ext_brake: { ...BRAKE_ON, on: false, reason: null, at: null, streak: 0 } });
    await fixture.whenStable(); fixture.detectChanges();
    expect(resting(el).querySelector('[data-testid="ext-brake-state"]')?.textContent?.trim()).toBe('Clear');
    expect(clearButton(el)).toBeNull();
  });

  it('shows no Clear brake to a viewer (v267)', async () => {
    role = 'viewer';
    const el = (await renderPage({ ext_brake: BRAKE_ON } as Partial<RiskData>)).nativeElement as HTMLElement;
    expect(clearButton(el)).toBeNull();
    expect(resting(el).textContent).toContain('BRAKE ENGAGED');
  });

  it('holds a failed clear in the panel (v267)', async () => {
    const fixture = await renderPage({ ext_brake: BRAKE_ON } as Partial<RiskData>);
    const el = fixture.nativeElement as HTMLElement;
    clearButton(el)!.click();
    fixture.detectChanges();
    confirmTwoStep(el, fixture);
    TestBed.inject(HttpTestingController).expectOne('/api/v1/risk/ext-brake').flush(DOWN, UNAVAILABLE);
    fixture.detectChanges();
    expect(resting(el).querySelector('[role="alert"]')?.textContent).toContain('Could not clear the extended-hours brake');
  });

  it('puts the killswitch button in the header actions, solid danger while clear', async () => {
    const el = (await renderPage()).nativeElement as HTMLElement;
    const button = killButton(el);
    expect(button.textContent!.trim()).toBe('Engage killswitch');
    expect(button.classList).toContain('danger');
    // The Killswitch panel keeps the state and its explanation, not the control.
    const panel = el.querySelector('sb-panel[heading="Killswitch"]')!;
    expect(panel.textContent).toContain('Clear');
    expect([...panel.querySelectorAll('button')].some((b) => /killswitch/i.test(b.textContent ?? ''))).toBe(false);
  });

  it('offers Release, not danger, once the killswitch is engaged', async () => {
    const el = (await renderPage({ killswitch: { on: true, reason: 'drawdown', at: null, availability: OK } }))
      .nativeElement as HTMLElement;
    expect(killButton(el).textContent!.trim()).toBe('Release killswitch');
    expect(killButton(el).classList).not.toContain('danger');
    expect(el.querySelector('sb-panel[heading="Killswitch"]')!.textContent).toContain('ENGAGED');
  });

  it('asks through the solid danger dialog before anything is sent', async () => {
    const fixture = await renderPage();
    const el = fixture.nativeElement as HTMLElement;
    killButton(el).click();
    fixture.detectChanges();

    expect(el.querySelector<HTMLDialogElement>('sb-confirm-dialog dialog')!.open).toBe(true);
    const dialog = fixture.debugElement.query(By.directive(ConfirmDialog)).componentInstance as ConfirmDialog;
    expect(dialog.dangerVariant()).toBe('danger');
    expect(dialog.requireHold()).toBe(true);
    TestBed.inject(HttpTestingController).expectNone('/api/v1/risk/killswitch');
  });

  it('reports a failed toggle beside the button that sent it', async () => {
    const fixture = await renderPage();
    const el = fixture.nativeElement as HTMLElement;
    const backend = TestBed.inject(HttpTestingController);
    killButton(el).click();
    fixture.detectChanges();
    confirmTwoStep(el, fixture);
    backend.expectOne('/api/v1/risk/killswitch').error(new ProgressEvent('error'), { status: 0 });
    fixture.detectChanges();

    expect(headerActions(el).querySelector('[role="alert"]')!.textContent).toContain('Current state is unavailable');
  });

  it('keeps the stale notice in the header when a refetch fails', async () => {
    const fixture = await renderPage();
    const backend = TestBed.inject(HttpTestingController);
    TestBed.inject(RiskStore).load();
    backend.expectOne('/api/v1/risk').flush(DOWN, UNAVAILABLE);
    fixture.detectChanges();
    expect(headerActions(fixture.nativeElement).querySelector('.refetch-failed[role="status"]')!.textContent)
      .toContain('may be stale');
  });

  it('hides the four breakdown panels at zero open risk, keeping the killswitch and the metrics', async () => {
    const el = (await renderPage({ positions: [] })).nativeElement as HTMLElement;
    const display = (heading: string) =>
      el.querySelector<HTMLElement>(`sb-panel[heading="${heading}"]`)!.style.display;
    for (const heading of BREAKDOWN) expect(display(heading)).toBe('none');
    expect(display('Killswitch')).toBe('');
    expect(el.querySelector('.metrics')).not.toBeNull();
    expect(el.textContent).toContain('No open risk');
  });

  it('shows the breakdown panels once a position is open', async () => {
    const el = (await renderPage()).nativeElement as HTMLElement;
    for (const heading of BREAKDOWN) {
      expect(el.querySelector<HTMLElement>(`sb-panel[heading="${heading}"]`)!.style.display).toBe('');
    }
  });
});

describe('Risk KPI strip (v195 §5.2)', () => {
  it('holds open risk, cap headroom, top sector and max cluster, in that order', async () => {
    expect([...kpis(await renderPage()).keys()])
      .toEqual(['Open risk', 'Cap headroom', 'Top sector', 'Max cluster']);
  });

  it('shows open risk and cap headroom as money and % of account side by side', async () => {
    const tiles = kpis(await renderPage());
    expect(tiles.get('Open risk')!.value()).toBe('300 € · 3.00%');
    expect(tiles.get('Open risk')!.secondary()).toBe('cap 2,000 € · 20.00%');
    expect(tiles.get('Cap headroom')!.value()).toBe('1,700 € · 17.00%');
    expect(tiles.get('Cap headroom')!.tone()).toBe('neutral');
  });

  it('reads headroom over the cap as negative, with a true minus, never clamped', async () => {
    const tiles = kpis(await renderPage({ heat: { open_pct: 7.5, cap_pct: 6, utilisation_pct: 125 } }));
    expect(tiles.get('Cap headroom')!.value()).toBe('−150 € · −1.50%');
    expect(tiles.get('Cap headroom')!.tone()).toBe('neg');
  });

  it('never invents money when the /risk body has no balance', async () => {
    const tiles = kpis(await renderPage({}, null));
    expect(tiles.get('Open risk')!.value()).toBe('— · 3.00%');
    expect(tiles.get('Cap headroom')!.value()).toBe('— · 17.00%');
  });

  it("shows the /risk body's balance in the money half, not any other read", async () => {
    const tiles = kpis(await renderPage({}, 12_500));
    expect(tiles.get('Open risk')!.value()).toBe('375 € · 3.00%');
  });

  it('names the top sector with its risk in both units, and the largest cluster with its tickers', async () => {
    const tiles = kpis(await renderPage({
      sector_heat: [{ sector: 'Energy', heat_pct: 1 }, { sector: 'Technology', heat_pct: 2 }],
      clusters: [['XOM', 'CVX'], ['AAPL', 'MSFT', 'NVDA']],
    }));
    expect(tiles.get('Top sector')!.value()).toBe('Technology');
    expect(tiles.get('Top sector')!.secondary()).toBe('200 € · 2.00%');
    expect(tiles.get('Max cluster')!.value()).toBe('3 positions');
    expect(tiles.get('Max cluster')!.secondary()).toBe('AAPL · MSFT · NVDA');
  });

  it('says None for no cluster and leaves the sector absent when nothing is mapped', async () => {
    const tiles = kpis(await renderPage({ sector_heat: [], clusters: [] }));
    expect(tiles.get('Max cluster')!.value()).toBe('None');
    expect(tiles.get('Top sector')!.value()).toBeNull();
    expect(tiles.get('Top sector')!.secondary()).toBeNull();
  });

  it('explains every KPI in an About hint', async () => {
    const tiles = kpis(await renderPage());
    expect(tiles.get('Open risk')!.about()).toBe(RISK_KPI_ABOUT.openRisk);
    expect(tiles.get('Cap headroom')!.about()).toBe(RISK_KPI_ABOUT.headroom);
    expect(tiles.get('Top sector')!.about()).toBe(RISK_KPI_ABOUT.topSector);
    expect(tiles.get('Max cluster')!.about()).toBe(RISK_KPI_ABOUT.maxCluster);
  });
});

describe('Risk KPI helpers (v195 §5.2)', () => {
  it('picks the sector with the most heat, skipping unknown heat, first on a tie', () => {
    expect(topSectorOf([
      { sector: 'Energy', heat_pct: 1 }, { sector: 'Unknown', heat_pct: null },
      { sector: 'Technology', heat_pct: 2.5 }, { sector: 'Health', heat_pct: 2.5 },
    ])).toEqual({ sector: 'Technology', heat_pct: 2.5 });
    expect(topSectorOf([])).toBeNull();
    expect(topSectorOf([{ sector: 'Unknown', heat_pct: null }])).toBeNull();
  });

  it('picks the largest cluster, the first one on a tie', () => {
    const a = { index: 1, tickers: ['A', 'B'] };
    const b = { index: 2, tickers: ['C', 'D', 'E'] };
    const c = { index: 3, tickers: ['F', 'G', 'H'] };
    expect(largestCluster([a, b, c])).toBe(b);
    expect(largestCluster([])).toBeNull();
  });
});

describe('Resting orders helpers (v267)', () => {
  const brake = (over = {}) => ({ on: false, reason: null, at: null, streak: 0, entries: 'on', ...over });

  it('names the brake state, unreadable included', () => {
    expect([brakeStateText(null), brakeStateText(brake({ on: null })), brakeStateText(brake({ on: true })),
      brakeStateText(brake())]).toEqual(['Unavailable', 'Unavailable', 'BRAKE ENGAGED', 'Clear']);
  });

  it('says what new plans do in each state', () => {
    expect(extEntriesNote(brake({ entries: 'off', on: true }))).toContain('off by setting (EXT_ENTRIES)');
    expect(extEntriesNote(brake({ on: true }))).toContain('The brake stopped extended-hours entries');
    expect(extEntriesNote(brake({ on: null }))).toContain('the bot treats it as engaged');
    expect(extEntriesNote(brake())).toContain('New plans may rest in every live session (23h)');
    expect(extEntriesNote(null)).toContain('unavailable from this server');
  });

  it('details a trip, and a running streak while clear', () => {
    expect(brakeDetailText(brake({ on: true, streak: 4, reason: 'four in a row', at: null })))
      .toBe('4 outside-regular stop-outs in a row · Reason: four in a row');
    expect(brakeDetailText(brake({ streak: 1 }))).toBe('1 outside-regular stop-out in a row so far');
    expect(brakeDetailText(brake())).toBeNull();
  });

  it('leads an engaged detail with the trip time when there is one', () => {
    expect(brakeDetailText(brake({ on: true, streak: 4, at: '2026-12-08T07:14:00Z' }))).toContain('Tripped ');
  });

  it('prints issue heat with its resting share, and a dash for no figure', () => {
    expect(issueHeatNote(4.25, 1.25)).toBe('4.25% · 1.25% of it from resting plans');
    expect(issueHeatNote(null, 1.25)).toBe('— · 1.25% from resting plans');
    expect(issueHeatNote(undefined, undefined)).toBe('—');
  });
});

describe('Risk on sb-page, source (v195 Phase 4)', () => {
  const src = readFileSync(join(process.cwd(), 'src/app/workspaces/risk/risk.ts'), 'utf8');

  it('renders sb-page with the killswitch confirm on solid danger, and no section head', () => {
    expect(src).toContain('<sb-page>');
    expect(src).toContain('dangerVariant="danger"');
    expect(src).not.toContain('<sb-section-head');
    expect(src).not.toMatch(/import \{ SectionHead \}/);
  });

  it('never puts a slot attribute on an element inside a conditional', () => {
    // Each slot is one stable element; a conditional sits inside it.
    expect(src).not.toMatch(/@if \([^)]*\) \{\s*<[^>]*\bpage-(actions|scope|kpis|primary|secondary)\b/);
  });
});

/* -- v204 -- two clocks, per-panel snapshot age, lower bounds, unavailable reasons -- */

describe('Risk snapshot clocks and warnings (v204)', () => {
  const root = async (overrides: Partial<RiskData> = {}, extra: Provider[] = []) =>
    (await render({ ...SNAP, ...overrides }, extra)).nativeElement as HTMLElement;
  const withMeta = (missing_count: number) => ({ market_meta: { ...SNAP.market_meta!, missing_count } });
  const tile = (el: HTMLElement, label: string) =>
    [...el.querySelectorAll('sb-stat-tile')].find((t) => t.textContent?.includes(label))!;
  const panel = (el: HTMLElement, heading: string) => el.querySelector(`sb-panel[heading="${heading}"]`)!;

  it('labels its two clocks', async () => {
    const text = (await root()).querySelector('.clocks')!.textContent!;
    expect(text).toContain('FX rates as of Oct 29');
    expect(text).toContain('daily bars through Oct 28 close');
  });

  it('the FX clock reads HH:MM for a timed as-of', async () => {
    const el = await root({ fx_meta: { as_of: '2026-10-29T14:32:00', missing: [] } });
    expect(el.querySelector('[data-clock="fx"]')!.textContent).toContain('FX rates as of 14:32');
  });

  it('stale bars take the stale tone', async () => {
    const el = await root({ bars_meta: { ...SNAP.bars_meta!, stale_inputs: true } });
    expect(el.querySelector('[data-clock="bars"]')!.classList.contains('stale')).toBe(true);
    expect(el.querySelector('.clocks sb-market-value .mv')!.getAttribute('data-tone')).toBe('stale');
  });

  it('per-symbol bar dates show when they differ', async () => {
    const el = await root({ bars_meta: { ...SNAP.bars_meta!, per_symbol: { AAPL: '2026-10-28', 'SAP.DE': '2026-10-27' } } });
    const hint = el.querySelector('.clocks sb-hint') as HTMLElement;
    expect(hint).not.toBeNull();
    expect(hint.textContent).toContain('AAPL Oct 28 · SAP.DE Oct 27');
  });

  it('shows no per-symbol hint when every symbol shares a date', async () => {
    expect((await root()).querySelector('.clocks sb-hint')).toBeNull();
  });

  it('lists symbols with no daily bars and no FX rate', async () => {
    const el = await root({
      bars_meta: { ...SNAP.bars_meta!, missing: [{ symbol: 'XAUUSD', reason: 'spot_metal' }] },
      fx_meta: { as_of: '2026-10-29', missing: ['SAP.DE'] },
    });
    const text = el.querySelector('.clocks')!.textContent!;
    expect(text).toContain('no daily bars: XAUUSD');
    expect(text).toContain('no FX rate: SAP.DE');
  });

  it('risk panels carry the snapshot age', async () => {
    const el = await root();
    for (const heading of ['Portfolio heat', 'Risk metrics', 'Underlying-asset correlation']) {
      expect(panel(el, heading).querySelectorAll('sb-market-value').length).toBe(1);
    }
    expect(el.querySelectorAll('sb-freshness').length).toBe(0);
  });

  it('lower-bound note renders for a partial book', async () => {
    const el = await root({ lower_bound: ['metrics.distribution'], ...withMeta(1) });
    const shown = tile(el, 'VaR 95%').querySelector('.value, [class*="value"]')?.textContent?.trim() ?? '';
    expect(tile(el, 'VaR 95%').textContent).toContain(`≥ ${shown}, 1 position unpriced`);
    expect(tile(el, 'Sharpe').textContent).not.toContain('≥');
  });

  it('a closed-trade lower bound marks Sharpe and drawdown, not VaR', async () => {
    const el = await root({ lower_bound: ['metrics.closed'], ...withMeta(1) });
    expect(tile(el, 'Sharpe').textContent).toContain('≥');
    expect(tile(el, 'Max drawdown').textContent).toContain('≥');
    expect(tile(el, 'VaR 95%').textContent).not.toContain('≥');
  });

  it('a marked family with nothing unpriced keeps the tile secondary unchanged', async () => {
    const el = await root({ lower_bound: ['metrics.closed'], ...withMeta(0) });
    expect(tile(el, 'Max drawdown').textContent).not.toContain('≥');
    expect(tile(el, 'Max drawdown').textContent).not.toContain('unpriced');
  });

  it('an unavailable beta is never marked a lower bound', async () => {
    const el = await root({
      lower_bound: ['metrics.distribution'], ...withMeta(1),
      availability: { ...AVAILABILITY, beta_spy: 'zero_variance' } as unknown as RiskAvailability,
      metrics: { ...DEFAULT_METRICS, beta_spy: { value: null, n: 118 } } as unknown as RiskMetrics,
    });
    const text = tile(el, 'Beta vs').textContent!;
    expect(text).toContain('unavailable: benchmark did not move');
    expect(text).not.toContain('≥');
  });

  it('marked correlation and clusters panels show the incomplete note', async () => {
    const el = await root({ lower_bound: ['correlation', 'clusters'], ...withMeta(2) });
    const notes = [...el.querySelectorAll('sb-incomplete-note')].filter((n) => !n.closest('.clocks'));
    expect(notes.length).toBe(2);
    for (const note of notes) expect(note.textContent).toContain('incomplete: 2 positions unpriced');
  });

  it('null correlation reads unavailable with its reason, never 0', async () => {
    const el = await root({
      correlation: { labels: ['AAPL', 'MSFT'], values: null, reason: 'insufficient_overlap' } as RiskData['correlation'],
    });
    expect(el.textContent).toContain('Correlation unavailable: fewer than 2 overlapping bars');
    expect(el.querySelector('sb-matrix')).toBeNull();
  });

  it('zero-variance beta reads unavailable, never 0', async () => {
    const el = await root({
      availability: { ...AVAILABILITY, beta_spy: 'zero_variance' } as unknown as RiskAvailability,
      metrics: { ...DEFAULT_METRICS, beta_spy: { value: null, n: 118 } } as unknown as RiskMetrics,
    });
    expect(tile(el, 'Beta vs').textContent).toContain('unavailable: benchmark did not move');
  });

  it('drawdown is shown against the account', async () => {
    const el = await root({
      metrics: { ...DEFAULT_METRICS, max_drawdown_amount: { value: 1_200, n: 782, fx_missing_count: 0 } },
    });
    expect(tile(el, 'Max drawdown').textContent).toContain('12.00% of account');
  });

  it('money drawdown carries the P&L basis', async () => {
    const el = await root();
    expect(el.querySelector('.metrics sb-pnl-basis')!.textContent!.trim()).toBe('pre-tax, before modelled frictions');
  });

  it('Refresh asks for the position tickers and the risk snapshot', async () => {
    const { live, provider } = fakeLive();
    const base = { trade_id: 't', strategy: 'VWAP', shares: 1, entry: 100, stop_loss: 95, risk_pct: 1 };
    const el = await root({
      positions: [{ ...base, trade_id: 'a', ticker: 'MSFT' }, { ...base, trade_id: 'b', ticker: 'NVDA' }],
    }, [provider]);
    (el.querySelector('sb-market-refresh button') as HTMLButtonElement).click();
    expect(live.requestRefresh).toHaveBeenCalledWith(['MSFT', 'NVDA'], ['risk']);
  });

  it('an older server without meta renders no clock', async () => {
    const el = (await render()).nativeElement as HTMLElement;
    expect(el.querySelector('.clocks')).toBeNull();
  });
});

/* -- v207 -- a viewer sees the killswitch state and cannot change it ----- */

describe('Risk for a viewer (v207)', () => {
  beforeAll(() => installDialogPolyfill());
  const panel = (el: HTMLElement) => el.querySelector('sb-panel[heading="Killswitch"]')!;

  it('gives the admin Engage and the pointer to it (unchanged)', async () => {
    const el = (await renderPage()).nativeElement as HTMLElement;
    expect(headerActions(el).querySelector('.kill-actions button[data-action="killswitch"]')).not.toBeNull();
    expect(panel(el).querySelector('.kill-where')).not.toBeNull();
  });

  it('hides Engage and Release from a viewer and keeps the state', async () => {
    role = 'viewer';
    for (const on of [false, true]) {
      const el = (await renderPage({ killswitch: { on, reason: null, at: null, availability: OK } }))
        .nativeElement as HTMLElement;
      expect(el.querySelector('.kill-actions')).toBeNull();
      expect(el.querySelector('button[data-action="killswitch"]')).toBeNull();
      expect(headerActions(el).querySelectorAll('button')).toHaveLength(0);
      expect(panel(el).textContent).toContain(on ? 'ENGAGED' : 'Clear');
      expect(panel(el).querySelector('.kill-where')).toBeNull();
    }
  });

  it('never tells a viewer to choose an action in the unknown state', async () => {
    const unknown = { killswitch: { on: null, reason: null, at: null, availability: OK } };
    const adminText = panel((await renderPage(unknown)).nativeElement as HTMLElement).textContent!;
    expect(adminText).toContain('Choose an explicit action if needed.');
    role = 'viewer';
    const viewerText = panel((await renderPage(unknown)).nativeElement as HTMLElement).textContent!;
    expect(viewerText).toContain('Current killswitch state is unavailable.');
    expect(viewerText).not.toContain('Choose an explicit action');
  });

  it('leaves the shell KillswitchChip rendered for a viewer: a read-only link, not a control', () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [provideZonelessChangeDetection(), provideRouter([]), provideHttpClient(), provideHttpClientTesting()],
    });
    signInAs('viewer');
    const chip = TestBed.createComponent(KillswitchChip);
    chip.componentRef.setInput('on', false);
    chip.detectChanges();
    const link = (chip.nativeElement as HTMLElement).querySelector('a')!;
    expect(link.textContent!.trim()).toBe('Armed');
    expect(link.getAttribute('href')).toBe('/risk');
    expect((chip.nativeElement as HTMLElement).querySelector('button')).toBeNull();
  });
});

/* Spec v256 §1 "List insert" / "List remove": a live table opts in. */
describeRowMotionContract('Risk', () => ({
  source: readFileSync(join(process.cwd(), 'src/app/workspaces/risk/risk.ts'), 'utf8'),
}));
