import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';

import { LiveWarning, warningLabel } from './live-state';
import { Icon } from '../../ui/icon';

/** The collapsed dock's and the strip's accessible label: every warning named. */
export function liveSummaryLabel(warnings: readonly LiveWarning[], heatText: string, awaitingCount: number | null): string {
  const parts = ['Open the live dock'];
  if (warnings.length > 0) parts.push(`Warning: ${warnings.map(warningLabel).join(', ')}`);
  parts.push(heatText);
  if (awaitingCount !== null) parts.push(`${awaitingCount} awaiting order`);
  return parts.join('. ');
}

/**
 * The collapsed Live dock -- v203 (spec v202 §4, D4). A 40px edge tab: a
 * status dot, "Live" rotated, the heat figure and the awaiting count. Any
 * warning tones it and is named in its label, so a collapsed choice can
 * never hide an alarm; it never forces the dock open.
 */
@Component({
  selector: 'sb-live-edge-tab',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icon],
  template: `
    <button type="button" class="edge-tab sb-hit" [class.warn]="warn()" [attr.aria-label]="label()" (click)="expand.emit()">
      @if (warn()) { <sb-icon class="glyph" name="risk" title="" /> } @else { <span class="dot" aria-hidden="true"></span> }
      <span class="word" aria-hidden="true">Live</span>
      <span class="heat" aria-hidden="true">{{ heatText() }}</span>
      @if (awaitingCount() !== null) { <span class="count" aria-hidden="true">{{ awaitingCount() }}</span> }
    </button>
  `,
  styleUrl: './live-edge-tab.component.scss',
})
export class LiveEdgeTab {
  readonly warnings = input<readonly LiveWarning[]>([]);
  readonly heatText = input.required<string>();
  readonly awaitingCount = input<number | null>(null);
  readonly expand = output<void>();

  protected readonly warn = computed(() => this.warnings().length > 0);
  protected readonly label = computed(() => liveSummaryLabel(this.warnings(), this.heatText(), this.awaitingCount()));
}
