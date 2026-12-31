import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';

import { Icon } from '../../ui/icon';
import { liveSummaryLabel } from './live-edge-tab';
import { LiveWarning } from './live-state';

/** The live column folded beside a split detail (v254 §1.2): a 56px strip
 *  of icons and counts; its label names every warning; a tap opens the sheet. */
@Component({
  selector: 'sb-live-fold-strip',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icon],
  styleUrl: './live-fold-strip.component.scss',
  template: `
    <button type="button" class="fold-strip sb-hit" [class.warn]="warn()" [attr.aria-label]="label()" (click)="expand.emit()">
      <span class="dot" aria-hidden="true"></span>
      @if (warn()) {
        <span class="item warnings" aria-hidden="true"><sb-icon name="risk" title="" /><span class="count">{{ warnings().length }}</span></span>
      }
      <span class="item heat" aria-hidden="true"><sb-icon name="dashboard" title="" /><span class="figure">{{ heatText() }}</span></span>
      @if (awaitingCount() !== null) {
        <span class="item awaiting" aria-hidden="true"><sb-icon name="pending" title="" /><span class="count">{{ awaitingCount() }}</span></span>
      }
    </button>
  `,
})
export class LiveFoldStrip {
  readonly warnings = input<readonly LiveWarning[]>([]);
  readonly heatText = input.required<string>();
  readonly awaitingCount = input<number | null>(null);
  readonly expand = output<void>();

  protected readonly warn = computed(() => this.warnings().length > 0);
  protected readonly label = computed(() => liveSummaryLabel(this.warnings(), this.heatText(), this.awaitingCount()));
}
