import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';

import { ConnectionStore } from '../../stores/connection.store';
import { LiveStore } from '../../stores/live.store';
import { CLOCK } from '../../ui/clock';
import { LiveActivitySection } from './live-activity-section';
import { LiveAwaitingSection } from './live-awaiting-section';
import { LiveBotSection } from './live-bot-section';
import { LiveHeatSection } from './live-heat-section';

/**
 * The Live panel -- v203 (spec v202 §4); v277 §3.2: the body of the shell's
 * activity drawer ("Open activity" in the status menu), at every width. Four
 * sections: Bot, Plans awaiting order, Portfolio heat, Activity. It reads
 * LiveStore (/live) and the root ConnectionStore and nothing else: never the
 * risk workspace store, never /risk. The drawer draws the heading and the close.
 */
@Component({
  selector: 'sb-live-dock',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [LiveBotSection,LiveAwaitingSection, LiveHeatSection, LiveActivitySection],
  template: `
    <div class="dock">
      <sb-live-bot
        [botAlive]="connection.botAlive()" [botHealthy]="connection.botHealthy()" [scanRunning]="connection.scanRunning()"
        [lastSuccess]="connection.botLastSuccess()" [lastSeen]="connection.botLastSeen()" [streamState]="connection.state()"
        [marketActive]="connection.marketActive()" [sessionActive]="connection.botSessionActive()" [killswitch]="live.killswitch()" [now]="now()" />
      <sb-live-awaiting [awaiting]="live.awaiting()" [loading]="live.loading()" [now]="now()" />
      <sb-live-heat [heat]="live.heat()" [loading]="live.loading()" [currency]="connection.currency()" [now]="now()"
                    (retry)="live.retry()" />
      <sb-live-activity [events]="live.events()" [meta]="live.eventsMeta()" [loading]="live.loading()"
                        [lastSuccess]="connection.botLastSuccess()" [sessionActive]="connection.botSessionActive()"
                        [now]="now()" [currency]="connection.currency()"
                        (retry)="live.retry()" />
    </div>
  `,
  styleUrl: './live-dock.component.scss',
})
export class LiveDock {
  protected readonly live = inject(LiveStore);
  protected readonly connection = inject(ConnectionStore);
  private readonly clock = inject(CLOCK);
  /** One clock for every section, so their ages agree to the tick. */
  protected readonly now = computed(() => new Date(this.clock()));
}
