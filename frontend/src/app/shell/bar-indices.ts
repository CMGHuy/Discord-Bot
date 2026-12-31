import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';

import { TapeRow } from '../api/models';
import { MarketIndexStore } from '../stores/market-index.store';
import { Viewport, ViewportService } from '../ui/breakpoints';
import { num, pct } from '../ui/format';
import { isInline } from '../ui/priority';
import { INDEX_LABELS } from './tape/tape';

type BarIndexSymbol = '^GSPC' | '^NDX' | '^VIX';

/** v277 §3.1, correction 17: the narrowest width each index joins the bar at.
 *  Declared, never measured; below its floor an index is in the status menu. */
export const BAR_INDEX_FLOOR: Readonly<Record<BarIndexSymbol, Viewport>> = { '^GSPC': 'sm', '^NDX': 'md', '^VIX': 'md' };

interface BarIndexLine { symbol: string; label: string; price: string | null; change: string; proxy: boolean }

function lineOf(row: TapeRow): BarIndexLine {
  const proxy = row.is_proxy ?? false;
  return {
    symbol: row.symbol,
    label: INDEX_LABELS[row.symbol] ?? row.symbol,
    // v171 D7: an ETF price must never be read as an index level.
    price: proxy || row.price === null ? null : num(row.price),
    change: pct(row.change_pct),
    proxy,
  };
}

/**
 * The bar's index figures -- v277 §3.1. Text only: the Dashboard's tape and the
 * status menu carry the ages. MarketIndexStore keeps the display order; the
 * change's colour follows its printed sign, so a rounded-away move is neutral.
 */
@Component({
  selector: 'sb-bar-indices',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { role: 'group', 'aria-label': 'Market indices' },
  template: `
    @for (line of lines(); track line.symbol) {
      <span class="bar-index" [attr.data-symbol]="line.symbol">
        <span class="bar-index-label">{{ line.label }}</span>
        @if (line.price) { <span class="bar-index-price num">{{ line.price }}</span> }
        <span class="bar-index-change num" [class.up]="line.change.startsWith('+')"
              [class.down]="line.change.startsWith('−')">{{ line.change }}</span>
        @if (line.proxy) { <span class="bar-index-proxy">proxy</span> }
      </span>
    }
  `,
  styleUrl: './bar-indices.component.scss',
})
export class BarIndices {
  private readonly viewport = inject(ViewportService).viewport;
  private readonly rows = inject(MarketIndexStore).rows;

  protected readonly lines = computed(() => this.rows()
    .filter((row) => row.symbol in BAR_INDEX_FLOOR
      && isInline(BAR_INDEX_FLOOR[row.symbol as BarIndexSymbol], this.viewport()))
    .map(lineOf));
}
