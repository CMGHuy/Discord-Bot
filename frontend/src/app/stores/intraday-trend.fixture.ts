import { computed, signal } from '@angular/core';

import { IntradayFlip, IntradayHold, IntradayResponse } from '../api/models';
import { intradaySegment } from './intraday-trend.store';

/** `utc(16, 15)` -> '2026-12-01T16:15:00+00:00' (11:15 New York in December). */
export function utc(hour: number, minute: number): string {
  const two = (n: number) => String(n).padStart(2, '0');
  return `2026-12-01T${two(hour)}:${two(minute)}:00+00:00`;
}

export function intradayFlip(over: Partial<IntradayFlip> = {}): IntradayFlip {
  return { flipped_at: utc(16, 15), from_state: 'UP', to_state: 'DOWN', spy_close: 651.2,
           vwap: 652.05, ema_fast: 651.5, ema_slow: 651.9, ...over };
}

export function intradayHold(over: Partial<IntradayHold> = {}): IntradayHold {
  return { ticker: 'NVDA', direction: 'bullish', strategy: 'confluence', horizon: 'swing',
           sector: 'Technology', mode: 'on', reason: 'intraday_trend_down',
           first_held_at: utc(16, 20), last_held_at: utc(19, 35), first_entry: 142.1, first_stop: 139.5,
           released_at: null, released_entry: null, ...over };
}

export function intradayResponse(over: Partial<IntradayResponse> = {}): IntradayResponse {
  return {
    mode: 'shadow',
    session: { date: '2026-12-01', open: utc(14, 30), close: utc(21, 0), early_close: false },
    state: { state: 'DOWN', since: utc(16, 15) },
    flips: [intradayFlip({ flipped_at: utc(15, 30), from_state: 'NEUTRAL', to_state: 'UP' }), intradayFlip()],
    holds: [intradayHold()],
    ...over,
  };
}

/** A stand-in for IntradayTrendStore: `response` and `status` are writable. */
export function intradayStoreStub(res: IntradayResponse | null = intradayResponse()) {
  const response = signal<IntradayResponse | null>(res);
  const status = signal<'loading' | 'ready' | 'error'>('ready');
  return {
    response, status,
    segment: computed(() => (status() === 'ready' ? intradaySegment(response()) : null)),
    flips: computed(() => response()?.flips ?? []),
    holds: computed(() => response()?.holds ?? []),
    shadow: computed(() => response()?.mode === 'shadow'),
    enabled: computed(() => response()?.mode === 'shadow' || response()?.mode === 'on'),
    refresh: () => undefined,
  };
}
