import { describe, expect, it } from 'vitest';

import { dayTradesQuery } from '../../ui/daily-r-day-panel';
import { closedWindowLabel, closedWindowQuery, readClosedWindow } from './closed-window';

const A = '2026-11-20T00:00:00+00:00';
const B = '2026-11-21T00:00:00+00:00';

describe('readClosedWindow', () => {
  it('reads no bounds, null bounds and empty bounds as no window', () => {
    const none = [[undefined, undefined], [null, null], ['', ''], [[], []], ['', undefined]] as const;
    for (const [from, to] of none) expect(readClosedWindow(from, to)).toEqual({ kind: 'none' });
  });

  it('reads the link of the day panel', () => {
    const link = dayTradesQuery('2026-11-20');
    expect(readClosedWindow(link.closed_from, link.closed_to)).toEqual({ kind: 'window', from: A, to: B });
    expect(readClosedWindow([A], [B])).toEqual({ kind: 'window', from: A, to: B });
  });

  it('accepts Z, other offsets, seconds fractions and an empty window', () => {
    for (const [from, to] of [
      ['2026-11-20T00:00:00Z', '2026-11-21T00:00:00Z'], ['2026-11-20T00:00-05:00', '2026-11-20T06:00Z'],
      ['2026-11-20T00:00:00.000Z', '2026-11-20T00:00:00.000Z'],
    ]) expect(readClosedWindow(from, to).kind, `${from} ${to}`).toBe('window');
  });

  it('refuses one bound, a repeated bound, a naive, unreadable or reversed one', () => {
    const bad = [
      [A, undefined], [undefined, B], [A, ''], [[A, A], [B]], [A, [B, B]],
      ['2026-11-20T00:00:00', B], ['2026-11-20', '2026-11-21'], ['2026-11-20T00:00:00 00:00', B],
      ['yesterday', B], [A, '2026-13-41T00:00:00Z'], [B, A], [' ', ' '],
    ] as const;
    for (const [from, to] of bad) expect(readClosedWindow(from, to), `${from} ${to}`).toEqual({ kind: 'invalid' });
  });
});

describe('closedWindowQuery', () => {
  it('adds nothing, the two bounds, or a pair the server refuses', () => {
    expect(closedWindowQuery({ kind: 'none' })).toEqual({});
    expect(closedWindowQuery({ kind: 'window', from: A, to: B })).toEqual({ closedFrom: A, closedTo: B });
    expect(closedWindowQuery({ kind: 'invalid' })).toEqual({ closedFrom: 'invalid', closedTo: 'invalid' });
  });
});

describe('closedWindowLabel', () => {
  it('names one UTC day, however its offset is written', () => {
    const label = (from: string, to: string) => closedWindowLabel({ kind: 'window', from, to });
    expect(label(A, B)).toBe('Closed on 20 Nov 2026 (UTC)');
    expect(label('2026-11-20T01:00:00+01:00', '2026-11-21T00:00:00Z')).toBe('Closed on 20 Nov 2026 (UTC)');
  });

  it('names any other window by both ends, and nothing without one', () => {
    expect(closedWindowLabel({ kind: 'window', from: A, to: '2026-11-21T13:30:00Z' }))
      .toBe('Closed from 20 Nov 2026, 00:00 to 21 Nov 2026, 13:30 (UTC)');
    expect(closedWindowLabel({ kind: 'none' })).toBeNull();
    expect(closedWindowLabel({ kind: 'invalid' })).toBeNull();
  });
});
