import { ChangeDetectionStrategy, Component, Directive, TemplateRef, computed, inject, input, signal, viewChild } from '@angular/core';

import { ChartResponse, DailyRDay, MarketStatus } from '../../api/models';
import { PageLoader } from '../../routing/page-loader.service';
import { PageMemoryService, ServedMark, ServedStatus } from '../../routing/page-memory.service';
import { LiveValuesStore } from '../../stores/live-values.store';
import { AsOfMark } from '../../ui/as-of-mark';
import { Async, AsyncEmptyReason } from '../../ui/async';
import { BarList, BarRow } from '../../ui/bar-list';
import { Viewport } from '../../ui/breakpoints';
import { Button, ButtonVariant } from '../../ui/button';
import { ChartContainer } from '../../ui/chart-container';
import { TimeSeries, TimeSeriesPoint } from '../../ui/chart/time-series';
import { ChartCard, ChartInfoStrip } from '../../ui/chart/chart-info';
import { ChartLayer } from '../../ui/chart/chart-prefs';
import { CrosshairFields } from '../../ui/chart/crosshair-info';
import { RRuler, RulerGeometry } from '../../ui/chart/r-ruler';
import { ChartFullscreen } from '../../ui/chart/chart-fullscreen';
import { CHART_RANGES, ChartToolbar } from '../../ui/chart/chart-toolbar';
import { LivePill, LivePillState } from '../../ui/chart/live-pill';
import { TradeChart } from '../../ui/chart/trade-chart';
import { ChartTooltip, HoverState } from '../../ui/chart-tooltip';
import { DailyRDayPanel } from '../../ui/daily-r-day-panel';
import { DailyRHeatmap } from '../../ui/daily-r-heatmap';
import { Chip, ChipTone, QualityChip, qualityTone } from '../../ui/chip';
import { ChipRow } from '../../ui/chip-row';
import { ColumnPickerComponent } from '../../ui/column-picker';
import { ConfidenceCell } from '../../ui/confidence-cell';
import { ConfirmDialog } from '../../ui/confirm-dialog';
import { ControlBar } from '../../ui/control-bar';
import { DateRange } from '../../ui/date-range';
import { Field } from '../../ui/field';
import { DataTable } from '../../ui/data-table/data-table';
import { ColumnDef, PageSpec, RowContext } from '../../ui/data-table/data-table.types';
import { DirectionArrow } from '../../ui/direction-arrow';
import { DonutComponent } from '../../ui/donut';
import { DotPlot, DotPoint } from '../../ui/dot-plot';
import { EmptyStateComponent } from '../../ui/empty-state';
import { Figure, FigureStrip } from '../../ui/figure';
import { FilterChip, FilterChips } from '../../ui/filter-bar';
import { Flash } from '../../ui/flash';
import { held, money, num, pct, rMultiple, signed } from '../../ui/format';
import { Checkbox, Select, SelectOption, TextArea, TextInput } from '../../ui/form-controls';
import { Switch } from '../../ui/switch';
import { AgeHint } from '../../ui/age-hint';
import { IncompleteNote } from '../../ui/incomplete-note';
import { MarketRefresh } from '../../ui/market-refresh';
import { MarketValue } from '../../ui/market-value';
import { CLOCK } from '../../ui/clock';
import { lowerBoundLabel } from '../../ui/lower-bound';
import { PnlBasis } from '../../ui/pnl-basis';
import { Freshness } from '../../ui/freshness';
import { Gauge } from '../../ui/gauge';
import { HeatCell, HeatGrid } from '../../ui/heat-grid';
import { Hint } from '../../ui/hint';
import { Histogram, HistogramBin } from '../../ui/histogram';
import { ICON_NAMES, Icon, IconName, IconSize } from '../../ui/icon';
import { InlineMd } from '../../ui/inline-md';
import { ControlRow, Drawer, Panel, Tab, TabBar } from '../../ui/layout';
import { SelectionModel } from '../../ui/selection';
import { SPLIT_DEFAULT, SplitDivider } from '../../ui/split-divider';
import { SplitDetail, SplitHost } from '../../ui/split-host';
import { LineChartSeries } from '../../ui/line-chart';
import { LineChart } from '../../ui/line-chart';
import { ExposureStrip } from '../../ui/exposure-strip';
import { Magnitude } from '../../ui/magnitude';
import { Matrix } from '../../ui/matrix';
import { MetricCard } from '../../ui/metric-card';
import { MetricChip } from '../../ui/metric-chip';
import { PaginationComponent } from '../../ui/pagination';
import { Page } from '../../ui/page';
import { riskUnits } from '../../ui/risk-units';
import { ExcursionEstimate } from '../../ui/excursion-estimate';
import { GuideLinkComponent } from '../../ui/guide-link';
import { PanelError } from '../../ui/panel-error';
import { PanelGrid } from '../../ui/panel-grid';
import { PanelHeader } from '../../ui/panel-header';
import { PlanCell } from '../../ui/plan-cell';
import { PlanLifecycleDiagram } from '../../ui/plan-lifecycle-diagram';
import { PnlCell } from '../../ui/pnl-cell';
import { RowLink } from '../../ui/row-link';
import { SectionHead } from '../../ui/section-head';
import { SegmentOption, Segmented } from '../../ui/segmented';
import { ShareBar, ShareSegment } from '../../ui/share-bar';
import { MultiplePane, SmallMultiples } from '../../ui/small-multiples';
import { Sparkline } from '../../ui/sparkline';
import { ScatterComponent } from '../../ui/scatter';
import { LoadBar } from '../../ui/load-bar';
import { AttentionCount } from '../../ui/attention/attention-count';
import { MarketChip } from '../../ui/attention/market-chip';
import { Spinner } from '../../ui/spinner';
import { PERFORMANCE_CAVEAT, StatTile } from '../../ui/stat-tile';
import { StatStrip } from '../../ui/stat-strip';
import { Status } from '../../ui/status';
import { StatusCell, StatusCellRow } from '../../ui/status-cell';
import { PriceLadder } from '../../ui/price-ladder';
import { LadderGeometry, LadderInput, ladderGeometry } from '../../ui/price-ladder.geometry';
import { PositionFigure, PositionPrice, PositionPriceRow } from '../../ui/position-price';
import { StatusIndicator } from '../../ui/status-indicator';
import { StripGroup, StripPlot } from '../../ui/strip-plot';
import { Timeline, TimelineItem } from '../../ui/timeline';
import { Toolbar, ToolbarControl } from '../../ui/toolbar';
import { Waterfall, WaterfallStep } from '../../ui/waterfall';
import { ToastService } from '../../shell/toast.service';

const SNAPSHOT_DEMO_AT = '2026-10-30T21:10:00Z';
/** v277 §2.6: the gallery's toast, raised by its demo button (the layout audit's `toast` case presses it). */
export const GALLERY_TOAST = 'A demo toast: it opens, counts down and leaves.';

@Directive({
  selector: '[sbGallerySnapshotSession]',
  providers: [
    { provide: CLOCK, useValue: signal(Date.parse('2026-10-30T21:13:00Z')) },
    {
      provide: LiveValuesStore,
      useFactory: () => {
        const example = inject(GallerySnapshotSession);
        return { status: example.status };
      },
    },
  ],
})
export class GallerySnapshotSession {
  readonly sbGallerySnapshotSession = input.required<MarketStatus['session']>();
  readonly status = computed<MarketStatus>(() => ({
    session: this.sbGallerySnapshotSession(),
    last_close_at: '2026-10-30T20:00:00Z',
    stale_price_s: 120,
    stale_snapshot_s: 600,
    heartbeat: { beat_at: null, cadence_s: 30, stalled: false },
  }));
}

/** A page memory and loader local to one demo: the app's own are never touched. */
@Directive({
  selector: '[sbGalleryServedMark]',
  providers: [
    {
      provide: PageMemoryService,
      useFactory: () => {
        const example = inject(GalleryServedMark);
        return { served: example.served };
      },
    },
    {
      provide: PageLoader,
      useFactory: () => {
        const example = inject(GalleryServedMark);
        return { retry: () => example.retried.set(true) };
      },
    },
  ],
})
export class GalleryServedMark {
  readonly sbGalleryServedMark = input.required<ServedStatus>();
  readonly retried = signal(false);
  readonly served = computed<ServedMark>(() => ({
    key: '/ui',
    fetchedAt: Date.parse(SNAPSHOT_DEMO_AT),
    status: this.retried() ? 'updating' : this.sbGalleryServedMark(),
  }));
}

/** Tickers the motion demo's Add row cycles through (v256 §1). */
const DEMO_TICKERS = ['AMD', 'TSLA', 'META', 'AMZN', 'GOOG'] as const;

interface GalleryRow {
  id: string;
  ticker: string;
  pnl: number;
}

/** One row of the v80 D6 cell-contract table. */
interface ContractRow {
  id: string;
  ticker: string;
  direction: 'bullish' | 'bearish';
  entry: number | null;
  target: number;
  stop: number;
  trigger: number | null;
  pnlPct: number | null;
  pnlAmount: number | null;
  level: number | null;
  score: number | null;
  heldHours: number;
}

/** The states the sb-async demo can show (v253 §3); one sb-segmented picks one (v277 §2.1). */
type AsyncDemo = 'content' | 'refreshing' | 'stale' | 'loading' | 'error' | 'no-data-yet' | 'measured-zero';

const ASYNC_DEMOS: readonly SegmentOption[] = [
  { value: 'content', label: 'content' },
  { value: 'refreshing', label: 'refreshing' },
  { value: 'stale', label: 'stale' },
  { value: 'loading', label: 'loading' },
  { value: 'error', label: 'error' },
  { value: 'no-data-yet', label: 'empty: no-data-yet' },
  { value: 'measured-zero', label: 'empty: measured-zero' },
];

/** v277 §2.4: the ladder's demo trade. Long: stop 96, entry 100, target 110; short: the mirror about 100. */
const LADDER_LONG: LadderInput = { status: 'ACTIVE', direction: 'bullish', entry: 100, stop_loss: 96, risk_stop: 96, target: 110 };
const LADDER_SHORT: LadderInput = { status: 'ACTIVE', direction: 'bearish', entry: 100, stop_loss: 104, risk_stop: 104, target: 90 };

/**
 * `/ui` -- every shared primitive, every variant, side by side.
 *
 * The only surface on which the elevation ladder, the numeric law and the
 * chart ramp can be seen together and judged as one system: reviewing them
 * one workspace at a time is how inconsistency survives review. Ships in
 * the production bundle behind the same auth guard as every workspace --
 * a gallery that only exists in dev rots, because nothing fails when it
 * does. Reachable by URL only; not in the sidebar (v54 Task 5's wave).
 *
 * Since v195 it is also the reference for the page template: it renders
 * sb-page with a demo in every slot, and shows the two danger variants and
 * the rail's anchored label beside the rest.
 */
@Component({
  selector: 'sb-gallery',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    Async,
    BarList,
    Field,
    Button,
    ChartContainer,
    ChartToolbar,
    LivePill,
    DailyRHeatmap,
    DailyRDayPanel,
    ChartFullscreen,
    ChartInfoStrip,
    ChartCard,
    RRuler,
    Checkbox,
    Switch,
    ChartTooltip,
    Chip,
    ChipRow,
    ColumnPickerComponent,
    ConfidenceCell,
    ConfirmDialog,
    ControlBar,
    DateRange,
    ControlRow,
    DataTable,
    DirectionArrow,
    DonutComponent,
    DotPlot,
    Drawer,
    SplitDetail,
    SplitDivider,
    SplitHost,
    EmptyStateComponent,
    Figure,
    FigureStrip,
    FilterChips,
    Flash,
    Freshness,
    AgeHint,
    MarketValue,
    GallerySnapshotSession,
    AsOfMark,
    GalleryServedMark,
    PnlBasis,
    IncompleteNote,
    MarketRefresh,
    Gauge,
    HeatGrid,
    Hint,
    Histogram,
    Icon,
    InlineMd,
    LineChart,
    ExposureStrip,
    Magnitude,
    Matrix,
    MetricCard,
    MetricChip,
    LoadBar,
    AttentionCount,
    MarketChip,
    Spinner,
    Panel,
    PaginationComponent,
    Page,
    ExcursionEstimate,
    GuideLinkComponent,
    PanelError,
    PanelGrid,
    PanelHeader,
    PlanCell,
    PlanLifecycleDiagram,
    PnlCell,
    QualityChip,
    RowLink,
    SectionHead,
    Segmented,
    Select,
    ScatterComponent,
    ShareBar,
    SmallMultiples,
    Sparkline,
    StatTile,
    StatStrip,
    Status,
    StatusCell,
    PriceLadder,
    PositionPrice,
    PositionFigure,
    StatusIndicator,
    StripPlot,
    TabBar,
    TextArea,
    TextInput,
    TimeSeries,
    Timeline,
    Toolbar,
    TradeChart,
    Waterfall,
  ],
  template: `
    <!-- v195 §5.1: the gallery is the reference for the page template too.
         Every slot holds a demo of what belongs there; the route title is
         the h1, as on every page. -->
    <sb-page>
      <!-- The header's actions: the only home for a destructive command,
           always behind its confirm (spec Phase 4). -->
      <div page-actions class="page-actions">
        <button sb-button variant="danger-quiet" type="button" data-action="demo-clear"
                (click)="headerConfirmOpen.set(true)">Clear demo log</button>
      </div>

      <!-- The scope bar: filters and tabs only, never a destructive action. -->
      <sb-segmented page-scope label="Scope (demo)" [options]="scopeOptions" [(value)]="scopeValue" />

      <!-- The KPI strip (spec §5.2): ExpR first, win rate after it, N and the
           basis on every performance figure, risk as money · % of account. -->
      <sb-stat-strip page-kpis class="demo-kpis">
        <sb-stat-tile label="ExpR" value="+0.21R" [sample]="412" [about]="perfAbout" />
        <sb-stat-tile label="Win rate" value="54.2%" [sample]="412" [about]="perfAbout" />
        <sb-stat-tile label="Open risk" [value]="openRisk" secondary="cap 6.00%" />
        <sb-stat-tile label="Payoff ratio" value="1.80" [sample]="7" [about]="perfAbout" />
      </sb-stat-strip>

      <!-- The primary panel: every primitive, section by section. -->
      <div page-primary class="reference">

    <!-- -- buttons ------------------------------------------------------ -->
    <sb-section-head [heading]="'Buttons'" [level]="2" />
    <sb-panel>
      <sb-control-row>
        @for (variant of buttonVariants; track variant) {
          <button sb-button [variant]="variant" type="button">{{ variant }}</button>
        }
      </sb-control-row>
      <sb-control-row>
        <button sb-button variant="secondary" type="button" [pressed]="false">toggle off</button>
        <button sb-button variant="secondary" type="button" [pressed]="true">toggle on</button>
      </sb-control-row>
      <p class="sb-help">
        Hover or tab to any button above to see its reached state. One <code>primary</code> per page.
        An independent toggle is <code>secondary</code> with <code>[pressed]</code>; a one-of-N choice is sb-segmented.
        <code>danger</code> (solid) is the killswitch's alone; every other destructive control is <code>danger-quiet</code>,
        red only when reached for.
      </p>
      <sb-control-row>
        <button sb-button variant="icon" type="button" aria-label="Menu"><sb-icon name="menu" /></button>
        <button sb-button variant="danger-icon" type="button" aria-label="Delete"><sb-icon name="trash" /></button>
      </sb-control-row>
      <sb-control-row>
        <button sb-button variant="primary" type="button" [disabled]="true">disabled</button>
        <button sb-button variant="secondary" type="button" [disabled]="true">disabled</button>
        <button sb-button variant="primary" type="button" [loading]="true">loading</button>
      </sb-control-row>
    </sb-panel>

    <!-- -- destructive actions (v195 Phase 2, Phase 4) -------------------- -->
    <sb-section-head [heading]="'Destructive actions'" [level]="2" />
    <sb-panel heading="danger is the killswitch alone; danger-quiet is housekeeping">
      <sb-control-row>
        <button sb-button variant="danger" type="button" data-demo="killswitch"
                (click)="haltConfirmOpen.set(true)">Halt trading</button>
        <button sb-button variant="danger-quiet" type="button" data-demo="housekeeping"
                (click)="quietConfirmOpen.set(true)">Delete demo row</button>
      </sb-control-row>
      <p class="sb-help">
        Both always open a confirm, with the matching style on its confirm button,
        and live only in a page's header actions. A per-row command (the
        <code>danger-icon</code> bin, or a row's own Delete) stays in its row with its own confirm.
      </p>
    </sb-panel>

    <!-- -- form controls -------------------------------------------------- -->
    <sb-section-head [heading]="'Form controls'" [level]="2" />
    <sb-panel>
      <sb-control-row>
        @for (type of textInputTypes; track type) {
          <sb-text-input [type]="type" [label]="type" placeholder="value" />
        }
      </sb-control-row>
      <sb-control-row>
        <sb-select label="Select" placeholder="Pick one" [options]="selectOptions" />
      </sb-control-row>
      <sb-control-row>
        <sb-textarea label="Textarea" [error]="'Example error'" />
      </sb-control-row>
      <sb-control-row>
        <sb-checkbox label="Checked" [checked]="true" />
        <sb-checkbox label="Unchecked" [checked]="false" />
        <sb-checkbox label="Disabled" [checked]="false" [disabled]="true" />
      </sb-control-row>
      <sb-control-row>
        <sb-checkbox topLabel="Top label" label="With top label" [checked]="true" />
      </sb-control-row>
      <sb-control-row>
        <sb-switch label="Switch on" [checked]="true" />
        <sb-switch label="Switch off" [checked]="false" />
        <sb-switch label="Switch mixed" [checked]="false" [mixed]="true" />
        <sb-switch label="Switch disabled" [checked]="false" [disabled]="true" hint="With a hint line" />
      </sb-control-row>
    </sb-panel>

    <!-- -- chips ----------------------------------------------------------- -->
    <sb-section-head [heading]="'Chips'" [level]="2" />
    <sb-panel>
      <sb-chip-row>
        @for (tone of chipTones; track tone) {
          <sb-chip [label]="tone" [tone]="tone" />
        }
        @for (level of [1, 2, 3, 4, 5]; track level) {
          <sb-quality-chip [value]="level" [label]="'Lv' + level" />
        }
      </sb-chip-row>
    </sb-panel>

    <!-- -- segmented (v80 D4) ------------------------------------------------ -->
    <sb-section-head [heading]="'Segmented'" [level]="2" />
    <sb-panel>
      <sb-segmented label="Status" [options]="segmentOptions" [(value)]="segmentValue" />
      <p class="sb-help">
        Arrow keys, Home and End move the selection. In a narrow box the
        options scroll sideways instead of clipping:
      </p>
      <div class="narrow-demo">
        <sb-segmented label="Range" [options]="rangeOptions" [(value)]="rangeValue" />
      </div>
    </sb-panel>

    <!-- -- composites ------------------------------------------------------ -->
    <sb-section-head [heading]="'Composites'" [level]="2" />
    <sb-panel heading="sb-section-head, level 2 (level 1 is the page h1 sb-page renders), back and status slots">
      <sb-section-head heading="Level 2 heading" [level]="2" />
      <sb-section-head heading="AAPL" [level]="2">
        <sb-row-link back [link]="['/ui']">Trades</sb-row-link>
        <span status class="num">as of 14:02 · 3 open</span>
      </sb-section-head>
    </sb-panel>
    <sb-panel heading="sb-row-link">
      <sb-row-link [link]="['/ui']">AAPL</sb-row-link>
    </sb-panel>
    <sb-panel heading="sb-filter-chips (deprecated, v80 D4: use sb-segmented)">
      <sb-filter-chips [chips]="filterChips" [selected]="'open'" />
    </sb-panel>
    <sb-panel heading="sb-tab-bar -- scrolls with an edge fade when the tabs do not fit" [divided]="true">
      <sb-tab-bar [tabs]="tabs" [active]="activeTab()" (activeChange)="activeTab.set($event)" />
      <div class="narrow-demo">
        <sb-tab-bar [tabs]="tabs" [active]="activeTab()" (activeChange)="activeTab.set($event)" />
      </div>
    </sb-panel>
    <sb-panel heading="sb-status -- the marker's shape carries the state">
      <sb-control-row>
        @for (status of statuses; track status) {
          <sb-status [status]="status" />
        }
      </sb-control-row>
    </sb-panel>
    <sb-panel heading="sb-hint -- hover, focus or tap; Escape or a tap elsewhere closes">
      <p class="sb-help">
        Expectancy
        <sb-hint [text]="expectancyHint" label="About expectancy" />
      </p>
    </sb-panel>
    <sb-panel heading="sb-hint anchor mode -- the rail's label: hover or focus the icon">
      <a #railDemo class="rail-demo sb-hit" href="#gallery-rail-demo" id="gallery-rail-demo" aria-label="Dashboard">
        <sb-icon name="dashboard" />
      </a>
      <sb-hint [anchor]="railDemo" text="Dashboard" />
      <p class="sb-help">
        No trigger button and no extra tab stop: the label opens on the link's
        hover and keyboard focus and closes on Escape, the way every rail entry names itself.
      </p>
    </sb-panel>
    <sb-panel heading="sb-inline-md -- **bold** only, added by UA13, never demoed here">
      <p class="sb-help"><sb-inline-md text="Cut losers **faster** on choppy days; the plan's stop is not a suggestion." /></p>
    </sb-panel>
    <sb-panel heading="sb-drawer">
      <button sb-button variant="secondary" type="button" data-demo="drawer" (click)="drawerOpen.set(true)">
        Open drawer
      </button>
      <sb-drawer [open]="drawerOpen()" heading="Drawer" (closed)="drawerOpen.set(false)">
        <p>Drawer content.</p>
      </sb-drawer>
    </sb-panel>
    <sb-panel heading="sb-toast">
      <button sb-button variant="secondary" type="button" data-demo="toast" (click)="showDemoToast()">
        Show a toast
      </button>
    </sb-panel>
    <sb-panel heading="sb-split-host: a pane beside the list from 1440, a drawer below">
      <sb-split-host [selection]="splitSelection" heading="Demo detail" pageKey="gallery">
        <sb-control-row split-list>
          @for (id of splitIds(); track id) {
            <button sb-button variant="ghost" type="button" (click)="splitSelection.select(id)">{{ id }}</button>
          }
        </sb-control-row>
        <ng-template sbSplitDetail let-id><p>Detail of {{ id }}.</p></ng-template>
      </sb-split-host>
    </sb-panel>
    <sb-panel heading="sb-split-divider: drag, or arrow keys, Home and End">
      <div class="split-demo">
        <span>List {{ splitShare() }}%</span>
        <sb-split-divider [(value)]="splitShare" label="Resize the demo split" />
        <span>Detail</span>
      </div>
    </sb-panel>
    <sb-panel heading="sb-confirm-dialog">
      <button sb-button variant="danger-quiet" type="button" (click)="confirmOpen.set(true)">
        Open confirm dialog
      </button>
      <sb-confirm-dialog
        [open]="confirmOpen()"
        title="Delete this?"
        [requireHold]="true"
        consequence="This cannot be undone."
        (confirmed)="confirmOpen.set(false)"
        (cancelled)="confirmOpen.set(false)"
      />
    </sb-panel>

    <!-- -- elevation (v54 Task 29) ------------------------------------------
         The four levels side by side, so the ladder reads as a ramp rather
         than one surface judged in isolation. L3 uses the real global
         .elev-overlay class -- the same one every floating surface in this
         app takes (Task 23). L0-L2 have no reusable class of their own
         (sb-panel's own .panel rule is scoped to its own component by
         Angular's style encapsulation and cannot be borrowed here), so all
         three are local demo-only styles built straight from the tokens. -->
    <sb-section-head [heading]="'Elevation'" [level]="2" />
    <sb-panel heading="L0-L3, judged as a ramp">
      <sb-control-row>
        <div class="elev-step level-0">L0<br />bg</div>
        <div class="elev-step level-1">L1<br />surface</div>
        <div class="elev-step level-2">L2<br />surface-raised</div>
        <div class="elev-step elev-overlay">L3<br />overlay</div>
      </sb-control-row>
    </sb-panel>

    <!-- -- numerics (v54 Task 29) -------------------------------------------
         One row per case format.ts's own docstring names -- positive,
         negative, zero, absent -- across every signed/unsigned formatter,
         so a regression in any one (wrong glyph, absence rendered as zero)
         is visible at a glance rather than only in a unit test's assertion
         text. sb-magnitude sits beside R, its real home (Task 28). -->
    <sb-section-head [heading]="'Numerics'" [level]="2" />
    <sb-panel heading="num / pct / R / signed / money -- positive, negative, zero, absent">
      <div class="numerics-scroll">
      <table class="numerics-demo">
        <thead>
          <tr>
            <th>Case</th>
            <th class="num">num</th>
            <th class="num">pct</th>
            <th class="num">R</th>
            <th class="num">signed</th>
            <th class="num">money</th>
          </tr>
        </thead>
        <tbody>
          @for (c of numericCases; track c.label) {
            <tr>
              <td>{{ c.label }}</td>
              <td class="num">{{ fmtNum(c.value) }}</td>
              <td class="num">{{ fmtPct(c.value) }}</td>
              <td class="num">
                {{ fmtR(c.value) }}
                <sb-magnitude [value]="c.value" [max]="3" />
              </td>
              <td class="num">{{ fmtSigned(c.value) }}</td>
              <td class="num">{{ fmtMoney(c.value) }}</td>
            </tr>
          }
        </tbody>
      </table>
      </div>
    </sb-panel>

    <!-- -- sb-async: all four branches side by side ------------------------ -->
    <sb-section-head [heading]="'sb-async -- all four states'" [level]="2" />
    <sb-panel>
      <sb-segmented label="sb-async state" [options]="asyncDemoOptions" [value]="asyncDemo()"
                    (valueChange)="setAsyncDemo($event)" />
      <sb-async
        [loading]="asyncDemo() === 'loading'"
        [refreshing]="asyncDemo() === 'refreshing'"
        [stale]="asyncDemo() === 'stale'"
        [asOf]="'14:32:05'"
        [error]="asyncDemo() === 'error' ? 'Request failed' : null"
        [empty]="asyncDemo() === 'no-data-yet' || asyncDemo() === 'measured-zero'"
        [emptyReason]="asyncEmptyReason()"
        emptyTitle="No rows"
        emptyWhen="Rows appear here once the demo is set to content."
        emptyHint="Try a different filter."
        shape="panel" [size]="{ rows: 3 }"
      >
        <p>Loaded content.</p>
      </sb-async>
    </sb-panel>

    <!-- -- empty state ------------------------------------------------------ -->
    <sb-section-head [heading]="'Empty state'" [level]="2" />
    <sb-panel>
      <!-- Two grids, not one: cards that open with the 11px reason tag beside cards that open with the
           14px title put two first lines 4px apart in a shared row. -->
      <sb-panel-grid track="narrow">
        <sb-empty-state title="No results" reason="Results appear as soon as a row matches." />
        <sb-empty-state title="No results" reason="Results appear as soon as a row matches." hint="Widen the date range." />
      </sb-panel-grid>
      <sb-panel-grid track="narrow" style="margin-top: var(--space-14)">
        <sb-empty-state title="No trades closed in range" kind="measured-zero" reason="A trade appears here once it closes in range." />
        <sb-empty-state title="No quotes yet" kind="no-data-yet" reason="Quotes appear once the feed reports." hint="The feed has not reported." />
      </sb-panel-grid>
    </sb-panel>

    <!-- -- data cells and status --------------------------------------------- -->
    <sb-section-head [heading]="'Data cells and status'" [level]="2" />
    <sb-panel>
      <sb-control-row>
        <sb-status-cell [row]="statusCellRow" />
        <sb-status-indicator status="active" [current]="105" [entry]="100" [stop]="95" [target]="120" />
        <sb-direction-arrow direction="bullish" />
        <sb-direction-arrow direction="bearish" />
        <sb-confidence-cell [level]="4" [score]="81" direction="bullish" />
        <sb-plan-cell [entry]="100" [target]="120" [stop]="95" [trigger]="null" />
      </sb-control-row>
      <!-- v277 §2.4: the stop-to-target ladder, one per case the spec names (stop left, target right on both sides). -->
      <sb-control-row>
        @for (demo of ladderDemos; track demo.label) {
          <span><span class="sb-label">{{ demo.label }}</span> <sb-price-ladder [geometry]="demo.geometry" [liveR]="demo.liveR" /></span>
        }
      </sb-control-row>
      <!-- v248 shared position cells: NOW price (live / prev close / last
           close / none) and the P&L % or R figure beside it. -->
      <sb-control-row>
        @for (row of positionPriceRows; track $index) {
          <sb-position-price [row]="row" />
        }
        <sb-position-figure [value]="2.41" unit="pct" kind="live" />
        <sb-position-figure [value]="-1.65" unit="r" kind="prev_close" />
        <sb-position-figure [value]="null" unit="r" />
      </sb-control-row>
      <sb-control-row>
        <sb-magnitude [value]="2.1" [max]="4" style="width: 80px" />
        <sb-magnitude [value]="-1.3" [max]="4" style="width: 80px" />
        <sb-magnitude [value]="null" [max]="4" style="width: 80px" />
      </sb-control-row>
    </sb-panel>

    <!-- -- figures (v80 D4) ------------------------------------------------- -->
    <sb-section-head [heading]="'Figures'" [level]="2" />
    <sb-figure-strip>
      <sb-figure label="Expectancy" [value]="0.21" unit="R" tone="pnl" sub="n = 184 closed" />
      <sb-figure label="Win rate" [value]="54.2" unit="%" [decimals]="1" />
      <sb-figure label="Max drawdown" [value]="-6.4" unit="%" [decimals]="1" tone="pnl" />
      <sb-figure label="Portfolio heat" [value]="82" unit="%" [decimals]="0" tone="caution" />
      <sb-figure label="Balance" [value]="null" sub="awaiting broker sync" />
    </sb-figure-strip>

    <!-- -- panel grid (v80 D4) ---------------------------------------------- -->
    <sb-section-head [heading]="'Panel grid'" [level]="2" />
    <sb-panel-grid track="narrow">
      @for (n of [1, 2, 3, 4]; track n) {
        <sb-panel [heading]="'Narrow track ' + n"><p class="sb-help">220px minimum</p></sb-panel>
      }
    </sb-panel-grid>
    <sb-panel-grid track="wide">
      @for (n of [1, 2, 3]; track n) {
        <sb-panel [heading]="'Wide track ' + n"><p class="sb-help">320px minimum</p></sb-panel>
      }
    </sb-panel-grid>

    <sb-section-head [heading]="'Metrics and charts'" [level]="2" />
    <sb-panel>
      <p class="sb-help">sb-metric-card and sb-metric-chip are deprecated (v80 D4): use sb-figure.</p>
      <sb-control-row>
        <sb-metric-card label="Expectancy" [value]="0.21" unit="R" [tone]="'pnl'" />
        <!-- A refetch in flight: the last figure stays, dimmed, with the ring in the corner;
             hover shows the card's tooltip. -->
        <sb-metric-card label="Updating" [value]="0.21" unit="R" [tone]="'pnl'" [loading]="true"
                        description="A figure being refetched keeps its last value, dimmed, with a ring." />
        <sb-spinner label="Loading" />
        <sb-load-bar label="Loading the gallery" style="width: 8rem" />
        <!-- v253 attention: both stay empty until their condition holds (market closed; cues off screen). -->
        <sb-market-chip />
        <div #attentionDemo><sb-attention-count [scope]="attentionDemo" /></div>
        <sb-metric-chip label="Win rate" [value]="54.2" unit="%" [decimals]="1" />
      </sb-control-row>
      <sb-sparkline [points]="sparklinePoints" label="Trend" />
      <sb-histogram [bins]="histogramBins" unit="trades" />
      <sb-bar-list [rows]="barListRows" mode="signed" [format]="barListFormat" />
      <sb-donut [slices]="[{label: 'A', count: 3}, {label: 'B', count: 1}, {label: 'Absent', count: 0}]" />
      <sb-scatter [points]="[{x: .2, y: 2, tone: 'pos'}, {x: 1, y: .4, tone: 'neg'}]" xLabel="MAE (R)" yLabel="MFE (R)" />
      <sb-line-chart unit="Sample value" [series]="lineChartSeries" />
      <sb-time-series kind="area" [points]="timeSeriesEquity" [height]="160" label="Gallery equity curve" />
      <sb-time-series kind="baseline" [points]="timeSeriesDrawdown" valueFormat="r" [height]="120" label="Gallery drawdown in R" />
      <sb-exposure-strip [dates]="exposureDates" [bars]="exposureBars" />
      <sb-chart-container [loading]="false" [error]="null" [hasData]="true" [height]="200" caption="AAPL -- daily">
        <sb-trade-chart [data]="null" />
      </sb-chart-container>
    </sb-panel>

    <!-- -- v85 shared primitives (R2-01..R2-06) --------------------------------- -->
    <sb-section-head [heading]="'v85 primitives'" [level]="2" />
    <sb-panel>
      <!-- v179 §3.3: the one stat tile -- label, value, secondary, N=, hint,
           stacked and left-aligned -- in an auto-fit grid whose rows share
           one height. -->
      <div class="stat-grid">
        <sb-stat-tile label="Win rate" [value]="'68%'" [sample]="412" />
        <sb-stat-tile label="Payoff ratio" [value]="'1.80'" [sample]="7" tone="pos" />
        <sb-stat-tile label="Expectancy" [value]="null" />
        <sb-stat-tile label="Net P&L" [value]="'+1,240.00 €'" secondary="+12.4R" [sample]="412" tone="pos" hint="Pre-tax, paper trades." />
      </div>
      <!-- v186 D3: tiles inside a panel go in a strip -- hairlines between
           them, no frame of their own. Five in four columns: the last row
           is incomplete and shows no stray rule. -->
      <sb-stat-strip [cols]="4">
        <sb-stat-tile label="Win rate" [value]="'68%'" [sample]="412" />
        <sb-stat-tile label="Payoff ratio" [value]="'1.80'" [sample]="7" tone="pos" />
        <sb-stat-tile label="Expectancy" [value]="null" />
        <sb-stat-tile label="Net P&L" [value]="'+1,240.00 €'" secondary="+12.4R" [sample]="412" tone="pos" />
        <sb-stat-tile label="Max drawdown" [value]="'−4.2R'" tone="neg" />
      </sb-stat-strip>
      <sb-gauge label="Heat utilisation" [value]="62" caption="cap 100%" />
      <sb-gauge label="Heat utilisation (over limit)" [value]="130" />
      <sb-matrix [labels]="matrixLabels" [values]="matrixValues" [clusters]="[['AAPL', 'MSFT']]" />
      <sb-timeline [items]="timelineItems" />
      <sb-freshness [at]="'2026-09-11T14:29:30Z'" [now]="null" />
      <span class="num">187.42 <sb-age-hint [ageS]="42" [windowS]="15" /></span>
      <!-- v201: the live-value cell -- value + age, refreshing, failed, never priced. -->
      <sb-market-value [asOf]="marketAsOf">187.42</sb-market-value>
      <sb-market-value [asOf]="marketAsOf" [refreshing]="true">187.42</sb-market-value>
      <sb-market-value [asOf]="marketAsOf" error="no quote">187.42</sb-market-value>
      <sb-market-value [asOf]="null" [refreshing]="true">187.42</sb-market-value>
      <sb-market-value [asOf]="'2026-10-30T19:59:58Z'">187.42</sb-market-value>
      <div class="snapshot-example">
        <div sbGallerySnapshotSession="regular">
          <sb-market-value kind="snapshot" [computedAt]="snapshotDemoAt">$1,200</sb-market-value>
        </div>
        <div sbGallerySnapshotSession="regular">
          <sb-market-value kind="snapshot" [computedAt]="snapshotDemoAt" [staleInputs]="true">
            $1,200
          </sb-market-value>
        </div>
        <div sbGallerySnapshotSession="closed">
          <sb-market-value kind="snapshot" [computedAt]="snapshotDemoAt">$1,200</sb-market-value>
        </div>
        <div>{{ snapshotLowerBound }}</div>
        <div>
          <div class="num">$1,200</div>
          <sb-pnl-basis />
        </div>
      </div>
      <sb-incomplete-note [missing]="2" />
      <sb-market-refresh [symbols]="['AAPL', 'MSFT']" />
      <!-- v249: the "as of" line of a page served from page memory, in both states.
           Retry on the failed one turns it back to updating. -->
      <div sbGalleryServedMark="updating" data-demo="as-of-updating"><sb-as-of-mark /></div>
      <div sbGalleryServedMark="failed" data-demo="as-of-failed"><sb-as-of-mark /></div>
      <sb-control-bar [activeCount]="2">
        <button filters sb-button variant="ghost" type="button">Open</button>
        <sb-select scope label="Range" placeholder="YTD" [options]="selectOptions" />
      </sb-control-bar>
      <sb-field label="Opened" size="auto">
        <sb-date-range [from]="'2026-01-01'" [to]="'2026-09-12'" [presets]="true" />
      </sb-field>
      <sb-field label="Strategy" size="m">
        <sb-select ariaLabel="Strategy" placeholder="All" [options]="selectOptions" />
      </sb-field>
    </sb-panel>

    <!-- -- charts -- one shared chrome (v54 D5) -------------------------------- -->
    <sb-section-head [heading]="'Charts'" [level]="2" />
    <p class="section-help">
      The same eight-point series, drawn four ways. Not every chart draws every
      chrome element -- the sparkline deliberately has none (axis, grid, ticks and
      tooltip all read as noise at that size), the histogram draws no axis or grid
      line -- but wherever an element IS drawn, it reads from the same
      CHART_CHROME tokens: axis/tooltip border <code>--border-strong</code>, grid
      <code>--border</code>, tick text <code>--text-micro</code> (in
      <code>--text-muted</code>; the line chart's ticks and unit in
      <code>--text-secondary</code>), tooltip surface <code>--surface-overlay</code>.
      The trade chart and the line chart draw all four.
    </p>
    <sb-panel heading="Sparkline (no chrome by design)">
      <sb-sparkline [points]="chartComparisonSeries" label="Comparison series" />
    </sb-panel>
    <sb-panel heading="Histogram (bin labels as axis text; counts stay body text)">
      <sb-histogram [bins]="chartComparisonBins" unit="trades" />
    </sb-panel>
    <sb-panel heading="Line chart (axes, unit and tooltip)">
      <sb-line-chart unit="Sample value" [series]="chartComparisonLineSeries" />
    </sb-panel>
    <sb-panel heading="Trade chart (axis, grid, tick text and tooltip)">
      <sb-chart-toolbar [chartKey]="'gallery'" [layers]="galleryLayers" [ranges]="galleryRanges" range="6M" />
      <sb-chart-container [loading]="false" [error]="null" [hasData]="true" [height]="200" caption="Comparison series -- OHLCV, not the raw closes the other three panels show">
        <sb-trade-chart [data]="chartComparisonTradeData" [chartKey]="'gallery'" />
      </sb-chart-container>
    </sb-panel>
    <sb-panel heading="Chart info strip, crosshair card and R ruler">
      <sb-chart-info-strip [fields]="demoCrosshair" planStrip="E 100.00 0R · SL 96.00 −1R · TP1 108.00 +2R · TP2 112.00 +3R" />
      <div class="chart-card-demo">
        <sb-chart-card [fields]="demoCrosshair" [x]="0" [y]="60" />
      </div>
      <sb-r-ruler [geometry]="demoRuler" />
    </sb-panel>
    <sb-panel heading="Live price pill">
      <div class="live-pill-demo"><sb-live-pill [state]="demoLivePill" [price]="151.02" [y]="16" /></div>
    </sb-panel>

    <sb-panel heading="Daily R heatmap">
      <sb-daily-r-heatmap [days]="demoDailyR" [closingDays]="demoDailyR.length" label="Daily R, sample days"
        (daySelected)="demoDay.set($event)" />
      <sb-daily-r-day-panel [day]="demoDay()" (closed)="demoDay.set(null)" />
    </sb-panel>

    <sb-panel heading="Chart fullscreen">
      <button sb-button type="button" (click)="chartFullscreenOpen.set(true)">Open fullscreen</button>
      <sb-chart-fullscreen [(open)]="chartFullscreenOpen" label="AAPL -- daily">
        <ng-template><p>Toolbar row</p><p>Chart row</p></ng-template>
      </sb-chart-fullscreen>
    </sb-panel>

    <!-- -- v94 analytics workspace primitives ----------------------------------- -->
    <sb-section-head [heading]="'Analytics primitives (v94)'" [level]="2" />
    <sb-panel heading="Panel header, panel error and share bar">
      <sb-panel-header title="Sample panel" [n]="128" hint="Definition text for this metric." [tableable]="true" total="42 rows" />
      <sb-panel-error message="Request timed out" />
      <sb-share-bar label="Win / loss" [segments]="shareBarSegments" />
    </sb-panel>
    <sb-panel heading="Guide link (v236)">
      <p>The "?" link points at a guide chapter heading: <sb-guide-link target="what-it-is" /></p>
    </sb-panel>
    <sb-panel heading="Excursion estimate marker (v228)">
      <sb-excursion-est />
    </sb-panel>
    <sb-panel heading="Chart tooltip (static demo state)">
      <div class="tooltip-demo">
        <sb-chart-tooltip [state]="chartTooltipState" [hostWidth]="320" />
      </div>
    </sb-panel>
    <sb-panel heading="Dot plot -- ExpR against sample size, with a withheld floor">
      <sb-dot-plot [points]="dotPlotPoints" [floor]="20" />
    </sb-panel>
    <sb-panel heading="Heat grid -- ExpR by horizon x strategy">
      <sb-heat-grid [rows]="heatGridRows" [cols]="heatGridCols" [cells]="heatGridCells" />
    </sb-panel>
    <sb-panel heading="Small multiples -- one pane per strategy">
      <sb-small-multiples unit="Cumulative R" [panes]="smallMultiplesPanes" />
    </sb-panel>
    <sb-panel heading="Strip plot -- hold time by outcome">
      <sb-strip-plot [groups]="stripPlotGroups" unit="days held" />
    </sb-panel>
    <sb-panel heading="Waterfall -- contribution to total ExpR">
      <sb-waterfall [steps]="waterfallSteps" unit="ExpR (R)" />
    </sb-panel>

    <!-- -- icons -------------------------------------------------------------- -->
    <sb-section-head [heading]="'Icons'" [level]="2" />
    <sb-panel>
      @for (size of iconSizes; track size) {
        <div class="icon-set">
          @for (name of iconNames; track name) {
            <sb-icon [name]="name" [size]="size" />
          }
        </div>
      }
    </sb-panel>

    <!-- -- lifecycle diagram ---------------------------------------------------- -->
    <sb-section-head [heading]="'Plan lifecycle'" [level]="2" />
    <sb-panel>
      <sb-plan-lifecycle-diagram />
    </sb-panel>

    <!-- -- table, pagination, column picker --------------------------------------- -->
    <sb-section-head [heading]="'Table, pagination, column picker'" [level]="2" />
    <sb-panel>
      <sb-column-picker
        tableId="gallery-demo"
        [columns]="pickableColumns"
        [defaults]="['ticker', 'pnl']"
        [visible]="['ticker', 'pnl']"
        density="full"
      />
      <sb-data-table
        [rows]="tableRows"
        [columns]="tableColumns"
        [visible]="['ticker', 'pnl']"
        [rowKey]="rowKey"
      />
      <sb-pagination [pagination]="pageSpec" />
    </sb-panel>

    <!-- -- v95: content priority -- four states forced via viewportAt, ------
         the gallery's job is to show them, not to make the reader resize. -->
    <!-- -- v179: compact rows and the row drawer, forced via cardsAt ------- -->
    <sb-section-head [heading]="'Compact rows and row drawer (v179)'" [level]="2" />
    <sb-panel heading="Phone table -- spec §3.1" [flush]="true" class="compact-demo">
      <p class="section-help">
        Below 640px a table that declares compact slots shows each row as two
        lines; a tap opens every other column in a drawer.
      </p>
      <sb-data-table
        [rows]="tableRows"
        [columns]="compactColumns"
        [visible]="['ticker', 'pnl', 'note', 'outcome']"
        [rowKey]="rowKey"
        [cardsAt]="true"
        phoneTap="drawer"
      />
    </sb-panel>

    <!-- -- v277 §2.6: rows and tabs change in place; the ids stay for the demo's spec. -------- -->
    <sb-section-head [heading]="'Rows and tabs (v277)'" [level]="2" />
    <sb-panel heading="Rows appear and leave at once -- spec v277 §2.6" id="motion-demo">
      <p class="section-help">
        A new row appears on top and a removed row goes, at once: nothing slides, sweeps or folds.
        The row's cue and the price flash say what changed.
      </p>
      <sb-control-row>
        <button sb-button variant="secondary" type="button" data-demo="add-row" (click)="addDemoRow()">Add row</button>
        <button
          sb-button
          variant="secondary"
          type="button"
          data-demo="remove-row"
          [disabled]="demoRows().length <= 1"
          (click)="removeDemoRow()"
        >Remove row</button>
      </sb-control-row>
      <sb-data-table
        [rows]="demoRows()"
        [columns]="tableColumns"
        [visible]="['ticker', 'pnl']"
        [rowKey]="rowKey"
        [fillPage]="false"
      />
      <sb-tab-bar [tabs]="demoTabs" [active]="demoTab()" (activeChange)="demoTab.set($event)" />
      <div data-demo-body>
        @switch (demoTab()) {
          @case ('history') {
            <p class="section-help" data-demo-panel="two">History: the body swaps in place; only the underline moved.</p>
          }
          @case ('notes') {
            <p class="section-help" data-demo-panel="three">Notes: nothing slides; the selected tab carries the state.</p>
          }
          @default {
            <p class="section-help" data-demo-panel="one">Positions: pick another tab and its content replaces this one at once.</p>
          }
        }
      </div>
    </sb-panel>

    <sb-section-head [heading]="'Content priority (v95)'" [level]="2" />
    <sb-panel heading="Toolbar sheet -- spec §4.2">
      <p class="section-help">
        A control below its declared floor moves into a labelled sheet
        instead of stacking or disappearing.
      </p>
      <sb-toolbar [controls]="priorityToolbarControls" [viewportAt]="'xs'">
        <button slot="always" sb-button variant="secondary" type="button">Always inline</button>
        <button slot="demoted" sb-button variant="secondary" type="button">Demoted below lg</button>
      </sb-toolbar>
    </sb-panel>

    <sb-panel heading="Toolbar filters -- More filters (n), removable chips, N active and Clear all (v277 §2.3)">
      <p class="section-help">
        A hidden filter that is on shows as a chip under the row; removing the
        chip turns it off. "N active" and Clear all end the row whenever any
        filter is on, inline or hidden.
      </p>
      <sb-toolbar
        [controls]="filterDemoControls()"
        [viewportAt]="'xs'"
        [activeTotal]="filterDemoActive()"
        (removed)="removeFilterDemo($event)"
        (clearedAll)="filterDemo.set({})"
      >
        <sb-field slot="ticker" label="Ticker" size="l">
          <sb-text-input placeholder="AAPL" [value]="filterDemo()['ticker'] ?? ''" />
        </sb-field>
        <sb-field slot="strategy" label="Strategy" size="m">
          <sb-text-input placeholder="RSI" [value]="filterDemo()['strategy'] ?? ''" />
        </sb-field>
        <sb-field slot="horizon" label="Horizon" size="s">
          <sb-text-input placeholder="4w" [value]="filterDemo()['horizon'] ?? ''" />
        </sb-field>
      </sb-toolbar>
      <button sb-button variant="ghost" type="button" (click)="filterDemo.set(filterDemoDefaults)">Turn the demo filters back on</button>
    </sb-panel>

    <sb-panel
      heading="Collapsed panel digest -- spec §4.3"
      [inlineFrom]="'lg'"
      [viewportAt]="'xs'"
      digest="3 open, 1.2% heat, no alerts"
    >
      <p class="section-help">
        Below its floor, the panel's body collapses behind the one-line
        digest above; the toggle expands it back.
      </p>
    </sb-panel>

    <sb-panel
      heading="Force-expanded panel -- spec §5 guard 2"
      [inlineFrom]="'lg'"
      [viewportAt]="'xs'"
      digest="3 open, 1.2% heat, no alerts"
      problem="Data is 6 hours stale -- the last refresh failed"
    >
      <p class="section-help">
        A digest and a floor are not enough to collapse this panel: a
        problem forces it open and says why, every time.
      </p>
    </sb-panel>

    <sb-panel heading="Row detail -- spec §4.1" [flush]="true">
      <p class="section-help">
        P&amp;L is demoted below lg; its value moves into a labelled row
        detail instead of a hidden column.
      </p>
      <sb-data-table
        [rows]="tableRows"
        [columns]="priorityColumns"
        [visible]="['ticker', 'pnl']"
        [rowKey]="rowKey"
        [viewportAt]="'xs'"
      />
    </sb-panel>

    <!-- -- v80 D6: both registers, and one row per table cell contract -------
         The cell templates come first: contractColumns() reads them through
         viewChild, and the table below must find them resolved. -->
    <ng-template #directionCell let-row><sb-direction-arrow [direction]="row.direction" /></ng-template>
    <ng-template #planCell let-row>
      <sb-plan-cell [entry]="row.entry" [target]="row.target" [stop]="row.stop" [trigger]="row.trigger" />
    </ng-template>
    <ng-template #pnlCell let-row><sb-pnl-cell [pct]="row.pnlPct" [amount]="row.pnlAmount" currency="€" /></ng-template>
    <ng-template #confidenceCell let-row><sb-confidence-cell [level]="row.level" [score]="row.score" /></ng-template>

    <sb-section-head [heading]="'Both registers, and the table cell contracts'" [level]="2" />
    <p class="sb-help">
      The same strip and table in each density. The rows follow the cell contracts: direction is
      one triangle; the plan is one column, entry → target / stop; P&L carries percent and amount;
      confidence is text; Held always shows minutes.
    </p>
    @for (register of registers; track register) {
      <div class="register-demo" [class]="register">
        <h3 class="sb-label">{{ register }}</h3>
        <sb-figure-strip>
          <sb-figure label="Open P&L" [value]="1.84" unit="%" tone="pnl" />
          <sb-figure label="Open risk" [value]="2.1" unit="R" />
          <sb-figure label="Heat" [value]="64" unit="%" [decimals]="0" tone="caution" />
        </sb-figure-strip>
        <sb-panel heading="Positions" [flush]="true">
          <sb-data-table
            class="cell-contracts"
            [rows]="contractRows"
            [columns]="contractColumns()"
            [visible]="contractVisible"
            [rowKey]="contractKey"
          />
        </sb-panel>
      </div>
    }

    <!-- -- v54 _5: accessibility and motion ---------------------------------------- -->
    <sb-section-head [heading]="'Accessibility and motion'" [level]="2" />
    <sb-panel heading="[sbFlash] -- motion that means something">
      <p class="section-help">
        Fires only when the bound value actually changes -- not on first
        render, not on a re-render reporting the same number.
      </p>
      <sb-control-row>
        <button sb-button variant="secondary" type="button" (click)="bumpFlashDemo()">
          Change the value
        </button>
        <span class="num flash-demo" [sbFlash]="flashDemo()">{{ fmtSigned(flashDemo()) }}</span>
      </sb-control-row>
    </sb-panel>

    <sb-panel heading="One live region per workspace">
      <p class="section-help">
        sb-async's one polite live region, carrying a caller-supplied summary
        rather than a running commentary.
      </p>
      <sb-control-row>
        <button sb-button variant="secondary" type="button" (click)="bumpAnnounceDemo()">
          Push an update
        </button>
      </sb-control-row>
      <sb-async
        [loading]="false"
        [error]="null"
        [empty]="false"
        emptyReason="no-data-yet"
        emptyTitle="unused"
        emptyWhen="Never shown: this demo is never empty."
        shape="panel"
        [announce]="announceDemo() > 0 ? announceDemo() + ' update(s) announced' : null"
      >
        <p class="section-help">
          A screen reader hears "{{ announceDemo() }} update(s) announced" once
          per push, politely -- never once per cell.
        </p>
      </sb-async>
    </sb-panel>

    <sb-panel heading="Focus trap (drawer and dialog)">
      <p class="section-help">
        Tab wraps within the panel; closing returns focus to whatever opened
        it. The plain sb-drawer demo above already carries this -- this is
        a second, self-contained instance for this section.
      </p>
      <sb-control-row>
        <button sb-button variant="secondary" type="button" (click)="a11yDrawerOpen.set(true)">
          Open focus-trap demo
        </button>
      </sb-control-row>
      <sb-drawer
        [open]="a11yDrawerOpen()"
        heading="Focus trap demo"
        (closed)="a11yDrawerOpen.set(false)"
      >
        <p>Tab cycles between the two buttons below and back; Escape or Close
           returns focus to the button that opened this panel.</p>
        <sb-control-row>
          <button sb-button type="button">First</button>
          <button sb-button type="button">Last</button>
        </sb-control-row>
      </sb-drawer>
    </sb-panel>
      </div>

      <!-- The secondary grid: one column, two from 1440px. -->
      <sb-panel page-secondary heading="Secondary panel">
        <p class="sb-help">Supporting panels sit here, after the primary one: one column below 1440px, two from it.</p>
      </sb-panel>
      <sb-panel page-secondary heading="Secondary panel, second column">
        <p class="sb-help">An empty slot takes no space, so a page without secondary panels shows no gap.</p>
      </sb-panel>

      <sb-confirm-dialog
        [open]="headerConfirmOpen()"
        title="Clear the demo log?"
        [requireHold]="true"
        consequence="Nothing is cleared: this is the gallery's demo of a header action."
        confirmLabel="Clear"
        (confirmed)="headerConfirmOpen.set(false)"
        (cancelled)="headerConfirmOpen.set(false)"
      />
      <sb-confirm-dialog
        [open]="haltConfirmOpen()"
        title="Halt trading?"
        [requireHold]="true"
        consequence="Demo only. On Risk this stops every new plan until it is re-armed."
        confirmLabel="Halt"
        dangerVariant="danger"
        (confirmed)="haltConfirmOpen.set(false)"
        (cancelled)="haltConfirmOpen.set(false)"
      />
      <sb-confirm-dialog
        [open]="quietConfirmOpen()"
        title="Delete this demo row?"
        [requireHold]="true"
        consequence="Demo only. Housekeeping confirms in the quiet style."
        confirmLabel="Delete"
        (confirmed)="quietConfirmOpen.set(false)"
        (cancelled)="quietConfirmOpen.set(false)"
      />
    </sb-page>
  `,
  styleUrl: './gallery.component.scss',
})
export class Gallery {
  protected readonly galleryLayers: readonly ChartLayer[] = ['plan', 'rsi'];
  protected readonly galleryRanges = CHART_RANGES;
  protected readonly demoCrosshair: CrosshairFields = {
    date: 'Wed 11 Nov 2026', holdDay: 8, holdTotal: 12,
    open: 103, high: 105.5, low: 102.25, close: 104.8, rFromEntry: 1.2, toTargetPct: 3.1,
  };
  protected readonly demoDailyR: DailyRDay[] = [
    { date: '2026-11-02', r: 1.4, n: 2, trades: [
      { trade_id: 'demo-1', ticker: 'AAPL', strategy: 'RSI', r: 2.1 },
      { trade_id: 'demo-2', ticker: 'MSFT', strategy: 'Fibonacci', r: -0.7 }] },
    { date: '2026-11-03', r: -1, n: 1, trades: [{ trade_id: 'demo-3', ticker: 'NVDA', strategy: 'RSI', r: -1 }] },
    { date: '2026-11-05', r: 0.6, n: 1, trades: [{ trade_id: 'demo-4', ticker: 'AMD', strategy: 'Support/Resistance', r: 0.6 }] },
  ];
  protected readonly demoDay = signal<DailyRDay | null>(null);
  protected readonly demoLivePill: LivePillState = { text: '151.02', arrow: 'up', state: 'live', chip: null };
  protected readonly demoRuler: RulerGeometry = {
    ticks: [
      { r: -1, pct: 0, label: '−1R' }, { r: 0, pct: 25, label: '0R' },
      { r: 2, pct: 75, label: '+2R' }, { r: 3, pct: 100, label: '+3R' },
    ],
    dot: { pct: 55, r: 1.2, overflow: null, label: '+1.2R' },
  };
  protected readonly splitIds = signal<readonly string[]>(['AAPL', 'PLTR']);
  protected readonly splitSelection = new SelectionModel(this.splitIds);
  protected readonly splitShare = signal(SPLIT_DEFAULT);

  protected readonly buttonVariants: ButtonVariant[] = [
    'primary', 'secondary', 'danger', 'danger-quiet', 'ghost', 'icon', 'danger-icon', 'link',
  ];

  protected readonly textInputTypes: ('text' | 'search' | 'number' | 'password' | 'date')[] = [
    'text', 'search', 'number', 'password', 'date',
  ];

  protected readonly selectOptions: SelectOption[] = [
    { value: 'a', label: 'Option A' },
    { value: 'b', label: 'Option B' },
  ];

  protected readonly chipTones: ChipTone[] = ['neutral', 'good', 'warn', 'info', 'q1', 'q2', 'q3', 'q4', 'q5'];

  protected readonly filterChips: FilterChip[] = [
    { value: 'open', label: 'Open', count: 3 },
    { value: 'closed', label: 'Closed', count: 12 },
  ];

  /** Seven tabs, so the narrow copy overflows and shows its edge fade. */
  protected readonly tabs: Tab[] = [
    { id: 'plans', label: 'Plans' },
    { id: 'strategies', label: 'Strategies' },
    { id: 'exits', label: 'Exits' },
    { id: 'regimes', label: 'Regimes' },
    { id: 'calibration', label: 'Calibration' },
    { id: 'heatmap', label: 'Heatmap' },
    { id: 'tuning', label: 'Tuning' },
  ];
  protected readonly activeTab = signal('plans');

  protected readonly drawerOpen = signal(false);
  protected readonly chartFullscreenOpen = signal(false);
  protected readonly confirmOpen = signal(false);

  /** v195 §5.1: the sb-page demos -- the header action, the scope bar and
   *  the KPI strip, built from the same rules the workspaces follow. */
  protected readonly headerConfirmOpen = signal(false);
  protected readonly haltConfirmOpen = signal(false);
  private readonly toasts = inject(ToastService);

  /** One info toast, nothing written: the layout audit holds its opening half-way (v277 §2.6). */
  protected showDemoToast(): void {
    this.toasts.show(GALLERY_TOAST, 'info');
  }

  protected readonly quietConfirmOpen = signal(false);
  protected readonly scopeOptions: SegmentOption[] = [
    { value: 'all', label: 'All' },
    { value: 'long', label: 'Long' },
    { value: 'short', label: 'Short' },
  ];
  protected readonly scopeValue = signal('all');
  protected readonly perfAbout = `Demo figures. ${PERFORMANCE_CAVEAT}`;
  protected readonly openRisk = riskUnits(1.42, 100_000, '$');

  /* -- v80 D4 / D6 ---------------------------------------------------------- */

  protected readonly segmentOptions: SegmentOption[] = [
    { value: 'open', label: 'Open', count: 4 },
    { value: 'partial', label: 'Partial', count: 2 },
    { value: 'closed', label: 'Closed', count: 31 },
  ];
  protected readonly segmentValue = signal('open');
  protected readonly rangeOptions: SegmentOption[] = ['1D', '1W', '1M', '3M', '6M', 'YTD', '1Y', '2Y', '5Y', 'All']
    .map((range) => ({ value: range, label: range }));
  protected readonly rangeValue = signal('1M');

  protected readonly statuses = ['PENDING', 'ACTIVE', 'PARTIAL', 'CLOSED'];
  protected readonly registers = ['register-presentation', 'register-instrument'];

  /* -- v54 _5: accessibility and motion -------------------------------- */

  protected readonly flashDemo = signal(0);
  /** Alternates the sign so every click is a real change -- sbFlash ignores
   *  a re-render that reports the same value. */
  protected bumpFlashDemo(): void {
    this.flashDemo.update((v) => (v <= 0 ? v + 1 : -v));
  }

  protected readonly announceDemo = signal(0);
  protected bumpAnnounceDemo(): void {
    this.announceDemo.update((v) => v + 1);
  }

  protected readonly a11yDrawerOpen = signal(false);

  /* -- numerics (v54 Task 29) -- one row per case format.ts's own docstring
   * names: a missing value renders as an em dash, never as zero and never
   * as blank, and the two must stay visibly different from each other. */
  protected fmtNum = num;
  protected fmtPct = pct;
  protected fmtR = rMultiple;
  protected fmtSigned = signed;
  protected fmtMoney = (value: number | null) => money(value, 'USD');
  /** v194 A4: the demo hint follows the copy rule it demonstrates -- the
   *  book is gross of costs, so "after costs" was a false basis. */
  protected readonly expectancyHint = `Average R per closed trade, pooled across strategies. ${PERFORMANCE_CAVEAT}`;
  protected readonly numericCases: { label: string; value: number | null }[] = [
    { label: 'Positive', value: 2.15 },
    { label: 'Negative', value: -2.15 },
    { label: 'Zero', value: 0 },
    { label: 'Absent', value: null },
  ];

  protected readonly asyncDemo = signal<AsyncDemo>('content');
  protected readonly asyncDemoOptions: SegmentOption[] = [...ASYNC_DEMOS];

  /** sb-segmented emits a string; only a listed state is taken. */
  protected setAsyncDemo(value: string): void {
    const option = ASYNC_DEMOS.find((o) => o.value === value);
    if (option) this.asyncDemo.set(option.value as AsyncDemo);
  }
  protected readonly asyncEmptyReason = signal<AsyncEmptyReason>('no-data-yet');

  protected readonly statusCellRow: StatusCellRow = {
    status: 'ACTIVE', direction: 'bullish', entry: 100, stop_loss: 96, risk_stop: 96, target: 110,
    current_price: 105, price_kind: 'live', progress_band: 'toward_target', current_price_stale: false, r_multiple: 1.25,
  };

  /** v277 §2.4: every case the ladder is tested for, long and short. */
  protected readonly ladderDemos: { label: string; geometry: LadderGeometry; liveR: number | null }[] = [
    { label: 'Long, between', geometry: ladderGeometry(LADDER_LONG, 103, 'live'), liveR: 0.75 },
    { label: 'Short, between', geometry: ladderGeometry(LADDER_SHORT, 97, 'live'), liveR: 0.75 },
    { label: 'Past stop', geometry: ladderGeometry(LADDER_LONG, 94, 'live'), liveR: -1.5 },
    { label: 'Past target', geometry: ladderGeometry(LADDER_LONG, 112, 'live'), liveR: 3 },
    { label: 'Stop moved', geometry: ladderGeometry({ ...LADDER_LONG, status: 'PARTIAL', stop_loss: 100 }, 105, 'live'), liveR: 1.25 },
    {
      label: 'Trailing runner',
      geometry: ladderGeometry({ ...LADDER_LONG, status: 'PARTIAL', bar_kind: 'trailing', stop_loss: 104, runner_best: 112 }, 108, 'live'),
      liveR: null,
    },
    { label: 'Previous close', geometry: ladderGeometry(LADDER_LONG, 103, 'prev_close'), liveR: null },
    { label: 'No price', geometry: ladderGeometry(LADDER_LONG, null, 'live'), liveR: null },
  ];

  protected readonly positionPriceRows: PositionPriceRow[] = [
    { status: 'ACTIVE', current_price: 131.07, price_kind: 'live', price_as_of: '2026-11-25T14:46:00Z' },
    { status: 'ACTIVE', current_price: 1234.56, price_kind: 'prev_close', last_close_date: '2026-11-24' },
    { status: 'PENDING', current_price: null, last_close: 88.2, last_close_date: '2026-11-24' },
    { status: 'ACTIVE', current_price: null },
  ];

  protected readonly sparklinePoints = [1, 3, 2, 5, 4, 6, 5, 7];
  protected readonly histogramBins: HistogramBin[] = [
    { label: '-2R', count: 3 },
    { label: '-1R', count: 8 },
    { label: '0R', count: 2 },
    { label: '+1R', count: 12 },
    { label: '+2R', count: 6 },
  ];
  /** v89 -- sb-bar-list, added by UA13, never demoed here. */
  protected readonly barListRows: BarRow[] = [
    { label: 'Long', value: 58.3, n: 42 },
    { label: 'Short', value: -12.1, n: 9 },
    { label: 'Flat', value: null, n: 4, withheld: true },
  ];
  protected readonly barListFormat = (value: number) => `${value.toFixed(1)}%`;
  /** v246 §A3: sb-time-series, an equity area and a drawdown baseline on the same days. */
  protected readonly timeSeriesEquity: TimeSeriesPoint[] = [
    { time: '2026-09-01', value: 0 }, { time: '2026-09-02', value: 180 }, { time: '2026-09-03', value: 95 },
    { time: '2026-09-04', value: 260 }, { time: '2026-09-07', value: 210 },
  ];
  protected readonly timeSeriesDrawdown: TimeSeriesPoint[] = [
    { time: '2026-09-01', value: 0 }, { time: '2026-09-02', value: 0 }, { time: '2026-09-03', value: -0.85 },
    { time: '2026-09-04', value: 0 }, { time: '2026-09-07', value: -0.5 },
  ];

  protected readonly lineChartSeries: LineChartSeries[] = [
    {
      name: 'Equity',
      points: [
        { date: '2026-01-01', value: 0 },
        { date: '2026-02-01', value: 0.3 },
        { date: '2026-03-01', value: 0.2 },
        { date: '2026-04-01', value: 0.6 },
      ],
    },
  ];

  protected readonly exposureDates = ['2026-01-01', '2026-02-01', '2026-03-01'];
  protected readonly exposureBars = [
    { date: '2026-01-01', pct: 30, approx: false },
    { date: '2026-02-01', pct: 55, approx: true },
    { date: '2026-03-01', pct: 40, approx: false },
  ];

  /** v85 R2-05 -- sb-timeline demo rows. */
  protected readonly timelineItems: TimelineItem[] = [
    { id: 'ui-2.14.0', title: 'v2.14.0', meta: 'UI · 22 Apr 2024', current: true },
    { id: 'ui-2.13.1', title: 'v2.13.1', meta: 'UI · 10 Apr 2024', current: false },
  ];

  /** v85 R2-04 -- sb-matrix demo. */
  protected readonly matrixLabels = ['AAPL', 'MSFT', 'XOM'];
  protected readonly snapshotDemoAt = SNAPSHOT_DEMO_AT;
  protected readonly snapshotLowerBound = lowerBoundLabel('$1,200', 2);
  protected readonly marketAsOf = new Date(Date.now() - 12_000).toISOString();
  protected readonly matrixValues: (number | null)[][] = [
    [1, 0.68, 0.12],
    [0.68, 1, null],
    [0.12, null, 1],
  ];

  /** v94 -- analytics workspace primitives, demoed together in one section. */
  protected readonly shareBarSegments: ShareSegment[] = [
    { label: 'Wins', count: 24, tone: 'pos' },
    { label: 'Losses', count: 16, tone: 'neg' },
  ];

  protected readonly chartTooltipState: HoverState = {
    x: 40, y: 20, title: 'AAPL · Mar 2026',
    rows: [
      { label: 'ExpR', value: '+0.42R', swatch: 'var(--accent)' },
      { label: 'trades', value: '18' },
    ],
  };

  protected readonly dotPlotPoints: DotPoint[] = [
    { label: 'RSI reversal', n: 42, value: 0.31 },
    { label: 'MACD cross', n: 8, value: null },
    { label: 'VWAP reclaim', n: 120, value: -0.08 },
  ];

  protected readonly heatGridRows = ['2w', '1m', '3m'];
  protected readonly heatGridCols = ['RSI', 'MACD', 'VWAP'];
  protected readonly heatGridCells: HeatCell[] = [
    { r: 0, c: 0, n: 40, value: 0.22 }, { r: 0, c: 1, n: 5, value: null }, { r: 0, c: 2, n: 60, value: -0.15 },
    { r: 1, c: 0, n: 30, value: 0.05 }, { r: 1, c: 1, n: 22, value: 0.31 }, { r: 1, c: 2, n: 15, value: null },
    { r: 2, c: 0, n: 50, value: -0.02 }, { r: 2, c: 1, n: 44, value: 0.18 }, { r: 2, c: 2, n: 33, value: 0.09 },
  ];

  protected readonly smallMultiplesPanes: MultiplePane[] = [
    { title: 'RSI reversal', n: 42, series: [{ name: 'RSI reversal', points: [
      { date: '2026-01-01', value: 0 }, { date: '2026-02-01', value: 0.2 }, { date: '2026-03-01', value: 0.31 },
    ] }] },
    { title: 'VWAP reclaim', n: 120, series: [{ name: 'VWAP reclaim', points: [
      { date: '2026-01-01', value: 0 }, { date: '2026-02-01', value: -0.05 }, { date: '2026-03-01', value: -0.08 },
    ] }] },
  ];

  protected readonly stripPlotGroups: StripGroup[] = [
    { label: 'Winners', tone: 'pos', values: [1, 2, 3.5, 2.2] },
    { label: 'Losers', tone: 'neg', values: [0.5, 1.2, 0.8] },
  ];

  protected readonly waterfallSteps: WaterfallStep[] = [
    { label: 'RSI reversal', value: 0.42, n: 42 },
    { label: 'MACD cross', value: -0.11, n: 8 },
    { label: 'VWAP reclaim', value: 0.18, n: 120 },
  ];

  /** v54 D5 -- Task 37's chrome-comparison section: the same eight-point
   *  series, shaped for each chart's own input contract, purely so their
   *  shared chrome (axis, grid, tick size/colour, tooltip) is directly
   *  comparable side by side. Not meant to be a meaningful reading of any
   *  one chart's data -- see chartComparisonBins in particular, which turns
   *  a price series into bins only for this reason. */
  protected readonly chartComparisonSeries = [102, 104, 103, 107, 105, 109, 108, 112];

  protected readonly chartComparisonBins: HistogramBin[] = [
    { label: 'Day 1', count: 102 },
    { label: 'Day 2', count: 104 },
    { label: 'Day 3', count: 103 },
    { label: 'Day 4', count: 107 },
    { label: 'Day 5', count: 105 },
    { label: 'Day 6', count: 109 },
    { label: 'Day 7', count: 108 },
    { label: 'Day 8', count: 112 },
  ];

  protected readonly chartComparisonLineSeries: LineChartSeries[] = [
    {
      name: 'Comparison',
      points: [
        { date: '2026-01-01', value: 102 },
        { date: '2026-01-02', value: 104 },
        { date: '2026-01-03', value: 103 },
        { date: '2026-01-04', value: 107 },
        { date: '2026-01-05', value: 105 },
        { date: '2026-01-06', value: 109 },
        { date: '2026-01-07', value: 108 },
        { date: '2026-01-08', value: 112 },
      ],
    },
  ];

  protected readonly chartComparisonTradeData: ChartResponse = {
    ticker: 'DEMO',
    ohlcv: [
      { t: 1767225600, o: 101, h: 103, l: 100, c: 102, v: 1000 },
      { t: 1767312000, o: 102, h: 105, l: 101, c: 104, v: 1200 },
      { t: 1767398400, o: 104, h: 105, l: 102, c: 103, v: 900 },
      { t: 1767484800, o: 103, h: 108, l: 102, c: 107, v: 1500 },
      { t: 1767571200, o: 107, h: 107, l: 104, c: 105, v: 1100 },
      { t: 1767657600, o: 105, h: 110, l: 104, c: 109, v: 1700 },
      { t: 1767744000, o: 109, h: 109, l: 106, c: 108, v: 1300 },
      { t: 1767830400, o: 108, h: 113, l: 107, c: 112, v: 1600 },
    ],
    indicators: {},
    volume_profile: [],
    levels: null,
    overlays: [],
    notes: [],
    currency: '$',
  };

  /** Every name, so a new or redrawn icon is reviewed here the day it lands. */
  protected readonly iconNames: readonly IconName[] = ICON_NAMES;
  protected readonly iconSizes: readonly IconSize[] = [16, 20, 24];

  protected readonly tableRows: GalleryRow[] = [
    { id: '1', ticker: 'AAPL', pnl: 42 },
    { id: '2', ticker: 'MSFT', pnl: -18 },
  ];
  protected readonly tableColumns: ColumnDef<GalleryRow>[] = [
    { key: 'ticker', header: 'Ticker', value: (row) => row.ticker },
    { key: 'pnl', header: 'P&L', value: (row) => row.pnl },
  ];
  protected readonly rowKey = (row: GalleryRow) => row.id;
  /** v277 §2.6 demo: rows that appear on top and leave from the top. */
  protected readonly demoRows = signal<GalleryRow[]>([
    { id: 'm1', ticker: 'AAPL', pnl: 42 },
    { id: 'm2', ticker: 'MSFT', pnl: -18 },
    { id: 'm3', ticker: 'NVDA', pnl: 7 },
  ]);
  private demoAdded = 0;
  protected addDemoRow(): void {
    const ticker = DEMO_TICKERS[this.demoAdded % DEMO_TICKERS.length];
    this.demoAdded += 1;
    this.demoRows.update((rows) => [{ id: `m${3 + this.demoAdded}`, ticker, pnl: this.demoAdded * 5 }, ...rows]);
  }
  /** The top row leaves; the last row stays. */
  protected removeDemoRow(): void {
    this.demoRows.update((rows) => (rows.length > 1 ? rows.slice(1) : rows));
  }
  protected readonly demoTabs: Tab[] = [
    { id: 'positions', label: 'Positions' },
    { id: 'history', label: 'History' },
    { id: 'notes', label: 'Notes' },
  ];
  protected readonly demoTab = signal('positions');

  /** v95: same rows as tableColumns, with a declared floor so the row
   *  detail toggle has something to demonstrate. */
  protected readonly priorityColumns: ColumnDef<GalleryRow>[] = [
    { key: 'ticker', header: 'Ticker', value: (row) => row.ticker, inlineFrom: 'xs' },
    { key: 'pnl', header: 'P&L', value: (row) => row.pnl, inlineFrom: 'lg' },
  ];
  /** v179: the same rows, declared for the phone compact row. */
  protected readonly compactColumns: ColumnDef<GalleryRow>[] = [
    { key: 'ticker', header: 'Ticker', value: (row) => row.ticker, compact: { line: 1, order: 1 } },
    { key: 'pnl', header: 'P&L', value: (row) => row.pnl, numeric: true, compact: { line: 1, order: 2 } },
    { key: 'note', header: 'Note', value: () => 'Plan or price context', compact: { line: 2, order: 1 } },
    { key: 'outcome', header: 'Outcome', value: (row) => (row.pnl >= 0 ? 'Winner' : 'Loser') },
  ];
  protected readonly priorityToolbarControls: ToolbarControl[] = [
    { id: 'always', label: 'Always inline', inlineFrom: 'xs' },
    { id: 'demoted', label: 'Demoted below lg', inlineFrom: 'lg' },
  ];
  /** v277 §2.3 demo: the filters that are on, by control id. */
  protected readonly filterDemoDefaults: Readonly<Record<string, string>> = { ticker: 'AAPL', strategy: 'RSI', horizon: '4w' };
  protected readonly filterDemo = signal<Readonly<Record<string, string>>>(this.filterDemoDefaults);
  /** Ticker stays inline; Strategy and Horizon hide below lg, as on a phone. */
  protected readonly filterDemoControls = computed<ToolbarControl[]>(() => {
    const on = this.filterDemo();
    const control = (id: string, label: string, inlineFrom: Viewport): ToolbarControl => ({
      id, label, inlineFrom, active: id in on, chip: id in on ? `${label}: ${on[id]}` : null,
    });
    return [control('ticker', 'Ticker', 'xs'), control('strategy', 'Strategy', 'lg'), control('horizon', 'Horizon', 'lg')];
  });
  protected readonly filterDemoActive = computed(() => Object.keys(this.filterDemo()).length);
  protected removeFilterDemo(id: string): void {
    this.filterDemo.set(Object.fromEntries(Object.entries(this.filterDemo()).filter(([key]) => key !== id)));
  }
  protected readonly pickableColumns = [
    { key: 'ticker', header: 'Ticker' },
    { key: 'pnl', header: 'P&L' },
  ];
  protected readonly pageSpec: PageSpec = { total: 2, page: 1, perPage: 20 };

  protected readonly qualityTone = qualityTone;

  /* -- v80 D6: one table row per cell contract --------------------------------
   * The Held values are the four the contract names: 4d 2h 15m, 4d 0h 5m,
   * 3h 0m, 45m. MSFT has no amount (its cell drops the bracket); NVDA is a
   * PENDING plan: trigger underlined, nothing to price, no confidence yet. */
  private readonly directionCell = viewChild.required<TemplateRef<RowContext<ContractRow>>>('directionCell');
  private readonly planCell = viewChild.required<TemplateRef<RowContext<ContractRow>>>('planCell');
  private readonly pnlCell = viewChild.required<TemplateRef<RowContext<ContractRow>>>('pnlCell');
  private readonly confidenceCell = viewChild.required<TemplateRef<RowContext<ContractRow>>>('confidenceCell');

  protected readonly contractRows: ContractRow[] = [
    { id: 'c1', ticker: 'AAPL', direction: 'bullish', entry: 178, target: 195, stop: 170, trigger: null,
      pnlPct: 4.2, pnlAmount: 9.8, level: 4, score: 78, heldHours: 98.25 },
    { id: 'c2', ticker: 'TSLA', direction: 'bearish', entry: 250, target: 230, stop: 258, trigger: null,
      pnlPct: -1.35, pnlAmount: -6.1, level: 2, score: 41, heldHours: 96 + 5 / 60 },
    { id: 'c3', ticker: 'MSFT', direction: 'bullish', entry: 412, target: 440, stop: 401, trigger: null,
      pnlPct: 0.4, pnlAmount: null, level: 5, score: null, heldHours: 3 },
    { id: 'c4', ticker: 'NVDA', direction: 'bullish', entry: null, target: 48, stop: 40, trigger: 42.5,
      pnlPct: null, pnlAmount: null, level: null, score: null, heldHours: 0.75 },
  ];
  protected readonly contractVisible = ['ticker', 'direction', 'plan', 'pnl', 'confidence', 'held'];
  protected readonly contractKey = (row: ContractRow) => row.id;
  protected readonly contractColumns = computed<ColumnDef<ContractRow>[]>(() => [
    { key: 'ticker', header: 'Ticker', value: (row) => row.ticker, sortable: true },
    { key: 'direction', header: 'Dir', cell: this.directionCell() },
    { key: 'plan', header: 'Plan', cell: this.planCell() },
    { key: 'pnl', header: 'P&L', cell: this.pnlCell(), numeric: true, sortable: true },
    { key: 'confidence', header: 'Confidence', cell: this.confidenceCell() },
    { key: 'held', header: 'Held', value: (row) => held(row.heldHours), numeric: true },
  ]);
}
