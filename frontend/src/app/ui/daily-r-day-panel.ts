import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';
import { RouterLink } from '@angular/router';

import { DailyRDay } from '../api/models';
import { R_BASIS_LABEL, signedR } from './chart/aggregate-caption';
import { dayLabel, tradesText } from './daily-r-grid';
import { Drawer } from './layout';

const DAY_MS = 86_400_000;
let nextId = 0;

/** The trades list for one UTC close day, half open (Handoff 7): the same
 *  slice of `closed_at` the server groups the heatmap by. */
export function dayTradesQuery(date: string): { status: 'closed'; closed_from: string; closed_to: string } {
  const next = new Date(Date.parse(`${date}T00:00:00Z`) + DAY_MS).toISOString().slice(0, 10);
  return { status: 'closed', closed_from: `${date}T00:00:00+00:00`, closed_to: `${next}T00:00:00+00:00` };
}

/**
 * v255 §2.3 -- the trades behind one heatmap day, from the heatmap's own
 * payload, so the two cannot disagree about the scope. A drawer: on a phone
 * the grid is taller than the screen and an inline panel would open off it.
 */
@Component({
  selector: 'sb-daily-r-day-panel',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Drawer, RouterLink],
  styleUrl: './daily-r-day-panel.component.scss',
  template: `
    <sb-drawer [open]="day() !== null" [heading]="heading()" (closed)="closed.emit()">
      @if (day(); as d) {
        <p class="figures"><span class="num" [class.pos]="d.r > 0" [class.neg]="d.r < 0">{{ rText(d.r, 1) }}</span>{{ ' ' }}<span>{{ count(d.n) }}</span></p>
        <p class="basis">{{ basis }} · by close day (UTC)</p>
        @if (d.trades.length) {
          <ul class="trades">
            @for (t of d.trades; track $index) {
              <li><span class="ticker">{{ t.ticker }}</span>{{ ' ' }}<span class="strategy">{{ t.strategy }}</span>{{ ' ' }}<span class="r num" [class.pos]="t.r > 0" [class.neg]="t.r < 0">{{ rText(t.r, 2) }}</span></li>
            }
          </ul>
        } @else {
          <p class="none">No trade list for this day.</p>
        }
        <a class="show" routerLink="/trades" [queryParams]="query()" [attr.aria-describedby]="noteId">Show these trades</a>
        <p class="note" [id]="noteId">Trades list shows every close that day, whatever the scope of this page.</p>
      }
    </sb-drawer>
  `,
})
export class DailyRDayPanel {
  readonly day = input.required<DailyRDay | null>();
  /** After the drawer closed, however it closed. */
  readonly closed = output<void>();

  protected readonly noteId = `sb-daily-r-day-note-${nextId++}`;
  protected readonly basis = R_BASIS_LABEL;
  protected readonly rText = signedR;
  protected readonly count = tradesText;
  protected readonly heading = computed(() => {
    const day = this.day();
    return day ? dayLabel(day.date) : '';
  });
  protected readonly query = computed(() => {
    const day = this.day();
    return day ? dayTradesQuery(day.date) : null;
  });
}
