import { describe, expect, it } from 'vitest';

import {
  EMPTY_SCOPE_TEXT, R_BASIS_LABEL, SMALL_N, WEAK_LEDGER_NOTE,
  isSmallN, ledgerLabel, nCaption, signedR,
} from './aggregate-caption';

/* v255 spec §2.4 / D4: every aggregate names its N, its ledger and its basis,
 * and below 30 trades says it is too few to judge. One module so the three
 * overview charts cannot word it three ways. */

describe('aggregate captions (v255 §2.4)', () => {
  it('pins the copy the spec and the partner ruled on', () => {
    expect(R_BASIS_LABEL).toBe('realised, before tax; gross of fees');
    expect(EMPTY_SCOPE_TEXT).toBe('No closed trades in this scope. Widen the dates or ledger.');
    expect(WEAK_LEDGER_NOTE).toBe('includes weak-ledger trades (unvalidated)');
    expect(SMALL_N).toBe(30);
  });

  it('names each ledger scope', () => {
    expect(ledgerLabel('main')).toBe('main ledger');
    expect(ledgerLabel('weak')).toBe('weak ledger');
    expect(ledgerLabel('both')).toBe('main + weak ledgers');
  });

  it('calls N below 30 small, 30 and above not', () => {
    expect(isSmallN(0)).toBe(true);
    expect(isSmallN(29)).toBe(true);
    expect(isSmallN(30)).toBe(false);
    expect(isSmallN(782)).toBe(false);
  });

  it('says too few to judge only for a non-empty small N', () => {
    expect(nCaption(12)).toBe('N=12, too few trades to judge');
    expect(nCaption(30)).toBe('N=30');
    expect(nCaption(1234)).toBe('N=1,234');
    expect(nCaption(0)).toBe('N=0');
  });

  it('signs R with a true minus, and a dash for no value', () => {
    expect(signedR(0.214)).toBe('+0.21R');
    expect(signedR(-0.1)).toBe('−0.10R');
    expect(signedR(-0.1)).not.toContain('-');
    expect(signedR(0)).toBe('0.00R');
    expect(signedR(-0.001)).toBe('0.00R');
    expect(signedR(4.1, 1)).toBe('+4.1R');
    expect(signedR(null)).toBe('—');
    expect(signedR(Number.NaN)).toBe('—');
  });
});
