import { DestroyRef, Injectable, InjectionToken, Provider, Signal, inject, signal } from '@angular/core';

/** The OS "reduce motion" setting; the CSS side is the one
 *  `@media (prefers-reduced-motion: reduce)` block in styles/_motion.scss. */
export const REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)';

/** Set to `false` by src/test-setup.ts (a global: under `ng test` that file is
 *  its own module copy, `globalThis` is shared). Unset in the browser. */
export const MOTION_TEST_DEFAULT_KEY = '__sbMotionTestDefault';

function testDefault(): boolean | null {
  const value = (globalThis as Record<string, unknown>)[MOTION_TEST_DEFAULT_KEY];
  return typeof value === 'boolean' ? value : null;
}

/** A pinned answer, for tests. `null` = follow the browser; the root default
 *  is `null` in the browser and the test default (`false`) in a spec. */
export const MOTION_FIXED = new InjectionToken<boolean | null>('MOTION_FIXED', {
  providedIn: 'root',
  factory: testDefault,
});

/** Pin `animate` (`true` / `false`) or follow the OS setting (`'live'`). */
export function provideMotion(animate: boolean | 'live'): Provider {
  return { provide: MOTION_FIXED, useValue: animate === 'live' ? null : animate };
}

function reducedMotionList(): MediaQueryList | null {
  return typeof window !== 'undefined' && typeof window.matchMedia === 'function'
    ? window.matchMedia(REDUCED_MOTION_QUERY)
    : null;
}

/**
 * The one TS source of "may this browser animate?" (spec v253 §1.1, D1): true
 * unless the OS asks for reduced motion, following a change live. No in-app
 * switch, no stored preference. Count-up, draw-in and the exit helper read it;
 * CSS honours the same query in styles/_motion.scss. No matchMedia: animates.
 */
@Injectable({ providedIn: 'root' })
export class MotionService {
  private readonly state = signal(true);
  readonly animate: Signal<boolean> = this.state.asReadonly();

  constructor() {
    const fixed = inject(MOTION_FIXED);
    const destroyRef = inject(DestroyRef);
    if (fixed !== null) {
      this.state.set(fixed);
      return;
    }
    const list = reducedMotionList();
    if (list === null) return;
    this.state.set(!list.matches);
    const onChange = (event: { matches: boolean }) => this.state.set(!event.matches);
    list.addEventListener('change', onChange);
    destroyRef.onDestroy(() => list.removeEventListener('change', onChange));
  }
}
