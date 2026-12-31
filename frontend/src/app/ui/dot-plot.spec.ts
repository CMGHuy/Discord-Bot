import {provideZonelessChangeDetection} from '@angular/core';import {TestBed} from '@angular/core/testing';import {beforeEach,describe,expect,it} from 'vitest';import {DotPlot} from './dot-plot';
describe('DotPlot',()=>{beforeEach(()=>TestBed.configureTestingModule({providers:[provideZonelessChangeDetection()]}));it('renders filled and withheld dots with 44px hit areas',()=>{const f=TestBed.createComponent(DotPlot);f.componentRef.setInput('points',[{label:'MACD',n:140,value:.2},{label:'VP',n:9,value:null}]);f.componentRef.setInput('floor',20);f.detectChanges();const e=f.nativeElement as HTMLElement;const dots=[...e.querySelectorAll('circle.dot')];expect(dots[0].classList.contains('withheld')).toBe(false);expect(dots[1].classList.contains('withheld')).toBe(true);expect([...e.querySelectorAll('circle.hit')].every(c=>c.getAttribute('r')==='26')).toBe(true);expect(e.querySelector('line.floor')).not.toBeNull();expect(e.querySelector('table')!.textContent).toContain('withheld')});
it('ticks ExpR on the left and trades on a log scale below (v277 §3.3)', () => {
  const f = TestBed.createComponent(DotPlot);
  f.componentRef.setInput('points', [{ label: 'MACD', n: 140, value: .2 }]);
  f.componentRef.setInput('floor', 20);
  f.detectChanges();
  const texts = (s: string) => [...(f.nativeElement as HTMLElement).querySelectorAll(s)].map((t) => t.textContent!.trim());
  expect(texts('text.unit')).toEqual(['ExpR', 'Trades (log scale)']);
  expect(texts('text.tick.y')).toEqual(['−0.50', '0.00', '0.50']);
  expect(texts('text.tick.x')).toEqual(['1', '10', '100']);
});
});
