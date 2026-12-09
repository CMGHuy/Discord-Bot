import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { authInterceptor, errorInterceptor, loadingInterceptor } from '../../api/interceptors';
import { EventProviderRow, EventsSummary } from '../../api/models';
import { EventRange, SystemStore } from '../../stores/system.store';
import { componentCss } from '../../ui/testing/component-css';
import {
  EVENTS_SINCE, EventsTab, TOP_ERRORS_TABLE, emptyText, errorShare, isEmptySummary, partialText, serviceHits, sourceShares,
} from './events-tab';

const EMPTY: EventsSummary = {
  files: [], files_failed: [], lines_skipped: 0, providers: [], ratelimits: [], budget_failed_open: [],
  freshness: { scans: 0, age_s_p50: null, age_s_p95: null, by_source: {}, missing: 0 },
  scan: { scans: 0, duration_s_p50: null, duration_s_p90: null, phases: [] },
  latency: { signal_to_post_s: { n: 0, p50: null, p90: null }, touch_to_detect_s: { n: 0, p50: null, p90: null } },
  errors: [],
};
const SUMMARY: EventsSummary = {
  ...EMPTY,
  files: ['2026-12-03', '2026-12-02'],
  providers: [
    { provider: 'alpaca', kind: 'bars', calls: 12, latency_ms_p50: 210, latency_ms_p95: 480, outcomes: { ok: 11, error: 1 } },
    { provider: 'yfinance', kind: 'quotes', calls: 0, latency_ms_p50: null, latency_ms_p95: null, outcomes: {} },
  ],
  ratelimits: [
    { service: 'discord', endpoint: 'POST /channels/{id}/messages', hits: 2 },
    { service: 'discord', endpoint: 'PATCH /channels/{id}', hits: 1 },
  ],
  freshness: { scans: 4, age_s_p50: null, age_s_p95: null, by_source: { alpaca: 300, yfinance: 100 }, missing: 6 },
  scan: { scans: 4, duration_s_p50: 61.2, duration_s_p90: 75, phases: [] },
  latency: { signal_to_post_s: { n: 3, p50: 70.1, p90: 88 }, touch_to_detect_s: { n: 0, p50: null, p90: null } },
};

interface Mounted { fixture: ComponentFixture<EventsTab>; el: HTMLElement; backend: HttpTestingController }

async function settle(fixture: ComponentFixture<EventsTab>): Promise<void> {
  fixture.detectChanges(); await fixture.whenStable(); fixture.detectChanges();
}

async function mount(range: EventRange = 1): Promise<Mounted> {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({ providers: [
    provideZonelessChangeDetection(),
    provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
    provideHttpClientTesting(), SystemStore,
  ] });
  const fixture = TestBed.createComponent(EventsTab);
  fixture.componentRef.setInput('range', range);
  await settle(fixture);
  return { fixture, el: fixture.nativeElement as HTMLElement, backend: TestBed.inject(HttpTestingController) };
}

const pending = (backend: HttpTestingController, days: string) => backend.expectOne(
  (r) => r.url === '/api/v1/system/events/summary' && r.params.get('days') === days);

async function loaded(summary: EventsSummary, range: EventRange = 1): Promise<Mounted> {
  const m = await mount(range);
  pending(m.backend, String(range)).flush(summary);
  await settle(m.fixture);
  return m;
}

const fig = (el: HTMLElement, card: string, key: string) =>
  el.querySelector(`[data-card="${card}"] [data-fig="${key}"] dd`)!;
const figText = (el: HTMLElement, card: string, key: string) => fig(el, card, key).textContent!.trim();
const isNa = (el: HTMLElement, card: string, key: string) =>
  fig(el, card, key).querySelector('.na.muted')?.textContent!.trim() === 'n/a';

describe('EventsTab display helpers (v261)', () => {
  const row = (outcomes: EventProviderRow['outcomes'], calls: number): EventProviderRow =>
    ({ provider: 'p', kind: 'bars', calls, latency_ms_p50: null, latency_ms_p95: null, outcomes });

  it('counts error, timeout and ratelimited as errors, never empty, and has no share without calls', () => {
    expect(errorShare(row({ ok: 3, empty: 5, timeout: 1, ratelimited: 1 }, 10))).toBe(20);
    expect(errorShare(row({}, 0))).toBeNull();
  });

  it('shares sources of the summed count and gives none for an empty map', () => {
    expect(sourceShares({ alpaca: 300, yfinance: 100 })).toEqual([
      { source: 'alpaca', pct: 75 }, { source: 'yfinance', pct: 25 }]);
    expect(sourceShares({})).toEqual([]);
    expect(sourceShares({ alpaca: 0 })).toEqual([]);
  });

  it('lists the three services first, zero included, then any other', () => {
    expect(serviceHits([{ service: 'telegram', endpoint: 'x', hits: 1 },
      { service: 'discord', endpoint: 'a', hits: 2 }, { service: 'discord', endpoint: 'b', hits: 1 }]))
      .toEqual([{ service: 'alpaca', hits: 0 }, { service: 'yfinance', hits: 0 },
        { service: 'discord', hits: 3 }, { service: 'telegram', hits: 1 }]);
  });

  it('writes the partial footer only when something was skipped or unreadable', () => {
    expect(partialText(SUMMARY)).toBeNull();
    expect(partialText({ ...SUMMARY, lines_skipped: 2, files_failed: ['2026-12-01'] }))
      .toBe('2 files read · 2 lines skipped · 1 file unreadable');
    expect(partialText({ ...EMPTY, files: ['2026-12-03'], lines_skipped: 1 }))
      .toBe('1 file read · 1 line skipped · 0 files unreadable');
  });

  it('is empty only when no file was read and none failed', () => {
    expect(isEmptySummary(EMPTY)).toBe(true);
    expect(isEmptySummary({ ...EMPTY, files_failed: ['2026-12-01'] })).toBe(false);
    expect(emptyText('2026-12-08')).toBe('No events in this range. Weekends write none. Events start on 2026-12-08.');
    expect(emptyText(null)).toBe('No events in this range. Weekends write none. Events start on the day v261 ships.');
  });
});

describe('EventsTab (v261)', () => {
  it('shows four skeleton cards while the summary is pending', async () => {
    const { el } = await mount();
    expect(el.querySelector('.cards')!.getAttribute('aria-busy')).toBe('true');
    expect(el.querySelectorAll('.card.skeleton')).toHaveLength(4);
  });

  it('renders the four cards in order with the range in the Providers subtitle', async () => {
    const { el } = await loaded(SUMMARY, 5);
    expect([...el.querySelectorAll('sb-panel.card h2')].map((h) => h.textContent!.trim()))
      .toEqual(['Providers', 'Rate limits', 'Freshness', 'Latency']);
    expect(el.querySelector('[data-card="providers"] .card-sub')!.textContent!.trim()).toBe('from event files, 5d');
  });

  it('shows calls, latency in ms and the error share per provider, and n/a for no data', async () => {
    const { el } = await loaded(SUMMARY);
    const prov = (key: string, f: string) =>
      el.querySelector(`[data-provider="${key}"] [data-fig="${f}"] dd`)!;
    expect(prov('alpaca:bars', 'calls').textContent!.trim()).toBe('12');
    expect(prov('alpaca:bars', 'p50').textContent!.trim()).toBe('210 ms');
    expect(prov('alpaca:bars', 'p95').textContent!.trim()).toBe('480 ms');
    expect(prov('alpaca:bars', 'errors').textContent!.trim()).toBe('8.3%');
    expect(prov('yfinance:quotes', 'p50').querySelector('.na.muted')!.textContent!.trim()).toBe('n/a');
    expect(prov('yfinance:quotes', 'errors').textContent!.trim()).toBe('n/a');
  });

  it('sums rate-limit hits per service and shows zero as a calm none', async () => {
    const { el } = await loaded(SUMMARY);
    expect(figText(el, 'ratelimits', 'discord')).toBe('3');
    expect(fig(el, 'ratelimits', 'alpaca').querySelector('.calm.muted')!.textContent!.trim()).toBe('none');
    expect(figText(el, 'ratelimits', 'yfinance')).toBe('none');
  });

  it('shows quote age as n/a, the share by source and missing as a count', async () => {
    const { el } = await loaded(SUMMARY);
    expect(isNa(el, 'freshness', 'age-p50')).toBe(true);
    expect(isNa(el, 'freshness', 'age-p95')).toBe(true);
    expect(figText(el, 'freshness', 'share-alpaca')).toBe('75.0%');
    expect(figText(el, 'freshness', 'share-yfinance')).toBe('25.0%');
    expect(figText(el, 'freshness', 'missing')).toBe('6');
  });

  it('shows every Freshness figure as n/a, never 0, when no scan reported quotes', async () => {
    const { el } = await loaded({ ...SUMMARY, freshness: EMPTY.freshness });
    for (const key of ['age-p50', 'age-p95', 'share', 'missing']) expect(isNa(el, 'freshness', key), key).toBe(true);
  });

  it('shows scan, signal-to-post and touch-to-detect in seconds, touch-to-detect n/a', async () => {
    const { el } = await loaded(SUMMARY);
    expect(figText(el, 'latency', 'scan-p50')).toBe('61.2 s');
    expect(figText(el, 'latency', 'scan-p90')).toBe('75.0 s');
    expect(figText(el, 'latency', 'post-p50')).toBe('70.1 s');
    expect(figText(el, 'latency', 'post-p90')).toBe('88.0 s');
    expect(isNa(el, 'latency', 'detect-p50')).toBe(true);
    expect(isNa(el, 'latency', 'detect-p90')).toBe(true);
  });

  it('says no events, and why, for an empty range', async () => {
    const { el } = await loaded(EMPTY);
    expect(el.querySelector('.empty')!.textContent!.trim()).toBe(emptyText(EVENTS_SINCE));
    expect(el.querySelector('sb-panel.card')).toBeNull();
  });

  it('keeps the cards and names the unreadable files when every file failed', async () => {
    const { el } = await loaded({ ...EMPTY, files_failed: ['2026-12-01'] });
    expect(el.querySelector('p.empty')).toBeNull();
    expect(el.querySelectorAll('sb-panel.card')).toHaveLength(4);
    expect(el.querySelector('.partial.muted')!.textContent!.trim())
      .toBe('0 files read · 0 lines skipped · 1 file unreadable');
  });

  it('shows no partial footer on a clean read', async () => {
    expect((await loaded(SUMMARY)).el.querySelector('.partial')).toBeNull();
  });

  it('shows the short message with a Retry that reloads the same range', async () => {
    const { fixture, el, backend } = await mount(5);
    pending(backend, '5').flush({ error: { code: 'unavailable', message: 'Could not read the event files' } },
      { status: 500, statusText: 'Internal Server Error' });
    await settle(fixture);
    const error = el.querySelector('sb-panel-error')!;
    expect(error.textContent).toContain('Could not read the event files');
    error.querySelector<HTMLButtonElement>('button')!.click();
    await settle(fixture);
    pending(backend, '5').flush(SUMMARY);
    await settle(fixture);
    expect(el.querySelector('sb-panel-error')).toBeNull();
  });

  it('offers the range as a labelled radiogroup and emits the pick without loading itself', async () => {
    const { fixture, el, backend } = await loaded(SUMMARY, 5);
    const group = el.querySelector('[role="radiogroup"]')!;
    expect(group.getAttribute('aria-label')).toBe('Event range');
    const radios = [...group.querySelectorAll<HTMLButtonElement>('[role="radio"]')];
    expect(radios.map((r) => r.textContent!.trim())).toEqual(['1d', '5d', '10d']);
    expect(radios.map((r) => r.getAttribute('aria-checked'))).toEqual(['false', 'true', 'false']);
    const picked: EventRange[] = [];
    fixture.componentInstance.rangeChange.subscribe((r) => picked.push(r));
    radios[2].click();
    group.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
    expect(picked).toEqual([10, 5]);
    backend.expectNone((r) => r.url === '/api/v1/system/events/summary');
  });

  it('loads again when the range input changes and on Refresh, and never on its own', async () => {
    const { fixture, el, backend } = await loaded(SUMMARY, 1);
    fixture.componentRef.setInput('range', 10);
    await settle(fixture);
    pending(backend, '10').flush(SUMMARY);
    await settle(fixture);
    el.querySelector<HTMLButtonElement>('button[data-action="refresh"]')!.click();
    await settle(fixture);
    pending(backend, '10').flush(SUMMARY);
    await settle(fixture);
    backend.expectNone((r) => r.url === '/api/v1/system/events/summary');
  });
});

const errorRow = (i: number) => ({
  exc_type: i === 0 ? 'ConnectionResetError' : `Error${i}`,
  logger: i === 0 ? `swingbot.core.marketdata.providers.${'very_long_module_name_'.repeat(5)}router` : `swingbot.m${i}`,
  message: 'boom', count: 20 - i,
  first_seen: '2026-12-03T14:30:00+00:00', last_seen: '2026-12-03T15:02:11+00:00',
});
const TEN = { ...SUMMARY, errors: Array.from({ length: 10 }, (_, i) => errorRow(i)) };

describe('EventsTab top errors (v261)', () => {
  afterEach(() => vi.restoreAllMocks());
  const at = (width: number) => vi.spyOn(window, 'innerWidth', 'get').mockReturnValue(width);

  it('keeps its table id', () => {
    expect(TOP_ERRORS_TABLE).toBe('system-events-top-errors');
  });

  for (const width of [1440, 768]) {
    it(`shows all ten rows with no pager at ${width}px`, async () => {
      at(width);
      const { el } = await loaded(TEN);
      const table = el.querySelector('[data-card="errors"] sb-data-table')!;
      expect([...table.querySelectorAll('th')].map((th) => th.textContent!.trim()))
        .toEqual(['Type', 'Logger', 'Count', 'Last seen']);
      expect(table.querySelectorAll('tbody tr')).toHaveLength(10);
      expect(table.querySelector('sb-pagination')).toBeNull();
      expect(table.querySelector('tbody tr')!.textContent).toContain('ConnectionResetError');
    });
  }

  it('pages five per page on a phone with the pager, as label/value rows that open nothing', async () => {
    at(390);
    const { fixture, el } = await loaded(TEN);
    const table = el.querySelector('[data-card="errors"] sb-data-table')!;
    const rows = table.querySelectorAll('.compact-row');
    expect(rows).toHaveLength(5);
    expect(table.querySelector('sb-pagination')).toBeTruthy();
    expect([...rows[0].querySelectorAll('.cell-label')].map((l) => l.textContent!.trim()))
      .toEqual(['Type', 'Count', 'Logger', 'Last seen']);
    expect(rows[0].textContent).toContain('ConnectionResetError');
    expect(el.classList).toContain('phone');
    rows[0].querySelector<HTMLButtonElement>('button')!.click();
    await settle(fixture);
    expect(el.querySelector('.row-drawer')).toBeNull();
  });

  it('wraps a long logger name rather than widening the row', async () => {
    at(390);
    const { el } = await loaded(TEN);
    const wrap = [...el.querySelectorAll('[data-card="errors"] .wrap')]
      .find((w) => w.textContent!.includes('very_long_module_name_'))!;
    expect(wrap).toBeTruthy();
    expect(componentCss('app/workspaces/system/events-tab.ts'))
      .toMatch(/\.wrap \{[^}]*overflow-wrap: anywhere/);
  });

  it('says so when the range has events but no errors', async () => {
    at(1440);
    const { el } = await loaded(SUMMARY);
    expect(el.querySelector('[data-card="errors"]')!.textContent).toContain('No errors in this range.');
  });
});

describe('EventsTab grid follows the tab body (v261)', () => {
  const CSS = componentCss('app/workspaces/system/events-tab.ts');

  it('is a size container and steps 1 → 2 → 4 columns on its own width', () => {
    expect(CSS).toMatch(/:host \{[^}]*container-type: inline-size/);
    expect(CSS).toMatch(/@container events \(min-width: 640px\) \{\s*\.cards \{[^}]*repeat\(2, minmax\(0, 1fr\)\)/);
    expect(CSS).toMatch(/@container events \(min-width: 880px\) \{\s*\.cards \{[^}]*repeat\(4, minmax\(0, 1fr\)\)/);
    expect(CSS).toMatch(/\.cards \{[^}]*grid-template-columns: minmax\(0, 1fr\)/);
  });

  it('never keys the grid on the viewport', () => {
    expect(CSS).not.toMatch(/@media[^{]*px/);
  });
});
