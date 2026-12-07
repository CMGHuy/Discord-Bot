import { ApiError } from '../api/api-error';
import { AnalyticsByDimension, AnalyticsByDimensions, isDimensionError } from '../api/models';

/** The Attribution tab's fixed bar lists (v94 T2), after the grouped one. */
export const ATTRIBUTION_FIXED_DIMS = ['horizon', 'direction', 'dow'] as const;

/** What one `dims=` response writes into the analytics store (v249). */
export interface BreakdownPatch {
  byDimension?: AnalyticsByDimension; byDimensionError?: string | null;
  byHorizon?: AnalyticsByDimension; byHorizonError?: string | null;
  byDirection?: AnalyticsByDimension; byDirectionError?: string | null;
  byDow?: AnalyticsByDimension; byDowError?: string | null;
}

type BreakdownKey = 'byDimension' | 'byHorizon' | 'byDirection' | 'byDow';
type ErrorKey = `${BreakdownKey}Error`;

/** Each bar list and the dimension that feeds it. */
const slots = (breakdown: string): readonly (readonly [BreakdownKey, string])[] => [
  ['byDimension', breakdown], ['byHorizon', 'horizon'], ['byDirection', 'direction'], ['byDow', 'dow'],
];

/** The dimensions of the one request: grouped first, duplicates collapsed. */
export function attributionDims(breakdown: string): string[] {
  return [...new Set<string>([breakdown, ...ATTRIBUTION_FIXED_DIMS])];
}

/** A failed block or a missing one sets only that panel's error, so its own
 *  error state shows; data already on screen is never blanked (v94 H4). */
export function breakdownPatch(body: AnalyticsByDimensions, breakdown: string): BreakdownPatch {
  const patch: Partial<Record<BreakdownKey, AnalyticsByDimension>> & Partial<Record<ErrorKey, string | null>> = {};
  for (const [key, dim] of slots(breakdown)) {
    const block = body.blocks?.[dim];
    if (block === undefined) patch[`${key}Error`] = `The response carried no ${dim} breakdown.`;
    else if (isDimensionError(block)) patch[`${key}Error`] = block.error.message;
    else {
      patch[key] = block;
      patch[`${key}Error`] = null;
    }
  }
  return patch;
}

/** The whole request failed: every bar list says so, in the store's words. */
export function breakdownFailure(error: ApiError): BreakdownPatch {
  const text = error.code === 'unavailable' ? 'The admin is not responding.' : error.message;
  return { byDimensionError: text, byHorizonError: text, byDirectionError: text, byDowError: text };
}
