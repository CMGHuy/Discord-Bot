import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';

import { ScatterComponent, ScatterPoint } from './scatter';

function render(points: ScatterPoint[]) {
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  const fixture = TestBed.createComponent(ScatterComponent);
  fixture.componentRef.setInput('points', points);
  fixture.componentRef.setInput('xLabel', 'MAE (R)');
  fixture.componentRef.setInput('yLabel', 'MFE (R)');
  fixture.detectChanges();
  return fixture.nativeElement as HTMLElement;
}
const texts = (el: HTMLElement, selector: string) => [...el.querySelectorAll(selector)].map((t) => t.textContent!.trim());

describe('ScatterComponent axes (v277 §3.3)', () => {
  it('ticks both axes and names both quantities', () => {
    const el = render([{ x: 0.5, y: 2, tone: 'pos' }, { x: 1, y: 0.4, tone: 'neg' }]);
    expect(texts(el, 'text.unit')).toEqual(['MFE (R)', 'MAE (R)']);
    expect(texts(el, 'text.tick.y')).toEqual(['0.0', '0.5', '1.0', '1.5', '2.0']);
    expect(texts(el, 'text.tick.x')[0]).toBe('0.0');
    expect(el.querySelectorAll('circle.pt')).toHaveLength(2);
  });

  it('puts a point at both maxima in the plot\'s corner, inside the box', () => {
    const el = render([{ x: 4, y: 10 }]);
    const width = Number(el.querySelector('svg')!.getAttribute('viewBox')!.split(' ')[2]);
    expect(Number(el.querySelector('circle.pt')!.getAttribute('cx'))).toBeLessThan(width);
    expect(Number(el.querySelector('circle.pt')!.getAttribute('cy'))).toBeGreaterThan(0);
  });

  it('draws nothing without points', () => {
    expect(render([]).querySelector('svg')).toBeNull();
  });
});
