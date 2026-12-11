import { describe, expect, it } from 'vitest';

/**
 * Contract (v268, v256 §1): a page opts its one sb-data-table into row motion. Merged from:
 *   frontend/src/app/workspaces/dashboard/positions-table.spec.ts::positions table row motion (v256 §1) > opts its table into row motion
 *   frontend/src/app/workspaces/risk/risk.spec.ts::Risk row motion (v256 §1) > opts its exposure table into row motion
 *   frontend/src/app/workspaces/trades/trades.spec.ts::Trades row motion (v256 §1) > opts its table into row motion
 *   frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts::TickerDetail row motion (v256 §1) > opts the ticker's trades table into row motion
 *   frontend/src/app/workspaces/watchlist/watchlist.spec.ts::Watchlist row motion (v256 §1) > opts its table into row motion
 */
export interface RowMotionSubject {
  /** The component's source text (template included). */
  source: string;
}

export function describeRowMotionContract(name: string, make: () => RowMotionSubject): void {
  describe(`${name} — row motion contract`, () => {
    it('opts its table into row motion', () => {
      const tables = make().source.match(/<sb-data-table\b[\s\S]*?\/>/g) ?? [];

      expect(tables).toHaveLength(1);
      expect(tables[0]).toContain('[rowMotion]="true"');
    });
  });
}
