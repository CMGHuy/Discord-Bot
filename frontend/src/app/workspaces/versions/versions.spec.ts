import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { describe, expect, it } from 'vitest';

import {
  authInterceptor,
  errorInterceptor,
  loadingInterceptor,
} from '../../api/interceptors';
import { VersionHistory } from '../../api/models';
import { componentCss } from '../../ui/testing/component-css';
import { Versions } from './versions';
import { VersionsStore } from '../../stores/versions.store';
import { RouteTitleService } from '../../routing/route-title.service';
import { describeFirstLoadStatesContract } from '../../../testing/first-load-states.contract';

/* The Versions page's one structural guarantee: an open-ended component
 * count costs vertical space, never horizontal. Chips wrap and lanes stack
 * by CSS, but a comment cannot enforce that property -- only a narrow host
 * with more components than the matrix could ever have represented can. */

/** Six components, one of them arriving late. The point is the count: this is
 *  three times what the matrix could represent at all, and the assertion is
 *  that it costs vertical space only. */
const SIX: VersionHistory = {
  generated_at: '2026-08-15 07:00:00 UTC',
  basis: 'Versions observed together in VERSION.json.',
  live: { ui: '2.0.0', bot: '1.1.2', worker: '0.3.0', schema: '4', api: '1.0.0', cron: '0.9.1' },
  stale: false,
  components: ['ui', 'bot', 'worker', 'schema', 'api', 'cron'],
  current: { ui: '2.0.0', bot: '1.1.2', worker: '0.3.0', schema: '4', api: '1.0.0', cron: '0.9.1' },
  releases: [
    { date: '2026-07-01', last_seen: '2026-07-09', commit: 'b1', subject: 'start',
      versions: { ui: '1.0.0', bot: '1.0.0', worker: null, schema: null, api: null, cron: null },
      changed: ['ui', 'bot'] },
    { date: '2026-07-10', last_seen: '2026-08-15', commit: 'b2', subject: 'the rest arrive',
      versions: { ui: '2.0.0', bot: '1.1.2', worker: '0.3.0', schema: '4', api: '1.0.0', cron: '0.9.1' },
      changed: ['ui', 'bot', 'worker', 'schema', 'api', 'cron'] },
  ],
};

/** Two components, one bump -- small enough that hover assertions in later
 *  tests can name an exact expected version instead of picking through SIX. */
const PAIRED: VersionHistory = {
  generated_at: '2026-08-15 07:00:00 UTC',
  basis: 'Versions observed together in VERSION.json.',
  live: { ui: '1.2.0', bot: '1.1.2' },
  stale: false,
  components: ['ui', 'bot'],
  current: { ui: '1.2.0', bot: '1.1.2' },
  releases: [
    { date: '2026-07-01', last_seen: '2026-07-04', commit: 'a1', subject: 'first',
      versions: { ui: '1.0.0', bot: '1.0.0' }, changed: ['ui', 'bot'] },
    { date: '2026-07-05', last_seen: '2026-07-31', commit: 'a2', subject: 'ui bumps',
      versions: { ui: '1.2.0', bot: '1.1.2' }, changed: ['ui', 'bot'] },
  ],
};

/** Stand the component up and answer its one request. Each test gets its
 *  own TestBed, same reasoning as the store spec's `seed()`: a fresh
 *  module per test is cheap here and avoids state leaking between cases. */
function seed(payload: VersionHistory): ComponentFixture<Versions> {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
      provideHttpClientTesting(),
      VersionsStore,
    ],
  });
  const fixture = TestBed.createComponent(Versions);
  TestBed.inject(VersionsStore).load();
  TestBed.inject(HttpTestingController).expectOne('/api/v1/versions').flush(payload);
  return fixture;
}

function seedUnflushed(): { fixture: ComponentFixture<Versions>; backend: HttpTestingController } {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideHttpClient(withInterceptors([authInterceptor, errorInterceptor, loadingInterceptor])),
      provideHttpClientTesting(),
      VersionsStore,
    ],
  });
  const fixture = TestBed.createComponent(Versions);
  TestBed.inject(VersionsStore).load();
  const backend = TestBed.inject(HttpTestingController);
  return { fixture, backend };
}

describe('Versions', () => {
  it('names the hatched lane and the bracket in a visible legend, not in titles (v194 A3)', async () => {
    const fixture = seed(PAIRED);
    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelector('.absent[title], .bracket[title]')).toBeNull();
    const legend = el.querySelector('.lane-legend')!.textContent!.replace(/\s+/g, ' ');
    expect(legend).toContain('did not exist yet');
    expect(legend).toContain('the releases listed below');
  });

  it('uses the shared timeline and gives unknown provenance a truthful label', async () => {
    const fixture = seed(PAIRED);
    await fixture.whenStable();
    fixture.detectChanges();
    const host = fixture.nativeElement as HTMLElement;
    expect(host.querySelector('sb-timeline')).not.toBeNull();
    expect(host.textContent).toContain('No tagged range');
  });
  it('labels release telemetry as measured or inferred rather than presenting it as an unqualified fact', async () => {
    const fixture = seed({ ...PAIRED, releases: [{ ...PAIRED.releases[0], telemetry: {
      uptime_pct: null, error_rate: null, median_scan_sec: 42, n_days: 3, source: 'marker',
    } }] });
    await fixture.whenStable();
    fixture.detectChanges();
    const host = fixture.nativeElement as HTMLElement;
    expect(host.querySelector('.release-meta')!.textContent).toContain('measured');
    expect(host.querySelector('.telemetry-cards')!.textContent).toContain('42.0s');
  });
  it('does not widen when components are added', async () => {
    const fixture = seed(SIX);
    // A narrow host is the real test: the page must fit the container it is
    // given, not merely fit on a wide screen.
    fixture.nativeElement.style.width = '640px';
    await fixture.whenStable();
    fixture.detectChanges();

    const host = fixture.nativeElement as HTMLElement;
    expect(host.scrollWidth).toBeLessThanOrEqual(host.clientWidth);
  });

  it('puts the "now" tick first, matching the flipped axis', async () => {
    const fixture = seed(SIX);
    await fixture.whenStable();
    fixture.detectChanges();

    const ticks = (fixture.nativeElement as HTMLElement).querySelectorAll('.ticks span');
    expect(ticks).toHaveLength(2);
    expect(ticks[0].classList.contains('now')).toBe(true);
    expect(ticks[1].classList.contains('now')).toBe(false);
  });

  it('marks "now" with the up icon, not a text triangle (v240 §4)', async () => {
    const fixture = seed(SIX);
    await fixture.whenStable();
    fixture.detectChanges();

    const now = (fixture.nativeElement as HTMLElement).querySelector('.ticks .now')!;
    const icon = now.querySelector(':scope > sb-icon')!;
    expect(icon.querySelector('svg path')!.getAttribute('d')).toBe('M6 15l6-6 6 6');
    // Decorative: "now" names it. An unset title would tooltip "Move up".
    expect(icon.getAttribute('title')).toBe('');
    expect(icon.querySelector('svg')!.getAttribute('aria-hidden')).toBe('true');
    expect(now.textContent).not.toContain('▲');
    expect(now.textContent!.replace(/\s+/g, ' ').trim()).toMatch(/\S now$/);
  });

  it('flushes the absent region against the trailing (oldest) edge', async () => {
    const fixture = seed(SIX);
    await fixture.whenStable();
    fixture.detectChanges();

    // 'worker' is one of SIX's late arrivals, so it has an absent region.
    const absent = (fixture.nativeElement as HTMLElement).querySelector('.absent') as HTMLElement;
    expect(absent).toBeTruthy();
    const leftPct = parseFloat(absent.style.left);
    const widthPct = parseFloat(absent.style.width);
    // Its trailing edge must sit flush at 100% -- the flipped axis's oldest
    // end -- regardless of the exact dates in the fixture.
    expect(leftPct + widthPct).toBeCloseTo(100, 1);
  });

  it('shows paired versions on hover, worded "paired with" not "compatible", and dims everything except the matching time slice', async () => {
    const fixture = seed(PAIRED);
    await fixture.whenStable();
    fixture.detectChanges();

    const host = fixture.nativeElement as HTMLElement;
    // components: ['ui', 'bot'] -- the ui lane renders first, so this is
    // its current timeline block (ui 1.2.0, closed by release a2).
    const current = host.querySelector('.timeline-block.current') as HTMLButtonElement;
    current.dispatchEvent(new Event('pointerenter'));
    fixture.detectChanges();

    const tooltip = host.querySelector('.tooltip');
    expect(tooltip?.textContent).toContain('ui 1.2.0');
    expect(tooltip?.textContent).toContain('paired with: bot 1.1.2');
    expect(tooltip?.textContent).not.toContain('compatible');

    // Two real dim rectangles flank the hovered segment's own geometry --
    // same fractions, not a hand-rederived copy -- leaving exactly its own
    // left/width undimmed in between (v54 Task 24: replaced a single
    // element's 9999px-spread shadow trick with real, gate-visible
    // geometry).
    const dims = host.querySelectorAll('.dim');
    expect(dims).toHaveLength(2);
    const segLeft = parseFloat(current.style.left);
    const segWidth = parseFloat(current.style.width);
    expect(parseFloat((dims[0] as HTMLElement).style.left)).toBeCloseTo(0, 5);
    expect(parseFloat((dims[0] as HTMLElement).style.width)).toBeCloseTo(segLeft, 5);
    expect(parseFloat((dims[1] as HTMLElement).style.left)).toBeCloseTo(segLeft + segWidth, 5);
    expect(parseFloat((dims[1] as HTMLElement).style.width)).toBeCloseTo(100 - segLeft - segWidth, 5);

    current.dispatchEvent(new Event('pointerleave'));
    fixture.detectChanges();
    expect(host.querySelector('.tooltip')).toBeNull();
    expect(host.querySelectorAll('.dim')).toHaveLength(0);
  });

  it('puts "Running now" in the chip row, on the chips\' text baseline (v179 §3.4)', async () => {
    const fixture = seed(PAIRED);
    await fixture.whenStable();
    fixture.detectChanges();
    const row = (fixture.nativeElement as HTMLElement).querySelector('sb-control-row.headline .row')!;
    expect(row.firstElementChild?.classList).toContain('label');
    expect(row.firstElementChild?.textContent?.trim()).toBe('Running now');
    expect(row.querySelectorAll('button.chip').length).toBeGreaterThan(0);
    const src = readFileSync(join(process.cwd(), 'src/app/workspaces/versions/versions.ts'), 'utf8');
    expect(src).not.toMatch(/<div class="headline">/);
    const srcCss = componentCss('app/workspaces/versions/versions.ts');
    expect(srcCss).not.toBe('');
    expect(srcCss).not.toMatch(/\.headline\s*\{[^}]*display:\s*flex/);
  });

  it('filters with pressed secondary buttons and draws the timeline as plain blocks (v277 §2.1)', async () => {
    const fixture = seed(PAIRED);
    await fixture.whenStable();
    fixture.detectChanges();
    const host = fixture.nativeElement as HTMLElement;

    const chip = host.querySelector<HTMLButtonElement>('sb-control-row.headline button.chip')!;
    expect(chip.classList.contains('secondary')).toBe(true);
    expect(chip.getAttribute('aria-pressed')).toBe('false');
    chip.click();
    fixture.detectChanges();
    expect(chip.getAttribute('aria-pressed')).toBe('true');
    expect(chip.classList.contains('pressed')).toBe(true);

    // The same filter presses the release cards' chips that carry it, and no other.
    const moved = [...host.querySelectorAll<HTMLButtonElement>('.release-card button.chip.moved')];
    const carries = (b: HTMLButtonElement) => b.textContent!.includes(chip.querySelector('strong')!.textContent!)
      && b.textContent!.trim().startsWith(chip.textContent!.trim().split(' ')[0]);
    expect(moved.filter(carries).length).toBeGreaterThan(0);
    for (const button of moved) expect(button.getAttribute('aria-pressed')).toBe(String(carries(button)));

    const blocks = [...host.querySelectorAll<HTMLButtonElement>('.timeline-block')];
    expect(blocks.length).toBeGreaterThan(0);
    for (const block of blocks) {
      expect(block.tagName).toBe('BUTTON');
      expect(block.hasAttribute('sb-button')).toBe(false);
      expect(block.getAttribute('aria-label')).toMatch(/, filter$/);
    }
    expect(host.querySelectorAll('.timeline-block.current').length).toBeGreaterThan(0);
    expect(host.querySelector('.segment')).toBeNull();

    const src = readFileSync(join(process.cwd(), 'src/app/workspaces/versions/versions.ts'), 'utf8');
    expect(src).not.toMatch(/variant="(chip|segment)"/);
    const css = componentCss('app/workspaces/versions/versions.ts');
    expect(css).not.toMatch(/\.chip\.on\b/);
    expect(css).toMatch(/\.timeline-block:focus-visible\s*\{[^}]*outline:/);
  });
});

describeFirstLoadStatesContract('Versions', () => {
  const { fixture, backend } = seedUnflushed();
  return {
    fixture,
    failFirstLoad: async () => {
      backend
        .expectOne('/api/v1/versions')
        .flush({ error: { code: 'unavailable', message: 'nope' } }, { status: 503, statusText: 'x' });
      await fixture.whenStable();
    },
  };
});

describe('Versions states', () => {
  it('shows the no-data-yet empty state, not a spinner, when no history is recorded', async () => {
    const { fixture, backend } = seedUnflushed();
    fixture.detectChanges();
    backend.expectOne('/api/v1/versions').flush({
      generated_at: null,
      basis: null,
      live: {},
      stale: false,
      components: [],
      current: {},
      releases: [],
    } satisfies VersionHistory);
    await fixture.whenStable();
    fixture.detectChanges();

    const el = fixture.nativeElement as HTMLElement;
    expect(el.textContent).toContain('No version history');
    expect(el.querySelector('.skeleton')).toBeNull();
  });
});

/* -- v95 D5 -- lane rail width and the strip's scroll affordance ---------- */

describe('Versions lane rail', () => {
  const src = componentCss('app/workspaces/versions/versions.ts');

  it('expresses the rail width once', () => {
    // 4.5rem appeared in five rules; changing one and missing the others
    // slides the brackets, legend or ticks off the lanes. Only the --lane-w
    // declaration itself may still spell out the literal value -- every
    // consumer reads the token.
    expect(src).toMatch(/--lane-w:\s*4\.5rem/);
    const consumers = src.match(
      /(?:\.lane-name|\.bracket-row|\.overlay-row|\.legend|\.ticks)\s*\{[^}]*\}/gs,
    ) ?? [];
    expect(consumers.length).toBeGreaterThan(0);
    for (const rule of consumers) {
      expect(rule).not.toMatch(/4\.5rem/);
    }
  });

  it('narrows the rail below sm rather than clipping the track', () => {
    expect(src).toMatch(/@media\s*\(\s*max-width:\s*639px\s*\)[\s\S]*--lane-w:/);
  });

  it('gives the strip a scroll affordance instead of hiding overflow', () => {
    const strip = src.match(/\.strip\s*\{[^}]*\}/s)?.[0] ?? '';
    expect(strip).not.toBe('');
    expect(strip).not.toMatch(/overflow:\s*hidden/);
  });
});

describe('Versions telemetry line on one baseline (v179 layout audit)', () => {
  const src = componentCss('app/workspaces/versions/versions.ts');

  it('sets the 13px figures and the 11px N= count on the text baseline', () => {
    expect(src.match(/\.telemetry-cards\s*\{[^}]*\}/)![0]).toMatch(/align-items:\s*baseline/);
  });
});

/* -- v195 Phase 4 -- Versions on sb-page ------------------------------------ */

describe('Versions on sb-page (v195 Phase 4)', () => {
  it('renders the route title as the one h1, from sb-page', async () => {
    const fixture = seed(SIX);
    TestBed.inject(RouteTitleService).set('Versions', "What's deployed, and when it changed");
    fixture.detectChanges();
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    expect(el.querySelectorAll('h1')).toHaveLength(1);
    expect(el.querySelector('sb-page h1.title')!.textContent!.trim()).toBe('Versions');
    expect(el.querySelector('sb-section-head')).toBeNull();
  });

  it('puts the stale-history notice at the header right, and only when stale', async () => {
    const stale = seed({ ...SIX, stale: true });
    stale.detectChanges();
    await stale.whenStable();
    const actions = (stale.nativeElement as HTMLElement).querySelector('sb-page [page-actions]')!;
    expect(actions.textContent).toContain('History not regenerated');
    expect(actions.querySelector('.not-regenerated sb-icon.glyph')).not.toBeNull();
    expect(actions.querySelector('code')!.textContent).toContain('build_version_matrix.py');

    const fresh = seed(SIX);
    fresh.detectChanges();
    await fresh.whenStable();
    expect((fresh.nativeElement as HTMLElement).querySelector('sb-page [page-actions] .stale')).toBeNull();
  });

  it('keeps the timeline and its pager in one primary element, with no scope bar', async () => {
    const fixture = seed(SIX);
    fixture.detectChanges();
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    const primary = el.querySelector('sb-page [page-primary]')!;
    expect(primary.tagName.toLowerCase()).toBe('sb-async');
    expect(primary.querySelector('sb-timeline')).not.toBeNull();
    expect(primary.querySelector('sb-pagination')).not.toBeNull();
    expect(el.querySelector('[page-scope]')).toBeNull();
  });
});
