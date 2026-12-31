import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

import { MarketStatus } from '../../api/models';
import { oldPriceLabel, staleThresholdS } from '../attention/attention';
import { PHASE_WORDS } from '../attention/phase-words';
import { Flash } from '../flash';
import { num } from '../format';
import { Icon } from '../icon';

export interface LivePillInput {
  price: number | null;
  /** The previous different live price; null before the second tick. */
  prior: number | null;
  ageS: number | null;
  status: MarketStatus | null;
  windowS: number;
}

export interface LivePillState {
  text: string;
  arrow: 'up' | 'down' | null;
  state: 'live' | 'stale' | 'closed';
  chip: string | null;
}

/** The last live price of one ticker and the different one before it. */
export interface PriceTick {
  ticker: string | null;
  price: number | null;
  prior: number | null;
}

/** The tick memory: a repeat or a missing price changes nothing, another ticker starts over. */
export function nextTick(
  source: { ticker: string | null; price: number | null }, previous: PriceTick | undefined,
): PriceTick {
  if (!previous || previous.ticker !== source.ticker) return { ...source, prior: null };
  if (source.price === null || source.price === previous.price) return previous;
  return { ...source, prior: previous.price };
}

export function quoteAgeS(asOf: string | null, nowMs: number): number | null {
  const at = asOf === null ? Number.NaN : Date.parse(asOf);
  return Number.isFinite(at) ? Math.max(0, (nowMs - at) / 1000) : null;
}

function arrowFor(price: number, prior: number | null): 'up' | 'down' | null {
  if (prior === null || price === prior) return null;
  return price > prior ? 'up' : 'down';
}

function freshness(i: LivePillInput): Pick<LivePillState, 'state' | 'chip'> {
  // v267: the pill stays on the session, not the phase `marketClosed` reads: outside regular hours it says Market closed.
  if (i.status !== null && i.status.session !== 'regular') return { state: 'closed', chip: PHASE_WORDS.closed.label };
  const stale = i.status?.session === 'regular' && i.ageS !== null && i.ageS >= staleThresholdS(i.status, i.windowS);
  return stale ? { state: 'stale', chip: oldPriceLabel(i.ageS) } : { state: 'live', chip: null };
}

/** v255 §4: what the pill says, by v253's session-aware stale rule; null without a price. */
export function livePill(i: LivePillInput): LivePillState | null {
  if (i.price === null || !Number.isFinite(i.price)) return null;
  return { text: num(i.price), arrow: arrowFor(i.price, i.prior), ...freshness(i) };
}

/**
 * v255 §4 -- the live last-price tag. The flash is on the inner span: it
 * fades its background to transparent, which on the opaque pill would show
 * the candles through it. Not a live region: a price ticks too often to read out.
 */
@Component({
  selector: 'sb-live-pill',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Flash, Icon],
  host: {
    role: 'img',
    '[attr.aria-label]': 'name()',
    '[attr.data-state]': 'state().state',
    '[style.top.px]': 'y()',
  },
  template: `
    <span class="value" [sbFlash]="price()">{{ state().text }}@if (state().arrow; as way) { <sb-icon [name]="way" /> }</span>
    @if (state().chip; as chip) { <span class="chip">{{ chip }}</span> }
  `,
  styleUrl: './live-pill.component.scss',
})
export class LivePill {
  readonly state = input.required<LivePillState>();
  /** The raw price, for the flash. */
  readonly price = input.required<number | null>();
  /** Centre of the pill, px from the top of the plot. */
  readonly y = input.required<number>();

  protected readonly name = computed(() => {
    const { text, arrow, chip } = this.state();
    return [`Live price ${text}`, arrow, chip].filter(Boolean).join(', ');
  });
}
