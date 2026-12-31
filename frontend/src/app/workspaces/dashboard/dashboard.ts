import {
  ChangeDetectionStrategy,
  Component,
  DestroyRef,
  ElementRef,
  TemplateRef,
  computed,
  effect,
  inject,
  linkedSignal,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { ActivatedRoute, NavigationEnd, NavigationStart, Router } from '@angular/router';
import { isBackgroundRefresh } from '../../routing/route-loading.service';
import { CLOCK } from '../../ui/clock';
import { Viewport, ViewportService } from '../../ui/breakpoints';

import { CloseScope, TradeRow } from '../../api/models';
import { ApiClient } from '../../api/api-client';
import { ToastService } from '../../shell/toast.service';
import { ConnectionStore } from '../../stores/connection.store';
import { PreferencesStore } from '../../stores/preferences.store';
import { DashboardStore } from '../../stores/dashboard.store';
import { TapeStore } from '../../stores/tape.store';
import { TradesStore, liveTickers } from '../../stores/trades.store';
import { reloadOnTradeEvents } from '../../stores/trade-events';
import { AttentionCount } from '../../ui/attention/attention-count';
import { MarketChip } from '../../ui/attention/market-chip';
import { MarketRefresh } from '../../ui/market-refresh';
import { MarketValue } from '../../ui/market-value';
import { Async, asyncInputs } from '../../ui/async';
import { Button } from '../../ui/button';
import { ColumnDef, Density, RowContext } from '../../ui/data-table/data-table.types';
import { ConfidenceCell } from '../../ui/confidence-cell';
import { Flash } from '../../ui/flash';
import { PositionFigure, PositionPrice } from '../../ui/position-price';
import { figureTone } from '../../ui/position-format';
import { PlanCell, bankedLegAmount, bankedLegPct } from '../../ui/plan-cell';
import { runnerCellInputs } from '../../ui/runner-cell';
import { StatusCell, partialOpenTitle } from '../../ui/status-cell';
import { fxMissingText } from '../analytics/scope-bar';
import { legExplanation, legLabel } from '../trades/leg-label';
import { LegName } from '../trades/leg-name';
import {
  readTableColumns,
  readTableDensity,
  writeTableColumns,
  writeTableDensity,
} from '../../ui/table-prefs';
import {
  DASHBOARD_TABLE_ID,
  baselineColumns,
  PINNED_COLUMNS,
  openedAt,
} from '../trades/trades.columns';
import { amount, dateTime, money, pct, signed } from '../../ui/format';
import { Page } from '../../ui/page';
import { riskUnits } from '../../ui/risk-units';
import { Magnitude } from '../../ui/magnitude';
import { Panel } from '../../ui/layout';
import { ConfirmDialog } from '../../ui/confirm-dialog';
import { Hint } from '../../ui/hint';
import { RowLink } from '../../ui/row-link';
import { Icon } from '../../ui/icon';
import { PlanLifecycleDiagram } from '../../ui/plan-lifecycle-diagram';
import {
  dashboardColumns,
  expectedPnlPct,
  expectedR,
  expectedSlPct,
  liveUnrealizedAmount,
  livePnlPct,
  reconcileReorder,
  visibleForTab,
} from './dashboard.helpers';
import { PositionsTable } from './positions-table';
import { RowActions } from './row-actions';
import { SessionStore } from '../../stores/session.store';
import { IfAdminDirective } from '../../auth/if-admin.directive';
import { Location } from '@angular/common';
import { toSignal, takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { map } from 'rxjs';
import { ActivityEvent, deriveActivity } from './panels/activity';
import { TradeDrawer, TradeDrawerHeader } from './trade-drawer';
import { SelectionModel } from '../../ui/selection';
import { SplitDetail, SplitHeader, SplitHost } from '../../ui/split-host';
import { PANEL_HELP } from './panels/panel-help';
import { TradingPerformance } from './panels/trading-performance';
import { RecentActivity } from './panels/recent-activity';
import { MarketMovers } from './panels/market-movers';
import { IntradayFlips } from './panels/intraday-flips';
import { HeldBack } from './panels/held-back';
import { IntradayTrendStore } from '../../stores/intraday-trend.store';

/** Lifecycle statuses the server counts all-time in every scope
 *  (`_lifecycle_counts`): the scoped answer's numbers for these are as true
 *  as today's, so they stand in when today's fetch has failed. */
const ALL_TIME_STATUSES = new Set(['PENDING', 'ACTIVE', 'PARTIAL']);

/**
 * The Dashboard — spec v14 Decision 5's two-tier header plus a capped view of
 * what is currently open.
 *
 * Three large cards and six compact chips, and the split is the point:
 * hierarchy comes from size rather than from culling (design system Decision
 * 2), because fourteen equal-weight stat cards is what made the old dashboard
 * unreadable. The six metrics that moved to Analytics -- wins, losses, avg
 * realised P&L, best/worst trade, avg holding period -- are deliberately
 * absent. Re-adding one here is a design change, not a convenience.
 *
 * Two things live in the shell rather than here: scan status and bot status.
 * They are global facts, and duplicating them into a workspace is how the
 * "one thing in four places" problem started. The same rule retired the
 * separate KPI strip: Trading performance already carried expectancy, win
 * rate, realised and the open count, so the strip showed each twice.
 *
 * **No card-flash on refresh, and no transition on any number.** Spec 3
 * removed it: with push, "something changed" is continuous rather than a
 * discrete event, so a flash would fire more or less permanently, and an
 * animating figure is unreadable at exactly the glance this screen exists to
 * serve.
 *
 * **On `sb-page` (v195 Phase 4, §5.2).** The route title is the page's one
 * `h1`; Close all is the header's action. Trading performance leads (the
 * headline figures, open risk included, linking to Risk), Open positions is
 * the primary panel, and Recent activity, Today's flips and Held back today (v259, only while the intraday gate is shadow or on) and Market movers are secondary.
 *
 * The data path is NG36's tracer bullet: this component reads signals from its
 * stores, whose own effects own the event-driven refetches. `DashboardStore` is
 * provided on the route and survives between visits, so its effect covers only
 * the first load; each later creation of this component reopens the page
 * through `activate()` (v249).
 */

/** The page's order, top to bottom. */
const PAGE_ORDER = ['performance', 'positions', 'activity', 'flips', 'held', 'movers'];

/**
 * Panel order per band — v95 C3, re-decided in v195 §5.2, then again when the
 * KPI strip was merged into Trading performance.
 *
 * Trading performance (portfolio value, candles, the full card set including
 * expectancy, win rate and open risk) leads at every width, above Open
 * positions: on a phone the figures are no longer buried under the table, and
 * there is no second strip repeating them.
 *
 * A declaration, not a live reorder: sb-page's slots already render in this
 * order (KPIs slot, primary, secondary) at every band, and the secondary
 * elements sit in the template in this order.
 */
export const DASHBOARD_PANEL_ORDER: Partial<Record<Viewport, string[]>> = {
  xs: PAGE_ORDER,
  sm: PAGE_ORDER,
  md: PAGE_ORDER,
  lg: PAGE_ORDER,
  xl: PAGE_ORDER,
};

/**
 * Open Positions' columns — v95 C4, exported for E1's parity gate.
 *
 * Not a separate definition: this table renders the same `tradeColumns()`
 * set Trades does, minus the strategy badge (`dashboardColumns`; same `COMPACT_COLUMNS`/`FULL_COLUMNS`
 * baseline, same `DASHBOARD_TABLE_ID` preference key for the ORDER only), so
 * it already carries the floors v95 C2 declared there. A second, hand-tuned
 * floor list for the same ten-to-sixteen columns would drift from C2's the
 * first time either changed — two names for one fact is exactly what this
 * plan's global constraints exist to prevent. `now: signal(Date.now())`
 * default: the gate reads `inlineFrom`, never a cell's rendered value, so
 * which instant it is does not matter here.
 *
 * v195 correction 8: the same function carries NEVER_COLLAPSED_COLUMNS
 * (trades.columns.ts), so Open positions keeps ticker, side, plan, stop,
 * P&L, R and tier inline on a tablet with no list of its own. */
export const DASHBOARD_COLUMNS = dashboardColumns();

/** The trade drawer's query parameter (v179 §3.2). dashboard.routes.ts's
 *  rerun rule names the same string. */
const TRADE_PARAM = 'trade';

/** First row with this id: a scaled-out trade's legs share it, leg 0 first. */
function findTrade(rows: readonly TradeRow[], id: string): TradeRow | null {
  return rows.find((row) => row.id === id) ?? null;
}

/** Every column the picker offers: a saved arrangement keeps any of them, not only the density's defaults. */
const PICKABLE_KEYS = dashboardColumns().map((column) => column.key);

@Component({
  selector: 'sb-dashboard',
  imports: [
    PositionPrice,
    PositionFigure,
    Magnitude, Panel, PositionsTable, RowActions, IfAdminDirective, ConfirmDialog,
    StatusCell, PlanCell, ConfidenceCell, Async, Button, Flash,
    Hint, MarketValue, MarketRefresh, MarketChip, AttentionCount, PlanLifecycleDiagram, RowLink, Icon, TradingPerformance,
    RecentActivity, IntradayFlips, HeldBack, MarketMovers, TradeDrawer, TradeDrawerHeader, SplitHost, SplitDetail, SplitHeader, Page, LegName,
  ],
  // TradesStore, not DashboardStore -- that one is provided at the route
  // level (dashboard.routes.ts). This instance is this page's own, for the
  // activity feed's own query (newest-first, every status), separate from
  // sb-positions-table's own instance (it provides its own -- see
  // positions-table.ts).
  providers: [TradesStore],
  changeDetection: ChangeDetectionStrategy.OnPush,
  // v54 D1: this workspace answers "how am I doing?" -- hero figures, room
  // to breathe -- so it defaults to the presentation register. Set on the
  // host (a static class, not a template wrapper) because :host IS the grid
  // container the register's variables need to reach; a class in the
  // template's own markup would land one level too deep.
  host: {
    class: 'register-presentation',
    // Scoped to the close-all menu specifically (closeAllMenuRef, below),
    // not "outside this whole component" -- this component IS the page, so
    // almost every click on it would otherwise count as "outside".
    '(document:click)': 'onDocumentClickForCloseAllMenu($event)',
    '(document:keydown.escape)': 'closeAllMenuOpen.set(false)',
  },
  // Provided here rather than in root: the store is created on entry and
  // destroyed on exit, so a workspace does not hold stale state while you
  // are looking at another one. `sb-positions-table` below provides its own
  // `TradesStore` instance (see positions-table.ts) -- neither this one nor
  // that one touch the Trades workspace's own copy.
  template: `
    <sb-page [secondaryFromTablet]="true">
      <!-- v195 Phase 4: Close all is a money-moving bulk action, so it sits
           in the page header's actions, danger-quiet, behind its menu and its
           confirm dialog. Deliberately not clear-open (it DELETES records and
           stays on Trades) -- see closeAllConsequence for the wording that
           keeps the two apart. A dropdown, not one button: ACTIVE and PARTIAL
           are different enough states that closing only one of them is a
           real, distinct action. -->
      <div *sbIfAdmin page-actions class="close-all-menu" #closeAllMenu>
            <button sb-button variant="danger-quiet" type="button"
                    data-action="close-all"
                    [attr.aria-expanded]="closeAllMenuOpen()"
                    aria-haspopup="menu"
                    [disabled]="!openCount()"
                    (click)="toggleCloseAllMenu($event)">
              Close all open/partial
            </button>
            @if (closeAllMenuOpen()) {
              <div class="menu elev-overlay" role="menu">
                <button sb-button variant="ghost" type="button" role="menuitem"
                        [disabled]="!activeCount()"
                        (click)="requestCloseAll('open')">
                  Close all open
                </button>
                <button sb-button variant="ghost" type="button" role="menuitem"
                        [disabled]="!partialCount()"
                        (click)="requestCloseAll('partial')">
                  Close all partial
                </button>
                <button sb-button variant="ghost" type="button" role="menuitem"
                        [disabled]="!openCount()"
                        (click)="requestCloseAll('open_partial')">
                  Close all open/partial
                </button>
              </div>
            }
      </div>

    <!-- Trading performance leads the page, above Open positions: the one
         panel for the headline figures (it absorbed the old KPI strip, whose
         expectancy, win rate, realised and open-count tiles it already
         carried; open risk moved in as its own card). Each panel owns its
         first-load state, so a slow summary never hides the positions table. -->
    <sb-async page-kpis class="performance-async"
      [loading]="async().loading"
      [error]="async().error"
      [empty]="false"
      [refreshing]="async().refreshing" [stale]="async().stale" [asOf]="async().asOf"
      emptyReason="measured-zero"
      emptyTitle="No open positions"
      emptyWhen="Figures appear here once the book loads."
      shape="tiles" [size]="{ n: 6 }"
      (retry)="store.load()"
    >
    <!-- v85: the five metric cards, the chip row, the realised-count line
         and the lifecycle nav strip are replaced by the panel below (D9).
         Portfolio Value merged into this one panel rather than sitting
         beside it as its own card -- both describe "how am I doing", and
         they never disagree, so one heading now covers both. -->
    <div class="performance-stack">
    <sb-trading-performance
      [balance]="store.balance()"
      [changePct]="store.equityChangePct()" [equityMeta]="store.equityMeta()"
      [points]="store.equityPoints()"
      [openPnlPct]="store.openPnlPct()"
      [openPnlAmount]="store.openPnlAmount()"
      [openMeta]="store.openMeta()"
      [winRate]="store.winRate()"
      [expectancyR]="store.expectancyR()"
      [winRateN]="store.winRateN()"
      [expectancyN]="store.expectancyN()"
      [avgConfidence]="store.avgConfidence()"
      [realizedAmount]="store.realizedAmount()"
      [todayRealized]="store.todayRealized()"
      [todayLoading]="store.todayLoading()"
      [todayError]="store.todayError()"
      [openTrades]="store.openTrades()"
      [openRisk]="openRiskText()"
      [riskCap]="riskCapText()"
      [payoffRatio]="store.payoffRatio()"
      [currency]="connection.currency()"
      [selection]="store.selection()"
      [stale]="store.stale()"
      [loading]="store.loading()"
      (presetChange)="store.setPreset($event)"
      [chartTarget]="store.chartTarget()"
      (chartRangeChange)="store.setRange($event)"
      (viewReset)="store.resetView()"
    />
    <!-- v194 B7: closes and positions with no exchange rate are left out
         of the money figures above; say how many. -->
    @if (fxMissing() > 0) {
      <p class="fx-caveat" role="note">{{ fxText(fxMissing()) }}</p>
    }
    </div>
    </sb-async>

    <sb-split-host page-primary class="positions-split" pageKey="dashboard" [selection]="selection"
                   [heading]="drawerTrade()?.ticker ?? 'Trade'" (closed)="closeTrade()">
      <sb-panel #positionsPanel split-list class="positions-panel" heading="Open positions" [flush]="true" [description]="positionsAbout" [descriptionHint]="false">
        <!-- The lifecycle and sizing context share one help trigger. The
             per-trade sizing mode belongs on the detail view, where its source
             data is available. -->
        <!-- v201: Refresh asks the refresher for the live rows' prices. -->
        <!-- v253 §2: the market phase once instead of dimming rows; N new ↓ while cued rows wait off screen. -->
        <sb-market-chip panel-actions />
        @if (positionsScope(); as scope) {
          <sb-attention-count panel-actions [scope]="scope" />
        }
        <sb-market-refresh *sbIfAdmin panel-actions [symbols]="liveSymbols()" />
        <sb-hint panel-actions class="lifecycle-hint" [xl]="true" align="left"
                 label="About open positions">
          <span class="hint-heading">Plan lifecycle</span>
          <span class="hint-copy">
            <strong>What appears here:</strong> Only trades that meet <em>every</em>
            configured requirement (min reward, stop distance, risk:reward, min
            strategies confirmed, min confidence) are logged as paper trades.
            PENDING → ACTIVE → PARTIAL → CLOSED shows a plan from entry through
            its first and final exits.
          </span>
          <sb-plan-lifecycle-diagram />
          <span class="hint-heading">Columns</span>
          <span class="hint-copy">
            <strong>P&amp;L:</strong> live P&L, then projected P&L at target and at stop.
            <strong>Expected R:</strong> projected R if price reaches target.
          </span>
          <span class="hint-heading">Sizing</span>
          @if (premiumExplanation(); as explanation) {
            <span class="hint-copy">{{ explanation }}</span>
          }
          <span class="hint-copy">
            Share counts are snapshotted when a position opens. A trade logged
            before that snapshot existed shows an estimate instead, and a position
            opened under a different sizing mode will not match the premium note
            above.
          </span>
        </sb-hint>

        <!-- v85 D11: one table, five lifecycle tabs, replacing the four
             stacked groups. Only the active tab fetches -- see
             positions-table.ts's own docstring for why that is strictly less
             work for the same answer. -->
        <sb-positions-table
          [counts]="lifecycleCounts()"
          [today]="true"
          [columns]="columns()"
          [visibleFor]="columnsForTab"
          [pinned]="pinned"
          [rowKey]="rowKey"
          phoneTap="emit"
          [selection]="selection"
          (rowActivate)="openTrade($event)"
          (reorder)="onReorder($event)"
        >
        </sb-positions-table>
      </sb-panel>
      <!-- v254 §1.3: sheet, drawer to 1439px, split pane from 1440; the open trade lives in ?trade=. -->
      <ng-template sbSplitHeader>
        @if (drawerTrade(); as trade) { <sb-trade-drawer-header [row]="trade" /> }
      </ng-template>
      <ng-template sbSplitDetail>
        <!-- One drawer per row key: an open actions menu never carries to another trade; a reload keeps it. -->
        @if (drawerTrade(); as trade) {
          @for (item of [trade]; track rowKey(item)) { <sb-trade-drawer [row]="item" (actionDone)="onTradeAction()" /> }
        }
      </ng-template>
    </sb-split-host>

    <sb-async page-secondary class="activity-async" [loading]="activityAsync().loading" [error]="activityAsync().error" [empty]="false"
              emptyReason="measured-zero" emptyTitle="Recent activity"
              emptyWhen="Activity appears here as plans post and trades fill."
              shape="table" [size]="{ rows: 4, cols: 3 }"
              (retry)="recent.load()">
      <sb-recent-activity [events]="activity()" (eventActivate)="openActivity($event)" />
    </sb-async>
    @if (intradayShown()) {
      <sb-async page-secondary class="flips-async" [error]="intradayError()" [empty]="false"
                emptyReason="measured-zero" emptyTitle="Today's flips"
                emptyWhen="Flips appear here as the intraday scans run."
                shape="table" [size]="{ rows: 2, cols: 3 }"
                (retry)="intraday.refresh()">
        <sb-intraday-flips [flips]="intraday.flips()" [session]="intraday.response()?.session ?? null"
                           [state]="intraday.response()?.state ?? null" />
      </sb-async>
    }
    @if (intradayShown()) {
      <sb-async page-secondary class="held-async" [error]="intradayError()" [empty]="false"
                emptyReason="measured-zero" emptyTitle="Held back today"
                emptyWhen="Held-back plans appear here as the intraday scans run."
                shape="table" [size]="{ rows: 3, cols: 4 }"
                (retry)="intraday.refresh()">
        <sb-held-back [holds]="intraday.holds()" [shadow]="intraday.shadow()" />
      </sb-async>
    }
    <sb-async page-secondary class="movers-async" [loading]="tapeAsync().loading" [error]="tapeAsync().error" [empty]="false"
              emptyReason="measured-zero" emptyTitle="Market movers"
              emptyWhen="Movers appear here once watchlist prices arrive."
              shape="table" [size]="{ rows: 4, cols: 2 }"
              (retry)="tape.load()">
      <sb-market-movers [rows]="tape.rows()" />
    </sb-async>

    <sb-confirm-dialog
      [open]="confirmCloseAll() !== null"
      [title]="closeAllTitle()"
      [requireHold]="true"
      [consequence]="closeAllConsequence()"
      [confirmLabel]="closeAllConfirmLabel()"
      (confirmed)="closeAll()"
      (cancelled)="confirmCloseAll.set(null)"
    />

    </sb-page>

    <!-- v248 § 1f: NOW reads as on Trades -- the shared sb-position-price. -->
    <ng-template #nowCell let-row>
      <sb-position-price [row]="row" />
    </ng-template>

    <ng-template #statusCell let-row>
      <sb-status-cell [row]="row" />
    </ng-template>
    <ng-template #planCell let-row>
      <!-- v177: runnerCellInputs keys the two-line runner cell and the
           closed runner's exit on row.status -- identical in trades.ts. -->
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
    <!-- Direction folds into this cell (no separate Direction column here --
         see deriveClosedVisible/deriveOpenVisible) to save the width a whole
         column cost for one glyph. -->
    <ng-template #confidenceCell let-row>
      <sb-confidence-cell
        [level]="row.confidence_level"
        [score]="row.confidence_score"
        [direction]="row.direction"
      />
    </ng-template>

    <!-- cells ---------------------------------------------------------- -->

    <!-- v277 §2.4: the symbol is the first column and the row's link (row activation is mouse-only by the table's
         design, so this anchor is the keyboard route into a position). The partial and trailing icons, the
         open-share hint and the leg label (v194 B3) moved here from the short id, a picker column now. -->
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

    <!-- row.id IS the plan id (dashboard.py's _row_from_plan); shortId trims it for the optional # column. -->
    <ng-template #numCell let-row>
      <sb-row-link [link]="['/trades', row.id]">{{ shortId(row) }}</sb-row-link>
    </ng-template>

    <!-- The % alone didn't say how much money that was -- pairing it with
         the realised amount (same sign, same field realized_pnl_amount
         Trade History already shows in its own "Realised" column) answers
         that without a second column. Only ever populated together: both are
         null until a position closes.

         pnl_pct itself is null for every PENDING/ACTIVE/PARTIAL row --
         dashboard.py's closed_pnl needs an exit_price, which does not exist
         until a position closes -- so those three groups fell through to an
         em dash regardless of how the position was actually doing. The else
         branch reads the same way the Plan cell does (entry → target / stop)
         but in P&L% instead of price: LIVE (where it is right now, real,
         plain colour) → TP (green, dashed -- projected) - SL (red, dashed --
         projected), from the same entry/stop/target/current_price the Plan
         cell already shows. -->
    <ng-template #pnlCell let-row>
      @if (row.pnl_pct !== null) {
        <!-- An open row carries a live pnl_pct too, so it lands here, not in
             the else branch; price_as_of is null on a closed row, which keeps
             its realised figure out of sb-market-value (it hides a value
             with no as-of). v201: price, age and refresh spinner through
             sb-market-value. -->
        @if (row.price_as_of || row.price_refreshing) {
          <sb-market-value [asOf]="row.price_as_of ?? null" [stale]="row.current_price_stale ?? false"
            [refreshing]="row.price_refreshing ?? false"
            [error]="row.price_error ?? null" [errorAt]="row.price_error_at ?? null">
            <span [sbFlash]="row.pnl_pct" [class]="tone(row.pnl_pct, row.price_kind)">
              <sb-position-figure [value]="row.pnl_pct" unit="pct" [kind]="row.price_kind ?? null" />
              <span class="pnl-amount"> ({{ fmtMoney(row.realized_pnl_amount) }})</span>
            </span>
          </sb-market-value>
        } @else {
          <span [sbFlash]="row.pnl_pct" [class]="tone(row.pnl_pct, row.price_kind)">
            <sb-position-figure [value]="row.pnl_pct" unit="pct" [kind]="row.price_kind ?? null" />
            <span class="pnl-amount"> ({{ fmtMoney(row.realized_pnl_amount) }})</span>
          </span>
          @if (row.price_kind === 'prev_close') {
            <!-- A prev close has no as-of, so the figure cannot sit inside sb-market-value (it hides a
                 value with no as-of); this empty one carries the spinner and the current error, so a
                 phone row, where NOW is not inline, still shows a real failure (spec v248 § 1g). -->
            <sb-market-value [asOf]="null" [refreshing]="row.price_refreshing ?? false"
              [error]="row.price_error ?? null" [errorAt]="row.price_error_at ?? null" />
          }
        }
      } @else {
        <span class="pnl-plan">
          <sb-market-value [asOf]="row.price_as_of ?? null" [stale]="row.current_price_stale ?? false"
            [refreshing]="row.price_refreshing ?? false"
            [error]="row.price_error ?? null" [errorAt]="row.price_error_at ?? null">
          <span [sbFlash]="livePnlPct(row)" [class]="tone(livePnlPct(row), null)">
            <sb-position-figure [value]="livePnlPct(row)" unit="pct" />
            <!-- Only once shares exist to have a dollar value at all -- a
                 PENDING row still projects a live PERCENTAGE off its
                 trigger, but has bought nothing yet. !== null, not a plain
                 truthy check: a break-even position is a real $0.00, not
                 "no value yet". Scaled by open_shares, not shares: a
                 PARTIAL row already closed part of itself at TP1, so this
                 is smaller than the same price move would show on the
                 original size. -->
            @if (liveUnrealizedAmount(row) !== null) {
              <span class="pnl-amount"> ({{ fmtMoney(liveUnrealizedAmount(row)) }})</span>
            }
          </span>
          </sb-market-value>
          <span class="sep">{{ ' → ' }}</span>
          <span class="tp expected">{{ fmtPct(expectedPnlPct(row)) }}</span>
          <span class="sep">{{ ' - ' }}</span>
          <span class="sl expected">{{ fmtPct(expectedSlPct(row)) }}</span>
        </span>
      }
    </ng-template>

    <!-- See pnlCell above -- same real-vs-projected split, same reasoning.
         The real branch colours by sign too (tone), same as the
         projected branch already did -- a closed loss's R used to render
         in the same plain colour as a win's, which read as "no P&L info"
         at a glance where the pnl_pct column right next to it was
         unmistakably red or green.
         v54 Task 28: the header ('R') already names the unit, signed() not
         fmtR() so the cell does not repeat it; sb-magnitude beneath both
         branches (see R_MAGNITUDE_MAX for why it is a fixed reference
         scale, not an observed max, here specifically). -->
    <ng-template #rMultipleCell let-row>
      @if (row.r_multiple !== null) {
        <span [sbFlash]="row.r_multiple" [class]="tone(row.r_multiple, row.price_kind)"><sb-position-figure [value]="row.r_multiple" unit="r" [kind]="row.price_kind ?? null" /></span>
        <sb-magnitude [value]="row.r_multiple" [max]="R_MAGNITUDE_MAX" />
      } @else {
        <span
          class="expected"
          [sbFlash]="expectedR(row)"
          [class]="tone(expectedR(row), null)"
        ><sb-position-figure [value]="expectedR(row)" unit="r" /></span>
        <sb-magnitude [value]="expectedR(row)" [max]="R_MAGNITUDE_MAX" />
      }
    </ng-template>

    <!-- Trades has these two (trades.ts's own openedCell/closedCell); the
         Dashboard never did, so opened_at/closed_at fell through to the
         table's default cell renderer, which reads column.value -- and
         neither column defines one, so every row rendered the "no value"
         em dash regardless of what the row actually held. -->
    <ng-template #openedCell let-row>{{ fmtDate(openedAt(row)) }}</ng-template>
    <ng-template #closedCell let-row>{{ fmtDate(row.closed_at) }}</ng-template>
    <ng-template #actionsCell let-row>
      <sb-row-actions [row]="row" (done)="store.load()" />
    </ng-template>
  `,
  styleUrl: './dashboard.component.scss',
})
export class Dashboard {
  protected readonly positionsAbout = PANEL_HELP.openPositions;
  private readonly now = inject(CLOCK);
  private readonly router = inject(Router);
  private readonly session = inject(SessionStore);
  private readonly api = inject(ApiClient);
  private readonly toast = inject(ToastService);
  protected readonly store = inject(DashboardStore);
  /** For the currency symbol alone. `ConnectionStore` is root-provided and
   *  the shell already keeps it fresh, so reading it here costs no request. */
  protected readonly connection = inject(ConnectionStore);

  /** Open risk for Trading performance's card: money and % of account
   *  together (§5.2), against the dollar-risk cap. */
  protected readonly openRiskText = computed(() =>
    riskUnits(this.store.heatEnforcedPct(), this.store.balance(), this.connection.currency()));
  protected readonly riskCapText = computed(() => {
    const cap = this.store.riskCapPct();
    return cap === null ? null : `cap ${riskUnits(cap, this.store.balance(), this.connection.currency())}`;
  });

  /** Root-provided and already loaded by the shell (the top bar's own tape
   *  lanes) -- this page only reads `rows()`, it never calls `load()`. */
  protected readonly tape = inject(TapeStore);
  /** This page's own instance, and NOT the positions table's: that one holds
   *  whichever single tab is selected, which is the wrong population for a
   *  feed that must span opens and closes at once. Provided on this component
   *  (see `providers`), so it is created on entry and destroyed on exit. */
  protected readonly recent = inject(TradesStore);

  /** v201: unique tickers of the live (not yet closed) rows, for Refresh. */
  protected readonly liveSymbols = computed(() => liveTickers(this.recent.rows()));
  protected readonly activity = computed(() => deriveActivity(this.recent.rows()));
  /** v259: SPY's intraday trend, today's flips and holds (root store; refetches per scan pass). */
  protected readonly intraday = inject(IntradayTrendStore);
  /** The intraday cards show while the gate is shadow or on, and on a failed fetch (with Retry). */
  protected readonly intradayShown = computed(() => this.intraday.enabled() || this.intraday.status() === 'error');
  protected readonly intradayError = computed(() =>
    this.intraday.status() === 'error' ? 'The intraday market trend did not load.' : null);
  protected readonly activityAsync = computed(() => asyncInputs(
    { data: () => this.recent.empty() ? null : this.recent.rows(),
      loading: this.recent.loading, error: this.recent.error },
    { isEmpty: () => false },
  ));
  private readonly route = inject(ActivatedRoute);
  private readonly location = inject(Location);
  private readonly tradeParam = toSignal(
    this.route.queryParamMap.pipe(map((params) => params.get(TRADE_PARAM))),
    { initialValue: null },
  );

  /** Opened from a link (reload, shared URL, Forward): there is no entry of
   *  ours for × to go back over, so × replaces the URL instead. */
  private coldOpen = false;
  /** The id an in-page open is pushing, until the URL carries it -- so a
   *  refresh landing mid-navigation cannot read the still-empty parameter
   *  as "closed". */
  private pendingId: string | null = null;
  /** The activity rows have answered (rows or an error): only then may a
   *  link whose trade is absent redirect (index Review Focus). */
  private readonly recentSettled = computed(() =>
    !this.recent.loading() && (!this.recent.empty() || this.recent.error() !== null));

  private readonly syncTradeFromUrl = effect(() => {
    const id = this.tradeParam();
    const settled = this.recentSettled();
    untracked(() => this.syncTrade(id, settled));
  });
  protected readonly tapeAsync = computed(() => asyncInputs(
    { data: () => this.tape.rows(), loading: this.tape.loading, error: this.tape.error },
    { isEmpty: () => false },
  ));

  constructor() {
    // v249: the store outlives this component; each new visit reopens the page.
    this.store.activate(inject(DestroyRef));
    // Every status, newest first. ACTIVITY_WINDOW rows in, at most six events
    // out (deriveActivity's own cap) -- a row can yield two events, so the
    // fetch has to be wider than the feed.
    this.recent.setQuery({ sort: '-opened_at', page: 1, per_page: 20 });
    reloadOnTradeEvents(this.recent);
    this.reselectOnSameUrlNavigation();
  }

  /** A toast or link to the URL already shown changes no parameter, so the
   *  effect above stays quiet: after stepping away, show the linked trade
   *  again. A data reload keeps the stepped one, and so does the background
   *  refresh after a mutation, although it navigates to the same URL. */
  private reselectOnSameUrlNavigation(): void {
    let sameUrl = false;
    this.router.events.pipe(takeUntilDestroyed()).subscribe((event) => {
      if (event instanceof NavigationStart) sameUrl = this.revisits(event.url);
      else if (event instanceof NavigationEnd && sameUrl) this.reselectLinked();
    });
  }

  /** Whether a starting navigation is someone asking for the URL on screen again. */
  private revisits(url: string): boolean {
    return url === this.router.url && !isBackgroundRefresh(this.router.currentNavigation()?.extras.info);
  }

  private reselectLinked(): void {
    const row = this.opened();
    if (row === null || row.id !== this.tradeParam()) return;
    if (this.selection.selected() !== this.rowKey(row)) this.show(row);
  }

  /** Zero open positions is a RESULT (the scan found nothing qualifying in
   *  this scope), not missing data -- measured-zero, not no-data-yet. */
  protected readonly async = computed(() =>
    asyncInputs(this.store, { isEmpty: (data) => data.open_trades === 0, priceTime: (data) => data.market_meta?.as_of ?? null }),
  );

  /** A polite summary for the workspace's one live region — null while there
   *  is nothing loaded yet to summarise. Text that does not change does not
   *  re-announce; this is not a running commentary on every push. */
  protected readonly announce = computed(() =>
    this.store.empty() ? null : `${this.store.openTrades()} open trades`,
  );

  /** v79: a scaled-out position arrives from /api/v1/trades as one row per
   *  realized leg, and every leg carries the same plan id -- so the id alone
   *  is not unique and the table's trackBy would collapse the two rows into
   *  one. Same key Trades and the ticker detail use. */
  protected readonly rowKey = (row: TradeRow) => `${row.id}:${row.leg_index}`;

  /* -- v254 §1: the open trade. A position row comes from sb-positions-table's
     own TradesStore, an activity or linked row from `recent`, so the page
     remembers the row it opened. -- */

  private readonly positionsTable = viewChild(PositionsTable);
  private readonly positionRows = computed(() => this.positionsTable()?.rows() ?? []);
  private readonly positionKeys = computed(() => this.positionRows().map(this.rowKey));
  /** The row this page opened (a position row, an activity row or a link's). */
  private readonly opened = signal<TradeRow | null>(null);
  private readonly openedKey = computed(() => { const row = this.opened(); return row ? this.rowKey(row) : null; });
  /** The opened row has been in the positions table: leaving it is "no longer in the list" (v254 §1.4). */
  private readonly listed = linkedSignal<{ key: string | null; keys: readonly string[] }, boolean>({
    source: () => ({ key: this.openedKey(), keys: this.positionKeys() }),
    computation: ({ key, keys }, previous) =>
      key !== null && (keys.includes(key) || (previous?.source.key === key && previous.value)),
  });
  /** Row keys: the positions tab, plus the opened row when it came from elsewhere. */
  protected readonly selection = new SelectionModel(computed(() => {
    const keys = this.positionKeys();
    const key = this.openedKey();
    const listed = this.listed();   // read on every pass, so it sees the row while it is in the table
    return key === null || listed || keys.includes(key) ? keys : [...keys, key];
  }));
  protected readonly drawerTrade = computed<TradeRow | null>(() => {
    const key = this.selection.selected();
    if (key === null) return null;
    const opened = this.opened();
    return this.positionRows().find((row) => this.rowKey(row) === key)
      ?? (opened !== null && this.rowKey(opened) === key ? opened : null);
  });

  /** The lifecycle strip's counts, reshaped for the tab labels. The strip
   *  itself is gone (R4-07) -- these numbers moved onto the tabs. Today's
   *  in every mode: the Closed and Cancelled tabs always list today's
   *  closes (`[today]="true"`), whatever period the KPI cards show, so the
   *  counts come from the today response, never the scoped one. */
  /** An empty today list (fetch failed or not landed yet) falls back to the all-time open counts. */
  protected readonly lifecycleCounts = computed(() => {
    const today = this.store.todayLifecycle();
    const rows = today.length > 0
      ? today
      : this.store.lifecycle().filter((e) => ALL_TIME_STATUSES.has(e.status));
    return Object.fromEntries(rows.map((e) => [e.status, e.count]));
  });

  /** Bound as a value, not called in the template: the table takes the
   *  function and applies it per tab.
   *
   *  Named `columnsForTab`, not `visibleForTab`: the imported helper is
   *  already called that, and a class member of the same name reads as a
   *  recursive call to anyone skimming it. */
  protected readonly columnsForTab = (tab: string) => visibleForTab(tab, this.visible());

  /* -- v85 D13/D14: close all open/partial ----------------------------- */

  /** `null` = no confirmation pending; otherwise which scope was picked
   *  from the dropdown and is now waiting on the confirm dialog. */
  protected readonly confirmCloseAll = signal<CloseScope | null>(null);

  protected readonly closeAllMenuOpen = signal(false);
  private readonly closeAllMenuRef =
    viewChild<ElementRef<HTMLElement>>('closeAllMenu');
  /** Handoff 35: the count's scope is the panel element itself. */
  private readonly positionsPanel = viewChild('positionsPanel', { read: ElementRef });
  protected readonly positionsScope = computed<Element | null>(() => this.positionsPanel()?.nativeElement ?? null);

  /** ACTIVE + PARTIAL only — a PENDING plan never filled, so there is nothing
   *  to close and cancelling is the different act that applies to it. */
  protected readonly activeCount = computed(() => this.lifecycleCounts()['ACTIVE'] ?? 0);
  protected readonly partialCount = computed(() => this.lifecycleCounts()['PARTIAL'] ?? 0);
  protected readonly openCount = computed(() => this.activeCount() + this.partialCount());

  protected toggleCloseAllMenu(event: MouseEvent): void {
    event.stopPropagation();
    this.closeAllMenuOpen.update((v) => !v);
  }

  protected onDocumentClickForCloseAllMenu(event: MouseEvent): void {
    if (!this.closeAllMenuOpen()) return;
    const wrapper = this.closeAllMenuRef()?.nativeElement;
    if (wrapper && !wrapper.contains(event.target as Node)) this.closeAllMenuOpen.set(false);
  }

  protected requestCloseAll(scope: CloseScope): void {
    this.closeAllMenuOpen.set(false);
    this.confirmCloseAll.set(scope);
  }

  /** The count the picked scope actually closes -- "This closes 2
   *  position(s)" would be wrong (and scarier or safer than the truth in
   *  either direction) if it always quoted the combined count regardless of
   *  which of the three menu items was picked. */
  private readonly closeAllScopeCount = computed(() => {
    switch (this.confirmCloseAll()) {
      case 'open': return this.activeCount();
      case 'partial': return this.partialCount();
      default: return this.openCount();
    }
  });

  protected readonly closeAllTitle = computed(() => {
    switch (this.confirmCloseAll()) {
      case 'open': return 'Close all open positions?';
      case 'partial': return 'Close all partial positions?';
      default: return 'Close all open/partial positions?';
    }
  });

  protected readonly closeAllConfirmLabel = computed(() => {
    switch (this.confirmCloseAll()) {
      case 'open': return 'Close open';
      case 'partial': return 'Close partial';
      default: return 'Close all';
    }
  });

  /** Names what the action does, in the words that distinguish it from
   *  clear-open next door: this REALISES profit or loss, that one deletes
   *  records and realises nothing. */
  protected readonly closeAllConsequence = computed(() =>
    `This closes ${this.closeAllScopeCount()} position(s) at their current price and `
    + 'realises the profit or loss. Pending plans are not affected. '
    + 'This cannot be undone.',
  );

  protected closeAll(): void {
    const scope = this.confirmCloseAll();
    this.confirmCloseAll.set(null);
    if (!scope) return;
    this.api.closeOpenTrades(scope).subscribe({
      next: (result) => {
        this.toast.show(
          result.failed
            ? `Closed ${result.closed}, ${result.failed} failed — check the log.`
            : `Closed ${result.closed} position${result.closed === 1 ? '' : 's'}.`,
          result.failed ? 'warn' : 'info',
        );
        this.store.load();
      },
      error: () => this.toast.show('Could not close positions.', 'error'),
    });
  }

  private readonly numCell =
    viewChild.required<TemplateRef<RowContext<TradeRow>>>('numCell');
  private readonly tickerCell =
    viewChild.required<TemplateRef<RowContext<TradeRow>>>('tickerCell');
  private readonly pnlCell =
    viewChild.required<TemplateRef<RowContext<TradeRow>>>('pnlCell');
  private readonly rMultipleCell =
    viewChild.required<TemplateRef<RowContext<TradeRow>>>('rMultipleCell');
  private readonly nowCell =
    viewChild.required<TemplateRef<RowContext<TradeRow>>>('nowCell');
  private readonly statusCell =
    viewChild.required<TemplateRef<RowContext<TradeRow>>>('statusCell');
  private readonly planCell =
    viewChild.required<TemplateRef<RowContext<TradeRow>>>('planCell');
  private readonly confidenceCell =
    viewChild.required<TemplateRef<RowContext<TradeRow>>>('confidenceCell');
  private readonly openedCell =
    viewChild.required<TemplateRef<RowContext<TradeRow>>>('openedCell');
  private readonly closedCell =
    viewChild.required<TemplateRef<RowContext<TradeRow>>>('closedCell');
  private readonly actionsCell =
    viewChild.required<TemplateRef<RowContext<TradeRow>>>('actionsCell');
  private readonly preferences = inject(PreferencesStore);
  private readonly viewportService = inject(ViewportService);

  protected readonly tableId = DASHBOARD_TABLE_ID;
  protected readonly pinned = PINNED_COLUMNS;

  /** Its own density and its own columns, under its own table id.
   *
   *  Same DEFINITIONS as Trades, separate PREFERENCES — spec v18 Decision 6
   *  reverses workspaces v14 Decision 5, which had this panel keep a private
   *  four-column list. Sharing the definitions is what stops the two tables
   *  drifting; sharing the preferences would mean arranging one silently
   *  rearranged the other, and these two are looked at for different reasons.
   */
  protected readonly density = signal<Density>(
    readTableDensity(this.preferences.values(), DASHBOARD_TABLE_ID),
  );

  protected readonly defaultColumns = computed(() =>
    baselineColumns(this.density(), this.viewportService.isPhone()),
  );

  protected readonly visible = signal<string[]>(
    readTableColumns(
      this.preferences.values(),
      DASHBOARD_TABLE_ID,
      readTableDensity(this.preferences.values(), DASHBOARD_TABLE_ID),
      baselineColumns(readTableDensity(this.preferences.values(), DASHBOARD_TABLE_ID), this.viewportService.isPhone()),
      PICKABLE_KEYS,
    ),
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
    const density = readTableDensity(prefs, DASHBOARD_TABLE_ID);
    untracked(() => {
      this.density.set(density);
      this.visible.set(
        readTableColumns(prefs, DASHBOARD_TABLE_ID, density,
                         baselineColumns(density, this.viewportService.isPhone()), PICKABLE_KEYS),
      );
    });
  });

  protected setDensity(next: Density): void {
    if (next === this.density()) return;
    this.density.set(next);
    this.preferences.update((prefs) => writeTableDensity(prefs, DASHBOARD_TABLE_ID, next));
    this.visible.set(
      readTableColumns(this.preferences.values(), DASHBOARD_TABLE_ID, next,
                       baselineColumns(next, this.viewportService.isPhone()), PICKABLE_KEYS),
    );
  }

  protected onReorder(order: string[]): void {
    const merged = reconcileReorder(order, this.visible());
    this.visible.set(merged);
    this.preferences.update((prefs) =>
      writeTableColumns(prefs, DASHBOARD_TABLE_ID, this.density(), merged),
    );
  }

  /** The shared definitions, with this panel's own cells attached. */
  protected readonly columns = computed<ColumnDef<TradeRow>[]>(() => {
    const cells: Record<string, TemplateRef<RowContext<TradeRow>>> = {
      num: this.numCell(),
      ticker: this.tickerCell(),
      pnl_pct: this.pnlCell(),
      r_multiple: this.rMultipleCell(),
      now: this.nowCell(),
      status: this.statusCell(),
      plan: this.planCell(),
      confidence_level: this.confidenceCell(),
      opened_at: this.openedCell(),
      closed_at: this.closedCell(),
      actions: this.actionsCell(),
    };
    return dashboardColumns(this.now)
      .filter((column) => column.key !== 'actions' || this.session.isAdmin())
      .map((column) => (cells[column.key] ? { ...column, cell: cells[column.key] } : column));
  });

  /* -- SR59: the copy ------------------------------------------------- */

  /**
   * The premium chip's reasoning, from `dashboard_fragment.html:81-87`.
   *
   * Assembled here rather than server-side because it is a sentence, and
   * `build_sizing_note` deliberately returns numbers. Null in account-%
   * mode's simple case where the chip's own number already says everything.
   */
  protected readonly premiumExplanation = computed<string | null>(() => {
    const note = this.store.sizingNote();
    if (!note) return null;

    if (note['mode'] === 'account_pct') {
      const pct = note['position_pct'];
      return typeof pct === 'number'
        ? `Account % mode — every trade is sized at ${pct}% of balance, `
          + 'regardless of stop distance.'
        : null;
    }

    const risk = note['risk_amount'];
    const riskPct = note['risk_pct'];
    const maxPct = note['max_position_pct'];
    const maxAbs = note['max_position_value_absolute'];
    if (typeof risk !== 'number' || typeof riskPct !== 'number') return null;

    const currency = this.connection.currency();
    const cap = typeof maxAbs === 'number' && maxAbs > 0
      ? `${maxPct}% of balance or ${amount(maxAbs, currency)} absolute, whichever is tighter`
      : `${maxPct}% of balance`;

    return `Risk % mode — risks ${amount(risk, currency)} (${riskPct}%) if stopped `
      + `out, capped at ${cap}. Varies per trade with stop distance — switch to `
      + '!account sizing account for a fixed premium instead.';
  });


  // v54 Task 28 dropped the unit from both columns on the grounds that the
  // header already names it. That holds for R -- one number per cell, under
  // a header that reads 'R'. It does not hold for P&L: the projected branch
  // packs FOUR figures into one cell (live, its money amount in brackets,
  // then TP and SL), and only three of them are percentages. Reported as
  // unreadable, and it is: '+2.34 (+118.20 USD) → +8.00 - −3.00' gives no
  // clue which of those numbers the header's unit applies to. So the P&L
  // cell signs AND units its percentages (`fmtPct`) while R keeps the bare
  // signed figure (`fmtSigned`).
  protected fmtSigned = signed;
  protected fmtPct = pct;
  protected fmtDate = dateTime;
  protected openedAt = openedAt;

  /** row.id IS the plan id; the '#' column is 3rem wide and the full id is
   *  on the detail page it links to. Same rule trades.ts's own shortId
   *  uses -- kept in sync there rather than shared, since the two files
   *  don't otherwise depend on each other. */
  protected shortId(row: TradeRow): string {
    return row.id.length > 6 ? row.id.slice(-6) : row.id;
  }

  protected readonly partialOpenTitle = partialOpenTitle;

  /** v194 B3: "Leg N of M[ · reason]" for a leg row, null otherwise. */
  protected readonly legLabel = legLabel;
  /** v194 A4: the chips count each realised leg (`dashboard_ledger.leg_records`, `chips_from_legs`). */
  protected readonly legNote = 'On this page win rate and N count each realised leg as its own trade; Analytics counts plans.';
  protected readonly legHelp = (row: TradeRow): string => legExplanation(row, this.legNote);

  /** v194 B7: the main ledger's rows left out of the money figures. */
  protected readonly fxMissing = computed(() => this.store.data()?.fx_missing_count ?? 0);
  protected readonly fxText = fxMissingText;

  /** sb-magnitude's max for the R column. Not an observed max from the
   *  store: sb-positions-table shows one lifecycle tab's rows at a time, and
   *  this same cell template serves every tab -- there is no single "this
   *  table's rows" to measure from here. R is already a normalised unit (the
   *  risk taken, by definition 1R), so a fixed reference scale is the more
   *  honest choice anyway: 3R covers a well-run multi-target scale-out
   *  without every ordinary trade landing near the same width. */
  protected readonly R_MAGNITUDE_MAX = 3;

  protected fmtMoney(value: number | null): string {
    return money(value, this.connection.currency());
  }

  protected readonly tone = figureTone;

  /** See dashboard.helpers.ts's own comments for what each of these means
   *  and why it is null when it is. */
  protected expectedPnlPct = expectedPnlPct;
  protected bankedLegPct = bankedLegPct;
  protected bankedLegAmount = bankedLegAmount;
  protected readonly runnerCellInputs = runnerCellInputs;
  protected expectedSlPct = expectedSlPct;
  protected livePnlPct = livePnlPct;
  protected liveUnrealizedAmount = liveUnrealizedAmount;
  protected expectedR = expectedR;

  /** A position or activity row: show it at once, then push ?trade= so Back
   *  closes it and the link can be shared (spec §3.2). The split pane leaves
   *  the list clickable, so a further row replaces that entry: × still goes
   *  back to the list. The ticker cell's anchor goes to the full page. */
  protected openTrade(row: TradeRow): void {
    const replaceUrl = this.tradeParam() !== null;
    if (!replaceUrl) this.coldOpen = false;
    this.pendingId = row.id;
    this.show(row);
    void this.router
      .navigate([], { relativeTo: this.route, queryParams: { [TRADE_PARAM]: row.id }, queryParamsHandling: 'merge', replaceUrl })
      .finally(() => { this.pendingId = null; });
  }

  private show(row: TradeRow): void {
    this.opened.set(row);
    this.selection.select(this.rowKey(row));
  }

  /** A page-made clear: the split host reports no close for it. */
  private clearTrade(): void {
    this.selection.clear();
    this.opened.set(null);
  }

  /** Activity events derive from `recent`'s rows, so the row is there; the
   *  full page is the fallback if a refresh dropped it in between. */
  protected openActivity(event: ActivityEvent): void {
    const row = findTrade(this.recent.rows(), event.tradeId);
    if (row) this.openTrade(row);
    else void this.router.navigate(['/trades', event.tradeId]);
  }

  /** The drawer closed itself (×, Escape, backdrop) or an action finished.
   *  After Back the parameter is already gone: nothing to undo. */
  protected closeTrade(): void {
    const cold = this.coldOpen;
    this.clearTrade();
    this.coldOpen = false;
    if (this.tradeParam() === null) return;
    if (!cold) {
      this.location.back();
      return;
    }
    void this.router.navigate([], {
      relativeTo: this.route, queryParams: { [TRADE_PARAM]: null }, queryParamsHandling: 'merge', replaceUrl: true,
    });
  }

  /** A close or cancel from the drawer changed the trade: refresh what shows
   *  it and close the now-stale summary. */
  protected onTradeAction(): void {
    this.store.load();
    this.recent.load();
    this.closeTrade();
  }

  /** URL → drawer. Back (no id) closes; a new id from a link opens the row
   *  once the activity rows have answered, or redirects with replaceUrl.
   *  The URL is compared with the opened row, not the shown one: stepping
   *  leaves it alone, and a keyboard selection has no ?trade= at all. */
  private syncTrade(id: string | null, settled: boolean): void {
    if (id === null) {
      if (this.pendingId === null && this.opened() !== null) this.clearTrade();
      return;
    }
    if (this.opened()?.id === id || !settled) return;
    const row = findTrade(this.recent.rows(), id);
    if (row === null) {
      void this.router.navigate(['/trades', id], { replaceUrl: true });
      return;
    }
    this.coldOpen = true;
    this.show(row);
  }
}
