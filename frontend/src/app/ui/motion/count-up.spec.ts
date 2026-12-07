import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { PreferencesStore } from '../../stores/preferences.store';
import { Figure } from '../figure';
import { MetricCard } from '../metric-card';
import { MetricChip } from '../metric-chip';
import { StatTile } from '../stat-tile';
import { COUNT_MS, CountUp, easeOutCubic, glowFor } from './count-up';
import { MotionStarts } from './motion-starts';
import { provideMotion } from './motion.service';

let frames: FrameRequestCallback[] = [];
let handles = new Map<number, FrameRequestCallback>();

/** Runs every queued frame at time `at` (ms); frames they queue wait for the next call. */
function frame(at: number): void {
  const due = frames;
  frames = [];
  for (const callback of due) callback(at);
}

function configure(animate: boolean): void {
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideRouter([]),
      provideMotion(animate),
      { provide: PreferencesStore, useValue: { values: () => ({}) } },
    ],
  });
}

@Component({
  imports: [CountUp],
  template: `<span class="value" [sbCountUp]="value()" [countFormat]="format" countKey="figure:Expectancy"
    [countAbsent]="absent()"></span>`,
})
class Host {
  readonly value = signal<number | null>(100);
  readonly absent = signal('—');
  readonly format = (value: number) => value.toFixed(1);
}

function mount() {
  const fixture = TestBed.createComponent(Host);
  fixture.detectChanges();
  const span = (fixture.nativeElement as HTMLElement).querySelector('.value') as HTMLElement;
  return { fixture, span, text: () => span.textContent };
}

beforeEach(() => {
  frames = [];
  handles = new Map();
  // Zoneless Angular races its own change-detection flush against
  // requestAnimationFrame and cancels the loser, so a bare queue would hold
  // (and cancel) Angular's callbacks too. Only the directive's step frames
  // are queued; cancel removes exactly its own handle.
  vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => {
    if (callback.name !== 'step') return 0;
    frames.push(callback);
    handles.set(frames.length, callback);
    return frames.length;
  });
  vi.stubGlobal('cancelAnimationFrame', (handle: number) => {
    const callback = handles.get(handle);
    frames = frames.filter((queued) => queued !== callback);
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('easeOutCubic', () => {
  it('runs 0 to 1 and is past three quarters at the midpoint', () => {
    expect(easeOutCubic(0)).toBe(0);
    expect(easeOutCubic(0.5)).toBe(0.875);
    expect(easeOutCubic(1)).toBe(1);
  });
});

describe('CountUp (spec v168 §3 #3)', () => {
  it('under On counts 0 to the value through intermediate values and settles on the formatted value', () => {
    configure(true);
    const { text } = mount();
    expect(text()).toBe('0.0');
    frame(0);
    frame(COUNT_MS / 2);
    expect(text()).toBe('87.5');
    frame(COUNT_MS);
    expect(text()).toBe('100.0');
    expect(frames).toHaveLength(0);
    expect(TestBed.inject(MotionStarts).entries()).toEqual([{ kind: 'count-first', key: 'figure:Expectancy' }]);
  });

  it('under On eases a later change from A to B', () => {
    configure(true);
    const { fixture, text } = mount();
    frame(0);
    frame(COUNT_MS);
    fixture.componentInstance.value.set(200);
    fixture.detectChanges();
    expect(text()).toBe('100.0');
    frame(1000);
    frame(1000 + COUNT_MS / 2);
    expect(text()).toBe('187.5');
    frame(1000 + COUNT_MS);
    expect(text()).toBe('200.0');
    expect(TestBed.inject(MotionStarts).count('count-change')).toBe(1);
  });

  it('shows the absent text at once for null, with no count', () => {
    configure(true);
    TestBed.overrideTemplate(Host, `<span class="value" [sbCountUp]="null" [countFormat]="format"
      countKey="figure:Expectancy"></span>`);
    const { text } = mount();
    expect(text()).toBe('—');
    expect(frames).toHaveLength(0);
    expect(TestBed.inject(MotionStarts).entries()).toEqual([]);
  });

  it('uses countAbsent for null when one is given', () => {
    configure(true);
    const { fixture, text } = mount();
    fixture.componentInstance.absent.set('n/a');
    fixture.componentInstance.value.set(null);
    fixture.detectChanges();
    expect(text()).toBe('n/a');
  });

  it('with motion off renders the final value synchronously, first value and changes alike', () => {
    configure(false);
    const { fixture, text } = mount();
    expect(text()).toBe('100.0');
    fixture.componentInstance.value.set(42);
    fixture.detectChanges();
    expect(text()).toBe('42.0');
    expect(frames).toHaveLength(0);
    expect(TestBed.inject(MotionStarts).entries()).toEqual([]);
  });

  it('does not replay: a re-created element with a spent claim renders its final value', () => {
    configure(true);
    const first = mount();
    first.fixture.destroy();
    const second = mount();
    expect(second.text()).toBe('100.0');
    expect(TestBed.inject(MotionStarts).count('count-first')).toBe(1);
  });

  it('cancels its frame on destroy', () => {
    configure(true);
    const { fixture } = mount();
    expect(frames).toHaveLength(1);
    fixture.destroy();
    expect(frames).toHaveLength(0);
  });

  it('writes the final value when requestAnimationFrame does not exist', () => {
    vi.stubGlobal('requestAnimationFrame', undefined);
    configure(true);
    const { text } = mount();
    expect(text()).toBe('100.0');
  });
});

describe('CountUp wired into the KPI primitives (spec amendment 1)', () => {
  function finish(): void {
    frame(0);
    frame(COUNT_MS);
  }

  it('sb-figure counts its value and settles on the unit-formatted text', () => {
    configure(true);
    const f = TestBed.createComponent(Figure);
    f.componentRef.setInput('label', 'Expectancy');
    f.componentRef.setInput('value', 1234.5);
    f.componentRef.setInput('unit', '%');
    f.componentRef.setInput('decimals', 1);
    f.detectChanges();
    const value = (f.nativeElement as HTMLElement).querySelector('.value')!;
    expect(value.textContent).toBe('0.0%');
    finish();
    expect(value.textContent).toBe('1,234.5%');
    expect(TestBed.inject(MotionStarts).entries()).toEqual([{ kind: 'count-first', key: 'figure:Expectancy' }]);
  });

  it('sb-stat-tile counts the number inside its pre-formatted text', () => {
    configure(true);
    const f = TestBed.createComponent(StatTile);
    f.componentRef.setInput('label', 'Total P&L');
    f.componentRef.setInput('value', '+$1,240');
    f.detectChanges();
    const value = (f.nativeElement as HTMLElement).querySelector('.value')!;
    expect(value.textContent).toBe('$0');
    finish();
    expect(value.textContent).toBe('+$1,240');
    expect(TestBed.inject(MotionStarts).entries()).toEqual([{ kind: 'count-first', key: 'stat:Total P&L' }]);
  });

  it('sb-stat-tile shows text with no number as it is', () => {
    configure(true);
    const f = TestBed.createComponent(StatTile);
    f.componentRef.setInput('label', 'Status');
    f.componentRef.setInput('value', 'n/a');
    f.detectChanges();
    expect((f.nativeElement as HTMLElement).querySelector('.value')!.textContent).toBe('n/a');
    expect(frames).toHaveLength(0);
  });

  it('sb-metric-card counts with toFixed and its unit', () => {
    configure(true);
    const f = TestBed.createComponent(MetricCard);
    f.componentRef.setInput('label', 'Balance');
    f.componentRef.setInput('value', 50);
    f.componentRef.setInput('unit', ' €');
    f.detectChanges();
    const value = (f.nativeElement as HTMLElement).querySelector('.value')!;
    finish();
    expect(value.textContent).toBe('50.00 €');
    expect(TestBed.inject(MotionStarts).entries()).toEqual([{ kind: 'count-first', key: 'metric:Balance' }]);
  });

  it('sb-metric-chip counts with toFixed and its unit', () => {
    configure(true);
    const f = TestBed.createComponent(MetricChip);
    f.componentRef.setInput('label', 'Win rate');
    f.componentRef.setInput('value', 61);
    f.componentRef.setInput('unit', '%');
    f.componentRef.setInput('decimals', 0);
    f.detectChanges();
    const value = (f.nativeElement as HTMLElement).querySelector('.value')!;
    finish();
    expect(value.textContent).toBe('61%');
    expect(TestBed.inject(MotionStarts).entries()).toEqual([{ kind: 'count-first', key: 'chip:Win rate' }]);
  });

  it('sb-figure shows its final value at once under the Off test default', () => {
    configure(false);
    const f = TestBed.createComponent(Figure);
    f.componentRef.setInput('label', 'Expectancy');
    f.componentRef.setInput('value', 54.23);
    f.componentRef.setInput('unit', '%');
    f.componentRef.setInput('decimals', 1);
    f.detectChanges();
    expect((f.nativeElement as HTMLElement).querySelector('.value')!.textContent).toBe('54.2%');
  });
});

/* Spec v256 §1 "Value change" and §2; index Handoff 9. A later value change
 * glows mint (up) or coral (down), whether or not the number counts; the first
 * value never glows. The class comes off at its own animationend, on the next
 * change (to replay) and on destroy. */
describe('glowFor (v256 §1)', () => {
  it('names no glow for a first value or an unchanged one', () => {
    expect(glowFor(null, 5)).toBeNull();
    expect(glowFor(5, 5)).toBeNull();
    expect(glowFor(0, -0)).toBeNull();
  });

  it('glows up for a rise and down for a fall, negatives included', () => {
    expect(glowFor(5, 6)).toBe('count-glow-up');
    expect(glowFor(6, 5)).toBe('count-glow-down');
    expect(glowFor(-2, -1)).toBe('count-glow-up');
    expect(glowFor(-1, -2)).toBe('count-glow-down');
  });
});

@Component({
  imports: [CountUp],
  template: `<span class="value" [class]="tone()" [sbCountUp]="value()" [countFormat]="format" countKey="figure:Win rate"></span>`,
})
class ToneHost {
  readonly value = signal<number | null>(50);
  readonly tone = signal('pos');
  readonly format = (value: number) => value.toFixed(1);
}

describe('CountUp count-change glow (v256 §1)', () => {
  const GLOWS = ['count-glow-up', 'count-glow-down'];

  function mountTone() {
    const fixture = TestBed.createComponent(ToneHost);
    fixture.detectChanges();
    const span = (fixture.nativeElement as HTMLElement).querySelector('.value') as HTMLElement;
    const change = (value: number | null) => {
      fixture.componentInstance.value.set(value);
      fixture.detectChanges();
    };
    const glows = () => GLOWS.filter((cls) => span.classList.contains(cls));
    return { fixture, span, change, glows };
  }

  /** jsdom has no AnimationEvent; the directive reads only animationName. */
  const animationEnd = (name: string) => Object.assign(new Event('animationend'), { animationName: name });

  for (const animate of [true, false]) {
    it(`never glows the first value (motion ${animate ? 'on' : 'off'})`, () => {
      configure(animate);
      const { glows } = mountTone();
      expect(glows()).toEqual([]);
    });

    it(`glows mint on a rise and coral on a fall (motion ${animate ? 'on' : 'off'})`, () => {
      configure(animate);
      const { change, glows } = mountTone();
      change(60);
      expect(glows()).toEqual(['count-glow-up']);
      change(40);
      expect(glows()).toEqual(['count-glow-down']);
    });
  }

  it('glows under reduced motion while the text is final at once and nothing counts', () => {
    configure(false);
    const { change, glows, span } = mountTone();
    change(75);
    expect(span.textContent).toBe('75.0');
    expect(frames).toHaveLength(0);
    expect(glows()).toEqual(['count-glow-up']);
    expect(TestBed.inject(MotionStarts).entries()).toEqual([]);
  });

  it('glows while the number counts, and the count itself is unchanged', () => {
    configure(true);
    const { change, glows, span } = mountTone();
    frame(0);
    frame(COUNT_MS);
    change(100);
    expect(glows()).toEqual(['count-glow-up']);
    expect(span.textContent).toBe('50.0');
    frame(1000);
    frame(1000 + COUNT_MS);
    expect(span.textContent).toBe('100.0');
    expect(TestBed.inject(MotionStarts).count('count-change')).toBe(1);
  });

  it('drops the glow at its own animationend and keeps it for any other animation', () => {
    configure(false);
    const { change, glows, span } = mountTone();
    change(60);
    span.dispatchEvent(animationEnd('sb-flash-up'));
    expect(glows()).toEqual(['count-glow-up']);
    span.dispatchEvent(animationEnd('sb-count-glow-down'));
    expect(glows()).toEqual(['count-glow-up']);
    span.dispatchEvent(animationEnd('sb-count-glow-up'));
    expect(glows()).toEqual([]);
  });

  it('replays the glow on a second rise: removed, then added again', () => {
    configure(false);
    const { change, glows, span } = mountTone();
    change(60);
    const removed = vi.spyOn(span.classList, 'remove');
    change(70);
    expect(removed).toHaveBeenCalledWith('count-glow-up');
    expect(glows()).toEqual(['count-glow-up']);
  });

  it("keeps the glow when the host's [class] binding changes in the same pass", () => {
    configure(false);
    const { fixture, span, glows } = mountTone();
    fixture.componentInstance.value.set(30);
    fixture.componentInstance.tone.set('neg');
    fixture.detectChanges();
    expect(span.classList.contains('value')).toBe(true);
    expect(span.classList.contains('neg')).toBe(true);
    expect(span.classList.contains('pos')).toBe(false);
    expect(glows()).toEqual(['count-glow-down']);
  });

  it('drops the glow when the value goes absent, and the value after that does not glow', () => {
    configure(false);
    const { change, glows } = mountTone();
    change(60);
    change(null);
    expect(glows()).toEqual([]);
    change(80);
    expect(glows()).toEqual([]);
  });

  it('drops the glow on destroy', () => {
    configure(false);
    const { fixture, change, glows } = mountTone();
    change(60);
    fixture.destroy();
    expect(glows()).toEqual([]);
  });
});
