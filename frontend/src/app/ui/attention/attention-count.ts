import { ChangeDetectionStrategy, Component, computed, inject, input } from '@angular/core';

import { Button } from '../button';
import { AttentionService } from './attention.service';

/** Spec v253 §2.2: "2 new ↓" in a panel header while cues wait off screen; a tap scrolls to the first. */
@Component({
  selector: 'sb-attention-count',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Button],
  template: `
    @if (count() > 0) {
      <button sb-button variant="ghost" type="button" class="att-count sb-hit" [attr.aria-label]="label()" (click)="jump()">
        {{ count() }} new <span aria-hidden="true">↓</span>
      </button>
    }`,
  styleUrl: './attention-count.component.scss',
})
export class AttentionCount {
  readonly scope = input.required<Element>();
  private readonly attention = inject(AttentionService);
  protected readonly count = computed(() => this.attention.offscreenIn(this.scope()));
  protected readonly label = computed(() => `${this.count()} new ${this.count() === 1 ? 'event' : 'events'} off screen, jump to the first`);

  protected jump(): void {
    this.attention.jumpTo(this.scope());
  }
}
