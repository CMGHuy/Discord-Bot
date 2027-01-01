import { Signal, signal } from '@angular/core';
import { TradeRow } from '../../api/models';
import { ColumnDef } from '../../ui/data-table/data-table.types';
import { figureText, positionPriceText } from '../../ui/position-format';
import { age, elapsedHours, held, num, shareCount, text } from '../../ui/format';
import { legLabel } from './leg-label';

/** What the `#` cell says as text -- the short plan id, then "Leg N of M"
 *  for a leg row (v194 B3). The table renders `#numCell`; this is what the
 *  phone drawer's "Hidden in this view" list and the compact card print
 *  when the column is not inline. Same 6-character trim as `shortId` in
 *  trades.ts and dashboard.ts. */
export function numText(row: TradeRow): string {
  const id = row.id.length > 6 ? row.id.slice(-6) : row.id;
  const leg = legLabel(row);
  return leg ? `${id} · ${leg}` : id;
}

/**
 * The columns the Trades list shows by default — spec 3 Decision 2.
 * v277 §2.4: the symbol is the first column and carries the row link; the short id `num` is a picker column.
 *
 * A short set, not eighteen. The old dashboard showed everything at once and
 * became unreadable; the remaining fields live in row expansion and are each
 * individually re-addable through the column picker, so nothing is lost, it is
 * merely not shouted.
 *
 * 'held' sits immediately left of 'opened_at' in both densities: how long a
 * position has been (or was) held is read together with when it started, and
 * the pair reads as one span rather than as two unrelated facts at opposite
 * ends of the row. It was previously in Full only, which meant the default
 * view could not answer "how long has this been running" at all.
 */
export const COMPACT_COLUMNS = [
  'ticker',
  'status',
  'confidence_level',
  'direction',
  'badge',
  'now',
  'plan',
  'pnl_pct',
  'r_multiple',
  'held',
  'opened_at',
  'closed_at',
];

/**
 * The compact order on a phone: outcome before plan.
 *
 * Below `sm` only TICKER, PLAN and P&L % stay inline (v95 C2), but PLAN is a
 * 12rem cell, so with the compact order the P&L % -- the one number a trader
 * opens a phone to read -- landed past the right edge behind the scroller
 * (measured at 390px, 2026-10-15). Same set, same density, P&L first.
 */
export const PHONE_COMPACT_COLUMNS = [
  ...COMPACT_COLUMNS.filter((key) => key !== 'pnl_pct' && key !== 'plan'),
  'pnl_pct',
  'plan',
].sort((a, b) => PHONE_RANK(a) - PHONE_RANK(b));

function PHONE_RANK(key: string): number {
  const lead = ['ticker', 'status', 'pnl_pct', 'plan'];
  const at = lead.indexOf(key);
  return at === -1 ? lead.length + COMPACT_COLUMNS.indexOf(key) : at;
}

/** The baseline for a density, phone-aware. Compact is the only density that
 *  re-orders: Full is an explicit request for width. */
export function baselineColumns(density: 'compact' | 'full', phone: boolean): string[] {
  if (density === 'full') return FULL_COLUMNS;
  return phone ? PHONE_COMPACT_COLUMNS : COMPACT_COLUMNS;
}

/** Trades' own defaults: the shared baseline without Held in compact, so the row fits 1440 (v277 width decision).
 *  Held stays in the picker and in a saved arrangement that has it; the Dashboard keeps it in its defaults. */
export function tradesBaselineColumns(density: 'compact' | 'full', phone: boolean): string[] {
  const base = baselineColumns(density, phone);
  return density === 'compact' ? base.filter((key) => key !== 'held') : base;
}

/**
 * Full adds what compact folds away: the risk/reward numbers, the setup
 * (strategy, horizon), and the realised amount. It is not "every column" —
 * the picker still exists for that.
 */
export const FULL_COLUMNS = [
  'ticker',
  'status',
  'confidence_level',
  'direction',
  'badge',
  'now',
  'plan',
  'risk_reward',
  'r_multiple',
  'strategy',
  'horizon',
  'pnl_pct',
  'realized_pnl_amount',
  'held',
  'opened_at',
  'closed_at',
];

/**
 * Columns the table pins: present in every density, absent from the picker,
 * immovable by drag or keyboard.
 *
 * Row actions are not a column the user chose to show — they are how a row is
 * operated. Hiding them would leave a table you can read and not use.
 */
export const PINNED_COLUMNS = ['actions'];

/** Persistence keys for the column preferences. Stable across releases.
 *
 *  Two ids over one set of definitions: the Dashboard and Trades render the
 *  same columns and must not share an arrangement. They are read for
 *  different reasons — one at a glance, one in depth — so a layout that suits
 *  one is not a layout that suits the other. */
export const TRADES_TABLE_ID = 'trades';
export const DASHBOARD_TABLE_ID = 'dashboard';

/**
 * Every column the Trades table can show.
 *
 * `key` doubles as the sort field for anything marked sortable, so those keys
 * must match the API's `TRADE_SORTABLE` set exactly — an unsortable field is a
 * 400 from the collection endpoint, not a silent no-op. The columns that are
 * merely displayable carry no `sortable`, which is why several obvious ones
 * (strategy, horizon, tier) are not clickable: the server does not sort by
 * them, and offering a control that 400s would be worse than not offering it.
 */
/**
 * The columns that never collapse into the row expansion on a tablet or
 * desktop -- v195 Phase 2, spec correction 8. Ticker, side, the plan (entry,
 * target and stop in one cell), the stop on its own, P&L, R, the tier and
 * the strategy badge stay in the priority columns wherever they are shown,
 * so a stop is never one tap away and a WEAK strategy never reads as
 * validated. `stop_loss` and `tier` are picker columns (in neither default
 * set): this fixes where they sit once picked. `badge` is a default column
 * and the one that also holds on a phone (`xs` floor, card line 2). TradeRow
 * has no risk amount, so no risk-$ column exists to protect here (Risk's own
 * table declares no floors at all). The Dashboard offers no badge column at
 * all (dashboard.helpers.ts's `dashboardColumns`).
 */
export const NEVER_COLLAPSED_COLUMNS = ['ticker', 'direction', 'plan', 'stop_loss', 'pnl_pct', 'r_multiple', 'tier', 'badge'] as const;

/* Column floors — v95 C2, amended 2026-09-28.
 *
 * Measured at 390px before v95: the visible four were #, STATUS, TICKER and
 * CONFIDENCE, with NOW, PLAN, P&L %, R, HELD and OPENED pushed off the right
 * edge behind a horizontal scroller. The columns a trader opens a phone to
 * check were exactly the hidden ones, while the status progress bar took
 * ~40% of the width.
 *
 * v95's fix: identity and outcome inline, the progress bar demoted,
 * everything the picker adds beyond the default twelve demoted furthest.
 * Demoted means one tap into the row detail, never gone.
 *
 * Amendment 2026-09-28 (supersedes the 2026-09-23 one that pulled NOW,
 * PLAN, HELD and CONFIDENCE inline everywhere and let `.scroller` take the
 * overflow): on a phone only TICKER, PLAN and P&L % stay inline — what the
 * desktop row leads with. Everything else, # and R included, is one tap on
 * the row's expand arrow into the detail accordion.
 *
 * v179 §3.1 -- the phone compact row. Below sm a phone shows each trade as
 * two lines: ticker, direction and P&L % (whose cell carries the amount);
 * then the plan (with its stop) and the status. That keeps money and the
 * stop on the row (§3.1 money floor). Every other rendered column, the row
 * actions and the expansion are in the row drawer. `inlineFrom` above keeps
 * governing tablet and desktop.
 *
 * v195 (correction 8): Stop and Tier take the `sm` floor, not `lg`, so on a
 * tablet a picked Stop or Tier column stays in the row; the new Badge
 * column is inline at every width. See NEVER_COLLAPSED_COLUMNS above.
 */
export function tradeColumns(now: Signal<number> = signal(Date.now())): ColumnDef<TradeRow>[] {
  return [
    // v277 §2.4: optional, in the picker only. The ticker cell is the row's link (the keyboard route into a row,
    // since row clicks are mouse-only by design); this column is the short id. No fixed width: a 6-char id.
    { key: 'num', header: '#', value: (row) => numText(row), inlineFrom: 'sm' },
    { key: 'status', header: 'Status', sortable: true, inlineFrom: 'md', compact: { line: 2, order: 2 } },
    { key: 'ticker', header: 'Ticker', value: (row) => row.ticker, sortable: true, inlineFrom: 'xs', compact: { line: 1, order: 1 } },
    { key: 'now', header: 'Now', value: (row) => positionPriceText(row), numeric: true, inlineFrom: 'sm' },
    { key: 'pnl_pct', header: 'P&L %', value: (row) => figureText(row.pnl_pct, 'pct', row.price_kind), numeric: true, sortable: true, inlineFrom: 'xs', compact: { line: 1, order: 3 } },
    { key: 'held', header: 'Held', value: (row) => held(row.closed_at ? row.held_hours : elapsedHours(row.opened_at, now())), numeric: true, sortable: true, inlineFrom: 'sm' },
    { key: 'actions', header: '', width: '1px', inlineFrom: 'lg' },

    /* -- individually re-addable through the column picker ---------------- */
    { key: 'entry', header: 'Entry', value: (row) => num(row.entry), numeric: true, sortable: true, inlineFrom: 'lg' },
    // v195 correction 8: never collapsed on a tablet (NEVER_COLLAPSED_COLUMNS).
    { key: 'stop_loss', header: 'Stop', value: (row) => num(row.stop_loss), numeric: true, inlineFrom: 'sm' },
    { key: 'target', header: 'Target', value: (row) => num(row.target1 ?? row.target), numeric: true, inlineFrom: 'lg' },
    { key: 'risk_reward', header: 'R:R', value: (row) => num(row.risk_reward), numeric: true, inlineFrom: 'lg' },
    // Rich cell (trades.ts's rMultipleCell) adds sb-magnitude beneath; value
    // is the fallback used wherever cell isn't wired up. v54 Task 28: signed()
    // not rMultiple() -- the header already names the unit ('R'), so the cell
    // does not repeat it down every row. v248 § 1f: a prev-close figure says so in text too.
    { key: 'r_multiple', header: 'R', value: (row) => figureText(row.r_multiple, 'r', row.price_kind), numeric: true, sortable: true, inlineFrom: 'sm' },
    { key: 'strategy', header: 'Strategy', value: (row) => text(row.strategy), inlineFrom: 'lg' },
    { key: 'horizon', header: 'Horizon', value: (row) => text(row.horizon), inlineFrom: 'lg' },
    { key: 'direction', header: 'Direction', width: '3.5rem', inlineFrom: 'sm', compact: { line: 1, order: 2 } },
    // v195 correction 8: the strategy badge (VALIDATED / WEAK) is a default
    // column that never collapses, phone card included -- a WEAK strategy
    // must never read as validated. The word is the cue; no colour needed.
    { key: 'badge', header: 'Badge', value: (row) => text(row.badge), inlineFrom: 'xs', compact: { line: 2, order: 3 } },
    // Entry, target and stop in one cell (SR8). Not sortable: there is no
    // single field behind it, and `sort=plan` is a 400 from the collection
    // endpoint. The three keys remain as separate columns for the picker.
    { key: 'plan', header: 'Plan', width: '12rem', inlineFrom: 'xs', compact: { line: 2, order: 1 } },
    { key: 'tier', header: 'Tier', inlineFrom: 'sm' },
    { key: 'confidence_level', header: 'Confidence', inlineFrom: 'md' },
    { key: 'shares', header: 'Shares', value: (row) => shareCount(row.shares), numeric: true, inlineFrom: 'lg' },
    { key: 'position_value', header: 'Deployed', value: (row) => num(row.position_value), numeric: true, inlineFrom: 'lg' },
    {
      key: 'realized_pnl_amount',
      header: 'Realised',
      value: (row) => num(row.realized_pnl_amount),
      numeric: true,
      sortable: true,
      inlineFrom: 'lg',
    },
    { key: 'exit_price', header: 'Exit', value: (row) => num(row.exit_price), numeric: true, sortable: true, inlineFrom: 'lg' },
    { key: 'opened_at', header: 'Opened', sortable: true, inlineFrom: 'md' },
    // Pairs with 'opened_at' (both describe when a position was live), so it
    // takes the same floor rather than the picker-only 'lg' tier.
    { key: 'closed_at', header: 'Closed', sortable: true, inlineFrom: 'md' },
    { key: 'origin', header: 'Origin', value: (row) => text(row.origin), inlineFrom: 'lg' },

    /* -- SR53: the plan's own columns ---------------------------------------
     *
     * These are what made the old plans board readable for a plan that has not
     * filled. A PENDING row has no `entry`, no `opened_at` and no `held_hours`
     * — all three describe an execution — so without these it is a row of em
     * dashes. Picker-addable rather than default: they are empty on a closed
     * position, which is most of the table most of the time. */

    // The stop-entry price still being waited on. `plan` (SR8) falls back to it
    // when there is no fill, so this column is for reading the two side by
    // side rather than for finding out there is a trigger at all.
    { key: 'trigger_price', header: 'Trigger', value: (row) => num(row.trigger_price), numeric: true, inlineFrom: 'lg' },
    { key: 'target2', header: 'Target 2', value: (row) => num(row.target2), numeric: true, inlineFrom: 'lg' },
    // The plans board's Age column. Sorts on the plan's creation, which is the
    // only time an unfilled plan has.
    {
      key: 'created_at',
      header: 'Created',
      value: (row) => (row.created_at ? age(row.created_at) : null),
      sortable: true,
      inlineFrom: 'lg',
    },
    // 0-100 composite from analytics.rank — badge, quality, regime, freshness.
    // Zero decimals: it is a ranking, and the third digit of a composite is
    // precision the inputs do not have.
    {
      key: 'follow_score',
      header: 'Follow',
      value: (row) => num(row.follow_score, 0),
      numeric: true,
      sortable: true,
      inlineFrom: 'lg',
    },
  ];
}

/**
 * The "Opened" instant for a row. A plan that was cancelled or expired never
 * filled, so it has no `opened_at`; its lifetime starts when it was posted, so
 * `created_at` stands in (the API already measures Held from the same point).
 */
export function openedAt(row: Pick<TradeRow, 'opened_at' | 'created_at' | 'status'>): string | null {
  if (row.opened_at) return row.opened_at;
  const status = row.status?.toUpperCase();
  return status === 'CANCELLED' || status === 'EXPIRED' ? (row.created_at ?? null) : null;
}

/**
 * Status filters, as a chip row.
 *
 * **Chips, not tabs.** Tabs would reintroduce the "separate page per state"
 * model that collapsing Plans, Journal and the two dashboard tables into one
 * Trades workspace exists to abolish — spec v14 Decision 4 says so outright.
 *
 * **Two parameters, one row.** `status` and `outcome` are different questions
 * — `status` is where the position is in its lifecycle, `outcome` is how it
 * ended — and win and loss are indistinguishable by status, because both
 * normalise to CLOSED. So each chip names the parameter it filters on, and
 * only one is ever set at a time.
 *
 * NG54: before that, every chip sent `status` and five of the six matched
 * nothing. `status=win` was querying a field that never holds "win", and
 * `status=cancelled` was case-mismatched against CANCELLED. It read as "no
 * trades in that state" rather than as a bug, which is why it survived to
 * the acceptance gate.
 */
export interface StatusChip {
  value: string;
  label: string;
  /** Which query parameter this chip drives. */
  param: 'status' | 'outcome';
}

export const STATUS_CHIPS: StatusChip[] = [
  // Pending was missing entirely, which left the old /plans page — whose
  // whole purpose was listing un-filled plans — with no equivalent here.
  { value: 'PENDING', label: 'Pending', param: 'status' },
  // `open` is a server-side alias for ACTIVE-or-PARTIAL. One chip, because
  // "is my position live" is one question.
  { value: 'open', label: 'Open', param: 'status' },
  // The lifecycle's other end, and the only one that was unreachable: Win
  // and Loss between them cover only the trades that HAVE an outcome, so a
  // scratch (closed at break-even, outcome neither) matched no chip at all,
  // and there was no way to ask "everything that is done" in one click --
  // which is the Dashboard's own Closed group, whose "All N →" link lands
  // here on exactly this filter. Exact-match on the normalised status, the
  // same field `_filter_by_status` compares case-insensitively, so it also
  // picks up the legacy v1 rows that map to CLOSED.
  { value: 'CLOSED', label: 'Closed', param: 'status' },
  { value: 'win', label: 'Win', param: 'outcome' },
  { value: 'loss', label: 'Loss', param: 'outcome' },
  { value: 'CANCELLED', label: 'Cancelled', param: 'status' },
  { value: 'EXPIRED', label: 'Expired', param: 'status' },
];

/**
 * The URL patch for a chip selection — both parameters, always.
 *
 * Writing both is the point. Setting only the one a chip uses would leave the
 * other behind on a switch: going from Win to Cancelled would navigate to
 * `?outcome=win&status=CANCELLED`, the server would intersect them, and the
 * table would be empty under a chip that looks selected. Passing `null` for
 * an unselected chip is also how "All" clears both.
 */
export function chipQuery(value: string | null): {
  status: string | null;
  outcome: string | null;
} {
  const chip = STATUS_CHIPS.find((c) => c.value === value);
  return {
    status: chip?.param === 'status' ? chip.value : null,
    outcome: chip?.param === 'outcome' ? chip.value : null,
  };
}
