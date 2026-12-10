/**
 * v255 §1.4 -- the touch crosshair. Long-press shows it, drag moves it,
 * release pins it until the next tap anywhere. A finger that moves before
 * the timer is a scroll, so the press is dropped and the page scrolls. The
 * mouse is left to the chart's own crosshair.
 */
export const LONG_PRESS_MS = 450;
export const MOVE_TOLERANCE_PX = 8;

export interface CrosshairTarget {
  show(x: number): void;
  move(x: number): void;
  clear(): void;
}

type State = 'idle' | 'pressing' | 'active' | 'pinned';

export class TouchCrosshair {
  private state: State = 'idle';
  private timer: ReturnType<typeof setTimeout> | null = null;
  private startX = 0;
  private startY = 0;
  private readonly onDown = (e: Event) => this.down(e as PointerEvent);
  private readonly onMove = (e: Event) => this.moveTo(e as PointerEvent);
  private readonly onUp = () => this.up();
  private readonly onOutside = (e: Event) => {
    if (this.state === 'pinned' && !this.el.contains(e.target as Node)) this.reset();
  };

  constructor(private readonly el: HTMLElement, private readonly target: CrosshairTarget) {
    el.addEventListener('pointerdown', this.onDown);
    el.addEventListener('pointermove', this.onMove);
    el.addEventListener('pointerup', this.onUp);
    el.addEventListener('pointercancel', this.onUp);
    el.ownerDocument.addEventListener('pointerdown', this.onOutside, true);
  }

  destroy(): void {
    this.cancelTimer();
    this.el.removeEventListener('pointerdown', this.onDown);
    this.el.removeEventListener('pointermove', this.onMove);
    this.el.removeEventListener('pointerup', this.onUp);
    this.el.removeEventListener('pointercancel', this.onUp);
    this.el.ownerDocument.removeEventListener('pointerdown', this.onOutside, true);
  }

  private x(e: PointerEvent): number {
    return e.clientX - this.el.getBoundingClientRect().left;
  }

  private down(e: PointerEvent): void {
    if (e.pointerType === 'mouse') return;
    // A second finger (pinch) must not orphan the first timer or strand a shown crosshair.
    if (this.state === 'pinned' || this.state === 'active') this.reset();
    else this.cancelTimer();
    this.state = 'pressing';
    this.startX = e.clientX;
    this.startY = e.clientY;
    const x = this.x(e);
    this.timer = setTimeout(() => {
      this.timer = null;
      this.state = 'active';
      this.target.show(x);
    }, LONG_PRESS_MS);
  }

  private moveTo(e: PointerEvent): void {
    if (this.state === 'pressing') {
      if (Math.hypot(e.clientX - this.startX, e.clientY - this.startY) > MOVE_TOLERANCE_PX) {
        this.cancelTimer();
        this.state = 'idle';
      }
      return;
    }
    if (this.state !== 'active') return;
    e.preventDefault();
    this.target.move(this.x(e));
  }

  private up(): void {
    if (this.state === 'active') {
      this.state = 'pinned';
      return;
    }
    this.cancelTimer();
    if (this.state === 'pressing') this.state = 'idle';
  }

  private reset(): void {
    this.cancelTimer();
    this.state = 'idle';
    this.target.clear();
  }

  private cancelTimer(): void {
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = null;
  }
}
