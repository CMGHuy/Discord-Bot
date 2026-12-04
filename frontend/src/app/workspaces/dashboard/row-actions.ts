import {
  ChangeDetectionStrategy, Component, ElementRef, computed, inject, input, linkedSignal, output, signal,
} from '@angular/core';
import { Router } from '@angular/router';

import { ApiClient } from '../../api/api-client';
import { TradeRow } from '../../api/models';
import { Button } from '../../ui/button';
import { ConfirmDialog } from '../../ui/confirm-dialog';
import { Icon } from '../../ui/icon';
import { IfAdminDirective } from '../../auth/if-admin.directive';
import { ACTION_LABELS, ACTION_TITLES, TradeActionKind, actionConsequence, runTradeAction } from '../trades/trade-actions';

const CLOSEABLE = new Set(['ACTIVE', 'PARTIAL']);

/** A chosen command, with the trade as it was when the menu item was picked. */
interface PendingAction {
  kind: Exclude<TradeActionKind, 'delete'>;
  row: TradeRow;
}

/**
 * Per-row actions — v85 D13.
 *
 * Each item's precondition mirrors its endpoint's, so the menu cannot offer a
 * command the server will refuse: close is ACTIVE/PARTIAL only, cancel is
 * PENDING only. Delete is absent entirely — `delete_trade` rejects plan-backed
 * rows with a 422, and every row on this page is plan-backed.
 * v207: renders nothing for a viewer, so every mount site is gated by default.
 * v254: close and cancel take a hold-to-confirm dialog (partner, 2026-12-04),
 * bound to the trade chosen; a row that moves on drops it unsent.
 */
@Component({
  selector: 'sb-row-actions',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Button, ConfirmDialog, Icon, IfAdminDirective],
  host: {
    '(document:click)': 'onDocumentClick($event)',
    '(document:keydown.escape)': 'close()',
    '(keydown.escape)': 'onEscape($event)',
  },
  template: `
    <ng-container *sbIfAdmin>
    <button sb-button variant="icon" type="button" class="trigger"
            [attr.aria-expanded]="open()" aria-haspopup="menu"
            aria-label="Row actions" (click)="toggle($event)">
      <sb-icon name="more" />
    </button>

    @if (open()) {
      <div class="menu elev-overlay" role="menu" [class.up]="placement() === 'up'">
        @if (canClose()) {
          <button sb-button variant="ghost" role="menuitem" type="button"
                  (click)="run('close')">Close position</button>
        }
        @if (canCancel()) {
          <button sb-button variant="ghost" role="menuitem" type="button"
                  (click)="run('cancel')">Cancel plan</button>
        }
        <button sb-button variant="ghost" role="menuitem" type="button"
                (click)="run('note')">Add note</button>
      </div>
    }

    <!-- The dialog sits inside whatever holds the menu (a clickable table row,
         a drawer, a split pane): nothing done in it may reach them. -->
    @if (pending(); as action) {
      <!-- eslint-disable-next-line @angular-eslint/template/interactive-supports-focus -- a barrier, not a control -->
      <span class="confirm-slot" (click)="$event.stopPropagation()" (keydown)="$event.stopPropagation()"
            (touchstart)="$event.stopPropagation()" (touchmove)="$event.stopPropagation()"
            (touchend)="$event.stopPropagation()">
        <sb-confirm-dialog
          [open]="true"
          [title]="titles[action.kind]"
          [requireHold]="true"
          [consequence]="consequenceOf(action)"
          [confirmLabel]="labels[action.kind]"
          (confirmed)="runPending()"
          (cancelled)="pending.set(null)"
        />
      </span>
    }
    </ng-container>
  `,
  styleUrl: './row-actions.component.scss',
})
export class RowActions {
  private readonly api = inject(ApiClient);
  private readonly router = inject(Router);
  private readonly host: ElementRef<HTMLElement> = inject(ElementRef);

  readonly row = input.required<TradeRow>();
  readonly done = output<void>();
  readonly placement = input<'down' | 'up'>('down');

  protected readonly open = signal(false);
  protected readonly canClose = computed(() =>
    CLOSEABLE.has((this.row().status ?? '').toUpperCase()));
  protected readonly canCancel = computed(() =>
    (this.row().status ?? '').toUpperCase() === 'PENDING');

  protected readonly titles = ACTION_TITLES;
  protected readonly labels = ACTION_LABELS;
  /** The trade and what it still allows: any change drops a pending confirm. */
  private readonly target = computed(() => `${this.row().id}|${this.canClose()}|${this.canCancel()}`);
  protected readonly pending = linkedSignal<string, PendingAction | null>({
    source: this.target,
    computation: () => null,
  });

  protected consequenceOf(action: PendingAction): string {
    return actionConsequence(action.kind, action.row);
  }

  protected toggle(event: MouseEvent): void {
    event.stopPropagation();
    this.open.update((v) => !v);
  }

  protected close(): void {
    if (!this.open()) return;
    this.open.set(false);
    this.host.nativeElement.querySelector<HTMLElement>('.trigger')?.focus();
  }

  /** An open menu spends Escape itself: the pane or drawer around it stays
   *  (split-host ignores a prevented key; a dialog does not cancel on one). */
  protected onEscape(event: Event): void {
    if (!this.open()) return;
    event.preventDefault();
    this.close();
  }

  protected onDocumentClick(event: MouseEvent): void {
    if (this.open() && !this.host.nativeElement.contains(event.target as Node)) this.close();
  }

  protected run(action: PendingAction['kind'] | 'note'): void {
    const row = this.row();
    this.close();
    if (action === 'note') {
      // The note editor already exists on Trade detail (a plain always-shown
      // textarea, no separate "open editor" state) -- this navigates there
      // rather than growing a second editor with its own save path.
      void this.router.navigate(['/trades', row.id]);
      return;
    }
    this.pending.set({ kind: action, row });
  }

  /** `pending` is read here, so a row that changed since the last render has
   *  already dropped it. */
  protected runPending(): void {
    const action = this.pending();
    if (!action) return;
    this.pending.set(null);
    runTradeAction(this.api, action.kind, action.row.id)
      .subscribe({ next: () => this.done.emit(), error: () => this.done.emit() });
  }
}
