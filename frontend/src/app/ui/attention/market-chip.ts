import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';

import { LiveValuesStore } from '../../stores/live-values.store';
import { marketClosed } from './attention';

/** Spec v253 D6: one MARKET CLOSED in a panel header instead of dimming every row; the session is the server's. */
@Component({
  selector: 'sb-market-chip',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `@if (closed()) {<span class="market-chip" title="US market closed: prices are the last trade, rows are not dimmed">MARKET CLOSED</span>}`,
  styleUrl: './market-chip.component.scss',
})
export class MarketChip {
  private readonly live = inject(LiveValuesStore);
  protected readonly closed = computed(() => marketClosed(this.live.status()));
}
