import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { IntradayHold } from '../../../api/models';
import { etClock } from '../../../stores/intraday-trend.store';
import { createClientPage } from '../../../ui/data-table/client-page';
import { Panel } from '../../../ui/layout';
import { PaginationComponent } from '../../../ui/pagination';
import { tablePerPage } from '../../../ui/table-per-page';
import { PANEL_HELP } from './panel-help';

export interface HeldRow {
  key: string;
  ticker: string;
  setup: string;
  side: 'Long' | 'Short';
  sector: string;
  heldAt: string;
  then: string;
}

const SIDE: Record<IntradayHold['direction'], HeldRow['side']> = { bullish: 'Long', bearish: 'Short' };
const price = (n: number) => n.toFixed(2);

/** What became of a held setup. A `released` row means it came free on a later
 *  pass, not that an alert went out, so it reads "re-qualified", never "issued". */
export function heldThen(hold: IntradayHold): string {
  if (hold.released_at) {
    const at = etClock(hold.released_at) ?? '—';
    const entry = hold.released_entry === null ? '' : ` at ${price(hold.released_entry)}`;
    return `re-qualified ${at}${entry} (first qualified ${price(hold.first_entry)})`;
  }
  return hold.mode === 'shadow' ? 'not held (shadow)' : 'not issued';
}

export function heldRow(hold: IntradayHold): HeldRow {
  const first = etClock(hold.first_held_at) ?? '—';
  const last = etClock(hold.last_held_at);
  return {
    key: `${hold.ticker}|${hold.direction}|${hold.strategy}|${hold.horizon}`,
    ticker: hold.ticker, setup: `${hold.strategy} · ${hold.horizon}`, side: SIDE[hold.direction],
    sector: hold.sector ?? '—', heldAt: last && last !== first ? `${first}–${last}` : first, then: heldThen(hold),
  };
}

/** v259: today's held (or, in shadow, would-hold) setups, first-hold order (spec § 3). */
@Component({
  selector: 'sb-held-back',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Panel, PaginationComponent],
  template: `
    <sb-panel [heading]="heading()" [description]="about">
      @if (rows().length) {
        <div class="table-wrap"><table class="held">
          <thead><tr><th scope="col">Ticker</th><th scope="col">Side</th><th scope="col">Sector</th>
            <th scope="col">Held (ET)</th><th scope="col">Then</th></tr></thead>
          <tbody>@for (row of page.visible(); track row.key) {
            <tr>
              <td><span class="ticker">{{ row.ticker }}</span><span class="setup">{{ row.setup }}</span></td>
              <td>{{ row.side }}</td><td>{{ row.sector }}</td><td class="num">{{ row.heldAt }}</td><td>{{ row.then }}</td>
            </tr>
          }</tbody>
        </table></div>
        <ul class="cards">@for (row of page.visible(); track row.key) {
          <li class="card">
            <div class="lead"><span class="ticker">{{ row.ticker }}</span>&ngsp;<span>{{ row.side }}</span>&ngsp;<span class="num">{{ row.heldAt }} ET</span></div>
            <div class="sub">{{ row.sector }} · {{ row.setup }}</div>
            <div class="sub">{{ row.then }}</div>
          </li>
        }</ul>
        @if (rows().length > 5) {
          <sb-pagination [pagination]="page.pageSpec()" [showPerPage]="true" [announce]="true"
                         (pageChange)="page.setPage($event)" (perPageChange)="perPage.set($event)" />
        }
      } @else {
        <p class="empty">{{ emptyText() }}</p>
      }
    </sb-panel>
  `,
  styleUrl: './held-back.component.scss',
})
export class HeldBack {
  protected readonly about = PANEL_HELP.heldBack;
  readonly holds = input<readonly IntradayHold[]>([]);
  readonly shadow = input(false);

  protected readonly rows = computed(() => this.holds().map(heldRow));
  protected readonly perPage = tablePerPage('intraday-held-back');
  protected readonly page = createClientPage<HeldRow>(() => this.rows(), () => this.perPage.value());
  protected readonly heading = computed(() => (this.shadow() ? 'Would have held back today' : 'Held back today'));
  protected readonly emptyText = computed(() =>
    (this.shadow() ? 'Nothing would have been held back today.' : 'Nothing held back today.'));
}
