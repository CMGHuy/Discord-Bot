import { describe, expect, it } from 'vitest';

import { Preferences } from '../api/models';
import {
  ALL_PER_PAGE,
  API_MAX_PER_PAGE,
  PER_PAGE_OPTIONS,
  clearTableColumns,
  readTableColumns,
  readTableDensity,
  readTablePerPage,
  writeTableColumns,
  writeTableDensity,
  perPageForApi,
  writeTablePerPage,
} from './table-prefs';

/* SR12. These are pure functions over a plain object, so they are tested
 * directly rather than through a store — the tolerance below is the whole
 * reason the "columns carry an order" reversal is safe, and it deserves to be
 * pinned somewhere a store's plumbing cannot obscure it. */

describe('readTableColumns', () => {
  const baseline = ['num', 'status', 'ticker'];

  it('returns the baseline when nothing is stored', () => {
    expect(readTableColumns({}, 'trades', 'compact', baseline)).toEqual(baseline);
  });

  it('honours a stored order', () => {
    const prefs = { 'tables.trades.compact.columns': ['ticker', 'num', 'status'] };
    expect(readTableColumns(prefs, 'trades', 'compact', baseline))
      .toEqual(['ticker', 'num', 'status']);
  });

  it('drops a stored key that is no longer a column', () => {
    // The plan's version of this case expects ['ticker', 'num'] — which
    // contradicts the very next test AND the plan's own implementation
    // snippet. Both cannot hold: 'status' is a baseline column missing from
    // the stored order, so the append rule that stops a new column being
    // hidden must also apply here. Dropping 'deleted_col' is what this test
    // is actually about, and that still holds.
    const prefs = { 'tables.trades.compact.columns': ['ticker', 'deleted_col', 'num'] };
    const result = readTableColumns(prefs, 'trades', 'compact', baseline);
    expect(result).not.toContain('deleted_col');
    expect(result).toEqual(['ticker', 'num', 'status']);
  });

  it('appends a baseline column absent from the stored order, never hides it', () => {
    // A layout saved before a column existed must not make that column
    // undiscoverable — it appears at the end instead.
    const prefs = { 'tables.trades.compact.columns': ['ticker'] };
    expect(readTableColumns(prefs, 'trades', 'compact', baseline))
      .toEqual(['ticker', 'num', 'status']);
  });

  it('survives a stored value of the wrong type', () => {
    expect(readTableColumns({ 'tables.trades.compact.columns': 'nonsense' } as Preferences,
                            'trades', 'compact', baseline)).toEqual(baseline);
  });

  it('survives non-string entries inside the stored array', () => {
    const prefs = { 'tables.trades.compact.columns': ['ticker', 42, null] } as Preferences;
    expect(readTableColumns(prefs, 'trades', 'compact', baseline))
      .toEqual(['ticker', 'num', 'status']);
  });

  // Merged (v268) from "keeps the two densities independent" and "keeps two tables independent".
  it.each([
    { case: 'the two densities', prefs: { 'tables.trades.full.columns': ['ticker'] } },
    { case: 'two tables', prefs: { 'tables.dashboard.compact.columns': ['ticker'] } },
  ])('keeps $case independent', ({ prefs }) => {
    expect(readTableColumns(prefs, 'trades', 'compact', baseline)).toEqual(baseline);
  });

  it('does not alias the baseline it was given', () => {
    // Returning the caller's array would let a later sort mutate the default.
    const result = readTableColumns({}, 'trades', 'compact', baseline);
    result.reverse();
    expect(baseline).toEqual(['num', 'status', 'ticker']);
  });
});

describe('readTableDensity', () => {
  it('defaults to compact', () => {
    expect(readTableDensity({}, 'trades')).toBe('compact');
  });

  // Merged (v268) from "reads a stored density" and "rejects a value that is not a density".
  it.each([
    { case: 'reads a stored density', stored: 'full', expected: 'full' },
    { case: 'rejects a value that is not a density', stored: 'enormous', expected: 'compact' },
  ])('$case', ({ stored, expected }) => {
    expect(readTableDensity({ 'tables.trades.density': stored }, 'trades')).toBe(expected);
  });
});

describe('readTablePerPage', () => {
  it('defaults to 10 on desktop and 5 on tablet and phone', () => {
    expect(readTablePerPage({}, 'trades')).toBe(10);
    expect(readTablePerPage({}, 'trades', false)).toBe(10);
    expect(readTablePerPage({}, 'trades', true)).toBe(5);
  });

  it('keeps desktop and compact choices apart', () => {
    const prefs: Preferences = { 'tables.trades.desktop.per_page': 50 };
    expect(readTablePerPage(prefs, 'trades', false)).toBe(50);
    expect(readTablePerPage(prefs, 'trades', true)).toBe(5);
  });

  it('ignores the pre-v167 single key', () => {
    expect(readTablePerPage({ 'tables.trades.per_page': 50 }, 'trades')).toBe(10);
  });

  it('rejects a value outside the offered set', () => {
    // Otherwise a hand-edited preference asks the server for an unbounded page.
    expect(readTablePerPage({ 'tables.trades.desktop.per_page': 5000 }, 'trades')).toBe(10);
    expect(readTablePerPage({ 'tables.trades.desktop.per_page': 25 }, 'trades')).toBe(10);
  });

  it('rejects a non-number', () => {
    expect(readTablePerPage({ 'tables.trades.desktop.per_page': '50' } as Preferences, 'trades')).toBe(10);
  });

  it('offers 5 / 10 / 20 / 50 / 100 / All', () => {
    expect([...PER_PAGE_OPTIONS]).toEqual([5, 10, 20, 50, 100, ALL_PER_PAGE]);
  });

  it('accepts All as a stored value', () => {
    expect(readTablePerPage({ 'tables.trades.compact.per_page': ALL_PER_PAGE }, 'trades', true))
      .toBe(ALL_PER_PAGE);
  });
});

describe('the writers', () => {
  it('round-trip through their readers', () => {
    let prefs: Preferences = {};
    prefs = writeTableDensity(prefs, 'trades', 'full');
    prefs = writeTableColumns(prefs, 'trades', 'full', ['ticker', 'num']);
    prefs = writeTablePerPage(prefs, 'trades', false, 50);

    expect(readTableDensity(prefs, 'trades')).toBe('full');
    expect(readTableColumns(prefs, 'trades', 'full', ['num', 'ticker'])).toEqual(['ticker', 'num']);
    expect(readTablePerPage(prefs, 'trades')).toBe(50);
  });

  it('do not mutate the preferences they are given', () => {
    // The store holds these in signal state; mutating in place would change
    // it without anything noticing that it changed.
    const original: Preferences = {};
    writeTableDensity(original, 'trades', 'full');
    expect(original).toEqual({});
  });

  it('leave other keys alone', () => {
    const prefs: Preferences = { 'tables.dashboard.density': 'full' };
    const next = writeTableDensity(prefs, 'trades', 'compact');
    expect(next['tables.dashboard.density']).toBe('full');
  });
});

describe('clearTableColumns', () => {
  it('forgets one density and leaves the other alone', () => {
    let prefs: Preferences = {};
    prefs = writeTableColumns(prefs, 'trades', 'compact', ['ticker']);
    prefs = writeTableColumns(prefs, 'trades', 'full', ['num']);

    const next = clearTableColumns(prefs, 'trades', 'compact');

    // Compact reverted to the baseline order; full kept its arrangement,
    // with the unlisted baseline column appended as always.
    expect(next['tables.trades.compact.columns']).toBeUndefined();
    expect(next['tables.trades.full.columns']).toEqual(['num']);
    expect(readTableColumns(next, 'trades', 'full', ['ticker', 'num']))
      .toEqual(['num', 'ticker']);
  });

  it('deletes rather than storing the baseline as a choice', () => {
    // Storing today's defaults would stop the table ever picking up
    // tomorrow's.
    const prefs = writeTableColumns({}, 'trades', 'compact', ['ticker']);
    expect(clearTableColumns(prefs, 'trades', 'compact'))
      .not.toHaveProperty('tables.trades.compact.columns');
  });
});

describe('perPageForApi', () => {
  it('sends the documented cap for All', () => {
    // 0 is what the collection endpoint rejects outright -- _positive_int
    // requires a positive value -- so the translation happens once, here,
    // rather than at every call site.
    expect(perPageForApi(ALL_PER_PAGE)).toBe(API_MAX_PER_PAGE);
    expect(API_MAX_PER_PAGE).toBe(200);
  });

  it('passes an ordinary page size straight through', () => {
    expect(perPageForApi(25)).toBe(25);
  });
});

// --- SR17: shared definitions, separate preferences -----------------------

describe('Dashboard and Trades share columns but not preferences', () => {
  const baseline = ['num', 'status', 'ticker'];

  it('arranging one table does not rearrange the other', () => {
    // Spec v18 Decision 6 reverses workspaces v14 Decision 5: the two panels
    // render the same column DEFINITIONS, so they cannot drift -- but they
    // are read for different reasons, at a glance and in depth, so a layout
    // that suits one is not a layout that suits the other.
    const prefs = writeTableColumns({}, 'dashboard', 'compact', ['ticker', 'num']);

    expect(readTableColumns(prefs, 'dashboard', 'compact', baseline))
      .toEqual(['ticker', 'num', 'status']);
    expect(readTableColumns(prefs, 'trades', 'compact', baseline)).toEqual(baseline);
  });

  it('keeps their densities apart too', () => {
    const prefs = writeTableDensity({}, 'dashboard', 'full');

    expect(readTableDensity(prefs, 'dashboard')).toBe('full');
    expect(readTableDensity(prefs, 'trades')).toBe('compact');
  });
});

// --- SR18: the expansion is the complement of the visible set -------------

describe('what the expansion should show', () => {
  // The rule, expressed over the same data the component computes from: the
  // expansion holds every column the current density is NOT showing. Tested
  // here rather than through the workspace because it is set arithmetic, and
  // rendering a whole workspace to assert it would obscure that.
  const all = ['num', 'status', 'ticker', 'strategy', 'horizon', 'held'];
  const pinned = ['actions'];

  function hidden(visible: string[]): string[] {
    const shown = new Set(visible);
    return all.filter((k) => !shown.has(k) && !pinned.includes(k));
  }

  it('holds everything compact leaves out', () => {
    expect(hidden(['num', 'status', 'ticker'])).toEqual(['strategy', 'horizon', 'held']);
  });

  it('shrinks as the visible set grows', () => {
    // Switching to Full must empty the expansion of what Full now shows --
    // otherwise the same field appears twice on one screen.
    expect(hidden([...all])).toEqual([]);
  });

  it('never lists a pinned column', () => {
    expect(hidden(['num'])).not.toContain('actions');
  });
});

describe('readTableColumns — pickable columns outside the baseline (v277 §2.4)', () => {
  const baseline = ['ticker', 'status'];
  const pickable = ['num', 'ticker', 'status', 'entry'];

  it('keeps a stored column the picker offers, in its saved place', () => {
    const prefs = { 'tables.trades.compact.columns': ['num', 'ticker', 'status'] };
    expect(readTableColumns(prefs, 'trades', 'compact', baseline, pickable)).toEqual(['num', 'ticker', 'status']);
  });

  it('appends missing baseline keys only, never every pickable one, and still drops unknown keys', () => {
    const prefs = { 'tables.trades.compact.columns': ['gone', 'num'] };
    expect(readTableColumns(prefs, 'trades', 'compact', baseline, pickable)).toEqual(['num', 'ticker', 'status']);
  });

  it('shows the bare baseline when nothing is stored', () => {
    expect(readTableColumns({}, 'trades', 'compact', baseline, pickable)).toEqual(baseline);
  });
});
