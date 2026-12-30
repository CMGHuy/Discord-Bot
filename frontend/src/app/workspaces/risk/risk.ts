import {
  ChangeDetectionStrategy,
  Component,
  TemplateRef,
  computed,
  inject,
  signal,
  viewChild,
} from '@angular/core';

import { IfAdminDirective } from '../../auth/if-admin.directive';
import { ExtBrake, RiskAvailability, RiskPosition, SectorHeat } from '../../api/models';
import { ConnectionStore } from '../../stores/connection.store';
import { PreferencesStore } from '../../stores/preferences.store';
import { RiskStore } from '../../stores/risk.store';
import { asyncInputs, Async } from '../../ui/async';
import { Button } from '../../ui/button';
import { ConfirmDialog } from '../../ui/confirm-dialog';
import { DataTable } from '../../ui/data-table/data-table';
import { Icon } from '../../ui/icon';
import { createClientPage } from '../../ui/data-table/client-page';
import { ColumnDef, DetailLink, EmptyState, RowContext, SortSpec } from '../../ui/data-table/data-table.types';
import { Flash } from '../../ui/flash';
import { ABSENT, MINUS, amount, dateTime, money, num, riskPct, share, shareCount, signed, text } from '../../ui/format';
import { Hint } from '../../ui/hint';
import { IncompleteNote } from '../../ui/incomplete-note';
import { lowerBoundLabel } from '../../ui/lower-bound';
import { MarketRefresh } from '../../ui/market-refresh';
import { MarketValue } from '../../ui/market-value';
import { Panel } from '../../ui/layout';
import { Matrix } from '../../ui/matrix';
import { RowLink } from '../../ui/row-link';
import { PERFORMANCE_CAVEAT, StatTile, StatTone } from '../../ui/stat-tile';
import { StatStrip } from '../../ui/stat-strip';
import { tablePerPage } from '../../ui/table-per-page';
import { Page } from '../../ui/page';
import { PnlBasis } from '../../ui/pnl-basis';
import { riskUnits } from '../../ui/risk-units';

/** v194 B4/B5: what the Exposure table's figures are, shown as the panel's
 *  hint. Copy rules (index Global Constraints): paper, no recommendation. */
export const EXPOSURE_HINT =
  "Shares are the paper book's size, computed unrounded under the 2% dollar-risk cap; " +
  "a broker may fill whole shares or another fraction. Risk % is each position's risk " +
  'to its stop as a share of the account balance; a figure under 0.01% shows as "<0.01%", ' +
  'its exact value in the hint beside it.';

export const UNROUNDED_TOTALS_NOTE =
  'Totals add the unrounded values, so they can differ from the sum of the rounded rows.';

/** True when the rows, each rounded to `decimals`, add up to the rounded
 *  total of the unrounded values: the footer visibly reconciles. Integer
 *  units of the last decimal, so float noise cannot flip it. */
export function reconciles(values: readonly (number | null | undefined)[], decimals: number): boolean {
  const factor = 10 ** decimals;
  // Use the same en-US rounding as the displayed share/risk formatters;
  // Math.round(value * factor) disagrees at decimal midpoints such as 1.005.
  const units = (value: number): number =>
    Math.sign(value) * Math.round(Number(num(Math.abs(value), decimals).replaceAll(',', '')) * factor);
  const roundedRows = values.reduce<number>((sum, value) => sum + units(value ?? 0), 0);
  const total = values.reduce<number>((sum, value) => sum + (value ?? 0), 0);
  return roundedRows === units(total);
}

/** The Exposure panel's hint for the rows on screen: the base text, plus the
 *  unrounded-totals note only when shares or Risk % visibly fail to add up. */
export function exposureHint(rows: readonly RiskPosition[]): string {
  const ok = reconciles(rows.map((row) => row.shares), 2) && reconciles(rows.map((row) => row.risk_pct), 2);
  return ok ? EXPOSURE_HINT : `${EXPOSURE_HINT} ${UNROUNDED_TOTALS_NOTE}`;
}

/** The exact value behind a "<0.01%" cell; null when the cell already shows it. */
export function exactRiskText(value: number | null | undefined): string | null {
  if (value === null || value === undefined || value === 0 || Math.abs(value) >= 0.01) return null;
  const sign = value < 0 ? MINUS : '';
  return `Exact risk: ${sign}${Math.abs(value)}% of the account balance.`;
}

export function knownRiskTotal(rows: RiskPosition[]): number | null {
  return rows.some((row) => row.risk_pct === null)
    ? null : rows.reduce((sum, row) => sum + row.risk_pct!, 0);
}

/** v194 B6: the Sector heat panel's warning, or null when every open
 *  position has sector data. M is never below N: the positions table and
 *  the collector read the book separately. */
export function unmappedNote(unmapped: number, open: number): string | null {
  if (unmapped <= 0) return null;
  const total = Math.max(open, unmapped);
  return `Sector concentration cannot be assessed: no sector data for ${unmapped} of ${total} open position${total === 1 ? '' : 's'}.`;
}


/* v194 B8 -- Risk and Analytics both show a Sharpe and a max drawdown over
 * different populations. Each label names its basis, so the two never read
 * as one quantity, and the definition sits in the tile's hint. */
export const RISK_SHARPE_LABEL = 'Sharpe · per-trade R, all closed';
export const RISK_DRAWDOWN_LABEL = 'Max drawdown · cumulative R, all closed';
export const RISK_SHARPE_ABOUT =
  'Mean R ÷ standard deviation of R over every closed main-ledger trade, all time. '
  + 'Not annualised: trades have no fixed cadence. Analytics shows an annualised Sharpe '
  + 'for its selected range instead. N is the closed-trade count. ' + PERFORMANCE_CAVEAT;
export const RISK_DRAWDOWN_ABOUT =
  'Largest peak-to-trough fall of cumulative R over every closed main-ledger trade, all time. '
  + 'The amount under it is the largest fall of cumulative realised P&L, oldest close first, '
  + "converted to the account currency at each exit day's FX rate. Analytics shows the fall "
  + 'within its selected range instead. N is the closed-trade count. ' + PERFORMANCE_CAVEAT;

/** The tile's visible note when the money drawdown left trades out for want
 *  of an FX rate; nothing when none were (a missing rate is never read as 1). */
export function drawdownFxNote(missing: number): string | undefined {
  if (!(missing > 0)) return undefined;
  return `${missing} closed trade${missing === 1 ? '' : 's'} without an FX rate for the exit day left out of the amount.`;
}

const ABSENT_CLOCK = '—';
const DATE_ONLY = /^\d{4}-\d{2}-\d{2}$/;
const DAY_FMT = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' });
const HHMM_FMT = new Intl.DateTimeFormat('en-US', { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });

/** A bar date ("2026-10-28") as "Oct 28"; UTC, so a date never shifts a day. */
function dayLabel(date: string): string {
  const at = new Date(`${date.slice(0, 10)}T00:00:00Z`);
  return Number.isNaN(at.getTime()) ? ABSENT_CLOCK : DAY_FMT.format(at);
}

/** Sorted, comma-joined symbols; null when there are none. */
function symbolList(symbols: readonly string[]): string | null {
  return symbols.length ? [...symbols].sort().join(', ') : null;
}

/** One Risk metric tile, pre-formatted -- `StatTile` never formats. */
interface MetricTile {
  label: string;
  value: string;
  sample: number;
  about?: string;
  secondary?: string | null;
  hint?: string;
}

/** v195 §5.2: the About hints of the four KPI tiles. New explanation lives in
 *  a hint, never a `title`. */
export const RISK_KPI_ABOUT = {
  openRisk:
    'What the open positions lose together if every stop fills, in money and as a share of the '
    + 'account. The cap beneath is the most open risk the bot allows before it blocks new entries.',
  headroom:
    'How much more risk the bot may take on before new entries are blocked: the cap less the open '
    + 'risk, in money and as a share of the account. Below zero, the book is over the cap.',
  topSector:
    'The sector carrying the most open risk, with that risk in money and as a share of the account. '
    + 'Sector heat below lists every sector.',
  maxCluster:
    'The largest group of open positions whose daily returns move together. They tend to lose '
    + 'together, so their risk adds up. Correlated clusters below lists every group.',
} as const;

/** The sector with the most heat; unknown heat never wins. First on a tie,
 *  which is the server's order. */
export function topSectorOf(rows: readonly SectorHeat[]): SectorHeat | null {
  let top: SectorHeat | null = null;
  for (const row of rows) {
    if (row.heat_pct === null) continue;
    if (top === null || row.heat_pct > (top.heat_pct as number)) top = row;
  }
  return top;
}

/** The cluster with the most tickers; first on a tie. */
export function largestCluster<T extends { tickers: readonly string[] }>(clusters: readonly T[]): T | null {
  let best: T | null = null;
  for (const cluster of clusters) {
    if (best === null || cluster.tickers.length > best.tickers.length) best = cluster;
  }
  return best;
}

/** v267: the issuer's heat line; a missing figure prints as a dash, never 0. */
export function issueHeatNote(issue: number | null | undefined, resting: number | null | undefined): string {
  if (issue === null || issue === undefined) {
    return resting === null || resting === undefined ? ABSENT : `${ABSENT} · ${riskPct(resting)} from resting plans`;
  }
  return `${riskPct(issue)} · ${riskPct(resting ?? null)} of it from resting plans`;
}

export function brakeStateText(b: ExtBrake | null): string {
  if (b === null || b.on === null) return 'Unavailable';
  return b.on ? 'BRAKE ENGAGED' : 'Clear';
}

export function extEntriesNote(b: ExtBrake | null): string {
  if (b === null) return 'Extended-hours entry state is unavailable from this server.';
  if (b.entries !== 'on') return 'Extended-hours entries are off by setting (EXT_ENTRIES): new plans are regular hours only.';
  if (b.on === null) return 'The brake state is unavailable; the bot treats it as engaged, so new plans are regular hours only.';
  if (b.on) return 'The brake stopped extended-hours entries: new plans are regular hours only. Plans already resting keep the order line they were issued with.';
  return 'New plans may rest in every live session (23h). Open stops rest 23h either way.';
}

export function brakeDetailText(b: ExtBrake | null): string | null {
  if (b === null) return null;
  const streak = b.streak ?? 0;
  const run = `${streak} outside-regular stop-out${streak === 1 ? '' : 's'} in a row`;
  if (b.on === true) {
    return [b.at ? `Tripped ${dateTime(b.at)}` : null, b.streak !== null ? run : null,
      b.reason ? `Reason: ${b.reason}` : null].filter(Boolean).join(' · ') || null;
  }
  return b.on === false && streak > 0 ? `${run} so far` : null;
}

/**
 * Risk — exposure, heat against `PORTFOLIO_HEAT_CAP_PCT`, and the killswitch.
 *
 * Spec v14 Decision 7 keeps this as its own destination because it owns an
 * operational control rather than a readout. That control is the whole reason
 * the workspace exists, so it sits at the top, above the numbers that justify
 * pulling it.
 *
 * **Two risk figures, never one (v189 B4).** "Heat (enforced)" is
 * `heat.open_pct`, the sum of the `trade_risk_pct` rows below and the figure the
 * scanner gates on; the gauge and the budget read it. "Risk of loss (to stop)"
 * is what fills at the current working stops would still lose below entry,
 * floored at 0 per position, so a de-risked runner counts 0. It is shown beside
 * heat, never as headroom against the cap.
 *
 * The engaged state is *also* rendered by the shell, and deliberately so: it
 * changes what the bot does regardless of which workspace is open, so it
 * cannot be a fact you have to navigate here to learn. The shell holds one
 * boolean of its own for that; this is not a second copy of the workspace's
 * state.
 *
 * Three panels below the fold -- sector heat, correlated clusters, the
 * drawdown throttle -- carry over from the Jinja page. The specs are silent on
 * all three, and silence is not a decision to drop them. Scan health and the
 * data source moved to System → Providers (v195 §5.1).
 *
 * **On `sb-page` (v195 Phase 4, §5.2).** The route title is the page's one
 * `h1`. The killswitch button is the header's action, the only solid
 * `danger` control in the app; the stale notice and a failed toggle's error
 * sit beside it. The KPI strip holds the four figures acted on (open risk
 * and cap headroom in money and % of account, top sector, max cluster),
 * Portfolio heat is the primary panel, and everything else is secondary,
 * each panel its own slot element.
 */
@Component({
  selector: 'sb-risk',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    Async, Button, ConfirmDialog, DataTable, Flash, Hint, IncompleteNote, Matrix, MarketRefresh, MarketValue,
    Page, Panel, PnlBasis, RowLink, StatStrip, StatTile, IfAdminDirective, Icon,
  ],
  // v54 D1: exposure-by-position is a table and the rest of this workspace
  // (heat, sectors, clusters) is the same operational reading
  // that table's numbers roll up into -- tight rows, more per screen -- so
  // it defaults to the instrument register. On the host (a static class, not
  // a template wrapper) because :host is the ancestor the register's three
  // variables need to reach.
  host: { class: 'register-instrument' },
  // Provided on the component: created on entry, destroyed on exit, so the
  // workspace cannot hold stale exposure while you are looking at another.
  template: `
    <sb-page>
      <div page-actions class="page-actions">
        @if (store.error(); as message) {
          <!-- The killswitch panel stays outside every sb-async and has no
               error surface of its own: this is the only place its staleness
               shows. It duplicates Portfolio heat's own stale display on a
               first-load failure, an acceptable trade for not losing the
               killswitch's. -->
          <span class="refetch-failed" role="status"><sb-icon class="glyph" name="risk" title="" />{{ message }}</span>
        }
        @if (store.data()?.market_meta) {
          <div class="clocks" role="group" aria-label="Risk data clocks">
            <sb-market-value kind="snapshot" [asOf]="null" [computedAt]="store.computedAt()"
              [staleInputs]="store.bars()?.stale_inputs ?? false" [refreshing]="store.meta()?.refreshing ?? false"
              [error]="store.meta()?.error ?? null">Risk snapshot</sb-market-value>
            <span class="clock" data-clock="fx">FX rates as of {{ fxClock() }}</span>
            <span class="clock" data-clock="bars" [class.stale]="store.bars()?.stale_inputs">daily bars through {{ barsClock() }} close</span>
            @if (barsSpread(); as spread) { <sb-hint [text]="spread" label="Daily bars per symbol" /> }
            @if (missingBars(); as list) { <span class="clock stale" data-clock="missing-bars">no daily bars: {{ list }}</span> }
            @if (missingFx(); as list) { <span class="clock stale" data-clock="missing-fx">no FX rate: {{ list }}</span> }
            <sb-incomplete-note [missing]="store.missingCount()" />
            <sb-market-refresh [symbols]="store.positionTickers()" [snapshots]="riskKey" />
          </div>
        }
        <!-- Both directions go through the dialog. Releasing is as
             consequential as engaging -- it puts money back at risk -- and a
             one-click release beside a guarded engage is an invitation to
             undo a deliberate stop by accident. -->
        <div *sbIfAdmin class="kill-actions">
          @if (store.killswitchOn() !== true) {
            <button sb-button data-action="killswitch" variant="danger" type="button" class="sb-hit"
              [loading]="store.toggling()" [disabled]="store.toggling()" (click)="ask(true)">
              Engage killswitch
            </button>
          }
          @if (store.killswitchOn() !== false) {
            <button sb-button data-action="killswitch" variant="secondary" type="button" class="sb-hit"
              [loading]="store.toggling()" [disabled]="store.toggling()" (click)="ask(false)">
              Release killswitch
            </button>
          }
        </div>
        @if (store.commandError(); as message) {
          <!-- Held until the next attempt rather than auto-dismissed: the user
               asked for a state change that did not happen, and it is
               reported beside the button that asked. -->
          <p class="command-error" role="alert">
            {{ message }}
            <button sb-button variant="ghost" type="button" (click)="store.dismissCommandError()">
              Dismiss
            </button>
          </p>
        }
      </div>

      <!-- v195 §5.2: the four figures acted on. Risk carries money and % of
           account together (riskUnits); the money half is blank, never
           guessed, until the balance read lands. -->
      <sb-stat-strip page-kpis class="kpis" [cols]="4" [colsMd]="2">
        <sb-stat-tile label="Open risk" [value]="openRiskText()" [secondary]="capText()"
                      [about]="kpiAbout.openRisk" />
        <sb-stat-tile label="Cap headroom" [value]="headroomText()" [tone]="headroomTone()"
                      [about]="kpiAbout.headroom" />
        <sb-stat-tile label="Top sector" [value]="topSector()?.sector ?? null" [secondary]="topSectorText()"
                      [hint]="unmappedHint()" [about]="kpiAbout.topSector" />
        <sb-stat-tile label="Max cluster" [value]="maxClusterText()" [secondary]="maxClusterTickers()"
                      [about]="kpiAbout.maxCluster" />
      </sb-stat-strip>

    <!-- Portfolio heat, the primary panel. Its sb-async owns the first-load
         skeleton, the error, the stale marker and the "No open risk" empty
         state for the four breakdown panels below too: they are hidden
         (breakdownDisplay) whenever this one is not showing content. The
         killswitch panel stays outside it deliberately: it is an operational
         control that must stay usable at zero open risk (an operator may want
         to engage it exactly when flat, to stop the bot opening anything
         new). It already degrades gracefully via the store's own null-safe
         defaults while the first fetch is in flight. -->
    <sb-async
      page-primary
      class="heat-async"
      [loading]="async().loading"
      [error]="async().error"
      [empty]="async().empty"
      [refreshing]="async().refreshing" [stale]="async().stale" [asOf]="async().asOf"
      emptyReason="measured-zero"
      emptyTitle="No open risk"
      emptyWhen="Heat appears here once an entry fills."
      emptyHint="No position is currently exposed."
      shape="panel" [size]="{ rows: 6 }"
      [announce]="announce()"
      (retry)="store.load()"
    >
    <sb-panel heading="Portfolio heat">
      <sb-market-value kind="snapshot" [asOf]="null" [computedAt]="store.computedAt()"
          [staleInputs]="store.bars()?.stale_inputs ?? false" [refreshing]="store.meta()?.refreshing ?? false"
          [error]="store.meta()?.error ?? null" />
      @if (domainProblem('heat', 'Heat'); as problem) {
        <p role="status" class="section-help">{{ problem }}</p>
      }
      <div class="heat">
        <span class="heat-label">Heat (enforced)</span>
        <span class="heat-figure num" [class]="heatClass()">
          {{ fmtRisk(store.openHeatPct()) }}
        </span>
        @if (exactRisk(store.openHeatPct()); as exact) {
          <sb-hint [text]="exact" label="Exact portfolio heat" />
        }
        <span class="heat-cap num">of {{ fmtRisk(store.heatCapPct()) }} cap</span>
      </div>

      <!-- An explicit null check, not a truthiness one: zero heat is a real
           state and an empty track is how it should look. Binding the
           fraction with "as" would hide the meter exactly when nothing is
           at risk. -->
      @if (store.heatMeterFraction() !== null) {
        <div
          class="track"
          role="meter"
          aria-label="Portfolio heat against the cap"
          [attr.aria-valuenow]="store.heatUtilisationPct()"
          aria-valuemin="0"
          aria-valuemax="100"
        >
          <!-- Only the WIDTH is clamped. The percentage beside it is not:
               130% of the cap is exactly the state worth seeing, and a bar
               that overflowed its track would just look broken. -->
          <span
            class="fill"
            [class]="heatClass()"
            [style.width.%]="(store.heatMeterFraction() ?? 0) * 100"
          ></span>
        </div>
      }

      <p class="heat-note" [class.warn]="store.heatNearCap()">
        @if (store.heatNearCap()) {<sb-icon class="glyph" name="risk" title="" />}{{ heatNote() }}
      </p>
      <!-- v183: display only. Heat above stays on stop risk; this is what the
           open shorts would lose on a gap the size of each ticker's p99 up-gap. -->
      <p class="gap-risk" data-testid="gap-risk">
        <span class="gap-risk-label">Short gap risk</span>
        <span class="num">{{ gapRiskNote() }}</span>
      </p>
      <!-- v189 B4: display only. Never a meter: the scanner gates on heat above. -->
      <p class="gap-risk" data-testid="risk-of-loss">
        <span class="gap-risk-label">Risk of loss (to stop)</span>
        <span class="num">{{ riskOfLossNote() }}</span>
      </p>
      <p class="section-help" data-testid="stop-fill-hint">
        Heat and risk of loss both assume a fill at the stop; a gap through it loses more.
      </p>

      @if (domainProblem('throttle', 'Throttle'); as problem) {
        <p role="status" class="section-help">{{ problem }}</p>
      }
      <div class="states">
        @if (store.paused()) {
          <span class="state warn"><sb-icon class="glyph" name="risk" title="" />Scanning paused</span>
        }
        <!-- SR62. risk.html:125-129. -->
        <p class="section-help">
          Derived from the account's own equity curve: the deeper the current
          drawdown, the smaller every new position, so a losing run compounds
          down instead of up.
        </p>
        @if (store.throttled()) {
          <!-- The drawdown throttle sizes new positions down without
               stopping them. It is not the killswitch and must not read as
               one. -->
          <span class="state warn">
            <sb-icon class="glyph" name="risk" title="" />Drawdown throttle at ×{{ fmt(store.throttleMultiplier()) }}
          </span>
        }
        @if (store.paused() === false && store.throttled() === false && !domainProblem('throttle', 'Throttle')) {
          <span class="state">Sizing unthrottled</span>
        }
      </div>

      <!-- The gauge IS heat utilisation, nothing else (spec D36) -- same
           unclamped store value the figure/bar above already show, read
           here instead of composed into a new score. The risk budget beside
           it breaks that one number into cap/used/remaining so "how much
           room is left" doesn't need mental subtraction. -->
      <div class="gauge-budget">
        @if (riskBudget(); as budget) {
          <div class="risk-budget">
            <!-- riskPct, like the heat figure above (v194 B5): two places,
                 and "<0.01%" for a used budget too small to print -- 1 place
                 once rounded 0.03% used to a flat "0.0%". -->
            <div><span class="label">Cap</span><span class="num">{{ fmtRisk(budget.cap) }}
              @if (exactRisk(budget.cap); as exact) { <sb-hint [text]="exact" label="Exact budget cap" /> }
            </span></div>
            <div><span class="label">Used</span><span class="num">{{ fmtRisk(budget.used) }}
              @if (exactRisk(budget.used); as exact) { <sb-hint [text]="exact" label="Exact budget used" /> }
            </span></div>
            <div><span class="label">Remaining</span><span class="num remaining">{{ fmtRisk(budget.remaining) }}
              @if (exactRisk(budget.remaining); as exact) { <sb-hint [text]="exact" label="Exact budget remaining" /> }
            </span></div>
            @if (budget.over) {
              <p class="budget-note warn">
                <sb-icon class="glyph" name="risk" title="" />Usage is over the cap — remaining shown as 0.
              </p>
            }
          </div>
        }
      </div>
    </sb-panel>
    </sb-async>

    <!-- killswitch ------------------------------------------------------ -->

    <sb-panel page-secondary heading="Killswitch">
      <div class="kill">
        <div class="kill-state">
          <span class="kill-value" [class.engaged]="store.killswitchOn() === true" role="status">
            {{ store.killswitchOn() === null ? 'Unavailable' : store.killswitchOn() ? 'ENGAGED' : 'Clear' }}
          </span>
          <p class="kill-explain">
            @if (store.killswitchOn() === null) {
              Current killswitch state is unavailable.<ng-container *sbIfAdmin> Choose an explicit action if needed.</ng-container>
            } @else if (store.killswitchOn() === true) {
              The bot is not opening new positions. Open trades are still
              monitored and can still close.
            } @else {
              This killswitch is clear. Other risk controls may still prevent new positions.
            }
          </p>
          @if (killswitchDetail(); as detail) {
            <p class="kill-detail">{{ detail }}</p>
          }
          <p *sbIfAdmin class="kill-where">The control is at the top of this page.</p>
        </div>

      </div>
    </sb-panel>

    <!-- v267 spec § 3: the heat the issuer enforces, resting plans included,
         and the extended-hours brake. Outside the heat sb-async on purpose:
         with no open position resting plans can be all the heat there is.
         Its own sb-async, [empty] false: loading and a failed first load must
         not read as "unavailable from this server". -->
    <sb-async
      page-secondary
      class="resting-async"
      [loading]="async().loading"
      [error]="async().error"
      [empty]="false"
      [refreshing]="async().refreshing" [stale]="async().stale" [asOf]="async().asOf"
      emptyReason="measured-zero"
      emptyTitle="No open risk"
      emptyWhen="Resting orders appear here once a plan is posted."
      shape="panel" [size]="{ rows: 4 }"
      (retry)="store.load()"
    >
    <sb-panel heading="Resting orders">
      <p class="gap-risk" data-testid="issue-heat">
        <span class="gap-risk-label">Heat at issue (open + resting plans)</span>
        <span class="num">{{ issueNote() }}</span>
      </p>
      @if (issueOverCap()) {
        <p class="heat-note warn issue-over"><sb-icon class="glyph" name="risk" title="" />At or over the cap: new plans are rejected until heat falls.</p>
      }
      <div class="kill">
        <div class="kill-state">
          <span class="kill-value" data-testid="ext-brake-state" role="status" [class.warn]="store.extBrake()?.on === true">
            @if (store.extBrake()?.on === true) {<sb-icon class="glyph" name="risk" title="" />}{{ brakeState() }}
          </span>
          <p class="kill-explain">{{ entriesNote() }}</p>
          @if (brakeDetail(); as detail) { <p class="kill-detail">{{ detail }}</p> }
        </div>
        @if (store.extBrake()?.on === true) {
          <div *sbIfAdmin class="kill-actions">
            <button sb-button data-action="ext-brake" variant="secondary" type="button" class="sb-hit"
              [loading]="store.clearingBrake()" [disabled]="store.clearingBrake()" (click)="askingBrake.set(true)">
              Clear brake
            </button>
          </div>
        }
      </div>
      @if (store.brakeError(); as message) {
        <p class="command-error" role="alert">
          {{ message }}
          <button sb-button variant="ghost" type="button" (click)="store.dismissBrakeError()">Dismiss</button>
        </p>
      }
    </sb-panel>
    </sb-async>

    <!-- institutional risk metrics (v85 D37) ------------------------------
         Six sb-stat-tiles over R8-01's computations, each carrying the
         sample it was actually computed from -- distributional metrics
         (VaR, ES, vol, beta) share one N off the daily-return series;
         Sharpe and max drawdown carry the closed-trade count instead, which
         is why the two families' N routinely differ.
         Its own sb-async, [empty] hardcoded false, deliberately NOT the one
         wrapping heat/exposure/correlation below: these six are computed
         from the daily-return/closed-trade series, not from currently open
         positions, so "zero open positions right now" is not a reason to
         hide a trader's own historical risk profile. It used to share the
         position-count-gated async below, which meant every one of these
         tiles disappeared the moment the book went flat -- reported back as
         "Risk metrics shows nothing". -->
    <sb-async
      page-secondary
      class="metrics-async"
      [loading]="async().loading"
      [error]="async().error"
      [empty]="false"
      emptyReason="measured-zero"
      emptyTitle="No open risk"
      emptyWhen="Figures appear here once an entry fills."
      shape="tiles" [size]="{ n: 5 }"
    >
    <sb-panel heading="Risk metrics">
      <div class="metrics">
        <!-- v204: this panel's age is the risk snapshot's (computed_at); the bar date is the header's "daily bars through" clock. -->
        <sb-market-value kind="snapshot" [asOf]="null" [computedAt]="store.computedAt()"
          [staleInputs]="store.bars()?.stale_inputs ?? false" [refreshing]="store.meta()?.refreshing ?? false"
          [error]="store.meta()?.error ?? null" />
        <!-- v186 D3: one strip, tiles split by hairlines; no cols, so the
             strip's default auto-fit at 140px keeps today's column count. -->
        <p class="section-help">Quote returns; entry notionals valued in account currency; historical FX returns excluded</p>
        <p class="section-help">Money drawdown: <sb-pnl-basis /></p>
        @for (key of metricDomains; track key) {
          @if (store.availability()?.[key]) {
            @if (domainProblem(key, metricDomainLabels[key]); as problem) {
              <p class="section-help" role="status">{{ problem }}</p>
            }
          }
        }
        @if (rCoverage(); as coverage) { <p class="section-help" role="status">{{ coverage }}</p> }
        @if (moneyDateCoverage(); as coverage) { <p class="section-help" role="status">{{ coverage }}</p> }
        <sb-stat-strip class="metric-grid">
          @for (tile of metricTiles(); track tile.label) {
            <sb-stat-tile [label]="tile.label" [value]="tile.value" [sample]="tile.sample"
              [about]="tile.about" [secondary]="tile.secondary ?? null" [hint]="tile.hint" />
          }
        </sb-stat-strip>
      </div>
    </sb-panel>
    </sb-async>

    <!-- exposure -------------------------------------------------------- -->

    <sb-panel page-secondary class="exposure" [style.display]="breakdownDisplay()" heading="Exposure by position" [flush]="true" [description]="exposureAbout()">
      @if (positionsKnown()) {
      <sb-data-table
        [rows]="exposurePage.visible()"
        [columns]="columns()"
        [visible]="visible"
        [rowKey]="rowKey"
        [rowMotion]="true"
        [sort]="sort()"
        [pagination]="exposurePage.pageSpec()"
        [showPerPage]="true"
        [fillPage]="false"
        [emptyState]="emptyState"
        phoneTap="drawer"
        [detailLink]="tradeLink"
        (sortChange)="setSort($event)"
        (pageChange)="exposurePage.setPage($event)"
        (perPageChange)="onPerPage($event)"
      />
      } @else {
        <p role="status" class="section-help">Positions: unavailable</p>
      }
    </sb-panel>

    <sb-panel page-secondary [style.display]="breakdownDisplay()" heading="Sector heat" [problem]="sectorProblem()">
      @if (store.availability()?.sector_heat?.state === 'partial') {
        @if (unmappedProblem(); as problem) { <p class="section-help" role="status">{{ problem }}</p> }
      }
      @if (store.sectorHeat().length) {
        <dl class="sectors">
          @for (row of store.sectorHeat(); track row.sector) {
            <div>
              <dt>{{ fmtText(row.sector) }}</dt>
              <dd class="num"><span>{{ fmtRisk(row.heat_pct) }}</span>
                @if (exactRisk(row.heat_pct); as exact) {
                  <sb-hint [text]="exact" [label]="'Exact sector heat for ' + row.sector" />
                }
              </dd>
            </div>
          }
        </dl>
      } @else if (!sectorProblem()) {
        <!-- A true zero only: with unmapped positions an empty list means
             no sector data, and the panel's problem line says so. -->
        <p class="none">No sector exposure.</p>
      }
    </sb-panel>

    <!-- correlation (v85 D38) -- the matrix is new; the existing cluster
         list is untouched and sits beside it, because the clusters are
         what actually throttle position size and still deserve a plain,
         readable list of their own. -->
    <sb-panel page-secondary [style.display]="breakdownDisplay()" heading="Underlying-asset correlation">
      <!-- v204: this panel's age is the risk snapshot's (computed_at); the bar date is the header's "daily bars through" clock. -->
      <sb-market-value kind="snapshot" [asOf]="null" [computedAt]="store.computedAt()"
          [staleInputs]="store.bars()?.stale_inputs ?? false" [refreshing]="store.meta()?.refreshing ?? false"
          [error]="store.meta()?.error ?? null" />
      @if (store.lowerBound().has('correlation')) { <sb-incomplete-note [missing]="store.missingCount()" /> }
      <p class="section-help">
        Pairwise correlation of daily quote returns across open positions.
        Pairs outlined together sit in the same cluster listed beside it.
      </p>
      @if (store.correlation(); as corr) {
        @if (corr.labels.length && corr.values) {
          <sb-matrix
            [labels]="corr.labels"
            [values]="corr.values"
            [clusters]="clusterTickerLists()"
          />
        } @else if (positionsKnown() && !store.correlationNote() && store.availability()?.distribution_metrics?.state !== 'unavailable') {
          <p class="none">Not enough open positions to correlate.</p>
        } @else {
          <p class="section-help" role="status">Correlation {{ store.correlationNote() ?? 'data unavailable.' }}</p>
        }
      } @else {
        <p class="section-help" role="status">Correlation {{ store.correlationNote() ?? 'data unavailable.' }}</p>
      }
    </sb-panel>

    <sb-panel page-secondary [style.display]="breakdownDisplay()" heading="Correlated clusters">
      @if (store.lowerBound().has('clusters')) { <sb-incomplete-note [missing]="store.missingCount()" /> }
      <!-- SR62. risk.html:97-100. The panel listed the clusters without
           ever saying why they matter. -->
      <p class="section-help">
        Positions in one cluster tend to lose together, so their combined
        risk is larger than the per-trade numbers suggest.
      </p>
      @if (domainProblem('clusters', 'Clusters'); as problem) {
        <p class="section-help" role="status">{{ problem }}</p>
      }
      @if (store.clusters(); as clusters) {
        @if (clusters.length) {
          <!-- Correlated positions are one bet wearing several tickers:
               the heat figure above counts them separately, and this is
               the panel that says so. -->
          <ul class="clusters">
            @for (cluster of clusters; track cluster.index) {
              <li>
                <span class="cluster-index">{{ cluster.index }}</span>
                <span class="cluster-tickers num">{{ cluster.tickers.join(' · ') }}</span>
              </li>
            }
          </ul>
        } @else if (!domainProblem('clusters', 'Clusters')) {
          <p class="none">No correlated clusters among open positions.</p>
        }
      }
    </sb-panel>

    <sb-confirm-dialog
      [open]="asking()"
      [title]="dialogTitle()"
      [requireHold]="true"
      [consequence]="dialogConsequence()"
      [confirmLabel]="dialogConfirm()"
      [working]="store.toggling()"
      dangerVariant="danger"
      (confirmed)="confirm()"
      (cancelled)="asking.set(false)"
    />
    <sb-confirm-dialog
      [open]="askingBrake()"
      title="Clear the extended-hours brake"
      [requireHold]="true"
      [consequence]="brakeConsequence"
      confirmLabel="Clear brake"
      [working]="store.clearingBrake()"
      dangerVariant="danger"
      (confirmed)="confirmBrake()"
      (cancelled)="askingBrake.set(false)"
    />
    </sb-page>

    <!-- cells ----------------------------------------------------------- -->

    <ng-template #tickerCell let-row>
      <sb-row-link [link]="['/trades', row.trade_id]">{{ row.ticker }}</sb-row-link>
    </ng-template>

    <ng-template #riskCell let-row>
      <!-- Plain, not red. This is risk budget, not a loss -- painting it red
           would claim money that has not been lost. v194 B5: a tiny risk
           reads "<0.01%" with its exact value in a hint; the row drawer
           renders this same template, hint included. -->
      <span class="num" [sbFlash]="row.risk_pct">{{ fmtRisk(row.risk_pct) }}</span>
      @if (exactRisk(row.risk_pct); as exact) {
        <sb-hint [text]="exact" [label]="'Exact risk for ' + row.ticker" />
      }
    </ng-template>
  `,
  styleUrl: './risk.component.scss',
})
export class Risk {
  protected readonly store = inject(RiskStore);
  private readonly preferences = inject(PreferencesStore);
  private readonly connection = inject(ConnectionStore);

  static readonly TABLE_ID = 'risk-exposure';

  protected readonly riskKey = ['risk'];

  protected readonly fxClock = computed(() => {
    const asOf = this.store.fx()?.as_of;
    if (!asOf) return ABSENT_CLOCK;
    if (DATE_ONLY.test(asOf)) return dayLabel(asOf);
    const at = new Date(asOf);
    return Number.isNaN(at.getTime()) ? ABSENT_CLOCK : HHMM_FMT.format(at);
  });
  protected readonly barsClock = computed(() => {
    const oldest = this.store.bars()?.oldest;
    return oldest ? dayLabel(oldest) : ABSENT_CLOCK;
  });
  protected readonly barsSpread = computed(() => {
    const perSymbol = this.store.bars()?.per_symbol ?? {};
    if (new Set(Object.values(perSymbol)).size < 2) return null;
    return Object.keys(perSymbol).sort().map((s) => `${s} ${dayLabel(perSymbol[s])}`).join(' · ');
  });
  protected readonly missingBars = computed(() =>
    symbolList((this.store.bars()?.missing ?? []).map((m) => m.symbol)));
  protected readonly missingFx = computed(() => symbolList(this.store.fx()?.missing ?? []));

  protected readonly sort = signal<SortSpec | null>(null);
  protected setSort(next: SortSpec): void { this.sort.set(next); }

  private readonly perPageState = tablePerPage(Risk.TABLE_ID);
  protected readonly perPage = this.perPageState.value;
  protected onPerPage(value: number): void { this.perPageState.set(value); }

  protected readonly sortedPositions = computed(() => {
    const sort = this.sort();
    const rows = [...this.store.positions()];
    if (!sort) return rows;
    const dir = sort.direction === 'asc' ? 1 : -1;
    return rows.sort((a, b) => {
      const left = (a as unknown as Record<string, unknown>)[sort.key];
      const right = (b as unknown as Record<string, unknown>)[sort.key];
      if (left === null || left === undefined) return 1;
      if (right === null || right === undefined) return -1;
      return left < right ? -dir : left > right ? dir : 0;
    });
  });

  protected readonly exposurePage = createClientPage(
    () => this.sortedPositions(),
    () => this.perPage(),
  );

  /** v194 B4/B5: the hint reads the rows the footer sums (the visible page). */
  protected readonly exposureAbout = computed(() => exposureHint(this.exposurePage.visible()));

  /** v194 B6: shown through the panel's `problem` slot, which renders it as a
   *  visible status line and never lets the panel fold it away. */
  protected domainProblem(key: Exclude<keyof RiskAvailability, 'beta_spy'>, label: string): string | null {
    if (this.store.error()) return `${label}: last observation is stale.`;
    const status = this.store.availability()?.[key];
    if (!status) return `${label}: unavailable`;
    if (status.state === 'ok') return null;
    return `${label}: ${status.state === 'partial' ? 'coverage incomplete' : 'unavailable'}`;
  }

  protected readonly positionsKnown = computed(() =>
    this.store.data()?.positions != null && this.store.availability()?.positions.state === 'ok',
  );
  protected readonly unmappedProblem = computed(() =>
    unmappedNote(this.store.unmappedCount(), this.store.positions().length),
  );
  protected readonly sectorProblem = computed(() =>
    this.domainProblem('sector_heat', 'Sector heat') ?? this.unmappedProblem(),
  );
  protected readonly async = computed(() => asyncInputs(this.store, {
    isEmpty: (data) => data.positions?.length === 0
      && (['positions', 'heat', 'sector_heat', 'clusters'] as const)
        .every((key) => data.availability?.[key]?.state === 'ok'),
    priceTime: (data) => data.market_meta?.as_of ?? null,
  }));
  protected readonly announce = computed(() => this.positionsKnown()
    ? `${this.store.positions().length} open positions`
    : this.store.empty() ? null : 'Positions: unavailable');

  /** The dialog is open. Only ever set from the button, so there is no state
   *  where a confirmation is showing for a toggle nobody asked for. */
  protected readonly asking = signal(false);
  protected readonly requestedOn = signal<boolean | null>(null);

  /* -- v195 §5.2: the KPI strip ----------------------------------------- */

  protected readonly kpiAbout = RISK_KPI_ABOUT;

  /** One place that turns a % of account into "money · %". */
  private units(pct: number | null): string {
    return riskUnits(pct, this.store.accountBalance(), this.connection.currency());
  }

  protected readonly openRiskText = computed(() => this.units(this.store.openHeatPct()));
  /** The cap, in the same two units: the dollar-risk cap is the reference. */
  protected readonly capText = computed(() => {
    const cap = this.store.heatCapPct();
    return cap === null ? null : `cap ${this.units(cap)}`;
  });
  protected readonly headroomText = computed(() => this.units(this.store.headroomPct()));
  /** Over the cap is a loss of room, so the one tile that can go negative
   *  reads neg there; at or under the cap it is a plain figure. */
  protected readonly headroomTone = computed<StatTone>(() =>
    ((this.store.headroomPct() ?? 0) < 0 ? 'neg' : 'neutral'));

  protected readonly topSector = computed(() => topSectorOf(this.store.sectorHeat()));
  protected readonly topSectorText = computed(() => {
    const top = this.topSector();
    return top === null ? null : this.units(top.heat_pct);
  });
  /** v194 B6: positions the sector map does not know make "top sector" a
   *  partial answer, so the tile says how many it could not count. */
  protected readonly unmappedHint = computed(() => {
    const n = this.store.unmappedCount();
    return n > 0 ? `${n} position${n === 1 ? '' : 's'} without a sector` : undefined;
  });

  protected readonly maxCluster = computed(() => largestCluster(this.store.clusters()));
  /** "None" once the read has landed and found no cluster; no value before. */
  protected readonly maxClusterText = computed(() => {
    if (this.store.empty() || this.domainProblem('clusters', 'Clusters')) return null;
    const cluster = this.maxCluster();
    return cluster === null ? 'None' : `${cluster.tickers.length} positions`;
  });
  protected readonly maxClusterTickers = computed(() => this.maxCluster()?.tickers.join(' · ') ?? null);

  /** The four breakdown panels need an open position to mean anything. They
   *  are hidden exactly when Portfolio heat's sb-async shows no content
   *  (before the first answer, a first-load failure, nothing open), and that
   *  sb-async says why. `display`, not `@if`: each panel stays one stable
   *  slot element (the sb-page contract). */
  protected readonly breakdownDisplay = computed(() =>
    (this.store.empty() || (this.positionsKnown() && this.store.positions().length === 0) ? 'none' : null));

  protected readonly rowKey = (row: RiskPosition) => row.trade_id;

  protected readonly emptyState: EmptyState = {
    title: 'No open positions',
    reason: 'A position appears here once a plan’s entry fills.',
    hint: 'Nothing is at risk right now.',
  };

  private readonly tickerCell =
    viewChild.required<TemplateRef<RowContext<RiskPosition>>>('tickerCell');
  private readonly riskCell =
    viewChild.required<TemplateRef<RowContext<RiskPosition>>>('riskCell');

  protected readonly visible = ['ticker', 'strategy', 'shares', 'entry', 'stop_loss', 'risk_pct', 'risk_of_loss'];

  /** No column picker and no sorting: the server sorts by risk descending,
   *  which is the one order this table is read in, and a seven-column table
   *  has nothing to hide. */
  protected readonly columns = computed<ColumnDef<RiskPosition>[]>(() => [
    { key: 'ticker', header: 'Ticker', value: (row) => row.ticker, cell: this.tickerCell(), sortable: true, compact: { line: 1, order: 1 } },
    { key: 'strategy', header: 'Strategy', value: (row) => text(row.strategy), sortable: true },
    { key: 'shares', header: 'Shares', value: (row) => shareCount(row.shares), numeric: true, sortable: true, footer: (rows) => shareCount(rows.reduce((sum, row) => sum + (row.shares ?? 0), 0)) },
    { key: 'entry', header: 'Entry', value: (row) => num(row.entry), numeric: true, sortable: true, compact: { line: 2, order: 2 } },
    { key: 'stop_loss', header: 'Stop', value: (row) => num(row.stop_loss), numeric: true, sortable: true, compact: { line: 2, order: 1 } },
    { key: 'risk_pct', header: 'Risk %', numeric: true, cell: this.riskCell(), sortable: true, footer: (rows) => riskPct(knownRiskTotal(rows)), footerHint: (rows) => {
      const text = exactRiskText(knownRiskTotal(rows));
      return text ? { text, label: 'Exact Risk % total' } : null;
    }, compact: { line: 1, order: 2, drawer: true } },
    { key: 'risk_of_loss', header: 'Risk of loss', numeric: true, sortable: true,
      value: (row) => num(row.risk_of_loss_amount ?? null),
      footer: (rows) => {
        const known = rows.map((row) => row.risk_of_loss_amount).filter((v): v is number => typeof v === 'number');
        return known.length ? num(known.reduce((sum, v) => sum + v, 0)) : ABSENT;
      } },
  ]);

  /** v179: the money floor keeps Risk % and the stop on the phone row. The
   *  ticker cell links to the trade; inside the row button it cannot be
   *  tapped, so the drawer carries the same destination. `ticker`'s `value`
   *  is the drawer heading only -- its cell renders. */
  protected readonly tradeLink = (row: RiskPosition): DetailLink => ({
    commands: ['/trades', row.trade_id],
    label: 'Open full trade →',
  });

  /** A risk_metrics.py fraction (0.031) as a magnitude, not a movement --
   *  `share()`, not `pct()`: VaR/ES/vol are always-positive loss figures,
   *  and `pct()`'s leading "+" would read as a gain. */
  private fmtRiskPct(value: number | null): string {
    return share(value === null ? null : value * 100, 2);
  }

  /** Beta and Sharpe are already plain ratios -- no unit to add. */
  private fmtRatio(value: number | null): string {
    return num(value, 2);
  }

  private fmtDrawdownR(value: number | null): string {
    // v240 Decision 10: `signed` on the negated magnitude -- a true minus,
    // and no sign on a drawdown that rounds to 0.00.
    return value === null ? '—' : `${signed(-Math.abs(value), 2)}R`;
  }

  /** The money drawdown under the R figure, negative like it; null (no
   *  line) when the payload has no money figure. */
  private fmtDrawdownMoney(value: number | null): string | null {
    if (value === null) return null;
    const text = money(value === 0 ? 0 : -value, this.connection.currency(), 2);
    const balance = this.store.accountBalance();
    if (balance === null || !(balance > 0)) return text;
    return `${text} · ${((value / balance) * 100).toFixed(2)}% of account`;
  }

  /** v204: a tile whose family the server marked a lower bound reads
   *  "≥ value, N unpriced"; with nothing unpriced the label is null and the
   *  tile keeps its own secondary. */
  private markLowerBound(tile: MetricTile, family: 'metrics.distribution' | 'metrics.closed'): MetricTile {
    if (!this.store.lowerBound().has(family)) return tile;
    const label = lowerBoundLabel(tile.secondary ?? tile.value ?? '—', this.store.missingCount());
    return label === null ? tile : { ...tile, secondary: label };
  }

  /** Six tiles over R8-01's metrics, each carrying the sample it was
   *  actually computed from (spec D23/D37) -- `sample` is the metric's own
   *  `n`, not a page-wide count, which is what lets the distributional and
   *  trade-sample families disagree honestly. */
  protected readonly metricTiles = computed<MetricTile[]>(() => {
    const m = this.store.metrics();
    if (!m) return [];
    const ddAmount = m.max_drawdown_amount;
    const tiles: MetricTile[] = [
      { label: 'VaR 95%', value: this.fmtRiskPct(m.var_95.value), sample: m.var_95.n },
      { label: 'Expected shortfall', value: this.fmtRiskPct(m.expected_shortfall_95.value), sample: m.expected_shortfall_95.n },
      { label: 'Annualised vol', value: this.fmtRiskPct(m.annualised_vol.value), sample: m.annualised_vol.n },
      // I4: label the ACTUAL configured benchmark, not a hardcoded "SPY" --
      // an operator can point config.MARKET_REGIME_TICKER elsewhere.
      { label: `Beta vs ${m.benchmark_symbol}`, value: this.store.betaNote() ?? this.fmtRatio(m.beta_spy.value), sample: m.beta_spy.n },
      {
        label: RISK_SHARPE_LABEL, value: this.fmtRatio(m.sharpe_r.value), sample: m.sharpe_r.n,
        about: RISK_SHARPE_ABOUT,
      },
      {
        label: RISK_DRAWDOWN_LABEL, value: this.fmtDrawdownR(m.max_drawdown_r.value),
        sample: m.max_drawdown_r.n, about: RISK_DRAWDOWN_ABOUT,
        secondary: this.fmtDrawdownMoney(ddAmount?.value ?? null),
        hint: drawdownFxNote(ddAmount?.fx_missing_count ?? 0),
      },
    ];
    const betaNote = this.store.betaNote();
    return tiles.map((tile, i) => (betaNote !== null && tile.value === betaNote)
      ? tile
      : this.markLowerBound(tile, i < 4 ? 'metrics.distribution' : 'metrics.closed'));
  });

  protected readonly metricDomains = ['distribution_metrics', 'drawdown_r', 'drawdown_amount'] as const;
  protected readonly metricDomainLabels = {
    distribution_metrics: 'Distribution metrics', drawdown_r: 'R drawdown', drawdown_amount: 'Money drawdown',
  };

  protected readonly rCoverage = computed(() => {
    const metric = this.store.metrics()?.max_drawdown_r;
    if (!metric?.excluded_count) return null;
    return `Closed R sample excludes ${metric.excluded_count}: ${metric.invalid_date_count ?? 0} invalid close dates, ${metric.invalid_outcome_count ?? 0} invalid outcomes.`;
  });
  protected readonly moneyDateCoverage = computed(() => {
    const count = this.store.metrics()?.max_drawdown_amount?.invalid_date_count ?? 0;
    return count ? `Money drawdown excludes ${count} invalid close dates.` : null;
  });


  /** cap/used/remaining, broken out of the one heat-utilisation number so
   *  "how much room is left" reads without mental subtraction (v85 D36).
   *  `remaining` floors at 0 rather than going negative -- a negative
   *  budget is an arithmetic result, not a readable one; `over` carries the
   *  same fact in words instead. */
  protected readonly riskBudget = computed(() => {
    const cap = this.store.heatCapPct();
    const used = this.store.openHeatPct();
    if (cap === null || used === null) return null;
    return { cap, used, remaining: Math.max(cap - used, 0), over: used > cap };
  });

  /** `sb-matrix` wants plain ticker lists; the store's own `clusters()` adds
   *  a 1-based `index` for the list panel beside it, which the matrix has
   *  no use for. */
  protected readonly clusterTickerLists = computed(() =>
    this.store.clusters().map((cluster) => cluster.tickers),
  );

  protected readonly heatClass = computed(() => (this.store.heatNearCap() ? 'warn' : ''));

  /** v189 B4: risk of loss to the stop, summed over the rows that carry a figure. */
  protected readonly riskOfLossNote = computed(() => {
    const value = this.store.riskOfLossTotal();
    const pctTotal = this.store.riskOfLossPctTotal();
    if (value === null) return ABSENT;
    const money = amount(value, this.connection.currency(), 0);
    return pctTotal === null ? money : `${money} · ${this.fmt(pctTotal)}% of balance`;
  });

  /** v183: the short gap-risk line. A short without a figure is counted, never guessed at. */
  protected readonly gapRiskNote = computed(() => {
    const value = this.store.gapRiskAmount();
    const unknown = this.store.gapRiskUnknown();
    const suffix = unknown > 0 ? ` · ${unknown} short${unknown === 1 ? '' : 's'} without a gap figure` : '';
    if (value !== null) {
      return `${amount(value, this.connection.currency(), 0)} if every open short gaps by its p99${suffix}`;
    }
    return unknown > 0 ? `n/a${suffix}` : 'no open shorts';
  });

  protected readonly heatNote = computed(() => {
    const utilisation = this.store.heatUtilisationPct();
    const cap = this.store.heatCapPct();
    if (utilisation === null) return 'Portfolio heat is not available.';
    if (this.store.heatOverCap()) {
      // Over the cap is a real state, not an impossible one: the cap gates
      // new entries, and open positions can drift past it as stops move.
      return `${num(utilisation, utilisation >= 10 ? 0 : 1)}% of the cap — over budget. New entries are blocked until heat falls.`;
    }
    const used = num(utilisation, utilisation >= 10 ? 0 : 1);
    // Two different percentages sit on this panel -- heat (0.02%, of the
    // account) and how much of the budget that is (0.4%). "0.4% of the 6.0%
    // cap" read as a contradiction of the 0.02% above it, so the sentence now
    // says which one it is and what the heat figure is measured against.
    return cap === null
      ? `${used}% of the risk budget is used.`
      : `${used}% of the risk budget is used (heat is measured against a ${riskPct(cap)} cap).`;
  });

  protected readonly killswitchDetail = computed(() => {
    const kill = this.store.killswitch();
    if (kill?.on === null && kill.last_known) {
      const last = kill.last_known;
      return `Last observed ${last.on ? 'engaged' : 'clear'} at ${dateTime(last.checked_at)} — stale`;
    }
    if (kill?.on !== true) return null;
    return [kill.at ? `Engaged ${dateTime(kill.at)}` : null,
      kill.reason ? `Reason: ${kill.reason}` : null].filter(Boolean).join(' · ') || null;
  });

  protected readonly askingBrake = signal(false);
  protected readonly issueNote = computed(() => issueHeatNote(this.store.issueHeatPct(), this.store.restingHeatPct()));
  protected readonly issueOverCap = computed(() => {
    const issue = this.store.issueHeatPct();
    const cap = this.store.heatCapPct();
    return issue !== null && cap !== null && issue >= cap;
  });
  protected readonly brakeState = computed(() => brakeStateText(this.store.extBrake()));
  protected readonly entriesNote = computed(() => extEntriesNote(this.store.extBrake()));
  protected readonly brakeDetail = computed(() => brakeDetailText(this.store.extBrake()));
  protected readonly brakeConsequence = 'Clear the brake so plans issued from now on may rest in extended hours again. '
    + 'Plans already resting keep their order line. The bot trips it again after EXT_LOSS_STREAK outside-regular stop-outs in a row.';

  protected confirmBrake(): void {
    this.store.clearExtBrake();
    this.askingBrake.set(false);
  }

  protected readonly dialogTitle = computed(() => this.requestedOn() === false
    ? 'Release the killswitch' : 'Engage the killswitch');
  protected readonly dialogConfirm = computed(() => this.requestedOn() === false ? 'Release' : 'Engage');
  protected readonly dialogConsequence = computed(() => {
    const action = this.requestedOn() === false
      ? 'Release this killswitch. Other controls may still prevent new positions.'
      : 'Engage this killswitch to stop new positions. This does not close existing trades.';
    const coverage = this.positionsKnown()
      ? `${this.store.positions().length} open positions are reported.`
      : 'Open-position coverage is unavailable.';
    return `${action} ${coverage} Check the returned state before relying on the change.`;
  });

  protected ask(on: boolean): void {
    this.requestedOn.set(on);
    this.asking.set(true);
  }

  protected confirm(): void {
    const on = this.requestedOn();
    if (on === null) return;
    this.store.toggleKillswitch(on);
    this.asking.set(false);
    this.requestedOn.set(null);
  }


  protected fmt = num;
  protected fmtRisk = riskPct;
  protected exactRisk = exactRiskText;
  protected fmtText = text;
}
