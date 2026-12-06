/**
 * The one sliding indicator of a tab strip or segmented control, and the
 * side a tab body slides in from (spec v256 §1 "Tab and segment switch").
 *
 * The indicator is a 1px-wide absolutely positioned span with
 * `transform-origin: 0 0`, moved by `translateX(left) scaleX(width)`: one
 * compositor-only property, transitioned only while it carries `.ready`
 * (styles/_motion.scss), so it never slides in from the left edge on mount.
 * It is measured from the active element's offsetLeft/offsetWidth -- layout,
 * never index x width -- because phone segments flex and late fonts widen
 * tabs after the first paint.
 */

/** Where the reader moved: towards a later tab is 'right'. */
export type Travel = 'left' | 'right';

/** The active element's box inside the strip, in px. */
export interface IndicatorBox { left: number; width: number; }

/** The travel from tab index `previous` to `next`; null when either is unknown (< 0) or they are equal. */
export function travelOf(previous: number, next: number): Travel | null {
  if (previous < 0 || next < 0 || previous === next) return null;
  return next > previous ? 'right' : 'left';
}

/** The transform that lays the 1px indicator over `box`. */
export function indicatorTransform(box: IndicatorBox): string {
  return `translateX(${box.left}px) scaleX(${box.width})`;
}

/** The active element's box, or null when there is none or it has no width yet. */
export function measureIndicator(active: HTMLElement | null): IndicatorBox | null {
  if (!active) return null;
  const width = active.offsetWidth;
  return width > 0 ? { left: active.offsetLeft, width } : null;
}

/** Calls `onResize` when any target changes size; returns the disconnect. A no-op without ResizeObserver (jsdom) or targets. */
export function observeResize(targets: readonly Element[], onResize: () => void): () => void {
  if (typeof ResizeObserver === 'undefined' || targets.length === 0) return () => undefined;
  const observer = new ResizeObserver(() => onResize());
  targets.forEach((target) => observer.observe(target));
  return () => observer.disconnect();
}
