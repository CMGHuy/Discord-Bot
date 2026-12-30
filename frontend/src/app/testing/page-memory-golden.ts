import {
  HttpErrorResponse, HttpInterceptorFn, HttpResponse, provideHttpClient, withInterceptors,
} from '@angular/common/http';
import { HttpTestingController, TestRequest, provideHttpClientTesting } from '@angular/common/http/testing';
import { EnvironmentProviders, Injector, Provider, Type, provideZonelessChangeDetection, runInInjectionContext, signal } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { Observable, Subscription, of, tap } from 'rxjs';
import { expect } from 'vitest';

import { authInterceptor, errorInterceptor, loadingInterceptor } from '../api/interceptors';
import { PageLoader } from '../routing/page-loader.service';
import { pageMemoryInterceptor } from '../routing/page-memory.interceptor';
import { PageMemoryService, StalePredicate } from '../routing/page-memory.service';
import { ConnectionStore } from '../stores/connection.store';
import { LiveValuesStore } from '../stores/live-values.store';
import { PreferencesStore } from '../stores/preferences.store';
import { SessionStore } from '../stores/session.store';
import { FakeLiveValues } from './fake-live-values';

type Fixture = ComponentFixture<unknown>;
type Bodies = Readonly<Record<string, unknown>>;

/** One workspace's golden (v249 § 1): fresh visit, then a revisit served from page memory. */
export interface PageGoldenCase {
  /** The page key as startRoute builds it (`state.url`). */
  key: string;
  staleOn?: StalePredicate;
  /** The route's providers, given to the component: a fresh store per visit. */
  providers: Provider[];
  component: Type<unknown>;
  /** The route's load, run through PageLoader in the component's injector.
   *  Absent: the page opens itself (the Dashboard store does). */
  load?: (injector: Injector) => Observable<void>;
  /** Answers the fresh visit's requests (usually `respondWith`). */
  respond: (backend: HttpTestingController) => void;
  /** Right after createComponent, on every visit: inputs, overlay values. */
  setup?: (fixture: Fixture) => void;
  /** Before every capture. */
  afterRender?: (fixture: Fixture) => void;
  /** Memory visit, after its capture, before the background is answered. */
  onMemory?: (fixture: Fixture, backend: HttpTestingController) => void | Promise<void>;
  /** After the background answer has landed and rendered. */
  afterSwap?: (fixture: Fixture, backend: HttpTestingController) => void | Promise<void>;
}

export interface PageGoldenResult { fresh: string; memory: string; replayedRequests: number; swapped: string; }

interface Logged { readonly body: unknown; readonly status: number; readonly statusText: string; }
interface Visit { readonly fixture: Fixture; readonly load: Subscription | null; }

const UNLISTED = { error: { code: 'unavailable', message: 'not fed by this golden' } };
const UNAVAILABLE = { status: 503, statusText: 'Service Unavailable' };
const responses = new Map<string, Logged>();
let logging = false;

/** Registered after page memory: sees only what came off the network. */
const responseLog: HttpInterceptorFn = (req, next) => next(req).pipe(tap({
  next: (event) => {
    if (!logging || !(event instanceof HttpResponse)) return;
    responses.set(req.urlWithParams, { body: event.body, status: event.status, statusText: event.statusText });
  },
  error: (error: unknown) => {
    if (!logging || !(error instanceof HttpErrorResponse)) return;
    responses.set(req.urlWithParams, { body: error.error, status: error.status, statusText: error.statusText });
  },
}));

/** Root providers for a golden spec; `extra` comes last and wins. */
export function goldenProviders(extra: Provider[] = []): (Provider | EnvironmentProviders)[] {
  return [
    provideZonelessChangeDetection(),
    provideRouter([]),
    provideHttpClient(withInterceptors([
      loadingInterceptor, errorInterceptor, authInterceptor, pageMemoryInterceptor, responseLog,
    ])),
    provideHttpClientTesting(),
    { provide: LiveValuesStore, useClass: FakeLiveValues },
    { provide: ConnectionStore, useValue: { currency: signal('$'), marketActive: signal<boolean | null>(true) } },
    { provide: PreferencesStore, useValue: {
      values: signal({}), isLoaded: signal(true), update: () => undefined, resolve: () => of(undefined),
    } },
    ...extra,
  ];
}

function pick(bodies: Bodies, req: TestRequest): unknown {
  return bodies[req.request.urlWithParams] ?? bodies[req.request.url];
}

/** Answers every open request (by urlWithParams, then path); an unlisted one gets a 503. */
export function respondWith(bodies: Bodies): (backend: HttpTestingController) => void {
  return (backend) => drain(backend, () => true, (req) => {
    const body = pick(bodies, req);
    if (body === undefined) req.flush(UNLISTED, UNAVAILABLE);
    else req.flush(body as never);
  });
}

/** Answer the open requests `take` accepts, round after round: a chained read opens the next. */
function drain(backend: HttpTestingController, take: (url: string) => boolean, answer: (req: TestRequest) => void): void {
  for (let round = 0; round < 10; round++) {
    const open = backend.match((req) => take(req.urlWithParams)).filter((req) => !req.cancelled);
    if (open.length === 0) return;
    for (const req of open) answer(req);
  }
}

function answerLogged(req: TestRequest): void {
  const logged = responses.get(req.request.urlWithParams);
  if (logged) req.flush(logged.body as never, { status: logged.status, statusText: logged.statusText });
  else req.flush(UNLISTED, UNAVAILABLE);
}

function open(c: PageGoldenCase): Visit {
  const fixture = TestBed.createComponent(c.component);
  c.setup?.(fixture);
  const injector = fixture.componentRef.injector;
  const run = c.load;
  const load = run
    ? TestBed.inject(PageLoader)
      .open({ key: c.key, staleOn: c.staleOn ?? (() => false) }, () => runInInjectionContext(injector, () => run(injector)))
      .subscribe({ error: () => undefined })
    : null;
  fixture.detectChanges();
  return { fixture, load };
}

/** The same procedure for every capture; never whenStable, which would wait
 *  on the memory visit's still-open background requests. */
async function capture(c: PageGoldenCase, fixture: Fixture): Promise<string> {
  for (let turn = 0; turn < 3; turn++) {
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
  c.afterRender?.(fixture);
  fixture.detectChanges();
  return normalise((fixture.nativeElement as HTMLElement).innerHTML);
}

function close(visit: Visit): void {
  visit.load?.unsubscribe();
  visit.fixture.destroy();
}

/** The mark shows only on a page served from memory, by design: empty it. */
export function stripAsOfMark(html: string): string {
  return html.replace(/<sb-as-of-mark\b([^>]*)>[\s\S]*?<\/sb-as-of-mark>/g, '<sb-as-of-mark$1></sb-as-of-mark>');
}

/** Generated id counters count up per render, and a transient flash class comes and goes: neither is the page. */
function normalise(html: string): string {
  return stripAsOfMark(html)
    // v277 §2.6: a figure that changed on screen during the fresh visit wears its flash class for 900ms;
    // a replayed page paints its figures at once. Motion, not content.
    .replace(/ flash-(?:up|down|change)/g, '')
    // An emptied binding leaves an empty attribute that renders the same as none.
    .replace(/ (?:class|style)=""/g, '')
    .replace(/(\s(?:id|for|aria-controls|aria-describedby|aria-labelledby|aria-owns)="[^"]*?)\d+"/g, '$1#"');
}

/** Fresh visit, then a revisit inside 60 s. Call before anything else is
 *  injected: TestBed refuses component overrides once it is built. */
export async function renderFreshThenFromMemory(c: PageGoldenCase): Promise<PageGoldenResult> {
  TestBed.overrideComponent(c.component, { add: { providers: c.providers } });
  patchState(unprotected(TestBed.inject(SessionStore)), { status: 'authenticated', username: 'admin', role: 'admin' });
  const backend = TestBed.inject(HttpTestingController);
  const memory = TestBed.inject(PageMemoryService);
  responses.clear();

  logging = true;
  const first = open(c);
  c.respond(backend);
  const fresh = await capture(c, first.fixture);
  logging = false;
  close(first);

  const remembered = new Set(memory.hit(c.key)?.bodies.keys() ?? []);
  const second = open(c);
  drain(backend, (url) => !remembered.has(url), (req) => answerLogged(req));
  const fromMemory = await capture(c, second.fixture);
  await c.onMemory?.(second.fixture, backend);
  drain(backend, () => true, (req) => answerLogged(req));
  const swapped = await capture(c, second.fixture);
  await c.afterSwap?.(second.fixture, backend);
  close(second);
  return { fresh, memory: fromMemory, replayedRequests: remembered.size, swapped };
}

/** The golden assertion: something came from memory, and it rendered the same. */
export async function expectSameFromMemory(c: PageGoldenCase): Promise<PageGoldenResult> {
  const result = await renderFreshThenFromMemory(c);
  expect(result.replayedRequests, 'no body was answered from page memory').toBeGreaterThan(0);
  expect(result.memory).toBe(result.fresh);
  return result;
}
