import { computed, inject } from '@angular/core';
import { patchState, signalStore, withComputed, withMethods, withState } from '@ngrx/signals';
import { Subscription, firstValueFrom } from 'rxjs';

import { ApiClient } from '../api/api-client';
import { ApiError } from '../api/api-error';
import { CREDIT_CV_URL, CV_MAX_BYTES, Credit, CreditProfileInput } from '../api/models';
import { RATE_LIMITED } from '../workspaces/credit/credit-links';

/**
 * The Credit page's data (spec v274 Part B). One public read; the page shows
 * it logged out (sb-public-credit) and in the shell alike.
 *
 * Not provided in root: CreditPage provides it, so the profile lives exactly
 * as long as the page. Nothing refetches on an event: the profile changes
 * only when the admin saves it, and the admin's own writes (save, V275-15; upload, V275-16)
 * patch this store with the server's answer.
 */
/** A refused save: the input the server named, or FORM_FIELD for a problem
 *  that belongs to no single input. */
export interface FieldProblem {
  field: string;
  message: string;
}

export const FORM_FIELD = 'form';
export const SAVE_FAILED = "Couldn't save — try again";
/** The server's credit_rules.CV_MESSAGE (V275-7), word for word. */
export const CV_FILE_MESSAGE = 'CV must be a PDF of at most 1.9 MB';
export const UPLOAD_FAILED = "Couldn't upload the CV — try again";
const PDF_TYPE = 'application/pdf';

interface CreditSlice {
  credit: Credit | null;
  loading: boolean;
  error: ApiError | null;
  saving: boolean;
  fieldError: FieldProblem | null;
  /** Null while no upload runs; 0..100 while one does. */
  uploadPercent: number | null;
  uploadError: string | null;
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

const TEXT_FIELDS = ['name', 'headline', 'location', 'bio', 'email', 'phone'] as const;

/** Empty is a measured answer ("not filled in yet"), never an error (T11).
 *  Not loaded yet is not empty. */
export function isEmptyCredit(credit: Credit | null): boolean {
  if (credit === null) return false;
  const noText = TEXT_FIELDS.every((key) => !credit[key]?.trim());
  return noText && credit.links.length === 0 && !credit.cv.has_cv;
}

export const CreditStore = signalStore(
  withState<CreditSlice>({
    credit: null, loading: false, error: null, saving: false, fieldError: null, uploadPercent: null, uploadError: null,
  }),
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
    };
  }),
);
