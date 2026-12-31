import { componentCss, ruleBody } from './testing/component-css';
import { ComponentFixture } from '@angular/core/testing';
import { afterEach, vi } from 'vitest';
import { Viewport, ViewportService } from './breakpoints';
import { viewportStub } from './testing/viewport-stub';
import {provideZonelessChangeDetection}from'@angular/core';import{TestBed}from'@angular/core/testing';import{beforeEach,describe,expect,it}from'vitest';import{median,StripGroup,StripPlot}from'./strip-plot';describe('StripPlot',()=>{beforeEach(()=>TestBed.configureTestingModule({providers:[provideZonelessChangeDetection()]}));it('calculates medians',()=>{expect(median([3,1,2])).toBe(2);expect(median([1,2,3,4])).toBe(2.5);expect(median([])).toBeNull()});it('draws ticks and medians on one scale',()=>{const f=TestBed.createComponent(StripPlot);f.componentRef.setInput('groups',[{label:'Winners',values:[.2,.3,.4],tone:'pos'},{label:'Losers',values:[.6,.8],tone:'neg'}]);f.componentRef.setInput('unit','days held');f.detectChanges();const e=f.nativeElement as HTMLElement;expect(e.querySelectorAll('line.tick').length).toBe(5);expect(e.querySelectorAll('line.median').length).toBe(2);expect(e.textContent).toContain('N=3');expect(e.textContent).toContain('median 0.30d')})});

describe('StripPlot days axis (v277 §3.3)', () => {
  // The 110px column: under jsdom's 320px fallback width it leaves room for two tick steps.
  beforeEach(() => TestBed.configureTestingModule({
    providers: [provideZonelessChangeDetection(), { provide: ViewportService, useValue: viewportStub('xs') }],
  }));

  function render(groups: { label: string; values: number[] }[]) {
    const f = TestBed.createComponent(StripPlot);
    f.componentRef.setInput('groups', groups);
    f.componentRef.setInput('unit', 'days held');
    f.detectChanges();
    return f.nativeElement as HTMLElement;
  }
  const ticks = (el: HTMLElement) => [...el.querySelectorAll('text.axis-tick')];

  it('ticks the axis under the rows and names its unit', () => {
    const el = render([{ label: 'Winners', values: [.2, .3, .4] }, { label: 'Losers', values: [.6, .8] }]);
    expect(el.querySelector('text.unit')!.textContent).toBe('days held');
    expect(ticks(el).map((t) => t.textContent!.trim())).toEqual(['0.0', '0.5']);
    // The zero tick starts at the plot's left edge, so it never runs into the unit beside it.
    expect(ticks(el)[0].getAttribute('text-anchor')).toBe('start');
  });

  it('keeps tick labels distinct when there are no values', () => {
    expect(ticks(render([{ label: 'Winners', values: [] }])).map((t) => t.textContent!.trim())).toEqual(['0.00', '0.01']);
  });
});

describe('StripPlot draws at its own width (v179 layout audit: 11px text stays 11px)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  it('sets the viewBox to the host box width, so one unit is one pixel and the labels never shrink', async () => {
    const original = Object.getOwnPropertyDescriptor(Element.prototype, 'clientWidth')!;
    Object.defineProperty(Element.prototype, 'clientWidth', {
      configurable: true, get() { return (this as HTMLElement).classList.contains('host') ? 291 : 0; },
    });
    try {
      const f = TestBed.createComponent(StripPlot);
      f.componentRef.setInput('groups', [{ label: 'Winners', values: [.2], tone: 'pos' }]);
      f.componentRef.setInput('unit', 'days held');
      f.detectChanges();
      await f.whenStable();
      f.detectChanges();
      expect((f.nativeElement as HTMLElement).querySelector('svg')!.getAttribute('viewBox')).toMatch(/^0 0 291 /);
    } finally {
      Object.defineProperty(Element.prototype, 'clientWidth', original);
    }
  });

  it('sizes its labels from the 11px token, not a literal', () => {
    const css = componentCss('app/ui/strip-plot.ts');
    expect(css).not.toMatch(/font-size:\s*11px/);
    expect(ruleBody(css, '.label')).toContain('font-size: var(--text-micro);');
    expect(ruleBody(css, '.sub')).toContain('font-size: var(--text-micro);');
  });
});

describe('StripPlot row labels wrap inside the label column instead of being cut (v277)', () => {
  // The phone layout: the 110px column, where rows wrap onto as many lines as they need.
  beforeEach(() => TestBed.configureTestingModule({
    providers: [provideZonelessChangeDetection(), { provide: ViewportService, useValue: viewportStub('xs') }],
  }));

  function render(groups: StripGroup[], suffix = 'd') {
    const f = TestBed.createComponent(StripPlot);
    f.componentRef.setInput('groups', groups);
    f.componentRef.setInput('unit', 'days held');
    f.componentRef.setInput('suffix', suffix);
    f.detectChanges();
    return f.nativeElement as HTMLElement;
  }
  const texts = (el: HTMLElement, selector: string) =>
    [...el.querySelectorAll(selector)].map((t) => t.textContent!.trim());
  const num = (e: Element, name: string) => Number(e.getAttribute(name));

  it('puts the name on the first line and the figures under it', () => {
    const el = render([{ label: 'Winners', values: [.93] }]);
    expect(texts(el, 'text.label')).toEqual(['Winners']);
    expect(texts(el, 'text.sub')).toEqual(['N=1', 'median 0.93d']);
  });

  it('keeps figures that fit on one line together', () => {
    const el = render([{ label: 'Entry → TP1', figure: 'IQR 1–1', values: [2, 2] }], ' sessions');
    expect(texts(el, 'text.label')).toEqual(['Entry → TP1']);
    expect(texts(el, 'text.sub')).toEqual(['IQR 1–1 · N=2', 'median 2.00', 'sessions']);
  });

  it('wraps a very long name, even one with no spaces, without dropping a character', () => {
    const el = render([{ label: 'Averyveryverylongstrategyname breakout and retest', values: [] }]);
    const lines = texts(el, 'text.label');
    expect(lines.every((line) => line.length <= 16)).toBe(true);
    expect(lines.join('').replace(/ /g, '')).toBe('Averyveryverylongstrategynamebreakoutandretest');
  });

  it('grows every row to hold its lines, and keeps the axis under the last row', () => {
    const el = render([
      { label: 'Entry → TP1', figure: 'IQR 1.25–3.75', values: [2] },
      { label: 'Entry → exit', figure: 'IQR 12.25–30.75', values: [4] },
    ], ' sessions');
    const lines = [...el.querySelectorAll('text.label, text.sub')];
    const ys = lines.map((t) => num(t, 'y'));
    expect(ys).toEqual([...ys].sort((a, b) => a - b));
    ys.slice(1).forEach((y, i) => expect(y - ys[i]).toBeGreaterThanOrEqual(14));
    const bases = [...el.querySelectorAll('line.base')];
    const axisY = num(bases.at(-1)!, 'y1');
    expect(ys.at(-1)! + 3).toBeLessThanOrEqual(axisY);
    expect(num(el.querySelector('text.axis-tick')!, 'y')).toBe(axisY + 16);
    expect(num(el.querySelector('svg')!, 'height')).toBeGreaterThan(axisY + 16);
    el.querySelectorAll('line.tick, line.median').forEach((l) => expect(num(l, 'y2')).toBeLessThanOrEqual(axisY));
  });

  it('gives the full row text to assistive tech and the tooltip', () => {
    const el = render([{ label: 'Entry → TP1', figure: 'IQR 1–1', values: [2] }], ' sessions');
    expect(el.querySelector('svg')!.getAttribute('aria-label'))
      .toBe('Distribution by group. Entry → TP1, IQR 1–1, N=1, median 2.00 sessions');
    el.querySelector('line.tick')!.dispatchEvent(new FocusEvent('focus'));
    TestBed.tick();
    expect(el.querySelector('sb-chart-tooltip')!.textContent).toContain('Entry → TP1');
  });
});

/** Renders in a host box `width` px wide, at a viewport step. */
async function renderAt(viewport: Viewport, width: number, groups: StripGroup[], suffix = 'd') {
  TestBed.configureTestingModule({
    providers: [provideZonelessChangeDetection(), { provide: ViewportService, useValue: viewportStub(viewport) }],
  });
  vi.spyOn(Element.prototype, 'clientWidth', 'get').mockImplementation(function (this: Element) {
    return this.classList.contains('host') ? width : 0;
  });
  const f = TestBed.createComponent(StripPlot);
  f.componentRef.setInput('groups', groups);
  f.componentRef.setInput('unit', 'sessions held');
  f.componentRef.setInput('suffix', suffix);
  await settle(f);
  return { f, el: f.nativeElement as HTMLElement };
}
async function settle(f: ComponentFixture<StripPlot>) {
  f.detectChanges();
  await f.whenStable();
  f.detectChanges();
}
const lineTexts = (el: Element, selector: string) =>
  [...el.querySelectorAll(selector)].map((t) => t.textContent!.trim());
const attr = (e: Element, name: string) => Number(e.getAttribute(name));
/** The label column's right edge, read off the drawing: where the row's own strip starts. */
const column = (el: Element) => attr(el.querySelector('line.base')!, 'x1');

const PARTIALS: StripGroup[] = [
  { label: 'Entry → TP1', figure: 'IQR 1.25–3.75', values: Array(31).fill(2) },
  { label: 'TP1 → exit', figure: 'IQR 2–2', values: [2, 2, 2, 2, 4] },
  { label: 'Entry → exit', figure: 'IQR 4–4', values: [4, 4, 4, 4, 6] },
];
const EXECUTION: StripGroup[] = [
  { label: 'Winners', values: Array(324).fill(.93) },
  { label: 'Losers', values: Array(267).fill(.64) },
];

describe('StripPlot label column from 640px up (v277, partner 2026-12-31)', () => {
  afterEach(() => vi.restoreAllMocks());

  it.each(['sm', 'md', 'lg', 'xl'] as const)('gives each Partials row two lines at %s', async (viewport) => {
    const { el } = await renderAt(viewport, 700, PARTIALS, ' sessions');
    expect(lineTexts(el, 'text.label')).toEqual(['Entry → TP1', 'TP1 → exit', 'Entry → exit']);
    // The axis already names the sessions, so the row line leaves the word out.
    expect(lineTexts(el, 'text.sub')).toEqual(
      ['IQR 1.25–3.75 · N=31 · median 2.00', 'IQR 2–2 · N=5 · median 2.00', 'IQR 4–4 · N=5 · median 4.00']);
    expect(el.querySelector('svg')!.getAttribute('aria-label')).toContain('median 2.00 sessions');
  });

  it('gives each Execution row two lines in a column of about 160px', async () => {
    const { el } = await renderAt('md', 700, EXECUTION);
    expect(lineTexts(el, 'text.label')).toEqual(['Winners', 'Losers']);
    expect(lineTexts(el, 'text.sub')).toEqual(['N=324 · median 0.93d', 'N=267 · median 0.64d']);
    expect(column(el)).toBe(160);
  });

  it('moves the labels, strips, ticks and axis together with the column', async () => {
    const { el } = await renderAt('lg', 700, PARTIALS, ' sessions');
    const labelW = column(el);
    expect(labelW).toBeGreaterThan(160);
    expect(labelW).toBeLessThanOrEqual(240);
    el.querySelectorAll('text.label, text.sub, text.unit').forEach((t) => expect(attr(t, 'x')).toBe(labelW - 6));
    el.querySelectorAll('line.base').forEach((l) => expect(attr(l, 'x1')).toBe(labelW));
    expect(attr(el.querySelector('text.axis-tick')!, 'x')).toBe(labelW);
    // The first row's median of 2, on a scale that ends at 6, sits a third of the way along the plot.
    expect(attr(el.querySelector('line.median')!, 'x1')).toBeCloseTo(labelW + (700 - labelW - 8) / 3, 5);
  });

  it('never lets the column take more than half of a narrow chart', async () => {
    const { el } = await renderAt('md', 300, PARTIALS, ' sessions');
    expect(column(el)).toBe(150);
  });

  it('keeps the 110px column and the unit words below 640px', async () => {
    const { el } = await renderAt('xs', 360, PARTIALS, ' sessions');
    expect(column(el)).toBe(110);
    expect(lineTexts(el, 'text.sub').join(' ')).toContain('sessions');
  });
});

describe('StripPlot at the 125% text size (v277)', () => {
  const FONT_125 = 15.625;
  let size = 12.5;
  beforeEach(() => {
    const real = window.getComputedStyle.bind(window);
    vi.spyOn(window, 'getComputedStyle').mockImplementation((el, pseudo) =>
      (el as HTMLElement).style.fontSize === 'var(--text-micro)'
        ? ({ fontSize: `${size}px` }) as CSSStyleDeclaration
        : real(el, pseudo));
  });
  afterEach(() => {
    size = 12.5;
    document.documentElement.removeAttribute('style');
    vi.restoreAllMocks();
  });

  /** No line is wider than its column (0.52em a character), and no line box overlaps the next. */
  function expectClear(el: Element) {
    const room = column(el) - 6;
    const lines = [...el.querySelectorAll('text.label, text.sub')];
    lines.forEach((t) => expect(t.textContent!.trim().length * .52 * FONT_125).toBeLessThanOrEqual(room));
    const ys = lines.map((t) => attr(t, 'y'));
    ys.slice(1).forEach((y, i) => expect(y - ys[i]).toBeGreaterThanOrEqual(FONT_125 * 1.1));
    const axisY = attr([...el.querySelectorAll('line.base')].at(-1)!, 'y1');
    expect(ys.at(-1)! + 4).toBeLessThanOrEqual(axisY);
  }

  it('wraps shorter and spaces lines further on a phone', async () => {
    size = FONT_125;
    const { el } = await renderAt('xs', 360, PARTIALS, ' sessions');
    expectClear(el);
    expect(column(el)).toBe(110);
  });

  it('widens the column with the text so Partials rows stay at two lines', async () => {
    size = FONT_125;
    const { el } = await renderAt('lg', 900, PARTIALS, ' sessions');
    expectClear(el);
    expect(el.querySelectorAll('text.label, text.sub')).toHaveLength(6);
  });

  it('follows the Text size control while the chart is on screen', async () => {
    const { f, el } = await renderAt('xs', 360, EXECUTION);
    const firstBaseline = () => attr(el.querySelector('text.label')!, 'y');
    expect(firstBaseline()).toBe(14);
    size = FONT_125;
    document.documentElement.style.setProperty('--text-scale', '1.25');
    await new Promise((resolve) => setTimeout(resolve));
    await settle(f);
    expectClear(el);
    expect(firstBaseline()).toBe(18);
  });
});
