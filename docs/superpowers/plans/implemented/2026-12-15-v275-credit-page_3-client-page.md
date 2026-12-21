# v275 — Credit page, part 3: API client, form controls, store and read view

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-15-v274-credit-page-and-guide-nav-design.md](../specs/2026-12-15-v274-credit-page-and-guide-nav-design.md) — B2, B3 (form-control and client halves), B5 (client contract), B6 (rendering rules), "Widths and the layout gate" and "Brief-time corrections" (which wins).
**Index:** [2026-12-15-v275-credit-page_0-index.md](2026-12-15-v275-credit-page_0-index.md) — Global Constraints (exact copy, breakpoints, response shape), Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V275-9..V275-11: the typed client for the four credit endpoints (with
upload progress and a field-aware `ApiError`), an inline error plus a
textarea in the shared form controls, and the `CreditStore` with the page's
link and error helpers. The `CreditPage` read view (V275-11b, V275-11c) is in
[`_3b-page-view.md`](2026-12-15-v275-credit-page_3b-page-view.md), split out for
the 20 KB task and 1500-line file caps.

**Shared facts for this part (read once).**

- Frontend tests are vitest through Angular's builder. Narrow run, from `frontend/`:
  `npx ng test --watch=false --include <spec path relative to frontend/>`. Never the whole suite.
- **Components never inject `ApiClient` or `HttpClient`**; stores call `ApiClient`, components read stores.
- The credit constants live in `frontend/src/app/api/models.ts` (it already holds `TRADE_SORTABLE`), so
  every later task imports them from `../api/models` / `../../api/models`.
- Source-scanning gates that read the new files: `workspaces/workspace-consistency.spec.ts` (no `<h1>`,
  `sb-panel` not `class="panel"`, an `sb-async` page binds `[stale]=`; `PAGE_ROUTES` requires `<sb-page>`,
  `import { Page } from '../../ui/page'`, `Page` in `imports`, exactly one `[page-primary]`),
  `ui/async-coverage.spec.ts` (every `<sb-async>` passes `emptyReason` and `shape`, no
  `class="skeleton|loading|error-panel"`), `ui/primitives.spec.ts` (every `<button>` outside `ui/` is
  `sb-button`; no raw `<input>`/`<select>` outside `ui/`; no `.pos/.neg/.muted/.head/.note/.chips/.row-link`
  class definitions; no colour literal), `ui/scss-rules.spec.ts` (breakpoints only through the
  `_breakpoints.scss` mixins, `transition` only through `@include transition(...)`, no inline `styles:`;
  every `styleUrl` is `<base>[.<selector>].component.scss`), `ui/text-styles.spec.ts` (no px font-size).
- `CreditPage` is **not** routed until V275-13; that task adds `'credit/credit.ts'` to `PAGE_ROUTES`. This
  part only makes the page satisfy the per-page rules in advance.

---

# Phase 3 — Client and read view

### Task V275-9: Client: credit models, calls, field-aware errors, upload progress

**Model:** sonnet — typed wrappers over four endpoints plus one new HttpClient mode (upload events); the only contract judgement is the error `field` and the skip-refresh context.

**Files:**
- Modify: `frontend/src/app/api/models.ts` (append the v275 block at the end of the file)
- Modify: `frontend/src/app/api/api-client.ts` (imports; a `/* -- v275: credit */` section directly after the `/* -- guide */` section, before `/* -- reports */`; module function `toUploadEvent` beside `toParams` at the bottom)
- Modify: `frontend/src/app/api/api-error.ts` (`field` as the 4th constructor argument)
- Modify: `frontend/src/app/api/interceptors.ts` (`toApiError` reads `error.field`)
- Test: `frontend/src/app/api/api-client.spec.ts` (new `describe('ApiClient — v275 credit')` at the end)
- Test: `frontend/src/app/api/interceptors.spec.ts` (three cases in the `/* -- errors */` block)

**Interfaces:**
- Consumes: the server contract fixed in the index (Global Constraints "Response shape", "Profile fields and limits", "CV"); part 2's error body `{"error": {"code", "message", "field"}}` where `field` may be `"body"` for a non-object body or `"file"` for the upload.
- Produces (exact; parts 3-5 rely on these names):
  - `models.ts`: `CreditLink`, `CreditCvMeta`, `CreditProfileInput`, `Credit`, `CvUploadEvent` (shapes below); constants `CREDIT_CV_URL = '/api/v1/credit/cv'`, `CREDIT_CV_DOWNLOAD_URL = '/api/v1/credit/cv?download=1'`, `CV_MAX_BYTES = 1992294`.
  - `ApiClient.credit(): Observable<Credit>`; `ApiClient.saveCredit(body: CreditProfileInput): Observable<Credit>`; `ApiClient.uploadCv(file: File): Observable<CvUploadEvent>` — both writes carry `SKIP_ROUTE_REFRESH` (trap T8); the upload sends multipart field `file` with `reportProgress: true, observe: 'events'` and emits only `progress` events then one `done`.
  - `ApiError.field: string | null` — 4th constructor argument, default `null`; `errorInterceptor` fills it from a string `error.field` and leaves it `null` otherwise (non-JSON bodies such as Flask's HTML 413 stay `unavailable` with `field === null`).

- [ ] **Step 1: Write the failing interceptor tests**

In `frontend/src/app/api/interceptors.spec.ts`, inside `describe('http interceptors', …)`, directly after the test `'calls an unreachable server unavailable, with status 0'`, add:

```ts
  it('carries the field a v1 error names, so a form can mark that input (v275)', async () => {
    const error = await fail(
      { error: { code: 'invalid', message: 'URL must start with https://', field: 'links.2.url' } },
      400, 'Bad Request', '/api/v1/credit',
    );

    expect(error.code).toBe('invalid');
    expect(error.field).toBe('links.2.url');
    expect(error.message).toBe('URL must start with https://');
  });

  it('leaves field null when the body names none, or names it with a non-string (v275)', async () => {
    const plain = await fail({ error: { code: 'invalid', message: 'no' } }, 400);
    expect(plain.field).toBeNull();
    const odd = await fail({ error: { code: 'invalid', message: 'no', field: 7 } }, 400);
    expect(odd.field).toBeNull();
    expect(new ApiError('invalid', 400, 'x').field).toBeNull();
  });

  it('keeps an HTML 413 from the body limit unavailable, with no field (v275)', async () => {
    const error = await fail('<html>413 Request Entity Too Large</html>', 413, 'Too Large', '/api/v1/credit/cv');

    expect(error.code).toBe('unavailable');
    expect(error.status).toBe(413);
    expect(error.field).toBeNull();
  });
```

- [ ] **Step 2: Write the failing client tests**

At the top of `frontend/src/app/api/api-client.spec.ts`, widen the imports:

```ts
import { HttpEventType, provideHttpClient, withInterceptors } from '@angular/common/http';
```

```ts
import { ApiClient } from './api-client';
import { SKIP_ROUTE_REFRESH, authInterceptor, errorInterceptor, loadingInterceptor, routeRefreshInterceptor } from './interceptors';
import {
  CREDIT_CV_DOWNLOAD_URL, CREDIT_CV_URL, CV_MAX_BYTES, Credit, CreditCvMeta, CreditProfileInput, CvUploadEvent,
} from './models';
import { RouteRefreshService } from '../routing/route-refresh.service';
```

(`vi` joins the `vitest` import: `import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';`.)

Append at the end of the file:

```ts
describe('ApiClient — v275 credit', () => {
  let api: ApiClient;
  let http: HttpTestingController;
  let refreshes: ReturnType<typeof vi.fn>;

  const PROFILE: CreditProfileInput = {
    name: 'Ada Example', headline: 'Quant developer', location: 'Berlin', bio: 'Line one\nLine two',
    email: 'ada@example.com', phone: '+49 151 1234', links: [{ label: 'GitHub', url: 'https://github.com/ada' }],
  };
  const META: CreditCvMeta = { has_cv: true, uploaded_at: '2026-12-15T10:00:00+00:00', size_bytes: 120000 };
  const CREDIT: Credit = { ...PROFILE, updated_at: '2026-12-15T09:00:00+00:00', cv: META };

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

  it('pins the CV URLs and the client-side file cap to the server contract', () => {
    expect(CREDIT_CV_URL).toBe('/api/v1/credit/cv');
    expect(CREDIT_CV_DOWNLOAD_URL).toBe('/api/v1/credit/cv?download=1');
    expect(CV_MAX_BYTES).toBe(1992294);
    expect(CV_MAX_BYTES).toBe(Math.floor(1.9 * 1024 * 1024));
  });

  it('credit GETs /api/v1/credit with no params and returns the body untouched', () => {
    let got: Credit | undefined;
    api.credit().subscribe((body) => (got = body));
    const req = http.expectOne('/api/v1/credit');
    expect(req.request.method).toBe('GET');
    expect(req.request.params.keys()).toEqual([]);
    req.flush(CREDIT);
    expect(got).toEqual(CREDIT);
  });

  it('saveCredit PUTs the whole profile and never asks for a route refresh (T8)', () => {
    let got: Credit | undefined;
    api.saveCredit(PROFILE).subscribe((body) => (got = body));
    const req = http.expectOne('/api/v1/credit');
    expect(req.request.method).toBe('PUT');
    expect(req.request.body).toEqual(PROFILE);
    expect(req.request.context.get(SKIP_ROUTE_REFRESH)).toBe(true);
    req.flush(CREDIT);
    expect(got).toEqual(CREDIT);
    expect(refreshes).not.toHaveBeenCalled();
  });

  it('uploadCv posts the file as multipart field "file" and reports progress, then the new metadata', () => {
    const events: CvUploadEvent[] = [];
    const file = new File(['%PDF-1.4 body'], 'my cv.pdf', { type: 'application/pdf' });
    api.uploadCv(file).subscribe((event) => events.push(event));

    const req = http.expectOne('/api/v1/credit/cv');
    expect(req.request.method).toBe('POST');
    expect(req.request.reportProgress).toBe(true);
    expect(req.request.context.get(SKIP_ROUTE_REFRESH)).toBe(true);
    expect(req.request.body).toBeInstanceOf(FormData);
    const sent = (req.request.body as FormData).get('file') as File;
    expect(sent).toBeInstanceOf(File);
    expect(sent.name).toBe('my cv.pdf');

    req.event({ type: HttpEventType.UploadProgress, loaded: 50, total: 200 });
    req.event({ type: HttpEventType.UploadProgress, loaded: 200, total: 200 });
    req.flush(META);

    expect(events).toEqual([
      { kind: 'progress', percent: 25 },
      { kind: 'progress', percent: 100 },
      { kind: 'done', cv: META },
    ]);
    expect(refreshes).not.toHaveBeenCalled();
  });

  it('reports 0% while the browser does not know the total yet', () => {
    const events: CvUploadEvent[] = [];
    api.uploadCv(new File(['%PDF-'], 'cv.pdf')).subscribe((event) => events.push(event));
    const req = http.expectOne('/api/v1/credit/cv');
    req.event({ type: HttpEventType.UploadProgress, loaded: 10 });
    req.flush(META);
    expect(events[0]).toEqual({ kind: 'progress', percent: 0 });
    expect(events.at(-1)).toEqual({ kind: 'done', cv: META });
  });

  it('fails an upload with the field the server names', () => {
    let error: unknown;
    api.uploadCv(new File(['nope'], 'cv.pdf')).subscribe({ error: (e) => (error = e) });
    http.expectOne('/api/v1/credit/cv').flush(
      { error: { code: 'invalid', message: 'CV must be a PDF of at most 1.9 MB', field: 'file' } },
      { status: 400, statusText: 'Bad Request' },
    );
    expect(error).toMatchObject({ code: 'invalid', status: 400, field: 'file' });
  });
});
```

- [ ] **Step 3: Run both specs to see them fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/api/interceptors.spec.ts --include src/app/api/api-client.spec.ts`
Expected: FAIL — compile errors (`CREDIT_CV_URL`, `Credit`, `api.credit` not found) and `field` undefined.

- [ ] **Step 4: Add `field` to `ApiError`**

In `frontend/src/app/api/api-error.ts`, replace the constructor with:

```ts
  constructor(
    readonly code: ApiErrorCode | string,
    readonly status: number,
    message: string,
    /** v275: the input a v1 validation error names (`"email"`, `"links.2.url"`,
     *  `"file"`, `"body"`), so a form can mark it inline. Null when the server
     *  named none, and always null for a failure the server did not word. */
    readonly field: string | null = null,
  ) {
    super(message);
    this.name = 'ApiError';
  }
```

- [ ] **Step 5: Read `error.field` in the interceptor**

In `frontend/src/app/api/interceptors.ts`, replace the first lines of `toApiError` up to and including its `if (declared?.code) { … }` block with:

```ts
function toApiError(response: HttpErrorResponse): ApiError {
  const body = response.error as { error?: { code?: string; message?: string; field?: unknown } } | null;
  const declared = body?.error;

  if (declared?.code) {
    // v275: only a string names an input; anything else is not a field the
    // client could mark, so it is dropped rather than coerced.
    const field = typeof declared.field === 'string' ? declared.field : null;
    return new ApiError(declared.code, response.status, declared.message ?? response.message, field);
  }
```

(The rest of the function — the `unavailable` fallback — is unchanged.)

- [ ] **Step 6: Add the models**

Append to the end of `frontend/src/app/api/models.ts`:

```ts

/* -- v275: the Credit page (spec v274 Part B) ------------------------------ */

/** One contact link. The server accepted the URL only as `https://`; the
 *  page re-checks it before binding an href. */
export interface CreditLink {
  label: string;
  url: string;
}

/** What the page knows about the CV without fetching the file. */
export interface CreditCvMeta {
  has_cv: boolean;
  uploaded_at: string | null;
  size_bytes: number | null;
}

/** The profile as the admin edits it: `PUT /api/v1/credit` replaces it whole.
 *  Every text field is optional; an empty one is stored and served as null. */
export interface CreditProfileInput {
  name: string | null;
  headline: string | null;
  location: string | null;
  bio: string | null;
  email: string | null;
  phone: string | null;
  links: CreditLink[];
}

/** `GET` and `PUT /api/v1/credit`. Empty tables answer all-null, `links: []`
 *  and `has_cv: false`: a measured "not filled in", never an error. */
export type Credit = CreditProfileInput & { updated_at: string | null; cv: CreditCvMeta };

/** `ApiClient.uploadCv`'s stream: progress while the body goes up, then the
 *  new metadata once the server has stored the file. */
export type CvUploadEvent =
  | { kind: 'progress'; percent: number }
  | { kind: 'done'; cv: CreditCvMeta };

/** The CV served inline (preview iframe, "Open in new tab"). A URL, not a
 *  request: the browser fetches it, so it never goes through ApiClient. */
export const CREDIT_CV_URL = '/api/v1/credit/cv';
/** The same file as an attachment ("Download CV"). */
export const CREDIT_CV_DOWNLOAD_URL = '/api/v1/credit/cv?download=1';
/** 1.9 MiB, the server's own cap (`credit_rules.CV_MAX_BYTES`), under the admin's
 *  2 MB request-body limit so a borderline file gets the CV message, not a 413. */
export const CV_MAX_BYTES = 1992294;
```

- [ ] **Step 7: Add the client calls**

In `frontend/src/app/api/api-client.ts`:

1. Imports — replace the first three lines with:

```ts
import { HttpClient, HttpContext, HttpEvent, HttpEventType, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable, filter, map, of } from 'rxjs';
```

and add `Credit,`, `CreditCvMeta,`, `CreditProfileInput,` and `CvUploadEvent,` to the `./models` import list (after `ClearResult,` / `CloseScope,` in the order the list already uses — any position compiles; keep one name per line).

2. Directly after `guideChapter(...)` and before `/* -- reports --…`, add:

```ts
  /* -- v275: credit (two public reads, two admin writes) ----------------- */

  /** Public: answers logged out too (`access.PUBLIC_READS`). */
  credit(): Observable<Credit> {
    return this.http.get<Credit>(`${this.base}/credit`);
  }

  /** Replaces the profile whole. Skips the route refresh: the Credit page
   *  must not be re-resolved under an open form (trap T8). */
  saveCredit(body: CreditProfileInput): Observable<Credit> {
    return this.http.put<Credit>(`${this.base}/credit`, body, this.skipRouteRefresh);
  }

  /** Multipart field `file`, with upload progress. The declared type is not
   *  trusted server-side; the client checks type and size before calling. */
  uploadCv(file: File): Observable<CvUploadEvent> {
    const body = new FormData();
    body.append('file', file, file.name);
    return this.http
      .post<CreditCvMeta>(`${this.base}/credit/cv`, body, {
        ...this.skipRouteRefresh,
        reportProgress: true,
        observe: 'events',
      })
      .pipe(
        map(toUploadEvent),
        filter((event): event is CvUploadEvent => event !== null),
      );
  }
```

3. At the bottom of the file, directly above the `toParams` doc comment, add:

```ts
/** One upload event as the page sees it: progress in whole percent (0 while
 *  the browser does not know the total), then the stored file's metadata.
 *  Every other HttpEvent (sent, headers, download progress) is dropped. */
function toUploadEvent(event: HttpEvent<CreditCvMeta>): CvUploadEvent | null {
  if (event.type === HttpEventType.UploadProgress) {
    const percent = event.total ? Math.round((100 * event.loaded) / event.total) : 0;
    return { kind: 'progress', percent };
  }
  if (event.type === HttpEventType.Response && event.body) {
    return { kind: 'done', cv: event.body };
  }
  return null;
}
```

- [ ] **Step 8: Run both specs to see them pass**

Run: `cd frontend && npx ng test --watch=false --include src/app/api/interceptors.spec.ts --include src/app/api/api-client.spec.ts`
Expected: PASS, `0 failed`. Then the type check over the app: `cd frontend && npx tsc -p tsconfig.app.json --noEmit` — Expected: no output.

- [ ] **Step 9: Commit**

```bash
git add frontend/src/app/api/models.ts frontend/src/app/api/api-client.ts frontend/src/app/api/api-client.spec.ts frontend/src/app/api/api-error.ts frontend/src/app/api/interceptors.ts frontend/src/app/api/interceptors.spec.ts
git commit -m "feat(v275): credit client calls, upload progress and field-aware ApiError" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-10: Form controls: inline error with `aria-describedby`, `sb-textarea`

**Model:** sonnet — additive inputs on one shared control plus a sibling control in the same file, under existing CSS gates; no consumer changes.

**Files:**
- Modify: `frontend/src/app/ui/form-controls.ts` (module id counter; `TextInput` gains `error`, `focus()`, a native id; new `TextArea`)
- Modify: `frontend/src/app/ui/form-controls.text-input.component.scss` (`.field-error`)
- Create: `frontend/src/app/ui/form-controls.textarea.component.scss`
- Test: `frontend/src/app/ui/form-controls.spec.ts` (two new `describe` blocks at the end; import line widened)

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces (V275-15's edit form relies on these):
  - `TextInput.error = input<string | null>(null)`; `TextInput.focus(): void` (focuses the native `<input>`).
  - `TextArea`, selector `sb-textarea`: `value = model<string>('')`, `label = input.required<string>()` (always a visible label; not `sb-field`-aware — use it standalone), `name = input<string | null>(null)`, `rows = input(4)`, `maxlength = input<number | null>(null)`, `error = input<string | null>(null)`, `focus(): void`.
  - Both controls: the native element carries a generated id (`sb-text-input-<n>` / `sb-textarea-<n>`); while `error()` is non-null a `<p class="field-error" id="<that id>-error">` follows the `<label>`, and the native element carries `aria-describedby="<that id>-error"` and `aria-invalid="true"`; with `error()` null neither attribute is present and no `.field-error` renders.

Why after the `<label>` and not inside it: the label wraps the native control, so any text inside it joins the control's accessible *name*; the message belongs in its *description*. And `form-controls.spec.ts` pins `sb-text-input`'s `:host` to exactly `min-width: 0;`, so the host's display is not touched — the message is a block `<p>` that only exists while there is an error.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/ui/form-controls.spec.ts`, change the control import to:

```ts
import { Checkbox, Select, TextArea, TextInput } from './form-controls';
```

Append at the end of the file:

```ts
/* v275 (spec v274 B3): the server's per-field error shown inline, tied to
 * its input by aria-describedby; and a multi-line control for the bio. */
describe('v275: inline field errors', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  function mountInput(error: string | null) {
    const f = TestBed.createComponent(TextInput);
    f.componentRef.setInput('label', 'Email');
    f.componentRef.setInput('error', error);
    f.detectChanges();
    const host = f.nativeElement as HTMLElement;
    return { f, host, input: host.querySelector('input')! };
  }

  it('renders no message and no error attributes while there is no error', () => {
    const { host, input } = mountInput(null);
    expect(host.querySelector('.field-error')).toBeNull();
    expect(input.hasAttribute('aria-describedby')).toBe(false);
    expect(input.hasAttribute('aria-invalid')).toBe(false);
  });

  it('ties the message to the input by id, and marks the input invalid', () => {
    const { host, input } = mountInput('Enter an address like name@example.com');
    const message = host.querySelector<HTMLElement>('.field-error')!;
    expect(message.textContent!.trim()).toBe('Enter an address like name@example.com');
    expect(input.id).toMatch(/^sb-text-input-\d+$/);
    expect(message.id).toBe(`${input.id}-error`);
    expect(input.getAttribute('aria-describedby')).toBe(message.id);
    expect(input.getAttribute('aria-invalid')).toBe('true');
  });

  it('keeps the message out of the accessible name: it sits after the label, not in it', () => {
    const { host } = mountInput('Too long');
    expect(host.querySelector('label .field-error')).toBeNull();
    expect(host.querySelector('label + .field-error')).not.toBeNull();
  });

  it('drops the message and both attributes when the error clears', () => {
    const { f, host, input } = mountInput('Too long');
    f.componentRef.setInput('error', null);
    f.detectChanges();
    expect(host.querySelector('.field-error')).toBeNull();
    expect(input.hasAttribute('aria-describedby')).toBe(false);
    expect(input.hasAttribute('aria-invalid')).toBe(false);
  });

  it('gives every control its own id', () => {
    const a = mountInput(null).input.id;
    const b = mountInput(null).input.id;
    expect(a).not.toBe(b);
  });

  it('focus() moves focus to the native input', () => {
    const { f, host, input } = mountInput(null);
    document.body.appendChild(host);
    f.componentInstance.focus();
    expect(document.activeElement).toBe(input);
    host.remove();
  });

  it('draws the message in the loss colour at control size, never the faint grey', () => {
    const css = componentCss('app/ui/form-controls.ts', 'sb-text-input');
    const rule = ruleBody(css, '.field-error');
    expect(rule).toContain('color: var(--neg);');
    expect(rule).toContain('font-size: var(--text-control);');
    expect(rule).toContain('overflow-wrap: anywhere;');
    expect(css).not.toContain('--text-faint');
  });
});

describe('v275: sb-textarea', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] });
  });

  function mountArea(inputs: Record<string, unknown> = {}) {
    const f = TestBed.createComponent(TextArea);
    f.componentRef.setInput('label', 'Bio');
    for (const [key, value] of Object.entries(inputs)) f.componentRef.setInput(key, value);
    f.detectChanges();
    const host = f.nativeElement as HTMLElement;
    return { f, host, area: host.querySelector('textarea')! };
  }

  it('renders a labelled native textarea with four rows by default', () => {
    const { host, area } = mountArea();
    expect(host.querySelector('label .sb-label')!.textContent!.trim()).toBe('Bio');
    expect(host.querySelector('label textarea')).toBe(area);
    expect(area.getAttribute('rows')).toBe('4');
    expect(area.hasAttribute('maxlength')).toBe(false);
    expect(area.id).toMatch(/^sb-textarea-\d+$/);
  });

  it('passes rows, maxlength and name through', () => {
    const { area } = mountArea({ rows: 8, maxlength: 2000, name: 'bio' });
    expect(area.getAttribute('rows')).toBe('8');
    expect(area.getAttribute('maxlength')).toBe('2000');
    expect(area.getAttribute('name')).toBe('bio');
  });

  it('binds its value both ways, keeping line breaks', () => {
    const { f, area } = mountArea({ value: 'one' });
    expect(area.value).toBe('one');
    area.value = 'line one\nline two';
    area.dispatchEvent(new Event('input'));
    expect(f.componentInstance.value()).toBe('line one\nline two');
  });

  it('wires an error exactly like sb-text-input', () => {
    const { f, host, area } = mountArea({ error: 'At most 2000 characters' });
    const message = host.querySelector<HTMLElement>('label + .field-error')!;
    expect(message.textContent!.trim()).toBe('At most 2000 characters');
    expect(area.getAttribute('aria-describedby')).toBe(`${area.id}-error`);
    expect(area.getAttribute('aria-invalid')).toBe('true');
    f.componentRef.setInput('error', null);
    f.detectChanges();
    expect(host.querySelector('.field-error')).toBeNull();
    expect(area.hasAttribute('aria-describedby')).toBe(false);
  });

  it('focus() moves focus to the native textarea', () => {
    const { f, host, area } = mountArea();
    document.body.appendChild(host);
    f.componentInstance.focus();
    expect(document.activeElement).toBe(area);
    host.remove();
  });

  it('is styled as the same flat field: --bg well, control border, accent focus ring, control text size', () => {
    const css = componentCss('app/ui/form-controls.ts', 'sb-textarea');
    const area = ruleBody(css, 'textarea');
    expect(area).toContain('background: var(--bg);');
    expect(area).toContain('border: 1px solid var(--control-border);');
    expect(area).toContain('border-radius: var(--panel-inner-radius);');
    expect(area).toContain('font-size: var(--text-control);');
    expect(area).toContain('width: 100%;');
    expect(area).toContain('resize: vertical;');
    expect(ruleBody(css, 'textarea:focus-visible')).toBe('outline: 1px solid var(--accent); outline-offset: 1px;');
    expect(ruleBody(css, '.field-error')).toContain('color: var(--neg);');
    expect(css).not.toContain('--text-faint');
  });
});
```

- [ ] **Step 2: Run the spec to see it fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/ui/form-controls.spec.ts`
Expected: FAIL — `TextArea` is not exported; `error` is not an input of `TextInput`.

- [ ] **Step 3: Implement the error wiring and the textarea**

In `frontend/src/app/ui/form-controls.ts`:

1. Widen the Angular import:

```ts
import {
  ChangeDetectionStrategy, Component, ElementRef, computed, inject, input, model, viewChild,
} from '@angular/core';
```

2. Directly after the `controlName` function, add the shared counter:

```ts
/** v275: one counter for every control that needs a stable native id, so an
 *  inline error can be tied to its element by aria-describedby. */
let nextControlId = 0;
```

3. Replace the `sb-text-input` template's closing `</label>` and the `<input … />` opening attributes so the template reads:

```ts
  template: `
    <label class="field">
      @if (visibleLabel(); as text) {
        <span class="sb-label">{{ text }}</span>
      }
      <input
        #control
        [id]="controlId"
        [type]="type()"
        [value]="value()"
        [placeholder]="placeholder()"
        [disabled]="disabled()"
        [attr.min]="min()"
        [attr.max]="max()"
        [attr.step]="step()"
        [attr.name]="name()"
        [attr.autocomplete]="autocomplete()"
        [attr.aria-label]="accessibleName()"
        [attr.aria-invalid]="error() ? 'true' : null"
        [attr.aria-describedby]="error() ? errorId : null"
        (input)="value.set($any($event.target).value)"
      />
    </label>
    @if (error(); as message) {
      <p class="field-error" [id]="errorId">{{ message }}</p>
    }
  `,
```

4. In `class TextInput`, after the `autocomplete` input, add:

```ts
  /** v275: the server's message for this field, shown under it and tied to
   *  it by aria-describedby. Null hides it and removes both attributes. */
  readonly error = input<string | null>(null);

  protected readonly controlId = `sb-text-input-${nextControlId++}`;
  protected readonly errorId = `${this.controlId}-error`;
  private readonly control = viewChild.required<ElementRef<HTMLInputElement>>('control');

  /** A form moves focus here: to the first field on Edit, to the first
   *  invalid one after a failed Save (spec v274 B3). */
  focus(): void {
    this.control().nativeElement.focus();
  }
```

5. After `class TextInput { … }` and before the `sb-checkbox` component, add:

```ts
/** v275: a multi-line text field (the Credit page's bio). Same flat field as
 *  sb-text-input; always carries its own visible label, so it is meant for
 *  forms, not for sb-field toolbars. */
@Component({
  selector: 'sb-textarea',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <label class="field">
      <span class="sb-label">{{ label() }}</span>
      <textarea
        #control
        [id]="controlId"
        [value]="value()"
        [rows]="rows()"
        [attr.maxlength]="maxlength()"
        [attr.name]="name()"
        [attr.aria-invalid]="error() ? 'true' : null"
        [attr.aria-describedby]="error() ? errorId : null"
        (input)="value.set($any($event.target).value)"
      ></textarea>
    </label>
    @if (error(); as message) {
      <p class="field-error" [id]="errorId">{{ message }}</p>
    }
  `,
  styleUrl: './form-controls.textarea.component.scss',
})
export class TextArea {
  readonly value = model<string>('');
  readonly label = input.required<string>();
  readonly name = input<string | null>(null);
  readonly rows = input(4);
  /** Mirrors the server's limit so the browser stops typing at it; null
   *  removes the attribute. */
  readonly maxlength = input<number | null>(null);
  readonly error = input<string | null>(null);

  protected readonly controlId = `sb-textarea-${nextControlId++}`;
  protected readonly errorId = `${this.controlId}-error`;
  private readonly control = viewChild.required<ElementRef<HTMLTextAreaElement>>('control');

  focus(): void {
    this.control().nativeElement.focus();
  }
}
```

6. Update the file's top comment's first line from `/* Spec 3's input inventory: select, text input, checkbox.` to `/* Spec 3's input inventory: select, text input, checkbox; v275 adds a textarea.`

- [ ] **Step 4: Style the message and the textarea**

Append to `frontend/src/app/ui/form-controls.text-input.component.scss`:

```scss
/* v275: the server's message for this field, under it (spec v274 B3). */
.field-error {
  display: block;
  margin: var(--space-4) 0 0;
  color: var(--neg);
  font-size: var(--text-control);
  overflow-wrap: anywhere;
}
```

Create `frontend/src/app/ui/form-controls.textarea.component.scss`:

```scss
@use 'sb' as *;

/* v275: sb-textarea, the same flat field as sb-text-input (v195 Phase 2),
   full width of its form column and growing only downwards. */
:host {
  display: block;
  min-width: 0;
}
.field {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
  max-width: 100%;
}
textarea {
  min-width: 0;
  width: 100%;
  min-height: var(--control-h);
  padding: var(--space-8);
  background: var(--bg);
  border: 1px solid var(--control-border);
  border-radius: var(--panel-inner-radius);
  color: var(--text);
  font: inherit;
  font-size: var(--text-control);
  line-height: 1.5;
  resize: vertical;
  @include transition(border-color);
}
textarea:hover {
  border-color: var(--text-muted);
}
textarea:focus-visible {
  outline: 1px solid var(--accent);
  outline-offset: 1px;
}
.field-error {
  display: block;
  margin: var(--space-4) 0 0;
  color: var(--neg);
  font-size: var(--text-control);
  overflow-wrap: anywhere;
}
```

- [ ] **Step 5: Run the spec and the source gates that read the new stylesheet**

Run: `cd frontend && npx ng test --watch=false --include src/app/ui/form-controls.spec.ts --include src/app/ui/all-sources.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/text-styles.spec.ts`
Expected: PASS, `0 failed`. The pre-existing `form-controls.spec.ts` cases stay green: `SOURCE_CSS` reads only `sb-select`, `sb-text-input`, `sb-checkbox`, so the textarea's `:host(.in-field)`-free stylesheet does not change their counts, and `sb-text-input`'s `:host` body is still exactly `min-width: 0;`.

Then the login view, the one existing caller that passes `name`/`autocomplete`, still compiles and renders: `cd frontend && npx tsc -p tsconfig.app.json --noEmit` — Expected: no output.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/ui/form-controls.ts frontend/src/app/ui/form-controls.spec.ts frontend/src/app/ui/form-controls.text-input.component.scss frontend/src/app/ui/form-controls.textarea.component.scss
git commit -m "feat(v275): inline field errors and sb-textarea in the form controls" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-11: `CreditStore` and the credit link helpers

**Model:** sonnet — a small component-provided signal store and pure helpers, following `guide.store.ts` / `users.store.ts`; the judgement is the empty rule and the URL re-check.

**Files:**
- Create: `frontend/src/app/stores/credit.store.ts`
- Create: `frontend/src/app/stores/credit.store.spec.ts`
- Create: `frontend/src/app/workspaces/credit/credit-links.ts`
- Create: `frontend/src/app/workspaces/credit/credit-links.spec.ts`

(First third of the ledger's V275-11, split for the 20 KB task cap: the page is **V275-11b** (states, identity, contact) and **V275-11c** (CV card) in [`_3b-page-view.md`](2026-12-15-v275-credit-page_3b-page-view.md).)

**Interfaces:**
- Consumes (V275-9): `ApiClient.credit(): Observable<Credit>`; `Credit`, `CREDIT_CV_URL` from `api/models.ts`; `ApiError` (`code`, `status`, `field`).
- Produces:
  - `credit.store.ts`: `CreditStore` (a `signalStore` **without** `providedIn` — `CreditPage` provides it); state `credit: Credit | null`, `loading: boolean`, `error: ApiError | null`; computed `isEmpty: Signal<boolean>` (= `isEmptyCredit(credit())`), `cvSrc: Signal<string | null>` (`/api/v1/credit/cv?v=<encodeURIComponent(uploaded_at)>` when `cv.has_cv`, else `null`); method `load(): void` (cancels a load still in flight; a failure keeps any credit already loaded). Exported `isEmptyCredit(credit: Credit | null): boolean` — `false` for `null` (not loaded is not empty), `true` only when every text field is null/blank, `links` is empty **and** `cv.has_cv` is false. V275-15/-16 add `saving`, `fieldError`, `save()`, `uploadPercent`, `uploadError`, `upload()` to this same store.
  - `credit-links.ts`: `LOAD_FAILED = "Couldn't load this page"`, `RATE_LIMITED = 'Too many requests — try again in a minute'`; `safeHttpsUrl(url: string): string | null` (the trimmed URL when it starts `https://` and parses with an `https:` protocol and a host, else `null`); `mailtoHref(email: string): string` (`mailto:` + trimmed address); `telHref(phone: string): string` (`tel:` + digits and a leading `+` only); `loadErrorMessage(error: ApiError | null): string | null` (`null` → `null`; status 429 or code `rate_limited` → `RATE_LIMITED`; anything else → `LOAD_FAILED`).

- [ ] **Step 1: Write the failing helper tests**

Create `frontend/src/app/workspaces/credit/credit-links.spec.ts`:

```ts
import { describe, expect, it } from 'vitest';

import { ApiError } from '../../api/api-error';
import { LOAD_FAILED, RATE_LIMITED, loadErrorMessage, mailtoHref, safeHttpsUrl, telHref } from './credit-links';

describe('safeHttpsUrl (spec v274 B6: hrefs re-checked in the component)', () => {
  it.each([
    ['https://github.com/ada', 'https://github.com/ada'],
    ['  https://example.com/a?b=c#d  ', 'https://example.com/a?b=c#d'],
  ])('keeps %j as %j', (url, expected) => {
    expect(safeHttpsUrl(url)).toBe(expected);
  });

  it.each([
    'http://example.com',
    'javascript:alert(1)',
    'JAVASCRIPT:alert(1)',
    'data:text/html,hi',
    'HTTPS://example.com',
    'https://',
    '//example.com',
    'example.com',
    '',
  ])('refuses %j', (url) => {
    expect(safeHttpsUrl(url)).toBeNull();
  });
});

describe('contact hrefs', () => {
  it('builds a mailto link from the trimmed address', () => {
    expect(mailtoHref(' ada@example.com ')).toBe('mailto:ada@example.com');
  });

  it('dials digits and a leading plus only', () => {
    expect(telHref('+49 (151) 123-45')).toBe('tel:+4915112345');
    expect(telHref('030 1234')).toBe('tel:0301234');
  });
});

describe('loadErrorMessage (spec v274 B2 states)', () => {
  it('says nothing when there is no error', () => {
    expect(loadErrorMessage(null)).toBeNull();
  });

  it('names the request budget on a 429, by status or by code', () => {
    expect(loadErrorMessage(new ApiError('rate_limited', 429, 'slow down'))).toBe(RATE_LIMITED);
    expect(loadErrorMessage(new ApiError('unavailable', 429, 'x'))).toBe(RATE_LIMITED);
    expect(RATE_LIMITED).toBe('Too many requests — try again in a minute');
  });

  it('says the page could not load for every other failure', () => {
    for (const error of [
      new ApiError('unavailable', 0, 'unreachable'),
      new ApiError('unavailable', 502, 'html'),
      new ApiError('not_found', 404, 'gone'),
    ]) {
      expect(loadErrorMessage(error)).toBe(LOAD_FAILED);
    }
    expect(LOAD_FAILED).toBe("Couldn't load this page");
  });
});
```

- [ ] **Step 2: Write the failing store tests**

Create `frontend/src/app/stores/credit.store.spec.ts`:

```ts
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { errorInterceptor } from '../api/interceptors';
import { Credit } from '../api/models';
import { CreditStore, isEmptyCredit } from './credit.store';

const URL = '/api/v1/credit';
const EMPTY: Credit = {
  name: null, headline: null, location: null, bio: null, email: null, phone: null, links: [],
  updated_at: null, cv: { has_cv: false, uploaded_at: null, size_bytes: null },
};
const FILLED: Credit = {
  ...EMPTY, name: 'Ada Example', updated_at: '2026-12-15T09:00:00+00:00',
  cv: { has_cv: true, uploaded_at: '2026-12-15T10:00:00+00:00', size_bytes: 120000 },
};
const failure = (code: string, status: number) =>
  [{ error: { code, message: code } }, { status, statusText: 'Error' }] as const;

describe('CreditStore', () => {
  let store: InstanceType<typeof CreditStore>;
  let backend: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideZonelessChangeDetection(),
        provideHttpClient(withInterceptors([errorInterceptor])),
        provideHttpClientTesting(),
        CreditStore,
      ],
    });
    store = TestBed.inject(CreditStore);
    backend = TestBed.inject(HttpTestingController);
  });

  afterEach(() => backend.verify());

  it('starts with nothing loaded, which is not the same as empty', () => {
    expect(store.credit()).toBeNull();
    expect(store.loading()).toBe(false);
    expect(store.error()).toBeNull();
    expect(store.isEmpty()).toBe(false);
    expect(store.cvSrc()).toBeNull();
  });

  it('loads the profile: loading while in flight, then the body', () => {
    store.load();
    expect(store.loading()).toBe(true);
    backend.expectOne(URL).flush(FILLED);
    expect(store.loading()).toBe(false);
    expect(store.credit()).toEqual(FILLED);
    expect(store.error()).toBeNull();
  });

  it('keeps the ApiError on a failed first load, with nothing on screen', () => {
    store.load();
    backend.expectOne(URL).flush(...failure('unavailable', 503));
    expect(store.loading()).toBe(false);
    expect(store.credit()).toBeNull();
    expect(store.error()?.status).toBe(503);
  });

  it('keeps the loaded profile when a later load fails, and clears the error on the next success', () => {
    store.load();
    backend.expectOne(URL).flush(FILLED);
    store.load();
    backend.expectOne(URL).flush(...failure('rate_limited', 429));
    expect(store.credit()).toEqual(FILLED);
    expect(store.error()?.code).toBe('rate_limited');
    store.load();
    backend.expectOne(URL).flush(FILLED);
    expect(store.error()).toBeNull();
  });

  it('cancels a load still in flight when asked again (one live request)', () => {
    store.load();
    store.load();
    const requests = backend.match(URL);
    expect(requests).toHaveLength(2);
    expect(requests[0].cancelled).toBe(true);
    requests[1].flush(FILLED);
    expect(store.credit()).toEqual(FILLED);
  });

  it('points the preview at the CV with its upload time, so a new file is a new URL', () => {
    store.load();
    backend.expectOne(URL).flush(FILLED);
    expect(store.cvSrc()).toBe(`/api/v1/credit/cv?v=${encodeURIComponent('2026-12-15T10:00:00+00:00')}`);
  });

  it('has no CV source when there is no CV', () => {
    store.load();
    backend.expectOne(URL).flush(EMPTY);
    expect(store.cvSrc()).toBeNull();
    expect(store.isEmpty()).toBe(true);
  });
});

describe('isEmptyCredit (an empty table is a measured answer, T11)', () => {
  it('is false before anything loaded', () => {
    expect(isEmptyCredit(null)).toBe(false);
  });

  it('is true only with no text, no links and no CV', () => {
    expect(isEmptyCredit(EMPTY)).toBe(true);
    expect(isEmptyCredit({ ...EMPTY, name: '   ' })).toBe(true);
  });

  it.each([
    ['a name', { name: 'Ada' }],
    ['a bio', { bio: 'Hello' }],
    ['an email', { email: 'a@b.co' }],
    ['a link', { links: [{ label: 'Site', url: 'https://a.example' }] }],
    ['a CV', { cv: { has_cv: true, uploaded_at: '2026-12-15T10:00:00+00:00', size_bytes: 1 } }],
  ])('is false with %s', (_case, over) => {
    expect(isEmptyCredit({ ...EMPTY, ...over } as Credit)).toBe(false);
  });
});
```

- [ ] **Step 3: Run both specs to see them fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/credit/credit-links.spec.ts --include src/app/stores/credit.store.spec.ts`
Expected: FAIL — `./credit-links` and `./credit.store` do not exist.

- [ ] **Step 4: Write the helpers**

Create `frontend/src/app/workspaces/credit/credit-links.ts`:

```ts
import { ApiError } from '../../api/api-error';

/* v275 (spec v274 B2, B6): the Credit page's hrefs and state copy. The server
 * already refused any link that is not https://; the page checks again before
 * binding an href, so a value that reached the table some other way can never
 * become a javascript: or data: link. */

export const LOAD_FAILED = "Couldn't load this page";
export const RATE_LIMITED = 'Too many requests — try again in a minute';

/** The trimmed URL when it is an https:// address with a host, else null. */
export function safeHttpsUrl(url: string): string | null {
  const trimmed = url.trim();
  if (!trimmed.startsWith('https://')) return null;
  try {
    const parsed = new URL(trimmed);
    return parsed.protocol === 'https:' && parsed.hostname !== '' ? trimmed : null;
  } catch {
    return null;
  }
}

export function mailtoHref(email: string): string {
  return `mailto:${email.trim()}`;
}

/** Digits and a leading plus: what a dialler reads; the display keeps the
 *  spaces and brackets the admin typed. */
export function telHref(phone: string): string {
  const plus = phone.trim().startsWith('+') ? '+' : '';
  return `tel:${plus}${phone.replace(/[^0-9]/g, '')}`;
}

/** The page's error copy: a 429 (the request budget v272 will add; the copy is
 *  ready before it) by name, anything else as one "couldn't load". Null when
 *  there is no error. */
export function loadErrorMessage(error: ApiError | null): string | null {
  if (error === null) return null;
  return error.status === 429 || error.code === 'rate_limited' ? RATE_LIMITED : LOAD_FAILED;
}
```

- [ ] **Step 5: Write the store**

Create `frontend/src/app/stores/credit.store.ts`:

```ts
import { computed, inject } from '@angular/core';
import { patchState, signalStore, withComputed, withMethods, withState } from '@ngrx/signals';
import { Subscription } from 'rxjs';

import { ApiClient } from '../api/api-client';
import { ApiError } from '../api/api-error';
import { CREDIT_CV_URL, Credit } from '../api/models';

/**
 * The Credit page's data (spec v274 Part B). One public read; the page shows
 * it logged out (sb-public-credit) and in the shell alike.
 *
 * Not provided in root: CreditPage provides it, so the profile lives exactly
 * as long as the page. Nothing refetches on an event: the profile changes
 * only when the admin saves it, and the admin's own writes (V275-15/-16)
 * patch this store with the server's answer.
 */
interface CreditSlice {
  credit: Credit | null;
  loading: boolean;
  error: ApiError | null;
}

const TEXT_FIELDS = ['name', 'headline', 'location', 'bio', 'email', 'phone'] as const;

/** Empty is a measured answer ("not filled in yet"), never an error (T11).
 *  Not loaded yet is not empty. */
export function isEmptyCredit(credit: Credit | null): boolean {
  if (credit === null) return false;
  const noText = TEXT_FIELDS.every((key) => !credit[key]?.trim());
  return noText && credit.links.length === 0 && !credit.cv.has_cv;
}

export const CreditStore = signalStore(
  withState<CreditSlice>({ credit: null, loading: false, error: null }),
  withComputed(({ credit }) => ({
    isEmpty: computed(() => isEmptyCredit(credit())),
    /** The upload time in the query string makes a replaced CV a new URL, so
     *  the preview reloads; the server ignores the parameter. */
    cvSrc: computed<string | null>(() => {
      const cv = credit()?.cv;
      return cv?.has_cv ? `${CREDIT_CV_URL}?v=${encodeURIComponent(cv.uploaded_at ?? '')}` : null;
    }),
  })),
  withMethods((store, api = inject(ApiClient)) => {
    let inFlight: Subscription | null = null;
    return {
      /** A failure keeps any profile already on screen (the v13 refetch rule;
       *  sb-async shows it as stale with a Retry bar). */
      load(): void {
        inFlight?.unsubscribe();
        patchState(store, { loading: true });
        inFlight = api.credit().subscribe({
          next: (credit) => patchState(store, { credit, loading: false, error: null }),
          error: (error: unknown) => patchState(store, {
            loading: false,
            error: error instanceof ApiError ? error : new ApiError('unavailable', 0, 'The admin could not be reached.'),
          }),
        });
      },
    };
  }),
);
```

- [ ] **Step 6: Run both specs to see them pass**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/credit/credit-links.spec.ts --include src/app/stores/credit.store.spec.ts`
Expected: PASS, `0 failed`.

Then the workspace gates, which already walk `workspaces/credit/` and read `credit-links.ts`: `cd frontend && npx ng test --watch=false --include src/app/workspaces/workspace-consistency.spec.ts --include src/app/ui/primitives.spec.ts`
Expected: PASS (`credit-links.ts` has no template, no `sb-async`, no colour).

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/stores/credit.store.ts frontend/src/app/stores/credit.store.spec.ts frontend/src/app/workspaces/credit/credit-links.ts frontend/src/app/workspaces/credit/credit-links.spec.ts
git commit -m "feat(v275): CreditStore and the credit page's link and error helpers" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

