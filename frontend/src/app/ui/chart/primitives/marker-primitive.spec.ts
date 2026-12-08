import { describe, expect, it, vi } from 'vitest';

import { MarkerPrimitive, MarkerSpec } from './marker-primitive';

/* v255 §1.2: fill text, drawn in media space (CSS px) like LegendPrimitive. */

const SPEC: MarkerSpec = { time: 1_767_312_000, price: 100, color: 'up-colour', outline: 'surface-colour' };

function setup(spec: MarkerSpec, x: number | null = 40, y: number | null = 80) {
  const primitive = new MarkerPrimitive(spec);
  primitive.attached({
    chart: { timeScale: () => ({ timeToCoordinate: () => x }) },
    series: { priceToCoordinate: () => y },
  } as never);
  const context = {
    fillStyle: '', strokeStyle: '', lineWidth: 0, font: '', textAlign: '', textBaseline: '',
    save: vi.fn(), restore: vi.fn(), beginPath: vi.fn(), moveTo: vi.fn(), lineTo: vi.fn(), closePath: vi.fn(),
    fill: vi.fn(), stroke: vi.fn(), fillText: vi.fn(), strokeText: vi.fn(),
  };
  const target = {
    useBitmapCoordinateSpace: (cb: (s: unknown) => void) => cb({ context, horizontalPixelRatio: 2, verticalPixelRatio: 2 }),
    useMediaCoordinateSpace: vi.fn((cb: (s: unknown) => void) => cb({ context, mediaSize: { width: 400, height: 300 } })),
  };
  (primitive.paneViews()[0].renderer() as { draw(t: unknown): void }).draw(target);
  return { context, target };
}

describe('MarkerPrimitive text (v255)', () => {
  it('draws no text without a label, exactly as before', () => {
    const { context, target } = setup(SPEC);
    expect(context.fill).toHaveBeenCalledTimes(1);
    expect(context.fillText).not.toHaveBeenCalled();
    expect(target.useMediaCoordinateSpace).not.toHaveBeenCalled();
  });

  it('draws the label 14px above the marker by default, haloed by the outline colour', () => {
    const { context } = setup({ ...SPEC, text: 'BUY 100.00' });
    expect(context.strokeText).toHaveBeenCalledWith('BUY 100.00', 40, 66);
    expect(context.fillText).toHaveBeenCalledWith('BUY 100.00', 40, 66);
  });

  it('honours a label offset (stacked or below the bar)', () => {
    const { context } = setup({ ...SPEC, text: 'EXIT +1.1R', labelOffsetPx: 20 });
    expect(context.fillText).toHaveBeenCalledWith('EXIT +1.1R', 40, 100);
  });

  it('keeps the diamond but hides the text when textVisible is false (phone, D5)', () => {
    const { context } = setup({ ...SPEC, text: 'BUY 100.00', textVisible: false });
    expect(context.fill).toHaveBeenCalledTimes(1);
    expect(context.fillText).not.toHaveBeenCalled();
  });

  it('draws nothing off screen', () => {
    const { context } = setup({ ...SPEC, text: 'BUY 100.00' }, null, 80);
    expect(context.fill).not.toHaveBeenCalled();
    expect(context.fillText).not.toHaveBeenCalled();
  });
});
