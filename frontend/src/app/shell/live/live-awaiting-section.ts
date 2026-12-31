import { ChangeDetectionStrategy, Component, computed, effect, inject, input, untracked } from '@angular/core';
import { RouterLink } from '@angular/router';

import { LiveAwaiting, LiveEvent } from '../../api/models';
import { LiveStore } from '../../stores/live.store';
import { AttentionCue, AttentionKind, CHIP_TEXT } from '../../ui/attention/attention';
import { SbAttention } from '../../ui/attention/attention.directive';
import { AttentionService } from '../../ui/attention/attention.service';
import { isStale, liveTime } from './live-state';
import { Icon } from '../../ui/icon';

export type AwaitingState = 'loading' | 'unavailable' | 'empty' | 'ok';
export interface AwaitingView {
  state: AwaitingState; count: number | null; expiry: string | null;
  reason: string | null; asOf: string; stale: boolean;
}

/** '30 Oct': the Berlin day a session-dated plan expires; null when none. */
export function expiryDay(iso: string | null): string | null {
  const at = iso ? new Date(iso) : null;
  if (at === null || Number.isNaN(at.getTime())) return null;
  return at.toLocaleDateString('en-GB', { timeZone: 'Europe/Berlin', day: 'numeric', month: 'short' });
}

function awaitingState(a: LiveAwaiting | null, loading: boolean): AwaitingState {
  if (a === null) return loading ? 'loading' : 'unavailable';
  if (a.availability !== 'ok' || a.count === null) return 'unavailable';
  return a.count === 0 ? 'empty' : 'ok';
}

/** What the section shows, from the /live awaiting block. */
export function awaitingView(a: LiveAwaiting | null, loading: boolean, now: Date): AwaitingView {
  return {
    state: awaitingState(a, loading),
    count: a?.count ?? null,
    expiry: expiryDay(a?.next_expiry ?? null),
    reason: a?.reason ?? null,
    asOf: liveTime(a?.as_of ?? null, now),
    stale: a !== null && isStale(a.as_of, now),
  };
}

/** The seen-store cue of one alert: the `new:<plan id>` key a PENDING row's cue writes (Handoff 38). */
export function alertCue(planId: string): AttentionCue {
  return { kind: 'new', id: planId, chip: CHIP_TEXT.new, announce: null, assertive: false };
}

/** Plan ids alerted in the live feed that have not filled there, each once (Handoff 38). */
export function alertedPlanIds(events: readonly LiveEvent[]): string[] {
  const filled = new Set(events.filter((e) => e.kind === 'paper_filled').map((e) => e.ref));
  const ids = events.filter((e) => e.kind === 'plan_alerted' && e.ref !== null && !filled.has(e.ref)).map((e) => e.ref as string);
  return [...new Set(ids)];
}

let nextId = 0;

/**
 * Plans awaiting order -- v203 (spec v202 §4.2). A state count of PENDING
 * plans, never a since-last-visit badge: it drops only when a plan fills,
 * expires or is cancelled. The next expiry shows only for plans that carry
 * `valid_session`, where it is exact; bar-count plans get no guess.
 */
@Component({
  selector: 'sb-live-awaiting',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink, SbAttention, Icon],
  template: `
    <section class="live-section" [attr.aria-labelledby]="headingId">
      <h2 class="title" [id]="headingId">Plans awaiting order</h2>
      @switch (view().state) {
        @case ('loading') { <p class="muted" role="status">Loading…</p> }
        @case ('unavailable') {
          <p class="muted">Plans unavailable@if (view().reason; as reason) { · {{ reason }}}</p>
        }
        @default {
          <p class="figure" sbAttention [kind]="cueKind()"><span class="count">{{ view().count }}</span> awaiting order</p>
          @if (view().state === 'ok') {
            @if (view().expiry; as expiry) { <p class="aside-note">Next expires {{ expiry }}</p> }
            <a class="link sb-hit" routerLink="/trades" [queryParams]="pendingParams">Show in Book ›</a>
          }
          <p class="as-of" [class.warn]="view().stale">@if (view().stale) {<sb-icon class="glyph" name="risk" title="" />Stale · }As of {{ view().asOf }}</p>
        }
      }
    </section>
  `,
  styleUrl: './live-awaiting-section.component.scss',
})
export class LiveAwaitingSection {
  readonly awaiting = input<LiveAwaiting | null>(null);
  readonly loading = input(false);
  readonly now = input.required<Date>();

  protected readonly headingId = `live-awaiting-${nextId++}`;
  /** The Book's own filter vocabulary (trades.ts: `{ value: 'PENDING', param: 'status' }`). */
  protected readonly pendingParams = { status: 'PENDING' };
  protected readonly view = computed(() => awaitingView(this.awaiting(), this.loading(), this.now()));
  private readonly live = inject(LiveStore);
  private readonly attention = inject(AttentionService);
  private seeded = false;

  /** v253 §2.1: the new dot while an alerted plan that is still awaiting an order is unopened. Kind-only: the dock has no rows,
   *  so no halo and no announcement (the Book's rows carry those). */
  protected readonly cueKind = computed<AttentionKind | null>(() => {
    if (this.view().state !== 'ok') return null;
    const awaiting = this.awaiting()?.plan_ids;
    const ids = alertedPlanIds(this.live.events()).filter((id) => !awaiting || awaiting.includes(id));
    return ids.some((id) => !this.attention.isSeen(alertCue(id))) ? 'new' : null;
  });

  constructor() {
    // Handoff 16: on a first run the first non-empty feed is history.
    effect(() => {
      const ids = alertedPlanIds(this.live.events());
      if (this.seeded || ids.length === 0) return;
      this.seeded = true;
      untracked(() => this.attention.seedIfFirstRun(ids.map(alertCue)));
    });
  }
}
