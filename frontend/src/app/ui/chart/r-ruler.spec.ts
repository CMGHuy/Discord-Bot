import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { ChartLevels } from '../../api/models';
import { componentCss } from '../testing/component-css';
import { RRuler, rulerGeometry } from './r-ruler';

/* v255 §1.5: a 14px bar from −1R (original stop) to the last target; the dot
 * clamps to an end with its value when it runs past. */

const B = { entry: 100, risk: 4, dir: 1 as const };
const LEVELS: ChartLevels = { entry: 100, stop: 96, target1: 108, target2: 114, working_stop: null };

describe('rulerGeometry', () => {
  it('ticks at −1R, 0R and each target, scaled to the last target', () => {
    const g = rulerGeometry(B, LEVELS, null)!;
    expect(g.ticks.map((t) => [t.r, t.label])).toEqual([[-1, '−1R'], [0, '0R'], [2, '+2R'], [3.5, '+3.5R']]);
    expect(g.ticks.map((t) => Math.round(t.pct * 100) / 100)).toEqual([0, 22.22, 66.67, 100]);
    expect(g.dot).toBeNull();
  });

  it('places the dot at −1R, 0R and the last target without overflow', () => {
    expect(rulerGeometry(B, LEVELS, -1)!.dot).toEqual({ pct: 0, r: -1, overflow: null, label: '−1R' });
    expect(rulerGeometry(B, LEVELS, 0)!.dot?.pct).toBeCloseTo(100 / 4.5);
    expect(rulerGeometry(B, LEVELS, 3.5)!.dot).toMatchObject({ pct: 100, overflow: null });
  });

  it('clamps past either end with a marker and the value', () => {
    expect(rulerGeometry(B, LEVELS, -1.4)!.dot).toEqual({ pct: 0, r: -1.4, overflow: 'low', label: '◄ −1.4R' });
    expect(rulerGeometry(B, LEVELS, 4.2)!.dot).toEqual({ pct: 100, r: 4.2, overflow: 'high', label: '+4.2R ►' });
  });

  it('works on a short, and drops a duplicate target tick', () => {
    const short = rulerGeometry({ entry: 100, risk: 5, dir: -1 }, { ...LEVELS, stop: 105, target1: 90, target2: 90 }, null)!;
    expect(short.ticks.map((t) => t.r)).toEqual([-1, 0, 2]);
  });

  it('has no ruler without a target above entry', () => {
    expect(rulerGeometry(B, { ...LEVELS, target1: null, target2: null }, 1)).toBeNull();
    expect(rulerGeometry(B, { ...LEVELS, target1: 98, target2: null }, 1)).toBeNull();
  });
});

describe('RRuler', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  const render = (dotR: number | null, levels: ChartLevels = LEVELS) => {
    const fixture = TestBed.createComponent(RRuler);
    fixture.componentRef.setInput('geometry', rulerGeometry(B, levels, dotR));
    fixture.detectChanges();
    return fixture.nativeElement as HTMLElement;
  };

  it('draws ticks, labels and the dot, and names itself', () => {
    const el = render(1.2);
    expect(el.querySelectorAll('.tick')).toHaveLength(4);
    expect([...el.querySelectorAll('.label')].map((l) => l.textContent?.trim())).toEqual(['−1R', '0R', '+2R', '+3.5R']);
    expect(parseFloat((el.querySelector('.dot') as HTMLElement).style.left)).toBeCloseTo(48.89, 1);
    expect(el.querySelector('.track')?.getAttribute('aria-label')).toBe('R progress from −1R to +3.5R, at +1.2R');
  });

  it('flags an overflowing dot', () => {
    const el = render(-1.4);
    expect(el.querySelector('.dot')?.classList).toContain('overflow');
    expect(el.querySelector('.dot-label')?.textContent?.trim()).toBe('◄ −1.4R');
  });

  const anchors = (el: Element) => ['low', 'high'].filter((c) => el.classList.contains(c));

  it('anchors labels at either end of the track inwards, so none overhangs', () => {
    const el = render(1.2);
    expect([...el.querySelectorAll('.label')].map(anchors)).toEqual([['low'], [], [], ['high']]);
    expect(anchors(el.querySelector('.dot-label')!)).toEqual([]);
    const css = componentCss('app/ui/chart/r-ruler.ts');
    expect(css).toMatch(/\.label\.low[^{]*\{[^}]*transform:\s*none/);
    expect(css).toMatch(/\.label\.high[^{]*\{[^}]*transform:\s*translateX\(-100%\)/);
  });

  it('anchors an in-range dot label sitting exactly on an end', () => {
    expect(anchors(render(-1).querySelector('.dot-label')!)).toEqual(['low']);
    expect(anchors(render(3.5).querySelector('.dot-label')!)).toEqual(['high']);
    // +3.4R is at ~98%: not exactly an end, yet centred its label overhangs the host by a pixel.
    expect(anchors(render(3.4).querySelector('.dot-label')!)).toEqual(['high']);
    expect(anchors(render(-0.9).querySelector('.dot-label')!)).toEqual(['low']);
  });

  it('keeps a dot on either end inside the track, so the host never scrolls sideways', () => {
    const dotAnchors = (el: Element) => ['at-start', 'at-end'].filter((c) => el.querySelector('.dot')!.classList.contains(c));
    expect(dotAnchors(render(-1))).toEqual(['at-start']);
    expect(dotAnchors(render(3.5))).toEqual(['at-end']);
    expect(dotAnchors(render(1.2))).toEqual([]);
    const css = componentCss('app/ui/chart/r-ruler.ts');
    expect(css).toMatch(/\.at-end[^{]*\{[^}]*translate\(-100%/);
  });

  const labelLeftsFor = (target1: number, target2: number | null) =>
    [...render(null, { ...LEVELS, target1, target2 }).querySelectorAll<HTMLElement>('.label')]
      .map((l) => Math.round(parseFloat(l.style.left) * 100) / 100);

  // Merged (v268) from "keeps the wider gap before the 100% label, without dragging 0R towards
  // the start" and "keeps both gaps when the labels are shifted back from the far end". An end
  // label is anchored inwards, so its neighbour needs 13.5%, not 9%.
  it.each([
    { case: 'the wider gap before the 100% label, without dragging 0R towards the start', first: 113.6, second: 114, expected: [0, 22.22, 86.5, 100] },
    { case: 'both gaps when the labels are shifted back from the far end', first: 100.4, second: 100.8, expected: [0, 77.5, 86.5, 100] },
  ])('keeps $case', ({ first, second, expected }) => {
    expect(labelLeftsFor(first, second)).toEqual(expected);
  });

  it('keeps the wider gap after the 0% label and 9% between two centred labels', () => {
    expect(labelLeftsFor(140, null)).toEqual([0, 13.5, 100]);
    expect(labelLeftsFor(100.8, 140)).toEqual([0, 13.5, 22.5, 100]);
  });

  it('renders nothing without geometry', () => {
    const fixture = TestBed.createComponent(RRuler);
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).querySelector('.track')).toBeNull();
  });

  it('is a 14px track (spec §1.5)', () => {
    expect(componentCss('app/ui/chart/r-ruler.ts')).toMatch(/\.track\s*\{[^}]*height:\s*14px/);
  });
});
