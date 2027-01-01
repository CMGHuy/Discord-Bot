import { ChangeDetectionStrategy, Component, input } from '@angular/core';

import { AsOfMark } from './as-of-mark';

/**
 * The page template every workspace route renders -- v195 Phase 4.
 *
 * Five slots, in this order, each optional:
 *
 * 1. Header: the reserved "as of" line of a page served from page memory
 *    (`sb-as-of-mark`, v249) on the left, `[page-actions]` on the right.
 *    The actions slot is the only home for a destructive control
 *    (killswitch, restart, stop, clear, discard, delete), and each opens
 *    `sb-confirm-dialog`: the killswitch as `danger`, everything else as
 *    `danger-quiet`.
 * 2. `[page-scope]`: filters and scope only (horizon, side, dates, tabs).
 * 3. `[page-kpis]`: the headline figures, one KPI strip.
 * 4. `[page-primary]`: the main table or chart, full width.
 * 5. `[page-secondary]`: the rest, two columns from lg (1440px), one below.
 *
 * Anything without a slot attribute (a confirm dialog, a drawer) is
 * projected last. An empty slot is `:empty` and hidden, so it takes no space
 * and adds no gap. Give a slot one element carrying its attribute; put a
 * conditional inside that element rather than the attribute inside an
 * `@if`.
 *
 * No heading here (v277 §3.1): the page's one h1 is the top bar's
 * `h1.bar-title`, which reads the route title service's `heading` -- the
 * route title, or the record a detail page names through `setDetail`.
 *
 * No surface of its own: panels inside it carry the surface and border.
 */
@Component({
  selector: 'sb-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [AsOfMark],
  host: { '[class.secondary-tablet]': 'secondaryFromTablet()' },
  template: `
    <header class="bar">
      <div class="heading">
        <sb-as-of-mark />
      </div>
      <div class="actions slot"><ng-content select="[page-actions]" /></div>
    </header>
    <div class="scope slot"><ng-content select="[page-scope]" /></div>
    <div class="kpis slot"><ng-content select="[page-kpis]" /></div>
    <div class="primary slot"><ng-content select="[page-primary]" /></div>
    <div class="secondary slot"><ng-content select="[page-secondary]" /></div>
    <ng-content />
  `,
  styleUrl: './page.component.scss',
})
export class Page {
  /** True: the secondary slot is two columns from tablet width, not only from lg. */
  readonly secondaryFromTablet = input(false);
}
