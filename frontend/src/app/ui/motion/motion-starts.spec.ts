import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { MotionStarts } from './motion-starts';

/**
 * jsdom has no getAnimations() and fires no animationstart, so the no-replay
 * gate (spec v168 §4) observes this log instead: draw-in and flash record every animation they
 * START.
 */
describe('MotionStarts', () => {
  let starts: MotionStarts;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    starts = TestBed.inject(MotionStarts);
  });

  it('logs starts in order and counts them by kind', () => {
    starts.record('draw-in', 'time-series:Equity curve');
    starts.record('flash', 'flash');
    starts.record('flash', 'flash');
    expect(starts.entries()).toEqual([
      { kind: 'draw-in', key: 'time-series:Equity curve' },
      { kind: 'flash', key: 'flash' },
      { kind: 'flash', key: 'flash' },
    ]);
    expect(starts.count('flash')).toBe(2);
    expect(starts.count('draw-in')).toBe(1);
  });

  it('hands out a copy, not its own log', () => {
    starts.record('draw-in', 'donut');
    const seen = starts.entries() as { kind: string; key: string }[];
    seen.length = 0;
    expect(starts.entries()).toHaveLength(1);
  });

  it('clears', () => {
    starts.record('draw-in', 'route');
    starts.clear();
    expect(starts.entries()).toEqual([]);
    expect(starts.count('draw-in')).toBe(0);
  });

  it('knows only the two motions that still start: draw-in and flash (v277 §2.6, correction 10)', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/ui/motion/motion-starts.ts'), 'utf8');
    expect(src).toContain("export type MotionStartKind = 'draw-in' | 'flash';");
  });

  it('keeps only the latest 200, so a long-lived page cannot grow it', () => {
    for (let i = 0; i < 205; i++) starts.record('flash', `k${i}`);
    expect(starts.entries()).toHaveLength(200);
    expect(starts.entries()[0]).toEqual({ kind: 'flash', key: 'k5' });
  });
});
