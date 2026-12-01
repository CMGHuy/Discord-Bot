import { ChangeDetectionStrategy, Component, input } from '@angular/core';
import { RouterLink } from '@angular/router';

/**
 * A table row that navigates.
 *
 * A real `<a>` with an href, not a `(click)` on the `<tr>`: middle-click,
 * ctrl-click, "open in new tab" and the status-bar preview all come free, and
 * every one of them is lost the moment a row becomes a div with a handler.
 * Five workspaces had hand-rolled `.row-link` (dashboard, risk, trades,
 * watchlist, ticker-detail) -- all navigate, none open a drawer or anything
 * else, so `link` is the only input this needs.
 */
@Component({
  selector: 'sb-row-link',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink],
  template: `<a class="row-link sb-hit" [routerLink]="link()"><ng-content /></a>`,
  styleUrl: './row-link.component.scss',
})
export class RowLink {
  readonly link = input.required<unknown[]>();
}
