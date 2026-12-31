import { Directive, effect, ElementRef, inject, input } from '@angular/core';

import { MotionStarts } from './motion/motion-starts';

/** What a host can flash on: a number (up or down) or a pre-formatted string (neutral). */
export type FlashValue = number | string | null | undefined;
export type FlashClass = 'flash-up' | 'flash-down' | 'flash-change';
const FLASH_CLASSES: readonly FlashClass[] = ['flash-up', 'flash-down', 'flash-change'];

/** The tint a change earns: none when nothing changed or either side is absent, up or down between two
 *  numbers, neutral otherwise (text has no direction). */
export function flashFor(prior: FlashValue, next: FlashValue): FlashClass | null {
  if (next === prior || next === null || next === undefined || prior === null || prior === undefined) return null;
  if (typeof next === 'number' && typeof prior === 'number') return next > prior ? 'flash-up' : 'flash-down';
  return 'flash-change';
}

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
 * The tint is --pos-soft / --neg-soft fading over --dur-flash (900ms), with the text briefly
 * in --flash-up-text / --flash-down-text (styles/_motion.scss). A changed
 * string (sb-stat-tile's pre-formatted figure) has no direction and takes the
 * neutral --accent-soft and --text instead (v277 §2.6). It runs
 * whatever the OS motion setting: the tint is colour, not movement, so the
 * reduced-motion block in styles/_motion.scss keeps it (spec v253 §1). Every
 * flash it starts is recorded in MotionStarts for the no-replay gate.
 */
@Directive({ selector: '[sbFlash]' })
export class Flash {
  readonly sbFlash = input.required<FlashValue>();

  private readonly host = inject(ElementRef<HTMLElement>).nativeElement as HTMLElement;
  private readonly starts = inject(MotionStarts);
  private previous: FlashValue;
  private seen = false;

  constructor() {
    effect(() => {
      const next = this.sbFlash();
      const prior = this.previous;
      this.previous = next;

      if (!this.seen) { this.seen = true; return; }
      const cls = flashFor(prior, next);
      if (cls === null) return;

      this.host.classList.remove(...FLASH_CLASSES);
      // Force a reflow so a second change within the animation restarts it
      // rather than being swallowed.
      void this.host.offsetWidth;
      this.host.classList.add(cls);
      this.host.addEventListener('animationend', () => this.host.classList.remove(cls), { once: true });
      this.starts.record('flash', 'flash');
    });
  }
}
