import { ComponentFixture } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

/**
 * Contract (v268): a page that reads one endpoint shows a skeleton before the first
 * response and the error state when that first load fails. Merged from:
 *   frontend/src/app/workspaces/calendar/calendar.spec.ts::Calendar states > shows a skeleton while loading, before the first response
 *   frontend/src/app/workspaces/calendar/calendar.spec.ts::Calendar states > shows the error state on a first-load failure
 *   frontend/src/app/workspaces/dashboard/dashboard.spec.ts::Dashboard states > shows a skeleton while loading, before the first response
 *   frontend/src/app/workspaces/dashboard/dashboard.spec.ts::Dashboard states > shows the error state on a first-load failure
 *   frontend/src/app/workspaces/risk/risk.spec.ts::Risk states > shows a skeleton while loading, before the first response
 *   frontend/src/app/workspaces/risk/risk.spec.ts::Risk states > shows the error state on a first-load failure
 *   frontend/src/app/workspaces/system/logs-tab.spec.ts::LogsTab states > shows a skeleton while loading, before the first response
 *   frontend/src/app/workspaces/system/logs-tab.spec.ts::LogsTab states > shows the error state on a first-load failure
 *   frontend/src/app/workspaces/system/settings-tab.spec.ts::SettingsTab states > shows a skeleton while loading, before the first response
 *   frontend/src/app/workspaces/system/settings-tab.spec.ts::SettingsTab states > shows the error state on a first-load failure
 *   frontend/src/app/workspaces/trades/trade-detail.spec.ts::TradeDetail states > shows the error state on a first-load failure
 *   frontend/src/app/workspaces/trades/trade-detail.spec.ts::TradeDetail ... > shows a skeleton in the tab body while loading, before the first response
 *   frontend/src/app/workspaces/versions/versions.spec.ts::Versions states > shows a skeleton while loading, before the first response
 *   frontend/src/app/workspaces/versions/versions.spec.ts::Versions states > shows the error state on a first-load failure
 *   frontend/src/app/workspaces/watchlist/watchlist.spec.ts::Watchlist states > shows a skeleton while loading, before the first response
 *   frontend/src/app/workspaces/watchlist/watchlist.spec.ts::Watchlist states > shows the error state on a first-load failure
 */
export interface FirstLoadStatesSubject {
  /** The mounted page, its first request still open (no detectChanges yet). */
  fixture: ComponentFixture<unknown>;
  /** Answers the page's one open request with a 503 and lets the page settle. */
  failFirstLoad(): Promise<void>;
}

export function describeFirstLoadStatesContract(name: string, make: () => FirstLoadStatesSubject): void {
  describe(`${name} — first-load states contract`, () => {
    it('shows a skeleton while loading, before the first response', () => {
      const { fixture } = make();
      fixture.detectChanges();

      expect((fixture.nativeElement as HTMLElement).querySelector('.skeleton')).toBeTruthy();
    });

    it('shows the error state on a first-load failure', async () => {
      const { fixture, failFirstLoad } = make();
      fixture.detectChanges();
      await failFirstLoad();
      fixture.detectChanges();

      expect((fixture.nativeElement as HTMLElement).querySelector('.failed')).toBeTruthy();
    });
  });
}
