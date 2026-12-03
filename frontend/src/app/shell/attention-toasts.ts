import { DestroyRef, Injectable, inject } from '@angular/core';

import { AttentionCue, AttentionKind } from '../ui/attention/attention';
import { AttentionService } from '../ui/attention/attention.service';
import { AttentionToastKind, ToastService } from './toast.service';

/**
 * Spec v254 §4, Handoff 1: which attention events raise a toast. near and
 * stale describe a state, not an event, so they glow (v253) but never toast.
 */
export const ATTENTION_TOAST_KIND: Readonly<Record<AttentionKind, AttentionToastKind | null>> = {
  new: 'alert',
  filled: 'fill',
  tp1: 'target',
  tp2: 'target',
  stop: 'stop',
  gap: 'gap',
  expired: 'expired',
  near: null,
  stale: null,
};

/**
 * Raises a toast for each attention event v253 announces. The dedupe is
 * AttentionService.announce()'s own (once per cue per page load), and the
 * toast stays silent: v253's live region has already spoken the event.
 */
@Injectable({ providedIn: 'root' })
export class AttentionToasts {
  private readonly attention = inject(AttentionService);
  private readonly toasts = inject(ToastService);
  private readonly destroyRef = inject(DestroyRef);
  private started = false;

  /** Called once by the shell; later calls do nothing. */
  start(): void {
    if (this.started) return;
    this.started = true;
    const off = this.attention.onEvent((cue) => this.raise(cue));
    this.destroyRef.onDestroy(off);
  }

  private raise(cue: AttentionCue): void {
    const kind = ATTENTION_TOAST_KIND[cue.kind];
    if (kind === null) return;
    this.toasts.show(cue.announce ?? cue.chip, kind, undefined, { kind: 'trade', id: cue.id });
  }
}
