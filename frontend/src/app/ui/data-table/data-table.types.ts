import { TemplateRef } from '@angular/core';

import { Viewport } from '../breakpoints';

/* The data table's contract — spec `2026-08-08-v14-angular-workspaces-design.md`
 * Decision 1, with one amendment recorded at `PageSpec` below.
 *
 * These types live apart from the component because all four call sites
 * (Trades, Analytics/Strategies, Risk, Watchlist) import `ColumnDef` to declare
 * their columns, and importing the component to get a type would drag the
 * whole table into files that only describe data.
 */

/** Which way a column is sorted. Structured rather than the API's `-field`
 *  string: the table must not know how the wire format spells a sort, and a
 *  store that translates one to the other is the only place that should. */
/**
 * How much room a row gets — spec v18 Decision 4.
 *
 * `compact` is the default: the table exists to show many rows at once. Kept
 * as a two-value union rather than a number so the two modes can differ in
 * WHICH columns they show, not merely in padding — which is the whole reason
 * column preferences are stored per density.
 */
export type Density = 'compact' | 'full';

export interface SortSpec {
  key: string;
  direction: 'asc' | 'desc';
}

/**
 * Pagination state, supplied as a unit or not at all.
 *
 * **Amends spec v14 Decision 1**, which made `total`, `page` and `perPage`
 * three separate required inputs. Only one of the four call sites paginates
 * (`GET /api/v1/trades`, the `Collection<T>` envelope); Analytics/Strategies,
 * Risk and Watchlist all return plain lists. Under the original contract each
 * of those three would have had to pass `total = rows.length`, which is
 * precisely what the spec's own Property 4 forbids — so the contract as
 * written pushed its worst anti-pattern into three of its four consumers.
 *
 * Passing `null` (the default) says "this data is not paginated": every row
 * given is rendered and no pager appears. Grouping the three together also
 * means `total` cannot drift out of step with `page` and `perPage`.
 */
export interface PageSpec {
  /** The count after filtering but BEFORE slicing — the pager's denominator.
   *  **Never `rows.length`.** A table handed `rows.length` silently shows a
   *  single page no matter how much data is behind it. */
  total: number;
  /** 1-based, matching the API's `page` parameter. */
  page: number;
  perPage: number;
}

/**
 * Where a column sits on the phone compact row -- v179 §3.1, §6a.1.
 *
 * Below `sm` a table with any rendered `compact` column draws each row as
 * two lines (identity and the number a trader checks first, then plan or
 * price context) and puts every other rendered column in a row drawer.
 * `order` sorts within a line; ties keep `visible` order.
 */
export interface CompactSlot {
  line: 1 | 2;
  order: number;
  /** Repeat this cell in the row drawer when it has an interactive hint:
   *  compact-row contents are inert, so the drawer makes it reachable. */
  drawer?: boolean;
}

/** What a phone compact-row tap does -- v179 §6a.4. `'drawer'` opens the
 *  table's own row drawer; `'emit'` only emits `rowActivate`, for a page
 *  that already owns a drawer for its rows. */
export type PhoneTap = 'drawer' | 'emit';

/** The row drawer's "Open full …" link -- v179 §6a.4. `commands` is a
 *  `routerLink` array; `label` is the whole link text, arrow included
 *  (e.g. 'Open full trade →'). */
export interface DetailLink {
  commands: unknown[];
  label: string;
}

/** What to show when there is nothing to show. */
export interface EmptyState {
  title: string;
  hint?: string;
  /** v277 §2.5: when rows will appear. Optional only until V277-41 gives every caller a sentence. */
  reason?: string;
}

/** The context a cell or row-expansion template is rendered against. */
export interface RowContext<T> {
  $implicit: T;
}

/**
 * One column. `key` is the identity used by `visible` and by sorting, and it
 * must match the API's sort field name when `sortable` is set.
 *
 * There is still no ordering property ON THE COLUMN, and there should not be:
 * order lives in the `visible` array, which the user arranges and SR12
 * persists. `columns` declares what exists and supplies the fallback order for
 * anything `visible` does not mention.
 *
 * This replaces a note saying the component deliberately could not express an
 * order at all. Spec v18 Decision 4 reverses that — see "Reversal recorded"
 * there for why, and `ui/table-prefs.ts` for the tolerance that makes a stale
 * saved order degrade rather than break.
 */
export interface ColumnDef<T> {
  key: string;
  header: string;

  /** Plain-text cell content. Ignored when `cell` is given. `null` renders as
   *  an em dash, because a value that has not been computed is not zero and
   *  not an empty string. */
  value?: (row: T) => string | number | null;

  /** Rich cell content — a status dot, a chip, an action button. Overrides
   *  `value`. Interactive content inside must be a real `<button>` or `<a>`;
   *  the table suppresses `rowActivate` for clicks that land on one. */
  cell?: TemplateRef<RowContext<T>>;

  /** Marks the column as a sort trigger. The table only emits `sortChange` —
   *  it never reorders `rows` itself. */
  sortable?: boolean;

  /** Right-aligned and set in the mono face. For money, percentages and
   *  counts, so digits line up down the column. */
  numeric?: boolean;

  /** Any CSS width. Left unset the column takes its content's width. */
  width?: string;

  /**
   * The narrowest viewport at which this column renders inline — v95 §4.1.
   *
   * Below it the column leaves the grid and renders in the row's detail
   * expansion instead. **Never hidden**: the parity gate asserts every
   * declared column is reachable at every viewport.
   *
   * Omitted means always inline, so a column that says nothing behaves
   * exactly as it did before v95. Note this is deliberately NOT the same
   * axis as `visible`: `visible` is what the USER chose to show, `inlineFrom`
   * is where the layout can afford to put it. A column the user hid is gone;
   * a column below its floor is one tap away.
   */
  inlineFrom?: Viewport;

  /**
   * The column's place on the phone compact row -- v179 §3.1.
   *
   * Extends the v95 declaration above rather than adding a second column
   * list: on a phone the compact row REPLACES pinned-cell inlining, and
   * `inlineFrom` keeps governing tablet and desktop. Omitted means the
   * column lives in the row drawer on a phone. A table where no rendered
   * column says anything keeps today's scroller.
   */
  compact?: CompactSlot;

  footer?: (rows: T[]) => string | number | null;

  /** An accessible explanation beside the total, in both table and compact
   *  layouts. Uses the same shown rows as `footer`. */
  footerHint?: (rows: T[]) => { text: string; label: string } | null;
}
