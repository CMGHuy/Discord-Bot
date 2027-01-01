import { componentCss, ruleBody } from './testing/component-css';
import { provideZonelessChangeDetection } from '@angular/core'; import { TestBed } from '@angular/core/testing'; import { beforeEach, describe, expect, it } from 'vitest'; import { Waterfall } from './waterfall'; import { Viewport, ViewportService } from './breakpoints'; import { viewportStub } from './testing/viewport-stub';
describe('Waterfall', () => { beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] })); it('walks from zero through each step to total', () => { const fixture = TestBed.createComponent(Waterfall); fixture.componentRef.setInput('steps', [{ label: 'MACD', value: 4, n: 40 }, { label: 'RSI', value: -6, n: 30 }, { label: 'Other', value: 1, n: 12 }]); fixture.componentRef.setInput('unit', 'Total R'); fixture.detectChanges(); const bars = [...(fixture.nativeElement as HTMLElement).querySelectorAll('rect.bar')]; expect(bars.length).toBe(4); expect(bars[0].getAttribute('data-tone')).toBe('pos'); expect(bars[1].getAttribute('data-tone')).toBe('neg'); expect(bars[3].getAttribute('data-tone')).toBe('total'); expect(fixture.componentInstance['runs']()).toEqual([[0, 4], [4, -2], [-2, -1], [0, -1]]); }); });

/* Mirrors waterfall.ts: W = 320 (viewBox width), LABEL_W = 96, VALUE_W = 44. */
const W = 320, LABEL_W = 96, VALUE_W = 44;

describe('Waterfall containment (v179 §3.3)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  function render(steps: { label: string; value: number }[]) {
    const fixture = TestBed.createComponent(Waterfall);
    fixture.componentRef.setInput('steps', steps);
    fixture.componentRef.setInput('unit', 'Total R');
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }

  it('keeps every value label inside the viewBox, on both sides of zero', () => {
    const el = render([
      { label: 'MACD', value: 40 }, { label: 'RSI', value: -55 }, { label: 'Bollinger', value: 30 },
    ]);
    for (const text of el.querySelectorAll<SVGTextElement>('text.value')) {
      const x = Number(text.getAttribute('x'));
      if (text.getAttribute('text-anchor') === 'start') expect(x + VALUE_W).toBeLessThanOrEqual(W);
      else expect(x - VALUE_W).toBeGreaterThanOrEqual(LABEL_W);
    }
  });

  it('shortens a long label to fit its column and keeps the full name as a title', () => {
    const el = render([{ label: 'Support bounce with volume confirmation', value: 2 }]);
    const label = el.querySelector('text.label')!;
    expect(label.firstChild!.textContent!.trim()).toBe('Support bounc…');
    expect(label.querySelector('title')!.textContent).toBe('Support bounce with volume confirmation');
  });

  it('ticks the contribution axis under the last bar and names its unit (v277 §3.3)', () => {
    const el = render([{ label: 'MACD', value: 4 }, { label: 'RSI', value: -6 }]);
    const ticks = [...el.querySelectorAll('text.tick')];
    expect(el.querySelector('text.unit')!.textContent).toBe('Total R');
    expect(ticks.length).toBeGreaterThanOrEqual(2);
    const lastBar = Math.max(...[...el.querySelectorAll('rect.bar')].map((b) => Number(b.getAttribute('y')) + 12));
    for (const tick of ticks) expect(Number(tick.getAttribute('y')) - 12).toBeGreaterThan(lastBar - 1);
  });

  it('clips at its own box instead of painting past it', () => {
    const css = componentCss('app/ui/waterfall.ts');
    expect(ruleBody(css, 'svg')).toBe('display: block; overflow: hidden;');
    expect(ruleBody(css, ':host')).toBe('display: block; min-width: 0;');
  });
});

describe('Waterfall draws at its own width (v179 layout audit: 11px text stays 11px)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  it('sets the viewBox to the host box width, so one unit is one pixel and the labels never shrink', async () => {
    const original = Object.getOwnPropertyDescriptor(Element.prototype, 'clientWidth')!;
    Object.defineProperty(Element.prototype, 'clientWidth', {
      configurable: true, get() { return (this as HTMLElement).classList.contains('host') ? 291 : 0; },
    });
    try {
      const fixture = TestBed.createComponent(Waterfall);
      fixture.componentRef.setInput('steps', [{ label: 'MACD', value: 4 }]);
      fixture.componentRef.setInput('unit', 'Total R');
      fixture.detectChanges();
      await fixture.whenStable();
      fixture.detectChanges();
      expect((fixture.nativeElement as HTMLElement).querySelector('svg')!.getAttribute('viewBox')).toMatch(/^0 0 291 /);
    } finally {
      Object.defineProperty(Element.prototype, 'clientWidth', original);
    }
  });

  it('keeps tick labels distinct over a span of a few hundredths in a 900 px host (v277 §3.3)', async () => {
    const original = Object.getOwnPropertyDescriptor(Element.prototype, 'clientWidth')!;
    Object.defineProperty(Element.prototype, 'clientWidth', {
      configurable: true, get() { return (this as HTMLElement).classList.contains('host') ? 900 : 0; },
    });
    try {
      const fixture = TestBed.createComponent(Waterfall);
      fixture.componentRef.setInput('steps', [{ label: 'MACD', value: 0.02 }, { label: 'RSI', value: 0.01 }]);
      fixture.componentRef.setInput('unit', 'Total R');
      fixture.detectChanges();
      await fixture.whenStable();
      fixture.detectChanges();
      const el = fixture.nativeElement as HTMLElement;
      expect([...el.querySelectorAll('text.tick')].map((t) => t.textContent!.trim())).toEqual(['0.00', '0.01', '0.02', '0.03']);
    } finally {
      Object.defineProperty(Element.prototype, 'clientWidth', original);
    }
  });

  it('sizes its labels and values from the 11px token, not a literal', () => {
    const css = componentCss('app/ui/waterfall.ts');
    expect(css).not.toMatch(/font-size:\s*11px/);
    expect(ruleBody(css, '.label')).toContain('font-size: var(--text-micro);');
    expect(ruleBody(css, '.value')).toContain('font-size: var(--text-micro);');
  });
});

const at = (viewport: Viewport, finePointer = false) => TestBed.configureTestingModule({
  providers: [provideZonelessChangeDetection(), { provide: ViewportService, useValue: viewportStub(viewport, { finePointer }) }],
});

describe('Waterfall touch target under the width floor', () => {
  beforeEach(() => at('sm'));

  it.each([237, 224])('stays 44px tall in a %ipx host, where the drawing scales down from its 240 floor', async (hostWidth) => {
    const original = Object.getOwnPropertyDescriptor(Element.prototype, 'clientWidth')!;
    Object.defineProperty(Element.prototype, 'clientWidth', {
      configurable: true, get() { return (this as HTMLElement).classList.contains('host') ? hostWidth : 0; },
    });
    try {
      const fixture = TestBed.createComponent(Waterfall);
      fixture.componentRef.setInput('steps', [{ label: 'MACD', value: 4 }]);
      fixture.componentRef.setInput('unit', 'Total R');
      fixture.detectChanges();
      await fixture.whenStable();
      fixture.detectChanges();
      const el = fixture.nativeElement as HTMLElement;
      const viewBoxWidth = Number(el.querySelector('svg')!.getAttribute('viewBox')!.split(' ')[2]);
      const drawn = Number(el.querySelector('rect.hit')!.getAttribute('height')) * Math.min(1, hostWidth / viewBoxWidth);
      expect(drawn).toBeGreaterThanOrEqual(44);
    } finally {
      Object.defineProperty(Element.prototype, 'clientWidth', original);
    }
  });
});

describe('Waterfall rows keep their own hit band', () => {
  it.each([
    ['xs', false, 48], ['sm', false, 48], ['sm', true, 48],
    ['md', false, 48], ['lg', false, 48], ['xl', false, 48],
    ['md', true, 22], ['lg', true, 22], ['xl', true, 22],
  ] as const)(
    'at %s with a fine pointer %s pitches rows %i units apart, each hit rect exactly its own row band', (viewport, finePointer, pitch) => {
      at(viewport, finePointer);
      const fixture = TestBed.createComponent(Waterfall);
      fixture.componentRef.setInput('steps', [{ label: 'MACD', value: 4 }, { label: 'RSI', value: -6 }, { label: 'Other', value: 1 }]);
      fixture.componentRef.setInput('unit', 'Total R');
      fixture.detectChanges();
      const el = fixture.nativeElement as HTMLElement;
      const attrs = (selector: string, name: string) => [...el.querySelectorAll(selector)].map((n) => Number(n.getAttribute(name)));
      expect(attrs('rect.hit', 'y')).toEqual([0, 1, 2, 3].map((i) => i * pitch));
      expect(attrs('rect.hit', 'height')).toEqual(Array(4).fill(pitch));
      expect(attrs('rect.bar', 'y')).toEqual([0, 1, 2, 3].map((i) => i * pitch + pitch / 2 - 6));
      expect(el.querySelector('svg')!.getAttribute('height')).toBe(String(4 * pitch + 22));
    });
});
