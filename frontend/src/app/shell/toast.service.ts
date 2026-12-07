import { Injectable, computed, signal } from '@angular/core';

export type AttentionToastKind = 'alert' | 'fill' | 'target' | 'stop' | 'gap' | 'expired';
export type ToastKind = 'info' | 'warn' | 'error' | AttentionToastKind;

export interface ToastTarget {
  kind: 'trade';
  id: string;
}

export interface Toast {
  id: number;
  kind: ToastKind;
  message: string;
  target: ToastTarget | null;
  /** How long it counts down for; `null` stays until dismissed. */
  ms: number | null;
  paused: boolean;
}

/** Default time on screen per kind (spec v254 §4); `null` persists. */
export const TOAST_MS: Readonly<Record<ToastKind, number | null>> = {
  info: 8000, warn: 8000, error: null,
  alert: 12000, fill: 12000, expired: 12000,
  target: 15000, stop: 15000, gap: 15000,
};
export const TOAST_VISIBLE = 4;
export const TOAST_TOUCH_RESUME_MS = 2000;

const ATTENTION_KINDS: ReadonlySet<ToastKind> = new Set<ToastKind>([
  'alert', 'fill', 'target', 'stop', 'gap', 'expired',
]);

export function isAttentionKind(kind: ToastKind): kind is AttentionToastKind {
  return ATTENTION_KINDS.has(kind);
}

interface Clock {
  timer?: ReturnType<typeof setTimeout>;
  resumeTimer?: ReturnType<typeof setTimeout>;
  remaining: number;
  startedAt: number;
}

/**
 * Transient feedback for commands: "Scan triggered", "Could not close trade".
 *
 * Root-level and shell-rendered so a toast raised by a workspace survives
 * navigating away from it -- a confirmation that disappears because the user
 * moved on is a confirmation they never got.
 */
@Injectable({ providedIn: 'root' })
export class ToastService {
  private next = 1;
  private readonly items = signal<Toast[]>([]);
  private readonly clocks = new Map<number, Clock>();
  private readonly newestFirst = computed(() => [...this.items()].reverse());

  /** Arrival order, every toast (kept from v195: callers read .at(-1)). */
  readonly toasts = this.items.asReadonly();
  /** `+N more` opens the whole stack; collapses on its own at TOAST_VISIBLE. */
  readonly expanded = signal(false);
  readonly visible = computed(() =>
    this.expanded() ? this.newestFirst() : this.newestFirst().slice(0, TOAST_VISIBLE));
  readonly hiddenCount = computed(() => this.items().length - this.visible().length);

  show(message: string, kind: ToastKind = 'info', ms?: number, target?: ToastTarget): number {
    const id = this.next++;
    // Errors stay until dismissed. An error that vanishes on its own is one
    // the user can neither read twice nor act on, and the actions here move
    // money-shaped state.
    const duration = kind === 'error' ? null : (ms ?? TOAST_MS[kind]);
    this.items.update((list) => [
      ...list, { id, kind, message, target: target ?? null, ms: duration, paused: false },
    ]);
    if (duration !== null) this.run(id, duration);
    return id;
  }

  dismiss(id: number): void {
    this.stop(this.clocks.get(id));
    this.clocks.delete(id);
    this.items.update((list) => list.filter((t) => t.id !== id));
    if (this.items().length <= TOAST_VISIBLE) this.expanded.set(false);
  }

  /** Holds the countdown, keeping the time left. A no-op without a clock. */
  pause(id: number): void {
    const clock = this.clocks.get(id);
    if (!clock) return;
    clock.remaining = this.left(clock);
    this.stop(clock);
    this.setPaused(id, true);
  }

  /** Restarts a paused toast with the time left, now or after `delayMs`. */
  resume(id: number, delayMs = 0): void {
    const clock = this.clocks.get(id);
    // A clock with no running timer is a paused one.
    if (!clock || clock.timer !== undefined) return;
    this.stop(clock);
    if (delayMs > 0) {
      clock.resumeTimer = setTimeout(() => this.resume(id), delayMs);
      return;
    }
    this.run(id, clock.remaining);
    this.setPaused(id, false);
  }

  /** Time left on a toast's clock; `null` when it has none. */
  remaining(id: number): number | null {
    const clock = this.clocks.get(id);
    return clock ? this.left(clock) : null;
  }

  private left(clock: Clock): number {
    if (clock.timer === undefined) return clock.remaining;
    return Math.max(0, clock.remaining - (Date.now() - clock.startedAt));
  }

  private run(id: number, ms: number): void {
    this.clocks.set(id, {
      remaining: ms,
      startedAt: Date.now(),
      timer: setTimeout(() => this.dismiss(id), ms),
    });
  }

  private stop(clock: Clock | undefined): void {
    if (!clock) return;
    clearTimeout(clock.timer);
    clearTimeout(clock.resumeTimer);
    clock.timer = undefined;
    clock.resumeTimer = undefined;
  }

  private setPaused(id: number, paused: boolean): void {
    this.items.update((list) => list.map((t) => (t.id === id ? { ...t, paused } : t)));
  }
}
