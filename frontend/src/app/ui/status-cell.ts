import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { pct, share } from './format';
import { Hint } from './hint';
import { HELD_STATUSES, NO_PRICE_REASON, NO_PRICE_TEXT } from './position-format';
import { type PriceKind } from './position-progress';
import { PriceLadder } from './price-ladder';
import { LadderGeometry, LadderInput, ladderGeometry } from './price-ladder.geometry';
import { PERFORMANCE_CAVEAT } from './stat-tile';
import { StatusIndicator } from './status-indicator';

/** Statuses with no position by nature: nothing has opened, or it is over. Such a row keeps the bare chip. Derived
 *  from the status, never from `status_label`, so better wording cannot break it. */
const NO_POSITION_YET = new Set(['PENDING', 'CLOSED', 'CANCELLED', 'EXPIRED']);

/** The subset of a TradeRow this cell reads; structural, so a fixture renders it. v277 correction 5: the ladder's
 *  fields are all already on TradeRow, no new API field. */
export interface StatusCellRow {
  status: string;
  /** The server's band (SR7): only the dot's colour now. */
  progress_band: string | null;
  /** Not a live tick this request (the MRNA incident, 2026-09-18): the ladder still draws; "delayed" says so. */
  current_price_stale: boolean;
  /** 'trailing' = a PARTIAL runner with no TP2: the ladder runs from trailing stop to best price. */
  bar_kind?: string;
  /** Trailing runner only: P&L % vs the original fill at the trailing stop and at the best price since TP1. */
  stop_pnl_pct?: number | null;
  best_pnl_pct?: number | null;
  /** Spec v248 § 1d: 'prev_close' turns the dot neutral and the marker hollow. */
  price_kind?: PriceKind;
  /** Spec v248 § 1e: null (not absent) with no last_close means "no price yet". */
  current_price?: number | null;
  last_close?: number | null;
  direction?: string | null;
  entry?: number | null;
  /** The working stop: after TP1 it differs from the original `risk_stop` and the ladder says "Stop moved". */
  stop_loss?: number | null;
  risk_stop?: number | null;
  target?: number | null;
  runner_best?: number | null;
  /** The live R (the live-values store rewrites it per tick), printed beside the ladder (§2.4). */
  r_multiple?: number | null;
}

/** Spec v248 § 1e: a held row with neither a current price nor a cached close. Strict `=== null` on current_price:
 *  a row without the field keeps "no price". */
function noPriceYet(r: StatusCellRow): boolean {
  return HELD_STATUSES.has(r.status) && r.current_price === null && (r.last_close ?? null) === null;
}

/** Why a held row shows no price, when it has none; null when it has one or holds no position. */
function priceHint(r: StatusCellRow): { text: string; reason: string | null } | null {
  if (NO_POSITION_YET.has(r.status)) return null;
  if (noPriceYet(r)) return { text: NO_PRICE_TEXT, reason: NO_PRICE_REASON };
  return r.current_price == null ? { text: 'no price', reason: null } : null;
}

function ladderInput(r: StatusCellRow): LadderInput {
  return {
    status: r.status, direction: r.direction ?? null, entry: r.entry ?? null, stop_loss: r.stop_loss ?? null,
    risk_stop: r.risk_stop ?? null, target: r.target ?? null, runner_best: r.runner_best ?? null, bar_kind: r.bar_kind ?? null,
  };
}

/** The ladder, or null for the chip: no position by nature, or no stop or target to draw between. */
function cellGeometry(r: StatusCellRow): LadderGeometry | null {
  if (NO_POSITION_YET.has(r.status)) return null;
  const g = ladderGeometry(ladderInput(r), r.current_price ?? null, r.price_kind ?? 'live');
  return g.kind === 'empty' ? null : g;
}

/** "Past stop · Stop moved" and the like: left out of the table cell, printed in the row's detail. */
export function statusWords(r: StatusCellRow): string | null {
  return cellGeometry(r)?.notes.join(' · ') || null;
}

/** v194 A3: what the two ends of a trailing runner's bar are. */
export const STATUS_ENDS_HINT = 'Left figure: P&L if the trailing stop is hit. Right figure: P&L at the best price since TP1. '
  + `Both per share from the original entry, in percent. ${PERFORMANCE_CAVEAT}`;
/** v194 A3: why "delayed" shows. */
export const STATUS_STALE_HINT = "This position's price could not be freshly fetched; the number shown may be delayed.";

/**
 * Where a live position sits between its stop and its target (spec v18 Decision 5, redrawn by v277 §2.4): a static
 * dot in the band's colour, then `sb-price-ladder` drawing `ladderGeometry`. That function sits beside the parity
 * code (`positionProgress`, its Python twin and their fixture are unchanged); the server's `progress_pct`,
 * `entry_pct` and `blink_seconds` are no longer read here. The stop and target figures are the Plan column's
 * `sb-plan-cell` text, not repeated beside the bar (correction 5). Degraded states reuse `StatusIndicator`.
 * No per-status icon here (2026-09-14): a runner's trailing-stop icon sits in the ticker cell.
 */
@Component({
  selector: 'sb-status-cell',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [StatusIndicator, Hint, PriceLadder],
  template: `
    @if (geometry(); as g) {
      <span class="cell">
        <span class="dot" [class]="band()" aria-hidden="true"></span>
        @if (ends(); as e) {
          <span class="end neg">{{ e.stop }}</span>
        }
        <sb-price-ladder [geometry]="g" [liveR]="row().r_multiple ?? null" [words]="false" />
        @if (ends(); as e) {
          <span class="end pos">{{ e.best }}</span>
          <sb-hint [text]="endsHint" label="About the two P&L figures" align="left" />
        }
        @if (hint(); as h) {
          <span class="hint">{{ h.text }}</span>
          @if (h.reason) {
            <span class="reason">{{ h.reason }}</span>
          }
        }
        @if (row().current_price_stale) {
          <span class="hint stale">delayed</span>
          <sb-hint [text]="staleHint" label="About delayed prices" align="left" />
        }
      </span>
    } @else {
      <span class="cell no-bar">
        <sb-status-indicator [status]="row().status" />
        @if (hint(); as h) {
          <span class="hint">{{ h.text }}</span>
          @if (h.reason) {
            <span class="reason">{{ h.reason }}</span>
          }
        }
      </span>
    }
  `,
  styleUrl: './status-cell.component.scss',
})
export class StatusCell {
  readonly row = input.required<StatusCellRow>();
  protected readonly endsHint = STATUS_ENDS_HINT;
  protected readonly staleHint = STATUS_STALE_HINT;

  protected readonly geometry = computed(() => cellGeometry(this.row()));

  /** The dot's colour: the server's band; neutral on a previous close (spec v248 § 1d) or without a band. */
  protected readonly band = computed(() => {
    const r = this.row();
    return r.price_kind === 'prev_close' ? 'neutral' : (r.progress_band ?? 'neutral');
  });

  protected readonly hint = computed(() => priceHint(this.row()));

  /** Signed P&L % at both ends of a trailing runner's ladder, or null. */
  protected readonly ends = computed(() => {
    const r = this.row();
    if (r.bar_kind !== 'trailing' || r.stop_pnl_pct == null || r.best_pnl_pct == null) return null;
    const f = (v: number) => pct(v, 1);
    return { stop: f(r.stop_pnl_pct), best: f(r.best_pnl_pct) };
  });
}

/** The partial icon's tooltip on a live PARTIAL row: how much is still open.
 *  The status cell no longer prints it ("50% open"); it lives on the icon. */
export function partialOpenTitle(row: { status: string; banked_fraction?: number | null }): string | null {
  if (row.status !== 'PARTIAL') return null;
  if (row.banked_fraction == null) return 'Partially closed';
  return `Partially closed -- ${share((1 - row.banked_fraction) * 100)} still open`;
}
