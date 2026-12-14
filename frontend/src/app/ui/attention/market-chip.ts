import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';

import { MarketPhase, MarketStatus } from '../../api/models';
import { LiveValuesStore } from '../../stores/live-values.store';
import { marketClosed } from './attention';

/** v267 spec § 8: what the chip says in each v266 phase. None is longer than
 *  MARKET CLOSED, so a header that fits it fits every night label. */
export const MARKET_CHIP_TEXT: Readonly<Record<MarketPhase, string | null>> = {
  overnight: 'OVERNIGHT', premarket: 'PRE-MARKET', regular: null, afterhours: 'AFTER HOURS',
  pause: 'MARKET PAUSE', closed: 'MARKET CLOSED',
};

/** The phase when the server sends a known one; otherwise the v253 rule
 *  (`marketClosed` on the session): MARKET CLOSED outside the regular session. */
export function marketChipText(status: MarketStatus | null): string | null {
  const phase = status?.phase;
  if (phase && phase in MARKET_CHIP_TEXT) return MARKET_CHIP_TEXT[phase];
  return marketClosed(status) ? 'MARKET CLOSED' : null;
}

/** Spec v253 D6: one market chip in a panel header instead of dimming every
 *  row; the session is the server's. v267: it names the v266 phase, so the
 *  overnight session reads OVERNIGHT, not MARKET CLOSED. */
@Component({
  selector: 'sb-market-chip',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `@if (label(); as text) {<span class="market-chip">{{ text }}</span>}`,
  styleUrl: './market-chip.component.scss',
})
export class MarketChip {
  private readonly live = inject(LiveValuesStore);
  protected readonly label = computed(() => marketChipText(this.live.status()));
}
