import { NgTemplateOutlet } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  DOCUMENT,
  DestroyRef,
  ElementRef,
  TemplateRef,
  contentChild,
  effect,
  inject,
  input,
  model,
  untracked,
  viewChild,
} from '@angular/core';

import { ViewportService } from '../breakpoints';

/** The key this component adds to the history entry it pushes. */
export const FULLSCREEN_STATE_KEY = 'sbChartFullscreen';

function isOurs(state: unknown): boolean {
  return typeof state === 'object' && state !== null
    && (state as Record<string, unknown>)[FULLSCREEN_STATE_KEY] === true;
}

/**
 * v255 §4, Handoff 12 -- a chart at full size, above everything.
 *
 * A modal `<dialog>`: `showModal()` puts it in the top layer, so it stacks
 * above v254's detail `<dialog>` with no z-index, and the browser owns focus,
 * Esc and the inert background. Content is the `<ng-template>` child, stamped
 * only while open: plain `<ng-content>` is created eagerly, which would build
 * a zero-sized second chart at page load.
 *
 * Back: opening pushes one same-URL history entry; `popstate` closes the
 * dialog. ✕ and Esc close and step back over that entry only while it is
 * still on top (not popped, nothing pushed above it -- `history.length`
 * unchanged; the router's same-URL refresh may `replaceState` it, which drops
 * our key but leaves the entry ours). Destroy never steps back: a route
 * change would be undone.
 */
@Component({
  selector: 'sb-chart-fullscreen',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [NgTemplateOutlet],
  template: `
    <dialog #dialog class="sheet elev-overlay" [class.sb-sheet-in]="phone()" [class.sb-pop-in]="!phone()"
            [attr.aria-label]="label()" (cancel)="onCancel($event)" (close)="onClosed()">
      <div class="head">
        <h2 class="title">{{ label() }}</h2>
        <button type="button" class="close" aria-label="Close fullscreen" (click)="dismiss()">✕</button>
      </div>
      <div class="body">
        @if (open() && content(); as tpl) { <ng-container [ngTemplateOutlet]="tpl" /> }
      </div>
    </dialog>
  `,
  styleUrl: './chart-fullscreen.component.scss',
})
export class ChartFullscreen {
  readonly open = model(false);
  readonly label = input.required<string>();

  protected readonly content = contentChild(TemplateRef);
  protected readonly phone = inject(ViewportService).isPhone;
  private readonly dialog = viewChild<ElementRef<HTMLDialogElement>>('dialog');
  private readonly win = inject(DOCUMENT).defaultView;
  /** `history.length` right after our push; null when no entry of ours is on the stack. */
  private pushedAt: number | null = null;

  private readonly onPop = (event: PopStateEvent): void => {
    if (this.pushedAt === null || isOurs(event.state)) return;
    this.pushedAt = null; // the browser already took our entry off
    this.open.set(false);
  };

  constructor() {
    effect(() => {
      const open = this.open();
      const element = this.dialog()?.nativeElement;
      if (element) untracked(() => this.sync(element, open));
    });
    this.win?.addEventListener('popstate', this.onPop);
    inject(DestroyRef).onDestroy(() => {
      this.win?.removeEventListener('popstate', this.onPop);
      this.pushedAt = null;
    });
  }

  protected dismiss(): void {
    this.open.set(false);
  }

  /** Esc: prevented and routed through the same close as ✕. */
  protected onCancel(event: Event): void {
    event.preventDefault();
    this.dismiss();
  }

  /** The browser closed the dialog itself (a repeated Esc it would not let us cancel). */
  protected onClosed(): void {
    if (!this.open()) return;
    this.open.set(false);
    this.popOwn();
  }

  private sync(element: HTMLDialogElement, open: boolean): void {
    if (open && !element.open) {
      element.showModal();
      this.push();
    } else if (!open && element.open) {
      element.close();
      this.popOwn();
    }
  }

  private push(): void {
    const history = this.win?.history;
    if (!history) return;
    const state = typeof history.state === 'object' && history.state !== null ? history.state : {};
    history.pushState({ ...state, [FULLSCREEN_STATE_KEY]: true }, '');
    this.pushedAt = history.length;
  }

  private popOwn(): void {
    const history = this.win?.history;
    const onTop = this.pushedAt !== null && history?.length === this.pushedAt;
    this.pushedAt = null;
    if (onTop) history?.back();
  }
}
