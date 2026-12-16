import { Location } from '@angular/common';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideLocationMocks } from '@angular/common/testing';
import { Component, provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import {
  NavigationCancel,
  NavigationEnd,
  NavigationError,
  NavigationStart,
  Router,
  Routes,
  provideRouter,
  type Event as RouterEvent,
} from '@angular/router';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { Subject } from 'rxjs';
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

  /* App re-reads Location on every settled navigation, not only
   * NavigationEnd. Through the real router a refused navigation always puts
   * the old URL back, so these move the address bar without navigating and
   * then emit the settling event straight on router.events: the view must
   * follow for each of the three kinds. */
  const SETTLED = {
    NavigationEnd: () => new NavigationEnd(1, '/trades', '/trades'),
    NavigationCancel: () => new NavigationCancel(1, '/trades', 'refused by a guard'),
    NavigationError: () => new NavigationError(1, '/trades', new Error('no route')),
  } as const;

  it.each(Object.keys(SETTLED) as (keyof typeof SETTLED)[])(
    're-reads the path on %s, leaving the public page for login', (kind) => {
      setup('anonymous', '/credit');
      expect(rendered()).toEqual(['sb-public-credit']);
      TestBed.inject(Location).go('/trades');
      (TestBed.inject(Router).events as Subject<RouterEvent>).next(SETTLED[kind]());
      fixture.detectChanges();
      expect(fixture.componentInstance.onCredit()).toBe(false);
      expect(rendered()).toEqual(['sb-login']);
    });

  it('ignores a navigation that has not settled yet', () => {
    setup('anonymous', '/credit');
    TestBed.inject(Location).go('/trades');
    (TestBed.inject(Router).events as Subject<RouterEvent>).next(new NavigationStart(1, '/trades'));
    fixture.detectChanges();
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
