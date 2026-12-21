# v275 — Credit page (v274 Plan B): part 5b — CV upload, layout-audit sessions

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-15-v274-credit-page-and-guide-nav-design.md](../specs/2026-12-15-v274-credit-page-and-guide-nav-design.md) — B2, B3, B6, B7, "Widths and the layout gate".
**Index:** [2026-12-15-v275-credit-page_0-index.md](2026-12-15-v275-credit-page_0-index.md) — Global Constraints, Parallelisation, the task ledger and `## Handoff` apply to every task here. Part 5 (`_5-edit-upload-audit.md`, V275-15..15d) overflowed 1500 lines, so the upload and the audit tasks live in this file.

Interfaces this part consumes, all written in earlier parts: `CreditStore` (`credit`, `cvSrc`, `load()`, and V275-15's `saving`/`fieldError`/`save`) in `stores/credit.store.ts`; `ApiClient.uploadCv(file: File): Observable<CvUploadEvent>`, `CvUploadEvent`, `CreditCvMeta`, `CV_MAX_BYTES = 1992294` (V275-9); `RATE_LIMITED` (V275-11, `workspaces/credit/credit-links.ts`); `CreditPage` with `isAdmin`, `.cv-actions`, test ids `credit-cv`, `cv-preview`, `cv-download`, `cv-open`, `.cv-updated`, `.cv-none`, and the `credit.spec.ts` helpers `start()`, `mount()`, `settle()`, `q()`, `text()`, `EMPTY`, `FILLED`, `UPLOADED`, `NO_CV` (V275-11b/11c, 15d); the `credit` route (V275-13).

# Phase F — CV upload

### Task V275-16: `CreditStore.upload`, the client-side file check and upload messages

**Model:** sonnet — a store method over an event stream plus two pure functions; contracts fixed.

**Files:**
- Modify: `frontend/src/app/stores/credit.store.ts`
- Modify: `frontend/src/app/stores/credit.store.spec.ts`

**Interfaces:**
- Consumes: V275-9 `ApiClient.uploadCv(file: File): Observable<CvUploadEvent>` (`{ kind: 'progress'; percent: number } | { kind: 'done'; cv: CreditCvMeta }`, multipart field `file`, `skipRouteRefresh`), `CV_MAX_BYTES` from `api/models.ts`; V275-15 store shape (`FieldProblem`, `saveProblem`, `RATE_LIMITED` import already present).
- Produces (V275-16b/16c rely on these):
  - `CreditStore` state `uploadPercent: number | null` (null = no upload running; 0..100 while one runs), `uploadError: string | null`; `upload(file: File): Promise<boolean>` — `true` once the server stored the file and `credit.cv` holds its metadata; `clearUploadError(): void`.
  - Exports from `stores/credit.store.ts`: `CV_FILE_MESSAGE = 'CV must be a PDF of at most 1.9 MB'` (the server's `credit_rules.CV_MESSAGE`, V275-7, word for word), `UPLOAD_FAILED = "Couldn't upload the CV — try again"`, `checkCvFile(file: Pick<File, 'type' | 'size'>): string | null`, `uploadProblem(error: unknown): string`.

Spec v274 B3/B6: the client checks type and size before sending (the same 1.9 MiB as the server, `CV_MAX_BYTES`); a borderline file reaches the server's own message rather than the generic 413 of the 2 MiB body cap (V275-1; v272 takes it over later), and a 413 that does arrive (`too_large` from that cap, or a non-JSON 413 that `errorInterceptor` maps to `unavailable` with status 413) is worded as the same size rule. 429 is reserved for the request budget v272 will add; the client names it already.

- [ ] **Step 1: Write the failing store tests**

In `frontend/src/app/stores/credit.store.spec.ts`:

1. Replace the import from `./credit.store` with:

```ts
import {
  CV_FILE_MESSAGE, CreditStore, FORM_FIELD, SAVE_FAILED, UPLOAD_FAILED, checkCvFile, isEmptyCredit, saveProblem,
  uploadProblem,
} from './credit.store';
```

add `HttpEventType` to the `@angular/common/http` import, and extend the `../api/models` import with `CV_MAX_BYTES` and `CreditCvMeta`.

2. Append, inside the existing `describe('CreditStore', …)` block (it has `store`, `backend`, `URL`, `FILLED`, `failure` and V275-15's `loaded()`):

```ts
  const CV_URL = '/api/v1/credit/cv';
  const PDF = new File(['%PDF-1.4 test'], 'cv.pdf', { type: 'application/pdf' });
  const STORED: CreditCvMeta = { has_cv: true, uploaded_at: '2026-12-16T08:00:00+00:00', size_bytes: 13 };

  it('uploads: progress in percent, then the stored metadata replaces the CV part only', async () => {
    loaded();
    const done = store.upload(PDF);
    expect(store.uploadPercent()).toBe(0);
    const req = backend.expectOne({ method: 'POST', url: CV_URL });
    expect((req.request.body as FormData).get('file')).toBe(PDF);
    req.event({ type: HttpEventType.UploadProgress, loaded: 40, total: 100 });
    expect(store.uploadPercent()).toBe(40);
    req.flush(STORED);
    expect(await done).toBe(true);
    expect(store.uploadPercent()).toBeNull();
    expect(store.credit()).toEqual({ ...FILLED, cv: STORED });
    expect(store.uploadError()).toBeNull();
  });

  it("keeps the old CV and the server's words when it refuses the file", async () => {
    loaded();
    const done = store.upload(PDF);
    backend.expectOne({ method: 'POST', url: CV_URL }).flush(
      { error: { code: 'invalid', message: CV_FILE_MESSAGE, field: 'file' } },
      { status: 400, statusText: 'Bad Request' },
    );
    expect(await done).toBe(false);
    expect(store.uploadPercent()).toBeNull();
    expect(store.credit()).toEqual(FILLED);
    expect(store.uploadError()).toBe(CV_FILE_MESSAGE);
  });

  it('clears the last upload problem when a new upload starts, and on request', async () => {
    loaded();
    const first = store.upload(PDF);
    backend.expectOne({ method: 'POST', url: CV_URL }).flush(...failure('unavailable', 503));
    await first;
    expect(store.uploadError()).toBe(UPLOAD_FAILED);
    const second = store.upload(PDF);
    expect(store.uploadError()).toBeNull();
    backend.expectOne({ method: 'POST', url: CV_URL }).flush(...failure('unavailable', 503));
    await second;
    store.clearUploadError();
    expect(store.uploadError()).toBeNull();
  });
```

3. Append at the end of the file:

```ts
describe('checkCvFile (spec v274 B3: checked before sending)', () => {
  it.each([
    ['a PDF', { type: 'application/pdf', size: 1000 }, null],
    ['a PDF exactly at the cap', { type: 'application/pdf', size: CV_MAX_BYTES }, null],
    ['a PDF one byte over the cap', { type: 'application/pdf', size: CV_MAX_BYTES + 1 }, CV_FILE_MESSAGE],
    ['an empty PDF', { type: 'application/pdf', size: 0 }, CV_FILE_MESSAGE],
    ['a Word file', { type: 'application/msword', size: 1000 }, CV_FILE_MESSAGE],
    ['a file the browser could not type', { type: '', size: 1000 }, CV_FILE_MESSAGE],
  ])('%s', (_case, file, expected) => {
    expect(checkCvFile(file)).toBe(expected);
  });

  it('uses the 1.9 MiB cap the server uses', () => {
    expect(CV_MAX_BYTES).toBe(1992294);
  });
});

describe('uploadProblem', () => {
  it("passes the server's validation message through", () => {
    expect(uploadProblem(new ApiError('invalid', 400, 'CV must be a PDF of at most 1.9 MB', 'file'))).toBe(CV_FILE_MESSAGE);
  });

  it.each([
    ["the body cap's JSON 413", new ApiError('too_large', 413, 'Request body is larger than 2 MB.')],
    ['a 413 the proxy answered in HTML', new ApiError('unavailable', 413, 'Http failure response')],
  ])('words %s as the size rule', (_case, error) => {
    expect(uploadProblem(error)).toBe(CV_FILE_MESSAGE);
  });

  it('names the request budget on a 429', () => {
    expect(uploadProblem(new ApiError('rate_limited', 429, 'slow down'))).toBe(RATE_LIMITED);
  });

  it.each([
    ['a server failure', new ApiError('unavailable', 503, 'down')],
    ['something that is not an ApiError', new Error('boom')],
  ])('words %s as one could-not-upload line', (_case, error) => {
    expect(uploadProblem(error)).toBe(UPLOAD_FAILED);
  });
});
```

- [ ] **Step 2: Run the spec to see it fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/stores/credit.store.spec.ts`
Expected: FAIL — `checkCvFile`, `uploadProblem`, `CV_FILE_MESSAGE` and `UPLOAD_FAILED` are not exported; `store.upload` is not a function.

- [ ] **Step 3: Add `upload` to the store**

In `frontend/src/app/stores/credit.store.ts`:

1. Extend the `../api/models` import to:

```ts
import { CREDIT_CV_URL, CV_MAX_BYTES, Credit, CreditProfileInput } from '../api/models';
```

2. Directly after `export const SAVE_FAILED = …;` add:

```ts
/** The server's credit_rules.CV_MESSAGE (V275-7), word for word. */
export const CV_FILE_MESSAGE = 'CV must be a PDF of at most 1.9 MB';
export const UPLOAD_FAILED = "Couldn't upload the CV — try again";
const PDF_TYPE = 'application/pdf';
```

3. Add two fields to `interface CreditSlice`, after `fieldError`:

```ts
  /** Null while no upload runs; 0..100 while one does. */
  uploadPercent: number | null;
  uploadError: string | null;
```

4. After `saveProblem(…) { … }` add:

```ts
/** Spec v274 B3: refuse a file before sending it -- not a PDF, empty, or over
 *  the 1.9 MiB cap. The server checks the bytes again (it ignores the type). */
export function checkCvFile(file: Pick<File, 'type' | 'size'>): string | null {
  const fits = file.size > 0 && file.size <= CV_MAX_BYTES;
  return file.type === PDF_TYPE && fits ? null : CV_FILE_MESSAGE;
}

/** The upload's one line of error copy. A 413 is the size rule however it
 *  arrived (the body cap's JSON too_large, or a proxy's HTML page mapped to
 *  `unavailable` with its status kept). */
export function uploadProblem(error: unknown): string {
  if (!(error instanceof ApiError)) return UPLOAD_FAILED;
  if (error.status === 413 || error.code === 'too_large') return CV_FILE_MESSAGE;
  if (error.status === 429 || error.code === 'rate_limited') return RATE_LIMITED;
  return error.code === 'invalid' ? error.message : UPLOAD_FAILED;
}
```

5. Replace the `withState<CreditSlice>({ … })` line with:

```ts
  withState<CreditSlice>({
    credit: null, loading: false, error: null, saving: false, fieldError: null, uploadPercent: null, uploadError: null,
  }),
```

6. In `withMethods`, after `clearFieldError(): void { … },` add:

```ts
      /** The admin's CV upload. Progress lands in `uploadPercent`; the stored
       *  file's metadata replaces `credit.cv` (and so `cvSrc`, which reloads
       *  the preview). Resolves false with `uploadError` set on a refusal. */
      upload(file: File): Promise<boolean> {
        patchState(store, { uploadPercent: 0, uploadError: null });
        return new Promise<boolean>((resolve) => {
          let stored = false;
          api.uploadCv(file).subscribe({
            next: (event) => {
              if (event.kind === 'progress') {
                patchState(store, { uploadPercent: event.percent });
                return;
              }
              stored = true;
              const credit = store.credit();
              patchState(store, { credit: credit && { ...credit, cv: event.cv }, uploadPercent: null });
            },
            error: (error: unknown) => {
              patchState(store, { uploadPercent: null, uploadError: uploadProblem(error) });
              resolve(false);
            },
            complete: () => {
              patchState(store, { uploadPercent: null });
              resolve(stored);
            },
          });
        });
      },

      clearUploadError(): void {
        patchState(store, { uploadError: null });
      },
```

- [ ] **Step 4: Run the spec to see it pass**

Run: `cd frontend && npx ng test --watch=false --include src/app/stores/credit.store.spec.ts`
Expected: PASS, `0 failed` (the V275-11 and V275-15 cases included).

Then: `cd frontend && npx tsc -p tsconfig.app.json --noEmit` — Expected: no output.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/stores/credit.store.ts frontend/src/app/stores/credit.store.spec.ts
git commit -m "feat(v275): CreditStore.upload with progress, and the client-side CV check" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-16b: `sb-cv-upload` — picker, inline confirmation, progress

**Model:** sonnet — one small component over the finished store method; the raw file input follows the settings-tab precedent.

**Files:**
- Create: `frontend/src/app/workspaces/credit/cv-upload.ts`
- Create: `frontend/src/app/workspaces/credit/cv-upload.component.scss`
- Create: `frontend/src/app/workspaces/credit/cv-upload.spec.ts`
- Modify: `frontend/src/app/ui/primitives.spec.ts` (`RAW_CONTROL_ALLOWLIST` row)

**Interfaces:**
- Consumes: V275-16 `CreditStore.upload`, `uploadPercent`, `uploadError`, `clearUploadError`, `checkCvFile`, `CV_FILE_MESSAGE`; V275-11 `CreditStore.credit`; existing `Button` (`ui/button.ts`).
- Produces (V275-16c mounts it): `CvUpload`, selector `sb-cv-upload`, no inputs, output `uploaded = output<void>()` (after the server stored the file). It injects the page's `CreditStore`. Test ids `cv-upload` (wrapper), `cv-confirm` (**Upload**), `cv-cancel` (**Cancel**); the picker is `input.cv-file[type="file"][accept="application/pdf"]` inside `label.cv-pick` ("Upload new CV"); progress is `progress.cv-progress-bar` + `.cv-progress-text`; errors `.cv-upload-error[role="alert"]`.

Spec v274 B3: **Upload new CV** opens a picker limited to `application/pdf`; the client checks type and size first; an inline confirmation (never `confirm()`, never a modal) says the file replaces the current one; a progress bar while sending; on success focus returns to the Upload control. A file input cannot be wrapped in a primitive: the picker opens only from a real click on the real element (the `settings-tab.ts` precedent), so the input stays raw, visually hidden but focusable inside a label styled as a button — keyboard focus lands on the input and the label shows the ring (`:focus-within`). "Focus returns to the Upload button" therefore means the input.

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/app/workspaces/credit/cv-upload.spec.ts`:

```ts
import { HttpEventType, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { patchState } from '@ngrx/signals';
import { unprotected } from '@ngrx/signals/testing';
import { afterEach, describe, expect, it } from 'vitest';

import { errorInterceptor } from '../../api/interceptors';
import { CV_MAX_BYTES, Credit } from '../../api/models';
import { CV_FILE_MESSAGE, CreditStore } from '../../stores/credit.store';
import { componentCss, ruleBody } from '../../ui/testing/component-css';
import { CvUpload } from './cv-upload';

const CV_URL = '/api/v1/credit/cv';
const CREDIT: Credit = {
  name: 'Ada Example', headline: null, location: null, bio: null, email: null, phone: null, links: [],
  updated_at: null, cv: { has_cv: true, uploaded_at: '2026-12-15T10:00:00+00:00', size_bytes: 120000 },
};
const STORED = { has_cv: true, uploaded_at: '2026-12-16T08:00:00+00:00', size_bytes: 13 };

let fixture: ComponentFixture<CvUpload>;
let backend: HttpTestingController;
let uploaded: number;
const el = () => fixture.nativeElement as HTMLElement;
const q = <T extends Element = HTMLElement>(selector: string) => el().querySelector<T>(selector);
const picker = () => q<HTMLInputElement>('input.cv-file')!;
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
async function settle(): Promise<void> {
  fixture.detectChanges();
  await tick();
  await fixture.whenStable();
  fixture.detectChanges();
}

async function mount(credit: Credit = CREDIT): Promise<void> {
  TestBed.resetTestingModule();
  TestBed.configureTestingModule({
    providers: [
      provideZonelessChangeDetection(),
      provideHttpClient(withInterceptors([errorInterceptor])), provideHttpClientTesting(),
      CreditStore,
    ],
  });
  patchState(unprotected(TestBed.inject(CreditStore)), { credit });
  fixture = TestBed.createComponent(CvUpload);
  uploaded = 0;
  fixture.componentInstance.uploaded.subscribe(() => (uploaded += 1));
  backend = TestBed.inject(HttpTestingController);
  await settle();
}

/** What the browser hands the change event; jsdom has no real picker. */
async function pick(file: File | { name: string; type: string; size: number }): Promise<void> {
  Object.defineProperty(picker(), 'files', { value: [file], configurable: true });
  picker().dispatchEvent(new Event('change'));
  await settle();
}

const PDF = new File(['%PDF-1.4 test'], 'cv.pdf', { type: 'application/pdf' });

afterEach(() => backend.verify());

describe('CvUpload: picking (spec v274 B3)', () => {
  it('offers one labelled picker limited to PDFs, nothing else yet', async () => {
    await mount();
    expect(q('label.cv-pick')!.textContent!.trim()).toBe('Upload new CV');
    expect(picker().getAttribute('type')).toBe('file');
    expect(picker().getAttribute('accept')).toBe('application/pdf');
    expect(q('[data-testid="cv-confirm"]')).toBeNull();
    expect(q('progress')).toBeNull();
  });

  it.each([
    ['a Word file', { name: 'cv.docx', type: 'application/msword', size: 1000 }],
    ['a PDF over the cap', { name: 'big.pdf', type: 'application/pdf', size: CV_MAX_BYTES + 1 }],
    ['an empty PDF', { name: 'empty.pdf', type: 'application/pdf', size: 0 }],
  ])('refuses %s before sending, with the size-and-type rule', async (_case, file) => {
    await mount();
    await pick(file);
    expect(q('.cv-upload-error')!.getAttribute('role')).toBe('alert');
    expect(q('.cv-upload-error')!.textContent).toBe(CV_FILE_MESSAGE);
    expect(q('[data-testid="cv-confirm"]')).toBeNull();
  });

  it('asks inline before replacing the current CV, and sends nothing yet', async () => {
    await mount();
    await pick(PDF);
    expect(q('.cv-confirm-text')!.textContent).toBe('cv.pdf replaces the current CV.');
    expect(q('.cv-upload-error')).toBeNull();
    expect(q('dialog')).toBeNull();
  });

  it('says the file becomes the CV when there is none', async () => {
    await mount({ ...CREDIT, cv: { has_cv: false, uploaded_at: null, size_bytes: null } });
    await pick(PDF);
    expect(q('.cv-confirm-text')!.textContent).toBe('cv.pdf becomes the CV.');
  });

  it('Cancel drops the file, sends nothing and returns focus to the picker', async () => {
    await mount();
    await pick(PDF);
    q<HTMLButtonElement>('[data-testid="cv-cancel"]')!.click();
    await settle();
    expect(q('[data-testid="cv-confirm"]')).toBeNull();
    expect(document.activeElement).toBe(picker());
  });
});

describe('CvUpload: sending', () => {
  it('shows progress, disables the picker, then emits uploaded and returns focus', async () => {
    await mount();
    await pick(PDF);
    q<HTMLButtonElement>('[data-testid="cv-confirm"]')!.click();
    const req = backend.expectOne({ method: 'POST', url: CV_URL });
    req.event({ type: HttpEventType.UploadProgress, loaded: 40, total: 100 });
    await settle();
    expect(q<HTMLProgressElement>('progress.cv-progress-bar')!.value).toBe(40);
    expect(q('.cv-progress-text')!.textContent).toBe('Uploading 40%');
    expect(picker().disabled).toBe(true);
    expect(q('[data-testid="cv-confirm"]')).toBeNull();
    req.flush(STORED);
    await settle();
    await settle();
    expect(uploaded).toBe(1);
    expect(q('progress')).toBeNull();
    expect(picker().disabled).toBe(false);
    expect(document.activeElement).toBe(picker());
  });

  it("shows the server's refusal, keeps the old CV and returns focus to the picker", async () => {
    await mount();
    await pick(PDF);
    q<HTMLButtonElement>('[data-testid="cv-confirm"]')!.click();
    backend.expectOne({ method: 'POST', url: CV_URL }).flush(
      { error: { code: 'invalid', message: CV_FILE_MESSAGE, field: 'file' } },
      { status: 400, statusText: 'Bad Request' },
    );
    await settle();
    await settle();
    expect(uploaded).toBe(0);
    expect(q('.cv-upload-error')!.textContent).toBe(CV_FILE_MESSAGE);
    expect(TestBed.inject(CreditStore).credit()!.cv).toEqual(CREDIT.cv);
    expect(document.activeElement).toBe(picker());
  });

  it('a new pick clears the last error', async () => {
    await mount();
    await pick({ name: 'cv.docx', type: 'application/msword', size: 10 });
    await pick(PDF);
    expect(q('.cv-upload-error')).toBeNull();
  });
});

describe('CvUpload: styles (touch, keyboard, phone)', () => {
  const css = componentCss('app/workspaces/credit/cv-upload.ts', 'sb-cv-upload');

  it('hides the input visually but keeps it focusable', () => {
    const hidden = ruleBody(css, '.cv-file');
    expect(hidden).toContain('clip-path: inset(50%);');
    expect(hidden).not.toContain('display: none');
    expect(hidden).not.toContain('visibility: hidden');
  });

  it('gives the picker the touch hit size and a focus ring from the input', () => {
    expect(ruleBody(css, '.cv-pick')).toContain('min-height: var(--hit-min);');
    expect(ruleBody(css, '.cv-pick:focus-within')).toContain('outline: 1px solid var(--accent);');
  });

  it('takes the full width for the picker and the confirmation buttons on a phone', () => {
    expect(css).toMatch(/@media \(max-width: 639px\)\s*\{[\s\S]*\.cv-pick\s*\{\s*width: 100%;/);
    expect(css).toMatch(/@media \(max-width: 639px\)\s*\{[\s\S]*\.cv-confirm-actions button\s*\{\s*width: 100%;/);
  });
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/credit/cv-upload.spec.ts`
Expected: FAIL — `./cv-upload` does not exist.

- [ ] **Step 3: Write the component**

Create `frontend/src/app/workspaces/credit/cv-upload.ts`:

```ts
import {
  ChangeDetectionStrategy, Component, ElementRef, Injector, afterNextRender, computed, inject, output, signal, viewChild,
} from '@angular/core';

import { CreditStore, checkCvFile } from '../../stores/credit.store';
import { Button } from '../../ui/button';

/**
 * The admin's CV upload on the Credit page (spec v274 B3): a picker limited to
 * PDFs, the client-side check, an inline confirmation, a progress bar, and
 * focus back on the picker afterwards.
 *
 * The file input stays raw (primitives.spec RAW_CONTROL_ALLOWLIST): a picker
 * opens only from a real click on the real element. It is visually hidden
 * inside a label styled as a button, so keyboard focus lands on the input and
 * the label draws the ring.
 */
@Component({
  selector: 'sb-cv-upload',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Button],
  template: `
    <div class="cv-upload" data-testid="cv-upload">
      <label class="cv-pick" [class.disabled]="busy()">
        <input #picker class="cv-file" type="file" accept="application/pdf" [disabled]="busy()" (change)="onPick($event)" />
        <span>Upload new CV</span>
      </label>
      @if (pending(); as file) {
        <div class="cv-confirm" role="group" aria-label="Confirm the upload">
          <p class="cv-confirm-text">{{ file.name }} {{ replaces() ? 'replaces the current CV.' : 'becomes the CV.' }}</p>
          <div class="cv-confirm-actions">
            <button sb-button variant="primary" type="button" data-testid="cv-confirm" (click)="confirm()">Upload</button>
            <button sb-button type="button" data-testid="cv-cancel" (click)="cancel()">Cancel</button>
          </div>
        </div>
      }
      @if (store.uploadPercent() !== null) {
        <div class="cv-progress">
          <progress class="cv-progress-bar" max="100" [value]="store.uploadPercent()" aria-label="Uploading the CV"></progress>
          <span class="cv-progress-text">Uploading {{ store.uploadPercent() }}%</span>
        </div>
      }
      @if (problem(); as message) {
        <p class="cv-upload-error" role="alert">{{ message }}</p>
      }
    </div>
  `,
  styleUrl: './cv-upload.component.scss',
})
export class CvUpload {
  readonly uploaded = output<void>();

  protected readonly store = inject(CreditStore);
  private readonly injector = inject(Injector);
  private readonly picker = viewChild.required<ElementRef<HTMLInputElement>>('picker');

  /** A file that passed the client check and waits for the confirmation. */
  protected readonly pending = signal<File | null>(null);
  private readonly refusal = signal<string | null>(null);

  protected readonly busy = computed(() => this.store.uploadPercent() !== null);
  protected readonly replaces = computed(() => this.store.credit()?.cv.has_cv ?? false);
  protected readonly problem = computed(() => this.refusal() ?? this.store.uploadError());

  protected onPick(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0] ?? null;
    input.value = ''; // picking the same file again fires change again
    this.store.clearUploadError();
    if (!file) return;
    const refusal = checkCvFile(file);
    this.refusal.set(refusal);
    this.pending.set(refusal ? null : file);
  }

  protected async confirm(): Promise<void> {
    const file = this.pending();
    if (!file) return;
    this.pending.set(null);
    if (await this.store.upload(file)) this.uploaded.emit();
    this.focusPicker();
  }

  protected cancel(): void {
    this.pending.set(null);
    this.focusPicker();
  }

  /** After the re-render: the input is disabled while an upload runs. */
  private focusPicker(): void {
    afterNextRender(() => this.picker().nativeElement.focus(), { injector: this.injector });
  }
}
```

- [ ] **Step 4: Style it**

Create `frontend/src/app/workspaces/credit/cv-upload.component.scss`:

```scss
@use 'sb' as *;

/* v275 (spec v274 B3): the CV picker reads as a secondary button; the real
   input inside it is visually hidden but focusable, so the ring is drawn by
   :focus-within. On a phone the picker and the confirmation buttons take the
   full width. */
:host {
  display: block;
  min-width: 0;
}
.cv-upload {
  display: grid;
  gap: var(--space-8);
  margin-top: var(--space-12);
}
.cv-pick {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-self: start;
  min-height: var(--hit-min);
  padding: 0 var(--space-12);
  border: 1px solid var(--control-border);
  border-radius: var(--panel-inner-radius);
  color: var(--text);
  cursor: pointer;
}
.cv-pick:focus-within {
  outline: 1px solid var(--accent);
  outline-offset: 1px;
}
.cv-pick.disabled {
  opacity: 0.5;
  cursor: default;
}
.cv-file {
  position: absolute;
  width: 1px;
  height: 1px;
  margin: -1px;
  padding: 0;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
  border: 0;
}
.cv-confirm-text {
  margin: 0 0 var(--space-8);
  overflow-wrap: anywhere;
}
.cv-confirm-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-8);
}
.cv-progress {
  display: grid;
  gap: var(--space-4);
}
.cv-progress-bar {
  width: 100%;
  accent-color: var(--accent);
}
.cv-progress-text {
  color: var(--text-secondary);
}
.cv-upload-error {
  margin: 0;
  color: var(--neg);
  overflow-wrap: anywhere;
}
@include phone {
  .cv-pick {
    width: 100%;
    justify-content: center;
  }
  .cv-confirm-actions button {
    width: 100%;
  }
}
```

- [ ] **Step 5: Allow the raw file input**

In `frontend/src/app/ui/primitives.spec.ts`, inside `RAW_CONTROL_ALLOWLIST`, directly after the row `['workspaces/system/settings-tab.ts', 'type="file"'],`, add:

```ts
  // v275: the Credit page's CV picker, for the same reason as the .env
  // import above -- the picker opens only from a real click on the input.
  ['workspaces/credit/cv-upload.ts', 'type="file"'],
```

- [ ] **Step 6: Run the specs and the gates**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/credit/cv-upload.spec.ts`
Expected: PASS, `0 failed`.

Run: `cd frontend && npx ng test --watch=false --include src/app/ui/primitives.spec.ts --include src/app/workspaces/workspace-consistency.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/radius.spec.ts --include src/app/ui/money-colour.spec.ts --include src/app/ui/all-sources.spec.ts`
Expected: PASS — the one raw `<input>` is allowlisted with its reason (`every allowlist entry is justified` reads the comment), both buttons are `sb-button`, the radius is a token, the focus ring is `--accent` (never `--neg`).

Then: `cd frontend && npx tsc -p tsconfig.app.json --noEmit` — Expected: no output.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/workspaces/credit/cv-upload.ts frontend/src/app/workspaces/credit/cv-upload.component.scss frontend/src/app/workspaces/credit/cv-upload.spec.ts frontend/src/app/ui/primitives.spec.ts
git commit -m "feat(v275): CV upload control -- PDF picker, inline confirmation, progress" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-16c: The upload control in the Credit page's CV card

**Model:** sonnet — mounts a finished control in a finished card; the refresh path is already in the store.

**Files:**
- Modify: `frontend/src/app/workspaces/credit/credit.ts`
- Modify: `frontend/src/app/workspaces/credit/credit.spec.ts`

**Interfaces:**
- Consumes: V275-16b `CvUpload` (`sb-cv-upload`, output `uploaded`; `input.cv-file`, test ids `cv-upload`, `cv-confirm`); V275-16 `CreditStore.upload` (replaces `credit.cv`, so `cvSrc` and the preview change); V275-11c CV card (`cv-preview`, `cv-open`, `.cv-updated`, `.cv-none`, `preview` computed); V275-15d `CreditPage.toast`, `isAdmin`; `date` from `ui/format.ts`; `credit.spec.ts` helpers `mount`, `settle`, `q`, `text`, `FILLED`, `NO_CV`, `UPLOADED`.
- Produces: toast copy `CV_UPLOADED = 'CV uploaded'` exported from `credit.ts`; in the CV card, `sb-cv-upload` for the admin only (`mode="app"`), below the actions and date, or alone when there is no CV.

Spec v274 B2/B3: "No CV: 'No CV uploaded yet' (the admin sees the upload control instead)"; on success the "Updated" date changes, focus returns to the Upload control (V275-16b does that), and the preview reloads — the store swaps `credit.cv`, `cvSrc` carries the new `uploaded_at`, so the iframe gets a new URL; on a phone there is no iframe and the actions simply point at the new file. Viewers and the public never see Upload.

- [ ] **Step 1: Write the failing page tests**

In `frontend/src/app/workspaces/credit/credit.spec.ts`:

1. Add the imports:

```ts
import { date } from '../../ui/format';
```

and extend the `./credit` import with `CV_UPLOADED`.

2. Append at the end of the file:

```ts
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
```


- [ ] **Step 2: Run it to see it fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/credit/credit.spec.ts`
Expected: FAIL — `CV_UPLOADED` is not exported and there is no `cv-upload` in the CV card.

- [ ] **Step 3: Mount the control**

In `frontend/src/app/workspaces/credit/credit.ts`:

1. Add the import:

```ts
import { CvUpload } from './cv-upload';
```

2. After `export const CREDIT_SAVED = …;` add:

```ts
export const CV_UPLOADED = 'CV uploaded';
```

3. Replace `imports: [Async, Button, CreditEditForm, Page, Panel],` with:

```ts
  imports: [Async, Button, CreditEditForm, CvUpload, Page, Panel],
```

4. In the CV panel of the template, replace:

```html
                } @else {
                  <p class="cv-none">No CV uploaded yet</p>
                }
              </sb-panel>
```

with:

```html
                } @else if (!isAdmin()) {
                  <p class="cv-none">No CV uploaded yet</p>
                }
                @if (isAdmin()) {
                  <sb-cv-upload (uploaded)="onUploaded()" />
                }
              </sb-panel>
```

5. After `onSaved(): void { … }` add:

```ts
  /** The store already holds the new file's metadata: the date, the preview
   *  URL and the links follow from it. Focus is the control's own job. */
  protected onUploaded(): void {
    this.toast.show(CV_UPLOADED);
  }
```

- [ ] **Step 4: Run the page spec, the control's spec and the gates**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/credit/credit.spec.ts --include src/app/workspaces/credit/cv-upload.spec.ts`
Expected: PASS, `0 failed` — the V275-11c "says no CV has been uploaded" case mounts without a role, so it still sees `.cv-none`.

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/workspace-consistency.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/workspaces/credit/public-credit.spec.ts`
Expected: PASS — the public layout renders `mode="public"`, so it never mounts the upload control.

Then: `cd frontend && npx tsc -p tsconfig.app.json --noEmit` — Expected: no output.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/workspaces/credit/credit.ts frontend/src/app/workspaces/credit/credit.spec.ts
git commit -m "feat(v275): CV upload in the Credit page's CV card for the admin" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

# Phase G — Layout gate support

### Task V275-17: Layout-audit lib — sessions, route entries, the `--session` flag

**Model:** sonnet — pure, table-driven additions to a tested lib; no browser code.

**Files:**
- Modify: `frontend/scripts/layout-audit-lib.mjs`
- Modify: `frontend/scripts/layout-audit-lib.test.mjs`

**Interfaces:**
- Consumes: the existing lib (`ROUTES`, `FLAGS`, `DEFAULTS`, `parseArgs`, `ENTRY_RULES`, `defaultOutName`, `themeSuffix`).
- Produces (V275-17b wires them into the CLI and adds the `/credit` entries):
  - `SESSIONS = ['admin', 'viewer', 'anonymous']`; `parseArgs` takes `--session <one of SESSIONS>`, default `opts.session = 'admin'`, error `unknown session <value>`.
  - A `ROUTES` entry may be a route string or a frozen object `{ route, label?, click?, sessions? }` (`sessions` default `['admin']`). Helpers: `routeOf(entry): string`, `sessionsOf(entry): readonly string[]`, `clickOf(entry): string | null`, `auditKey(entry, session = 'admin'): string` (the label, else the route, plus ` [<session>]` unless admin), `routesFor(session, { midTransition = false } = {})` (entries visited by that session; a mid-transition run drops entries with a `click`), `AUDIT_KEYS` (every key any session can report), `visitedKeys(session): Set<string>`, `needsIds(entries): boolean` (some route has a `:placeholder`), `hasShell(session): boolean` (false for `anonymous`), `sessionProblem(opts): string | null`, `viewerCredentials(env): {username, password} | null` (from `AUDIT_VIEWER_USERNAME` / `AUDIT_VIEWER_PASSWORD`).
  - `defaultOutName(theme, midTransition, session = 'admin')` appends `-<session>` for non-admin runs.
  - Allow-list entries validate their `route` against `AUDIT_KEYS` (today identical to `ROUTES`).

Spec v274 B7 / "Widths and the layout gate" audits `/credit` logged out, as viewer and as admin (view and edit form); the audit has neither mode (brief T14e). This task adds the vocabulary only. ROUTES stays as it is — all strings, 37 — so the CLI, which V275-17b changes, keeps working after this commit.

- [ ] **Step 1: Write the failing lib tests**

In `frontend/scripts/layout-audit-lib.test.mjs`:

1. Add to the import list from `./layout-audit-lib.mjs` (on any line of it):

```js
  AUDIT_KEYS, SESSIONS, auditKey, clickOf, hasShell, needsIds, routeOf, routesFor, sessionProblem, sessionsOf, viewerCredentials, visitedKeys,
```

2. In `'validateAllow accepts a transition entry; defaultOutName keeps the runs apart'`, append:

```js
  assert.equal(defaultOutName('graphite', false, 'admin'), 'swingbot-layout-audit');
  assert.equal(defaultOutName('graphite', false, 'viewer'), 'swingbot-layout-audit-viewer');
  assert.equal(defaultOutName('navy', false, 'anonymous'), 'swingbot-layout-audit-navy-anonymous');
```

3. Append at the end of the file:

```js
// v275: the audit signs in as admin, as a viewer, or not at all (spec v274 B7).
describe('sessions (v275)', () => {
  const EDIT = Object.freeze({ route: '/credit', label: 'Credit — edit', click: '#edit', sessions: Object.freeze(['admin']) });
  const OPEN = Object.freeze({ route: '/credit', sessions: Object.freeze(['admin', 'viewer', 'anonymous']) });

  test('SESSIONS are the three ways in, admin first', () => {
    assert.deepEqual([...SESSIONS], ['admin', 'viewer', 'anonymous']);
  });

  test('a plain route string belongs to the admin and has no click', () => {
    assert.equal(routeOf('/risk'), '/risk');
    assert.deepEqual([...sessionsOf('/risk')], ['admin']);
    assert.equal(clickOf('/risk'), null);
  });

  test('an entry object carries its route, sessions and click', () => {
    assert.equal(routeOf(EDIT), '/credit');
    assert.deepEqual([...sessionsOf(EDIT)], ['admin']);
    assert.equal(clickOf(EDIT), '#edit');
    assert.deepEqual([...sessionsOf({ route: '/x' })], ['admin']);
    assert.equal(clickOf(OPEN), null);
  });

  test('auditKey: the label else the route, with the session named unless it is the admin', () => {
    assert.equal(auditKey('/risk'), '/risk');
    assert.equal(auditKey('/risk', 'admin'), '/risk');
    assert.equal(auditKey(EDIT), 'Credit — edit');
    assert.equal(auditKey(OPEN, 'viewer'), '/credit [viewer]');
    assert.equal(auditKey(OPEN, 'anonymous'), '/credit [anonymous]');
  });

  test('routesFor: the admin visits every entry; mid-transition drops click entries', () => {
    assert.deepEqual(routesFor('admin'), [...ROUTES]);
    assert.ok(routesFor('viewer').every((entry) => sessionsOf(entry).includes('viewer')));
    assert.ok(routesFor('admin', { midTransition: true }).every((entry) => clickOf(entry) === null));
  });

  test('AUDIT_KEYS and visitedKeys: every key a run can report, and the ones this session reports', () => {
    for (const route of ROUTES) assert.ok(AUDIT_KEYS.includes(auditKey(route)), auditKey(route));
    assert.deepEqual([...visitedKeys('admin')], ROUTES.map((entry) => auditKey(entry)));
    assert.ok([...visitedKeys('viewer')].every((key) => key.endsWith(' [viewer]')));
  });

  test('validateAllow checks the route against the keys a run can report', () => {
    assert.doesNotThrow(() => validateAllow([entry({ route: '/risk' })], TODAY));
    assert.throws(() => validateAllow([entry({ route: '/risk [guest]' })], TODAY), /unknown route \/risk \[guest\]/);
  });

  test('needsIds: only routes with a :placeholder need the API ids', () => {
    assert.equal(needsIds(routesFor('admin')), true);
    assert.equal(needsIds(['/risk', OPEN, EDIT]), false);
    assert.equal(needsIds(['/risk', '/trades/:id']), true);
    assert.equal(needsIds(['/watchlist/:symbol', '/watchlist/:symbol']), true);
  });

  test('hasShell: the logged-out page has no rail, dock or profile menu to judge', () => {
    assert.equal(hasShell('admin'), true);
    assert.equal(hasShell('viewer'), true);
    assert.equal(hasShell('anonymous'), false);
  });

  test('parseArgs: --session defaults to admin, takes the three, refuses anything else', () => {
    assert.equal(parseArgs([]).session, 'admin');
    for (const session of SESSIONS) assert.equal(parseArgs(['--session', session]).session, session);
    assert.throws(() => parseArgs(['--session', 'guest']), /unknown session guest/);
    assert.throws(() => parseArgs(['--session']), /incomplete flag --session/);
  });

  test('sessionProblem: a viewer or logged-out run never mid-transitions, prunes or opens', () => {
    assert.equal(sessionProblem(parseArgs(['--prune', '--mid-transition'])), null);
    assert.equal(sessionProblem(parseArgs(['--session', 'viewer'])), null);
    assert.match(sessionProblem(parseArgs(['--session', 'viewer', '--mid-transition'])), /--mid-transition needs --session admin/);
    assert.match(sessionProblem(parseArgs(['--session', 'anonymous', '--prune'])), /--prune needs --session admin/);
    assert.match(sessionProblem(parseArgs(['--session', 'anonymous', '--open', 'dialog'])), /--open needs --session admin/);
  });

  test('viewerCredentials: both variables or nothing', () => {
    assert.deepEqual(viewerCredentials({ AUDIT_VIEWER_USERNAME: 'v', AUDIT_VIEWER_PASSWORD: 'p' }), { username: 'v', password: 'p' });
    assert.equal(viewerCredentials({ AUDIT_VIEWER_USERNAME: 'v' }), null);
    assert.equal(viewerCredentials({ AUDIT_VIEWER_PASSWORD: 'p' }), null);
    assert.equal(viewerCredentials({}), null);
  });
});
```

(`needsIds(routesFor('admin'))` is true because ROUTES holds `/trades/:id`. `needsIds` must not reuse the lib's `PLACEHOLDER` regex: it carries the `g` flag, whose `lastIndex` makes back-to-back `.test` calls disagree — the duplicated `:symbol` case pins that.)

- [ ] **Step 2: Run the lib tests to see them fail**

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: FAIL — `SESSIONS`, `auditKey` and the other names are not exported.

- [ ] **Step 3: Add the vocabulary**

In `frontend/scripts/layout-audit-lib.mjs`:

1. Append to the ROUTES doc comment (before its closing `*/`): `An entry is the route string, or a frozen { route, label?, click?, sessions? } (v275): \`label\` names a second visit of the same route, \`click\` is pressed before measuring, \`sessions\` (default admin only) says which --session runs visit it.`

2. Directly after the ROUTES array, add:

```js
/** v275 (spec v274 B7): who the audit signs in as. */
export const SESSIONS = Object.freeze(['admin', 'viewer', 'anonymous']);
const ADMIN_ONLY = Object.freeze(['admin']);

export const routeOf = (entry) => (typeof entry === 'string' ? entry : entry.route);
export const sessionsOf = (entry) => (typeof entry === 'string' ? ADMIN_ONLY : entry.sessions ?? ADMIN_ONLY);
export const clickOf = (entry) => (typeof entry === 'string' ? null : entry.click ?? null);

/** The name a finding (and an allow-list entry) carries: the label, else the
 *  route, plus the session when it is not the admin. */
export function auditKey(entry, session = 'admin') {
  const base = typeof entry === 'string' ? entry : entry.label ?? entry.route;
  return session === 'admin' ? base : `${base} [${session}]`;
}

/** The entries a run visits. A mid-transition run measures the route's
 *  cross-fade, which a click entry would only repeat. */
export function routesFor(session, { midTransition = false } = {}) {
  return ROUTES.filter((entry) => sessionsOf(entry).includes(session) && !(midTransition && clickOf(entry)));
}

/** Every key any run can report: what an allow-list entry may name. */
export const AUDIT_KEYS = Object.freeze(SESSIONS.flatMap((session) => routesFor(session).map((entry) => auditKey(entry, session))));

export const visitedKeys = (session) => new Set(routesFor(session).map((entry) => auditKey(entry, session)));

/** Not the global PLACEHOLDER below: a /g regex keeps lastIndex between .test calls. */
const HAS_PLACEHOLDER = /:(id|plan|symbol|date)\b/;
export const needsIds = (entries) => entries.some((entry) => HAS_PLACEHOLDER.test(routeOf(entry)));

/** The rail, live dock and profile menu are the shell's; the logged-out page has none. */
export const hasShell = (session) => session !== 'anonymous';

/** A viewer or logged-out run visits a subset of the routes: it cannot prune
 *  (every other entry would look stale), and the mid-transition and open
 *  probes are written for the admin's pages. */
export function sessionProblem(opts) {
  if (opts.session === 'admin') return null;
  if (opts.midTransition) return '--mid-transition needs --session admin';
  if (opts.prune) return '--prune needs --session admin (other sessions visit a subset of the routes)';
  return opts.open.length ? '--open needs --session admin' : null;
}

/** The viewer account for --session viewer, from the environment (the CLI
 *  loads .env into it first). Never printed. */
export function viewerCredentials(env) {
  const { AUDIT_VIEWER_USERNAME: username, AUDIT_VIEWER_PASSWORD: password } = env;
  return username && password ? { username, password } : null;
}
```

3. Replace the `defaultOutName` line with:

```js
export const defaultOutName = (theme, midTransition, session = 'admin') =>
  `swingbot-layout-audit${themeSuffix(theme)}${midTransition ? '-mid' : ''}${session === 'admin' ? '' : `-${session}`}`;
```

4. In `DEFAULTS`, add `session: 'admin'` after `theme: 'graphite'`.

5. In `FLAGS`, after the `'--theme'` entry, add:

```js
  '--session': (opts, value) => {
    if (!SESSIONS.includes(value)) throw new Error(`unknown session ${value}`);
    opts.session = value;
  },
```

6. In `ENTRY_RULES`, replace the first rule with:

```js
  [(e) => AUDIT_KEYS.includes(e.route), (e) => `unknown route ${e.route}`],
```

- [ ] **Step 4: Run the lib tests to see them pass**

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: PASS, `fail 0` — the existing ROUTES, parseArgs and allow-list tests unchanged (ROUTES is still 37 strings; `--session` is new, so `parseArgs([])` gains a key no existing test enumerates).

Run: `node --check frontend/scripts/layout-audit.mjs`
Expected: no output — the CLI is untouched and still imports only names that exist.

- [ ] **Step 5: Commit**

```bash
git add frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit-lib.test.mjs
git commit -m "feat(v275): layout-audit lib -- sessions, route entries and the --session flag" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-17b: Layout-audit CLI — session gates, `/credit` and its edit form

**Model:** sonnet — wires the V275-17 helpers into the Playwright CLI and adds two route entries; admin runs keep their behaviour.

**Files:**
- Modify: `frontend/scripts/layout-audit-lib.mjs`
- Modify: `frontend/scripts/layout-audit-lib.test.mjs`
- Modify: `frontend/scripts/layout-audit.mjs`
- Modify: `frontend/scripts/layout-audit.allow.json` (the `$comment` only)

**Interfaces:**
- Consumes: V275-17 `SESSIONS`, `routeOf`, `sessionsOf`, `clickOf`, `auditKey`, `routesFor`, `AUDIT_KEYS`, `visitedKeys`, `needsIds`, `hasShell`, `sessionProblem`, `viewerCredentials`, `defaultOutName(theme, midTransition, session)`; CLI internals `withContext`, `signedIn`, `signInFromEnv`, `requireSession`, `auditFrozen`, `auditMid`, `auditWidth`, `report`, `setUp`, `main`, `CannotRun`, `PROFILE`, `ENV_FILE`; page test ids `credit-edit`, `credit-add-details` (V275-15d).
- Produces (V275-20 runs it):
  - ROUTES gains `Object.freeze({ route: '/credit', sessions: ['admin', 'viewer', 'anonymous'] })` and `Object.freeze({ route: '/credit', label: 'Credit — edit', click: CREDIT_EDIT_CLICK, sessions: ['admin'] })`, directly before `'/ui'`: **37 → 39**. `export const CREDIT_EDIT_CLICK = '[data-testid="credit-edit"], [data-testid="credit-add-details"]'` (Edit on a filled profile, Add your details on an empty one — both open the same form).
  - CLI `--session admin|viewer|anonymous` (default `admin`): `viewer` signs in on its own profile (`<PROFILE>-viewer`) with env `AUDIT_VIEWER_USERNAME` / `AUDIT_VIEWER_PASSWORD` (process env, else `.env`; never printed); `anonymous` runs on a fresh empty profile per width and stops (exit 2) if it finds a session. Findings carry `route: auditKey(entry, session)` (`/credit`, `Credit — edit`, `/credit [viewer]`, `/credit [anonymous]`); `audit.json` gains `session`; default out dir `<tmp>/swingbot-layout-audit[-navy][-mid][-<session>]`.

Spec v274 B7: `/credit` logged out, as viewer, as admin (view **and** edit form) at 390, 768, 1440 and 1023/1024. The rail, live dock and profile menu are the shell's, so a logged-out run skips those three checks and runs every other. A non-admin run visits a subset of the routes, so it judges only allow-list entries for the keys it visited and never prunes (V275-17's `sessionProblem` refuses `--prune`, `--open`, `--mid-transition`).

- [ ] **Step 1: Write the failing lib tests**

In `frontend/scripts/layout-audit-lib.test.mjs`:

1. Add `CREDIT_EDIT_CLICK,` to the import list from `./layout-audit-lib.mjs`.

2. Rename the test `'ROUTES visits every destination, section and tab once, on the v202 paths only (37)'` to end `(39)` and make its first three assertions:

```js
  assert.equal(ROUTES.length, 39);
  assert.equal(new Set(ROUTES.map((entry) => auditKey(entry))).size, ROUTES.length);
  assert.ok(ROUTES.every((entry) => routeOf(entry).startsWith('/')));
```

Its two old-name filters run over `ROUTES.map(routeOf)` (`ROUTES.map(routeOf).filter((route) => old.test(route))`, likewise for `startsWith('/trades/calendar')`); its `.includes(...)` loops stay (those routes are strings).

3. In `'transitionFrom: every route is entered from a different path, …'`, replace `for (const route of ROUTES)` with `for (const route of ROUTES.map(routeOf))`.

4. Append inside `describe('sessions (v275)', …)`:

```js
  test('/credit is visited by every session; its edit form by the admin only, opened by Edit or Add your details', () => {
    const credit = ROUTES.filter((entry) => routeOf(entry) === '/credit');
    assert.equal(credit.length, 2);
    assert.deepEqual([...sessionsOf(credit[0])], ['admin', 'viewer', 'anonymous']);
    assert.equal(clickOf(credit[0]), null);
    assert.equal(auditKey(credit[1]), 'Credit — edit');
    assert.deepEqual([...sessionsOf(credit[1])], ['admin']);
    assert.equal(clickOf(credit[1]), CREDIT_EDIT_CLICK);
    assert.equal(CREDIT_EDIT_CLICK, '[data-testid="credit-edit"], [data-testid="credit-add-details"]');
    assert.equal(ROUTES[ROUTES.indexOf(credit[1]) + 1], '/ui');
  });

  test('the viewer and logged-out runs visit /credit only; mid-transition skips the edit form', () => {
    assert.equal(routesFor('admin').length, 39);
    assert.deepEqual(routesFor('viewer').map(routeOf), ['/credit']);
    assert.deepEqual(routesFor('anonymous').map(routeOf), ['/credit']);
    assert.equal(routesFor('admin', { midTransition: true }).length, 38);
    assert.equal(needsIds(routesFor('viewer')), false);
    assert.equal(needsIds(routesFor('anonymous')), false);
  });

  test('the keys a run reports for /credit, and what the allow-list accepts', () => {
    assert.equal(AUDIT_KEYS.length, 41);
    assert.deepEqual([...visitedKeys('viewer')], ['/credit [viewer]']);
    assert.deepEqual([...visitedKeys('anonymous')], ['/credit [anonymous]']);
    assert.ok(visitedKeys('admin').has('Credit — edit'));
    assert.ok(!visitedKeys('admin').has('/credit [viewer]'));
    for (const route of ['/credit', 'Credit — edit', '/credit [viewer]', '/credit [anonymous]']) {
      assert.doesNotThrow(() => validateAllow([entry({ route })], TODAY), route);
    }
    assert.throws(() => validateAllow([entry({ route: '/credit [guest]' })], TODAY), /unknown route/);
  });
```

- [ ] **Step 2: Run the lib tests to see them fail**

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: FAIL — `CREDIT_EDIT_CLICK` is not exported and `ROUTES.length` is 37.

- [ ] **Step 3: Add the two entries**

In `frontend/scripts/layout-audit-lib.mjs`:

1. In the ROUTES doc comment, make the count `(39)` (it reads `(35)` today, `(37)` after Plan A).

2. Directly above `export const ROUTES`, add:

```js
/** v275: what opens the Credit page's edit form -- Edit on a filled profile,
 *  Add your details on an empty one. */
export const CREDIT_EDIT_CLICK = '[data-testid="credit-edit"], [data-testid="credit-add-details"]';
```

3. In the ROUTES array, directly before `'/ui',`, add:

```js
  Object.freeze({ route: '/credit', sessions: Object.freeze(['admin', 'viewer', 'anonymous']) }),
  Object.freeze({ route: '/credit', label: 'Credit — edit', click: CREDIT_EDIT_CLICK, sessions: Object.freeze(['admin']) }),
```

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs` — Expected: PASS, `fail 0`.

- [ ] **Step 4: Teach the CLI the sessions**

In `frontend/scripts/layout-audit.mjs`:

1. Replace `import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';` with `import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';`, and add `auditKey, clickOf, hasShell, needsIds, routeOf, routesFor, sessionProblem, viewerCredentials, visitedKeys,` to the `./layout-audit-lib.mjs` import list.

2. Directly after `const ENV_FILE = …;` add:

```js
/** v275: each session keeps its own cookies. The viewer has a profile of its
 *  own; a logged-out run starts from an empty one every time. */
const PROFILES = Object.freeze({
  admin: () => PROFILE,
  viewer: () => `${PROFILE}-viewer`,
  anonymous: () => mkdtempSync(join(tmpdir(), 'swingbot-audit-anonymous-')),
});
```

3. In `withContext`, replace the line `const context = await chromium.launchPersistentContext(PROFILE, {` with these two lines:

```js
  const profile = PROFILES[opts.session]();
  const context = await chromium.launchPersistentContext(profile, {
```

and replace the body of its `finally { … }` (today `await context.close();`) with:

```js
    await context.close();
    if (opts.session === 'anonymous') rmSync(profile, { recursive: true, force: true });
```

4. Replace `signedIn`, `signInFromEnv` and `requireSession` with:

```js
/** The signed-in role, or null when the browser has no session. A server
 *  whose session answer has no role counts as admin. */
async function sessionRole(page, base) {
  return page.evaluate(async (url) => {
    const res = await fetch(url, { credentials: 'include' });
    if (!res.ok) return null;
    const body = await res.json();
    return body.authenticated === true ? body.role ?? 'admin' : null;
  }, `${base}/api/v1/session`).catch(() => null);
}

/** One POST (the login limiter counts failures); the values stay in this process. */
async function postSession(page, base, credentials) {
  return page.evaluate(async ({ url, body }) => (await fetch(url, {
    method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })).ok, { url: `${base}/api/v1/session`, body: credentials }).catch(() => false);
}

function loadEnv() {
  try {
    process.loadEnvFile(ENV_FILE);
  } catch {
    // no .env: the process environment is all there is
  }
}

async function requireAdmin(page, base) {
  if (await sessionRole(page, base) === 'admin') return;
  loadEnv();
  const { ADMIN_USERNAME: username, ADMIN_PASSWORD: password } = process.env;
  if (username && password && await postSession(page, base, { username, password }) && await sessionRole(page, base) === 'admin') return;
  throw new CannotRun(`not signed in at ${base}: run \`node frontend/scripts/browse.mjs login --base ${base}\` once, then re-run`);
}

async function requireViewer(page, base) {
  if (await sessionRole(page, base) === 'viewer') return;
  loadEnv();
  const credentials = viewerCredentials(process.env);
  if (!credentials) throw new CannotRun('--session viewer needs AUDIT_VIEWER_USERNAME and AUDIT_VIEWER_PASSWORD (environment or .env)');
  if (await postSession(page, base, credentials) && await sessionRole(page, base) === 'viewer') return;
  throw new CannotRun(`could not sign in as a viewer at ${base}: the AUDIT_VIEWER_* account must exist with the viewer role`);
}

async function requireAnonymous(page, base) {
  if (await sessionRole(page, base) !== null) throw new CannotRun(`--session anonymous found a signed-in session at ${base}`);
}

const SESSION_GATES = Object.freeze({ admin: requireAdmin, viewer: requireViewer, anonymous: requireAnonymous });

async function requireSession(page, opts) {
  await page.goto(opts.base, { waitUntil: 'domcontentloaded' });
  await SESSION_GATES[opts.session](page, opts.base);
}
```

5. Directly above `auditFrozen`, add:

```js
/** v275: a ROUTES entry's `click` (the Credit edit form), pressed once the page settled. */
async function pressFirst(page, selector, key, width, opts) {
  if (!selector) return;
  const target = page.locator(selector).first();
  await target.waitFor({ timeout: 10_000 }).catch(() => {
    throw new CannotRun(`${key} @${width}: nothing matches ${selector}`);
  });
  await target.click();
  await page.waitForTimeout(opts.settle);
}
```

6. In `auditFrozen`, replace everything from its signature down to and including the `screenshot(…)` call with:

```js
async function auditFrozen(page, entry, width, opts, limits) {
  const route = routeOf(entry);
  const key = auditKey(entry, opts.session);
  await page.goto(`${opts.base}${resolveRoute(route, opts.ids)}`, { waitUntil: 'load' });
  await page.waitForFunction(ready, null, { timeout: 30_000 })
    .catch(() => console.error(`still loading after 30s: ${key} @${width}`));
  await page.waitForTimeout(opts.settle);
  await pressFirst(page, clickOf(entry), key, width, opts);
  const frozen = await page.evaluate(freezeAnimations, freezeAction.toString());
  const raw = await page.evaluate(auditPage, { ...limits, hiddenSrc: isVisuallyHidden.toString(), geometrySrc: vcenterGeometry.toString() });
  await screenshot(page, join(opts.out, `${slug(key)}@${width}${themeSuffix(opts.theme)}.png`), width);
```

replace its lines from `const hints = …` through `const opens = …` with:

```js
  const hints = await auditHints(page, width);
  const shell = hasShell(opts.session);
  const rails = shell ? await auditRailLabels(page, width) : [];
  const mask = await page.addStyleTag({ content: TOASTS_OFF_CSS });
  const docks = shell ? await auditDock(page, width) : [];
  await mask.evaluate((el) => el.remove());
  const first = routeOf(ROUTES[0]);
  const menus = shell && width <= PROFILE_MENU_MAX_WIDTH && route === first && !clickOf(entry) ? await auditProfileMenu(page, width, opts) : [];
  const opens = opts.open.length ? await auditOpen(page, route, width, opts) : [];
```

and in its last `console.error`, replace `${route} @${width}` with `${key} @${width}`.

7. In `auditMid`, replace `async function auditMid(page, route, width, opts, limits) {` with:

```js
async function auditMid(page, entry, width, opts, limits) {
  const route = routeOf(entry);
```

8. Replace `auditWidth` with:

```js
async function auditWidth(width, opts) {
  return withContext(width, opts, async (page) => {
    await requireSession(page, opts);
    const limits = { touch: width <= TOUCH_MAX_WIDTH, minTap: MIN_TAP_PX, minText: MIN_TEXT_PX, maxBaseline: MAX_BASELINE_OFFSET_PX, maxCenter: MAX_CENTER_OFFSET_PX };
    const visit = opts.midTransition ? auditMid : auditFrozen;
    const findings = [];
    for (const [index, entry] of routesFor(opts.session, opts).entries()) {
      const raw = await visit(page, entry, width, opts, limits);
      if (index === 0) await checkTheme(page, opts, width);
      findings.push(...raw.map((f) => ({ route: auditKey(entry, opts.session), width, ...f })));
    }
    if (opts.midTransition) findings.push(...(await auditMotionCases(page, width, opts, limits)));
    return findings;
  });
}
```

9. In `report`, replace `(${opts.theme}${opts.midTransition ? ', mid-transition' : ''})` with `(${opts.theme}, ${opts.session}${opts.midTransition ? ', mid-transition' : ''})`.

10. In `setUp`, directly after the `parseArgs` try/catch, add:

```js
  const problem = sessionProblem(opts);
  if (problem) throw new CannotRun(problem);
```

and replace `defaultOutName(opts.theme, opts.midTransition)` with `defaultOutName(opts.theme, opts.midTransition, opts.session)`.

11. In `main`, replace the block from `opts.ids = await withContext(…` through the `ROUTES.forEach(…)` try/catch with:

```js
  const entries = routesFor(opts.session, opts);
  opts.ids = needsIds(entries)
    ? await withContext(1440, opts, async (page) => {
      await requireSession(page, opts);
      return resolveIds(page, opts.base);
    })
    : {};
  try {
    entries.forEach((entry) => resolveRoute(routeOf(entry), opts.ids));
  } catch (error) {
    throw new CannotRun(error.message);
  }
```

then put `const visited = visitedKeys(opts.session);` on the line above the `classify(…)` call and replace its allow filter `doc.entries.filter((entry) => inScope(entry, opts.widths, runChecks(opts.midTransition)))` with `doc.entries.filter((entry) => visited.has(entry.route) && inScope(entry, opts.widths, runChecks(opts.midTransition)))`; add `session: opts.session,` after `theme: opts.theme,` in the `audit.json` object.

12. Header comment: add `[--session admin|viewer|anonymous]` on the line after the `[--open detail,dialog,fullscreen]` usage line, and directly after the "Sign in once …" paragraph add:

```
 * `--session viewer` (v275) signs in on its own profile as AUDIT_VIEWER_USERNAME / AUDIT_VIEWER_PASSWORD
 * (environment, else .env; never printed); `--session anonymous` runs on a fresh empty profile and stops
 * if it finds a session. Both visit only the ROUTES entries whose `sessions` name them (today /credit),
 * skip the rail, dock and profile-menu checks when logged out, report keys such as `/credit [viewer]`,
 * write to <tmp>/swingbot-layout-audit-<session>, and refuse --prune, --open and --mid-transition.
```

13. In `frontend/scripts/layout-audit.allow.json`, in `$comment`, replace `route (a ROUTES template from layout-audit-lib.mjs, e.g. /trades/:id)` with `route (a ROUTES template from layout-audit-lib.mjs, e.g. /trades/:id; a labelled entry's label, e.g. Credit — edit; a viewer or logged-out run adds [viewer] or [anonymous], e.g. /credit [anonymous])`.

- [ ] **Step 5: Run the checks**

Run: `node --test frontend/scripts/layout-audit-lib.test.mjs`
Expected: PASS, `fail 0`.

Run: `node --check frontend/scripts/layout-audit.mjs`
Expected: no output.

Run: `node frontend/scripts/layout-audit.mjs --session viewer --prune`
Expected: `cannot run: --prune needs --session admin (other sessions visit a subset of the routes)`, exit code 2 — refused before a browser starts.

Run: `node -e "JSON.parse(require('fs').readFileSync('frontend/scripts/layout-audit.allow.json','utf8'))"`
Expected: no output.

The live runs at 390/768/1440 and 1023/1024 for the three sessions are V275-20's (they need the merged page and a viewer account).

- [ ] **Step 6: Commit**

```bash
git add frontend/scripts/layout-audit-lib.mjs frontend/scripts/layout-audit-lib.test.mjs frontend/scripts/layout-audit.mjs frontend/scripts/layout-audit.allow.json
git commit -m "feat(v275): layout audit --session admin|viewer|anonymous, /credit and its edit form" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

