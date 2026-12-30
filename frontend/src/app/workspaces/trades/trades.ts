import { ViewportService } from '../../ui/breakpoints';
import { PAGE_PRICE_WINDOW_S } from '../../ui/age-hint';
import { MarketChip } from '../../ui/attention/market-chip';
import { AttentionCount } from '../../ui/attention/attention-count';
import { AttentionService } from '../../ui/attention/attention.service';
import { FirstLoadSeed, injectRowCue } from '../../ui/attention/row-cue';
import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  TemplateRef,
  computed,
  effect,
  inject,
  input,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { Router } from '@angular/router';
import { CLOCK } from '../../ui/clock';

import { ApiClient } from '../../api/api-client';
import { TradeQuery, TradeRow } from '../../api/models';
import { Async, asyncInputs } from '../../ui/async';
import { ConnectionStore } from '../../stores/connection.store';
import { SessionStore } from '../../stores/session.store';
import { IfAdminDirective } from '../../auth/if-admin.directive';
import { PreferencesStore } from '../../stores/preferences.store';
import { Density } from '../../ui/data-table/data-table.types';
import { tablePerPage } from '../../ui/table-per-page';
import {
  perPageForApi,
  readPerPageParam,
  readTableColumns,
  readTableDensity,
  writeTableColumns,
  writeTableDensity,
} from '../../ui/table-prefs';
import { TradesStore, liveTickers, toSortParam } from '../../stores/trades.store';
import { Button } from '../../ui/button';
import { Page } from '../../ui/page';
import { IncompleteNote } from '../../ui/incomplete-note';
import { MarketRefresh } from '../../ui/market-refresh';
import { MarketValue } from '../../ui/market-value';
import { QualityChip } from '../../ui/chip';
import { ColumnPickerComponent } from '../../ui/column-picker';
import { ConfirmDialog } from '../../ui/confirm-dialog';
import { DataTable } from '../../ui/data-table/data-table';
import { ColumnDef, DetailLink, SortSpec } from '../../ui/data-table/data-table.types';
import { FilterChips } from '../../ui/filter-bar';
import { Flash } from '../../ui/flash';
import { dateTime, money, text } from '../../ui/format';
import { figureTone } from '../../ui/position-format';
import { PositionFigure, PositionPrice } from '../../ui/position-price';
import { Magnitude } from '../../ui/magnitude';
import { Select, TextInput } from '../../ui/form-controls';
import { RowLink } from '../../ui/row-link';
import { Icon } from '../../ui/icon';
import { ConfidenceCell } from '../../ui/confidence-cell';
import { DateRange } from '../../ui/date-range';
import { Field } from '../../ui/field';
import { SegmentOption, Segmented } from '../../ui/segmented';
import { Toolbar, ToolbarControl } from '../../ui/toolbar';
import { DirectionArrow } from '../../ui/direction-arrow';
import { PlanCell, bankedLegAmount, bankedLegPct } from '../../ui/plan-cell';
import { rowPlanMoves, runnerCellInputs } from '../../ui/runner-cell';
import { StatusCell, partialOpenTitle, statusWords } from '../../ui/status-cell';
import { Hint } from '../../ui/hint';
import { CLOSED_WINDOW_INVALID, RawParam, closedWindowLabel, closedWindowQuery, readClosedWindow } from './closed-window';
import { rangeSummary } from '../../ui/date-presets';
import { fxMissingText } from '../analytics/scope-bar';
import { legExplanation, legLabel } from './leg-label';
import { LegName } from './leg-name';
import { TradeDrawer, TradeDrawerHeader } from '../dashboard/trade-drawer';
import { SelectionModel } from '../../ui/selection';
import { SplitDetail, SplitHeader, SplitHost } from '../../ui/split-host';
import {
  ACTION_LABELS,
  ACTION_TITLES,
  TradeActionKind,
  actionConsequence,
  availableActions,
  runTradeAction,
} from './trade-actions';
import {
  tradesBaselineColumns,
  PINNED_COLUMNS,
  TRADES_TABLE_ID,
  openedAt,
  tradeColumns,
} from './trades.columns';

type PendingAction = { kind: TradeActionKind; row: TradeRow } | null;

/**
 * One promoted chip in the control bar's status/outcome/direction lane
 * (v85 D32). `param` says which of the three query keys the chip drives;
 * `onLaneChip` always writes all three together so switching chips can
 * never leave a stale value from one of the other two behind.
 */
interface LaneChip {
  value: string;
  label: string;
  param: 'status' | 'outcome' | 'direction';
}

/**
 * What the Trades bar shows where — v95 C1.
 *
 * `status` and `columns` stay inline at every width: status is how anyone
 * narrows this table, and the column picker is the only way to make 29
 * columns fit anything. The eight field filters and the date range are
 * precise tools used occasionally — exactly what a sheet is for.
 *
 * The two destructive controls are not here. They used to demote furthest
 * (`lg`), having been the first thing under a thumb at 390px; since v195
 * they sit in the page header's actions slot (spec Phase 4), the one home
 * of a destructive control, and never fold into the filter sheet.
 */
/** v189 A6: the second, explicit confirmation a forced reset needs. */
export const FORCE_RESET_CONSEQUENCE =
  'The kill switch is tripped. Forcing the reset still archives every closed trade and finished plan to a file '
  + 'on the server first, then deletes them and restarts realized P&L and the drawdown history from the base '
  + 'balance, which lifts any throttle. The kill switch stays on: release it on the Risk page. New trades are '
  + 'sized off the base balance.';

export const TRADES_CONTROLS: ToolbarControl[] = [
  { id: 'status', label: 'Status', inlineFrom: 'xs' },
  { id: 'columns', label: 'Columns', inlineFrom: 'xs' },
  { id: 'density', label: 'Density', inlineFrom: 'sm' },
  { id: 'export', label: 'Export CSV', inlineFrom: 'md' },
  { id: 'dates', label: 'Date range', inlineFrom: 'md' },
  { id: 'ticker', label: 'Ticker', inlineFrom: 'md' },
  { id: 'origin', label: 'Origin', inlineFrom: 'md' },
  { id: 'strategy', label: 'Strategy', inlineFrom: 'md' },
  { id: 'horizon', label: 'Horizon', inlineFrom: 'md' },
  { id: 'confidence', label: 'Confidence', inlineFrom: 'md' },
  { id: 'tier', label: 'Tier', inlineFrom: 'md' },
  { id: 'badge', label: 'Badge', inlineFrom: 'md' },
  { id: 'note', label: 'Note', inlineFrom: 'md' },
];

/** v277 §2.3: the URL parameters each filter control owns; its chip's remove
 *  resets them, and `clearFilters()` resets every one (pinned in the spec).
 *  The status lane is one filter over three parameters (`onLaneChip`). */
export const TRADES_FILTER_RESET: Readonly<Record<string, Readonly<Record<string, null>>>> = {
  status: { status: null, outcome: null, direction: null },
  dates: { opened_from: null, opened_to: null },
  ticker: { ticker: null },
  origin: { origin: null },
  strategy: { strategy: null },
  horizon: { horizon: null },
  confidence: { confidence: null },
  tier: { tier: null },
  badge: { badge: null },
  note: { has_note: null },
};

/** v277 §2.3: what a hidden filter's chip calls it (the field captions). */
const CHIP_NAME: Readonly<Record<string, string>> = {
  status: 'Status', dates: 'Opened', ticker: 'Ticker', origin: 'Origin', strategy: 'Strategy',
  horizon: 'Horizon', confidence: 'Confidence', tier: 'Tier', badge: 'Badge', note: 'Note',
};

/** The label a filter's option shows for `value`, or the raw value if none does. */
function optionWords(options: readonly { value: string; label: string }[], value: string | undefined): string | null {
  return value ? options.find((o) => o.value === value)?.label ?? value : null;
}

/** v194 B3: what the Trades total counts. The API expands every plan
 *  into one row per realised leg plus its open remainder
 *  (`swingbot/admin/api_v1/trades.py` `_expand_plan_row`) before it
 *  counts, so the pager's "1–50 of 120" is rows. */
export const EXPORT_HINT = 'Downloads the entire trade log. The filters above do not narrow it.';
export const ROW_COUNT_NOTE = 'Counts rows, not plans: a plan closed in parts lists one row per leg.';

/** Every column the picker offers: a saved arrangement keeps any of them, not only the density's defaults. */
const PICKABLE_KEYS = tradeColumns().map((column) => column.key);

/**
 * The Trades workspace — the entity that Plans, Journal and the dashboard's
 * two tables collapse into.
 *
 * **Query parameters are the source of truth.** Nothing here mutates the
 * store's query directly: every control navigates, the route's parameters
 * arrive back as signal inputs, and an effect hands them to the store. That
 * one-way loop is what makes a filtered, sorted, paged view survive a reload
 * and be pasteable to someone else — which a store-only filter cannot do, and
 * fails to do silently.
 *
 * It also means the back button works on filters, for free.
 *
 * On sb-page since v195: the toolbar and filter summary are the scope bar,
 * the table the primary panel, and the two bulk clears the header's
 * actions, each behind its confirm.
 */
@Component({
  selector: 'sb-trades',
  changeDetection: ChangeDetectionStrategy.OnPush,
  // v54 D1: this workspace is a table (plus the row-expansion detail grid
  // below it) -- tight rows, more per screen -- so it defaults to the
  // instrument register. On the host (a static class, not a template
  // wrapper) because :host is the ancestor the register's three variables
  // need to reach.
  host: { class: 'register-instrument' },
  imports: [
    MarketChip,
    AttentionCount,
    Page,
    Async,
    Toolbar,
    DataTable,
    DateRange,
    Field,
    Segmented,
    ColumnPickerComponent,
    FilterChips,
    Select,
    TextInput,
    Button,
    ConfirmDialog,
    Flash,
    StatusCell,
    Hint,
    LegName,
    TradeDrawer,
    TradeDrawerHeader,
    SplitHost,
    SplitDetail,
    SplitHeader,
    DirectionArrow,
    PlanCell,
    ConfidenceCell,
    Magnitude,
    QualityChip,
    RowLink,
    Icon,
    MarketValue,
    PositionPrice,
    PositionFigure,
    MarketRefresh,
    IncompleteNote,
    IfAdminDirective,
  ],
  template: `
    <sb-page>
      <!-- v195 Phase 4: the header's actions slot is the one home of a
           destructive control. Both clears are bulk deletes, so they are
           danger-quiet and open the bulk confirm below; the result and the
           error read beside the buttons that sent them. -->
      <div page-actions class="page-actions">
        <!-- v253 §2: MARKET CLOSED once instead of dimming rows; N new ↓ while cued rows wait off screen. -->
        <sb-market-chip />
        @if (tableScope(); as scope) { <sb-attention-count [scope]="scope" /> }
        <!-- v201: how fresh the prices on screen are, what a total left out,
             and a Refresh for the live rows. -->
        <span class="prices-meta">
          <sb-market-value [asOf]="store.meta()?.as_of ?? null" [refreshing]="store.meta()?.refreshing ?? false" [error]="store.meta()?.error ?? null">Prices</sb-market-value>
          <sb-incomplete-note [missing]="store.meta()?.missing_count ?? 0" />
          <sb-market-refresh *sbIfAdmin [symbols]="liveSymbols()" />
        </span>
        @if (store.clearResult(); as message) {
          <!-- The count, not just "done": "cleared 0" and "cleared 40" are
               different answers and want different reactions. -->
          <p class="cleared" role="status">{{ message }}</p>
        }
        @if (store.clearNotice(); as notice) {
          <!-- v189: the server's own lines -- the plans a delete ended, or the
               reset's archive, throttle and kill switch. Line breaks kept. -->
          <p class="clear-notice" role="status" data-testid="clear-notice">{{ notice }}</p>
        }
        @if (store.clearRefusal(); as refusal) {
          <!-- v189 A6: a refusal, not a failure. The force is one more explicit
               step, never a retry the page makes on its own. -->
          <div class="clear-refusal" role="alert" data-testid="clear-refusal">
            <p>{{ refusal }}</p>
            <button *sbIfAdmin sb-button variant="danger-quiet" type="button" (click)="forceOpen.set(true)">Reset anyway…</button>
          </div>
        }
        @if (store.clearError(); as message) {
          <p class="command-error" role="alert">{{ message }}</p>
        }
        <button
          *sbIfAdmin
          sb-button
          variant="danger-quiet"
          type="button"
          data-action="clear-open"
          (click)="bulk.set('open')"
        >
          Clear open
        </button>
        <button
          *sbIfAdmin
          sb-button
          variant="danger-quiet"
          type="button"
          data-action="clear-history"
          (click)="bulk.set('history')"
        >
          Clear history
        </button>
      </div>

      <!-- Scope only (spec Phase 4): filters, the column picker, the
           column-set toggle, Export CSV and the active-filter summary. -->
      <div page-scope class="scope">
      <!-- v95 C1: the ~1700px of chrome that used to sit above the first row at
           390px -- eight field filters, a date range, Export CSV, the column
           picker, the density toggle, eight status chips and two destructive
           buttons -- collapses into one sb-toolbar. status and columns stay
           inline everywhere (TRADES_CONTROLS); everything else demotes into
           the sheet below its declared floor. sb-filter-chips (not deprecated
           sb-segmented: this lane needs the "All" leading chip and the
           three-key write onLaneChip already provides) still owns the chip
           markup; only its data and handler changed.
           v277 §2.3: "N active" and Clear all end the toolbar row whenever a filter is on. -->
      <sb-toolbar
        [controls]="toolbarControls()"
        [activeTotal]="store.activeFilterCount()"
        (removed)="onFilterRemoved($event)"
        (clearedAll)="clearFilters()"
      >
        <sb-filter-chips
          slot="status"
          [chips]="laneChips"
          [selected]="laneSelected()"
          label="Status"
          (selectedChange)="onLaneChip($event)"
        />
        <sb-column-picker
          slot="columns"
          [tableId]="tableId"
          [density]="density()"
          [pinned]="pinned"
          [columns]="allColumns()"
          [defaults]="defaultColumns()"
          [visible]="visible()"
          (visibleChange)="visible.set($event)"
        />
        <!-- v246 §A2: the density pair uses the toolbar's shared toggle style. -->
        <sb-field slot="density" label="Density" size="auto">
          <sb-segmented
            label="Row density"
            [options]="densityOptions"
            [value]="density()"
            (valueChange)="onDensity($event)"
          />
        </sb-field>
        <!-- A plain anchor, not a fetch: the browser gets a Save dialog and
             the server's filename, both of which an XHR throws away.
             The hint names what comes out, because it is NOT what is on
             screen: the export is the whole trade log, unfiltered. Saying so
             here is the same courtesy the two Clear dialogs already pay. -->
        <span slot="export" class="export-wrap">
          <a class="export" [href]="store.exportUrl()" download>Export CSV</a>
          <sb-hint [text]="exportHint" label="About the CSV export" align="left" />
        </span>
        <!-- v85 D32: the opened-at range narrows WHEN, not WHAT -- a scope
             control rather than a field filter, same distinction that used to
             separate the control bar from the filter bar. -->
        <sb-field slot="dates" class="range-field" label="Opened" size="auto" [fullRow]="true">
          <sb-date-range
            [from]="opened_from() ?? null"
            [to]="opened_to() ?? null"
            [presets]="true"
            (changed)="onDateRange($event)"
          />
        </sb-field>
        <sb-field slot="ticker" label="Ticker" size="l">
          <sb-text-input
            type="search"
            placeholder="AAPL"
            [value]="ticker() ?? ''"
            (valueChange)="navigate({ ticker: $event })"
          />
        </sb-field>
        <sb-field slot="origin" label="Origin" size="s">
          <sb-select
            placeholder="Any"
            [value]="origin() ?? ''"
            [options]="originOptions"
            (valueChange)="navigate({ origin: $event })"
          />
        </sb-field>
        <!-- SR52. The five the parity audit found, in the order they narrow a
             search: what the setup was, then how it was graded, then whether it
             has been written up. -->
        <sb-field slot="strategy" label="Strategy" size="m">
          <sb-text-input
            type="search"
            placeholder="RSI"
            [value]="strategy() ?? ''"
            (valueChange)="navigate({ strategy: $event })"
          />
        </sb-field>
        <sb-field slot="horizon" label="Horizon" size="s">
          <sb-select
            placeholder="Any"
            [value]="horizon() ?? ''"
            [options]="horizonOptions"
            (valueChange)="navigate({ horizon: $event })"
          />
        </sb-field>
        <sb-field slot="confidence" label="Confidence" size="s">
          <sb-select
            placeholder="Any"
            [value]="confidence() ?? ''"
            [options]="confidenceOptions"
            (valueChange)="navigate({ confidence: $event })"
          />
        </sb-field>
        <sb-field slot="tier" label="Tier" size="s">
          <sb-select
            placeholder="Any"
            [value]="tier() ?? ''"
            [options]="tierOptions"
            (valueChange)="navigate({ tier: $event })"
          />
        </sb-field>
        <sb-field slot="badge" label="Badge" size="s">
          <sb-select
            placeholder="Any"
            [value]="badge() ?? ''"
            [options]="badgeOptions"
            (valueChange)="navigate({ badge: $event })"
          />
        </sb-field>
        <sb-field slot="note" label="Note" size="s">
          <sb-select
            placeholder="Any"
            [value]="has_note() ?? ''"
            [options]="noteOptions"
            (valueChange)="navigate({ has_note: $event })"
          />
        </sb-field>
      </sb-toolbar>
      @if (closedNote(); as note) {
        <p class="close-window" role="note">
          <span>{{ note }}</span>
          <button sb-button variant="ghost" type="button" (click)="navigate({ closed_from: null, closed_to: null })">Remove</button>
        </p>
      }
      </div>

      <!-- v195 §5.2: the trade table is the primary panel; v254 §1.3: its
           overview opens beside it from 1440px. -->
      <sb-split-host page-primary class="trades-split" pageKey="trades" [selection]="selection"
                     [heading]="drawerTrade()?.ticker ?? 'Trade'" (closed)="closeDrawer()">
      <div split-list class="table-body" #tableBody>
      <!-- v54: rows=12 cols=8, measured against a full table page at Slow
           3G (Task 21 G6). measured-zero always -- an empty filtered set is
           a measured answer, not missing data; asyncInputs already suppresses
           no-data-yet for the pre-first-response case. -->
      <sb-async
        [loading]="async().loading"
        [error]="tableError()"
        [empty]="async().empty"
        [refreshing]="async().refreshing" [stale]="async().stale" [asOf]="async().asOf"
        emptyReason="measured-zero"
        [emptyTitle]="store.activeFilterCount() > 0 ? 'No trades match this filter' : 'No trades yet'"
        [emptyWhen]="store.activeFilterCount() > 0 ? 'A trade appears here once one matches the filters.' : 'Trades appear here once the bot posts its first plan.'"
        [emptyHint]="store.activeFilterCount() > 0 ? 'Clear the filters to see the full log.' : undefined"
        shape="table" [size]="{ rows: 12, cols: 8 }"
        [announce]="announce()"
        (retry)="store.load()"
      >
        <sb-data-table
          [rowAttention]="cueFor"
          [rows]="store.rows()"
          [columns]="allColumns()"
          [visible]="visible()"
          [rowKey]="rowKey"
          [rowMotion]="true"
          [sort]="store.sort()"
          [pagination]="store.pagination()"
          [expansion]="expansionTemplate()"
          phoneTap="drawer"
          [selection]="selection"
          [detailLink]="tradeLink"
          (sortChange)="onSort($event)"
          (pageChange)="navigate({ page: $event }, false)"
          (rowActivate)="open($event)"
          [pinned]="pinned"
          (reorder)="onReorder($event)"
          [showPerPage]="true"
          [perPageChoice]="perPage()"
          (perPageChange)="onPerPage($event)"
        />
      </sb-async>

      <!-- R6-05: the count footer. Lives outside sb-async on purpose --
           store.pagination() is set as soon as the first response lands,
           table or no table, so this still has an answer when async() is
           showing its own empty state instead of sb-data-table (which happens
           whenever the page is empty, and is why this can't be reached from
           inside sb-pagination's own [pagination] binding). Beside, not
           instead of, that pager's own range span: this is the one that
           distinguishes a filter that matched nothing from a genuinely empty
           log, the same measured-zero distinction emptyTitle above already
           draws. -->
      @if (countText(); as count) {
        <p class="count">{{ count }}</p>
      }
      <!-- v194 B7: a row with no exchange rate for its exit date shows no
           amount; say how many on this page rather than let a dash pass
           for a zero. -->
      @if (fxMissing() > 0) {
        <p class="fx-caveat" role="note">{{ fxText(fxMissing()) }}</p>
      }
      </div>
      <!-- A row click or Enter opens this overview; a phone tap opens the
           table's own row drawer (phoneTap="drawer"). The ticker link (and "Open
           full trade") is what goes to the trade page. -->
      <ng-template sbSplitHeader>
        @if (drawerTrade(); as trade) { <sb-trade-drawer-header [row]="trade" /> }
      </ng-template>
      <ng-template sbSplitDetail>
        <!-- One drawer per row key: an open actions menu never carries to another trade; a reload keeps it. -->
        @if (drawerTrade(); as trade) {
          @for (item of [trade]; track rowKey(item)) { <sb-trade-drawer [row]="item" (actionDone)="onDrawerAction()" /> }
        }
      </ng-template>
      </sb-split-host>

      <!-- cells ---------------------------------------------------------- -->

      <!-- v201: price, age and refresh spinner. v248 § 1f: the NOW cell is the
           shared sb-position-price, the same on every screen. -->
      <ng-template #nowCell let-row>
        <sb-position-price [row]="row" />
      </ng-template>

      <!-- v277 §2.4: the symbol is the first column and the row's link, the keyboard route into a row (row clicks are
           mouse-only by design). The partial and trailing icons, the open-share hint and the leg label (v194 B3: a
           leg row says which part it is; the hint sits outside the link, a button cannot nest in an anchor) moved
           here from the short id, which is a picker column now. The wrapper keeps them on one line. -->
      <ng-template #tickerCell let-row>
        <span class="ticker-cell">
          <sb-row-link [link]="['/trades', row.id]">
            {{ row.ticker }}
            @if (partialOpenTitle(row)) {
              <sb-icon name="partial" class="leg-icon" />
            }
            @if (row.bar_kind === 'trailing') {
              <sb-icon name="trailing" class="leg-icon" title="Trailing stop" />
            }
          </sb-row-link>
          @if (partialOpenTitle(row); as openTitle) {
            <sb-hint [text]="openTitle" label="About this partial position" align="left" />
          }
          @if (legLabel(row); as leg) {
            <span class="leg"><sb-leg-name [label]="leg" [help]="legHelp(row)" /></span>
          }
        </span>
      </ng-template>

      <ng-template #numCell let-row>
        <sb-row-link [link]="['/trades', row.id]">{{ shortId(row) }}</sb-row-link>
      </ng-template>

      <ng-template #statusCell let-row>
        <sb-status-cell [row]="row" />
      </ng-template>

      <ng-template #directionCell let-row>
        <sb-direction-arrow [direction]="row.direction" />
      </ng-template>

      <ng-template #planCell let-row>
        <!-- v177: runnerCellInputs keys the two-line runner cell and the
             closed runner's exit on row.status -- identical in dashboard.ts. -->
        @let rc = runnerCellInputs(row);
        <sb-plan-cell
          [moves]="false"
          [entry]="row.entry"
          [target]="row.target"
          [stop]="row.stop_loss"
          [trigger]="row.trigger_price"
          [stopKind]="row.stop_kind"
          [targetIsBankedTp1]="row.target_is_banked_tp1"
          [floorR]="row.floor_r" [priceR]="row.price_r" [headroomR]="row.headroom_r"
          [bankedFraction]="row.banked_fraction"
          [bankedR]="row.banked_r"
          [bankedContributionR]="row.banked_contribution_r ?? null"
          [bankedEntry]="row.banked_exit_price"
          [bankedPct]="bankedLegPct(row.entry, row.banked_exit_price, row.direction)"
          [bankedAmount]="bankedLegAmount(row.entry, row.banked_exit_price, row.banked_fraction, row.entry_shares ?? null, row.direction)"
          [planTp1]="rc.planTp1" [planStop]="rc.planStop"
          [trailBest]="rc.trailBest" [trailBestPct]="rc.trailBestPct" [trailExitPct]="rc.trailExitPct"
          [runnerExit]="rc.runnerExit" [runnerExitPct]="rc.runnerExitPct" [runnerExitReason]="rc.runnerExitReason"
          [closedAt]="row.status === 'CLOSED' ? row.exit_price : null"
          [currency]="connection.currency()"
        />
      </ng-template>

      <!-- See dashboard.ts's own pnlCell -- same pairing, same reasoning:
           the % alone doesn't say how much money that was. The percentage
           carries its unit (sb-position-figure unit="pct") because this cell holds
           two figures in two different units, and on a phone the header sits
           in a <dt> beside them rather than above a column -- see
           dashboard.ts's pnlCell note for the full reversal of v54 Task 28. -->
      <!-- v248: on a phone the drawer holds NOW, so the current refresh error
           (sb-market-value's own errorIsCurrent / session / stale rule) rides
           in this cell, wrapping under the figure. -->
      <ng-template #pnlCell let-row>
        <span [sbFlash]="row.pnl_pct" [class]="tone(row.pnl_pct, row.price_kind)">
          <sb-position-figure [value]="row.pnl_pct" unit="pct" [kind]="row.price_kind ?? null" />
          <span class="pnl-amount"> ({{ fmtMoney(row.realized_pnl_amount) }})</span>
        </span>
        @if (isPhone()) {
          <sb-market-value [errorOnly]="true" [asOf]="row.price_as_of ?? null" [error]="row.price_error ?? null" [errorAt]="row.price_error_at ?? null" />
        }
      </ng-template>

      <!-- v54 Task 28: sb-magnitude beneath the R figure -- the header ('R')
           already names the unit, so the cell drops it (unit="r" figure, not
           rMultiple()). -->
      <ng-template #rMultipleCell let-row>
        <span [sbFlash]="row.r_multiple" [class]="tone(row.r_multiple, row.price_kind)"><sb-position-figure [value]="row.r_multiple" unit="r" [kind]="row.price_kind ?? null" /></span>
        <sb-magnitude [value]="row.r_multiple" [max]="maxRMultiple()" />
      </ng-template>

      <ng-template #tierCell let-row>
        @if (row.tier) {
          <sb-quality-chip [value]="row.tier" [label]="row.tier" />
        }
      </ng-template>

      <ng-template #confidenceCell let-row>
        <sb-confidence-cell [level]="row.confidence_level" [score]="row.confidence_score" />
      </ng-template>

      <ng-template #openedCell let-row>{{ fmtDate(openedAt(row)) }}</ng-template>
      <ng-template #closedCell let-row>{{ fmtDate(row.closed_at) }}</ng-template>

      <ng-template #actionsCell let-row>
        <span class="actions">
          @for (kind of actionsFor(row.status); track kind) {
            <button sb-button variant="ghost" type="button" (click)="ask(kind, row)">
              {{ actionLabels[kind] }}
            </button>
          }
        </span>
      </ng-template>

      <!-- expansion: the four groups spec 3 names ------------------------- -->

      <ng-template #expansion let-row>
        <!-- Label/value grid. SR24 reuses this markup verbatim for the phone
             card, so its shape has a second consumer -- change it here and the
             card changes with it. -->
        <div class="groups">
          <dl>
            <dt class="group">Hidden in this view</dt>
            @for (field of hiddenFields(); track field.key) {
              <div>
                <dt>{{ field.header }}</dt>
                <dd [class.num]="field.numeric">{{ field.render(row) }}</dd>
              </div>
            } @empty {
              <div><dd class="none">Every column is showing.</dd></div>
            }
          </dl>
          <dl>
            <!-- Never columns at any density, so the expansion is the only
                 place they can live.
                 The task names target sources, the leg breakdown and the note.
                 None of the three is on TradeRow -- they are TradeDetail
                 fields, and this template renders a row. Showing them would
                 mean a fetch per expanded row. These are the row's own
                 never-column fields; the rest stay one click away in the
                 detail view, which is where the row already links to. -->
            <dt class="group">Detail</dt>
            <div><dt>Tier</dt><dd>{{ fmtText(row.tier) }}</dd></div>
            <div><dt>Badge</dt><dd>{{ fmtText(row.badge) }}</dd></div>
            <div><dt>Quality</dt><dd class="num">{{ fmtNum(row.quality_score, 0) }}</dd></div>
            <div><dt>Note</dt><dd>{{ row.has_note ? 'Yes' : 'No' }}</dd></div>
            <!-- v277 width decision: what the Plan and Status cells no longer print. -->
            @if (rowPlanMoves(row); as moves) {
              <div><dt>To target - stop</dt><dd class="num">{{ moves }}</dd></div>
            }
            @if (statusWords(row); as words) {
              <div><dt>Position</dt><dd>{{ words }}</dd></div>
            }
            <!-- v277 §2.4: a phone's compact line is inert, so the ticker cell's hint cannot be tapped there. -->
            @if (partialOpenTitle(row); as openTitle) {
              <div class="open-share-detail"><dt>Open share</dt><dd>{{ openTitle }}</dd></div>
            }
            @if (legLabel(row); as leg) {
              <div class="leg-detail">
                <dt>Leg</dt>
                <dd><sb-leg-name [label]="leg" [help]="legHelp(row)" /></dd>
              </div>
            }
          </dl>
        </div>
      </ng-template>

      <sb-confirm-dialog
        [open]="pending() !== null"
        [title]="confirmTitle()"
        [requireHold]="true"
        [consequence]="confirmConsequence()"
        [confirmLabel]="confirmLabel()"
        [working]="working()"
        (confirmed)="runPending()"
        (cancelled)="pending.set(null)"
      />

      <!-- Its own dialog rather than a widened pending action: the row
           actions act on a named trade and these act on all of them, and one
           dialog serving both would have to describe "the selected trade, or
           every trade" in a single sentence. -->
      <sb-confirm-dialog
        [open]="bulk() !== null"
        [title]="bulkTitle()"
        [requireHold]="true"
        [consequence]="bulkConsequence()"
        confirmLabel="Clear"
        [working]="store.clearing() !== null"
        (confirmed)="runBulk()"
        (cancelled)="bulk.set(null)"
      />
      <sb-confirm-dialog
        data-dialog="force-reset"
        [open]="forceOpen()"
        title="Reset while the kill switch is tripped"
        [requireHold]="true"
        [consequence]="forceResetConsequence"
        confirmLabel="Force reset"
        [working]="store.clearing() !== null"
        (confirmed)="runForceReset()"
        (cancelled)="forceOpen.set(false)"
      />
    </sb-page>
  `,
  styleUrl: './trades.component.scss',
})
export class Trades {
  private readonly now = inject(CLOCK);
  private readonly router = inject(Router);
  private readonly api = inject(ApiClient);
  private readonly preferences = inject(PreferencesStore);
  private readonly viewport = inject(ViewportService);
  protected readonly store = inject(TradesStore);
  /** v201: tickers of the rows whose price still moves, for Refresh. */
  protected readonly liveSymbols = computed(() => liveTickers(this.store.rows()));
  /** For the currency symbol alone, same as the Dashboard's own use of it. */
  protected readonly connection = inject(ConnectionStore);
  private readonly session = inject(SessionStore);

  /** v253 §2: near stop, an unseen event, then stale, on the page price window. A row click,
   *  card tap or the overview drawer marks the event seen (sb-data-table, TradeDrawer). */
  protected readonly cueFor = injectRowCue(PAGE_PRICE_WINDOW_S);
  private readonly firstLoad = new FirstLoadSeed(inject(AttentionService));
  private readonly tableBody = viewChild('tableBody', { read: ElementRef });
  /** Handoff 35: the count's scope is the element holding the table. */
  protected readonly tableScope = computed<Element | null>(() => this.tableBody()?.nativeElement ?? null);
  /** Handoff 16: on a first run each query's first answer is history. A component effect runs
   *  before this view's template, so seeded rows never draw, halo or speak. */
  private readonly seedFirstLoad = effect(() => {
    if (this.store.empty()) return;
    const rows = this.store.rows();
    const query = this.store.dataQuery();
    untracked(() => this.firstLoad.seed(query, rows));
  });

  /* Query parameters, arriving as inputs through withComponentInputBinding.
   * All strings, because that is what a URL carries. */
  readonly page = input<string>();
  readonly per_page = input<string>();
  readonly sort = input<string>();
  readonly status = input<string>();
  readonly outcome = input<string>();
  readonly ticker = input<string>();
  readonly strategy = input<string>();
  readonly horizon = input<string>();
  readonly direction = input<string>();
  readonly tier = input<string>();
  readonly origin = input<string>();
  // SR52 — the rest of the filters that had no control. `strategy`, `horizon`
  // and `tier` above were already here and already accepted by the endpoint;
  // they simply had nothing sending them.
  readonly badge = input<string>();
  readonly confidence = input<string>();
  readonly has_note = input<string>();
  // Dashboard lifecycle-strip click-through (Today / Today+open scope). No
  // control here sets it -- only the Dashboard's status cards send it -- but
  // it still has to arrive through the same URL-is-truth path as every other
  // filter, or a reload/shared link would silently drop it.
  readonly today = input<string>();
  // v85 D32 — the opened-at range. Snake_case, matching the wire/URL name
  // (`opened_from`/`opened_to`) the same way `has_note` does above; the
  // store's own `TradeQuery` slice is camelCase (`openedFrom`/`openedTo`),
  // bridged in the effect below.
  readonly opened_from = input<string>();
  readonly opened_to = input<string>();
  // v257: the daily-R heatmap's day link. A repeated parameter arrives as a list.
  readonly closed_from = input<RawParam>();
  readonly closed_to = input<RawParam>();
  private readonly closedWindow = computed(() => readClosedWindow(this.closed_from(), this.closed_to()));
  /** The notice above the table; null without a window. */
  protected readonly closedNote = computed(() =>
    this.closedWindow().kind === 'invalid' ? 'This link holds no readable close window.' : closedWindowLabel(this.closedWindow()));
  /** A refused window replaces whatever rows an earlier query left on screen. */
  protected readonly tableError = computed(() =>
    this.closedWindow().kind === 'invalid' ? CLOSED_WINDOW_INVALID : this.async().error);

  /** v85 D32 — the control bar's promoted lane: All, then the eight the
   *  filter bar's own status/outcome/direction controls used to be reached
   *  for through two clicks. `value`/`label` are what `sb-filter-chips`
   *  needs; `param` is read only by `onLaneChip` below. */
  protected readonly laneChips: LaneChip[] = [
    { value: 'open', label: 'Open', param: 'status' },
    { value: 'CLOSED', label: 'Closed', param: 'status' },
    { value: 'PENDING', label: 'Pending', param: 'status' },
    { value: 'win', label: 'Win', param: 'outcome' },
    { value: 'loss', label: 'Loss', param: 'outcome' },
    { value: 'bullish', label: 'Long', param: 'direction' },
    { value: 'bearish', label: 'Short', param: 'direction' },
  ];
  protected readonly tableId = TRADES_TABLE_ID;
  protected readonly pinned = PINNED_COLUMNS;

  /** Compact or full. Read once from preferences; compact for anyone who has
   *  never chosen, because the table exists to show many rows at once. */
  protected readonly density = signal<Density>(
    readTableDensity(this.preferences.values(), TRADES_TABLE_ID),
  );

  /** What "Reset to default" restores, for whichever density is showing. */
  protected readonly defaultColumns = computed(() =>
    tradesBaselineColumns(this.density(), this.viewport.isPhone()),
  );
  protected readonly rowKey = (row: TradeRow) => `${row.id}:${row.leg_index}`;

  protected readonly originOptions = [
    { value: 'plan', label: 'Plan' },
    { value: 'legacy', label: 'Legacy' },
  ];
  protected readonly tierOptions = [
    { value: 'A', label: 'Tier A' },
    { value: 'B', label: 'Tier B' },
    { value: 'C', label: 'Tier C' },
  ];
  protected readonly badgeOptions = [
    { value: 'VALIDATED', label: 'Validated' },
    { value: 'WEAK', label: 'Weak' },
  ];
  /** Strings, because these travel as query parameters and the server compares
   *  them as strings. */
  protected readonly confidenceOptions = [1, 2, 3, 4, 5].map((level) => ({
    value: String(level),
    label: 'Lv' + level,
  }));
  protected readonly noteOptions = [
    { value: '1', label: 'Has a note' },
    { value: '0', label: 'No note' },
  ];
  /**
   * Every horizon the bot trades, from `HORIZONS` in `strategy_types.py`.
   *
   * Hard-coded rather than derived from the rows on screen. A horizon with no
   * trades yet is still a perfectly real thing to filter for, and a list that
   * grew as trades arrived would leave the control looking broken on a fresh
   * install — which is the mistake the Jinja page's ticker dropdown avoided by
   * building its options from the COMPLETE history rather than the page.
   */
  protected readonly horizonOptions =
    ['2w', '4w', '2m', '3m', '4m', '5m', '6m', '7m', '8m', '9m'].map((key) => ({
      value: key,
      label: key,
    }));

  /** The visible set for the CURRENT density, in order.
   *
   *  Re-read on every density change rather than held as one list: the two
   *  densities are separate preferences, so switching has to load the other
   *  one rather than carry this one across. */
  protected readonly visible = signal<string[]>(
    readTableColumns(
      this.preferences.values(),
      TRADES_TABLE_ID,
      readTableDensity(this.preferences.values(), TRADES_TABLE_ID),
      tradesBaselineColumns(readTableDensity(this.preferences.values(), TRADES_TABLE_ID), this.viewport.isPhone()),
      PICKABLE_KEYS,
    ),
  );

  /** Rows per page. 0 means "All", translated at the API boundary. */
  private readonly perPageState = tablePerPage(TRADES_TABLE_ID);
  protected readonly perPage = computed(() =>
    readPerPageParam(this.per_page()) ?? this.perPageState.value(),
  );

  /**
   * Apply the saved layout once the server's preferences arrive.
   *
   * The signals above are seeded synchronously, which reads `{}` while the
   * request is still in flight — so without this the saved density, column
   * order and page size are written correctly and then never applied. The
   * write path working is what makes it easy to miss.
   */
  private readonly applyStoredPreferences = effect(() => {
    if (!this.preferences.isLoaded()) return;
    const prefs = this.preferences.values();
    const density = readTableDensity(prefs, TRADES_TABLE_ID);
    untracked(() => {
      this.density.set(density);
      this.visible.set(
        readTableColumns(prefs, TRADES_TABLE_ID, density,
                         tradesBaselineColumns(density, this.viewport.isPhone()), PICKABLE_KEYS),
      );
    });
  });

  protected setDensity(next: Density): void {
    if (next === this.density()) return;
    this.density.set(next);
    this.preferences.update((prefs) => writeTableDensity(prefs, TRADES_TABLE_ID, next));
    // Load the other density's saved arrangement, not this one's.
    this.visible.set(
      readTableColumns(this.preferences.values(), TRADES_TABLE_ID, next,
                       tradesBaselineColumns(next, this.viewport.isPhone()), PICKABLE_KEYS),
    );
  }

  /** v246 §A2: the Density segmented's options, in reading order. */
  protected readonly densityOptions: SegmentOption[] = [
    { value: 'compact', label: 'Compact' },
    { value: 'full', label: 'Full' },
  ];

  /** The segmented speaks strings; only the two densities reach setDensity. */
  protected onDensity(value: string): void {
    if (value === 'compact' || value === 'full') this.setDensity(value);
  }

  protected onReorder(order: string[]): void {
    this.visible.set(order);
    this.preferences.update((prefs) =>
      writeTableColumns(prefs, TRADES_TABLE_ID, this.density(), order),
    );
  }

  protected onPerPage(value: number): void {
    this.perPageState.set(value);
    // `per_page` must land in the URL, not just the local signal/prefs: this
    // route is server-paginated via a resolver (trades.routes.ts's
    // queryFor()) that reads `per_page` straight from the query params on
    // every navigation, `runGuardsAndResolvers: 'always'` included -- so
    // the very navigate() call below used to stomp this choice back to the
    // URL-less default on its own next run (2026-09-14 fix).
    this.navigate({ per_page: value });
  }

  protected readonly pending = signal<PendingAction>(null);
  protected readonly working = signal(false);
  protected readonly forceOpen = signal(false);
  protected readonly forceResetConsequence = FORCE_RESET_CONSEQUENCE;

  protected runForceReset(): void {
    this.store.clearHistory(true);
    this.forceOpen.set(false);
  }

  /** Which bulk clear is awaiting confirmation. */
  protected readonly bulk = signal<'open' | 'history' | null>(null);

  private readonly numCell = viewChild.required<TemplateRef<unknown>>('numCell');
  private readonly tickerCell = viewChild.required<TemplateRef<unknown>>('tickerCell');
  private readonly statusCell = viewChild.required<TemplateRef<unknown>>('statusCell');
  private readonly directionCell = viewChild.required<TemplateRef<unknown>>('directionCell');
  private readonly planCell = viewChild.required<TemplateRef<unknown>>('planCell');
  private readonly pnlCell = viewChild.required<TemplateRef<unknown>>('pnlCell');
  private readonly nowCell = viewChild.required<TemplateRef<unknown>>('nowCell');
  private readonly rMultipleCell = viewChild.required<TemplateRef<unknown>>('rMultipleCell');
  private readonly tierCell = viewChild.required<TemplateRef<unknown>>('tierCell');
  private readonly confidenceCell =
    viewChild.required<TemplateRef<unknown>>('confidenceCell');
  private readonly openedCell = viewChild.required<TemplateRef<unknown>>('openedCell');
  private readonly closedCell = viewChild.required<TemplateRef<unknown>>('closedCell');
  private readonly actionsCell = viewChild.required<TemplateRef<unknown>>('actionsCell');
  protected readonly expansionTemplate =
    viewChild.required<TemplateRef<{ $implicit: TradeRow }>>('expansion');

  /** The declared column list with rich cells attached by key. Kept apart
   *  from `trades.columns.ts` so that file stays free of templates. */
  protected readonly allColumns = computed<ColumnDef<TradeRow>[]>(() => {
    const cells: Record<string, TemplateRef<{ $implicit: TradeRow }>> = {
      num: this.numCell(),
      ticker: this.tickerCell(),
      status: this.statusCell(),
      direction: this.directionCell(),
      plan: this.planCell(),
      now: this.nowCell(),
      pnl_pct: this.pnlCell(),
      r_multiple: this.rMultipleCell(),
      tier: this.tierCell(),
      confidence_level: this.confidenceCell(),
      opened_at: this.openedCell(),
      closed_at: this.closedCell(),
      actions: this.actionsCell(),
    } as Record<string, TemplateRef<{ $implicit: TradeRow }>>;

    return tradeColumns(this.now)
      .filter((column) => column.key !== 'actions' || this.session.isAdmin())
      .map((column) => (cells[column.key] ? { ...column, cell: cells[column.key] } : column));
  });

  /**
   * What the current density hides.
   *
   * Computed from the visible set rather than fixed, so the expansion is
   * always the complement of what is on screen: switching to Full empties it
   * of everything Full now shows, which is the behaviour that makes the
   * expansion worth opening at all.
   */
  protected readonly hiddenFields = computed(() => {
    const shown = new Set(this.visible());
    return this.allColumns()
      .filter((column) => !shown.has(column.key) && !PINNED_COLUMNS.includes(column.key))
      .map((column) => ({
        key: column.key,
        header: column.header || column.key,
        numeric: !!column.numeric,
        render: (row: TradeRow): string => {
          const value = column.value ? column.value(row) : (row as never)[column.key];
          return value === null || value === undefined ? '—' : String(value);
        },
      }));
  });

  /** measured-zero always -- an empty filtered set is a measured answer,
   *  not missing data. sb-async's own empty branch (below) pre-empts
   *  sb-data-table's [emptyState] entirely (the table never renders while
   *  empty() is true), so that prop is gone rather than left as a second,
   *  now-unreachable answer to the same question. */
  protected readonly async = computed(() =>
    asyncInputs(this.store, { isEmpty: (data) => data.items.length === 0, priceTime: (data) => data.prices_as_of ?? null }),
  );

  /** A polite summary for the workspace's one live region — null until the
   *  first page has loaded. */
  protected readonly announce = computed(() => {
    const page = this.store.pagination();
    return page ? `${page.total} rows` : null;
  });

  /** v194 B7: rows on this page whose amount has no exchange rate. */
  protected readonly fxMissing = computed(
    () => (this.store.data()?.items ?? []).filter((r) => r.fx_missing === true).length,
  );
  protected readonly fxText = fxMissingText;

  /**
   * R6-05: "Showing 1–12 of 142" — a measured answer, not a decoration. Null
   * until the first page has loaded (same guard as `announce` above).
   *
   * A `total` of zero is not one state but two, and this repo distinguishes
   * them everywhere else (see the `emptyTitle` this mirrors, above): a
   * filter that narrowed the log to nothing is a measured zero, not the same
   * fact as a log that has never had a trade in it. The upper bound is
   * clamped to `total` so the last page never claims rows past the end of
   * the log (page 12 of 12 at 142 total, 12/page reads "133–142", not
   * "133–144").
   *
   * A non-zero total is rows, not plans (v194 B3): the note says so; the
   * range itself stays the pager's.
   */
  protected readonly countText = computed(() => {
    const page = this.store.pagination();
    if (!page) return null;
    const { total } = page;
    if (total === 0) {
      return this.store.activeFilterCount() > 0
        ? 'No trades match this filter'
        : 'No trades yet';
    }
    return ROW_COUNT_NOTE;
  });

  constructor() {
    // The one place the URL becomes store state. Reading every parameter
    // signal here is what makes a navigation refetch.
    effect(() => {
      const query: TradeQuery = {
        page: Number(this.page() ?? 1) || 1,
        // Reading the signal here is what makes a per-page change refetch --
        // the effect re-runs on every signal it reads, and DEFAULT_PER_PAGE
        // is a constant, so the selector wrote a preference that nothing
        // acted on. perPageForApi turns "All" (0) into the endpoint's cap;
        // 0 itself is rejected by _positive_int.
        per_page: perPageForApi(this.perPage()),
        sort: this.sort(),
        status: this.status(),
        outcome: this.outcome(),
        ticker: this.ticker(),
        strategy: this.strategy(),
        horizon: this.horizon(),
        direction: this.direction(),
        tier: this.tier(),
        origin: this.origin(),
        badge: this.badge(),
        confidence: this.confidence(),
        // Tri-state in the URL ('1' / '0' / absent), boolean on the wire.
        // Absent must stay undefined rather than becoming false: "no note" is
        // a filter, and not asking is not the same as asking for un-noted
        // trades. `_BOOLEAN_FILTERS` on the server compares it as a bool for
        // the same reason a `?has_note=1` string comparison matched nothing.
        has_note:
          this.has_note() === undefined ? undefined : this.has_note() === '1',
        today:
          this.today() === undefined ? undefined : this.today() === '1',
        openedFrom: this.opened_from() ?? null,
        openedTo: this.opened_to() ?? null,
        ...closedWindowQuery(this.closedWindow()),
      };
      this.store.setQuery(query, false);
    });
  }

  // v54 Task 28 dropped the unit from both columns on the header's
  // authority. That still holds for R -- one bare number under a header
  // that reads 'R'. It no longer holds for P&L: the cell pairs a percentage
  // with a money amount, and in card mode (below 640px) the header is a
  // <dt> label beside the value rather than a column head above it, so
  // '+2.34 (+118.20 USD)' loses which unit belongs to which figure. The
  // percentage units itself (sb-position-figure unit="pct", via figureText);
  // R does not. See dashboard.ts's matching note.
  protected readonly tone = figureTone;
  protected readonly isPhone = this.viewport.isPhone;
  protected fmtText = text;
  protected fmtDate = dateTime;
  protected openedAt = openedAt;
  protected bankedLegPct = bankedLegPct;
  protected bankedLegAmount = bankedLegAmount;
  protected readonly runnerCellInputs = runnerCellInputs;
  protected fmtNum(value: number | null, decimals = 2): string {
    return value === null || value === undefined ? '—' : value.toFixed(decimals);
  }

  protected fmtMoney(value: number | null): string {
    return money(value, this.connection.currency());
  }

  /** sb-magnitude's max, from the currently-loaded page rather than the
   *  whole trade history -- a page the user is actually looking at, not a
   *  scale that shifts under them as older extreme trades page out. Floored
   *  at 1 so a page of small/absent R figures doesn't divide by ~0. */
  protected readonly maxRMultiple = computed(() =>
    Math.max(1, ...this.store.rows().map((r) => Math.abs(r.r_multiple ?? 0))),
  );

  /** Plan ids are long; the column is 3rem wide and the full id is on the
   *  detail page it links to. */
  protected shortId(row: TradeRow): string {
    return row.id.length > 6 ? row.id.slice(-6) : row.id;
  }

  protected readonly partialOpenTitle = partialOpenTitle;
  protected readonly rowPlanMoves = rowPlanMoves;
  protected readonly statusWords = statusWords;

  /** v194 B3: "Leg N of M[ · reason]" for a leg row, null otherwise. */
  protected readonly legLabel = legLabel;
  /** v194 A4: this page has no win rate; say how the pages that do count. */
  protected readonly legNote = 'Win rate and N count plans on Analytics; the Dashboard and the Calendar count '
    + 'each realised leg as its own trade.';
  protected readonly legHelp = (row: TradeRow): string => legExplanation(row, this.legNote);
  protected readonly exportHint = EXPORT_HINT;

  /**
   * Every control routes through here. `resetPage` is the default because a
   * filter or sort change makes the current page meaningless — staying on
   * page 4 of a list that now has two pages shows an empty table, which reads
   * as "no results" and is the most common self-inflicted bug in a filtered
   * list.
   */
  protected navigate(patch: Record<string, string | number | null>, resetPage = true): void {
    const queryParams: Record<string, string | number | null> = { ...patch };
    if (resetPage) queryParams['page'] = null;

    for (const [key, value] of Object.entries(queryParams)) {
      // null drops the parameter, which is what keeps a cleared filter out of
      // the URL instead of leaving `status=` behind.
      if (value === '') queryParams[key] = null;
    }

    this.router.navigate([], { queryParams, queryParamsHandling: 'merge' });
  }

  /** Whichever of the lane's three parameters is set — only one ever is,
   *  because `onLaneChip` always writes all three together. */
  protected readonly laneSelected = computed(() => {
    const value = this.outcome() ?? this.status() ?? this.direction() ?? null;
    // The server compares these without case; so does the chip that is lit.
    return this.laneChips.find((c) => c.value.toLowerCase() === value?.toLowerCase())?.value ?? value;
  });

  /** Guard 1 (v95 §5): the sheet must say when something inside it is
   *  narrowing the table. Recomputed from the filters themselves, never from
   *  a flag someone has to remember to set. */
  protected readonly toolbarControls = computed<ToolbarControl[]>(() =>
    TRADES_CONTROLS.map((control) => ({
      ...control,
      active: this.isFilterEngaged(control.id),
      chip: this.filterChip(control.id),
    })),
  );

  /** v277 §2.3: a hidden filter's chip, "<caption>: <value in the control's words>"; null when off. */
  private filterChip(id: string): string | null {
    const value = this.filterWords[id]?.() ?? null;
    return value === null ? null : `${CHIP_NAME[id]}: ${value}`;
  }

  /** Each filter's value in its control's words, by toolbar control id.
   *  Tier reads its value: the option label "Tier A" would say Tier twice. */
  private readonly filterWords: Readonly<Record<string, () => string | null>> = {
    status: () => this.laneWords(),
    dates: () => this.dateWords(),
    ticker: () => this.ticker() || null,
    strategy: () => this.strategy() || null,
    tier: () => this.tier() || null,
    origin: () => optionWords(this.originOptions, this.origin()),
    horizon: () => optionWords(this.horizonOptions, this.horizon()),
    confidence: () => optionWords(this.confidenceOptions, this.confidence()),
    badge: () => optionWords(this.badgeOptions, this.badge()),
    note: () => optionWords(this.noteOptions, this.has_note()),
  };

  private laneWords(): string | null {
    const lane = this.laneSelected();
    return lane === null ? null : this.laneChips.find((c) => c.value === lane)?.label ?? lane;
  }

  private dateWords(): string | null {
    return this.isFilterEngaged('dates') ? rangeSummary(this.opened_from() || null, this.opened_to() || null) : null;
  }

  /** `columns`, `density` and `export` are not
   *  filters -- they have nothing to report here, and stay at the default
   *  `active: undefined`. */
  private isFilterEngaged(id: string): boolean {
    switch (id) {
      case 'status': return this.laneSelected() !== null;
      case 'dates': return this.opened_from() != null || this.opened_to() != null;
      case 'ticker': return !!this.ticker();
      case 'origin': return !!this.origin();
      case 'strategy': return !!this.strategy();
      case 'horizon': return !!this.horizon();
      case 'confidence': return !!this.confidence();
      case 'tier': return !!this.tier();
      case 'badge': return !!this.badge();
      case 'note': return !!this.has_note();
      default: return false;
    }
  }

  /**
   * Drive `status`, `outcome` or `direction` from one control-bar chip.
   *
   * All three are always written — one to the chip's value, the other two to
   * null — so switching from Win to Long cannot leave `outcome=win` behind in
   * the URL and silently intersect two filters, which would show an empty
   * table for a chip that looks selected. `null` (All) clears all three: it
   * is the lane's cleared state, not a ninth filter value, and leaves every
   * other filter (strategy, horizon, ...) untouched.
   */
  protected onLaneChip(value: string | null): void {
    const chip = this.laneChips.find((c) => c.value === value);
    this.navigate({
      status: chip?.param === 'status' ? chip.value : null,
      outcome: chip?.param === 'outcome' ? chip.value : null,
      direction: chip?.param === 'direction' ? chip.value : null,
    });
  }

  protected onSort(sort: SortSpec): void {
    this.navigate({ sort: toSortParam(sort) ?? null });
  }

  /** `sb-date-range`'s `changed` -- routes through `navigate()` like every
   *  other filter here, never `store.setQuery` directly, so the range
   *  survives a reload and stays pasteable. */
  protected onDateRange(range: { from: string | null; to: string | null }): void {
    this.navigate({ opened_from: range.from, opened_to: range.to });
  }

  /** v277 §2.3: a chip's remove resets that one filter, through the URL like every other filter. */
  onFilterRemoved(id: string): void {
    const reset = TRADES_FILTER_RESET[id];
    if (reset) this.navigate({ ...reset });
  }

  protected clearFilters(): void {
    this.navigate({
      status: null,
      outcome: null,
      ticker: null,
      strategy: null,
      horizon: null,
      direction: null,
      tier: null,
      origin: null,
      // Every filter, or Clear becomes a control that clears most of them —
      // which is worse than none, because the count beside it would then
      // disagree with what is on screen.
      badge: null,
      confidence: null,
      has_note: null,
      today: null,
      opened_from: null,
      opened_to: null,
      closed_from: null,
      closed_to: null,
    });
  }

  /** The row whose overview is open, over the loaded page (v254 §1.1); one
   *  that leaves it reads as vanished in the split host. */
  protected readonly selection = new SelectionModel(computed(() => this.store.rows().map(this.rowKey)));
  protected readonly drawerTrade = computed<TradeRow | null>(() => {
    const key = this.selection.selected();
    return key === null ? null : this.store.rows().find((row) => this.rowKey(row) === key) ?? null;
  });

  /** A tablet/desktop row click opens the overview; going to the trade page
   *  is the ticker link's job. */
  protected open(row: TradeRow): void {
    this.selection.select(this.rowKey(row));
  }

  /** On a phone a tap opens the table's own row drawer instead (every
   *  visible column stays reachable); this is its "Open full trade" link. */
  protected readonly tradeLink = (row: TradeRow): DetailLink => ({
    commands: ['/trades', row.id],
    label: 'Open full trade →',
  });

  protected closeDrawer(): void {
    this.selection.clear();
  }

  /** A drawer action (close, cancel ...) changed the trade: reload and close. */
  protected onDrawerAction(): void {
    this.store.load();
    this.closeDrawer();
  }

  protected ask(kind: TradeActionKind, row: TradeRow): void {
    this.pending.set({ kind, row });
  }

  protected readonly actionLabels = ACTION_LABELS;
  protected readonly actionsFor = availableActions;

  protected readonly confirmTitle = computed(() => {
    const action = this.pending();
    return action ? ACTION_TITLES[action.kind] : '';
  });

  protected readonly confirmLabel = computed(() => {
    const action = this.pending();
    return action ? ACTION_LABELS[action.kind] : 'Confirm';
  });

  protected readonly confirmConsequence = computed(() => {
    const action = this.pending();
    return action ? actionConsequence(action.kind, action.row) : '';
  });

  protected readonly bulkTitle = computed(() =>
    this.bulk() === 'history' ? 'Reset trade history' : 'Clear open positions',
  );

  /** v189: the history clear is an archived reset, not a plain delete.
   *  Names what goes and what stays, per spec v14 — these are the two widest
   *  destructive actions in the product, and "are you sure?" is answered yes
   *  reflexively. The counts are deliberately not quoted from the table:
   *  it is one filtered page, and these commands ignore the filter. */
  protected readonly bulkConsequence = computed(() =>
    this.bulk() === 'history'
      ? 'Clearing history is a full reset. Every closed trade and finished plan is archived to a file on the server, then deleted, and realized P&L and the drawdown history restart from the base balance, which lifts any throttle. New trades are sized off the base balance. Open positions and live plans are untouched. Refused while the kill switch is tripped.'
      : 'Every open position is deleted permanently — the whole book, not just this page or this filter. Linked plans end with it: waiting plans are cancelled, held positions are no longer monitored (no more stop or take-profit alerts), and banked TP1 dollars leave the balance with the trade. Closed history is untouched, and nothing is closed at a price. This cannot be undone.',
  );

  protected runBulk(): void {
    const kind = this.bulk();
    if (!kind) return;
    if (kind === 'history') this.store.clearHistory();
    else this.store.clearOpen();
    this.bulk.set(null);
  }

  protected runPending(): void {
    const action = this.pending();
    if (!action) return;

    this.working.set(true);
    runTradeAction(this.api, action.kind, action.row.id).subscribe({
      // No manual refetch on success: the command changes trades, the server
      // emits a `trades` event, and the store's effect reissues the current
      // query. Refetching here as well would double every command.
      next: () => {
        this.working.set(false);
        this.pending.set(null);
      },
      error: () => {
        this.working.set(false);
        this.pending.set(null);
      },
    });
  }
}
