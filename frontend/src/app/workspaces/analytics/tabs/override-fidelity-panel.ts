import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';

import { OverrideRowDto } from '../../../api/models';
import { AnalyticsStore } from '../../../stores/analytics.store';
import { createClientPage } from '../../../ui/data-table/client-page';
import { EmptyStateComponent } from '../../../ui/empty-state';
import { Panel } from '../../../ui/layout';
import { PaginationComponent } from '../../../ui/pagination';
import { PanelError } from '../../../ui/panel-error';
import { PanelHeader } from '../../../ui/panel-header';
import { tablePerPage } from '../../../ui/table-per-page';
import { reasonLabel } from '../../trades/exit-reasons';
import {
  APPROX_LABEL, CAPTION, COUNTS_HINT, EMPTY_COPY, STATUS_LABEL, badgeCopy, badgeTone, exclusionNotes,
  isCounted, liveHint, netEffect, netTone, recordedLine, signedR, signedUsd, waitingOnLine,
} from './override-fidelity.model';

/* v173 — manual overrides vs the engine left alone. Descriptive until the
 * frozen verdict is recorded; the badge shows that recorded verdict or WAITING. */
@Component({
  selector: 'sb-override-fidelity-panel',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Panel, PanelHeader, PanelError, EmptyStateComponent, PaginationComponent],
  template: `
    <sb-panel><sb-panel-header title="Overrides vs engine" [n]="data()?.summary?.counted_n ?? null"
      [hint]="headerHint" />
      @if (store.overrideFidelityError(); as error) {
        <sb-panel-error [message]="error" (retry)="store.reload('overrideFidelity')" />
      } @else if (data(); as d) {
        @if (!d.rows.length) { <sb-empty-state [title]="emptyCopy" kind="measured-zero" reason="A row appears here once a trade you overrode closes in this scope." /> }
        @else {
          <dl class="tiles">
            <div class="net" [attr.data-tone]="netToneValue()"><dt>Net effect vs engine</dt><dd>{{ net() }}</dd>@if (hint(); as h) { <small class="live">{{ h }}</small> }</div>
            <div><dt>Overrides counted</dt><dd>{{ d.summary.counted_n }}</dd>@if (hint(); as h) { <small class="live">{{ h }}</small> }</div>
            <div><dt>Helped / hurt / neutral</dt><dd>{{ d.summary.helped }} / {{ d.summary.hurt }} / {{ d.summary.neutral }}</dd><small>{{ countsHint }}</small></div>
            <div class="badge" [attr.data-tone]="tone()"><dt>Verdict</dt><dd class="badge-text">{{ badge() }}</dd></div>
          </dl>
          @if (waitingOn(); as line) { <p class="waiting-on">{{ line }}</p> }
          @if (recorded(); as line) { <p class="recorded">{{ line }}</p> }
          <p class="caption">{{ caption }}</p>
          @for (note of notes(); track note) { <p class="note">{{ note }}</p> }
          <div class="table-wrap"><table class="rows">
            <thead><tr><th>Close date</th><th>Ticker</th><th>Horizon</th><th>State at close</th><th class="num">Actual</th><th class="num">Engine</th><th class="num">Δ</th><th>Engine exit</th><th>Status</th></tr></thead>
            <tbody>@for (r of page.visible(); track r.plan_id) {
              <tr [class.excluded]="!counted(r)">
                <td>{{ r.close_date ?? '—' }}</td><td>{{ r.ticker }}</td><td>{{ r.horizon }}</td><td>{{ r.state_at_close }}</td>
                <td class="num">{{ pair(r.actual_usd, r.actual_r) }}</td><td class="num">{{ pair(r.engine_usd, r.engine_r) }}</td>
                <td class="num delta">{{ pair(r.delta_usd, r.delta_r) }}@if (r.approx) { <small class="approx">{{ approxLabel }}</small> }</td>
                <td>{{ exit(r) }}</td><td>{{ status(r) }}</td>
              </tr>
            }</tbody>
          </table></div>
          <ul class="cards">@for (r of page.visible(); track r.plan_id) {
            <li class="card" [class.excluded]="!counted(r)">
              <div class="lead"><strong>{{ r.ticker }}</strong><span>{{ r.close_date ?? '—' }}</span><span class="num">{{ pair(r.delta_usd, r.delta_r) }}</span></div>
              <div class="sub">Engine exit: {{ exit(r) }}</div><div class="sub">Status: {{ status(r) }}</div>
              @if (r.approx) { <div class="sub approx">{{ approxLabel }}</div> }
            </li>
          }</ul>
          @if (d.rows.length > 5) {
            <sb-pagination [pagination]="page.pageSpec()" [showPerPage]="true" [announce]="true"
              (pageChange)="page.setPage($event)" (perPageChange)="perPage.set($event)" />
          }
        }
      }
    </sb-panel>
  `,
  styleUrl: './override-fidelity-panel.component.scss',
})
export class OverrideFidelityPanel {
  readonly store = inject(AnalyticsStore);
  readonly data = computed(() => this.store.overrideFidelity());
  readonly perPage = tablePerPage('override-fidelity');
  readonly page = createClientPage<OverrideRowDto>(() => this.data()?.rows ?? [], () => this.perPage.value());
  readonly caption = CAPTION;
  /** v194 A4: the money side is `override_fidelity.to_usd` -- R times the
   *  trade's shares × stop distance, in the quote currency, never converted
   *  (B7 left this report out; recorded OPEN in the A4 audit). */
  readonly headerHint = 'Each manual close replayed through the engine from its real fill. '
    + "Δ is your exit minus the engine's, in R and in money at the trade's paper size. "
    + "Money is in the instrument's quote currency, not converted to the account currency. "
    + 'Net of modelled commissions and slippage, pre-tax.';
  readonly emptyCopy = EMPTY_COPY;
  readonly approxLabel = APPROX_LABEL;
  readonly countsHint = COUNTS_HINT;
  readonly counted = isCounted;

  private readonly currency = computed(() => this.data()?.currency_symbol ?? '');
  readonly net = computed(() => { const d = this.data(); return d ? netEffect(d.summary, this.currency()) : ''; });
  readonly netToneValue = computed(() => { const d = this.data(); return d ? netTone(d.verdict, d.summary) : 'neutral'; });
  readonly badge = computed(() => { const d = this.data(); return d ? badgeCopy(d.verdict, this.currency()) : ''; });
  readonly tone = computed(() => { const d = this.data(); return d ? badgeTone(d.verdict) : 'neutral'; });
  readonly waitingOn = computed(() => { const d = this.data(); return d ? waitingOnLine(d.verdict) : null; });
  readonly recorded = computed(() => { const d = this.data(); return d ? recordedLine(d.verdict) : null; });
  readonly hint = computed(() => { const d = this.data(); return d ? liveHint(d.verdict) : null; });
  readonly notes = computed(() => { const d = this.data(); return d ? exclusionNotes(d.summary, d.verdict) : []; });

  /** Every R figure carries its signed dollars beside it (the v170 convention). */
  pair(usd: number | null, r: number | null): string {
    return `${signedUsd(usd, this.currency())} · ${signedR(r)}`;
  }

  exit(r: OverrideRowDto): string {
    return reasonLabel(r.engine_exit_reason) ?? '—';
  }

  status(r: OverrideRowDto): string {
    return r.bulk ? `${STATUS_LABEL[r.status]} · bulk clear` : STATUS_LABEL[r.status];
  }
}
