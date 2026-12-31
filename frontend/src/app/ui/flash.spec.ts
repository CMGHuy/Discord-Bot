import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { TestBed } from '@angular/core/testing';
import { Component, provideZonelessChangeDetection, signal } from '@angular/core';
import { beforeEach, describe, expect, it } from 'vitest';

import { Flash, flashFor } from './flash';
import { MotionStarts } from './motion/motion-starts';
import { MotionService } from './motion/motion.service';

@Component({
  imports: [Flash],
  template: `<span [sbFlash]="value()">{{ value() }}</span>`,
})
class Host { value = signal(1); }

function setup() {
  const f = TestBed.createComponent(Host);
  f.detectChanges();
  return { f, span: (f.nativeElement as HTMLElement).querySelector('span')! };
}

describe('Flash', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  it('does not flash on first render', () => {
    // Everything is "new" on arrival; flashing every cell would be a
    // full-screen strobe on load.
    expect(setup().span.classList.contains('flash-up')).toBe(false);
  });

  // Merged (v268) from "flashes up when the value rises" and "flashes down when the value falls".
  it.each([
    { case: 'up when the value rises', next: 2, flash: 'flash-up' },
    { case: 'down when the value falls', next: 0, flash: 'flash-down' },
  ])('flashes $case', ({ next, flash }) => {
    const { f, span } = setup();
    f.componentInstance.value.set(next);
    f.detectChanges();
    expect(span.classList.contains(flash)).toBe(true);
  });

  it('does not flash when a re-render reports the same value', () => {
    const { f, span } = setup();
    f.componentInstance.value.set(1);
    f.detectChanges();
    expect(span.className).toBe('');
  });
});

/* Spec v253 §1: the flash is colour, not movement, so it runs with motion
 * off too -- the spec default (`animate()` false) and the OS reduced-motion
 * setting alike. Nothing scales its duration to zero any more, so its
 * animationend still fires and takes the class off. */
describe('Flash with motion off', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  it('still flashes under the false test default', () => {
    expect(TestBed.inject(MotionService).animate()).toBe(false);
    const { f, span } = setup();
    f.componentInstance.value.set(2);
    f.detectChanges();
    expect(span.classList).toContain('flash-up');
    expect(TestBed.inject(MotionStarts).count('flash')).toBe(1);
  });

  it('takes the class off on animationend', () => {
    const { f, span } = setup();
    f.componentInstance.value.set(0);
    f.detectChanges();
    expect(span.classList).toContain('flash-down');
    span.dispatchEvent(new Event('animationend'));
    expect(span.className).toBe('');
  });

  it('does not read MotionService at all', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/ui/flash.ts'), 'utf8');
    expect(source).not.toMatch(/MotionService|motion\.(mode|animate)\(/);
  });
});

describe('Flash records its starts (v168 §4)', () => {
  it('records one flash per real change, none on first render or a repeat', () => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
    const starts = TestBed.inject(MotionStarts);
    const { f } = setup();
    expect(starts.count('flash')).toBe(0);
    f.componentInstance.value.set(2);
    f.detectChanges();
    f.componentInstance.value.set(2);
    f.detectChanges();
    f.componentInstance.value.set(1);
    f.detectChanges();
    expect(starts.entries()).toEqual([
      { kind: 'flash', key: 'flash' },
      { kind: 'flash', key: 'flash' },
    ]);
  });

});

@Component({
  imports: [Flash],
  template: `<span [sbFlash]="text()">{{ text() }}</span>`,
})
class TextHost { text = signal<string | null>('68%'); }

describe('Flash on text (v277 §2.6)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  function mount() {
    const f = TestBed.createComponent(TextHost);
    f.detectChanges();
    return { f, span: (f.nativeElement as HTMLElement).querySelector('span')! };
  }

  it('tints a changed string neutrally, never up or down', () => {
    const { f, span } = mount();
    expect(span.className).toBe('');
    f.componentInstance.text.set('71%');
    f.detectChanges();
    expect([...span.classList]).toEqual(['flash-change']);
    expect(TestBed.inject(MotionStarts).count('flash')).toBe(1);
  });

  it('leaves the same string, and an arriving or vanishing one, untinted', () => {
    const { f, span } = mount();
    for (const next of ['68%', null, '70%']) {
      f.componentInstance.text.set(next);
      f.detectChanges();
    }
    expect(span.className).toBe('');
  });

  it('decides the class as a pure rule', () => {
    expect(flashFor(1, 2)).toBe('flash-up');
    expect(flashFor(2, 1)).toBe('flash-down');
    expect(flashFor('a', 'b')).toBe('flash-change');
    expect(flashFor(1, '2')).toBe('flash-change');
    for (const [prior, next] of [[1, 1], ['a', 'a'], [null, 1], [1, null], [undefined, 'a'], ['a', undefined]] as const) {
      expect(flashFor(prior, next), `${prior} -> ${next}`).toBeNull();
    }
  });
});
