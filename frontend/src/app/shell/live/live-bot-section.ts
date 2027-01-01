import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { LiveKillswitch } from '../../api/models';
import { ConnectionState } from '../../stores/connection.store';
import { ABSENT, timeInZone } from '../../ui/format';
import { scanAge } from '../freshness-chip';
import { liveTime, scanStale } from './live-state';
import { Icon } from '../../ui/icon';

export interface BotRow { key: string; label: string; value: string; warn: boolean; }

export interface BotSectionInput {
  botAlive: boolean | null; botHealthy: boolean | null; scanRunning: boolean;
  lastSuccess: string | null; lastSeen: string | null; streamState: ConnectionState;
  marketActive: boolean | null; killswitch: LiveKillswitch | null; now: Date;
  /** False outside the bot's scan session: an old last scan is not stale then. */
  sessionActive?: boolean | null;
}

/** The Event stream row's words. Degraded says what the partner loses (v249
 *  § 7, ux-designer 6): no pushed updates, the page on screen polls. */
export const STREAM_WORDS: Readonly<Record<ConnectionState, string>> = {
  connecting: 'Connecting', live: 'Live', degraded: 'Live updates paused (polling)', dead: 'Offline',
};
const STREAM_DOWN: ReadonlySet<ConnectionState> = new Set(['degraded', 'dead']);

/** Scanner state: never "Running" or "Idle" before /system/scan answers. */
function scannerWord(i: BotSectionInput): string {
  if (i.botAlive === null) return ABSENT;
  if (i.botAlive === false) return 'Down';
  if (i.botHealthy === false) return 'Failing';
  return i.scanRunning ? 'Running' : 'Idle';
}

/** The freshness chip's words, as a row. */
function freshnessWord(i: BotSectionInput): string {
  if (i.botAlive === null) return ABSENT;
  const age = scanAge(i.lastSuccess ?? i.lastSeen, i.now.getTime());
  return age === null ? 'No scan yet' : `Scan ${age}`;
}

function marketWord(active: boolean | null): string {
  if (active === null) return ABSENT;
  return active ? 'Open' : 'Closed';
}

/** The killswitch in plain language (spec v202 §4); unknown reads as the chip does. */
export function killswitchText(k: LiveKillswitch | null): string {
  if (k === null || k.availability === 'unavailable' || k.engaged === null) return 'Killswitch ?';
  if (!k.engaged) return 'Clear';
  return k.since ? `Active: new alerts paused since ${timeInZone(k.since, 'Europe/Berlin')}` : 'Active: new alerts paused';
}

/** The Bot section's rows, in order, each with its words and warning tone. */
export function botRows(i: BotSectionInput): BotRow[] {
  const stale = scanStale({ ...i, sessionActive: i.sessionActive ?? null });
  return [
    { key: 'scanner', label: 'Scanner', value: scannerWord(i), warn: i.botAlive === false || i.botHealthy === false },
    { key: 'last-scan', label: 'Last scan', value: liveTime(i.lastSuccess, i.now), warn: stale },
    { key: 'freshness', label: 'Data', value: freshnessWord(i), warn: stale },
    { key: 'stream', label: 'Event stream', value: STREAM_WORDS[i.streamState], warn: STREAM_DOWN.has(i.streamState) },
    { key: 'market', label: 'Market', value: marketWord(i.marketActive), warn: false },
    { key: 'killswitch', label: 'Killswitch', value: killswitchText(i.killswitch), warn: i.killswitch?.engaged === true },
  ];
}

let nextId = 0;

/**
 * The Live panel's Bot section -- v203 (spec v202 §4.1). It absorbs the top
 * bar's freshness and connection chips and the clock. Pure inputs: the
 * dock (V203-7) wires ConnectionStore, LiveStore.killswitch() and the shell
 * clock, so every state is a one-line test. Wording lives in botRows.
 */
@Component({
  selector: 'sb-live-bot',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icon],
  template: `
    <section class="live-section" [attr.aria-labelledby]="headingId">
      <h2 class="title" [id]="headingId">Bot</h2>
      <dl class="rows">
        @for (row of rows(); track row.key) {
          <div class="row" [class.warn]="row.warn">
            <dt>{{ row.label }}</dt>
            <dd>@if (row.warn) {<sb-icon class="glyph" name="risk" title="" />}{{ row.value }}</dd>
          </div>
        }
      </dl>
    </section>
  `,
  styleUrl: './live-bot-section.component.scss',
})
export class LiveBotSection {
  readonly botAlive = input<boolean | null>(null);
  readonly botHealthy = input<boolean | null>(null);
  readonly scanRunning = input(false);
  readonly lastSuccess = input<string | null>(null);
  readonly lastSeen = input<string | null>(null);
  readonly streamState = input.required<ConnectionState>();
  readonly marketActive = input<boolean | null>(null);
  readonly sessionActive = input<boolean | null>(null);
  readonly killswitch = input<LiveKillswitch | null>(null);
  readonly now = input.required<Date>();

  protected readonly headingId = `live-bot-${nextId++}`;
  protected readonly rows = computed(() => botRows({
    botAlive: this.botAlive(), botHealthy: this.botHealthy(), scanRunning: this.scanRunning(),
    lastSuccess: this.lastSuccess(), lastSeen: this.lastSeen(), streamState: this.streamState(),
    marketActive: this.marketActive(), killswitch: this.killswitch(), now: this.now(),
    sessionActive: this.sessionActive(),
  }));
}
