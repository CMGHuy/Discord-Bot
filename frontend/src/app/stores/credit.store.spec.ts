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
