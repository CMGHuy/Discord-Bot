import { NgTemplateOutlet } from '@angular/common';
import {
  type AnimationCallbackEvent,
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  TemplateRef,
  afterRenderEffect,
  computed,
  effect,
  inject,
  input,
  linkedSignal,
  output,
  signal,
  untracked,
  viewChild,
} from '@angular/core';

import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NavigationStart, Router, RouterLink } from '@angular/router';
import { filter } from 'rxjs';

import { AttentionCue } from '../attention/attention';
import { SbAttention } from '../attention/attention.directive';
import { AttentionService } from '../attention/attention.service';
import { Drawer } from '../layout';
import { EmptyStateComponent } from '../empty-state';
import { Hint } from '../hint';
import { Icon } from '../icon';
import { MotionService } from '../motion/motion.service';
import { PaginationComponent } from '../pagination';
import { SelectionModel } from '../selection';
import { SplitDetail, SplitHost } from '../split-host';
import { Viewport, ViewportService } from '../breakpoints';
import { isInline } from '../priority';
import { PreferencesStore } from '../../stores/preferences.store';
import { readTablePerPage, writeTablePerPage } from '../table-prefs';
import { compactLines, drawerColumns, hasCompact } from './compact';
import { EMPTY_ROW_DIFF, RowMotionDiff, playRowEnter, playRowLeave, rowMotionDiff } from './row-motion';
import {
  ColumnDef,
  DetailLink,
  PhoneTap,
  EmptyState,
  PageSpec,
  RowContext,
  SortSpec,
} from './data-table.types';

/** How long `loading` must stay true before the spinner shows -- see
 *  `DataTable.showSpinner`'s own comment for why this exists at all. */
export const SPINNER_DELAY_MS = 200;

/** Column keys that name a row, in preference order. */
const PIN_KEYS = ['ticker', 'symbol'];

/** v277 §2.4: the table is wider than its scroller (one rounding pixel tolerated). */
export function overflowsX(box: { scrollWidth: number; clientWidth: number }): boolean {
  return box.scrollWidth > box.clientWidth + 1;
}

/** ↑/↓ on a grid table (spec v254 §1.2); ←/→ stay the row's own. */
const GRID_STEP: Readonly<Record<string, 1 | -1>> = { ArrowDown: 1, ArrowUp: -1 };

/** Same keys in any order: a re-sort or a refresh of the same rows is not a change of set. */
function sameKeySet(a: readonly string[], b: readonly string[]): boolean {
  if (a.length !== b.length) return false;
  const keys = new Set(a);
  return b.every((key) => keys.has(key));
}

/**
 * The load-bearing table — spec `2026-08-08-v14-angular-workspaces-design.md`
 * Decision 1. Trades, Analytics/Strategies, Risk and Watchlist all render
 * through this one component, which is why it was built and settled before any
 * of them started: discovering the API is wrong afterwards means rewriting
 * four workspaces.
 *
 * Five properties the contract enforces, none of which are conveniences:
 *
 *  1. **Server-side everything.** Sorting and paging emit events; this
 *     component never reorders or slices `rows`. The API already works this
 *     way, and a table that sorts only the page it can see is the specific bug
 *     that convention exists to prevent.
 *  2. **`visible` is a set of keys and its order is ignored.** Render order
 *     comes from `columns`. There is no ordering input, so the drag-to-reorder
 *     behaviour that was removed cannot creep back in through a call site.
 *  3. **Row expansion is the caller's template**, not a config object — every
 *     workspace expands into something different, and the alternative slowly
 *     reinvents templates as JSON.
 *  4. **`pagination.total` is post-filter, pre-slice.** See `PageSpec`.
 *  5. **No data access.** This component cannot fetch and does not know a
 *     store exists.
 *
 * The pager and the empty state are `PaginationComponent` and
 * `EmptyStateComponent` (NG39). They live outside this file because Dashboard
 * and the Analytics panels need an empty state without a table, but the table
 * still owns *when* they appear — a caller cannot forget to render the pager.
 */
@Component({
  selector: 'sb-data-table',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [NgTemplateOutlet, EmptyStateComponent, Hint, Icon, PaginationComponent, Drawer, RouterLink, SbAttention, SplitDetail, SplitHost],
  host: { '[class.scrolls]': 'scrolls()' },
  template: `
    <!-- v254 §1.3: a rowDetail table opens its detail at every width. -->
    @if (rowDetail(); as detailTpl) {
      <sb-split-host [selection]="detailSelection()" [heading]="detailHeading()" [pageKey]="detailKey()" drawerClass="row-drawer">
        <div split-list><ng-container [ngTemplateOutlet]="listTpl" /></div>
        <ng-template sbSplitDetail let-id>
          @if (rowFor(id); as row) {
            <div class="detail-body"><ng-container [ngTemplateOutlet]="detailTpl" [ngTemplateOutletContext]="{ $implicit: row }" /></div>
            @if (compact()) { <ng-container [ngTemplateOutlet]="rowDump" [ngTemplateOutletContext]="{ $implicit: row }" /> }
          }
        </ng-template>
      </sb-split-host>
    } @else {
      <ng-container [ngTemplateOutlet]="listTpl" />
    }

    <ng-template #listTpl>
    <div class="wrap" [class.phone]="phone()" [attr.aria-busy]="loading()">
      @if (showSpinner()) {
        <span class="loading-spinner" aria-hidden="true"></span>
      }
      @if (sortOptions().length) {
        <label class="phone-sort">
          <span class="sb-label">Sort</span>
          <select (change)="onPhoneSort($any($event.target).value)">
            @if (!sortValue()) { <option value="" selected disabled>Unsorted</option> }
            @for (option of sortOptions(); track option.value) {
              <option [value]="option.value" [selected]="option.value === sortValue()">{{ option.label }}</option>
            }
          </select>
        </label>
      }
      @if (compact()) {
        <!-- v179 §3.1: two lines per row, the whole row one button. Cells
             render through #cellTemplate, the same template the drawer uses. -->
        <ul class="compact-list">
          @for (row of shownRows(); track rowKey()(row)) {
            <li class="compact-row" [class]="rowClass()(row)" [sbAttention]="cueOf(row)" (animate.enter)="onRowEnter($event, row)" (animate.leave)="onRowLeave($event, row)">
              <button type="button" class="compact-hit" [attr.aria-labelledby]="compactLabelledBy(row)" (click)="onCompactTap(row)">
                @for (line of compactRow(); track line.name) {
                  <span [class]="line.name" [id]="compactLineId(row, line.name)" inert>
                    @for (col of line.columns; track col.key) {
                      <span class="compact-cell" [class.num]="col.numeric" [attr.data-col]="col.key">
                        <ng-container [ngTemplateOutlet]="cellTemplate" [ngTemplateOutletContext]="{ $implicit: col, row: row }" />
                      </span>
                    }
                  </span>
                }
              </button>
            </li>
          }
        </ul>
        @if (compactFooter().length) {
          <p class="compact-footer">
            @for (col of compactFooter(); track col.key) {
              <span class="compact-total" [attr.data-col]="col.key">
                <span class="sb-label">{{ col.header }}</span>
                <span class="num"><ng-container [ngTemplateOutlet]="footerTemplate" [ngTemplateOutletContext]="{ $implicit: col }" /></span>
              </span>
            }
          </p>
        }
      } @else {
      <div #scroller class="scroller" [attr.tabindex]="gridSelection() ? null : 0">
      <table [attr.role]="gridSelection() ? 'grid' : null" [attr.tabindex]="gridSelection() ? 0 : null"
             [attr.aria-activedescendant]="activeRowId()" (keydown)="onGridKeydown($event)">
        <thead>
          <tr>
            @if (hasDetail()) {
              <th class="expander-cell"><span class="sr-only">Show more</span></th>
            }
            @for (col of inlineColumns(); track col.key) {
              <th
                class="sb-label"
                [style.width]="col.width"
                [class.num]="col.numeric"
                [class.pin]="col.key === pinKey()"
                [class.dragging]="dragging() === col.key"
                [attr.aria-sort]="ariaSort(col)"
                [attr.draggable]="isPinned(col.key) ? null : 'true'"
                [attr.tabindex]="isPinned(col.key) ? null : 0"
                [attr.aria-label]="isPinned(col.key) ? null : col.header + ' column, arrow keys to reorder'"
                (dragstart)="onDragStart(col.key, $event)"
                (dragover)="onDragOver(col.key, $event)"
                (drop)="onDrop(col.key, $event)"
                (dragend)="onDragEnd()"
                (keydown)="onHeaderKeydown(col.key, $event)"
              >
                @if (col.sortable) {
                  <button type="button" class="sort sb-hit" (click)="toggleSort(col)">
                    <span>{{ col.header }}</span>
                    <span class="arrow" aria-hidden="true">{{ arrow(col) }}</span>
                  </button>
                } @else {
                  {{ col.header }}
                }
              </th>
            }
          </tr>
        </thead>

        <tbody>
          @for (row of shownRows(); track rowKey()(row)) {
            <tr class="row" [class]="rowClass()(row)" [class.selected]="isSelected(row)" [sbAttention]="cueOf(row)"
                [attr.id]="gridSelection() ? 'row-' + rowKey()(row) : null"
                [attr.aria-selected]="gridSelection() ? isSelected(row) : null" (click)="activate(row, $event)"
                (animate.enter)="onRowEnter($event, row)" (animate.leave)="onRowLeave($event, row)">
              @if (hasDetail()) {
                <td class="expander-cell detail-cell">
                  <button
                    type="button"
                    class="expander detail-toggle"
                    [attr.aria-expanded]="isExpanded(row)"
                    [attr.aria-label]="(isExpanded(row) ? 'Show less for ' : 'Show more for ') + rowLabel(row)"
                    (click)="toggleExpanded(row)"
                  >
                    <sb-icon [name]="isExpanded(row) ? 'down' : 'expand'" title="" />
                  </button>
                </td>
              }
              @for (col of inlineColumns(); track col.key) {
                <td [class.num]="col.numeric" [class.pin]="col.key === pinKey()" [attr.data-att-chip]="col.key === pinKey() ? '' : null">
                  @if (col.cell; as cellTemplate) {
                    <ng-container
                      [ngTemplateOutlet]="cellTemplate"
                      [ngTemplateOutletContext]="{ $implicit: row }"
                    />
                  } @else {
                    {{ text(col, row) }}
                  }
                </td>
              }
            </tr>

            @if (hasDetail() && isExpanded(row)) {
              <tr class="expansion row-detail" (animate.enter)="onRowEnter($event, row)" (animate.leave)="onRowLeave($event, row, false)">
                <td [attr.colspan]="colspan()">
                  <div class="expansion-view">
                    @for (col of demotedColumns(); track col.key) {
                      <div class="detail-item">
                        <span class="detail-label sb-label">{{ col.header }}</span>
                        <span class="detail-value">
                          @if (col.cell; as cellTemplate) {
                            <ng-container
                              [ngTemplateOutlet]="cellTemplate"
                              [ngTemplateOutletContext]="{ $implicit: row }"
                            />
                          } @else {
                            {{ text(col, row) }}
                          }
                        </span>
                      </div>
                    }
                    @if (expansion(); as expansionTemplate) {
                      <ng-container
                        [ngTemplateOutlet]="expansionTemplate"
                        [ngTemplateOutletContext]="{ $implicit: row }"
                      />
                    }
                  </div>
                </td>
              </tr>
            }
          }
          @for (slot of fillerRows(); track slot) {
            <tr class="filler" aria-hidden="true"><td [attr.colspan]="colspan()"></td></tr>
          }
        </tbody>
        @if (hasFooter()) {
          <tfoot><tr>
            @if (hasDetail()) { <td class="expander-cell"></td> }
            @for (col of inlineColumns(); track col.key) {
              <td [class.num]="col.numeric"><ng-container [ngTemplateOutlet]="footerTemplate" [ngTemplateOutletContext]="{ $implicit: col }" /></td>
            }
          </tr></tfoot>
        }
      </table>
      </div>
      }

      @if (showEmptyState(); as state) {
        <sb-empty-state [title]="state.title" [hint]="state.hint" [reason]="state.reason ?? ''" />
      }

      <!-- v195 correction 7: one pager per table, at the bottom only. -->
      @if (activePagination(); as page) {
        <sb-pagination [pagination]="page" [showPerPage]="activeShowPerPage()" [announce]="true"
          [perPageChoice]="perPageChoice()"
          (pageChange)="onPage($event)" (perPageChange)="onPerPage($event)" />
      }
    </div>
    </ng-template>


    <!-- v179 §3.1 / §6a.4: the generic row drawer -- columns outside the
         compact row, plus opted-in interactive cells (v194), through the same
         #cellTemplate, then the call site's expansion and the detail link.
         Component state only. -->
    @if (rowDetail() === null && phoneTap() === 'drawer' && (compact() || drawerRow() !== null)) {
      <sb-drawer class="row-drawer" [open]="drawerRow() !== null && compact()" [heading]="drawerHeading()"
                 (closed)="drawerRow.set(null)">
        @if (drawerRow(); as row) { <ng-container [ngTemplateOutlet]="rowDump" [ngTemplateOutletContext]="{ $implicit: row }" /> }
      </sb-drawer>
    }

    <!-- The phone column dump (v179 §6a.4): the row drawer's body, and a
         rowDetail table's phone detail after its template (v254 Handoff 14). -->
    <ng-template #rowDump let-row>
      <dl class="drawer-fields">
        @for (col of drawerFields(); track col.key) {
          <div class="drawer-field" [attr.data-col]="col.key">
            <dt class="sb-label">{{ col.header || 'Actions' }}</dt>
            <dd [class.num]="col.numeric">
              <ng-container [ngTemplateOutlet]="cellTemplate" [ngTemplateOutletContext]="{ $implicit: col, row: row }" />
            </dd>
          </div>
        }
      </dl>
      @if (expansion(); as expansionTemplate) {
        <div class="drawer-expansion">
          <ng-container [ngTemplateOutlet]="expansionTemplate" [ngTemplateOutletContext]="{ $implicit: row }" />
        </div>
      }
      @if (linkFor(row); as link) {
        <a class="drawer-detail-link" [routerLink]="link.commands" (click)="closeRowViews()">{{ link.label }}</a>
      }
    </ng-template>

    <ng-template #footerTemplate let-col>
      {{ footerText(col) }}
      @if (col.footerHint?.(shownRows()); as hint) {
        <sb-hint [text]="hint.text" [label]="hint.label" />
      }
    </ng-template>

    <!-- One renderer per column (v179 §6a.2): the column's own cell template,
         else its text with the em-dash rule. Compact rows and the row drawer
         both render through this. -->
    <ng-template #cellTemplate let-col let-row="row">
      @if (col.cell; as cell) {
        <ng-container [ngTemplateOutlet]="cell" [ngTemplateOutletContext]="{ $implicit: row }" />
      } @else {
        {{ text(col, row) }}
      }
    </ng-template>
  `,
  styleUrl: './data-table.component.scss',
})
export class DataTable<T> {
  private static nextCompactId = 0;
  private readonly compactId = `sb-compact-${DataTable.nextCompactId++}`;
  readonly rows = input.required<T[]>();
  /** The full set, in the order they are meant to render. */
  readonly columns = input.required<ColumnDef<T>[]>();
  /** Column keys. A set, not a sequence — see property 2. */
  readonly visible = input.required<string[]>();
  /** Stable identity per row: the `@for` track and the expansion key. */
  readonly rowKey = input.required<(row: T) => string>();
  /** An extra CSS class for the whole row (or card), or null for none --
   *  e.g. a blink animation on a row whose date is imminent. Optional and a
   *  no-op when unset, so the three other call sites are unaffected. */
  readonly rowClass = input<(row: T) => string | null>(() => null);

  /** v253 §2: a row's attention cue (ring, chip, halo), or null. Opening a row
   *  here -- a click, a card tap, the row drawer -- marks its cue seen. */
  readonly rowAttention = input<((row: T) => AttentionCue | null) | null>(null);
  private readonly attention = inject(AttentionService);

  protected cueOf(row: T): AttentionCue | null {
    return this.rowAttention()?.(row) ?? null;
  }

  private opened(row: T): void {
    const cue = this.cueOf(row);
    if (cue) this.attention.markSeen(cue);
  }

  readonly sort = input<SortSpec | null>(null);
  /** `null` means this data is not paginated: render every row, show no
   *  pager. See `PageSpec` for why this is one input rather than three. */
  readonly pagination = input<PageSpec | null>(null);
  /** Keep short pages at a consistent table height unless a compact panel
   * should end directly after its last meaningful row. */
  readonly fillPage = input(true);
  readonly loading = input(false);
  readonly expansion = input<TemplateRef<RowContext<T>> | null>(null);
  readonly emptyState = input<EmptyState | null>(null);

  readonly sortChange = output<SortSpec>();
  readonly pageChange = output<number>();
  readonly visibleChange = output<string[]>();
  readonly rowActivate = output<T>();

  /** Columns the user may not move. Dragging one, or dropping onto one, is a
   *  no-op rather than a silently-refused gesture that looks broken. */
  readonly pinned = input<string[]>([]);
  /** Emitted with the full new order whenever a column is moved. */
  readonly reorder = output<string[]>();

  /** Forwarded to the pager. The table does not own paging policy —
   *  it renders the control and passes the choice back up. */
  readonly showPerPage = input(false);
  readonly perPageChange = output<number>();
  /** What the user picked, for a server-paged table whose `pagination.perPage`
   *  is not it ("All" comes back as the API's cap). Forwarded to the pager. */
  readonly perPageChoice = input<number | null>(null);

  /**
   * Opt-in client-side paging over `rows`, keyed by this table id (v167).
   * For tables whose data is already fully in hand and whose call site does
   * not page. The table then slices `rows` itself, owns the rows-per-page
   * choice (saved per table and device class) and shows the pager -- so
   * property 1 above holds for every server-paged or caller-paged table, and
   * this is the one deliberate, explicit exception.
   */
  readonly clientPaging = input<string | null>(null);
  private readonly preferences = inject(PreferencesStore);
  private readonly requestedPage = signal(1);
  private readonly clientPerPage = computed(() => {
    const id = this.clientPaging();
    return id === null ? null : readTablePerPage(this.preferences.values(), id, this.viewportService.isNarrow());
  });
  /** Smallest option: at or below it there is nothing to page or resize. */
  private static readonly MIN_PAGEABLE = 5;
  protected readonly activePagination = computed<PageSpec | null>(() => {
    const perPage = this.clientPerPage();
    if (perPage === null) return this.pagination();
    const total = this.rows().length;
    if (total <= DataTable.MIN_PAGEABLE) return null;
    const pages = perPage > 0 ? Math.max(1, Math.ceil(total / perPage)) : 1;
    return { total, page: Math.min(this.requestedPage(), pages), perPage };
  });
  protected readonly activeShowPerPage = computed(() => this.clientPerPage() !== null || this.showPerPage());
  protected readonly shownRows = computed(() => {
    const rows = this.rows();
    const page = this.activePagination();
    if (this.clientPerPage() === null || !page || page.perPage <= 0) return rows;
    const start = (page.page - 1) * page.perPage;
    return rows.slice(start, start + page.perPage);
  });
  /**
   * v256 §1 list insert and remove, opt-in for tables whose rows change
   * while the reader watches (positions, trades, risk, watchlist, ticker
   * detail). Off by default: analytics and report tables change rows on a
   * scope or tab change, which must stay still (index Handoff 5).
   */
  readonly rowMotion = input(false);
  private readonly motion = inject(MotionService);
  private readonly shownKeys = computed(
    () => this.shownRows().map((row) => this.rowKey()(row)),
    { equal: sameKeySet },
  );
  /** The keys that arrived and left since the previous set; live only when the two sets overlap. */
  protected readonly rowDiff = linkedSignal<readonly string[], RowMotionDiff>({
    source: this.shownKeys,
    computation: (next, previous) => rowMotionDiff(previous?.source ?? [], next),
  });
  /**
   * Leaving rows still folding; `fillerRows` holds that many slots back (index
   * Handoff 8). A new live removal adds to the folds still running rather than
   * replacing them; only rows that will fold count, so nothing is left owed.
   */
  protected readonly leavingCount = linkedSignal<RowMotionDiff, number>({
    source: this.rowDiff,
    computation: (diff, previous) => (previous?.value ?? 0) + untracked(() => this.foldingCount(diff)),
  });
  /** The entering keys already played for one diff: a recreated element (phone/desktop swap, a detail opened later) replays nothing (index Handoff 5). */
  private played: { diff: RowMotionDiff; keys: Set<string> } = { diff: EMPTY_ROW_DIFF, keys: new Set() };

  /**
   * A row that arrived in a live change slides and tints once; enter never
   * blocks. The diff is read before any gate: every render that creates or
   * destroys a row reads it, so its `previous` is always the last rendered set.
   */
  protected onRowEnter(event: AnimationCallbackEvent, row: T): void {
    const diff = this.rowDiff();
    if (this.rowMotion() && this.firstPlay(diff, this.rowKey()(row))) playRowEnter(event.target);
    event.animationComplete();
  }

  private firstPlay(diff: RowMotionDiff, key: string): boolean {
    if (!diff.entering.has(key)) return false;
    if (this.played.diff !== diff) this.played = { diff, keys: new Set() };
    if (this.played.keys.has(key)) return false;
    this.played.keys.add(key);
    return true;
  }

  private foldingCount(diff: RowMotionDiff): number {
    return diff.live && this.rowMotion() && this.motion.animate() ? diff.leaving.size : 0;
  }

  /** A row that left in a live change folds before Angular removes it; anything else goes at once. */
  protected onRowLeave(event: AnimationCallbackEvent, row: T, counts = true): void {
    // Count this diff now, under the gate of the removal: a lazy count read later (the OS
    // setting flipped, pagination appeared) would owe folds for rows long gone.
    this.leavingCount();
    if (!this.leaveFolds(row)) {
      event.animationComplete();
      return;
    }
    playRowLeave(event.target as HTMLElement, true, () => {
      event.animationComplete();
      if (counts) this.leavingCount.update((n) => Math.max(0, n - 1));
    });
  }

  private leaveFolds(row: T): boolean {
    const diff = this.rowDiff();
    if (!this.rowMotion() || !this.motion.animate()) return false;
    return diff.live && diff.leaving.has(this.rowKey()(row));
  }

  protected onPage(page: number): void {
    this.closeRowViews();
    if (this.clientPaging() === null) this.pageChange.emit(page);
    else this.requestedPage.set(page);
  }
  protected onPerPage(perPage: number): void {
    const id = this.clientPaging();
    if (id === null) { this.perPageChange.emit(perPage); return; }
    this.requestedPage.set(1);
    this.preferences.update((prefs) => writeTablePerPage(prefs, id, this.viewportService.isNarrow(), perPage));
  }

  /** The key currently being dragged, or null. Signal rather than a field so
   *  the header can style itself while the drag is in flight. */
  protected readonly dragging = signal<string | null>(null);

  /**
   * True only once `loading` has stayed true for `SPINNER_DELAY_MS`.
   *
   * Every refetch -- an event-stream push, a Today/All days toggle, a sort
   * click -- keeps the previous `rows` on screen rather than clearing them
   * first (correct: a table that flashes empty on every poll is worse than
   * one that shows slightly stale data for a moment). But that leaves NO
   * feedback that anything is happening at all beyond a 40% opacity dim
   * (`.wrap[aria-busy]` below), which most local/event-driven fetches clear
   * in well under a human's reaction time -- so the dim reads as a flicker
   * or a rendering glitch rather than "updating", which is the "frozen"
   * complaint this exists to fix. Gating the spinner on a short delay is
   * what stops that flicker showing up as a SECOND flicker of its own: a
   * fetch that settles inside the delay never shows a spinner at all, and
   * one that takes longer gets an unambiguous "this is working" signal
   * instead of just a hair less contrast.
   */
  protected readonly showSpinner = signal(false);

  constructor() {
    effect((onCleanup) => {
      if (!this.loading()) {
        this.showSpinner.set(false);
        return;
      }
      const timer = setTimeout(() => this.showSpinner.set(true), SPINNER_DELAY_MS);
      onCleanup(() => clearTimeout(timer));
    });

    // v179 §6a.5: a navigation closes the row drawer. Router is providedIn
    // root, so this needs no provideRouter in a test that never navigates.
    inject(Router).events
      .pipe(filter((event) => event instanceof NavigationStart), takeUntilDestroyed())
      .subscribe(() => this.closeRowViews());
    // v207: the drawer follows its row by key. A replaced row (a status
    // change) shows its new values; a row that left `rows` (a deleted
    // account) closes the drawer instead of offering commands on it.
    effect(() => {
      const open = this.drawerRow();
      if (open === null) return;
      const key = this.rowKey()(open);
      const fresh = this.rows().find((row) => this.rowKey()(row) === key) ?? null;
      if (fresh !== open) this.drawerRow.set(fresh);
    });

  }

  /** Expanded rows, by `rowKey`. Keyed rather than indexed so a refetch that
   *  reorders or repages the rows does not leave a different row expanded. */
  private readonly expanded = signal<ReadonlySet<string>>(new Set());

  /** Order comes from `visible`, which SR14 made an ordered list.
   *
   *  Built by looking each key up rather than by filtering `columns`, because
   *  filtering would silently reimpose the declaration order and make a
   *  reorder look like it had not taken. Unknown keys are skipped: `visible`
   *  can arrive from a saved preference, and SR12's reader is tolerant for
   *  the same reason. */
  protected readonly renderedColumns = computed(() => {
    const byKey = new Map(this.columns().map((column) => [column.key, column]));
    return this.visible()
      .map((key) => byKey.get(key))
      .filter((column): column is ColumnDef<T> => column !== undefined);
  });

  /**
   * Phone mode below `sm` — v80 D4, narrowed by v179 §3.1.
   *
   * A table that declares a compact slot on any rendered column
   * (`ColumnDef.compact`) renders COMPACT ROWS below `sm`: two lines per
   * row, no header row, the phone sort select and the pager kept, column
   * footers as one totals line, and a tap that opens the row drawer or only
   * emits (`phoneTap`). This reverses v80's "NOT cards" on purpose (spec
   * v179 §6b.9): measured at 390px, the pinned-column table showed two
   * columns and hid the rest behind a thin scrollbar.
   *
   * A table that declares nothing keeps v80's pinned identity column and
   * sort select. The test 'keeps the table below the breakpoint for a table
   * that declares no compact row' is that path's record, so nothing
   * regresses before a table is migrated.
   *
   * Driven by the viewport rather than by an input, so no call site has to
   * remember to ask for it. `cardsAt` keeps its name and type for the same
   * reason it always had them: jsdom does not lay out, so forcing the mode is
   * the only way a test can reach it.
   */
  private readonly viewportService = inject(ViewportService);
  readonly cardsAt = input<boolean | null>(null);
  protected readonly phone = computed(
    () => this.cardsAt() ?? this.viewportService.isPhone(),
  );

  /** v179 §3.1: phone, and something rendered declares a slot. Reads
   *  `visible`, so hiding every compact column brings the scroller back. */
  protected readonly compact = computed(
    () => this.phone() && hasCompact(this.columns(), this.visible()),
  );

  /** The compact row's non-empty lines, named for their CSS class. */
  protected readonly compactRow = computed(() => {
    const { line1, line2 } = compactLines(this.columns(), this.visible());
    return [
      { name: 'line1', columns: line1 },
      { name: 'line2', columns: line2 },
    ].filter((line) => line.columns.length > 0);
  });

  /** Footers in compact mode: every rendered column that has one -- there
   *  is no inline set to restrict them to. */
  protected readonly compactFooter = computed(() =>
    this.rows().length > 0 ? this.renderedColumns().filter((column) => column.footer) : [],
  );


  /**
   * What a phone compact-row tap does -- v179 §6a.4. `'drawer'` opens this
   * table's own row drawer; `'emit'` only emits `rowActivate`, for a page
   * that already owns a drawer for its rows (Research ledger, Dashboard
   * positions). Never both: one tap never opens two drawers. Tablet and
   * desktop rows are unaffected and emit `rowActivate` as before.
   */
  readonly phoneTap = input<PhoneTap>('drawer');
  /** The drawer's "Open full …" link, or null for a table with no detail
   *  page (Risk, Research registry). */
  readonly detailLink = input<((row: T) => DetailLink | null) | null>(null);

  /** The row the drawer shows. Component state, never the URL (§6a.5). */
  protected readonly drawerRow = signal<T | null>(null);
  protected readonly drawerFields = computed(() => drawerColumns(this.columns(), this.visible()));
  protected readonly drawerHeading = computed(() => {
    const row = this.drawerRow();
    return row === null ? '' : this.rowLabel(row);
  });

  /** v254 §1.3: the row's detail, opened at every width through sb-split-host.
   *  Null keeps the phone-only row drawer above, unchanged. */
  readonly rowDetail = input<TemplateRef<{ $implicit: T }> | null>(null);
  /** A page-owned selection (v254 §1.2): the table highlights it and steps it
   *  with ↑/↓; a rowDetail table without one uses its own. */
  readonly selection = input<SelectionModel | null>(null);

  private readonly rowIds = computed(() => this.shownRows().map((row) => this.rowKey()(row)));
  private readonly ownSelection = new SelectionModel(this.rowIds);
  protected readonly detailSelection = computed(() => this.selection() ?? this.ownSelection);
  /** The selection the grid drives, or null for a plain table. */
  protected readonly gridSelection = computed(() => (this.rowDetail() ? this.detailSelection() : this.selection()));
  protected readonly activeRowId = computed(() => {
    const selection = this.gridSelection();
    const id = selection?.selected() ?? null;
    return id === null || selection!.vanished() ? null : `row-${id}`;
  });
  /** The open row's name; a vanished row keeps it, so the drawer or pane stays named. */
  protected readonly detailHeading = linkedSignal<{ id: string | null; label: string }, string>({
    source: () => {
      const id = this.detailSelection().selected();
      const row = this.rowFor(id);
      return { id, label: row === null ? '' : this.rowLabel(row) };
    },
    computation: ({ id, label }, previous) => label || (previous?.source.id === id ? previous.value : ''),
  });
  /** Names the remembered divider position (V254-13). */
  protected readonly detailKey = computed(() => `table.${this.clientPaging() ?? 'rows'}`);

  protected rowFor(id: string | null): T | null {
    return id === null ? null : (this.rows().find((row) => this.rowKey()(row) === id) ?? null);
  }

  protected isSelected(row: T): boolean {
    return this.gridSelection()?.selected() === this.rowKey()(row);
  }

  protected linkFor(row: T): DetailLink | null {
    const link = this.detailLink();
    return link === null ? null : link(row);
  }

  /** Closes the table's own row views: the phone drawer and its own detail. */
  protected closeRowViews(): void {
    this.drawerRow.set(null);
    this.ownSelection.clear();
  }

  /** ↑/↓ on the focused grid; keys from a control inside it stay the control's. */
  protected onGridKeydown(event: KeyboardEvent): void {
    const selection = this.gridSelection();
    const step = GRID_STEP[event.key];
    if (selection === null || step === undefined || event.target !== event.currentTarget) return;
    event.preventDefault();
    this.stepSelection(selection, step);
    this.revealRow(event.currentTarget as HTMLTableElement, selection.selected());
  }

  /** One key step; with nothing selected, ↓ takes the first row and ↑ the last. */
  private stepSelection(selection: SelectionModel, step: 1 | -1): void {
    if (selection.selected() === null) {
      const ids = selection.ids();
      const first = step > 0 ? ids[0] : ids[ids.length - 1];
      if (first !== undefined) selection.select(first);
    } else if (step > 0) {
      selection.next();
    } else {
      selection.prev();
    }
  }

  /** `aria-activedescendant` scrolls nothing: bring a key-selected row into view. */
  private revealRow(table: HTMLTableElement, id: string | null): void {
    const row = Array.from(table.tBodies[0]?.rows ?? []).find((candidate) => candidate.id === `row-${id}`);
    row?.scrollIntoView?.({ block: 'nearest' });
  }

  /** Explicit references keep inert rich cell content in the button's name. */
  protected compactLabelledBy(row: T): string {
    return this.compactRow().map((line) => this.compactLineId(row, line.name)).join(' ');
  }

  protected compactLineId(row: T, line: string): string {
    return `${this.compactId}-${encodeURIComponent(this.rowKey()(row))}-${line}`;
  }

  /** A compact-row tap: the drawer, or only the event (`phoneTap`). */
  protected onCompactTap(row: T): void {
    this.opened(row);
    if (this.phoneTap() === 'emit') {
      this.rowActivate.emit(row);
      return;
    }
    if (this.rowDetail() !== null) {
      this.detailSelection().select(this.rowKey()(row));
      return;
    }
    this.drawerRow.set(row);
  }




  protected readonly pinKey = computed(() => {
    const shown = this.renderedColumns();
    return (shown.find((column) => PIN_KEYS.includes(column.key)) ?? shown[0])?.key ?? null;
  });

  /**
   * v277 §2.4: true while the table is wider than its box. From 640px rows stay on one line (V277-36b), so a column
   * set wider than the table scrolls inside `.scroller`; the host class pins the symbol then, at any width, and no
   * default column is meant to need it at 1440. Observes the scroller (the page resized) and the table (columns
   * changed); jsdom reports zero widths, so it stays false there unless a test sets them.
   */
  protected readonly scrolls = signal(false);
  private readonly scrollerRef = viewChild<ElementRef<HTMLElement>>('scroller');

  /** Field initialiser, so it runs in the injection context beside the constructor. */
  private readonly watchScroll = afterRenderEffect((onCleanup) => {
    const scroller = this.scrollerRef()?.nativeElement;
    if (!scroller) {
      this.scrolls.set(false);
      return;
    }
    const read = () => this.scrolls.set(overflowsX(scroller));
    read();
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(read);
    observer.observe(scroller);
    const table = scroller.querySelector('table');
    if (table) observer.observe(table);
    onCleanup(() => observer.disconnect());
  });
  /** A test override, for the reason `cardsAt` is one: jsdom evaluates no
   *  media query, so the viewport is the only thing a test cannot observe. */
  readonly viewportAt = input<Viewport | null>(null);
  private readonly viewport = computed<Viewport>(
    () => this.viewportAt() ?? this.viewportService.viewport(),
  );

  /**
   * The split — v95 §4.1.
   *
   * The pinned identity column is exempt: v80 D4 made it the thing that says
   * which row you are looking at, and a declared floor that demoted it would
   * reverse that decision silently. A call site that puts a floor on its
   * identity column is asking for something incoherent, and the exemption is
   * cheaper than a runtime error nobody sees.
   */
  protected readonly inlineColumns = computed(() => {
    const viewport = this.viewport();
    const pin = this.pinKey();
    return this.renderedColumns().filter(
      (column) => column.key === pin || isInline(column.inlineFrom, viewport),
    );
  });

  protected readonly demotedColumns = computed(() => {
    const inline = new Set(this.inlineColumns().map((column) => column.key));
    return this.renderedColumns().filter((column) => !inline.has(column.key));
  });

  /* Reads the inline set, so the phone sort select never offers a column the
   * grid is not drawing -- and, in compact mode (v179 §6a.7), every rendered
   * column, because there is no grid and the select is the only sort control. */
  protected readonly sortOptions = computed(() => (this.compact() ? this.renderedColumns() : this.inlineColumns())
    .filter((column) => column.sortable)
    .flatMap((column) => [
      { value: `${column.key}:asc`, label: `${column.header} ↑` },
      { value: `${column.key}:desc`, label: `${column.header} ↓` },
    ]));
  protected readonly sortValue = computed(() => {
    const sort = this.sort(); return sort ? `${sort.key}:${sort.direction}` : '';
  });
  protected onPhoneSort(value: string): void {
    const cut = value.lastIndexOf(':'); const key = value.slice(0, cut); const direction = value.slice(cut + 1);
    if (key && (direction === 'asc' || direction === 'desc')) this.sortChange.emit({ key, direction });
  }

  /** Keys the table pins in place — not draggable, not a drop target. */
  private readonly pinnedSet = computed(() => new Set(this.pinned()));

  protected isPinned(key: string): boolean {
    return this.pinnedSet().has(key);
  }

  /**
   * Move `key` so it sits where `target` is now.
   *
   * Splice-out-then-insert rather than a swap: a swap is only equivalent for
   * adjacent columns, and dragging one header across four others should land
   * it where it was dropped rather than trading places with whatever was
   * there.
   */
  private move(key: string, target: string): void {
    if (key === target || this.isPinned(key) || this.isPinned(target)) return;
    const order = this.visible().slice();
    const from = order.indexOf(key);
    const to = order.indexOf(target);
    if (from < 0 || to < 0) return;
    order.splice(from, 1);
    order.splice(to, 0, key);
    this.reorder.emit(order);
  }

  protected onDragStart(key: string, event: DragEvent): void {
    if (this.isPinned(key)) {
      event.preventDefault();
      return;
    }
    this.dragging.set(key);
    // Firefox ignores a drag that carries no data at all.
    event.dataTransfer?.setData('text/plain', key);
    if (event.dataTransfer) event.dataTransfer.effectAllowed = 'move';
  }

  protected onDragOver(key: string, event: DragEvent): void {
    // preventDefault is what marks a valid drop target; without it the
    // browser refuses the drop and the gesture looks broken.
    if (this.dragging() === null || this.isPinned(key)) return;
    event.preventDefault();
    if (event.dataTransfer) event.dataTransfer.dropEffect = 'move';
  }

  protected onDrop(key: string, event: DragEvent): void {
    event.preventDefault();
    const source = this.dragging() ?? event.dataTransfer?.getData('text/plain') ?? '';
    this.dragging.set(null);
    if (source) this.move(source, key);
  }

  protected onDragEnd(): void {
    this.dragging.set(null);
  }

  /**
   * Left/Right on a focused header moves that column one place.
   *
   * A mouse-only reorder is simply unavailable to a keyboard user, and this
   * table is the product's main surface -- so the drag has a keyboard
   * equivalent rather than an apology. Pinned columns are skipped over rather
   * than swapped with, so a move never lands a column somewhere the drag
   * could not have put it.
   */
  protected onHeaderKeydown(key: string, event: KeyboardEvent): void {
    const step = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0;
    if (step === 0 || this.isPinned(key)) return;

    const order = this.visible();
    let index = order.indexOf(key) + step;
    while (index >= 0 && index < order.length && this.isPinned(order[index])) index += step;
    if (index < 0 || index >= order.length) return;

    event.preventDefault();
    this.move(key, order[index]);
  }

  /**
   * Does a row have anything behind its disclosure? — v95 §4.1.
   *
   * One mechanism, not two: the table already had a rowKey-keyed expansion
   * for the call site's own template, and a second index-keyed one would put
   * two chevrons on a row and two states behind them. Demoted columns render
   * above that template in the same row.
   */
  protected readonly hasDetail = computed(
    () => this.demotedColumns().length > 0 || this.expansion() !== null,
  );

  /** The row's identity, for the toggle's accessible name -- a chevron that
   *  announces only "expand" tells a screen reader nothing about which row. */
  protected rowLabel(row: T): string {
    const pin = this.pinKey();
    const column = this.renderedColumns().find((c) => c.key === pin);
    const value = column?.value?.(row);
    return value === null || value === undefined ? 'row' : String(value);
  }

  protected readonly colspan = computed(
    () => this.inlineColumns().length + (this.hasDetail() ? 1 : 0),
  );
  protected readonly fillerRows = computed<number[]>(() => {
    const page = this.activePagination();
    if (!this.fillPage() || !page || page.perPage <= 0) return [];
    const held = this.rowMotion() && this.motion.animate() ? this.leavingCount() : 0;
    const missing = page.perPage - this.shownRows().length - held;
    return missing > 0 ? Array.from({ length: missing }, (_, i) => i) : [];
  });

  protected readonly hasFooter = computed(
    () => this.rows().length > 0 && this.inlineColumns().some((column) => column.footer),
  );

  protected footerText(column: ColumnDef<T>): string {
    const value = column.footer?.(this.shownRows());
    return value === null || value === undefined ? '' : String(value);
  }

  /** Not while loading: "No trades match this filter" under a spinner is a
   *  claim the table cannot yet make. */
  protected readonly showEmptyState = computed(() =>
    !this.loading() && this.rows().length === 0 ? this.emptyState() : null,
  );

  /** An em dash, not an empty cell: a value that has not been computed reads
   *  as missing, where blank reads as a rendering fault. */
  protected text(column: ColumnDef<T>, row: T): string {
    const value = column.value?.(row);
    return value === null || value === undefined || value === '' ? '—' : String(value);
  }

  protected ariaSort(column: ColumnDef<T>): 'ascending' | 'descending' | null {
    const sort = this.sort();
    if (!column.sortable || sort?.key !== column.key) return null;
    return sort.direction === 'asc' ? 'ascending' : 'descending';
  }

  protected arrow(column: ColumnDef<T>): string {
    const sort = this.sort();
    if (sort?.key !== column.key) return '';
    return sort.direction === 'asc' ? '↑' : '↓';
  }

  /** A new column starts ascending and repeat clicks toggle. There is no
   *  third "unsorted" state — the API always sorts by something, so a cycle
   *  back to none would emit a sort the server cannot express. */
  protected toggleSort(column: ColumnDef<T>): void {
    const sort = this.sort();
    const direction =
      sort?.key === column.key && sort.direction === 'asc' ? 'desc' : 'asc';
    this.sortChange.emit({ key: column.key, direction });
  }

  protected isExpanded(row: T): boolean {
    return this.expanded().has(this.rowKey()(row));
  }

  protected toggleExpanded(row: T): void {
    const key = this.rowKey()(row);
    this.expanded.update((current) => {
      const next = new Set(current);
      if (!next.delete(key)) next.add(key);
      return next;
    });
  }

  /**
   * Row clicks activate the row, except when the click landed on something
   * that handles its own click — an action button, a link to the detail page.
   * Without this a workspace could not put a "close trade" button in a cell
   * without it also navigating away.
   *
   * Activation is mouse-only unless the table has a selection, which makes it
   * a keyboard grid (v254). A call site that needs a plain table's row
   * reachable by keyboard puts a real `<a>` or `<button>` in a cell (Trades
   * uses the ticker column); making every row focusable would put Risk's and
   * Watchlist's read-only rows into the tab order for nothing.
   */
  protected activate(row: T, event: Event): void {
    const target = event.target as HTMLElement | null;
    if (target?.closest('button, a, input, select, textarea, label')) return;
    this.opened(row);
    const selection = this.gridSelection();
    if (selection !== null) {
      // Focus first: Esc in split view hands focus back here (V254-13).
      (event.currentTarget as HTMLElement | null)?.closest<HTMLElement>('table')?.focus({ preventScroll: true });
      selection.select(this.rowKey()(row));
    }
    this.rowActivate.emit(row);
  }
}
