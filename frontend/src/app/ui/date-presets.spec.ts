import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';

import { DATE_PRESETS, datePresetRange, localIsoDate, matchingPreset, rangeSummary } from './date-presets';

/** Thursday 17 December 2026, a minute before local midnight: a UTC reading would roll the day in UTC- zones. */
const THU = new Date(2026, 11, 17, 23, 59);

describe('date presets (v277 §2.2, correction 3)', () => {
  it('lists Today, This week, This month and All, in that order', () => {
    expect(DATE_PRESETS.map((p) => [p.value, p.label])).toEqual([
      ['today', 'Today'], ['week', 'This week'], ['month', 'This month'], ['all', 'All'],
    ]);
  });

  it('makes Today run from today to today on the local calendar', () => {
    expect(datePresetRange('today', THU)).toEqual({ from: '2026-12-17', to: '2026-12-17' });
  });

  it.each([
    ['a Thursday', new Date(2026, 11, 17, 9), '2026-12-14'],
    ['the Monday itself, at midnight', new Date(2026, 11, 21, 0, 0), '2026-12-21'],
    ['a Sunday, the last day of a Monday week', new Date(2026, 11, 20, 12), '2026-12-14'],
    ['a week that began last month', new Date(2026, 8, 2, 12), '2026-08-31'],
    ['a week that began last year', new Date(2027, 0, 1, 12), '2026-12-28'],
  ])('starts This week on Monday and leaves it open (%s)', (_case, now, monday) => {
    expect(datePresetRange('week', now)).toEqual({ from: monday, to: null });
  });

  it('starts This month on the 1st and leaves it open', () => {
    expect(datePresetRange('month', new Date(2026, 1, 28, 12))).toEqual({ from: '2026-02-01', to: null });
  });

  it('gives All no bounds', () => {
    expect(datePresetRange('all', THU)).toEqual({ from: null, to: null });
  });

  it('pads single-digit months and days', () => {
    expect(localIsoDate(new Date(2027, 0, 5, 8))).toBe('2027-01-05');
  });

  it('reads the local calendar day, never the UTC one', () => {
    // CI runs in UTC, where the THU cases cannot catch a UTC reading; the source can.
    const source = readFileSync(join(process.cwd(), 'src/app/ui/date-presets.ts'), 'utf8');
    expect(source).not.toContain('toISOString');
    expect(source).not.toMatch(/getUTC/);
  });

  it('names the preset a range equals, and null for any other range', () => {
    expect(matchingPreset('2026-12-17', '2026-12-17', THU)).toBe('today');
    expect(matchingPreset('2026-12-14', null, THU)).toBe('week');
    expect(matchingPreset('2026-12-01', null, THU)).toBe('month');
    expect(matchingPreset(null, null, THU)).toBe('all');
    expect(matchingPreset('2026-12-01', '2026-12-10', THU)).toBeNull();
  });

  it('words a range for the trigger', () => {
    expect(rangeSummary(null, null)).toBe('Any date');
    expect(rangeSummary('2026-04-01', null)).toBe('From 2026-04-01');
    expect(rangeSummary(null, '2026-04-28')).toBe('Until 2026-04-28');
    expect(rangeSummary('2026-04-01', '2026-04-28')).toBe('2026-04-01 – 2026-04-28');
  });
});
