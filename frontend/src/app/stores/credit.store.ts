import { computed, inject } from '@angular/core';
import { patchState, signalStore, withComputed, withMethods, withState } from '@ngrx/signals';
import { Subscription, firstValueFrom } from 'rxjs';

import { ApiClient } from '../api/api-client';
import { ApiError } from '../api/api-error';
import { CREDIT_CV_URL, Credit, CreditProfileInput } from '../api/models';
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

const TEXT_FIELDS = ['name', 'headline', 'location', 'bio', 'email', 'phone'] as const;

/** Empty is a measured answer ("not filled in yet"), never an error (T11).
 *  Not loaded yet is not empty. */
export function isEmptyCredit(credit: Credit | null): boolean {
  if (credit === null) return false;
  const noText = TEXT_FIELDS.every((key) => !credit[key]?.trim());
  return noText && credit.links.length === 0 && !credit.cv.has_cv;
}

export const CreditStore = signalStore(
  withState<CreditSlice>({ credit: null, loading: false, error: null, saving: false, fieldError: null }),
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
    };
  }),
);
