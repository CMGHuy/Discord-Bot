import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { Params, Router } from '@angular/router';

import { AnalyticsUnit, BookScope } from '../../api/models';
import { IfAdminDirective } from '../../auth/if-admin.directive';
import { AnalyticsStore } from '../../stores/analytics.store';
import { SessionStore } from '../../stores/session.store';
import { Tab, TabBar } from '../../ui/layout';
import { TabSlide } from '../../ui/motion/tab-slide';
import { Page } from '../../ui/page';
import { ScopeBar, fxMissingOf } from './scope-bar';
import { scopeToQueryParams } from './scope-url';
import { BenchmarkTab } from './tabs/benchmark';
import { AttributionTab } from './tabs/attribution';
import { CancelsTab } from './tabs/cancels';
import { EdgeTab } from './tabs/edge';
import { ExecutionTab } from './tabs/execution';
import { OverviewTab } from './tabs/overview';
import { PartialsTab } from './tabs/partials';
import { PipelineTab } from './tabs/pipeline';
import { RthCfTab } from './tabs/rth-cf';
import { TuningTab } from './tabs/tuning';

/** The ten swing horizons, mirrored from
 *  `swingbot/core/market/strategy_types.py::HORIZONS`. Only a fallback: the
 *  heat grid's own payload carries the axis the server actually aggregated,
 *  and that is preferred, so a horizon added on the Python side shows up here
 *  without this list being touched. */
const FALLBACK_HORIZONS = ['2w', '4w', '2m', '3m', '4m', '5m', '6m', '7m', '8m', '9m'] as const;

export const ANALYTICS_TAB_LIST: readonly Tab[] = [
  { id: 'overview', label: 'Overview' }, { id: 'attribution', label: 'Attribution' },
  { id: 'execution', label: 'Execution' }, { id: 'edge', label: 'Edge' },
  { id: 'pipeline', label: 'Pipeline' }, { id: 'tuning', label: 'Tuning' },
  { id: 'partials', label: 'Partials' }, { id: 'cancels', label: 'Cancels' }, { id: 'rth-cf', label: '23h vs RTH' }, { id: 'benchmark', label: 'Benchmark' },
];

/** v207: Tuning runs tune jobs and saves proposals, an admin tool (spec
 *  Decision 3); a viewer gets the other nine, in the same order. */
export function visibleAnalyticsTabs(isAdmin: boolean): readonly Tab[] {
  return isAdmin ? ANALYTICS_TAB_LIST : ANALYTICS_TAB_LIST.filter((tab) => tab.id !== 'tuning');
}

/** Tabs whose route takes no scope (v267: the 23h-vs-RTH test is registered
 *  over the whole book). */
const UNSCOPED_TABS: ReadonlySet<string> = new Set(['cancels', 'rth-cf']);

/**
 * Analytics — ten tabs in the order a trader asks (spec v94 D1; v142 adds
 * Partials, v208 adds Benchmark last, v267 adds 23h vs RTH before it), one
 * scope bar above them (D2). This file is a shell: the tab strip and the bar (the page's scope bar since v195), and a
 * switch. Every panel lives in `tabs/`, so no file here grows back into the
 * 2,233-line component v94 replaced.
 */
@Component({
  selector: 'sb-analytics',
  changeDetection: ChangeDetectionStrategy.OnPush,
  // v54 D1: this workspace's bulk is tables (breakdown rows, the heat grid,
  // the registry, grid results) -- tight rows, more per screen -- so it
  // defaults to the instrument register. On the host (a static class, not a
  // template wrapper) because :host is the ancestor the register's three
  // variables need to reach, and it has to be set here rather than per tab:
  // the tabs are projected into this host, and a register declared six times
  // is six chances for two tabs to disagree about their own density.
  host: { class: 'register-instrument' },
  imports: [Page, TabBar, TabSlide, ScopeBar, OverviewTab, AttributionTab, ExecutionTab, EdgeTab, PipelineTab, TuningTab, PartialsTab, CancelsTab, RthCfTab, BenchmarkTab, IfAdminDirective],
  template: `
    <!-- v195 Phase 4: the route title is the page's one h1. The tab strip
         and the one scope bar are the page's scope (filters and tabs only);
         the open tab is the primary panel and owns its own panels. -->
    <sb-page>
      <div page-scope class="scope">
        <sb-tab-bar [tabs]="tabs()" [active]="store.tab()" (activeChange)="goToTab($event)" />
        @if (!unscoped()) {
        <sb-scope-bar
          [benchmark]="store.tab() === 'benchmark'" [scope]="store.scope()" [unit]="store.unit()" [n]="store.scopeN()"
          [allTimePanels]="store.allTimePanelCount()" [strategies]="strategyNames()"
          [horizons]="horizons()" [asOf]="store.asOf()" [fxMissing]="fxMissing()" [tuning]="store.tab() === 'tuning' && session.isAdmin()"
          (scopeChange)="onScope($event)" (unitChange)="onUnit($event)" (cleared)="store.clearScope()" />
        }
      </div>
      <!-- v256 §1: only the body slides; the strip and the scope bar stay put. -->
      <div page-primary class="tab-body" [sbTabSlide]="store.tab()" [slideOrder]="tabOrder()">
        @switch (store.tab()) {
          @case ('overview') { <sb-overview-tab /> }
          @case ('attribution') { <sb-attribution-tab /> }
          @case ('execution') { <sb-execution-tab /> }
          @case ('edge') { <sb-edge-tab /> }
          @case ('pipeline') { <sb-pipeline-tab /> }
          @case ('tuning') { <sb-tuning-tab *sbIfAdmin /> }
          @case ('partials') { <sb-partials-tab /> }
          @case ('cancels') { <sb-cancels-tab /> }
          @case ('rth-cf') { <sb-rth-cf-tab /> }
          @case ('benchmark') { <sb-benchmark-tab /> }
        }
      </div>
    </sb-page>
  `,
  styleUrl: './analytics.component.scss',
})
export class Analytics {
  protected readonly store = inject(AnalyticsStore);
  /** v194 B7: how many scoped closes the tab's money figures left out. */
  protected readonly fxMissing = computed(() =>
    fxMissingOf(this.store.performance(), this.store.equityCurve(), this.store.byDimension()));
  private readonly router = inject(Router);
  protected readonly session = inject(SessionStore);
  protected readonly tabs = computed(() => visibleAnalyticsTabs(this.session.isAdmin()));
  protected readonly unscoped = computed(() => UNSCOPED_TABS.has(this.store.tab()));
  /** The visible strip's keys in order: the tab body slides from the side
   *  the reader moved towards (spec v256 §1). */
  protected readonly tabOrder = computed(() => this.tabs().map((tab) => tab.id));

  constructor() {
    const requested = this.router.parseUrl(this.router.url).queryParamMap.get('tab');
    if (requested === 'tuning' && !this.session.isAdmin()) this.goToTab('overview');
  }

  /** The axis the server actually aggregated, falling back to the mirrored
   *  keys before the first heat-grid response. */
  protected readonly horizons = computed<readonly string[]>(
    () => this.store.heatGrid()?.cols ?? FALLBACK_HORIZONS);
  protected readonly strategyNames = computed(() =>
    (this.store.strategies()?.strategies ?? [])
      .map((row) => {
        const entry = row as { strategy?: unknown; name?: unknown };
        return String(entry.strategy ?? entry.name ?? '');
      })
      .filter((name) => name !== '')
      .sort());

  protected goToTab(tab: string): void { this.navigate({ tab: tab === 'overview' ? null : tab }); }
  protected onScope(patch: Partial<BookScope>): void {
    this.store.setScope(patch);
    this.navigate(scopeToQueryParams(this.store.tab(), this.store.scope(), this.store.unit()));
  }
  protected onUnit(unit: AnalyticsUnit): void {
    this.store.setUnit(unit);
    this.navigate({ unit: unit === 'r' ? null : unit });
  }
  /** `merge` plus explicit nulls: the scope's own writer clears what it does
   *  not set, and nothing else in the query string is disturbed. */
  private navigate(queryParams: Params): void {
    this.router.navigate([], { queryParams, queryParamsHandling: 'merge', replaceUrl: true });
  }
}
