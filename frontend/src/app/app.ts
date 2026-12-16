import { Location } from '@angular/common';
import {
  ChangeDetectionStrategy,
  Component,
  computed,
  effect,
  inject,
  signal,
  untracked,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import {
  NavigationCancel,
  NavigationEnd,
  NavigationError,
  Router,
  type Event as RouterEvent,
} from '@angular/router';
import { filter } from 'rxjs';

import { Login } from './shell/login/login';
import { Shell } from './shell/shell';
import { SessionStore } from './stores/session.store';
import { isCreditPath } from './workspaces/credit/credit-path';
import { PublicCredit } from './workspaces/credit/public-credit';

/** A navigation that finished, either way: the address bar is final again. */
function settled(event: RouterEvent): boolean {
  return event instanceof NavigationEnd || event instanceof NavigationCancel || event instanceof NavigationError;
}

/**
 * The auth gate, and nothing else.
 *
 * One of three things renders: the application, the login form, or -- for
 * an anonymous visitor on `/credit` who has not pressed Sign in -- the
 * public Credit page (v275, spec v274 B1). Never two at once, and never the
 * application "optimistically" while the session check is outstanding,
 * which is what would produce a frame of empty dashboard before the login
 * form appears.
 *
 * In practice the `unknown` branch is unreachable: an app initializer awaits
 * `boot()` before Angular bootstraps this component, so the status is
 * already settled by the time anything renders. It is written out anyway
 * because "unreachable" here depends on a provider in a different file, and
 * the failure mode if that provider is ever dropped should be a blank frame
 * rather than a flash of the real UI.
 */
@Component({
  selector: 'sb-root',
  imports: [Shell, Login, PublicCredit],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    @if (session.isAuthenticated()) {
      <sb-shell />
    } @else if (session.isResolving()) {
      <!-- deliberately empty -->
    } @else if (publicCredit()) {
      <sb-public-credit />
    } @else {
      <sb-login />
    }
  `,
})
export class App {
  protected readonly session = inject(SessionStore);

  private readonly router = inject(Router);
  private readonly location = inject(Location);

  /** The current path. While anonymous there is no outlet to ask, so it is
   *  read from Location: at construction, then after every navigation that
   *  settles -- a refused one too, since the router puts the old URL back. */
  private readonly path = signal(this.location.path());

  /** v275: the visitor's current path is the Credit page. */
  readonly onCredit = computed(() => isCreditPath(this.path()));

  /** v275: the public page shows unless the visitor asked to sign in. */
  protected readonly publicCredit = computed(() => this.onCredit() && !this.session.signInRequested());

  constructor() {
    this.router.events
      .pipe(filter(settled), takeUntilDestroyed())
      .subscribe(() => this.path.set(this.location.path()));

    /**
     * SR58 — return to the deep link once authenticated.
     *
     * Here rather than in the login form: a session can also become
     * authenticated without anyone typing a password (an existing cookie,
     * or a session established through the Jinja UI), and the visitor
     * should land where they asked either way. v275: Sign in on the public
     * Credit page records `/credit` here (SessionStore.beginSignIn).
     *
     * The effect runs on every status change but the redirect is consumed,
     * so it fires at most once per page load.
     */
    effect(() => {
      if (!this.session.isAuthenticated()) return;
      const target = untracked(() => this.session.takeRedirect());
      if (target) void this.router.navigateByUrl(target);
    });
  }
}
