import { SVG_CHART_TOKENS, themedToken } from './chart/chart-theme';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';
import { CHART_CHROME, token } from './chart/chart-frame';
import { date } from './format';
import { LineChart, lineChartXScale, lineChartYScale, seriesPath } from './line-chart';
import { componentCss, ruleBody } from './testing/component-css';

describe('lineChartXScale', () => {
  it('maps the earliest date to 0 and the latest to 1', () => {
    const scale = lineChartXScale(['2026-01-01', '2026-01-11', '2026-01-21']);
    expect(scale('2026-01-01')).toBeCloseTo(0, 5);
    expect(scale('2026-01-21')).toBeCloseTo(1, 5);
    expect(scale('2026-01-11')).toBeCloseTo(0.5, 5);
  });

  it('is a real time scale, not an index scale', () => {
    // Three dates, unevenly spaced -- an index scale would put the middle
    // one at 0.5. Jan 3 is 2/20 of the way from Jan 1 to Jan 21.
    const scale = lineChartXScale(['2026-01-01', '2026-01-03', '2026-01-21']);
    expect(scale('2026-01-03')).toBeCloseTo(0.1, 5);
  });

  it('a single date does not divide by zero', () => {
    const scale = lineChartXScale(['2026-01-01']);
    expect(scale('2026-01-01')).toBe(0);
    expect(Number.isNaN(scale('2026-01-01'))).toBe(false);
  });
});

describe('lineChartYScale', () => {
  it('maps the lowest value to 0 and the highest to 1', () => {
    const scale = lineChartYScale([10, 30, 20]);
    expect(scale(10)).toBeCloseTo(0, 5);
    expect(scale(30)).toBeCloseTo(1, 5);
  });

  it('a flat series (one distinct value) does not divide by zero', () => {
    const scale = lineChartYScale([5, 5, 5]);
    expect(scale(5)).toBeCloseTo(0.5, 5);
    expect(Number.isNaN(scale(5))).toBe(false);
  });

  it('respects a fixed [min, max] domain when one is given', () => {
    // The Calibration decile chart needs an absolute 0-100 win-rate axis,
    // not one auto-scaled to whichever decile happens to be tallest --
    // see Task 8's own note on why Histogram needed the same fix.
    const scale = lineChartYScale([60, 85], { min: 0, max: 100 });
    expect(scale(0)).toBeCloseTo(0, 5);
    expect(scale(100)).toBeCloseTo(1, 5);
    expect(scale(85)).toBeCloseTo(0.85, 5);
  });
});

describe('seriesPath', () => {
  it('builds one SVG line command per point after the first', () => {
    const series = {
      name: 'ui',
      points: [
        { date: '2026-01-01', value: 0 },
        { date: '2026-01-11', value: 10 },
      ],
    };
    const x = lineChartXScale(['2026-01-01', '2026-01-11']);
    const y = lineChartYScale([0, 10]);
    const path = seriesPath(series, x, y);
    expect(path.startsWith('M ')).toBe(true);
    expect(path.match(/L /g)).toHaveLength(1);
  });

  it('a single point draws nothing rather than throwing', () => {
    const series = { name: 'ui', points: [{ date: '2026-01-01', value: 0 }] };
    const x = lineChartXScale(['2026-01-01']);
    const y = lineChartYScale([0]);
    expect(() => seriesPath(series, x, y)).not.toThrow();
  });
});

describe('LineChart', () => {
  function render(series: { name: string; points: { date: string; value: number }[] }[]) {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const fixture = TestBed.createComponent(LineChart);
    fixture.componentRef.setInput('series', series);
    fixture.componentRef.setInput('unit', 'Return (%)');
    fixture.detectChanges();
    return fixture;
  }

  it('draws one path per series', () => {
    const fixture = render([
      { name: 'ui', points: [{ date: '2026-01-01', value: 0 }, { date: '2026-01-02', value: 1 }] },
      { name: 'bot', points: [{ date: '2026-01-01', value: 2 }, { date: '2026-01-02', value: 3 }] },
    ]);
    expect(fixture.nativeElement.querySelectorAll('path.series')).toHaveLength(2);
  });

  it('shows no legend for a single series -- the panel heading already names it', () => {
    const fixture = render([{ name: 'ui', points: [{ date: '2026-01-01', value: 0 }] }]);
    expect(fixture.nativeElement.querySelector('.legend')).toBeNull();
  });

  it('shows a legend entry per series once there is more than one', () => {
    const fixture = render([
      { name: 'ui', points: [{ date: '2026-01-01', value: 0 }] },
      { name: 'bot', points: [{ date: '2026-01-01', value: 1 }] },
    ]);
    const entries = fixture.nativeElement.querySelectorAll('.legend .entry');
    expect(entries).toHaveLength(2);
    expect(entries[0].textContent).toContain('ui');
    expect(entries[1].textContent).toContain('bot');
  });

  it('draws the reference line when one is given', () => {
    const fixture = render([{ name: 'wr', points: [{ date: '2026-01-01', value: 60 }] }]);
    expect(fixture.nativeElement.querySelector('line.reference')).toBeNull();
    fixture.componentRef.setInput('referenceLine', 80);
    fixture.componentRef.setInput('yDomain', { min: 0, max: 100 });
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('line.reference')).not.toBeNull();
  });

  it('renders nothing rather than throwing when every series is empty', () => {
    expect(() => render([{ name: 'ui', points: [] }])).not.toThrow();
  });

  it('shows a tooltip with every series value at the hovered date', () => {
    const fixture = render([
      { name: 'ui', points: [{ date: '2026-01-01', value: 10 }, { date: '2026-01-11', value: 20 }] },
      { name: 'bot', points: [{ date: '2026-01-01', value: 1 }, { date: '2026-01-11', value: 2 }] },
    ]);
    const svg = fixture.nativeElement.querySelector('svg');
    svg.dispatchEvent(new MouseEvent('pointermove', { clientX: 0, bubbles: true }));
    fixture.detectChanges();
    const tooltip = fixture.nativeElement.querySelector('.tooltip');
    expect(tooltip).not.toBeNull();
    expect(tooltip.textContent).toContain('ui');
    expect(tooltip.textContent).toContain('bot');
  });

  it('hides the tooltip on pointer leave', () => {
    const fixture = render([{ name: 'ui', points: [{ date: '2026-01-01', value: 10 }] }]);
    const svg = fixture.nativeElement.querySelector('svg');
    svg.dispatchEvent(new MouseEvent('pointermove', { clientX: 0, bubbles: true }));
    fixture.detectChanges();
    svg.dispatchEvent(new MouseEvent('pointerleave', { bubbles: true }));
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('.tooltip')).toBeNull();
  });
});

describe('seriesPath gaps (v208)', () => {
  const x = (d: string) => ({ a: 0, b: 0.25, c: 0.5, d: 1 } as Record<string, number>)[d];
  const y = (v: number) => v / 10;
  it('lifts the pen at a null and never draws it as zero', () => {
    const path = seriesPath({ name: 's', points: [
      { date: 'a', value: 1 }, { date: 'b', value: null }, { date: 'c', value: 2 }, { date: 'd', value: 3 }] }, x, y);
    expect(path).toBe('M 0.0000 0.9000 M 0.5000 0.8000 L 1.0000 0.7000');
  });
  it('starts at the first real point and returns nothing for an all-null series', () => {
    expect(seriesPath({ name: 's', points: [{ date: 'a', value: null }, { date: 'b', value: 5 }] }, x, y))
      .toBe('M 0.2500 0.5000');
    expect(seriesPath({ name: 's', points: [{ date: 'a', value: null }] }, x, y)).toBe('');
  });
  it('draws a gap-free series exactly as before', () => {
    expect(seriesPath({ name: 's', points: [{ date: 'a', value: 0 }, { date: 'd', value: 10 }] }, x, y))
      .toBe('M 0.0000 1.0000 L 1.0000 0.0000');
  });
});

describe('LineChart v208 options', () => {
  type S = { name: string; points: { date: string; value: number | null; day?: number | null; flag?: string }[];
             color?: string; dashed?: boolean };
  function render(series: S[], detail = false) {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const fixture = TestBed.createComponent(LineChart);
    fixture.componentRef.setInput('series', series);
    fixture.componentRef.setInput('valueFormat', (v: number) => `${v.toFixed(2)}%`);
    if (detail) fixture.componentRef.setInput('hoverDetail', true);
    fixture.componentRef.setInput('unit', 'Return (%)');
    fixture.detectChanges();
    return fixture;
  }
  const hover = (fixture: ReturnType<typeof render>, type = 'pointermove') => {
    fixture.nativeElement.querySelector('svg').dispatchEvent(new MouseEvent(type, { clientX: 0, bubbles: true }));
    fixture.detectChanges();
    const rows = fixture.nativeElement.querySelectorAll('.tooltip strong, .tooltip > div');
    return Array.from(rows, (row) => (row as HTMLElement).textContent?.trim()).join(' ');
  };
  beforeEach(() => TestBed.resetTestingModule());

  it('takes a colour token per series and dashes on request, legend included', () => {
    const fixture = render([
      { name: 'acct', color: '--chart-3', points: [{ date: '2026-01-01', value: 0 }, { date: '2026-01-02', value: 1 }] },
      { name: 'dep', color: '--chart-3', dashed: true, points: [{ date: '2026-01-01', value: 0 }, { date: '2026-01-02', value: 2 }] },
    ]);
    const paths = fixture.nativeElement.querySelectorAll('path.series');
    expect(paths[0].getAttribute('stroke')).toBe(token('--chart-3'));
    expect(paths[0].getAttribute('stroke-dasharray')).toBeNull();
    expect(paths[1].getAttribute('stroke-dasharray')).toBe('6 4');
    expect(fixture.nativeElement.querySelectorAll('.legend .entry i.dashed')).toHaveLength(1);
  });

  it('keeps the palette colour by index when no colour is given', () => {
    const fixture = render([{ name: 'a', points: [{ date: '2026-01-01', value: 1 }] },
                            { name: 'b', points: [{ date: '2026-01-01', value: 2 }] }]);
    expect(fixture.nativeElement.querySelectorAll('path.series')[1].getAttribute('stroke')).toBe(token('--chart-2'));
  });

  it('ignores nulls when scaling and never writes NaN', () => {
    const fixture = render([{ name: 'a', points: [
      { date: '2026-01-01', value: 1 }, { date: '2026-01-02', value: null }, { date: '2026-01-03', value: 3 }] }]);
    expect(fixture.nativeElement.querySelector('path.series').getAttribute('d')).not.toContain('NaN');
  });

  it('shows "No data to chart." when every value is null', () => {
    const fixture = render([{ name: 'a', points: [{ date: '2026-01-01', value: null }] }]);
    expect(fixture.nativeElement.querySelector('svg')).toBeNull();
    expect(fixture.nativeElement.textContent).toContain('No data to chart.');
  });

  it('keeps the plain tooltip when hoverDetail is off, leaving a null point out', () => {
    const text = hover(render([
      { name: 'ui', points: [{ date: '2026-01-01', value: 10, day: 1 }] },
      { name: 'gap', points: [{ date: '2026-01-01', value: null }] },
      { name: 'bot', points: [{ date: '2026-01-01', value: 1 }] },
    ]));
    expect(text).toBe('2026-01-01 ui: 10.00% bot: 1.00%');
  });

  it('gives cumulative, day % and flag per series when hoverDetail is on, and — for a gap', () => {
    const text = hover(render([
      { name: 'Bot · account', points: [{ date: '2026-01-01', value: 1.5, day: 0.25 }] },
      { name: 'SPY', points: [{ date: '2026-01-01', value: 2, day: -0.5, flag: 'proxy' }] },
      { name: 'Bot · deployed', points: [{ date: '2026-01-01', value: null, flag: 'gap' }] },
    ], true));
    expect(text).toBe('2026-01-01 Bot · account: 1.50% (day 0.25%) SPY: 2.00% (day -0.50%) · proxy Bot · deployed: — · gap');
  });

  it('keeps touch inspection after release and leave, while mouse leave dismisses it', () => {
    const fixture = render([{ name: 'ui', points: [{ date: '2026-01-01', value: 10 }] }]);
    const svg = fixture.nativeElement.querySelector('svg');
    const dispatch = (type: string, pointerType: string) => {
      const event = new MouseEvent(type, { clientX: 0, bubbles: true });
      Object.defineProperty(event, 'pointerType', { value: pointerType });
      svg.dispatchEvent(event);
      fixture.detectChanges();
    };
    dispatch('pointerdown', 'touch');
    expect(fixture.nativeElement.querySelector('.tooltip')?.textContent ?? '').toContain('ui: 10.00%');
    dispatch('pointerup', 'touch');
    dispatch('pointerleave', 'touch');
    expect(fixture.nativeElement.querySelector('.tooltip')?.textContent ?? '').toContain('ui: 10.00%');
    dispatch('pointermove', 'mouse');
    dispatch('pointerleave', 'mouse');
    expect(fixture.nativeElement.querySelector('.tooltip')).toBeNull();
  });

  it('opens the tooltip on a tap', () => {
    const fixture = render([{ name: 'ui', points: [{ date: '2026-01-01', value: 10 }] }]);
    expect(hover(fixture, 'pointerdown')).toContain('ui: 10.00%');
  });
  it('draws a 0 baseline only when zeroLine is set', () => {
    const off = render([{ name: 'a', points: [{ date: '2026-01-01', value: -1 }, { date: '2026-01-02', value: 2 }] }]);
    expect(off.nativeElement.querySelector('line.zero')).toBeNull();
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const on = TestBed.createComponent(LineChart);
    on.componentRef.setInput('series', [{ name: 'a', points: [{ date: '2026-01-01', value: -1 }, { date: '2026-01-02', value: 2 }] }]);
    on.componentRef.setInput('zeroLine', true);
    on.componentRef.setInput('unit', 'Return (%)');
    on.detectChanges();
    expect(on.nativeElement.querySelector('line.zero')).not.toBeNull();
  });

});

describe('LineChart reads SVG_CHART_TOKENS (v246 §A3)', () => {
  const src = readFileSync(join(process.cwd(), 'src/app/ui/line-chart.ts'), 'utf8');

  function render(series: { name: string; color?: string; points: { date: string; value: number }[] }[]) {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const fixture = TestBed.createComponent(LineChart);
    fixture.componentRef.setInput('series', series);
    fixture.componentRef.setInput('unit', 'Return (%)');
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  }
  const POINTS = [{ date: '2026-01-01', value: 0 }, { date: '2026-01-02', value: 1 }];

  it('draws a lone series in the accent, not the categorical blue', () => {
    const stroke = render([{ name: 'Equity', points: POINTS }]).querySelector('path.series')!.getAttribute('stroke');
    expect(stroke).toBe(themedToken('--accent'));
    expect(stroke).not.toBe(themedToken('--chart-1'));
  });

  it('keeps the categorical palette for several series and an explicit colour for any', () => {
    const el = render([{ name: 'a', points: POINTS }, { name: 'b', points: POINTS }]);
    expect([...el.querySelectorAll('path.series')].map((p) => p.getAttribute('stroke')))
      .toEqual([themedToken('--chart-1'), themedToken('--chart-2')]);
    TestBed.resetTestingModule();
    const lone = render([{ name: 'a', color: '--chart-3', points: POINTS }]);
    expect(lone.querySelector('path.series')!.getAttribute('stroke')).toBe(themedToken('--chart-3'));
  });

  it('takes stroke widths and line inks from the shared tokens', () => {
    const css = componentCss('app/ui/line-chart.ts');
    expect(src).toMatch(/import \{[^}]*SVG_CHART_TOKENS[^}]*\} from '\.\/chart\/chart-theme'/);
    expect(src).toMatch(/'\[style\.--chart-stroke-w\]':\s*'chartStrokeW'/);
    expect(src).toMatch(/'\[style\.--chart-stroke-thin\]':\s*'chartStrokeThin'/);
    expect(src).toMatch(/chartStrokeW\s*=\s*SVG_CHART_TOKENS\.strokeWidth\b/);
    expect(src).toMatch(/chartStrokeThin\s*=\s*SVG_CHART_TOKENS\.strokeWidthThin\b/);
    expect(ruleBody(css, 'path.series')).toContain('stroke-width: var(--chart-stroke-w);');
    expect(ruleBody(css, 'line.zero')).toContain(`stroke: var(${CHART_CHROME.axis}); stroke-width: var(--chart-stroke-thin);`);
    expect(css).toContain(`stroke: var(${SVG_CHART_TOKENS.crosshair});`);
    expect(css).not.toMatch(/stroke-width:\s*[\d.]/);
  });
});

describe('LineChart axes (v277 §3.3, correction 15)', () => {
  const at = (date: string, value: number) => ({ date, value });
  function render(points: { date: string; value: number }[], inputs: Record<string, unknown> = {}) {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const fixture = TestBed.createComponent(LineChart);
    fixture.componentRef.setInput('series', [{ name: 'a', points }]);
    fixture.componentRef.setInput('unit', 'ExpR (R)');
    for (const [name, value] of Object.entries(inputs)) fixture.componentRef.setInput(name, value);
    fixture.detectChanges();
    return { fixture, el: fixture.nativeElement as HTMLElement };
  }
  const texts = (el: HTMLElement, selector: string) => [...el.querySelectorAll(selector)].map((t) => t.textContent!.trim());
  const SPAN = [at('2026-01-01', -1), at('2026-01-03', 2), at('2026-01-21', 1)];

  it('names its unit, labels round values in the caller\'s format, and dates both ends', () => {
    const { el } = render(SPAN, { valueFormat: (v: number) => `${v}R` });
    expect(texts(el, 'text.unit')).toEqual(['ExpR (R)']);
    expect(texts(el, 'text.tick.y')).toEqual(['-1R', '0R', '1R', '2R']);
    const dates = texts(el, 'text.tick.x');
    expect([dates[0], dates.at(-1)]).toEqual([date('2026-01-01'), date('2026-01-21')]);
    expect(el.querySelector('svg')!.getAttribute('aria-label')).toBe('ExpR (R) over time');
    expect(el.querySelectorAll('line.axis')).toHaveLength(2);
  });

  it('draws every point inside the axes', () => {
    const { fixture, el } = render(SPAN);
    const { left, right } = fixture.componentInstance.plotInset();
    const xs = [...el.querySelector('path.series')!.getAttribute('d')!.matchAll(/[ML] ([\d.]+) /g)].map((m) => Number(m[1]));
    expect(xs[0]).toBeCloseTo(left, 1);
    expect(xs.at(-1)).toBeCloseTo(600 - right, 1);
  });

  it('draws at its box\'s own width, so tick text is never stretched or shrunk', async () => {
    const original = Object.getOwnPropertyDescriptor(Element.prototype, 'clientWidth')!;
    Object.defineProperty(Element.prototype, 'clientWidth', {
      configurable: true, get() { return (this as HTMLElement).classList.contains('plot') ? 291 : 0; },
    });
    try {
      const { fixture, el } = render(SPAN);
      await fixture.whenStable();
      fixture.detectChanges();
      const svg = el.querySelector('svg')!;
      expect(svg.getAttribute('viewBox')).toBe(`0 0 291 ${svg.getAttribute('height')}`);
      expect(svg.hasAttribute('preserveAspectRatio')).toBe(false);
    } finally {
      Object.defineProperty(Element.prototype, 'clientWidth', original);
    }
  });

  it('names a date near the middle only where the plot is wide enough for three', async () => {
    const points = [at('2026-01-01', 1), at('2026-01-11', 2), at('2026-01-21', 3)];
    const ends = [date('2026-01-01'), date('2026-01-21')];
    expect(texts(render(points).el, 'text.tick.x')).toEqual([ends[0], date('2026-01-11'), ends[1]]);
    const original = Object.getOwnPropertyDescriptor(Element.prototype, 'clientWidth')!;
    Object.defineProperty(Element.prototype, 'clientWidth', {
      configurable: true, get() { return (this as HTMLElement).classList.contains('plot') ? 291 : 0; },
    });
    try {
      const { fixture, el } = render(points);
      await fixture.whenStable();
      fixture.detectChanges();
      expect(texts(el, 'text.tick.x')).toEqual(ends);
    } finally {
      Object.defineProperty(Element.prototype, 'clientWidth', original);
    }
  });

  it('leaves the middle unnamed when no date is near it', () => {
    const { el } = render([at('2026-01-01', 1), at('2026-01-03', 2), at('2026-01-21', 3)]);
    expect(texts(el, 'text.tick.x')).toEqual([date('2026-01-01'), date('2026-01-21')]);
  });

  it('draws a reference line at 0, and none for a value outside the axis', () => {
    expect(render(SPAN, { referenceLine: 0 }).el.querySelector('line.reference')).not.toBeNull();
    expect(render(SPAN, { referenceLine: 55 }).el.querySelector('line.reference')).toBeNull();
    expect(render([at('2026-01-01', 1), at('2026-01-02', 2)], { zeroLine: true }).el.querySelector('line.zero')).toBeNull();
  });

  it('one date gets one label, a flat series one value', () => {
    const { el } = render([at('2026-01-01', 5)]);
    expect(texts(el, 'text.tick.x')).toEqual([date('2026-01-01')]);
    expect(texts(el, 'text.tick.y')).toEqual(['5.00']);
  });

  it('never prints one figure twice on a range finer than the format', () => {
    const { el } = render([at('2026-01-01', 1), at('2026-01-02', 1.006)]);
    const labels = texts(el, 'text.tick.y');
    expect(labels).toEqual([...new Set(labels)]);
    expect(el.querySelectorAll('line.grid')).toHaveLength(labels.length);
  });

  it('hovers the date nearest in time, the one the axis shows under the pointer', () => {
    const { fixture, el } = render(SPAN);
    const svg = el.querySelector('svg')!;
    svg.getBoundingClientRect = () => ({ left: 0, width: 600 }) as DOMRect;
    const { left, right } = fixture.componentInstance.plotInset();
    // 70% of the way is 15 January: nearer the 21st than the 3rd.
    svg.dispatchEvent(new MouseEvent('pointermove', { clientX: left + 0.7 * (600 - left - right), bubbles: true }));
    fixture.detectChanges();
    expect(el.querySelector('.tooltip strong')!.textContent).toBe('2026-01-21');
  });

  it('writes figures in the numeric face at the text floor', () => {
    const css = componentCss('app/ui/line-chart.ts');
    expect(ruleBody(css, '.tick')).toContain('font-family: var(--font-num); font-variant-numeric: tabular-nums;');
    expect(ruleBody(css, '.unit, .tick')).toContain(`font-size: var(${SVG_CHART_TOKENS.labelSize});`);
  });
});
