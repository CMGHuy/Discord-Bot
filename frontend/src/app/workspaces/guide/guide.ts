import { NgComponentOutlet, NgTemplateOutlet } from '@angular/common';
import {
  ChangeDetectionStrategy, Component, ElementRef, Type, ViewEncapsulation,
  afterRenderEffect, computed, effect, inject, input, signal, untracked, viewChild,
} from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { RouteTitleService } from '../../routing/route-title.service';
import { GuideStore } from '../../stores/guide.store';
import { Async } from '../../ui/async';
import { ViewportService } from '../../ui/breakpoints';
import { Button } from '../../ui/button';
import { Select, SelectOption, TextInput } from '../../ui/form-controls';
import { Drawer, Panel } from '../../ui/layout';
import { Page } from '../../ui/page';
import { GUIDE_FIGURES } from './guide-figures';
import { GuideSearchEntry, buildGuideSearchIndex, searchGuide, snippetFor } from './guide-search';
import { applyHeadingAnchors, internalGuideUrl, renderGuideSegments, scrollToAnchor } from './guide-markdown';

/** The one-line notice on every guide page (spec v215 § Risks). */
export const GUIDE_NOTICE = 'Education about a paper-trading tool, not advice: alerts are not tailored to you, '
  + 'a suggested size is a default, and past results do not predict future ones.';

/**
 * Insights → Guide (spec v215): one chapter at a time, rendered from the
 * server's resolved Markdown. Chapter HTML is rendered by `marked` and bound
 * with [innerHTML], so Angular's sanitiser runs on it; the prose styles are
 * unencapsulated (ViewEncapsulation.None, every selector under `sb-guide`)
 * because sanitised HTML carries no component attribute.
 */
@Component({
  selector: 'sb-guide',
  changeDetection: ChangeDetectionStrategy.OnPush,
  encapsulation: ViewEncapsulation.None,
  imports: [Async, Button, Drawer, NgComponentOutlet, NgTemplateOutlet, Page, Panel, RouterLink, Select, TextInput],
  template: `
    <sb-page [heading]="chapter()?.title ?? null">
      <div page-primary class="guide-layout">
        @if (tocMode() === 'picker') {
          <div class="guide-bar">
            <sb-select class="guide-picker" ariaLabel="Chapter" [options]="chapterOptions()"
                       [value]="activeSlug() ?? ''" (valueChange)="goTo($event)" />
            <ng-container *ngTemplateOutlet="search" />
          </div>
        } @else if (tocMode() === 'drawer') {
          <div class="guide-bar">
            <button sb-button type="button" class="guide-contents" (click)="drawerOpen.set(true)">Contents</button>
          </div>
          <sb-drawer [open]="drawerOpen()" heading="Contents" (closed)="drawerOpen.set(false)">
            <ng-container *ngTemplateOutlet="search" />
            <ng-container *ngTemplateOutlet="contents" />
          </sb-drawer>
        }
        <div class="guide-body">
          @if (tocMode() === 'rail') {
            <nav class="guide-rail" aria-label="Guide contents">
              <ng-container *ngTemplateOutlet="search" />
              <ng-container *ngTemplateOutlet="contents" />
            </nav>
          }
          <div class="guide-main">
            <sb-panel class="guide-panel">
              <sb-async [loading]="loading()" [error]="error()" [empty]="empty()" emptyReason="no-data-yet"
                        [emptyTitle]="emptyTitle()" [emptyWhen]="emptyWhen()" [stale]="false" shape="panel" (retry)="retry()">
                <!-- eslint-disable-next-line @angular-eslint/template/click-events-have-key-events, @angular-eslint/template/interactive-supports-focus -->
                <article #article class="guide-chapter" (click)="onContentClick($event)">
                  <p class="guide-stamp">Reviewed for bot v{{ chapter()?.reviewed_for }}</p>
                  @for (segment of segments(); track $index) {
                    @if (segment.kind === 'md') {
                      <div class="md" [innerHTML]="segment.html"></div>
                    } @else {
                      <ng-container *ngComponentOutlet="figure(segment.name)" />
                    }
                  }
                </article>
              </sb-async>
            </sb-panel>
            <p class="guide-notice">{{ notice }}</p>
          </div>
        </div>
      </div>
    </sb-page>

    <ng-template #search>
      <div class="guide-search" role="search">
        <sb-text-input type="search" ariaLabel="Search the guide" placeholder="Search the guide"
                       [value]="query()" (valueChange)="query.set($event)" />
        @if (searching()) {
          @if (results().length) {
            <ul class="guide-results">
              @for (hit of results(); track hit.slug + '#' + hit.anchor) {
                <li><a class="guide-result" [routerLink]="['/guide', hit.slug]"
                       [fragment]="hit.anchor ?? undefined" (click)="picked()">
                  <span class="result-title">{{ labelFor(hit) }}</span>
                  <span class="result-text">{{ snippet(hit.text) }}</span>
                </a></li>
              }
            </ul>
          } @else {
            <p class="guide-no-match">No section matches “{{ query().trim() }}”</p>
          }
        }
      </div>
    </ng-template>

    <ng-template #contents>
      <ol class="guide-toc">
        @for (c of store.chapters(); track c.slug) {
          <li>
            <a class="toc-chapter" [routerLink]="['/guide', c.slug]" (click)="picked()"
               [attr.aria-current]="c.slug === activeSlug() ? 'page' : null">{{ c.title }}</a>
            @if (c.slug === activeSlug() && c.headings.length) {
              <ol class="toc-headings">
                @for (h of c.headings; track h.anchor) {
                  <li><a class="toc-heading" [class.sub]="h.level === 3" [routerLink]="['/guide', c.slug]"
                         [fragment]="h.anchor" (click)="picked()">{{ h.text }}</a></li>
                }
              </ol>
            }
          </li>
        }
      </ol>
    </ng-template>
  `,
  styleUrl: './guide.component.scss',
})
export class Guide {
  /** The `:slug` route param; absent on `/guide`. */
  readonly slug = input<string>();

  protected readonly store = inject(GuideStore);
  private readonly router = inject(Router);
  private readonly titles = inject(RouteTitleService);
  private readonly fragment = toSignal(inject(ActivatedRoute).fragment, { initialValue: null });
  private readonly article = viewChild<ElementRef<HTMLElement>>('article');
  private scrolledTo: string | null = null;
  protected readonly notice = GUIDE_NOTICE;
  private readonly viewport = inject(ViewportService);
  /** Contents per width: rail ≥ 1024, drawer 640–1023, picker < 640. */
  protected readonly tocMode = computed<'rail' | 'drawer' | 'picker'>(() =>
    this.viewport.isPhone() ? 'picker' : this.viewport.isNarrow() ? 'drawer' : 'rail');
  protected readonly drawerOpen = signal(false);
  protected readonly chapterOptions = computed<SelectOption[]>(() =>
    this.store.chapters().map((c) => ({ value: c.slug, label: c.title })));
  protected readonly query = signal('');
  protected readonly searching = computed(() => this.query().trim() !== '');
  private readonly searchIndex = computed(() =>
    buildGuideSearchIndex(this.store.chapters(), this.store.bodies()));
  protected readonly results = computed(() => searchGuide(this.searchIndex(), this.query()));

  protected readonly activeSlug = computed(() => this.slug() || this.store.firstSlug());
  protected readonly chapter = computed(() =>
    this.store.chapters().find((c) => c.slug === this.activeSlug()) ?? null);
  private readonly bodyStatus = computed(() => {
    const slug = this.activeSlug();
    return slug ? this.store.chapterStatus()[slug] ?? 'loading' : null;
  });
  protected readonly segments = computed(() => {
    const slug = this.activeSlug();
    const body = slug ? this.store.bodies()[slug] : undefined;
    return body ? renderGuideSegments(body.markdown) : [];
  });
  protected readonly loading = computed(() =>
    ['idle', 'loading'].includes(this.store.status()) || this.bodyStatus() === 'loading');
  protected readonly error = computed(() =>
    this.store.error() ?? (this.bodyStatus() === 'error' ? 'This chapter could not be loaded.' : null));
  protected readonly empty = computed(() =>
    this.store.status() === 'ready' && (this.activeSlug() === null || this.bodyStatus() === 'missing'));
  protected readonly emptyTitle = computed(() => this.activeSlug() === null
    ? 'The guide has no chapters yet' : `No guide chapter called “${this.activeSlug()}”`);
  /** v277 §2.5: when a chapter will appear, for the empty state above. */
  protected readonly emptyWhen = computed(() => this.activeSlug() === null
    ? 'Chapters appear here once a release ships the guide.'
    : 'A chapter appears here once a release ships one under that name.');

  constructor() {
    effect(() => {
      const slug = this.activeSlug();
      if (slug && this.store.status() === 'ready') untracked(() => this.store.loadChapter(slug));
    });
    // The breadcrumb's detail segment (calendar-day.ts pattern): the chapter
    // on a chapter URL, none on the bare /guide.
    effect(() => {
      const crumb = this.slug() ? this.chapter()?.title ?? null : null;
      this.titles.detail();
      untracked(() => this.titles.setDetail(crumb));
    });
    afterRenderEffect(() => {
      const host = this.article()?.nativeElement;
      const chapter = this.chapter();
      this.segments();
      if (!host || !chapter) return;
      applyHeadingAnchors(host, chapter.headings, `/guide/${chapter.slug}`);
      this.scrollToFragment(host, chapter.slug, this.fragment());
    });
    // Search intent: the first non-blank query fetches every body never
    // requested, so text search covers the whole guide. Keyed on
    // `searching`, not the text, and skipping any slug with a status, so a
    // missing or failed chapter is not re-fetched per keystroke.
    effect(() => {
      if (!this.searching()) return;
      const slugs = this.store.chapters().map((c) => c.slug);
      untracked(() => {
        const known = this.store.chapterStatus();
        slugs.filter((slug) => known[slug] === undefined).forEach((slug) => this.store.loadChapter(slug));
      });
    });
  }

  protected figure(name: string): Type<unknown> | null {
    return GUIDE_FIGURES[name] ?? null;
  }

  protected retry(): void {
    void this.store.ensureLoaded();
    const slug = this.activeSlug();
    if (slug) this.store.loadChapter(slug);
  }

  /** The phone picker: open the chosen chapter. */
  protected goTo(slug: string): void {
    if (slug && slug !== this.activeSlug()) void this.router.navigate(['/guide', slug]);
  }

  /** A result's label: its heading, or the chapter title for a chapter hit. */
  protected labelFor(hit: GuideSearchEntry): string {
    const chapter = this.store.chapters().find((c) => c.slug === hit.slug);
    return chapter?.headings.find((h) => h.anchor === hit.anchor)?.text ?? hit.chapterTitle;
  }

  protected snippet(text: string): string {
    return snippetFor(text, this.query());
  }

  /** A contents or result link was followed: close the drawer and the
   *  result list so the chapter is what the reader sees next, and let the
   *  fragment scroll again. */
  protected picked(): void {
    this.drawerOpen.set(false);
    this.query.set('');
    this.scrolledTo = null;
  }

  /** Chapter links are plain <a href> in sanitised HTML; send the in-app
   *  ones through the router instead of reloading the app. */
  protected onContentClick(event: MouseEvent): void {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const href = (event.target as Element | null)?.closest('a')?.getAttribute('href');
    const url = href ? internalGuideUrl(href, this.activeSlug()) : null;
    if (url === null) return;
    event.preventDefault();
    this.scrolledTo = null;
    void this.router.navigateByUrl(url);
  }

  /** Once per slug#fragment, and only when the heading is rendered: the
   *  body arrives after the router's own anchor scroll would have run. */
  private scrollToFragment(host: HTMLElement, slug: string, fragment: string | null): void {
    const key = fragment ? `${slug}#${fragment}` : null;
    if (key === null || key === this.scrolledTo) return;
    if (scrollToAnchor(host, fragment!)) this.scrolledTo = key;
  }
}
