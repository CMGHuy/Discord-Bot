import { ChangeDetectionStrategy, Component, input, model } from '@angular/core';

import { Hint } from './hint';

/** Consistent panel provenance: title, population, scope, definition, and table view.
 *
 * v179 §3.4: title, N=, total and the hint share the text baseline; the
 * header is one control tall. v186 D1: the title matches sb-panel's.
 * v195 Phase 2: the title (13px, 600, sentence case as given) has its `?`
 * hint right beside it on the left; the quiet meta (N=, all-time, the
 * total), the Table toggle and the `[header-actions]` slot sit together on
 * the right, styled by the global `.sb-meta`. */
@Component({
  selector: 'sb-panel-header',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Hint],
  template: `
    <header>
      <div class="heading">
        @if (titleTip() && hint()) {
          <h2 #name class="tip sb-hit" tabindex="0">{{ title() }}</h2>
          <sb-hint [anchor]="name" [wide]="true" [text]="hint()!" [label]="title() + ' definition'" />
        } @else {
          <h2>{{ title() }}</h2>
          @if (hint()) { <sb-hint [text]="hint()!" [label]="title() + ' definition'" /> }
        }
      </div>
      <div class="meta sb-meta">
        @if (n() !== null) { <span class="n num">N={{ n() }}</span> }
        @if (allTime()) { <span class="all-time">all-time</span> }
        @if (total()) { <span class="total">{{ total() }}</span> }
        @if (tableable()) { <button type="button" class="table sb-hit" [attr.aria-pressed]="tableOpen()" (click)="tableOpen.set(!tableOpen())">Table</button> }
        <ng-content select="[header-actions]" />
      </div>
    </header>
  `,
  styleUrl: './panel-header.component.scss',
})
export class PanelHeader {
  readonly title = input.required<string>();
  readonly n = input<number | null>(null);
  readonly allTime = input(false);
  readonly hint = input<string | null>(null);
  /** The hint shows as a tooltip on the title itself (hover, focus, tap)
   *  instead of a separate (i) button beside it. Off by default. */
  readonly titleTip = input(false);
  readonly tableable = input(false);
  readonly total = input<string | null>(null);
  readonly tableOpen = model(false);
}
