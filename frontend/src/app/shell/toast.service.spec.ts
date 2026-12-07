import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import {
  TOAST_MS, TOAST_TOUCH_RESUME_MS, TOAST_VISIBLE, ToastKind, ToastService, isAttentionKind,
} from './toast.service';

describe('ToastService (spec v254 §4)', () => {
  let toasts: ToastService;
  const ids = () => toasts.visible().map((t) => t.id);
  const present = (id: number) => toasts.toasts().some((t) => t.id === id);

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'] });
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    toasts = TestBed.inject(ToastService);
  });
  afterEach(() => vi.useRealTimers());

  it('times every kind (info 8s, warn 8s, attention 12s or 15s, error persists)', () => {
    expect(TOAST_MS).toEqual({
      info: 8000, warn: 8000, error: null,
      alert: 12000, fill: 12000, expired: 12000,
      target: 15000, stop: 15000, gap: 15000,
    });
    expect([TOAST_VISIBLE, TOAST_TOUCH_RESUME_MS]).toEqual([4, 2000]);
  });

  it.each(['info', 'warn', 'alert', 'fill', 'target', 'stop', 'gap', 'expired'] as ToastKind[])(
    'dismisses a %s toast after its own time, not before',
    (kind) => {
      const id = toasts.show('m', kind);
      expect(toasts.toasts().find((t) => t.id === id)?.ms).toBe(TOAST_MS[kind]);
      vi.advanceTimersByTime(TOAST_MS[kind]! - 1);
      expect(present(id)).toBe(true);
      vi.advanceTimersByTime(1);
      expect(present(id)).toBe(false);
    },
  );

  it('keeps an error until dismissed, even when a time is passed', () => {
    const id = toasts.show('Could not close trade', 'error', 3000);
    expect(toasts.toasts()[0]).toMatchObject({ kind: 'error', ms: null, paused: false, target: null });
    vi.advanceTimersByTime(60_000);
    expect(present(id)).toBe(true);
    toasts.dismiss(id);
    expect(toasts.toasts()).toEqual([]);
  });

  it('lets an explicit time override the default and defaults the kind to info', () => {
    const id = toasts.show('Saved', undefined, 4000);
    expect(toasts.toasts()[0]).toMatchObject({ kind: 'info', ms: 4000 });
    vi.advanceTimersByTime(4000);
    expect(present(id)).toBe(false);
  });

  it('carries a target, and null without one', () => {
    toasts.show('AAPL stop hit', 'stop', undefined, { kind: 'trade', id: 'p1' });
    toasts.show('Saved');
    expect(toasts.toasts().map((t) => t.target)).toEqual([{ kind: 'trade', id: 'p1' }, null]);
  });

  it('pauses the clock and resumes with only the time left', () => {
    const id = toasts.show('m', 'info');
    vi.advanceTimersByTime(7000);
    toasts.pause(id);
    expect(toasts.toasts()[0].paused).toBe(true);
    vi.advanceTimersByTime(30_000);
    expect(present(id)).toBe(true);
    toasts.resume(id);
    expect(toasts.toasts()[0].paused).toBe(false);
    vi.advanceTimersByTime(999);
    expect(present(id)).toBe(true);
    vi.advanceTimersByTime(1);
    expect(present(id)).toBe(false);
  });

  it('ignores a resume on a toast that was never paused', () => {
    const id = toasts.show('m', 'info');
    vi.advanceTimersByTime(5000);
    toasts.resume(id);
    toasts.resume(id, 2000);
    vi.advanceTimersByTime(2999);
    expect(present(id)).toBe(true);
    vi.advanceTimersByTime(1);
    expect(present(id)).toBe(false);
  });

  it('waits out a delayed resume, and a new pause cancels the pending one', () => {
    const id = toasts.show('m', 'info');
    vi.advanceTimersByTime(6000);
    toasts.pause(id);
    toasts.resume(id, TOAST_TOUCH_RESUME_MS);
    vi.advanceTimersByTime(TOAST_TOUCH_RESUME_MS - 1);
    expect(toasts.toasts()[0].paused).toBe(true);
    toasts.pause(id);
    vi.advanceTimersByTime(10_000);
    expect(toasts.toasts()[0].paused).toBe(true);
    toasts.resume(id, TOAST_TOUCH_RESUME_MS);
    vi.advanceTimersByTime(TOAST_TOUCH_RESUME_MS);
    expect(toasts.toasts()[0].paused).toBe(false);
    vi.advanceTimersByTime(1999);
    expect(present(id)).toBe(true);
    vi.advanceTimersByTime(1);
    expect(present(id)).toBe(false);
  });

  it('ignores pause and resume for an error, an unknown id and a dismissed toast', () => {
    const error = toasts.show('boom', 'error');
    const gone = toasts.show('m');
    toasts.dismiss(gone);
    for (const id of [error, gone, 999]) {
      expect(() => { toasts.pause(id); toasts.resume(id); toasts.resume(id, 2000); }).not.toThrow();
    }
    expect(toasts.toasts()).toEqual([expect.objectContaining({ id: error, paused: false })]);
    vi.advanceTimersByTime(60_000);
    expect(present(error)).toBe(true);
  });

  it('stacks newest first: four visible, the rest counted, the next revealed on dismiss', () => {
    for (let i = 1; i <= 10; i++) toasts.show(`t${i}`, 'stop');
    expect(ids()).toEqual([10, 9, 8, 7]);
    expect(toasts.hiddenCount()).toBe(6);
    toasts.dismiss(10);
    expect(ids()).toEqual([9, 8, 7, 6]);
    expect(toasts.hiddenCount()).toBe(5);
  });

  it('shows everything while expanded and collapses once four or fewer remain', () => {
    for (let i = 1; i <= 6; i++) toasts.show(`t${i}`, 'error');
    toasts.expanded.set(true);
    expect(ids()).toEqual([6, 5, 4, 3, 2, 1]);
    expect(toasts.hiddenCount()).toBe(0);
    toasts.dismiss(6);
    expect(toasts.expanded()).toBe(true);
    toasts.dismiss(5);
    expect(toasts.expanded()).toBe(false);
    expect(ids()).toEqual([4, 3, 2, 1]);
  });

  it('keeps toasts() in arrival order, which callers read with .at(-1)', () => {
    toasts.show('first');
    toasts.show('second', 'warn');
    expect(toasts.toasts().map((t) => t.message)).toEqual(['first', 'second']);
  });

  it('tells the attention kinds from the command kinds', () => {
    expect((Object.keys(TOAST_MS) as ToastKind[]).filter(isAttentionKind))
      .toEqual(['alert', 'fill', 'expired', 'target', 'stop', 'gap']);
  });
  it('reports the time left, running or paused, and none without a clock', () => {
    const id = toasts.show('Saved');
    vi.advanceTimersByTime(3000);
    expect(toasts.remaining(id)).toBe(5000);
    toasts.pause(id);
    vi.advanceTimersByTime(10_000);
    expect(toasts.remaining(id)).toBe(5000);
    expect(toasts.remaining(toasts.show('boom', 'error'))).toBeNull();
    expect(toasts.remaining(999)).toBeNull();
  });
});
