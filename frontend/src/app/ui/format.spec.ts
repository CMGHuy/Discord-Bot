import { describe, expect, it } from 'vitest';

import { MINUS, amount, fixed, held, lossSign, money, num, pct, quantity, rMultiple, riskPct, shareCount, signFor, signed, timeInZone } from './format';

/* No prior spec file existed for format.ts; timeInZone is new (Watchlist
 * Earnings calendar) and carries real cross-timezone/DST behaviour worth
 * pinning directly rather than only through the component that uses it. */

describe('timeInZone', () => {
  it('renders the same instant differently in two timezones', () => {
    // 20:00 UTC on a summer date is 22:00 in Berlin (CEST, UTC+2).
    const iso = '2026-09-03T20:00:00+00:00';
    expect(timeInZone(iso, 'UTC')).toBe('20:00');
    expect(timeInZone(iso, 'Europe/Berlin')).toBe('22:00');
  });

  it('shifts the Berlin offset correctly across the DST boundary', () => {
    // Winter: CET is UTC+1, not the summer's UTC+2.
    const winter = '2026-01-15T20:00:00+00:00';
    expect(timeInZone(winter, 'Europe/Berlin')).toBe('21:00');
  });

  it('always renders 24-hour HH:MM regardless of viewer locale', () => {
    // en-GB is pinned explicitly so this never flips to a 12-hour clock.
    expect(timeInZone('2026-09-03T00:30:00+00:00', 'UTC')).toBe('00:30');
    expect(timeInZone('2026-09-03T13:05:00+00:00', 'UTC')).toBe('13:05');
  });

  it('renders an em dash for null, undefined or an unparseable string', () => {
    expect(timeInZone(null, 'UTC')).toBe('—');
    expect(timeInZone(undefined, 'UTC')).toBe('—');
    expect(timeInZone('not a date', 'UTC')).toBe('—');
  });
});

describe('held (v80 cell contract: minutes always present)', () => {
  // Merged (v268) from "renders minutes alone under an hour" and "keeps zero minutes under a
  // day". Each row's checks are [hours, expected].
  it.each([
    { case: 'renders minutes alone under an hour', checks: [[0.75, '45m'], [0.5, '30m']] },
    { case: 'keeps zero minutes under a day', checks: [[3, '3h 0m'], [5.2, '5h 12m']] },
  ] as { case: string; checks: [number, string][] }[])('held $case', ({ checks }) => {
    for (const [hours, expected] of checks) expect(held(hours)).toBe(expected);
  });

  it('keeps zero parts past a day', () => {
    expect(held(98.25)).toBe('4d 2h 15m');
    expect(held(96 + 5 / 60)).toBe('4d 0h 5m');
    expect(held(48)).toBe('2d 0h 0m');
    expect(held(24.25)).toBe('1d 0h 15m');
  });

  it('renders "0m" rather than blank for a duration under a minute', () => {
    expect(held(0)).toBe('0m');
  });

  it('carries a rounded minute into the hour', () => {
    expect(held(59.999 / 60)).toBe('1h 0m');
  });

  it('renders an em dash for null or undefined', () => {
    expect(held(null)).toBe('—');
    expect(held(undefined)).toBe('—');
  });
});

describe('signed', () => {
  // Merged (v268) from "prefixes a plus so gain is legible without colour" and "renders zero
  // without a sign, because zero has none".
  it.each([
    { case: 'a plus prefix so gain is legible without colour', value: 1.5, expected: '+1.50' },
    { case: 'zero without a sign, because zero has none', value: 0, expected: '0.00' },
  ])('signed renders $case', ({ value, expected }) => {
    expect(signed(value)).toBe(expected);
  });

  it('uses a real minus sign, not a hyphen', () => {
    // U+2212. A hyphen is narrower than a digit and breaks tabular alignment
    // down a column, which is the entire reason numerics are mono here.
    expect(signed(-1.5)).toBe('−2.00'.replace('2.00', '1.50'));
  });

  it('renders absence as the em dash, not as zero', () => {
    expect(signed(null)).toBe('—');
    expect(signed(undefined)).toBe('—');
  });

  it('honours a decimals override', () => {
    expect(signed(1.5, 1)).toBe('+1.5');
  });
});

describe('amount (v85: the hero balance figure needs grouped thousands)', () => {
  // Merged (v268) from "groups thousands so a six-figure balance is legible" and "renders
  // absence as the em dash, not as zero".
  it.each([
    { case: 'groups thousands so a six-figure balance is legible', value: 997480.01, expected: '997,480.01 €' },
    { case: 'renders absence as the em dash, not as zero', value: null, expected: '—' },
  ])('amount $case', ({ value, expected }) => {
    expect(amount(value, '€')).toBe(expected);
  });

  it('prints a true minus for a negative balance and leaves rounded zero unsigned', () => {
    expect(amount(-5, '€')).toBe('−5.00 €');
    expect(amount(-0.004, '€')).toBe('0.00 €');
  });
});

describe('money', () => {
  // Merged (v268) from "groups thousands and signs a gain", "signs a loss with one true minus,
  // not a hyphen and not a doubled sign (v195 correction 5)" and "renders absence as the em
  // dash, not as zero".
  it.each([
    { case: 'a gain with grouped thousands and a plus sign', value: 12345.6, expected: '+12,345.60 €' },
    { case: 'a loss with one true minus, not a hyphen and not a doubled sign (v195 correction 5)', value: -1234.5, expected: '−1,234.50 €' },
    { case: 'absence as the em dash, not as zero', value: null, expected: '—' },
  ])('renders $case', ({ value, expected }) => {
    expect(money(value, '€')).toBe(expected);
  });
});

describe('quantity (v183: a share count, decimals are a ceiling)', () => {
  it('drops trailing zeros and groups thousands', () => {
    expect(quantity(25)).toBe('25');
    expect(quantity(1234.567)).toBe('1,234.57');
    expect(quantity(12.5)).toBe('12.5');
  });

  it('honours a custom ceiling and shows the placeholder for an absent value', () => {
    expect(quantity(1.23456, 4)).toBe('1.2346');
    expect(quantity(null)).toBe('—');
    expect(quantity(undefined)).toBe('—');
  });
});

describe('shareCount (v194 B4: fractional shares are not rounded to whole)', () => {
  it('renders integers bare and keeps one or two decimals, trailing zeros dropped', () => {
    expect(shareCount(3)).toBe('3');
    expect(shareCount(0.5)).toBe('0.5');
    expect(shareCount(2.7)).toBe('2.7');
    expect(shareCount(2.72)).toBe('2.72');
    expect(shareCount(1234.4)).toBe('1,234.4');
  });

  it('rounds at the third decimal', () => {
    expect(shareCount(1.236)).toBe('1.24');
    expect(shareCount(1.234)).toBe('1.23');
    expect(shareCount(2.999)).toBe('3');
  });

  it('renders a real zero as 0 and absence as the em dash', () => {
    expect(shareCount(0)).toBe('0');
    expect(shareCount(null)).toBe('—');
    expect(shareCount(undefined)).toBe('—');
  });
});

describe('riskPct (v194 B5: a tiny risk never reads as zero)', () => {
  it('renders an exact zero, and -0, as 0.00%', () => {
    expect(riskPct(0)).toBe('0.00%');
    expect(riskPct(-0)).toBe('0.00%');
  });

  // Merged (v268) from "renders a non-zero value below 0.01 as <0.01%, and 0.01 itself at two
  // decimals" and "renders two grouped decimals with the unit, unsigned when positive". Each
  // row's checks are [value, expected].
  it.each([
    { case: 'a non-zero value below 0.01 as <0.01%, and 0.01 itself at two decimals', checks: [[0.002, '<0.01%'], [0.0099, '<0.01%'], [0.01, '0.01%']] },
    { case: 'two grouped decimals with the unit, unsigned when positive', checks: [[1.234, '1.23%'], [3, '3.00%'], [1234.5, '1,234.50%']] },
  ] as { case: string; checks: [number, string][] }[])('riskPct renders $case', ({ checks }) => {
    for (const [value, expected] of checks) expect(riskPct(value)).toBe(expected);
  });

  it('keeps the sign of a negative value, tiny or not, as a true minus (v240 §1)', () => {
    expect(riskPct(-1.234)).toBe('−1.23%');
    expect(riskPct(-0.002)).toBe('−<0.01%');
    expect(riskPct(-1234.5)).toBe('−1,234.50%');
    expect(riskPct(-1.234)).not.toContain('-');
  });

  it('renders absence as the em dash', () => {
    expect(riskPct(null)).toBe('—');
    expect(riskPct(undefined)).toBe('—');
  });
});

/* v195 section 1.1, correction 5: colour is never the only cue. Every P&L, R and
 * return figure carries an explicit sign, and a loss carries U+2212, the
 * same glyph signed() has always used: a hyphen is narrower than a digit
 * even in a mono face, so a column of hyphen-negatives does not align. */
describe('v195: a true minus on every signed figure', () => {
  const HYPHEN = '-';

  it('exports the minus sign once, as U+2212', () => {
    expect(MINUS).toBe('−');
    expect(MINUS).not.toBe(HYPHEN);
  });

  it('signs pct both ways and keeps its decimals', () => {
    expect(pct(1.5)).toBe('+1.50%');
    expect(pct(-1.5)).toBe('−1.50%');
    expect(pct(-12.34, 1)).toBe('−12.3%');
    expect(pct(0)).toBe('0.00%');
    expect(pct(-0)).toBe('0.00%');
    expect(pct(null)).toBe('—');
    expect(pct(undefined)).toBe('—');
  });

  it('signs money both ways, groups the magnitude and keeps the unit suffix', () => {
    expect(money(12345.6, '€')).toBe('+12,345.60 €');
    expect(money(-212, '$', 0)).toBe('−212 $');
    expect(money(-1234567.891, '$')).toBe('−1,234,567.89 $');
    expect(money(0, '€')).toBe('0.00 €');
    expect(money(-0, '€')).toBe('0.00 €');
    expect(money(null, '€')).toBe('—');
  });

  it('signs an R multiple both ways', () => {
    expect(rMultiple(1.84)).toBe('+1.84R');
    expect(rMultiple(-0.3)).toBe('−0.30R');
    expect(rMultiple(0)).toBe('0.00R');
    expect(rMultiple(null)).toBe('—');
  });

  it('prints no hyphen-minus from any signed helper', () => {
    for (const value of [-1, -2.5, -1234.567]) {
      for (const text of [pct(value), pct(value, 0), money(value, '$'), money(value, '€', 0), rMultiple(value), signed(value)]) {
        expect(text, `${value} -> ${text}`).not.toContain(HYPHEN);
        expect(text.startsWith(MINUS), `${value} -> ${text}`).toBe(true);
      }
    }
  });

  it('leaves the unsigned level formatter unsigned and zero unsigned', () => {
    expect(amount(1420, '$', 0)).toBe('1,420 $');
    expect(signed(0)).toBe('0.00');
  });
});

/* v240 §1 (index Decision 9): the plain-number sites (metric cards and
 * chips, R labels, chart tooltips) print a true minus on a loss, no plus on
 * a gain, and no sign on a value that rounds to zero. */
describe('fixed (v240: a true minus on plain numbers)', () => {
  it('prints a loss with U+2212 and keeps the decimals', () => {
    expect(fixed(-2.5, 2)).toBe('−2.50');
    expect(fixed(-0.26, 1)).toBe('−0.3');
    expect(fixed(-1234.567, 0)).toBe('−1235');
    expect(fixed(-2.5, 2)).not.toContain('-');
  });

  it('prints a gain and zero without a sign', () => {
    expect(fixed(2.5, 2)).toBe('2.50');
    expect(fixed(0, 2)).toBe('0.00');
    expect(fixed(-0, 2)).toBe('0.00');
  });

  it('never prints a signed zero for a loss that rounds away', () => {
    expect(fixed(-0.004, 2)).toBe('0.00');
    expect(fixed(-0.04, 1)).toBe('0.0');
    expect(fixed(-0.4, 0)).toBe('0');
    expect(fixed(-0.005, 2)).toBe('−0.01');
  });

  it('does not group thousands, like the toFixed it replaces', () => {
    expect(fixed(12345.6, 1)).toBe('12345.6');
    expect(fixed(-12345.6, 1)).toBe(`${MINUS}12345.6`);
  });
});

/* v240 (index Decision 10, partner 2026-11-23): a value that rounds to zero
 * prints unsigned in every signed helper, as in fixed(): never "−0.00" or
 * "+0.00", because a zero has no sign. */
describe('v240: no signed zero from any signed helper', () => {
  it('prints a loss that rounds to zero unsigned', () => {
    expect(pct(-0.004)).toBe('0.00%');
    expect(pct(-0.4, 0)).toBe('0%');
    expect(money(-0.004, '€')).toBe('0.00 €');
    expect(money(-0.4, '$', 0)).toBe('0 $');
    expect(rMultiple(-0.004)).toBe('0.00R');
    expect(signed(-0.004)).toBe('0.00');
    expect(signed(-0.04, 1)).toBe('0.0');
  });

  it('prints a gain that rounds to zero unsigned', () => {
    expect(pct(0.004)).toBe('0.00%');
    expect(money(0.004, '€')).toBe('0.00 €');
    expect(rMultiple(0.004)).toBe('0.00R');
    expect(signed(0.004)).toBe('0.00');
  });

  it('keeps the sign on the smallest value that does not round away', () => {
    expect(pct(-0.006)).toBe('−0.01%');
    expect(money(-0.006, '€')).toBe('−0.01 €');
    expect(rMultiple(0.006)).toBe('+0.01R');
    expect(signed(-0.006)).toBe('−0.01');
    expect(money(-1234567.891, '$')).toBe('−1,234,567.89 $');
  });

  it('prints no sign at all on any rounded-away value', () => {
    for (const value of [-0.004, 0.004, -0, 0]) {
      for (const text of [pct(value), pct(value, 0), money(value, '$'), money(value, '€', 0), rMultiple(value), signed(value)]) {
        expect(text, `${value} -> ${text}`).not.toMatch(/^[+−-]/);
      }
    }
  });
});

/* v240 V240-12b: signFor and lossSign are the sign rule the local
 * formatters outside format.ts share (index Decision 10). */
describe('v240: signFor and lossSign', () => {
  it('signFor signs a printed magnitude only when it holds a non-zero digit', () => {
    expect(signFor(1.2, '1.20')).toBe('+');
    expect(signFor(-1.2, '1.20')).toBe(MINUS);
    expect(signFor(-0.004, '0.00')).toBe('');
    expect(signFor(0.004, '0.00')).toBe('');
    expect(signFor(0, '0')).toBe('');
    expect(signFor(-0, '0.00')).toBe('');
    expect(signFor(-0.001, '<0.01')).toBe(MINUS);
  });

  it('lossSign puts a true minus on a visible loss and nothing else', () => {
    expect(lossSign(-1.2, '1.20')).toBe(MINUS);
    expect(lossSign(-1234.5, '1,234.50')).toBe(MINUS);
    expect(lossSign(1.2, '1.20')).toBe('');
    expect(lossSign(-0.004, '0.00')).toBe('');
    expect(lossSign(-0.4, '0 $')).toBe('');
    expect(lossSign(0, '0.00')).toBe('');
    expect(lossSign(-0, '0.00')).toBe('');
  });
});

describe('plain grouping and quantity signs (v240)', () => {
  it('preserves grouping and uses a true minus for a visible loss', () => {
    expect(num(-1234.56)).toBe('−1,234.56');
    expect(quantity(-1234.5)).toBe('−1,234.5');
  });

  it('prints a negative number that rounds away without a sign', () => {
    expect(num(-0.004)).toBe('0.00');
    expect(num(-0)).toBe('0.00');
    expect(quantity(-0.004)).toBe('0');
  });
});
