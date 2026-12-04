import { NgTemplateOutlet } from '@angular/common';
import {
  ChangeDetectionStrategy, Component, DestroyRef, Directive, ElementRef, TemplateRef,
  afterRenderEffect, computed, contentChild, effect, inject, input, output, signal, untracked, viewChild,
} from '@angular/core';

import { Viewport, ViewportService } from './breakpoints';
import { Button } from './button';
import { Icon } from './icon';
import { Drawer, leaveDisabledStep } from './layout';
import { SelectionModel } from './selection';
import { SplitLayoutService } from './split-layout.service';

export type SplitMode = 'drawer' | 'split';
/** The list never narrows below this in split view (spec v254 §1.2). */
export const LIST_MIN_PX = 720;
/** The list's share of the split, in percent (§1.2). */
export const SPLIT_DEFAULT = 60;
/** The live column's folded strip (V254-14). */
export const FOLDED_LIVE_PX = 56;
export const LIVE_COLUMN_SELECTOR = 'aside.live-column';

export function listFits(hostWidth: number, listPct: number): boolean {
  return (hostWidth * listPct) / 100 >= LIST_MIN_PX;
}

/** Split from 1440 when the list keeps its floor; the drawer otherwise (index Handoff 11). */
export function splitMode(viewport: Viewport, hostWidth: number, listPct: number): SplitMode {
  return (viewport === 'lg' || viewport === 'xl') && listFits(hostWidth, listPct) ? 'split' : 'drawer';
}

/** Width the host gains when the live column folds to its strip; measured
 *  alongside the host, so it reads 0 once the fold has happened. */
export function liveFoldGain(doc: Document): number {
  const column = doc.querySelector(LIVE_COLUMN_SELECTOR);
  return column ? column.getBoundingClientRect().width - FOLDED_LIVE_PX : 0;
}

export interface SplitContext { $implicit: string }

/** `<ng-template sbSplitDetail let-id>`: the detail body for the selected id. */
@Directive({ selector: 'ng-template[sbSplitDetail]' })
export class SplitDetail {
  readonly template = inject<TemplateRef<SplitContext>>(TemplateRef);
  static ngTemplateContextGuard(_dir: SplitDetail, ctx: unknown): ctx is SplitContext { return true; }
}

/** `<ng-template sbSplitHeader let-id>`: extra header content beside the heading. */
@Directive({ selector: 'ng-template[sbSplitHeader]' })
export class SplitHeader {
  readonly template = inject<TemplateRef<SplitContext>>(TemplateRef);
  static ngTemplateContextGuard(_dir: SplitHeader, ctx: unknown): ctx is SplitContext { return true; }
}

let nextHeadingId = 0;

/** A list and its detail (spec v254 §1.1): `sb-drawer` below 1440 or under
 *  the 720px floor, a non-modal pane beside the list above. The detail comes
 *  as templates: `ng-content` cannot be re-projected (index Handoff 10). */
@Component({
  selector: 'sb-split-host',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Button, Drawer, Icon, NgTemplateOutlet],
  styleUrl: './split-host.component.scss',
  host: {
    '[class.split]': "mode() === 'split'",
    '[class.open]': 'selection().selected() !== null',
    '[style.--split-list]': 'listPct()',
  },
  template: `
    <div class="list"><ng-content select="[split-list]" /></div>
    @if (mode() === 'split') {
      @if (selection().selected(); as id) {
        <section #pane class="pane" role="region" [attr.aria-labelledby]="headingId">
          <header>
            <h2 [id]="headingId">{{ heading() }}</h2>
            @if (header(); as h) {
              <span class="pane-header"><ng-container [ngTemplateOutlet]="h.template" [ngTemplateOutletContext]="{ $implicit: id }" /></span>
            }
            <span class="stepper">
              <button type="button" class="step step-prev" aria-label="Previous" [disabled]="!selection().hasPrev()" (click)="selection().prev()"><sb-icon name="collapse" title="" /></button>
              <button type="button" class="step step-next" aria-label="Next" [disabled]="!selection().hasNext()" (click)="selection().next()"><sb-icon name="expand" title="" /></button>
            </span>
            <button type="button" class="close" aria-label="Close" (click)="close()"><sb-icon name="close" title="" /></button>
          </header>
          <div class="pane-body"><ng-container [ngTemplateOutlet]="body" [ngTemplateOutletContext]="{ $implicit: id }" /></div>
        </section>
      }
    } @else {
      <sb-drawer [class]="drawerClass()" [open]="selection().selected() !== null" [heading]="heading()"
                 [stepper]="selection().stepper()" (prev)="selection().prev()" (next)="selection().next()" (closed)="onDrawerClosed()">
        @if (headerTemplate() && selection().selected(); as id) {
          <span drawer-header class="split-drawer-header"><ng-container [ngTemplateOutlet]="headerTemplate()" [ngTemplateOutletContext]="{ $implicit: id }" /></span>
        }
        @if (selection().selected(); as id) {
          <ng-container [ngTemplateOutlet]="body" [ngTemplateOutletContext]="{ $implicit: id }" />
        }
      </sb-drawer>
    }
    <ng-template #body let-id>
      @if (selection().vanished()) {
        <div class="vanished">
          <p>This item is no longer in the list</p>
          <button sb-button variant="ghost" type="button" class="vanished-close" (click)="close()">Close</button>
        </div>
      } @else {
        <ng-container [ngTemplateOutlet]="detail().template" [ngTemplateOutletContext]="{ $implicit: id }" />
      }
    </ng-template>
  `,
})
export class SplitHost {
  readonly selection = input.required<SelectionModel>();
  readonly heading = input('');
  /** Names this page's remembered divider position (V254-13). */
  readonly pageKey = input.required<string>();
  readonly drawerClass = input('');
  readonly closed = output<void>();

  protected readonly detail = contentChild.required(SplitDetail);
  protected readonly header = contentChild(SplitHeader);
  protected readonly headerTemplate = computed(() => this.header()?.template ?? null);
  protected readonly headingId = `sb-split-heading-${nextHeadingId++}`;
  private readonly pane = viewChild<ElementRef<HTMLElement>>('pane');
  /** The list's share in split view; V254-13 makes it adjustable. */
  protected readonly listPct = signal(SPLIT_DEFAULT);

  private readonly viewport = inject(ViewportService);
  private readonly layout = inject(SplitLayoutService);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly destroyRef = inject(DestroyRef);
  private readonly width = signal(typeof window === 'undefined' ? 0 : window.innerWidth);
  private readonly gain = signal(0);

  readonly mode = computed<SplitMode>(() => {
    const viewport = this.viewport.viewport();
    const width = this.width() + (viewport === 'lg' ? this.gain() : 0);
    return splitMode(viewport, width, this.listPct());
  });

  constructor() {
    this.observeWidth();
    effect(() => {
      const fold = this.mode() === 'split' && this.viewport.viewport() === 'lg' && this.selection().selected() !== null;
      untracked(() => (fold ? this.layout.claim(this) : this.layout.release(this)));
    });
    this.destroyRef.onDestroy(() => this.layout.release(this));
    // The drawer does this for its own ‹ ›; the pane's are drawn here.
    afterRenderEffect(() => {
      this.selection().stepper();
      const pane = this.pane()?.nativeElement;
      if (pane) untracked(() => leaveDisabledStep(pane));
    });
  }

  /** ✕, the vanished Close, or the drawer's own close: one path. */
  protected close(): void {
    this.selection().clear();
    this.layout.release(this);
    this.closed.emit();
  }

  /** The drawer closed itself (✕, Escape, backdrop, swipe); a page-made clear is not reported. */
  protected onDrawerClosed(): void {
    if (this.selection().selected() !== null) this.close();
  }

  private observeWidth(): void {
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver((entries) => {
      this.width.set(entries[0]?.contentRect.width ?? this.width());
      this.gain.set(liveFoldGain(document));
    });
    observer.observe(this.host.nativeElement);
    this.destroyRef.onDestroy(() => observer.disconnect());
  }
}
