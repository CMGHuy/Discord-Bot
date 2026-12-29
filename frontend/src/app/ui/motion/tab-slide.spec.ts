import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { TabSlide, travelOf } from './tab-slide';

@Component({
  imports: [TabSlide],
  template: `
    <div class="body" [sbTabSlide]="tab()" [slideOrder]="order()">
      @switch (tab()) {
        @case ('one') { <section class="pane">One</section> }
        @case ('two') { <section class="pane">Two</section> }
        @default { <section class="pane">Other <i class="deep"></i></section> }
      }
    </div>`,
})
class SwitchHost {
  readonly order = signal<readonly string[]>(['one', 'two', 'three']);
  readonly tab = signal('one');
}

@Component({
  imports: [TabSlide],
  template: `<div class="body" [sbTabSlide]="tab()" [slideOrder]="order"><p class="kept">{{ tab() }}</p></div>`,
})
class KeptHost {
  readonly order = ['one', 'two', 'three'];
  readonly tab = signal('one');
}

/* Spec v256 §1 "Tab and segment switch": the tab body slides in from the
 * side the reader moved towards, inside a clipping container. jsdom runs
 * no CSS animation, so the slide is asserted through the class and the
 * data-travel attribute the CSS keys on (V256-2). */
describe('TabSlide (v256 §1)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  async function settle<T>(fixture: ComponentFixture<T>): Promise<void> {
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
  }

  async function mount<T>(type: new () => T): Promise<ComponentFixture<T>> {
    const fixture = TestBed.createComponent(type);
    await settle(fixture);
    return fixture;
  }

  const body = (f: ComponentFixture<unknown>) => (f.nativeElement as HTMLElement).querySelector('.body') as HTMLElement;
  const pane = (f: ComponentFixture<unknown>) => body(f).querySelector(':scope > .pane') as HTMLElement;
  const slideEnd = (target: Element, animationName: string) =>
    target.dispatchEvent(Object.assign(new Event('animationend', { bubbles: true }), { animationName }));

  it('makes its host the clipping container and slides nothing on the first value', async () => {
    const f = await mount(SwitchHost);
    expect(body(f).classList).toContain('sb-tab-slide');
    expect(body(f).classList).toContain('body');
    expect(body(f).hasAttribute('data-travel')).toBe(false);
    expect(pane(f).className).toBe('pane');
  });

  it('slides the new tab in from the right when the reader moves right', async () => {
    const f = await mount(SwitchHost);
    f.componentInstance.tab.set('three');
    await settle(f);
    expect(body(f).getAttribute('data-travel')).toBe('right');
    expect(body(f).querySelectorAll(':scope > .pane')).toHaveLength(1);
    expect(pane(f).classList).toContain('slide-right');
  });

  it('slides from the left when the reader moves back', async () => {
    const f = await mount(SwitchHost);
    f.componentInstance.tab.set('three');
    await settle(f);
    f.componentInstance.tab.set('one');
    await settle(f);
    expect(body(f).getAttribute('data-travel')).toBe('left');
    expect(pane(f).classList).toContain('slide-left');
    expect(pane(f).classList).not.toContain('slide-right');
  });

  it('restarts the slide on a child that survives the switch', async () => {
    const f = await mount(KeptHost);
    const kept = body(f).querySelector('.kept') as HTMLElement;
    const removed = vi.spyOn(kept.classList, 'remove');
    f.componentInstance.tab.set('two');
    await settle(f);
    f.componentInstance.tab.set('three');
    await settle(f);
    expect(body(f).querySelector('.kept')).toBe(kept);
    expect(removed).toHaveBeenCalledTimes(2);
    expect(removed).toHaveBeenLastCalledWith('slide-left', 'slide-right');
    expect(kept.classList).toContain('slide-right');
    f.componentInstance.tab.set('one');
    await settle(f);
    expect([...kept.classList].filter((c) => c.startsWith('slide-'))).toEqual(['slide-left']);
  });

  it('slides nothing for a key missing from the order, or for the same key again', async () => {
    const f = await mount(SwitchHost);
    f.componentInstance.tab.set('unlisted');
    await settle(f);
    expect(body(f).hasAttribute('data-travel')).toBe(false);
    expect(pane(f).className).toBe('pane');
    f.componentInstance.tab.set('one');
    await settle(f);
    expect(body(f).hasAttribute('data-travel')).toBe(false);
    f.componentInstance.tab.set('one');
    await settle(f);
    expect(pane(f).className).toBe('pane');
  });

  it('does not slide when only the order changes', async () => {
    const f = await mount(SwitchHost);
    f.componentInstance.order.set(['three', 'two', 'one']);
    await settle(f);
    expect(body(f).hasAttribute('data-travel')).toBe(false);
    expect(pane(f).className).toBe('pane');
  });

  it("takes the class off at the child's own slide end, and only then", async () => {
    const f = await mount(SwitchHost);
    f.componentInstance.tab.set('three');
    await settle(f);
    slideEnd(pane(f).querySelector('.deep')!, 'sb-slide-from-right'); // a grandchild's event
    slideEnd(pane(f), 'sb-att-halo'); // another animation on the child
    expect(pane(f).classList).toContain('slide-right');
    slideEnd(pane(f), 'sb-slide-from-right');
    expect(pane(f).className).toBe('pane');
  });
});

describe('travelOf (v256 §1)', () => {
  it('reads a move to a later tab as right and to an earlier one as left', () => {
    expect(travelOf(0, 2)).toBe('right');
    expect(travelOf(3, 1)).toBe('left');
  });

  it('has no travel for the same tab or an unknown one', () => {
    expect(travelOf(1, 1)).toBeNull();
    expect(travelOf(-1, 2)).toBeNull();
    expect(travelOf(2, -1)).toBeNull();
    expect(travelOf(-1, -1)).toBeNull();
  });
});
