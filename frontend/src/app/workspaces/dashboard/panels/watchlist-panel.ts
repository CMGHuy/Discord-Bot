import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { PANEL_HELP } from './panel-help';
import { RouterLink } from '@angular/router';

import { TapeRow } from '../../../api/models';
import { Panel } from '../../../ui/layout';
import { num, pct } from '../../../ui/format';

/** The watchlist, as a table rather than a moving strip — the same tape data
 *  the top bar scrolls, sitting still long enough to read. */
@Component({
  selector: 'sb-watchlist-panel',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Panel, RouterLink],
  template: `
    <sb-panel heading="Watchlist" [description]="about">
      <a panel-actions class="all-link" routerLink="/watchlist">View all</a>
      <table>
        <thead>
          <tr><th scope="col">Symbol</th><th scope="col">Price</th><th scope="col">1D</th></tr>
        </thead>
        <tbody>
          @for (row of visible(); track row.symbol) {
            <tr>
              <td><a class="symbol" [routerLink]="['/watchlist', row.symbol]">{{ row.symbol }}</a></td>
              <td class="price">{{ row.price === null ? '—' : fmtNum(row.price) }}</td>
              <td class="change"
                  [class.pos]="(row.change_pct ?? 0) > 0"
                  [class.neg]="(row.change_pct ?? 0) < 0">
                {{ row.change_pct === null ? '—' : fmtPct(row.change_pct) }}
              </td>
            </tr>
          }
        </tbody>
      </table>
    </sb-panel>
  `,
  styleUrl: './watchlist-panel.component.scss',
})
export class WatchlistPanel {
  protected readonly about = PANEL_HELP.watchlist;
  readonly rows = input<readonly TapeRow[]>([]);
  readonly limit = input(6);

  protected readonly visible = computed(() => this.rows().slice(0, this.limit()));
  protected fmtNum = num;
  protected fmtPct = pct;
}
