# v272 Security hardening — Part 11: the SPA's two-step sign-in, Security tab and security log

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [`docs/superpowers/specs/2026-12-11-v272-security-hardening-design.md`](../specs/2026-12-11-v272-security-hardening-design.md) (Part C — C2, C3, C4, C6; Testing → Frontend)

**Index:** [`2026-12-11-v272-security-hardening_0-index.md`](2026-12-11-v272-security-hardening_0-index.md) — Goal, Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there; every task below implicitly includes its Global Constraints. **Commit steps here carry a single subject line, no trailer** (partner's rule; overrides the Global Constraints' `Co-Authored-By` line).

Tasks: V272-39 / V272-39b (the sign-in's TOTP step: store and client, then the form), V272-40 / V272-40b (System → Security: client and a tab-scoped `SecurityStore`, then the tab), V272-41 (the security-log panel on System → Logs). Split at write time for the 20 KB task cap.

**Backend contracts consumed** (all committed in earlier parts):

| Route | Answer | Refusals |
|---|---|---|
| `POST /api/v1/session` (V272-31) | identity, or `{"step": "totp"}` for an enrolled admin | 401 `auth`, 429 `rate_limited`, 503 `unavailable` (enrolled, no key) |
| `POST /api/v1/session/totp` (V272-31b) | identity | 400 `totp_invalid`, 400 `totp_expired`, 429 `rate_limited`, 503 `unavailable` — **never 401** |
| `GET /api/v1/system/security` (V272-30b) | `{"totp": {enrolled, pending, enrolled_at, recovery_codes_left, key_available}}` | — |
| `POST /api/v1/system/security/totp/enrol` | `{"qr_svg", "secret_b32"}` | 409 `conflict`, 503 `unavailable` |
| `POST /api/v1/system/security/totp/confirm` `{"code"}` | `{"recovery_codes": [10]}` | 400 `totp_invalid`, 409 `conflict`, 503 |
| `POST /api/v1/system/security/recovery-codes` `{"code"}` (V272-32) | `{"recovery_codes": [10]}` | 400 `totp_invalid`, 409 `not_enrolled`, 429, 503 |
| `DELETE /api/v1/system/security/totp` `{"code"}` (V272-32) | the `totp` status object | same as above |
| `GET /api/v1/system/tokens` (V272-34b) | `{"tokens": [...]}` newest first | — |
| `POST /api/v1/system/tokens` `{name, scope, expires_days}` | **201** `{"token", "item"}` | 400 `invalid` |
| `DELETE /api/v1/system/tokens/<id>` | `{"item"}` (`state: "revoked"`) | 404 `not_found` |
| `GET /api/v1/system/security-events` (V272-38b) | `{"events": [{ts, kind, principal, ip, outcome, detail}]}` newest first, ≤ 50 | 503 `unavailable` |

**Screens and widths** (`docs/claude/ui-design.md`): the login panel is one 280 px column at every width, so the code step needs no breakpoint, only 44 px targets (`sb-hit`) on its two text buttons. The Security tab and the log panel are `sb-panel`s that stack; both tables declare `compact` slots so `sb-data-table` draws phone cards and the row drawer, and page client-side (`clientPaging`: 10 rows desktop, 5 compact, the saved choice per device class). Recovery codes are a two-column grid from `sm` and one column below; the QR is at most 200 px and shrinks with its container; the secret and the minted token wrap (`overflow-wrap: anywhere`), never scroll the page.

**Frontend verification:** `cd frontend && npx ng test --include <spec>`; before committing a regex edit, `grep -nP "\x08" <changed .ts files>` must print nothing.

# Phase 11 — The SPA side of the auth layer

### Task V272-39: Two-step sign-in in the session store and the API client

**Model:** sonnet — a store state and two client methods against a fixed server contract; the trap is the 400-not-401 rule, already pinned by the server.

(Split at write time for the 20 KB cap: the login form's code step and `login-totp.spec.ts` are V272-39b, directly below.)

**Files:**
- Modify: `frontend/src/app/api/models.ts` (after `Identity`: `TotpStep`)
- Modify: `frontend/src/app/api/api-client.ts` (`login` return type; new `loginTotp`)
- Modify: `frontend/src/app/stores/session.store.ts` (`step`, `submitCode`, `cancelTotp`, `loginError`, `expire`, `logout`)
- Modify: `frontend/src/app/auth/write-calls.ts` (`loginTotp: 'public'`)
- Modify: `frontend/src/app/auth/write-calls.spec.ts` (the public gate is now three methods)
- Test: `frontend/src/app/stores/session.store.spec.ts`

**Interfaces:**
- Consumes: `POST /api/v1/session` → `{"step": "totp"}` for an enrolled admin, 503 `unavailable` when enrolled without a key (V272-31); `POST /api/v1/session/totp` body `{"code"}` or `{"recovery_code"}` → identity; 400 `totp_invalid` ("That code is not valid." / "Enter the 6-digit code or one recovery code."), 400 `totp_expired` ("The sign-in step expired. Enter your password again."), 429 `rate_limited` + `Retry-After`, 503 `unavailable` (V272-31b). `ApiError(code, status, message)` built by `errorInterceptor` from the v1 error body.
- Produces: `models.TotpStep { step: 'totp' }`; `ApiClient.login(username, password): Observable<Identity | TotpStep>`; `ApiClient.loginTotp(body: { code?: string; recovery_code?: string }): Observable<Identity>`; `SessionState.step: 'password' | 'totp'` (read as `store.step()`); `SessionStore.submitCode(code: string, recovery: boolean): Promise<void>`; `SessionStore.cancelTotp(): void`; exported `isTotpStep(answer: Identity | TotpStep): answer is TotpStep` and `normaliseCode(raw: string, recovery: boolean): string` from `session.store.ts`. V272-39b's form reads `step`, `error`, `submitting` and calls `submitCode` / `cancelTotp`.

**Behaviour decided here:**
- The password step's `{"step": "totp"}` leaves the store `anonymous` with `step = 'totp'`, `error = null`, `submitting = false`. Nothing is authenticated until `/session/totp` answers an identity.
- `submitCode` sends `{"code": <digits, whitespace removed>}` or, with `recovery`, `{"recovery_code": <trimmed>}`. Success → `fromIdentity(...)` and `step = 'password'`. `totp_expired` → `step = 'password'` with the server's message (the form shows the password fields again, still filled). Any other refusal keeps `step = 'totp'` and shows the message.
- `loginError` shows the server's own message for `rate_limited`, `totp_invalid`, `totp_expired`, and for `unavailable` **with status 503** (the admin answered: "missing ADMIN_TOTP_KEY"); status 0 stays "Could not reach the admin. Is it running?". Table-driven, no new branch chain.
- `expire()` and `logout()` reset `step` to `'password'`, so a 401 from anywhere never leaves a stale code form.

- [ ] **Step 1: Write the failing tests**

Append inside the top-level `describe('SessionStore', ...)` of `frontend/src/app/stores/session.store.spec.ts`, after the `role (v207)` block:

```ts
  /* -- two-step admin sign-in (v272 C2) -------------------------------- */

  describe('the TOTP step (v272)', () => {
    const TOTP_URL = '/api/v1/session/totp';
    const refuse = (code: string, status: number, message: string) =>
      [{ error: { code, message } }, { status, statusText: 'x' }] as const;

    async function toCodeStep(): Promise<void> {
      await boot(false, null);
      const done = store.login('admin', 'right');
      backend.expectOne('/api/v1/session').flush({ step: 'totp' });
      await done;
    }

    it('stops at the code step without a session after a good admin password', async () => {
      await toCodeStep();
      expect(store.step()).toBe('totp');
      expect(store.isAuthenticated()).toBe(false);
      expect(store.error()).toBeNull();
      expect(store.submitting()).toBe(false);
    });

    it('signs in with the code, sent without spaces', async () => {
      await toCodeStep();
      const done = store.submitCode(' 123 456 ', false);
      const req = backend.expectOne(TOTP_URL);
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({ code: '123456' });
      req.flush({ authenticated: true, username: 'admin', role: 'admin' });
      await done;
      expect(store.isAuthenticated()).toBe(true);
      expect(store.isAdmin()).toBe(true);
      expect(store.step()).toBe('password');
    });

    it('sends a recovery code as recovery_code, trimmed', async () => {
      await toCodeStep();
      const done = store.submitCode('  abcde-fghij ', true);
      const req = backend.expectOne(TOTP_URL);
      expect(req.request.body).toEqual({ recovery_code: 'abcde-fghij' });
      req.flush({ authenticated: true, username: 'admin', role: 'admin' });
      await done;
      expect(store.isAuthenticated()).toBe(true);
    });

    it('keeps the code step and shows the server text for a wrong code', async () => {
      await toCodeStep();
      const done = store.submitCode('000000', false);
      backend.expectOne(TOTP_URL).flush(...refuse('totp_invalid', 400, 'That code is not valid.'));
      await done;
      expect(store.step()).toBe('totp');
      expect(store.error()).toBe('That code is not valid.');
      expect(store.submitting()).toBe(false);
      expect(store.isResolving()).toBe(false); // a 400 never reaches UnauthorizedService
    });

    it('shows the lockout message on 429 and stays on the code step', async () => {
      await toCodeStep();
      const done = store.submitCode('000000', false);
      backend.expectOne(TOTP_URL).flush(
        ...refuse('rate_limited', 429, 'Too many failed sign-ins. Try again in 15 minutes.'),
      );
      await done;
      expect(store.step()).toBe('totp');
      expect(store.error()).toBe('Too many failed sign-ins. Try again in 15 minutes.');
    });

    it('returns to the password step when the pending marker expired', async () => {
      await toCodeStep();
      const done = store.submitCode('123456', false);
      backend.expectOne(TOTP_URL).flush(
        ...refuse('totp_expired', 400, 'The sign-in step expired. Enter your password again.'),
      );
      await done;
      expect(store.step()).toBe('password');
      expect(store.error()).toBe('The sign-in step expired. Enter your password again.');
      expect(store.isAuthenticated()).toBe(false);
    });

    it('says a dead admin is unreachable at the code step too', async () => {
      await toCodeStep();
      const done = store.submitCode('123456', false);
      backend.expectOne(TOTP_URL).error(new ProgressEvent('error'), { status: 0 });
      await done;
      expect(store.step()).toBe('totp');
      expect(store.error()).toContain('Could not reach');
    });

    it('shows the 503 text when 2FA is enrolled but the server has no key', async () => {
      await boot(false, null);
      const done = store.login('admin', 'right');
      backend.expectOne('/api/v1/session').flush(
        ...refuse('unavailable', 503, 'The admin cannot read its 2FA store or is missing ADMIN_TOTP_KEY.'),
      );
      await done;
      expect(store.step()).toBe('password');
      expect(store.error()).toContain('ADMIN_TOTP_KEY');
    });

    it('goes back to the password step on cancel, sending nothing', async () => {
      await toCodeStep();
      store.cancelTotp();
      expect(store.step()).toBe('password');
      expect(store.error()).toBeNull();
      backend.expectNone(TOTP_URL);
    });

    it('drops the code step when the session expires', async () => {
      await toCodeStep();
      store.expire('/dashboard');
      expect(store.step()).toBe('password');
    });
  });
```

In `frontend/src/app/auth/write-calls.spec.ts`, the public-gate test's expectation becomes:

```ts
    expect(publicCalls).toEqual(['login', 'loginTotp', 'logout']);
```

and its title `'keeps sign-in (both steps) and sign-out public, and only those'`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd frontend && npx ng test --include src/app/stores/session.store.spec.ts`
Expected: FAIL — `store.step` and `store.submitCode` are not functions; the 503 test shows "Could not reach the admin".

Run: `cd frontend && npx ng test --include src/app/auth/write-calls.spec.ts`
Expected: FAIL — the public list is still `['login', 'logout']`.

- [ ] **Step 3: Model and client**

In `frontend/src/app/api/models.ts`, directly after `Identity`:

```ts
/** v272 C2: the admin's password step when 2FA is enrolled. No session
 *  exists yet; POST /api/v1/session/totp finishes the sign-in. */
export interface TotpStep {
  step: 'totp';
}
```

In `frontend/src/app/api/api-client.ts` (import `TotpStep`), `login` returns `Observable<Identity | TotpStep>` (same call), and directly below it:

```ts
  /** v272 C2: the second sign-in step. Every refusal is a 400, 429 or 503,
   *  never a 401, so a wrong code cannot trip UnauthorizedService. */
  loginTotp(body: { code?: string; recovery_code?: string }): Observable<Identity> {
    return this.http.post<Identity>(`${this.base}/session/totp`, body, this.skipRouteRefresh);
  }
```

In `frontend/src/app/auth/write-calls.ts`, after `login`: `loginTotp: 'public',            // session.store (V272-39)`.

- [ ] **Step 4: The store**

In `frontend/src/app/stores/session.store.ts`:

1. Import `TotpStep` beside `Identity`. Add `step: 'password' | 'totp';` to `SessionState` with a doc comment ("v272 C2: which sign-in form shows. `totp` only between a good admin password and the code; never a session."), and `step: 'password'` to `initial`.
2. Exported helpers above `loginError`:

```ts
/** True for the password step's "now the code" answer (v272 C2). */
export function isTotpStep(answer: Identity | TotpStep): answer is TotpStep {
  return (answer as TotpStep).step === 'totp';
}

/** What the code step sends: digits without spaces, or a trimmed recovery code. */
export function normaliseCode(raw: string, recovery: boolean): string {
  return recovery ? raw.trim() : raw.replace(/\s+/g, '');
}

/** Refusals whose server text is written for the person signing in. */
const SERVER_WORDED: ReadonlySet<string> = new Set(['rate_limited', 'totp_invalid', 'totp_expired']);
```

3. `loginError` gains one rule before the `isAuth` check: `if (error instanceof ApiError && (SERVER_WORDED.has(error.code) || (error.code === 'unavailable' && error.status === 503))) return error.message;` — this replaces the existing `rate_limited` rule (same behaviour for it). Update the doc comment: the admin answered in each of these cases.
4. `login`: after `firstValueFrom(api.login(...))`, `if (isTotpStep(answer))` patch `{ status: 'anonymous', username: null, role: null, step: 'totp', submitting: false }` and return; otherwise patch `{ ...fromIdentity(answer), step: 'password', submitting: false }`. The catch also sets `step: 'password'`.
5. New methods beside `login`:

```ts
    /** v272 C2: the second sign-in step. An expired pending marker sends the
     *  form back to the password; every other refusal keeps the code form. */
    async submitCode(code: string, recovery: boolean): Promise<void> {
      patchState(store, { submitting: true, error: null });
      const value = normaliseCode(code, recovery);
      try {
        const identity = await firstValueFrom(
          api.loginTotp(recovery ? { recovery_code: value } : { code: value }),
        );
        patchState(store, { ...fromIdentity(identity), step: 'password', submitting: false });
      } catch (error) {
        const expired = error instanceof ApiError && error.code === 'totp_expired';
        patchState(store, {
          submitting: false,
          error: loginError(error),
          step: expired ? 'password' : 'totp',
        });
      }
    },

    /** "Start over": back to the password form. The server's pending marker
     *  lapses on its own in 5 minutes and the next password step replaces it. */
    cancelTotp(): void {
      patchState(store, { step: 'password', error: null });
    },
```

6. `logout` and `expire` add `step: 'password'` to their `patchState`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `cd frontend && npx ng test --include src/app/stores/session.store.spec.ts`
Expected: PASS, the existing login, rate-limit, expiry and deep-link tests included.

Run: `cd frontend && npx ng test --include src/app/auth/write-calls.spec.ts`
Expected: PASS.

Run: `grep -nP "\x08" frontend/src/app/stores/session.store.ts`
Expected: no output.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/api/models.ts frontend/src/app/api/api-client.ts frontend/src/app/stores/session.store.ts frontend/src/app/stores/session.store.spec.ts frontend/src/app/auth/write-calls.ts frontend/src/app/auth/write-calls.spec.ts
git commit -m "feat(v272): session store and client handle the admin's TOTP sign-in step (V272-39)"
```

### Task V272-39b: The login form's code step and "use a recovery code"

**Model:** sonnet — one form's second state on a store V272-39 built; the three-width check is the existing login panel, unchanged in width.

**Files:**
- Modify: `frontend/src/app/ui/form-controls.ts` (`TextInput.inputmode`)
- Modify: `frontend/src/app/shell/login/login.ts`
- Modify: `frontend/src/app/shell/login/login.html`
- Modify: `frontend/src/app/shell/login/login.component.scss`
- Create: `frontend/src/app/shell/login/login-totp.spec.ts`

**Interfaces:**
- Consumes: `SessionStore.step()`, `submitCode(code, recovery)`, `cancelTotp()`, `error()`, `submitting()`, `isAuthenticated()`; `normaliseCode(raw, recovery)` (V272-39).
- Produces: `TextInput.inputmode = input<'numeric' | 'text' | null>(null)` rendered as `[attr.inputmode]` (V272-40b's confirm-code fields use it); exported `CODE_PATTERN = /^\d{6}$/` from `login.ts` (V272-40b reuses it for its code fields).

**Behaviour decided here:**
- `step() === 'totp'` renders a second `<form class="panel" data-step="totp">` **instead of** the password form, in the same 280 px panel: the wordmark, sub-line "two-step sign-in", one hint line, one field, the primary button, then a wrapping row of two text buttons.
- Code mode: field label "Authentication code", `name="code"`, `inputmode="numeric"`, `autocomplete="one-time-code"`; hint "Enter the 6-digit code from your authenticator app."; **Verify** is disabled until `normaliseCode(code, false)` matches `CODE_PATTERN`.
- Recovery mode (the "Use a recovery code" button, `data-action="toggle-recovery"`): label "Recovery code", `name="recovery_code"`, `inputmode="text"`, `autocomplete="off"`; hint "Enter one of your saved recovery codes. Each works once."; Verify enabled for any non-blank text. The same button then reads "Use the authenticator code". Switching mode empties the field.
- "Start over" (`data-action="start-over"`) calls `cancelTotp()` and empties the code and the password (the username stays).
- The code field takes focus when the step appears and when the mode switches.
- The two text buttons carry `class="sb-hit"` (44 px hit area on touch, `ui-design.md` checklist) and wrap onto two lines when the panel is narrow. Errors use the existing amber `.error` paragraph with `role="alert"`.

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/app/shell/login/login-totp.spec.ts`:

```ts
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { authInterceptor, errorInterceptor } from '../../api/interceptors';
import { SessionStore } from '../../stores/session.store';
import { Login } from './login';

/* v272 C2 / spec Testing -> Frontend: login-totp.spec.ts -- wrong code, 429
 * lockout message, expired pending marker returns to step 1, recovery path. */

const SESSION = '/api/v1/session';
const TOTP = '/api/v1/session/totp';
const ADMIN = { authenticated: true, username: 'admin', role: 'admin' };
const refuse = (code: string, status: number, message: string) =>
  [{ error: { code, message } }, { status, statusText: 'x' }] as const;

let fixture: ComponentFixture<Login>;
let backend: HttpTestingController;
let store: InstanceType<typeof SessionStore>;
const el = () => fixture.nativeElement as HTMLElement;
const input = (name: string) => el().querySelector<HTMLInputElement>(`input[name="${name}"]`);
const alertText = () => el().querySelector('[role="alert"]')?.textContent?.trim() ?? null;
const verify = () => el().querySelector<HTMLButtonElement>('form[data-step="totp"] button[type="submit"]')!;

async function settle(): Promise<void> {
  fixture.detectChanges();
  await fixture.whenStable();
  fixture.detectChanges();
}
function type(name: string, value: string): void {
  const field = input(name)!;
  field.value = value;
  field.dispatchEvent(new Event('input'));
  fixture.detectChanges();
}
async function submit(): Promise<void> {
  el().querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }));
  await settle();
}
async function press(action: string): Promise<void> {
  el().querySelector<HTMLButtonElement>(`[data-action="${action}"]`)!.click();
  await settle();
}
async function toCodeStep(): Promise<void> {
  type('username', 'admin');
  type('password', 'right');
  await submit();
  backend.expectOne(SESSION).flush({ step: 'totp' });
  await settle();
}

describe('Login -- the TOTP step (v272)', () => {
  beforeEach(async () => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(withInterceptors([errorInterceptor, authInterceptor])),
        provideHttpClientTesting(),
      ],
    });
    backend = TestBed.inject(HttpTestingController);
    store = TestBed.inject(SessionStore);
    fixture = TestBed.createComponent(Login);
    await settle();
  });

  it('asks for a 6-digit code after a good admin password', async () => {
    await toCodeStep();
    expect(input('password')).toBeNull();
    const code = input('code')!;
    expect(code.getAttribute('inputmode')).toBe('numeric');
    expect(code.getAttribute('autocomplete')).toBe('one-time-code');
    expect(document.activeElement).toBe(code);
    expect(store.isAuthenticated()).toBe(false);
  });

  it('enables Verify only for six digits', async () => {
    await toCodeStep();
    type('code', '12345');
    expect(verify().disabled).toBe(true);
    type('code', '123 456');
    expect(verify().disabled).toBe(false);
  });

  it('keeps the code form and says so on a wrong code', async () => {
    await toCodeStep();
    type('code', '000000');
    await submit();
    backend.expectOne(TOTP).flush(...refuse('totp_invalid', 400, 'That code is not valid.'));
    await settle();
    expect(alertText()).toBe('That code is not valid.');
    expect(input('code')).not.toBeNull();
  });

  it('shows the lockout message on 429', async () => {
    await toCodeStep();
    type('code', '000000');
    await submit();
    backend.expectOne(TOTP).flush(
      ...refuse('rate_limited', 429, 'Too many failed sign-ins. Try again in 15 minutes.'),
    );
    await settle();
    expect(alertText()).toBe('Too many failed sign-ins. Try again in 15 minutes.');
    expect(input('code')).not.toBeNull();
  });

  it('returns to the password form when the pending marker expired', async () => {
    await toCodeStep();
    type('code', '123456');
    await submit();
    backend.expectOne(TOTP).flush(
      ...refuse('totp_expired', 400, 'The sign-in step expired. Enter your password again.'),
    );
    await settle();
    expect(input('code')).toBeNull();
    expect(input('password')).not.toBeNull();
    expect(input('username')!.value).toBe('admin');
    expect(alertText()).toBe('The sign-in step expired. Enter your password again.');
  });

  it('signs in with a recovery code', async () => {
    await toCodeStep();
    await press('toggle-recovery');
    const field = input('recovery_code')!;
    expect(input('code')).toBeNull();
    expect(field.getAttribute('inputmode')).toBe('text');
    expect(el().querySelector('[data-action="toggle-recovery"]')!.textContent!.trim())
      .toBe('Use the authenticator code');
    type('recovery_code', 'abcde-fghij');
    await submit();
    const req = backend.expectOne(TOTP);
    expect(req.request.body).toEqual({ recovery_code: 'abcde-fghij' });
    req.flush(ADMIN);
    await settle();
    expect(store.isAuthenticated()).toBe(true);
  });

  it('starts over without a request and empties the password', async () => {
    await toCodeStep();
    await press('start-over');
    backend.expectNone(TOTP);
    expect(input('password')!.value).toBe('');
    expect(input('username')!.value).toBe('admin');
  });

  it('signs a 2FA-less admin in at the password, with no code step', async () => {
    type('username', 'admin');
    type('password', 'right');
    await submit();
    backend.expectOne(SESSION).flush(ADMIN);
    await settle();
    expect(store.isAuthenticated()).toBe(true);
    expect(input('code')).toBeNull();
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd frontend && npx ng test --include src/app/shell/login/login-totp.spec.ts`
Expected: FAIL — no `input[name="code"]` after the `{"step": "totp"}` answer (the password form still shows).

- [ ] **Step 3: `TextInput.inputmode`**

In `frontend/src/app/ui/form-controls.ts`, `TextInput` gains, beside `autocomplete`:

```ts
  /** v272: the on-screen keyboard to raise -- `numeric` for a one-time
   *  code. Null removes the attribute. */
  readonly inputmode = input<'numeric' | 'text' | null>(null);
```

and its `<input>` gains `[attr.inputmode]="inputmode()"` beside `[attr.autocomplete]`.

- [ ] **Step 4: The component**

In `frontend/src/app/shell/login/login.ts`:
- Import `effect`, `normaliseCode`. Export `export const CODE_PATTERN = /^\d{6}$/;` above the class with a one-line comment (RFC 6238 six digits; V272-40b reuses it).
- New members: `protected readonly step = this.session.step;`, `protected readonly code = signal('')`, `protected readonly recovery = signal(false)`, `private readonly codeField = viewChild('codeField', { read: ElementRef<HTMLElement> })`, and
  `protected readonly codeIncomplete = computed(() => this.recovery() ? this.code().trim() === '' : !CODE_PATTERN.test(normaliseCode(this.code(), false)));`
- A constructor `effect`: read `this.step()` and `this.recovery()`; when the step is `'totp'`, focus `this.codeField()?.nativeElement.querySelector('input')`. (The `viewChild` signal changes after the branch renders, so the effect re-runs with the element present.)
- `submitCode(event: SubmitEvent)` — `preventDefault`; return while `submitting()` or `codeIncomplete()`; `void this.session.submitCode(this.code(), this.recovery())`.
- `toggleRecovery()` — flip `recovery`, empty `code`.
- `startOver()` — `this.session.cancelTotp()`, empty `code` and `password`, `recovery.set(false)`.

In `frontend/src/app/shell/login/login.html`, wrap the existing `<form>` as the `@else` of `@if (step() === 'totp') { ... }`; the new branch:

```html
  @if (step() === 'totp') {
    <form class="panel" data-step="totp" (submit)="submitCode($event)">
      <h1 class="mark">swingbot</h1>
      <p class="sub">two-step sign-in</p>
      <p class="hint">
        {{ recovery() ? 'Enter one of your saved recovery codes. Each works once.'
                      : 'Enter the 6-digit code from your authenticator app.' }}
      </p>

      @if (recovery()) {
        <sb-text-input #codeField label="Recovery code" name="recovery_code" autocomplete="off"
          inputmode="text" [value]="code()" (valueChange)="code.set($event)" />
      } @else {
        <sb-text-input #codeField label="Authentication code" name="code" autocomplete="one-time-code"
          inputmode="numeric" [value]="code()" (valueChange)="code.set($event)" />
      }

      @if (error(); as message) {
        <p class="error" role="alert">{{ message }}</p>
      }

      <button sb-button variant="primary" type="submit" [disabled]="submitting() || codeIncomplete()">
        {{ submitting() ? 'Checking…' : 'Verify' }}
      </button>

      <div class="alt">
        <button type="button" class="link sb-hit" data-action="toggle-recovery" (click)="toggleRecovery()">
          {{ recovery() ? 'Use the authenticator code' : 'Use a recovery code' }}
        </button>
        <button type="button" class="link sb-hit" data-action="start-over" (click)="startOver()">Start over</button>
      </div>
    </form>
  } @else {
```

(the existing password `<form>` follows unchanged, then `}` before `</main>`).

In `frontend/src/app/shell/login/login.component.scss`, append:

```scss
/* v272 C2: the code step's one line of instruction. */
.hint {
  margin: 0;
  color: var(--text-muted);
  font-size: var(--text-table);
}

/* Two text commands under Verify. They wrap rather than shrink: the panel is
   280px at every width, and each keeps its 44px hit area (sb-hit) on touch. */
.alt {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: var(--space-8) var(--space-14);
}

.link {
  padding: 0;
  border: 0;
  background: none;
  color: var(--text-muted);
  font: inherit;
  font-size: var(--text-table);
  text-decoration: underline;
  cursor: pointer;
}

.link:hover,
.link:focus-visible {
  color: var(--text);
}
```

If `--space-8` or `--text` is not a defined token (`grep -n "\-\-space-8:\|\-\-text:" frontend/src/styles*`), use the nearest existing one; no literal sizes.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `cd frontend && npx ng test --include src/app/shell/login/login-totp.spec.ts`
Expected: PASS (8 tests).

Run: `cd frontend && npx ng test --include src/app/ui/controls.spec.ts`
Expected: PASS (TextInput unchanged when `inputmode` is null).

- [ ] **Step 6: Three widths**

With a local instance whose admin has 2FA enrolled (`python admin_ui.py` on the replica; enrol in V272-40b's tab or skip this step until then and record it in the task report), open `/app/` at 390, 768 and 1440 and reach the code step: the panel stays one 280 px column, the two text buttons sit on one or two lines with no overflow, and on 390 the numeric keyboard is requested (`inputmode` attribute present). Clipped screenshot only: `node frontend/scripts/browse.mjs shots --path / --widths 390 --clip "form[data-step=totp]"`.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/ui/form-controls.ts frontend/src/app/shell/login/login.ts frontend/src/app/shell/login/login.html frontend/src/app/shell/login/login.component.scss frontend/src/app/shell/login/login-totp.spec.ts
git commit -m "feat(v272): login form asks for the TOTP code or a recovery code after an enrolled admin's password (V272-39b)"
```

### Task V272-40: Security client methods and the tab-scoped `SecurityStore`

**Model:** sonnet — typed wrappers over seven fixed routes and a store in the `UsersStore` mould; the decisions (one-time secrets, refusal wording) are below.

(Split at write time for the 20 KB cap: the Security tab itself, its spec and the System wiring are V272-40b, directly below.)

**Files:**
- Modify: `frontend/src/app/api/models.ts` (after `AdminUser`)
- Modify: `frontend/src/app/api/api-client.ts` (a `security` block after the users block)
- Modify: `frontend/src/app/auth/write-calls.ts` (six `admin-route` rows)
- Create: `frontend/src/app/stores/security.store.ts` (not in the ledger row: the one-time secrets must die with the tab, so the state is tab-scoped like `UsersStore`, not in the long-lived `SystemStore`)
- Create: `frontend/src/app/stores/security.store.spec.ts`

**Interfaces:**
- Consumes: the System → Security and tokens routes in this part's header table (V272-30b, V272-32, V272-34b). Refusal text comes from the server's `ApiError.message`.
- Produces (V272-40b's tab reads these):
  - models `TotpStatus { enrolled: boolean; pending: boolean; enrolled_at: string | null; recovery_codes_left: number; key_available: boolean }`, `SecurityStatus { totp: TotpStatus }`, `TotpEnrolment { qr_svg: string; secret_b32: string }`, `RecoveryCodes { recovery_codes: string[] }`, `TokenScope = 'read' | 'admin'`, `TokenState = 'active' | 'expired' | 'revoked'`, `ApiToken { id: number; name: string; prefix: string; scope: TokenScope; created_by: string; created_at: string; expires_at: string; last_used_at: string | null; revoked_at: string | null; state: TokenState }`, `NewToken { name: string; scope: TokenScope; expires_days: number }`, `MintedToken { token: string; item: ApiToken }`.
  - `ApiClient.securityStatus(): Observable<SecurityStatus>`, `enrolTotp(): Observable<TotpEnrolment>`, `confirmTotp(code: string): Observable<RecoveryCodes>`, `regenerateRecoveryCodes(code: string): Observable<RecoveryCodes>`, `disableTotp(code: string): Observable<TotpStatus>`, `listTokens(): Observable<ApiToken[]>`, `createToken(body: NewToken): Observable<MintedToken>`, `revokeToken(id: number): Observable<ApiToken>`.
  - `SecurityStore` (not `providedIn: 'root'`; the tab provides it) with state `status: 'idle' | 'loading' | 'ok' | 'error'`, `error`, `totp: TotpStatus | null`, `tokens: ApiToken[]`, `enrolment: TotpEnrolment | null`, `recoveryCodes: string[] | null`, `minted: MintedToken | null`, `busy: SecurityBusy | null`, `actionError: string | null`, `notice: string | null`; methods `load(): void`, `startEnrolment(): Promise<boolean>`, `cancelEnrolment(): void`, `confirmEnrolment(code: string): Promise<boolean>`, `regenerateCodes(code: string): Promise<boolean>`, `disableTotp(code: string): Promise<boolean>`, `dismissCodes(): void`, `createToken(body: NewToken): Promise<boolean>`, `dismissToken(): void`, `revokeToken(token: ApiToken): Promise<boolean>`, `clearMessages(): void`.
  - exports `SecurityBusy = 'enrol' | 'confirm' | 'regenerate' | 'disable' | 'create-token' | 'revoke'`, `NOT_RESPONDING`, `TOKEN_NAME_MAX = 80`, `TOKEN_DAYS = [7, 30, 90, 365] as const`, `TOKEN_DEFAULT_DAYS = 30`, `securityFailureText(error: ApiError): string`, `tokenNameProblem(name: string): string | null`.

**Behaviour decided here:**
- `load()` reads status and tokens together (`forkJoin`); either failing is `status: 'error'` with `securityFailureText`. An empty token list is `ok`, never an error.
- One-time secrets: `enrolment` (QR + key) is set only by `startEnrolment` and cleared by `confirmEnrolment` success or `cancelEnrolment`; `recoveryCodes` only by confirm/regenerate and cleared by `dismissCodes` or `disableTotp`; `minted` only by `createToken` and cleared by `dismissToken`. Nothing else ever holds them; the store dies with the tab.
- After confirm or regenerate the store re-reads `GET /system/security` (for `enrolled_at` and the count); `disableTotp` takes the status the DELETE answers.
- A `conflict` or `not_enrolled` refusal re-reads the status (another tab changed it) and keeps the server's message as `actionError`.
- `securityFailureText`: status 0 → `NOT_RESPONDING` ("The admin is not responding — nothing was changed."); otherwise the server's message.
- `createToken` checks `tokenNameProblem` first (blank or over 80 characters after trim → "Name the token: 1-80 characters.") and sends nothing on a problem. On success the new item goes to the top of `tokens`.
- `revokeToken` replaces the row with the answered item (state `revoked`); `notice` = "Revoked <name>."
- Each mutation returns `true` on success so a form closes only then; `busy` names the running command.

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/app/stores/security.store.spec.ts`:

```ts
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { errorInterceptor } from '../api/interceptors';
import { ApiToken, TotpStatus } from '../api/models';
import { NOT_RESPONDING, SecurityStore, tokenNameProblem } from './security.store';

const STATUS = '/api/v1/system/security';
const TOKENS = '/api/v1/system/tokens';
const off: TotpStatus = { enrolled: false, pending: false, enrolled_at: null, recovery_codes_left: 0, key_available: true };
const on: TotpStatus = { ...off, enrolled: true, enrolled_at: '2026-12-16T10:00:00+00:00', recovery_codes_left: 10 };
const CODES = Array.from({ length: 10 }, (_, i) => `abcd${i}-efgh${i}`);
const token = (over: Partial<ApiToken> = {}): ApiToken => ({
  id: 1, name: 'probe', prefix: 'sb_0a1b2c3d', scope: 'read', created_by: 'admin',
  created_at: '2026-12-16T10:00:00+00:00', expires_at: '2027-01-15T10:00:00+00:00',
  last_used_at: null, revoked_at: null, state: 'active', ...over,
});
const refuse = (code: string, status: number, message: string) =>
  [{ error: { code, message } }, { status, statusText: 'x' }] as const;

let store: InstanceType<typeof SecurityStore>;
let backend: HttpTestingController;

function load(totp: TotpStatus = off, tokens: ApiToken[] = []): void {
  store.load();
  backend.expectOne(STATUS).flush({ totp });
  backend.expectOne(TOKENS).flush({ tokens });
}

describe('SecurityStore (v272)', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(withInterceptors([errorInterceptor])), provideHttpClientTesting(),
        SecurityStore,
      ],
    });
    store = TestBed.inject(SecurityStore);
    backend = TestBed.inject(HttpTestingController);
  });

  it('loads the 2FA status and an empty token list as a normal state', () => {
    load();
    expect(store.status()).toBe('ok');
    expect(store.totp()).toEqual(off);
    expect(store.tokens()).toEqual([]);
  });

  it('is an error when either read fails, in the not-responding words for a dead admin', () => {
    store.load();
    backend.expectOne(TOKENS).flush({ tokens: [] });
    backend.expectOne(STATUS).error(new ProgressEvent('error'), { status: 0 });
    expect(store.status()).toBe('error');
    expect(store.error()).toBe(NOT_RESPONDING);
  });

  it('holds the QR only until the code confirms, then shows the codes once', async () => {
    load();
    const started = store.startEnrolment();
    backend.expectOne(`${STATUS}/totp/enrol`).flush({ qr_svg: 'data:image/svg+xml;x', secret_b32: 'A'.repeat(32) });
    expect(await started).toBe(true);
    expect(store.enrolment()!.qr_svg).toContain('data:image/svg+xml');

    const confirmed = store.confirmEnrolment('123456');
    const req = backend.expectOne(`${STATUS}/totp/confirm`);
    expect(req.request.body).toEqual({ code: '123456' });
    req.flush({ recovery_codes: CODES });
    expect(await confirmed).toBe(true);
    backend.expectOne(STATUS).flush({ totp: on });
    expect(store.enrolment()).toBeNull();
    expect(store.recoveryCodes()).toEqual(CODES);
    expect(store.totp()).toEqual(on);

    store.dismissCodes();
    expect(store.recoveryCodes()).toBeNull();
  });

  it('keeps the QR and says why on a wrong confirming code', async () => {
    load();
    const started = store.startEnrolment();
    backend.expectOne(`${STATUS}/totp/enrol`).flush({ qr_svg: 'data:image/svg+xml;x', secret_b32: 'B'.repeat(32) });
    await started;
    const confirmed = store.confirmEnrolment('000000');
    backend.expectOne(`${STATUS}/totp/confirm`).flush(...refuse('totp_invalid', 400, 'That code is not valid.'));
    expect(await confirmed).toBe(false);
    expect(store.enrolment()).not.toBeNull();
    expect(store.actionError()).toBe('That code is not valid.');
  });

  it('shows the 503 text when the server has no TOTP key', async () => {
    load({ ...off, key_available: false });
    const started = store.startEnrolment();
    backend.expectOne(`${STATUS}/totp/enrol`).flush(
      ...refuse('unavailable', 503, 'ADMIN_TOTP_KEY is missing or does not decrypt.'),
    );
    expect(await started).toBe(false);
    expect(store.actionError()).toContain('ADMIN_TOTP_KEY');
    expect(store.enrolment()).toBeNull();
  });

  it('regenerates codes behind a fresh code and re-reads the count', async () => {
    load(on);
    const done = store.regenerateCodes('654321');
    const req = backend.expectOne(`${STATUS}/recovery-codes`);
    expect(req.request.body).toEqual({ code: '654321' });
    req.flush({ recovery_codes: CODES });
    expect(await done).toBe(true);
    backend.expectOne(STATUS).flush({ totp: on });
    expect(store.recoveryCodes()).toEqual(CODES);
  });

  it('turns 2FA off with a DELETE carrying the code, and forgets any shown codes', async () => {
    load(on);
    const done = store.disableTotp('654321');
    const req = backend.expectOne(`${STATUS}/totp`);
    expect(req.request.method).toBe('DELETE');
    expect(req.request.body).toEqual({ code: '654321' });
    req.flush(off);
    expect(await done).toBe(true);
    expect(store.totp()).toEqual(off);
    expect(store.recoveryCodes()).toBeNull();
  });

  it('re-reads the status when another tab already turned 2FA off', async () => {
    load(on);
    const done = store.disableTotp('654321');
    backend.expectOne(`${STATUS}/totp`).flush(...refuse('not_enrolled', 409, 'Two-factor sign-in is not on.'));
    expect(await done).toBe(false);
    backend.expectOne(STATUS).flush({ totp: off });
    expect(store.totp()).toEqual(off);
    expect(store.actionError()).toBe('Two-factor sign-in is not on.');
  });

  it('mints a token, holds the full value once, and lists the item first', async () => {
    load(off, [token()]);
    const done = store.createToken({ name: ' ci probe ', scope: 'admin', expires_days: 30 });
    const req = backend.expectOne((r) => r.method === 'POST' && r.url === TOKENS);
    expect(req.request.body).toEqual({ name: 'ci probe', scope: 'admin', expires_days: 30 });
    const item = token({ id: 2, name: 'ci probe', scope: 'admin' });
    req.flush({ token: 'sb_0a1b2c3d_secret', item }, { status: 201, statusText: 'Created' });
    expect(await done).toBe(true);
    expect(store.minted()!.token).toBe('sb_0a1b2c3d_secret');
    expect(store.tokens().map((t) => t.id)).toEqual([2, 1]);
    store.dismissToken();
    expect(store.minted()).toBeNull();
    expect(JSON.stringify(store.tokens())).not.toContain('secret');
  });

  it('refuses a blank or over-long name without a request', async () => {
    load();
    expect(await store.createToken({ name: '   ', scope: 'read', expires_days: 30 })).toBe(false);
    backend.expectNone(TOKENS);
    expect(store.actionError()).toBe(tokenNameProblem(''));
    expect(tokenNameProblem('x'.repeat(81))).not.toBeNull();
    expect(tokenNameProblem('x'.repeat(80))).toBeNull();
  });

  it('revokes a token in place', async () => {
    load(off, [token()]);
    const done = store.revokeToken(token());
    backend.expectOne((r) => r.method === 'DELETE' && r.url === `${TOKENS}/1`)
      .flush({ item: token({ state: 'revoked', revoked_at: '2026-12-16T11:00:00+00:00' }) });
    expect(await done).toBe(true);
    expect(store.tokens()[0].state).toBe('revoked');
    expect(store.notice()).toBe('Revoked probe.');
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd frontend && npx ng test --include src/app/stores/security.store.spec.ts`
Expected: FAIL — `./security.store` does not exist.

- [ ] **Step 3: Models and client**

Add the models named under Interfaces to `frontend/src/app/api/models.ts` after `AdminUser`, each with a one-line doc comment naming its route (`TotpStatus`: "never the secret"; `MintedToken.token`: "shown once; the server keeps only its hash").

In `frontend/src/app/api/api-client.ts`, after the users block, a `/* -- security (v272, admin session only) -- */` block with the eight methods under Interfaces. Every write passes `this.skipRouteRefresh`; `disableTotp` is `this.http.delete<TotpStatus>(\`${this.base}/system/security/totp\`, { ...this.skipRouteRefresh, body: { code } })` (keep `this.http.delete` on the method's first body line — `write-calls.spec.ts` finds writes by that text); `listTokens` and `revokeToken` unwrap `tokens` / `item` with `map`, like `listUsers`.

In `frontend/src/app/auth/write-calls.ts`, after the users rows:

```ts
  enrolTotp: 'admin-route',              // security.store <- System -> Security tab (V272-40)
  confirmTotp: 'admin-route',            // security.store <- System -> Security tab
  regenerateRecoveryCodes: 'admin-route', // security.store <- System -> Security tab
  disableTotp: 'admin-route',            // security.store <- System -> Security tab
  createToken: 'admin-route',            // security.store <- System -> Security tab
  revokeToken: 'admin-route',            // security.store <- System -> Security tab
```

and `'stores/security.store.ts'` joins `GATED_CALLERS['admin-route']`.

- [ ] **Step 4: The store**

Create `frontend/src/app/stores/security.store.ts` in the shape of `users.store.ts`: a header comment (spec v272 C2/C3; admin-only by route and by server; provided by the tab so the QR, recovery codes and minted token never outlive it; mutations return `Promise<boolean>`), `signalStore(withState<SecurityState>(...), withMethods((store, api = inject(ApiClient)) => ...))`.

Exports and helpers:

```ts
export const NOT_RESPONDING = 'The admin is not responding — nothing was changed.';
export const TOKEN_NAME_MAX = 80;
export const TOKEN_DAYS = [7, 30, 90, 365] as const;
export const TOKEN_DEFAULT_DAYS = 30;
export type SecurityBusy = 'enrol' | 'confirm' | 'regenerate' | 'disable' | 'create-token' | 'revoke';

export const securityFailureText = (error: ApiError): string =>
  error.status === 0 ? NOT_RESPONDING : error.message;

export function tokenNameProblem(name: string): string | null {
  const n = name.trim().length;
  return n >= 1 && n <= TOKEN_NAME_MAX ? null : `Name the token: 1-${TOKEN_NAME_MAX} characters.`;
}

/** Refusals that mean the page is out of date: re-read the status. */
const STALE: ReadonlySet<string> = new Set(['conflict', 'not_enrolled']);
```

Inside `withMethods`, one private runner keeps every mutation under complexity 15 and identical in shape:

```ts
    /** Run one command: mark it busy, apply its answer, or record why not. */
    const run = async <T>(busy: SecurityBusy, call: Observable<T>, apply: (value: T) => void): Promise<boolean> => {
      patchState(store, { busy, actionError: null, notice: null });
      try {
        apply(await lastValueFrom(call));
        patchState(store, { busy: null });
        return true;
      } catch (error) {
        const failure = error as ApiError;
        patchState(store, { busy: null, actionError: securityFailureText(failure) });
        if (STALE.has(failure.code)) refreshStatus();
        return false;
      }
    };
```

`refreshStatus()` subscribes `api.securityStatus()` and patches `totp` (errors ignored: the next `load` reports them). `load()` patches `status: 'loading'`, then `forkJoin([api.securityStatus(), api.listTokens()])` → `{ status: 'ok', totp, tokens, error: null }` or `{ status: 'error', error: securityFailureText(e) }`. The commands:
- `startEnrolment` → `run('enrol', api.enrolTotp(), (e) => patchState(store, { enrolment: e, recoveryCodes: null }))`.
- `confirmEnrolment(code)` → `run('confirm', api.confirmTotp(code), (r) => { patchState(store, { enrolment: null, recoveryCodes: r.recovery_codes }); refreshStatus(); })`.
- `regenerateCodes(code)` → same with `api.regenerateRecoveryCodes(code)`, `busy 'regenerate'`.
- `disableTotp(code)` → `run('disable', api.disableTotp(code), (totp) => patchState(store, { totp, recoveryCodes: null, enrolment: null, notice: 'Two-factor sign-in is off.' }))`.
- `createToken(body)` → `tokenNameProblem` first (patch `actionError`, return `false`); else `run('create-token', api.createToken({ ...body, name: body.name.trim() }), (m) => patchState(store, { minted: m, tokens: [m.item, ...store.tokens()] }))`.
- `revokeToken(t)` → `run('revoke', api.revokeToken(t.id), (item) => patchState(store, { tokens: store.tokens().map((x) => (x.id === item.id ? item : x)), notice: \`Revoked ${t.name}.\` }))`.
- `cancelEnrolment`, `dismissCodes`, `dismissToken`, `clearMessages` patch the one field (or `actionError`/`notice`) to `null`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `cd frontend && npx ng test --include src/app/stores/security.store.spec.ts`
Expected: PASS (11 tests).

Run: `cd frontend && npx ng test --include src/app/auth/write-calls.spec.ts`
Expected: PASS — six new rows, every caller inside `stores/security.store.ts`.

Run: `cd frontend && npx ng test --include src/app/api/api-client.spec.ts`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/api/models.ts frontend/src/app/api/api-client.ts frontend/src/app/auth/write-calls.ts frontend/src/app/stores/security.store.ts frontend/src/app/stores/security.store.spec.ts
git commit -m "feat(v272): security client methods and a tab-scoped SecurityStore for 2FA and API tokens (V272-40)"
```

### Task V272-40b: System → Security tab (2FA, recovery codes, API tokens)

**Model:** sonnet — one tab's template over a store V272-40 built, declared compact rows and the existing confirm dialog; the three-width audit is scripted.

**Files:**
- Create: `frontend/src/app/workspaces/system/security-tab.ts`
- Create: `frontend/src/app/workspaces/system/security-tab.component.scss`
- Create: `frontend/src/app/workspaces/system/security-tab.spec.ts`
- Modify: `frontend/src/app/workspaces/system/system.ts` (`TABS`, `TAB_ACTION`, `@case ('security')`, imports)
- Modify: `frontend/src/app/stores/system.store.ts` (`SYSTEM_TABS`, `resolveTab`)
- Modify: `frontend/src/app/stores/system.store.spec.ts` (:872, :1028 tab lists), `frontend/src/app/workspaces/system/system.spec.ts` (:57 labels)
- Modify: `frontend/scripts/layout-audit-lib.mjs` (`ROUTES`), `frontend/scripts/layout-audit-lib.test.mjs` (count 37 → 38)

**Interfaces:**
- Consumes: `SecurityStore` and its exports, models `ApiToken`, `TokenScope` (V272-40); `TextInput.inputmode`, `CODE_PATTERN` (V272-39b); `normaliseCode` (V272-39); `DataTable`, `ColumnDef`, `EmptyState`, `RowContext`, `ConfirmDialog`, `Panel`, `ControlRow`, `Select`, `TextInput`, `Button`, `dateTime` (existing UI kit, as `users-tab.ts` uses them).
- Produces: `SystemTab` includes `'security'` (last in the bar, admin-only by `/system`'s `adminGuard`); `security-tab.ts` exports `SecurityTab`, `revokeConsequence(name: string): string`, `TOKEN_COLUMNS`, `scopeLabel(scope: TokenScope): string`.

**Layout and copy decided here** (spec C6, `ui-design.md`):
- Two `sb-panel`s stacked at every width: **Two-factor sign-in** and **API tokens**. No header command (`TAB_ACTION.security = null`): every command is in its panel.
- 2FA panel, one state at a time (first match wins):
  1. `recoveryCodes()` → "Save these recovery codes now. They are shown once; each signs you in once if your phone is lost." + `<ol class="codes">` (two columns from `sm`, one below, numeric face) + **Copy codes** (`data-action="copy-codes"`, joins with newlines) + **I have saved them** (`data-action="dismiss-codes"`).
  2. `enrolment()` → "Scan this with your authenticator app, then enter the code it shows." + `<img class="qr" [src]="e.qr_svg" alt="QR code for your authenticator app">` (`max-width: min(200px, 100%)`) + "Can't scan? Enter this key:" `<code class="secret">` + a code field (`name="code"`, `inputmode="numeric"`, `autocomplete="one-time-code"`) + **Turn on** (`data-action="confirm-enrol"`, disabled until `CODE_PATTERN` matches) + **Cancel** (`data-action="cancel-enrol"`).
  3. `totp().enrolled` → "On since {{ dateTime(enrolled_at) }} · {{ n }} recovery codes left" (a warning line "Few recovery codes left: make new ones." when `n <= 2`) + **New recovery codes** (`data-action="regenerate"`) + **Turn off** (`data-action="disable"`, `variant="danger-quiet"`). Each opens one inline code prompt (`prompt = signal<'regenerate' | 'disable' | null>`): a code field (`name="fresh-code"`, numeric, one-time-code) + **Confirm** (`data-action="confirm-prompt"`) + **Cancel**. The fresh code is the confirmation, so no hold dialog.
  4. not enrolled, `key_available` false → `role="alert"` "ADMIN_TOTP_KEY is not set on the server, so two-factor sign-in cannot be turned on. Set it with scripts/ops/rotate_totp_key.py." and no enrol button.
  5. not enrolled → "Off: signing in needs only the password." + **Turn on two-factor sign-in** (`data-action="enrol"`).
- Tokens panel: description "A read token sees what a viewer sees; an admin token can also read admin pages. No token can change anything, sign in, or reach this tab." Panel action **New token** (`data-action="new-token"`) opens an inline form: Name (`name="token-name"`), Scope select (`read` → "Read", `admin` → "Admin read"), Expires select (`TOKEN_DAYS` as "7 days" … "365 days", default 30), **Create token** (`data-action="create-token"`), **Cancel**. `minted()` shows above the table: "Copy this token now. It is shown once and cannot be shown again." + `<code class="token">` + **Copy** (`data-action="copy-token"`) + **Done** (`data-action="dismiss-token"`).
- Token table (`clientPaging="system-tokens"`, empty state title "No API tokens", hint "Scripts and browser checks sign in with a token. New token makes one; its value is shown once."): columns `name` (compact line 1, order 1), `state` (line 1, order 2), `scope` (line 2, order 1), `expires_at` (line 2, order 2), `last_used_at` ("Never" when null), `prefix` (numeric face), `created_at`, `created_by`, `actions` (**Revoke**, `data-action="revoke"`, only on `state === 'active'`). Phone: cards via the compact slots; the rest and the Revoke button sit in the row drawer.
- Revoke asks through `sb-confirm-dialog` `[requireHold]="true"`, title "Revoke <name>", consequence `revokeConsequence(name)` = "Anything signing in with <name> stops working now. A revoked token cannot be restored: make a new one."
- Messages: `store.notice()` as `role="status"`, `store.actionError()` as `role="alert"` inside the panel whose command failed (the 2FA panel for 2FA commands, the tokens panel for token commands: track the last command's panel from `busy`); load error with **Retry** (`data-action="retry"`).
- Long values (`secret`, `token`, codes) use `overflow-wrap: anywhere` and the numeric face; the tab body never scrolls sideways at 390. Command rows are `sb-control-row`s (they wrap). Every button is `sb-button` (44 px on touch).

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/app/workspaces/system/security-tab.spec.ts`. Harness exactly as `users-tab.spec.ts` (providers, `settle`, `press`, `openDialog`, `dialogButton`, `installDialogPolyfill`, `confirmTwoStep`, `phoneViewport`, `compactKeys`), with `type(name, value)` reading `input[name=...]` from the whole fixture (not a dialog), and:

```ts
const STATUS = '/api/v1/system/security';
const TOKENS = '/api/v1/system/tokens';
const off: TotpStatus = { enrolled: false, pending: false, enrolled_at: null, recovery_codes_left: 0, key_available: true };
const on: TotpStatus = { ...off, enrolled: true, enrolled_at: '2026-12-16T10:00:00+00:00', recovery_codes_left: 10 };
const CODES = Array.from({ length: 10 }, (_, i) => `abcd${i}-efgh${i}`);
const token = (over: Partial<ApiToken> = {}): ApiToken => ({
  id: 1, name: 'probe', prefix: 'sb_0a1b2c3d', scope: 'read', created_by: 'admin',
  created_at: '2026-12-16T10:00:00+00:00', expires_at: '2027-01-15T10:00:00+00:00',
  last_used_at: null, revoked_at: null, state: 'active', ...over,
});

async function mount(totp: TotpStatus = off, tokens: ApiToken[] = [], phone = false): Promise<void> {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({ providers: [/* as users-tab.spec.ts */ ...(phone ? [phoneViewport()] : [])] });
  fixture = TestBed.createComponent(SecurityTab);
  backend = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
  backend.expectOne(STATUS).flush({ totp });
  backend.expectOne(TOKENS).flush({ tokens });
  await settle();
}
```

The tests:

```ts
describe('System → Security tab (v272)', () => {
  beforeAll(() => installDialogPolyfill());

  it('shows 2FA off with a Turn on command, and the empty token state', async () => {
    await mount();
    expect(el().textContent).toContain('Off: signing in needs only the password.');
    expect(q('[data-action="enrol"]')).toBeTruthy();
    expect(el().textContent).toContain('No API tokens');
    expect(el().querySelectorAll('tbody tr [data-action="revoke"]')).toHaveLength(0);
  });

  it('says why 2FA cannot be turned on without a server key', async () => {
    await mount({ ...off, key_available: false });
    expect(q('[data-action="enrol"]')).toBeNull();
    expect(q('[role="alert"]')!.textContent).toContain('ADMIN_TOTP_KEY');
  });

  it('shows the QR once: gone after the code confirms, codes shown instead', async () => {
    await mount();
    await press('[data-action="enrol"]');
    backend.expectOne(`${STATUS}/totp/enrol`).flush({ qr_svg: 'data:image/svg+xml;base64,AA', secret_b32: 'K'.repeat(32) });
    await settle();
    expect(q<HTMLImageElement>('img.qr')!.getAttribute('src')).toContain('data:image/svg+xml');
    expect(q('code.secret')!.textContent).toContain('K'.repeat(32));
    const field = q<HTMLInputElement>('input[name="code"]')!;
    expect(field.getAttribute('inputmode')).toBe('numeric');
    expect(field.getAttribute('autocomplete')).toBe('one-time-code');
    expect(q<HTMLButtonElement>('[data-action="confirm-enrol"]')!.disabled).toBe(true);
    type('code', '123456');
    await press('[data-action="confirm-enrol"]');
    backend.expectOne(`${STATUS}/totp/confirm`).flush({ recovery_codes: CODES });
    await settle();
    backend.expectOne(STATUS).flush({ totp: on });
    await settle();
    expect(q('img.qr')).toBeNull();
    expect(el().textContent).not.toContain('K'.repeat(32));
    expect([...el().querySelectorAll('ol.codes li')].map((li) => li.textContent!.trim())).toEqual(CODES);
  });

  it('shows the recovery codes once: I have saved them removes them for good', async () => {
    await mount(on);
    await press('[data-action="regenerate"]');
    type('fresh-code', '654321');
    await press('[data-action="confirm-prompt"]');
    backend.expectOne(`${STATUS}/recovery-codes`).flush({ recovery_codes: CODES });
    await settle();
    backend.expectOne(STATUS).flush({ totp: on });
    await settle();
    expect(el().querySelectorAll('ol.codes li')).toHaveLength(10);
    await press('[data-action="dismiss-codes"]');
    expect(q('ol.codes')).toBeNull();
    expect(el().textContent).not.toContain(CODES[0]);
    expect(el().textContent).toContain('10 recovery codes left');
  });

  it('turns 2FA off only with a fresh code', async () => {
    await mount(on);
    await press('[data-action="disable"]');
    expect(q<HTMLButtonElement>('[data-action="confirm-prompt"]')!.disabled).toBe(true);
    type('fresh-code', '654321');
    await press('[data-action="confirm-prompt"]');
    const req = backend.expectOne(`${STATUS}/totp`);
    expect(req.request.body).toEqual({ code: '654321' });
    req.flush(off);
    await settle();
    expect(q('[data-action="enrol"]')).toBeTruthy();
  });

  it('reveals a minted token once and lists it without the secret', async () => {
    await mount();
    await press('[data-action="new-token"]');
    type('token-name', 'ci probe');
    await press('[data-action="create-token"]');
    const req = backend.expectOne((r) => r.method === 'POST' && r.url === TOKENS);
    expect(req.request.body).toEqual({ name: 'ci probe', scope: 'read', expires_days: 30 });
    req.flush({ token: 'sb_0a1b2c3d_FULLSECRET', item: token({ name: 'ci probe' }) }, { status: 201, statusText: 'Created' });
    await settle();
    expect(q('code.token')!.textContent).toContain('sb_0a1b2c3d_FULLSECRET');
    await press('[data-action="dismiss-token"]');
    expect(el().textContent).not.toContain('FULLSECRET');
    expect(q('tbody tr')!.textContent).toContain('ci probe');
    expect(q('tbody tr')!.textContent).toContain('sb_0a1b2c3d');
  });

  it('asks before revoking: Cancel sends nothing, the held confirm revokes', async () => {
    await mount(off, [token()]);
    await press('tbody [data-action="revoke"]');
    expect(openDialog()!.textContent).toContain(revokeConsequence('probe'));
    dialogButton('Cancel').click();
    await settle();
    backend.expectNone({ method: 'DELETE', url: `${TOKENS}/1` });
    await press('tbody [data-action="revoke"]');
    confirmTwoStep(el(), fixture);
    await settle();
    backend.expectOne({ method: 'DELETE', url: `${TOKENS}/1` })
      .flush({ item: token({ state: 'revoked', revoked_at: '2026-12-16T11:00:00+00:00' }) });
    await settle();
    expect(q('tbody [data-action="revoke"]')).toBeNull();
    expect(q('[role="status"]')!.textContent).toContain('Revoked probe.');
  });

  it('draws a phone card per token, with Revoke in its drawer', async () => {
    await mount(off, [token()], true);
    const table = q('sb-data-table')!;
    expect(compactKeys(table)).toEqual(['name', 'state', 'scope', 'expires_at']);
    openRowDrawer(table);
    await settle();
    expect(table.querySelector('sb-drawer.row-drawer [data-action="revoke"]')).toBeTruthy();
  });
});
```

Append to `frontend/src/app/stores/system.store.spec.ts`'s two pins (:872, :1028) and `system.spec.ts:57` the new last entry (`'security'` / `'Security'`). In `frontend/scripts/layout-audit-lib.test.mjs`, `ROUTES.length` becomes `38` and `'/system?tab=security'` joins the must-include list.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd frontend && npx ng test --include src/app/workspaces/system/security-tab.spec.ts`
Expected: FAIL — `./security-tab` does not exist.

Run: `cd frontend && npx ng test --include src/app/workspaces/system/system.spec.ts`
Expected: FAIL — the tab bar has no Security.

- [ ] **Step 3: The tab**

Create `frontend/src/app/workspaces/system/security-tab.ts`: `@Component({ selector: 'sb-security-tab', providers: [SecurityStore], imports: [Panel, ControlRow, DataTable, Button, ConfirmDialog, TextInput, Select], styleUrl: './security-tab.component.scss', ... })`, the template as laid out above, in the shape of `users-tab.ts` (cell templates through `viewChild.required` + a `columns` computed). Members beyond the store:

```ts
export const revokeConsequence = (name: string): string =>
  `Anything signing in with ${name} stops working now. A revoked token cannot be restored: make a new one.`;
export const scopeLabel = (scope: TokenScope): string => (scope === 'admin' ? 'Admin read' : 'Read');
```

- signals `code` (enrolment), `freshCode`, `prompt: 'regenerate' | 'disable' | null`, `tokenForm: boolean`, `tokenName`, `tokenScope: TokenScope` (`'read'`), `tokenDays: number` (`TOKEN_DEFAULT_DAYS`), `revoking: ApiToken | null`;
- `codeReady = computed(() => CODE_PATTERN.test(normaliseCode(this.code(), false)))` and `freshReady` likewise;
- `confirmPrompt()` calls `store.regenerateCodes` or `store.disableTotp` with `normaliseCode(freshCode(), false)` and closes the prompt (empties `freshCode`) on `true`; `confirmEnrol()` the same with `store.confirmEnrolment`; `createToken()` closes the form and resets name/scope/days on `true`;
- `copy(text: string)` → `void navigator.clipboard?.writeText(text)` (as `research.ts`);
- constructor calls `this.store.load()`.

`frontend/src/app/workspaces/system/security-tab.component.scss`: `:host { display: grid; gap: var(--space-14); container-type: inline-size; }`; `.codes` a grid, `grid-template-columns: 1fr` and `repeat(2, minmax(0, 1fr))` under `@container (min-width: 640px)`, numeric face; `.qr { display: block; width: min(200px, 100%); height: auto; background: #fff; padding: var(--space-8); }` (a QR needs a light quiet zone in the dark theme); `.secret, .token { font-family: var(--font-num); overflow-wrap: anywhere; }`; `.problem` amber as in `users-tab.users-tab.component.scss`. Token values only; no literal font sizes.

- [ ] **Step 4: Wire the tab**

- `frontend/src/app/stores/system.store.ts`: `SYSTEM_TABS` gains `'security'` last (update the comment: v272 adds Security after Users); `resolveTab` gains `security: () => of(undefined), // the Security tab owns its store and loads on mount (V272-40b)`.
- `frontend/src/app/workspaces/system/system.ts`: `TABS` gains `{ id: 'security', label: 'Security' }` last; `TAB_ACTION.security = null` ("its commands are in its panels"); `@case ('security') { <sb-security-tab /> }`; `SecurityTab` in `imports`; the header comment's tab list gains "Security".
- `frontend/scripts/layout-audit-lib.mjs`: `'/system?tab=security'` after `'/system?tab=users'`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `cd frontend && npx ng test --include src/app/workspaces/system/security-tab.spec.ts`
Expected: PASS (8 tests).

Run: `cd frontend && npx ng test --include src/app/workspaces/system/system.spec.ts`, then `--include src/app/stores/system.store.spec.ts`, then `--include src/app/auth/write-calls.spec.ts`
Expected: PASS each.

Run: `cd frontend && node --test scripts/layout-audit-lib.test.mjs`
Expected: PASS.

- [ ] **Step 6: Three widths**

On a local replica (`/replicate-prod-db`, `cd frontend && npm run build`, `python admin_ui.py`, `node frontend/scripts/browse.mjs login --base http://localhost:1234`): `node frontend/scripts/layout-audit.mjs --base http://localhost:1234` exits 0 at 390, 768 and 1440, `/system?tab=security` included. Then enrol 2FA on the local admin once by hand and check the QR, the codes grid (one column at 390, two at 768/1440) and a minted token's wrap with at most two clipped screenshots (`--clip "sb-security-tab"`). Turn 2FA off again afterwards so later local sign-ins stay one step.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/workspaces/system/security-tab.ts frontend/src/app/workspaces/system/security-tab.component.scss frontend/src/app/workspaces/system/security-tab.spec.ts frontend/src/app/workspaces/system/system.ts frontend/src/app/workspaces/system/system.spec.ts frontend/src/app/stores/system.store.ts frontend/src/app/stores/system.store.spec.ts frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit-lib.test.mjs
git commit -m "feat(v272): System -> Security tab for 2FA enrolment, recovery codes and API tokens (V272-40b)"
```

### Task V272-41: Security-log panel on System → Logs

**Model:** sonnet — a read-only table panel over one GET with declared compact rows; the copy and the outcome wording are fixed below.

**Files:**
- Modify: `frontend/src/app/api/models.ts` (`SecurityEvent`)
- Modify: `frontend/src/app/api/api-client.ts` (`securityEvents`)
- Create: `frontend/src/app/workspaces/system/security-log-panel.ts`
- Create: `frontend/src/app/workspaces/system/security-log-panel.component.scss`
- Create: `frontend/src/app/workspaces/system/security-log-panel.spec.ts`
- Modify: `frontend/src/app/workspaces/system/logs-tab.ts` (renders the panel below the log)
- Modify: `frontend/src/app/workspaces/system/logs-tab.spec.ts` (stubs the panel in `seed()`)

**Interfaces:**
- Consumes: `GET /api/v1/system/security-events` → `{"events": [{ts, kind, principal, ip, outcome, detail}]}`, newest first, at most 50; `{"events": []}` when empty; 503 `unavailable` when unreadable (V272-38b). Kinds (`security_log.EVENT_KINDS`, V272-27): `login`, `totp`, `recovery_code`, `totp_enrol`, `totp_disable`, `recovery_regenerate`, `token_create`, `token_use`, `token_revoke`, `settings_change`, `restart_request`, `restart_outcome`; outcomes are free text ≤ 40 chars (`ok`, `fail`, `rate_limited`, `expired`, `invalid`, `unavailable`, `started`, `confirmed`, `conflict`, `completed`, `superseded_by_restart`, …). `detail` is a flat object of scalars and scalar lists (secrets already stripped server-side by `security_log.clean_detail`). Must be V272-40b-merged first (same `api-client.ts` / `models.ts`).
- Produces: `models.SecurityEvent { ts: string; kind: string; principal: string | null; ip: string | null; outcome: string; detail: Record<string, unknown> }`; `ApiClient.securityEvents(): Observable<SecurityEvent[]>`; `security-log-panel.ts` exports `SecurityLogPanel` (`sb-security-log-panel`), `KIND_LABELS: Readonly<Record<string, string>>`, `kindLabel(kind: string): string`, `detailText(detail: Record<string, unknown>): string`, `EVENT_COLUMNS`.

**Decided here:**
- The panel sits **below** the log panel on the Logs tab, at every width (the log is what the tab is for). It loads once on mount; **Refresh** (`data-action="refresh-security-log"`) re-reads. No timer and no SSE channel (`security_events` is outside `TABLE_CHANNELS`).
- Heading "Security log"; description "The last 50 sign-ins, two-factor and token uses, setting changes and restart requests. Never a password, code or token."
- The panel injects `ApiClient` itself, as `voice-settings.ts` in the same folder does: it is read-only, owns no state another component reads, and the Logs tab's `SystemStore` stays untouched.
- `KIND_LABELS`: login → "Sign-in", totp → "2FA code", recovery_code → "Recovery code", totp_enrol → "2FA setup", totp_disable → "2FA off", recovery_regenerate → "New recovery codes", token_create → "Token created", token_use → "Token used", token_revoke → "Token revoked", settings_change → "Settings saved", restart_request → "Restart asked", restart_outcome → "Restart result". `kindLabel` falls back to the raw kind (a kind added later still shows).
- Outcome shows as the raw text with `_` read as a space ("rate limited"); the cell carries `class="bad"` (amber, like the login error) for `fail`, `rate_limited`, `invalid`, `expired`, `unavailable`, `refused`, `conflict`.
- `detailText`: `key: value` pairs joined with " · ", list values joined with ", ", `null` as "—"; `{}` is "—". Keys print as sent (`keys`, `token_id`, `prefix`, `request_id`, `role`, `source`…).
- Table: `clientPaging="system-security-events"` (10 rows desktop, 5 compact). Columns: `ts` (`dateTime`, compact line 2 order 1), `kind` (line 1 order 1), `outcome` (line 1 order 2), `principal` ("—" when null; line 2 order 2), `ip` ("—"), `detail`. Phone: cards, `ip` and `detail` in the row drawer. Row key is the row's index in the answer (timestamps can repeat).
- Empty state title "No security events yet", hint "Sign-ins, two-factor checks, token use, setting changes and restarts appear here." Error: the server/network message (`error.status === 0` → "The admin is not responding.") with **Retry**.

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/app/workspaces/system/security-log-panel.spec.ts` (harness as `users-tab.spec.ts`: zoneless, `provideRouter([])`, `provideHttpClient(withInterceptors([errorInterceptor]))`, `provideHttpClientTesting()`, optional `phoneViewport()`; `settle`, `q`, `el`):

```ts
const URL = '/api/v1/system/security-events';
const event = (over: Partial<SecurityEvent> = {}): SecurityEvent => ({
  ts: '2026-12-16T10:00:00+00:00', kind: 'login', principal: 'admin', ip: '203.0.113.7',
  outcome: 'ok', detail: { role: 'admin' }, ...over,
});

async function mount(answer: SecurityEvent[] | 'down', phone = false): Promise<void> {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({ providers: [/* as above */ ...(phone ? [phoneViewport()] : [])] });
  fixture = TestBed.createComponent(SecurityLogPanel);
  backend = TestBed.inject(HttpTestingController);
  fixture.detectChanges();
  const req = backend.expectOne(URL);
  if (answer === 'down') req.flush({ error: { code: 'unavailable', message: 'The security log cannot be read.' } }, { status: 503, statusText: 'x' });
  else req.flush({ events: answer });
  await settle();
}

describe('System → Logs → Security log (v272)', () => {
  it('shows the empty state when nothing has happened yet', async () => {
    await mount([]);
    expect(el().textContent).toContain('No security events yet');
    expect(el().querySelectorAll('tbody tr')).toHaveLength(0);
  });

  it('lists 50 events ten to a page with the pager', async () => {
    const events = Array.from({ length: 50 }, (_, i) =>
      event({ ts: `2026-12-16T10:${String(i).padStart(2, '0')}:00+00:00`, principal: `user${i}` }));
    await mount(events);
    expect(el().querySelectorAll('tbody tr')).toHaveLength(10);
    expect(q('sb-pagination .range')!.textContent).toContain('1–10 of 50');
    expect(q('tbody tr')!.textContent).toContain('user0');
  });

  it('labels the kind, reads the outcome and marks a failure', async () => {
    await mount([event({ kind: 'totp', outcome: 'rate_limited', detail: {} })]);
    const row = q('tbody tr')!;
    expect(row.textContent).toContain('2FA code');
    expect(row.textContent).toContain('rate limited');
    expect(row.querySelector('.bad')).toBeTruthy();
    expect(kindLabel('something_new')).toBe('something_new');
  });

  it('prints detail as key: value pairs, lists joined, empty as a dash', () => {
    expect(detailText({ keys: ['SCAN_INTERVAL', 'RISK_PCT'], source: 'save' }))
      .toBe('keys: SCAN_INTERVAL, RISK_PCT · source: save');
    expect(detailText({ token_id: 3, prefix: 'sb_0a1b2c3d' })).toBe('token_id: 3 · prefix: sb_0a1b2c3d');
    expect(detailText({})).toBe('—');
    expect(detailText({ request_id: null })).toBe('request_id: —');
  });

  it('shows the server message and retries on a failed read', async () => {
    await mount('down');
    expect(q('[role="alert"]')!.textContent).toContain('The security log cannot be read.');
    q<HTMLButtonElement>('[data-action="retry"]')!.click();
    await settle();
    backend.expectOne(URL).flush({ events: [event()] });
    await settle();
    expect(q('tbody tr')!.textContent).toContain('Sign-in');
  });

  it('re-reads on Refresh', async () => {
    await mount([]);
    q<HTMLButtonElement>('[data-action="refresh-security-log"]')!.click();
    await settle();
    backend.expectOne(URL).flush({ events: [event({ kind: 'token_use' })] });
    await settle();
    expect(q('tbody tr')!.textContent).toContain('Token used');
  });

  it('draws phone cards: kind and outcome, then time and who', async () => {
    await mount([event()], true);
    const table = q('sb-data-table')!;
    expect(compactKeys(table)).toEqual(['kind', 'outcome', 'ts', 'principal']);
    openRowDrawer(table);
    await settle();
    expect(drawerKeys(table)).toEqual(['ip', 'detail']);
  });
});
```

In `frontend/src/app/workspaces/system/logs-tab.spec.ts`, `seed()` replaces the real panel before `createComponent`, so the log tests stay free of a second request:

```ts
@Component({ selector: 'sb-security-log-panel', template: '' })
class SecurityLogPanelStub {}
// in seed(), after configureTestingModule and BEFORE the first TestBed.inject (an override after the module is instantiated throws):
TestBed.overrideComponent(LogsTab, { remove: { imports: [SecurityLogPanel] }, add: { imports: [SecurityLogPanelStub] } });
```

and one test:

```ts
  it('puts the security log below the log (v272)', async () => {
    const { fixture } = seed();
    fixture.detectChanges();
    const host = fixture.nativeElement as HTMLElement;
    const panels = [...host.children].map((c) => c.tagName.toLowerCase());
    expect(panels.indexOf('sb-security-log-panel')).toBeGreaterThan(panels.indexOf('sb-panel'));
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd frontend && npx ng test --include src/app/workspaces/system/security-log-panel.spec.ts`
Expected: FAIL — `./security-log-panel` does not exist.

- [ ] **Step 3: Model and client**

`models.ts`, after the V272-40 models: `SecurityEvent` as under Interfaces, with "secrets are stripped server-side (security_log.clean_detail)" in its comment. `api-client.ts`, at the end of the security block:

```ts
  /** v272 C4: the last 50 security events, newest first. Admin session only. */
  securityEvents(): Observable<SecurityEvent[]> {
    return this.http.get<{ events: SecurityEvent[] }>(`${this.base}/system/security-events`)
      .pipe(map((body) => body.events));
  }
```

- [ ] **Step 4: The panel**

Create `frontend/src/app/workspaces/system/security-log-panel.ts`: `@Component({ selector: 'sb-security-log-panel', imports: [Panel, DataTable, Button], styleUrl: './security-log-panel.component.scss', ... })`. State: `status = signal<'loading' | 'ok' | 'error'>('loading')`, `events = signal<SecurityEvent[]>([])`, `error = signal<string | null>(null)`; `rows = computed(() => this.events().map((e, n) => ({ ...e, n })))`, `rowKey = (r) => String(r.n)`; `load()` subscribes `api.securityEvents()` with `takeUntilDestroyed(this.destroyRef)`; the constructor calls `load()`. The `outcome` column renders through a cell template: `<span [class.bad]="isBad(row.outcome)">{{ row.outcome.replaceAll('_', ' ') }}</span>`, with `BAD_OUTCOMES: ReadonlySet<string>` as listed above. Template: `<sb-panel heading="Security log" [description]="...">`, the Refresh button in `panel-actions` with `[loading]="status() === 'loading'"`, the error paragraph (`role="alert"`) with Retry, then `<sb-data-table [rows]="rows()" [columns]="columns()" [visible]="visible" [rowKey]="rowKey" [loading]="status() === 'loading'" [emptyState]="empty" clientPaging="system-security-events" />`.

`security-log-panel.component.scss`: `:host { display: block; }`, `.bad { color: var(--warn); }`, `.problem` as in the users tab. No literal sizes.

In `frontend/src/app/workspaces/system/logs-tab.ts`: import `SecurityLogPanel`, add it to `imports`, and render `<sb-security-log-panel />` after the closing `</sb-panel>`; give `:host` in `logs-tab.component.scss` `display: grid; gap: var(--space-14);` if it is not already a stack (check the file; keep its existing rules). The header comment gains: "Below the log: the security log (v272 C4), read once on open."

- [ ] **Step 5: Run the tests to verify they pass**

Run: `cd frontend && npx ng test --include src/app/workspaces/system/security-log-panel.spec.ts`
Expected: PASS (7 tests).

Run: `cd frontend && npx ng test --include src/app/workspaces/system/logs-tab.spec.ts`
Expected: PASS (the first-load-states contract included).

Run: `cd frontend && npx ng test --include src/app/workspaces/system/system.spec.ts`
Expected: PASS (`logs-tab.ts` still holds no `variant="danger` and no `<sb-confirm-dialog`).

- [ ] **Step 6: Three widths**

On the local replica (as in V272-40b Step 6): `node frontend/scripts/layout-audit.mjs --base http://localhost:1234` exits 0 at 390, 768 and 1440 (`/system?tab=logs` is in `ROUTES`). Sign in once with a wrong password first so the log has a row; one clipped screenshot at 390: `node frontend/scripts/browse.mjs shots --path "/system?tab=logs" --widths 390 --clip "sb-security-log-panel"`.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/api/models.ts frontend/src/app/api/api-client.ts frontend/src/app/workspaces/system/security-log-panel.ts frontend/src/app/workspaces/system/security-log-panel.component.scss frontend/src/app/workspaces/system/security-log-panel.spec.ts frontend/src/app/workspaces/system/logs-tab.ts frontend/src/app/workspaces/system/logs-tab.component.scss frontend/src/app/workspaces/system/logs-tab.spec.ts
git commit -m "feat(v272): security-log panel with the last 50 events on System -> Logs (V272-41)"
```

