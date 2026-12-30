import { ChangeDetectionStrategy, Component, computed, effect, inject, input, output } from '@angular/core';
import { toObservable, toSignal } from '@angular/core/rxjs-interop';
import { RouterLink } from '@angular/router';
import { catchError, map, of, startWith, switchMap } from 'rxjs';

import { ApiClient } from '../../api/api-client';
import { JournalEntry, TradeDetail, TradeRow } from '../../api/models';
import { ChartStore } from '../../stores/chart.store';
import { ConnectionStore } from '../../stores/connection.store';
import { toStatusEvents } from '../../stores/trade-detail.store';
import { AttentionService } from '../../ui/attention/attention.service';
import { markOpened } from '../../ui/attention/row-cue';
import { CLOCK } from '../../ui/clock';
import { ABSENT, dateTime, elapsedHours, held, money, num, pct, text } from '../../ui/format';
import { Hint } from '../../ui/hint';
import { legExplanation, legLabel } from '../trades/leg-label';
import { LegName } from '../trades/leg-name';
import { rowPlanMoves } from '../../ui/runner-cell';
import { partialOpenTitle, statusWords } from '../../ui/status-cell';
import { sideLabel } from '../trades/trade-figures';
import { PlanChart, partialTime } from '../trades/why/plan-chart';
import { livePnlPct, liveUnrealizedAmount } from './dashboard.helpers';
import { RowActions } from './row-actions';
import { IfAdminDirective } from '../../auth/if-admin.directive';

/** The header marker. The bot only paper-trades (CLAUDE.md, eToro roadmap
 *  stage 0); a drawer that looks like a position ticket must say so. */
/** v194 A3: what the marker means, in a hint (a native title never shows on a phone). */
export const PAPER_HINT = 'The bot places no orders: every trade on this page is a paper trade.';
export const PAPER_MARKER = 'Paper trade';

export interface TradeDrawerField {
  key: string;
  label: string;
  value: string;
  numeric: boolean;
  tone: 'pos' | 'neg' | null;
}

type Tone = TradeDrawerField['tone'];

/** Realised for a closed leg, live for an open or pending one -- the same
 *  split the Dashboard's P&L cell makes (`dashboard.ts` `#pnlCell`), from
 *  the same helpers, so the drawer can never disagree with the table. */
export function drawerPnl(row: TradeRow): { pct: number | null; amount: number | null } {
  if (row.pnl_pct !== null) return { pct: row.pnl_pct, amount: row.realized_pnl_amount };
  return { pct: livePnlPct(row), amount: liveUnrealizedAmount(row) };
}

function toneOf(value: number | null): Tone {
  if (value === null || value === 0) return null;
  return value > 0 ? 'pos' : 'neg';
}

/** Percentage first, the amount beside it -- the money floor (spec §3.1):
 *  P&L is never shown as a percentage alone when an amount exists. */
function pnlText(row: TradeRow, currency: string): string {
  const { pct: percent, amount } = drawerPnl(row);
  if (percent === null && amount === null) return ABSENT;
  if (amount === null) return pct(percent);
  return `${pct(percent)} (${money(amount, currency)})`;
}

function field(key: string, label: string, value: string, numeric = false, tone: Tone = null): TradeDrawerField {
  return { key, label, value, numeric, tone };
}

/** A pending plan has no fill yet: the level it waits on is its trigger. */
function entryField(row: TradeRow): TradeDrawerField {
  return row.entry === null
    ? field('trigger', 'Trigger', num(row.trigger_price), true)
    : field('entry', 'Entry', num(row.entry), true);
}

/** The original plan stop, as the trade detail's plan card shows it (`risk_stop`;
 *  `stop_loss` is the working stop once PARTIAL), then the working stop only
 *  when it has moved off it on a position that is still live. */
function stopFields(row: TradeRow): TradeDrawerField[] {
  const planned = row.risk_stop ?? row.stop_loss;
  const fields = [field('stop', 'Stop', num(planned), true)];
  const live = row.status === 'ACTIVE' || row.status === 'PARTIAL';
  if (live && row.stop_loss !== null && planned !== null && row.stop_loss !== planned) {
    fields.push(field('working_stop', 'Working stop', num(row.stop_loss), true));
  }
  return fields;
}

/** v194 B3: a leg row says which part of the plan it is; a single-leg
 *  trade gets no field at all. */
function legFields(row: TradeRow): TradeDrawerField[] {
  const leg = legLabel(row);
  return leg ? [field('leg', 'Leg', leg)] : [];
}

/** Where a closed trade (or closed leg) actually exited -- the same price the
 *  Plan cell ends with. Not shown for anything still open. */
function closedField(row: TradeRow): TradeDrawerField[] {
  return row.status === 'CLOSED' && row.exit_price !== null && row.exit_price !== undefined
    ? [field('closed_at_price', 'Closed at', num(row.exit_price), true)]
    : [];
}

/** v277 §2.4: the share of a partial position still open. The ticker cell's hint cannot be tapped on a phone. */
function openShareField(row: TradeRow): TradeDrawerField[] {
  const title = partialOpenTitle(row);
  return title === null ? [] : [field('open_share', 'Open share', title)];
}

/** v277 width decision: what the table's Plan and Status cells no longer print. */
function movesField(row: TradeRow): TradeDrawerField[] {
  const moves = rowPlanMoves(row);
  return moves === null ? [] : [field('moves', 'To target - stop', moves, true)];
}

function positionField(row: TradeRow): TradeDrawerField[] {
  const words = statusWords(row);
  return words === null ? [] : [field('position', 'Position', words)];
}

/** Everything the drawer shows, from the loaded row alone (spec §3.2: no
 *  fetch). Absent values are the em dash, never NaN or an empty cell. */
export function tradeDrawerFields(row: TradeRow, currency: string, nowMs: number): TradeDrawerField[] {
  return [
    field('direction', 'Direction', sideLabel(row.direction) ?? ABSENT),
    field('status', 'Status', text(row.status_label || row.status)),
    ...openShareField(row),
    ...positionField(row),
    ...legFields(row),
    field('pnl', 'P&L', pnlText(row, currency), true, toneOf(drawerPnl(row).pct)),
    entryField(row),
    ...stopFields(row),
    field('tp1', 'TP1', num(row.target1 ?? row.target), true),
    field('tp2', 'TP2', num(row.target2), true),
    ...closedField(row),
    ...movesField(row),
    field('rr', 'R:R', num(row.risk_reward), true),
    field('opened', 'Opened', dateTime(row.opened_at)),
    field('held', 'Held', held(row.held_hours ?? elapsedHours(row.opened_at, nowMs)), true),
    field('strategy', 'Strategy', text(row.strategy)),
    field('horizon', 'Horizon', text(row.horizon)),
  ];
}

/** When the compact chart's whole trade is read again: another selection, or
 *  the position moving on (a runner closing). A price tick is neither. */
function sameLifecycle(a: TradeRow, b: TradeRow): boolean {
  return a.id === b.id && a.status === b.status && a.leg_total === b.leg_total
    && a.runner_exit_price === b.runner_exit_price;
}

/** The unsplit trade at the open remainder's latest quote: it was read once,
 *  while the list row keeps ticking. A closed leg or trade has no live quote. */
function withLiveQuote(whole: TradeDetail, row: TradeRow): TradeRow {
  if (whole.status === 'CLOSED' || row.status === 'CLOSED') return whole;
  const {
    current_price, current_price_stale, price_as_of, price_age_s, price_refreshing,
    price_error, price_error_at, price_kind, last_close, last_close_date,
  } = row;
  return {
    ...whole, current_price, current_price_stale, price_as_of, price_age_s, price_refreshing,
    price_error, price_error_at, price_kind, last_close, last_close_date,
  };
}

/**
 * One trade, summarised — v179 §3.2, as `sb-split-host` detail content
 * (v254 §1.3): the page owns the drawer or the split pane, this component the
 * fields and the actions; `actionDone` says a row action changed the trade.
 * The "Paper trade" marker is `sb-trade-drawer-header`, in the host's header.
 */
@Component({
  selector: 'sb-trade-drawer',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [LegName, PlanChart, RowActions, RouterLink, IfAdminDirective],
  // Its own store: the compact chart never retargets a page's chart.
  providers: [ChartStore],
  template: `
    <sb-plan-chart class="detail-chart" [ticker]="row().ticker" [tradeId]="row().id"
                   [trade]="chartTrade()" [journal]="journal()" [partialAt]="partialAt()"
                   [compact]="true" />
    <dl class="fields">
      @for (item of fields(); track item.key) {
        <div class="field" [attr.data-field]="item.key">
          <dt>{{ item.label }}</dt>
          <dd [class.num]="item.numeric" [class.pos]="item.tone === 'pos'" [class.neg]="item.tone === 'neg'"
              [class.long]="item.key === 'direction' && item.value.toLowerCase() === 'long'"
              [class.short]="item.key === 'direction' && item.value.toLowerCase() === 'short'">@if (item.key === 'leg') {
              <sb-leg-name [label]="item.value" [help]="legHelp()" />
            } @else {
              {{ item.value }}
            }</dd>
        </div>
      }
    </dl>
    <div class="drawer-actions">
      <a class="full-trade sb-hit" [routerLink]="['/trades', row().id]">Open full trade →</a>
      <sb-row-actions *sbIfAdmin [row]="row()" placement="up" (done)="actionDone.emit()" />
    </div>
  `,
  styleUrl: './trade-drawer.component.scss',
})
export class TradeDrawer {
  readonly row = input.required<TradeRow>();
  readonly actionDone = output<void>();

  private readonly connection = inject(ConnectionStore);
  private readonly now = inject(CLOCK);
  private readonly attention = inject(AttentionService);
  private readonly api = inject(ApiClient);

  private readonly selection = computed(() => this.row(), { equal: sameLifecycle });
  /** The unsplit trade behind a leg row (`leg_total > 1`): that row's exit,
   *  status and close time are one leg's, which would draw the runner exit on
   *  TP1's bar. Null while loading, on an error, and for a row that is whole. */
  private readonly fetched = toSignal(
    toObservable(this.selection).pipe(
      switchMap((row) =>
        row.leg_total > 1
          ? this.api.trade(row.id).pipe(catchError(() => of(null)), startWith(null))
          : of(null),
      ),
    ),
    { initialValue: null as TradeDetail | null },
  );
  /** `fetched`, once it answers for the row now shown. */
  private readonly whole = computed(() => {
    const whole = this.fetched();
    return whole?.id === this.row().id ? whole : null;
  });
  /** What the chart draws: never a leg row. */
  protected readonly chartTrade = computed<TradeRow | null>(() => {
    const row = this.row();
    if (row.leg_total <= 1) return row;
    const whole = this.whole();
    return whole && withLiveQuote(whole, row);
  });
  protected readonly partialAt = computed(() =>
    partialTime(toStatusEvents(this.whole()?.detail.status_history ?? [])));
  /** Handoff 14: only a CLOSED trade has a stored excursion to box -- the
   *  whole trade's status, not a leg row's. */
  private readonly journalId = computed(() => {
    const trade = this.chartTrade();
    return trade?.status === 'CLOSED' ? trade.id : null;
  });
  /** The closed trade's journal for the MFE/MAE boxes. A new selection cancels
   *  the old request and clears the old entry at once; an error or an
   *  unjournaled trade is simply no boxes, never an error on the chart. */
  protected readonly journal = toSignal(
    toObservable(this.journalId).pipe(
      switchMap((id) =>
        id === null
          ? of(null)
          : this.api.tradeJournal(id).pipe(
              map((reply) => (reply.journaled ? reply.entry : null)),
              catchError(() => of(null)),
              startWith(null),
            ),
      ),
    ),
    { initialValue: null as JournalEntry | null },
  );

  constructor() {
    // v253 §2.2: the drawer is an open (positions table, activity feed, a ?trade= link).
    effect(() => markOpened(this.attention, this.row()));
  }

  /** v194 A4: the Dashboard chips count each realised leg. */
  protected readonly legHelp = computed(() => legExplanation(this.row(),
    'On this page win rate and N count each realised leg as its own trade; Analytics counts plans.'));
  protected readonly fields = computed(() =>
    tradeDrawerFields(this.row(), this.connection.currency(), this.now()));
}

/** The header marker for one trade (v194 A3): the bot only paper-trades, so
 *  a detail that looks like a position ticket says so, with a hint (a native
 *  title never shows on a phone). */
@Component({
  selector: 'sb-trade-drawer-header',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Hint],
  styleUrl: './trade-drawer.trade-drawer-header.component.scss',
  host: { class: 'paper-marker-row', '[attr.data-trade]': 'row().id' },
  template: `
    <span class="paper-marker">{{ paperMarker }}</span>
    <sb-hint [text]="paperHint" label="About paper trades" align="left" />
  `,
})
export class TradeDrawerHeader {
  readonly row = input.required<TradeRow>();
  protected readonly paperMarker = PAPER_MARKER;
  protected readonly paperHint = PAPER_HINT;
}
