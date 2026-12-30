import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  computed,
  effect,
  inject,
  signal,
  viewChild,
} from '@angular/core';

import { Release } from '../../api/models';
import { tablePerPage } from '../../ui/table-per-page';
import { asyncInputs, Async } from '../../ui/async';
import { Button } from '../../ui/button';
import { Icon } from '../../ui/icon';
import { ControlRow } from '../../ui/layout';
import { Page } from '../../ui/page';
import { PaginationComponent } from '../../ui/pagination';
import { num, share } from '../../ui/format';
import { Timeline, TimelineItem } from '../../ui/timeline';
import { LaneSegment, VersionsStore } from '../../stores/versions.store';

/**
 * Versions — the release timeline behind every component in `VERSION.json`.
 *
 * `VERSION.json` carries N independently-bumped components and no record of
 * which values of one went with which values of another. That pairing exists
 * only in the file's git history, and this workspace is where it is readable.
 *
 * **A strip over a change stream, not a matrix.** A ui×bot matrix has exactly
 * one other axis to draw a grid against; a third component has nowhere to go.
 * A lane per component, laid out on a shared time axis, has no such ceiling —
 * adding a component costs one more row, never a wider page. The change
 * stream below answers "what shipped when" the matrix never could either: a
 * matrix cell says two versions coexisted, not which commit paired them.
 *
 * **The wording is deliberately weak, and must stay weak.** All containers
 * build from one image, so a release here shipped as a unit — that is all it
 * says. It is not a test result and not a support matrix. `basis` comes from
 * the server and is rendered verbatim rather than paraphrased, so this page
 * cannot drift into promising "tested" while the API says "released
 * together".
 */
@Component({
  selector: 'sb-versions',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Button, ControlRow, Icon, Page, PaginationComponent, Async, Timeline],
  // v54 D1: this workspace is a lane strip plus a change stream -- both
  // dense, repeating rows, more per screen -- so it defaults to the
  // instrument register. On the host (a static class, not a template
  // wrapper) because :host is the ancestor the register's three variables
  // need to reach.
  host: { class: 'register-instrument' },
  template: `
    <!-- v195 Phase 4: the route title is the page's one h1. -->
    <sb-page>
      <div page-actions class="head-status">
        @if (store.stale()) {
          <!-- The frozen file is behind VERSION.json. Saying so is the whole
               point: a timeline silently missing the newest release looks
               complete, which is the one way this page could mislead. -->
          <span class="not-regenerated" role="status"><sb-icon class="glyph" name="risk" title="" />
            History not regenerated — run <code>scripts/dev/build_version_matrix.py</code>
          </span>
        }
      </div>

    <sb-async page-primary
      [loading]="async().loading"
      [error]="async().error"
      [empty]="async().empty"
      [refreshing]="async().refreshing" [stale]="async().stale" [asOf]="async().asOf"
      emptyReason="no-data-yet"
      emptyTitle="No version history"
      emptyWhen="History appears here once a deploy ships the built version matrix."
      emptyHint="Run python scripts/dev/build_version_matrix.py to generate it."
      shape="panel" [size]="{ rows: 8 }"
      (retry)="store.load()"
    >
      @if (store.basis(); as basis) {
        <p class="basis">{{ basis }}</p>
      }

      <!-- v179 §3.4: the label is the row's first item, so sb-control-row's
           last-baseline alignment puts it on the chips' text line (and it
           heads the stack below 640px rather than floating beside it). -->
      <sb-control-row class="headline">
        <span class="label">Running now</span>
        @for (component of store.components(); track component) {
          @if (store.current()[component]; as version) {
            <button sb-button variant="secondary" type="button" class="chip" [pressed]="isFiltered(component, version)"
                    (click)="store.toggleFilter(component, version)"
                    [attr.title]="component + ' ' + version + ' — click to filter'">
              {{ component }} <strong>{{ version }}</strong>
            </button>
          }
        }
      </sb-control-row>

      <div class="strip" #strip>
        @for (lane of store.lanes(); track lane.component) {
          <div class="lane">
            <span class="lane-name">{{ lane.component }}</span>
            <div class="track">
              @if (lane.absentWidth > 0) {
                <div class="absent" [style.left.%]="(1 - lane.absentWidth) * 100"
                     [style.width.%]="lane.absentWidth * 100"></div>
              }
              @for (segment of lane.segments; track segment.start) {
                <button type="button" class="timeline-block sb-hit" [class.current]="segment.current"
                        [attr.aria-label]="lane.component + ' ' + segment.version + ', filter'"
                        [style.left.%]="segment.start * 100"
                        [style.width.%]="segment.width * 100"
                        [style.background]="segment.current ? null : versionTint(segment.version)"
                        (click)="store.toggleFilter(lane.component, segment.version)"
                        (pointerenter)="hovered.set({ lane: lane.component, segment })"
                        (pointerleave)="hovered.set(null)"></button>
              }
            </div>
          </div>
        }
        <div class="bracket-row">
          <div class="bracket" [style.left.%]="store.bracket().start * 100"
               [style.width.%]="store.bracket().width * 100"></div>
        </div>
        <!-- v194 A3: these two marks used to explain themselves in titles on
             non-focusable divs, which no phone or keyboard reaches. -->
        <p class="lane-legend">
          <span class="key"><span class="swatch absent-swatch" aria-hidden="true"></span>did not exist yet</span>
          <span class="key"><span class="swatch bracket-swatch" aria-hidden="true"></span>the releases listed below</span>
        </p>
        @if (hovered(); as h) {
          <div class="overlay-row">
            <div class="dim" [style.left.%]="0" [style.width.%]="h.segment.start * 100"></div>
            <div class="dim" [style.left.%]="(h.segment.start + h.segment.width) * 100"
                 [style.width.%]="(1 - h.segment.start - h.segment.width) * 100"></div>
          </div>
        }
      </div>

      @if (hovered(); as h) {
        <div class="tooltip">
          <strong>{{ h.lane }} {{ h.segment.version }}</strong>
          @for (pair of pairedEntries(h.segment); track pair[0]) {
            <div>paired with: {{ pair[0] }} {{ pair[1] }}</div>
          }
          <div class="when">{{ h.segment.firstSeen }} → {{ h.segment.current ? 'now' : h.segment.lastSeen }}</div>
        </div>
      }

      <div class="legend">
        <span class="legend-item"><i class="sw seg"></i>a version was live</span>
        <span class="legend-item"><i class="sw abs"></i>the component did not exist yet</span>
        <span class="legend-item"><i class="sw cur"></i>running now</span>
        <span class="legend-item"><i class="sw brk"></i>the releases listed below</span>
      </div>

      <div class="ticks">
        <span class="now">{{ store.lastDate() }} <sb-icon name="up" title="" /> now</span>
        <span>{{ store.firstDate() }}</span>
      </div>

      @if (store.dense()) {
        <p class="section-help">
          Ordered by time; at this density segment widths are approximate — the dates
          above are the ground truth.
        </p>
      }

      @if (store.filter(); as active) {
        <p class="filtered" role="status">
          Showing releases with {{ active.component }} {{ active.version }}.
          <button sb-button variant="link" type="button" class="link" (click)="store.toggleFilter(active.component, active.version)">
            Show all
          </button>
        </p>
      }
      @if (store.filter() && !store.visible().length) {
        <p class="muted muted-reset">No releases carry that version.</p>
      }

      <sb-timeline [items]="timelineItems()" [bodyTemplate]="releaseBody">
        <ng-template #releaseBody let-item>
          @if (timelineRelease(item); as release) {
            <div class="release-card">
              <sb-control-row>
                @for (component of store.components(); track component) {
                  @if (release.versions[component]; as version) {
                    @if (release.changed.includes(component)) {
                      <button sb-button variant="secondary" type="button" class="chip moved"
                              [pressed]="isFiltered(component, version)"
                              (click)="store.toggleFilter(component, version)">
                        {{ component }} {{ previousOf(release, component) }}<strong>{{ version }}</strong>
                      </button>
                    } @else {
                      <span class="chip quiet">{{ component }} {{ version }}</span>
                    }
                  }
                }
              </sb-control-row>
              <p class="subject">{{ release.subject }}</p>
              <div class="provenance">
                @if (release.provenance?.commit_range; as range) { <span>Range: {{ range }}</span> }
                @else { <span>No tagged range</span> }
                <span>Commits: {{ release.provenance?.commits ?? 'unknown' }}</span>
                @if (release.provenance?.spec; as spec) { <a [href]="spec">{{ spec.split('/').at(-1) }}</a> }
              </div>
              @if (release.telemetry; as telemetry) {
                <!-- One line of the figures that exist. Three tiles per release
                     -- two of them "—" with "N=1 thin sample" on nearly every
                     release -- made this page ~6,400px of mostly empty boxes. -->
                <p class="telemetry-cards">
                  @if (telemetry.uptime_pct !== null) { <span>Uptime <strong>{{ share(telemetry.uptime_pct, 2) }}</strong></span> }
                  @if (telemetry.error_rate !== null) { <span>Error rate <strong>{{ share(telemetry.error_rate * 100, 2) }}</strong></span> }
                  @if (telemetry.median_scan_sec !== null) { <span>Median scan <strong>{{ num(telemetry.median_scan_sec, 1) }}s</strong></span> }
                  @if (telemetry.uptime_pct === null && telemetry.error_rate === null && telemetry.median_scan_sec === null) { <span>No uptime or error data for this release</span> }
                  <span class="n">N={{ telemetry.n_days }} day{{ telemetry.n_days === 1 ? '' : 's' }}</span>
                </p>
                <p class="release-meta">Telemetry: {{ telemetry.source === 'marker' ? 'measured' : 'inferred' }}</p>
              } @else { <p class="release-meta">Telemetry: window unknown</p> }
            </div>
          }
        </ng-template>
      </sb-timeline>

      <sb-pagination [pagination]="store.pageSpec()" [showPerPage]="true" [announce]="true" (pageChange)="store.setPage($event)" (perPageChange)="onPerPage($event)" />
    </sb-async>
    </sb-page>
  `,
  styleUrl: './versions.component.scss',
})
export class Versions {
  protected readonly store = inject(VersionsStore);
  private readonly perPageState = tablePerPage('versions');
  private readonly syncPerPage = effect(() => this.store.setPerPage(this.perPageState.value()));
  protected onPerPage(value: number): void { this.perPageState.set(value); }
  protected readonly num = num;
  protected readonly share = share;
  private readonly strip = viewChild<ElementRef<HTMLElement>>('strip');

  protected readonly async = computed(() =>
    asyncInputs(this.store, { isEmpty: (data) => data.releases.length === 0 }),
  );

  protected readonly hovered = signal<{ lane: string; segment: LaneSegment } | null>(null);

  protected readonly timelineItems = computed<TimelineItem[]>(() => this.store.visible().map((release, index) => ({
    id: release.commit,
    title: release.date,
    meta: release.changed.length ? `Changed: ${release.changed.join(', ')}` : 'No component change',
    current: index === 0,
  })));

  protected timelineRelease(item: TimelineItem): Release | undefined {
    return this.store.visible().find((release) => release.commit === item.id);
  }

  /** `Object.entries` for the template's `@for` -- keeps the tooltip's
   *  paired-version rows from needing a pipe or a second computed just to
   *  iterate a plain object. */
  protected pairedEntries(segment: LaneSegment): [string, string][] {
    return Object.entries(segment.pairedWith);
  }

  protected isFiltered(component: string, version: string): boolean {
    const active = this.store.filter();
    return active?.component === component && active?.version === version;
  }

  /**
   * A distinct shade per version, so a lane with many past segments reads as
   * a sequence rather than one undifferentiated block -- the complaint this
   * exists to fix was that every non-current segment shared one flat colour
   * with no boundary between them.
   *
   * **One hue, not one per version.** `styles/_tokens.scss` reserves five hues
   * for meaning (pos/neg/warn/accent/info) and calls a sixth "a review
   * defect" -- this is exactly the design system's own ordinal case (a
   * version's place in a time-ordered sequence, not a nominal identity), so
   * it stays on the accent hue and varies only how much of it shows. Hashed
   * from the version string rather than the segment's position so the same
   * version always reads the same shade if it reappears, and so the shade
   * does not shift under a reader's cursor as the strip re-measures.
   *
   * Superseded by v167 (docs/superpowers/specs/2026-10-16-v167-arctic-navy-token-foundation-design.md §5):
   * the shade used to be a computed `hsl(252, 65%, 38-62%)` literal, which
   * no palette change could reach. It is now --accent mixed into --surface,
   * so it follows the tokens and the colour gate holds.
   */
  protected versionTint(version: string): string {
    let hash = 0;
    for (let i = 0; i < version.length; i++) {
      hash = (hash * 31 + version.charCodeAt(i)) | 0;
    }
    // 40-75% of --accent over --surface: at the low end still clearly a
    // segment against the lane, and capped 25 points short of pure --accent
    // (which is what the current segment paints) so a hash landing near the
    // top never reads as "current".
    const share = 40 + (Math.abs(hash) % 36);
    return `color-mix(in oklab, var(--accent) ${share}%, var(--surface))`;
  }

  /** "1.2.4 → " for a bump, "· new " for a component's first appearance. The
   *  two are distinguishable because the previous release's value is null,
   *  and they must be: a component appearing is not a component upgrading. */
  protected previousOf(release: Release, component: string): string {
    const all = this.store.releases(); // newest first
    const at = all.indexOf(release);
    const previous = all[at + 1]?.versions[component] ?? null;
    return previous === null ? '· new ' : `${previous} → `;
  }

  /** The floor is a pixel rule, so the store needs the real width.
   *
   *  `typeof ResizeObserver` guards jsdom, which does not implement it: the
   *  store's own `stripWidth: 800` default keeps the page usable there, same
   *  as before the component has measured itself in a real browser. */
  private readonly measure = effect((onCleanup) => {
    const host = this.strip()?.nativeElement;
    if (!host || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(([entry]) =>
      this.store.setStripWidth(entry.contentRect.width));
    observer.observe(host);
    onCleanup(() => observer.disconnect());
  });
}
