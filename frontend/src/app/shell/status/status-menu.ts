import { ChangeDetectionStrategy, Component, computed, inject, input } from '@angular/core';

import { IntradayTrendStore } from '../../stores/intraday-trend.store';
import { LiveValuesStore } from '../../stores/live-values.store';
import { MarketIndexStore } from '../../stores/market-index.store';
import { RegimeStore } from '../../stores/regime.store';
import { CLOCK } from '../../ui/clock';
import { num, pct } from '../../ui/format';
import { Icon } from '../../ui/icon';
import { scanAge } from '../freshness-chip';
import { KillswitchState, PHASE_WORDS, StatusEntry, phaseOf, trendWord } from '../live/live-state';
import { INDEX_LABELS } from '../tape/tape';

/** Correction 8: the menu's indices, in this order. The Dow stays on the Dashboard tape. */
export const STATUS_MENU_INDICES = ['^GSPC', '^NDX', '^VIX'] as const;

/** A tape row's `age_s` in the freshness chip's words ('just now', '5m ago'); null when the row has none. */
export function indexAge(ageS: number | null | undefined, now: number): string | null {
  if (ageS === null || ageS === undefined || !Number.isFinite(ageS)) return null;
  return scanAge(new Date(now - ageS * 1000).toISOString(), now);
}

interface IndexLine { symbol: string; label: string; price: string; change: string; age: string | null }
interface TrendLine { lead: string; numbers: string | null; words: string | null }

/**
 * The status menu body (spec v277 §3.2, corrections 8 and 9): the states that
 * need attention, trend, and the indices under one market-wide phase line.
 * The owner (sb-status-button's popover or drawer) draws the surface; this
 * sets out the groups only.
 */
@Component({
  selector: 'sb-status-menu',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icon],
  template: `
    @if (states().length) {
      <ul class="status-states" aria-label="Needs attention">
        @for (entry of states(); track entry.kind) {
          <li class="status-state" [attr.data-kind]="entry.kind" [class.tone-neg]="entry.rank <= 3">
            @if (entry.rank <= 7) { <sb-icon class="glyph" name="risk" title="" /> }
            <span>{{ entry.label }}</span>
          </li>
        }
      </ul>
    }
    @if (trend() || intraday()) {
      <section class="status-trend" aria-label="Trend">
        @if (trend(); as t) {
          <p class="trend-lead">{{ t.lead }}</p>
          @if (t.numbers) { <p class="trend-numbers num">{{ t.numbers }}</p> }
          @if (t.words) { <p class="trend-words">{{ t.words }}</p> }
        }
        @if (intraday(); as s) { <p class="trend-intraday">{{ s.text }}</p> }
      </section>
    }
    <section class="status-indices" aria-label="Indices">
      <p class="status-phase">{{ phaseLabel() }}</p>
      <ul>
        @for (line of indices(); track line.symbol) {
          <li class="status-index" [attr.data-symbol]="line.symbol">
            <span class="index-label">{{ line.label }}</span>
            <span class="index-price num">{{ line.price }}</span>
            <span class="index-change num">{{ line.change }}</span>
            @if (line.age) { <span class="index-age">{{ line.age }}</span> }
          </li>
        }
      </ul>
    </section>
  `,
  styleUrl: './status-menu.component.scss',
})
export class StatusMenu {
  readonly entries = input.required<readonly StatusEntry[]>();
  readonly killswitch = input.required<KillswitchState>();

  private readonly market = inject(MarketIndexStore);
  private readonly values = inject(LiveValuesStore);
  private readonly regime = inject(RegimeStore).banner;
  private readonly clock = inject(CLOCK);
  protected readonly intraday = inject(IntradayTrendStore).segment;

  protected readonly states = computed(() => this.entries().filter((entry) => entry.rank <= 8));

  protected readonly trend = computed<TrendLine | null>(() => {
    const banner = this.regime();
    if (!banner) return null;
    const sessions = banner.since === null ? '' : ` · ${banner.since} ${banner.since === 1 ? 'session' : 'sessions'}`;
    return { lead: `Trend: ${trendWord(banner.label)}${sessions}`, numbers: banner.numbers, words: banner.words };
  });

  protected readonly phaseLabel = computed(() => PHASE_WORDS[phaseOf(this.values.status())].label);

  protected readonly indices = computed<IndexLine[]>(() => {
    const now = this.clock();
    const bySymbol = new Map(this.market.rows().map((row) => [row.symbol, row]));
    return STATUS_MENU_INDICES.flatMap((symbol) => {
      const row = bySymbol.get(symbol);
      return row ? [{
        symbol, label: INDEX_LABELS[symbol] ?? symbol, price: num(row.price), change: pct(row.change_pct), age: indexAge(row.age_s, now),
      }] : [];
    });
  });
}
