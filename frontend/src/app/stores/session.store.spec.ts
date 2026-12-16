import { HttpClient, provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { ApplicationRef, provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import {
  authInterceptor,
  errorInterceptor,
  loadingInterceptor,
} from '../api/interceptors';
import { PageMemoryService } from '../routing/page-memory.service';
import { SessionStore, arrivalUrl } from './session.store';

/* NG28 — session state.
 *
 * The interceptors are wired in because two of the behaviours under test are
 * *their* behaviours reaching the store: a 401 expiring the session, and a
 * failed login arriving as an ApiError rather than an HttpErrorResponse.
 */

describe('SessionStore', () => {
  let store: InstanceType<typeof SessionStore>;
  let backend: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(
          withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor]),
        ),
        provideHttpClientTesting(),
      ],
    });
    store = TestBed.inject(SessionStore);
    backend = TestBed.inject(HttpTestingController);
  });

  const boot = (
    authenticated: boolean,
    username: string | null = 'admin',
    role: 'admin' | 'viewer' | null = authenticated ? 'admin' : null,
  ) => {
    const done = store.boot();
    backend.expectOne('/api/v1/session').flush({ authenticated, username, role });
    return done;
  };

  /* -- boot ------------------------------------------------------------ */

  it('starts in a state that renders neither the shell nor the login form', () => {
    // The whole point of the app initializer: 'unknown' must not be
    // mistakable for 'anonymous', or an authenticated reload flashes the
    // login form before correcting itself.
    expect(store.isResolving()).toBe(true);
    expect(store.isAuthenticated()).toBe(false);
  });

  it('resolves to authenticated when the server says so', async () => {
    await boot(true, 'admin');

    expect(store.isAuthenticated()).toBe(true);
    expect(store.isResolving()).toBe(false);
    expect(store.username()).toBe('admin');
  });

  it('resolves to anonymous when the server says so', async () => {
    await boot(false, null);

    expect(store.isAuthenticated()).toBe(false);
    expect(store.isResolving()).toBe(false);
  });

  it('resolves to anonymous when the admin is unreachable', async () => {
    // GET /session is not auth-guarded, so the only way to fail here is a
    // dead server -- and the right thing to show then is the login form,
    // not a permanently blank page.
    const done = store.boot();
    backend.expectOne('/api/v1/session').error(new ProgressEvent('error'), { status: 0 });
    await done;

    expect(store.isResolving()).toBe(false);
    expect(store.isAuthenticated()).toBe(false);
    expect(store.error()).toBeNull();
  });

  /* -- login ----------------------------------------------------------- */

  it('authenticates on a successful login', async () => {
    await boot(false, null);

    const done = store.login('admin', 'admin');
    backend
      .expectOne('/api/v1/session')
      .flush({ authenticated: true, username: 'admin', role: 'admin' });
    await done;

    expect(store.isAuthenticated()).toBe(true);
    expect(store.error()).toBeNull();
  });

  it('reports a rejected password without authenticating', async () => {
    await boot(false, null);

    const done = store.login('admin', 'wrong');
    backend.expectOne('/api/v1/session').flush(
      { error: { code: 'auth', message: 'Invalid username or password.' } },
      { status: 401, statusText: 'Unauthorized' },
    );
    await done;

    expect(store.isAuthenticated()).toBe(false);
    expect(store.error()).toBe('Invalid username or password.');
    expect(store.submitting()).toBe(false);
  });

  it('distinguishes a dead admin from a wrong password', async () => {
    await boot(false, null);

    const done = store.login('admin', 'admin');
    backend.expectOne('/api/v1/session').error(new ProgressEvent('error'), { status: 0 });
    await done;

    // "Invalid username or password" for an unreachable server sends
    // someone hunting for a password that was never wrong.
    expect(store.error()).toContain('Could not reach');
  });

  it('shows the server message when sign-ins are rate limited', async () => {
    await boot(false, null);

    const done = store.login('admin', 'admin');
    backend.expectOne('/api/v1/session').flush(
      {
        error: {
          code: 'rate_limited',
          message: 'Too many failed sign-ins. Try again in 15 minutes.',
        },
      },
      { status: 429, statusText: 'Too Many Requests', headers: { 'Retry-After': '900' } },
    );
    await done;

    // Not "Could not reach the admin": the admin answered, and said when to retry.
    expect(store.isAuthenticated()).toBe(false);
    expect(store.error()).toBe('Too many failed sign-ins. Try again in 15 minutes.');
    expect(store.submitting()).toBe(false);
  });

  it('clears a previous error when a login is retried', async () => {
    await boot(false, null);

    const failed = store.login('admin', 'wrong');
    backend.expectOne('/api/v1/session').flush(
      { error: { code: 'auth', message: 'no' } },
      { status: 401, statusText: 'Unauthorized' },
    );
    await failed;
    expect(store.error()).not.toBeNull();

    const retried = store.login('admin', 'admin');
    expect(store.error()).toBeNull(); // cleared as the attempt starts
    backend
      .expectOne('/api/v1/session')
      .flush({ authenticated: true, username: 'admin', role: 'admin' });
    await retried;
  });

  /* -- expiry ---------------------------------------------------------- */

  it('treats a 401 from any request as a normal logout', async () => {
    // Rotating ADMIN_PASSWORD invalidates every issued session by design.
    // The person did nothing wrong, so no error banner appears -- an
    // "Invalid username or password" over an empty form, for an event they
    // did not cause, is both wrong and alarming on a tool showing money.
    await boot(true, 'admin');
    // Asserted, not assumed: without this the test would still pass if the
    // session had never become authenticated in the first place.
    expect(store.isAuthenticated()).toBe(true);

    const http = TestBed.inject(HttpClient);
    http.get('/api/v1/dashboard').subscribe({ error: () => {} });
    backend.expectOne((req) => req.url === '/api/v1/dashboard').flush(
      { error: { code: 'auth', message: 'Authentication required.' } },
      { status: 401, statusText: 'Unauthorized' },
    );

    // The store watches the 401 seam through an effect; zoneless means
    // nothing flushes it until change detection runs.
    TestBed.inject(ApplicationRef).tick();

    expect(store.isAuthenticated()).toBe(false);
    expect(store.error()).toBeNull();
  });

  it('preserves an explicit resolver URL after an interceptor expiry', async () => {
    await boot(true, 'admin');
    store.expire();
    store.expire('/analytics?tab=tuning');
    store.expire();

    expect(store.takeRedirect()).toBe('/analytics?tab=tuning');
  });
  /* -- logout ---------------------------------------------------------- */

  it('reloads the page after logging out', async () => {
    // The reload is how the session's data actually leaves the tab: route
    // stores, the event stream, and the lazily-loaded workspace chunks.
    // Tearing that down by hand would need every future store to remember
    // to participate, and the one that forgets leaks positions and balances
    // into the next login.
    const reload = vi.fn();
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: { ...window.location, reload },
    });

    await boot(true, 'admin');

    const done = store.logout();
    backend
      .expectOne('/api/v1/session')
      .flush({ authenticated: false, username: null, role: null });
    await done;

    expect(store.isAuthenticated()).toBe(false);
    expect(reload).toHaveBeenCalledOnce();
  });

  it('logs out locally even when the server call fails', async () => {
    const reload = vi.fn();
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: { ...window.location, reload },
    });

    await boot(true, 'admin');

    const done = store.logout();
    backend.expectOne('/api/v1/session').error(new ProgressEvent('error'), { status: 0 });
    await done;

    // DELETE is idempotent and the cookie is cleared regardless; a failure
    // must not strand someone inside a session they asked to leave.
    expect(store.isAuthenticated()).toBe(false);
    expect(reload).toHaveBeenCalledOnce();
  });

  it('empties page memory on logout (v249)', async () => {
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: { ...window.location, reload: vi.fn() },
    });
    await boot(true, 'admin');
    const clear = vi.spyOn(TestBed.inject(PageMemoryService), 'clear');
    const done = store.logout();
    backend.expectOne('/api/v1/session').flush({ authenticated: false, username: null, role: null });
    await done;
    expect(clear).toHaveBeenCalledOnce();
  });

  it('empties page memory when the session expires (v249)', async () => {
    await boot(true, 'admin');
    const clear = vi.spyOn(TestBed.inject(PageMemoryService), 'clear');
    store.expire();
    expect(clear).toHaveBeenCalledOnce();
  });

  /* -- SR58: the deep link ---------------------------------------------- */

  describe('the deep link a visitor arrived on', () => {
    /** `boot()` takes the arrival URL as a parameter precisely so this is
     *  drivable -- jsdom's `location` does not follow `history.replaceState`,
     *  and a test that pushed history would assert against `/` and pass for
     *  the wrong reason. */
    const bootFrom = (url: string, authenticated = false) => {
      const done = store.boot(url);
      backend.expectOne('/api/v1/session').flush({ authenticated, username: 'admin', role: 'admin' });
      return done;
    };

    // Merged (v268) from "remembers where the visitor was actually trying to go" and
    // "keeps the fragment of a deep link to a heading (v236)".
    it.each([
      { case: 'where the visitor was actually trying to go', url: '/analytics?tab=tuning' },
      { case: 'the fragment of a deep link to a heading (v236)', url: '/guide/glossary#r-multiple' },
    ])('remembers $case', async ({ url }) => {
      await bootFrom(url);

      expect(store.takeRedirect()).toBe(url);
    });

    it('does not remember the root, which is where sign-in lands anyway', async () => {
      await bootFrom('/');

      expect(store.takeRedirect()).toBeNull();
    });

    it('consumes the redirect, so a second read does not repeat it', async () => {
      // Otherwise a later navigation, or a second sign-in in the same tab,
      // jumps back to a URL the visitor has since moved on from.
      await bootFrom('/trades/abc');

      expect(store.takeRedirect()).toBe('/trades/abc');
      expect(store.takeRedirect()).toBeNull();
    });

    it('reads the arrival URL whole: path, query and fragment', () => {
      expect(arrivalUrl({ pathname: '/guide/glossary', search: '', hash: '#r-multiple' }))
        .toBe('/guide/glossary#r-multiple');
      expect(arrivalUrl({ pathname: '/risk', search: '?tab=a', hash: '' })).toBe('/risk?tab=a');
    });

    it('captures it even for a visitor who is already signed in', async () => {
      // The capture happens before the identity is known, and it must: a
      // reload of a deep link with a live cookie should stay put too.
      await bootFrom('/risk', true);

      expect(store.takeRedirect()).toBe('/risk');
    });
  });

  /* -- v207: role ------------------------------------------------------- */

  describe('role (v207)', () => {
    const postSession = (req: { method: string; url: string }) =>
      req.method === 'POST' && req.url === '/api/v1/session';

    it('is admin for the .env account', async () => {
      await boot(true, 'admin', 'admin');
      expect(store.role()).toBe('admin');
      expect(store.isAdmin()).toBe(true);
      expect(store.isViewer()).toBe(false);
    });

    it('is viewer for a database account', async () => {
      await boot(true, 'viewer1', 'viewer');
      expect(store.role()).toBe('viewer');
      expect(store.isAdmin()).toBe(false);
      expect(store.isViewer()).toBe(true);
      expect(store.displayName()).toBe('viewer1');
    });

    it('fails closed when the body carries no role', async () => {
      const done = store.boot();
      backend.expectOne('/api/v1/session').flush({ authenticated: true, username: 'admin' });
      await done;
      expect(store.isAuthenticated()).toBe(true);
      expect(store.role()).toBeNull();
      expect(store.isAdmin()).toBe(false);
      expect(store.isViewer()).toBe(false);
    });

    it('ignores a role on an anonymous answer', async () => {
      await boot(false, null, 'admin');
      expect(store.role()).toBeNull();
      expect(store.isAdmin()).toBe(false);
    });

    it('has no role before boot or when the admin is unreachable', async () => {
      expect(store.role()).toBeNull();
      const done = store.boot();
      backend.expectOne('/api/v1/session').error(new ProgressEvent('error'), { status: 0 });
      await done;
      expect(store.role()).toBeNull();
    });

    it('takes the role from a successful login', async () => {
      const done = store.login('viewer1', 'viewer-password-1');
      backend.expectOne(postSession).flush({ authenticated: true, username: 'viewer1', role: 'viewer' });
      await done;
      expect(store.isViewer()).toBe(true);
    });

    it('clears the role on a rejected login', async () => {
      await boot(true, 'admin', 'admin');
      const done = store.login('admin', 'wrong');
      backend.expectOne(postSession).flush(
        { error: { code: 'auth', message: 'Invalid username or password.' } },
        { status: 401, statusText: 'Unauthorized' },
      );
      await done;
      expect(store.role()).toBeNull();
    });

    it('clears the role when the session expires', async () => {
      await boot(true, 'viewer1', 'viewer');
      store.expire('/trades');
      expect(store.role()).toBeNull();
      expect(store.isViewer()).toBe(false);
    });
  });

  /* -- v275: the public Credit page's sign-in switch -------------------- */

  describe('the Credit page sign-in switch (v275, spec v274 B1)', () => {
    const rejectPassword = async () => {
      const done = store.login('admin', 'wrong');
      backend.expectOne('/api/v1/session').flush(
        { error: { code: 'auth', message: 'Invalid username or password.' } },
        { status: 401, statusText: 'Unauthorized' },
      );
      await done;
      // The 401 reaches the store's expire() through the interceptor seam;
      // zoneless, nothing runs that effect until change detection does.
      TestBed.inject(ApplicationRef).tick();
    };

    it('starts with no sign-in requested', () => {
      expect(store.signInRequested()).toBe(false);
    });

    it('records the page as the redirect and asks for the login form', async () => {
      await boot(false, null);
      store.beginSignIn('/credit');
      expect(store.signInRequested()).toBe(true);
      expect(store.takeRedirect()).toBe('/credit');
    });

    it('replaces the deep link captured at boot with the page signing in from', async () => {
      const done = store.boot('/trades/abc');
      backend.expectOne('/api/v1/session').flush({ authenticated: false, username: null, role: null });
      await done;
      store.beginSignIn('/credit');
      expect(store.takeRedirect()).toBe('/credit');
    });

    it('drops the request once a login succeeds', async () => {
      await boot(false, null);
      store.beginSignIn('/credit');
      const done = store.login('admin', 'admin');
      backend.expectOne('/api/v1/session').flush({ authenticated: true, username: 'admin', role: 'admin' });
      await done;
      expect(store.isAuthenticated()).toBe(true);
      expect(store.signInRequested()).toBe(false);
      expect(store.takeRedirect()).toBe('/credit');
    });

    it('keeps the login form through a rejected password, whose 401 runs expire()', async () => {
      await boot(false, null);
      store.beginSignIn('/credit');
      await rejectPassword();
      expect(store.isAuthenticated()).toBe(false);
      expect(store.error()).toBe('Invalid username or password.');
      expect(store.signInRequested()).toBe(true);
      expect(store.takeRedirect()).toBe('/credit');
    });

    it('drops the request when an authenticated session expires', async () => {
      await boot(true, 'admin');
      patchState(unprotected(store), { signInRequested: true });
      store.expire('/credit');
      expect(store.isAuthenticated()).toBe(false);
      expect(store.signInRequested()).toBe(false);
    });

    it('clears the redirect, the request and a stale login error on showPublicCredit', async () => {
      await boot(false, null);
      store.beginSignIn('/credit');
      await rejectPassword();
      store.showPublicCredit();
      expect(store.signInRequested()).toBe(false);
      expect(store.error()).toBeNull();
      expect(store.takeRedirect()).toBeNull();
    });

    it('stays signed in when the right password follows a rejected one', async () => {
      await boot(false, null);
      store.beginSignIn('/credit');
      await rejectPassword();

      const done = store.login('admin', 'admin');
      TestBed.inject(ApplicationRef).tick();
      backend.expectOne('/api/v1/session').flush({ authenticated: true, username: 'admin', role: 'admin' });
      await done;
      TestBed.inject(ApplicationRef).tick();

      expect(store.isAuthenticated()).toBe(true);
      expect(store.takeRedirect()).toBe('/credit');
    });
  });
});
