import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router, RouterLink } from '@angular/router';
import { filter, map } from 'rxjs';

import { RouteTitleService } from '../routing/route-title.service';
import { isSectionUrl, navEntryFor } from './nav';

/** Where a detail page's back link goes: its list's nav title and path. */
export interface ParentTarget {
  label: string;
  link: string;
}

/** Path segments past the page itself: 0 on '/trades', '/calendar',
 *  '/insights/research', '/guide' and '/system'; 1 on '/trades/812',
 *  '/calendar/2026-10-01' and '/guide/glossary'. Reads the router's URL,
 *  which is past every redirect by NavigationEnd. */
function detailDepth(url: string): number {
  const depth = url.split(/[?#]/)[0].split('/').filter((part) => part !== '').length;
  return depth - (isSectionUrl(url) ? 2 : 1);
}

/**
 * The bar's way back from a detail page -- v277 §3.1, corrections 1 and 18.
 * Null on a list page, a section, off the nav (the /ui gallery) and before
 * any route has a title or detail. The label is the list's nav title
 * ('Trades' for '/trades/812' and '/plans/5'), never the record's name:
 * the bar's h1 carries that. Pure, so the spec holds every case without a
 * router.
 */
export function parentTargetFor(url: string, detail: string | null, title: string): ParentTarget | null {
  if (!(detail || title) || detailDepth(url) <= 0) return null;
  const found = navEntryFor(url);
  if (!found) return null;
  const list = found.section ?? found.entry;
  return { label: list.label, link: list.path };
}

/**
 * "‹ Trades" at the head of the top bar on a detail page (v277 §3.1). One
 * link, named "Back to Trades", and nothing at all elsewhere. The shell
 * shows it from 640px; below that v278's in-page back slot is the one back
 * link (correction 18).
 */
@Component({
  selector: 'sb-parent-link',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink],
  template: `
    @if (target(); as t) {
      <a class="parent-link sb-hit" [routerLink]="t.link" [attr.aria-label]="'Back to ' + t.label">‹ {{ t.label }}</a>
    }
  `,
  styleUrl: './parent-link.component.scss',
})
export class ParentLink {
  private readonly router = inject(Router);
  private readonly titles = inject(RouteTitleService);

  private readonly url = toSignal(
    this.router.events.pipe(
      filter((event) => event instanceof NavigationEnd),
      map(() => this.router.url),
    ),
    { initialValue: this.router.url },
  );

  protected readonly target = computed(() => parentTargetFor(this.url(), this.titles.detail(), this.titles.title()));
}
