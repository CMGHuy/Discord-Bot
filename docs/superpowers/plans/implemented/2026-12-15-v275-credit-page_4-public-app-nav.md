# v275 — Credit page, part 4: the public layout, the `App` seam and the rail foot

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-15-v274-credit-page-and-guide-nav-design.md](../specs/2026-12-15-v274-credit-page-and-guide-nav-design.md) — B1 (the `App` seam), B2 (page states), B7 (frontend tests) and "Brief-time corrections" (which wins: `/credit` is the first unguarded route; `app.spec.ts` and a login spec are new; `SessionStore` gains the redirect setter).
**Index:** [2026-12-15-v275-credit-page_0-index.md](2026-12-15-v275-credit-page_0-index.md) — Global Constraints (exact copy, breakpoints), Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V275-12..V275-13b. V275-12 gives `SessionStore` the sign-in switch and the `/credit`
path helper; V275-12b builds `sb-public-credit`; V275-13 rewires `App` into four branches and adds
the unguarded `credit` route; V275-13b adds the login view's "About the author" link. They run in
order (12 → 12b → 13 → 13b). V275-14 (Credit at the rail foot) is in part 4b,
`2026-12-15-v275-credit-page_4b-rail.md`: this file would pass 1500 lines with it.

**Shared facts for this part (read once).**

- **Plan A (v274, Guide in the navigation) is merged before this part starts** (index prerequisite 2).
  Every list below is written in its *post-Plan-A* form (Guide after Insights, a page of its own).
  Where a test's current text still differs (Plan A missed a line, or wording changed), set the
  assertion to the value this part gives — the values here are the target, not a diff.
- Frontend tests are vitest through Angular's builder. Narrow run, from `frontend/`:
  `npx ng test --watch=false --include <spec path relative to frontend/>`. Never the whole suite.
- Components never inject `ApiClient` or `HttpClient`; `CreditPage` (V275-11b/11c) owns its store.
- From V275-11b: `CreditPage` (`frontend/src/app/workspaces/credit/credit.ts`, selector `sb-credit-page`,
  `mode = input<'app' | 'public'>('app')`, public `isAdmin`), exports `CREDIT_TITLE = 'Credit'`,
  `CREDIT_DESCRIPTION = 'Who built this site, and how to reach them'`, `EMPTY_TITLE`. It titles itself
  through `sb-page [heading] [description]`, so it renders correctly with no route. Its only request is
  `GET /api/v1/credit` (the CV is an `<iframe src>` from `sm` up, never an `HttpClient` call).
- Source-scanning gates read every new `workspaces/credit/*.ts` and its `.component.scss`:
  `workspaces/workspace-consistency.spec.ts` (**no `<h1>`** anywhere in a workspace file — `sb-page`
  draws the one heading, so the public layout's site name is a `<p>`/`<a>`, never a heading; no
  `class="panel"`), `ui/primitives.spec.ts` (every `<button>` outside `ui/` is `sb-button`; no raw
  `<input>`/`<select>`; no colour literal), `ui/scss-rules.spec.ts` (media queries only through the
  `_breakpoints.scss` mixins `phone`, `tablet-up`, `desktop-up`, …; no inline `styles:`),
  `ui/text-styles.spec.ts` (no px font sizes).
- jsdom's `location` cannot be driven from a test (session.store.ts `boot()` note). `App` therefore
  reads the arrival path through Angular's `Location` service (`@angular/common`), which
  `provideLocationMocks()` replaces in tests; in the browser `Location.path()` is the real path with the
  base href stripped, so the dev server's `/app/` base does not break `isCreditPath`.

---

# Phase 4 — The public view, the `App` seam and the rail

### Task V275-12: Session sign-in switch and the Credit path helper

**Model:** sonnet — a small store extension and a pure helper, behaviour fixed by spec B1; the one judgement (expiry vs a rejected login's 401) is spelled out below.

**Files:**
- Modify: `frontend/src/app/stores/session.store.ts` (state `signInRequested`, `login` success, `expire`, two new methods)
- Modify: `frontend/src/app/stores/session.store.spec.ts` (new `describe` at the end, two imports)
- Create: `frontend/src/app/workspaces/credit/credit-path.ts`
- Create: `frontend/src/app/workspaces/credit/credit-path.spec.ts`

**Interfaces:**
- Consumes: nothing new (the store's existing `redirectTo`, `takeRedirect`, `expire`, `login`).
- Produces (V275-12b and V275-13 consume them):
  - `SessionStore.signInRequested: Signal<boolean>` — state, initial `false`; set `false` by a successful `login` and by `expire()` **of an authenticated session**.
  - `SessionStore.beginSignIn(target: string): void` — `redirectTo = target`, `signInRequested = true`.
  - `SessionStore.showPublicCredit(): void` — `redirectTo = null`, `signInRequested = false`, `error = null`.
  - `CREDIT_PATH = '/credit'`, `isCreditPath(url: string): boolean` in `workspaces/credit/credit-path.ts`.

**Why `expire()` resets the flag only for an authenticated session.** `authInterceptor` reports
*every* 401, including the one a rejected password returns from `POST /api/v1/session`; the
store's `onInit` effect then calls `expire()`. If `expire()` always cleared `signInRequested`, a
visitor who pressed **Sign in** on `/credit` and mistyped the password would be thrown back to the
public page, the error message with them. The existing `error` field already follows the same rule
(`store.status() === 'authenticated' ? null : store.error()`); `signInRequested` mirrors it, so a
session that truly expires on `/credit` shows the public page (spec B1) and a failed attempt keeps
the login form.

**Why `showPublicCredit()` clears `error`.** The login form's error belongs to the attempt the
visitor just walked away from; without the reset, pressing **Sign in** again would show
"Invalid username or password." above an empty form.

- [ ] **Step 1: Write the failing store tests**

Append inside the outer `describe('SessionStore', ...)` of `frontend/src/app/stores/session.store.spec.ts`, after the last nested `describe('role (v207)', ...)` block (before the file's final `});`):

```ts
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
  });
```

Add the two imports this block needs at the top of the file (the existing `ApplicationRef` import stays as it is):

```ts
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
```

- [ ] **Step 2: Write the failing path test**

Create `frontend/src/app/workspaces/credit/credit-path.spec.ts`:

```ts
import { describe, expect, it } from 'vitest';

import { CREDIT_PATH, isCreditPath } from './credit-path';

describe('isCreditPath (v275, spec v274 B1)', () => {
  it('names the page path', () => {
    expect(CREDIT_PATH).toBe('/credit');
  });

  it.each(['/credit', '/credit/', '/credit?ref=cv', '/credit#contact', '/credit/?a=1#b'])('is true for %j', (url) => {
    expect(isCreditPath(url)).toBe(true);
  });

  it.each(['', '/', '/credits', '/credit/edit', '/app/credit', '/system', '/dashboard?next=/credit', 'credit'])(
    'is false for %j', (url) => {
      expect(isCreditPath(url)).toBe(false);
    },
  );
});
```

- [ ] **Step 3: Run the tests to verify they fail**

Run (from `frontend/`): `npx ng test --watch=false --include src/app/stores/session.store.spec.ts --include src/app/workspaces/credit/credit-path.spec.ts`
Expected: FAIL — `store.signInRequested is not a function` (and `beginSignIn`, `showPublicCredit`), and `./credit-path` does not resolve.

- [ ] **Step 4: Extend `SessionStore`**

In `frontend/src/app/stores/session.store.ts`:

1. In `interface SessionState`, after the `redirectTo` member, add:

```ts
  /**
   * v275 (spec v274 B1): the visitor on the public Credit page pressed
   * **Sign in**. While true, `App` shows the login form on `/credit`
   * instead of the public page. Cleared by a successful login, by
   * "About the author" (`showPublicCredit`), and when an *authenticated*
   * session expires -- not by the 401 a rejected password produces, or a
   * typo would throw the visitor back to the public page.
   */
  signInRequested: boolean;
```

2. In `const initial: SessionState`, after `redirectTo: null,` add `signInRequested: false,`.

3. In `login()`, the success line becomes:

```ts
        patchState(store, { ...fromIdentity(identity), submitting: false, signInRequested: false });
```

4. After `takeRedirect()` add the two methods:

```ts
    /**
     * v275 (spec v274 B1): **Sign in** on the public Credit page. Records
     * the page as the SR58 redirect -- replacing whatever `boot()` captured
     * -- and asks `App` for the login form; after sign-in the SR58 effect
     * lands the visitor back on the page, inside the shell.
     */
    beginSignIn(target: string): void {
      patchState(store, { redirectTo: target, signInRequested: true });
    },

    /**
     * v275: "About the author" on the login form -- the reverse of
     * `beginSignIn`. Forgets the redirect and the previous attempt's error,
     * so returning to the login form later starts clean.
     */
    showPublicCredit(): void {
      patchState(store, { redirectTo: null, signInRequested: false, error: null });
    },
```

5. In `expire()`, the `patchState` call gains one line, after the `error:` line:

```ts
        signInRequested: store.status() === 'authenticated' ? false : store.signInRequested(),
```

- [ ] **Step 5: Create the path helper**

Create `frontend/src/app/workspaces/credit/credit-path.ts`:

```ts
/** v275 (spec v274 B1): the one page an anonymous visitor may see. */
export const CREDIT_PATH = '/credit';

/**
 * True when a URL's path is the Credit page: `/credit`, with or without a
 * trailing slash, whatever its query or fragment. `App` reads it from
 * Angular's `Location` (base href already stripped) and the router's URL,
 * both of which start with '/'.
 */
export function isCreditPath(url: string): boolean {
  const path = url.split(/[?#]/)[0];
  return path === CREDIT_PATH || path === `${CREDIT_PATH}/`;
}
```

- [ ] **Step 6: Run the tests to verify they pass**

Run (from `frontend/`): `npx ng test --watch=false --include src/app/stores/session.store.spec.ts --include src/app/workspaces/credit/credit-path.spec.ts`
Expected: PASS, 0 failed — including every pre-existing `SessionStore` test (the new state member changes no existing behaviour).

Run (the source gates read every `workspaces/credit/*.ts`): `npx ng test --watch=false --include src/app/workspaces/workspace-consistency.spec.ts --include src/app/ui/all-sources.spec.ts`
Expected: PASS.

Run: `npx tsc --noEmit -p tsconfig.app.json` and `npm run lint`
Expected: both exit 0.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/stores/session.store.ts frontend/src/app/stores/session.store.spec.ts frontend/src/app/workspaces/credit/credit-path.ts frontend/src/app/workspaces/credit/credit-path.spec.ts
git commit -m "feat(v275): SessionStore sign-in switch and the /credit path helper

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-12b: The `sb-public-credit` layout

**Model:** sonnet — one presentational wrapper over an existing page, built from shared primitives under the workspace gates; the judgement is what it must *not* mount.

**Files:**
- Create: `frontend/src/app/workspaces/credit/public-credit.ts`
- Create: `frontend/src/app/workspaces/credit/public-credit.component.scss`
- Create: `frontend/src/app/workspaces/credit/public-credit.spec.ts`

**Interfaces:**
- Consumes: `CreditPage` (selector `sb-credit-page`, `mode = input<'app' | 'public'>('app')`, public `isAdmin`), `CREDIT_TITLE`, `EMPTY_TITLE` from `workspaces/credit/credit.ts` (V275-11b/11c); test id `cv-preview` (V275-11c); `Credit` from `api/models.ts` (V275-9); `SessionStore.beginSignIn`, `SessionStore.signInRequested`, `CREDIT_PATH` (V275-12); `viewportStub` (`ui/testing/viewport-stub.ts`, exists); `componentCss`, `ruleBody` (`ui/testing/component-css.ts`, exist).
- Produces: `PublicCredit`, selector `sb-public-credit`, no inputs (V275-13 renders it from `App`); test id `public-sign-in`.

The layout is the spec's "bare layout (site name, **Sign in** button) wrapping the same
`CreditPage`". The wordmark copies the shell top bar's two-tone "Bomeo Capital"
(`shell.component.scss` `.brand .word`) as a `<p>`: the workspace gate forbids `<h1>` in a
workspace file and `sb-page` draws the page's one heading. `CreditPage` owns its store
(`providers: [CreditStore]`), so mounting it here issues exactly one request, `GET /api/v1/credit`;
the CV preview is an `<iframe src>` from `sm` up, never an `HttpClient` call.

- [ ] **Step 1: Write the failing layout tests**

Create `frontend/src/app/workspaces/credit/public-credit.spec.ts`:

```ts
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { provideRouter } from '@angular/router';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { afterEach, describe, expect, it } from 'vitest';

import { errorInterceptor } from '../../api/interceptors';
import { Credit } from '../../api/models';
import { SessionStore } from '../../stores/session.store';
import { Viewport, ViewportService } from '../../ui/breakpoints';
import { componentCss, ruleBody } from '../../ui/testing/component-css';
import { viewportStub } from '../../ui/testing/viewport-stub';
import { CREDIT_TITLE, CreditPage, EMPTY_TITLE } from './credit';
import { PublicCredit } from './public-credit';

const URL = '/api/v1/credit';
const EMPTY: Credit = {
  name: null, headline: null, location: null, bio: null, email: null, phone: null, links: [],
  updated_at: null, cv: { has_cv: false, uploaded_at: null, size_bytes: null },
};
const FILLED: Credit = {
  ...EMPTY, name: 'Ada Example', headline: 'Quant developer', email: 'ada@example.com',
  updated_at: '2026-12-15T09:00:00+00:00',
  cv: { has_cv: true, uploaded_at: '2026-12-15T10:00:00+00:00', size_bytes: 120000 },
};

/** The shell's live parts (shell.html): none may exist for an anonymous visitor. */
const LIVE_PARTS = [
  'sb-tape', 'sb-live-dock', 'sb-live-strip', 'sb-live-sheet', 'sb-live-fold-strip', 'sb-live-edge-tab',
  'sb-regime-banner', 'sb-refresher-banner', 'sb-scan-progress', 'sb-load-bar', 'sb-command-palette',
  'sb-toast-host', 'sb-killswitch-chip', 'sb-alarm-chip', 'sb-voice-chip', 'sb-shock-pill',
  'sb-intraday-pill', 'sb-profile-menu', 'sb-read-only-badge', 'sb-phone-tab-bar', 'sb-more-sheet',
  'sb-tab-bar-editor', 'sb-breadcrumb', 'sb-section-tabs', 'router-outlet', 'nav.rail', 'aside.live-column',
];

let fixture: ComponentFixture<PublicCredit>;
let backend: HttpTestingController;
const el = () => fixture.nativeElement as HTMLElement;
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

async function settle(): Promise<void> {
  fixture.detectChanges();
  await tick();
  await fixture.whenStable();
  fixture.detectChanges();
}

async function mount(answer: Credit, viewport: Viewport = 'md'): Promise<void> {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(), provideRouter([]),
      provideHttpClient(withInterceptors([errorInterceptor])), provideHttpClientTesting(),
      { provide: ViewportService, useValue: viewportStub(viewport) },
    ],
  });
  fixture = TestBed.createComponent(PublicCredit);
  backend = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
  backend.expectOne(URL).flush(answer);
  await settle();
}

describe('PublicCredit (v275, spec v274 B1)', () => {
  afterEach(() => backend.verify());

  it('draws the wordmark and Sign in above the page, which keeps the one heading', async () => {
    await mount(FILLED);
    const brand = el().querySelector('.public-bar .public-brand')!;
    expect(brand.tagName).toBe('P');
    expect(brand.textContent!.replace(/\s+/g, ' ').trim()).toBe('Bomeo Capital');
    const signIn = el().querySelector<HTMLButtonElement>('[data-testid="public-sign-in"]')!;
    expect(signIn.tagName).toBe('BUTTON');
    expect(signIn.type).toBe('button');
    expect(signIn.textContent!.trim()).toBe('Sign in');
    expect(el().querySelector('main.public-main > sb-credit-page')).not.toBeNull();
    const headings = [...el().querySelectorAll('h1')];
    expect(headings.map((h) => h.textContent!.trim())).toEqual([CREDIT_TITLE]);
  });

  it('renders the page in public mode, so no admin control can appear', async () => {
    await mount(FILLED);
    const page = fixture.debugElement.query(By.directive(CreditPage)).componentInstance as CreditPage;
    expect(page.mode()).toBe('public');
    patchState(unprotected(TestBed.inject(SessionStore)), { status: 'authenticated', username: 'admin', role: 'admin' });
    expect(page.isAdmin()).toBe(false);
  });

  it("mounts none of the shell's live parts", async () => {
    await mount(FILLED);
    for (const selector of LIVE_PARTS) expect(el().querySelector(selector), selector).toBeNull();
  });

  it.each(['xs', 'md'] as const)('issues no request but GET /api/v1/credit at %s (the CV is an iframe src)', async (viewport) => {
    await mount(FILLED, viewport);
    expect(backend.match(() => true)).toEqual([]);
    expect(el().querySelector('[data-testid="cv-preview"]') === null).toBe(viewport === 'xs');
  });

  it('records /credit and asks for the login form on Sign in', async () => {
    await mount(FILLED);
    el().querySelector<HTMLButtonElement>('[data-testid="public-sign-in"]')!.click();
    const session = TestBed.inject(SessionStore);
    expect(session.signInRequested()).toBe(true);
    expect(session.takeRedirect()).toBe('/credit');
  });

  it('keeps Sign in as the one next step on an empty profile', async () => {
    await mount(EMPTY);
    expect(el().textContent).toContain(EMPTY_TITLE);
    expect(el().querySelector('[data-testid="public-sign-in"]')).not.toBeNull();
    expect(el().querySelector('[data-testid="credit-add-details"], [data-testid="credit-edit"]')).toBeNull();
  });
});

describe('PublicCredit styles (v275)', () => {
  it('wraps the bar instead of pushing the page wide, and lets the page shrink', () => {
    const css = componentCss('app/workspaces/credit/public-credit.ts');
    expect(ruleBody(css, '.public-bar')).toContain('flex-wrap: wrap;');
    expect(ruleBody(css, '.public-main')).toContain('min-width: 0;');
    expect(ruleBody(css, '.public-brand')).toContain('white-space: nowrap;');
  });
});
```

The styles test reads compiled CSS only and mounts nothing, so it sits in its own `describe`,
outside the `afterEach` that verifies the HTTP controller. The selectors `credit-add-details` /
`credit-edit` are V275-15's; asserting their absence is valid before they exist and stays
meaningful after.

- [ ] **Step 2: Run the tests to verify they fail**

Run (from `frontend/`): `npx ng test --watch=false --include src/app/workspaces/credit/public-credit.spec.ts`
Expected: FAIL — `./public-credit` does not resolve.

- [ ] **Step 3: Create the component**

Create `frontend/src/app/workspaces/credit/public-credit.ts`:

```ts
import { ChangeDetectionStrategy, Component, inject } from '@angular/core';

import { SessionStore } from '../../stores/session.store';
import { Button } from '../../ui/button';
import { CreditPage } from './credit';
import { CREDIT_PATH } from './credit-path';

/**
 * v275 (spec v274 B1): the logged-out frame around the Credit page.
 *
 * `App` renders this instead of the login form when an anonymous visitor is
 * on `/credit`. It holds the wordmark, **Sign in** and the same `CreditPage`
 * the shell routes to, in public mode -- and nothing else: no tape, dock,
 * banners, chips, toasts, palette or router outlet, so no authenticated
 * poll or event stream starts for a visitor with no session. The wordmark is
 * a paragraph, never a heading: `sb-page` draws the page's one `<h1>`.
 */
@Component({
  selector: 'sb-public-credit',
  imports: [Button, CreditPage],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './public-credit.component.scss',
  template: `
    <div class="public">
      <header class="public-bar">
        <p class="public-brand"><span>Bomeo</span>&ngsp;<span>Capital</span></p>
        <button sb-button variant="primary" type="button" data-testid="public-sign-in" (click)="signIn()">
          Sign in
        </button>
      </header>
      <main class="public-main">
        <sb-credit-page mode="public" />
      </main>
    </div>
  `,
})
export class PublicCredit {
  private readonly session = inject(SessionStore);

  protected signIn(): void {
    this.session.beginSignIn(CREDIT_PATH);
  }
}
```

- [ ] **Step 4: Create the stylesheet**

Create `frontend/src/app/workspaces/credit/public-credit.component.scss`:

```scss
@use 'sb' as *;

/* v275 (spec v274 B1): the logged-out frame. The bar wraps rather than
   pushing the page wide at 390; the main area pads like the shell's
   workspace (20, or 14 below 1440) and stops growing at 1920. */
.public {
  display: flex;
  flex-direction: column;
  min-height: 100vh;
}
.public-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-12);
  padding: var(--space-12) var(--space-20);
  background: var(--surface);
  border-bottom: 1px solid var(--border);
}
/* The shell's two-tone wordmark (shell.component.scss .brand .word). */
.public-brand {
  margin: 0;
  font-family: var(--font-sans);
  font-size: var(--text-body);
  font-weight: 700;
  letter-spacing: -0.02em;
  white-space: nowrap;
  color: var(--text);
}
.public-brand span:last-child {
  color: var(--accent);
  font-weight: 500;
}
.public-main {
  flex: 1;
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  padding: var(--space-20);
}
@include below-wide {
  .public-bar {
    padding: var(--space-12) var(--space-14);
  }
  .public-main {
    padding: var(--space-14);
  }
}
@include xl {
  .public-main {
    max-width: 1760px;
    margin-inline: auto;
  }
}
```

- [ ] **Step 5: Run the tests to verify they pass**

Run (from `frontend/`): `npx ng test --watch=false --include src/app/workspaces/credit/public-credit.spec.ts`
Expected: PASS, 0 failed.

Run the source gates that read every new `workspaces/credit/` file (no `<h1>`, `sb-button` for every button, no colour literal, mixins for media queries, a `styleUrl` beside the `.ts`, no px font size):
`npx ng test --watch=false --include src/app/workspaces/workspace-consistency.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/text-styles.spec.ts --include src/app/ui/all-sources.spec.ts`
Expected: PASS. `PAGE_ROUTES` is untouched: `PublicCredit` is not a routed page.

Run: `npx tsc --noEmit -p tsconfig.app.json` and `npm run lint`
Expected: both exit 0.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/credit/public-credit.ts frontend/src/app/workspaces/credit/public-credit.component.scss frontend/src/app/workspaces/credit/public-credit.spec.ts
git commit -m "feat(v275): sb-public-credit, the logged-out frame around CreditPage

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-13: `App`'s four-way branch and the unguarded `credit` route

**Model:** opus — the root auth gate and the first route without `authGuard`: a wrong branch either shows the shell to nobody or the public page to the wrong visitor, and the router/`Location` timing is subtle.

**Files:**
- Modify: `frontend/src/app/app.ts` (template branch, `onCredit`, router subscription)
- Create: `frontend/src/app/app.spec.ts`
- Modify: `frontend/src/app/app.routes.ts` (header comment; `credit` route above `ui`)
- Modify: `frontend/src/app/app.routes.spec.ts` (`configureStubbed(authenticated)`, unauthenticated comment, new `describe`)
- Modify: `frontend/src/app/workspaces/workspace-consistency.spec.ts` (`PAGE_ROUTES` gains `'credit/credit.ts'`)
- Modify: `frontend/src/app/shell/auth.guard.ts` (doc comment only)

**Interfaces:**
- Consumes: `SessionStore.signInRequested`, `beginSignIn`, `showPublicCredit` and `isCreditPath` (V275-12); `PublicCredit` (`sb-public-credit`, V275-12b); `CreditPage`, `CREDIT_TITLE`, `CREDIT_DESCRIPTION` (V275-11b); `"credit"` in `spa.WORKSPACES` (V275-8 — `tests/admin/test_spa_serving.py::test_every_angular_route_is_served_on_reload` reads `app.routes.ts`; if V275-8 has not merged, merge it first).
- Produces: route `{ path: 'credit', title: 'Credit', data: { subtitle: 'Who built this site, and how to reach them' }, loadComponent: CreditPage }` with **no `canMatch`**, directly above `ui` (so above `**`); `App.onCredit: Signal<boolean>` — the visitor's current path is `/credit`, read from Angular's `Location` at construction and again after every settled navigation (`NavigationEnd`, `NavigationCancel`, `NavigationError`). V275-13b and V275-14 rely on the route title `'Credit'` (nav.spec ties the rail label to it).

**How the branch reads the URL.** While anonymous, `App` renders no router outlet, but the router
still runs: its initial navigation to `/credit` succeeds because the route has no guard (the URL
stays), and a guarded path fails as today. `App` therefore cannot ask the outlet where it is. It
reads `Location.path()` (`@angular/common`) — in the browser that is the real path with
`APP_BASE_HREF` (`'/'`) stripped, so the dev server's `/app/` asset base does not matter; in tests
`provideLocationMocks()` makes it drivable, which the global `location` is not (jsdom ignores
`history.replaceState`, see `SessionStore.boot`). It re-reads after every navigation that
*settles*, not only `NavigationEnd`: a refused navigation (a back-button press to a guarded page
while anonymous) ends in `NavigationCancel`/`NavigationError`, and the router puts the old URL back,
so reading `Location` then keeps the view in step with the address bar.

**Branch table (spec B1).** authenticated → `sb-shell`; resolving → nothing; anonymous and
`onCredit()` and not `signInRequested()` → `sb-public-credit`; anonymous otherwise → `sb-login`.
After **Sign in** and a successful login, `signInRequested` is already `false` (V275-12) and the
existing SR58 effect consumes `redirectTo = '/credit'` and navigates there inside the shell. A
session expiring on `/credit` flips to anonymous with `signInRequested` `false`, so the public page
shows; elsewhere the login form, as today.

**Why route data uses literal strings.** `app.routes.ts` imports no workspace module (every page is
`loadComponent`/`loadChildren`); importing `CREDIT_TITLE` would make the route table depend on the
page module. `app.routes.spec.ts` asserts the strings equal `CREDIT_TITLE`/`CREDIT_DESCRIPTION`.
The route is **not** added to `app.routes.spec.ts`' `'mounts %s'` table: mounting the real
`CreditPage` there fires `GET /api/v1/credit` with no `HttpClient` provider. It gets its own
config-level tests, and stays out of the "route data readiness contract" list, which is for
guarded, resolver-backed workspaces only.

- [ ] **Step 1: Write the failing `App` spec**

Create `frontend/src/app/app.spec.ts`:

```ts
import { Location } from '@angular/common';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideLocationMocks } from '@angular/common/testing';
import { Component, provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, Routes, provideRouter } from '@angular/router';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { afterEach, describe, expect, it } from 'vitest';

import { errorInterceptor } from './api/interceptors';
import { App } from './app';
import { SessionStore } from './stores/session.store';

/* v275 (spec v274 B1): the first test of App's branch. App imports the whole
 * Shell, so its imports are swapped for three empty stand-ins with the same
 * selectors; what is asserted is which one renders. */
@Component({ selector: 'sb-shell', template: '' }) class StubShell {}
@Component({ selector: 'sb-login', template: '' }) class StubLogin {}
@Component({ selector: 'sb-public-credit', template: '' }) class StubPublicCredit {}
@Component({ template: '' }) class Blank {}

const ROUTES: Routes = [
  { path: 'credit', component: Blank },
  { path: 'trades', component: Blank },
  { path: 'locked', canMatch: [() => false], component: Blank },
];
const VIEWS = ['sb-shell', 'sb-login', 'sb-public-credit'];
type Status = 'unknown' | 'anonymous' | 'authenticated';

let fixture: ComponentFixture<App>;
const session = () => TestBed.inject(SessionStore);
const rendered = () => VIEWS.filter((tag) => (fixture.nativeElement as HTMLElement).querySelector(tag));

function setup(status: Status, path = '/'): void {
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(), provideRouter(ROUTES), provideLocationMocks(),
      provideHttpClient(withInterceptors([errorInterceptor])), provideHttpClientTesting(),
    ],
  });
  TestBed.overrideComponent(App, { set: { imports: [StubShell, StubLogin, StubPublicCredit] } });
  TestBed.inject(Location).go(path);
  patchState(unprotected(session()), status === 'authenticated'
    ? { status, username: 'admin', role: 'admin' }
    : { status, username: null, role: null });
  fixture = TestBed.createComponent(App);
  fixture.detectChanges();
}

async function settle(): Promise<void> {
  fixture.detectChanges();
  await fixture.whenStable();
  fixture.detectChanges();
}

/** Navigates and settles; a refused navigation is part of what is tested. */
async function go(url: string): Promise<void> {
  await TestBed.inject(Router).navigateByUrl(url).catch(() => false);
  await settle();
}

afterEach(() => TestBed.inject(HttpTestingController).verify());

describe('App, the auth gate (v275, spec v274 B1)', () => {
  it.each([
    { status: 'authenticated', path: '/credit', shows: ['sb-shell'] },
    { status: 'authenticated', path: '/trades', shows: ['sb-shell'] },
    { status: 'unknown', path: '/credit', shows: [] },
    { status: 'unknown', path: '/trades', shows: [] },
    { status: 'anonymous', path: '/credit', shows: ['sb-public-credit'] },
    { status: 'anonymous', path: '/credit?ref=cv', shows: ['sb-public-credit'] },
    { status: 'anonymous', path: '/trades', shows: ['sb-login'] },
    { status: 'anonymous', path: '/', shows: ['sb-login'] },
    { status: 'anonymous', path: '/credits', shows: ['sb-login'] },
  ] as const)('renders $shows for $status on $path', ({ status, path, shows }) => {
    setup(status, path);
    expect(rendered()).toEqual(shows);
  });

  it('exposes onCredit from the arrival path', () => {
    setup('anonymous', '/credit');
    expect(fixture.componentInstance.onCredit()).toBe(true);
  });

  it('swaps the public page for the login form on Sign in, and back on "About the author"', () => {
    setup('anonymous', '/credit');
    session().beginSignIn('/credit');
    fixture.detectChanges();
    expect(rendered()).toEqual(['sb-login']);
    session().showPublicCredit();
    fixture.detectChanges();
    expect(rendered()).toEqual(['sb-public-credit']);
  });

  it('follows navigation while anonymous: login on /trades, the public page on /credit', async () => {
    setup('anonymous', '/trades');
    expect(rendered()).toEqual(['sb-login']);
    await go('/credit');
    expect(fixture.componentInstance.onCredit()).toBe(true);
    expect(rendered()).toEqual(['sb-public-credit']);
    await go('/trades');
    expect(rendered()).toEqual(['sb-login']);
  });

  it('keeps the public page when a navigation away is refused', async () => {
    setup('anonymous', '/trades');
    await go('/credit');
    await go('/locked');
    expect(TestBed.inject(Location).path()).toBe('/credit');
    expect(rendered()).toEqual(['sb-public-credit']);
  });

  it('lands back on /credit inside the shell after Sign in and a successful login (SR58)', async () => {
    setup('anonymous', '/credit');
    session().beginSignIn('/credit');
    fixture.detectChanges();
    const done = session().login('admin', 'admin');
    TestBed.inject(HttpTestingController).expectOne('/api/v1/session')
      .flush({ authenticated: true, username: 'admin', role: 'admin' });
    await done;
    await settle();
    expect(rendered()).toEqual(['sb-shell']);
    expect(TestBed.inject(Router).url).toBe('/credit');
    expect(session().signInRequested()).toBe(false);
    expect(session().takeRedirect()).toBeNull();
  });

  it.each([
    ['/credit', ['sb-public-credit']],
    ['/trades', ['sb-login']],
  ] as const)('shows %s its own anonymous view when the session expires there', async (path, shows) => {
    setup('authenticated', '/');
    await go(path);
    session().expire();
    fixture.detectChanges();
    expect(rendered()).toEqual(shows);
  });
});
```

- [ ] **Step 2: Write the failing route tests**

In `frontend/src/app/app.routes.spec.ts`:

1. Add to the imports (after the `TradeDetail` import):

```ts
import { CREDIT_DESCRIPTION, CREDIT_TITLE, CreditPage } from './workspaces/credit/credit';
```

2. In `describe('routing, unauthenticated')`, the comment's sentence `With every route guarded there is nothing left to match, which is the intended outcome --` becomes:

```ts
    // the workspace chunk is never even fetched. With every route but
    // `credit` (v275) guarded there is nothing left to match here, which is
    // the intended outcome --
```

(the rest of the comment stays).

3. `configureStubbed` takes the session state, so the public route can be landed on anonymously:

```ts
function configureStubbed(authenticated = true) {
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideRouter(stubbed()),
      provideLocationMocks(),
      { provide: SessionStore, useValue: { isAuthenticated: () => authenticated, isAdmin: () => authenticated } },
    ],
  });
}
```

4. Append at the end of the file:

```ts
describe('the public Credit route (v275, spec v274 B1)', () => {
  const credit = () => routes.find((route) => route.path === 'credit');

  it('is the one lazy route with no guard', () => {
    const open = routes.filter((route) => (route.loadChildren || route.loadComponent) && !route.canMatch);
    expect(open.map((route) => route.path)).toEqual(['credit']);
    expect(credit()?.canActivate).toBeUndefined();
  });

  it('titles the page with the strings CreditPage hands sb-page, and loads CreditPage', async () => {
    expect(credit()?.title).toBe(CREDIT_TITLE);
    expect(credit()?.data?.['subtitle']).toBe(CREDIT_DESCRIPTION);
    expect(await credit()!.loadComponent!()).toBe(CreditPage);
  });

  it('sits above the gallery and the catch-all, so /credit is never swallowed', () => {
    const at = (path: string) => routes.findIndex((route) => route.path === path);
    expect(at('credit')).toBeGreaterThanOrEqual(0);
    expect(at('credit')).toBeLessThan(at('ui'));
    expect(at('credit')).toBeLessThan(at('**'));
  });

  it('matches for an anonymous visitor, while every workspace still refuses one', async () => {
    configureStubbed(false);
    expect(await land('/credit')).toEqual({ url: '/credit', paths: [undefined, 'credit'] });
    await expect(TestBed.inject(Router).navigateByUrl('/trades')).rejects.toThrow();
  });
});
```

In `frontend/src/app/workspaces/workspace-consistency.spec.ts`, `PAGE_ROUTES` gains one row after `'calendar/day/calendar-day.ts',` (the list is sorted, as `routeEntries()` returns it):

```ts
  'credit/credit.ts',
```

- [ ] **Step 3: Run the specs to verify they fail**

Run (from `frontend/`): `npx ng test --watch=false --include src/app/app.spec.ts --include src/app/app.routes.spec.ts --include src/app/workspaces/workspace-consistency.spec.ts`
Expected: FAIL — anonymous on `/credit` renders `sb-login`; `onCredit` is not a member of `App`; no `credit` route; `PAGE_ROUTES` lists a page the route table does not load.

- [ ] **Step 4: Rewrite `App`**

Replace `frontend/src/app/app.ts` with:

```ts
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
```

- [ ] **Step 5: Add the route**

In `frontend/src/app/app.routes.ts`, the header comment's paragraph

```ts
 * `canMatch` rather than `canActivate` on the guard: canMatch runs before
 * the loader, so an unauthenticated navigation never downloads the chunk.
```

gains one sentence:

```ts
 * `canMatch` rather than `canActivate` on the guard: canMatch runs before
 * the loader, so an unauthenticated navigation never downloads the chunk.
 * Every route is guarded except `credit` (v275), the public Credit page.
```

Directly above the `ui` route (`path: 'ui'`), insert:

```ts
  // v275 (spec v274 B1): the Credit page, the one route with no authGuard.
  // An anonymous visitor sees it through App's public branch -- there is no
  // outlet then; the route only has to match so the router keeps /credit --
  // and a signed-in one inside the shell, from the rail foot. Literal
  // strings rather than CREDIT_TITLE: this table imports no page module
  // (app.routes.spec asserts the two agree).
  {
    path: 'credit',
    title: 'Credit',
    data: { subtitle: 'Who built this site, and how to reach them' },
    loadComponent: () => import('./workspaces/credit/credit').then((m) => m.CreditPage),
  },
```

In `frontend/src/app/shell/auth.guard.ts`, the doc comment's first line `Protects all six workspace routes.` becomes:

```ts
 * Protects every workspace route except `credit` (v275), the one page an
 * anonymous visitor may see (App renders it outside the shell).
```

- [ ] **Step 6: Run the specs to verify they pass**

Run (from `frontend/`): `npx ng test --watch=false --include src/app/app.spec.ts --include src/app/app.routes.spec.ts --include src/app/workspaces/workspace-consistency.spec.ts --include src/app/shell/nav.spec.ts`
Expected: PASS, 0 failed. (`nav.spec.ts` is included unchanged: its "labels every destination" test reads route titles and must still pass with the extra route.)

Run (repo root): `python scripts/dev/testrun.py file tests/admin/test_spa_serving.py`
Expected: PASS — `test_every_angular_route_is_served_on_reload` finds `credit` in `spa.WORKSPACES` (V275-8).

Run (from `frontend/`): `npx tsc --noEmit -p tsconfig.app.json` and `npm run lint`
Expected: both exit 0.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/app.routes.ts frontend/src/app/app.routes.spec.ts frontend/src/app/workspaces/workspace-consistency.spec.ts frontend/src/app/shell/auth.guard.ts
git commit -m "feat(v275): /credit, the one route without authGuard

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
git add frontend/src/app/app.ts frontend/src/app/app.spec.ts
git commit -m "feat(v275): App renders sb-public-credit for an anonymous visitor on /credit

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-13b: "About the author" on the login form

**Model:** sonnet — one link and its handler on an existing form, plus the first spec of `Login`; behaviour fixed by spec B1 and V275-12's `showPublicCredit`.

**Files:**
- Modify: `frontend/src/app/shell/login/login.ts` (`RouterLink` import, `showCredit()`)
- Modify: `frontend/src/app/shell/login/login.html` (the link after the form)
- Modify: `frontend/src/app/shell/login/login.component.scss` (`.login` stacks two children; `.about`)
- Create: `frontend/src/app/shell/login/login.spec.ts`

**Interfaces:**
- Consumes: `SessionStore.showPublicCredit()`, `beginSignIn()`, `signInRequested` (V275-12); the unguarded `credit` route (V275-13; this spec declares its own `credit` test route, so it does not import the real table).
- Produces: `a.about` in `sb-login` (`routerLink="/credit"`, text **About the author**). Nothing later consumes it in code; the layout audit (V275-17/-20) sees it on the login view.

The link is a real `<a routerLink>`: a plain click navigates inside the app, and a middle-click or
Ctrl/Cmd-click opens `/credit` in a new tab, where the visitor arrives anonymous and gets the public
page anyway. Only a plain left click also calls `showPublicCredit()` (clear the redirect, the
sign-in request and the error): a modified click leaves this tab's login state as it was.
`RouterLink` does the navigation and its own modifier check; the component's `(click)` handler runs
alongside it on the same event, and the order of the two does not matter — `App` re-reads the path
when the navigation settles (V275-13), by which time the flag is already cleared.

`.login` is today a one-child grid (`place-items: center` on a `min-height: 100vh` box). With a
second child, the grid's two auto rows would share the full height and push the link to the bottom
half; `align-content: center` and a `gap` keep form and link together in the middle.

- [ ] **Step 1: Write the failing spec**

Create `frontend/src/app/shell/login/login.spec.ts`:

```ts
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideLocationMocks } from '@angular/common/testing';
import { Component, provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { errorInterceptor } from '../../api/interceptors';
import { SessionStore } from '../../stores/session.store';
import { componentCss, ruleBody } from '../../ui/testing/component-css';
import { Login } from './login';

/* v275 (spec v274 B1): the first spec of the login form. */
@Component({ template: '' }) class Blank {}

let fixture: ComponentFixture<Login>;
let backend: HttpTestingController;
const el = () => fixture.nativeElement as HTMLElement;
const about = () => el().querySelector<HTMLAnchorElement>('a.about')!;
const session = () => TestBed.inject(SessionStore);
const click = (init: MouseEventInit = {}) =>
  about().dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, button: 0, ...init }));

async function settle(): Promise<void> {
  fixture.detectChanges();
  await fixture.whenStable();
  fixture.detectChanges();
}

beforeEach(() => {
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideRouter([{ path: 'credit', component: Blank }]), provideLocationMocks(),
      provideHttpClient(withInterceptors([errorInterceptor])), provideHttpClientTesting(),
    ],
  });
  fixture = TestBed.createComponent(Login);
  backend = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
});

afterEach(() => backend.verify());

describe('Login: "About the author" (v275, spec v274 B1)', () => {
  it('offers the link after the form, inside the login page, pointing at /credit', () => {
    expect(about().textContent!.trim()).toBe('About the author');
    expect(about().getAttribute('href')).toBe('/credit');
    expect(about().parentElement!.matches('main.login')).toBe(true);
    expect(about().previousElementSibling!.matches('form')).toBe(true);
  });

  it('shows the public page on a plain click: forgets the request, the redirect and the error', async () => {
    session().beginSignIn('/credit');
    patchState(unprotected(session()), { error: 'Invalid username or password.' });
    click();
    await settle();
    expect(session().signInRequested()).toBe(false);
    expect(session().error()).toBeNull();
    expect(session().takeRedirect()).toBeNull();
    expect(TestBed.inject(Router).url).toBe('/credit');
  });

  it.each([{ ctrlKey: true }, { metaKey: true }, { shiftKey: true }, { button: 1 }])(
    'leaves this tab alone on a modified click %j (the new tab shows the page)', (init) => {
      session().beginSignIn('/credit');
      // jsdom would try to follow the href once RouterLink lets the click through.
      about().addEventListener('click', (event) => event.preventDefault());
      click(init);
      expect(session().signInRequested()).toBe(true);
      expect(session().takeRedirect()).toBe('/credit');
    },
  );

  it('keeps Sign in disabled until both fields are filled', () => {
    const submit = el().querySelector<HTMLButtonElement>('button[type="submit"]')!;
    expect(submit.textContent!.trim()).toBe('Sign in');
    expect(submit.disabled).toBe(true);
  });
});

describe('Login styles (v275)', () => {
  it('keeps the form and the link together in the middle of the page', () => {
    const css = componentCss('app/shell/login/login.ts');
    expect(ruleBody(css, '.login')).toContain('align-content: center;');
    expect(ruleBody(css, '.about')).toContain('min-height: var(--hit-min);');
  });
});
```

The styles test mounts nothing; it still runs after `beforeEach` mounted a fixture, and
`afterEach`'s `verify()` passes because the form issues no request until submitted.

- [ ] **Step 2: Run the spec to verify it fails**

Run (from `frontend/`): `npx ng test --watch=false --include src/app/shell/login/login.spec.ts`
Expected: FAIL — `a.about` does not exist (`Cannot read properties of null`), and `.login` has no `align-content`.

- [ ] **Step 3: Add the link**

`frontend/src/app/shell/login/login.ts`:

1. Add the import `import { RouterLink } from '@angular/router';` after the `@angular/core` import block.
2. `imports: [Button, TextInput]` becomes `imports: [Button, RouterLink, TextInput]`.
3. After `submit()`, add:

```ts
  /**
   * v275 (spec v274 B1): "About the author" -- back to the public Credit
   * page. RouterLink navigates; a plain left click also forgets the sign-in
   * request, the redirect and the last error (SessionStore.showPublicCredit).
   * A modified click opens a new tab and leaves this one as it was.
   */
  protected showCredit(event: MouseEvent): void {
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    this.session.showPublicCredit();
  }
```

`frontend/src/app/shell/login/login.html`: between `</form>` and `</main>` insert:

```html

  <!-- v275 (spec v274 B1): back to the public Credit page. A real link, so a
       new tab works; a plain click also clears the sign-in request. -->
  <a class="about" routerLink="/credit" (click)="showCredit($event)">About the author</a>
```

- [ ] **Step 4: Style it**

`frontend/src/app/shell/login/login.component.scss`, the `.login` rule becomes:

```scss
.login {
  display: grid;
  place-items: center;
  /* v275: two children now (the form, then "About the author"); without
     this the two auto rows would split the full height between them. */
  align-content: center;
  gap: var(--space-14);
  min-height: 100vh;
  padding: var(--space-20);
}
```

and append at the end of the file:

```scss
/* v275 (spec v274 B1): "About the author", under the form. Touch-sized;
   the accent says it is a link. */
.about {
  display: inline-flex;
  align-items: center;
  min-height: var(--hit-min);
  color: var(--accent);
  font-size: var(--text-table);
}
```

- [ ] **Step 5: Run the spec to verify it passes**

Run (from `frontend/`): `npx ng test --watch=false --include src/app/shell/login/login.spec.ts --include src/app/app.spec.ts`
Expected: PASS, 0 failed (`app.spec.ts` stubs `sb-login`, so it is unaffected; it is run to confirm).

Run: `npx ng test --watch=false --include src/app/ui/primitives.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/text-styles.spec.ts`
Expected: PASS (no colour literal, no px font size, no raw `<button>`).

Run: `npx tsc --noEmit -p tsconfig.app.json` and `npm run lint`
Expected: both exit 0.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/shell/login/login.ts frontend/src/app/shell/login/login.html frontend/src/app/shell/login/login.component.scss frontend/src/app/shell/login/login.spec.ts
git commit -m "feat(v275): About the author on the login form

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

