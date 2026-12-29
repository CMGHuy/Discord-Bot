import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { RouterLink } from '@angular/router';

import { NavEntry, NavSection } from './nav';

/**
 * A destination's sections as a segmented row of links -- v202 §1.
 *
 * The shell draws it at the top of the workspace, above the page's sb-page
 * header, from the nav model; a workspace never does (section-tabs.spec
 * holds that). Each segment is a page, so they are plain links in the tab
 * order with `aria-current="page"` on the active one, not sb-segmented's
 * roving toggle. The look is sb-segmented's, with the same tokens: Phase 1
 * adds no styling of its own. Renders nothing on a single page.
 */
@Component({
  selector: 'sb-section-tabs',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [RouterLink],
  template: `
    @if (sections().length > 0) {
      <nav class="track" [attr.aria-label]="label()">
        @for (section of sections(); track section.path) {
          <a
            class="segment"
            [routerLink]="section.path"
            [class.current]="section.path === active()?.path"
            [attr.aria-current]="section.path === active()?.path ? 'page' : null"
          >{{ section.label }}</a>
        }
      </nav>
    }
  `,
  styleUrl: './section-tabs.component.scss',
})
export class SectionTabs {
  readonly entry = input<NavEntry | null>(null);
  readonly active = input<NavSection | null>(null);

  protected readonly sections = computed(() => this.entry()?.sections ?? []);
  protected readonly label = computed(() => `${this.entry()?.label ?? ''} sections`);
}
