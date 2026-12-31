import { ChangeDetectionStrategy, Component, inject } from '@angular/core';

import { DataSourcesHealth } from '../../api/models';
import { SystemStore } from '../../stores/system.store';
import { num } from '../../ui/format';
import { Icon } from '../../ui/icon';
import { Panel } from '../../ui/layout';
import { Sparkline } from '../../ui/sparkline';
import { NotificationHealthPanel } from './notification-health-panel';
import { ProviderHealthPanel } from './provider-health-panel';
import { SwallowedErrorsPanel } from './swallowed-errors-panel';

/** v106: "Alpaca · IEX" when Alpaca serves the live path, else the plain
 *  pre-v106 source. Moved from risk.ts with its panel (v195 §5.1). */
export function dataSourceName(ds: DataSourcesHealth): string {
  return ds.enabled ? `Alpaca · ${ds.feed.toUpperCase()}` : 'yfinance only';
}

/** How often the live path fell back to yfinance, over how many scans. */
export function fallbackText(ds: DataSourcesHealth): string {
  if (ds.fallback_rate === null) return `no Alpaca traffic yet (${ds.scans} scans)`;
  return `${(ds.fallback_rate * 100).toFixed(1)}% fallback (${ds.scans} scans)`;
}

/** The last scan's duration. An unknown one is the bare em dash: a unit
 *  after "no value" (Risk printed `—s`) reads like a measurement. */
export function scanSecondsText(seconds: number | null): string {
  return seconds === null ? num(null) : `${num(seconds, 1)}s`;
}

/**
 * System → Providers (v195 §5.1): where the data comes from and whether the
 * scanner is keeping up. Four panels, one question -- "can I trust what the
 * other pages show right now?":
 *
 * - *Data providers* and *Swallowed errors* (v148, `GET /system/health`),
 *   reused as they were on the Scan tab.
 * - *Data source* and *Scan health* (v106, the `scan_health` block of
 *   `GET /risk`), moved from Risk, which now shows only risk. The freshness
 *   chip in the top bar (V195-17) carries the one figure that must stay
 *   visible everywhere; this tab is the detail behind it.
 *
 * Each read fails on its own: a failed `/risk` keeps the provider rows and
 * says which read is stale, and the reverse.
 */
@Component({
  selector: 'sb-providers-tab',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Panel, Sparkline, ProviderHealthPanel, SwallowedErrorsPanel, NotificationHealthPanel, Icon],
  template: `
    <sb-notification-health-panel
      [health]="store.health()?.notifications ?? null"
      [stale]="store.healthError() !== null"
    />
    <sb-provider-health-panel [health]="store.health()" [stale]="store.healthError() !== null" />

    <!-- v106: where live bars and prices come from, and how often Alpaca
         misses. A fallback price is still a real price, so the rate is
         information; an open breaker is the caution -- every eligible
         symbol is on yfinance until it closes. -->
    <sb-panel heading="Data source">
      @if (store.dataSources(); as ds) {
        <div class="sources" [class.warn]="ds.breaker_open">
          <span class="source-name">@if (ds.breaker_open) {<sb-icon class="glyph" name="risk" title="" />}{{ sourceName(ds) }}</span>
          @if (ds.enabled) {
            <span class="source-rate num">{{ fallback(ds) }}</span>
          }
        </div>
        @if (ds.enabled && ds.breaker_open) {
          <p class="note warn">
            <sb-icon class="glyph" name="risk" title="" />Alpaca breaker open — live prices are coming from yfinance until it closes.
          </p>
        }
      } @else {
        <p class="none">No data-source reading yet.</p>
      }
    </sb-panel>

    <sb-panel heading="Scan health">
      <div class="scan">
        <div class="scan-figures">
          <span class="scan-latest num">{{ seconds(store.scanLatestS()) }}</span>
          <span class="scan-label">Last scan</span>
        </div>
        @if (store.scanDurations().length) {
          <sb-sparkline
            [points]="store.scanDurations()"
            label="Recent scan durations, in seconds"
          />
        }
      </div>
      @if (store.scanSlowdown()) {
        <!-- Amber, not red: a slow scan is a caution about freshness, not a
             loss. It matters because stale scans mean every figure on the
             other pages is older than it looks. -->
        <p class="note warn">
          <sb-icon class="glyph" name="risk" title="" />Scans are running slower than usual — setups and prices may be stale.
        </p>
      }
    </sb-panel>

    <sb-swallowed-errors-panel [health]="store.health()" [stale]="store.healthError() !== null" />

    @if (store.healthError(); as message) {
      <p class="error" role="alert">Data providers, swallowed errors and notification delivery: {{ message }}</p>
    }
    @if (store.riskError(); as message) {
      <p class="error" role="alert">Scan health and data source: {{ message }}</p>
    }
  `,
  styleUrl: './providers-tab.component.scss',
})
export class ProvidersTab {
  protected readonly store = inject(SystemStore);

  protected readonly sourceName = dataSourceName;
  protected readonly fallback = fallbackText;
  protected readonly seconds = scanSecondsText;
}
