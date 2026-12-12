import { ChangeDetectionStrategy, Component, computed, inject, input } from '@angular/core';

import { MarketStatus, ProviderHealthRow, SystemHealth } from '../../api/models';
import { LiveValuesStore } from '../../stores/live-values.store';
import { ABSENT, dateTime, num, share } from '../../ui/format';
import { Hint } from '../../ui/hint';
import { Panel } from '../../ui/layout';

/** One rendered row. The text is built here rather than in the template so
 *  the spec can pin "unknown renders —, never 0%" without a DOM. */
export interface ProviderHealthLine {
  at: string;
  tickers: string;
  fallback: string;
  fallbackBreach: boolean;
  empty: string;
  emptyBreach: boolean;
  oldPrint: string;
  stale: string;
}

const isKnown = (value: number | null | undefined): value is number =>
  value !== null && value !== undefined;

/** v223: the "Old prints" column's header hint. */
export const OLD_PRINT_HINT = 'Old IEX prints re-asked from yfinance, share of live-price asks';

/** v266: the daily-bar guard line's hint. */
export const RTH_GUARD_HINT =
  'New Alpaca daily bars are checked against 30-minute bars before they are stored. ' +
  'Held: a field moved by prints outside 04:00-20:00 New York, so the bar was kept out of the daily cache ' +
  'and retried next cycle. Unexplained: a difference nothing outside the day session explains; ' +
  'it is logged and counted, never held. Both are totals since v266.';

/** v266: the guard line's text, built here so the spec can pin it without a DOM. */
export interface RthGuardLine {
  held: string;
  unexplained: string;
  heldBreach: boolean;
}

/** Dashes before the first market status; otherwise both totals, and any held bar marked. */
export function rthGuardLine(status: MarketStatus | null, held: number, unexplained: number): RthGuardLine {
  if (status === null) return { held: ABSENT, unexplained: ABSENT, heldBreach: false };
  return { held: num(held, 0), unexplained: num(unexplained, 0), heldBreach: held > 0 };
}

/** A fraction as an unsigned percentage with one decimal; unknown → "—".
 *  `share`, not `pct`: a rate is a level, not a gain or a loss. */
export function rateText(rate: number | null | undefined): string {
  return isKnown(rate) ? share(rate * 100, 1) : ABSENT;
}

/** The comparison the bot alerts on (`ops_watch.provider_verdict`): strictly
 *  above `pct / 100`. An unknown rate never breaches. */
export function breaches(rate: number | null | undefined, pct: number): boolean {
  return isKnown(rate) && rate > pct / 100;
}

function emptyText(row: ProviderHealthRow): string {
  return isKnown(row.empty_symbols)
    ? `${num(row.empty_symbols, 0)} (${rateText(row.empty_rate)})`
    : ABSENT;
}

/** Server order (newest first) is kept. */
export function providerLines(health: SystemHealth | null): ProviderHealthLine[] {
  if (!health) return [];
  const { fallback_pct, empty_pct } = health.thresholds;
  return health.providers.map((row) => ({
    at: dateTime(row.at),
    tickers: num(row.tickers, 0),
    fallback: rateText(row.provider_fallback_rate),
    fallbackBreach: breaches(row.provider_fallback_rate, fallback_pct),
    empty: emptyText(row),
    emptyBreach: breaches(row.empty_rate, empty_pct),
    oldPrint: rateText(row.old_print_rate),
    stale: num(row.stale_symbols, 0),
  }));
}

/**
 * v148 — the last 20 scans' provider figures, newest first.
 *
 * A breach is marked in the danger colour AND with the words "over limit":
 * colour alone fails anyone who cannot tell the red apart, and this is the
 * table someone reads to decide whether the data feed is broken.
 * v266: above the table, the RTH guard's held and unexplained daily-bar totals.
 */
@Component({
  selector: 'sb-provider-health-panel',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Panel, Hint],
  template: `
    <sb-panel heading="Data providers">
      <p class="explain">
        Recent scans, newest first. The ops channel is alerted when fallback is above {{ fallbackPct() }}% or empty is above {{ emptyPct() }}% of a scan.
        Stale counts frames whose last bar is older than the previous NYSE session; it is shown here, not alerted on.
        Old prints are old IEX prints outside regular hours re-asked from yfinance, as a share of live-price asks; it is shown here, not alerted on.
      </p>
      <p class="explain" data-testid="rth-guard">
        Daily-bar guard<sb-hint [text]="rthGuardHint" label="About the daily-bar guard" align="left" />:
        <span class="num" [class.breach]="guard().heldBreach">{{ guard().held }} held@if (guard().heldBreach) {<span class="flag"> · kept out of the daily cache</span>}</span>
        · <span class="num">{{ guard().unexplained }} unexplained</span>
      </p>
      @if (lines().length) {
        <div class="scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">Scan</th>
                <th scope="col" class="right">Tickers</th>
                <th scope="col" class="right">Fallback</th>
                <th scope="col" class="right">Empty</th>
                <th scope="col" class="right">Old prints<sb-hint [text]="oldPrintHint" label="About old prints" align="left" /></th>
                <th scope="col" class="right">Stale</th>
              </tr>
            </thead>
            <tbody>
              @for (line of lines(); track $index) {
                <tr>
                  <td>{{ line.at }}</td>
                  <td class="num right">{{ line.tickers }}</td>
                  <td class="num right" [class.breach]="line.fallbackBreach">{{ line.fallback }}@if (line.fallbackBreach) {<span class="flag"> · over limit</span>}</td>
                  <td class="num right" [class.breach]="line.emptyBreach">{{ line.empty }}@if (line.emptyBreach) {<span class="flag"> · over limit</span>}</td>
                  <td class="num right">{{ line.oldPrint }}</td>
                  <td class="num right">{{ line.stale }}</td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      } @else {
        @if (current() === null) {
          <p class="explain">Provider health unavailable.</p>
        } @else {
          <p class="explain">No scan recorded yet.</p>
        }
      }
    </sb-panel>
  `,
  styleUrl: './provider-health-panel.component.scss',
})
export class ProviderHealthPanel {
  readonly health = input<SystemHealth | null>(null);
  /** True after a failed refresh: show unavailable, never an empty table as current. */
  readonly stale = input(false);
  protected readonly oldPrintHint = OLD_PRINT_HINT;
  protected readonly rthGuardHint = RTH_GUARD_HINT;
  private readonly live = inject(LiveValuesStore);
  /** From `/market/updates`, not `/system/health`: shown even when the scan table is unavailable. */
  protected readonly guard = computed(() =>
    rthGuardLine(this.live.status(), this.live.rthGuardMismatches(), this.live.rthGuardUnexplained()));

  protected readonly current = computed(() => this.stale() ? null : this.health());
  protected readonly lines = computed(() => providerLines(this.current()));
  protected readonly fallbackPct = computed(() => this.current()?.thresholds.fallback_pct ?? ABSENT);
  protected readonly emptyPct = computed(() => this.current()?.thresholds.empty_pct ?? ABSENT);
}
