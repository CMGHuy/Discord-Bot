import { afterEach, beforeEach, describe, expect, it, Mock, vi } from 'vitest';

import { LONG_PRESS_MS, TouchCrosshair } from './touch-crosshair';

/** jsdom has no PointerEvent: a MouseEvent of the pointer type carries
 *  clientX/Y, and `pointerType` is only set when a test needs 'mouse'. */
function fire(el: EventTarget, type: string, x = 0, y = 0, pointerType?: string): void {
  const ev = new MouseEvent(type, { clientX: x, clientY: y, bubbles: true, cancelable: true });
  if (pointerType) Object.defineProperty(ev, 'pointerType', { value: pointerType });
  el.dispatchEvent(ev);
}

describe('TouchCrosshair (v255 §1.4)', () => {
  let el: HTMLElement;
  let target: { show: Mock<(x: number) => void>; move: Mock<(x: number) => void>; clear: Mock<() => void> };
  let touch: TouchCrosshair;

  beforeEach(() => {
    vi.useFakeTimers();
    el = document.createElement('div');
    document.body.appendChild(el);
    target = { show: vi.fn(), move: vi.fn(), clear: vi.fn() };
    touch = new TouchCrosshair(el, target);
  });

  afterEach(() => {
    touch.destroy();
    el.remove();
    vi.useRealTimers();
  });

  it('shows the crosshair after a long press, not before', () => {
    fire(el, 'pointerdown', 60, 30);
    vi.advanceTimersByTime(LONG_PRESS_MS - 1);
    expect(target.show).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(target.show).toHaveBeenCalledWith(60);
  });

  it('moves with the finger, stays on release, and a tap elsewhere clears it', () => {
    fire(el, 'pointerdown', 60, 30);
    vi.advanceTimersByTime(LONG_PRESS_MS);
    fire(el, 'pointermove', 90, 31);
    expect(target.move).toHaveBeenCalledWith(90);
    fire(el, 'pointerup', 90, 31);
    expect(target.clear).not.toHaveBeenCalled();
    fire(document.body, 'pointerdown', 5, 5);
    expect(target.clear).toHaveBeenCalledTimes(1);
  });

  it('lets a vertical swipe scroll the page: moving before the timer cancels the press', () => {
    fire(el, 'pointerdown', 60, 30);
    fire(el, 'pointermove', 61, 60);
    vi.advanceTimersByTime(LONG_PRESS_MS * 2);
    expect(target.show).not.toHaveBeenCalled();
    expect(target.move).not.toHaveBeenCalled();
  });

  it('drops the first press when a second finger lands (pinch)', () => {
    fire(el, 'pointerdown', 60, 30);
    vi.advanceTimersByTime(100);
    fire(el, 'pointerdown', 160, 30);
    fire(el, 'pointermove', 220, 90);
    vi.advanceTimersByTime(LONG_PRESS_MS * 2);
    expect(target.show).not.toHaveBeenCalled();
  });

  it('clears a shown crosshair once when a second press lands on the element', () => {
    fire(el, 'pointerdown', 60, 30);
    vi.advanceTimersByTime(LONG_PRESS_MS);
    expect(target.show).toHaveBeenCalledTimes(1);
    fire(el, 'pointerdown', 70, 30);
    expect(target.clear).toHaveBeenCalledTimes(1);
  });

  it('clears a pinned crosshair once when a press lands on the element', () => {
    fire(el, 'pointerdown', 60, 30);
    vi.advanceTimersByTime(LONG_PRESS_MS);
    fire(el, 'pointerup', 60, 30);
    expect(target.clear).not.toHaveBeenCalled();
    fire(el, 'pointerdown', 70, 30);
    expect(target.clear).toHaveBeenCalledTimes(1);
  });

  it('never shows the crosshair when the browser cancels the press (pointercancel)', () => {
    fire(el, 'pointerdown', 60, 30);
    fire(el, 'pointercancel', 60, 30);
    vi.advanceTimersByTime(LONG_PRESS_MS * 2);
    expect(target.show).not.toHaveBeenCalled();
  });

  it('leaves the mouse to the chart and stops listening once destroyed', () => {
    fire(el, 'pointerdown', 60, 30, 'mouse');
    vi.advanceTimersByTime(LONG_PRESS_MS);
    expect(target.show).not.toHaveBeenCalled();
    touch.destroy();
    fire(el, 'pointerdown', 60, 30);
    vi.advanceTimersByTime(LONG_PRESS_MS);
    expect(target.show).not.toHaveBeenCalled();
  });
});
