import { LedgerScope } from '../../api/models';

/**
 * v255 §2.4 / D4 -- the words every Overview aggregate carries: its N, the
 * ledger it reads and the basis of its R. The equity header (V255-15), the
 * R distribution (V255-16) and the daily-R heatmap (V255-17) all read them
 * from here, so no chart can word N or fees its own way.
 *
 * The basis is gross of fees because `r_realized` is `metrics.r_multiple`,
 * which applies none (partner ruling 2026-11-29; V255-1 recorded the check).
 * Small N follows the variance-band panel: below 30 the bars still draw, the
 * markers grey out and the header says so.
 */

export const SMALL_N = 30;
export const R_BASIS_LABEL = 'realised, before tax; gross of fees';
export const EMPTY_SCOPE_TEXT = 'No closed trades in this scope. Widen the dates or ledger.';
export const WEAK_LEDGER_NOTE = 'includes weak-ledger trades (unvalidated)';

const LEDGER_LABELS: Readonly<Record<LedgerScope, string>> = {
  main: 'main ledger',
  weak: 'weak ledger',
  both: 'main + weak ledgers',
};

export function ledgerLabel(l: LedgerScope): string {
  return LEDGER_LABELS[l];
}

/** Zero counts as small; callers show the empty state before asking. */
export function isSmallN(n: number): boolean {
  return n < SMALL_N;
}

export function nCaption(n: number): string {
  const count = `N=${n.toLocaleString('en-US')}`;
  return n > 0 && isSmallN(n) ? `${count}, too few trades to judge` : count;
}

/** `+0.21R` / `−0.10R` (U+2212) / `0.00R`; `—` when there is no value. A
 *  value that rounds to zero takes no sign. */
export function signedR(r: number | null, digits = 2): string {
  if (r === null || !Number.isFinite(r)) return '—';
  const text = Math.abs(r).toFixed(digits);
  if (Number(text) === 0) return `${text}R`;
  return `${r < 0 ? '−' : '+'}${text}R`;
}
