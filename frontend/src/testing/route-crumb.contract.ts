import { ComponentFixture } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { RouteTitleService } from '../app/routing/route-title.service';

/**
 * Contract (v268, v195 Phase 4 §5.2): a detail page puts its crumb back after a title update
 * clears it while the page is open. Merged from:
 *   frontend/src/app/workspaces/calendar/day/calendar-day.spec.ts::CalendarDayPage on sb-page (v195 Phase 4, §5.2) > puts the crumb back after a title update clears it while the page is open
 *   frontend/src/app/workspaces/plans/plan-detail.spec.ts::PlanDetail on sb-page (v195 Phase 4, §5.2, §1.4) > puts the crumb back after a title update clears it while the page is open
 *   frontend/src/app/workspaces/trades/trade-detail.spec.ts::TradeDetail on sb-page (v195 Phase 4, §5.2, §1.4) > puts the crumb back after a title update clears it while the page is open
 */
export interface RouteCrumbSubject {
  fixture: ComponentFixture<unknown>;
  titles: RouteTitleService;
  /** The page's own title, set again on a different route to clear the crumb. */
  title: string;
  /** The crumb the page owns. */
  crumb: string;
}

export function describeRouteCrumbContract(name: string, make: () => Promise<RouteCrumbSubject>): void {
  describe(`${name} — route crumb contract`, () => {
    it('puts the crumb back after a title update clears it while the page is open', async () => {
      const { fixture, titles, title, crumb } = await make();
      titles.set(title, null, '/somewhere-else');
      fixture.detectChanges();

      expect(titles.detail()).toBe(crumb);
    });
  });
}
