# v279 — Public entry page and read-only demo, part 4: client, store, toast, stream pin

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [`2026-12-21-v279-public-entry-and-read-only-demo-design.md`](../specs/2026-12-21-v279-public-entry-and-read-only-demo-design.md)

**Index:** [`_0-index.md`](2026-12-21-v279-public-entry-and-read-only-demo_0-index.md). Read it for the goal,
the global constraints, `## Parallelisation`, `## Handoff` and the task ledger. This part covers V279-11..V279-14:
the SPA side of the server contracts that parts 1–3 build. Nothing here renders a page yet (part 5 does).

Server contracts this part consumes (from the ledger, parts 1–3):

- `POST /api/v1/session/demo`, body `{}`. 200 → the identity body. Refusals use the v1 envelope
  `{"error": {"code", "message"}}`: 403 `cross_site`, 409 `signed_in`, 404 `demo_off`, 429 `rate_limited` with a
  `Retry-After` header in whole seconds.
- `GET /api/v1/session`, anonymous: `{"authenticated": false, "username": null, "role": null, "demo_available": bool}`.
  Authenticated demo session: the viewer body plus `"demo": true, "demo_expires_at": "<ISO UTC>"`.
- A refused event stream is v272's 429 with `Retry-After: 30`.

**v272 shapes these tasks edit (V272-39, V272-40 must be on `main`; check with `git grep` before starting):**
`SessionState.step: 'password' | 'totp'`, `TotpStep`, `isTotpStep`, `ApiClient.login(): Observable<Identity | TotpStep>`,
`ApiClient.loginTotp(...)`, `WRITE_CALLS.loginTotp: 'public'`, and the `write-calls.spec.ts` public list
`['login', 'loginTotp', 'logout']`. If any of these is missing when the task starts, stop with `BLOCKED:`; do not
rebuild it.

Frontend verification is the narrow run: `node frontend/scripts/ng-test.mjs frontend --include <spec>` from the
repository root. No task runs the full suite.

# Phase 4 — client, store, toast, stream

### Task V279-11: API client, models and `Retry-After` on `ApiError`

**Model:** sonnet — four small edits across the HTTP layer with an existing spec pattern for each; the only judgement is where the header is read.

**Files:**
- Modify: `frontend/src/app/api/models.ts` (`Identity`, line ~123)
- Modify: `frontend/src/app/api/api-client.ts` (session section, after `logout`, line ~144)
- Modify: `frontend/src/app/api/api-error.ts` (constructor)
- Modify: `frontend/src/app/api/interceptors.ts` (`toApiError`, + `retryAfterSeconds`)
- Modify: `frontend/src/app/auth/write-calls.ts` (`startDemo: 'public'`)
- Test: `frontend/src/app/api/api-client.spec.ts` (new `describe` at the end)
- Test: `frontend/src/app/api/interceptors.spec.ts` (three tests after the v275 `field` tests, line ~160)
- Test: `frontend/src/app/auth/write-calls.spec.ts` (the public-gate test)

**Interfaces:**
- Consumes: `POST /api/v1/session/demo` (V279-5, V279-5b): body `{}`, 200 → identity; refusals 403 `cross_site`, 409
  `signed_in`, 404 `demo_off`, 429 `rate_limited` + `Retry-After: <whole seconds>`. Anonymous `GET /session` carries
  `demo_available` (V279-6); a demo session's identity carries `demo`, `demo_expires_at` (V279-6). v272's
  `ApiClient.loginTotp` and the write-calls public list `['login', 'loginTotp', 'logout']` (V272-39).
- Produces:
  - `Identity { authenticated; username; role; demo_available?: boolean; demo?: boolean; demo_expires_at?: string | null }`
  - `ApiClient.startDemo(): Observable<Identity>` — `POST /api/v1/session/demo`, body `{}`, `SKIP_ROUTE_REFRESH`.
  - `ApiError.retryAfterS: number | null` — the **5th** constructor parameter, default `null`. (The ledger row says
    6th; the constructor has four parameters today and v272 adds none, so it is the 5th. Only the property name is
    read by later tasks.) Set by `errorInterceptor` from `Retry-After` when the body speaks the v1 contract and the
    header is whole seconds; `null` otherwise.
  - `WRITE_CALLS.startDemo = 'public'`.

**Why the header is read only for a v1 body.** `field` follows the same rule (v275): an answer the server did not
word — a proxy's HTML 503, a dead server — carries nothing the client should act on. A proxy's own `Retry-After`
on a gateway page is not the demo limiter's window, and showing "Try again in 30 minutes" for it would be a lie.
Only whole seconds are accepted: the server always sends an integer (V279-3, v272's `STREAM_RETRY_S`), and the
HTTP-date form is not worth a parser nobody calls.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/api/interceptors.spec.ts`, inside `describe('http interceptors', ...)`, directly after the test
`'keeps an HTML 413 from the body limit unavailable, with no field (v275)'`, add:

```ts
  /* -- v279: Retry-After ------------------------------------------------ */

  const failWithHeaders = (body: string | Object, status: number, headers: Record<string, string>) =>
    new Promise<ApiError>((resolve) => {
      http.post('/api/v1/session/demo', {}).subscribe({ error: (e: ApiError) => resolve(e) });
      backend.expectOne('/api/v1/session/demo').flush(body, { status, statusText: 'Error', headers });
    });

  it('carries the Retry-After seconds of a v1 refusal (v279)', async () => {
    const error = await failWithHeaders(
      { error: { code: 'rate_limited', message: 'Too many demo sessions from this network. Try again in 30 minutes.' } },
      429, { 'Retry-After': '1800' },
    );

    expect(error.code).toBe('rate_limited');
    expect(error.status).toBe(429);
    expect(error.retryAfterS).toBe(1800);
  });

  it.each(['', '  ', '-5', '1.5', '12abc', 'Wed, 21 Oct 2026 07:28:00 GMT'])(
    'leaves retryAfterS null for a Retry-After of %j, which is not whole seconds (v279)',
    async (value) => {
      const error = await failWithHeaders({ error: { code: 'rate_limited', message: 'slow down' } }, 429, { 'Retry-After': value });
      expect(error.retryAfterS).toBeNull();
    },
  );

  it('leaves retryAfterS null without the header, for a body the server did not word, and by default (v279)', async () => {
    const plain = await failWithHeaders({ error: { code: 'demo_off', message: 'The demo is not available right now.' } }, 404, {});
    expect(plain.retryAfterS).toBeNull();
    const proxy = await failWithHeaders('<html>503 Service Unavailable</html>', 503, { 'Retry-After': '120' });
    expect(proxy.code).toBe('unavailable');
    expect(proxy.retryAfterS).toBeNull();
    expect(new ApiError('rate_limited', 429, 'x').retryAfterS).toBeNull();
    expect(new ApiError('rate_limited', 429, 'x', null, 60).retryAfterS).toBe(60);
  });
```

At the end of `frontend/src/app/api/api-client.spec.ts`, add a new block. Extend the `./models` import at the top of
the file with `Identity`:

```ts
import {
  CREDIT_CV_DOWNLOAD_URL, CREDIT_CV_URL, CV_MAX_BYTES, Credit, CreditCvMeta, CreditProfileInput, CvUploadEvent, Identity,
} from './models';
```

```ts
describe('ApiClient — v279 demo session', () => {
  let api: ApiClient;
  let http: HttpTestingController;
  let refreshes: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    refreshes = vi.fn();
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(
          withInterceptors([loadingInterceptor, errorInterceptor, authInterceptor, routeRefreshInterceptor]),
        ),
        provideHttpClientTesting(),
        { provide: RouteRefreshService, useValue: { requestMutationRefresh: refreshes } },
      ],
    });
    api = TestBed.inject(ApiClient);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('startDemo POSTs an empty JSON body to /session/demo and never asks for a route refresh', () => {
    const identity: Identity = {
      authenticated: true, username: 'demo', role: 'viewer',
      demo: true, demo_expires_at: '2026-12-21T18:00:00+00:00',
    };
    let got: Identity | undefined;
    api.startDemo().subscribe((body) => (got = body));

    const req = http.expectOne('/api/v1/session/demo');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({});
    expect(req.request.withCredentials).toBe(true);
    expect(req.request.context.get(SKIP_ROUTE_REFRESH)).toBe(true);
    req.flush(identity);

    expect(got).toEqual(identity);
    expect(refreshes).not.toHaveBeenCalled();
  });

  it('reads demo_available off the anonymous identity untouched', () => {
    let got: Identity | undefined;
    api.session().subscribe((body) => (got = body));
    http.expectOne('/api/v1/session').flush({ authenticated: false, username: null, role: null, demo_available: true });
    expect(got?.demo_available).toBe(true);
  });
});
```

In `frontend/src/app/auth/write-calls.spec.ts`, replace the public-gate test (after V272-39 it expects
`['login', 'loginTotp', 'logout']`) with:

```ts
  it('keeps sign-in (both steps), the demo and sign-out public, and only those', () => {
    const publicCalls = Object.entries(WRITE_CALLS).filter(([, gate]) => gate === 'public').map(([name]) => name).sort();
    expect(publicCalls).toEqual(['login', 'loginTotp', 'logout', 'startDemo']);
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/api/interceptors.spec.ts`
Expected: FAIL — `retryAfterS` is `undefined`, not `1800` or `null`.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/api/api-client.spec.ts`
Expected: FAIL — `api.startDemo is not a function` (TypeScript also reports the unknown `demo` keys on `Identity`).

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/auth/write-calls.spec.ts`
Expected: FAIL — the public list lacks `startDemo`.

- [ ] **Step 3: Implement**

`frontend/src/app/api/models.ts` — `Identity` becomes:

```ts
export interface Identity {
  authenticated: boolean;
  username: string | null;
  /** v207: who the session is; null when anonymous, and when an older server omits it, so the SPA shows the viewer layout. */
  role: Role | null;
  /** v279: on the anonymous answer only -- whether `POST /session/demo` may mint. It says nothing about the
   *  demo account's state; the endpoint's single 404 hides that too. Absent from an older server: no demo. */
  demo_available?: boolean;
  /** v279: true for a demo session; absent for every other session. */
  demo?: boolean;
  /** v279: a demo session's absolute end, UTC ISO-8601; absent for every other session. */
  demo_expires_at?: string | null;
}
```

`frontend/src/app/api/api-client.ts` — in the session section, directly after `logout()`:

```ts
  /** v279: one read-only demo session, no credentials. Refusals: 403 `cross_site`, 409 `signed_in`,
   *  404 `demo_off`, 429 `rate_limited` with `Retry-After` (read as `ApiError.retryAfterS`). */
  startDemo(): Observable<Identity> {
    return this.http.post<Identity>(`${this.base}/session/demo`, {}, this.skipRouteRefresh);
  }
```

`frontend/src/app/api/api-error.ts` — the constructor gains a fifth parameter after `field`:

```ts
export class ApiError extends Error {
  constructor(
    readonly code: ApiErrorCode | string,
    readonly status: number,
    message: string,
    /** v275: the input a v1 validation error names (`"email"`, `"links.2.url"`,
     *  `"file"`, `"body"`), so a form can mark it inline. Null when the server
     *  named none, and always null for a failure the server did not word. */
    readonly field: string | null = null,
    /** v279: the `Retry-After` of a v1 refusal, in whole seconds (a 429 from the
     *  demo limiter or a stream cap). Null when absent, not whole seconds, or
     *  on a failure the server did not word -- the same rule as `field`. */
    readonly retryAfterS: number | null = null,
  ) {
    super(message);
    this.name = 'ApiError';
  }
```

Leave `isAuth` and the rest of the file unchanged.

`frontend/src/app/api/interceptors.ts` — in `toApiError`, pass the header on the declared branch only, and add the
helper below the function:

```ts
  if (declared?.code) {
    // v275: only a string names an input; anything else is not a field the
    // client could mark, so it is dropped rather than coerced.
    const field = typeof declared.field === 'string' ? declared.field : null;
    return new ApiError(
      declared.code, response.status, declared.message ?? response.message, field, retryAfterSeconds(response),
    );
  }
```

```ts
/** v279: `Retry-After` as whole seconds, or null. The server only ever sends
 *  an integer (the demo limiter, v272's stream cap); an HTTP date or anything
 *  else is treated as absent rather than parsed. */
function retryAfterSeconds(response: HttpErrorResponse): number | null {
  const raw = response.headers?.get('Retry-After')?.trim() ?? '';
  return /^\d+$/.test(raw) ? Number(raw) : null;
}
```

The `unavailable` branches (`status 0`, non-v1 body) keep the four-argument call, so `retryAfterS` stays `null`.

`frontend/src/app/auth/write-calls.ts` — in `WRITE_CALLS`, directly after the `logout` row:

```ts
  startDemo: 'public',             // session.store (V279-12); mints a read-only viewer session
```

and extend the header comment's `public` line to read:
`` - `public` — sign-in/out and the demo mint; every principal may call it. ``

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/api/interceptors.spec.ts`
Expected: PASS.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/api/api-client.spec.ts`
Expected: PASS.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/auth/write-calls.spec.ts`
Expected: PASS (the first test also passes: `startDemo` is a new mutating method and now has its row).

Run: `cd frontend && npx eslint src/app/api src/app/auth`
Expected: no problems in the changed files.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/api/models.ts frontend/src/app/api/api-client.ts frontend/src/app/api/api-error.ts \
  frontend/src/app/api/interceptors.ts frontend/src/app/auth/write-calls.ts \
  frontend/src/app/api/api-client.spec.ts frontend/src/app/api/interceptors.spec.ts frontend/src/app/auth/write-calls.spec.ts
git commit -m "feat(ui): demo mint client call, identity demo fields and Retry-After on ApiError (V279-11)"
```

### Task V279-12: `SessionStore` demo state and the demo mint

**Model:** sonnet — new state fields, one computed and one async method on an existing signal store, with the boot and login test helpers already in the same spec.

(Split at write time for the 20 KB cap: the entry page's sign-in methods, `expire()` and `logout()` are V279-12b,
directly below. This task adds **all five** state fields, so V279-12b only adds methods.)

**Files:**
- Modify: `frontend/src/app/stores/session.store.ts`
- Test: `frontend/src/app/stores/session.store.spec.ts` (new `describe` at the end of `describe('SessionStore', ...)`)

**Interfaces:**
- Consumes: `ApiClient.startDemo(): Observable<Identity>`, `Identity.demo_available?`, `Identity.demo?`,
  `Identity.demo_expires_at?`, `ApiError.retryAfterS` (V279-11). v272's `SessionState.step`, `isTotpStep`, and the
  `login` / `submitCode` success patches (V272-39).
- Produces (read by V279-12b and V279-16..V279-22):
  - state `demo: boolean`, `demoExpiresAt: string | null`, `demoAvailable: boolean`, `ended: 'demo' | null`,
    `signInSource: 'entry' | null` (each readable as a signal, e.g. `store.demoAvailable()`).
  - computed `isDemo` — authenticated and `demo`.
  - `startDemo(target?: string | null): Promise<DemoStartResult>`.
  - `export type DemoStartResult = { ok: true } | { ok: false; reason: 'off' | 'limited' | 'failed'; retryAfterS: number | null }`.

**Behaviour, from spec §1.1 and §2.4:**

| Call | Effect |
|---|---|
| `boot()` | unchanged; the identity's `demo_available` (anonymous answer only), `demo`, `demo_expires_at` land through `fromIdentity` |
| `startDemo(target)` | `POST /session/demo`; on success `fromIdentity` plus `redirectTo = target ?? redirectTo` in **one** patch, so `App`'s SR58 effect (`app.ts:99-103`) lands on the fact's page, the deep link, or the Dashboard; also clears `ended`, `signInRequested`, `signInSource`, `error` |
| `startDemo` refused | state untouched (still anonymous, `error` untouched — it belongs to the login form, `redirectTo` not replaced); the result says why |
| `login` / `submitCode` success | also clear `ended` and `signInSource` |

Refusal → `reason`: `demo_off` → `'off'`; `rate_limited` → `'limited'` with `retryAfterS` from the error; anything
else (`cross_site`, `signed_in`, a 500, a dead server, a 200 that is not authenticated) → `'failed'`, `retryAfterS: null`.
Table-driven, so `startDemo` stays far under complexity 15.

- [ ] **Step 1: Write the failing tests**

Append inside `describe('SessionStore', () => { ... })` of `frontend/src/app/stores/session.store.spec.ts`, after
the v275 Credit block (and after v272's TOTP block if it sits last):

```ts
  /* -- v279: demo state and the mint ------------------------------------- */

  describe('demo state and the mint (v279)', () => {
    const DEMO_URL = '/api/v1/session/demo';
    const DEMO_IDENTITY = {
      authenticated: true, username: 'demo', role: 'viewer',
      demo: true, demo_expires_at: '2026-12-21T18:00:00+00:00',
    };

    const bootWith = (body: object, url = '/') => {
      const done = store.boot(url);
      backend.expectOne('/api/v1/session').flush(body);
      return done;
    };
    const bootAnonymous = (url = '/') =>
      bootWith({ authenticated: false, username: null, role: null, demo_available: true }, url);

    const mint = async (target?: string | null) => {
      const done = target === undefined ? store.startDemo() : store.startDemo(target);
      backend.expectOne(DEMO_URL).flush(DEMO_IDENTITY);
      return done;
    };

    const refuse = (code: string, status: number, headers: Record<string, string> = {}) => {
      const done = store.startDemo('/risk');
      backend.expectOne(DEMO_URL).flush({ error: { code, message: `refused: ${code}` } }, { status, statusText: 'Error', headers });
      return done;
    };

    /* boot */

    it('starts with no demo, nothing ended and no sign-in source', () => {
      expect([store.demo(), store.demoExpiresAt(), store.demoAvailable(), store.ended(), store.signInSource()])
        .toEqual([false, null, false, null, null]);
    });

    it('reads demo_available off the anonymous answer', async () => {
      await bootAnonymous();
      expect(store.demoAvailable()).toBe(true);
    });

    it('has no demo available when the anonymous answer omits it', async () => {
      await boot(false, null);
      expect(store.demoAvailable()).toBe(false);
    });

    it('fails closed on demo_available inside an authenticated answer', async () => {
      await bootWith({ authenticated: true, username: 'admin', role: 'admin', demo_available: true });
      expect(store.demoAvailable()).toBe(false);
    });

    it('knows a demo session and its end from the identity', async () => {
      await bootWith(DEMO_IDENTITY);
      expect(store.isDemo()).toBe(true);
      expect(store.isViewer()).toBe(true);
      expect(store.demoExpiresAt()).toBe('2026-12-21T18:00:00+00:00');
    });

    it.each([
      { username: 'admin', role: 'admin' },
      { username: 'viewer1', role: 'viewer' },
    ])('is no demo for a $role session', async ({ username, role }) => {
      await bootWith({ authenticated: true, username, role });
      expect(store.isDemo()).toBe(false);
      expect(store.demoExpiresAt()).toBeNull();
    });

    it('ignores demo fields on an anonymous answer', async () => {
      await bootWith({ authenticated: false, username: null, role: null, demo: true, demo_expires_at: '2026-12-21T18:00:00+00:00' });
      expect(store.demo()).toBe(false);
      expect(store.demoExpiresAt()).toBeNull();
    });

    /* startDemo */

    it('mints, becomes a read-only demo session and keeps the deep link for SR58', async () => {
      await bootAnonymous('/trades/1234');

      const result = await mint();

      expect(result).toEqual({ ok: true });
      expect(store.isAuthenticated()).toBe(true);
      expect(store.isDemo()).toBe(true);
      expect(store.username()).toBe('demo');
      expect(store.takeRedirect()).toBe('/trades/1234');
    });

    it('lands on the target a fact row names, replacing the deep link', async () => {
      await bootAnonymous('/trades/1234');
      await mint('/insights/research');
      expect(store.takeRedirect()).toBe('/insights/research');
    });

    it('keeps the deep link when the target is null', async () => {
      await bootAnonymous('/guide');
      await mint(null);
      expect(store.takeRedirect()).toBe('/guide');
    });

    it('sends nothing but the mint', async () => {
      await bootAnonymous();
      await mint();
      backend.verify();
    });

    it('clears an ended demo, a pending sign-in and its source on a mint', async () => {
      await bootAnonymous();
      patchState(unprotected(store), { ended: 'demo', signInRequested: true, signInSource: 'entry' });
      await mint();
      expect([store.ended(), store.signInRequested(), store.signInSource()]).toEqual([null, false, null]);
    });

    it.each([
      { code: 'demo_off', status: 404, headers: {}, expected: { ok: false, reason: 'off', retryAfterS: null } },
      { code: 'rate_limited', status: 429, headers: { 'Retry-After': '1800' }, expected: { ok: false, reason: 'limited', retryAfterS: 1800 } },
      { code: 'rate_limited', status: 429, headers: {}, expected: { ok: false, reason: 'limited', retryAfterS: null } },
      { code: 'cross_site', status: 403, headers: {}, expected: { ok: false, reason: 'failed', retryAfterS: null } },
      { code: 'signed_in', status: 409, headers: {}, expected: { ok: false, reason: 'failed', retryAfterS: null } },
    ])('answers $code ($status) with $expected.reason and changes nothing', async ({ code, status, headers, expected }) => {
      await bootAnonymous('/trades/1234');

      const result = await refuse(code, status, headers);

      expect(result).toEqual(expected);
      expect(store.isAuthenticated()).toBe(false);
      expect(store.error()).toBeNull();
      expect(store.demoAvailable()).toBe(true);
      expect(store.takeRedirect()).toBe('/trades/1234');
    });

    it('calls a dead server and an HTML 500 failed', async () => {
      await bootAnonymous();
      const dead = store.startDemo();
      backend.expectOne(DEMO_URL).error(new ProgressEvent('error'), { status: 0, statusText: '' });
      expect(await dead).toEqual({ ok: false, reason: 'failed', retryAfterS: null });

      const html = store.startDemo();
      backend.expectOne(DEMO_URL).flush('<html>500</html>', { status: 500, statusText: 'Error' });
      expect(await html).toEqual({ ok: false, reason: 'failed', retryAfterS: null });
      expect(store.isAuthenticated()).toBe(false);
    });

    it('calls a 200 that is not a session failed and stays anonymous', async () => {
      await bootAnonymous();
      const done = store.startDemo();
      backend.expectOne(DEMO_URL).flush({ authenticated: false, username: null, role: null });
      expect(await done).toEqual({ ok: false, reason: 'failed', retryAfterS: null });
      expect(store.isAuthenticated()).toBe(false);
    });

    /* sign-in clears the v279 marks */

    it('clears an ended demo and the sign-in source on a successful login', async () => {
      await boot(false, null);
      patchState(unprotected(store), { ended: 'demo', signInSource: 'entry' });
      const done = store.login('admin', 'admin');
      backend.expectOne('/api/v1/session').flush({ authenticated: true, username: 'admin', role: 'admin' });
      await done;
      expect([store.ended(), store.signInSource(), store.isDemo()]).toEqual([null, null, false]);
    });
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/session.store.spec.ts`
Expected: FAIL — `store.demoAvailable is not a function`, `store.startDemo is not a function` (and TypeScript errors
on the same names).

- [ ] **Step 3: Implement**

All edits are in `frontend/src/app/stores/session.store.ts`. The file is the post-V272-39 one: keep `step`,
`isTotpStep`, `normaliseCode`, `submitCode` and `cancelTotp` exactly as v272 left them.

3a. Add five fields at the end of `interface SessionState` (after `signInRequested`, and after v272's `step`):

```ts
  /** v279: this session is a read-only demo (identity `demo: true`). Presentation
   *  only: the server's pure check is the boundary. */
  demo: boolean;
  /** v279: the demo's absolute end, UTC ISO-8601; null for any other session. */
  demoExpiresAt: string | null;
  /** v279: the anonymous identity said the demo can be minted. Fails closed:
   *  false when absent, and false on any authenticated answer. */
  demoAvailable: boolean;
  /** v279: set by `expire()` when the session it ended was a demo, so the entry
   *  page says "Your demo has ended." Cleared by a new mint or a sign-in. */
  ended: 'demo' | null;
  /** v279: where the login form was asked for. `'entry'` lets the form skip its
   *  username autofocus on a coarse pointer (V279-18); null otherwise. */
  signInSource: 'entry' | null;
```

3b. Below `arrivalUrl`, add the result type and the refusal table:

```ts
/** v279: what a demo control learns from `startDemo()`. */
export type DemoStartResult =
  | { ok: true }
  | { ok: false; reason: 'off' | 'limited' | 'failed'; retryAfterS: number | null };

/** v279: the refusals the entry page words itself; every other one is `failed`. */
const DEMO_REFUSALS: Readonly<Partial<Record<string, 'off' | 'limited'>>> = {
  demo_off: 'off',
  rate_limited: 'limited',
};

const DEMO_FAILED: DemoStartResult = { ok: false, reason: 'failed', retryAfterS: null };

function demoFailure(error: unknown): DemoStartResult {
  if (!(error instanceof ApiError)) return DEMO_FAILED;
  const reason = DEMO_REFUSALS[error.code] ?? 'failed';
  return { ok: false, reason, retryAfterS: reason === 'limited' ? error.retryAfterS : null };
}
```

3c. `fromIdentity` carries the three demo fields:

```ts
/** What an identity answer says about the session. Fails closed: no role (or an
 *  anonymous answer) means no role; `demo_available` counts only on an
 *  anonymous answer, `demo` only on an authenticated one. */
function fromIdentity(
  identity: Identity,
): Pick<SessionState, 'status' | 'username' | 'role' | 'demo' | 'demoExpiresAt' | 'demoAvailable'> {
  const authenticated = identity.authenticated;
  const demo = authenticated && identity.demo === true;
  return {
    status: authenticated ? 'authenticated' : 'anonymous',
    username: identity.username,
    role: authenticated ? identity.role ?? null : null,
    demo,
    demoExpiresAt: demo ? identity.demo_expires_at ?? null : null,
    demoAvailable: !authenticated && identity.demo_available === true,
  };
}
```

3d. `initial` gains:

```ts
  demo: false,
  demoExpiresAt: null,
  demoAvailable: false,
  ended: null,
  signInSource: null,
```

3e. `withComputed` destructures `demo` too and adds `isDemo`:

```ts
  withComputed(({ status, username, role, demo }) => ({
    // ... the five existing computeds unchanged ...
    /** v279: an authenticated read-only demo session (role `viewer` as well). */
    isDemo: computed(() => status() === 'authenticated' && demo()),
  })),
```

3f. In `login` (and in v272's `submitCode`), the success patch that spreads `fromIdentity(...)` also clears the
two v279 marks. After V272-39 the `login` success line reads
`patchState(store, { ...fromIdentity(answer), step: 'password', submitting: false, ... })`; add to it, and to the
`submitCode` success patch:

```ts
ended: null, signInSource: null,
```

Do not touch either catch branch: a rejected password must keep `ended` and `signInSource` (V279-12b tests it).

3g. Add `startDemo` directly after `showPublicCredit`:

```ts
    /**
     * v279: every demo control on the entry page. One mint, then the identity
     * and the landing page in ONE patch, so `App`'s SR58 effect reads the
     * redirect as the status flips: a fact row's page (`target`), else the
     * deep link, else the Dashboard. A refusal changes nothing in the store;
     * the entry page words it from the result (`error` is the login form's).
     */
    async startDemo(target: string | null = null): Promise<DemoStartResult> {
      try {
        const identity = await firstValueFrom(api.startDemo());
        if (!identity.authenticated) return DEMO_FAILED;
        patchState(store, {
          ...fromIdentity(identity),
          redirectTo: target ?? store.redirectTo(),
          error: null, ended: null, signInRequested: false, signInSource: null,
        });
        return { ok: true };
      } catch (error) {
        return demoFailure(error);
      }
    },
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/session.store.spec.ts`
Expected: PASS — the new block and every existing test (boot, login, TOTP, expiry, logout, Credit switch).

Run: `cd frontend && npx eslint src/app/stores/session.store.ts src/app/stores/session.store.spec.ts`
Expected: no problems.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/stores/session.store.ts frontend/src/app/stores/session.store.spec.ts
git commit -m "feat(ui): session store knows demo sessions and mints them (V279-12)"
```

### Task V279-12b: `SessionStore` entry sign-in, Back, and an ended demo

**Model:** sonnet — two small methods and two widened patches, plus `expire()`, which runs for every 401 in the app and must keep a rejected password's form intact.

**Files:**
- Modify: `frontend/src/app/stores/session.store.ts` (`requestSignIn`, `showEntry`, `beginSignIn`, `showPublicCredit`, `expire`, `logout`)
- Test: `frontend/src/app/stores/session.store.spec.ts` (new `describe` after V279-12's)

**Interfaces:**
- Consumes: the five state fields, `isDemo` and `startDemo` (V279-12); v272's `step: 'password'` in `expire` and
  `logout` (V272-39).
- Produces (read by V279-17, V279-18):
  - `requestSignIn(): void` — `signInRequested: true`, `signInSource: 'entry'`; keeps `redirectTo`.
  - `showEntry(): void` — `signInRequested: false`, `error: null`, `signInSource: null`; keeps `redirectTo`.
  - `expire()` sets `ended: 'demo'` and clears `demo` / `demoExpiresAt` when the session it ends was an
    authenticated demo.

**Behaviour, from spec §1.1:**

| Call | Effect |
|---|---|
| `requestSignIn()` | the entry page's Sign in: login form, **keeps** the deep link (unlike `beginSignIn`, `:194`) |
| `showEntry()` | the form's Back link: entry page again, no stale error, deep link kept |
| `beginSignIn`, `showPublicCredit` | also clear `signInSource` (Credit is not the entry page; V279-18 skips autofocus only for `'entry'`) |
| `expire()` | as today, plus `demo` cleared and `ended: 'demo'` when the ending session was a demo; an anonymous 401 (a rejected password) keeps `ended` and `signInSource` |
| `logout()` | also clears `demo` / `demoExpiresAt` before the reload |

- [ ] **Step 1: Write the failing tests**

Append inside `describe('SessionStore', () => { ... })` of `frontend/src/app/stores/session.store.spec.ts`, after
V279-12's `describe('demo state and the mint (v279)', ...)`:

```ts
  describe('the entry page sign-in and an ended demo (v279)', () => {
    const DEMO_URL = '/api/v1/session/demo';
    const DEMO_IDENTITY = {
      authenticated: true, username: 'demo', role: 'viewer',
      demo: true, demo_expires_at: '2026-12-21T18:00:00+00:00',
    };

    const bootWith = (body: object, url = '/') => {
      const done = store.boot(url);
      backend.expectOne('/api/v1/session').flush(body);
      return done;
    };
    const bootAnonymous = (url = '/') =>
      bootWith({ authenticated: false, username: null, role: null, demo_available: true }, url);

    const mint = async () => {
      const done = store.startDemo();
      backend.expectOne(DEMO_URL).flush(DEMO_IDENTITY);
      return done;
    };

    const rejectPassword = async () => {
      const done = store.login('admin', 'wrong');
      backend.expectOne('/api/v1/session').flush(
        { error: { code: 'auth', message: 'Invalid username or password.' } },
        { status: 401, statusText: 'Unauthorized' },
      );
      await done;
      // The 401 reaches expire() through the interceptor seam; zoneless, the
      // effect runs only when change detection does.
      TestBed.inject(ApplicationRef).tick();
    };

    /* entry page sign-in */

    it('asks for the login form from the entry page and keeps the deep link', async () => {
      await bootAnonymous('/trades/1234');
      store.requestSignIn();
      expect(store.signInRequested()).toBe(true);
      expect(store.signInSource()).toBe('entry');
      expect(store.takeRedirect()).toBe('/trades/1234');
    });

    it('keeps the form, its error and the entry source through a rejected password', async () => {
      await bootAnonymous();
      store.requestSignIn();
      await rejectPassword();
      expect(store.signInRequested()).toBe(true);
      expect(store.error()).toBe('Invalid username or password.');
      expect(store.signInSource()).toBe('entry');
    });

    it('goes back to the entry page without the stale error and keeps the deep link', async () => {
      await bootAnonymous('/trades/1234');
      store.requestSignIn();
      await rejectPassword();

      store.showEntry();

      expect(store.signInRequested()).toBe(false);
      expect(store.error()).toBeNull();
      expect(store.signInSource()).toBeNull();
      expect(store.takeRedirect()).toBe('/trades/1234');
    });

    it('drops the entry source on the Credit page switches', async () => {
      await bootAnonymous();
      store.requestSignIn();
      store.showPublicCredit();
      expect(store.signInSource()).toBeNull();
      store.requestSignIn();
      store.beginSignIn('/credit');
      expect(store.signInSource()).toBeNull();
      expect(store.signInRequested()).toBe(true);
    });

    /* ending */

    it('marks an expired demo as ended and drops its demo fields', async () => {
      await bootAnonymous();
      await mint();
      patchState(unprotected(store), { signInRequested: true, signInSource: 'entry' });

      store.expire();

      expect(store.isAuthenticated()).toBe(false);
      expect(store.ended()).toBe('demo');
      expect(store.isDemo()).toBe(false);
      expect(store.demo()).toBe(false);
      expect(store.demoExpiresAt()).toBeNull();
      expect(store.signInRequested()).toBe(false);
      expect(store.signInSource()).toBeNull();
    });

    it('ends a demo on a 401 from any request', async () => {
      await bootWith(DEMO_IDENTITY);
      const http = TestBed.inject(HttpClient);
      http.get('/api/v1/dashboard').subscribe({ error: () => {} });
      backend.expectOne((req) => req.url === '/api/v1/dashboard').flush(
        { error: { code: 'auth', message: 'Authentication required.' } },
        { status: 401, statusText: 'Unauthorized' },
      );
      TestBed.inject(ApplicationRef).tick();

      expect(store.isAuthenticated()).toBe(false);
      expect(store.ended()).toBe('demo');
      expect(store.error()).toBeNull();
    });

    it.each([
      { username: 'admin', role: 'admin' },
      { username: 'viewer1', role: 'viewer' },
    ])('does not call an expired $role session a demo', async ({ username, role }) => {
      await bootWith({ authenticated: true, username, role });
      store.expire();
      expect(store.ended()).toBeNull();
    });

    it('keeps the ended mark through a rejected password, and clears it on a new mint', async () => {
      await bootAnonymous();
      await mint();
      store.expire();
      store.requestSignIn();
      await rejectPassword();
      expect(store.ended()).toBe('demo');

      await mint();
      expect(store.ended()).toBeNull();
      expect(store.isDemo()).toBe(true);
    });

    it('drops the demo fields on End demo, before the reload', async () => {
      // Same stub as 'reloads the page after logging out' above.
      const reload = vi.fn();
      Object.defineProperty(window, 'location', {
        configurable: true,
        value: { ...window.location, reload },
      });
      await bootWith(DEMO_IDENTITY);

      const done = store.logout();
      backend.expectOne('/api/v1/session').flush({ authenticated: false, username: null, role: null });
      await done;

      expect([store.demo(), store.demoExpiresAt(), store.isAuthenticated()]).toEqual([false, null, false]);
      expect(reload).toHaveBeenCalledOnce();
    });
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/session.store.spec.ts`
Expected: FAIL — `store.requestSignIn is not a function`, `store.showEntry is not a function`; `ended()` stays
`null` after a demo expires; `demo()` stays `true` after `expire()` and `logout()`.

- [ ] **Step 3: Implement**

All edits are in `frontend/src/app/stores/session.store.ts`.

3a. `beginSignIn` and `showPublicCredit` each add `signInSource: null` to their patch:

```ts
    beginSignIn(target: string): void {
      patchState(store, { redirectTo: target, signInRequested: true, signInSource: null });
    },

    showPublicCredit(): void {
      patchState(store, { redirectTo: null, signInRequested: false, error: null, signInSource: null });
    },
```

3b. Add two methods directly after `showPublicCredit` (before V279-12's `startDemo`):

```ts
    /**
     * v279 (spec §1.1): **Sign in** on the entry page. Unlike `beginSignIn`,
     * the deep link `boot()` captured is kept: the visitor asked for
     * `/trades/1234`, and signing in from the entry page should still land there.
     */
    requestSignIn(): void {
      patchState(store, { signInRequested: true, signInSource: 'entry' });
    },

    /** v279: the login form's **Back** link -- the entry page again, no stale
     *  error, deep link kept. */
    showEntry(): void {
      patchState(store, { signInRequested: false, error: null, signInSource: null });
    },
```

3c. `logout` adds the demo fields to its patch (the reload follows; this keeps the frame before it honest):

```ts
      patchState(store, {
        status: 'anonymous', username: null, role: null, step: 'password', demo: false, demoExpiresAt: null,
      });
```

3d. `expire` — the whole method after this task (v272's `step: 'password'` kept):

```ts
    expire(redirectTo?: string): void {
      // v249: nothing remembered from this session may be shown to the next.
      memory.clear();
      const fallback = `${location.pathname}${location.search}`;
      const requested = redirectTo ?? fallback;
      const remembered = requested && requested !== '/' ? requested : null;
      // An authenticated session ending is a sign-out; an anonymous 401 is a
      // rejected password, which must keep the form, its error and its source.
      const wasSignedIn = store.status() === 'authenticated';
      patchState(store, {
        status: 'anonymous', username: null, role: null, step: 'password',
        demo: false, demoExpiresAt: null,
        // v279: the entry page says "Your demo has ended." for this one.
        ended: wasSignedIn && store.demo() ? 'demo' : store.ended(),
        redirectTo: redirectTo !== undefined
          ? remembered
          : store.redirectTo() ?? remembered,
        error: wasSignedIn ? null : store.error(),
        signInRequested: wasSignedIn ? false : store.signInRequested(),
        signInSource: wasSignedIn ? null : store.signInSource(),
      });
    },
```

The `onInit` hook's `untracked(() => store.expire())` is unchanged: `expire` now also reads `demo`, `ended` and
`signInSource`, and `untracked` already keeps those reads out of the effect. `expire` stays well under complexity
15 (six ternaries and one `&&`).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/stores/session.store.spec.ts`
Expected: PASS — both v279 blocks and every existing test (the v275 `'drops the request when an authenticated
session expires'` and `'keeps the login form through a rejected password'` tests pin the unchanged halves of
`expire`).

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/app.spec.ts`
Expected: PASS (the gate reads `status` and `signInRequested` only; nothing it asserts moved).

Run: `cd frontend && npx eslint src/app/stores/session.store.ts src/app/stores/session.store.spec.ts`
Expected: no problems.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/stores/session.store.ts frontend/src/app/stores/session.store.spec.ts
git commit -m "feat(ui): entry page sign-in and Back, and an ended demo is remembered (V279-12b)"
```

### Task V279-13: Sticky option on `ToastService.show`

**Model:** haiku — one optional parameter on one method, the duration rule widened by one condition, with the service's own fake-timer spec pattern to copy.

**Files:**
- Modify: `frontend/src/app/shell/toast.service.ts` (`ToastOptions`, `show`)
- Test: `frontend/src/app/shell/toast.service.spec.ts`

**Interfaces:**
- Consumes: nothing new.
- Produces (read by V279-21):
  - `export interface ToastOptions { sticky?: boolean }`
  - `show(message: string, kind: ToastKind = 'info', ms?: number, target?: ToastTarget, options?: ToastOptions): number`
    — `options.sticky === true` gives the toast `ms: null` for **any** kind: no timer, no clock, it stays until
    dismissed. Without `options` (every existing caller) nothing changes.

**Why an option and not a long `ms` or `kind: 'error'`.** Spec §2.4's ten-minute notice "stays until dismissed".
A large `ms` would still dismiss itself (and would read as a countdown to anyone inspecting `remaining()`), and
`'error'` would paint a routine notice as a failure. The host (`toast-host.ts:98`) already renders a Dismiss button
on every toast, and `pause` / `resume` / `remaining` are no-ops without a clock, so nothing else changes.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/shell/toast.service.spec.ts`, extend the import with `ToastOptions`:

```ts
import {
  TOAST_MS, TOAST_TOUCH_RESUME_MS, TOAST_VISIBLE, ToastKind, ToastOptions, ToastService, isAttentionKind,
} from './toast.service';
```

and add, directly after the test `'keeps an error until dismissed, even when a time is passed'`:

```ts
  /* -- v279: sticky toasts ------------------------------------------------ */

  it.each(['info', 'warn', 'alert', 'expired'] as ToastKind[])(
    'keeps a sticky %s toast until dismissed, with no clock (v279)',
    (kind) => {
      const id = toasts.show('Your demo ends in 10 minutes.', kind, undefined, undefined, { sticky: true });
      expect(toasts.toasts()[0]).toMatchObject({ kind, ms: null, paused: false, target: null });
      expect(toasts.remaining(id)).toBeNull();

      vi.advanceTimersByTime(3_600_000);
      expect(present(id)).toBe(true);

      toasts.dismiss(id);
      expect(present(id)).toBe(false);
    },
  );

  it('lets sticky win over an explicit time (v279)', () => {
    const id = toasts.show('Stay', 'info', 2000, undefined, { sticky: true });
    vi.advanceTimersByTime(60_000);
    expect(present(id)).toBe(true);
    expect(toasts.toasts()[0].ms).toBeNull();
  });

  it('ignores pause and resume on a sticky toast (v279)', () => {
    const id = toasts.show('Stay', 'info', undefined, undefined, { sticky: true });
    toasts.pause(id);
    expect(toasts.toasts()[0].paused).toBe(false);
    toasts.resume(id);
    vi.advanceTimersByTime(60_000);
    expect(present(id)).toBe(true);
  });

  it.each([{}, { sticky: false }, undefined] as (ToastOptions | undefined)[])(
    'times a toast as before when the options are %j (v279)',
    (options) => {
      const id = toasts.show('Saved', 'info', undefined, { kind: 'trade', id: 'p1' }, options);
      expect(toasts.toasts()[0]).toMatchObject({ ms: TOAST_MS.info, target: { kind: 'trade', id: 'p1' } });
      vi.advanceTimersByTime(TOAST_MS.info!);
      expect(present(id)).toBe(false);
    },
  );
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/toast.service.spec.ts`
Expected: FAIL — TypeScript: `ToastOptions` is not exported and `show` takes at most 4 arguments.

- [ ] **Step 3: Implement**

In `frontend/src/app/shell/toast.service.ts`, add after `interface Toast`:

```ts
/** v279: how a caller asks for more than kind and time. `sticky` keeps any kind
 *  on screen until dismissed (the demo's ten-minute notice, spec §2.4). */
export interface ToastOptions {
  sticky?: boolean;
}
```

and replace `show` with:

```ts
  show(message: string, kind: ToastKind = 'info', ms?: number, target?: ToastTarget, options?: ToastOptions): number {
    const id = this.next++;
    // Errors stay until dismissed. An error that vanishes on its own is one
    // the user can neither read twice nor act on, and the actions here move
    // money-shaped state. v279: a sticky toast of any kind stays too.
    const persists = kind === 'error' || options?.sticky === true;
    const duration = persists ? null : (ms ?? TOAST_MS[kind]);
    this.items.update((list) => [
      ...list, { id, kind, message, target: target ?? null, ms: duration, paused: false },
    ]);
    if (duration !== null) this.run(id, duration);
    return id;
  }
```

No existing caller passes a fifth argument (`git grep -n "toasts\?\.show(\|toast\.show(" frontend/src/app` lists
`forbidden.interceptor.ts`, `attention-toasts.ts`, `credit.ts`, `dashboard.ts`), so none changes.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/toast.service.spec.ts`
Expected: PASS — the new tests and every existing timing, pause and stacking test.

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/shell/toast-host.spec.ts`
Expected: PASS (the host reads `ms` and `paused` only through the service).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/shell/toast.service.ts frontend/src/app/shell/toast.service.spec.ts
git commit -m "feat(ui): toasts can stay until dismissed for any kind (V279-13)"
```

### Task V279-14: Pin: a refused event stream falls back to polling

**Model:** haiku — three spec tests against an existing fake; production code changes only if the pin fails, and the fallback code is given.

**Files:**
- Test: `frontend/src/app/api/event-stream.spec.ts` (three tests in `describe('EventStream', ...)`)
- Modify only if a pin fails: `frontend/src/app/api/event-stream.ts` (`onFailure`, lines ~343-356)

**Interfaces:**
- Consumes: v272's stream refusal, kept by V279-9: HTTP 429 with `Retry-After: 30` and a v1 error body, before any
  frame. `FakeEventSource.refuse()` (`event-stream.spec.ts:56-59`) is that answer as the browser sees it: an
  `EventSource` that gets a non-200 response fails the connection with `readyState` CLOSED (2) and never retries.
- Produces: nothing for later tasks. It pins spec §2.3's "the SPA's event stream treats that 429 as poll instead".

**What exists and what is new.** `EventStream.onFailure` (`event-stream.ts:343-349`) already degrades at once when
the source is CLOSED, and `startRecovery` retries every `RECOVERY_INTERVAL_MS` (30 000 ms, the same 30 s as the
server's `Retry-After`). The existing test `'degrades at once when the browser gives up on the connection'` refuses a
stream that had already gone live. The v279 case is different: a demo visitor's fourth tab, or a viewer when six
non-admin streams are held, is refused **on its first connect**, with no `resync` ever seen, and may be refused
again on every retry. These tests pin that a refusal on the first connect polls, that a retry happens no sooner than
30 s and keeps polling when refused again (no hot reconnect loop against a full broker), and that a retry the server
lets in goes live.

- [ ] **Step 1: Write the pin tests**

In `frontend/src/app/api/event-stream.spec.ts`, directly after the test
`'degrades at once when the browser gives up on the connection'`, add:

```ts
  /* -- v279: the server refuses the stream (429 stream caps) ------------- */

  it('polls instead when the server refuses the stream on its first connect (v279)', () => {
    stream.pollInterest(() => true);
    const trades = stream.changes('trades');
    const first = FakeEventSource.latest();

    first.refuse();

    expect(stream.state()).toBe('degraded');
    expect(first.closed).toBe(true);
    expect(trades()).toBe(0);
    vi.advanceTimersByTime(POLL_FAST_MS);
    expect(trades()).toBe(1);
  });

  it('retries a refused stream after 30 s, not sooner, and keeps polling while refused (v279)', () => {
    stream.pollInterest(() => true);
    const trades = stream.changes('trades');
    FakeEventSource.latest().refuse();

    vi.advanceTimersByTime(29_999);
    expect(FakeEventSource.instances).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(FakeEventSource.instances).toHaveLength(2);

    FakeEventSource.latest().refuse();
    expect(stream.state()).toBe('degraded');
    // No hot loop against a full broker: the next try waits for the next interval.
    vi.advanceTimersByTime(29_999);
    expect(FakeEventSource.instances).toHaveLength(2);
    vi.advanceTimersByTime(1);
    expect(FakeEventSource.instances).toHaveLength(3);

    // Polled at 15 s, 30 s, 45 s and 60 s through both refusals.
    expect(trades()).toBe(4);
  });

  it('goes live when a retry after a refusal is let in (v279)', () => {
    stream.pollInterest(() => true);
    FakeEventSource.latest().refuse();

    vi.advanceTimersByTime(30_000);
    FakeEventSource.latest().emit('resync');

    expect(stream.state()).toBe('live');
  });
```

- [ ] **Step 2: Run them, then prove they bite**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/api/event-stream.spec.ts`
Expected: PASS. These are pins of behaviour that already exists (Handoff, "SSE 429 on the client").

Prove the pins can fail: in `frontend/src/app/api/event-stream.ts`, temporarily delete the CLOSED branch at the top
of `onFailure` (the `if (source.readyState === SOURCE_CLOSED) { this.degrade(); return; }` block) and run the same
command.
Expected: FAIL — `'polls instead when the server refuses the stream on its first connect (v279)'` sees state
`connecting`, not `degraded`. Restore the branch (`git checkout frontend/src/app/api/event-stream.ts`) and run again:
PASS.

- [ ] **Step 3: Only if Step 2's first run failed — restore the refusal path**

If a pin failed before you touched `event-stream.ts`, its refusal handling has drifted since this plan was written.
`onFailure` must read exactly:

```ts
  private onFailure(source: EventSource): void {
    // Closed means the browser will not retry, so there is nothing to count.
    // v279: this is also how a refused stream (v272's 429, Retry-After 30)
    // arrives -- poll instead, and let startRecovery try again every 30 s.
    if (source.readyState === SOURCE_CLOSED) {
      this.degrade();
      return;
    }
    const now = Date.now();
    this.failures = this.failures.filter((at) => now - at < FAILURE_WINDOW_MS);
    this.failures.push(now);

    if (this.failures.length >= FAILURE_LIMIT) {
      this.degrade();
    }
  }
```

with `SOURCE_CLOSED = 2` and `RECOVERY_INTERVAL_MS = 30_000` at the top of the file, and `degrade()` calling
`startPolling()` then `startRecovery()`. Change nothing else, and run Step 2's command again: PASS. If the pins
still fail with that code in place, stop and report `BLOCKED:` with the failing assertion, rather than reworking
the stream.

- [ ] **Step 4: Run the stream's neighbours**

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/api/event-stream.spec.ts`
Expected: PASS, every test in the file (the three new ones and the existing degrade, recovery and polling tests).

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/api/event-stream.spec.ts
# and frontend/src/app/api/event-stream.ts only if Step 3 changed it
git commit -m "test(ui): pin that a refused event stream polls and retries every 30 s (V279-14)"
```

