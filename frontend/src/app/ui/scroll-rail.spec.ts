import { describe, expect, it, vi } from 'vitest';

import { edgeFades, revealActive } from './scroll-rail';

/** jsdom lays nothing out: fake the three numbers a rail is measured by. */
function rail(scrollWidth: number, clientWidth: number, scrollLeft = 0): HTMLElement {
  const el = document.createElement('div');
  Object.defineProperty(el, 'scrollWidth', { configurable: true, value: scrollWidth });
  Object.defineProperty(el, 'clientWidth', { configurable: true, value: clientWidth });
  Object.defineProperty(el, 'scrollLeft', { configurable: true, writable: true, value: scrollLeft });
  vi.spyOn(el, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, clientWidth, 44));
  return el;
}

function item(left = 0, right = 100): { el: HTMLElement; spy: ReturnType<typeof vi.fn> } {
  const el = document.createElement('button');
  const spy = vi.fn();
  Object.defineProperty(el, 'scrollIntoView', { configurable: true, value: spy });
  vi.spyOn(el, 'getBoundingClientRect').mockReturnValue(new DOMRect(left, 1000, right - left, 44));
  return { el, spy };
}

describe('edgeFades (v179 §3.3)', () => {
  it('shows no fade when everything fits', () => {
    expect(edgeFades(rail(300, 300))).toEqual({ start: false, end: false });
  });

  // Merged (v268) from "fades only the far edge at the start of an overflowing rail", "fades
  // both edges part-way along", "fades only the near edge once scrolled to the end" and
  // "ignores a sub-pixel overflow (rounding, not hidden content)".
  it.each([
    { case: 'only the far edge at the start of an overflowing rail', scrollWidth: 600, clientWidth: 300, scrollLeft: 0, expected: { start: false, end: true } },
    { case: 'both edges part-way along', scrollWidth: 600, clientWidth: 300, scrollLeft: 150, expected: { start: true, end: true } },
    { case: 'only the near edge once scrolled to the end', scrollWidth: 600, clientWidth: 300, scrollLeft: 300, expected: { start: true, end: false } },
    { case: 'nothing for a sub-pixel overflow (rounding, not hidden content)', scrollWidth: 301, clientWidth: 300, scrollLeft: 0, expected: { start: false, end: false } },
  ])('fades $case', ({ scrollWidth, clientWidth, scrollLeft, expected }) => {
    expect(edgeFades(rail(scrollWidth, clientWidth, scrollLeft))).toEqual(expected);
  });
});

describe('revealActive (v179 §6b.5)', () => {
  // Merged (v268) from "moves only far enough to reveal an item past the right edge", "moves
  // only far enough to reveal an item past the left edge", "leaves a fully visible active item
  // in place" and "does nothing when the rail does not overflow" (the desktop settings rail is a
  // vertical list: scrolling it "into view" could only move the page).
  it.each([
    { case: 'moves only far enough to reveal an item past the right edge', scrollWidth: 900, clientWidth: 390, scrollLeft: 0, left: 550, right: 630, expected: 240 },
    { case: 'moves only far enough to reveal an item past the left edge', scrollWidth: 900, clientWidth: 390, scrollLeft: 300, left: -70, right: 10, expected: 230 },
    { case: 'leaves a fully visible active item in place', scrollWidth: 900, clientWidth: 390, scrollLeft: 150, left: 100, right: 200, expected: 150 },
    { case: 'does nothing when the rail does not overflow', scrollWidth: 300, clientWidth: 300, scrollLeft: 0, left: 400, right: 480, expected: 0 },
  ])('reveals the active item: $case', ({ scrollWidth, clientWidth, scrollLeft, left, right, expected }) => {
    const container = rail(scrollWidth, clientWidth, scrollLeft);
    revealActive(container, item(left, right).el);
    expect(container.scrollLeft).toBe(expected);
  });

  it('preserves ancestor scroll positions when an embedded rail is below the viewport', () => {
    const ancestor = document.createElement('main');
    const container = rail(900, 390);
    const { el, spy } = item(20, 80);
    ancestor.append(container);
    container.append(el);
    ancestor.scrollTop = 120;
    // jsdom has no native scrolling. Model its measured ancestor side effect.
    spy.mockImplementation(() => { ancestor.scrollTop = 900; });
    revealActive(container, el);
    expect(ancestor.scrollTop).toBe(120);
    expect(container.scrollLeft).toBe(0);
  });

  it('does nothing without an active item', () => {
    expect(() => revealActive(rail(900, 390), null)).not.toThrow();
  });

  it('reveals horizontally without depending on scrollIntoView support', () => {
    const container = rail(900, 390);
    const { el } = item(500, 580);
    Object.defineProperty(el, 'scrollIntoView', { configurable: true, value: undefined });
    revealActive(container, el);
    expect(container.scrollLeft).toBe(190);
  });
});
