import { ChangeDetectionStrategy, Component, computed, inject, input } from '@angular/core';
import { RouterLink } from '@angular/router';

import { CalendarTrade, SparkSeries } from '../../../api/models';
import { ConnectionStore } from '../../../stores/connection.store';
import { Chip, ChipTone } from '../../../ui/chip';
import { ABSENT, held, money, num, pct, rMultiple } from '../../../ui/format';
import { Hint } from '../../../ui/hint';
import { ExcursionEstimate, isDailyEstimate } from '../../../ui/excursion-estimate';
import { legExplanation, legLabel } from '../../trades/leg-label';
import { LegName } from '../../trades/leg-name';
import { R_TOOLTIP } from './day-copy';
import { TradeSparkline } from './trade-sparkline';

/* v165 D5 item 5 -- one row of the day page's Trades list. Every figure is
 * read from the calendar row as served (D1); nothing is re-derived here. */

export function heldLabel(hours: number | null): string {
  return held(hours);
}

/** The `/trades/:id` route takes the plan id when there is one -- the
 *  drawer's and the Trades list's rule. */
export function tradeLinkId(trade: CalendarTrade): string {
  return trade.plan_id ?? trade.trade_id;
}

/** v228 -- whether this row's MFE/MAE came from daily bars on a hold under
 *  two days (`held_hours < 48`), and so may be overstated. An unknown hold
 *  on daily bars counts as short (the server's is_daily_estimate rule). A
 *  row with no MFE and no MAE shows no figure, so it carries no marker. The
 *  calendar drawer (calendar.ts) uses the same function. */
export function rowIsEstimate(trade: CalendarTrade): boolean {
  if (trade.mfe_r === null && trade.mae_r === null) return false;
  const days = trade.held_hours === null ? null : trade.held_hours / 24;
  return isDailyEstimate(trade.excursion_source, days);
}

const DIRECTIONS: Record<string, string> = { bullish: 'Long', bearish: 'Short' };

function sign(value: number | null): 'pos' | 'neg' | null {
  if (value === null || value === 0) return null;
  return value > 0 ? 'pos' : 'neg';
}

@Component({
  selector: 'sb-day-trade-card',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Chip, ExcursionEstimate, Hint, LegName, RouterLink, TradeSparkline],
  template: `
    @let t = trade();
    <article class="card">
      <header>
        <strong class="ticker">{{ t.ticker }}</strong>
        <span class="direction">{{ direction() }}</span>
        <span class="setup">{{ t.strategy }} · {{ t.horizon ?? absent }}</span>
        @if (leg(); as label) {
          <span class="leg"><sb-leg-name [label]="label" [help]="legHelp()" /></span>
        }
        <sb-chip [label]="t.exit_reason" [tone]="exitTone()" [caps]="false" />
        <span class="figures">
          <span class="pnl" [class.pos]="pnlSign() === 'pos'" [class.neg]="pnlSign() === 'neg'">{{ pnl() }}</span>
          <span class="r" [class.pos]="rSign() === 'pos'" [class.neg]="rSign() === 'neg'">{{ r(t.r_multiple) }}</span><sb-hint [text]="rTooltip" label="About R" align="left" />
          <span class="return">{{ returnPct() }}</span>
        </span>
      </header>
      <p class="prices">
        Entry {{ price(t.entry_price) }} · Exit {{ price(t.exit_price) }} ·
        Final stop {{ price(t.stop_price) }} · TP1 {{ price(t.tp1) }} · TP2 {{ price(t.tp2) }}
      </p>
      <p class="stats">
        Held {{ heldText() }} · Shares {{ sharesText() }} ·
        MFE {{ r(t.mfe_r) }} · MAE {{ r(t.mae_r) }}
        @if (estimate()) {
          <sb-excursion-est />
        }
      </p>
      <footer>
        <sb-trade-sparkline [series]="series()" [tradeId]="linkId()" />
        <a class="open" [routerLink]="['/trades', linkId()]">Open →</a>
      </footer>
      @if (t.auto_lesson; as lesson) {
        <p class="lesson">{{ lesson }}</p>
      }
      @if (t.tags.length) {
        <p class="tags">
          @for (tag of t.tags; track tag) {
            <span class="tag">{{ tag }}</span>
          }
        </p>
      }
    </article>
  `,
  styleUrl: './day-trade-card.component.scss',
})
export class DayTradeCard {
  readonly trade = input.required<CalendarTrade>();
  readonly series = input<SparkSeries | null | undefined>();

  private readonly connection = inject(ConnectionStore);

  protected readonly absent = ABSENT;
  protected readonly rTooltip = R_TOOLTIP;

  protected readonly linkId = computed(() => tradeLinkId(this.trade()));
  /** Bare "Leg N of M": the exit-reason chip beside it already names the
   *  reason, so the shared label is built without one. */
  protected readonly leg = computed(() =>
    legLabel({ leg_index: this.trade().leg_index, leg_total: this.trade().leg_total }));
  /** v194 A4: the calendar counts each realised leg (`pnl_calendar` rows). */
  protected readonly legHelp = computed(() => legExplanation(
    { leg_index: this.trade().leg_index, leg_total: this.trade().leg_total, exit_reason: this.trade().exit_reason },
    'On this page win rate and N count each realised leg as its own trade; Analytics counts plans.'));
  protected readonly direction = computed(() => DIRECTIONS[this.trade().direction ?? ''] ?? ABSENT);
  protected readonly exitTone = computed<ChipTone>(() =>
    this.trade().exit_reason === 'other' ? 'muted' : 'neutral',
  );
  protected readonly pnl = computed(() => money(this.trade().pnl_amount, this.connection.currency(), 2));
  protected readonly pnlSign = computed(() => sign(this.trade().pnl_amount));
  protected readonly rSign = computed(() => sign(this.trade().r_multiple));
  protected readonly returnPct = computed(() => pct(this.trade().return_pct));
  protected readonly heldText = computed(() => heldLabel(this.trade().held_hours));
  protected readonly sharesText = computed(() => {
    const shares = this.trade().shares;
    return shares === null ? ABSENT : num(shares, Number.isInteger(shares) ? 0 : 2);
  });
  protected readonly estimate = computed(() => rowIsEstimate(this.trade()));

  protected price(value: number | null): string {
    return num(value, 2);
  }

  protected r(value: number | null): string {
    return rMultiple(value);
  }
}
