import { EquityCurvePoint, LedgerScope } from '../../../api/models';
import { WEAK_LEDGER_NOTE, isSmallN, ledgerLabel, nCaption, signedR } from '../../../ui/chart/aggregate-caption';
import { ABSENT, amount, fixed } from '../../../ui/format';

/**
 * v255 §2.1 -- the line above the equity and drawdown panes. R comes from the
 * server's `drawdown_r`; money and percent are the largest fall of `cum_pnl`
 * and `cum_pct` (the percent of the balance at the start of the range). They
 * are three measures of one book, not one converted three ways: a trade risks
 * about 2% of the balance at its own sizing time, so fills, capped sizes and
 * balance drift pull them apart (the panel hint says so).
 */
export interface EquityHeader {
  text: string;
  weakNote: string | null;
  smallN: boolean;
  summary: string;
}

export interface DrawdownFigures {
  r: number;
  money: number;
  pct: number | null;
}

/** Largest fall below the running high; the curve starts at 0 before the first close. */
export function peakToTrough(values: readonly number[]): number {
  let peak = 0;
  let worst = 0;
  for (const value of values) {
    peak = Math.max(peak, value);
    worst = Math.max(worst, peak - value);
  }
  return worst;
}

/** Magnitudes, never negative; null with no points. */
export function maxDrawdownFigures(points: readonly EquityCurvePoint[]): DrawdownFigures | null {
  if (!points.length) return null;
  const pcts = points.map((p) => p.cum_pct).filter((v): v is number => typeof v === 'number');
  return {
    r: Math.max(...points.map((p) => p.drawdown_r)),
    money: peakToTrough(points.map((p) => p.cum_pnl)),
    pct: pcts.length === points.length ? peakToTrough(pcts) : null,
  };
}

function drawdownText(figures: DrawdownFigures | null, currency: string): string {
  if (!figures) return `max DD ${ABSENT}`;
  const money = amount(figures.money, currency, 0);
  const basis = figures.pct === null ? money : `${money} · ${fixed(figures.pct, 1)}%`;
  return `max DD ${signedR(-figures.r, 1)} (${basis})`;
}

export function equityHeader(
  points: readonly EquityCurvePoint[], streak: number | null, ledger: LedgerScope, n: number, currency: string,
): EquityHeader {
  const figures = maxDrawdownFigures(points);
  const head = `Equity curve, N=${n.toLocaleString('en-US')}`;
  return {
    text: [
      drawdownText(figures, currency), `longest losing streak ${streak ?? ABSENT}`, nCaption(n), ledgerLabel(ledger),
    ].join(' · '),
    weakNote: ledger === 'main' ? null : WEAK_LEDGER_NOTE,
    smallN: isSmallN(n),
    summary: figures ? `${head}, max drawdown ${signedR(-figures.r, 1)}` : head,
  };
}

/** What the fullscreen sheet spends on its title, toolbar, header line and the Drawdown title. */
const FULLSCREEN_CHROME = 220;
const EQUITY_SHARE = 0.65;

/** v255 §4: the pair fills the sheet; below the floors it scrolls inside it. */
export function fullscreenPairHeights(viewportHeight: number): { equity: number; drawdown: number } {
  const room = Math.max(0, viewportHeight - FULLSCREEN_CHROME);
  return {
    equity: Math.max(160, Math.round(room * EQUITY_SHARE)),
    drawdown: Math.max(100, room - Math.round(room * EQUITY_SHARE)),
  };
}
