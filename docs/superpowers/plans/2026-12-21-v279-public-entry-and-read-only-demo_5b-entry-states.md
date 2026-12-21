# v279 — Public entry page and read-only demo, part 5b: entry states and the gate

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [`2026-12-21-v279-public-entry-and-read-only-demo-design.md`](../specs/2026-12-21-v279-public-entry-and-read-only-demo-design.md)

**Index:** [`_0-index.md`](2026-12-21-v279-public-entry-and-read-only-demo_0-index.md) for the goal, the global
constraints, `## Parallelisation`, `## Handoff` and the task ledger. This file continues part 5
([`_5-entry-page.md`](2026-12-21-v279-public-entry-and-read-only-demo_5-entry-page.md), V279-15..V279-16b), split off
only for the 1500-line cap: V279-17 (the entry page's demo states) and V279-18 (the `App` gate, the login form's
Back, `noindex`). Part 5's header lists the decisions both files rely on (plain `href="/"` links to the entry
page, the footer version from the anonymous `/session` body (V279-18b), the locally drawn stop-to-target bar, Back as a `<button>`).

Frontend verification is the narrow run: `node frontend/scripts/ng-test.mjs frontend --include <spec>` from the
repository root. No task runs the full suite.

# Phase 5b — entry states and the gate

### Task V279-17: Entry page demo controls and states

**Model:** sonnet — a small state machine on one component over a store contract that exists; async and timer tests.

**Files:**
- Modify: `frontend/src/app/workspaces/entry/entry.ts`
- Modify: `frontend/src/app/workspaces/entry/entry.component.scss`
- Modify: `frontend/src/app/workspaces/entry/entry.spec.ts`

**Interfaces:**
- Consumes: `SessionStore.startDemo(target)` → `Promise<DemoStartResult>`, `SessionStore.ended()` (V279-12, 12b);
  `export type DemoStartResult` from `frontend/src/app/stores/session.store.ts`; `ApiError.retryAfterS` reaches the
  result as `retryAfterS` for `reason: 'limited'` only (V279-11, V279-12).
- Produces (`entry.ts`): `export function entryMessage(result: DemoStartResult): string` (`''` for `ok`);
  `export function limitMinutes(seconds: number): number` (whole minutes rounded up, at least 1);
  `export const DEMO_UNAVAILABLE`, `DEMO_FAILED`, `DEMO_ENDED`. V279-23's audit drives the states by the
  `data-testid`s below: `entry-open-demo`, `entry-fact`, `entry-status`, `entry-ended`.

**Behaviour decided here (spec §1.3):**

| State | Shown | Controls |
|---|---|---|
| Starting | the pressed control busy (`aria-busy`; the main button through `sb-button`'s `loading`) | every demo control disabled |
| `off` (stale page) | "The demo is not available right now." | re-enabled |
| `limited` | "Too many demo sessions from this network. Try again in N minutes." (N = `limitMinutes(retryAfterS ?? 60)`; "minute" when N is 1) | disabled for `retryAfterS` seconds, then re-enabled and the line cleared |
| `failed` (server, network, any other refusal) | "Couldn't start the demo." | re-enabled |
| arrived after a demo ended (`ended() === 'demo'`) | "Your demo has ended." above the lead; the main button reads **Start a new demo** | as usual |

- Every message renders in one region `<p data-testid="entry-status" tabindex="-1">` under the main button, always in
  the DOM while the demo is available, so a screen reader hears the change. `role="alert"` for `failed` (a fault),
  `role="status"` for `off` and `limited` (refusals). Focus moves to it after each message, so a fact row's error is
  read where the main button's is.
- Success changes nothing here: the store turns authenticated and `App` replaces the page with the shell.
- A press while locked does nothing. The unlock timer is cleared when the page is destroyed.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/workspaces/entry/entry.spec.ts`, add `vi` to the `vitest` import and extend the `./entry` one:

```ts
import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  ARCHITECTURE_COMPONENTS, DEMO_ENDED, DEMO_FAILED, DEMO_UNAVAILABLE, ENTRY_FACTS, ENTRY_SAMPLE_PLAN, Entry,
  entryMessage, limitMinutes,
} from './entry';
```

and add at the end of the file:

```ts
const statusRegion = () => el().querySelector<HTMLElement>('[data-testid="entry-status"]')!;
const mainButton = () => el().querySelector<HTMLButtonElement>('[data-testid="entry-open-demo"]')!;
const factRows = () => [...el().querySelectorAll<HTMLButtonElement>('button[data-testid="entry-fact"]')];
const demoRequest = () => backend.expectOne((r) => r.method === 'POST' && r.url === DEMO_URL);
const refuse = (status: number, code: string, headers: Record<string, string> = {}) =>
  demoRequest().flush({ error: { code, message: 'refused' } }, { status, statusText: 'refused', headers });

/** Lets the store's promise chain finish without fixture.whenStable(), which fake timers would stall. */
async function drain(): Promise<void> {
  for (let i = 0; i < 6; i++) await Promise.resolve();
  fixture.detectChanges();
}

describe('entryMessage and limitMinutes (v279 §1.3)', () => {
  it.each([[0, 1], [1, 1], [60, 1], [61, 2], [120, 2], [3599, 60], [3600, 60]])(
    'rounds %i seconds up to %i whole minutes, at least one', (seconds, minutes) => {
      expect(limitMinutes(seconds)).toBe(minutes);
    });

  it('words each result', () => {
    expect(entryMessage({ ok: true })).toBe('');
    expect(entryMessage({ ok: false, reason: 'off', retryAfterS: null })).toBe(DEMO_UNAVAILABLE);
    expect(entryMessage({ ok: false, reason: 'failed', retryAfterS: null })).toBe(DEMO_FAILED);
    expect(entryMessage({ ok: false, reason: 'limited', retryAfterS: 60 }))
      .toBe('Too many demo sessions from this network. Try again in 1 minute.');
    expect(entryMessage({ ok: false, reason: 'limited', retryAfterS: 1500 }))
      .toBe('Too many demo sessions from this network. Try again in 25 minutes.');
    expect(entryMessage({ ok: false, reason: 'limited', retryAfterS: null }))
      .toBe('Too many demo sessions from this network. Try again in 1 minute.');
    expect([DEMO_UNAVAILABLE, DEMO_FAILED, DEMO_ENDED])
      .toEqual(['The demo is not available right now.', "Couldn't start the demo.", 'Your demo has ended.']);
  });
});

describe('Entry: starting a demo (v279 §1.3)', () => {
  afterEach(() => vi.useRealTimers());

  it('busies the pressed control and disables every demo control while it starts', async () => {
    await mount();
    mainButton().click();
    fixture.detectChanges();
    expect(mainButton().getAttribute('aria-busy')).toBe('true');
    expect(mainButton().disabled).toBe(true);
    expect(factRows().every((row) => row.disabled && !row.hasAttribute('aria-busy'))).toBe(true);
    demoRequest().flush(MINTED);
    await settle();
  });

  it('busies a fact row, not the main button, when the fact was pressed', async () => {
    await mount();
    factRows()[1].click();
    fixture.detectChanges();
    expect(factRows()[1].getAttribute('aria-busy')).toBe('true');
    expect(mainButton().hasAttribute('aria-busy')).toBe(false);
    expect(mainButton().disabled).toBe(true);
    demoRequest().flush(MINTED);
    await settle();
  });

  it('keeps one status region under the main button, empty until there is news', async () => {
    await mount();
    expect(statusRegion().textContent!.trim()).toBe('');
    expect(statusRegion().getAttribute('role')).toBe('status');
    expect(el().querySelector('.cta')!.contains(statusRegion())).toBe(true);
    expect(el().querySelectorAll('[data-testid="entry-status"]').length).toBe(1);
  });

  it('a stale page: says the demo is not available, as a status, focused, controls back', async () => {
    await mount();
    mainButton().click();
    refuse(404, 'demo_off');
    await settle();
    expect(statusRegion().textContent!.trim()).toBe(DEMO_UNAVAILABLE);
    expect(statusRegion().getAttribute('role')).toBe('status');
    expect(document.activeElement).toBe(statusRegion());
    expect(mainButton().disabled).toBe(false);
  });

  it('a server error: says it could not start, as an alert, focused, controls back for a retry', async () => {
    await mount();
    factRows()[2].click();
    demoRequest().flush('boom', { status: 500, statusText: 'Server Error' });
    await settle();
    expect(statusRegion().textContent!.trim()).toBe(DEMO_FAILED);
    expect(statusRegion().getAttribute('role')).toBe('alert');
    expect(document.activeElement).toBe(statusRegion());
    expect(factRows().every((row) => !row.disabled)).toBe(true);
    expect(mainButton().disabled).toBe(false);
  });

  it('a dead network: the same "Couldn\'t start the demo."', async () => {
    await mount();
    mainButton().click();
    demoRequest().error(new ProgressEvent('error'));
    await settle();
    expect(statusRegion().textContent!.trim()).toBe(DEMO_FAILED);
  });

  it('the per-IP limit: words N minutes and keeps the controls disabled until Retry-After passes', async () => {
    await mount();
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    mainButton().click();
    refuse(429, 'rate_limited', { 'Retry-After': '61' });
    await drain();
    expect(statusRegion().textContent!.trim())
      .toBe('Too many demo sessions from this network. Try again in 2 minutes.');
    expect(mainButton().disabled).toBe(true);
    expect(factRows().every((row) => row.disabled)).toBe(true);
    mainButton().click();
    backend.expectNone(DEMO_URL);
    vi.advanceTimersByTime(60_999);
    fixture.detectChanges();
    expect(mainButton().disabled).toBe(true);
    vi.advanceTimersByTime(1);
    fixture.detectChanges();
    expect(mainButton().disabled).toBe(false);
    expect(statusRegion().textContent!.trim()).toBe('');
  });
});

describe('Entry: after a demo ended (v279 §1.3)', () => {
  async function mountEnded(available = true): Promise<void> {
    await mount(available);
    patchState(unprotected(session()), { ended: 'demo' });
    await settle();
  }

  it('says the demo has ended above the lead and offers "Start a new demo"', async () => {
    await mountEnded();
    const ended = el().querySelector('[data-testid="entry-ended"]')!;
    expect(ended.textContent!.trim()).toBe(DEMO_ENDED);
    expect(ended.nextElementSibling!.matches('.intro')).toBe(true);
    expect(mainButton().textContent!.trim()).toBe('Start a new demo');
  });

  it('still says so when the demo has since been turned off, with no button', async () => {
    await mountEnded(false);
    expect(el().querySelector('[data-testid="entry-ended"]')).not.toBeNull();
    expect(el().querySelector('[data-testid="entry-open-demo"]')).toBeNull();
  });

  it('a fresh visit reads "Open the demo" and shows no ended line', async () => {
    await mount();
    expect(el().querySelector('[data-testid="entry-ended"]')).toBeNull();
    expect(mainButton().textContent!.trim()).toBe('Open the demo');
  });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/entry/entry.spec.ts`
Expected: FAIL — `entryMessage`, `limitMinutes` and the constants are not exported; no `entry-status` region.

- [ ] **Step 3: Implement the states**

In `frontend/src/app/workspaces/entry/entry.ts`, change the Angular import and add the store type:

```ts
import {
  ChangeDetectionStrategy, Component, DestroyRef, ElementRef, Injector, afterNextRender, computed, inject, signal,
  viewChild,
} from '@angular/core';
import { RouterLink } from '@angular/router';

import { DemoStartResult, SessionStore } from '../../stores/session.store';
```

Add after `ENTRY_FACTS`:

```ts
/** v279 §1.3: the entry page's state lines, verbatim from the spec. */
export const DEMO_UNAVAILABLE = 'The demo is not available right now.';
export const DEMO_FAILED = "Couldn't start the demo.";
export const DEMO_ENDED = 'Your demo has ended.';

/** A 429 without a readable Retry-After still locks for a minute. */
const LIMIT_FALLBACK_S = 60;
const MAIN = 'main';

/** Retry-After in whole minutes, rounded up, never below one. */
export function limitMinutes(seconds: number): number {
  return Math.max(1, Math.ceil(seconds / 60));
}

/** The line the status region shows for a result; empty for a success. */
export function entryMessage(result: DemoStartResult): string {
  if (result.ok) return '';
  if (result.reason === 'off') return DEMO_UNAVAILABLE;
  if (result.reason === 'failed') return DEMO_FAILED;
  const minutes = limitMinutes(result.retryAfterS ?? LIMIT_FALLBACK_S);
  return `Too many demo sessions from this network. Try again in ${minutes} ${minutes === 1 ? 'minute' : 'minutes'}.`;
}
```

In the template, put the ended line first in `<main>`:

```html
      <main class="entry-main">
        @if (ended()) {
          <p class="ended" data-testid="entry-ended">{{ endedLine }}</p>
        }
        <div class="intro">
```

replace the `.cta` block:

```html
              <div class="cta">
                <button sb-button variant="primary" type="button" data-testid="entry-open-demo"
                        [loading]="pressed() === mainKey" [disabled]="locked()" (click)="start(null)">
                  {{ ended() ? 'Start a new demo' : 'Open the demo' }}
                </button>
                <p class="cta-note">Read-only. No sign-up. Ends after eight hours.</p>
                <p #status class="entry-status" data-testid="entry-status" tabindex="-1"
                   [attr.role]="message()?.alert ? 'alert' : 'status'" [class.is-error]="message()?.alert">{{
                  message()?.text
                }}</p>
              </div>
```

and give the fact button its states:

```html
                  <button type="button" class="fact" data-testid="entry-fact" [attr.data-target]="fact.target"
                          [disabled]="locked()" [attr.aria-busy]="pressed() === fact.target || null"
                          (click)="start(fact.target)">
```

Replace the class body's `start` and add the state (keep `signIn` and the constant fields from V279-16):

```ts
  private readonly injector = inject(Injector);
  private readonly status = viewChild<ElementRef<HTMLElement>>('status');
  private unlockTimer: ReturnType<typeof setTimeout> | undefined;

  protected readonly mainKey = MAIN;
  protected readonly endedLine = DEMO_ENDED;
  protected readonly ended = computed(() => this.session.ended() === 'demo');
  /** Which control started the pending mint: `MAIN` or a fact's target. */
  protected readonly pressed = signal<string | null>(null);
  protected readonly limited = signal(false);
  protected readonly message = signal<{ text: string; alert: boolean } | null>(null);
  protected readonly locked = computed(() => this.pressed() !== null || this.limited());

  constructor() {
    inject(DestroyRef).onDestroy(() => clearTimeout(this.unlockTimer));
  }

  /** v279 §1.3: one mint at a time. Success needs nothing here -- the store
   *  turns authenticated and App swaps this page for the shell. */
  protected async start(target: string | null): Promise<void> {
    if (this.locked()) return;
    this.pressed.set(target ?? MAIN);
    this.message.set(null);
    const result = await this.session.startDemo(target);
    if (result.ok) return;
    this.pressed.set(null);
    if (result.reason === 'limited') this.lockFor(result.retryAfterS ?? LIMIT_FALLBACK_S);
    this.show(entryMessage(result), result.reason === 'failed');
  }

  private lockFor(seconds: number): void {
    this.limited.set(true);
    clearTimeout(this.unlockTimer);
    this.unlockTimer = setTimeout(() => {
      this.limited.set(false);
      this.message.set(null);
    }, seconds * 1000);
  }

  /** The line lands in the one region under the main button, and focus follows it. */
  private show(text: string, alert: boolean): void {
    this.message.set({ text, alert });
    afterNextRender(() => this.status()?.nativeElement.focus(), { injector: this.injector });
  }
```

Append to `frontend/src/app/workspaces/entry/entry.component.scss` (before the `@include phone` block):

```scss
/* v279 §1.3: the ended line above the lead, and the one status region. Amber,
   not red, for a fault: red is P&L direction (login.component.scss .error). */
.ended {
  margin: 0;
  color: var(--text-secondary);
}
.entry-status {
  margin: 0;
  font-size: var(--text-table);
}
.entry-status:focus {
  outline: none;
}
.entry-status.is-error {
  color: var(--warn);
}
button.fact[disabled] {
  cursor: default;
  opacity: 0.6;
}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/entry/entry.spec.ts`
Expected: PASS — 35 tests: V279-16/16b's 17 and 18 new (7 `limitMinutes` rows, 1 wording, 7 starting, 3 ended).

Run: `cd frontend && npx eslint src/app/workspaces/entry`
Expected: no problems.

- [ ] **Step 5: Check the three widths**

With the temporary `app.ts` swap from V279-16 Step 6 (revert it after), drive each state at 390, 768 and 1440 in both
themes: block `POST /api/v1/session/demo` with the browser devtools' request blocking for `failed`; for the ended
line, start a local demo, reset the demo account's password from an admin window (System → Users), and let the demo
tab's next request 401. Expected: the status line wraps under the full-width button at 390 and
under the button at 768 and 1440; the ended line sits above the lead at every width; no layout shift larger than the
line itself. V279-23 audits busy, error and ended for real.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/entry/entry.ts frontend/src/app/workspaces/entry/entry.component.scss \
  frontend/src/app/workspaces/entry/entry.spec.ts
git commit -m "feat(ui): entry page demo states: busy, unavailable, limited, failed, ended (V279-17)"
```

### Task V279-18: `App` gate entry branch, login Back link, noindex

**Model:** sonnet — one more branch in an existing gate, one link on an existing form, one meta tag; table-driven specs.

**Files:**
- Modify: `frontend/src/app/app.ts`
- Modify: `frontend/src/app/app.spec.ts`
- Modify: `frontend/src/app/shell/login/login.ts`
- Modify: `frontend/src/app/shell/login/login.html`
- Modify: `frontend/src/app/shell/login/login.component.scss`
- Modify: `frontend/src/app/shell/login/login.spec.ts`
- Modify: `frontend/src/index.html`

**Interfaces:**
- Consumes: `Entry` (`sb-entry`, V279-16/17); `SessionStore.requestSignIn()`, `showEntry()`, `signInSource()`,
  `startDemo(target?)`, `expire()`, `ended()`, `boot()` (V279-12, 12b); `isCreditPath` (v275);
  `ViewportService.finePointer` (`frontend/src/app/ui/breakpoints.ts`), `viewportStub(viewport, { finePointer })`.
- Produces: `App.entryView: Signal<boolean>` (`readonly`, true when the path is not Credit and Sign in was not
  pressed); the login form's Back button `data-testid="login-back"` (class `back`), which calls `showEntry()`.

**Behaviour decided here (spec §1.1):**

| Session | Path | `signInRequested` | Renders |
|---|---|---|---|
| authenticated | any | — | `<sb-shell />` |
| resolving | any | — | nothing |
| anonymous | `/credit` | false | `<sb-public-credit />` |
| anonymous | any other, `/foo` and `/trades/1234` included | false | **`<sb-entry />`** |
| anonymous | any | true | `<sb-login />` |

- The login form keeps its meaning: it renders only once Sign in was pressed.
- **Back** is a `<button type="button">` styled as the About link (it changes the view, not the address); it sits
  beside "About the author" in one wrapping row, `.login-links`, under the form. It shows on every sign-in, so from
  Credit it returns to Credit (the path decides), from the entry page to the entry page.
- When the visitor came from the entry page (`signInSource() === 'entry'`) on a coarse pointer (`!finePointer()`),
  the form skips its username autofocus, so a phone keyboard does not cover the form. A fine pointer, or Credit's
  Sign in, keeps today's autofocus.
- `index.html` gains `<meta name="robots" content="noindex">`: the site is reached by a sent link, not search.

Before Step 1, check that V272-39b is on `main`: `git grep -n "step() === 'totp'" frontend/src/app/shell/login/login.html`
(non-empty). The login edits below go into the file as V272-39b left it: its `@if (step() === 'totp') { … } @else { … }`
around the forms stays; the links row goes after that block, before `</main>`.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/app.spec.ts`:

1. Add the imports `import { readFileSync } from 'node:fs';`, `import { join } from 'node:path';` and
   `import { Entry } from './workspaces/entry/entry';`.
2. Add the stub and the routes, and widen `VIEWS`:

```ts
@Component({ selector: 'sb-entry', template: '' }) class StubEntry {}

const ROUTES: Routes = [
  { path: 'credit', component: Blank },
  { path: 'dashboard', component: Blank },
  { path: 'trades', component: Blank },
  { path: 'trades/:id', component: Blank },
  { path: 'locked', canMatch: [() => false], component: Blank },
];
const VIEWS = ['sb-shell', 'sb-login', 'sb-public-credit', 'sb-entry'];
```

3. In `setup`, add `StubEntry` to the overridden imports, and take the sign-in request as a third argument:

```ts
function setup(status: Status, path = '/', signInRequested = false): void {
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(), provideRouter(ROUTES), provideLocationMocks(),
      provideHttpClient(withInterceptors([errorInterceptor])), provideHttpClientTesting(),
    ],
  });
  TestBed.overrideComponent(App, { set: { imports: [StubShell, StubLogin, StubPublicCredit, StubEntry] } });
  TestBed.inject(Location).go(path);
  patchState(unprotected(session()), status === 'authenticated'
    ? { status, username: 'admin', role: 'admin', signInRequested }
    : { status, username: null, role: null, signInRequested });
  fixture = TestBed.createComponent(App);
  fixture.detectChanges();
}
```

4. Replace the branch table:

```ts
  it.each([
    { status: 'authenticated', path: '/credit', asked: false, shows: ['sb-shell'] },
    { status: 'authenticated', path: '/trades', asked: false, shows: ['sb-shell'] },
    { status: 'unknown', path: '/credit', asked: false, shows: [] },
    { status: 'unknown', path: '/trades', asked: false, shows: [] },
    { status: 'anonymous', path: '/credit', asked: false, shows: ['sb-public-credit'] },
    { status: 'anonymous', path: '/credit?ref=cv', asked: false, shows: ['sb-public-credit'] },
    { status: 'anonymous', path: '/trades', asked: false, shows: ['sb-entry'] },
    { status: 'anonymous', path: '/trades/1234', asked: false, shows: ['sb-entry'] },
    { status: 'anonymous', path: '/', asked: false, shows: ['sb-entry'] },
    { status: 'anonymous', path: '/credits', asked: false, shows: ['sb-entry'] },
    { status: 'anonymous', path: '/foo', asked: false, shows: ['sb-entry'] },
    { status: 'anonymous', path: '/credit', asked: true, shows: ['sb-login'] },
    { status: 'anonymous', path: '/foo', asked: true, shows: ['sb-login'] },
    { status: 'anonymous', path: '/', asked: true, shows: ['sb-login'] },
  ] as const)('renders $shows for $status on $path (Sign in pressed: $asked)', ({ status, path, asked, shows }) => {
    setup(status, path, asked);
    expect(rendered()).toEqual(shows);
  });
```

5. In the existing tests, the anonymous non-Credit view is now the entry page. Change `'follows navigation while
   anonymous: login on /trades, the public page on /credit'` to expect `['sb-entry']` on `/trades` (both times) and
   rename it `'follows navigation while anonymous: the entry page on /trades, the public page on /credit'`; in
   `'re-reads the path on %s, leaving the public page for login'` expect `['sb-entry']` and rename `… for the entry
   page`; in the expiry `it.each`, change the `/trades` row to `['sb-entry']`.

6. Add, inside the `describe('App, the auth gate …'` block:

```ts
  it('exposes entryView: true off Credit until Sign in is pressed', () => {
    setup('anonymous', '/foo');
    expect(fixture.componentInstance.entryView()).toBe(true);
    session().requestSignIn();
    expect(fixture.componentInstance.entryView()).toBe(false);
  });

  it('swaps the entry page for the login form on Sign in, and back on Back', () => {
    setup('anonymous', '/trades');
    session().requestSignIn();
    fixture.detectChanges();
    expect(rendered()).toEqual(['sb-login']);
    session().showEntry();
    fixture.detectChanges();
    expect(rendered()).toEqual(['sb-entry']);
  });

  it('keeps a deep link through Sign in → Back → Open the demo, and lands on it (SR58)', async () => {
    setup('anonymous', '/trades/1234');
    patchState(unprotected(session()), { redirectTo: '/trades/1234', demoAvailable: true });
    session().requestSignIn();
    fixture.detectChanges();
    session().showEntry();
    fixture.detectChanges();
    expect(rendered()).toEqual(['sb-entry']);
    const done = session().startDemo();
    TestBed.inject(HttpTestingController).expectOne((r) => r.method === 'POST' && r.url === '/api/v1/session/demo')
      .flush({ authenticated: true, username: 'demo', role: 'viewer', demo: true,
        demo_expires_at: '2026-12-21T18:00:00+00:00' });
    expect(await done).toEqual({ ok: true });
    await settle();
    expect(rendered()).toEqual(['sb-shell']);
    expect(TestBed.inject(Router).url).toBe('/trades/1234');
  });

  it('lands an ended demo on the entry page, marked ended', async () => {
    setup('authenticated', '/');
    patchState(unprotected(session()), { role: 'viewer', username: 'demo', demo: true,
      demoExpiresAt: '2026-12-21T18:00:00+00:00' });
    await go('/trades');
    session().expire();
    fixture.detectChanges();
    expect(rendered()).toEqual(['sb-entry']);
    expect(session().ended()).toBe('demo');
  });
```

7. Add after that `describe` block:

```ts
describe('App, the entry page for real (v279 §1.1, §4)', () => {
  it('makes no request beyond the boot GET /session', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(), provideRouter(ROUTES), provideLocationMocks(),
        provideHttpClient(withInterceptors([errorInterceptor])), provideHttpClientTesting(),
      ],
    });
    TestBed.overrideComponent(App, { set: { imports: [StubShell, StubLogin, StubPublicCredit, Entry] } });
    TestBed.inject(Location).go('/foo');
    const backend = TestBed.inject(HttpTestingController);
    const booted = session().boot();
    backend.expectOne('/api/v1/session')
      .flush({ authenticated: false, username: null, role: null, demo_available: true });
    await booted;
    fixture = TestBed.createComponent(App);
    await settle();
    expect(rendered()).toEqual(['sb-entry']);
    expect((fixture.nativeElement as HTMLElement).querySelector('[data-testid="entry-open-demo"]')).not.toBeNull();
    expect(backend.match(() => true)).toEqual([]);
  });
});

describe('index.html (v279 Decisions: indexing)', () => {
  it('asks search engines not to index the site', () => {
    const source = readFileSync(join(process.cwd(), 'src/index.html'), 'utf8');
    expect(source).toContain('<meta name="robots" content="noindex">');
  });
});
```

In `frontend/src/app/shell/login/login.spec.ts`:

1. Add the imports `import { ViewportService } from '../../ui/breakpoints';` and
   `import { viewportStub } from '../../ui/testing/viewport-stub';`, and the helper
   `const back = () => el().querySelector<HTMLButtonElement>('[data-testid="login-back"]')!;`.
2. Replace the first test (`'offers the link after the form, …'`):

```ts
  it('offers the links after the form, inside the login page: Back, then About the author at /credit', () => {
    expect(about().textContent!.trim()).toBe('About the author');
    expect(about().getAttribute('href')).toBe('/credit');
    const row = about().parentElement!;
    expect(row.matches('.login-links')).toBe(true);
    expect(row.parentElement!.matches('main.login')).toBe(true);
    expect(row.previousElementSibling!.matches('form')).toBe(true);
    expect(row.firstElementChild).toBe(back());
  });
```

3. Add:

```ts
describe('Login: Back (v279 §1.1)', () => {
  it('is a button that changes the view, not the address', () => {
    expect(back().tagName).toBe('BUTTON');
    expect(back().type).toBe('button');
    expect(back().textContent!.trim()).toBe('Back');
  });

  it('returns to the entry page without the stale error and keeps the deep link', () => {
    patchState(unprotected(session()), { redirectTo: '/trades/1234', error: 'Invalid username or password.' });
    session().requestSignIn();
    back().click();
    expect(session().signInRequested()).toBe(false);
    expect(session().error()).toBeNull();
    expect(session().takeRedirect()).toBe('/trades/1234');
  });
});

describe('Login: autofocus (v279 §1.1)', () => {
  function remount(source: 'entry' | null, finePointer: boolean): void {
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideRouter([{ path: 'credit', component: Blank }]), provideLocationMocks(),
        provideHttpClient(withInterceptors([errorInterceptor])), provideHttpClientTesting(),
        { provide: ViewportService, useValue: viewportStub('xs', { finePointer }) },
      ],
    });
    patchState(unprotected(TestBed.inject(SessionStore)), { signInRequested: true, signInSource: source });
    fixture = TestBed.createComponent(Login);
    backend = TestBed.inject(HttpTestingController);
    fixture.detectChanges();
  }
  const usernameInput = () => el().querySelector<HTMLInputElement>('sb-text-input input')!;

  it.each([
    { source: 'entry' as const, finePointer: false, focused: false },
    { source: 'entry' as const, finePointer: true, focused: true },
    { source: null, finePointer: false, focused: true },
    { source: null, finePointer: true, focused: true },
  ])('from $source on a fine pointer $finePointer: username focused $focused', ({ source, finePointer, focused }) => {
    remount(source, finePointer);
    expect(document.activeElement === usernameInput()).toBe(focused);
  });
});
```

4. In `describe('Login styles (v275)'`, add to the test:

```ts
    expect(ruleBody(css, '.back')).toContain('min-height: var(--hit-min);');
    expect(ruleBody(css, '.login-links')).toContain('flex-wrap: wrap;');
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/app.spec.ts`
Expected: FAIL — `sb-login` renders where `sb-entry` is expected; `entryView` is undefined; no robots meta.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/login/login.spec.ts`
Expected: FAIL — no `[data-testid="login-back"]`, no `.login-links`; the entry/coarse row is still focused.

- [ ] **Step 3: Implement**

In `frontend/src/app/app.ts`, import `Entry` from `./workspaces/entry/entry`, add it to `imports`
(`[Shell, Login, PublicCredit, Entry]`), and make the template:

```ts
  template: `
    @if (session.isAuthenticated()) {
      <sb-shell />
    } @else if (session.isResolving()) {
      <!-- deliberately empty -->
    } @else if (publicCredit()) {
      <sb-public-credit />
    } @else if (entryView()) {
      <sb-entry />
    } @else {
      <sb-login />
    }
  `,
```

Add under `publicCredit`:

```ts
  /** v279 (spec §1.1): every other anonymous path -- unknown ones such as
   *  `/foo` included -- shows the entry page until Sign in is pressed; the
   *  login form then renders only because it was asked for. */
  readonly entryView = computed(() => !this.onCredit() && !this.session.signInRequested());
```

and in the class doc comment replace "One of three things renders: the application, the login form, or -- for an
anonymous visitor on `/credit` who has not pressed Sign in -- the public Credit page (v275, spec v274 B1)." with
"One of four things renders: the application; for an anonymous visitor who has not pressed Sign in, the public
Credit page on `/credit` (v275) or the entry page anywhere else (v279); or the login form once Sign in was
pressed."

In `frontend/src/app/shell/login/login.ts`, inject the viewport and change `ngAfterViewInit`, then add `back()`:

```ts
import { ViewportService } from '../../ui/breakpoints';
```

```ts
  private readonly viewport = inject(ViewportService);

  /** v279 (spec §1.1): from the entry page on a coarse pointer the form
   *  does not autofocus, so the phone keyboard does not cover it. */
  ngAfterViewInit(): void {
    if (this.session.signInSource() === 'entry' && !this.viewport.finePointer()) return;
    this.usernameField()?.nativeElement.querySelector('input')?.focus();
  }

  /** v279 (spec §1.1): Back -- the page the visitor came from (the entry
   *  page, or Credit on /credit), no stale error, the deep link kept. */
  protected back(): void {
    this.session.showEntry();
  }
```

In `frontend/src/app/shell/login/login.html`, replace the About link (and its comment) after the forms with:

```html
  <!-- v275, v279 (spec §1.1): the ways back, under the form. Back changes
       the view (SessionStore.showEntry); About the author is a real link,
       so a new tab works, and a plain click also clears the request. -->
  <div class="login-links">
    <button type="button" class="back" data-testid="login-back" (click)="back()">Back</button>
    <a class="about" routerLink="/credit" (click)="showCredit($event)">About the author</a>
  </div>
```

In `frontend/src/app/shell/login/login.component.scss`, replace the `.about` rule with:

```scss
/* v275, v279 (spec §1.1): Back and "About the author", side by side under
   the form, wrapping at 390. Touch-sized; the accent says they lead away. */
.login-links {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: var(--space-14);
}
.about,
.back {
  display: inline-flex;
  align-items: center;
  min-height: var(--hit-min);
  color: var(--accent);
  font-size: var(--text-table);
}
.back {
  padding: 0;
  border: 0;
  background: none;
  font-family: inherit;
  cursor: pointer;
  text-decoration: underline;
}
.back:focus-visible {
  outline: 1px solid var(--accent);
  outline-offset: 2px;
}
```

In `frontend/src/index.html`, after the viewport meta (line 7), add:

```html
  <!-- v279 (Decisions: indexing): the site is reached by a sent link, not
       by search; the entry page is public, so say so before a crawler finds it. -->
  <meta name="robots" content="noindex">
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/app.spec.ts`
Expected: PASS — the 14 branch rows and every other gate test.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/login/login.spec.ts`
Expected: PASS.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/login/login-totp.spec.ts`
Expected: PASS (V272-39b's code step is untouched).

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/all-sources.spec.ts`
Expected: PASS (`index.html` is in its source set; the new meta carries no colour literal).

Run: `cd frontend && npx eslint src/app/app.ts src/app/app.spec.ts src/app/shell/login`
Expected: no problems.

- [ ] **Step 5: Check the three widths**

Run `cd frontend && npx ng serve` signed out and open `/app/dashboard` (the dev server's entry URL; a cold
`/app/<other route>` bounces by design) at 390, 768 and 1440 in both themes. Expected: the entry page at each width; Sign in → the
login form with Back and About the author on one row (wrapping only if the row does not fit at 390); Back → the
entry page again. On a touch emulation at 390, pressing Sign in on the entry page leaves the keyboard closed. From the
entry page's About the author, Credit's Sign in → the form, Back → the Credit page. V279-23 audits the entry page's states.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/app.ts frontend/src/app/app.spec.ts frontend/src/app/shell/login/login.ts \
  frontend/src/app/shell/login/login.html frontend/src/app/shell/login/login.component.scss \
  frontend/src/app/shell/login/login.spec.ts frontend/src/index.html
git commit -m "feat(ui): anonymous visitors land on the entry page; Back on the login form; noindex (V279-18)"
```


### Task V279-18b: Entry footer shows the version

**Model:** sonnet — one optional model key, one store field read through the existing `fromIdentity`, and one
footer line, each against a fixed contract with test helpers already in the same specs.

(Added 2026-12-21 by the partner's decision, spec § 1.2 item 6 and § 2.2. This supersedes part 5's header line
"The entry footer carries no version" and V279-16's "the footer has no version": the version now rides the boot
`GET /session` answer, so the entry page still makes no request of its own.)

**Files:**
- Modify: `frontend/src/app/api/models.ts` (`Identity.versions?`)
- Modify: `frontend/src/app/stores/session.store.ts` (`SessionState.versions`, `initial`, `fromIdentity`, new
  `identityVersions`)
- Modify: `frontend/src/app/stores/session.store.spec.ts` (new `describe` at the end of `describe('SessionStore', ...)`)
- Modify: `frontend/src/app/workspaces/entry/entry.ts` (new `entryVersionLine`, `versionLine`, the footer line)
- Modify: `frontend/src/app/workspaces/entry/entry.component.scss` (`.entry-version`)
- Modify: `frontend/src/app/workspaces/entry/entry.spec.ts`

**Interfaces:**
- Consumes: the anonymous body's `versions: {"ui": str, "bot": str}` (V279-6b; absent from every authenticated
  body and from an older server); `Versions` (`models.ts:159`, `ui`, `bot`, `last_updated`); V279-11's `Identity`
  with `demo_available?`, `demo?`, `demo_expires_at?`; V279-12's `fromIdentity(identity)` returning
  `Pick<SessionState, 'status' | 'username' | 'role' | 'demo' | 'demoExpiresAt' | 'demoAvailable'>` and its
  `initial`; V279-12b's `expire()` and `logout()` patches (left untouched here); V279-16's `Entry` with
  `private readonly session = inject(SessionStore)`, `footer.entry-foot`, `a.entry-about`, `p.entry-paper`, the
  spec's `mount(available = true)`, `settle()`, `el()`, `text()`, `backend`; V279-16b's `componentCss`/`ruleBody`
  import and `describe('Entry styles (v279, three widths)')`; V279-17's `computed` import in `entry.ts`.
- Produces: `Identity.versions?: Pick<Versions, 'ui' | 'bot'>`; state `versions: Pick<Versions, 'ui' | 'bot'> | null`
  (readable as `store.versions()`); `export function entryVersionLine(versions: Pick<Versions, 'ui' | 'bot'> | null):
  string | null` (`'ui x.y.z · bot x.y.z'`, null when absent); the footer's `<p class="entry-version"
  data-testid="entry-version">`, rendered only when the line is not null. V279-23's `entry:*` audit states see it
  when their stubbed `/session` body carries `versions`.

**Behaviour, from spec § 1.2 item 6 and § 2.2:**

| Answer / call | `versions` |
|---|---|
| `boot()` anonymous, `versions` with string `ui` and `bot` | `{ ui, bot }` (nothing else copied) |
| `boot()` anonymous, `versions` absent or malformed (older server) | `null` — the footer omits the line |
| any authenticated answer (`boot`, `login`, `submitCode`, `startDemo`) | `null`, even if a `versions` key came along (fails closed, as `demoAvailable` does) |
| `expire()`, `logout()` | untouched (no new answer; a rejected password keeps the line, the reload after `logout` boots again) |

The footer order at every width is About the author, the version, the paper line; `.entry-foot` already wraps
(`flex-wrap: wrap`, V279-16b), so at 390 each item takes its own line where the row does not fit. The version
never breaks inside itself (`white-space: nowrap`) and uses tabular figures, as the rail's hint reads.

- [ ] **Step 1: Write the failing tests**

1a. Append inside `describe('SessionStore', () => { ... })` of `frontend/src/app/stores/session.store.spec.ts`,
after V279-12b's block:

```ts
  /* -- v279: the version the entry footer shows -------------------------- */

  describe('app version on the anonymous answer (v279 §1.2.6)', () => {
    const VERSIONS = { ui: '1.60.0', bot: '2.25.0' };
    const ANON = { authenticated: false, username: null, role: null, demo_available: true };

    const bootWith = (body: object) => {
      const done = store.boot('/');
      backend.expectOne('/api/v1/session').flush(body);
      return done;
    };

    it('starts with no version', () => {
      expect(store.versions()).toBeNull();
    });

    it('reads ui and bot off the anonymous answer', async () => {
      await bootWith({ ...ANON, versions: VERSIONS });
      expect(store.versions()).toEqual(VERSIONS);
    });

    it('copies only ui and bot, never the build time', async () => {
      await bootWith({ ...ANON, versions: { ...VERSIONS, last_updated: '2026-12-21 06:00 UTC' } });
      expect(store.versions()).toEqual(VERSIONS);
    });

    it('has no version when an older server omits it', async () => {
      await bootWith(ANON);
      expect(store.versions()).toBeNull();
    });

    it.each([
      ['a missing bot', { ui: '1.60.0' }],
      ['a number', { ui: 1, bot: '2.25.0' }],
      ['null', null],
    ])('has no version for %s', async (_label, versions) => {
      await bootWith({ ...ANON, versions });
      expect(store.versions()).toBeNull();
    });

    it('fails closed on versions inside an authenticated answer', async () => {
      await bootWith({ authenticated: true, username: 'admin', role: 'admin', versions: VERSIONS });
      expect(store.versions()).toBeNull();
    });

    it('drops the version once a demo is minted', async () => {
      await bootWith({ ...ANON, versions: VERSIONS });
      const done = store.startDemo();
      backend.expectOne('/api/v1/session/demo').flush({
        authenticated: true, username: 'demo', role: 'viewer', demo: true, demo_expires_at: '2026-12-21T18:00:00+00:00',
      });
      expect(await done).toEqual({ ok: true });
      expect(store.versions()).toBeNull();
    });

    it('keeps the version through an anonymous expiry (a rejected password)', async () => {
      await bootWith({ ...ANON, versions: VERSIONS });
      store.expire();
      expect(store.versions()).toEqual(VERSIONS);
    });
  });
```

1b. In `frontend/src/app/workspaces/entry/entry.spec.ts`, add `entryVersionLine` to the `./entry` import (the tests use
literal versions, so no model import). Add after `describe('Entry: requests and live parts (v279 §1.1)')`:

```ts
describe('Entry: the version in the footer (v279 §1.2.6)', () => {
  const VERSIONS = { ui: '1.60.0', bot: '2.25.0' };

  async function mountWith(versions: { ui: string; bot: string } | null, available = true): Promise<void> {
    await mount(available);
    patchState(unprotected(session()), { versions });
    await settle();
  }

  it('words the line the way the rail does, without the build time', () => {
    expect(entryVersionLine(VERSIONS)).toBe('ui 1.60.0 · bot 2.25.0');
    expect(entryVersionLine(null)).toBeNull();
  });

  it('shows the version between About the author and the paper line', async () => {
    await mountWith(VERSIONS);
    const foot = el().querySelector('footer.entry-foot')!;
    expect(text(foot.querySelector('[data-testid="entry-version"]'))).toBe('ui 1.60.0 · bot 2.25.0');
    expect([...foot.children].map((child) => child.className)).toEqual(['entry-about', 'entry-version', 'entry-paper']);
  });

  it('omits the line when the anonymous answer carried no version', async () => {
    await mountWith(null);
    expect(el().querySelector('[data-testid="entry-version"]')).toBeNull();
    expect(el().querySelector('footer.entry-foot .entry-about')).not.toBeNull();
    expect(el().querySelector('footer.entry-foot .entry-paper')).not.toBeNull();
  });

  it('shows it with the demo off too', async () => {
    await mountWith(VERSIONS, false);
    expect(text(el().querySelector('[data-testid="entry-version"]'))).toBe('ui 1.60.0 · bot 2.25.0');
  });

  it.each([true, false])('still issues no request of its own with a version shown (demo %s)', async (available) => {
    await mountWith(VERSIONS, available);
    expect(backend.match(() => true)).toEqual([]);
  });
});
```

1c. Inside `describe('Entry styles (v279, three widths)', ...)` (V279-16b), add:

```ts
  it('keeps the version on one line, muted, with tabular figures', () => {
    const rule = ruleBody(css, '.entry-version');
    expect(rule).toContain('white-space: nowrap;');
    expect(rule).toContain('color: var(--text-muted);');
    expect(rule).toContain('font-variant-numeric: tabular-nums;');
    expect(ruleBody(css, '.entry-foot')).toContain('flex-wrap: wrap;');
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/session.store.spec.ts`
Expected: FAIL — `store.versions is not a function` (TypeScript also reports `versions` unknown on the state).

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/entry/entry.spec.ts`
Expected: FAIL — `entryVersionLine` is not exported; no `.entry-version` rule.

- [ ] **Step 3: Implement**

3a. `frontend/src/app/api/models.ts`, inside `interface Identity`, after `demo_expires_at?` (V279-11):

```ts
  /** v279: on the anonymous answer only -- the release lines the entry footer
   *  shows (`ui x.y.z · bot x.y.z`). Never the build time, which stays behind
   *  the auth-guarded /health. Absent from an older server: no line. */
  versions?: Pick<Versions, 'ui' | 'bot'>;
```

(`Versions` is declared in the same file, `models.ts:159`; no import.)

3b. `frontend/src/app/stores/session.store.ts`. Add `Versions` to the existing type import from
`'../api/models'` (beside `Identity`). At the end of `interface SessionState`, after `signInSource` (V279-12):

```ts
  /** v279: the app version the anonymous answer carried, for the entry footer.
   *  Fails closed: null when absent or malformed, and null on any
   *  authenticated answer (the shell reads its version from /health). */
  versions: Pick<Versions, 'ui' | 'bot'> | null;
```

`initial` gains `versions: null,`. Above `fromIdentity`, add:

```ts
/** v279: ui and bot off an anonymous answer, when both are strings; null otherwise. */
function identityVersions(identity: Identity): Pick<Versions, 'ui' | 'bot'> | null {
  const versions = identity.versions as Partial<Record<'ui' | 'bot', unknown>> | null | undefined;
  if (identity.authenticated || !versions) return null;
  const { ui, bot } = versions;
  return typeof ui === 'string' && typeof bot === 'string' ? { ui, bot } : null;
}
```

`fromIdentity` (V279-12) — its `Pick` gains `'versions'` and its result one line:

```ts
function fromIdentity(
  identity: Identity,
): Pick<SessionState, 'status' | 'username' | 'role' | 'demo' | 'demoExpiresAt' | 'demoAvailable' | 'versions'> {
  const authenticated = identity.authenticated;
  const demo = authenticated && identity.demo === true;
  return {
    status: authenticated ? 'authenticated' : 'anonymous',
    username: identity.username,
    role: authenticated ? identity.role ?? null : null,
    demo,
    demoExpiresAt: demo ? identity.demo_expires_at ?? null : null,
    demoAvailable: !authenticated && identity.demo_available === true,
    versions: identityVersions(identity),
  };
}
```

Every caller already spreads `fromIdentity(...)` (`boot`, `login`, `submitCode`, `startDemo`), so no call site
changes. Leave `expire()` and `logout()` as V279-12b left them.

3c. `frontend/src/app/workspaces/entry/entry.ts`. Add `Versions` to the type import from `'../../api/models'`
(add the import if the file has none: `import type { Versions } from '../../api/models';`). Below `entryAt`:

```ts
/** v279 §1.2.6: the footer's version, worded as the rail's hint without the
 *  build time; null when the anonymous answer carried none. */
export function entryVersionLine(versions: Pick<Versions, 'ui' | 'bot'> | null): string | null {
  return versions ? `ui ${versions.ui} · bot ${versions.bot}` : null;
}
```

In the template, the footer becomes:

```html
      <footer class="entry-foot">
        <a class="entry-about" routerLink="/credit">About the author</a>
        @if (versionLine(); as line) {
          <p class="entry-version" data-testid="entry-version">{{ line }}</p>
        }
        <p class="entry-paper">Paper trading only. Nothing here is financial advice.</p>
      </footer>
```

In the class, beside `available`:

```ts
  /** v279 §1.2.6: from the boot GET /session; this page makes no request of its own. */
  protected readonly versionLine = computed(() => entryVersionLine(this.session.versions()));
```

The component's doc comment keeps "no request of its own"; add "the boot answer also carries the version the
footer shows" after "whether the demo is available".

3d. `frontend/src/app/workspaces/entry/entry.component.scss`, directly after `.entry-about`:

```scss
.entry-version {
  margin: 0;
  color: var(--text-muted);
  font-size: var(--text-table);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
```

No width rule: `.entry-foot` already wraps and the line is short (about 22 characters), so it fits a 390 row
alone.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/session.store.spec.ts`
Expected: PASS — the new block and every existing test (boot, login, TOTP, demo, expiry, logout, Credit).

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/entry/entry.spec.ts`
Expected: PASS — the new blocks and V279-16..17's tests (the footer's About the author and paper line unchanged).

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/api/api-client.spec.ts`
Expected: PASS (the model change is additive).

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/ui/all-sources.spec.ts`
Expected: PASS (the new rule uses tokens only).

Run: `cd frontend && npx eslint src/app/api/models.ts src/app/stores/session.store.ts src/app/stores/session.store.spec.ts src/app/workspaces/entry`
Expected: no problems.

- [ ] **Step 5: Check the three widths**

Run the local admin from `.env`'s values (`python admin_ui.py`) and `cd frontend && npx ng serve`, signed out, and
open `/app/dashboard` (the dev server's entry URL; a cold `/app/<other route>` bounces by design) at 390, 768 and
1440 in both themes. Expected: the footer shows About the author, `ui x.y.z · bot x.y.z` matching `VERSION.json`,
and the paper line; at 390 the items wrap onto their own lines with no horizontal scroll and the version never
breaks inside; at 768 and 1440 they sit on one row where it fits. In the network panel, the page's only request
is the boot `GET /api/v1/session` (no `/health`). Signing in shows the rail's version as before.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/api/models.ts frontend/src/app/stores/session.store.ts \
  frontend/src/app/stores/session.store.spec.ts frontend/src/app/workspaces/entry/entry.ts \
  frontend/src/app/workspaces/entry/entry.component.scss frontend/src/app/workspaces/entry/entry.spec.ts
git -c user.email=caominhgiahuy@gmail.com commit -m "feat(ui): the entry footer shows the app version from the boot session answer (V279-18b)"
```
