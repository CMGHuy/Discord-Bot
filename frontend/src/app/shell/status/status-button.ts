import {
  ChangeDetectionStrategy, Component, ElementRef, Injector, afterNextRender, computed, effect, inject, input, output, signal,
  untracked, viewChild,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NavigationStart, Router } from '@angular/router';
import { filter } from 'rxjs';

import { isBackgroundRefresh } from '../../routing/route-loading.service';
import { ViewportService } from '../../ui/breakpoints';
import { Icon } from '../../ui/icon';
import { Drawer } from '../../ui/layout';
import { PopoverDismiss, PopoverPanel, pathOf } from '../../ui/popover-panel';
import { KillswitchState, StatusEntry, StatusRank, StatusSummary, statusSummary } from '../live/live-state';
import { StatusMenu } from './status-menu';

export type StatusTone = 'neg' | 'warn' | 'neutral';

/** Index Handoff 6: ranks 1-3 negative, 4-7 a warning (glyph and words), 8-9 plain text. */
export function statusTone(rank: StatusRank): StatusTone {
  if (rank <= 3) return 'neg';
  return rank <= 7 ? 'warn' : 'neutral';
}

/** What a change of label says, and how (spec §3.2): the killswitch becoming the top state is
 *  assertive, any other label change polite. Nothing on first render or while the label holds. */
export function statusAnnouncement(before: StatusSummary | null, now: StatusSummary): { assertive: boolean; text: string } | null {
  if (before === null || before.label === now.label) return null;
  if (now.killswitch && before.top.label !== now.top.label) return { assertive: true, text: now.top.label };
  return { assertive: false, text: `Status: ${now.label}` };
}

/** From 1024px (md) the menu is a popover; below, an sb-drawer (a bottom sheet under 640px). */
const WIDE: ReadonlySet<string> = new Set(['md', 'lg', 'xl']);

/**
 * The bar's status button (spec v277 §3.2): the most serious state, worst
 * first, "+n" for the others ranked 1-8; below 1024px it reads the short words,
 * and the accessible name always carries every full label. The words are
 * live-state.ts's; this only draws them and announces a change.
 * From 1024px it opens the status menu in the shared popover, below it in an sb-drawer.
 * Following a link in the menu, or leaving the page, closes either one.
 * Focus comes back to the button; on a path change route focus then moves it to the heading.
 */
@Component({
  selector: 'sb-status-button',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Drawer, Icon, PopoverPanel, StatusMenu],
  host: {
    '[class.tone-neg]': "tone() === 'neg'",
    '[class.tone-warn]': "tone() === 'warn'",
    '[class.tone-neutral]': "tone() === 'neutral'",
    '(click)': 'onClick($event)',
  },
  template: `
    <button #trigger type="button" class="status-trigger sb-hit" aria-haspopup="dialog"
            [attr.aria-expanded]="open()" [attr.aria-label]="summary().accessibleName" (click)="open.set(!open())"
            (keydown.escape)="onButtonEscape($event)">
      @if (tone() === 'warn') { <sb-icon class="glyph" name="risk" title="" /> }
      <span class="status-label">{{ compact() ? summary().top.short : summary().top.label }}</span>
      @if (summary().more > 0) { <span class="status-more">+{{ summary().more }}</span> }
    </button>
    <!-- Always rendered: the directive needs its host; the menu exists only while open. -->
    <div class="status-popover" role="dialog" aria-label="Status"
         [sbPopoverPanel]="trigger" [open]="open() && wide()" [fit]="true" (dismissed)="onDismissed($event)">
      @if (open() && wide()) {
        <sb-status-menu [entries]="entries()" [killswitch]="killswitch()" (activityRequested)="requestActivity()" />
      }
    </div>
    @if (!wide()) {
      <sb-drawer class="status-drawer" heading="Status" [open]="open()" (closed)="open.set(false)">
        @if (open()) {
          <sb-status-menu [entries]="entries()" [killswitch]="killswitch()" (activityRequested)="requestActivity()" />
        }
      </sb-drawer>
    }
    <span class="status-live status-polite" aria-live="polite">{{ polite() }}</span>
    <span class="status-live status-assertive" aria-live="assertive">{{ assertive() }}</span>
  `,
  styleUrl: './status-button.component.scss',
})
export class StatusButton {
  readonly entries = input.required<readonly StatusEntry[]>();
  readonly killswitch = input.required<KillswitchState>();
  readonly activityRequested = output<void>();

  private readonly viewport = inject(ViewportService);
  private readonly injector = inject(Injector);
  private readonly trigger = viewChild.required<ElementRef<HTMLButtonElement>>('trigger');
  protected readonly wide = computed(() => WIDE.has(this.viewport.viewport()));
  protected readonly open = signal(false);
  protected readonly compact = this.viewport.isNarrow;
  protected readonly summary = computed(() => statusSummary(this.entries()));
  protected readonly tone = computed(() => statusTone(this.summary().top.rank));
  protected readonly polite = signal('');
  protected readonly assertive = signal('');
  private announced: StatusSummary | null = null;

  constructor() {
    effect(() => {
      const now = this.summary();
      untracked(() => this.announce(now));
    });
    this.closeOnLeaving();
  }

  /** A menu row is a link: close even when it leads to the page already open. */
  protected onClick(event: Event): void {
    if (!(event.target as Element).closest('a[href]')) return;
    this.open.set(false);
    this.focusTrigger();
  }

  /** After the render that closes the overlay: a modal drawer keeps the button inert until then. */
  focusTrigger(): void {
    afterNextRender(() => this.trigger().nativeElement.focus(), { injector: this.injector });
  }

  /** Focus stays on the button after a click, outside the popover's own Escape handler. */
  protected onButtonEscape(event: Event): void {
    if (!this.open() || !this.wide()) return;
    // A drawer around the button must not close on the same key.
    event.preventDefault();
    event.stopPropagation();
    this.open.set(false);
  }

  /** The popover reports a route change itself; the drawer does not, so the button watches the path. */
  private closeOnLeaving(): void {
    const router = inject(Router, { optional: true });
    router?.events
      .pipe(filter((event) => event instanceof NavigationStart), takeUntilDestroyed())
      .subscribe((event) => {
        if (isBackgroundRefresh(router.currentNavigation()?.extras.info)) return;
        // `router.url` is still the page being left when NavigationStart fires.
        if (pathOf(event.url) !== pathOf(router.url)) this.open.set(false);
      });
  }

  /** The popover asks; the button closes it, refocusing itself after Escape (release 2, V277-22). */
  protected onDismissed(reason: PopoverDismiss): void {
    this.open.set(false);
    if (reason === 'escape') this.trigger().nativeElement.focus();
  }

  /** "Open activity": the menu closes first, so the activity drawer is the only overlay. The
   *  button takes focus before the pressed one is destroyed with the menu. */
  protected requestActivity(): void {
    this.open.set(false);
    this.trigger().nativeElement.focus();
    this.activityRequested.emit();
  }

  private announce(now: StatusSummary): void {
    const said = statusAnnouncement(this.announced, now);
    this.announced = now;
    if (!said) return;
    // Empty the other region, so a text said again later is still a change a screen reader hears.
    this.assertive.set(said.assertive ? said.text : '');
    this.polite.set(said.assertive ? '' : said.text);
  }
}
