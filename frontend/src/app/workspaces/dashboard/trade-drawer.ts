import { ChangeDetectionStrategy, Component, computed, effect, inject, input, output } from '@angular/core';
import { RouterLink } from '@angular/router';

import { TradeRow } from '../../api/models';
import { ConnectionStore } from '../../stores/connection.store';
import { AttentionService } from '../../ui/attention/attention.service';
import { markOpened } from '../../ui/attention/row-cue';
import { CLOCK } from '../../ui/clock';
import { ABSENT, dateTime, elapsedHours, held, money, num, pct, text } from '../../ui/format';
import { Hint } from '../../ui/hint';
import { legExplanation, legLabel } from '../trades/leg-label';
import { LegName } from '../trades/leg-name';
import { sideLabel } from '../trades/trade-figures';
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

/** Everything the drawer shows, from the loaded row alone (spec §3.2: no
 *  fetch). Absent values are the em dash, never NaN or an empty cell. */
export function tradeDrawerFields(row: TradeRow, currency: string, nowMs: number): TradeDrawerField[] {
  return [
    field('direction', 'Direction', sideLabel(row.direction) ?? ABSENT),
    field('status', 'Status', text(row.status_label || row.status)),
    ...legFields(row),
    field('pnl', 'P&L', pnlText(row, currency), true, toneOf(drawerPnl(row).pct)),
    entryField(row),
    ...stopFields(row),
    field('tp1', 'TP1', num(row.target1 ?? row.target), true),
    field('tp2', 'TP2', num(row.target2), true),
    ...closedField(row),
    field('rr', 'R:R', num(row.risk_reward), true),
    field('opened', 'Opened', dateTime(row.opened_at)),
    field('held', 'Held', held(row.held_hours ?? elapsedHours(row.opened_at, nowMs)), true),
    field('strategy', 'Strategy', text(row.strategy)),
    field('horizon', 'Horizon', text(row.horizon)),
  ];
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
  imports: [LegName, RowActions, RouterLink, IfAdminDirective],
  template: `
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
