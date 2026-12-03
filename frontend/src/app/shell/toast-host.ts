import {
  ChangeDetectionStrategy, Component, DestroyRef, Directive, ElementRef,
  afterNextRender, effect, inject, input, untracked,
} from '@angular/core';
import { Router } from '@angular/router';

import { Icon, IconName } from '../ui/icon';
import { MotionService } from '../ui/motion/motion.service';
import { OverlayStateService } from '../ui/overlay-state';
import { TOAST_TOUCH_RESUME_MS, Toast, ToastKind, ToastService, ToastTarget, isAttentionKind } from './toast.service';

/** Spec v254 §4: a kind reads without colour (icon + label); `edge` is the CSS
 *  custom property its left edge takes in the component stylesheet. */
export const TOAST_META: Readonly<Record<ToastKind, { icon: IconName; label: string; edge: string }>> = {
  info: { icon: 'info', label: 'Info', edge: '--text-muted' },
  warn: { icon: 'risk', label: 'Warning', edge: '--warn' },
  error: { icon: 'system', label: 'Error', edge: '--neg' },
  alert: { icon: 'pending', label: 'New alert', edge: '--accent' },
  fill: { icon: 'opened', label: 'Filled', edge: '--pos' },
  target: { icon: 'partial', label: 'Target hit', edge: '--pos' },
  stop: { icon: 'closed', label: 'Stop hit', edge: '--neg' },
  gap: { icon: 'down', label: 'Gap', edge: '--neg' },
  expired: { icon: 'cancelled', label: 'Expired', edge: '--text-muted' },
};

/** A trade target is the dashboard's `?trade=` cold open. */
export function toastTargetLink(target: ToastTarget): { commands: unknown[]; queryParams: Record<string, string> } {
  return { commands: ['/dashboard'], queryParams: { trade: target.id } };
}

/** A rightward drag past this many pixels dismisses the toast. */
export const TOAST_SWIPE_PX = 80;

type HoldReason = 'hover' | 'focus' | 'touch';

interface Swipe {
  id: number;
  x: number;
  dx: number;
  el: HTMLElement;
}

/** The bar that runs down with a toast's clock. A Web Animation, not
 *  keyframes; without one (Motion Off, no Element.animate) it stays full. */
@Directive({ selector: '[sbToastCountdown]' })
export class ToastCountdown {
  readonly sbToastCountdown = input.required<number>();
  readonly toastId = input.required<number>();
  readonly paused = input(false);
  private animation: Animation | null = null;

  constructor() {
    const el = inject<ElementRef<HTMLElement>>(ElementRef).nativeElement;
    const motion = inject(MotionService);
    const toasts = inject(ToastService);
    afterNextRender(() => {
      if (!motion.animate() || typeof el.animate !== 'function') return;
      const total = this.sbToastCountdown();
      this.animation = el.animate(
        [{ transform: 'scaleX(1)' }, { transform: 'scaleX(0)' }],
        { duration: total, easing: 'linear', fill: 'forwards' },
      );
      // A toast back from `+N more` has already run part of its time.
      this.animation.currentTime = total - (toasts.remaining(this.toastId()) ?? total);
      if (this.paused()) this.animation.pause();
    });
    effect(() => {
      const paused = this.paused();
      if (paused) this.animation?.pause();
      else this.animation?.play();
    });
    inject(DestroyRef).onDestroy(() => this.animation?.cancel());
  }
}

@Component({
  selector: 'sb-toast-host',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icon, ToastCountdown],
  template: `
    <div class="host" [class.dragging]="overlay.sheetDragging()" [class.expanded]="toasts.expanded()">
      @for (toast of toasts.visible(); track toast.id) {
        @let meta = META[toast.kind];
        <!-- v168 §3a: pops in, fades out before leaving the DOM. The classes
             are global (styles/_motion.scss); under Motion Off or pending they
             are animation: none, so Angular removes the toast at once. -->
        <div class="toast elev-overlay" [class]="toast.kind" [attr.role]="roleOf(toast.kind)"
             animate.enter="sb-pop-in" animate.leave="sb-fade-out"
             (pointerenter)="onPointer($event, toast.id, true)" (pointerleave)="onPointer($event, toast.id, false)"
             (focusin)="hold(toast.id, 'focus')" (focusout)="onFocusOut($event, toast.id)"
             (touchstart)="onTouchStart($event, toast.id)" (touchmove)="onTouchMove($event)"
             (touchend)="onTouchEnd(toast.id)" (touchcancel)="onTouchEnd(toast.id)">
          <button type="button" class="toast-body" (click)="open(toast)">
            <sb-icon [name]="meta.icon" [title]="meta.label" />
            <span class="toast-label">{{ meta.label }}</span>
            <span class="toast-message">{{ toast.message }}</span>
          </button>
          <button type="button" class="toast-dismiss" aria-label="Dismiss" (click)="dismiss(toast.id)">
            <sb-icon name="close" title="Dismiss" />
          </button>
          @if (toast.ms !== null) {
            <span class="toast-countdown" aria-hidden="true" [sbToastCountdown]="toast.ms" [toastId]="toast.id" [paused]="toast.paused"></span>
          }
        </div>
      }
      @if (toasts.hiddenCount() > 0) {
        <button type="button" class="toast-more elev-overlay" (click)="toasts.expanded.set(true)">+{{ toasts.hiddenCount() }} more</button>
      }
    </div>
  `,
  styleUrl: './toast-host.component.scss',
})
export class ToastHost {
  protected readonly toasts = inject(ToastService);
  protected readonly overlay = inject(OverlayStateService);
  private readonly router = inject(Router);
  protected readonly META = TOAST_META;
  /** Why each toast's clock is held; it runs again once its set empties. */
  private readonly holds = new Map<number, Set<HoldReason>>();
  /** One finger, one toast at a time. */
  private swipe: Swipe | null = null;

  constructor() {
    effect(() => {
      const shown = new Set(this.toasts.visible().map((t) => t.id));
      untracked(() => this.releaseGone(shown));
    });
  }

  /** Attention kinds get no role: v253's live region has already spoken them. */
  protected roleOf(kind: ToastKind): 'alert' | 'status' | null {
    if (isAttentionKind(kind)) return null;
    return kind === 'error' ? 'alert' : 'status';
  }

  protected open(toast: Toast): void {
    this.dismiss(toast.id);
    if (!toast.target) return;
    const link = toastTargetLink(toast.target);
    void this.router.navigate(link.commands, { queryParams: link.queryParams });
  }

  protected dismiss(id: number): void {
    this.holds.delete(id);
    this.toasts.dismiss(id);
  }

  protected hold(id: number, reason: HoldReason): void {
    const reasons = this.holds.get(id) ?? new Set<HoldReason>();
    this.holds.set(id, reasons);
    if (reasons.size === 0) this.toasts.pause(id);
    reasons.add(reason);
  }

  private release(id: number, reason: HoldReason, delayMs = 0): void {
    const reasons = this.holds.get(id);
    if (!reasons?.delete(reason) || reasons.size > 0) return;
    this.holds.delete(id);
    this.toasts.resume(id, delayMs);
  }

  /** A toast pushed into `+N more` loses its element without a leave or
   *  focusout event, so its holds end here or it would stay paused. */
  private releaseGone(shown: ReadonlySet<number>): void {
    for (const id of [...this.holds.keys()]) {
      if (shown.has(id)) continue;
      this.holds.delete(id);
      this.toasts.resume(id);
    }
  }

  /** A touch also fires pointer events; the touch handlers own that path. */
  protected onPointer(event: PointerEvent, id: number, entering: boolean): void {
    if (event.pointerType === 'touch') return;
    if (entering) this.hold(id, 'hover');
    else this.release(id, 'hover');
  }

  protected onFocusOut(event: FocusEvent, id: number): void {
    const toast = event.currentTarget as HTMLElement;
    if (toast.contains(event.relatedTarget as Node | null)) return;
    this.release(id, 'focus');
  }

  protected onTouchStart(event: TouchEvent, id: number): void {
    this.hold(id, 'touch');
    this.swipe = { id, x: event.touches[0].clientX, dx: 0, el: event.currentTarget as HTMLElement };
  }

  protected onTouchMove(event: TouchEvent): void {
    const swipe = this.swipe;
    if (!swipe) return;
    swipe.dx = Math.max(0, event.touches[0].clientX - swipe.x);
    swipe.el.style.transform = swipe.dx ? `translateX(${swipe.dx}px)` : '';
  }

  /** Also `touchcancel`. */
  protected onTouchEnd(id: number): void {
    const swipe = this.swipe?.id === id ? this.swipe : null;
    if (swipe) this.swipe = null;
    if (swipe && swipe.dx > TOAST_SWIPE_PX) {
      this.dismiss(id);
      return;
    }
    if (swipe) swipe.el.style.transform = '';
    this.release(id, 'touch', TOAST_TOUCH_RESUME_MS);
  }
}
