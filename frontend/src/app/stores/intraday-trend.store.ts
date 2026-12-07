import { Injectable, Signal, computed, effect, inject, signal, untracked } from '@angular/core';

import { ApiClient } from '../api/api-client';
import { EventStream, MARKET_DATA_MIN_INTERVAL_MS } from '../api/event-stream';
import { IntradayFlip, IntradayHold, IntradayResponse, IntradayStateName } from '../api/models';

/** What the banner (V259-20) and the phone pill render; `null` means hidden. */
export interface IntradaySegment {
  label: 'Up' | 'Down' | 'Neutral' | 'Off hours' | 'No data';
  /** "11:15 ET"; null when the state carries no time. */
  since: string | null;
  tone: 'pos' | 'neg' | 'muted';
  /** "Intraday: Down since 11:15 ET" */
  text: string;
  arrow: '↑' | '↓' | '→' | '·';
}

type SegmentLook = Pick<IntradaySegment, 'label' | 'tone' | 'arrow'>;

/** Grey for Neutral, Off hours and No data (spec § 3). */
const LOOK: Record<IntradayStateName, SegmentLook> = {
  UP: { label: 'Up', tone: 'pos', arrow: '↑' },
  DOWN: { label: 'Down', tone: 'neg', arrow: '↓' },
  NEUTRAL: { label: 'Neutral', tone: 'muted', arrow: '→' },
  OFF_HOURS: { label: 'Off hours', tone: 'muted', arrow: '·' },
};
const NO_DATA: SegmentLook = { label: 'No data', tone: 'muted', arrow: '·' };

const ET_CLOCK = new Intl.DateTimeFormat('en-US', {
  timeZone: 'America/New_York', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});

/** `'2026-12-01T16:15:00+00:00'` -> `'11:15'`, New York wall clock (DST included);
 *  null when absent or unparseable. The one place the site turns a UTC instant into ET. */
export function etClock(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const at = new Date(iso);
  return Number.isNaN(at.getTime()) ? null : ET_CLOCK.format(at);
}

/** The segment for one `/market/intraday` answer; null when off or absent.
 *  Mode not off with no state (store unreadable) reads "No data". */
export function intradaySegment(res: IntradayResponse | null): IntradaySegment | null {
  if (!res || res.mode === 'off') return null;
  const look = (res.state && LOOK[res.state.state]) || NO_DATA;
  const clock = res.state && look !== NO_DATA ? etClock(res.state.since) : null;
  const since = clock ? `${clock} ET` : null;
  const text = since ? `Intraday: ${look.label} since ${since}` : `Intraday: ${look.label}`;
  return { ...look, since, text };
}

/** v259: SPY's intraday trend, today's flips and holds, refetched after each
 *  scan pass. The segment is hidden while loading, on error and when off. */
@Injectable({ providedIn: 'root' })
export class IntradayTrendStore {
  private readonly api = inject(ApiClient);
  private readonly _response = signal<IntradayResponse | null>(null);
  private readonly _status = signal<'loading' | 'ready' | 'error'>('loading');
  private latest = 0;

  readonly response = this._response.asReadonly();
  readonly status = this._status.asReadonly();
  readonly segment = computed(() => (this._status() === 'ready' ? intradaySegment(this._response()) : null));
  readonly flips: Signal<IntradayFlip[]> = computed(() => this._response()?.flips ?? []);
  readonly holds: Signal<IntradayHold[]> = computed(() => this._response()?.holds ?? []);
  readonly shadow = computed(() => this._response()?.mode === 'shadow');
  /** The gate is shadow or on per the last answer: the dashboard cards show only then. */
  readonly enabled = computed(() => {
    const mode = this._response()?.mode;
    return mode === 'shadow' || mode === 'on';
  });

  constructor() {
    // A scan pass writes flips and holds; `scan` fires ~1/s while a scan runs.
    const scan = inject(EventStream).changes('scan', { minIntervalMs: MARKET_DATA_MIN_INTERVAL_MS });
    effect(() => {
      scan();
      untracked(() => this.refresh());
    });
  }

  refresh(): void {
    const request = ++this.latest;
    this.api.marketIntraday().subscribe({
      next: (res) => {
        if (request !== this.latest) return;
        this._response.set(res ?? null);
        this._status.set('ready');
      },
      error: (err: unknown) => {
        if (request !== this.latest) return;
        console.error('intraday: /market/intraday failed; the segment and cards stay hidden', err);
        this._response.set(null);
        this._status.set('error');
      },
    });
  }
}
