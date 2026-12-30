import { Injectable, Signal, computed, effect, inject, signal } from '@angular/core';
import { Title } from '@angular/platform-browser';
import {
  RouterStateSnapshot,
  TitleStrategy,
} from '@angular/router';

/**
 * The active route's title, its detail and the heading made of them, as signals -- v85 D4, v277 §3.1.
 *
 * The shell's top bar renders these; workspaces no longer render a heading of
 * their own. One page, one title, and it lives where the design puts it.
 *
 * v195 Phase 3: plus the breadcrumb's detail segment ('NVDA #812', a long
 * date), which only a detail route knows. It sets it once its data is loaded
 * -- from an effect, never its constructor: the router updates the title
 * after it activates the route, and every title update that moves to another
 * path clears the detail, so a page never shows the last record's name. A
 * query-only navigation (a tab switch) stays on the path and keeps it.
 * `heading` is that detail when set, else the title (v277).
 */
@Injectable({ providedIn: 'root' })
export class RouteTitleService {
  private readonly _title = signal('');
  private readonly _detail = signal<string | null>(null);
  /** The path the current title belongs to; null after a path-less set(). */
  private path: string | null = null;

  readonly title: Signal<string> = this._title.asReadonly();
  readonly detail: Signal<string | null> = this._detail.asReadonly();
  /** v277 §3.1, correction 1: the page's one heading -- the record a detail
   *  page named through setDetail ('NVDA #812', a long date, a chapter),
   *  else the route title. The bar's h1 and document.title both read it. */
  readonly heading: Signal<string> = computed(() => this._detail() ?? this._title());

  set(title: string, path: string | null = null): void {
    this._title.set(title);
    if (path === null || path !== this.path) this._detail.set(null);
    this.path = path;
  }

  /** The breadcrumb detail segment; '' is stored as none. */
  setDetail(detail: string | null): void {
    this._detail.set(detail || null);
  }
}

/** Reads `title` the way Angular already does and hands it to
 *  RouteTitleService. Still sets `document.title`: this replaces the
 *  default strategy rather than sitting beside it.
 *
 *  v277 correction 1: `document.title` is the heading, not the bare route
 *  title. The router updates the title after it activates the route, and a
 *  detail page names its record later (setDetail, from its own effect), so
 *  an effect keeps the tab on the heading from then on. */
@Injectable({ providedIn: 'root' })
export class HeadingTitleStrategy extends TitleStrategy {
  private readonly document = inject(Title);
  private readonly titles = inject(RouteTitleService);

  constructor() {
    super();
    effect(() => {
      const heading = this.titles.heading();
      if (heading) this.document.setTitle(heading);
    });
  }

  override updateTitle(snapshot: RouterStateSnapshot): void {
    const title = this.buildTitle(snapshot) ?? '';
    this.titles.set(title, pathOf(snapshot.url));
    // heading(), not title: a query-only navigation keeps the detail, the
    // heading does not change, and the effect would not run again.
    const heading = this.titles.heading();
    if (heading) this.document.setTitle(heading);
  }
}

/** The URL without its query or fragment: '/trades/812?tab=plan' ->
 *  '/trades/812'. Two navigations with the same path are the same page. */
function pathOf(url: string): string {
  return url.split(/[?#]/)[0];
}
