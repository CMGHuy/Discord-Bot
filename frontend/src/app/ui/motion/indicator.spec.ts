import { afterEach, describe, expect, it, vi } from 'vitest';

import { indicatorTransform, measureIndicator, observeResize, travelOf } from './indicator';

/* Spec v256 §1 "Tab and segment switch": one indicator moved by transform,
 * measured from layout; the tab body slides from the side of travel. */
describe('travelOf (v256 §1)', () => {
  it('reads a move to a later tab as right and to an earlier one as left', () => {
    expect(travelOf(0, 2)).toBe('right');
    expect(travelOf(3, 1)).toBe('left');
  });

  it('has no travel for the same tab or an unknown one', () => {
    expect(travelOf(1, 1)).toBeNull();
    expect(travelOf(-1, 2)).toBeNull();
    expect(travelOf(2, -1)).toBeNull();
    expect(travelOf(-1, -1)).toBeNull();
  });
});

describe('indicatorTransform (v256 §1)', () => {
  it('moves the 1px bar to the left edge and scales it to the width', () => {
    expect(indicatorTransform({ left: 24, width: 96 })).toBe('translateX(24px) scaleX(96)');
    expect(indicatorTransform({ left: 0, width: 40 })).toBe('translateX(0px) scaleX(40)');
  });

  it('keeps fractional layout values as they are', () => {
    expect(indicatorTransform({ left: 10.5, width: 80.25 })).toBe('translateX(10.5px) scaleX(80.25)');
  });
});

describe('measureIndicator (v256 §1)', () => {
  const sized = (left: number, width: number) => {
    const el = document.createElement('button');
    Object.defineProperty(el, 'offsetLeft', { configurable: true, value: left });
    Object.defineProperty(el, 'offsetWidth', { configurable: true, value: width });
    return el;
  };

  it('reads the active element from layout', () => {
    expect(measureIndicator(sized(130, 88))).toEqual({ left: 130, width: 88 });
  });

  it('has nothing to place without an active element or before it has a width', () => {
    expect(measureIndicator(null)).toBeNull();
    expect(measureIndicator(sized(0, 0))).toBeNull();
    expect(measureIndicator(document.createElement('button'))).toBeNull(); // jsdom: no layout
  });
});

describe('observeResize (v256 §1)', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('is a no-op without ResizeObserver, as in jsdom', () => {
    vi.stubGlobal('ResizeObserver', undefined);
    const stop = observeResize([document.createElement('div')], () => undefined);
    expect(() => stop()).not.toThrow();
  });

  it('observes every target, calls back on resize and disconnects', () => {
    const observe = vi.fn();
    const disconnect = vi.fn();
    let fire: (() => void) | undefined;
    vi.stubGlobal('ResizeObserver', class {
      constructor(callback: ResizeObserverCallback) { fire = () => callback([], this as unknown as ResizeObserver); }
      observe = observe;
      disconnect = disconnect;
    });
    const onResize = vi.fn();
    const targets = [document.createElement('div'), document.createElement('button')];
    const stop = observeResize(targets, onResize);
    expect(observe.mock.calls.map(([target]) => target)).toEqual(targets);
    fire?.();
    expect(onResize).toHaveBeenCalledTimes(1);
    stop();
    expect(disconnect).toHaveBeenCalledTimes(1);
  });

  it('creates no observer for an empty target list', () => {
    const made = vi.fn();
    vi.stubGlobal('ResizeObserver', class { constructor() { made(); } observe() {} disconnect() {} });
    observeResize([], () => undefined)();
    expect(made).not.toHaveBeenCalled();
  });
});
