import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Provider, provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, convertToParamMap, provideRouter } from '@angular/router';
import { describe, expect, it } from 'vitest';

import { authInterceptor, errorInterceptor, loadingInterceptor } from '../../api/interceptors';
import { LedgerRow, ResearchLedger, StrategyRow } from '../../api/models';
import { ResearchStore, filtersFromParams } from '../../stores/research.store';
import { installDialogPolyfill } from '../../testing/dialog-polyfill';
import { RouteTitleService } from '../../routing/route-title.service';
import { DISCLAIMER, Research, VERDICT_TONE } from './research';
import { ViewportService } from '../../ui/breakpoints';
import { viewportStub } from '../../ui/testing/viewport-stub';
import { compactKeys, drawerKeys, openRowDrawer, phoneViewport } from '../../ui/data-table/testing/reachability';

/* The page is a renderer over ResearchStore, so these tests look at what a
 * reader sees: which rows, how a missing figure and a missing record read,
 * what the q-value is said to be, and that the filters are the URL. */

const row = (over: Partial<LedgerRow>): LedgerRow => ({
  id: 'x', date: '2026-10-01', hypothesis: 'A gate', instrument: 'v2', n: 100, exp_r: 0.1,
  p: 0.04, verdict: 'FAIL', record: 'docs/superpowers/results/x.md', q: 0.08,
  record_exists: true, record_kind: 'results', ...over,
});

const LEDGER: ResearchLedger = {
  rows: [
    row({ id: 'e33-avwap', date: '2026-07-26', hypothesis: 'AVWAP levels', instrument: 'v1', n: null, exp_r: null, p: null, q: null, verdict: 'FAIL', record: 'docs/superpowers/plans/implemented/v35.md', record_exists: false, record_kind: 'plans' }),
    row({ id: 'v136-rs', date: '2026-10-06', hypothesis: 'RS gate lift', n: 120, exp_r: 0.12, p: 0.03, q: 0.06, verdict: 'PASS' }),
    row({ id: 'v140-screen', date: '2026-10-08', hypothesis: 'Idea screen', instrument: 'screen-v1', verdict: 'SCREEN-FAIL' }),
  ],
  q_family_m: 2,
  verdicts: ['PASS', 'FAIL', 'SCREEN-FAIL'],
  instruments: ['v1', 'v2', 'screen-v1'],
};

const strategy = (over: Partial<StrategyRow>): StrategyRow => ({
  strategy: 'RSI', status: 'VALIDATED', n: 80, win_rate: 55, expectancy_r: 0.21,
  window: '2024-01..2025-06', run_date: '2026-08-01', live_n: 12, live_wr: 50,
  delta_vs_oos: -5, decayed: false, evidence_decay: 'fresh', gate_description: null,
  win_rate_series: [], ...over,
});

const REGISTRY = [strategy({}), strategy({ strategy: 'EMA', status: 'WEAK', run_date: '2026-07-15', window: '2023-01..2024-06' })];

function create(
  ledger: ResearchLedger = LEDGER,
  registry: StrategyRow[] = REGISTRY,
  extra: Provider[] = [],
): { fixture: ComponentFixture<Research>; store: InstanceType<typeof ResearchStore>; router: Router } {
  // The row drawer is a real <dialog>; jsdom has no showModal()/close().
  installDialogPolyfill();
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideRouter([]),
      provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
      provideHttpClientTesting(),
      ResearchStore, ...extra,
    ],
  });
  const fixture = TestBed.createComponent(Research);
  const store = TestBed.inject(ResearchStore);
  const http = TestBed.inject(HttpTestingController);
  store.load();
  http.expectOne('/api/v1/research/ledger').flush(ledger);
  http.expectOne('/api/v1/analytics/registry').flush({ registry });
  fixture.detectChanges();
  return { fixture, store, router: TestBed.inject(Router) };
}

const text = (fixture: ComponentFixture<Research>): string =>
  (fixture.nativeElement as HTMLElement).textContent?.replace(/\s+/g, ' ') ?? '';

const tables = (fixture: ComponentFixture<Research>): HTMLElement[] =>
  Array.from((fixture.nativeElement as HTMLElement).querySelectorAll<HTMLElement>('sb-data-table'));

describe('Research', () => {
  it('lists the ledger newest first, with an em dash for a figure that was not recorded', () => {
    const { fixture } = create();
    const ledger = tables(fixture)[1].textContent ?? '';
    expect(ledger.indexOf('v140-screen')).toBeLessThan(ledger.indexOf('v136-rs'));
    expect(ledger.indexOf('v136-rs')).toBeLessThan(ledger.indexOf('e33-avwap'));
    expect(ledger).toContain('—');
    expect(ledger).not.toContain('null');
  });

  it('shows the registry with the tier, its run date and window, and WEAK muted', () => {
    const { fixture } = create();
    const registry = tables(fixture)[0];
    expect(registry.textContent).toContain('2026-08-01');
    expect(registry.textContent).toContain('2024-01..2025-06');
    const chips = Array.from(registry.querySelectorAll('sb-chip'));
    expect(chips.map((chip) => chip.textContent?.trim())).toEqual(['VALIDATED', 'WEAK']);
    expect(chips[0].innerHTML).not.toEqual(chips[1].innerHTML.replace('WEAK', 'VALIDATED'));
    expect(text(fixture)).toContain('Figures in R, pre-tax.');
  });

  it('says so when no strategy has a registry entry', () => {
    const { fixture } = create(LEDGER, []);
    expect(text(fixture)).toContain('No strategy has a registry entry');
  });

  it('offers one toggle per server verdict, each with its count, as pressed secondary buttons (v277 §2.1)', () => {
    const { fixture } = create();
    const toggles = Array.from((fixture.nativeElement as HTMLElement).querySelectorAll<HTMLButtonElement>('button.verdict'));
    expect(toggles.map((t) => t.textContent?.replace(/\s+/g, ' ').trim()))
      .toEqual(['PASS 1', 'FAIL 1', 'SCREEN-FAIL 1']);
    for (const toggle of toggles) {
      expect(toggle.classList.contains('secondary')).toBe(true);
      expect(toggle.classList.contains('chip')).toBe(false);
      expect(toggle.getAttribute('aria-pressed')).toBe('false');
    }
  });

  it('writes a verdict toggle to the URL, and the URL filters the rows', async () => {
    const { fixture, store, router } = create();
    const fail = Array.from((fixture.nativeElement as HTMLElement).querySelectorAll<HTMLButtonElement>('button.verdict'))
      .find((chip) => chip.textContent?.includes('FAIL') && !chip.textContent.includes('SCREEN'))!;
    fail.click();
    await fixture.whenStable();
    expect(router.url).toContain('verdict=FAIL');

    // What the route resolver does with that URL.
    store.hydrate(filtersFromParams(convertToParamMap({ verdict: 'FAIL', instrument: 'v1', q: 'avwap' })));
    fixture.detectChanges();
    const ledger = tables(fixture)[1].textContent ?? '';
    expect(ledger).toContain('e33-avwap');
    expect(ledger).not.toContain('v136-rs');
    expect(fail.getAttribute('aria-pressed')).toBe('true');
    expect(fail.classList.contains('pressed')).toBe(true);
  });

  it('says what the q-value is, and over how many rows, in the drawer', () => {
    const { fixture, store } = create();
    store.select('v136-rs');
    fixture.detectChanges();
    const page = text(fixture);
    expect(page).toContain('reported, never gating — BH over all 2 ledger rows with a p-value, mixing instruments; filters do not change it');
    expect(page).toContain('window and method: see record');
    expect(page).toContain('docs/superpowers/results/x.md');
    expect(page).not.toContain('not in this deploy');
  });

  it('strikes through a record that is not in this deploy', () => {
    const { fixture, store } = create();
    store.select('e33-avwap');
    fixture.detectChanges();
    const record = (fixture.nativeElement as HTMLElement).querySelector('code.record')!;
    expect(record.classList.contains('missing')).toBe(true);
    expect(text(fixture)).toContain('not in this deploy');
  });

  it('carries the fixed footer and the read-only note', () => {
    const { fixture } = create();
    expect(text(fixture)).toContain(DISCLAIMER);
    expect(text(fixture)).toContain('this page never edits it');
  });
});

describe('VERDICT_TONE', () => {
  it('colours the v173 override verdicts by how the measurement came out', () => {
    expect(VERDICT_TONE['SAVED']).toBe('good');
    expect(VERDICT_TONE['COST']).toBe('bad');
    expect(VERDICT_TONE['INCONCLUSIVE']).toBe('neutral');
    expect(VERDICT_TONE['PASS']).toBe('good');          // the existing entries are untouched
    expect(VERDICT_TONE['SCREEN-UNDERPOWERED']).toBe('muted');
  });
});

describe('Research on a phone (v179 §3.1, §6b.2)', () => {
  it('keeps the badge tier on line 1 and evidence freshness on the registry row (badge floor)', () => {
    const { fixture } = create(LEDGER, REGISTRY, [phoneViewport()]);
    const rows = tables(fixture)[0].querySelectorAll('li.compact-row');
    const weakTier = rows[1].querySelector('.line1 > [data-col="status"]')!.textContent!;
    expect(weakTier).toContain('WEAK');
    expect(weakTier).toContain('2026-07-15');
    expect(rows[0].querySelector('.line2 > [data-col="evidence_decay"]')!.textContent).toContain('fresh');
  });

  it('reaches every registry column through its own row drawer, with no detail link', () => {
    const { fixture } = create(LEDGER, REGISTRY, [phoneViewport()]);
    const registry = tables(fixture)[0];
    openRowDrawer(registry);
    fixture.detectChanges();
    expect([...compactKeys(registry), ...drawerKeys(registry)].sort())
      .toEqual(['evidence_decay', 'expectancy_r', 'live_n', 'n', 'status', 'strategy']);
    expect(registry.querySelector('a.drawer-detail-link')).toBeNull();
  });

  it('sends a ledger tap to its own store drawer only -- one tap, one drawer (§6a.4)', () => {
    const { fixture, store } = create(LEDGER, REGISTRY, [phoneViewport()]);
    const ledger = tables(fixture)[1];
    openRowDrawer(ledger);
    fixture.detectChanges();
    const selected = store.selected()!;
    expect(selected).not.toBeNull();
    expect(ledger.querySelector('sb-drawer.row-drawer')).toBeNull();

    // Reachability (§7.5): the compact row, plus the store drawer's labels,
    // plus its heading (the id).
    const page = fixture.nativeElement as HTMLElement;
    expect(page.querySelector('sb-drawer:not(.row-drawer) h2')!.textContent!.trim()).toBe(selected.id);
    const labels = [...page.querySelectorAll('dl.detail dt')].map((dt) => dt.textContent!.trim());
    const HEADERS: Record<string, string> = {
      date: 'Date', hypothesis: 'Hypothesis', instrument: 'Instrument', n: 'N', exp_r: 'ExpR', p: 'p', q: 'q', verdict: 'Verdict',
    };
    const reached = new Set([...compactKeys(ledger), 'id']);
    for (const [key, label] of Object.entries(HEADERS)) if (labels.includes(label)) reached.add(key);
    expect([...reached].sort()).toEqual(['date', 'exp_r', 'hypothesis', 'id', 'instrument', 'n', 'p', 'q', 'verdict']);
  });
});

/* -- v195 Phase 4 -- Research on sb-page ------------------------------------ */

describe('Research on sb-page (v195 Phase 4)', () => {
  it('renders the route title as the one h1, from sb-page', () => {
    const { fixture } = create();
    TestBed.inject(RouteTitleService).set('Research', 'Every pre-registration and its verdict');
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelectorAll('h1')).toHaveLength(1);
    expect(el.querySelector('sb-page h1.title')!.textContent!.trim()).toBe('Research');
  });

  it('keeps the registry above the ledger and the footer last, in one primary element', () => {
    const { fixture } = create();
    const primary = (fixture.nativeElement as HTMLElement).querySelector('sb-page [page-primary] .research-body')!;
    const text = primary.textContent ?? '';
    expect(text.indexOf('Strategy registry')).toBeLessThan(text.indexOf('Pre-registration ledger'));
    expect(primary.lastElementChild!.classList).toContain('disclaimer');
    expect(primary.querySelectorAll('sb-data-table')).toHaveLength(2);
  });

  it('keeps the row drawer in the split host, with no header action or scope bar', () => {
    const { fixture } = create();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('sb-page sb-split-host.research-split sb-drawer')).not.toBeNull();
    expect(el.querySelector('[page-actions]')).toBeNull();
    expect(el.querySelector('[page-scope]')).toBeNull();
  });
});

describe('Research ledger detail in sb-split-host (v254 §1.3)', () => {
  it('steps the ledger detail with ‹ › and writes it back to the store', () => {
    const { fixture, store } = create();
    const ids = store.visible().map((row) => row.id);
    store.select(ids[0]);
    fixture.detectChanges();
    TestBed.tick();
    const drawer = (fixture.nativeElement as HTMLElement).querySelector('sb-split-host.research-split sb-drawer')!;
    expect(drawer.querySelector('header h2')!.textContent!.trim()).toBe(ids[0]);
    drawer.querySelector<HTMLButtonElement>('.step-next')!.click();
    TestBed.tick();
    expect(store.selected()!.id).toBe(ids[1]);
    expect(drawer.querySelector('dl.detail')).not.toBeNull();
  });

  it('clears the store selection when the host closes', () => {
    const { fixture, store } = create();
    store.select('v136-rs');
    fixture.detectChanges();
    TestBed.tick();
    (fixture.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('sb-split-host.research-split sb-drawer .close')!.click();
    TestBed.tick();
    expect(store.selected()).toBeNull();
  });

  it('does not carry "Copied" to the next row, even one with the same record path', () => {
    const { fixture, store } = create();
    store.select('v136-rs');
    fixture.detectChanges();
    TestBed.tick();
    const drawer = (fixture.nativeElement as HTMLElement).querySelector('sb-split-host.research-split sb-drawer')!;
    const copy = () => drawer.querySelector<HTMLButtonElement>('dl.detail button')!;
    copy().click();
    TestBed.tick();
    expect(copy().textContent!.trim()).toBe('Copied');
    store.select('v140-screen');
    TestBed.tick();
    expect(copy().textContent!.trim()).toBe('Copy path');
  });
});

describe('Research ledger filters as chips and Clear all (v277 §2.3)', () => {
  const SM: Provider = { provide: ViewportService, useValue: viewportStub('sm') };
  /** At sm the verdicts stay in the row; instrument and search are hidden. */
  function filtered() {
    const made = create(LEDGER, REGISTRY, [SM]);
    made.store.hydrate(filtersFromParams(convertToParamMap({ verdict: 'FAIL', instrument: 'v1', q: 'avwap' })));
    made.fixture.detectChanges();
    const el = made.fixture.nativeElement as HTMLElement;
    const chips = () => [...el.querySelectorAll<HTMLButtonElement>('sb-toolbar .toolbar-chips .filter-chip')];
    return { ...made, el, chips };
  }

  it('names the hidden instrument and search as chips, and counts all three filters', () => {
    const { el, chips } = filtered();
    expect(chips().map((chip) => chip.textContent!.trim())).toEqual(['Instrument: v1', 'Search: avwap']);
    expect(el.querySelector('.toolbar-sheet-button')!.textContent!.trim()).toBe('More filters (2)');
    expect(el.querySelector('sb-toolbar > .toolbar-summary .toolbar-active')!.textContent!.trim()).toBe('3 active');
  });

  /** The same, with the URL already carrying the filters, so "gone" and "kept" both mean something. */
  async function filteredUrl() {
    const made = filtered();
    await made.router.navigateByUrl('/?verdict=FAIL&instrument=v1&q=avwap');
    for (const param of ['verdict=FAIL', 'instrument=v1', 'q=avwap']) expect(made.router.url).toContain(param);
    return made;
  }

  it('removes one filter from the URL with its chip and keeps the others', async () => {
    const { fixture, router, chips } = await filteredUrl();
    chips()[0].click();
    await fixture.whenStable();
    expect(router.url).not.toContain('instrument=');
    expect(router.url).toContain('verdict=FAIL');
    expect(router.url).toContain('q=avwap');
  });

  it('removes the search with its own chip and keeps verdict and instrument', async () => {
    const { fixture, router, chips } = await filteredUrl();
    chips()[1].click();
    await fixture.whenStable();
    expect(router.url).not.toContain('q=');
    expect(router.url).toContain('verdict=FAIL');
    expect(router.url).toContain('instrument=v1');
  });

  it('clears every ledger filter from the URL in one click', async () => {
    const { fixture, router, el } = await filteredUrl();
    el.querySelector<HTMLButtonElement>('sb-toolbar > .toolbar-summary .toolbar-clear')!.click();
    await fixture.whenStable();
    expect(router.url).not.toContain('verdict=');
    expect(router.url).not.toContain('instrument=');
    expect(router.url).not.toContain('q=');
  });

  it('shows no summary while the ledger is unfiltered', () => {
    const { fixture } = create();
    expect((fixture.nativeElement as HTMLElement).querySelector('sb-toolbar .toolbar-summary, sb-toolbar .toolbar-chips')).toBeNull();
  });
});
