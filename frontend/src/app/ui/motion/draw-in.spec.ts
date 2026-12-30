import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { describe, expect, it } from 'vitest';

import { ChartContainer } from '../chart-container';
import { DonutComponent } from '../donut';
import { DotPlot } from '../dot-plot';
import { Gauge } from '../gauge';
import { Sparkline } from '../sparkline';
import { DRAW_FALLBACK_MS, DRAW_IN_CANVAS_MS, DrawIn, DrawShape } from './draw-in';
import { MotionStarts } from './motion-starts';
import { provideMotion } from './motion.service';
import { RouteEntryService } from './route-entry.service';

function configure(animate: boolean): void {
  TestBed.configureTestingModule({
    providers: [provideZonelessChangeDetection(), provideRouter([]), provideMotion(animate)],
  });
}

@Component({
  imports: [DrawIn],
  template: `@if (shown()) {
    <div class="chart" [sbDrawIn]="key()" [drawShape]="shape()" [drawReady]="ready()"><span class="inner"></span></div>
  }`,
})
class Host {
  readonly shown = signal(true);
  readonly key = signal('sparkline:Equity');
  readonly shape = signal<DrawShape>('inset');
  readonly ready = signal(true);
}

function mount(patch: (host: Host) => void = () => undefined) {
  const fixture = TestBed.createComponent(Host);
  patch(fixture.componentInstance);
  fixture.detectChanges();
  const chart = () => (fixture.nativeElement as HTMLElement).querySelector('.chart') as HTMLElement;
  return { fixture, chart, starts: TestBed.inject(MotionStarts), entry: TestBed.inject(RouteEntryService) };
}

describe('DrawIn (spec v168 §3 #9)', () => {
  it('under On clips the chart in with the inset reveal and records the start', () => {
    configure(true);
    const { chart, starts } = mount();
    expect(chart().classList).toContain('sb-draw-in');
    expect(starts.entries()).toContainEqual({ kind: 'draw-in', key: 'sparkline:Equity' });
  });

  it('uses the radial reveal for drawShape circle', () => {
    configure(true);
    const { chart } = mount((host) => host.shape.set('circle'));
    expect(chart().classList).toContain('sb-draw-in-radial');
    expect(chart().classList).not.toContain('sb-draw-in');
  });

  it('a second claim in the same activation renders unclipped', () => {
    configure(true);
    mount();
    const second = mount();
    expect(second.chart().classList).not.toContain('sb-draw-in');
    expect(second.starts.count('draw-in')).toBe(1);
  });

  it('re-created after a refetch, the chart does not draw in again', () => {
    configure(true);
    const { fixture, chart, starts } = mount();
    fixture.componentInstance.shown.set(false);
    fixture.detectChanges();
    fixture.componentInstance.shown.set(true);
    fixture.detectChanges();
    expect(chart().classList).not.toContain('sb-draw-in');
    expect(starts.count('draw-in')).toBe(1);
  });

  it('spends the claim but never clips with motion off', () => {
    configure(false);
    const { chart, starts, entry } = mount();
    expect(chart().classList).not.toContain('sb-draw-in');
    expect(starts.count('draw-in')).toBe(0);
    expect(entry.claim('sparkline:Equity')).toBe(false);
  });

  it('waits for drawReady before it claims, then draws in once ready', () => {
    configure(true);
    const { fixture, chart, starts } = mount((host) => host.ready.set(false));
    expect(chart().classList).not.toContain('sb-draw-in');
    expect(starts.count('draw-in')).toBe(0);
    fixture.componentInstance.ready.set(true);
    fixture.detectChanges();
    expect(chart().classList).toContain('sb-draw-in');
    expect(starts.count('draw-in')).toBe(1);
  });

  it("removes the class on its own animationend, not on a child's", () => {
    configure(true);
    const { chart } = mount();
    chart().querySelector('.inner')!.dispatchEvent(new Event('animationend', { bubbles: true }));
    expect(chart().classList).toContain('sb-draw-in');
    chart().dispatchEvent(new Event('animationend'));
    expect(chart().classList).not.toContain('sb-draw-in');
  });

  it('removes the class after DRAW_FALLBACK_MS when no animationend arrives', async () => {
    configure(true);
    const { chart } = mount();
    expect(chart().classList).toContain('sb-draw-in');
    await new Promise((resolve) => setTimeout(resolve, DRAW_FALLBACK_MS + 50));
    expect(chart().classList).not.toContain('sb-draw-in');
  });

  it('leaves no class behind when destroyed mid-reveal', () => {
    configure(true);
    const { fixture, chart } = mount();
    const element = chart();
    fixture.destroy();
    expect(element.classList).not.toContain('sb-draw-in');
  });

  it('uses the canvas reveal for drawShape canvas (v255 §4)', () => {
    configure(true);
    const { chart, starts } = mount((host) => host.shape.set('canvas'));
    expect(chart().classList).toContain('sb-draw-in-canvas');
    expect(chart().classList).not.toContain('sb-draw-in');
    expect(starts.count('draw-in')).toBe(1);
  });

  it('spends the canvas claim but never clips with motion off', () => {
    configure(false);
    const { chart, entry } = mount((host) => host.shape.set('canvas'));
    expect(chart().classList).not.toContain('sb-draw-in-canvas');
    expect(entry.claim('sparkline:Equity')).toBe(false);
  });

  it('does not replay the canvas reveal when the chart is re-created', () => {
    configure(true);
    const { fixture, chart, starts } = mount((host) => host.shape.set('canvas'));
    fixture.componentInstance.shown.set(false);
    fixture.detectChanges();
    fixture.componentInstance.shown.set(true);
    fixture.detectChanges();
    expect(chart().classList).not.toContain('sb-draw-in-canvas');
    expect(starts.count('draw-in')).toBe(1);
  });

  it('takes the canvas class off on its own fallback', async () => {
    configure(true);
    const { chart } = mount((host) => host.shape.set('canvas'));
    expect(DRAW_IN_CANVAS_MS).toBeLessThan(DRAW_FALLBACK_MS);
    await new Promise((resolve) => setTimeout(resolve, DRAW_IN_CANVAS_MS + 250));
    expect(chart().classList).not.toContain('sb-draw-in-canvas');
  });

  it('draws over §2.6\'s 700ms, the same number as --dur-draw, with a 900ms fallback (v277 §2.6)', () => {
    expect(DRAW_IN_CANVAS_MS).toBe(700);
    expect(DRAW_FALLBACK_MS).toBe(900);
    const tokens = readFileSync(join(process.cwd(), 'src/styles/_tokens.scss'), 'utf8');
    expect(tokens).toContain(`--dur-draw: ${DRAW_IN_CANVAS_MS}ms;`);
  });
});

describe('the five chart primitives draw in (spec v168 §3 #9)', () => {
  function keys(): string[] {
    return TestBed.inject(MotionStarts).entries().filter((start) => start.kind === 'draw-in').map((start) => start.key);
  }

  it('sb-sparkline reveals its svg left to right', () => {
    configure(true);
    const f = TestBed.createComponent(Sparkline);
    f.componentRef.setInput('points', [1, 3, 2]);
    f.componentRef.setInput('label', 'Equity');
    f.detectChanges();
    expect((f.nativeElement as HTMLElement).querySelector('svg')!.classList).toContain('sb-draw-in');
    expect(keys()).toEqual(['sparkline:Equity']);
  });

  it('sb-gauge reveals its svg radially', () => {
    configure(true);
    const f = TestBed.createComponent(Gauge);
    f.componentRef.setInput('label', 'Heat utilisation');
    f.componentRef.setInput('value', 62);
    f.detectChanges();
    expect((f.nativeElement as HTMLElement).querySelector('svg')!.classList).toContain('sb-draw-in-radial');
    expect(keys()).toEqual(['gauge:Heat utilisation']);
  });

  it('sb-donut reveals its svg radially', () => {
    configure(true);
    const f = TestBed.createComponent(DonutComponent);
    f.componentRef.setInput('slices', [
      { label: 'Win', count: 3, tone: 'pos' },
      { label: 'Loss', count: 2, tone: 'neg' },
    ]);
    f.detectChanges();
    expect((f.nativeElement as HTMLElement).querySelector('svg')!.classList).toContain('sb-draw-in-radial');
    expect(keys()).toEqual(['donut']);
  });

  it('sb-dot-plot reveals its svg left to right', () => {
    configure(true);
    const f = TestBed.createComponent(DotPlot);
    f.componentRef.setInput('points', [{ label: 'MACD', n: 140, value: 0.2 }]);
    f.componentRef.setInput('floor', 20);
    f.detectChanges();
    expect((f.nativeElement as HTMLElement).querySelector('svg')!.classList).toContain('sb-draw-in');
    expect(keys()).toEqual(['dot-plot:ExpR']);
  });

  it('sb-chart-container waits for the chart to be ready, then reveals the surface', () => {
    configure(true);
    const f = TestBed.createComponent(ChartContainer);
    f.componentRef.setInput('caption', 'Price');
    f.componentRef.setInput('loading', true);
    f.detectChanges();
    const surface = (f.nativeElement as HTMLElement).querySelector('.surface')!;
    expect(surface.classList).not.toContain('sb-draw-in');
    expect(keys()).toEqual([]);
    f.componentRef.setInput('loading', false);
    f.detectChanges();
    expect(surface.classList).toContain('sb-draw-in');
    expect(keys()).toEqual(['chart:Price']);
  });

  it('under the Off test default no primitive clips', () => {
    configure(false);
    const f = TestBed.createComponent(Sparkline);
    f.componentRef.setInput('points', [1, 3, 2]);
    f.detectChanges();
    expect((f.nativeElement as HTMLElement).querySelector('svg')!.classList).not.toContain('sb-draw-in');
    expect(keys()).toEqual([]);
  });
});
