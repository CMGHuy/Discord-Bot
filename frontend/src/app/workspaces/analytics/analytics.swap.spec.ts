import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { PageMemoryService } from '../../routing/page-memory.service';
import { AnalyticsStore } from '../../stores/analytics.store';
import { goldenProviders, renderFreshThenFromMemory, respondWith } from '../../testing/page-memory-golden';
import { Analytics } from './analytics';
import { TuningTab } from './tabs/tuning';

interface PagerState { proposalsPage: { page(): number; setPage(page: number): void }; }

const proposal = (n: number) => ({
  filename: `rsi-${n}.json`, strategy: 'RSI', created_at: '2026-11-01T12:00:00Z', job_id: `job-${n}`,
  proposed_params: { rsi_period: 21 }, current_params: { rsi_period: 14 },
  train_stats: { n_eval: 40, win_rate: 82, expectancy_r: 0.3 },
});
// 12 proposals: two pages at either default (10 on desktop, 5 compact).
const PROPOSALS = { proposals: Array.from({ length: 12 }, (_, i) => proposal(i + 1)) };
const STRATEGIES = { strategies: [], registry_scope: 'all-time', contribution: [], cumulative: {}, scope: {}, n: 0 };

describe('Analytics Tuning background swap keeps the proposals page (v249 § 7)', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
    TestBed.configureTestingModule({ providers: goldenProviders() });
  });
  afterEach(() => vi.useRealTimers());

  it('keeps page 2 and its card nodes through the swap', async () => {
    let card: Element | null = null;
    const pager = (fixture: ComponentFixture<unknown>) =>
      fixture.debugElement.query(By.directive(TuningTab)).componentInstance as PagerState;
    await renderFreshThenFromMemory({
      key: '/insights/analytics?tab=tuning', staleOn: (event) => event === 'jobs',
      providers: [AnalyticsStore], component: Analytics,
      load: (injector) => injector.get(AnalyticsStore).resolveTab('tuning'),
      respond: respondWith({
        '/api/v1/jobs': { jobs: [] },
        '/api/v1/jobs/tune/defaults': { data_source: 'yfinance', choices: ['yfinance'] },
        '/api/v1/analytics/tuning/proposals': PROPOSALS,
        '/api/v1/analytics/strategies': STRATEGIES,
      }),
      onMemory: (fixture) => {
        expect(TestBed.inject(PageMemoryService).served()).not.toBeNull();
        pager(fixture).proposalsPage.setPage(2);
        fixture.detectChanges();
        card = (fixture.nativeElement as HTMLElement).querySelector('sb-tuning-tab .proposal');
      },
      afterSwap: (fixture) => {
        expect(TestBed.inject(PageMemoryService).served()).toBeNull();
        expect(pager(fixture).proposalsPage.page()).toBe(2);
        expect(card).not.toBeNull();
        expect((fixture.nativeElement as HTMLElement).querySelector('sb-tuning-tab .proposal')).toBe(card);
      },
    });
  });
});
