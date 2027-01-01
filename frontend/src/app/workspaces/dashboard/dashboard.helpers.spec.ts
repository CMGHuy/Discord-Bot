import { describe, expect, it } from 'vitest';

import {
  deriveCancelledVisible,
  deriveClosedVisible,
  deriveOpenVisible,
  expectedPnlPct,
  expectedR,
  expectedSlPct,
  liveUnrealizedAmount,
  livePnlPct,
  reconcileReorder,
  visibleForTab,
} from './dashboard.helpers';
import { COMPACT_COLUMNS, FULL_COLUMNS } from '../trades/trades.columns';

describe('deriveClosedVisible', () => {
  // Merged (v268) from "drops the live price but keeps the shared Held column",
  // "drops "status" -- every row here is closed, so it would repeat the
  // heading", "does not add a synthetic column when "opened_at" is hidden" and
  // "drops "direction" -- it folds into the Confidence cell instead". 'num' stays
  // in the status case: since 2026-09-14 it is a real shortId+link column
  // (dashboard.ts's numCell), not the em-dash it used to be, so a closed row's
  // plan id is exactly as useful as an open one's.
  it.each([
    { case: 'drops the live price but keeps the shared Held column',
      base: ['ticker', 'now', 'plan', 'opened_at', 'closed_at'],
      expected: ['ticker', 'plan', 'opened_at', 'closed_at'] },
    { case: 'drops "status" -- every row here is closed, so it would repeat the heading',
      base: ['num', 'status', 'ticker', 'pnl_pct', 'opened_at'],
      expected: ['num', 'ticker', 'pnl_pct', 'opened_at'] },
    { case: 'does not add a synthetic column when "opened_at" is hidden',
      base: ['ticker', 'plan', 'now'], expected: ['ticker', 'plan'] },
    { case: 'drops "direction" -- it folds into the Confidence cell instead',
      base: ['direction', 'confidence_level', 'opened_at'], expected: ['confidence_level', 'opened_at'] },
  ])('narrows the closed columns: $case', ({ base, expected }) => {
    expect(deriveClosedVisible(base)).toEqual(expected);
  });

  it('keeps Held in its normal position', () => {
    const base = ['ticker', 'held', 'opened_at'];
    expect(deriveClosedVisible(base)).toEqual(base);
  });
});

describe('deriveOpenVisible', () => {
  it('drops "closed_at" and leaves everything else in place', () => {
    const base = ['num', 'status', 'ticker', 'opened_at', 'closed_at', 'pnl_pct'];
    expect(deriveOpenVisible(base)).toEqual(['num', 'status', 'ticker', 'opened_at', 'pnl_pct']);
  });

  it('is a no-op when "closed_at" is not present', () => {
    const base = ['num', 'status', 'ticker'];
    expect(deriveOpenVisible(base)).toEqual(base);
  });

  it('drops "direction" -- it folds into the Confidence cell instead', () => {
    const base = ['num', 'direction', 'confidence_level', 'now'];
    expect(deriveOpenVisible(base)).toEqual(['num', 'confidence_level', 'now']);
  });
});

describe('the Badge column on the Dashboard', () => {
  // A saved layout from before the column was removed still lists it.
  const base = ['ticker', 'badge', 'plan'];

  it.each(['ACTIVE', 'PENDING', 'PARTIAL', 'CLOSED', 'CANCELLED'])('is never shown on the %s tab', (tab) => {
    expect(visibleForTab(tab, base)).toEqual(['ticker', 'plan']);
  });

  it('is not restored to the saved layout by a reorder', () => {
    expect(reconcileReorder(['plan', 'ticker'], base)).toEqual(['plan', 'ticker']);
  });
});

describe('reconcileReorder', () => {
  // Merged (v268) from "restores "now" when the Closed group omits it",
  // "restores "closed_at" when an Active/Pending/Partial group reorders" and
  // "restores "direction" when a drag drops it, since every group omits it".
  it.each([
    { case: '"now" when the Closed group omits it', order: ['num', 'opened_at'],
      base: ['num', 'now', 'opened_at'], expected: ['num', 'opened_at', 'now'] },
    { case: '"closed_at" when an Active/Pending/Partial group reorders', order: ['num', 'ticker'],
      base: ['num', 'ticker', 'closed_at'], expected: ['num', 'ticker', 'closed_at'] },
    { case: '"direction" when a drag drops it, since every group omits it', order: ['num', 'ticker'],
      base: ['num', 'ticker', 'direction'], expected: ['num', 'ticker', 'direction'] },
  ])('restores $case', ({ order, base, expected }) => {
    expect(reconcileReorder(order, base)).toEqual(expected);
  });

  it('does not reintroduce "now"/"closed_at" the base list never had', () => {
    // The user's own picker choice hid these -- a drag inside one group must
    // not resurrect a column another part of the UI deliberately removed.
    const order = ['num', 'ticker'];
    const base = ['num', 'ticker'];
    expect(reconcileReorder(order, base)).toEqual(['num', 'ticker']);
  });

  it('leaves an order that already carries both columns untouched', () => {
    const order = ['num', 'now', 'closed_at'];
    const base = ['num', 'now', 'closed_at'];
    expect(reconcileReorder(order, base)).toEqual(['num', 'now', 'closed_at']);
  });

  it('restores "status" after a drag inside the Closed table', () => {
    // Closed drops both (see CLOSED_DROPS). Without this a drag there would
    // delete them from the OTHER three groups' tables too. 'num' is not
    // one of these any more (2026-09-14) -- Closed no longer drops it, so
    // it is already in `order` and needs no restoring.
    const order = ['num', 'ticker', 'pnl_pct', 'held'];
    const base = ['num', 'status', 'ticker', 'pnl_pct', 'held'];
    expect(reconcileReorder(order, base)).toEqual([
      'num', 'ticker', 'pnl_pct', 'held', 'status',
    ]);
  });
});

describe('expectedPnlPct', () => {
  // Merged (v268) from "is positive for a bullish row whose target sits above
  // entry", "is positive for a bearish row whose target sits below entry", "is
  // negative for a bearish row whose target sits above entry" and "falls back to
  // trigger_price for a PENDING stop-entry row with no fill yet" (the fallback is
  // the one PlanCell uses for its own first-number display).
  it.each([
    { case: 'is positive for a bullish row whose target sits above entry',
      entry: 100, trigger_price: null, target: 110, direction: 'bullish', expected: 10 },
    { case: 'is positive for a bearish row whose target sits below entry',
      entry: 100, trigger_price: null, target: 90, direction: 'bearish', expected: 10 },
    { case: 'is negative for a bearish row whose target sits above entry',
      entry: 100, trigger_price: null, target: 110, direction: 'bearish', expected: -10 },
    { case: 'falls back to trigger_price for a PENDING stop-entry row with no fill yet',
      entry: null, trigger_price: 100, target: 110, direction: 'bullish', expected: 10 },
  ])('expectedPnlPct $case', ({ entry, trigger_price, target, direction, expected }) => {
    expect(expectedPnlPct({ entry, trigger_price, target, direction })).toBeCloseTo(expected);
  });

  it('is null once neither entry nor trigger_price, or no target, is known', () => {
    expect(expectedPnlPct({ entry: null, trigger_price: null, target: 110, direction: 'bullish' }))
      .toBeNull();
    expect(expectedPnlPct({ entry: 100, trigger_price: null, target: null, direction: 'bullish' }))
      .toBeNull();
    expect(expectedPnlPct({ entry: 0, trigger_price: null, target: 110, direction: 'bullish' }))
      .toBeNull();
  });
});

describe('expectedR', () => {
  // Merged (v268) from "is the reward:risk ratio for a bullish row", "... for a
  // bearish row" and "falls back to trigger_price for a PENDING stop-entry row
  // with no fill yet". The bullish case risks 100-90 for 120-100 (2R), the
  // bearish one 110-100 for 100-80 (2R).
  it.each([
    { case: 'is the reward:risk ratio for a bullish row',
      entry: 100, trigger_price: null, target: 120, stop_loss: 90, direction: 'bullish' },
    { case: 'is the reward:risk ratio for a bearish row',
      entry: 100, trigger_price: null, target: 80, stop_loss: 110, direction: 'bearish' },
    { case: 'falls back to trigger_price for a PENDING stop-entry row with no fill yet',
      entry: null, trigger_price: 100, target: 120, stop_loss: 90, direction: 'bullish' },
  ])('expectedR $case (2R)', ({ entry, trigger_price, target, stop_loss, direction }) => {
    expect(expectedR({ entry, trigger_price, target, stop_loss, direction })).toBeCloseTo(2);
  });

  it('is null when the stop is missing or equals entry (zero risk)', () => {
    expect(
      expectedR({ entry: 100, trigger_price: null, target: 120, stop_loss: null, direction: 'bullish' }),
    ).toBeNull();
    expect(
      expectedR({ entry: 100, trigger_price: null, target: 120, stop_loss: 100, direction: 'bullish' }),
    ).toBeNull();
  });

  it('is null once neither entry nor trigger_price, or no target, is known', () => {
    expect(
      expectedR({ entry: null, trigger_price: null, target: 120, stop_loss: 90, direction: 'bullish' }),
    ).toBeNull();
    expect(
      expectedR({ entry: 100, trigger_price: null, target: null, stop_loss: 90, direction: 'bullish' }),
    ).toBeNull();
  });
});

describe('expectedSlPct', () => {
  // Merged (v268) from "is negative for a bullish row whose stop sits below
  // entry", "is negative for a bearish row whose stop sits above entry" and
  // "falls back to trigger_price for a PENDING stop-entry row with no fill yet".
  it.each([
    { case: 'is negative for a bullish row whose stop sits below entry',
      entry: 100, trigger_price: null, stop_loss: 90, direction: 'bullish' },
    { case: 'is negative for a bearish row whose stop sits above entry',
      entry: 100, trigger_price: null, stop_loss: 110, direction: 'bearish' },
    { case: 'falls back to trigger_price for a PENDING stop-entry row with no fill yet',
      entry: null, trigger_price: 100, stop_loss: 90, direction: 'bullish' },
  ])('expectedSlPct $case (-10%)', ({ entry, trigger_price, stop_loss, direction }) => {
    expect(expectedSlPct({ entry, trigger_price, stop_loss, direction })).toBeCloseTo(-10);
  });

  it('is null once neither entry nor trigger_price, or no stop, is known', () => {
    expect(expectedSlPct({ entry: null, trigger_price: null, stop_loss: 90, direction: 'bullish' }))
      .toBeNull();
    expect(expectedSlPct({ entry: 100, trigger_price: null, stop_loss: null, direction: 'bullish' }))
      .toBeNull();
  });
});

describe('livePnlPct', () => {
  // Merged (v268) from "is positive for a bullish row trading above entry", "is
  // negative for a bullish row trading below entry", "is positive for a bearish
  // row trading below entry" and "falls back to trigger_price for a PENDING
  // stop-entry row with no fill yet".
  it.each([
    { case: 'is positive for a bullish row trading above entry',
      entry: 100, trigger_price: null, current_price: 105, direction: 'bullish', expected: 5 },
    { case: 'is negative for a bullish row trading below entry',
      entry: 100, trigger_price: null, current_price: 95, direction: 'bullish', expected: -5 },
    { case: 'is positive for a bearish row trading below entry',
      entry: 100, trigger_price: null, current_price: 95, direction: 'bearish', expected: 5 },
    { case: 'falls back to trigger_price for a PENDING stop-entry row with no fill yet',
      entry: null, trigger_price: 100, current_price: 110, direction: 'bullish', expected: 10 },
  ])('livePnlPct $case', ({ entry, trigger_price, current_price, direction, expected }) => {
    expect(livePnlPct({ entry, trigger_price, current_price, direction })).toBeCloseTo(expected);
  });

  it('is null once neither entry nor trigger_price, or no current_price, is known', () => {
    expect(livePnlPct({ entry: null, trigger_price: null, current_price: 105, direction: 'bullish' }))
      .toBeNull();
    expect(livePnlPct({ entry: 100, trigger_price: null, current_price: null, direction: 'bullish' }))
      .toBeNull();
  });
});

describe('liveUnrealizedAmount', () => {
  // Merged (v268) from "is the full price move times shares before any leg has
  // realized" ((105-100) * 10 = 50), "is HALVED for a PARTIAL row whose
  // open_shares reflects a realized TP1 leg" (same move, half the shares still
  // exposed: (105-100) * 5 = 25, not 50) and "is negative for a bearish row
  // trading against direction".
  it.each([
    { case: 'is the full price move times shares before any leg has realized',
      open_shares: 10, direction: 'bullish', expected: 50 },
    { case: 'is HALVED for a PARTIAL row whose open_shares reflects a realized TP1 leg',
      open_shares: 5, direction: 'bullish', expected: 25 },
    { case: 'is negative for a bearish row trading against direction',
      open_shares: 10, direction: 'bearish', expected: -50 },
  ])('liveUnrealizedAmount $case', ({ open_shares, direction, expected }) => {
    expect(liveUnrealizedAmount({ entry: 100, current_price: 105, open_shares, direction }))
      .toBeCloseTo(expected);
  });

  // Merged (v268) from "is null for a PENDING row -- no fill means no shares
  // bought yet" (unlike livePnlPct this does NOT fall back to trigger_price: a
  // percentage can be projected before a fill, a dollar figure cannot) and "is
  // null once current_price is unknown".
  it.each([
    { case: 'for a PENDING row -- no fill means no shares bought yet',
      entry: null, current_price: 105, open_shares: null },
    { case: 'once current_price is unknown', entry: 100, current_price: null, open_shares: 10 },
  ])('is null $case', ({ entry, current_price, open_shares }) => {
    expect(liveUnrealizedAmount({ entry, current_price, open_shares, direction: 'bullish' })).toBeNull();
  });
});

const ALL = ['ticker', 'status', 'confidence_level', 'entry', 'now', 'plan',
             'pnl_pct', 'r_multiple', 'hold', 'opened_at', 'closed_at'];

describe('deriveCancelledVisible', () => {
  it('drops the columns a never-filled plan cannot fill', () => {
    const cancelled = deriveCancelledVisible(ALL);
    for (const dead of ['now', 'pnl_pct', 'r_multiple', 'hold']) {
      expect(cancelled).not.toContain(dead);
    }
  });

  it('keeps what a cancelled plan does have', () => {
    const cancelled = deriveCancelledVisible(ALL);
    for (const kept of ['ticker', 'status', 'plan', 'closed_at', 'opened_at', 'confidence_level']) {
      expect(cancelled).toContain(kept);
    }
  });

  it('folds direction into the confidence cell, like every other tab', () => {
    expect(deriveCancelledVisible([...ALL, 'direction'])).not.toContain('direction');
  });
});

describe('visibleForTab', () => {
  it('routes each tab to its own column set', () => {
    expect(visibleForTab('ACTIVE', ALL)).toEqual(deriveOpenVisible(ALL));
    expect(visibleForTab('PENDING', ALL)).toEqual(deriveOpenVisible(ALL));
    expect(visibleForTab('PARTIAL', ALL)).toEqual(deriveOpenVisible(ALL));
    expect(visibleForTab('CLOSED', ALL)).toEqual(deriveClosedVisible(ALL));
    expect(visibleForTab('CANCELLED', ALL)).toEqual(deriveCancelledVisible(ALL));
  });

  it('preserves the user’s column ORDER inside each set', () => {
    const reordered = ['status', 'ticker', ...ALL.filter((c) => !['status', 'ticker'].includes(c))];
    const out = visibleForTab('ACTIVE', reordered);
    expect(out.indexOf('status')).toBeLessThan(out.indexOf('ticker'));
  });
});

describe('Dashboard default columns (v277 §2.4)', () => {
  it.each(['PENDING', 'ACTIVE', 'PARTIAL', 'CLOSED', 'CANCELLED'])('the %s tab leads with the symbol and has no # column', (tab) => {
    for (const base of [COMPACT_COLUMNS, FULL_COLUMNS]) {
      const shown = visibleForTab(tab, [...base]);
      expect(shown[0]).toBe('ticker');
      expect(shown).not.toContain('num');
    }
  });
});
