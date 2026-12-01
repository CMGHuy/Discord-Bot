import { ChangeDetectionStrategy, Component, inject } from '@angular/core';

import { ToastService } from './toast.service';

@Component({
  selector: 'sb-toast-host',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="host" role="status" aria-live="polite">
      @for (toast of toasts.toasts(); track toast.id) {
        <!-- v168 §3a: pops in, fades out before leaving the DOM. The classes
             are global (styles/_motion.scss); under Motion Off or pending they
             are animation: none, so Angular removes the toast at once. -->
        <button class="toast elev-overlay" [class]="toast.kind" animate.enter="sb-pop-in"
                animate.leave="sb-fade-out" (click)="toasts.dismiss(toast.id)">
          {{ toast.message }}
        </button>
      }
    </div>
  `,
  styles: `
    .host {
      position: fixed;
      right: var(--space-20);
      bottom: var(--space-20);
      display: flex;
      flex-direction: column;
      gap: var(--space-8);
      z-index: 10;
    }
    .toast {
      padding: var(--space-8) var(--space-14);
      max-width: min(360px, calc(100vw - 2 * var(--space-20)));
      /* Depth (surface, border and shadow) comes from .elev-overlay; only
         the left edge's width is this component's own, since that edge is
         also the valence stripe the .warn/.error/.info rules colour below. */
      border-left-width: 2px;
      color: var(--text);
      font: inherit;
      font-size: var(--text-table);
      text-align: left;
      cursor: pointer;
    }
    /* v195 Phase 2: a toast is a real button, so it shows the focus ring. */
    .toast:focus-visible { outline: 1px solid var(--accent); outline-offset: 2px; }
    .warn { border-left-color: var(--warn); }
    .error { border-left-color: var(--neg); }
    .info { border-left-color: var(--border-strong); }
  `,
})
export class ToastHost {
  protected readonly toasts = inject(ToastService);
}
