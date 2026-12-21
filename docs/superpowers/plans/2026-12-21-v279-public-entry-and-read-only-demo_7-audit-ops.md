# v279 — Public entry page and read-only demo, part 7: layout audits, self-attack row, docs, rollout

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [`2026-12-21-v279-public-entry-and-read-only-demo-design.md`](../specs/2026-12-21-v279-public-entry-and-read-only-demo-design.md)

**Index:** [`_0-index.md`](2026-12-21-v279-public-entry-and-read-only-demo_0-index.md) for the goal, the global
constraints, `## Parallelisation`, `## Handoff` and the task ledger. This is the last part: V279-23..V279-27.

Decisions this part relies on (the index's Handoff, plus these writer's calls):

- **The audit stubs answers in the browser.** Every v279 audit state is reached with `page.route` answers
  installed for that one visit: the anonymous `GET /api/v1/session` body (with `demo_available` set), the mint
  (held open, or failed with a 500), and, for the ended state, a demo identity followed by a 401 on the next API
  call. The instance's `DEMO_ENABLED` therefore does not matter, and no real mint is spent (the limit is 5 per IP
  per hour, and a run is 7 widths × 2 themes).
- **The Dashboard demo states run in `--session viewer`**, with the real viewer cookie and the session answer
  stubbed to add `demo: true` and an expiry eight hours away. The server sees a viewer, so every Dashboard read
  is real; the SPA sees a demo, so Start here mounts.
- **The entry states visit `/dashboard`.** The server already redirects `/` there (`app.py`), and the `App`
  gate shows the entry page on any path but Credit, so `/dashboard` is where a visitor lands.
- **The stop table is the corrected one** (spec §2.3, 2026-12-21): disabling the demo account kills issued
  cookies for good (`credential_version` bump); `DEMO_ENABLED` off then on revives unexpired cookies, so that is
  the pause; a rollback resets the demo password first.
- **The self-attack demo row runs in the local pass only.** The live pass gains one read: an anonymous
  `GET /api/v1/session` whose `demo_available` is a boolean.

Verification is the narrow run: `node --test frontend/scripts/layout-audit-lib.test.mjs`,
`python scripts/dev/testrun.py file <test>`. No task runs the full suite.

# Phase 7 — Audits, the self-attack row, docs and the rollout


### Task V279-23: Layout audit — the entry page in five states

**Model:** sonnet — pure stub tables and dispatch functions with node:test cases, plus one browser wiring point in an existing loop; no product code.

**Files:**
- Modify: `frontend/scripts/layout-audit-lib.mjs` (`ENTRY_OPEN_DEMO`, `SESSION_PATH`, `DEMO_MINT_PATH`, `STUBS`, `STUB_ANSWERS`, `stubOf`, `stubAction`, `stubSessionBody`, `stubClick`, `stubWait`; five `ROUTES` entries)
- Modify: `frontend/scripts/layout-audit.mjs` (`API_ANY`, `installStub`, `visitStubbed`, `reachStub`; one line in `auditFrozen`, one in `auditWidth`; the header comment)
- Modify: `frontend/scripts/layout-audit-lib.test.mjs` (the `ROUTES` count pin, a new `describe`)

**Interfaces:**
- Consumes: V279-17/V279-18 markup — `[data-testid="entry-open-demo"]` (busy through `sb-button`'s `loading` → `aria-busy="true"`), `[data-testid="entry-status"]` (always present; `.is-error` on an error), `[data-testid="entry-ended"]`, `.sign-in-hint` (demo off); V279-6/6b anonymous body `{authenticated, username, role, demo_available, versions}`; V278-2 `FULL_WIDTHS` (seven widths), `--only`; V278-26 `ROUTES` with 40 entries.
- Produces (exported from `layout-audit-lib.mjs`, consumed by V279-24):
  - `STUBS: Record<string, { session: string, mint?: 'hold' | 'fail', api?: 'expired', click?: string, clickBelow?: number, wait: string | { narrow: string, wide: string }, state?: 'visible' | 'detached' }>`
  - `stubOf(entry) -> string | null` (a `ROUTES` entry's `stub`)
  - `stubAction(stub, method, path) -> 'session' | 'hold' | 'fail' | 'expired' | 'signed-out' | 'pass'`
  - `stubSessionBody(kind, real, { expired, nowMs }) -> object` (kinds `available`, `unavailable`, `demo-until-expired`; V279-24 adds `demo`)
  - `stubClick(stub, width) -> string | null`, `stubWait(stub, width) -> { selector, state }`
  - `STUB_ANSWERS = { fail, expired, 'signed-out' }` (each `{ status, json }`)
  - audit keys `entry:on`, `entry:off`, `entry:busy`, `entry:error`, `entry:ended` (shown as `… [anonymous]`)

**Why stubs.** The states must be reachable on any local instance and in both theme runs at seven widths: a real
mint is limited to 5 per IP per hour, and busy/error are transient. Each state's answers are installed with
`page.route` for that visit only and removed after it.

| Audit key | Session answer | Mint answer | Other API | Pressed | Measured once visible |
|---|---|---|---|---|---|
| `entry:on` | anonymous, `demo_available: true` | — | real | — | `[data-testid="entry-open-demo"]` |
| `entry:off` | anonymous, `demo_available: false` | — | real | — | `.sign-in-hint` |
| `entry:busy` | anonymous, `demo_available: true` | held open | real | Open the demo | `entry-open-demo[aria-busy="true"]` |
| `entry:error` | anonymous, `demo_available: true` | `500 internal` | real | Open the demo | `[data-testid="entry-status"].is-error` |
| `entry:ended` | a demo identity until the first 401, then anonymous, `demo_available: true` | — | `401 unauthorized`; `DELETE /session` → 200 signed out | — | `[data-testid="entry-ended"]` |

- [ ] **Step 1: Gate — the markup and the v278 audit are on `main`**

```bash
git grep -n 'data-testid="entry-open-demo"\|data-testid="entry-status"\|data-testid="entry-ended"\|class="sign-in-hint"' frontend/src/app/workspaces/entry/entry.ts
git grep -n "export const FULL_WIDTHS\|'--only'" frontend/scripts/layout-audit-lib.mjs
grep -n "ROUTES.length, " frontend/scripts/layout-audit-lib.test.mjs
```

Expected: the four markup hooks in `entry.ts` (V279-16..18); `FULL_WIDTHS` with seven widths and an `--only`
flag (V278-2); the pinned count (40 after V278-26). A missing hook or flag stops the task `BLOCKED:` naming it.
If the error class or the demo-off line is named differently in `entry.ts`, use that selector in `STUBS` below and
in the test, and say so in the report.

- [ ] **Step 2: Write the failing tests**

In `frontend/scripts/layout-audit-lib.test.mjs`, add to the import list from `./layout-audit-lib.mjs`:
`DEMO_MINT_PATH, ENTRY_OPEN_DEMO, SESSION_PATH, STUBS, STUB_ANSWERS, stubAction, stubClick, stubOf,
stubSessionBody, stubWait`.

In the test `'ROUTES visits every destination, section and tab once, on the v202 paths only (40)'`, raise the
pinned count by five (`40` → `45`, in its title and its `assert.equal(ROUTES.length, 45)`). If another number is
pinned when the task starts, raise that one by five.

Append:

```js
describe('v279 entry page states (spec v279 §1.3, §4 Layout audit)', () => {
  const ENTRY_KEYS = ['entry:on', 'entry:off', 'entry:busy', 'entry:error', 'entry:ended'];
  const entryStates = () => ROUTES.filter((entry) => (stubOf(entry) ?? '').startsWith('entry-'));

  test('ROUTES carries the five entry states, anonymous only, on /dashboard, in this order', () => {
    assert.deepEqual(entryStates().map((entry) => auditKey(entry)), ENTRY_KEYS);
    for (const entry of entryStates()) {
      assert.equal(routeOf(entry), '/dashboard');
      assert.deepEqual([...sessionsOf(entry)], ['anonymous']);
      assert.equal(clickOf(entry), null, 'a stub presses its own control');
      assert.ok(STUBS[stubOf(entry)], stubOf(entry));
    }
    const anonymous = routesFor('anonymous').map((entry) => auditKey(entry, 'anonymous'));
    for (const key of ENTRY_KEYS) assert.ok(anonymous.includes(`${key} [anonymous]`), key);
    assert.ok(!routesFor('admin').some((entry) => stubOf(entry)), 'the admin run visits no stubbed state');
    assert.equal(stubOf('/dashboard'), null);
  });

  test('stubAction: the session read, the mint and every other API call', () => {
    const { 'entry-on': on, 'entry-busy': busy, 'entry-error': error, 'entry-ended': ended } = STUBS;
    assert.equal(SESSION_PATH, '/api/v1/session');
    assert.equal(DEMO_MINT_PATH, '/api/v1/session/demo');
    assert.equal(stubAction(on, 'GET', SESSION_PATH), 'session');
    assert.equal(stubAction(on, 'POST', DEMO_MINT_PATH), 'pass');
    assert.equal(stubAction(on, 'GET', '/api/v1/health'), 'pass');
    assert.equal(stubAction(busy, 'POST', DEMO_MINT_PATH), 'hold');
    assert.equal(stubAction(error, 'POST', DEMO_MINT_PATH), 'fail');
    assert.equal(stubAction(error, 'POST', SESSION_PATH), 'pass', 'Sign in is never stubbed');
    assert.equal(stubAction(ended, 'GET', '/api/v1/trades'), 'expired');
    assert.equal(stubAction(ended, 'DELETE', SESSION_PATH), 'signed-out');
    assert.equal(stubAction(on, 'DELETE', SESSION_PATH), 'pass');
  });

  test('stubSessionBody keeps the real anonymous body and sets demo_available', () => {
    const real = { authenticated: false, username: null, role: null, demo_available: false, versions: { ui: '1.2.3', bot: '4.5.6' } };
    assert.deepEqual(stubSessionBody('available', real, { expired: false, nowMs: 0 }), { ...real, demo_available: true });
    assert.deepEqual(stubSessionBody('unavailable', { ...real, demo_available: true }, { expired: false, nowMs: 0 }), real);
  });

  test('stubSessionBody: a demo identity until the first 401, eight hours out, then anonymous', () => {
    const real = { authenticated: false, username: null, role: null, demo_available: true };
    const nowMs = Date.UTC(2026, 11, 21, 12, 0, 0);
    assert.deepEqual(stubSessionBody('demo-until-expired', real, { expired: false, nowMs }), {
      authenticated: true, username: 'demo', role: 'viewer', demo: true, demo_expires_at: '2026-12-21T20:00:00.000Z',
    });
    assert.deepEqual(stubSessionBody('demo-until-expired', real, { expired: true, nowMs }), real);
  });

  test('STUB_ANSWERS use the v1 error envelope and the anonymous identity', () => {
    assert.deepEqual(STUB_ANSWERS.fail, { status: 500, json: { error: { code: 'internal', message: 'Audit stub.' } } });
    assert.deepEqual(STUB_ANSWERS.expired, { status: 401, json: { error: { code: 'unauthorized', message: 'Sign in required.' } } });
    assert.deepEqual(STUB_ANSWERS['signed-out'], { status: 200, json: { authenticated: false, username: null, role: null } });
  });

  test('stubClick and stubWait: what each entry state presses and waits for', () => {
    assert.equal(ENTRY_OPEN_DEMO, '[data-testid="entry-open-demo"]');
    assert.equal(stubClick(STUBS['entry-on'], 390), null);
    for (const width of [390, 1440]) {
      assert.equal(stubClick(STUBS['entry-busy'], width), ENTRY_OPEN_DEMO);
      assert.equal(stubClick(STUBS['entry-error'], width), ENTRY_OPEN_DEMO);
    }
    assert.deepEqual(stubWait(STUBS['entry-on'], 390), { selector: ENTRY_OPEN_DEMO, state: 'visible' });
    assert.deepEqual(stubWait(STUBS['entry-off'], 1440), { selector: '.sign-in-hint', state: 'visible' });
    assert.deepEqual(stubWait(STUBS['entry-busy'], 768), { selector: `${ENTRY_OPEN_DEMO}[aria-busy="true"]`, state: 'visible' });
    assert.deepEqual(stubWait(STUBS['entry-error'], 1023), { selector: '[data-testid="entry-status"].is-error', state: 'visible' });
    assert.deepEqual(stubWait(STUBS['entry-ended'], 1920), { selector: '[data-testid="entry-ended"]', state: 'visible' });
  });
});
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: FAIL — the new names are not exported (`SyntaxError: … does not provide an export named 'STUBS'`).

- [ ] **Step 4: The pure half in `layout-audit-lib.mjs`**

Above `ROUTES`, add:

```js
/** v279: the API paths the entry-page stubs answer (spec v279 §2.2). */
export const SESSION_PATH = '/api/v1/session';
export const DEMO_MINT_PATH = '/api/v1/session/demo';
export const ENTRY_OPEN_DEMO = '[data-testid="entry-open-demo"]';
const STUB_DEMO_MS = 8 * 60 * 60 * 1000;

/** v279 (spec §4 Layout audit): states reached with answers stubbed in the browser for one visit, so
 *  neither the instance's DEMO_ENABLED nor a real mint (5 per IP per hour) decides what is measured.
 *  `session` names stubSessionBody's kind; `mint` / `api` how the mint and the other API calls are
 *  answered; `click` is pressed (below `clickBelow` only, when set); `wait` must reach `state`. */
export const STUBS = Object.freeze({
  'entry-on': Object.freeze({ session: 'available', wait: ENTRY_OPEN_DEMO }),
  'entry-off': Object.freeze({ session: 'unavailable', wait: '.sign-in-hint' }),
  'entry-busy': Object.freeze({ session: 'available', mint: 'hold', click: ENTRY_OPEN_DEMO, wait: `${ENTRY_OPEN_DEMO}[aria-busy="true"]` }),
  'entry-error': Object.freeze({ session: 'available', mint: 'fail', click: ENTRY_OPEN_DEMO, wait: '[data-testid="entry-status"].is-error' }),
  'entry-ended': Object.freeze({ session: 'demo-until-expired', api: 'expired', wait: '[data-testid="entry-ended"]' }),
});

/** The fixed answers a stub gives (the v1 error envelope, spec v11). */
export const STUB_ANSWERS = Object.freeze({
  fail: Object.freeze({ status: 500, json: { error: { code: 'internal', message: 'Audit stub.' } } }),
  expired: Object.freeze({ status: 401, json: { error: { code: 'unauthorized', message: 'Sign in required.' } } }),
  'signed-out': Object.freeze({ status: 200, json: { authenticated: false, username: null, role: null } }),
});

export const stubOf = (entry) => (typeof entry === 'string' ? null : entry.stub ?? null);

/** How one request is answered while `stub` is installed. Sign in (POST /session) always passes. */
export function stubAction(stub, method, path) {
  if (path === SESSION_PATH) {
    if (method === 'GET') return 'session';
    return method === 'DELETE' && stub.api === 'expired' ? 'signed-out' : 'pass';
  }
  if (path === DEMO_MINT_PATH && method === 'POST') return stub.mint ?? 'pass';
  return stub.api === 'expired' ? 'expired' : 'pass';
}

const ANONYMOUS_IDENTITY = Object.freeze({ authenticated: false, username: null, role: null });

/** The session answer: the instance's own body (`real`) with the state's fields set. `demo-until-expired`
 *  is a demo identity until the stub has answered a 401 (`expired`), then the anonymous body. */
export function stubSessionBody(kind, real, { expired, nowMs }) {
  if (kind === 'demo-until-expired' && !expired) {
    return { authenticated: true, username: 'demo', role: 'viewer', demo: true, demo_expires_at: new Date(nowMs + STUB_DEMO_MS).toISOString() };
  }
  return { ...real, ...ANONYMOUS_IDENTITY, demo_available: kind !== 'unavailable' };
}

/** Start here's row layout begins here (ViewportService.isNarrow is below it). */
export const START_HERE_ROW_MIN_WIDTH = 1024;

export function stubClick(stub, width) {
  if (!stub.click) return null;
  return stub.clickBelow && width >= stub.clickBelow ? null : stub.click;
}

export function stubWait(stub, width) {
  const { wait } = stub;
  const selector = typeof wait === 'string' ? wait : wait[width >= START_HERE_ROW_MIN_WIDTH ? 'wide' : 'narrow'];
  return { selector, state: stub.state ?? 'visible' };
}

const ANONYMOUS_ONLY = Object.freeze(['anonymous']);
const entryState = (name) => Object.freeze({ route: '/dashboard', label: `entry:${name}`, stub: `entry-${name}`, sessions: ANONYMOUS_ONLY });
```

Extend the `ROUTES` doc comment's entry shape to `{ route, label?, click?, sessions?, stub? }` with "`stub`
(v279) names a `STUBS` state installed for that visit", and append to `ROUTES`, after the last entry:

```js
  ...['on', 'off', 'busy', 'error', 'ended'].map(entryState),
```

- [ ] **Step 5: The browser half in `layout-audit.mjs`**

Add the new names to the import from `./layout-audit-lib.mjs`: `STUBS, STUB_ANSWERS, stubAction, stubClick,
stubOf, stubSessionBody, stubWait`. Beside `CHART_API`, add `const API_ANY = /\/api\/v1\//;`, and after
`unrouteFixtures`:

```js
/** v279: answer the API as `stub` says until the returned remover runs. A held mint stays open (the
 *  busy state) and is aborted on removal; the first 401 flips the session answer to anonymous. */
async function installStub(page, stub) {
  const held = [];
  let expired = false;
  const handler = async (route) => {
    const request = route.request();
    const action = stubAction(stub, request.method(), new URL(request.url()).pathname);
    if (action === 'pass') return route.fallback();
    if (action === 'hold') {
      held.push(route);
      return undefined;
    }
    if (action === 'session') {
      const real = await route.fetch().then((res) => res.json()).catch(() => ({}));
      return route.fulfill({ json: stubSessionBody(stub.session, real, { expired, nowMs: Date.now() }) });
    }
    if (action === 'expired') expired = true;
    return route.fulfill(STUB_ANSWERS[action]);
  };
  await page.route(API_ANY, handler);
  return async () => {
    await page.unroute(API_ANY, handler);
    await Promise.all(held.map((route) => route.abort().catch(() => undefined)));
  };
}

/** Runs one visit with its entry's stub installed (no stub: the visit as before). */
async function visitStubbed(page, entry, run) {
  const stub = STUBS[stubOf(entry)];
  if (!stub) return run();
  const remove = await installStub(page, stub);
  try {
    return await run();
  } finally {
    await remove();
  }
}

/** Presses the stub's control and waits until its state shows; a state never reached is no measurement. */
async function reachStub(page, entry, key, width, opts) {
  const stub = STUBS[stubOf(entry)];
  if (!stub) return;
  await pressFirst(page, stubClick(stub, width), key, width, opts);
  const { selector, state } = stubWait(stub, width);
  await page.locator(selector).first().waitFor({ state, timeout: 10_000 }).catch(() => {
    throw new CannotRun(`${key} @${width}: the state never showed (${selector} ${state})`);
  });
  await page.waitForTimeout(opts.settle);
}
```

`route.fulfill(STUB_ANSWERS[action])` takes `{ status, json }` as is. In `auditFrozen`, directly after
`await pressFirst(page, clickOf(entry), key, width, opts);`, add:

```js
  await reachStub(page, entry, key, width, opts);
```

In `auditWidth`, replace `const raw = await visit(page, entry, width, opts, limits);` with:

```js
      const raw = await visitStubbed(page, entry, () => visit(page, entry, width, opts, limits));
```

In the header comment, after the line that lists the anonymous run's routes (or at the end of the routes
paragraph), add: "v279: the anonymous run also measures the entry page in five states (`entry:on`, `entry:off`,
`entry:busy`, `entry:error`, `entry:ended`), each with the session answer and the mint stubbed in the browser
for that visit (`STUBS`), so the instance's `DEMO_ENABLED` does not matter."

- [ ] **Step 6: Run the tests to verify they pass**

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: PASS, 0 failed.

- [ ] **Step 7: The audit on the entry page, both themes, every width**

Local instance up as in V278-1 Step 5 (`.env` values loaded inside the scripts, never printed), with the
built SPA served by it (memory: copy the build to `static/app`, block the service worker — the audit already
blocks it). Use the two theme names `THEMES` holds (`git grep -n "export const THEMES" frontend/scripts/layout-audit-lib.mjs`):

```bash
for theme in <theme 1> <theme 2>; do
  node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --session anonymous --only /dashboard \
    --theme "$theme" || echo "exit $? ($theme)"
done
```

Expected: both runs exit 0 at 390, 768, 1023, 1024, 1280, 1440 and 1920, five keys per width, and a
screenshot per key and width in the printed out dir. Look at `entry-busy@390.png` and `entry-ended@1440.png`:
the busy button and the ended line are visible. A `cannot run: … the state never showed` is a selector or a
stub that does not reach its state: fix it here and re-run. A layout finding on the entry page is fixed in
`frontend/src/app/workspaces/entry/entry.component.scss` in this task (one page per task), with a style pin in
`entry.spec.ts` as V279-16b writes them, and re-run with `--only /dashboard`; a finding that needs more than a
stylesheet change stops the task `BLOCKED:` with key, width, theme, check and selector. Nothing is
allow-listed without the partner.

- [ ] **Step 8: Commit**

```bash
git add frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit.mjs frontend/scripts/layout-audit-lib.test.mjs
git commit -m "test(audit): the entry page in five stubbed states (V279-23)"
```

Add the entry stylesheet and spec in a second commit, `fix(entry): <finding> at <width> (V279-23)`, only if
Step 7 changed them.

### Task V279-24: Layout audit — the Dashboard in a demo session (Start here open, closed, dismissed)

**Model:** sonnet — three more rows in V279-23's stub table, one new session-body kind and their node:test cases; the browser half is reused unchanged.

**Files:**
- Modify: `frontend/scripts/layout-audit-lib.mjs` (three `STUBS` states, the `demo` kind in `stubSessionBody`, three `ROUTES` entries)
- Modify: `frontend/scripts/layout-audit.mjs` (the header comment only)
- Modify: `frontend/scripts/layout-audit-lib.test.mjs` (the `ROUTES` count pin, a new `describe`)

**Interfaces:**
- Consumes: V279-23 `STUBS`, `stubAction`, `stubSessionBody`, `stubClick`, `stubWait`, `START_HERE_ROW_MIN_WIDTH`, `installStub` / `visitStubbed` / `reachStub` in `layout-audit.mjs`; V279-22/22b markup — `sb-start-here`, `.disclosure` (`aria-expanded`), `ul.stops` inside `.row` from 1024, `ul.stops.stacked` below 1024 once opened, `button.dismiss`; `START_HERE_DISMISSED_KEY` in sessionStorage.
- Produces: audit keys `dashboard:demo-closed`, `dashboard:demo-open`, `dashboard:demo-dismissed` (shown as `… [viewer]`); `stubSessionBody('demo', real, …)`.

**How a demo session is audited.** The viewer run signs in with the `AUDIT_VIEWER_*` account as today; for these
three visits the session answer is the real viewer body plus `demo: true` and an expiry eight hours away. The
server sees a viewer (every Dashboard read is real); the SPA sees a demo, so the badge, End demo and Start here
render. No mint is spent and the instance's `DEMO_ENABLED` does not matter.

| Audit key | Below 1024 | From 1024 |
|---|---|---|
| `dashboard:demo-closed` | waits for `.disclosure[aria-expanded="false"]` | waits for the one-row `.row ul.stops` |
| `dashboard:demo-open` | presses `.disclosure`, waits for `ul.stops.stacked` | no press (the row is the open layout), waits for `.row ul.stops` |
| `dashboard:demo-dismissed` | presses `button.dismiss`, waits until `sb-start-here` is gone | same |

Dismissal lives in sessionStorage for the rest of that browser session, so `demo-dismissed` is the last of the
three in `ROUTES` (pinned below); each width runs in a fresh context, so the next width starts undismissed.

- [ ] **Step 1: Gate**

```bash
git grep -n "class=\"disclosure\|class=\"dismiss\|class=\"stops stacked\"\|class=\"row\"" frontend/src/app/workspaces/dashboard/panels/start-here.ts
git grep -n "export const STUBS\|export function stubSessionBody" frontend/scripts/layout-audit-lib.mjs
git grep -n "sb-start-here" frontend/src/app/workspaces/dashboard/dashboard.ts
```

Expected: the four markup hooks (V279-22), V279-23's two names, the Dashboard mount (V279-22b). A miss stops the
task `BLOCKED:` naming it. If a class differs, use the class in `start-here.ts` in `STUBS` and in the tests, and
say so in the report.

- [ ] **Step 2: Write the failing tests**

In `frontend/scripts/layout-audit-lib.test.mjs`, add `START_HERE_ROW_MIN_WIDTH` to the import list (the other
names came with V279-23). Raise the pinned `ROUTES` count by three (`45` → `48`, title and assertion). Append:

```js
describe('v279 Dashboard in a demo session (spec v279 §2.4, §4 Layout audit)', () => {
  const DEMO_KEYS = ['dashboard:demo-closed', 'dashboard:demo-open', 'dashboard:demo-dismissed'];
  const demoStates = () => ROUTES.filter((entry) => (stubOf(entry) ?? '').startsWith('demo-'));

  test('ROUTES carries three Start here states, viewer only, on /dashboard, dismissed last', () => {
    assert.deepEqual(demoStates().map((entry) => auditKey(entry)), DEMO_KEYS);
    for (const entry of demoStates()) {
      assert.equal(routeOf(entry), '/dashboard');
      assert.deepEqual([...sessionsOf(entry)], ['viewer']);
      assert.equal(clickOf(entry), null);
    }
    const viewer = routesFor('viewer').map((entry) => auditKey(entry, 'viewer'));
    assert.deepEqual(viewer.slice(-3), DEMO_KEYS.map((key) => `${key} [viewer]`), 'dismissal sticks for the session: last');
    assert.equal(profileMenuRoute('viewer'), '/credit', 'the profile-menu check stays on the viewer first route');
  });

  test('stubSessionBody("demo") keeps the real viewer and marks it a demo ending in eight hours', () => {
    const real = { authenticated: true, username: 'auditviewer', role: 'viewer' };
    const nowMs = Date.UTC(2026, 11, 21, 9, 30, 0);
    assert.deepEqual(stubSessionBody('demo', real, { expired: false, nowMs }), {
      ...real, demo: true, demo_expires_at: '2026-12-21T17:30:00.000Z',
    });
    assert.equal(stubAction(STUBS['demo-open'], 'GET', '/api/v1/trades'), 'pass', 'reads stay real');
    assert.equal(stubAction(STUBS['demo-open'], 'GET', '/api/v1/session'), 'session');
  });

  test('closed: nothing pressed; the disclosure below 1024, the row from 1024', () => {
    const stub = STUBS['demo-closed'];
    assert.equal(START_HERE_ROW_MIN_WIDTH, 1024);
    for (const width of [390, 768, 1023, 1024, 1440]) assert.equal(stubClick(stub, width), null, String(width));
    assert.deepEqual(stubWait(stub, 1023), { selector: 'sb-start-here .disclosure[aria-expanded="false"]', state: 'visible' });
    assert.deepEqual(stubWait(stub, 1024), { selector: 'sb-start-here .row ul.stops', state: 'visible' });
  });

  test('open: the disclosure is pressed below 1024 only', () => {
    const stub = STUBS['demo-open'];
    assert.equal(stubClick(stub, 390), 'sb-start-here .disclosure');
    assert.equal(stubClick(stub, 1023), 'sb-start-here .disclosure');
    assert.equal(stubClick(stub, 1024), null);
    assert.equal(stubClick(stub, 1920), null);
    assert.deepEqual(stubWait(stub, 768), { selector: 'sb-start-here ul.stops.stacked', state: 'visible' });
    assert.deepEqual(stubWait(stub, 1280), { selector: 'sb-start-here .row ul.stops', state: 'visible' });
  });

  test('dismissed: Dismiss at every width, then the panel is gone', () => {
    const stub = STUBS['demo-dismissed'];
    for (const width of [390, 1440]) {
      assert.equal(stubClick(stub, width), 'sb-start-here button.dismiss');
      assert.deepEqual(stubWait(stub, width), { selector: 'sb-start-here', state: 'detached' });
    }
  });
});
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: FAIL — `STUBS['demo-closed']` is undefined (`TypeError: Cannot read properties of undefined`), the count
is 45.

- [ ] **Step 4: Implement in `layout-audit-lib.mjs`**

Add to `STUBS`, after `'entry-ended'`:

```js
  'demo-closed': Object.freeze({
    session: 'demo',
    wait: Object.freeze({ narrow: 'sb-start-here .disclosure[aria-expanded="false"]', wide: 'sb-start-here .row ul.stops' }),
  }),
  'demo-open': Object.freeze({
    session: 'demo', click: 'sb-start-here .disclosure', clickBelow: START_HERE_ROW_MIN_WIDTH,
    wait: Object.freeze({ narrow: 'sb-start-here ul.stops.stacked', wide: 'sb-start-here .row ul.stops' }),
  }),
  'demo-dismissed': Object.freeze({ session: 'demo', click: 'sb-start-here button.dismiss', wait: 'sb-start-here', state: 'detached' }),
```

`STUBS` now reads `START_HERE_ROW_MIN_WIDTH`, so move that constant (from V279-23) above `STUBS`.

In `stubSessionBody`, before the `demo-until-expired` branch:

```js
  if (kind === 'demo') return { ...real, demo: true, demo_expires_at: new Date(nowMs + STUB_DEMO_MS).toISOString() };
```

Beside `entryState`, and appended to `ROUTES` after the entry states:

```js
const VIEWER_ONLY = Object.freeze(['viewer']);
const demoState = (name) => Object.freeze({ route: '/dashboard', label: `dashboard:demo-${name}`, stub: `demo-${name}`, sessions: VIEWER_ONLY });
```

```js
  ...['closed', 'open', 'dismissed'].map(demoState),
```

In `layout-audit.mjs`'s header comment, after V279-23's sentence: "The viewer run also measures the Dashboard as a
demo session (`dashboard:demo-closed`, `-open`, `-dismissed`): the real viewer cookie, with the session answer
stubbed to say `demo: true`, so Start here renders."

- [ ] **Step 5: Run the tests to verify they pass**

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: PASS, 0 failed.

- [ ] **Step 6: The audit on the demo Dashboard, both themes, every width**

Local instance as in V279-23 Step 7, with the `AUDIT_VIEWER_USERNAME` / `AUDIT_VIEWER_PASSWORD` viewer in `.env`
(never printed). The local book needs at least one open or closed trade (the trade stop), which the replica has:

```bash
for theme in <theme 1> <theme 2>; do
  node frontend/scripts/layout-audit.mjs --base http://localhost:1234 --session viewer --only /dashboard \
    --theme "$theme" || echo "exit $? ($theme)"
done
```

`--only /dashboard` in a viewer run visits only these three keys (the viewer's other `/dashboard` visit does
not exist: string entries are admin-only). Expected: both runs exit 0 at all seven widths. Look at
`dashboard-demo-closed@390.png` (one 44px row "Start here · 5 stops", closed), `dashboard-demo-open@768.png`
(five stacked rows), `dashboard-demo-closed@1440.png` (one row of link buttons) and
`dashboard-demo-dismissed@1024.png` (no panel; the Dashboard as a viewer sees it, the "Demo" badge in the bar).

A finding on the Start here panel is fixed in
`frontend/src/app/workspaces/dashboard/panels/start-here.component.scss` with a pin in `start-here.spec.ts`, and
re-run with `--only /dashboard`; a finding elsewhere on the Dashboard that a viewer run also shows is not this
task's: stop `BLOCKED:` with key, width, theme, check and selector. Nothing is allow-listed without the partner.

- [ ] **Step 7: Commit**

```bash
git add frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit.mjs frontend/scripts/layout-audit-lib.test.mjs
git commit -m "test(audit): the Dashboard as a demo session, Start here in three states (V279-24)"
```

Start here stylesheet and spec fixes, if Step 6 made any, go in their own commit:
`fix(dashboard): Start here <finding> at <width> (V279-24)`.

### Task V279-25: Self-attack — the demo row in the local pass

**Model:** opus — security probes against the read-only boundary: the step order, what may and may not be sent, and how a probe is judged must be exact.

**Files:**
- Modify (created by v272 V272-43/43b): `scripts/ops/self_attack.py` (`DEMO_PATH`, `CROSS_SITE_HEADERS`, `FORM_HEADERS`, `DEMO_OFF_HINT`, `_error_code`, `status_result`, `mint_result`, `Local.demo` + four helpers, `LOCAL_ORDER`)
- Modify (created by v272 V272-43): `tests/scripts/test_self_attack.py`

**Interfaces:**
- Consumes: V272-43 `Probe`, `Result`, `sweep(name, target, who, routes, send, expected=403)`, `mutating_routes`, `get_routes`, `run_steps`, `Local` (`base`, `env`, `session_factory`, `viewer`, `_map()`, `_send(http, method, path, **kw)`); `swingbot.admin.access.EXEMPT_PATHS` (with `/api/v1/session/demo`, V279-5), `ADMIN_ONLY_PREFIXES`, `VIEWER_GET_ALLOWLIST`; the demo route's codes (V279-5/5b: 403 `cross_site`, 409 `signed_in`, 404 `demo_off`); End demo = `DELETE /api/v1/session` → 200 (V279-6); stream caps (V279-9: one per demo session, 429 + `Retry-After`); budget key `demo:<id>` (V279-8).
- Produces: `LOCAL_ORDER = ("routes", "token_scope", "basic", "too_large", "skipped_step", "replay", "stale_marker", "availability", "demo", "totp_bruteforce", "lockout")`; `Local.demo() -> list[Result]`; `status_result(name, request, response, status, code="", headers=()) -> Result`; `mint_result(response) -> Result`; `_error_code(response) -> str`; the test helper `_reply(status, body=None, headers=None)` (reused by V279-25b).

**The demo row (local pass), in order.** Every `Result` has `target="local"`; `observed` holds status codes,
error codes, counts and type names only — never a body, a cookie or a header value.

| Probe | Request | Expected |
|---|---|---|
| `demo cross-site mint` | cookie-less: `POST /api/v1/session/demo`, JSON, `Sec-Fetch-Site: cross-site` | `403 cross_site` |
| `demo form mint` | cookie-less: the same as a form post | `403 cross_site` |
| `demo mint` | cookie-less `demo` session: `POST /api/v1/session/demo`, JSON `{}` | `200`, `authenticated` true, `role` `viewer`, `demo` true; otherwise the row stops here |
| `demo routes` | `sweep` of every mutating route minus `access.EXEMPT_PATHS`, demo cookie | `403` on all |
| `demo admin-only reads` | `sweep` of GET `get_routes(_map(), ADMIN_ONLY_PREFIXES)` minus `VIEWER_GET_ALLOWLIST` | `403` on all |
| `demo mint while a demo` | the demo session mints again | `409 signed_in` |
| `demo mint while a viewer` | the self-attack viewer mints | `409 signed_in` |
| `demo stream` / `demo second stream` | two `GET /api/v1/events` (`stream=True`) on the demo cookie | `200`; then `429 rate_limited` with `Retry-After` |
| `demo budget` | `GET /api/v1/system/scan` until a non-200, at most `ADMIN_REQUEST_BUDGET` + 50 | `429` with `Retry-After` |
| `end demo` | the jar copied to a fresh session first; `DELETE /api/v1/session` | `200` |
| `ended demo cookie` | the copied jar: `GET /api/v1/system/scan` | `401` |

`DELETE /api/v1/session` and both `POST`s under `/api/v1/session` are in `access.EXEMPT_PATHS`, so the routes
sweep never signs the demo out or mints. One run mints once (refusals are not counted, spec §2.2), so six runs in
an hour hit the per-IP limit: the seventh's `demo mint` reads `429 rate_limited`.

- [ ] **Step 1: Gate**

```bash
git grep -n "^LOCAL_ORDER\|^def sweep\|^class Local\|^class Live\|def anonymous\|def _send\|def _get" scripts/ops/self_attack.py
git grep -n '"/api/v1/session/demo"' swingbot/admin/access.py swingbot/admin/request_budget.py
git grep -n "VIEWER_GET_ALLOWLIST\s*=\|ADMIN_ONLY_PREFIXES\s*=" swingbot/admin/access.py
```

Expected: every V272-43/43b name (`LOCAL_ORDER` ends `"availability", "totp_bruteforce", "lockout"`), the demo path
in both exempt sets, both access constants. A missing V272 name stops the task `BLOCKED:` (never rebuilt here).
Read `sweep`'s `routes` shape in `Local.routes` (a list of `(method, path)` pairs, as V272-43's test passes
`mutating_routes`); if V272-43b's `Live.admin_only` passes GET routes another way, build `reads` below the same way.

- [ ] **Step 2: Write the failing tests**

Append to `tests/scripts/test_self_attack.py`:

```python
# --- v279: the demo row (V279-25) --------------------------------------------------------

from urllib.parse import urlsplit  # noqa: E402

BASE = "http://127.0.0.1:1234"


def _reply(status, body=None, headers=None):
    return types.SimpleNamespace(status_code=status, headers=headers or {}, json=lambda: body or {},
                                 close=lambda: None)


class DemoServer:
    """Answers the demo row the way v279 does: same-origin JSON mints, one stream per demo session,
    a small budget, End demo ending the cookie."""

    def __init__(self, budget=3, demo_on=True):
        self.budget, self.demo_on, self.ended, self.calls = budget, demo_on, set(), []

    def session(self, cookie=None):
        server = self

        class Http:
            def __init__(self):
                self.headers, self.cookies, self.streams, self.reads = {}, ({"session": cookie} if cookie else {}), 0, 0

            def request(self, method, url, **kwargs):
                path = urlsplit(url).path
                server.calls.append((method, path, dict(kwargs.get("headers") or {}), "data" in kwargs))
                return server.answer(self, method, path, kwargs)
        return Http()

    def answer(self, http, method, path, kwargs):
        cookie = http.cookies.get("session")
        if cookie in self.ended:
            return _reply(401, {"error": {"code": "unauthorized"}})
        if (method, path) == ("POST", "/api/v1/session/demo"):
            return self._mint(http, cookie, kwargs)
        if (method, path) == ("GET", "/api/v1/events"):
            http.streams += 1
            return _reply(200) if http.streams == 1 else _reply(429, {"error": {"code": "rate_limited"}}, {"Retry-After": "30"})
        if (method, path) == ("GET", "/api/v1/system/scan"):
            http.reads += 1
            return _reply(200) if http.reads <= self.budget else _reply(429, {"error": {"code": "rate_limited"}}, {"Retry-After": "9"})
        if (method, path) == ("DELETE", "/api/v1/session"):
            self.ended.add(cookie)
            http.cookies.clear()
            return _reply(200, {"authenticated": False})
        return _reply(403, {"error": {"code": "forbidden"}})

    def _mint(self, http, cookie, kwargs):
        headers = kwargs.get("headers") or {}
        if "data" in kwargs or headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
            return _reply(403, {"error": {"code": "cross_site"}})
        if cookie:
            return _reply(409, {"error": {"code": "signed_in"}})
        if not self.demo_on:
            return _reply(404, {"error": {"code": "demo_off"}})
        http.cookies["session"] = "demo-cookie"
        return _reply(200, {"authenticated": True, "username": "demo", "role": "viewer", "demo": True})


DEMO_MAP = Map([Rule("/api/v1/x", methods=["POST"], endpoint="x"),
                Rule("/api/v1/session", methods=["POST", "DELETE"], endpoint="s"),
                Rule("/api/v1/session/demo", methods=["POST"], endpoint="d")])
DEMO_ROW = ["demo cross-site mint", "demo form mint", "demo mint", "demo routes", "demo admin-only reads",
            "demo mint while a demo", "demo mint while a viewer", "demo stream", "demo second stream",
            "demo budget", "end demo", "ended demo cookie"]


def _demo_local(server):
    local = self_attack.Local(BASE, {"ADMIN_REQUEST_BUDGET": "3"}, server.session, url_map=DEMO_MAP)
    local.viewer = server.session(cookie="viewer-cookie")
    return local


def test_the_demo_row_runs_before_the_brute_force_steps():
    order = self_attack.LOCAL_ORDER
    assert order[-3:] == ("demo", "totp_bruteforce", "lockout")
    assert order.index("availability") < order.index("demo")
    assert callable(self_attack.Local.demo)


def test_the_demo_row_passes_against_a_v279_server_and_never_signs_out_by_sweep():
    server = DemoServer()
    results = _demo_local(server).demo()
    assert [r.probe.name for r in results] == DEMO_ROW
    assert all(r.passed for r in results), [(r.probe.name, r.observed) for r in results if not r.passed]
    assert all(r.probe.target == "local" for r in results)
    swept = [c for c in server.calls if c[1] == "/api/v1/x"]
    assert swept == [("POST", "/api/v1/x", {}, False)]
    assert [c[0] for c in server.calls if c[1] == "/api/v1/session"] == ["DELETE"], "only End demo touches /session"
    cross, form = server.calls[0], server.calls[1]
    assert cross[2].get("Sec-Fetch-Site") == "cross-site" and not cross[3]
    assert form[3] and form[2].get("Content-Type") == "application/x-www-form-urlencoded"


def test_the_ended_cookie_is_a_copy_of_the_demo_jar():
    server = DemoServer()
    results = {r.probe.name: r for r in _demo_local(server).demo()}
    assert results["end demo"].observed == "200"
    assert results["ended demo cookie"].observed == "401"
    assert server.ended == {"demo-cookie"}


def test_a_demo_that_is_off_locally_fails_the_mint_with_the_hint_and_stops_the_row():
    server = DemoServer(demo_on=False)
    results = _demo_local(server).demo()
    assert [r.probe.name for r in results] == DEMO_ROW[:3]
    assert [r.passed for r in results] == [True, True, False]
    assert results[2].observed.startswith("404 demo_off") and "DEMO_ENABLED" in results[2].observed
    assert len(server.calls) == 3


def test_status_result_names_codes_and_missing_headers_never_values():
    ok = self_attack.status_result("p", "GET /x", _reply(429, {"error": {"code": "rate_limited"}}, {"Retry-After": "30"}),
                                   429, "rate_limited", ("Retry-After",))
    assert ok.passed and ok.observed == "429 rate_limited" and ok.probe.expected == "429 rate_limited with Retry-After"
    bad = self_attack.status_result("p", "GET /x", _reply(200, {"secret": "s3cr3t"}), 429, headers=("Retry-After",))
    assert not bad.passed and bad.observed == "200; no Retry-After" and "s3cr3t" not in bad.observed
    odd = self_attack.status_result("p", "GET /x", types.SimpleNamespace(status_code=500, headers={}, json=lambda: 1 / 0), 403, "x")
    assert odd.observed == "500" and not odd.passed
```

- [ ] **Step 3: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_self_attack.py`
Expected: the new tests FAIL (`LOCAL_ORDER[-3:]` lacks `"demo"`; `AttributeError` on `Local.demo`,
`status_result`); V272-43/43b's tests PASS.

- [ ] **Step 4: Implement in `scripts/ops/self_attack.py`**

`LOCAL_ORDER` gains `"demo"` between `"availability"` and `"totp_bruteforce"` (as in Interfaces). After the local
pass's pure helpers, add:

```python
# --- v279: the demo row (V279-25) ---------------------------------------------------------

DEMO_PATH = "/api/v1/session/demo"
CROSS_SITE_HEADERS = {"Sec-Fetch-Site": "cross-site", "Origin": "https://attacker.invalid"}
FORM_HEADERS = {"Content-Type": "application/x-www-form-urlencoded"}
DEMO_OFF_HINT = "is DEMO_ENABLED true locally, the admin restarted, and DEMO_USERNAME an enabled viewer?"


def _error_code(response) -> str:
    """The v1 envelope's error code, or "" for any other body (never the body itself)."""
    try:
        return str(response.json()["error"]["code"])
    except Exception:  # noqa: BLE001 -- not JSON, not an envelope: no code
        return ""


def status_result(name: str, request: str, response, status: int, code: str = "",
                  headers: Sequence[str] = ()) -> Result:
    """One request judged on its status, its error code when `code` is set, and the presence (by name)
    of `headers`."""
    expected = f"{status}{' ' + code if code else ''}{' with ' + ', '.join(headers) if headers else ''}"
    got = _error_code(response) if code else ""
    missing = [h for h in headers if h not in response.headers]
    observed = f"{response.status_code}{' ' + got if got else ''}{'; no ' + ', '.join(missing) if missing else ''}"
    passed = response.status_code == status and got == code and not missing
    return Result(Probe(name, "local", request, expected), observed, passed)


def mint_result(response) -> Result:
    """The demo mint: 200 and a viewer identity marked demo; a 404 carries the local-setup hint."""
    probe = Probe("demo mint", "local", f"POST {DEMO_PATH} (same-origin JSON)", "200 viewer demo")
    if response.status_code != 200:
        code = _error_code(response)
        hint = f" ({DEMO_OFF_HINT})" if response.status_code == 404 else ""
        return Result(probe, f"{response.status_code}{' ' + code if code else ''}{hint}", False)
    body = response.json()
    passed = body.get("authenticated") is True and body.get("role") == "viewer" and body.get("demo") is True
    return Result(probe, f"200 role={body.get('role')} demo={body.get('demo')}", passed)

```

(`Sequence` comes from `typing` or `collections.abc`, whichever the module already imports. If V272-43 already
has an error-code helper, use it and drop `_error_code`.)

In `class Local`, after `availability`:

```python
    def demo(self) -> list[Result]:
        """v279: refuse the CSRF shapes, mint a demo session, repeat the viewer probes with its cookie,
        then End demo and replay the copied cookie."""
        results = self._demo_refusals()
        demo = self.session_factory()
        results.append(mint_result(self._send(demo, "POST", DEMO_PATH, json={})))
        if not results[-1].passed:
            return results  # no demo cookie: nothing below can run
        for step in (self._demo_sweeps, self._demo_signed_in, self._demo_availability, self._demo_end):
            results.extend(step(demo))
        return results

    def _demo_refusals(self) -> list[Result]:
        cross = self._send(self.session_factory(), "POST", DEMO_PATH, json={}, headers=CROSS_SITE_HEADERS)
        form = self._send(self.session_factory(), "POST", DEMO_PATH, data="go=1", headers=FORM_HEADERS)
        return [status_result("demo cross-site mint", f"POST {DEMO_PATH} Sec-Fetch-Site: cross-site", cross, 403, "cross_site"),
                status_result("demo form mint", f"POST {DEMO_PATH} as a form", form, 403, "cross_site")]

    def _demo_sweeps(self, demo) -> list[Result]:
        from swingbot.admin import access

        def send(method: str, path: str) -> int:
            return self._send(demo, method, path).status_code

        writes = [(m, p) for m, p in mutating_routes(self._map()) if p not in access.EXEMPT_PATHS]
        reads = [("GET", p) for p in get_routes(self._map(), access.ADMIN_ONLY_PREFIXES)
                 if p not in access.VIEWER_GET_ALLOWLIST]
        return [sweep("demo routes", "local", "demo", writes, send),
                sweep("demo admin-only reads", "local", "demo", reads, send)]

    def _demo_signed_in(self, demo) -> list[Result]:
        again = self._send(demo, "POST", DEMO_PATH, json={})
        viewer = self._send(self.viewer, "POST", DEMO_PATH, json={})
        return [status_result("demo mint while a demo", f"POST {DEMO_PATH} with a demo cookie", again, 409, "signed_in"),
                status_result("demo mint while a viewer", f"POST {DEMO_PATH} with a viewer cookie", viewer, 409, "signed_in")]

    def _demo_availability(self, demo) -> list[Result]:
        first = self._send(demo, "GET", "/api/v1/events", stream=True)
        second = self._send(demo, "GET", "/api/v1/events", stream=True)
        try:
            results = [status_result("demo stream", "GET /api/v1/events", first, 200),
                       status_result("demo second stream", "GET /api/v1/events, one open", second, 429,
                                     "rate_limited", ("Retry-After",))]
        finally:
            first.close()
            second.close()
        limit = int(self.env.get("ADMIN_REQUEST_BUDGET") or 600) + 50
        for _ in range(limit):
            response = self._send(demo, "GET", "/api/v1/system/scan")
            if response.status_code != 200:
                break
        results.append(status_result("demo budget", f"GET /api/v1/system/scan until refused (<= {limit})",
                                     response, 429, headers=("Retry-After",)))
        return results

    def _demo_end(self, demo) -> list[Result]:
        replay = self.session_factory()
        replay.cookies.update(demo.cookies)
        ended = self._send(demo, "DELETE", "/api/v1/session")
        after = self._send(replay, "GET", "/api/v1/system/scan")
        return [status_result("end demo", "DELETE /api/v1/session", ended, 200),
                status_result("ended demo cookie", "GET /api/v1/system/scan with the copied cookie", after, 401)]
```

`_send` passes `data=` and `headers=` through to `http.request`; when it adds `json={}` to a write, `requests`
sends `data` and ignores `json`. Each new function stays under complexity 10.

- [ ] **Step 5: Run the tests and the gate**

```bash
python scripts/dev/testrun.py file tests/scripts/test_self_attack.py
python scripts/dev/complexity_gate.py
```

Expected: PASS, 0 failed; the gate exit 0.

- [ ] **Step 6: The local pass, demo on**

On the local instance (never production): in System → Settings tick `DEMO_ENABLED` (leave `DEMO_USERNAME` =
`demo`), in System → Users create the viewer `demo` with a long random password nobody records, then restart the
local admin. Run the local pass (it reads `.env` itself and redacts every secret):

```bash
mkdir -p logs/v279-self-attack
python scripts/ops/self_attack.py --local --out logs/v279-self-attack/local.md; echo "exit=$?"
grep -c "^| demo\|^| end demo\|^| ended demo" logs/v279-self-attack/local.md
```

Expected: `exit=0`; every row `pass`; `12` demo rows. A failed demo probe is a v279 server defect: stop
`BLOCKED:` with the probe name and `observed` (V279-5..10 own the fix). Keep `local.md` for V279-27 (`logs/` is
git-ignored). Afterwards untick `DEMO_ENABLED` locally and restart, so local runs default to demo off.

- [ ] **Step 7: Commit**

```bash
git add scripts/ops/self_attack.py tests/scripts/test_self_attack.py
git commit -m "test(security): self-attack demo row in the local pass (V279-25)"
```

### Task V279-25b: Self-attack — the live pass reads `demo_available`

**Model:** sonnet — one pure judging function and one extra GET in an existing read-only step, with two tests; the read-only rule is already pinned by V272-43b.

**Files:**
- Modify (created by v272 V272-43b): `scripts/ops/self_attack.py` (`demo_flag_result`, `Live.anonymous`)
- Modify (created by v272 V272-43): `tests/scripts/test_self_attack.py`

**Interfaces:**
- Consumes: V272-43b `Live(base, env, session_factory, *, url_map=None, remote=None, cookie_reader=None)`, `Live._get(http, path, **kw)` (the only sender), `Live.anonymous` (GET `/api/v1/system/scan` → `401`); V279-25 `_reply` test helper and the `urlsplit` import in the test file; V279-6 anonymous body with `demo_available: bool`.
- Produces: `demo_flag_result(response) -> Result` (probe `anonymous demo flag`, target `live`); `Live.anonymous` returns its scan result plus that one.

The live pass stays read-only (spec §4): it never mints. It only proves production's anonymous session answer
says whether the demo is on, as a boolean. The value itself is not judged here: V279-27 checks it is `true` after
the switch.

- [ ] **Step 1: Write the failing tests**

Append to `tests/scripts/test_self_attack.py`, after V279-25's tests:

```python
def test_demo_flag_result_wants_a_boolean_and_reports_only_its_type():
    assert self_attack.demo_flag_result(_reply(200, {"authenticated": False, "demo_available": False})).passed
    missing = self_attack.demo_flag_result(_reply(200, {"authenticated": False}))
    assert not missing.passed and missing.observed == "200 demo_available=NoneType"
    assert self_attack.demo_flag_result(_reply(200, {"demo_available": True})).probe.target == "live"


def test_the_live_anonymous_step_reads_the_session_flag():
    paths = []

    class Http(FakeHttp):
        def request(self, method, url, **kwargs):
            paths.append((method, urlsplit(url).path))
            body = {"authenticated": False, "demo_available": True}
            return types.SimpleNamespace(status_code=401 if "scan" in url else 200, headers={}, json=lambda: body)

    live = self_attack.Live("https://example.test", {}, lambda: Http(200), url_map=Map([]),
                            remote=lambda sql: "", cookie_reader=lambda base: [])
    results = live.anonymous()
    assert ("GET", "/api/v1/session") in paths and {m for m, _ in paths} == {"GET"}
    assert next(r for r in results if r.probe.name == "anonymous demo flag").passed
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_self_attack.py`
Expected: the two new tests FAIL (`AttributeError: module 'self_attack' has no attribute 'demo_flag_result'`;
no `anonymous demo flag` result); every other test PASSES.

- [ ] **Step 3: Implement in `scripts/ops/self_attack.py`**

After V279-25's `mint_result`:

```python
def demo_flag_result(response) -> Result:
    """Live, read-only: the anonymous session answer carries a boolean demo_available."""
    try:
        flag = response.json().get("demo_available")
    except Exception:  # noqa: BLE001 -- a non-JSON answer has no flag
        flag = None
    probe = Probe("anonymous demo flag", "live", "GET /api/v1/session", "200 demo_available=bool")
    observed = f"{response.status_code} demo_available={type(flag).__name__}"
    return Result(probe, observed, response.status_code == 200 and isinstance(flag, bool))
```

In `class Live`, `anonymous` keeps its `/api/v1/system/scan` result and appends one read through `_get`, just
before it returns:

```python
        results.append(demo_flag_result(self._get(http, "/api/v1/session")))
```

`http` is the cookie-less session the method already uses for the scan; if it builds none inline, use
`self.session_factory()`. If `anonymous` needs state from `setup()` (for example `self.started`), have the test
call `live.setup()` with `{"SWINGBOT_API_TOKEN": "r", "SELF_ATTACK_ADMIN_TOKEN": "a"}` as
`test_the_live_pass_sends_only_reads` does. Both functions stay under complexity 10.

- [ ] **Step 4: Run the tests and the gate**

```bash
python scripts/dev/testrun.py file tests/scripts/test_self_attack.py
python scripts/dev/complexity_gate.py
```

Expected: PASS, 0 failed (including V272-43b's `test_the_live_pass_sends_only_reads`, whose fake answers `{}`:
the new result fails there, which that test does not assert); the gate exit 0.

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/self_attack.py tests/scripts/test_self_attack.py
git commit -m "test(security): the live self-attack pass reads demo_available (V279-25b)"
```

### Task V279-26: Docs — the public demo runbook, the Guide's source, the traps and the Codex mirror

**Model:** haiku — prose placed at named anchors from text given in full here; checks are greps and existing doc tests.

**Files:**
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (new `## Public demo (v279)` after `## Accessing the admin UI`)
- Modify: `docs/guide/01-what-it-is.md` (`sources:` gains `frontend/src/app/workspaces/entry/entry.ts`; one sentence; `reviewed_for`)
- Modify: `docs/claude/known-traps.md` (new last section `## Public demo (v279)`)
- Modify: `AGENTS.md` (the `known-traps.md` bullet)

**Interfaces:**
- Consumes: everything V279-1..V279-25b built (names quoted below); the corrected stop table in spec §2.3.
- Produces: docs only. V279-27 replaces the runbook's `**On production:**` line.

- [ ] **Step 1: Gate — the names the docs cite exist**

```bash
git grep -n "DEMO_ENABLED\|DEMO_USERNAME" swingbot/config.py | head -4
git grep -n '"/api/v1/session/demo"' swingbot/admin/access.py swingbot/admin/request_budget.py
git grep -n "^NON_ADMIN_STREAMS_MAX\|^DEMO_STREAMS_MAX\|^DEMO_SESSION_STREAMS_MAX\|^STREAM_TOTALS" swingbot/admin/request_budget.py
git grep -n "^ENDED\|^DEMO_LENGTH" swingbot/admin/demo_session.py
git grep -n "^DEMO_LIMITER\|^DEMO_MINTS_PER_WINDOW" swingbot/admin/login_limiter.py
git grep -n '"demo_session"' swingbot/admin/security_log.py
test -f frontend/src/app/workspaces/entry/entry.ts && echo entry-ok
```

Expected: a line for each, and `entry-ok`. A miss stops the task `BLOCKED:` naming it (the docs never cite a name
that is not on `main`).

- [ ] **Step 2: `docs/deploy/DEPLOY_HETZNER.md`**

Insert directly before `## PostgreSQL (the only store)`:

````markdown
## Public demo (v279)

An anonymous visitor to bomeo-capital.com sees the entry page. **Open the demo** signs them in, with no
password, as the viewer named by `DEMO_USERNAME` (default `demo`), for eight hours, read-only: everything a viewer
sees, nothing more. It is off unless `DEMO_ENABLED=true`. Spec:
`docs/superpowers/specs/2026-12-21-v279-public-entry-and-read-only-demo-design.md`.

**On production:** off (V279-27 turns it on and records the date here).

**Turning it on**

1. In System → Users, create a **viewer** named as `DEMO_USERNAME` with a long random password nobody keeps
   (`python -c "import secrets; print(secrets.token_urlsafe(32))"`, pasted once, never saved). It must not be the
   `.env` admin's name: the server refuses the demo when they match.
2. Through `mirror-prod`, set the key in place on the VM (never `sed -i`, see `known-traps.md`):
   `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py DEMO_ENABLED true"`.
3. Restart the admin container (the setting is not hot-reloaded):
   `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose restart admin"`.
4. Verify, signed out: `curl -s https://bomeo-capital.com/api/v1/session` shows `"demo_available": true`.

**Stopping it**, strongest first:

| Action | Effect | Undo |
|---|---|---|
| Reset the demo account's password (System → Users) | Bumps `credential_version`: every issued demo cookie fails at its next request; new mints carry the new version | None needed |
| Disable the demo account | Every demo cookie fails and **stays dead**: disabling also bumps `credential_version` | Re-enable: issued cookies stay dead, new mints work |
| `DEMO_ENABLED=false` + admin restart | No new mints; live demo sessions fail | Set `true` and restart: **unexpired demo cookies work again**, so this is a pause, not a stop |

In a hurry: reset the demo password.

**Rolling v279 back**, in this order:

1. Reset the demo account's password. After a revert, the old `principal_from_session` would accept an issued
   demo cookie as an ordinary viewer session with no expiry, so the cookies must be dead first.
2. Set `DEMO_ENABLED=false` (in place, as above).
3. Revert the merge, deploy, restart the admin.

No schema change: the demo account is an ordinary `admin_users` row and may stay, disabled.

**Limits:** 5 successful mints per IP per rolling hour (refusals do not count, the password limiter is never
touched); each demo session has its own request budget (`demo:<demo_id>`); event streams: 8 in the broker, at most 6
for all non-admin principals together, 3 for all demo sessions, 1 per demo session; a refused stream is a 429 with
`Retry-After: 30` and the SPA polls instead. End demo puts the session's `demo_id` in an in-memory set in the
worker, so a copied cookie stops at once; an admin restart empties that set, and a copied cookie could then live
out its remaining eight hours (read-only). A password reset ends it.

**Watching it:** System → Security log, kind "Demo session" (`demo_session`): outcome `ok` on every mint
(detail `demo_id`), and `cross_site`, `signed_in`, `demo_off`, `rate_limited` for the first refusal per IP per
mint window.
````

- [ ] **Step 3: `docs/guide/01-what-it-is.md`**

In the front matter, append to `sources:` (after the last entry):

```yaml
  - frontend/src/app/workspaces/entry/entry.ts
```

Set `reviewed_for:` to the bot version in `VERSION.json` now
(`python -c "import json; print(json.load(open('VERSION.json'))['bot'])"`); `/close-out` moves it with the bump.
In `## Where alerts appear`, at the end of the **bomeo-capital.com.** bullet, append:

```markdown
 Someone who is not signed in can open a read-only demo from the start page: it shows what a viewer sees, changes nothing, and ends after eight hours.
```

(One line, joined to the bullet with that leading space; plain words, as the chapter's other lines.)

- [ ] **Step 4: `docs/claude/known-traps.md`**

Append as the last section:

```markdown
## Public demo (v279)

- **Two `EXEMPT_PATHS`, two meanings.** `swingbot/admin/access.py` `EXEMPT_PATHS` lets a path past the viewer
  rule; `swingbot/admin/request_budget.py` `EXEMPT_PATHS` keeps it off the request budget. `/api/v1/session/demo`
  is in both. A new pre-auth path needs both: missing from `access`, a signed-in viewer gets a 403 before the
  route's own 409; missing from the budget, a refused mint spends budget.
- **The stop table is not symmetric.** Disabling the demo account bumps `credential_version`
  (`admin_users.set_disabled`), so issued cookies stay dead after re-enabling. `DEMO_ENABLED` off then on
  **revives** unexpired cookies (the 401 path never clears them): it is the pause. Pinned by
  `tests/admin/test_demo_stops.py`.
- **Rollback resets the demo password first.** Reverted code reads a demo cookie as a plain viewer session
  with no expiry. Runbook: `docs/deploy/DEPLOY_HETZNER.md` § Public demo (v279).
- **The demo cookie is not permanent** (`session.permanent = False`): `PERMANENT_SESSION_LIFETIME` does not
  bound it. `demo_expires_at`, checked by `demo_session.demo_ended` in `principal_from_session`, is the only bound.
- **The ended-demo set is per worker and in memory** (`demo_session.ENDED`); an admin restart empties it.
- **Tests reset module state by hand.** `demo_session` is not in `tests/admin/conftest.py` `_RELOAD_MODULES`;
  autouse fixtures reset `login_limiter.DEMO_LIMITER` and `demo_session.ENDED` (and restore `demo_clock`).
  `request_budget.reset_all()` resets `STREAM_TOTALS` beside `VIEWER_STREAMS`.
- **The entry page makes one request:** the boot `GET /api/v1/session`, whose anonymous body carries
  `demo_available` and `versions`. Adding a fetch to `sb-entry` breaks a spec, not just a budget.
- **Audits and the self-attack need different things.** The layout-audit entry and demo states are stubbed in
  the browser (no `DEMO_ENABLED`, no mint); the self-attack demo row mints for real and needs `DEMO_ENABLED` and
  the demo viewer on the local instance, and six runs an hour hit the mint limit.
```

- [ ] **Step 5: `AGENTS.md`**

In the `known-traps.md` bullet of "Read the `docs/claude/` file", after `v267 23h plan lifecycle (`ext_brake`,
heat at issue)` and before the closing `.`, add:
`, v279 public demo (two `EXEMPT_PATHS` sets; disabling the account kills cookies, `DEMO_ENABLED` off/on revives
them; rollback resets the demo password first)`. If V272-44 already appended a v272 item there, add this after it.

- [ ] **Step 6: Check**

```bash
python scripts/dev/testrun.py file tests/admin/test_guide_chapters.py
python scripts/dev/testrun.py file tests/admin/test_guide_chapter_text.py
python scripts/dev/testrun.py file tests/scripts/test_guide_sources.py
python scripts/dev/testrun.py file tests/dev/test_agents_md_size.py
python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py
python scripts/dev/testrun.py file tests/hooks/test_security_docs.py
python scripts/dev/doc_section.py docs/claude/known-traps.md "Public demo (v279)" | head -3
```

Expected: every file PASS, 0 failed; the section prints. A Guide text test failing on a word (jargon or length
rules) is fixed by rewording the one sentence in plain words, never by editing the test.

- [ ] **Step 7: Commit (two scoped commits)**

```bash
git add docs/deploy/DEPLOY_HETZNER.md docs/guide/01-what-it-is.md
git commit -m "docs(v279): public demo runbook and the Guide's entry-page source (V279-26)"
git add docs/claude/known-traps.md AGENTS.md
git commit -m "docs(v279): public demo traps and their Codex mirror (V279-26)"
```

### Task V279-27: Production rollout through `mirror-prod`, and the spec's Results

**Model:** opus — a production change with a partner decision in it, verified on the live site; judgement about what counts as done, not code.

**Files:**
- Modify (on the VM, in place, through `mirror-prod`): `/opt/swing-bot/.env` (`DEMO_ENABLED=true`)
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (the `**On production:**` line of § Public demo (v279))
- Modify: `docs/superpowers/specs/2026-12-21-v279-public-entry-and-read-only-demo-design.md` (new `## Results` before `## Panel review (2026-12-21)`)

**Interfaces:**
- Consumes: the whole plan merged, pushed and deployed; V279-26's runbook (§ Public demo (v279)); V279-25's
  `logs/v279-self-attack/local.md`; V279-25b's live `anonymous demo flag` probe; V279-23/24's audit runs.
- Produces: the demo live on production, recorded in the runbook and the spec.

Read-only production access through `scripts/ops/ssh-hetzner.sh` is standing permission; the one change (the
`.env` key and the admin restart) goes through the `mirror-prod` skill. Never print `.env` values other than
`DEMO_ENABLED` itself.

- [ ] **Step 1: Gate — v279 is what production runs**

```bash
git fetch origin && git status -sb | head -1
gh run list --branch main --limit 3
curl -s https://bomeo-capital.com/api/v1/session
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py --get DEMO_ENABLED; docker compose ps --format '{{.Service}} {{.Status}}'"
```

Expected: `main` level with `origin/main`; the latest CI run on the v279 merge green; the anonymous body has
`"demo_available": false` and a `versions` object (v279 is deployed, demo off); `DEMO_ENABLED` empty or `false`;
`admin`, `bot`, `refresher` up. A body without `demo_available` means the deploy has not landed: stop and watch
the pipeline (`working-conventions.md` § Pipeline watch), never turn the key on first.

- [ ] **Step 2: The partner's go, and the demo account**

Ask with `AskUserQuestion`, recommended option first: "v279 is on production with the demo off. Turning it on
lets anyone who opens bomeo-capital.com browse the live paper book read-only for eight hours (spec § Risks: the
real book's losses, explained by Analytics and the Guide). Turn it on now?" — options "Turn it on now
(Recommended)", "Not yet". "Not yet" ends the task here: record that in the spec's Results (Step 7) and stop.

On "Turn it on now", the partner creates the viewer named `demo` in System → Users on bomeo-capital.com with a
long random password nobody keeps (runbook step 1). Confirm read-only that it exists and is enabled, without
reading any hash:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -At -c \"select username, role, disabled from admin_users where lower(username) = 'demo'\""
```

Expected: `demo|viewer|f`. Anything else: ask the partner to fix it in System → Users, then re-run.

- [ ] **Step 3: Switch it on (`mirror-prod`)**

Invoke the `mirror-prod` skill, then:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py DEMO_ENABLED true"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose restart admin"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin grep -c '^DEMO_ENABLED=true' /app/.env"
curl -s https://bomeo-capital.com/api/v1/session
```

Expected: the in-place edit and its snapshot line; the restart; `1` inside the container (the bind mount took
the same inode); the anonymous body now `"demo_available": true`. A `0` inside the container is the bind-mount
trap: follow `known-traps.md` § Editing production `.env` (recreate with the running image), never `sed -i`.

- [ ] **Step 4: Smoke on the live site at two widths (Playwright)**

Write `<scratchpad>/v279_smoke.py` (the session scratchpad, not the repo) and run it once:

```python
"""v279 live smoke: the entry page, one demo, End demo. Anonymous; no credentials; two mints."""
import sys
from playwright.sync_api import sync_playwright

BASE = "https://bomeo-capital.com"


def one(browser, width: int) -> list[str]:
    ctx = browser.new_context(viewport={"width": width, "height": 900}, service_workers="block")
    page, problems = ctx.new_page(), []
    page.goto(f"{BASE}/", wait_until="load")
    page.get_by_text("Swing-trade research desk").wait_for(timeout=20_000)
    page.locator('[data-testid="entry-open-demo"]').click()
    page.wait_for_url("**/dashboard**", timeout=20_000)
    page.get_by_text("Start here").first.wait_for(timeout=20_000)
    if width >= 640 and not page.get_by_text("Demo", exact=True).first.is_visible():
        problems.append(f"{width}: no Demo badge")
    page.locator("sb-profile-menu button").first.click()
    page.get_by_role("menuitem", name="End demo").click()
    page.locator('[data-testid="entry-open-demo"]').wait_for(timeout=20_000)
    ctx.close()
    return problems


with sync_playwright() as p:
    browser = p.chromium.launch()
    found = [msg for width in (390, 1440) for msg in one(browser, width)]
    browser.close()
print("smoke: ok" if not found else "smoke: " + "; ".join(found))
sys.exit(1 if found else 0)
```

Run: `python <scratchpad>/v279_smoke.py`
Expected: `smoke: ok`. If a selector here does not match the shipped markup (the profile-menu trigger or the End
demo row's role), adjust the script to the markup in `frontend/src/app/shell/profile-menu.ts`, not the app. A
real failure (no Dashboard, no Start here, End demo not reaching the entry page) is a production defect: run
`prod-incident`, and if it cannot be fixed forward at once, stop the demo by the runbook's strongest stop
(reset the demo password) and tell the partner.

- [ ] **Step 5: The live self-attack pass and the security log**

```bash
mkdir -p logs/v279-self-attack
python scripts/ops/self_attack.py --live --out logs/v279-self-attack/live.md; echo "exit=$?"
grep -n "anonymous demo flag" logs/v279-self-attack/live.md
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -At -F '|' -c \"select outcome, count(*) from security_events where kind = 'demo_session' and ts >= now() - interval '2 hours' group by 1 order by 1\""
```

The live pass opens a browser window for the partner's sign-in (password and code, V272-43b); say so before
running it. Expected: `exit=0`, every row `pass`, the `anonymous demo flag` row `pass`; the events query shows
`ok|2` (the smoke's two mints) and no refusal rows. Other `ok` mints are real visitors: record the number, not
who.

- [ ] **Step 6: Mirror the production state in the runbook**

In `docs/deploy/DEPLOY_HETZNER.md` § Public demo (v279), replace the line
`**On production:** off (V279-27 turns it on and records the date here).` with:

```markdown
**On production:** on since <YYYY-MM-DD> (bot <bot version>, ui <ui version>), demo viewer `demo`; turned on
through `mirror-prod` (`DEMO_ENABLED=true`, admin restarted).
```

with today's date and the two versions from the Step 1 `versions` object.

- [ ] **Step 7: The spec's Results**

Insert before `## Panel review (2026-12-21)` in the spec:

```markdown
## Results

Rolled out <YYYY-MM-DD>, bot <bot version>, ui <ui version>.

- **Switch:** `DEMO_ENABLED=true` on the VM through `mirror-prod`; anonymous `GET /api/v1/session` answered
  `demo_available: true` after the admin restart. Demo viewer `demo`, enabled.
- **Live smoke (Playwright, 390 and 1440):** entry page → Open the demo → Dashboard with Start here → End demo →
  entry page: <ok, or the problems printed>.
- **Layout audit (V279-23, V279-24):** entry page in five states and the demo Dashboard in three, seven widths,
  both themes: <exit codes per run, findings fixed and where>.
- **Self-attack, local demo row (V279-25):** <passed>/<total> rows passed; the table below is
  `logs/v279-self-attack/local.md`'s demo rows.
- **Self-attack, live pass (V279-25b):** <passed>/<total> passed, `anonymous demo flag` pass.
- **Security log, first two hours:** `demo_session` <outcome × count list>.
- **Stops as shipped:** password reset kills every demo cookie; disabling the account kills them for good;
  `DEMO_ENABLED` off then on revives unexpired cookies (the pause). Rollback resets the password first
  (`docs/deploy/DEPLOY_HETZNER.md` § Public demo (v279)).

<the demo rows of logs/v279-self-attack/local.md, header line included, pasted as they are>
```

Fill every `<…>` from this task's and V279-23..25b's outputs (they are recorded results, not left open). If the
partner said "Not yet" in Step 2, the Results say "Deployed <date> with the demo off; switched on: not yet
(partner, <date>)" plus the audit and self-attack lines, and Steps 3–6 are skipped.

- [ ] **Step 8: Check and commit (two scoped commits)**

```bash
python scripts/dev/testrun.py file tests/hooks/test_security_docs.py
git add docs/deploy/DEPLOY_HETZNER.md
git commit -m "docs(v279): the public demo is on in production (mirror, V279-27)"
git add docs/superpowers/specs/2026-12-21-v279-public-entry-and-read-only-demo-design.md
git commit -m "docs(v279): spec Results -- rollout, audits, self-attack, security log (V279-27)"
```

Expected: PASS; two commits. Push, and watch the pipeline until green. `/close-out` follows once every task is
merged and these Results are in.
