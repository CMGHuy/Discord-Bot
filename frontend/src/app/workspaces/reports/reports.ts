import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { Router } from '@angular/router';

import { ReportTab, ReportsStore } from '../../stores/reports.store';
import { Async, asyncInputs } from '../../ui/async';
import { Freshness } from '../../ui/freshness';
import { Tab, TabBar } from '../../ui/layout';
import { TabSlide } from '../../ui/motion/tab-slide';
import { Page } from '../../ui/page';
import { AttributionTab } from './attribution-tab';
import { GatesTab } from './gates-tab';

export const DISCLAIMER = 'Historical measurement on paper trades; not a forecast or advice.';

/** The production run path, per report (`docs/deploy/DEPLOY_HETZNER.md`). */
const RUN_COMMAND: Record<ReportTab, string> = {
  attribution:
    'bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/expectancy_attribution.py"',
  gates:
    'bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/gate_counterfactual_report.py"',
};

/**
 * Reports — what the measurements say about entries and gates.
 *
 * A shell on sb-page: the freshness marker in the header, the tab strip as the scope bar, the not-yet-run state and
 * the fixed footer. Each tab is its own component and fetches only its own
 * report (the route resolver calls `ReportsStore.resolveTab`).
 *
 * "Not yet run" is a state, not an error: a report exists only after someone
 * runs its script on the VM, so the page says how rather than showing a zero
 * or an empty axis.
 */
@Component({
  selector: 'sb-reports',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Async, AttributionTab, Freshness, GatesTab, Page, TabBar, TabSlide],
  host: { class: 'register-instrument' },
  template: `
    <!-- v195 Phase 4: the route title is the page's one h1. -->
    <sb-page>
      <!-- A report has no cadence, so it is never flagged stale: the
           timestamp itself is the information. A status at the header's
           right, not a command. -->
      <sb-freshness page-actions [at]="store.generatedAt()" [staleAfterSec]="neverStale" />

      <sb-tab-bar page-scope [tabs]="tabs" [active]="store.tab()" (activeChange)="goToTab($event)" />

      <!-- v256 §1: the report and its footer slide; the strip stays put. -->
      <div page-primary class="report-body" [sbTabSlide]="store.tab()" [slideOrder]="tabOrder">
        <sb-async
          [loading]="async().loading"
          [error]="async().error"
          [empty]="async().empty"
          [refreshing]="async().refreshing" [stale]="async().stale" [asOf]="async().asOf"
          emptyReason="no-data-yet"
          emptyTitle="Not yet run"
          emptyWhen="The report appears here once its script has run on the VM."
          [emptyHint]="runHint()"
          shape="panel" [size]="{ rows: 8 }"
          (retry)="store.load()"
        >
          @switch (store.tab()) {
            @case ('gates') { <sb-gates-tab /> }
            @default { <sb-expectancy-attribution-tab /> }
          }
        </sb-async>
        <p class="disclaimer">{{ disclaimer }}</p>
      </div>
    </sb-page>
  `,
  styleUrl: './reports.component.scss',
})
export class Reports {
  protected readonly store = inject(ReportsStore);
  private readonly router = inject(Router);

  protected readonly disclaimer = DISCLAIMER;
  protected readonly neverStale = Number.MAX_SAFE_INTEGER;
  protected readonly tabs: Tab[] = [
    { id: 'attribution', label: 'Expectancy attribution' },
    { id: 'gates', label: 'Gate counterfactual' },
  ];
  /** The strip's keys in order, for the body's slide direction (spec v256 §1). */
  protected readonly tabOrder = this.tabs.map((tab) => tab.id);

  protected readonly async = computed(() =>
    asyncInputs(this.store, { isEmpty: (envelope) => envelope.status === 'not_run' }),
  );

  protected readonly runHint = computed(
    () => `Run it on the VM: ${RUN_COMMAND[this.store.tab()]}`,
  );

  /** The default tab leaves no `?tab=` behind. */
  protected goToTab(tab: string): void {
    this.router.navigate([], {
      queryParams: { tab: tab === 'attribution' ? null : tab },
      queryParamsHandling: 'merge',
      replaceUrl: true,
    });
  }
}
