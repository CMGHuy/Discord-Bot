import { provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { RthCfPayload } from '../../../api/models';
import { AnalyticsStore } from '../../../stores/analytics.store';
import { PreferencesStore } from '../../../stores/preferences.store';
import { componentCss, ruleBody } from '../../../ui/testing/component-css';
import { RTH_CF_DECIDED, RTH_CF_EMPTY, RTH_CF_FIXTURE } from './rth-cf.fixture';
import { RthCfTab, compareRows, footerLine, sessionRows, verdictLine } from './rth-cf';

function render(payload: RthCfPayload | null, error: string | null = null) {
  const reload = vi.fn();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      { provide: AnalyticsStore, useValue: { rthCf: signal(payload), rthCfError: signal(error), reload } },
      { provide: PreferencesStore, useValue: { values: () => ({}) } },
    ],
  });
  const fixture = TestBed.createComponent(RthCfTab);
  fixture.detectChanges();
  return { el: fixture.nativeElement as HTMLElement, reload };
}

describe('RthCfTab helpers (v267 spec § 8)', () => {
  it('compares the arms measure by measure: win rate as a percentage, dollars at $100 per R', () => {
    const rows = compareRows(RTH_CF_FIXTURE.summary.live, RTH_CF_FIXTURE.summary.cf);
    expect(rows.map((r) => r.metric)).toEqual(
      ['ExpR', 'Win rate', 'Filled / N', 'At $100 risk per trade', 'Worst loss', 'Max drawdown']);
    expect(rows.map((r) => [r.live, r.cf])).toEqual([
      ['+0.13R', '+0.24R'], ['50.0%', '66.7%'], ['2 / 3', '3 / 3'], ['+40 USD', '+73 USD'],
      ['−1.60R', '−1.07R'], ['1.60R', '1.07R'],
    ]);
  });

  it('prints a missing figure as a dash, never as zero', () => {
    const rows = compareRows(RTH_CF_EMPTY.summary.live, RTH_CF_EMPTY.summary.cf);
    expect(rows.find((r) => r.metric === 'ExpR')).toMatchObject({ live: '—', cf: '—' });
    expect(rows.find((r) => r.metric === 'Win rate')).toMatchObject({ live: '—', cf: '—' });
  });

  it('orders sessions through the trading day, whatever order the server sent', () => {
    const rows = sessionRows(RTH_CF_FIXTURE.summary.by_fill_session);
    expect(rows.map((r) => r.session)).toEqual(['Overnight', 'Regular', 'Not filled']);
    expect(rows[0]).toMatchObject({ n: 1, liveExpR: '−1.60R', cfExpR: '−1.07R', liveWin: '0.0%', cfWin: '0.0%' });
    expect(rows[2].liveWin).toBe('—');
    expect(sessionRows({})).toEqual([]);
  });

  it('keeps a session label it does not know, after the known ones', () => {
    const split = RTH_CF_FIXTURE.summary.by_fill_session;
    expect(sessionRows({ ...split, closed: split.regular } as never).map((r) => r.session))
      .toEqual(['Overnight', 'Regular', 'Not filled', 'closed']);
  });

  it('says pending until N is reached, then the verdict with its CI', () => {
    expect(verdictLine(RTH_CF_FIXTURE.decisive))
      .toBe('Decisive test: 1 of 100 eligible pairs. The verdict is read once, at 100.');
    expect(verdictLine(RTH_CF_DECIDED.decisive)).toBe('Verdict: switch extended-hours entries off — 23h minus RTH '
      + '−0.46R per plan, 95% CI −0.71R to −0.20R, 100 pairs over 14 weeks.');
    expect(verdictLine({ ...RTH_CF_DECIDED.decisive, verdict: 'stay', ci_high: 0.1 }))
      .toMatch(/^Verdict: keep extended-hours entries — /);
  });

  it('counts waiting, sampled and unpriced pairs and states the net basis', () => {
    expect(footerLine(RTH_CF_FIXTURE)).toBe('3 complete pairs · 1 waiting · 0 sampled (shown, never in the decisive '
      + 'test) · 1 unpriced. Paper trades, net of modelled costs, pre-tax; R is against the planned risk.');
  });
});

describe('RthCfTab (v267 spec § 8)', () => {
  beforeEach(() => TestBed.resetTestingModule());

  it('shows the awaiting-data empty state until the first counterfactual closes', () => {
    const { el } = render(RTH_CF_EMPTY);
    const empty = el.querySelector('sb-empty-state')!;
    expect(empty.textContent).toContain('No counterfactual has closed yet');
    expect(empty.textContent).toContain('2 waiting');
    expect(el.querySelector('table')).toBeNull();
  });

  it('shows the panel error and retries this panel only', () => {
    const { el, reload } = render(null, 'The admin is not responding.');
    expect(el.querySelector('sb-panel-error')?.textContent).toContain('The admin is not responding.');
    el.querySelector<HTMLButtonElement>('sb-panel-error button.retry')!.click();
    expect(reload).toHaveBeenCalledWith('rthCf');
  });

  it('draws the verdict, the two comparison tables and the two session tables', () => {
    const { el } = render(RTH_CF_FIXTURE);
    expect(el.querySelector('[data-testid="rth-cf-verdict"]')?.textContent).toContain('1 of 100 eligible pairs');
    expect([...el.querySelectorAll('sb-panel-header h2')].map((h) => h.textContent?.trim()))
      .toEqual(['Live vs RTH counterfactual', 'Where the arms can differ', 'By fill session', 'By exit session']);
    expect(el.querySelector('[data-table="all"] [data-metric="ExpR"]')?.textContent).toContain('+0.13R');
    expect(el.querySelector('[data-table="population"] [data-metric="ExpR"]')?.textContent).toContain('−0.80R');
    expect(el.querySelector('[data-table="fill"] tbody tr')?.textContent).toContain('Overnight');
    expect(el.querySelector('[data-table="exit"]')?.textContent).toContain('No pairs in this split.');
    expect(el.querySelector('.footer')?.textContent).toContain('net of modelled costs');
  });

  it('marks an off verdict so it reads as a decision, not a figure', () => {
    expect(render(RTH_CF_DECIDED).el.querySelector('[data-testid="rth-cf-verdict"]')!.classList).toContain('off');
  });

  it('leads an off verdict with the warning glyph, and a pending one with none', () => {
    expect(render(RTH_CF_DECIDED).el.querySelector('.verdict sb-icon.glyph')).not.toBeNull();
    TestBed.resetTestingModule();
    expect(render(RTH_CF_FIXTURE).el.querySelector('.verdict sb-icon.glyph')).toBeNull();
  });

  it('stacks the panels by the width of the tab, so a tablet never scrolls a session table', () => {
    const css = componentCss('app/workspaces/analytics/tabs/rth-cf.ts');
    expect(ruleBody(css, ':host')).toContain('container-type: inline-size');
    expect(css).toMatch(/@container \(max-width: 1023px\)\s*\{\s*\.panels\s*\{\s*grid-template-columns: minmax\(0, 1fr\)/);
  });

  it('sets the panels two across and scrolls a wide table inside its panel', () => {
    const css = componentCss('app/workspaces/analytics/tabs/rth-cf.ts');
    expect(ruleBody(css, '.panels')).toContain('repeat(2, minmax(0, 1fr))');
    expect(ruleBody(css, '.table-scroll')).toContain('overflow-x: auto');
  });
});
