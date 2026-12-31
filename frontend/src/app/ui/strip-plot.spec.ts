import { componentCss, ruleBody } from './testing/component-css';
import {provideZonelessChangeDetection}from'@angular/core';import{TestBed}from'@angular/core/testing';import{beforeEach,describe,expect,it}from'vitest';import{median,StripGroup,StripPlot}from'./strip-plot';describe('StripPlot',()=>{beforeEach(()=>TestBed.configureTestingModule({providers:[provideZonelessChangeDetection()]}));it('calculates medians',()=>{expect(median([3,1,2])).toBe(2);expect(median([1,2,3,4])).toBe(2.5);expect(median([])).toBeNull()});it('draws ticks and medians on one scale',()=>{const f=TestBed.createComponent(StripPlot);f.componentRef.setInput('groups',[{label:'Winners',values:[.2,.3,.4],tone:'pos'},{label:'Losers',values:[.6,.8],tone:'neg'}]);f.componentRef.setInput('unit','days held');f.detectChanges();const e=f.nativeElement as HTMLElement;expect(e.querySelectorAll('line.tick').length).toBe(5);expect(e.querySelectorAll('line.median').length).toBe(2);expect(e.textContent).toContain('N=3');expect(e.textContent).toContain('median 0.30d')})});

describe('StripPlot days axis (v277 §3.3)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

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
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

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
