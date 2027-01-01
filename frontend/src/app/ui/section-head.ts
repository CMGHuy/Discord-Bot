import { ChangeDetectionStrategy, Component, input } from '@angular/core';

/**
 * The band at the top of a workspace or panel: a heading, and optionally the
 * controls that act on what it names.
 *
 * All seven workspaces hand-rolled this as `.head` with the same four-line
 * flex rule, which is how seven slightly different gaps and two different
 * heading sizes arrived. It always draws an h2 (v277 §3.1): the page's one
 * h1 is the top bar's.
 *
 * `heading` is optional (R1-11): eight workspaces now use this purely for
 * its actions/status band, since the top bar renders the page title and an
 * empty heading would be a worse accessibility surface than no heading at all.
 */
@Component({
  selector: 'sb-section-head',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="title-group">
      <ng-content select="[back]" />
      @if (heading(); as h) {
        <h2>{{ h }}</h2>
      }
      <span class="status sb-meta"><ng-content select="[status]" /></span>
    </div>
    <div class="actions"><ng-content select="[actions]" /></div>
  `,
  styleUrl: './section-head.component.scss',
})
export class SectionHead {
  readonly heading = input<string | null>(null);
}
