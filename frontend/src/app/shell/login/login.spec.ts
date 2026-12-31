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

  it.each([{ ctrlKey: true }, { metaKey: true }, { shiftKey: true }, { altKey: true }, { button: 1 }])(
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

describe('Login: the wordmark heads the page (v277 correction 2)', () => {
  it('draws one h1 showing the wordmark, named swingbot', () => {
    const headings = el().querySelectorAll('h1');
    expect(headings).toHaveLength(1);
    expect(headings[0].matches('form.panel > h1.mark')).toBe(true);
    expect(headings[0].getAttribute('aria-label')).toBe('swingbot');
    expect(headings[0].querySelector('sb-wordmark')!.textContent!.trim()).toBe('Bomeo Capital');
  });

  it('sets the mark at title size in the sans face: a wordmark holds no figures', () => {
    const body = ruleBody(componentCss('app/shell/login/login.ts'), '.mark');
    expect(body).toContain('font-size: var(--text-title);');
    expect(body).toContain('letter-spacing: -0.02em;');
    expect(body).not.toMatch(/--font-mono|tabular-nums/);
  });
});

describe('Login styles (v275)', () => {
  it('keeps the form and the link together in the middle of the page', () => {
    const css = componentCss('app/shell/login/login.ts');
    expect(ruleBody(css, '.login')).toContain('align-content: center;');
    expect(ruleBody(css, '.about')).toContain('min-height: var(--hit-min);');
  });
});
