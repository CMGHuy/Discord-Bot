import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { PageGoldenCase, expectSameFromMemory } from '../app/testing/page-memory-golden';

/**
 * Contract (v268, v249 § 1): a workspace revisited from page memory renders identically to
 * its fresh visit, and the replay carries the page body. Merged from:
 *   frontend/src/app/workspaces/calendar/calendar.memory.spec.ts::Calendar from page memory renders identically (v249 § 1) > replays its route load into the same render
 *   frontend/src/app/workspaces/guide/guide.memory.spec.ts::Guide from page memory renders identically (v249 § 1) > replays its route load into the same render
 *   frontend/src/app/workspaces/plans/plan-detail.memory.spec.ts::PlanDetail from page memory renders identically (v249 § 1) > replays its route load into the same render
 *   frontend/src/app/workspaces/reports/reports.memory.spec.ts::Reports from page memory renders identically (v249 § 1) > replays its route load into the same render
 *   frontend/src/app/workspaces/research/research.memory.spec.ts::Research from page memory renders identically (v249 § 1) > replays its route load into the same render
 *   frontend/src/app/workspaces/system/system.memory.spec.ts::System from page memory renders identically (v249 § 1) > replays its route load into the same render
 *   frontend/src/app/workspaces/trades/trade-detail.memory.spec.ts::TradeDetail from page memory renders identically (v249 § 1) > replays its route load into the same render
 *   frontend/src/app/workspaces/versions/versions.memory.spec.ts::Versions from page memory renders identically (v249 § 1) > replays its route load into the same render
 *   frontend/src/app/workspaces/watchlist/ticker-detail.memory.spec.ts::TickerDetail from page memory renders identically (v249 § 1) > replays its route load into the same render
 *   frontend/src/app/workspaces/watchlist/watchlist.memory.spec.ts::Watchlist from page memory renders identically (v249 § 1) > replays its route load into the same render
 */
export interface PageMemorySubject {
  /** The spec's own TestBed setup (providers via goldenProviders, polyfills, spies), run after the clock is fixed. */
  configure(): void;
  golden: PageGoldenCase;
  /** Text only the applied replay carries: an unapplied replay would miss it. */
  memoryContains: string[];
}

export function describePageMemoryContract(name: string, make: () => PageMemorySubject): void {
  describe(`${name} — page memory contract`, () => {
    let subject: PageMemorySubject;

    beforeEach(() => {
      vi.useFakeTimers({ toFake: ['Date'] });
      vi.setSystemTime(Date.parse('2026-11-26T15:00:00Z'));
      subject = make();
      subject.configure();
    });
    afterEach(() => {
      vi.useRealTimers();
      vi.restoreAllMocks();
    });

    it('replays its route load into the same render', async () => {
      const result = await expectSameFromMemory(subject.golden);

      for (const text of subject.memoryContains) expect(result.memory).toContain(text);
    });
  });
}
