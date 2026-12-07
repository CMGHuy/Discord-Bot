import { ChangeDetectionStrategy, Component, ElementRef, inject, input, model } from '@angular/core';

/** The list's share of the split, in percent (§1.2); re-exported by split-host.ts. */
export const SPLIT_DEFAULT = 60;
export const SPLIT_MIN = 40;
export const SPLIT_MAX = 70;
export const SPLIT_STEP = 5;

export function clampSplit(value: number): number {
  return Math.min(SPLIT_MAX, Math.max(SPLIT_MIN, Math.round(value)));
}

const storageKey = (pageKey: string) => `sb.split.${pageKey}`;

/** A page's remembered list share; 60 when absent, junk or storage is unavailable. */
export function readSplit(pageKey: string): number {
  try {
    const raw = localStorage.getItem(storageKey(pageKey));
    const value = raw === null ? Number.NaN : Number(raw);
    return Number.isFinite(value) ? clampSplit(value) : SPLIT_DEFAULT;
  } catch {
    return SPLIT_DEFAULT;
  }
}

export function writeSplit(pageKey: string, value: number): void {
  try {
    localStorage.setItem(storageKey(pageKey), String(clampSplit(value)));
  } catch {
    // Private mode or a full quota: the split is simply not remembered.
  }
}

const KEY_STEPS: Readonly<Record<string, (value: number, min: number) => number>> = {
  ArrowLeft: (value) => value - SPLIT_STEP,
  ArrowRight: (value) => value + SPLIT_STEP,
  Home: (_value, min) => min,
  End: () => SPLIT_MAX,
};

/** The split view's divider (spec v254 §1.2): a separator valued in the list's
 *  percent; ←/→ 5%, Home/End to the limits, a drag follows the pointer. */
@Component({
  selector: 'sb-split-divider',
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './split-divider.component.scss',
  host: {
    role: 'separator',
    tabindex: '0',
    'aria-orientation': 'vertical',
    '[attr.aria-valuenow]': 'value()',
    '[attr.aria-valuemin]': 'min()',
    '[attr.aria-valuemax]': 'max',
    '[attr.aria-label]': 'label()',
    '(keydown)': 'onKeydown($event)',
    '(pointerdown)': 'onPointerDown($event)',
    '(pointermove)': 'onPointerMove($event)',
    '(pointerup)': 'dragging = false',
    '(pointercancel)': 'dragging = false',
  },
  template: '',
})
export class SplitDivider {
  readonly value = model<number>(SPLIT_DEFAULT);
  readonly label = input('Resize list and detail');
  readonly min = input(SPLIT_MIN);
  protected readonly max = SPLIT_MAX;
  protected dragging = false;
  private readonly el = inject<ElementRef<HTMLElement>>(ElementRef).nativeElement;

  protected onKeydown(event: KeyboardEvent): void {
    const step = KEY_STEPS[event.key];
    if (!step) return;
    event.preventDefault();
    this.set(step(this.value(), this.min()));
  }

  protected onPointerDown(event: PointerEvent): void {
    if (event.button !== 0) return;
    this.dragging = true;
    this.el.setPointerCapture?.(event.pointerId);
    event.preventDefault();
  }

  protected onPointerMove(event: PointerEvent): void {
    const box = this.el.parentElement?.getBoundingClientRect();
    if (!this.dragging || !box || box.width <= 0) return;
    this.set(((event.clientX - box.left) / box.width) * 100);
  }

  private set(value: number): void {
    const next = Math.max(this.min(), clampSplit(value));
    if (next !== this.value()) this.value.set(next);
  }
}
