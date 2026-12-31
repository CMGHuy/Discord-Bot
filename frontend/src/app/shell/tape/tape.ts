import {
  ChangeDetectionStrategy, Component, ElementRef, afterRenderEffect, computed, inject, signal,
  viewChild,
} from '@angular/core';
import { RouterLink } from '@angular/router';

import { TapeRow, TapeShock } from '../../api/models';
import { MarketIndexStore } from '../../stores/market-index.store';
import { TapeFeed } from '../../stores/tape-feed';
import { TapeStore } from '../../stores/tape.store';
import { MarketValue } from '../../ui/market-value';
import { Hint } from '../../ui/hint';
import { Flash } from '../../ui/flash';
import { ABSENT, fixed, num, pct } from '../../ui/format';
import { TAPE_MIN_DURATION_S, tapeDurationSeconds } from './tape-speed';

/** Yahoo symbol -> the label the tile shows. `/market/tape` echoes back the
 *  literal symbol it was asked to price, which is never what a reader wants
 *  to see next to a price. */
export const INDEX_LABELS: Record<string, string> = {
  '^GSPC': 'S&P 500',
  '^NDX': 'Nasdaq 100',
  '^DJI': 'Dow Jones',
  '^VIX': 'VIX',
};

function proxyLabel(r: TapeRow): string | null {
  return r.is_proxy ? `${r.proxy_symbol ?? 'ETF'} proxy` : null;
}

const NA = 'n/a';
/** A market move, signed both ways: '+' on a rise, a true minus on a fall
 *  (spec v240 §1, via `fixed`), no sign on a flat or rounded-away reading. */
const signed = (v: number, digits: number): string => {
  const text = fixed(v, digits);
  return v > 0 && Number(text) !== 0 ? `+${text}` : text;
};
const atr = (v: number | null) => (v === null ? NA : `${signed(v, 2)} ATR`);

function sinceUtc(iso: string | null): string {
  const at = iso ? new Date(iso) : null;
  return at && !Number.isNaN(at.getTime()) ? ` since ${at.toISOString().slice(11, 16)} UTC` : '';
}

/** v210: the badge's tooltip -- label, since and the last reading's numbers. */
export function shockSummary(s: TapeShock): string {
  const vix = s.vix_missing || s.vix_level === null ? 'VIX missing'
    : `VIX ${s.vix_level.toFixed(2)} (${s.vix_chg_pct === null ? NA : `${signed(s.vix_chg_pct, 1)}%`})`;
  const sectors = s.sectors_down === null || s.sectors_total === null
    ? NA : `${s.sectors_down}/${s.sectors_total}`;
  return [
    `Market state ${s.label}${sinceUtc(s.since)}`,
    `breadth ${s.breadth_pct === null ? NA : `${s.breadth_pct.toFixed(0)}%`}`,
    `sectors ${sectors}`, `SPY ${atr(s.spy_atr_move)}`, `QQQ ${atr(s.qqq_atr_move)}`, vix,
  ].join(' · ');
}

/** One row of either source, reshaped to the one tile template needs. */
interface Tile {
  key: string;
  label: string;
  price: number | null;
  change_pct: number | null;
  link: string | null;
  context_label: string | null;
  context_kind: string | null;
  proxyLabel: string | null;
  asOf: string | null;
  refreshing: boolean;
  error: string | null;
}

/**
 * The shell's one topbar tape — combines the fixed market indices and the
 * flagged watchlist symbols into a single scrolling strip, indices first
 * (spec: they orient the reader before the per-symbol detail does).
 *
 * Replaces the earlier two-lane split (`MarketLane`/`NamesLane`, each its
 * own `:host { flex: 1 1 0% }` half of `.topbar-tape`) on direct request:
 * splitting the bar evenly wasted half of it on the four-index lane while
 * starving the often much longer watchlist lane. One combined track means
 * there is only ever one width to divide, and it goes to whichever content
 * actually needs it.
 *
 * The track is rendered twice and translated -50% (`tape.css`'s
 * `tape-slide` keyframes) so the loop has no snap-back — same convention
 * the two lanes this replaces already used.
 */
/** v194 A3: what a proxy tile's figure is. One hint for the lane: the tiles
 *  are links, and a hint button cannot sit inside a link. */
export const TAPE_PROXY_HINT = "Yahoo had no value; an ETF tracking this index stands in. Change only, never the ETF's price.";

@Component({
  selector: 'sb-tape',
  standalone: true,
  imports: [RouterLink, Flash, MarketValue, Hint],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './tape.component.scss',
  template: `
    <div class="lane" role="region" aria-label="Market tape"
         [attr.title]="asOfTime() === ABSENT ? null : 'Tape data as of ' + asOfTime()">
      <div class="cap-row">
        <div class="cap">Mkt</div>
        @if (hasProxy()) {
          <sb-hint [text]="proxyHint" label="About proxy figures" align="left" />
        }
      </div>
      <!-- data-marquee: tiles slide past both edges by design (faded there);
           the layout audit's clipped check skips text inside it. -->
      <div class="viewport" data-marquee>
        <div class="track" #track [style.animation-duration.s]="duration()">
          @for (pass of [0, 1]; track pass) {
            @for (tile of tiles(); track tile.key) {
              <!-- sb-hit: the strip stays 32px; touch widths get a 44px hit area. -->
              <a class="tile sb-hit" [routerLink]="tile.link" [sbFlash]="tile.change_pct"
                 [attr.aria-hidden]="pass === 1 ? 'true' : null"
                 [attr.tabindex]="tile.link && pass !== 1 ? null : -1">
                <span class="sym">{{ tile.label }}</span>
                @if (tile.proxyLabel) {
                  @if (tile.change_pct !== null) {
                    <span [class.up]="up(tile)" [class.down]="down(tile)">{{ pct(tile.change_pct) }}</span>
                  }
                  <span class="ctx proxy">{{ tile.proxyLabel }}</span>
                } @else if (tile.price !== null) {
                  <span class="px" [class.up]="up(tile)" [class.down]="down(tile)">{{ num(tile.price) }}</span>
                  @if (tile.change_pct !== null) {
                    <span [class.up]="up(tile)" [class.down]="down(tile)">{{ pct(tile.change_pct) }}</span>
                  }
                } @else {
                  <span class="ctx muted">no price</span>
                }
                @if (tile.context_label) {
                  <span class="ctx" [class.muted]="tile.context_kind === 'earnings'">
                    {{ tile.context_label }}
                  </span>
                }
                <!-- v201: the price's age and refresh spinner. -->
                <sb-market-value [asOf]="tile.asOf" [refreshing]="tile.refreshing" [error]="tile.error" />
              </a>
            }
          }
        </div>
      </div>
    </div>
    @if (shock(); as s) {
      <div class="shock-badge" role="status" [attr.data-label]="s.label"
           [attr.title]="shockTitle()" [attr.aria-label]="shockTitle()">
        <span class="shock-cap">State</span>
        <span class="shock-label">{{ s.label }}</span>
        @if (s.vix_missing) {
          <span class="shock-vix">VIX missing</span>
        }
      </div>
    }
  `,
})
export class Tape {
  private readonly market = inject(MarketIndexStore);
  private readonly tape = inject(TapeStore);
  private readonly feed = inject(TapeFeed);
  protected readonly shock = this.feed.shock;
  protected readonly shockTitle = computed(() => { const s = this.shock(); return s ? shockSummary(s) : null; });
  protected readonly num = num;
  protected readonly pct = pct;
  protected readonly ABSENT = ABSENT;

  private readonly trackRef = viewChild<ElementRef<HTMLElement>>('track');
  /** Measured from the track's own rendered width (after every render the
   *  row data could have changed it) rather than a fixed duration -- see
   *  tape-speed.ts. */
  protected readonly duration = signal(TAPE_MIN_DURATION_S);

  protected readonly proxyHint = TAPE_PROXY_HINT;

  protected readonly tiles = computed<Tile[]>(() => {
    const indices: Tile[] = this.market.rows().map((r) => ({
      key: `idx:${r.symbol}`,
      label: INDEX_LABELS[r.symbol] ?? r.symbol,
      price: r.price,
      change_pct: r.change_pct,
      link: null,
      context_label: null,
      context_kind: null,
      proxyLabel: proxyLabel(r),
      asOf: r.price_as_of ?? null,
      refreshing: r.price_refreshing ?? false,
      error: r.price_error ?? null,
    }));
    const stocks: Tile[] = this.tape.rows().map((r) => ({
      key: `stk:${r.symbol}`,
      label: r.symbol,
      price: r.price,
      change_pct: r.change_pct,
      link: `/watchlist/${r.symbol}`,
      context_label: r.context_label,
      context_kind: r.context_kind,
      proxyLabel: proxyLabel(r),
      asOf: r.price_as_of ?? null,
      refreshing: r.price_refreshing ?? false,
      error: r.price_error ?? null,
    }));
    return [...indices, ...stocks];
  });

  protected readonly hasProxy = computed(() => this.tiles().some((t) => t.proxyLabel !== null));

  /** Whichever source has answered — the two stores refetch on the same
   *  `scan` event, so they age together in practice. */
  protected readonly asOf = computed(() => this.tape.asOf() ?? this.market.asOf());

  constructor() {
    afterRenderEffect(() => {
      // Read for reactivity, not value -- the track element itself does not
      // change when the row data does, so without a signal read here this
      // effect would run once on first render (an empty track) and never
      // again. Same reasoning as the two components this replaces.
      this.tiles();
      const el = this.trackRef()?.nativeElement;
      if (el) this.duration.set(tapeDurationSeconds(el.scrollWidth));
    });
  }

  protected up(tile: { change_pct: number | null }): boolean {
    return tile.change_pct !== null && tile.change_pct >= 0;
  }

  protected down(tile: { change_pct: number | null }): boolean {
    return tile.change_pct !== null && tile.change_pct < 0;
  }

  protected readonly asOfTime = computed(() => {
    const iso = this.asOf();
    if (!iso) return ABSENT;
    const parsed = new Date(iso);
    if (Number.isNaN(parsed.getTime())) return ABSENT;
    return parsed.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
  });
}
