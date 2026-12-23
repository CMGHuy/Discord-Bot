import { ChangeDetectionStrategy, Component, input } from '@angular/core';
import { StrategyRow } from '../../api/models';
import { num, pct, text } from '../../ui/format';
import { Icon } from '../../ui/icon';
import { Panel } from '../../ui/layout';

@Component({
  selector: 'sb-trade-strategy-record', imports: [Panel, Icon], changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <sb-panel heading="Strategy record">
      @if (error()) {
        <p class="record-state">{{ error() }}</p>
      } @else if (!strategy()) {
        <p class="record-state">This position has no strategy recorded.</p>
      } @else if (row(); as row) {
        <dl>
          <div><dt>Strategy</dt><dd>{{ row.strategy }}</dd></div>
          <div><dt>Status</dt><dd>{{ row.status }}</dd></div>
          <div><dt>OOS sample</dt><dd class="num">{{ fmt(row.n) }}</dd></div>
          <div><dt>OOS win rate</dt><dd class="num">{{ fmtPct(row.win_rate) }}</dd></div>
          <div><dt>OOS expectancy</dt><dd class="num">{{ fmt(row.expectancy_r) }}R</dd></div>
          <div><dt>Live sample</dt><dd class="num">{{ fmt(row.live_n) }}</dd></div>
          <div><dt>Live win rate</dt><dd class="num">{{ fmtPct(row.live_wr) }}</dd></div>
          <div><dt>Live vs OOS</dt><dd class="num">{{ fmtPct(row.delta_vs_oos) }}</dd></div>
          <div><dt>Window</dt><dd>{{ fmtText(row.window) }}</dd></div>
        </dl>
        @if (row.decayed) {
          <p class="decayed"><sb-icon class="glyph" name="risk" title="" />Live results have decayed against this strategy's out-of-sample record.</p>
        }
      } @else {
        <p class="record-state">The registry has no entry for {{ fmtText(strategy()) }}.</p>
      }
    </sb-panel>
  `,
  styleUrl: './strategy-record-card.component.scss',
})
export class StrategyRecordCard {
  readonly strategy = input<string | null>(null);
  readonly row = input<StrategyRow | null>(null);
  readonly error = input<string | null>(null);
  protected readonly fmt = num;
  protected readonly fmtPct = pct;
  protected readonly fmtText = text;
}
