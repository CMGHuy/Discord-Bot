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

  it('moves focus to the confirmation, named by its question, so it is read out', async () => {
    await mount();
    await pick(PDF);
    await settle();
    const group = q('[data-testid="cv-confirm"]')!.closest<HTMLElement>('[role="group"]')!;
    expect(document.activeElement).toBe(group);
    expect(group.getAttribute('tabindex')).toBe('-1');
    expect(q(`#${group.getAttribute('aria-labelledby')}`)!.textContent).toBe('cv.pdf replaces the current CV.');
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

  it('stays quiet when the page is left before the upload finishes', async () => {
    await mount();
    await pick(PDF);
    const component = fixture.componentInstance as unknown as { confirm(): Promise<void> };
    const done = component.confirm();
    const req = backend.expectOne({ method: 'POST', url: CV_URL });
    fixture.destroy();
    req.flush(STORED);
    await expect(done).resolves.toBeUndefined();
    expect(uploaded).toBe(0);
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

  it('lays the input, unseen and still focusable, over the whole picker', () => {
    // The input is the control a finger or the layout audit hits: 1x1 px fails it.
    const hidden = ruleBody(css, '.cv-file');
    // inset: 0 would stop inside the 1px border: 42px of a 44px picker.
    for (const rule of ['position: absolute;', 'inset: -1px;', 'width: calc(100% + 2px);', 'height: calc(100% + 2px);', 'opacity: 0;']) {
      expect(hidden, rule).toContain(rule);
    }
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
