import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, TestRequest, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter, withComponentInputBinding } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { afterEach, describe, expect, it } from 'vitest';

import { errorInterceptor } from '../../api/interceptors';
import { Credit } from '../../api/models';
import { RouteTitleService } from '../../routing/route-title.service';
import { routeHeading } from '../../testing/route-heading';
import { ToastService } from '../../shell/toast.service';
import { SessionStore } from '../../stores/session.store';
import { Viewport, ViewportService } from '../../ui/breakpoints';
import { componentCss, ruleBody } from '../../ui/testing/component-css';
import { viewportStub } from '../../ui/testing/viewport-stub';
import { date } from '../../ui/format';
import { CREDIT_SAVED, CV_UPLOADED, CreditPage, EMPTY_TITLE } from './credit';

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
  it('leaves its heading to the route, and shows a skeleton while the profile loads', async () => {
    const req = start();
    await settle();
    // In the shell the route's title (CREDIT_TITLE, app.routes.spec) heads the
    // page; the anonymous page draws its own h1 (PublicCredit, V277-58).
    expect(TestBed.inject(RouteTitleService).detail()).toBeNull();
    expect(q('sb-page header.bar .heading > p')).toBeNull();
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
    expect(text('[data-testid="credit-identity"] .credit-name')).toBe('Ada Example');
    expect(text('.credit-headline')).toBe('Quant developer');
    expect(text('.credit-location')).toBe('Berlin');
    expect(q('.credit-bio')!.textContent).toBe('Line one\nLine two');
  });

  // The two columns share a baseline only if both open with a panel header.
  it('opens the identity card with a panel header, as the CV card does', async () => {
    await mount(FILLED);
    expect(text('[data-testid="credit-identity"] header h2')).toBe('About');
    expect(text('[data-testid="credit-cv"] header h2')).toBe('CV');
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

describe('CreditPage: routed inside the shell', () => {
  // app.config.ts binds route data to inputs, which hands every input with no
  // route value `undefined` -- `mode` included, whatever its default says.
  it('gives the admin Edit and the CV upload when the router creates the page', async () => {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([{ path: 'credit', component: CreditPage }], withComponentInputBinding()),
        provideHttpClient(withInterceptors([errorInterceptor])), provideHttpClientTesting(),
        { provide: ViewportService, useValue: viewportStub('md') },
      ],
    });
    patchState(unprotected(TestBed.inject(SessionStore)), { status: 'authenticated', username: 'u', role: 'admin' });
    backend = TestBed.inject(HttpTestingController);
    const harness = await RouterTestingHarness.create('/credit');
    harness.detectChanges();
    backend.expectOne(URL).flush(FILLED);
    await tick();
    harness.detectChanges();
    const page = harness.routeNativeElement!;
    expect(page.querySelector('[data-testid="credit-edit"]')).not.toBeNull();
    expect(page.querySelector('[data-testid="cv-upload"]')).not.toBeNull();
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

describe('CreditPage: editing (spec v274 B3)', () => {
  const editButton = () => q<HTMLButtonElement>('[data-testid="credit-edit"]');
  const nameInput = () => q<HTMLInputElement>('[data-testid="credit-edit-form"] input[name="name"]')!;

  async function openEditor(): Promise<void> {
    editButton()!.click();
    await settle();
    await settle();
  }

  it.each([
    { role: 'admin' as const, mode: 'app' as const, shown: true },
    { role: 'admin' as const, mode: 'public' as const, shown: false },
    { role: 'viewer' as const, mode: 'app' as const, shown: false },
    { role: undefined, mode: 'public' as const, shown: false },
  ])('$role in $mode mode: Edit shown $shown', async ({ role, mode, shown }) => {
    await mount(FILLED, { role, mode });
    expect(editButton() !== null).toBe(shown);
  });

  it('Edit swaps the identity and contact cards for the form, focuses Name and keeps the CV card', async () => {
    await mount(FILLED, { role: 'admin' });
    await openEditor();
    expect(q('[data-testid="credit-editing"] [data-testid="credit-edit-form"]')).not.toBeNull();
    expect(q('[data-testid="credit-identity"]')).toBeNull();
    expect(q('[data-testid="credit-contact"]')).toBeNull();
    expect(editButton()).toBeNull();
    expect(q('[data-testid="credit-cv"]')).not.toBeNull();
    expect(document.activeElement).toBe(nameInput());
  });

  it('Cancel restores the cards untouched and returns focus to Edit, with no request', async () => {
    await mount(FILLED, { role: 'admin' });
    await openEditor();
    nameInput().value = 'Someone else';
    nameInput().dispatchEvent(new Event('input'));
    q<HTMLButtonElement>('[data-testid="credit-cancel"]')!.click();
    await settle();
    await settle();
    expect(q('[data-testid="credit-edit-form"]')).toBeNull();
    expect(text('.credit-name')).toBe('Ada Example');
    expect(document.activeElement).toBe(editButton());
  });

  it('Save shows the stored answer, says so in a toast and returns focus to Edit', async () => {
    await mount(FILLED, { role: 'admin' });
    await openEditor();
    nameInput().value = 'Ada Lovelace';
    nameInput().dispatchEvent(new Event('input'));
    q<HTMLFormElement>('[data-testid="credit-edit-form"]')!.requestSubmit();
    const req = backend.expectOne({ method: 'PUT', url: URL });
    expect((req.request.body as { name: string }).name).toBe('Ada Lovelace');
    req.flush({ ...FILLED, name: 'Ada Lovelace' });
    await settle();
    await settle();
    expect(q('[data-testid="credit-edit-form"]')).toBeNull();
    expect(text('.credit-name')).toBe('Ada Lovelace');
    expect(TestBed.inject(ToastService).toasts().at(-1)?.message).toBe(CREDIT_SAVED);
    expect(document.activeElement).toBe(editButton());
  });

  it('a refused save keeps the form open and shows no toast', async () => {
    await mount(FILLED, { role: 'admin' });
    await openEditor();
    q<HTMLFormElement>('[data-testid="credit-edit-form"]')!.requestSubmit();
    backend.expectOne({ method: 'PUT', url: URL }).flush(
      { error: { code: 'invalid', message: 'Enter a valid email address', field: 'email' } },
      { status: 400, statusText: 'Bad Request' },
    );
    await settle();
    expect(q('[data-testid="credit-edit-form"]')).not.toBeNull();
    expect(TestBed.inject(ToastService).toasts()).toHaveLength(0);
  });
});

describe('CreditPage: the empty profile for each role (spec v274 B2)', () => {
  const addDetails = () => q<HTMLButtonElement>('[data-testid="credit-add-details"]');

  it('shows the admin Add your details and the CV card instead of the empty state', async () => {
    await mount(EMPTY, { role: 'admin' });
    expect(addDetails()!.textContent!.trim()).toBe('Add your details');
    expect(addDetails()!.closest('sb-panel')!.querySelector('header h2')!.textContent).toBe('About');
    expect(q('sb-empty-state')).toBeNull();
    expect(q('[data-testid="credit-cv"]')).not.toBeNull();
    expect(q('.credit-grid')!.classList).toContain('split');
  });

  it.each([
    { role: 'viewer' as const, mode: 'app' as const },
    { role: 'admin' as const, mode: 'public' as const },
  ])('keeps the empty state for $role in $mode mode', async ({ role, mode }) => {
    await mount(EMPTY, { role, mode });
    expect(el().textContent).toContain(EMPTY_TITLE);
    expect(addDetails()).toBeNull();
  });

  it('Add your details opens the form; a saved name brings Edit, which takes focus', async () => {
    await mount(EMPTY, { role: 'admin' });
    addDetails()!.click();
    await settle();
    await settle();
    const name = q<HTMLInputElement>('[data-testid="credit-edit-form"] input[name="name"]')!;
    expect(document.activeElement).toBe(name);
    name.value = 'Ada Example';
    name.dispatchEvent(new Event('input'));
    q<HTMLFormElement>('[data-testid="credit-edit-form"]')!.requestSubmit();
    backend.expectOne({ method: 'PUT', url: URL }).flush({ ...EMPTY, name: 'Ada Example' });
    await settle();
    await settle();
    expect(addDetails()).toBeNull();
    expect(document.activeElement).toBe(q('[data-testid="credit-edit"]'));
  });

  it('returns focus to Add your details when the saved profile is still empty', async () => {
    await mount(EMPTY, { role: 'admin' });
    addDetails()!.click();
    await settle();
    q<HTMLFormElement>('[data-testid="credit-edit-form"]')!.requestSubmit();
    backend.expectOne({ method: 'PUT', url: URL }).flush(EMPTY);
    await settle();
    await settle();
    expect(document.activeElement).toBe(addDetails());
  });
});

describe('CreditPage: CV upload (spec v274 B3)', () => {
  const STORED = { has_cv: true, uploaded_at: '2026-12-16T08:00:00+00:00', size_bytes: 13 };
  const PDF = new File(['%PDF-1.4 test'], 'cv.pdf', { type: 'application/pdf' });
  const upload = () => q('[data-testid="credit-cv"] [data-testid="cv-upload"]');

  async function uploadPdf(): Promise<void> {
    const input = q<HTMLInputElement>('[data-testid="cv-upload"] input.cv-file')!;
    Object.defineProperty(input, 'files', { value: [PDF], configurable: true });
    input.dispatchEvent(new Event('change'));
    await settle();
    q<HTMLButtonElement>('[data-testid="cv-confirm"]')!.click();
    backend.expectOne({ method: 'POST', url: '/api/v1/credit/cv' }).flush(STORED);
    await settle();
    await settle();
  }

  it.each([
    { role: 'admin' as const, mode: 'app' as const, shown: true },
    { role: 'admin' as const, mode: 'public' as const, shown: false },
    { role: 'viewer' as const, mode: 'app' as const, shown: false },
    { role: undefined, mode: 'public' as const, shown: false },
  ])('$role in $mode mode: Upload shown $shown', async ({ role, mode, shown }) => {
    await mount(FILLED, { role, mode });
    expect(upload() !== null).toBe(shown);
  });

  it('gives the admin the upload control instead of "No CV uploaded yet"', async () => {
    await mount({ ...FILLED, cv: NO_CV }, { role: 'admin' });
    expect(upload()).not.toBeNull();
    expect(q('.cv-none')).toBeNull();
  });

  it('keeps "No CV uploaded yet" for a viewer', async () => {
    await mount({ ...FILLED, cv: NO_CV }, { role: 'viewer' });
    expect(text('.cv-none')).toBe('No CV uploaded yet');
    expect(upload()).toBeNull();
  });

  it('after an upload: the new date, a reloaded preview, a toast and focus on the picker', async () => {
    await mount(FILLED, { role: 'admin' });
    const before = q<HTMLIFrameElement>('[data-testid="cv-preview"]')!.getAttribute('src');
    expect(before).toContain(encodeURIComponent(UPLOADED));
    await uploadPdf();
    expect(text('.cv-updated')).toBe(`Updated ${date(STORED.uploaded_at)}`);
    const after = q<HTMLIFrameElement>('[data-testid="cv-preview"]')!.getAttribute('src');
    expect(after).toContain(encodeURIComponent(STORED.uploaded_at));
    expect(after).not.toBe(before);
    expect(TestBed.inject(ToastService).toasts().at(-1)?.message).toBe(CV_UPLOADED);
    expect(document.activeElement).toBe(q('[data-testid="cv-upload"] input.cv-file'));
  });

  it('a first upload brings the preview and links where the upload control stood alone', async () => {
    await mount({ ...FILLED, cv: NO_CV }, { role: 'admin' });
    await uploadPdf();
    expect(q('[data-testid="cv-preview"]')).not.toBeNull();
    expect(q('[data-testid="cv-download"]')).not.toBeNull();
    expect(upload()).not.toBeNull();
  });

  it('on a phone the Open link points at the new file (no preview there)', async () => {
    await mount(FILLED, { role: 'admin', viewport: 'xs' });
    await uploadPdf();
    expect(q('[data-testid="cv-preview"]')).toBeNull();
    expect(q('[data-testid="cv-open"]')!.getAttribute('href')).toContain(encodeURIComponent(STORED.uploaded_at));
  });
});
