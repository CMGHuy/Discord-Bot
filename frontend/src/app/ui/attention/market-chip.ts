import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';

import { MarketStatus } from '../../api/models';
import { LiveValuesStore } from '../../stores/live-values.store';
import { PHASE_WORDS, phaseOf } from './phase-words';

/** The phase in the words the status button uses (v277 correction 6); nothing in the regular session. */
export function marketChipText(status: MarketStatus | null): string | null {
  const phase = phaseOf(status);
  return phase === 'regular' ? null : PHASE_WORDS[phase].label;
}

/** Spec v253 D6: one market chip in a panel header instead of dimming every
 *  row; the session is the server's. v267: it names the v266 phase, so the
 *  overnight session reads Overnight, not Market closed. */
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
