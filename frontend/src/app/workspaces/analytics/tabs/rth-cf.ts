import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';

import { RthCfArm, RthCfDecisive, RthCfGroup, RthCfPayload, RthCfSession } from '../../../api/models';
import { AnalyticsStore } from '../../../stores/analytics.store';
import { EmptyStateComponent } from '../../../ui/empty-state';
import { ABSENT, money, num, rMultiple, share } from '../../../ui/format';
import { Icon } from '../../../ui/icon';
import { Panel } from '../../../ui/layout';
import { PanelError } from '../../../ui/panel-error';
import { PanelHeader } from '../../../ui/panel-header';

/* v267 spec § 6, § 8 — the live 23h book against its RTH counterfactual on the
 * same plans. Descriptive: every figure is server-side (`rth_pairs.py`); the
 * decisive block is the pre-registered one-shot test, shown as reported. */

export const RTH_CF_CAVEAT = 'Paper trades, net of modelled costs, pre-tax; R is against the planned risk.';
export const SESSION_ORDER: readonly RthCfSession[] = ['overnight', 'premarket', 'regular', 'afterhours', 'unfilled'];
const SESSION_LABEL: Readonly<Record<string, string>> = {
  overnight: 'Overnight', premarket: 'Pre-market', regular: 'Regular', afterhours: 'After hours', unfilled: 'Not filled',
};

export interface CompareRow { metric: string; live: string; cf: string }
export interface SessionRow { session: string; n: number; liveExpR: string; cfExpR: string; liveWin: string; cfWin: string }

const winText = (v: number | null): string => (v === null ? ABSENT : share(v * 100, 1));
const depthText = (v: number | null): string => (v === null ? ABSENT : `${num(v)}R`);
const dollarText = (v: number | null): string => money(v, 'USD', 0);

export function compareRows(live: RthCfArm, cf: RthCfArm): CompareRow[] {
  const row = (metric: string, fmt: (v: number | null) => string, key: keyof RthCfArm): CompareRow =>
    ({ metric, live: fmt(live[key]), cf: fmt(cf[key]) });
  return [
    row('ExpR', rMultiple, 'exp_r'),
    row('Win rate', winText, 'win_rate'),
    { metric: 'Filled / N', live: `${live.filled} / ${live.n}`, cf: `${cf.filled} / ${cf.n}` },
    row('At $100 risk per trade', dollarText, 'dollars'),
    row('Worst loss', rMultiple, 'worst_r'),
    row('Max drawdown', depthText, 'max_dd_r'),
  ];
}

export function sessionRows(split: Partial<Record<RthCfSession, RthCfGroup>>): SessionRow[] {
  const groups = split as Record<string, RthCfGroup | undefined>;
  const order = SESSION_ORDER as readonly string[];
  const keys = [...order.filter((key) => groups[key]),
    ...Object.keys(groups).filter((key) => !order.includes(key) && groups[key]).sort()];
  return keys.map((key) => {
    const g = groups[key] as RthCfGroup;
    return { session: SESSION_LABEL[key] ?? key, n: g.n, liveExpR: rMultiple(g.live.exp_r),
      cfExpR: rMultiple(g.cf.exp_r), liveWin: winText(g.live.win_rate), cfWin: winText(g.cf.win_rate) };
  });
}

export function verdictLine(d: RthCfDecisive): string {
  if (d.verdict === 'pending') {
    return `Decisive test: ${d.eligible} of ${d.n_required} eligible pairs. The verdict is read once, at ${d.n_required}.`;
  }
  const basis = `23h minus RTH ${rMultiple(d.mean_diff)} per plan, 95% CI ${rMultiple(d.ci_low)} to `
    + `${rMultiple(d.ci_high)}, ${d.n} pairs over ${d.weeks ?? ABSENT} weeks.`;
  return d.verdict === 'off'
    ? `Verdict: switch extended-hours entries off — ${basis}` : `Verdict: keep extended-hours entries — ${basis}`;
}

export function footerLine(p: RthCfPayload): string {
  return `${p.summary.n} complete pairs · ${p.pending} waiting · ${p.sampled} sampled (shown, never in the `
    + `decisive test) · ${p.summary.unpriced} unpriced. ${RTH_CF_CAVEAT}`;
}

@Component({
  selector: 'sb-rth-cf-tab',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Panel, PanelHeader, PanelError, EmptyStateComponent, Icon],
  template: `
    @if (store.rthCfError(); as error) {
      <sb-panel-error [message]="error" (retry)="store.reload('rthCf')" />
    } @else if (data(); as p) {
      @if (p.summary.n === 0) {
        <sb-empty-state title="No counterfactual has closed yet" reason="no-data-yet" [hint]="emptyHint()" />
      } @else {
        <p class="verdict" data-testid="rth-cf-verdict" [class.off]="p.decisive.verdict === 'off'">@if (p.decisive.verdict === 'off') {<sb-icon class="glyph" name="risk" title="" />}{{ verdict() }}</p>
        <div class="panels">
          @for (t of compareTables(); track t.key) {
            <sb-panel [attr.data-table]="t.key"><sb-panel-header [titleTip]="true" [title]="t.title" [n]="t.n" [hint]="t.hint" />
              <div class="table-scroll"><table>
                <thead><tr><th scope="col">Measure</th><th scope="col">Live (23h)</th><th scope="col">RTH counterfactual</th></tr></thead>
                <tbody>@for (row of t.rows; track row.metric) {
                  <tr [attr.data-metric]="row.metric"><th scope="row">{{ row.metric }}</th>
                    <td class="num">{{ row.live }}</td><td class="num">{{ row.cf }}</td></tr>
                }</tbody>
              </table></div></sb-panel>
          }
          @for (t of sessionTables(); track t.key) {
            <sb-panel [attr.data-table]="t.key"><sb-panel-header [titleTip]="true" [title]="t.title" [n]="p.summary.n" [hint]="t.hint" />
              @if (t.rows.length) {
                <div class="table-scroll"><table>
                  <thead><tr><th scope="col">Session</th><th scope="col">N</th><th scope="col">Live ExpR</th>
                    <th scope="col">RTH ExpR</th><th scope="col">Live win</th><th scope="col">RTH win</th></tr></thead>
                  <tbody>@for (row of t.rows; track row.session) {
                    <tr><th scope="row">{{ row.session }}</th><td class="num">{{ row.n }}</td><td class="num">{{ row.liveExpR }}</td>
                      <td class="num">{{ row.cfExpR }}</td><td class="num">{{ row.liveWin }}</td><td class="num">{{ row.cfWin }}</td></tr>
                  }</tbody>
                </table></div>
              } @else { <p class="none">No pairs in this split.</p> }
            </sb-panel>
          }
        </div>
        <p class="footer">{{ footer() }}</p>
      }
    }
  `,
  styleUrl: './rth-cf.component.scss',
})
export class RthCfTab {
  readonly store = inject(AnalyticsStore);
  readonly data = computed(() => this.store.rthCf());
  readonly verdict = computed(() => { const p = this.data(); return p ? verdictLine(p.decisive) : ''; });
  readonly footer = computed(() => { const p = this.data(); return p ? footerLine(p) : ''; });
  readonly emptyHint = computed(() => 'Each plan issued under the 23h model is replayed on regular-hours bars '
    + `once it closes; its pair shows here then. ${this.data()?.pending ?? 0} waiting.`);
  readonly compareTables = computed(() => {
    const s = this.data()?.summary;
    if (!s) return [];
    return [
      { key: 'all', title: 'Live vs RTH counterfactual', n: s.n, rows: compareRows(s.live, s.cf),
        hint: `Every complete pair: the live fill and exit against the same plan replayed on regular-hours bars. ${RTH_CF_CAVEAT}` },
      { key: 'population', title: 'Where the arms can differ', n: s.population.n,
        rows: compareRows(s.population.live, s.population.cf),
        hint: 'Pairs filled or exited outside regular hours, or filled in one arm only: the population the decisive test reads.' },
    ];
  });
  readonly sessionTables = computed(() => {
    const s = this.data()?.summary;
    if (!s) return [];
    return [
      { key: 'fill', title: 'By fill session', rows: sessionRows(s.by_fill_session),
        hint: 'Grouped by the session the live entry filled in; Not filled = the live order never filled.' },
      { key: 'exit', title: 'By exit session', rows: sessionRows(s.by_exit_session),
        hint: 'Grouped by the session the live position closed in.' },
    ];
  });
}
