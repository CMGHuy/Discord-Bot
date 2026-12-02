import { describe, expect, it, vi } from 'vitest';

import { HALO_LIMIT, HaloQueue } from './halo-queue';

describe('HaloQueue (spec v253 §2.2)', () => {
  it('runs three, queues the rest, ignores duplicates, drops a released waiter', () => {
    const q = new HaloQueue();
    const start = vi.fn();
    ['a', 'b', 'c', 'd', 'a', 'd'].forEach((key) => q.request(key, 9, start));
    expect([HALO_LIMIT, start.mock.calls.length, q.active(), q.waiting()]).toEqual([3, 3, ['a', 'b', 'c'], ['d']]);
    q.release('d');
    q.release('zzz');
    expect([q.active(), q.waiting()]).toEqual([['a', 'b', 'c'], []]);
  });

  it('fills a freed slot by priority, then first come', () => {
    const q = new HaloQueue();
    const order: string[] = [];
    for (const [key, p] of [['a', 1], ['b', 1], ['c', 1], ['new1', 1], ['exp', 2], ['stop', 5], ['new2', 1], ['gap', 5]] as const) {
      q.request(key, p, () => order.push(key));
    }
    expect(q.waiting()).toEqual(['stop', 'gap', 'exp', 'new1', 'new2']);
    q.release('a');
    q.release('b');
    expect(order.slice(3)).toEqual(['stop', 'gap']);
  });
});
