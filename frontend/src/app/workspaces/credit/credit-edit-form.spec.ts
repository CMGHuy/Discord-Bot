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
const field = (name: string) => q<HTMLInputElement>(`input[name="${name}"]`)!;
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
    fixture.detectChanges();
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
