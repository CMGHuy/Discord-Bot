import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { afterEach, describe, expect, it } from 'vitest';

import { errorInterceptor } from '../../api/interceptors';
import { Credit } from '../../api/models';
import { CreditStore } from '../../stores/credit.store';
import { componentCss, ruleBody } from '../../ui/testing/component-css';
import { CreditEditForm, MAX_LINKS } from './credit-edit-form';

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
const rowInputs = (row: number) => all('.link-row')[row].querySelectorAll('input');
const button = (label: string) => all<HTMLButtonElement>('button').find((b) => b.textContent?.trim() === label)!;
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

  // Native inputs are ~155px wide and cut off a name, an email or a URL.
  it('stretches every text field of this form to its column', () => {
    expect(ruleBody(css, ':host ::ng-deep sb-text-input')).toContain('--sb-control-w: 100%;');
    expect(ruleBody(css, ':host ::ng-deep sb-text-input .field')).toContain('display: flex;');
  });

  it('widens Save and Cancel to the full width on a phone', () => {
    expect(css).toMatch(/@media \(max-width: 639px\)\s*\{[\s\S]*\.edit-actions button\s*\{\s*width: 100%;/);
  });
});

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

describe('CreditEditForm: focus on adding and removing link rows', () => {
  const remove = (n: number) => q<HTMLButtonElement>(`[aria-label="Remove link ${n}"]`)!;
  async function add(): Promise<void> {
    button('Add link').click();
    await settle();
  }

  it('moves to the new row\'s label, up to the eighth, which disables Add link', async () => {
    await mount();
    for (let i = 1; i < MAX_LINKS; i += 1) {
      button('Add link').focus();
      await add();
      expect(document.activeElement).toBe(rowInputs(i)[0]);
    }
    expect(button('Add link').disabled).toBe(true);
  });

  it.each([{ rows: 1 }, { rows: 3 }, { rows: MAX_LINKS }])(
    'moves to Add link when the last of $rows rows is removed', async ({ rows }) => {
      await mount();
      for (let i = 1; i < rows; i += 1) await add();
      remove(rows).focus();
      remove(rows).click();
      await settle();
      expect(document.activeElement).toBe(button('Add link'));
    },
  );

  it('stays on the Remove button when another row moves up into its place', async () => {
    await mount();
    await add();
    remove(1).focus();
    remove(1).click();
    await settle();
    expect(document.activeElement).toBe(remove(1));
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

  it('clears the mark when a row is removed, so it cannot land on a neighbour', async () => {
    const links = ['One', 'Two', 'Three'].map((label) => ({ label, url: `https://${label}.example` }));
    await mount({ ...CREDIT, links });
    await submitAnd({ error: { code: 'invalid', message: 'Links must start with https://', field: 'links.1.url' }, status: 400 });
    expect(rowInputs(1)[1].getAttribute('aria-invalid')).toBe('true');
    q<HTMLButtonElement>('[aria-label="Remove link 1"]')!.click();
    await settle();
    expect(all('.link-row input[aria-invalid]')).toHaveLength(0);
  });

  it('keeps Remove disabled while a save is in flight, so sent rows cannot move', async () => {
    await mount();
    const remove = q<HTMLButtonElement>('[aria-label="Remove link 1"]')!;
    q<HTMLFormElement>('[data-testid="credit-edit-form"]')!.requestSubmit();
    await settle();
    expect(remove.disabled).toBe(true);
    backend.expectOne({ method: 'PUT', url: URL }).flush(
      { error: { code: 'invalid', message: 'Labels are 1-40 characters', field: 'links.0.label' } },
      { status: 400, statusText: 'Error' },
    );
    await settle();
    expect(remove.disabled).toBe(false);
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
