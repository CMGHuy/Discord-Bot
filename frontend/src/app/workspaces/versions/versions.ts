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
          <span class="stale" role="status">
            History not regenerated — run <code>scripts/dev/build_version_matrix.py</code>
          </span>
        }
      </div>

    <sb-async page-primary
      [loading]="async().loading"
      [error]="async().error"
      [empty]="async().empty"
      [staleAsOf]="async().staleAsOf"
      emptyReason="no-data-yet"
      emptyTitle="No version history"
      emptyHint="Run python scripts/dev/build_version_matrix.py to generate it."
      [skeletonRows]="8"
      [skeletonCols]="3"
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
            <button sb-button variant="chip" type="button" class="chip" [class.on]="isFiltered(component, version)"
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
                <button sb-button variant="segment" type="button" class="segment sb-hit" [class.current]="segment.current"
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
        <span><i class="sw seg"></i>a version was live</span>
        <span><i class="sw abs"></i>the component did not exist yet</span>
        <span><i class="sw cur"></i>running now</span>
        <span><i class="sw brk"></i>the releases listed below</span>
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
                      <button sb-button variant="chip" type="button" class="chip moved"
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
  styles: `
    /* v195 Phase 4: sb-page owns the page rhythm. No backticks in here: these styles live in a TS template literal. */
    :host { display: block; min-width: 0; }
    /* contents: sb-page's actions slot lays the status out. */
    .head-status { display: contents; }

    /* v95 D5: the rail width was 4.5rem written into five rules, inside a
       strip with overflow: hidden -- so at 390px the timeline was cut off
       with nothing on screen saying so. One custom property, a narrower
       rail below sm, and a real scroller. */
    :host { --lane-w: 4.5rem; }
    @media (max-width: 639px) { :host { --lane-w: 3rem; } }

    .stale code, .muted code { font-family: var(--font-mono); font-variant-numeric: tabular-nums; font-size: var(--text-micro); }

    /* .muted itself is forbidden here (the gate blocks redefining the
       selector at all, not just its colour); this only resets the
       browser's default <p> margin, so it is its own class alongside
       .muted in the markup. */
    .muted-reset { margin: 0; }
    .basis { margin: 0; color: var(--text-secondary); font-size: var(--text-table);
             max-width: 68ch; }

    /* --text-micro, not --register-label -- an eyebrow tag; see
       styles.scss's register comment for why an eyebrow must not grow. */
    .label { font-size: var(--text-micro); color: var(--text-muted);
              text-transform: uppercase; letter-spacing: .04em; }

    /* Chips WRAP and lanes STACK. This is the property the whole design rests
       on: a new component costs vertical space and never horizontal, so the
       page cannot be widened by adding one -- sb-control-row wraps by
       default (v54), which is why these two rows now use it rather than a
       hand-rolled .chips flex rule. Do not replace with a grid. */
    /* font-family/font-size/colour/padding override the chip variant's
       defaults for this denser, monospaced release-version scale; the
       variant owns background, border and the .on state. */
    .chip {
      font-family: var(--font-mono);
      font-variant-numeric: tabular-nums; font-size: var(--register-label);
      color: var(--text-muted);
      padding: var(--space-4) var(--space-6);
    }
    .chip strong { color: var(--text); font-weight: 600; }
    .chip.on { color: var(--accent); }
    .chip.quiet { color: var(--text-muted); cursor: default; }
    .release-meta, .provenance { margin: var(--space-6) 0 0; display: flex; flex-wrap: wrap; gap: var(--space-8); color: var(--text-muted); font-size: var(--text-micro); }
    .provenance a { color: var(--accent); }
    .telemetry-cards { display: flex; align-items: baseline; flex-wrap: wrap; gap: var(--space-4) var(--space-14); margin: var(--space-8) 0 0; font-size: var(--text-table); color: var(--text-secondary); font-variant-numeric: tabular-nums; }
    .telemetry-cards strong { color: var(--text); font-weight: 600; }
    .telemetry-cards .n { color: var(--text-muted); font-size: var(--text-micro); }

    .strip { display: flex; flex-direction: column; gap: var(--space-6);
              position: relative; overflow-x: auto; }
    .lane { display: flex; align-items: center; gap: var(--space-8); }
    .lane-name { width: var(--lane-w); flex: none; font-family: var(--font-mono); font-variant-numeric: tabular-nums;
                 font-size: var(--register-label); color: var(--text-muted); }
    .track { position: relative; flex: 1; height: 15px; min-width: 0; }
    /* The 2px surface-colour ring is the separator between two segments that
       happen to land on adjacent shades -- not a border drawn AROUND data,
       which is why it is inset rather than added stroke width. Every segment
       gets one, current included, so the seam is consistent end to end. */
    .segment { position: absolute; top: 0; height: 100%; border: 0; padding: 0;
               border-radius: var(--radius-sm);
               box-shadow: inset 0 0 0 1px var(--bg); }
    .segment.current { background: var(--accent); }
    .absent { position: absolute; top: 0; height: 100%;
              border: 1px dashed var(--border-strong); border-radius: var(--radius-sm); }
    .lane-legend { display: flex; flex-wrap: wrap; gap: var(--space-4) var(--space-14); margin: var(--space-4) 0 0 calc(var(--lane-w) + var(--space-8)); color: var(--text-secondary); font-size: var(--text-table); }
    .lane-legend .key { display: inline-flex; align-items: center; gap: var(--space-4); }
    .swatch { display: inline-block; width: 14px; height: 8px; }
    .absent-swatch { border: 1px dashed var(--border-strong); border-radius: var(--radius-sm); }
    .bracket-swatch { border: 1px solid var(--text-faint); border-top: none; }
    @media (max-width: 639px) { .lane-legend { margin-left: 0; } }
    .bracket-row { position: relative; height: 12px; margin-left: calc(var(--lane-w) + var(--space-8)); }
    .bracket { position: absolute; top: 0; height: 100%; border: 1px solid var(--text-faint);
               border-radius: var(--radius-sm); background: var(--surface-raised); }

    /* Track-aligned, same left offset as .bracket-row -- an absolutely
       positioned block with only left/right set (no width) auto-sizes to
       exactly the track's own width, the same trick .bracket-row already
       relies on for its own left/width percentages. */
    .overlay-row { position: absolute; top: 0; bottom: 0;
                    left: calc(var(--lane-w) + var(--space-8)); right: 0;
                    pointer-events: none; }
    /* Two real rectangles flanking the hovered segment's own left/width,
       clipped to .strip's bounds by its overflow: hidden -- real geometry
       the G3 gate (and anyone reading this file) can see, replacing a
       single 9999px-spread shadow that faked "dim everything outside me"
       and was invisible to both.
       Not .elev-scrim: that class is fixed to the whole viewport, for a
       true modal backdrop, which would dim the whole page rather than
       just this track -- same reasoning as sb-drawer's ::backdrop rule
       (Task 23), reusing the --scrim token directly instead of a class
       whose own geometry doesn't fit a locally-clipped highlight. */
    .dim { position: absolute; top: 0; bottom: 0;
            background: var(--scrim);
            pointer-events: none; }

    /* Same custom-tooltip convention as line-chart.ts's pointer tooltip:
       position: absolute with no explicit left/top, so it renders at its
       static in-flow position (right after .strip, above .legend) rather
       than tracking the cursor -- deliberately, since it must not be
       clipped by .strip's own overflow: hidden. */
    .tooltip { position: absolute; padding: var(--space-6) var(--space-8);
                background: var(--surface-overlay); border: 1px solid var(--border-strong);
                border-radius: var(--control-radius); font-size: var(--text-micro); color: var(--text);
                display: flex; flex-direction: column; gap: var(--space-4);
                pointer-events: none; }
    .tooltip .when { color: var(--text-muted); }

    .legend {
      display: flex; flex-wrap: wrap; gap: var(--register-pad);
      margin: 0; padding: 0; list-style: none;
      font-size: var(--register-label); color: var(--text-muted);
      margin-left: calc(var(--lane-w) + var(--space-8));
    }
    .legend span { display: flex; align-items: center; gap: var(--space-6); }
    .sw { display: inline-block; width: .8rem; height: .5rem; border-radius: var(--radius-sm); }
    .sw.seg { background: var(--accent-soft); }
    .sw.abs { background: none; border: 1px dashed var(--border-strong); }
    .sw.cur { background: var(--accent); }
    .sw.brk { background: var(--surface-raised); border: 1px solid var(--text-faint); }

    .ticks {
      display: flex; justify-content: space-between;
      margin-left: calc(var(--lane-w) + var(--space-8));
      font-family: var(--font-mono);
      font-variant-numeric: tabular-nums; font-size: var(--register-label); color: var(--text-muted);
    }
    .ticks .now { color: var(--text-muted); }

    /* Overrides the global .section-help's own margin/colour/size --
       this caption is fainter and smaller than the standard explanatory
       paragraph, and sits flush against the strip above it. */
    .section-help { margin: 0; color: var(--text-muted); font-size: var(--text-micro); }

    .filtered { margin: 0; font-size: var(--text-table); color: var(--text-secondary); }
    /* Always underlined, not just on hover -- this sits in a sentence and
       must read as an inline link at rest; the variant only underlines on
       hover. font: inherit is the same reasoning that gave the variant its
       name: this button must look like plain running text. */
    .link { border: 0; font: inherit; text-decoration: underline; }

    .release-card { min-width: 0; }
    .subject { margin: var(--space-4) 0 0; color: var(--text-secondary);
               font-size: var(--text-table); }
  `,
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
