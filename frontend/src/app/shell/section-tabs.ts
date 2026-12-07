import { ChangeDetectionStrategy, Component, ElementRef, afterRenderEffect, computed, input, signal, untracked, viewChild } from '@angular/core';
import { RouterLink } from '@angular/router';

import { IndicatorBox, indicatorTransform, measureIndicator, observeResize } from '../ui/motion/indicator';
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
      <nav #track class="track" [attr.aria-label]="label()">
        @for (section of sections(); track section.path) {
          <a
            class="segment"
            [routerLink]="section.path"
            [class.current]="section.path === active()?.path"
            [attr.aria-current]="section.path === active()?.path ? 'page' : null"
          >{{ section.label }}</a>
        }
        <span class="sb-indicator segment-indicator" aria-hidden="true" [class.ready]="indicatorReady()"
          [style.transform]="indicatorCss()" [style.visibility]="indicator() ? null : 'hidden'"></span>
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

  private readonly track = viewChild<ElementRef<HTMLElement>>('track');
  /** v256 §1: the current section's box; null on a single page or with no current section. */
  protected readonly indicator = signal<IndicatorBox | null>(null, {
    equal: (a, b) => a?.left === b?.left && a?.width === b?.width,
  });
  protected readonly indicatorReady = signal(false);
  protected readonly indicatorCss = computed(() => {
    const box = this.indicator();
    return box ? indicatorTransform(box) : null;
  });
  /** The destination the pill was last measured in: a new one jumps, the same one slides. */
  private measuredEntry: string | null = null;

  constructor() {
    afterRenderEffect((onCleanup) => {
      const track = this.track()?.nativeElement ?? null;
      const path = this.entry()?.path ?? null;
      this.active();
      untracked(() => {
        this.placeIndicator(track, path);
        if (track) onCleanup(observeResize([track, ...track.querySelectorAll('.segment')], () => this.placeIndicator(track, path)));
      });
    });
  }

  private placeIndicator(track: HTMLElement | null, path: string | null): void {
    const box = measureIndicator(track?.querySelector<HTMLElement>('.segment.current') ?? null);
    const sameEntry = path === this.measuredEntry;
    this.measuredEntry = path;
    this.indicatorReady.set(sameEntry && box !== null && this.indicator() !== null);
    this.indicator.set(box);
  }
}
