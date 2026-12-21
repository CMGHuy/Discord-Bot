# v279 — Public entry page and read-only demo, part 5: the entry page

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [`2026-12-21-v279-public-entry-and-read-only-demo-design.md`](../specs/2026-12-21-v279-public-entry-and-read-only-demo-design.md)

**Index:** [`_0-index.md`](2026-12-21-v279-public-entry-and-read-only-demo_0-index.md). Read it for the goal,
the global constraints, `## Parallelisation`, `## Handoff` and the task ledger. This part covers V279-15..V279-16b:
the shared public header and the entry page's content and layout. V279-17 (the demo states) and V279-18 (the `App`
gate, the login form's Back, `noindex`) continue in
[`_5b-entry-states.md`](2026-12-21-v279-public-entry-and-read-only-demo_5b-entry-states.md), split off for the
1500-line cap; the decisions below hold for both files.

Store contracts this part consumes (part 4, V279-12 and V279-12b; check with `git grep` before starting):
`SessionStore.demoAvailable()`, `ended()` (`'demo' | null`), `signInSource()` (`'entry' | null`),
`requestSignIn()`, `showEntry()`, `startDemo(target?: string | null): Promise<DemoStartResult>`,
`export type DemoStartResult = { ok: true } | { ok: false; reason: 'off' | 'limited' | 'failed'; retryAfterS: number | null }`,
`takeRedirect()`. A missing one is `BLOCKED:`, never rebuilt here.

Decisions this part takes from the code (the controller checks them in review):

- **Links to the entry page are plain `href="/"`, not `routerLink`.** While anonymous, `''` and `'**'` both
  redirect to the guarded `dashboard` (`app.routes.ts:29,191`), so a router navigation to `/` ends in
  `NavigationError` and the address bar stays where it was. A real page load works: the server redirects `/` to
  `/dashboard` (`swingbot/admin/app.py:316`), `spa.py` serves the SPA there, and the anonymous visitor sees the
  entry page after the same boot `GET /session` every load makes. "About the author" stays a `routerLink`
  (the `credit` route is unguarded).
- **"See the product" lives in `sb-public-credit`'s new `<footer>`**, not in `credit.ts`: `CreditPage` has no
  footer, and the public frame is the part only an anonymous visitor sees. `credit.ts` and `credit.spec.ts` are
  untouched.
- **The entry footer's version rides the boot `GET /session`** (partner, 2026-12-21). The rail's version comes
  from `GET /health` (`shell.ts:153`), which stays auth-guarded, and the entry page makes no other request
  (spec §1.1, §4). V279-16 builds the footer as About the author plus the paper line; V279-18b (part 5b) adds
  the version line from the anonymous body's `versions` (V279-6b).
- **The sample card's stop-to-target bar is drawn in `entry.ts`** (CSS on v277 tokens, `aria-hidden`), beside
  `sb-trade-plan-card` for the levels. v278's ladder prints Live R, which the entry page must not show.
- **Back on the login form is a `<button>`**, styled as the About link: it changes the view, not the address.

Frontend verification is the narrow run: `node frontend/scripts/ng-test.mjs frontend --include <spec>` from the
repository root. No task runs the full suite.

# Phase 5 — the entry page

### Task V279-15: Shared `sb-public-header`; Credit's Sign in secondary and "See the product"

**Model:** sonnet — one presentational component extracted from an existing one, with its specs moved; three widths on an existing page.

**Files:**
- Create: `frontend/src/app/workspaces/entry/public-header.ts`
- Create: `frontend/src/app/workspaces/entry/public-header.component.scss`
- Create: `frontend/src/app/workspaces/entry/public-header.spec.ts`
- Modify: `frontend/src/app/workspaces/credit/public-credit.ts`
- Modify: `frontend/src/app/workspaces/credit/public-credit.component.scss`
- Modify: `frontend/src/app/workspaces/credit/public-credit.spec.ts`

(`credit.ts` / `credit.spec.ts` stay as they are: `CreditPage` has no footer; see this part's header.)

**Interfaces:**
- Consumes: `Button` (`button[sb-button]`, inputs `variant`, `disabled`, `loading`; the host class is the variant
  name), `SessionStore.beginSignIn(target)` (v275), `CREDIT_PATH`.
- Produces: `PublicHeader` (`sb-public-header`, `frontend/src/app/workspaces/entry/public-header.ts`):
  `readonly signIn = output<void>()`; renders one `<header class="public-bar">` with the wordmark
  `<p class="public-brand"><a class="public-home" href="/" data-testid="public-home">` and **Sign in**
  `variant="secondary"`, `data-testid="public-sign-in"`. V279-16 mounts it on the entry page.

**Behaviour decided here:**
- The wordmark keeps its two tones and stays a paragraph; it gains a plain link to `/` (a real page load, see the
  part header), 44px tall on every pointer.
- Sign in changes from `primary` to `secondary` on Credit: the entry page's one primary is Open the demo, and
  Credit gains no demo button.
- `sb-public-credit` gains a `<footer class="public-foot">` with the text link **See the product** (`href="/"`,
  `data-testid="see-the-product"`), 44px tall, under `<main>`.
- Widths: the bar wraps (unchanged); at 390 the wordmark and Sign in share a row when they fit, else Sign in wraps
  under; the footer link is left-aligned with the main area's padding at every width.

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/app/workspaces/entry/public-header.spec.ts`:

```ts
import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { componentCss, ruleBody } from '../../ui/testing/component-css';
import { PublicHeader } from './public-header';

/* v279 spec §1.2.1: the bar the entry page and the public Credit page share. */
let fixture: ComponentFixture<PublicHeader>;
const el = () => fixture.nativeElement as HTMLElement;
const signInButton = () => el().querySelector<HTMLButtonElement>('[data-testid="public-sign-in"]')!;

beforeEach(() => {
  TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  fixture = TestBed.createComponent(PublicHeader);
  fixture.detectChanges();
});

describe('PublicHeader (v279 §1.2.1)', () => {
  it('is one header holding the wordmark paragraph, which links to /', () => {
    expect(el().querySelectorAll('header').length).toBe(1);
    const brand = el().querySelector('header.public-bar > .public-brand')!;
    expect(brand.tagName).toBe('P');
    const home = brand.querySelector<HTMLAnchorElement>('a.public-home')!;
    expect(home.getAttribute('href')).toBe('/');
    expect(home.hasAttribute('routerLink')).toBe(false);
    expect(home.textContent!.replace(/\s+/g, ' ').trim()).toBe('Bomeo Capital');
    expect(el().querySelector('h1, h2, h3, h4, h5, h6')).toBeNull();
  });

  it('draws Sign in as a secondary button, never a primary', () => {
    const button = signInButton();
    expect(button.tagName).toBe('BUTTON');
    expect(button.type).toBe('button');
    expect(button.textContent!.trim()).toBe('Sign in');
    expect(button.classList.contains('secondary')).toBe(true);
    expect(el().querySelector('.primary')).toBeNull();
  });

  it('emits signIn once per click', () => {
    let count = 0;
    fixture.componentInstance.signIn.subscribe(() => count++);
    signInButton().click();
    expect(count).toBe(1);
  });
});

describe('PublicHeader styles (v279, three widths)', () => {
  const css = componentCss('app/workspaces/entry/public-header.ts');

  it('wraps the bar instead of pushing the page wide at 390', () => {
    expect(ruleBody(css, '.public-bar')).toContain('flex-wrap: wrap;');
    expect(ruleBody(css, '.public-brand')).toContain('white-space: nowrap;');
  });

  it('keeps the wordmark link a 44px target', () => {
    const home = ruleBody(css, '.public-home');
    expect(home).toContain('min-height: var(--hit-min);');
    expect(home).toContain('display: inline-flex;');
  });
});
```

In `frontend/src/app/workspaces/credit/public-credit.spec.ts`, replace the first test of the
`describe('PublicCredit (v275, spec v274 B1)'` block and add two after it:

```ts
  it('draws the shared header above the page, which keeps the one heading', async () => {
    await mount(FILLED);
    expect(el().querySelector('.public > sb-public-header')).not.toBeNull();
    const brand = el().querySelector('sb-public-header .public-brand')!;
    expect(brand.tagName).toBe('P');
    expect(brand.textContent!.replace(/\s+/g, ' ').trim()).toBe('Bomeo Capital');
    const signIn = el().querySelector<HTMLButtonElement>('[data-testid="public-sign-in"]')!;
    expect(signIn.textContent!.trim()).toBe('Sign in');
    expect(el().querySelector('main.public-main > sb-credit-page')).not.toBeNull();
    const headings = [...el().querySelectorAll('h1')];
    expect(headings.map((h) => h.textContent!.trim())).toEqual([CREDIT_TITLE]);
  });

  it('has no primary button: Sign in is secondary and there is no demo button (v279 §1.2.1)', async () => {
    await mount(FILLED);
    const signIn = el().querySelector<HTMLButtonElement>('[data-testid="public-sign-in"]')!;
    expect(signIn.classList.contains('secondary')).toBe(true);
    expect(el().querySelector('sb-public-header .primary')).toBeNull();
    expect(el().textContent).not.toContain('Open the demo');
  });

  it('links back to the entry page from its footer: "See the product" (v279 §1.2.1)', async () => {
    await mount(FILLED);
    const link = el().querySelector<HTMLAnchorElement>('footer.public-foot > a[data-testid="see-the-product"]')!;
    expect(link.textContent!.trim()).toBe('See the product');
    expect(link.getAttribute('href')).toBe('/');
    expect(el().querySelector('.public > main + footer.public-foot')).not.toBeNull();
  });
```

And replace the `describe('PublicCredit styles (v275)'` block:

```ts
describe('PublicCredit styles (v275, v279)', () => {
  it('lets the page shrink and keeps the footer link a 44px target', () => {
    const css = componentCss('app/workspaces/credit/public-credit.ts');
    expect(ruleBody(css, '.public-main')).toContain('min-width: 0;');
    expect(ruleBody(css, '.public-product')).toContain('min-height: var(--hit-min);');
    // The bar's rules moved to sb-public-header (public-header.spec.ts).
    expect(ruleBody(css, '.public-bar')).toBe('');
  });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/entry/public-header.spec.ts`
Expected: FAIL — `Cannot find module './public-header'`.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/credit/public-credit.spec.ts`
Expected: FAIL — `sb-public-header` not found, no `.secondary` class, no `footer.public-foot`.

- [ ] **Step 3: Write the component and move Credit onto it**

Create `frontend/src/app/workspaces/entry/public-header.ts`:

```ts
import { ChangeDetectionStrategy, Component, output } from '@angular/core';

import { Button } from '../../ui/button';

/**
 * v279 (spec §1.2.1): the bar both public pages share -- the entry page and
 * the public Credit page.
 *
 * The wordmark is a paragraph, never a heading: each page draws its own one
 * `<h1>`. It holds a plain link to `/`, not a RouterLink: while anonymous
 * the router cannot reach `/` (its redirect lands on the guarded dashboard
 * and the navigation errors), so the link is a real page load, which the
 * server answers with the SPA and `App` with the entry page.
 *
 * Sign in is `secondary` on both pages, so neither has two primaries. What
 * it does is the page's business: the entry page keeps the deep link
 * (`requestSignIn`), Credit records `/credit` (`beginSignIn`).
 */
@Component({
  selector: 'sb-public-header',
  imports: [Button],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './public-header.component.scss',
  template: `
    <header class="public-bar">
      <p class="public-brand">
        <a class="public-home" href="/" data-testid="public-home"><span>Bomeo</span>&ngsp;<span>Capital</span></a>
      </p>
      <button sb-button variant="secondary" type="button" data-testid="public-sign-in" (click)="signIn.emit()">
        Sign in
      </button>
    </header>
  `,
})
export class PublicHeader {
  readonly signIn = output<void>();
}
```

Create `frontend/src/app/workspaces/entry/public-header.component.scss` (the bar's rules move here from
`public-credit.component.scss`, unchanged, plus the link):

```scss
@use 'sb' as *;

/* v279 (spec §1.2.1): the public bar, shared by the entry page and the public
   Credit page. It wraps rather than pushing the page wide at 390 and pads
   like the shell's workspace (20, or 14 below 1440). */
:host {
  display: block;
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
/* A 44px target on every pointer: the bar is the visitor's way home. */
.public-home {
  display: inline-flex;
  align-items: center;
  min-height: var(--hit-min);
  color: inherit;
  text-decoration: none;
}
.public-home:focus-visible {
  outline: 1px solid var(--accent);
  outline-offset: 2px;
}
@include below-wide {
  .public-bar {
    padding: var(--space-12) var(--space-14);
  }
}
```

The focus outline copies `button.component.scss` `:host(:focus-visible)` (1px `--accent`, offset 2px).

Replace the template and imports of `frontend/src/app/workspaces/credit/public-credit.ts`:

```ts
import { ChangeDetectionStrategy, Component, inject } from '@angular/core';

import { SessionStore } from '../../stores/session.store';
import { PublicHeader } from '../entry/public-header';
import { CreditPage } from './credit';
import { CREDIT_PATH } from './credit-path';

/**
 * v275 (spec v274 B1): the logged-out frame around the Credit page.
 *
 * `App` renders this instead of the login form when an anonymous visitor is
 * on `/credit`. It holds the shared public header (v279), the same
 * `CreditPage` the shell routes to, in public mode, and a footer link back
 * to the entry page -- and nothing else: no tape, dock, banners, chips,
 * toasts, palette or router outlet, so no authenticated poll or event
 * stream starts for a visitor with no session. `sb-page` draws the page's
 * one heading.
 */
@Component({
  selector: 'sb-public-credit',
  imports: [CreditPage, PublicHeader],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './public-credit.component.scss',
  template: `
    <div class="public">
      <sb-public-header (signIn)="signIn()" />
      <main class="public-main">
        <sb-credit-page mode="public" />
      </main>
      <footer class="public-foot">
        <a class="public-product" href="/" data-testid="see-the-product">See the product</a>
      </footer>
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

Replace `frontend/src/app/workspaces/credit/public-credit.component.scss`:

```scss
@use 'sb' as *;

/* v275 (spec v274 B1), v279: the logged-out frame. The bar is
   sb-public-header's; the main area pads like the shell's workspace (20, or
   14 below 1440) and stops growing at 1920; the footer pads the same. */
.public {
  display: flex;
  flex-direction: column;
  min-height: 100vh;
}
.public-main {
  flex: 1;
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  padding: var(--space-20);
}
.public-foot {
  padding: 0 var(--space-20) var(--space-20);
}
/* v279 (spec §1.2.1): the text link back to the entry page, touch-sized. */
.public-product {
  display: inline-flex;
  align-items: center;
  min-height: var(--hit-min);
  color: var(--accent);
  font-size: var(--text-table);
}
@include below-wide {
  .public-main {
    padding: var(--space-14);
  }
  .public-foot {
    padding: 0 var(--space-14) var(--space-14);
  }
}
@include xl {
  .public-main,
  .public-foot {
    max-width: 1760px;
    margin-inline: auto;
  }
}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/entry/public-header.spec.ts`
Expected: PASS (5 tests).

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/credit/public-credit.spec.ts`
Expected: PASS — the new tests and the unchanged ones (public mode, no live parts, only `GET /api/v1/credit`,
Sign in records `/credit`, empty profile).

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/app.spec.ts`
Expected: PASS (App stubs `sb-public-credit`, so nothing there changes).

Run: `cd frontend && npx eslint src/app/workspaces/entry src/app/workspaces/credit/public-credit.ts src/app/workspaces/credit/public-credit.spec.ts`
Expected: no problems.

- [ ] **Step 5: Check the three widths**

Build the SPA and run the anonymous audit of `/credit` (the only anonymous route the audit visits today):

Run: `cd frontend && npx ng build` then `node frontend/scripts/layout-audit.mjs --session anonymous --widths 390,768,1440`
Expected: no problem for `/credit [anonymous]` at any width; in the 390 shot the bar wraps cleanly and the footer link
sits under the page, in the 768 and 1440 shots the wordmark and Sign in share one row. Repeat with `--theme navy`.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/entry/public-header.ts frontend/src/app/workspaces/entry/public-header.component.scss \
  frontend/src/app/workspaces/entry/public-header.spec.ts frontend/src/app/workspaces/credit/public-credit.ts \
  frontend/src/app/workspaces/credit/public-credit.component.scss frontend/src/app/workspaces/credit/public-credit.spec.ts
git commit -m "feat(ui): shared public header, Credit's Sign in secondary and a link to the entry page (V279-15)"
```

### Task V279-16: `sb-entry`: content, sample plan card, architecture figure, demo off

**Model:** sonnet — a new static page from existing components and tokens, with a spec per region; three widths.

**Files:**
- Create: `frontend/src/app/workspaces/entry/entry.ts`
- Create: `frontend/src/app/workspaces/entry/entry.component.scss` (the frame; V279-16b fills it)
- Create: `frontend/src/app/workspaces/entry/entry.spec.ts`

**Interfaces:**
- Consumes: `PublicHeader` (`sb-public-header`, output `signIn`, V279-15); `PlanCard` (`sb-trade-plan-card`,
  `figures = input.required<PlanFigures>()`, `frontend/src/app/workspaces/trades/plan-card.ts`);
  `SessionStore.demoAvailable()`, `requestSignIn()`, `startDemo(target?: string | null)` (V279-12, V279-12b).
- Produces: `Entry` (`sb-entry`; V279-18 mounts it), `ENTRY_SAMPLE_PLAN`, `ARCHITECTURE_COMPONENTS`, `ENTRY_FACTS`
  (types as in the code below), and protected `start(target: string | null)`, whose body V279-17 rewrites.

**Behaviour decided here** (the template below is the contract; these are the calls it encodes):
- One `<header>` (`sb-public-header`), one `<main>` with the one `<h1>`, one `<footer>`; the page's one primary is
  Open the demo. The sample uses the invented symbol `SAMPLE` (six letters, so no US ticker) and `riskReward: null`,
  so the card prints no R:R line; nothing on the page prints P&L, R or a win rate.
- The figure is HTML, not SVG: `<figure>` whose `<figcaption>` holds one `<ol role="list">`.
- Demo off (`demoAvailable()` false): no Open the demo, no "Read-only" line, the fact rows are `<p>` text, and the
  lead ends with "Sign in from the top of the page."
- Header Sign in → `requestSignIn()` (keeps the deep link); About the author is `routerLink="/credit"` (unguarded);
  the footer's version line comes later, in V279-18b (this part's header). No `HttpClient`, `ApiClient` or data store is injected.
- Styles here are the frame only; V279-16b adds the regions and the three widths.

- [ ] **Step 1: Check what runs in production**

Run: `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose ps --format '{{.Service}}'"` (read-only,
standing permission).
Expected: `bot`, `admin`, `refresher` and the database. If not (v276's dispatcher once deployed), make
`ARCHITECTURE_COMPONENTS` and the figure test below match what runs.

- [ ] **Step 2: Write the failing tests**

Create `frontend/src/app/workspaces/entry/entry.spec.ts`:

```ts
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideLocationMocks } from '@angular/common/testing';
import { Component, provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { afterEach, describe, expect, it } from 'vitest';

import { errorInterceptor } from '../../api/interceptors';
import { SessionStore } from '../../stores/session.store';
import { ARCHITECTURE_COMPONENTS, ENTRY_FACTS, ENTRY_SAMPLE_PLAN, Entry } from './entry';

/* v279 spec §1.2: the entry page an anonymous visitor sees at any URL but /credit. */
@Component({ template: '' }) class Blank {}

/** The shell's live parts (shell.html): none may exist for an anonymous visitor. */
const LIVE_PARTS = [
  'sb-tape', 'sb-live-dock', 'sb-live-strip', 'sb-live-sheet', 'sb-live-fold-strip', 'sb-live-edge-tab',
  'sb-regime-banner', 'sb-refresher-banner', 'sb-scan-progress', 'sb-load-bar', 'sb-command-palette',
  'sb-toast-host', 'sb-killswitch-chip', 'sb-alarm-chip', 'sb-voice-chip', 'sb-shock-pill',
  'sb-intraday-pill', 'sb-profile-menu', 'sb-read-only-badge', 'sb-phone-tab-bar', 'sb-more-sheet',
  'sb-tab-bar-editor', 'sb-breadcrumb', 'sb-section-tabs', 'router-outlet', 'nav.rail', 'aside.live-column',
];
const DEMO_URL = '/api/v1/session/demo';
const MINTED = {
  authenticated: true, username: 'demo', role: 'viewer', demo: true, demo_expires_at: '2026-12-21T18:00:00+00:00',
};

let fixture: ComponentFixture<Entry>;
let backend: HttpTestingController;
const el = () => fixture.nativeElement as HTMLElement;
const text = (node: Element | null) => node!.textContent!.replace(/\s+/g, ' ').trim();
const session = () => TestBed.inject(SessionStore);

async function settle(): Promise<void> {
  fixture.detectChanges();
  await fixture.whenStable();
  fixture.detectChanges();
}

async function mount(available = true): Promise<void> {
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(), provideRouter([{ path: 'credit', component: Blank }]), provideLocationMocks(),
      provideHttpClient(withInterceptors([errorInterceptor])), provideHttpClientTesting(),
    ],
  });
  patchState(unprotected(TestBed.inject(SessionStore)), {
    status: 'anonymous', username: null, role: null, demoAvailable: available,
  });
  fixture = TestBed.createComponent(Entry);
  backend = TestBed.inject(HttpTestingController);
  await settle();
}

afterEach(() => backend.verify());

describe('Entry: structure and copy (v279 §1.2)', () => {
  it('is one header, one main with the one h1, one footer', async () => {
    await mount();
    expect(el().querySelectorAll('header').length).toBe(1);
    expect(el().querySelectorAll('main').length).toBe(1);
    expect(el().querySelectorAll('footer').length).toBe(1);
    expect([...el().querySelectorAll('h1')].map(text)).toEqual(['Swing-trade research desk']);
    expect(el().querySelector('main h1')).not.toBeNull();
  });

  it('says what it does and what it is not, names the stack, and offers the demo', async () => {
    await mount();
    const lead = el().querySelector('.lead')!;
    expect(text(lead.querySelector('.what'))).toContain('trade plans, alerts and paper trades');
    expect(text(lead.querySelector('.what'))).toContain('It places no real orders.');
    expect(text(lead.querySelector('.stack'))).toBe('Python · Angular · PostgreSQL · Docker');
    const open = el().querySelector<HTMLButtonElement>('[data-testid="entry-open-demo"]')!;
    expect(text(open)).toBe('Open the demo');
    expect(open.classList.contains('primary')).toBe(true);
    expect(el().querySelectorAll('.primary').length).toBe(1);
    expect(text(el().querySelector('.cta-note'))).toBe('Read-only. No sign-up. Ends after eight hours.');
  });

  it('draws the sample plan from its constant, labelled Sample, with no P&L, R or win rate', async () => {
    await mount();
    const sample = el().querySelector('[data-testid="entry-sample"]')!;
    expect(text(sample.querySelector('.sample-label'))).toBe('Sample');
    expect(text(sample.querySelector('.sample-symbol'))).toContain(ENTRY_SAMPLE_PLAN.symbol);
    expect(sample.querySelector('sb-trade-plan-card')).not.toBeNull();
    expect(text(sample.querySelector('tr[data-level="Entry"] .price'))).toBe('48.20');
    expect(text(sample.querySelector('.sample-reason'))).toBe(ENTRY_SAMPLE_PLAN.reason);
    expect(sample.querySelector('.sample-bar')!.getAttribute('aria-hidden')).toBe('true');
    expect(sample.querySelector('.rr-line')).toBeNull();
    expect(text(sample)).not.toMatch(/P&L|win rate|\bR:R\b|\d+(\.\d+)?R\b/i);
  });

  it('figure: one ordered list of the running components, each with its technology', async () => {
    await mount();
    const items = [...el().querySelectorAll('figure.architecture > figcaption > ol.components > li')];
    expect(items.map((li) => text(li.querySelector('.component-name')))).toEqual(
      ARCHITECTURE_COMPONENTS.map((c) => c.name));
    expect(items.every((li) => text(li.querySelector('.component-tech')) !== '')).toBe(true);
    expect(ARCHITECTURE_COMPONENTS.map((c) => c.name)).toEqual([
      'Scanner and Discord bot', 'PostgreSQL', 'Admin API and this web app', 'Refresher', 'Docker on one VM',
    ]);
    expect(el().querySelector('figure svg')).toBeNull();
  });

  it('lists the three facts as buttons naming the page each opens', async () => {
    await mount();
    const rows = [...el().querySelectorAll<HTMLButtonElement>('button[data-testid="entry-fact"]')];
    expect(rows.map((row) => text(row.querySelector('span')))).toEqual(ENTRY_FACTS.map((f) => f.text));
    expect(rows.every((row) => row.querySelector('.arrow')!.getAttribute('aria-hidden') === 'true')).toBe(true);
    expect(rows.map((row) => row.dataset['target'])).toEqual(['/trades', '/insights/research', '/risk']);
    expect(rows.every((row) => row.type === 'button')).toBe(true);
    expect(el().textContent).not.toMatch(/\d+(\.\d+)?\s?%\s?(win|of trades)/i);
  });

  it('footer: About the author, and the paper line', async () => {
    await mount();
    const about = el().querySelector<HTMLAnchorElement>('footer.entry-foot a.entry-about')!;
    expect(text(about)).toBe('About the author');
    expect(about.getAttribute('href')).toBe('/credit');
    expect(text(el().querySelector('.entry-paper'))).toBe('Paper trading only. Nothing here is financial advice.');
  });
});

describe('Entry: demo off (v279 §1.2, demo_available false)', () => {
  it('drops the demo button and its line, keeps the facts as text, ends the lead with the sign-in hint', async () => {
    await mount(false);
    expect(el().querySelector('[data-testid="entry-open-demo"]')).toBeNull();
    expect(el().querySelector('.cta-note')).toBeNull();
    expect(el().querySelectorAll('button[data-testid="entry-fact"]').length).toBe(0);
    expect([...el().querySelectorAll('p[data-testid="entry-fact"]')].map(text)).toEqual(ENTRY_FACTS.map((f) => f.text));
    expect(text(el().querySelector('.lead')!.lastElementChild)).toBe('Sign in from the top of the page.');
    expect(el().querySelector('[data-testid="public-sign-in"]')).not.toBeNull();
  });
});

describe('Entry: requests and live parts (v279 §1.1)', () => {
  it.each([true, false])('issues no request of its own and mounts no live part (demo %s)', async (available) => {
    await mount(available);
    expect(backend.match(() => true)).toEqual([]);
    for (const selector of LIVE_PARTS) expect(el().querySelector(selector), selector).toBeNull();
  });

  it('reads none of its content from the API: no client, no data store in the source', () => {
    const source = readFileSync(join(process.cwd(), 'src/app/workspaces/entry/entry.ts'), 'utf8');
    expect(source).not.toMatch(/HttpClient|ApiClient|inject\((?!SessionStore)\w*Store\)/);
  });
});

describe('Entry: ways in (v279 §1.1)', () => {
  it('Sign in asks for the login form from the entry page', async () => {
    await mount();
    el().querySelector<HTMLButtonElement>('[data-testid="public-sign-in"]')!.click();
    expect(session().signInRequested()).toBe(true);
    expect(session().signInSource()).toBe('entry');
  });

  it('Open the demo mints a demo session', async () => {
    await mount();
    el().querySelector<HTMLButtonElement>('[data-testid="entry-open-demo"]')!.click();
    backend.expectOne((r) => r.method === 'POST' && r.url === DEMO_URL).flush(MINTED);
    await settle();
    expect(session().isAuthenticated()).toBe(true);
  });

  it('a fact row mints a demo session and lands on its page', async () => {
    await mount();
    el().querySelector<HTMLButtonElement>('button[data-target="/risk"]')!.click();
    backend.expectOne((r) => r.method === 'POST' && r.url === DEMO_URL).flush(MINTED);
    await settle();
    expect(session().takeRedirect()).toBe('/risk');
  });
});

```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/entry/entry.spec.ts`
Expected: FAIL — `Cannot find module './entry'`.

- [ ] **Step 4: Write the page**

Create `frontend/src/app/workspaces/entry/entry.ts`:

```ts
import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { RouterLink } from '@angular/router';

import { SessionStore } from '../../stores/session.store';
import { Button } from '../../ui/button';
import { PlanCard, PlanFigures } from '../trades/plan-card';
import { PublicHeader } from './public-header';

/** v279 §1.2.3: the one sample plan, invented and never API data. */
export const ENTRY_SAMPLE_PLAN: {
  label: 'Sample'; symbol: string; name: string; reason: string; figures: PlanFigures;
} = {
  label: 'Sample',
  symbol: 'SAMPLE',
  name: 'Example Industries',
  reason: 'Pulled back to a support level that three methods agree on.',
  figures: {
    direction: 'long', status: 'PENDING', entryType: 'limit',
    trigger: null, entry: 48.2, riskStop: 46.9, stopLoss: 46.9, workingStop: null,
    target1: 51.4, target2: 53.8, acceptance: null, riskReward: null,
    riskPerShare: null, rewardPerShare: null, orderLine: null,
  },
};

/** v279 §1.2.4: what runs in production; undeployed parts join when they run. */
export const ARCHITECTURE_COMPONENTS: readonly { name: string; tech: string }[] = [
  { name: 'Scanner and Discord bot', tech: 'Python · discord.py · pandas' },
  { name: 'PostgreSQL', tech: 'SQL · Alembic' },
  { name: 'Admin API and this web app', tech: 'Flask · Angular' },
  { name: 'Refresher', tech: 'Python' },
  { name: 'Docker on one VM', tech: 'Behind a Cloudflare tunnel' },
];

/** v279 §1.2.5: three facts, each opening its page in a new demo. */
export const ENTRY_FACTS: readonly { text: string; target: string }[] = [
  { text: 'Every alert is a plan with entry, stop and target', target: '/trades' },
  { text: 'Every strategy is backtested before it alerts', target: '/insights/research' },
  { text: 'Risk is capped per trade and across the book', target: '/risk' },
];

const ENTRY_WHAT =
  'It scans a stock and ETF watchlist for support and resistance setups that several methods confirm, ' +
  'and turns them into trade plans, alerts and paper trades. It places no real orders.';

/** Where the entry sits on the stop-to-target bar, as a CSS percentage. */
function entryAt(f: PlanFigures): string {
  const stop = f.riskStop ?? 0;
  const target = f.target2 ?? f.target1 ?? 0;
  const at = target === stop ? 0 : ((f.entry ?? stop) - stop) / (target - stop);
  return `${Math.round(at * 1000) / 10}%`;
}

/**
 * v279 (spec §1.1, §1.2): the entry page. A bare public layout like
 * `sb-public-credit`: no live part of the shell, no request of its own;
 * the boot `GET /session` already said whether the demo is available.
 */
@Component({
  selector: 'sb-entry',
  imports: [Button, PlanCard, PublicHeader, RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  styleUrl: './entry.component.scss',
  template: `
    <div class="entry">
      <sb-public-header (signIn)="signIn()" />
      <main class="entry-main">
        <div class="intro">
          <section class="lead" aria-labelledby="entry-title">
            <h1 id="entry-title">Swing-trade research desk</h1>
            <p class="what">{{ what }}</p>
            <p class="stack">Python · Angular · PostgreSQL · Docker</p>
            @if (available()) {
              <div class="cta">
                <button sb-button variant="primary" type="button" data-testid="entry-open-demo" (click)="start(null)">
                  Open the demo
                </button>
                <p class="cta-note">Read-only. No sign-up. Ends after eight hours.</p>
              </div>
            } @else {
              <p class="sign-in-hint">Sign in from the top of the page.</p>
            }
          </section>
          <section class="sample" aria-labelledby="entry-sample" data-testid="entry-sample">
            <p class="sample-label" id="entry-sample">{{ sample.label }}</p>
            <p class="sample-symbol">{{ sample.symbol }} <span class="sample-name">{{ sample.name }}</span></p>
            <div class="sample-bar" aria-hidden="true" [style.--entry-at]="barEntry">
              <span class="bar-line"></span>
              <span class="bar-label bar-stop">Stop</span>
              <span class="bar-label bar-entry">Entry</span>
              <span class="bar-label bar-target">Target</span>
            </div>
            <sb-trade-plan-card [figures]="sample.figures" />
            <p class="sample-reason">{{ sample.reason }}</p>
          </section>
        </div>
        <section class="built" aria-labelledby="entry-built">
          <h2 id="entry-built">How it is built</h2>
          <figure class="architecture">
            <figcaption>
              <ol class="components" role="list">
                @for (part of components; track part.name) {
                  <li class="component">
                    <span class="component-name">{{ part.name }}</span>
                    <span class="component-tech">{{ part.tech }}</span>
                  </li>
                }
              </ol>
            </figcaption>
          </figure>
        </section>
        <section class="facts" aria-label="What every trade plan carries">
          <ul class="fact-list" role="list">
            @for (fact of facts; track fact.target) {
              <li>
                @if (available()) {
                  <button type="button" class="fact" data-testid="entry-fact" [attr.data-target]="fact.target"
                          (click)="start(fact.target)">
                    <span>{{ fact.text }}</span><span class="arrow" aria-hidden="true">→</span>
                  </button>
                } @else {
                  <p class="fact fact-text" data-testid="entry-fact">{{ fact.text }}</p>
                }
              </li>
            }
          </ul>
        </section>
      </main>
      <footer class="entry-foot">
        <a class="entry-about" routerLink="/credit">About the author</a>
        <p class="entry-paper">Paper trading only. Nothing here is financial advice.</p>
      </footer>
    </div>
  `,
})
export class Entry {
  private readonly session = inject(SessionStore);

  protected readonly available = this.session.demoAvailable;
  protected readonly what = ENTRY_WHAT;
  protected readonly sample = ENTRY_SAMPLE_PLAN;
  protected readonly barEntry = entryAt(ENTRY_SAMPLE_PLAN.figures);
  protected readonly components = ARCHITECTURE_COMPONENTS;
  protected readonly facts = ENTRY_FACTS;

  protected signIn(): void {
    this.session.requestSignIn();
  }

  /** A demo landing on `target` or the deep link; V279-17 adds the states. */
  protected start(target: string | null): void {
    void this.session.startDemo(target);
  }
}
```

Create `frontend/src/app/workspaces/entry/entry.component.scss` (the frame only; V279-16b replaces it whole):

```scss
@use 'sb' as *;

/* v279 (spec §1.2): the page frame. V279-16b adds the regions and the three widths. */
.entry {
  display: flex;
  flex-direction: column;
  min-height: 100vh;
}
.entry-main {
  flex: 1;
  box-sizing: border-box;
  width: 100%;
  max-width: 1200px;
  min-width: 0;
  margin-inline: auto;
  padding: var(--space-24) var(--space-20);
}
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/entry/entry.spec.ts`
Expected: PASS (13 tests).

Run: `cd frontend && npx eslint src/app/workspaces/entry`
Expected: no problems.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/entry/entry.ts frontend/src/app/workspaces/entry/entry.component.scss \
  frontend/src/app/workspaces/entry/entry.spec.ts
git commit -m "feat(ui): the public entry page: lead, sample plan, architecture figure, demo off (V279-16)"
```

### Task V279-16b: Entry page styles at three widths

**Model:** sonnet — one stylesheet over a template that exists, pinned by compiled-CSS specs; three widths.

**Files:**
- Modify: `frontend/src/app/workspaces/entry/entry.component.scss`
- Modify: `frontend/src/app/workspaces/entry/entry.spec.ts`

**Interfaces:**
- Consumes: V279-16's template classes: `.entry`, `.entry-main`, `.intro`, `.lead`, `.what`, `.stack`, `.cta`,
  `.cta-note`, `.sign-in-hint`, `.sample`, `.sample-label`, `.sample-symbol`, `.sample-name`, `.sample-bar`,
  `.bar-line`, `.bar-label`, `.bar-stop`, `.bar-entry`, `.bar-target`, `.sample-reason`, `.built`, `.architecture`,
  `.components`, `.component`, `.component-name`, `.component-tech`, `.facts`, `.fact-list`, `.fact`, `.arrow`,
  `.entry-foot`, `.entry-about`, `.entry-paper`; the `--entry-at` custom property bound on `.sample-bar`.
- Produces: no new symbol. V279-17 adds its state rules to this file; V279-23 audits it.

**Behaviour decided here (spec §1.2 Widths, `ui-design.md`):**
- Phone (< 640): one column; Open the demo full width; the sample full width above the figure; the figure a
  stacked list of boxes; the fact rows and the footer link 44px tall.
- Tablet (640–1023): the sample under the lead, 32rem wide; the figure one row of boxes on a CSS grid with a 1px
  connector between neighbours (`::after` with empty content, so a screen reader still reads one list).
- Desktop (≥ 1024): the sample beside the lead (`minmax(0, 1fr) minmax(0, 26rem)`).
- Text capped at 72ch, the page at 1200px; colours are tokens only, so `contrast.spec.ts` covers both themes.

- [ ] **Step 1: Write the failing tests**

Add to `frontend/src/app/workspaces/entry/entry.spec.ts` the import
`import { componentCss, ruleBody } from '../../ui/testing/component-css';` and, at the end of the file:

```ts
describe('Entry styles (v279, three widths)', () => {
  const css = componentCss('app/workspaces/entry/entry.ts');

  it('caps text at 72ch and the page at 1200px', () => {
    expect(ruleBody(css, '.entry-main')).toContain('max-width: 1200px;');
    expect(ruleBody(css, '.lead')).toContain('max-width: 72ch;');
    expect(ruleBody(css, '.fact-list')).toContain('max-width: 72ch;');
  });

  it('keeps the fact rows and the footer link 44px targets', () => {
    expect(ruleBody(css, '.fact')).toContain('min-height: var(--hit-min);');
    expect(ruleBody(css, '.entry-about')).toContain('min-height: var(--hit-min);');
  });

  it('stacks the figure below 640 and lays it out as connected boxes from 640', () => {
    expect(ruleBody(css, '.components')).toContain('flex-direction: column;');
    expect(css).toMatch(/@media \(min-width: 640px\)\s*\{[\s\S]*?\.components\s*\{[^}]*display: grid;/);
    expect(css).toMatch(/@media \(min-width: 640px\)\s*\{[\s\S]*?\.component:not\(:last-child\)::after\s*\{[^}]*content: "";/);
  });

  it('puts the sample beside the lead from 1024 and makes the main button full width below 640', () => {
    expect(css).toMatch(/@media \(min-width: 1024px\)\s*\{[\s\S]*?\.intro\s*\{[^}]*grid-template-columns:/);
    expect(css).toMatch(/@media \(max-width: 639px\)\s*\{[\s\S]*?\.cta button\s*\{[^}]*width: 100%;/);
  });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/entry/entry.spec.ts`
Expected: FAIL — the four style tests (no `.lead`, `.fact`, `.components` rules, no media blocks); the 13 others pass.

- [ ] **Step 3: Write the stylesheet**

Replace `frontend/src/app/workspaces/entry/entry.component.scss` whole:

```scss
@use 'sb' as *;

/* v279 (spec §1.2): phone one column; 640-1023 the sample under the lead;
   from 1024 the sample beside it. Text 72ch, the page 1200px. */
.entry {
  display: flex;
  flex-direction: column;
  min-height: 100vh;
}
.entry-main {
  flex: 1;
  box-sizing: border-box;
  width: 100%;
  max-width: 1200px;
  min-width: 0;
  margin-inline: auto;
  padding: var(--space-24) var(--space-20);
  display: flex;
  flex-direction: column;
  gap: var(--space-24);
}
.intro {
  display: grid;
  gap: var(--space-24);
}
.lead {
  max-width: 72ch;
  display: flex;
  flex-direction: column;
  gap: var(--space-12);
}
.lead h1 {
  margin: 0;
  font-size: var(--text-hero);
  letter-spacing: -0.02em;
}
.what,
.stack,
.cta-note,
.sign-in-hint {
  margin: 0;
}
.stack,
.cta-note {
  color: var(--text-muted);
  font-size: var(--text-table);
}
.cta {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--space-8);
}
.sample {
  display: flex;
  flex-direction: column;
  gap: var(--space-8);
  min-width: 0;
}
.sample-label {
  margin: 0;
  color: var(--text-muted);
  font-size: var(--text-micro);
  text-transform: uppercase;
  letter-spacing: 0.14em;
}
.sample-symbol {
  margin: 0;
  font-family: var(--font-mono);
  font-weight: 700;
}
.sample-name {
  color: var(--text-muted);
  font-family: var(--font-sans);
  font-weight: 400;
}
.sample-reason {
  margin: 0;
  color: var(--text-secondary);
  font-size: var(--text-table);
}
/* The stop-to-target bar: the loss side up to the entry, the gain side after. */
.sample-bar {
  position: relative;
  height: calc(var(--space-20) + 6px);
}
.bar-line {
  position: absolute;
  inset: 0 0 auto;
  height: 6px;
  border-radius: 3px;
  background: linear-gradient(to right, var(--neg) 0 var(--entry-at), var(--pos) var(--entry-at) 100%);
}
.bar-label {
  position: absolute;
  bottom: 0;
  color: var(--text-muted);
  font-size: var(--text-micro);
}
.bar-stop { left: 0; }
.bar-entry { left: var(--entry-at); transform: translateX(-50%); }
.bar-target { right: 0; }
.built h2 {
  margin: 0 0 var(--space-12);
  font-size: var(--text-title);
}
.architecture {
  margin: 0;
}
.components {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: var(--space-12);
}
.component {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  padding: var(--space-12);
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--panel-radius);
  overflow-wrap: anywhere;
}
.component-name {
  font-weight: 600;
}
.component-tech {
  color: var(--text-muted);
  font-size: var(--text-table);
}
.fact-list {
  max-width: 72ch;
  margin: 0;
  padding: 0;
  list-style: none;
}
.fact {
  box-sizing: border-box;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-12);
  width: 100%;
  min-height: var(--hit-min);
  margin: 0;
  padding: var(--space-8) 0;
  border: 0;
  border-bottom: 1px solid var(--border);
  background: none;
  color: var(--text);
  font: inherit;
  text-align: start;
}
button.fact {
  cursor: pointer;
}
button.fact:hover .arrow,
button.fact:focus-visible .arrow {
  color: var(--accent);
}
button.fact:focus-visible {
  outline: 1px solid var(--accent);
  outline-offset: 2px;
}
.arrow {
  color: var(--text-muted);
}
.entry-foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-12);
  padding: var(--space-12) var(--space-20);
  border-top: 1px solid var(--border);
}
.entry-about {
  display: inline-flex;
  align-items: center;
  min-height: var(--hit-min);
  color: var(--accent);
  font-size: var(--text-table);
}
.entry-paper {
  margin: 0;
  color: var(--text-muted);
  font-size: var(--text-table);
}
@include phone {
  .entry-main {
    padding: var(--space-20) var(--space-14);
  }
  .cta {
    align-items: stretch;
  }
  .cta button {
    width: 100%;
  }
  .entry-foot {
    padding: var(--space-12) var(--space-14);
  }
}
@include tablet-up {
  .components {
    display: grid;
    grid-auto-flow: column;
    grid-auto-columns: minmax(0, 1fr);
  }
  /* One connector between neighbours, across the grid gap. */
  .component:not(:last-child)::after {
    content: "";
    position: absolute;
    top: 50%;
    right: calc(-1 * var(--space-12) - 1px);
    width: var(--space-12);
    border-top: 1px solid var(--border-strong);
  }
}
@include tablet-only {
  .sample {
    max-width: 32rem;
  }
}
@include desktop-up {
  .intro {
    grid-template-columns: minmax(0, 1fr) minmax(0, 26rem);
    align-items: start;
  }
}
```

If v277 renamed a token used here (`--surface`, `--border`, `--border-strong`, `--text-secondary`, `--pos`,
`--neg`, `--text-hero`), take the name `public-credit.component.scss` and `plan-card.component.scss` use on `main`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/entry/entry.spec.ts`
Expected: PASS (17 tests). If a style regex misses only because Sass printed a media query differently, print the
compiled CSS once in a scratch test, match the printed form, and delete the scratch line.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/contrast.spec.ts`
Expected: PASS (tokens only, so both themes stay covered).

- [ ] **Step 5: Check the three widths**

`App` mounts `sb-entry` only from V279-18, so look at it now through a temporary swap: in `app.ts`, replace
`<sb-login />` with `<sb-entry />` (and add `Entry` to `imports`), run `cd frontend && npx ng serve`, open the app
signed out at 390, 768 and 1440 in both themes. Expected: at 390 one column, Open the demo full width, the figure a
stacked list; at 768 the sample under the lead and the figure one row of connected boxes with no overflow; at 1440
the sample beside the lead. Revert the swap (`git diff --quiet frontend/src/app/app.ts` exits 0). The full audit is
V279-23.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/entry/entry.component.scss frontend/src/app/workspaces/entry/entry.spec.ts
git commit -m "feat(ui): entry page layout at phone, tablet and desktop widths (V279-16b)"
```

