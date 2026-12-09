import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { SplitDivider, clampSplit, readSplit, writeSplit } from './split-divider';
import { componentCss } from './testing/component-css';

@Component({
  imports: [SplitDivider],
  template: `<div class="frame"><sb-split-divider [(value)]="pct" [min]="min()" /></div>`,
})
class Host {
  readonly pct = signal(60);
  readonly min = signal(40);
}

describe('clampSplit, readSplit, writeSplit (spec v254 §1.2)', () => {
  afterEach(() => { localStorage.clear(); vi.restoreAllMocks(); });

  it('rounds and keeps 40..70', () => {
    expect([clampSplit(12), clampSplit(55.4), clampSplit(55.6), clampSplit(99)]).toEqual([40, 55, 56, 70]);
  });

  it('reads 60 when nothing or junk is stored, and a stored value clamped', () => {
    expect(readSplit('trades')).toBe(60);
    localStorage.setItem('sb.split.trades', 'abc');
    expect(readSplit('trades')).toBe(60);
    localStorage.setItem('sb.split.trades', '99');
    expect(readSplit('trades')).toBe(70);
    writeSplit('trades', 45);
    expect(localStorage.getItem('sb.split.trades')).toBe('45');
    expect(readSplit('trades')).toBe(45);
    expect(readSplit('calendar')).toBe(60);
  });

  it('falls back to 60 when storage throws, and never throws on write', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('denied'); });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('quota'); });
    expect(readSplit('trades')).toBe(60);
    expect(() => writeSplit('trades', 50)).not.toThrow();
  });
});

describe('sb-split-divider (spec v254 §1.2)', () => {
  let fixture: ComponentFixture<Host>;
  const divider = () => (fixture.nativeElement as HTMLElement).querySelector<HTMLElement>('sb-split-divider')!;
  const key = (k: string) => {
    divider().dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true }));
    fixture.detectChanges();
  };
  const pointer = (type: string, clientX: number) => {
    const event = new MouseEvent(type, { clientX, button: 0, bubbles: true });
    Object.defineProperty(event, 'pointerId', { value: 1 });
    divider().dispatchEvent(event);
    fixture.detectChanges();
  };

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(Host);
    fixture.detectChanges();
  });

  it('is a focusable vertical separator carrying the list percentage', () => {
    const el = divider();
    expect(el.getAttribute('role')).toBe('separator');
    expect(el.getAttribute('tabindex')).toBe('0');
    expect(el.getAttribute('aria-orientation')).toBe('vertical');
    expect(el.getAttribute('aria-label')).toBe('Resize list and detail');
    expect([el.getAttribute('aria-valuenow'), el.getAttribute('aria-valuemin'), el.getAttribute('aria-valuemax')]).toEqual(['60', '40', '70']);
  });

  it('moves 5% per arrow, jumps with Home and End, and stops at the limits', () => {
    key('ArrowRight');
    expect(fixture.componentInstance.pct()).toBe(65);
    key('ArrowRight');
    key('ArrowRight');
    expect(fixture.componentInstance.pct()).toBe(70);
    key('Home');
    expect(fixture.componentInstance.pct()).toBe(40);
    key('ArrowLeft');
    expect(fixture.componentInstance.pct()).toBe(40);
    key('End');
    expect(divider().getAttribute('aria-valuenow')).toBe('70');
  });

  it('never goes under its min (the list floor)', () => {
    fixture.componentInstance.min.set(52);
    fixture.detectChanges();
    expect(divider().getAttribute('aria-valuemin')).toBe('52');
    key('Home');
    expect(fixture.componentInstance.pct()).toBe(52);
  });

  it('follows a pointer drag against its parent, and only while pressed', () => {
    divider().parentElement!.getBoundingClientRect = () => ({ left: 100, width: 1000 }) as DOMRect;
    pointer('pointermove', 600);
    expect(fixture.componentInstance.pct()).toBe(60);
    pointer('pointerdown', 700);
    pointer('pointermove', 650);
    expect(fixture.componentInstance.pct()).toBe(55);
    pointer('pointermove', 2000);
    expect(fixture.componentInstance.pct()).toBe(70);
    pointer('pointerup', 2000);
    pointer('pointermove', 600);
    expect(fixture.componentInstance.pct()).toBe(70);
  });
});

describe('sb-split-divider hit area (V255-15c)', () => {
  it('is 44px both ways even beside a pane shorter than that, taking no width', () => {
    const css = componentCss('app/ui/split-divider.ts', 'sb-split-divider');
    const host = /:host\s*\{([^}]*)\}/.exec(css)![1];
    expect(host).toMatch(/width:\s*44px/);
    expect(host).toMatch(/min-height:\s*44px/);
    expect(host).toMatch(/margin-inline:\s*-22px/);
    expect(host).toMatch(/align-self:\s*stretch/);
  });
});
