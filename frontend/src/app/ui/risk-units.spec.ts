import { describe, expect, it } from 'vitest';

import { ABSENT, MINUS } from './format';
import { riskUnits } from './risk-units';

/* v195 section 5.2: open risk and cap headroom show money and % of account side by
 * side, against the dollar-risk cap. Never one unit alone, never an
 * invented figure. */
describe('riskUnits', () => {
  // Merged (v268) from "renders money and % of account together, money first", "rounds the
  // money to whole units and keeps two decimals on the percentage", "renders zero risk as zero
  // in both units, unsigned" and "prints a money part that rounds to zero unsigned (v240
  // Decision 10)". Each row's checks are [riskPct, balance, symbol, expected].
  it.each([
    { case: 'money and % of account together, money first', checks: [[1.42, 100_000, '$', '1,420 $ · 1.42%'], [2, 123_456.78, '€', '2,469 € · 2.00%']] },
    { case: 'money to whole units and two decimals on the percentage', checks: [[1.25, 10_000, '$', '125 $ · 1.25%'], [0.333, 10_000, '$', '33 $ · 0.33%']] },
    { case: 'zero risk as zero in both units, unsigned', checks: [[0, 50_000, '$', '0 $ · 0.00%'], [-0, 50_000, '$', '0 $ · 0.00%']] },
    { case: 'a money part that rounds to zero unsigned (v240 Decision 10)', checks: [[-0.001, 10_000, '$', `0 $ · ${MINUS}<0.01%`], [-1.42, 100_000, '$', `${MINUS}1,420 $ · ${MINUS}1.42%`]] },
  ] as { case: string; checks: [number, number, string, string][] }[])('renders $case', ({ checks }) => {
    for (const [pct, balance, symbol, expected] of checks) expect(riskUnits(pct, balance, symbol)).toBe(expected);
  });

  it('keeps the percentage and marks the money absent when the balance is unknown', () => {
    expect(riskUnits(1.42, null, '$')).toBe(`${ABSENT} · 1.42%`);
    expect(riskUnits(1.42, undefined, '$')).toBe(`${ABSENT} · 1.42%`);
    expect(riskUnits(1.42, Number.NaN, '$')).toBe(`${ABSENT} · 1.42%`);
  });

  it('is absent as a whole when the percentage is unknown', () => {
    expect(riskUnits(null, 100_000, '$')).toBe(ABSENT);
    expect(riskUnits(undefined, 100_000, '$')).toBe(ABSENT);
    expect(riskUnits(Number.POSITIVE_INFINITY, 100_000, '$')).toBe(ABSENT);
  });

  it("keeps riskPct's floor for a sliver of risk", () => {
    expect(riskUnits(0.004, 100_000, '$')).toBe('4 $ · <0.01%');
  });

  it('puts one true minus on each part of a negative figure (headroom past the cap)', () => {
    expect(riskUnits(-0.5, 100_000, '$')).toBe(`${MINUS}500 $ · ${MINUS}0.50%`);
    expect(riskUnits(-0.5, 100_000, '$')).not.toContain('-');
    expect(riskUnits(-0.5, null, '$')).toBe(`${ABSENT} · ${MINUS}0.50%`);
  });

});
