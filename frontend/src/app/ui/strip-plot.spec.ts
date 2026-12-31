import { componentCss, ruleBody } from './testing/component-css';
import {provideZonelessChangeDetection}from'@angular/core';import{TestBed}from'@angular/core/testing';import{beforeEach,describe,expect,it}from'vitest';import{median,StripPlot}from'./strip-plot';describe('StripPlot',()=>{beforeEach(()=>TestBed.configureTestingModule({providers:[provideZonelessChangeDetection()]}));it('calculates medians',()=>{expect(median([3,1,2])).toBe(2);expect(median([1,2,3,4])).toBe(2.5);expect(median([])).toBeNull()});it('draws ticks and medians on one scale',()=>{const f=TestBed.createComponent(StripPlot);f.componentRef.setInput('groups',[{label:'Winners',values:[.2,.3,.4],tone:'pos'},{label:'Losers',values:[.6,.8],tone:'neg'}]);f.componentRef.setInput('unit','days held');f.detectChanges();const e=f.nativeElement as HTMLElement;expect(e.querySelectorAll('line.tick').length).toBe(5);expect(e.querySelectorAll('line.median').length).toBe(2);expect(e.textContent).toContain('N=3');expect(e.textContent).toContain('median 0.30d')})});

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
