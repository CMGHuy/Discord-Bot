import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { AnalyticsStore } from '../../../stores/analytics.store';
import { EmptyStateComponent } from '../../../ui/empty-state';
import { Histogram } from '../../../ui/histogram';
import { Panel } from '../../../ui/layout';
import { PanelHeader } from '../../../ui/panel-header';

/** All-time plan lifecycle metrics; deliberately separated from the scoped
 * execution ledger because a plan can still be in flight. */
@Component({ selector: 'sb-pipeline-tab', changeDetection: ChangeDetectionStrategy.OnPush, imports: [Panel, PanelHeader, Histogram, EmptyStateComponent], template: `
  <div class="panels"><sb-panel><sb-panel-header title="Plan funnel" [allTime]="true" hint="Lifecycle counts from posted through closed." /><sb-histogram [bins]="funnelBins()" unit="plans" /></sb-panel>
  <sb-panel><sb-panel-header title="Fill rate" [allTime]="true" /><dl><div><dt>Resolved plans</dt><dd>{{plans()?.fill_rate?.resolved_n ?? 0}}</dd></div><div><dt>Fill rate</dt><dd>{{fillRateText()}}</dd></div><div><dt>Median days to fill</dt><dd>{{plans()?.fill_rate?.median_days_to_fill ?? '—'}}</dd></div></dl></sb-panel>
  <sb-panel><sb-panel-header title="Badges" [allTime]="true" />
    @if (badgeBins().length) { <sb-histogram [bins]="badgeBins()" unit="plans" /> } @else { <sb-empty-state title="No badged strategies yet" kind="measured-zero" reason="Counts appear here once a posted plan carries a badge." /> }
  </sb-panel>
  <sb-panel><sb-panel-header title="Tiers" [allTime]="true" />
    @if (tierBins().length) { <sb-histogram [bins]="tierBins()" unit="plans" /> } @else { <sb-empty-state title="No tiered strategies yet" kind="measured-zero" reason="Tier counts are not reported by the server yet." /> }
  </sb-panel></div>
`, styleUrl: './pipeline.component.scss' })
export class PipelineTab {
  readonly store = inject(AnalyticsStore); readonly plans = computed(() => this.store.plans());
  readonly funnelBins = computed(() => { const f = this.plans()?.funnel; return f ? [['Posted', f.posted], ['Filled', f.filled], ['Hit TP1', f.hit_tp1], ['Closed', f.closed]].map(([label, count]) => ({ label: String(label), count: Number(count) })) : []; });
  readonly badgeBins = computed(() => Object.entries(this.plans()?.badges ?? {}).map(([label, count]) => ({ label, count })));
  readonly tierBins = computed(() => Object.entries(this.plans()?.tiers ?? {}).map(([label, count]) => ({ label, count })));
  readonly fillRateText = computed(() => { const x = this.plans()?.fill_rate?.fill_rate_pct; return x === null || x === undefined ? '—' : `${x.toFixed(1)}%`; });
}
