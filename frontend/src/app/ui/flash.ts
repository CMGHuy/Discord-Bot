import { Directive, effect, ElementRef, inject, input } from '@angular/core';

import { MotionStarts } from './motion/motion-starts';

/**
 * Flash a cell when its value actually changed.
 *
 * Under real-time push a CARD flash on every event is a permanent flicker
 * rather than feedback, so v168 still forbids re-animating anything on a push
 * (styles/_motion.scss, spec v168 §4). What stays open is motion scoped to the
 * specific cell whose number moved, which is the useful half.
 *
 * Two rules make it feedback instead of noise:
 *   - never on first render (everything is new on arrival — that is a strobe)
 *   - never when a re-render reports the same value (a re-render is not a
 *     change, and Angular does plenty of them)
 *
 * The tint is --pos-soft / --neg-soft fading over 1.1s, with the text briefly
 * in --flash-up-text / --flash-down-text (styles/_motion.scss). It runs
 * whatever the OS motion setting: the tint is colour, not movement, so the
 * reduced-motion block in styles/_motion.scss keeps it (spec v253 §1). Every
 * flash it starts is recorded in MotionStarts for the no-replay gate.
 */
@Directive({ selector: '[sbFlash]' })
export class Flash {
  readonly sbFlash = input.required<number | null | undefined>();

  private readonly host = inject(ElementRef<HTMLElement>).nativeElement as HTMLElement;
  private readonly starts = inject(MotionStarts);
  private previous: number | null | undefined;
  private seen = false;

  constructor() {
    effect(() => {
      const next = this.sbFlash();
      const prior = this.previous;
      this.previous = next;

      if (!this.seen) { this.seen = true; return; }
      if (next === prior) return;
      if (typeof next !== 'number' || typeof prior !== 'number') return;

      const cls = next > prior ? 'flash-up' : 'flash-down';
      this.host.classList.remove('flash-up', 'flash-down');
      // Force a reflow so a second change within the animation restarts it
      // rather than being swallowed.
      void this.host.offsetWidth;
      this.host.classList.add(cls);
      this.host.addEventListener(
        'animationend',
        () => this.host.classList.remove(cls),
        { once: true },
      );
      this.starts.record('flash', 'flash');
    });
  }
}
