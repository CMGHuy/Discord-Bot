import { afterEach, describe, expect, it, vi } from 'vitest';

import { TICK_FALLBACK_PX } from '../chart-theme';
import { VLinePrimitive } from './vline-primitive';

function fakeContext() {
  return {
    save: vi.fn(), restore: vi.fn(), fillRect: vi.fn(), fillText: vi.fn(),
    fillStyle: '', font: '', textBaseline: '', textAlign: '',
    // 8 bitmap px per character, so the 17-character label is 136px wide.
    measureText: (text: string) => ({ width: text.length * 8 }),
  };
}

function attach(coordinate: number | null) {
  const primitive = new VLinePrimitive();
  const requestUpdate = vi.fn();
  const chart = { timeScale: () => ({
    timeToCoordinate: () => coordinate,
    options: () => ({ barSpacing: 10 }),
  }) };
  primitive.attached({ chart, series: {}, requestUpdate } as never);
  return { primitive, requestUpdate };
}

function draw(primitive: VLinePrimitive, width = 400, ratio = 2) {
  const context = fakeContext();
  const target = { useBitmapCoordinateSpace: (cb: (scope: unknown) => void) => cb({
    context, horizontalPixelRatio: ratio, verticalPixelRatio: ratio, bitmapSize: { width, height: 300 },
  }) };
  primitive.paneViews()[0].renderer()!.draw(target as never);
  return context;
}

const SPEC = { time: '2026-10-20', label: 'Recording started', color: 'LINE', textColor: 'TEXT' };

describe('VLinePrimitive', () => {
  afterEach(() => vi.restoreAllMocks());

  it.each([1, 1.3, 2, 3])('writes its label at the micro floor in CSS px at pixel ratio %s (v277 §3.3)', (ratio) => {
    const { primitive } = attach(100);
    primitive.setLine(SPEC as never);
    expect(parseFloat(draw(primitive, 400, ratio).font) / ratio).toBeCloseTo(TICK_FALLBACK_PX, 5);
  });

  it('sizes its label from --text-micro, so the text-size control reaches it', () => {
    const real = window.getComputedStyle.bind(window);
    vi.spyOn(window, 'getComputedStyle').mockImplementation((el, pseudo) =>
      el instanceof HTMLElement && el.style.fontSize === 'var(--text-micro)'
        ? ({ fontSize: '19px' } as CSSStyleDeclaration) : real(el, pseudo));
    const { primitive } = attach(100);
    primitive.setLine(SPEC as never);
    expect(draw(primitive).font).toMatch(/^38px /);
  });

  it('draws one full-height line at the left edge of the bar, with its label', () => {
    const { primitive } = attach(100);
    primitive.setLine(SPEC as never);
    const context = draw(primitive);
    // centre 100 - half of barSpacing 10 = 95 CSS px = 190 bitmap px.
    expect(context.fillRect).toHaveBeenCalledWith(190, 0, 2, 300);
    expect(context.fillText).toHaveBeenCalledWith('Recording started', 198, 8);
  });

  it('flips the label to the left of the line when it would run past the right edge', () => {
    const { primitive } = attach(150);
    primitive.setLine(SPEC as never);
    // line at 145 CSS px = 290 bitmap px; 290 + 8 + 136 = 434 > 400.
    const context = draw(primitive);
    expect(context.textAlign).toBe('right');
    expect(context.fillText).toHaveBeenCalledWith('Recording started', 282, 8);
  });

  it('keeps the label left-aligned when it fits', () => {
    const { primitive } = attach(100);
    primitive.setLine(SPEC as never);
    expect(draw(primitive).textAlign).toBe('left');
  });

  it('draws nothing without a line or off screen', () => {
    const { primitive } = attach(100);
    expect(draw(primitive).fillRect).not.toHaveBeenCalled();
    const offscreen = attach(null).primitive;
    offscreen.setLine(SPEC as never);
    expect(draw(offscreen).fillRect).not.toHaveBeenCalled();
  });

  it('asks the chart to repaint when the line changes', () => {
    const { primitive, requestUpdate } = attach(100);
    primitive.setLine(SPEC as never);
    expect(requestUpdate).toHaveBeenCalledTimes(1);
    expect(primitive.current()).toEqual(SPEC);
    primitive.setLine(null);
    expect(primitive.current()).toBeNull();
  });
});
