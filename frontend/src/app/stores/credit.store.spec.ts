import { HttpEventType, provideHttpClient, withInterceptors } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';

import { errorInterceptor } from '../api/interceptors';
import { CV_MAX_BYTES, Credit, CreditCvMeta, CreditProfileInput } from '../api/models';
import { ApiError } from '../api/api-error';
import { RATE_LIMITED } from '../workspaces/credit/credit-links';
import {
  CV_FILE_MESSAGE, CreditStore, FORM_FIELD, SAVE_FAILED, UPLOAD_FAILED, checkCvFile, isEmptyCredit, saveProblem,
  uploadProblem,
} from './credit.store';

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

  const CV_URL = '/api/v1/credit/cv';
  const PDF = new File(['%PDF-1.4 test'], 'cv.pdf', { type: 'application/pdf' });
  const STORED: CreditCvMeta = { has_cv: true, uploaded_at: '2026-12-16T08:00:00+00:00', size_bytes: 13 };

  it('uploads: progress in percent, then the stored metadata replaces the CV part only', async () => {
    loaded();
    const done = store.upload(PDF);
    expect(store.uploadPercent()).toBe(0);
    const req = backend.expectOne({ method: 'POST', url: CV_URL });
    const sent = (req.request.body as FormData).get('file') as File;
    expect([sent.name, sent.size]).toEqual([PDF.name, PDF.size]);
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
