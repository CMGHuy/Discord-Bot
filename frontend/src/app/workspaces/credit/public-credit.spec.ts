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
  'sb-toast-host', 'sb-status-button', 'sb-status-banners', 'sb-voice-chip', 'sb-shock-pill',
  'sb-intraday-pill', 'sb-profile-menu', 'sb-read-only-badge', 'sb-phone-tab-bar', 'sb-more-sheet',
  'sb-tab-bar-editor', 'sb-parent-link', 'sb-section-tabs', 'router-outlet', 'nav.rail', 'aside.live-column',
  'h1.bar-title',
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

  it('draws the wordmark and Sign in above the page, and its own one heading (v277 correction 2)', async () => {
    await mount(FILLED);
    const brand = el().querySelector('.public-bar .public-brand')!;
    expect(brand.tagName).toBe('P');
    expect(brand.textContent!.replace(/\s+/g, ' ').trim()).toBe('Bomeo Capital');
    const signIn = el().querySelector<HTMLButtonElement>('[data-testid="public-sign-in"]')!;
    expect(signIn.tagName).toBe('BUTTON');
    expect(signIn.type).toBe('button');
    expect(signIn.textContent!.trim()).toBe('Sign in');
    expect(el().querySelector('main.public-main > sb-credit-page')).not.toBeNull();
    // v277 correction 2: no shell, so the public page draws its own h1.
    const headings = [...el().querySelectorAll('h1')];
    expect(headings.map((h) => h.textContent!.trim())).toEqual([CREDIT_TITLE]);
    expect(headings[0].matches('main.public-main > h1.credit-title')).toBe(true);
    expect(el().querySelector('sb-credit-page h1')).toBeNull();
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
