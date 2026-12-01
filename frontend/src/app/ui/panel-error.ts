import { ChangeDetectionStrategy, Component, input, output } from '@angular/core';

/** A failed fetch is not an empty chart (v94 H4); this replaces only panel body.
 *
 * v195 Phase 2: the one error style, shared declaration for declaration with
 * sb-async's error branch (async.spec.ts): a 2px --neg stripe on the neg
 * tint, the message in body text, Retry as a quiet bordered control. No
 * dashed box -- the panel around it is the frame. */
@Component({
  selector: 'sb-panel-error', changeDetection: ChangeDetectionStrategy.OnPush, host: { role: 'alert' },
  template: `<div class="error"><span class="text">Could not load@if (message()) { <span class="why"> · {{ message() }}</span> }</span><button type="button" class="retry" (click)="retry.emit()">Retry</button></div>`,
  styleUrl: './panel-error.component.scss',
})
export class PanelError {
  readonly message = input<string | null>(null);
  readonly retry = output<void>();
}
