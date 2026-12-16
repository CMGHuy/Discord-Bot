# v275 — Credit page (v274 Plan B): part 5 — edit form, CV upload, layout-audit sessions

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-15-v274-credit-page-and-guide-nav-design.md](../specs/2026-12-15-v274-credit-page-and-guide-nav-design.md) — B2, B3, B6, B7, "Widths and the layout gate".
**Index:** [2026-12-15-v275-credit-page_0-index.md](2026-12-15-v275-credit-page_0-index.md) — Global Constraints, Parallelisation, the task ledger and `## Handoff` apply to every task here.

Interfaces this part consumes, all written in earlier parts: `CreditStore` (`credit`, `loading`, `error`, `isEmpty`, `cvSrc`, `load()`) and `isEmptyCredit` (V275-11, `stores/credit.store.ts`); `ApiClient.saveCredit`, `ApiClient.uploadCv`, `ApiError.field`, `CvUploadEvent`, `CreditProfileInput`, `CV_MAX_BYTES` (V275-9); `TextInput.error`/`focus()` and `TextArea` (`sb-textarea`) (V275-10, `ui/form-controls.ts`); `RATE_LIMITED` (V275-11, `workspaces/credit/credit-links.ts`); `CreditPage` with `.credit-about`, `.cv-actions`, test ids `credit-identity`, `credit-contact`, `credit-cv`, `cv-preview`, `cv-open`, and the `credit.spec.ts` helpers `start()`, `mount()`, `settle()`, `q()`, `text()`, `EMPTY`, `FILLED`, `UPLOADED`, `NO_CV` (V275-11b/11c); the `credit` route and the rail entry (V275-13/-14).

# Phase E — Admin editing

### Task V275-15: `CreditStore.save` and the save-problem mapping

**Model:** sonnet — one store method and a pure mapping against fixed contracts.

**Files:**
- Modify: `frontend/src/app/stores/credit.store.ts`
- Modify: `frontend/src/app/stores/credit.store.spec.ts`

**Interfaces:**
- Consumes: V275-9 `ApiClient.saveCredit(body: CreditProfileInput): Observable<Credit>` (sends `skipRouteRefresh`), `ApiError.field: string | null`, model `CreditProfileInput`; V275-11 `CreditStore` and `RATE_LIMITED` from `workspaces/credit/credit-links.ts`.
- Produces (V275-15b/15c/15d rely on these):
  - `CreditStore` state `saving: boolean` (initial `false`), `fieldError: FieldProblem | null` (initial `null`); `save(input: CreditProfileInput): Promise<boolean>` — `true` once the server's answer replaced `credit`, `false` with `fieldError` set; `clearFieldError(): void`.
  - Exports from `stores/credit.store.ts`: `interface FieldProblem { field: string; message: string }`, `FORM_FIELD = 'form'`, `SAVE_FAILED = "Couldn't save — try again"`, `saveProblem(error: unknown): FieldProblem`.

The server answers one problem at a time (`credit_rules.validate_profile`, V275-6) as `{"error": {"code": "invalid", "message", "field"}}`, `field` one of `name|headline|location|bio|email|phone|links|links.<i>.label|links.<i>.url` or the unknown key itself; `errorInterceptor` (V275-9) puts that `field` on `ApiError.field`. A problem that names no input lands on `FORM_FIELD`.

- [ ] **Step 1: Write the failing store tests**

In `frontend/src/app/stores/credit.store.spec.ts`, replace the import from `./credit.store` with:

```ts
import { CreditStore, FORM_FIELD, SAVE_FAILED, isEmptyCredit, saveProblem } from './credit.store';
```

replace the `../api/models` import with the first line below and add the other two:

```ts
import { Credit, CreditProfileInput } from '../api/models';
import { ApiError } from '../api/api-error';
import { RATE_LIMITED } from '../workspaces/credit/credit-links';
```

Append, inside the existing `describe('CreditStore', …)` block (it already has `store`, `backend`, `URL`, `FILLED`, `failure`):

```ts
  const INPUT: CreditProfileInput = {
    name: 'Ada Example', headline: null, location: null, bio: null, email: 'ada@example.com', phone: null,
    links: [{ label: 'GitHub', url: 'https://github.com/ada' }],
  };

  function loaded(): void {
    store.load();
    backend.expectOne(URL).flush(FILLED);
  }

  it('saves: PUT with the input, saving while in flight, then the answer replaces the profile', async () => {
    loaded();
    const done = store.save(INPUT);
    expect(store.saving()).toBe(true);
    const req = backend.expectOne({ method: 'PUT', url: URL });
    expect(req.request.body).toEqual(INPUT);
    const answer = { ...FILLED, ...INPUT };
    req.flush(answer);
    expect(await done).toBe(true);
    expect(store.saving()).toBe(false);
    expect(store.credit()).toEqual(answer);
    expect(store.fieldError()).toBeNull();
  });

  it('keeps the profile and names the field the server refused', async () => {
    loaded();
    const done = store.save(INPUT);
    backend.expectOne({ method: 'PUT', url: URL }).flush(
      { error: { code: 'invalid', message: 'Enter a valid email address', field: 'email' } },
      { status: 400, statusText: 'Bad Request' },
    );
    expect(await done).toBe(false);
    expect(store.saving()).toBe(false);
    expect(store.credit()).toEqual(FILLED);
    expect(store.fieldError()).toEqual({ field: 'email', message: 'Enter a valid email address' });
  });

  it('clears the last problem when a new save starts, and on request', async () => {
    loaded();
    const first = store.save(INPUT);
    backend.expectOne({ method: 'PUT', url: URL }).flush(...failure('unavailable', 503));
    await first;
    expect(store.fieldError()).not.toBeNull();
    const second = store.save(INPUT);
    expect(store.fieldError()).toBeNull();
    backend.expectOne({ method: 'PUT', url: URL }).flush(...failure('unavailable', 503));
    await second;
    store.clearFieldError();
    expect(store.fieldError()).toBeNull();
  });
```

and append at the end of the file:

```ts
describe('saveProblem (spec v274 B3: the server error, shown inline per field)', () => {
  it('keeps the field and message of a validation error', () => {
    expect(saveProblem(new ApiError('invalid', 400, 'Too long', 'links.2.url')))
      .toEqual({ field: 'links.2.url', message: 'Too long' });
  });

  it('puts a validation error with no field on the form', () => {
    expect(saveProblem(new ApiError('invalid', 400, 'Body must be an object')))
      .toEqual({ field: FORM_FIELD, message: 'Body must be an object' });
  });

  it('names the request budget on a 429', () => {
    expect(saveProblem(new ApiError('rate_limited', 429, 'slow down'))).toEqual({ field: FORM_FIELD, message: RATE_LIMITED });
  });

  it.each([
    ['a server failure', new ApiError('unavailable', 503, 'down')],
    ['a lost session', new ApiError('auth', 401, 'Sign in')],
    ['something that is not an ApiError', new Error('boom')],
  ])('words %s as one could-not-save line', (_case, error) => {
    expect(saveProblem(error)).toEqual({ field: FORM_FIELD, message: SAVE_FAILED });
  });
});
```

- [ ] **Step 2: Run the spec to see it fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/stores/credit.store.spec.ts`
Expected: FAIL — `saveProblem`, `FORM_FIELD` and `SAVE_FAILED` are not exported; `store.save` is not a function.

- [ ] **Step 3: Add `save` to the store**

In `frontend/src/app/stores/credit.store.ts`:

1. Replace the `rxjs` and `../api/models` imports, and add the `credit-links` one:

```ts
import { Subscription, firstValueFrom } from 'rxjs';
```

```ts
import { CREDIT_CV_URL, Credit, CreditProfileInput } from '../api/models';
import { RATE_LIMITED } from '../workspaces/credit/credit-links';
```

The store reads the 429 copy from the page's helpers so that wording exists once; the store is provided by `CreditPage` and used nowhere else.

2. Replace `interface CreditSlice { … }` with:

```ts
/** A refused save: the input the server named, or FORM_FIELD for a problem
 *  that belongs to no single input. */
export interface FieldProblem {
  field: string;
  message: string;
}

export const FORM_FIELD = 'form';
export const SAVE_FAILED = "Couldn't save — try again";

interface CreditSlice {
  credit: Credit | null;
  loading: boolean;
  error: ApiError | null;
  saving: boolean;
  fieldError: FieldProblem | null;
}

/** Spec v274 B3: the server's validation message goes under its input; the
 *  request budget is named; anything else is one could-not-save line (the
 *  form keeps what was typed either way). */
export function saveProblem(error: unknown): FieldProblem {
  if (!(error instanceof ApiError)) return { field: FORM_FIELD, message: SAVE_FAILED };
  if (error.status === 429 || error.code === 'rate_limited') return { field: FORM_FIELD, message: RATE_LIMITED };
  if (error.code === 'invalid') return { field: error.field ?? FORM_FIELD, message: error.message };
  return { field: FORM_FIELD, message: SAVE_FAILED };
}
```

3. Replace the `withState<CreditSlice>({ … })` line with:

```ts
  withState<CreditSlice>({ credit: null, loading: false, error: null, saving: false, fieldError: null }),
```

4. In `withMethods`, after `load(): void { … },` add:

```ts
      /** The admin's Save. The answer is the whole stored profile, CV
       *  metadata included, so it replaces `credit` as it stands. */
      async save(input: CreditProfileInput): Promise<boolean> {
        patchState(store, { saving: true, fieldError: null });
        try {
          const credit = await firstValueFrom(api.saveCredit(input));
          patchState(store, { credit, saving: false });
          return true;
        } catch (error: unknown) {
          patchState(store, { saving: false, fieldError: saveProblem(error) });
          return false;
        }
      },

      clearFieldError(): void {
        patchState(store, { fieldError: null });
      },
```

5. In the store's doc comment, replace `the admin's own writes (V275-15/-16)` with `the admin's own writes (save, V275-15; upload, V275-16)`.

- [ ] **Step 4: Run the spec to see it pass**

Run: `cd frontend && npx ng test --watch=false --include src/app/stores/credit.store.spec.ts`
Expected: PASS, `0 failed` (the V275-11 cases included).

Then: `cd frontend && npx tsc -p tsconfig.app.json --noEmit` — Expected: no output.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/stores/credit.store.ts frontend/src/app/stores/credit.store.spec.ts
git commit -m "feat(v275): CreditStore.save with the server's field problem kept for the form" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-15b: `sb-credit-edit-form` — fields, Save and Cancel, inline errors, focus

**Model:** sonnet — a new form component on fixed store and control contracts.

**Files:**
- Create: `frontend/src/app/workspaces/credit/credit-edit-form.ts`
- Create: `frontend/src/app/workspaces/credit/credit-edit-form.component.scss`
- Create: `frontend/src/app/workspaces/credit/credit-edit-form.spec.ts`

**Interfaces:**
- Consumes: V275-15 `CreditStore.save`, `saving`, `fieldError`, `clearFieldError`, `FieldProblem`; V275-10 `TextInput` (`error` input, `focus()`), `TextArea` (`sb-textarea`: `value`, `label`, `name`, `rows`, `maxlength`, `error`, `focus()`); V275-9 models `Credit`, `CreditProfileInput`; existing `Button` (`button[sb-button]`, inputs `variant`, `disabled`, `loading`) from `ui/button.ts`.
- Produces (V275-15c extends it, V275-15d mounts it):
  - `CreditEditForm`, selector `sb-credit-edit-form`, `credit = input.required<Credit>()`, outputs `saved = output<void>()`, `cancelled = output<void>()`. It injects the page's `CreditStore` (no provider of its own), focuses Name once rendered, and after a refused Save focuses the field the server named.
  - Test ids `credit-edit-form` (the `<form>`), `credit-save`, `credit-cancel`; classes `.edit-fields`, `.form-error` (`role="alert"`), `.edit-actions`.
  - Private members V275-15c edits: `problem` (computed `FieldProblem | null`), `NAMED_FIELDS`, `toInput()`, `controlFor(field)`.
  - `credit-edit-form.spec.ts` helpers V275-15c reuses: `mount(credit?)`, `settle()`, `q()`, `all()`, `field(name)`, `type(input, value)`, `submitAnd(answer)`, `CREDIT`.

This task edits the six text fields; the profile's links are sent back unchanged. V275-15c adds the link rows.

- [ ] **Step 1: Write the failing form tests**

Create `frontend/src/app/workspaces/credit/credit-edit-form.spec.ts`:

```ts
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, describe, expect, it } from 'vitest';

import { errorInterceptor } from '../../api/interceptors';
import { Credit } from '../../api/models';
import { CreditStore } from '../../stores/credit.store';
import { componentCss, ruleBody } from '../../ui/testing/component-css';
import { CreditEditForm } from './credit-edit-form';

const URL = '/api/v1/credit';
const CREDIT: Credit = {
  name: 'Ada Example', headline: 'Quant developer', location: null, bio: 'Line one\nLine two',
  email: 'ada@example.com', phone: null,
  links: [{ label: 'GitHub', url: 'https://github.com/ada' }],
  updated_at: '2026-12-15T09:00:00+00:00',
  cv: { has_cv: false, uploaded_at: null, size_bytes: null },
};

let fixture: ComponentFixture<CreditEditForm>;
let backend: HttpTestingController;
let saved: number;
let cancelled: number;
const el = () => fixture.nativeElement as HTMLElement;
const q = <T extends Element = HTMLElement>(selector: string) => el().querySelector<T>(selector);
const all = <T extends Element = HTMLElement>(selector: string) => [...el().querySelectorAll<T>(selector)];
const field = (name: string) => q<HTMLInputElement>(`[name="${name}"]`)!;
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
async function settle(): Promise<void> {
  fixture.detectChanges();
  await tick();
  await fixture.whenStable();
  fixture.detectChanges();
}
function type(input: HTMLInputElement | HTMLTextAreaElement, value: string): void {
  input.value = value;
  input.dispatchEvent(new Event('input'));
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
  fixture = TestBed.createComponent(CreditEditForm);
  fixture.componentRef.setInput('credit', credit);
  saved = 0;
  cancelled = 0;
  fixture.componentInstance.saved.subscribe(() => (saved += 1));
  fixture.componentInstance.cancelled.subscribe(() => (cancelled += 1));
  backend = TestBed.inject(HttpTestingController);
  await settle();
}

type Refusal = { error: object; status: number };

/** Submits, answers the PUT, settles; returns the body that was sent. */
async function submitAnd(answer: Credit | Refusal): Promise<Record<string, unknown>> {
  q<HTMLFormElement>('[data-testid="credit-edit-form"]')!.requestSubmit();
  const req = backend.expectOne({ method: 'PUT', url: URL });
  if ('status' in answer) req.flush({ error: answer.error }, { status: answer.status, statusText: 'Error' });
  else req.flush(answer);
  await settle();
  return req.request.body as Record<string, unknown>;
}

afterEach(() => backend.verify());

describe('CreditEditForm: opening (spec v274 B3)', () => {
  it('fills every field from the profile, null as empty', async () => {
    await mount();
    expect(field('name').value).toBe('Ada Example');
    expect(field('headline').value).toBe('Quant developer');
    expect(field('location').value).toBe('');
    expect(q<HTMLTextAreaElement>('textarea[name="bio"]')!.value).toBe('Line one\nLine two');
    expect(field('email').value).toBe('ada@example.com');
    expect(field('phone').value).toBe('');
  });

  it('moves focus to the first field', async () => {
    await mount();
    expect(document.activeElement).toBe(field('name'));
  });

  it('forgets a problem left over from an earlier edit', async () => {
    await mount();
    await submitAnd({ error: { code: 'invalid', message: 'Too long', field: 'name' }, status: 400 });
    fixture.destroy();
    fixture = TestBed.createComponent(CreditEditForm);
    fixture.componentRef.setInput('credit', CREDIT);
    await settle();
    expect(field('name').getAttribute('aria-invalid')).toBeNull();
  });
});

describe('CreditEditForm: saving', () => {
  it('sends trimmed text, empty as null, the links unchanged, and emits saved', async () => {
    await mount();
    type(field('headline'), '   ');
    type(field('phone'), ' +49 151 ');
    const body = await submitAnd(CREDIT);
    expect(body).toEqual({
      name: 'Ada Example', headline: null, location: null, bio: 'Line one\nLine two',
      email: 'ada@example.com', phone: '+49 151', links: [{ label: 'GitHub', url: 'https://github.com/ada' }],
    });
    expect(saved).toBe(1);
  });

  it('disables Save and Cancel while the save is in flight', async () => {
    await mount();
    q<HTMLFormElement>('[data-testid="credit-edit-form"]')!.requestSubmit();
    await settle();
    expect(q<HTMLButtonElement>('[data-testid="credit-save"]')!.disabled).toBe(true);
    expect(q<HTMLButtonElement>('[data-testid="credit-cancel"]')!.disabled).toBe(true);
    backend.expectOne({ method: 'PUT', url: URL }).flush(CREDIT);
    await settle();
  });
});

describe('CreditEditForm: a refused save keeps everything typed', () => {
  it('shows the message under the named field, ties it by aria-describedby and focuses it', async () => {
    await mount();
    type(field('email'), 'not-an-email');
    await submitAnd({ error: { code: 'invalid', message: 'Enter a valid email address', field: 'email' }, status: 400 });
    const email = field('email');
    expect(email.value).toBe('not-an-email');
    expect(email.getAttribute('aria-invalid')).toBe('true');
    const describedBy = email.getAttribute('aria-describedby')!;
    expect(el().querySelector(`#${describedBy}`)!.textContent).toBe('Enter a valid email address');
    expect(document.activeElement).toBe(email);
    expect(saved).toBe(0);
  });

  it('marks the bio, a textarea, the same way', async () => {
    await mount();
    await submitAnd({ error: { code: 'invalid', message: 'At most 2000 characters', field: 'bio' }, status: 400 });
    const bio = q<HTMLTextAreaElement>('textarea[name="bio"]')!;
    expect(bio.getAttribute('aria-invalid')).toBe('true');
    expect(document.activeElement).toBe(bio);
  });

  it('shows a failure that names no field as one alert above the buttons', async () => {
    await mount();
    await submitAnd({ error: { code: 'unavailable', message: 'down' }, status: 503 });
    expect(q('.form-error')!.getAttribute('role')).toBe('alert');
    expect(q('.form-error')!.textContent).toBe("Couldn't save — try again");
    expect(field('name').value).toBe('Ada Example');
    expect(all('[aria-invalid="true"]')).toHaveLength(0);
  });

  it('treats an unknown key the server names as a form problem', async () => {
    await mount();
    await submitAnd({ error: { code: 'invalid', message: 'Unknown field: avatar', field: 'avatar' }, status: 400 });
    expect(q('.form-error')!.textContent).toBe('Unknown field: avatar');
  });
});

describe('CreditEditForm: Cancel', () => {
  it('emits cancelled, sends nothing and forgets the last problem', async () => {
    await mount();
    await submitAnd({ error: { code: 'invalid', message: 'Too long', field: 'name' }, status: 400 });
    q<HTMLButtonElement>('[data-testid="credit-cancel"]')!.click();
    expect(cancelled).toBe(1);
    expect(TestBed.inject(CreditStore).fieldError()).toBeNull();
  });
});

describe('CreditEditForm: styles (spec v274 B3, phone)', () => {
  const css = componentCss('app/workspaces/credit/credit-edit-form.ts', 'sb-credit-edit-form');

  it('keeps Save and Cancel in the page flow, never a fixed footer', () => {
    expect(ruleBody(css, '.edit-actions')).toContain('flex-wrap: wrap;');
    expect(ruleBody(css, '.edit-actions')).not.toContain('position: fixed');
    expect(ruleBody(css, '.edit-actions')).not.toContain('position: sticky');
  });

  it('widens Save and Cancel to the full width on a phone', () => {
    expect(css).toMatch(/@media \(max-width: 639px\)\s*\{[\s\S]*\.edit-actions button\s*\{\s*width: 100%;/);
  });
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/credit/credit-edit-form.spec.ts`
Expected: FAIL — `./credit-edit-form` does not exist.

- [ ] **Step 3: Write the form**

Create `frontend/src/app/workspaces/credit/credit-edit-form.ts`:

```ts
import {
  ChangeDetectionStrategy, Component, OnInit, afterNextRender, computed, inject, input, output, signal, viewChild,
} from '@angular/core';

import { Credit, CreditProfileInput } from '../../api/models';
import { CreditStore, FieldProblem } from '../../stores/credit.store';
import { Button } from '../../ui/button';
import { TextArea, TextInput } from '../../ui/form-controls';

const BIO_MAX = 2000;
const NAMED_FIELDS = new Set(['name', 'headline', 'location', 'bio', 'email', 'phone']);

interface Focusable {
  focus(): void;
}

const orNull = (value: string): string | null => value.trim() || null;

/**
 * The admin's edit form for the Credit page (spec v274 B3). It replaces the
 * identity and contact cards while open; the page shows it only to the admin.
 *
 * Nothing typed is lost on a refused save: the fields are this component's own
 * signals and only a successful save closes it. Focus: the first field on open,
 * the field the server named after a refused save (the page returns it to Edit
 * on Save and Cancel).
 */
@Component({
  selector: 'sb-credit-edit-form',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [Button, TextArea, TextInput],
  template: `
    <form class="edit" novalidate data-testid="credit-edit-form" aria-label="Edit the credit page" (submit)="submit($event)">
      <div class="edit-fields">
        <sb-text-input #nameField label="Name" name="name" autocomplete="name" [(value)]="name" [error]="errorFor('name')" />
        <sb-text-input #headlineField label="Headline" name="headline" [(value)]="headline" [error]="errorFor('headline')" />
        <sb-text-input #locationField label="Location" name="location" [(value)]="location" [error]="errorFor('location')" />
        <sb-textarea #bioField label="Bio" name="bio" [rows]="6" [maxlength]="bioMax" [(value)]="bio" [error]="errorFor('bio')" />
        <sb-text-input #emailField label="Email" name="email" autocomplete="email" [(value)]="email" [error]="errorFor('email')" />
        <sb-text-input #phoneField label="Phone" name="phone" autocomplete="tel" [(value)]="phone" [error]="errorFor('phone')" />
      </div>
      @if (formError(); as message) {
        <p class="form-error" role="alert">{{ message }}</p>
      }
      <div class="edit-actions">
        <button sb-button variant="primary" type="submit" data-testid="credit-save" [loading]="store.saving()" [disabled]="store.saving()">Save</button>
        <button sb-button type="button" data-testid="credit-cancel" [disabled]="store.saving()" (click)="cancel()">Cancel</button>
      </div>
    </form>
  `,
  styleUrl: './credit-edit-form.component.scss',
})
export class CreditEditForm implements OnInit {
  readonly credit = input.required<Credit>();
  readonly saved = output<void>();
  readonly cancelled = output<void>();

  protected readonly store = inject(CreditStore);
  protected readonly bioMax = BIO_MAX;

  protected readonly name = signal('');
  protected readonly headline = signal('');
  protected readonly location = signal('');
  protected readonly bio = signal('');
  protected readonly email = signal('');
  protected readonly phone = signal('');

  private readonly nameField = viewChild.required<TextInput>('nameField');
  private readonly headlineField = viewChild.required<TextInput>('headlineField');
  private readonly locationField = viewChild.required<TextInput>('locationField');
  private readonly bioField = viewChild.required<TextArea>('bioField');
  private readonly emailField = viewChild.required<TextInput>('emailField');
  private readonly phoneField = viewChild.required<TextInput>('phoneField');

  private readonly problem = computed<FieldProblem | null>(() => this.store.fieldError());

  protected readonly formError = computed(() => {
    const problem = this.problem();
    return problem && !this.isNamed(problem.field) ? problem.message : null;
  });

  constructor() {
    afterNextRender(() => this.nameField().focus());
  }

  ngOnInit(): void {
    const credit = this.credit();
    this.name.set(credit.name ?? '');
    this.headline.set(credit.headline ?? '');
    this.location.set(credit.location ?? '');
    this.bio.set(credit.bio ?? '');
    this.email.set(credit.email ?? '');
    this.phone.set(credit.phone ?? '');
    this.store.clearFieldError();
  }

  protected errorFor(field: string): string | null {
    const problem = this.problem();
    return problem?.field === field ? problem.message : null;
  }

  protected async submit(event: Event): Promise<void> {
    event.preventDefault();
    if (this.store.saving()) return;
    if (await this.store.save(this.toInput())) {
      this.saved.emit();
      return;
    }
    const problem = this.problem();
    if (problem) this.controlFor(problem.field)?.focus();
  }

  protected cancel(): void {
    this.store.clearFieldError();
    this.cancelled.emit();
  }

  private isNamed(field: string): boolean {
    return NAMED_FIELDS.has(field);
  }

  private toInput(): CreditProfileInput {
    return {
      name: orNull(this.name()), headline: orNull(this.headline()), location: orNull(this.location()),
      bio: orNull(this.bio()), email: orNull(this.email()), phone: orNull(this.phone()),
      links: this.credit().links,
    };
  }

  /** The control a field key names, or null for a problem on the form. */
  private controlFor(field: string): Focusable | null {
    const fixed: Record<string, () => Focusable> = {
      name: () => this.nameField(),
      headline: () => this.headlineField(),
      location: () => this.locationField(),
      bio: () => this.bioField(),
      email: () => this.emailField(),
      phone: () => this.phoneField(),
    };
    return fixed[field]?.() ?? null;
  }
}
```

Two template details matter: the refs end in `Field` because a ref named `name` would shadow the `name` signal inside the template, and `[(value)]="name"` binds the writable signal two-way to the controls' `value` model.

- [ ] **Step 4: Style the form**

Create `frontend/src/app/workspaces/credit/credit-edit-form.component.scss`:

```scss
@use 'sb' as *;

/* v275 (spec v274 B3): one column of fields. Save and Cancel sit in the page
   flow at the form's end, so the on-screen keyboard never covers a fixed bar;
   on a phone they take the full width. */
:host {
  display: block;
  min-width: 0;
}
.edit {
  display: grid;
  gap: var(--space-16);
  min-width: 0;
}
.edit-fields {
  display: grid;
  gap: var(--space-12);
  min-width: 0;
}
.form-error {
  margin: 0;
  color: var(--neg);
  font-size: var(--text-control);
  overflow-wrap: anywhere;
}
.edit-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-8);
}
@include phone {
  .edit-actions button {
    width: 100%;
  }
}
```

- [ ] **Step 5: Run the spec and the source gates**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/credit/credit-edit-form.spec.ts`
Expected: PASS, `0 failed`.

If `moves focus to the first field` fails because `afterNextRender` has not run yet, keep the hook and add one more `await settle()` at the end of `mount()` — do not move the focus call into `ngOnInit` (the input element does not exist there).

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/workspace-consistency.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/text-styles.spec.ts --include src/app/ui/money-colour.spec.ts --include src/app/ui/all-sources.spec.ts`
Expected: PASS — every button is `sb-button`, no raw `<input>`, breakpoints only through `@include phone`, no colour literal, no px font size. If a gate refuses a declaration, change the declaration to the token the gate's message names; never add an allowlist row for it.

Then: `cd frontend && npx tsc -p tsconfig.app.json --noEmit` — Expected: no output.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/credit/credit-edit-form.ts frontend/src/app/workspaces/credit/credit-edit-form.component.scss frontend/src/app/workspaces/credit/credit-edit-form.spec.ts
git commit -m "feat(v275): credit edit form -- fields, Save and Cancel, inline errors and focus" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-15c: Link rows in the edit form — add, remove, per-row errors

**Model:** sonnet — extends one component with a list editor and an index mapping; contracts fixed.

**Files:**
- Modify: `frontend/src/app/workspaces/credit/credit-edit-form.ts`
- Modify: `frontend/src/app/workspaces/credit/credit-edit-form.component.scss`
- Modify: `frontend/src/app/workspaces/credit/credit-edit-form.spec.ts`

**Interfaces:**
- Consumes: V275-15b `CreditEditForm` and its spec helpers (`mount`, `settle`, `q`, `all`, `field`, `type`, `submitAnd`, `CREDIT`); V275-9 model `CreditLink {label: string; url: string}`.
- Produces: `export const MAX_LINKS = 8` from `credit-edit-form.ts`; classes `.link-row`, `.link-add`, `.link-remove`, `fieldset.links` (its `aria-describedby` points at `#credit-links-error` while a whole-list error shows). Remove buttons carry `aria-label="Remove link <n>"` (1-based).

Spec v274 B3: up to 8 link rows with add/remove; on a phone the label sits above the URL and inputs and buttons take the full width. The server validates `links` as sent and names `links.<i>.label|url` by the **sent** index. The form sends no row whose two boxes are both empty (an "Add link" pressed by mistake is not an error), so it keeps, for each sent row, the typed row it came from, and moves the server's index back before marking a field.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/workspaces/credit/credit-edit-form.spec.ts`:

1. Replace `import { CreditEditForm } from './credit-edit-form';` with:

```ts
import { CreditEditForm, MAX_LINKS } from './credit-edit-form';
```

2. Directly after the `field` helper, add:

```ts
const rowInputs = (row: number) => all('.link-row')[row].querySelectorAll('input');
const button = (label: string) => all<HTMLButtonElement>('button').find((b) => b.textContent?.trim() === label)!;
```

3. Append at the end of the file:

```ts
describe('CreditEditForm: link rows (spec v274 B3)', () => {
  it('opens with one row per stored link', async () => {
    await mount();
    expect(all('.link-row')).toHaveLength(1);
    expect([...rowInputs(0)].map((i) => i.value)).toEqual(['GitHub', 'https://github.com/ada']);
    expect(rowInputs(0)[0].closest('label')!.textContent).toContain('Link 1 label');
  });

  it('drops rows with both boxes empty and keeps the order of the rest', async () => {
    await mount();
    button('Add link').click();
    button('Add link').click();
    await settle();
    type(rowInputs(2)[0], ' Blog ');
    type(rowInputs(2)[1], 'https://blog.example');
    const body = await submitAnd(CREDIT);
    expect(body['links']).toEqual([
      { label: 'GitHub', url: 'https://github.com/ada' }, { label: 'Blog', url: 'https://blog.example' },
    ]);
  });

  it('sends a half-filled row, so the server can name what is missing', async () => {
    await mount({ ...CREDIT, links: [] });
    button('Add link').click();
    await settle();
    type(rowInputs(0)[1], 'https://a.example');
    const body = await submitAnd(CREDIT);
    expect(body['links']).toEqual([{ label: '', url: 'https://a.example' }]);
  });

  it(`adds rows up to ${MAX_LINKS}, then disables Add link; Remove takes its own row`, async () => {
    await mount();
    for (let i = 1; i < MAX_LINKS; i += 1) button('Add link').click();
    await settle();
    expect(all('.link-row')).toHaveLength(MAX_LINKS);
    expect(button('Add link').disabled).toBe(true);
    expect(q('.links-legend')!.textContent).toBe(`Links (${MAX_LINKS} of ${MAX_LINKS})`);
    q<HTMLButtonElement>('[aria-label="Remove link 1"]')!.click();
    await settle();
    expect(all('.link-row')).toHaveLength(MAX_LINKS - 1);
    expect(rowInputs(0)[0].value).toBe('');
    expect(button('Add link').disabled).toBe(false);
  });
});

describe('CreditEditForm: link errors', () => {
  it('marks the typed row a sent link came from, skipping the empty row before it', async () => {
    await mount({ ...CREDIT, links: [] });
    button('Add link').click();
    button('Add link').click();
    await settle();
    type(rowInputs(1)[0], 'Site');
    type(rowInputs(1)[1], 'http://site.example');
    await submitAnd({ error: { code: 'invalid', message: 'Links must start with https://', field: 'links.0.url' }, status: 400 });
    const url = rowInputs(1)[1];
    expect(url.value).toBe('http://site.example');
    expect(url.getAttribute('aria-invalid')).toBe('true');
    expect(el().querySelector(`#${url.getAttribute('aria-describedby')}`)!.textContent).toBe('Links must start with https://');
    expect(rowInputs(0)[1].getAttribute('aria-invalid')).toBeNull();
    expect(document.activeElement).toBe(url);
  });

  it('marks a label by its row too', async () => {
    await mount();
    await submitAnd({ error: { code: 'invalid', message: 'Labels are 1-40 characters', field: 'links.0.label' }, status: 400 });
    expect(rowInputs(0)[0].getAttribute('aria-invalid')).toBe('true');
    expect(document.activeElement).toBe(rowInputs(0)[0]);
  });

  it('shows a whole-list error beside the links, points the group at it and focuses the first row', async () => {
    await mount();
    await submitAnd({ error: { code: 'invalid', message: 'At most 8 links', field: 'links' }, status: 400 });
    const group = q('fieldset.links')!;
    expect(group.getAttribute('aria-describedby')).toBe('credit-links-error');
    expect(q('#credit-links-error')!.textContent).toBe('At most 8 links');
    expect(q('.form-error')).toBeNull();
    expect(document.activeElement).toBe(rowInputs(0)[0]);
  });

  it('focuses Add link for a whole-list error when there is no row', async () => {
    await mount({ ...CREDIT, links: [] });
    await submitAnd({ error: { code: 'invalid', message: 'Links must be a list', field: 'links' }, status: 400 });
    expect(document.activeElement).toBe(button('Add link'));
  });
});

describe('CreditEditForm: link row styles (phone)', () => {
  const css = componentCss('app/workspaces/credit/credit-edit-form.ts', 'sb-credit-edit-form');

  it('puts label, URL and Remove on one line from tablet width', () => {
    expect(ruleBody(css, '.link-row')).toContain('grid-template-columns: minmax(0, 1fr) minmax(0, 2fr) auto;');
  });

  it('stacks the label above the URL and stretches the row buttons on a phone', () => {
    expect(css).toMatch(/@media \(max-width: 639px\)\s*\{[^}]*\.link-row\s*\{\s*grid-template-columns: minmax\(0, 1fr\);/);
    expect(css).toMatch(/@media \(max-width: 639px\)\s*\{[\s\S]*\.link-add,\s*\.link-remove\s*\{\s*justify-self: stretch;/);
  });
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/credit/credit-edit-form.spec.ts`
Expected: FAIL — `MAX_LINKS` is not exported and there is no `.link-row`.

- [ ] **Step 3: Add the link rows**

In `frontend/src/app/workspaces/credit/credit-edit-form.ts`:

1. Replace the Angular import and the models import with:

```ts
import {
  ChangeDetectionStrategy, Component, ElementRef, OnInit, afterNextRender, computed, inject, input, output,
  signal, viewChild, viewChildren,
} from '@angular/core';

import { Credit, CreditLink, CreditProfileInput } from '../../api/models';
```

2. Replace the two constant lines `const BIO_MAX = 2000;` and `const NAMED_FIELDS = …;` with:

```ts
export const MAX_LINKS = 8;
const BIO_MAX = 2000;
const NAMED_FIELDS = new Set(['name', 'headline', 'location', 'bio', 'email', 'phone', 'links']);
const LINK_FIELD = /^links\.(\d+)\.(label|url)$/;
```

3. In the template, directly after the closing `</div>` of `.edit-fields` and before `@if (formError(); …)`, insert:

```html
      <fieldset class="links" [attr.aria-describedby]="errorFor('links') ? 'credit-links-error' : null">
        <legend class="links-legend">Links ({{ links().length }} of {{ maxLinks }})</legend>
        @for (link of links(); track $index; let i = $index) {
          <div class="link-row">
            <sb-text-input
              #linkLabel [label]="'Link ' + (i + 1) + ' label'" [value]="link.label"
              (valueChange)="setLink(i, 'label', $event)" [error]="errorFor('links.' + i + '.label')"
            />
            <sb-text-input
              #linkUrl [label]="'Link ' + (i + 1) + ' URL'" placeholder="https://" [value]="link.url"
              (valueChange)="setLink(i, 'url', $event)" [error]="errorFor('links.' + i + '.url')"
            />
            <button sb-button type="button" class="link-remove" [attr.aria-label]="'Remove link ' + (i + 1)" (click)="removeLink(i)">Remove</button>
          </div>
        }
        @if (errorFor('links'); as message) {
          <p class="links-error" id="credit-links-error">{{ message }}</p>
        }
        <button sb-button #addLinkButton type="button" class="link-add" [disabled]="links().length >= maxLinks" (click)="addLink()">Add link</button>
      </fieldset>
```

4. In the class, after `protected readonly bioMax = BIO_MAX;` add:

```ts
  protected readonly maxLinks = MAX_LINKS;
```

after `protected readonly phone = signal('');` add:

```ts
  protected readonly links = signal<CreditLink[]>([]);
  /** For each link row sent, the typed row it came from (empty rows are not sent). */
  private readonly sentRows = signal<number[]>([]);
```

and after `private readonly phoneField = …;` add:

```ts
  private readonly linkLabels = viewChildren<TextInput>('linkLabel');
  private readonly linkUrls = viewChildren<TextInput>('linkUrl');
  private readonly addLinkButton = viewChild.required('addLinkButton', { read: ElementRef });
```

5. Replace the `problem` computed with:

```ts
  /** The store's problem with a link index moved from sent rows to typed rows. */
  private readonly problem = computed<FieldProblem | null>(() => {
    const problem = this.store.fieldError();
    const row = problem && LINK_FIELD.exec(problem.field);
    if (!problem || !row) return problem;
    const typed = this.sentRows()[Number(row[1])] ?? Number(row[1]);
    return { ...problem, field: `links.${typed}.${row[2]}` };
  });
```

6. In `ngOnInit`, directly before `this.store.clearFieldError();`, add:

```ts
    this.links.set(credit.links.map((link) => ({ ...link })));
```

7. After `errorFor(…) { … }` add:

```ts
  protected setLink(index: number, key: keyof CreditLink, value: string): void {
    this.links.update((rows) => rows.map((row, i) => (i === index ? { ...row, [key]: value } : row)));
  }

  protected addLink(): void {
    if (this.links().length < MAX_LINKS) this.links.update((rows) => [...rows, { label: '', url: '' }]);
  }

  protected removeLink(index: number): void {
    this.links.update((rows) => rows.filter((_, i) => i !== index));
  }
```

8. In `submit`, replace the line `if (await this.store.save(this.toInput())) {` with:

```ts
    const { body, rows } = this.toInput();
    this.sentRows.set(rows);
    if (await this.store.save(body)) {
```

9. Replace `isNamed`, `toInput` and `controlFor` with:

```ts
  private isNamed(field: string): boolean {
    return NAMED_FIELDS.has(field) || LINK_FIELD.test(field);
  }

  private toInput(): { body: CreditProfileInput; rows: number[] } {
    const rows: number[] = [];
    const links: CreditLink[] = [];
    this.links().forEach((link, index) => {
      const label = link.label.trim();
      const url = link.url.trim();
      if (!label && !url) return;
      rows.push(index);
      links.push({ label, url });
    });
    const body: CreditProfileInput = {
      name: orNull(this.name()), headline: orNull(this.headline()), location: orNull(this.location()),
      bio: orNull(this.bio()), email: orNull(this.email()), phone: orNull(this.phone()), links,
    };
    return { body, rows };
  }

  /** The control a field key names; `links` alone goes to the first row, or
   *  to Add link when there is none; null for a problem on the form. */
  private controlFor(field: string): Focusable | null {
    const fixed: Record<string, () => Focusable> = {
      name: () => this.nameField(),
      headline: () => this.headlineField(),
      location: () => this.locationField(),
      bio: () => this.bioField(),
      email: () => this.emailField(),
      phone: () => this.phoneField(),
      links: () => this.linkLabels()[0] ?? this.addLinkButton().nativeElement,
    };
    if (fixed[field]) return fixed[field]();
    const row = LINK_FIELD.exec(field);
    if (!row) return null;
    const list = row[2] === 'label' ? this.linkLabels() : this.linkUrls();
    return list[Number(row[1])] ?? null;
  }
```

`addLinkButton` reads the native `<button>` (`{ read: ElementRef }`): the `#ref` alone would give the `Button` directive instance, which has no `focus()`.

- [ ] **Step 4: Style the rows**

In `frontend/src/app/workspaces/credit/credit-edit-form.component.scss`:

1. Replace the header comment with:

```scss
/* v275 (spec v274 B3): one column of fields; link rows label | URL | Remove
   from tablet width, stacked on a phone. Save and Cancel sit in the page flow
   at the form's end, so the on-screen keyboard never covers a fixed bar;
   on a phone they and the row buttons take the full width. */
```

2. Directly after the `.edit-fields { … }` rule, add:

```scss
.links {
  display: grid;
  gap: var(--space-12);
  min-width: 0;
  margin: 0;
  padding: 0;
  border: 0;
}
.links-legend {
  margin-bottom: var(--space-8);
  padding: 0;
  color: var(--text-secondary);
  font-size: var(--text-control);
}
.link-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 2fr) auto;
  gap: var(--space-8);
  align-items: end;
}
.link-add {
  justify-self: start;
}
```

3. Replace the selector line `.form-error {` with `.links-error,` on one line and `.form-error {` on the next, so both messages share the rule.

4. Replace the `@include phone { … }` block with:

```scss
@include phone {
  .link-row {
    grid-template-columns: minmax(0, 1fr);
  }
  .link-add,
  .link-remove {
    justify-self: stretch;
  }
  .edit-actions button {
    width: 100%;
  }
}
```

- [ ] **Step 5: Run the spec and the source gates**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/credit/credit-edit-form.spec.ts`
Expected: PASS, `0 failed` (the V275-15b cases included: their stored link row is sent back unchanged).

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/workspace-consistency.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/text-styles.spec.ts`
Expected: PASS.

Then: `cd frontend && npx tsc -p tsconfig.app.json --noEmit` — Expected: no output.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/credit/credit-edit-form.ts frontend/src/app/workspaces/credit/credit-edit-form.component.scss frontend/src/app/workspaces/credit/credit-edit-form.spec.ts
git commit -m "feat(v275): link rows in the credit edit form, errors marked on the typed row" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V275-15d: Edit and "Add your details" on the Credit page

**Model:** sonnet — wires a finished form into a finished page; focus and toast rules are spelled out.

**Files:**
- Modify: `frontend/src/app/workspaces/credit/credit.ts`
- Modify: `frontend/src/app/workspaces/credit/credit.component.scss`
- Modify: `frontend/src/app/workspaces/credit/credit.spec.ts`

**Interfaces:**
- Consumes: V275-15b/15c `CreditEditForm` (`sb-credit-edit-form`, input `credit`, outputs `saved`, `cancelled`; test ids `credit-edit-form`, `credit-save`, `credit-cancel`); V275-11b/11c `CreditPage` (`isAdmin`, `hasAbout`, `hasIdentity`, `contact`, `view`, `EMPTY_TITLE`) and the `credit.spec.ts` helpers `start`, `mount`, `settle`, `q`, `text`, `el`, `EMPTY`, `FILLED`, `URL`; existing `ToastService.show(message, kind = 'info')` and `toasts()` (`shell/toast.service.ts`, providedIn root), `Button` (`ui/button.ts`).
- Produces: test ids `credit-edit` (the admin's **Edit** button, shown while the profile has identity or contact and the form is closed), `credit-add-details` (the admin's **Add your details** button on an empty profile), `credit-editing` (the panel holding the form); toast copy `CREDIT_SAVED = 'Credit page saved'` exported from `credit.ts`.

Spec v274 B2/B3 as this task applies them:
- The admin sees **Edit** on the identity/contact area; it swaps the identity and contact cards for the form, and the CV card stays where it is.
- **Empty profile:** public and viewer keep `EMPTY_TITLE` (V275-11b). The admin instead sees the page's grid with an "Add your details" call to action in the left column and the CV card on the right (so the admin can also reach the CV upload V275-16c puts there): the admin never gets `sb-async`'s empty state.
- **Focus:** Edit and Add your details hand focus to the form (it focuses Name itself); Save (success) and Cancel return it to Edit (or to Add your details when the saved profile is still empty). A refused save keeps the form open; the form focuses the field.
- **Toast** "Credit page saved" on success (the toast host lives in the shell; the admin edits only there — `mode="public"` never shows an admin control).

- [ ] **Step 1: Write the failing page tests**

In `frontend/src/app/workspaces/credit/credit.spec.ts`:

1. Add the import:

```ts
import { ToastService } from '../../shell/toast.service';
```

and extend the `./credit` import with `CREDIT_SAVED`.

2. Append at the end of the file:

```ts
describe('CreditPage: editing (spec v274 B3)', () => {
  const editButton = () => q<HTMLButtonElement>('[data-testid="credit-edit"]');
  const nameInput = () => q<HTMLInputElement>('[data-testid="credit-edit-form"] [name="name"]')!;

  async function openEditor(): Promise<void> {
    editButton()!.click();
    await settle();
    await settle();
  }

  it.each([
    { role: 'admin' as const, mode: 'app' as const, shown: true },
    { role: 'admin' as const, mode: 'public' as const, shown: false },
    { role: 'viewer' as const, mode: 'app' as const, shown: false },
    { role: undefined, mode: 'public' as const, shown: false },
  ])('$role in $mode mode: Edit shown $shown', async ({ role, mode, shown }) => {
    await mount(FILLED, { role, mode });
    expect(editButton() !== null).toBe(shown);
  });

  it('Edit swaps the identity and contact cards for the form, focuses Name and keeps the CV card', async () => {
    await mount(FILLED, { role: 'admin' });
    await openEditor();
    expect(q('[data-testid="credit-editing"] [data-testid="credit-edit-form"]')).not.toBeNull();
    expect(q('[data-testid="credit-identity"]')).toBeNull();
    expect(q('[data-testid="credit-contact"]')).toBeNull();
    expect(editButton()).toBeNull();
    expect(q('[data-testid="credit-cv"]')).not.toBeNull();
    expect(document.activeElement).toBe(nameInput());
  });

  it('Cancel restores the cards untouched and returns focus to Edit, with no request', async () => {
    await mount(FILLED, { role: 'admin' });
    await openEditor();
    nameInput().value = 'Someone else';
    nameInput().dispatchEvent(new Event('input'));
    q<HTMLButtonElement>('[data-testid="credit-cancel"]')!.click();
    await settle();
    await settle();
    expect(q('[data-testid="credit-edit-form"]')).toBeNull();
    expect(text('.credit-name')).toBe('Ada Example');
    expect(document.activeElement).toBe(editButton());
  });

  it('Save shows the stored answer, says so in a toast and returns focus to Edit', async () => {
    await mount(FILLED, { role: 'admin' });
    await openEditor();
    nameInput().value = 'Ada Lovelace';
    nameInput().dispatchEvent(new Event('input'));
    q<HTMLFormElement>('[data-testid="credit-edit-form"]')!.requestSubmit();
    const req = backend.expectOne({ method: 'PUT', url: URL });
    expect((req.request.body as { name: string }).name).toBe('Ada Lovelace');
    req.flush({ ...FILLED, name: 'Ada Lovelace' });
    await settle();
    await settle();
    expect(q('[data-testid="credit-edit-form"]')).toBeNull();
    expect(text('.credit-name')).toBe('Ada Lovelace');
    expect(TestBed.inject(ToastService).toasts().at(-1)?.message).toBe(CREDIT_SAVED);
    expect(document.activeElement).toBe(editButton());
  });

  it('a refused save keeps the form open and shows no toast', async () => {
    await mount(FILLED, { role: 'admin' });
    await openEditor();
    q<HTMLFormElement>('[data-testid="credit-edit-form"]')!.requestSubmit();
    backend.expectOne({ method: 'PUT', url: URL }).flush(
      { error: { code: 'invalid', message: 'Enter a valid email address', field: 'email' } },
      { status: 400, statusText: 'Bad Request' },
    );
    await settle();
    expect(q('[data-testid="credit-edit-form"]')).not.toBeNull();
    expect(TestBed.inject(ToastService).toasts()).toHaveLength(0);
  });
});

describe('CreditPage: the empty profile for each role (spec v274 B2)', () => {
  const addDetails = () => q<HTMLButtonElement>('[data-testid="credit-add-details"]');

  it('shows the admin Add your details and the CV card instead of the empty state', async () => {
    await mount(EMPTY, { role: 'admin' });
    expect(addDetails()!.textContent!.trim()).toBe('Add your details');
    expect(q('sb-empty-state')).toBeNull();
    expect(q('[data-testid="credit-cv"]')).not.toBeNull();
    expect(q('.credit-grid')!.classList).toContain('split');
  });

  it.each([
    { role: 'viewer' as const, mode: 'app' as const },
    { role: 'admin' as const, mode: 'public' as const },
  ])('keeps the empty state for $role in $mode mode', async ({ role, mode }) => {
    await mount(EMPTY, { role, mode });
    expect(el().textContent).toContain(EMPTY_TITLE);
    expect(addDetails()).toBeNull();
  });

  it('Add your details opens the form; a saved name brings Edit, which takes focus', async () => {
    await mount(EMPTY, { role: 'admin' });
    addDetails()!.click();
    await settle();
    await settle();
    const name = q<HTMLInputElement>('[data-testid="credit-edit-form"] [name="name"]')!;
    expect(document.activeElement).toBe(name);
    name.value = 'Ada Example';
    name.dispatchEvent(new Event('input'));
    q<HTMLFormElement>('[data-testid="credit-edit-form"]')!.requestSubmit();
    backend.expectOne({ method: 'PUT', url: URL }).flush({ ...EMPTY, name: 'Ada Example' });
    await settle();
    await settle();
    expect(addDetails()).toBeNull();
    expect(document.activeElement).toBe(q('[data-testid="credit-edit"]'));
  });

  it('returns focus to Add your details when the saved profile is still empty', async () => {
    await mount(EMPTY, { role: 'admin' });
    addDetails()!.click();
    await settle();
    q<HTMLFormElement>('[data-testid="credit-edit-form"]')!.requestSubmit();
    backend.expectOne({ method: 'PUT', url: URL }).flush(EMPTY);
    await settle();
    await settle();
    expect(document.activeElement).toBe(addDetails());
  });
});
```

- [ ] **Step 2: Run it to see it fail**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/credit/credit.spec.ts`
Expected: FAIL — `CREDIT_SAVED` is not exported and there is no `credit-edit` button.

- [ ] **Step 3: Wire the form into the page**

In `frontend/src/app/workspaces/credit/credit.ts`:

1. Replace the Angular import with:

```ts
import {
  ChangeDetectionStrategy, Component, ElementRef, Injector, afterNextRender, computed, inject, input, signal, viewChild,
} from '@angular/core';
```

and add:

```ts
import { ToastService } from '../../shell/toast.service';
import { Button } from '../../ui/button';
import { CreditEditForm } from './credit-edit-form';
```

2. After `export const EMPTY_TITLE = …;` add:

```ts
export const CREDIT_SAVED = 'Credit page saved';
```

3. Replace `imports: [Async, Page, Panel],` with:

```ts
  imports: [Async, Button, CreditEditForm, Page, Panel],
```

4. In the template, replace `<div class="credit-grid" [class.split]="hasAbout()">` with `<div class="credit-grid" [class.split]="showAbout()">`, and replace the whole block from `@if (hasAbout()) {` down to its closing `}` (the one just above `<sb-panel heading="CV" data-testid="credit-cv">`) with:

```html
              @if (showAbout()) {
                <div class="credit-about">
                  @if (editing()) {
                    <sb-panel heading="Edit details" data-testid="credit-editing">
                      <sb-credit-edit-form [credit]="credit" (saved)="onSaved()" (cancelled)="closeEdit()" />
                    </sb-panel>
                  } @else {
                    @if (isAdmin() && hasAbout()) {
                      <div class="credit-edit-bar">
                        <button sb-button #editButton type="button" data-testid="credit-edit" (click)="openEdit()">Edit</button>
                      </div>
                    }
                    @if (isAdmin() && !hasAbout()) {
                      <sb-panel>
                        <p class="credit-empty-copy">{{ emptyTitle }}</p>
                        <button sb-button #addButton variant="primary" type="button" data-testid="credit-add-details" (click)="openEdit()">Add your details</button>
                      </sb-panel>
                    }
                    @if (hasIdentity()) {
                      <sb-panel data-testid="credit-identity">
                        @if (credit.name) { <h2 class="credit-name">{{ credit.name }}</h2> }
                        @if (credit.headline) { <p class="credit-headline">{{ credit.headline }}</p> }
                        @if (credit.location) { <p class="credit-location">{{ credit.location }}</p> }
                        @if (credit.bio) { <p class="credit-bio">{{ credit.bio }}</p> }
                      </sb-panel>
                    }
                    @if (contact().length) {
                      <sb-panel heading="Contact" data-testid="credit-contact">
                        <ul class="credit-contact">
                          @for (item of contact(); track $index) {
                            <li>
                              @if (item.external) {
                                <a [href]="item.href" target="_blank" rel="noopener noreferrer">{{ item.label }}<span class="sr-only"> (opens in new tab)</span></a>
                              } @else {
                                <a [href]="item.href">{{ item.label }}</a>
                              }
                              @if (item.note) { <span class="credit-url">{{ item.note }}</span> }
                            </li>
                          }
                        </ul>
                      </sb-panel>
                    }
                  }
                </div>
              }
```

(The identity and contact panels are V275-11b's markup unchanged, now inside the `@else`.)

5. In the class, after `private readonly sanitizer = inject(DomSanitizer);` add:

```ts
  private readonly toast = inject(ToastService);
  private readonly injector = inject(Injector);
  private readonly editButton = viewChild('editButton', { read: ElementRef });
  private readonly addButton = viewChild('addButton', { read: ElementRef });

  /** The admin's form is open in place of the identity and contact cards. */
  protected readonly editing = signal(false);
```

6. Replace the `view` computed with:

```ts
  /** The admin never gets the empty state: an empty profile is where the
   *  admin starts (Add your details), not a dead end (spec v274 B2). */
  protected readonly view = computed(() => {
    const view = asyncInputs(
      { data: this.store.credit, loading: this.store.loading, error: () => loadErrorMessage(this.store.error()) },
      { isEmpty: isEmptyCredit },
    );
    return this.isAdmin() ? { ...view, empty: false } : view;
  });
```

7. After the `hasAbout` computed add:

```ts
  /** The left column: identity/contact, or for the admin Edit / Add your details. */
  protected readonly showAbout = computed(() => this.hasAbout() || this.isAdmin());
```

8. Before the constructor add:

```ts
  protected openEdit(): void {
    this.editing.set(true);
  }

  protected closeEdit(): void {
    this.editing.set(false);
    this.returnFocus();
  }

  protected onSaved(): void {
    this.toast.show(CREDIT_SAVED);
    this.closeEdit();
  }

  /** Spec v274 B3: Save and Cancel hand focus back to Edit -- or to Add your
   *  details when the profile is still empty -- once it is rendered again. */
  private returnFocus(): void {
    afterNextRender(() => {
      const target = this.editButton() ?? this.addButton();
      (target?.nativeElement as HTMLElement | undefined)?.focus();
    }, { injector: this.injector });
  }
```

`{ read: ElementRef }` gives the native `<button>`; the bare `#ref` would give the `Button` directive, which has no `focus()`.

- [ ] **Step 4: Style the bar and the empty call to action**

In `frontend/src/app/workspaces/credit/credit.component.scss`, after the `.credit-about { … }` rule add:

```scss
/* v275 (spec v274 B3): the admin's Edit sits at the top of the left column,
   end-aligned; the empty profile's call to action reads as one short panel. */
.credit-edit-bar {
  display: flex;
  justify-content: flex-end;
}
.credit-empty-copy {
  margin: 0 0 var(--space-12);
  color: var(--text-secondary);
}
```

- [ ] **Step 5: Run the page spec and the gates**

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/credit/credit.spec.ts --include src/app/workspaces/credit/credit-edit-form.spec.ts`
Expected: PASS, `0 failed` — the V275-11b/11c cases too (they mount with no role or as viewer, so nothing they assert changes).

Run: `cd frontend && npx ng test --watch=false --include src/app/workspaces/workspace-consistency.spec.ts --include src/app/ui/async-coverage.spec.ts --include src/app/ui/primitives.spec.ts --include src/app/ui/scss-rules.spec.ts --include src/app/ui/headings.spec.ts`
Expected: PASS — `sb-async` still binds `[stale]`, the new buttons are `sb-button`, and the form panel's heading comes from `sb-panel` (no raw heading).

Then the shell's own tests, which mount the routed page as admin: `cd frontend && npx ng test --watch=false --include src/app/app.spec.ts --include src/app/shell/shell.spec.ts`
Expected: PASS.

Then: `cd frontend && npx tsc -p tsconfig.app.json --noEmit` — Expected: no output.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/credit/credit.ts frontend/src/app/workspaces/credit/credit.component.scss frontend/src/app/workspaces/credit/credit.spec.ts
git commit -m "feat(v275): Edit and Add your details on the Credit page, with toast and focus return" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

