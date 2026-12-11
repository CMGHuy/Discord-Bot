import { Component, provideZonelessChangeDetection } from '@angular/core'; import { TestBed } from '@angular/core/testing'; import { beforeEach, describe, expect, it } from 'vitest';
import { Panel } from './layout'; import { Viewport } from './breakpoints'; import { PanelGrid, PanelTrack } from './panel-grid';
import { ComponentFixture } from '@angular/core/testing';
import { signal } from '@angular/core';
import { componentCss } from './testing/component-css';
const SOURCE_CSS = componentCss('app/ui/panel-grid.ts');
@Component({ imports: [PanelGrid, Panel], template: `<sb-panel-grid [track]="track"><sb-panel heading="One" /><sb-panel heading="Two" /><sb-panel heading="Three" /></sb-panel-grid>` }) class Host { track: PanelTrack = 'narrow'; }
function render(track?: PanelTrack) { const f = TestBed.createComponent(Host); if (track) f.componentInstance.track = track; f.detectChanges(); return (f.nativeElement as HTMLElement).querySelector('sb-panel-grid') as HTMLElement; }
describe('PanelGrid (v80 D4)', () => { beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));
  it('defaults narrow and accepts wide', () => { expect(render().classList).toContain('narrow'); expect(render('wide').classList).toContain('wide'); });
  it('lays panels directly as grid items', () => { const grid = render(); expect(getComputedStyle(grid).display).toBe('grid'); expect([...grid.children]).toHaveLength(3); });
  it('offers two track widths and one-column phone fallback', () => { expect([...SOURCE_CSS.matchAll(/minmax\(min\((\d+)px, 100%\), 1fr\)/g)].map(([, width]) => width)).toEqual(['220', '320']); expect(SOURCE_CSS).toMatch(/@media \(max-width: 639px\) \{\s*:host,\s*:host\(\.wide\) \{\s*grid-template-columns: minmax\(0, 1fr\);\s*\}/); });
});

@Component({
  imports: [PanelGrid],
  template: `
    <sb-panel-grid [order]="order()" [viewportAt]="viewportAt()">
      <div data-panel-id="positions">P</div>
      <div data-panel-id="performance">Q</div>
      <div data-panel-id="activity">R</div>
    </sb-panel-grid>
  `,
})
class OrderHost {
  readonly viewportAt = signal<Viewport | null>(null);
  readonly order = signal<Partial<Record<Viewport, string[]>> | null>(null);
}

describe('sb-panel-grid ordering', () => {
  let fixture: ComponentFixture<OrderHost>;
  let host: OrderHost;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    fixture = TestBed.createComponent(OrderHost);
    host = fixture.componentInstance;
    fixture.detectChanges();
  });

  const orders = () =>
    [...(fixture.nativeElement as HTMLElement).querySelectorAll('[data-panel-id]')]
      .map((n) => (n as HTMLElement).style.order);

  it('sets no order when none is declared', () => {
    expect(orders()).toEqual(['', '', '']);
  });

  // Merged (v268) from "orders by the band it is in" (performance first, positions second,
  // activity third) and "falls back to declaration order in a band with no entry".
  it.each([
    { case: 'orders by the band it is in', viewport: 'xs', expected: ['1', '0', '2'] },
    { case: 'falls back to declaration order in a band with no entry', viewport: 'lg', expected: ['', '', ''] },
  ] as { case: string; viewport: 'xs' | 'lg'; expected: string[] }[])('$case', ({ viewport, expected }) => {
    host.order.set({ xs: ['performance', 'positions', 'activity'] });
    host.viewportAt.set(viewport);
    fixture.detectChanges();
    expect(orders()).toEqual(expected);
  });

  it('leaves an unnamed panel after the named ones rather than dropping it', () => {
    host.order.set({ xs: ['activity'] });
    host.viewportAt.set('xs');
    fixture.detectChanges();
    const [positions, performance, activity] = orders();
    expect(Number(activity)).toBeLessThan(Number(positions));
    expect(Number(activity)).toBeLessThan(Number(performance));
  });
});
