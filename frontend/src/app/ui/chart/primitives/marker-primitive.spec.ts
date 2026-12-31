import { describe, expect, it, vi } from 'vitest';

import { TICK_FALLBACK_PX } from '../chart-theme';
import { MarkerPrimitive, MarkerSpec } from './marker-primitive';

/* v255 §1.2: fill text, drawn in media space (CSS px) like LegendPrimitive. */

const SPEC: MarkerSpec = { time: 1_767_312_000, price: 100, color: 'up-colour', outline: 'surface-colour' };

function setup(
  spec: MarkerSpec, x: number | null = 40, y: number | null = 80,
  toY: (price: number) => number | null = () => y,
) {
  const primitive = new MarkerPrimitive(spec);
  primitive.attached({
    chart: { timeScale: () => ({ timeToCoordinate: () => x }) },
    series: { priceToCoordinate: toY },
  } as never);
  const context = {
    fillStyle: '', strokeStyle: '', lineWidth: 0, font: '', textAlign: '', textBaseline: '',
    save: vi.fn(), restore: vi.fn(), beginPath: vi.fn(), moveTo: vi.fn(), lineTo: vi.fn(), closePath: vi.fn(),
    fill: vi.fn(), stroke: vi.fn(), fillText: vi.fn(), strokeText: vi.fn(),
    measureText: vi.fn(() => ({ width: 60 })),
  };
  const target = {
    useBitmapCoordinateSpace: (cb: (s: unknown) => void) => cb({ context, horizontalPixelRatio: 2, verticalPixelRatio: 2 }),
    useMediaCoordinateSpace: vi.fn((cb: (s: unknown) => void) => cb({ context, mediaSize: { width: 400, height: 300 } })),
  };
  const draw = () => (primitive.paneViews()[0].renderer() as { draw(t: unknown): void }).draw(target);
  draw();
  return { context, target, draw };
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

  it('pulls a label near either edge inside the pane, so the price axis does not cut it', () => {
    // 60px of text in a 400px pane: the centre stays 33px (half plus the halo) from each edge.
    for (const [x, drawn] of [[395, 367], [4, 33], [400, 367], [0, 33]]) {
      const { context } = setup({ ...SPEC, text: 'Buy 9.53' }, x);
      expect(context.strokeText).toHaveBeenCalledWith('Buy 9.53', drawn, 66);
      expect(context.fillText).toHaveBeenCalledWith('Buy 9.53', drawn, 66);
    }
  });

  it('leaves the label of a marker outside the pane with its marker', () => {
    for (const x of [-20, 420]) {
      const { context } = setup({ ...SPEC, text: 'Buy 9.53' }, x);
      expect(context.fillText).toHaveBeenCalledWith('Buy 9.53', x, 66);
    }
  });

  it('writes the label at the micro floor when the token cannot be resolved (v277 §3.3)', () => {
    const { context } = setup({ ...SPEC, text: 'BUY 100.00' });
    expect(context.font).toMatch(new RegExp(`^${TICK_FALLBACK_PX}px `));
  });

  it('honours a label offset (stacked or below the bar)',() => {
    const { context } = setup({ ...SPEC, text: 'EXIT +1.1R', labelOffsetPx: 20 });
    expect(context.fillText).toHaveBeenCalledWith('EXIT +1.1R', 40, 100);
  });

  it('keeps the diamond but hides the text when textVisible is false (phone, D5)', () => {
    const { context } = setup({ ...SPEC, text: 'BUY 100.00', textVisible: false });
    expect(context.fill).toHaveBeenCalledTimes(1);
    expect(context.fillText).not.toHaveBeenCalled();
  });

  it('stacks same-bar labels from the live scale, so a zoom between two draws moves them', () => {
    let pxPerUnit = 1;
    const toY = (price: number) => 5000 - price * pxPerUnit;
    const peers = [{ price: 100, above: true }, { price: 101, above: true }];
    const labels = peers.map((peer, index) =>
      setup({ ...SPEC, price: peer.price, text: `L${index}`, stack: { peers, index } } as MarkerSpec, 40, 0, toY));
    const lastY = () => labels.map((l) => l.context.fillText.mock.calls.at(-1)![2]);
    // 1px apart on screen: the lower label is pushed one line down from the upper.
    expect(lastY()).toEqual([4899, 4885]);

    pxPerUnit = 40; // zoomed in: 40px apart, nothing collides any more
    for (const label of labels) label.draw();
    expect(lastY()).toEqual([986, 946]);
  });

  it('draws nothing off screen', () => {
    const { context } = setup({ ...SPEC, text: 'BUY 100.00' }, null, 80);
    expect(context.fill).not.toHaveBeenCalled();
    expect(context.fillText).not.toHaveBeenCalled();
  });
});
