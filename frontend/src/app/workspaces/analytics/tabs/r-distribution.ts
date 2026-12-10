import { AnalyticsRHistogram, LedgerScope, RHistogramBin } from '../../../api/models';
import {
  R_BASIS_LABEL, WEAK_LEDGER_NOTE, isSmallN, ledgerLabel, nCaption, signedR,
} from '../../../ui/chart/aggregate-caption';
import { HistogramBin, HistogramMarker } from '../../../ui/histogram';
import { num } from '../../../ui/format';

/** v255 §2.2 -- the server's R histogram, worded and placed for `sb-histogram`. */
export interface RDistribution {
  bins: HistogramBin[];
  markers: HistogramMarker[];
  caption: string;
  exTop: string | null;
  smallN: boolean;
  summary: string;
}

/** `−1.5`, `0`, `+2`: an edge keeps only the decimals it has. */
function edge(value: number): string {
  if (value === 0) return '0';
  return `${value < 0 ? '−' : '+'}${Math.abs(value)}`;
}

export function binLabel(b: RHistogramBin): string {
  if (b.lo === null) return `< ${edge(b.hi ?? 0)}R`;
  if (b.hi === null) return `≥ ${edge(b.lo)}R`;
  return `${edge(b.lo)} to ${edge(b.hi)}R`;
}

/** Every bin left of zero starts with a minus, the open one after its `<`. */
export function isLossBin(bin: HistogramBin): boolean {
  return /^(?:< )?−/.test(bin.label);
}

const holds = (b: RHistogramBin, r: number): boolean =>
  (b.lo === null || r >= b.lo) && (b.hi === null || r < b.hi);

/** Where `r` falls in bin units; mid-bin in an open bin, which has no scale. */
export function rPosition(r: number, bins: readonly RHistogramBin[]): number {
  const index = Math.max(0, bins.findIndex((b) => holds(b, r)));
  const { lo, hi } = bins[index];
  return lo === null || hi === null ? index + 0.5 : index + (r - lo) / (hi - lo);
}

function marker(name: string, r: number | null, h: AnalyticsRHistogram, muted: boolean): HistogramMarker[] {
  if (r === null) return [];
  return [{ position: rPosition(r, h.bins), label: `${name} ${signedR(r)}`, muted }];
}

/** Null when there is nothing to draw: no payload, or an empty scope. */
export function rDistribution(h: AnalyticsRHistogram | null, ledger: LedgerScope): RDistribution | null {
  if (!h || h.n === 0 || !h.bins.length) return null;
  const smallN = isSmallN(h.n);
  const mean = `mean ${signedR(h.mean_r)}`;
  const median = `median ${signedR(h.median_r)}`;
  return {
    bins: h.bins.map((b) => ({ label: binLabel(b), count: b.n })),
    markers: [...marker('mean', h.mean_r, h, smallN), ...marker('median', h.median_r, h, smallN)],
    caption: [
      mean, median, nCaption(h.n), ledgerLabel(ledger), R_BASIS_LABEL,
      ...(ledger === 'main' ? [] : [WEAK_LEDGER_NOTE]),
      ...(h.skipped_n > 0 ? [`${h.skipped_n} without a computable R left out`] : []),
    ].join(' · '),
    exTop: h.mean_r_ex_top === null ? null : `${signedR(h.mean_r_ex_top)} without the top trade`,
    smallN,
    summary: `R distribution, N=${num(h.n, 0)}, ${mean}, ${median}`,
  };
}
