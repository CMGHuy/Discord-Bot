import { Directive, ElementRef, afterRenderEffect, effect, inject, input, signal, untracked } from '@angular/core';

/** Where the reader moved: towards a later tab is 'right'. */
export type Travel = 'left' | 'right';

/** The travel from tab index `previous` to `next`; null when either is unknown (< 0) or they are equal. */
export function travelOf(previous: number, next: number): Travel | null {
  if (previous < 0 || next < 0 || previous === next) return null;
  return next > previous ? 'right' : 'left';
}

const SLIDE_CLASSES = ['slide-left', 'slide-right'] as const;

/**
 * The tab body that slides (spec v256 §1 "Tab and segment switch"). Put it
 * on the element wrapping a tab's content -- never the strip. Its host is
 * the clipping container (`.sb-tab-slide`: overflow: clip, --slide-dx, in
 * styles/_motion.scss), so the page never scrolls sideways mid-slide.
 *
 * When the active key moves along `slideOrder` it sets `data-travel` and
 * restarts `slide-left`/`slide-right` on its element children once the new
 * content has rendered. The first key, a repeat and a key not in the order
 * slide nothing. Under OS reduced motion the CSS turns the animation off.
 */
@Directive({
  selector: '[sbTabSlide]',
  host: { class: 'sb-tab-slide', '[attr.data-travel]': 'travel()', '(animationend)': 'onAnimationEnd($event)' },
})
export class TabSlide {
  /** The active tab key. */
  readonly sbTabSlide = input.required<string>();
  /** Every tab key, in strip order: the travel is read from it. */
  readonly slideOrder = input.required<readonly string[]>();

  protected readonly travel = signal<Travel | null>(null);
  private readonly slides = signal(0);
  private readonly host: HTMLElement = inject<ElementRef<HTMLElement>>(ElementRef).nativeElement;
  private previous: string | null = null;

  constructor() {
    effect(() => {
      const key = this.sbTabSlide();
      const order = this.slideOrder();
      untracked(() => this.step(key, order));
    });
    afterRenderEffect(() => {
      if (this.slides() > 0) untracked(() => this.restart());
    });
  }

  private step(key: string, order: readonly string[]): void {
    const previous = this.previous;
    this.previous = key;
    if (previous === null) return;
    const travel = travelOf(order.indexOf(previous), order.indexOf(key));
    if (travel === null) return;
    this.travel.set(travel);
    this.slides.update((count) => count + 1);
  }

  private restart(): void {
    const travel = this.travel();
    if (travel === null) return;
    const children = Array.from(this.host.children);
    children.forEach((child) => child.classList.remove(...SLIDE_CLASSES));
    void this.host.offsetWidth; // one reflow, so re-adding the class restarts a running slide
    children.forEach((child) => child.classList.add(`slide-${travel}`));
  }

  protected onAnimationEnd(event: AnimationEvent): void {
    const target = event.target as Element | null;
    if (target?.parentElement !== this.host || !event.animationName.startsWith('sb-slide-from-')) return;
    target.classList.remove(...SLIDE_CLASSES);
  }
}
