import { Injectable, inject, signal } from '@angular/core';
import { NavigationCancel, NavigationEnd, NavigationError, NavigationStart, ResolveEnd, ResolveStart, Router } from '@angular/router';
import { RESOLVER_ROUTE_DATA, ResolverRouteData, resolvedRoute } from './route-metadata';

export const ROUTE_LOADING_DELAY_MS = 1000;
export const LIVE_REFRESH_DEBOUNCE_MS = 300;

/**
 * Navigation `info` marking a live refresh of the page already on screen.
 * Its resolver still runs (v201: `startRoute` only starts the load and resolves
 * at once, so this veil rarely has anything to wait for), but the page keeps showing (and accepting
 * clicks on) the data it has until the new data lands: a veil over content
 * the reader is in the middle of reading is the one thing a live refresh
 * must never do. Only a navigation to somewhere new shows the route bar (v253 §3).
 */
export const BACKGROUND_REFRESH_INFO = { backgroundRefresh: true } as const;
/** True only for BACKGROUND_REFRESH_INFO's shape; the route resolver and the Dashboard read it too. */
export function isBackgroundRefresh(info: unknown): boolean {
  return typeof info === 'object' && info !== null
    && (info as { backgroundRefresh?: unknown }).backgroundRefresh === true;
}

/** How long a new route counts as entering: --dur-enter 450ms + 5 x --stagger 60ms (v253 §4). */
export const ROUTE_ENTER_MS = 450 + 5 * 60;

@Injectable({ providedIn: 'root' })
export class RouteLoadingService {
  private readonly _pending = signal(false);
  private readonly _visible = signal(false);
  private readonly _label = signal('Loading');
  private timer: ReturnType<typeof setTimeout> | null = null;
  readonly pending = this._pending.asReadonly();
  readonly visible = this._visible.asReadonly();
  readonly label = this._label.asReadonly();
  private readonly _entering = signal(false);
  /** True for ROUTE_ENTER_MS after a navigation to a new path that is not a
   *  background refresh; v256 fades the new route's panels up on it. */
  readonly entering = this._entering.asReadonly();
  private enterTimer: ReturnType<typeof setTimeout> | null = null;
  private background = false;
  private lastPath: string | null = null;
  private readonly router = inject(Router);
  constructor() {
    this.router.events.subscribe((event) => this.onEvent(event));
  }
  private onEvent(event: unknown): void {
    if (event instanceof NavigationStart) this.background = isBackgroundRefresh(this.router.currentNavigation?.()?.extras.info);
    if (event instanceof ResolveStart) this.start(event.state.root);
    if (event instanceof ResolveEnd || event instanceof NavigationEnd || event instanceof NavigationCancel || event instanceof NavigationError) this.finish();
    if (event instanceof NavigationEnd) this.enter(event.urlAfterRedirects);
  }
  /** Starts the entrance window unless this is a background refresh or the
   *  path did not change (a reload, a query-only change). */
  private enter(url: string): void {
    const path = url.split(/[?#]/)[0];
    const moved = path !== this.lastPath;
    this.lastPath = path;
    if (this.background || !moved) return;
    if (this.enterTimer !== null) clearTimeout(this.enterTimer);
    this._entering.set(true);
    this.enterTimer = setTimeout(() => { this.enterTimer = null; this._entering.set(false); }, ROUTE_ENTER_MS);
  }
  private start(root: import('@angular/router').ActivatedRouteSnapshot): void {
    this.finish();
    const route = resolvedRoute(root);
    const meta = route?.data[RESOLVER_ROUTE_DATA] as ResolverRouteData | undefined;
    if (!meta) return;
    this._pending.set(true); this._label.set(`Loading ${meta.loadingLabel}`);
    if (isBackgroundRefresh(this.router.currentNavigation?.()?.extras.info)) return;
    this.timer = setTimeout(() => { this.timer = null; if (this._pending()) this._visible.set(true); }, ROUTE_LOADING_DELAY_MS);
  }
  private finish(): void { if (this.timer !== null) clearTimeout(this.timer); this.timer = null; this._pending.set(false); this._visible.set(false); }
}