import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';

import { scanAge } from '../freshness-chip';
import { liveSummaryLabel } from './live-edge-tab';
import { LiveWarning } from './live-state';
import { Icon } from '../../ui/icon';

const HEAT_WARNINGS: ReadonlySet<LiveWarning> = new Set(['heat-near-cap', 'over-cap']);

/**
 * The live strip -- v203 (spec v202 §4 "Live strip"). Tablet and phone
 * only: one 40px line under the tape that opens the dock as a sheet. It
 * takes the edge tab's warning tone and label, so a state reads the same
 * on both.
 */
@Component({
  selector: 'sb-live-strip',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icon],
  template: `
    <button type="button" class="live-strip sb-hit" [class.warn]="warnings().length > 0"
            [class.over-cap]="overCap()"
            aria-haspopup="dialog" [attr.aria-label]="label()" (click)="opened.emit()">
      @if (warnings().length > 0) { <sb-icon class="glyph" name="risk" title="" /> } @else { <span class="dot" aria-hidden="true"></span> }
      <span class="age" aria-hidden="true">{{ age() }}</span>
      <span class="heat" [class.near]="heatWarn()" aria-hidden="true">{{ heatText() }}</span>
      @if (awaitingCount() !== null) { <span class="count" aria-hidden="true">{{ awaitingCount() }}<span class="count-words"> awaiting order</span><span class="count-unit"> to order</span></span> }
      <span class="go" aria-hidden="true">Live ›</span>
    </button>
  `,
  styleUrl: './live-strip.component.scss',
})
export class LiveStrip {
  readonly warnings = input<readonly LiveWarning[]>([]);
  readonly heatText = input.required<string>();
  readonly awaitingCount = input<number | null>(null);
  readonly lastSuccess = input<string | null>(null);
  readonly now = input.required<Date>();
  readonly opened = output<void>();

  protected readonly age = computed(() => scanAge(this.lastSuccess(), this.now().getTime()) ?? 'No scan yet');
  protected readonly overCap = computed(() => this.warnings().includes('over-cap'));
  protected readonly heatWarn = computed(() => this.warnings().some((warning) => HEAT_WARNINGS.has(warning)));
  protected readonly label = computed(() =>
    `${liveSummaryLabel(this.warnings(), this.heatText(), this.awaitingCount())}. Last scan ${this.age()}`);
}
