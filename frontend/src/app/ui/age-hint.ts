import { ChangeDetectionStrategy, Component, computed, inject, input } from '@angular/core';

import { MarketPhase, MarketStatus } from '../api/models';
import { ConnectionStore } from '../stores/connection.store';

/** The D2 windows as the SPA sees them. The server's `.env` knobs are not
 *  served to the SPA; changing one moves what is fetched, and only these
 *  decide when the hint appears. */
export const DASHBOARD_PRICE_WINDOW_S = 15;
export const PAGE_PRICE_WINDOW_S = 60;
export const TAPE_WINDOW_S = 60;

export function ageText(ageS: number | null): string | null {
  if (ageS === null || Number.isNaN(ageS) || ageS < 0) return null;
  if (ageS < 60) return `${Math.round(ageS)} s ago`;
  if (ageS < 3600) return `${Math.floor(ageS / 60)} min ago`;
  if (ageS < 86_400) return `${Math.floor(ageS / 3600)} h ago`;
  return `${Math.floor(ageS / 86_400)} d ago`;
}

export type MarketTone = 'fresh' | 'stale' | 'closed' | 'stalled';
export interface MarketAgeLabel { text: string | null; tone: MarketTone; }

interface MarketAgeOptions {
  kind?: 'price' | 'snapshot';
  staleInputs?: boolean;
  computedAt?: string | null;
}

const ET_FORMAT = new Intl.DateTimeFormat('en-US', {
  timeZone: 'America/New_York', weekday: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});
const ET_HOUR = new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', hour: '2-digit', hourCycle: 'h23' });

/** "Fri 16:00" in New York time, read through formatToParts so no locale
 *  punctuation leaks in. */
function etStamp(iso: string): string {
  const parts = ET_FORMAT.formatToParts(new Date(iso));
  const part = (type: string) => parts.find((p) => p.type === type)?.value ?? '';
  return part('weekday') + ' ' + part('hour') + ':' + part('minute');
}

function etHour(ms: number): number {
  const part = ET_HOUR.formatToParts(new Date(ms)).find((p) => p.type === 'hour');
  return Number(part?.value ?? '0');
}

/** v266: the off-hours prefix per server phase. `regular` has none (it never
 *  reaches here with a non-regular session). No entry is longer than
 *  `market closed`, so the night labels fit wherever the closed one does. */
const PHASE_PREFIX: Readonly<Partial<Record<MarketPhase, string>>> = {
  overnight: 'overnight',
  premarket: 'pre-market',
  afterhours: 'after hours',
  pause: 'market pause',
  closed: 'market closed',
};

/** The server's phase when it sends a known one; otherwise (an older server)
 *  the v248 rule: `closed`, or pre-market vs after hours from the ET hour. */
function offHoursPrefix(status: MarketStatus, nowMs: number): string {
  const byPhase = status.phase === undefined ? undefined : PHASE_PREFIX[status.phase];
  if (byPhase !== undefined) return byPhase;
  if (status.session === 'closed') return 'market closed';
  return etHour(nowMs) < 12 ? 'pre-market' : 'after hours';
}

function offHoursText(status: MarketStatus, age: string | null, nowMs: number): string | null {
  if (age === null) return null;
  return `${offHoursPrefix(status, nowMs)} · last trade ${age}`;
}

/** v266: snapshots read "as of last close" while nothing trades: the phase
 *  `closed` or `pause`. The overnight session is judged on age, like
 *  pre-market. Without a phase the three-state `closed` rule holds. */
function snapshotsAtClose(status: MarketStatus | null): boolean {
  if (status === null) return false;
  if (status.phase === undefined) return status.session === 'closed';
  return status.phase === 'closed' || status.phase === 'pause';
}

/**
 * v201: what a priced cell says about its age. A stalled refresher wins (the
 * age is then the honest part), and otherwise the age is fresh or stale
 * against the server's limit.
 * v248: outside the regular session the age says which part of the day it is
 * (`pre-market` / `after hours` / `market closed · last trade ...`) in grey;
 * the session is the server's, never this clock's.
 * v266: with the server's `phase` the prefix names the overnight session and
 * the 20:00-21:00 pause; without it the v248 rule above stands.
 */
export function marketAgeLabel(
  asOf: string | null, nowMs: number, status: MarketStatus | null, opts?: MarketAgeOptions,
): MarketAgeLabel {
  if (opts?.kind === 'snapshot') return snapshotLabel(opts.computedAt ?? null, nowMs, status, opts.staleInputs ?? false);
  const age = asOf === null ? null : (nowMs - Date.parse(asOf)) / 1000;
  if (status?.heartbeat.stalled) return { text: ageText(age), tone: 'stalled' };
  if (status && status.session !== 'regular') {
    return { text: offHoursText(status, ageText(age), nowMs), tone: 'closed' };
  }
  const limit = status?.stale_price_s ?? null;
  const stale = limit !== null && age !== null && age > limit;
  return { text: ageText(age), tone: stale ? 'stale' : 'fresh' };
}

function snapshotLabel(
  computedAt: string | null, nowMs: number, status: MarketStatus | null, staleInputs: boolean,
): MarketAgeLabel {
  const builtAt = computedAt === null ? null : Date.parse(computedAt);
  const age = builtAt === null ? null : (nowMs - builtAt) / 1000;
  if (status?.heartbeat.stalled) return { text: ageText(age), tone: 'stalled' };
  if (computedAt === null) return { text: null, tone: staleInputs ? 'stale' : 'fresh' };
  if (status !== null && snapshotsAtClose(status)) {
    const closeAt = status.last_close_at;
    if (staleInputs || (closeAt !== null && Date.parse(computedAt) < Date.parse(closeAt))) {
      return { text: 'as of ' + etStamp(computedAt) + ' ET', tone: 'stale' };
    }
    const text = closeAt === null
      ? 'as of ' + etStamp(computedAt) + ' ET'
      : 'as of last close · ' + etStamp(closeAt) + ' ET';
    return { text, tone: 'closed' };
  }
  const limit = status?.stale_snapshot_s ?? null;
  const stale = staleInputs || (limit !== null && age !== null && age > limit);
  return { text: ageText(age), tone: stale ? 'stale' : 'fresh' };
}

/**
 * v171 D2: "12 s ago" beside a price older than its page's window, and
 * nothing otherwise. Prices render at once from the shared cache; this is
 * the only sign that one is older than the page promises (no spinner, no
 * veil, no colour). It does not tick: the page's own refetch moves it,
 * as with sb-freshness.
 */
@Component({
  selector: 'sb-age-hint',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (text(); as t) {
      <span class="age-hint" [attr.title]="'Price is ' + t.replace(' ago', '') + ' old'">{{ t }}</span>
    }
  `,
  styleUrl: './age-hint.component.scss',
})
export class AgeHint {
  readonly ageS = input<number | null>(null);
  readonly windowS = input.required<number>();
  private readonly connection = inject(ConnectionStore);

  /** Market closed (or not known yet): every quote is "old", so say nothing. */
  protected readonly text = computed(() => {
    const age = this.ageS();
    if (this.connection.marketActive() !== true) return null;
    return age !== null && age > this.windowS() ? ageText(age) : null;
  });
}
