import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { beforeEach, describe, expect, it } from 'vitest';

import { AnalyticsPartials } from '../../../api/models';
import { AnalyticsStore } from '../../../stores/analytics.store';
import { PreferencesStore } from '../../../stores/preferences.store';
import {
  PartialsTab, funnelRows, givebackBins, kpiTiles, ladderRows, monthTrend,
  rText, runnerWaterfall, splitRows, touchRows, holdGroups,
} from './partials';
import { PARTIALS_FIXTURE, RUNNER_ENDINGS_EMPTY } from './partials.fixture';
import { RunnerEndings } from './runner-endings';
import { Hint } from '../../../ui/hint';
import { componentCss, ruleBody } from '../../../ui/testing/component-css';
import { PERFORMANCE_CAVEAT } from '../../../ui/stat-tile';

function render(payload: AnalyticsPartials | null, error: string | null = null) {
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      { provide: AnalyticsStore, useValue: { partials: signal(payload), partialsError: signal(error), reload: () => {} } },
      { provide: PreferencesStore, useValue: { values: () => ({}) } },
    ],
  });
  const fixture = TestBed.createComponent(PartialsTab);
  fixture.detectChanges();
  return { fixture, el: fixture.nativeElement as HTMLElement };
}

/** The text of the sb-hint whose aria label is `label` (A4 audit). */
function hintText(fixture: ComponentFixture<unknown>, label: string): string {
  const hint = fixture.debugElement
    .queryAll(By.directive(Hint))
    .map((debug) => debug.componentInstance as Hint)
    .find((h) => h.label() === label);
  if (!hint) throw new Error(`no sb-hint labelled "${label}"`);
  return hint.text();
}

describe('PartialsTab hint copy (A4 audit)', () => {
  beforeEach(() => TestBed.resetTestingModule());

  it('the three ExpR panels state the paper, gross, pre-tax basis', () => {
    const { fixture } = render(PARTIALS_FIXTURE);
    for (const title of ['Does the runner pay?', 'TP2 ladder', 'Split what-if']) {
      expect(hintText(fixture, `${title} definition`), title).toContain(PERFORMANCE_CAVEAT);
    }
  });

  it('shows no (i) button on any panel; each of the eight titles carries its own tooltip', () => {
    const { el } = render(PARTIALS_FIXTURE);
    expect(el.querySelectorAll('sb-panel-header sb-hint button')).toHaveLength(0);
    const titles = [...el.querySelectorAll('sb-panel-header h2.tip')];
    expect(titles).toHaveLength(8);
    for (const title of titles) {
      expect(title.getAttribute('tabindex')).toBe('0');
      expect(title.closest('.heading')!.querySelector('[role="tooltip"]')!.textContent!.trim()).not.toBe('');
    }
  });
});

describe('partials helpers', () => {
  it('leads the KPI row with the five figures, the hero marked', () => {
    const tiles = kpiTiles(PARTIALS_FIXTURE);
    expect(tiles.map((t) => t.label)).toEqual(
      ['TP1 rate', 'TP1 → TP2', 'Runner beat all-out', 'Mean runner ΔR', 'Median TP1 → exit']);
    expect(tiles.filter((t) => t.hero).map((t) => [t.value, t.sample, t.tone])).toEqual([['80.0%', 5, 'pos']]);
    expect(tiles[3].value).toBe('+0.32R');
  });

  it('draws the funnel as a share of filled trades, keeping each count', () => {
    expect(funnelRows(PARTIALS_FIXTURE).map((r) => [r.label, r.value, r.n])).toEqual([
      ['Filled', 100, 8], ['Hit TP1', 75, 6], ['Runner closed', 62.5, 5], ['Hit TP2', 12.5, 1]]);
  });

  it('builds the waterfall from all-out to actual ExpR', () => {
    const [allOut, runner] = runnerWaterfall(PARTIALS_FIXTURE);
    expect(allOut).toEqual({ label: 'All-out at TP1', value: 2 });
    expect(runner.value).toBeCloseTo(0.324, 6);
  });

  it('draws one ladder bar per TP2 level, then the actual setup', () => {
    expect(ladderRows(PARTIALS_FIXTURE)).toEqual([
      { label: 'TP2 at 1.5R', value: 1.75, n: 4 }, { label: 'TP2 at 2.0R', value: 2, n: 4 },
      { label: 'TP2 at 2.5R', value: 2.25, n: 4 }, { label: 'TP2 at 3.0R', value: 2.2175, n: 4 },
      { label: 'TP2 at 4.0R', value: 2.3425, n: 4 }, { label: 'Actual', value: 2.324, n: 5 }]);
    expect(touchRows(PARTIALS_FIXTURE).map((r) => [r.label, r.value])).toEqual([
      ['1.5R', 100], ['2.0R', 100], ['2.5R', 100], ['3.0R', 50], ['4.0R', 25]]);
  });

  it('labels the split rows by the share taken at TP1', () => {
    expect(splitRows(PARTIALS_FIXTURE).map((r) => r.label)).toEqual(['33% at TP1', '50% at TP1', '67% at TP1']);
  });

  it('bins giveback in half-R steps, keeping empty bins between', () => {
    expect(givebackBins([0.2, 1.26, 0.6, 0.4])).toEqual([
      { label: '0.0–0.5R', count: 2 }, { label: '0.5–1.0R', count: 1 }, { label: '1.0–1.5R', count: 1 }]);
    expect(givebackBins([])).toEqual([]);
  });

  it('keeps the hold stage name apart from its IQR, so the plot can draw them on two lines (v277)', () => {
    expect(holdGroups(PARTIALS_FIXTURE).map((g) => [g.label, g.figure])).toEqual([
      ['Entry → TP1', 'IQR 2–2'], ['TP1 → exit', 'IQR 2–2'], ['Entry → exit', 'IQR 4–4']]);
  });

  it('trends the hero figure by month', () => {
    expect(monthTrend(PARTIALS_FIXTURE.breakdowns.month)[0].points).toEqual([
      { date: '2026-09-01', value: 75 }, { date: '2026-10-01', value: 80 }]);
  });
});

describe('PartialsTab', () => {
  beforeEach(() => TestBed.resetTestingModule());

  it('renders every panel from one payload, hero first among the KPIs', () => {
    const { el } = render(PARTIALS_FIXTURE);
    expect(el.querySelector('sb-line-chart')).toBeNull();            // ladder is a bar list
    expect(el.querySelectorAll('sb-stat-tile')).toHaveLength(5);
    expect(el.querySelector('.tile.hero')?.textContent).toContain('Runner beat all-out');
    for (const selector of ['sb-runner-endings', 'sb-waterfall', 'sb-histogram', 'sb-strip-plot', 'sb-segmented']) {
      expect(el.querySelector(selector)).not.toBeNull();
    }
    expect(el.querySelector('sb-waterfall text.unit')?.textContent).toBe('ExpR (R)');
    expect(el.querySelector('sb-strip-plot text.unit')?.textContent).toBe('sessions held');
    expect(el.querySelector('sb-share-bar')).toBeNull();
    expect(el.textContent).not.toContain('Runner outcome mix');
    expect(el.querySelector('.footer')?.textContent).toContain('1 closed runners without a price path');
    expect(el.querySelector('.footer')?.textContent).toContain('not a gate');
  });

  it('dims thin breakdown rows and switches dimension in place', () => {
    const { fixture, el } = render(PARTIALS_FIXTURE);
    expect(el.querySelectorAll('.breakdown tr.thin')).toHaveLength(2);           // MACD and RSI, both N < 10
    (fixture.componentInstance as PartialsTab).dimension.set('month');
    fixture.detectChanges();
    const rows = [...el.querySelectorAll('.breakdown tbody tr')];
    expect(rows.map((r) => r.classList.contains('thin'))).toEqual([false, true]);
    expect(el.querySelectorAll('sb-line-chart')).toHaveLength(1);    // the month trend only
  });

  it('shows the empty state when the scope holds no partial trade', () => {
    const empty = { ...PARTIALS_FIXTURE, population: { filled: 3, partial: 0, unreadable: 0 } };
    const { el } = render(empty);
    expect(el.querySelector('sb-empty-state')).not.toBeNull();
    expect(el.querySelector('sb-stat-tile')).toBeNull();
  });

  it('shows its own error with a retry', () => {
    const { el } = render(null, 'boom');
    expect(el.querySelector('sb-panel-error')).not.toBeNull();
  });
});

describe('partials.ts breakpoints', () => {
  it('uses only declared breakpoint values in width queries', () => {
    const srcCss = componentCss('app/workspaces/analytics/tabs/partials.ts');
    const allowed = new Set(['639', '1023', '1439', '1919', '640', '1024', '1440', '1920']);
    const widths = [...srcCss.matchAll(/\(\s*(?:max|min)-width:\s*(\d+)px\s*\)/g)].map((m) => m[1]);
    expect(widths.length).toBeGreaterThan(0);
    expect(widths.filter((w) => !allowed.has(w))).toEqual([]);
  });
});

describe('partials.ts never widens the page (v179 §2.1, §6b.7)', () => {
  const src = readFileSync(join(process.cwd(), 'src/app/workspaces/analytics/tabs/partials.ts'), 'utf8');
  const srcCss = componentCss('app/workspaces/analytics/tabs/partials.ts');

  beforeEach(() => TestBed.resetTestingModule());

  it('sizes its one column to the tab, not to its widest child', () => {
    expect(ruleBody(srcCss, ':host')).toBe('display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--space-14);');
  });

  it('keeps the phone panel track shrinkable', () => {
    expect(srcCss).toMatch(/@media \(max-width:\s*639px\)\s*\{\s*\.panels\s*\{\s*grid-template-columns:\s*minmax\(0,\s*1fr\);?\s*\}\s*\}/);
    expect(srcCss).not.toMatch(/\.panels\s*\{\s*grid-template-columns:\s*1fr;?\s*\}/);
  });

  it('scrolls the seven-column breakdown table inside its panel', () => {
    expect(src).toContain('<div class="table-scroll"><table class="breakdown">');
    expect(ruleBody(srcCss, '.table-scroll')).toBe('overflow-x: auto; max-width: 100%;');
  });

  it('keeps every breakdown column when scrolling', () => {
    const { el } = render(PARTIALS_FIXTURE);
    expect([...el.querySelectorAll('.breakdown thead th')]).toHaveLength(7);
  });
});

describe('rText', () => {
  it('signs a loss with the true minus, keeps zero and a gain', () => {
    expect(rText(-0.3)).toBe('−0.30R');
    expect(rText(-0.3)).not.toContain('-');
    // v240 Decision 10: a zero, or a value that rounds to zero, has no sign.
    expect(rText(0)).toBe('0.00R');
    expect(rText(-0.004)).toBe('0.00R');
    expect(rText(0.004)).toBe('0.00R');
    expect(rText(0.32)).toBe('+0.32R');
    expect(rText(null)).toBe('—');
  });
});

describe('PartialsTab Runner endings (v219)', () => {
  beforeEach(() => TestBed.resetTestingModule());

  it('hosts the section in a wide panel with the payload block and the tab threshold', () => {
    const { fixture, el } = render(PARTIALS_FIXTURE);
    const host = fixture.debugElement.query(By.directive(RunnerEndings)).componentInstance as RunnerEndings;
    expect(host.block()).toBe(PARTIALS_FIXTURE.runner_endings);
    expect(host.thinN()).toBe(10);
    expect(el.querySelector('sb-runner-endings')?.closest('sb-panel')?.classList.contains('wide')).toBe(true);
    expect(hintText(fixture, 'Runner endings definition')).toContain('R, before commissions and tax.');
  });

  it('keeps every half panel paired: Runner endings after the first pair, Giveback wide', () => {
    const { el } = render(PARTIALS_FIXTURE);
    const panels = [...el.querySelectorAll('.panels > sb-panel')];
    const title = (p: Element) => p.querySelector('sb-panel-header')?.getAttribute('title')
      ?? p.querySelector('sb-panel-header h2, sb-panel-header h3')?.textContent?.trim();
    const wide = panels.map((p) => p.classList.contains('wide'));
    expect(wide).toEqual([false, false, true, false, false, true, true, true]);
    expect(panels[2].querySelector('sb-runner-endings')).not.toBeNull();
    expect(panels[5].querySelector('sb-histogram')).not.toBeNull();
    expect(title(panels[1])).toContain('Does the runner pay?');
  });

  it('says how many closed runners the Giveback strip left out', () => {
    const { fixture } = render(PARTIALS_FIXTURE);
    const texts = fixture.debugElement.queryAll(By.directive(Hint))
      .map((d) => d.componentInstance as Hint).filter((h) => h.label() === 'Giveback definition').map((h) => h.text());
    expect(texts.some((t) => t.includes('2 closed runners left out'))).toBe(true);
  });

  it('renders all-open runners as measured zeros, not an error or the empty state', () => {
    const { el } = render({ ...PARTIALS_FIXTURE, runner_endings: RUNNER_ENDINGS_EMPTY });
    expect(el.querySelector('sb-panel-error')).toBeNull();
    expect(el.querySelector('sb-empty-state')).toBeNull();
    expect([...el.querySelectorAll('sb-runner-endings .card-share')].map((c) => c.textContent?.trim()))
      .toEqual(['—', '—', '—', '—']);
  });
});
