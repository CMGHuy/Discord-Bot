import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { Router } from '@angular/router';

import { Icon, IconName } from '../ui/icon';
import { OverlayStateService } from '../ui/overlay-state';
import { Toast, ToastKind, ToastService, ToastTarget, isAttentionKind } from './toast.service';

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

@Component({
  selector: 'sb-toast-host',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Icon],
  template: `
    <div class="host" [class.dragging]="overlay.sheetDragging()" [class.expanded]="toasts.expanded()">
      @for (toast of toasts.visible(); track toast.id) {
        @let meta = META[toast.kind];
        <!-- v168 §3a: pops in, fades out before leaving the DOM. The classes
             are global (styles/_motion.scss); under Motion Off or pending they
             are animation: none, so Angular removes the toast at once. -->
        <div class="toast elev-overlay" [class]="toast.kind" [attr.role]="roleOf(toast.kind)"
             animate.enter="sb-pop-in" animate.leave="sb-fade-out">
          <button type="button" class="toast-body" (click)="open(toast)">
            <sb-icon [name]="meta.icon" [title]="meta.label" />
            <span class="toast-label">{{ meta.label }}</span>
            <span class="toast-message">{{ toast.message }}</span>
          </button>
          <button type="button" class="toast-dismiss" aria-label="Dismiss" (click)="dismiss(toast.id)">
            <sb-icon name="close" title="Dismiss" />
          </button>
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
    this.toasts.dismiss(id);
  }
}
