import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { NavigationEnd, Router, RouterLink } from '@angular/router';
import { filter, map } from 'rxjs';

import { RouteTitleService } from '../routing/route-title.service';
import { breadcrumbFor, isSectionUrl, navEntryFor } from './nav';

export interface Crumb {
  label: string;
  /** Set on the page crumb when a detail follows it: the way back to the list. */
  link: string | null;
}

/** Path segments past the page itself: 0 on '/trades', '/calendar',
 *  '/insights/research', '/guide' and '/system'; 1 on '/trades/812',
 *  '/calendar/2026-10-01' and '/guide/glossary'.
 *  Reads the router's URL, which is past every redirect by NavigationEnd. */
function detailDepth(url: string): number {
  const depth = url.split(/[?#]/)[0].split('/').filter((part) => part !== '').length;
  return depth - (isSectionUrl(url) ? 2 : 1);
}

/**
 * The crumbs for a URL -- v202 §1. `Destination / Section` (the destination
 * alone on a single page), plus the detail segment on a detail route: the
 * one the route supplied, or its title while the record loads ('Trade
 * detail'). The crumb before a detail links back to its list. Off the nav
 * (the /ui gallery) the route title alone. Pure, so the spec can hold every
 * case without a router.
 */
export function crumbsFor(url: string, detail: string | null, title: string): Crumb[] {
  const shownDetail = detail || (detailDepth(url) > 0 && title ? title : null);
  const labels = breadcrumbFor(url, shownDetail);
  if (labels.length === 0) return title ? [{ label: title, link: null }] : [];
  const found = navEntryFor(url)!;
  const listPath = found.section?.path ?? found.entry.path;
  const linkAt = shownDetail ? labels.length - 2 : -1;
  return labels.map((label, index) => ({ label, link: index === linkAt ? listPath : null }));
}

/**
 * The top bar's breadcrumb -- v195 Phase 3, spec correction 9. A labelled
 * list, never a heading: the page's single <h1> belongs to sb-page. On a
 * phone only the current crumb shows (the top bar collapses to the page
 * title there).
 */
@Component({
  selector: 'sb-breadcrumb',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink],
  template: `
    <nav class="crumbs" aria-label="Breadcrumb">
      <ol>
        @for (crumb of crumbs(); track $index; let last = $last) {
          <li [class.current]="last">
            @if (crumb.link) {
              <a class="sb-hit" [routerLink]="crumb.link">{{ crumb.label }}</a>
            } @else {
              <span class="crumb" [attr.aria-current]="last ? 'page' : null">{{ crumb.label }}</span>
            }
            @if (!last) {
              <span class="sep" aria-hidden="true">/</span>
            }
          </li>
        }
      </ol>
    </nav>
  `,
  styleUrl: './breadcrumb.component.scss',
})
export class Breadcrumb {
  private readonly router = inject(Router);
  private readonly titles = inject(RouteTitleService);

  private readonly url = toSignal(
    this.router.events.pipe(
      filter((event) => event instanceof NavigationEnd),
      map(() => this.router.url),
    ),
    { initialValue: this.router.url },
  );

  protected readonly crumbs = computed(() => crumbsFor(this.url(), this.titles.detail(), this.titles.title()));
}
