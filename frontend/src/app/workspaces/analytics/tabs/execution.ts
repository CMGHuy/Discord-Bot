import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { AnalyticsExitQuality } from '../../../api/models';

import { AnalyticsStore } from '../../../stores/analytics.store';
import { Async } from '../../../ui/async';
import { Histogram } from '../../../ui/histogram';
import { InlineMd } from '../../../ui/inline-md';
import { Panel } from '../../../ui/layout';
import { PanelHeader } from '../../../ui/panel-header';
import { PanelError } from '../../../ui/panel-error';
import { ShareBar, ShareSegment } from '../../../ui/share-bar';
import { StripGroup, StripPlot } from '../../../ui/strip-plot';
import { OverrideFidelityPanel } from './override-fidelity-panel';

/** v228 -- the Exit efficiency panel's disclosure. The server keeps only
 *  entries measured on intraday bars or held two days or more
 *  (exit_quality.is_trusted); `excluded` counts the short holds measured on
 *  daily bars, whose range may be overstated. Entries with no figures at all
 *  (`total - included - excluded`: no source, short hold) are named apart,
 *  never folded into the excluded short holds. Null for an empty scope or a
 *  server older than v228. */
export function exclusionCaption(excursion: AnalyticsExitQuality['excursion']): string | null {
  if (!excursion || excursion.total === 0) return null;
  const caption = `${excursion.included} of ${excursion.total} trades; `
    + `${excursion.excluded} short holds on daily bars excluded`;
  const unmeasured = excursion.total - excursion.included - excursion.excluded;
  return unmeasured > 0 ? `${caption}; ${unmeasured} without excursion figures` : caption;
}

/** Exit-quality is interpreted before it is charted: the verdict is the
 * actionable result; the distributions below explain it. */
@Component({ selector: 'sb-execution-tab', changeDetection: ChangeDetectionStrategy.OnPush, imports: [Panel, PanelHeader, PanelError, Histogram, ShareBar, StripPlot, InlineMd, OverrideFidelityPanel, Async], template: `
  <sb-panel><sb-panel-header title="Execution verdict" [n]="store.scopeN()" hint="Exit quality for the scoped closed book." />
    @if(store.exitQuality()===null && !store.exitQualityError()){<sb-async class="pending" [loading]="true" shape="panel" emptyReason="no-data-yet" emptyTitle="Loading" emptyWhen="This panel fills in as soon as its data loads." />}@else{<dl class="verdict">@for (v of verdict(); track v.label) { <div><dt>{{v.label}}</dt><dd>{{v.value}}</dd><small>{{v.hint}}</small></div> }</dl>}
  </sb-panel>
  <sb-override-fidelity-panel />
  <div class="panels"><sb-panel><sb-panel-header title="Exit reasons" [n]="store.scopeN()" />@if(store.exitQualityError();as error){<sb-panel-error [message]="error" (retry)="store.reload('exitQuality')"/>}@else if(store.exitQuality()===null){<sb-async class="pending" [loading]="true" shape="panel" emptyReason="no-data-yet" emptyTitle="Loading" emptyWhen="This panel fills in as soon as its data loads." />}@else{<sb-share-bar label="Exit reasons" [segments]="exitReasonSegments()" />}</sb-panel>
  <sb-panel><sb-panel-header title="Hold time by outcome" [n]="store.scopeN()" />@if(store.exitQuality()===null && !store.exitQualityError()){<sb-async class="pending" [loading]="true" shape="panel" emptyReason="no-data-yet" emptyTitle="Loading" emptyWhen="This panel fills in as soon as its data loads." />}@else{<sb-strip-plot [groups]="holdGroups()" unit="days held" />}</sb-panel>
  <sb-panel><sb-panel-header title="Exit efficiency" [n]="store.scopeN()" />@if(store.exitQuality()===null && !store.exitQualityError()){<sb-async class="pending" [loading]="true" shape="panel" emptyReason="no-data-yet" emptyTitle="Loading" emptyWhen="This panel fills in as soon as its data loads." />}@else{<sb-histogram [bins]="efficiencyBins()" unit="trades" />@if (efficiencyCaption(); as caption) {<p class="caption">{{ caption }}</p>}}</sb-panel>
  <sb-panel><sb-panel-header title="Journal" [n]="store.scopeN()" />@if(store.journal()===null && !store.journalError()){<sb-async class="pending" [loading]="true" shape="panel" emptyReason="no-data-yet" emptyTitle="Loading" emptyWhen="This panel fills in as soon as its data loads." />}@else{@for(line of journal()?.digest ?? [];track line){<p><sb-inline-md [text]="line" /></p>}}</sb-panel></div>
`, styleUrl: './execution.component.scss' })
export class ExecutionTab {
  readonly store = inject(AnalyticsStore);
  readonly journal = computed(() => this.store.journal());
  private readonly quality = computed(() => this.store.exitQuality());
  readonly efficiencyCaption = computed(() => exclusionCaption(this.quality()?.excursion));
  private readonly excludedHint = computed(() => {
    const excursion = this.quality()?.excursion;
    return excursion ? ` · ${excursion.excluded} short holds on daily bars excluded` : '';
  });
  readonly verdict = computed(() => { const q = this.quality(); const hold = (q?.hold_by_outcome ?? {}) as Record<string, number | string | null>; const coverage = Object.values(q?.coverage ?? {}).map((v) => v.pct); return [{ label: 'Exit efficiency', value: q?.efficiency.median?.toFixed(2) ?? '—', hint: `N=${q?.efficiency.n ?? 0}${this.excludedHint()}` }, { label: 'Disposition ratio', value: hold['ratio'] === null || hold['ratio'] === undefined ? '—' : Number(hold['ratio']).toFixed(2), hint: String(hold['severity'] ?? '—') }, { label: 'Hold winners / losers', value: `${hold['avg_winner_days'] ?? '—'} / ${hold['avg_loser_days'] ?? '—'}d`, hint: 'calendar days' }, { label: 'Journal coverage', value: coverage.length ? `${Math.min(...coverage).toFixed(1)}%` : '—', hint: 'minimum recorded field' }]; });
  readonly exitReasonSegments = computed<ShareSegment[]>(() => { const q = this.quality(); const unmapped = (q?.unmapped_reasons ?? []).reduce((n, x) => n + x.n, 0); return (q?.exit_reasons as { reason: string; n: number }[] ?? []).map((r) => ({ label: r.reason === 'other' && unmapped ? 'unrecorded' : r.reason, count: r.n, tone: r.reason === 'other' ? 'muted' : 'accent' })); });
  readonly holdGroups = computed<StripGroup[]>(() => ['win', 'loss'].map((outcome) => ({ label: outcome === 'win' ? 'Winners' : 'Losers', tone: outcome === 'win' ? 'pos' : 'neg', values: (this.quality()?.hold_points ?? []).filter((p) => p.outcome === outcome).map((p) => p.days) })));
  readonly efficiencyBins = computed(() => ((this.quality()?.efficiency.bins ?? []) as { lo: number; count: number }[]).map((b) => ({ label: `${Math.round(b.lo * 100)}%`, count: b.count })));
}
