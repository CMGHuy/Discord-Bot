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
