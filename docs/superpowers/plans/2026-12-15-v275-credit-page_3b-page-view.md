# v275 — Credit page, part 3b: the `CreditPage` read view

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-15-v274-credit-page-and-guide-nav-design.md](../specs/2026-12-15-v274-credit-page-and-guide-nav-design.md) — B2, B6 (rendering rules), "Widths and the layout gate" and "Brief-time corrections" (which wins).
**Index:** [2026-12-15-v275-credit-page_0-index.md](2026-12-15-v275-credit-page_0-index.md) — Global Constraints (exact copy, breakpoints, response shape), Parallelisation, the task ledger and `## Handoff` live there and bind every task below.
**Part 3:** [2026-12-15-v275-credit-page_3-client-page.md](2026-12-15-v275-credit-page_3-client-page.md) — its "Shared facts" (narrow test command, source-scanning gates) apply here too.

Tasks V275-11b and V275-11c: the ledger's V275-11 page half, split out of part 3
for the 20 KB task cap and the 1500-line file cap. V275-11b builds `CreditPage`
with its states, the identity and contact cards and the two-column grid;
V275-11c fills the CV card (preview iframe from tablet width, Download / Open
links, upload date). Both run after V275-11 (`CreditStore`, `credit-links.ts`),
in order: 11c edits the three files 11b creates.

---

# Phase 3 — Client and read view (continued)

### Task V275-11b: `CreditPage`: states, identity and contact cards

**Model:** sonnet — one page component over an existing store, built from shared primitives (`sb-page`, `sb-async`, `sb-panel`) under the workspace gates; the judgement is the three-width grid.

**Files:**
- Create: `frontend/src/app/workspaces/credit/credit.ts`
- Create: `frontend/src/app/workspaces/credit/credit.component.scss`
- Create: `frontend/src/app/workspaces/credit/credit.spec.ts`

**Interfaces:**
- Consumes: V275-11 `CreditStore` (`credit`, `loading`, `error`, `load()`), `isEmptyCredit`, `credit-links.ts` (`safeHttpsUrl`, `mailtoHref`, `telHref`, `loadErrorMessage`); V275-9 `Credit`; existing `SessionStore.isAdmin` (`stores/session.store.ts`), `Async` + `asyncInputs` (`ui/async.ts`), `Panel` (`ui/layout.ts`), `Page` (`ui/page.ts`), `viewportStub` (`ui/testing/viewport-stub.ts`).
- Produces (V275-11c/-12/-13/-15/-16 rely on these):
  - `CreditPage`, selector `sb-credit-page`, `providers: [CreditStore]`, loads on construction; `mode = input<'app' | 'public'>('app')`; public `readonly isAdmin: Signal<boolean>` = `mode() === 'app' && session.isAdmin()`.
  - Exported `CREDIT_TITLE = 'Credit'`, `CREDIT_DESCRIPTION = 'Who built this site, and how to reach them'`, `EMPTY_TITLE = 'This page has not been filled in yet'` — the page passes title and description to `sb-page` itself, so the public layout (no route) titles it the same as the routed page will (V275-13's route data uses the same strings).
  - Test ids `credit-identity`, `credit-contact`, `credit-cv`; wrapper `.credit-grid` (class `split` when an identity or contact card exists); about column `.credit-about` (V275-15 puts Edit and its form there). The CV card's content is V275-11c's.
  - Spec helpers in `credit.spec.ts` that V275-11c (and V275-15/-16) extend: `start(opts)`, `mount(answer, opts)`, `settle()`, `q()`, `text()`, fixtures `EMPTY`, `FILLED`, `UPLOADED`.

Layout (Global Constraints): one column below `md` (identity, contact, CV); from `md` (`@include desktop-up`) two equal columns, identity + contact left, CV right. Links reach `--hit-min` (44 px on touch). Long emails/URLs wrap with `overflow-wrap: anywhere`. The admin's "Add your details" CTA is V275-15's; here every role sees `EMPTY_TITLE`.

- [ ] **Step 1: Write the failing page tests**

Create `frontend/src/app/workspaces/credit/credit.spec.ts`:

```ts
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, TestRequest, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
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
import { CREDIT_DESCRIPTION, CreditPage, EMPTY_TITLE } from './credit';

const URL = '/api/v1/credit';
const UPLOADED = '2026-12-15T10:00:00+00:00';
const EMPTY: Credit = {
  name: null, headline: null, location: null, bio: null, email: null, phone: null, links: [],
  updated_at: null, cv: { has_cv: false, uploaded_at: null, size_bytes: null },
};
const FILLED: Credit = {
  name: 'Ada Example', headline: 'Quant developer', location: 'Berlin', bio: 'Line one\nLine two',
  email: 'ada.example.with.a.long.address@example-domain.com', phone: '+49 (151) 123-45',
  links: [
    { label: 'GitHub', url: 'https://github.com/ada' },
    { label: 'Old site', url: 'http://old.example' },
    { label: 'Bad', url: 'javascript:alert(1)' },
  ],
  updated_at: '2026-12-15T09:00:00+00:00',
  cv: { has_cv: true, uploaded_at: UPLOADED, size_bytes: 120000 },
};
const NO_CV = { has_cv: false, uploaded_at: null, size_bytes: null };
const failure = (code: string, status: number) =>
  [{ error: { code, message: code } }, { status, statusText: 'Error' }] as const;

let fixture: ComponentFixture<CreditPage>;
let backend: HttpTestingController;
const el = () => fixture.nativeElement as HTMLElement;
const q = <T extends Element = HTMLElement>(selector: string) => el().querySelector<T>(selector);
const text = (selector: string) => q(selector)?.textContent?.replace(/\s+/g, ' ').trim() ?? null;
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
async function settle(): Promise<void> {
  fixture.detectChanges();
  await tick();
  await fixture.whenStable();
  fixture.detectChanges();
}

interface MountOptions { viewport?: Viewport; mode?: 'app' | 'public'; role?: 'admin' | 'viewer' }

/** Mounts the page and returns its one GET, unanswered. */
function start(opts: MountOptions = {}): TestRequest {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(), provideRouter([]),
      provideHttpClient(withInterceptors([errorInterceptor])), provideHttpClientTesting(),
      { provide: ViewportService, useValue: viewportStub(opts.viewport ?? 'md') },
    ],
  });
  if (opts.role) {
    patchState(unprotected(TestBed.inject(SessionStore)), { status: 'authenticated', username: 'u', role: opts.role });
  }
  fixture = TestBed.createComponent(CreditPage);
  if (opts.mode) fixture.componentRef.setInput('mode', opts.mode);
  backend = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
  return backend.expectOne(URL);
}

async function mount(answer: Credit | readonly [string, number], opts: MountOptions = {}): Promise<void> {
  const req = start(opts);
  if (Array.isArray(answer)) req.flush(...failure(answer[0], answer[1]));
  else req.flush(answer);
  await settle();
}

afterEach(() => backend.verify());

describe('CreditPage: states (spec v274 B2)', () => {
  it('titles itself without a route, and shows a skeleton while the profile loads', async () => {
    const req = start();
    await settle();
    expect(text('h1')).toBe('Credit');
    expect(el().textContent).toContain(CREDIT_DESCRIPTION);
    expect(q('sb-async')!.getAttribute('aria-busy')).toBe('true');
    expect(q('[data-testid="credit-identity"]')).toBeNull();
    req.flush(FILLED);
    await settle();
    expect(q('[data-testid="credit-identity"]')).not.toBeNull();
  });

  it("says the page couldn't load, and Retry asks again", async () => {
    await mount(['unavailable', 503]);
    expect(text('sb-async [role="alert"]')).toContain("Couldn't load this page");
    q<HTMLButtonElement>('sb-async button.retry')!.click();
    backend.expectOne(URL).flush(FILLED);
    await settle();
    expect(text('.credit-name')).toBe('Ada Example');
  });

  it('names the request budget on a 429', async () => {
    await mount(['rate_limited', 429]);
    expect(text('sb-async [role="alert"]')).toContain('Too many requests — try again in a minute');
  });

  it('shows an empty profile as not filled in, with no cards', async () => {
    await mount(EMPTY);
    expect(el().textContent).toContain(EMPTY_TITLE);
    expect(q('[data-testid="credit-cv"]')).toBeNull();
  });
});

describe('CreditPage: identity and contact', () => {
  it('shows name, headline, location and the bio with its line breaks', async () => {
    await mount(FILLED);
    expect(text('[data-testid="credit-identity"] h2')).toBe('Ada Example');
    expect(text('.credit-headline')).toBe('Quant developer');
    expect(text('.credit-location')).toBe('Berlin');
    expect(q('.credit-bio')!.textContent).toBe('Line one\nLine two');
  });

  it('renders profile text as text, never as markup', async () => {
    await mount({ ...FILLED, name: '<b>Ada</b>' });
    expect(q('.credit-name b')).toBeNull();
    expect(text('.credit-name')).toBe('<b>Ada</b>');
  });

  it('links email and phone, and opens only https links in a new tab with a hidden suffix', async () => {
    await mount(FILLED);
    const links = [...el().querySelectorAll<HTMLAnchorElement>('[data-testid="credit-contact"] a')];
    expect(links.map((a) => a.getAttribute('href'))).toEqual([
      'mailto:ada.example.with.a.long.address@example-domain.com', 'tel:+4915112345', 'https://github.com/ada',
    ]);
    const github = links[2];
    expect(github.getAttribute('target')).toBe('_blank');
    expect(github.getAttribute('rel')).toBe('noopener noreferrer');
    expect(github.querySelector('.sr-only')!.textContent).toBe(' (opens in new tab)');
    expect(text('[data-testid="credit-contact"] .credit-url')).toBe('https://github.com/ada');
    expect(el().textContent).not.toContain('Old site');
    expect(el().textContent).not.toContain('javascript');
  });

  it('hides an entirely empty contact card, keeping the identity column', async () => {
    await mount({ ...FILLED, email: null, phone: null, links: [{ label: 'Bad', url: 'http://x.example' }] });
    expect(q('[data-testid="credit-contact"]')).toBeNull();
    expect(q('.credit-grid')!.classList).toContain('split');
  });

  it('puts the CV card alone in one column when there is no identity or contact', async () => {
    await mount({ ...EMPTY, cv: FILLED.cv });
    expect(q('.credit-about')).toBeNull();
    expect(q('[data-testid="credit-cv"]')).not.toBeNull();
    expect(q('.credit-grid')!.classList).not.toContain('split');
  });

  it('says no CV has been uploaded', async () => {
    await mount({ ...FILLED, cv: NO_CV });
    expect(text('[data-testid="credit-cv"] .cv-none')).toBe('No CV uploaded yet');
  });
});

describe('CreditPage: who may edit', () => {
  it.each([
    { role: 'admin' as const, mode: 'app' as const, admin: true },
    { role: 'admin' as const, mode: 'public' as const, admin: false },
    { role: 'viewer' as const, mode: 'app' as const, admin: false },
    { role: undefined, mode: 'public' as const, admin: false },
  ])('$role in $mode mode: isAdmin $admin', async ({ role, mode, admin }) => {
    await mount(FILLED, { role, mode });
    expect(fixture.componentInstance.isAdmin()).toBe(admin);
  });
});

describe('CreditPage: styles (spec v274 B2, Widths)', () => {
  const css = componentCss('app/workspaces/credit/credit.ts', 'sb-credit-page');

  it('keeps bio line breaks and wraps long names, emails and URLs', () => {
    expect(ruleBody(css, '.credit-bio')).toContain('white-space: pre-line;');
    for (const selector of ['.credit-name', '.credit-bio', '.credit-contact a', '.credit-url']) {
      expect(ruleBody(css, selector), selector).toContain('overflow-wrap: anywhere;');
    }
  });

  it('gives every contact link at least the touch hit size', () => {
    expect(ruleBody(css, '.credit-contact a')).toContain('min-height: var(--hit-min);');
  });

  it('splits into two columns only from desktop width', () => {
    expect(ruleBody(css, '.credit-grid')).toContain('grid-template-columns: minmax(0, 1fr);');
    expect(css).toMatch(/@media \(min-width: 1024px\)\s*\{\s*\.credit-grid\.split\s*\{\s*grid-template-columns: minmax\(0, 1fr\) minmax\(0, 1fr\);/);
  });
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/credit/credit.spec.ts`
Expected: FAIL — `./credit` does not exist.

- [ ] **Step 3: Write the page**

Create `frontend/src/app/workspaces/credit/credit.ts`:

```ts
import { ChangeDetectionStrategy, Component, computed, inject, input } from '@angular/core';

import { CreditStore, isEmptyCredit } from '../../stores/credit.store';
import { SessionStore } from '../../stores/session.store';
import { Async, asyncInputs } from '../../ui/async';
import { Panel } from '../../ui/layout';
import { Page } from '../../ui/page';
import { loadErrorMessage, mailtoHref, safeHttpsUrl, telHref } from './credit-links';

export const CREDIT_TITLE = 'Credit';
export const CREDIT_DESCRIPTION = 'Who built this site, and how to reach them';
export const EMPTY_TITLE = 'This page has not been filled in yet';

/** One line of the contact card; `note` is a link's URL, shown under its label. */
interface ContactItem {
  label: string;
  href: string;
  external: boolean;
  note: string | null;
}

/**
 * The Credit page (spec v274 Part B): who built the site and how to reach
 * them. One component for both homes -- the routed page inside the shell
 * (`mode="app"`) and the logged-out layout (`sb-public-credit`, `mode="public"`)
 * -- so the two can never drift.
 *
 * Profile text reaches the DOM only through interpolation, never innerHTML;
 * link hrefs only through safeHttpsUrl (B6).
 */
@Component({
  selector: 'sb-credit-page',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Async, Page, Panel],
  providers: [CreditStore],
  template: `
    <sb-page [heading]="title" [description]="description">
      <div page-primary class="credit">
        <sb-async
          [loading]="view().loading" [error]="view().error" [empty]="view().empty" [stale]="view().stale"
          emptyReason="no-data-yet" [emptyTitle]="emptyTitle" shape="panel" (retry)="store.load()"
        >
          @if (store.credit(); as credit) {
            <div class="credit-grid" [class.split]="hasAbout()">
              @if (hasAbout()) {
                <div class="credit-about">
                  @if (hasIdentity()) {
                    <sb-panel data-testid="credit-identity">
                      @if (credit.name) { <h2 class="credit-name">{{ credit.name }}</h2> }
                      @if (credit.headline) { <p class="credit-headline">{{ credit.headline }}</p> }
                      @if (credit.location) { <p class="credit-location">{{ credit.location }}</p> }
                      @if (credit.bio) { <p class="credit-bio">{{ credit.bio }}</p> }
                    </sb-panel>
                  }
                  @if (contact().length) {
                    <sb-panel heading="Contact" data-testid="credit-contact">
                      <ul class="credit-contact">
                        @for (item of contact(); track $index) {
                          <li>
                            @if (item.external) {
                              <a [href]="item.href" target="_blank" rel="noopener noreferrer">{{ item.label }}<span class="sr-only"> (opens in new tab)</span></a>
                            } @else {
                              <a [href]="item.href">{{ item.label }}</a>
                            }
                            @if (item.note) { <span class="credit-url">{{ item.note }}</span> }
                          </li>
                        }
                      </ul>
                    </sb-panel>
                  }
                </div>
              }
              <sb-panel heading="CV" data-testid="credit-cv">
                @if (!credit.cv.has_cv) {
                  <p class="cv-none">No CV uploaded yet</p>
                }
              </sb-panel>
            </div>
          }
        </sb-async>
      </div>
    </sb-page>
  `,
  styleUrl: './credit.component.scss',
})
export class CreditPage {
  /** `public`: rendered by sb-public-credit for a logged-out visitor; never
   *  shows an admin control, whoever the session store says is signed in. */
  readonly mode = input<'app' | 'public'>('app');

  protected readonly store = inject(CreditStore);
  private readonly session = inject(SessionStore);

  readonly isAdmin = computed(() => this.mode() === 'app' && this.session.isAdmin());

  protected readonly title = CREDIT_TITLE;
  protected readonly description = CREDIT_DESCRIPTION;
  protected readonly emptyTitle = EMPTY_TITLE;

  protected readonly view = computed(() => asyncInputs(
    { data: this.store.credit, loading: this.store.loading, error: () => loadErrorMessage(this.store.error()) },
    { isEmpty: isEmptyCredit },
  ));

  protected readonly hasIdentity = computed(() => {
    const credit = this.store.credit();
    return !!(credit?.name || credit?.headline || credit?.location || credit?.bio);
  });

  protected readonly contact = computed<ContactItem[]>(() => {
    const credit = this.store.credit();
    if (!credit) return [];
    const items: ContactItem[] = [];
    if (credit.email) items.push({ label: credit.email, href: mailtoHref(credit.email), external: false, note: null });
    if (credit.phone) items.push({ label: credit.phone, href: telHref(credit.phone), external: false, note: null });
    for (const link of credit.links) {
      const href = safeHttpsUrl(link.url);
      if (href) items.push({ label: link.label, href, external: true, note: href });
    }
    return items;
  });

  protected readonly hasAbout = computed(() => this.hasIdentity() || this.contact().length > 0);

  constructor() {
    this.store.load();
  }
}
```

- [ ] **Step 4: Style it**

Create `frontend/src/app/workspaces/credit/credit.component.scss`:

```scss
@use 'sb' as *;

/* v275 (spec v274 B2): one column below md -- identity, contact, CV; from md
   two equal columns, identity and contact left, the CV right. minmax(0, 1fr)
   lets a long address shrink its column instead of pushing the page wide. */
.credit-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-16);
  align-items: start;
}
@include desktop-up {
  .credit-grid.split {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  }
}
.credit-about {
  display: grid;
  gap: var(--space-16);
  min-width: 0;
}
.credit-name {
  margin: 0 0 var(--space-4);
  overflow-wrap: anywhere;
}
.credit-headline,
.credit-location {
  margin: 0 0 var(--space-4);
  color: var(--text-secondary);
  overflow-wrap: anywhere;
}
.credit-bio {
  margin: var(--space-8) 0 0;
  white-space: pre-line;
  overflow-wrap: anywhere;
}
.credit-contact {
  display: grid;
  gap: var(--space-8);
  margin: 0;
  padding: 0;
  list-style: none;
}
.credit-contact a {
  display: inline-flex;
  align-items: center;
  max-width: 100%;
  min-height: var(--hit-min);
  color: var(--accent);
  overflow-wrap: anywhere;
}
.credit-url {
  display: block;
  color: var(--text-secondary);
  font-size: var(--text-chip);
  overflow-wrap: anywhere;
}
.cv-none {
  margin: 0;
  color: var(--text-secondary);
}
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  margin: -1px;
  padding: 0;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}
```

- [ ] **Step 5: Run the page spec and every gate that reads workspace sources**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/credit/credit.spec.ts`
Expected: PASS, `0 failed`.

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/workspace-consistency.spec.ts --include src/app/ui/async-coverage.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/text-styles.spec.ts --include src/app/ui/headings.spec.ts --include src/app/ui/money-colour.spec.ts --include src/app/ui/all-sources.spec.ts`
Expected: PASS. Here they check: no `<h1>` in the page (sb-page draws it), `sb-panel` used, `[stale]=` bound on the `sb-async`, `emptyReason` and `shape` present, no raw `<button>`/`<input>`, no colour literal, breakpoints only through `desktop-up`, no px font size. `PAGE_ROUTES` is untouched: the page is not routed until V275-13.

If `headings.spec.ts` flags `.credit-name`, leave its size to the global `h2`: do not add a `font-size` to it.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/credit/credit.ts frontend/src/app/workspaces/credit/credit.component.scss frontend/src/app/workspaces/credit/credit.spec.ts
git commit -m "feat(v275): Credit page -- states, identity and contact cards" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-11c: `CreditPage`: the CV card (preview, links, upload date)

**Model:** sonnet — one card added to an existing page; the judgement is the phone cut-off and trusting the iframe's resource URL only because it is built from a constant path.

**Files:**
- Modify: `frontend/src/app/workspaces/credit/credit.ts` (imports; the CV panel's body; three members)
- Modify: `frontend/src/app/workspaces/credit/credit.component.scss` (CV rules after `.credit-url`; `.cv-none` margin)
- Modify: `frontend/src/app/workspaces/credit/credit.spec.ts` (one import; two `describe` blocks at the end)

**Interfaces:**
- Consumes: V275-11b `CreditPage` and its spec helpers (`start`, `mount`, `q`, `text`, `FILLED`, `UPLOADED`, `NO_CV`); V275-11 `CreditStore.cvSrc`; V275-9 `CREDIT_CV_DOWNLOAD_URL`; existing `ViewportService.isPhone` (`ui/breakpoints.ts`), `date()` (`ui/format.ts`), `DomSanitizer` (`@angular/platform-browser`).
- Produces (V275-16 and the layout audit rely on these): test ids `cv-preview` (an `<iframe title="CV preview">`, only when `ViewportService.isPhone()` is false), `cv-download` (`<a href="/api/v1/credit/cv?download=1" download>Download CV</a>`), `cv-open` (`<a target="_blank" rel="noopener">` to `CreditStore.cvSrc()`, text "Open in new tab" + visually hidden " (opens in new tab)"); `.cv-actions` wrapper (V275-16 puts **Upload new CV** beside it); `.cv-updated` "Updated <date()>".

Spec B2: from `sm` (≥ 640, tablet included) an inline preview `width: 100%; max-width: 100%; height: clamp(480px, 75vh, 1000px)`, never wider than its card, actions below it; on a phone no iframe (mobile PDF embedding is unreliable and traps scrolling), actions only. Actions are real links. The preview URL carries `?v=<uploaded_at>` (from `cvSrc`), so a replaced CV is a new URL and the iframe reloads.

- [ ] **Step 1: Write the failing CV tests**

In `frontend/src/app/workspaces/credit/credit.spec.ts`, add below the `viewportStub` import:

```ts
import { date } from '../../ui/format';
```

Append at the end of the file:

```ts
describe('CreditPage: the CV card (spec v274 B2)', () => {
  it('previews the CV from tablet width, with download and open links and the upload date', async () => {
    await mount(FILLED, { viewport: 'sm' });
    const frame = q<HTMLIFrameElement>('[data-testid="cv-preview"]')!;
    expect(frame.tagName).toBe('IFRAME');
    expect(frame.getAttribute('title')).toBe('CV preview');
    expect(frame.getAttribute('src')).toBe(`/api/v1/credit/cv?v=${encodeURIComponent(UPLOADED)}`);
    const download = q<HTMLAnchorElement>('[data-testid="cv-download"]')!;
    expect(download.getAttribute('href')).toBe('/api/v1/credit/cv?download=1');
    expect(download.hasAttribute('download')).toBe(true);
    expect(download.textContent!.trim()).toBe('Download CV');
    const open = q<HTMLAnchorElement>('[data-testid="cv-open"]')!;
    expect(open.getAttribute('href')).toBe(`/api/v1/credit/cv?v=${encodeURIComponent(UPLOADED)}`);
    expect(open.getAttribute('target')).toBe('_blank');
    expect(open.getAttribute('rel')).toBe('noopener');
    expect(open.textContent).toBe('Open in new tab (opens in new tab)');
    expect(text('.cv-updated')).toBe(`Updated ${date(UPLOADED)}`);
  });

  it('keeps the preview on desktop, inside the CV card', async () => {
    await mount(FILLED, { viewport: 'lg' });
    expect(q('[data-testid="credit-cv"] iframe[title="CV preview"]')).not.toBeNull();
  });

  it('shows no iframe on a phone, only the two links', async () => {
    await mount(FILLED, { viewport: 'xs' });
    expect(q('iframe')).toBeNull();
    expect(q('[data-testid="cv-download"]')).not.toBeNull();
    expect(q('[data-testid="cv-open"]')).not.toBeNull();
    expect(text('.cv-updated')).toBe(`Updated ${date(UPLOADED)}`);
  });

  it('shows neither preview nor links without a CV', async () => {
    await mount({ ...FILLED, cv: NO_CV });
    expect(q('iframe')).toBeNull();
    expect(q('[data-testid="cv-download"]')).toBeNull();
    expect(q('[data-testid="cv-open"]')).toBeNull();
    expect(q('.cv-updated')).toBeNull();
  });

  it('issues no request for the CV itself: the browser fetches it through the iframe and links', async () => {
    await mount(FILLED, { viewport: 'sm' });
    backend.expectNone((req) => req.url.startsWith('/api/v1/credit/cv'));
  });
});

describe('CreditPage: CV styles (spec v274 B2, Widths)', () => {
  const css = componentCss('app/workspaces/credit/credit.ts', 'sb-credit-page');

  it('sizes the preview inside its column', () => {
    const frame = ruleBody(css, '.cv-preview');
    expect(frame).toContain('display: block;');
    expect(frame).toContain('width: 100%;');
    expect(frame).toContain('max-width: 100%;');
    expect(frame).toContain('height: clamp(480px, 75vh, 1000px);');
  });

  it('gives both CV links at least the touch hit size, and lets them wrap', () => {
    expect(ruleBody(css, '.cv-action')).toContain('min-height: var(--hit-min);');
    expect(ruleBody(css, '.cv-actions')).toContain('flex-wrap: wrap;');
  });
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/credit/credit.spec.ts`
Expected: FAIL — no `[data-testid="cv-preview"]`, no `.cv-preview` rule; the V275-11b cases still pass.

- [ ] **Step 3: Fill the CV card**

In `frontend/src/app/workspaces/credit/credit.ts`:

1. Imports — add, keeping the existing ones:

```ts
import { DomSanitizer, SafeResourceUrl } from '@angular/platform-browser';

import { CREDIT_CV_DOWNLOAD_URL } from '../../api/models';
import { ViewportService } from '../../ui/breakpoints';
import { date } from '../../ui/format';
```

2. Replace the CV panel in the template:

```html
              <sb-panel heading="CV" data-testid="credit-cv">
                @if (!credit.cv.has_cv) {
                  <p class="cv-none">No CV uploaded yet</p>
                }
              </sb-panel>
```

with:

```html
              <sb-panel heading="CV" data-testid="credit-cv">
                @if (credit.cv.has_cv) {
                  @if (preview(); as src) {
                    <iframe data-testid="cv-preview" class="cv-preview" title="CV preview" [src]="src"></iframe>
                  }
                  <div class="cv-actions">
                    <a data-testid="cv-download" class="cv-action" [href]="downloadUrl" download>Download CV</a>
                    <a data-testid="cv-open" class="cv-action" [href]="store.cvSrc()" target="_blank" rel="noopener">Open in new tab<span class="sr-only"> (opens in new tab)</span></a>
                  </div>
                  <p class="cv-updated">Updated {{ fmtDate(credit.cv.uploaded_at) }}</p>
                } @else {
                  <p class="cv-none">No CV uploaded yet</p>
                }
              </sb-panel>
```

3. In `class CreditPage`, after `private readonly session = inject(SessionStore);` add:

```ts
  private readonly viewport = inject(ViewportService);
  private readonly sanitizer = inject(DomSanitizer);
```

and after `protected readonly emptyTitle = EMPTY_TITLE;` add:

```ts
  protected readonly downloadUrl = CREDIT_CV_DOWNLOAD_URL;
  protected readonly fmtDate = date;
```

and after `hasAbout` add:

```ts
  /** The preview's URL, or null on a phone (no iframe there, B2). An iframe
   *  src is a resource-URL context; this one may be trusted because it is the
   *  fixed CV path plus an encoded timestamp (CreditStore.cvSrc), never text
   *  from the profile. */
  protected readonly preview = computed<SafeResourceUrl | null>(() => {
    const src = this.store.cvSrc();
    return src && !this.viewport.isPhone() ? this.sanitizer.bypassSecurityTrustResourceUrl(src) : null;
  });
```

4. Extend the class comment's last paragraph with one sentence: `The preview iframe's URL is built from the fixed CV path, which is why it may be trusted as a resource URL.`

- [ ] **Step 4: Style the CV card**

In `frontend/src/app/workspaces/credit/credit.component.scss`, replace the `.cv-none { … }` rule with:

```scss
/* Never wider than its card: the iframe sits inside the CV column. */
.cv-preview {
  display: block;
  width: 100%;
  max-width: 100%;
  height: clamp(480px, 75vh, 1000px);
  background: var(--bg);
  border: 1px solid var(--control-border);
  border-radius: var(--panel-inner-radius);
}
.cv-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-8) var(--space-16);
  margin-top: var(--space-8);
}
.cv-action {
  display: inline-flex;
  align-items: center;
  min-height: var(--hit-min);
  color: var(--accent);
}
.cv-updated {
  margin: var(--space-8) 0 0;
  color: var(--text-secondary);
}
.cv-none {
  margin: 0;
  color: var(--text-secondary);
}
```

- [ ] **Step 5: Run the page spec and the gates again**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/credit/credit.spec.ts`
Expected: PASS, `0 failed` (the V275-11b cases included).

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/workspace-consistency.spec.ts --include src/app/ui/async-coverage.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/text-styles.spec.ts --include src/app/ui/radius.spec.ts`
Expected: PASS (`--panel-inner-radius` is a radius token; the `px` in `clamp()` is a height, not a breakpoint or font size).

Then the app type check: `cd frontend && npx tsc -p tsconfig.app.json --noEmit` — Expected: no output.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/credit/credit.ts frontend/src/app/workspaces/credit/credit.component.scss frontend/src/app/workspaces/credit/credit.spec.ts
git commit -m "feat(v275): Credit page CV card -- preview from tablet width, download and open links" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

