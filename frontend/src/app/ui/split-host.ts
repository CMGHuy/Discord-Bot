import { NgTemplateOutlet } from '@angular/common';
import {
  ChangeDetectionStrategy, Component, DestroyRef, Directive, ElementRef, TemplateRef,
  afterRenderEffect, computed, contentChild, effect, inject, input, linkedSignal, output, signal, untracked, viewChild,
} from '@angular/core';

import { Viewport, ViewportService } from './breakpoints';
import { Button } from './button';
import { Icon } from './icon';
import { Drawer, leaveDisabledStep } from './layout';
import { SelectionModel } from './selection';
import { SPLIT_DEFAULT, SPLIT_MAX, SPLIT_MIN, SplitDivider, readSplit, writeSplit } from './split-divider';
import { SplitLayoutService } from './split-layout.service';

export type SplitMode = 'drawer' | 'split';
/** The list never narrows below this in split view (spec v254 §1.2). */
export const LIST_MIN_PX = 720;
export { SPLIT_DEFAULT } from './split-divider';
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

/** An Esc the pane must leave alone: a dialog's own, or the one an open hint
 *  spends closing (neither marks the event; the hint has not re-rendered yet). */
function isInnerEscape(target: EventTarget | null): boolean {
  if (!(target instanceof Element)) return false;
  if (target.closest('dialog')) return true;
  return !!target.closest('sb-hint')?.querySelector('[aria-expanded="true"]');
}

export interface SplitContext { $implicit: string }

/** `<ng-template sbSplitDetail let-id>`: the detail body for the selected id. */
@Directive({ selector: 'ng-template[sbSplitDetail]' })
export class SplitDetail {
  readonly template = inject<TemplateRef<SplitContext>>(TemplateRef);
  // eslint-disable-next-line @typescript-eslint/no-unused-vars -- the type predicate is the use
  static ngTemplateContextGuard(_dir: SplitDetail, ctx: unknown): ctx is SplitContext { return true; }
}

/** `<ng-template sbSplitHeader let-id>`: extra header content beside the heading. */
@Directive({ selector: 'ng-template[sbSplitHeader]' })
export class SplitHeader {
  readonly template = inject<TemplateRef<SplitContext>>(TemplateRef);
  // eslint-disable-next-line @typescript-eslint/no-unused-vars -- the type predicate is the use
  static ngTemplateContextGuard(_dir: SplitHeader, ctx: unknown): ctx is SplitContext { return true; }
}

let nextHeadingId = 0;

/** A list and its detail (spec v254 §1.1): `sb-drawer` below 1440 or under
 *  the 720px floor, a non-modal pane beside the list above. The detail comes
 *  as templates: `ng-content` cannot be re-projected (index Handoff 10). */
@Component({
  selector: 'sb-split-host',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Button, Drawer, Icon, NgTemplateOutlet, SplitDivider],
  styleUrl: './split-host.component.scss',
  host: {
    '[class.split]': "mode() === 'split'",
    '[class.open]': 'selection().selected() !== null',
    '[style.--split-list]': 'share()',
    '(keydown.escape)': 'onEscape($event)',
  },
  template: `
    <div class="list"><ng-content select="[split-list]" /></div>
    @if (mode() === 'split') {
      @if (selection().selected(); as id) {
        @if (viewport.finePointer()) {
          <sb-split-divider [value]="share()" [min]="dividerMin()" (valueChange)="onSplit($event)" />
        }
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

  protected readonly viewport = inject(ViewportService);
  private readonly layout = inject(SplitLayoutService);
  private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
  private readonly destroyRef = inject(DestroyRef);
  private readonly width = signal(typeof window === 'undefined' ? 0 : window.innerWidth);
  private readonly gain = signal(0);

  /** The list's share: remembered per page on a fine pointer, fixed at 60 on touch (§1.2). */
  protected readonly listPct = linkedSignal(() =>
    this.viewport.finePointer() ? readSplit(this.pageKey()) : SPLIT_DEFAULT);
  private readonly totalWidth = computed(() => this.width() + (this.viewport.viewport() === 'lg' ? this.gain() : 0));
  /** The divider never takes the list under its 720px floor. */
  protected readonly dividerMin = computed(() =>
    Math.min(SPLIT_MAX, Math.max(SPLIT_MIN, Math.ceil((LIST_MIN_PX * 100) / Math.max(1, this.totalWidth())))));
  /** The share in use: a saved one under the default is lifted towards that floor, never past the
   *  default, and kept as saved. It follows the width, never the mode, so the two cannot chase each other. */
  protected readonly share = computed(() => {
    const saved = this.listPct();
    return saved >= SPLIT_DEFAULT ? saved : Math.max(saved, Math.min(this.dividerMin(), SPLIT_DEFAULT));
  });
  private opener: Element | null = null;

  readonly mode = computed<SplitMode>(() => splitMode(this.viewport.viewport(), this.totalWidth(), this.share()));

  constructor() {
    this.observeWidth();
    effect(() => {
      const fold = this.mode() === 'split' && this.viewport.viewport() === 'lg' && this.selection().selected() !== null;
      untracked(() => (fold ? this.layout.claim(this) : this.layout.release(this)));
    });
    effect(() => {
      const open = this.selection().selected() !== null;
      untracked(() => { this.opener = open ? (this.opener ?? document.activeElement) : null; });
    });
    this.destroyRef.onDestroy(() => this.layout.release(this));
    // The drawer does this for its own ‹ ›; the pane's are drawn here.
    afterRenderEffect(() => {
      this.selection().stepper();
      const pane = this.pane()?.nativeElement;
      if (pane) untracked(() => leaveDisabledStep(pane));
    });
  }

  /** ✕, Esc, the vanished Close, or the drawer's own close: one path. */
  protected close(): void {
    const opener = this.opener;
    const split = this.mode() === 'split';
    this.opener = null;
    this.selection().clear();
    this.layout.release(this);
    this.closed.emit();
    if (split && opener instanceof HTMLElement && opener.isConnected) opener.focus();
  }

  protected onSplit(value: number): void {
    this.listPct.set(value);
    writeSplit(this.pageKey(), value);
  }

  /** Split view only: the drawer's dialog owns Escape and its own focus return. */
  protected onEscape(event: Event): void {
    if (this.mode() !== 'split' || this.selection().selected() === null || event.defaultPrevented) return;
    if (isInnerEscape(event.target)) return;
    event.preventDefault();
    this.close();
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
