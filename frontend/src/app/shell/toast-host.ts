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
  styleUrl: './toast-host.component.scss',
})
export class ToastHost {
  protected readonly toasts = inject(ToastService);
}
